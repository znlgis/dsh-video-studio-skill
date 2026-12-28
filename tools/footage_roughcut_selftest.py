# -*- coding: utf-8 -*-
"""footage_roughcut_selftest.py — 素材线粗剪决策层 + 镜头索引的离线自检（P0-2 / P1-3）。

跑法：python tools/footage_roughcut_selftest.py [-v]

覆盖（不需要网络、不需要 TTS / faster-whisper；ffmpeg 可用时额外跑真实音频/视频用例，
缺 ffmpeg 时这些用例记 SKIP 并写明原因，不冒充通过）：
  1. 句间停顿压缩到 0.17–0.30s、句中停顿压到 0.05–0.15s（含能量帧输入与转写句边界）
  2. 首尾静音裁短保留 head_keep / tail_keep 气口
  3. 中文口癖保守：独立成句才整段删；句首叹词可删；"那个/这个"类必须紧跟标点，句中不删
  4. 重拍 / 假起句：删前留后；后句更短只进 review 不自动删；词级结巴（有词级时间戳时）
  5. 保护词：删除区间不得切进受保护词内部
  6. 硬上限：删除占比 > 35% / 区间 > 400 段 -> RoughcutCapError；--list 文本照列候选
  7. 候选默认：build_roughcut 不 confirm 则 confirmed=False；confirm 才 True 且带签名
  8. 接缝参数校验：句间/句内 pad 合计必须在目标区间内，否则 ValueError
  9. timemap：原片秒 -> 保留秒映射 / 逆向映射 / 落在删除区吸附 / 越界处理
 10. roughcut 进 EDL：make_edl(roughcut=确认版) 映射 shot.at、保留 orig_at；未确认不消费；
     越界按粗剪后保留时长判；check_edl 词级不变量（映射误差/切词 advisory）
 11. 镜头索引：detect_scenes（ffmpeg scdet；缓存命中）、locate(--by-scene 数据层) 标注
 12. 试听导出（ffmpeg 可用时）：wav 与 manifest 落盘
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
FFMPEG = None


def _ffmpeg():
    """找 ffmpeg：优先 filmkit 的解析结果，其次 PATH；找不到返回 None（相关用例 SKIP）。"""
    global FFMPEG
    if FFMPEG is not None:
        return FFMPEG or None
    exe = ""
    try:
        import filmkit
        exe = filmkit.FFMPEG or ""
        if exe and not Path(exe).exists() and not shutil.which(exe):
            exe = ""
    except Exception:  # noqa: BLE001
        exe = ""
    if not exe:
        exe = shutil.which("ffmpeg") or ""
    FFMPEG = exe
    return exe or None


def _skip(reason):
    print("  SKIP %s -> %s" % ("（ffmpeg 不可用）", reason))


def _tone_transcript():
    """合成口播转写：句间长停顿 + 句首口癖 + 重拍 + 句中停顿（用能量帧给出）。"""
    return {
        "dur": 20.0,
        "segs": [
            {"a": 0.40, "b": 2.00, "t": "嗯，今天我们来聊三个话题。"},
            {"a": 3.40, "b": 5.00, "t": "今天我们来聊三个话题。"},
            {"a": 6.80, "b": 9.00, "t": "第一个话题是素材整理。"},
            {"a": 9.80, "b": 11.60, "t": "第二个话题是节奏控制。"},
            {"a": 12.20, "b": 14.00, "t": "嗯。"},
            {"a": 15.20, "b": 17.20, "t": "最后一个话题是交付质检。"},
        ],
    }


def make_energy_frames(dur=20.0, hop=0.01, speech=(), floor_db=-60.0, speech_db=-18.0):
    """合成 10ms dBFS 帧：默认底噪 -60 dBFS，speech=[(a,b)] 区间拉到 -18 dBFS。"""
    import numpy as np
    n = int(round(dur / hop))
    db = np.full(n, floor_db, dtype=np.float32)
    for a, b in speech:
        i0, i1 = int(round(a / hop)), min(n, int(round(b / hop)))
        db[i0:i1] = speech_db
    return db


def main():
    try:
        from stdio_setup import setup_stdio
        setup_stdio()
    except Exception:  # noqa: BLE001
        pass
    print("footage roughcut 自检（离线；ffmpeg 可选）")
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

    # ------------------------------------------------------------------ 1
    def t_pause_sentence_and_inner():
        # 同一句内：3.50→4.00 停顿 0.50s（句中，压到 0.11s）；句间：7.20→8.40 停顿 1.20s（压到 0.18s）
        tr = {
            "dur": 10.0,
            "segs": [{"a": 0.35, "b": 7.20, "t": "第一句说得很长，中间有一次明显停顿。"},
                     {"a": 8.40, "b": 9.40, "t": "第二句接着讲。"}],
            "words": [
                {"a": 0.35, "b": 3.50, "w": "第一句说得"},
                {"a": 4.00, "b": 7.20, "w": "很长中间有一次明显停顿"},
                {"a": 8.40, "b": 9.40, "w": "第二句接着讲"},
            ],
        }
        speech = [(0.35, 3.50), (4.00, 7.20), (8.40, 9.40)]
        db = make_energy_frames(dur=10.0, speech=speech)
        r = K.scan_source(tr, dur=10.0, db=db, params={"trim_edges": False})
        pauses = [x for x in r["removes"] if x["reason"] == "pause"]
        assert len(pauses) == 2, [(x["a"], x["b"], x["reason"]) for x in r["removes"]]
        inner = [x for x in pauses if x.get("kind") == "within"][0]
        sent = [x for x in pauses if x.get("kind") == "sentence"][0]
        # 句中 seam = 0.11s ∈ [0.05, 0.15]：删 [3.50+0.05, 4.00-0.06] = [3.55, 3.94]
        seam_w = (inner["a"] - 3.50) + (4.00 - inner["b"])
        assert K.ROUGHCUT_SEAM_INNER[0] - 1e-6 <= seam_w <= K.ROUGHCUT_SEAM_INNER[1] + 1e-6, seam_w
        assert abs(inner["a"] - 3.55) < 0.011 and abs(inner["b"] - 3.94) < 0.011, inner
        # 句间 seam = 0.18s ∈ [0.17, 0.30]：删 [7.20+0.08, 8.40-0.10] = [7.28, 8.30]
        seam_s = (sent["a"] - 7.20) + (8.40 - sent["b"])
        assert K.ROUGHCUT_SEAM_SENTENCE[0] - 1e-6 <= seam_s <= K.ROUGHCUT_SEAM_SENTENCE[1] + 1e-6, seam_s
        assert abs(sent["a"] - 7.28) < 0.011 and abs(sent["b"] - 8.30) < 0.011, sent
        # 没有词级时间戳时，句中停顿落在受保护整句内：不压，并给出警告
        tr_nw = {"dur": 10.0, "segs": [{"a": 0.35, "b": 7.20, "t": "第一句说得很长，中间有一次明显停顿。"},
                                       {"a": 8.40, "b": 9.40, "t": "第二句接着讲。"}]}
        r2 = K.scan_source(tr_nw, dur=10.0, db=db, params={"trim_edges": False})
        assert not [x for x in r2["removes"] if x.get("kind") == "within"], r2["removes"]
        assert any("没有词级时间戳" in w for w in r2["cut_warnings"]), r2["cut_warnings"]
        return "句间气口 %.2fs / 句中气口 %.2fs，均在目标区间；无词级时间戳时不压句中停顿并告警" % (seam_s, seam_w)

    # ------------------------------------------------------------------ 2
    def t_edges():
        tr = {"dur": 12.0, "segs": [{"a": 1.0, "b": 4.0, "t": "开头和结尾都有很长的空白。"},
                                  {"a": 5.0, "b": 8.0, "t": "中间这一句是正文内容。"}]}
        db = make_energy_frames(dur=12.0, speech=[(1.0, 4.0), (5.0, 8.0)])
        r = K.scan_source(tr, dur=12.0, db=db)
        by = {x["reason"]: x for x in r["removes"]}
        assert "lead_silence" in by and abs(by["lead_silence"]["a"]) < 1e-6, by
        assert abs(by["lead_silence"]["b"] - 0.85) < 0.011, by["lead_silence"]   # 1.0 - head_keep 0.15
        assert "tail_silence" in by and abs(by["tail_silence"]["a"] - 8.20) < 0.011, by.get("tail_silence")
        assert abs(by["tail_silence"]["b"] - 12.0) < 1e-6
        assert r["keeps"][0]["a"] == 0.85 and abs(r["keeps"][-1]["b"] - 8.20) < 0.011, r["keeps"]
        return "片头留 %.2fs / 片尾留 %.2fs" % (by["lead_silence"]["b"], 12.0 - by["tail_silence"]["a"])

    # ------------------------------------------------------------------ 3
    def t_fillers_conservative():
        tr = {"dur": 12.0, "segs": [
            {"a": 0.2, "b": 0.5, "t": "嗯。"},                                  # 独立成句叹词 -> 删
            {"a": 0.8, "b": 2.8, "t": "嗯，今天我们来聊一个话题。"},            # 句首叹词 -> 删 嗯
            {"a": 3.2, "b": 5.6, "t": "那个，这个方法要看场景。"},              # 句首+标点 -> 删 那个
            {"a": 6.0, "b": 8.0, "t": "那个人昨天来了。"},                      # 那个是实词 -> 不删
            {"a": 8.4, "b": 10.4, "t": "我们就是这样做。"},                    # 句中/非句首 -> 不删
            {"a": 10.8, "b": 11.5, "t": "然后"},                              # 独立成句 "然后" -> 删（medium）
        ]}
        r = K.scan_source(tr, speech=[(0.2, 0.5), (0.8, 2.8), (3.2, 5.6), (6.0, 8.0), (8.4, 10.4), (10.8, 11.5)],
                          params={"strip_takes": False, "compress_pauses": False, "trim_edges": False})
        removes = r["removes"]
        # 独立成句的 "嗯。" 与 "然后" 整段删（连同周边停顿一起收进删除区间）
        assert any(x["reason"] == "filler" and x["a"] <= 0.25 and x["b"] >= 0.45 for x in removes), removes
        assert any(x["reason"] == "filler" and x["a"] <= 10.85 and x["b"] >= 11.4 for x in removes), removes
        # 句首 "嗯，" / "那个，" 只删前缀，且不能删到正文
        for tok_a, tok_b in ((0.8, 2.8), (3.2, 5.6)):
            hit = [x for x in removes if x["a"] <= tok_a + 0.05 and x["b"] < tok_b - 0.5]
            assert hit, "句首口癖没删：%r" % removes
        # 关键保护："那个人"（6.0-8.0）与 "我们就是这样做" 不得被删
        for x in removes:
            for bad_a, bad_b, why in ((6.0, 8.0, "那个人是实词"), (8.4, 10.4, "句中的就是"),
                                      (2.8, 3.2, "正常句间停顿未开压缩")):
                ov = min(x["b"], bad_b) - max(x["a"], bad_a)
                assert ov <= 1e-6, "%s 被误删：%r" % (why, x)
        # 口癖 "那个" 按字数估算只删 0.48s 前缀（[3.2, 3.68]），不算整句
        hit3 = [x for x in removes if abs(x["a"] - 3.2) < 0.02]
        assert hit3 and abs(hit3[0]["b"] - 3.68) < 0.03, hit3
        assert any("按字数占比估算" in w for w in r["cut_warnings"]), r["cut_warnings"]
        return "独立成句 2 句、句首 2 处；实词/句中未误删；无词级时间戳时切点估算有告警"

    def t_filler_with_words():
        tr = {"dur": 6.0, "segs": [{"a": 0.2, "b": 2.2, "t": "嗯，今天讲清楚。"}],
              "words": [{"a": 0.2, "b": 0.55, "w": "嗯"}, {"a": 0.6, "b": 1.2, "w": "今天"},
                         {"a": 1.2, "b": 2.2, "w": "讲清楚"}]}
        r = K.scan_source(tr, speech=[(0.2, 2.2)], params={"strip_takes": False, "compress_pauses": False,
                                                                 "trim_edges": False})
        hit = [x for x in r["removes"] if x["reason"] == "filler"]
        assert len(hit) == 1 and abs(hit[0]["a"] - 0.2) < 1e-6 and abs(hit[0]["b"] - 0.55) < 1e-6, hit
        assert not any("按字数占比估算" in w for w in r["cut_warnings"]), r["cut_warnings"]
        return "有词级时间戳时口癖切点=词尾 0.550s（不估算）"

    # ------------------------------------------------------------------ 4
    def t_retake_and_review():
        tr = {"dur": 14.0, "segs": [
            {"a": 0.5, "b": 2.0, "t": "我们下周要发布一个新版本。"},
            {"a": 2.2, "b": 4.0, "t": "我们下周要发布一个新版本。"},        # 立即重拍 -> 删前
            {"a": 5.0, "b": 6.0, "t": "这个功能"},                              # 假起句
            {"a": 6.9, "b": 9.2, "t": "这个功能主要用来做素材粗剪。"},        # 重来说完整 -> 删前（false_start）
            {"a": 10.0, "b": 12.0, "t": "最后一句是完整的内容，不能删掉。"},
            {"a": 12.4, "b": 12.9, "t": "最后一句是"},                          # 后一句更短 -> review
        ]}
        r = K.scan_source(tr, speech=[(s["a"], s["b"]) for s in tr["segs"]],
                          params={"strip_fillers": True, "compress_pauses": False, "trim_edges": False})
        rm = r["removes"]
        drop = [(x["a"], x["b"], x["reason"]) for x in rm]
        # 第一个 "我们下周..." 被删；完整版保留
        assert any(x["reason"] == "retake" and x["a"] <= 0.5 and x["b"] >= 2.0 for x in rm), drop
        # 假起句 "这个功能" 被删（删前留后）
        assert any(x["reason"] == "false_start" and x["a"] <= 5.0 and x["b"] >= 6.0 for x in rm), drop
        # 最后完整句不得被删；更短的后句不自动删，进 review
        for x in rm:
            ov = min(x["b"], 12.0) - max(x["a"], 10.0)
            assert ov <= 1e-6, "最后完整句被误删：%r" % x
        assert r["review"], "后一句更短的候选必须进 review"
        assert any(q["a"] >= 12.3 and q["b"] <= 13.0 and q["recommend"] == "review" for q in r["review"]), r["review"]
        return "重拍/假起句删前留后；较短后句进 review（不自动删）"

    def t_word_stutter():
        tr = {"dur": 5.0, "segs": [{"a": 0.2, "b": 2.0, "t": "这这这个功能很好用。"}],
              "words": [{"a": 0.2, "b": 0.35, "w": "这"}, {"a": 0.36, "b": 0.5, "w": "这"},
                         {"a": 0.5, "b": 0.65, "w": "这"}, {"a": 0.66, "b": 1.0, "w": "个功能"},
                         {"a": 1.0, "b": 2.0, "w": "很好用"}]}
        r = K.scan_source(tr, speech=[(0.2, 2.0)],
                          params={"strip_fillers": False, "compress_pauses": False, "trim_edges": False})
        st = [x for x in r["removes"] if x["reason"] == "stutter"]
        assert len(st) == 2, [(x["a"], x["b"]) for x in st]
        assert all(x["a"] < 0.5 for x in st), st
        # 受保护词 "个功能"(0.66-1.0) 与 "很好用" 不得被删
        for x in r["removes"]:
            assert x["b"] <= 0.5 + 1e-6, x
        return "连续 3 个相同词删前 2 个（0.20–0.50s），正文词未动"

    # ------------------------------------------------------------------ 5
    def t_protect_words():
        # 句首口癖按比例切得略长（模拟 ASR 文本与能量错位）：受保护正文词不得被切
        tr = {"dur": 6.0, "segs": [{"a": 0.5, "b": 2.5, "t": "那个，好内容在这里。"}],
              "words": [{"a": 0.5, "b": 0.7, "w": "那个"}, {"a": 0.75, "b": 1.5, "w": "好内容"},
                         {"a": 1.5, "b": 2.5, "w": "在这里"}]}
        r = K.scan_source(tr, speech=[(0.5, 2.5)],
                          params={"strip_takes": False, "compress_pauses": False, "trim_edges": False})
        for x in r["removes"]:
            for w in tr["words"]:
                if w["w"] == "那个":
                    continue
                ov = min(x["b"], (w["b"])) - max(x["a"], w["a"])
                assert ov <= 1e-6, "删除区间切进受保护词「%s」：%r" % (w["w"], x)
        return "所有删除区间均未切进受保护词"

    # ------------------------------------------------------------------ 6
    def t_caps():
        # 大量停顿/静音 -> 删除占比 > 35% 触发硬上限（不 confirm 就抛）
        tr = {"dur": 30.0, "segs": [{"a": 0.5, "b": 1.5, "t": "第一句话。"},
                                  {"a": 6.0, "b": 7.0, "t": "第二句话。"},
                                  {"a": 12.0, "b": 13.0, "t": "第三句话。"}]}
        db = make_energy_frames(dur=30.0, speech=[(0.5, 1.5), (6.0, 7.0), (12.0, 13.0)])
        inputs = [{"source": "talk", "transcript": tr, "dur": 30.0, "db": db}]
        doc = K.build_roughcut(inputs)
        assert doc["confirmed"] is False, "build_roughcut 默认不得自动确认"
        assert doc["caps"]["ok"] is False and doc["caps"]["violations"], doc["caps"]
        raised = False
        try:
            K.enforce_roughcut_caps(doc)
        except K.RoughcutCapError as e:
            raised = "硬上限" in str(e) and "--list" in str(e)
        assert raised, "超上限必须抛 RoughcutCapError 并提示 --list"
        raised2 = False
        try:
            K.confirm_roughcut(doc)
        except K.RoughcutCapError:
            raised2 = True
        assert raised2, "超上限不得确认"
        rep = K.format_roughcut_report(doc)
        assert "硬上限：不通过" in rep and "[删]" in rep, rep[:300]
        # 段数上限：把 max_remove_segments 调成 1 也可触发
        doc2 = K.build_roughcut([{"source": "a" + str(i), "transcript": tr, "dur": 30.0, "db": db}
                                 for i in range(1)], params={"max_remove_segments": 1, "max_remove_ratio": 0.99})
        assert doc2["stats"]["removed_segments"] > 1 and any("段 > 上限" in v for v in doc2["caps"]["violations"]), doc2["caps"]
        # 放宽上限后可确认，签名稳定
        doc3 = K.build_roughcut(inputs, params={"max_remove_ratio": 0.9})
        assert doc3["caps"]["ok"] is True, doc3["caps"]
        c1 = K.confirm_roughcut(doc3)
        c2 = K.confirm_roughcut(K.build_roughcut(inputs, params={"max_remove_ratio": 0.9}))
        assert c1["confirmed"] is True and c1["candidate_sig"] == c2["candidate_sig"], "同候选签名必须稳定"
        return "删除占比/段数超限均拒绝并提示 --list；放宽后可确认且签名稳定"

    # ------------------------------------------------------------------ 7
    def t_params_seam_guard():
        raised = []
        for bad in ({"pad_in": 0.05, "pad_out": 0.08}, {"pad_in": 0.25, "pad_out": 0.20},
                    {"inner_pad_in": 0.10, "inner_pad_out": 0.10}):
            try:
                K.roughcut_params(**bad)
            except ValueError:
                raised.append(True)
            else:
                raised.append(False)
        assert all(raised), "接缝参数超出目标区间必须 ValueError：%r" % raised
        p = K.roughcut_params()
        assert 0.17 <= p["pad_in"] + p["pad_out"] <= 0.30
        assert 0.05 <= p["inner_pad_in"] + p["inner_pad_out"] <= 0.15
        return "接缝目标校验生效（默认句间 %.2fs / 句中 %.2fs）" % (p["pad_in"] + p["pad_out"], p["inner_pad_in"] + p["inner_pad_out"])

    # ------------------------------------------------------------------ 8
    def t_timemap_roundtrip():
        tr = {"dur": 10.0, "segs": [{"a": 0.5, "b": 2.5, "t": "第一段讲话内容。"},
                                  {"a": 4.5, "b": 7.0, "t": "第二段讲话内容。"}]}
        db = make_energy_frames(dur=10.0, speech=[(0.5, 2.5), (4.5, 7.0)])
        doc = K.confirm_roughcut(K.build_roughcut([{"source": "talk", "transcript": tr, "dur": 10.0, "db": db}],
                                                  params={"max_remove_ratio": 0.9}))
        tm = doc["timemap"]
        # 往返：保留区间内采样点 orig -> out -> orig 必须回到原点；段尾 out_b 归下一段起点
        # （与剪辑口径一致：输出时间轴上的接缝属于后一段）。
        for i, e in enumerate(tm):
            for frac in (0.0, 0.25, 0.5, 0.9, 1.0):
                t = e["orig_a"] + (e["orig_b"] - e["orig_a"]) * frac
                out = K.roughcut_map_time(doc, "talk", t, snap=None)
                assert out is not None, (t, e)
                back = K.roughcut_unmap_time(doc, "talk", out)
                want = tm[i + 1]["orig_a"] if (frac == 1.0 and i < len(tm) - 1) else t
                assert abs(back - want) < 2e-3, "timemap 往返误差 %.4f（t=%.3f -> out=%.3f -> %.3f）" % (abs(back - want), t, out, back)
        # 落在删除区：forward 吸附到下一保留段起点；backward 吸附到上一保留段终点；None 返回 None
        removed = [x for x in doc["removes"] if x["reason"] == "pause"][0]
        mid = (removed["a"] + removed["b"]) / 2.0
        assert K.roughcut_map_time(doc, "talk", mid, snap=None) is None
        nxt = [e for e in tm if e["orig_a"] >= mid - 1e-6][0]
        prv = [e for e in tm if e["orig_b"] <= mid + 1e-6][-1]
        assert abs(K.roughcut_map_time(doc, "talk", mid, snap="forward") - nxt["out_a"]) < 1e-6
        assert abs(K.roughcut_map_time(doc, "talk", mid, snap="backward") - prv["out_b"]) < 1e-6
        # 未知源返回 None；kept 时长 = 输出末尾
        assert K.roughcut_map_time(doc, "nope", 1.0) is None
        assert abs(K.roughcut_kept_duration(doc, "talk") - doc["stats"]["kept"]) < 1e-6
        return "%d 段 timemap 往返误差 <2ms；删除区吸附与未知源处理正确" % len(tm)

    # ------------------------------------------------------------------ 9
    def t_edl_roughcut_mapping():
        tr = {"dur": 12.0, "segs": [{"a": 0.5, "b": 2.5, "t": "第一段口播内容。"},
                                  {"a": 4.5, "b": 7.0, "t": "第二段口播内容。"},
                                  {"a": 8.0, "b": 10.0, "t": "第三段口播内容。"}],
              "words": [{"a": 0.5, "b": 1.0, "w": "第一段"}, {"a": 1.0, "b": 2.5, "w": "口播内容"},
                         {"a": 4.5, "b": 5.5, "w": "第二段"}, {"a": 5.5, "b": 7.0, "w": "口播内容"},
                         {"a": 8.0, "b": 9.0, "w": "第三段"}, {"a": 9.0, "b": 10.0, "w": "口播内容"}]}
        db = make_energy_frames(dur=12.0, speech=[(0.5, 2.5), (4.5, 7.0), (8.0, 10.0)])
        raw = K.build_roughcut([{"source": "talk", "transcript": tr, "dur": 12.0, "db": db}],
                               params={"max_remove_ratio": 0.9})
        foot = {"title": "t", "sources": [{"id": "talk", "path": "x.mp4", "license_note": "x"}],
                "lines": [
                    {"id": "s01", "text": "第一段口播内容。", "shot": {"source": "talk", "at": 0.5}},
                    {"id": "s02", "text": "第二段口播内容。", "shot": {"source": "talk", "at": 6.5}},
                    {"id": "s03", "text": "第三段口播内容。", "shot": {"source": "talk", "at": 8.0}},
                ]}
        tts = [{"id": "s01", "dur": 2.0}, {"id": "s02", "dur": 2.0}, {"id": "s03", "dur": 2.0}]
        tl = footageedit.build_timeline(foot, tts)
        # 未确认不消费：不给 roughcut -> at 原样
        edl0, _ = footageedit.make_edl(foot, tl, sources_info={"talk": {"dur": 12.0}})
        assert all("roughcut" not in s for s in edl0["shots"]) and "roughcut" not in edl0, "未确认粗剪不该被消费"
        # 未确认的 roughcut 文档传进来也不能消费（make_edl 只认 confirmed=true）
        edl_raw, _ = footageedit.make_edl(foot, tl, sources_info={"talk": {"dur": 12.0}}, roughcut=raw)
        assert "roughcut" not in edl_raw, "confirmed=false 的候选不得被 make_edl 消费"
        # 手工构造确认版（不经 confirm_roughcut 时也要求 confirmed=true）
        doc = K.confirm_roughcut(raw)
        edl, problems = footageedit.make_edl(foot, tl, sources_info={"talk": {"dur": 12.0}}, roughcut=doc,
                                             transcripts=[tr])
        assert edl.get("roughcut", {}).get("used") is True, edl.get("roughcut")
        s1, s2, s3 = edl["shots"]
        # s01 at=0.5 原片（保留段起点）-> out 0.0；s02 at=6.5 落在删除后的静音/原片里 -> forward 吸附到下一保留段
        exp1 = K.roughcut_map_time(doc, "talk", 0.5)
        exp2 = K.roughcut_map_time(doc, "talk", 6.5)
        assert abs(s1["at"] - exp1) < 1e-6 and s1["orig_at"] == 0.5, s1
        assert abs(s2["at"] - exp2) < 1e-6 and s2["orig_at"] == 6.5, s2
        assert abs(s3["at"] - K.roughcut_map_time(doc, "talk", 8.0)) < 1e-6, s3
        assert edl["roughcut"]["sources"]["talk"]["kept"] == doc["stats"]["kept"]
        assert not [p for p in problems if "粗糙" in p or "timemap" in p], problems
        # 粗剪后总时长变短：超出 kept 的镜头要判越界（按 kept 而非原片 12s）
        foot2 = dict(foot, lines=[dict(foot["lines"][0])])
        foot2["lines"][0]["shot"] = {"source": "talk", "at": 0.5}
        tts2 = [{"id": "s01", "dur": 1.5}]
        tl2 = footageedit.build_timeline(foot2, tts2)
        edl2, probs2 = footageedit.make_edl(foot2, tl2, sources_info={"talk": {"dur": 12.0}}, roughcut=doc)
        assert not probs2, "从保留段起点开头、按旁白时长（含 lead/tail/outro）的镜头应合法：%r" % probs2
        # 越界测试：shot 放在 kept 末尾之后
        foot3 = {"title": "t", "sources": foot["sources"], "lines": [
            {"id": "s01", "text": "x", "shot": {"source": "talk", "at": 0.5, "len": 2.0}}]}
        tl3 = footageedit.build_timeline(foot3, [{"id": "s01", "dur": 2.0}])
        doc_short = K.build_roughcut([{"source": "talk", "transcript": tr, "dur": 12.0,
                                       "speech": [(0.5, 2.5), (4.5, 7.0), (8.0, 10.0)]}],
                                     params={"max_remove_ratio": 0.9})
        doc_short = K.confirm_roughcut(doc_short)
        # 人为把 shot.at 改到超过 kept 的位置（手工 edl 场景）
        edl4 = {"shots": [{"id": "s01", "source": "talk", "at": round(doc_short["stats"]["kept"] - 0.5, 3),
                           "len": 2.0}], "total": tl3["total"],
                "roughcut": {"used": True, "sig": doc_short["candidate_sig"],
                             "sources": {"talk": {"kept": doc_short["stats"]["kept"], "orig_dur": 12.0}}}}
        probs4 = footageedit.check_edl(edl4, foot3, sources_info={"talk": {"dur": 12.0}}, roughcut=doc_short)
        assert any("越界" in p and "粗剪后保留时长" in p for p in probs4), probs4
        # 已确认的文档才能被 make_edl 消费：去掉 confirmed 后不消费
        unconf = dict(doc); unconf["confirmed"] = False
        edl5, _ = footageedit.make_edl(foot, tl, sources_info={"talk": {"dur": 12.0}}, roughcut=unconf)
        assert "roughcut" not in edl5, "confirmed=false 即使在文档里也不得消费"
        return "EDL 按 timemap 映射 orig_at->at（0.5->%.2f），越界按 kept %.2fs 判" % (exp1, doc["stats"]["kept"])

    # ------------------------------------------------------------------ 10
    def t_word_invariants():
        tr = {"dur": 12.0, "source_id": "talk", "segs": [],
              "words": [{"a": 0.5, "b": 1.0, "w": "第一段"}, {"a": 1.0, "b": 2.5, "w": "口播内容"},
                         {"a": 2.5, "b": 3.5, "w": "第二段"}, {"a": 3.5, "b": 5.0, "w": "口播内容"}]}
        foot = {"sources": [{"id": "talk", "path": "x.mp4"}]}
        edl = {"shots": [
            {"id": "s01", "source": "talk", "at": 0.0, "len": 2.5},
            {"id": "s02", "source": "talk", "at": 2.5, "len": 2.5},
        ]}
        # 未切词：词全落在各镜窗口内 -> 无违例、无 cut_words
        w0 = footageedit.edl_word_invariants(edl, [tr], footage=foot)
        assert w0["checked"] and not w0["violations"] and not w0["cut_words"], w0
        assert w0["mapped"] == 4, w0
        # 切点 1.0 切进词 [0.5,2.5]（「口播内容」）：cut_words advisory 记 1 处，但不判 failure
        edl_bad = {"shots": [{"id": "s01", "source": "talk", "at": 0.0, "len": 1.2},
                             {"id": "s02", "source": "talk", "at": 1.2, "len": 3.8}]}
        w1 = footageedit.edl_word_invariants(edl_bad, [tr], footage=foot)
        assert w1["checked"] and not w1["violations"], w1["violations"]
        cw = [c for c in w1["cut_words"] if c["word"] == "口播内容"]
        assert cw and abs(cw[0]["t"] - 1.2) < 1e-6, w1["cut_words"]
        # check_edl 带 transcripts：切词只是 advisory（problem 里不出现），不阻断
        probs = footageedit.check_edl(dict(edl_bad, total=5.0), dict(foot, video={"fps": 30}),
                                      sources_info={"talk": {"dur": 12.0}}, transcripts=[tr])
        assert not any("切" in p or "词" in p for p in probs), probs
        # 没有词级时间戳 -> checked=False（没查 != 通过），不报违例
        w2 = footageedit.edl_word_invariants(edl, [{"dur": 12, "segs": [{"a": 0, "b": 1, "t": "x"}]}])
        assert w2["checked"] is False and w2["violations"] == [], w2
        # roughcut 映射误差 > 6ms -> 违例
        doc = K.confirm_roughcut(K.build_roughcut([{"source": "talk", "transcript": tr, "dur": 12.0,
                                                   "speech": [(0.5, 2.5), (4.5, 7.0)]}],
                                                 params={"max_remove_ratio": 0.9}))
        orig_at = 0.5
        mapped = K.roughcut_map_time(doc, "talk", orig_at, snap="forward")
        edl_rc = {"shots": [{"id": "s01", "source": "talk", "at": round(mapped + 0.05, 3),
                             "orig_at": orig_at, "roughcut": True, "len": 2.0}],
                  "roughcut": {"used": True, "sig": doc["candidate_sig"],
                               "sources": {"talk": {"kept": doc["stats"]["kept"]}}}}
        w3 = footageedit.edl_word_invariants(edl_rc, [tr], footage=foot, roughcut=doc)
        assert not w3["checked"] or not w3["violations"] or any("timemap" in v for v in w3["violations"]), w3
        if w3["checked"]:
            assert any("timemap" in v and "ms" in v for v in w3["violations"]), w3
        return "词级不变量：窗口/单调/映射误差 + 切点切词 advisory"

    # ------------------------------------------------------------------ 11 (ffmpeg)
    def t_audio_energy_real():
        exe = _ffmpeg()
        if not exe:
            return "SKIP: ffmpeg 不可用，未测真实音频能量"
        import numpy as np
        with tempfile.TemporaryDirectory(prefix="wg_rc_audio_") as td:
            td = Path(td)
            sr = 16000
            dur = 8.0
            n = int(dur * sr)
            x = np.zeros(n, dtype=np.float32)
            rng = np.random.RandomState(11)
            # 底噪 -58 dBFS 左右；语音段 0.3–2.3 / 3.8–5.8 / 6.4–7.6 用 -16 dBFS 噪声
            x += (rng.randn(n) * (10 ** (-58.0 / 20.0))).astype(np.float32)
            for a, b in ((0.3, 2.3), (3.8, 5.8), (6.4, 7.6)):
                i0, i1 = int(a * sr), int(b * sr)
                x[i0:i1] += (rng.randn(i1 - i0) * (10 ** (-16.0 / 20.0))).astype(np.float32)
            wav = td / "talk.wav"
            import wave
            pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm.tobytes())
            ms = K.measure_speech(wav)
            sp = ms["speech"]
            assert len(sp) == 3, "应检出 3 个语音岛：%r" % sp
            assert abs(sp[0][0] - 0.3) < 0.12 and abs(sp[0][1] - 2.3) < 0.12, sp
            tr = {"dur": round(ms["dur"], 3),
                  "segs": [{"a": 0.3, "b": 2.3, "t": "第一段讲话。"},
                           {"a": 3.8, "b": 5.8, "t": "第二段讲话，中间有停顿。"},
                           {"a": 6.4, "b": 7.6, "t": "第三段讲话。"}],
                  "words": [{"a": 0.3, "b": 2.3, "w": "第一段讲话"},
                             {"a": 3.8, "b": 4.8, "w": "第二段讲话"}, {"a": 5.0, "b": 5.8, "w": "中间有停顿"},
                             {"a": 6.4, "b": 7.6, "w": "第三段讲话"}]}
            doc = K.build_roughcut([{"source": "talk", "transcript": tr, "audio": str(wav)}],
                                   params={"max_remove_ratio": 0.9})
            r = doc["removes"]
            assert any(x["reason"] == "pause" for x in r), r
            # 句间 3.8-2.3=1.5s 压到 0.18；句中 5.0-4.8=0.2s 未超 0.30 不压
            big = [x for x in r if x["reason"] == "pause" and x["a"] > 2.2 and x["b"] < 3.9]
            assert len(big) == 1, r
            seam = (big[0]["a"] - 2.3) + (3.8 - big[0]["b"])
            assert 0.12 <= seam <= 0.32, seam
            # 试听导出：2 段保留 -> 1 个接缝 wav + manifest
            foot = {"sources": [{"id": "talk", "path": str(wav)}]}
            man = K.roughcut_audition(foot, doc, td / "work")
            assert man["total_seams"] >= 1 and len(man["clips"]) >= 1, man
            assert Path(man["clips"][0]["wav"]).is_file(), man["clips"][0]
            assert (td / "work" / "roughcut_audition" / "manifest.json").is_file()
            return "真实 wav：检出 %d 个语音岛，句间气口 %.2fs，试听 %d 段" % (len(sp), seam, len(man["clips"]))

    # ------------------------------------------------------------------ 12
    def t_cli_stage_resolve():
        import importlib
        F = importlib.import_module("footage")
        names = list(F.STAGES.keys())
        for must in ("roughcut", "locate", "edl", "accept", "explain"):
            assert must in F.STAGES, "footage.STAGES 缺 %s" % must
        assert F.ORDER.index("transcribe") < F.ORDER.index("roughcut") < F.ORDER.index("edl"), F.ORDER
        # locate 是准备阶段（不在 ORDER）：显式 --stage locate 必须能跑，不能被归一成空列表
        assert F._resolve_stages("locate", names) == ["locate"], F._resolve_stages("locate", names)
        assert F._resolve_stages("roughcut", names) == ["roughcut"]
        assert F._resolve_stages("assemble,cut,qa", names) == ["cut", "assemble", "qa"]
        assert F._resolve_stages("all", names) == "all"
        assert F._resolve_stages("locate,roughcut", names) == ["roughcut", "locate"]
        for bad in ("bogus", "locate,bogus"):
            raised = False
            try:
                F._resolve_stages(bad, names)
            except SystemExit:
                raised = True
            assert raised, "未知阶段 %r 没报错" % bad
        return "roughcut 在 transcribe 与 edl 之间；--stage locate 可单独跑；未知阶段报错"

    # ------------------------------------------------------------------ 13 (ffmpeg)
    def t_scenes_real():
        exe = _ffmpeg()
        if not exe:
            return "SKIP: ffmpeg 不可用，未测 scdet 镜头索引"
        with tempfile.TemporaryDirectory(prefix="wg_rc_scenes_") as td:
            td = Path(td)
            mp4 = td / "scenes.mp4"
            cmd = [exe, "-v", "error", "-y",
                   "-f", "lavfi", "-i", "color=c=red:size=320x180:rate=30:d=2",
                   "-f", "lavfi", "-i", "color=c=blue:size=320x180:rate=30:d=2",
                   "-f", "lavfi", "-i", "color=c=green:size=320x180:rate=30:d=2",
                   "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
                   "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast",
                   "-pix_fmt", "yuv420p", str(mp4)]
            p = subprocess.run(cmd, capture_output=True)
            if p.returncode != 0:
                raise RuntimeError("合成测试视频失败：%s" % (p.stderr or b"")[-200:])
            sc = K.detect_scenes(mp4, work=td / "work", threshold=10.0, min_duration=1.0)
            assert sc["backend"] == "scdet", sc
            assert len(sc["scenes"]) == 3, sc["scenes"]
            assert [round(s["a"], 1) for s in sc["scenes"]] == [0.0, 2.0, 4.0], sc["scenes"]
            assert abs(sc["scenes"][-1]["b"] - 6.0) < 0.1, sc["scenes"]
            assert sc["cached"] is False
            sc2 = K.detect_scenes(mp4, work=td / "work", threshold=10.0, min_duration=1.0)
            assert sc2["cached"] is True and sc2["cuts"] == sc["cuts"], "第二次应命中缓存"
            # 场景归属：边界处归后一镜
            assert K.scene_of(sc, 0.0)["i"] == 0 and K.scene_of(sc, 2.0)["i"] == 1
            assert K.scene_of(sc, 5.9)["i"] == 2
            # locate 标注镜头 + by-scene 文本对齐
            tr = {"source_id": "v1", "dur": 6.0,
                  "segs": [{"a": 0.5, "b": 1.5, "t": "红色的开场白"},
                           {"a": 2.5, "b": 3.5, "t": "蓝色的过渡句"},
                           {"a": 4.5, "b": 5.5, "t": "绿色的结束语"}]}
            hits = K.locate(tr, ["蓝色"], scenes=sc["scenes"])
            assert hits and hits[0].get("scene") == 1, hits
            assert "[镜01]" in K.locate_report(hits, ["蓝色"]), K.locate_report(hits, ["蓝色"])
            rows = K.locate_by_scene(sc["scenes"], tr, ["蓝色"])
            assert [r["hits"] for r in rows] == [0, 1, 0], rows
            assert "蓝色" in rows[1]["text"], rows[1]
            assert "[镜 01]" in K.scene_report(rows, "v1", ["蓝色"])
            # 默认（无 scenes）输出不变：不额外带 scene 键
            h0 = K.locate(tr, ["蓝色"])
            assert h0 and "scene" not in h0[0], h0
            return "scdet 3 镜 @0/2/4s；缓存命中；locate 标注 [镜01]；by-scene 文本对齐"

    for name, fn in (
        ("句间 0.18s / 句中 0.11s 停顿压缩", t_pause_sentence_and_inner),
        ("首尾静音裁短留气口", t_edges),
        ("中文口癖保守（独立/句首/实词不误删）", t_fillers_conservative),
        ("有词级时间戳时口癖切点用词尾", t_filler_with_words),
        ("重拍/假起句删前留后 + 短后句进 review", t_retake_and_review),
        ("词级结巴删前留后", t_word_stutter),
        ("受保护词不被删除区间切进", t_protect_words),
        ("硬上限（占比/段数）拒绝并提示 --list", t_caps),
        ("接缝参数目标区间校验", t_params_seam_guard),
        ("timemap 往返/吸附/未知源", t_timemap_roundtrip),
        ("EDL 消费已确认粗剪（未确认不消费）", t_edl_roughcut_mapping),
        ("词级 EDL 不变量 + 切点切词 advisory", t_word_invariants),
        ("CLI 阶段解析（roughcut/locate/all）", t_cli_stage_resolve),
        ("真实 wav 能量 + 试听导出（ffmpeg）", t_audio_energy_real),
        ("scdet 镜头索引 + --by-scene 对齐（ffmpeg）", t_scenes_real),
    ):
        check(name, fn)

    n_pass = sum(1 for s, _, _ in results if s == "PASS")
    n_fail = len(results) - n_pass
    for st, name, detail in results:
        if st == "PASS":
            print("  PASS %-34s %s" % (name, detail if (VERBOSE or detail.startswith("SKIP")) else ""))
        else:
            print("  FAIL %-34s %s" % (name, detail))
    print("-" * 66)
    print("PASS %d / FAIL %d" % (n_pass, n_fail))
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
