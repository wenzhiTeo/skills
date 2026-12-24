---
name: api-create
description: Create new API endpoint following project conventions. Trigger on - 创建接口/新增API/新建API/add api/create api/new endpoint
---

# Opinion Backend API 创建指南

## 创建前必读

读取以下模板文件作为代码参考：

- `.codebuddy/skills/api-create/references/request_template.go.example`
- `.codebuddy/skills/api-create/references/response_template.go.example`
- `.codebuddy/skills/api-create/references/controller_template.go.example`
- `.codebuddy/skills/api-create/references/service_template.go.example`
- `.codebuddy/skills/api-create/references/router_template.go.example`

## 核心目录结构

```
controller/{module}/       # API 控制器
services/{module}/         # 业务逻辑层
common/request/            # 请求参数定义
common/response/           # 响应结构定义
router/router.go           # 路由注册
```

## 创建新接口流程

### Step 1: 定义请求/响应参数

- 请求参数定义在 `common/request/{module}.go`，嵌入 `CommonFilter` 获取公共筛选条件
- 响应结构体定义在 `common/response/{module}.go`
- 参考 `.codebuddy/skills/api-create/references/request_template.go.example` 和 `response_template.go.example`

**关键规则**:
- validate 标签: `required` / `omitempty,gsv` / `datetime=2006-01-02 15:04:05` / `dive,gsv`
- 响应数组字段初始化为 `[]T{}`（非 nil），确保 JSON 序列化为 `[]` 而非 `null`
- 可选字段使用指针 + `omitempty`
- JSON tag 使用 snake_case
- 多个 early return 分支必须保持返回结构一致

### Step 2: 创建 Controller (controller/{module}/)

- 参考 `.codebuddy/skills/api-create/references/controller_template.go.example`
- 流程: 参数绑定校验 → 调用 Service → 返回响应
- 使用 `app.BindAndValid(c, &req)` 绑定参数
- 使用 `appG.Response(httpCode, errCode, data, nil)` 返回

### Step 3: 创建 Service (services/{module}/)

- 参考 `.codebuddy/skills/api-create/references/service_template.go.example`
- 流程: 参数校验 → 构建查询条件 → 执行查询 → 处理结果
- 使用 `services.ValidateCommFilter(c, &req.CommonFilter, []string{})` 校验公共筛选
- SQL 必须使用占位符 `?`，禁止字符串拼接
- 使用 `database.Select(c, db, false, 0, sql, params...)` 查询
- 错误使用 `logging.ErrorF(c, ...)` 记录
- `logging.StatsLog()` 已由 middleware 统一处理，禁止手动调用

**并发安全模式（powerGo）**:
- 闭包写局部变量，`gt.Wait(c)` 后单线程赋值给响应结构体

**门控查询模式（Total-first gating）**:
- 先同步查关键指标，为空则提前返回，避免无效并发查询

### Step 4: 注册路由 (router/router.go)

- 参考 `.codebuddy/skills/api-create/references/router_template.go.example`
- 无缓存: `pcApi.POST("/{module}/{function_name}", {module}.{FunctionName})`
- 带缓存: 添加 `routeCache.CacheByRequestBody(10*time.Minute)` 中间件

### Step 5: 注册 BigQuery 表常量（如需要）

- 在 `services/tables/bq_config.go` 的 `BigQueryTables` 中添加新表
- 使用 `tables.GetBigQueryTablesName("key")` 获取完整表名，禁止硬编码

## 常用错误码 (pkg/errcode/)

| 错误码 | 常量 | 说明 |
|--------|------|------|
| 0 | `e.SUCCESS` | 成功 |
| 400 | `e.INVALID_PARAMS` | 参数错误 |
| 500 | `e.ERROR` | 系统错误 |
| 4000 | `e.ERROR_PARAMS_VALID_FAIL` | 参数校验失败 |
| 4001 | `e.ERROR_NO_GAME_PERMISSION` | 无游戏权限 |

## BigQuery 查询

涉及 BigQuery 查询时，参考 `.codebuddy/skills/api-create/references/bq_patterns.md`

## 检查清单

- [ ] 文件命名 snake_case，函数命名 PascalCase
- [ ] 所有日志传入 `*gin.Context`
- [ ] SQL 使用占位符，禁止字符串拼接
- [ ] 错误记录日志并返回合适错误码
- [ ] 禁止手动调用 `logging.StatsLog()`
- [ ] 响应数组字段初始化为 `[]T{}`
- [ ] 涉及数据库/时间/环比 → 参考 `db_guide` Skill
- [ ] 涉及新 BQ 表 → 在 `bq_config.go` 注册常量
- [ ] 涉及 `mentioned_platform`/`valid_accounts`/`matched_topics` 筛选 → 检查 CTE 是否丢失（参考 `bq_patterns.md` §9）
- [ ] 完成后自检 → 参考 `code_review` Skill
