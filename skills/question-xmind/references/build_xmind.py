#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_xmind.py — 通用 .xmind 思维导图生成器（question-xmind skill 模板）

复制到 docs/<topic>/ 目录下，**只改顶部 TREE 和 OUTPUT_NAME 两个变量**即可。

XMind 文件格式 = ZIP 压缩包（XMind 2020+ JSON 规范）：
- content.json   节点树
- manifest.json  文件清单
- metadata.json  创建/修改时间

零第三方依赖，仅用标准库 zipfile + json + uuid。

用法：
    python3 build_xmind.py
输出：
    {OUTPUT_NAME}.xmind   （位于脚本同目录）
"""

import json
import os
import time
import uuid
import zipfile

# =============================================================================
# 配置区：每个 topic 复制一份本文件后，修改下面这两个变量即可
# =============================================================================

# 输出文件名（不含扩展名），建议格式：{topic}_qa
OUTPUT_NAME = "example_qa"

# 思维导图主表标题（显示在导图正中央）
SHEET_TITLE = "示例确认清单"

# 节点树：嵌套元组 (title, [children])，叶子节点 children 写 []
# 节点写作规范见 references/question-tree-template.md
TREE = (
    "示例：业务模块 接口对接确认清单",
    [
        ("数据源背景", [
            ("主表 example_main", [
                ("source_type=xxx", []),
                ("行数 / 商品数 / 门店数", []),
            ]),
            ("关联方式", [
                ("主表 ↔ 从表 关联键", []),
                ("命中率 100%", []),
            ]),
        ]),

        ("已确定（无需确认 仅同步）", [
            ("接口形态", [("api/v1/example/*", [])]),
            ("趋势粒度", [("store_id + sku", [])]),
            ("已知 KPI", [
                ("indicator_1 = SUM(...)", []),
                ("indicator_2 = COUNT DISTINCT ...", []),
            ]),
        ]),

        ("P0 阻塞开发，必须先答", [
            ("Q1 关键问题一句话标题", [
                ("现状：表里没有某字段", []),
                ("a. 新增到本表？", []),
                ("b. 从别表取？给表名+关联键", []),
                ("c. 先上线最小集合（推荐）", []),
            ]),
            ("Q2 ...", []),
        ]),

        ("P1 影响 UI / 排序 / 筛选", [
            ("Q3 ...", []),
            ("Q4 ...", []),
        ]),

        ("P2 字段对齐 / 边界处理", [
            ("Q6 ...", []),
            ("Q7 ...", []),
        ]),

        ("最小可上线方案（P0 暂无答复时）", [
            ("KPI 范围", [("indicator_1", []), ("indicator_2", [])]),
            ("sort_item", [("indicator_1（默认）", []), ("indicator_2", [])]),
            ("filter", [
                ("store_ids", []),
                ("categories", []),
            ]),
        ]),
    ],
)


# =============================================================================
# 以下是通用渲染逻辑，一般无需修改
# =============================================================================

def build_topic(node):
    """递归把 (title, children) 元组转成 XMind topic JSON 节点。"""
    title, children = node
    topic = {
        "id": uuid.uuid4().hex,
        "title": title,
    }
    if children:
        topic["children"] = {
            "attached": [build_topic(c) for c in children],
        }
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
        "theme": {
            "id": uuid.uuid4().hex,
            "map": {"properties": {}},
        },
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
        "creator": {
            "name": "question-xmind skill",
            "version": "1.0",
        },
        "create_time": now_ms,
        "modify_time": now_ms,
    }


def main():
    out_dir = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(out_dir, f"{OUTPUT_NAME}.xmind")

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
