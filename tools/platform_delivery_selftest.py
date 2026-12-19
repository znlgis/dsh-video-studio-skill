# -*- coding: utf-8 -*-
"""platform_delivery_selftest.py — 平台交付规格接入自测（纯标准库，不需要 ffmpeg/字体）。

覆盖：平台解析优先级（--platform > film.json.platform > intake.json 推断）、
check_delivery 的通过 / 失败 / 未确认 skipped / 无平台 n/a、inferred 与 observed 警告、
时长未知不冒充通过、安全区经验值提醒、precheck 接线、filmcheck 校验、
G17 账本与 QC 报告渲染、make next 平台摘要、CLI 退出码与交付检查单。
用法：python tools/platform_delivery_selftest.py
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import filmcheck as FC  # noqa: E402
import gates as GT  # noqa: E402
import make as MK  # noqa: E402
import platformcheck as PC  # noqa: E402
import precheck  # noqa: E402


def _write(path, obj):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)


def _codes(items):
    return [x.get("code") for x in (items or [])]


def _film(platform=None, width=None, height=None):
    data = {"title": "测试片", "engine": "pil",
            "lines": [{"id": "l01", "kind": "hook", "text": "第一句话", "sub": "第一句话"},
                      {"id": "l02", "kind": "body", "text": "第二句话", "sub": "第二句话"}]}
    if width is not None and height is not None:
        data["video"] = {"width": width, "height": height}
    if platform is not None:
        data["platform"] = platform
    return data


def _design():
    return {"visual": {"palette": {"bg": [245, 245, 242]},
                       "transition": {"kind": "dip", "dur": 0.5},
                       "subtitle": {"size": 48}}}


def _run_precheck(project, film_name="film.json", extra=None):
    """在 project 目录里跑 precheck.main，返回 (rc, payload)。"""
    old = os.getcwd()
    buf = io.StringIO()
    try:
        os.chdir(project)
        argv = [film_name, "--design", os.path.join("work", "design.json"),
                "--work", "work", "--json"] + list(extra or [])
        with contextlib.redirect_stdout(buf):
            rc = precheck.main(argv)
    finally:
        os.chdir(old)
    return rc, json.loads(buf.getvalue())


class ResolveTests(unittest.TestCase):
    def test_priority_and_sources(self):
        film = {"platform": "抖音"}
        intake = {"platform": "xiaohongshu"}
        r = PC.resolve_platform(explicit="bilibili", film=film, intake=intake)
        self.assertEqual((r["id"], r["origin"], r["inferred"], r["declared"]),
                         ("bilibili", PC.ORIGIN_EXPLICIT, False, True))
        r = PC.resolve_platform(film=film, intake=intake)
        self.assertEqual((r["id"], r["origin"], r["inferred"], r["declared"]),
                         ("douyin", PC.ORIGIN_FILM, False, True))
        r = PC.resolve_platform(film={}, intake=intake)
        self.assertEqual((r["id"], r["origin"], r["inferred"], r["declared"]),
                         ("xiaohongshu", PC.ORIGIN_INTAKE, True, False))
        r = PC.resolve_platform()
        self.assertIsNone(r["id"])
        self.assertEqual(r["origin"], PC.ORIGIN_NONE)

    def test_unknown_and_bad_types_fail_loudly(self):
        with self.assertRaises(ValueError):
            PC.resolve_platform(explicit="weibo")
        with self.assertRaises(ValueError):
            PC.resolve_platform(film={"platform": ["douyin"]})
        block = PC.check("weibo", width=1080, height=1920, duration_s=60)
        self.assertEqual(block["status"], "fail")
        self.assertEqual(_codes(block["fails"]), ["unknown_platform"])

    def test_public_canonical(self):
        import platforms as P
        self.assertEqual(P.canonical_id("抖音"), "douyin")
        self.assertIsNone(P.canonical_id(""))
        with self.assertRaises(ValueError):
            P.canonical_id("weibo")


class CheckTests(unittest.TestCase):
    def test_pass_observed_keeps_warning(self):
        b = PC.check("douyin", width=1080, height=1920, duration_s=60)
        self.assertEqual((b["status"], b["gate_status"], b["ok"]), ("pass", "pass", True))
        self.assertEqual(b["fails"], [])
        self.assertIn("spec_observed_not_official", _codes(b["warns"]))
        self.assertEqual(b["spec"]["source"], "observed")
        self.assertEqual(b["safe_rect"], [0, 288, 1080, 1632])
        self.assertIn("经验值", b["safe_area_note"])

    def test_size_and_aspect_fail(self):
        b = PC.check("douyin", width=1920, height=1080, duration_s=60)
        self.assertEqual(b["status"], "fail")
        self.assertFalse(b["ok"])
        self.assertIn("size_mismatch", _codes(b["fails"]))
        self.assertIn("aspect_mismatch", _codes(b["fails"]))
        self.assertTrue(b["advice"])

    def test_duration_exceeded(self):
        b = PC.check("douyin", width=1080, height=1920, duration_s=180.5)
        self.assertEqual(b["status"], "fail")
        self.assertIn("duration_exceeded", _codes(b["fails"]))

    def test_unverified_duration_limit_is_skipped_not_pass(self):
        b = PC.check("xiaohongshu", width=1080, height=1440, duration_s=30)
        self.assertEqual(b["status"], "skipped")
        self.assertEqual(b["gate_status"], "skipped")
        self.assertIn("duration_limit_unverified", b["unverified"])
        self.assertNotEqual(b["status"], "pass")

    def test_unknown_duration_and_size_are_skipped(self):
        b = PC.check("douyin", width=1080, height=1920, duration_s=None)
        self.assertEqual(b["status"], "skipped")
        self.assertIn("duration_unverified", b["unverified"])
        self.assertNotIn("duration_exceeded", _codes(b["fails"]))
        b = PC.check("douyin", width=None, height=None, duration_s=60)
        self.assertEqual(b["status"], "skipped")
        self.assertIn("size_unverified", b["unverified"])
        self.assertEqual(b["fails"], [])

    def test_no_platform_is_na_and_ledger_skipped(self):
        b = PC.no_platform_block(PC.resolve_platform())
        self.assertEqual((b["status"], b["gate_status"], b["ok"]), ("n/a", "skipped", None))
        b2 = PC.check(None, width=1080, height=1920, duration_s=60)
        self.assertEqual(b2["status"], "n/a")
        self.assertIn("skipped != 通过", b2["detail"])

    def test_inferred_spec_warns_and_skips(self):
        b = PC.check("wechat-channels", width=1080, height=1260, duration_s=30)
        self.assertEqual(b["status"], "skipped")
        self.assertIn("spec_inferred", _codes(b["warns"]))
        self.assertIn("duration_limit_unverified", _codes(b["warns"]))
        self.assertNotIn("spec_observed_not_official", _codes(b["warns"]))
        b2 = PC.check("generic", width=1920, height=1080, duration_s=30)
        self.assertIn("spec_inferred", _codes(b2["warns"]))

    def test_intake_inference_is_warning_not_confirmation(self):
        res = PC.resolve_platform(film={}, intake={"platform": "douyin"})
        b = PC.check(res["id"], resolved=res, width=1080, height=1920, duration_s=60)
        self.assertTrue(b["resolution"]["inferred"])
        self.assertIn("platform_inferred", _codes(b["warns"]))
        self.assertIn("--platform", " ".join(b["advice"]))
        self.assertEqual(b["status"], "pass")

    def test_safe_area_empirical_warning(self):
        b = PC.check("douyin", width=1080, height=1920, duration_s=60,
                     layout_safe=(65, 120, 1015, 1610),
                     layout_sub_band=(80, 1450, 1000, 1616),
                     layout_size=(1080, 1920))
        self.assertIn("safe_area_layout_exceeds", _codes(b["warns"]))
        self.assertNotIn("safe_area_subtitle_exceeds", _codes(b["warns"]))
        self.assertEqual(b["status"], "pass")
        b2 = PC.check("bilibili", width=1920, height=1080, duration_s=60,
                      layout_safe=(64, 58, 1856, 974),
                      layout_sub_band=(180, 872, 1740, 1030),
                      layout_size=(1920, 1080))
        self.assertIn("safe_area_layout_exceeds", _codes(b2["warns"]))
        self.assertIn("safe_area_subtitle_exceeds", _codes(b2["warns"]))


class FilmAndPrecheckTests(unittest.TestCase):
    def test_filmcheck_accepts_alias_and_rejects_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "film.json")
            _write(p, _film("抖音"))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = FC.main([p, "--json"])
            self.assertEqual(rc, 0)
            _write(p, _film("weibo"))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = FC.main([p, "--json"])
            self.assertEqual(rc, 1)
            rep = json.loads(buf.getvalue())
            self.assertIn("bad_platform", [e.get("code") for e in rep.get("errors", [])])

    def test_schema_has_platform(self):
        with open(os.path.join(ROOT, "schemas", "film.schema.json"), encoding="utf-8") as fh:
            schema = json.load(fh)
        self.assertIn("platform", schema["properties"])
        self.assertEqual(schema["properties"]["platform"]["type"], ["string", "null"])

    def _project(self, d, film, intake=None, timeline=60.0):
        proj = os.path.join(d, "proj")
        os.makedirs(os.path.join(proj, "work"), exist_ok=True)
        _write(os.path.join(proj, "film.json"), film)
        _write(os.path.join(proj, "work", "design.json"), _design())
        if intake is not None:
            _write(os.path.join(proj, "work", "intake.json"), intake)
        if timeline is not None:
            _write(os.path.join(proj, "work", "timeline.json"),
                   {"total": timeline, "frames": int(timeline * 30), "fps": 30, "scenes": []})
        return proj

    def test_precheck_matches_film_platform_and_uses_timeline(self):
        with tempfile.TemporaryDirectory() as d:
            proj = self._project(d, _film("bilibili"), intake={"platform": "xiaohongshu"})
            rc, payload = _run_precheck(proj)
            b = payload["platform"]
            self.assertEqual(rc, 0)
            self.assertEqual((b["status"], b["id"], b["resolution"]["origin"]),
                             ("pass", "bilibili", PC.ORIGIN_FILM))
            self.assertEqual(b["measured"]["duration_s"], 60.0)
            self.assertIn("platform_spec_observed_not_official",
                          _codes(payload["warnings"]))
            self.assertFalse([e for e in payload["errors"] if e["code"].startswith("platform_")])

    def test_precheck_explicit_overrides_and_fails_on_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            proj = self._project(d, _film("douyin"))
            rc, payload = _run_precheck(proj, extra=["--platform", "bilibili"])
            b = payload["platform"]
            self.assertEqual(rc, 0)
            self.assertEqual((b["status"], b["id"], b["resolution"]["origin"]),
                             ("pass", "bilibili", PC.ORIGIN_EXPLICIT))
            rc2, payload2 = _run_precheck(proj, extra=["--platform", "douyin"])
            self.assertEqual(rc2, 1)
            self.assertEqual(payload2["platform"]["id"], "douyin")
            self.assertEqual(payload2["platform"]["resolution"]["origin"], PC.ORIGIN_EXPLICIT)
            ecodes = _codes(payload2["errors"])
            self.assertIn("platform_size_mismatch", ecodes)
            self.assertIn("platform_aspect_mismatch", ecodes)

    def test_precheck_unknown_platform_is_error(self):
        with tempfile.TemporaryDirectory() as d:
            proj = self._project(d, _film())
            rc, payload = _run_precheck(proj, extra=["--platform", "weibo"])
            self.assertEqual(rc, 1)
            self.assertEqual(payload["platform"]["status"], "fail")
            self.assertIn("platform_unknown_platform", _codes(payload["errors"]))

    def test_precheck_no_platform_is_na_warning(self):
        with tempfile.TemporaryDirectory() as d:
            proj = self._project(d, _film())
            rc, payload = _run_precheck(proj)
            self.assertEqual(rc, 0)
            self.assertEqual(payload["platform"]["status"], "n/a")
            self.assertEqual(payload["platform"]["gate_status"], "skipped")
            self.assertIn("platform_absent", _codes(payload["warnings"]))
            # --strict：n/a 的警告也算失败
            rc2, _ = _run_precheck(proj, extra=["--strict"])
            self.assertEqual(rc2, 1)

    def test_precheck_intake_inferred_warns(self):
        with tempfile.TemporaryDirectory() as d:
            proj = self._project(d, _film(), intake={"platform": "bilibili"})
            rc, payload = _run_precheck(proj)
            b = payload["platform"]
            self.assertEqual(rc, 0)
            self.assertEqual((b["status"], b["id"], b["resolution"]["origin"], b["resolution"]["inferred"]),
                             ("pass", "bilibili", PC.ORIGIN_INTAKE, True))
            wcodes = _codes(payload["warnings"])
            self.assertIn("platform_platform_inferred", wcodes)
            self.assertIn("platform_spec_observed_not_official", wcodes)

    def test_precheck_duration_unknown_and_inferred_spec_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            proj = self._project(d, _film("bilibili"), timeline=None)
            rc, payload = _run_precheck(proj)
            self.assertEqual(rc, 0)
            self.assertEqual(payload["platform"]["status"], "skipped")
            self.assertIn("platform_duration_unverified", _codes(payload["warnings"]))
            rc2, _ = _run_precheck(proj, extra=["--strict"])
            self.assertEqual(rc2, 1)
        with tempfile.TemporaryDirectory() as d:
            proj = self._project(d, _film("generic"))
            rc, payload = _run_precheck(proj)
            self.assertEqual(rc, 0)
            self.assertEqual(payload["platform"]["status"], "pass")
            self.assertIn("platform_spec_inferred", _codes(payload["warnings"]))

    def test_precheck_check_platform_direct_unverified_limit_and_inferred(self):
        with tempfile.TemporaryDirectory() as d:
            w = os.path.join(d, "work")
            _write(os.path.join(w, "timeline.json"), {"total": 30.0})
            rows = []
            b = precheck.check_platform(_film("xiaohongshu", 1080, 1440), rows, work_dir=w)
            self.assertEqual(b["status"], "skipped")
            self.assertIn("duration_limit_unverified", b["unverified"])
            self.assertIn("platform_duration_limit_unverified", _codes(rows))
            rows2 = []
            b2 = precheck.check_platform(_film("wechat-channels", 1080, 1260), rows2,
                                         work_dir=w, explicit="")
            self.assertEqual(b2["status"], "skipped")
            self.assertIn("platform_spec_inferred", _codes(rows2))
            self.assertIn("platform_duration_limit_unverified", _codes(rows2))
            # 显式优先于 film.json：
            rows3 = []
            b3 = precheck.check_platform(_film("wechat-channels", 1080, 1260), rows3,
                                         work_dir=w, explicit="bilibili")
            self.assertEqual(b3["id"], "bilibili")
            self.assertEqual(b3["resolution"]["origin"], PC.ORIGIN_EXPLICIT)


class ReportAndWiringTests(unittest.TestCase):
    def test_ledger_and_report_carry_platform_block(self):
        with tempfile.TemporaryDirectory() as d:
            w = os.path.join(d, "work")
            os.makedirs(w, exist_ok=True)
            lg = GT.GateLedger(w)
            b = PC.check("douyin", width=1080, height=1920, duration_s=60,
                         duration_source="probe", resolved=PC.resolve_platform(explicit="douyin"))
            lg.ok("G17", PC.GATE_TITLE, b["detail"])
            lg.platform = b
            lg.write_json()
            with open(os.path.join(w, "gates.json"), encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved["platform"]["id"], "douyin")
            rep = GT.write_report(w, os.path.join(d, "out", "QC-REPORT.md"))
            with open(rep, encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("## 三·六、平台交付规格（G17）", text)
            self.assertIn("| 目标平台 | 抖音（douyin） |", text)
            self.assertIn("规格来源", text)
            self.assertIn("spec_observed_not_official", text)
            self.assertIn("安全区提示", text)
            self.assertIn("| 目标平台 |", text.split("## 一、门禁矩阵")[0])

    def test_report_without_block_does_not_claim_pass(self):
        with tempfile.TemporaryDirectory() as d:
            w = os.path.join(d, "work")
            os.makedirs(w, exist_ok=True)
            lg = GT.GateLedger(w)
            lg.skip("G17", PC.GATE_TITLE, "未指定目标平台（n/a）")
            lg.write_json()
            rep = GT.write_report(w, os.path.join(d, "out", "QC-REPORT.md"))
            with open(rep, encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("| 目标平台 | 未指定（G17 n/a，平台规格未查） |", text)
            self.assertIn("账本里没有平台检查记录", text)
            self.assertIn("skipped != 通过", text)

    def test_render_and_make_wiring_static(self):
        with open(os.path.join(SCRIPTS, "render.py"), encoding="utf-8") as fh:
            rsrc = fh.read()
        for need in ("def _qa_platform_gate(", "_qa_platform_gate(lg, rep, tl, script, work, platform=platform)",
                     "lg.platform = dict(block)", '"--platform"', "platform=a.platform",
                     "pc.resolve_platform(explicit=platform, film=script, intake=intake)"):
            self.assertIn(need, rsrc)
        with open(os.path.join(SCRIPTS, "make.py"), encoding="utf-8") as fh:
            msrc = fh.read()
        self.assertIn('"--platform"', msrc)
        self.assertIn("_platform_next_info", msrc)
        self.assertIn("_qc_platform_lines", msrc)

    def test_make_next_platform_summary(self):
        with tempfile.TemporaryDirectory() as d:
            film = os.path.join(d, "film.json")
            work = os.path.join(d, "work")
            _write(film, _film())
            _write(os.path.join(work, "intake.json"), {"platform": "xiaohongshu"})
            info = MK._platform_next_info(film, work)
            self.assertEqual((info["id"], info["origin"], info["inferred"]),
                             ("xiaohongshu", PC.ORIGIN_INTAKE, True))
            self.assertIn("推断", MK._platform_next_line(info))
            _write(film, _film("douyin"))
            info = MK._platform_next_info(film, work)
            self.assertEqual((info["id"], info["origin"]), ("douyin", PC.ORIGIN_FILM))
            _write(film, _film())
            os.remove(os.path.join(work, "intake.json"))
            info = MK._platform_next_info(film, work)
            self.assertIsNone(info["id"])
            self.assertIn("未指定", MK._platform_next_line(info))


class CliTests(unittest.TestCase):
    def _cli(self, args, cwd=None):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "platformcheck.py")] + args,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              cwd=cwd or SCRIPTS, timeout=60)

    def test_cli_json_out_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "out", "PLATFORM-CHECK.md")
            p = self._cli(["--platform", "douyin", "--width", "1080", "--height", "1920",
                           "--duration", "60", "--json", "--out", out])
            self.assertEqual(p.returncode, 0, p.stderr)
            doc = json.loads(p.stdout)
            self.assertEqual(doc["status"], "pass")
            with open(out, encoding="utf-8") as fh:
                md = fh.read()
            self.assertIn("未联网核对平台官方最新规则", md)
            self.assertIn("不自动上传", md)
            self.assertIn("平台交付规格检查单（G17）", md)
            p = self._cli(["--platform", "douyin", "--width", "1920", "--height", "1080",
                           "--duration", "60", "--json"])
            self.assertEqual(p.returncode, 1)
            self.assertEqual(json.loads(p.stdout)["status"], "fail")
            p = self._cli(["--platform", "xiaohongshu", "--width", "1080", "--height", "1440",
                           "--duration", "30", "--strict"])
            self.assertEqual(p.returncode, 1)
            p = self._cli(["--platform", "weibo", "--json"])
            self.assertEqual(p.returncode, 2)
            p = self._cli(["--json"])
            self.assertEqual(p.returncode, 0)
            self.assertEqual(json.loads(p.stdout)["status"], "n/a")

    def test_cli_reads_film_and_timeline(self):
        with tempfile.TemporaryDirectory() as d:
            film = os.path.join(d, "film.json")
            _write(film, _film("douyin", 1080, 1920))
            _write(os.path.join(d, "work", "timeline.json"), {"total": 45.0})
            p = self._cli(["--film", film, "--work", os.path.join(d, "work"), "--json"])
            self.assertEqual(p.returncode, 0, p.stderr)
            doc = json.loads(p.stdout)
            self.assertEqual((doc["id"], doc["resolution"]["origin"], doc["status"]),
                             ("douyin", PC.ORIGIN_FILM, "pass"))
            self.assertEqual(doc["measured"]["duration_s"], 45.0)
            self.assertEqual(doc["measured"]["duration_source"], "timeline")


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
