#!/usr/bin/env python3
"""
fill_sheet.py — 按清单逐格往企业微信文档在线表格写文字 / 插单元格图片，并逐格回读核对。

一次只动一个单元格，每步都核对；任何一步失败就停在那一格并报告，不会继续往下乱写。

用法：
    python3 fill_sheet.py inspect "<url>" [--screenshot /abs/out.png]  # 读表头 + 找第一个空行
    python3 fill_sheet.py shots plan.json <输出目录>      # 只读：写完后逐列截图，供肉眼核对
    python3 fill_sheet.py plan.json              # 真正写入
    python3 fill_sheet.py plan.json --dry-run    # 只读：打印每格当前内容与计划动作
    python3 fill_sheet.py plan.json --overwrite  # 允许覆盖已有内容（默认跳过非空单元格）
    python3 fill_sheet.py plan.json --ensure-checkbox  # 勾选前自动为连续 check 列补复选框格式

plan.json：
{
  "url": "https://doc.weixin.qq.com/sheet/...",   // 必填；打开表格、卡住时恢复都用它
  "session": "wxdoc",                              // 可选；playwright-cli 会话名，默认 wxdoc
  "checkbox_ranges": ["C76:C91"],                  // 可选；写入 check 前自动补「复选框」数据验证
  "items": [
    {"cell": "B8", "text": "列表接口按 like_count 倒序"},
    {"cell": "C8", "check": true},                 // 复选框：true 勾上 / false 取消
    {"cell": "D8", "image": "/abs/path/T-01.png"}
  ]
}

前置：playwright-cli -s=wxdoc open <url> --headed --persistent，并在窗口里扫码登录过一次。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

SESSION = "wxdoc"

# ---------------------------------------------------------------------------
# playwright-cli 调用
# ---------------------------------------------------------------------------

def cli(*args: str, timeout: int = 90) -> str:
    proc = subprocess.run(
        ["playwright-cli", f"-s={SESSION}", *args],
        capture_output=True, text=True, timeout=timeout,
    )
    return proc.stdout + proc.stderr


def run_js(body: str, timeout: int = 90):
    """在页面里执行一段 async 函数体（可用 page 和下方 HELPERS），返回其 JSON 结果。"""
    code = "async page => {\n" + HELPERS + "\n" + body + "\n}"
    out = cli("run-code", code, timeout=timeout)
    if "### Error" in out and "File chooser" in out:
        raise RuntimeError("File chooser 仍处于打开状态（modal state）")
    if "### Error" in out:
        err = out.split("### Error", 1)[1].strip().splitlines()
        raise RuntimeError(err[0] if err else "run-code 出错")
    m = re.search(r"### Result\n(.*?)(?:\n###|\Z)", out, re.S)
    if not m:
        return None
    raw = m.group(1).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


# 页面内公用函数：名称框跳转、读编辑栏、写编辑栏、看弹窗
HELPERS = r"""
const box = page.locator('input.bar-label');
const settle = async () => {
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
};
const norm = value => (value || '').replace(/\s+/g, ' ').trim();
const jump = async ref => {
  await page.mouse.move(700, 520);
  await box.click({ force: true, timeout: 15000 });
  await page.keyboard.press('Meta+a');
  await page.keyboard.insertText(ref);
  await page.keyboard.press('Enter');
  await page.waitForTimeout(50);   // 名称框里还是刚输入的 ref，马上判断会误认为已跳到，读到上一格的值
  await page.waitForFunction(expected => {
    const input = document.querySelector('input.bar-label');
    const selected = [...document.querySelectorAll('.single-selection')]
      .find(e => { const r = e.getBoundingClientRect(); return r.width > 10 && r.height > 10; });
    if (!input || !selected) return false;
    const rect = selected.getBoundingClientRect();
    return input.value.trim().toUpperCase() === expected.toUpperCase()
      && rect.width > 10 && rect.height > 10;
  }, ref, { timeout: 5000 });
  await settle();
};
const readFormula = async () => await page.evaluate(() => {
  const f = document.querySelector('div.formula-input');
  return (f && f.innerText || '').replace(/ /g, ' ').trim();
});
const readCell = async ref => {
  await jump(ref);
  return await readFormula();
};
// 扫描用，只看名称框、不要求选框可见（表头 / 合并格上 jump 会等满 5s 超时）。
// 目标在纵向合并格里时，名称框会停在同列更靠上的左上角格，返回那一格；其余情况等到超时抛错
const jumpOrAnchor = async ref => {
  await page.mouse.move(700, 520);
  await box.click({ force: true, timeout: 15000 });
  await page.keyboard.press('Meta+a');
  await page.keyboard.insertText(ref);
  await page.keyboard.press('Enter');
  await page.waitForTimeout(50);   // 同 jump
  const [, col, row] = ref.toUpperCase().match(/^([A-Z]+)(\d+)$/);
  const deadline = Date.now() + 5000;
  let anchor = '', since = 0;
  while (Date.now() < deadline) {
    const now = (await box.inputValue()).trim().toUpperCase().split(':')[0];
    if (now === ref.toUpperCase()) { await settle(); return now; }
    const m = now.match(/^([A-Z]+)(\d+)$/);
    if (m && m[1] === col && Number(m[2]) < Number(row)) {
      if (now !== anchor) { anchor = now; since = Date.now(); }
      else if (Date.now() - since > 600) return anchor;
    } else anchor = '';
    await page.waitForTimeout(50);
  }
  throw new Error('名称框跳转失败：' + ref);
};
const scanCell = async ref => (await jumpOrAnchor(ref)) === ref.toUpperCase() ? await readFormula() : '';
const waitForFormulaExit = async () => {
  await page.waitForFunction(() => {
    const formula = document.querySelector('div.formula-input');
    return !formula || !formula.contains(document.activeElement);
  }, null, { timeout: 5000 });
  await settle();
};
const writeCell = async lines => {
  await page.locator('div.formula-input').first().click({ force: true });
  await page.keyboard.press('Meta+a');
  await page.keyboard.press('Backspace');
  for (let i = 0; i < lines.length; i++) {
    if (i) await page.keyboard.press('Alt+Enter');   // 单元格内换行
    await page.keyboard.insertText(lines[i]);
  }
  await page.keyboard.press('Enter');
  await waitForFormulaExit();
};
const fillTextOnce = async (ref, lines, overwrite) => {
  await jump(ref);
  const cur = await readFormula();
  const want = norm(lines.join(' '));
  if (norm(cur) === want || (['true', 'false'].includes(want.toLowerCase()) && norm(cur).toLowerCase() === want.toLowerCase())) {
    return { status: 'same', current: cur };
  }
  if (cur && cur.toLowerCase() !== 'false' && !overwrite) {
    return { status: 'occupied', current: cur };
  }
  await writeCell(lines);
  await jump(ref);   // Enter 提交后焦点会移到下一行，必须跳回原格再回读
  const got = await readFormula();
  const matches = norm(got) === want
    || (['true', 'false'].includes(want.toLowerCase()) && norm(got).toLowerCase() === want.toLowerCase());
  return matches ? { status: 'ok' } : { status: 'mismatch', current: got };
};
// 复选框：编辑栏里勾没勾都可能显示 true，只能看画布上格子中心有没有绿色勾
const cellRect = async () => await page.evaluate(() => {
  const e = [...document.querySelectorAll('.single-selection')]
    .find(e => { const r = e.getBoundingClientRect(); return r.width > 10 && r.height > 10; });
  if (!e) return null;
  const r = e.getBoundingClientRect();
  return { x: r.x, y: r.y, w: r.width, h: r.height };
});
// 图片格快速校验：在选框内部缩进 4px 采样画布非纯白像素，省去上传后再点一次「单元格图片」
const hasCellImagePixels = async () => {
  const r = await cellRect();
  if (!r || r.w < 16 || r.h < 12) return false;
  return await page.evaluate(({ x, y, w, h }) => {
    const x0 = x + 4, y0 = y + 4, iw = Math.max(1, w - 8), ih = Math.max(1, h - 8);
    let nonWhite = 0;
    for (const c of document.querySelectorAll('canvas')) {
      const b = c.getBoundingClientRect();
      if (x0 + iw < b.x || y0 + ih < b.y || x0 > b.right || y0 > b.bottom || !b.width || !b.height) continue;
      const ctx = c.getContext('2d'); if (!ctx) continue;
      const sx = c.width / b.width, sy = c.height / b.height;
      const cx = Math.max(0, Math.round((x0 - b.x) * sx));
      const cy = Math.max(0, Math.round((y0 - b.y) * sy));
      const cw = Math.min(c.width - cx, Math.max(1, Math.round(iw * sx)));
      const ch = Math.min(c.height - cy, Math.max(1, Math.round(ih * sy)));
      if (cw <= 0 || ch <= 0) continue;
      const d = ctx.getImageData(cx, cy, cw, ch).data;
      // 步长 4 像素采样兼顾速度与覆盖率
      for (let i = 0; i < d.length; i += 16) {
        if (d[i + 3] > 10 && !(d[i] > 245 && d[i + 1] > 245 && d[i + 2] > 245)) nonWhite++;
        if (nonWhite > 25) return true;
      }
    }
    return false;
  }, r);
};
const isChecked = async () => {
  const r = await cellRect();
  if (!r) throw new Error('找不到选中单元格的位置');
  return await page.evaluate(({ x, y }) => {
    let green = 0;
    for (const c of document.querySelectorAll('canvas')) {
      const b = c.getBoundingClientRect();
      if (x < b.x || y < b.y || x > b.right || y > b.bottom || !b.width || !b.height) continue;
      const ctx = c.getContext('2d'); if (!ctx) continue;
      const sx = c.width / b.width, sy = c.height / b.height;
      const d = ctx.getImageData(Math.round((x - b.x) * sx) - 6, Math.round((y - b.y) * sy) - 6, 12, 12).data;
      for (let i = 0; i < d.length; i += 4) if (d[i + 1] > 120 && d[i] < 120 && d[i + 2] < 120) green++;
    }
    return green > 10;
  }, { x: r.x + r.w / 2, y: r.y + r.h / 2 });
};
const setCheck = async (ref, want) => {
  await jump(ref);
  if (await isChecked() === want) return 'same';
  const r = await cellRect();
  await page.mouse.click(r.x + r.w / 2, r.y + r.h / 2);
  let changed = false;
  const deadline = Date.now() + 5000;
  while (Date.now() < deadline) {
    if (await isChecked() === want) { changed = true; break; }
    await page.waitForTimeout(50);
  }
  if (!changed) return 'fail';
  await jump(ref);
  return (await isChecked() === want) ? 'ok' : 'fail';
};
const modals = async () => await page.evaluate(() =>
  [...document.querySelectorAll('.dui-modal-visible,[role=dialog],[role=alertdialog]')]
    .filter(e => { const r = e.getBoundingClientRect(); return r.width > 60 && r.height > 20; })
    .map(e => (e.innerText || '').replace(/\s+/g, ' ').trim()));
const clickModalBtn = async name => {
  await page.locator('.dui-modal-visible').getByRole('button', { name, exact: true }).first().click({ timeout: 3000 });
  await page.locator('.dui-modal-visible').first().waitFor({ state: 'hidden', timeout: 5000 });
  await settle();
};
const insertBtnVisible = () => [...document.querySelectorAll('#toolbar-button-insert-cell-img')]
  .some(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.x > 0 && r.x < 600; });
const openInsertTab = async () => {
  // 页面里有多个「插入」文字（顶部页签 + 「开始」工具栏里的下拉按钮），getByText().first() 会点错；
  // 且会保留渲染在屏幕外的同名按钮节点（x ≈ -10000），Playwright 的 visible 过滤仍把它们算作可见。
  // 按坐标点顶部页签（y < 110），重试直到「单元格图片」按钮真的出现在视口内。
  for (let i = 0; i < 4; i++) {
    if (await page.evaluate(insertBtnVisible)) { await settle(); return; }
    const pt = await page.evaluate(() => {
      const e = [...document.querySelectorAll('*')].find(x => {
        const t = (x.innerText || x.textContent || '').trim();
        if (t !== '插入') return false;
        const b = x.getBoundingClientRect();
        return b.width > 0 && b.height > 0 && b.y >= 0 && b.y < 110 && b.x < 400;
      });
      if (!e) return null;
      const b = e.getBoundingClientRect();
      return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
    });
    if (pt) await page.mouse.click(pt.x, pt.y);
    await page.waitForTimeout(1200);
  }
  await page.waitForFunction(() => [...document.querySelectorAll('#toolbar-button-insert-cell-img')]
    .some(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.x > 0 && r.x < 600; }),
    null, { timeout: 15000 });
  await settle();
};
const clickCellImg = async () => {
  await openInsertTab();
  const chooser = page.waitForEvent('filechooser', { timeout: 5000 }).then(() => true, () => false);
  const ok = await page.evaluate(() => {
    const el = [...document.querySelectorAll('#toolbar-button-insert-cell-img')]
      .find(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.x > 0 && r.x < 600; });
    if (el) el.click();
    return !!el;
  });
  if (!ok) throw new Error('找不到可见的「单元格图片」按钮');
  const modal = page.locator('.dui-modal-visible').first().waitFor({ state: 'visible', timeout: 5000 }).then(() => true, () => false);
  await Promise.race([chooser, modal]);
  await settle();
};
"""


def js_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


# ---------------------------------------------------------------------------
# 单元格动作
# ---------------------------------------------------------------------------

def ensure_sheet(url: str | None) -> None:
    ok = run_js("return await page.evaluate(() => !!document.querySelector('input.bar-label'));")
    if ok is True:
        return
    if not url:
        sys.exit("❌ 当前页面不是在线表格，且 plan 里没给 url")
    cli("goto", url, timeout=120)
    for _ in range(15):
        time.sleep(2)
        state = run_js("return await page.evaluate(() => ({ sheet: !!document.querySelector('input.bar-label'),"
                       " login: /扫码|log in|登录/i.test(document.body.innerText.slice(0, 400)) }));")
        if isinstance(state, dict) and state.get("sheet"):
            return
        if isinstance(state, dict) and state.get("login"):
            sys.exit(f"❌ 需要登录：请在 playwright-cli 的 {SESSION} 窗口里扫码，然后重跑")
    sys.exit("❌ 表格 30s 内没加载出来")


def prepare_sheet(url: str) -> None:
    """动表格前的统一检查：会话没打开立刻退出（否则会空等 30 秒）、关掉残留的文件选择器、确认表格已加载。"""
    probe = cli("run-code", "async page => 1")
    if "is not open" in probe:
        sys.exit(
            f"❌ playwright-cli 会话 {SESSION} 没打开，先运行（首次需在窗口里扫码登录）：\n"
            f'   playwright-cli -s={SESSION} open "{url}" --headed --persistent'
        )
    if "File chooser" in probe:
        reset_tab()
    ensure_sheet(url)


def read_cell(ref: str) -> str:
    return run_js(f"return await readCell({js_str(ref)});") or ""


PLAN_URL = ""


def reset_tab() -> None:
    """文件选择器一旦打开，只能 upload 才能关；万一卡住，新开一个表格标签页再关掉旧的。"""
    cli("tab-new", PLAN_URL, timeout=120)
    cli("tab-close", "0")
    for _ in range(15):
        time.sleep(2)
        if run_js("return await page.evaluate(() => !!document.querySelector('input.bar-label'));") is True:
            return
    sys.exit("❌ 恢复标签页后表格没加载出来")


def image_present(ref: str) -> bool:
    """图片在编辑栏里是空的。对有内容的格子点「单元格图片」会弹「覆盖」确认，点取消即可，
    以此判断格子里有图。空格子会直接打开文件选择器，这时用 reset_tab() 恢复。"""
    if read_cell(ref):
        return False   # 有文字，不是图
    try:
        res = run_js(f"""
          await jump({js_str(ref)});
          await clickCellImg();
          const m = await modals();
          if (m.some(t => /覆盖/.test(t))) {{ await clickModalBtn('取消'); return 'has-content'; }}
          return 'empty';
        """)
    except RuntimeError as e:
        if "File chooser" not in str(e) and "modal state" not in str(e):
            raise
        res = "empty"
    if res != "has-content" and file_chooser_open():
        reset_tab()
    return res == "has-content"


def file_chooser_open() -> bool:
    return "File chooser" in cli("run-code", "async page => 1")


def do_text(ref: str, value: str, overwrite: bool) -> dict[str, str]:
    lines = str(value).split("\n")
    for attempt in (1, 2):
        res = run_js(f"return await fillTextOnce({js_str(ref)}, {json.dumps(lines, ensure_ascii=False)}, {json.dumps(overwrite)});")
        if isinstance(res, dict) and res.get("status") in ("same", "occupied", "ok"):
            return res
        got = res.get("current", "") if isinstance(res, dict) else ""
        print(f"    ↻ 回读不一致（第 {attempt} 次）：{got[:40]!r}")
    raise RuntimeError(f"{ref} 写入后回读仍不一致")


def do_image(ref: str, path: Path, overwrite: bool) -> None:
    # 连续插图时，上一次的上传 / 覆盖确认会在页面里残留状态，导致下一次点「单元格图片」
    # 既不弹文件选择器也不弹确认。每格前刷新一次，保证每次都在干净页面上操作。
    cli("reload", timeout=120)
    ready = False
    for _ in range(20):
        time.sleep(1)
        try:
            if run_js("return await page.evaluate(() => !!document.querySelector('input.bar-label'));") is True:
                ready = True
                break
        except RuntimeError:
            pass
    if not ready:
        raise RuntimeError(f"{ref} 刷新后表格没加载出来")
    res = run_js(f"""
      await jump({js_str(ref)});
      await clickCellImg();
      const m = await modals();
      if (m.some(t => /覆盖/.test(t))) return 'confirm';
      if (m.length) return 'modal:' + m[0].slice(0, 60);
      return 'chooser';
    """)
    if res == "chooser" and not file_chooser_open():
        raise RuntimeError(f"{ref} 点「单元格图片」后没有出现文件选择器")
    if res == "confirm":
        if not overwrite:
            run_js("await clickModalBtn('取消'); return true;")
            raise RuntimeError(f"{ref} 已有内容（未加 --overwrite）")
        run_js("await clickModalBtn('确定'); return true;")
    elif isinstance(res, str) and res.startswith("modal:"):
        raise RuntimeError(f"{ref} 出现未知弹窗：{res[6:]}")

    out = cli("upload", str(path), timeout=120)
    if "### Error" in out:
        if file_chooser_open():
            reset_tab()
        raise RuntimeError(f"{ref} 上传失败：{out.split('### Error', 1)[1].strip()[:150]}")

    # 等上传完成，先用画布非纯白像素快速验证（省去每张图再点一次「单元格图片」+ 可能的 reset_tab）
    for _ in range(10):
        time.sleep(1.5)
        busy = run_js("return (await modals()).some(t => /上传中|处理中|loading/i.test(t));")
        if not busy:
            break
    rendered = False
    for _ in range(5):
        if run_js(f"await jump({js_str(ref)}); return await hasCellImagePixels();") is True:
            rendered = True
            break
        time.sleep(1.0)
    if not rendered and not image_present(ref):
        raise RuntimeError(f"{ref} 上传后没检测到图片")


def do_image_retry(ref: str, path: Path, overwrite: bool) -> None:
    """插图偶发超时（工具栏 / 名称框 waitFor 15s）时自动再试一次；第一次其实已插进去就直接算成功。"""
    try:
        do_image(ref, path, overwrite)
        return
    except RuntimeError as e:
        if "已有内容" in str(e):
            raise
        print(f"    ↻ {ref} 插图失败，自动重试一次：{str(e)[:80]}")
    if file_chooser_open():
        reset_tab()
    try:
        if run_js(f"await jump({js_str(ref)}); return await hasCellImagePixels();") is True:
            return
    except RuntimeError:
        pass
    do_image(ref, path, overwrite)


def _infer_checkbox_ranges(items: list[dict]) -> list[str]:
    """把 plan 中连续同列的 check 单元格聚合成区间（如 C76:C91）。"""
    by_col: dict[str, list[int]] = {}
    for it in items:
        if "check" not in it:
            continue
        m = re.fullmatch(r"([A-Z]{1,3})([1-9]\d*)", it["cell"])
        if m:
            by_col.setdefault(m.group(1), []).append(int(m.group(2)))
    ranges: list[str] = []
    for col, rows in by_col.items():
        rows = sorted(set(rows))
        start = prev = rows[0]
        for r in rows[1:]:
            if r == prev + 1:
                prev = r
            else:
                ranges.append(f"{col}{start}:{col}{prev}")
                start = prev = r
        ranges.append(f"{col}{start}:{col}{prev}")
    return ranges


def ensure_checkbox_range(range_ref: str) -> str:
    """为指定区间批量补「复选框」数据验证；若首格已是复选框（编辑栏为 true/false）则跳过。"""
    m = re.fullmatch(r"([A-Z]{1,3}[1-9]\d*)(?::([A-Z]{1,3}[1-9]\d*))?", range_ref.strip().upper())
    if not m:
        raise RuntimeError(f"checkbox_ranges 区间不合法：{range_ref!r}")
    start_cell = m.group(1)
    cur = read_cell(start_cell).lower()
    if cur in ("true", "false"):
        return "exists"

    res = run_js(f"""
      await page.mouse.move(700, 520);
      await box.click({{ force: true, timeout: 15000 }});
      await page.keyboard.press('Meta+a');
      await page.keyboard.insertText({js_str(range_ref.upper())});
      await page.keyboard.press('Enter');
      await page.waitForTimeout(400);

      // 点顶部「数据」页签（y < 110, x < 400）
      const dataTab = await page.evaluate(() => {{
        const e = [...document.querySelectorAll('*')].find(x => {{
          const t = (x.innerText || x.textContent || '').trim();
          if (t !== '数据') return false;
          const b = x.getBoundingClientRect();
          return b.width > 0 && b.height > 0 && b.y >= 0 && b.y < 110 && b.x < 400;
        }});
        if (!e) return null;
        const b = e.getBoundingClientRect();
        return {{ x: b.x + b.width / 2, y: b.y + b.height / 2 }};
      }});
      if (!dataTab) throw new Error('找不到顶部「数据」页签');
      await page.mouse.click(dataTab.x, dataTab.y);
      await page.waitForTimeout(700);

      const cbBtn = await page.evaluate(() => {{
        const e = [...document.querySelectorAll('button, [role=button], div, span')].find(x => {{
          const t = (x.innerText || x.textContent || '').trim();
          if (t !== '复选框') return false;
          const b = x.getBoundingClientRect();
          return b.width > 0 && b.height > 0 && b.x > 0 && b.x < 1200 && b.y > 40 && b.y < 160;
        }});
        if (!e) return null;
        const b = e.getBoundingClientRect();
        return {{ x: b.x + b.width / 2, y: b.y + b.height / 2 }};
      }});
      if (!cbBtn) throw new Error('找不到工具栏「复选框」按钮');
      await page.mouse.click(cbBtn.x, cbBtn.y);
      await page.locator('.dui-modal-visible').first().waitFor({{ state: 'visible', timeout: 5000 }});
      await clickModalBtn('确定');
      await page.waitForTimeout(400);
      return 'ok';
    """)
    if res != "ok":
        raise RuntimeError(f"补复选框 {range_ref} 失败：{res}")
    after = read_cell(start_cell).lower()
    if after not in ("true", "false"):
        raise RuntimeError(f"补复选框 {range_ref} 后回读 {start_cell}={after!r}（预期 true/false）")
    return "added"


STEP_ID_RE = re.compile(r"\[([A-Za-z0-9_-]+)\]")


def scan_rows(title_col: str = "A", desc_col: str = "B", start: int = 3,
              max_row: int = 600, stop_after_empty: int = 30) -> list[dict]:
    """只读：逐行读 title_col / desc_col，返回非空行 [{row, title, desc}]；连续 stop_after_empty 行全空即停。"""
    res = run_js(f"""
      const out = [];
      let empty = 0;
      for (let r = {int(start)}; r <= {int(max_row)}; r++) {{
        const t = await scanCell({js_str(title_col.upper())} + r);
        const d = await scanCell({js_str(desc_col.upper())} + r);
        if (t || d) {{ out.push({{ row: r, title: t, desc: d }}); empty = 0; }}
        else if (++empty >= {int(stop_after_empty)}) break;
      }}
      return out;
    """, timeout=900)
    return res if isinstance(res, list) else []


def read_states(items: list[dict]) -> dict[str, dict]:
    """只读：一次读完所有格子的现状 {ref: {formula, checked?} | {error}}（逐格起进程约 1.3s/格）。"""
    refs = [[it["cell"], "check" in it] for it in items]
    res = run_js(f"""
      const out = {{}};
      for (const [ref, isCheck] of {json.dumps(refs)}) {{
        try {{
          await jump(ref);
          out[ref] = {{ formula: await readFormula() }};
          if (isCheck) out[ref].checked = await isChecked();
        }} catch (e) {{ out[ref] = {{ error: String(e.message || e).split('\\n')[0] }}; }}
      }}
      return out;
    """, timeout=90 + 6 * len(refs))
    if not isinstance(res, dict):
        raise RuntimeError("读取表格现状失败")
    return res


def match_rows(rows: list[dict], step_ids: list[str], block: str = "") -> tuple[dict[str, int], list[str]]:
    """按描述列里的 [step id] 把用例对到表格行。

    block：需求名称关键字。给了就只在「A 列含该关键字的行」到「下一个 A 列非空行」之间找
    （A 列是合并单元格，块内后续行 A 为空）。返回 ({step_id: row}, 问题列表)。
    """
    problems: list[str] = []
    scope = rows
    if block:
        start_idx = next((i for i, r in enumerate(rows) if block in (r.get("title") or "")), None)
        if start_idx is None:
            return {}, [f"找不到需求名称含「{block}」的行（检查 A 列）"]
        end_idx = next((i for i in range(start_idx + 1, len(rows)) if rows[i].get("title")), len(rows))
        scope = rows[start_idx:end_idx]
    found: dict[str, list[int]] = {}
    for r in scope:
        for sid in STEP_ID_RE.findall(r.get("desc") or ""):
            found.setdefault(sid, []).append(int(r["row"]))
    mapping: dict[str, int] = {}
    for sid in step_ids:
        hits = found.get(sid, [])
        if not hits:
            problems.append(f"[{sid}] 表格里没有这一条（描述列找不到 [{sid}]）")
        elif len(hits) > 1:
            problems.append(f"[{sid}] 出现在多行 {hits}，用 --block <需求名称关键字> 限定范围")
        else:
            mapping[sid] = hits[0]
    return mapping, problems


def cmd_inspect(argv: list[str]) -> None:
    """只读模式：读表头（1~2 行）、定位最后一个非空行与首个空行，并检查复选框状态。"""
    global SESSION, PLAN_URL
    ap = argparse.ArgumentParser(prog="fill_sheet.py inspect", description="读表头并定位首个空行")
    ap.add_argument("url", help="企业微信表格链接（https://doc.weixin.qq.com/...）")
    ap.add_argument("--session", default="wxdoc", help="playwright-cli 会话名")
    ap.add_argument("--scan-col", default="B", help="用于判定行是否非空的主列（默认 B，同时检查 A）")
    ap.add_argument("--check-col", default="C", help="检查首空行是否有复选框格式的列（默认 C）")
    ap.add_argument("--screenshot", default="", help="可选：跳到首个空行后保存截图的绝对路径")
    args = ap.parse_args(argv)

    SESSION = args.session
    PLAN_URL = args.url
    if not PLAN_URL.startswith("https://doc.weixin.qq.com/"):
        sys.exit("❌ url 必须是 https://doc.weixin.qq.com/ 的表格链接")

    prepare_sheet(PLAN_URL)

    scan_col = args.scan_col.upper()
    check_col = args.check_col.upper()
    info = run_js(f"""
      const jumpRead = async ref => {{
        await page.mouse.move(700, 520);
        await box.click({{ force: true, timeout: 15000 }});
        await page.keyboard.press('Meta+a');
        await page.keyboard.insertText(ref);
        await page.keyboard.press('Enter');
        await page.waitForTimeout(220);
        return await readFormula();
      }};
      const cols = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'];
      const headers = {{ 1: {{}}, 2: {{}} }};
      for (const r of [1, 2]) {{
        for (const c of cols) {{
          const v = await jumpRead(c + r);
          if (v) headers[r][c] = v;
        }}
      }}
      const rowHasData = async r => {{
        const main = await jumpRead({js_str(scan_col)} + r);
        if (main) return main;
        if ({js_str(scan_col)} !== 'A') {{
          const a = await jumpRead('A' + r);
          if (a) return a;
        }}
        return '';
      }};
      // 指数探测上界（兼顾少量空行间隔：连探 3 行都空才判定超出）
      const probeOccupied = async r => {{
        for (let k = 0; k < 3; k++) {{
          if (await rowHasData(r + k)) return true;
        }}
        return false;
      }};
      let lo = 2, hi = 4;
      while (hi < 4096 && await probeOccupied(hi)) {{
        lo = hi;
        hi *= 2;
      }}
      // 二分找最后一个非空行（lo 非空，hi 连续 3 行皆空）
      while (lo + 1 < hi) {{
        const mid = Math.floor((lo + hi) / 2);
        if (await probeOccupied(mid)) lo = mid;
        else hi = mid;
      }}
      // 精查 lo ~ lo+3，定位精确末尾行
      let lastRow = lo, lastVal = '';
      for (let r = lo; r <= lo + 3; r++) {{
        const v = await rowHasData(r);
        if (v) {{ lastRow = r; lastVal = v; }}
      }}
      const firstEmpty = lastRow + 1;
      const checkFormula = (await jumpRead({js_str(check_col)} + firstEmpty)).toLowerCase();
      return {{
        headers,
        last_occupied_row: lastRow,
        last_occupied_preview: lastVal.slice(0, 60),
        first_empty_row: firstEmpty,
        first_empty_check_col: {js_str(check_col)},
        first_empty_has_checkbox: checkFormula === 'true' || checkFormula === 'false',
      }};
    """)
    print(f"🔎 表格探查 · 会话 {SESSION}")
    print(f"  第 1 行表头：{info['headers'].get('1', info['headers'].get(1, {}))}")
    print(f"  第 2 行表头：{info['headers'].get('2', info['headers'].get(2, {}))}")
    print(f"  最后非空行：第 {info['last_occupied_row']} 行（{info['last_occupied_preview']!r}）")
    cb_msg = "已有复选框" if info["first_empty_has_checkbox"] else "无复选框（写入前需补数据验证）"
    print(f"  首个空行　：第 {info['first_empty_row']} 行（{check_col}{info['first_empty_row']} {cb_msg}）")
    if args.screenshot:
        out_p = Path(args.screenshot).expanduser().resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        run_js(f"await jump('A{info['first_empty_row']}'); return true;")
        cli("screenshot", f"--filename={out_p}")
        print(f"  📸 截图：{out_p}")
    print("\n" + json.dumps(info, ensure_ascii=False, indent=2))


def cmd_shots(argv: list[str]) -> None:
    """只读：每个图片列跳到首、末两格各截一张。一屏放不下所有列，只截一张会漏掉右边的列。"""
    global SESSION, PLAN_URL
    ap = argparse.ArgumentParser(prog="fill_sheet.py shots", description="按 plan 里的图片列逐列截图")
    ap.add_argument("plan")
    ap.add_argument("out_dir", help="截图保存目录")
    args = ap.parse_args(argv)

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    SESSION = plan.get("session") or SESSION
    PLAN_URL = plan.get("url") or ""
    if not PLAN_URL.startswith("https://doc.weixin.qq.com/"):
        sys.exit("❌ plan.url 必填，且必须是 https://doc.weixin.qq.com/ 的表格链接")
    columns: dict[str, list[int]] = {}
    for it in plan.get("items") or []:
        m = re.fullmatch(r"([A-Z]{1,3})([1-9]\d*)", str(it.get("cell", "")).upper())
        if m and "image" in it:
            columns.setdefault(m.group(1), []).append(int(m.group(2)))
    if not columns:
        sys.exit("❌ plan 里没有图片格")

    prepare_sheet(PLAN_URL)
    out = Path(args.out_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    shots = {f"{col}{row}": out / f"{col}{row}.png"
             for col, rows in columns.items() for row in sorted({min(rows), max(rows)})}
    for path in shots.values():
        path.unlink(missing_ok=True)
    targets = json.dumps([[ref, str(path)] for ref, path in shots.items()], ensure_ascii=False)
    run_js(f"""
      for (const [ref, path] of {targets}) {{
        await jump(ref);
        await page.waitForTimeout(800);   // 等图片画出来
        await page.screenshot({{ path }});
      }}
      return true;
    """, timeout=60 + 10 * len(shots))
    for ref, path in shots.items():
        if not path.is_file():
            sys.exit(f"❌ {ref} 截图没有保存成功")
        print(f"  📸 {path}")


# ---------------------------------------------------------------------------

def main() -> None:
    global SESSION, PLAN_URL
    if len(sys.argv) > 1 and sys.argv[1] == "shots":
        cmd_shots(sys.argv[2:])
        return
    if len(sys.argv) > 1 and sys.argv[1] == "inspect":
        cmd_inspect(sys.argv[2:])
        return

    ap = argparse.ArgumentParser(description="按清单逐格写企业微信表格（文字 / 复选框 / 单元格图片）")
    ap.add_argument("plan")
    ap.add_argument("--dry-run", action="store_true", help="只读：显示每格现状和计划动作")
    ap.add_argument("--overwrite", action="store_true", help="允许覆盖非空单元格")
    ap.add_argument("--ensure-checkbox", action="store_true", help="勾选前自动为连续 check 列补复选框格式")
    args = ap.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    SESSION = plan.get("session") or SESSION
    PLAN_URL = plan.get("url") or ""
    if not PLAN_URL.startswith("https://doc.weixin.qq.com/"):
        sys.exit("❌ plan.url 必填，且必须是 https://doc.weixin.qq.com/ 的表格链接")
    items = plan.get("items") or []
    if not items:
        sys.exit("❌ plan.items 为空")

    # 先把清单本身检查完，再动表格
    for i, it in enumerate(items):
        ref = str(it.get("cell", "")).upper()
        if not re.fullmatch(r"[A-Z]{1,3}[1-9]\d*", ref):
            sys.exit(f"❌ items[{i}] cell 不合法：{it.get('cell')!r}")
        kinds = [k for k in ("text", "image", "check") if k in it]
        if len(kinds) != 1:
            sys.exit(f"❌ items[{i}]（{ref}）必须且只能有 text / image / check 之一")
        if "check" in it and not isinstance(it["check"], bool):
            sys.exit(f"❌ items[{i}]（{ref}）check 只能是 true / false")
        if "image" in it:
            p = Path(it["image"]).expanduser()
            if not p.is_absolute() or not p.is_file():
                sys.exit(f"❌ items[{i}]（{ref}）图片不存在或不是绝对路径：{it['image']}")
            if p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
                sys.exit(f"❌ items[{i}]（{ref}）不支持的图片格式：{p.suffix}")
        it["cell"] = ref

    checkbox_ranges: list[str] = list(plan.get("checkbox_ranges") or [])
    if args.ensure_checkbox and not checkbox_ranges:
        checkbox_ranges = _infer_checkbox_ranges(items)

    prepare_sheet(PLAN_URL)
    print(f"📄 {len(items)} 个单元格 · 会话 {SESSION}" + ("（dry-run）" if args.dry_run else ""))
    if checkbox_ranges:
        if args.dry_run:
            print(f"  ☑️  计划补复选框区间：{', '.join(checkbox_ranges)}")
        else:
            for rng in checkbox_ranges:
                st = ensure_checkbox_range(rng)
                if st == "added":
                    print(f"  ✅ 已补复选框数据验证：{rng}")
                else:
                    print(f"  ⏭  已有复选框格式：{rng}")

    states = read_states(items) if args.dry_run else {}
    done = skipped = 0
    for it in items:
        ref = it["cell"]
        if "check" in it:
            kind, label = "勾选", ("☑" if it["check"] else "☐")
        elif "image" in it:
            kind, label = "图片", Path(it["image"]).name
        else:
            kind, label = "文字", str(it["text"])[:30]

        if args.dry_run:
            info = states.get(ref) or {"error": "没有读到"}
            if info.get("error"):
                print(f"  {ref:<5} {kind} ← {label}   ⚠️ 读取失败：{info['error']}")
                continue
            if "check" in it:
                state = bool(info.get("checked"))
                fval = info["formula"].lower()
                warn = "" if fval in ("true", "false") else "（⚠️ 无复选框格式，需补数据验证）"
                print(f"  {ref:<5} {kind} ← {label}   当前：{'☑' if state else '☐'}{warn}")
                continue
            cur = info["formula"]
            print(f"  {ref:<5} {kind} ← {label}   当前：{cur[:30]!r}" + ("（编辑栏为空，可能有图）" if not cur else ""))
            continue

        try:
            if "check" in it:
                res = run_js(f"return await setCheck({js_str(ref)}, {json.dumps(it['check'])});")
                if res == "same":
                    print(f"  ⏭  {ref} 已是 {label}"); skipped += 1; continue
                if res != "ok":
                    raise RuntimeError(f"{ref} 点击后勾选状态没变（这一格可能不是复选框）")
            elif "text" in it:
                res = do_text(ref, str(it["text"]), args.overwrite)
                if res["status"] == "same":
                    print(f"  ⏭  {ref} 已是目标值"); skipped += 1; continue
                if res["status"] == "occupied":
                    print(f"  ⏭  {ref} 已有内容 {res['current'][:30]!r}（加 --overwrite 才覆盖）"); skipped += 1; continue
            else:
                do_image_retry(ref, Path(it["image"]).expanduser(), args.overwrite)
            print(f"  ✅ {ref} {kind} ← {label}")
            done += 1
        except RuntimeError as e:
            if "已有内容" in str(e):
                print(f"  ⏭  {e}"); skipped += 1; continue
            print(f"  ❌ {e}")
            print(f"\n已完成 {done}，跳过 {skipped}，停在 {ref}。修好后重跑同一份 plan，已写好的格子会自动跳过。")
            sys.exit(1)

    if not args.dry_run:
        print(f"\n✅ 完成：写入 {done}，跳过 {skipped}")


if __name__ == "__main__":
    main()
