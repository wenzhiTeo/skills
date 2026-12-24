#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sync_iwiki.py — 同步本地 markdown 文档到腾讯 iWiki（多项目全局支持）

核心能力：
  - 全局映射表 ~/.codebuddy/iwiki_mapping.json（{project_name}/{relative_path} → doc_id）
  - 本地同步状态 ~/.codebuddy/iwiki_state.json（记录 sha256 / remote_version / synced_at）
  - 自动识别 Git 仓库与 Worktree 主仓库名，支持相对路径、绝对路径、目录递归展开与 --exclude 过滤
  - --status / --diff：在线对比远端正文与版本（Cookie 过期自动降级离线检查）
  - 防误写保护：跳过代码块标题提取、默认保留远端原标题、禁止模糊搜索盲选第一条、内容无变化跳过发布、
    远端被他人修改时冲突拦截（需 --force 显式覆盖）、非交互环境不阻塞 input()
  - --parent-id：支持在指定父文档下直接新建 iWiki 文档并自动注册映射
  - 批量同步后自动输出可复制的 Markdown 链接汇总表
"""

import argparse
import difflib
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

# ---------------------------------------------------------------------------
# 全局配置与常量
# ---------------------------------------------------------------------------

BASE_URL = "https://iwiki.tencent.com/tencent/api/v2"
SPACE_SEARCH_URL = "https://iwiki.tencent.com/tencent/api/doc/space/search"
DEFAULT_SPACE_ID = 6000018315
DEFAULT_TIMEOUT = 15
WRITE_RATE_INTERVAL = 0.4  # iWiki 建议 <= 2.5 req/s

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)

GLOBAL_MAPPING_FILE = os.path.expanduser("~/.codebuddy/iwiki_mapping.json")
GLOBAL_STATE_FILE = os.path.expanduser("~/.codebuddy/iwiki_state.json")
GLOBAL_CONFIG_FILE = os.path.expanduser("~/.codebuddy/iwiki_config.json")
SKILL_MAPPING_FILE = os.path.join(SKILL_DIR, "iwiki_mapping.json")
UA_FILE = os.path.expanduser("~/.iwiki_user_agent")
COOKIE_FILE = os.path.expanduser("~/.iwiki_cookie")
DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

SKIP_DIR_NAMES = frozenset({".git", "node_modules", "postman", ".playwright-cli", "__pycache__"})
TEST_EXCLUDE_PATTERNS = (
    "test_cases*.md",
    "cases.detailed.md",
    "*.tested.md",
    "*/postman/*",
    "postman/*",
)


# ---------------------------------------------------------------------------
# 项目与环境探测
# ---------------------------------------------------------------------------

def get_project_info(start_dir=None):
    """探测所在项目根目录与主仓库名（支持 git worktree 归并至主仓库）。"""
    cwd = os.path.abspath(start_dir or os.getcwd())
    d = cwd
    git_path = None
    root = cwd
    while True:
        target = os.path.join(d, ".git")
        if os.path.exists(target):
            git_path = target
            root = d
            break
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent

    if not git_path:
        return root, os.path.basename(root)

    if os.path.isfile(git_path):
        try:
            with open(git_path, "r", encoding="utf-8") as f:
                line = f.readline().strip()
                if line.startswith("gitdir:"):
                    gitdir = line[7:].strip()
                    parts = gitdir.split("/.git/worktrees/")
                    if len(parts) == 2:
                        return root, os.path.basename(parts[0])
        except Exception:
            pass

    return root, os.path.basename(root)


PROJECT_ROOT, PROJECT_NAME = get_project_info()


def get_user_agent():
    if os.path.exists(UA_FILE):
        try:
            with open(UA_FILE, "r", encoding="utf-8") as f:
                ua = f.read().strip()
                if ua:
                    return ua
        except Exception:
            pass
    return DEFAULT_UA


def get_cookie():
    cookie = os.environ.get("IWIKI_COOKIE", "").strip()
    if not cookie and os.path.exists(COOKIE_FILE):
        try:
            with open(COOKIE_FILE, "r", encoding="utf-8") as f:
                cookie = f.read().strip()
        except Exception:
            pass
    return cookie


def is_auth_error(msg):
    """大小写不敏感判断错误是否属于 Cookie 过期 / 鉴权拦截。"""
    low = str(msg or "").lower()
    markers = (
        "odc-login", "<!doctype html", "<html", "302", "auth.forbidden",
        "http 401", "http 403", "cookie 已失效", "已过期", "鉴权失败", "重定向至登录页",
    )
    return any(m in low for m in markers)


# ---------------------------------------------------------------------------
# 映射表、状态表与项目配置
# ---------------------------------------------------------------------------

def load_json_file(path, default=None):
    if default is None:
        default = {}
    if not os.path.exists(path):
        return dict(default)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else dict(default)
    except Exception:
        return dict(default)


def load_mapping(project_root=None, project_name=None):
    proj_root = project_root or PROJECT_ROOT
    proj_name = project_name or PROJECT_NAME
    mapping = {}
    if os.path.exists(GLOBAL_MAPPING_FILE):
        mapping.update(load_json_file(GLOBAL_MAPPING_FILE))
    elif os.path.exists(SKILL_MAPPING_FILE):
        mapping.update(load_json_file(SKILL_MAPPING_FILE))

    # 兼容项目本地的历史 mapping（scripts/iwiki/iwiki_mapping.json）
    local_file = os.path.join(proj_root, "scripts", "iwiki", "iwiki_mapping.json")
    if os.path.exists(local_file):
        for k, v in load_json_file(local_file).items():
            pref_key = f"{proj_name}/{k}" if not k.startswith(f"{proj_name}/") else k
            if pref_key not in mapping:
                mapping[pref_key] = v
    return mapping


def save_mapping(mapping):
    os.makedirs(os.path.dirname(GLOBAL_MAPPING_FILE), exist_ok=True)
    with open(GLOBAL_MAPPING_FILE, "w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")

    # 保持 skill 目录软链指向全局唯一映射表，避免双份文件漂移
    try:
        if os.path.isdir(os.path.dirname(SKILL_MAPPING_FILE)):
            if os.path.islink(SKILL_MAPPING_FILE):
                if os.path.realpath(SKILL_MAPPING_FILE) != os.path.realpath(GLOBAL_MAPPING_FILE):
                    os.unlink(SKILL_MAPPING_FILE)
                    os.symlink(GLOBAL_MAPPING_FILE, SKILL_MAPPING_FILE)
            elif not os.path.exists(SKILL_MAPPING_FILE):
                os.symlink(GLOBAL_MAPPING_FILE, SKILL_MAPPING_FILE)
    except Exception:
        pass


def load_state():
    return load_json_file(GLOBAL_STATE_FILE)


def save_state(state):
    os.makedirs(os.path.dirname(GLOBAL_STATE_FILE), exist_ok=True)
    with open(GLOBAL_STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")


def resolve_space_id(cli_space_id=None, project_name=None):
    """按优先级解析 space_id：CLI 参数 > 环境变量 > iwiki_config.json > 默认值。"""
    if cli_space_id is not None:
        return int(cli_space_id)
    env_val = os.environ.get("IWIKI_SPACE_ID", "").strip()
    if env_val.isdigit():
        return int(env_val)
    cfg = load_json_file(GLOBAL_CONFIG_FILE)
    proj = project_name or PROJECT_NAME
    spaces = cfg.get("spaces", {})
    if isinstance(spaces, dict) and proj in spaces:
        return int(spaces[proj])
    if "default_space_id" in cfg:
        return int(cfg["default_space_id"])
    return DEFAULT_SPACE_ID


# ---------------------------------------------------------------------------
# 内容规范化、哈希与标题提取
# ---------------------------------------------------------------------------

def normalize_markdown(text):
    """统一换行与末尾换行，用于判断本地与远端正文是否一致。"""
    if text is None:
        return ""
    return text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


def content_sha256(text):
    return hashlib.sha256(normalize_markdown(text).encode("utf-8")).hexdigest()


def derive_title_from_md(content):
    """提取 Markdown 一级标题（跳过 fenced 代码块，避免把代码注释误判为标题）。"""
    in_fence = False
    fence_char = ""
    fence_len = 0
    for raw_line in content.splitlines():
        stripped = raw_line.strip()
        m = re.match(r"^(`{3,}|~{3,})", stripped)
        if m:
            marker = m.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and stripped == marker:
                in_fence = False
            continue
        if in_fence:
            continue
        if stripped.startswith("# ") and len(stripped) > 2:
            return stripped[2:].strip()
    return None


def default_doc_title(filepath, content):
    """新建文档时的默认标题：优先 H1，否则取文件名去扩展名。"""
    return derive_title_from_md(content) or os.path.splitext(os.path.basename(filepath))[0]


def extract_body_text(body_resp):
    """兼容 iWiki doc/body 常见返回结构，提取 Markdown 正文字符串。"""
    if not isinstance(body_resp, dict):
        return ""
    data = body_resp.get("data")
    if isinstance(data, str):
        return data
    if isinstance(data, dict):
        for key in ("body", "content", "markdown", "md"):
            val = data.get(key)
            if isinstance(val, str):
                return val
    return ""


# ---------------------------------------------------------------------------
# 路径归一化、目录展开与排除过滤
# ---------------------------------------------------------------------------

def normalize_repo_path(filepath, project_root=None):
    """将相对路径或绝对路径统一归一化为相对 project_root 的 POSIX 路径。"""
    proj_root = os.path.abspath(project_root or PROJECT_ROOT)
    expanded = os.path.expanduser(filepath)
    abs_path = os.path.abspath(expanded) if os.path.isabs(expanded) else os.path.abspath(os.path.join(os.getcwd(), expanded))
    if not os.path.exists(abs_path):
        # 兼容从子目录调用但传入的是相对 project_root 的路径
        candidate = os.path.abspath(os.path.join(proj_root, expanded))
        if os.path.exists(candidate):
            abs_path = candidate
    try:
        rel = os.path.relpath(abs_path, proj_root)
    except ValueError:
        rel = abs_path
    if rel.startswith(".."):
        return abs_path.replace(os.sep, "/"), abs_path
    return rel.replace(os.sep, "/").lstrip("./"), abs_path


def matches_exclude(rel_path, exclude_patterns):
    if not exclude_patterns:
        return False
    norm = rel_path.replace(os.sep, "/").lstrip("./")
    base = os.path.basename(norm)
    for pat in exclude_patterns:
        if fnmatch.fnmatch(base, pat) or fnmatch.fnmatch(norm, pat):
            return True
    return False


def expand_targets(raw_targets, project_root=None, exclude_patterns=None):
    """展开文件/目录列表为归一化后的相对路径列表，保留顺序并去重。"""
    proj_root = os.path.abspath(project_root or PROJECT_ROOT)
    excludes = list(exclude_patterns or [])
    result = []
    seen = set()

    for target in raw_targets:
        rel, abs_path = normalize_repo_path(target, project_root=proj_root)
        if os.path.isdir(abs_path):
            collected = []
            for cur_root, dirs, files in os.walk(abs_path):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIR_NAMES and not d.startswith("."))
                for fname in sorted(files):
                    if not fname.endswith(".md"):
                        continue
                    full = os.path.join(cur_root, fname)
                    sub_rel, _ = normalize_repo_path(full, project_root=proj_root)
                    if not matches_exclude(sub_rel, excludes):
                        collected.append(sub_rel)
            for item in collected:
                if item not in seen:
                    seen.add(item)
                    result.append(item)
        else:
            if not matches_exclude(rel, excludes) and rel not in seen:
                seen.add(rel)
                result.append(rel)

    return result


def get_changed_md_files(project_root=None, since=None):
    """获取当前项目有变更的 .md 文件（含工作区修改、暂存、未追踪新文件，及可选 --since 区间）。"""
    proj_root = project_root or PROJECT_ROOT
    found = []
    seen = set()

    def _add(p):
        p = p.strip().strip('"').lstrip("./")
        if p.endswith(".md") and os.path.isfile(os.path.join(proj_root, p)) and p not in seen:
            seen.add(p)
            found.append(p)

    # 1. 工作区/暂存相对 HEAD 的变更
    diff_cmd = ["git", "diff", "--name-only", since if since else "HEAD"]
    res = subprocess.run(diff_cmd, capture_output=True, text=True, cwd=proj_root)
    if res.returncode == 0:
        for line in res.stdout.splitlines():
            _add(line)

    # 2. 未追踪的新 .md 文件（修复旧版 git diff HEAD 漏掉新文件的问题）
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "--", "*.md"],
        capture_output=True, text=True, cwd=proj_root,
    )
    if untracked.returncode == 0:
        for line in untracked.stdout.splitlines():
            _add(line)

    return found


def extract_doc_id_from_url(s):
    s = str(s or "").strip()
    if s.isdigit():
        return int(s)
    m = re.search(r"/p/(\d+)", s)
    if m:
        return int(m.group(1))
    return None


def read_file_content(filepath, project_root=None):
    proj_root = project_root or PROJECT_ROOT
    full = filepath if os.path.isabs(filepath) else os.path.join(proj_root, filepath)
    if not os.path.isfile(full):
        return None
    with open(full, "r", encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
# iWiki API 客户端
# ---------------------------------------------------------------------------

class IWikiClient:
    def __init__(self, cookie, user_agent=None, timeout=DEFAULT_TIMEOUT):
        self.cookie = cookie
        self.user_agent = user_agent or get_user_agent()
        self.timeout = timeout

    def _request(self, method, path, body=None, full_url=None, referer=None):
        url = full_url or f"{BASE_URL}/{path}"
        if referer is None:
            m = re.search(r"id=(\d+)", path or "")
            ref_id = m.group(1) if m else ""
            referer = f"https://iwiki.tencent.com/p/{ref_id}/edit" if ref_id else "https://iwiki.tencent.com"
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/plain, */*",
            "Cookie": self.cookie,
            "Origin": "https://iwiki.tencent.com",
            "Referer": referer,
            "User-Agent": self.user_agent,
            "X-Requested-With": "XMLHttpRequest",
        }
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    if is_auth_error(raw):
                        raise RuntimeError("Cookie 已失效或已过期（重定向至登录页），请运行 login_iwiki.py 刷新")
                    raise RuntimeError(f"非 JSON 响应 (HTTP {resp.status}): {raw[:200]}")
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            if e.code in (401, 403) or is_auth_error(err_body):
                raise RuntimeError(f"鉴权失败 (HTTP {e.code})，Cookie 可能已过期，请运行 login_iwiki.py 刷新")
            raise RuntimeError(f"HTTP {e.code} {e.reason}: {err_body[:300]}")

    def get_current_user(self):
        return self._request("GET", "user/current")

    def get_metadata(self, doc_id):
        return self._request("GET", f"doc/detail/metadata?id={int(doc_id)}")

    def get_body(self, doc_id):
        return self._request("GET", f"doc/body?id={int(doc_id)}")

    def enter_edit(self, doc_id):
        return self._request("GET", f"doc/edit/enter?id={int(doc_id)}")

    def save_draft(self, doc_id, title, content, doc_version):
        return self._request("POST", "draft", {
            "docid": int(doc_id),
            "title": title,
            "draft_content": content,
            "doc_version": doc_version,
        })

    def publish(self, doc_id, title, body, version, force=False):
        return self._request("POST", "doc/save", {
            "id": int(doc_id),
            "title": title,
            "body": body,
            "version": version,
            "force": force,
        })

    def delete_draft(self, doc_id):
        return self._request("DELETE", f"draft?docid={int(doc_id)}")

    def create_doc(self, parent_id, title, body):
        """在指定父文档下新建 Markdown 文档（POST /tencent/api/v2/doc/create）。"""
        resp = self._request("POST", "doc/create", {
            "title": title,
            "parentId": int(parent_id),
            "type": "markdown",
            "contentType": "MD",
            "body": body,
        }, referer=f"https://iwiki.tencent.com/p/{int(parent_id)}")
        if resp.get("code") != "Ok":
            raise RuntimeError(f"新建文档失败: {resp}")
        new_id = resp.get("data", {}).get("id")
        if not new_id:
            raise RuntimeError(f"新建文档返回缺少 id: {resp}")
        return {"doc_id": int(new_id), "title": title, "version": 1}

    def search(self, title, space_id=DEFAULT_SPACE_ID, limit=20, doc_id=None):
        body = {
            "title": title,
            "space_id": int(space_id),
            "start": 0,
            "limit": limit,
        }
        if doc_id is not None:
            body["doc_id"] = int(doc_id)
        referer = f"https://iwiki.tencent.com/p/{doc_id}" if doc_id else "https://iwiki.tencent.com"
        return self._request("POST", "", body=body, full_url=SPACE_SEARCH_URL, referer=referer)

    def find_doc_by_title(self, title, space_id=DEFAULT_SPACE_ID):
        """按标题搜索文档，仅精确匹配才自动返回 doc_id，返回 (exact_id, candidates)。"""
        resp = self.search(title, space_id=space_id)
        if resp.get("code") != "Ok":
            return None, []
        docs = resp.get("data", {}).get("docs", [])
        target = title.strip()
        for d in docs:
            if (d.get("title") or "").strip() == target:
                return d.get("contentid"), docs
        return None, docs

    def fetch_remote_doc(self, doc_id):
        """拉取远端元数据 + 正文，供 status/diff/冲突保护使用。"""
        doc_id = int(doc_id)
        meta_resp = self.get_metadata(doc_id)
        if meta_resp.get("code") != "Ok":
            raise RuntimeError(f"获取元数据失败: {meta_resp}")
        meta = meta_resp.get("data") or {}
        body_resp = self.get_body(doc_id)
        if body_resp.get("code") != "Ok":
            raise RuntimeError(f"获取正文失败: {body_resp}")
        return {
            "doc_id": doc_id,
            "title": meta.get("title", "Untitled"),
            "version": meta.get("version", 0),
            "last_modifier": meta.get("last_modifier", ""),
            "update_time": meta.get("update_time") or meta.get("modify_time") or "",
            "body": extract_body_text(body_resp),
        }

    def sync(self, doc_id, content, title=None, force=False):
        doc_id = int(doc_id)
        meta_resp = self.get_metadata(doc_id)
        if meta_resp.get("code") != "Ok":
            raise RuntimeError(f"获取元数据失败: {meta_resp}")
        meta = meta_resp.get("data") or {}
        final_title = title if title is not None else meta.get("title", "Untitled")
        version = meta.get("version", 0)

        self.enter_edit(doc_id)
        draft_resp = self.save_draft(doc_id, final_title, content, version)
        if draft_resp.get("code") != "Ok":
            raise RuntimeError(f"存草稿失败: {draft_resp}")

        pub_resp = self.publish(doc_id, final_title, content, version, force=force)
        if pub_resp.get("code") != "Ok":
            raise RuntimeError(f"发布失败: {pub_resp}")

        try:
            self.delete_draft(doc_id)
        except Exception:
            pass

        new_version = (pub_resp.get("data") or {}).get("version") or (version + 1)
        return {"title": final_title, "version": new_version}


# ---------------------------------------------------------------------------
# 状态检查与 Diff
# ---------------------------------------------------------------------------

def check_one_status(client, filepath, mapping, state, show_diff=False, offline=False,
                     project_root=None, project_name=None):
    proj_root = project_root or PROJECT_ROOT
    proj_name = project_name or PROJECT_NAME
    content = read_file_content(filepath, project_root=proj_root)
    key = f"{proj_name}/{filepath}"
    doc_id = mapping.get(key) or mapping.get(filepath)

    if content is None:
        return {"file": filepath, "doc_id": doc_id, "status": "missing_local", "detail": "本地文件不存在"}
    if not doc_id:
        return {"file": filepath, "doc_id": None, "status": "unregistered", "detail": "未在映射表注册"}

    local_hash = content_sha256(content)
    rec = state.get(key) or {}

    if offline or client is None:
        rec_hash = rec.get("sha256")
        if rec_hash and rec_hash == local_hash:
            return {
                "file": filepath,
                "doc_id": int(doc_id),
                "status": "synced_offline",
                "detail": f"本地与上次同步快照一致（{rec.get('synced_at', '时间未知')}，未校验远端）",
            }
        if rec_hash and rec_hash != local_hash:
            return {
                "file": filepath,
                "doc_id": int(doc_id),
                "status": "local_changed_offline",
                "detail": "本地自上次同步后有修改（离线判定）",
            }
        return {
            "file": filepath,
            "doc_id": int(doc_id),
            "status": "registered_unverified",
            "detail": "已注册映射（无本地快照且未连远端校验）",
        }

    remote = client.fetch_remote_doc(doc_id)
    remote_norm = normalize_markdown(remote["body"])
    local_norm = normalize_markdown(content)

    if remote_norm == local_norm:
        return {
            "file": filepath,
            "doc_id": int(doc_id),
            "status": "synced",
            "version": remote["version"],
            "title": remote["title"],
            "detail": f"v{remote['version']} · {remote['title']}",
        }

    rec_ver = rec.get("remote_version")
    conflict = rec_ver is not None and remote["version"] > rec_ver
    status = "remote_conflict" if conflict else "local_changed"
    modifier = remote.get("last_modifier") or "未知"
    detail = f"远端 v{remote['version']}（修改人: {modifier}）"
    if conflict:
        detail += f" > 上次同步 v{rec_ver}"

    diff_text = ""
    if show_diff:
        diff_lines = list(difflib.unified_diff(
            remote_norm.splitlines(keepends=True),
            local_norm.splitlines(keepends=True),
            fromfile=f"iwiki:{doc_id} (v{remote['version']})",
            tofile=f"local:{filepath}",
            n=2,
        ))
        diff_text = "".join(diff_lines)

    return {
        "file": filepath,
        "doc_id": int(doc_id),
        "status": status,
        "version": remote["version"],
        "title": remote["title"],
        "detail": detail,
        "diff": diff_text,
    }


def run_status(client, files, mapping, state, show_diff=False, offline=False,
               project_root=None, project_name=None):
    proj_root = project_root or PROJECT_ROOT
    proj_name = project_name or PROJECT_NAME

    if not files:
        # 未指定文件时，默认检查当前项目在映射表中登记的全部文档
        prefix = f"{proj_name}/"
        files = [k[len(prefix):] for k in sorted(mapping.keys()) if k.startswith(prefix)]
        if not files:
            print(f"当前项目 [{proj_name}] 在映射表中暂无已注册文档。")
            return 0

    mode_note = "离线模式（Cookie 未就绪或指定 --offline）" if (offline or client is None) else "在线对比远端正文"
    print(f"项目: {proj_name} ({proj_root})")
    print(f"检查范围: {len(files)} 个文件 · {mode_note}\n")

    icons = {
        "synced": "✅ 已同步",
        "synced_offline": "✅ 本地未变(离线)",
        "local_changed": "⚠ 待推送(本地有变)",
        "local_changed_offline": "⚠ 本地有变(离线)",
        "remote_conflict": "🔀 冲突(远端已更新)",
        "unregistered": "❓ 未注册",
        "registered_unverified": "ℹ 已注册(未拉远端)",
        "missing_local": "✗ 本地缺失",
    }

    has_pending = False
    for fp in files:
        try:
            r = check_one_status(
                client, fp, mapping, state,
                show_diff=show_diff, offline=offline,
                project_root=proj_root, project_name=proj_name,
            )
        except Exception as e:
            if is_auth_error(e) and not offline:
                print(f"  ⚠ Cookie 已失效，自动切换离线检查（完整比对请先运行 login_iwiki.py）\n")
                offline = True
                client = None
                r = check_one_status(
                    None, fp, mapping, state,
                    show_diff=False, offline=True,
                    project_root=proj_root, project_name=proj_name,
                )
            else:
                print(f"  ✗ {fp}: {e}")
                has_pending = True
                continue

        tag = icons.get(r["status"], r["status"])
        link = f"https://iwiki.tencent.com/p/{r['doc_id']}" if r["doc_id"] else "—"
        print(f"  {tag:<18} {fp}")
        print(f"                     {link}  ({r['detail']})")
        if r.get("diff"):
            print(r["diff"])
        if r["status"] in ("local_changed", "local_changed_offline", "remote_conflict", "unregistered", "missing_local"):
            has_pending = True

    return 1 if has_pending else 0


# ---------------------------------------------------------------------------
# 单文件同步
# ---------------------------------------------------------------------------

def record_sync_state(state, key, doc_id, content, version, title):
    state[key] = {
        "doc_id": int(doc_id),
        "sha256": content_sha256(content),
        "remote_version": int(version),
        "title": title,
        "synced_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    save_state(state)


def sync_one(client, filepath, mapping, state, *, doc_id=None, parent_id=None, title=None,
             sync_title=False, dry_run=False, force=False, non_interactive=False,
             space_id=DEFAULT_SPACE_ID, project_root=None, project_name=None):
    """同步单个 Markdown 文件，返回 dict 结果（status: synced/created/skipped/dry_run/failed）。"""
    proj_root = project_root or PROJECT_ROOT
    proj_name = project_name or PROJECT_NAME

    content = read_file_content(filepath, project_root=proj_root)
    if content is None:
        print(f"  ✗ 文件不存在: {filepath}（在项目根目录 {proj_root} 下）")
        return {"file": filepath, "status": "failed", "reason": "文件不存在"}

    key = f"{proj_name}/{filepath}"

    if doc_id is None:
        doc_id = mapping.get(key) or mapping.get(filepath)

    # 1. 新建文档分支：未绑定 doc_id 且显式传了 --parent-id
    if doc_id is None and parent_id is not None:
        new_title = title or default_doc_title(filepath, content)
        if dry_run:
            print(f"  [DRY RUN] [{proj_name}] {filepath} → 将在 parent_id={parent_id} 下新建「{new_title}」({len(content)} bytes)")
            return {"file": filepath, "status": "dry_run", "doc_id": None, "title": new_title}
        created = client.create_doc(parent_id, new_title, content)
        new_id = created["doc_id"]
        mapping[key] = new_id
        save_mapping(mapping)
        record_sync_state(state, key, new_id, content, created["version"], new_title)
        print(f"  ✓ [新建] [{proj_name}] {filepath} → https://iwiki.tencent.com/p/{new_id} (title={new_title}, v{created['version']})")
        return {"file": filepath, "status": "created", "doc_id": new_id, "title": new_title, "version": created["version"]}

    # 2. 自动精确标题搜索（禁止模糊命中静默覆盖）
    if doc_id is None and client is not None:
        md_title = derive_title_from_md(content)
        if md_title:
            try:
                exact_id, candidates = client.find_doc_by_title(md_title, space_id=space_id)
                if exact_id:
                    doc_id = exact_id
                    print(f"  🔍 精确匹配标题 \"{md_title}\" → doc_id={doc_id}")
                elif candidates:
                    print(f"  ⚠ 搜索 \"{md_title}\" 未精确命中，以下为相似候选（为防误覆盖已拒绝自动选择）：")
                    for d in candidates[:5]:
                        print(f"     - {d.get('contentid')}  {d.get('title')}  https://iwiki.tencent.com/p/{d.get('contentid')}")
            except Exception as e:
                print(f"  ⚠ 自动搜索失败（{e}）")

    # 3. 仍无 doc_id：交互或非交互安全退出
    if doc_id is None:
        if non_interactive or not sys.stdin.isatty():
            print(f"  ✗ 未注册映射: [{proj_name}] {filepath}")
            print(f"    请传 --doc-id <ID> 绑定已有文档，或传 --parent-id <父ID> 新建文档")
            return {"file": filepath, "status": "failed", "reason": "未注册映射（非交互模式）"}
        print(f"  ⚠ 映射表中没有 [{proj_name}] {filepath}，请提供 iWiki 文档 ID 或 URL（直接回车跳过）:")
        user_input = input("    doc_id / URL: ").strip()
        if not user_input:
            print(f"  → 跳过 {filepath}")
            return {"file": filepath, "status": "skipped", "reason": "用户跳过"}
        doc_id = extract_doc_id_from_url(user_input)
        if doc_id is None:
            print(f"  ✗ 无法解析 doc_id: {user_input}")
            return {"file": filepath, "status": "failed", "reason": "doc_id 无法解析"}

    doc_id = int(doc_id)
    if dry_run:
        print(f"  [DRY RUN] [{proj_name}] {filepath} → https://iwiki.tencent.com/p/{doc_id} ({len(content)} bytes)")
        return {"file": filepath, "status": "dry_run", "doc_id": doc_id}

    # 4. 标题策略：默认保留远端原标题；仅显式 --title 或 --sync-title 时更新标题
    effective_title = title
    if effective_title is None and sync_title:
        effective_title = derive_title_from_md(content)

    # 5. 发布前拉取远端校验：内容无变化跳过、远端被他人更新则冲突拦截
    remote = client.fetch_remote_doc(doc_id)
    remote_same = normalize_markdown(remote["body"]) == normalize_markdown(content)
    title_same = effective_title is None or effective_title == remote["title"]
    if remote_same and title_same and not force:
        mapping[key] = doc_id
        save_mapping(mapping)
        record_sync_state(state, key, doc_id, content, remote["version"], remote["title"])
        print(f"  ⏭ 内容无变化，跳过发布: [{proj_name}] {filepath} → https://iwiki.tencent.com/p/{doc_id} (v{remote['version']})")
        return {"file": filepath, "status": "skipped", "doc_id": doc_id, "title": remote["title"], "version": remote["version"]}

    rec = state.get(key) or {}
    rec_ver = rec.get("remote_version")
    if not force and rec_ver is not None and remote["version"] > rec_ver and not remote_same:
        modifier = remote.get("last_modifier") or "未知"
        print(f"  🔀 冲突拦截: [{proj_name}] {filepath} → https://iwiki.tencent.com/p/{doc_id}")
        print(f"     远端已更新至 v{remote['version']}（修改人: {modifier}，上次本地同步为 v{rec_ver}）")
        print(f"     请先运行 --status --diff {filepath} 核对差异，确认覆盖请加 --force")
        return {"file": filepath, "status": "failed", "doc_id": doc_id, "reason": f"远端冲突 v{remote['version']}"}

    result = client.sync(doc_id, content, title=effective_title, force=force)
    mapping[key] = doc_id
    save_mapping(mapping)
    record_sync_state(state, key, doc_id, content, result["version"], result["title"])

    print(f"  ✓ [{proj_name}] {filepath} → https://iwiki.tencent.com/p/{doc_id} (title={result['title']}, v{result['version']})")
    return {
        "file": filepath,
        "status": "synced",
        "doc_id": doc_id,
        "title": result["title"],
        "version": result["version"],
    }


def format_markdown_summary(results):
    """生成可粘贴进群聊/评审的 Markdown 链接汇总表。"""
    rows = [r for r in results if r.get("doc_id") and r.get("status") in ("synced", "created", "skipped")]
    if not rows:
        return ""
    status_label = {"synced": "已更新", "created": "已新建", "skipped": "无变化"}
    lines = [
        "| 本地文档 | 状态 | 版本 | iWiki 链接 |",
        "|----------|------|------|------------|",
    ]
    for r in rows:
        ver = f"v{r['version']}" if r.get("version") is not None else "-"
        url = f"https://iwiki.tencent.com/p/{r['doc_id']}"
        title = r.get("title") or os.path.basename(r["file"])
        lines.append(f"| `{r['file']}` | {status_label.get(r['status'], r['status'])} | {ver} | [{title}]({url}) |")
    return "\n".join(lines)


def try_auto_login():
    """Cookie 缺失或过期时自动拉起 login_iwiki.py 刷新登录态。"""
    login_script = os.path.join(SCRIPT_DIR, "login_iwiki.py")
    print("› 检测到 Cookie 缺失或过期，自动启动 login_iwiki.py 刷新登录态...\n")
    proc = subprocess.run([sys.executable, login_script])
    return proc.returncode == 0


# ---------------------------------------------------------------------------
# CLI 入口
# ---------------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(description="同步 markdown 文档到腾讯 iWiki（多项目全局支持）")
    parser.add_argument("files", nargs="*", help="要同步的文件或目录路径（支持相对/绝对路径）")
    parser.add_argument("--changed", action="store_true", help="自动扫描当前项目有变更及未追踪的 *.md 文件")
    parser.add_argument("--since", default=None, help="配合变更扫描，指定 git 起始引用（如 HEAD~1、main）")
    parser.add_argument("--exclude", action="append", default=[], help="排除文件名或路径通配符（可多次传入）")
    parser.add_argument("--exclude-tests", action="store_true", help="快捷排除 Postman/测试用例相关 md（test_cases*.md 等）")
    parser.add_argument("--doc-id", type=int, default=None, help="手动指定 iWiki doc_id（仅限单文件）")
    parser.add_argument("--parent-id", type=int, default=None, help="未注册文档时在该父节点 ID 下自动新建 iWiki 子文档")
    parser.add_argument("--title", default=None, help="显式指定/覆盖文档标题")
    parser.add_argument("--sync-title", action="store_true", help="用本地 Markdown H1 覆盖远端原标题（默认保留远端原标题）")
    parser.add_argument("--space-id", type=int, default=None, help=f"搜索空间 ID（默认读取配置或 {DEFAULT_SPACE_ID}）")
    parser.add_argument("--dry-run", action="store_true", help="只打印目标与映射，不实际写入")
    parser.add_argument("--force", action="store_true", help="忽略内容一致跳过与远端冲突保护，强制覆盖发布")
    parser.add_argument("--non-interactive", action="store_true", help="非交互模式：未命中映射不等待 input() 直接报错")
    parser.add_argument("--auto-login", action="store_true", help="Cookie 缺失或过期时自动拉起 login_iwiki.py")
    parser.add_argument("--status", action="store_true", help="检查本地与远端同步状态（不写入）")
    parser.add_argument("--diff", action="store_true", help="配合 --status 输出远端与本地的 unified diff")
    parser.add_argument("--offline", action="store_true", help="配合 --status 仅用本地快照做离线检查")
    parser.add_argument("--list", action="store_true", help="列出全局已注册的映射")
    parser.add_argument("--search", default=None, help="按标题搜索空间内文档，返回 doc_id 列表")
    parser.add_argument("--summary-md", action="store_true", help="即使只同步单篇也打印 Markdown 链接汇总表")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    exclude_patterns = list(args.exclude)
    if args.exclude_tests:
        exclude_patterns.extend(TEST_EXCLUDE_PATTERNS)

    space_id = resolve_space_id(args.space_id, PROJECT_NAME)
    mapping = load_mapping()
    state = load_state()

    # --list
    if args.list:
        if not mapping:
            print(f"全局映射表为空（尚未注册任何文档）\n配置文件: {GLOBAL_MAPPING_FILE}")
            return 0
        print(f"全局映射表已注册 {len(mapping)} 个映射 (路径: {GLOBAL_MAPPING_FILE}):\n")
        grouped = {}
        for k, doc_id in sorted(mapping.items()):
            proj, sub = k.split("/", 1) if "/" in k else ("(历史/未归类)", k)
            grouped.setdefault(proj, []).append((sub, doc_id))
        for proj, items in sorted(grouped.items()):
            print(f"📦 项目: {proj}")
            for sub, doc_id in items:
                print(f"   {sub} → https://iwiki.tencent.com/p/{doc_id}")
            print()
        return 0

    # --search
    if args.search:
        cookie = get_cookie()
        if not cookie and args.auto_login and try_auto_login():
            cookie = get_cookie()
        if not cookie:
            print(f"✗ 未找到 Cookie，请先运行: python3 {os.path.join(SCRIPT_DIR, 'login_iwiki.py')}")
            return 1
        client = IWikiClient(cookie)
        resp = client.search(args.search, space_id=space_id)
        if resp.get("code") != "Ok":
            print(f"搜索失败: {resp}")
            return 1
        docs = resp.get("data", {}).get("docs", [])
        total = resp.get("data", {}).get("total", 0)
        print(f"搜索 \"{args.search}\"（space_id={space_id}）→ {total} 个结果:\n")
        for d in docs:
            cid = d.get("contentid")
            t = d.get("title", "(无标题)")
            print(f"  {cid}  {t}")
            print(f"    → https://iwiki.tencent.com/p/{cid}")
        return 0

    # 收集目标文件（支持文件、目录、--changed、--since）
    raw_targets = list(args.files)
    if args.changed or args.since:
        raw_targets.extend(get_changed_md_files(since=args.since))
    files = expand_targets(raw_targets, exclude_patterns=exclude_patterns)

    # --status / --diff
    if args.status or args.diff:
        cookie = "" if args.offline else get_cookie()
        if not cookie and not args.offline and args.auto_login and try_auto_login():
            cookie = get_cookie()
        client = IWikiClient(cookie) if cookie else None
        return run_status(
            client, files, mapping, state,
            show_diff=args.diff, offline=args.offline,
        )

    if not files:
        if args.changed or args.since:
            print(f"当前项目 [{PROJECT_NAME}] 未检测到符合条件的变更 .md 文档。")
            return 0
        parser.print_help()
        return 0

    if args.doc_id is not None and len(files) > 1:
        print(f"✗ --doc-id 仅支持单个文件（当前展开了 {len(files)} 个文件，为防互相覆盖已中止）")
        return 1

    cookie = get_cookie()
    if not cookie and not args.dry_run:
        if args.auto_login and try_auto_login():
            cookie = get_cookie()
        if not cookie:
            print("✗ 未找到 Cookie")
            print(f"  方式 1（推荐）：python3 {os.path.join(SCRIPT_DIR, 'login_iwiki.py')}")
            print("  方式 2（手动）：export IWIKI_COOKIE='sid=xxx; ksid=xxx; ...'")
            return 1

    client = IWikiClient(cookie) if cookie else None
    print(f"当前项目: {PROJECT_NAME} ({PROJECT_ROOT})")
    print(f"准备同步 {len(files)} 个文件{'（DRY RUN）' if args.dry_run else ''}\n")

    results = []
    retried_login = False
    for idx, filepath in enumerate(files):
        if idx > 0 and not args.dry_run:
            time.sleep(WRITE_RATE_INTERVAL)
        try:
            r = sync_one(
                client, filepath, mapping, state,
                doc_id=args.doc_id, parent_id=args.parent_id, title=args.title,
                sync_title=args.sync_title, dry_run=args.dry_run, force=args.force,
                non_interactive=args.non_interactive, space_id=space_id,
            )
            results.append(r)
        except Exception as e:
            if is_auth_error(e) and args.auto_login and not retried_login:
                retried_login = True
                if try_auto_login():
                    client = IWikiClient(get_cookie())
                    try:
                        r = sync_one(
                            client, filepath, mapping, state,
                            doc_id=args.doc_id, parent_id=args.parent_id, title=args.title,
                            sync_title=args.sync_title, dry_run=args.dry_run, force=args.force,
                            non_interactive=args.non_interactive, space_id=space_id,
                        )
                        results.append(r)
                        print()
                        continue
                    except Exception as e2:
                        e = e2
            print(f"  ✗ {filepath}: {e}")
            results.append({"file": filepath, "status": "failed", "reason": str(e)})
        print()

    ok_n = sum(1 for r in results if r["status"] in ("synced", "created", "dry_run"))
    skip_n = sum(1 for r in results if r["status"] == "skipped")
    fail_n = sum(1 for r in results if r["status"] == "failed")
    print(f"完成: {ok_n} 同步/新建, {skip_n} 无变化跳过, {fail_n} 失败")

    if not args.dry_run and (args.summary_md or len(results) > 1):
        md_table = format_markdown_summary(results)
        if md_table:
            print("\n📋 Markdown 链接汇总（可直接复制）：\n")
            print(md_table)

    return 1 if fail_n else 0


if __name__ == "__main__":
    sys.exit(main())
