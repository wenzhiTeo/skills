#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_xmind.py — PRD 测试用例思维导图生成器（黑盒+后端视角）

数据源：docs/<模块>/test_cases.md
产物：  docs/<模块>/<模块>_test_cases.xmind

用法：
    1. 拷贝本文件到 docs/<模块>/
    2. 修改下方 OUTPUT_NAME / SHEET_TITLE / TREE 三个变量
    3. python3 docs/<模块>/build_xmind.py

注意：
  - TREE 节点文案应**直接复用 md 里的"怎么测"和"期望"**，不要重新创作
  - 节点文案中**不应出现**实现细节（函数名/SQL/表名/errcode 等）
  - 必须保留"边界声明"段——这是本 skill 的核心特色
"""

import json
import os
import time
import uuid
import zipfile

# =============================================================================
# 配置区（每个模块只改这三个变量）
# =============================================================================

OUTPUT_NAME = "<模块名>_test_cases"
SHEET_TITLE = "<模块名> · 后端测试用例（冒烟版 N 条）"

# 节点书写规范：
#   一级节点：分类大标题
#   二级节点：用例编号 + 怎么测（一句话）
#   三级节点：期望结果
# 严格按以下结构写——边界声明是 prd-test-cases-xmind skill 的必备段
TREE = (
    "<模块名> · 后端测试用例（冒烟版 · 共 N 条）",
    [
        # =========================================================
        ("【范围与视角】", [
            ("范围：<业务位置>（后端接口层）", []),
            ("视角：测试先行 / 后端黑盒——只看 PRD 描述最终效果，验「接口入参 → 接口出参」", []),
            ("不验：前端 UI 渲染、跳转有效性、前端竞态——由前端 / E2E 单独覆盖", []),
            ("预计耗时：接口冒烟自动化 < N 分钟", []),
        ]),

        # =========================================================
        ("【一、<分类一>】N 条", [
            ("[T-01] <怎么测>", [
                ("<期望>", []),
            ]),
            ("[T-02] <怎么测>", [
                ("<期望>", []),
            ]),
            # ……
        ]),

        # =========================================================
        ("【二、<分类二>】N 条", [
            ("[F-01] <怎么测>", [
                ("<期望>", []),
            ]),
            # ……
        ]),

        # =========================================================
        ("【三、<分类三>】N 条", [
            ("[D-01] <怎么测>", [
                ("<期望>", []),
            ]),
            # ……
        ]),

        # =========================================================
        ("【四、<分类四>】N 条", [
            ("[S-01] <怎么测>", [
                ("<期望>", []),
            ]),
            # ……
        ]),

        # =========================================================
        ("【五、<分类五>】N 条", [
            ("[E-01] <怎么测>", [
                ("<期望>", []),
            ]),
            # ……
        ]),

        # =========================================================
        ("【用例汇总】", [
            ("<分类一> N + <分类二> N + … = 共 N 条", []),
            ("自动化建议：<列出机械可判的用例编号>", []),
            ("跑通标准：全部通过 = 后端接口可上联调；任一不通过即阻塞", []),
        ]),

        # =========================================================
        # ⭐ 边界声明 — prd-test-cases-xmind skill 必备段
        ("【边界声明 · 不在范围内】", [
            ("UI 渲染（破图/着色/像素布局）—— 由前端覆盖", []),
            ("跳转有效性（外链是否 404）—— 由前端 + 第三方平台决定", []),
            ("前端竞态（连续切换是否串数据）—— 由前端防抖 / 并发处理覆盖", []),
            ("性能压测、<其他 PRD 里有但暂不测的能力> —— 如需补充另立用例集", []),
        ]),
    ],
)


# =============================================================================
# 通用渲染逻辑（不要改这部分）
# =============================================================================

def build_topic(node):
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
        "creator": {"name": "prd-test-cases-xmind skill", "version": "1.0"},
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


if __name__ == "__main__":
    main()
