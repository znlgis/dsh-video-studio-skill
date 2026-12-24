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


if __name__ == '__main__':
    unittest.main(verbosity=2)
