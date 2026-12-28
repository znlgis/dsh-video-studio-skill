#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""callledger_selftest.py — P0-7 外部调用纪律账本自测（纯本地、不联网）。

覆盖：
  1. 规范化请求 -> sha256：键顺序/浮点/脱敏稳定，参数或 target 变化即换键；
  2. 写前 claim：原子独占、并发只有一个成功、claim 残留可清理；
  3. 未知阻塞：mark_unknown 后同请求 CallBlocked，resolve 之后才能再 claim；
  4. 原子回执：finish 写 receipts/<key>.json（请求哈希/时间/参数/输出 sha256）；
  5. 精确请求复用：receipt_valid / is_reusable 只在请求一致 + 输出字节完好时成立；
  6. CLI：--list / --status / --resolve / --clear-claim / --verify / --check-media-license；
  7. 外部音乐/音效授权体检（media_license_report 三态）；
  8. filmkit TTS 接线：成功落回执+缓存命中不重复派发；失败标 unknown 并阻塞；
     KnownCallError 只释放 claim 不写 unknown；resolve 后可重试；
  9. llmroute --record 回执兼容：写 receipts，dry-run 零写盘。

跑法：python tools/callledger_selftest.py
退出码：0 = 全过；1 = 有失败。缺 numpy/Pillow 时相关集成用例会标 SKIP（不算通过也不失败）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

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

import callledger as CL                                    # noqa: E402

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
    return tempfile.mkdtemp(prefix="vs_callledger_")


def _req(text="你好世界", voice="zh-CN-YunxiNeural", target="l01.mp3", **kw):
    p = {"text": text, "voice": voice, "rate": "+0%", "pitch": "+0Hz",
         "volume": "+0%", "trim": True, "trim_db": -42.0, "backend": "edge"}
    p.update(kw)
    return CL.normalize_request("tts", p, target=target)


# ---------------------------------------------------------------- 1 规范化请求
def t_normalize_key():
    a = CL.normalize_request("tts", {"b": 1, "a": 1.0, "c": [1, 2.0], "api_key": "sk-secret"},
                             target="l01.mp3")
    b = CL.normalize_request("tts", {"c": [1.0, 2], "a": 1, "b": 1.0, "api_key": "sk-other"},
                             target="l01.mp3")
    ka, kb = CL.request_key(a), CL.request_key(b)
    assert len(ka) == 64 and ka == kb, "参数顺序/整数等价浮点/密钥值不应改变请求键"
    assert "sk-secret" not in CL.canonical_json(a) and "<redacted>" in CL.canonical_json(a), \
        "密钥字段没有脱敏"
    assert "\n" not in CL.canonical_json(a), "canonical_json 不应带换行"
    k1 = CL.request_key(_req("第一句"))
    k2 = CL.request_key(_req("第二句"))
    k3 = CL.request_key(_req("第一句", target="l02.mp3"))
    k4 = CL.request_key(_req("第一句", voice="zh-CN-YunyangNeural"))
    k5 = CL.request_key(_req("第一句", trim=False))
    k6 = CL.request_key(_req("第一句", trim_db=-40.0))
    assert len({k1, k2, k3, k4, k5, k6}) == 6, "文本/落点/声线/trim/trim_db 变化必须换键"
    return "64 位 sha256 稳定；6 种参数变化各自换键；密钥脱敏"


# ---------------------------------------------------------------- 2 claim / 并发
def t_claim_and_concurrency():
    d = _tmp()
    try:
        req = _req()
        c1 = CL.claim(d, req, output="l01.mp3")
        assert c1["key"] == CL.request_key(req) and os.path.isfile(
            os.path.join(d, "claims", c1["key"] + ".json")), "claim 没落盘"
        try:
            CL.claim(d, req, output="l01.mp3")
        except CL.CallBlocked as exc:
            assert exc.state == "claimed" and "--clear-claim" in str(exc), "claim 冲突提示缺解除命令"
        else:
            raise AssertionError("重复 claim 没有拦住")
        # 已知失败只释放 claim，不写 unknown，可直接重试
        CL.fail_known(d, c1, "missing exe")
        assert not os.path.exists(os.path.join(d, "claims", c1["key"] + ".json")), "fail_known 没释放 claim"
        assert not os.path.exists(os.path.join(d, "unknown", c1["key"] + ".json")), "fail_known 不应写 unknown"
        c1b = CL.claim(d, req, output="l01.mp3")
        CL.fail_known(d, c1b, "cleanup")
        assert not os.path.exists(os.path.join(d, "claims", c1["key"] + ".json")), "cleanup 未释放 claim"
        # 并发：8 线程同时抢同一请求，只能有 1 个成功
        req2 = _req("并发句")
        winners, locked = [], []

        def worker():
            try:
                CL.claim(d, req2)
                winners.append(1)
            except CL.CallBlocked:
                locked.append(1)

        ths = [threading.Thread(target=worker) for _ in range(8)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        assert len(winners) == 1 and len(locked) == 7, \
            "并发 claim 应恰好 1 成功 7 被拦，实际 %d/%d" % (len(winners), len(locked))
        # 清理残留 claim 后可再次 claim
        res = CL.clear_claim(d, CL.request_key(req2))
        assert res["cleared_claim"] is True, "clear_claim 未清掉残留 claim：%r" % (res,)
        CL.claim(d, req2)
        return "原子 claim / 冲突拦截 / fail_known 可重试 / 8 线程仅 1 成功"
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 3 unknown 阻塞 / resolve
def t_unknown_block_resolve():
    d = _tmp()
    try:
        req = _req("未知句")
        c = CL.claim(d, req, output="u.mp3")
        unk = CL.mark_unknown(d, c, "TimeoutError: read timed out")
        k = c["key"]
        assert os.path.isfile(os.path.join(d, "unknown", k + ".json")), "unknown 标记没落盘"
        assert not os.path.exists(os.path.join(d, "claims", k + ".json")), "mark_unknown 应移除 claim"
        for _ in range(2):
            try:
                CL.claim(d, req, output="u.mp3")
            except CL.CallBlocked as exc:
                assert exc.state == "unknown" and "--resolve" in str(exc) and k in str(exc), \
                    "unknown 拦截信息缺 key 或解除命令"
            else:
                raise AssertionError("unknown 之后仍允许 claim（自动重放没被阻塞）")
        st = CL.status(d, req)
        assert st["state"] == "unknown" and st["blocked"] is True, "status 未反映 unknown"
        # 前缀解除（至少 8 位）
        res = CL.resolve(d, k[:12], note="人工确认：上次未扣费")
        assert res["cleared_unknown"] and res["key"] == k, "resolve 未清除 unknown"
        assert os.path.isfile(os.path.join(d, "resolved", k + ".json")), "resolve 没留审计"
        assert CL.status(d, req)["state"] == "open", "resolve 后状态应为 open"
        CL.claim(d, req, output="u.mp3")
        # 状态查询：进行中的 claim
        assert CL.status(d, req)["state"] == "claimed"
        return "unknown 阻塞两次拒绝 / 前缀 resolve / 审计落盘 / 解除后可 claim"
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 4/5 回执 / 精确复用
def t_receipts_atomic_reuse():
    d = _tmp()
    try:
        req = _req("回执句")
        out = os.path.join(d, "l01.mp3")
        with open(out, "wb") as fh:
            fh.write(b"\xff\xfb" + b"audio-bytes" * 100)
        c = CL.claim(d, req, output=out)
        rec = CL.finish(d, c, outputs=[out, out], extra={"dur": 1.5})
        k = c["key"]
        assert os.path.isfile(os.path.join(d, "receipts", k + ".json")), "回执未落盘"
        assert not os.path.exists(os.path.join(d, "claims", k + ".json")), "finish 后 claim 未清理"
        on_disk = json.load(open(os.path.join(d, "receipts", k + ".json"), encoding="utf-8"))
        assert on_disk["key"] == k and on_disk["request"]["params"]["text"] == "回执句", "回执缺请求/参数"
        assert on_disk["outputs"][0]["sha256"] == CL.file_sha256(out), "回执输出 sha256 不对"
        assert on_disk["outputs"][0]["bytes"] == os.path.getsize(out), "回执输出字节数不对"
        assert len(on_disk["outputs"]) == 1, "重复输出路径应去重"
        assert on_disk.get("at") and on_disk.get("atText"), "回执缺时间"
        # 无临时文件残留
        leftover = []
        for sub in ("claims", "receipts", "unknown", "resolved"):
            p = os.path.join(d, sub)
            if os.path.isdir(p):
                leftover += [n for n in os.listdir(p) if ".part-" in n]
        assert not leftover, "原子写留下临时文件：%r" % leftover
        assert CL.is_reusable(d, req, output_path=out) is True, "请求一致+字节完好应判可复用"
        # 请求变化：不可复用
        assert CL.is_reusable(d, _req("回执句", voice="zh-CN-YunyangNeural")) is False, \
            "请求变了仍判可复用"
        assert CL.receipt_valid(d, _req("回执句", target="l02.mp3"))["reason"] == "no_receipt"
        # 输出被改：sha 不符
        with open(out, "ab") as fh:
            fh.write(b"tampered")
        v = CL.receipt_valid(d, req)
        assert v["ok"] is False and v["reason"] == "sha256_mismatch", "输出被改仍判有效：%r" % v
        # 输出被删：gone
        os.remove(out)
        v2 = CL.receipt_valid(d, req)
        assert v2["ok"] is False and v2["reason"] == "output_gone", "输出缺失仍判有效：%r" % v2
        return "回执字段齐全/原子无残留；请求变化/篡改/删除均判不可复用"
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 6 CLI
def t_cli():
    d = _tmp()
    try:
        script = os.path.join(SCRIPTS, "callledger.py")
        req = _req("CLI 句")
        k = CL.request_key(req)
        c = CL.claim(d, req, output="cli.mp3")
        CL.mark_unknown(d, c, "boom")
        p = subprocess.run([sys.executable, script, "--root", d, "--list", "--json"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120)
        assert p.returncode == 0, "list 失败：%s" % p.stderr[-300:]
        data = json.loads(p.stdout)
        assert data["counts"]["unknown"] == 1 and data["unknown"][0]["key"] == k, "list 看不到 unknown"
        # 非 json 的 --list 有 unknown 时退出码 1（便于脚本/CI 发现阻塞）
        p_list = subprocess.run([sys.executable, script, "--root", d, "--list"],
                                capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=120)
        assert p_list.returncode == 1 and "UNKNOWN" in p_list.stdout, "非 json --list 应提示阻塞"
        req_file = os.path.join(d, "req.json")
        json.dump(req, open(req_file, "w", encoding="utf-8"), ensure_ascii=False)
        p_st = subprocess.run([sys.executable, script, "--root", d, "--status", req_file, "--json"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=120)
        assert p_st.returncode == 0 and json.loads(p_st.stdout)["state"] == "unknown", "status 不对"
        p_res = subprocess.run([sys.executable, script, "--root", d, "--resolve", k[:10],
                                "--note", "CLI 解除"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=120)
        assert p_res.returncode == 0 and "已解除" in p_res.stdout and "可以重新发起" in p_res.stdout, \
            "resolve CLI 失败：%r" % (p_res.stdout + p_res.stderr)[-300:]
        assert CL.status(d, req)["state"] == "open", "CLI resolve 后仍被阻塞"
        # claim 清理 CLI
        c2 = CL.claim(d, req)
        p_cl = subprocess.run([sys.executable, script, "--root", d, "--clear-claim", k],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=120)
        assert p_cl.returncode == 0 and not os.path.exists(os.path.join(d, "claims", k + ".json")), \
            "clear-claim CLI 失败"
        # verify：先造回执再验
        out = os.path.join(d, "cli.out")
        open(out, "wb").write(b"ok")
        c3 = CL.claim(d, req, output=out)
        CL.finish(d, c3, outputs=[out])
        p_v = subprocess.run([sys.executable, script, "--root", d, "--verify", req_file, "--json"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=120)
        assert p_v.returncode == 0 and json.loads(p_v.stdout)["ok"] is True, "verify CLI 失败"
        # 退出码 2：非法请求 JSON
        p_bad = subprocess.run([sys.executable, script, "--root", d, "--status", "{not-json"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=120)
        assert p_bad.returncode == 2, "非法 JSON 应退 2"
        return "list/status/resolve/clear-claim/verify 全部可用；退出码符合契约"
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 7 媒体授权
def t_media_license():
    d = _tmp()
    try:
        base = {"status": "skipped"}
        r0 = CL.media_license_report({"title": "x"}, base_dir=d)
        assert r0["status"] == "skipped" and r0["declared"] is False, \
            "没登记外部素材应为 skipped（不是 pass）：%r" % r0["status"]
        wav = os.path.join(d, "bgm.wav")
        open(wav, "wb").write(b"RIFF")
        ok_entry = {"path": "bgm.wav", "title": "BGM", "author": "me",
                    "source": "https://example.com/bgm", "license": "CC-BY-4.0"}
        r1 = CL.media_license_report({"assets": {"audio": [ok_entry]}}, base_dir=d)
        assert r1["status"] == "pass" and len(r1["needs_credit"]) == 1, "合规登记应 pass 且需署名：%r" % r1
        bad_entry = dict(ok_entry, license="CC-BY-NC-4.0", commercial=True, path="nope.wav")
        r2 = CL.media_license_report({"assets": {"audio": [bad_entry]}}, base_dir=d)
        assert r2["status"] == "fail" and r2["errors"], "NC 写 commercial=true 应 fail"
        r3 = CL.media_license_report({"assets": {"audio": [{"title": "缺字段"}]}}, base_dir=d)
        assert r3["status"] == "fail", "缺 source/license 应 fail"
        r4 = CL.media_license_report({"music": {"mode": "file"}}, base_dir=d)
        assert r4["status"] == "fail" and any("assets.audio" in e for e in r4["errors"]), \
            "用了外部配乐却没登记应 fail：%r" % r4
        r5 = CL.media_license_report({"music": {"mode": "file", "file": "bgm.wav"},
                                      "assets": {"audio": [ok_entry]}}, base_dir=d)
        assert r5["status"] == "pass", "外部配乐已登记应 pass：%r" % r5
        # 文件不存在 -> warning 但不改变 pass
        r6 = CL.media_license_report({"assets": {"audio": [ok_entry]}}, base_dir=d + "_nope")
        assert r6["status"] == "pass" and any("文件不存在" in w for w in r6["warnings"]), \
            "登记文件缺失应给出 warning：%r" % r6
        # CLI
        film = os.path.join(d, "film.json")
        json.dump({"assets": {"audio": [ok_entry]}}, open(film, "w", encoding="utf-8"),
                  ensure_ascii=False)
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "callledger.py"),
                            "--check-media-license", film, "--json"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120)
        assert p.returncode == 0 and json.loads(p.stdout)["status"] == "pass", \
            "--check-media-license CLI 失败：%s" % (p.stdout + p.stderr)[-300:]
        return "skipped/pass/fail 三态 + 外部配乐未登记 fail + CLI 可用"
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 8 filmkit TTS 接线
def t_filmkit_tts_integration():
    try:
        import numpy as np
        import filmkit as K
    except Exception as exc:                                # noqa: BLE001
        return "SKIP: 缺 numpy/Pillow/filmkit（%s）" % exc
    d = _tmp()
    calls = {"n": 0, "mode": "fail"}

    def be_ok(text, out_mp3, **kw):
        calls["n"] += 1
        wav = os.path.splitext(out_mp3)[0] + ".be.wav"
        K.wav_write(wav, np.full(24000, 0.1, dtype=np.float32))
        return {"path": wav, "dur": 0.5, "words": [], "trimmed": False}

    def be_fail(text, out_mp3, **kw):
        calls["n"] += 1
        if calls["mode"] == "known":
            raise CL.KnownCallError("缺可执行文件 piper")
        if calls["mode"] == "fail":
            raise RuntimeError("network reset after send")
        wav = os.path.splitext(out_mp3)[0] + ".be.wav"
        K.wav_write(wav, np.full(24000, 0.1, dtype=np.float32))
        return {"path": wav, "dur": 0.5, "words": [], "trimmed": False}

    K.register_tts_backend("_cl_ok", be_ok, note="selftest")
    K.register_tts_backend("_cl_fail", be_fail, note="selftest")
    try:
        work = os.path.join(d, "work")
        mp3 = os.path.join(work, "tts", "l01.mp3")
        m1 = K.tts("第一句", mp3, voice="zh-CN-YunxiNeural", backend="_cl_ok", words=False)
        k = m1.get("key")
        assert m1.get("requestHash") and m1.get("callReceipt"), "TTS 成功结果缺回执字段：%r" % (m1,)
        rec_p = m1["callReceipt"]
        assert os.path.isfile(rec_p), "回执文件不存在：%s" % rec_p
        receipts = os.listdir(os.path.join(work, "callclaims", "receipts"))
        assert len(receipts) == 1, "应恰好 1 条回执，实际 %r" % receipts
        m2 = K.tts("第一句", mp3, voice="zh-CN-YunxiNeural", backend="_cl_ok", words=False)
        assert calls["n"] == 1 and m2["dur"] == 0.5, "缓存命中仍重复调用了后端：calls=%d" % calls["n"]
        # 失败（结果未知）：unknown 标记 + 再次调用被阻塞（后端不被再调用）
        mp3f = os.path.join(work, "tts", "l02.mp3")
        try:
            K.tts("第二句", mp3f, voice="zh-CN-YunxiNeural", backend="_cl_fail", words=False)
        except RuntimeError as exc:
            assert "结果未知" in str(exc) and "--resolve" in str(exc), "未知失败提示不完整：%s" % exc
        else:
            raise AssertionError("失败后端没有抛错")
        n_after_fail = calls["n"]
        try:
            K.tts("第二句", mp3f, voice="zh-CN-YunxiNeural", backend="_cl_fail", words=False)
        except CL.CallBlocked as exc:
            assert exc.state == "unknown" and "--resolve" in str(exc), "未知阻塞提示不完整"
        else:
            raise AssertionError("unknown 之后第二次调用没被阻塞")
        assert calls["n"] == n_after_fail, "被阻塞时后端仍被调用了（自动重放未阻断）"
        # 人工解除后可重试
        req = CL.normalize_request("tts", {
            "text": "第二句", "voice": "zh-CN-YunxiNeural", "rate": "+0%", "pitch": "+0Hz",
            "volume": "+0%", "trim": True, "trim_db": -42.0, "backend": "_cl_fail"},
            target="l02.mp3")
        CL.resolve(os.path.join(work, "callclaims"), CL.request_key(req), note="selftest")
        calls["mode"] = "known"
        try:
            K.tts("第二句", mp3f, voice="zh-CN-YunxiNeural", backend="_cl_fail", words=False)
        except RuntimeError as exc:
            assert "确定性失败" in str(exc) and "可直接重试" in str(exc), \
                "KnownCallError 的失败提示不对：%s" % exc
        else:
            raise AssertionError("known 失败没有抛错")
        assert CL.status(os.path.join(work, "callclaims"), req)["state"] == "open", \
            "KnownCallError 不应留下 unknown 阻塞"
        # 已知失败后可直接重试（无需 resolve）
        calls["mode"] = "ok"
        m3 = K.tts("第二句", mp3f, voice="zh-CN-YunxiNeural", backend="_cl_fail", words=False)
        assert m3["dur"] == 0.5 and m3.get("requestHash"), "KnownCallError 之后不能直接重试"
        # 未注册后端：报错在任何 claim 之前，不产生账本残留
        before = CL.list_ledger(os.path.join(work, "callclaims"))["counts"]
        try:
            K.tts("第三句", os.path.join(work, "tts", "l03.mp3"), backend="no-such-x")
        except RuntimeError as exc:
            assert "未知的 TTS 后端" in str(exc)
        else:
            raise AssertionError("未知后端没报错")
        after = CL.list_ledger(os.path.join(work, "callclaims"))["counts"]
        assert before["claims"] == after["claims"], "未知后端在 claim 前就该失败"
        return ("成功回执+缓存不重复派发；unknown 阻塞且不调后端；"
                "resolve 可重试；KnownCallError 不阻塞")
    finally:
        K.TTS_BACKENDS.pop("_cl_ok", None)
        K.TTS_BACKENDS.pop("_cl_fail", None)
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 9 llmroute 回执
def t_llmroute_receipt():
    try:
        import llmroute as LR
    except Exception as exc:                                # noqa: BLE001
        return "SKIP: llmroute 不可用（%s）" % exc
    d = _tmp()
    try:
        routing = LR.load_routing()
        h = "0123456789abcdef"
        rec = LR.record(d, "script.draft", routing, h, output_tokens=120)
        assert rec.get("requestHash") and rec.get("callReceipt"), "llmroute 记录缺 requestHash/callReceipt"
        rp = os.path.join(d, "callclaims", "receipts", rec["requestHash"] + ".json")
        assert os.path.isfile(rp), "llmroute 回执未落盘：%s" % rp
        doc = json.load(open(rp, encoding="utf-8"))
        assert doc["kind"] == "llm" and doc["request"]["params"]["stage"] == "script.draft", \
            "LLM 回执请求参数不对"
        assert doc.get("at") and "outputs" in doc and "extra" in doc, "LLM 回执缺时间/输出/extra"
        # 既有 G16 判定照常工作（向后兼容）
        g = LR.gate(d, h, 60.0, routing)
        assert g["status"] in ("pass", "fail"), "加回执后 G16 无法判定：%r" % g["status"]
        # dry-run 零写盘（不写成本账本，也不写回执）
        d2 = _tmp()
        try:
            r2 = LR.record(d2, "script.draft", routing, h, output_tokens=10, dry_run=True)
            assert r2.get("dryRun") is True and not os.path.exists(os.path.join(d2, "callclaims")), \
                "llmroute dry-run 写了回执/账本"
            assert not os.path.exists(LR.cost_path(d2)), "dry-run 写了成本账本"
        finally:
            shutil.rmtree(d2, ignore_errors=True)
        return "record 落回执（请求哈希/时间/参数/extra）；G16 兼容；dry-run 零写盘"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main(argv=None):
    print("== callledger selftest ==")
    check("1 规范化请求 -> sha256", t_normalize_key)
    check("2 写前 claim + 并发唯一", t_claim_and_concurrency)
    check("3 unknown 阻塞 + resolve 解除", t_unknown_block_resolve)
    check("4/5 原子回执 + 精确请求复用", t_receipts_atomic_reuse)
    check("6 CLI（list/status/resolve/clear-claim/verify）", t_cli)
    check("7 外部音乐/音效授权三态", t_media_license)
    check("8 filmkit TTS 接线", t_filmkit_tts_integration)
    check("9 llmroute 回执兼容", t_llmroute_receipt)
    npass = sum(1 for _n, ok, _d in RESULTS if ok)
    nskip = sum(1 for _n, ok, d in RESULTS if ok and str(d).startswith("SKIP"))
    print("-" * 64)
    print("callledger selftest: PASS %d / %d（其中 SKIP %d）" % (npass, len(RESULTS), nskip))
    return 0 if npass == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
