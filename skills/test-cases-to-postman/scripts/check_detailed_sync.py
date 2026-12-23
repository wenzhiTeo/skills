#!/usr/bin/env python3
"""Check cases.detailed.md step ids/paths vs postman collection (anti-drift)."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from _newman_parse import STEP_ID_RE, step_id_from_name
from _workdir import resolve_workdir

CURL_FENCE_START = re.compile(r"^```curl\s*\{[^}]*id:\s*([A-Za-z0-9-]+)")
PATH_FROM_POST_RE = re.compile(
    r"curl\s+-X\s+\w+\s+'\{\{baseUrl\}\}(/[^']+)'",
    re.IGNORECASE,
)


def parse_args():
    p = argparse.ArgumentParser(description="cases.detailed.md ↔ collection.json sync check")
    p.add_argument("--workdir", default="")
    p.add_argument("--detailed", default="cases.detailed.md")
    p.add_argument("--collection", default="postman/collection.json")
    p.add_argument("--gen", default="gen_collection.py", help="collection 缺失时从 py 解析 step 名")
    return p.parse_args()


def normalize_path(path: str) -> str:
    p = path.strip().rstrip("/")
    if not p.startswith("/"):
        p = "/" + p
    return p


def parse_detailed_steps(text: str) -> list[tuple[str, str]]:
    steps: list[tuple[str, str]] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = CURL_FENCE_START.match(lines[i].strip())
        if not m:
            i += 1
            continue
        sid = m.group(1)
        path = ""
        i += 1
        while i < len(lines) and not lines[i].strip().startswith("```"):
            pm = PATH_FROM_POST_RE.search(lines[i])
            if pm:
                path = normalize_path(pm.group(1))
            i += 1
        if path:
            steps.append((sid, path))
        if i < len(lines) and lines[i].strip().startswith("```"):
            i += 1
    return steps


def parse_collection_steps(path: Path) -> list[tuple[str, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    steps: list[tuple[str, str]] = []
    for item in data.get("item", []):
        name = item.get("name", "")
        sid = step_id_from_name(name)
        url = item.get("request", {}).get("url", {})
        parts = url.get("path") or []
        if parts:
            rel = "/" + "/".join(str(p) for p in parts)
        else:
            raw = url.get("raw", "")
            m = re.search(r"\{\{baseUrl\}\}(/[^\s?]+)", raw)
            rel = normalize_path(m.group(1)) if m else ""
        steps.append((sid, rel))
    return steps


def parse_gen_collection_steps(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [m.group(1) for m in STEP_ID_RE.finditer(text)]


def compare(
    detailed: list[tuple[str, str]],
    collection: list[tuple[str, str]],
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    d_ids = [s[0] for s in detailed]
    c_ids = [s[0] for s in collection]

    if d_ids != c_ids:
        errors.append(
            f"step 顺序/数量不一致：detailed {len(d_ids)} 个 {d_ids}；"
            f"collection {len(c_ids)} 个 {c_ids}"
        )

    n = min(len(detailed), len(collection))
    for i in range(n):
        d_id, d_path = detailed[i]
        c_id, c_path = collection[i]
        if d_id != c_id:
            errors.append(f"第 {i + 1} 步 id 不一致：detailed={d_id} collection={c_id}")
        if d_path and c_path and d_path != c_path:
            errors.append(
                f"[{d_id}] path 不一致：detailed={d_path} collection={c_path}"
            )

    detailed_set = set(d_ids)
    collection_set = set(c_ids)
    only_d = sorted(detailed_set - collection_set)
    only_c = sorted(collection_set - detailed_set)
    if only_d:
        warnings.append(f"仅在 detailed 出现：{', '.join(only_d)}")
    if only_c:
        warnings.append(f"仅在 collection 出现：{', '.join(only_c)}")

    return errors, warnings


def main():
    args = parse_args()
    base = resolve_workdir(args.workdir or None)
    detailed_path = base / args.detailed
    collection_path = base / args.collection
    gen_path = base / args.gen

    if not detailed_path.is_file():
        sys.exit(f"❌ 缺少 {detailed_path}")

    detailed = parse_detailed_steps(detailed_path.read_text(encoding="utf-8"))
    if not detailed:
        sys.exit(f"❌ {detailed_path.name} 未解析到 curl step（期望 ```curl {{id: ...}}）")

    if collection_path.is_file():
        collection = parse_collection_steps(collection_path)
        source = collection_path.name
    elif gen_path.is_file():
        ids = parse_gen_collection_steps(gen_path)
        collection = [(sid, "") for sid in ids]
        source = f"{gen_path.name}（仅 step id，无 path）"
        print(f"  ⚠️  无 {collection_path.name}，回退解析 {gen_path.name}")
    else:
        sys.exit(f"❌ 需要 {collection_path} 或 {gen_path}")

    errors, warnings = compare(detailed, collection)

    print(f"🔍 sync check · {base.name}")
    print(f"  detailed : {len(detailed)} step")
    print(f"  {source}: {len(collection)} step")

    for w in warnings:
        print(f"  ⚠️  {w}")
    for e in errors:
        print(f"  ❌ {e}")

    if errors:
        print("→ 请同步 cases.detailed.md 与 gen_collection.py，再 python3 gen_collection.py")
        sys.exit(1)

    print("→ ✅ step id / path 与 collection 一致")
    sys.exit(0)


if __name__ == "__main__":
    main()
