# PC：页面、权限、导出

## 页面可见性

菜单 `listMenu` 和 `page_components` / `page_components/batch` / `page_component_list` 必须用同一套规则。现在逻辑分散在 `services/global/list_menu.go` 和 `page_components.go`，改一处要对照另一处（抽成公共函数的改动在 2026-11 做过，但没有合入 `online` / `master`）。只改一处会出现"菜单不显示，但组件接口返回了"。
规则里有白名单，查询失败时不能默认全部可见。

组件配置（`t_opinion_pc_page_component`）：
- `component_key` 要和前端文档一致，前端靠它绑定。
- 纯交互控件、写操作、下载、GPT 生成类接口不作为组件。
- 用户会自己执行 SQL。要给所有环境用的 SQL 和测试专用的 SQL 分开，测试专用的不留。

## 权限

大部分游戏接口走权限快照，不是实时查库。改权限判断时，单个游戏的实时查询和快照的口径必须一致。
竞品、`admin_game`、用户组、`t_user_game` 的关系容易搞错。改之前对照产品原话，并写出"谁在什么情况下能看到"。

## 导出

- 长数字 ID（SteamId 等）必须按文本写，否则精度丢失。
- `NaN` / `Inf` 会让 Excel 打不开或弹窗。
- 后端下载的表头要和前端下载对齐，手游和 PC/主机列不同，用真实文件对比。
