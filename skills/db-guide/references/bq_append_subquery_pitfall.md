# database.Append 空 Slice 陷阱

> 📌 **[SUB-SKILL LOADED: bq_append_subquery_pitfall]** - 已加载 Append 空 slice 陷阱

## ⚠️ `database.Append` 对空 slice 会插入空字符串

**`database.Append` 对空 slice 会静默插入一个空字符串 `""`，导致 SQL 参数偏移。**

### 原因

`database.Append` 的实现（`pkg/database/database.go`）中：

```go
case reflect.Slice:
    s := reflect.ValueOf(v)
    // 当切片为空时，为了防止跟占位符数量不一致，使用空字符串填充
    if s.Len() == 0 {
        args = append(args, "")  // ← 空 slice 会插入一个 ""！
        continue
    }
```

这个设计初衷是：**当 `[]string{}` 对应一个 `IN (?)` 占位符时**，用 `""` 填充避免参数数量不一致。

但在**子查询参数拼接**场景下，如果子查询本身不含 `?`（所有条件都是可选的且均为空），空的 `subQueryParams` 传给 `Append` 会**多出一个意外的 `""` 参数**，导致后续 `LIMIT ?` / `OFFSET ?` 等占位符错位。

### 错误示例

```go
// ❌ 危险：当 gameIds 为空时，subQueryParams 是空 slice []interface{}{}
// database.Append 会插入一个 ""，导致参数偏移
subQuery, subQueryParams := tables.BuildSomeSubQuery(req.GameIds)
whereCons = append(whereCons, fmt.Sprintf("video_url IN (%s)", subQuery))
whereParams = database.Append(whereParams, subQueryParams)  // 多出一个 "" 参数！
```

### 正确示例

```go
// ✅ 安全：先判断 subQueryParams 是否非空再 append
subQuery, subQueryParams := tables.BuildSomeSubQuery(req.GameIds)
whereCons = append(whereCons, fmt.Sprintf("video_url IN (%s)", subQuery))
if len(subQueryParams) > 0 {
    whereParams = database.Append(whereParams, subQueryParams)
}
```

### 实际报错

参数偏移会导致 BigQuery 报如下错误：
> `LIMIT expects an integer literal or parameter at [N:M], invalidQuery`

本质是 `""` 被分配给了 `LIMIT ?`，BigQuery 无法将空字符串解析为整数。

### 什么时候会触发

当**子查询构建函数**返回的 `subQueryParams` 可能为空时（所有筛选条件都是可选的），必须做非空判断。常见场景：
- `BuildHasVideoTagsSubQuery(gameIds)` — gameIds 为空时无参数
- 其他所有条件均为可选的子查询构建函数

### 通用防御模式

```go
// 通用模式：子查询参数拼接时的防御性写法
subQuery, subQueryParams := tables.BuildXxxSubQuery(req.SomeFilter)
whereCons = append(whereCons, fmt.Sprintf("some_field IN (%s)", subQuery))
if len(subQueryParams) > 0 {
    whereParams = database.Append(whereParams, subQueryParams)
}

// 如果有多个子查询，每个都要独立判断
subQuery2, subQueryParams2 := tables.BuildYyySubQuery(req.AnotherFilter)
whereCons = append(whereCons, fmt.Sprintf("other_field IN (%s)", subQuery2))
if len(subQueryParams2) > 0 {
    whereParams = database.Append(whereParams, subQueryParams2)
}
```

## 记住

- `database.Append` 收到空 slice **会塞一个 `""`**（设计如此，不是 bug）
- 子查询参数拼接前**必须** `len(subQueryParams) > 0` 判断
- 报错关键词：`LIMIT expects an integer literal or parameter`
- 多个子查询每个独立判断，不要写一个 if 包住多个 Append
