"""专用 Chrome 窗口：用户在里面登录，脚本从接口请求头里取 authorization / cookie.

- 独立用户目录，和用户日常的 Chrome 互不影响；登录状态留在这个目录里，下次可以直接用。
- 走 --remote-debugging-pipe（只有父进程能连），不开本机调试端口。
- 只看请求头，不填表单、不点页面；登录由用户自己完成。
"""
from __future__ import annotations

import fcntl
import json
import os
import select
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlparse

CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE_DIR = Path.home() / "Library/Application Support/browser-token-fill/chrome"
EXTRA_ARGS: list[str] = []


class ChromeClosed(Exception):
    """窗口被关掉，或 Chrome 没能启动。"""


class Chrome:
    def __init__(self) -> None:
        PROFILE_DIR.mkdir(parents=True, mode=0o700, exist_ok=True)
        child_in, self._w = os.pipe()
        self._r, child_out = os.pipe()
        # Chrome 固定从 fd 3 读、往 fd 4 写；先挪到高位，避免和 3 / 4 撞号
        hi = [fcntl.fcntl(fd, fcntl.F_DUPFD, 10) for fd in (child_in, child_out)]
        os.close(child_in)
        os.close(child_out)
        self._proc = subprocess.Popen(
            ["/bin/bash", "-c", f'exec "$0" "$@" 3<&{hi[0]} 4>&{hi[1]} {hi[0]}<&- {hi[1]}>&-', CHROME_BIN,
             f"--user-data-dir={PROFILE_DIR}", "--remote-debugging-pipe", "--no-first-run",
             "--no-default-browser-check", *EXTRA_ARGS, "about:blank"],
            pass_fds=hi, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        for fd in hi:
            os.close(fd)
        self._buf, self._id, self._events = b"", 0, []

    def _read(self, timeout: float) -> dict | None:
        end = time.time() + timeout
        while b"\0" not in self._buf:
            left = end - time.time()
            if left <= 0 or not select.select([self._r], [], [], left)[0]:
                return None
            chunk = os.read(self._r, 1 << 16)
            if not chunk:
                raise ChromeClosed
            self._buf += chunk
        raw, _, self._buf = self._buf.partition(b"\0")
        return json.loads(raw)

    def send(self, method: str, params: dict | None = None, session: str = "") -> int:
        self._id += 1
        msg = {"id": self._id, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        data = json.dumps(msg).encode() + b"\0"
        try:
            while data:
                data = data[os.write(self._w, data):]
        except BrokenPipeError:
            raise ChromeClosed from None
        return self._id

    def call(self, method: str, params: dict | None = None, session: str = "") -> dict:
        want, end = self.send(method, params, session), time.time() + 30
        while time.time() < end:
            msg = self._read(end - time.time())
            if msg and msg.get("id") == want:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error'].get('message')}")
                return msg.get("result", {})
            if msg and "method" in msg:
                self._events.append(msg)
        raise ChromeClosed

    def event(self, timeout: float) -> dict | None:
        if self._events:
            return self._events.pop(0)
        msg = self._read(timeout)
        return msg if msg and "method" in msg else None

    def close(self) -> None:
        try:
            self.send("Browser.close")
        except ChromeClosed:
            pass
        try:
            self._proc.wait(timeout=10)  # 等它把登录状态写回磁盘
        except subprocess.TimeoutExpired:
            self._proc.terminate()
        os.close(self._r)
        os.close(self._w)


def host(url: str) -> str:
    return urlparse(url).netloc.lower()


def capture(chrome: Chrome, pages: dict[str, str], done: set[str], deadline: float) -> Iterator[dict]:
    """逐个打开 {环境: 页面}，产出带 authorization 的请求 {env, url, authorization, cookie}。

    调用方确认某个环境可用后把它放进 done；全部完成或到 deadline 时结束。
    """
    env_of, target_of, at, seen_hosts = {}, {}, {}, {e: set() for e in pages}
    session_of: dict[str, str] = {}
    first = next(t["targetId"] for t in chrome.call("Target.getTargets")["targetInfos"] if t["type"] == "page")
    for env, page in pages.items():
        target = first if not env_of else chrome.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        s = chrome.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        env_of[s], session_of[env], target_of[target] = env, s, env
        chrome.call("Network.enable", session=s)
        chrome.call("Page.enable", session=s)
        chrome.send("Page.navigate", {"url": page}, s)

    parts: dict[tuple[str, str], dict] = {}
    handled: set[str] = set()
    while time.time() < deadline and done != set(pages):
        # 登录是公司统一登录：一个环境登好了，停在同一登录站点的其他页面重新打开就能过
        for env in done - handled:
            handled.add(env)
            for other in set(pages) - done:
                if at.get(other) in seen_hosts[env]:
                    chrome.send("Page.navigate", {"url": pages[other]}, session_of[other])
        msg = chrome.event(min(1.0, max(0.0, deadline - time.time())))
        if not msg:
            continue
        name, p, s = msg["method"], msg["params"], msg.get("sessionId", "")
        if name in ("Target.detachedFromTarget", "Target.targetDestroyed"):
            gone = env_of.get(p.get("sessionId", "")) or target_of.get(p.get("targetId", ""))
            if gone and gone not in done:
                raise ChromeClosed
        env = env_of.get(s)
        if not env:
            continue
        if name == "Page.frameNavigated" and not p["frame"].get("parentId"):
            at[env] = host(p["frame"]["url"])
            if at[env] and at[env] != host(pages[env]):
                seen_hosts[env].add(at[env])
        elif name in ("Network.requestWillBeSent", "Network.requestWillBeSentExtraInfo"):
            # 网址和真正发出的请求头（含 HttpOnly cookie）分两个事件到，先后不定
            part = parts.setdefault((s, p["requestId"]), {})
            if name.endswith("ExtraInfo"):
                part["headers"] = {k.lower(): v for k, v in p["headers"].items()}
            else:
                part["url"] = p["request"]["url"]
            if len(part) == 2:
                del parts[(s, p["requestId"])]
                h = part["headers"]
                if h.get("authorization") and env not in done:
                    yield {"env": env, "url": part["url"], "authorization": h["authorization"], "cookie": h.get("cookie", "")}
