# 错误处理审查子 Skill

> 📌 **[SUB-SKILL LOADED: error_review]** - 已加载错误处理审查规则

## 项目背景
- 错误码定义: `pkg/errcode/code.go`
- 常用错误码: `e.SUCCESS`, `e.ERROR`, `e.ERROR_SYSTEM_EXCEPTION`, `e.INVALID_PARAMS`

## 检查项

### 🔴 Critical

| 检查项 | 错误示例 | 正确示例 |
|--------|---------|---------|
| 忽略 error | `file, _ := os.Open(path)` | `file, err := os.Open(path); if err != nil {...}` |
| 忽略 error | `json.Unmarshal(data, &obj)` | `if err := json.Unmarshal(...); err != nil {...}` |
| 业务代码 panic | `panic("empty data")` | `return nil, errors.New("empty data")` |

### 🟠 Major

| 检查项 | 说明 |
|--------|------|
| error 未记录日志 | 必须 `logging.ErrorF(c, "[FuncName] error: %v", err)` |
| 错误信息无上下文 | 应包含函数名、关键参数 |
| 硬编码错误码 | `return nil, 500` 应使用 `e.ERROR` |
| 数据库错误直接返回 | 应返回通用错误码，不暴露 SQL 错误 |
| 降级路径吞掉所有错误 | 可选查询 / schema 兼容降级**只允许针对可识别的预期错误**（如 BQ `Unrecognized name`）；权限、超时、表缺失等其它错误必须返回 `error` 由上层返回通用错误码，禁止一律降级为空结果、把故障伪装成「无数据」 |

### 🟡 Minor

| 检查项 | 说明 |
|--------|------|
| 数据库超时未特殊处理 | 可返回友好提示 |
| 错误信息重复 | 多层嵌套时错误信息冗余 |

## 代码示例

```go
// ✅ 正确的错误处理
results, err := database.Select(c, db, false, 0, sql, args...)
if err != nil {
    logging.ErrorF(c, "[GetUserList] query error: %v, sql: %s", err, sql)
    return nil, e.ERROR_SYSTEM_EXCEPTION
}

if len(results) == 0 {
    logging.WarnF(c, "[GetUserList] no data found for userId=%s", userId)
    return nil, e.ERROR_NOT_FOUND
}
```
