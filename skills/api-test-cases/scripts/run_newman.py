#!/usr/bin/env python3
"""Run Newman against postman/collection.json and export JSON report."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from _profiles import (
    env_fixture_vars,
    expired_token_issue,
    format_fixture_vars,
    looks_placeholder,
    pick_stage_b_profile,
    profile_to_newman_env_vars,
    redact_cmd,
)
from _workdir import resolve_workdir


def parse_args():
    p = argparse.ArgumentParser(description="Run Newman and export JSON report")
    p.add_argument("--workdir", default="", help="Test module directory (default: cwd)")
    p.add_argument("--collection", default="postman/collection.json")
    p.add_argument("--json-out", default="postman/newman-report.json")
    p.add_argument("--gen-first", action="store_true", help="Run gen_collection.py before newman")
    p.add_argument(
        "--profiles",
        default="run_profiles.local.json",
        help="步骤①环境：从 run_profiles.local.json 注入 baseUrl/authorization/cookie",
    )
    p.add_argument(
        "--only",
        default="",
        help="环境 id（如 test）；省略时优先 test，否则取第一个已填 baseUrl 的环境",
    )
    p.add_argument("--env-var", action="append", default=[], metavar="KEY=VALUE")
    return p.parse_args()


def run(cmd: list[str], cwd: Path) -> None:
    print("  $", redact_cmd(cmd))
    env = os.environ.copy()
    if cmd and cmd[0] == "npx":
        env["NPM_CONFIG_LEGACY_PEER_DEPS"] = "true"
    subprocess.run(cmd, cwd=str(cwd), check=True, env=env)


def _print_failure_summary(json_out: Path) -> None:
    if not json_out.is_file():
        return
    try:
        from _newman_pass import load_run, newman_failure_summary

        reason = newman_failure_summary(load_run(json_out))
        if reason:
            print(f"   失败摘要：{reason}")
    except (OSError, ValueError):
        pass


def _merge_env_vars(
    base: Path,
    profiles_rel: str,
    only: str,
    cli_pairs: list[str],
) -> tuple[dict[str, str], str]:
    """CLI --env-var 优先；否则从 run_profiles 读取。"""
    merged: dict[str, str] = {}
    profile_label = ""

    profile = pick_stage_b_profile(base, profiles_rel, only)
    if profile:
        pid = profile.get("id", "?")
        expired = expired_token_issue(profile)
        if expired and looks_placeholder(profile.get("cookie")):
            sys.exit(f"❌ {expired}")
        try:
            fixture_pairs = env_fixture_vars(base, pid)
        except ValueError as e:
            sys.exit(f"❌ {e}")
        for key, value in fixture_pairs:
            merged[key] = value
        if fixture_pairs:
            print(format_fixture_vars(pid, fixture_pairs))
        pairs = profile_to_newman_env_vars(profile)
        for key, value in pairs:
            merged[key] = value
        profile_label = pid
        print(f"🌐 步骤① run_profiles [{pid}] → --env-var")
        for key, value in pairs:
            shown = value if key == "baseUrl" else (value[:20] + "…" if len(value) > 24 else value)
            print(f"     {key}={shown}")
    elif (base / profiles_rel).is_file():
        sys.exit(
            f"❌ {profiles_rel} 中无可用 profile"
            + (f"（--only {only}：未定义或 baseUrl 未填写）" if only else "（请填写 baseUrl）")
        )

    for pair in cli_pairs:
        if "=" not in pair:
            sys.exit(f"❌ --env-var 格式应为 KEY=VALUE，收到: {pair}")
        key, value = pair.split("=", 1)
        merged[key] = value

    if not merged.get("baseUrl", "").strip():
        hint = (
            f"请填写 {profiles_rel} 的 baseUrl，或传 --env-var baseUrl=https://..."
        )
        if (base / profiles_rel).is_file():
            sys.exit(f"❌ baseUrl 为空，Newman 会打到 http:///… 无效地址。{hint}")
        print(f"  ⚠️  baseUrl 未设置（无 {profiles_rel}），依赖 collection 内变量")

    return merged, profile_label


def main():
    args = parse_args()
    base = resolve_workdir(args.workdir or None)
    collection = base / args.collection
    json_out = base / args.json_out

    if args.gen_first:
        gen = base / "gen_collection.py"
        if not gen.is_file():
            sys.exit(f"❌ --gen-first 但找不到 {gen}")
        run([sys.executable, str(gen)], base)

    if not collection.is_file():
        sys.exit(f"❌ 无 collection: {collection}")

    env_vars, _ = _merge_env_vars(base, args.profiles, args.only, args.env_var)

    json_out.parent.mkdir(parents=True, exist_ok=True)
    # 先删旧报告：newman 没跑起来时，下游不能误用上一次的 JSON
    json_out.unlink(missing_ok=True)
    cmd = [
        "npx", "--yes", "-p", "newman",
        "newman", "run", str(collection.relative_to(base)),
        "--reporters", "cli,json",
        "--reporter-json-export", str(json_out.relative_to(base)),
    ]
    for key, value in env_vars.items():
        cmd.extend(["--env-var", f"{key}={value}"])

    try:
        run(cmd, base)
    except subprocess.CalledProcessError:
        _print_failure_summary(json_out)
        print(
            "❌ newman 退出码非 0，步骤①未通过。\n"
            f"   详见上方 newman 输出；JSON 报告：{json_out.relative_to(base)}"
        )
        sys.exit(1)

    if not json_out.is_file():
        sys.exit(f"❌ newman 未产出 JSON: {json_out}")

    from _newman_pass import ensure_newman_passed

    ensure_newman_passed(json_out, label="步骤① Newman")
    print(f"✅ Newman 全部通过 → {json_out}")


if __name__ == "__main__":
    main()
