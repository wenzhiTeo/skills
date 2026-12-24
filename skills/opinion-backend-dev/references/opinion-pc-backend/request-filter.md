# PC：请求、筛选、缓存

## 请求在到 controller 前已被改写

`app.BindAndValid`（`pkg/app/form.go`）不只是绑定参数，它还会：

- 按游戏 ID 首字母改 `IdType`（`e` → `edition_id`，`u` → `unified_id`）
- 按游戏时区改 `StartTime` / `EndTime`，写入 `gameUtcHour`
- `real_time/` 路径下用当前时间减 N 小时覆盖 `EndTime`
- 按 `FeedSource` 写入 `selected_table_name`（换表）
- 校验并改写 `OpenId` / `UserId`

之后 `GetCommFilterQueryBuilder` 可能再改一次时间（如视频搜索、按发布周期）。
排查时间、游戏、换表问题，先读 `form.go`。别以为 controller 拿到的就是前端传的。

## 子请求漏传字段（高频）

很多 service 会手动新建一个 `request.CommonFilter{...}` 去调子查询，只抄了部分字段。给 `CommonFilter` 加筛选后，这些地方**不会自动生效，也不报错**，表现是"筛选没反应"或"部分图表对不上"。

`app_ids` 筛选就因此补了 5 次提交。加筛选时：

1. `grep -rn 'CommonFilter{' --include='*.go' services controller` 找手动新建的地方。
2. 找 `cpReq.XXX = req.XXX` 这种逐个赋值的地方（如 `services/store/`）。
3. 看接口的 Request 有没有嵌入 `CommonFilter`。没嵌入的要自己加字段（如 `common/request/compare.go`）。
4. 列一张"接口 → 支持/不支持/原因"的表给用户。

## 多条路径只改一条

同一个接口常有多条查询路径，按参数走不同分支：今日 / 多日、单渠道 / 全部、lifetime、仅日期筛选、单游戏 / 多游戏、下载。改一条之前先列全，改完逐条验证。

## 标签与筛选不同源

页面显示的标签可能是查完后补的，筛选用的是另一张表。例如"官号"标签来自监控配置，官号筛选查的是作者表。所以会出现"显示是官号，筛官号却没有"。
排查"筛选不生效"：分别找到**展示字段**和**筛选条件**的来源，再比对。很多时候是缺数据，不是代码 bug；把要补的数据说清楚即可。
同理，返回里的 `version` 是按时间窗口推算的，不等于评论里的版本号。

## 路由缓存

- `routeCache.CacheByRequestBody` 按请求体 + 路径 + 用户组缓存。改完没生效，可能是旧缓存。
- 前端可用 header `user_cache_expire`（分钟）自定义时长，用独立的 key。
- 只缓存 200 且成功的响应。
- 中间件闭包里的变量被所有请求共用。**每个请求要变的值必须用局部变量**，改闭包捕获的值会影响之后所有请求。
- 不用 Redis `KEYS`（会卡住整库），用 `SCAN`。
