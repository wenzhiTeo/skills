# api-test-cases · 参考手册

> 流程、门控、命令 → [SKILL.md](SKILL.md)

## 文件与版本管理

| 文件 | 提交 git | 角色 |
|------|----------|------|
| `cases.detailed.md` | ✅ | 可执行规格（人读 + 门 1） |
| `gen_collection.py` | ✅ **必提交** | Newman 执行真相源（阶段 A 由 AI 产出；接口变更时重写） |
| `postman/collection.json` + `environment.json` | 可选 | 由 `gen_collection.py` 生成 |
| `test_cases.tested.md` | 可选 | 阶段 B 产物 |
| `postman/test-report.html` | ❌ | **统一 HTML 报告（人读主交付物）**，阶段 B 自动产出 / `--stage report` 重生成 |
| `postman/test-report-<env>.html` | ❌ | 阶段 HTML 的多环境统一报告 |
| `postman/newman-report.json` | ❌ | Newman 结构化结果，统一报告的数据源 |
| `postman/newman-report-<env>.json` | ❌ | 阶段 HTML 每环境的 Newman 结构化结果 |
| `postman/report-<env>.html` | ❌ | **Newman 原生报告**，仅兼容存档；旧 panel 切图路径仍可回退 |
| `test_cases.tested.xmind` / `*.tested.report.xmind` / `postman/screenshots/` | ❌ | 阶段 C/D 产物与运行时截图 |
| `run_profiles.local.json` | ❌ | 含 token（`init` 生成，已写入 `.gitignore`） |
| `fixtures.env.json` | ✅（有则提交） | 各环境 fixture 覆盖值，不含凭证 |

业务目录结构：

```
<tests_dir>/
├── test_cases.md
├── cases.detailed.md
├── gen_collection.py
├── run_profiles.local.json
├── test_cases.tested.md
├── test_cases.tested.xmind
└── postman/
    ├── collection.json
    ├── newman-report.json
    ├── test-report.html          ← 统一报告
    ├── test-report-<env>.html    ← 阶段 D 的截图源（新样式）
    └── report-<env>.html         ← Newman 原生（兼容存档）
```

## 统一 HTML 报告（样式与格式规范）

实现：`scripts/build_test_report.py`。输入 `newman-report.json`（必需）+ `test_cases.tested.md`（可选，提供章节 / 怎么测 / 期望）+ 可选环境标签，输出单文件 HTML。

**硬性约束**

- 单文件：内联 CSS/JS，**无任何外部资源**（字体、CDN、图片、网络请求），双击即可离线打开
- 白色 / 浅色主题，遵循「HTML 默认白色主题」配色：`--bg:#f7f8fa` `--panel:#ffffff` `--panel2:#f1f3f7` `--line:#e2e5eb` `--txt:#1a1d23` `--mut:#6b7280` `--acc:#2563eb` `--green:#16a34a` `--amber:#d97706` `--red:#dc2626` `--purple:#7c3aed` `--pink:#db2777`；状态边框用浅色变体 `#bbf7d0` / `#fde68a` / `#fecaca`
- 中文界面；深色字保证对比度；响应式（窄屏 KPI 2 列）；`@media print` 展开全部、隐藏工具条
- 不把完整响应体内嵌进 HTML（每 step 截断 2400 字符，请求体 1600 字符），报告控制在 ~150KB

**信息层级**

1. 顶栏：标题（从 `tested.md` 首行推断）、范围副标题、环境标签、生成时间
2. 状态横幅：全通过 / 有 FAIL / 有未跑 + 断言通过率大数字 + 进度条
3. 6 个 KPI：用例总数、断言通过率、断言失败、请求数、总耗时、最慢请求
4. 工具条（sticky）：状态筛选（全部/通过/失败）、分组下拉、关键词搜索、展开/收起全部、可见计数
5. 按 `tested.md` 章节分组的用例卡片：编号、标题、PASS/FAIL 徽章、断言数、耗时；**FAIL 用例默认展开**
6. 展开区：怎么测 / 期望 + 每个 step 的 method+URL、请求体（折叠）、断言逐条 ✓/✕（失败显示错误）、响应体（折叠）

**用例 ↔ step 映射**：复用 `_newman_parse.py` 的 `parse_cases_from_md()` / `summarize_steps()` / `base_case_id()`，用例状态取 `per_case[cid].failed_steps`，step 明细取 `executions` 中同名 item。

**降级**：无 `tested.md`（如阶段 HTML 的干净目录）时按 `per_case` 聚合成扁平「执行明细」分组，仍正确显示 15 条用例与全部 step。

**接入点**

| 入口 | 产出 | 说明 |
|------|------|------|
| `run --stage b` | `postman/test-report.html` | 写完 `tested.md` 后**自动**调用；无论 PASS/FAIL 都产出（门 3 排查用）；生成失败不阻断主流程 |
| `run --stage report` | `postman/test-report.html` | 只重生成报告，不跑测；用于改样式 / 改用例文字后刷新 |
| `run --stage html --only <env>` | `postman/test-report-<env>.html` | html-only 模式让 Newman 同时输出 `cli,html,json`，再用 `newman-report-<env>.json` 生成统一报告 |
| `run --stage d --only <env>` | `postman/test-report-<env>.html` + `postman/screenshots/<env>/*.png` | 阶段 D 也落 JSON 并生成统一报告，**截图改从它按 `.step` 切图**（白底中文卡片）；`--reuse` 或 `--skip-newman` 时可复用阶段 B 报告（仅当报告里的 `baseUrl` 就是这个环境） |
| `run --stage shots --only <env>` | `postman/screenshots/<env>/*.png` + `manifest.json` | 仅切图，复用该环境自己的 HTML 阶段报告，或同一环境更新的阶段 B 报告（按报告里的 `baseUrl` 核对），**不重跑 Newman、不生成 xmind** |

`capture_newman_report_shots.py` 双模式：优先识别 `div.step`（统一报告），找不到才回退 `div.panel.panel-default`（Newman 原生）。因此**截图与人读报告是同一套样式**。

## 阶段 HTML（轻量模式 · 只要报告）

只要一份 HTML 报告时用，不绕 B/C/D：

```bash
python3 $SKILL/tc2postman.py check --workdir $WD --stage html
python3 $SKILL/tc2postman.py run   --workdir $WD --stage html --only test
```

- **前置**：只有 `postman/collection.json` + `run_profiles.local.json` 里至少一个已填 `baseUrl` 的环境；**不需要** `test_cases.tested.md` / `newman-report.json` / `test_cases.tested.xmind`
- **产物**：`postman/test-report-<env>.html`（主报告）+ `postman/report-<env>.html`（原生，兼容存档）+ `postman/newman-report-<env>.json`；不写 `tested.md`、不生成 xmind、不截图、不嵌图
- **门 2 放宽**：HTML 不产出可交付截图 → 本地 `baseUrl` 直接放行（无需 `--allow-local`）；远程地址仍需 `authorization` / `cookie`
- **门 1 不适用**（不写用例）；**门 3 仍适用**（Newman 有 FAIL 默认中止，HTML 已保留）
- **不需要 Playwright**；`--skip-newman` 可复用已有 HTML；`--allow-fail` 仍须用户同意
- 实现：`tc2postman.py run_stage_html()` → `scripts/run_multi_env_report.py --html-only`（内部强制 `skip_capture/skip_inject`，预检 `allow_local=True`）

## run_profiles.local.json

```json
{ "id": "test", "label": "测试环境", "xmind_slot": "【测试环境】",
  "baseUrl": "https://<host>/api/v1/orders", "authorization": "Bearer …", "cookie": "" }
```

- `baseUrl` 填完整 API 前缀（如 `/api/v1/orders`）
- 还是空值或 `<占位符>` 的环境会被跳过；`--only` 点名了却没填 → 报错
- 旧文件里的 `enabled: false` 仍然有效（仅在不传 `--only` 时生效），新模板已不再需要这个字段

## 变量策略

- `gen_collection.py` 同时写 `collection.json` + `environment.json`（变量同步）
- Newman 不加 `-e`；`environment.json` 给 Postman GUI 用
- 切换环境：`run_profiles.local.json` 或 `--env-var baseUrl=...`
- 跨用例传值（跑测中写入的变量）：`pm.collectionVariables.set/get`
- **fixture（各环境数据可能不同的卡片 ID、筛选值）**：默认值放在 `COLLECTION_VARIABLES`，环境覆盖值放在 `fixtures.env.json`（见 [SKILL.md](SKILL.md) 的「按环境的 fixture」一节）。覆盖值通过 `--env-var` 注入 environment 作用域，所以**请求里写 `{{var}}`，脚本里用 `pm.variables.get('var')`**，不能用 `pm.collectionVariables.get`
- 用例和断言里**不要写死 fixture 字面量**（如 `to.eql('ITEM_xxx')`），一律走变量，否则换环境只能改代码

## 断言翻译（gen_collection）

每个 step：**happy() + 至多 1 个业务 `pm.test`**。15 条精简用例目标 35–45 条断言。

```javascript
pm.test('HTTP 200 + code=0', function() {
  pm.response.to.have.status(200);
  pm.expect(pm.response.json().code).to.eql(0);
});
const respList = pm.response.json().data.list;  // 勿用 const data
pm.test('业务断言', function() { pm.expect(...); });
```

- MANUAL：happy + `console.log`，用例名加 `[MANUAL]`
- 跨 step：`pm.collectionVariables.set/get`，命名 `<编号>_<用途>`
- 映射表见 [references/js-assertion-cookbook.md](references/js-assertion-cookbook.md)

## step 拆分

1 条精简用例 = 1 个 step，除非：分别调两次 / 多字段排序 / 跨用例传值 / 多步对账。默认冒烟目标 **15–20 个 step**（全量回归 25–35 个，超过 50 先停下确认）。

## cases.detailed.md

每条包含：原始期望、实现观察、curl、断言点。元信息：`{set_env}` `{get_env}` `{manual}` `{expect: code=4000}`

## 产物结构

- `test_cases.tested.md`：见 [references/tested-md-template.md](references/tested-md-template.md)
- `test_cases.tested.xmind`（阶段 C，`newman_to_xmind.py` 自动生成；输入为 `newman-report.json` + `tested.md` + 可选 `cases.detailed.md`）：

```
[编号] … ✅ PASS（X/Y）
├── 【用例详情】  期望 / 方法
├── 【测试环境】  待补截图 → 阶段 D 嵌入（多 step 用例嵌多张，PASS/FAIL 都保留）
├── 【预发布】
└── 【正式】
```

## 读代码清单

读哪些代码、各能得到什么用例 → [references/case-drafting.md](references/case-drafting.md#代码视角)

## 踩坑

1. 跳过门 1 直接出 collection
2. 不提交 `gen_collection.py`，却指望光靠 md 复现同样的断言
3. 手写大 JSON collection（应该用 `gen_collection.py` 生成）
4. `const data` 与 pm 沙箱冲突 → 改用 `respData` / `respList`
5. 断言爆炸（对全表 `forEach`）
6. 只要一份 HTML 却去跑阶段 D（被迫补 B/C 产物 + xmind + 截图）→ 用 `--stage html`
7. 只改了 `test-report*.html` 的样式、却没让截图链路跟着切 → 表格里仍是旧 Newman 英文面板图。阶段 D 现在默认从 `test-report-<env>.html` 切图；要改样式就改 `build_test_report.py`，报告与截图会同步
8. 只给 test 截图就收尾，回头再补 pre → 整轮返工。门 2 一开始定好环境清单，`--stage html,shots --only test,pre --reuse` 一次跑完
9. 断言里写错变量名 → 语法没错，`node --check` 查不出，要到 Newman 才报 ReferenceError。`check --stage sync` 会用 ESLint 提前报出来（首次要联网下载；跑不起来时只提示、不拦）
9. 把完整响应体塞进 HTML 报告 → 23MB JSON 会撑爆页面，必须截断

## 协作

- 上游：PRD 里的疑问用 `question-xmind` 做成跟进图
- 下游：FAIL 需要查数据时用 `db-query`
