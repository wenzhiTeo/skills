#!/usr/bin/env python3
"""
tc2postman — api-test-cases 统一 CLI

开发者自备业务目录文件，一条命令跑阶段 B/C/D（确定性脚本，无需 AI）。

用法（SKILL = 本文件所在目录）：
    python3 $SKILL/tc2postman.py init  --workdir docs/foo/bar_tests
    python3 $SKILL/tc2postman.py check --workdir docs/foo/bar_tests --stage sync
    python3 $SKILL/tc2postman.py run   --workdir docs/foo/bar_tests --stage b
    python3 $SKILL/tc2postman.py run   --workdir docs/foo/bar_tests --stage b,c,d --only test
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent
SCRIPTS = SKILL_ROOT / "scripts"
REFS = SKILL_ROOT / "references"

INIT_FILES = [
    ("gen_collection.template.py", "gen_collection.py"),
    ("run_profiles.local.template.json", "run_profiles.local.json"),
]

sys.path.insert(0, str(SCRIPTS))
from _profiles import (  # noqa: E402
    check_env_fixtures,
    expired_token_issue,
    format_preflight_report,
    load_profiles,
    looks_placeholder,
    parse_only,
    pick_stage_b_profile,
    preflight_profiles,
    ready_but_unselected,
    select_profiles,
    stage_b_report_is_for,
)


def parse_args():
    p = argparse.ArgumentParser(
        prog="tc2postman",
        description="api-test-cases 统一 CLI（B/C/D 流水线 + HTML 轻量入口 + 统一报告）",
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--workdir", default="", help="业务测试目录（默认 cwd）")
    sub = p.add_subparsers(dest="command", required=True)

    ini = sub.add_parser("init", parents=[common], help="拷贝 templates 到业务目录（不拷 scripts/）")
    ini.add_argument(
        "--prefix",
        default="",
        help="API 路径前缀（如 /api/v1/orders）；省略时尝试从仓库 router/ 自动探测",
    )

    chk = sub.add_parser("check", parents=[common], help="预检业务目录是否满足某阶段前置")
    chk.add_argument(
        "--stage",
        default="all",
        help="sync / b / c / d / html / shots / report / all（逗号分隔；all 不含 html/shots/report）",
    )
    chk.add_argument("--profiles", default="run_profiles.local.json")
    chk.add_argument("--only", default="", help="阶段 D / HTML / SHOTS 预检：只检查这些环境")
    chk.add_argument("--allow-local", action="store_true", help="阶段 D / SHOTS 预检：允许本地 baseUrl")

    run = sub.add_parser("run", parents=[common], help="执行阶段 B/C/D/HTML/SHOTS/REPORT")
    run.add_argument(
        "--stage",
        required=True,
        help="b / c / d / html / shots / report（逗号分隔；html 只要报告，shots 只切图不生成 xmind，report 重生成统一 HTML）",
    )
    run.add_argument("--env-label", default="", help="统一 HTML 报告的环境标签，如「测试环境」")
    run.add_argument(
        "--only",
        default="",
        help="环境 id（test,pre,prod）：B 取第一个作为步骤①环境；D / HTML 只跑这些（忽略 enabled）",
    )
    run.add_argument("--gen-first", action="store_true", help="阶段 B 前先跑 gen_collection.py")
    run.add_argument("--profiles", default="run_profiles.local.json")
    run.add_argument("--reuse", action="store_true", help="复用已有产物：跳过已完成的 B/C/D 子步骤；HTML 阶段直接用阶段 B 刚跑过的环境结果")
    run.add_argument("--skip-newman", action="store_true", help="阶段 D：跳过 newman")
    run.add_argument("--skip-capture", action="store_true", help="阶段 D：跳过截图")
    run.add_argument(
        "--allow-fail",
        action="store_true",
        help="Newman 未全 PASS 也继续阶段 C/D（门 3：AI 须先得到用户明确同意）",
    )
    run.add_argument(
        "--allow-local",
        action="store_true",
        help="阶段 D 允许本地 baseUrl 截图（非交付物；AI 须先得到用户明确同意）",
    )
    return p.parse_args()


def resolve_workdir(workdir: str) -> Path:
    return Path(workdir).resolve() if workdir else Path.cwd()


def run_py(script: str, extra: list[str], cwd: Path | None = None, *, check: bool = True) -> int:
    cmd = [sys.executable, str(SCRIPTS / script), *extra]
    print("▶", " ".join(cmd), flush=True)
    env = os.environ.copy()
    env["NPM_CONFIG_LEGACY_PEER_DEPS"] = "true"
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env)
    if check and proc.returncode != 0:
        sys.exit(proc.returncode)
    return proc.returncode


DEFAULT_PREFIX = "/api/v1"
_PREFIX_RE = re.compile(r"[\"'`]/?(api/v\d+/[A-Za-z0-9_-]+)")


def _detect_local_port(base: Path) -> int:
    """本地服务端口取仓库 conf/ 里的 HttpPort（本地跑用 app-local.ini）；读不到用 8080。"""
    for parent in (base, *base.parents):
        for name in ("app-local.ini", "app.ini"):
            conf = parent / "conf" / name
            if conf.is_file():
                m = re.search(r"^\s*HttpPort\s*=\s*(\d+)", conf.read_text(encoding="utf-8", errors="ignore"), re.M)
                if m:
                    return int(m.group(1))
    return 8080


def _detect_api_prefix(base: Path) -> str:
    """向上查找仓库的 router/ 或 routes/，取路由文件里出现最多的 api/vN/xxx 作为默认前缀。"""
    for parent in (base, *base.parents):
        for name in ("router", "routes"):
            router_dir = parent / name
            if not router_dir.is_dir():
                continue
            hits: dict[str, int] = {}
            for f in sorted(p for p in router_dir.rglob("*") if p.suffix in {".go", ".ts", ".js", ".py"})[:20]:
                try:
                    text = f.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for m in _PREFIX_RE.findall(text):
                    hits[m] = hits.get(m, 0) + 1
            return "/" + max(hits, key=hits.get) if hits else DEFAULT_PREFIX
    return DEFAULT_PREFIX


def cmd_init(base: Path, prefix: str = "") -> None:
    base.mkdir(parents=True, exist_ok=True)
    postman = base / "postman"
    postman.mkdir(exist_ok=True)

    api_prefix = "/" + prefix.strip("/") if prefix else _detect_api_prefix(base)
    local_port = _detect_local_port(base)

    for src_name, dst_name in INIT_FILES:
        src = REFS / src_name
        dst = base / dst_name
        if dst.is_file():
            print(f"  ⏭  已存在 {dst_name}")
        elif dst_name in ("run_profiles.local.json", "gen_collection.py"):
            text = src.read_text(encoding="utf-8")
            text = text.replace(DEFAULT_PREFIX + '"', api_prefix + '"')
            text = text.replace("127.0.0.1:8080", f"127.0.0.1:{local_port}")
            dst.write_text(text, encoding="utf-8")
            print(f"  ✅ {dst_name}（前缀 {api_prefix}）")
            if dst_name == "run_profiles.local.json":
                print(f"     ⚠️  test 填的是本地地址 127.0.0.1:{local_port}，不是远程测试环境；要跑远程就改 baseUrl，或用 --profiles 指向已有凭证文件")
        else:
            shutil.copy2(src, dst)
            print(f"  ✅ {dst_name}")

    gitignore = postman / ".gitignore"
    tpl = REFS / "postman.gitignore.template"
    if tpl.is_file() and not gitignore.is_file():
        shutil.copy2(tpl, gitignore)
        print("  ✅ postman/.gitignore")

    wd_gitignore = base / ".gitignore"
    wd_tpl = REFS / "workdir.gitignore.template"
    if wd_tpl.is_file() and not wd_gitignore.is_file():
        shutil.copy2(wd_tpl, wd_gitignore)
        print("  ✅ .gitignore（含 run_profiles.local.json）")

    print(f"\n📁 初始化完成: {base}")
    print("   下一步：门1 确认 cases.detailed.md → 填 gen_collection.py → tc2postman run --stage b")
    print("   阶段 D 前：在 run_profiles.local.json 填选中环境的远程 baseUrl（完整 API 前缀）+ authorization/cookie")
    print("   提交 git：cases.detailed.md + gen_collection.py（执行真相源）")


def check_stage_b(base: Path) -> list[str]:
    issues = []
    if not (base / "postman" / "collection.json").is_file():
        issues.append("缺少 postman/collection.json（先 python3 gen_collection.py）")
    issues.extend(check_env_fixtures(base))
    return issues


def check_stage_b_env(base: Path, profiles: str, only: str = "") -> list[str]:
    """阶段 B 用哪个环境、凭证是否过期（没有 run_profiles 时依赖 collection 变量，不拦）。"""
    if not (base / profiles).is_file():
        return []
    prof = pick_stage_b_profile(base, profiles, only)
    if not prof:
        return [f"{profiles} 中无可用环境" + (f"（--only {only}：未定义或 baseUrl 未填写）" if only else "（请填写 baseUrl）")]
    print(f"  ·  步骤①环境 [{prof['id']}] {prof.get('baseUrl', '')}")
    expired = expired_token_issue(prof)
    return [expired] if expired and looks_placeholder(prof.get("cookie")) else []


def check_stage_sync(base: Path) -> list[str]:
    issues = []
    if not (base / "cases.detailed.md").is_file():
        issues.append("缺少 cases.detailed.md")
        return issues
    if not (base / "gen_collection.py").is_file() and not (base / "postman" / "collection.json").is_file():
        issues.append("缺少 gen_collection.py 或 postman/collection.json")
        return issues
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "check_detailed_sync.py"),
            "--workdir",
            str(base),
        ],
        capture_output=True,
        text=True,
    )
    print(result.stdout, end="")
    if result.returncode != 0:
        issues.append("sync 未通过：step 不同步或断言脚本有错（见上方输出）")
    return issues


def check_stage_c(base: Path) -> list[str]:
    issues = check_stage_b(base)
    if not (base / "test_cases.tested.md").is_file():
        issues.append("缺少 test_cases.tested.md（先 tc2postman run --stage b）")
    if not (base / "postman" / "newman-report.json").is_file():
        issues.append("缺少 postman/newman-report.json（先 tc2postman run --stage b）")
    return issues


def check_stage_d(base: Path, profiles: str, only: str = "", allow_local: bool = False) -> list[str]:
    issues = check_stage_b(base)
    xmind = base / "test_cases.tested.xmind"
    if not xmind.is_file():
        issues.append("缺少 test_cases.tested.xmind（先 tc2postman run --stage c）")
    prof = base / profiles
    if not prof.is_file():
        issues.append(f"缺少 {profiles}（先 tc2postman init，会自动生成模板）")
        return issues

    cmd = [
        sys.executable,
        str(SCRIPTS / "run_multi_env_report.py"),
        "--workdir",
        str(base),
        "--profiles",
        profiles,
        "--check-only",
    ]
    if only:
        cmd.extend(["--only", only])
    if allow_local:
        cmd.append("--allow-local")
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(result.stdout, end="")
    if result.returncode != 0:
        issues.append("profiles 预检未通过（见上方输出）")
    return issues


def check_stage_html(base: Path, profiles: str, only: str = "") -> list[str]:
    """阶段 HTML 预检：只要 collection.json + 可用环境，不要求 B/C 产物或 xmind。"""
    issues = check_stage_b(base)  # 复用 collection.json 检查
    prof = base / profiles
    if not prof.is_file():
        issues.append(f"缺少 {profiles}（先 tc2postman init，会自动生成模板）")
        return issues

    cmd = [
        sys.executable,
        str(SCRIPTS / "run_multi_env_report.py"),
        "--workdir",
        str(base),
        "--profiles",
        profiles,
        "--check-only",
        "--html-only",
    ]
    if only:
        cmd.extend(["--only", only])
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(result.stdout, end="")
    if result.returncode != 0:
        issues.append("profiles 预检未通过（见上方输出）")
    return issues


def check_stage_report(base: Path) -> list[str]:
    """阶段 REPORT 预检：只需要 Newman JSON（tested.md 可选，缺失时降级为扁平 step 视图）。"""
    issues = []
    if not (base / "postman" / "newman-report.json").is_file():
        issues.append("缺少 postman/newman-report.json（先 tc2postman run --stage b）")
    return issues


def _resolve_shots_source(base: Path, prof: dict) -> tuple[Path | None, Path | None]:
    """返回 (html_src, json_src)：该环境自己的报告，或同一环境更新的阶段 B 报告。

    阶段 B 的报告文件名不带环境，按报告里记录的 baseUrl 核对后才复用。
    html_src 为 None、json_src 有值时，由调用方用 json 重新生成 test-report-<env>.html。
    """
    postman = base / "postman"
    pid = prof["id"]
    env_html = postman / f"test-report-{pid}.html"
    env_json = postman / f"newman-report-{pid}.json"
    b_json = postman / "newman-report.json"
    own = [p for p in (env_html, env_json) if p.is_file()]
    if stage_b_report_is_for(base, prof):
        if not own or b_json.stat().st_mtime > max(p.stat().st_mtime for p in own):
            return None, b_json   # 阶段 B 重跑过，旧的环境报告已过时
        if not env_json.is_file():
            return env_html, b_json   # html 由它生成，仍用它过门 3
    return (env_html if env_html.is_file() else None, env_json if env_json.is_file() else None)


def _missing_report_hint(pid: str) -> str:
    return f"[{pid}] 没有这个环境跑出来的报告（先跑 --stage html --only {pid}；其他环境的报告不能代替）"


def check_stage_shots(base: Path, profiles: str, only: str = "", allow_local: bool = False) -> list[str]:
    """阶段 SHOTS 预检：只切图，不要求 xmind，支持直接复用阶段 B / HTML 报告。"""
    issues: list[str] = []
    prof = base / profiles
    if not prof.is_file():
        issues.append(f"缺少 {profiles}（先 tc2postman init）")
        return issues
    pre = preflight_profiles(load_profiles(prof), parse_only(only), allow_local=allow_local)
    print(format_preflight_report(pre, prof))
    if not pre["ok"]:
        issues.append("profiles 预检未通过（见上方输出）")
        return issues
    runnable = pre["runnable"]
    for p in runnable:
        h, j = _resolve_shots_source(base, p)
        if not h and not j:
            issues.append(_missing_report_hint(p["id"]))
    return issues


def cmd_check(base: Path, stages: str, profiles: str, only: str = "", allow_local: bool = False) -> None:
    wanted = {s.strip().lower() for s in stages.split(",") if s.strip()}
    if "all" in wanted:
        wanted = {"sync", "b", "c", "d"}

    ok = True
    for stage in ("sync", "b", "c", "d", "html", "shots", "report"):
        if stage not in wanted:
            continue
        label = stage.upper() if stage != "sync" else "SYNC"
        print(f"\n🚪 阶段 {label} 预检 · {base}")
        if stage == "sync":
            issues = check_stage_sync(base)
        elif stage == "b":
            issues = check_stage_b(base) + check_stage_b_env(base, profiles, only)
        elif stage == "c":
            issues = check_stage_c(base)
        elif stage == "html":
            issues = check_stage_html(base, profiles, only)
        elif stage == "shots":
            issues = check_stage_shots(base, profiles, only, allow_local)
        elif stage == "report":
            issues = check_stage_report(base)
        else:
            issues = check_stage_d(base, profiles, only, allow_local)

        if issues:
            ok = False
            for msg in issues:
                print(f"  ❌ {msg}")
        else:
            print("  ✅ 通过")

    sys.exit(0 if ok else 1)


def _import_script_module(name: str):
    import importlib.util

    path = SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        sys.exit(f"❌ 找不到脚本模块 {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _newman_failure(base: Path) -> str | None:
    """报告存在且可解析时，返回失败摘要；全部通过返回 None。报告缺失/损坏直接退出。"""
    mod = _import_script_module("_newman_pass")
    json_path = base / "postman" / "newman-report.json"
    if not json_path.is_file():
        sys.exit(f"❌ 步骤① Newman：找不到报告 {json_path}（需先跑步骤①）")
    try:
        return mod.newman_failure_summary(mod.load_run(json_path))
    except (json.JSONDecodeError, OSError) as e:
        sys.exit(f"❌ 步骤① Newman：无法解析 {json_path.name}（{e}）")


def _gate_after_stage_b(base: Path, *, allow_fail: bool = False) -> None:
    """步骤①完成后（含复用跳过跑测）须确认 Newman 报告全部通过；--allow-fail 时仅告警。"""
    reason = _newman_failure(base)
    if not reason:
        return
    if allow_fail:
        print(f"  ⚠️  步骤① Newman 未全部通过（{reason}）；--allow-fail 已指定，继续")
        return
    sys.exit(
        f"❌ 步骤① Newman 未全部通过（{reason}），已中止后续步骤。\n"
        f"   test_cases.tested.md 已含 FAIL 详情；修复后重跑，"
        f"或经用户确认后加 --allow-fail 继续（门 3）"
    )


def _build_unified_report(base: Path, env_label: str = "", output: str = "", json_path: str = "") -> None:
    """统一 HTML 报告生成器；失败不阻断主流程。"""
    extra = ["--workdir", str(base)]
    if json_path:
        extra.extend(["--json", json_path])
    if env_label:
        extra.extend(["--env-label", env_label])
    if output:
        extra.extend(["--output", output])
    print("\n── 统一 HTML 报告 ──")
    rc = run_py("build_test_report.py", extra, cwd=base, check=False)
    if rc != 0:
        print("  ⚠️  报告生成失败（不影响其它产物），可单独跑 --stage report 重试")


def run_stage_report(base: Path, *, env_label: str = "") -> None:
    print("\n══ 阶段 REPORT · 重生成统一 HTML 报告（不跑测）══")
    extra = ["--workdir", str(base)]
    if env_label:
        extra.extend(["--env-label", env_label])
    run_py("build_test_report.py", extra, cwd=base)


def run_stage_b(
    base: Path,
    gen_first: bool,
    *,
    skip: bool = False,
    only: str = "",
    profiles: str = "run_profiles.local.json",
    allow_fail: bool = False,
) -> None:
    if skip:
        print("\n══ 阶段 B · 跳过（复用 test_cases.tested.md）══")
        _gate_after_stage_b(base, allow_fail=allow_fail)
        _build_unified_report(base)
        return
    print("\n══ 阶段 B · Newman → test_cases.tested.md + test-report.html ══")
    extra = ["--workdir", str(base), "--profiles", profiles]
    if only:
        extra.extend(["--only", only])
    if gen_first:
        extra.append("--gen-first")
    # Newman 有断言失败时仍要写 tested.md（FAIL 详情正是报告要记录的）；
    # 只有 newman 没产出报告（没跑起来）才直接中止。
    rc = run_py("run_newman.py", extra, cwd=base, check=False)
    if rc != 0 and not (base / "postman" / "newman-report.json").is_file():
        sys.exit(rc)
    tested = base / "test_cases.tested.md"
    before = tested.stat().st_mtime_ns if tested.is_file() else None
    rc2 = run_py("newman_to_tested.py", ["--workdir", str(base)], cwd=base, check=False)
    written = tested.is_file() and tested.stat().st_mtime_ns != before
    if rc2 != 0 and not written:
        sys.exit(rc2)  # 转换本身出错（非 Newman FAIL）
    # 统一 HTML 报告：与 tested.md 一样，无论 PASS/FAIL 都产出，方便门 3 排查
    _build_unified_report(base)
    reason = _newman_failure(base)
    if reason:
        print(f"\n📝 已写入 test_cases.tested.md（含 FAIL 详情）")
        _gate_after_stage_b(base, allow_fail=allow_fail)
    elif rc or rc2:
        sys.exit(rc or rc2)


def run_stage_c(
    base: Path, *, skip: bool = False, allow_fail: bool = False, gated: bool = False
) -> None:
    if not gated:  # 同一次 run 里阶段 B 已经检查过就不再重复
        _gate_after_stage_b(base, allow_fail=allow_fail)
    if skip:
        print("\n══ 阶段 C · 跳过（复用 test_cases.tested.xmind）══")
        return
    print("\n══ 阶段 C · newman_to_xmind.py ══")
    run_py(
        "newman_to_xmind.py",
        ["--workdir", str(base)],
        cwd=base,
    )


def run_stage_d(
    base: Path,
    only: str,
    profiles: str,
    skip_newman: bool,
    skip_capture: bool = False,
    allow_fail: bool = False,
    allow_local: bool = False,
) -> None:
    # 不再检查步骤①报告：阶段 D 会按环境重跑 Newman，失败由步骤③自己拦（门 3）
    print("\n══ 阶段 D · 多环境 Newman 报告截图 → report.xmind ══")
    extra = ["--workdir", str(base), "--profiles", profiles]
    if only:
        extra.extend(["--only", only])
    if skip_newman:
        extra.append("--skip-newman")
    if skip_capture:
        extra.append("--skip-capture")
    if allow_fail:
        extra.append("--allow-fail")
    if allow_local:
        extra.append("--allow-local")
    run_py("run_multi_env_report.py", extra, cwd=base)


def run_stage_html(
    base: Path,
    only: str,
    profiles: str,
    skip_newman: bool = False,
    allow_fail: bool = False,
    env_label: str = "",
    reuse_stage_b: bool = False,
) -> None:
    """阶段 HTML：只要 HTML 报告，不碰 xmind / 截图 / 嵌图，不依赖 B/C 产物。"""
    print("\n══ 阶段 HTML · 只出 HTML 报告（跳过 xmind / 截图 / 嵌图）══")
    extra = ["--workdir", str(base), "--profiles", profiles, "--html-only"]
    if only:
        extra.extend(["--only", only])
    if skip_newman:
        extra.append("--skip-newman")
    if allow_fail:
        extra.append("--allow-fail")
    if env_label:
        extra.extend(["--env-label", env_label])
    if reuse_stage_b:
        extra.append("--reuse-stage-b")
    run_py("run_multi_env_report.py", extra, cwd=base)


def run_stage_shots(
    base: Path,
    only: str,
    profiles: str,
    *,
    allow_fail: bool = False,
    allow_local: bool = False,
    env_label: str = "",
) -> None:
    """阶段 SHOTS：从已有统一报告切出白底中文卡片图（不重跑 Newman、不生成 xmind）。"""
    print("\n══ 阶段 SHOTS · 切报告卡片截图（复用已有报告，跳过 xmind）══")
    prof_path = base / profiles
    if not prof_path.is_file():
        sys.exit(f"❌ 缺少 {profiles}（先 tc2postman init）")
    pre = preflight_profiles(load_profiles(prof_path), parse_only(only), allow_local=allow_local)
    print(format_preflight_report(pre, prof_path))
    if not pre["ok"]:
        sys.exit(1)

    runnable = pre["runnable"]
    pass_mod = _import_script_module("_newman_pass")
    for prof in runnable:
        pid = prof["id"]
        h_src, j_src = _resolve_shots_source(base, prof)
        if not h_src and not j_src:
            sys.exit(f"❌ {_missing_report_hint(pid)}")
        if j_src:
            reason = pass_mod.newman_failure_summary(pass_mod.load_run(j_src))
            if reason and not allow_fail:
                sys.exit(
                    f"❌ [{pid}] Newman 未全部通过（{reason}），已中止切图。\n"
                    f"   经用户确认后加 --allow-fail 可带 FAIL 切图（门 3）"
                )
            if reason and allow_fail:
                print(f"  ⚠️  [{pid}] Newman 未全部通过（{reason}）；--allow-fail 已指定，继续切图")
        target_html = base / "postman" / f"test-report-{pid}.html"
        if not h_src:
            label = env_label or prof.get("label") or pid
            _build_unified_report(
                base,
                env_label=label,
                output=f"postman/test-report-{pid}.html",
                json_path=str(j_src.relative_to(base)),
            )
        run_py(
            "capture_newman_report_shots.py",
            ["--workdir", str(base), "--report", str(target_html.relative_to(base)), "--out", f"postman/screenshots/{pid}"],
            cwd=base,
        )


def _reuse_plan(base: Path, stages: list[str], only: str, profiles: str) -> dict:
    """与 workbench reuse.py 对齐的跳过策略。"""
    plan = {"b": False, "c": False, "d_newman": False, "d_capture": False}
    if "b" in stages:
        p = base / "test_cases.tested.md"
        plan["b"] = p.is_file() and p.stat().st_size >= 32
    if "c" in stages:
        p = base / "test_cases.tested.xmind"
        plan["c"] = p.is_file() and p.stat().st_size >= 512
    if "d" in stages:
        selected, _, _ = select_profiles(load_profiles(base / profiles), parse_only(only))
        profile_ids = [p["id"] for p in selected if p.get("id")]
        postman = base / "postman"
        if profile_ids:
            def _has_report(prof: dict) -> bool:
                for name in (f"test-report-{prof['id']}.html", f"report-{prof['id']}.html"):
                    rp = postman / name
                    if rp.is_file() and rp.stat().st_size >= 256:
                        return True
                return stage_b_report_is_for(base, prof)

            plan["d_newman"] = all(_has_report(p) for p in selected if p.get("id"))
            plan["d_capture"] = all(
                (postman / "screenshots" / pid).is_dir()
                and any((postman / "screenshots" / pid).glob("*.png"))
                for pid in profile_ids
            )
    return plan


def cmd_run(base: Path, args) -> None:
    stages = [s.strip().lower() for s in args.stage.split(",") if s.strip()]
    valid = {"b", "c", "d", "html", "shots", "report"}
    bad = [s for s in stages if s not in valid]
    if bad:
        sys.exit(f"❌ 未知阶段: {', '.join(bad)}（仅支持 b,c,d,html,shots,report）")

    if "shots" in stages and stages[0] != "shots":
        # shots 比 html / b 多拦本地地址；先查完再跑 Newman，避免跑完才发现不能截图
        pre = preflight_profiles(
            load_profiles(base / args.profiles), parse_only(args.only), allow_local=args.allow_local
        )
        if not pre["ok"]:
            print(format_preflight_report(pre, base / args.profiles))
            sys.exit(1)

    for stage in stages:
        if stage == "b":
            skip_b = args.reuse and _reuse_plan(base, stages, args.only, args.profiles)["b"]
            run_stage_b(
                base,
                args.gen_first,
                skip=skip_b,
                only=args.only,
                profiles=args.profiles,
                allow_fail=args.allow_fail,
            )
        elif stage == "c":
            skip_c = args.reuse and _reuse_plan(base, stages, args.only, args.profiles)["c"]
            run_stage_c(base, skip=skip_c, allow_fail=args.allow_fail, gated="b" in stages)
        elif stage == "d":
            plan = _reuse_plan(base, stages, args.only, args.profiles) if args.reuse else {}
            skip_newman = args.skip_newman or plan.get("d_newman", False)
            skip_capture = args.skip_capture or plan.get("d_capture", False)
            run_stage_d(
                base, args.only, args.profiles, skip_newman, skip_capture,
                allow_fail=args.allow_fail,
                allow_local=args.allow_local,
            )
        elif stage == "html":
            run_stage_html(
                base, args.only, args.profiles,
                skip_newman=args.skip_newman,
                allow_fail=args.allow_fail,
                env_label=args.env_label,
                reuse_stage_b=args.reuse or "b" in stages,
            )
        elif stage == "shots":
            run_stage_shots(
                base, args.only, args.profiles,
                allow_fail=args.allow_fail,
                allow_local=args.allow_local,
                env_label=args.env_label,
            )
        elif stage == "report":
            run_stage_report(base, env_label=args.env_label)

    print(f"\n✅ 完成 · {base}")
    if {"html", "shots", "d"} & set(stages):
        left = ready_but_unselected(load_profiles(base / args.profiles), parse_only(args.only))
        if left:
            print(f"📌 本次只出了 {args.only}；{', '.join(left)} 凭证已填好但没跑，收尾前先确认要不要一起出")


def main():
    args = parse_args()
    base = resolve_workdir(args.workdir)
    if args.command == "init":
        cmd_init(base, args.prefix)
    elif args.command == "check":
        cmd_check(base, args.stage, args.profiles, args.only, args.allow_local)
    elif args.command == "run":
        cmd_run(base, args)


if __name__ == "__main__":
    main()
