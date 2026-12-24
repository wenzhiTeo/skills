# BigQuery 动态字段白名单 + 多选筛选模式

> 📌 **[SUB-SKILL LOADED: bq_filter_patterns]** - 已加载白名单 + 多选筛选规则

## 动态 GROUP BY / ORDER BY 白名单模式

当 GROUP BY 或 ORDER BY 字段由前端传入时，**必须使用白名单校验**防止 SQL 注入（这些位置不支持 `?` 占位符）：

```go
// ✅ 正确：白名单 map 校验
var groupByWhitelist = map[string]bool{
    "creative_id": true,
    "id":          true,
}

func GetList(c *gin.Context, groupBy string, ...) {
    if !groupByWhitelist[groupBy] {
        return ret, e.INVALID_PARAMS
    }
    sql := fmt.Sprintf(`SELECT %s AS group_key, ... FROM %s GROUP BY %s`,
        groupBy, tableName, groupBy)
}

// ORDER BY 同理
var orderFieldWhitelist = map[string]string{
    "impression_number": "impression_number",
    "first_seen":        "first_seen",
    "last_seen":         "last_seen",
    "like_count":        "like_count",
}

func getOrderField(sortItem string) string {
    if field, ok := orderFieldWhitelist[sortItem]; ok {
        return field
    }
    return "impression_number" // 默认值
}

// ❌ 错误：直接拼接用户输入
sql := fmt.Sprintf(`SELECT ... GROUP BY %s ORDER BY %s`, req.GroupBy, req.SortItem)
```

> **重要**：白名单的 value 应该指向**外层 SELECT 的 alias**（即 BQ 实际能识别的列名），而不是 CTE 内部的 alias。这关系到 KPI 字段重命名时是否会漏改，详见 `code_review/api_review.md` 的"KPI / 排序字段重命名要全链路对齐"。

---

## 多选筛选器（Multi-select Filter）标准模式

项目中多选筛选器的统一约定：**空数组或包含 `"99999"` 表示全选（跳过筛选）**。

```go
// 模式 1：普通 STRING 列多选
if len(req.GameIds) > 0 && !utils.InArray("99999", req.GameIds) {
    placeholders := database.CreateQuestionMarks(len(req.GameIds))
    whereCons = append(whereCons, fmt.Sprintf("game_id IN (%s)", placeholders))
    whereParams = database.Append(whereParams, req.GameIds)
}

// 模式 2：大小写不敏感多选（LOWER + ArrayToLower）
if len(req.Channels) > 0 && !utils.InArray("99999", req.Channels) {
    lowered := utils.ArrayToLower(req.Channels)
    placeholders := database.CreateQuestionMarks(len(lowered))
    whereCons = append(whereCons, fmt.Sprintf("LOWER(channel) IN (%s)", placeholders))
    whereParams = database.Append(whereParams, lowered)
}

// 模式 3：BigQuery ARRAY<STRING> 列多选（EXISTS + UNNEST）
if len(req.Countries) > 0 && !utils.InArray("99999", req.Countries) {
    placeholders := database.CreateQuestionMarks(len(req.Countries))
    whereCons = append(whereCons, fmt.Sprintf(
        "EXISTS (SELECT 1 FROM UNNEST(countries) AS c WHERE LOWER(c) IN (%s))",
        placeholders,
    ))
    whereParams = database.Append(whereParams, utils.ArrayToLower(req.Countries))
}
```

**Request 参数中多选字段的定义**：

```go
// 多选用 []string，validate 用 dive,gsv 校验每个元素
GameIds  []string `json:"game_ids"  validate:"omitempty,dive,gsv" label:"游戏ID"`
Channels []string `json:"channels"  validate:"omitempty,dive,gsv" label:"渠道"`
```

---

## ARRAY 字段精确值匹配（多值 OR）

当 BQ 表有 `ARRAY` 类型字段（如 `order_by_list ARRAY<STRING>`），前端传入多个可选值，需要**精确匹配单值 + 多个条件 OR 连接**时：

```go
// 模式 4：ARRAY 字段精确值匹配（OR 连接，满足任一即可）
// 场景：tiktok_gaming 表的 order_by_list 字段，前端传 crawl_types=["by_views","by_growth"]
// SQL: (EXISTS(SELECT 1 FROM UNNEST(order_by_list) AS ob WHERE ob = ?) OR EXISTS(...))
if len(req.CrawlTypes) > 0 {
    conditions := make([]string, 0, len(req.CrawlTypes))
    for _, ct := range req.CrawlTypes {
        conditions = append(conditions, "EXISTS(SELECT 1 FROM UNNEST(order_by_list) AS ob WHERE ob = ?)")
        params = append(params, strings.ToLower(ct))
    }
    where = append(where, fmt.Sprintf("(%s)", strings.Join(conditions, " OR ")))
}
```

> **与模式 3 的区别**：模式 3 用 `IN (?,?)` 匹配数组中是否包含列表中**任一**元素；模式 4 对每个值生成独立的 `EXISTS`，用 OR 连接，语义相同但适用于需要**逐值精确匹配**的场景（如值不需要 LOWER 处理时更简洁）。

> **⚠️ 注意**：当同一查询有多个 WHERE 构建位置（如 List 条件、Rank 条件、previousDay Rank 条件）时，每个位置都需要独立加上 ARRAY 筛选条件，不能遗漏。

## 记住

- 动态 GROUP BY / ORDER BY 字段：**必须**白名单校验，不可直接拼接
- 多选筛选 4 种模式：普通 IN / LOWER IN / ARRAY UNNEST IN / ARRAY OR-EXISTS
- 空数组 + `"99999"` 都是"全选"语义，要跳过筛选
- 多个 WHERE 构建位置（List / Rank / previousRank）的 ARRAY 筛选要每处都加
