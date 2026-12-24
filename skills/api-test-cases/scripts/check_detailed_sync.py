#!/usr/bin/env python3
"""Check cases.detailed.md step ids/paths vs postman collection (anti-drift), and lint its test scripts."""
from __future__ import annotations

import argparse
import json
import re
import runpy
import sys
from pathlib import Path

from _workdir import resolve_workdir
from check_scripts import check_scripts

CURL_FENCE_START = re.compile(r"^```curl\s*\{[^}]*id:\s*([A-Za-z0-9-]+)")
# 比 _newman_parse.STEP_ID_RE 宽：detailed 里允许 T-03b-2 这种多级编号
NAME_ID_RE = re.compile(r"\[([A-Za-z]+-\d+[A-Za-z0-9-]*)\]")
PATH_FROM_POST_RE = re.compile(
    r"curl\s+-X\s+\w+\s+'\{\{baseUrl\}\}(/[^']+)'",
    re.IGNORECASE,
)


def parse_args():
    p = argparse.ArgumentParser(description="cases.detailed.md ↔ collection.json sync check")
    p.add_argument("--workdir", default="")
    p.add_argument("--detailed", default="cases.detailed.md")
    p.add_argument("--collection", default="postman/collection.json")
    p.add_argument("--gen", default="gen_collection.py", help="优先从它取 step（在内存里生成，不写文件）")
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


def parse_collection_steps(data: dict) -> list[tuple[str, str]]:
    steps: list[tuple[str, str]] = []
    for item in data.get("item", []):
        name = item.get("name", "")
        m = NAME_ID_RE.search(name)
        sid = m.group(1) if m else name.strip()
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


def collection_from_gen(path: Path) -> dict | None:
    """执行 gen_collection.py 拿到它的 collection 变量；写文件的 main() 有 __main__ 保护，不会被触发。

    不能按文本找 [step id]：console.log('[BI-02a] …') 会多算，f"[S-02{letter}]" 会漏算。
    没有 __main__ 保护或没有 collection 变量时返回 None。
    """
    if "__main__" not in path.read_text(encoding="utf-8"):
        return None
    try:
        collection = runpy.run_path(str(path), run_name="_sync_check").get("collection")
    except Exception as e:  # noqa: BLE001 —— 用户脚本，什么错都可能有，报出来即可
        sys.exit(f"❌ {path.name} 执行出错：{type(e).__name__}: {e}")
    return json.loads(json.dumps(collection)) if isinstance(collection, dict) else None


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

    on_disk = json.loads(collection_path.read_text(encoding="utf-8")) if collection_path.is_file() else None
    generated = collection_from_gen(gen_path) if gen_path.is_file() else None
    if generated is None and on_disk is None:
        sys.exit(f"❌ 拿不到 collection：先 python3 {gen_path.name} 生成 {args.collection}")
    data = generated if generated is not None else on_disk
    collection = parse_collection_steps(data)
    source = gen_path.name if generated is not None else collection_path.name

    errors, warnings = compare(detailed, collection)

    if generated is not None and on_disk is not None and generated != on_disk:
        warnings.append(f"{args.collection} 是旧的，与 {gen_path.name} 不一致；跑测时带 --gen-first")

    script_errors, script_warnings = check_scripts(data)
    warnings.extend(script_warnings)

    print(f"🔍 sync check · {base.name}")
    print(f"  detailed : {len(detailed)} step")
    print(f"  {source}: {len(collection)} step")

    for w in warnings:
        print(f"  ⚠️  {w}")
    for e in errors:
        print(f"  ❌ {e}")

    for e in script_errors:
        print(f"  ❌ {e}")

    if errors:
        print("→ 请同步 cases.detailed.md 与 gen_collection.py，再 python3 gen_collection.py")
    if script_errors:
        print(f"→ 请改 {source} 里的断言脚本")
    if errors or script_errors:
        sys.exit(1)

    print("→ ✅ step id / path 与 collection 一致" + ("" if script_warnings else "，断言脚本没有未定义变量"))
    sys.exit(0)


if __name__ == "__main__":
    main()
