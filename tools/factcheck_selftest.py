# -*- coding: utf-8 -*-
"""factcheck_selftest.py — factcheck draft / finalize / facts 签核闸的离线回归。"""
from __future__ import annotations

import json, os, shutil, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import factcheck as FC
import gates as GT


class FactcheckTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="vs_factcheck_")
        self.work = os.path.join(self.root, "work")
        os.makedirs(self.work)
        self.film = os.path.join(self.root, "film.json")
        with open(self.film, "w", encoding="utf-8") as f:
            json.dump({"title": "测试片 4.3.0", "lines": [
                {"id": "l01", "text": "四点三点零修复三十九条缺陷，其中十条高优先级。", "sub": "4.3.0 · 修复 39 条"},
                {"id": "l02", "text": "读音词典与本地后端。", "sub": "tts.pronunciations 与 tts.backend_module"},
                {"id": "l03", "text": "一个没有出处的数字 178。", "sub": "目标 178 条"}]}, f, ensure_ascii=False)
        with open(os.path.join(self.root, "SOURCES.md"), "w", encoding="utf-8") as f:
            f.write("# 来源\n- 4.3.0：2026-12-25 发布\n- 修复 39 条缺陷，P1 10 条 / P2 29 条\n- tts.pronunciations 支持读音词典\n- tts.backend_module 本地后端\n")
        with open(os.path.join(self.work, "gates.json"), "w", encoding="utf-8") as f:
            json.dump({"contentHash": "hash-fc", "counts": {"pass": 1, "fail": 0, "skipped": 0}}, f)
        self.old = os.getcwd(); os.chdir(self.root)

    def tearDown(self):
        os.chdir(self.old); shutil.rmtree(self.root, ignore_errors=True)

    def _draft(self):
        return FC.draft(film="film.json", work="work")

    def _review(self, decisions, reviewer="fact-checker-1", film_sha=None):
        doc = json.load(open(os.path.join(self.work, "factcheck.json"), encoding="utf-8"))
        rp = os.path.join(self.work, "factcheck.review.json")
        with open(rp, "w", encoding="utf-8") as f:
            json.dump({"schema": 1, "reviewer": reviewer, "filmSha256": film_sha or doc["filmSha256"],
                       "decisions": decisions, "note": "只读核查"}, f, ensure_ascii=False)
        return rp

    def test_draft_extracts_claims_and_flags_missing_source(self):
        doc, out = self._draft()
        toks = {c["token"] for c in doc["claims"]}
        self.assertIn("4.3.0", toks)
        self.assertIn("tts.pronunciations", toks)
        self.assertTrue(os.path.isfile(out))
        unver = [c for c in doc["claims"] if c["status"] == "unverified"]
        self.assertTrue(any("178" in c["token"] for c in unver), unver)
        md = open(out, encoding="utf-8").read()
        self.assertIn("待填 work/factcheck.review.json", md)

    def test_finalize_refuses_incomplete_or_bad_reviewer(self):
        doc, _ = self._draft()
        rp = self._review([{"id": c["id"], "verdict": "verified", "evidence": "来源命中"} for c in doc["claims"]], reviewer="user")
        with self.assertRaises(ValueError):
            FC.finalize(work="work", review_path=rp)
        rp = self._review([{"id": c["id"], "verdict": "verified", "evidence": "来源命中"} for c in doc["claims"]])
        # 机器未找到出处的 178 必须有 evidence；去掉 178 的结论应拒绝
        decisions = [{"id": c["id"], "verdict": "unverified", "evidence": "找不到"} if c["status"] == "unverified"
                     else {"id": c["id"], "verdict": "verified", "evidence": "来源命中"} for c in doc["claims"]]
        rp = self._review(decisions)
        with self.assertRaises(ValueError):
            FC.finalize(work="work", review_path=rp)
        self.assertFalse(os.path.isfile(os.path.join(self.work, "signoff.json")))
        # 缺少 filmSha256 绑定也拒绝
        rp = self._review([{"id": c["id"], "verdict": "verified", "evidence": "来源命中"} for c in doc["claims"]], film_sha="bad")
        with self.assertRaises(ValueError):
            FC.finalize(work="work", review_path=rp)

    def test_finalize_signs_facts_as_agent_only_when_complete(self):
        doc, _ = self._draft()
        decisions = []
        for c in doc["claims"]:
            if c["status"] == "unverified":
                decisions.append({"id": c["id"], "verdict": "verified", "evidence": "人工查到 178 在上游清单"})
            else:
                decisions.append({"id": c["id"], "verdict": "verified", "evidence": "SOURCES.md 命中"})
        rp = self._review(decisions, reviewer="fact-checker-1")
        res = FC.finalize(work="work", review_path=rp)
        self.assertTrue(res["ok"] and res["signed"], res)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "FACTS.md")))
        st, _ = GT.signoff_state(self.work, "hash-fc")
        self.assertEqual(st["facts"]["status"], "pass")
        self.assertIn("类型=agent", st["facts"]["detail"])
        rec, _ = GT.read_signoff(self.work)
        facts = rec["signed"]["facts"]
        self.assertEqual(facts["by"], "fact-checker-1")
        self.assertEqual(facts["signerKind"], "agent")
        self.assertIn("factcheck:", facts["basis"])
        # film 改后旧核查作废
        with open(self.film, "a", encoding="utf-8") as f:
            f.write(" ")
        with self.assertRaises(ValueError):
            FC.finalize(work="work", review_path=rp)


if __name__ == "__main__":
    unittest.main()
