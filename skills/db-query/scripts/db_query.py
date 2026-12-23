#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["psycopg[binary]", "pymysql"]
# ///
"""Read-only SQL runner for BigQuery, MySQL and PostgreSQL.

Usage:
  uv run --quiet db_query.py list
  uv run --quiet db_query.py query  -c <connection> --sql "SELECT ..." [--max-rows 100] [--allow-gb N]
  uv run --quiet db_query.py schema -c <connection> --table <table>     (BigQuery: dataset.table)
  uv run --quiet db_query.py test   [-c <connection>]

Connections: ~/.config/agent-skills/db-query/connections.json   (see config/connections.example.json)
Credentials: environment variables, else credentials.env in the same folder. Never printed.

Output is JSON on stdout. Exit codes: 0 ok, 1 query failed, 2 setup problem, 3 stopped by the cost guardrail.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

CONFIG_DIR = os.path.join(
    os.path.expanduser(os.environ.get("AGENT_SKILLS_CONFIG") or "~/.config/agent-skills"), "db-query"
)
EXAMPLE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")
GB = 1024 ** 3
FREE_GB = 10  # scans above this need --allow-gb
TIMEOUT_S = 60
READ_KEYWORDS = {"SELECT", "WITH", "SHOW", "DESCRIBE", "DESC", "EXPLAIN"}


class Stop(Exception):
    def __init__(self, message, code=1, **extra):
        super().__init__(message)
        self.code, self.extra = code, extra


# ---------------------------------------------------------------- config

def load_connections():
    path = os.path.join(CONFIG_DIR, "connections.json")
    if not os.path.isfile(path):
        raise Stop(f"No connections yet. Copy {os.path.join(EXAMPLE_DIR, 'connections.example.json')} to {path} and edit it.", 2)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except ValueError as e:
        raise Stop(f"{path} is not valid JSON: {e}", 2)
    return data.get("connections") or {}, data.get("default")


def load_credentials_file():
    """KEY=VALUE lines; variables already in the environment win."""
    path = os.path.join(CONFIG_DIR, "credentials.env")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip()
            if k.startswith("export "):
                k = k[7:].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            if v:
                os.environ.setdefault(k, v)


def credentials(name):
    load_credentials_file()
    prefix = re.sub(r"[^A-Za-z0-9]", "_", name).upper()
    user, password = os.environ.get(prefix + "_USER"), os.environ.get(prefix + "_PASSWORD")
    if not user or not password:
        raise Stop(f"{prefix}_USER / {prefix}_PASSWORD are not set. Fill them in {os.path.join(CONFIG_DIR, 'credentials.env')}.", 2)
    return user, password


# ---------------------------------------------------------------- read-only check

def check_read_only(sql, engine):
    """One statement, starting with a read keyword. The database session is read-only as well."""
    string = r"'(?:''|[^'])*'" if engine == "postgres" else r"'(?:''|\\.|[^'\\])*'"
    bare = re.sub(string + r'|"(?:\\.|[^"\\])*"|`[^`]*`', " x ", sql, flags=re.S)
    bare = re.sub(r"--[^\n]*|/\*.*?\*/" + ("" if engine == "postgres" else r"|#[^\n]*"), " ", bare, flags=re.S)
    bare = bare.strip().rstrip(";").strip()
    if ";" in bare:
        raise Stop("Only one statement per query.", 2)
    word = re.match(r"[\s(]*([A-Za-z]+)", bare)
    if not word or word.group(1).upper() not in READ_KEYWORDS:
        raise Stop("Read-only: the query must start with SELECT, WITH, SHOW, DESCRIBE or EXPLAIN.", 2)
    if re.search(r"\bINTO\s+(OUTFILE|DUMPFILE)\b", bare, re.I):
        raise Stop("Read-only: INTO OUTFILE / DUMPFILE is not allowed.", 2)


# ---------------------------------------------------------------- engines

def run_bq(args):
    exe = shutil.which("bq")
    if not exe:
        raise Stop("The bq command is not installed. Install the Google Cloud CLI, then run: gcloud auth login", 2)
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        raise Stop("BigQuery timed out after 600 s.")


def query_bigquery(conn, sql, max_rows, allow_gb):
    base = ["query", "--use_legacy_sql=false", f"--project_id={conn['project']}"]
    if conn.get("location"):
        base.insert(0, f"--location={conn['location']}")
    dry = run_bq([*base, "--dry_run", sql])
    text = dry.stdout + dry.stderr
    if dry.returncode != 0:
        raise Stop(text.strip())
    m = re.search(r"process (?:(?:an )?(?:upper|lower) bound of )?([\d,]+) bytes", text)
    if not m:
        raise Stop("Could not read the scan size from the dry run, so the query was not run: " + text.strip())
    scan = int(m.group(1).replace(",", ""))
    limit = max(FREE_GB, allow_gb or 0)
    if scan > limit * GB:
        raise Stop(f"Not run: it would scan {scan / GB:.1f} GB, over the {limit:g} GB limit. Optimise it first.", 3,
                   scan_gb=round(scan / GB, 2))
    res = run_bq([*base, "--format=json", f"--max_rows={max_rows}", f"--maximum_bytes_billed={int(limit * GB)}", sql])
    if res.returncode != 0:
        raise Stop((res.stdout + res.stderr).strip())
    start = res.stdout.find("[")
    rows = json.loads(res.stdout[start:]) if start >= 0 else []
    return rows, {"scan_gb": round(scan / GB, 3)}


def query_mysql(name, conn, sql, max_rows):
    import pymysql

    user, password = credentials(name)
    db = pymysql.connect(
        host=conn["host"], port=int(conn.get("port", 3306)), database=conn.get("database"),
        user=user, password=password, charset="utf8mb4", connect_timeout=10, read_timeout=TIMEOUT_S,
        ssl={} if conn.get("ssl") else None, cursorclass=pymysql.cursors.DictCursor,
    )
    try:
        with db.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            cur.execute(sql)
            return list(cur.fetchmany(max_rows)), {}
    finally:
        db.close()


def query_postgres(name, conn, sql, max_rows):
    import psycopg
    from psycopg.rows import dict_row

    user, password = credentials(name)
    options = f"-c default_transaction_read_only=on -c statement_timeout={TIMEOUT_S * 1000}"
    if conn.get("search_path"):
        options += f" -c search_path={conn['search_path']}"
    with psycopg.connect(
        host=conn["host"], port=int(conn.get("port", 5432)), dbname=conn["database"], user=user, password=password,
        sslmode=conn.get("sslmode", "prefer"), connect_timeout=10, options=options, row_factory=dict_row,
    ) as db:
        cur = db.execute(sql, prepare=True)  # a prepared statement cannot hold a second statement
        return (cur.fetchmany(max_rows) if cur.description else []), {}


def run_query(name, conn, sql, max_rows=100, allow_gb=None):
    engine = conn.get("engine")
    check_read_only(sql, engine)
    if engine == "bigquery":
        return query_bigquery(conn, sql, max_rows, allow_gb)
    if engine == "mysql":
        return query_mysql(name, conn, sql, max_rows)
    if engine == "postgres":
        return query_postgres(name, conn, sql, max_rows)
    raise Stop(f"Unknown engine {engine!r} for {name}: use bigquery, mysql or postgres.", 2)


def schema_sql(conn, table):
    if not re.fullmatch(r"[\w$-]+(\.[\w$-]+)*", table):
        raise Stop(f"Not a table name: {table}", 2)
    parts = table.split(".")
    if conn["engine"] == "bigquery":
        if len(parts) < 2:
            raise Stop("BigQuery needs dataset.table", 2)
        project = parts[-3] if len(parts) > 2 else conn["project"]
        return f"SELECT ddl FROM `{project}.{parts[-2]}.INFORMATION_SCHEMA.TABLES` WHERE table_name = '{parts[-1]}'"
    if conn["engine"] == "mysql":
        return "SHOW CREATE TABLE " + ".".join(f"`{p}`" for p in parts)
    where = f"table_name = '{parts[-1]}'" + (f" AND table_schema = '{parts[-2]}'" if len(parts) > 1 else "")
    return ("SELECT table_schema, column_name, data_type, is_nullable, column_default "
            f"FROM information_schema.columns WHERE {where} ORDER BY table_schema, ordinal_position")


# ---------------------------------------------------------------- commands

def emit(data):
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for cmd in ("query", "schema", "test"):
        s = sub.add_parser(cmd)
        s.add_argument("-c", "--connection")
        if cmd == "query":
            s.add_argument("--sql", required=True)
            s.add_argument("--max-rows", type=int, default=100)
            s.add_argument("--allow-gb", type=float, help=f"BigQuery: allow a scan above {FREE_GB} GB, up to this size")
        if cmd == "schema":
            s.add_argument("--table", required=True)
    a = p.parse_args()

    conns, default = load_connections()
    if a.cmd == "list":
        return emit({"default": default, "connections": conns})
    if a.cmd == "test":
        result = {}
        for name in [a.connection] if a.connection else conns:
            try:
                if name not in conns:
                    raise Stop("no such connection")
                run_query(name, conns[name], "SELECT 1 AS ok")
                result[name] = "ok"
            except Exception as e:
                result[name] = f"failed: {e}"
        emit(result)
        return 0 if all(v == "ok" for v in result.values()) else 1

    name = a.connection or default
    if name not in conns:
        raise Stop(f"No connection named {name!r}. Available: {', '.join(conns) or 'none'}", 2)
    if a.cmd == "schema":
        rows, extra = run_query(name, conns[name], schema_sql(conns[name], a.table), 1000)
    else:
        rows, extra = run_query(name, conns[name], a.sql, a.max_rows, a.allow_gb)
    emit({"connection": name, "env": conns[name].get("env"), **extra, "row_count": len(rows), "rows": rows})


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Stop as e:
        emit({"error": str(e), **e.extra})
        sys.exit(e.code)
    except Exception as e:
        emit({"error": f"{type(e).__name__}: {e}"})
        sys.exit(1)
