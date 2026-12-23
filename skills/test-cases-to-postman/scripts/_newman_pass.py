"""Shared Newman pass/fail checks for pipeline gates."""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load_run(json_path: Path) -> dict:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    return raw.get("run", raw)


def newman_failure_summary(run: dict) -> str | None:
    """Return human-readable reason if run failed; None if all passed."""
    stats = run.get("stats") or {}
    parts: list[str] = []

    assertions = stats.get("assertions") or {}
    a_failed = int(assertions.get("failed") or 0)
    if a_failed:
        parts.append(f"断言 {a_failed} 个失败")

    requests = stats.get("requests") or {}
    r_failed = int(requests.get("failed") or 0)
    if r_failed:
        parts.append(f"请求 {r_failed} 个失败")

    for ex in run.get("executions") or []:
        failed = [a for a in (ex.get("assertions") or []) if a.get("error")]
        if failed:
            name = (ex.get("item") or {}).get("name", "?")
            parts.append(f"step「{name}」{len(failed)} 个断言失败")
            break

    if not parts and not _executions_all_ok(run):
        parts.append("存在未通过的 step")

    return "；".join(parts) if parts else None


def _executions_all_ok(run: dict) -> bool:
    for ex in run.get("executions") or []:
        if ex.get("requestError"):
            return False
        for a in ex.get("assertions") or []:
            if a.get("error"):
                return False
    return True


def ensure_newman_passed(json_path: Path, *, label: str = "Newman") -> None:
    if not json_path.is_file():
        sys.exit(f"❌ {label}：找不到报告 {json_path}（需先跑步骤①）")
    try:
        run = load_run(json_path)
    except (json.JSONDecodeError, OSError) as e:
        sys.exit(f"❌ {label}：无法解析 {json_path.name}（{e}）")

    reason = newman_failure_summary(run)
    if reason:
        sys.exit(
            f"❌ {label} 未全部通过（{reason}），已中止后续步骤。\n"
            f"   请修复接口/断言后重跑；产物仍保留在 {json_path.parent}/"
        )
