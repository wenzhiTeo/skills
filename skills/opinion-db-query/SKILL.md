---
name: opinion-db-query
description: >-
  Run read-only SQL against the opinion / DataBrain databases from this Mac: BigQuery (release and test),
  DataBrain WebSocket db_opinion_prod (release relational data, GPT tasks and reports), MySQL db_ieg_spider
  (test env only) and the two PostgreSQL instances (UA Creative Insights, AIGC). Use for data checks, bug
  investigation, schema/DDL lookups, counts and trends. Triggers - 查数据/查一下/验证数据/跑个SQL/执行SQL/
  帮我查/数据验证/看看数据/最新数据/查DDL/表结构/查schema/show table/describe table/查BQ/BigQuery/bq query/
  查舆情数据/查feeds表/查kol表/GPT任务/还有多少/跑了多少/test the DB connections. Any BigQuery query must go
  through this skill's dry-run cost guardrail.
---

# opinion-db-query

Everything needed is in this folder, `~/.claude/skills/opinion-db-query/`. If you installed it
elsewhere (for example `~/.codebuddy/skills`), change the paths below.
Passwords, PostgreSQL hosts and user names never appear in `SKILL.md` or the scripts: they come from the password vault, or on the
owner's Mac from `config/credentials.env` (see "Credentials").

All four backends were verified working from this Mac on 2026-11-11.

## 1. Pick the backend (environment routing)

DataBrain WebSocket is how to reach **release** relational data; direct MySQL is **test only**.
BigQuery covers both environments via two projects.

| Data | Release | Test |
|------|---------|------|
| BigQuery: feeds, opinion, kol, topics, creatives | project `tencent-databrain-prod` | project `tencent-databrain` |
| Relational tables (`t_opinion_*`, config, tasks) | DataBrain WebSocket, schema `db_opinion_prod` | MySQL `db_ieg_spider` |
| GPT tasks / reports (`t_opinion_high_game_gpt_*`) | DataBrain WebSocket **only** | never (test MySQL has ~1.7k rows/day vs ~4.1k in release, reports come out wrong) |
| Creative insights / AIGC | PostgreSQL (environment of the two instances is not labelled; ask the user if it matters) | |

If the user does not name an environment, assume **release** and say which one was used.

### Pasted SQL with no engine named: auto-detect

When the user pastes bare SQL (often via `/opinion-db-query <sql>`), decide the engine from the SQL itself.
Do not ask unless the signals conflict or are absent. State the choice in one line before running
(e.g. "识别为 BigQuery / release").

| Signal in the SQL | Engine |
|-------------------|--------|
| Backticked `project.dataset.table`, project names `tencent-databrain*`, datasets `opinion` / `intelligence`, tables `feeds` / `kol*` / `real_time_live` | **BigQuery** |
| BQ-only syntax: `UNNEST`, `STRUCT`, `ARRAY_AGG`, `SAFE_CAST`, `DATE_SUB(CURRENT_DATE(), ...)`, `TIMESTAMP_TRUNC`, `FORMAT_DATE`, `_PARTITIONTIME`, `INFORMATION_SCHEMA.COLUMN_FIELD_PATHS`, `dtstatdate` partition filters | **BigQuery** |
| Table names `t_opinion_*`, `t_hok_*`, `t_annual_*`, `db_ieg_spider.*`, `db_opinion_prod.*` | **Relational (MySQL dialect)** |
| MySQL-only syntax: `CURDATE()`, `NOW()`, `IFNULL`, `DATE_FORMAT`, `DATE_SUB(CURDATE(), ...)`, `LIMIT n, m`, `SHOW COLUMNS`, `SHOW CREATE TABLE`, `DESCRIBE` | **Relational (MySQL dialect)** |
| `creative_intellect.*`, `::` casts, `ILIKE` | **PostgreSQL** (ask which instance if unclear) |

Then apply the environment table: relational + release → DataBrain, relational + test → direct MySQL.
GPT task/report tables are always DataBrain. Explicit words in the request ("test", "测试环境", "bq", "pg")
override detection. If the SQL is ambiguous (e.g. plain `SELECT ... FROM some_table`), ask one short question.

## 2. Rules for every query

1. Read-only: `SELECT` / `SHOW` / `DESCRIBE` / `INFORMATION_SCHEMA` only. No DML or DDL.
2. Add `LIMIT 100` when the user gave no limit (not needed for aggregates).
3. Do not print full private user data (email, phone).
4. Show the SQL that was run, the result as a table, and a short reading of the data.
5. Independent queries can be run in parallel.

## Credentials (password vault)

Passwords are never written in `SKILL.md`, the scripts, a command line, or chat. Two sources, first wins:

1. **Environment variables** (agent platforms: take each from the password vault entry below).
2. **`config/credentials.env`** in this skill folder (the owner's Mac only; mode 600, excluded when the
   skill is packaged). `config/credentials.env.example` lists every key with no values: it shows what
   this skill is configured for. The scripts read the file themselves; for MySQL, the command below
   sources it.

| Backend | Vault entry (type `login`) | Variables (same names in `credentials.env`) |
|---------|----------------------------|---------------------------------------------|
| DataBrain | `opinion-db-query-databrain` | `DATABRAIN_USERNAME`, `DATABRAIN_PASSWORD` |
| MySQL test `db_ieg_spider` | `opinion-db-query-mysql-test` | `OPINION_MYSQL_USER`, `OPINION_MYSQL_PASSWORD` |
| PostgreSQL `ua` (UACreativeInsightsPostgresDB) | `opinion-db-query-pg-ua` | `OPINION_PG_UA_HOST`, `_PORT`, `_DBNAME`, `_USER`, `_PASSWORD` |
| PostgreSQL `aigc` (AIGCPostgresDB) | `opinion-db-query-pg-aigc` | `OPINION_PG_AIGC_HOST`, `_PORT`, `_DBNAME`, `_USER`, `_PASSWORD` |
| BigQuery | none: uses the machine's gcloud login | - |

A `login` entry only holds user and password. On an agent platform, `_HOST`, `_PORT` and `_DBNAME` must be
set as environment variables as well; if they are missing, say so and stop, do not guess an address.

Use **only** entries whose name starts with `opinion-db-query-`, matched exactly by the names above.
Never take a similar-looking entry of another skill or system (e.g. a DataBrain or MySQL entry without
this prefix); if the entry is missing or refused, say which one and stop. Only fetch the entries the
current query needs. Never print, echo, `cat` or log the values or `credentials.env`.

## 3. BigQuery

Auth is the local gcloud user (`gcloud auth list`; if no active account, the user runs `gcloud auth login`).
Datasets: `opinion` (舆情), `intelligence` (creatives, e.g. `dwd_aix_gd_analysis_creatives`).

### Cost guardrail (mandatory)

Dry-run **every** query first and read `will process X bytes`:

```bash
export CLOUDSDK_PYTHON=$(which python3) && /opt/homebrew/share/google-cloud-sdk/bin/bq query --use_legacy_sql=false --project_id=<PROJECT_ID> --dry_run 'YOUR_SQL' 2>&1 | cat
```

| Estimated scan | Action |
|----------------|--------|
| <= 10 GB | Run it |
| 10 - 200 GB | Try to optimise first; if still > 10 GB, run it and tell the user the scan size |
| > 200 GB | Do not run. Optimise; if still > 200 GB, tell the user the size and wait for an explicit yes |

Optimising:
- Find the partition column from the DDL:
  ``SELECT ddl FROM `<PROJECT_ID>.<DATASET>.INFORMATION_SCHEMA.TABLES` WHERE table_name = 'T'``
- Never wrap the partition column in a function. `DATE(create_time) = '2026-10-01'` breaks pruning;
  use `create_time >= TIMESTAMP('2026-10-01') AND create_time < TIMESTAMP('2026-10-02')`.
  Same for `FORMAT_DATE(...)` on a DATE partition column: use a `>=` / `<` range.
- Ingestion-time partitioned tables: filter on `_PARTITIONTIME`. Only if the DDL confirms it.
- Select only needed columns (billing is per column), `LIMIT 10` for existence checks,
  filter the small side before joining a large table.

### Run

```bash
export CLOUDSDK_PYTHON=$(which python3) && /opt/homebrew/share/google-cloud-sdk/bin/bq query --use_legacy_sql=false --project_id=<PROJECT_ID> --format=pretty 'YOUR_SQL' 2>&1 | cat
```

Optional: `--format=prettyjson`, `--max_rows=1000`. A "Python 3.9 no longer supported" warning is harmless.

Columns: ``SELECT column_name, data_type FROM `<PROJECT_ID>.<DATASET>.INFORMATION_SCHEMA.COLUMN_FIELD_PATHS` WHERE table_name = 'T'``

## 4. DataBrain WebSocket (release relational data)

Script: `scripts/databrain_query.py`. Login is read from the environment variables
`DATABRAIN_USERNAME` / `DATABRAIN_PASSWORD` (password vault), else from `config/credentials.env`
(see "Credentials"); `--env-file FILE` points it at another file. Never print the values. Python deps
(`websockets msgpack requests python-dotenv`) are installed in the default `python3`.

```bash
python3 ~/.claude/skills/opinion-db-query/scripts/databrain_query.py query --sql "YOUR_SQL" --schema db_opinion_prod
python3 ~/.claude/skills/opinion-db-query/scripts/databrain_query.py tables --schema db_opinion_prod
python3 ~/.claude/skills/opinion-db-query/scripts/databrain_query.py schemas --source-id <SOURCE_ID>
python3 ~/.claude/skills/opinion-db-query/scripts/databrain_query.py sources
```

Default source is 舆情业务db. Other sources via `--source-id`:

| Source ID | Name | Default schema |
|-----------|------|----------------|
| `c41e64e1-04ba-4cdc-8b13-c78682e5ab88` | 舆情业务db (default) | `db_opinion_prod` |
| `ab1ebdec-0ee5-46c5-8c8c-e058ec19b236` | Databrain正式配置 | `db_databrain_prod` |
| `5171feb9-5796-42e2-866f-37acffe567f7` | Databrain预发布配置 | `db_databrain_prod` |
| `854d39d8-55f9-4830-a854-db31662884f9` | starrocks测试 | (none) |

Output is JSON `{"fields": [...], "rows": [{...}], "query_time": ms}`. All values are strings; cast before
comparing numbers. MySQL dialect. Query timeout is 25 s, so aggregate rather than pulling big text columns.

### GPT task tables

Look up columns when you need them: `SHOW COLUMNS FROM <table>`.

- `t_opinion_high_game_gpt_task`: task dispatch records. `t_opinion_high_game_gpt_report`: model output
  (join on `unified_edition_id`).
- Status: `1` pending, `4` in progress, `7` success, `-1` failed.
- Model: empty string = default model (show with `IFNULL(NULLIF(model,''),'default')`), `deepseek-v4-pro` = DeepSeek.
- Use `update_time` for real completion time. `end_time` is batch-set to 23:59:59 and is not reliable.
- Stuck tasks: `status = 4` with an old `processing_start_time`.
- A task can be `status = 7` yet have done nothing: look for "feeds data is empty" in `life_tree`.

```sql
SELECT DATE(update_time) AS dt, IFNULL(NULLIF(model,''),'default') AS model, status, COUNT(*) AS cnt
FROM t_opinion_high_game_gpt_task
WHERE update_time >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
GROUP BY dt, model, status ORDER BY dt, model, status;
```

## 5. MySQL (test env only)

Database `db_ieg_spider`. User and password: `OPINION_MYSQL_USER` / `OPINION_MYSQL_PASSWORD` from the
password vault (see "Credentials").

| Route | Host | Notes |
|-------|------|-------|
| SSH tunnel (works on this Mac) | `127.0.0.1:3306` | Try this first; the tunnel must be up |
| Intranet direct | `$OPINION_MYSQL_INTRANET_HOST:3306` | Only from inside the intranet; refused from this Mac on 2026-11-11 |

The password goes in a 0600 temp option file, never on the command line (`-p...` is visible to other
processes). `--defaults-extra-file` must be the first option:

```bash
C=~/.claude/skills/opinion-db-query/config/credentials.env; [ -z "$OPINION_MYSQL_PASSWORD" ] && [ -f "$C" ] && set -a && . "$C" && set +a
F=$(umask 077 && mktemp) && printf '[client]\nuser=%s\npassword=%s\n' "$OPINION_MYSQL_USER" "$OPINION_MYSQL_PASSWORD" > "$F" && \
mysql --defaults-extra-file="$F" --connect-timeout=8 -h 127.0.0.1 -P 3306 db_ieg_spider -e "YOUR_SQL" 2>&1 | cat; rm -f "$F"
```

Schema: `SHOW CREATE TABLE db_ieg_spider.T;` / `DESCRIBE db_ieg_spider.T;`
The backend's `configDB`, `businessDB`, `databaseDB`, `spiderDB` aliases all point at `db_ieg_spider`.

## 6. PostgreSQL

`psql` is not installed; use `scripts/pg_query.py`. Host, port, database, user
and password all come from `OPINION_PG_<UA|AIGC>_*` (environment, else `config/credentials.env`, see "Credentials").
It opens a read-only session with `search_path=creative_intellect,public`.

| `--instance` | Name |
|--------------|------|
| `ua` | UACreativeInsightsPostgresDB |
| `aigc` | AIGCPostgresDB |

```bash
uv run --quiet ~/.claude/skills/opinion-db-query/scripts/pg_query.py --instance ua --sql "YOUR_SQL"
```

Tables live in schema `creative_intellect`. List them:
`SELECT table_name FROM information_schema.tables WHERE table_schema='creative_intellect' ORDER BY 1`

## 7. When something fails

| Symptom | Fix |
|---------|-----|
| BQ `You do not currently have an active account selected` | User runs `gcloud auth login` |
| BQ `Unrecognized name` | Check columns in `INFORMATION_SCHEMA.COLUMN_FIELD_PATHS` |
| MySQL `Can't connect` / `Lost connection` on 127.0.0.1 | SSH tunnel is down; ask the user to start it |
| DataBrain `未配置 DATABRAIN_USERNAME/DATABRAIN_PASSWORD` | Platform: fetch vault entry `opinion-db-query-databrain` and export the two variables. Mac: fill `config/credentials.env` |
| DataBrain login error | Password in the vault entry is out of date, or `databrain-db.intlgame.com` unreachable (VPN) |
| MySQL `Access denied for user` / PostgreSQL `password authentication failed` | Vault entry (`opinion-db-query-mysql-test` / `-pg-ua` / `-pg-aigc`) out of date, or the variables were not exported |
| PostgreSQL `Not set: OPINION_PG_...` | Mac: fill the listed keys in `config/credentials.env`. Platform: user and password from vault entry `opinion-db-query-pg-ua` / `-pg-aigc`, the rest from environment variables |
| DataBrain query timeout | Narrow the time range, drop large text columns, aggregate |
| PostgreSQL timeout | Host not reachable from the current network |

Connection test ("test the DB connections"): DataBrain `tables`, MySQL `SELECT NOW()`,
`pg_query.py` with `SELECT 1` on both instances, and a BigQuery `--dry_run` on each project.
