# -*- coding: utf-8 -*-
"""review_integration_selftest.py — reviewloop/evidencepack/make 接线自测（纯标准库）。"""
from __future__ import annotations
import json, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, 'skills', 'video-studio', 'scripts')
TOOLS = HERE
for p in (SCRIPTS, TOOLS):
    if p not in sys.path: sys.path.insert(0, p)
import designkit as DK
import make as MK
import reviewloop_selftest as RSELF


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, ensure_ascii=False)


def _fixture_with_state(root):
    fx = RSELF.Fixture(root)
    w = fx.work
    _write(os.path.join(w, 'intake.json'), {'schema': 2, 'status': 'complete', 'answers': {
        'topic': 't', 'mode': 'draw', 'duration': 'at_least_1m', 'tone': 'bright-lively',
        'voice': 'female-bright', 'music': 'upbeat'}})
    with open(os.path.join(w, 'intake.brief.txt'), 'w', encoding='utf-8') as fh: fh.write('t')
    with open(os.path.join(SCRIPTS, '..', 'assets', 'design_fixture.json'), encoding='utf-8') as fh:
        design = json.load(fh)
    _write(os.path.join(w, 'design.json'), design)
    _write(os.path.join(w, 'proposal.json'), {'rev': 1, 'status': 'confirmed', 'chosen': 'A',
                                                'designHash': DK.design_fingerprint(design)})
    # 五道签核齐全且绑定 fixture 的 contentHash：旧口径下此工程应为 done；有闭环时不能绕过
    _write(os.path.join(w, 'signoff.json'), {'schema': 1, 'signed': {
        g: {'verdict': 'approved', 'contentHash': fx.content_hash}
        for g in ('style', 'stills', 'facts', 'review', 'release')}})
    return fx


class ReviewIntegrationTests(unittest.TestCase):
    def test_signed_project_without_loop_is_still_done(self):
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            # Gate 文件 contentHash=hash-a；此夹具的 signed 也 hash-a，应保持旧 done
            st = MK._state(fx.film, fx.work, fx.mp4)
            # 签核齐但默认发布物料尚未生成：state 机要求先补 publish（不是静默 done）
            self.assertEqual(st['step'], 'publish', st)
            self.assertIn('publish-kit', st['cmd'])
            pub = os.path.join(fx.out, 'publish')
            os.makedirs(pub, exist_ok=True)
            for n in ('cover-bilibili-1920x1080.png', 'cover-bilibili-1920x1080.jpg',
                      'cover-bilibili-1146x717.png', 'cover-bilibili-1146x717.jpg',
                      'bilibili-publish.json', 'bilibili-publish.md'):
                with open(os.path.join(pub, n), 'wb') as fh:
                    fh.write(b'x')
            st = MK._state(fx.film, fx.work, fx.mp4)
            self.assertEqual(st['step'], 'done', st)

    def test_no_publish_skip_marker_is_respected(self):
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            st = MK._state(fx.film, fx.work, fx.mp4)
            self.assertEqual(st['step'], 'publish', st)
            # render --stage all --no-publish 会写 work/publish.json 的 skipped 标记
            _write(os.path.join(fx.work, 'publish.json'), {'ok': True, 'skipped': True, 'reason': '--no-publish'})
            st = MK._state(fx.film, fx.work, fx.mp4)
            self.assertEqual(st['step'], 'done', st)

    def test_template_blocks_done_and_points_to_score(self):
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            fx.prepare()
            st = MK._state(fx.film, fx.work, fx.mp4)
            self.assertEqual(st['step'], 'review', st)
            self.assertIn('reviewloop.py score', st['cmd'])
            self.assertEqual(st.get('review', {}).get('state'), 'template')

    def test_failed_review_is_review_fix_even_with_all_signoffs(self):
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            fx.prepare()
            fx.submit(issues=[{'id': 'C1', 'severity': 'CRITICAL', 'status': 'OPEN',
                               'dimension': 'visual', 'evidence': 's2 settle 帧文字压盖'}])
            res = fx.score()
            self.assertFalse(res['passed'], res)
            st = MK._state(fx.film, fx.work, fx.mp4)
            self.assertEqual(st['step'], 'review-fix', st)
            self.assertIn('scored-fail', st['why'])
            self.assertIn('reviewloop.py', st['cmd'])

    def test_passed_review_after_two_rounds_returns_to_signoff(self):
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            # 第一轮用 MINOR 问题，先验证不阻断时与旧流程兼容；另起项目测试阻断修复
            fx.prepare()
            fx.submit(issues=[{'id': 'C1', 'severity': 'CRITICAL', 'status': 'OPEN',
                               'dimension': 'visual', 'evidence': 's2 settle 帧文字压盖'}])
            r1 = fx.score()
            self.assertEqual(r1['round'], 1)
            # 第二轮：有未闭合 C1 必须出现；标 RESOLVED 并给新 revision -> 仍阻断
            fx.prepare()
            fx.submit(issues=[{'id': 'C1', 'severity': 'CRITICAL', 'status': 'RESOLVED',
                               'dimension': 'visual', 'evidence': '已局部重渲 s2', 'fix_revision': 'r2'}])
            r2 = fx.score()
            self.assertFalse(r2['passed'], r2)
            self.assertEqual(fx.status()['state'], 'scored-fail')
            # 第三轮：同版本复验通过 -> 回原签核流程；若五道签核与当前内容匹配则 done
            fx.prepare()
            fx.submit(issues=[{'id': 'C1', 'severity': 'CRITICAL', 'status': 'VERIFIED',
                               'dimension': 'visual', 'evidence': '复查 s2 settle 已无压盖'}])
            r3 = fx.score(revisions={'visual': 'r2'})
            self.assertTrue(r3['passed'], r3)
            self.assertEqual(fx.status()['state'], 'scored-pass')
            st = MK._state(fx.film, fx.work, fx.mp4)
            self.assertEqual(st['step'], 'publish', st)
            pub = os.path.join(fx.out, 'publish')
            os.makedirs(pub, exist_ok=True)
            for n in ('cover-bilibili-1920x1080.png', 'cover-bilibili-1920x1080.jpg',
                      'cover-bilibili-1146x717.png', 'cover-bilibili-1146x717.jpg',
                      'bilibili-publish.json', 'bilibili-publish.md'):
                with open(os.path.join(pub, n), 'wb') as fh:
                    fh.write(b'x')
            st = MK._state(fx.film, fx.work, fx.mp4)
            self.assertEqual(st['step'], 'done', st)

    def test_next_is_readonly_and_evidence_query_does_not_mutate(self):
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            fx.prepare()
            before = RSELF._file_hashes(os.path.abspath(d))
            st = MK._state(fx.film, fx.work, fx.mp4)
            self.assertEqual(st['step'], 'review')
            self.assertEqual(before, RSELF._file_hashes(os.path.abspath(d)), 'next 不应写盘')
            import evidencepack as EP
            ev = EP.query(work=fx.work, scene='s2')
            self.assertTrue(ev.get('ok'), ev.get('message'))
            self.assertEqual(before, RSELF._file_hashes(os.path.abspath(d)), 'evidence query 不应写盘')

    def test_render_review_uses_loop_score_when_bound(self):
        with open(os.path.join(SCRIPTS, 'render.py'), encoding='utf-8') as fh:
            src = fh.read()
        body = src.split('def st_review(')[1].split('def _qa_duration_gate(')[0]
        self.assertIn('use_loop', body)
        self.assertIn('RL.score(work=work)', body)
        self.assertIn('_EP.build(work=work)', body)
        # 回放绑定 SCORE 不覆盖：score 同字节重放为幂等，SCORE 文件字节不变
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            fx.prepare(); fx.submit(); first = fx.score()
            self.assertTrue(first['passed'])
            with open(fx.score_path(), 'rb') as fh: before = fh.read()
            again = fx.score()
            self.assertTrue(again.get('replay', False))
            with open(fx.score_path(), 'rb') as fh: self.assertEqual(before, fh.read())

    def _delivery(self, fx):
        import contextlib, io
        buf = io.StringIO()
        old = MK._run
        MK._run = lambda *a, **k: (0, '', '')
        try:
            with contextlib.redirect_stdout(buf):
                rc = MK.main(['verify', '--delivery', '--script', fx.film, '--work', fx.work, '--out', fx.mp4])
        finally:
            MK._run = old
        return rc, buf.getvalue()

    def test_no_packet_blocks_done_and_delivery(self):
        """闭环文件还在但评审包缺失（status=no-packet）：next 不得落到 done，verify --delivery 必须拒。"""
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            fx.prepare(); fx.submit()
            res = fx.score()
            self.assertTrue(res['passed'], res)
            _write(os.path.join(fx.work, "publish.json"), {"ok": True, "skipped": True, "reason": "--no-publish"})
            self.assertEqual(MK._state(fx.film, fx.work, fx.mp4)['step'], 'done')
            for n in ("packet.json", "PACKET.md", "REVIEWER-BRIEF.md", "_source.json", "_sheet.png"):
                p = os.path.join(fx.review, n)
                if os.path.exists(p): os.remove(p)
            st = fx.status()
            self.assertEqual(st['state'], 'no-packet')
            info = MK._state(fx.film, fx.work, fx.mp4)
            self.assertEqual(info['step'], 'review-fix', info)
            self.assertIn('no-packet', info['why'])
            self.assertIn('render.py --stage review', info['cmd'])
            self.assertEqual(info['review']['state'], 'no-packet')
            self.assertIn('PACKET_MISSING_OR_INVALID', info['review']['codes'])
            rc, out = self._delivery(fx)
            self.assertEqual(rc, 2, out)
            self.assertIn('未达 scored-pass', out)
            self.assertNotIn('签核齐全', out)

    def test_corrupt_loop_blocks_and_points_to_reset_loop(self):
        """LOOP.json 损坏：next/verify --delivery 给可执行 --reset-loop 恢复命令，不再指向必败的 prepare。"""
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            fx.prepare()
            with open(os.path.join(fx.review, "LOOP.json"), "w", encoding="utf-8") as fh:
                fh.write("{broken")
            info = MK._state(fx.film, fx.work, fx.mp4)
            self.assertEqual(info['step'], 'review-fix', info)
            self.assertIn('--reset-loop', info['cmd'])
            self.assertIn('reset-loop', info['cmd'])
            rc, out = self._delivery(fx)
            self.assertEqual(rc, 2, out)
            self.assertIn('--reset-loop', out)
            self.assertNotIn('签核齐全', out)

    def test_delivery_blocks_template_and_failed_review_then_passes_on_scored_pass(self):
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            fx.prepare()
            rc, out = self._delivery(fx)
            self.assertEqual(rc, 2, out)
            self.assertIn('state=template', out)
            self.assertNotIn('签核齐全', out)
            # 评审不通过
            fx.submit(issues=[{"id": "C1", "severity": "CRITICAL", "status": "OPEN",
                               "dimension": "visual", "evidence": "s2 settle 帧文字压盖"}])
            r1 = fx.score()
            self.assertFalse(r1['passed'])
            rc, out = self._delivery(fx)
            self.assertEqual(rc, 2, out)
            self.assertIn('state=scored-fail', out)
            # scored-pass 的 happy path：_delivery 才允许继续看签核并返回 0（五道签核夹具已齐）
            with tempfile.TemporaryDirectory() as d2:
                fx2 = _fixture_with_state(d2)
                fx2.prepare(); fx2.submit()
                self.assertTrue(fx2.score()['passed'])
                rc, out = self._delivery(fx2)
                self.assertEqual(rc, 0, out)
                self.assertIn('签核齐全', out)

    def test_intake_json_brief_is_source_of_truth_after_set(self):
        """定稿后又 --set 改了答案（未再 --finalize）：make 必须用 intake.json 的新 brief，而不是旧副本。"""
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            _write(os.path.join(fx.work, "intake.json"), {"schema": 2, "status": "complete",
                   "answers": {"topic": "新主题", "duration": "30秒"}, "missing": [],
                   "brief": "新主题，30秒，深色", "mode": {"resolved": "draw"}})
            with open(os.path.join(fx.work, 'intake.brief.txt'), 'w', encoding='utf-8') as fh:
                fh.write('旧主题，不少于3分钟，明亮活泼')
            st, brief = MK._intake_state(fx.work)
            self.assertEqual(st, 'finalized')
            self.assertEqual(brief, '新主题，30秒，深色')
            # cmd_auto 实际传给 propose 的 --brief 必须是新答案合成的 brief
            import argparse
            old_run, old_ps = MK._run, MK._proposal_state
            seen = {}
            def fake_run(name, args, *a, **k):
                if name == 'propose.py':
                    seen['args'] = list(args)
                return 0, '', ''
            import contextlib, io
            try:
                MK._run = fake_run
                MK._proposal_state = lambda work: ('stale', '旧设计指纹')
                a = argparse.Namespace(work=fx.work, script=fx.film, out=fx.mp4, brief='', sets=[],
                                       candidate='', seed='', json=False, json_questions=False,
                                       full=False, qa_quick=False, allow_mixed_work=False,
                                       jobs=0, platform='', render_args=[])
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = MK.cmd_auto(a)
            finally:
                MK._run, MK._proposal_state = old_run, old_ps
            self.assertEqual(rc, 2)
            args = seen.get('args') or []
            self.assertIn('--brief', args)
            self.assertEqual(args[args.index('--brief') + 1], '新主题，30秒，深色')

    def test_publishkit_cli_missing_film_or_timeline_fails_closed(self):
        """publishkit CLI：缺 film / 缺 timeline / film 坏 JSON 时结构化失败非零，不写 ok:true 伪物料。"""
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            pub = os.path.join(fx.out, "publish")
            env = dict(os.environ)
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            def cli():
                cmd = [sys.executable, os.path.join(SCRIPTS, "publishkit.py"), "kit",
                       "--film", "film.json", "--work", "work", "--out", "out/publish", "--json"]
                p = subprocess.run(cmd, cwd=fx.root, env=env, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=60)
                return p.returncode, (p.stdout or "").strip()
            tl_path = os.path.join(fx.work, "timeline.json")
            tl_bytes = open(tl_path, "rb").read()
            os.remove(tl_path)
            rc, out = cli()
            self.assertEqual(rc, 1, out)
            doc = json.loads(out)
            self.assertFalse(doc.get("ok"))
            self.assertEqual(doc.get("error"), "timeline_missing")
            self.assertFalse(os.path.exists(os.path.join(pub, "bilibili-publish.json")))
            self.assertFalse(os.path.exists(os.path.join(pub, "bilibili-publish.md")))
            with open(tl_path, "wb") as fh: fh.write(tl_bytes)
            film_bytes = open(fx.film, "rb").read()
            os.remove(fx.film)
            rc, out = cli()
            self.assertEqual(rc, 1, out)
            doc = json.loads(out)
            self.assertFalse(doc.get("ok"))
            self.assertEqual(doc.get("error"), "film_missing")
            self.assertFalse(os.path.exists(os.path.join(pub, "bilibili-publish.json")))
            with open(fx.film, "wb") as fh: fh.write(b"{broken")
            rc, out = cli()
            self.assertEqual(rc, 1, out)
            self.assertEqual(json.loads(out).get("error"), "film_invalid_json")
            with open(fx.film, "wb") as fh: fh.write(film_bytes)
            rc, out = cli()
            self.assertEqual(rc, 0, out)
            self.assertTrue(json.loads(out).get("ok"))
            self.assertTrue(os.path.exists(os.path.join(pub, "bilibili-publish.json")))

    def test_publish_info_distinguishes_verified_unverified_stale(self):
        import publishkit as PK
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            pub = os.path.join(fx.out, "publish")
            PK.make_kit(fx.film, fx.work, pub)
            for n in ("cover-bilibili-1920x1080.png", "cover-bilibili-1920x1080.jpg",
                      "cover-bilibili-1146x717.png", "cover-bilibili-1146x717.jpg"):
                with open(os.path.join(pub, n), "wb") as fh: fh.write(b"x")
            info = MK._publish_info(fx.mp4, fx.work, fx.film)
            self.assertEqual(info['state'], 'verified', info)
            self.assertTrue(info['ready'])
            # 改 film → 物料过期 → 阻断 publish
            with open(fx.film, encoding='utf-8') as fh: film = json.load(fh)
            film['title'] = '改过的标题'
            _write(fx.film, film)
            info = MK._publish_info(fx.mp4, fx.work, fx.film)
            self.assertEqual(info['state'], 'stale', info)
            self.assertFalse(info['ready'])
            # 旧版/非 JSON 产物：无法核对 → 标 unverified，但不改变既有 ready 兼容行为
            with open(os.path.join(pub, "bilibili-publish.json"), "wb") as fh: fh.write(b"x")
            info = MK._publish_info(fx.mp4, fx.work, fx.film)
            self.assertEqual(info['state'], 'unverified', info)
            self.assertTrue(info['ready'])
            self.assertTrue(info['reason'], info)
            st = MK._state(fx.film, fx.work, fx.mp4)
            self.assertIn('未验证', st['detail'])

    def test_g9_blockers_make_sync_unjudged_not_pass(self):
        import gates as GT, render as RD
        with tempfile.TemporaryDirectory() as d:
            tl = {"fps": 30, "frames": 30, "scenes": [{"id": "s1", "start": 0.0, "end": 1.0}],
                  "video": {"out_w": 1920, "out_h": 1080, "fps": 30}}
            rep = {"probe": {"format": {"duration": "1.0"}, "streams": [
                   {"codec_type": "video", "width": 1920, "height": 1080, "r_frame_rate": "30/1", "codec_name": "h264"},
                   {"codec_type": "audio"}]}}
            def g9(sync_info, require=False):
                deep = {"errors": [], "warnings": [], "flicker": [], "black_windows": [], "sync": []}
                if sync_info is not None: deep["sync_info"] = sync_info
                lg = GT.GateLedger(d)
                old = os.environ.pop("QA_REQUIRE_SYNC", None)
                if require: os.environ["QA_REQUIRE_SYNC"] = "1"
                try: RD._qa_gates(lg, rep, deep, tl, d)
                finally:
                    os.environ.pop("QA_REQUIRE_SYNC", None)
                    if old is not None: os.environ["QA_REQUIRE_SYNC"] = old
                return [x for x in lg.items if x["id"] == "G9"][0]
            it = g9({"judged": 0, "cues": 0, "blockers": ["没有 cues.json(先跑 --stage cues)"]})
            self.assertEqual(it['status'], 'skipped', it)
            self.assertIn('同步未判（没有 cues.json', it['detail'])
            it = g9({"judged": 0, "cues": 0, "blockers": ["没有 cues.json(先跑 --stage cues)"]}, require=True)
            self.assertEqual(it['status'], 'fail', it)
            it = g9({"judged": 2, "cues": 2})
            self.assertEqual(it['status'], 'pass', it)
            self.assertIn('同步实判 2/2', it['detail'])

    def test_render_review_untouched_second_round_seeded_template_is_not_failed(self):
        """render --stage review 对第 2 轮仅 carried 种子的未填模板：按模板待填，不记 R1 fail、不改 SCORE。"""
        import subprocess
        try:
            from PIL import Image
        except Exception as e:
            self.skipTest('Pillow 不可用，无法造有效验收帧：%s' % e)
        import reviewkit as RK
        with tempfile.TemporaryDirectory() as d:
            fx = _fixture_with_state(d)
            tl = fx.timeline
            tl["review"] = RK.review_marks(tl)
            _write(os.path.join(fx.work, "timeline.json"), tl)
            for i, p in enumerate(fx.frame_paths):
                Image.new("RGB", (64, 36), (30 + i * 10, 60, 90)).save(p)
            Image.new("RGB", (128, 72), (30, 60, 90)).save(os.path.join(fx.review, "_sheet.png"))
            fx.prepare()
            fx.submit(issues=[{"id": "M1", "severity": "MAJOR", "status": "OPEN",
                               "dimension": "visual", "evidence": "s1 帧文字被裁"}])
            r1 = fx.score()
            self.assertFalse(r1['passed'])
            self.assertIn('LEDGER_OPEN_BLOCKERS', r1['codes'])
            r2 = fx.prepare()
            self.assertEqual(r2['round'], 2)
            tmpl = RSELF._rj(os.path.join(fx.review, "REVIEW.json"))
            self.assertIsNone(tmpl.get('claimed'))
            self.assertTrue(all((not isinstance(v, dict)) or v.get('score') is None for v in tmpl['dimensions'].values()))
            self.assertTrue(tmpl['issues'] and all(i.get('carried') is True for i in tmpl['issues']))
            before = RSELF._read_bytes(os.path.join(fx.review, "REVIEW.json"))
            self.assertFalse(os.path.exists(fx.score_path()), "第 2 轮尚未评分，不应有 SCORE.json")
            env = dict(os.environ)
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            cmd = [sys.executable, os.path.join(SCRIPTS, "render.py"), "--script", "film.json",
                   "--work", "work", "--out", "out/film.mp4", "--stage", "review", "--no-cost"]
            try:
                p = subprocess.run(cmd, cwd=fx.root, env=env, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=240)
            except OSError as e:
                self.skipTest('无法启动 render.py：%s' % e)
            out = (p.stdout or "") + (p.stderr or "")
            if "cannot identify image file" in out:
                self.skipTest('环境无法生成联系表：' + out[-200:])
            g = json.load(open(os.path.join(fx.work, "gates.json"), encoding="utf-8"))
            r1_items = [x for x in g.get("items", []) if x.get("id") == "R1"]
            self.assertTrue(r1_items, out[-600:])
            self.assertNotEqual(r1_items[0].get('status'), 'fail', '未填模板被误记 R1 fail：%s' % r1_items[0])
            self.assertNotIn('评审复算**不通过**', out)
            self.assertIn('尚未评分', out)
            # 未填模板不写 SCORE / 不归档 / 不动 REVIEW 字节
            self.assertEqual(before, RSELF._read_bytes(os.path.join(fx.review, "REVIEW.json")))
            self.assertFalse(os.path.exists(fx.score_path()), "未填模板不得被写成 SCORE.json")
            # 注：此夹具 gates.contentHash 是假的 hash-a，真实 render 会算出另一个内容指纹，
            # 所以 status 可能因 GATES_STATE_CHANGED 变 stale；这里只要求不是 scored-fail。
            self.assertIn(fx.status()['state'], ('template', 'stale'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
