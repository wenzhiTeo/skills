---
name: wecom-sheet-fill
description: 往企业微信文档（doc.weixin.qq.com）在线表格里逐格写文字、勾选复选框、插入单元格图片，每格写完都回读核对。用于把测试用例描述、跑测结果截图（如 api-test-cases 阶段 D 的 Newman 报告截图）、各环境勾选状态填进线上自测表。当用户说「把截图放到线上文档 / 企业微信表格」「填自测表」「B 列写描述、D 列贴测试环境截图」「勾上 Test 列」时使用。
---

# wecom-sheet-fill

把一份清单（哪个单元格 → 写什么 / 勾不勾 / 插哪张图）逐格填进企业微信在线表格。
一次只动一格，每格都核对；任何一格失败就停下报告，**重跑同一份清单会自动跳过已完成的格子**。

脚本：[scripts/fill_sheet.py](scripts/fill_sheet.py)　·　从 `api-test-cases` 一键生成清单：[scripts/make_plan.py](scripts/make_plan.py)

## 前置（只做一次）

```bash
playwright-cli -s=wxdoc open "<表格链接>" --headed --persistent
```

用户在弹出的窗口里用企业微信扫码登录。登录状态存在持久化 profile 里，之后不用再扫。
脚本报「会话 wxdoc 没打开」就是这一步没做或窗口被关了，重新运行上面的命令。
内置浏览器（Claude Browser）和这个窗口登录不互通，且不能上传本地文件，**插图只能走 playwright-cli**。

## 流程

**先确认这次要填哪些环境的列，再生成 plan**。多个环境放进同一份 plan（`--env test,pre`），预览和写入各跑一次；分环境跑两轮会把加载、预览、补复选框都重复一遍。用户没说要填哪些环境就先问；某个环境还没有截图，就先问用户是补跑还是这几列留空。

1. **读表**（优先用内置 `inspect` 子命令，一步读表头 + 定位首个空行 + 检查复选框状态）：
   ```bash
   python3 $SKILL/scripts/fill_sheet.py inspect "<表格链接>" --screenshot /abs/path/inspect.png
   ```
   - 典型结构：A 需求名称、B 功能点/描述、C Test 勾选、D Test 截图、E/F Pre、G/H Pro。
   - **新需求**：整块写进 inspect 找到的首个空行，已有别人内容的行不要动。
   - **已有需求补 pre / prod 列**（最常见）：用例行已经在表里，`inspect` 的「首个空行」对这种情况没用。直接用下面 `make_plan.py --locate`，它会按 B 列的 `[step id]` 自动找到每条用例所在的行，**不要手写 run_js 去逐格扫**。
2. **生成 plan.json**（放在 scratchpad 或业务目录，不要放进 skill 目录）：
   - **推荐（对接 `api-test-cases`）**：用 `make_plan.py` 一键生成（自动按 `test→C/D`、`pre→E/F`、`prod→G/H` 映射列、按「文字 → 勾选 → 图片」排序、自动写入 `checkbox_ranges`）：
     ```bash
     python3 $SKILL/scripts/make_plan.py \
       --workdir docs/<模块> --env test \
       --url "<表格链接>" --start-row 76 \
       --title "【项目名】需求名称" \
       --out /abs/path/plan.json
     ```
     几个环境都要填就写 `--env test,pre`（或 `test,pre,prod`），列各归各的。以后单独补 `pre`/`prod` 用 `--env pre`（跳过 A/B 描述，只填 E/F 或 G/H），行号用下面的 `--locate` 找。
   - **已有行补列**：**一律用 `--locate`，不要凭「从第 N 行起连续」手填行号**（中间插过行就会写错行）。把 `--start-row` 换成 `--locate`，再用 `--block` 给出 A 列需求名称里的关键字：
     ```bash
     python3 $SKILL/scripts/make_plan.py \
       --workdir docs/<模块> --env pre \
       --url "<表格链接>" --locate --block "需求关键字" \
       --out /abs/path/plan.json
     ```
     脚本会读线上表格（需要 wxdoc 会话已登录），打印 `C-01→5，C-02→6…`。行不必连续，`checkbox_ranges` 按连续段自动拆分。
     有找不到的 step，或同一个 step id 出现在多行（不同需求的用例都叫 `[C-01]` 时常见，所以**建议总是带 `--block`**），脚本会直接报错退出，不会猜。
   - 截图来源：`api-test-cases` 的 `run --stage html,shots --only test,pre --reuse`；报告已有时只用 `--stage shots`，不重跑 Newman。
   - 手写格式示例：

   ```json
   {
     "url": "https://doc.weixin.qq.com/sheet/...",
     "checkbox_ranges": ["C76:C91"],
     "items": [
       {"cell": "B76", "text": "[T-01] 列表按 like_count 倒序"},
       {"cell": "C76", "check": true},
       {"cell": "D76", "image": "/abs/path/postman/screenshots/test/T-01.png"}
     ]
   }
   ```

   - `checkbox_ranges`（可选）：写入前自动为区间补「复选框」数据验证（已有则跳过）；也可运行 `fill_sheet.py plan.json --ensure-checkbox` 自动推断连续 `check` 区间
   - `text`：普通文字，`\n` 会变成单元格内换行
   - `check`：复选框，`true` 勾上 / `false` 取消
   - `image`：本地图片绝对路径（png/jpg/gif/webp），插为**单元格图片**
3. **预览**：`python3 fill_sheet.py plan.json --dry-run`，把每格现状（含复选框格式缺失告警）和计划动作给用户看，确认行号没错。
4. **写入**：`python3 fill_sheet.py plan.json`。耗时主要取决于图片数量，实测 9 张图加 9 个勾选约 165 秒（2026-12-23），图多时放后台跑；文字与勾选使用条件等待，图片上传后优先用画布非纯白像素采样快速验证（未检出时自动回退 `image_present` 兜底）。
5. **核对**：`python3 fill_sheet.py shots plan.json <输出目录>`，每个图片列的首、末两格各截一张，**逐张看过**再说填好了。一屏放不下 A–H 列，只截一张会漏掉右边的列（如 F 列的 Pre 截图）。

## 默认不覆盖

- 文字格已有不同内容 → 跳过；未勾选复选框（读出来是 `false`）视为空。
- 图片格已有内容（点「单元格图片」会弹「覆盖」确认）→ 点取消并跳过。
- 确实要替换时加 `--overwrite`，**先问用户**。

## 为什么这么做（实测结论，2026-11-19）

| 事项 | 结论 |
|---|---|
| 写文字 | 名称框 `input.bar-label` 跳转 → 点编辑栏 `div.formula-input` → 输入 → Enter（焦点会下移一行）→ **必须重新 `jump(ref)` 回原格**再回读（2026-12-08 修复漏跳导致 100% 误重试） |
| 复选框 | **往复选框格写 `true` 不会打勾**（存成文字，显示仍是空框，编辑栏却读出 `true`）。必须点格子中心；勾没勾只能看画布像素（中心有绿色）；判断该格**是否为复选框**看编辑栏是否为 `true`/`false`（普通空白格编辑栏为 `""`） |
| 插图与验证 | 「插入」页签 → `#toolbar-button-insert-cell-img` → 上传后优先用 `hasCellImagePixels()` 采样选框内缩 4px 区域非纯白像素（省去二次点「单元格图片」+ 覆盖确认弹窗），未检出时回退 `image_present()` |
| 空行自动补复选框 | 在 `plan.json` 写 `"checkbox_ranges": ["C76:C91"]` 或传 `--ensure-checkbox`，脚本自动框选区间 → 顶部「数据」页签 →「复选框」→ 确定（已有复选框则跳过） |
| 判断格子里有没有图 | 图片格的编辑栏是空的。用「点单元格图片 → 是否弹覆盖确认 → 点取消」判断 |
| 文件选择器卡住 | 打开后除了 `upload` 什么命令都不响应（reload/Escape 都不行）。脚本用「新开标签页打开表格 + 关掉旧标签页」恢复 |
| 清空格子 | 名称框输入区间（`B8:B9`）不会选中区间；跳转后焦点还在名称框，直接按 Delete 无效。要逐格：跳转 → 点一下 `.single-selection` 左上角让焦点回到表格 → Delete（对图片格同样有效）。复选框格用 `check: false`，别点它再 Delete |
| `run-code` 沙箱 | 没有 `process`、`performance`；浏览器全局要放进 `page.evaluate` |
| 空行没有复选框（2026-12-03） | 复选框是**单元格数据验证格式**，新空行不继承。批量补：名称框输入 `C44:C75`（实测**可以**选中区间）→「数据」页签 → 点 `button "复选框"` → 弹「设置数据验证」，确认范围/类型 → 确定。之后 `check` 才能点格子中心打勾 |
| 「插入」页签点不准（2026-12-03） | 页面有多个「插入」文字（顶部页签 + 「开始」工具栏下拉按钮），`getByText('插入').first()` 会点错；且存在渲染在屏幕外（`x ≈ -10000`）的同名按钮节点，Playwright 的 `visible` 过滤仍把它们算可见。脚本改为**按坐标点顶部页签**（`y < 110`）并按 `0 < x < 600` 筛真正在视口内的按钮 |
| 连续插图第二张必失败（2026-12-03） | 每插完一张，页面残留上传/覆盖确认状态，下一格点「单元格图片」既不弹文件选择器也不弹确认。`do_image` 改为**每格插图前 `reload` 一次**，实测可连续插入 30+ 张；配合上面的页签定位，一次跑完 32 张图 |
| 扫描时 `A2` 超时（2026-12-23） | 表头和需求名称可能是纵向合并格，跳到非左上角的格子时等不到名称框变成目标格号，5 秒超时。`scan_rows` 改为只看名称框：停在同列更靠上的格子就当合并格，按空处理 |
| 复选框列判断 | dry-run 里 `当前：☐` 只说明「中心没有绿色」，**不能证明该列是复选框**。空行若是纯空白格，`check` 会报「点击后勾选状态没变」——先按上面补数据验证 |

## 失败时

脚本停在哪一格就报哪一格，常见原因：

- `需要登录` → 让用户在 wxdoc 窗口扫码后重跑
- `名称框跳转失败` → 页面有弹窗/引导挡住，截图看一下，关掉后重跑
- `点击后勾选状态没变` → 这一格不是复选框列，检查 plan 的列号
- `上传后没检测到图片`，或插图时 `waitForFunction` 超时 → 脚本会先自动重试一次（日志里显示 `↻ 插图失败，自动重试一次`）。重试前会检查第一次是否其实已经插进去，插进去了就直接算成功。两次都失败才停下，这时直接重跑同一份 plan（已完成的格子会跳过）

## 与其他 skill 的关系

- 图片来源通常是 `api-test-cases` 阶段 SHOTS 或 D 产出的 `postman/screenshots/<env>/<step>.png`（`manifest.json` 里有 step → 文件名）。
