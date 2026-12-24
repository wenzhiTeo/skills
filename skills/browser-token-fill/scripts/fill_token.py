#!/usr/bin/env python3
"""用本机浏览器的登录态生成或填写 run_profiles.local.json（仅 macOS）.

默认打开一个专用 Chrome 窗口（见 chrome_capture.py），用户登录后自动从接口请求里取。
--manual：在用户日常浏览器里打开，用户对一个接口请求点 Copy as cURL，从剪贴板解析。
任何输出都不包含 token / cookie 的内容，只报长度和过期时间。

  fill_token.py fill                                   # 所有环境一次拿齐，写成独立文件 output/run_profiles.local.json
  fill_token.py fill   --workdir <业务测试目录> --env pre   # 点名了目录才改项目里的文件
  fill_token.py status
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import chrome_capture

SKILL_DIR = Path(__file__).resolve().parent.parent
# 内网域名只放在这个文件里（*.local.json 不入库），仓库里只有 environments.example.json
CONFIG = SKILL_DIR / "config/environments.local.json"
# 没指定目录时的产物，同样不入库
OUTPUT = SKILL_DIR / "output/run_profiles.local.json"
LABELS = {"test": "测试环境", "pre": "预发布", "prod": "正式"}
LOCAL_HOSTS = {"localhost", "127.0.0.1"}

PLACEHOLDER_RE = re.compile(r"<[^>]+>")
ANSI_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "'": "'", '"': '"'}
UTF8_ENV = {**os.environ, "LC_ALL": "en_US.UTF-8"}


# ---------- 剪贴板 / 浏览器 ----------

def read_clipboard() -> str:
    out = subprocess.run(["pbpaste"], capture_output=True, env=UTF8_ENV, check=True).stdout
    return out.decode("utf-8", errors="replace")


def clear_clipboard() -> None:
    subprocess.run(["pbcopy"], input=b"", env=UTF8_ENV, check=True)


CHROME = "Google Chrome"
# 本机可能同时跑着 Playwright 等工具启动的另一个 Chrome。AppleScript 的 tell application 会随机连到其中一个，
# 所以按进程号连，且只认用户自己的那个（自动化工具启动的都带 --user-data-dir）。
CHROME_JS = """ObjC.import('ScriptingBridge')
const S = x => String(ObjC.unwrap(x))
function run([cmd, pid, ...args]) {
  const list = (o, key) => { const a = o.valueForKey(key).get, r = []; for (let i = 0; i < a.count; i++) r.push(a.objectAtIndex(i)); return r }
  const wins = list($.SBApplication.applicationWithProcessIdentifier(parseInt(pid)), 'windows')
  if (cmd === 'list') return JSON.stringify(Object.fromEntries(wins.map(w => [S(w.valueForKey('id')), list(w, 'tabs').map(t => S(t.valueForKey('id')))])))
  // close：参数是成对的 标签页 id、网址前缀；只关仍停在该站点的
  const want = {}
  for (let i = 0; i < args.length; i += 2) want[args[i]] = args[i + 1]
  let n = 0
  for (const w of wins) for (const t of list(w, 'tabs')) {
    const prefix = want[S(t.valueForKey('id'))]
    if (prefix && S(t.valueForKey('URL')).startsWith(prefix)) { t.performSelector('close'); n++ }
  }
  return String(n)
}"""


def chrome_pid() -> str:
    """用户自己的 Chrome 主进程号；没开返回空串。"""
    out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
    for line in out.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if re.search(r"/MacOS/Google Chrome( -|$)", cmd) and "--user-data-dir" not in cmd:
            return pid
    return ""


def chrome_js(*args: str) -> str | None:
    """失败返回 None：没授权控制 Chrome，或授权弹窗一直没人点。"""
    try:
        r = subprocess.run(["osascript", "-l", "JavaScript", "-", *args],
                           input=CHROME_JS, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def chrome_windows() -> dict[str, list[str]] | None:
    """{窗口 id: [标签页 id]}；Chrome 没开返回空，没法控制返回 None。"""
    pid = chrome_pid()
    if not pid:
        return {}
    out = chrome_js("list", pid)
    return None if out is None else json.loads(out)


def open_pages(browser: str, origins: list[str], page_path: str = "") -> dict[str, str]:
    """打开页面，返回 {标签页 id: 网址前缀} 供结束后关闭；关不了的情况返回空。"""
    urls = [f"{o}/{page_path}" for o in origins]
    if browser != CHROME:
        if subprocess.run(["open", "-a", browser, *urls]).returncode != 0:
            sys.exit(f"❌ 打不开浏览器「{browser}」，用 --browser 指定应用名（如 Safari）")
        print("   （不是 Chrome，结束后页面需要手动关闭）", flush=True)
        return {}
    before = chrome_windows()
    # 用默认用户目录再启动一次，Chrome 会把网址转交给用户正在用的那个窗口组，不会落到自动化的 Chrome 里
    if subprocess.run(["open", "-na", CHROME, "--args", "--new-window", *urls]).returncode != 0:
        sys.exit("❌ 打不开 Google Chrome，用 --browser 指定应用名（如 Safari）")
    for _ in range(20 if before is not None else 0):
        time.sleep(0.5)
        new = [ids for w, ids in (chrome_windows() or {}).items() if w not in before and len(ids) == len(urls)]
        if len(new) == 1:
            return dict(zip(new[0], [f"{o}/" for o in origins]))  # 只记域名：用户可能在站内跳转
    print("   （没认出刚打开的窗口或没有控制 Chrome 的权限，结束后页面需要手动关闭）", flush=True)
    return {}


def close_pages(tabs: dict[str, str]) -> None:
    pid = chrome_pid()
    if not tabs or not pid:
        return
    out = chrome_js("close", pid, *[x for pair in tabs.items() for x in pair])
    if out is None:
        print("⚠️  没能关闭本次打开的页面，请手动关闭")
        return
    left = len(tabs) - int(out)
    print(f"🧹 已关闭本次打开的 {len(tabs) - left} 个页面" + (f"，{left} 个没关（已跳到别的网站或已被关闭）" if left else ""))


# ---------- 解析 Copy as cURL ----------

def shell_split(text: str) -> list[str]:
    """拆 bash 命令行。不用 shlex：它不认 Chrome 在值里有 ! 等字符时输出的 $'...' 写法。"""
    tokens: list[str] = []
    cur: list[str] | None = None
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            if cur is not None:
                tokens.append("".join(cur))
                cur = None
            i += 1
            continue
        if text.startswith("\\\n", i) or text.startswith("\\\r\n", i):
            i = text.index("\n", i) + 1
            continue
        cur = [] if cur is None else cur
        if c == "'":
            end = text.index("'", i + 1)
            cur.append(text[i + 1:end])
            i = end + 1
        elif text.startswith("$'", i):
            i += 2
            while text[i] != "'":
                if text[i] != "\\":
                    cur.append(text[i])
                    i += 1
                    continue
                m = re.compile(r"\\(?:u([0-9a-fA-F]{1,4})|x([0-9a-fA-F]{1,2}))").match(text, i)
                if m:
                    cur.append(chr(int(m[1] or m[2], 16)))
                    i = m.end()
                else:
                    cur.append(ANSI_ESCAPES.get(text[i + 1], "\\" + text[i + 1]))
                    i += 2
            i += 1
        elif c == '"':
            i += 1
            while text[i] != '"':
                if text[i] == "\\" and text[i + 1] in '"\\$`':
                    i += 1
                cur.append(text[i])
                i += 1
            i += 1
        elif c == "\\":
            cur.append(text[i + 1])
            i += 2
        else:
            cur.append(c)
            i += 1
    if cur is not None:
        tokens.append("".join(cur))
    return tokens


def parse_curl(text: str) -> dict | None:
    """返回 {url, authorization, cookie}；不是 cURL 返回 None；是 cURL 但用不了抛 ValueError。"""
    text = text.strip()
    if not re.match(r"curl\s", text):
        return None
    try:
        tokens = shell_split(text)
    except (ValueError, IndexError):
        raise ValueError("cURL 不完整，请重新复制") from None
    if tokens.count("curl") > 1:
        raise ValueError("复制了多个请求，请只对一个请求点 Copy as cURL")
    out = {"url": "", "authorization": "", "cookie": ""}
    i = 1
    while i < len(tokens):
        tok = tokens[i]
        value = tokens[i + 1] if i + 1 < len(tokens) else ""
        if tok in ("-H", "--header"):
            name, _, v = value.partition(":")
            if name.strip().lower() in ("authorization", "cookie"):
                out[name.strip().lower()] = v.strip()
            i += 2
        elif tok in ("-b", "--cookie"):
            out["cookie"] = value.strip()
            i += 2
        else:
            if not out["url"] and re.match(r"https?://", tok):
                out["url"] = tok
            i += 1
    return out


def jwt_exp(authorization: str) -> int | None:
    parts = authorization.split()[-1].split(".") if authorization.strip() else []
    if len(parts) != 3:
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
        return int(payload["exp"])
    except (ValueError, KeyError, TypeError):
        return None


def match_request(req: dict, pending: dict[str, str]) -> tuple[str, str]:
    """按域名把请求对到某个待填环境，返回 (环境 id, 问题)；问题非空表示不能用，文案不含凭证。"""
    got = urlparse(req["url"])
    env = next((e for e, u in pending.items() if urlparse(u).netloc.lower() == got.netloc.lower()), "")
    if not env:
        need = "、".join(urlparse(u).netloc for u in pending.values())
        return "", f"复制的是 {got.netloc or '未知域名'} 的请求，还需要 {need}"
    prefix = urlparse(pending[env]).path.rstrip("/")
    if got.path != prefix and not got.path.startswith(prefix + "/"):
        return env, f"[{env}] 复制的是 {got.path}，需要 {prefix}/ 开头的接口请求"
    if not req["authorization"] and not req["cookie"]:
        return env, f"[{env}] 这个请求没带 authorization 或 cookie，请先登录再复制"
    exp = jwt_exp(req["authorization"])
    if exp is not None and exp <= time.time():
        return env, f"[{env}] token 已过期，请刷新页面重新登录后再复制"
    return env, ""


# ---------- 向服务器确认登录态 ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """不跟随跳转：否则凭证会被带到登录页所在的域名。"""

    def redirect_request(self, *args, **kwargs):
        return None


def check_login(base_url: str, check_path: str, cred: dict) -> tuple[bool | None, str]:
    """用只读接口试一次。True 有效；False 服务器不认（401 或跳去别的域名登录）；None 没法判断。"""
    if not check_path:
        return None, "未配置 check_path"
    url = f"{base_url.rstrip('/')}/{check_path.lstrip('/')}"
    headers = {k.title(): cred[k] for k in ("authorization", "cookie") if cred.get(k)}
    try:
        with urllib.request.build_opener(_NoRedirect).open(
            urllib.request.Request(url, headers=headers), timeout=10
        ) as resp:
            if "json" in resp.headers.get("Content-Type", ""):
                return True, ""
            return None, "返回的不是接口数据"
    except urllib.error.HTTPError as e:
        target = urlparse(e.headers.get("Location") or "").netloc
        if e.code == 401 or (300 <= e.code < 400 and target and target != urlparse(url).netloc):
            return False, f"HTTP {e.code}"
        return None, f"HTTP {e.code}"
    except (OSError, ValueError) as e:
        return None, f"请求失败：{type(e).__name__}"


# ---------- run_profiles.local.json ----------

def load(path: Path) -> dict:
    if not path.is_file():
        sys.exit(f"❌ 找不到 {path}" + ("：还没拿过，先跑 fill" if path == OUTPUT else "：先用 api-test-cases 的 init 生成"))
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        sys.exit(f"❌ {path.name} 不是合法 JSON：第 {e.lineno} 行 {e.msg}")


def save(path: Path, data: dict) -> None:
    """同目录临时文件 + rename，中断也不会留下半个文件；mkstemp 默认权限就是 600。"""
    path = path.resolve()
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".run_profiles.", suffix=".local.json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def url_ready(profile: dict) -> bool:
    base = (profile.get("baseUrl") or "").strip()
    return bool(urlparse(base).netloc) and not PLACEHOLDER_RE.search(base)


def describe(profile: dict) -> str:
    auth, cookie = profile.get("authorization") or "", profile.get("cookie") or ""
    exp = jwt_exp(auth)
    if exp is None:
        when = "过期时间未知" if auth or cookie else "未填"
    else:
        stamp = datetime.fromtimestamp(exp).strftime("%Y-%m-%d %H:%M")
        when = f"{'❌ 已过期' if exp <= time.time() else '有效至'} {stamp}"
    return f"authorization {len(auth)} 字符 · cookie {len(cookie)} 字符 · {when}"


def warn_if_committable(path: Path) -> None:
    cwd = str(path.parent)
    in_repo = subprocess.run(["git", "rev-parse"], cwd=cwd, capture_output=True).returncode == 0
    if in_repo and subprocess.run(["git", "check-ignore", "-q", path.name], cwd=cwd).returncode != 0:
        print(f"⚠️  {path.name} 没有被 .gitignore 忽略，提交前先加上，避免 token 入库")


def load_config() -> dict:
    """读 config/environments.local.json；文件不存在或值还是占位符，都当作没配。"""
    if not CONFIG.is_file():
        return {"origins": {}, "api_prefix": "", "check_path": "", "page_path": ""}
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        sys.exit(f"❌ {CONFIG} 不是合法 JSON：第 {e.lineno} 行 {e.msg}")
    origins = {k: v.rstrip("/") for k, v in (data.get("origins") or {}).items() if v and not PLACEHOLDER_RE.search(v)}
    return {
        "origins": origins,
        "api_prefix": (data.get("api_prefix") or "").strip("/"),
        "check_path": data.get("check_path") or "",
        "page_path": (data.get("page_path") or "").lstrip("/"),
    }


def prepare_output(config: dict) -> Path:
    """建好独立文件：环境和 baseUrl 来自配置；上次拿到的登录态先留着，拿到新的再替换。"""
    if not config["origins"] or not config["api_prefix"]:
        sys.exit(f"❌ 缺少 origins 或 api_prefix：按 environments.example.json 填好 {CONFIG}")
    old = {p.get("id"): p for p in load(OUTPUT).get("profiles", [])} if OUTPUT.is_file() else {}
    profiles = []
    for env, origin in config["origins"].items():
        label = LABELS.get(env, env)
        p = {"id": env, "label": label, "xmind_slot": f"【{label}】",
             "baseUrl": f"{origin}/{config['api_prefix']}", "authorization": "", "cookie": ""}
        if old.get(env, {}).get("baseUrl") == p["baseUrl"]:
            p.update({k: old[env].get(k) or "" for k in ("authorization", "cookie")})
        profiles.append(p)
    OUTPUT.parent.mkdir(mode=0o700, exist_ok=True)
    save(OUTPUT, {"_readme": "由 browser-token-fill 生成，含 token，勿提交 git、勿转发。", "version": "2", "profiles": profiles})
    return OUTPUT


def resolve_base_url(env: str, profile: dict, origins: dict[str, str]) -> str:
    """文件里已填的优先；还是占位符时用配置里的域名 + 占位符里的 API 前缀。"""
    base = (profile.get("baseUrl") or "").strip()
    if url_ready(profile):
        return base
    path = urlparse(base).path.rstrip("/")
    if env in origins and path:
        return origins[env] + path
    sys.exit(f"❌ [{env}] baseUrl 未填，配置里也没有它的域名：填 {CONFIG}，或用 --base-url 传入完整 API 前缀")


# ---------- 命令 ----------

def cmd_status(path: Path, check: bool) -> None:
    check_path = load_config()["check_path"]
    print(f"📄 {path}")
    for p in load(path).get("profiles", []):
        url = p.get("baseUrl") if url_ready(p) else "baseUrl 未填"
        print(f"  [{p.get('id')}] {url}\n      {describe(p)}")
        exp = jwt_exp(p.get("authorization") or "")
        if check and url_ready(p) and (exp or 0) > time.time():
            ok, why = check_login(p["baseUrl"], check_path, p)
            print({True: "      ✅ 服务器认可", False: f"      ❌ 服务器不认，需要重新登录（{why}）"}.get(ok, f"      ❔ 没法确认（{why}）"))


def write_env(path: Path, env: str, base_url: str, req: dict) -> dict:
    # 等待期间文件可能被改过，写之前重新读，只动这个环境的三个字段
    data = load(path)
    profile = next((p for p in data.get("profiles", []) if p.get("id") == env), None)
    if profile is None:
        sys.exit(f"❌ [{env}] 等待期间从文件里消失了，未写入")
    # 两个字段一起换：旧 cookie 配新 token 会得到说不清的 401
    profile.update(baseUrl=base_url, authorization=req["authorization"], cookie=req["cookie"])
    save(path, data)
    return profile


def accept(path: Path, env: str, pending: dict[str, str], req: dict, ok: bool | None, why: str) -> None:
    profile = write_env(path, env, pending.pop(env), req)
    left = f" · 还差 {', '.join(pending)}" if pending else ""
    print(f"   ✅ [{env}] 已写入 · {describe(profile)} · {'服务器已确认' if ok else f'未能向服务器确认（{why}）'}{left}", flush=True)


def fill_auto(path: Path, pending: dict[str, str], config: dict, timeout: int) -> None:
    pages = {e: f"{urlparse(u).scheme}://{urlparse(u).netloc}/{config['page_path']}" for e, u in pending.items()}
    done: set[str] = set()
    rejected: set[tuple[str, str]] = set()
    chrome = chrome_capture.Chrome()
    try:
        print(f"   已在专用 Chrome 窗口打开 {', '.join(pages)}，需要登录就在里面登录（共 {timeout} 秒）…", flush=True)
        for req in chrome_capture.capture(chrome, pages, done, time.time() + timeout):
            key = (req["authorization"], req["cookie"])
            env, problem = match_request(req, {req["env"]: pending[req["env"]]})
            if problem or key in rejected:
                continue  # 页面自己发的其他请求，或已经确认无效的登录态
            ok, why = check_login(pending[env], config["check_path"], req)
            if ok is False:
                rejected.add(key)
                print(f"   ↻ [{env}] 服务器不认这个登录态（{why}），请在窗口里重新登录", flush=True)
                continue
            accept(path, env, pending, req, ok, why)
            done.add(env)
    except chrome_capture.ChromeClosed:
        sys.exit(f"❌ 专用 Chrome 窗口被关闭或没能启动：{', '.join(pending)} 未改动（同时只能开一个）")
    finally:
        chrome.close()
    if pending:
        sys.exit(f"❌ 超时：{', '.join(pending)} 没有抓到登录后的接口请求，这些环境未改动")


def fill_manual(path: Path, pending: dict[str, str], config: dict, browser: str, timeout: int) -> None:
    # 所有页面一次打开，用户按任意顺序复制，按域名对号入座
    deadline = time.time() + timeout
    seen, opened, tabs = None, False, {}
    while pending:
        text = read_clipboard()
        if text != seen:
            seen = text
            env, problem = "", ""
            try:
                req = parse_curl(text)
                if req:
                    env, problem = match_request(req, pending)
                if env and not problem:
                    ok, why = check_login(pending[env], config["check_path"], req)
                    if ok is False:
                        problem = f"[{env}] 服务器不认这个登录态（{why}），请刷新页面重新登录后再复制"
            except ValueError as e:
                problem = str(e)
            if env and not problem:
                accept(path, env, pending, req, ok, why)
                if read_clipboard() == text:  # 用户可能已经复制了下一个，别清掉
                    clear_clipboard()
                continue
            if problem and opened:
                print(f"   ↻ {problem}", flush=True)
        if not opened:
            tabs = open_pages(browser, [f"{urlparse(u).scheme}://{urlparse(u).netloc}" for u in pending.values()], config["page_path"])
            print(f"   已打开 {', '.join(pending)}，等待 Copy as cURL（共 {timeout} 秒）…", flush=True)
            opened = True
        if time.time() >= deadline:
            sys.exit(f"❌ 超时：{', '.join(pending)} 没有等到可用的 cURL，这些环境未改动，页面保留")
        time.sleep(1)
    close_pages(tabs)


def cmd_fill(path: Path, env_ids: list[str], base_url: str, browser: str, timeout: int, manual: bool) -> None:
    config = load_config()
    profiles = {p.get("id"): p for p in load(path).get("profiles", [])}
    missing = [e for e in env_ids if e not in profiles]
    if missing:
        sys.exit(f"❌ 没有环境 {', '.join(missing)}；已有：{', '.join(map(str, profiles))}")
    if base_url and len(env_ids) != 1:
        sys.exit("❌ --base-url 只能配合单个 --env 使用")

    print(f"📄 {path}", flush=True)
    pending: dict[str, str] = {}
    for e in env_ids or list(profiles):
        url = base_url.rstrip("/") if base_url else resolve_base_url(e, profiles[e], config["origins"])
        if urlparse(url).hostname in LOCAL_HOSTS:
            print(f"   ⏭  [{e}] 本地地址，不需要登录")
            continue
        pending[e] = url
    warn_if_committable(path)

    if pending and manual:
        fill_manual(path, pending, config, browser, timeout)
    elif pending:
        fill_auto(path, pending, config, timeout)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, text in (("status", "看各环境是否已填、何时过期"), ("fill", "打开浏览器并写入登录态")):
        s = sub.add_parser(name, help=text)
        s.add_argument("--workdir", default="", help="业务测试目录；省略则用独立文件 output/run_profiles.local.json")
        s.add_argument("--profiles", default="run_profiles.local.json")
        if name == "status":
            s.add_argument("--check", action="store_true", help="没过期的再向服务器确认一次")
        if name == "fill":
            s.add_argument("--env", default="", help="环境 id，逗号分隔；省略则填所有环境")
            s.add_argument("--base-url", default="", help="覆盖单个环境的 baseUrl（完整 API 前缀）")
            s.add_argument("--manual", action="store_true", help="用日常浏览器 + Copy as cURL，专用窗口登录不了时用")
            s.add_argument("--browser", default=CHROME, help="配合 --manual：macOS 应用名；不是 Chrome 时不会自动关页面")
            s.add_argument("--timeout", type=int, default=900, help="总等待秒数")
    args = ap.parse_args()
    path = Path(args.workdir).expanduser() / args.profiles if args.workdir else OUTPUT
    if args.cmd == "status":
        cmd_status(path, args.check)
        return
    if not args.workdir:
        prepare_output(load_config())
    env_ids = [e.strip() for e in args.env.split(",") if e.strip()]
    cmd_fill(path, env_ids, args.base_url, args.browser, args.timeout, args.manual)


if __name__ == "__main__":
    main()
