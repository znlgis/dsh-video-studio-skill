# -*- coding: utf-8 -*-
"""asset_license_selftest.py — tools/asset_license.py 的 --check 语义回归（纯标准库）。

--check 过去是一个从未被读取的空开关：带不带它都按 res["ok"] 退出，也无法“只检查不写盘”。
这里钉住四种调用形态：
  * 合规 + --check：exit 0，不产生 --credits/--ledger 文件；
  * 不合规 + --check：exit 1，同样不写文件；
  * 不合规 + --credits/--ledger（无 --check）：exit 1，但文件仍按旧行为写出（向后兼容）；
  * --check 与 --credits/--ledger 同用：用法冲突 exit 2，不写任何文件。
全部在 %TEMP% 的 TemporaryDirectory 内跑，不触碰仓库。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOOL = os.path.join(HERE, "asset_license.py")

def _setup_stdio():
    """Windows 非 tty（CI 管道）默认 cp1252 会在打印中文 PASS 行时 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                           # noqa: BLE001
            pass


def _run(film, *extra):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, TOOL, "--film", film] + list(extra),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, encoding="utf-8", errors="replace", env=env, cwd=ROOT)


def main():
    checks = []
    failures = []

    def check(cond, msg):
        checks.append(msg)
        if not cond:
            failures.append(msg)

    with tempfile.TemporaryDirectory(prefix="vs_asset_license_") as d:
        good_film = os.path.join(d, "film-good.json")
        bad_film = os.path.join(d, "film-bad.json")
        good = {"title": "授权自测", "lines": [{"text": "x"}], "assets": {"audio": [
            {"path": "rain.wav", "title": "Rain", "author": "A",
             "source": "https://example.invalid/rain", "license": "CC-BY-4.0"}]}}
        bad = {"title": "授权自测", "lines": [{"text": "x"}], "assets": {"audio": [
            {"path": "rain.wav", "title": "Rain", "author": "A",
             "source": "https://example.invalid/rain", "license": "NOT-A-LICENSE"}]}}
        for p, doc in ((good_film, good), (bad_film, bad)):
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False)

        def _run_twice(film, *args):
            # 跑两次：确保失败不是偶发，且两次都不产生文件。
            return [_run(film, *args) for _ in range(2)]

        cpath = os.path.join(d, "out", "CREDITS.txt")
        lpath = os.path.join(d, "out", "LICENSE.md")
        # 1) 合规 + --check（即便同时给了 --credits/--ledger 的输出路径也不该写？不，冲突会 exit 2，
        #    所以这里只传 --check）。
        for r in _run_twice(good_film, "--check"):
            check(r.returncode == 0, "合规 + --check 必须 exit 0（实际 %s，stderr=%s）" % (r.returncode, r.stderr[-200:]))
        check(not os.path.exists(cpath) and not os.path.exists(lpath), "合规 --check 不写任何文件")

        # 2) 不合规 + --check：exit 1 且不写文件（旧实现带着 --credits 会照写）
        for r in _run_twice(bad_film, "--check", "--credits", cpath):
            check(r.returncode == 2, "--check 与 --credits 同用应退出 2（实际 %s）" % r.returncode)
        check(not os.path.exists(cpath), "--check 与 --credits 冲突时不写 CREDITS")
        for r in _run_twice(bad_film, "--check", "--ledger", lpath):
            check(r.returncode == 2, "--check 与 --ledger 同用应退出 2（实际 %s）" % r.returncode)
        check(not os.path.exists(lpath), "--check 与 --ledger 冲突时不写 LICENSE")
        for r in _run_twice(bad_film, "--check"):
            check(r.returncode == 1, "不合规 + --check 必须 exit 1（实际 %s）" % r.returncode)
        r = _run(bad_film, "--json", "--check")
        check(r.returncode == 1 and "INVALID" not in "", "不合规 --json --check 退出 1")
        try:
            payload = json.loads(r.stdout)
            check(payload.get("ok") is False and len(payload.get("errors") or []) == 1,
                  "--json --check 仍输出单份合法 JSON 且 errors 列出未知授权（%r）" % (r.stdout[:120],))
        except ValueError:
            check(False, "--json --check 的 stdout 不是合法单份 JSON：%r" % (r.stdout[:160],))

        # 3) 旧行为：无 --check 时带 --credits/--ledger 仍会写文件（即使不合规），退出 1；不悄悄改坏兼容性
        r = _run(bad_film, "--credits", cpath, "--ledger", lpath)
        check(r.returncode == 1, "不合规 + 无 --check：仍 exit 1（实际 %s）" % r.returncode)
        # 该条授权错误会被排除出 entries，所以 CREDITS 为空是既有设计；只钉"仍会创建文件"的旧行为。
        check(os.path.isfile(cpath), "无 --check 时 --credits 仍写出文件（旧行为保留）")
        check(os.path.isfile(lpath) and os.path.getsize(lpath) > 0, "无 --check 时 --ledger 仍写出非空文件")
        os.remove(cpath)
        os.remove(lpath)
        # 4) 合规 + --credits/--ledger（无 --check）：exit 0 且写出署名/台账
        r = _run(good_film, "--credits", cpath, "--ledger", lpath)
        check(r.returncode == 0, "合规 + --credits/--ledger（无 --check）exit 0（实际 %s）" % r.returncode)
        check(os.path.isfile(cpath) and "Rain" in open(cpath, encoding="utf-8").read(), "CREDITS 含署名条目")
        check(os.path.isfile(lpath) and "授权" in open(lpath, encoding="utf-8").read(), "LICENSE 含授权台账")

    if failures:
        for msg in failures:
            print("FAIL asset_license 自测：" + msg)
        print("FAIL %d / %d" % (len(failures), len(checks)))
        return 1
    print("PASS asset_license 自测：%d 项断言（--check 只读 0/1、参数冲突 exit 2、旧写出行为保留）" % len(checks))
    return 0


if __name__ == "__main__":
    _setup_stdio()
    sys.exit(main())
