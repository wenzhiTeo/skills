# PC：QueryBuilder 和 feeds 大查询

通用 SQL 规则见 [../bigquery.md](../bigquery.md)。

## CTE 丢失（最常见的线上报错）

现象：`403 Access Denied: Table valid_accounts`，把 CTE 名当成了真表。

原因：`GetCommFilterSqlParams`、`GetTopicAndKeywordIsolateParams` 只返回 WHERE 和参数，把 `qb.CTEs` 丢了。WHERE 里却引用了 `valid_accounts` / `valid_keywords` / `mentioned_platform_filter` / `matched_topics_comment_uin`。

```go
// 对：拿完整 QueryBuilder，传给 *WithBuilder / *WithCTEs 版本
qb, code := services.GetCommFilterQueryBuilder(c, &req.CommonFilter, businessType, unIncludes)
if code != e.SUCCESS {
	return nil, code
}
rows, err := tables.GetXxxBQWithBuilder(c, qb)
```

- 要加条件：`newQB := qb.Clone()` 再 `AddWhere`。直接改会影响同时在用它的其他查询。
- 新写的 tables 函数优先接收 `*QueryBuilder`。
- 换成 `WithBuilder` 版本时**逐项对比旧函数**：字段、GROUP BY、ORDER BY、LIMIT、参数含义。两个名字像的函数，参数意思可能不同。

## CTE 拼进子查询

现象：语法错误，SQL 里出现 `FROM (valid_keywords AS (...) SELECT ...`。

原因：`WITH` 前缀被塞进了子查询。应该把 CTE 放到整条 SQL 最前面，用 `qb.SplitCTEPrefix()` 拆出前缀和主体，再包子查询。

修的时候先问"谁拼出这种 SQL"，修拼接的地方，也检查有没有其他调用方这样拼。

## 外层引用了内层没有的字段

现象：`400 Unrecognized name: xxx`。

常见于为了性能只选少量列的"轻量查询"，而外层筛选还要用被省掉的列：

| 场景 | 内层要补 |
|---|---|
| 外层有 `SentimentComputeFormula ... as brand_health` | `SentimentComputeSource` |
| 网红标签筛选（活跃、潜力、无标签） | `is_active`、`is_potential` 及对应 JOIN |

检查方法：把每个筛选项都打开跑一遍，或写测试断言内层 SQL 含这些列。同一类轻量查询通常不止一个，一次查全。

## topic 重复计数

`BigQueryPerfectSql` 会把 `lower(topic)` 全局替换成"取 topics 数组第一个"。如果 `topic` 已经在 `subGroupBys` 里（内层已 UNNEST），替换后会重复计数。这种情况要跳过替换，参考现有处理。
