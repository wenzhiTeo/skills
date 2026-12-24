# 分支和提交

## 开分支

| 项目 | 从哪切 | 合到哪 |
|---|---|---|
| `opinion-pc-backend` | `origin/online` | 验证合进 `test`；上线 MR 到 `online`，再由 `online` 合回 `master` |
| `opinion-marketing-backend` | `origin/online` | 同上 |
| `opinion-cron` | `origin/master`（没有 `online`） | 先合 `dev`，再由 `dev` MR 到 `master`，进 `master` 就是上线。README 写的 `online`、`test` 远端没有 |

```bash
git fetch origin
git checkout --no-track -b feat/xxx origin/online
```

- **必须带 `--no-track`。** 不带的话新分支会跟踪 `origin/online`，在编辑器里一推就直接进了 `online`。真的发生过。切完用 `git branch -vv` 确认。
- 用户指定了基准分支就用指定的。
- 分支名：`feat|fix|perf/` + 英文短横线描述，要能概括这批改动；重名就加日期后缀，如 `-1212`。
- 同一需求只用一个分支。开新分支前 `git branch -a | grep 关键词`，避免两个分支做同一件事。
- **一个功能分支只装自己的需求。** 不把功能分支 A 合进功能分支 B 来解决冲突或编译问题，冲突在 `test` 的合并提交里解决。
- 先评估会不会冲突，再拉取或合并。
- 合并、推送、发布由用户决定。常见分工：AI 建分支、写代码，用户自己提交和合并。

## 提交

用户说"给个 commit message"：看 `git diff --staged`，**只给文字，不执行提交**。用户说"提交吧"才提交。

格式：`type(scope): 中文一句话`，scope 用模块名。复杂改动才加正文，几条短句，说清原因和影响。

```
fix(store): store/timeline 仅日期筛选时补 AppIds 透传
```

```
fix(report): 修复 getTicket 误拦带 ?:iid=N 的 Tableau 报表

安全加固禁止 content_url 携带查询串，而部分报表配置的 URL 以 ?:iid=N 结尾，导致返回参数错误。
校验前仅剥离结尾的 ?:iid=N，其他查询串仍拒绝。
```

type：`feat` / `fix` / `refactor` / `perf` / `docs` / `test`。默认写短的；背景不好懂时（为什么要豁免、为什么保留旧字段）留一两句背景。
用户常会接着要分支名，可以一起给。
暂存区里有不属于这次改动的文件，提醒用户。
