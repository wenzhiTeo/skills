#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for sync_iwiki.py and login_iwiki.py (zero network / external deps)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import login_iwiki
import sync_iwiki


class FakeClient:
    def __init__(self, remote_docs=None, search_docs=None, create_id=9000001):
        self.remote_docs = dict(remote_docs or {})
        self.search_docs = list(search_docs or [])
        self.create_id = create_id
        self.sync_calls = []
        self.create_calls = []

    def fetch_remote_doc(self, doc_id):
        return dict(self.remote_docs[int(doc_id)])

    def find_doc_by_title(self, title, space_id=sync_iwiki.DEFAULT_SPACE_ID):
        target = title.strip()
        for d in self.search_docs:
            if (d.get("title") or "").strip() == target:
                return d["contentid"], self.search_docs
        return None, self.search_docs

    def sync(self, doc_id, content, title=None, force=False):
        self.sync_calls.append({"doc_id": int(doc_id), "content": content, "title": title, "force": force})
        remote = self.remote_docs[int(doc_id)]
        final_title = title if title is not None else remote["title"]
        new_ver = remote["version"] + 1
        remote["body"] = content
        remote["title"] = final_title
        remote["version"] = new_ver
        return {"title": final_title, "version": new_ver}

    def create_doc(self, parent_id, title, body):
        self.create_calls.append({"parent_id": int(parent_id), "title": title, "body": body})
        cid = self.create_id
        self.create_id += 1
        return {"doc_id": cid, "title": title, "version": 1}


class TestTitleAndPaths(unittest.TestCase):
    def test_derive_title_skips_code_fences(self):
        md = (
            "[toc]\n\n"
            "### 简要描述\n\n"
            "```bash\n"
            "# 启动本地服务\n"
            "go run main.go\n"
            "```\n\n"
            "~~~python\n"
            "# Python 注释不是标题\n"
            "print(1)\n"
            "~~~\n"
        )
        self.assertIsNone(sync_iwiki.derive_title_from_md(md))

    def test_derive_title_finds_real_h1_after_fence(self):
        md = "```sh\n# fake\n```\n\n# 真正的标题\n正文\n"
        self.assertEqual(sync_iwiki.derive_title_from_md(md), "真正的标题")

    def test_expand_targets_dir_abs_and_exclude_tests(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gp = root / "docs" / "gameplay"
            (gp / "postman").mkdir(parents=True)
            for name in ("a_api_doc.md", "b_api_doc.md", "test_cases.md", "cases.detailed.md", "test_cases.tested.md"):
                (gp / name).write_text("hi", encoding="utf-8")
            (gp / "postman" / "notes.md").write_text("skip", encoding="utf-8")

            # 目录 + --exclude-tests
            got = sync_iwiki.expand_targets(
                [str(gp)],
                project_root=str(root),
                exclude_patterns=list(sync_iwiki.TEST_EXCLUDE_PATTERNS),
            )
            self.assertEqual(got, ["docs/gameplay/a_api_doc.md", "docs/gameplay/b_api_doc.md"])

            # 绝对路径归一化为相对路径
            got_abs = sync_iwiki.expand_targets([str(gp / "a_api_doc.md")], project_root=str(root))
            self.assertEqual(got_abs, ["docs/gameplay/a_api_doc.md"])


class TestSyncSafetyAndCreate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs").mkdir()
        self.doc_rel = "docs/api.md"
        (self.root / self.doc_rel).write_text("# 本地标题\n内容 v2\n", encoding="utf-8")
        self.p_save_map = mock.patch.object(sync_iwiki, "save_mapping")
        self.p_save_state = mock.patch.object(sync_iwiki, "save_state")
        self.p_save_map.start()
        self.p_save_state.start()

    def tearDown(self):
        self.p_save_map.stop()
        self.p_save_state.stop()
        self.tmp.cleanup()

    def test_skip_when_remote_content_identical(self):
        client = FakeClient(remote_docs={
            100: {"doc_id": 100, "title": "远端原标题", "version": 4, "last_modifier": "alice", "body": "# 本地标题\r\n内容 v2"}
        })
        mapping = {"demo/docs/api.md": 100}
        state = {}
        r = sync_iwiki.sync_one(
            client, self.doc_rel, mapping, state,
            non_interactive=True, project_root=str(self.root), project_name="demo",
        )
        self.assertEqual(r["status"], "skipped")
        self.assertEqual(len(client.sync_calls), 0)
        self.assertEqual(state["demo/docs/api.md"]["remote_version"], 4)

    def test_preserves_remote_title_by_default(self):
        client = FakeClient(remote_docs={
            100: {"doc_id": 100, "title": "远端原标题", "version": 2, "last_modifier": "bob", "body": "旧内容"}
        })
        mapping = {"demo/docs/api.md": 100}
        state = {"demo/docs/api.md": {"remote_version": 2}}
        r = sync_iwiki.sync_one(
            client, self.doc_rel, mapping, state,
            non_interactive=True, project_root=str(self.root), project_name="demo",
        )
        self.assertEqual(r["status"], "synced")
        self.assertIsNone(client.sync_calls[0]["title"])
        self.assertEqual(r["title"], "远端原标题")

    def test_conflict_guard_blocks_unless_force(self):
        client = FakeClient(remote_docs={
            100: {"doc_id": 100, "title": "远端原标题", "version": 5, "last_modifier": "teammate", "body": "同事改过的内容"}
        })
        mapping = {"demo/docs/api.md": 100}
        state = {"demo/docs/api.md": {"remote_version": 3}}

        r1 = sync_iwiki.sync_one(
            client, self.doc_rel, mapping, state,
            non_interactive=True, force=False, project_root=str(self.root), project_name="demo",
        )
        self.assertEqual(r1["status"], "failed")
        self.assertEqual(len(client.sync_calls), 0)

        r2 = sync_iwiki.sync_one(
            client, self.doc_rel, mapping, state,
            non_interactive=True, force=True, project_root=str(self.root), project_name="demo",
        )
        self.assertEqual(r2["status"], "synced")
        self.assertEqual(len(client.sync_calls), 1)

    def test_refuses_fuzzy_search_blind_overwrite(self):
        client = FakeClient(search_docs=[{"contentid": 777, "title": "本地标题（旧版备份）"}])
        mapping, state = {}, {}
        r = sync_iwiki.sync_one(
            client, self.doc_rel, mapping, state,
            non_interactive=True, project_root=str(self.root), project_name="demo",
        )
        self.assertEqual(r["status"], "failed")
        self.assertNotIn("demo/docs/api.md", mapping)

    def test_create_doc_with_parent_id(self):
        client = FakeClient(create_id=8888001)
        mapping, state = {}, {}
        r = sync_iwiki.sync_one(
            client, self.doc_rel, mapping, state,
            parent_id=8000430831, non_interactive=True,
            project_root=str(self.root), project_name="demo",
        )
        self.assertEqual(r["status"], "created")
        self.assertEqual(r["doc_id"], 8888001)
        self.assertEqual(mapping["demo/docs/api.md"], 8888001)
        self.assertEqual(client.create_calls[0]["parent_id"], 8000430831)
        self.assertEqual(client.create_calls[0]["title"], "本地标题")

    def test_status_online_and_offline(self):
        client = FakeClient(remote_docs={
            100: {"doc_id": 100, "title": "API", "version": 3, "last_modifier": "alice", "body": "# 本地标题\n内容 v1\n"}
        })
        mapping = {"demo/docs/api.md": 100}
        state = {"demo/docs/api.md": {"remote_version": 2, "sha256": sync_iwiki.content_sha256("# 本地标题\n内容 v2\n"), "synced_at": "2026-12-08"}}

        r_online = sync_iwiki.check_one_status(
            client, self.doc_rel, mapping, state, show_diff=True,
            project_root=str(self.root), project_name="demo",
        )
        self.assertEqual(r_online["status"], "remote_conflict")
        self.assertIn("-内容 v1", r_online["diff"])
        self.assertIn("+内容 v2", r_online["diff"])

        r_offline = sync_iwiki.check_one_status(
            None, self.doc_rel, mapping, state, offline=True,
            project_root=str(self.root), project_name="demo",
        )
        self.assertEqual(r_offline["status"], "synced_offline")

    def test_markdown_summary_format(self):
        table = sync_iwiki.format_markdown_summary([
            {"file": "docs/a.md", "status": "synced", "doc_id": 101, "title": "A 文档", "version": 2},
            {"file": "docs/b.md", "status": "created", "doc_id": 102, "title": "B 文档", "version": 1},
        ])
        self.assertIn("| `docs/a.md` | 已更新 | v2 | [A 文档](https://iwiki.tencent.com/p/101) |", table)
        self.assertIn("| `docs/b.md` | 已新建 | v1 | [B 文档](https://iwiki.tencent.com/p/102) |", table)


class TestLoginHelpers(unittest.TestCase):
    def test_cookie_domain_priority(self):
        cookies = [
            {"domain": ".woa.com", "name": "sid", "value": "woa_old"},
            {"domain": ".tencent.com", "name": "sid", "value": "tencent_mid"},
            {"domain": "iwiki.tencent.com", "name": "sid", "value": "iwiki_fresh"},
            {"domain": ".tencent.com", "name": "ksid", "value": "k_val"},
            {"domain": "example.com", "name": "junk", "value": "ignore"},
        ]
        header = login_iwiki.build_cookie_header(cookies)
        self.assertIn("sid=iwiki_fresh", header)
        self.assertIn("ksid=k_val", header)
        self.assertNotIn("woa_old", header)
        self.assertNotIn("junk", header)

    def test_case_insensitive_auth_error_detection(self):
        self.assertTrue(sync_iwiki.is_auth_error("非 JSON 响应 (HTTP 200): <!doctype html><link href='/odc-login/favicon.svg'>"))
        self.assertTrue(sync_iwiki.is_auth_error("Cookie 已失效或已过期（重定向至登录页），请运行 login_iwiki.py 刷新"))
        self.assertTrue(sync_iwiki.is_auth_error("HTTP 302 Found"))
        self.assertTrue(sync_iwiki.is_auth_error("code=Auth.Forbidden"))
        self.assertFalse(sync_iwiki.is_auth_error("Connection refused"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
