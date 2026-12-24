---
name: api_create
description: Create new API endpoint following project conventions. Trigger on - 创建接口/新增API/新建API/add api/create api/new endpoint
---

# Opinion Marketing Backend API 创建指南

本 Skill 用于在 Opinion Marketing Backend 中创建新的 API 接口，包含完整的代码模板和创建流程。

## ⚠️ 重要：使用前必读

**创建 API 时，必须先读取 `references/` 目录下的代码模板作为参考：**

```
references/
├── controller_template.go.example  # Controller 模板
├── service_template.go.example     # Service 模板（含并发查询示例）
├── request_template.go.example     # Request 参数模板
├── response_template.go.example    # Response 响应模板（含 BQSelect 类型转换）
└── router_template.go.example      # 路由注册示例
```

使用 `read_file` 读取模板后再生成代码，确保风格一致。

## 相关 Skills

| Skill | 说明 | 何时调用 |
|-------|------|---------|
| `db_guide` | 数据库操作完整指南（含时区/环比/SQL规范） | 接口涉及数据库查询、时间筛选、趋势图 |
| `code_review` | 代码审查规则 | 完成开发后自检 |

## 项目背景

- **框架**: Gin v1.9.1 + 原生 database/sql
- **缓存**: go-redis/redis v8
- **日志**: zap + pkg/logging/

> 📖 数据源列表与查询函数详见 `db_guide` Skill（权威来源）

## 核心目录结构

```
controller/{module}/       # API 控制器
services/{module}/         # 业务逻辑层
common/request/            # 请求参数定义
common/response/           # 响应结构定义
router/router.go           # 路由注册
```

## 创建新接口流程

### Step 1: 定义请求参数 (common/request/)

```go
// common/request/{module}.go
package request

// {FunctionName}Request 接口请求参数
type {FunctionName}Request struct {
    CommonDateTimeFilter  // 嵌入公共时间筛选（包含 DateType、StartTime、EndTime）
    CommonPageFilter      // 嵌入公共分页参数（可选，包含 Page、PageSize）

    // 自定义参数
    CustomField string `json:"custom_field" validate:"required,gsv" label:"自定义字段"`
}
```

**常用 validate 标签**:

| 标签 | 说明 | 示例 |
|-----|------|------|
| `required` | 必填 | `validate:"required"` |
| `omitempty` | 可选 | `validate:"omitempty,gsv"` |
| `gsv` | 通用字符串校验(防注入) | `validate:"required,gsv"` |
| `number` | 数字 | `validate:"number"` |
| `datetime` | 日期时间格式 | `validate:"datetime=2006-01-02 15:04:05"` |
| `dive` | 数组元素校验 | `validate:"dive,gsv"` |

**⚠️ 时间相关参数**: 如果接口涉及时间筛选，请参考 `db_guide` Skill 中的时区与周期处理部分。

### Step 2: 创建 Controller (controller/{module}/)

```go
// controller/{module}/{function_name}.go
package {module}

import (
    "dashboard-backend/common/request"
    "dashboard-backend/pkg/app"
    e "dashboard-backend/pkg/errcode"
    "dashboard-backend/services/{module}"
    "net/http"

    "github.com/gin-gonic/gin"
)

func {FunctionName}(c *gin.Context) {
    var (
        appG = app.Gin{C: c}
        req  request.{FunctionName}Request
    )
    
    // 参数绑定与校验
    httpCode, errCode := app.BindAndValid(c, &req)
    if errCode != e.SUCCESS {
        appG.Response(httpCode, errCode, nil, nil)
        return
    }
    
    // 调用 Service
    result, code := {module}.{FunctionName}(c, req)
    if code != e.SUCCESS {
        appG.Response(http.StatusNotExtended, code, result, nil)
        return
    }
    appG.Response(http.StatusOK, code, result, nil)
}
```

### Step 3: 创建 Service (services/{module}/)

```go
// services/{module}/{function_name}.go
package {module}

import (
    "time"
    
    "dashboard-backend/common/request"
    "dashboard-backend/pkg/database"
    e "dashboard-backend/pkg/errcode"
    "dashboard-backend/pkg/logging"
    "dashboard-backend/services"

    "github.com/gin-gonic/gin"
)

func {FunctionName}(c *gin.Context, req request.{FunctionName}Request) (interface{}, int) {
    startTime := time.Now()
    
    // 1. 构建查询条件
    whereCons := make([]string, 0)
    whereConsParams := make([]interface{}, 0)
    
    // 添加条件示例
    whereCons = append(whereCons, "field = ?")
    whereConsParams = database.Append(whereConsParams, req.CustomField)
    
    // 3. 执行查询（详见 db_guide Skill）
    sql := "SELECT field1, field2 FROM table WHERE " + strings.Join(whereCons, " AND ")
    results, err := database.Select(c, database.DatabaseDB, false, 0, sql, whereConsParams...)
    if err != nil {
        logging.ErrorF(c, "[{FunctionName}] query error: %v", err)
        return nil, e.ERROR
    }
    
    // 4. 处理结果
    data := make([]map[string]interface{}, 0)
    for _, row := range results {
        item := map[string]interface{}{
            "field1": row["field1"],
            "field2": row["field2"],
        }
        data = append(data, item)
    }
    
    // 5. 记录统计日志
    logging.StatsLog(c, "{module}/{function_name}", 0, e.SUCCESS, float64(time.Since(startTime).Milliseconds()))
    
    return data, e.SUCCESS
}
```

### Step 4: 注册路由 (router/router.go)

```go
// 在对应模块分组中添加路由

// 无缓存
api.POST("/{module}/{function_name}", {module}.{FunctionName})

// 带 10 分钟接口缓存
api.POST("/{module}/{function_name}", routeCache.CacheByRequestBody(10*time.Minute), {module}.{FunctionName})
```

## 常用错误码 (pkg/errcode/)

| 错误码 | 常量 | 说明 |
|--------|------|------|
| 0 | `e.SUCCESS` | 成功 |
| 400 | `e.INVALID_PARAMS` | 参数错误 |
| 401 | `e.ERROR_AUTH_FAIL` | 认证失败 |
| 500 | `e.ERROR` | 系统错误 |
| 4000 | `e.ERROR_PARAMS_VALID_FAIL` | 参数校验失败 |
| 4001 | `e.ERROR_NO_GAME_PERMISSION` | 无游戏权限 |
| 10001 | `e.ERROR_SYSTEM_EXCEPTION` | 系统异常 |
| 10008 | `e.DB_CONNECTION_TIME_OUT` | 数据库超时 |

## 日志规范

```go
// 调试日志
logging.DebugF(c, "debug message: %v", value)

// 信息日志
logging.InfoF(c, "info message: %v", value)

// 警告日志
logging.WarnF(c, "warn message: %v", value)

// 错误日志
logging.ErrorF(c, "error message: %v", err)

// 统计日志 (API 调用结束时必须记录)
logging.StatsLog(c, "api_name", cache, statusCode, costMs)
```

## 完整示例：带时间筛选的接口

```go
// common/request/example.go
type GetUserStatsRequest struct {
    CommonDateTimeFilter
    UserId string `json:"user_id" validate:"required,gsv" label:"用户ID"`
}

// controller/example/get_user_stats.go
func GetUserStats(c *gin.Context) {
    var (
        appG = app.Gin{C: c}
        req  request.GetUserStatsRequest
    )
    
    httpCode, errCode := app.BindAndValid(c, &req)
    if errCode != e.SUCCESS {
        appG.Response(httpCode, errCode, nil, nil)
        return
    }
    
    result, code := example.GetUserStats(c, req)
    if code != e.SUCCESS {
        appG.Response(http.StatusNotExtended, code, result, nil)
        return
    }
    appG.Response(http.StatusOK, code, result, nil)
}

// services/example/get_user_stats.go
func GetUserStats(c *gin.Context, req request.GetUserStatsRequest) (interface{}, int) {
    startTime := time.Now()
    
    // 构建查询
    sql := "SELECT count(*) as cnt FROM users WHERE user_id = ?"
    results, err := database.Select(c, database.DatabaseDB, false, 0, sql, req.UserId)
    if err != nil {
        logging.ErrorF(c, "[GetUserStats] query error: %v", err)
        return nil, e.ERROR
    }
    
    // 处理结果
    count := 0
    if len(results) > 0 {
        count, _ = strconv.Atoi(results[0]["cnt"])
    }
    
    logging.StatsLog(c, "example/get_user_stats", 0, e.SUCCESS, float64(time.Since(startTime).Milliseconds()))
    
    return map[string]interface{}{"count": count}, e.SUCCESS
}

// router/router.go
api.POST("/example/get_user_stats", example.GetUserStats)
```

## Request 兼容性设计：可选参数 + 值域约束

当**产品决策"某字段本期固定某值"**（例如 `source_type='ua'`），但又希望前端从历史 mock/其他接口抄过来的 body 不要因为多传字段触发 422，用 **`validate:"omitempty,oneof=xxx"`** 的组合拳：

```go
type TrendKey struct {
    GameID     string `json:"game_id" validate:"required"`
    Topic      string `json:"topic" validate:"required"`
    // 本期固定 'ua'：前端可不传 / 传空串 / 传 "ua"，service 层统一按 "ua" 处理；
    // 传其他值（如 "ugc"）会被 validator 挡住。未来放开时把 oneof 扩成 "ua ugc"。
    SourceType string `json:"source_type" validate:"omitempty,oneof=ua"`
}
```

**Service 层用常量填充**：

```go
// services/xxx/xxx.go
const fixedSourceType = "ua"

// 不从 req 取 SourceType；tables 层用硬编码常量
tables.GetTrendDetail(c, req.GameID, req.Topic, fixedSourceType, ...)
```

**SQL 层硬编码字面量**（不走占位符，因为是固定值不是用户输入）：

```sql
WHERE source_type = 'ua' AND game_id IN (?)
       -- 硬编码           -- 占位符给用户输入
```

**要点**：
- ✅ `omitempty,oneof=ua` 让前端"不传/传空/传允许值"都通过校验
- ✅ service 层用常量而不是 `req.X`，避免"字段存在但值不对"的潜在 bug
- ✅ SQL 用字面量而不是 `?`，因为它是后端决策不是用户输入
- ⚠️ 产品放开新值时要 3 处同步改：validate tag、service 常量、SQL 字面量

## 公共工具函数 (pkg/utils/)

开发新接口时，**优先查看 `pkg/utils/util.go` 中已有的工具函数**，避免在 Service 层定义重复的局部函数。

### 数据转换（BQSelect 结果处理）

| 函数 | 签名 | 用途 |
|------|------|------|
| `utils.SplitToArray` | `(s string) []string` | 逗号分隔字符串 → `[]string`，空串返回 `[]string{}`（非 nil） |
| `utils.ParseInt64` | `(s string) int64` | 字符串 → `int64`，失败返回 0 |

> **背景**：`BQSelect` / `Select` 返回 `[]map[string]string`，所有值都是 `string`。
> 数组字段需在 SQL 层用 `ARRAY_TO_STRING` 转为逗号字符串后，Service 层用 `utils.SplitToArray` 拆回 `[]string`。
> 数值字段需用 `utils.ParseInt64` 解析。

### 多选筛选辅助

| 函数 | 签名 | 用途 |
|------|------|------|
| `utils.InArray` | `(val string, arr []string) bool` | 检查值是否在数组中（常用于检测 "99999" 全选标记） |
| `utils.ArrayToLower` | `(arr []string) []string` | 数组元素全部转小写（用于大小写不敏感匹配） |

### 其他常用

| 函数 | 用途 |
|------|------|
| `utils.GetRealDateType(dateType)` | 标准化 DateType（hourly→hour 等） |
| `utils.GetOriTime(c, time)` | 获取原始时区时间 |
| `utils.GetLinkTime(c, start, end, dateType)` | 计算环比周期 |

## 输出要求

创建新接口时，按顺序输出:

1. **请求参数结构体** (common/request/{module}.go)
2. **响应结构体** (common/response/{module}.go)
3. **Controller 代码** (controller/{module}/{function_name}.go)
4. **Service 代码** (services/{module}/{function_name}.go)
5. **路由注册代码** (添加到 router/router.go)

## Service 大文件拆分规范

当 Service 文件超过 ~500 行时，应按数据源/职责拆分为多个文件。同 package 下拆分是**零成本**的（无需改 import，函数/类型自动可见）。

### 拆分结构

```
services/{module}/
├── list.go                      # 入口函数 + 路由逻辑（参数校验、数据源判断、filter 构建）
├── list_common.go               # 公共类型 + 共享工具函数（如 HashtagEntry、getHashtagTopVideoMap）
├── list_source_exolyt.go        # exolyt 数据源：查询函数 + 结果处理
├── list_source_tiktok.go        # tiktok 数据源：查询函数 + 结果处理 + 共享的 prepareHashTagListResults
└── list_source_tiktok_gaming.go # gaming 数据源：查询函数 + 结果处理（含 sort_item 校验）
```

### 拆分原则

| 原则 | 说明 |
|------|------|
| 入口文件只保留路由逻辑 | `list.go` 只包含默认值设置、数据源判断、filter 构建、路由分发 |
| 共享类型放 `_common.go` | 多个数据源都用到的类型（如 `HashtagEntry`）和工具函数 |
| 每个数据源独立一个文件 | 文件名用 `list_source_{source}.go`，包含查询函数和该数据源的结果处理函数 |
| 共享结果处理函数就近放置 | 如 `prepareHashTagListResults` 被 tiktok 和 exolyt 共用，放在 `list_source_tiktok.go` 中 |

### 何时触发拆分

- 文件超过 ~500 行
- 新增数据源/查询路径时
- 同一接口需要根据参数路由到不同表时（参考 `db_guide` 的多数据源路由模式）

## 检查清单

### API 创建专属
- [ ] 文件命名使用 snake_case，函数命名使用 PascalCase
- [ ] 按 request → response → controller → service → router 顺序创建
- [ ] 所有日志必须传入 `*gin.Context`
- [ ] Response 结构体字段类型正确（`[]string` 用于数组，`int64` 用于数值，非全用 `string`）
- [ ] 数据转换优先用 `utils.SplitToArray` / `utils.ParseInt64`，不要定义局部函数

### 跨 Skill 检查（权威来源在对应 Skill）
- [ ] **涉及数据库/时间/环比？** → 对照 `db_guide` Skill 的检查清单
- [ ] **完成后自检** → 使用 `code_review` Skill 做完整审查（涵盖 SQL 安全、错误处理、日志、并发等）
