#!/usr/bin/env python3
"""读告警汇总 xlsx：列出每条告警，并按 接口+状态码 汇总命中明细、给出样例 traceId。

用法: python3 -I read_alerts.py <file.xlsx>
"""
import re
import sys
from collections import Counter, defaultdict

import openpyxl

TRACE = re.compile(r"\b[0-9a-f]{32}\b")


def rows_of(ws):
    it = ws.iter_rows(values_only=True)
    head = [str(c or "").strip() for c in next(it, [])]
    return head, [dict(zip(head, r)) for r in it if any(c is not None for c in r)]


def pick(row, *names):
    """列名会随模板变，按关键字模糊匹配。"""
    for n in names:
        for k, v in row.items():
            if n in k and v not in (None, ""):
                return str(v)
    return ""


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    wb = openpyxl.load_workbook(sys.argv[1], data_only=True)
    for ws in wb:
        head, rows = rows_of(ws)
        joined = " ".join(head)
        if "告警标题" in joined:
            print(f"## {ws.title}：{len(rows)} 条告警")
            for i, r in enumerate(rows, 1):
                print(f"{i}. {pick(r, '告警标题')}")
                print(f"   次数 {pick(r, '触发次数')} | 时间 {pick(r, '首次')} ~ {pick(r, '最近')} | 接口 {pick(r, '定位')}")
                print(f"   表里的结论（待核实）: {pick(r, '问题分类')} / {pick(r, '根因')}")
                print(f"   traceId: {' '.join(TRACE.findall(pick(r, '追踪'))) or '无'}")
        elif any("traceId" in h for h in head):
            groups = defaultdict(list)
            for r in rows:
                groups[(pick(r, "接口"), pick(r, "状态码"))].append(r)
            print(f"\n## {ws.title}：{len(rows)} 行（同一条日志可能因多个口径重复出现）")
            for (api, st), rs in sorted(groups.items(), key=lambda x: -len(x[1])):
                ids = list(dict.fromkeys(t for r in rs for t in TRACE.findall(pick(r, "traceId"))))
                users = Counter(pick(r, "用户") for r in rs).most_common(3)
                cost = [float(x) for x in (pick(r, "耗时") for r in rs) if re.fullmatch(r"[\d.]+", x)]
                print(f"- {api} {st}: {len(rs)} 行，{len(ids)} 个请求，最长 {max(cost, default=0):.0f}ms，用户 {', '.join(f'{u} {n}' for u, n in users)}")
                print(f"  样例: {' '.join(ids[:3])}")


main()
