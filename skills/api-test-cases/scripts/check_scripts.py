"""跑 Newman 之前静态检查 collection 里的 JS（未定义变量、语法错误、与沙箱全局变量重名）。

用 ESLint 的 no-undef：node --check 只看语法，查不出 pm.expect(写错的变量名) 这种运行到才报的错。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

ESLINT = "eslint@8.57.1"

# Newman 6.2.3 沙箱实测存在的全局变量；URL / fetch / process 等在沙箱里没有，用了就该报
SANDBOX_GLOBALS = (
    "pm postman console require data environment globals iteration request tests "
    "responseBody responseCode responseHeaders responseTime responseCookies "
    "_ CryptoJS atob btoa tv4 xml2Json Backbone cheerio Buffer "
    "setTimeout setInterval setImmediate clearTimeout clearInterval clearImmediate"
).split()

ESLINT_CONFIG = {
    "root": True,
    "env": {"es2022": True},
    "parserOptions": {"ecmaVersion": 2022, "sourceType": "script", "ecmaFeatures": {"globalReturn": True}},
    "globals": {name: "writable" for name in SANDBOX_GLOBALS},
    "rules": {
        "no-undef": "error",
        # 顶层 const data = … 在沙箱里是 SyntaxError（var 不会）
        "no-restricted-syntax": ["error", {
            "selector": "Program > VariableDeclaration[kind!='var'] > VariableDeclarator[id.name=/^(%s)$/]"
                        % "|".join(re.escape(n) for n in SANDBOX_GLOBALS if n != "require"),   # require 可以重名
            "message": "与 Postman 沙箱全局变量重名，会 SyntaxError；换个名字（如 respData）",
        }],
    },
}


def iter_scripts(node: dict, name: str = "collection"):
    """依次给出 (所属 step 名, 脚本类型, 源码)，含 collection 级脚本和子文件夹。"""
    for event in node.get("event") or []:
        lines = (event.get("script") or {}).get("exec") or []
        source = lines if isinstance(lines, str) else "\n".join(lines)
        if source.strip():
            yield name, event.get("listen", "test"), source
    for item in node.get("item") or []:
        yield from iter_scripts(item, item.get("name", "?"))


def check_scripts(collection: dict) -> tuple[list[str], list[str]]:
    """返回 (errors, warnings)。ESLint 跑不起来（如离线且没有缓存）只给 warning，不拦。"""
    scripts = list(iter_scripts(collection))
    if not scripts:
        return [], []
    with tempfile.TemporaryDirectory(prefix="tc2postman-lint-") as tmp:
        root = Path(tmp)
        (root / ".eslintrc.json").write_text(json.dumps(ESLINT_CONFIG), encoding="utf-8")
        for i, (_, _, source) in enumerate(scripts):
            (root / f"{i}.js").write_text(source, encoding="utf-8")
        try:
            proc = subprocess.run(
                ["npx", "--yes", "-p", ESLINT, "eslint", "--no-inline-config", "--format", "json", "."],
                cwd=tmp, capture_output=True, text=True, timeout=120,
                env={**os.environ, "NPM_CONFIG_LEGACY_PEER_DEPS": "true"},
            )
            results = json.loads(proc.stdout)
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
            return [], [f"断言脚本没检查：ESLint 没跑起来（{type(e).__name__}），写错变量名要到 Newman 才会暴露"]

    errors: list[str] = []
    for result in sorted(results, key=lambda r: int(Path(r["filePath"]).stem)):
        name, listen, source = scripts[int(Path(result["filePath"]).stem)]
        lines = source.splitlines()
        for msg in result["messages"]:
            row = msg.get("line") or 1
            code = lines[row - 1].strip()[:100] if row <= len(lines) else ""
            errors.append(f"{name} · {listen} 脚本第 {row} 行：{msg['message']}\n       {code}")
    return errors, []
