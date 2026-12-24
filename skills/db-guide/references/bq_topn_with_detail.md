# BigQuery Top-N + 详情：一段 SQL 方案

针对"列表每行要展示 Top N 个关联记录 + 每个记录的详情字段（不只是 id）"的场景，避免在 Go 层做 N+1 并发查询。

适用场景举例：
- trend 列表每行展示 Top 3 关联素材的缩略图 / 时长 / 渠道
- 游戏概览每行展示 Top 5 评论用户 + 评论内容
- hashtag 列表每行展示 Top 10 视频 + 播放量

---

## 方案概览

**核心思路**：在 GROUP BY 主键所在 CTE 里用 `ARRAY_AGG(STRUCT(...) ORDER BY ... LIMIT N)` 聚合出一个结构数组；主查询用 `TO_JSON_STRING()` 序列化为字符串下发给 Go 层，Go 层再 JSON 反序列化。

**跟 QUALIFY 的区别**：
- QUALIFY 适合"表本身就是 Top-N 的结果"（每行是 trend × video × day）
- `ARRAY_AGG STRUCT` 适合"主表每行要附带一个 Top-N 子集合"（trend 主表 + 每 trend 的 Top 3 video）

---

## SQL 模板

```sql
WITH trend_base_distinct AS (
    -- trend 主表，url_list 是每个 trend 关联的全部 url（ARRAY<STRING>）
    SELECT game_id, topic, source_type, url_list FROM ...
),
mat_agg_current AS (
    -- 素材层按 video_url 预聚合：cover / video_duration / channel / impressions ...
    SELECT video_url, ANY_VALUE(cover) AS cover, ANY_VALUE(video_duration) AS video_duration,
           ANY_VALUE(channel) AS channel, SUM(SAFE_CAST(impression_number AS INT64)) AS impressions
    FROM `project.dataset.material` WHERE ...
    GROUP BY video_url
),
top_creatives AS (
    SELECT
        tb.game_id, tb.topic, tb.source_type,
        ARRAY_AGG(
            STRUCT(
                u                                    AS video_url,
                m.cover                              AS thumbnail,
                SAFE_CAST(m.video_duration AS INT64) AS video_duration,
                m.channel                            AS channel
            )
            ORDER BY m.impressions DESC
            LIMIT 3
        ) AS top_related_creatives
    FROM trend_base_distinct tb,
         UNNEST(tb.url_list) AS u            -- 拆开 trend 名下的 url 列表
    INNER JOIN mat_agg_current m ON m.video_url = u
    GROUP BY tb.game_id, tb.topic, tb.source_type
)
SELECT
    tb.*,
    TO_JSON_STRING(t.top_related_creatives) AS top_related_creatives   -- 关键：序列化为 JSON 字符串下发
FROM trend_base_distinct tb
LEFT JOIN top_creatives t USING (game_id, topic, source_type)
```

---

## Go 层解析

BQSelect 返回的 `top_related_creatives` 是 JSON 字符串，用 `json.Number` 兼容"数字字段被序列化成 number 或 string 两种情况"：

```go
func parseTopRelatedCreatives(c *gin.Context, raw string) []response.TopCreativeBrief {
    if raw == "" || raw == "null" {
        return []response.TopCreativeBrief{}
    }
    // json.Number 兼容两种：BQ 通常下发真实数字（34），但 INT64 超大值时会变字符串（"9223372036854775807"）
    var parsed []struct {
        VideoURL      string      `json:"video_url"`
        Thumbnail     string      `json:"thumbnail"`
        VideoDuration json.Number `json:"video_duration"`
        Channel       string      `json:"channel"`
    }
    if err := json.Unmarshal([]byte(raw), &parsed); err != nil {
        logging.WarnF(c, "[FuncName] parse top_related_creatives err=%v raw=%s", err, raw)
        return []response.TopCreativeBrief{}
    }
    out := make([]response.TopCreativeBrief, 0, len(parsed))
    for _, p := range parsed {
        out = append(out, response.TopCreativeBrief{
            VideoURL:      p.VideoURL,
            Thumbnail:     p.Thumbnail,
            VideoDuration: utils.ParseInt64(p.VideoDuration.String()),
            Channel:       p.Channel,
        })
    }
    return out
}
```

**为什么用 `json.Number`**：BigQuery JSON 序列化 INT64 时，`< 2^53` 用数字（JSON 规范允许），`≥ 2^53` 用字符串（避免 JS 精度丢失）。`json.Number` 同时解析两种。

---

## 性能实测

**creative_trends 实测（4 个 CTE + 双 mat_agg + top_creatives + 2 层 JOIN + UNNEST）**：

| 场景 | material 扫描量 | 总耗时 |
|------|----------------|--------|
| 14 天时间窗口 | 40 MB | ~1.2s |
| 3 个月时间窗口 | 40 MB | ~1.5s |
| 1 年时间窗口 | 40 MB | ~2s |

**关键结论**：
- BigQuery 优化器会**合并多次引用同一表的 mat_agg CTE 扫描**（当期 + 环比引用同一 material 表，扫描量不叠加）
- `ARRAY_AGG + ORDER BY + LIMIT 3` 在大 GROUP 下也很快，**不需要专门为 Top-N 再建单独的索引 / 分区**

---

## 常见陷阱

### 陷阱 1：死字段风险

如果 SQL 里 `ARRAY_AGG STRUCT` 下发了某字段，但 Go 响应结构 `omit` 掉了（比如上游数据大量为 0 干脆不展示），**字段会输出为 `0` 的假值**，前端会困惑。

修复：要么 SQL 里不下发该字段，要么响应结构删字段。两边必须同步。

### 陷阱 2：TO_JSON_STRING 结果太大

单行 JSON 字符串太大（如 Top 100 + 每个 struct 10 个字段）会让 BQSelect 返回很慢。建议：
- Top-N 的 N 控制在 10 以内
- STRUCT 字段控制在 5 个以内
- 如果前端要全量详情，改用独立接口（参考 creative_trends 的 `/related_creatives`）

### 陷阱 3：GROUP BY 主键里不能漏字段

`ARRAY_AGG STRUCT` 里引用的非聚合字段必须都在 GROUP BY 里或来自已 GROUP 的子表。上面模板里 `m.cover / m.video_duration / m.channel` 能直接用是因为 `mat_agg_current` 已经按 `video_url` GROUP 过。

---

## 适用性决策

| 场景 | 推荐方案 |
|------|---------|
| 列表每行要展示 N 个关联子项 + 每个子项的详情（N ≤ 10）| **本模式**（ARRAY_AGG STRUCT）|
| 只要关联 id 列表，不需要详情 | `ARRAY_AGG(id ORDER BY ... LIMIT N)` 简化版 |
| 子项数量 > 10 或详情字段 > 10 个 | 独立接口 + 按主键查 |
| 子项独立于主查询的 filter | 独立 2 次 BQ 查询 + Go 层并发 |
