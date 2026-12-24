# marketing：表和数据

## 数据上的坑

- **快照表算日均**：`dwd_aix_gd_analysis_stats` 每天一行存量值，统一用 `ROUND(SAFE_DIVIDE(SUM(value), COUNT(DISTINCT date)), 0)`，不分单天、多天两套写法。
- **ARRAY 列**：驱动返回的是逗号拼接的字符串，要拆成数组再返回；筛选用 `EXISTS(SELECT 1 FROM UNNEST(col) AS x WHERE ...)`，任一命中即返回。
- **成对的 ARRAY 列顺序不一定对应**（`meme_type` 和 `meme_type_zh`），中文名查维表，不能按下标取。
- **未分类 / 未分级**：给前端一个明确的标记值（`__unknown__`、`unrated`），后端拆出来用 `IS NULL` 匹配。`NULL IN (...)` 永远不成立。
- **热梗标题**：视频表的 `meme_title` 可能是英文也可能是中文，先在 CTE 里 JOIN 热梗表归一成 `title`，下游都用等值匹配。
- **各渠道视频、话题的表和字段不同**，所以按渠道拆接口（`/x/list`、`/bilibili/list`、`/douyin/list`），不要硬合成一个。
- 慢在 JOIN 大表或全表去重时，先问数据侧能不能给一张小表（例如 `dim_event_cluster_game`），再考虑自己做缓存。
