# Backend Skills

[English](README.md) · [中文](README-zh.md)

我在腾讯做后端开发时，日常自己写、自己用的一套 agent skill，整理后公开，任何人都能装来用。
它们管的是写代码前后的那些事：先确认数据能不能支撑需求，再写用例、跑用例、出一份看得懂的报告，最后查清楚接口为什么慢、为什么报错。

支持 [Claude Code](https://code.claude.com/docs/en/skills)，以及其他能加载 `SKILL.md` 目录的 agent，例如 CodeBuddy、Codex。

> 这是个人项目，不是腾讯官方产品，也不代表腾讯立场。所有域名、表名和示例数据都是占位内容。

## 安装

**Claude Code 插件方式：**

```
/plugin marketplace add wenzhiTeo/skills
/plugin install backend-skills@wenzhiteo
```

**克隆方式（任何 agent）：**

```bash
git clone https://github.com/wenzhiTeo/skills.git backend-skills
cd backend-skills
./install.sh                       # 把所有 skill 软链到 ~/.claude/skills
```

其他选项：`--target codebuddy`、`--target codex`、`--dir <目录>`、`--copy`，也可以只装几个（`./install.sh db-query api-doc`）。
`./install.sh --uninstall` 移除软链。已有的同名 skill 不会被覆盖。更新用 `git pull`。两种方式选一种，不要都装。

安装脚本是 bash，支持 macOS 和 Linux。Windows 请用 WSL，或手动复制 `skills/` 下的目录。

## 有哪些 skill

| Skill | 做什么 | 可以这么说 |
|---|---|---|
| [`requirement-data-review`](skills/requirement-data-review/SKILL.md) | 写代码前先查真实数据，列出要对齐的疑问 | "这两张表能支撑这个需求吗" |
| [`question-xmind`](skills/question-xmind/SKILL.md) | 把疑问清单做成跟进文档和 XMind 导图 | "把这些疑问做成思维导图" |
| [`prd-test-cases-xmind`](skills/prd-test-cases-xmind/SKILL.md) | 开发前根据 PRD 写黑盒验收用例 | "给这个 PRD 写测试用例" |
| [`test-cases-xmind`](skills/test-cases-xmind/SKILL.md) | 根据已写好的接口代码出冒烟用例 | "给这几个接口出冒烟用例" |
| [`test-cases-to-postman`](skills/test-cases-to-postman/SKILL.md) | 用例转 Postman，跑 Newman，出 HTML 报告 | "转 postman 跑一下" |
| [`wecom-sheet-fill`](skills/wecom-sheet-fill/SKILL.md) | 往企业微信在线表格逐格填写、贴截图，每格都核对 | "把截图填到自测表" |
| [`api-doc`](skills/api-doc/SKILL.md) | 根据代码生成、更新接口文档，返回示例用真实数据 | "给这个接口写文档" |
| [`db-query`](skills/db-query/SKILL.md) | 对 BigQuery、MySQL、PostgreSQL 跑只读 SQL，拦住扫描量过大的 BigQuery 查询 | "昨天有多少订单" |
| [`trace-diagnosis`](skills/trace-diagnosis/SKILL.md) | 从 SkyWalking trace 找出慢在哪，再用压测验证改法 | "这个接口为什么慢，trace 在这" |
| [`cls-alert-check`](skills/cls-alert-check/SKILL.md) | 查腾讯云 CLS 日志，按你自己的规则判断告警是不是真的 | "这个告警是真的吗" 加 trace ID |
| [`dev-knowledge`](skills/dev-knowledge/SKILL.md) | 把开发经验存成 Markdown / Obsidian 短笔记，并能搜到 | "把这个记下来" |

它们怎么串起来：

```text
需求单 ──→ requirement-data-review ──→ question-xmind
PRD ────→ prd-test-cases-xmind ──┐
接口代码 ─→ test-cases-xmind ──────┴─→ test-cases-to-postman ──→ wecom-sheet-fill
接口慢或报错 ──→ cls-alert-check / trace-diagnosis ──→ dev-knowledge
```

容易混的两组：
- `prd-test-cases-xmind` **不读代码**，按用户操作分类；`test-cases-xmind` **读代码**，按接口分类。
- `requirement-data-review` **产出**疑问；`question-xmind` 只负责**可视化**。

## 依赖和配置

需求评审和用例类的四个 skill，以及 `api-doc`，只要 Python 3.9。其他的各有依赖：

| Skill | 需要 | 你的配置，放在 `~/.config/agent-skills/` |
|---|---|---|
| `db-query` | [uv](https://docs.astral.sh/uv/)；查 BigQuery 还要 `bq` | `db-query/connections.json`、`db-query/credentials.env` |
| `cls-alert-check` | Node.js、uv | `cls-alert-check/` 下的 `topics.json`、`credentials.env`、`user-rules.md` |
| `dev-knowledge` | Python 3.9 | `dev-knowledge/config.json` |
| `test-cases-to-postman` | Node.js；截图还要 Playwright | 无；每个测试目录有自己的 `run_profiles.local.json` |
| `wecom-sheet-fill` | `playwright-cli`，并登录企业微信 | 无 |
| `trace-diagnosis` | SkyWalking；压测还要 Go | 无 |

第一次用到需要配置的 skill 时，agent 会告诉你要建哪些文件，示例在各 skill 的 `config/` 目录。`./install.sh --check` 可以看缺哪些工具。

**密钥不要进仓库，也不要发到对话里。** `credentials.env` 自己填，设成 `chmod 600`，并使用只读账号。
`cls-alert-check` 默认按一种固定的日志结构解析，字段名不同时在 `topics.json` 里改映射。

## License

[MIT](LICENSE)
