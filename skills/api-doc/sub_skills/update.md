# 文档更新子技能

基于 controller / request / response / service 的代码变更，**增量更新**已有的 API 文档。

> 与「生成文档」的区别：生成是从零创建，更新是对比已有文档与当前代码的差异，只修改变化的部分。

## 触发条件

- 用户要求更新文档
- 关键词：更新文档、update doc、同步文档、文档有变更、检查文档

## ⚡ 前置准备

**一次性并行读取以下所有内容**：

```
1. .api_doc/project_config.md（项目配置）
2. .api_doc/doc_template.md（文档模板）
3. 变更的 controller 文件
4. 对应的 Request struct 文件
5. 对应的 Response struct / Service 文件
6. 已有的 API 文档文件
7. Router 文件（确认路由是否变更）
```

> 如果用户指定了具体文件，只读取相关文件。如果用户说"检查所有变更"，通过 `git diff --name-only` 获取变更文件列表。

---

## 执行流程

```
1. 定位变更范围 → 确定哪些接口受影响
         ↓
2. 查找已有文档 → 按命名规则定位对应文档
         ↓
3. 对比分析 → 代码当前状态 vs 文档内容
         ↓
4. 生成变更报告 → 列出差异项
         ↓
5. 执行更新 → 修改文档
         ↓
6. 输出变更摘要
```

## Step 1：定位变更范围

### 方式 A：用户指定文件
```
用户：更新 controller/order/refund/list.go 的文档
→ 直接定位到 refund/list 接口
```

### 方式 B：基于 git diff
```
用户：更新所有变更的文档 / 检查 staged changes 的文档
→ 执行 git diff --name-only (或 --cached)
→ 筛选 controller/*.go, common/request/*.go, common/response/*.go, services/**/*.go
→ 确定受影响的接口列表
```

## Step 2：查找已有文档

按以下规则查找每个接口对应的文档：

```
接口路径: controller/{module_path}/{action}.go
模块名: basename({module_path})
文件名: basename({action})

文档存放位置: services/{module_path}/{doc_output_dir}/
（doc_output_dir 在 project_config.md 中配置，通常为 "api_doc"）
⚠️ 注意：doc_output_dir 是相对于 services/{module_path}/ 的子目录，
     不是项目根目录的 .api_doc/（那是配置/脚本目录）

搜索顺序（找到即停）：
1. find services/{module_path}/api_doc/ -name "*.md"
   → 列出目录下所有 .md，按文件名匹配 {action}（如 list → refund_list.md 或 list.md）
2. find services/{module_path} -name "*{action}*.md"
   → 模糊搜索
3. find . -path "*/api_doc/*" -name "*{action}*.md"
   → 全局搜索
```

**结果分类**：
- ✅ 找到文档 → 进入 Step 3 对比更新
- ❌ 未找到文档 → 标记为「新增接口，无文档」，走主 SKILL.md 的生成流程

## Step 3：对比分析

逐项对比**当前代码**与**已有文档**，检查以下维度：

| 维度 | 代码来源 | 文档位置 | 对比方式 |
|------|---------|---------|---------|
| **请求参数** | Request struct 字段 | 「请求参数」表格 | 字段名、类型、必填、说明逐一比对 |
| **路由路径** | Router 文件 | 「请求URL」+ cURL 地址 | 完整路径比对 |
| **请求方式** | Router 文件 | 「请求方式」 | GET/POST 等 |
| **返回字段** | Response struct / Service | 「返回参数备注」+「返回示例」 | 字段名、类型、结构 |
| **嵌入 Struct** | Request 的匿名字段 | 参数表中展开的行或链接 | 字段是否对齐 |
| **自定义步骤输出** | custom_steps 关联的代码 | 文档中的自定义内容区 | 是否过时 |
| **请求示例格式** | — | 「请求示例」 | 必须是 cURL 命令（非纯 JSON） |
| **返回示例真实性** | 实际执行/数据源查询 | 「返回示例」 | 数值是否为真实数据，非虚构 |

### 对比规则

```
新增字段 → 文档中不存在的 struct 字段 → 标记 [新增]
删除字段 → 文档中存在但代码已删除的 → 标记 [删除]
修改字段 → 类型/必填/说明不匹配 → 标记 [变更]
参数名变更 → json tag 改变 → 标记 [重命名]
验证规则变更 → validate tag 改变 → 标记 [规则变更]
```

## Step 4：生成变更报告

输出对比结果：

```markdown
## 📋 文档变更检查报告

### controller/order/refund/list.go
📄 对应文档: services/order/refund/api_doc/refund_list_api_doc.md

| 变更类型 | 内容 | 详情 |
|---------|------|------|
| 🟢 新增 | 请求参数 `filter_type` | string, 非必填, 筛选类型 |
| 🔴 删除 | 请求参数 `old_field` | 代码中已移除 |
| 🟡 变更 | 请求参数 `page_size` | 必填: 否→是, 新增 validate:"max=100" |
| 🔵 不变 | 路由路径、请求方式、返回结构 | 无变化 |

---

### controller/order/refund/detail.go
📄 对应文档: services/order/refund/api_doc/refund_detail_api_doc.md
✅ 文档与代码一致，无需更新
```

展示报告后询问"是否执行更新？"等待用户确认。

## Step 5：执行更新

逐个更新有差异的文档：

### 更新策略

- **参数新增**：在「请求参数」表格中按字段在 struct 中的顺序插入新行
- **参数删除**：从表格中移除该行
- **参数修改**：更新对应行的类型/必填/说明
- **路由变更**：更新「请求URL」和「请求示例」中的 cURL 地址
- **返回结构变更**：更新「返回参数备注」和「返回示例」
- **调用示例**：如果请求参数有变更，同步更新 cURL 命令中 `--data` 的请求体

### cURL + 真实数据校验（更新时必做）

文档更新时，**必须检查并补齐**以下两项，即使本次变更未涉及请求/返回结构：

1. **请求示例必须是 cURL 命令**：
   - 旧文档若只有 JSON 请求体（无 `curl --location`）→ **必须补全为 cURL 格式**
   - cURL 格式：`curl --location '{{domain}}/{api_prefix}/{路由路径}' --header 'Content-Type: application/json' --data '{...}'`

2. **返回示例必须为真实数据**：
   - 旧文档若返回示例疑似虚构（数值过于规整、无真实业务特征）→ **必须重新执行 cURL 获取真实返回**
   - 获取方式：实际执行 cURL（替换 `{{domain}}` 为真实地址）或查询底层数据源组装
   - 无法获取时标注 `> ⚠️ 待补充真实返回`，不得保留编造数据

### 保留原则

- **不改动用户手写的说明文字**（如「特殊场景备注」等自定义章节）
- **不改动返回示例中的具体数值**（除非字段结构变了）
- **保持原文档的格式风格**（不强制用模板覆盖）
- **只动差异部分**，最小化变更

## Step 6：输出变更摘要

```
✅ 文档更新完成

📄 refund_list_api_doc.md
  - 新增参数: filter_type
  - 删除参数: old_field
  - 更新参数: page_size (必填规则变更)

📄 refund_detail_api_doc.md
  - ✅ 无需更新

⚠️ 以下接口缺少文档：
  - controller/order/invoice/list.go → 运行「生成文档」创建
```
