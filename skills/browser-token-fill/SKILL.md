---
name: browser-token-fill
description: >-
  用用户自己的浏览器（公司账号已放行的 Chrome）登录 DataBrain 测试 / 预发布 / 正式环境，把 authorization 和 cookie
  写成 run_profiles.local.json 发给用户（点名目录时填进该目录），token 不经过对话。Use whenever run_profiles.local.json needs a token or cookie, or the
  user says 填 token / 更新 token / token 过期了 / 重新登录一下 / 填 cookie / 从浏览器拿登录态 / 填 run_profiles /
  帮我填 pre 环境, when tc2postman reports 远程环境需填 authorization 或 cookie, or when Newman gets 401 on a remote env.
  macOS only. Not for running the tests themselves (api-test-cases).
---

# 从浏览器填登录态

脚本打开一个**专用 Chrome 窗口**（独立用户目录，和用户日常的 Chrome 互不影响），用户在里面登录，
脚本自动从接口请求头里取出 `authorization` 和 `cookie` 写进 JSON，然后关掉窗口。登录没过期时不用任何操作。
专用窗口登录不了时，退回 `--manual`：在用户日常的 Chrome 里打开，由用户点 Copy as cURL。

## 凭证规则

- **不要读 `run_profiles.local.json` 的内容**（Read / cat / grep 都不行），里面是 token。看状态用 `status`，它只报长度和过期时间。
- 不要让用户把 token 贴到对话里。已经贴了，也不要复述或手动写进文件，照常走 `fill`。
- 登录、扫码、验证码都由用户自己做。除了本脚本，不要用浏览器工具去读 cookie、localStorage 或网络请求，也不要去解 Chrome 的加密存储。
- 登录页拒绝专用窗口时，改用 `--manual`，不要想办法绕过。
- 登录状态存在 `~/Library/Application Support/browser-token-fill/chrome`（含正式环境）。用户想清掉时，删这个目录即可，删前先跟用户确认。

## 流程

**用户没指定目录时：一次拿齐测试、预发布、正式三个环境，生成一份独立的 JSON 文件发给用户。**
不要写进任何项目目录，也不用问填哪个。用户点名了目录，才加 `--workdir` 改那个目录里的文件；点名了环境，才加 `--env`。

```bash
S=~/.claude/skills/browser-token-fill/scripts/fill_token.py
python3 $S fill                                      # 默认：三个环境 → output/run_profiles.local.json
python3 $S fill --workdir <业务测试目录> --env pre     # 用户点名了目录 / 环境时
python3 $S fill --manual                             # 专用窗口登录不了时
python3 $S status --check                            # 看长度和过期时间，并向服务器确认是否还有效；可加 --workdir
```

1. 确认没有别的 `fill` 在跑（用户重复触发时，继续等原来那个）。用 `run_in_background` 跑 `fill`，最多等 15 分钟，结束时会通知你。
2. 过十几秒看一次输出。已经全部写入就直接到第 3 步；还在等，说明需要登录，告诉用户在刚弹出的 Chrome 窗口里登录，登录完会自动继续。
   用 `--manual` 时改发这段：
   > 每个页面：⌥⌘I 打开 DevTools → Network，过滤框输入 `opinion_pc`（即 baseUrl 的最后一段）→ 刷新页面
   > → 右键任意一个请求 → Copy → Copy as cURL。顺序随意，复制完一个等一两秒再复制下一个，不用贴给我。
   `--manual` 第一次用时 macOS 会问是否允许控制 Chrome，不允许也能用，只是页面要自己关。
3. 收到结束通知后读输出，**用 SendUserFile 把 `output/run_profiles.local.json` 发给用户**，`display` 用 `attach`（不要 `render`，会把 token 显示在屏幕上）。
   不要读文件内容，也不要贴到对话里。指定了 `--workdir` 时不发文件，说明改了哪个文件即可。
4. 告诉用户每个环境的过期时间。写着"服务器已确认"才能说登录有效；写着"未能向服务器确认"的，如实说没确认。
5. 提醒用户：文件里有正式环境的登录态，`tc2postman run --stage html|d` 不带 `--only` 会连正式环境一起跑。你自己跑测时一律带 `--only`。
   `tc2postman` 可以用 `--profiles <这个文件的绝对路径>` 直接读它，不用复制进项目。

**登录过期**：页面跳到登录页时，用户照常登录即可（`--manual` 时登录后再复制），命令一直在等。拿到的 token 已过期，或服务器不认（401、跳去登录页），
脚本不会写入，会提示重新登录。

**关页面**：专用窗口结束时总会关掉。`--manual` 全部填完后只关本次打开的标签页，用户自己的标签页不动。超时没填完时页面保留，方便继续登录。

**本机同时跑着自动化的 Chrome 时**（Playwright 等，命令行带 `--user-data-dir`）：脚本只用用户自己的 Chrome。
用户说没看到页面时，先查是不是开到了别的窗口，不要直接重跑。

**配置**：`config/environments.local.json` 放三个环境的域名（`origins`）、API 前缀（`api_prefix`）、要打开的页面（`page_path`，选一打开就会调接口的页面）和确认登录态用的只读接口（`check_path`），**不入库**；
仓库里只有带占位符的 `environments.example.json`。本机还没有这个文件时，复制 example，向用户要真实值再填，不要猜。
不要把真实域名写进本 skill 的其他文件。

## 出问题时

| 输出 | 处理 |
|------|------|
| 复制的是 xx 的请求，还需要 yy | 选错了请求，让用户按过滤词重选；命令还在等，不用重跑 |
| 服务器不认这个登录态 | 让用户在该页面退出重登、刷新，再复制一次；命令还在等，不用重跑 |
| 超时 | 已拿到的环境留在文件里，用 `--env` 只重跑剩下的；没拿到的可能还是上次的旧登录态，用 `status --check` 看清再说 |
| 缺少 origins 或 api_prefix / 配置里也没有它的域名 | 补 `config/environments.local.json`；只填一次的环境用 `--env <环境> --base-url https://<host>/api/v1/opinion_pc` |
| 专用 Chrome 窗口被关闭或没能启动 | 用户关了窗口就重跑；已有一个专用窗口开着就先关掉它 |
| 打不开浏览器 | `--manual --browser Safari` 等，填 macOS 应用名 |
| 没有被 .gitignore 忽略 | 先把文件名加进该目录的 `.gitignore`，再继续 |

`fill` 会把 `authorization` 和 `cookie` 一起替换：请求里没有 cookie，文件里的旧 cookie 也会清空。
