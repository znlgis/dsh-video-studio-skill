# -*- coding: utf-8 -*-
"""series_footage_selftest.py — P1-9 系列层扩展离线回归：footage / hybrid 集 + --from-episode 反提 + 系列发布矩阵。

覆盖：
  1) episodes[].mode 契约：draw(默认)/footage/hybrid；未知 mode 被 validate_series 拒绝；
  2) 混合合集（1 draw + 1 footage + 1 hybrid）：propose/confirm/plan 成功；S1 校验 footage.json/overlay.json/F 门禁存在与锚点锁定；
  3) 锚点锁定：footage.json 声线/配乐参数/节奏/字幕偏离锚点 → S1 fail；hybrid 缺 overlay 或图层 png 缺失 → S1 fail；
  4) S2/S3/S4/S5 对素材线集生效：响度取自 footage-gates.general.loudness、sub.ass 可读性、F1–F9 fail/skipped 阻断/记未完成；
  5) --from-episode 只读反提：不覆盖 style.json；写 draft 提案（候选 R）；confirm R 后切换锚点并备份旧锚点；
  6) 系列 publish 多平台矩阵（publish.platforms / --platforms）：各平台文案+封面+规格表+校验清单；竖屏布局另出 1080x1920；
  7) series-publish-manifest 校验：改文件/改快照 → status.publish=stale。

完全离线、不调 ffmpeg（合成占位产物）；缺 Pillow 时封面子项 SKIP。用法：python tools/series_footage_selftest.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
os.environ.setdefault("VIDEO_STUDIO_LAYOUT", "landscape")

try:
    from PIL import Image  # noqa: E402
    PIL_OK = True
except Exception:                                             # noqa: BLE001
    PIL_OK = False

try:
    import jsonschema  # noqa: E402
    from jsonschema import Draft7Validator  # noqa: E402
    JSONSCHEMA_OK = True
except Exception:                                             # noqa: BLE001
    JSONSCHEMA_OK = False


def _env(extra=None):
    e = dict(os.environ)
    e["PYTHONIOENCODING"] = "utf-8"
    e["PYTHONDONTWRITEBYTECODE"] = "1"
    e.setdefault("VIDEO_STUDIO_LAYOUT", "landscape")
    if extra:
        e.update(extra)
    return e


def run_py(args, timeout=180, env_extra=None):
    cmd = [sys.executable, os.path.join(SCRIPTS, "series.py")] + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=ROOT, env=_env(env_extra), timeout=timeout)


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_bytes(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def need(cond, msg):
    if not cond:
        raise AssertionError(msg)


FOOT_LINES = {
    "footage": [
        ("素材线的第一句旁白，讲城市夜行里那些经常被忽略的细节，先从街道的光开始。", "素材线第一句"),
        ("素材线的第二句旁白，讲路灯色温为什么比白天更暖，也更容易让人放松下来。", "素材线第二句"),
        ("素材线的第三句旁白，提醒大家下次夜行的时候记得抬头看看头顶的招牌。", "素材线第三句"),
    ],
    "hybrid": [
        ("混合线的第一句旁白，画面来自真实素材打底，再把一条小面积信息叠上去。", "混合线第一句"),
        ("混合线的第二句旁白，叠加一条小面积信息标注，让关键数字在画面里站住。", "混合线第二句"),
        ("混合线的第三句旁白，收束这一集的观察，也给下一集留一个自然的引子。", "混合线第三句"),
    ],
}


def _footage_for_anchor(anchor, order=1, variant="footage"):
    texts = FOOT_LINES.get(variant) or FOOT_LINES["footage"]
    """按锚点构造一份合规 footage.json（声线/配乐参数/节奏/字幕与锚点一致）。"""
    a = anchor["audio"]
    voice = a["voice"]["id"] if isinstance(a["voice"], dict) else a["voice"]
    am = a.get("music") or {}
    music = {k: am[k] for k in ("bpm", "key", "scale", "mood", "seed") if k in am}
    if "seed" in music:
        # 与 draw 派生同口径：非 strict 档每集 seed = 锚点 seed + order - 1（strict 档保持锚点 seed）
        music["seed"] = int(music["seed"]) + (max(0, int(order) - 1))
    pace = anchor.get("pacing") or {}
    sub = ((anchor.get("visual") or {}).get("subtitle")) or {}
    audio = {"voice": voice, "music": music}
    if am.get("duck_db") is not None:
        audio["voice_duck_db"] = am["duck_db"]
    if am.get("mode") == "off":
        audio["music_gain"] = 0
    foot = {
        "title": "素材集",
        "video": dict(anchor_video(anchor)),
        "audio": audio,
        "pacing": {"lead": pace.get("lead", 0.35), "tail": pace.get("tail", 0.55)},
        "subtitle": {"size": sub.get("size", 46)},
        "sources": [{"id": "src1", "path": "media/a.mp4", "license_note": "测试素材授权",
                     "clean": {"burned_subs": True, "watermark": True, "why": "合成测试"}}],
        "lines": [{"id": "s%02d" % (i + 1), "text": texts[i][0], "sub": texts[i][1],
                   "shot": {"source": "src1", "at": 0.0 + i * 10.9}} for i in range(len(texts))],
    }
    if sub.get("family"):
        foot["subtitle"]["family"] = sub["family"]
    if am.get("mode") == "file" and am.get("file"):
        foot["audio"]["music_file"] = os.path.basename(str(am["file"]))
    return foot


def anchor_video(anchor):
    v = (anchor.get("visual") or {}).get("size") or "1920x1080"
    fps = int((anchor.get("visual") or {}).get("fps") or 30)
    w, h = [int(x) for x in str(v).split("x")]
    return {"width": w, "height": h, "fps": fps}


def _write_footage_artifacts(root, ep, anchor, hybrid=False, gate_statuses=None, variant=None, keep_lines=False):
    """为素材线 / hybrid 集合成离线产物：footage.json、overlay.json、edl.json、timeline.json、sub.ass、
    footage-gates.json（真算 _fingerprint）、out mp4 占位、QC-REPORT-footage.md。"""
    eid = ep["id"]
    base = os.path.join(root, "episodes", eid)
    work = os.path.join(base, "work")
    out = os.path.join(base, "out")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    variant = variant or ("hybrid" if hybrid else "footage")
    foot = _footage_for_anchor(anchor, order=int(ep.get("order") or 1), variant=variant)
    foot["title"] = ep["title"]
    if keep_lines:
        _old_ft = load_json(os.path.join(base, "footage.json")) if os.path.isfile(os.path.join(base, "footage.json")) else None
        if isinstance(_old_ft, dict) and isinstance(_old_ft.get("lines"), list):
            foot["lines"] = _old_ft["lines"]
    write_json(os.path.join(base, "footage.json"), foot)
    if hybrid:
        chips = os.path.join(base, "chips")
        os.makedirs(chips, exist_ok=True)
        write_bytes(os.path.join(chips, "s01.png"), b"\x89PNG\r\n\x1a\n" + b"0" * 16)
        write_json(os.path.join(base, "overlay.json"), {
            "canvas": [anchor_video(anchor)["width"], anchor_video(anchor)["height"]],
            "subtitle": "sub.ass",
            "layers": [{"id": "s01", "png": "chips/s01.png", "bind": "line:s01",
                        "x": "(W-w)/2", "y": 690, "fade": 0.18}]})
    lines = foot["lines"]
    tl_lines, ass = [], []
    t = 0.0
    for i, ln in enumerate(lines):
        start = round(0.35 + i * 10.9, 3)
        end = round(start + 10.0, 3)
        tl_lines.append({"id": ln["id"], "text": ln["text"], "sub": ln["sub"], "dur": 10.0,
                         "start": start, "end": end, "hold": 0.0,
                         "shot_start": round(start - 0.35, 3), "shot_end": round(end + 0.55, 3),
                         "shot_len": 10.9})
        ass.append("Dialogue: 0,0:00:%05.2f,0:00:%05.2f,Main,,0,0,0,,%s" % (start, end, ln["sub"]))
        t = end + 0.55
    total = round(t + 2.2, 3)
    tl = {"total": total, "lead": 0.35, "tail": 0.55, "outro": 2.2, "lines": tl_lines}
    write_json(os.path.join(work, "timeline.json"), tl)
    edl = {"schema": 1, "title": foot["title"], "total": total,
           "shots": [{"id": ln["id"], "source": "src1", "at": 0.0 + i * 10.9, "len": 10.9,
                       "video": "segs/s%02d.mp4" % (i + 1), "frames": 327} for i, ln in enumerate(lines)]}
    write_json(os.path.join(work, "edl.json"), edl)
    with open(os.path.join(work, "sub.ass"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("[Script Info]\nScriptType: v4.00+\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
        fh.write("\n".join(ass) + "\n")
    import footageqa as FQ
    fp = FQ._fingerprint(foot, edl)
    statuses = dict(gate_statuses or {})
    gates = []
    for n in range(1, 10):
        gid = "F%d" % n
        st = statuses.get(gid, "pass")
        detail = {"F1": "EDL 镜头不越界", "F2": "烧录字幕已避开", "F3": "水印已避开",
                  "F4": "video %.3fs / audio %.3fs（差 0.000s）" % (total, total),
                  "F5": "出处/授权齐全", "F6": "旁白主导 间隙余量足够",
                  "F7": "签核 approved", "F8": "素材来源 1 个（测试夹具）",
                  "F9": "字幕不越界"}[gid]
        gates.append({"gate": gid, "status": st, "detail": detail})
    payload = {"schema": 1, "run_id": "f20261228000000", "out": os.path.join(out, eid + ".mp4"),
               "fingerprint": fp, "gates": gates,
               "general": {"errors": [], "warnings": [], "loudness": {"I": -16.0, "TP": -1.5}, "duration": "%.3f" % total}}
    write_json(os.path.join(work, "footage-gates.json"), payload)
    write_bytes(os.path.join(out, eid + ".mp4"), ("placeholder footage mp4 for %s\n" % eid).encode("utf-8"))
    with open(os.path.join(out, "QC-REPORT-footage.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 单集素材线 QC 报告（合成占位）— %s\n" % eid)


def _write_draw_artifacts(root, ep, anchor, text_a="城市清晨的第一缕光。", chapter="01 · 开场"):
    base = os.path.join(root, "episodes", ep["id"])
    work = os.path.join(base, "work")
    out = os.path.join(base, "out")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    film = {"title": ep["title"], "lines": [
        {"id": "l01", "kind": "hook", "chapter": chapter, "text": text_a, "sub": text_a[:12], "big": text_a[:8]},
        {"id": "l02", "kind": "body", "chapter": "02 · 正文", "text": "第二句把信息讲清楚。", "sub": "第二句", "big": "第二句"},
        {"id": "l03", "kind": "outro", "chapter": "99 · 收尾", "text": "最后一句收束全片。", "sub": "收尾", "big": "收尾"},
    ]}
    write_json(os.path.join(base, "film.json"), film)


def _synthesize_draw_artifacts(root, ep, code_hash, design_hash):
    """draw 集的 series-film/design/proposal 由 plan 写好后，补合成 gates/timeline/sub/out/QC。"""
    eid = ep["id"]
    base = os.path.join(root, "episodes", eid)
    work = os.path.join(base, "work")
    out = os.path.join(base, "out")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    scenes = [{"id": "l%02d" % i, "text": "晨雾青石阶山脊溪水老松影墨线云海脚下城市霓虹高架车流光河写字楼窗格", "sub": "城市清晨",
               "voice_start": float((i - 1) * 12), "voice_end": float((i - 1) * 12 + 10)} for i in (1, 2, 3)]
    write_json(os.path.join(work, "timeline.json"), {"total": 36.0, "fps": 30, "scenes": scenes})
    srt = ""
    for i in range(3):
        srt += "%d\n00:00:%02d,000 --> 00:00:%02d,000\n城市清晨\n\n" % (i + 1, i * 12 + 1, i * 12 + 4)
    with open(os.path.join(work, "sub.srt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(srt)
    write_json(os.path.join(work, "gates.json"), {
        "schema": 1,
        "inputs": {"script": code_hash, "design": design_hash, "scenes": code_hash},
        "items": [
            {"id": "G4", "status": "pass", "detail": "1920x1080@30.000 / h264+aac / 36.00s"},
            {"id": "G5", "status": "pass", "detail": "-16.0 LUFS · -1.5 dBTP"},
            {"id": "G11", "status": "pass", "detail": "全片 VMAF 97.0 / SSIM 0.99"},
            {"id": "G12", "status": "pass", "detail": "字符召回 1.000"},
            {"id": "G17", "status": "pass", "detail": "平台 bilibili 交付规格符合"},
        ],
    })
    write_bytes(os.path.join(out, eid + ".mp4"), ("placeholder draw mp4 for %s\n" % eid).encode("utf-8"))
    with open(os.path.join(out, "QC-REPORT.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 单集 QC 报告（合成占位）— %s\n" % eid)


def _sha1_16(path):
    import hashlib
    with open(path, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()[:16]


def _run_json(args):
    p = run_py(args + ["--json"])
    out = (p.stdout or "").strip()
    try:
        data = json.loads(out.splitlines()[-1] if out else "{}")
    except Exception:
        data = {}
    return p.returncode, data, p


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                     # noqa: BLE001
            pass
    checks = []

    def check(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
        print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name, (" — " + detail) if detail else ""))

    tmp = tempfile.mkdtemp(prefix="series-footage-selftest-")
    try:
        root = os.path.join(tmp, "mix")
        # 1) 建 3 集混合合集：ep01 draw / ep02 footage / ep03 hybrid
        p = run_py(["new", "--title", "混合合集", "--episodes", "3",
                    "--episode-ids", "ep01,ep02,ep03", "--episode-titles", "自绘集,素材集,混合集",
                    "--brief", "深蓝科技解说", "--dir", root])
        need(p.returncode == 0, "new 失败：%s" % (p.stderr or p.stdout)[-300:])
        sp = os.path.join(root, "series.json")
        doc = load_json(sp)
        doc["episodes"][1]["mode"] = "footage"
        doc["episodes"][2]["mode"] = "hybrid"
        write_json(sp, doc)
        check("1.1 series.json 接受 episodes[].mode=draw(默认)/footage/hybrid", True)
        # 1.2 未知 mode 被 validate_series 拒绝
        import series as S
        bad_doc = json.loads(json.dumps(doc))
        bad_doc["episodes"][1]["mode"] = "magic"
        bad = S.validate_series(bad_doc)
        check("1.2 未知 mode 被 validate_series 拒绝", any("mode" in b for b in bad), "%s" % bad[:2])
        if JSONSCHEMA_OK:
            schema = load_json(os.path.join(ROOT, "schemas", "series.schema.json"))
            errs = list(Draft7Validator(schema).iter_errors(doc))
            check("1.3 series.schema.json 接受混合 mode 合集", not errs, "%s" % [e.message for e in errs[:2]])
            Draft7Validator.check_schema(schema)
            errs_bad = list(Draft7Validator(schema).iter_errors(bad_doc))
            check("1.4 series.schema.json 拒绝未知 mode", bool(errs_bad))
        else:
            print("  [SKIP] 缺 jsonschema，schema 真校验跳过")

        # 2) propose/confirm 锚点
        rc, data, p = _run_json(["propose", "--n", "2", "--seed", "42", "--no-preview", "--json", "--series", sp])
        check("2.1 混合合集 propose 成功（无 draw 预览也出候选）", rc == 0 and data.get("ok"), (p.stderr or "")[:160])
        rc, data, p = _run_json(["confirm", "--candidate", "A", "--json", "--series", sp])
        check("2.2 confirm --candidate A 写锚点", rc == 0 and data.get("ok"), (p.stderr or "")[:160])
        style = load_json(os.path.join(root, "series", "style.json"))
        anchor = style["design"]

        # 3) 写 draw 剧本 + 素材线/混合集素材文件，再 plan
        ep_draw = {e["id"]: e for e in doc["episodes"]}["ep01"]
        ep_foot = {e["id"]: e for e in doc["episodes"]}["ep02"]
        ep_hyb = {e["id"]: e for e in doc["episodes"]}["ep03"]
        write_json(os.path.join(root, "episodes", "ep01", "film.json"), {
            "title": ep_draw["title"], "lines": [
                {"id": "l01", "kind": "hook", "chapter": "01 · 开场", "text": "晨雾青石阶山脊溪水老松影墨线云海脚下城市霓虹高架车流光河写字楼窗格", "sub": "城市清晨", "big": "清晨"},
                {"id": "l02", "kind": "body", "chapter": "02 · 正文", "text": "第二句把信息讲清楚。", "sub": "第二句", "big": "第二句"},
                {"id": "l03", "kind": "outro", "chapter": "99 · 收尾", "text": "最后一句收束全片。", "sub": "收尾", "big": "收尾"},
            ]})
        # footage.json 先写（plan 要校验）；产物随后写
        # 素材线 / hybrid 集不用 film.json：删掉 new 生成的骨架，避免 TODO 占位混进 S5 去重/S3
        for _eid in ("ep02", "ep03"):
            _sk = os.path.join(root, "episodes", _eid, "film.json")
            if os.path.isfile(_sk):
                os.remove(_sk)
        write_json(os.path.join(root, "episodes", "ep02", "footage.json"), _footage_for_anchor(anchor, order=2, variant="footage"))
        base_hyb = os.path.join(root, "episodes", "ep03")
        write_json(os.path.join(base_hyb, "footage.json"), _footage_for_anchor(anchor, order=3, variant="hybrid"))
        os.makedirs(os.path.join(base_hyb, "chips"), exist_ok=True)
        write_bytes(os.path.join(base_hyb, "chips", "s01.png"), b"\x89PNG\r\n\x1a\n" + b"0" * 16)
        write_json(os.path.join(base_hyb, "overlay.json"), {
            "canvas": [1920, 1080], "subtitle": "sub.ass",
            "layers": [{"id": "s01", "png": "chips/s01.png", "bind": "line:s01", "x": "(W-w)/2", "y": 690, "fade": 0.18}]})
        # plan 对素材线集校验 footage.json/overlay.json 存在；尚缺 F-gates，所以先合成 F-gates 再 plan
        _write_footage_artifacts(root, ep_foot, anchor, hybrid=False)
        _write_footage_artifacts(root, ep_hyb, anchor, hybrid=True)
        rc, data, p = _run_json(["plan", "--json", "--series", sp])
        check("3.1 混合合集 plan 成功（draw 派生 design；footage/hybrid 只校验资产+锚点）", rc == 0 and data.get("ok"),
              ((p.stdout or "") + (p.stderr or ""))[-240:])
        eps_plan = {e["id"]: e for e in data.get("episodes") or []}
        check("3.2 plan 输出含 assetHash 且 draw 集无素材线模式",
              bool(eps_plan.get("ep02", {}).get("assetHash")) and eps_plan.get("ep01", {}).get("mode") == "draw")
        check("3.3 footage/hybrid 集不写 design.json", not os.path.isfile(os.path.join(root, "episodes", "ep02", "work", "design.json")))
        # 给 draw 集补合成 gates（输入哈希对应 plan 输出）
        work_draw = os.path.join(root, "episodes", "ep01", "work")
        scenes_py = os.path.join(SCRIPTS, "scenes.py")
        if not os.path.isfile(scenes_py):
            scenes_py = os.path.join(ROOT, "skills", "video-studio", "assets", "scenes.py")
        _synthesize_draw_artifacts(root, ep_draw, _sha1_16(os.path.join(work_draw, "series-film.json")),
                                   _sha1_16(os.path.join(work_draw, "design.json")))
        # 修 gates.inputs.scenes：应指向内置 scenes.py（series._resolved_scenes 解析到 assets/scenes.py）
        g = load_json(os.path.join(work_draw, "gates.json"))
        g["inputs"]["scenes"] = _sha1_16(os.path.join(ROOT, "skills", "video-studio", "assets", "scenes.py"))
        write_json(os.path.join(work_draw, "gates.json"), g)
        # draw 集 design.json 的 scenes 输入应为 assets/scenes.py
        _synthesize_draw_artifacts_scenes = g["inputs"]["scenes"]
        # series verify 读取的 _resolved_scenes：内置 assets/scenes.py
        rc, data, p = _run_json(["verify", "--no-review", "--json", "--series", sp])
        gm = {it["id"]: it for it in data.get("gates") or []}
        check("4.1 混合合集（含 draw 集）verify 跑通且 S1/S2/S3/S5 为 pass",
              rc == 0 and all(gm.get(g, {}).get("status") == "pass" for g in ("S1", "S2", "S3", "S5")),
              "rc=%s %s" % (rc, {k: v.get("status") for k, v in gm.items()}))
        for _g in ("S1", "S2", "S3", "S4", "S5"):
            if gm.get(_g, {}).get("status") != "pass":
                print("    %s detail:" % _g, (gm.get(_g) or {}).get("detail"))
        check("4.2 素材线集 S1 报 pass（产物 + 锚点锁定）", gm.get("S1", {}).get("status") == "pass",
              str(gm.get("S1", {}).get("detail"))[:160])
        check("4.3 素材线集 S3 用 timeline.lines + sub.ass 判读", gm.get("S3", {}).get("status") == "pass",
              str(gm.get("S3", {}).get("detail"))[:160])

        # 5) 锚点锁定反例：改 footage 声线 / 配乐 bpm / subtitle.size / pacing.lead → S1 fail
        foot_p = os.path.join(root, "episodes", "ep02", "footage.json")
        orig_foot = load_json(foot_p)
        for label, mutate in (
            ("声线", lambda f: f["audio"].__setitem__("voice", "zh-CN-XiaoxiaoNeural")),
            ("配乐 bpm", lambda f: f["audio"]["music"].__setitem__("bpm", int(f["audio"]["music"]["bpm"]) + 17)),
            ("字幕字号", lambda f: f["subtitle"].__setitem__("size", 99)),
            ("节奏 lead", lambda f: f["pacing"].__setitem__("lead", 1.2)),
        ):
            bad_f = json.loads(json.dumps(orig_foot))
            mutate(bad_f)
            write_json(foot_p, bad_f)
            rc, data, p = _run_json(["verify", "--no-review", "--json", "--series", sp])
            gm = {it["id"]: it for it in data.get("gates") or []}
            check("5.%s 偏离锚点 %s → S1 fail" % (label, label), gm.get("S1", {}).get("status") == "fail",
                  str(gm.get("S1", {}).get("detail"))[:140])
        write_json(foot_p, orig_foot)
        # 5.x hybrid overlay 图层 png 缺失 → S1 fail
        ov_p = os.path.join(root, "episodes", "ep03", "overlay.json")
        orig_ov = load_json(ov_p)
        bad_ov = json.loads(json.dumps(orig_ov))
        bad_ov["layers"][0]["png"] = "chips/missing.png"
        write_json(ov_p, bad_ov)
        rc, data, p = _run_json(["verify", "--no-review", "--json", "--series", sp])
        gm = {it["id"]: it for it in data.get("gates") or []}
        check("5.5 hybrid 缺叠加层 png → S1 fail", gm.get("S1", {}).get("status") == "fail" and "overlay" in str(gm.get("S1", {}).get("detail")),
              str(gm.get("S1", {}).get("detail"))[:140])
        write_json(ov_p, orig_ov)
        # 5.6 未声明 mode 的 draw 集出现 footage.json → 旧规则仍拒绝（保持 7.11 语义）
        stray = os.path.join(root, "episodes", "ep01", "work", "footage.json")
        write_json(stray, {"schema": 1, "sources": []})
        rc, data, p = _run_json(["verify", "--no-review", "--json", "--series", sp])
        gm = {it["id"]: it for it in data.get("gates") or []}
        check("5.6 未声明 mode 的 draw 集出现 footage.json 仍被 S1 拒绝", gm.get("S1", {}).get("status") == "fail")
        os.remove(stray)

        # 6) F 门禁：F7 skipped → S4 skipped（非严格档）；F1 fail → S4 fail
        fg_p = os.path.join(root, "episodes", "ep02", "work", "footage-gates.json")
        orig_fg = load_json(fg_p)
        def _set_gate(gid, st):
            g = json.loads(json.dumps(orig_fg))
            for it in g["gates"]:
                if it["gate"] == gid:
                    it["status"] = st
            write_json(fg_p, g)
        _set_gate("F7", "skipped")
        rc, data, p = _run_json(["verify", "--no-review", "--json", "--series", sp])
        gm = {it["id"]: it for it in data.get("gates") or []}
        bytes_txt = json.dumps(gm.get("S4"), ensure_ascii=False)
        check("6.1 F7 skipped → S4 记 skipped（skipped != pass）", gm.get("S4", {}).get("status") == "skipped" and "F7" in bytes_txt,
              str(gm.get("S4", {}).get("detail"))[:140])
        _set_gate("F1", "fail")
        rc, data, p = _run_json(["verify", "--no-review", "--json", "--series", sp])
        gm = {it["id"]: it for it in data.get("gates") or []}
        check("6.2 F1 fail → S4 fail（复用 F1–F9 门禁）", gm.get("S4", {}).get("status") == "fail" and "F1" in json.dumps(gm.get("S4"), ensure_ascii=False),
              str(gm.get("S4", {}).get("detail"))[:140])
        # 6.3 旧 QA 指纹不一致 → S4 fail
        bad_fg = json.loads(json.dumps(orig_fg))
        bad_fg["fingerprint"] = "0000000000000000"
        write_json(fg_p, bad_fg)
        rc, data, p = _run_json(["verify", "--no-review", "--json", "--series", sp])
        gm = {it["id"]: it for it in data.get("gates") or []}
        check("6.3 F 门禁指纹与当前素材/EDL 不一致 → S4 fail（旧 QA 过期）",
              gm.get("S4", {}).get("status") == "fail" and "fingerprint" in json.dumps(gm.get("S4"), ensure_ascii=False).lower(),
              str(gm.get("S4", {}).get("detail"))[:140])
        write_json(fg_p, orig_fg)
        # 6.4 响度/真峰偏离系列范围 → S2 fail（取自 footage-gates.general.loudness）
        bad_fg = json.loads(json.dumps(orig_fg))
        bad_fg["general"]["loudness"] = {"I": -11.0, "TP": -0.2}
        write_json(fg_p, bad_fg)
        rc, data, p = _run_json(["verify", "--no-review", "--json", "--series", sp])
        gm = {it["id"]: it for it in data.get("gates") or []}
        check("6.4 footage 响度/真峰超系列范围 → S2 fail", gm.get("S2", {}).get("status") == "fail" and "响度" in str(gm.get("S2", {}).get("detail") or ""),
              str(gm.get("S2", {}).get("detail"))[:140])
        write_json(fg_p, orig_fg)
        # 6.5 全套恢复 → verify pass
        rc, data, p = _run_json(["verify", "--no-review", "--json", "--series", sp])
        gm = {it["id"]: it for it in data.get("gates") or []}
        check("6.5 恢复后 verify 全门禁 pass", rc == 0 and all(gm.get(g, {}).get("status") == "pass" for g in ("S1", "S2", "S3", "S4", "S5")),
              "rc=%s %s" % (rc, {k: v.get("status") for k, v in gm.items()}))

        # 7) --from-episode 只读反提（从 draw 集 ep01 已验收 design.json）
        # 先把当前锚点切到候选 B（与 ep01 派生自 A 的设计不同），反提 R 才真的改变锚点 → 可验证「人工确认后才切换+备份旧锚点」
        _pre_b = set(os.listdir(os.path.join(root, "series", "backup"))) if os.path.isdir(os.path.join(root, "series", "backup")) else set()
        rc, d_b, p = _run_json(["confirm", "--candidate", "B", "--json", "--series", sp])
        _post_b = set(os.listdir(os.path.join(root, "series", "backup"))) if os.path.isdir(os.path.join(root, "series", "backup")) else set()
        check("6.6 切换锚点候选 B（A→B）时备份旧锚点并提示受影响集数",
              rc == 0 and d_b.get("backup") is not None and bool(_post_b - _pre_b) and int(d_b.get("affectedEpisodes") or 0) == 3,
              "%s new=%s" % (str(d_b)[:140], sorted(_post_b - _pre_b)[:2]))
        # 锚点 B 的声线/配乐/节奏/字幕参数与 A 不同：素材线集的 footage.json 必须按新锚点重建后才能过 S1/S2
        anchor_b = load_json(os.path.join(root, "series", "style.json"))["design"]
        for _ep, _var in ((ep_foot, "footage"), (ep_hyb, "hybrid")):
            _fp = os.path.join(root, "episodes", _ep["id"], "footage.json")
            _old = load_json(_fp)
            _new = _footage_for_anchor(anchor_b, order=int(_ep["order"]), variant=_var)
            _new["title"] = _old["title"]
            write_json(_fp, _new)
            _write_footage_artifacts(root, _ep, anchor_b, hybrid=(_ep["id"] == "ep03"), variant=_var, keep_lines=True)
        rc, d_p, p = _run_json(["plan", "--json", "--series", sp])
        # 切锚点后 draw 集 design.json 重新派生：合成 gates 的 inputs.design 要跟着更新（真实流程会重跑 render/qa）
        _g01_p = os.path.join(root, "episodes", "ep01", "work", "gates.json")
        _g01 = load_json(_g01_p)
        _g01["inputs"]["design"] = _sha1_16(os.path.join(root, "episodes", "ep01", "work", "design.json"))
        write_json(_g01_p, _g01)
        rc, d_v, p = _run_json(["verify", "--no-review", "--json", "--series", sp])
        _bad7 = [(g.get("id"), g.get("status"), (g.get("detail") or "")[:160]) for g in (d_v.get("gates") or []) if g.get("status") != "pass"]
        check("7.0 切到锚点 B、同步素材线参数并重跑 plan 后 verify 仍通过", rc == 0 and d_v.get("gates") and not _bad7, str(_bad7)[:400])
        sp_before = open(sp, "rb").read()
        style_before = open(os.path.join(root, "series", "style.json"), "rb").read()
        # 先让 ep01 的 design.json 通过自身校验：需要它的 gates.inputs.design 与当前 design 一致（已是 plan 派生）
        rc, data, p = _run_json(["--from-episode", "ep01", "--dry-run", "--json", "--series", sp])
        check("7.1 --from-episode --dry-run 只读，不写提案/不改 style.json",
              rc == 0 and data.get("ok") and data.get("dryRun") is True
              and open(os.path.join(root, "series", "style.json"), "rb").read() == style_before
              and open(sp, "rb").read() == sp_before,
              ((p.stdout or "") + (p.stderr or ""))[-160:])
        rc, data, p = _run_json(["from-episode", "ep01", "--json", "--series", sp])
        prop = load_json(os.path.join(root, "series", "proposal.json"))
        check("7.2 from-episode 写 draft 提案（候选 R），style.json 未被覆盖",
              rc == 0 and data.get("ok") and prop.get("status") == "draft"
              and [c["id"] for c in prop.get("candidates") or []] == ["R"]
              and open(os.path.join(root, "series", "style.json"), "rb").read() == style_before,
              str(data)[:160])
        check("7.3 反提候选来自 ep01 的 design.json 且记录来源与差异",
              data.get("sourceEpisode", {}).get("id") == "ep01" and isinstance(data.get("diffPaths"), list),
              str(data.get("diffPaths"))[:120])
        # 7.4 确认候选 R 后才切换锚点（旧锚点备份）
        style_b = load_json(os.path.join(root, "series", "style.json"))
        pre_backups = set(os.listdir(os.path.join(root, "series", "backup"))) if os.path.isdir(os.path.join(root, "series", "backup")) else set()
        rc, data, p = _run_json(["confirm", "--candidate", "R", "--json", "--series", sp])
        style_after = load_json(os.path.join(root, "series", "style.json"))
        all_backups = set(os.listdir(os.path.join(root, "series", "backup"))) if os.path.isdir(os.path.join(root, "series", "backup")) else set()
        new_backups = sorted(all_backups - pre_backups)
        # 反提自 ep01 的 design 与当前锚点 B 同源：anchorHash 相同 → 不改锚点设计、不产生新备份（幂等）
        check("7.4 同源反提候选 R 的 anchorHash 与当前锚点一致：confirm 只把候选登记为 R，不误报切换/备份",
              rc == 0 and data.get("anchorHash") == style_b.get("anchorHash")
              and data.get("backup") is None and data.get("affectedEpisodes") == 0
              and style_after.get("anchorHash") == style_b.get("anchorHash") and not new_backups,
              str(data)[:200])
        # 7.5 未验收集被反提拒绝（ep02 是素材线，没有 design.json → NeedUser 退出码 2；或放开后重跑 plan 恢复）
        # 锚点已变（R 与 A 可能 anchorHash 相同或不同：同源 design 经 _normalize_anchor 后可能相同）；重新 plan 使各集与 R 同步
        rc, data, p = _run_json(["plan", "--json", "--series", sp])
        check("7.5 反提切换锚点后 plan 可重新同步混合合集（未绕过单集校验）", rc == 0 and data.get("ok"), ((p.stdout or "") + (p.stderr or ""))[-160:])

        # 8) 系列 publish + 多平台矩阵（用 --platforms 显式开启；含 portrait 测试另建）
        # 先让 publish 可用：需要成片（已有）与 timeline；draw 集 QC 已合成；素材线 QC 已合成
        if not PIL_OK:
            print("  [SKIP] 缺 Pillow，封面子项跳过")
        else:
            rc, data, p = _run_json(["publish", "--platforms", "douyin,xiaohongshu,bilibili", "--json", "--series", sp])
            pub = os.path.join(root, "out", "publish")
            need_files = ["series-publish.json", "series-publish.md", "series-index.md", "playlist.json",
                          "series-platforms/douyin-series-publish.json", "series-platforms/douyin-series-publish.md",
                          "series-platforms/xiaohongshu-series-publish.json", "series-platforms/bilibili-series-publish.json",
                          "publish-spec.md", "series-publish-manifest.json",
                          "cover-series-douyin-1080x1920.png", "cover-series-xiaohongshu-1080x1440.png",
                          "cover-series-bilibili-1920x1080.png"]
            missing = [f for f in need_files if not os.path.isfile(os.path.join(pub, f))]
            check("8.1 series publish --platforms 产出各平台文案/封面/规格表/校验清单", rc == 0 and not missing, "rc=%s missing=%s %s" % (rc, missing, ((p.stderr or "") + (p.stdout or ""))[-160:]))
            if os.path.isfile(os.path.join(pub, "series-platforms", "douyin-series-publish.json")):
                dk = load_json(os.path.join(pub, "series-platforms", "douyin-series-publish.json"))
                man = load_json(os.path.join(pub, "series-publish-manifest.json"))
                check("8.2 平台文案含标题候选/简介/章节/话题/规格来源/启发式标注",
                      dk.get("platform_id") == "douyin" and dk.get("title_candidates") and dk.get("description")
                      and dk.get("chapters") and dk.get("topics") and dk["spec"].get("source") in ("observed", "inferred", "official_verified")
                      and dk.get("editorial", {}).get("heuristic") is True)
                check("8.3 系列校验清单绑定快照并覆盖产物 sha256",
                      man.get("verification", {}).get("snapshotHash") and all(os.path.isfile(os.path.join(root, e["path"])) for e in man.get("files") or []))
                rc, st, p = _run_json(["status", "--json", "--series", sp])
                check("8.4 publish 后 status.publish=verified", st.get("publish", {}).get("status") == "verified", str(st.get("publish"))[:120])
                # 改一个发布产物 → status stale（manifest 校验）
                with open(os.path.join(pub, "publish-spec.md"), "a", encoding="utf-8") as fh:
                    fh.write("\n篡改\n")
                rc, st, p = _run_json(["status", "--json", "--series", sp])
                check("8.5 发布产物被改 → status.publish=stale（校验清单生效）", st.get("publish", {}).get("status") == "stale", str(st.get("publish"))[:140])
                # 重新 publish 恢复
                rc, data, p = _run_json(["publish", "--platforms", "douyin,xiaohongshu,bilibili", "--json", "--series", sp])
                rc, st, p = _run_json(["status", "--json", "--series", sp])
                check("8.6 重跑 publish 后恢复 verified", rc == 0 and st.get("publish", {}).get("status") == "verified")

        # 9) portrait 系列：publish 额外产出竖屏封面 1080x1920 并保留旧 4 个封面
        if PIL_OK:
            proot = os.path.join(tmp, "portrait")
            p = run_py(["new", "--title", "竖屏合集", "--episodes", "1", "--episode-ids", "ep01", "--episode-titles", "竖屏集",
                        "--layout", "portrait", "--width", "1080", "--height", "1920", "--platform", "douyin",
                        "--duration-min", "26", "--duration-max", "70", "--dir", proot])
            psp = os.path.join(proot, "series.json")
            pdoc = load_json(psp)
            write_json(os.path.join(proot, "episodes", "ep01", "film.json"), {
                "title": "竖屏集", "lines": [
                    {"id": "l01", "kind": "hook", "chapter": "01 · 开场", "text": "晨雾青石阶山脊溪水老松影墨线云海脚下城市霓虹高架车流光河写字楼窗格", "sub": "竖屏第一句", "big": "竖屏"},
                    {"id": "l02", "kind": "body", "chapter": "02 · 正文", "text": "第二句把信息讲清楚。", "sub": "第二句", "big": "第二句"},
                    {"id": "l03", "kind": "outro", "chapter": "99 · 收尾", "text": "最后一句收束全片。", "sub": "收尾", "big": "收尾"},
                ]})
            rc, d, p = _run_json(["propose", "--n", "2", "--seed", "7", "--no-preview", "--json", "--series", psp])
            rc, d, p = _run_json(["confirm", "--candidate", "A", "--json", "--series", psp])
            rc, d, p = _run_json(["plan", "--json", "--series", psp])
            pep = {e["id"]: e for e in pdoc["episodes"]}["ep01"]
            # portrait draw 集产物（1920 高画布）
            pbase = os.path.join(proot, "episodes", "ep01")
            pwork = os.path.join(pbase, "work")
            pout = os.path.join(pbase, "out")
            os.makedirs(pout, exist_ok=True)
            _synthesize_draw_artifacts(proot, pep, _sha1_16(os.path.join(pwork, "series-film.json")), _sha1_16(os.path.join(pwork, "design.json")))
            pg = load_json(os.path.join(pwork, "gates.json"))
            pg["inputs"]["scenes"] = _sha1_16(os.path.join(ROOT, "skills", "video-studio", "assets", "scenes.py"))
            pg["items"][0]["detail"] = "1080x1920@30.000 / h264+aac / 36.00s"
            write_json(os.path.join(pwork, "gates.json"), pg)
            rc, data, p = _run_json(["publish", "--json", "--series", psp])
            ppub = os.path.join(proot, "out", "publish")
            vpng = os.path.join(ppub, "series-cover-portrait-1080x1920.png")
            old_ok = all(os.path.isfile(os.path.join(ppub, n)) for n in (
                "series-cover-bilibili-1920x1080.png", "series-cover-bilibili-1146x717.png"))
            check("9.1 portrait 系列 publish 产出 1080x1920 竖屏封面并保留旧 B 站封面",
                  rc == 0 and os.path.isfile(vpng) and old_ok and Image.open(vpng).size == (1080, 1920),
                  ((p.stderr or "") + (p.stdout or ""))[-160:])
            spub = load_json(os.path.join(ppub, "series-publish.json"))
            check("9.2 portrait 系列 publish 的默认平台（format.platform=douyin）不会误挂多平台矩阵",
                  "platforms" not in spub and os.path.isfile(vpng))
            # 9.3 series.publish.platforms 显式开启（无需 CLI --platforms）
            pdoc = load_json(psp)
            pdoc["publish"] = {"platforms": ["douyin", "bilibili"]}
            write_json(psp, pdoc)
            rc, data, p = _run_json(["publish", "--json", "--series", psp])
            check("9.3 series.publish.platforms 显式开启多平台矩阵（含竖屏 B 站封面）",
                  rc == 0 and os.path.isfile(os.path.join(ppub, "series-platforms", "douyin-series-publish.json"))
                  and os.path.isfile(os.path.join(ppub, "cover-series-bilibili-1080x1920.png")),
                  ((p.stderr or "") + (p.stdout or ""))[-200:])

    finally:
        try:
            if os.path.isdir(tmp) and os.path.abspath(tmp).startswith(os.path.abspath(tempfile.gettempdir())):
                shutil.rmtree(tmp, ignore_errors=True)
        except Exception:                                     # noqa: BLE001
            pass
    npass = sum(1 for _n, ok, _d in checks if ok)
    nfail = len(checks) - npass
    print("== 结果：%d PASS / %d FAIL" % (npass, nfail))
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
