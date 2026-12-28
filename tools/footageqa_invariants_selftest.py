# -*- coding: utf-8 -*-
"""footageqa_invariants_selftest.py — 素材线 F10/F11 与切点丢词 advisory 自检（P1-3/P1-4）。

跑法：python tools/footageqa_invariants_selftest.py [-v]

覆盖（不需要网络；ffmpeg 可用时 F11 用真实合成音频验证接缝静音，缺 ffmpeg 则相关用例 SKIP）：
  1. F10 台账：首次入账 pass；源文件被换（哈希变）-> fail 且基线保留（重跑仍 fail）；
     删 work/source-ledger.json 重新入账 -> pass
  2. F10 区间不重叠：非图片源重叠 -> fail；图片源同 at 复用合法；
     edl.reuse_allow 显式豁免 -> 降级为提示并 pass
  3. F10 词级不变量：切点切词只作 advisory（word_invariants.cut_words>0 仍 pass）；
     roughcut 映射误差 >6ms -> fail
  4. F10 粗剪一致性：edl 套用 confirmed roughcut -> pass；roughcut.json 候选变化（sig 不一致）
     或未确认/缺失 -> fail
  5. F11 纯函数：_seam_targets（句间/句内/pacing 放宽）与 measure_seam_gap（dB 帧）
  6. F11 门禁：合成音频（句间 0.90s 按 pacing 通过；句内 0.10s 通过；接缝 0.12s 且目标域不含 ->
     advisory fail）；缺成片/单句 -> skipped；F11 在 ADVISORY_GATES 中
  7. run_all advisory 语义：F11 fail 时 --strict-qa 不阻断、报告含 advisory 与"有条件通过"；
     F10 fail 时 strict 仍失败
  8. qaasr.cut_word_loss / cut_word_loss_from_edl 纯函数 + CLI（--cut-word-loss）
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "video-studio" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

VERBOSE = "-v" in sys.argv or "--verbose" in sys.argv


def _ffmpeg_ok():
    try:
        import filmkit
        return bool(filmkit.FFMPEG)
    except Exception:  # noqa: BLE001
        return False


def _write_wav(path, db_frames, hop=0.01, sr=16000, floor_db=-60.0):
    """按 10ms 帧 dBFS 合成单声道 wav（-|x| 在静音段给 -70 dB 的可测底噪，不是数字零）。"""
    import numpy as np
    import wave
    rng = np.random.RandomState(5)
    n = len(db_frames)
    x = np.zeros(n * int(hop * sr), dtype=np.float32)
    for i, db in enumerate(db_frames):
        a = float(np.sqrt(2.0 * (10.0 ** (float(db) / 10.0))))
        seg = (rng.randn(int(hop * sr)) * a).astype(np.float32)
        x[i * int(hop * sr):(i + 1) * int(hop * sr)] = np.clip(seg, -1.0, 1.0)
    pcm = (np.clip(x, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm.tobytes())
    return str(path)


def _synth_db(dur, speech, hop=0.01, floor=-60.0, loud=-14.0):
    import numpy as np
    n = int(round(dur / hop))
    db = np.full(n, floor, dtype=np.float32)
    for a, b in speech:
        db[int(round(a / hop)):min(n, int(round(b / hop)))] = loud
    return db


def main():
    try:
        from stdio_setup import setup_stdio
        setup_stdio()
    except Exception:  # noqa: BLE001
        pass
    print("footageqa 不变量自检（F10/F11 + cut-word-loss；离线）")
    print("-" * 66)
    results = []

    def check(name, fn):
        try:
            detail = fn()
            results.append(("PASS", name, detail or ""))
        except Exception as e:  # noqa: BLE001
            results.append(("FAIL", name, "%s: %s" % (type(e).__name__, e)))

    import footageedit
    import footagekit as K
    import footageqa as Q
    import qaasr

    def make_f10_world(tmp, talk_bytes=b"talk-v1", img_bytes=b"img-v1", edl_shots=None):
        tmp = Path(tmp)
        tmp.mkdir(parents=True, exist_ok=True)
        talk = tmp / "talk.mp4"
        img = tmp / "still.png"
        talk.write_bytes(talk_bytes)
        img.write_bytes(img_bytes)
        foot = {"title": "t", "video": {"width": 1920, "height": 1080, "fps": 30},
                "sources": [{"id": "talk", "kind": "video", "path": str(talk), "license_note": "x"},
                            {"id": "img", "kind": "image", "path": str(img), "license_note": "x"}]}
        work = tmp / "work"
        work.mkdir(exist_ok=True)
        (work / "sources.json").write_text(json.dumps({
            "talk": {"dur": 20.0, "has_audio": True, "is_image": False},
            "img": {"dur": 0.04, "is_image": True, "has_audio": False},
        }), encoding="utf-8")
        shots = edl_shots if edl_shots is not None else [
            {"id": "s01", "source": "talk", "at": 0.0, "len": 2.0},
            {"id": "s02", "source": "talk", "at": 2.0, "len": 2.0},
            {"id": "s03", "source": "img", "at": 0.0, "len": 2.0},
            {"id": "s04", "source": "img", "at": 0.0, "len": 2.0},
        ]
        edl = {"shots": shots, "total": sum(float(s["len"]) for s in shots)}
        tl = {"total": edl["total"], "lines": []}
        return foot, work, tmp / "out.mp4", tl, edl

    # ------------------------------------------------------------------ 1
    def t_f10_ledger_baseline():
        with tempfile.TemporaryDirectory(prefix="f10a_") as td:
            foot, work, out, tl, edl = make_f10_world(td)
            r = Q.f10_footage_ledger(foot, work, out, tl, edl, {})
            assert r["status"] == "pass", r
            assert "无区间重叠" in r["detail"], r["detail"]
            led = json.loads((work / "source-ledger.json").read_text(encoding="utf-8"))
            old_sha = led["sources"]["talk"]["sha256"]
            assert len(old_sha) == 64 and led["sources"]["img"]["is_image"] is True, led
            # 源文件被换（长度也变了）：不删台账重跑 -> fail，且台账保留旧基线（重跑仍 fail）
            (Path(td) / "talk.mp4").write_bytes(b"talk-v2-changed-content")
            r2 = Q.f10_footage_ledger(foot, work, out, tl, edl, {})
            assert r2["status"] == "fail" and "哈希变了" in r2["detail"], r2
            led2 = json.loads((work / "source-ledger.json").read_text(encoding="utf-8"))
            assert led2["sources"]["talk"]["sha256"] == old_sha, "基线不得被重跑洗掉"
            assert led2["sources"]["talk"].get("mismatch") is True
            # 删台账重新入账 -> pass（新基线）
            (work / "source-ledger.json").unlink()
            r3 = Q.f10_footage_ledger(foot, work, out, tl, edl, {})
            assert r3["status"] == "pass", r3
            led3 = json.loads((work / "source-ledger.json").read_text(encoding="utf-8"))
            assert led3["sources"]["talk"]["sha256"] != old_sha, "新基线应记录新哈希"
            # 源文件不存在 -> fail
            (Path(td) / "talk.mp4").unlink()
            r4 = Q.f10_footage_ledger(foot, work, out, tl, edl, {})
            assert r4["status"] == "fail" and "不存在" in r4["detail"], r4
            return "入账 pass；换源 fail 且基线不被重跑洗掉；删台账可重入账；缺文件 fail"

    # ------------------------------------------------------------------ 2
    def t_f10_overlap():
        with tempfile.TemporaryDirectory(prefix="f10b_") as td:
            foot, work, out, tl, edl = make_f10_world(td, edl_shots=[
                {"id": "s01", "source": "talk", "at": 0.0, "len": 2.0},
                {"id": "s02", "source": "talk", "at": 1.5, "len": 2.0},
                {"id": "s03", "source": "img", "at": 0.0, "len": 2.0},
                {"id": "s04", "source": "img", "at": 0.0, "len": 2.0},
            ])
            r = Q.f10_footage_ledger(foot, work, out, tl, edl, {})
            assert r["status"] == "fail" and "区间重叠" in r["detail"], r
            assert r["values"]["overlaps"][0]["overlap_s"] == 0.5, r["values"]["overlaps"]
            # 图片源同 at 复用不参与 -> 只有 talk 重叠一条
            assert all(o["source"] == "talk" for o in r["values"]["overlaps"]), r["values"]["overlaps"]
            # 显式豁免（edl.reuse_allow）-> 降级为提示并 pass
            edl["reuse_allow"] = {"why": "回放同一段画面做对比"}
            r2 = Q.f10_footage_ledger(foot, work, out, tl, edl, {})
            assert r2["status"] == "pass" and "reuse_allow" in r2["detail"], r2
            # 非重叠区间（首尾相接）-> pass
            edl2 = dict(edl); edl2.pop("reuse_allow", None)
            edl2["shots"] = [{"id": "s01", "source": "talk", "at": 0.0, "len": 2.0},
                             {"id": "s02", "source": "talk", "at": 2.0, "len": 2.0}]
            r3 = Q.f10_footage_ledger(foot, work, out, tl, edl2, {})
            assert r3["status"] == "pass", r3
            return "同源重叠 0.5s 判 fail；图片复用合法；reuse_allow 显式豁免可放行"

    # ------------------------------------------------------------------ 3
    def t_f10_words_and_roughcut():
        with tempfile.TemporaryDirectory(prefix="f10c_") as td:
            td = Path(td)
            foot, work, out, tl, edl = make_f10_world(td, edl_shots=[
                {"id": "s01", "source": "talk", "at": 0.0, "len": 1.2},
                {"id": "s02", "source": "talk", "at": 1.2, "len": 2.8},
            ])
            tr = {"source_id": "talk", "dur": 20.0, "segs": [],
                  "words": [{"a": 0.0, "b": 0.5, "w": "开头"}, {"a": 0.5, "b": 1.7, "w": "被切开的词"},
                             {"a": 1.7, "b": 2.5, "w": "后半段"}]}
            (work / "transcripts").mkdir(exist_ok=True)
            (work / "transcripts" / "talk.json").write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")
            r = Q.f10_footage_ledger(foot, work, out, tl, edl, {})
            assert r["status"] == "pass", r
            wi = r["values"]["word_invariants"]
            assert wi["checked"] is True and wi["cut_words"] >= 1, wi
            assert "切点切词" in r["detail"], r["detail"]
            assert "词级不变量" in r["detail"], r["detail"]
            # 粗剪一致性：套用已确认 roughcut 的 EDL
            speech = [(0.5, 2.5), (3.5, 5.5)]
            tr2 = {"dur": 8.0, "source_id": "talk", "segs": [],
                   "words": [{"a": 0.5, "b": 1.5, "w": "第一段"}, {"a": 1.5, "b": 2.5, "w": "讲完了"},
                              {"a": 3.5, "b": 4.5, "w": "第二段"}, {"a": 4.5, "b": 5.5, "w": "讲完了"}]}
            doc = K.confirm_roughcut(K.build_roughcut([{"source": "talk", "transcript": tr2, "dur": 8.0,
                                                       "speech": speech}],
                                                     params={"max_remove_ratio": 0.9}))
            rc_work = td / "work_rc"
            rc_work.mkdir()
            (rc_work / "sources.json").write_text(json.dumps({
                "talk": {"dur": 8.0, "has_audio": True, "is_image": False}}), encoding="utf-8")
            (rc_work / "roughcut.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            foot_rc, work_rc = dict(foot), rc_work
            (Path(td) / "talk8.mp4").write_bytes(b"talk8")
            foot_rc["sources"] = [{"id": "talk", "kind": "video", "path": str(Path(td) / "talk8.mp4"),
                                   "license_note": "x"}]
            mapped = K.roughcut_map_time(doc, "talk", 0.5, snap="forward")
            f_foot = {"title": "t", "sources": foot_rc["sources"], "lines": [
                {"id": "s01", "text": "第一段讲完了", "shot": {"source": "talk", "at": 0.5}}],
                "video": {"width": 1920, "height": 1080, "fps": 30}}
            tl_rc = footageedit.build_timeline(f_foot, [{"id": "s01", "dur": 1.0}])
            edl_rc, _p = footageedit.make_edl(f_foot, tl_rc, sources_info={"talk": {"dur": 8.0}}, roughcut=doc)
            assert abs(edl_rc["shots"][0]["at"] - mapped) < 1e-6, edl_rc["shots"][0]
            r_rc = Q.f10_footage_ledger(f_foot, rc_work, out, tl_rc, edl_rc, {})
            assert r_rc["status"] == "pass", r_rc
            assert r_rc["values"]["roughcut"]["mapped_shots"] == 1, r_rc["values"]["roughcut"]
            # roughcut.json 候选变了（sig 不一致）-> fail
            doc2 = K.confirm_roughcut(K.build_roughcut([{"source": "talk", "transcript": tr2, "dur": 8.0,
                                                       "speech": [(0.5, 2.5), (3.5, 5.5)]}],
                                                     params={"max_remove_ratio": 0.9, "tail_keep": 0.3}))
            assert doc2["candidate_sig"] != doc["candidate_sig"]
            (rc_work / "roughcut.json").write_text(json.dumps(doc2, ensure_ascii=False), encoding="utf-8")
            r_bad = Q.f10_footage_ledger(f_foot, rc_work, out, tl_rc, edl_rc, {})
            assert r_bad["status"] == "fail" and "已变" in r_bad["detail"], r_bad
            # 未确认 -> fail
            (rc_work / "roughcut.json").write_text(json.dumps(dict(doc, confirmed=False), ensure_ascii=False),
                                                   encoding="utf-8")
            r_un = Q.f10_footage_ledger(f_foot, rc_work, out, tl_rc, edl_rc, {})
            assert r_un["status"] == "fail" and "未确认" in r_un["detail"], r_un
            # 目录里 roughcut.json 消失 -> fail
            (rc_work / "roughcut.json").unlink()
            r_miss = Q.f10_footage_ledger(f_foot, rc_work, out, tl_rc, edl_rc, {})
            assert r_miss["status"] == "fail" and "读不到" in r_miss["detail"], r_miss
            # 无 EDL -> skipped
            r_skip = Q.f10_footage_ledger(foot, work, out, tl, {"shots": []}, {})
            assert r_skip["status"] == "skipped", r_skip
            return "词级切词只 advisory；粗剪映射一致 pass；roughcut 变化/未确认/缺失 fail；无 EDL skipped"

    # ------------------------------------------------------------------ 4
    def t_f11_pure():
        bench, eff = Q._seam_targets("within")
        assert bench == (0.05, 0.15) and eff == (0.05, 0.15), (bench, eff)
        bench, eff = Q._seam_targets("sentence", None)
        assert bench == (0.17, 0.30) and eff == (0.17, 0.30), (bench, eff)
        bench, eff = Q._seam_targets("sentence", 0.90)
        assert bench == (0.17, 0.30) and abs(eff[0] - 0.17) < 1e-9 and abs(eff[1] - 1.0) < 1e-9, (bench, eff)
        # 10ms 帧：语音 0.30–1.00 / 1.20–2.00，边界 1.10 -> 接缝 0.20s
        db = _synth_db(3.0, [(0.30, 1.00), (1.20, 2.00)], floor=-60.0, loud=-14.0)
        g = K.measure_seam_gap(db, 0.01, 1.10, threshold_db=-45.0)
        assert g is not None and abs(g["seam_s"] - 0.20) < 0.021, g
        assert abs(g["prev_end"] - 1.00) < 0.011 and abs(g["next_start"] - 1.20) < 0.011, g
        # 语音跨过边界（无静音）：接缝 0
        db2 = _synth_db(3.0, [(0.30, 2.00)], floor=-60.0, loud=-14.0)
        g2 = K.measure_seam_gap(db2, 0.01, 1.10, threshold_db=-45.0)
        assert g2 is not None and g2["seam_s"] == 0.0, g2
        # 回看窗口内没有语音 -> 测不到（None，不是 0）
        db3 = _synth_db(5.0, [(4.0, 4.8)], floor=-60.0, loud=-14.0)
        assert K.measure_seam_gap(db3, 0.01, 1.0, threshold_db=-45.0, lookback=0.5, lookahead=0.5) is None
        return "_seam_targets（句间/句内/pacing 放宽）与 measure_seam_gap 帧级度量正确"

    # ------------------------------------------------------------------ 5
    def t_f11_gate():
        if not _ffmpeg_ok():
            return "SKIP: ffmpeg 不可用，F11 真实音频用例跳过"
        with tempfile.TemporaryDirectory(prefix="f11g_") as td:
            td = Path(td)
            # 句间接缝 0.90s，旁白排轴 pacing gap = 0.90 -> 按 pacing 窗 [0.17,1.0] 通过
            speech = [(1.00, 2.00), (2.90, 3.90), (4.80, 5.80)]
            wav = _write_wav(td / "ok.wav", _synth_db(7.0, speech))
            tl = {"lead": 0.35, "tail": 0.55, "total": 8.0, "lines": [
                {"id": "l1", "start": 1.0, "end": 2.0, "shot_start": 0.0, "shot_end": 2.9},
                {"id": "l2", "start": 2.9, "end": 3.9, "shot_start": 2.9, "shot_end": 4.8},
                {"id": "l3", "start": 4.8, "end": 5.8, "shot_start": 4.8, "shot_end": 6.7},
            ]}
            r = Q.f11_seam_silence({}, td, wav, tl, {"shots": []}, {})
            assert r["status"] == "pass", r
            assert r["values"]["measured"] == 2 and r["values"]["out_of_target"] == 0, r["values"]
            assert all(abs(m["seam_s"] - 0.9) < 0.04 for m in r["values"]["seams"]), r["values"]["seams"]
            assert r["values"]["targets"]["sentence"] == [0.17, 0.3], r["values"]["targets"]
            # pacing gap 0.10（快剪）时目标域回到 benchmark [0.17, 0.30]；实测接缝 0.90 -> advisory fail
            tl_fast = {"lead": 0.05, "tail": 0.05, "total": 8.0, "lines": [
                {"id": "l1", "start": 0.45, "end": 2.0, "shot_start": 0.0, "shot_end": 2.05},
                {"id": "l2", "start": 2.15, "end": 3.65, "shot_start": 2.05, "shot_end": 3.7},
                {"id": "l3", "start": 3.8, "end": 5.3, "shot_start": 4.8, "shot_end": 5.35},
            ]}
            # 边界 2.05 处：语音 2.0 结束、2.9 才开始? 用实际语音判：边界 2.05 落在 [1.0,2.0] 与 [2.9,3.9] 之间 -> 0.90
            r2 = Q.f11_seam_silence({}, td, wav, tl_fast, {"shots": []}, {})
            assert r2["status"] == "fail", r2
            assert r2["values"]["measured"] >= 1 and r2["values"]["out_of_target"] >= 1, r2["values"]
            assert "advisory" in r2["detail"] and "0.17" in r2["detail"], r2["detail"]
            m0 = [m for m in r2["values"]["seams"] if m["i"] == 1][0]
            assert m0["benchmark_target"] == [0.17, 0.3] and m0["effective_target"] == [0.17, 0.3], m0
            assert not m0["ok"], m0
            # 句内接缝：边界 t=2.0 落在 l1 的 voice 区间 (1.0, 4.0) 内部 -> 目标 [0.05,0.15]；
            # 语音 1.85 结束、1.95 开始 -> 接缝 0.10s（句间语速的 0.10s 会 fail，句内则 pass）
            speech_w = [(0.50, 1.85), (1.95, 4.00), (5.00, 6.00)]
            wav_w = _write_wav(td / "within.wav", _synth_db(7.0, speech_w))
            tl_w = {"lead": 0.2, "tail": 0.2, "total": 6.5, "lines": [
                {"id": "l1", "start": 1.0, "end": 4.0, "shot_start": 0.0, "shot_end": 1.90},
                {"id": "l2", "start": 4.0, "end": 5.0, "shot_start": 1.90, "shot_end": 6.5},
            ]}
            rw = Q.f11_seam_silence({}, td, wav_w, tl_w, {"shots": []}, {})
            assert rw["status"] == "pass", rw
            mw = [m for m in rw["values"]["seams"] if m["i"] == 1][0]
            assert mw["kind"] == "within" and abs(mw["seam_s"] - 0.10) < 0.03, mw
            assert mw["effective_target"] == [0.05, 0.15], mw
            # 缺成片 / 单句 -> skipped
            rs1 = Q.f11_seam_silence({}, td, td / "nope.mp4", tl, {}, {})
            assert rs1["status"] == "skipped", rs1
            tl1 = {"lines": [{"id": "l1", "shot_start": 0.0}]}
            rs2 = Q.f11_seam_silence({}, td, wav, tl1, {}, {})
            assert rs2["status"] == "skipped", rs2
            # 全是纯静音（找不到语音边界）-> skipped
            wav_sil = _write_wav(td / "sil.wav", _synth_db(5.0, []))
            tl_sil = {"lines": [{"id": "a", "shot_start": 0.0}, {"id": "b", "shot_start": 2.0}]}
            rs3 = Q.f11_seam_silence({}, td, wav_sil, tl_sil, {}, {})
            assert rs3["status"] == "skipped" and "未测" in rs3["detail"], rs3
            return "句间/pacing 通过；快剪目标域下 0.90s 接缝 advisory fail；句内 0.10s 通过；缺件 skipped"

    # ------------------------------------------------------------------ 6
    def t_run_all_advisory_semantics():
        with tempfile.TemporaryDirectory(prefix="f10run_") as td:
            td = Path(td)
            foot, work, out, tl, edl = make_f10_world(td)
            out.write_bytes(b"fake")
            # 只留 F10/F11 两个门禁跑 run_all：F11 用当前 wav（接缝超目标）触发 advisory fail
            if _ffmpeg_ok():
                speech = [(0.50, 1.20), (1.30, 2.00), (2.90, 3.90)]
                wav = _write_wav(td / "film.wav", _synth_db(5.0, speech))
                out = wav
                tl = {"lead": 0.05, "tail": 0.05, "total": 5.0, "lines": [
                    {"id": "l1", "start": 0.45, "end": 1.2, "shot_start": 0.0, "shot_end": 1.25},
                    {"id": "l2", "start": 1.3, "end": 2.0, "shot_start": 1.25, "shot_end": 2.05},
                    {"id": "l3", "start": 2.9, "end": 3.9, "shot_start": 2.05, "shot_end": 3.95},
                ]}
            orig = (Q.GATES[:], Q.make_contact_sheet, Q.write_report, Q.filmkit.qa_report)
            tmp_gates = td / "gates"
            try:
                Q.GATES[:] = [Q.f10_footage_ledger, Q.f11_seam_silence]
                Q.make_contact_sheet = lambda *a, **k: str(td / "sheet.png")
                Q.filmkit.qa_report = lambda *a, **k: {"errors": [], "warnings": [], "loudness": {}}
                payload = Q.run_all(foot, work, out, tl, edl, strict=False)
                g = {x["gate"]: x for x in payload["gates"]}
                assert g["F10"]["status"] == "pass", g["F10"]
                assert payload.get("advisory_gates") == ["F11"] or "F11" in payload.get("advisory_gates", []), payload.get("advisory_gates")
                if _ffmpeg_ok():
                    assert g["F11"]["status"] == "fail", g["F11"]
                    # strict 不因 advisory fail 阻断（F10 通过、无其他失败）
                    payload2 = Q.run_all(foot, work, out, tl, edl, strict=True)
                    assert {x["gate"]: x for x in payload2["gates"]}["F11"]["status"] == "fail"
                    rep = (td / "QC-REPORT-footage.md").read_text(encoding="utf-8")
                    assert "（advisory）" in rep and "有条件通过" in rep, rep
                    assert "advisory" in rep, rep
                    # F10 fail 时 strict 仍然失败（新硬门禁语义不变）
                    bad = dict(edl, shots=[{"id": "s01", "source": "talk", "at": 0.0, "len": 2.0},
                                           {"id": "s02", "source": "talk", "at": 1.5, "len": 2.0}])
                    failed = False
                    try:
                        Q.run_all(foot, work, out, tl, bad, strict=True)
                    except SystemExit as e:
                        failed = "fail" in str(e) and "F10" not in str(e)
                    assert failed, "F10 fail 必须让 --strict-qa 失败"
                    return "F11 fail 时 strict 不阻断且报告写 advisory/有条件通过；F10 fail 仍阻断"
                return "F10 在 run_all 中 pass；F11 因缺 ffmpeg SKIP（未验证 advisory 报告）"
            finally:
                Q.GATES[:] = orig[0]
                Q.make_contact_sheet, Q.write_report, Q.filmkit.qa_report = orig[1], orig[2], orig[3]

    # ------------------------------------------------------------------ 7
    def t_cut_word_loss():
        words = [{"a": 0.0, "b": 0.4, "w": "大家"}, {"a": 0.4, "b": 0.8, "w": "好"},
                 {"a": 1.0, "b": 1.4, "w": "今天"}, {"a": 1.4, "b": 1.8, "w": "开始"}]
        # 切点 0.55 切进 "好" [0.4,0.8]（两侧都 >30ms）-> cut；镜头覆盖其余
        r = qaasr.cut_word_loss(words, shots=[{"at": 0.0, "len": 0.55}, {"at": 0.8, "len": 1.5}])
        assert r["checked"] is True and r["ok"] is False, r
        assert [c["word"] for c in r["words_cut"]] == ["好"], r["words_cut"]
        assert r["words_kept"] == 3 and len(r["words_dropped"]) == 0, r
        # 切点在词外（0.8 正好词尾）-> 不切词；第二句未进保留区 -> dropped 有 2 个，仍 ok
        r2 = qaasr.cut_word_loss(words, shots=[{"at": 0.0, "len": 0.8}])
        assert r2["checked"] and r2["ok"] is True and len(r2["words_dropped"]) == 2, r2
        # 首尾 30ms 内的贴边裁剪不算切词（0.42 切在 "好" 开头 20ms 处）
        r3 = qaasr.cut_word_loss(words, shots=[{"at": 0.0, "len": 0.42}, {"at": 0.42, "len": 2.0}])
        assert r3["checked"] and r3["ok"] is True, r3
        # keeps（roughcut 原片坐标）同样可用；空词表 -> checked=False, ok=None（未查 != 通过）
        r4 = qaasr.cut_word_loss(words, keeps=[{"a": 0.0, "b": 0.5}, {"a": 1.0, "b": 1.8}])
        assert r4["checked"] and not r4["ok"], r4
        r5 = qaasr.cut_word_loss([], shots=[{"at": 0, "len": 1}])
        assert r5["checked"] is False and r5["ok"] is None, r5
        # 汇总：transcript 目录 + roughcut keeps
        with tempfile.TemporaryDirectory(prefix="cwl_") as td:
            td = Path(td)
            trdir = td / "transcripts"
            trdir.mkdir()
            tr = {"source_id": "talk", "src": "talk.wav", "segs": [], "words": words}
            (trdir / "talk.json").write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")
            rc = {"sources": {"talk": {"dur": 2.0, "kept": 1.5}},
                  "keeps": [{"source": "talk", "a": 0.0, "b": 1.2}, {"source": "talk", "a": 1.4, "b": 1.8}]}
            res = qaasr.cut_word_loss_from_edl(None, trdir, roughcut=rc)
            assert res["checked"] and res["cut_words"] >= 1, res
            # CLI：--cut-word-loss --roughcut ... -> 默认退出 0（advisory），--strict 退出 1
            rc_path = td / "roughcut.json"
            rc_path.write_text(json.dumps(rc, ensure_ascii=False), encoding="utf-8")
            env = dict(__import__("os").environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            cmd = [sys.executable, str(SCRIPTS / "qaasr.py"), "--cut-word-loss",
                   "--roughcut", str(rc_path), "--transcripts", str(trdir)]
            p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
            assert p.returncode == 0, (p.stdout, p.stderr)
            assert "切点切词" in p.stdout and "ADVISORY" in p.stdout, p.stdout
            p2 = subprocess.run(cmd + ["--strict"], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
            assert p2.returncode == 1, (p2.stdout, p2.stderr)
        return "cut_word_loss 纯函数（切词/贴边豁免/丢词仅信息/空词表）+ roughcut 汇总 + CLI advisory/strict"

    for name, fn in (
        ("F10 哈希台账入账/换源/重入账", t_f10_ledger_baseline),
        ("F10 区间不重叠 + 图片豁免 + reuse_allow", t_f10_overlap),
        ("F10 词级不变量 + roughcut 一致性", t_f10_words_and_roughcut),
        ("F11 纯函数：目标域与接缝度量", t_f11_pure),
        ("F11 门禁：pacing/句内/超目标/skipped（ffmpeg）", t_f11_gate),
        ("run_all advisory 语义（strict 不升级 F11）", t_run_all_advisory_semantics),
        ("qaasr cut_word_loss + CLI", t_cut_word_loss),
    ):
        check(name, fn)

    n_pass = sum(1 for s, _, _ in results if s == "PASS")
    n_fail = len(results) - n_pass
    for st, name, detail in results:
        if st == "PASS":
            print("  PASS %-38s %s" % (name, detail if (VERBOSE or detail.startswith("SKIP")) else ""))
        else:
            print("  FAIL %-38s %s" % (name, detail))
    print("-" * 66)
    print("PASS %d / FAIL %d" % (n_pass, n_fail))
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
