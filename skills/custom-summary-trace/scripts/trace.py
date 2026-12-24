#!/usr/bin/env python3
"""自定义总结链路定位（只读，默认正式库；--env test 查测试库）。

  trace.py find <key>            key 自动识别：
                                   opinion-advanced-user-1382-60526  总结 task_id
                                   62                                例行任务 ID（页面 preview/62）
                                   32 位十六进制                     short_url
           --exec <id>           按执行记录 ID 查
           --limit N             最近几次，默认 10
  trace.py runs --since D [--until D] [--game ID] [--new]
                                 某段时间每个例行任务的执行情况；--new 只看这段时间新建的任务
  trace.py dups --since D [--until D]
                                 重复生成：同一例行任务、同一条 SQL 产出多条总结
  加 --env test 查测试库，不加就是正式库。只查指定的那个库，查不到也不会去另一个库找。
  加 --json 输出原始 JSON。查库复用 opinion-db-query 的脚本和凭据。
"""
import argparse, collections, json, os, re, subprocess, sys, unicodedata

DBQ = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "opinion-db-query")
DB = os.path.join(DBQ, "scripts", "databrain_query.py")
ENVS = {"release": "正式库 db_opinion_prod", "test": "测试库 db_ieg_spider"}
A, R, X = "t_opinion_advanced_summary", "t_opinion_repeat_summary_tasks", "t_opinion_repeat_summary_task_executions"
K, EV = "t_opinion_keyword_analysis_scheduler_tasks_queue", "t_opinion_advanced_summary_event"
MODE = {"2": "高级", "3": "普通", "advanced": "高级", "basic": "普通"}
PAGE = 1000


# 密码只进 0600 临时文件，不上命令行；SQL 走标准输入
MYSQL = r"""
C="$1/config/credentials.env"; [ -z "$OPINION_MYSQL_PASSWORD" ] && [ -f "$C" ] && set -a && . "$C" && set +a
[ -n "$OPINION_MYSQL_PASSWORD" ] || { echo "未配置 OPINION_MYSQL_USER / OPINION_MYSQL_PASSWORD" >&2; exit 1; }
F=$(umask 077 && mktemp) || exit 1; trap 'rm -f "$F"' EXIT
printf '[client]\nuser=%s\npassword=%s\n' "$OPINION_MYSQL_USER" "$OPINION_MYSQL_PASSWORD" > "$F"
mysql --defaults-extra-file="$F" --batch --connect-timeout=8 --default-character-set=utf8mb4 -h 127.0.0.1 -P 3306 db_ieg_spider
"""
ESC = {"n": "\n", "t": "\t", "0": "\0", "\\": "\\"}


def q_test(sql):
    r = subprocess.run(["bash", "-c", MYSQL, "bash", DBQ], input=sql, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        tip = "\nSSH 隧道（127.0.0.1:3306）没开，先开隧道" if re.search(r"Can't connect|Lost connection", r.stderr) else ""
        sys.exit("测试库查询失败: " + r.stderr[-500:] + tip + "\nSQL: " + sql)
    # --batch 会把换行、制表符转义，所以一行就是一条记录
    lines = [x.split("\t") for x in r.stdout.split("\n") if x]
    val = lambda v: None if v == "NULL" else re.sub(r"\\([nt0\\])", lambda m: ESC[m[1]], v)
    return [dict(zip(lines[0], map(val, x))) for x in lines[1:]]


def q(sql):
    if args.env == "test":
        return q_test(sql)
    r = subprocess.run([sys.executable, DB, "query", "--schema", "db_opinion_prod", "--sql", sql], capture_output=True, text=True)
    i = r.stdout.find("{")
    try:
        d = json.loads(r.stdout[i:]) if i >= 0 else {}
    except ValueError:
        d = {}
    if "rows" not in d:  # 报错不能当成"没有数据"
        sys.exit("查询失败: " + (d.get("error") or r.stdout[-500:] + r.stderr[-500:]) + "\nSQL: " + sql)
    return d["rows"]


def paged(select, where, alias):
    """按主键翻页，避免一次取太多超过 25 秒限制。"""
    out, last = [], 0
    while True:
        rows = q(f"{select} WHERE {where} AND {alias}.id > {last} ORDER BY {alias}.id LIMIT {PAGE}")
        out += rows
        if len(rows) < PAGE:
            return out
        last = int(rows[-1]["id"])


def width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def table(title, rows, cols):
    print(f"\n## {title}（{len(rows)}）")
    if not rows:
        return
    body = [[str(r.get(k) if r.get(k) is not None else "") for k, _ in cols] for r in rows]
    head = [h for _, h in cols]
    w = [max(width(x[i]) for x in [head] + body) for i in range(len(cols))]
    for x in [head] + body:
        print("  ".join(c + " " * (w[i] - width(c)) for i, c in enumerate(x)).rstrip())


def state(t):
    """到期后 cron 会自动写 is_paused=1，所以"暂停"要结合截止日期看。"""
    ended = t["ended"] == "1"
    if t["status"] == "0":
        return "已删除"
    if t["is_paused"] == "1":
        return "已到期（已暂停）" if ended else "已暂停"
    return "已到期" if ended else "运行中"


TASK_COLS = ("t.id, t.game_id, t.user_name, t.name, CONCAT('每', t.interval_value, ' ', t.interval_unit) cycle, t.start_date, "
             "t.cycle_end_date, t.timezone, t.status, t.is_paused, t.last_executed, t.create_time, t.short_url, "
             "t.cycle_end_date < NOW() ended")
ADV_COLS = ("a.id, a.task_id, a.game_id, a.user_name, a.scenario, a.task_type, a.model_type, a.status, a.is_count, "
            "a.short_url, a.create_time, a.update_time")
EXEC_COLS = "e.id, e.t_id, e.start_date, e.end_date, e.task_type, e.status, e.task_id, LEFT(e.error_message, 160) error, e.create_time"


def get_task(tid):
    rows = q(f"SELECT {TASK_COLS} FROM {R} t WHERE t.id = {int(tid)}")
    for t in rows:
        t["state"] = state(t)
    return rows


def show_task(rows):
    table("例行任务配置", rows, [("id", "例行ID"), ("name", "任务名"), ("user_name", "创建人"), ("cycle", "周期"), ("state", "状态"),
          ("start_date", "首个周期开始"), ("cycle_end_date", "截止"), ("last_executed", "最近执行"), ("timezone", "时区"), ("game_id", "game_id")])


def execs(where, limit):
    rows = q(f"SELECT {EXEC_COLS}, a.status adv_status, a.model_type FROM {X} e LEFT JOIN {A} a ON a.task_id = e.task_id AND e.task_id <> '' "
             f"WHERE {where} ORDER BY e.id DESC LIMIT {limit}")
    for r in rows:
        r["mode"] = MODE.get(r["task_type"], r["task_type"])
        r["result"] = r["adv_status"] or ("无数据，未生成" if "not data" in (r["error"] or "") else r["error"] or "尚未创建总结")
    return rows


def show_execs(rows):
    table("执行记录", rows, [("id", "执行ID"), ("start_date", "数据开始"), ("end_date", "数据结束"), ("mode", "模式"),
          ("status", "执行状态"), ("result", "总结结果"), ("task_id", "总结 task_id"), ("create_time", "执行时间")])


def show_adv(rows, title="总结记录"):
    for r in rows:
        r["mode"] = MODE.get(r["task_type"], r["task_type"])
    table(title, rows, [("task_id", "task_id"), ("source", "来源"), ("mode", "模式"), ("model_type", "模型"), ("status", "状态"),
          ("user_name", "创建人"), ("create_time", "创建"), ("update_time", "更新")])


def sources(rows):
    """来源：repeat 看 scenario；关键词分析的例行不写 repeat，只能反查队列表。"""
    ids = ",".join(f"'{r['task_id']}'" for r in rows if re.fullmatch(r"[\w-]+", r["task_id"] or ""))
    kw = {k["summary_task_id"]: k for k in q(
        f"SELECT id, task_id, category, task_type, status, summary_task_id FROM {K} WHERE summary_task_id IN ({ids})")} if ids else {}
    for r in rows:
        k = kw.get(r["task_id"])
        if r["scenario"] == "repeat":
            r["source"] = "自定义总结-例行"
        elif k:
            r["source"] = "关键词分析-" + {"recurring": "例行", "temporary": "一次性"}.get(k["task_type"], k["task_type"])
            r["keyword_task_id"], r["keyword_queue_id"] = k["task_id"], k["id"]
        else:
            r["source"] = r["scenario"] or "一次性"
    return rows


def find(a):
    out = {}
    if a.exec:
        rows = execs(f"e.id = {a.exec}", 1)
        if not rows:
            sys.exit(f"{ENVS[a.env]} 没有执行记录 {a.exec}")
        out["repeat_task"], out["executions"] = get_task(rows[0]["t_id"]), rows
        key = rows[0]["task_id"]
        if key:
            out.update(find_summary(key))
    elif not a.key:
        sys.exit("需要 key 或 --exec")
    elif a.key.isdigit():
        out["repeat_task"] = get_task(a.key)
        if not out["repeat_task"]:
            sys.exit(f"{ENVS[a.env]} 没有例行任务 {a.key}（纯数字按例行任务 ID 查；执行记录用 --exec）")
        out["executions"] = execs(f"e.t_id = {int(a.key)}", a.limit)
    elif re.fullmatch(r"[0-9a-fA-F]{32}", a.key):
        out["repeat_task"] = [t for r in q(f"SELECT id FROM {R} WHERE short_url = '{a.key}'") for t in get_task(r["id"])]
        out["summaries"] = sources(q(f"SELECT {ADV_COLS} FROM {A} a WHERE a.short_url = '{a.key}' ORDER BY a.id DESC LIMIT {a.limit}"))
        if out["repeat_task"]:
            out["executions"] = execs(f"e.t_id = {out['repeat_task'][0]['id']}", a.limit)
        if not (out["repeat_task"] or out["summaries"]):
            sys.exit(f"{ENVS[a.env]} 里这个 short_url 没有对应的例行任务或总结")
    elif re.fullmatch(r"[\w-]+", a.key):
        out.update(find_summary(a.key))
        e = execs(f"e.task_id = '{a.key}'", 1)
        s = out["summary"][0]
        if e:
            out["repeat_task"], out["executions"] = get_task(e[0]["t_id"]), e
        elif s["scenario"] == "repeat":
            # short_url 两张表排序规则不同，不能 JOIN，分两次查
            out["repeat_task"] = [t for r in q(f"SELECT id FROM {R} WHERE short_url = '{s['short_url']}'") for t in get_task(r["id"])]
            out["note"] = "这条例行总结没有执行记录指向它，可能是重复生成的，用 dups 确认"
    else:
        sys.exit("key 格式不认识")
    if a.json:
        return print(json.dumps(out, ensure_ascii=False, indent=1))
    if out.get("repeat_task"):
        show_task(out["repeat_task"])
    if "executions" in out:
        show_execs(out["executions"])
    if out.get("summaries"):
        show_adv(out["summaries"], "同一 short_url 的总结")
    if out.get("summary"):
        s = out["summary"][0]
        show_adv(out["summary"])
        if s.get("keyword_task_id"):
            print(f"关键词分析任务 {s['keyword_task_id']}，队列记录 {s['keyword_queue_id']}")
        print(f"事件数 {s['events']}（普通模式没有事件）；正文 {s['summary_len']} 字节；game_id {s['game_id']}；short_url {s['short_url']}")
        print("life_tree：")
        for step in (s["life_tree"] or "").split(" | "):
            if step.strip():
                print("  " + step.strip())
        if s["status"] != "success":
            print("算法响应：" + (s["resp"] or "空"))
    if out.get("note"):
        print("\n注意：" + out["note"])


def find_summary(task_id):
    rows = q(f"SELECT {ADV_COLS}, RIGHT(a.life_tree, 3000) life_tree, LEFT(a.gpt_server_response, 500) resp, LENGTH(IFNULL(a.summary, '')) summary_len, "
             f"(SELECT COUNT(*) FROM {EV} v WHERE v.task_id = a.task_id) events FROM {A} a WHERE a.task_id = '{task_id}'")
    if not rows:
        sys.exit(f"{ENVS[args.env]} 主表没有 {task_id}")
    return {"summary": sources(rows)}


def span(a, col):
    return f"{col} >= '{a.since}'" + (f" AND {col} < '{a.until}'" if a.until else "")


def load_adv(a):
    return paged(f"SELECT a.id, a.task_id, a.short_url, a.status, a.create_time, MD5(JSON_UNQUOTE(JSON_EXTRACT(a.params, '$.sql'))) h FROM {A} a",
                 f"a.scenario = 'repeat' AND {span(a, 'a.create_time')}", "a")


def runs(a):
    where = [f"t.create_time >= '{a.since}'" if a.new else "1 = 1"]
    if a.game:
        where.append(f"t.game_id = '{a.game}'")
    if a.new and a.until:
        where.append(f"t.create_time < '{a.until}'")
    tasks = q(f"SELECT {TASK_COLS} FROM {R} t WHERE {' AND '.join(where)} ORDER BY t.id")
    ex = paged(f"SELECT e.id, e.t_id, e.status, e.task_id, e.error_message LIKE '%not data%' nodata, a.status adv FROM {X} e "
               f"LEFT JOIN {A} a ON a.task_id = e.task_id AND e.task_id <> ''", span(a, "e.create_time"), "e")
    by = collections.defaultdict(list)
    for e in ex:
        by[e["t_id"]].append(e)
    made = collections.Counter(x["short_url"] for x in load_adv(a))
    rows = []
    for t in tasks:
        es = by[t["id"]]
        if not es and not a.new:
            continue
        t.update(state=state(t), n=len(es), ok=sum(e["adv"] == "success" for e in es), nodata=sum(e["nodata"] == "1" for e in es),
                 made=made[t["short_url"]])
        t["other"] = t["n"] - t["ok"] - t["nodata"]
        rows.append(t)
    if a.json:
        return print(json.dumps(rows, ensure_ascii=False, indent=1))
    table("例行任务执行情况", rows, [("id", "例行ID"), ("name", "任务名"), ("user_name", "创建人"), ("cycle", "周期"), ("state", "当前状态"),
          ("n", "执行"), ("ok", "成功"), ("nodata", "无数据"), ("other", "其他"), ("made", "主表条数"), ("last_executed", "最近执行"), ("cycle_end_date", "截止")])
    s = {k: sum(r[k] for r in rows) for k in ("n", "ok", "nodata", "other", "made")}
    print(f"\n合计：执行 {s['n']}，成功 {s['ok']}，无数据 {s['nodata']}，其他（失败或未完成）{s['other']}；主表 {s['made']} 条。主表多于成功数时用 dups 看重复生成")


def dups(a):
    g = collections.defaultdict(list)
    for x in load_adv(a):
        g[(x["short_url"], x["h"])].append(x)
    names = {t["short_url"]: t for t in q(f"SELECT {TASK_COLS} FROM {R} t")}
    rows = {}
    for (su, _), xs in g.items():
        if len(xs) < 2:
            continue
        t = names.get(su, {})
        r = rows.setdefault(su, {"id": t.get("id", "?"), "name": t.get("name", ""), "periods": 0, "extra": 0, "max": 0, "sample": ""})
        r["periods"] += 1
        r["extra"] += len(xs) - 1
        r["max"] = max(r["max"], len(xs))
        r["sample"] = " ".join(x["task_id"] for x in xs[:3])
    rows = sorted(rows.values(), key=lambda r: -r["extra"])
    if a.json:
        return print(json.dumps(rows, ensure_ascii=False, indent=1))
    table("重复生成", rows, [("id", "例行ID"), ("name", "任务名"), ("periods", "涉及周期"), ("extra", "多出条数"), ("max", "单周期最多"), ("sample", "最近一组 task_id")])
    print(f"\n合计多出 {sum(r['extra'] for r in rows)} 条")


def day(s):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d( \d\d:\d\d:\d\d)?", s):
        raise argparse.ArgumentTypeError("用 YYYY-MM-DD 或 'YYYY-MM-DD HH:MM:SS'")
    return s


def gid(s):
    if not re.fullmatch(r"\w+", s):
        raise argparse.ArgumentTypeError("game_id 格式不对")
    return s


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = p.add_subparsers(dest="cmd", required=True)
f = sub.add_parser("find"); f.add_argument("key", nargs="?"); f.add_argument("--exec", type=int); f.add_argument("--limit", type=int, default=10); f.set_defaults(fn=find)
for n, fn in (("runs", runs), ("dups", dups)):
    s = sub.add_parser(n); s.add_argument("--since", type=day, required=True); s.add_argument("--until", type=day, help="不含当天"); s.set_defaults(fn=fn)
    if n == "runs":
        s.add_argument("--game", type=gid); s.add_argument("--new", action="store_true")
for s in sub.choices.values():
    s.add_argument("--json", action="store_true")
    s.add_argument("--env", choices=list(ENVS), default="release", help="默认 release；用户明确说测试才用 test")
args = p.parse_args()
print("环境：" + ENVS[args.env], file=sys.stderr if args.json else sys.stdout, flush=True)
args.fn(args)
