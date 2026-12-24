# 时间（pc / marketing 接口）

cron 的 `BindAndValid` 不改时间，不用读这份。

- 环比用 `utils.GetLinkTime(c, start, end, dateType)`，不自己算。
- 折线图起点用 `tables.GetTimeOfLineStartTime(c, start, end, utils.GetRealDateType(dateType))`，dateType 要先转。整个接口只画折线图，可以直接改 `req.StartTime`；还有别的查询就用副本，否则它们会用错时间。
- `is_today` 由后端按游戏时区判断：用 `utils.IsTodayInGameTz`，不用裸 `time.Now()`。
- 前端"今天"按 UTC+8，0–1 点会回退到昨天。前后端一起看。

## 按天存的表（DATE 列）可能差一天

配了时区的游戏，`BindAndValid` 会把起止时间平移几小时。例如用户选 11-01 00:00，平移后变成 11-01 08:00（或前一天的某个时刻）。再用 `DATE(?)` 去查按天存的表，开始或结束就可能落到相邻的一天，多查或少查一天。没配时区的游戏不受影响，所以本地测试常常发现不了。

写之前先确认**表里的日期按哪个时区算**（UTC+8 还是游戏当地），答案写进方案：

- 按游戏当地日期存：要用用户原来选的日期。两种现成办法，选一种：
  - 查询时用 `utils.GetOriTime(c, req.StartTime)` 还原。
  - 整个接口只查这类表：`app.BindAndValid(c, &req, false)`，不平移。注意只要传了第三个参数就不平移，传 `true` 也一样。
- 按 UTC+8 存：平移后的起止时刻会跨两个日期，边界怎么算问用户，不要自己定。

现有代码没有统一做法，大多直接用平移后的时间（包括 `services/ad_creative/`），所以**这一点不能照抄范本**。确认不了就在汇报里写明"有时区配置的游戏可能差一天，待确认"。不要顺手改旧接口。
