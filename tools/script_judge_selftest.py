# -*- coding: utf-8 -*-
"""script_judge_selftest.py — P1-6 生成前剧本评审回归：scriptjudge 规则 + propose.py 可选集成（离线）。

覆盖：
  1) scriptjudge.py --selftest（规则/CLI/LLM 记录/确定性）；
  2) propose.py 默认行为不变（无 --script-judge 时不产生 scriptJudge/不写 script-judge.json）；
  3) propose.py --script-judge：advisory（坏剧本仍出提案）+ 写 work/script-judge.json + 挂 payload.scriptJudge；
  4) propose.py --script-judge-strict：high 级发现阻断（退出码 1）；优质剧本放行；
  5) --script-judge 不改原剧本文件；--json stdout 仍是纯 JSON。
用法：python tools/script_judge_selftest.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

GOOD = {"title": "城市夜行", "lines": [
    {"id": "l01", "kind": "hook", "text": "为什么你拍的夜景总比别人的暗一档？", "sub": "夜景为什么拍暗了"},
    {"id": "l02", "kind": "body", "text": "其实是路灯色温偏高，手机自动测光被高光骗了。", "sub": "色温偏高骗了测光"},
    {"id": "l03", "kind": "outro", "text": "下次夜拍，先把曝光往下压半档再拍。", "sub": "曝光压低半档再拍"}]}
BAD = {"title": "套话片", "lines": [
    {"id": "l01", "kind": "body", "text": "大家好，今天给大家介绍一个非常好用的工具。", "sub": "今天给大家介绍一个工具"},
    {"id": "l02", "kind": "body", "text": "首先，它的性能是史上最强的，速度提升 300%，其次价格最低。", "sub": "首先最强其次最低"},
    {"id": "l03", "kind": "body", "text": "首先，它的性能是史上最强的，速度提升 300%，其次价格最低。", "sub": "重复"}]}


def _env():
    e = dict(os.environ)
    e["PYTHONIOENCODING"] = "utf-8"
    e["PYTHONDONTWRITEBYTECODE"] = "1"
    e["VIDEO_STUDIO_LEDGER"] = "off"
    return e


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class ScriptJudgeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="script-judge-selftest-")

    def tearDown(self):
        if os.path.isdir(self.tmp) and os.path.abspath(self.tmp).startswith(os.path.abspath(tempfile.gettempdir())):
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _proj(self, name, film):
        d = os.path.join(self.tmp, name)
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "film.json")
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(film, fh, ensure_ascii=False, indent=1)
        return d, p

    def _propose(self, cwd, film_name="film.json", extra=None):
        cmd = [sys.executable, os.path.join(SCRIPTS, "propose.py"), "--work", "work", "--script", film_name,
               "--brief", "深色科技解说，30秒", "--n", "2", "--seed", "42",
               "--no-ledger", "--no-intake", "--json"] + list(extra or [])
        return subprocess.run(cmd, cwd=cwd, env=_env(), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=240)

    def test_module_selftest(self):
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "scriptjudge.py"), "--selftest"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env=_env(), timeout=120)
        self.assertEqual(p.returncode, 0, (p.stdout or "")[-600:] + (p.stderr or "")[-400:])
        self.assertIn("0 FAIL", p.stdout or "")

    def test_default_propose_unchanged_no_scriptjudge(self):
        d, fp = self._proj("default", GOOD)
        before = _sha(fp)
        p = self._propose(d)
        self.assertEqual(p.returncode, 0, (p.stderr or "")[-300:])
        doc = json.loads((p.stdout or "").strip())
        self.assertEqual(doc.get("status"), "draft")
        self.assertNotIn("scriptJudge", doc)
        self.assertFalse(os.path.exists(os.path.join(d, "work", "script-judge.json")))
        self.assertEqual(_sha(fp), before)

    def test_script_judge_advisory_passes_and_records(self):
        d, fp = self._proj("advisory", BAD)
        before = _sha(fp)
        p = self._propose(d, extra=["--script-judge"])
        self.assertEqual(p.returncode, 0, (p.stderr or "")[-300:])
        doc = json.loads((p.stdout or "").strip())
        self.assertEqual(doc.get("status"), "draft", "advisory 模式不应阻断提案")
        sj = doc.get("scriptJudge") or {}
        self.assertEqual((sj.get("summary") or {}).get("verdict"), "fail", sj.get("summary"))
        self.assertIs(sj.get("applied"), False)
        self.assertIs(sj.get("advisory"), True)
        self.assertGreaterEqual(int((sj.get("summary") or {}).get("high") or 0), 1)
        jf = os.path.join(d, "work", "script-judge.json")
        self.assertTrue(os.path.isfile(jf))
        with open(jf, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["kind"], "script-judge")
        self.assertEqual(_sha(fp), before, "评审不得改动原剧本文件")
        self.assertTrue(any(s.get("line_id") for s in sj.get("rewrite_suggestions") or []))

    def test_script_judge_strict_blocks_bad_and_allows_good(self):
        d_bad, _ = self._proj("strict_bad", BAD)
        p = self._propose(d_bad, extra=["--script-judge", "--script-judge-strict"])
        self.assertEqual(p.returncode, 1, (p.stdout or "")[-200:] + (p.stderr or "")[-200:])
        self.assertIn("script-judge-strict", p.stderr or "")
        self.assertFalse(os.path.exists(os.path.join(d_bad, "work", "proposal.json")),
                         "严格模式阻断时不应写出提案")
        d_good, _ = self._proj("strict_good", GOOD)
        p = self._propose(d_good, extra=["--script-judge", "--script-judge-strict"])
        self.assertEqual(p.returncode, 0, (p.stderr or "")[-300:])
        doc = json.loads((p.stdout or "").strip())
        self.assertEqual(doc.get("status"), "draft")
        self.assertEqual(((doc.get("scriptJudge") or {}).get("summary") or {}).get("verdict"), "pass")

    def test_llm_record_offline_contract_through_propose(self):
        d, _ = self._proj("llm", GOOD)
        rec = os.path.join(d, "llm.json")
        with open(rec, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"schema": 1, "model": "fake-model", "at": "2026-12-28T00:00:00",
                       "findings": [{"dimension": "rhythm", "severity": "medium", "line_id": "l02",
                                    "rule_id": "hook_delay", "message": "第二条才开始讲问题"}]}, fh, ensure_ascii=False)
        p = self._propose(d, extra=["--script-judge", "--script-judge-llm-record", rec])
        self.assertEqual(p.returncode, 0, (p.stderr or "")[-300:])
        doc = json.loads((p.stdout or "").strip())
        sj = doc.get("scriptJudge") or {}
        self.assertEqual((sj.get("llm") or {}).get("model"), "fake-model")
        self.assertTrue(all(f.get("source") == "llm" for f in (sj.get("llm") or {}).get("findings") or []))
        self.assertEqual((sj.get("summary") or {}).get("verdict"), "pass", "LLM 记录不替代规则结论")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                     # noqa: BLE001
            pass
    unittest.main(verbosity=2)
