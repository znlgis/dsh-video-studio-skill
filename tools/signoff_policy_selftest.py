# -*- coding: utf-8 -*-
"""signoff_policy_selftest.py — 签核主体/自动验收与只读预检的离线回归。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import gates as GT
import reviewloop as RL


class SignoffPolicyTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="vs_signoff_policy_")

    def test_blank_signer_is_rejected(self):
        for gid in GT.GATE_ORDER:
            with self.assertRaises(ValueError):
                GT.write_signoff(self.work, gid, "hash", by="")
            with self.assertRaises(ValueError):
                GT.write_signoff(self.work, gid, "hash", by="   ")
        self.assertFalse(os.path.exists(GT.signoff_path(self.work)))

    def test_user_agent_policy_are_distinct_and_explicit(self):
        GT.write_signoff(self.work, "style", "h", by="user")
        GT.write_signoff(self.work, "stills", "h", by="lead", signer_kind="agent", note="复核")
        GT.write_signoff(self.work, "release", "h", by="policy:auto", signer_kind="policy",
                         basis="推荐值+全量QA")
        d, _ = GT.read_signoff(self.work)
        self.assertEqual(d["signed"]["style"]["signerKind"], "user")
        self.assertEqual(d["signed"]["stills"]["signerKind"], "agent")
        self.assertEqual(d["signed"]["release"]["signerKind"], "policy")
        self.assertEqual(d["signed"]["release"]["basis"], "推荐值+全量QA")
        state, stale = GT.signoff_state(self.work, "h")
        self.assertEqual(state["style"]["status"], "pass")
        self.assertIn("类型=user", state["style"]["detail"])
        self.assertIn("类型=policy", state["release"]["detail"])
        self.assertEqual(state["facts"]["status"], "skipped")
        self.assertEqual(stale, [])
        # 换一版内容，旧签核全部失效，不能被旧的 policy 批准沿用到新版本
        state2, stale2 = GT.signoff_state(self.work, "h2")
        self.assertEqual(set(stale2), {"style", "stills", "release"})
        self.assertTrue(all(state2[g]["status"] == "skipped" for g in stale2))

    def test_cannot_impersonate_user_or_use_unknown_kind(self):
        with self.assertRaises(ValueError):
            GT.write_signoff(self.work, "release", "h", by="lead", signer_kind="user")
        with self.assertRaises(ValueError):
            GT.write_signoff(self.work, "release", "h", by="user", signer_kind="policy")
        with self.assertRaises(ValueError):
            GT.write_signoff(self.work, "release", "h", by="lead", signer_kind="admin")

    def test_legacy_record_without_signer_kind_is_inferred(self):
        os.makedirs(self.work, exist_ok=True)
        with open(GT.signoff_path(self.work), "w", encoding="utf-8") as f:
            json.dump({"schema": 1, "signed": {"stills": {
                "verdict": "approved", "atText": "2026-01-01 00:00:00",
                "by": "lead", "contentHash": "h", "note": "旧记录"}}}, f, ensure_ascii=False)
        state, _ = GT.signoff_state(self.work, "h")
        self.assertEqual(state["stills"]["status"], "pass")
        self.assertIn("类型=agent", state["stills"]["detail"])

    def test_cli_accept_without_by_fails_and_does_not_write(self):
        gates_cli = os.path.join(SCRIPTS, "gates.py")
        cp = subprocess.run([sys.executable, "-X", "utf8", gates_cli,
                             "--work", self.work, "--accept", "style"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(cp.returncode, 2)
        self.assertIn("by", cp.stdout + cp.stderr)
        self.assertFalse(os.path.exists(GT.signoff_path(self.work)))
        # 显式 --by 才可写入；policy 自动验收必须自己说明依据，不能默认为用户
        ok = subprocess.run([sys.executable, "-X", "utf8", gates_cli, "--work", self.work,
                             "--accept", "release", "--by", "policy:auto", "--signer-kind", "policy",
                             "--basis", "推荐值+全量QA"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        d, _ = GT.read_signoff(self.work)
        rec = d["signed"]["release"]
        self.assertEqual(rec["by"], "policy:auto")
        self.assertEqual(rec["signerKind"], "policy")
        self.assertEqual(rec["basis"], "推荐值+全量QA")

    def test_precheck_without_receipt_is_readonly_failure(self):
        res = RL.check(work=self.work, film=None, review_dir=None, out=None, ledger_path=None)
        self.assertFalse(res["ok"])
        self.assertFalse(res["would_write"])
        self.assertIn("REVIEW.json", res["message"])
        self.assertFalse(os.path.exists(os.path.join(self.work, "review")))


    def test_seal_final_summary_distinguishes_policy_from_user_and_lists_open_blockers(self):
        import seal as SE
        work = os.path.join(self.work, "work"); os.makedirs(os.path.join(work, "review"), exist_ok=True)
        with open(os.path.join(work, "gates.json"), "w", encoding="utf-8") as f:
            json.dump({"contentHash": "h", "counts": {"pass": 3, "fail": 0, "skipped": 1}}, f)
        with open(os.path.join(work, "signoff.json"), "w", encoding="utf-8") as f:
            json.dump({"schema": 1, "signed": {"style": {"verdict": "approved", "by": "policy:auto",
                       "signerKind": "policy"}, "release": {"verdict": "approved", "by": "policy:auto",
                       "signerKind": "policy"}}}, f)
        with open(os.path.join(work, "issues.json"), "w", encoding="utf-8") as f:
            json.dump({"version": 1, "issues": [{"id": "R-1", "severity": "MAJOR", "status": "OPEN"},
                       {"id": "R-2", "severity": "MINOR", "status": "OPEN"}]}, f)
        s, md = SE._final_summary(work, os.path.join(self.work, "out"))
        self.assertFalse(s["reviewPassed"])
        self.assertFalse(s["userReleaseSignoff"], "policy:auto 不能被当作 release 的用户本人签核")
        self.assertEqual(s["issues"]["openBlockers"], ["R-1"])
        self.assertEqual(s["gates"]["skipped"], 1)
        self.assertIn("否（policy/agent 或未签）", md)
        # 只有 release 同时 by=user 且 signerKind=user 才记为真人签核
        with open(os.path.join(work, "signoff.json"), "w", encoding="utf-8") as f:
            json.dump({"schema": 1, "signed": {"release": {"verdict": "approved", "by": "user",
                       "signerKind": "user"}}}, f)
        s2, _ = SE._final_summary(work, os.path.join(self.work, "out"))
        self.assertTrue(s2["userReleaseSignoff"])


if __name__ == "__main__":
    unittest.main()