# api-test-cases · 人类速读

[English](README.md) · [中文文档](README-zh.md)

> 给 AI 看的 → [SKILL.md](SKILL.md)（流程、门控、命令的唯一出处）
> 给人看的 → 本文件：能做什么、怎么跟 AI 说、跨对话怎么续

## 一句话

从 PRD 或接口代码写出 `test_cases.md`（人话用例），再变成 **Newman 可跑的 Postman 集合 + 一份直观好看的统一 HTML 测试用例报告**；可选 **已跑测 xmind**，以及嵌进 xmind 的**多环境 Newman 报告截图**；也可以**只要一份 HTML 报告**。

| ✅ 能做 | ❌ 不做 |
|--------|--------|
| 根据 PRD 或接口代码起草 `test_cases.md` | 没跑测就出 xmind（xmind 只从跑测结果生成） |
| 把 `test_cases.md` 细化成可执行的 step + 断言 | 写单元测试代码 |
| 生成 collection、跑 Newman、写 `test_cases.tested.md` | 修改你已有的 `test_cases.md` |
| **自动产出统一风格 HTML 报告**（白底中文、可筛选搜索、用例可展开看请求/断言/响应） | 猜你的域名 / token |
| **一键只出 HTML 报告**（`--stage html`） | 把截图 / token 提交进 git |
| 可选生成 `test_cases.tested.xmind` | |
| 可选多环境截图 → `test_cases.tested.report.xmind`，可增量补环境 | |

## 各个阶段（可以分开做，也可以跨对话）

```
起草       写用例    PRD 或接口代码 → test_cases.md（你确认）
阶段 A     跑通      test_cases.md → cases.detailed.md（你确认）→ gen_collection.py → Newman → tested.md
阶段 B     重跑      collection 没变，服务或数据变了 → 同时自动刷新统一 HTML 报告
阶段 C     出 xmind   tested.md → test_cases.tested.xmind（截图位先占着）
阶段 D     截图      选环境 + 填 token → 统一报告新样式卡片截图嵌进 xmind
阶段 HTML  只要报告  collection.json → postman/test-report-<env>.html
阶段 REPORT 重出报告  newman-report.json → postman/test-report.html（不跑测）
```

> **统一 HTML 报告**是给人看的主交付物：`postman/test-report.html`。单文件、内联 CSS/JS、无网络依赖，双击即可打开；白色浅色主题、中文、按章节分组，状态筛选 / 分组筛选 / 关键词搜索 / 展开全部，用例卡片里可看「怎么测 / 期望」和每个 step 的请求体、断言 ✓✕、响应体。
>
> **阶段 D 现在也用这份新样式报告切图**：`capture_newman_report_shots.py` 按 `.step` 元素逐张截出白底中文卡片，嵌进 xmind 的就是这个样式。Newman 原生 `report-<env>.html` 保留作兼容存档（旧 panel 切图路径仍可回退）。
>
> **阶段 HTML 是独立轻量入口**：不需要 `test_cases.tested.md` / `newman-report.json` / `test_cases.tested.xmind`，不生成 xmind / 截图，不需要 Playwright，本地 `baseUrl` 直接放行。用户只要 HTML 时用这个，别绕 B→C→D。

AI 只会在三个地方停下来问你：

1. **门 1**：用例写好后请你确认（起草的 `test_cases.md`、细化的 `cases.detailed.md`）
2. **门 2**：要截图时，**一开始**就问你要哪些环境，并请你在 `run_profiles.local.json` 填远程 `baseUrl` 和 token（**阶段 HTML 不适用**）。想一次出齐 test / pre / prod，就在这时把三个都填好；token 过期会在跑之前提示
3. **门 3**：Newman 有 FAIL 时，问你是否还要带着 FAIL 出 xmind / 截图

## 不用 AI，自己跑（阶段 B/C/D/HTML/REPORT）

```bash
SKILL=~/.claude/skills/api-test-cases   # 换成你的安装目录
WD=docs/orders

python3 $SKILL/tc2postman.py init --workdir $WD                    # 首次
python3 $SKILL/tc2postman.py run  --workdir $WD --stage b          # 重跑 → tested.md + test-report.html
python3 $SKILL/tc2postman.py run  --workdir $WD --stage c          # 出 xmind
python3 $SKILL/tc2postman.py run  --workdir $WD --stage d --only test   # 截图（先填 run_profiles.local.json）
python3 $SKILL/tc2postman.py run  --workdir $WD --stage html --only test # 只要 HTML → test-report-test.html
python3 $SKILL/tc2postman.py run  --workdir $WD --stage report     # 只重出统一报告（不跑测）
python3 $SKILL/tc2postman.py check --workdir $WD --stage html      # HTML 预检
```

- **Newman 有 FAIL**：`tested.md` 和统一 HTML 报告照样写出（含失败详情），但不会继续出 xmind / 截图。确实要带着 FAIL 继续，加 `--allow-fail`
- **环境选择**：`--only test,pre` 只跑列出的环境；不传则跑所有已填 `baseUrl` 的环境。漏掉了已填好凭证的环境，输出里会提醒
- **只要截图**：`run --stage html,shots --only test,pre --reuse`，一次跑完选中的环境并切图；阶段 B 刚跑过的环境直接用现成结果
- **本地地址**：阶段 D 默认拒绝 `127.0.0.1` / `localhost`（截图不能交付）；只是自己看的话加 `--allow-local`。**阶段 HTML 不需要 `--allow-local`**（不产出交付截图）
- **报告环境标签**：`--env-label "测试环境"` 会显示在报告右上角

### collection.json 和 environment.json

`gen_collection.py` 会生成两份，变量内容一致：Newman 只用 `collection.json`（不需要 `-e`）；`environment.json` 是给 Postman 桌面端导入、在 GUI 里切环境用的。要改默认值，只改 `gen_collection.py` 里的 `COLLECTION_VARIABLES`。

## 怎么跟 AI 说（复制即用）

**起草：接口还没开发，先根据 PRD 写用例**
```
按 api-test-cases skill，根据这份 PRD 写 test_cases.md，先不跑。
```

**起草：接口写好了，根据代码写用例**
```
按 api-test-cases skill，给 services/<模块> 这几个接口出冒烟用例。
```

**阶段 A：从零跑通**
```
按 api-test-cases skill，对 docs/orders/test_cases.md 走阶段 A：
先出 cases.detailed.md 给我确认，确认后再 gen_collection + newman，出 test_cases.tested.md。
```

**阶段 B：只重跑**
```
按 api-test-cases skill 重跑 docs/orders，更新 test_cases.tested.md。
```

**阶段 C：补 xmind**
```
按 api-test-cases skill 阶段 C，给 docs/orders 出 test_cases.tested.xmind。
```

**阶段 D：补截图**
```
按 api-test-cases skill 阶段 D，docs/orders 截测试环境（token 我已填在 run_profiles.local.json）。
```

**阶段 D 增量：只补预发布**
```
按 api-test-cases skill 阶段 D，docs/orders 只补 pre，保留已有的测试环境截图。
```

**只要 HTML 报告（最轻量）**
```
按 api-test-cases skill，对 docs/orders 走阶段 HTML：
只出 postman/test-report-test.html，不要 xmind、不要截图，用本地服务即可。
```

**重出统一报告（不跑测）**
```
按 api-test-cases skill，对 docs/orders 走阶段 REPORT，重新生成统一 HTML 报告。
```

**跨对话续跑**：告诉 AI 目录、当前阶段、本次目标即可，AI 会根据目录里的已有文件判断从哪一步开始。

## 本机依赖（一次性）

```bash
npx --yes -p newman -p newman-reporter-html newman --version   # 不要在 postman/ 下 npm install
pip install playwright && playwright install chromium          # 仅阶段 D 截图需要；HTML 报告 / 阶段 HTML / REPORT 都不需要
```
