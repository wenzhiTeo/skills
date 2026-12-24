# 并发审查子 Skill

> 📌 **[SUB-SKILL LOADED: concurrency_review]** - 已加载并发审查规则

## 项目背景
- 并发工具: `pkg/powerGo/` (封装的 errgroup，**内置 recover**)
- Context 扩展: `pkg/comm/comm.go` → `comm.ContextExtend(c)` (异步任务使用)
- 日志堆栈: 项目不使用 `logging.GetStack()`；panic recover 只需记录 `[FuncName] panic: %v`

## ⚠️ 项目内置安全并发工具

以下工具**自带 recover**，审查时**不要误判**为缺少 recover：

| 工具 | 位置 | 说明 |
|------|------|------|
| `powerGo.New()` + `gt.Go()` | `pkg/powerGo/powerGo.go` | 内置 recover，panic 时记录到 `panicErrs`，Wait 时统一处理 |
| `comm.ContextExtend(c)` | `pkg/comm/comm.go` | 用于异步任务的 context 传递（保留 traceId、userId 等） |

## 检查项

### 🔴 Critical

| 检查项 | 错误示例 | 正确示例 |
|--------|---------|---------|
| **裸 go func** 无 recover | `go func() { process() }()` | 使用 `powerGo` 或手动添加 recover |
| Goroutine 泄露 | 无超时的阻塞操作 | 使用 `context.WithTimeout` |
| 并发 Map 读写 | `map[string]string` 并发使用 | 使用 `sync.Map` |
| 死锁 | Mutex 嵌套加锁 | 避免嵌套，或使用 RWMutex |

### 🟠 Major

| 检查项 | 说明 |
|--------|------|
| powerGo 未 Wait | `gt.Go()` 后未调用 `gt.Wait(c)` |
| 异步用原始 Context | 应使用 `comm.ContextExtend(c)` 避免请求结束后 Context 取消 |
| 循环变量捕获 | `for _, v := range items { go func() { use(v) }() }` 应 `go func(v T) {...}(v)` |

### 🟡 Minor

| 检查项 | 说明 |
|--------|------|
| 未限制并发数 | 大量 goroutine 可使用 `gt.SetLimit(n)` |
| 未使用 powerGo | 多个独立任务可并行 |
| Channel 未关闭 | 生产者应在完成后 close |

## 代码示例

```go
// ✅ 方案1: 使用 powerGo（推荐，内置 recover）
gt := powerGo.New()
gt.SetLimit(10)  // 可选：限制并发数

gt.Go(func() error {
    // 无需手动 recover，powerGo 已内置
    return doWork1()
})

gt.Go(func() error {
    return doWork2()
})

if err := gt.Wait(c); err != nil {
    logging.ErrorF(c, "[FuncName] concurrent task error: %v", err)
    return nil, e.ERROR
}

// ✅ 方案2: 裸 go func 必须手动添加 recover
go func() {
    defer func() {
        if r := recover(); r != nil {
            logging.ErrorF(c, "[FuncName] panic: %v", r)
        }
    }()
    asyncTask()
}()

// ✅ 异步任务使用 ContextExtend 保留链路信息
asyncCtx := comm.ContextExtend(c)
go func(ctx *gin.Context) {
    defer func() {
        if r := recover(); r != nil {
            logging.ErrorF(ctx, "[AsyncTask] panic: %v", r)
        }
    }()
    doAsyncWork(ctx)
}(asyncCtx)
```
