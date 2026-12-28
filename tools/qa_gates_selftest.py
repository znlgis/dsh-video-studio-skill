# -*- coding: utf-8 -*-
"""qa_gates_selftest.py — 2026-12 零素材线门禁增强的跨模块集成自检（P0-3/P0-4/P0-5/P1-4/P1-10）。

覆盖：
  * qatext.audit_scan 在真实 assets/scenes.py + design_fixture 上产出 work/qa/text_audit.json（G21）；
    注入无出处数字 -> warning 且 G21 fail；audit=False 不改变旧 G13 输出。
  * filmkit.draw_subtitle 逐词高亮：默认关像素完全一致；开高亮改像素；metadata 钩子；
    qatext 审计把字幕框纳入体检；designkit 校验 highlight 字段与高亮色对比度。
  * qa_frames.report 新增字段（motion_health/hook/first_frame/flash_colors/freeze_audio）与
    --no-motion 行为；pre_freeze_probe 的跳过路径。
  * qaasr.cut_word_loss 纯函数；qavmaf._worst_frames / _read_vmaf 非有限拒绝（import 失败则跳过）。

跑法：python tools/qa_gates_selftest.py [--verbose]
三态：PASS / FAIL / SKIP；缺 numpy/Pillow/ffmpeg -> 对应项 SKIP，退出码 0（FAIL 才非 0）。
"""
from __future__ import annotations

import importlib.util as IU
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skills", "video-studio")
SCRIPTS = os.path.join(SKILL, "scripts")
ASSETS = os.path.join(SKILL, "assets")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)


def _load_scenes(path, name="scenes_integ"):
    spec = IU.spec_from_file_location(name, path)
    m = IU.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main(argv=None) -> int:
    try:
        from stdio_setup import setup_stdio
        setup_stdio()
    except Exception:                               # noqa: BLE001
        pass
    results = []

    def check(name, fn):
        try:
            ok, detail = fn()
        except Exception as e:                      # noqa: BLE001
            import traceback
            ok, detail = False, "异常：%s（%s）" % (e, traceback.format_exc().splitlines()[-2].strip())
        st = "SKIP" if ok is None else ("PASS" if ok else "FAIL")
        results.append((name, st, detail))
        print("  [%s] %s  %s" % (st, name, detail))

    try:
        import numpy as np
        from PIL import Image
    except Exception as e:                          # noqa: BLE001
        print("[SKIP] 缺 numpy/Pillow：%s" % e)
        return 0

    tmp = tempfile.mkdtemp(prefix="qa_gates_integ_")
    try:
        # ---------------- 公共夹具：真实 scenes.py + design_fixture ----------------
        design = json.load(open(os.path.join(ASSETS, "design_fixture.json"), encoding="utf-8"))
        scenes_path = os.path.join(ASSETS, "scenes.py")

        def _script_for(plan, lines):
            return {"title": "集成自检", "lines": lines, "_style": plan, "_total": 8.0}

        def c_audit_real():
            import designkit as DK
            import filmkit as K
            import qatext as QT
            plan = DK.design_to_plan(design)
            script = _script_for(plan, [
                {"id": "l1", "text": "增长 35.2%，覆盖 1.2 万用户", "sub": "增长 35.2%，覆盖 1.2 万用户"},
                {"id": "l2", "text": "只借机制，不借架构", "sub": "只借机制，不借架构"},
            ])
            tl = {"fps": 30, "total": 8.0, "scenes": [
                {"id": "s1", "scene_type": "stat", "big": "35%", "kicker": "增长",
                 "text": "增长 35.2%", "stats": [{"num": "1.2万", "label": "用户"}],
                 "start": 0.0, "dur": 4.0, "chapter": "01 · 增长",
                 "sub": "增长 35.2%，覆盖 1.2 万用户",
                 "voice_start": 0.55, "voice_end": 3.5,
                 "words_abs": [{"text": "增长", "start": 0.55, "end": 1.1},
                               {"text": "35.2", "start": 1.1, "end": 1.8},
                               {"text": "%", "start": 1.8, "end": 1.9},
                               {"text": "覆盖", "start": 1.9, "end": 2.4},
                               {"text": "1.2", "start": 2.4, "end": 2.9},
                               {"text": "万", "start": 2.9, "end": 3.1},
                               {"text": "用户", "start": 3.1, "end": 3.5}]},
                {"id": "s2", "scene_type": "statement", "big": "只借机制，不借架构",
                 "kicker": "原则", "text": "只借机制，不借架构", "start": 4.0, "dur": 4.0,
                 "chapter": "02 · 原则", "sub": "只借机制，不借架构",
                 "voice_start": 4.55, "voice_end": 7.5,
                 "words_abs": [{"text": "只借", "start": 4.55, "end": 5.0},
                               {"text": "机制", "start": 5.0, "end": 5.5},
                               {"text": "不借", "start": 5.5, "end": 6.0},
                               {"text": "架构", "start": 6.0, "end": 6.6}]},
            ]}
            scenes_mod = _load_scenes(scenes_path, "scenes_integ_a")
            work = os.path.join(tmp, "work_a")
            res = QT.audit_scan(tl, scenes_mod, script, safe=K.SAFE, sub_band=K.SUB_BAND,
                                work=work)
            audit = res["audit"]
            path = os.path.join(work, "qa", "text_audit.json")
            if not os.path.exists(path):
                return False, "work/qa/text_audit.json 未写出"
            disk = json.load(open(path, encoding="utf-8"))
            if disk.get("schema") != "text-audit/1" or disk.get("frames", 0) < 6:
                return False, "text_audit.json 结构/帧数不对：%r" % {k: disk.get(k) for k in ("schema", "frames")}
            if res["gate"]["status"] != "pass":
                return False, "真实设计体检应 pass，实际 %r（%r）" % (res["gate"]["status"],
                                                                audit.get("warnings")[:3])
            if audit["contrast"]["checked"] <= 0:
                return False, "对比度未量到（字幕/场景框都没测？）：%r" % audit["contrast"]
            if audit["number_trace"]["checked"] <= 0 or audit["number_trace"]["unmatched"]:
                return False, "数字追溯不对：%r" % audit["number_trace"]
            # 场景文字 35%（stat 数值）+ 字幕「35.2% / 1.2 万」都会进稳定帧数字追溯
            if audit["number_trace"]["checked"] < 3:
                return False, "稳定帧数字至少应有 3 个，实际 %d" % audit["number_trace"]["checked"]
            # 注入无出处数字：G21 必须 fail（advisory），并给出 warning
            task_bad = json.loads(json.dumps(tl))
            task_bad["scenes"][0]["big"] = "99%"
            task_bad["scenes"][0]["text"] = "增长 99%"
            scenes_mod2 = _load_scenes(scenes_path, "scenes_integ_b")
            res_bad = QT.audit_scan(task_bad, scenes_mod2, script, safe=K.SAFE,
                                    sub_band=K.SUB_BAND)
            if res_bad["gate"]["status"] != "fail" or not any(
                    "无出处" in w for w in (res_bad["audit"].get("warnings") or [])):
                return False, "无出处数字未被 G21 判 fail/warning：%r" % res_bad["gate"]
            # 旧 G13 语义：audit=False 不含 audit 字段，且 errors 不受 G21 影响
            rep_old = QT.scan(tl, _load_scenes(scenes_path, "scenes_integ_c"), script,
                              safe=K.SAFE, sub_band=K.SUB_BAND)
            if "audit" in rep_old or rep_old["errors"]:
                return False, "audit=False 输出被改动：%r" % {k: rep_old.get(k) for k in ("errors",)}
            # 字幕框必须被纳入体检（render 在 draw_frame 之后另画字幕，qatext.audit_scan 补画并记录）
            if int(audit.get("subtitle_boxes") or 0) <= 0:
                return False, "audit_scan 未把字幕框纳入体检（subtitle_boxes=0）：%r" % audit.get("skipped")
            return True, ("audit_scan pass：%d 帧 / 对比度 %d 框 / 字幕框 %d / 数字 %d 个；注入 99%% -> G21 fail"
                          % (audit["frames"], audit["contrast"]["checked"],
                             int(audit.get("subtitle_boxes") or 0),
                             audit["number_trace"]["checked"]))

        def c_highlight():
            import filmkit as K
            base = Image.new("RGB", (K.W, K.H), (12, 16, 24))
            words = [{"text": "只借", "start": 1.0, "end": 1.5},
                     {"text": "机制", "start": 1.5, "end": 2.0},
                     {"text": "不借", "start": 2.0, "end": 2.5},
                     {"text": "架构", "start": 2.5, "end": 3.0}]
            txt = "只借机制，不借架构"
            a = K.draw_subtitle(base.copy(), txt, theme=None, words=words)
            b = K.draw_subtitle(base.copy(), txt, theme=None, words=words, highlight=None, t=1.2)
            if not np.array_equal(np.asarray(a), np.asarray(b)):
                return False, "默认关闭时像素不一致（必须逐像素不变）"
            c = K.draw_subtitle(base.copy(), txt, theme=None, words=words, highlight=True, t=1.2)
            d = K.draw_subtitle(base.copy(), txt, theme=None, words=words, highlight=True, t=2.2)
            e = K.draw_subtitle(base.copy(), txt, theme=None, words=words, highlight="all", t=1.2)
            if np.array_equal(np.asarray(a), np.asarray(c)):
                return False, "开启高亮后像素没有变化"
            if np.array_equal(np.asarray(c), np.asarray(d)):
                return False, "不同时刻高亮同一颜色（未按 t 匹配当前词）"
            if np.array_equal(np.asarray(c), np.asarray(e)):
                return False, "all 模式与 active 模式输出相同"
            # 元数据钩子
            K.subtitle_meta_start()
            K.draw_subtitle(base.copy(), txt, theme=None, words=words, highlight=True, t=1.2)
            meta = K.subtitle_meta_take()
            if len(meta) != 1 or meta[0]["role"] != "subtitle" or len(meta[0]["box"]) != 4:
                return False, "字幕元数据钩子输出不对：%r" % meta
            if meta[0]["size"] != 46 or meta[0]["color"] != [245, 248, 252]:
                return False, "字幕元数据 size/color 不对：%r" % meta[0]
            if K.subtitle_meta_take():
                return False, "take 后没有清空元数据"
            # highlight_kwargs：关 -> {}；开 -> 含 highlight/t
            if K.highlight_kwargs({"subtitle": {}}, 1.2) != {}:
                return False, "未启用 highlight 时 highlight_kwargs 应返回空 dict"
            kw = K.highlight_kwargs({"subtitle": {"highlight": {"mode": "all",
                                                                "color": [255, 0, 0]}}}, 1.2)
            if kw.get("highlight") != "all" or kw.get("t") != 1.2 or kw.get("highlight_color") != [255, 0, 0]:
                return False, "highlight_kwargs 参数不对：%r" % kw
            # designkit 校验
            import designkit as DK
            d_ok = json.loads(json.dumps(design))
            d_ok["visual"]["subtitle"] = d_ok["visual"].get("subtitle") or {}
            d_ok["visual"]["subtitle"]["highlight"] = True
            if DK.validate_design(d_ok):
                return False, "合法 highlight=true 被 designkit 拒绝：%r" % DK.validate_design(d_ok)[:2]
            d_bad = json.loads(json.dumps(d_ok))
            d_bad["visual"]["subtitle"]["highlight"] = {"mode": "bogus"}
            if not any("highlight" in x for x in DK.validate_design(d_bad)):
                return False, "非法 highlight.mode 未被拒绝"
            d_low = json.loads(json.dumps(d_ok))
            d_low["visual"]["subtitle"]["highlight"] = {"mode": "active", "color": [20, 22, 26]}
            if not any("highlight" in x and "对比度" in x for x in DK.validate_design(d_low)):
                return False, "低对比高亮色未被拒绝"
            return True, "关闭逐像素不变；开高亮随 t 变/多模式不同；元数据钩子；designkit 三态校验"

        def c_qaframes():
            import qa_frames as QF
            if not QF._ffmpeg():
                return None, "缺 ffmpeg：qa_frames 集成项未执行"
            clip = os.path.join(tmp, "clip.mp4")
            frames = QF._motion_frames(6.0, 30, 160, 90, flash_color_at=2.5)
            QF._encode_rawvideo(clip, frames, 30)
            rep = QF.report(clip, motion_scan=True)
            for key in ("motion_health", "hook", "first_frame", "flash_colors", "freeze_audio"):
                if key not in rep:
                    return False, "report 缺新增字段 %s" % key
            if not rep["motion_health"].get("judged"):
                return False, "motion_health 未判：%r" % rep["motion_health"]
            if rep["flash_colors"].get("unexplained", 0) != 1:
                return False, "注入纯色闪未报 1 条：%r" % rep["flash_colors"]
            if not any("纯色闪" in w for w in rep["warnings"]):
                return False, "缺纯色闪 warning"
            rep_off = QF.report(clip, motion_scan=False)
            if (rep_off.get("motion_health") or {}).get("status") != "skipped":
                return False, "motion_scan=False 未记 skipped"
            if set(rep_off) != set(rep):
                return False, "关闭新判据后报告字段集合变了（应仍写 skipped 占位）"
            # pre_freeze_probe 跳过路径
            p = QF.pre_freeze_probe(None, None, {})
            if p.get("judged") or not p.get("skipped"):
                return False, "pre_freeze_probe 缺 scenes 应 skipped：%r" % p
            return True, "report 新增 5 字段齐全；纯色闪 1 条 warning；motion_scan=False skipped；pre_freeze_probe 缺场景 skipped"

        def c_qaasr():
            import qaasr as QA
            scenes = [
                {"id": "a", "start": 0.0, "end": 2.0, "text": "一二三",
                 "words_abs": [{"text": "一二", "start": 0.3, "end": 1.0},
                               {"text": "三", "start": 1.0, "end": 2.2}]},
                {"id": "b", "start": 2.0, "end": 4.0, "text": "四五",
                 "words_abs": [{"text": "四五", "start": 2.0, "end": 3.2}]},
            ]
            r = QA.cut_word_loss_at_seams(scenes, [{"start": 0.2, "end": 3.3, "text": "一二三四五"}],
                                 seams=[2.0])
            if not r["judged"] or not r["seams"][0]["split_words"]:
                return False, "跨切缝词未检出：%r" % r
            if not any("切断了" in w for w in r["warnings"]):
                return False, "缺切词 warning：%r" % r["warnings"]
            r2 = QA.cut_word_loss_at_seams([{"id": "a", "start": 0, "end": 2, "text": "x"}],
                                  [], seams=[2.0])
            if r2["judged"]:
                return False, "缺 words_abs 应记未判：%r" % r2
            return True, "切缝切断词告警；缺词表 judged=False"

        def c_qavmaf():
            try:
                import qavmaf as QV
            except Exception as e:                  # noqa: BLE001
                return None, "qavmaf 不可用：%s" % e
            wf = QV._worst_frames([0, 10, 20], [99.0, 93.0, 96.0], 30.0, limit=2)
            if len(wf) != 2 or wf[0]["vmaf"] != 93.0 or wf[0]["frame"] != 10:
                return False, "_worst_frames 不对：%r" % wf
            td = tempfile.mkdtemp(prefix="qavmaf_i_")
            try:
                p = os.path.join(td, "v.json")
                json.dump({"version": "x", "pooled_metrics": {
                    "vmaf": {"mean": 95.0, "min": 90.0, "max": 99.0, "harmonic_mean": 94.0}},
                    "frames": [{"metrics": {"vmaf": 99.0}}, {"metrics": {"vmaf": float("nan")}}]},
                          open(p, "w", encoding="utf-8"))
                v = QV._read_vmaf(p)
                if int(v.get("nonfinite_frames") or 0) != 1:
                    return False, "NaN 逐帧分数未计 nonfinite：%r" % v
            finally:
                shutil.rmtree(td, ignore_errors=True)
            g0 = QV._build_filtergraph(30.0, 1, 2, True, "v.json", "s.log")
            g1 = QV._build_filtergraph(30.0, 1, 2, True, "v.json", "s.log",
                                       model_opt="version=vmaf_v1.0.0", cambi=True, dist_delay=2)
            if "model=" in g0 or "feature=" in g0:
                return False, "默认 v0 filtergraph 被改动"
            if "feature=name=cambi" not in g1 or "trim=start_frame=2" not in g1:
                return False, "v1/CAMBI/dist_delay 未入图"
            return True, "最差帧排序/NaN 计数/默认 filtergraph 不变/CAMBI+dist_delay 入图"

        check("qatext.audit_scan 真实场景（text_audit.json / G21 / 无出处数字）", c_audit_real)
        check("filmkit 逐词高亮 + 元数据钩子 + designkit 校验", c_highlight)
        check("qa_frames.report 新字段 + 纯色闪 + --no-motion 语义", c_qaframes)
        check("qaasr.cut_word_loss 切缝丢词 advisory", c_qaasr)
        check("qavmaf 最差帧 / 非有限 / filtergraph 入图", c_qavmaf)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    npass = sum(1 for _n, st, _d in results if st == "PASS")
    nfail = sum(1 for _n, st, _d in results if st == "FAIL")
    nskip = sum(1 for _n, st, _d in results if st == "SKIP")
    print("== qa_gates_selftest: %d PASS / %d FAIL / %d SKIP（共 %d 项）"
          % (npass, nfail, nskip, len(results)))
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
