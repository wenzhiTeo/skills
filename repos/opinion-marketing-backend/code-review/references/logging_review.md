# 日志审查子 Skill

> 📌 **[SUB-SKILL LOADED: logging_review]** - 已加载日志审查规则

## 项目背景
- 日志包: `pkg/logging/` (基于 zap)
- 日志函数:
  - `logging.DebugF(c, format, args...)`
  - `logging.InfoF(c, format, args...)`
  - `logging.WarnF(c, format, args...)`
  - `logging.ErrorF(c, format, args...)`
- 请求统计: `logging.StatsLog(c, api, cache, status, t)` 记录 API 调用耗时
  - `cache` 参数为 int 类型 (0=无缓存, 1=有缓存)
  - `t` 参数为 float64 类型，单位毫秒
- 堆栈获取: 项目不使用 `logging.GetStack()`；错误日志只需 `[FuncName]` + 关键参数 + `%v` 错误值，**审查时不要要求补堆栈**
- 链路追踪: SkyWalking (通过 Context 传递 traceId)

## 检查项

### 🔴 Critical

| 检查项 | 错误示例 | 正确示例 |
|--------|---------|---------|
| 未传 Context | `logging.InfoF(nil, "msg")` | `logging.InfoF(c, "msg")` |
| 记录敏感信息 | `logging.InfoF(c, "password=%s", pwd)` | 不记录密码/Token/手机号 |
| 业务代码手动调用 StatsLog | `logging.StatsLog(c, "path", 0, e.SUCCESS, elapsed)` | 删除该调用，由 `middleware/log.go` 统一处理。注意同步清理因此产生的未使用变量（如 `startTime`）和未使用 import（如 `"time"`），否则编译失败 |

### 🟠 Major

| 检查项 | 说明 |
|--------|------|
| 日志级别错误 | 错误用 Info，正常用 Error |
| 错误日志缺少上下文 | 必须带 `[FuncName]`、关键参数与 `%v` 错误值；不要要求 `logging.GetStack()` |
| 日志无函数名 | 格式应为 `[FuncName] message` |

### 🟡 Minor

| 检查项 | 说明 |
|--------|------|
| 日志内容过长 | 可能被截断，精简关键信息 |
| Debug 日志过多 | 生产环境影响性能 |
| 日志格式不统一 | 建议统一 `[FuncName] key=value` 格式 |

## 代码示例

```go
// ✅ 正确的日志使用
func GetUserList(c *gin.Context, req request.GetUserListRequest) (interface{}, int) {
    logging.InfoF(c, "[GetUserList] start, userId=%s", req.UserId)
    
    results, err := queryUsers(c, req)
    if err != nil {
        logging.ErrorF(c, "[GetUserList] query error: %v, sql: %s", err, sql)
        return nil, e.ERROR
    }
    
    logging.InfoF(c, "[GetUserList] success, count=%d", len(results))
    
    // 记录 StatsLog
    logging.StatsLog(c, "get_user_list", 0, e.SUCCESS, float64(time.Since(startTime).Milliseconds()))
    return results, e.SUCCESS
}
```
