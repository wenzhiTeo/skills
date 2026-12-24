---
name: iwiki-sync
description: "同步本地 markdown 文档到腾讯 iWiki。触发于'同步文档到 iWiki'、'更新 iWiki 文档'、'把文档推到 iWiki'、'sync iwiki'、'iWiki 文档更新'、'检查文档是否同步到 iWiki'等表述。全局支持跨项目同步（如 opinion-pc-backend、opinion-marketing-backend 等）。"
description_zh: "同步本地 markdown 文档到腾讯 iWiki（全局多项目支持）"
description_en: "Sync local markdown docs to Tencent iWiki with global multi-project mapping"
---

# iWiki Sync

## Overview

将各项目 `docs/` 下的 markdown 文档脚本化同步到腾讯 iWiki，支持状态对比、防误覆盖、目录批量同步与新建子文档。

采用全局唯一真相源与多项目隔离策略：
- 全局映射：`~/.codebuddy/iwiki_mapping.json`（`{project_name}/{relative_path}` → `doc_id`；skill 目录下的 `iwiki_mapping.json` 为指向全局文件的软链）
- 本地快照：`~/.codebuddy/iwiki_state.json`（记录每次同步后的 `sha256`、`remote_version`、`synced_at`，用于跳过无变化发布、远端冲突检测和离线状态校验）
- 自动识别当前 Git 仓库与 Worktree 主仓库名；支持相对路径、绝对路径与目录递归展开

脚本路径（下文简写 `SCRIPTS=~/.claude/skills/iwiki-sync/scripts`，装在别处就换成你的目录）：

## 前置条件（获取/刷新 Cookie）

```bash
python3 $SCRIPTS/login_iwiki.py                # 弹窗登录并抓取 Cookie（默认等 600s）
python3 $SCRIPTS/login_iwiki.py --check        # 检查已存 Cookie 是否有效（动态探针 /v2/user/current）
python3 $SCRIPTS/login_iwiki.py --timeout 900  # MFA 较慢时延长等待
python3 $SCRIPTS/login_iwiki.py --reset        # 清空持久化 Profile 缓存
```

- 独立 Chromium 窗口，不影响日常 Chrome；MFA / SSO 认证页期间只读探测、绝不刷新
- Cookie 按域优先级去重（`iwiki.tencent.com` > `*.tencent.com` > `woa.com`）写入 `~/.iwiki_cookie`（权限 `600`）
- 若已完成登录但窗口未自动关闭：`touch ~/.iwiki_login_done` 立即抓取
- 也支持环境变量：`export IWIKI_COOKIE='sid=xxx; ksid=xxx; ...'`

## 常用命令

在任意项目根目录或子目录下均可运行：

### 1. 检查是否已同步（`--status` / `--diff`）

```bash
python3 $SCRIPTS/sync_iwiki.py --status docs/gameplay/ --exclude-tests
python3 $SCRIPTS/sync_iwiki.py --status --diff docs/gameplay/trend_api_doc.md
python3 $SCRIPTS/sync_iwiki.py --status --offline docs/gameplay/ --exclude-tests
```

- 在线对比远端正文与版本号，输出 `✅ 已同步` / `⚠ 待推送` / `🔀 冲突(远端已更新)` / `❓ 未注册`
- Cookie 失效或加 `--offline` 时自动降级用 `~/.codebuddy/iwiki_state.json` 做离线校验，不再打印原始 HTML

### 2. 同步指定文件或目录（支持绝对路径与排除规则）

```bash
python3 $SCRIPTS/sync_iwiki.py docs/gameplay/ --exclude-tests
python3 $SCRIPTS/sync_iwiki.py docs/gameplay/ --exclude '*test*' --exclude 'cases.detailed.md'
python3 $SCRIPTS/sync_iwiki.py docs/gameplay/trend_api_doc.md --doc-id 8000544426
```

- `--exclude-tests` 快捷排除 `test_cases*.md`、`cases.detailed.md`、`*.tested.md` 与 `postman/`
- `--doc-id` 仅允许配合单文件，防止多文件互相覆盖同一个文档
- 批量同步完成后自动打印可复制的 **Markdown 链接汇总表**（单文件可加 `--summary-md`）

### 3. 同步 Git 变更文档（含未追踪新文件）

```bash
python3 $SCRIPTS/sync_iwiki.py --changed --exclude-tests
python3 $SCRIPTS/sync_iwiki.py --since HEAD~1 --exclude-tests
```

- `--changed` 同时包含工作区修改、暂存区与 untracked 新 `.md` 文件
- `--since <ref>` 可扫描已提交的最近变更

### 4. 在指定父节点下自动新建文档（`--parent-id`）

```bash
python3 $SCRIPTS/sync_iwiki.py docs/new_module/ --exclude-tests --parent-id 8000430831
```

- 对未在映射表注册的 `.md`，调用 `POST /tencent/api/v2/doc/create` 自动创建子文档并写回映射表与状态表
- 新建文档标题取 `--title` > Markdown H1（跳过代码块） > 文件名

### 5. 其他常用选项

```bash
python3 $SCRIPTS/sync_iwiki.py --list                          # 查看全局已注册映射
python3 $SCRIPTS/sync_iwiki.py --search "玩法反馈" [--space-id 6000018315]
python3 $SCRIPTS/sync_iwiki.py docs/gameplay/ --dry-run        # 演练模式，不写入
python3 $SCRIPTS/sync_iwiki.py docs/gameplay/ --auto-login     # Cookie 过期自动拉起登录
python3 $SCRIPTS/sync_iwiki.py docs/gameplay/ --non-interactive # 非交互模式（CI / Agent 推荐）
```

## 安全与防误写机制

1. **保留远端原标题**：更新已有文档时默认保留 iWiki 原标题，仅显式传 `--title` 或 `--sync-title` 才改名；且提取 H1 时自动跳过 ` ``` ` / `~~~` 代码块。
2. **拒绝模糊命中盲写**：按标题搜索仅**精确匹配**才自动绑定；相似候选只打印供确认，不静默覆盖 `docs[0]`。
3. **无变化跳过 + 冲突拦截**：发布前比对远端正文，无变化直接跳过不刷版本号；若远端版本高于本地上次同步记录且正文不同，自动拦截提示先 `--status --diff`，确认覆盖才加 `--force`。
4. **非交互保护 & 超时控制**：非 TTY 或 `--non-interactive` 绝不阻塞在 `input()`；所有 HTTP 请求默认 15s 超时，批量写入间隔 400ms 防触发限流。
5. **空间 ID 配置**：支持 `--space-id` / 环境变量 `IWIKI_SPACE_ID` / `~/.codebuddy/iwiki_config.json`（`{"spaces": {"<project>": 6000018315}}`）。
