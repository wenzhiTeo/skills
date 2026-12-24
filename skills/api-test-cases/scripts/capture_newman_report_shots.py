#!/usr/bin/env python3
"""Capture report panels as PNG. 阶段 D，见 SKILL.md。

优先从「统一风格 HTML 报告」(test-report*.html) 按 .step 元素切图（白底中文卡片）；
找不到时回退到 Newman 原生报告 (report-*.html) 的 .panel.panel-default。
两种模式都产出 <step_id>.png + manifest.json，供阶段 D 嵌图或单独交付（SHOTS）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from _workdir import resolve_workdir

SCRIPTS_DIR = Path(__file__).resolve().parent
COMPACT_CSS = SCRIPTS_DIR.parent / "references" / "newman_report_compact.css"
STEP_RE = re.compile(r"\[((?:PRE-)?[A-Z]+-\d+(?:[a-z]|-[a-z]{2,})*)\]")
SID_RE = re.compile(r"[A-Z]+-\d+[a-z]?")


def load_compact_css() -> str:
    if COMPACT_CSS.is_file():
        return COMPACT_CSS.read_text(encoding="utf-8")
    return """
.response-data, .responseHeaders, pre {
  max-height: 320px !important;
  overflow: hidden !important;
}
"""


def parse_args():
    p = argparse.ArgumentParser(description="Capture report panels as PNG")
    p.add_argument("--workdir", default="", help="Test module directory (default: cwd)")
    p.add_argument("--report", default="postman/report.html")
    p.add_argument("--out", default="postman/screenshots")
    p.add_argument("--width", type=int, default=1100)
    p.add_argument("--full-page", action="store_true")
    return p.parse_args()


def ensure_playwright():
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except ImportError:
        print("❌ pip install playwright && playwright install chromium")
        sys.exit(1)


def capture(report_path: Path, out_dir: Path, width: int, full_page: bool) -> dict:
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.goto(report_path.resolve().as_uri(), wait_until="networkidle")
        page.add_style_tag(content=load_compact_css())

        # ---- 优先：统一风格报告（build_test_report.py 产物）----
        steps = page.locator("div.step")
        if steps.count():
            # 用例卡片默认收起，先全部展开，否则 .step 不可见、截图为空
            page.evaluate("document.querySelectorAll('.case').forEach(c => c.classList.add('open'))")
            page.wait_for_timeout(250)
            for i in range(steps.count()):
                el = steps.nth(i)
                sid_loc = el.locator(".step-sid").first
                if sid_loc.count() == 0:
                    continue
                sid = sid_loc.inner_text().strip()
                if not SID_RE.fullmatch(sid):
                    print(f"  ⚠️ 跳过: {sid[:40]}")
                    continue
                name_loc = el.locator(".step-name").first
                title = name_loc.inner_text().strip() if name_loc.count() else sid
                out_file = out_dir / f"{sid}.png"
                el.screenshot(path=str(out_file))
                manifest[sid] = {"file": out_file.name, "title": title}
                print(f"  ✅ {sid} → {out_file.name}")
            browser.close()
            (out_dir / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return manifest

        # ---- 回退：Newman 原生 Bootstrap 报告 ----
        panels = page.locator("div.panel.panel-default")
        if panels.count() == 0:
            print("❌ 未找到 .step（统一报告）或 .panel.panel-default（Newman 原生）")
            browser.close()
            sys.exit(1)
        for i in range(panels.count()):
            panel = panels.nth(i)
            title = panel.locator("h4.panel-title a").inner_text().strip()
            m = STEP_RE.search(title)
            if not m:
                print(f"  ⚠️ 跳过: {title[:60]}")
                continue
            step_id = m.group(1)
            collapse = panel.locator(".panel-collapse").first
            if collapse.count():
                collapse.evaluate("el => el.classList.add('in')")
            out_file = out_dir / f"{step_id}.png"
            panel.screenshot(path=str(out_file))
            manifest[step_id] = {"file": out_file.name, "title": title}
            print(f"  ✅ {step_id} → {out_file.name}")
        browser.close()
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def main():
    ensure_playwright()
    args = parse_args()
    base = resolve_workdir(args.workdir or None)
    report = (base / args.report).resolve()
    out_dir = (base / args.out).resolve()
    if not report.is_file():
        print(f"❌ 找不到: {report}")
        sys.exit(1)
    print(f"📸 {report}")
    manifest = capture(report, out_dir, args.width, args.full_page)
    print(f"✅ {len(manifest)} 张 → {out_dir}")


if __name__ == "__main__":
    main()
