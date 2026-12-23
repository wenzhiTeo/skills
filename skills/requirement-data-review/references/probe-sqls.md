# 数据健康度探针 SQL 模板

> 这些 SQL 是"查数据本身的健康度"，不是查业务。
> 执行时用 `db-query` skill，命令模板见该 skill。
> 占位符：`{TBL}` = 完整表名 `project.dataset.table`，`{TBL_A}` / `{TBL_B}` = 两张关联表

---

## 0. 拉表 DDL（永远第一步）

```sql
-- BigQuery
SELECT table_name, ddl
FROM `{PROJECT}.{DATASET}.INFORMATION_SCHEMA.TABLES`
WHERE table_name IN ('{TABLE_A}', '{TABLE_B}');

-- MySQL
SHOW CREATE TABLE {DB}.{TABLE};
```

**重点关注**：
- 字段类型（STRING 存 JSON 数组？DATETIME vs TIMESTAMP？）
- 分区键是否匹配查询场景（按月分区但查最近 14 天 = 无剪枝）
- 聚簇键是否覆盖高频 WHERE 条件
- 是否有 description 注释（多数没有 → 字段语义靠猜）

---

## 1. 表概览（基线数据）

```sql
SELECT
  COUNT(*)                                 AS total,
  COUNT(DISTINCT {KEY_FIELD})              AS uniq_key,
  COUNT(DISTINCT {DIM_FIELD})              AS uniq_dim,
  MIN(create_time)                         AS min_ct,
  MAX(create_time)                         AS max_ct,
  MIN(fetch_time)                          AS min_ft,
  MAX(fetch_time)                          AS max_ft
FROM `{TBL}`;
```

**判断**：
- `min_ft ≈ max_ft` 且时间跨度极小 → **全量覆盖快照表**（不保留历史，做不了环比）
- `min_ft` ~ `max_ft` 跨多天 → 增量追加表

---

## 2. 唯一性探针（候选主键是否真唯一）

```sql
-- 单字段
SELECT '{FIELD}_dup' AS k, COUNT(*) AS dup_groups
FROM (
  SELECT {FIELD}, COUNT(*) c FROM `{TBL}` GROUP BY {FIELD} HAVING c > 1
);

-- 联合键
SELECT 'compound_pk_dup' AS k, COUNT(*) AS dup_groups
FROM (
  SELECT {F1}, {F2}, {F3}, COUNT(*) c FROM `{TBL}`
  GROUP BY {F1}, {F2}, {F3} HAVING c > 1
);
```

**输出格式**：
> {FIELD} 不唯一，有 {N} 条重复 → 是脏数据还是业务允许？

---

## 3. 关联性探针（两表 JOIN 命中率）

```sql
WITH t AS (SELECT {KEY} FROM `{TBL_A}`),
     v AS (SELECT {KEY} FROM `{TBL_B}`)
SELECT
  (SELECT COUNT(*) FROM t)                                             AS a_rows,
  (SELECT COUNT(*) FROM v)                                             AS b_rows,
  (SELECT COUNT(*) FROM t INNER JOIN v USING({KEY}))                   AS joined,
  (SELECT COUNT(DISTINCT {KEY}) FROM v
     WHERE {KEY} NOT IN (SELECT {KEY} FROM t))                         AS b_orphan,  -- B 在 A 里找不到
  (SELECT COUNT(DISTINCT {KEY}) FROM t
     WHERE {KEY} NOT IN (SELECT {KEY} FROM v))                         AS a_orphan;  -- A 在 B 里找不到
```

**重点关注**：
- `a_orphan / a_rows` > 50% → A 表大半数据在 B 里找不到（例：80% 的商品没有任何订单）
- 决定前端是否要 `INNER JOIN` 过滤

---

## 4. 完整性探针（关键字段空值/0 值比例）

```sql
SELECT
  COUNT(*) AS total,
  COUNTIF({F1} IS NULL OR {F1} = '')   AS f1_empty,
  COUNTIF({F2} IS NULL OR {F2} = 0)    AS f2_zero,
  COUNTIF({F3} IS NULL OR {F3} = '')   AS f3_empty
FROM `{TBL}`;
```

**告警阈值**：
- 关键展示字段空值 > 30% → UI 兜底策略必须在评估时定下来
- 关键指标字段 0 值 > 50% → **不能直接用**，要找替代数据源

---

## 5. 枚举值探针（distinct 数 + 同义/混排）

```sql
-- distinct 数（看分类粒度是否合理）
SELECT
  COUNT(DISTINCT {ENUM_FIELD})    AS distinct_cnt,
  COUNT(*)                        AS total
FROM `{TBL}`;

-- 实际枚举值（人眼看混乱情况）
SELECT DISTINCT {ENUM_FIELD}, COUNT(*) AS cnt
FROM `{TBL}`
GROUP BY 1 ORDER BY cnt DESC LIMIT 50;

-- 两表口径对比
SELECT 'a_distinct' AS k, COUNT(DISTINCT {ENUM}) FROM `{TBL_A}`
UNION ALL
SELECT 'b_distinct',     COUNT(DISTINCT {ENUM}) FROM `{TBL_B}`;
```

**典型问题模式**：
- 中文-英文拼接列：`家电-厨房小电 (kitchen_appliance)` → 一列塞两套枚举
- 同名异码：同一中文对应多个英文 code
- 同义并存：`数码` vs `数码配件`、`教育` vs `教育/知识`
- 两表 distinct 数不一致 → 字典口径分裂

---

## 6. 国际化探针（字段语言分布）

```sql
SELECT
  COUNTIF(REGEXP_CONTAINS({FIELD}, r'[一-龥]'))      AS has_cn,
  COUNTIF(REGEXP_CONTAINS({FIELD}, r'[A-Za-z]'))     AS has_en,
  COUNTIF(REGEXP_CONTAINS({FIELD}, r'[一-龥]')
      AND REGEXP_CONTAINS({FIELD}, r'[A-Za-z]'))     AS mixed,
  COUNT(*)                                            AS total
FROM `{TBL}`;
```

**注意**：BigQuery 不支持 `\u4e00-\u9fff` 转义，要直接写中文字符 `一-龥`。

**输出**：
- 100% 中文 → 缺英文（海外产品阻塞）
- 100% 英文 → 缺中文
- mixed 大于 0 → 列里中英混拼，需要拆列

---

## 7. 时间语义探针（快照还是增量？）

```sql
SELECT
  DATE(fetch_time)        AS fetch_date,
  COUNT(*)                AS rows,
  MIN(fetch_time)         AS min_ft,
  MAX(fetch_time)         AS max_ft
FROM `{TBL}`
GROUP BY fetch_date
ORDER BY fetch_date DESC LIMIT 30;
```

**判读**：
- 只有 1 行（一个 fetch_date）→ **全量覆盖**，旧数据已被丢弃
- 多行但每行内 `min_ft ≈ max_ft` → 每天定时一次性覆盖
- 时间分布连续 → 增量追加

**衍生影响**：
- 全量覆盖 → 做不了"环比 / 首次出现 / 历史趋势"
- 必须推动上游：加 `fetch_date` 分区留快照、或加 `first_seen_time` 字段

---

## 8. 异常模式探针（克隆行 / 汇总行 / 孤儿行）

> **先说一个前提**：BigQuery / 数仓宽表本来就是"宽存储、读时聚合"的设计哲学，
> **笛卡尔积展开（同一维度组合出现多行）是建模常态，不是异常**。
> 比如 `(product_code × channel)` 每个组合一行、`(date × user × event)` 每个组合一行，
> 都是正常的事实表结构。**不要把"行数是维度乘积"本身当成问题来报**。
>
> 真正需要警觉的是这三种信号：

### 8a. 克隆行（同一业务实体被完全复制 N 行）

现象：按业务实体分组后，**组内多行的大字段完全相同**（如 urls、ctime）。
这说明上游不是按维度展开，而是"复制粘贴"同一份数据 N 次。

```sql
SELECT
  COUNT(*)                                 AS groups,
  COUNTIF(distinct_y = 1 AND row_cnt > 1)  AS groups_cloned,  -- 组内 Y 完全相同且 >1 行
  AVG(row_cnt)                             AS avg_rows,
  MIN(row_cnt) AS min_rows,
  MAX(row_cnt) AS max_rows
FROM (
  SELECT {BUSINESS_KEY}, COUNT(*) row_cnt, COUNT(DISTINCT {LARGE_FIELD}) distinct_y
  FROM `{TBL}` GROUP BY {BUSINESS_KEY}
);
```

**告警**：`groups_cloned / groups` 占比很高 → 上游在冗余存储，建议改数组/STRUCT。

### 8b. 汇总行 / 占位行（每组都多出一条不属于明细的行）

现象：每组恰好多一条"全局"或"兜底"行（如 `product_code='ALL'`、`region='*'`、形态和其他不同的 id）。
这种行混在明细里，聚合查询会导致**翻倍计数**。

```sql
SELECT
  COUNT(DISTINCT {GROUP_KEY})               AS total_groups,
  COUNTIF(has_special)                      AS groups_with_special,
  COUNTIF(special_cnt > 1)                  AS groups_multi_special
FROM (
  SELECT
    {GROUP_KEY},
    COUNTIF({SPECIAL_COND}) > 0 AS has_special,  -- 如 product_code = 'ALL'
    COUNTIF({SPECIAL_COND})     AS special_cnt
  FROM `{TBL}` GROUP BY {GROUP_KEY}
);
```

**告警**：`groups_with_special` 接近或等于 `total_groups` → 每组都多一条，明显是上游生成的汇总行，后端查询要 `WHERE` 排除。

### 8c. 孤儿行 / 失配行（两表关联不上）

已在 `#3 关联性探针`覆盖，核心看 `a_orphan / a_rows`、`b_orphan / b_rows`。

### 何时跑这组探针

默认**不跑**，避免噪音。以下情况才跑：

- 样例数据肉眼看着"有重复感"（大字段内容明显一样）
- 某个组合行数远超合理维度乘积
- 看到 id 形态不一致的行（如其他都是 hash，突然冒出一条全数字 id）
- 表里有明显的"兜底枚举值"（`ALL` / `OTHER` / 全局 code）

---

## 9. 性能探针（针对查询模式 vs 分区/聚簇）

```sql
-- 看分区分布
SELECT
  partition_id,
  total_rows,
  total_logical_bytes
FROM `{PROJECT}.{DATASET}.INFORMATION_SCHEMA.PARTITIONS`
WHERE table_name = '{TABLE}'
ORDER BY partition_id DESC LIMIT 30;
```

**判断**：
- 分区是 MONTH 但需求只查最近 14 天 → 无剪枝，建议改 DAY 分区
- 聚簇键是高基数字段（如 url）但 WHERE 不用它 → 建议改聚簇键

---

## 探针执行 checklist

跑完这一轮，应该能回答：

- [ ] 主键候选是否真唯一？
- [ ] 多表能否关联上？命中率多少？
- [ ] 关键字段空值率？
- [ ] 枚举字典是否干净？
- [ ] 字段语言是否满足产品定位（海外/国内）？
- [ ] 表是快照还是增量？能否做环比？
- [ ] 是否存在"克隆行 / 汇总行"等异常模式？（注意：笛卡尔积本身不是异常）
- [ ] 分区/聚簇是否匹配查询场景？

只要有 ≥3 个 checklist 项异常，就值得发一份正式的疑问清单给数据方。
