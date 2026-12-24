# 数据库审查子 Skill

> 📌 **[SUB-SKILL LOADED: db_review]** - 已加载数据库审查规则

## 项目背景

> 📖 完整数据源列表、查询函数签名、工具函数说明见 `db_guide` Skill（权威来源）。以下仅列审查时需要识别的关键词。

- 使用原生 `database/sql`（非 GORM）
- 查询函数: `database.Select()` / `database.BQSelect()` → 返回 `[]map[string]string`
- 增删改: `database.Exec()` / `database.Transaction()`
- 工具函数: `database.CreateQuestionMarks()` / `database.Append()` / `utils.SplitToArray()` / `utils.ParseInt64()`

## 检查项

### 🔴 Critical

| 检查项 | 错误示例 | 正确示例 |
|--------|---------|---------|
| SQL 注入 | `"WHERE name='" + name + "'"` | `"WHERE name = ?", name` |
| SQL 注入 | `fmt.Sprintf("name='%s'", name)` | `"name = ?", name` |
| BigQuery 表名硬编码 | `FROM marketing_hub_video` | `FROM %s`, `tables.GetBigQueryTablesName(...)` |
| 事务未回滚 | err 时直接 return | `tx.Rollback()` 后 return |
| rows 未关闭 | 无 `defer rows.Close()` | 查询后立即 `defer rows.Close()` |
| 动态 GROUP BY/ORDER BY 未校验 | `fmt.Sprintf("GROUP BY %s", req.GroupBy)` | 白名单 map 校验后再拼接 |
| UNNEST 内嵌套聚合函数 | `UNNEST(ARRAY_CONCAT_AGG(col))` | 两层 SELECT：内层 `ARRAY_CONCAT_AGG` → 外层 `UNNEST` 去重 |
| **SQL 字符串里写注释** | SQL 里有 `-- engagement = ...` 或 `/* ... */` | 注释上移到 Go 代码层（函数 doc / 常量旁 / fmt.Sprintf 调用前），SQL 字符串保持纯 SQL。原因：注释会跟着 SQL 发到引擎、影响查询缓存命中、易和实际 SQL 脱节 |

### 🟠 Major

| 检查项 | 说明 |
|--------|------|
| DAO 查询新表未确认表结构 | 新增对某张表的查询时，**禁止仅凭已有代码的 JOIN 条件推断字段**，必须通过 `INFORMATION_SCHEMA.COLUMN_FIELD_PATHS` 或 `sql_query` skill 确认实际字段后再写 SQL。典型错误：维度表实际有中文字段 `primary_label`，却因 JOIN 条件只用了 `primary_label_en` 就误写 `primary_label_en AS primary_label` 兜底 |
| 占位符与参数不匹配 | `?` 数量与 args 数量不一致 |
| SELECT * | 应明确字段，避免返回多余数据 |
| 自定义占位符函数 | 应使用 `database.CreateQuestionMarks()` |
| 查询错误未记录日志 | 必须 `logging.ErrorF(c, ...)` |
| 使用 ANY_VALUE 聚合 | 结果不确定，应使用 `MAX()` 替代 |
| Service 层重复定义工具函数 | `splitArrayField` / `parseInt64` 等局部函数应改用 `utils.SplitToArray` / `utils.ParseInt64` |
| Response 字段类型全用 string | 数值应为 `int64`，数组应为 `[]string`，在 Service 层做转换 |
| filter/条件构建函数 unIncludes 传参错误 | 传 `nil` 而非实际的排除列表，导致查询了目标表不存在的字段。检查所有 `CommonFilter` 调用的 `unIncludes` 参数 |
| ARRAY 筛选条件遗漏 | 同一接口有多个 WHERE 构建位置（List/Rank/previousDayRank）时，ARRAY 字段的 EXISTS 条件需在**每个位置**都添加 |
| `database.Append` 传入可能为空的子查询参数 | 当子查询 SQL 不含 `?` 时，空 `subQueryParams` 经 `database.Append` 会插入 `""` 导致参数偏移。应先 `len(subQueryParams) > 0` 判断再 Append |
| 可降级查询开启 BQSelect 缓存 | `BQSelect` 的 defer 在 `cacheSwitch=true` 时即使查询失败也会把空 `results` 按 TTL 写入缓存；用于探测 schema / 可选列的查询应传 `cacheSwitch=false`，否则瞬时故障恢复后最长一个 TTL 内仍读到空数据、掩盖恢复 |

### 🟡 Minor

| 检查项 | 说明 |
|--------|------|
| 循环拼接 WHERE | 应使用 `strings.Join` |
| BigQuery 全表扫描 | 添加分区过滤 |
| ClickHouse 无超时 | 添加 `clickhouse_timeout` |
| 多选筛选未处理全选标记 | 空数组或含 `"99999"` 应跳过筛选 |
| UNNEST 后 LIMIT 再去重 | 数组列 `UNNEST` 后应先 `SELECT DISTINCT` 再 `LIMIT`，避免重复值占用名额、Go 侧去重后有效条数不足 |
