#!/usr/bin/env python3
"""Inject Newman report PNGs into tested xmind (incremental). 阶段 D，见 SKILL.md。"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import time
import uuid
import zipfile
from pathlib import Path

from _workdir import resolve_workdir

CASE_RE = re.compile(r"^\[([A-Z]+-\d+)\]")
DEFAULT_ENV_MAP = {"【测试环境】": ""}
ENV_SLOTS = ("【测试环境】", "【预发布】", "【正式】")


def parse_args():
    p = argparse.ArgumentParser(description="Inject Newman report PNGs into tested xmind")
    p.add_argument("--workdir", default="", help="Test module directory (default: cwd)")
    p.add_argument("--input", default="")
    p.add_argument("--output", default="test_cases.tested.report.xmind")
    p.add_argument("--shots", default="postman/screenshots")
    p.add_argument("--profiles", default="")
    p.add_argument("--env-map", default="")
    p.add_argument("--only-env", default="")
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--max-width", type=int, default=720)
    return p.parse_args()


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as f:
        f.seek(16)
        return struct.unpack(">II", f.read(8))


def scale(w: int, h: int, max_width: int) -> tuple[int, int]:
    if w <= max_width:
        return w, h
    return max_width, int(h * max_width / w)


def load_manifest(shots_dir: Path) -> dict:
    mf = shots_dir / "manifest.json"
    if mf.is_file():
        return json.loads(mf.read_text(encoding="utf-8"))
    return {p.stem: {"file": p.name, "title": p.stem} for p in sorted(shots_dir.glob("*.png"))}


def pick_all_screenshots(case_id: str, manifest: dict, shots_dir: Path) -> list[Path]:
    """同一用例下所有 step 截图（如 T-02 → T-02a + T-02b），按 step 编号排序。"""
    sub = sorted(
        k
        for k in manifest
        if k != case_id
        and (
            k.startswith(case_id + "-")
            or (k.startswith(case_id) and len(k) > len(case_id))
        )
    )
    ordered_ids: list[str] = []
    seen: set[str] = set()
    for cid in [case_id] + sub:
        if cid in seen:
            continue
        seen.add(cid)
        ordered_ids.append(cid)

    paths: list[Path] = []
    for cid in ordered_ids:
        if cid in manifest:
            p = shots_dir / manifest[cid]["file"]
            if p.is_file():
                paths.append(p)
                continue
        direct = shots_dir / f"{cid}.png"
        if direct.is_file():
            paths.append(direct)
    return paths


def find_child(topic: dict, title: str) -> dict | None:
    for ch in topic.get("children", {}).get("attached", []):
        if ch.get("title") == title:
            return ch
    return None


def ensure_env_slot(topic: dict, slot: str, stats: dict) -> dict:
    """查找截图环境节点；旧版 xmind 无【测试环境】时自动追加（兼容 build_xmind 旧 TREE）。"""
    node = find_child(topic, slot)
    if node:
        return node
    if slot not in ENV_SLOTS:
        return None
    node = {"id": uuid.uuid4().hex, "title": slot}
    topic.setdefault("children", {}).setdefault("attached", []).append(node)
    stats["legacy_slots"] = stats.get("legacy_slots", 0) + 1
    return node


def resource_name(subdir: str, png: Path) -> str:
    return f"{subdir}__{png.name}" if subdir else png.name


def inject_images(parent: dict, pngs: list[Path], sub: str, max_w: int) -> None:
    attached = []
    for png in pngs:
        res = resource_name(sub, png)
        w, h = scale(*png_size(png), max_w)
        attached.append(
            {
                "id": uuid.uuid4().hex,
                "title": png.stem,
                "image": {"src": f"xap:resources/{res}", "width": w, "height": h},
            }
        )
    parent["children"] = {"attached": attached}


def walk(topics: list, shots_dir: Path, env_map: dict, max_w: int, stats: dict):
    for topic in topics:
        m = CASE_RE.match(topic.get("title", ""))
        if m:
            cid = m.group(1)
            for slot, sub in env_map.items():
                node = ensure_env_slot(topic, slot, stats)
                if not node:
                    continue
                d = shots_dir / sub if sub else shots_dir
                pngs = pick_all_screenshots(cid, load_manifest(d), d)
                if pngs:
                    inject_images(node, pngs, sub, max_w)
                    stats["injected"] += len(pngs)
                    names = ", ".join(p.name for p in pngs)
                    print(f"  ✅ [{cid}] → {slot} ← {sub}/ ({len(pngs)} 张: {names})")
                else:
                    stats["skipped"] += 1
        ch = topic.get("children", {}).get("attached", [])
        if ch:
            walk(ch, shots_dir, env_map, max_w, stats)


def env_map_from_profiles(path: Path, shots_dir: Path, only: set[str] | None) -> dict[str, str]:
    out = {}
    for p in json.loads(path.read_text(encoding="utf-8")).get("profiles", []):
        pid, slot = p.get("id"), p.get("xmind_slot")
        if not pid or not slot or (only and pid not in only):
            continue
        if (shots_dir / pid).is_dir() and any((shots_dir / pid).glob("*.png")):
            out[slot] = pid
    return out


def is_valid_xmind_zip(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            return "content.json" in zf.namelist()
    except (zipfile.BadZipFile, OSError):
        return False


def read_metadata_bytes(src: Path) -> bytes:
    try:
        with zipfile.ZipFile(src, "r") as zf:
            if "metadata.json" in zf.namelist():
                return zf.read("metadata.json")
    except (zipfile.BadZipFile, OSError):
        pass
    now = int(time.time() * 1000)
    return json.dumps(
        {
            "creator": {"name": "test-cases-to-postman", "version": "2.0"},
            "create_time": now,
            "modify_time": now,
        },
        ensure_ascii=False,
    ).encode()


def resolve_input(base: Path, args) -> Path:
    out = base / args.output
    if args.input and (base / args.input).is_file():
        path = base / args.input
        if not is_valid_xmind_zip(path):
            sys.exit(f"❌ 输入 xmind 损坏或格式不对: {path}")
        return path
    if not args.fresh and out.is_file():
        if is_valid_xmind_zip(out):
            print(f"📂 增量: 以 {out.name} 为输入")
            return out
        print(f"  ⚠️  {out.name} 已损坏，改从 test_cases.tested.xmind 重建")
    src = base / "test_cases.tested.xmind"
    if src.is_file() and is_valid_xmind_zip(src):
        return src
    sys.exit("❌ 找不到可用的 test_cases.tested.xmind")


def read_resources(zpath: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(zpath, "r") as zf:
        return {n.split("/", 1)[1]: zf.read(n) for n in zf.namelist()
                if n.startswith("resources/") and not n.endswith("/")}


def collect_disk(shots_dir: Path, env_map: dict) -> dict[str, bytes]:
    out = {}
    for sub in env_map.values():
        d = shots_dir / sub if sub else shots_dir
        if d.is_dir():
            for png in d.glob("*.png"):
                out[resource_name(sub, png)] = png.read_bytes()
    return out


def write_xmind(src: Path, content: list, resources: dict[str, bytes], dest: Path) -> None:
    """写入 xmind。dest 可与 src 相同（增量）；先读 metadata，再写临时文件后原子替换。"""
    meta = read_metadata_bytes(src)
    entries = {"content.json": {}, "metadata.json": {}}
    entries.update({f"resources/{k}": {} for k in resources})
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("content.json", json.dumps(content, ensure_ascii=False, indent=2))
            zf.writestr(
                "manifest.json",
                json.dumps({"file-entries": entries}, ensure_ascii=False, indent=2),
            )
            zf.writestr("metadata.json", meta)
            for k, v in resources.items():
                zf.writestr(f"resources/{k}", v)
        tmp.replace(dest)
    finally:
        if tmp.is_file() and not dest.is_file():
            tmp.unlink(missing_ok=True)


def main():
    args = parse_args()
    base = resolve_workdir(args.workdir or None)
    src = resolve_input(base, args)
    dest = base / args.output
    shots = base / args.shots
    if not shots.is_dir() or not any(shots.rglob("*.png")):
        sys.exit(f"❌ 无截图: {shots}")

    only = {x.strip() for x in args.only_env.split(",") if x.strip()} or None
    if args.profiles:
        prof = base / args.profiles
        if not prof.is_file():
            sys.exit(f"❌ 无 profiles: {prof}")
        env_map = env_map_from_profiles(prof, shots, only)
    elif args.env_map:
        env_map = json.loads(args.env_map)
        if only:
            env_map = {k: v for k, v in env_map.items() if v in only}
    else:
        env_map = DEFAULT_ENV_MAP.copy()

    if not env_map:
        sys.exit("❌ 无可注入环境")

    with zipfile.ZipFile(src, "r") as zf:
        content = json.loads(zf.read("content.json").decode("utf-8"))

    stats = {"injected": 0, "skipped": 0, "legacy_slots": 0}
    print(f"📎 → {dest.name}（{', '.join(env_map.keys())}）")
    for sheet in content:
        if sheet.get("rootTopic"):
            walk([sheet["rootTopic"]], shots, env_map, args.max_width, stats)

    if stats["legacy_slots"]:
        print(f"  ℹ️  旧版 xmind 无【测试环境】节点，已自动追加 {stats['legacy_slots']} 处截图位")

    res = read_resources(src)
    res.update(collect_disk(shots, env_map))
    write_xmind(src, content, res, dest)
    print(f"✅ {dest}；嵌入 {stats['injected']} 张截图")
    if stats["injected"] == 0:
        sys.exit(
            "❌ 未嵌入任何截图：检查 postman/screenshots/ 与 xmind 用例编号 [T-01] 是否对应"
        )


if __name__ == "__main__":
    main()
