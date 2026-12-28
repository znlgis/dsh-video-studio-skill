# -*- coding: utf-8 -*-
"""series_selftest.py — 视频合集（系列）生产线 series.py 的端到端自测。

覆盖：new / propose / confirm / plan / render（增量复用）/ verify（S1–S5、评审包）/
publish / add / remove / reorder / status / report / next，以及 schema 与常量对齐。

特点：
  * 纯标准库优先；Pillow（预览/封面/评审帧）与 jsonschema（契约校验）可选，缺了只记 SKIP；
  * 不依赖 ffmpeg、不依赖网络；所有产物写在 tempfile 临时目录，结束自动清理，不污染仓库 work/out；
  * 合成证据（timeline/sub.srt/gates.json/out 占位/QC-REPORT.md）用于在不真正出片的情况下验证 S1–S5；
  * 默认用子进程调用 series.py，避免 layoutkit 导入期绑定（横屏/竖屏）影响本进程；
  * 用法：python tools/series_selftest.py      # 0=无 FAIL；1=有 FAIL（SKIP 不算失败）

输出每项 PASS/FAIL/SKIP 摘要；末尾打印用例数与失败明细。
"""
from __future__ import annotations

import ast
import colorsys
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
ASSETS = os.path.join(ROOT, "skills", "video-studio", "assets")
SERIES_PY = os.path.join(SCRIPTS, "series.py")
SCHEMAS = os.path.join(ROOT, "schemas")
SCENES_PY = os.path.join(ASSETS, "scenes.py")
README = os.path.join(ROOT, "README.md")
TICK3 = chr(96) * 3


def _setup_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


try:
    from PIL import Image  # noqa: PLC0415
    PIL_OK = True
except Exception:  # noqa: BLE001
    Image = None
    PIL_OK = False

try:
    from jsonschema import Draft7Validator  # noqa: PLC0415
    JSONSCHEMA_OK = True
except Exception:  # noqa: BLE001
    Draft7Validator = None
    JSONSCHEMA_OK = False

# 字体探测：预览/封面要真画中文字；Ubuntu repo job 需装 fonts-noto-cjk（CI 已装）。
# 缺字体时只对依赖字体的子用例显式 SKIP，不把环境缺失当成通过，也不让整套自测失败。
FONT_OK = False
if PIL_OK:
    try:
        import os as _os  # noqa: PLC0415
        _os.environ.setdefault("VIDEO_STUDIO_LAYOUT", "landscape")
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import filmkit as _FK  # noqa: PLC0415
        _FK.font(24, "bold", "sans")
        FONT_OK = True
    except Exception:  # noqa: BLE001
        FONT_OK = False


class CaseFailed(Exception):
    pass


class Runner:
    def __init__(self):
        self.results = []
        self.t0 = time.time()

    def case(self, tag, title):
        return _Case(self, tag, title)

    def record(self, tag, title, status, detail=""):
        self.results.append({"tag": tag, "title": title, "status": status, "detail": detail})
        line = "[%s] %s %s" % (status, tag, title)
        if detail:
            line += " — " + str(detail)
        print(line, flush=True)

    def summary(self):
        counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}
        for r in self.results:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        total = len(self.results)
        took = time.time() - self.t0
        print("")
        print("=" * 72)
        print("摘要：PASS %d / FAIL %d / SKIP %d（共 %d 项用例，耗时 %.1fs）"
              % (counts["PASS"], counts["FAIL"], counts["SKIP"], total, took))
        for st in ("FAIL", "SKIP"):
            rows = [r for r in self.results if r["status"] == st]
            if rows:
                print("%s 列表：" % st)
                for r in rows:
                    print("  - %s %s%s" % (r["tag"], r["title"], ("：" + str(r["detail"])) if r["detail"] else ""))
        print("=" * 72)
        return 1 if counts["FAIL"] else 0


class _Case:
    def __init__(self, runner, tag, title):
        self.runner = runner
        self.tag = tag
        self.title = title
        self.status = "PASS"
        self.detail = ""

    def __enter__(self):
        return self

    def skip(self, why):
        self.status = "SKIP"
        self.detail = why

    def note(self, detail):
        self.detail = detail

    def __exit__(self, exc_type, exc, tb):
        if exc is not None:
            if self.status == "PASS":
                self.status = "FAIL"
                msg = str(exc) or exc_type.__name__
                self.detail = msg.replace("\n", " ")[:600]
        self.runner.record(self.tag, self.title, self.status, self.detail)
        return True  # 吸收异常，继续后续用例


def need(cond, msg):
    if not cond:
        raise CaseFailed(msg)


def _env(extra=None):
    e = dict(os.environ)
    e["PYTHONIOENCODING"] = "utf-8"
    e["PYTHONUTF8"] = "1"
    e["PYTHONDONTWRITEBYTECODE"] = "1"
    e.pop("VIDEO_STUDIO_LAYOUT", None)
    if extra:
        e.update(extra)
    return e


def run_cli(args, timeout=180, env_extra=None):
    p = subprocess.run([sys.executable, SERIES_PY] + list(args),
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=ROOT, env=_env(env_extra), timeout=timeout)
    return p


def run_py(code, timeout=120):
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=ROOT, env=_env(), timeout=timeout)
    return p


def parse_json_out(text):
    s = (text or "").strip()
    if not s:
        raise CaseFailed("输出为空，无法解析 JSON")
    try:
        return json.loads(s)
    except Exception:  # noqa: BLE001
        pass
    for line in reversed(s.splitlines()):
        ln = line.strip()
        if ln.startswith("{"):
            try:
                return json.loads(ln)
            except Exception:  # noqa: BLE001
                continue
    raise CaseFailed("输出里找不到 JSON：%s" % s[:200].replace("\n", " "))


def run_json(args, timeout=180):
    p = run_cli(args, timeout=timeout)
    try:
        data = parse_json_out(p.stdout)
    except Exception as e:  # noqa: BLE001
        raise CaseFailed("命令 %s 输出无法解析 JSON（rc=%s）：%s；stderr=%s"
                         % (" ".join(args[:3]), p.returncode, e, (p.stderr or "")[:200])) from e
    return p.returncode, data, p


def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def write_bytes(path, data):
    with open(path, "wb") as fh:
        fh.write(data)


def sha1_16(path):
    return hashlib.sha1(read_bytes(path)).hexdigest()[:16]


def snapshot(root, with_mtime=False):
    out = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            p = os.path.join(base, name)
            rel = os.path.relpath(p, root).replace("\\", "/")
            try:
                h = hashlib.sha1(read_bytes(p)).hexdigest()
                if with_mtime:
                    out[rel] = (h, os.stat(p).st_mtime_ns)
                else:
                    out[rel] = h
            except OSError:
                out[rel] = "unreadable"
    return out


def write_film(path, title, texts):
    kinds = ["hook", "body", "outro"] if len(texts) == 3 else (["hook"] + ["body"] * (len(texts) - 2) + ["outro"])
    lines = []
    for i, t in enumerate(texts):
        lines.append({"id": "l%02d" % (i + 1), "kind": kinds[i], "text": t, "sub": t[:12]})
    write_json(path, {"title": title, "lines": lines})


REAL_TEXTS = {
    "ep01": ["晨雾刚散，青石阶沿山脊一路向上延伸。",
             "老松树的影子落在溪水边，像一条安静的墨线。",
             "沿着石阶继续走，云海会从脚下慢慢漫过来。"],
    "ep02": ["退潮之后，礁石间留下了一整片亮晶晶的水洼。",
             "海风带着咸味掠过堤岸，远处渔船正缓缓归港。",
             "等夕阳沉到海平面，整片沙滩都会变成金色。"],
    "ep03": ["霓虹亮起时，高架桥下的车流汇成一条光河。",
             "写字楼的窗格一格一格亮起来，像夜空里的星座。",
             "夜深以后，便利店门口那盏灯还温柔地亮着。"],
}
TITLES = {"ep01": "山间清晨", "ep02": "海岸潮汐", "ep03": "城市夜色"}
EIDS3 = ["ep01", "ep02", "ep03"]
TMP_LINE_A = "晨雾青石阶山脊溪水老松影墨线云海脚下城市霓虹高架车流光河写字楼窗格夜空星座"
TMP_LINE_B = "海风潮汐礁石沙滩夕阳渔船归港堤岸浪花贝壳灯塔月光星轨云层山峦石径松涛竹林"


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _to_rgb(v):
    if isinstance(v, str):
        s = v.lstrip("#")
        if len(s) == 3:
            s = "".join(c * 2 for c in s)
        return [int(s[i:i + 2], 16) for i in (0, 2, 4)]
    return list(v)


def rotate_hue(v, delta_deg):
    r, g, b = [x / 255.0 for x in _to_rgb(v)]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    h2 = (h + delta_deg / 360.0) % 1.0
    r2, g2, b2 = colorsys.hls_to_rgb(h2, l, s)
    return [int(round(x * 255)) for x in (r2, g2, b2)]


def flip_lightness(v):
    r, g, b = [x / 255.0 for x in _to_rgb(v)]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    l2 = 0.85 if l < 0.5 else 0.1
    r2, g2, b2 = colorsys.hls_to_rgb(h, l2, s)
    return [int(round(x * 255)) for x in (r2, g2, b2)]


# ============================================================================
# schema / 常量辅助
# ============================================================================

def load_series_schema():
    return load_json(os.path.join(SCHEMAS, "series.schema.json"))


def load_style_schema():
    return load_json(os.path.join(SCHEMAS, "series-style.schema.json"))


def schema_errors(validator, doc):
    return ["%s: %s" % ("/".join(str(x) for x in e.absolute_path) or "$", e.message)
            for e in validator.iter_errors(doc)]


def series_constants_and_validate(series_doc, mutated_docs):
    """在子进程里 import series（不触发 layoutkit），取常量并跑 validate_series。"""
    code = (
        "import json, sys\n"
        "sys.path.insert(0, %r)\n"
        "import series\n"
        "docs = json.loads(sys.stdin.read())\n"
        "out = {\n"
        " 'TOP_KEYS': list(series.TOP_KEYS), 'FORMAT_KEYS': list(series.FORMAT_KEYS),\n"
        " 'VIDEO_KEYS': list(series.VIDEO_KEYS), 'EP_KEYS': list(series.EP_KEYS),\n"
        " 'TEMPLATE_INTRO_KEYS': list(series.TEMPLATE_INTRO_KEYS),\n"
        " 'TEMPLATE_OUTRO_KEYS': list(series.TEMPLATE_OUTRO_KEYS),\n"
        " 'PUBLISH_KEYS': list(series.PUBLISH_KEYS), 'LEVELS': list(series.LEVELS),\n"
        " 'qa_keys': list(series._default_qa(45.0, 'landscape').keys()),\n"
        " 'templates_default': series._default_templates(),\n"
        " 'validate': {k: series.validate_series(v) for k, v in docs.items()},\n"
        "}\n"
        "print(json.dumps(out, ensure_ascii=False))\n"
    ) % SCRIPTS
    p = subprocess.run([sys.executable, "-c", code], input=json.dumps(mutated_docs, ensure_ascii=False),
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=ROOT, env=_env(), timeout=120)
    need(p.returncode == 0, "import series 子进程失败：%s" % (p.stderr or p.stdout)[-400:])
    return parse_json_out(p.stdout)


# ============================================================================
# 合成证据
# ============================================================================

def build_evidence(root, series_doc):
    eps = sorted(series_doc["episodes"], key=lambda e: int(e["order"]))
    for idx, ep in enumerate(eps):
        eid = ep["id"]
        base = os.path.join(root, "episodes", eid)
        work = os.path.join(base, "work")
        out = os.path.join(base, "out")
        os.makedirs(work, exist_ok=True)
        os.makedirs(out, exist_ok=True)
        scenes = []
        for i in range(3):
            txt = TMP_LINE_A if idx % 2 == 0 else TMP_LINE_B
            scenes.append({"id": "s%d" % (i + 1), "text": txt, "sub": txt[:12],
                           "voice_start": float(i * 12), "voice_end": float(i * 12 + 10)})
        write_json(os.path.join(work, "timeline.json"),
                   {"total": 36.0, "fps": int(series_doc["format"]["video"]["fps"]), "scenes": scenes})
        srt = ""
        for i in range(3):
            start = i * 12 + 1
            end = start + 3
            srt += "%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n" % (i + 1, start, end, TMP_LINE_B[:12])
        with open(os.path.join(work, "sub.srt"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(srt)
        write_json(os.path.join(work, "gates.json"), {
            "schema": 1,
            "inputs": {"script": sha1_16(os.path.join(work, "series-film.json")),
                       "design": sha1_16(os.path.join(work, "design.json")),
                       "scenes": sha1_16(SCENES_PY)},
            "items": [
                {"id": "G4", "status": "pass",
                 "detail": "1920x1080@30.000 / h264+aac / 36.00s"},
                {"id": "G5", "status": "pass", "detail": "-16.0 LUFS · -1.5 dBTP"},
                {"id": "G11", "status": "pass", "detail": "全片 VMAF 97.0 / SSIM 0.99"},
                {"id": "G12", "status": "pass", "detail": "字符召回 1.000"},
                {"id": "G17", "status": "pass", "detail": "平台 bilibili 交付规格符合"},
            ],
        })
        write_bytes(os.path.join(out, eid + ".mp4"), ("placeholder mp4 for %s\n" % eid).encode("utf-8"))
        with open(os.path.join(out, "QC-REPORT.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("# 单集 QC 报告（合成占位）— %s\n" % eid)


def refresh_inputs(root, series_doc):
    """只刷新各集 gates.inputs（script/design/scenes 的 sha1 前 16 位）。"""
    for ep in series_doc["episodes"]:
        eid = ep["id"]
        work = os.path.join(root, "episodes", eid, "work")
        gp = os.path.join(work, "gates.json")
        g = load_json(gp)
        g["inputs"] = {"script": sha1_16(os.path.join(work, "series-film.json")),
                       "design": sha1_16(os.path.join(work, "design.json")),
                       "scenes": sha1_16(SCENES_PY)}
        write_json(gp, g)


def episodes_map(verify_json):
    return {g["id"]: g for g in verify_json.get("gates") or []}


# ============================================================================
# 主流程
# ============================================================================

def main():
    _setup_stdio()
    R = Runner()
    tmp = tempfile.mkdtemp(prefix="series-selftest-")
    main_dir = os.path.join(tmp, "main")
    strict_dir = os.path.join(tmp, "strict")
    loose_dir = os.path.join(tmp, "loose")
    ops_dir = os.path.join(tmp, "ops")
    force_dir = os.path.join(tmp, "force")
    saved = {}
    try:
        # ------------------------------------------------------------ 1 new
        with R.case("1.1", "new 生成 series.json / series 目录 / episodes/<id>/film.json 骨架") as c:
            p = run_cli(["new", "--title", "山河三章", "--episodes", "3",
                         "--episode-titles", "山间清晨,海岸潮汐,城市夜色",
                         "--brief", "深蓝配色的科技解说", "--dir", main_dir])
            need(p.returncode == 0, "new 失败 rc=%s stderr=%s" % (p.returncode, (p.stderr or "")[:300]))
            sp = os.path.join(main_dir, "series.json")
            need(os.path.isfile(sp), "没有生成 series.json")
            need(os.path.isdir(os.path.join(main_dir, "series")), "没有创建 series/ 目录")
            doc = load_json(sp)
            need(doc.get("schema") == 1 and doc.get("level") == "balanced", "series.json 基本字段不符")
            need(doc["format"]["layout"] == "landscape" and doc["format"]["video"] == {"width": 1920, "height": 1080, "fps": 30},
                 "默认画幅/帧率不符")
            need(doc["format"].get("platform") == "bilibili", "默认 platform 应为 bilibili")
            need(doc["qa"] == {"duration_min": 27.0, "duration_max": 67.5}, "默认 qa 范围不符：%r" % (doc.get("qa"),))
            need([e["id"] for e in doc["episodes"]] == EIDS3, "默认集 id 应为 ep01..ep03")
            need([e["order"] for e in doc["episodes"]] == [1, 2, 3], "默认 order 应连续 1..3")
            for eid in EIDS3:
                fp = os.path.join(main_dir, "episodes", eid, "film.json")
                need(os.path.isfile(fp), "缺 %s/film.json 骨架" % eid)
                film = load_json(fp)
                need("lines" in film and any("TODO" in str(l.get("text")) for l in film["lines"]), "%s 骨架不是 TODO 占位" % eid)
                for bad in ("voice", "design", "music", "video", "platform"):
                    need(bad not in film, "%s 骨架不应含 %s" % (eid, bad))
            saved["series_new"] = doc
            saved["series_path"] = sp
            c.note("id=%s 3 集 默认 27.0~67.5s" % doc["id"])

        with R.case("1.2", "new 重复执行不加 --force 被拒，且不改 series.json") as c:
            sp = saved["series_path"]
            before = read_bytes(sp)
            p = run_cli(["new", "--title", "重复", "--episodes", "1", "--dir", main_dir])
            need(p.returncode == 2, "重复 new 应退出 2，实际 %s" % p.returncode)
            need("已存在" in (p.stderr or "") and "--force" in (p.stderr or ""), "报错未说明已存在/--force：%s" % (p.stderr or "")[:200])
            need(read_bytes(sp) == before, "被拒的 new 改动了 series.json")

        with R.case("1.3", "new 参数越界（fps / 画幅 / level / duration）被拒") as c:
            cases = [
                (["--fps", "45"], "fps=45"),
                (["--width", "1600", "--height", "900"], "1600x900"),
                (["--level", "turbo"], "level=turbo"),
                (["--episode-seconds", "1"], "episode_seconds=1"),
                (["--duration-min", "100", "--duration-max", "50"], "duration-min>max"),
            ]
            for k, (extra, label) in enumerate(cases):
                d = os.path.join(tmp, "bad_%d" % k)
                p = run_cli(["new", "--title", "越界", "--episodes", "1", "--dir", d] + extra)
                need(p.returncode != 0, "%s 应被拒，实际 rc=0" % label)
                need(not os.path.isfile(os.path.join(d, "series.json")), "%s 被拒后仍写了 series.json" % label)
            c.note("%d 组越界参数均被拒且未落盘" % len(cases))

        with R.case("1.4", "series.schema.json：draft-07 合法、$schema http、new 产物通过 schema 与 validate_series") as c:
            sp = saved["series_path"]
            doc = load_json(sp)
            if JSONSCHEMA_OK:
                schema = load_series_schema()
                need(str(schema.get("$schema", "")).startswith("http"), "series.schema.json $schema 不是 http 开头")
                Draft7Validator.check_schema(schema)
                errs = schema_errors(Draft7Validator(schema), doc)
                need(not errs, "new 产物未过 schema：%s" % "；".join(errs[:5]))
            else:
                c.note("缺 jsonschema，schema 真校验 SKIP")
            consts = series_constants_and_validate(doc, {"new": doc})
            need(consts["validate"]["new"] == [], "validate_series 拒绝 new 产物：%s" % consts["validate"]["new"])

        with R.case("1.5", "new --force 覆盖前备份旧清单到 series/backup/（缺陷回归）") as c:
            p = run_cli(["new", "--title", "旧合集", "--episodes", "1", "--dir", force_dir])
            need(p.returncode == 0, "首次 new 失败：%s" % (p.stderr or "")[:200])
            old_sp = os.path.join(force_dir, "series.json")
            old_bytes = read_bytes(old_sp)
            p = run_cli(["new", "--title", "新合集", "--episodes", "1", "--dir", force_dir, "--force"])
            need(p.returncode == 0, "new --force 应成功，实际 rc=%s stderr=%s" % (p.returncode, (p.stderr or "")[:300]))
            new_doc = load_json(old_sp)
            need(new_doc["title"] == "新合集", "--force 未覆盖 series.json")
            bdir = os.path.join(force_dir, "series", "backup")
            need(os.path.isdir(bdir), "未创建 series/backup/")
            backups = [n for n in os.listdir(bdir) if n.startswith("series.new-") and n.endswith(".json")]
            need(backups, "series/backup/ 下没有 series.new-*.json 备份")
            bp = os.path.join(bdir, sorted(backups)[-1])
            need(read_bytes(bp) == old_bytes, "备份内容与旧 series.json 不一致")
            c.note("备份：%s" % os.path.relpath(bp, force_dir))

        # ------------------------------------------------------------ 2 propose / confirm
        sp = saved["series_path"]
        anchor_a_hash = None
        with R.case("2.1", "propose --no-preview 生成 A/B 候选（anchorHash 不同）") as c:
            rc, data, p = run_json(["propose", "--n", "2", "--seed", "42", "--no-preview", "--json", "--series", sp])
            need(rc == 0 and data.get("ok"), "propose 失败：%s" % (p.stderr or "")[:300])
            need(data.get("rev") == 1, "首次提案 rev 应为 1")
            cs = data.get("candidates") or []
            need([x["id"] for x in cs] == ["A", "B"], "候选应为 A/B，实际 %r" % ([x["id"] for x in cs],))
            need(cs[0]["anchorHash"] != cs[1]["anchorHash"], "A/B anchorHash 不应相同")
            need(all(len(x["anchorHash"]) == 16 for x in cs), "anchorHash 应为 16 位")
            for rel in ("series/proposal.json", "series/proposals/rev1/proposal.json"):
                need(os.path.isfile(os.path.join(main_dir, rel)), "缺 %s" % rel)
            prop = load_json(os.path.join(main_dir, "series", "proposal.json"))
            need(prop.get("status") == "draft" and prop.get("chosen") is None, "初始提案应为 draft")
            saved["np_hashes"] = [(x["id"], x["anchorHash"]) for x in cs]
            anchor_a_hash = cs[0]["anchorHash"]
            c.note("A=%s B=%s" % (cs[0]["anchorHash"], cs[1]["anchorHash"]))

        with R.case("2.2", "--seed 可复现：同 seed 再提案 anchorHash 完全一致") as c:
            rc, data, p = run_json(["propose", "--n", "2", "--seed", "42", "--no-preview", "--json", "--series", sp])
            need(rc == 0 and data.get("rev") == 2, "第二次提案 rev 应为 2")
            got = [(x["id"], x["anchorHash"]) for x in data.get("candidates") or []]
            need(got == saved["np_hashes"], "同 seed 候选不一致：%r vs %r" % (got, saved["np_hashes"]))
            c.note("rev1/rev2 的 A/B anchorHash 一致")

        with R.case("2.3", "propose 真实预览（--n 2 --frames 1 --preview-episodes 1）生成多集联系表与对比图") as c:
            if not PIL_OK:
                c.skip("缺 Pillow，无法做真实预览（--no-preview 已覆盖）")
            elif not FONT_OK:
                c.skip("缺中文字体（预览要真画中文），本子项 SKIP；Linux CI repo job 已装 fonts-noto-cjk 会真跑")
            else:
                rc, data, p = run_json(["propose", "--n", "2", "--frames", "1", "--preview-episodes", "1",
                                        "--seed", "42", "--json", "--series", sp])
                need(rc == 0 and data.get("ok"), "带预览 propose 失败：%s" % (p.stderr or "")[:300])
                need(data.get("rev") == 3, "真实预览应为 rev3")
                prop = load_json(os.path.join(main_dir, "series", "proposal.json"))
                need(prop.get("preview", {}).get("enabled") is True, "preview.enabled 应为 True")
                cmprel = data.get("compare") or ""
                need(cmprel and os.path.isfile(os.path.join(main_dir, cmprel)), "缺对比图：%r" % cmprel)
                need(os.path.getsize(os.path.join(main_dir, cmprel)) > 0, "对比图为空")
                cs = prop.get("candidates") or []
                need(cs[0]["anchorHash"] != cs[1]["anchorHash"], "A/B anchorHash 相同")
                for x in cs:
                    pv = x.get("preview") or {}
                    need(pv.get("sheet") and os.path.isfile(os.path.join(main_dir, pv["sheet"])), "候选 %s 缺联系表" % x["id"])
                    eps = pv.get("episodes") or []
                    need(eps and eps[0].get("sheet") and os.path.isfile(os.path.join(main_dir, eps[0]["sheet"])),
                         "候选 %s 缺分集联系表" % x["id"])
                    need(eps[0].get("frames") and os.path.isfile(os.path.join(main_dir, eps[0]["frames"][0])),
                         "候选 %s 缺预览帧" % x["id"])
                c.note("compare=%s；A/B 各 %d 帧" % (cmprel, prop["candidates"][0]["preview"].get("frames", 0)))

        with R.case("2.4", "confirm --candidate A 写 series/style.json 并绑定提案") as c:
            rc, data, p = run_json(["confirm", "--candidate", "A", "--json", "--series", sp])
            need(rc == 0 and data.get("ok"), "confirm 失败：%s" % (p.stderr or "")[:300])
            style_p = os.path.join(main_dir, "series", "style.json")
            need(os.path.isfile(style_p), "未写 series/style.json")
            st = load_json(style_p)
            need(st.get("schema") == 1 and st.get("candidate") == "A", "style 基本字段不符")
            need(st.get("anchorHash") == data["anchorHash"], "style.anchorHash 与确认输出不一致")
            prop = load_json(os.path.join(main_dir, "series", "proposal.json"))
            need(prop.get("status") == "confirmed" and prop.get("chosen") == "A", "proposal 未标 confirmed/A")
            need(st.get("proposalRev") == prop.get("rev"), "style.proposalRev 与 proposal.rev 不一致")
            need(isinstance(st.get("design"), dict) and st["design"].get("schema") == 1, "style 缺 design 对象")
            need(st.get("level") == "balanced" and st["format"]["video"] == {"width": 1920, "height": 1080, "fps": 30},
                 "style level/format 快照不符")
            anchor_a_hash = st["anchorHash"]
            saved["anchor_a"] = anchor_a_hash
            saved["style_after_a"] = st

        with R.case("2.5", "confirm 切换候选 B 时备份旧锚点 style.json 到 series/backup/") as c:
            rc, data, p = run_json(["confirm", "--candidate", "B", "--json", "--series", sp])
            need(rc == 0 and data.get("ok"), "confirm B 失败：%s" % (p.stderr or "")[:300])
            need(data.get("anchorHash") != anchor_a_hash, "B 的 anchorHash 应与 A 不同")
            brel = data.get("backup")
            need(brel and os.path.isfile(os.path.join(main_dir, brel)), "未生成旧锚点备份：%r" % brel)
            old = load_json(os.path.join(main_dir, brel))
            need(old.get("anchorHash") == anchor_a_hash and old.get("candidate") == "A", "备份内容不是旧锚点 A")
            st = load_json(os.path.join(main_dir, "series", "style.json"))
            need(st.get("candidate") == "B" and st.get("anchorHash") == data["anchorHash"], "style.json 未切到 B")
            saved["anchor_b"] = st["anchorHash"]
            saved["style"] = st
            saved["anchor_design"] = st["design"]
            c.note("备份 %s（旧 A=%s）；当前 B=%s" % (brel, anchor_a_hash, data["anchorHash"]))

        # 写入真实剧本（非 TODO、跨集不同）
        for eid in EIDS3:
            write_film(os.path.join(main_dir, "episodes", eid, "film.json"), TITLES[eid], REAL_TEXTS[eid])

        # ------------------------------------------------------------ 3 plan
        with R.case("3.1", "plan 派生每集 design.json / work/series-film.json / work/proposal.json / state.json") as c:
            rc, data, p = run_json(["plan", "--json", "--series", sp])
            need(rc == 0 and data.get("ok"), "plan 失败：%s" % ((p.stdout or "") + (p.stderr or ""))[:400])
            eps = {e["id"]: e for e in data.get("episodes") or []}
            need(sorted(eps) == EIDS3, "plan 输出集集不符")
            for eid in EIDS3:
                work = os.path.join(main_dir, "episodes", eid, "work")
                for name in ("design.json", "series-film.json", "proposal.json"):
                    need(os.path.isfile(os.path.join(work, name)), "缺 %s/work/%s" % (eid, name))
                need(eps[eid].get("overrides") == [], "无 override 时 overrides 应为空")
            need(os.path.isfile(os.path.join(main_dir, "series", "state.json")), "缺 series/state.json")
            st = load_json(os.path.join(main_dir, "series", "state.json"))
            need(st.get("anchorHash") == saved["anchor_b"], "state.anchorHash 不是当前锚点 B")
            need(st.get("planHash") and st.get("planAt"), "state 缺 planHash/planAt")

        with R.case("3.2", "派生 design 通过 designkit.validate_design，且 propose.proposal_state(work)==confirmed") as c:
            code = (
                "import json, os, sys\n"
                "sys.path.insert(0, %r)\n"
                "os.environ['VIDEO_STUDIO_LAYOUT'] = 'landscape'\n"
                "import designkit as DK, propose as PP\n"
                "res = {}\n"
                "for eid in %r:\n"
                "    work = os.path.join(%r, 'episodes', eid, 'work')\n"
                "    d = json.load(open(os.path.join(work, 'design.json'), encoding='utf-8'))\n"
                "    bad = DK.validate_design(d)\n"
                "    plan_ok = True\n"
                "    try:\n"
                "        DK.design_to_plan(d)\n"
                "    except Exception as e:\n"
                "        plan_ok = False\n"
                "        bad = list(bad) + [str(e)]\n"
                "    pst = PP.proposal_state(work)\n"
                "    res[eid] = {'errors': list(bad), 'plan_ok': plan_ok, 'state': pst[0], 'detail': pst[1]}\n"
                "print(json.dumps(res, ensure_ascii=False))\n"
            ) % (SCRIPTS, EIDS3, main_dir)
            p = run_py(code)
            need(p.returncode == 0, "校验子进程失败：%s" % (p.stderr or p.stdout)[-400:])
            res = parse_json_out(p.stdout)
            for eid in EIDS3:
                need(res[eid]["errors"] == [], "%s design 校验失败：%s" % (eid, res[eid]["errors"][:3]))
                need(res[eid]["plan_ok"], "%s design_to_plan 失败" % eid)
                need(res[eid]["state"] == "confirmed", "%s proposal_state=%r（期望 confirmed）" % (eid, res[eid]["state"]))
            c.note("3 集 design 均合法；proposal_state 均为 confirmed")

        with R.case("3.3", "balanced 下各集 music.seed 互异，声线/锁定配乐/音效/节奏与锚点一致") as c:
            anchor = saved["anchor_design"]
            designs = {}
            for eid in EIDS3:
                designs[eid] = load_json(os.path.join(main_dir, "episodes", eid, "work", "design.json"))
            order = {e["id"]: int(e["order"]) for e in load_json(sp)["episodes"]}
            aseed = ((anchor.get("audio") or {}).get("music") or {}).get("seed")
            seeds = [((designs[e].get("audio") or {}).get("music") or {}).get("seed") for e in EIDS3]
            need(len(set(seeds)) == 3, "各集 music.seed 不互异：%r" % (seeds,))
            for eid in EIDS3:
                got = ((designs[eid].get("audio") or {}).get("music") or {}).get("seed")
                need(got == aseed + order[eid] - 1, "%s seed=%r 应为锚点 %r + order-1" % (eid, got, aseed))
            locked_music = ["mode", "scale", "key", "gain_db", "duck_db", "bpm", "mood"]
            for eid in EIDS3:
                d = designs[eid]
                need(canon(d["audio"].get("voice")) == canon(anchor["audio"].get("voice")), "%s 声线与锚点不一致" % eid)
                for k in locked_music:
                    need(((d["audio"].get("music") or {}).get(k)) == ((anchor["audio"].get("music") or {}).get(k)),
                         "%s 锁定配乐字段 %s 与锚点不一致" % (eid, k))
                for k in ("enabled", "density", "gain_db"):
                    need(((d["audio"].get("sfx") or {}).get(k)) == ((anchor["audio"].get("sfx") or {}).get(k)),
                         "%s sfx.%s 与锚点不一致" % (eid, k))
                for k in ("lead", "tail", "min_dur", "hold", "item_stagger"):
                    need((d.get("pacing") or {}).get(k) == (anchor.get("pacing") or {}).get(k),
                         "%s pacing.%s 与锚点不一致" % (eid, k))
                need(d["visual"].get("palette") == anchor["visual"].get("palette"), "%s palette 与锚点不一致" % eid)
                need(d["visual"].get("layout") == anchor["visual"].get("layout"), "%s visual.layout 与锚点不一致" % eid)
            c.note("锚点 seed=%r；各集 seed=%r" % (aseed, seeds))

        with R.case("3.4", "balanced 下 layout_cycle 按集轮换（anchor cycle 左移 order-1）") as c:
            anchor = saved["anchor_design"]
            cyc = (anchor.get("visual") or {}).get("layout_cycle")
            need(isinstance(cyc, list) and len(cyc) >= 2 and len(set(cyc)) >= 2,
                 "锚点缺少 >=2 种 layout_cycle，无法验证轮换：%r" % (cyc,))
            order = {e["id"]: int(e["order"]) for e in load_json(sp)["episodes"]}
            firsts = []
            for eid in EIDS3:
                d = load_json(os.path.join(main_dir, "episodes", eid, "work", "design.json"))
                k = (order[eid] - 1) % len(cyc)
                want = list(cyc[k:]) + list(cyc[:k])
                got = (d.get("visual") or {}).get("layout_cycle")
                need(got == want, "%s layout_cycle=%r 期望 %r" % (eid, got, want))
                firsts.append(got[0])
            need(firsts[0] != firsts[1], "ep01/ep02 当集版式未轮换：%r" % (firsts,))
            c.note("anchor=%r → 各集首版式 %r" % (cyc, firsts))

        # ------------------------------------------------------------ 4 有效剧本 & 禁止字段
        with R.case("4.1", "有效剧本注入片头/下集预告/大结局收束；下集预告含下一集标题") as c:
            for eid in EIDS3:
                fp = os.path.join(main_dir, "episodes", eid, "film.json")
                raw = load_json(fp)
                eff = load_json(os.path.join(main_dir, "episodes", eid, "work", "series-film.json"))
                lines = eff.get("lines") or []
                need(len(lines) == len(raw.get("lines") or []) + 2, "%s 有效剧本行数应为原行数+2" % eid)
                need(lines[0].get("id") == "sx-intro" and lines[0].get("kind") == "hook", "%s 片头行不符" % eid)
                need("山河三章" in str(lines[0].get("text")) and TITLES[eid] in str(lines[0].get("text")),
                     "%s 片头未渲染系列/分集标题：%r" % (eid, lines[0].get("text")))
                raw_blob = canon(raw)
                need("sx-intro" not in raw_blob and "sx-next" not in raw_blob and "sx-finale" not in raw_blob,
                     "%s 原 film.json 被注入行改写" % eid)
                last = lines[-1]
                if eid != "ep03":
                    nxt = EIDS3[EIDS3.index(eid) + 1]
                    need(last.get("id") == "sx-next" and last.get("kind") == "outro", "%s 末尾应为下集预告行" % eid)
                    blob = " ".join(str(last.get(k) or "") for k in ("text", "sub", "big"))
                    need(TITLES[nxt] in blob, "%s 下集预告未含下一集标题《%s》：%r" % (eid, TITLES[nxt], blob))
                else:
                    need(last.get("id") == "sx-finale" and last.get("kind") == "outro", "ep03 末尾应为大结局收束行")
                    need("山河三章" in str(last.get("text")) and "合集完结" in str(last.get("text")),
                         "ep03 大结局收束句不符：%r" % last.get("text"))
            c.note("3 集均注入 sx-intro + sx-next/sx-finale，原 film.json 未改")

        with R.case("4.2", "film.json 含禁止字段或 lines[].voice / video / platform 不一致时 plan 报错且不写入任何文件") as c:
            fp1 = os.path.join(main_dir, "episodes", "ep01", "film.json")
            orig = load_json(fp1)
            variants = [
                ("顶层 voice", {"voice": "zh-CN-YunxiNeural"}, ["voice"]),
                ("顶层 voice=null（出现即拒绝）", {"voice": None}, ["voice", "不允许"]),
                ("顶层 design", {"design": {"schema": 1}}, ["design"]),
                ("顶层 design=null（出现即拒绝）", {"design": None}, ["design", "不允许"]),
                ("顶层 music", {"music": {"bpm": 100}}, ["music"]),
                ("lines[].voice", {"lines": [dict(orig["lines"][0], voice="zh-CN-XiaoxiaoNeural")] + orig["lines"][1:]}, ["lines[0]", "voice"]),
                ("lines[].voice=null（出现即拒绝）", {"lines": [dict(orig["lines"][0], voice=None)] + orig["lines"][1:]}, ["lines[0]", "voice", "写了就拒绝"]),
                ("video 不一致", {"video": {"width": 1280, "height": 720, "fps": 30}}, ["video", "不一致"]),
                ("platform 不一致", {"platform": "douyin"}, ["platform", "不一致"]),
            ]
            checked = []
            for label, patch, words in variants:
                doc = dict(orig)
                doc.update(patch)
                write_json(fp1, doc)
                before = snapshot(main_dir)
                p = run_cli(["plan", "--series", sp])
                after = snapshot(main_dir)
                need(p.returncode == 2, "%s：plan 应退出 2，实际 %s（stderr=%s）" % (label, p.returncode, (p.stderr or "")[:200]))
                blob = (p.stderr or "") + (p.stdout or "")
                for w in words:
                    need(w in blob, "%s：报错未提到 %r：%s" % (label, w, blob[:250]))
                need(before == after, "%s：失败的 plan 改动了文件（应校验写入前失败）" % label)
                checked.append(label)
            write_json(fp1, orig)
            c.note("%d 组非法剧本均被拒且未写任何文件" % len(checked))

        # ------------------------------------------------------------ 7.1 合成证据 & 全绿
        series_doc = load_json(sp)
        build_evidence(main_dir, series_doc)

        def verify_cmd(extra=None, timeout=180):
            args = ["verify"] + list(extra or []) + ["--json", "--series", sp]
            p = run_cli(args, timeout=timeout)
            data = parse_json_out(p.stdout) if p.stdout.strip() else {}
            return p.returncode, data, p

        def _receipt_text(snapshot, anchor, x1=None, x1_evidence=None, conclusion="- 结论：通过交付", extra=""):
            """仅用于测试回执状态机（不是真实独立评审）；x1=None 时用通过结论。"""
            lines = ["# 系列终检回执 — 自测", "", "- 评审者 / 上下文：selftest-state-machine",
                     "- 日期：2026-12-28", "- 被审快照：%s" % snapshot, "- 锚点：%s" % anchor, "",
                     "## 逐条结论", ""]
            for n in range(1, 11):
                if n == 1 and x1 is not None:
                    lines.append("- [x] X1 结论：%s — 证据：%s" % (x1, x1_evidence or ""))
                else:
                    lines.append("- [x] X%d 结论：✓ — 证据：自测占位（ep01/QC-REPORT.md）" % n)
            lines += ["", "## 逐集画面亲眼看", "", "- [x] ep01 结论：✓ — 证据：自测占位", "",
                      "## 阻断问题", "", "- 无", "", "## 总结论", "", conclusion, extra, ""]
            return "\n".join(lines)

        def _write_test_receipt(snapshot, anchor, **kw):
            rv = os.path.join(main_dir, "series", "review")
            os.makedirs(rv, exist_ok=True)
            path = os.path.join(rv, "REVIEW.md")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(_receipt_text(snapshot, anchor, **kw))
            return path

        with R.case("7.1", "合成证据下 verify --strict --full-qa 返回 0，S1–S5 全 pass") as c:
            rc, data, p = verify_cmd(["--strict", "--full-qa"])
            need(rc == 0, "verify 应返回 0，实际 %s；输出=%s stderr=%s"
                 % (rc, (p.stdout or "")[:300], (p.stderr or "")[:300]))
            need(data.get("ok") is True and data.get("passed") is True, "verify ok/passed 不为 True")
            need(data.get("counts") == {"pass": 5, "fail": 0, "skipped": 0}, "counts 不符：%r" % (data.get("counts"),))
            gm = episodes_map(data)
            for gid in ("S1", "S2", "S3", "S4", "S5"):
                need(gm.get(gid, {}).get("status") == "pass", "%s 应为 pass：%r" % (gid, gm.get(gid)))
            need(os.path.isfile(os.path.join(main_dir, "series", "QC-REPORT.md")), "缺 series/QC-REPORT.md")
            need(os.path.isfile(os.path.join(main_dir, "series", "gates.json")), "缺 series/gates.json")
            gates = load_json(os.path.join(main_dir, "series", "gates.json"))
            need(gates.get("counts", {}).get("fail") == 0, "gates.json 里 fail 不为 0")
            need(gates.get("anchorHash") == saved["anchor_b"], "gates.anchorHash 不是当前锚点")
            need(gates.get("snapshotHash") and data.get("snapshotHash") == gates.get("snapshotHash"), "snapshotHash 不一致")
            c.note("S1–S5 全 pass；snapshot=%s" % gates.get("snapshotHash"))

        with R.case("9.1", "无 ffmpeg 且无已有帧时，--full-qa 自动评审包如实记录 framesMissing（不伪造帧）") as c:
            rvdir = os.path.join(main_dir, "series", "review")
            need(os.path.isfile(os.path.join(rvdir, "PACKET.md")), "缺 series/review/PACKET.md")
            need(os.path.isfile(os.path.join(rvdir, "packet.json")), "缺 series/review/packet.json")
            need(os.path.isdir(os.path.join(rvdir, "frames")), "缺 series/review/frames/")
            pk = load_json(os.path.join(rvdir, "packet.json"))
            need(sorted(pk.get("framesMissing") or []) == EIDS3, "framesMissing 应为 3 集：%r" % (pk.get("framesMissing"),))
            for e in pk.get("episodes") or []:
                need(e.get("frames") == [] and e.get("frameSource") == "missing",
                     "%s 不应伪造评审帧：frames=%r source=%r" % (e.get("id"), e.get("frames"), e.get("frameSource")))
            need(pk.get("sheet") == "", "无帧时不应有总联系表")
            any_png = []
            for _base, _d, files in os.walk(os.path.join(rvdir, "frames")):
                any_png += [f for f in files if f.lower().endswith(".png")]
            need(not any_png, "frames/ 下出现了伪造图片：%r" % any_png[:3])
            txt = open(os.path.join(rvdir, "PACKET.md"), encoding="utf-8").read()
            need("抽帧缺失" in txt or "无抽帧" in txt, "PACKET.md 未说明抽帧缺失")
            c.note("framesMissing=%r" % (pk.get("framesMissing"),))

        # ------------------------------------------------------------ 5 S1 防篡改 / override
        with R.case("5.1", "手改某集 work/design.json 的 palette 后 verify 应 S1 fail") as c:
            dp = os.path.join(main_dir, "episodes", "ep01", "work", "design.json")
            orig_b = read_bytes(dp)
            d = json.loads(orig_b.decode("utf-8"))
            d["visual"]["palette"]["accent"] = [1, 2, 3]
            write_json(dp, d)
            rc, data, p = verify_cmd([])
            write_bytes(dp, orig_b)
            need(rc == 1, "手改 design 后 verify 应返回 1，实际 %s" % rc)
            gm = episodes_map(data)
            need(gm.get("S1", {}).get("status") == "fail", "S1 应为 fail：%r" % (gm.get("S1"),))
            blob = canon(gm.get("S1")) + canon(data)
            need("不一致" in blob or "design" in blob, "S1 fail 明细未指出 design 不一致：%s" % blob[:300])
            c.note("S1 fail；恢复后继续")

        with R.case("5.2", "balanced 合法 override（ep02 structure.target_sec=40）重跑 plan 后 S1 pass 且记录 override") as c:
            ovp = os.path.join(main_dir, "episodes", "ep02", "series-overrides.json")
            write_json(ovp, {"schema": 1, "reason": "第二集节奏稍慢", "design": {"structure": {"target_sec": 40.0}}})
            rc, data, p = run_json(["plan", "--json", "--series", sp])
            need(rc == 0 and data.get("ok"), "带合法 override 的 plan 失败：%s" % ((p.stderr or "") + (p.stdout or ""))[:400])
            e2 = next(e for e in data["episodes"] if e["id"] == "ep02")
            need(e2.get("overrides") == ["structure.target_sec"], "plan 未记录 override：%r" % (e2.get("overrides"),))
            des2 = load_json(os.path.join(main_dir, "episodes", "ep02", "work", "design.json"))
            need(des2["structure"].get("target_sec") == 40.0, "ep02 target_sec 未生效")
            prop2 = load_json(os.path.join(main_dir, "episodes", "ep02", "work", "proposal.json"))
            need("structure.target_sec" in (prop2.get("series") or {}).get("overrides", []), "proposal 未记录 override 路径")
            refresh_inputs(main_dir, load_json(sp))
            rc, data, p = verify_cmd([])
            need(rc == 0, "带合法 override 的 verify 应返回 0，实际 %s：%s" % (rc, (p.stdout or "")[:300]))
            gm = episodes_map(data)
            need(gm["S1"]["status"] == "pass", "S1 应为 pass：%r" % (gm.get("S1"),))
            gates = load_json(os.path.join(main_dir, "series", "gates.json"))
            s1 = next(it for it in gates["items"] if it["id"] == "S1")
            rec = ((s1.get("episodes") or {}).get("ep02") or {}).get("overrides") or []
            need(rec == ["structure.target_sec"], "gates.json S1 未记录 ep02 override：%r" % (rec,))
            c.note("S1 pass；override=%r" % rec)

        with R.case("5.3", "balanced 下覆盖锁定字段（audio.voice）或白名单外字段（visual.palette）被拒且不写盘") as c:
            ovp = os.path.join(main_dir, "episodes", "ep02", "series-overrides.json")
            variants = [
                ("locked voice", {"schema": 1, "reason": "尝试改声线", "design": {"audio": {"voice": {"id": "zh-CN-XiaoxiaoNeural"}}}}, "audio.voice"),
                ("out-of-whitelist palette", {"schema": 1, "reason": "尝试换色", "design": {"visual": {"palette": {"accent": [1, 2, 3]}}}}, "visual.palette"),
            ]
            for label, ov, key in variants:
                write_json(ovp, ov)
                before = snapshot(main_dir)
                p = run_cli(["plan", "--series", sp])
                after = snapshot(main_dir)
                need(p.returncode == 2, "%s：plan 应退出 2，实际 %s" % (label, p.returncode))
                blob = (p.stderr or "") + (p.stdout or "")
                need("balanced" in blob and "不允许覆盖" in blob and key in blob,
                     "%s：报错未指明 balanced/不允许覆盖/%s：%s" % (label, key, blob[:300]))
                need(before == after, "%s：被拒后仍写了文件" % label)
            os.remove(ovp)
            rc, data, p = run_json(["plan", "--json", "--series", sp])
            need(rc == 0, "移除 override 后 plan 应成功：%s" % (p.stderr or "")[:300])
            refresh_inputs(main_dir, load_json(sp))
            c.note("2 组越权 override 均被拒且未写盘；已还原 ep02")

        with R.case("5.4", "strict 档任何 override 被拒（独立 strict 合集）") as c:
            p = run_cli(["new", "--title", "严格档测试", "--episodes", "1", "--level", "strict", "--brief", "深蓝配色的科技解说", "--dir", strict_dir])
            need(p.returncode == 0, "strict 合集 new 失败：%s" % (p.stderr or "")[:200])
            sp2 = os.path.join(strict_dir, "series.json")
            rc, data, p = run_json(["propose", "--n", "2", "--seed", "42", "--no-preview", "--json", "--series", sp2])
            need(rc == 0, "strict propose 失败：%s" % (p.stderr or "")[:200])
            rc, data, p = run_json(["confirm", "--candidate", "A", "--json", "--series", sp2])
            need(rc == 0, "strict confirm 失败：%s" % (p.stderr or "")[:200])
            rc, data, p = run_json(["plan", "--json", "--series", sp2])
            need(rc == 0, "strict 基线 plan 失败：%s" % (p.stderr or "")[:200])
            ovp = os.path.join(strict_dir, "episodes", "ep01", "series-overrides.json")
            write_json(ovp, {"schema": 1, "reason": "试试 override", "design": {"structure": {"target_sec": 40.0}}})
            before = snapshot(strict_dir)
            p = run_cli(["plan", "--series", sp2])
            after = snapshot(strict_dir)
            need(p.returncode == 2, "strict override 应退出 2，实际 %s" % p.returncode)
            blob = (p.stderr or "") + (p.stdout or "")
            need("strict" in blob and "禁止单集 override" in blob, "strict 报错不符：%s" % blob[:300])
            need(before == after, "strict 被拒后仍写了文件")
            c.note("strict 拒绝 override 且未写盘")

        with R.case("5.5", "loose 档 palette 跨色相 / 跨明暗族被拒（独立 loose 合集）") as c:
            p = run_cli(["new", "--title", "宽松档测试", "--episodes", "1", "--level", "loose", "--brief", "深蓝配色的科技解说", "--dir", loose_dir])
            need(p.returncode == 0, "loose 合集 new 失败：%s" % (p.stderr or "")[:200])
            sp3 = os.path.join(loose_dir, "series.json")
            rc, data, p = run_json(["propose", "--n", "2", "--seed", "42", "--no-preview", "--json", "--series", sp3])
            need(rc == 0, "loose propose 失败：%s" % (p.stderr or "")[:200])
            rc, data, p = run_json(["confirm", "--candidate", "A", "--json", "--series", sp3])
            need(rc == 0, "loose confirm 失败：%s" % (p.stderr or "")[:200])
            rc, data, p = run_json(["plan", "--json", "--series", sp3])
            need(rc == 0, "loose 基线 plan 失败：%s" % (p.stderr or "")[:200])
            style = load_json(os.path.join(loose_dir, "series", "style.json"))
            pal = style["design"]["visual"]["palette"]
            ovp = os.path.join(loose_dir, "episodes", "ep01", "series-overrides.json")
            # 跨色相：accent 旋转 120°
            write_json(ovp, {"schema": 1, "reason": "跨色相", "design": {"visual": {"palette": {"accent": rotate_hue(pal["accent"], 120)}}}})
            before = snapshot(loose_dir)
            p = run_cli(["plan", "--series", sp3])
            after = snapshot(loose_dir)
            need(p.returncode == 2, "loose 跨色相应退出 2，实际 %s" % p.returncode)
            blob = (p.stderr or "") + (p.stdout or "")
            need("loose" in blob and "色相差" in blob and "palette.accent" in blob, "loose 跨色相报错不符：%s" % blob[:300])
            need(before == after, "loose 跨色相被拒后仍写了文件")
            # 跨明暗族：bg 翻转明暗、保持色相
            write_json(ovp, {"schema": 1, "reason": "跨明暗族", "design": {"visual": {"palette": {"bg": flip_lightness(pal["bg"])}}}})
            before = snapshot(loose_dir)
            p = run_cli(["plan", "--series", sp3])
            after = snapshot(loose_dir)
            need(p.returncode == 2, "loose 跨明暗族应退出 2，实际 %s" % p.returncode)
            blob = (p.stderr or "") + (p.stdout or "")
            need("loose" in blob and "明暗族" in blob, "loose 跨明暗族报错不符：%s" % blob[:300])
            need(before == after, "loose 跨明暗族被拒后仍写了文件")
            c.note("跨色相（120°）与跨明暗族均被拒且未写盘")

        # 5.x 收尾：确保主合集 healthy（5.2 plan/verify 后已恢复）
        rc, data, p = verify_cmd(["--strict", "--full-qa"])
        need(rc == 0 and data.get("counts", {}).get("fail") == 0,
             "5.x 收尾 verify 未恢复全绿：%s" % (p.stdout or "")[:300])

        # ------------------------------------------------------------ 7 逐项注入
        with R.case("7.2", "注入跨集重复台词 → S5 fail") as c:
            fp = os.path.join(main_dir, "episodes", "ep02", "film.json")
            orig = read_bytes(fp)
            f2 = load_json(fp)
            f2["lines"][0]["text"] = REAL_TEXTS["ep01"][0]
            write_json(fp, f2)
            rc, data, p = verify_cmd([])
            write_bytes(fp, orig)
            gm = episodes_map(data)
            need(rc == 1, "重复台词 verify 应返回 1，实际 %s" % rc)
            need(gm.get("S5", {}).get("status") == "fail", "S5 应为 fail：%r" % (gm.get("S5"),))
            need("重复台词" in canon(gm.get("S5")), "S5 明细未提重复台词")
            c.note("S5 fail；已恢复 ep02 film.json")

        with R.case("7.3", "注入时长越界（timeline total=80s）→ S3 fail") as c:
            tp = os.path.join(main_dir, "episodes", "ep01", "work", "timeline.json")
            orig = read_bytes(tp)
            tl = load_json(tp)
            tl["total"] = 80.0
            write_json(tp, tl)
            rc, data, p = verify_cmd([])
            write_bytes(tp, orig)
            gm = episodes_map(data)
            need(rc == 1, "时长越界 verify 应返回 1，实际 %s" % rc)
            need(gm.get("S3", {}).get("status") == "fail", "S3 应为 fail：%r" % (gm.get("S3"),))
            need("时长" in canon(gm.get("S3")), "S3 明细未提时长越界")
            c.note("S3 fail；已恢复 timeline")

        def mutate_gate_detail(eid, gid, detail):
            gp = os.path.join(main_dir, "episodes", eid, "work", "gates.json")
            orig = read_bytes(gp)
            g = load_json(gp)
            for it in g["items"]:
                if it.get("id") == gid:
                    it["detail"] = detail
            write_json(gp, g)
            return gp, orig

        with R.case("7.4", "注入超响度 / 爆音（G5 实测越界）→ S2 fail") as c:
            for detail, label in (("-10.0 LUFS · -1.5 dBTP", "超响度"), ("-16.0 LUFS · -0.2 dBTP", "爆音真峰")):
                gp, orig = mutate_gate_detail("ep01", "G5", detail)
                rc, data, p = verify_cmd([])
                write_bytes(gp, orig)
                gm = episodes_map(data)
                need(rc == 1, "%s verify 应返回 1，实际 %s" % (label, rc))
                need(gm.get("S2", {}).get("status") == "fail", "%s S2 应为 fail：%r" % (label, gm.get("S2")))
                blob = canon(gm.get("S2"))
                need(("响度" in blob or "真峰" in blob or "超系列范围" in blob), "%s S2 明细未提响度/真峰：%s" % (label, blob[:250]))
            c.note("超响度与爆音两种注入均 S2 fail；已恢复 G5")

        def mutate_gate_items(eid, fn):
            gp = os.path.join(main_dir, "episodes", eid, "work", "gates.json")
            orig = read_bytes(gp)
            g = load_json(gp)
            fn(g)
            write_json(gp, g)
            return gp, orig

        with R.case("7.5", "--full-qa 下某集 gates 缺 G11 或 G11 skipped → S4 fail") as c:
            for mode in ("missing", "skipped"):
                if mode == "missing":
                    def fn(g):
                        g["items"] = [it for it in g["items"] if it.get("id") != "G11"]
                else:
                    def fn(g):
                        for it in g["items"]:
                            if it.get("id") == "G11":
                                it["status"] = "skipped"
                gp, orig = mutate_gate_items("ep02", fn)
                rc, data, p = verify_cmd(["--full-qa", "--no-review"])
                write_bytes(gp, orig)
                gm = episodes_map(data)
                need(rc == 1, "G11 %s 时 verify 应返回 1，实际 %s" % (mode, rc))
                need(gm.get("S4", {}).get("status") == "fail", "G11 %s 时 S4 应为 fail：%r" % (mode, gm.get("S4")))
                need("G11" in canon(gm.get("S4")), "S4 明细未提 G11（%s）" % mode)
            c.note("缺 G11 与 G11 skipped 均 S4 fail；已恢复 gates")

        with R.case("7.11", "素材线 / hybrid 产物（work/footage.json、work/overlay.json）必须被 S1 拦下") as c:
            for rel in ("footage.json", "overlay.json"):
                fp = os.path.join(main_dir, "episodes", "ep02", "work", rel)
                write_json(fp, {"schema": 1, "sources": []})
                try:
                    rc, data, p = verify_cmd(["--strict", "--full-qa", "--no-review"])
                    gm = episodes_map(data)
                    need(rc == 1 and gm.get("S1", {}).get("status") == "fail",
                         "work/%s 存在时 S1 应 fail，实际 rc=%s S1=%r" % (rel, rc, gm.get("S1")))
                    need(rel in canon(gm.get("S1")), "S1 明细未点名 %s" % rel)
                finally:
                    os.remove(fp)
            rc, data, p = verify_cmd(["--strict", "--full-qa", "--no-review"])
            need(rc == 0 and data.get("passed") is True, "移除素材产物后 verify 未恢复：%r" % (p.stdout or "")[:200])
            c.note("work/footage.json 与 work/overlay.json 均被 S1 拦下；移除后恢复通过")

        with R.case("7.10", "按设计 skipped（signoff/G9/G14）豁免不阻断 S4；非豁免 G5 与已声明平台的 G17 skipped 仍阻断") as c:
            env_gp = os.path.join(main_dir, "episodes", "ep01", "work", "gates.json")
            env_orig = read_bytes(env_gp)
            try:
                def _set_skip(g, ids):
                    have = {it.get("id") for it in g["items"]}
                    for sid in ids:
                        if sid not in have:
                            g["items"].append({"id": sid, "status": "skipped", "detail": "合成占位（按设计 skipped）"})
                    for it in g["items"]:
                        if it.get("id") in ids:
                            it["status"] = "skipped"
                gp, orig = mutate_gate_items("ep01", lambda g: _set_skip(g, {"signoff", "G9", "G14"}))
                rc, data, p = verify_cmd(["--strict", "--full-qa", "--no-review"])
                write_bytes(gp, orig)
                gm = episodes_map(data)
                s4 = gm.get("S4") or {}
                need(rc == 0 and data.get("passed") is True, "豁免项 skipped 不应阻断交付档：rc=%s S4=%r" % (rc, s4))
                need(s4.get("status") == "pass", "S4 应为 pass：%r" % (s4,))
                need("已豁免" in canon(s4), "S4 明细未记录豁免：%s" % canon(s4)[:200])
                gjson = load_json(os.path.join(main_dir, "series", "gates.json"))
                s4_full = next(it for it in gjson.get("items") or [] if it.get("id") == "S4")
                waived = ((s4_full.get("episodes") or {}).get("ep01") or {}).get("waived") or []
                need(set(waived) >= {"signoff", "G9", "G14"}, "ep01.waived 不全：%r" % (waived,))
                gp, orig = mutate_gate_items("ep01", lambda g: _set_skip(g, {"G5"}))
                rc2, data2, p2 = verify_cmd(["--strict", "--full-qa", "--no-review"])
                write_bytes(gp, orig)
                gm2 = episodes_map(data2)
                need(rc2 == 1 and gm2.get("S4", {}).get("status") in ("skipped", "fail"),
                     "非豁免 G5 skipped 应阻断，实际 rc=%s S4=%r" % (rc2, gm2.get("S4")))
                need("G5" in canon(gm2.get("S4")), "S4 明细未点名 G5")
                gp, orig = mutate_gate_items("ep01", lambda g: _set_skip(g, {"G17"}))
                rc3, data3, p3 = verify_cmd(["--strict", "--full-qa", "--no-review"])
                write_bytes(gp, orig)
                gm3 = episodes_map(data3)
                need(rc3 == 1 and gm3.get("S4", {}).get("status") in ("skipped", "fail"),
                     "已声明平台但 G17 skipped 应阻断，实际 rc=%s S4=%r" % (rc3, gm3.get("S4")))
                c.note("signoff/G9/G14 skipped → S4 pass 且记录 waived；G5/G17 skipped → rc=1")
            finally:
                write_bytes(env_gp, env_orig)

        with R.case("7.6", "注入 gates.inputs 过期（design 指纹错）→ S4 fail") as c:
            gp = os.path.join(main_dir, "episodes", "ep01", "work", "gates.json")
            orig = read_bytes(gp)
            g = load_json(gp)
            g["inputs"]["design"] = "0" * 16
            write_json(gp, g)
            rc, data, p = verify_cmd([])
            write_bytes(gp, orig)
            gm = episodes_map(data)
            need(rc == 1, "inputs 过期 verify 应返回 1，实际 %s" % rc)
            need(gm.get("S4", {}).get("status") == "fail", "S4 应为 fail：%r" % (gm.get("S4"),))
            need("inputs.design" in canon(gm.get("S4")), "S4 明细未提 inputs.design")
            c.note("S4 fail；已恢复 inputs")

        with R.case("7.7", "删除成片 → S4 skipped；非 strict 退出 0，strict 退出非 0") as c:
            op = os.path.join(main_dir, "episodes", "ep01", "out", "ep01.mp4")
            orig = read_bytes(op)
            os.remove(op)
            rc1, d1, p1 = verify_cmd([])
            rc2, d2, p2 = verify_cmd(["--strict"])
            write_bytes(op, orig)
            gm1, gm2 = episodes_map(d1), episodes_map(d2)
            need(gm1.get("S4", {}).get("status") == "skipped", "缺成片时 S4 应为 skipped：%r" % (gm1.get("S4"),))
            need(rc1 == 0, "非 strict 下仅有 skipped 应返回 0，实际 %s" % rc1)
            need(rc2 != 0, "strict 下有 skipped 应返回非 0，实际 %s" % rc2)
            need(gm2.get("S4", {}).get("status") == "skipped", "strict 时 S4 状态仍应为 skipped")
            c.note("非 strict rc=0 / strict rc=%s；已恢复成片" % rc2)

        with R.case("7.8", "删除 gates.json 证据 → S4 skipped（strict 下退出非 0）") as c:
            gp = os.path.join(main_dir, "episodes", "ep01", "work", "gates.json")
            orig = read_bytes(gp)
            os.remove(gp)
            rc1, d1, p1 = verify_cmd([])
            rc2, d2, p2 = verify_cmd(["--strict"])
            write_bytes(gp, orig)
            gm1 = episodes_map(d1)
            need(gm1.get("S4", {}).get("status") == "skipped", "缺 gates.json 时 S4 应为 skipped：%r" % (gm1.get("S4"),))
            need(rc1 == 0, "非 strict 下应返回 0，实际 %s" % rc1)
            need(rc2 != 0, "strict 下应返回非 0，实际 %s" % rc2)
            c.note("S4 skipped；非 strict rc=0 / strict rc=%s；已恢复 gates" % rc2)

        with R.case("7.9", "注入全部还原后，--strict --full-qa 复验全绿") as c:
            rc, data, p = verify_cmd(["--strict", "--full-qa"])
            need(rc == 0 and data.get("passed") is True, "复验未恢复全绿：%s" % (p.stdout or "")[:400])
            need(data.get("counts") == {"pass": 5, "fail": 0, "skipped": 0}, "counts 不符：%r" % (data.get("counts"),))
            c.note("S1–S5 全 pass")

        # ------------------------------------------------------------ 8 增量复用
        with R.case("8.1", "render --full 识别合成证据为 reused 并返回 0（不实际调用 render.py）") as c:
            rc, data, p = run_json(["render", "--full", "--json", "--series", sp])
            need(rc == 0, "render --full 应返回 0，实际 %s；输出=%s" % (rc, (p.stdout or "")[-300:]))
            need(data.get("ok") is True, "render --full JSON ok 不为 True：%r" % (data,))
            summ = data.get("summary") or {}
            need(summ.get("reused") == 3 and summ.get("failed") == 0 and summ.get("ok") == 0,
                 "render 汇总不符（应全部 reused）：%r" % (summ,))
            rep = load_json(os.path.join(main_dir, "series", "render-report.json"))
            need(all(r.get("status") == "reused" for r in rep.get("results") or []), "render-report 中存在非 reused 结果")
            logs_dir = os.path.join(main_dir, "series", "logs")
            logs = [n for n in os.listdir(logs_dir) if n.endswith("-render.log")] if os.path.isdir(logs_dir) else []
            need(not logs, "出现 render.py 日志（说明真的调用了渲染）：%r" % logs)
            c.note("3 集全部 reused，无 render.log 生成")

        with R.case("8.2", "改动某集 film.json 后 next 状态从 publish 变为 plan") as c:
            rc, before, p = run_json(["next", "--json", "--series", sp])
            need(rc == 0, "next 失败：%s" % (p.stderr or "")[:200])
            before_step = before.get("step")
            need(before_step in ("verify", "publish", "done"), "改动前 next 状态意外：%r" % before_step)
            fp = os.path.join(main_dir, "episodes", "ep02", "film.json")
            orig = read_bytes(fp)
            f2 = load_json(fp)
            f2["lines"][1]["text"] = f2["lines"][1]["text"] + "。"
            write_json(fp, f2)
            rc, after, p = run_json(["next", "--json", "--series", sp])
            need(rc == 0, "改动后 next 失败：%s" % (p.stderr or "")[:200])
            need(after.get("step") in ("plan", "render"), "改动 film 后 next 应报 plan/render，实际 %r" % after.get("step"))
            need(after.get("step") != before_step, "改动 film 后 next 状态未变化（仍为 %r）" % before_step)
            need(after.get("step") == "plan", "改动 film 后 next 应为 plan，实际 %r（why=%s）" % (after.get("step"), after.get("why")))
            # 改 film 后不 plan 直接 verify：必须被 S1 拦下（不得拿旧有效剧本/旧 gates 冒充通过）
            vrc, vdata, vp = verify_cmd(["--strict", "--full-qa"])
            vgm = episodes_map(vdata)
            need(vrc == 1 and vgm.get("S1", {}).get("status") == "fail",
                 "改 film 未 plan 直接 verify 应 S1 fail/rc=1，实际 rc=%s S1=%r" % (vrc, (vgm.get("S1") or {}).get("status")))
            write_bytes(fp, orig)
            # 恢复 film 并 plan，让有效剧本回到原样
            rc, data, p = run_json(["plan", "--json", "--series", sp])
            need(rc == 0, "恢复后 plan 失败：%s" % (p.stderr or "")[:200])
            refresh_inputs(main_dir, load_json(sp))
            rc, data, p = verify_cmd(["--strict", "--full-qa"])
            need(rc == 0 and data.get("passed") is True, "恢复后 verify 未全绿：%s" % (p.stdout or "")[:300])
            c.note("改动前 %s → 改动后 %s → 恢复后 verify 全绿" % (before_step, after.get("step")))

        with R.case("9.3", "评审包生成失败时交付档 verify 不得返回通过（passed/rc 与 review.ok 一致）") as c:
            rvdir = os.path.join(main_dir, "series", "review")
            backup = rvdir + ".bak-93"
            if os.path.isdir(backup):
                shutil.rmtree(backup)
            if os.path.isdir(rvdir):
                shutil.move(rvdir, backup)
            try:
                with open(rvdir, "w", encoding="utf-8") as _bf:
                    _bf.write("block review dir")
                vrc, vdata, vp = verify_cmd(["--strict", "--full-qa", "--review"])
                need(vrc == 1, "评审包生成失败时 strict+full-qa verify 应退出 1，实际 %s" % vrc)
                need(vdata.get("passed") is False, "评审生成失败时 passed 应为 False：%r" % vdata.get("passed"))
                rv = vdata.get("review") or {}
                need(rv.get("ok") is False, "review.ok 应为 False：%r" % rv)
                need("评审包" in str(vdata.get("conclusion")), "结论应说明评审包失败：%r" % vdata.get("conclusion"))
                # gates.json 与 state.verify 也要落失败事实
                g93 = load_json(os.path.join(main_dir, "series", "gates.json"))
                need(g93.get("passed") is False and g93.get("reviewFailed") is True, "gates.json 未记录 review 失败")
                st93 = load_json(os.path.join(main_dir, "series", "state.json"))
                need(st93.get("verify", {}).get("passed") is False, "state.verify.passed 应为 False")
            finally:
                if os.path.isfile(rvdir):
                    os.remove(rvdir)
                if os.path.isdir(backup):
                    shutil.move(backup, rvdir)
            # 恢复后重跑交付档应重新通过
            vrc, vdata, vp = verify_cmd(["--strict", "--full-qa", "--review"])
            need(vrc == 0 and vdata.get("passed") is True, "恢复评审目录后 verify 应重新通过：%s" % (vp.stdout or "")[:300])
            c.note("评审目录受阻 → rc=1/passed=False/reviewFailed=True；恢复后 rc=0")

        # ------------------------------------------------------------ 10 publish
        with R.case("10.1", "publish 生成 series-publish.json/.md、series-index.md、playlist.json 与封面") as c:
            if PIL_OK:
                rc, data, p = run_json(["publish", "--json", "--series", sp])
            else:
                rc, data, p = run_json(["publish", "--no-cover", "--json", "--series", sp])
            need(rc == 0 and data.get("ok") is True, "publish 失败 rc=%s：%s" % (rc, (p.stderr or "")[:300]))
            pub = os.path.join(main_dir, "out", "publish")
            for name in ("series-publish.json", "series-publish.md", "series-index.md", "playlist.json"):
                need(os.path.isfile(os.path.join(pub, name)) and os.path.getsize(os.path.join(pub, name)) > 0,
                     "缺发布物料 %s" % name)
            spub = load_json(os.path.join(pub, "series-publish.json"))
            need(spub.get("kind") == "series" and spub.get("seriesId") == saved["series_new"]["id"], "series-publish.json 基本字段不符")
            need([e["id"] for e in spub.get("episodes") or []] == EIDS3, "发布物料分集顺序不符")
            need([e["order"] for e in spub.get("episodes") or []] == [1, 2, 3], "发布物料 order 不符")
            gates = load_json(os.path.join(main_dir, "series", "gates.json"))
            need(spub.get("verification", {}).get("snapshotHash") == gates.get("snapshotHash"), "publish 快照与验收快照不一致")
            need(spub.get("verification", {}).get("anchorHash") == saved["anchor_b"], "publish 锚点与当前锚点不一致")
            playlist = load_json(os.path.join(pub, "playlist.json"))
            need([e["id"] for e in playlist.get("episodes") or []] == EIDS3, "playlist 集序不符")
            ep_sum = round(sum(float(e.get("duration") or 0.0) for e in playlist["episodes"]), 2)
            need(playlist.get("totalDuration") == ep_sum, "playlist 总时长 %r != 分集时长之和 %r（取整口径不一致）"
                 % (playlist.get("totalDuration"), ep_sum))
            need(spub.get("durationSeconds") == ep_sum, "series-publish durationSeconds %r != 分集之和 %r"
                 % (spub.get("durationSeconds"), ep_sum))
            for e in playlist["episodes"]:
                need(os.path.isfile(os.path.join(main_dir, e["path"])), "playlist 引用的成片不存在：%r" % e.get("path"))
            covers = [f for f in spub.get("files") or [] if "series-cover" in f]
            if PIL_OK and FONT_OK:
                need(covers and len(covers) == 4, "封面文件清单不符：%r" % (covers,))
                for rel in covers:
                    need(os.path.isfile(os.path.join(main_dir, rel)) and os.path.getsize(os.path.join(main_dir, rel)) > 0,
                         "封面缺失或为空：%r" % rel)
            else:
                c.skip("缺 Pillow 或中文字体，封面子项跳过（JSON/MD/索引/playlist 已生成）")
                for name in ("series-publish.json", "series-publish.md", "series-index.md", "playlist.json"):
                    need(os.path.isfile(os.path.join(pub, name)), "缺发布物料 %s" % name)
            rc, st, p = run_json(["status", "--json", "--series", sp])
            need(rc == 0 and st.get("publish", {}).get("status") == "verified", "publish 后 status.publish 应为 verified：%r" % st.get("publish"))
            rc, nx, p = run_json(["next", "--json", "--series", sp])
            need(rc == 0 and nx.get("step") == "review"
                 and (nx.get("reviewReceipt") or {}).get("status") == "missing",
                 "publish 后缺终检回执时 next 应停在 review/missing，实际 %r（receipt=%r）" % (nx.get("step"), (nx.get("reviewReceipt") or {}).get("status")))
            rc, rcpt, p = run_json(["receipt", "--json", "--series", sp])
            need(rc == 0 and os.path.isfile(os.path.join(main_dir, rcpt.get("template") or "")),
                 "receipt 未生成模板：%s" % (p.stderr or "")[:200])
            _write_test_receipt(gates["snapshotHash"], gates["anchorHash"])
            rc, nx, p = run_json(["next", "--json", "--series", sp])
            need(rc == 0 and nx.get("step") == "done", "写有效回执后 next 应为 done，实际 %r（why=%s）" % (nx.get("step"), nx.get("why")))
            c.note("4 份物料 + %d 封面；缺回执→review/missing；写绑定当前快照的回执→done" % len(covers))

        with R.case("10.2", "status / report / next --json 只读（调用前后文件集合、内容与 mtime 不变）") as c:
            before = snapshot(main_dir, with_mtime=True)
            p1 = run_cli(["status", "--json", "--series", sp])
            p2 = run_cli(["report", "--json", "--series", sp])
            p3 = run_cli(["next", "--json", "--series", sp])
            after = snapshot(main_dir, with_mtime=True)
            need(p1.returncode == 0 and parse_json_out(p1.stdout), "status --json 失败")
            need(p2.returncode == 0 and parse_json_out(p2.stdout).get("ok") is True, "report --json 失败")
            need(p3.returncode == 0 and parse_json_out(p3.stdout).get("step"), "next --json 失败")
            need(before == after, "status/report/next 写入了文件或改变了 mtime（新增/变更：%r）"
                 % (sorted(set(before) ^ set(after)) or [k for k in before if before.get(k) != after.get(k)][:5],))
            c.note("三命令前后 %d 个文件内容与 mtime 均一致" % len(before))

        with R.case("10.3", "改一集 film.json 后 publish 状态变 stale；恢复后重新验收并刷新发布物料") as c:
            fp = os.path.join(main_dir, "episodes", "ep01", "film.json")
            orig = read_bytes(fp)
            f1 = load_json(fp)
            f1["lines"][0]["text"] = f1["lines"][0]["text"] + "啊"
            write_json(fp, f1)
            rc_st, st, _ = run_json(["status", "--json", "--series", sp])
            rc_rep, rep, _ = run_json(["report", "--json", "--series", sp])
            rc_nx, nx, _ = run_json(["next", "--json", "--series", sp])
            need(rc_st == 0 and st.get("publish", {}).get("status") == "stale", "改 film 后 status.publish 应为 stale：%r" % st.get("publish"))
            need(rc_rep == 0 and rep.get("publish", {}).get("status") == "stale", "改 film 后 report.publish 应为 stale：%r" % rep.get("publish"))
            need(rc_nx == 0 and nx.get("step") in ("plan", "render"), "改 film 后 next 应报 plan/render，实际 %r" % nx.get("step"))
            write_bytes(fp, orig)
            rc, data, p = run_json(["plan", "--json", "--series", sp])
            need(rc == 0, "恢复 film 后 plan 失败：%s" % (p.stderr or "")[:200])
            refresh_inputs(main_dir, load_json(sp))
            # 只改 series.json 的 publish.description（不影响锚点/设计/有效剧本），验证 next 直接指向 publish 过期
            sdoc = load_json(sp)
            old_desc = sdoc["publish"].get("description", "")
            sdoc["publish"]["description"] = old_desc + "（自测刷新）"
            write_json(sp, sdoc)
            rc, st2, _ = run_json(["status", "--json", "--series", sp])
            need(st2.get("publish", {}).get("status") == "stale", "改 series.json 后 publish 仍应 stale")
            rc, nx2, _ = run_json(["next", "--json", "--series", sp])
            need(nx2.get("step") == "verify", "改 series.json 后 next 应先报 verify，实际 %r" % nx2.get("step"))
            rc, data, p = verify_cmd(["--strict", "--full-qa"])
            need(rc == 0, "改 description 后 verify 未通过：%s" % (p.stdout or "")[:300])
            # 改 description 后快照变：旧回执必须判 stale，不能沿用
            rc, stx, _ = run_json(["status", "--json", "--series", sp])
            need((stx.get("reviewReceipt") or {}).get("status") == "stale",
                 "快照变化后旧回执应 stale，实际 %r" % ((stx.get("reviewReceipt") or {}).get("status"),))
            rc, nx3, _ = run_json(["next", "--json", "--series", sp])
            need(nx3.get("step") == "publish", "verify 后 next 应报 publish（发布物料过期），实际 %r（why=%s）"
                 % (nx3.get("step"), nx3.get("why")))
            need("发布" in str(nx3.get("why") or "") or "过期" in str(nx3.get("why") or ""),
                 "next 未说明发布物料过期：%r" % nx3.get("why"))
            if PIL_OK:
                rc, data, p = run_json(["publish", "--json", "--series", sp])
            else:
                rc, data, p = run_json(["publish", "--no-cover", "--json", "--series", sp])
            need(rc == 0, "重新 publish 失败：%s" % (p.stderr or "")[:200])
            rc, nx4, _ = run_json(["next", "--json", "--series", sp])
            need(nx4.get("step") == "review" and (nx4.get("reviewReceipt") or {}).get("status") == "stale",
                 "刷新 publish 后旧回执应使 next 停在 review/stale，实际 %r" % nx4.get("step"))
            gates103 = load_json(os.path.join(main_dir, "series", "gates.json"))
            _write_test_receipt(gates103["snapshotHash"], gates103["anchorHash"])
            rc, nx4b, _ = run_json(["next", "--json", "--series", sp])
            need(nx4b.get("step") == "done", "写新快照回执后 next 应为 done，实际 %r" % nx4b.get("step"))
            c.note("film 变更 → stale；description 变更 → next=verify → publish；旧回执 stale；重写当前快照回执后 done")

        with R.case("9.4", "终检回执状态机：incomplete / stale / unbound / missing / complete 与 next/report 联动") as c:
            gates94 = load_json(os.path.join(main_dir, "series", "gates.json"))
            snap94, anch94 = gates94["snapshotHash"], gates94["anchorHash"]
            # (a) X1 写「无法验证」但证据留空 -> incomplete
            _write_test_receipt(snap94, anch94, x1="无法验证", x1_evidence="")
            rc, st94, _ = run_json(["status", "--json", "--series", sp])
            need((st94.get("reviewReceipt") or {}).get("status") == "incomplete",
                 "X1 无法验证且无证据应为 incomplete：%r" % (st94.get("reviewReceipt") or {}).get("status"))
            rc, nx94, _ = run_json(["next", "--json", "--series", sp])
            need(nx94.get("step") == "review", "incomplete 回执时 next 应为 review，实际 %r" % nx94.get("step"))
            rc, rep94, _ = run_json(["report", "--json", "--series", sp])
            need(rep94.get("reviewReceipt", {}).get("status") == "incomplete", "report.reviewReceipt 应为 incomplete")
            # (b) 结论写需修订 -> 不能 complete
            _write_test_receipt(snap94, anch94, conclusion="- 结论：需修订后再审（原因：音画有瑕疵）")
            rc, st94, _ = run_json(["status", "--json", "--series", sp])
            need((st94.get("reviewReceipt") or {}).get("status") == "incomplete",
                 "结论为需修订时应为 incomplete：%r" % (st94.get("reviewReceipt") or {}).get("status"))
            # (c) 绑定错误快照 -> stale
            _write_test_receipt("0000000000000000", anch94)
            rc, st94, _ = run_json(["status", "--json", "--series", sp])
            need((st94.get("reviewReceipt") or {}).get("status") == "stale",
                 "快照哈希不符应为 stale：%r" % (st94.get("reviewReceipt") or {}).get("status"))
            # (d) 占位符未删 -> unbound（视为模板尚未填写；优先于清单完整性）
            rvp = os.path.join(main_dir, "series", "review", "REVIEW.md")
            with open(rvp, "w", encoding="utf-8") as fh:
                fh.write(_receipt_text(snap94, anch94, extra="\n- 备注：<未填写的占位符>"))
            rc, st94, _ = run_json(["status", "--json", "--series", sp])
            need((st94.get("reviewReceipt") or {}).get("status") == "unbound",
                 "残留 <...> 占位符应为 unbound：%r" % (st94.get("reviewReceipt") or {}).get("status"))
            # (e) 模板未填（无哈希）-> unbound；缺文件 -> missing
            tplp = os.path.join(main_dir, "series", "review", "REVIEW.template.md")
            need(os.path.isfile(tplp), "缺少 REVIEW.template.md")
            shutil.copyfile(tplp, rvp)
            rc, st94, _ = run_json(["status", "--json", "--series", sp])
            need((st94.get("reviewReceipt") or {}).get("status") == "unbound",
                 "未填写的模板应为 unbound：%r" % (st94.get("reviewReceipt") or {}).get("status"))
            os.remove(rvp)
            rc, st94, _ = run_json(["status", "--json", "--series", sp])
            need((st94.get("reviewReceipt") or {}).get("status") == "missing",
                 "缺 REVIEW.md 应为 missing：%r" % (st94.get("reviewReceipt") or {}).get("status"))
            # (e2) 从真实模板原样填写（保留尾注）后必须能 complete（防尾注里的占位符字样误判 unbound）
            tpl_txt = open(tplp, encoding="utf-8").read()
            filled = (tpl_txt.replace("<name or clean-context>", "selftest")
                            .replace("<YYYY-MM-DD>", "2026-12-28")
                            .replace("<✓/✗/无法验证>", "✓")
                            .replace("<集 id + 帧文件名或报告行>", "自测占位")
                            .replace("<帧文件名或报告行>", "自测占位")
                            .replace("<无 / 列出问题与证据>", "无（自测占位）")
                            .replace("<通过交付 | 需修订后再审（原因：...）>", "通过交付")
                            .replace("- [ ] ", "- [x] "))
            with open(rvp, "w", encoding="utf-8") as fh:
                fh.write(filled)
            rc, st94, _ = run_json(["status", "--json", "--series", sp])
            need((st94.get("reviewReceipt") or {}).get("status") == "complete",
                 "按真实模板填写后应为 complete：%r（%s）"
                 % ((st94.get("reviewReceipt") or {}).get("status"), (st94.get("reviewReceipt") or {}).get("reason")))
            # (f) 写入完整有效回执 -> complete，next=done
            _write_test_receipt(snap94, anch94)
            rc, nx94, _ = run_json(["next", "--json", "--series", sp])
            need(nx94.get("step") == "done" and (nx94.get("reviewReceipt") or {}).get("status") == "complete",
                 "有效回执应为 complete 且 next=done：step=%r receipt=%r"
                 % (nx94.get("step"), (nx94.get("reviewReceipt") or {}).get("status")))
            c.note("incomplete（无证据/需修订/占位符）→ stale → unbound → missing → complete/done")

        # ------------------------------------------------------------ 9 review（带 stills）
        with R.case("9.2", "PIL 可用时放 work/stills 后 verify --review 生成评审包/帧/联系表") as c:
            if not PIL_OK:
                c.skip("缺 Pillow，无法生成 work/stills 测试帧")
            else:
                spath = os.path.join(main_dir, "episodes", "ep01", "work", "stills", "review-check.png")
                os.makedirs(os.path.dirname(spath), exist_ok=True)
                Image.new("RGB", (64, 36), (30, 80, 160)).save(spath)
                rc, data, p = verify_cmd(["--strict", "--full-qa", "--review"])
                need(rc == 0 and data.get("passed") is True, "带 stills 的 verify --review 未通过：%s" % (p.stdout or "")[:400])
                rv = data.get("review") or {}
                need(rv.get("ok") is True and rv.get("frames") == 1, "review 结果不符：%r" % (rv,))
                need(set(rv.get("framesMissing") or []) == {"ep02", "ep03"}, "缺帧应仅剩 ep02/ep03：%r" % (rv.get("framesMissing"),))
                rvdir = os.path.join(main_dir, "series", "review")
                for name in ("PACKET.md", "packet.json", "_sheet.png"):
                    need(os.path.isfile(os.path.join(rvdir, name)), "缺评审包产物 %s" % name)
                pk = load_json(os.path.join(rvdir, "packet.json"))
                ep1 = next(e for e in pk["episodes"] if e["id"] == "ep01")
                need(ep1.get("frameSource") == "reuse" and len(ep1.get("frames") or []) == 1,
                     "ep01 未复用 stills 帧：%r" % ep1)
                fr = ep1["frames"][0]
                need(os.path.isfile(os.path.join(main_dir, fr)) and os.path.basename(fr).startswith("ep01_01_"),
                     "评审帧未复制到 frames/：%r" % fr)
                txt = open(os.path.join(rvdir, "PACKET.md"), encoding="utf-8").read()
                need(fr in txt, "PACKET.md 未列出 ep01 评审帧")
                c.note("ep01 复用 stills 帧；framesMissing=%r" % (rv.get("framesMissing"),))

        # ------------------------------------------------------------ 6 锚点变更传播
        with R.case("6.1", "重新 propose/confirm 另一候选：备份旧锚点、style 切换、publish 过期") as c:
            old_hash = saved["anchor_b"]
            rc, data, p = run_json(["propose", "--n", "2", "--seed", "777", "--no-preview", "--json", "--series", sp])
            need(rc == 0 and data.get("ok"), "重 propose 失败：%s" % (p.stderr or "")[:300])
            cands = data.get("candidates") or []
            pick = next((x for x in cands if x.get("anchorHash") != old_hash), None)
            need(pick is not None, "新 seed 下没有 anchorHash 不同的候选")
            rc, data, p = run_json(["confirm", "--candidate", pick["id"], "--json", "--series", sp])
            need(rc == 0 and data.get("ok"), "confirm 新候选失败：%s" % (p.stderr or "")[:300])
            new_hash = data["anchorHash"]
            need(new_hash != old_hash, "新锚点 hash 未变化")
            need(data.get("backup") and os.path.isfile(os.path.join(main_dir, data["backup"])),
                 "confirm 切换未备份旧锚点：%r" % data.get("backup"))
            old_st = load_json(os.path.join(main_dir, data["backup"]))
            need(old_st.get("anchorHash") == old_hash, "备份的旧锚点 hash 不符")
            st = load_json(os.path.join(main_dir, "series", "style.json"))
            need(st.get("anchorHash") == new_hash and st.get("candidate") == pick["id"], "style.json 未切到新锚点")
            saved["anchor_new"] = new_hash
            saved["style"] = st
            rc, stj, _ = run_json(["status", "--json", "--series", sp])
            need(rc == 0 and stj.get("publish", {}).get("status") == "stale", "锚点变更后 publish 应 stale：%r" % stj.get("publish"))
            c.note("旧 %s → 新 %s（候选 %s）；备份 %s" % (old_hash, new_hash, pick["id"], data.get("backup")))

        with R.case("6.2", "锚点变更后未重新 plan：next 报 plan，verify 因 S1 fail 阻断") as c:
            rc, nx, p = run_json(["next", "--json", "--series", sp])
            need(rc == 0, "next 失败")
            need(nx.get("step") == "plan", "锚点变更未 plan 时 next 应为 plan，实际 %r（why=%s）" % (nx.get("step"), nx.get("why")))
            rc, data, p = verify_cmd([])
            need(rc == 1, "锚点变更未 plan 时 verify 应返回 1，实际 %s" % rc)
            gm = episodes_map(data)
            need(gm.get("S1", {}).get("status") == "fail", "S1 应为 fail：%r" % (gm.get("S1"),))
            need("不一致" in canon(gm.get("S1")) or "锚点" in canon(gm.get("S1")), "S1 未说明锚点/派生不一致")
            c.note("next=plan；verify S1 fail（rc=1）")

        with R.case("6.3", "重跑 plan + 刷新输入指纹后 verify --strict --full-qa 恢复全绿") as c:
            rc, data, p = run_json(["plan", "--json", "--series", sp])
            need(rc == 0 and data.get("ok"), "锚点变更后 plan 失败：%s" % (p.stderr or "")[:300])
            need(data.get("anchorHash") == saved["anchor_new"], "plan 未绑定新锚点")
            refresh_inputs(main_dir, load_json(sp))
            rc, data, p = verify_cmd(["--strict", "--full-qa"])
            need(rc == 0 and data.get("passed") is True, "重跑 plan 后 verify 未恢复：%s" % (p.stdout or "")[:400])
            need(data.get("counts") == {"pass": 5, "fail": 0, "skipped": 0}, "counts 不符：%r" % (data.get("counts"),))
            need(data.get("anchorHash") == saved["anchor_new"], "verify 锚点不是新锚点")
            gm = episodes_map(data)
            need(gm.get("S1", {}).get("status") == "pass", "恢复后 S1 应 pass")
            rc, nx, _ = run_json(["next", "--json", "--series", sp])
            need(nx.get("step") == "publish", "恢复验收后 next 应报 publish（发布物料已过期），实际 %r" % nx.get("step"))
            c.note("verify 全绿；next=publish")

        # ------------------------------------------------------------ 11 add/remove/reorder
        with R.case("11.1", "独立合集 add：生成骨架、重排 order 连续、plan 后 seed 重派生") as c:
            p = run_cli(["new", "--title", "操作测试", "--episodes", "2", "--brief", "深蓝配色的科技解说", "--dir", ops_dir])
            need(p.returncode == 0, "ops new 失败：%s" % (p.stderr or "")[:200])
            osp = os.path.join(ops_dir, "series.json")
            rc, data, p = run_json(["propose", "--n", "2", "--seed", "11", "--no-preview", "--json", "--series", osp])
            need(rc == 0, "ops propose 失败：%s" % (p.stderr or "")[:200])
            rc, data, p = run_json(["confirm", "--candidate", "A", "--json", "--series", osp])
            need(rc == 0, "ops confirm 失败：%s" % (p.stderr or "")[:200])
            rc, data, p = run_json(["plan", "--json", "--series", osp])
            need(rc == 0, "ops plan 失败：%s" % (p.stderr or "")[:200])
            ast_style = load_json(os.path.join(ops_dir, "series", "style.json"))
            aseed = ast_style["design"]["audio"]["music"]["seed"]
            saved["ops_aseed"] = aseed
            p = run_cli(["add", "--id", "ep03", "--title", "第三集", "--series", osp])
            need(p.returncode == 0, "add 失败：%s" % (p.stderr or "")[:200])
            od = load_json(osp)
            need([e["id"] for e in sorted(od["episodes"], key=lambda e: e["order"])] == ["ep01", "ep02", "ep03"],
                 "add 后集序不符")
            need([e["order"] for e in sorted(od["episodes"], key=lambda e: e["order"])] == [1, 2, 3], "add 后 order 不连续")
            f3 = os.path.join(ops_dir, "episodes", "ep03", "film.json")
            need(os.path.isfile(f3) and "TODO" in open(f3, encoding="utf-8").read(), "add 未生成 ep03 骨架")
            rc, data, p = run_json(["plan", "--json", "--series", osp])
            need(rc == 0, "add 后 plan 失败：%s" % (p.stderr or "")[:200])
            for eid, off in (("ep01", 0), ("ep02", 1), ("ep03", 2)):
                d = load_json(os.path.join(ops_dir, "episodes", eid, "work", "design.json"))
                seed = d["audio"]["music"]["seed"]
                need(seed == aseed + off, "add 后 %s seed=%r 应为 %r" % (eid, seed, aseed + off))
            c.note("ep03 骨架已生成并可 plan；seed 按 order 派生")

        with R.case("11.1b", "add --insert-after ep01 真正插入到 ep01 之后（缺陷回归）") as c:
            ops2 = os.path.join(tmp, "ops2")
            p = run_cli(["new", "--title", "插入测试", "--episodes", "3", "--dir", ops2])
            need(p.returncode == 0, "ops2 new 失败：%s" % (p.stderr or "")[:200])
            osp2 = os.path.join(ops2, "series.json")
            p = run_cli(["add", "--id", "ep99", "--title", "插入集", "--insert-after", "ep01", "--series", osp2])
            need(p.returncode == 0, "insert-after add 失败：%s" % (p.stderr or "")[:200])
            od = load_json(osp2)
            seq = [e["id"] for e in sorted(od["episodes"], key=lambda e: e["order"])]
            need(seq == ["ep01", "ep99", "ep02", "ep03"], "insert-after 后集序不符：%r" % seq)
            need([e["order"] for e in sorted(od["episodes"], key=lambda e: e["order"])] == [1, 2, 3, 4],
                 "insert-after 后 order 不连续")
            f99 = os.path.join(ops2, "episodes", "ep99", "film.json")
            need(os.path.isfile(f99), "insert-after 未生成 ep99 骨架")
            c.note("顺序 ep01→ep99→ep02→ep03")

        with R.case("11.2", "reorder 重排 ep03,ep01,ep02：order 连续，plan 后 seed 重派生") as c:
            osp = os.path.join(ops_dir, "series.json")
            p = run_cli(["reorder", "--series", osp, "ep03,ep01,ep02"])
            need(p.returncode == 0, "reorder 失败：%s" % (p.stderr or "")[:200])
            od = load_json(osp)
            seq = [e["id"] for e in sorted(od["episodes"], key=lambda e: e["order"])]
            need(seq == ["ep03", "ep01", "ep02"], "重排后顺序不符：%r" % seq)
            need([e["order"] for e in sorted(od["episodes"], key=lambda e: e["order"])] == [1, 2, 3], "重排后 order 不连续")
            rc, data, p = run_json(["plan", "--json", "--series", osp])
            need(rc == 0, "reorder 后 plan 失败：%s" % (p.stderr or "")[:200])
            aseed = saved["ops_aseed"]
            for eid, off in (("ep03", 0), ("ep01", 1), ("ep02", 2)):
                d = load_json(os.path.join(ops_dir, "episodes", eid, "work", "design.json"))
                seed = d["audio"]["music"]["seed"]
                need(seed == aseed + off, "reorder 后 %s seed=%r 应为 %r" % (eid, seed, aseed + off))
            p = run_cli(["reorder", "--series", osp, "ep01"])
            need(p.returncode == 2, "缺集的 reorder 应退出 2，实际 %s" % p.returncode)
            c.note("新顺序 ep03→ep01→ep02；seed 重派生正确")

        with R.case("11.3", "remove 不删盘：移出 ep02 后其文件保留，剩余集 order 连续且 plan 重派生") as c:
            osp = os.path.join(ops_dir, "series.json")
            ep2_files = [os.path.join(ops_dir, "episodes", "ep02", "film.json"),
                         os.path.join(ops_dir, "episodes", "ep02", "work", "design.json")]
            for f in ep2_files:
                need(os.path.isfile(f), "remove 前应存在的文件缺失：%s" % f)
            p = run_cli(["remove", "--id", "ep02", "--series", osp])
            need(p.returncode == 0, "remove 失败：%s" % (p.stderr or "")[:200])
            od = load_json(osp)
            seq = [e["id"] for e in sorted(od["episodes"], key=lambda e: e["order"])]
            need(seq == ["ep03", "ep01"], "remove 后剩余集序不符：%r" % seq)
            need([e["order"] for e in sorted(od["episodes"], key=lambda e: e["order"])] == [1, 2], "remove 后 order 不连续")
            for f in ep2_files:
                need(os.path.isfile(f), "remove 删除了磁盘文件（不应删盘）：%s" % f)
            rc, data, p = run_json(["plan", "--json", "--series", osp])
            need(rc == 0, "remove 后 plan 失败：%s" % (p.stderr or "")[:200])
            aseed = saved["ops_aseed"]
            for eid, off in (("ep03", 0), ("ep01", 1)):
                d = load_json(os.path.join(ops_dir, "episodes", eid, "work", "design.json"))
                seed = d["audio"]["music"]["seed"]
                need(seed == aseed + off, "remove 后 %s seed=%r 应为 %r" % (eid, seed, aseed + off))
            p = run_cli(["remove", "--id", "nope", "--series", osp])
            need(p.returncode == 2, "移除不存在集应退出 2，实际 %s" % p.returncode)
            c.note("ep02 文件仍在磁盘；剩余 ep03/ep01 连续，seed 重派生正确")

        # ------------------------------------------------------------ 12 常量 / 契约 / 文档
        with R.case("9.5", "重跑 verify --review 只清理本工具生成的评审帧，用户自放帧/文件保留并记录在 packet.preservedFrames") as c:
            rvdir = os.path.join(main_dir, "series", "review")
            fdir = os.path.join(rvdir, "frames", "ep01")
            os.makedirs(fdir, exist_ok=True)
            user_png = os.path.join(fdir, "user-keep.png")
            user_txt = os.path.join(rvdir, "frames", "notes.txt")
            if os.path.isfile(user_png):
                os.remove(user_png)
            with open(user_png, "wb") as fh:
                fh.write(b"USER-PNG-SENTINEL")
            with open(user_txt, "w", encoding="utf-8") as fh:
                fh.write("user notes")
            vrc, vdata, vp = verify_cmd(["--strict", "--full-qa", "--review"])
            need(vrc == 0, "重跑 verify --review 失败：%s" % (vp.stdout or "")[:300])
            need(os.path.isfile(user_png) and os.path.isfile(user_txt), "用户自放文件被误删")
            need(open(user_png, "rb").read() == b"USER-PNG-SENTINEL", "用户自放 PNG 内容被改写")
            pk = load_json(os.path.join(rvdir, "packet.json"))
            pres = pk.get("preservedFrames") or []
            need(any(p.endswith("user-keep.png") for p in pres) and any(p.endswith("notes.txt") for p in pres),
                 "preservedFrames 未列出用户文件：%r" % pres)
            # 本工具生成的帧仍被纳入 generatedFrames，且产物中没有把用户文件混入机读证据
            gen = pk.get("generatedFrames") or []
            need(all("user-keep" not in g and "notes.txt" not in g for g in gen), "用户文件被混入 generatedFrames：%r" % gen)
            # 再跑一次：上一次生成帧应被替换（不累积），用户文件继续保留
            prev_gen = set(gen)
            vrc, vdata, vp = verify_cmd(["--strict", "--full-qa", "--review"])
            need(vrc == 0, "第二次 verify --review 失败：%s" % (vp.stdout or "")[:300])
            pk2 = load_json(os.path.join(rvdir, "packet.json"))
            gen2 = set(pk2.get("generatedFrames") or [])
            for oldf in (prev_gen - gen2):
                need(not os.path.isfile(os.path.join(main_dir, oldf)), "旧生成帧未被清理：%r" % oldf)
            need(os.path.isfile(user_png) and os.path.isfile(user_txt), "第二次重跑误删用户文件")
            # 清理测试用用户文件后恢复
            os.remove(user_png)
            os.remove(user_txt)
            vrc, vdata, vp = verify_cmd(["--strict", "--full-qa", "--review"])
            need(vrc == 0, "清理用户文件复验失败：%s" % (vp.stdout or "")[:300])
            pk3 = load_json(os.path.join(rvdir, "packet.json"))
            need(not (pk3.get("preservedFrames") or []), "清理后 preservedFrames 应为空：%r" % pk3.get("preservedFrames"))
            c.note("用户 frames/ep01/user-keep.png 与 notes.txt 保留并记录；旧生成帧被清理")

        with R.case("12.1", "series.VIDEO_SIZES / FPSES 与 designkit.SIZES / FPSES 一致") as c:
            def _lit(path, names):
                tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
                out = {}
                for node in tree.body:
                    if isinstance(node, ast.Assign):
                        for t in node.targets:
                            if isinstance(t, ast.Name) and t.id in names:
                                out[t.id] = ast.literal_eval(node.value)
                return out
            sv = _lit(SERIES_PY, {"VIDEO_SIZES", "FPSES"})
            dv = _lit(os.path.join(SCRIPTS, "designkit.py"), {"SIZES", "FPSES"})
            flat = []
            for layout in ("landscape", "portrait"):
                for w, h in sv["VIDEO_SIZES"][layout]:
                    flat.append("%dx%d" % (w, h))
            need(sorted(flat) == sorted(dv["SIZES"]), "VIDEO_SIZES 与 designkit.SIZES 不一致：%r vs %r" % (flat, dv["SIZES"]))
            need(tuple(sv["FPSES"]) == tuple(dv["FPSES"]), "FPSES 不一致：%r vs %r" % (sv["FPSES"], dv["FPSES"]))
            c.note("VIDEO_SIZES=%d 档 / FPSES=%r 两侧一致" % (len(flat), sv["FPSES"]))

        with R.case("12.2", "series.schema.json 字段与 validate_series / _default_qa / _default_templates 对齐") as c:
            schema = load_series_schema()
            new_doc = load_json(saved["series_path"])
            muts = {
                "new": new_doc,
                "bad_level": dict(new_doc, level="turbo"),
                "bad_fps": dict(new_doc, format=dict(new_doc["format"], video={"width": 1920, "height": 1080, "fps": 45})),
                "layout_mismatch": dict(new_doc, format=dict(new_doc["format"], layout="portrait")),
                "unknown_key": dict(new_doc, bogus=1),
                "empty_episodes": dict(new_doc, episodes=[]),
            }
            consts = series_constants_and_validate(new_doc, muts)
            need(consts["validate"]["new"] == [], "validate_series 拒绝 new 产物")
            for k in ("bad_level", "bad_fps", "layout_mismatch", "unknown_key", "empty_episodes"):
                need(len(consts["validate"][k]) > 0, "validate_series 未拒绝非法样例 %s" % k)
            props = schema["properties"]
            for k in consts["TOP_KEYS"]:
                if k.startswith("_"):
                    need("^_" in (schema.get("patternProperties") or {}), "schema 未豁免下划线扩展键 %s" % k)
                else:
                    need(k in props, "schema 缺顶层键 %s" % k)
            need(schema.get("additionalProperties") is False, "schema 顶层 additionalProperties 应为 false")
            fmt_props = props["format"]["properties"]
            for k in consts["FORMAT_KEYS"]:
                if not k.startswith("_"):
                    need(k in fmt_props, "schema.format 缺键 %s" % k)
            for k in consts["VIDEO_KEYS"]:
                need(k in schema["definitions"]["videoLandscape"]["properties"], "schema.video 缺键 %s" % k)
            need(set(props["qa"]["properties"].keys()) == set(consts["qa_keys"]),
                 "schema.qa 键集合与 _default_qa 不一致：%r vs %r" % (sorted(props["qa"]["properties"]), sorted(consts["qa_keys"])))
            intro_keys = set(consts["TEMPLATE_INTRO_KEYS"]) - {"_comment"}
            outro_keys = set(consts["TEMPLATE_OUTRO_KEYS"]) - {"_comment"}
            need(set(props["templates"]["properties"]["intro"]["properties"].keys()) == intro_keys,
                 "schema.templates.intro 键集合不符")
            need(set(props["templates"]["properties"]["outro"]["properties"].keys()) == outro_keys,
                 "schema.templates.outro 键集合不符")
            ep_props = set(props["episodes"]["items"]["properties"].keys())
            need(ep_props == set(consts["EP_KEYS"]) - {"_comment"},
                 "schema.episodes[] 键集合不符：%r vs %r" % (sorted(ep_props), sorted(set(consts["EP_KEYS"]) - {"_comment"})))
            need(set(props["episodes"]["items"]["required"]) == {"id", "order", "title"}, "schema.episodes[] required 不符")
            need(set(props["publish"]["properties"].keys()) == set(consts["PUBLISH_KEYS"]) - {"_comment"},
                 "schema.publish 键集合不符")
            need(set(props["level"]["enum"]) == set(consts["LEVELS"]), "schema.level enum 不符")
            need(set(schema["required"]) == {"schema", "id", "title", "level", "format", "episodes"},
                 "schema.required 与 validate_series 必填不一致：%r" % (schema.get("required"),))
            if JSONSCHEMA_OK:
                Draft7Validator.check_schema(schema)
                base = dict(new_doc, templates=consts["templates_default"])
                errs = schema_errors(Draft7Validator(schema), base)
                need(not errs, "默认模板注入后 schema 拒绝：%s" % "；".join(errs[:5]))
                for k in ("bad_level", "bad_fps", "layout_mismatch", "unknown_key", "empty_episodes"):
                    need(bool(schema_errors(Draft7Validator(schema), muts[k])), "schema 未拒绝非法样例 %s" % k)
            c.note("顶层/format/video/qa(%d 键)/templates/publish/episodes 全部对齐" % len(consts["qa_keys"]))

        with R.case("12.3", "series-style.schema.json 校验 confirm 产物（style.json）") as c:
            schema = load_style_schema()
            need(str(schema.get("$schema", "")).startswith("http"), "series-style $schema 不是 http 开头")
            need(schema["$id"].endswith("/schemas/series-style.schema.json"), "$id 不符")
            props = schema["properties"]
            for k in ("schema", "id", "anchorHash", "confirmedAt", "confirmedBy", "candidate", "proposalRev",
                      "level", "format", "design", "briefText", "unmatched"):
                need(k in props, "series-style.schema 缺字段 %s" % k)
            for k in ("schema", "id", "anchorHash", "level", "format", "design"):
                need(k in (schema.get("required") or []), "series-style.schema required 缺 %s" % k)
            design_def = schema["definitions"]["design"]
            ds = load_json(os.path.join(SCHEMAS, "design.schema.json"))
            need(set(design_def.get("required") or []) == set(ds.get("required") or []), "design 必填与 design.schema.json 不一致")
            need(set(design_def.get("properties", {}).keys()) == set(ds.get("properties", {}).keys()),
                 "design 字段集合与 design.schema.json 不一致")
            if JSONSCHEMA_OK:
                Draft7Validator.check_schema(schema)
                style = load_json(os.path.join(main_dir, "series", "style.json"))
                errs = schema_errors(Draft7Validator(schema), style)
                need(not errs, "当前 style.json 未过 series-style.schema：%s" % "；".join(errs[:5]))
            else:
                c.note("缺 jsonschema，仅做字段集合/必填检查")
            c.note("design 字段与 design.schema.json 同步；style.json 校验通过")

        with R.case("12.4", "可选提示：README 文件结构块是否已列出新增 schema 与 selftest") as c:
            missing = []
            if os.path.isfile(README):
                txt = open(README, encoding="utf-8").read()
                block, inside = "", False
                for line in txt.splitlines():
                    if line.strip().startswith(TICK3):
                        inside = not inside
                        continue
                    if inside:
                        block += line + "\n"
                for rel in ("schemas/series.schema.json", "schemas/series-style.schema.json", "tools/series_selftest.py"):
                    if rel not in block:
                        missing.append(rel)
            else:
                missing.append("README.md")
            if missing:
                c.skip("README 文件结构块尚未列出（文档代理待补，不算失败）：%s" % "、".join(missing))
            else:
                c.note("README 已列出 3 个新增文件")

    finally:
        try:
            if os.path.isdir(tmp) and os.path.abspath(tmp).startswith(os.path.abspath(tempfile.gettempdir())):
                shutil.rmtree(tmp, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass
    return R.summary()


if __name__ == "__main__":
    sys.exit(main())
