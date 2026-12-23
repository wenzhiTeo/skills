---
name: trace-diagnosis
description: >-
  通过 SkyWalking trace 定位接口性能瓶颈，提取真实请求参数，压测验证并发调参。
  当用户提到接口慢/耗时长、查 trace、分析 SkyWalking、定位性能瓶颈、压测、
  验证并发/信号量/连接池调参、下游服务慢等场景时触发。
  也适用于"这个接口为什么慢""帮我看看 trace""并发调到多少安全""压测一下"等泛化表述。
---

# Trace 瓶颈定位与压测验证

当接口耗时长，用 SkyWalking trace 精确定位"慢在哪个下游调用"，再用真实请求参数压测验证"调参后是否安全"，避免凭经验猜并发上限。

## 为什么需要这个流程

凭经验调并发容易翻车：服务端压测"500 并发零拒绝"，但真实场景下"20 并发持续 2000 请求"却会丢请求。差异来自：
- 压测是短时突发，生产是持续压力（令牌桶/内存累积）
- 压测用短文本，生产文本更长
- 瞬时并发峰值 ≠ 平均并发度

只有用**真实请求参数**还原压测，才能得出可信结论。

`$SKILL` = 本 skill 所在目录。

## 执行流程

### 第一步：获取 trace

向用户要两样东西：
1. `traceId`（从日志或请求返回里拿）
2. SkyWalking 访问信息：GraphQL 地址、Authorization 头

用 GraphQL 查询拉取完整 trace：

```bash
curl -s --url '<SKYWALKING_GRAPHQL_URL>' \
  -H 'Authorization: <AUTH_HEADER>' \
  -H 'Content-Type: application/json' \
  --data-raw $'{"query":"query queryTrace($traceId: ID!) {\\n  trace: queryTrace(traceId: $traceId) {\\n    spans {\\n      traceId\\n      segmentId\\n      spanId\\n      parentSpanId\\n      serviceCode\\n      serviceInstanceName\\n      startTime\\n      endTime\\n      endpointName\\n      type\\n      peer\\n      component\\n      isError\\n      layer\\n      tags { key value }\\n    }\\n  }\\n  }","variables":{"traceId":"<TRACE_ID>"}}' \
  -o /tmp/trace.json
```

trace 可能很大（本次示例 2.5MB / 2007 spans），务必存文件，不要直接输出到终端。

### 第二步：分析 trace 找瓶颈

运行分析脚本：

```bash
python3 $SKILL/scripts/analyze_trace.py /tmp/trace.json
```

脚本输出四块关键信息：
1. **入口 span 总耗时** — 接口整体慢到什么程度
2. **按 peer 分组的调用统计** — 慢在哪个下游（count / total_ms / avg / max）
3. **瞬时并发峰值 & 实际并发度** — 并发是否被打满（峰值 = 同时进行的 span 数；实际并发度 = 总 cpu 时间 / wall 时间）
4. **单次耗时分布** — min/p50/p90/p99/max/avg

核心判断逻辑：
- **实际并发度远低于配置上限** → 瓶颈在上游限流（如 errgroup SetLimit、信号量），提高上游并发即可
- **实际并发度接近配置上限但耗时仍高** → 瓶颈在下游服务端，提高并发无益甚至有害
- **某些 peer 的 avg 耗时占比异常** → 针对性优化该下游调用

### 第三步：提取真实请求参数

分析脚本会从 HTTP Exit span 的 tags 里提取 `requestParams`（需要你的服务在埋点时写入这个 tag；用别的名字就加 `--tag <名字>`），去重后保存为 JSON，供压测使用：

```bash
python3 $SKILL/scripts/analyze_trace.py /tmp/trace.json --extract-requests /tmp/real_requests.json
```

这一步是流程的关键——用真实参数压测才能还原真实负载。本次示例中，真实文本去重后 1000 个（原始 2000 次，50% 重复率），压测结论与 trace 实测吻合（avg 102ms vs 116ms）。

### 第四步：压测验证调参

压测会给目标服务带来真实压力，**只对你有权限压测的环境执行，先跟服务负责人打招呼**。把模板复制到项目临时目录运行（只用标准库）：

```bash
# 复制模板到项目临时目录
cp $SKILL/scripts/stress_test.go cmd/stress_tmp/main.go

# 鉴权头从环境变量读，不写进代码和命令行历史
export STRESS_AUTH='<Authorization 头的值>'
# 默认把提取到的参数原样作为请求体；业务码字段不同就改 main.go 顶部的 isOK
go run ./cmd/stress_tmp/ -url http://<host>/<path> -mode ladder -steps 5,10,15 -requests /tmp/real_requests.json
```

压测脚本的判断标准（**不能只看成功率**）：
- **成功率**：必须 100%，任何失败都说明并发过高
- **avg 耗时**：与 trace 实测对比，吻合说明还原了真实负载
- **p99 / max**：max 接近超时阈值说明服务端开始排队
- **吞吐**：随并发线性提升说明未到瓶颈，持平说明已到瓶颈

**阶梯递增，不要一次测到底**：从当前值起步，逐步递增。本次示例：15→20，15 零失败而 20 出现 8s 超时，安全边界就确定了。

### 第五步：清理临时文件

压测脚本临时放在 `cmd/stress_tmp/`，验证完务必删除，不要提交到仓库：

```bash
rm -rf cmd/stress_tmp /tmp/trace.json /tmp/real_requests.json
```

## 关键经验

- **压测验证 ≠ 引用历史数据**：方案文档里记录的"500 并发零拒绝"不能直接套用到新场景，必须用真实参数重新压测
- **瞬时并发峰值 ≠ 持续并发**：峰值 15 零失败不代表持续 2000 请求零失败，必须测持续负载
- **EOF 失败可被重试兜住，超时失败兜不住**：超时是服务端排队的信号，出现即说明到了边界
- **用真实参数压测才能还原真实 avg**：短文本压测 avg 17ms，真实场景 avg 116ms，差 5-7 倍

## 完整示例

见 [references/workflow_example.md](references/workflow_example.md)。
