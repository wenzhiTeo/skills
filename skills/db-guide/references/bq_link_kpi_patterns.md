# BigQuery 环比（DoD/LinkKPI）实现模式

针对"带环比 KPI 的列表/详情接口"的实现选型。配合 `utils.GetLinkTime` 使用。

环比语义通常是：当期 `[startTime, endTime]`，基准期 = 同窗口长度前推一个周期，由 `utils.GetLinkTime(c, start, end, dateType)` 算出 `linkStart / linkEnd`。

---

## 两种实现模式

### 模式 A：Service 层并发（推荐默认）

主查询跑一次当期 SQL，环比查询跑一次基准期 SQL（同一个函数，只是时间窗口不同），**两次 BQ 调用通过 `powerGo.New()` 并发**。

**参考**：`services/ad_creative_multi/overview.go`、`sum.go`、`dimension_summary.go`、`services/gaming_content_trends/creative_trends/detail.go`

```go
gt := powerGo.New()

// 当期
gt.Go(func() error {
    row, err := tables.GetXxxDetail(c, keys, req.StartTime, req.EndTime, ...)
    if err != nil { return err }
    currentRow = row
    return nil
})

// 环比
if hasLink {
    gt.Go(func() error {
        row, err := tables.GetXxxDetail(c, keys, linkStart, linkEnd, ...)
        if err != nil {
            logging.WarnF(c, "[Detail] link query failed, degraded: %v", err)
            return nil  // 环比失败吞掉，主数据已就绪
        }
        linkRow = row
        return nil
    })
}

if werr := gt.Wait(c); werr != nil {
    return nil, e.ERROR
}
```

**优点**：
- ✅ tables 层函数保持单一职责（就是"按时间窗口查 KPI"），不分当期/环比
- ✅ 两次 SQL 并发，实际耗时 ≈ max(当期, 环比) 而不是 sum
- ✅ 环比失败降级清晰（warn log + 留空数据，主查询不受影响）

**适用场景**：
- Detail 接口（单行 KPI）
- 多游戏/多维度的 KPI 汇总（每个维度都要环比）
- 环比对象就是"主查询同一批 keys"在基准期的值

---

### 模式 B：主 SQL 内嵌 kpi_previous CTE（列表 + 分页场景）

主查询一段 SQL 带 `mat_agg_current` + `mat_agg_link` 两个 CTE，以及 `kpi_current` + `kpi_previous` 两个聚合 CTE；主 SELECT 里 INNER JOIN 当期、LEFT JOIN 环比，一段 SQL 拿全。

**参考**：`services/tables/bq_hot_clustering_topic.go` 的 `GetTrendListWithKPI` / `GetTrendTabStats`

```sql
WITH trend_base AS (...),
mat_agg_current AS (
    SELECT video_url, SUM(...) AS impressions
    FROM material
    WHERE last_seen >= TIMESTAMP(?) AND first_seen <= TIMESTAMP(?)  -- 当期
    GROUP BY video_url
),
mat_agg_link AS (
    SELECT video_url, SUM(...) AS impressions
    FROM material
    WHERE last_seen >= TIMESTAMP(?) AND first_seen <= TIMESTAMP(?)  -- 基准期
    GROUP BY video_url
),
kpi_current AS (
    SELECT game_id, topic, SUM(m.impressions) AS impressions
    FROM trend_base tb, UNNEST(tb.url_list) AS u
    INNER JOIN mat_agg_current m ON m.video_url = u
    GROUP BY game_id, topic
),
kpi_previous AS (
    SELECT game_id, topic, SUM(m.impressions) AS impressions
    FROM trend_base tb, UNNEST(tb.url_list) AS u
    INNER JOIN mat_agg_link m ON m.video_url = u
    GROUP BY game_id, topic
)
SELECT tb.*, c.impressions AS current_imp, IFNULL(p.impressions, 0) AS old_imp
FROM trend_base tb
INNER JOIN kpi_current  c USING (game_id, topic)       -- 没当期 KPI 不展示
LEFT  JOIN kpi_previous p USING (game_id, topic)       -- 没基准期 KPI old_imp=0
ORDER BY c.impressions DESC
LIMIT ? OFFSET ?
```

**优点**：
- ✅ 列表 + 排序 + 分页 + 环比**一次 SQL 搞定**，不需要 Go 层并发协调
- ✅ 基于 KPI 的 tab 过滤（如"Rising = 涨幅 ≥ 30%"、"New = 基准期 KPI 缺失"）直接写在 SQL WHERE 里，分页准确
- ✅ BigQuery 优化器**合并两次 mat_agg 的扫描**（实测扫描量不翻倍）

**缺点**：
- ❌ tables 函数签名要多 2 个时间参数（`linkStartTime`, `linkEndTime`）
- ❌ SQL 结构复杂（6 个 CTE），debug 门槛高
- ❌ 环比失败=整段 SQL 失败，无法优雅降级到"只展示当期"（除非分成模式 A）

**适用场景**：
- 列表 + 分页 + 基于环比的 tab 过滤（Hot / Rising / New 这种）
- 同 filter 下的 KPI 统计接口（如 `/tab_stats`）跟列表必须数字一致

---

## 选型决策

| 场景特征 | 推荐模式 |
|---------|---------|
| Detail 单行 | **A（并发）** |
| 列表 + 分页 **+ 基于环比的 tab/条件过滤** | **B（内嵌 CTE）** |
| 列表 + 分页，环比只是附加字段，不影响过滤/排序 | **A（并发）**，主查询出列表后按 key 批量查环比 |
| 多游戏汇总 KPI + 环比 | **A（并发）** |
| 希望环比失败时优雅降级（主数据正常） | **A（并发）** |

---

## 共享语义：list.total 跟 stats 接口的一致性

⚠️ **陷阱**：如果列表接口有 `total` 字段（用于分页），又有 `/stats` 或 `/tab_stats` 这种统计接口，**两个接口的数字必须基于完全相同的 SQL 路径**，否则会出现：
- `total = 100`，但 list 只返回 47 条 trend（INNER JOIN material 把 KPI=0 的 trend 过滤掉了）
- `/tab_stats.hot = 47`，跟 list.total 对不上

### 正确做法：共享同一个 count/stats 函数

```go
// service/list.go
gt.Go(func() error {
    // 不要单独写一个 GetTrendListTotal；直接复用 stats 接口的 hot 数字
    stats, err := tables.GetTrendTabStats(c, where, params, req.StartTime, req.EndTime,
        linkStart, linkEnd, req.Channels)
    if err != nil { return err }
    total = stats.Hot
    return nil
})
gt.Go(func() error {
    rows, err = tables.GetTrendListWithKPI(c, where, params, req.StartTime, req.EndTime,
        linkStart, linkEnd, req.Channels, req.Tab, req.SortItem, req.SortModel,
        req.Page, req.PageSize)
    return err
})
gt.Wait(c)
```

**效果**：
- list.total 和 stats.hot 必然数字一致（走同一段 SQL）
- 同 filter 下两次查询命中 BQ + 路由缓存去重，不浪费资源

### 错误做法（反面示例）

```go
// ❌ 独立 COUNT SQL，容易跟主查询口径漂移
func GetXxxListTotal(where []string, params []interface{}) (int, error) {
    sql := fmt.Sprintf("SELECT COUNT(*) FROM (SELECT ... FROM topic %s GROUP BY ...)", whereClause)
    // 问题：
    // 1. 忘记加 source_type='ua' 这种硬编码过滤
    // 2. 没 INNER JOIN material 过滤掉"没素材的 trend"
    // → total 比主查询 list 数量大，前端分页器翻到后面是空的
}
```

---

## 基准期时间兜底

`utils.GetLinkTime` 可能失败（比如非常规 date_type），service 层要优雅处理：

```go
linkStart, linkEnd, linkTime := "", "", ""
if ls, le, _, _, lerr := utils.GetLinkTime(c, req.StartTime, req.EndTime, linkDateType); lerr == nil {
    linkStart, linkEnd = ls, le
    linkTime = strings.Split(le, " ")[0]   // 响应里给前端展示"对比 2026-04-25"
} else {
    logging.WarnF(c, "[FuncName] GetLinkTime failed, degrade: %v", lerr)
    // linkStart/linkEnd 保持空串 → 传给 SQL 后 mat_agg_link 的
    //   WHERE last_seen >= TIMESTAMP('') 会返回 0 行
    //   → kpi_previous 全空 → LEFT JOIN 后 old_value=0
}
```

**产品语义确认**：环比降级时响应里 `link_time=""` + `old_value=0`，前端不展示环比标识。
