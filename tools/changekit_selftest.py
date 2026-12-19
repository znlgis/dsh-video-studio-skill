# -*- coding: utf-8 -*-
"""changekit_selftest.py — 受控修改沙盒的真回归（stdlib unittest；不联网、不触碰正式项目）。"""
from __future__ import annotations
import hashlib, json, os, shutil, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path: sys.path.insert(0, SCRIPTS)
import changekit as CK


def _sha(p):
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class ChangekitTests(unittest.TestCase):
    def _project(self, d):
        os.makedirs(os.path.join(d, "work"), exist_ok=True)
        shutil.copy(os.path.join(SCRIPTS, "..", "assets", "film.json"), os.path.join(d, "film.json"))
        shutil.copy(os.path.join(SCRIPTS, "..", "assets", "design_fixture.json"), os.path.join(d, "work", "design.json"))

    def test_patch_guards_and_dry_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            self._project(d)
            film = os.path.join(d, "film.json")
            with open(film, encoding="utf-8") as fh: original = json.load(fh)
            h0 = _sha(film)
            c = CK.create(d)
            self.assertTrue(c["ok"], c)
            eid = c["id"]
            self.assertFalse(CK.apply(d, eid)["ok"], "未 confirm 不得写入")
            self.assertFalse(CK.apply(d, eid, confirm=True)["ok"], "未测试通过不得写入")
            for bad in ([{"op": "set", "path": "/__proto__/x", "value": 1}],
                        [{"op": "set", "path": "/_style/x", "value": 1}],
                        [{"op": "set", "path": "/$schema/x", "value": 1}],
                        [{"op": "set", "path": "/lines/999/text", "value": "x"}],
                        [{"op": "move", "path": "/title", "value": "x"}],
                        []):
                with self.assertRaises((ValueError, KeyError, TypeError), msg=str(bad)):
                    CK.patch(d, eid, bad)
            self.assertEqual(_sha(film), h0, "patch 绝不能碰正式 film")
            p = CK.patch(d, eid, [{"op": "set", "path": "/title", "value": "受控改动实验片"}]
                                  + [{"op": "set", "path": "/lines/0/text", "value": "受控修改后的第一句旁白"}] )
            self.assertTrue(p["ok"], p)
            film_after_patch = _sha(film)
            self.assertEqual(film_after_patch, h0)
            r = CK.run(d, eid, frames=1)
            self.assertTrue(r["ok"], r)
            self.assertTrue(os.path.isfile(os.path.join(d, r["compare"])), "未写 COMPARE.json")
            with open(os.path.join(d, r["compare"]), encoding="utf-8") as fh:
                comp = json.load(fh)
            self.assertIn("title", comp["changedTopKeys"])
            self.assertIn("baseline", comp["checks"])
            self.assertIn("candidate", comp["checks"])
            self.assertTrue(r["verdict"]["filmcheckOk"], comp["checks"])
            self.assertTrue(r["verdict"].get("previewBaselineOk"), "基线预览应有真实帧与联系表")
            self.assertTrue(r["verdict"].get("previewCandidateOk"), "候选预览应有真实帧与联系表")
            self.assertTrue(r["previews"]["baseline"]["frames"] and r["previews"]["candidate"]["frames"], "前后预览帧不能为空")
            self.assertTrue(os.path.isfile(r["previews"]["candidate"]["sheet"]), "候选联系表实际存在")
            bdir = os.path.join(d, "work", "experiments", eid, "backup")
            self.assertTrue(os.path.isdir(bdir))
            self.assertEqual(os.listdir(bdir), [], "run 不应写备份/正式文件")
            if not r["verdict"]["hardChecksOk"]:
                self.assertFalse(CK.apply(d, eid, confirm=True)["ok"])
            else:
                a = CK.apply(d, eid, True)
                self.assertTrue(a["ok"], a)
                self.assertNotEqual(_sha(film), h0, "显式确认且达标后应写回候选")
                with open(film, encoding="utf-8") as fh:
                    self.assertNotEqual(json.load(fh)["title"], original["title"])
                self.assertTrue(os.path.isfile(os.path.join(d, a["backup"])))
                with open(film, encoding="utf-8") as fh: self.assertEqual(json.load(fh)["title"], "受控改动实验片")
                again = CK.apply(d, eid, True)
                self.assertFalse(again["ok"], "不可重复应用")

    def test_target_changed_after_create_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            self._project(d)
            with open(os.path.join(d, "film.json"), encoding="utf-8") as fh: original_title = json.load(fh)["title"]
            c = CK.create(d); eid = c["id"]
            CK.patch(d, eid, [{"op": "set", "path": "/title", "value": "实验标题"}])
            r = CK.run(d, eid, frames=1)
            if r["verdict"]["hardChecksOk"]:
                film = os.path.join(d, "film.json")
                with open(film, "a", encoding="utf-8") as fh: fh.write("\n")
                a = CK.apply(d, eid, confirm=True)
                self.assertFalse(a["ok"])
                self.assertEqual(a["error"], "target_changed")
                with open(film, encoding="utf-8") as fh: self.assertEqual(json.load(fh)["title"], original_title)

    def test_discard_is_marker_only(self):
        with tempfile.TemporaryDirectory() as d:
            self._project(d); eid = CK.create(d)["id"]
            res = CK.discard(d, eid)
            self.assertTrue(res["ok"]); self.assertEqual(res["status"], "discarded")
            st = CK.status(d, eid)["experiment"]
            self.assertEqual(st["status"], "discarded"); self.assertFalse(st["applied"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
