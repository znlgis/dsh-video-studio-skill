# -*- coding: utf-8 -*-
"""reviewloop_selftest.py — reviewloop.py / evidencepack.py / review.schema.json 的离线自测。

纯标准库、不联网、不调用模型 API；只在系统临时目录建夹具，不写仓库里的任何产物。
运行：python tools/reviewloop_selftest.py -v
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
SCHEMA_PATH = os.path.join(ROOT, "schemas", "review.schema.json")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import evidencepack as EP          # noqa: E402
import reviewbrief as RB           # noqa: E402
import reviewkit as RK             # noqa: E402
import reviewloop as RL            # noqa: E402
import reviewpacket as RP          # noqa: E402
import reviewscore as RS           # noqa: E402


GOOD_EVIDENCE = "work/review/_sheet.png 与 work/review/frames/ 逐镜验收帧；work/qa/deep.json 无对应异常"
ALL90 = dict((d, {"score": 90, "evidence": GOOD_EVIDENCE}) for d in RS.DIMENSION_IDS)


def _wj(path, obj):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def _rj(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _wb(path, data):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def _read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def _file_hashes(root, skip=("work/review/EVIDENCE.json", "work/review/EVIDENCE.md")):
    out = {}
    for base, _dirs, names in os.walk(root):
        for name in names:
            p = os.path.join(base, name)
            rel = os.path.relpath(p, root).replace("\\", "/")
            if rel in skip:
                continue
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                h.update(fh.read())
            out[rel] = h.hexdigest()
    return out


class Fixture(object):
    """一个完整但很小的项目夹具：film/timeline/gates/deep/text_layout/packet/frames/QC。"""

    def __init__(self, root, content_hash="hash-a"):
        self.root = os.path.abspath(root)
        self.work = os.path.join(self.root, "work")
        self.review = os.path.join(self.work, "review")
        self.out = os.path.join(self.root, "out")
        self.film = os.path.join(self.root, "film.json")
        self.content_hash = content_hash
        for d in (os.path.join(self.work, "qa"), self.review, self.out):
            os.makedirs(d, exist_ok=True)
        _wj(self.film, {"title": "闭环测试片", "lines": [{"id": "s1", "text": "第一句", "dur": 4.0},
                                                       {"id": "s2", "text": "第二句", "dur": 4.0}]})
        self.timeline = {"total": 8.0, "fps": 30, "frames": 240, "scenes": [
            {"id": "s1", "start": 0.0, "end": 4.0, "dur": 4.0, "text": "第一句"},
            {"id": "s2", "start": 4.0, "end": 8.0, "dur": 4.0, "text": "第二句"}]}
        _wj(os.path.join(self.work, "timeline.json"), self.timeline)
        self.write_gates()
        self.write_deep()
        self.write_layout()
        _wj(os.path.join(self.root, "precheck.json"),
            {"ok": True, "errors": [], "warnings": ["标题偏长，可能折行（预检 warning）"]})
        self.mp4 = os.path.join(self.out, "film.mp4")
        _wb(self.mp4, b"FAKE-MP4-PAYLOAD-V1" * 8)
        self.write_qc()
        self.marks = RK.review_marks(self.timeline)
        self.frame_paths = []
        for i, m in enumerate(self.marks["marks"]):
            for kind in ("enter", "settle"):
                sec = float(m[kind + "_s"])
                name = "%02d_%s_%s_%05.2fs.png" % (i, m["id"], kind, sec)
                p = os.path.join(self.review, "frames", name)
                _wb(p, ("PNG-DUMMY-%d-%s-%s" % (i, kind, sec)).encode("utf-8"))
                self.frame_paths.append(p)
        _wb(os.path.join(self.review, "_sheet.png"), b"PNG-DUMMY-SHEET")
        st = os.stat(self.mp4)
        _wj(os.path.join(self.review, "_source.json"),
            {"mp4": os.path.abspath(self.mp4), "size": int(st.st_size),
             "mtime": round(float(st.st_mtime), 3), "frames": len(self.frame_paths)})
        self.write_packet()

    # ---- 可重写的源产物 ----
    def write_gates(self, items=None, content_hash=None):
        items = items if items is not None else [
            {"id": "G5", "title": "响度 / 真峰", "status": "pass", "detail": "响度达标"},
            {"id": "G9", "title": "帧级深检", "status": "fail", "detail": "单帧闪烁 t=2.00s score=18.0"},
            {"id": "G13", "title": "版式文字冲突", "status": "skipped", "detail": "采集器未执行"}]
        _wj(os.path.join(self.work, "gates.json"),
            {"schema": 1, "contentHash": self.content_hash if content_hash is None else content_hash,
             "counts": {}, "items": items})

    def write_deep(self, errors=None, warnings=None, **extra):
        errors = errors if errors is not None else ["单帧闪烁 t=2.00s score=18.0（亮度异常）"]
        warnings = warnings if warnings is not None else [
            "画面长时间静止（可能卡帧/忘了加动画）：5.00–7.00s（连续 2.0s）"]
        doc = {"errors": errors, "warnings": warnings, "flicker": [], "black_windows": [], "sync": []}
        doc.update(extra)
        _wj(os.path.join(self.work, "qa", "deep.json"), doc)

    def write_layout(self, errors=None, warnings=None, **extra):
        errors = errors if errors is not None else ["s2@4.20s 文字压盖 55%：'标题' 与 '副标'"]
        warnings = warnings if warnings is not None else ["s1@0.50s 正文压进字幕带：'正文' y=900..980"]
        doc = {"errors": errors, "warnings": warnings, "skipped": [], "failed": [], "checked": 2, "boxes": 20}
        doc.update(extra)
        _wj(os.path.join(self.work, "qa", "text_layout.json"), doc)

    def write_qc(self):
        text = "\n".join([
            "# QC 报告（成片交付凭据）", "",
            "## 一、门禁矩阵", "",
            "| 门禁 | 判据 | 结果 | 实测 / 说明 |",
            "|---|---|---|---|",
            "| `G9` | 帧级深检 | **fail** | 单帧闪烁 |",
            "| `G14` | 节拍网格 | **skipped** | 没有音乐 |",
            "", "## 二、人工签核", "",
            "## 四、本次绕过的门禁（留痕，不是通过）", "",
            "- 网关文字采集：本机缺浏览器", "", "## 五、结论", "",
            "- **未通过**：按上表逐条修。", ""])
        with open(os.path.join(self.out, "QC-REPORT.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    def write_packet(self, title="闭环测试片", content_hash=None, frame_count=None):
        ch = self.content_hash if content_hash is None else content_hash
        artifacts = [os.path.relpath(p, self.review).replace("\\", "/") for p in self.frame_paths]
        m = RP.packet_manifest(
            title=title, content_hash=ch, duration_s=8.0, fps=30, frames=240,
            frame_source="mp4", marks=self.marks["marks"],
            gates_summary={"pass": 1, "fail": 1, "skipped": 1, "failItems": ["G9 单帧闪烁"], "skipItems": ["G13 未执行"]},
            artifacts=artifacts, generated_at="2026-01-01 00:00:00")
        if frame_count is not None:
            m["reviewFrameCount"] = frame_count
        _wj(os.path.join(self.review, "packet.json"), m)
        with open(os.path.join(self.review, "PACKET.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(RP.packet_markdown(m, report_path="../out/QC-REPORT.md", sheet_path="_sheet.png", frames_dir="frames"))
        with open(os.path.join(self.review, "REVIEWER-BRIEF.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(RB.brief_markdown(m))

    # ---- reviewloop 操作 ----
    def prepare(self):
        return RL.prepare(work=self.work)

    def status(self):
        return RL.status(work=self.work)

    def history(self):
        return RL.history(work=self.work)

    def score(self, revisions=None):
        return RL.score(work=self.work, revisions=revisions)

    def submit(self, dims=None, issues=None, claimed="auto", mutate=None):
        path = os.path.join(self.review, "REVIEW.json")
        rev = _rj(path)
        base = dict((d, dict(v)) for d, v in ALL90.items())
        for d, v in (dims or {}).items():
            base[d] = v
        rev["dimensions"] = base
        rev["issues"] = [] if issues is None else issues
        if claimed == "auto":
            tmp = RS.evaluate({"dimensions": base, "issues": rev["issues"]})
            rev["claimed"] = {"weighted_score": tmp["weighted_score"],
                              "blocking_issue_count": tmp["blocking_issue_count"],
                              "passed": tmp["passed"], "delivery_allowed": tmp["delivery_allowed"]}
        elif isinstance(claimed, dict):
            rev["claimed"] = claimed
        else:
            rev["claimed"] = None
        if mutate is not None:
            mutate(rev)
        _wj(path, rev)
        return rev

    def edit_receipt(self, fn):
        path = os.path.join(self.review, "REVIEW.json")
        rev = _rj(path)
        fn(rev)
        _wj(path, rev)
        return rev

    def score_path(self):
        return os.path.join(self.review, "SCORE.json")

    def ledger_path(self):
        return os.path.join(self.work, "issues.json")


def _silent(fn, *args, **kwargs):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        rc = fn(*args, **kwargs)
    return rc, buf.getvalue()


# ================================================================ evidencepack
class EvidencePackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="vs-evidence-")
        self.fx = Fixture(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_build_maps_marks_extracts_problems_and_queries(self):
        before = _file_hashes(self.tmp)
        res = EP.build(work=self.fx.work)
        self.assertEqual(res["state"], "ready", res["message"])
        self.assertTrue(res["ok"])
        self.assertFalse(res["stale"])
        self.assertEqual(_file_hashes(self.tmp), before, "evidencepack 不得修改原产物")
        ev_path = os.path.join(self.fx.review, "EVIDENCE.json")
        self.assertTrue(os.path.isfile(ev_path))
        self.assertTrue(os.path.isfile(os.path.join(self.fx.review, "EVIDENCE.md")))
        snap = _rj(ev_path)
        self.assertEqual(snap["schema"], EP.SCHEMA)
        self.assertEqual(len(snap["fingerprint"]), 64)
        self.assertEqual(snap["contentHash"], "hash-a")
        self.assertEqual(snap["gateCounts"], {"pass": 1, "fail": 1, "skipped": 1})

        # frame numbers -> scene/timecode mapping computed by reviewkit.review_marks
        self.assertEqual(len(snap["scenes"]), 2)
        self.assertEqual(snap["visual"]["expectedFrames"], 4)
        self.assertEqual(snap["visual"]["foundFrames"], 4)
        self.assertTrue(snap["visual"]["available"])
        self.assertEqual(snap["visual"]["status"], "ready")
        self.assertTrue(snap["visual"]["sheet"]["exists"])
        for i, scene in enumerate(snap["scenes"]):
            m = self.fx.marks["marks"][i]
            self.assertEqual(scene["id"], m["id"])
            self.assertEqual(scene["timecode"], "00:00:%02d.000" % int(scene["start"]))
            self.assertEqual(len(scene["marks"]), 2)
            for mark, kind in zip(scene["marks"], ("enter", "settle")):
                self.assertEqual(mark["kind"], kind)
                self.assertEqual(mark["frame"], m[kind])
                self.assertAlmostEqual(mark["sec"], m[kind + "_s"], places=3)
                self.assertEqual(mark["timecode"], EP.timecode(m[kind + "_s"]))
                self.assertTrue(mark["exists"])
                self.assertTrue(os.path.isfile(os.path.join(self.tmp, mark["path"])),
                                "引用路径必须真实存在：%s" % mark["path"])
            self.assertEqual(len(scene["frames"]), 2)

        codes = {r["code"]: r for r in snap["evidence"]}
        self.assertEqual(codes["GATE_FAIL:G9"]["level"], "error")
        self.assertEqual(codes["GATE_SKIPPED:G13"]["level"], "skipped")
        self.assertEqual(codes["deep.error"]["scene"], "s1")
        self.assertAlmostEqual(codes["deep.error"]["at"], 2.0, places=3)
        self.assertEqual(codes["deep.warning"]["scene"], "s2")
        self.assertEqual(codes["text_layout.error"]["scene"], "s2")
        self.assertAlmostEqual(codes["text_layout.error"]["at"], 4.2, places=3)
        self.assertEqual(codes["text_layout.warning"]["scene"], "s1")
        self.assertEqual(codes["precheck.warning"]["level"], "warning")
        self.assertEqual(codes["qc.bypassed"]["level"], "warning")
        # gates.json 可读时不从 QC 报告重复摘门禁
        self.assertNotIn("QC_GATE_FAIL:G9", codes)
        # every evidence row carries a source + is bounded
        for row in snap["evidence"]:
            self.assertTrue(row["source"])
            self.assertLessEqual(len(row["message"]), EP.MAX_MSG + 4)
            self.assertIn("id", row)

        # ---- scene / time slices ----
        q = EP.query(work=self.fx.work, scene="s2")
        self.assertTrue(q["ok"])
        self.assertEqual(q["state"], "ready")
        self.assertEqual([s["id"] for s in q["scenes"]], ["s2"])
        self.assertEqual(q["query"]["sceneId"], "s2")
        c2 = {r["code"] for r in q["evidence"]}
        self.assertIn("text_layout.error", c2)
        self.assertIn("GATE_FAIL:G9", c2, "无场景标注的全局条目应保留在切片中")
        self.assertNotIn("deep.error", c2, "s1 专有条目不应出现在 s2 切片")
        self.assertTrue(all(r["scene"] in (None, "s2") for r in q["evidence"]))

        q = EP.query(work=self.fx.work, at=2.0)
        self.assertEqual(q["query"]["sceneId"], "s1")
        self.assertEqual(q["query"]["atTimecode"], "00:00:02.000")
        c1 = {r["code"] for r in q["evidence"]}
        self.assertIn("deep.error", c1)
        self.assertNotIn("text_layout.error", c1)

        q = EP.query(work=self.fx.work, at=4.0)
        self.assertEqual(q["query"]["sceneId"], "s2", "边界 4.0s 属于 s2")
        q = EP.query(work=self.fx.work, at=8.0)
        self.assertEqual(q["query"]["sceneId"], "s2", "片尾整点归最后一段")
        q = EP.query(work=self.fx.work, at=8.5)
        self.assertFalse(q["ok"])
        self.assertEqual(q.get("error"), "QUERY_TIME_OUT_OF_RANGE")
        self.assertFalse(q["query"]["matched"])
        q = EP.query(work=self.fx.work, scene="nope")
        self.assertFalse(q["ok"])
        self.assertEqual(q.get("error"), "QUERY_SCENE_NOT_FOUND")
        q = EP.query(work=self.fx.work, scene="s2", at=1.0)
        self.assertFalse(q["ok"])
        self.assertEqual(q.get("error"), "QUERY_TIME_NOT_IN_SCENE")

    def test_02_stale_fingerprint_on_source_frame_and_mp4_change(self):
        EP.build(work=self.fx.work)
        # 1) source JSON changes
        self.fx.write_deep(warnings=["新出现的静止段 6.00–7.00s"])
        q = EP.query(work=self.fx.work)
        self.assertFalse(q["ok"])
        self.assertTrue(q["stale"])
        self.assertEqual(q["state"], "stale")
        self.assertIn("deep", q["changedSources"])
        self.assertIn("build", q["hint"])
        # rebuild -> fresh again
        self.assertTrue(EP.build(work=self.fx.work)["ok"])
        self.assertEqual(EP.query(work=self.fx.work)["state"], "ready")
        # 2) a review frame disappears after build
        victim = self.fx.frame_paths[0]
        os.remove(victim)
        q = EP.query(work=self.fx.work)
        self.assertFalse(q["ok"])
        self.assertEqual(q["state"], "stale")
        self.assertTrue(any(c.startswith("frame:") for c in q["changedSources"]), q["changedSources"])
        r = EP.build(work=self.fx.work)
        self.assertEqual(r["state"], "partial", "缺一张验收帧不再 ready")
        self.assertTrue(r["ok"])
        self.assertEqual(r["visual"]["foundFrames"], 3)
        self.assertIn("VISUAL_FRAMES_MISSING", {e["code"] for e in r["evidence"]})
        # 3) EVIDENCE.json tampering is detected even when all sources are unchanged
        p = os.path.join(self.fx.review, "EVIDENCE.json")
        doc = _rj(p)
        doc["evidence"].append({"id": "EV-9999", "source": "x", "level": "error", "code": "FAKE",
                                "message": "injected", "scene": None, "at": None, "timecode": None})
        _wj(p, doc)
        q = EP.query(work=self.fx.work)
        self.assertFalse(q["ok"])
        self.assertEqual(q["state"], "invalid")
        # rebuild restores a valid snapshot, then mp4 changes without _source.json update -> stale binding
        self.assertEqual(EP.build(work=self.fx.work)["state"], "partial")
        _wb(self.fx.mp4, b"NEW-MP4-PAYLOAD-REALLY-DIFFERENT" * 9)
        q = EP.query(work=self.fx.work)
        self.assertFalse(q["ok"])
        self.assertEqual(q["state"], "stale")
        self.assertIn("mp4", q["changedSources"])
        self.assertTrue(q["staleHints"])
        r = EP.build(work=self.fx.work)
        self.assertFalse(r["ok"], "成片已变时 build 也不能宣告可用")
        self.assertTrue(r["stale"])

    def test_03_extraction_failures_are_isolated_and_visible(self):
        with open(os.path.join(self.fx.work, "qa", "deep.json"), "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        r = EP.build(work=self.fx.work)
        self.assertEqual(r["state"], "partial")
        self.assertTrue(r["ok"])
        self.assertFalse(r["stale"])
        ex = dict((e["id"], e["status"]) for e in r["extractors"])
        self.assertEqual(ex["deep"], "failed")
        self.assertEqual(ex["gates"], "ok")
        codes = {e["code"] for e in r["evidence"]}
        self.assertIn("EXTRACTION_FAILED:deep", codes)
        self.assertIn("GATE_FAIL:G9", codes, "一个源坏了不应丢别的源")
        self.assertNotIn("deep", r["truncated"]["dropped"], "未超限的源不该出现在 dropped 计数里")
        self.assertFalse(r["truncated"]["evidence"], "正常证据量不应被标成截断")
        # structurally wrong deep / text_layout
        _wj(os.path.join(self.fx.work, "qa", "deep.json"), {"errors": "not-a-list", "warnings": []})
        _wj(os.path.join(self.fx.work, "qa", "text_layout.json"), ["not", "an", "object"])
        r = EP.build(work=self.fx.work)
        ex = dict((e["id"], e["status"]) for e in r["extractors"])
        self.assertEqual(ex["deep"], "failed")
        self.assertEqual(ex["text_layout"], "failed")
        self.assertEqual(r["state"], "partial")
        self.assertEqual(r["visual"]["foundFrames"], 4, "坏源不影响帧映射")
        # gates broken -> QC report becomes fallback for gate rows (marked source=qc_report)
        _wj(os.path.join(self.fx.work, "gates.json"), {"items": "broken"})
        r = EP.build(work=self.fx.work)
        ex = dict((e["id"], e["status"]) for e in r["extractors"])
        self.assertEqual(ex["gates"], "failed")
        codes = {e["code"] for e in r["evidence"]}
        self.assertIn("EXTRACTION_FAILED:gates", codes)
        self.assertIn("QC_GATE_FAIL:G9", codes)
        self.assertIn("QC_GATE_SKIPPED:G14", codes)
        # timeline broken -> no scene claims, no crash, still bounded
        with open(os.path.join(self.fx.work, "timeline.json"), "w", encoding="utf-8") as fh:
            fh.write("{broken")
        r = EP.build(work=self.fx.work)
        ex = dict((e["id"], e["status"]) for e in r["extractors"])
        self.assertEqual(ex["timeline"], "failed")
        self.assertEqual(r["scenes"], [])
        self.assertEqual(r["state"], "partial")
        self.assertIn("EXTRACTION_FAILED:timeline", {e["code"] for e in r["evidence"]})

    def test_04_missing_visual_evidence_is_not_fabricated(self):
        shutil.rmtree(os.path.join(self.fx.review, "frames"))
        os.remove(os.path.join(self.fx.review, "_sheet.png"))
        r = EP.build(work=self.fx.work)
        self.assertEqual(r["state"], "partial")
        self.assertEqual(r["visual"]["available"], False)
        self.assertEqual(r["visual"]["status"], "missing")
        self.assertEqual(r["visual"]["foundFrames"], 0)
        self.assertEqual(r["visual"]["expectedFrames"], 4)
        self.assertEqual(r["visual"]["sheet"], {"path": None, "exists": False})
        for scene in r["scenes"]:
            for mark in scene["marks"]:
                self.assertIsNone(mark["path"], "缺图不能编造路径")
                self.assertFalse(mark["exists"])
            self.assertEqual(scene["frames"], [])
        codes = {e["code"] for e in r["evidence"]}
        self.assertIn("VISUAL_EVIDENCE_UNAVAILABLE", codes)
        self.assertIn("VISUAL_FRAMES_MISSING", codes)
        self.assertIn("VISUAL_SHEET_MISSING", codes)
        self.assertFalse(any(s.get("present") for s in r["sources"] if s["id"].startswith("frame:") or s["id"] == "sheet"),
                         "清点里只能有无图的缺失记录，不能有伪造的 present 源")

    def test_05_empty_project_missing_and_bounded_output(self):
        empty_root = tempfile.mkdtemp(prefix="vs-empty-")
        try:
            work = os.path.join(empty_root, "work")
            q = EP.query(work=work)
            self.assertFalse(q["ok"])
            self.assertEqual(q["state"], "missing")
            self.assertEqual(q["scenes"], [])
            r = EP.build(work=work)
            self.assertEqual(r["state"], "empty")
            self.assertFalse(r["ok"])
            self.assertEqual(r["scenes"], [])
            self.assertFalse(os.path.exists(os.path.join(work, "review", "frames")), "不得凭空建帧目录")
            self.assertTrue(all(e["level"] == "skipped" for e in r["evidence"]))
            self.assertIn("VISUAL_EVIDENCE_UNAVAILABLE", {e["code"] for e in r["evidence"]})
            self.assertEqual(r["counts"]["error"], 0)
            self.assertFalse(r["truncated"]["evidence"], "空工程没有丢证据，不应标记截断")
            self.assertEqual(r["truncated"]["dropped"], {}, "空工程的 dropped 必须为 0")
        finally:
            shutil.rmtree(empty_root, ignore_errors=True)

        # bounded: 500 huge warnings from deep must not blow up EVIDENCE.json / summary
        self.fx.write_deep(errors=["坏 t=%.2fs " % (i * 0.01) + "长" * 900 for i in range(80)],
                           warnings=["警 t=%.2fs " % (i * 0.01) + "长" * 900 for i in range(500)])
        r = EP.build(work=self.fx.work)
        self.assertLessEqual(len(r["evidence"]), EP.MAX_EVIDENCE)
        self.assertTrue(r["truncated"]["evidence"])
        self.assertGreater(r["truncated"]["dropped"].get("deep", 0), 100)
        for row in r["evidence"]:
            self.assertLessEqual(len(row["message"]), EP.MAX_MSG + 4)
        with open(os.path.join(self.fx.review, "EVIDENCE.md"), encoding="utf-8") as fh:
            md = fh.read()
        self.assertLess(len(md), 20000)
        self.assertIn("EVIDENCE.json", md)

    def test_07_truncation_counts_only_dropped_rows(self):
        """正常工程（未超 MAX_PER_SOURCE_LEVEL）不得被标成截断；超限时 dropped 只计拒绝行。"""
        # 5 条 warning，远小于每源上限：应全部收下，dropped 为空
        self.fx.write_deep(warnings=["低量警告 %d t=%.2fs" % (i, i * 0.1) for i in range(5)])
        r = EP.build(work=self.fx.work)
        self.assertFalse(r["truncated"]["evidence"], "5 条 warning 不该触发截断标记")
        self.assertEqual(r["truncated"]["dropped"], {}, "未丢弃任何行时 dropped 应为空")
        self.assertNotIn("部分明细已截断", r["message"], "正常证据包的摘要不应声称截断")
        self.assertEqual(r["counts"]["warning"], 8, "fixture 自带 3 条 warning + 本轮 5 条应全部保留")
        # 超限 1 条：恰好只丢 1 条，而不是把接受的行也计进 dropped
        n = EP.MAX_PER_SOURCE_LEVEL + 1
        self.fx.write_deep(warnings=["超限警告 %d t=%.2fs" % (i, i * 0.01) for i in range(n)])
        r = EP.build(work=self.fx.work)
        self.assertTrue(r["truncated"]["evidence"])
        self.assertEqual(r["truncated"]["dropped"].get("deep"), 1,
                         "超限 1 条时 dropped 应恰为 1（实际 %r）" % (r["truncated"]["dropped"],))
        self.assertEqual(r["truncated"]["dropped"]["deep"], n - EP.MAX_PER_SOURCE_LEVEL)
        self.assertIn("部分明细已截断", r["message"])

    def test_06_cli_json_and_exit_codes(self):
        rc, out = _silent(EP.main, ["query", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out)["state"], "missing")
        rc, out = _silent(EP.main, ["build", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["state"], "ready")
        self.assertEqual(payload["written"]["json"], "work/review/EVIDENCE.json")
        rc, out = _silent(EP.main, ["query", "--work", self.fx.work, "--scene", "s1", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["query"]["sceneId"], "s1")
        rc, out = _silent(EP.main, ["query", "--work", self.fx.work, "--at", "abc", "--json"])
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(out).get("error"), "INVALID_ARGUMENT")
        rc, out = _silent(EP.main, ["query", "--work", self.fx.work, "--at", "99", "--json"])
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out).get("error"), "QUERY_TIME_OUT_OF_RANGE")
        rc, out = _silent(EP.main, ["query", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out)["ok"])


# ================================================================ reviewloop
class ReviewLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="vs-reviewloop-")
        self.fx = Fixture(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _new_fixture(self):
        d = tempfile.mkdtemp(prefix="vs-reviewloop-extra-")
        self.addCleanup(shutil.rmtree, d, True)
        return Fixture(d)

    def test_01_prepare_score_pass_archive_and_new_round(self):
        r = self.fx.prepare()
        self.assertTrue(r["ok"])
        self.assertTrue(r["created"])
        self.assertEqual(r["round"], 1)
        self.assertEqual(len(r["binding"]["bundleSha256"]), 64)
        self.assertEqual(r["receipt"], "work/review/REVIEW.json")
        self.assertTrue(os.path.isfile(os.path.join(self.fx.review, "EVIDENCE.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.fx.review, "EVIDENCE.md")))
        tv = _rj(os.path.join(self.fx.review, "REVIEW.json"))
        self.assertEqual(set(tv["dimensions"]), set(RS.DIMENSION_IDS))
        self.assertTrue(all(v == {"score": None, "evidence": ""} for v in tv["dimensions"].values()))
        self.assertIsNone(tv["claimed"])
        self.assertEqual(tv["issues"], [])
        self.assertEqual(tv["loop"]["round"], 1)
        raw = RS.evaluate(tv)
        self.assertFalse(raw["passed"])
        self.assertTrue(any("UNSCORED" in c or "NO_SCORED_DIMENSIONS" in c for c in raw["errors"]))

        # second prepare while fresh & unscored keeps reviewer progress byte-for-byte
        st = self.fx.status()
        self.assertEqual(st["state"], "template")
        self.assertTrue(st["review"]["template"])
        self.assertTrue(st["binding"]["matches"])
        self.assertTrue(st["ok"])
        self.assertEqual(st["next"]["step"], "review")
        before = _read_bytes(os.path.join(self.fx.review, "REVIEW.json"))
        again = self.fx.prepare()
        self.assertFalse(again["created"])
        self.assertTrue(again["kept"])
        self.assertEqual(again["round"], 1)
        self.assertEqual(_read_bytes(os.path.join(self.fx.review, "REVIEW.json")), before)

        self.fx.submit()
        res = self.fx.score()
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["passed"])
        self.assertTrue(res["delivery_allowed"])
        self.assertEqual(res["weighted_score"], 90.0)
        self.assertEqual(res["round"], 1)
        self.assertEqual(res["codes"], [])
        self.assertTrue(res["ledger"]["written"])
        self.assertEqual(res["score"]["passed"], True)
        self.assertEqual(_rj(self.fx.ledger_path()), {"version": 1, "issues": []})
        self.assertEqual(_rj(self.fx.score_path())["passed"], True)
        rdir = os.path.join(self.fx.review, "history", "round-0001")
        for name in ("REVIEW.json", "SCORE.json", "META.json", "LEDGER.json"):
            self.assertTrue(os.path.isfile(os.path.join(rdir, name)), name)
        st = self.fx.status()
        self.assertEqual(st["state"], "scored-pass")
        self.assertTrue(st["review"]["passed"])
        self.assertEqual(st["review"]["weightedScore"], 90.0)
        self.assertEqual(st["round"], 1)
        self.assertTrue(st["ok"])
        self.assertEqual(st["next"]["step"], "signoff")
        hist = self.fx.history()
        self.assertEqual(len(hist["rounds"]), 1)
        self.assertEqual(hist["rounds"][0]["passed"], True)

        # prepare after scoring starts a new round, archiving old receipt & score
        r2 = self.fx.prepare()
        self.assertTrue(r2["created"])
        self.assertEqual(r2["round"], 2)
        self.assertNotEqual(r2["receiptId"], r["receiptId"])
        self.assertTrue(r2["superseded"])
        self.assertFalse(os.path.exists(os.path.join(self.fx.review, "SCORE.json")))
        sup = os.path.join(self.tmp, r2["superseded"])
        self.assertTrue(os.path.isfile(os.path.join(sup, "REVIEW.json")))
        self.assertTrue(os.path.isfile(os.path.join(sup, "SCORE.json")))
        self.assertEqual(self.fx.status()["state"], "template")
        self.assertEqual(self.fx.status()["round"], 2)

    def test_02_tampered_claimed_is_rejected_and_ledger_not_written(self):
        self.fx.prepare()
        dims = dict((d, {"score": 70, "evidence": GOOD_EVIDENCE}) for d in RS.DIMENSION_IDS)
        self.fx.submit(dims=dims, claimed={"weighted_score": 95.0, "passed": True,
                                          "blocking_issue_count": 0, "delivery_allowed": True})
        res = self.fx.score()
        self.assertFalse(res["passed"])
        self.assertFalse(res["ok"])
        self.assertFalse(res["ledger"]["written"])
        self.assertIn("REVIEW_SCORE_MISMATCH", res["score"]["mismatches"])
        self.assertIn("REVIEW_DECISION_MISMATCH", res["score"]["mismatches"])
        self.assertFalse(os.path.exists(self.fx.ledger_path()), "不可信回执不得创建台账")
        self.assertTrue(os.path.isfile(os.path.join(self.fx.review, "history", "round-0001", "SCORE.json")))
        self.assertEqual(self.fx.status()["state"], "scored-fail")

        # honest low score: reviewscore itself fails the verdict, receipt is still valid (ok True)
        self.fx.prepare()
        self.fx.submit(dims=dims)
        res = self.fx.score()
        self.assertFalse(res["passed"])
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["weighted_score"], 70.0)
        self.assertEqual(res["codes"], [])

        # claimed.passed=True forged against a low score -> mismatch, rejected
        self.fx.prepare()
        self.fx.submit(dims=dims, claimed={"weighted_score": 70.0, "passed": True,
                                          "blocking_issue_count": 0, "delivery_allowed": True})
        res = self.fx.score()
        self.assertFalse(res["passed"])
        self.assertFalse(res["ok"])
        self.assertIn("REVIEW_DECISION_MISMATCH", res["score"]["mismatches"])

    def test_03_missing_evidence_and_incomplete_frames(self):
        self.fx.prepare()
        dims = dict((d, dict(v)) for d, v in ALL90.items())
        dims["visual"] = {"score": 88, "evidence": "   "}
        self.fx.submit(dims=dims)
        res = self.fx.score()
        self.assertFalse(res["passed"])
        self.assertFalse(res["ok"])
        self.assertIn("MISSING_EVIDENCE:visual", res["score"]["errors"])
        self.assertFalse(res["ledger"]["written"])
        self.assertFalse(os.path.exists(self.fx.ledger_path()))

        # frame removed after issue -> binding stale + frame incomplete, no ledger write
        self.fx.prepare()
        self.fx.submit()
        os.remove(self.fx.frame_paths[-1])
        res = self.fx.score()
        self.assertFalse(res["passed"])
        self.assertTrue(res["stale"])
        self.assertIn("RECEIPT_STALE", res["codes"])
        self.assertIn("REVIEW_FRAMES_INCOMPLETE", res["codes"])
        self.assertFalse(res["ledger"]["written"])
        self.assertFalse(os.path.exists(self.fx.ledger_path()))

        # packet claims 4 frames but only 3 exist already at prepare -> no stale, still blocked
        fx = self._new_fixture()
        os.remove(fx.frame_paths[-1])
        r = fx.prepare()
        self.assertEqual(r["visual"]["foundFrames"], 3)
        self.assertEqual(r["visual"]["expectedFrames"], 4)
        fx.submit()
        res = fx.score()
        self.assertFalse(res["passed"])
        self.assertFalse(res["ok"])
        self.assertIn("REVIEW_FRAMES_INCOMPLETE", res["codes"])
        self.assertNotIn("RECEIPT_STALE", res["codes"])
        self.assertFalse(res["ledger"]["written"])
        self.assertFalse(os.path.exists(fx.ledger_path()))

    def test_04_no_visual_evidence_cannot_be_verified(self):
        shutil.rmtree(os.path.join(self.fx.review, "frames"))
        os.remove(os.path.join(self.fx.review, "_sheet.png"))
        r = self.fx.prepare()
        self.assertFalse(r["visual"]["available"])
        dims = dict((d, {"score": 85, "evidence": "根据导演口述，画面应该没问题"}) for d in RS.DIMENSION_IDS)
        self.fx.submit(dims=dims)
        res = self.fx.score()
        self.assertTrue(res["score"]["passed"], "前提：单看 reviewscore 这份回执会通过")
        self.assertTrue(res["score"]["ok"])
        self.assertFalse(res["passed"], "闭环必须拒绝无视觉证据的视觉打分")
        self.assertFalse(res["ok"])
        self.assertIn("VISUAL_EVIDENCE_UNAVAILABLE", res["codes"])
        self.assertIn("VISUAL_CLAIM_WITHOUT_EVIDENCE", res["codes"])
        self.assertIn("REVIEW_FRAMES_INCOMPLETE", res["codes"])
        self.assertFalse(res["ledger"]["written"])
        self.assertFalse(os.path.exists(self.fx.ledger_path()))

        # reviewer honestly leaves visual null -> reviewscore core-dimension rule fails, no bypass
        self.fx.prepare()
        dims2 = dict((d, dict(v)) for d, v in ALL90.items())
        dims2["visual"] = {"score": None, "evidence": "缺验收帧，无法验证"}
        self.fx.submit(dims=dims2)
        res = self.fx.score()
        self.assertFalse(res["passed"])
        self.assertFalse(res["score"]["passed"])
        self.assertIn("REVIEW_CORE_DIMENSION_UNSCORED", res["score"]["errors"])
        self.assertIn("VISUAL_EVIDENCE_UNAVAILABLE", res["codes"])
        self.assertNotIn("VISUAL_CLAIM_WITHOUT_EVIDENCE", res["codes"])

    def test_05_cross_round_carry_forward_lifecycle(self):
        issues_r1 = [{"id": "C1", "severity": "CRITICAL", "status": "OPEN", "dimension": "visual",
                      "evidence": "work/review/frames/00_s1_settle_03.77s.png 压盖"}]
        self.fx.prepare()
        self.fx.submit(issues=issues_r1)
        r1 = self.fx.score()
        self.assertFalse(r1["passed"])
        self.assertTrue(r1["ok"], r1)
        self.assertTrue(r1["ledger"]["written"])
        led = _rj(self.fx.ledger_path())
        c1 = led["issues"][0]
        self.assertEqual((c1["id"], c1["severity"], c1["status"], c1["owner_stage"]),
                         ("C1", "CRITICAL", "OPEN", "visual"))
        self.assertEqual((c1["opened_round"], c1["last_seen_round"]), (1, 1))

        # round 2: template carries the open item; reviewer omits it -> violation, no write
        r2t = self.fx.prepare()
        self.assertEqual(r2t["carriedForward"], ["C1"])
        tv = _rj(os.path.join(self.fx.review, "REVIEW.json"))
        self.assertEqual([i["id"] for i in tv["issues"]], ["C1"])
        self.assertTrue(tv["issues"][0]["carried"])
        led_before = _read_bytes(self.fx.ledger_path())
        self.fx.submit(issues=[])
        r2 = self.fx.score()
        self.assertFalse(r2["passed"])
        self.assertFalse(r2["ok"])
        self.assertIn("UNRESOLVED_ISSUE_OMITTED:C1", r2["ledger"]["violations"])
        self.assertFalse(r2["ledger"]["written"])
        self.assertEqual(_read_bytes(self.fx.ledger_path()), led_before, "违规不得写回台账")
        self.assertEqual(_rj(self.fx.ledger_path())["issues"][0]["last_seen_round"], 1)

        # round 3: still carried; RESOLVED with new fix_revision succeeds in ledger but stays blocking
        r3t = self.fx.prepare()
        self.assertEqual(r3t["carriedForward"], ["C1"])
        self.fx.submit(issues=[{"id": "C1", "severity": "CRITICAL", "status": "RESOLVED",
                                "dimension": "visual", "evidence": "已改 scenes.py 并重渲", "fix_revision": "r2"}])
        r3 = self.fx.score()
        self.assertFalse(r3["passed"], "RESOLVED 未 VERIFIED 仍阻断（reviewscore 口径）")
        self.assertTrue(r3["ok"], r3)
        self.assertTrue(r3["ledger"]["written"])
        c1 = _rj(self.fx.ledger_path())["issues"][0]
        self.assertEqual((c1["status"], c1["revision"], c1["last_seen_round"]), ("RESOLVED", "r2", 3))

        # round 4: template carries RESOLVED + fix_revision; VERIFIED without revision evidence -> violation
        self.fx.prepare()
        tv = _rj(os.path.join(self.fx.review, "REVIEW.json"))
        self.assertEqual(tv["issues"][0]["status"], "RESOLVED")
        self.assertEqual(tv["issues"][0]["fix_revision"], "r2")
        self.fx.submit(issues=[{"id": "C1", "severity": "CRITICAL", "status": "VERIFIED",
                                "dimension": "visual", "evidence": "复查帧已修好"}])
        r4 = self.fx.score()
        self.assertFalse(r4["passed"])
        self.assertIn("VERIFY_BEFORE_FIX:C1", r4["ledger"]["violations"])
        self.assertFalse(r4["ledger"]["written"])
        self.assertEqual(_rj(self.fx.ledger_path())["issues"][0]["status"], "RESOLVED")

        # round 5: verify with same revision via --revisions owner_stage -> VERIFIED, no open blockers, pass
        self.fx.prepare()
        self.fx.submit(issues=[{"id": "C1", "severity": "CRITICAL", "status": "VERIFIED",
                                "dimension": "visual", "evidence": "复查同版帧已无压盖"}])
        r5 = self.fx.score(revisions={"visual": "r2"})
        self.assertTrue(r5["passed"], r5)
        self.assertTrue(r5["ok"], r5)
        self.assertTrue(r5["ledger"]["written"])
        self.assertEqual(r5["ledger"]["openBlocking"], [])
        c1 = _rj(self.fx.ledger_path())["issues"][0]
        self.assertEqual((c1["status"], c1["revision"], c1["last_seen_round"]), ("VERIFIED", "r2", 5))
        self.assertEqual(r5["blocking"], [])
        self.assertEqual(self.fx.status()["state"], "scored-pass")
        self.assertEqual(len(self.fx.history()["rounds"]), 5)
        self.assertEqual(self.fx.status()["ledger"]["openBlocking"], 0)

    def test_06b_revision_rebase_requires_explicit_current_stage_revision(self):
        """RESOLVED 的 revision 可在调用方显式给当前 owner 版本时刷新，避免旧指纹锁死；
        没有当前版本证据时仍拒绝 VERIFIED。"""
        prev = {"version": 1, "issues": [{"id": "C1", "severity": "MAJOR", "status": "RESOLVED",
                                           "owner_stage": "visual", "revision": "r2", "opened_round": 1,
                                           "last_seen_round": 3, "evidence": "修复成立", "closed_by": ""}]}
        same = RL.apply_review_to_ledger(prev, [{"id": "C1", "severity": "MAJOR", "status": "RESOLVED",
                                                    "dimension": "visual", "evidence": "同版复验仍成立",
                                                    "fix_revision": "r2"}], 4, {})
        self.assertTrue(same["ok"], same)
        self.assertEqual(same["ledger"]["issues"][0]["revision"], "r2")
        rebased = RL.apply_review_to_ledger(prev, [{"id": "C1", "severity": "MAJOR", "status": "RESOLVED",
                                                        "dimension": "visual", "evidence": "当前版本复验仍成立"}], 4,
                                                {"visual": "r3"})
        self.assertTrue(rebased["ok"], rebased)
        row = rebased["ledger"]["issues"][0]
        self.assertEqual((row["status"], row["revision"], row["rebased_from"]), ("RESOLVED", "r3", "r2"))
        # 审计字段必须经 save/load 往返保留（否则 _coerce_ledger 会把 rebased_from 洗掉）
        import tempfile as _tempfile
        with _tempfile.TemporaryDirectory() as _td:
            _lp = os.path.join(_td, "issues.json")
            RL.IL.save(_lp, rebased["ledger"])
            back = RL.IL.load(_lp)["issues"][0]
            self.assertEqual((back["revision"], back["rebased_from"]), ("r3", "r2"))
        v_old = RL.apply_review_to_ledger(prev, [{"id": "C1", "severity": "MAJOR", "status": "VERIFIED",
                                                     "dimension": "visual", "evidence": "已复核"}], 4, {})
        self.assertFalse(v_old["ok"])
        self.assertIn("VERIFY_BEFORE_FIX:C1", v_old["violations"])
        v_cur = RL.apply_review_to_ledger(prev, [{"id": "C1", "severity": "MAJOR", "status": "VERIFIED",
                                                     "dimension": "visual", "evidence": "当前 r3 复核通过"}], 4,
                                                 {"visual": "r3"})
        self.assertTrue(v_cur["ok"], v_cur)
        row = v_cur["ledger"]["issues"][0]
        self.assertEqual((row["status"], row["revision"]), ("VERIFIED", "r3"))
    def test_06_ledger_adapter_requires_owner_status_revision_evidence(self):
        prev = {"version": 1, "issues": [{"id": "C1", "severity": "CRITICAL", "status": "OPEN",
                                          "owner_stage": "visual", "revision": None, "opened_round": 1,
                                          "last_seen_round": 1, "evidence": "旧证据", "closed_by": ""}]}

        def viol(issues, revisions=None):
            return RL.apply_review_to_ledger(prev, issues, 2, revisions or {})

        a = viol([{"id": "X1", "severity": "MAJOR", "status": "OPEN", "dimension": "unknown-dim", "evidence": "e"}])
        self.assertIn("NEW_ISSUE_INCOMPLETE:X1", a["violations"])
        b = viol([{"id": "X2", "severity": "MAJOR", "status": "RESOLVED", "dimension": "audio", "evidence": "修了"}])
        self.assertIn("ISSUE_REPAIR_ARTIFACT_REQUIRED:X2", b["violations"])
        c = viol([{"id": "X3", "severity": "MAJOR", "status": "VERIFIED", "dimension": "story", "evidence": "自验"}])
        self.assertIn("VERIFY_BEFORE_FIX:X3", c["violations"])
        d = viol([{"id": "C1", "severity": "CRITICAL", "status": "OPEN", "owner_stage": "audio", "evidence": "e"}])
        self.assertIn("OWNER_CHANGED:C1", d["violations"])
        e = viol([{"id": "C1", "severity": "MINOR", "status": "OPEN", "evidence": "降级"}])
        self.assertIn("SEVERITY_DOWNGRADE:C1", e["violations"])
        # explicit owner + stage revision for a resolved new issue is complete
        f = viol([{"id": "C1", "severity": "CRITICAL", "status": "OPEN", "evidence": "仍在"},
                  {"id": "X4", "severity": "MAJOR", "status": "RESOLVED", "owner_stage": "audio",
                   "evidence": "已修"}], {"audio": "a2"})
        self.assertTrue(f["ok"], f)
        row = [r for r in f["ledger"]["issues"] if r["id"] == "X4"][0]
        self.assertEqual((row["owner_stage"], row["revision"], row["opened_round"]), ("audio", "a2", 2))
        # mapping: dimension -> default owner for new issue; fix_revision -> revision
        cur = RL.review_issues_to_current(
            [{"id": "N1", "severity": "MAJOR", "status": "RESOLVED", "dimension": "audio", "fix_revision": "r9",
              "evidence": "e"}], prev)
        self.assertEqual(cur[0]["owner_stage"], "audio")
        self.assertEqual(cur[0]["revision"], "r9")
        # duplicate / anonymous ids are input errors, never written
        with self.assertRaises(ValueError):
            RL.review_issues_to_current([{"id": "D", "severity": "MINOR", "status": "OPEN"},
                                         {"id": "D", "severity": "MINOR", "status": "OPEN"}])
        with self.assertRaises(ValueError):
            RL.review_issues_to_current([{"severity": "MINOR", "status": "OPEN"}])
        self.assertFalse(os.path.exists(self.fx.ledger_path()), "纯函数适配器不得写盘")

    def test_07_stale_fingerprint_and_tampered_or_missing_binding(self):
        self.fx.prepare()
        self.fx.submit()
        _wb(self.fx.frame_paths[0], _read_bytes(self.fx.frame_paths[0]) + b"-tampered")
        res = self.fx.score()
        self.assertFalse(res["passed"])
        self.assertFalse(res["ok"])
        self.assertTrue(res["stale"])
        self.assertIn("RECEIPT_STALE", res["codes"])
        self.assertFalse(res["ledger"]["written"])
        self.assertFalse(os.path.exists(self.fx.ledger_path()))
        self.assertEqual(self.fx.status()["state"], "stale")
        # fresh prepare rebinds to the new material and a new round can pass
        r2 = self.fx.prepare()
        self.assertEqual(r2["round"], 2)
        self.assertTrue(r2["created"])
        self.fx.submit()
        ok2 = self.fx.score()
        self.assertTrue(ok2["passed"], ok2)
        self.assertEqual(ok2["round"], 2)

        # gates contentHash drift is caught even though bundle itself still matches
        fx = self._new_fixture()
        fx.prepare()
        fx.submit()
        fx.write_gates(content_hash="hash-b")
        res = fx.score()
        self.assertFalse(res["passed"])
        self.assertTrue(res["stale"])
        self.assertIn("CONTENT_HASH_MISMATCH", res["codes"])
        self.assertFalse(res["ledger"]["written"])
        self.assertFalse(os.path.exists(fx.ledger_path()))

        # tampered binding block inside REVIEW.json
        fx = self._new_fixture()
        fx.prepare()
        fx.submit(mutate=lambda rev: rev["loop"].__setitem__("bundleSha256", "0" * 64))
        res = fx.score()
        self.assertFalse(res["passed"])
        self.assertIn("RECEIPT_BINDING_MISMATCH", res["codes"])
        self.assertFalse(res["ledger"]["written"])
        # tampered contentHash in binding block
        fx = self._new_fixture()
        fx.prepare()
        fx.submit(mutate=lambda rev: rev["loop"]["binding"].__setitem__("contentHash", "ffff"))
        res = fx.score()
        self.assertFalse(res["passed"])
        self.assertIn("RECEIPT_CONTENT_HASH_MISMATCH", res["codes"])
        # receiptId not issued -> rejected
        fx = self._new_fixture()
        fx.prepare()
        fx.submit(mutate=lambda rev: rev["loop"].__setitem__("receiptId", "forged"))
        res = fx.score()
        self.assertFalse(res["passed"])
        self.assertEqual(res["codes"], ["RECEIPT_NOT_ISSUED"])
        # legacy receipt without loop binding -> rejected, no ledger write
        fx = self._new_fixture()
        fx.prepare()
        fx.submit(mutate=lambda rev: rev.pop("loop"))
        res = fx.score()
        self.assertFalse(res["passed"])
        self.assertIn("RECEIPT_BINDING_MISSING", res["codes"])
        self.assertTrue(res["stale"])
        self.assertFalse(res["ledger"]["written"])
        self.assertFalse(os.path.exists(fx.ledger_path()))
        self.assertEqual(fx.status()["state"], "stale")

    def test_08_idempotent_replay_and_post_score_edit_rejected(self):
        self.fx.prepare()
        self.fx.submit(issues=[{"id": "M1", "severity": "MAJOR", "status": "OPEN", "dimension": "audio",
                                "evidence": "旁白被音乐盖住 @ 3.2s"}])
        r1 = self.fx.score()
        self.assertFalse(r1["passed"])
        self.assertTrue(r1["ok"])
        self.assertTrue(r1["ledger"]["written"])
        led_bytes = _read_bytes(self.fx.ledger_path())
        _read_bytes(os.path.join(self.fx.review, "LOOP.json"))
        sc_bytes = _read_bytes(self.fx.score_path())
        r2 = self.fx.score()
        self.assertTrue(r2["replay"])
        self.assertEqual(r2["passed"], r1["passed"])
        self.assertEqual(_read_bytes(self.fx.ledger_path()), led_bytes, "重放不得改台账")
        self.assertEqual(_read_bytes(self.fx.score_path()), sc_bytes)
        loop = _rj(os.path.join(self.fx.review, "LOOP.json"))
        self.assertEqual(loop["lastRound"], 1)
        self.assertEqual(len(loop["history"]), 1)

        # edit same receiptId after scoring -> RECEIPT_ALREADY_SCORED, no new round, no ledger/state change
        self.fx.edit_receipt(lambda rev: rev["dimensions"].__setitem__(
            "audio", {"score": 95, "evidence": "复核修好了"}))
        r3 = self.fx.score()
        self.assertFalse(r3["passed"])
        self.assertIn("RECEIPT_ALREADY_SCORED", r3["codes"])
        self.assertTrue(r3["stale"])
        self.assertEqual(r3["round"], 1)
        self.assertEqual(_read_bytes(self.fx.ledger_path()), led_bytes)
        loop = _rj(os.path.join(self.fx.review, "LOOP.json"))
        self.assertEqual(len(loop["history"]), 1)
        self.assertEqual(loop["lastRound"], 1)
        st = self.fx.status()
        self.assertEqual(st["state"], "stale")
        self.assertIn("RECEIPT_ALREADY_SCORED", st["codes"])
        self.assertEqual(self.fx.prepare()["round"], 2)
        self.assertEqual(_read_bytes(self.fx.ledger_path()), led_bytes, "新模板不得改台账")

    def test_09_status_history_and_cli_exit_codes(self):
        st = self.fx.status()
        self.assertTrue(st["ok"], "status 读取成功即 ok=True")
        self.assertEqual(st["state"], "no-receipt")
        self.assertEqual(st["next"]["step"], "prepare")
        rc, out = _silent(RL.main, ["status", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["state"], "no-receipt")
        rc, out = _silent(RL.main, ["prepare", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertTrue(payload["created"])
        self.assertEqual(payload["round"], 1)
        rc, out = _silent(RL.main, ["status", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 0)
        st = json.loads(out)
        self.assertEqual(st["state"], "template")
        self.assertEqual(st["project"]["receipt"], "work/review/REVIEW.json")
        self.assertIn("binding", st)
        self.assertIn("next", st)

        # CLI score with tampered claim -> exit 1 and valid JSON
        dims = dict((d, {"score": 90, "evidence": GOOD_EVIDENCE}) for d in RS.DIMENSION_IDS)
        self.fx.submit(dims=dims, claimed={"weighted_score": 99.0, "passed": True,
                                          "blocking_issue_count": 0, "delivery_allowed": True})
        rc, out = _silent(RL.main, ["score", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 1)
        doc = json.loads(out)
        self.assertTrue(doc["round"] == 1 and doc["passed"] is False)
        self.assertFalse(doc["ledger"]["written"])
        rc, out = _silent(RL.main, ["status", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["state"], "scored-fail")
        rc, out = _silent(RL.main, ["history", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 0)
        hist = json.loads(out)
        self.assertEqual(len(hist["rounds"]), 1)
        self.assertFalse(hist["rounds"][0]["passed"])
        # replay same bytes -> exit 1 again, history unchanged
        rc, out = _silent(RL.main, ["score", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 1)
        self.assertTrue(json.loads(out)["replay"])
        self.assertEqual(len(self.fx.history()["rounds"]), 1)

        # passing receipt via CLI -> exit 0
        self.fx.prepare()
        self.fx.submit()
        rc, out = _silent(RL.main, ["score", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 0, out[:500])
        self.assertTrue(json.loads(out)["passed"])

        # invalid inputs -> exit 2 with JSON error; no files created in a bare workdir
        bare = os.path.join(self.tmp, "bare", "work")
        rc, out = _silent(RL.main, ["score", "--work", bare, "--json"])
        self.assertEqual(rc, 2)
        err = json.loads(out)
        self.assertFalse(err["ok"])
        self.assertEqual(err["state"], "invalid")
        rc, out = _silent(RL.main, ["status", "--work", os.path.join(self.tmp, "nope", "work"), "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["state"], "no-packet")

        # corrupt LOOP.json -> status fails closed (stale), score refuses as input error 2
        with open(os.path.join(self.fx.review, "LOOP.json"), "w", encoding="utf-8") as fh:
            fh.write("{broken")
        self.assertEqual(self.fx.status()["state"], "stale")
        self.assertIn("LOOP_STATE_INVALID", self.fx.status()["codes"])
        rc, out = _silent(RL.main, ["score", "--work", self.fx.work, "--json"])
        self.assertEqual(rc, 2)

    def test_10_defaults_resolve_relative_to_cwd(self):
        # work is given relative to cwd; default ledger path must follow it
        old = os.getcwd()
        try:
            os.chdir(self.tmp)
            r = RL.prepare(work="work")
            self.assertTrue(r["created"])
            self.assertTrue(os.path.isfile(os.path.join(self.tmp, "work", "review", "REVIEW.json")))
            fx = self.fx
            fx.submit()
            res = RL.score(work="work")
            self.assertTrue(res["passed"], res)
            self.assertTrue(os.path.isfile(os.path.join(self.tmp, "work", "issues.json")))
            st = RL.status(work="work")
            self.assertEqual(st["state"], "scored-pass")
            rc, out = _silent(EP.main, ["query", "--work", "work", "--scene", "s1", "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(out)["ok"])
        finally:
            os.chdir(old)

    def test_11_replay_uses_recorded_archive_with_suffix(self):
        """归档目录带 -xxxx 后缀时，同字节重放必须读 history.archive 指向的那份，
        而不是硬拼 round-%04d 读到旧文件或报归档丢失。"""
        self.fx.prepare()
        self.fx.submit()
        first = self.fx.score()
        self.assertTrue(first["passed"], first)
        hist_dir = os.path.join(self.fx.review, "history")
        suffixed = os.path.join(hist_dir, "round-0001-abcd")
        os.rename(os.path.join(hist_dir, "round-0001"), suffixed)
        # 在同一编号目录里放一份伪旧结果：读错目录就会返回它
        os.makedirs(os.path.join(hist_dir, "round-0001"))
        _wj(os.path.join(hist_dir, "round-0001", "SCORE.json"),
            {"passed": False, "stale": True, "codes": ["WRONG_ARCHIVE"], "weighted_score": 1.0})
        loop_path = os.path.join(self.fx.review, "LOOP.json")
        loop = _rj(loop_path)
        self.assertEqual(loop["history"][0]["archive"], "work/review/history/round-0001")
        loop["history"][0]["archive"] = "work/review/history/round-0001-abcd"
        _wj(loop_path, loop)
        replay = self.fx.score()
        self.assertTrue(replay.get("replay"), "应走幂等重放而不是重新评分")
        self.assertTrue(replay["passed"], replay)
        self.assertEqual(replay["weighted_score"], 90.0)
        self.assertNotIn("WRONG_ARCHIVE", replay.get("codes") or [])
        # 把后缀目录里的归档删掉：重放必须报 SCORE_ARCHIVE_MISSING，不能回落读伪旧文件
        os.remove(os.path.join(suffixed, "SCORE.json"))
        missing = self.fx.score()
        self.assertIn("SCORE_ARCHIVE_MISSING", missing.get("codes") or [], missing)
        self.assertFalse(missing.get("passed"))

    def test_12_gates_state_and_qc_report_are_bound(self):
        """同一 contentHash 下重跑 QA 改变门禁结论/QC 报告，旧回执必须判 stale 且不写台账。"""
        self.fx.prepare()
        self.fx.submit()
        # 只改顶层易变时间字段，不改 items -> 绑定摘要不变，应照常通过
        gates_path = os.path.join(self.fx.work, "gates.json")
        gates = _rj(gates_path)
        gates["at"] = "2099-01-01T00:00:00"
        _wj(gates_path, gates)
        self.assertTrue(self.fx.score()["passed"], "仅时间戳变化不应让回执过期")

        # 新 fixture：同 contentHash，gates 的 G9 从 fail 变 pass + 改 QC-REPORT 文本
        fx = self._new_fixture()
        r = fx.prepare()
        self.assertTrue(r["binding"].get("gatesStateSha256"), "绑定必须包含 gates 状态摘要")
        self.assertTrue(r["binding"].get("qcReportSha256"), "绑定必须包含 QC 报告摘要")
        fx.submit()
        gates = _rj(os.path.join(fx.work, "gates.json"))
        for it in gates["items"]:
            if it["id"] == "G9":
                it["status"] = "pass"
        _wj(os.path.join(fx.work, "gates.json"), gates)
        res = fx.score()
        self.assertFalse(res["passed"], res)
        self.assertFalse(res["ok"])
        self.assertTrue(res["stale"])
        self.assertIn("GATES_STATE_CHANGED", res["codes"])
        self.assertNotIn("CONTENT_HASH_MISMATCH", res["codes"], "contentHash 没变，命中的应是状态摘要")
        self.assertFalse(res["ledger"]["written"], "stale 不得写台账")
        self.assertFalse(os.path.exists(fx.ledger_path()))
        st = fx.status()
        self.assertEqual(st["state"], "stale")
        self.assertIn("GATES_STATE_CHANGED", st["codes"])
        # prepare 必须重发新模板（旧模板绑定已过期）
        r2 = fx.prepare()
        self.assertTrue(r2["created"])
        self.assertNotEqual(r2["receiptId"], r["receiptId"])

        # QC-REPORT 文本变化（不碰 gates）-> 只报 QC_REPORT_CHANGED
        fx2 = self._new_fixture()
        fx2.prepare()
        fx2.submit()
        with open(os.path.join(fx2.out, "QC-REPORT.md"), "a", encoding="utf-8") as fh:
            fh.write("\n- **通过**：人工改写后的结论行（伪造）\n")
        res2 = fx2.score()
        self.assertFalse(res2["passed"])
        self.assertTrue(res2["stale"])
        self.assertIn("QC_REPORT_CHANGED", res2["codes"])
        self.assertNotIn("GATES_STATE_CHANGED", res2["codes"])
        self.assertFalse(os.path.exists(fx2.ledger_path()))
        self.assertIn("QC_REPORT_CHANGED", fx2.status()["codes"])

    def test_13_signoff_and_review_derived_rows_do_not_stale_receipt(self):
        """签核 review 或 record R1 后重写 QC 报告的派生噪声，不应把刚评完的回执判过期。

        G9 等机器门禁仍受 gatesStateSha256 约束（test_12 已证）。这里只追加 signoff/R1/stale
        行、把结论从「未通过」翻成「通过」并加耗时台账与人工签核表，摘要应保持不变。
        """
        # 用真实的 gates.render_report 生成 QC（结论由账本推导，签核/R1 是合法翻转）。
        # 旧用例手工把结论写成“通过”而 gate 里 G9 仍是 fail——那本身就是篡改式不一致，
        # 现在按门禁账本校验结论行：只有与账本一致的自动结论才被归一处理。
        import gates as GT
        gates_path = os.path.join(self.fx.work, "gates.json")
        gates = _rj(gates_path)
        gates["runId"] = "r20990101-000000-000"
        gates["items"] = [
            {"id": "G5", "title": "响度 / 真峰", "status": "pass", "detail": "响度达标"},
            {"id": "G9", "title": "帧级深检", "status": "pass", "detail": "无闪烁"},
            {"id": "G13", "title": "版式文字冲突", "status": "skipped", "detail": "采集器未执行"},
            {"id": "R1", "title": "独立终检评审包", "status": "skipped", "detail": "评审包尚未生成"},
        ]
        _wj(gates_path, gates)
        # 先放一份“账本一致”的初始 QC：有条件通过（skipped>0），不含 R1/signoff 派生行。
        qc = os.path.join(self.fx.out, "QC-REPORT.md")
        GT.write_report(self.fx.work, qc)
        self.fx.prepare()
        self.fx.submit()
        # 签核 review 写 signoff.json、R1 刷新为 pass、耗时台账追加——重渲染 QC 的派生噪声
        _wj(os.path.join(self.fx.work, "signoff.json"), {"schema": 1, "signed": {
            "review": {"verdict": "approved", "contentHash": self.fx.content_hash, "by": "user", "at": "2099-01-01T00:00:00"}}})
        g2 = _rj(gates_path)
        for it in g2["items"]:
            if it["id"] == "R1":
                it.update({"status": "pass", "detail": "评审通过（90.0 分）"})
        g2["items"].append({"id": "signoff", "title": "人工签核", "status": "pass", "detail": "review 已签"})
        g2["at"] = "2099-01-01T00:00:00"
        _wj(gates_path, g2)
        with open(os.path.join(self.fx.work, "cost.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"stage": "frames", "wall_s": 42.9, "runId": "r20990101-000000-000"}) + "\n")
        with open(qc, encoding="utf-8") as fh:
            before = fh.read()
        self.assertIn("**有条件通过**", before)
        GT.write_report(self.fx.work, qc)
        with open(qc, encoding="utf-8") as fh:
            after = fh.read()
        self.assertNotEqual(before, after, "合法重渲染应改变 QC 文本（耗时台账/签核/R1）")
        res = self.fx.score()
        self.assertTrue(res["passed"], res)
        self.assertNotIn("GATES_STATE_CHANGED", res.get("codes") or [])
        self.assertNotIn("QC_REPORT_CHANGED", res.get("codes") or [])
        # 但原地把自动结论从「有条件通过」改成「通过」而账本仍有 skipped：与账本推导不一致，
        # 不能再被归一成同一个占位——必须是 QC_REPORT_CHANGED。
        with open(qc, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(after.replace("- **有条件通过**：skipped 1 项（明确没执行），交付时必须逐项说明原因。",
                                   "- **通过**：所有门禁本次都执行且通过。"))
            assert fh.tell() > 0
        # 下一轮回执（重新 prepare 后 score）才能检查同内容下的 QC 文本变化
        fx2 = self._new_fixture()
        fx2.write_qc()
        # 让 fixture QC 与账本一致（fixture 自带 QC 结论未通过，而账本 G9=fail 且 G13=skipped → 未通过一致）
        fx2.prepare()
        fx2.submit()
        qc2 = os.path.join(fx2.out, "QC-REPORT.md")
        with open(qc2, encoding="utf-8") as fh:
            t2 = fh.read()
        with open(qc2, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(t2.replace("- **未通过**：按上表逐条修。", "- **通过**：所有门禁本次都执行且通过。"))
        res2 = fx2.score()
        self.assertFalse(res2["passed"])
        self.assertTrue(res2["stale"])
        self.assertIn("QC_REPORT_CHANGED", res2.get("codes") or [])

    def test_13b_review_echo_conclusion_flip_does_not_stale_passed_receipt(self):
        """R1 fail 时的 QC 结论「未通过」在评审通过后刷成「有条件通过」是 R1 回声，
        不应让刚通过的回执 QC_REPORT_CHANGED（r14→r15 实测踩过的坑）。"""
        import gates as GT
        gates_path = os.path.join(self.fx.work, "gates.json")
        gates = _rj(gates_path)
        gates["runId"] = "r20990101-000000-001"
        gates["items"] = [
            {"id": "G5", "title": "响度 / 真峰", "status": "pass", "detail": "响度达标"},
            {"id": "G9", "title": "帧级深检", "status": "pass", "detail": "无闪烁"},
            {"id": "G13", "title": "版式文字冲突", "status": "skipped", "detail": "采集器未执行"},
            {"id": "R1", "title": "独立终检评审包", "status": "fail", "detail": "评审复算不通过（79.1 分）"},
        ]
        _wj(gates_path, gates)
        qc = os.path.join(self.fx.out, "QC-REPORT.md")
        GT.write_report(self.fx.work, qc)
        self.fx.prepare()
        self.fx.submit()
        with open(qc, encoding="utf-8") as fh:
            before = fh.read()
        self.assertIn("**未通过**", before)
        g2 = _rj(gates_path)
        for it in g2["items"]:
            if it["id"] == "R1":
                it.update({"status": "pass", "detail": "评审回执已复算：通过（90.0 分）"})
        _wj(gates_path, g2)
        GT.write_report(self.fx.work, qc)
        with open(qc, encoding="utf-8") as fh:
            after = fh.read()
        self.assertIn("**有条件通过**", after)
        res = self.fx.score()
        self.assertTrue(res["passed"], res)
        self.assertNotIn("QC_REPORT_CHANGED", res.get("codes") or [])
        # 防篡改不放松：账本有 skipped 时把旧「未通过」手改成「通过」仍须判 stale。
        fx2 = self._new_fixture()
        gates2 = _rj(os.path.join(fx2.work, "gates.json"))
        gates2["runId"] = "r20990101-000000-002"
        gates2["items"] = [
            {"id": "G5", "title": "响度 / 真峰", "status": "pass", "detail": "响度达标"},
            {"id": "G13", "title": "版式文字冲突", "status": "skipped", "detail": "采集器未执行"},
            {"id": "R1", "title": "独立终检评审包", "status": "fail", "detail": "评审复算不通过（79.1 分）"},
        ]
        _wj(os.path.join(fx2.work, "gates.json"), gates2)
        qc2 = os.path.join(fx2.out, "QC-REPORT.md")
        GT.write_report(fx2.work, qc2)
        fx2.prepare()
        fx2.submit()
        with open(qc2, encoding="utf-8") as fh:
            t2 = fh.read()
        self.assertIn("**未通过**", t2)
        forged = t2.replace("- **未通过**：fail 1 项，按上表逐条修，别宣称完成。",
                            "- **通过**：所有门禁本次都执行且通过。")
        self.assertNotEqual(forged, t2, "篡改替换必须真的命中结论行")
        with open(qc2, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(forged)
        res2 = fx2.score()
        self.assertFalse(res2["passed"])
        self.assertTrue(res2["stale"])
        self.assertIn("QC_REPORT_CHANGED", res2.get("codes") or [])
    def test_14_unfilled_template_is_not_scored_or_consumed(self):
        """render 阶段自动发放的模板不能在本轮被 score 当空答卷归档掉。"""
        self.fx.prepare()
        res = self.fx.score()
        self.assertFalse(res.get("passed"))
        self.assertIn("RECEIPT_TEMPLATE_UNSCORED", res.get("codes") or [])
        self.assertFalse(os.path.exists(self.fx.score_path()))
        # 评审填好之后仍在同一轮正常评分通过
        self.fx.submit()
        again = self.fx.score()
        self.assertTrue(again["passed"], again)
        self.assertEqual(again.get("round"), 1)

    def test_15_seeded_second_round_template_is_not_scored_or_consumed(self):
        """第 2 轮模板带入上轮未闭合项（carried 种子）后仍未被填写，score 不得当评分归档、消耗轮次。"""
        self.fx.prepare()
        self.fx.submit(issues=[{"id": "C1", "severity": "CRITICAL", "status": "OPEN", "dimension": "story",
                                "evidence": "开头 4 秒叙事断裂"}])
        r1 = self.fx.score()
        self.assertFalse(r1["passed"])
        self.assertTrue(r1["ledger"]["written"])
        self.assertIn("LEDGER_OPEN_BLOCKERS", r1["codes"])
        self.assertEqual(r1["round"], 1)
        r2 = self.fx.prepare()
        self.assertTrue(r2["created"])
        self.assertEqual(r2["round"], 2)
        self.assertTrue(r2["carriedForward"])
        tmpl = _rj(os.path.join(self.fx.review, "REVIEW.json"))
        self.assertTrue(tmpl["issues"] and all(it.get("carried") is True for it in tmpl["issues"]),
                        "第 2 轮模板应只带 carried 种子问题")
        self.assertTrue(all(it.get("score") is None for it in tmpl["dimensions"].values()))
        ledger_before = _read_bytes(self.fx.ledger_path())
        untouched = self.fx.score()
        self.assertFalse(untouched["passed"])
        self.assertIn("RECEIPT_TEMPLATE_UNSCORED", untouched.get("codes") or [])
        self.assertFalse(os.path.exists(self.fx.score_path()), "未填写的模板不得产出 SCORE.json")
        self.assertFalse(untouched.get("replay"))
        self.assertFalse(untouched.get("ledger", {}).get("written"))
        self.assertEqual(_read_bytes(self.fx.ledger_path()), ledger_before)
        hist = self.fx.history()
        self.assertEqual(len(hist["rounds"]), 1)
        self.assertEqual(hist["lastRound"], 1)
        self.assertEqual(self.fx.status()["state"], "template")
        # 评审者随后填好同一轮仍能正常评分（不被误判为已评）
        dims = dict((d, {"score": 90, "evidence": GOOD_EVIDENCE}) for d in RS.DIMENSION_IDS)
        rev = _rj(os.path.join(self.fx.review, "REVIEW.json"))
        rev["dimensions"] = dims
        tmp = RS.evaluate({"dimensions": dims, "issues": rev["issues"]})
        rev["claimed"] = {"weighted_score": tmp["weighted_score"],
                          "blocking_issue_count": tmp["blocking_issue_count"],
                          "passed": tmp["passed"], "delivery_allowed": tmp["delivery_allowed"]}
        _wj(os.path.join(self.fx.review, "REVIEW.json"), rev)
        scored = self.fx.score()
        self.assertEqual(scored["round"], 2)
        self.assertFalse(scored.get("replay"))
        self.assertNotIn("RECEIPT_TEMPLATE_UNSCORED", scored.get("codes") or [])
        self.assertNotIn("RECEIPT_ALREADY_SCORED", scored.get("codes") or [])
        self.assertFalse(scored["passed"], "上轮 CRITICAL 问题仍在，不能放行")
        self.assertEqual(self.fx.history()["lastRound"], 2)

    def test_16_status_rejects_tampered_current_score(self):
        """只改当前 SCORE.json 顶层结论不能骗过 status；归档旧结论与重放保持不变。"""
        self.fx.prepare()
        self.fx.submit(issues=[{"id": "C1", "severity": "CRITICAL", "status": "OPEN", "dimension": "story",
                                "evidence": "开场缺少必要交代"}])
        scored = self.fx.score()
        self.assertFalse(scored["passed"])
        self.assertEqual(self.fx.status()["state"], "scored-fail")
        score_path = self.fx.score_path()
        original = _read_bytes(score_path)
        doc = _rj(score_path)
        doc.update({"passed": True, "delivery_allowed": True, "ok": True, "weighted_score": 95.0,
                    "codes": [], "blocking": []})
        _wj(score_path, doc)
        st = self.fx.status()
        self.assertEqual(st["state"], "stale")
        self.assertTrue(st["stale"])
        self.assertIn("SCORE_MISMATCH", st["codes"])
        self.assertFalse(st["review"]["passed"], "被篡改的 SCORE.json 不得报告通过")
        self.assertNotEqual(st["next"]["step"], "signoff")
        # 真重放仍读归档：旧结论不变，不会因为当前文件改了而改判
        replay = self.fx.score()
        self.assertTrue(replay.get("replay"))
        self.assertFalse(replay["passed"])
        self.assertIn("LEDGER_OPEN_BLOCKERS", replay["codes"])
        # 只改加权分数（其余字段原样）也必须被发现
        doc2 = _rj(score_path)
        doc2["weighted_score"] = 99.0
        _wj(score_path, doc2)
        self.assertIn("SCORE_MISMATCH", self.fx.status()["codes"])
        # 恢复原件后 status 回到 scored-fail
        with open(score_path, "wb") as fh:
            fh.write(original)
        self.assertEqual(self.fx.status()["state"], "scored-fail")

    def test_17_wrapped_review_payload_scores_normally(self):
        """score 接受 {"review": {...}, "loop": {...}} 包装回执：已填写的必须能评分，不能误判空模板。"""
        self.fx.prepare()
        rev = _rj(os.path.join(self.fx.review, "REVIEW.json"))
        dims = dict((d, {"score": 90, "evidence": GOOD_EVIDENCE}) for d in RS.DIMENSION_IDS)
        body = {"dimensions": dims, "issues": []}
        tmp = RS.evaluate(body)
        body["claimed"] = {"weighted_score": tmp["weighted_score"],
                           "blocking_issue_count": tmp["blocking_issue_count"],
                           "passed": tmp["passed"], "delivery_allowed": tmp["delivery_allowed"]}
        _wj(os.path.join(self.fx.review, "REVIEW.json"), {"loop": rev["loop"], "review": body})
        res = self.fx.score()
        self.assertTrue(res["passed"], res)
        self.assertTrue(res["ok"])
        self.assertEqual(res["weighted_score"], 90.0)
        self.assertEqual(res.get("codes"), [])
        self.assertEqual(res.get("round"), 1)
        self.assertTrue(self.fx.status()["review"]["passed"])
        # 包装形态的空模板仍不得被当评分归档/消耗轮次
        fx2 = self._new_fixture()
        fx2.prepare()
        rev2 = _rj(os.path.join(fx2.review, "REVIEW.json"))
        _wj(os.path.join(fx2.review, "REVIEW.json"), {"loop": rev2["loop"], "review": rev2})
        r2 = fx2.score()
        self.assertIn("RECEIPT_TEMPLATE_UNSCORED", r2.get("codes") or [])
        self.assertFalse(os.path.exists(fx2.score_path()))
        self.assertEqual(len(fx2.history()["rounds"]), 0)

    def test_18_corrupt_loop_status_points_to_reset_loop_recovery(self):
        """LOOP.json 损坏时 status.next 必须可执行（--reset-loop），不能指向必败的 prepare。"""
        self.fx.prepare()
        loop_path = os.path.join(self.fx.review, "LOOP.json")
        with open(loop_path, "wb") as fh:
            fh.write(b"{broken-not-json")
        st = self.fx.status()
        self.assertEqual(st["state"], "stale")
        self.assertIn("LOOP_STATE_INVALID", st["codes"])
        self.assertEqual(st["next"]["step"], "reset-loop")
        self.assertIn("--reset-loop", st["next"]["command"])
        # 不带 --reset-loop 的 prepare 仍失败关闭（不静默覆盖损坏状态，也不动原文件）
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc0 = RL.main(["prepare", "--work", self.fx.work, "--json"])
        self.assertEqual(rc0, 2)
        self.assertEqual(_read_bytes(loop_path), b"{broken-not-json")
        # 带 --reset-loop：先按字节归档，再发放新模板
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = RL.main(["prepare", "--work", self.fx.work, "--json", "--reset-loop"])
        self.assertEqual(rc, 0)
        st2 = self.fx.status()
        self.assertEqual(st2["state"], "template")
        sup = os.path.join(self.fx.review, "history", "superseded")
        arcs = [os.path.join(sup, n) for n in os.listdir(sup) if n.startswith("LOOP-")]
        self.assertEqual(len(arcs), 1, arcs)
        self.assertEqual(_read_bytes(arcs[0]), b"{broken-not-json", "归档必须是原件字节")
        self.assertNotEqual(_read_bytes(loop_path), b"{broken-not-json")
        # 归档后旧回执已进 superseded，本轮模板可被填写并评分通过
        self.fx.submit()
        res = self.fx.score()
        self.assertTrue(res["passed"], res)
        self.assertEqual(self.fx.status()["state"], "scored-pass")



    def test_check_flags_verify_before_fix_without_writing(self):
        self.fx.prepare()
        self.fx.submit(issues=[{"id": "C1", "severity": "MAJOR", "status": "VERIFIED",
                               "dimension": "audio", "evidence": "直接写已验证"}])
        before_loop = _read_bytes(os.path.join(self.fx.review, "LOOP.json"))
        res = RL.check(work=self.fx.work, film=self.fx.film, review_dir=self.fx.review,
                       out=self.fx.mp4, ledger_path=self.fx.ledger_path())
        self.assertFalse(res["ok"], res)
        self.assertFalse(res["would_write"])
        self.assertIn("VERIFY_BEFORE_FIX:C1", res["violations"])
        self.assertFalse(os.path.exists(self.fx.ledger_path()), "check 只读，不得创建/改写台账")
        self.assertEqual(_read_bytes(os.path.join(self.fx.review, "LOOP.json")), before_loop)
        self.assertEqual(self.fx.status()["state"], "template", "预检失败不得消耗评分轮次")

        # 合法修正：上轮 OPEN 的修复只能先 RESOLVED，带 fix_revision
        self.fx.submit(issues=[{"id": "C1", "severity": "MAJOR", "status": "RESOLVED",
                               "dimension": "audio", "evidence": "已修", "fix_revision": "r1"}])
        ok = RL.check(work=self.fx.work, film=self.fx.film, review_dir=self.fx.review,
                      out=self.fx.mp4, ledger_path=self.fx.ledger_path())
        self.assertTrue(ok["ok"], ok)
        self.assertTrue(ok["would_write"])
        self.assertFalse(os.path.exists(self.fx.ledger_path()))
        res = self.fx.score()
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["ledger"]["written"])
        self.assertEqual(res["blocking"], ["C1"])
        self.assertFalse(res["passed"], "RESOLVED 未 VERIFIED 仍算阻断")

        # 下一轮模板带 legal_next；同版 RESOLVED 可 VERIFIED，预检通过且不改盘
        r2 = self.fx.prepare()
        tv = _rj(os.path.join(self.fx.review, "REVIEW.json"))
        c1 = [i for i in tv["issues"] if i["id"] == "C1"][0]
        self.assertTrue(c1.get("carried"))
        self.assertEqual(c1.get("status"), "RESOLVED")
        self.assertIn("VERIFIED", c1.get("legal_next") or "")
        self.assertTrue(any("check" in s and "score" in s for s in tv.get("_instructions") or []))
        self.fx.submit(issues=[{"id": "C1", "severity": "MAJOR", "status": "VERIFIED",
                               "dimension": "audio", "evidence": "同版复核通过", "fix_revision": "r1"}])
        ok2 = RL.check(work=self.fx.work, film=self.fx.film, review_dir=self.fx.review,
                       out=self.fx.mp4, ledger_path=self.fx.ledger_path())
        self.assertTrue(ok2["ok"], ok2)
        self.assertEqual(ok2["violations"], [])
        self.assertTrue(any("VERIFIED" in (v or "") for v in ok2["legal"].values()), ok2["legal"])

    def test_refresh_r1_skipped_when_round_not_passed(self):
        self.fx.prepare()
        self.fx.submit(issues=[{"id": "C1", "severity": "MAJOR", "status": "OPEN",
                               "dimension": "audio", "evidence": "待修"}])
        res = RL.score(work=self.fx.work, film=self.fx.film, review_dir=self.fx.review,
                       out=self.fx.mp4, ledger_path=self.fx.ledger_path(), refresh_r1=True)
        self.assertFalse(res["passed"], res)
        self.assertIn("r1Refresh", res)
        self.assertFalse(res["r1Refresh"]["attempted"], "未通过不得刷新派生 R1")
        self.assertIsNone(res["r1Refresh"]["rc"])
        # 默认（不传 refresh_r1）不出现该字段，保持旧行为
        res2 = RL.score(work=self.fx.work, film=self.fx.film, review_dir=self.fx.review,
                        out=self.fx.mp4, ledger_path=self.fx.ledger_path())
        self.assertTrue(res2.get("replay"))


    def test_amend_only_for_unscored_failed_receipt(self):
        self.fx.prepare()
        self.fx.submit(issues=[{"id": "C1", "severity": "MAJOR", "status": "VERIFIED",
                               "dimension": "audio", "evidence": "误填状态"}])
        r1 = self.fx.score()
        self.assertFalse(r1["passed"])
        self.assertIn("VERIFY_BEFORE_FIX:C1", r1["ledger"]["violations"])
        self.assertFalse(r1["ledger"]["written"], "违规回执不得写账")
        self.assertFalse(os.path.exists(self.fx.ledger_path()))
        # 改回合法状态：默认仍拒绝复评（防篡改不变）
        self.fx.submit(issues=[{"id": "C1", "severity": "MAJOR", "status": "RESOLVED",
                               "dimension": "audio", "evidence": "已修", "fix_revision": "r1"}])
        denied = self.fx.score()
        self.assertFalse(denied["passed"])
        self.assertIn("RECEIPT_ALREADY_SCORED", denied["codes"])
        # 显式 --amend：未写账的失败回执可就地纠错，不新增轮次，旧记录留在追加归档
        ok = RL.score(work=self.fx.work, film=self.fx.film, review_dir=self.fx.review,
                      out=self.fx.mp4, ledger_path=self.fx.ledger_path(), amend=True)
        self.assertTrue(ok.get("amended"), ok)
        self.assertTrue(ok["ok"], ok)
        self.assertTrue(ok["ledger"]["written"], ok)
        self.assertEqual(ok["round"], 1)
        self.assertEqual(ok["blocking"], ["C1"])
        self.assertFalse(ok["passed"])
        loop = _rj(os.path.join(self.fx.review, "LOOP.json"))
        self.assertEqual(loop["lastRound"], 1, "amend 不消耗新轮次")
        self.assertTrue(any(h.get("amended") for h in loop["history"]))
        self.assertEqual(len(loop["history"]), 2)
        # 已经写账的结论不可 amend（即使本轮仍然不通过）
        self.fx.prepare()
        r2 = self.fx.submit(issues=[{"id": "C1", "severity": "MAJOR", "status": "VERIFIED",
                                    "dimension": "audio", "evidence": "同版复核通过", "fix_revision": "r1"}])
        got = self.fx.score()
        self.assertTrue(got["ok"], got)
        self.assertTrue(got["passed"], got)
        self.assertTrue(got["ledger"]["written"])
        self.fx.edit_receipt(lambda rev: rev["dimensions"].__setitem__("story", {"score": 10, "evidence": "改分"}))
        blocked = RL.score(work=self.fx.work, film=self.fx.film, review_dir=self.fx.review,
                           out=self.fx.mp4, ledger_path=self.fx.ledger_path(), amend=True)
        self.assertFalse(blocked["passed"])
        self.assertIn("RECEIPT_ALREADY_SCORED", blocked["codes"])


    def test_refresh_r1_runs_review_when_round_passes(self):
        from unittest import mock
        self.fx.prepare()
        self.fx.submit()
        fake = mock.Mock(returncode=0, stdout="review refreshed", stderr="")
        with mock.patch.object(RL.subprocess, "run", return_value=fake) as run:
            res = RL.score(work=self.fx.work, film=self.fx.film, review_dir=self.fx.review,
                           out=self.fx.mp4, ledger_path=self.fx.ledger_path(), refresh_r1=True)
        self.assertTrue(res["passed"], res)
        self.assertEqual(run.call_count, 1)
        argv = run.call_args[0][0]
        self.assertIn("--stage", argv); self.assertIn("review", argv)
        self.assertTrue(res["r1Refresh"]["ok"], res["r1Refresh"])
        self.assertEqual(res["r1Refresh"]["rc"], 0)
        # 未通过时不调用子进程
        self.fx.prepare()
        self.fx.submit(issues=[{"id": "C1", "severity": "MAJOR", "status": "OPEN", "dimension": "audio", "evidence": "未修"}])
        with mock.patch.object(RL.subprocess, "run", return_value=fake) as run2:
            res2 = RL.score(work=self.fx.work, film=self.fx.film, review_dir=self.fx.review,
                            out=self.fx.mp4, ledger_path=self.fx.ledger_path(), refresh_r1=True)
        self.assertFalse(res2["passed"])
        self.assertEqual(run2.call_count, 0, "未通过不得刷新派生 R1")
        self.assertFalse(res2["r1Refresh"]["attempted"])

class SealManifestGuardTests(unittest.TestCase):
    """seal --verify 的清单结构守卫：坏 MANIFEST 必须可读失败（rc 2），不能 traceback 或越界读。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="vs-seal-manifest-")
        import seal as SL
        self.SL = SL
        self.dest = os.path.join(self.tmp, "dest")
        os.makedirs(self.dest)
        with open(os.path.join(self.dest, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("hi")
        self.manifest = {"schema": 2, "contentHashAlgo": "files+meta-v2", "runId": "",
                         "createdAt": "x", "fileCount": 1, "bytesTotal": 2, "dest": self.dest,
                         "files": [{"dst": "a.txt", "bytes": 2,
                                   "sha256": SL._sha256_file(os.path.join(self.dest, "a.txt"))}]}
        self._resign()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _resign(self):
        SL = self.SL
        self.manifest["contentHash"] = SL._content_hash(self.manifest["files"], SL._meta_payload(self.manifest))
        _wj(os.path.join(self.dest, "MANIFEST.json"), self.manifest)

    def _verify(self):
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            rc = self.SL.main(["--verify", "--dest", self.dest, "--work", os.path.join(self.tmp, "no-work")])
        return rc, buf.getvalue()

    def test_good_manifest_still_passes(self):
        rc, out = self._verify()
        self.assertEqual(rc, 0, out)
        self.assertIn("SEAL OK 1 files", out)

    def test_bad_files_entries_are_structured_failures(self):
        def nondict(mm): mm["files"].append("garbage")
        def escape(mm): mm["files"][0]["dst"] = "../outside.txt"
        def absolute(mm): mm["files"][0]["dst"] = os.path.join(self.dest, "a.txt")
        def bad_sha(mm): mm["files"][0]["sha256"] = "zz"
        def bad_bytes_type(mm): mm["files"][0]["bytes"] = "2"
        def neg_bytes(mm): mm["files"][0]["bytes"] = -1
        def manifest_self(mm): mm["files"][0]["dst"] = "MANIFEST.json"
        def bad_algo(mm): mm.pop("contentHashAlgo")
        def bad_schema(mm): mm["schema"] = "2"
        cases = [nondict, escape, absolute, bad_sha, bad_bytes_type, neg_bytes,
                 manifest_self, bad_algo, bad_schema]
        for mutate in cases:
            with self.subTest(mutate=mutate.__name__):
                mm = json.loads(json.dumps(self.manifest))
                mutate(mm)
                if mutate is not nondict:
                    # 即使把 contentHash 按当前（坏的）清单重算，坏条目也必须在结构校验处被拒；
                    # 否则严格 int(bytes)/.get() 会 crash 或把被改过的清单当通过。
                    # 非对象条目没法重算 contentHash（_content_hash 自己会 TypeError）——它
                    # 保留原 contentHash，旧实现仍会在 cmd_verify 的 row.get 处 traceback。
                    mm["contentHash"] = self.SL._content_hash(mm["files"], self.SL._meta_payload(mm))
                _wj(os.path.join(self.dest, "MANIFEST.json"), mm)
                rc, out = self._verify()
                self.assertEqual(rc, 2, out)
                self.assertNotIn("SEAL OK", out)
                self.assertNotIn("Traceback", out)
        # 恢复好后仍能正常复验（rc 2 不是把整个 dest 判死）
        _wj(os.path.join(self.dest, "MANIFEST.json"), self.manifest)
        rc, out = self._verify()
        self.assertEqual(rc, 0, out)

    def test_legacy_schema1_still_verifies_files_only(self):
        mm = {"schema": 1, "files": self.manifest["files"]}
        mm["contentHash"] = self.SL._content_hash(mm["files"])
        _wj(os.path.join(self.dest, "MANIFEST.json"), mm)
        rc, out = self._verify()
        self.assertEqual(rc, 0, out)


# ================================================================ schema
class SchemaTests(unittest.TestCase):
    def test_schema_is_http_dialect_and_matches_reviewscore_constants(self):
        with open(SCHEMA_PATH, encoding="utf-8") as fh:
            schema = json.load(fh)
        self.assertTrue(schema["$schema"].startswith("http://json-schema.org/"))
        self.assertEqual(schema["$schema"], "http://json-schema.org/draft-07/schema#")
        self.assertEqual(schema["type"], "object")
        self.assertIn("dimensions", schema["required"])
        props = schema["properties"]
        for key in ("dimensions", "issues", "claimed", "loop"):
            self.assertIn(key, props)
        dims = props["dimensions"]["properties"]
        self.assertEqual(set(dims), set(RS.DIMENSION_IDS))
        def resolve(node):
            if isinstance(node, dict) and "$ref" in node:
                ref = node["$ref"]
                self.assertTrue(ref.startswith("#/definitions/"))
                return schema["definitions"][ref.split("/")[-1]]
            return node

        issue = resolve(props["issues"]["items"])
        self.assertEqual(issue["properties"]["severity"]["enum"], list(RS.SEVERITIES))
        self.assertEqual(issue["properties"]["status"]["enum"], list(RS.ISSUE_STATUSES))
        self.assertEqual(set(issue["required"]) & {"id", "severity", "status"}, {"id", "severity", "status"})
        for d in ("story", "visual", "audio", "pace", "subtitle", "consistency", "platform", "delivery"):
            self.assertIn("score", resolve(dims[d])["properties"])
        self.assertEqual([c for c in issue["allOf"][0]["then"]["required"]], ["fix_revision"])
        claimed = props["claimed"]["properties"]
        self.assertEqual(set(claimed), set(RS.CLAIM_FIELDS))
        binding = resolve(props["loop"]["properties"]["binding"])
        self.assertEqual(set(binding["required"]) & {"bundleSha256", "contentHash", "materials"},
                         {"bundleSha256", "contentHash", "materials"})
        loop = props["loop"]["properties"]
        for key in ("receiptId", "round", "binding", "bundleSha256", "contentHash"):
            self.assertIn(key, loop)
        self.assertTrue(schema.get("examples"), "schema 应内嵌可选用例")
        for ex in schema.get("examples") or []:
            self.assertIsInstance(ex, dict)
            self.assertIn("dimensions", ex)
            res = RS.evaluate(ex)
            self.assertFalse(res["passed"])
            self.assertNotIn("INVALID_PAYLOAD", res["errors"])
        self.assertIn("REVIEW_NO_SCORED_DIMENSIONS", RS.evaluate(schema["examples"][0])["errors"])
        self.assertEqual(RS.evaluate(schema["examples"][1])["mismatches"], [])
        # 可选：若环境装了 jsonschema，顺便做一次真实校验（stdlib 自测不依赖它）
        try:
            import jsonschema  # type: ignore
        except Exception:                                # noqa: BLE001
            return
        validator_cls = (jsonschema.Draft7Validator if hasattr(jsonschema, "Draft7Validator")
                         else jsonschema.validators.validator_for(schema))
        v = validator_cls(schema)
        for ex in schema["examples"]:
            self.assertEqual(list(v.iter_errors(ex)), [])
        self.assertTrue(list(v.iter_errors({"issues": []})), "缺 dimensions 应被 schema 拒绝")
        bad = {"dimensions": {"story": {"score": 90, "evidence": "x"}},
               "issues": [{"id": "R", "severity": "MAJOR", "status": "RESOLVED", "evidence": "e"}]}
        self.assertTrue(list(v.iter_errors(bad)), "RESOLVED 缺 fix_revision 应被 schema 拒绝")

    def _validator(self, schema):
        try:
            import jsonschema  # type: ignore
        except Exception:                                # noqa: BLE001
            return None
        cls = (jsonschema.Draft7Validator if hasattr(jsonschema, "Draft7Validator")
               else jsonschema.validators.validator_for(schema))
        return cls(schema)

    def test_dimension_score_may_be_omitted(self):
        """schema 的 dimension 允许省略 score（等价 null/未评），执行器不报 INVALID_SCORE。"""
        with open(SCHEMA_PATH, encoding="utf-8") as fh:
            schema = json.load(fh)
        self.assertNotIn("score", schema["definitions"]["dimension"]["required"])
        self.assertIn("evidence", schema["definitions"]["dimension"]["required"])
        ex = json.loads(json.dumps(schema["examples"][1]))
        del ex["dimensions"]["audio"]["score"]
        ex["claimed"] = None
        # 不依赖 jsonschema 也能验证执行器语义：该维度按未评跳过，不算非法分数
        res = RS.evaluate(ex)
        self.assertNotIn("INVALID_SCORE:audio", res["errors"])
        self.assertIn("audio", res["skipped_dimensions"])
        self.assertEqual([c for c in res["errors"] if c.startswith("INVALID_SCORE")], [])
        v = self._validator(schema)
        if v is not None:
            self.assertEqual(list(v.iter_errors(ex)), [], "省略 score 应被 schema 接受")
            # 整个维度只写 evidence 也合法（未评，由执行器决定是否阻断）
            ex2 = json.loads(json.dumps(ex))
            ex2["dimensions"]["subtitle"] = {"evidence": "没看到字幕，无法评分"}
            self.assertEqual(list(v.iter_errors(ex2)), [])

    def test_issue_id_missing_rejected_by_both(self):
        """缺 issue.id：schema 与 reviewscore 都必须拒绝，不再用 issues[i] 兜底放行。"""
        with open(SCHEMA_PATH, encoding="utf-8") as fh:
            schema = json.load(fh)
        ex = json.loads(json.dumps(schema["examples"][1]))
        del ex["issues"][0]["id"]
        ex["claimed"] = None
        res = RS.evaluate(ex)
        self.assertFalse(res["ok"], "缺 id 的回执不应被判可信")
        self.assertFalse(res["passed"])
        self.assertTrue(any("ISSUE_ID_REQUIRED" in e for e in res["errors"]), res["errors"])
        v = self._validator(schema)
        if v is not None:
            self.assertTrue(list(v.iter_errors(ex)), "schema 必须仍要求 issue.id")
        for bad_id in ("", "   ", 7, None):
            bad = json.loads(json.dumps(ex))
            bad["issues"][0]["id"] = bad_id
            res = RS.evaluate(bad)
            self.assertFalse(res["ok"], "id=%r 不应放行" % (bad_id,))
            self.assertTrue(any("ISSUE_ID_REQUIRED" in e for e in res["errors"]))
        # 合法字符串 id 不受影响：full pass fixture 仍 ok/passed
        ok = RS.evaluate({"dimensions": dict((d, {"score": 90, "evidence": "e"}) for d in RS.DIMENSION_IDS),
                          "issues": [], "claimed": None})
        self.assertTrue(ok["ok"] and ok["passed"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
