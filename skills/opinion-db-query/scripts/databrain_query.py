#!/usr/bin/env python3
"""
DataBrain SQL 查询脚本 — 独立可执行，无需启动 Flask 服务器。

用法:
  # 执行 SQL 查询
  python databrain_query.py query --sql "SELECT * FROM table LIMIT 10"

  # 指定数据源和 schema
  python databrain_query.py query --sql "..." --source-id <id> --schema <schema>

  # 获取 schema 列表
  python databrain_query.py schemas --source-id <id>

  # 获取表列表
  python databrain_query.py tables --source-id <id> --schema <schema>

  # 凭据：环境变量（密码本注入）优先；没有时读本 skill 的 config/credentials.env（本机专用，打包时排除）
  python databrain_query.py query --sql "..." --env-file /path/to/.env

输出: JSON 到 stdout
"""

import argparse
import asyncio
import base64
import json
import os
import sys
import time

try:
    import requests
except ImportError:
    sys.stderr.write("缺少 requests 包，请运行: pip install requests\n")
    sys.exit(1)

try:
    import websockets
    import msgpack
except ImportError:
    sys.stderr.write("缺少 websockets/msgpack 包，请运行: pip install websockets msgpack\n")
    sys.exit(1)

try:
    from dotenv import load_dotenv
except ImportError:
    sys.stderr.write("缺少 python-dotenv 包，请运行: pip install python-dotenv\n")
    sys.exit(1)


# ── 配置 ──────────────────────────────────────────────

LOGIN_URL = "https://databrain-db.intlgame.com/login"
API_BASE = "https://databrain-db.intlgame.com/api/v2"
WS_BASE = "wss://databrain-db.intlgame.com/api/v2/query/results?source_id="
ORIGIN = "https://databrain-db.intlgame.com"
WS_MAX_MESSAGE_SIZE = None

SOURCES = [
    {
        "source_id": "ab1ebdec-0ee5-46c5-8c8c-e058ec19b236",
        "source": "Databrain正式配置",
        "default_schema": "db_databrain_prod",
    },
    {
        "source_id": "5171feb9-5796-42e2-866f-37acffe567f7",
        "source": "Databrain预发布配置",
        "default_schema": "db_databrain_prod",
    },
    {
        "source_id": "854d39d8-55f9-4830-a854-db31662884f9",
        "source": "starrocks测试",
        "default_schema": "",
    },
    {
        "source_id": "c41e64e1-04ba-4cdc-8b13-c78682e5ab88",
        "source": "舆情业务db",
        "default_schema": "db_opinion_prod",
    },
]

SOURCE_MAP = {s["source_id"]: s for s in SOURCES}

# 默认凭据文件：本 skill 的 config/credentials.env（本机专用，打包时排除；键见 credentials.env.example）
# 已经存在的环境变量（例如密码本注入的）优先，不会被这个文件覆盖。
DEFAULT_ENV_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "config",
    "credentials.env",
)

# 查询参数
QUERY_TIMEOUT = 25
PING_INTERVAL = 5
MAX_ATTEMPTS = 2


# ── 认证 ──────────────────────────────────────────────

_token_cache = {"token": "", "exp": 0}


def login_databrain(username, password):
    resp = requests.post(
        LOGIN_URL,
        json={
            "username": username,
            "password": password,
            "is_ldap": False,
            "is_oidc": False,
        },
        headers={"Content-Type": "application/json", "Origin": ORIGIN},
        timeout=10,
    )
    data = resp.json()
    if data.get("code") not in (None, 1200):
        raise Exception(data.get("text") or f"登录失败 (code={data.get('code')})")
    token = (data.get("payload") or {}).get("token", "")
    if not token:
        raise Exception(data.get("text", "登录失败，未返回 token"))
    return token


def decode_jwt_exp(token):
    payload = token.split(".")[1]
    padding = 4 - len(payload) % 4
    if padding != 4:
        payload += "=" * padding
    data = json.loads(base64.b64decode(payload))
    return data.get("exp", 0), data.get("name", "")


def get_token():
    if _token_cache["token"] and _token_cache["exp"] > time.time() + 60:
        return _token_cache["token"]
    token = login_databrain(os.environ["DATABRAIN_USERNAME"], os.environ["DATABRAIN_PASSWORD"])
    exp, name = decode_jwt_exp(token)
    _token_cache["token"] = token
    _token_cache["exp"] = exp
    sys.stderr.write(
        f"[auth] 登录成功: {name}, 有效期至 "
        f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(exp))}\n"
    )
    return token


# ── 元数据 ─────────────────────────────────────────────

def _api_headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Origin": ORIGIN,
        "Referer": ORIGIN + "/",
    }


def fetch_schemas(source_id):
    token = get_token()
    resp = requests.get(
        API_BASE + "/query/schema",
        params={"source_id": source_id},
        headers=_api_headers(token),
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != 1200:
        raise Exception(data.get("text") or "请求失败")
    payload = data.get("payload")
    if not isinstance(payload, list):
        return []
    return [item.get("title") or item.get("key", "") for item in payload]


def fetch_tables(source_id, schema):
    if not schema:
        return []
    token = get_token()
    resp = requests.get(
        API_BASE + "/query/tables",
        params={"source_id": source_id, "schema": schema},
        headers=_api_headers(token),
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != 1200:
        raise Exception(data.get("text") or "请求失败")
    payload = data.get("payload") or {}
    tables = payload.get("table") or []
    return [item.get("title") or item.get("key", "") for item in tables]


# ── WebSocket 查询 ────────────────────────────────────

def _enter_query_session(token):
    try:
        resp = requests.post(
            API_BASE + "/query/post",
            json={"export": 1},
            headers={
                **_api_headers(token),
                "Content-Type": "application/json",
            },
            timeout=10,
        )
        resp.raise_for_status()
    except Exception as e:
        sys.stderr.write(f"[ws] 进入查询会话失败: {e}\n")


def _is_stale_ack(result):
    return result.get("status") is True and result.get("results") is None


def _parse_result(result):
    all_fields = []
    all_rows = []
    for r in result.get("results") or []:
        fields = r.get("field")
        if fields:
            all_fields = [f["dataIndex"] for f in fields]
        rows = r.get("data")
        if rows:
            all_rows.extend(rows)
    return {
        "fields": all_fields,
        "rows": all_rows,
        "query_time": result.get("query_time", 0),
    }


async def _execute_query_once(sql, schema, source_id, token):
    ws_url = WS_BASE + source_id
    async with websockets.connect(
        ws_url,
        subprotocols=[token],
        origin=ORIGIN,
        max_size=WS_MAX_MESSAGE_SIZE,
    ) as ws:
        await ws.send(msgpack.packb({"type": 2}))
        msg = {"type": 4, "sql": sql}
        if schema:
            msg["schema"] = schema
        await ws.send(msgpack.packb(msg))

        last_activity = time.time()
        try:
            while True:
                if time.time() - last_activity > QUERY_TIMEOUT:
                    return None
                try:
                    data = await asyncio.wait_for(ws.recv(), timeout=PING_INTERVAL)
                    last_activity = time.time()
                except asyncio.TimeoutError:
                    try:
                        await ws.ping()
                    except Exception:
                        return None
                    continue

                result = msgpack.unpackb(data, raw=False)

                if result.get("heartbeat") == 1:
                    continue

                if result.get("error"):
                    err = result["error"]
                    if err:
                        return {"error": err}

                if result.get("results") is not None:
                    return _parse_result(result)

                if _is_stale_ack(result):
                    return None
        finally:
            try:
                await ws.send(msgpack.packb({"type": 1}))
            except Exception:
                pass
    return None


async def execute_query(sql, schema, source_id):
    token = get_token()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        if attempt > 1:
            await asyncio.sleep(0.3)
        _enter_query_session(token)
        try:
            result = await _execute_query_once(sql, schema, source_id, token)
        except Exception as e:
            if attempt < MAX_ATTEMPTS:
                continue
            return {"error": f"连接失败: {e}"}
        if result is not None:
            return result
    return {"error": f"查询超时（{QUERY_TIMEOUT}秒）"}


# ── CLI ───────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="DataBrain SQL 查询工具")
    parser.add_argument(
        "--env-file",
        default=DEFAULT_ENV_FILE,
        help=f".env 文件路径（默认: {DEFAULT_ENV_FILE}）",
    )
    sub = parser.add_subparsers(dest="action", required=True)

    # query 子命令
    p_query = sub.add_parser("query", help="执行 SQL 查询")
    p_query.add_argument("--sql", required=True, help="SQL 语句")
    p_query.add_argument(
        "--source-id",
        default=SOURCES[3]["source_id"],
        help="数据源 ID（默认: 舆情业务db）",
    )
    p_query.add_argument(
        "--schema",
        default="",
        help="Schema（默认使用数据源的 default_schema）",
    )

    # schemas 子命令
    p_schemas = sub.add_parser("schemas", help="获取 schema 列表")
    p_schemas.add_argument(
        "--source-id",
        default=SOURCES[3]["source_id"],
        help="数据源 ID",
    )

    # tables 子命令
    p_tables = sub.add_parser("tables", help="获取表列表")
    p_tables.add_argument(
        "--source-id",
        default=SOURCES[3]["source_id"],
        help="数据源 ID",
    )
    p_tables.add_argument("--schema", required=True, help="Schema 名称")

    # sources 子命令
    sub.add_parser("sources", help="列出所有数据源")

    args = parser.parse_args()

    # 加载 .env
    if args.env_file and os.path.exists(args.env_file):
        load_dotenv(args.env_file)

    if not os.environ.get("DATABRAIN_USERNAME") or not os.environ.get("DATABRAIN_PASSWORD"):
        print(json.dumps({"error": "未配置 DATABRAIN_USERNAME/DATABRAIN_PASSWORD：从密码本条目 opinion-db-query-databrain 注入，"
                                   "或在本机填写 config/credentials.env（参考 credentials.env.example）"}, ensure_ascii=False))
        sys.exit(1)

    if args.action == "sources":
        print(json.dumps(SOURCES, ensure_ascii=False, indent=2))
        return

    if args.action == "schemas":
        try:
            schemas = fetch_schemas(args.source_id)
            print(json.dumps({"schemas": schemas}, ensure_ascii=False, indent=2))
        except Exception as e:
            print(json.dumps({"error": str(e)}, ensure_ascii=False))
            sys.exit(1)
        return

    if args.action == "tables":
        try:
            tables = fetch_tables(args.source_id, args.schema)
            print(json.dumps({"tables": tables}, ensure_ascii=False, indent=2))
        except Exception as e:
            print(json.dumps({"error": str(e)}, ensure_ascii=False))
            sys.exit(1)
        return

    if args.action == "query":
        source = SOURCE_MAP.get(args.source_id, {})
        schema = args.schema or source.get("default_schema", "")
        try:
            result = asyncio.run(execute_query(args.sql, schema, args.source_id))
            print(json.dumps(result, ensure_ascii=False, indent=2))
        except Exception as e:
            print(json.dumps({"error": str(e)}, ensure_ascii=False))
            sys.exit(1)
        return


if __name__ == "__main__":
    main()
