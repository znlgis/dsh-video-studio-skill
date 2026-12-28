# -*- coding: utf-8 -*-
"""wg_review_selftest.py — 审片真实性/定位式反馈/人工覆盖层/失鲜与缓存/评分台账（P0-6、P1-1、P1-2、P1-10）离线自测。

纯标准库 + 可选 PIL（缺则跳过图片相关断言）；不联网、不依赖真实 ffmpeg/ffprobe（时长核验走 packet/timeline 回退）。
运行：python tools/wg_review_selftest.py -v
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, 'skills', 'video-studio', 'scripts')
for _p in (SCRIPTS, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import changekit as CK          # noqa: E402
import checkcache as CC        # noqa: E402
import degradations as DG      # noqa: E402
import evidencepack as EP      # noqa: E402
import issueledger as IL      # noqa: E402
import overrides as OV        # noqa: E402
import reviewbrief as RB       # noqa: E402
import reviewkit as RK        # noqa: E402
import reviewloop as RL        # noqa: E402
import reviewpacket as RP      # noqa: E402
import reviewscore as RS       # noqa: E402
import stagewatch as SW        # noqa: E402
import reviewloop_selftest as RSELF  # noqa: E402


def _wj(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def _rj(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def _have_pil():
    try:
        from PIL import Image  # noqa: F401
        return True
    except Exception:                                      # noqa: BLE001
        return False


class ReviewKitSamplingTests(unittest.TestCase):
    def test_beat_and_seam_sampling_compatible(self):
        tl = {'fps': 30, 'total': 10.0, 'frames': 300, 'scenes': [
            {'id': 's1', 'start': 0.0, 'end': 4.0}, {'id': 's2', 'start': 4.0, 'end': 10.0}]}
        marks = RK.review_marks(tl)
        # 旧口径不变：每段 enter/settle 两张，expect_frames 仍为 2N
        self.assertEqual(marks['expect_frames'], 4)
        self.assertEqual(len(marks['marks']), 2)
        self.assertEqual(marks['beat_after_start_sec'], 0.3)
        self.assertEqual(marks['seam_offsets'], [-0.2, -0.1, 0.0, 0.1, 0.2])
        self.assertEqual(len(marks['beats']), 2)
        self.assertEqual(marks['beats'][0]['beat'], 9)       # 0.3s * 30
        self.assertEqual(marks['beats'][1]['beat'], 129)     # 4.3s * 30
        self.assertLessEqual(marks['beats'][0]['beat'], marks['marks'][0]['settle'])
        self.assertEqual(len(marks['seams']), 1)
        cut = marks['seams'][0]
        self.assertAlmostEqual(cut['at'], 4.0)
        self.assertEqual([f['offset'] for f in cut['frames']], [-0.2, -0.1, 0.0, 0.1, 0.2])
        self.assertEqual([f['sec'] for f in cut['frames']], [3.8, 3.9, 4.0, 4.1, 4.2])
        self.assertEqual([f['frame'] for f in cut['frames']], [114, 117, 120, 123, 126])
        # 极短段/坏段不崩
        self.assertEqual(RK.beat_frame_for_scene(1.0, 1.05, 30, 1)['beat'], 30)
        self.assertEqual(RK.seam_times_for_cut(0.1), [{'offset': -0.1, 'sec': 0.0}, {'offset': 0.0, 'sec': 0.1}, {'offset': 0.1, 'sec': 0.2}, {'offset': 0.2, 'sec': 0.3}])
        self.assertEqual(RK.seam_marks({'fps': 30, 'scenes': [{'id': 'x', 'start': 0, 'end': 1}]})['cuts'], [])

    def test_phone_thumb_compare_sheet(self):
        if not _have_pil():
            self.skipTest('PIL 不可用')
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 'f.png')
            Image.new('RGB', (1920, 1080), (20, 30, 40)).save(src)
            dst = RK.phone_thumbnail(src, os.path.join(d, 'f_phone.png'))
            with Image.open(dst) as im:
                self.assertEqual(im.size, (360, 202))
            sheet = RK.phone_sheet([src, src], os.path.join(d, '_phone.png'), width=360, cols=2)
            with Image.open(sheet) as im:
                self.assertEqual(im.size[0], 2 * 360 + 3 * 10)
            cmp_p = RK.compare_sheet([(src, src)], os.path.join(d, '_cmp.png'), width=200)
            with Image.open(cmp_p) as im:
                self.assertEqual(im.size[0], 2 * 200 + 3 * 10)
            self.assertEqual(RK.file_sha256(src), hashlib.sha256(open(src, 'rb').read()).hexdigest())

    def test_fail_frame_plan_bounded_and_dedup(self):
        tl = {'fps': 30, 'total': 8.0, 'scenes': [{'id': 's1', 'start': 0.0, 'end': 4.0},
                                                   {'id': 's2', 'start': 4.0, 'end': 8.0}]}
        issues = [
            {'id': 'C1', 'severity': 'CRITICAL', 'status': 'OPEN', 'evidence': 's2@4.20s 压盖'},
            {'id': 'C2', 'severity': 'MAJOR', 'status': 'OPEN', 'locator': {'frame': 126}, 'evidence': 'x'},
            {'id': 'M1', 'severity': 'MINOR', 'status': 'OPEN', 'evidence': 't=2.0s'},
            {'id': 'C3', 'severity': 'CRITICAL', 'status': 'VERIFIED', 'evidence': 't=1.0s'},
            {'id': 'C4', 'severity': 'MAJOR', 'status': 'OPEN', 'locator': {'sceneId': 's1'}},
            {'id': 'C5', 'severity': 'MAJOR', 'status': 'OPEN', 'locator': {'at': 6.0}},
        ]
        plan = RK.fail_frame_plan(issues, tl)
        self.assertEqual(len(plan), 3, '上限 3 帧')
        self.assertEqual(plan[0]['issueId'], 'C1')
        self.assertAlmostEqual(plan[0]['sec'], 4.2)
        # C2 frame=126 即 4.2s，与 C1 同秒应被去重；第二帧来自 C4(场景起点+0.3s)
        self.assertEqual(plan[1]['issueId'], 'C4')
        self.assertAlmostEqual(plan[1]['sec'], 0.3)
        self.assertEqual(plan[2]['issueId'], 'C5')
        self.assertEqual([p['issueId'] for p in plan], ['C1', 'C4', 'C5'])
        # 假 mp4 抽帧不抛异常，如实记 failed/skipped
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, 'x.mp4')
            open(fake, 'wb').write(b'NOT-A-VIDEO')
            res = RK.extract_fail_frames(fake, plan[:1], os.path.join(d, '_failframes'))
            self.assertEqual(res['attempted'], 1)
            self.assertFalse(res['extracted'])
            self.assertTrue(res['failed'] or res.get('skipped'))


class EvidencePackLocatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='vs-wg-ev-')
        self.fx = RSELF.Fixture(self.tmp)
        # 证据图用真实小 PNG 以便裁剪；fixture 的假 PNG 字节替换为真图
        if _have_pil():
            from PIL import Image
            for i, p in enumerate(self.fx.frame_paths):
                Image.new('RGB', (320, 180), (30 + i * 5, 60, 90)).save(p)
            Image.new('RGB', (640, 180), (30, 60, 90)).save(os.path.join(self.fx.review, '_sheet.png'))
        # 带 locator 的问题台账
        _wj(os.path.join(self.fx.work, 'issues.json'), {'version': 1, 'issues': [
            {'id': 'C1', 'severity': 'CRITICAL', 'status': 'OPEN', 'owner_stage': 'visual',
             'evidence': 's2 标题压盖 @ 4.20s', 'locator': {'sceneId': 's2', 'at': 4.2,
             'objectId': 'title', 'bbox': [40, 30, 200, 120], 'sourceRef': 'scenes.py:title',
             'expectedChange': '标题下移 24px'},
             'contentHash': 'hash-a'},
            {'id': 'M1', 'severity': 'MAJOR', 'status': 'RESOLVED', 'owner_stage': 'visual',
             'evidence': '旧问题 @ 2.0s', 'locator': {'sceneId': 's1', 'at': 2.0, 'objectId': 'subtitle'},
             'contentHash': 'old-hash'},
        ]})
        # review/MANIFEST.json（generation + 帧哈希）
        meta = {'generation': 'gen-abc123', 'contentHash': 'hash-a', 'files': []}
        for p in self.fx.frame_paths:
            rel = 'frames/' + os.path.basename(p)
            meta['files'].append({'path': rel, 'sha256': RK.file_sha256(p), 'size': os.path.getsize(p)})
        _wj(os.path.join(self.fx.review, 'MANIFEST.json'), meta)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_build_hashes_generation_manifest_and_queries(self):
        res = EP.build(work=self.fx.work)
        self.assertEqual(res['state'], 'ready', res['message'])
        self.assertEqual(res['generation'], 'gen-abc123')
        self.assertTrue(res['visual']['manifest']['present'])
        self.assertEqual(res['visual']['manifest']['mismatches'], [])
        self.assertEqual(res['protocolVersion'], EP.PROTOCOL_VERSION)
        self.assertEqual(res['ruleVersion'], EP.RULE_VERSION)
        sc = res['scenes'][0]
        m0 = sc['marks'][0]
        self.assertEqual(len(m0['sha256']), 64)
        self.assertEqual(m0['generation'], 'gen-abc123')
        self.assertEqual(sc['beat']['generation'], 'gen-abc123')
        self.assertEqual(len(res['visual']['seams']['cuts']), 1)
        self.assertEqual(res['locators'][0]['issueId'], 'C1')
        self.assertEqual(res['issues'][0]['locator']['objectId'], 'title')
        self.assertTrue(res['issues'][1]['stale'], '旧 contentHash 的问题应自动标 stale')
        self.assertFalse(res['issues'][0]['stale'])
        # ---- 定位查询：object / bbox / sourceRef / frame ----
        q = EP.query(work=self.fx.work, object_id='title')
        self.assertTrue(q['ok'], q.get('message'))
        self.assertEqual([i['id'] for i in q['issues']], ['C1'])
        self.assertEqual(q['query']['objectId'], 'title')
        self.assertEqual(q['context']['comments'][0]['evidence'], 's2 标题压盖 @ 4.20s')
        q2 = EP.query(work=self.fx.work, bbox='50,40,190,110')
        self.assertTrue(q2['ok'])
        self.assertIn('C1', [i['id'] for i in q2['issues']])
        q3 = EP.query(work=self.fx.work, source_ref='scenes.py')
        self.assertTrue(q3['ok'])
        self.assertEqual(q3['issues'][0]['id'], 'C1')
        q4 = EP.query(work=self.fx.work, frame='01_s2_enter')   # 文件名片段
        self.assertTrue(q4['ok'], q4.get('message'))
        self.assertEqual(q4['query']['sceneId'], 's2')
        q5 = EP.query(work=self.fx.work, frame=0)
        self.assertTrue(q5['ok'])
        self.assertEqual(q5['query']['sceneId'], 's1')
        # 裁剪放大（PIL 可用时生成真实文件）
        if _have_pil():
            crop_dir = os.path.join(self.tmp, 'crops')
            q6 = EP.query(work=self.fx.work, object_id='title', crop_dir=crop_dir)
            self.assertTrue(q6['context']['crop']['available'], q6['context']['crop'])
            out = q6['context']['crop']['out']
            self.assertTrue(os.path.isfile(out))
            from PIL import Image
            with Image.open(out) as im:
                self.assertGreater(im.size[0], 160)
        # 无匹配 -> QUERY_NO_MATCH
        q7 = EP.query(work=self.fx.work, object_id='no-such-object')
        self.assertFalse(q7['ok'])
        self.assertEqual(q7.get('error'), 'QUERY_NO_MATCH')

    def test_manifest_mismatch_and_tampered_frame_binding(self):
        EP.build(work=self.fx.work)
        # 改一帧内容 -> MANIFEST 对不上 + 证据 stale
        with open(self.fx.frame_paths[0], 'ab') as fh:
            fh.write(b'X')
        q = EP.query(work=self.fx.work, scene='s1')
        self.assertFalse(q['ok'])
        self.assertEqual(q['state'], 'stale')
        r = EP.build(work=self.fx.work)
        self.assertIn('EVIDENCE_MANIFEST_MISMATCH', {e['code'] for e in r['evidence']})
        self.assertEqual(r['state'], 'partial')
        # CLI 定位查询标志
        rc, out = _silent(EP.main, ['query', '--work', self.fx.work, '--frame', '0', '--json'])
        self.assertIn(rc, (0, 1))
        payload = json.loads(out)
        self.assertEqual(payload['query']['frame'], 0)


class ReviewPacketBriefTests(unittest.TestCase):
    def test_budget_block_and_manifests(self):
        b = RP.budget_block({'visualRounds': 1, 'audioSegments': -1}, {'visualRounds': 2}, enforce=True)
        self.assertEqual(b['limits']['visualRounds'], 1)
        self.assertEqual(b['limits']['audioSegments'], 6)   # 非法值回退默认
        self.assertFalse(b['valid'])
        self.assertEqual(b['over'][0], 'visualRounds')
        self.assertTrue(b['ok'] is False)                    # enforce + over
        b2 = RP.budget_block(None, {'exports': 2})            # 默认 advisory
        self.assertTrue(b2['ok'])
        self.assertEqual(b2['over'], ['exports'])
        self.assertEqual(b2['remaining']['visualRounds'], 3)
        self.assertEqual(RP.item_count(), 24)
        self.assertEqual(RP.group_ids(), ['P', 'B', 'V', 'S', 'D', 'A', 'Q'])
        m = RP.packet_manifest(title='t', content_hash='abc', duration_s=8.0, fps=30, frames=240,
                               frame_source='mp4', marks=[], budget_limit={'visualRounds': 2},
                               unverified=[{'dimension': 'audio', 'reason': '无素材'}],
                               evidence={'generation': 'gen-1', 'fingerprint': 'f' * 64, 'scenes': [
                                   {'marks': [{'path': 'frames/a.png', 'sha256': 'a' * 64, 'generation': 'gen-1'}]}]},
                               reference_compare=[{'label': 's1', 'reference': 'ref.png', 'output': 'out.png'}])
        self.assertEqual(m['budget']['limits']['visualRounds'], 2)
        self.assertEqual(m['unverified'][0]['dimension'], 'audio')
        self.assertEqual(m['evidenceGeneration'], 'gen-1')
        self.assertEqual(m['evidence']['frames'][0]['sha256'], 'a' * 64)
        self.assertEqual([q['id'] for q in m['threeQuestions']], ['runs', 'quality', 'after_edits'])
        md = RP.packet_markdown(m, report_path='out/QC-REPORT.md')
        for token in ('审片预算', '未验证项', '三问分开判', '参考 vs 输出对照', 'Q4', 'Q5', '证据代次'):
            self.assertIn(token, md)
        brief = RB.brief_markdown(m)
        for token in ('审片预算', '未验证项纪律', '本案预算', '本案已知未验证项'):
            self.assertIn(token, brief)
        # 旧调用不带新字段也兼容
        old = RP.packet_manifest(title='t', content_hash='abc', duration_s=1.0, fps=30, frames=30,
                                 frame_source='mp4', marks=[])
        self.assertNotIn('evidence', old) if False else self.assertIsNone(old['evidence'])
        self.assertIn('审片预算', RB.brief_markdown(old))


class ReviewScoreLedgerTests(unittest.TestCase):
    def _payload(self, issues=None):
        dims = dict((d, {'score': 90, 'evidence': '见 work/review/_sheet.png @ 2.0s'}) for d in RS.DIMENSION_IDS)
        p = {'dimensions': dims, 'issues': list(issues or [])}
        probe = RS.evaluate({'dimensions': dims, 'issues': list(issues or [])})
        p['claimed'] = dict((f, probe[f]) for f in RS.CLAIM_FIELDS)
        return p

    def test_penalty_dedup_and_hard_vs_quality(self):
        issues = [
            {'id': 'C1', 'root_cause_id': 'RC-title', 'severity': 'CRITICAL', 'status': 'OPEN', 'dimension': 'visual', 'evidence': 'x'},
            {'id': 'M1', 'root_cause_id': 'RC-title', 'severity': 'MAJOR', 'status': 'OPEN', 'dimension': 'visual', 'evidence': 'y'},
            {'id': 'M2', 'severity': 'MAJOR', 'status': 'VERIFIED', 'dimension': 'audio', 'evidence': 'z', 'fix_revision': 2},
            {'id': 'N1', 'severity': 'MINOR', 'status': 'OPEN', 'dimension': 'pace', 'evidence': 'w'},
        ]
        res = RS.evaluate(self._payload(issues))
        self.assertEqual(res['root_cause_groups'].__len__(), 3)
        self.assertEqual(res['severity_penalty'], 45 + 25 + 5)   # RC-title 只扣最高 45
        self.assertEqual(res['quality']['severity_penalty'], 75)
        self.assertEqual(res['quality']['root_cause_groups'], 3)
        self.assertEqual(res['quality']['duplicates'], 1)
        self.assertFalse(res['passed'])
        self.assertEqual(res['hard_gates']['blocking'], ['C1', 'M1'])
        self.assertEqual(res['blocking_issue_ids'], ['C1', 'M1'])
        self.assertTrue(res['hard_gates']['ok'])
        self.assertEqual(res['rule_version'], RS.RULE_VERSION)
        self.assertEqual(RS.dedupe_root_causes(issues)['penalty_total'], 75)
        # 校准表
        res2 = RS.evaluate(self._payload(issues), penalty_table={'CRITICAL': 30, 'MAJOR': 10})
        self.assertEqual(res2['severity_penalty'], 30 + 10 + 5)
        self.assertEqual(RS.dedupe_root_causes([{'id': 'a', 'severity': 'TRIVIAL'}])['penalty_total'], 0)
        self.assertEqual(RS.severity_penalty('TRIVIAL', {'TRIVIAL': 2}), 2)

    def test_unverified_dimension_cannot_be_scored(self):
        p = self._payload()
        p['unverified'] = [{'dimension': 'audio', 'reason': '无音频素材'}]
        res = RS.evaluate(p)
        self.assertIn('UNVERIFIED_DIMENSION_SCORED:audio', res['errors'])
        self.assertFalse(res['ok'])
        self.assertFalse(res['passed'])
        p2 = self._payload()
        p2['dimensions']['audio'] = {'score': None, 'evidence': '无音频素材，无法验证'}
        p2['unverified'] = [{'dimension': 'audio', 'reason': '无音频素材'}]
        probe = RS.evaluate({'dimensions': p2['dimensions'], 'issues': []})
        p2['claimed'] = dict((f, probe[f]) for f in RS.CLAIM_FIELDS)
        res2 = RS.evaluate(p2)
        self.assertNotIn('UNVERIFIED_DIMENSION_SCORED:audio', res2['errors'])
        self.assertEqual(res2['unverified_dimensions'], ['audio'])
        self.assertEqual(res2['hard_gates']['unverified_dimensions'], ['audio'])

    def test_issueledger_locator_content_binding_and_roundtrip(self):
        row = {'id': 'C1', 'severity': 'CRITICAL', 'status': 'OPEN', 'owner_stage': 'visual',
               'revision': None, 'opened_round': 1, 'last_seen_round': 1, 'evidence': 'e', 'closed_by': ''}
        prev = {'version': 1, 'issues': [row]}
        # 旧行往返不凭空多字段
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'issues.json')
            baked = IL._coerce_ledger(prev)
            IL.save(p, baked)
            self.assertEqual(IL.load(p), prev)
        # 新问题带 locator + root_cause + 当前 content_hash
        r = IL.carry_forward(prev, [{'id': 'C1', 'status': 'OPEN',
                                     'locator': {'at': 4.2, 'objectId': 'title', 'bbox': [1, 2, 30, 40]},
                                     'root_cause_id': 'RC1'}], 2, {}, content_hash='hash-a')
        out = r['ledger']['issues'][0]
        self.assertEqual(out['locator'], {'at': 4.2, 'objectId': 'title', 'bbox': [1.0, 2.0, 30.0, 40.0]})
        self.assertEqual(out['root_cause_id'], 'RC1')
        self.assertEqual(out['contentHash'], 'hash-a')
        self.assertNotIn('stale', out)
        # 内容变了且未重确认 -> 自动 stale
        r2 = IL.carry_forward(r['ledger'], ['C1'], 3, {}, content_hash='hash-b')
        self.assertTrue(r2['ledger']['issues'][0]['stale'])
        self.assertEqual(r2['stale'], ['C1'])
        # reconfirm 后重绑并清 stale
        r3 = IL.carry_forward(r2['ledger'], [{'id': 'C1', 'status': 'OPEN', 'reconfirm': True}], 4, {}, content_hash='hash-b')
        self.assertFalse(r3['ledger']['issues'][0].get('stale'))
        self.assertEqual(r3['ledger']['issues'][0]['contentHash'], 'hash-b')
        # 扣分去重
        ps = IL.penalty_summary(r3['ledger'])
        self.assertEqual(ps['penalty_total'], 45)
        self.assertEqual(ps['groups_count'], 1)
        self.assertEqual(IL.penalty_for('MAJOR', IL.penalty_table({'MAJOR': 20})), 20)
        self.assertEqual(IL.summary(r3['ledger'])['stale_count'], 0)


class OverridesTests(unittest.TestCase):
    def _project(self, d):
        _wj(os.path.join(d, 'work', 'design.json'), {'visual': {'layout': 'left-stack', 'palette': {'accent': [1, 2, 3]}}},
            )
        _wj(os.path.join(d, 'film.json'), {'title': 't', 'lines': [{'id': 's1', 'text': 'a'}, {'id': 's2', 'text': 'b'}]})

    def test_apply_priority_cleanup_and_fingerprint(self):
        with tempfile.TemporaryDirectory() as d:
            self._project(d)
            base = OV.load_docs(d)
            r = OV.add(d, 'design', '/visual/layout', 'center', note='用户指定', bases=base)
            self.assertTrue(r['written'])
            self.assertNotEqual(OV.fingerprint(d), '')
            merged = OV.apply_all(d)
            self.assertEqual(merged['design']['visual']['layout'], 'center')
            # 同 path 后写者胜
            OV.add(d, 'design', '/visual/layout', 'center')
            self.assertEqual(OV.apply_all(d)['design']['visual']['layout'], 'center')
            # 重生成 design.json 不冲掉覆盖
            _wj(os.path.join(d, 'work', 'design.json'), {'visual': {'layout': 'left-stack', 'palette': {'accent': [9, 9, 9]}}})
            self.assertEqual(OV.apply_to_design(_rj(os.path.join(d, 'work', 'design.json')), OV.load(d))['visual']['layout'], 'center')
            # no-op 覆盖（值等于基础层）自动清理并删文件
            r2 = OV.add(d, 'design', '/visual/layout', 'left-stack', bases=OV.load_docs(d))
            self.assertFalse(r2['written'])
            self.assertTrue(r2['deleted'])
            self.assertFalse(os.path.exists(os.path.join(d, 'work', 'overrides.json')))
            # 路径不存在 -> cleanup 丢弃
            r3 = OV.add(d, 'design', '/visual/nope/x', 1, bases=OV.load_docs(d))
            self.assertFalse(r3['written'])
            # film 覆盖 + remove + check
            OV.add(d, 'film', '/lines/0/text', '改过的第一句', bases=OV.load_docs(d))
            OV.add(d, 'film', '/lines/1/text', 'x', bases=OV.load_docs(d))
            self.assertEqual(OV.apply_all(d)['film']['lines'][0]['text'], '改过的第一句')
            ck = OV.check(d, bases=OV.load_docs(d))
            self.assertTrue(ck['ok'], ck['issues'])
            # 手写一条基础层不存在的路径 -> check 报 OVERRIDE_PATH_MISSING（只读，不改盘）
            ovp = os.path.join(d, 'work', 'overrides.json')
            ovdoc = _rj(ovp)
            ovdoc['overrides'].append({'id': 'ov-bad', 'target': 'film', 'path': '/lines/9/text', 'value': 'x'})
            _wj(ovp, ovdoc)
            ck2 = OV.check(d, bases=OV.load_docs(d))
            self.assertFalse(ck2['ok'])
            self.assertIn('OVERRIDE_PATH_MISSING', [i['code'] for i in ck2['issues']])
            # 复原合法条目（/lines/0/text）后才继续 remove/清空流程
            ovdoc['overrides'] = [e for e in ovdoc['overrides'] if e.get('id') != 'ov-bad']
            _wj(ovp, ovdoc)
            # 手工改 changes.json 有 human 流水
            ch = CK.list_changes(d)['changes']
            self.assertTrue(any(c['source'] == 'human' and 'overrides' in c['target'] for c in ch))
            # remove 后删空自动删文件
            for ent in OV.load(d):
                OV.remove(d, entry_id=ent['id'], bases=OV.load_docs(d))
            self.assertEqual(OV.fingerprint(d), '')
            self.assertFalse(os.path.exists(os.path.join(d, 'work', 'overrides.json')))
            # 简写 dict 形态
            rows = OV.normalize({'design': {'/visual/layout': 'center'}})
            self.assertEqual(rows[0]['path'], '/visual/layout')
            with self.assertRaises(ValueError):
                OV.normalize({'overrides': [{'target': 'bad', 'path': '/x', 'value': 1}]})
            with self.assertRaises(ValueError):
                OV.normalize({'overrides': [{'path': 'no-slash', 'value': 1}]})


class ChangekitLocatorTests(unittest.TestCase):
    def _project(self, d):
        os.makedirs(os.path.join(d, 'work'), exist_ok=True)
        shutil.copy(os.path.join(SCRIPTS, '..', 'assets', 'film.json'), os.path.join(d, 'film.json'))
        shutil.copy(os.path.join(SCRIPTS, '..', 'assets', 'design_fixture.json'), os.path.join(d, 'work', 'design.json'))

    def test_locator_scope_changes_and_revert(self):
        with tempfile.TemporaryDirectory() as d:
            self._project(d)
            film = os.path.join(d, 'film.json')
            doc = _rj(film)
            lid = doc['lines'][0]['id']
            another = doc['lines'][1]['id']
            c = CK.create(d)
            eid = c['id']
            # locator 限定到 lines[0]：改 lines[1] 必须被拒
            with self.assertRaises(ValueError):
                CK.patch(d, eid, [{'op': 'set', 'path': '/lines/1/text', 'value': '越界'}],
                         locator={'objectId': lid})
            self.assertEqual(_rj(film)['lines'][1]['text'], doc['lines'][1]['text'])
            # 改被指认对象允许
            p = CK.patch(d, eid, [{'op': 'set', 'path': '/lines/0/text', 'value': '定位式修改第一句'}],
                         locator={'objectId': lid, 'field': 'text'}, source='experiment')
            self.assertTrue(p['ok'])
            self.assertTrue(p['changeIds'])
            self.assertEqual(p['scope'], ['/lines/0/text'])
            # sourceRef 解析
            scopes = CK._resolve_scope(_rj(film), 'film.json', {'sourceRef': 'film.json#/lines/0/text'})
            self.assertEqual(scopes, ['/lines/0/text'])
            # 无法解析的 locator 失败关闭
            with self.assertRaises(ValueError):
                CK.patch(d, eid, [{'op': 'set', 'path': '/title', 'value': 'x'}], locator={'objectId': 'no-such'})
            # 变更流水可查、可回滚
            ch = CK.diff(d)['changes']
            self.assertTrue(any(r['path'] == '/lines/0/text' and r['new'] == '定位式修改第一句' for r in ch))
            cid = ch[-1]['id']
            self.assertFalse(CK.revert(d, cid)['ok'], '未 confirm 不得回滚')
            # revert 是库函数，直接作用于正式文件；先模拟 apply 写回后回滚场景：用 record_changes + revert 测试
            base_text = _rj(film)['lines'][0]['text']
            rec = CK.record_changes(d, 'film.json', [{'path': '/lines/0/text', 'old': base_text, 'new': '已写入的新值'}])
            doc2 = _rj(film)
            doc2['lines'][0]['text'] = '已写入的新值'
            _wj(film, doc2)
            rv = CK.revert(d, rec[0]['id'], confirm=True)
            self.assertTrue(rv['ok'], rv)
            self.assertEqual(_rj(film)['lines'][0]['text'], base_text)
            self.assertTrue(os.path.isfile(os.path.join(d, rv['backup'])))
            # 当前值已不是 new -> conflict
            doc3 = _rj(film)
            doc3['lines'][0]['text'] = '被别人又改了'
            _wj(film, doc3)
            rec2 = CK.record_changes(d, 'film.json', [{'path': '/lines/0/text', 'old': 'a', 'new': 'b'}])
            rv2 = CK.revert(d, rec2[0]['id'], confirm=True)
            self.assertFalse(rv2['ok'])
            self.assertEqual(rv2['error'], 'conflict')


class StagewatchCacheDegradationTests(unittest.TestCase):
    def test_stagewatch_reasons_and_closure(self):
        self.assertEqual(SW.minimal_rerun('tts'), ['tts', 'layout', 'cues', 'sfx', 'audio', 'frames', 'mux', 'qa', 'editlist'])
        self.assertIn('frames', SW.minimal_rerun('design'))
        self.assertIn('qa', SW.invalidation_closure('style'))
        with tempfile.TemporaryDirectory() as d:
            work = os.path.join(d, 'work')
            os.makedirs(work)
            film = os.path.join(d, 'film.json')
            _wj(film, {'title': 'a', 'lines': [{'id': 's1', 'text': '第一句'}]})
            _wj(os.path.join(work, 'style.json'), {'ok': True})
            _wj(os.path.join(work, 'timeline.json'), {'total': 4.0, 'scenes': []})
            SW.snapshot(work, 'style', sources={'script': film})
            SW.snapshot(work, 'tts', sources={'script': film})
            SW.snapshot(work, 'layout', sources={'script': film})
            _wj(film, {'title': 'a', 'lines': [{'id': 's1', 'text': '改过的台词'}]})
            rows = SW.explain(work, stages=['tts'], sources={'script': film})
            self.assertTrue(rows[0]['stale_reasons'])
            sr = rows[0]['stale_reasons'][0]
            self.assertIn('剧本', sr['changed'])
            self.assertIn('TTS', sr['invalidates'])
            self.assertIn('python render.py --stage tts', sr['minimalRerun'])
            self.assertIn('layout', sr['minimalStages'])
            errs, warns = SW.report(work, stages=['tts'], sources={'script': film}, write=lambda *_: None)
            self.assertTrue(warns or errs)

    def test_degradations_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            work = os.path.join(d, 'work')
            r1 = DG.record(work, 'tts_retry', '第 2 句 edge-tts 失败后重试成功', stage='tts', fallback='edge-tts', impact='无')
            self.assertTrue(r1['appended'])
            r2 = DG.record(work, 'tts_retry', '第 2 句 edge-tts 失败后重试成功', stage='tts', fallback='edge-tts', impact='无')
            self.assertFalse(r2['appended'])
            self.assertTrue(r2.get('deduplicated'))
            DG.record(work, 'font_fallback', '思源黑体缺失，回退 Noto Sans SC', stage='frames', fallback='Noto Sans SC')
            s = DG.summary(work)
            self.assertEqual(s['total'], 2)
            self.assertEqual(s['byCategory']['tts_retry'], 1)
            self.assertEqual(s['byCategory']['font_fallback'], 1)
            lines = DG.report_lines(work)
            self.assertTrue(any('降级记录' in x for x in lines))
            self.assertTrue(any('font_fallback' in x for x in lines))
            self.assertEqual(DG.count(work), 2)
            with self.assertRaises(ValueError):
                DG.record(work, 'other', '')
            self.assertFalse(DG.clear(work)['ok'])
            self.assertTrue(DG.clear(work, confirm=True)['deleted'])
            self.assertEqual(DG.summary(work)['total'], 0)
            # 坏账本不崩、不当作没有降级
            with open(os.path.join(work, 'degradations.json'), 'w', encoding='utf-8') as fh:
                fh.write('{broken')
            self.assertTrue(DG.summary(work)['broken'])

    def test_checkcache_pass_only_and_segment_plan(self):
        with tempfile.TemporaryDirectory() as d:
            work = os.path.join(d, 'work')
            os.makedirs(work)
            f1 = os.path.join(work, 'a.bin')
            with open(f1, 'wb') as fh:
                fh.write(b'AAAA')
            fp1 = CC.input_fingerprint({'mp4': f1, 'k': 1})
            calls = []
            def compute():
                calls.append(1)
                return {'status': 'pass', 'vmaf': 88.5}
            tool = CC.tool_identity('qavmaf', '1.2')
            r1 = CC.get_or_compute(work, 'g11', fp1, compute, tool=tool)
            r2 = CC.get_or_compute(work, 'g11', fp1, compute, tool=tool)
            self.assertFalse(r1['cached'])
            self.assertTrue(r1['saved'])
            self.assertTrue(r2['cached'])
            self.assertEqual(len(calls), 1)
            # 输入变 -> 不命中；工具身份变 -> 不命中
            with open(f1, 'wb') as fh:
                fh.write(b'BBBB')
            fp2 = CC.input_fingerprint({'mp4': f1, 'k': 1})
            self.assertNotEqual(fp1, fp2)
            self.assertIsNone(CC.load_pass(work, 'g11', fp2, tool=tool))
            self.assertIsNone(CC.load_pass(work, 'g11', fp1, tool=CC.tool_identity('qavmaf', '2.0')))
            # fail / skip 永不缓存
            rf = CC.get_or_compute(work, 'g9', fp2, lambda: {'status': 'fail'}, tool=tool)
            self.assertFalse(rf['saved'])
            self.assertIsNone(CC.load_pass(work, 'g9', fp2, tool=tool))
            rs = CC.get_or_compute(work, 'g9', fp2, lambda: {'status': 'skipped'}, tool=tool)
            self.assertFalse(rs['saved'])
            self.assertIsNone(CC.load_pass(work, 'g9', fp2, tool=tool))
            st = CC.stats(work)
            self.assertEqual(st['entries'], 1)
            self.assertTrue(CC.cache_dir(work).startswith(os.path.join(work, '.cache', 'checks')))
            self.assertFalse(CC.clear(work)['ok'])
            self.assertEqual(CC.clear(work, confirm=True)['removed'], 1)
            # 分段续渲合并
            plan = CC.plan_segment_reruns(10, [1, 2, 5, 8], merge_gap=1, max_group=4)
            self.assertEqual(plan['groups'], [[1, 2], [5], [8]])
            plan2 = CC.plan_segment_reruns(10, [1, 2, 3, 4, 5], merge_gap=1, max_group=3)
            self.assertEqual(plan2['groups'], [[1, 2, 3], [4, 5]])
            self.assertEqual(plan2['skipped'], 5)
            self.assertEqual(plan2['rerunCount'], 5)
            cost = CC.estimate_rerun_cost(plan2['groups'])
            self.assertEqual(cost['segments'], 5)


class CriticVlmLifecycleTests(unittest.TestCase):
    def test_vlm_schema_retry_and_failframes(self):
        try:
            import critic as CR
        except SystemExit:
            self.skipTest('critic 依赖 numpy/PIL 不可用')
        with tempfile.TemporaryDirectory() as d:
            img = os.path.join(d, 'a.png')
            from PIL import Image
            Image.new('RGB', (1920, 1080), (18, 22, 30)).save(img)
            # 1) 伪造 VLM：输出无效 -> 重试 1 次后 invalid
            bad = os.path.join(d, 'bad_vlm.py')
            with open(bad, 'w', encoding='utf-8') as fh:
                fh.write('import sys, json\nsys.stdin.read()\nprint(json.dumps([{"cite": "nope", "margin": 99}]))\n')
            cmd = '%s -X utf8 %s' % (sys.executable, bad)
            out = CR._run_vlm(cmd, [img], targets=[('a', img)], attempts=2)
            self.assertFalse(out['ok'])
            self.assertEqual(out['status'], 'invalid')
            self.assertEqual(out['attempts'], 2)
            # 2) 有效输出 -> ok
            good = os.path.join(d, 'good_vlm.py')
            payload = [{'cite': 'a', 'margin': 8, 'hierarchy': 8, 'contrast': 9, 'crowding': 7,
                        'worst': '字号偏小', 'verdict': 'FAIL', 'framesSeen': ['a']}]
            with open(good, 'w', encoding='utf-8') as fh:
                fh.write('import sys, json\nsys.stdin.read()\nprint(json.dumps(%r))\n' % payload)
            cmd2 = '%s -X utf8 %s' % (sys.executable, good)
            ok = CR._run_vlm(cmd2, [img], targets=[('a', img)], attempts=2)
            self.assertTrue(ok['ok'], ok)
            self.assertEqual(ok['attempts'], 1)
            # 时长不符 -> invalid
            payload[0]['durationS'] = 99.0
            with open(good, 'w', encoding='utf-8') as fh:
                fh.write('import sys, json\nsys.stdin.read()\nprint(json.dumps(%r))\n' % payload)
            bad_dur = CR._run_vlm(cmd2, [img], targets=[('a', img)], expect_duration=8.0, attempts=1)
            self.assertFalse(bad_dur['ok'])
            self.assertEqual(bad_dur['status'], 'invalid')
            # FAIL 候选图收进 _failframes
            rows = [{'candidate': 'a', 'path': img, 'score': 40.0, 'metrics': {}, 'notes': []}]
            ff = CR.collect_fail_frames(rows, {'ok': True, 'items': [{'cite': 'a', 'verdict': 'FAIL'}]},
                                        os.path.join(d, '_failframes'))
            self.assertEqual(len(ff), 1)
            self.assertTrue(os.path.isfile(ff[0]['dest']))
            self.assertIn('vlm_verdict_FAIL', ff[0]['reason'])
            self.assertEqual(len(ff[0]['sha256']), 64)


class ReviewLoopTruthTests(unittest.TestCase):
    def _fx(self):
        d = tempfile.mkdtemp(prefix='vs-wg-rl-')
        self.addCleanup(shutil.rmtree, d, True)
        return RSELF.Fixture(d)

    def test_prepare_template_and_unverified_dims(self):
        fx = self._fx()
        r = fx.prepare()
        self.assertTrue(r['created'])
        tv = _rj(os.path.join(fx.review, 'REVIEW.json'))
        self.assertEqual(tv['budget']['limits'], RP.DEFAULT_BUDGET)
        self.assertEqual(tv['unverified'], [])
        self.assertEqual(set(tv['threeQuestions']), {'runs', 'quality', 'after_edits'})
        self.assertEqual(tv['ruleVersion'], RL.RULE_VERSION)
        self.assertEqual(tv['loop']['claimPolicy'], 'advisory')
        # 显式 unverified：未验证不计通过
        fx.submit(mutate=lambda rev: (rev.__setitem__('unverified', [{'dimension': 'audio', 'reason': '无音频'}])))
        res = fx.score()
        self.assertFalse(res['passed'])
        self.assertIn('REVIEW_UNVERIFIED_DIMENSIONS', res['codes'])
        self.assertFalse(res['ledger']['written'])
        # 未打分维度登记 unverified 仍因核心维度 null 被 reviewscore 拦；非核心 audio 可 null
        fx2 = self._fx()
        fx2.prepare()
        def _mut(rev):
            rev['dimensions']['audio'] = {'score': None, 'evidence': '无音频素材，无法验证'}
            rev['unverified'] = [{'dimension': 'audio', 'reason': '无音频素材'}]
            tmp = RS.evaluate({'dimensions': rev['dimensions'], 'issues': []})
            rev['claimed'] = dict((f, tmp[f]) for f in RS.CLAIM_FIELDS)
        fx2.submit(mutate=_mut)
        res2 = fx2.score()
        self.assertIn('REVIEW_UNVERIFIED_DIMENSIONS', res2['codes'])
        self.assertEqual(res2['score']['errors'], [])
        self.assertEqual(res2['unverified'][0]['dimension'], 'audio')

    def test_mutation_after_review_marks_stale(self):
        fx = self._fx()
        fx.prepare()
        fx.submit()
        # 改 film.json -> 输入变更，旧回执不能结项
        film = _rj(fx.film)
        film['title'] = '评审后改的标题'
        _wj(fx.film, film)
        res = fx.score()
        self.assertFalse(res['passed'])
        self.assertIn('INPUTS_CHANGED_AFTER_REVIEW', res['codes'])
        self.assertTrue(res['stale'])
        self.assertFalse(res['verifiedAfterMutation'])
        st = fx.status()
        self.assertEqual(st['state'], 'stale')
        self.assertIn('INPUTS_CHANGED_AFTER_REVIEW', st['codes'])
        self.assertFalse(st['verifiedAfterMutation'])
        self.assertFalse(res['ledger']['written'])
        # 改回/重新 prepare 后恢复正常
        r2 = fx.prepare()
        self.assertEqual(r2['round'], 2)
        fx.submit()
        ok = fx.score()
        self.assertTrue(ok['passed'], ok)
        self.assertTrue(ok['verifiedAfterMutation'])

    def test_schema_retry_once_then_invalid(self):
        fx = self._fx()
        fx.prepare()
        fx.submit(mutate=lambda rev: rev['dimensions'].__setitem__('story', {'score': 'bad', 'evidence': 'x'}))
        r1 = fx.score()
        self.assertFalse(r1['passed'])
        self.assertIn('REVIEW_SCHEMA_INVALID', r1['codes'])
        self.assertEqual(r1['schemaValidation']['status'], 'retryable')
        self.assertTrue(r1['schemaValidation']['retryable'])
        self.assertFalse(os.path.exists(fx.score_path()), '第 1 次不合格不归档、不写 SCORE')
        r2 = fx.score()
        self.assertIn('REVIEW_SCHEMA_INVALID', r2['codes'])
        self.assertEqual(r2['schemaValidation']['status'], 'invalid')
        self.assertTrue(r2['stale'])
        # 第 2 次已归档为失败轮：status 视作 scored-fail（回执已不可复评）
        self.assertEqual(fx.status()['state'], 'scored-fail')

    def test_strict_claim_checks_and_budget_pairwise(self):
        fx = self._fx()
        fx.prepare()
        # 现有 GOOD_EVIDENCE 无锚点、无 observedDuration；默认只警告不阻断
        fx.submit()
        res = fx.score()
        self.assertTrue(res['passed'], res)
        self.assertTrue(any(w.startswith('CLAIM_ANCHOR_MISSING') for w in res['warnings']))
        self.assertIn('CLAIM_DURATION_MISSING', res['warnings'])
        self.assertEqual(res['claimChecks']['duration']['expected'], 8.0)
        self.assertEqual(res['claimChecks']['duration']['status'], 'missing')
        # strict-claims 下升级为阻断
        fx2 = self._fx()
        fx2.prepare()
        fx2.submit()
        res2 = RL.score(work=fx2.work, strict_claims=True)
        self.assertFalse(res2['passed'])
        self.assertIn('CLAIM_ANCHOR_MISSING', res2['codes'])
        self.assertIn('CLAIM_DURATION_MISSING', res2['codes'])
        # 带锚点 + 时长在容差内 + 引文命中 >=2 次 -> strict 也过
        fx3 = self._fx()
        fx3.prepare()
        anchor = 'work/review/_sheet.png @ 2.00s（00:00:02.000）；原句“第一句”与「第一句」'
        dims = dict((d, {'score': 90, 'evidence': anchor}) for d in RS.DIMENSION_IDS)
        fx3.submit(dims=dims, mutate=lambda rev: (rev.__setitem__('observedDuration', 9.5),
                                                  rev['claimed'].__setitem__('weighted_score', 90.0)))
        res3 = RL.score(work=fx3.work, strict_claims=True)
        self.assertTrue(res3['passed'], res3)
        self.assertEqual(res3['claimChecks']['duration']['status'], 'pass')
        self.assertTrue(all(q['verified'] for q in res3['claimChecks']['quotes']))
        # 引文只在语料里命中 0 次 -> strict 阻断
        fx4 = self._fx()
        fx4.prepare()
        bad = dict((d, {'score': 90, 'evidence': '00:00:02.000 画面里写着“根本不存在的台词”'}) for d in RS.DIMENSION_IDS)
        fx4.submit(dims=bad, mutate=lambda rev: rev.__setitem__('observedDuration', 8.0))
        res4 = RL.score(work=fx4.work, strict_claims=True)
        self.assertIn('REVIEW_CLAIM_QUOTE_UNVERIFIED', res4['codes'])
        # 预算：默认超限只警告；enforce 才阻断
        fx5 = self._fx()
        fx5.prepare()
        fx5.submit(mutate=lambda rev: rev.__setitem__('budget', {'used': {'visualRounds': 9}, 'enforce': False}))
        res5 = fx5.score()
        self.assertTrue(res5['passed'], res5)
        self.assertIn('REVIEW_BUDGET_OVER:visualRounds', res5['warnings'])
        fx6 = self._fx()
        fx6.prepare()
        fx6.submit(mutate=lambda rev: rev.__setitem__('budget', {'used': {'visualRounds': 9}, 'enforce': True}))
        res6 = fx6.score()
        self.assertFalse(res6['passed'])
        self.assertIn('REVIEW_BUDGET_EXCEEDED', res6['codes'])
        # pairwise：默认关闭即使缺也不阻断；--pairwise 开启缺 -> PAIRWISE_MISSING；不一致 -> NOT_AGREED；一致 -> 采纳
        fx7 = self._fx()
        fx7.prepare()
        fx7.submit()
        r7 = RL.score(work=fx7.work, pairwise=True)
        self.assertIn('PAIRWISE_MISSING', r7['codes'])
        fx8 = self._fx()
        fx8.prepare()
        fx8.submit(mutate=lambda rev: rev.__setitem__('pairwise', {'candidate': 'B', 'baseline': 'A', 'raters': [
            {'order': 'AB', 'preference': 'B'}, {'order': 'BA', 'preference': 'A'}]}))
        r8 = RL.score(work=fx8.work, pairwise=True)
        self.assertIn('PAIRWISE_NOT_AGREED', r8['codes'])
        self.assertFalse(r8['pairwise']['agree'])
        fx9 = self._fx()
        fx9.prepare()
        fx9.submit(mutate=lambda rev: rev.__setitem__('pairwise', {'candidate': 'B', 'baseline': 'A', 'raters': [
            {'order': 'AB', 'preference': 'B'}, {'order': 'BA', 'preference': 'B'}]}))
        r9 = RL.score(work=fx9.work, pairwise=True)
        self.assertTrue(r9['pairwise']['agree'])
        self.assertEqual(r9['pairwise']['adopted'], 'B')
        self.assertNotIn('PAIRWISE_NOT_AGREED', r9['codes'])
        # 失败轮：假 mp4 过小 -> failFrames 如实 skipped，不伪造图
        fx10 = self._fx()
        fx10.prepare()
        fx10.submit(issues=[{'id': 'C1', 'severity': 'CRITICAL', 'status': 'OPEN', 'dimension': 'visual',
                             'evidence': 's2@4.20s 标题压盖', 'locator': {'at': 4.2}}])
        r10 = fx10.score()
        self.assertFalse(r10['passed'])
        self.assertIn('skipped', r10['failFrames'])
        self.assertFalse(r10['failFrames']['extracted'])
        self.assertFalse(os.path.isdir(os.path.join(fx10.review, '_failframes', 'frames')))
        # 失败轮带定位问题 + 台账定位/内容绑定写回 + 历史带版本
        led = _rj(fx10.ledger_path())
        self.assertEqual(led['issues'][0]['locator'], {'at': 4.2})
        self.assertEqual(led['issues'][0]['contentHash'], 'hash-a')
        hist = fx10.history()
        self.assertEqual(hist['rounds'][0]['ruleVersion'], RL.RULE_VERSION)
        self.assertTrue(hist['rounds'][0]['verifiedAfterMutation'])   # 输入未被改，只是评审未通过
        self.assertTrue(r10['verifiedAfterMutation'])


def _silent(fn, *args, **kwargs):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        rc = fn(*args, **kwargs)
    return rc, buf.getvalue()


if __name__ == '__main__':
    unittest.main(verbosity=2)
