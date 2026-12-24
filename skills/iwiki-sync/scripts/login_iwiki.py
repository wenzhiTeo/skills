#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
login_iwiki.py — 弹窗登录 iWiki 并自动抓取可用 Cookie

核心逻辑：
  1. 用独立 Chromium 弹窗（独立 profile，不占用也不关闭日常 Chrome）
  2. 统一浏览器 User-Agent，与后续 sync_iwiki.py 请求保持严格一致
  3. 登录态权威判定：优先用 GET /tencent/api/v2/user/current（失败时回退映射表首个 doc_id），
     不再硬编码单个文档 ID
  4. Cookie 按域优先级去重（iwiki.tencent.com > *.tencent.com > woa.com），保存至 ~/.iwiki_cookie
  5. 等待 MFA / SSO 二次认证期间只读探测、绝不导航/刷新页面

用法:
  python3 ~/.claude/skills/iwiki-sync/scripts/login_iwiki.py                  # 登录并抓取 Cookie
  python3 ~/.claude/skills/iwiki-sync/scripts/login_iwiki.py --timeout 900    # 延长 MFA 等待
  python3 ~/.claude/skills/iwiki-sync/scripts/login_iwiki.py --check          # 检查已存 Cookie 是否有效
  python3 ~/.claude/skills/iwiki-sync/scripts/login_iwiki.py --reset          # 重置持久化 Profile
"""

import argparse
import os
import shutil
import sys
import time
from urllib.parse import urlparse

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

COOKIE_FILE = os.path.expanduser("~/.iwiki_cookie")
UA_FILE = os.path.expanduser("~/.iwiki_user_agent")
PROFILE_DIR = os.path.expanduser("~/.iwiki_playwright_profile")
IWIKI_DASHBOARD = "https://iwiki.tencent.com/dashboard"
IWIKI_DOMAIN_MARKER = "iwiki.tencent.com"
TRIGGER_FILE = os.path.expanduser("~/.iwiki_login_done")

AUTH_COOKIE_HINTS = frozenset({
    "sid", "ksid", "x-open-sid", "x-open-authc-sid", "tof_auth",
    "oauth2_origin_authorize", "x-client-ssid",
})

AUTH_PAGE_MARKERS = (
    "tai.it.tencent.com",
    "odc-login",
    "login_challenge",
    "/login",
    "mfa",
    "verify",
    "challenge",
)

COMMON_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)


# ---------------------------------------------------------------------------
# Cookie 域优先级排序与组装
# ---------------------------------------------------------------------------

def cookie_domain_priority(domain):
    """域名优先级：越靠近 iwiki.tencent.com 优先级越高（数值越小越优先）。"""
    d = (domain or "").lower().lstrip(".")
    if d == IWIKI_DOMAIN_MARKER:
        return (0, -len(d))
    if d.endswith("." + IWIKI_DOMAIN_MARKER) or "iwiki" in d:
        return (1, -len(d))
    if d == "tencent.com" or d.endswith(".tencent.com"):
        return (2, -len(d))
    if d == "woa.com" or d.endswith(".woa.com"):
        return (3, -len(d))
    return (99, 0)


def select_iwiki_cookies(cookies):
    """筛选并按域优先级去重 iWiki / tencent.com / woa.com 相关 Cookie。"""
    candidates = []
    for c in cookies or []:
        domain = (c.get("domain") or "").lower()
        name = c.get("name") or ""
        value = c.get("value") or ""
        if not name or not value:
            continue
        prio = cookie_domain_priority(domain)
        if prio[0] >= 99:
            continue
        candidates.append((prio, name, value))

    candidates.sort(key=lambda item: item[0])
    parts, names, seen = [], [], set()
    for _, name, value in candidates:
        if name not in seen:
            seen.add(name)
            parts.append(f"{name}={value}")
            names.append(name)
    return parts, names


def build_cookie_header(cookies):
    """把 CDP Cookie 按域优先级组装成可直接用于 API 请求的 Cookie 头。"""
    parts, _ = select_iwiki_cookies(cookies)
    return "; ".join(parts)


# ---------------------------------------------------------------------------
# 动态探针（优先 /v2/user/current，失败时回退映射表首个 doc_id）
# ---------------------------------------------------------------------------

def get_fallback_probe_doc_id():
    try:
        from sync_iwiki import load_mapping
        mapping = load_mapping()
        for doc_id in mapping.values():
            if doc_id:
                return int(doc_id)
    except Exception:
        pass
    return None


def probe_cookie_via_api(cookie_header, user_agent=COMMON_USER_AGENT):
    """使用真实 API 校验 Cookie，返回 (ok: bool, detail: str)。"""
    if not cookie_header:
        return False, "Cookie 为空"
    from sync_iwiki import IWikiClient, is_auth_error

    client = IWikiClient(cookie_header, user_agent=user_agent)
    try:
        resp = client.get_current_user()
        if resp.get("code") == "Ok":
            data = resp.get("data") or {}
            staff = data.get("staff_id") or data.get("username") or data.get("name") or "已登录用户"
            return True, f"用户接口校验通过（当前用户: {staff}）"
    except Exception as e:
        if is_auth_error(e):
            return False, str(e)

    # 兜底：若 /user/current 结构变更或无权限，回退查映射表首个已注册文档的元数据
    fallback_id = get_fallback_probe_doc_id()
    if fallback_id is not None:
        try:
            resp = client.get_metadata(fallback_id)
            if resp.get("code") == "Ok":
                title = (resp.get("data") or {}).get("title", "(未命名)")
                modifier = (resp.get("data") or {}).get("last_modifier", "")
                return True, f"文档元数据校验通过（ID: {fallback_id} | 标题: {title} | 最近修改者: {modifier}）"
            return False, f"API 返回非成功响应: {resp}"
        except Exception as e:
            return False, str(e)

    return False, "用户接口未返回 Ok 且本地映射表无可用兜底文档"


def validate_cookie_via_api(cookie_header, user_agent):
    ok, _ = probe_cookie_via_api(cookie_header, user_agent=user_agent)
    return ok


# ---------------------------------------------------------------------------
# CDP / 浏览器会话探测
# ---------------------------------------------------------------------------

def capture_cookies_via_cdp(page):
    """通过 Chrome DevTools Protocol 读取所有域的完整 Cookie（含 httpOnly）。"""
    cdp_session = page.context.new_cdp_session(page)
    try:
        result = cdp_session.send("Network.getAllCookies")
        return result.get("cookies", [])
    finally:
        cdp_session.detach()


def get_browser_cookies(context):
    """读取浏览器级全量 Cookie，不依赖当前标签页、不依赖页面 URL。"""
    if context is None:
        return []
    for pg in list(context.pages):
        try:
            session = context.new_cdp_session(pg)
            try:
                return session.send("Network.getAllCookies").get("cookies", [])
            finally:
                session.detach()
        except Exception:
            continue
    return []


def check_browser_session(context, user_agent):
    """浏览器含任一 SSO 认证凭据且 API 校验通过 → 返回可用 Cookie 头。"""
    cookies = get_browser_cookies(context)
    names = {c.get("name", "") for c in cookies}
    if not (names & AUTH_COOKIE_HINTS):
        return None
    header = build_cookie_header(cookies)
    return header if validate_cookie_via_api(header, user_agent) else None


def filter_and_save_cookies(all_cookies, user_agent=COMMON_USER_AGENT):
    """按域优先级筛选 Cookie 写入 ~/.iwiki_cookie，同时记录 UA。"""
    parts, names = select_iwiki_cookies(all_cookies)
    if not parts:
        print("  ✗ 未找到相关 Cookie，请确认已在页面成功登录", flush=True)
        return 0, []

    cookie_str = "; ".join(parts)
    with open(COOKIE_FILE, "w", encoding="utf-8") as f:
        f.write(cookie_str)
    os.chmod(COOKIE_FILE, 0o600)

    with open(UA_FILE, "w", encoding="utf-8") as f:
        f.write(user_agent)

    print(f"  ✅ 已保存 {len(parts)} 条 Cookie 到 {COOKIE_FILE}", flush=True)
    hints = set(names) & AUTH_COOKIE_HINTS
    if hints:
        print(f"  ✅ 已捕获 SSO 认证凭据（{len(names)} 条，命中 {', '.join(sorted(hints))}）", flush=True)
    else:
        print(f"  ⚠ 未检测到常见认证凭据，清单: {names}", flush=True)
    return len(parts), names


def is_auth_page(url):
    """按 hostname 判断是否停留在 SSO / MFA 认证页（避免被 redirect 参数误导）。"""
    if not url:
        return False
    lower = url.lower()
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        host = ""
    if host == IWIKI_DOMAIN_MARKER or host.endswith("." + IWIKI_DOMAIN_MARKER):
        return False
    return any(marker in lower for marker in AUTH_PAGE_MARKERS)


def is_logged_in(page, allow_navigate=False):
    """页面内同源探测（优先 /v2/user/current，失败回退动态 doc_id），等待期绝不导航。"""
    try:
        url = page.url
        host = (urlparse(url).hostname or "").lower() if url else ""
        on_iwiki = host == IWIKI_DOMAIN_MARKER or host.endswith("." + IWIKI_DOMAIN_MARKER)
        if not on_iwiki:
            if allow_navigate and not is_auth_page(url):
                print("    [probe] 启动兜底：当前 URL 不在 iwiki 域且非认证页，导航到 dashboard...", flush=True)
                try:
                    page.goto(IWIKI_DASHBOARD, wait_until="domcontentloaded", timeout=15000)
                except Exception as nav_e:
                    print(f"    [probe] 导航 iwiki 失败: {nav_e}", flush=True)
                    return False
                url = page.url
                host = (urlparse(url).hostname or "").lower() if url else ""
                print(f"    [probe] 导航后 URL: {url[:90]}", flush=True)
                if not (host == IWIKI_DOMAIN_MARKER or host.endswith("." + IWIKI_DOMAIN_MARKER)):
                    return False
            else:
                return False

        fallback_id = get_fallback_probe_doc_id()
        endpoints = ["/tencent/api/v2/user/current"]
        if fallback_id is not None:
            endpoints.append(f"/tencent/api/v2/doc/detail/metadata?id={fallback_id}")

        result = page.evaluate("""
            async (endpoints) => {
                let lastReason = 'no_endpoint';
                for (const ep of endpoints) {
                    const ctrl = new AbortController();
                    const timer = setTimeout(() => ctrl.abort(), 3000);
                    try {
                        const resp = await fetch(ep, {
                            credentials: 'include',
                            signal: ctrl.signal,
                            headers: { 'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest' }
                        });
                        if (resp.redirected) { lastReason = 'redirected'; continue; }
                        if (resp.status !== 200) { lastReason = 'status_' + resp.status; continue; }
                        const data = await resp.json();
                        if (data.code === 'Ok') return { ok: true, ep };
                        lastReason = 'code_' + data.code;
                    } catch (e) {
                        lastReason = 'eval_error: ' + (e && e.message ? e.message : String(e));
                    } finally {
                        clearTimeout(timer);
                    }
                }
                return { ok: false, reason: lastReason };
            }
        """, endpoints)
        if isinstance(result, dict) and result.get("ok"):
            print(f"    [probe] API 探测返回 Ok ({result.get('ep')})", flush=True)
            return True
        reason = result.get("reason", "unknown") if isinstance(result, dict) else str(result)
        print(f"    [probe] 探测未通过: {reason}", flush=True)
        return False
    except Exception as e:
        print(f"    [probe] is_logged_in 异常: {type(e).__name__}: {e}", flush=True)
        return False


def wait_for_login(page, timeout_seconds=600, context=None):
    """等待用户在浏览器中完成登录（含 MFA 二次认证），全程只读不刷新。"""
    print(f"› 等待登录完成（最长等待 {timeout_seconds} 秒）...", flush=True)
    print("  （认证期间脚本不会刷新页面，可安心完成 MFA 二次验证）", flush=True)
    print(f"  （若已完成登录但窗口未自动关闭: touch {TRIGGER_FILE} 立即抓取）", flush=True)
    start = time.time()
    last_url = ""
    probe_count = 0
    mfa_notified = False
    last_api_check = 0.0
    last_heartbeat = start
    cookie_state = "未齐备"
    try:
        os.remove(TRIGGER_FILE)
    except Exception:
        pass

    while time.time() - start < timeout_seconds:
        try:
            if os.path.exists(TRIGGER_FILE):
                print("  ✅ 检测到手动确认文件，立即抓取 Cookie", flush=True)
                return page

            now = time.time()
            if now - last_api_check >= 5:
                last_api_check = now
                cookies = get_browser_cookies(context)
                names = {c.get("name", "") for c in cookies}
                hints = names & AUTH_COOKIE_HINTS
                cookie_state = f"{len(cookies)}条/凭据{'就绪' if hints else '未就绪'}"
                if hints:
                    header = build_cookie_header(cookies)
                    if validate_cookie_via_api(header, COMMON_USER_AGENT):
                        print(f"  ✅ 检测到登录成功！（Cookie + API 校验通过，命中 {','.join(sorted(hints))}，第 {probe_count} 次探测）", flush=True)
                        return page

            current_url = page.url
            if current_url != last_url:
                elapsed = int(time.time() - start)
                print(f"  [{elapsed}s] 页面已流转至: {current_url[:75]}", flush=True)
                last_url = current_url

            if not mfa_notified:
                all_urls = [current_url]
                if context is not None:
                    for pg in context.pages:
                        try:
                            all_urls.append(pg.url)
                        except Exception:
                            pass
                if any(is_auth_page(u) for u in all_urls):
                    mfa_notified = True
                    print()
                    print("  ┌───────────────────────────────────────────────────┐")
                    print("  │  检测到 SSO / MFA 认证页                          │")
                    print("  │  脚本已停止主动跳转，请在此窗口中完成二次验证     │")
                    print("  │  验证通过后浏览器会自动跳回 iWiki，无需手动操作   │")
                    print("  └───────────────────────────────────────────────────┘")
                    print()

            probe_count += 1
            if is_logged_in(page):
                print(f"  ✅ 检测到登录成功！（第 {probe_count} 次探测，主标签页）", flush=True)
                return page
            if context is not None:
                for idx, pg in enumerate(context.pages):
                    if pg is page:
                        continue
                    try:
                        pg_url = pg.url
                    except Exception:
                        continue
                    if IWIKI_DOMAIN_MARKER not in pg_url:
                        continue
                    probe_count += 1
                    if is_logged_in(pg):
                        print(f"  ✅ 检测到登录成功！（第 {probe_count} 次探测，标签页 {idx}）", flush=True)
                        return pg

            if now - last_heartbeat >= 10:
                last_heartbeat = now
                print(f"  [{int(now - start)}s] 等待登录中… (探测 {probe_count} 次, Cookie {cookie_state}, {current_url[:55]})", flush=True)
        except Exception as e:
            elapsed = int(time.time() - start)
            print(f"  [{elapsed}s] wait_for_login 轮询异常（非致命）: {type(e).__name__}: {e}", flush=True)
        time.sleep(2)

    print(f"  ✗ 等待超时（{timeout_seconds} 秒），共探测 {probe_count} 次", flush=True)
    print(f"  ✗ 最终 URL: {page.url[:90]}", flush=True)
    print("  ✗ 如需更长等待时间，可加 --timeout 900 重新运行", flush=True)
    return None


def do_login_and_capture(timeout_seconds=600):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        print("› 正在打开独立登录窗口...", flush=True)
        print(f"  （独立持久化 Profile: {PROFILE_DIR}）", flush=True)

        context = p.chromium.launch_persistent_context(
            PROFILE_DIR,
            headless=False,
            user_agent=COMMON_USER_AGENT,
            viewport={"width": 1280, "height": 850},
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )

        try:
            page = context.pages[0] if context.pages else context.new_page()

            print(f"› 正在访问 {IWIKI_DASHBOARD} ...", flush=True)
            try:
                page.goto(IWIKI_DASHBOARD, wait_until="networkidle", timeout=30000)
                print(f"  goto 完成，当前 URL: {page.url[:90]}", flush=True)
            except Exception as e:
                print(f"  goto 异常（非致命）: {type(e).__name__}: {e}", flush=True)

            if check_browser_session(context, COMMON_USER_AGENT) or is_logged_in(page, allow_navigate=True):
                print("  ✅ 历史 Session 仍然有效，无需重新输入账号密码", flush=True)
            else:
                print()
                print("  ┌─────────────────────────────────────────────┐")
                print("  │  请在弹出的浏览器窗口中完成 iWiki 登录     │")
                print("  │  含 MFA 二次验证时页面不会被脚本刷新       │")
                print("  │  登录成功后脚本将自动捕获凭据并关闭窗口   │")
                print("  └─────────────────────────────────────────────┘")
                print()

                def _on_page(new_page):
                    print(f"  [event] 检测到新标签页: {new_page.url[:90]}", flush=True)
                context.on("page", _on_page)

                logged_page = wait_for_login(page, timeout_seconds=timeout_seconds, context=context)
                if logged_page is None:
                    if check_browser_session(context, COMMON_USER_AGENT):
                        print("  ✅ 兜底校验通过：浏览器 Cookie 已可正常调用 iWiki API", flush=True)
                        logged_page = page
                    else:
                        for idx, pg in enumerate(context.pages):
                            print(f"  [fallback] 检查第 {idx} 个标签页: {pg.url[:90]}", flush=True)
                            if is_logged_in(pg):
                                logged_page = pg
                                break
                        if logged_page is None:
                            print("  ✗ 未能检测到登录态，可加 --timeout 延长等待后重试", flush=True)
                            return 0, []
                        print("  ✅ 在其他标签页检测到登录态，继续抓取 Cookie", flush=True)
                page = logged_page

            try:
                page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                time.sleep(2)

            print("› 通过 CDP 导出完整 Cookie 凭据...", flush=True)
            all_cookies = capture_cookies_via_cdp(page)
            count, names = filter_and_save_cookies(all_cookies, COMMON_USER_AGENT)
            return count, names
        finally:
            try:
                context.close()
            except Exception:
                pass
            print("› 登录窗口已自动安全关闭", flush=True)


def check_cookie_valid():
    """验证本地保存的 Cookie 是否能成功调通 iWiki API。"""
    if not os.path.exists(COOKIE_FILE):
        print(f"✗ 尚未找到凭据文件: {COOKIE_FILE}")
        return False

    with open(COOKIE_FILE, "r", encoding="utf-8") as f:
        cookie = f.read().strip()
    if not cookie:
        print(f"✗ 凭据文件为空: {COOKIE_FILE}")
        return False

    from sync_iwiki import get_user_agent, is_auth_error

    ok, detail = probe_cookie_via_api(cookie, user_agent=get_user_agent())
    if ok:
        print("✅ Cookie 验证完全有效！可正常读写 iWiki")
        print(f"   {detail}")
        return True

    if is_auth_error(detail):
        print("✗ Cookie 已失效或已过期（重定向至登录页），请运行 login_iwiki.py 重新登录")
    else:
        print(f"✗ 验证失败: {detail}")
    return False


def main():
    parser = argparse.ArgumentParser(description="iWiki 登录与 Cookie 自动抓取工具")
    parser.add_argument("--check", action="store_true", help="只验证已保存的 Cookie 是否有效")
    parser.add_argument("--reset", action="store_true", help="清空持久化 Profile（下次需重新输入账号密码）")
    parser.add_argument("--timeout", type=int, default=600,
                        help="等待完成登录/MFA 的最长秒数（默认 600，认证较慢可加大）")
    args = parser.parse_args()

    if args.reset:
        if os.path.exists(PROFILE_DIR):
            shutil.rmtree(PROFILE_DIR)
            print(f"✅ 已清空 Profile 缓存: {PROFILE_DIR}")
        if os.path.exists(COOKIE_FILE):
            os.remove(COOKIE_FILE)
            print(f"✅ 已移除旧 Cookie 文件: {COOKIE_FILE}")
        if not args.check:
            return

    if args.check:
        sys.exit(0 if check_cookie_valid() else 1)

    print("=" * 60)
    print("        iWiki Cookie 自动抓取工具")
    print("=" * 60)

    count, _ = do_login_and_capture(timeout_seconds=args.timeout)

    if count > 0:
        print("\n› 正在进行 API 连通性最终校验...")
        valid = check_cookie_valid()
        print("=" * 60)
        if valid:
            sync_script = os.path.join(SCRIPT_DIR, "sync_iwiki.py")
            print("  🎉 流程完毕！Cookie 已就绪，可以直接使用同步命令：")
            print(f"     python3 {sync_script} --changed")
        else:
            print("  ⚠ Cookie 已抓取，但接口校验未通过，请检查网络或重新运行")
        print("=" * 60)
    else:
        print("\n✗ 未能完成 Cookie 提取，请重试")


if __name__ == "__main__":
    main()
