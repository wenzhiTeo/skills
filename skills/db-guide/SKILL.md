---
name: db-guide
description: Complete database guide - operations, time handling, and best practices
---

# 数据库操作完整指南

本 Skill 整合了数据库操作规范、时区处理、最佳实践，是进行数据库相关开发的完整参考。

根据代码涉及的主题，**读取对应的子 Skill 文件获取详细规则**。

## 子 Skill 触发规则

根据代码特征决定是否需要读取子 skill 文件：

| 子 Skill | 触发条件 | 关键词特征 |
|----------|---------|-----------|
| **bq_table_naming** | 任何 BQ 查询起步 | `BQSelect`, `BQExec`, `BigQueryDB`, `GetBigQueryTablesName`, ARRAY_TO_STRING, 数值字段 service 转换 |
| **bq_groupby_aggregation** | GROUP BY 聚合 / ARRAY 列聚合 | `GROUP BY`, `MAX(`, `SUM(`, `ARRAY_CONCAT_AGG`, `UNNEST`, `ANY_VALUE`（反例）, ARRAY 两层 SELECT |
| **bq_filter_patterns** | 动态字段拼接 / 多选筛选 / ARRAY 筛选 | 白名单 map, 多选筛选器, `EXISTS (SELECT 1 FROM UNNEST(...))`, `"99999"` 全选, `LOWER + ArrayToLower`, 多个 WHERE 构建位置 |
| **bq_append_subquery_pitfall** | `database.Append` + 子查询参数拼接 | `database.Append`, 子查询参数, 空 slice 陷阱, `LIMIT expects an integer literal` 报错 |
| **timezone_guide** | 时区/周期/折线图相关 | `DateType`, `date_type`, `GetLinkTime`, `CheckGroupByTime`, `GetTimeOfLineStartTime`, `GetOriTime`, `GetUtc0Time`, `CommonDateTimeFilter`, 环比, 折线图, 趋势图 |
| **bq_topn_optimization** | BQ Top-N 优化 | `QUALIFY`, `ROW_NUMBER`, Top-N 查询, 每日/每组前 N 条 |
| **bq_topn_with_detail** | BQ 每行要展示 Top N 关联子项 + 详情 | `ARRAY_AGG(STRUCT ORDER BY LIMIT)`, `TO_JSON_STRING`, `json.Number`, 缩略图墙, Top3 素材, 避免 N+1 |
| **bq_link_kpi_patterns** | 带环比 KPI 的接口 | `kpi_previous`, `mat_agg_link`, 环比/DoD SQL 模式选型, list.total 跟 stats 一致性, 环比失败降级 |
| **bq_row_agg_top_feed_pattern** | feeds 表与 hot_clustering_video 行级聚合 + 代表行混合 | `vid_feed_join`, `top_feed STRUCT`, `engagement` 行级 case when 兜底, 代表行字段 vs MAX, comment_time 字符串排序 |

## 子 Skill 文件位置

**Base Directory**: `.cursor/skills/db_guide/`

详细的模式和规范在 `.cursor/skills/db_guide/references/` 目录，需要时用 `read_file` 读取：

```
references/
├── bq_table_naming.md               # 表名规范 + BQSelect 返回类型约束（数值/数组转换链路）
├── bq_groupby_aggregation.md        # GROUP BY 聚合策略 + ARRAY 列两层 SELECT
├── bq_filter_patterns.md            # 动态字段白名单 + 4 种多选筛选模式 + ARRAY OR-EXISTS
├── bq_append_subquery_pitfall.md    # database.Append 空 slice 陷阱（参数偏移）
├── timezone_guide.md                # 时区与周期处理（DateType、时区转换、环比计算、折线图时间范围）
├── bq_topn_optimization.md          # Top-N 优化（QUALIFY 语法、预过滤 vs 动态过滤、数据量阈值）
├── bq_topn_with_detail.md           # 每行 Top-N 带详情（ARRAY_AGG STRUCT + TO_JSON_STRING + Go json.Number）
├── bq_link_kpi_patterns.md          # 环比 KPI（并发 vs 内嵌 CTE 两种模式、list.total 一致性）
└── bq_row_agg_top_feed_pattern.md   # 行级派生 + SUM 聚合 + 代表行 STRUCT 混合模式（engagement / video_cover / comment_time 排序等）
```

**示例**:
- 任何 BQ 查询起步 → `read_file: .cursor/skills/db_guide/references/bq_table_naming.md`
- 涉及 GROUP BY / ARRAY 聚合 → `bq_groupby_aggregation.md`
- 多选筛选 / 动态 ORDER BY → `bq_filter_patterns.md`
- 子查询参数拼接报错 → `bq_append_subquery_pitfall.md`
- `utils.GetLinkTime` / 折线图 → `timezone_guide.md`
- 列表每行 Top N 子项（如缩略图墙）→ `bq_topn_with_detail.md`
- 接口返回 KPI + 环比 → `bq_link_kpi_patterns.md`

---

## 目录

1. [可用数据源](#可用数据源)
2. [查询函数](#查询函数)
3. [MySQL 操作](#mysql-操作)
4. [事务操作](#事务操作)
5. [完整示例](#完整示例)
6. [检查清单](#检查清单)

---

## 可用数据源

| 变量 | 数据源 | 说明 |
|-----|--------|------|
| `database.DatabaseDB` | 主 MySQL | 默认业务数据 |
| `database.ConfigDB` | 配置库 MySQL | 系统配置 |
| `database.BusinessDB` | 业务库 MySQL | 业务数据 |
| `database.SpiderDB` | 爬虫库 MySQL | 爬虫数据 |
| `database.ClickHouseDB` | 通用 ClickHouse | 分析数据 |
| `database.OpinionClickHouseDB` | 舆情 ClickHouse | 舆情分析数据 |
| `database.BigQueryDB` | BigQuery | 大数据分析 |

---

## 查询函数

| 函数 | 签名 | 说明 |
|-----|------|------|
| `Select` | `(c, db, cacheSwitch, cacheTime, sql, args...) ([]map[string]string, error)` | MySQL/ClickHouse 查询 |
| `Exec` | `(c, db, sql, args...) (int64, error)` | MySQL 增删改 |
| `BQSelect` | `(c, db, cacheSwitch, cacheTime, sql, args...) ([]map[string]string, error)` | BigQuery 查询 |
| `BQExec` | `(c, db, sql, args...) (int64, error)` | BigQuery 增删改 |
| `Transaction` | `(c, db, tx, sql, args...) (int64, error)` | 事务内增删改 |
| `TransactionSelect` | `(c, db, tx, cacheSwitch, cacheTime, sql, args...) ([]map[string]string, error)` | 事务内查询 |

---

## MySQL 操作

### 基本查询

```go
import "dashboard-backend/pkg/database"

// 基本查询（无缓存）
sql := "SELECT field1, field2 FROM table WHERE cond = ?"
results, err := database.Select(c, database.DatabaseDB, false, 0, sql, params...)
if err != nil {
    logging.ErrorF(c, "[FunctionName] query error: %v", err)
    return nil, e.ERROR
}

// 启用缓存 10 分钟
results, err := database.Select(c, database.DatabaseDB, true, 10*time.Minute, sql, params...)

// 遍历结果（返回 []map[string]string）
for _, row := range results {
    field1 := row["field1"]
    field2 := row["field2"]
}
```

> **注意**: `Select`/`BQSelect` 返回 `[]map[string]string`，无需 `defer rows.Close()`。

### 增删改

```go
// INSERT - 返回 LastInsertId
insertSql := "INSERT INTO table (field1, field2) VALUES (?, ?)"
lastId, err := database.Exec(c, database.DatabaseDB, insertSql, val1, val2)
if err != nil {
    logging.ErrorF(c, "[FunctionName] insert error: %v", err)
    return nil, e.ERROR
}

// UPDATE - 返回 RowsAffected
updateSql := "UPDATE table SET field1 = ? WHERE id = ?"
affected, err := database.Exec(c, database.DatabaseDB, updateSql, newVal, id)

// DELETE
deleteSql := "DELETE FROM table WHERE id = ?"
affected, err := database.Exec(c, database.DatabaseDB, deleteSql, id)
```

### 批量占位符

```go
// 生成 n 个 ? 占位符: ?,?,?
ids := []int{1, 2, 3}
placeholders := database.CreateQuestionMarks(len(ids))
sql := fmt.Sprintf("SELECT * FROM table WHERE id IN (%s)", placeholders)
// 输出: SELECT * FROM table WHERE id IN (?,?,?)

// 参数追加
args := database.Append([]interface{}{}, ids, otherParam)
results, err := database.Select(c, database.DatabaseDB, false, 0, sql, args...)
```

### 构建 WHERE 条件

```go
// 推荐模式：动态构建条件
whereCons := make([]string, 0)
whereConsParams := make([]interface{}, 0)

// 添加必填条件
whereCons = append(whereCons, "status = ?")
whereConsParams = database.Append(whereConsParams, 1)

// 添加可选条件
if req.GameId != "" {
    whereCons = append(whereCons, "game_id = ?")
    whereConsParams = database.Append(whereConsParams, req.GameId)
}

if len(req.Tags) > 0 {
    placeholders := database.CreateQuestionMarks(len(req.Tags))
    whereCons = append(whereCons, fmt.Sprintf("tag IN (%s)", placeholders))
    whereConsParams = database.Append(whereConsParams, req.Tags)
}

// 构建最终 SQL
whereClause := strings.Join(whereCons, " AND ")
sql := fmt.Sprintf("SELECT * FROM table WHERE %s", whereClause)
results, err := database.Select(c, database.DatabaseDB, false, 0, sql, whereConsParams...)
```

---

## 事务操作

```go
// 开启事务
tx, err := database.DatabaseDB.Begin()
if err != nil {
    logging.ErrorF(c, "begin transaction error: %v", err)
    return nil, e.ERROR
}

// 事务内查询
results, err := database.TransactionSelect(c, database.DatabaseDB, tx, false, 0, selectSql, args...)
if err != nil {
    tx.Rollback()
    return nil, e.ERROR
}

// 事务内增删改
_, err = database.Transaction(c, database.DatabaseDB, tx, insertSql, args...)
if err != nil {
    tx.Rollback()
    logging.ErrorF(c, "transaction insert error: %v", err)
    return nil, e.ERROR
}

// 第二个操作
_, err = database.Transaction(c, database.DatabaseDB, tx, updateSql, args...)
if err != nil {
    tx.Rollback()
    logging.ErrorF(c, "transaction update error: %v", err)
    return nil, e.ERROR
}

// 提交事务
if err := tx.Commit(); err != nil {
    logging.ErrorF(c, "commit transaction error: %v", err)
    return nil, e.ERROR
}
```

---

## 完整示例

### 带环比的趋势接口

```go
func GetVolumeTrend(c *gin.Context, req request.VolumeTrendRequest) (interface{}, int) {
    startTime := time.Now()
    var ret response.VolumeTrendResponse
    
    // 1. 计算环比周期
    oldStartTime, oldEndTime, oldOriStartTime, oldOriEndTime, _ := utils.GetLinkTime(
        c, req.StartTime, req.EndTime, req.DateType,
    )
    
    // 2. 处理折线图时间范围
    dateType := utils.GetRealDateType(req.DateType)
    timeOfLineStartTime, orgTimeOfLineStartTime := tables.GetTimeOfLineStartTime(
        c, req.StartTime, req.EndTime, dateType,
    )
    
    // 3. 创建折线图专用请求副本
    trendReq := req
    trendReq.StartTime = timeOfLineStartTime
    
    // 4. 查询汇总数据（用原始时间范围）
    tableName := tables.GetBigQueryTablesName("marketing_hub_hashtag_trending_tiktok")
    summarySql := fmt.Sprintf(`SELECT COUNT(*) as total FROM %s WHERE time >= ? AND time < ?`, tableName)
    summaryData, err := database.BQSelect(c, database.BigQueryDB, true, 10*time.Minute, 
        summarySql, req.StartTime, req.EndTime)
    if err != nil {
        logging.ErrorF(c, "[GetVolumeTrend] query summary error: %v", err)
        return nil, e.ERROR
    }
    
    // 5. 查询折线图数据（用调整后的时间范围）
    timeField := tables.CheckGroupByTime(c, fmt.Sprintf("DATETIME_TRUNC(time, %s) as date", strings.ToUpper(dateType)))
    trendSql := fmt.Sprintf(`SELECT %s, COUNT(*) as count FROM %s WHERE time >= ? AND time < ? GROUP BY date ORDER BY date`,
        timeField, tableName)
    trendData, err := database.BQSelect(c, database.BigQueryDB, true, 10*time.Minute,
        trendSql, trendReq.StartTime, req.EndTime)
    if err != nil {
        logging.ErrorF(c, "[GetVolumeTrend] query trend error: %v", err)
        return nil, e.ERROR
    }
    
    // 6. 构建响应
    ret.StartTime = utils.GetOriTime(c, req.StartTime)
    ret.EndTime = utils.GetOriTime(c, req.EndTime)
    ret.LinkStartTime = oldOriStartTime
    ret.LinkEndTime = oldOriEndTime
    ret.TimeLineOfStartTime = orgTimeOfLineStartTime
    ret.TimeLineOfEndTime = utils.DateToUTC8(req.EndTime, -utils.SubUtcHour(req.EditionUnifiedId))
    ret.TrendData = trendData
    
    logging.StatsLog(c, "volume/trend", 0, e.SUCCESS, float64(time.Since(startTime).Milliseconds()))
    return ret, e.SUCCESS
}
```

---

## 检查清单

开发数据库相关代码时，对照检查：

### SQL 安全
- [ ] SQL 使用占位符 `?`，无字符串拼接
- [ ] BigQuery 表名使用 `tables.GetBigQueryTablesName()`
- [ ] 批量查询使用 `database.CreateQuestionMarks()`
- [ ] 动态 GROUP BY / ORDER BY 字段使用白名单校验
- [ ] `database.Append` 传入的子查询参数做非空判断（空 slice 会被插入 `""`）
- [ ] **SQL 字符串里不写 `--` 或 `/* */` 注释**，注释上移到 Go 代码层（函数 doc / 常量旁 / fmt.Sprintf 调用前）

### GROUP BY 聚合
- [ ] STRING 列用 `MAX()` 或 `ARRAY_AGG(DISTINCT ... IGNORE NULLS)`，避免 `ANY_VALUE`
- [ ] `ARRAY<STRING>` 列用两层 SELECT（内层 `ARRAY_CONCAT_AGG`，外层 `UNNEST` 去重）
- [ ] 数值 STRING 列用 `SUM(SAFE_CAST(col AS INT64))`

### 多选筛选
- [ ] 空数组或含 "99999" 表示全选（跳过筛选）
- [ ] 大小写不敏感时使用 `LOWER()` + `utils.ArrayToLower()`
- [ ] `ARRAY<STRING>` 列用 `EXISTS(SELECT 1 FROM UNNEST(...))` 匹配
- [ ] ARRAY 字段筛选在所有 WHERE 构建位置（List/Rank/previousDayRank）都已添加

### 错误处理
- [ ] 查询错误都记录了日志（包含 SQL）
- [ ] 事务失败时调用 `tx.Rollback()`

### 时区处理
- [ ] 请求参数包含 `DateType`、`StartTime`、`EndTime`
- [ ] 使用 `utils.GetRealDateType()` 标准化 DateType
- [ ] 环比计算使用 `utils.GetLinkTime()`
- [ ] BigQuery 时间分组使用 `tables.CheckGroupByTime()`

### 折线图
- [ ] 使用 `tables.GetTimeOfLineStartTime()`
- [ ] ⚠️ 时间调整使用副本，不修改原始 req
- [ ] 响应中返回原始时区的时间给前端
