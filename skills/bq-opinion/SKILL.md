---
name: bq-opinion
description: Shortcut - run the pasted SQL on BigQuery (release `tencent-databrain-prod` by default; say "test" for `tencent-databrain`). Use via /bq-opinion <sql>.
---

Use the `opinion-db-query` skill, BigQuery section, for the SQL the user gave. Engine is fixed to BigQuery:
do not auto-detect. Release project by default; if the request contains "test" / "测试", use project
`tencent-databrain`. Always dry-run first and follow the cost guardrail. State the project used.
