# API 审查子 Skill

> 📌 **[SUB-SKILL LOADED: api_review]** - 已加载 API 层审查规则

## 项目背景
- 框架: Gin v1.9.1
- Controller 路径: `controller/`
- 统一响应: `pkg/app/response.go` (`appG.Response()`)
- 参数校验: `validator` tag + `pkg/app/form.go`
- 错误码: `pkg/errcode/code.go`
- 路由定义: `router/router.go`

## 检查项

### 🔴 Critical

| 检查项 | 错误示例 | 正确示例 |
|--------|---------|---------|
| 时间筛选缺 DateType | `StartTime, EndTime` 无 DateType | 嵌入 `CommonDateTimeFilter`（已含 DateType） |
| 手动计算环比 | `time.AddDate(0,0,-7)` | `utils.GetLinkTime(c, start, end, dateType)` |
| 响应格式不统一 | `c.JSON(200, gin.H{...})` | `appG.Response(200, e.SUCCESS, data, nil)` |

### 🟠 Major

| 检查项 | 说明 |
|--------|------|
| Controller 包含业务逻辑 | 业务逻辑应在 Service 层 |
| 参数缺少 validate 标签 | 安全风险，应添加 `validate:"required"` |
| 未使用 BindAndValid | 校验缺失 |
| 响应返回 UTC0 时间 | 应返回原始时区时间 |
| sort_item 不支持时静默纠正 | 不同数据源支持不同排序字段时，应在查询函数入口**返回明确错误**，不要用 `WarnF` + 强制纠正 |
| 多数据源缺少参数校验 | 当接口根据 `source` 等参数路由到不同表时，应校验该数据源是否支持请求中的 sort_item、filter 等参数组合 |
| **KPI / 排序字段重命名未全链路对齐** | 重命名涉及 6 个层，遗漏任一层都会导致前端"看到字段但没法用"或"传了字段后端 400"。检查清单：① `request` validator `oneof` 枚举；② `service/common.go` 默认值常量（`DefaultSortItem` 等）；③ `services/tables/*.go` 排序白名单 map（key + value + 默认 fallback）；④ SQL 外层 SELECT alias；⑤ `response` struct 字段名 + json tag；⑥ service 层 `row["..."]` map key。前端"传 response 字段名当 sort_item"是项目惯例，必须 4 端命名一致 |

| 可选时间参数缺格式校验 | 字符串型 `start_time` / `end_time` 若直接拼进 `TIMESTAMP(?)`，非法值会变成 BQ 报错 500。需在 request `validate` 或 service 层校验格式；需同时支持多种格式（如 `YYYY-MM-DD` 与 `YYYY-MM-DD HH:MM:SS`）时放 service 层，返回 `e.ERROR_PARAMS_VALID_FAIL` |

### 🟡 Minor

| 检查项 | 说明 |
|--------|------|
| 读接口未使用路由缓存 | 性能优化机会 |
| 分页参数命名不一致 | 统一使用 page/page_size |
| 同模块响应字段命名不一致 | 同一模块内语义相同的字段应统一命名（如环比字段都叫 `link_values`，不要一个叫 `dod` 一个叫 `link_values`）|
| 重命名后注释/文档未同步 | 接口/函数/struct 重命名后，检查注释和文档中的交叉引用是否同步更新（常见遗漏：section 标题、函数头注释、文档里的接口名引用）|
| 单侧缺省时间整段回退 | 只传 `start_time` 或 `end_time` 一端时不应连另一端一起丢弃、整段回退到默认范围，应**逐端兜底**：保留已传值，另一侧用默认起止时间 |
