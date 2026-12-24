---
name: opinion-backend-dev
description: Opinion 舆情三个 Go 后端（opinion-pc-backend、opinion-marketing-backend、opinion-cron，module 都叫 dashboard-backend）的开发偏好：怎么判断要不要改、代码写成什么样、怎么开分支和提交、怎么回答和写对外文案。只要在这三个仓库里动手或下判断就先用，哪怕用户没提"规范"：新增/修改接口、加筛选、加字段、写或改 BigQuery/MySQL SQL、改定时任务、修 bug、查告警和日志、排查"数据对不上/筛选不生效/任务失败"、性能优化、处理安全扫描报告、重构、看 staged changes、code review、写 commit message 或分支名、写前端对接文案或给产品/数据的说明、读 TAPD 需求出方案。Trigger on - 加接口/加筛选/加字段/修一下/为什么没数据/数据不对/会影响现有业务吗/问题是否属实/优化 SQL/review/检查 staged changes/commit message/分支名/前端要改什么/一句话总结/舆情后端/opinion 后端/营销后端/市场专区/例行任务/opinion-cron。
---

# Opinion 后端开发偏好

目的只有一个：**让 AI 写的代码、做的判断、说的话，像我们自己做的。**
这里只写偏好和踩过的坑，不是项目文档。内容来自真实的返工、对话反馈和代码核实；没写到的情况，按原因推。

## 我们的个性

1. **现有业务不受影响，排第一。** 每次改动都要能回答"会影响现有业务吗、凭什么说不会"。会影响又没人要求的，不改；不确定的，不碰。
   *最理想的改动：最坏情况也只是维持现状。*
2. **先弄懂再动手。** 读需求原文 → 查真实数据 → 出方案。不凭接口名、表名猜。
   *Bug 追踪模块没先确认"每张表负责页面哪一块"，重写了好几轮。*
3. **简单够用就好。** 不追求极致，不引入难维护的东西；以后加条件要能只加一行。
   *2 秒优化到 1.1 秒但代码变难懂，被要求改回简单写法；games 接口的内存快照方案太复杂，最后撤掉，改成让数据侧补一张小表。*
4. **三个项目当一个项目写。** 同样的事，命名、调用方式、做法保持一致。先看 `opinion-pc-backend` 怎么做，再照着做。
5. **找到根因再修。** 追到"这是谁、为什么产生的"，不只是盖住这一次的症状。
6. **以程序逻辑为准，数据问题还给数据。** 数据缺失、不唯一，拿 SQL 当证据反馈，不在代码里兜底。
7. **问什么答什么，越短越好。** 先给一句能直接转发的话。问问题就不改代码。

## 加载规则

`references/` 外层是三个项目共享的，`opinion-pc-backend/`、`opinion-marketing-backend/`、`opinion-cron/` 只属于各自的项目。**不要整个目录读一遍，也不要预先读"可能用到"的。**

1. **先判断要不要读。** 下面这些不用读任何文件，按本页就能做：
   - 解释一段代码、总结刚做的事、确认刚才的改动会不会影响业务（问"为什么报错、为什么没数据"属于排查，按下表读）
   - commit message：看 `git diff --staged`，给 `type(scope): 中文一句话`，默认写短的，只给文字不提交
   - 改一两行、照着旁边的代码就能写的小改动
2. **再认项目。** 目录名就是 git 仓库名，和当前仓库对上的那个就是（worktree 里看路径中的仓库名，如 `opinion-pc-backend.worktrees/xxx`）。只读这个项目的目录，**不读另外两个的**；任务真的跨项目时才读第二个。
3. **按下表读。** 先读"共享"列，碰到"再加"列写的情况才加读那一份。通常一到三个文件就够。
4. 做的过程中遇到新情况再回来查表，读过的不重读。

| 任务 | 共享 | pc 再加 | marketing 再加 | cron 再加 |
|---|---|---|---|---|
| 接需求、出方案 | [workflow.md](references/workflow.md) | — | — | — |
| 写或改 Go 代码 | [code-style.md](references/code-style.md) | 动到筛选、缓存或多条查询路径：[request-filter.md](references/opinion-pc-backend/request-filter.md) | [code.md](references/opinion-marketing-backend/code.md) | [tasks.md](references/opinion-cron/tasks.md) |
| 写、改 SQL | [bigquery.md](references/bigquery.md) | 用到 `QueryBuilder` 或 CTE：[query-builder.md](references/opinion-pc-backend/query-builder.md) | [data.md](references/opinion-marketing-backend/data.md) | — |
| 改起止时间、环比、折线图、按天的表 | [time.md](references/time.md) | — | — | 不用读 |
| 菜单、页面组件、权限、导出 | — | [page-permission.md](references/opinion-pc-backend/page-permission.md) | — | — |
| 报错、告警 | [troubleshoot.md](references/troubleshoot.md) | BQ 报错：[query-builder.md](references/opinion-pc-backend/query-builder.md) | — | 任务失败、没总结：只读 [troubleshoot.md](references/opinion-cron/troubleshoot.md) |
| 筛选不生效、数据对不上 | — | [request-filter.md](references/opinion-pc-backend/request-filter.md)，怀疑是 bug 前看 [known-behaviors.md](references/opinion-pc-backend/known-behaviors.md) | [data.md](references/opinion-marketing-backend/data.md) | — |
| review、核实安全扫描 | [review.md](references/review.md) | 按 diff 内容选上面对应的一份 | 同左 | 同左 |
| 建分支、合并、正式提交 | [git.md](references/git.md) | — | — | — |
| 写对接文案、反馈、给人执行的 SQL | [collaboration.md](references/collaboration.md) | — | — | — |

仓库自己的 `api-create`、`code-review` 等 skill 管具体步骤，本 skill 管取舍和风格，可以一起用。

## 规则冲突时听谁的

用户当面说的 > 代码现状 > 本 skill > 仓库里其他文档。

三个项目都已核实过时的说法（2026-12），看到了不要照做：

| 文档里写的 | 实际情况 |
|---|---|
| 每个 API 要手动调 `logging.StatsLog()` | `middleware/log.go` 已统一调用，**不要手动调** |
| Go 1.23 | `go.mod` 是 `go 1.13`，镜像是 `golang:1.18`。**不能用泛型和 `any`，也不能用 1.18 之后的标准库**（`slices`、`maps`、`slog`、内置 `min/max`）。本机 Go 版本更高，本地能编译不代表线上能过 |

引用任何函数前先 `grep` 签名：三个项目的同名函数，参数和返回值可能不一样（如 `utils.GetLinkTime`）。

## 一次任务的标准走法

1. **读需求**：不清楚的列出来问。
2. **查数据**：一行代表什么、唯一键、是不是快照、分区列、实际取值。
3. **看链路和调用方**：包括另外两个项目有没有在用。
4. **出方案**：新接口或较大改动，列出每个接口的入参、返回字段、查哪些表，**等确认再写**。改一两行的小事直接做。
5. **写代码**：只改需求要的。
6. **自查**：`gofmt`、`go build ./...`、`go vet`、相关测试、看一遍自己的 diff。
7. **汇报**：改了什么、影不影响现有业务、没验证什么。**用户没说就不提交、不推送。**

## 红线

- 数据库只读。改数据的 SQL 写给用户，由用户执行。
- BigQuery 查询必须带分区条件，跑之前先 dry-run 看扫描量。
- 不推送、不合并到 `master` / `online`，不删分支，不 `reset --hard` / `clean -fd`，除非用户明确说。
- 不碰用户未提交的改动。工作区不干净时要切分支，先问。
- 默认在当前目录切分支，不新建 worktree。
- 不改 `app.ini` 和流水线：我们没有权限。需要它们才能做的方案，换一个。
- token、cookie、密码、账号不进代码、日志、文档、commit、测试。用户贴的 curl 里常带 token，只用来复现。
- 不为了通过而改测试预期。测试本身错了，先说明原因。
