# cron：写和改定时任务

任务在 `services/crontab/`，入口都在 `main.go` 注册。接口前缀 `api/`，主要用来手动触发、调试和接收回调。

## 改动的习惯

- **按游戏放开或豁免，用代码里的白名单**，不进 `app.ini`：一个 `map[string]struct{}`，每行注释写游戏名，配一个小判断函数和表驱动单测。范本：`services/crontab/keywordAnalysis/producer/recurring_auto_summary.go`、`keywordAnalysis/quota_exempt.go`。
- **不同用途的名单分开维护**，取消其中一个不影响另一个。
- **放开的范围要最小**：能限定某个游戏、某种任务类型，就不要全部放开。例：The Cube 的小时级任务只放开 `topic`。
- 放开前算量：小时级任务的量是天级的 24 倍，会不会占满每日总结额度、GPT 成本。
- 白名单以外的任务行为必须和原来完全一样，单测里要有"不在名单内"的用例。
- 看着多余的状态或判断（如 `complete_without_summary`、例行任务一律 `need_summary=0`），先查 git 历史，常常是控制成本时故意加的。

## 写新任务

照 `services/crontab/reupload_md_cron.go`，它短而完整：

1. `cron.AddFunc("CRON_TZ=Asia/Shanghai ...")`，写明时区；注册失败要记日志并告警。
2. `sync.Mutex` 的 `TryLock` 防止上一轮没跑完又进来，跳过即可。
3. 处理前先占用任务。会被多个消费者抢的，用带旧状态的更新：`UPDATE ... SET status=? WHERE id=? AND status=?`，看影响行数，参考 `ClaimTask`、`StartTaskExecution`。
4. 失败要写回失败状态和原因，不能停在"处理中"。
5. 耗时长的外部调用拆成"投递 + 轮询/回调"，不同步等结果。
6. 在 `main.go` 注册；需要手动触发的加一个调试接口，会投递任务的最好有 dry run。

- 状态用常量，不写数字。
- 裸 `go func` 要自己 recover：这里一个 panic 会带走整个进程和所有定时任务。
- `ENV=local` 时定时任务不启动，本地只能靠接口手动触发。没真正跑过调度就说没跑过。

## 和 PC 不同的地方

- `BindAndValid` 不做时区转换，也没有第三个参数。
- `utils.GetLinkTime(start, end, dateType)` 不带 `c`，只返回一组时间。
- 没有 `sql_safe.go`、`QueryBuilder`。排序和列名用白名单。
- 这里会真的写库（任务状态、报告）。代码可以写，**AI 自己不直接执行写操作**，也不擅自调用会投递任务的接口。
