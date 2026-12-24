"""Shared run_profiles helpers（门 2 的唯一实现，见 SKILL.md「门控」）.

选环境规则（只有这一套）：
- 传了 --only：只跑列出的环境（忽略 enabled）；列出的环境 baseUrl 未填 → 报错
- 没传 --only：跑 enabled 不为 false 且 baseUrl 已填写的环境；其余静默跳过
"""
from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

_PLACEHOLDER_RE = re.compile(r"<[^>]+>")
_PLACEHOLDER_HINTS = ("paste-jwt", "your-domain", "your_")
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}


def looks_placeholder(value: object) -> bool:
    if value is None:
        return True
    s = str(value).strip()
    if not s:
        return True
    if _PLACEHOLDER_RE.search(s):
        return True
    low = s.lower()
    return any(h in low for h in _PLACEHOLDER_HINTS)


def is_local_base_url(base_url: str) -> bool:
    try:
        host = (urlparse(base_url).hostname or "").lower()
    except Exception:
        return False
    return host in _LOCAL_HOSTS


def parse_only(only: str | None) -> set[str] | None:
    ids = {x.strip() for x in (only or "").split(",") if x.strip()}
    return ids or None


def load_profiles(path: Path) -> list[dict]:
    """读取 profiles；文件缺失 / 损坏返回 []（调用方决定是否报错）。"""
    if not path.is_file():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("profiles", []) or []
    except (json.JSONDecodeError, OSError):
        return []


def select_profiles(
    profiles: list[dict],
    only_ids: set[str] | None = None,
) -> tuple[list[dict], list[tuple[str, str]], list[str]]:
    """按选环境规则筛选。返回 (selected, skipped[(id, reason)], errors)。"""
    selected: list[dict] = []
    skipped: list[tuple[str, str]] = []
    errors: list[str] = []

    if only_ids:
        known = {p.get("id") for p in profiles}
        for pid in sorted(only_ids - known):
            errors.append(f"--only {pid}：run_profiles.local.json 中没有这个环境")
        for p in profiles:
            pid = p.get("id") or "?"
            if pid not in only_ids:
                continue
            if looks_placeholder(p.get("baseUrl")):
                errors.append(f"[{pid}] baseUrl 未填写（仍为空或占位符）")
            else:
                selected.append(p)
        return selected, skipped, errors

    for p in profiles:
        pid = p.get("id") or "?"
        if p.get("enabled") is False:
            skipped.append((pid, "enabled=false"))
        elif looks_placeholder(p.get("baseUrl")):
            skipped.append((pid, "baseUrl 未填写"))
        else:
            selected.append(p)
    return selected, skipped, errors


def has_credential(profile: dict) -> bool:
    return not looks_placeholder(profile.get("authorization")) or not looks_placeholder(
        profile.get("cookie")
    )


def token_expiry(profile: dict) -> float | None:
    """authorization 是带 exp 的 JWT 时返回过期时间戳；不是 JWT / 没填返回 None（只解码，不校验签名）。"""
    parts = str(profile.get("authorization") or "").strip().split()
    segments = parts[-1].split(".") if parts else []
    if len(segments) != 3:
        return None
    try:
        payload = segments[1] + "=" * (-len(segments[1]) % 4)
        exp = json.loads(base64.urlsafe_b64decode(payload)).get("exp")
    except (ValueError, AttributeError):
        return None
    return float(exp) if isinstance(exp, (int, float)) else None


def expired_token_issue(profile: dict) -> str:
    """远程环境的 authorization 已过期时返回说明，否则返回空串。"""
    exp = token_expiry(profile)
    if exp is None or exp > time.time() or is_local_base_url(profile.get("baseUrl", "")):
        return ""
    hours = (time.time() - exp) / 3600
    ago = f"{hours / 24:.0f} 天" if hours >= 48 else f"{hours:.1f} 小时"
    return f"[{profile.get('id', '?')}] authorization 已过期 {ago}；用 browser-token-fill 重新带入"


def is_remote_ready(profile: dict) -> bool:
    """远程 baseUrl 已填、凭证已填且没过期：不需要用户再补任何东西就能跑。"""
    base = profile.get("baseUrl")
    return (
        profile.get("enabled") is not False
        and not looks_placeholder(base)
        and not is_local_base_url(str(base))
        and has_credential(profile)
        and not expired_token_issue(profile)
    )


def ready_but_unselected(profiles: list[dict], only_ids: set[str] | None) -> list[str]:
    """传了 --only 时，已经能跑却没被选中的环境 id（防止漏环境后整轮返工）。"""
    if not only_ids:
        return []
    return [p["id"] for p in profiles if p.get("id") and p["id"] not in only_ids and is_remote_ready(p)]


def _norm_url(url: object) -> str:
    return str(url or "").strip().rstrip("/")


def stage_b_report_is_for(base: Path, profile: dict) -> bool:
    """阶段 B 的 newman-report.json 是不是用这个环境跑出来的（按报告里记录的 baseUrl 判断）。

    报告文件名不带环境，不核对就复用会把 test 的结果当成 pre 截图。
    """
    path = base / "postman" / "newman-report.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    for scope in ((data.get("environment") or {}).get("values"), (data.get("collection") or {}).get("variable")):
        for var in scope or []:
            if isinstance(var, dict) and var.get("key") == "baseUrl":
                return bool(_norm_url(var.get("value"))) and _norm_url(var["value"]) == _norm_url(profile.get("baseUrl"))
    return False


def fresh_stage_b_report(base: Path, profile: dict) -> bool:
    """阶段 B 的结果能不能直接当这个环境的结果：同一个 baseUrl，且跑完之后用例和 fixture 都没再改。"""
    if not stage_b_report_is_for(base, profile):
        return False
    ran_at = (base / "postman" / "newman-report.json").stat().st_mtime
    inputs = (base / "postman" / "collection.json", base / FIXTURES_FILE)
    return all(p.stat().st_mtime <= ran_at for p in inputs if p.is_file())


def preflight_profiles(
    profiles: list[dict],
    only_ids: set[str] | None = None,
    *,
    allow_local: bool = False,
    local_reason: str = "",
) -> dict:
    """门 2 预检（阶段 D / SHOTS / HTML）。返回 {ok, runnable, skipped, blockers, warnings}。

    local_reason：覆盖「放宽本地地址」时给出的原因文案（阶段 HTML 自测模式用）。
    """
    runnable, skipped, blockers = select_profiles(profiles, only_ids)
    warnings: list[str] = []

    for p in runnable:
        pid = p.get("id", "?")
        base = p.get("baseUrl", "")
        if not p.get("xmind_slot"):
            blockers.append(f"[{pid}] 缺 xmind_slot（如 【测试环境】）")
        if is_local_base_url(base):
            if allow_local:
                warnings.append(
                    f"[{pid}] 本地 baseUrl，"
                    + (local_reason or "截图不可作为交付物（--allow-local 已指定）")
                )
            else:
                blockers.append(
                    f"[{pid}] baseUrl 是本地地址（{base}），截图不能交付；"
                    f"请改远程域名，或经用户同意后加 --allow-local"
                )
        elif not has_credential(p):
            blockers.append(f"[{pid}] 远程环境需填 authorization 或 cookie（向用户索要，勿猜 token）")
        else:
            expired = expired_token_issue(p)
            if expired and looks_placeholder(p.get("cookie")):
                blockers.append(expired)
            elif expired:
                warnings.append(expired + "（cookie 已填，本次仍会跑，可能 401）")

    ready = ready_but_unselected(profiles, only_ids)
    if ready:
        together = ",".join(p["id"] for p in profiles if p.get("id") in (only_ids or set()) | set(ready))
        warnings.append(
            f"[{', '.join(ready)}] 凭证已填好但不在 --only 里，本次不会跑；"
            f"用户没说不要的话，一起跑：--only {together}"
        )

    if not runnable and not blockers:
        blockers.append("没有可跑的环境：请填写 run_profiles.local.json 的 baseUrl，或用 --only 指定")

    return {
        "ok": not blockers,
        "runnable": runnable,
        "skipped": skipped,
        "blockers": blockers,
        "warnings": warnings,
    }


def profile_to_newman_env_vars(profile: dict) -> list[tuple[str, str]]:
    """run_profiles 字段 → newman --env-var（强覆盖同名 collection 变量）。"""
    pairs: list[tuple[str, str]] = []
    for key in ("baseUrl", "authorization", "cookie"):
        value = (profile.get(key) or "").strip()
        if value and not looks_placeholder(value):
            pairs.append((key, value))
    return pairs


FIXTURES_FILE = "fixtures.env.json"
_RESERVED_FIXTURE_KEYS = {"baseUrl", "authorization", "cookie"}


def load_env_fixtures(base: Path) -> dict[str, dict[str, str]]:
    """读业务目录 fixtures.env.json：{环境 id: {collection 变量名: 值}}，以 _ 开头的键忽略。

    文件缺失返回 {}；格式错误抛 ValueError（由 check / run 报出来，不静默吞掉）。
    """
    path = base / FIXTURES_FILE
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"{FIXTURES_FILE} 不是合法 JSON：{e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"{FIXTURES_FILE} 顶层应为对象：{{\"pre\": {{\"变量名\": \"值\"}}}}")
    out: dict[str, dict[str, str]] = {}
    for pid, mapping in data.items():
        if pid.startswith("_"):
            continue
        if not isinstance(mapping, dict):
            raise ValueError(f"{FIXTURES_FILE} 的 [{pid}] 应为对象")
        out[pid] = {k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                    for k, v in mapping.items() if not k.startswith("_")}
    return out


def env_fixture_vars(base: Path, pid: str) -> list[tuple[str, str]]:
    """某环境的 fixture 覆盖 → newman --env-var 对；保留键（baseUrl/凭证）不在这里注入。"""
    mapping = load_env_fixtures(base).get(pid, {})
    return [(k, v) for k, v in mapping.items() if k not in _RESERVED_FIXTURE_KEYS]


def check_env_fixtures(base: Path) -> list[str]:
    """校验 fixtures.env.json：可解析、不含保留键、变量名都在 collection.variable 里。"""
    try:
        fixtures = load_env_fixtures(base)
    except ValueError as e:
        return [str(e)]
    if not fixtures:
        return []
    issues: list[str] = []
    known: set[str] | None = None
    collection_text = ""
    collection = base / "postman" / "collection.json"
    if collection.is_file():
        try:
            collection_text = collection.read_text(encoding="utf-8")
            variables = json.loads(collection_text).get("variable", []) or []
            known = {v.get("key") for v in variables if isinstance(v, dict)}
        except (json.JSONDecodeError, OSError):
            known = None
    for pid, mapping in fixtures.items():
        for key in mapping:
            if key in _RESERVED_FIXTURE_KEYS:
                issues.append(f"{FIXTURES_FILE} [{pid}].{key}：baseUrl / 凭证只能写在 run_profiles.local.json")
            elif known is not None and key not in known:
                issues.append(f"{FIXTURES_FILE} [{pid}].{key}：collection.variable 里没有这个变量（拼错或未在 COLLECTION_VARIABLES 声明）")
    # --env-var 进的是 environment 作用域：pm.collectionVariables.get 读不到覆盖值，会静默用回默认 fixture
    overridden = {k for m in fixtures.values() for k in m if k not in _RESERVED_FIXTURE_KEYS}
    for key in sorted(overridden):
        if re.search(r"collectionVariables\.get\(\s*\\?['\"]" + re.escape(key) + r"\\?['\"]", collection_text):
            issues.append(
                f"collection 脚本用 pm.collectionVariables.get('{key}') 读 fixture，环境覆盖不生效；"
                f"改成 pm.variables.get('{key}')（请求体用 {{{{{key}}}}}）"
            )
    return issues


def format_fixture_vars(pid: str, pairs: list[tuple[str, str]]) -> str:
    if not pairs:
        return ""
    body = ", ".join(f"{k}={v if len(v) <= 40 else v[:37] + '…'}" for k, v in pairs)
    return f"🧪 [{pid}] {FIXTURES_FILE} 覆盖 {len(pairs)} 个变量：{body}"


_SECRET_ENV_KEYS = ("authorization", "cookie", "token")


def redact_cmd(cmd: list[str]) -> str:
    """格式化待打印命令，对 --env-var 中含凭证的值脱敏，防止 JWT/Cookie 泄露到终端或日志。"""
    out: list[str] = []
    redact_next = False
    for arg in cmd:
        if redact_next:
            redact_next = False
            if "=" in arg:
                k, v = arg.split("=", 1)
                if k.strip().lower() in _SECRET_ENV_KEYS and v:
                    shown = (v[:16] + "…***") if len(v) > 20 else "***"
                    out.append(f"{k}={shown}")
                    continue
            out.append(arg)
            continue
        if arg == "--env-var":
            redact_next = True
        out.append(arg)
    return " ".join(out)


def pick_stage_b_profile(base: Path, profiles_rel: str, only: str = "") -> dict | None:
    """步骤①环境：--only 的第一个；否则优先 test，再取第一个可跑环境（本地地址可用）。"""
    selected, _, _ = select_profiles(load_profiles(base / profiles_rel), parse_only(only))
    for p in selected:
        if p.get("id") == "test":
            return p
    return selected[0] if selected else None


def format_preflight_report(result: dict, profiles_path: Path) -> str:
    lines = [f"🚪 门2 profiles 预检 · {profiles_path.name}"]
    for pid, reason in result["skipped"]:
        lines.append(f"  ⏭  [{pid}] {reason}")
    for p in result["runnable"]:
        base = p.get("baseUrl", "")
        scope = "本地" if is_local_base_url(base) else "远程"
        auth_txt = "auth 已填" if has_credential(p) else "auth 空"
        lines.append(f"  ·  [{p.get('id', '?')}] {scope} · {base} · {auth_txt}")
    for w in result["warnings"]:
        lines.append(f"  ⚠️  {w}")
    for b in result["blockers"]:
        lines.append(f"  ❌ {b}")
    if result["ok"]:
        ids = ", ".join(p["id"] for p in result["runnable"])
        lines.append(f"→ ✅ 可跑 {len(result['runnable'])} 个环境：[{ids}]")
    else:
        lines.append("→ 请编辑 run_profiles.local.json 后重试")
    return "\n".join(lines)
