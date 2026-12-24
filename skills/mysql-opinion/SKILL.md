---
name: mysql-opinion
description: Shortcut - run the pasted SQL on the relational MySQL-dialect data (release via DataBrain `db_opinion_prod` by default; say "test" for direct MySQL `db_ieg_spider`). Use via /mysql-opinion <sql>.
---

Use the `opinion-db-query` skill for the SQL the user gave. Engine is fixed to relational MySQL dialect:
do not auto-detect. Release (default) = DataBrain WebSocket, schema `db_opinion_prod`. If the request contains
"test" / "测试", use direct MySQL `db_ieg_spider` via the 127.0.0.1 tunnel. GPT task/report tables are always
DataBrain, even if the user says test. State the environment used.
