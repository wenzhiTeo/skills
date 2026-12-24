# SQL 规则（三个项目通用）

PC 用到 `QueryBuilder` 时另看 [opinion-pc-backend/query-builder.md](opinion-pc-backend/query-builder.md)。

## 写之前

- 确认表结构、粒度、分区列（要回答的问题见 [workflow.md](workflow.md)"确认数据"）。
- 跑查询前 dry-run 看扫描量，必须带分区条件。
- 表名用 `tables.GetBigQueryTablesName(...)`，新表先注册：PC / marketing 在 `services/tables/bq_config.go`，cron 在 `services/tables/config.go`。test 和 prod 都要对。
- 主数据源是 BigQuery，部分 ClickHouse 分支已不用。改旧分支前先问还要不要管。

## 基本规则

| 规则 | 原因 |
|---|---|
| 值一律用 `?` | 防注入 |
| 列名、排序、分组走白名单 map | 这些没法用 `?` |
| 列出字段，不 `SELECT *` | 按列收费；视图字段变化会出错 |
| 筛选尽量交给 SQL，不在内存里筛 | 以后加条件只加一行 |
| feeds 查询带 `unified_edition_id` 和 `comment_time` | 否则扫全表 |
| 列是 `DATE` 类型用 `DATE(?)` | 前端传 datetime 字符串会报 Invalid date；看 DDL 决定 |
| 用 `lower()` 匹配时，参数也转小写 | `utils.ArrayToLower`；`NOT IN` 漏转会排除不掉 |
| 用 `MAX()`，不用 `ANY_VALUE()` | 结果要稳定 |
| JOIN 条件只写需要的键 | 有过六七个键的 LEFT JOIN，被要求精简 |
| CTE 和主查询都有 `?` 时按出现顺序传参 | 数量或顺序错位会查错数据 |
| `%` 出现在 `fmt.Sprintf` 的 SQL 里写 `%%` | 否则格式化出错 |

## 快照与评分

- 快照表一天/一周一份，跨期不能直接 SUM。
- Xbox 等多个版本共用一个评分池，按 `app_id` 分组会翻 N 倍。用现有的共享评分逻辑（`SetShareScoreXboxFlag`）。
- 商店"评分人数"（商店官方累计）和"评论条数"（抓到的 feeds）是两回事，不能互相对账。
- 商店卡片里 `region=""` 的全部区域合计，和"全球"这一分类不一定是同一口径，先查数据再下结论。

## 排序与 LIMIT

- 子查询里的 `ORDER BY` 没有 `LIMIT` 时不生效。
- 有 `LIMIT` 就必须有确定的 `ORDER BY`，否则结果是随机的一批。
- "取前 N 名"先确认按什么排、候选池从哪来。有时候候选池来自榜单，不是全量。

## 优化

- 目标是**结果完全不变**。说清原理，并用同样参数对比前后结果。
- 够用就停，快一半就很好，不追求极致。
- 先看耗时在哪，再动手。普通视图不会变快；分区、聚簇列用不上时，加条件也快不了。省不了多少、但写法变复杂的，不做。
- 不拆解已经组好的条件去做"谓词下推"，除非收益很大且写法清楚。
- 别为了省一列删掉外层还要用的字段。

## MySQL（配置、任务类表）

- 给用户执行的语句用 MySQL 支持的写法。注意：用 `@变量` 前要先赋值；`UPDATE` 不能在子查询里直接选同一张表。
- 改菜单、页面、组件配置先 `SELECT` 看现状，再给 `UPDATE/INSERT`，`WHERE` 带足够条件避免误改。
