#!/usr/bin/env python3
"""make_plan.py — 把 test-cases-to-postman 产物转换成 wecom-sheet-fill 的 plan.json。

用法：
    python3 make_plan.py \
      --workdir docs/orders \
      --env test \
      --url "https://doc.weixin.qq.com/sheet/..." \
      --start-row 76 \
      --title "【订单中心】订单列表接口 /orders/*" \
      --out /abs/path/plan.json

    # 给表里已有的用例行补 pre / prod 列：按 B 列里的 [step id] 自动找行（需 wxdoc 会话已登录）
    python3 make_plan.py --workdir docs/orders --env pre \
      --url "https://doc.weixin.qq.com/sheet/..." \
      --locate --block "订单列表" --out /abs/path/plan.json

默认列映射（可通过参数覆盖）：
    test → C（勾选）/ D（截图），默认写入 B 列用例描述
    pre  → E（勾选）/ F（截图），默认不重复写 A/B 列（增量补填）
    prod → G（勾选）/ H（截图），默认不重复写 A/B 列（增量补填）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

STEP_ID_RE = re.compile(r"\[([A-Za-z0-9_-]+)\]")

ENV_COL_MAP = {
    "test": ("C", "D"),
    "pre": ("E", "F"),
    "prod": ("G", "H"),
}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="从 test-cases-to-postman 产物生成 wecom-sheet-fill plan.json")
    p.add_argument("--workdir", required=True, help="业务测试目录（含 postman/collection.json）")
    p.add_argument("--url", required=True, help="企业微信表格链接（https://doc.weixin.qq.com/...）")
    where = p.add_mutually_exclusive_group(required=True)
    where.add_argument("--start-row", type=int, help="起始空行行号（如 76）：新需求整块写进空行时用")
    where.add_argument(
        "--locate",
        action="store_true",
        help="按描述列里的 [step id] 在表格里找已有行（补 pre/prod 列时用；会读线上表格，需 wxdoc 会话）",
    )
    p.add_argument("--block", default="", help="配合 --locate：需求名称关键字，只在该需求的行块里找（step id 跨需求重复时必填）")
    p.add_argument("--scan-from", type=int, default=3, help="配合 --locate：从第几行开始扫（默认 3，跳过两行表头）")
    p.add_argument("--env", default="test", choices=("test", "pre", "prod"), help="环境名（默认 test）")
    p.add_argument("--title", default="", help="可选：写入 A<start-row> 的需求名称")
    p.add_argument("--out", required=True, help="输出 plan.json 路径")
    p.add_argument("--session", default="wxdoc", help="playwright-cli 会话名（默认 wxdoc）")
    p.add_argument("--title-col", default="A", help="需求名称列（默认 A）")
    p.add_argument("--desc-col", default="B", help="功能点描述列（默认 B）")
    p.add_argument("--check-col", default="", help="勾选列（默认按 env：test=C, pre=E, prod=G）")
    p.add_argument("--img-col", default="", help="截图列（默认按 env：test=D, pre=F, prod=H）")
    p.add_argument("--with-desc", action="store_true", help="强制写入描述列（非 test 环境默认不重复写）")
    p.add_argument("--no-desc", action="store_true", help="跳过写入描述列")
    p.add_argument("--skip-check", action="store_true", help="跳过勾选列与 checkbox_ranges")
    p.add_argument("--skip-images", action="store_true", help="跳过截图列")
    p.add_argument(
        "--respect-result",
        action="store_true",
        help="按 newman-report(-<env>).json 结果决定是否勾选（仅 PASS 勾 true，FAIL 勾 false）",
    )
    return p.parse_args()


def extract_step_id(name: str) -> str:
    m = STEP_ID_RE.search(name)
    return m.group(1) if m else name.strip()


def load_step_pass_map(workdir: Path, env: str) -> dict[str, bool]:
    postman = workdir / "postman"
    candidates = [postman / f"newman-report-{env}.json", postman / "newman-report.json"]
    report_path = next((p for p in candidates if p.is_file()), None)
    if not report_path:
        sys.exit(f"❌ --respect-result 找不到 Newman JSON 报告（检查了 {[p.name for p in candidates]}）")
    raw = json.loads(report_path.read_text(encoding="utf-8"))
    run = raw.get("run", raw)
    result: dict[str, bool] = {}
    for ex in run.get("executions", []):
        sid = extract_step_id(ex.get("item", {}).get("name", ""))
        assertions = ex.get("assertions") or []
        ok = not ex.get("requestError") and not any(a.get("error") for a in assertions)
        result[sid] = ok
    return result


def contiguous_ranges(col: str, rows: list[int]) -> list[str]:
    """[5,6,7,10] → ['E5:E7', 'E10:E10']（col 为空时只输出行号区间）。"""
    out: list[str] = []
    if not rows:
        return out
    start = prev = rows[0]
    for r in rows[1:] + [None]:
        if r is not None and r == prev + 1:
            prev = r
            continue
        out.append(f"{col}{start}:{col}{prev}" if col else (f"{start}-{prev}" if start != prev else f"{start}"))
        if r is not None:
            start = prev = r
    return out


def locate_rows(args: argparse.Namespace, step_ids: list[str]) -> dict[str, int]:
    """读线上表格，把每个 step id 对到描述列里含 [step id] 的那一行。"""
    sys.path.insert(0, str(SCRIPT_DIR))
    import fill_sheet as fs

    fs.SESSION = args.session
    fs.PLAN_URL = args.url
    if fs.file_chooser_open():
        fs.reset_tab()
    fs.ensure_sheet(args.url)
    print(f"🔎 扫描表格 {args.title_col.upper()}/{args.desc_col.upper()} 列（从第 {args.scan_from} 行起）…")
    rows = fs.scan_rows(args.title_col, args.desc_col, start=args.scan_from)
    mapping, problems = fs.match_rows(rows, step_ids, args.block)
    if problems:
        sys.exit("❌ 定位失败：\n  " + "\n  ".join(problems))
    print("   定位结果：" + "，".join(f"{sid}→{mapping[sid]}" for sid in step_ids))
    return mapping


def main() -> None:
    args = parse_args()
    if not args.url.startswith("https://doc.weixin.qq.com/"):
        sys.exit("❌ --url 必须是 https://doc.weixin.qq.com/ 的表格链接")
    if args.start_row is not None and args.start_row < 1:
        sys.exit("❌ --start-row 必须 >= 1")
    if args.locate and args.title:
        sys.exit("❌ --locate 用于已有行，不写需求名称；去掉 --title")

    workdir = Path(args.workdir).expanduser().resolve()
    col_path = workdir / "postman" / "collection.json"
    if not col_path.is_file():
        sys.exit(f"❌ 找不到 {col_path}")

    collection = json.loads(col_path.read_text(encoding="utf-8"))
    cases = collection.get("item") or []
    if not cases:
        sys.exit(f"❌ {col_path} 中没有任何 case")

    default_check, default_img = ENV_COL_MAP[args.env]
    title_col = args.title_col.upper()
    desc_col = args.desc_col.upper()
    check_col = (args.check_col or default_check).upper()
    img_col = (args.img_col or default_img).upper()

    write_desc = False if args.no_desc else (True if args.with_desc else args.env == "test")
    if args.locate:
        write_desc = False   # 行就是靠描述列对上的，不再重写
    pass_map = load_step_pass_map(workdir, args.env) if args.respect_result else {}

    shots_dir = workdir / "postman" / "screenshots" / args.env
    manifest_path = shots_dir / "manifest.json"
    manifest: dict[str, dict] = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    )

    step_ids = [extract_step_id(c["name"]) for c in cases]
    if args.locate:
        row_of = locate_rows(args, step_ids)
    else:
        row_of = {sid: args.start_row + idx for idx, sid in enumerate(step_ids)}
    rows_sorted = sorted(row_of.values())
    start_row, end_row = rows_sorted[0], rows_sorted[-1]

    items: list[dict] = []

    # 1) 文字（先 A 标题，再 B 用例描述）
    if args.title:
        items.append({"cell": f"{title_col}{start_row}", "text": args.title})
    if write_desc:
        for c in cases:
            items.append({"cell": f"{desc_col}{row_of[extract_step_id(c['name'])]}", "text": c["name"]})

    # 2) 勾选（放在图片前，避免被 reload 拖慢）
    checkbox_ranges: list[str] = []
    if not args.skip_check:
        for c in cases:
            sid = extract_step_id(c["name"])
            checked = pass_map.get(sid, True) if args.respect_result else True
            items.append({"cell": f"{check_col}{row_of[sid]}", "check": checked})
        checkbox_ranges.extend(contiguous_ranges(check_col, rows_sorted))

    # 3) 图片（do_image 每张会 reload，统一放最后）
    if not args.skip_images:
        missing: list[str] = []
        for c in cases:
            sid = extract_step_id(c["name"])
            fname = manifest.get(sid, {}).get("file") or f"{sid}.png"
            img = (shots_dir / fname).resolve()
            if not img.is_file():
                missing.append(f"{sid} ({img})")
            else:
                items.append({"cell": f"{img_col}{row_of[sid]}", "image": str(img)})
        if missing:
            sys.exit(
                f"❌ 缺少 {len(missing)} 张截图（目录 {shots_dir}）：\n  "
                + "\n  ".join(missing[:10])
                + ("\n  …" if len(missing) > 10 else "")
            )

    plan: dict = {
        "url": args.url,
        "session": args.session,
        "items": items,
    }
    if checkbox_ranges:
        plan["checkbox_ranges"] = checkbox_ranges

    out_path = Path(args.out).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"✅ 已生成 {out_path}")
    contiguous = end_row - start_row + 1 == len(cases)
    rows_txt = f"{start_row} ~ {end_row}" if contiguous else ", ".join(contiguous_ranges("", rows_sorted))
    print(f"   环境：{args.env} | 行号：{rows_txt}（{len(cases)} 条）| 单元格数：{len(items)}")
    cols = []
    if args.title:
        cols.append(f"{title_col}{start_row}=需求名称")
    if write_desc:
        cols.append(f"{desc_col}=描述")
    if not args.skip_check:
        cols.append(f"{check_col}=勾选")
    if not args.skip_images:
        cols.append(f"{img_col}=截图")
    print("   列映射：" + "，".join(cols))
    if checkbox_ranges:
        print(f"   自动补复选框区间：{', '.join(checkbox_ranges)}")


if __name__ == "__main__":
    main()
