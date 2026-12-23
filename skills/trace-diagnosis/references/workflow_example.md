# 完整示例：列表接口冷缓存耗时 29s 的定位与优化

下面是一次完整的性能定位过程，接口名和地址已替换为示例值。

## 背景

`items/list` 接口冷缓存耗时 29.4s，用户反馈"太慢"。已知该接口会逐条调用翻译服务翻译大量文本。

## 第一步：获取 trace

用户提供 traceId `<trace_id>` 和 SkyWalking GraphQL 地址。用 curl 拉取完整 trace：

```bash
curl -s --url '<graphql_url>' -H 'Authorization: <auth>' \
  --data-raw $'{"query":"query queryTrace($traceId: ID!) {... }","variables":{"traceId":"<trace_id>"}}' \
  -o /tmp/trace.json
# saved 2587352 bytes
```

trace 2.5MB，2007 个 span。

## 第二步：分析找瓶颈

```bash
python3 analyze_trace.py /tmp/trace.json
```

输出：
```
入口: /api/v1/items/list
总耗时: 29401ms
span 总数: 2007

按 peer 分组统计:
peer                                          count  total_ms    avg_ms   max_ms
translator.internal:8080/translate          2000   232947     116      367
redis.internal:6379 (redis)                    2      8          4        8

主瓶颈候选: translator.internal:8080/translate
  调用数: 2000
  瞬时并发峰值: 10
  实际并发度: 7.9  (= 总cpu时间 232947ms / wall 29401ms)

  单次耗时分布:
    min=3ms  p50=124ms  p90=198ms  p99=311ms  max=367ms  avg=116ms

  诊断:
  - 实际并发度(7.9) 远低于峰值(10)，说明存在上游限流/串行等待
  - 瓶颈大概率在上游并发控制（如 errgroup SetLimit、信号量），提高上游并发可提升吞吐
```

关键发现：
- 2000 次 translator 调用，瞬时并发峰值只有 10，实际并发度 7.9
- 信号量配置 15，但 errgroup `SetLimit(2) × SetLimit(3) = 6` 在上游卡死了并发
- translator avg 116ms，占总耗时 99%

## 第三步：提取真实请求参数

```bash
python3 analyze_trace.py /tmp/trace.json --extract-requests /tmp/real_requests.json
# 提取 1000 个去重请求，保存到 /tmp/real_requests.json
# 文本长度: min=1 p50=4 p90=8 max=15
# 去重率: 50.0% (2000 -> 1000)
```

意外发现：50% 重复率——1000 个唯一文本被调了 2000 次，缓存去重可砍掉一半调用量。

## 第四步：压测验证调参

考虑把并发提到 20（errgroup 4×5）。用真实参数压测验证：

```
并发15, 请求2000: 成功2000 失败0   avg=29ms  p99=99ms   max=7.2s  ✅
并发20, 请求2000: 成功1998 失败2   avg=102ms p99=370ms  max=8s超时  ⚠️
```

20 并发出现 8s 超时——服务端开始排队堆积。结论：15 安全，20 过界。

## 第五步：落地方案

基于压测结论，不是硬上 20，而是：
1. errgroup `SetLimit(2→3)` × `SetLimit(3→5)` = 15（匹配信号量，已验证零失败）
2. 本地 `sync.Map` 缓存去重（50% 重复率，调用量减半）

预计 29s → 10-12s，稳妥且不增加下游压力。

## 教训

1. **"500 并发零拒绝"是短突发压测结论，不能套用到持续负载**：20 并发持续 2000 请求就出现超时
2. **瞬时并发峰值 ≠ 持续并发安全边界**：必须用真实参数测持续负载
3. **实际并发度 = 总cpu时间 / wall时间**，这个指标比峰值更能反映"并发是否被打满"
4. **压测要用真实请求参数**：真实文本 avg 116ms，短文本压测只有 17ms，差 5-7 倍
5. **缓存去重是零风险的优化**：不动下游，直接砍调用量