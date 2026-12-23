#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
patch_xmind.py — XMind 原地修改脚本（test-cases-xmind skill 模板）

适用场景：
- 用户在 XMind 客户端编辑过 .xmind 文件（文件大小通常已涨到 ~600KB，含样式/主题）
- 现在只想改几个节点文案（如分类标题数字），不想丢失客户端样式

工作原理：
- .xmind 是 ZIP 包，里面 content.json 存节点树
- 解压 → 在 content.json 里做 string replace → 重新打包
- 其他文件（manifest.json / metadata.json / Thumbnails/ / content.xml）原封不动

用法：
1. 把目标 xmind 文件路径填到 XMIND_PATH
2. 在 REPLACEMENTS 里写 (旧字符串, 新字符串) 列表
3. python3 patch_xmind.py
4. 脚本会先备份 .bak 再修改，校验 OK 后可以删 .bak

注意：
- 旧字符串必须在 content.json 里**唯一**或**多处都要替换**，否则可能误改
- 不支持改节点结构（增删节点），那种场景请直接在 XMind 客户端做
"""

import json
import os
import shutil
import sys
import zipfile

# =============================================================================
# 配置区
# =============================================================================

XMIND_PATH = "docs/<模块>/<模块>_test_cases.xmind"

# (旧字符串, 新字符串) 列表
# 在 content.json 里做精确替换，每条会打印替换次数
REPLACEMENTS = [
    # 例：
    # ("【公共校验】4 个接口都要过一遍 · 5 条", "【公共校验】4 个接口都要过一遍 · 2 条"),
    # ("【/detail 详情接口】6 条", "【/detail 详情接口】5 条"),
]


# =============================================================================
# 通用逻辑
# =============================================================================

def patch_xmind(xmind_path, replacements):
    if not os.path.exists(xmind_path):
        print(f"❌ 文件不存在: {xmind_path}")
        sys.exit(1)

    if not replacements:
        print("⚠️  REPLACEMENTS 为空，无事可做。")
        sys.exit(0)

    # 备份
    backup = xmind_path + ".bak"
    shutil.copy(xmind_path, backup)
    print(f"💾 备份: {backup}")

    # 读全部内容
    with zipfile.ZipFile(xmind_path, "r") as zin:
        names = zin.namelist()
        contents = {n: zin.read(n) for n in names}

    # 改 content.json（这是 XMind 2020+ 的主数据）
    if "content.json" not in contents:
        print(f"❌ {xmind_path} 不含 content.json，可能是损坏的 xmind 文件")
        sys.exit(1)

    cj = contents["content.json"].decode("utf-8")
    total_changes = 0
    for old, new in replacements:
        n = cj.count(old)
        if n == 0:
            print(f"⚠️  未找到: '{old[:50]}...'")
            continue
        cj = cj.replace(old, new)
        total_changes += n
        print(f"   ✓ '{old[:40]}...' → '{new[:40]}...' (×{n})")
    contents["content.json"] = cj.encode("utf-8")

    # 顺手也改 content.xml（XMind 8 兼容文件，如有）
    if "content.xml" in contents:
        cx = contents["content.xml"].decode("utf-8")
        for old, new in replacements:
            cx = cx.replace(old, new)
        contents["content.xml"] = cx.encode("utf-8")

    if total_changes == 0:
        print("\n❌ 所有替换都未命中，xmind 未修改。回滚备份。")
        os.remove(backup)
        sys.exit(1)

    # 写回（保持 zip 结构和文件顺序）
    tmp = xmind_path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in names:
            zout.writestr(n, contents[n])
    os.replace(tmp, xmind_path)

    print(f"\n✅ 完成 (共 {total_changes} 处替换)")
    print(f"   原大小: {os.path.getsize(backup)} bytes")
    print(f"   新大小: {os.path.getsize(xmind_path)} bytes")
    print(f"   校验通过后可删除备份: rm {backup}")


def main():
    # 支持把路径作为命令行参数传入，也可以用 XMIND_PATH 默认值
    path = sys.argv[1] if len(sys.argv) > 1 else XMIND_PATH
    patch_xmind(path, REPLACEMENTS)


if __name__ == "__main__":
    main()
