---
name: gpt-daily-report
description: Generate daily status reports for GPT opinion tasks (t_opinion_high_game_gpt_task / t_opinion_high_game_gpt_report). This skill should be used when the user asks for a daily report, status report, or task summary for the opinion GPT system. Triggers on phrases like "出报告", "今日报告", "日报", "daily report", "status report", "任务状态".
allowed-tools: 
disable: true
---

# GPT Daily Report

## Overview

Generate a comprehensive daily status report for the opinion GPT task system. The report covers task execution status, error analysis, report generation metrics, and trend comparison. Reports are saved to `~/local-tools/reports/daily_status_MMDD.md`.

## Prerequisites

- SQL web service running at `http://127.0.0.1:5050/query`
- If service is down, start it: `cd ~/local-tools/sql_web && python app.py`
- Database: `db_opinion_prod` on source `c41e64e1-04ba-4cdc-8b13-c78682e5ab88`
- Tables: `t_opinion_high_game_gpt_task` (task table), `t_opinion_high_game_gpt_report` (report table)

## Workflow

### Step 1: Query Today's Data

Run all queries in parallel. See `references/sql_queries.md` for the complete SQL list. All queries use `CURDATE()` for today's data.

**Core queries (run in parallel):**
1. Task status distribution by model
2. Failed task error classification (status=-1)
3. Failed task count and last fail time
4. Success task count and last success time
5. Report output count
6. Stuck tasks (status=4, last 3 days)
7. Success task breakdown: feeds_empty skip vs actual call
8. Success task processing speed (avg/stddev minutes)
9. **Hidden errors in successful tasks** (status=7 but life_tree contains errors)

### Step 2: Query Historical Comparison

Run comparison queries for the last 5-7 days:
1. Daily task status comparison (success/fail/total by date and model)
2. Daily report output comparison by date and model

### Step 3: Analyze and Identify Issues

Check the following conditions and flag any anomalies:

1. **Failure check**: Any status=-1 tasks? If yes, classify by error type (empty_json_response, timeout, other)
2. **Hidden error check**: Any status=7 tasks with `File not found` or `GPT service returned error` in life_tree? This is critical — these tasks are marked successful but did not produce reports
3. **Equation validation**: `feeds_empty_skip + report_output` should approximately equal `total_success_tasks`. If there's a large gap, investigate the difference
4. **Report output trend**: Is deepseek report output significantly lower than normal (~314)? Is default stable (~450-680)?
5. **Processing time**: Is avg processing time abnormally high (>200 min)?
6. **Stuck tasks**: Any status=4 tasks?

### Step 4: Generate Report

Use the template in `assets/report_template.md` as the structure. Key principles:

- **Report file**: `daily_status_MMDD.md` (e.g., `daily_status_0814.md`)
- **Save location**: `~/local-tools/reports/`
- **Date in title**: Use the actual date, not "today"
- **Be factual**: All numbers must come from query results, never fabricate
- **Highlight changes**: Compare with previous days, highlight trends and anomalies
- **Error focus**: Focus on which interface failed, why, and which model is affected
- **feeds_empty is normal**: `feeds data is empty` is normal business behavior, NOT an error. Do not flag it as a problem
- **Hidden errors are critical**: Errors in status=7 tasks must be reported prominently, as they indicate silent failures

### Step 5: Save and Present

1. Write report to `~/local-tools/reports/daily_status_MMDD.md`
2. Present a concise summary to the user with key findings

## Key Domain Knowledge

### Error Types

| Error Type | Interface | life_tree Pattern | Severity |
|-----------|-----------|-------------------|----------|
| `empty_json_response` | `databrain.intlgame.com/api/v1/ai/upload` | `json.Unmarshal err: unexpected end of JSON input` | High — task fails (status=-1) |
| `timeout` | `databrain.intlgame.com/api/v1/ai/upload` | `context deadline exceeded` | High — task fails (status=-1) |
| `File not found` | GPT service polling | `GPT service returned error code 1: File not found` | **Critical — hidden in status=7** |
| `feeds data is empty` | Normal business | `feeds data is empty` | **Not an error** — task correctly skipped |

### Models

- `model IS NULL OR model = ''` → "default" model
- `model = 'deepseek-v4-pro'` → "deepseek" model

### Normal Baselines

| Metric | default | deepseek |
|--------|---------|----------|
| Daily tasks | ~2,870 | ~1,230 |
| Report output | 450~680 | ~314 |
| Failure rate | <5% | <5% |
| Processing time | 10~150 min | 10~150 min |

## Resources

### references/
- `sql_queries.md` — Complete SQL query templates for all metrics

### assets/
- `report_template.md` — Report structure template
