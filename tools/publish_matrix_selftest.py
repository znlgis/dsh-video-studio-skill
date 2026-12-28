# -*- coding: utf-8 -*-
"""publish_matrix_selftest.py — P1-8 多平台发布矩阵离线回归（不联网；Pillow/ffmpeg 缺失时相应用例 SKIP）。

覆盖：
  1) 旧 B 站默认行为不变：make_kit / verify_kit / make_cover 旧 4 文件名；
  2) 发布矩阵：douyin/xiaohongshu/shipinhao/kuaishou/bilibili 的规格来源档位、画布尺寸、标题/简介/章节/话题；
  3) 竖屏封面真实渲染尺寸（1080x1920）与平台竖版画布（1080x1440 / 1080x1260）；
  4) 封面帧：缺成片如实 skipped；有 ffmpeg+成片时抽帧并写入 manifest；
  5) publish-manifest.json：新产物 sha256/大小 + film/timeline 哈希；verify 在缺 film/timeline、改 film、改产物时失败关闭；
  6) 缺 film/timeline/坏 JSON 时 CLI 结构化失败且不写伪物料。
用法：python tools/publish_matrix_selftest.py   # 0=通过（允许 SKIP，输出会注明）
"""
from __future__ import annotations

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
os.environ.setdefault("VIDEO_STUDIO_LAYOUT", "landscape")

import platforms as PLT  # noqa: E402
import publishkit as PK  # noqa: E402

try:
    from PIL import Image  # noqa: E402
    PIL_OK = True
except Exception:                                             # noqa: BLE001
    PIL_OK = False


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def _write_text(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _fixture(root, *, video_size=(1080, 1920), portrait=True):
    film = {
        "title": "城市夜行：三个被忽略的细节",
        "lines": [
            {"id": "l01", "kind": "hook", "chapter": "01 · 开场", "text": "夜里十点的街道，其实藏着很多细节。",
             "sub": "夜里十点的街道", "big": "城市夜行", "kicker": "NIGHT WALK"},
            {"id": "l02", "kind": "body", "chapter": "02 · 灯光", "text": "第一处是路灯的颜色，比白天更暖。",
             "sub": "路灯的颜色", "big": "暖色路灯"},
            {"id": "l03", "kind": "outro", "chapter": "99 · 收尾", "text": "下次夜行，记得抬头看看。",
             "sub": "记得抬头看看", "big": "下次夜行"},
        ],
        "publish": {"topics": ["城市夜行", "夜景观察", "街头细节"]},
    }
    timeline = {
        "total": 42.5, "fps": 30,
        "video": {"out_w": video_size[0], "out_h": video_size[1], "fps": 30},
        "scenes": [
            {"id": "l01", "start": 0.0, "end": 12.0},
            {"id": "l02", "start": 12.0, "end": 28.0},
            {"id": "l03", "start": 28.0, "end": 42.5},
        ],
    }
    os.makedirs(os.path.join(root, "work"), exist_ok=True)
    _write(os.path.join(root, "film.json"), film)
    _write(os.path.join(root, "work", "timeline.json"), timeline)
    _write(os.path.join(root, "work", "intake.json"), {"mode": {"resolved": "hybrid"}})
    _write(os.path.join(root, "work", "design.json"), {
        "visual": {"palette": {"bg": "#0d1117", "ink": "#f2f5f7", "accent": "#4ea1ff",
                                  "accent2": "#ffb454", "muted": "#9aa7b4"}}}
    )
    return film, timeline


def _read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _img_size(path):
    with Image.open(path) as im:
        return im.size


def _run_cli(cwd, *args):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.setdefault("VIDEO_STUDIO_LAYOUT", "landscape")
    cmd = [sys.executable, os.path.join(SCRIPTS, "publishkit.py")] + list(args)
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=180)
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()


class PublishMatrixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="publish-matrix-selftest-")
        self.proj = os.path.join(self.tmp, "proj")
        self.film, self.timeline = _fixture(self.proj)
        self.out = os.path.join(self.proj, "out", "publish")

    def tearDown(self):
        if os.path.isdir(self.tmp) and os.path.abspath(self.tmp).startswith(os.path.abspath(tempfile.gettempdir())):
            shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------ 旧行为兼容
    def test_legacy_bilibili_kit_and_cover_unchanged(self):
        kit = PK.make_kit(os.path.join(self.proj, "film.json"), os.path.join(self.proj, "work"), self.out)
        self.assertTrue(kit["ok"] and kit["kind"] == "kit")
        self.assertEqual(kit["platform"], "bilibili")
        self.assertIn("本片要点", kit["description"])
        self.assertIn("00:12 02 · 灯光", kit["description"])
        v = PK.verify_kit(os.path.join(self.proj, "film.json"), os.path.join(self.proj, "work"), self.out)
        self.assertEqual(v["state"], "verified")
        if not PIL_OK:
            self.skipTest("Pillow 不可用：封面尺寸子项跳过")
        cov = PK.make_cover(os.path.join(self.proj, "film.json"), os.path.join(self.proj, "work"), self.out)
        names = [os.path.basename(p) for p in cov["files"]]
        for n in ("cover-bilibili-1920x1080.png", "cover-bilibili-1920x1080.jpg",
                  "cover-bilibili-1146x717.png", "cover-bilibili-1146x717.jpg",
                  "cover-vertical-1080x1920.png", "cover-vertical-1080x1920.jpg"):
            self.assertIn(n, names)
        self.assertEqual(_img_size(os.path.join(self.out, "cover-bilibili-1920x1080.png")), (1920, 1080))
        self.assertEqual(_img_size(os.path.join(self.out, "cover-bilibili-1146x717.png")), (1146, 717))
        self.assertEqual(_img_size(os.path.join(self.out, "cover-vertical-1080x1920.png")), (1080, 1920))

    def test_platform_alias_shipinhao_maps_to_wechat_channels(self):
        self.assertEqual(PLT.canonical_id("shipinhao"), "wechat-channels")
        self.assertEqual(PLT.spec_for("shipinhao")["name"], "视频号")
        self.assertEqual(PK._platform_key("shipinhao"), "shipinhao")
        with self.assertRaises(PK.PublishError) as cm:
            PK._platform_key("weibo")
        self.assertEqual(cm.exception.code, "platform_unknown")

    # ------------------------------------------------------------ 矩阵产物
    def test_matrix_builds_all_platforms_spec_sheet_and_manifest(self):
        if not PIL_OK:
            self.skipTest("Pillow 不可用：封面渲染/矩阵测试跳过")
        m = PK.make_matrix(os.path.join(self.proj, "film.json"), os.path.join(self.proj, "work"), self.out,
                           video="")
        self.assertTrue(m["ok"] and m["kind"] == "matrix")
        self.assertEqual(list(m["platforms"].keys()), list(PK.MATRIX_PLATFORMS))
        # 平台规格只来自 platforms.py；来源档位保留
        expected = {
            "douyin": (("douyin",), (1080, 1920)),
            "xiaohongshu": (("xiaohongshu",), (1080, 1440)),
            "shipinhao": (("wechat-channels",), (1080, 1260)),
            "kuaishou": (("kuaishou",), (1080, 1920)),
            "bilibili": (("bilibili",), (1920, 1080)),
        }
        for key, (canon, size) in expected.items():
            kit = m["platforms"][key]
            self.assertEqual(kit["platform_id"], canon[0])
            spec = kit["spec"]
            self.assertEqual(tuple(spec["size"]), size)
            src = PLT.PLATFORMS[canon[0]]
            self.assertEqual(spec["source"], src["source"])
            self.assertEqual(spec["verified_at"], src["verified_at"])
            self.assertEqual(spec["safe_area"], src["safe_area"])
            self.assertTrue(kit["editorial"]["heuristic"])
            self.assertTrue(kit["title"] and kit["description"])
            self.assertIn("verification", kit)
            self.assertEqual(kit["verification"]["filmSha256"], PK._sha256_file(os.path.join(self.proj, "film.json")))
            # 封面尺寸与命名
            covers = [os.path.basename(c) for c in kit["covers"]]
            if key == "bilibili":
                self.assertEqual(covers, ["cover-bilibili-1920x1080.png", "cover-bilibili-1920x1080.jpg",
                                          "cover-bilibili-1146x717.png", "cover-bilibili-1146x717.jpg"])
            else:
                w, h = size
                self.assertEqual(covers, ["cover-%s-%dx%d.png" % (key, w, h), "cover-%s-%dx%d.jpg" % (key, w, h)])
                png = os.path.join(self.out, covers[0])
                self.assertEqual(_img_size(png), (w, h))
        # 标题候选/章节/话题
        bili = m["platforms"]["bilibili"]
        self.assertEqual([c["title"] for c in bili["chapters"]], ["01 · 开场", "02 · 灯光", "99 · 收尾"])
        self.assertEqual([c["start"] for c in bili["chapters"]], [0.0, 12.0, 28.0])
        self.assertIn("00:12 02 · 灯光", bili["description"])
        self.assertIn("#城市夜行", bili["topics"])
        self.assertEqual(bili["topics_source"], "explicit")
        dy = m["platforms"]["douyin"]
        self.assertNotIn("【章节】", dy["description"])
        self.assertIn("#城市夜行", dy["description"])
        self.assertTrue(dy["title_candidates"][0] == dy["title"])
        # 交付核对：竖屏交付 1080x1920 对 douyin/kuaishou pass；对 bilibili fail；shipinhao/xiaohongshu 带时长未核对标记
        self.assertTrue(m["platforms"]["douyin"]["delivery"]["ok"])
        self.assertFalse(m["platforms"]["bilibili"]["delivery"]["ok"])
        self.assertIn("duration_limit_unverified", m["platforms"]["xiaohongshu"]["delivery"]["unverified"])
        self.assertEqual(m["platforms"]["xiaohongshu"]["delivery"]["verdict"], "pass_with_unverified")
        # 单页规格表 / manifest / matrix JSON
        for name in ("publish-spec.md", "publish-manifest.json", "publish-matrix.json",
                     "bilibili-publish.json", "douyin-publish.json", "xiaohongshu-publish.json",
                     "shipinhao-publish.json", "kuaishou-publish.json"):
            self.assertTrue(os.path.isfile(os.path.join(self.out, name)), name)
        with open(os.path.join(self.out, "publish-spec.md"), encoding="utf-8") as fh:
            spec = fh.read()
        self.assertIn("⚠️inferred", spec)
        self.assertIn("不编造官方规格", spec)
        self.assertIn("启发式", spec)
        self.assertIn("1080x1260", spec)
        man = _read_json(os.path.join(self.out, "publish-manifest.json"))
        self.assertEqual(man["schema"], PK.MANIFEST_SCHEMA)
        self.assertEqual(man["verification"]["filmSha256"], PK._sha256_file(os.path.join(self.proj, "film.json")))
        paths = {e["path"] for e in man["files"]}
        for need in ("publish-spec.md", "douyin-publish.json", "cover-douyin-1080x1920.png",
                     "cover-shipinhao-1080x1260.jpg", "bilibili-publish.json"):
            self.assertIn(need, paths)
        for ent in man["files"]:
            fp = os.path.join(self.out, ent["path"])
            self.assertTrue(os.path.isfile(fp), ent["path"])
            self.assertEqual(PK._sha256_file(fp), ent["sha256"], ent["path"])
            self.assertEqual(os.path.getsize(fp), ent["bytes"], ent["path"])
        self.assertEqual(man["coverFrame"]["status"], "skipped")
        self.assertTrue(man["coverFrame"]["reason"])

    def test_vertical_cover_long_title_renders_in_bounds(self):
        if not PIL_OK:
            self.skipTest("Pillow 不可用")
        film, tl = _fixture(self.proj)
        film["title"] = "一个特别特别长的竖屏封面标题用来验证折行不会压到底部角标和平台安全区" * 2
        _write(os.path.join(self.proj, "film.json"), film)
        png = os.path.join(self.out, "_long_vertical.png")
        fonts = PK._cover_font_paths(os.path.join(self.proj, "work"), {})
        sa = PLT.PLATFORMS["douyin"]["safe_area"]
        PK.render_cover(film, {}, tl, (1080, 1920), "", png, fonts=fonts, work=os.path.join(self.proj, "work"),
                        kicker="抖音 · 9:16", safe_area=sa)
        self.assertEqual(_img_size(png), (1080, 1920))
        # 封面不是纯底色：标题区存在与背景不同的像素
        with Image.open(png) as _im:
            im = _im.convert("RGB")
        bg = im.getpixel((2, 2))
        diff = sum(1 for x in range(80, 1000, 20) for y in range(200, 1200, 20) if im.getpixel((x, y)) != bg)
        self.assertGreater(diff, 20, "竖屏封面标题区疑似空白")

    def test_matrix_can_be_restricted_to_platform_subset(self):
        if not PIL_OK:
            self.skipTest("Pillow 不可用")
        m = PK.make_matrix(os.path.join(self.proj, "film.json"), os.path.join(self.proj, "work"), self.out,
                           platforms="douyin,shipinhao")
        self.assertEqual(list(m["platforms"].keys()), ["douyin", "shipinhao"])
        self.assertFalse(os.path.exists(os.path.join(self.out, "kuaishou-publish.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "cover-douyin-1080x1920.png")))

    # ------------------------------------------------------------ 封面帧
    def test_cover_frame_skipped_without_video_and_extracted_when_present(self):
        if not PIL_OK:
            self.skipTest("Pillow 不可用")
        # 没有 out/film.mp4 -> 如实 skipped，不伪造
        m = PK.make_matrix(os.path.join(self.proj, "film.json"), os.path.join(self.proj, "work"), self.out,
                           platforms="douyin")
        self.assertEqual(m["coverFrame"]["status"], "skipped")
        self.assertFalse(os.path.exists(os.path.join(self.out, "cover-frame.png")))
        # 有 ffmpeg 时合成一个 2 秒小视频当 out/film.mp4，再跑 matrix 应真抽出封面帧
        try:
            import filmkit as K  # noqa: PLC0415
            ffmpeg = K.FFMPEG
        except Exception:                                     # noqa: BLE001
            self.skipTest("ffmpeg 不可用：封面帧抽帧子项跳过")
        outdir = os.path.join(self.proj, "out")
        os.makedirs(outdir, exist_ok=True)
        vid = os.path.join(outdir, "film.mp4")
        cmd = [ffmpeg, "-hide_banner", "-v", "error", "-y", "-f", "lavfi", "-i",
               "color=c=0x1f6feb:s=320x568:d=2:r=30", "-c:v", "libx264", "-pix_fmt", "yuv420p", vid]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        except FileNotFoundError:
            # repo 离线 job 不装 ffmpeg：K.FFMPEG 兜底字符串只是 "ffmpeg"，子进程会抛
            # FileNotFoundError。封面帧抽帧子项在此环境不可观测，按 skip 处理（前面的
            # "无成片 -> skipped" 断言已真实执行，不算整条跳过）。
            self.skipTest("ffmpeg 不可用：封面帧抽帧子项跳过")
        if p.returncode != 0 or not os.path.isfile(vid) or os.path.getsize(vid) <= 0:
            self.skipTest("ffmpeg 合成测试视频失败：%s" % (p.stderr or "")[:120])
        m2 = PK.make_matrix(os.path.join(self.proj, "film.json"), os.path.join(self.proj, "work"), self.out,
                            platforms="douyin,kuaishou")
        self.assertEqual(m2["coverFrame"]["status"], "verified", m2["coverFrame"])
        self.assertTrue(os.path.isfile(os.path.join(self.out, "cover-frame.png")))
        man = _read_json(os.path.join(self.out, "publish-manifest.json"))
        self.assertIn("cover-frame.png", {e["path"] for e in man["files"]})

    # ------------------------------------------------------------ 校验与失败关闭
    def test_verify_fails_closed_on_missing_or_mutated_inputs(self):
        if not PIL_OK:
            self.skipTest("Pillow 不可用")
        film_p = os.path.join(self.proj, "film.json")
        work_p = os.path.join(self.proj, "work")
        PK.make_matrix(film_p, work_p, self.out)
        v = PK.verify_all(film_p, work_p, self.out)
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["state"], "verified")
        rc, out, _err = _run_cli(self.proj, "verify", "--film", "film.json", "--work", "work", "--out", "out/publish", "--json")
        self.assertEqual(rc, 0, out)
        self.assertTrue(json.loads(out)["ok"])
        # 改 film -> 全部 stale（manifest / kits）
        film = _read_json(film_p)
        film["title"] = "改过的标题"
        _write(film_p, film)
        v2 = PK.verify_all(film_p, work_p, self.out)
        self.assertFalse(v2["ok"])
        self.assertEqual(v2["states"]["manifest"], "stale")
        self.assertEqual(v2["states"]["platformKits"], "stale")
        self.assertTrue(any("film" in s for s in v2["stale"]))
        rc, out, _err = _run_cli(self.proj, "verify", "--film", "film.json", "--work", "work", "--out", "out/publish", "--json")
        self.assertEqual(rc, 1, out)
        self.assertFalse(json.loads(out)["ok"])
        # 恢复 film，但改一个产物 -> manifest stale
        film["title"] = "城市夜行：三个被忽略的细节"
        _write(film_p, film)
        self.assertTrue(PK.verify_all(film_p, work_p, self.out)["ok"])
        with open(os.path.join(self.out, "publish-spec.md"), "a", encoding="utf-8") as fh:
            fh.write("\n篡改\n")
        v3 = PK.verify_manifest(film_p, work_p, self.out)
        self.assertEqual(v3["state"], "stale")
        self.assertTrue(any("publish-spec.md" in s for s in v3["stale"]))
        # 删 timeline -> stale（不抛异常）
        os.remove(os.path.join(work_p, "timeline.json"))
        v4 = PK.verify_manifest(film_p, work_p, self.out)
        self.assertEqual(v4["state"], "stale")
        # 缺 film -> stale
        os.remove(film_p)
        v5 = PK.verify_manifest(film_p, work_p, self.out)
        self.assertEqual(v5["state"], "stale")
        v6 = PK.verify_all(film_p, work_p, self.out)
        self.assertFalse(v6["ok"])

    def test_missing_film_or_timeline_fails_closed_without_writing(self):
        film_p = os.path.join(self.proj, "film.json")
        tl_p = os.path.join(self.proj, "work", "timeline.json")
        with open(tl_p, "rb") as fh:
            orig_tl = fh.read()
        os.remove(tl_p)
        for action in ("matrix", "all", "kit", "cover"):
            rc, out, _err = _run_cli(self.proj, action, "--film", "film.json", "--work", "work",
                                     "--out", "out/publish", "--json")
            self.assertEqual(rc, 1, "%s 缺 timeline 应 rc=1：%s" % (action, out))
            doc = json.loads(out)
            self.assertFalse(doc.get("ok"))
            self.assertEqual(doc.get("error"), "timeline_missing")
        for name in ("publish-manifest.json", "publish-matrix.json", "publish-spec.md",
                     "douyin-publish.json", "bilibili-publish.json"):
            self.assertFalse(os.path.exists(os.path.join(self.out, name)), "缺 timeline 时不应写 %s" % name)
        with open(tl_p, "wb") as fh:
            fh.write(orig_tl)
        os.remove(film_p)
        for action in ("matrix", "all", "kit"):
            rc, out, _err = _run_cli(self.proj, action, "--film", "film.json", "--work", "work",
                                     "--out", "out/publish", "--json")
            self.assertEqual(rc, 1, "%s 缺 film 应 rc=1：%s" % (action, out))
            doc = json.loads(out)
            self.assertFalse(doc.get("ok"))
            self.assertEqual(doc.get("error"), "film_missing")
        # 坏 JSON -> 结构化失败
        _write_text(film_p, "{broken")
        rc, out, _err = _run_cli(self.proj, "matrix", "--film", "film.json", "--work", "work",
                                 "--out", "out/publish", "--json")
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out).get("error"), "film_invalid_json")
        self.assertFalse(os.path.exists(os.path.join(self.out, "publish-matrix.json")))

    def test_invalid_or_unknown_platforms_rejected(self):
        film_p = os.path.join(self.proj, "film.json")
        work_p = os.path.join(self.proj, "work")
        with self.assertRaises(PK.PublishError) as cm:
            PK.make_matrix(film_p, work_p, self.out, platforms="douyin,weibo")
        self.assertEqual(cm.exception.code, "platform_unknown")
        self.assertFalse(os.path.exists(os.path.join(self.out, "publish-matrix.json")))

    def test_chapter_start_missing_still_fails(self):
        film_p = os.path.join(self.proj, "film.json")
        film = _read_json(film_p)
        film["lines"][1]["id"] = "l999"   # timeline 里没有 l999 的 start
        _write(film_p, film)
        with self.assertRaises(PK.PublishError) as cm:
            PK.make_matrix(film_p, os.path.join(self.proj, "work"), self.out)
        self.assertEqual(cm.exception.code, "chapter_start_missing")
        self.assertFalse(os.path.exists(os.path.join(self.out, "publish-matrix.json")))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                     # noqa: BLE001
            pass
    unittest.main(verbosity=2)
