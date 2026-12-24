# BigQuery 表名规范 + BQSelect 返回类型

> 📌 **[SUB-SKILL LOADED: bq_table_naming]** - 已加载 BQ 表名 + 返回类型规则

## ⚠️ 表名规范（重要！）

**BigQuery 查询必须使用 `tables.GetBigQueryTablesName()` 获取表名，禁止硬编码表名。**

```go
import "dashboard-backend/services/tables"

// ✅ 正确: 使用 GetBigQueryTablesName 获取表名
tableName := tables.GetBigQueryTablesName("marketing_hub_hashtag_trending_tiktok")
sql := fmt.Sprintf(`SELECT field1, field2 FROM %s WHERE cond = ?`, tableName)

// ❌ 错误: 硬编码表名
sql := `SELECT field1, field2 FROM marketing_hub_hashtag_trending_tiktok WHERE cond = ?`

// ❌ 错误: 子查询中硬编码表名
sql := `SELECT * FROM (SELECT * FROM marketing_hub_video WHERE ...) t WHERE ...`
```

### 常用表名

| 参数 | 说明 |
|-----|------|
| `"marketing_hub_hashtag_trending_tiktok"` | TikTok 热点话题表 |
| `"marketing_hub_hashtag_trending_tiktok_gaming"` | TikTok Gaming 热点话题表 |
| `"marketing_hub_hashtag_trending_exolyt"` | Exolyt 热点话题表 |
| `"marketing_hub_hashtag_video"` | 话题视频表 |
| `"marketing_hub_video"` | 视频数据表 |
| `"marketing_hub_hashtag_kol"` | 话题 KOL 表 |
| `"memes"` | 热梗数据表 |
| `"meme_videos"` | 热梗视频表 |
| `"dwd_aix_gd_material"` | 素材明细表（主表） |
| `"dim_aix_gd_games"` | 素材游戏维度表 |
| `"dim_aix_gd_channel"` | 素材渠道维度表 |
| `"dim_aix_market"` | 素材区域-国家维度表 |
| `"aix_gd_video_tags_detail"` | 视频标签明细表（含一/二级标签中英文） |
| `"dim_aix_gd_video_tags_type"` | 视频标签类型维度表（字段: game_id, type, primary_label_en, primary_label, secondary_label_en, secondary_label） |

### 查询示例

```go
tableName := tables.GetBigQueryTablesName("marketing_hub_hashtag_trending_tiktok")
sql := fmt.Sprintf(`SELECT field1, field2 FROM %s WHERE cond = ?`, tableName)

// 基本查询
results, err := database.BQSelect(c, database.BigQueryDB, false, 0, sql, params...)
if err != nil {
    logging.ErrorF(c, "[%s] query error: %v, sql: %s", tableName, err, sql)
    return nil, e.ERROR
}

// 启用缓存 10 分钟
results, err := database.BQSelect(c, database.BigQueryDB, true, 10*time.Minute, sql, params...)
```

### Top-N 查询提示

详细指南：[BigQuery Top-N 优化](./bq_topn_optimization.md)

| 场景 | 推荐方案 |
|------|---------|
| 数据源已预过滤（如 Top 100） | 直接扫描历史 |
| 保留原始数据（如 200 条/天） | QUALIFY 动态过滤（性能可接受） |
| 传统关系型数据库 | 必须预过滤（QUALIFY 性能差 5-20x） |

> QUALIFY 排序字段必须使用白名单校验（不支持占位符），详见 [bq_filter_patterns.md](./bq_filter_patterns.md)。

---

## ⚠️ BQSelect 返回类型约束（重要！）

**`BQSelect` 返回 `[]map[string]string`，所有列值都是 Go `string` 类型。** 这意味着：

- BigQuery 的 `ARRAY<STRING>` 类型无法直接映射为 Go `[]string`，必须在 SQL 层用 `ARRAY_TO_STRING` 转为逗号字符串
- 数值类型（INT64/FLOAT64）也会变为 `string`，需要 Service 层手动解析

**数据转换链路**（以数组字段为例）：

| 层级 | 数据形态 |
|------|---------|
| BigQuery 原始 | `ARRAY<STRING>` → `["US", "JP", "KR"]` |
| SQL 中 `ARRAY_TO_STRING` | `STRING` → `"US,JP,KR"` |
| `BQSelect` 返回 | `map[string]string{"countries": "US,JP,KR"}` |
| Service `utils.SplitToArray` | `[]string{"US", "JP", "KR"}` |
| Response JSON | `"countries": ["US", "JP", "KR"]` |

## 记住

- 永远用 `tables.GetBigQueryTablesName()`，子查询里也不例外
- BQSelect 返回值都是 string，数值/数组都要在 service 层转
- ARRAY<STRING> 必须先 ARRAY_TO_STRING 才能 BQSelect
