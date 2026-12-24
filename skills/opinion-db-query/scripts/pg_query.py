#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["psycopg[binary]"]
# ///
"""Read-only PostgreSQL query helper (psql is not installed on this Mac).

Usage:
  uv run --quiet pg_query.py --instance ua   --sql "SELECT ..."
  uv run --quiet pg_query.py --instance aigc --sql "SELECT ..."

Connection settings come from the environment; if not set there, from this skill's
config/credentials.env (local only, excluded when packaging). Never from this file.
Each instance needs OPINION_PG_<UA|AIGC>_HOST, _PORT, _DBNAME, _USER and _PASSWORD
(user and password: vault entry opinion-db-query-pg-ua / opinion-db-query-pg-aigc).

Output: JSON {"fields": [...], "rows": [...], "row_count": N} on stdout.
The session is opened read-only, so DML/DDL is rejected by the server.
"""
import argparse
import json
import os
import sys

import psycopg

INSTANCES = ("ua", "aigc")  # UACreativeInsightsPostgresDB, AIGCPostgresDB
SETTINGS = ("host", "port", "dbname", "user", "password")


CREDENTIALS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "credentials.env")


def load_credentials_file():
    """KEY=VALUE lines from config/credentials.env; variables already in the environment win."""
    if not os.path.isfile(CREDENTIALS_FILE):
        return
    for line in open(CREDENTIALS_FILE, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip().removeprefix("export ").strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        os.environ.setdefault(k, v)


def credentials(instance):
    load_credentials_file()
    prefix = f"OPINION_PG_{instance.upper()}_"
    conf = {key: os.environ.get(prefix + key.upper()) for key in SETTINGS}
    missing = [prefix + key.upper() for key in SETTINGS if not conf[key]]
    if missing:
        print(json.dumps({"error": f"Not set: {', '.join(missing)}. Fill config/credentials.env (see credentials.env.example), "
                                   f"or export them; user and password are in vault entry opinion-db-query-pg-{instance}."}, ensure_ascii=False))
        sys.exit(2)
    return conf


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--instance", required=True, choices=sorted(INSTANCES))
    p.add_argument("--sql", required=True)
    p.add_argument("--max-rows", type=int, default=1000)
    a = p.parse_args()
    try:
        with psycopg.connect(
            connect_timeout=10,
            sslmode="disable",
            options="-c default_transaction_read_only=on -c search_path=creative_intellect,public",
            **credentials(a.instance),
        ) as conn:
            cur = conn.execute(a.sql)
            fields = [d.name for d in cur.description] if cur.description else []
            rows = cur.fetchmany(a.max_rows) if fields else []
            out = {
                "fields": fields,
                "rows": [dict(zip(fields, r)) for r in rows],
                "row_count": len(rows),
            }
            print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
