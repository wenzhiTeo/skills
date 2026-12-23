#!/usr/bin/env node
'use strict';
/**
 * 核实 CLS 告警用的只读查询工具。用法见 help()。
 * 配置放在 ~/.config/agent-skills/cls-alert-check/：topics.json（项目和日志字段）、credentials.env（密钥）。
 * 密钥先看环境变量，再看 credentials.env。任何输出都不打印密钥。
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const EXAMPLE_DIR = path.resolve(__dirname, '..', 'config');
const BASE = (process.env.AGENT_SKILLS_CONFIG || '~/.config/agent-skills').replace(/^~(?=\/|$)/, os.homedir());
const CONFIG_DIR = path.join(BASE, 'cls-alert-check');

function setupError(msg) {
  console.error(msg);
  process.exit(2);
}

(function loadEnv() {
  const f = path.join(CONFIG_DIR, 'credentials.env');
  if (!fs.existsSync(f)) return;
  for (const line of fs.readFileSync(f, 'utf-8').split('\n')) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/);
    if (m && m[2] && !process.env[m[1]]) process.env[m[1]] = m[2].replace(/^(['"])(.*)\1$/, '$2');
  }
})();
const { searchLogRaw, parseTime } = require('./lib/cls-client');

const HOUR = 3600e3;
const DAY = 24 * HOUR;
const MAX_ROWS = 5000;

function help() {
  console.log(`用法（时间按 topics.json 里的 utcOffsetHours，默认北京时间）:
  node cls.js trace <traceId...>                    查一条或多条链路：入参、最终状态、下游错误、慢在哪
  node cls.js status <code> --date <YYYY-MM-DD>     某状态码的全部日志，对照每个请求的最终状态
  node cls.js history <接口路径> [--days 7]         接口最近的调用量、耗时、错误、最近明细
  node cls.js raw "<CQL>" [--date D | --from T --to T] [--limit 50] [--json 打印完整原始日志]
通用: --project <topics.json 里的项目名> --slow <毫秒>（trace 的慢步骤阈值，默认 300）`);
}

const args = process.argv.slice(2);
const opt = {};
const pos = [];
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--json') opt.json = true;
  else if (args[i].startsWith('--')) opt[args[i].slice(2)] = args[++i];
  else pos.push(args[i]);
}
const cmd = pos.shift();
if (!cmd || !['trace', 'status', 'history', 'raw'].includes(cmd)) {
  help();
  process.exit(cmd ? 1 : 0);
}

const topicsFile = path.join(CONFIG_DIR, 'topics.json');
if (!fs.existsSync(topicsFile)) setupError(`还没有配置：请把 ${path.join(EXAMPLE_DIR, 'topics.example.json')} 复制为 ${topicsFile} 并填写`);
if (!process.env.TENCENTCLOUD_SECRET_ID || !process.env.TENCENTCLOUD_SECRET_KEY) {
  setupError(`缺少密钥：请把 ${path.join(EXAMPLE_DIR, 'credentials.env.example')} 复制为 ${path.join(CONFIG_DIR, 'credentials.env')} 并填写`);
}
const config = JSON.parse(fs.readFileSync(topicsFile, 'utf-8'));
const project = opt.project || config.default;
const topic = (config.projects || {})[project];
if (!topic) setupError(`未知 project: ${project}。可用的: ${Object.keys(config.projects || {}).join('、') || '无'}`);

// 日志格式：左边是脚本里用的名字，右边是你日志里的字段名
const L = config.log || {};
const F = {
  traceId: 'traceId', api: 'api', status: 'status', time: 'time', userName: 'userName', cache: 'cache',
  level: 'level', msg: 'msg', date: 'date', file: 'file', subApi: 'subApi', ...(L.fields || {})
};
const RE_BODY = new RegExp(L.requestBody || '^request\\[.*?\\[body-raw\\].(.*)$');
const RE_SLOW = new RegExp(L.slowStep || '^\\[(\\w+)\\]time=(\\d+) ?ms');
const RE_ERR = new RegExp(L.errorText || ',err=(.*)$');
const RANGE_KEYS = L.rangeKeys || [['start_time', 'end_time'], ['start_date', 'end_date']];
const OFFSET = Number(L.utcOffsetHours ?? 8) * HOUR;
const norm = (row) => ({ ...Object.fromEntries(Object.entries(F).map(([k, v]) => [k, row[v]])), _raw: row });

const clean = (s) => (s || '').replace(/\\+/g, '').replace(/\s+/g, ' ').trim();
const cut = (s, n) => (s.length > n ? s.slice(0, n) + '…' : s);
const srcOf = (f) => (f.file || '').split(' ')[0].split(L.sourceRoot || '\0').pop().replace(/^.*\/go\/pkg\/mod\//, '');
const ms = (d) => Date.parse(String(d).replace(' ', 'T') + 'Z') - OFFSET;
const local = (t) => new Date(t + OFFSET).toISOString().replace('T', ' ').slice(0, 19);
const isFinal = (f) => f.status && !f.msg && !f.subApi;

/** traceId 是去掉横线的 UUID v1，时间就在里面，所以不用问用户日期 */
function traceTime(id) {
  if (!/^[0-9a-f]{12}1[0-9a-f]{19}$/i.test(id)) return null;
  const ticks = BigInt('0x' + id.slice(13, 16) + id.slice(8, 12) + id.slice(0, 8));
  return Number(ticks / 10000n) - 12219292800000;
}

function range(defDays = 1) {
  if (opt.date) {
    const from = ms(`${opt.date} 00:00:00`);
    if (Number.isNaN(from)) throw new Error(`日期格式不对: ${opt.date}`);
    return { from, to: from + DAY };
  }
  // 不带时区的时间按 utcOffsetHours 算，避免受本机时区影响
  const parse = (s) => (/^\d{4}-\d\d-\d\d[ T]\d\d:\d\d(:\d\d)?$/.test(s) ? ms(s) : parseTime(s));
  const to = opt.to ? parse(opt.to) : Date.now();
  return { from: opt.from ? parse(opt.from) : to - defDays * DAY, to };
}

async function search(query, r, max = MAX_ROWS) {
  const rows = [];
  let context;
  for (;;) {
    const resp = await searchLogRaw({ topicId: topic.topicId, region: topic.region, ...r, query, limit: Math.min(1000, max), sort: 'asc', context });
    for (const x of resp.Results || []) {
      try { rows.push(norm(JSON.parse(x.LogJson))); } catch { /* 非 JSON 日志跳过 */ }
    }
    if (resp.ListOver || !resp.Context || !(resp.Results || []).length) return { rows, truncated: false };
    if (rows.length >= max) return { rows, truncated: true };
    context = resp.Context;
  }
}

async function sql(query, r) {
  const resp = await searchLogRaw({ topicId: topic.topicId, region: topic.region, ...r, query, limit: 100 });
  return (resp.AnalysisRecords || []).map((x) => JSON.parse(x));
}

async function pool(items, n, fn) {
  const out = new Array(items.length);
  let i = 0;
  await Promise.all(Array.from({ length: Math.min(n, items.length) }, async () => {
    while (i < items.length) { const k = i++; out[k] = await fn(items[k]); }
  }));
  return out;
}

function countBy(rows, fn) {
  const m = new Map();
  for (const x of rows) { const k = fn(x); m.set(k, (m.get(k) || 0) + 1); }
  return [...m].sort((a, b) => b[1] - a[1]);
}

const errText = (f) => {
  const m = clean(f.msg);
  const e = m.match(RE_ERR);
  return cut((e ? e[1] : m).replace(/https?:\/\/[^\s"]+/g, '<url>'), 160);
};

async function traceOne(id) {
  const t = traceTime(id);
  const r = opt.date || opt.from ? range() : t ? { from: t - 10 * 60e3, to: t + 2 * HOUR } : range(7);
  const { rows, truncated } = await search(`${F.traceId}:"${id}"`, r);
  const out = [`=== ${id}`];
  if (!rows.length) {
    out.push(`没有日志。查的是 ${topic.topicName}，${local(r.from)} ~ ${local(r.to)}。先换 --project 或时间再查，不能据此说请求不存在。`);
    return out.join('\n');
  }
  rows.sort((a, b) => ms(a.date) - ms(b.date));
  const final = rows.find(isFinal);
  const body = (rows.map((f) => clean(f.msg).match(RE_BODY)).find(Boolean) || [])[1] || '';
  if (final) out.push(`接口: ${final.api} | 用户: ${final.userName} | 最终状态: ${final.status} | 耗时: ${Number(final.time).toFixed(2)}s | 命中缓存: ${String(final.cache) === '1' ? '是' : '否'} | 结束: ${final.date}`);
  else out.push('没找到接口最终状态那条日志，最终结果未知');
  out.push(`日志 ${rows.length} 条${truncated ? '（已截断，统计不完整）' : ''}`);
  if (body) out.push(`入参: ${cut(body, 900)}`);

  const g = (k) => (body.match(new RegExp(`"${k}":"(\\d{4}-\\d\\d-\\d\\d[^"]*)"`)) || [])[1];
  const [s, e] = RANGE_KEYS.map(([a, b]) => [g(a), g(b)]).find(([a, b]) => a && b) || [];
  out.push(s && e ? `查询范围: ${s} ~ ${e}，共 ${Math.max(1, Math.ceil((Date.parse(e.replace(' ', 'T')) - Date.parse(s.replace(' ', 'T'))) / DAY))} 天` : '查询范围: 入参里没有起止时间');

  const down = rows.filter((f) => f.subApi && f.status && String(f.status) !== '200');
  if (down.length) {
    out.push('下游非 200（这是下游调用的状态，不是接口的）:');
    for (const [k, n] of countBy(down, (f) => `${f.status} ${f.subApi} | ${errText(f)}`).slice(0, 8)) out.push(`  ${n}× ${k}`);
  }
  const errs = rows.filter((f) => ['ERROR', 'FATAL'].includes(f.level) && !clean(f.msg).startsWith('[http]'));
  if (errs.length) {
    out.push('错误日志:');
    for (const [k, n] of countBy(errs, (f) => `${f.level} ${srcOf(f)} | ${errText(f)}`).slice(0, 10)) out.push(`  ${n}× ${k}`);
  }

  // 慢步骤：同一处代码多次查询，总耗时约等于首尾跨度就是串行
  const slowMs = Number(opt.slow || 300);
  const groups = new Map();
  for (const f of rows) {
    if (f.status) continue;
    const m = clean(f.msg).match(RE_SLOW);
    if (!m || Number(m[2]) < slowMs) continue;
    const k = `${m[1]} ${srcOf(f)}`;
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push({ end: ms(f.date), d: Number(m[2]), q: clean(f.msg) });
  }
  if (groups.size) {
    out.push(`慢步骤（单次 ≥${slowMs}ms）:`);
    const list = [...groups].map(([k, v]) => {
      const sum = v.reduce((a, x) => a + x.d, 0);
      const span = Math.max(...v.map((x) => x.end)) - Math.min(...v.map((x) => x.end - x.d));
      const tables = [...new Set(v.flatMap((x) => (x.q.match(/`[^`]+`\.[\w.]+/g) || []).map((y) => y.replace(/`/g, ''))))].slice(0, 3);
      const mode = v.length < 2 ? '' : sum <= span * 1.1 ? ' | 串行' : ' | 有并发';
      return { sum, s: `  ${v.length}× ${k} | 合计 ${sum}ms，最长 ${Math.max(...v.map((x) => x.d))}ms，跨度 ${span}ms${mode}${tables.length ? ' | ' + tables.join(', ') : ''}` };
    }).sort((a, b) => b.sum - a.sum);
    list.slice(0, 10).forEach((x) => out.push(x.s));
  }
  return out.join('\n');
}

async function statusCmd(code) {
  if (!/^\d{3}$/.test(code || '')) throw new Error('用法: status <状态码> --date YYYY-MM-DD');
  const r = range();
  const { rows, truncated } = await search(`${F.status}:${code} AND ${F.api}:*`, r, 20000);
  console.log(`状态码 ${code} | ${local(r.from)} ~ ${local(r.to)} | 日志 ${rows.length} 条${truncated ? '（已截断）' : ''}`);
  const own = rows.filter(isFinal);
  const down = rows.filter((f) => !isFinal(f));
  console.log(`其中接口自己返回 ${code}: ${own.length} 条；下游调用日志: ${down.length} 条`);
  if (own.length) {
    console.log('接口自己返回的:');
    for (const [k, n] of countBy(own, (f) => `${f.api} | 用户 ${f.userName}`).slice(0, 15)) console.log(`  ${n}× ${k}`);
    console.log(`  样例 traceId: ${[...new Set(own.map((f) => f.traceId))].slice(0, 3).join(' ')}`);
  }
  if (!down.length) return;
  console.log('下游错误类型:');
  for (const [k, n] of countBy(down, (f) => `${f.subApi} | ${errText(f)}`).slice(0, 10)) console.log(`  ${n}× ${k}`);
  const ids = [...new Set(down.map((f) => f.traceId).filter(Boolean))];
  const LIMIT = 200;
  const finals = await pool(ids.slice(0, LIMIT), 6, async (id) => {
    const t = traceTime(id);
    const x = (await search(`${F.traceId}:"${id}" AND ${F.status}:* AND not ${F.msg}:*`, t ? { from: t - 10 * 60e3, to: t + 2 * HOUR } : r, 100)).rows.find(isFinal);
    return { id, api: x?.api || '未知', status: x?.status || '未找到', t: Number(x?.time || 0) };
  });
  console.log(`这些下游日志来自 ${ids.length} 个请求${ids.length > LIMIT ? `（只核对了前 ${LIMIT} 个）` : ''}，请求的最终状态:`);
  for (const [k, n] of countBy(finals, (f) => `最终 ${f.status} | ${f.api}`)) console.log(`  ${n}× ${k}`);
  console.log(`  样例 traceId: ${finals.slice(0, 3).map((f) => f.id).join(' ')}`);
}

async function history(api) {
  if (!api) throw new Error('用法: history <接口路径> [--days 7]');
  const days = Number(opt.days || 7);
  const r = opt.date || opt.from ? range() : range(days);
  const w = `${F.api}:"${api}" AND ${F.status}:* AND not ${F.msg}:*`;
  const t = `cast(${F.time} as double)`;
  const [S, U] = [F.status, F.userName];
  const [sum, st, users, last] = await Promise.all([
    sql(`${w} | select count(*) c, approx_percentile(${t},0.5) p50, approx_percentile(${t},0.95) p95, max(${t}) mx, sum(case when ${t}>5 then 1 else 0 end) gt5, sum(case when ${t}>15 then 1 else 0 end) gt15`, r),
    sql(`${w} | select ${S} as status, count(*) c, count(distinct ${U}) u group by ${S} order by c desc limit 20`, r),
    sql(`${w} | select ${S} as status, ${U} as userName, count(*) c group by ${S}, ${U} order by c desc limit 100`, r),
    sql(`${w} | select ${F.date} as date, ${U} as userName, ${S} as status, ${F.time} as time, ${F.cache} as cache, ${F.traceId} as traceId order by ${F.date} desc limit 15`, r)
  ]);
  const s = sum[0] || {};
  console.log(`${api} | ${local(r.from)} ~ ${local(r.to)}`);
  if (!Number(s.c)) return console.log('没有调用记录（检查接口路径是否写全，或换 --project）');
  const f = (x) => Number(x).toFixed(2) + 's';
  console.log(`调用 ${s.c} 次 | 中位数 ${f(s.p50)} | P95 ${f(s.p95)} | 最长 ${f(s.mx)} | >5s ${s.gt5} 次 | >15s ${s.gt15} 次`);
  for (const x of st) {
    const top = users.filter((u) => String(u.status) === String(x.status)).slice(0, 5).map((u) => `${u.userName} ${u.c}`);
    console.log(`  状态 ${x.status}: ${x.c} 次，${x.u} 个用户（最多的：${top.join('、')}）`);
  }
  console.log('最近的调用:');
  last.forEach((x) => console.log(`  ${x.date} ${x.userName} ${x.status} ${f(x.time)}${String(x.cache) === '1' ? ' 缓存' : ''} ${x.traceId}`));
}

async function raw(q) {
  if (!q) throw new Error('用法: raw "<CQL>"');
  const r = range();
  if (q.includes('|')) return (await sql(q, r)).forEach((x) => console.log(JSON.stringify(x)));
  const { rows, truncated } = await search(q, r, Number(opt.limit || 50));
  rows.slice(0, Number(opt.limit || 50)).forEach((f) => console.log(opt.json ? JSON.stringify(f._raw) : `${f.date} ${f.level} ${f.userName || ''} ${f.api || ''} ${f.status || ''} ${f.traceId || ''} ${srcOf(f)} | ${cut(clean(f.msg), 400)}`));
  console.log(`共 ${Math.min(rows.length, Number(opt.limit || 50))} 条${truncated ? '，还有更多' : ''}`);
}

(async () => {
  if (cmd === 'trace' && pos.length) console.log((await pool(pos, 4, traceOne)).join('\n\n'));
  else if (cmd === 'status') await statusCmd(pos[0]);
  else if (cmd === 'history') await history(pos[0]);
  else if (cmd === 'raw') await raw(pos[0]);
  else { help(); process.exitCode = 1; }
})().catch((err) => { console.error('查询失败:', err.message); process.exit(1); });
