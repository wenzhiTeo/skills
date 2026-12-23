# 配置初始化子技能

自动扫描代码库，在 **`.api_doc/`** 目录下生成两个配置文件供文档生成使用：
- `project_config.md` — 项目结构配置
- `doc_template.md` — 文档输出模板（用户可编辑调整最终文档格式）

> 适用于任何后端项目（Go / Node.js / Java / Python），无需手动编写配置。

## ⚡ 前置准备（一次性完成）

**在执行任何扫描步骤之前**，先完成以下准备工作，一次性批量读取所有需要的文件，避免逐个请求：

### 1. 确定项目根目录

搜索以下文件定位根目录：`go.mod` / `package.json` / `pom.xml` / `build.gradle` / `requirements.txt` / `pyproject.toml` / `Cargo.toml`

### 2. 批量读取必要文件

确定根目录后，**并行读取**以下所有文件/目录（不存在的跳过）：

```
必读文件：
├── go.mod / package.json / pom.xml         # 识别语言和框架依赖
├── router/ 或 routes/ 下所有文件             # 路由定义
├── main.go / app.ts / main.py 等入口文件    # 入口和初始化

需要扫描的目录（列出文件列表 + 读取关键文件）：
├── common/request/ 或 dto/ 或 params/       # Request struct/interface
├── common/response/ 或 vo/                  # Response struct/interface
├── controller/ 或 handler/                  # Controller 层
├── service/ 或 services/                    # Service 层
├── pkg/app/ 或 utils/response/              # 响应包装结构
└── **/api_doc/ 或 docs/                     # 已有文档（用于生成模板）
```

### 3. 确认输出

向用户确认将在 `.api_doc/` 目录下生成以下文件：
- `.api_doc/project_config.md`
- `.api_doc/doc_template.md`

> **重要**：上述所有读取操作应在一轮对话中并行完成，不要逐个文件请求。这样后续步骤都是基于已有上下文分析，无需再次读取。

---

## 执行流程

```
前置准备：定位根目录 → 并行批量读取所有必要文件
         ↓
1. 识别语言和框架
         ↓
2. 分析目录结构（从已读取的文件列表中识别）
         ↓
3. 解析路由（前缀、HTTP method、handler 映射）
         ↓
4. 提取响应包装结构
         ↓
5. 发现嵌入 struct 和自定义类型
         ↓
6. 检测已有文档 → 用作 doc_template.md 的基础
         ↓
7. 生成 project_config.md + doc_template.md → 写入 .api_doc/
         ↓
8. 汇报结果，提示用户确认
```

---

## Step 1：识别语言和框架

### Go 项目

从已读取的 `go.mod` 中识别依赖：

| 依赖 | 框架 |
|------|------|
| `github.com/gin-gonic/gin` | Gin |
| `github.com/labstack/echo` | Echo |
| `github.com/gorilla/mux` | Gorilla Mux |
| `github.com/go-chi/chi` | Chi |

### Node.js 项目

从已读取的 `package.json` 的 `dependencies` 中识别：

| 依赖 | 框架 |
|------|------|
| `express` | Express |
| `koa` | Koa |
| `fastify` | Fastify |
| `@nestjs/core` | NestJS |

### 其他语言类似推断。

## Step 2：分析目录结构

从前置准备已读取的文件列表中识别：

| 目标 | 搜索目录名 | Go 项目特化 |
|------|-----------|------------|
| Request 目录 | `request` / `req` / `dto` / `params` | 含 `type Xxx struct` + `json` tag |
| Response 目录 | `response` / `resp` / `vo` | 同上 |
| Router 文件 | `router.go` / `routes.go` / `router.ts` | 含 `r.POST(` / `r.Group(` |
| Controller 目录 | `controller` / `handler` | — |
| Service 目录 | `service` / `services` | — |
| 公共 struct | `comm.go` / `common.go` / `base.go` | 嵌入 struct 定义 |

## Step 3：解析路由

从已读取的路由文件中提取：
- `api_prefix` — 路由分组前缀（如 `r.Group("api/v1/xxx")`）
- `http_method` — 统计最多的 method
- 路由到 handler 的映射表

## Step 4：提取响应包装结构

1. 从已读取的 Controller 文件中找到统一响应调用
2. 从已读取的 pkg/app/ 等文件中找到 Response struct 定义
3. 提取字段结构生成 JSON 示例

## Step 5：发现嵌入 Struct 和自定义类型

### 5.1 嵌入 Struct

从已读取的 Request 文件中提取嵌入（anonymous）字段：
1. 在已读取的公共 struct 文件中找到定义
2. 统计引用次数
3. 生成配置，默认 `action: "expand"`

### 5.2 自定义类型

从已读取的 Request 文件中扫描非基础类型字段：
1. 找到定义，提取字段
2. 生成配置，默认 `action: "expand"`

## Step 6：检测已有文档

从前置准备已搜索到的 `*_api_doc.md` / `docs/*.md` 等文件中：

1. 选最完整的一份作为 `doc_template.md` 的基础
2. 提取文档结构（章节、顺序），将具体数据替换为占位符
3. 如果没找到，使用内置默认模板

## Step 7：生成文件

### 7.1 生成 `.api_doc/project_config.md`

```markdown
# 项目配置 - {project_name}

> 由 api_doc init 自动生成于 {date}，请检查并调整标记 # TODO 的项

## 基础配置

` ``yaml
api_prefix: "{detected}"
request_dir: "{detected}"
response_dir: "{detected}"
router_file: "{detected}"
controller_dir: "{detected}"
service_dir: "{detected}"
doc_output_dir: "api_doc"
http_method: "{detected}"
` ``

## 响应包装结构

` ``json
{detected_wrapper}
` ``

## 嵌入 Struct 处理规则

` ``yaml
embedded_structs:
  - name: "XxxFilter"
    action: "expand"            # expand / link / ignore
    source: "path/to/file.go"
    used_by: 5                  # 被 5 个 Request 引用
    # 如需改为 link：
    # action: "link"
    # link_text: "[XxxFilter](https://wiki.example.com/xxx)"
` ``

## 自定义类型处理规则

` ``yaml
custom_types:
  - name: "RangeFilter"
    action: "expand"
    source: "path/to/file.go"
` ``

## 项目自定义步骤

` ``yaml
custom_steps: []
# 示例：
# - name: "排序字段追踪"
#   trigger: "Request 嵌入了 SortFilter"
#   action: |
#     追踪排序白名单，生成排序字段表格...
` ``

## 额外规则

` ``yaml
extra_rules:
  - "请求示例必须是可执行的 cURL 命令（curl --location + --header + --data），不能只放 JSON 请求体"
  - "返回示例必须是实际执行 cURL 或查询底层数据源得到的真实数据，禁止虚构数值"
  - "无法获取真实返回时，标注 > ⚠️ 待补充真实返回，不得用编造数据冒充真实数据"
  - "时间格式统一使用 Go layout: 2006-01-02 15:04:05"
  - "调用示例中的值应合理可用，不要用占位符"
  - "{{domain}} 在文档中保持双花括号不变"
` ``
```

### 7.2 生成 `.api_doc/doc_template.md`

**如果 Step 6 检测到已有文档**：基于已有文档结构生成（保留风格，数据替换为占位符）。

**如果没有已有文档**：使用以下默认模板：

````markdown
# API 文档模板

> 本文件定义 api_doc 生成文档的格式。修改此文件即可调整所有新生成文档的样式。
> 占位符说明：{xxx} 会被实际数据替换，{{domain}} 保持原样输出。

---

[toc]

### 简要描述

{模块名} - {接口描述}

### 请求URL

- {{domain}}/{api_prefix}/{路由路径}

### 请求方式

- {http_method}

### Header
|参数名|是否必须|类型|说明|
|:---- |:---|:----- |----- |
|Content-Type |是 |string |请求类型：  application/json |

### 请求参数
|参数名|是否必须|类型|说明|
|:---- |:---|:----- |----- |
| {参数行} |
{引用链接行}

{自定义步骤插入的内容}

### 返回参数备注

#### {分组标题}
> {分组说明}

```json
"{field_name}"  // {说明}
```

### 调用示例

#### cURL
```bash
curl --location '{{domain}}/{api_prefix}/{路由路径}' \
--header 'Content-Type: application/json' \
--data '{
    {请求体示例，字段值可用，不用占位符}
}'
```

### 返回示例
```json
{响应体示例 — 必须为实际执行 cURL 得到的真实返回，禁止虚构；无法获取时标注 ⚠️ 待补充}
```
````

## Step 8：汇报结果

```
✅ 已扫描代码库，在 .api_doc/ 下生成：

📄 project_config.md — 项目配置
  - 语言/框架：{language} + {framework}
  - 路由前缀：{api_prefix}
  - Request 目录：{request_dir}（{n} 个 struct）
  - Response 目录：{response_dir}
  - 嵌入 Struct：{n} 个（全部默认 expand）
  - 自定义类型：{n} 个（全部默认 expand）

📄 doc_template.md — 文档模板
  - {基于已有文档 xxx 生成 / 使用默认模板}

⚠️ 请检查：
1. project_config.md 中 embedded_structs 的 action（需要链接的改为 link）
2. 是否需要添加 custom_steps（如排序字段追踪等项目特有逻辑）
3. doc_template.md 的格式是否符合你的需求，可自由编辑
```
