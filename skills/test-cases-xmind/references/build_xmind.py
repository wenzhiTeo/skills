#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_xmind.py — 接口测试用例思维导图生成器（test-cases-xmind skill 模板）

复制到 docs/<模块>/ 目录下，**只改顶部 OUTPUT_NAME / SHEET_TITLE / TREE 三个变量**即可。

XMind 文件格式 = ZIP 压缩包（XMind 2020+ JSON 规范）：
- content.json   节点树
- manifest.json  文件清单
- metadata.json  创建/修改时间

零第三方依赖，仅用标准库 zipfile + json + uuid。

用法：
    python3 build_xmind.py

⚠️ 注意：用户在 XMind 客户端修改 .xmind 后，文件会塞入样式/主题/缩略图（变 ~600KB）。
不要重跑本脚本覆盖客户端版本，会丢失所有样式。改文案请用 patch_xmind.py 原地修改。
"""

import json
import os
import time
import uuid
import zipfile

# =============================================================================
# 配置区：每个模块复制一份后，修改下面三个变量
# =============================================================================

# 输出文件名（不含扩展名），建议格式：<模块>_test_cases
OUTPUT_NAME = "<模块>_test_cases"

# 思维导图主表标题（显示在导图正中央）
SHEET_TITLE = "<模块名> 测试用例（冒烟版）"

# 节点树：嵌套元组 (title, [children])，叶子节点 children 写 []
#
# 节点书写规范（三段式）：
#   一级节点（分类大标题）：10~15 字，如 "【/list 列表接口】8 条"
#   二级节点（用例本体）：30~60 字，包含 [编号] + 测试动作
#   三级节点（期望结果）：30~80 字，包含期望 + 技术原因
#
# 严格按以下骨架填充，不要随意增删一级节点：
TREE = (
    "<模块名> 接口测试用例（冒烟版 · 共 X 条）",
    [
        # ============================================================
        ("【第一步】准备 3 组测试数据", [
            ("数据 1：<happy path 数据描述，写到字段级粒度>", [
                ("用途：<这组数据用来验证什么>", []),
            ]),
            ("数据 2：<核心规则验证数据>", [
                ("用途：<对应哪条业务规则>", []),
            ]),
            ("数据 3：<边界数据>", [
                ("用途：<验证哪类异常分支>", []),
            ]),
            ("时间窗口约定：当期 = <X>；基准期 = <Y>", []),
        ]),

        # ============================================================
        ("【公共校验】N 个接口都要过一遍 · N 条", [
            ("[C-01] <怎么测：动作描述>", [
                ("期望 <结果> + <技术原因/代码引用>", []),
            ]),
            ("[C-02] <怎么测>", [
                ("期望 <结果>", []),
            ]),
        ]),

        # ============================================================
        ("【/<接口1>】N 条", [
            ("[X-01] happy path：<怎么测>", [
                ("期望 200；<返回结构>；<排序/约束>", []),
            ]),
            ("[X-02] <非法枚举值场景>", [
                ("期望 400 INVALID_PARAMS（validate tag <tag 名> 拦截）", []),
            ]),
            ("[X-03] <核心一致性约束>", [
                ("期望 <两个数字的关系>（这是核心一致性约束）", []),
            ]),
            ("[X-04] <核心业务规则>", [
                ("期望 <表现>（代码位置 <文件:行号>）", []),
            ]),
            ("[X-05] <降级路径>", [
                ("期望 200；<降级表现>；不能 500", []),
            ]),
        ]),

        # ============================================================
        ("【/<接口2>】N 条", [
            # 同上格式
        ]),

        # ============================================================
        ("【跨接口集成】2~3 条", [
            ("[INT-01] 完整闭环：调 /<接口1> 拿 key，再用同 filter 调 /<接口2>、/<接口3>", [
                ("期望 N 个接口的 KPI 数字对得上：<具体对账规则>", []),
            ]),
            ("[INT-02] N 个接口同时加 <某 filter>", [
                ("期望 N 个接口返回结果都符合 <filter 语义>", []),
            ]),
        ]),
    ],
)


# =============================================================================
# 通用渲染逻辑（与 question-xmind skill 模板一致，无需修改）
# =============================================================================

def build_topic(node):
    """递归把 (title, children) 元组转成 XMind topic JSON 节点。"""
    title, children = node
    topic = {"id": uuid.uuid4().hex, "title": title}
    if children:
        topic["children"] = {"attached": [build_topic(c) for c in children]}
    return topic


def build_content():
    root_topic = build_topic(TREE)
    sheet = {
        "id": uuid.uuid4().hex,
        "class": "sheet",
        "title": SHEET_TITLE,
        "rootTopic": root_topic,
        "topicPositioning": "fixed",
        "topicOverlapping": "overlap",
        "theme": {"id": uuid.uuid4().hex, "map": {"properties": {}}},
    }
    return [sheet]


def build_manifest():
    return {
        "file-entries": {
            "content.json": {},
            "metadata.json": {},
            "Thumbnails/thumbnail.png": {},
        },
    }


def build_metadata():
    now_ms = int(time.time() * 1000)
    return {
        "creator": {"name": "test-cases-xmind skill", "version": "1.0"},
        "create_time": now_ms,
        "modify_time": now_ms,
    }


def main():
    out_dir = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(out_dir, f"{OUTPUT_NAME}.xmind")

    # 安全检查：如果文件已存在且 > 100KB，可能已被客户端改过，提示用户
    if os.path.exists(out_path) and os.path.getsize(out_path) > 100 * 1024:
        print(f"⚠️  {out_path} 已存在且大小 {os.path.getsize(out_path)} bytes，")
        print(f"   可能已在 XMind 客户端中编辑（含样式/主题）。")
        print(f"   重新生成会丢失所有客户端修改。如需修改文案，请用 patch_xmind.py。")
        ans = input("继续覆盖? [y/N]: ").strip().lower()
        if ans != "y":
            print("已取消。")
            return

    content = build_content()
    manifest = build_manifest()
    metadata = build_metadata()

    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("content.json", json.dumps(content, ensure_ascii=False, indent=2))
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))

    print(f"✅ XMind 已生成: {out_path}")
    print(f"   大小: {os.path.getsize(out_path)} bytes")
    print(f"   打开方式：XMind 客户端 / 企业微信思维导图 / 腾讯文档思维导图（导入）")


if __name__ == "__main__":
    main()
