#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gen_collection.py — Postman collection 生成器（test-cases-to-postman skill 模板）

把"用 Python 数据结构定义的 case 列表"转成 Postman collection.json。
比 agent 直接 write_to_file 大 JSON 更稳（避免空文件 / 引号转义错误）。

用法：
    复制本文件到 docs/<父模块>/<子模块>_tests/gen_collection.py
    修改顶部 cases 列表 → python3 docs/<父模块>/<子模块>_tests/gen_collection.py
"""

import json
import os

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "postman")
OUT = os.path.join(OUT_DIR, "collection.json")
ENV_OUT = os.path.join(OUT_DIR, "environment.json")
ENV_NAME = "<子模块> Env (Local)"  # 按模块改，如 "Orders Env (Local)"

# 接口 path（按模块改），用列表表示便于 url.path 拼接
LIST_PATH = ["list"]
FILTER_PATH = ["filter", "options"]


# =============================================================================
# case 工厂函数（不要改）
# =============================================================================

def case(name, body, exec_lines, path=LIST_PATH):
    """生成一条 case 的标准结构。

    Args:
        name: 用例显示名，建议 [<编号>] <一句话> 格式（newman CLI 输出更清晰）
        body: dict，请求 body（变量用 {{xxx}} 占位）
        exec_lines: list[str]，pm.test JS 断言的每行
        path: list[str]，URL path（不含 baseUrl）
    """
    return {
        "name": name,
        "request": {
            "method": "POST",
            "header": [{"key": "Content-Type", "value": "application/json"}],
            "url": {
                "raw": "{{baseUrl}}/" + "/".join(path),
                "host": ["{{baseUrl}}"],
                "path": path,
            },
            "body": {"mode": "raw", "raw": json.dumps(body, ensure_ascii=False)},
        },
        "event": [
            {
                "listen": "test",
                "script": {"type": "text/javascript", "exec": exec_lines},
            }
        ],
    }


def happy():
    """复用：HTTP 200 + 业务 code=0 的基础检查。

    注意：不要在用例内部 const data = pm.response.json().data;
    pm sandbox 已有全局 data 变量，会 SyntaxError。用 respData / list 命名。
    """
    return [
        "pm.test('HTTP 200 + code=0', function() { pm.response.to.have.status(200); pm.expect(pm.response.json().code).to.eql(0); });",
    ]


# =============================================================================
# 冒烟断言预算（v1.1 —— 强制）
# =============================================================================
# 目标：15 条精简用例 → 约 35~45 条 newman 断言（不是 70+）
#
# 每 step 默认：
#   ① happy() — 必有
#   ② 至多 1 个 pm.test 业务断言（合并多条期望到同一个 test 里）
#
# 禁止：
#   - 每个 step 重复 pm.test('xxx 已由上一步写入')（环境变量靠 newman 顺序保证）
#   - 与 happy 重复的 code!==500
#   - 全表 forEach 逐行 assert（改抽样 / Set 汇总 / 只查首条）
#   - MANUAL 用例堆多条业务断言（happy + console.log 即可）
#
# 跨用例传值：默认 pm.collectionVariables.set/get（见下方 COLLECTION_VARIABLES）
# fixture（订单 ID、筛选值等各环境可能不同的数据）：请求里写 {{var}}、脚本里用 pm.variables.get('var')，
#   不要写死字面量；某环境数据不同时在业务目录 fixtures.env.json 覆盖（pm.collectionVariables.get 读不到覆盖值）
# environment.json 与 collection.variable 同步生成（供 Postman GUI）；Newman 默认仍无需 -e


# Collection 变量（默认；写入 collection.json 的 "variable" 字段）
COLLECTION_VARIABLES = [
    {"key": "baseUrl", "value": "http://127.0.0.1:8080/api/v1"},
    # Step 8 多环境：run_profiles.local.json → newman --env-var 覆盖；本地留空即可
    {"key": "authorization", "value": ""},
    {"key": "cookie", "value": ""},
    {"key": "hp_start", "value": "2026-05-14 00:00:00"},
    {"key": "hp_end", "value": "2026-05-20 23:59:59"},
    {"key": "far_future_start", "value": "2099-01-01 00:00:00"},
    {"key": "far_future_end", "value": "2099-01-02 23:59:59"},
    # 跑测中写入的占位（初值空串）
    {"key": "total_a", "value": ""},
]

# 有值才带 Authorization / Cookie（本地 Step 6 无鉴权也能跑）
COLLECTION_PREREQUEST = [
    "// pm.variables 兼容 newman --env-var（阶段 D）与 collectionVariables（阶段 A/B）",
    "const auth = pm.variables.get('authorization');",
    "const cookie = pm.variables.get('cookie');",
    "if (auth) { pm.request.headers.upsert({ key: 'Authorization', value: auth }); }",
    "else { pm.request.headers.remove('Authorization'); }",
    "if (cookie) { pm.request.headers.upsert({ key: 'Cookie', value: cookie }); }",
    "else { pm.request.headers.remove('Cookie'); }",
]

# 占位符常量（引用 collection 变量，{{}} 语法不变）
HP_START = "{{hp_start}}"
HP_END = "{{hp_end}}"
FAR_FUTURE_START = "{{far_future_start}}"
FAR_FUTURE_END = "{{far_future_end}}"


# =============================================================================
# cases 列表 —— 按 cases.detailed.md 顺序填，每条对应一个 newman step
# =============================================================================

cases = [
    # ============== 示例 1：标量断言 ==============
    case(
        "[T-01] 简单 happy path 示例（冒烟：happy + 1 业务断言）",
        {"start_time": HP_START, "end_time": HP_END, "page": 1, "page_size": 10},
        happy() + [
            "const list = pm.response.json().data.list;",
            "pm.test('list 非空且首条 order_id 格式正确', function() {",
            "  pm.expect(list).to.be.an('array').that.is.not.empty;",
            "  pm.expect(list[0].order_id).to.match(/^ORD_\\d+$/);",
            "});",
        ],
    ),

    # ============== 示例 2：参数校验失败（业务码 4000）==============
    case(
        "[C-01] 缺失必填字段 → code=4000",
        {"end_time": HP_END, "page": 1, "page_size": 1},  # 故意不传 start_time
        [
            "pm.test('HTTP 200', function() { pm.response.to.have.status(200); });",
            "pm.test('业务 code ∈ {400, 4000}', function() { pm.expect(pm.response.json().code).to.be.oneOf([400, 4000]); });",
        ],
    ),

    # ============== 示例 3：跨用例传值（set_env / get_env）==============
    case(
        "[X-05a] 小写 → 记 total_a",
        {"start_time": HP_START, "end_time": HP_END, "categories": ["books"], "page": 1, "page_size": 1},
        happy() + [
            "const total = pm.response.json().data.total;",
            "pm.collectionVariables.set('total_a', total);",
            "console.log('[X-05a] total_a =', total);",
            "pm.test('total > 0', function() { pm.expect(total).to.be.above(0); });",
        ],
    ),
    case(
        "[X-05b] 大写 → total_b ≈ total_a (±5)",
        {"start_time": HP_START, "end_time": HP_END, "categories": ["BOOKS"], "page": 1, "page_size": 1},
        happy() + [
            "const total_b = pm.response.json().data.total;",
            "const total_a = parseInt(pm.collectionVariables.get('total_a'), 10);",
            "console.log('[X-05b] total_a =', total_a, ' total_b =', total_b);",
            "pm.test('|total_b - total_a| ≤ 5', function() {",
            "  pm.expect(total_a).to.be.a('number').that.is.above(0);",
            "  pm.expect(Math.abs(total_b - total_a)).to.be.at.most(5);",
            "});",
        ],
    ),

    # ============== 示例 4：MANUAL 标记（不可机械化）==============
    case(
        "[B-01] 跨库对账 [MANUAL]",
        {"start_time": HP_START, "end_time": HP_END, "page": 1, "page_size": 1000},
        happy() + [
            "const respData = pm.response.json().data;",
            "console.log('[B-01 MANUAL] 接口 total =', respData.total, '；请用 SQL COUNT(DISTINCT order_id) 对照（容忍 ±10）');",
            "pm.test('total > 0（去重粒度核对见 console，需人工对账）', function() { pm.expect(respData.total).to.be.above(0); });",
        ],
    ),

    # ============== 示例 5：循环生成（如 S-02 多个排序字段）==============
]
sort_fields = ["amount", "quantity", "created_at"]  # 按实际白名单填
sort_letters = ["a", "b", "c"]
for letter, field in zip(sort_letters, sort_fields):
    cases.append(case(
        f"[S-02{letter}] sort_item={field} desc",
        {"start_time": HP_START, "end_time": HP_END, "sort_item": field, "sort_model": "desc", "page": 1, "page_size": 10},
        happy() + [
            "const list = pm.response.json().data.list;",
            f"pm.test('{field} 非递增', function() {{",
            "  for (let i = 1; i < list.length; i++) {",
            f"    pm.expect(list[i].{field}, `第${{i}}项`).to.be.at.most(list[i-1].{field});",
            "  }",
            "});",
        ],
    ))


# =============================================================================
# 组装 + 写入
# =============================================================================

collection = {
    "info": {
        "name": "<子模块> · 测试先行版",
        "description": (
            "变量在 collection.variable；同目录 environment.json 供 Postman GUI（Newman 默认无需 -e）\n"
            "Step 6: newman run postman/collection.json --reporters cli,json\n"
            "Step 8 多环境截图: run_profiles.local.json + skill scripts/run_multi_env_report.py"
        ),
        "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
    },
    "variable": COLLECTION_VARIABLES,
    "event": [
        {
            "listen": "prerequest",
            "script": {"type": "text/javascript", "exec": COLLECTION_PREREQUEST},
        }
    ],
    "item": cases,
}


def build_environment():
    """与 COLLECTION_VARIABLES 同步；跑测仍以 collection 为准。"""
    return {
        "_comment": (
            "与 collection.json 的 variable 同步生成。"
            "Newman/CI 默认 newman run collection.json（无需 -e）；"
            "Postman GUI 可导入本文件切换环境。"
        ),
        "id": ENV_NAME.lower().replace(" ", "-"),
        "name": ENV_NAME,
        "values": [
            {"key": v["key"], "value": v["value"], "enabled": True}
            for v in COLLECTION_VARIABLES
        ],
        "_postman_variable_scope": "environment",
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(collection, f, ensure_ascii=False, indent=2)
    with open(ENV_OUT, "w", encoding="utf-8") as f:
        json.dump(build_environment(), f, ensure_ascii=False, indent=2)
    print(f"✅ 生成 {OUT}")
    print(f"✅ 生成 {ENV_OUT}（与 collection.variable 同步；Newman 默认无需 -e）")
    print(f"   case 数：{len(cases)}")
    print(f"   collection 大小：{os.path.getsize(OUT)} bytes")


if __name__ == "__main__":
    main()
