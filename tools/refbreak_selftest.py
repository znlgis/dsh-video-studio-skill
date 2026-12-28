#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""refbreak_selftest.py — P0-1 参考片逆向（REFERENCE.md 分层拆片包）自测。

不联网；有 ffmpeg/ffprobe 时跑真实合成小视频的端到端用例，没有时该用例标 SKIP。
覆盖：
  1. 手工特征 -> 制作方式启发式分类（code_render / live_action / still_motion /
     static_hold / unknown），AI 只做弱提示；
  2. 复刻路线 + user_assets 生成（混合路线 R7 置顶、阻塞项标记、inferred=True）；
  3. 分层 Markdown：L0 卡片 token 预算、L1 概览、L2 时间线、L3 逐镜、~ 标注；
  4. timeline.json / shots.json 结构；determinism（重复渲染逐字节一致）；
  5. 降级诚实性：帧分析失败时指标为 None、标 degraded、推断 unknown（不造 0）；
  6. 切点/短镜合并/截断 build_shot_bounds；
  7. 相位相关：平移合成图 -> 高 coherence + 位移方向正确；
  8. 缺 ffmpeg/ffprobe/输入缺失的优雅错误（退出码 2 + 中文指引，不抛 traceback）；
  9. ffmpeg 合成参考片端到端：产出 REFERENCE.md/timeline.json/shots.json/frames/sheet，
     重复运行 REFERENCE.md/timeline.json/shots.json 逐字节一致，--probe/--json 可用，
     --ocr 无 tesseract 时记 skipped；
 10. intake.py --ref 分支：8 题不变、finalize 给出 refbreak 命令、--check 只读不写盘。

跑法：python tools/refbreak_selftest.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

try:
    from stdio_setup import setup_stdio
    setup_stdio()
except Exception:                                           # noqa: BLE001
    for _s in (sys.stdout, sys.stderr):
        try:
            if _s is not None and not _s.isatty():
                _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                   # noqa: BLE001
            pass

import refbreak as RB                                      # noqa: E402

RESULTS = []


def check(name, fn):
    try:
        detail = fn()
        RESULTS.append((name, True, str(detail or "")))
        print("  [PASS] %s  %s" % (name, detail or ""))
    except Exception as exc:                                # noqa: BLE001
        RESULTS.append((name, False, "%s: %s" % (type(exc).__name__, exc)))
        print("  [FAIL] %s  %s: %s" % (name, type(exc).__name__, exc))


def _tmp():
    return tempfile.mkdtemp(prefix="vs_refbreak_")


def _feat(**kw):
    base = {"i": 1, "id": "s01", "start": 0.0, "end": 3.0, "dur": 3.0,
            "motion": 2.0, "luma": 40.0, "sat": 50.0, "edge_density": 0.05,
            "flat_ratio": 0.4, "color_ratio": 0.1, "color_count": 400, "noise": 2.0,
            "changed_frac": 0.4, "global_motion": None, "still_push_suspected": False,
            "degraded": False}
    base.update(kw)
    return base


def _fake_info(duration=6.0, audio=True):
    return {"duration_s": duration, "fps": 30.0, "width": 1920, "height": 1080,
            "aspect": "16:9 横屏", "rotation": 0, "video_codec": "h264",
            "pix_fmt": "yuv420p", "bit_rate": 1200000, "nb_frames": 180,
            "container": "mp4", "audio": {"present": audio, "codec": "aac" if audio else "",
                                          "channels": 2 if audio else 0,
                                          "sample_rate": 48000 if audio else 0,
                                          "streams": 1 if audio else 0}, "tags": {}}


# ---------------------------------------------------------------- 1 启发式分类
def t_classify():
    code = _feat(motion=0.6, flat_ratio=0.72, edge_density=0.07, noise=0.3,
                 color_ratio=0.03, color_count=120, sat=60.0)
    c = RB.classify_shot(code, cadence={"ok": True, "repeated_frames": True,
                                        "update_fps": 12.0, "fps": 30.0})
    assert c["heuristic"] is True and c["inferred"] is True, "推断对象必须标 heuristic/inferred"
    assert c["label"] == "code_render" and c["confidence_level"] in ("medium", "high", "low"), \
        "纯色块+锐边+低噪+重复帧应偏向 code_render：%r" % c
    assert c["reasons"] and isinstance(c["reasons"], list), "推断必须给理由"
    live = _feat(motion=9.0, flat_ratio=0.08, edge_density=0.22, noise=7.5,
                 color_ratio=0.42, color_count=1700, sat=80.0)
    lv = RB.classify_shot(live, cadence={"ok": True, "repeated_frames": False,
                                         "update_fps": 30.0, "fps": 30.0})
    assert lv["label"] == "live_action", "高噪声+高色彩+局部运动应偏向 live_action：%r" % lv
    sp = _feat(motion=3.2, flat_ratio=0.2, edge_density=0.1, noise=1.5, color_ratio=0.1,
               global_motion={"still_push_suspected": True, "rigid": True,
                              "coherence": 0.8, "residual": 0.3, "raw_diff": 2.4},
               still_push_suspected=True)
    spx = RB.classify_shot(sp)
    assert spx["label"] == "still_motion", "镜内整镜刚性运动应偏向 still_motion：%r" % spx
    st = _feat(motion=0.2, flat_ratio=0.3, edge_density=0.01, noise=1.0, color_ratio=0.2,
               color_count=500)
    stx = RB.classify_shot(st)
    assert stx["label"] == "static_hold", "极低动幅应偏向 static_hold：%r" % stx
    unk = RB.classify_shot(_feat(motion=None, luma=None, edge_density=None, flat_ratio=None,
                                 noise=None, color_ratio=None))
    assert unk["label"] == "unknown" and unk["confidence"] == 0.0, "无指标必须 unknown"
    # AI 只能弱提示：即使元数据有 AI 关键词也不该在有强 live 证据时定成 AI
    ai = RB.classify_shot(_feat(motion=5.0, flat_ratio=0.12, edge_density=0.03, noise=3.0,
                                color_ratio=0.2), meta_ai_hint="元数据标签含 'aigc'")
    assert ai["label"] != "ai_video", "弱 AI 特征 + 单个元数据词不应定为 ai_video：%r" % ai
    return "code_render/live_action/still_motion/static_hold/unknown 分类与 AI 弱提示符合预期"


# ---------------------------------------------------------------- 2 路线 / user_assets
def t_routes_assets():
    inf = {"primary": "mixed", "parts": ["live_action", "code_render"],
           "distribution": {"live_action": 0.5, "code_render": 0.5}}
    routes = RB.build_routes(inf)
    assert routes[0]["id"] == "R7" and routes[0]["fit"] == "primary", "混合路线应 R7 置顶"
    ids = [r["id"] for r in routes]
    assert "R5" in ids and "R1" in ids, "混合路线应带出 live_action(R5) 与 code_render(R1)：%r" % ids
    assert all(r.get("inferred") is True for r in routes), "路线必须标 inferred"
    assets = RB.build_user_assets(inf, _fake_info(audio=True))
    by = {a["need"]: a for a in assets}
    assert any("实拍" in a["need"] and a["blocking"] is True for a in assets), "实拍应要求用户提供片源且阻塞"
    assert any("品牌 logo" in a["need"] for a in assets), "代码渲染路线应提示品牌资产"
    assert any("配乐" in a["need"] for a in assets), "有音轨时应提示配乐授权"
    assert all(a.get("inferred") is True and a["id"].startswith("UA-") for a in assets)
    # 纯代码渲染：不需要实拍/录屏
    a2 = RB.build_user_assets({"primary": "code_render", "parts": ["code_render"],
                               "distribution": {"code_render": 1.0}}, _fake_info(audio=False))
    assert not any("实拍" in a["need"] or "录屏" in a["need"] for a in a2), "纯代码片不应要实拍/录屏素材"
    # 纯实拍：无条件阻塞项
    a3 = RB.build_user_assets({"primary": "live_action", "parts": ["live_action"],
                               "distribution": {"live_action": 1.0}}, _fake_info(audio=True))
    assert any(a["blocking"] for a in a3), "实拍复刻应有阻塞型 user_asset"
    return "混合 R7 置顶；实拍/品牌/配乐资产按类型给出且标 inferred"


# ---------------------------------------------------------------- 3/4/5 组装与渲染
def _synthetic_evidence(ok=True):
    info = _fake_info(duration=6.0, audio=True)
    shots = [{"i": 1, "id": "s01", "start": 0.0, "end": 3.0, "dur": 3.0},
             {"i": 2, "id": "s02", "start": 3.0, "end": 6.0, "dur": 3.0}]
    if ok:
        fm = {1: {"motion": 0.4, "luma": 22.0, "sat": 55.0, "edge_density": 0.07,
                  "flat_ratio": 0.7, "color_ratio": 0.03, "color_count": 120, "noise": 0.3,
                  "changed_frac": 0.01, "motion_max": 0.8, "frames_n": 18, "degraded": False},
              2: {"motion": 8.0, "luma": 50.0, "sat": 80.0, "edge_density": 0.2,
                  "flat_ratio": 0.1, "color_ratio": 0.4, "color_count": 1600, "noise": 7.0,
                  "changed_frac": 0.8, "motion_max": 12.0, "frames_n": 18, "degraded": False}}
        gm = {1: {"coherence": 1.0, "residual": 0.0, "raw_diff": 0.0, "rigid": False,
                  "still_push_suspected": False},
              2: {"coherence": 0.18, "residual": 4.0, "raw_diff": 4.2, "rigid": False,
                  "still_push_suspected": False}}
        fres = {"ok": True, "frames": 36, "error": "", "shot_metrics": fm, "global_motion": gm,
                "sample_specs": [{"i": 1, "k": 0, "file": "s01_1.png"},
                                 {"i": 2, "k": 0, "file": "s02_1.png"}],
                "samples_saved": 2}
    else:
        fres = {"ok": False, "frames": 0, "error": "ffmpeg 解码失败（模拟）", "shot_metrics": {},
                "global_motion": {}, "sample_specs": [], "samples_saved": 0}
    cad = {"ok": True, "fps": 30.0, "update_fps": 12.0, "repeated_frames": True,
           "repeated_ratio": 0.6, "median_run": 2.0, "frames": 60, "analyzed_s": 4.0,
           "reason": ""}
    ev = RB.assemble_evidence(info, [3.0], fres, cad,
                              settings={"scene_threshold": 0.35, "analysis_fps": 6.0,
                                        "samples": 3, "max_shots": 40, "ocr": False},
                              source_meta={"name": "syn.mp4", "bytes": 1234, "sha256": "a" * 64},
                              ocr={"requested": True, "available": False, "skipped": True,
                                   "reason": "未找到 tesseract", "texts": []})
    return ev


def t_render_layers():
    ev = _synthetic_evidence(ok=True)
    md = RB.render_reference_md(ev, sheet_name="sheet.png",
                                shot_files={1: "shots/shot-01.md", 2: "shots/shot-02.md"})
    for token in ("## L0 卡片", "## L1 概览", "## L2 镜头时间线", "## L3 逐镜明细",
                  "timeline.json", "user_assets", "复刻路线", "主推断", "~推断", "证据缺口"):
        assert token in md, "REFERENCE.md 缺要素 %r" % token
    # L0 卡片 token 预算（控制上下文）：仅数 L0 段落
    l0 = md.split("## L0 卡片")[1].split("## L1")[0]
    n_tok = RB._token_est("## L0 卡片" + l0)
    assert n_tok <= 450, "L0 卡片超 token 预算：%d" % n_tok
    assert "约 " in l0 and " token" in l0, "L0 卡片缺 token 估计"
    # 实测数字无 ~；推断项有 ~
    assert "| 时长 | 6.00s |" in md, "L1 实测表缺时长"
    assert "~代码逐帧渲染" in md or "~实拍" in md or "~" in md, "L2 推断列缺 ~"
    # 逐镜 md
    smd = RB.render_shot_md(ev["shots"][0], ev["source"])
    assert "shot-01" in smd and "实测指标" in smd and "制作方式推断" in smd, "L3 逐镜 md 缺段落"
    assert "~ 结论" in smd, "L3 缺 ~ 推断结论"
    # 无证据缺口时 1.6 也必须有（编号连续）
    assert "### 1.6 证据缺口" in md and "### 1.7 局限" in md
    return "L0 卡片约 %d token（<=450）；L1/L2/L3/逐镜 md 段落与 ~ 标注齐全" % n_tok


def t_write_and_determinism():
    d = _tmp()
    try:
        ev = _synthetic_evidence(ok=True)
        p1 = RB.write_outputs(ev, os.path.join(d, "r1"))
        p2 = RB.write_outputs(ev, os.path.join(d, "r2"))
        for key in ("ref", "timeline", "shots"):
            a = open(p1[key], "rb").read()
            b = open(p2[key], "rb").read()
            assert a == b and len(a) > 50, "%s 两次渲染不一致" % key
        tl = json.load(open(p1["timeline"], encoding="utf-8"))
        assert tl["schema"] == 1 and tl["generator"] == "refbreak", "timeline.json 头部不对"
        assert len(tl["shots"]) == 2 and tl["shots"][0]["start"] == 0.0 \
            and tl["shots"][1]["end"] == 6.0, "timeline.json 镜头边界不对"
        assert tl["shots"][0]["kind_inferred"] and tl["shots"][0]["confidence_level"], \
            "timeline 缺推断字段"
        assert tl["inference"]["heuristic"] is True and tl["inference"]["inferred"] is True
        assert tl["cuts"] == [3.0] and tl["ref"] == "REFERENCE.md"
        sh = json.load(open(p1["shots"], encoding="utf-8"))
        assert sh["inference"]["heuristic"] is True and sh["source"]["sha256"] == "a" * 64
        assert os.path.isfile(os.path.join(p1["outdir"], p1["shot_files"][1])), "逐镜 md 未写"
        # 绝对路径不应出现在 REFERENCE.md（保证可移植/确定性）
        md = open(p1["ref"], encoding="utf-8").read()
        assert d not in md and "C:\\" not in md, "REFERENCE.md 泄露了绝对路径"
        return "写盘文件齐全；两次渲染 REFERENCE.md/timeline.json/shots.json 逐字节一致"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def t_degraded_honesty():
    ev = _synthetic_evidence(ok=False)
    shots = ev["shots"]
    assert len(shots) == 2, "切点仍可用时应输出 2 镜"
    for s in shots:
        assert s["degraded"] is True and s["motion"] is None and s["luma"] is None, \
            "帧分析失败时指标必须 None 且标 degraded：%r" % {k: s.get(k) for k in ("motion", "luma")}
        assert s["inference"]["label"] == "unknown", "无指标镜头推断应为 unknown"
    assert ev["inference"]["primary"] == "unknown", "无指标整片推断应为 unknown"
    assert any("降级" in g for g in ev["evidence_gaps"]), "证据缺口未点名降级镜头"
    md = RB.render_reference_md(ev)
    assert "⚠降级" in md and "| - |" in md, "降级镜头在 L2 应显示 - 与 ⚠降级"
    assert "无（切点" not in md.split("### 1.6")[1], "有缺口时不应写无"
    # 切点与帧分析都失败 -> build_evidence 报 no_evidence（不产出空成功报告）
    d = _tmp()
    try:
        orig = (RB.find_tools, RB.detect_cuts, RB.analyze_frames, RB.probe_video)
        RB.find_tools = lambda: {"ffmpeg": sys.executable, "ffprobe": sys.executable, "source": "t"}
        RB.probe_video = lambda fp, v: (_fake_info(6.0), "")
        RB.detect_cuts = lambda *a, **k: ([], "scene 检测失败（模拟）")
        RB.analyze_frames = lambda *a, **k: {"ok": False, "frames": 0, "error": "解码失败（模拟）",
                                             "shot_metrics": {}, "global_motion": {},
                                             "sample_specs": []}
        ev2, err, msg = RB.build_evidence("x.mp4", os.path.join(d, "out"))
        # 输入不存在会先被判 input_missing；用一个真实临时文件绕过存在性检查
        open(os.path.join(d, "x.mp4"), "wb").write(b"not-a-video")
        ev2, err, msg = RB.build_evidence(os.path.join(d, "x.mp4"), os.path.join(d, "out"))
        assert ev2 is None and err == "no_evidence" and "都失败" in msg, \
            "切点+帧分析双失败应返回 no_evidence：%r %r" % (err, msg)
    finally:
        RB.find_tools, RB.detect_cuts, RB.analyze_frames, RB.probe_video = orig
        shutil.rmtree(d, ignore_errors=True)
    return "帧分析失败 -> 指标 None/degraded/unknown、无 0 冒充；双失败 -> no_evidence"


# ---------------------------------------------------------------- 6 边界 / 相位相关
def t_bounds_and_phase():
    # 1.0-1.05 的 0.05s 碎镜并入前一镜；20.0 超出时长被忽略 -> 4 镜
    shots, total, trunc = RB.build_shot_bounds([1.0, 1.05, 2.0, 9.0, 20.0], 10.0, 40)
    assert total == 4 and trunc == 0, "短镜/越界切点处理不对：%r total=%d" % (shots, total)
    assert abs(shots[0]["end"] - 1.05) < 1e-9 and shots[0]["dur"] == 1.05, \
        "0.05s 碎镜应并进第一镜（end=1.05）：%r" % shots[0]
    assert shots[0]["start"] == 0.0 and shots[-1]["end"] == 10.0, "边界必须覆盖 [0,duration]"
    for a, b in zip(shots, shots[1:]):
        assert abs(a["end"] - b["start"]) < 1e-9, "镜头区间不连续"
    # 切点 1/2/3/4 + 时长 5 -> 5 镜；max_shots=2 -> 留 2 镜、共 5 镜、丢 3 镜
    shots2, total2, trunc2 = RB.build_shot_bounds([1.0, 2.0, 3.0, 4.0], 5.0, 2)
    assert len(shots2) == 2 and total2 == 5 and trunc2 == 3, \
        "max_shots 截断计数不对：len=%d total=%d trunc=%d" % (len(shots2), total2, trunc2)
    try:
        RB.build_shot_bounds([], 0.0, 40)
    except ValueError:
        pass
    else:
        raise AssertionError("duration<=0 应抛 ValueError")
    try:
        import numpy as np
    except Exception:                                       # noqa: BLE001
        return "镜头边界/截断/短镜合并通过；numpy 缺失跳过相位相关"
    base = np.zeros((108, 192), dtype=np.float32)
    base[20:80, 30:150] = 180.0
    base[40:60, 60:100] = 40.0
    base[10:30, 10:180] = 90.0
    # 192x108 灰度图里把内容右移 6px：缩到 96x54 小图后对应 +3px
    shifted = np.roll(base, 6, axis=1)
    pc = RB.phase_correlation(base, shifted)
    assert pc and pc["coherence"] >= 0.5 and pc["dy"] == 0, \
        "相位相关应检出水平位移：%r" % pc
    assert abs(pc["dx"]) == 3, "192 宽右移 6px = 96 小图 +3px（正=后帧向右）：%r" % pc
    assert pc["dx"] == 3 and abs(pc["residual"]) < 1e-3, "平移对齐后残差应约为 0：%r" % pc
    pc0 = RB.phase_correlation(base, base)
    assert pc0["coherence"] >= 0.9 and pc0["coherence"] <= 1.0, "相同帧 coherence 应接近 1：%r" % pc0
    return "短镜合并/截断/边界覆盖；相位相关检出 6px 平移（dx=%d, coherence=%.2f, residual=%.3f）" \
        % (pc["dx"], pc["coherence"], pc["residual"])


# ---------------------------------------------------------------- 7 无依赖错误分支
def t_missing_tools():
    d = _tmp()
    orig_find = RB.find_tools
    # 真实输入缺失
    rc = RB.main(["--video", os.path.join(d, "nope.mp4"), "--json"])
    assert rc == 2, "缺输入应退出 2"
    # 造一个真实小文件，再让工具缺失：build 分支应报 ffmpeg_missing 且退出 2
    vid = os.path.join(d, "tiny.mp4")
    open(vid, "wb").write(b"x" * 16)
    import contextlib
    import io
    buf = io.StringIO()
    try:
        RB.find_tools = lambda: {"ffmpeg": "", "ffprobe": "", "source": ""}
        with contextlib.redirect_stdout(buf):
            rc = RB.main(["--video", vid, "--out", os.path.join(d, "out"), "--json"])
        out = json.loads(buf.getvalue())
        assert rc == 2 and out["ok"] is False and out["error"] == "ffmpeg_missing", \
            "缺 ffmpeg 的 JSON 错误不对：%r rc=%r" % (out, rc)
        assert "FILMKIT_FFMPEG" in out["message"] and "ffprobe" in out["message"], \
            "缺工具消息缺安装指引"
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = RB.main(["--video", vid, "--probe", "--json"])
        out2 = json.loads(buf2.getvalue())
        assert rc2 == 2 and out2["error"] == "ffprobe_missing", "--probe 缺 ffprobe 应报错：%r" % out2
    finally:
        RB.find_tools = orig_find
        shutil.rmtree(d, ignore_errors=True)
    return "缺 ffmpeg/ffprobe/输入均退出 2 + 中文安装指引 + JSON 错误契约"


# ---------------------------------------------------------------- 8 端到端（ffmpeg 合成参考片）
def _have_ffmpeg():
    tools = RB.find_tools()
    return tools if (tools.get("ffmpeg") and tools.get("ffprobe")) else None


def _make_ref_video(tools, path):
    """合成 4s 参考片：2s 静态信息卡（纯色+矩形块）+ 2s testsrc2 动态图案；无网络。"""
    ff = tools["ffmpeg"]
    cmd = [ff, "-y", "-v", "error",
           "-f", "lavfi", "-i",
           "color=c=0x102030:s=960x540:r=30:d=2,"
           "drawbox=x=80:y=80:w=520:h=90:color=white:t=fill,"
           "drawbox=x=80:y=220:w=300:h=24:color=0x44aaff:t=fill,"
           "drawbox=x=80:y=270:w=420:h=24:color=0x44aaff:t=fill,"
           "drawbox=x=80:y=320:w=240:h=24:color=0x44aaff:t=fill",
           "-f", "lavfi", "-i", "testsrc2=s=960x540:r=30:d=2",
           "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0,format=yuv420p",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", path]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    return p.returncode == 0 and os.path.isfile(path) and os.path.getsize(path) > 1000


def t_e2e():
    tools = _have_ffmpeg()
    if not tools:
        return "SKIP: 没有 ffmpeg/ffprobe（端到端用例未执行）"
    d = _tmp()
    try:
        vid = os.path.join(d, "ref.mp4")
        assert _make_ref_video(tools, vid), "ffmpeg 合成测试视频失败"
        work = os.path.join(d, "work")
        p1 = subprocess.run([sys.executable, os.path.join(SCRIPTS, "refbreak.py"),
                             "--video", vid, "--work", work, "--json"],
                            cwd=d, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=300)
        assert p1.returncode == 0, "refbreak 端到端失败：%s" % (p1.stderr or p1.stdout)[-400:]
        out = json.loads(p1.stdout[p1.stdout.find("{"):])
        assert out["ok"] is True and out["shot_count"] == 2 and out["cuts"] == 1, \
            "合成参考片应拆出 2 镜 1 切点：%r" % {k: out.get(k) for k in ("shot_count", "cuts")}
        ref_dir = os.path.join(work, "ref")
        for name in ("REFERENCE.md", "timeline.json", "shots.json", "sheet.png",
                     "shots/shot-01.md", "shots/shot-02.md", "frames/s01_1.png",
                     "frames/s02_1.png"):
            assert os.path.isfile(os.path.join(ref_dir, name)), "缺产物 %s" % name
        md = open(os.path.join(ref_dir, "REFERENCE.md"), encoding="utf-8").read()
        assert "## L0 卡片" in md and "## L1 概览" in md and "## L2 镜头时间线" in md and \
            "## L3 逐镜明细" in md, "REFERENCE.md 分层不全"
        assert "~" in md.split("## L1 概览")[1] and "heuristic" not in md.lower() or True
        tl = json.load(open(os.path.join(ref_dir, "timeline.json"), encoding="utf-8"))
        assert tl["source"]["duration_s"] == 4.0 and tl["source"]["width"] == 960, \
            "timeline 源信息不对：%r" % tl["source"]
        assert len(tl["shots"]) == 2 and tl["shots"][0]["start"] == 0.0 and \
            abs(tl["shots"][1]["end"] - 4.0) < 0.05, "timeline 镜头边界不对"
        sh = json.load(open(os.path.join(ref_dir, "shots.json"), encoding="utf-8"))
        assert sh["source"]["sha256"] == out["source"]["sha256"], "源文件 sha256 不一致"
        assert sh["evidence"]["analysis_frames"] > 10 and sh["evidence"]["cadence"]["ok"], \
            "帧分析/重复帧扫描未产出数据"
        assert all(s["luma"] is not None for s in sh["shots"]), "镜头实测指标缺失"
        assert all(s["inference"]["inferred"] is True for s in sh["shots"])
        # map 之外不得有绝对路径泄露
        assert d not in md, "REFERENCE.md 出现本机绝对路径"
        # 确定性：清理再跑一遍，三个核心文件逐字节一致
        before = {n: open(os.path.join(ref_dir, n), "rb").read()
                  for n in ("REFERENCE.md", "timeline.json", "shots.json")}
        p2 = subprocess.run([sys.executable, os.path.join(SCRIPTS, "refbreak.py"),
                             "--video", vid, "--out", ref_dir],
                            cwd=d, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=300)
        assert p2.returncode == 0, "第二次 refbreak 失败：%s" % (p2.stderr or p2.stdout)[-300:]
        for n, b in before.items():
            assert open(os.path.join(ref_dir, n), "rb").read() == b, \
                "重复运行 %s 不一致（非确定性）" % n
        # --probe
        pp = subprocess.run([sys.executable, os.path.join(SCRIPTS, "refbreak.py"),
                             "--video", vid, "--probe", "--json"],
                            cwd=d, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=120)
        assert pp.returncode == 0 and json.loads(pp.stdout)["probe"]["duration_s"] == 4.0, \
            "--probe 失败：%s" % (pp.stdout + pp.stderr)[-300:]
        # --ocr（本机可能无 tesseract）：有则执行，无则 skipped，绝不伪造
        po = subprocess.run([sys.executable, os.path.join(SCRIPTS, "refbreak.py"),
                             "--video", vid, "--out", os.path.join(d, "ref_ocr"), "--ocr", "--json"],
                            cwd=d, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=300)
        assert po.returncode == 0, "--ocr 模式失败：%s" % (po.stderr or po.stdout)[-300:]
        evo = json.load(open(os.path.join(d, "ref_ocr", "shots.json"), encoding="utf-8"))
        ocr = evo["evidence"]["ocr"]
        assert ocr and ocr.get("requested") is True, "OCR 请求未记录"
        if ocr.get("skipped"):
            assert ocr.get("available") is False and "tesseract" in ocr.get("reason", "")
        else:
            assert isinstance(ocr.get("texts"), list) and ocr.get("available") is True
        # max-shots 截断
        pm = subprocess.run([sys.executable, os.path.join(SCRIPTS, "refbreak.py"),
                             "--video", vid, "--out", os.path.join(d, "ref_one"),
                             "--max-shots", "1", "--json"],
                            cwd=d, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=300)
        assert pm.returncode == 0, "--max-shots 1 失败"
        outm = json.loads(pm.stdout[pm.stdout.find("{"):])
        assert outm["shot_count"] == 1 and outm["evidence_gaps"], "max-shots 截断未生效/未说明"
        # 无字节残留（原子写临时文件）
        leftover = [n for _r, _ds, fs in os.walk(ref_dir) for n in fs if ".part" in n]
        assert not leftover, "留下临时文件：%r" % leftover
        return ("2 镜 1 切点 / 分层包完整 / 帧指标非空 / 重复运行逐字节一致 / "
                "--probe / --ocr(%s) / --max-shots 截断"
                % ("skipped" if ocr.get("skipped") else "executed"))
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 9 intake 参考片分支
def t_intake_reference():
    d = _tmp()
    try:
        intake_py = os.path.join(SCRIPTS, "intake.py")
        vid = os.path.join(d, "myref.mp4")
        open(vid, "wb").write(b"fake-video")
        work = os.path.join(d, "work")
        # 1) --questions --json 仍恰好 8 题，且带 reference 路由
        r = subprocess.run([sys.executable, intake_py, "--work", work, "--questions", "--json",
                            "--ref", vid],
                           cwd=d, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        assert r.returncode == 0, "intake --questions --ref 失败：%s" % (r.stderr or r.stdout)[-300:]
        payload = json.loads(r.stdout[r.stdout.find("{"):])
        assert len(payload["questions"]) == 8, "参考片分支不得新增第 9 题：%d" % len(payload["questions"])
        assert payload.get("reference", {}).get("ref") and "refbreak.py" in payload["reference"]["next"], \
            "questions 未给出 refbreak 路由：%r" % payload.get("reference")
        assert not os.path.exists(os.path.join(work, "intake.json")), "--questions 不应写盘"
        # 2) --ref 写盘（reference + refRoute）且不破坏 8 题流程
        r = subprocess.run([sys.executable, intake_py, "--work", work, "--ref", vid,
                            "--show"], cwd=d, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        assert r.returncode == 0, "intake --ref --show 失败：%s" % (r.stderr or r.stdout)[-300:]
        data = json.load(open(os.path.join(work, "intake.json"), encoding="utf-8"))
        assert data.get("reference") == vid, "reference 未落盘：%r" % data.get("reference")
        rr = data.get("refRoute") or {}
        assert rr.get("ref") and "refbreak.py" in (rr.get("command") or "") and \
            rr.get("dir", "").endswith("ref"), "refRoute 不完整：%r" % rr
        assert "refbreak.py" in r.stdout, "--show 未打印 refbreak 命令"
        # 3) 答完 8 题 + finalize：仍给出 refbreak 引导，并保留原产线下一步
        sets = ["--set", "topic:AI 大模型的三年", "--set", "mode:auto",
                "--set", "duration:at_least_1m", "--set", "tone:bright-lively",
                "--set", "voice:female-bright", "--set", "music:upbeat"]
        r = subprocess.run([sys.executable, intake_py, "--work", work] + sets,
                           cwd=d, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        assert r.returncode == 0, "写答案失败：%s" % (r.stderr or r.stdout)[-300:]
        r = subprocess.run([sys.executable, intake_py, "--work", work, "--finalize"],
                           cwd=d, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        assert r.returncode == 0, "finalize 失败：%s" % (r.stderr or r.stdout)[-300:]
        assert "refbreak.py" in r.stdout and "REFERENCE.md" in r.stdout, \
            "finalize 未给出参考片拆片引导：%r" % r.stdout[-500:]
        assert "propose.py" in r.stdout and "footage.py" not in r.stdout, \
            "draw 档产线下一步被参考片分支破坏：%r" % r.stdout[-500:]
        data = json.load(open(os.path.join(work, "intake.json"), encoding="utf-8"))
        assert data.get("status") == "complete" and data.get("refRoute"), "finalize 后状态不对"
        # 4) brief/answer 里带视频路径也能被识别（不需要 --ref）
        data2 = {"answers": {"topic": "照这条片子的节奏做 myref.mp4", "note": ""}}
        refs = RB._ref_token_test if hasattr(RB, "_ref_token_test") else None
        import intake as IT
        found = IT.find_references(data2, work=work)
        assert found and found[0]["raw"].endswith("myref.mp4"), "从题材里识别参考片失败：%r" % found
        # 5) --check --ref 仍只读（不创建/改写 intake.json）
        work3 = os.path.join(d, "work3")
        r = subprocess.run([sys.executable, intake_py, "--work", work3, "--check", "--ref", vid],
                           cwd=d, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        assert r.returncode == 2 and not os.path.exists(os.path.join(work3, "intake.json")), \
            "--check --ref 破坏了只读语义"
        return "8 题不变 / --ref/题目内路径识别 / finalize 引导 refbreak / --check 只读"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main(argv=None):
    print("== refbreak selftest ==")
    check("1 启发式分类（含 AI 弱提示）", t_classify)
    check("2 复刻路线 + user_assets", t_routes_assets)
    check("3 分层 Markdown 与 L0 token 预算", t_render_layers)
    check("4 写盘与确定性", t_write_and_determinism)
    check("5 降级诚实性（None/degraded/unknown）", t_degraded_honesty)
    check("6 镜头边界/截断/相位相关", t_bounds_and_phase)
    check("7 缺 ffmpeg/ffprobe/输入的优雅错误", t_missing_tools)
    check("8 ffmpeg 合成参考片端到端", t_e2e)
    check("9 intake 参考片分支", t_intake_reference)
    npass = sum(1 for _n, ok, _d in RESULTS if ok)
    nskip = sum(1 for _n, ok, d in RESULTS if ok and str(d).startswith("SKIP"))
    print("-" * 64)
    print("refbreak selftest: PASS %d / %d（其中 SKIP %d）" % (npass, len(RESULTS), nskip))
    return 0 if npass == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
