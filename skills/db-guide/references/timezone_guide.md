# 时区与周期处理指南

> 📌 **[SUB-SKILL LOADED: timezone_guide]** - 已加载时区与周期处理指南

## DateType（周期粒度）

涉及时间趋势、环比对比的接口，**必须支持 `date_type` 参数**:

| DateType 值 | 说明 | 对应时间截断 |
|-------------|------|-------------|
| `hourly` / `hour` | 按小时 | `DATETIME_TRUNC(comment_time, HOUR)` |
| `daily` / `day` | 按天 | `DATETIME_TRUNC(comment_time, DAY)` |
| `weekly` / `week` | 按周 | `DATETIME_TRUNC(comment_time, WEEK)` |
| `monthly` / `month` | 按月 | `DATETIME_TRUNC(comment_time, MONTH)` |

```go
// 使用 GetRealDateType 标准化输入
dateType := utils.GetRealDateType(req.DateType)
// hourly -> hour, daily -> day, weekly -> week, monthly -> month
```

---

## 请求参数规范

```go
type XXXRequest struct {
    CommonDateTimeFilter  // 嵌入公共时间筛选
    // 游戏版本 ID（用于时区计算）
    EditionUnifiedId string `json:"edition_unified_id" validate:"required,gsv"`
}
```

---

## 时区处理

```go
// 1. 时区偏移在 app.BindAndValid 时自动设置到 Context
//    c.Set("gameUtcHour", subUtcHour)

// 2. 获取时区偏移
subHour, _ := c.Get("gameUtcHour")
if hour, ok := subHour.(int); ok {
    // hour 是相对于 UTC+8 的偏移小时数
}

// 3. 获取原始时区时间（用于响应返回给前端）
oriStartTime := utils.GetOriTime(c, req.StartTime)
oriEndTime := utils.GetOriTime(c, req.EndTime)

// 4. 将原始时间转为 UTC0 时间（用于数据库查询）
utc0Start, utc0End := utils.GetUtc0TimeByOriTime(c, startTime, endTime)
```

---

## 环比周期计算

```go
// 计算环比周期，自动根据 DateType 计算对应的上期时间
oldStartTime, oldEndTime, oldOriStartTime, oldOriEndTime, err := utils.GetLinkTime(
    c, req.StartTime, req.EndTime, req.DateType,
)

// 构建环比查询请求
linkReq := req
linkReq.StartTime = oldStartTime
linkReq.EndTime = oldEndTime
```

> **⚠️ 环比必须用 `GetLinkTime`，不要用 `GetDoDTime`**
> - `GetLinkTime` 支持 UTC 时区调整（`gameUtcHour`），`GetDoDTime` 不支持
> - 两者在 daily/weekly 切天后结果等价，但 monthly 场景 `GetLinkTime` 按月份差回推更准确
> - 新代码统一使用 `GetLinkTime`，旧代码发现 `GetDoDTime` 应迁移

---

## BigQuery 时间分组

```go
// ❌ 错误: 未处理时区
sql := `SELECT DATETIME_TRUNC(comment_time, DAY) as date, COUNT(*) ...`

// ✅ 正确: 使用 checkGroupByTime 处理时区
timeField := tables.CheckGroupByTime(c, "DATETIME_TRUNC(comment_time, DAY) as time")
// 输出: DATETIME_TRUNC((TIMESTAMP_ADD(comment_time, INTERVAL -8 HOUR)), DAY) as time

sql := fmt.Sprintf(`SELECT %s, COUNT(*) FROM %s GROUP BY time`, timeField, tableName)
```

### ⚠️ FeedsToDateBQ 必须走 checkGroupByTime

老 feeds timeline（如 L1 topic 折线）用 `FeedsToDateBQ` 包装 `selectDateFormatStr`。该函数**必须**委托 `checkGroupByTime`；若为空实现，SQL 会直接按东八区 `comment_time` 分桶。

**症状**：`timeline_of_start_time` 正确，但 `timeline[].time` 是 `08:00`/`12:00` 而非游戏本地 `00:00`/`04:00`（UTC-8 游戏）。

**排查**：看 GROUP BY 是否含 `TIMESTAMP_ADD(comment_time, INTERVAL -N HOUR)`；确认 context 有 `gameUtcHour`（`BindAndValid` 设置，`c.Copy()` 会继承）。

---

## 折线图时间范围

### ⚠️ 重要：折线图必须使用 GetTimeOfLineStartTime

时间折线图接口**必须使用 `tables.GetTimeOfLineStartTime()` 计算合理的起始时间**。

| DateType | 默认展示范围 |
|----------|-------------|
| `day` | 最近 14 天 |
| `week` | 最近 28 天（4 周） |
| `month` | 最近 12 个月 |

### 基本用法

```go
import (
    "dashboard-backend/pkg/utils"
    "dashboard-backend/services/tables"
)

// 1. 标准化周期粒度
dateType := utils.GetRealDateType(req.DateType)

// 2. 获取折线图时间范围
timeOfLineStartTime, orgTimeOfLineStartTime := tables.GetTimeOfLineStartTime(
    c, req.StartTime, req.EndTime, dateType,
)

// 3. ⚠️ 重要：创建副本，不要修改原始 req
trendReq := req
trendReq.StartTime = timeOfLineStartTime

// 4. 用副本进行折线图数据查询
trendData, err := queryTrendData(c, trendReq)

// 5. 响应中返回折线图的实际时间范围
ret.TimeLineOfStartTime = orgTimeOfLineStartTime
ret.TimeLineOfEndTime = utils.DateToUTC8(req.EndTime, -utils.SubUtcHour(req.EditionUnifiedId))
```

### ⚠️ 常见错误：修改原始请求

```go
// ❌ 错误：直接修改 req.StartTime 会影响其他查询（饼图、表格等）
req.StartTime = timeOfLineStartTime
summaryData := querySummaryData(c, req)  // 用了错误的时间范围！
trendData := queryTrendData(c, req)

// ✅ 正确：创建副本，只用于折线图查询
trendReq := req
trendReq.StartTime = timeOfLineStartTime
summaryData := querySummaryData(c, req)       // 用原始时间范围
trendData := queryTrendData(c, trendReq)      // 用调整后的时间范围
```

### 什么时候需要使用

| 接口类型 | 是否需要 |
|---------|---------|
| 折线图/趋势图 | ✅ 必须 |
| 堆叠柱状图（按日期） | ✅ 必须 |
| 饼图（占比图） | ❌ 不需要 |
| 数据表格（不含日期分组） | ❌ 不需要 |
| 单值统计（如总量） | ❌ 不需要 |
