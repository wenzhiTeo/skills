# BigQuery 开发经验

## 1. DATE 列与 datetime 参数兼容性

BQ 表的 `date` 列类型可能是 `DATE`，而前端传入时间参数格式为 `"2026-03-18 00:00:00"`（datetime 字符串）。

```sql
-- ❌ 报错: Invalid date: '2026-03-18 00:00:00'
WHERE date >= ?   -- 传入 "2026-03-18 00:00:00"

-- ✅ 正确: 用 DATE() 包装
WHERE date >= DATE(?)
```

**注意**：并非所有表都需要 `DATE()` 包装。例如 sensortower 等表的 `date` 列可以直接接受 datetime 字符串。需要根据具体表的 DDL 定义决定。

**判断规则**：
- 查看表 DDL，如果 `date` 列类型是 `DATE` → 使用 `DATE(?)`
- 如果 `date` 列类型是 `TIMESTAMP` 或 `DATETIME` → 直接传
- 不确定时，优先使用 `DATE(?)`，更安全

## 2. CTE 模式替代嵌套子查询

复杂聚合场景（如先 SUM 再用窗口函数算百分比），不能直接嵌套——BQ 会报 `"Window function not allowed in context of aggregate function"`。

**使用 CTE 分步处理**：

```sql
WITH channel_stats AS (
    -- Step 1: 分组聚合
    SELECT channel, SUM(value) AS total_value
    FROM table
    WHERE date >= DATE(?) AND date <= DATE(?)
    GROUP BY channel
),
with_total AS (
    -- Step 2: 窗口函数算百分比
    SELECT *,
        total_value / SUM(total_value) OVER() AS percentage
    FROM channel_stats
)
-- Step 3: 最终 SELECT
SELECT * FROM with_total ORDER BY percentage DESC
```

**⚠️ CTE 参数传递注意**：如果 CTE 和主查询都有 `WHERE` 条件使用 `?` 占位符，需要传**两份** params：

```go
// CTE 中用了 2 个 ?，主查询也用了 2 个 ?，共需传 4 个参数
params := database.Append(params, startTime, endTime) // CTE 的
params = database.Append(params, startTime, endTime)  // 主查询的
```

## 3. 指标别名模式（Metric Alias Pattern）

当前端传入的 metric 名称与实际查询的 metric 不同，或同一底层数据需要不同展示形式时：

```go
// 前端传入: metric = "creative_count_stat_by_channel_percent"
// 实际查询: metric = "creative_count_stat"
actualMetric := "creative_count_stat"
if req.Metric == "creative_count_stat_by_channel_percent" {
    actualMetric = "creative_count_stat"
}

// 返回时:
// - value: 百分比（派生值）
// - raw_value: 绝对数量（原始值）
```

**适用场景**：同一底层指标需要不同展示形式（百分比 vs 绝对值、归一化 vs 原始值等）

## 4. 可选字段命名：`raw_value` 模式

当需要返回原始值和派生值时：

```go
type TimelineItem struct {
    Date     string   `json:"date"`
    Value    float64  `json:"value"`              // 主值（如百分比）
    RawValue *float64 `json:"raw_value,omitempty"` // 原始值（如绝对数量），可选
}
```

**命名规范**：
- 避免使用 `count` 作为字段名（SQL 保留字，容易混淆）
- 推荐 `raw_value`（语义清晰：原始值 vs 派生值）
- 使用 `*float64` 指针 + `omitempty`，仅在需要时返回

## 5. 折线图时间范围处理

折线图接口必须使用 `tables.GetTimeOfLineStartTime()` 计算合理的起始时间：

```go
timeOfLineStartTime := tables.GetTimeOfLineStartTime(req.DateType, req.StartTime, req.EndTime)

// 场景 A: 接口只有折线图用途 → 直接修改 req
req.StartTime = timeOfLineStartTime

// 场景 B: 接口同时有非折线图查询 → 创建副本，不要污染原始 req
timelineStartTime := timeOfLineStartTime
// 用 timelineStartTime 构建折线图查询
```

## 6. 简化参数传递

- 避免创建中间日期变量（如 `tlStartDate`, `startDate`），直接使用 `req.StartTime` / `req.EndTime`
- 减少函数签名中的日期参数数量，直接传 req 或使用 req 的字段
- 如果某个参数（如 `aggFunc`）实际只有一种取值（如 `"SUM"`），不要作为参数传递，直接在函数内部硬编码

```go
// ❌ 过度抽象
func GetStats(c *gin.Context, id, startDate, endDate, metric, aggFunc string) {}

// ✅ 简洁
func GetStats(c *gin.Context, req request.StatsRequest) {}
// aggFunc 在函数内部硬编码为 "SUM"
```

## 7. Others 聚合模式（TopN + Others）

当接口返回 TopN 维度分析（饼图、堆叠时间线等），前端需要"其他"项补全完整占比时，使用此模式。

**生效条件**（三重判断）：
1. 请求参数中指定需要 Others（如 `need_others=true`）
2. 未指定具体的维度值列表（用户没有手动筛选维度）
3. TopN 查询有数据

**SQL 模式**：用 `NOT IN` 排除 TopN 维度值，将剩余聚合为 `'Others'`：

```sql
-- <dim_column> 替换为实际的维度列名（如 channel、country、tag 等）
SELECT 'Others' AS <dim_column>, SUM(value) AS total
FROM table
WHERE date >= DATE(?) AND date <= DATE(?)
  AND <dim_column> NOT IN ('val1', 'val2', 'val3')  -- 排除 TopN
GROUP BY 1
```

**Go 代码中用 `CreateQuestionMarks` 动态生成占位符**：

```go
topNValues := []string{"val1", "val2", "val3"}  // TopN 查询得到的维度值列表
placeholders := database.CreateQuestionMarks(len(topNValues))
sql := fmt.Sprintf(`... AND <dim_column> NOT IN (%s)`, placeholders)
params = database.Append(params, topNValues)
```

**并发策略**：TopN 查询与 Others 查询相互独立，可放入 `powerGo` 并行执行。

**降级策略**：Others 查询失败时，**不影响主数据返回**——记录日志后跳过 Others，正常返回 TopN 结果：

```go
gt.Go(func() error {
    var err error
    othersResult, err = queryOthers(c, req, topNValues)
    if err != nil {
        logging.WarnF(c, "[FuncName] queryOthers error (degraded): %v", err)
        // 返回 nil 而非 error，降级不影响主流程
        return nil
    }
    return nil
})
```

**⚠️ 维度值大小写匹配**：当 SQL 中对维度列使用 `lower()` 做筛选时，Go 侧传入的参数也必须统一转小写，否则大小写不匹配导致 `NOT IN` 无法正确排除：

```go
// ❌ 错误: topNValues 是 BQ 返回的原始大小写（如 "YouTube", "TikTok"）
// 但 SQL 用了 lower(channel) NOT IN (?)，参数必须是小写
sql := `... AND lower(channel) NOT IN (%s)`
params = database.Append(params, topNValues)  // 大小写不匹配！

// ✅ 正确: 用 ArrayToLower 统一转小写
topNValuesLower := utils.ArrayToLower(topNValues)
params = database.Append(params, topNValuesLower)
```

**关键原则**：
- **SELECT 保持原样**（前端展示原始大小写）：`SELECT channel AS dimension_value`
- **WHERE 用 `lower()`**（匹配不区分大小写）：`WHERE lower(channel) IN (?)`
- **Go 参数端统一 `utils.ArrayToLower()`**：从 BQ 返回的维度值是原始大小写，后续作为 IN/NOT IN 参数传入时**必须**转小写

## 8. 公共筛选条件抽取模式（CommFilter 模式）

当一个模块有多个接口共享相同的基础 WHERE 条件时，应抽取公共筛选条件函数，避免在每个接口中重复构建条件。

**Step 1: 定义公共嵌入结构体** (`common/request/`)

```go
// common/request/{module}.go
// AdCreativeCommonFilter 广告创意模块公共筛选条件
type AdCreativeCommonFilter struct {
    EditionUnifiedId string `json:"edition_unified_id" validate:"required,gsv" label:"游戏ID"`
    StartTime        string `json:"start_time" validate:"required,datetime=2006-01-02 15:04:05" label:"开始时间"`
    EndTime          string `json:"end_time" validate:"required,datetime=2006-01-02 15:04:05" label:"结束时间"`
}

// 各接口的 Request 嵌入公共结构体
type TimelineRequest struct {
    AdCreativeCommonFilter
    Metric string `json:"metric" validate:"required,gsv" label:"指标"`
    // ... 接口特有字段
}
```

**Step 2: 创建基础条件构建函数** (`services/{module}/comm_filter.go`)

```go
// services/{module}/comm_filter.go

// GetStatsBaseCons 构建基础 WHERE 条件
// 接收 request 结构体（不拆散参数），动态判断可选字段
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

**Step 3: 在各接口中使用**

```go
// 调用方只需一行获取基础条件，再追加接口特有条件
cons, params := GetStatsBaseCons(&req.AdCreativeCommonFilter, req.Metric)

// 追加接口特有条件
if len(req.DimensionValues) > 0 {
    placeholders := database.CreateQuestionMarks(len(req.DimensionValues))
    cons = append(cons, fmt.Sprintf("lower(dimension_value) IN (%s)", placeholders))
    params = database.Append(params, utils.ArrayToLower(req.DimensionValues))
}
```

**适用场景**：模块内 3 个以上接口共享相同的基础筛选条件（如 game_id + date range + metric）。参考 `services/ad_creative/comm_filter.go` 和 `services/news_negative/bq_comm_filter_news.go`。

## 9. CTE 丢失防模式（CTE Loss Anti-Pattern）⚠️ 高频严重 Bug

> 这是项目中**最高频的 FATAL Bug**，已导致 5+ 次生产 403 Access Denied。新建/修改涉及 `mentioned_platform`、`valid_accounts`、`matched_topics_comment_uin` 等筛选的接口时**必须**遵守。

### 问题

公共筛选条件构建器 `GetCommFilterQueryBuilder` 返回完整的 `*QueryBuilder`（含 `WhereClauses`、`WhereArgs`、`CTEs`）。但有两个便捷函数只提取 WHERE 部分、**丢弃 CTEs**：

| 丢弃 CTE 的函数 | 返回值 | 风险 |
|----------------|--------|------|
| `GetCommFilterSqlParams` | `whereClauses, whereArgs`（丢弃 `qb.CTEs`） | WHERE 引用 CTE 名但定义不在 SQL 中 |
| `GetTopicAndKeywordIsolateParams` | `whereClauses, whereArgs`（丢弃 `qb.CTEs`） | 同上 |

### 症状

BigQuery 报 **403 Access Denied: Table `<cte_name>`**，把 CTE 名（`valid_accounts` / `mentioned_platform_filter` / `matched_topics_comment_uin`）当物理表查询。

### 正确模式

```go
// ❌ 错误：丢弃 CTEs
whereCons, whereArgs := services.GetCommFilterSqlParams(c, req)
results, err := tables.GetXxxByFilterConBQ(c, whereCons, whereArgs, ...)  // CTE 丢失

// ✅ 正确：获取完整 QB（含 CTEs）
qb, err := services.GetCommFilterQueryBuilder(c, req)
// BQ 路径：用 WithBuilder / WithCTEs 变体传入完整 QB
results, err := tables.GetXxxByFilterConBQWithBuilder(c, qb, ...)
// 非 BQ 路径（ClickHouse）：fallback 到旧函数（CH 不需要 CTE）
results, err := tables.GetXxxByFilterCon(c, qb.WhereClauses, qb.WhereArgs, ...)
```

### 需要额外 WHERE 条件时

用 `qb.Clone()` + `qb.AddWhere()`，**禁止**直接改原始 QB（会影响其他并发调用方）：

```go
// ✅ 克隆后添加 topic 筛选
topicQB := qb.Clone()
topicQB.AddWhere("EXISTS (SELECT 1 FROM UNNEST(topics) t WHERE lower(t) IN (?))", topicLower)
```

### 已修复的文件（参考实现）

| 文件 | 修复点数 |
|------|---------|
| `services/summary/topic_list.go` | 2 处 |
| `services/summary/topic_timeline.go` | 7 处 |
| `services/feeds/keyword.go` | isHome 路径 |
| `services/opinion_stats/rising_topic.go` | 1 处 |
| `services/keywordAnalysis/topic_analysis_topics_timeline.go` | 5 处 |

### 关键原则

- **BQ 路径必须传完整 QB**：用 `WithBuilder` / `WithCTEs` 变体，让 `qb.CTEs` 进入最终 SQL
- **非 BQ 路径可 fallback**：ClickHouse 不用 CTE，传 `qb.WhereClauses/WhereArgs` 给旧函数即可
- **WHERE 归一化系统**：`lower(topic) in(...)` 等条件会自动转为 `EXISTS(UNNEST(topics))` 形式，无需手动处理
- **新建 table 层函数时**：优先设计接收 `*QueryBuilder` 的 `WithBuilder`/`WithCTEs` 变体，而非拆散传 `whereCons/whereArgs`

## 10. `lower(topic)` 全局替换陷阱

`services/tables/bq_comm.go` 的 `BigQueryPerfectSql` 会全局替换 `lower(topic)`：

```go
strings.Replace(sql, "lower(topic)", "lower((SELECT topic FROM UNNEST(topics) topic LIMIT 1))", -1)
```

### 问题

当 `topic` 在 `subGroupBys` 中时（如 `subTopicsGroupByField=["comment_uin","topic"]`），内层子查询已通过 `LEFT JOIN UNNEST(topics) as topic` 提供 `topic` 列。全局替换会导致：
1. `WHERE lower(topic) in(...)` 被替换为过滤 topics 数组第一个 topic → 同一评论所有 unnested 行同时通过过滤
2. 外层 `GROUP BY` 按 topics 数组第一个 topic 分组 → 评论被重复计数

### 判断规则

- **`topic` 在 `subGroupBys` 中**：跳过 `lower(topic)` 替换，内层子查询的 `topic` 列直接可用
- **`topic` 不在 `subGroupBys` 中**（如 timeline 用默认 `["comment_uin"]`）：保持原有替换行为

### 影响范围

所有传 `subTopicsGroupByField` 给 `BigQueryPerfectSql` 的调用方：`GetTopicsMetricsListByFilterConBQWithCTEs`、`GetGameTopicsCountByFilterConBQ`、`GetL1TopicStatusTimeline`、`GetKeywordCountByFilterConPerformanceBQ` 等。

## 11. `brand_health` / `SentimentComputeSource` CTE 字段一致性

当接口需要 `brand_health`（情感健康度）时，`SentimentComputeFormula` 是一个引用 `positive_social`/`negative_social`/`positive_store`/`negative_store`/`w` 字段的计算公式。

### 问题

只在外层 SELECT 添加 `SentimentComputeFormula+" as brand_health"`，但内层 CTE 未添加 `SentimentComputeSource` 常量 → 外层公式引用的字段不存在 → BigQuery **400: Unrecognized name: positive_social**。

### 正确模式

```go
if useCTE {
    // 外层 SELECT 添加计算公式
    selectFields = append(selectFields, SentimentComputeFormula+" as brand_health")
    // ⚠️ 内层 CTE 必须同步添加 SentimentComputeSource（提供公式所需的字段）
    selectSqls = append(selectSqls, SentimentComputeSource...)
}
```

### BatchGame 特殊处理

`buildProjectedSelectFields` 会把 `SentimentComputeFormula+" as brand_health"` 归一化为只取别名 `brand_health`，但 `brand_health` 不是 CTE 列。BatchGame 场景用 `buildBatchOuterSelectFields` 保留完整表达式：

```go
// BatchGame 外层查询：stats 别名正常归一化，outerExprs（brand_health 公式）保留完整
outerFields := buildBatchOuterSelectFields(stats, selectFieldsInCTE)
```

## 12. 多版本商品评分去重（Xbox 等共享评分池场景）

某些平台（如 Xbox）有多个商品版本（标准版/豪华版/终极版）共享同一评分池，`count_by_rating` 完全相同。

### 问题

默认 `GROUP BY` 包含 `app_id`，Go 代码将多行的星级数量直接累加 → **N 倍膨胀**（Xbox = 3 倍）。

### 正确模式

为共享评分池的平台添加专用 case，移除 `app_id` 维度，用 `MAX_BY` 取最新一条记录：

```sql
-- Xbox 专用 case：按 source, area 分组（不含 app_id）
SELECT source, area,
    MAX_BY(count_by_rating, create_time) AS count_by_rating
FROM %s
WHERE ...
GROUP BY source, area
```

### 注意

- **评分（score）不受影响**：评分函数用 `MAX_BY(store_score, create_time)` 只取一条，不累加
- **星级数量（mentions）受影响**：需用上述专用 case 去重
- PlayStation 不受影响（有专用 case 按 `edition_id` 分组）
- ClickHouse 路径不受影响（GROUP BY 本就不含 `app_id`）

涉及函数：`GetStoreLifetimeMentionsByFilterConBQ`、`GetStoreLifetimeMentionsTimelineByFilterConBQ`（`services/tables/bq_store_score.go`）。
