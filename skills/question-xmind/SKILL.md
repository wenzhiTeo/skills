---
name: question-xmind
description: >-
  把已经整理好的"疑问清单"转成可视化的跟进物料：一份 Markdown 跟进表 + 一份 .xmind 思维导图。
  纯本地生成，零网络依赖；产物可直接被 XMind / 企业微信思维导图 / 腾讯文档思维导图 导入。

  适用场景：
  - 上游已经跟数据方/产品方对齐过疑问，需要做成思维导图发到群里跟进
  - 需要给评审会议准备一份层级清晰的可视化清单
  - 需要把疑问按 P0/P1/P2 分级，方便 owner 逐条认领

  Trigger on - 生成思维导图/做成 xmind/做个导图/疑问导图/跟进清单/把疑问做成思维导图/
  把这些问题做成图/question-xmind/疑问可视化
---

# 疑问清单可视化 Skill（question-xmind）

把"疑问清单"（通常来自 `requirement-data-review` skill 的产出，或人工整理的 QA 列表）一键转成 **`.md` 跟进表** + **`.xmind` 思维导图**，方便发群、评审、逐条认领。

## 何时触发

| 用户说 | 行为 |
|--------|------|
| "把上面这些疑问做成思维导图" | 走完整流程 |
| "出个 xmind 给产品看" | 走完整流程 |
| "做个跟进清单" | 只产 .md（跳过 xmind） |
| "/question-xmind" | 完整流程 |

## 不做什么（边界）

- ❌ **不负责生成疑问内容**：疑问的 P0/P1/P2 分级、SQL 证据、字段口径等都来自上游（`requirement-data-review` 或用户口述），本 skill 只做"结构化 + 可视化"。
- ❌ **不上传腾讯文档**：纯本地生成。如果用户要云端版，把 `.xmind` 手动上传即可，**不在本 skill 范围**。
- ❌ **不重新跑 SQL**：所有数据事实由上游提供，本 skill 只编排。

## 执行流程

```
┌─────────────────┐    ┌─────────────────────┐    ┌─────────────────────┐
│ 1. 收集疑问素材   │ →  │ 2. 套树状模板组织    │ →  │ 3. 生成两份产物       │
│   from 上游/用户  │    │   见 question-tree   │    │   .md + .xmind       │
└─────────────────┘    └─────────────────────┘    └─────────────────────┘
```

### Step 1: 收集疑问素材

来源优先级：
1. 当前会话里 `requirement-data-review` skill 刚刚输出的疑问清单（最优）
2. 用户在消息里直接列的疑问点
3. 用户给的 markdown 文档路径

至少要确认到：
- **每条疑问的 ID**（Q1 / Q2 / ...）
- **每条疑问的优先级**（P0 阻塞 / P1 影响 UI / P2 边界）
- **每条疑问的 1~3 个选项**或子说明

如果用户给的素材太散，**先帮他归一成表格**再进 Step 2，不要直接去画图。

### Step 2: 套树状模板组织

按 `references/question-tree-template.md` 里的固定 6 段式组织：

```
1. 数据源背景       — 表名、行数、关联键、命中率（事实陈述）
2. 已确定           — 不需要再问的事项，仅同步
3. P0 阻塞          — 必须先答，否则开发不了
4. P1 影响 UI/排序  — 影响交互形态
5. P2 字段/边界     — 可后置
6. 最小可上线方案    — P0 拿不到答复时的 fallback
```

> 6 段是默认推荐，**可裁剪**：如果场景不涉及"已确定"或"最小可上线方案"，就略掉，不要硬凑。

### Step 3: 生成两份产物

#### 产物一：`{topic}_qa.md`（跟进表）

按 `references/md-output-template.md` 模板写，要点：
- 顶部加用法说明（粘贴到企微/腾讯文档思维导图能直接转图）
- 每条 P0/P1/P2 疑问下面留 `> 回复：` 给对方填
- 用 ✅ / ❓ 标"已定 / 待答"

#### 产物二：`{topic}_qa.xmind`

调 `references/build_xmind.py`，按以下方式：

```bash
# 1. 把疑问树写到一个 Python 文件里，例如 docs/<topic>/build_xmind.py
#    顶部 TREE = (...) 用嵌套元组定义层级
# 2. 运行
python3 docs/<topic>/build_xmind.py
# 3. 产物落在 docs/<topic>/<topic>_qa.xmind
```

`build_xmind.py` 是一个**模板**，每个 topic 复制一份，只改顶部的 `TREE` 数据。模板本身用标准库 `zipfile + json + uuid`，零第三方依赖。

## 输出位置约定

```
docs/
└── <topic>/
    ├── <topic>_qa.md            # 跟进表 + 可粘贴大纲
    ├── <topic>_qa.xmind         # 思维导图二进制
    └── build_xmind.py           # 数据源 + 生成器（可重跑）
```

`<topic>` = 业务模块名小写下划线，如 `order_stats`、`product_detail`。

## 维护方式

疑问列表会迭代（产品答了一条 / 加了一条新疑问），维护流程：
1. 改 `docs/<topic>/build_xmind.py` 顶部 `TREE`
2. 同步改 `docs/<topic>/<topic>_qa.md`
3. 重跑 `python3 docs/<topic>/build_xmind.py`，覆盖 `.xmind`

让数据和产物**单一来源**：以 `build_xmind.py` 的 `TREE` 为准，`.md` 是它的人类可读镜像。

## 与其他 Skill 的协作

| 场景 | Skill 链路 |
|------|-----------|
| 完整流程：从对接需求 → 出疑问 → 出导图 | `requirement-data-review` → `question-xmind` |
| 已经有疑问清单 → 只要可视化 | 直接 `question-xmind` |
| 出图后想发到企微/腾讯文档云端 | `question-xmind` 产出 .xmind → 手动上传 |
| 跑 SQL 验证某条疑问 | `db-query`（被上游 review 调，不是本 skill 调） |

## 输出风格约定

1. **不堆砌**：6 段式不是必须全填，没素材的段落直接不写
2. **每条疑问只留 1 行核心问题 + 2~4 个选项**：导图节点不要塞长句
3. **关键数字保留**：表行数、命中率等事实写进"数据源背景"分支
4. **产物文件名带 `_qa` 后缀**：避免和其他模块文档混
5. **xmind 是 zip 结构**：`unzip -l file.xmind` 必须能看到 `content.json / manifest.json / metadata.json` 三件套，否则 XMind 客户端打不开

## 参考模板

- `references/question-tree-template.md` — 6 段式树状结构 + Python 元组写法
- `references/md-output-template.md` — `.md` 跟进表模板
- `references/build_xmind.py` — `.xmind` 生成器（拷贝到 `docs/<topic>/` 即用）
