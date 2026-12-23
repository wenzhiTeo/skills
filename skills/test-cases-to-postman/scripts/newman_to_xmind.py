#!/usr/bin/env python3
"""Newman JSON + test_cases.tested.md → test_cases.tested.xmind (deterministic phase C)."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from _newman_parse import (
    base_case_id,
    load_run,
    parse_cases_from_md,
    run_duration_seconds,
    summarize_steps,
)
from _workdir import resolve_workdir

DETAIL_GROUP = "【用例详情】"
SCREENSHOT_ENVS = ("【测试环境】", "【预发布】", "【正式】")
EXPECT_RE = re.compile(r"^- \*\*期望\*\*：(.+)$")
HOW_RE = re.compile(r"^- \*\*怎么测\*\*：(.+)$")
DEVIATION_ROW_RE = re.compile(r"^\|\s*([A-Z]+-\d+)\s*\|")
API_PATH_RE = re.compile(r"`(?:GET|POST|PUT|PATCH|DELETE)\s+(/api/[^`\s]+)`")


def parse_args():
    p = argparse.ArgumentParser(description="Newman JSON → test_cases.tested.xmind")
    p.add_argument("--workdir", default="")
    p.add_argument("--json", default="postman/newman-report.json")
    p.add_argument("--tested-md", default="test_cases.tested.md")
    p.add_argument("--detailed", default="cases.detailed.md")
    p.add_argument("--output", default="test_cases.tested.xmind")
    p.add_argument("--module-title", default="", help="脑图根标题（默认从 tested.md 首行推断）")
    return p.parse_args()


def extract_field(body: list[str], pattern: re.Pattern[str]) -> str:
    for line in body:
        m = pattern.match(line.strip())
        if m:
            return m.group(1).strip()
    return ""


def parse_deviations(detailed_text: str) -> list[str]:
    if "## 契约偏差清单" not in detailed_text:
        return []
    section = detailed_text.split("## 契约偏差清单", 1)[1]
    if "##" in section:
        section = section.split("\n##", 1)[0]
    items: list[str] = []
    for line in section.splitlines():
        line = line.strip()
        if not line.startswith("|") or line.startswith("|---") or "编号" in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) >= 3 and cells[0] and not cells[0].startswith("-"):
            items.append(f"⚠️ {cells[0]}：{cells[2]} → {cells[3] if len(cells) > 3 else ''}".rstrip())
    return items[:12]


def parse_manual_cases(detailed_text: str, per_case: dict) -> list[str]:
    manual: list[str] = []
    if "不纳入" in detailed_text or "人工" in detailed_text:
        for case_id in re.findall(r"([A-Z]+-\d+).*?(?:不纳入|人工|MANUAL)", detailed_text):
            if case_id not in per_case:
                manual.append(f"[{case_id}] 见 cases.detailed.md（未纳入 newman）")
    for case in parse_cases_from_md(detailed_text):
        body = "\n".join(case["body"])
        if "不纳入" in body or "MANUAL" in body.upper():
            if case["id"] not in per_case:
                manual.append(f"[{case['id']}] {case['title']}")
    # dedupe preserve order
    seen: set[str] = set()
    out: list[str] = []
    for item in manual:
        key = item.split("]", 1)[0] + "]"
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def case_status_label(case_id: str, bucket: dict | None) -> str:
    if not bucket or not bucket.get("steps"):
        return "⚠️ 未跑"
    if bucket.get("failed_steps"):
        return f"❌ FAIL（{bucket['passed']}/{bucket['total']}）"
    return f"✅ PASS（{bucket['passed']}/{bucket['total']}）"


def build_case_node(case: dict, per_case: dict[str, dict]) -> tuple:
    cid = case["id"]
    bucket = per_case.get(cid)
    status = case_status_label(cid, bucket)
    short_title = case["title"].split("　")[-1].strip() or case["title"]
    title = f"[{cid}] {short_title}  {status}"

    expect = extract_field(case["body"], EXPECT_RE)
    how = extract_field(case["body"], HOW_RE)
    if not expect:
        expect = "见 test_cases.md / cases.detailed.md"
    if not how:
        how = "见 cases.detailed.md"
    elif bucket and len(bucket.get("steps", [])) > 1:
        how = f"{how}（steps: {', '.join(bucket['steps'])}）"

    detail_children: list[tuple] = [
        (f"期望：{expect}", []),
        (f"方法：{how}", []),
    ]
    if bucket and bucket.get("failed_steps"):
        msg = bucket["fail_msgs"][0] if bucket["fail_msgs"] else "断言失败"
        if len(msg) > 180:
            msg = msg[:177] + "..."
        detail_children.append((f"失败：{msg}", []))
    elif not bucket or not bucket.get("steps"):
        detail_children.append(("结果：⏭ 未纳入 newman 或 collection 无 step", []))

    children: list[tuple] = [(DETAIL_GROUP, detail_children)]
    for env in SCREENSHOT_ENVS:
        children.append((env, [("（待补截图）", [])]))
    return (title, children)


def section_result_label(case_ids: list[str], per_case: dict[str, dict]) -> str:
    pass_n = sum(
        1
        for cid in case_ids
        if per_case.get(cid, {}).get("steps") and not per_case.get(cid, {}).get("failed_steps")
    )
    manual_n = sum(1 for cid in case_ids if cid not in per_case or not per_case.get(cid, {}).get("steps"))
    run_n = len(case_ids) - manual_n
    if manual_n and run_n:
        return f"{pass_n}/{run_n} PASS · {manual_n} 未跑/人工"
    if pass_n == len(case_ids):
        return f"{pass_n}/{len(case_ids)} PASS"
    fail_n = run_n - pass_n
    return f"{pass_n}/{run_n} PASS" + (f" / {fail_n} FAIL" if fail_n else "")


def infer_api_target(detailed_text: str) -> str:
    m = API_PATH_RE.search(detailed_text)
    return m.group(1) if m else ""


def build_tree(
    cases: list[dict],
    per_case: dict[str, dict],
    stats: dict,
    run: dict,
    *,
    root_title: str,
    detailed_text: str,
) -> tuple:
    assertions = stats.get("assertions", {})
    a_total = assertions.get("total", 0)
    a_failed = assertions.get("failed", 0)
    a_pass = a_total - a_failed
    step_count = len(run.get("executions", []))
    duration = run_duration_seconds(run, stats)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    passed_cases = sum(
        1 for c in cases if per_case.get(c["id"], {}).get("steps") and not per_case.get(c["id"], {}).get("failed_steps")
    )
    fail_cases = sum(1 for c in cases if per_case.get(c["id"], {}).get("failed_steps"))
    manual_cases = sum(1 for c in cases if c["id"] not in per_case or not per_case[c["id"]].get("steps"))

    root = (
        f"{root_title}（{passed_cases} PASS / {fail_cases} FAIL / {manual_cases} 未跑或人工 / 共 {len(cases)} 条）"
    )

    overview = (
        f"【跑测总览】{now} / {duration:.1f}s",
        [
            (f"断言 {a_pass}/{a_total} PASS；newman {step_count} step", []),
            (f"目标：{infer_api_target(detailed_text) or '见 cases.detailed.md'}", []),
            ("产物：cases.detailed.md · gen_collection.py · postman/collection.json", []),
            ("阶段 C：newman_to_xmind.py 自动生成（无需手写 TREE）", []),
            ("用例节点：【用例详情】+ 三环境截图位", []),
        ],
    )

    children: list[tuple] = [overview]

    deviations = parse_deviations(detailed_text)
    if deviations:
        children.append(("【关键发现 · 契约偏差】", [(d, []) for d in deviations]))

    sections: dict[str, list[dict]] = defaultdict(list)
    for case in cases:
        sections[case["section"]].append(case)

    for section, sec_cases in sections.items():
        ids = [c["id"] for c in sec_cases]
        sec_label = section.split("·")[0].strip() if "·" in section else section
        node_title = f"【{sec_label}】{section_result_label(ids, per_case)}"
        case_nodes = [build_case_node(c, per_case) for c in sec_cases]
        children.append((node_title, case_nodes))

    manual = parse_manual_cases(detailed_text, per_case)
    if manual:
        children.append(("【推荐人工复测】", [(m, []) for m in manual]))

    children.append(
        (
            "【备注 · 边界声明】",
            [
                ("只验后端接口；UI / 跳转 / 前端竞态由前端 + E2E 覆盖", []),
                ("执行真相源：gen_collection.py（必提交 git）", []),
                ("截图：run --stage d + run_profiles.local.json", []),
                ("原 test_cases.md 不动；本 xmind 由 newman-report.json 生成", []),
            ],
        )
    )

    return (root, children)


def build_topic(node: tuple) -> dict:
    title, children = node
    topic = {"id": uuid.uuid4().hex, "title": title}
    if children:
        topic["children"] = {"attached": [build_topic(c) for c in children]}
    return topic


def infer_root_title(tested_text: str, module_title: str) -> str:
    if module_title.strip():
        return module_title.strip()
    first = tested_text.splitlines()[0].lstrip("#").strip()
    first = first.replace("（已跑测版）", "").replace("（冒烟版 · 大方向）", "").strip()
    return first or "测试用例 · 已跑测版"


def write_xmind(out_path: Path, sheet_title: str, tree: tuple) -> None:
    sheet = {
        "id": uuid.uuid4().hex,
        "class": "sheet",
        "title": sheet_title,
        "rootTopic": build_topic(tree),
        "topicPositioning": "fixed",
        "topicOverlapping": "overlap",
        "theme": {"id": uuid.uuid4().hex, "map": {"properties": {}}},
    }
    manifest = {
        "file-entries": {
            "content.json": {},
            "metadata.json": {},
            "Thumbnails/thumbnail.png": {},
        },
    }
    now_ms = int(time.time() * 1000)
    metadata = {
        "creator": {"name": "test-cases-to-postman newman_to_xmind", "version": "1.0"},
        "create_time": now_ms,
        "modify_time": now_ms,
    }
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("content.json", json.dumps([sheet], ensure_ascii=False, indent=2))
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))


def main():
    args = parse_args()
    base = resolve_workdir(args.workdir or None)
    json_path = base / args.json
    tested_path = base / args.tested_md
    detailed_path = base / args.detailed
    out_path = base / args.output

    if not json_path.is_file():
        sys.exit(f"❌ 缺少 {json_path}（先 tc2postman run --stage b）")
    if not tested_path.is_file():
        sys.exit(f"❌ 缺少 {tested_path}")

    run = load_run(json_path)
    _, per_case, stats = summarize_steps(run)
    tested_text = tested_path.read_text(encoding="utf-8")
    detailed_text = detailed_path.read_text(encoding="utf-8") if detailed_path.is_file() else ""
    cases = parse_cases_from_md(tested_text)
    if not cases:
        sys.exit("❌ test_cases.tested.md 未解析到 ### 用例")

    root_title = infer_root_title(tested_text, args.module_title)
    tree = build_tree(cases, per_case, stats, run, root_title=root_title, detailed_text=detailed_text)

    assertions = stats.get("assertions", {})
    a_failed = assertions.get("failed", 0)
    a_pass = assertions.get("total", 0) - a_failed
    sheet_title = f"{root_title} · {datetime.now().strftime('%Y-%m-%d')} / {a_pass} PASS / {a_failed} FAIL"

    write_xmind(out_path, sheet_title, tree)
    print(f"✅ XMind 已生成: {out_path}")
    print(f"   用例 {len(cases)} 条；newman step {len(run.get('executions', []))} 个")


if __name__ == "__main__":
    main()
