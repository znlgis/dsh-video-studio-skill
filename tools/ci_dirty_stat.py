# -*- coding: utf-8 -*-
"""ci_dirty_stat.py — 抓「同长度改动被 git stat 缓存漏提交」。

为什么需要它（同一个坑踩了三次）
--------------------------------
git 判断"文件改没改"先看索引里记的 stat 缓存（mtime / size / ino…），只有对不上才去比内容。
于是**同长度改动 + 同一秒内编辑**（121→124 条、3.4.0→3.5.0 都是等长字符串替换）会被判定
"没改过"：`git add -A` 静默跳过，工作区是新的、索引和提交还是旧的。

这个坑在本仓库真实发生过三次：
  * 3.1.0：README.en.md 徽章 3.0.0→3.1.0（等长）漏提交；
  * 3.4.0：package.json version 3.3.0→3.4.0（等长）漏提交 → 远程 CI 红；
  * 3.5.0：121 条→124 条、3.4.0→3.5.0 共 10 个文件漏提交 → 远程 CI 红两轮。

本地 `ci_check` 读的是**工作区**（新内容，绿），远程 CI 读的是**提交**（旧内容，红），
所以"本地全绿"完全掩盖了它。这个脚本直接比对 `git rev-parse :<file>`（索引 blob）与
`git hash-object --path=<file>`（按 git add 语义过滤后的工作区 blob）：索引与工作区不一致
却 `git status` 显示干净，就是被 stat 缓存藏掉了。

用法
----
    python tools/ci_dirty_stat.py            # 列出被藏掉的改动；有则退 1
    python tools/ci_dirty_stat.py --json     # 机读
    python tools/ci_dirty_stat.py --list     # 只打印文件清单（给脚本用）

退出码：0 = 工作区与索引一致；1 = 有被 stat 缓存藏掉的改动；2 = 不是 git 仓库 / git 不可用。

修法：对列出的文件 `touch` 一下再 `git add`（mtime 变了 git 才会重读内容），
或者 `git update-index --really-refresh` 之后重加。修完再跑一次确认清空。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys


def _run(args, cwd):
    """跑一条 git 命令，返回 (rc, stdout_bytes, stderr_text)。"""
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True)
    except OSError as e:
        return 127, b"", str(e)
    return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace")


def find_hidden(cwd=None):
    """返回被 stat 缓存藏掉的文件列表（索引 blob != 工作区过滤后 blob）。"""
    cwd = cwd or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if shutil.which("git") is None:
        raise RuntimeError("git 不可用")
    rc, out, err = _run(["git", "rev-parse", "--is-inside-work-tree"], cwd)
    if rc != 0 or out.strip() != b"true":
        raise RuntimeError("不是 git 仓库：%s" % (err or out))
    rc, out, _ = _run(["git", "ls-files"], cwd)
    if rc != 0:
        raise RuntimeError("git ls-files 失败")
    hidden = []
    for raw in out.decode("utf-8", "surrogateescape").splitlines():
        path = raw.strip()
        if not path:
            continue
        rc1, idx, _ = _run(["git", "rev-parse", ":" + path], cwd)
        if rc1 != 0:
            continue
        rc2, wt, _ = _run(["git", "hash-object", "--path=" + path, "--", path], cwd)
        if rc2 != 0:
            continue
        if idx.strip() and wt.strip() and idx.strip() != wt.strip():
            hidden.append(path)
    return hidden


def main(argv=None):
    ap = argparse.ArgumentParser(description="抓同长度改动被 git stat 缓存漏提交的文件")
    ap.add_argument("--json", action="store_true", help="机读输出")
    ap.add_argument("--list", action="store_true", help="只打印文件清单")
    a = ap.parse_args(argv)
    try:
        hidden = find_hidden()
    except RuntimeError as e:
        sys.stderr.write("SKIP %s\n" % e)
        return 2
    if a.json:
        print(json.dumps({"hidden": hidden, "count": len(hidden)}, ensure_ascii=False, indent=1))
    elif a.list:
        for f in hidden:
            print(f)
    elif hidden:
        print("FAIL 有 %d 个文件的改动被 git stat 缓存藏掉了（工作区 != 索引）：" % len(hidden))
        for f in hidden:
            print("  - %s" % f)
        print("修法：touch 这些文件后重新 git add（mtime 变了 git 才会重读内容），再跑一次本脚本确认清空。")
    else:
        print("PASS 工作区与索引一致（没有同长度改动被 stat 缓存藏掉）")
    return 1 if hidden else 0


if __name__ == "__main__":
    sys.exit(main())
