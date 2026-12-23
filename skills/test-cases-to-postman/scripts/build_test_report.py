#!/usr/bin/env python3
"""Newman JSON + test_cases.tested.md → 统一风格的单文件 HTML 测试用例报告。

阶段 B 跑完自动调用；也可单独 `tc2postman run --stage report` 重生成（不跑测）。
输出与 Newman 原生 report-<env>.html 分离，后者继续供阶段 D 截图使用。

设计：单文件、内联 CSS/JS、无外部依赖、无网络请求，双击即可打开。
配色遵循「HTML 默认白色主题」规范。
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _newman_parse import (  # noqa: E402
    base_case_id,
    parse_cases_from_md,
    run_duration_seconds,
    step_id_from_name,
    summarize_steps,
)
from _workdir import resolve_workdir  # noqa: E402

CSS = r"""
:root{
  --bg:#f7f8fa; --panel:#ffffff; --panel2:#f1f3f7; --line:#e2e5eb;
  --txt:#1a1d23; --mut:#6b7280; --acc:#2563eb;
  --green:#16a34a; --amber:#d97706; --red:#dc2626;
  --purple:#7c3aed; --pink:#db2777;
  --ok-bg:#f0fdf4; --ok-line:#bbf7d0;
  --warn-bg:#fffbeb; --warn-line:#fde68a;
  --err-bg:#fef2f2; --err-line:#fecaca;
  --radius:12px; --shadow:0 1px 2px rgba(16,24,40,.04),0 8px 24px rgba(16,24,40,.05);
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--txt);font-size:14px;line-height:1.65;
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased}
.wrap{max-width:1180px;margin:0 auto;padding:28px 24px 72px}
a{color:var(--acc);text-decoration:none}
code,pre,.mono{font-family:"SFMono-Regular",Consolas,"Liberation Mono",Menlo,monospace}

/* ---------- header ---------- */
.topbar{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;flex-wrap:wrap;margin-bottom:20px}
.brand{display:flex;align-items:center;gap:14px}
.brand-mark{width:46px;height:46px;border-radius:13px;flex:none;
  background:linear-gradient(135deg,var(--acc),var(--purple));color:#fff;
  display:flex;align-items:center;justify-content:center;font-weight:800;font-size:15px;letter-spacing:.5px;
  box-shadow:0 6px 16px rgba(37,99,235,.22)}
.topbar h1{font-size:22px;line-height:1.3;margin:0;font-weight:700;letter-spacing:-.2px}
.subtitle{margin:4px 0 0;color:var(--mut);font-size:13px;max-width:760px}
.meta{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.badge{display:inline-flex;align-items:center;gap:6px;padding:5px 11px;border-radius:999px;
  font-size:12px;font-weight:600;border:1px solid var(--line);background:var(--panel)}
.badge.env{background:#eef2ff;border-color:#c7d2fe;color:#4338ca}
.meta-time{color:var(--mut);font-size:12px}

/* ---------- banner ---------- */
.banner{display:flex;align-items:center;gap:18px;padding:18px 22px;border-radius:var(--radius);
  border:1px solid var(--ok-line);background:linear-gradient(100deg,var(--ok-bg),#fff 72%);
  box-shadow:var(--shadow);margin-bottom:18px}
.banner.fail{border-color:var(--err-line);background:linear-gradient(100deg,var(--err-bg),#fff 72%)}
.banner.warn{border-color:var(--warn-line);background:linear-gradient(100deg,var(--warn-bg),#fff 72%)}
.banner-icon{width:42px;height:42px;border-radius:50%;flex:none;display:flex;align-items:center;justify-content:center;
  font-size:21px;font-weight:700;background:var(--green);color:#fff}
.banner.fail .banner-icon{background:var(--red)}
.banner.warn .banner-icon{background:var(--amber)}
.banner-txt{flex:1;min-width:0}
.banner-txt strong{display:block;font-size:16px;font-weight:700}
.banner-txt span{color:var(--mut);font-size:13px}
.banner-rate{text-align:right;flex:none}
.banner-rate b{display:block;font-size:30px;line-height:1.1;font-weight:800;color:var(--green);letter-spacing:-1px}
.banner.fail .banner-rate b{color:var(--red)}
.banner.warn .banner-rate b{color:var(--amber)}
.banner-rate small{color:var(--mut);font-size:11px;letter-spacing:.5px}
.pbar{height:6px;border-radius:99px;background:var(--panel2);overflow:hidden;margin-top:8px;max-width:260px}
.pbar i{display:block;height:100%;border-radius:99px;background:var(--green)}
.banner.fail .pbar i{background:var(--red)}

/* ---------- KPI ---------- */
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:12px;margin-bottom:18px}
.kpi{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:14px 16px;box-shadow:var(--shadow);
  transition:transform .15s ease,box-shadow .15s ease}
.kpi:hover{transform:translateY(-2px);box-shadow:0 6px 20px rgba(16,24,40,.09)}
.kpi-label{color:var(--mut);font-size:12px;display:block}
.kpi-value{font-size:24px;font-weight:750;letter-spacing:-.5px;display:block;margin:2px 0 1px}
.kpi-sub{font-size:11px;color:var(--mut)}
.kpi-sub .ok{color:var(--green);font-weight:600}
.kpi-sub .bad{color:var(--red);font-weight:600}

/* ---------- toolbar ---------- */
.toolbar{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:10px;flex-wrap:wrap;
  padding:11px 13px;margin-bottom:18px;border:1px solid var(--line);border-radius:var(--radius);
  background:rgba(247,248,250,.94);backdrop-filter:blur(10px);box-shadow:var(--shadow)}
.seg{display:inline-flex;background:var(--panel2);border:1px solid var(--line);border-radius:9px;padding:3px;gap:2px}
.seg button{border:0;background:transparent;color:var(--mut);font-size:12.5px;font-weight:600;
  padding:6px 13px;border-radius:7px;cursor:pointer;transition:.15s}
.seg button:hover{color:var(--txt)}
.seg button.active{background:var(--panel);color:var(--acc);box-shadow:0 1px 3px rgba(16,24,40,.1)}
.toolbar select,.toolbar input{font:inherit;font-size:12.5px;color:var(--txt);background:var(--panel);
  border:1px solid var(--line);border-radius:9px;padding:7px 10px;outline:none}
.toolbar input{flex:1;min-width:190px}
.toolbar input:focus,.toolbar select:focus{border-color:var(--acc);box-shadow:0 0 0 3px rgba(37,99,235,.1)}
.tbtn{border:1px solid var(--line);background:var(--panel);color:var(--mut);font-size:12.5px;font-weight:600;
  padding:7px 12px;border-radius:9px;cursor:pointer}
.tbtn:hover{color:var(--acc);border-color:var(--acc)}
.vcount{margin-left:auto;color:var(--mut);font-size:12px;white-space:nowrap}
.empty{text-align:center;color:var(--mut);padding:48px 0;background:var(--panel);border:1px dashed var(--line);border-radius:var(--radius)}

/* ---------- groups ---------- */
.group{margin-bottom:22px}
.group-head{display:flex;align-items:center;gap:10px;margin:0 2px 10px}
.group-head::before{content:"";width:4px;height:17px;border-radius:3px;background:var(--acc)}
.group-head h2{font-size:15px;margin:0;font-weight:700}
.group-stat{font-size:12px;color:var(--mut);background:var(--panel2);border:1px solid var(--line);
  padding:2px 9px;border-radius:99px}

/* ---------- case card ---------- */
.case{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);
  margin-bottom:9px;box-shadow:var(--shadow);overflow:hidden;transition:border-color .15s,box-shadow .15s}
.case:hover{border-color:#cfd6e4;box-shadow:0 4px 16px rgba(16,24,40,.08)}
.case.fail{border-left:3px solid var(--red)}
.case.pass{border-left:3px solid var(--green)}
.case.todo{border-left:3px solid var(--amber)}
.case-head{display:flex;align-items:center;gap:11px;padding:13px 16px;cursor:pointer;user-select:none;flex-wrap:wrap}
.case-head:hover{background:#fafbfd}
.dot{width:9px;height:9px;border-radius:50%;flex:none;background:var(--green);box-shadow:0 0 0 3px var(--ok-bg)}
.case.fail .dot{background:var(--red);box-shadow:0 0 0 3px var(--err-bg)}
.case.todo .dot{background:var(--amber);box-shadow:0 0 0 3px var(--warn-bg)}
.case-id{font-size:12px;font-weight:700;color:var(--acc);background:#eef2ff;border:1px solid #dbe4ff;
  padding:2px 8px;border-radius:6px;flex:none}
.case-title{font-weight:650;flex:1;min-width:180px}
.case-tags{display:flex;gap:7px;flex-wrap:wrap}
.tag{font-size:11px;color:var(--mut);background:var(--panel2);border:1px solid var(--line);
  padding:2px 8px;border-radius:99px;white-space:nowrap}
.tag.ok{color:var(--green);background:var(--ok-bg);border-color:var(--ok-line)}
.tag.bad{color:var(--red);background:var(--err-bg);border-color:var(--err-line)}
.chevron{color:var(--mut);font-size:12px;transition:transform .2s;flex:none}
.case.open .chevron{transform:rotate(180deg)}
.case-body{display:none;border-top:1px solid var(--line);padding:16px}
.case.open .case-body{display:block}

/* ---------- case description ---------- */
.desc{background:var(--panel2);border:1px solid var(--line);border-radius:9px;padding:12px 14px;margin-bottom:14px}
.desc-row{display:flex;gap:10px;font-size:13px}
.desc-row+.desc-row{margin-top:8px;padding-top:8px;border-top:1px dashed var(--line)}
.desc-k{flex:none;width:52px;color:var(--mut);font-weight:600;font-size:12px;padding-top:1px}
.desc-row p{margin:0;color:var(--txt)}
.desc-row code{background:var(--panel);border:1px solid var(--line);border-radius:4px;padding:0 4px;font-size:12px}

/* ---------- steps ---------- */
.steps-title{font-size:12px;font-weight:700;color:var(--mut);letter-spacing:.5px;margin:0 0 9px}
.step{background:#fbfcfe;border:1px solid var(--line);border-radius:9px;margin-bottom:8px;overflow:hidden}
.step.fail{background:var(--err-bg);border-color:var(--err-line)}
.step-head{display:flex;align-items:center;gap:9px;padding:9px 12px;font-size:12.5px;flex-wrap:wrap}
.step-sid{font-weight:700;color:var(--purple);font-size:11.5px;flex:none}
.step-name{font-weight:600;flex:1;min-width:140px}
.step-meta{display:flex;gap:6px;flex-wrap:wrap}
.step-body{border-top:1px dashed var(--line);padding:11px 12px}
.reqline{display:flex;align-items:center;gap:8px;margin-bottom:9px;flex-wrap:wrap}
.method{font-size:10.5px;font-weight:800;color:#fff;background:var(--acc);padding:2px 7px;border-radius:5px;letter-spacing:.5px}
.reqline code{font-size:11.5px;color:var(--mut);word-break:break-all}
details{margin-top:7px}
details summary{cursor:pointer;font-size:12px;color:var(--mut);font-weight:600;list-style:none;padding:3px 0;user-select:none}
details summary::-webkit-details-marker{display:none}
details summary::before{content:"▸ ";color:var(--acc)}
details[open] summary::before{content:"▾ "}
pre{margin:6px 0 0;padding:10px 12px;background:var(--panel);border:1px solid var(--line);border-radius:7px;
  font-size:11.5px;line-height:1.55;max-height:260px;overflow:auto;white-space:pre-wrap;word-break:break-word;color:#334155}
.asserts{margin-top:9px;display:flex;flex-direction:column;gap:5px}
.assert{display:flex;gap:8px;align-items:flex-start;font-size:12px;padding:6px 9px;border-radius:7px;
  background:var(--ok-bg);border:1px solid var(--ok-line)}
.assert.bad{background:var(--err-bg);border-color:var(--err-line)}
.assert.skip{background:var(--panel2);border-color:var(--line);color:var(--mut)}
.assert .mark{font-weight:800;flex:none;color:var(--green)}
.assert.bad .mark{color:var(--red)}
.assert .txt{flex:1;min-width:0;word-break:break-word}
.assert .err{display:block;color:var(--red);font-size:11.5px;margin-top:3px}

/* ---------- footer ---------- */
.footer{margin-top:30px;padding-top:16px;border-top:1px solid var(--line);color:var(--mut);font-size:12px;
  display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
.footer code{font-size:11.5px}

@media(max-width:900px){.kpis{grid-template-columns:repeat(3,1fr)}}
@media(max-width:640px){
  .wrap{padding:18px 14px 48px}.kpis{grid-template-columns:repeat(2,1fr)}
  .banner{flex-wrap:wrap}.banner-rate{text-align:left}.vcount{margin-left:0;width:100%}
}
@media print{
  body{background:#fff}.toolbar,.chevron,.no-print{display:none!important}
  .case-body{display:block!important}.case,.kpi,.banner{box-shadow:none;break-inside:avoid}
  .wrap{max-width:none;padding:0}
}
"""

JS = r"""
(function(){
  var cases = Array.prototype.slice.call(document.querySelectorAll('.case'));
  var groups = Array.prototype.slice.call(document.querySelectorAll('.group'));
  var filter = 'all';
  var search = document.getElementById('search');
  var sec = document.getElementById('section-filter');
  var count = document.getElementById('visible-count');
  var empty = document.getElementById('empty');
  function apply(){
    var q = (search.value || '').trim().toLowerCase();
    var s = sec.value;
    var visible = 0;
    cases.forEach(function(c){
      var okStatus = (filter === 'all') || (c.dataset.status === filter);
      var okSec = !s || (c.dataset.section === s);
      var okQ = !q || (c.dataset.search || '').toLowerCase().indexOf(q) !== -1;
      var show = okStatus && okSec && okQ;
      c.style.display = show ? '' : 'none';
      if (show) visible++;
    });
    groups.forEach(function(g){
      var any = Array.prototype.slice.call(g.querySelectorAll('.case'))
        .some(function(c){ return c.style.display !== 'none'; });
      g.style.display = any ? '' : 'none';
    });
    count.textContent = '显示 ' + visible + ' / ' + cases.length + ' 条用例';
    empty.style.display = visible ? 'none' : '';
  }
  Array.prototype.forEach.call(document.querySelectorAll('[data-filter]'), function(b){
    b.addEventListener('click', function(){
      Array.prototype.forEach.call(document.querySelectorAll('[data-filter]'), function(x){
        x.classList.remove('active');
      });
      b.classList.add('active');
      filter = b.dataset.filter;
      apply();
    });
  });
  search.addEventListener('input', apply);
  sec.addEventListener('change', apply);
  document.getElementById('expand-all').addEventListener('click', function(){
    cases.forEach(function(c){ c.classList.add('open'); });
  });
  document.getElementById('collapse-all').addEventListener('click', function(){
    cases.forEach(function(c){ c.classList.remove('open'); });
  });
  cases.forEach(function(c){
    c.querySelector('.case-head').addEventListener('click', function(){ c.classList.toggle('open'); });
  });
  apply();
})();
"""


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def response_text(ex: dict) -> str:
    stream = (ex.get("response") or {}).get("stream")
    if isinstance(stream, dict) and stream.get("type") == "Buffer":
        try:
            return bytes(stream.get("data") or []).decode("utf-8", errors="replace")
        except Exception:
            return ""
    if isinstance(stream, str):
        return stream
    return ""


def pretty_body(text: str, limit: int = 2400) -> str:
    if not text:
        return ""
    try:
        text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
    except (ValueError, TypeError):
        pass
    if len(text) > limit:
        text = text[:limit] + "\n… （已截断，完整响应见 postman/newman-report.json）"
    return text


def request_url(ex: dict) -> str:
    u = (ex.get("request") or {}).get("url")
    if isinstance(u, dict):
        protocol = u.get("protocol") or "http"
        host = ".".join(str(x) for x in (u.get("host") or []))
        port = u.get("port")
        path = "/".join(str(x) for x in (u.get("path") or []))
        query = u.get("query") or []
        qs = "&".join(
            f"{esc(q.get('key'))}={esc(q.get('value'))}" for q in query if isinstance(q, dict) and q.get("key")
        )
        return f"{protocol}://{host}{':' + str(port) if port else ''}/{path}" + (("?" + qs) if qs else "")
    return str(u or "")


def fmt_ms(ms) -> str:
    try:
        v = float(ms)
    except (TypeError, ValueError):
        return "—"
    return f"{v / 1000:.1f}s" if v >= 1000 else f"{int(v)}ms"


def extract_desc(body_lines: list[str]) -> tuple[str, str]:
    how = expect = ""
    for line in body_lines:
        s = line.strip()
        if s.startswith("- **怎么测**：") and not how:
            how = s.split("：", 1)[1].strip()
        elif s.startswith("- **期望**：") and not expect:
            expect = s.split("：", 1)[1].strip()
    return how, expect


def inline_md(text: str) -> str:
    """把用例描述里的 `code` 反引号转成 <code>，其余 HTML 转义。"""
    out, parts = [], text.split("`")
    for i, part in enumerate(parts):
        out.append(f"<code>{esc(part)}</code>" if i % 2 else esc(part).replace("**", ""))
    return "".join(out)


def render_assertions(ex: dict) -> str:
    rows = []
    for a in ex.get("assertions") or []:
        err = a.get("error")
        skipped = a.get("skipped")
        label = a.get("assertion") or "(未命名断言)"
        if err:
            msg = (err.get("message") or err.get("test") or str(err)) if isinstance(err, dict) else str(err)
            rows.append(
                '<div class="assert bad"><span class="mark">✕</span><span class="txt">'
                + esc(label)
                + '<span class="err">'
                + esc(msg)
                + "</span></span></div>"
            )
        elif skipped:
            rows.append('<div class="assert skip"><span class="mark">–</span><span class="txt">' + esc(label) + "（跳过）</span></div>")
        else:
            rows.append('<div class="assert"><span class="mark">✓</span><span class="txt">' + esc(label) + "</span></div>")
    return '<div class="asserts">' + "".join(rows) + "</div>" if rows else ""


def render_step(sid: str, per_step: dict, ex: dict | None) -> str:
    info = per_step.get(sid, {})
    ok = info.get("ok", True)
    name = info.get("name") or sid
    prefix = f"[{sid}]"
    if name.startswith(prefix):
        name = name[len(prefix):].strip()  # 徽章已显示编号，避免重复
    passed, total = info.get("passed", 0), info.get("total", 0)
    resp = (ex or {}).get("response") or {}
    status = resp.get("code", "—")
    status_txt = resp.get("status", "")
    rt = fmt_ms(resp.get("responseTime"))
    body = pretty_body(response_text(ex)) if ex else ""
    req = (ex or {}).get("request") or {}
    req_raw = (req.get("body") or {}).get("raw") if isinstance(req.get("body"), dict) else ""
    req_fmt = pretty_body(req_raw, limit=1600) if req_raw else ""

    parts = [
        '<div class="step' + ("" if ok else " fail") + '">',
        '<div class="step-head">',
        f'<span class="step-sid">{esc(sid)}</span>',
        f'<span class="step-name">{esc(name)}</span>',
        '<span class="step-meta">',
        f'<span class="tag">HTTP {esc(status)}</span>',
        f'<span class="tag">{esc(rt)}</span>',
        f'<span class="tag {"ok" if ok else "bad"}">{passed}/{total} 断言</span>',
        "</span></div>",
        '<div class="step-body">',
        '<div class="reqline"><span class="method">' + esc(req.get("method") or "POST") + "</span>",
        f"<code>{esc(request_url(ex))}</code></div>",
    ]
    if req_fmt:
        parts.append("<details><summary>请求体</summary><pre>" + esc(req_fmt) + "</pre></details>")
    if ex:
        parts.append(render_assertions(ex))
    if body:
        parts.append("<details><summary>响应体</summary><pre>" + esc(body) + "</pre></details>")
    parts.append("</div></div>")
    return "".join(parts)


def build(run: dict, cases: list[dict], title: str, subtitle: str, env_label: str) -> str:
    per_step, per_case, stats = summarize_steps(run)
    exec_by_sid = {
        step_id_from_name(ex.get("item", {}).get("name", "")): ex
        for ex in run.get("executions", [])
    }

    assertions = stats.get("assertions", {}) or {}
    a_total = assertions.get("total", 0)
    a_failed = assertions.get("failed", 0)
    a_pass = a_total - a_failed
    requests = stats.get("requests", {}) or {}
    req_total = requests.get("total", 0)
    req_failed = requests.get("failed", 0)
    timings = run.get("timings", {}) or {}
    duration = run_duration_seconds(run, stats)
    avg = timings.get("responseAverage", 0)
    slow = timings.get("responseMax", 0)

    case_total = len(cases)
    case_pass = sum(1 for c in cases if not per_case.get(c["id"], {}).get("failed_steps"))
    case_fail = sum(1 for c in cases if per_case.get(c["id"], {}).get("failed_steps"))
    case_todo = case_total - case_pass - case_fail
    rate = round(100 * a_pass / a_total, 1) if a_total else 0.0
    all_ok = a_failed == 0 and case_fail == 0 and req_failed == 0
    banner_cls = "" if all_ok else ("fail" if case_fail or a_failed else "warn")
    headline = "全部通过" if all_ok else ("存在失败用例" if case_fail or a_failed else "存在未跑用例")
    desc = (
        f"{case_total} 条用例 / {len(per_step)} 个 step / {a_pass} 条断言通过"
        if all_ok
        else f"{case_pass} 通过 · {case_fail} 失败 · {case_todo} 未跑，{a_failed} 条断言失败"
    )

    kpis = [
        ("用例总数", str(case_total), f'<span class="ok">{case_pass} 通过</span> / {case_fail} 失败'),
        ("断言通过率", f"{rate}%", f'{a_pass} / {a_total} 条断言'),
        ("断言失败", str(a_failed), '<span class="ok">0 FAIL</span>' if a_failed == 0 else '<span class="bad">需排查</span>'),
        ("请求数", str(req_total), f'{req_failed} 个请求失败' if req_failed else "全部成功"),
        ("总耗时", f"{duration:.1f}s", f"平均 {fmt_ms(avg)}"),
        ("最慢请求", fmt_ms(slow), f"标准差 {fmt_ms(timings.get('responseSd', 0))}"),
    ]
    kpi_html = "".join(
        '<div class="kpi"><span class="kpi-label">' + esc(k) + '</span><span class="kpi-value">'
        + esc(v) + '</span><span class="kpi-sub">' + sub + "</span></div>"
        for k, v, sub in kpis
    )

    # 分组（保持 md 顺序）
    sections: dict[str, list[dict]] = {}
    for c in cases:
        sections.setdefault(c["section"], []).append(c)

    section_options = "".join(
        f'<option value="{esc(s)}">{esc(s)}</option>' for s in sections
    )

    groups_html = []
    for section, group_cases in sections.items():
        g_pass = sum(1 for c in group_cases if not per_case.get(c["id"], {}).get("failed_steps"))
        g_fail = sum(1 for c in group_cases if per_case.get(c["id"], {}).get("failed_steps"))
        stat = f"{len(group_cases)} 条 · {g_pass} 通过" + (f" · {g_fail} 失败" if g_fail else "")
        cards = []
        for c in group_cases:
            cid = c["id"]
            pc = per_case.get(cid)
            if not pc:
                status, label, passed, total = "todo", "未跑", 0, 0
            else:
                passed, total = pc["passed"], pc["total"]
                status = "fail" if pc["failed_steps"] else "pass"
                label = "FAIL" if pc["failed_steps"] else "PASS"
            how, expect = extract_desc(c["body"])
            step_ids = pc["steps"] if pc else []
            step_ms = sum(
                float((exec_by_sid.get(s, {}).get("response") or {}).get("responseTime") or 0)
                for s in step_ids
            )
            search_blob = " ".join([cid, c["title"], " ".join(step_ids)]).lower()
            desc_rows = ""
            if how:
                desc_rows += '<div class="desc-row"><span class="desc-k">怎么测</span><p>' + inline_md(how) + "</p></div>"
            if expect:
                desc_rows += '<div class="desc-row"><span class="desc-k">期望</span><p>' + inline_md(expect) + "</p></div>"
            steps_html = "".join(
                render_step(s, per_step, exec_by_sid.get(s)) for s in step_ids
            )
            if not steps_html:
                steps_html = '<div class="step"><div class="step-body" style="color:var(--mut)">collection 中无对应 step</div></div>'
            cards.append(
                '<article class="case ' + status + (" open" if status == "fail" else "") + '"'
                + f' data-status="{status}" data-section="{esc(section)}" data-search="{esc(search_blob)}">'
                + '<div class="case-head"><span class="dot"></span>'
                + f'<span class="case-id">{esc(cid)}</span><span class="case-title">{esc(c["title"])}</span>'
                + '<span class="case-tags">'
                + f'<span class="tag {"bad" if status == "fail" else ("ok" if status == "pass" else "")}">{label}</span>'
                + f'<span class="tag">{passed}/{total} 断言</span>'
                + f'<span class="tag">{fmt_ms(step_ms)} · {len(step_ids)} step</span>'
                + '</span><span class="chevron">▾</span></div>'
                + '<div class="case-body">'
                + ('<div class="desc">' + desc_rows + "</div>" if desc_rows else "")
                + '<p class="steps-title">执行明细 · ' + str(len(step_ids)) + " 个 step</p>"
                + steps_html
                + "</div></article>"
            )
        groups_html.append(
            '<section class="group" data-section="' + esc(section) + '">'
            + '<div class="group-head"><h2>' + esc(section) + '</h2><span class="group-stat">' + esc(stat) + "</span></div>"
            + "".join(cards) + "</section>"
        )

    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    env = env_label or "Newman"
    body = (
        '<div class="wrap">'
        + '<header class="topbar"><div class="brand"><div class="brand-mark">TC</div><div>'
        + f"<h1>{esc(title)}</h1>"
        + (f'<p class="subtitle">{esc(subtitle)}</p>' if subtitle else "")
        + '</div></div><div class="meta">'
        + f'<span class="badge env">{esc(env)}</span>'
        + f'<span class="meta-time">生成于 {generated}</span>'
        + "</div></header>"
        + f'<section class="banner {banner_cls}"><div class="banner-icon">{"✓" if all_ok else "!"}</div>'
        + '<div class="banner-txt"><strong>' + esc(headline) + "</strong><span>" + esc(desc) + "</span>"
        + f'<div class="pbar"><i style="width:{rate}%"></i></div></div>'
        + f'<div class="banner-rate"><b>{rate}%</b><small>断言通过率</small></div></section>'
        + '<section class="kpis">' + kpi_html + "</section>"
        + '<section class="toolbar no-print">'
        + '<div class="seg"><button data-filter="all" class="active">全部</button>'
        + '<button data-filter="pass">通过</button><button data-filter="fail">失败</button></div>'
        + '<select id="section-filter"><option value="">全部分组</option>' + section_options + "</select>"
        + '<input id="search" type="search" placeholder="搜索编号 / 标题 / step…" autocomplete="off">'
        + '<button class="tbtn" id="expand-all">展开全部</button>'
        + '<button class="tbtn" id="collapse-all">收起全部</button>'
        + '<span class="vcount" id="visible-count"></span></section>'
        + '<div class="empty" id="empty" style="display:none">没有匹配的用例，试试调整筛选条件。</div>'
        + '<main id="case-list">' + "".join(groups_html) + "</main>"
        + '<footer class="footer"><span>数据来源：<code>postman/newman-report.json</code> + <code>test_cases.tested.md</code></span>'
        + '<span>由 <code>tc2postman</code> 统一报告生成 · 单文件离线可用</span></footer>'
        + "</div>"
    )

    return (
        "<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"UTF-8\">\n"
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>{esc(title)} · 测试用例报告</title>\n"
        "<style>" + CSS + "</style>\n</head>\n<body>\n"
        + body
        + "\n<script>" + JS + "</script>\n</body>\n</html>\n"
    )


def parse_args():
    p = argparse.ArgumentParser(description="Newman JSON → 统一风格 HTML 测试用例报告")
    p.add_argument("--workdir", default="", help="业务测试目录（默认 cwd）")
    p.add_argument("--json", default="postman/newman-report.json")
    p.add_argument("--tested", default="test_cases.tested.md")
    p.add_argument("--output", default="postman/test-report.html")
    p.add_argument("--env-label", default="", help="环境标签，如「测试环境」")
    p.add_argument("--title", default="", help="报告标题（默认从 tested.md 首行推断）")
    p.add_argument("--subtitle", default="", help="副标题（默认从 tested.md 元信息推断）")
    return p.parse_args()


def main():
    args = parse_args()
    base = resolve_workdir(args.workdir or None)
    json_path = base / args.json
    tested_path = base / args.tested
    out_path = base / args.output

    if not json_path.is_file():
        sys.exit(f"❌ 找不到 Newman JSON：{json_path}（先跑 --stage b）")
    try:
        run = json.loads(json_path.read_text(encoding="utf-8")).get("run", {})
    except (json.JSONDecodeError, OSError) as e:
        sys.exit(f"❌ 无法解析 {json_path.name}：{e}")

    title, subtitle, cases = "测试用例报告", "", []
    if tested_path.is_file():
        text = tested_path.read_text(encoding="utf-8")
        cases = parse_cases_from_md(text)
        first = text.splitlines()[0] if text else ""
        inferred = first.lstrip("# ").strip().replace("（已跑测版）", "").strip()
        if inferred:
            title = inferred
        for line in text.splitlines()[1:20]:
            if line.startswith("> **范围**：") or line.startswith("> 范围："):
                subtitle = line.lstrip("> ").split("：", 1)[-1].strip()
                break
    if args.title:
        title = args.title
    if args.subtitle:
        subtitle = args.subtitle

    if not cases:
        # 没有 tested.md 时降级：按用例编号聚合成扁平用例，仍复用 per_case 的 step 映射
        per_step, per_case, _ = summarize_steps(run)
        for cid, pc in per_case.items():
            first_step = (pc.get("steps") or [cid])[0]
            raw_name = per_step.get(first_step, {}).get("name") or cid
            title = raw_name.split("] ", 1)[-1] if "] " in raw_name else raw_name
            cases.append({"id": cid, "title": title, "section": "执行明细", "body": []})

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build(run, cases, title, subtitle, args.env_label), encoding="utf-8")
    print(f"✅ 生成 {out_path}（{out_path.stat().st_size / 1024:.0f} KB，单文件离线可用）")


if __name__ == "__main__":
    main()
