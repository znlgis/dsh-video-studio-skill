# -*- coding: utf-8 -*-
"""platform_gate_selftest.py — G17 平台交付门禁的真实接线回归（不联网、不调 ffmpeg）。

它回答的不是「platforms.py 的公式对不对」（那由 selfcheck #135 与
tools/platform_delivery_selftest.py 覆盖），而是「render._qa_platform_gate 有没有把
platformcheck 的 fail/pass/skipped 三态如实写进账本、有没有落盘 work/platform.json」。

为什么需要：selfcheck 只直接调用 _qa_gates（不含 G17），render.py:3080 的 G17 调用只在
st_qa 里（需完整 QA/ffmpeg probe）。于是「G17 fail 分支被写坏成 pass」这类回归在自检里
没有任何用例会红——falsify 的 ledger:G17 mutant 也杀不掉。这里用 fake GateLedger + 真实
_qa_platform_gate + 真实 platformcheck.check/check_delivery 的最小 probe 补齐这条接线。

只写 %TEMP% 下的一次性 work 目录（TemporaryDirectory 自动清理），不写仓库。
用法：python tools/platform_gate_selftest.py   # 退出码 0=全过，1=有断言失败
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile

def _setup_stdio():
    """Windows 非 tty（CI 管道）默认 cp1252 会在打印中文 PASS 行时 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                           # noqa: BLE001
            pass


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
# 固定横屏画布解释（layoutkit 在 import 期读它；不设置时 CI 与本地默认值可能不同）。
os.environ.setdefault("VIDEO_STUDIO_LAYOUT", "landscape")

import render as R  # noqa: E402


class FakeLedger:
    """只实现 _qa_platform_gate 用到的最小账本接口；记录每条 G17 的 ok/fail/skip。"""

    def __init__(self, work):
        self.work = work
        self.items = []
        self.platform = None

    def _add(self, gid, title, status, detail):
        self.items = [x for x in self.items if x["id"] != gid]
        row = {"id": gid, "title": title, "status": status, "detail": detail}
        self.items.append(row)
        return row

    def ok(self, gid, title, detail=""):
        return self._add(gid, title, "pass", detail)

    def fail(self, gid, title, detail=""):
        return self._add(gid, title, "fail", detail)

    def skip(self, gid, title, detail=""):
        return self._add(gid, title, "skipped", detail)


def _probe(width=1080, height=1920, duration="60.0"):
    video = {"codec_type": "video"}
    if width is not None:
        video["width"] = width
    if height is not None:
        video["height"] = height
    fmt = {} if duration is None else {"duration": duration}
    return {"probe": {"streams": [video, {"codec_type": "audio"}], "format": fmt}}


def _run(platform="", film=None, probe=None, intake=None):
    """在临时 work 目录跑一次真实的 _qa_platform_gate，返回 (账本 G17 行, block, platform.json)。"""
    with tempfile.TemporaryDirectory(prefix="vs_g17_selftest_") as d:
        work = os.path.join(d, "work")
        os.makedirs(work)
        if intake is not None:
            with open(os.path.join(work, "intake.json"), "w", encoding="utf-8") as fh:
                json.dump(intake, fh, ensure_ascii=False)
        lg = FakeLedger(work)
        with contextlib.redirect_stdout(io.StringIO()):
            block = R._qa_platform_gate(lg, probe or _probe(), {}, film or {}, work, platform=platform)
        g17 = [x for x in lg.items if x["id"] == "G17"]
        artifact = None
        p = os.path.join(work, "platform.json")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                artifact = json.load(fh)
        return (g17[-1] if g17 else None), block, artifact


def main():
    checks = []
    failures = []

    def check(cond, msg):
        checks.append(msg)
        if not cond:
            failures.append(msg)

    # 1) 合规：抖音竖屏 1080x1920 / 60s -> pass，platform.json 与账本 platform 块一致
    row, block, art = _run(platform="douyin", probe=_probe(1080, 1920, "60.0"))
    check(row is not None and row["status"] == "pass", "合规竖屏 + 60s：G17 必须记 pass（实际 %r）" % (row,))
    check(isinstance(block, dict) and block.get("status") == "pass", "合规时 block.status=pass")
    check(art is not None and art.get("gate") == "G17" and art.get("status") == "pass", "work/platform.json 落盘且 status=pass")
    check(art is not None and art.get("measured", {}).get("width") == 1080 and art["measured"].get("height") == 1920,
          "platform.json 的 measured 记录 probe 实测宽高")
    check(any(x.get("ok") is True for x in [block]), "block.ok=True（platforms.check_delivery 口径）")

    # 2) 尺寸/画幅违规 -> fail（横屏投抖音）
    row, block, art = _run(platform="douyin", probe=_probe(1920, 1080, "60.0"))
    codes = [f.get("code") for f in (block or {}).get("fails") or []]
    check(row is not None and row["status"] == "fail", "横屏发抖音：G17 必须记 fail（实际 %r）" % (row,))
    check("size_mismatch" in codes and "aspect_mismatch" in codes, "尺寸违规时 fails 明确列出 size/aspect（实际 %r）" % (codes,))
    check(art is not None and art.get("status") == "fail", "失败场景 platform.json 也如实写 fail")

    # 3) 时长超限 -> fail
    row, block, art = _run(platform="douyin", probe=_probe(1080, 1920, "180.5"))
    codes = [f.get("code") for f in (block or {}).get("fails") or []]
    check(row is not None and row["status"] == "fail", "抖音 180.5s 超上限：G17 必须记 fail（实际 %r）" % (row,))
    check("duration_exceeded" in codes, "时长超限时 fails 明确列出 duration_exceeded（实际 %r）" % (codes,))

    # 4) 时长未知 -> skipped（不能当 pass）
    row, block, art = _run(platform="douyin", probe=_probe(1080, 1920, None))
    check(row is not None and row["status"] == "skipped", "时长未知：G17 必须记 skipped 而不是 pass（实际 %r）" % (row,))
    check(isinstance(block, dict) and block.get("status") == "skipped" and "duration_unverified" in (block.get("unverified") or []),
          "时长未知时 block.status=skipped 且 unverified 含 duration_unverified")

    # 5) 无平台 -> n/a 且账本 skipped（skipped != 通过）
    row, block, art = _run(platform="", film={}, probe=_probe(1080, 1920, "60.0"))
    check(isinstance(block, dict) and block.get("status") == "n/a", "未指定平台：block.status 必须是 n/a（实际 %r）" % ((block or {}).get("status"),))
    check(row is not None and row["status"] == "skipped", "未指定平台：账本必须记 skipped（不能冒充 pass）")
    check(art is not None and art.get("status") == "n/a", "未指定平台时 platform.json 记录 n/a")

    # 6) intake 推断平台 -> 仍提示 inferred，并走真实检查
    row, block, art = _run(platform="", film={}, probe=_probe(1080, 1920, "60.0"), intake={"platform": "douyin"})
    check(row is not None and row["status"] == "pass" and block.get("status") == "pass", "intake 推断 douyin 且实测合规：G17 pass")
    check((block or {}).get("resolution", {}).get("origin") == "intake" and block["resolution"].get("inferred") is True,
          "intake 推断必须在 resolution 中标记 origin=intake/inferred=true")
    wcodes = [w.get("code") for w in (block or {}).get("warns") or []]
    check("platform_inferred" in wcodes, "intake 推断时保留 platform_inferred 警告")

    # 7) film.json platform 回退（显式 --platform 为空时）
    row, block, art = _run(platform="", film={"platform": "bilibili"}, probe=_probe(1920, 1080, "60.0"))
    check(row is not None and row["status"] == "pass" and (block or {}).get("id") == "bilibili",
          "未传 --platform 时从 film.platform 回退到 bilibili 并 pass")
    check((block or {}).get("resolution", {}).get("origin") == "film", "film 回退时 origin=film")

    # 8) 未知平台 -> fail（不回落 generic）
    row, block, art = _run(platform="weibo", probe=_probe(1080, 1920, "60.0"))
    check(row is not None and row["status"] == "fail", "未知平台：G17 必须记 fail（实际 %r）" % (row,))
    check("unknown_platform" in [f.get("code") for f in (block or {}).get("fails") or []], "未知平台 fails 含 unknown_platform")

    # 9) 尺寸未知 -> skipped（不是 pass）
    row, block, art = _run(platform="douyin", probe=_probe(None, None, "60.0"))
    check(row is not None and row["status"] == "skipped", "尺寸未知：G17 必须记 skipped（实际 %r）" % (row,))
    check("size_unverified" in ((block or {}).get("unverified") or []), "尺寸未知时 unverified 含 size_unverified")

    if failures:
        for msg in failures:
            print("FAIL 平台门禁 G17 自测：" + msg)
        print("FAIL %d / %d" % (len(failures), len(checks)))
        return 1
    print("PASS 平台门禁 G17 自测：%d 项断言（pass / size fail / duration fail / skipped / n/a / inferred / film 回退 / 未知平台 / platform.json）" % len(checks))
    return 0


if __name__ == "__main__":
    _setup_stdio()
    sys.exit(main())
