---
name: api-test-cases
description: 接口测试从写用例到出报告：根据 PRD 或接口代码起草 test_cases.md，转成可执行的 Postman collection.json，用 Newman 跑测并写出 test_cases.tested.md；自动产出统一风格的单文件 HTML 测试用例报告；可选生成已跑测 xmind，并嵌入多环境 Newman 报告截图；支持一键只出 HTML 报告。当用户说「写测试用例」「给这个 PRD 写测试用例」「测试先行」「给这几个接口出冒烟用例」「转 postman」「跑 newman」「重新跑一下」「出测试报告」「出个 xmind」「xmind 带报告截图」「补截图」「只补 pre 环境」「检查 detailed 与 collection 同步」「只要 html」「出个 html」「跑个报告」「统一报告」「重出报告」，或提到阶段 A/B/C/D/HTML/REPORT 时使用。Drafts test_cases.md from a PRD or API code, converts it into a Postman collection, runs Newman, writes test_cases.tested.md and a styled standalone HTML test report, optionally builds a tested xmind with multi-env report screenshots (needs remote baseUrl + token in run_profiles.local.json), or produces a standalone HTML report via --stage html.
---

# api-test-cases

（PRD / 接口代码 →）`test_cases.md` → `cases.detailed.md` → `gen_collection.py` → Newman → `test_cases.tested.md` + **`postman/test-report.html`（统一报告）**；可选 tested xmind 与多环境报告截图。

> **统一报告**：`postman/test-report.html` 是给人看的**主交付物**——单文件、白色浅色主题、中文、可按状态/分组/关键词筛选、用例卡片可展开看请求体/断言明细/响应体。阶段 B 跑完自动生成，`--stage report` 可独立重生成（不跑测）。
>
> **只要 HTML 报告**：用独立轻量入口 `--stage html`，产出 `postman/test-report-<env>.html`，**不依赖 B/C 产物、不生成 xmind / 截图**。
>
> Newman 原生 `postman/report-<env>.html` 仍保留作**兼容存档**。阶段 D 的截图源已切换为统一风格报告：`capture_newman_report_shots.py` 优先按 `.step` 元素切出白底中文卡片图，找不到时才回退到原生 Bootstrap panel。

> 人类速读 / 跟 AI 怎么说 / 跨对话续跑 → [README.md](README.md)　·　断言与拆分规则 / 报告设计 → [reference.md](reference.md)　·　从 PRD 或代码写用例 → [references/case-drafting.md](references/case-drafting.md)

## 阶段与触发

根据业务目录**已有文件**判断从哪一步切入，不要重复生成已有产物。

| 用户说 | 阶段 | 前置文件 | 行为 |
|--------|------|----------|------|
| 给这个 PRD 写测试用例 / 测试先行 / 给这几个接口出冒烟用例（只要用例，不跑） | 起草 | PRD 或接口代码 | 按 [case-drafting.md](references/case-drafting.md) 选视角 → 写 `test_cases.md` → **门 1** → 停；用户要跑再进 A |
| 转 postman / 跑 newman / 出测试报告 | A | `test_cases.md`（没有就先起草，见门 1） | 读用例 + 代码 → 写 `cases.detailed.md`（**默认精简冒烟 15–20 条**） → **门 1**（要截图的，**门 2 的环境清单在这里一起问**）→ `init` → 完整读一遍生成的 `gen_collection.py` 再改 → `check --stage sync` → `run --stage b --gen-first` |
| 重新跑一下 / 只重跑 | B | `postman/collection.json` | `run --stage b` → `tested.md` + **自动出 `postman/test-report.html`** |
| 出个 xmind | C | `test_cases.tested.md` + `newman-report.json` | `run --stage c` |
| xmind 带报告截图 / 补截图 / 只补 pre | D | `test_cases.tested.xmind` | **门 2** → `run --stage d --only <env>` → 统一报告**新样式卡片截图**嵌进 xmind（`--reuse` 可复用阶段 B 报告） |
| 只要截图（不要 xmind） | SHOTS | 选中环境各自跑出来的报告 | **门 2** → 还没跑过的环境用 `run --stage html,shots --only test,pre --reuse` 一次跑完（阶段 B 刚跑过的 test 不会重跑）；都跑过了用 `run --stage shots --only test,pre` → 切图到 `postman/screenshots/<env>/`，**不生成 xmind**，单独 shots 不重跑 Newman |
| 只要 HTML / 出个 html / 跑个报告 | HTML | `postman/collection.json` | `check --stage html` → `run --stage html [--only <env>]` → `postman/test-report-<env>.html`；**不依赖 B/C 产物**，不生成 xmind / 截图 |
| 重出报告 / 统一报告 / 改了报告样式 | REPORT | `postman/newman-report.json` | `run --stage report [--env-label ...]` → 重生成 `postman/test-report.html`，**不跑测** |
| 检查 detailed 与 collection 同步 | sync | `cases.detailed.md` | `check --stage sync` |

**三个出 HTML 的入口别混用**：

- 刚跑完阶段 B、报告已有，只是要加环境标签或换样式 → `--stage report --env-label 预发布`，**不重跑**
- 要某环境的新结果（还没跑过，或数据变了）→ `--stage html --only <env>`，**会重跑 Newman**
- 阶段 B 刚跑过 test，还要 test + pre 两份 → `--stage html --only test,pre --reuse`，test 直接用阶段 B 的结果，只跑 pre
- 用户说「只要 html」通常是不要 xmind / 截图，不是要重跑；B 刚跑过就先用 REPORT

## 门控（唯一出处，其他文档只链接这里）

**门 1 · 用例确认**：起草的 `test_cases.md` 要给用户确认；`cases.detailed.md` 经用户确认后，才能写 `gen_collection.py` / 生成 collection。
- **默认条数档位（精简冒烟）**：15–20 条（单接口 2–4 条；能合并验证的同接口多维筛选/排序/分页合并到一条），除非用户明确要求全量回归。
- **无 `test_cases.md` 时的入口**：先按 [case-drafting.md](references/case-drafting.md) 起草，放在 `docs/<mod>/`。
  - **给的是代码**（如 `services/<mod>`）：读代码 + API 文档，起草精简版 `test_cases.md` + `cases.detailed.md`，一并请用户确认。用户只要用例、不跑时，只写 `test_cases.md`。
  - **给的是 PRD，接口还没开发**：只写 `test_cases.md`，确认后停下。没有接口就写不出 path 和断言，不要编；接口开发完再进阶段 A。

**门 2 · 环境与凭证（阶段 D / SHOTS）**
1. **先定环境清单，再开始跑**。先 `init`，再跑 `check --stage html`（不带 `--only`；这时报缺 collection 是正常的），看哪些环境现在就能跑；再看有没有现成的登录态（只报长度和过期时间，不用加载 `browser-token-fill` 的说明）：
   `python3 $SKILL/../browser-token-fill/scripts/fill_token.py status --check`
   服务器确认有效、而且显示的 `baseUrl` 前缀就是本模块的（别的模块的登录态不能用），就在后面所有 `check` / `run` 上加 `--profiles $SKILL/../browser-token-fill/output/run_profiles.local.json`，不用重新登录，也不用复制进项目。文件里有正式环境，`run` **必须带 `--only`**。
   然后问用户本次要哪些，选项写成「测试 + 预发布」「只要测试」「三个都要」，默认推荐已经能跑的那一组。用户已经点名环境的不用再问。
2. 选中但没填、或预检报「已过期」的环境，请用户在 `run_profiles.local.json` 里填**远程** `baseUrl`（完整 API 前缀）和 `authorization` 或 `cookie`，也可以用 `browser-token-fill` skill 重新登录带入。等用户填的时候继续写用例和断言。AI 不得猜测 token，也不要去别的业务目录复制旧 token（一天左右就过期，只会得到 401）。用户说先不填的环境（常见是 prod），在回复里写明这几个环境本次没跑
3. **选中的环境一次跑完，不要分轮**：出 xmind 用 `run --stage d --only test,pre`，只要截图用 `run --stage html,shots --only test,pre --reuse`。预检已经内置：没填、占位符、本地地址、缺凭证、token 过期都会直接报错退出
4. 输出里出现「凭证已填好但不在 --only 里」或结尾的 `📌 … 没跑`，说明漏了环境。用户没明确说不要的，先问再收尾

> **门 2 不适用于阶段 HTML**：HTML 模式不产出「可交付截图」，本地 `baseUrl` 视为阶段 B 同款自测，CLI 自动放宽本地地址拦截（**不需要** `--allow-local`）；远程地址仍要求 `authorization` / `cookie`。门 1 / 门 3 仍适用。

**门 3 · 有 FAIL 是否继续**：Newman 没有全部通过时，CLI 默认停在出 xmind / 截图之前（`tested.md`、**统一 HTML 报告**和 `report-*.html` 照常保留，方便排查）。要带着 FAIL 继续，必须**先问用户**，同意后才能加 `--allow-fail`。阶段 HTML 同样默认中止，但 HTML 报告已保留。

- 汇报 FAIL 时**分开说用例数和断言数**（如「16 条用例 5 条 FAIL；29 条断言 24 过 5 败」），别把两种口径混成一个比例。
- **FAIL 是环境数据不同造成的**（HTTP 200、`code=0`，只是列表为空、卡片 ID 不存在）时，**不要改共用 fixture**：`gen_collection.py` / `cases.detailed.md` 里的默认值是别的环境（通常 test）校准过的，改了那边会挂。做法是在 `fixtures.env.json` 里给这个环境写覆盖值（见下节），用例里还写死的值先改成变量。改完后，凡是之前跑过、这次又动了用例的环境，都要重跑一遍；跑不了的环境要在回复里明确说「未回归」。

## 按环境的 fixture：`fixtures.env.json`

业务目录下可选文件，**提交 git**（不含凭证）。键是环境 id，值是 collection 变量覆盖：

```json
{
  "_readme": "各环境数据不同的 fixture；默认值在 gen_collection.py 的 COLLECTION_VARIABLES",
  "pre": { "known_item_id": "ITEM_0001", "default_category": "books" }
}
```

- 跑某环境时，CLI 把该环境的覆盖值和 `run_profiles` 的 baseUrl / 凭证一起用 `newman --env-var` 注入，B / HTML / D 阶段都生效，日志会打印 `🧪 [pre] fixtures.env.json 覆盖 N 个变量`。没有条目的环境用默认值。
- **变量要这样引用才能被覆盖**：请求体和 URL 里写 `{{known_item_id}}`，脚本里写 `pm.variables.get('known_item_id')`。`pm.collectionVariables.get` 只读 collection 作用域，**读不到覆盖值**。
- `check --stage b`（以及 html / d）会校验三件事：变量名在不在 `COLLECTION_VARIABLES` 里、有没有误写 baseUrl 或凭证、有没有用 `pm.collectionVariables.get` 读被覆盖的变量。
- 挑 fixture 前，先用该环境的真实接口确认数据确实存在，再写进来。

## run_profiles.local.json（含 token，不提交）

由 `init` 生成。`profiles[]` 每项是一个环境：`id`（test / pre / prod，也是 `--only` 用的值）、`label`、`xmind_slot`、`baseUrl`（完整 API 前缀，如 `https://host/api/v1/orders`）、`authorization` 或 `cookie` 二选一。

- 怎么选环境：见下方「环境选择只有一条规则」。
- 判断某个环境能不能跑，直接跑 `check --stage b|html|d --only <env>`，**不用读源码**。
- 本地服务没起（`curl` 探 baseUrl 不通）时，先问用户用哪个远程环境，不要直接跑 Newman。

> `--allow-fail` 和 `--allow-local`（允许本地地址截图，产物不能交付）都属于越过门的开关，**未经用户明确同意不得添加**。

## 命令

`SKILL` = 本 skill 目录；`WD` = 业务测试目录。

```bash
python3 $SKILL/tc2postman.py init  --workdir $WD [--prefix /api/v1/orders]  # 生成 gen_collection.py、run_profiles.local.json（自动探测仓库前缀）、.gitignore
python3 $SKILL/tc2postman.py check --workdir $WD --stage sync      # detailed ↔ gen_collection.py 防漂移 + 断言脚本查未定义变量（不用先生成 collection.json）
python3 $SKILL/tc2postman.py run   --workdir $WD --stage b --gen-first   # gen_collection → newman → tested.md + test-report.html
python3 $SKILL/tc2postman.py run   --workdir $WD --stage c         # newman_to_xmind → tested.xmind（零 AI）
python3 $SKILL/tc2postman.py run   --workdir $WD --stage d --only test [--reuse] # 多环境截图 → tested.report.xmind（--reuse 可复用阶段 B 报告）
python3 $SKILL/tc2postman.py run   --workdir $WD --stage d --only pre    # 增量补环境，已有截图保留
python3 $SKILL/tc2postman.py run   --workdir $WD --stage b,c,d --only test

# 只要截图（不出 xmind）
python3 $SKILL/tc2postman.py run   --workdir $WD --stage html,shots --only test,pre --reuse  # 选中环境一次跑完并切图
python3 $SKILL/tc2postman.py run   --workdir $WD --stage shots --only test,pre       # 报告都已有：只切图，不重跑 Newman

# 统一 HTML 报告（人读主交付物）
python3 $SKILL/tc2postman.py run   --workdir $WD --stage report          # 只重生成 test-report.html，不跑测
python3 $SKILL/tc2postman.py run   --workdir $WD --stage report --env-label "测试环境"
python3 $SKILL/tc2postman.py check --workdir $WD --stage report          # 预检：newman-report.json

# 只要 HTML：独立轻量入口，不需要 B/C 产物，不生成 xmind / 截图
python3 $SKILL/tc2postman.py check --workdir $WD --stage html            # 预检：collection + 可用环境
python3 $SKILL/tc2postman.py run   --workdir $WD --stage html --only test # → postman/test-report-test.html
python3 $SKILL/tc2postman.py run   --workdir $WD --stage html            # 所有已填 baseUrl 的环境各出一份
```

常用开关：`--reuse`（跳过已有产物；HTML 阶段只复用阶段 B 的结果，且 `baseUrl` 相同、之后没改过用例和 fixture 才复用）、`--skip-newman`（复用已有 HTML）、`--env-label`（报告环境标签）、`--allow-fail` / `--allow-local`（见门控）。

**环境选择只有一条规则**：传了 `--only` 就只跑列出的环境；不传就跑所有已填 `baseUrl` 的环境。阶段 B 只跑一个环境：`--only` 里有 `test` 就用 `test`，否则取第一个可用的。阶段 HTML / SHOTS 与 D 一致。

**截图不会跨环境借报告**：`newman-report.json`（阶段 B）文件名不带环境，SHOTS / D 按报告里记录的 `baseUrl` 核对，是同一个环境才复用；不是就报错，按提示先跑 `--stage html --only <env>`。

依赖：`npx`（Node）；阶段 D 还需要 `pip install playwright && playwright install chromium`。**统一 HTML 报告与阶段 HTML 都不需要 Playwright**（报告为单文件静态 HTML，浏览器直接打开）。

## 边界

- 不改用户已有的 `test_cases.md`；结果写 `test_cases.tested.md`
- 截图切到 `postman/screenshots/<env>/` 就结束，不负责把截图或结果填到线上文档
- 默认不出 xmind、不截图；xmind 只从跑测结果生成，没跑过的用例不出 xmind
- 只产出用例文档和 Postman 集合，不写 `_test.go` 这类单元测试代码
- **统一报告是唯一的人读 HTML 交付物，也是阶段 D 的截图源**：`postman/test-report.html`（B/REPORT）、`postman/test-report-<env>.html`（HTML/D 阶段）。截图脚本从它按 `.step` 每个 step 切一张白底中文卡片图；Newman 原生 `report-<env>.html` 仅兼容存档
- **阶段 HTML 是独立轻量入口**：只写 HTML 报告，不改写 `test_cases.tested.md` / xmind / 截图，也不要求 B/C 产物；要这些仍走 B/C/D
- `scripts/` 只用 `--workdir` 调用，**禁止**拷到业务目录；不在 `postman/` 下 `npm install`（用 `npx -p newman`）
- 必提交 git：`cases.detailed.md`、`gen_collection.py`（Newman 断言真相源），以及存在时的 `fixtures.env.json`。其余均可再生成，见 [reference.md](reference.md#文件与版本管理)
- 开始干活时读本文件就够了，`README.md` 是写给人看的，`tc2postman.py` 源码出问题时再看
