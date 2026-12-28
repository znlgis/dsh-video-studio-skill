#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""tts_local_selftest.py — P1-5 本地 TTS 可选后端 + 配音时长适配自测（不联网）。

覆盖：
  1. fit_tts_to_slot 纯函数：accept / stretch / regen（步进与夹紧）/ 非法入参 / 词级缩放；
  2. 通用命令模板：环境变量 VS_TTS_LOCAL_CMD（列表/字符串）、{out}/{voice}/{text}/stdin、
     WAV 时长测量、trim、无词级时间戳时 words_ok=False；
  3. 缺配置/缺可执行文件 -> KnownCallError（明确指引，不卡 unknown）；
  4. piper / kokoro 自动探测（用 shutil.which 打桩，不依赖真实安装）；
  5. voicekit：tts.backend=local 允许本地声线 id；edge 后端仍严格拒绝；
  6. filmkit 集成：后端 "local" 端到端合成、回执/缓存命中、配置指纹变化；
  7. 配置指纹随命令/模型变化。

跑法：python tools/tts_local_selftest.py
缺 numpy/ffmpeg 的用例会标 SKIP（不算通过也不失败）；本机有 ffmpeg 时走真实解码分支。
"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile
import threading
import wave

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

import tts_local as TL                                     # noqa: E402

RESULTS = []
_LOCK = threading.Lock()


def check(name, fn):
    try:
        detail = fn()
        RESULTS.append((name, True, str(detail or "")))
        print("  [PASS] %s  %s" % (name, detail or ""))
    except Exception as exc:                                # noqa: BLE001
        RESULTS.append((name, False, "%s: %s" % (type(exc).__name__, exc)))
        print("  [FAIL] %s  %s: %s" % (name, type(exc).__name__, exc))


def _tmp():
    return tempfile.mkdtemp(prefix="vs_ttslocal_")


FAKE_CMD = r'''
import os, sys, wave, math, struct
args = sys.argv[1:]
out = args[0] if args else ""
voice = args[1] if len(args) > 1 else ""
text = args[2] if len(args) > 2 else sys.stdin.buffer.read().decode("utf-8", "replace")
log = os.environ.get("FAKE_TTS_LOG", "")
if log:
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(json_dumps({"voice": voice, "text": text}))
if os.environ.get("FAKE_TTS_FAIL") == "1":
    sys.stderr.write("fake failure\n")
    sys.exit(3)
sr = 24000
# 0.2s 静音 + 0.4s 正弦 + 0.2s 静音：便于验证 trim
n = int(sr * 0.8)
lead = int(sr * 0.2)
tone = int(sr * 0.4)
frames = bytearray()
for i in range(n):
    if lead <= i < lead + tone:
        v = 0.3 * math.sin(2 * math.pi * 440.0 * (i - lead) / sr)
    else:
        v = 0.0
    frames += struct.pack("<h", int(v * 32767))
with wave.open(out, "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(sr)
    w.writeframes(bytes(frames))
'''


def _prep_fake(d):
    p = os.path.join(d, "fake_tts.py")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("import json\ndef json_dumps(o):\n    return json.dumps(o, ensure_ascii=False)\n"
                 + FAKE_CMD)
    return p


def _with_env(**kw):
    old = {}
    for k, v in kw.items():
        old[k] = os.environ.get(k)
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    return old


def _restore_env(old):
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


# ---------------------------------------------------------------- 1 fit_tts_to_slot
def t_fit():
    a = TL.fit_tts_to_slot(5.0, 5.02)
    assert a["action"] == "accept" and a["within_tolerance"] is True, "容差内应 accept：%r" % a
    assert abs(a["ratio"] - 5.02 / 5.0) < 1e-4, "ratio 公式不对"
    s = TL.fit_tts_to_slot(5.0, 5.5)
    assert s["action"] == "stretch" and abs(s["stretch_ratio"] - 1.1) < 1e-6, \
        "5.0 -> 5.5 应 stretch ratio=1.1：%r" % s
    assert abs(s["rate_pct"] - ((5.0 / 5.5 - 1.0) * 100.0)) < 0.02, "rate_pct 公式不对：%r" % s
    s2 = TL.fit_tts_to_slot(5.0, 4.2)
    assert s2["action"] == "stretch" and abs(s2["stretch_ratio"] - 0.84) < 1e-6, \
        "5.0 -> 4.2 应 stretch ratio=0.84：%r" % s2
    # 超范围：重合成；rate = (actual/target - 1)*100，步进 25，最多 3 步
    r = TL.fit_tts_to_slot(4.0, 6.0)
    assert r["action"] == "regen" and abs(r["rate_pct"] - (-33.3333)) < 0.05, "rate 公式不对：%r" % r
    assert r["regen_rate_pct"] == -30.0, "rate 应夹到下限 -30%%：%r" % r
    assert r["rate_steps"] == [-25.0, -30.0], "步进计划不对：%r" % r["rate_steps"]
    r2 = TL.fit_tts_to_slot(4.0, 2.0)
    assert r2["action"] == "regen" and r2["rate_pct"] == 100.0 and r2["regen_rate_pct"] == 50.0, \
        "rate 应夹到上限 +50%%：%r" % r2
    assert r2["rate_steps"] == [25.0, 50.0], "上限步进不对：%r" % r2["rate_steps"]
    r3 = TL.fit_tts_to_slot(3.0, 4.5)
    assert r3["action"] == "regen" and r3["regen_rate_pct"] == -30.0, "3->4.5 应 regen：%r" % r3
    # 比值容差：target 1.5% 偏长（即使秒差 > tolerance_s）也接受
    r4 = TL.fit_tts_to_slot(10.0, 10.15)
    assert r4["action"] == "accept", "1.5%% 比值偏差应 accept：%r" % r4
    # 词级时间戳按 ratio 缩放（不改入参）
    words = [{"text": "a", "start": 0.1, "dur": 0.2, "end": 0.3}]
    sw = TL.fit_tts_to_slot(5.0, 5.5, words=words)["scaled_words"]
    assert abs(sw[0]["start"] - 0.11) < 1e-6 and abs(sw[0]["end"] - 0.33) < 1e-6, "词级缩放不对"
    assert words[0]["start"] == 0.1, "不应修改入参 words"
    for bad in ((0, 2), (2, 0), (-1, 2), (float("nan"), 2), ("x", 2)):
        try:
            TL.fit_tts_to_slot(*bad)
        except ValueError:
            pass
        else:
            raise AssertionError("非法入参未抛 ValueError：%r" % (bad,))
    return "accept/stretch/regen 公式与夹紧/步进/词级缩放/非法入参全部符合"


# ---------------------------------------------------------------- 2 命令模板
def t_cmd_template():
    d = _tmp()
    old = _with_env(VS_TTS_LOCAL_CMD=None, VS_PIPER_CMD=None, VS_KOKORO_CMD=None)
    try:
        fake = _prep_fake(d)
        log = os.path.join(d, "calls.log")
        os.environ["FAKE_TTS_LOG"] = log
        # 列表模板 + {out}/{voice}/{text} 作为参数
        cmd = json.dumps([sys.executable, fake, "{out}", "{voice}", "{text}"])
        os.environ["VS_TTS_LOCAL_CMD"] = cmd
        out = os.path.join(d, "work", "tts", "l01.mp3")
        row = TL.tts("测试文本", out, voice="zh_CN-huayan-medium", trim=False, backend="local")
        assert os.path.isfile(row["path"]) and row["dur"] > 0.7, "未产出有效 WAV：%r" % row
        assert row["trimmed"] is False and row["words"] == [] and row["words_ok"] is False, \
            "本地后端不应伪造词级：%r" % row
        assert row["local_engine"] == "generic" and row["local_cmd_source"].startswith("env:"), \
            "来源标注不对：%r" % row
        calls = [json.loads(x) for x in open(log, encoding="utf-8").read().splitlines()]
        assert calls[0]["voice"] == "zh_CN-huayan-medium" and calls[0]["text"] == "测试文本", \
            "占位符替换不对：%r" % calls
        # 字符串模板 + 无 {text}：文本走 stdin；trim=True 时裁掉首尾静音（0.8s -> 约 0.5s）
        log2 = os.path.join(d, "calls2.log")
        os.environ["FAKE_TTS_LOG"] = log2
        os.environ["VS_TTS_LOCAL_CMD"] = "%s %s {out}" % (sys.executable, fake)
        out2 = os.path.join(d, "work2", "tts", "l02.mp3")
        row2 = TL.tts("来自stdin的文本", out2, voice="v", trim=True, trim_db=-42.0, backend="local")
        assert row2["trimmed"] is True and 0.45 <= row2["dur"] <= 0.62, \
            "trim=True 应裁到约 0.5s：%r" % row2
        calls2 = [json.loads(x) for x in open(log2, encoding="utf-8").read().splitlines()]
        assert calls2[0]["text"] == "来自stdin的文本", "无 {text} 时文本应走 stdin：%r" % calls2
        # 命令失败（非零退出）-> KnownCallError，且不留半截目标
        os.environ["FAKE_TTS_FAIL"] = "1"
        try:
            TL.tts("失败", os.path.join(d, "work3", "tts", "l03.mp3"), trim=False)
        except Exception as exc:                            # noqa: BLE001
            assert "KnownCallError" in type(exc).__name__ or "退出码 3" in str(exc), \
                "命令失败应抛 KnownCallError：%r" % exc
            assert "退出码 3" in str(exc) and "fake failure" in str(exc), "错误未带 stderr：%r" % exc
        else:
            raise AssertionError("失败命令没有抛错")
        os.environ.pop("FAKE_TTS_FAIL", None)
        return "列表/字符串模板 + 占位符/stdin + WAV 测长 + trim + 失败清晰报错"
    finally:
        _restore_env(old)
        for k in ("FAKE_TTS_LOG", "FAKE_TTS_FAIL"):
            os.environ.pop(k, None)
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 3 缺配置 / 缺命令
def t_missing_guidance():
    d = _tmp()
    old = _with_env(VS_TTS_LOCAL_CMD=None, VS_PIPER_CMD=None, VS_KOKORO_CMD=None,
                    VS_PIPER_MODEL=None)
    real_which = shutil.which
    try:
        shutil.which = lambda *a, **k: None
        out = os.path.join(d, "work", "tts", "l01.mp3")
        try:
            TL.tts("x", out, trim=False)
        except Exception as exc:                            # noqa: BLE001
            msg = str(exc)
            assert "KnownCallError" in type(exc).__name__, "应是 KnownCallError：%s" % type(exc)
            assert "VS_TTS_LOCAL_CMD" in msg and "work/tts_local.json" in msg and "edge" in msg, \
                "缺配置指引不完整：%s" % msg
        else:
            raise AssertionError("无任何本地后端时没有报错")
        # 配了不存在的可执行文件 -> KnownCallError
        os.environ["VS_TTS_LOCAL_CMD"] = json.dumps(["definitely-not-a-real-exe-xyz", "{out}"])
        try:
            TL.tts("x", out, trim=False)
        except Exception as exc:                            # noqa: BLE001
            assert "命令不存在" in str(exc), "缺可执行文件提示不清：%s" % exc
        else:
            raise AssertionError("不存在的可执行文件没有报错")
        return "缺配置/缺可执行文件均抛 KnownCallError 并给出配置指引"
    finally:
        shutil.which = real_which
        _restore_env(old)
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 4 auto detect
def t_auto_detect():
    d = _tmp()
    old = _with_env(VS_TTS_LOCAL_CMD=None, VS_PIPER_CMD=None, VS_KOKORO_CMD=None,
                    VS_PIPER_MODEL=None)
    real_which = shutil.which
    try:
        model = os.path.join(d, "zh_CN-huayan-medium.onnx")
        open(model, "wb").write(b"fake-onnx")
        # piper 在 PATH（kokoro 不在）：有模型 -> 自动模板；无模型 -> 明确报缺模型
        shutil.which = lambda name, *a, **k: (os.path.join(d, "piper.exe")
                                              if name == "piper" else None)
        os.environ["VS_PIPER_MODEL"] = model
        info = TL.resolve_command(os.path.join(d, "work", "tts", "l01.mp3"), voice="zh_CN-huayan-medium")
        assert info["engine"] == "piper" and info["source"] == "auto:piper", "piper 未自动探测：%r" % info
        assert "--model" in info["argv"] and model in info["argv"], "piper 模板未带模型：%r" % info
        os.environ.pop("VS_PIPER_MODEL", None)
        try:
            TL.resolve_command(os.path.join(d, "work", "tts", "l01.mp3"), voice="zh_CN-huayan-medium")
        except Exception as exc:                            # noqa: BLE001
            assert "piper" in str(exc) and "模型" in str(exc), "缺模型提示不清：%s" % exc
        else:
            raise AssertionError("piper 缺模型没有报错")
        # 显式 hint=kokoro 时直接走 kokoro 自动模板（此时 PATH 里只有 piper 时仍应报缺 kokoro）
        try:
            TL.resolve_command(os.path.join(d, "work", "tts", "l01.mp3"), voice="zf_xiaobei",
                               engine_hint="kokoro")
        except Exception as exc:                            # noqa: BLE001
            assert "kokoro" in str(exc), "hint=kokoro 缺 kokoro 时提示不清：%s" % exc
        else:
            raise AssertionError("hint=kokoro 但 PATH 无 kokoro 竟然成功")
        shutil.which = lambda name, *a, **k: (os.path.join(d, "kokoro.exe")
                                              if name in ("kokoro", "kokoro-tts") else None)
        info2 = TL.resolve_command(os.path.join(d, "work", "tts", "l01.mp3"), voice="zf_xiaobei",
                                   engine_hint="kokoro")
        assert info2["engine"] == "kokoro" and "--voice" in info2["argv"], "kokoro 未自动探测：%r" % info2
        # 工作区配置优先于自动探测（cmd + timeout）
        wd = os.path.join(d, "work", "tts")
        os.makedirs(wd, exist_ok=True)
        json.dump({"cmd": [sys.executable, "fake.py", "{out}"], "engine": "custom", "timeout": 12},
                  open(os.path.join(d, "work", "tts_local.json"), "w", encoding="utf-8"))
        info3 = TL.resolve_command(os.path.join(wd, "l01.mp3"), voice="v")
        assert info3["source"] == "work:tts_local.json" and info3["engine"] == "custom" \
            and info3["timeout"] == 12.0, "work 配置未生效：%r" % info3
        return "piper/kokoro 自动探测 + 缺模型指引 + work/tts_local.json 优先"
    finally:
        shutil.which = real_which
        _restore_env(old)
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 5 voicekit local voices
def t_voicekit_local():
    try:
        import voicekit as VK
        import stylekit as ST
    except Exception as exc:                                # noqa: BLE001
        return "SKIP: voicekit/stylekit 不可用（%s）" % exc
    design = {"audio": {"voice": {"mode": "local", "id": "zh_CN-huayan-medium",
                                  "map": {"hook": "zh_CN-huayan-medium"}}}}
    script = {"title": "本地声线测试", "design": design,
              "lines": [{"id": "l01", "kind": "hook", "text": "第一句。"},
                        {"id": "l02", "kind": "body", "text": "第二句。"}]}
    # 未写 tts.backend：默认 edge，本地声线 id 必须仍被拒
    try:
        VK.voice_plan(script)
    except ValueError as exc:
        assert "edge voice id" in str(exc), "edge 模式下错误信息应指向 edge voice id：%s" % exc
    else:
        raise AssertionError("edge 模式下本地声线 id 竟然通过校验")
    # 显式 tts.backend=local：放行本地声线（含 map 与 lines[].voice）
    s2 = dict(script, tts={"backend": "local"})
    vp = VK.voice_plan(s2)
    assert all(r["voice"] == "zh_CN-huayan-medium" for r in vp), "本地声线计划不对：%r" % vp
    assert "local_backend" in vp[0]["reason"] and "unmeasured_voice" in vp[0]["reason"], \
        "local 计划 reason 应标注 local_backend/unmeasured_voice：%r" % vp[0]["reason"]
    s3 = dict(script, tts={"backend": "local:piper"}, lines=[
        {"id": "l01", "kind": "hook", "text": "第一句。", "voice": "zh_CN-huayan-medium"},
        {"id": "l02", "kind": "body", "text": "第二句。"}])
    vp3 = VK.voice_plan(s3)
    assert vp3[0]["voice"] == "zh_CN-huayan-medium", "lines[].voice 本地 id 未生效"
    # 非法本地声线（空白/超长）仍拒绝
    bad = dict(script, tts={"backend": "local"},
               design={"audio": {"voice": {"mode": "local", "id": "bad voice id"}}})
    try:
        VK.voice_plan(bad)
    except ValueError as exc:
        assert "本地" in str(exc), "非法本地声线报错不清晰：%s" % exc
    else:
        raise AssertionError("非法本地声线没有报错")
    # edge 合法声线在 local 后端下也放行（混用不炸）
    s4 = dict(script, tts={"backend": "local", "voice": "zh-CN-YunxiNeural"})
    assert VK.voice_plan(s4)[0]["voice"] == "zh-CN-YunxiNeural", "local 后端下 edge id 不应被拒"
    return "edge 严格校验不变；local 后端放行本地声线/map/lines[].voice 并标注 local_backend"


# ---------------------------------------------------------------- 6/7 filmkit 集成
def t_filmkit_local_backend():
    try:
        import filmkit as K
        import numpy as np  # noqa: F401
    except Exception as exc:                                # noqa: BLE001
        return "SKIP: 缺 filmkit/numpy（%s）" % exc
    d = _tmp()
    old_env = _with_env(VS_TTS_LOCAL_CMD=None, VS_PIPER_CMD=None, VS_KOKORO_CMD=None,
                        VS_PIPER_MODEL=None)
    try:
        fake = _prep_fake(d)
        log = os.path.join(d, "calls.log")
        os.environ["FAKE_TTS_LOG"] = log
        os.environ["VS_TTS_LOCAL_CMD"] = json.dumps(
            [sys.executable, fake, "{out}", "{voice}", "{text}"])
        work = os.path.join(d, "work")
        mp3 = os.path.join(work, "tts", "l01.mp3")
        K.register_tts_backend("local", TL.tts, note="tts_local:local")
        m1 = K.tts("本地后端第一句", mp3, voice="zh_CN-huayan-medium",
                   backend="local", words=False)
        assert m1["backend"] == "local" and m1["dur"] > 0.1, "local 后端返回异常：%r" % m1
        assert m1.get("requestHash") and m1.get("callReceipt"), "local 合成缺回执字段"
        rec = json.load(open(m1["callReceipt"], encoding="utf-8"))
        reqp = rec["request"]["params"]
        assert reqp.get("backend") == "local" and reqp.get("local_config"), \
            "本地后端的请求/回执应记录 local_config 指纹：%r" % reqp
        calls1 = open(log, encoding="utf-8").read().splitlines()
        m2 = K.tts("本地后端第一句", mp3, voice="zh_CN-huayan-medium",
                   backend="local", words=False)
        calls2 = open(log, encoding="utf-8").read().splitlines()
        assert len(calls2) == len(calls1) == 1, "第二次调用应命中缓存不重复执行命令"
        assert m2["dur"] == m1["dur"], "缓存返回的时长不一致"
        # 配置指纹随命令/模型变化
        fp1 = TL.config_fingerprint(mp3)
        os.environ["VS_TTS_LOCAL_CMD"] = json.dumps(
            [sys.executable, fake, "{out}", "{voice}", "{text}", "extra"])
        fp2 = TL.config_fingerprint(mp3)
        assert fp1 != fp2, "命令模板变化后配置指纹未变"
        # 缺命令（KnownCallError）-> filmkit 只释放 claim，不写 unknown，可直接重试
        os.environ["VS_TTS_LOCAL_CMD"] = "definitely-not-a-real-exe-xyz {out}"
        mp3f = os.path.join(work, "tts", "l02.mp3")
        try:
            K.tts("会失败", mp3f, voice="v", backend="local", words=False)
        except RuntimeError as exc:
            assert "确定性失败" in str(exc) and "可直接重试" in str(exc), \
                "KnownCallError 在 filmkit 的错误形态不对：%s" % exc
        else:
            raise AssertionError("缺命令没有失败")
        ledger = os.path.join(work, "callclaims")
        n_unk = len(os.listdir(os.path.join(ledger, "unknown"))) \
            if os.path.isdir(os.path.join(ledger, "unknown")) else 0
        assert n_unk == 0, "确定性失败不应写 unknown（否则卡死）"
        # auto-register：不预先注册时，tts(backend="local") 也能懒注册成功
        K.TTS_BACKENDS.pop("local", None)
        os.environ["VS_TTS_LOCAL_CMD"] = json.dumps(
            [sys.executable, fake, "{out}", "{voice}", "{text}"])
        m3 = K.tts("懒注册", os.path.join(work, "tts", "l03.mp3"), voice="v",
                   backend="local", words=False)
        assert m3["dur"] > 0.1 and "local" in K.TTS_BACKENDS, "filmkit 没有懒加载 tts_local"
        # 后端名列表包含 local 变体且 edge 仍在第一位
        names = K.tts_backend_names()
        assert names[0] == "edge", "默认后端必须仍是 edge：%r" % names
        return "local 端到端合成 + 回执/缓存命中 + 配置指纹 + KnownCallError 不阻塞 + 懒注册"
    finally:
        for _n in TL.BACKEND_NAMES:
            K.TTS_BACKENDS.pop(_n, None)
        _restore_env(old_env)
        for k in ("FAKE_TTS_LOG", "FAKE_TTS_FAIL"):
            os.environ.pop(k, None)
        shutil.rmtree(d, ignore_errors=True)


def main(argv=None):
    print("== tts_local selftest ==")
    check("1 fit_tts_to_slot 时长适配纯函数", t_fit)
    check("2 通用命令模板（占位符/stdin/WAV/trim）", t_cmd_template)
    check("3 缺配置/缺命令的 KnownCallError 指引", t_missing_guidance)
    check("4 piper/kokoro 自动探测 + work 配置", t_auto_detect)
    check("5 voicekit 本地声线校验", t_voicekit_local)
    check("6/7 filmkit 集成 + 配置指纹", t_filmkit_local_backend)
    npass = sum(1 for _n, ok, _d in RESULTS if ok)
    nskip = sum(1 for _n, ok, d in RESULTS if ok and str(d).startswith("SKIP"))
    print("-" * 64)
    print("tts_local selftest: PASS %d / %d（其中 SKIP %d）" % (npass, len(RESULTS), nskip))
    return 0 if npass == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
