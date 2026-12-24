# BigQuery GROUP BY 聚合策略 + ARRAY 列两层 SELECT

> 📌 **[SUB-SKILL LOADED: bq_groupby_aggregation]** - 已加载 BQ GROUP BY 聚合规则

## BigQuery GROUP BY 聚合策略

对不同列类型，GROUP BY 时的聚合函数选择：

| 列类型 | 聚合方式 | 示例 |
|--------|---------|------|
| 单值 STRING（如 title） | `MAX(col)` | `MAX(title) AS title` |
| 多值 STRING（如 type） | `ARRAY_TO_STRING(ARRAY_AGG(DISTINCT col IGNORE NULLS), ',')` | 去重后逗号拼接 |
| `ARRAY<STRING>`（如 countries） | **两层 SELECT**（见下方） | 内层聚合 + 外层 UNNEST 去重 |
| 数值 STRING（如 like_count） | `SUM(SAFE_CAST(col AS INT64))` | 安全转型后求和 |
| TIMESTAMP（如 first_seen） | `MIN(col)` 或 `MAX(col)` | 取最早/最晚时间 |

> **⚠️ 避免使用 `ANY_VALUE`**：`ANY_VALUE` 随机取值，多行场景下结果不确定，优先用 `MAX` 替代。

---

## ⚠️ BigQuery ARRAY 列聚合（两层 SELECT 模式）

**BigQuery 不允许在 `UNNEST()` 内使用聚合函数**，如 `UNNEST(ARRAY_CONCAT_AGG(col))` 会报错 `invalidQuery`。

对 `ARRAY<STRING>` 类型列做 GROUP BY 聚合时，必须用**两层 SELECT**：

```sql
-- ✅ 正确：两层 SELECT
SELECT
    group_key,
    -- 外层对已聚合的 ARRAY 做 UNNEST 去重转字符串
    ARRAY_TO_STRING(ARRAY(SELECT DISTINCT c FROM UNNEST(countries_arr) AS c WHERE c IS NOT NULL), ',') AS countries,
    ARRAY_TO_STRING(ARRAY(SELECT DISTINCT c FROM UNNEST(category_arr) AS c WHERE c IS NOT NULL), ',') AS category,
    other_field
FROM (
    -- 内层做 GROUP BY 聚合，ARRAY_CONCAT_AGG 保持 ARRAY 类型
    SELECT
        creative_id AS group_key,
        ARRAY_CONCAT_AGG(countries) AS countries_arr,
        ARRAY_CONCAT_AGG(category) AS category_arr,
        MAX(title) AS other_field
    FROM table
    WHERE ...
    GROUP BY creative_id
)
ORDER BY ...
LIMIT ... OFFSET ...

-- ❌ 错误：UNNEST 内嵌套聚合函数（同层不允许）
SELECT
    ARRAY_TO_STRING(
        ARRAY(SELECT DISTINCT c FROM UNNEST(ARRAY_CONCAT_AGG(countries)) AS c),
        ','
    ) AS countries
FROM table
GROUP BY creative_id
-- 报错: Aggregate function ARRAY_CONCAT_AGG not allowed in UNNEST
```

**两层结构说明**：

```
外层 SELECT                          内层子查询 (GROUP BY)
┌─────────────────────────┐         ┌──────────────────────────────┐
│ UNNEST(countries_arr)   │  ←───   │ ARRAY_CONCAT_AGG(countries)  │
│   去重 + ARRAY_TO_STRING │         │   AS countries_arr           │
│                         │         │                              │
│ 其他字段直接透传          │  ←───   │ MAX/SUM/ARRAY_AGG 等聚合      │
│                         │         │                              │
│ ORDER BY / LIMIT / OFFSET│        │ GROUP BY group_key           │
└─────────────────────────┘         └──────────────────────────────┘
```

## 记住

- ❌ ANY_VALUE → ✅ MAX（结果可重现）
- 单值 STRING 用 MAX，数值 STRING 用 SUM(SAFE_CAST(... AS INT64))
- ARRAY<STRING> 必须两层 SELECT：内层 ARRAY_CONCAT_AGG，外层 UNNEST 去重
- UNNEST 内不能套聚合函数，必须分两层
