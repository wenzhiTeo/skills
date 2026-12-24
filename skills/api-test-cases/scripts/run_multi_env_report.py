#!/usr/bin/env python3
"""阶段 D：多环境 Newman HTML → 截图 → report.xmind。门 2 预检内置（见 SKILL.md「门控」）。"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from _newman_pass import load_run, newman_failure_summary
from _profiles import (
    check_env_fixtures,
    env_fixture_vars,
    format_fixture_vars,
    format_preflight_report,
    fresh_stage_b_report,
    load_profiles,
    parse_only,
    preflight_profiles,
    profile_to_newman_env_vars,
    redact_cmd,
    stage_b_report_is_for,
)
from _workdir import resolve_workdir

SCRIPTS_DIR = Path(__file__).resolve().parent


def parse_args():
    p = argparse.ArgumentParser(description="Multi-env Newman report → xmind screenshots")
    p.add_argument("--workdir", default="", help="Test module directory (default: cwd)")
    p.add_argument("--profiles", default="run_profiles.local.json")
    p.add_argument(
        "--only",
        default="",
        help="环境 id：test,pre,prod。指定后只跑这些（忽略 enabled）；省略则跑所有已填 baseUrl 的环境",
    )
    p.add_argument("--skip-newman", action="store_true")
    p.add_argument(
        "--reuse-stage-b",
        action="store_true",
        help="阶段 B 刚跑过的那个环境直接用它的结果，其余环境照常跑",
    )
    p.add_argument("--skip-capture", action="store_true")
    p.add_argument("--skip-inject", action="store_true")
    p.add_argument(
        "--html-only",
        action="store_true",
        help=(
            "轻量模式：只产出 HTML 报告（Newman 原生 report-<env>.html + 统一风格 "
            "test-report-<env>.html），跳过门 2 本地地址拦截 / Playwright 截图 / xmind 嵌图；"
            "不依赖阶段 B/C 产物"
        ),
    )
    p.add_argument("--env-label", default="", help="统一 HTML 报告的环境标签")
    p.add_argument("--output-xmind", default="test_cases.tested.report.xmind")
    p.add_argument(
        "--allow-fail",
        action="store_true",
        help="newman 未全 PASS 也继续截图并嵌图（门 3：须用户明确同意）",
    )
    p.add_argument(
        "--allow-local",
        action="store_true",
        help="允许本地 baseUrl 截图（非交付物；须用户明确同意）",
    )
    p.add_argument(
        "--check-only",
        action="store_true",
        help="只做门 2 预检，不跑 newman（正式运行也会先做同样的预检）",
    )
    return p.parse_args()


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print("  $", redact_cmd(cmd))
    env = os.environ.copy()
    if cmd and cmd[0] == "npx":
        env["NPM_CONFIG_LEGACY_PEER_DEPS"] = "true"
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        check=False,
        env=env,
        text=True,
        capture_output=True,
    )
    if proc.stdout:
        print(proc.stdout, end="" if proc.stdout.endswith("\n") else "\n")
    if proc.stderr:
        print(proc.stderr, end="" if proc.stderr.endswith("\n") else "\n", file=sys.stderr)
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd, proc.stdout, proc.stderr)


def playwright_ok() -> bool:
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
        return True
    except ImportError:
        return False


def ensure_playwright() -> None:
    if not playwright_ok():
        sys.exit(
            "❌ 阶段 D 截图需要 Playwright（当前 Python 环境未安装）\n"
            "   pip install playwright && playwright install chromium"
        )


def main():
    args = parse_args()
    if args.html_only:
        # 轻量模式：不截图、不嵌图 → 不需要 Playwright，也不需要 test_cases.tested.xmind
        args.skip_capture = True
        args.skip_inject = True
    base = resolve_workdir(args.workdir or None)
    profiles_path = base / args.profiles
    postman = base / "postman"
    if not args.check_only and not (postman / "collection.json").is_file():
        sys.exit(f"❌ 无 collection: {postman / 'collection.json'}")

    if not profiles_path.is_file():
        sys.exit(f"❌ 缺少 {profiles_path.name}：先 tc2postman init --workdir <业务目录>，再填域名 / token")
    # 门 2 只约束「截图交付」：HTML 模式不产出可交付截图，本地 baseUrl 视为阶段 B 同款自测，
    # 因此放宽本地地址拦截；远程地址仍按 preflight_profiles 要求 authorization / cookie。
    pre = preflight_profiles(
        load_profiles(profiles_path), parse_only(args.only),
        allow_local=args.allow_local or args.html_only,
        local_reason=(
            "阶段 HTML 自测模式，不产出可交付截图（门 2 不适用）"
            if args.html_only
            else ""
        ),
    )
    print(format_preflight_report(pre, profiles_path))
    # check 模式由 tc2postman check_stage_b 统一报 fixture 问题，这里只在真正跑测前拦
    fixture_issues = [] if args.check_only else check_env_fixtures(base)
    for issue in fixture_issues:
        print(f"  ❌ {issue}")
    if fixture_issues:
        pre["ok"] = False
    if args.check_only:
        if not args.html_only and not playwright_ok():
            print("  ⚠️  Playwright 未安装，阶段 D 截图将不可用")
            print("     pip install playwright && playwright install chromium")
        sys.exit(0 if pre["ok"] else 1)
    if not pre["ok"]:
        sys.exit(1)

    if not args.skip_capture:
        ensure_playwright()

    profiles = pre["runnable"]
    skipped = pre["skipped"]

    wd = ["--workdir", str(base)]
    ids = ", ".join(p["id"] for p in profiles)
    print(f"🌐 {len(profiles)} profile(s) [{ids}] @ {base}")

    newman_failed: list[str] = []

    for prof in profiles:
        pid = prof["id"]
        html_path = postman / f"report-{pid}.html"
        unified_path = postman / f"test-report-{pid}.html"
        print(f"\n▶ [{pid}] {prof.get('label', '')} → {prof['xmind_slot']}")
        if args.reuse_stage_b and not args.skip_newman and fresh_stage_b_report(base, prof):
            b_json = postman / "newman-report.json"
            ran_at = time.strftime("%m-%d %H:%M", time.localtime(b_json.stat().st_mtime))
            print(f"  ♻️  [{pid}] 直接用阶段 B {ran_at} 的结果，不重跑")
            shutil.copyfile(b_json, postman / f"newman-report-{pid}.json")
            html_path.unlink(missing_ok=True)   # 上一轮的原生报告，和这份结果对不上
            reason = newman_failure_summary(load_run(b_json))
            if reason:
                print(f"  ⚠️  [{pid}] 阶段 B 未全部通过（{reason}）")
                newman_failed.append(pid)
        elif not args.skip_newman:
            # 统一风格报告是阶段 D 的截图源，因此每个环境都要落 JSON；
            # 原生 report-<pid>.html 仍保留作兼容存档。
            cmd = [
                "npx", "--yes", "-p", "newman", "-p", "newman-reporter-html",
                "newman", "run", "collection.json",
                "--reporters", "cli,html,json",
                "--reporter-html-export", f"report-{pid}.html",
                "--reporter-json-export", f"newman-report-{pid}.json",
            ]
            fixture_pairs = env_fixture_vars(base, pid)
            if fixture_pairs:
                print(format_fixture_vars(pid, fixture_pairs))
            for key, value in [*fixture_pairs, *profile_to_newman_env_vars(prof)]:
                cmd.extend(["--env-var", f"{key}={value}"])
            try:
                run(cmd, postman)
            except subprocess.CalledProcessError:
                if html_path.is_file():
                    print(
                        f"  ⚠️  [{pid}] newman 未全部通过，已保留 HTML："
                        f"{html_path.relative_to(base)}"
                    )
                    newman_failed.append(pid)
                else:
                    sys.exit(
                        f"❌ [{pid}] newman 失败且未生成 HTML，已中止。\n"
                        f"   请查看上方 newman 输出"
                    )
        elif not html_path.is_file() and not unified_path.is_file():
            # --skip-newman 时允许复用阶段 B 的 newman-report.json，但必须确实是这个环境跑出来的
            if not stage_b_report_is_for(base, prof):
                sys.exit(
                    f"❌ [{pid}] 缺报告文件（report-{pid}.html / test-report-{pid}.html），"
                    f"阶段 B 的报告也不是这个环境跑的；去掉 --skip-newman / --reuse 重跑"
                )
            label = args.env_label or prof.get("label") or pid
            run([
                sys.executable, str(SCRIPTS_DIR / "build_test_report.py"),
                "--workdir", str(base),
                "--json", "postman/newman-report.json",
                "--output", f"postman/test-report-{pid}.html",
                "--env-label", label,
            ], base)

        # 统一风格 HTML 报告：人读主交付物 + 阶段 D 的截图源
        json_rel = f"postman/newman-report-{pid}.json"
        if (base / json_rel).is_file():
            label = args.env_label or prof.get("label") or pid
            run([
                sys.executable, str(SCRIPTS_DIR / "build_test_report.py"),
                "--workdir", str(base),
                "--json", json_rel,
                "--output", f"postman/test-report-{pid}.html",
                "--env-label", label,
            ], base)

    if newman_failed and args.allow_fail:
        tail = "HTML 报告已保留" if args.html_only else "继续截图与嵌图（含 FAIL step）"
        print(
            f"\n⚠️  步骤③ Newman 未全部通过（{', '.join(newman_failed)}）；"
            f"--allow-fail 已指定，{tail}"
        )
    elif newman_failed:
        failed_ids = ", ".join(newman_failed)
        hint = (
            "HTML 报告已保留供排查。"
            if args.html_only
            else "跳过截图与脑图嵌图。\n   如需带 FAIL 截图，经用户确认后加 --allow-fail（门 3）。"
        )
        print(f"\n❌ 步骤③ Newman 未全部通过（{failed_ids}）。\n   {hint}")
        sys.exit(1)

    if args.html_only:
        print("\n📄 HTML 报告清单（未生成 xmind / 截图，不依赖 B/C 产物）：")
        for prof in profiles:
            pid = prof["id"]
            unified = postman / f"test-report-{pid}.html"
            native = postman / f"report-{pid}.html"
            mark = "✅" if unified.is_file() else "⚠️ "
            print(f"  {mark} [{pid}] 主报告 {unified.relative_to(base)}")
            if native.is_file():
                print(f"     └ Newman 原生（兼容存档）{native.relative_to(base)}")
        return

    if not args.skip_capture:
        for prof in profiles:
            pid = prof["id"]
            unified = postman / f"test-report-{pid}.html"
            # 优先切统一风格报告（白底中文卡片）；缺失时回退 Newman 原生报告
            capture_src = (
                f"postman/test-report-{pid}.html"
                if unified.is_file()
                else f"postman/report-{pid}.html"
            )
            run([
                sys.executable, str(SCRIPTS_DIR / "capture_newman_report_shots.py"),
                *wd,
                "--report", capture_src,
                "--out", f"postman/screenshots/{pid}",
            ])

    if not args.skip_inject:
        inj = [
            sys.executable, str(SCRIPTS_DIR / "inject_xmind_report_shots.py"),
            *wd, "--profiles", str(profiles_path),
            "--output", args.output_xmind,
        ]
        if args.only:
            inj.extend(["--only-env", args.only])
        run(inj)

    print(f"\n✅ {base / args.output_xmind}")


if __name__ == "__main__":
    main()
