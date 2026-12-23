---
name: api-doc
description: API 文档生成助手。根据代码自动生成/更新标准格式 API 文档。Trigger on - 生成文档/写文档/api doc/文档生成/generate doc/写个接口文档/补文档/更新文档/update doc/同步文档/检查文档/初始化文档配置/init doc config/扫描项目生成配置/文档初始化
---

# API 文档生成 Skill

根据用户请求，自动调度文档生成、更新或配置初始化。

## 文件结构

```
项目根目录/
├── .api_doc/                     # 项目配置（由 init 子技能自动生成）
│   ├── project_config.md
│   └── doc_template.md
└── services/{module}/api_doc/    # 生成的 API 文档
```

## 意图分发

| 用户意图 | 执行 |
|---------|------|
| 初始化文档配置 | 读 `sub_skills/init.md` |
| 更新/同步文档 | 读 `sub_skills/update.md` |
| 生成文档 | 按下方流程执行 |

生成文档前检查 `.api_doc/project_config.md` 是否存在，不存在则提示用户先初始化。

## 文档生成流程

### Step 1：加载配置

读取 `.api_doc/project_config.md` 和 `.api_doc/doc_template.md`。配置缺失时自动推断（从 router 提取前缀，搜索常见目录名）。模板不存在时使用内置默认模板。

### Step 2：读代码提取信息

| 信息 | 来源 |
|------|------|
| 请求参数 | Request struct（`json` tag → 参数名，`validate:"required"` → 必须，Go 类型 → 文档类型，`label`/注释 → 说明） |
| 路由路径 | Router 文件中 handler 对应的路由注册 |
| 返回结构 | Response struct / Service 返回值 |
| 业务逻辑 | Service 文件 |

嵌入 struct 和自定义类型默认展开所有字段，按 `project_config.md` 中 `embedded_structs` / `custom_types` 配置处理（expand / link / ignore）。

### Step 3：按模板生成文档

按 `doc_template.md`（或内置默认模板）格式填入数据。

#### 3.1 强制规则（不可违反）

1. **请求示例必须是可执行的 cURL 命令**，不能只放 JSON 请求体
   - 使用 `curl --location '{{domain}}/{api_prefix}/{路由路径}'` 格式
   - 必须包含 `--header 'Content-Type: application/json'` 和 `--data '{...}'`
   - `{{domain}}` 保持双花括号不变（文档中是占位符）
   - 请求体字段值必须合理可用，不用 `xxx` / `placeholder` / `your_value` 等占位符
2. **返回示例必须是真实数据，禁止虚构**
   - 必须通过下方「Step 3.2 获取真实返回」实际执行得到
   - 禁止凭空编造数值、字段值、时间戳
   - 如果无法获取真实数据，必须在文档顶部用 `> ⚠️ 待补充：未能获取真实返回，以下为结构示意` 标注，且不得假装是真实数据
3. **接口说明必须写清业务逻辑**：数据源表名、聚合方式、环比规则、特殊处理等；项目里已有写得好的文档就照它的写法
4. 遵守 `project_config.md` 中 `extra_rules`

#### 3.2 获取真实返回（必做）

生成 cURL 后，**必须实际执行以获取真实返回**，按以下优先级尝试：

| 优先级 | 方式 | 说明 |
|--------|------|------|
| 1 | 调用本地/dev server | 若项目有本地运行的服务（如 `localhost:port`），将 `{{domain}}` 替换为实际地址执行 cURL |
| 2 | 查询底层数据源 | 通过项目数据源（MySQL / ClickHouse / BigQuery，可用 `db-query` skill）查询真实样本数据，按 Response 结构组装 |
| 3 | 标注待补充 | 若以上都不可用，在返回示例前标注 `> ⚠️ 待补充真实返回`，保留结构但不用编造的数值填充 |

**执行 cURL 时**：
- 将 `{{domain}}` 替换为真实可访问的服务地址
- 鉴权参数（JWT Token 等）从项目配置或环境变量获取，不要写死在文档中
- 拿到真实返回后，整段粘贴到「返回示例」，保留原始数值
- 返回里有手机号、邮箱、token 等个人或敏感数据时先脱敏再写进文档
- 只执行查询类接口；会写数据的接口（新增、修改、删除、发送）先问用户
- 如果返回过大，可截断中间重复项，但必须用 `... // 省略 N 项` 标注

**输出位置**：`{service_dir}/{module_path}/{doc_output_dir}/{接口名}.md`

## 内置默认模板

````markdown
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
#### {分组}
> {说明}
```json
"{field}"  // {说明}
```

### 请求示例

#### cURL
```bash
curl --location '{{domain}}/{api_prefix}/{路由路径}' \
--header 'Content-Type: application/json' \
--data '{
    {合理的请求体，字段值可用，不用占位符}
}'
```

### 返回示例
```json
{response_wrapper 包裹的真实数据 — 必须为实际执行 cURL 得到的返回，禁止虚构}
```
````

## 输出前自检清单

生成文档后、写入文件前，**必须逐项确认**，全部通过才可输出：

| # | 检查项 | 通过条件 |
|---|--------|----------|
| 1 | 请求示例是 cURL | 存在 `curl --location` 命令，含 `--header` 和 `--data`，非纯 JSON |
| 2 | cURL 可执行 | `{{domain}}` 替换为真实地址后可直接运行，字段值无占位符 |
| 3 | 返回示例是真实数据 | 通过实际执行 cURL 或查询数据源获得，非凭空编造 |
| 4 | 虚构标注 | 若无法获取真实数据，已标注 `> ⚠️ 待补充真实返回`，未假装真实 |
| 5 | 接口说明完整 | 含数据源表名、聚合方式、特殊业务逻辑 |
| 6 | {{domain}} 保留 | 文档中 `{{domain}}` 保持双花括号，未替换 |

**任一项不通过 → 修复后重新自检，不得跳过。**
