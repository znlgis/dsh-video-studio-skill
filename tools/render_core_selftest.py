# -*- coding: utf-8 -*-
"""render_core_selftest.py — 渲染/编排/胶片核心修复的只读回归（不联网、不出完整成片）。

覆盖：
  1. _apply_type_hold 混合 hold/非 hold 场景平移（竖屏）
  2. filmkit.tts 读音词典/显示文本下缓存命中（详细版在 filmkit.py --selftest）
  3. hybrid 使用 filmkit.FFMPEG/ffprobe_path() 且探测失败不吞
  4. _scene_chunk_stamp 含 _no_subs，切换后不复用旧段
  5. --batch 透传缺失的逐片 CLI 开关 / 互斥项显式报错
  6. st_layout 写 sub.srt/sub.ass 时传 sub_max_hold

运行：python tools/render_core_selftest.py   （unittest，verbosity=2）
"""
from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(ROOT, "skills", "video-studio", "assets")
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

FFMPEG_BIN = os.path.join(
    os.environ.get("TEMP", ""), "dsh-ffmpeg", "extract",
    "ffmpeg-master-latest-win64-gpl", "bin")


def _setup_stdio():
    """Windows 非 tty（CI 管道）默认 cp1252 会因 render 打印中文/全角标点而 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                           # noqa: BLE001
            pass


def _ffmpeg_env(extra=None, with_bin=False):
    """子进程环境：默认 PYTHONDONTWRITEBYTECODE，可选把临时 ffmpeg 目录前置 PATH。"""
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if with_bin or (not os.environ.get("FILMKIT_FFMPEG") and os.path.isdir(FFMPEG_BIN)):
        env["PATH"] = FFMPEG_BIN + os.pathsep + env.get("PATH", "")
        if os.path.isdir(FFMPEG_BIN):
            env.setdefault("FILMKIT_FFMPEG", os.path.join(FFMPEG_BIN, "ffmpeg.exe"))
    if extra:
        env.update(extra)
    return env


def _run_py(code, env=None, timeout=180):
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env or _ffmpeg_env(),
                       timeout=timeout)
    return p


class TypeHoldTests(unittest.TestCase):
    """#1 竖屏逐类停留：所有后续场景都必须随累计 hold 平移。"""

    def test_mixed_hold_nonhold_scenes_shift_after_hold(self):
        code = textwrap.dedent("""
            import os, sys, json
            os.environ["VIDEO_STUDIO_LAYOUT"] = "portrait"
            sys.path.insert(0, @@SCRIPTS@@)
            import render as R
            tl = {"fps": 30, "frames": 270, "total": 9.0, "scenes": [
              {"id": "a", "scene_type": "chart", "start": 0.0, "end": 3.0, "dur": 3.0,
               "voice_start": 0.2, "voice_end": 2.8, "words_abs": [{"w": "x", "start": 0.5, "end": 2.5}]},
              {"id": "b", "scene_type": "statement", "start": 3.0, "end": 6.0, "dur": 3.0,
               "voice_start": 3.2, "voice_end": 5.8, "words_abs": [{"w": "y", "start": 3.5, "end": 5.5}]},
              {"id": "c", "scene_type": "chart", "start": 6.0, "end": 9.0, "dur": 3.0,
               "voice_start": 6.2, "voice_end": 8.8, "words_abs": [{"w": "z", "start": 6.5, "end": 8.5}]},
            ]}
            out = R._apply_type_hold(tl, {}, {"legacy": False})
            print("JSON" + json.dumps(out))
            """).replace("@@SCRIPTS@@", repr(SCRIPTS))
        p = _run_py(code)
        self.assertEqual(p.returncode, 0, p.stdout[-800:] + p.stderr[-800:])
        data = json.loads([ln for ln in p.stdout.splitlines() if ln.startswith("JSON")][-1][4:])
        a, b, c = data["scenes"]
        # 正确：a +0.45 -> 0~3.45；b（非 hold）被平移 -> 3.45~6.45；c 平移 0.45 后自身再 +0.45 -> 6.45~9.9
        self.assertAlmostEqual(a["end"], 3.45, places=4)
        self.assertAlmostEqual(b["start"], 3.45, places=4)
        self.assertAlmostEqual(b["end"], 6.45, places=4)
        self.assertAlmostEqual(c["start"], 6.45, places=4)
        self.assertAlmostEqual(c["end"], 9.9, places=4)
        self.assertAlmostEqual(data["total"], 9.9, places=4)
        # 每段的 voice_start/words_abs 相对段首不漂移；voice_end 也随平移同步
        self.assertAlmostEqual(b["voice_start"], 3.65, places=4)
        self.assertAlmostEqual(b["voice_end"], 6.25, places=4)
        self.assertAlmostEqual(b["words_abs"][0]["start"], 3.95, places=4)
        self.assertAlmostEqual(c["voice_start"], 6.65, places=4)
        self.assertAlmostEqual(c["voice_end"], 9.25, places=4)
        self.assertAlmostEqual(c["words_abs"][0]["start"], 6.95, places=4)
        for s in data["scenes"]:
            self.assertAlmostEqual(s["voice_start"] - s["start"], 0.2, places=4)
            self.assertAlmostEqual(s["words_abs"][0]["start"] - s["start"], 0.5, places=4)
        # 场景首尾相接：上一段 end == 下一段 start
        for x, y in zip(data["scenes"], data["scenes"][1:]):
            self.assertAlmostEqual(x["end"], y["start"], places=4)

    def test_no_hold_scene_last_keeps_total_consistent(self):
        """chart -> statement（最后一段无 hold）：total 必须包含 hold，且不重叠。"""
        code = textwrap.dedent("""
            import os, sys, json
            os.environ["VIDEO_STUDIO_LAYOUT"] = "portrait"
            sys.path.insert(0, @@SCRIPTS@@)
            import render as R
            tl = {"fps": 30, "frames": 180, "total": 6.0, "scenes": [
              {"id": "a", "scene_type": "chart", "start": 0.0, "end": 3.0, "dur": 3.0,
               "voice_start": 0.2, "voice_end": 2.8},
              {"id": "b", "scene_type": "statement", "start": 3.0, "end": 6.0, "dur": 3.0,
               "voice_start": 3.2, "voice_end": 5.8},
            ]}
            out = R._apply_type_hold(tl, {}, {"legacy": False})
            print("JSON" + json.dumps(out))
            """).replace("@@SCRIPTS@@", repr(SCRIPTS))
        p = _run_py(code)
        self.assertEqual(p.returncode, 0, p.stdout[-800:] + p.stderr[-800:])
        data = json.loads([ln for ln in p.stdout.splitlines() if ln.startswith("JSON")][-1][4:])
        a, b = data["scenes"]
        self.assertAlmostEqual(a["end"], 3.45, places=4)
        self.assertAlmostEqual(b["start"], 3.45, places=4)
        self.assertAlmostEqual(b["end"], 6.45, places=4)
        self.assertAlmostEqual(data["total"], 6.45, places=4)
        self.assertEqual(data["frames"], int(round(6.45 * 30)))

    def test_ten_chart_cap_keeps_existing_84_behaviour(self):
        """保留 #84：10 段 chart 触发 6% 上限时 voice/words 仍不越界。"""
        code = textwrap.dedent("""
            import os, sys, json
            os.environ["VIDEO_STUDIO_LAYOUT"] = "portrait"
            sys.path.insert(0, @@SCRIPTS@@)
            import render as R
            ss = []
            for i in range(10):
                ss.append({"id": "l%02d" % (i + 1), "start": 3.4 * i, "end": 3.4 * (i + 1),
                           "voice_start": 3.4 * i + 0.55, "voice_end": 3.4 * i + 2.55,
                           "words_abs": [{"start": 3.4 * i + 0.55, "end": 3.4 * i + 1.0}],
                           "scene_type": "chart"})
            tl = {"fps": 30, "total": 34.0, "frames": 1020, "scenes": ss}
            out = R._apply_type_hold(tl, {}, {"legacy": False})
            print("JSON" + json.dumps(out))
            """).replace("@@SCRIPTS@@", repr(SCRIPTS))
        p = _run_py(code)
        self.assertEqual(p.returncode, 0, p.stdout[-800:] + p.stderr[-800:])
        data = json.loads([ln for ln in p.stdout.splitlines() if ln.startswith("JSON")][-1][4:])
        self.assertAlmostEqual(data["total"], 37.0, places=4)
        for s in data["scenes"]:
            self.assertAlmostEqual(s["voice_start"] - s["start"], 0.55, places=4)
            self.assertAlmostEqual(s["end"] - s["voice_end"], 1.15, places=4)
            self.assertAlmostEqual(s["words_abs"][0]["start"] - s["start"], 0.55, places=4)


class ChunkStampTests(unittest.TestCase):
    """#4 _scene_chunk_stamp 必须把 _no_subs 纳入逐段指纹。"""

    def test_no_subs_changes_scene_stamp(self):
        import render as R
        tl = {"fps": 30, "frames": 300, "total": 10.0, "scenes": [
            {"id": "a", "start": 0.0, "end": 10.0, "dur": 10.0, "text": "hi"}]}
        base = {"title": "T", "video": {}}
        scenes_py = os.path.join(ASSETS, "scenes.py")
        s_with = R._scene_chunk_stamp(tl, base, scenes_py, 0, 0, 300, 18, "medium", "pil")
        s_no = R._scene_chunk_stamp(tl, dict(base, _no_subs=True), scenes_py, 0, 0, 300, 18,
                                    "medium", "pil")
        self.assertNotEqual(s_with, s_no, "切换 --no-subs 后逐段指纹不变，--resume 会复用旧段")
        # 同一开关两次计算必须稳定
        self.assertEqual(s_no, R._scene_chunk_stamp(tl, dict(base, _no_subs=True), scenes_py,
                                                  0, 0, 300, 18, "medium", "pil"))
        # 只给 _no_subs=False 与不给：必须同指纹（旧段仍可复用，不误伤）
        s_false = R._scene_chunk_stamp(tl, dict(base, _no_subs=False), scenes_py, 0, 0, 300, 18,
                                       "medium", "pil")
        self.assertEqual(s_with, s_false)


class SubtitleMaxHoldTests(unittest.TestCase):
    """#6 sub_max_hold 必须同时作用于烧录字幕与外挂 sub.srt/sub.ass。"""

    def test_st_layout_passes_sub_max_hold_to_srt_and_ass(self):
        import render as R
        td = tempfile.mkdtemp(prefix="vs-rc-subhold-")
        try:
            work = os.path.join(td, "work")
            os.makedirs(work)
            shutil.copyfile(os.path.join(ASSETS, "design_fixture.json"),
                            os.path.join(work, "design.json"))
            script = {"title": "T", "sub_max_hold": 2.0, "voice": "zh-CN-YunxiNeural",
                      "lines": [{"id": "l01", "text": "这是一句足够长的旁白用于测试字幕窗口"}]}
            lines = [{"id": "l01", "text": "这是一句足够长的旁白用于测试字幕窗口",
                      "sub": "这是一句足够长的旁白", "dur": 5.0, "kind": "body"}]
            try:
                tl = R.st_layout(script, work, lines)
            except RuntimeError as exc:
                if "找不到中文字体" in str(exc):
                    self.skipTest("本机无可用中文字体：qa_text_safe 测宽需要字体；由装了 fonts-noto-cjk 的 skill job 覆盖，不等于通过")
                raise
            srt = open(os.path.join(work, "sub.srt"), encoding="utf-8").read()
            ass = open(os.path.join(work, "sub.ass"), encoding="utf-8").read()
            # voice_start=0.5；max_hold=2.0 -> t1=2.5；srt 另加 0.12 起始提前量
            self.assertIn("00:00:00,500 --> 00:00:02,620", srt, srt)
            self.assertIn("Dialogue: 0,0:00:00.50,0:00:02.62,", ass, ass.splitlines()[-1])
            # 不传/关闭 sub_max_hold 时仍是原行为（覆盖到 voice_end+0.45 再被 end-0.06 钳住）
            script2 = {"title": "T", "voice": "zh-CN-YunxiNeural",
                       "lines": [{"id": "l01", "text": "这是一句足够长的旁白用于测试字幕窗口"}]}
            tl2 = R.st_layout(script2, work, lines)
            srt2 = open(os.path.join(work, "sub.srt"), encoding="utf-8").read()
            # 不钳：voice_end+0.45=5.95 被 end-0.06=6.48... 实际由场景 end 决定；关键是与带 hold 不同
            self.assertIn("--> 00:00:06,070", srt2, srt2)
            self.assertNotEqual(srt, srt2)
            self.assertAlmostEqual(tl["total"], tl2["total"], places=4)
        finally:
            shutil.rmtree(td, ignore_errors=True)


class BatchFlagTests(unittest.TestCase):
    """#5 run_batch 不得静默丢弃逐片 CLI 开关；冲突项要在 main 层显式报错。"""

    def _args(self, **over):
        from types import SimpleNamespace as NS
        base = dict(batch="", engine="", cost=True, strict_gates=False, layout="",
                    platform="", jobs=2, segments=None, only_stale=False, resume=False,
                    no_subs=False, frame_chunks=False, reset_segments=False,
                    force_tts=False, force_music=False, strict_stale=False,
                    allow_stale=False, no_gate=False, require_proposal=False,
                    strict_scenes=False, qa_quick=False, no_asr=False,
                    no_publish=False, deterministic=False, llm_routing="",
                    llm_cache_min=None, llm_output_budget=None)
        base.update(over)
        return NS(**base)

    def test_run_batch_forwards_all_per_film_flags(self):
        import render as R
        td = tempfile.mkdtemp(prefix="vs-rc-batch-")
        film = os.path.join(td, "film.json")
        with open(film, "w", encoding="utf-8") as fh:
            json.dump({"title": "T", "lines": [{"id": "l01", "text": "x"}]}, fh)
        batch = os.path.join(td, "batch.json")
        with open(batch, "w", encoding="utf-8") as fh:
            json.dump([{"script": film, "work": os.path.join(td, "w"),
                        "out": os.path.join(td, "o.mp4")}], fh)
        cmds = []
        orig_run = R.subprocess.run

        class _P:
            returncode = 0
            stdout = "{\"ok\": true, \"errors\": [], \"warnings\": []}"
            stderr = ""

        def fake_run(cmd, *a, **kw):
            cmds.append(list(cmd))
            return _P()

        try:
            R.subprocess.run = fake_run
            a = self._args(
                batch=batch, no_subs=True, frame_chunks=True, reset_segments=True,
                only_stale=True, qa_quick=True, no_asr=True, no_publish=True,
                deterministic=True, llm_routing="r.json", llm_cache_min=0.0,
                llm_output_budget=12000)
            rc = R.run_batch(a)
        finally:
            R.subprocess.run = orig_run
            shutil.rmtree(td, ignore_errors=True)
        self.assertEqual(rc, 0)
        render_cmds = [c for c in cmds if any(str(x).endswith("render.py") for x in c)]
        self.assertEqual(len(render_cmds), 1, cmds)
        cmd = render_cmds[0]
        for flag in ("--no-subs", "--frame-chunks", "--reset-segments", "--only-stale",
                     "--qa-quick", "--no-asr", "--no-publish", "--deterministic",
                     "--llm-routing", "r.json", "--llm-cache-min", "0.0",
                     "--llm-output-budget", "12000"):
            self.assertIn(flag, cmd, "batch 子命令漏了 %s: %r" % (flag, cmd))
        # 路由数值显式为 0 不能被真假值过滤掉
        i = cmd.index("--llm-cache-min")
        self.assertEqual(cmd[i + 1], "0.0")
        # 选择器仍然隐含 --resume
        self.assertIn("--resume", cmd)

    def test_batch_plate_is_explicit_clash(self):
        code = textwrap.dedent("""
            import sys
            sys.path.insert(0, @@SCRIPTS@@)
            import render as R
            try:
                R.main()
            except SystemExit as e:
                msg = str(e.code)
                print("CLASH" + msg)
                raise SystemExit(0 if "--plate" in msg and "互斥" in msg else 3)
            """).replace("@@SCRIPTS@@", repr(SCRIPTS))
        td = tempfile.mkdtemp(prefix="vs-rc-plate-")
        try:
            batch = os.path.join(td, "b.json")
            with open(batch, "w", encoding="utf-8") as fh:
                json.dump([], fh)
            p = subprocess.run(
                [sys.executable, "-c", code, "--batch", batch, "--plate", "p.png"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                env=_ffmpeg_env(), timeout=120)
            self.assertEqual(p.returncode, 0, p.stdout[-500:] + p.stderr[-500:])
            self.assertIn("--plate", p.stdout)
        finally:
            shutil.rmtree(td, ignore_errors=True)


class HybridFfmpegTests(unittest.TestCase):
    """#3 hybrid 走 filmkit.FFMPEG/ffprobe_path()；缺失命令给明确 SystemExit 而非 traceback/吞掉。"""

    def test_run_missing_exe_is_clear_systemexit(self):
        H = importlib.import_module("hybrid")
        with self.assertRaises(SystemExit) as cm:
            H._run(["definitely-not-a-real-ffmpeg-xyz"], "probe")
        msg = str(cm.exception)
        self.assertIn("找不到可执行文件", msg)
        self.assertIn("FILMKIT_FFMPEG", msg)

    def test_has_audio_and_duration_do_not_swallow_missing_ffprobe(self):
        H = importlib.import_module("hybrid")
        orig = H.K.ffprobe_path
        H.K.ffprobe_path = lambda *a, **k: "definitely-not-a-real-ffprobe-xyz"
        try:
            with self.assertRaises(SystemExit) as cm:
                H._has_audio("whatever.mp4")
            self.assertIn("找不到 ffprobe", str(cm.exception))
            with self.assertRaises(SystemExit) as cm2:
                H._duration("whatever.mp4")
            self.assertIn("找不到 ffprobe", str(cm2.exception))
        finally:
            H.K.ffprobe_path = orig

    def test_ffprobe_failure_is_not_treated_as_no_audio(self):
        H = importlib.import_module("hybrid")
        td = tempfile.mkdtemp(prefix="vs-rc-probe-")
        orig = H.K.ffprobe_path
        try:
            bogus = os.path.join(td, "not_a_video.mp4")
            with open(bogus, "wb") as fh:
                fh.write(b"not a media file")
            with self.assertRaises(SystemExit) as cm:
                H._has_audio(bogus)
            self.assertIn("ffprobe", str(cm.exception))
            with self.assertRaises(SystemExit):
                H._duration(bogus)
        finally:
            H.K.ffprobe_path = orig
            shutil.rmtree(td, ignore_errors=True)

    def test_hybrid_uses_configured_ffmpeg_without_path(self):
        """PATH 里没有 ffmpeg，但 FILMKIT_FFMPEG 指向真实二进制：hybrid 应能解析并跑通。"""
        ff = os.path.join(FFMPEG_BIN, "ffmpeg.exe")
        if not os.path.isfile(ff):
            self.skipTest("临时 ffmpeg 不存在：%s" % FFMPEG_BIN)
        td = tempfile.mkdtemp(prefix="vs-rc-hyb-")
        try:
            with open(os.path.join(td, "footage.json"), "w", encoding="utf-8") as fh:
                json.dump({"video": {"width": 64, "height": 64, "fps": 10}}, fh)
            code = textwrap.dedent("""
                import os, sys, json, types, importlib
                sys.path.insert(0, @@SCRIPTS@@)
                from PIL import Image
                td = os.path.dirname(os.path.abspath("footage.json"))
                png = os.path.join(td, "card.png")
                Image.new("RGB", (64, 64), (20, 40, 90)).save(png)
                H = importlib.import_module("hybrid")
                a = types.SimpleNamespace(footage="footage.json", work=os.path.join(td, "work"),
                    end_card=png, end_card_seconds=0.5)
                seg = H.stage_endcard(a)
                print("SEG" + seg + "|" + os.path.basename(H.K.FFMPEG))
                print("PROBE" + H.K.ffprobe_path())
                """).replace("@@SCRIPTS@@", repr(SCRIPTS))
            env = _ffmpeg_env({"FILMKIT_FFMPEG": ff, "FILMKIT_FFPROBE":
                               os.path.join(FFMPEG_BIN, "ffprobe.exe")})
            # 去掉 PATH 里的 ffmpeg / ffprobe 目录：只用 FILMKIT_FFMPEG
            env["PATH"] = os.pathsep.join(
                p for p in env.get("PATH", "").split(os.pathsep)
                if p and not os.path.isfile(os.path.join(p, "ffmpeg.exe")))
            p = subprocess.run([sys.executable, "-c", code], cwd=td, capture_output=True,
                               text=True, encoding="utf-8", errors="replace", env=env, timeout=180)
            self.assertEqual(p.returncode, 0, p.stdout[-1000:] + p.stderr[-1000:])
            self.assertIn("SEG", p.stdout)
            self.assertIn("ffprobe", p.stdout.lower())
            seg = [ln for ln in p.stdout.splitlines() if ln.startswith("SEG")][-1][3:].split("|")[0]
            self.assertTrue(os.path.isfile(seg), seg)
        finally:
            shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    _setup_stdio()
    unittest.main(verbosity=2)
