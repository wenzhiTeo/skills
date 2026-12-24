---
name: custom-summary-trace
description: >-
  定位舆情自定义总结（Custom AI Summary）的整条表链路：例行 / 一次性 / 关键词分析来源，高级 / 普通模式，
  从例行配置 → 执行记录 → t_opinion_advanced_summary → 事件，给一个 task_id、例行任务 ID 或 short_url 就能查出卡在哪一步。
  Use whenever the user asks about t_opinion_advanced_summary、t_opinion_repeat_summary_tasks、
  t_opinion_repeat_summary_task_executions, or says 例行任务为什么没产出 / 没收到报告 / 总结一直转圈 / 总结失败 /
  为什么重复生成 / 哪些例行在跑 / 整理例行任务 / 从某天开始的 repeat / 例行 ID 为什么不连续 / task_type 2 和 3 是什么 /
  这条总结是例行还是一次性, even if they only paste a task_id like opinion-advanced-user-1382-60526. Read-only.
  默认查正式库，用户明确说测试 / test 才查测试库.
  Not for Hot event（另一条链路）, GPT 日报（gpt-daily-report）, or arbitrary SQL（opinion-db-query）.
---

# 自定义总结链路定位

## 先分清两个维度

"例行 / 高级 / 普通"不是并列的三类。来源和模式各看各的字段，任意组合都存在。

**模式**看 `task_type`：主表 `2`=高级、`3`=普通；执行记录表写成 `advanced` / `basic`。普通模式没有事件列表。

**来源**不能只看 `scenario`：

| 来源 | 怎么认 |
|---|---|
| 自定义总结-例行 | `scenario = 'repeat'` |
| 关键词 / Topic 分析（例行和一次性都有） | `scenario` 多数是空，用 `t_opinion_keyword_analysis_scheduler_tasks_queue.summary_task_id` 反查，再看队列表的 `task_type`（`recurring` / `temporary`） |
| URL 分析、视频、PUBG 周报 | `scenario` 为 `url_*`、`video_*`、`pubg_*` |
| 页面一次性 | 以上都不是 |

用户说"例行"时，先说明这次的口径是只算 `repeat`，还是也算关键词分析的例行。

## 表链路

```
t_opinion_repeat_summary_tasks            例行配置（id = 页面 preview/{id}）
   ↓ id = t_id
t_opinion_repeat_summary_task_executions  每个周期一行，start_date / end_date 是数据窗口
   ↓ task_id
t_opinion_advanced_summary                主表，正文、status、life_tree；其他来源直接写这里
   ↓ task_id
t_opinion_advanced_summary_event          事件列表，仅高级
```

主表之后的投递、回调、status 含义、堆积告警，看 `opinion-cron/docs/pipeline/advanced_summary.md`；
关键词分析看同目录 `keyword_topic_analysis.md`。这里不重复。仓库在 `~/Documents/code_folder/`。

## 命令

**环境**：默认查正式库。只有用户明确说"测试 / 测试环境 / test"才加 `--env test`（测试库 `db_ieg_spider`，要先开 SSH 隧道）。
任务名里带"测试"不算。不从 ID 猜环境：例行任务 ID 两边会重号，查出来的可能是另一条任务。
查不到就直接说这个库里没有，**不去另一个库再查**，也不自动换环境重试。

```bash
S=~/.claude/skills/custom-summary-trace/scripts/trace.py
python3 $S find 62                                   # 例行任务 ID：配置 + 最近执行
python3 $S find opinion-advanced-user-1382-60526     # 总结 task_id：来源、状态、life_tree，反查例行
python3 $S find <32 位 short_url>
python3 $S find --exec 26571                         # 执行记录 ID（日志里的 repeat_task_id_26571）
python3 $S runs --since 2026-12-01 [--until D] [--game ID]   # 每个例行任务跑了几次、成功几次
python3 $S runs --since 2026-12-01 --new             # 只看这段时间新建的例行任务
python3 $S dups --since 2026-12-01                   # 重复生成
python3 $S find 62 --env test                        # 任何命令加 --env test 就查测试库
```

加 `--json` 可再加工（导 Excel 等）。`--until` 不含当天。

"从某天开始例行的"有两种理解：那天之后**跑过的**（`runs`）和那天之后**新建的**（`--new`）。没说清就两个都给，先说哪个是哪个。

## 按现象定位

| 现象 | 怎么查 | 常见结论 |
|---|---|---|
| 例行没产出 | `find <例行ID>` 看状态和执行记录 | 已删除 / 已暂停 / 已到期；周期还没结束（月、季任务要等 `end_date` 过了才跑）；或执行是 `failed` + `not data` |
| 执行 `finish` 却没报告 | `find --exec <id>` 看总结状态 | 执行的 `finish` 只代表总结任务**已创建**，成没成功看主表 `status` |
| 总结卡住或失败 | `find <task_id>` 看 `life_tree` 停在哪 | 对照 pipeline 文档的"排查" |
| 主表条数多于执行次数 | `dups` | 同一周期同一条 SQL 生成了多次。原因未确认，不要当结论说 |
| 例行 ID 不连续 | `runs` 对比全部任务 | ID 本身连续，缺的是没跑的：已删除、已暂停、已到期 |

## 容易看错的地方

- **无数据的周期主表里没有记录**，只在执行记录表里（`failed`，`error_message` 含 `not data`）。只查主表会漏。cron 不会自动重跑这个周期。
- **任务还在不在跑要同时看三个字段**：`status=1`（0 是删除）、`is_paused=0`、`cycle_end_date` 未到。到期后 cron 会自动写 `is_paused=1`，所以"已暂停"不等于有人手动停。
- **`short_url` 不能跨主表和例行表 JOIN**：两列排序规则不同，会直接报错。分两次查，或用 `task_id` 走执行记录表。
- **统计例行产出时**按执行记录算，按主表算会把重复生成的也算进去。

## 代码

| 环节 | 位置 |
|---|---|
| 创建 / 修改例行 | pc-backend `services/summary/repeat_summary/repeat_summary.go` |
| 到点生成执行记录、自动暂停 | cron `services/crontab/repeatSummaryTask.go` `executeAndCheckCompensate` |
| 执行 → 创建总结 | 同文件 `executeTaskCreateSummary`，再到 `summary/comm.go` `CommCreateSummary` |
| 一次性创建 | pc-backend `services/summary/advanced_summary.go` `CreateGptTask` |

## 怎么回答

先一句话说结论（卡在哪一步 / 有多少），再给表。写明查的是正式库还是测试库、时间范围和"例行"的口径。
不输出邮箱。只查不改：重跑、改状态、恢复任务都交给用户决定。
