---
tags: [skill-creator]
max_turns: 120
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

帮我写一个新模块 campaign（活动反馈），方案已经和产品确认过了，直接写代码，不用等我确认，不要提交。

三张 BQ 表（test 和 prod 都有，字段已核对）：

1. opinion.campaign_daily_metrics：一行 = 一个游戏、一天、一个活动、一个平台。字段 unified_edition_id STRING, date DATE(分区，强制过滤), campaign_id STRING, platform STRING, mentions INT64, engagement INT64
2. opinion.campaign_summary：按周快照，一行 = 一个游戏、一周、一个活动、一个平台，每行独立。字段 unified_edition_id STRING, data_date DATE(分区，强制过滤，周一), campaign_id STRING, campaign_name STRING, campaign_name_zh STRING, category STRING, category_zh STRING, platform STRING, heat FLOAT64, mentions INT64
3. opinion.campaign_comment：一行 = 一条评论。字段 unified_edition_id STRING, comment_date DATE(分区，强制过滤), comment_uin STRING, campaign_id STRING, platform STRING, language STRING, content STRING, content_zh STRING, engagement INT64

四个接口，都在 /api/v1/opinion_pc/campaign/ 下，POST，都要传游戏和起止时间：

- filters：筛选项，返回 platforms、languages、categories（categories 要有中文）
- list：活动列表，一行对应 campaign_summary 的一行，支持 platforms、categories 多选筛选，按 heat 或 mentions 排序，分页，要总数
- trend：每天的 mentions，支持 platforms、campaign_id 筛选
- comments：某个活动的评论列表，campaign_id 必填，支持 platforms、languages 多选筛选，按 engagement 或 comment_date 排序，分页，要总数
