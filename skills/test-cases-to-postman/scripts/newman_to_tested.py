#!/usr/bin/env python3
"""Convert Newman JSON report → test_cases.tested.md (deterministic phase B)."""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from _newman_parse import (
    load_run,
    parse_cases_from_md,
    run_duration_seconds,
    summarize_steps,
)
from _workdir import resolve_workdir

RESULT_LINE_RE = re.compile(r"^- \*\*测试结果\*\*：.*$", re.MULTILINE)


def parse_args():
    p = argparse.ArgumentParser(description="Newman JSON → test_cases.tested.md")
    p.add_argument("--workdir", default="", help="Test module directory (default: cwd)")
    p.add_argument("--json", default="postman/newman-report.json")
    p.add_argument("--source", default="test_cases.md", help="Base markdown when creating")
    p.add_argument("--output", default="test_cases.tested.md")
    p.add_argument(
        "--mode",
        choices=("update", "create"),
        default="",
        help="update=只改测试结果/总览；create=从 source 重建（默认：有 output 则 update）",
    )
    return p.parse_args()


def _assertion_error(a: dict) -> str:
    err = a.get("error") or {}
    msg = err.get("message") or err.get("test") or str(err)
    assertion = a.get("assertion") or ""
    return f"{assertion}: {msg}".strip(": ")


def format_case_result(case: dict) -> str:
    passed, total = case["passed"], case["total"]
    if case["failed_steps"]:
        detail = case["fail_msgs"][0] if case["fail_msgs"] else "断言失败"
        if len(detail) > 200:
            detail = detail[:197] + "..."
        return (
            f"- **测试结果**：❌ **FAIL**（{passed}/{total} 断言通过，"
            f"失败 step: {', '.join(case['failed_steps'])}）\n"
            f"- **失败详情**：{detail}"
        )
    return f"- **测试结果**：✅ **PASS**（{passed}/{total} 断言通过）"


def build_summary_table(cases: list[dict], per_case: dict[str, dict]) -> str:
    sections: dict[str, list[str]] = defaultdict(list)
    for c in cases:
        sections[c["section"]].append(c["id"])

    rows = []
    total_pass = total_fail = 0
    for section, ids in sections.items():
        pass_n = sum(1 for cid in ids if not per_case.get(cid, {}).get("failed_steps"))
        fail_n = len(ids) - pass_n
        total_pass += pass_n
        total_fail += fail_n
        if len(ids) == 1:
            rng = ids[0]
        else:
            rng = f"{ids[0]} ~ {ids[-1]}"
        result = f"{pass_n} PASS" if fail_n == 0 else f"{pass_n} PASS / **{fail_n} FAIL**"
        rows.append(f"| {section.split('·')[0].strip()} | {len(ids)} | {rng} | {result} |")

    table = [
        "## 用例汇总表",
        "",
        "| 分类 | 数量 | 编号范围 | 跑测结果 |",
        "|---|---|---|---|",
        *rows,
        f"| **合计** | **{len(cases)}** | — | **{total_pass} PASS / {total_fail} FAIL** |",
        "",
    ]
    return "\n".join(table)


def build_run_overview(stats: dict, run: dict) -> str:
    assertions = stats.get("assertions", {})
    a_total = assertions.get("total", 0)
    a_failed = assertions.get("failed", 0)
    a_pass = a_total - a_failed
    duration_s = run_duration_seconds(run, stats)

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    step_count = len(run.get("executions", []))

    lines = [
        "## 跑测总览",
        "",
        f"- **执行时间**：{now} / {duration_s:.1f}s",
        f"- **断言总数**：{a_total}（{a_pass} PASS / {a_failed} FAIL）",
        f"- **Newman step 数**：{step_count}",
        "",
        "> 详细测试方法见 `cases.detailed.md`；失败 step 见上方各用例 **失败详情**。",
        "",
    ]
    return "\n".join(lines)


def strip_result_lines(body: list[str]) -> list[str]:
    out: list[str] = []
    skip_next_fail = False
    for line in body:
        if RESULT_LINE_RE.match(line):
            skip_next_fail = False
            continue
        if skip_next_fail and line.startswith("- **失败详情**"):
            continue
        if line.startswith("- **失败详情**"):
            continue
        out.append(line)
    return out


def render_case_block(case: dict, per_case: dict[str, dict]) -> list[str]:
    cid = case["id"]
    lines = [f"### {cid}　{case['title']}"]
    body = strip_result_lines(case["body"])
    lines.extend(body)
    if not any("**测试方法**" in ln for ln in body):
        lines.append("- **测试方法**：见 `cases.detailed.md`")
    result = per_case.get(cid)
    if result:
        lines.append(format_case_result(result))
    else:
        lines.append("- **测试结果**：⚠️ **未跑**（collection 中无对应 step）")
    lines.append("")
    return lines


def render_tested_md(
    cases: list[dict],
    per_case: dict[str, dict],
    stats: dict,
    run: dict,
    *,
    header_text: str,
    footer_text: str,
) -> str:
    if not cases:
        sys.exit("❌ 未解析到 ### 用例标题（期望格式：### T-01 标题）")

    header = _build_header(header_text, stats, run, len(run.get("executions", [])))

    out: list[str] = [header, "---", ""]
    current_section = ""
    for case in cases:
        if case["section"] != current_section:
            current_section = case["section"]
            out.append(f"## {current_section}")
            out.append("")
        out.extend(render_case_block(case, per_case))

    out.append(build_summary_table(cases, per_case))
    out.append(build_run_overview(stats, run))
    out.append(footer_text)
    return "\n".join(out).rstrip() + "\n"


def create_tested_md(source_text: str, per_case: dict[str, dict], stats: dict, run: dict) -> str:
    cases = parse_cases_from_md(source_text)
    return render_tested_md(
        cases,
        per_case,
        stats,
        run,
        header_text=source_text,
        footer_text=_build_footer(source_text),
    )


def update_tested_md(existing: str, per_case: dict[str, dict], stats: dict, run: dict) -> str:
    cases = parse_cases_from_md(existing)
    for case in cases:
        case["body"] = strip_result_lines(case["body"])
    return render_tested_md(
        cases,
        per_case,
        stats,
        run,
        header_text=existing,
        footer_text=_build_footer(existing),
    )


def _run_meta_line(stats: dict, run: dict) -> str:
    assertions = stats.get("assertions", {})
    a_total = assertions.get("total", 0)
    a_failed = assertions.get("failed", 0)
    a_pass = a_total - a_failed
    step_count = len(run.get("executions", []))
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    return (
        f"> **本次跑测**：{now} / newman / "
        f"{step_count} step / **{a_pass} PASS / {a_failed} FAIL**"
    )


def _build_header(source_text: str, stats: dict, run: dict, step_count: int) -> str:
    title_line = source_text.splitlines()[0] if source_text else "# 测试用例（已跑测版）"
    if "已跑测" not in title_line:
        title_line = title_line.replace("（冒烟版）", "（已跑测版）").replace(
            "测试用例", "测试用例（已跑测版）", 1
        )

    meta_lines = []
    for line in source_text.splitlines()[1:20]:
        if line.startswith(">") and "需求来源" not in line and "本次跑测" not in line:
            if "tc2postman" in line or "跑测产物" in line or "自动生成" in line:
                continue
            meta_lines.append(line)
        if line.strip() == "---":
            break

    assertions = stats.get("assertions", {})
    a_failed = assertions.get("failed", 0)
    a_pass = assertions.get("total", 0) - a_failed

    header = [title_line, ""]
    header.extend(meta_lines)
    header.append(
        "> 本文件由 `tc2postman run --stage b` 自动生成/更新；原 `test_cases.md` 不动。"
    )
    header.append(
        f"> **跑测产物**：`postman/collection.json`（{step_count} 个 newman step）"
        " + `cases.detailed.md`（细化版用例）"
    )
    header.append(_run_meta_line(stats, run))
    return "\n".join(header)


def _build_footer(source_text: str) -> str:
    if "## 备注" in source_text:
        idx = source_text.index("## 备注")
        return source_text[idx:].rstrip()
    return (
        "## 备注\n\n"
        "1. 本文件由 Newman 跑测结果自动生成；契约偏差、产品对齐说明请在门 1 阶段写入 `cases.detailed.md` 后手工补充。\n"
        "2. 推荐人工复测条目见 `cases.detailed.md` 中 `{manual}` 标记。\n"
    )


def main():
    args = parse_args()
    base = resolve_workdir(args.workdir or None)
    json_path = base / args.json
    output_path = base / args.output
    source_path = base / args.source

    if not json_path.is_file():
        sys.exit(f"❌ 找不到 Newman JSON: {json_path}（先 run_newman.py 或 tc2postman run --stage b）")

    run = load_run(json_path)
    _, per_case, stats = summarize_steps(run)

    mode = args.mode or ("update" if output_path.is_file() else "create")
    if mode == "update" and output_path.is_file():
        existing = output_path.read_text(encoding="utf-8")
        content = update_tested_md(existing, per_case, stats, run)
    else:
        if not source_path.is_file():
            sys.exit(f"❌ create 模式需要 {source_path}")
        source = source_path.read_text(encoding="utf-8")
        content = create_tested_md(source, per_case, stats, run)

    output_path.write_text(content, encoding="utf-8")
    passed_cases = sum(1 for c in per_case.values() if not c["failed_steps"])
    failed_cases = len(per_case) - passed_cases
    print(f"✅ {output_path.name}（{mode}）")
    print(f"   用例 {passed_cases} PASS / {failed_cases} FAIL；step 映射 {len(per_case)} 条")

    from _newman_pass import ensure_newman_passed

    ensure_newman_passed(json_path, label="步骤① Newman")


if __name__ == "__main__":
    main()
