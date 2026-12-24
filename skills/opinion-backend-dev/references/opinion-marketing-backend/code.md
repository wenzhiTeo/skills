# marketing：写代码

市场专区，路由前缀 `api/v1/marketing/`。模块：热点话题/视频（`hotspot/`）、热梗（`memes`）、素材与投放（`gaming_content_trends/`）、游戏事件日历（`event_calendar/`）。

## 和 PC 保持一致

基础代码和 PC 同源。命名、公共函数的用法、权限校验、安全处理都向 PC 靠拢，例如 `pkg/utils/sql_safe.go` 就是照 PC 复刻的，刷新缓存接口的权限也改回和 PC 一样只校验登录。
做之前先问自己：PC 有没有做过？有就照着做，不要另起一套。

## 写新模块看哪里

| 要做的事 | 参考 |
|---|---|
| 一组筛选条件给多个接口共用 | `services/event_calendar/filter.go` 的 `buildEventClusterFilter` |
| 多游戏对比、日均指标 | `services/gaming_content_trends/ad_creative_multi/` |
| SQL 条件函数的单测 | `services/tables/bq_event_cluster_test.go` |

学结构，不学它们的注释量。`GetMemesMainData` 那种一次传好几组 cons/params 的写法是历史包袱，不要模仿。

## 和 PC 不同的地方

- 没有 `QueryBuilder`，也没有 `GetCommFilterQueryBuilder`。条件用 `whereCons` + `whereParams`，需要 CTE 时用 `tables.NewCTEBuilder()`，参数用 `PrependParams` 放到最前面。
- `database.BQSelect` 是普通函数，测试里不能替换。把拼条件的部分拆成纯函数，断言条件、参数，以及 `?` 数量和参数数量一致。
- 没有 `utils.IsTodayInGameTz`。
- `BindAndValid` 同样会按游戏时区改 `StartTime` / `EndTime`，按天存的表可能差一天，见 [../time.md](../time.md)。
- 查询接口统一挂 `routeCache.CacheByRequestBody(10*time.Minute)`。改完没生效，先想到缓存。

## 换表、改字段

- 前端没切换前保留旧字段，新字段加在旁边，提交说明里写清"前端切换后删除"。
- 数据侧缺的字段，产品说先上就先上，不写兜底。
