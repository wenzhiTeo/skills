# BQ 行级计算 + 聚合 + 代表行 混合模式

> 📌 **[SUB-SKILL LOADED: bq_row_agg_top_feed_pattern]** - 已加载行级 + SUM + 代表行混合 SQL 模式

## 适用场景

一行视频 / 一条 trend 同时需要展示：
- **聚合 KPI**（如 `tweets_view = SUM(...)`）
- **代表行字段**（如"按 tweets_view 最高那条 feed 的 comment_uin / comment_time / video_cover"）
- **派生指标**（如 `engagement = 行级 4 项加和 + 负值兜底，再 SUM`）

典型表组合：`hot_clustering_video`（决定 video 集合）+ `feeds`（提供 feed 行级 KPI）。

## 三层 CTE 模板

```sql
WITH vid_feed_join AS (
    -- 第一层：单条 feed 行
    -- ① IFNULL 兜底 NULL；② 行级派生指标在这里算（如 engagement）
    SELECT
        v.game_id, v.video_url, v.title, v.channel_code, ...,
        v.comment_uin,
        FORMAT_DATETIME('%Y-%m-%d %H:%M:%S', v.comment_time) AS comment_time,
        IFNULL(JSON_EXTRACT_SCALAR(f.video_detail, '$.cover_image'), f.image) AS video_cover,
        IFNULL(f.tweets_view,    0) AS tweets_view,
        IFNULL(f.tweets_like,    0) AS tweets_like,
        IFNULL(f.tweets_reply,   0) AS tweets_reply,
        IFNULL(f.tweets_retweet, 0) AS tweets_retweet,
        IFNULL(f.tweets_unlike,  0) AS tweets_unlike,
        IFNULL(f.follower_number, 0) AS follower_number,
        CAST(IFNULL(JSON_EXTRACT_SCALAR(f.video_detail, '$.duration'), '0') AS INT64) AS duration,
        (CASE WHEN f.tweets_retweet >= 0 THEN f.tweets_retweet ELSE 0 END)
      + (CASE WHEN f.tweets_reply   >= 0 THEN f.tweets_reply   ELSE 0 END)
      + (CASE WHEN f.tweets_like    >= 0 THEN f.tweets_like    ELSE 0 END)
      + (CASE WHEN f.tweets_unlike  >= 0 THEN f.tweets_unlike  ELSE 0 END) AS engagement
    FROM (
        SELECT * FROM hot_clustering_video v WHERE ...
        QUALIFY ROW_NUMBER() OVER (PARTITION BY v.game_id, v.video_url ORDER BY v.comment_time DESC) = 1
    ) v
    LEFT JOIN feeds f
        ON f.unified_edition_id = v.game_id
       AND f.comment_uin        = v.comment_uin
       AND f.comment_time >= TIMESTAMP(?)
       AND f.comment_time <= TIMESTAMP(?)
),
agg AS (
    -- 第二层：按 video_url 聚合
    -- ① SUM 所有 KPI；② 代表行字段塞 ARRAY_AGG STRUCT，按 tweets_view DESC LIMIT 1 取第一条
    SELECT
        video_url,
        MAX(title) AS title, MAX(channel_code) AS channel_code, ...,
        SUM(tweets_view)    AS tweets_view,
        SUM(tweets_like)    AS tweets_like,
        SUM(tweets_reply)   AS tweets_reply,
        SUM(tweets_retweet) AS tweets_retweet,
        SUM(tweets_unlike)  AS tweets_unlike,
        SUM(engagement)     AS engagement,
        ARRAY_AGG(STRUCT(
            comment_uin     AS comment_uin,
            comment_time    AS comment_time,
            video_cover     AS video_cover,
            follower_number AS follower_number,
            duration        AS duration
        ) ORDER BY tweets_view DESC LIMIT 1)[OFFSET(0)] AS top_feed
    FROM vid_feed_join
    GROUP BY video_url
)
-- 第三层：外层 SELECT 把 STRUCT 字段拍平成顶层列，方便排序 / map 取值
SELECT
    video_url,
    title,
    top_feed.video_cover     AS video_cover,
    top_feed.comment_uin     AS comment_uin,
    top_feed.comment_time    AS comment_time,
    tweets_view, tweets_like, tweets_reply, tweets_retweet, tweets_unlike, engagement,
    top_feed.follower_number AS follower_number,
    top_feed.duration        AS duration,
    COUNT(*) OVER() AS total
FROM agg
ORDER BY %s %s
LIMIT ? OFFSET ?
```

## 关键决策点

### 1. 行级派生指标 vs 聚合后派生

| 场景 | 写法 | 原因 |
|---|---|---|
| 派生公式含**负值兜底**（如 engagement = case when ≥0 then x else 0） | **行级算 → SUM** | 4 项 SUM 后再加，单项可能为负值，与"行级兜底"语义不等价 |
| 派生公式纯加减（无负值兜底） | 聚合后算（外层 SELECT） | 等价，少写一列 |
| 派生公式含 IFNULL 0 | 任意位置都行 | 一般放 vid_feed_join CTE，与其它 IFNULL 对齐 |

### 2. 代表行字段（"按某字段最高那一条"）

放进 `top_feed` STRUCT，**不要**用 `MAX()`：

| 字段类型 | 推荐处理 |
|---|---|
| 代表行字段（comment_uin / comment_time / video_cover / follower_number / duration） | `top_feed` STRUCT（按 tweets_view DESC 取） |
| 元信息（title / channel_code / content_type / description） | `MAX()` 即可（同 video_url 内基本一致） |
| KPI 数值 | `SUM()` |

**核心理念**：前端展示的"作者头像、发布时间、视频封面"必须互相自洽 = 同一条 feed → 必须从 STRUCT 取，避免 MAX 三个字段从三条不同 feed 拿。

### 3. comment_time 字符串排序的隐性约束

```sql
FORMAT_DATETIME('%Y-%m-%d %H:%M:%S', v.comment_time) AS comment_time
```

输出 `'YYYY-MM-DD HH:MM:SS'` 字符串。这种格式**字典序 = 时间序**，外层可以直接 `ORDER BY comment_time DESC`，结果与按 TIMESTAMP 排序一致。

⚠️ 改 SQL 时不要把 `comment_time` 还原成 TIMESTAMP 类型——会让外层 ORDER BY 排序行为变化，且 service 层 `row["comment_time"]` 拿到的字符串格式也会变。

### 4. 排序白名单的字段映射

```go
var ugcRelatedSortFieldWhitelist = map[string]string{
    // SUM 聚合列：value 与 key 同名，外层 SELECT 直接可排序
    "tweets_view":     "tweets_view",
    "tweets_like":     "tweets_like",
    "engagement":      "engagement",
    // 代表行字段：外层 SELECT 用 `top_feed.x AS x` 重命名后排序
    "follower_number": "follower_number",
    "duration":        "duration",
    "comment_time":    "comment_time",
}
```

## engagement 公式（feeds 表口径）

```sql
(CASE WHEN tweets_retweet >= 0 THEN tweets_retweet ELSE 0 END)
+ (CASE WHEN tweets_reply   >= 0 THEN tweets_reply   ELSE 0 END)
+ (CASE WHEN tweets_like    >= 0 THEN tweets_like    ELSE 0 END)
+ (CASE WHEN tweets_unlike  >= 0 THEN tweets_unlike  ELSE 0 END)
```

⚠️ **与 `HashtagVideoEngagementBQ` 的区别**：feeds 表用 `tweets_reply`，hashtag 视频表用 `tweets_comment`。**字段名不同，不能直接复用 `bq_comm.go` 里的 `HashtagVideoEngagementBQ` 常量**。

## 记住

- SQL 字符串里不写 `--` 或 `/* */` 注释，逻辑解释写在 Go 函数 doc / 常量旁
- 行级派生 vs 聚合派生的分界线 = 公式里有没有"负值兜底"
- 代表行字段必须同源（一条 feed），用 STRUCT 而不是多个 MAX
- 排序白名单的 map value = 外层 SELECT alias，不是 CTE 内部的 alias
- comment_time 在 SQL 里是 'YYYY-MM-DD HH:MM:SS' 字符串，字典序 = 时间序
