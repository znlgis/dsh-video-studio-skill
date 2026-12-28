# -*- coding: utf-8 -*-
"""fault_inject.py — 门禁故障注入自测（P1-6）：注入合成故障，断言目标门禁真的「有牙」。

为什么需要（AV-Fail 思路，净室重写）
------------------------------------
自检里只检查门禁「能记 pass」是不够的：一个永远返回 pass 的门禁也能通过这类测试。
本工具对每个目标门禁做三件事：
  1) clean：先喂最小合法合成输入，断言门禁记 **pass**（证明夹具本身合法，fail 不是夹具脏导致的）；
  2) criterion：注入一个**判据级故障**（字幕丢条/长黑帧/帧级错误/低 VMAF/压盖文字/节拍错位/时长不足），
     断言门禁记 **fail** 而不是 pass/skipped；
  3) parse/证据级：注入一个「输出解析失败 / 证据缺失」样本（如 black_segments="0 段" 非整数），
     断言门禁**绝不当 pass**（应记 skipped 或 fail）——把「解析失败」与「判据失败」分开看。

覆盖范围（P1-6 任务清单）：G7 / G8 / G9 / G11 / G13 / G14 / G15。
  * 全部在进程内直接调用 render.py 的对应门禁函数 + gates.GateLedger，只写 %TEMP% 下的一次性沙盒目录（退出即清理），
    不碰仓库文件、不依赖 ffmpeg/网络/Playwright；
  * G11 用**替换模块查找**（render._try_module）注入假 qavmaf 报告：不真跑 VMAF，测的是「门禁接线是否把 fail/skipped 如实记账」；
  * G13 用假 scenes_mod 的两个重叠文字框走真实 qatext.scan + find_conflicts + gate_result 路径；
  * G14 用真实 filmkit.cue_time 复算节拍锚点，测「残差超限 / 网格过期 / 锚点错位」；
  * 新 advisory 门禁 G18–G22 目前在本 worktree 的 render.py 里还没有对应实现（gates.ADVISORY_GATES 只是登记）；
    等它们接线后，在 ADVISORY_INJECTORS 里按同样契约补注入器即可（见文件末尾说明）。

用法
----
    python tools/fault_inject.py --run            # 跑全部注入；有任一门禁「注入后没红」→ 退出码 1
    python tools/fault_inject.py --run --json     # 机读输出（summary + 每条注入结果）
    python tools/fault_inject.py --only G7,G14    # 只跑指定门禁
    python tools/fault_inject.py --list           # 列出注入器
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
# render/layoutkit 在 import 期读布局：固定横屏，避免 CI 与本地默认不一致。
os.environ.setdefault("VIDEO_STUDIO_LAYOUT", "landscape")


def _quiet(fn, *args, **kwargs):
    """门禁函数会 print 大量人读信息：注入自测期间收进 StringIO，保持输出紧凑。"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        return fn(*args, **kwargs)


class Sandbox:
    """一次性沙盒：只创建在 %TEMP% 下；退出时清理。"""

    def __init__(self, name):
        self.name = name
        self.root = tempfile.mkdtemp(prefix="fault-inject-%s-" % name)
        self.work = os.path.join(self.root, "work")
        os.makedirs(self.work, exist_ok=True)

    def write(self, rel, text):
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return p

    def json(self, rel, obj):
        return self.write(rel, json.dumps(obj, ensure_ascii=False, indent=1))

    def close(self):
        try:
            if os.path.isdir(self.root) and os.path.abspath(self.root).startswith(os.path.abspath(tempfile.gettempdir())):
                shutil.rmtree(self.root, ignore_errors=True)
        except Exception:                                     # noqa: BLE001
            pass


# ---------------------------------------------------------------- 公共合成夹具
def _base_timeline(scenes=None):
    scenes = scenes or [{"id": "l01", "start": 0.0, "end": 5.0, "text": "第一句", "sub": "第一句"},
                        {"id": "l02", "start": 5.0, "end": 10.0, "text": "第二句", "sub": "第二句"}]
    return {"fps": 30, "frames": 300, "total": 10.0, "scenes": scenes,
            "lines": scenes,
            "video": {"out_w": 1920, "out_h": 1080, "fps": 30}}


def _base_probe(duration="10.0"):
    return {"probe": {"format": {"duration": duration},
                       "streams": [{"codec_type": "video", "width": 1920, "height": 1080,
                                    "r_frame_rate": "30/1", "codec_name": "h264"},
                                   {"codec_type": "audio"}]},
            "loudness": {"I": -16.0, "TP": -1.5}}


def _base_deep(ok=True):
    if not ok:
        return {"errors": ["场景 l02 空窗 0.9s"], "warnings": [], "flicker": [], "black_windows": [],
                "sync": [{"id": "l02", "delta": 0.52}],
                "sync_info": {"judged": 2, "cues": 2, "blockers": []}}
    return {"errors": [], "warnings": [], "flicker": [], "black_windows": [], "sync": [],
            "sync_info": {"judged": 2, "cues": 2, "blockers": []}}


def _srt(n=2, start_step=5.0):
    out = []
    for i in range(n):
        s = i * start_step + 1
        out.append("%d\n00:00:%02d,000 --> 00:00:%02d,000\n第%d句\n" % (i + 1, int(s), int(s + 3), i + 1))
    return "\n".join(out) + "\n"


def _ledger(sb):
    import gates as GT
    return GT.GateLedger(sb.work, script={"title": "fault-inject", "lines": []},
                         script_path=os.path.join(sb.root, "film.json"))


def _item_status(lg, gid):
    for it in lg.items:
        if it.get("id") == gid:
            return it.get("status")
    return None


def _record(results, gate, kind, expected_statuses, status, detail, injected):
    ok = status in expected_statuses
    results.append({"gate": gate, "kind": kind, "expected": sorted(expected_statuses), "got": status,
                    "ok": ok, "injected": injected, "detail": (detail or "")[:200]})
    return ok


# ================================================================ G7 / G8 / G9（_qa_gates 内）
def inject_g7():
    import render as R
    results = []
    # clean：2 条字幕 = 2 个场景 -> pass
    sb = Sandbox("g7"); sb.write("work/sub.srt", _srt(2))
    try:
        lg = _ledger(sb)
        _quiet(R._qa_gates, lg, _base_probe(), _base_deep(), _base_timeline(), sb.work)
        _record(results, "G7", "clean", {"pass"}, _item_status(lg, "G7"), "", "2 条字幕 / 2 场景")
        # criterion：删掉一条字幕（静默丢字幕）-> fail
        sb.write("work/sub.srt", _srt(1))
        lg = _ledger(sb)
        _quiet(R._qa_gates, lg, _base_probe(), _base_deep(), _base_timeline(), sb.work)
        _record(results, "G7", "criterion", {"fail"}, _item_status(lg, "G7"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G7"), "")), "sub.srt 少 1 条（1/2）")
        # parse/证据：sub.srt 存在但为空 -> fail（绝不当 skipped/pass）
        sb.write("work/sub.srt", "")
        lg = _ledger(sb)
        _quiet(R._qa_gates, lg, _base_probe(), _base_deep(), _base_timeline(), sb.work)
        _record(results, "G7", "evidence_empty", {"fail"}, _item_status(lg, "G7"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G7"), "")), "sub.srt 空文件")
    finally:
        sb.close()
    return results


def inject_g8():
    import render as R
    results = []
    sb = Sandbox("g8")
    try:
        lg = _ledger(sb)
        rep = _base_probe(); rep["black_segments"] = 0
        _quiet(R._qa_gates, lg, rep, _base_deep(), _base_timeline(), sb.work)
        _record(results, "G8", "clean", {"pass"}, _item_status(lg, "G8"), "", "black_segments=0")
        # criterion：注入 2 段长黑帧 -> fail
        rep = _base_probe(); rep["black_segments"] = 2
        lg = _ledger(sb)
        _quiet(R._qa_gates, lg, rep, _base_deep(), _base_timeline(), sb.work)
        _record(results, "G8", "criterion", {"fail"}, _item_status(lg, "G8"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G8"), "")), "black_segments=2")
        # parse：black_segments="0 段"（第三方报告格式漂移）-> 必须非 pass（skipped）
        rep = _base_probe(); rep["black_segments"] = "0 段"
        lg = _ledger(sb)
        _quiet(R._qa_gates, lg, rep, _base_deep(), _base_timeline(), sb.work)
        _record(results, "G8", "parse_error", {"skipped", "fail"}, _item_status(lg, "G8"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G8"), "")), "black_segments 非整数")
    finally:
        sb.close()
    return results


def inject_g9():
    import render as R
    results = []
    sb = Sandbox("g9"); sb.write("work/sub.srt", _srt(2))
    try:
        lg = _ledger(sb)
        _quiet(R._qa_gates, lg, _base_probe(), _base_deep(ok=True), _base_timeline(), sb.work)
        _record(results, "G9", "clean", {"pass"}, _item_status(lg, "G9"), "", "deep 无错 + sync 2/2")
        # criterion：帧级深检报错（空窗/同步超差）-> fail
        lg = _ledger(sb)
        _quiet(R._qa_gates, lg, _base_probe(), _base_deep(ok=False), _base_timeline(), sb.work)
        _record(results, "G9", "criterion", {"fail"}, _item_status(lg, "G9"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G9"), ""))[:160], "deep.errors=[空窗/同步超差]")
        # 证据级：sync 未判定（judged=0, cues=2）→ 不能当 pass（skipped）
        deep = _base_deep(ok=True)
        deep["sync_info"] = {"judged": 0, "cues": 2, "blockers": []}
        lg = _ledger(sb)
        _quiet(R._qa_gates, lg, _base_probe(), deep, _base_timeline(), sb.work)
        _record(results, "G9", "sync_unjudged", {"skipped", "fail"}, _item_status(lg, "G9"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G9"), ""))[:160], "judged=0/cues=2")
        # parse/未执行：deep 自身失败（_failed）→ 不能当 pass（skipped）
        lg = _ledger(sb)
        _quiet(R._qa_gates, lg, _base_probe(), {"_failed": "qa_frames 超时"}, _base_timeline(), sb.work)
        _record(results, "G9", "parse_error", {"skipped"}, _item_status(lg, "G9"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G9"), ""))[:120], "deep._failed")
    finally:
        sb.close()
    return results


# ================================================================ G11：假 qavmaf 模块（不真跑 VMAF）
def _fake_qavmaf(behavior):
    # 注意：report 的 mode 参数是 qa 档位（full/sample），不能与外层注入行为同名——否则闭包被参数遮蔽，
    # 假报告永远走 pass 分支（首次实现就踩了这个坑，故障注入自己先发现了它）。
    class _Fake:
        @staticmethod
        def report(film, tl, scenes_mod, script, mode="full", out_json="", **kw):
            if behavior == "raise":
                raise RuntimeError("qavmaf 解析失败：不是合法 JSON")
            if behavior == "bad_gate":
                return {"gate": {"status": "fail", "detail": "全片 VMAF 71.0 < 92（门禁判据）"},
                        "vmaf": {"score": 71.0}, "ssim": {"score": 0.91}, "frames_compared": 300}
            return {"gate": {"status": "pass", "detail": ""},
                    "vmaf": {"score": 97.2}, "ssim": {"score": 0.992}, "frames_compared": 300}
    return _Fake


def inject_g11():
    import render as R
    results = []
    sb = Sandbox("g11")
    orig = R._try_module
    try:
        class _Scenes:
            pass
        # clean：假 qavmaf 返回 pass
        R._try_module = lambda name: _fake_qavmaf("ok") if name == "qavmaf" else orig(name)
        lg = _ledger(sb)
        _quiet(R._qa_vmaf_gate, lg, {"title": "x", "lines": []}, _base_timeline(), sb.work, _Scenes, {"title": "x", "lines": []}, "full")
        _record(results, "G11", "clean", {"pass"}, _item_status(lg, "G11"), "", "VMAF 97.2 假报告")
        # criterion：假报告 gate.status=fail（VMAF 71 < 92）-> fail
        R._try_module = lambda name: _fake_qavmaf("bad_gate") if name == "qavmaf" else orig(name)
        lg = _ledger(sb)
        _quiet(R._qa_vmaf_gate, lg, {"title": "x", "lines": []}, _base_timeline(), sb.work, _Scenes, {"title": "x", "lines": []}, "full")
        _record(results, "G11", "criterion", {"fail"}, _item_status(lg, "G11"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G11"), ""))[:160], "VMAF 71 < 92")
        # parse：qavmaf.report 抛异常 -> 门禁自身失败必须记 fail（不是 skipped/pass）
        R._try_module = lambda name: _fake_qavmaf("raise") if name == "qavmaf" else orig(name)
        lg = _ledger(sb)
        _quiet(R._qa_vmaf_gate, lg, {"title": "x", "lines": []}, _base_timeline(), sb.work, _Scenes, {"title": "x", "lines": []}, "full")
        _record(results, "G11", "parse_error", {"fail"}, _item_status(lg, "G11"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G11"), ""))[:160], "qavmaf.report 抛异常")
    finally:
        R._try_module = orig
        sb.close()
    return results


# ================================================================ G13：假 scenes_mod 走真实 qatext
def _scenes_mod(boxes_fn):
    class _M:
        _boxes = []

        @staticmethod
        def display_cap(scene):
            return 24

        @classmethod
        def text_qa_start(cls):
            cls._boxes = []

        @classmethod
        def text_qa_take(cls):
            return list(cls._boxes)

        @classmethod
        def draw_frame(cls, scene, lt, dur, t, script, frame):
            cls._boxes = list(boxes_fn(scene, t))
    return _M


def inject_g13():
    import render as R
    results = []
    sb = Sandbox("g13")
    tl = _base_timeline([{"id": "l01", "start": 0.0, "end": 4.0, "dur": 4.0, "text": "测试",
                         "sub": "测试", "big": "大字标题", "scene_type": "statement"}])
    script = {"title": "x", "lines": [{"id": "l01", "text": "测试"}]}
    try:
        # clean：框在安全区内且不相交（pixel 坐标；render 用 layoutkit 的 SAFE 1920x1080）
        clean_boxes = [("标题甲", 200, 180, 700, 300, 80, "title"), ("标题乙", 200, 420, 700, 500, 40, "sub")]
        lg = _ledger(sb)
        _quiet(R._qa_text_layout_gate, lg, tl, sb.work, _scenes_mod(lambda s, t: clean_boxes), script, "pil")
        _record(results, "G13", "clean", {"pass"}, _item_status(lg, "G13"), "", "两框不交叠且在安全区")
        # criterion：两框重叠 >18% -> fail
        overlap_boxes = [("压盖甲", 200, 200, 760, 340, 80, "title"), ("压盖乙", 260, 220, 700, 320, 60, "sub")]
        lg = _ledger(sb)
        _quiet(R._qa_text_layout_gate, lg, tl, sb.work, _scenes_mod(lambda s, t: overlap_boxes), script, "pil")
        _record(results, "G13", "criterion", {"fail"}, _item_status(lg, "G13"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G13"), ""))[:160], "两框相交约 60%")
        # 证据级：采集到 0 个文字框 -> 必须 skipped（不是 pass）
        lg = _ledger(sb)
        _quiet(R._qa_text_layout_gate, lg, tl, sb.work, _scenes_mod(lambda s, t: []), script, "pil")
        _record(results, "G13", "empty_boxes", {"skipped"}, _item_status(lg, "G13"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G13"), ""))[:140], "0 个文字框")
    finally:
        sb.close()
    return results


# ================================================================ G14：节拍网格 / 锚点落点
def inject_g14():
    import render as R
    import filmkit as K
    results = []
    sb = Sandbox("g14")
    bgm = sb.write("work/music.wav", "fake music placeholder")
    try:
        # 构造 120 BPM（T=0.5s）的等距网格：beats[0]=0.0, beats[1]=0.5, ...
        beats = [round(i * 0.5, 3) for i in range(16)]
        fp = R._file_fp(bgm)
        grid = {"ok": True, "bpm": 120.0, "T": 0.5, "t0": 0.0, "beats": beats, "residualMs": 2.0,
                "musicFp": fp}
        # 锚点：beat:4 落在 2.0s（合法）
        cues = {"cues": [{"at": "beat:4", "t": 2.0, "type": "impact"}]}
        sb.json("work/beat_data.json", grid)
        sb.json("work/cues.json", cues)
        tl = _base_timeline()
        script = {"title": "x", "lines": [], "audio": {"music": {"file": bgm}}}
        def run_g14():
            lg = _ledger(sb)
            _quiet(R._qa_beat_gate, lg, tl, sb.work, script)
            it = next((x for x in lg.items if x.get("id") == "G14"), {})
            return it.get("status"), it.get("detail")
        st, det = run_g14()
        _record(results, "G14", "clean", {"pass"}, st, det or "", "beat:4=2.0s 网格残差 2ms")
        # criterion 1：网格残差超 30ms -> fail
        g_bad = json.loads(json.dumps(grid)); g_bad["residualMs"] = 45.0
        sb.json("work/beat_data.json", g_bad)
        st, det = run_g14()
        _record(results, "G14", "criterion_residual", {"fail"}, st, det or "", "residualMs=45 > 30")
        # criterion 2：锚点落点与声明相差 0.6s -> fail
        sb.json("work/beat_data.json", grid)
        sb.json("work/cues.json", {"cues": [{"at": "beat:4", "t": 2.6, "type": "impact"}]})
        st, det = run_g14()
        _record(results, "G14", "criterion_misaligned", {"fail"}, st, det or "", "beat:4 声明 t=2.6（应 2.0）")
        # criterion 3：旧网格（musicFp 不匹配当前 music.wav）-> fail
        sb.json("work/cues.json", cues)
        g_old = json.loads(json.dumps(grid)); g_old["musicFp"] = "0000000000000000"
        sb.json("work/beat_data.json", g_old)
        st, det = run_g14()
        _record(results, "G14", "criterion_stale_grid", {"fail"}, st, det or "", "musicFp 与 work/music.wav 不一致")
        # criterion 4：有锚点但没有网格 -> fail（不是 skipped）
        os.remove(os.path.join(sb.work, "beat_data.json"))
        st, det = run_g14()
        _record(results, "G14", "criterion_missing_grid", {"fail"}, st, det or "", "beat_data.json 缺失但有 beat: 锚点")
        # parse：cues.json 坏 JSON -> fail（读不了不能当「没有锚点」）
        sb.write("work/cues.json", "{broken")
        st, det = run_g14()
        _record(results, "G14", "parse_error", {"fail"}, st, det or "", "cues.json 坏 JSON")
        # 证据级：没有 beat:/bar: 锚点 -> skipped（不是 pass）
        sb.json("work/beat_data.json", grid)
        sb.json("work/cues.json", {"cues": [{"at": "l01+0.2", "t": 0.2}]})
        st, det = run_g14()
        _record(results, "G14", "no_anchors_skipped", {"skipped"}, st, det or "", "无卡点锚点应按 skipped")
        # 引用 filmkit.cue_time 的一致性（把「官方解析」与门禁分开，防止工具链被换）
        assert abs(float(K.cue_time("beat:4", beat_data=grid)) - 2.0) < 1e-6
    finally:
        sb.close()
    return results


# ================================================================ G15：时长下限（brief「不少于」）
def inject_g15():
    import render as R
    results = []
    sb = Sandbox("g15")
    try:
        # clean：target_sec=20，实测 25s -> pass
        lg = _ledger(sb)
        script = {"title": "x", "lines": [], "_style": {"target_sec": 20.0}}
        _quiet(R._qa_duration_gate, lg, {"total": 25.0}, script)
        _record(results, "G15", "clean", {"pass"}, _item_status(lg, "G15"), "", "25s ≥ 20s")
        # criterion：实测 12s < 20*0.97 -> fail
        lg = _ledger(sb)
        _quiet(R._qa_duration_gate, lg, {"total": 12.0}, script)
        _record(results, "G15", "criterion", {"fail"}, _item_status(lg, "G15"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G15"), ""))[:160], "12s < 下限 19.4s")
        # parse：target_sec 非数字（配置错误）-> fail（不能 n/a 掉）
        lg = _ledger(sb)
        _quiet(R._qa_duration_gate, lg, {"total": 25.0}, {"title": "x", "lines": [], "_style": {"target_sec": "二十秒"}})
        _record(results, "G15", "parse_error", {"fail"}, _item_status(lg, "G15"),
                str(next((x.get("detail") for x in lg.items if x.get("id") == "G15"), ""))[:160], "target_sec 非数字")
    finally:
        sb.close()
    return results


# ================================================================ 注入器注册表
INJECTORS = {
    "G7": ("字幕条数 = 剧本句数", inject_g7),
    "G8": ("首尾之外无长黑帧", inject_g8),
    "G9": ("帧级深检（闪烁/空窗/同步）", inject_g9),
    "G11": ("全片 VMAF / SSIM 画质（假 qavmaf 接线）", inject_g11),
    "G13": ("版式文字冲突（真实 qatext + 假 scenes_mod）", inject_g13),
    "G14": ("节拍网格 / 锚点落点", inject_g14),
    "G15": ("时长下限（brief「不少于」）", inject_g15),
}

# 新 advisory 门禁（G18–G22）的扩展位：当前 render.py 尚未实现这些门禁，故不注入；
# 等接线后按同一契约实现 inject_g18() ... 返回 _record(...) 列表并登记到这里即可。
ADVISORY_INJECTORS = {}


def run(only=None):
    keys = list(INJECTORS.keys())
    if only:
        want = [x.strip().upper() for x in str(only).split(",") if x.strip()]
        unknown = [x for x in want if x not in INJECTORS]
        if unknown:
            raise SystemExit("未知门禁：%s（可用：%s）" % (",".join(unknown), ",".join(keys)))
        keys = [k for k in keys if k in want]
    all_results, crashed = [], []
    for gid in keys:
        title, fn = INJECTORS[gid]
        try:
            res = fn()
            all_results.extend(res)
        except Exception as exc:                              # noqa: BLE001
            crashed.append({"gate": gid, "kind": "crash", "ok": False,
                            "detail": "%s: %s" % (type(exc).__name__, exc), "injected": ""})
    return all_results, crashed


def _status_ok(res):
    """单条注入是否通过：clean=确实 pass；criterion 必须 fail；证据/解析级必须非 pass。"""
    if res.get("kind") == "clean":
        return res.get("got") == "pass"
    if res.get("kind") == "criterion" or str(res.get("kind")).startswith("criterion_"):
        return res.get("got") == "fail"
    # evidence_empty / sync_unjudged / parse_error / no_anchors_skipped 等：落在 expected 集合内即非 pass
    return res.get("got") in (res.get("expected") or []) and res.get("got") != "pass"


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                     # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description="门禁故障注入自测：向 G7/G8/G9/G11/G13/G14/G15 注入合成故障，断言必须非 pass")
    ap.add_argument("--run", action="store_true", help="跑全部注入（或配合 --only）；有门禁「注入后没红」退出码 1")
    ap.add_argument("--only", default="", help="只跑指定门禁，逗号分隔，如 G7,G14")
    ap.add_argument("--list", action="store_true", help="列出注入器")
    ap.add_argument("--json", action="store_true", help="stdout 只输出 JSON")
    a = ap.parse_args(argv)
    if a.list or not a.run:
        if a.json:
            print(json.dumps({"gates": {k: v[0] for k, v in INJECTORS.items()}}))
        else:
            for k, (t, _fn) in INJECTORS.items():
                print("  %-4s %s" % (k, t))
            print("  用法：python tools/fault_inject.py --run [--only G7,G14] [--json]")
        return 0
    results, crashed = run(a.only or None)
    for r in results:
        r["ok"] = _status_ok(r)
    survived = [r for r in results if (not r["ok"]) and r["kind"] != "clean"]
    clean_bad = [r for r in results if r["kind"] == "clean" and not r["ok"]]
    failed = bool(survived or clean_bad or crashed)
    summary = {"total": len(results), "ok": sum(1 for r in results if r["ok"]),
               "survived": len(survived), "cleanBad": len(clean_bad), "crashed": len(crashed),
               "gates": sorted({r["gate"] for r in results})}
    if a.json:
        print(json.dumps({"ok": not failed, "summary": summary, "results": results, "crashed": crashed}, ensure_ascii=False))
        return 1 if failed else 0
    cur_gate = None
    for r in results:
        if r["gate"] != cur_gate:
            cur_gate = r["gate"]
            print("== %s %s" % (r["gate"], INJECTORS.get(r["gate"], ("",))[0]))
        print("   [%s] %-24s 期望=%-14s 实测=%-8s %s"
              % ("PASS" if r["ok"] else "FAIL", r["kind"], "/".join(r.get("expected") or []),
                 r.get("got"), (r.get("detail") or "")[:90]))
    for c in crashed:
        print("   [CRASH] %s %s" % (c["gate"], c["detail"]))
    if survived:
        print("!! 注入后门禁仍存活（该红没红，门禁没有牙）：" + "、".join("%s:%s" % (r["gate"], r["kind"]) for r in survived))
    if clean_bad:
        print("!! 干净基线未记 pass（夹具脏或门禁坏了）：" + "、".join(r["gate"] for r in clean_bad))
    print("== 故障注入汇总：%d 条注入 · 目标门禁 %d 个 · 存活 %d · 基线坏 %d · 崩溃 %d → %s"
          % (summary["total"], len(summary["gates"]), summary["survived"], summary["cleanBad"],
             summary["crashed"], "PASS" if not failed else "FAIL"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
