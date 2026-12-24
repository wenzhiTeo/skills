# SQL Queries Reference

All queries target `db_opinion_prod` on source `c41e64e1-04ba-4cdc-8b13-c78682e5ab88`.

## API Call Format

```bash
curl -s -X POST http://127.0.0.1:5050/query -H 'Content-Type: application/json' -d '{
  "source_id": "c41e64e1-04ba-4cdc-8b13-c78682e5ab88",
  "schema": "db_opinion_prod",
  "sql": "<SQL_HERE>"
}'
```

## 1. Task Status Distribution (Today)

```sql
SELECT IFNULL(model, "default") AS model, status, COUNT(*) AS cnt
FROM t_opinion_high_game_gpt_task
WHERE DATE(create_time) = CURDATE()
GROUP BY model, status
ORDER BY model, status
```

## 2. Failed Task Error Classification (Today)

```sql
SELECT IFNULL(model, "default") AS model,
  CASE
    WHEN life_tree LIKE "%json.Unmarshal err: unexpected end of JSON input%"
     AND life_tree NOT LIKE "%context deadline exceeded%" THEN "empty_json_response"
    WHEN life_tree LIKE "%context deadline exceeded%" THEN "timeout"
    ELSE "other"
  END AS error_type,
  COUNT(*) AS cnt
FROM t_opinion_high_game_gpt_task
WHERE status = -1 AND DATE(create_time) = CURDATE()
GROUP BY model, error_type
ORDER BY model, error_type
```

## 3. Failed Task Count and Last Fail Time (Today)

```sql
SELECT IFNULL(model, "default") AS model,
  MAX(update_time) AS last_fail_time,
  COUNT(*) AS fail_cnt
FROM t_opinion_high_game_gpt_task
WHERE status = -1 AND DATE(create_time) = CURDATE()
GROUP BY model
ORDER BY model
```

## 4. Success Task Count and Last Success Time (Today)

```sql
SELECT IFNULL(model, "default") AS model,
  MAX(update_time) AS last_success_time,
  COUNT(*) AS success_cnt
FROM t_opinion_high_game_gpt_task
WHERE status = 7 AND DATE(create_time) = CURDATE()
GROUP BY model
ORDER BY model
```

## 5. Report Output Count (Today)

```sql
SELECT IFNULL(model, "default") AS model,
  COUNT(DISTINCT unified_edition_id) AS report_cnt
FROM t_opinion_high_game_gpt_report
WHERE DATE(create_time) = CURDATE()
GROUP BY model
ORDER BY model
```

## 6. Stuck Tasks (status=4, Last 3 Days)

```sql
SELECT IFNULL(model, "default") AS model,
  COUNT(*) AS stuck_cnt
FROM t_opinion_high_game_gpt_task
WHERE status = 4 AND DATE(create_time) >= DATE_SUB(CURDATE(), INTERVAL 3 DAY)
GROUP BY model
ORDER BY model
```

## 7. Success Task Breakdown: Skip vs Actual Call (Today)

```sql
SELECT IFNULL(model, "default") AS model,
  CASE
    WHEN life_tree LIKE "%feeds data is empty%" THEN "skipped_feeds_empty"
    ELSE "actual_model_call"
  END AS call_type,
  COUNT(*) AS cnt
FROM t_opinion_high_game_gpt_task
WHERE status = 7 AND DATE(create_time) = CURDATE()
GROUP BY model, call_type
ORDER BY model, call_type
```

## 8. Success Task Processing Speed (Today)

```sql
SELECT IFNULL(model, "default") AS model,
  ROUND(AVG(TIMESTAMPDIFF(MINUTE, create_time, update_time)), 1) AS avg_min,
  ROUND(STDDEV(TIMESTAMPDIFF(MINUTE, create_time, update_time)), 1) AS std_min
FROM t_opinion_high_game_gpt_task
WHERE status = 7 AND DATE(create_time) = CURDATE()
GROUP BY model
ORDER BY model
```

## 9. Hidden Errors in Successful Tasks (Today) — CRITICAL

This query detects errors hidden in status=7 tasks. These tasks are marked successful but may not have produced reports.

```sql
SELECT IFNULL(model, "default") AS model,
  SUM(CASE WHEN life_tree LIKE "%File not found%" THEN 1 ELSE 0 END) AS file_not_found,
  SUM(CASE WHEN life_tree LIKE "%GPT service returned error%"
      AND life_tree NOT LIKE "%File not found%" THEN 1 ELSE 0 END) AS other_gpt_error,
  SUM(CASE WHEN life_tree LIKE "%feeds data is empty%" THEN 1 ELSE 0 END) AS feeds_empty_skip,
  COUNT(*) AS total
FROM t_opinion_high_game_gpt_task
WHERE status = 7 AND DATE(create_time) = CURDATE()
GROUP BY model
```

## 10. Equation Validation: Skip + Report vs Total (Today)

Validates that `feeds_empty_skip + report_output ≈ total_success_tasks`. Large gaps indicate hidden errors.

```sql
SELECT IFNULL(t.model, "default") AS model,
  COUNT(*) AS total_success,
  SUM(CASE WHEN t.life_tree LIKE "%feeds data is empty%" THEN 1 ELSE 0 END) AS feeds_empty_skip,
  SUM(CASE WHEN t.life_tree LIKE "%File not found%" THEN 1 ELSE 0 END) AS file_not_found,
  SUM(CASE WHEN t.life_tree NOT LIKE "%feeds data is empty%"
      AND t.life_tree NOT LIKE "%File not found%" THEN 1 ELSE 0 END) AS other
FROM t_opinion_high_game_gpt_task t
WHERE t.status = 7 AND DATE(t.create_time) = CURDATE()
GROUP BY t.model
```

## 11. Historical Task Status Comparison (Last N Days)

```sql
SELECT DATE(create_time) AS dt,
  IFNULL(model, "default") AS model,
  SUM(CASE WHEN status = 7 THEN 1 ELSE 0 END) AS success_cnt,
  SUM(CASE WHEN status = -1 THEN 1 ELSE 0 END) AS fail_cnt,
  COUNT(*) AS total
FROM t_opinion_high_game_gpt_task
WHERE DATE(create_time) >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)
GROUP BY DATE(create_time), model
ORDER BY dt, model
```

## 12. Historical Report Output Comparison (Last N Days)

```sql
SELECT DATE(create_time) AS dt,
  IFNULL(model, "default") AS model,
  COUNT(DISTINCT unified_edition_id) AS report_cnt
FROM t_opinion_high_game_gpt_report
WHERE DATE(create_time) >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)
GROUP BY DATE(create_time), model
ORDER BY dt, model
```

## 13. File not found Trend (Last N Days)

```sql
SELECT DATE(create_time) AS dt,
  IFNULL(model, "default") AS model,
  SUM(CASE WHEN life_tree LIKE "%File not found%" THEN 1 ELSE 0 END) AS file_not_found,
  SUM(CASE WHEN life_tree LIKE "%feeds data is empty%" THEN 1 ELSE 0 END) AS feeds_empty_skip,
  COUNT(*) AS total
FROM t_opinion_high_game_gpt_task
WHERE status = 7 AND DATE(create_time) >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)
GROUP BY DATE(create_time), model
ORDER BY dt, model
```

## 14. Other Error Samples (Not Known Types)

When error_type = "other" appears in query 2, use this to investigate:

```sql
SELECT IFNULL(model, "default") AS model,
  SUBSTRING(life_tree, 1, 200) AS error_sample
FROM t_opinion_high_game_gpt_task
WHERE status = -1 AND DATE(create_time) = CURDATE()
  AND life_tree NOT LIKE "%json.Unmarshal err: unexpected end of JSON input%"
  AND life_tree NOT LIKE "%context deadline exceeded%"
LIMIT 10
```

## 15. File not found Error Detail Sample

```sql
SELECT IFNULL(model, "default") AS model,
  SUBSTRING(life_tree, 1, 300) AS life_tree_sample
FROM t_opinion_high_game_gpt_task
WHERE status = 7 AND DATE(create_time) = CURDATE()
  AND life_tree LIKE "%File not found%"
LIMIT 5
```
