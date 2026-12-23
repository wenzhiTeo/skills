"""Shared Newman report + test_cases.md parsing (phase B/C)."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

STEP_ID_RE = re.compile(r"\[([A-Z]+-\d+[a-z]?)\]")
BASE_CASE_RE = re.compile(r"^([A-Z]+-\d+)")
CASE_HEADER_RE = re.compile(r"^###\s+([A-Z]+-\d+)\s*(.*)$")
SECTION_HEADER_RE = re.compile(r"^##\s+(.+)$")


def step_id_from_name(name: str) -> str:
    m = STEP_ID_RE.search(name)
    return m.group(1) if m else name.strip()


def base_case_id(step_id: str) -> str:
    m = BASE_CASE_RE.match(step_id)
    return m.group(1) if m else step_id


def load_run(path: Path) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw.get("run", raw)


def _assertion_error(a: dict) -> str:
    err = a.get("error") or {}
    msg = err.get("message") or err.get("test") or str(err)
    assertion = a.get("assertion") or ""
    return f"{assertion}: {msg}".strip(": ")


def summarize_steps(run: dict) -> tuple[dict[str, dict], dict[str, dict], dict]:
    per_step: dict[str, dict] = {}
    per_case: dict[str, dict] = defaultdict(
        lambda: {
            "passed": 0,
            "total": 0,
            "steps": [],
            "failed_steps": [],
            "fail_msgs": [],
        }
    )

    for ex in run.get("executions", []):
        name = ex.get("item", {}).get("name", "")
        sid = step_id_from_name(name)
        assertions = ex.get("assertions") or []
        total = len(assertions)
        failed = [a for a in assertions if a.get("error")]
        passed = total - len(failed)
        req_err = ex.get("requestError")
        ok = not failed and not req_err

        per_step[sid] = {
            "name": name,
            "passed": passed,
            "total": total,
            "ok": ok,
            "fail_msgs": [_assertion_error(a) for a in failed],
        }

        cid = base_case_id(sid)
        bucket = per_case[cid]
        bucket["passed"] += passed
        bucket["total"] += total
        bucket["steps"].append(sid)
        if not ok:
            bucket["failed_steps"].append(sid)
            bucket["fail_msgs"].extend(per_step[sid]["fail_msgs"])

    stats = run.get("stats", {})
    return per_step, dict(per_case), stats


def parse_cases_from_md(text: str) -> list[dict]:
    lines = text.splitlines()
    cases: list[dict] = []
    current_section = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        sec = SECTION_HEADER_RE.match(line)
        if sec and not line.startswith("###"):
            current_section = sec.group(1).strip()
            i += 1
            continue
        hdr = CASE_HEADER_RE.match(line)
        if hdr:
            cid, title = hdr.group(1), hdr.group(2).strip()
            body: list[str] = []
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if CASE_HEADER_RE.match(nxt) or (
                    SECTION_HEADER_RE.match(nxt) and not nxt.startswith("###")
                ):
                    break
                body.append(nxt)
                i += 1
            cases.append(
                {
                    "id": cid,
                    "title": title,
                    "section": current_section,
                    "body": body,
                }
            )
            continue
        i += 1
    return cases


def run_duration_seconds(run: dict, stats: dict) -> float:
    timings = run.get("timings", {})
    duration_ms = timings.get("completed", 0) - timings.get("started", 0)
    if duration_ms <= 0:
        duration_ms = stats.get("duration", 0)
    duration_s = duration_ms / 1000 if duration_ms > 1000 else duration_ms
    if duration_s > 1000:
        duration_s /= 1000
    return float(duration_s)
