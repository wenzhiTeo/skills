---
name: component-sql-generator
description: 从前端分析文档提取组件信息，生成 t_opinion_pc_page_component 的 INSERT SQL。Trigger on - 生成组件SQL/组件SQL/component sql/页面组件SQL/从文档生成SQL/提取组件信息/component-sql-generator/板块转SQL/前端文档转SQL
---

# 页面组件 SQL 生成器 Skill

## 这个 Skill 做什么

从前端分析文档（Markdown）中提取板块信息，自动生成 `t_opinion_pc_page_component` 表的 INSERT SQL 语句。

agent 做四件事：
1. 读取前端分析 Markdown 文档，识别所有「板块」
2. 提取每个板块的关键字段（component_key、name、description、API URL 等）
3. 按表结构生成可执行的 INSERT SQL
4. 汇总所有板块用到的 API URL，生成去重后的 URL 列表文件

---

## 表结构参考

```sql
CREATE TABLE `t_opinion_pc_page_component` (
  `id`              bigint(20)   NOT NULL AUTO_INCREMENT,
  `page_id`         bigint(20)   NOT NULL COMMENT '关联 t_opinion_pc_page_info.id',
  `env`             varchar(10)  NOT NULL DEFAULT '' COMMENT '环境绑定（空=所有环境）',
  `game_id`         text         COMMENT '绑定游戏（逗号分割，空=所有游戏）',
  `exclude_game_id` text         COMMENT '排除游戏（逗号分割）',
  `component_key`   varchar(128) DEFAULT NULL COMMENT '组件唯一标识（前端用）',
  `component_type`  varchar(64)  DEFAULT NULL COMMENT '组件类型: chart/table/card/iframe/...',
  `name_cn`         varchar(128) DEFAULT NULL,
  `name_en`         varchar(128) DEFAULT NULL,
  `description`     varchar(512) DEFAULT NULL COMMENT '板块描述，方便维护',
  `data_source`     text         COMMENT '数据源配置（JSON）：[{key,url}]',
  `sort`            int(11)      DEFAULT 0,
  `is_del`          int(1)       unsigned NOT NULL DEFAULT 0,
  `create_time`     datetime     DEFAULT NULL,
  `update_time`     timestamp    NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_page_component` (`page_id`,`component_key`),
  KEY `idx_page_id` (`page_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_croatian_ci COMMENT='页面组件配置表';
```

---

## 输入文档格式

前端分析文档是 Markdown 文件，典型结构如下：

```markdown
## 板块列表

| 序号 | 板块名称 | 板块ID | 说明 |
|------|----------|--------|------|
| 1 | AI Opinions Summary | `Overview_KeyMetrics_AIOpinionsSummary` | AI 情感摘要... |
| 2 | Daily Mentions | `Overview_KeyMetrics_DailyMentions` | 每日声量... |

## 板块详细分析

### 板块 1: AI Opinions Summary

> **板块ID**: `Overview_KeyMetrics_AIOpinionsSummary`

#### UI 描述
AI 情感摘要板块，位于筛选栏下方...

#### API 调用清单

| URL | Method | 调用条件 | 说明 |
|-----|--------|----------|------|
| `/api/v1/opinion_pc/overview/summary_event` | POST | filter 存在 | 获取 AI 情感摘要事件数据 |
```

### 关键识别标记

| 标记 | 位置 | 提取字段 |
|------|------|----------|
| `### 板块 N: <名称>` | 三级标题 | `name_en`、`sort`（序号 N） |
| `> **板块ID**: \`<id>\`` | 引用块 | `component_key` |
| `#### UI 描述` 下方文本 | 四级标题下方 | `description` |
| `#### API 调用清单` 下方表格 | 四级标题下方 | `data_source`（提取 URL 列） |
| 板块列表表格的「说明」列 | 文档顶部表格 | `name_cn` 推断参考 |

---

## 字段提取规则

### 1. `component_key`

**来源**: 板块详情中的 `> **板块ID**: \`xxx\``

直接取反引号内的值，如 `Overview_KeyMetrics_DailyMentions`。

### 2. `name_en`

**来源**: `### 板块 N: <name_en>` 标题

取冒号后的文本，如 `Daily Mentions`。

### 3. `name_cn`

**来源**: 板块列表表格的「说明」列 + UI 描述，需要推断。

推断优先级：
1. 如果「说明」列以中文开头，取中文部分作为 `name_cn`（如「每日声量」→ `日声量`）
2. 如果 UI 描述中有明确的中文板块名，使用之
3. **如果无法推断或用户未提供，设为空字符串 `''`**

**注意**: `name_cn` 应简短（通常 2-6 个字），不是完整描述。例如：
- "Daily Mentions" → "日声量"
- "Brand Health" → "品牌健康度"
- "Sentiment" → "情感倾向"
- "Channel" → "渠道"
- "Game Store" → "游戏商店"

### 4. `description`

**来源**: `#### UI 描述` 下方的所有文本（直到下一个 `####` 或 `---`）

取完整段落文本，去除多余换行。如果超 512 字符，截取前 512 字符。

### 5. `data_source`

**来源**: `#### API 调用清单` 下方的表格，提取 URL 列

**生成规则**:
1. 遍历表格每一行，提取 URL（以 `/api/` 开头的路径）
2. 去重（同一 URL 只保留一条）
3. 为每个 URL 生成 `key`：
   - 取 URL 最后一段路径作为 key，如 `/api/v1/opinion_pc/overview/mentions_stats_list` → `mentions_stats_list`
   - 如果最后一段不够语义化，可取倒数第二段 + 最后一段，如 `overview/mentions_stats_list`
4. 输出 JSON 数组：`[{"key":"xxx","url":"/api/v1/opinion_pc/..."}]`

**多 API 示例**:
```json
[
  {"key":"mentions_stats_list","url":"/api/v1/opinion_pc/overview/mentions_stats_list"},
  {"key":"mentions_sentiment","url":"/api/v1/opinion_pc/overview/mentions_sentiment"}
]
```

**特殊情况处理**:
- 如果 API 调用清单分了多个子板块（如 Game Store 分 Steam/Mobile/排名），合并所有子表格的 URL，去重
- 如果表格中有「同上」字样，沿用上一个 URL
- 如果 URL 列包含 `<br>` 多行，拆分为多个 URL

### 6. `sort`

**来源**: 板块序号

取 `### 板块 N:` 中的 N，从 0 开始（N-1）。

### 7. `component_type`

**推断规则**（从 UI 描述关键词推断）:

| 关键词 | component_type |
|--------|---------------|
| 卡片 / card / metric / 指标卡片 | `card` |
| 图表 / chart / 趋势图 / 折线图 / 饼图 / 柱状图 | `chart` |
| 表格 / table | `table` |
| 摘要 / summary / AI | `summary` |
| iframe / 嵌入 | `iframe` |

**如果无法推断或用户未提供，设为空字符串 `''`。**

### 8. `page_id`

**不在文档中**，必须向用户询问。

### 9. `env`、`game_id`、`exclude_game_id`

默认值：`env=''`、`game_id=NULL`、`exclude_game_id=NULL`。
如果用户有特殊需求，按用户指定。

---

## 工作流

```
Step 1: 确认输入
  → 用户提供前端分析文档路径（或 @ 文件）
  → 询问 page_id（必须）
  → 询问是否需要特殊 env/game_id（可选，默认空）

Step 2: 读取文档
  → 用 read_file 读取 Markdown 文件
  → 识别「板块列表」表格（获取概览）
  → 识别所有「### 板块 N: xxx」详情段落

Step 3: 逐板块提取
  → 对每个板块，按字段提取规则提取：
    - component_key（板块ID）
    - name_en（板块标题）
    - name_cn（从说明列推断）
    - description（UI 描述）
    - data_source（API 调用清单 → JSON）
    - sort（序号 - 1）
    - component_type（从描述推断）

Step 4: 生成 SQL
  → 按模板生成 INSERT 语句
  → 所有板块合并为一条批量 INSERT 或多条单条 INSERT
  → 输出到 .sql 文件或直接展示

Step 5: 展示提取结果
  → 以表格形式展示提取的字段，让用户确认
  → 特别标注 name_cn 和 component_type 是推断值，需用户确认
  → 用户确认后输出最终 SQL

Step 6: 生成 URL 列表
  → 汇总所有板块 data_source 中的 URL，全局去重
  → 按字母序排序
  → 输出到 {page_name}_urls.txt 文件
  → 每行一个 URL，纯文本，方便复制使用
```

---

## SQL 输出模板

### 单条 INSERT

```sql
INSERT INTO t_opinion_pc_page_component
    (page_id, env, game_id, exclude_game_id, component_key, component_type, name_cn, name_en, description, data_source, sort, is_del)
VALUES
    ({page_id}, '', NULL, NULL, '{component_key}', {component_type}, '{name_cn}', '{name_en}', '{description}', '{data_source_json}', {sort}, 0);
```

### 批量 INSERT（推荐）

```sql
INSERT INTO t_opinion_pc_page_component
    (page_id, env, game_id, exclude_game_id, component_key, component_type, name_cn, name_en, description, data_source, sort, is_del)
VALUES
    ({page_id}, '', NULL, NULL, '{component_key_1}', {component_type_1}, '{name_cn_1}', '{name_en_1}', '{description_1}', '{data_source_json_1}', {sort_1}, 0),
    ({page_id}, '', NULL, NULL, '{component_key_2}', {component_type_2}, '{name_cn_2}', '{name_en_2}', '{description_2}', '{data_source_json_2}', {sort_2}, 0),
    ...;
```

### SQL 转义规则

| 字符 | 转义为 |
|------|--------|
| `'` | `''` |
| `\` | `\\` |
| 换行符 | 空格（description 中） |
| `NULL` 值 | 不加引号，直接写 `NULL` |

`data_source` 字段输出为紧凑 JSON（无空格）：`[{"key":"xxx","url":"/api/..."}]`

---

## 输出示例

给定 `KeyMetrics_api_analysis.md` 中的板块 2（Daily Mentions），生成：

```sql
INSERT INTO t_opinion_pc_page_component
    (page_id, env, game_id, exclude_game_id, component_key, component_type, name_cn, name_en, description, data_source, sort, is_del)
VALUES
    (3162, '', NULL, NULL, 'Overview_KeyMetrics_DailyMentions', 'card', '日声量', 'Daily Mentions', '展示每日声量（Mentions）核心指标卡片，位于 AI Opinions Summary 下方、趋势图表上方。包含声量数值、环比变化率、竞品排名，以及 SmallChart 迷你趋势图。属于 MetricsList 子组件的一部分，是最优先展示的指标。', '[{"key":"mentions_stats_list","url":"/api/v1/opinion_pc/overview/mentions_stats_list"}]', 1, 0);
```

---

## 完整提取结果展示格式

在生成 SQL 前，先以表格展示提取结果供用户确认：

```markdown
| sort | component_key | name_cn | name_en | component_type | data_source (URLs) |
|------|---------------|---------|---------|----------------|-------------------|
| 0 | Overview_KeyMetrics_AIOpinionsSummary | AI情感摘要 | AI Opinions Summary | summary | /api/v1/opinion_pc/overview/summary_event |
| 1 | Overview_KeyMetrics_DailyMentions | 日声量 | Daily Mentions | card | /api/v1/opinion_pc/overview/mentions_stats_list |
| 2 | Overview_KeyMetrics_BrandHealth | 品牌健康度 | Brand Health | card | /api/v1/opinion_pc/overview/mentions_stats_list |
| ... | ... | ... | ... | ... | ... |
```

**标注需要用户确认的字段**：
- `name_cn`：推断值，请确认或修正
- `component_type`：推断值，请确认或修正

---

## 输出文件

SQL 文件输出到：`feat/page-component/sql/{page_name}_components.sql`

例如：`feat/page-component/sql/key_metrics_components.sql`

URL 列表输出到：`feat/page-component/sql/{page_name}_urls.txt`

例如：`feat/page-component/sql/key_metrics_urls.txt`

URL 列表格式（纯文本，每行一个 URL，按字母序排序，全局去重）：
```
/api/v1/opinion_pc/news/channel
/api/v1/opinion_pc/news/language
/api/v1/opinion_pc/overview/channel
/api/v1/opinion_pc/overview/competitor_stats_list
/api/v1/opinion_pc/overview/competitor_stats_timeline
...
```

---

## 注意事项

1. **URL 去重**：多个板块可能共用同一个 API（如 mentions_stats_list 被 Daily Mentions、Brand Health、Sentiment 共用），每个板块的 data_source 中都要包含该 URL
2. **description 长度**：表字段限制 512 字符，超长截断
3. **name_cn 默认空**：用户未提供或无法推断时设为 `''`（空字符串），不使用 name_en 作为 fallback
4. **sort 从 0 开始**：板块序号 1 → sort=0，序号 2 → sort=1
5. **component_type 默认空**：用户未提供或无法推断时设为 `''`（空字符串），不使用 NULL
6. **批量 INSERT 限制**：如果板块超过 50 个，拆分为多条 INSERT 语句
