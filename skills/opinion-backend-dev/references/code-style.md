# 代码风格

三个项目通用；只适用于 PC 的会注明。

目录：分层 · 命名 · Request/Response · 条件组装 · SQL 函数 · 并发 · 错误与日志 · 注释 · 少写代码

范本：PC 看 `services/ad_creative/`（尤其 `comm_filter.go`），marketing 见 [opinion-marketing-backend/code.md](opinion-marketing-backend/code.md)，cron 见 [opinion-cron/tasks.md](opinion-cron/tasks.md)。下面的例子来自 PC。写之前先看一眼。

## 分层

| 层 | 做 | 不做 |
|---|---|---|
| `controller/` | 绑定校验、调 service、响应 | 业务逻辑、SQL |
| `services/{模块}/` | 业务逻辑、组装条件、组装返回 | `c.JSON`、写完整 SQL |
| `services/tables/` | 写 SQL、执行查询，返回 `[]map[string]string` | 业务判断、组装响应 |

Controller 固定长这样：

```go
func Timeline(c *gin.Context) {
	var (
		appG = app.Gin{C: c}
		req  request.AdCreativeTimelineRequest
	)

	httpCode, errCode := app.BindAndValid(c, &req)
	if errCode != e.SUCCESS {
		appG.Response(httpCode, errCode, nil, nil)
		return
	}

	result, code := ad_creative.Timeline(c, req)
	if code != e.SUCCESS {
		appG.Response(http.StatusInternalServerError, code, nil, nil)
		return
	}
	appG.Response(http.StatusOK, code, result, nil)
}
```

## 命名

文件 `snake_case.go`；导出函数 `PascalCase`；变量 `camelCase`；JSON 字段 `snake_case`。
- 表名常量和真实表名一致：`memes_all = "opinion.memes_all"`，不要写成 `memes = "opinion.memes_all"`。换表就连常量一起改名。
- 同一个概念在三个项目里用同一个名字。
- 能用现有参数表达的，不再造一个（有 `days` 就不要 `active_span`）。

接口路径要符合舆情模块的叫法，和需求对应。函数名、路径、文件名对得上（`/ad_creative/timeline` → `ad_creative.Timeline` → `timeline.go`）。

## Request / Response

**Request**
- 公共筛选单独一个结构体，每个接口嵌入它再加自己的字段。**不要所有接口共用一个大 Request**，不然看不出哪个接口支持哪些参数（趋势图不需要分页和排序）。
- `json` tag 不写 `omitempty`（PC 的参数白名单会误报，其他项目保持一致）；可选写在 `validate:"omitempty,..."`；要区分"没传"和"传了 false"用指针。
- 枚举用 `validate:"oneof=..."`。排序字段加白名单 map，传错返回明确错误，不要悄悄换成默认值。
- 只加真正会用到的参数。没人用的 `group_by` 不要加。
- 筛选默认不区分大小写。

```go
// common/request/ad_creative.go（有删减）
type AdCreativeCommonFilter struct {
	Game // 游戏 ID、类型等，BindAndValid 会读取并改写里面的字段
	StartTime string `json:"start_time" validate:"required" label:"开始时间"`
	EndTime   string `json:"end_time" validate:"required" label:"结束时间"`
}

type AdCreativeTimelineRequest struct {
	AdCreativeCommonFilter
	DateType        string   `json:"date_type" validate:"omitempty,oneof=daily weekly monthly" label:"日期类型"`
	DimensionValues []string `json:"dimension_values" validate:"omitempty,dive,gsv" label:"维度值列表"`
}
```

**Response**
- 数组初始化成 `[]T{}`，不返回 `null`；数字用数字类型。
- 不返回重复字段。同一个值不要同时叫 `category`、`category_level_1`、`category_display_name`。
- 面向中文页面的文字要有对应中文：筛选项 `label` + `label_zh`，正文 `xxx` + `xxx_zh`。
- 一个值带中英文名、又可能有多个时，用对象数组：`[{value, label_en, label_zh}]`，不用两个平行数组或逗号拼接。
- 前端还没切换前，旧字段先保留。
- 字段改名要一路改完：request 枚举 → 默认值 → 排序白名单 → SQL 别名 → response tag → 读 `row["..."]` 的地方 → 文档。

## 条件组装

**一个筛选器只维护一处，一组 `whereCons` + `whereParams` 解决全部条件。** 这是负责人最看重的一点。

```go
// services/ad_creative/comm_filter.go
func GetStatsBaseCons(filter *request.AdCreativeCommonFilter, metric string) ([]string, []interface{}) {
	cons := []string{"game_id = ?", "date >= DATE(?)", "date <= DATE(?)"}
	params := database.Append([]interface{}{}, filter.EditionUnifiedId, filter.StartTime, filter.EndTime)
	if metric != "" {
		cons = append(cons, "metric = ?")
		params = database.Append(params, metric)
	}
	return cons, params
}
```

多值、不区分大小写的标准写法：

```go
if len(req.Topics) > 0 {
	cons = append(cons, fmt.Sprintf("lower(topic) in (%s)", database.CreateQuestionMarks(len(req.Topics))))
	params = database.Append(params, utils.ArrayToLower(req.Topics))
}
```

不要这样：
- 同一个查询拆成 `summaryCons/summaryParams` + `mappingCons/mappingParams` 两套。能 JOIN 完统一 `WHERE` 就统一。
- 能用 `WHERE` 解决的筛选用 `HAVING`。
- 在拼好的 SQL 里拆条件，或写 `WHERE %s%s`。条件在进 SQL 前就处理好。
- `database.Append` 传空切片：它会塞一个 `""`，参数数量就错位了。先判断 `len > 0`。

## SQL 函数

- 每个接口写自己的 SQL，只查自己要的表和字段。取值几乎一样才共用函数。
- 一次查询能拿到就别拆两次，尤其是拆开会让筛选失效的时候。
- 只要选项就 `SELECT DISTINCT`，不要顺手 `COUNT(*)`。
- 参数直接传 `cons, params`，别再包一层只有一种取值的参数。
- 详细规则见 [bigquery.md](bigquery.md)。

## 并发

用 `powerGo.New()` + `gt.Go` + `gt.Wait(c)`（自带 recover）。闭包里写各自的局部变量，`Wait` 后再赋给返回结构。多个闭包不要写同一个 map。
异步任务用 `comm.ContextExtend(c)`，裸 `go func` 必须自己 recover。
一个子查询失败不该拖垮全部时，记录日志后降级，不要静默。

## 错误与日志

- `err` 都要处理。日志 `logging.ErrorF(c, "[函数名] xxx error: %v", err)`，带上排查需要的值。例如参数非法要打印**原来传的值**，不要先被覆盖成空再打印。
- 返回 `pkg/errcode` 里的错误码，不把 SQL 错误直接给前端。
- 不手动调 `StatsLog`。
- 日志只做脱敏（token、密码、手机号），不要为了安全把内容整段去掉，更不能改到返回结果。

## 注释

负责人多次要求删注释。标准：**代码能看懂的不写，只写"为什么"**。

```go
// 好：说明看不出来的原因
// s.FirstSeen 是强制过滤的分区列，可能早于所选周，只能加上界

// 不要：复述代码，或把函数名、字段名翻译成中文
// 循环处理每一行
// GetCampaignPlatforms 查询平台
// CampaignListRequest 活动列表请求参数
// 平台，多选
```

导出函数、结构体、字段也一样：名字能看懂就不写，不用为了"每个导出函数都要有注释"而补。
写完数一遍，每条注释问一句"删掉会让人看错吗"，不会就删。
范本 `services/ad_creative/` 里注释偏多，学它的结构，不学它的注释量。

SQL 字符串里不写注释（会发到数据库，还影响缓存）。新增注释用中文。

## 少写代码

- 能用现有字段判断就不加新参数（例如直接用 `channel_type`，不用再加 `gamestore`）。
- **不往 `app.ini` 加东西。** 那里只放密钥和环境地址，程序逻辑（白名单、阈值、开关）写在代码里。没有新配置项，`setting.go` 也不用动。
- 不硬编码表的配置，例如分区保留天数。
- 不写"以后可能用到"的抽象。
- 不顺手重构、改名、格式化无关代码。发现的问题说出来，由用户决定。
- 要特殊处理的游戏用一个带注释的小 map，不把判断散在各处。
- 编译不过又没人用的死代码，确认没有引用后直接删，不去修。
- 删功能时把关联的参数、字段、SQL 列、测试一起清掉。
