#!/usr/bin/env python3
"""Analyze SkyWalking trace JSON to locate performance bottleneck.

Usage:
    python3 analyze_trace.py <trace.json>
    python3 analyze_trace.py <trace.json> --extract-requests <output.json>

Outputs:
    - Entry span total latency
    - Per-peer call statistics (count, total, avg, max ms)
    - Peak concurrency & effective concurrency
    - Latency distribution (min, p50, p90, p99, max, avg)
    - (optional) Extracted real request params, deduplicated
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict


def load_trace(path):
    with open(path) as f:
        data = json.load(f)
    spans = data["data"]["trace"]["spans"]
    return spans


def find_entry(spans):
    for s in spans:
        if s["type"] == "Entry":
            return s
    return None


def percentile(sorted_list, p):
    if not sorted_list:
        return 0
    idx = int(len(sorted_list) * p)
    if idx >= len(sorted_list):
        idx = len(sorted_list) - 1
    return sorted_list[idx]


def analyze(spans):
    entry = find_entry(spans)
    if not entry:
        print("ERROR: no Entry span found", file=sys.stderr)
        sys.exit(1)

    wall = entry["endTime"] - entry["startTime"]
    print("=" * 60)
    print(f"入口: {entry['endpointName']}")
    print(f"总耗时: {wall}ms")
    print(f"span 总数: {len(spans)}")

    # 按 peer 分组 (Exit spans)
    by_peer = defaultdict(list)
    for s in spans:
        if s["type"] == "Exit" and s.get("peer"):
            by_peer[s["peer"]].append(s)

    print("\n" + "=" * 60)
    print("按 peer 分组统计:")
    print(f"{'peer':<45} {'count':>6} {'total_ms':>10} {'avg_ms':>8} {'max_ms':>8}")
    print("-" * 80)
    for peer, group in sorted(by_peer.items(), key=lambda x: -sum(g["endTime"] - g["startTime"] for g in x[1])):
        durations = [g["endTime"] - g["startTime"] for g in group]
        total = sum(durations)
        avg = total // len(durations)
        mx = max(durations)
        print(f"{peer:<45} {len(group):>6} {total:>10} {avg:>8} {mx:>8}")

    # 找出调用次数最多的 HTTP Exit peer (主瓶颈候选)
    http_peers = {p: g for p, g in by_peer.items()
                  if any(s["layer"] == "Http" for s in g)}
    if http_peers:
        main_peer = max(http_peers, key=lambda p: len(http_peers[p]))
        main_spans = http_peers[main_peer]
        print(f"\n主瓶颈候选: {main_peer}")

        # 瞬时并发峰值
        events = []
        for s in main_spans:
            events.append((s["startTime"], 1))
            events.append((s["endTime"], -1))
        events.sort()
        cur = peak = 0
        for _, d in events:
            cur += d
            if cur > peak:
                peak = cur

        # 实际并发度
        total_cpu = sum(s["endTime"] - s["startTime"] for s in main_spans)
        eff = total_cpu / wall if wall > 0 else 0

        print(f"  调用数: {len(main_spans)}")
        print(f"  瞬时并发峰值: {peak}")
        print(f"  实际并发度: {eff:.1f}  (= 总cpu时间 {total_cpu}ms / wall {wall}ms)")

        # 耗时分布
        durations = sorted(s["endTime"] - s["startTime"] for s in main_spans)
        n = len(durations)
        print(f"\n  单次耗时分布:")
        print(f"    min={durations[0]}ms  p50={percentile(durations, 0.5)}ms  "
              f"p90={percentile(durations, 0.9)}ms  p99={percentile(durations, 0.99)}ms  "
              f"max={durations[-1]}ms  avg={sum(durations)//n}ms")

        # 诊断提示
        print("\n  诊断:")
        if eff < peak * 0.7:
            print(f"  - 实际并发度({eff:.1f}) 远低于峰值({peak})，说明存在上游限流/串行等待")
            print(f"  - 瓶颈大概率在上游并发控制（如 errgroup SetLimit、信号量），提高上游并发可提升吞吐")
        else:
            print(f"  - 实际并发度({eff:.1f}) 接近峰值({peak})，下游已满载")
            print(f"  - 提高上游并发无益甚至有害，需优化下游服务或减少调用量（如缓存去重）")

        return main_spans
    return []


def extract_requests(spans, output_path, tag_name="requestParams", ignore=("traceId", "requestId", "timestamp")):
    """从 HTTP Exit span 的 tags 提取请求参数，去重后保存。"""
    all_params = []
    for s in spans:
        for tag in s.get("tags", []):
            if tag["key"] == tag_name:
                try:
                    p = json.loads(tag["value"])
                except (json.JSONDecodeError, KeyError):
                    continue
                all_params.append(p)
                break

    # 去重时忽略每次都不同的字段，剩下的内容相当于缓存的 key
    seen = set()
    unique = []
    for p in all_params:
        body = {k: v for k, v in p.items() if k not in ignore} if isinstance(p, dict) else p
        key = json.dumps(body, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            unique.append(p)

    with open(output_path, "w") as f:
        json.dump(unique, f, ensure_ascii=False, indent=2)

    print(f"\n提取 {len(unique)} 个去重请求，保存到 {output_path}")

    # 去重率
    total = len(all_params)
    u = len(unique)
    if total > 0:
        cache_hit_rate = (1 - u / total) * 100
        print(f"业务key去重率: {cache_hit_rate:.1f}% ({total} -> {u})")
        if cache_hit_rate < 10:
            print("  ⚠️ 缓存去重收益低，每个请求基本唯一")
        elif cache_hit_rate < 40:
            print("  缓存去重有一定收益")
        else:
            print("  ✅ 缓存去重收益高，调用量可大幅减少")


def main():
    parser = argparse.ArgumentParser(description="Analyze SkyWalking trace for bottleneck")
    parser.add_argument("trace", help="trace JSON file path")
    parser.add_argument("--extract-requests", metavar="OUTPUT", help="extract real request params to file")
    parser.add_argument("--tag", default="requestParams", help="span tag that holds the request params (default: requestParams)")
    parser.add_argument("--ignore", default="traceId,requestId,timestamp", help="comma-separated fields ignored when deduplicating")
    args = parser.parse_args()

    spans = load_trace(args.trace)
    main_spans = analyze(spans)

    if args.extract_requests:
        # 提取所有 HTTP Exit spans 的请求参数
        http_spans = [s for s in spans if s["type"] == "Exit" and s["layer"] == "Http"]
        extract_requests(http_spans, args.extract_requests, args.tag, tuple(args.ignore.split(",")))


if __name__ == "__main__":
    main()