# -*- coding: utf-8 -*-
"""publishkit.py — 本地 B 站封面 / 简介物料生成（不联网、不上传）。

用法：
  python publishkit.py cover --film film.json --work work --out out/publish [--title "覆盖标题"]
  python publishkit.py kit   --film film.json --work work --out out/publish
  python publishkit.py all   --film film.json --work work --out out/publish

只复用 film.json 的标题/行文本、work/timeline.json 的时间与 work/design.json 的配色；
成片文件不会被改动。

封面字体优先使用工程内随附的 Noto Serif/Sans SC（OFL-1.1），依次查找：
  1) 环境变量 VSTUDIO_COVER_FONT / VSTUDIO_COVER_FONT_SANS；
  2) design.visual.cover.font（字符串路径或 {"serif":..., "sans":...}）；
  3) work 目录及上级目录的 assets/fonts/NotoSerifSC-VF.ttf、NotoSansSC-VF.ttf；
  4) 回退 filmkit 默认字体链（历史行为）。
标题按词/标点边界折行（中英混排不拆词），不再用按字硬切。
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

VERIFY_SCHEMA = 1


class PublishError(ValueError):
    """发布物料输入不合法（缺/坏 film、timeline、章节映射等）——结构化失败，不写伪物料。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = str(code)
        self.message = str(message)

    def as_dict(self):
        return {"ok": False, "error": self.code, "message": self.message}


def _load(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for blk in iter(lambda: fh.read(1 << 20), b""):
                h.update(blk)
    except OSError:
        return ""
    return h.hexdigest()


def _atomic_write_text(path, text):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp = "%s.part-%d" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise
    return path


LINES_NOTE = {
    "draw": "画面由代码逐帧绘制（零素材线），旁白为本地/合成语音，配乐与音效为程序合成或授权素材；具体以片尾与工程素材清单为准。",
    "footage": "画面来自素材剪辑线（footage.json 登记的授权素材与 EDL），旁白为本地/合成语音，配乐与音效为程序合成或授权素材；具体以片尾与工程素材清单为准。",
    "hybrid": "画面来自混合线：素材剪辑打底 + 小面积代码图文叠层（footage.json/overlay.json），旁白为本地/合成语音，配乐与音效为程序合成或授权素材；具体以片尾与工程素材清单为准。",
    "unknown": "画面来源以片尾与工程素材清单为准（未能确认产线：work/intake.json 缺 mode.resolved）；旁白/配乐为程序合成或授权素材。",
}


def _production_line(work):
    """产线 -> draw / footage / hybrid / unknown。优先 work/intake.json 的 mode.resolved；
    读不到就 unknown——绝不默认声称“画面由代码逐帧绘制”。"""
    d = _load(os.path.join(str(work or "work"), "intake.json"), default=None)
    if isinstance(d, dict):
        m = d.get("mode") if isinstance(d.get("mode"), dict) else {}
        resolved = str(m.get("resolved") or "").strip().lower()
        if resolved in ("draw", "footage", "hybrid"):
            return resolved
    return "unknown"


def _strict_film(film_path, title_override=""):
    """读 film.json（或 --film 指定的同契约 JSON）并严格校验 -> (doc, path)。

    缺/坏/无 title/lines 一律抛 PublishError：以前 _load(..., {}) 回落空 dict 会产出
    标题“未命名视频”、简介“画面由代码逐帧绘制”的伪物料（素材线没有 film.json 时尤其误导）。
    """
    if not film_path:
        raise PublishError("film_missing", "没有 film.json：发布物料必须基于真实剧本，不能生成“未命名视频”")
    p = str(film_path)
    if not os.path.isfile(p):
        raise PublishError("film_missing", "找不到 film.json：%s（发布物料必须基于真实剧本；素材线请显式传 --film footage.json）" % p)
    try:
        with open(p, encoding="utf-8") as fh:
            film = json.load(fh)
    except (OSError, ValueError) as exc:
        raise PublishError("film_invalid_json", "film.json 读不了或不是合法 JSON：%s" % str(exc)[:160]) from None
    if not isinstance(film, dict):
        raise PublishError("film_invalid", "film.json 顶层必须是对象")
    if not str(film.get("title") or "").strip() and not str(title_override or "").strip():
        raise PublishError("film_title_missing", "film.json 缺 title（封面会生成“未命名视频”伪物料）")
    lines = film.get("lines")
    if not isinstance(lines, list) or not lines or not any(isinstance(x, dict) for x in lines):
        raise PublishError("film_lines_missing", "film.json 没有可用的 lines[]（发布要点/章节无从提炼）")
    return film, p


def _strict_timeline(work):
    """读 work/timeline.json 并严格校验 -> timeline dict。缺/坏/total 非正数一律抛错。"""
    p = os.path.join(str(work or "work"), "timeline.json")
    if not os.path.isfile(p):
        raise PublishError("timeline_missing", "找不到 %s：没有实测时长/场景起点，不能产出 00:00 的假章节" % p)
    try:
        with open(p, encoding="utf-8") as fh:
            tl = json.load(fh)
    except (OSError, ValueError) as exc:
        raise PublishError("timeline_invalid_json", "timeline.json 读不了或不是合法 JSON：%s" % str(exc)[:160]) from None
    if not isinstance(tl, dict):
        raise PublishError("timeline_invalid", "timeline.json 顶层必须是对象")
    try:
        total = float(tl.get("total"))
    except (TypeError, ValueError):
        total = 0.0
    if not math.isfinite(total) or total <= 0:
        raise PublishError("timeline_total_invalid", "timeline.json 的 total=%r 不是正数：时长不可信" % (tl.get("total"),))
    rows_key = "scenes" if isinstance(tl.get("scenes"), list) else "lines"
    rows = tl.get(rows_key)
    if rows is None or not isinstance(rows, list):
        raise PublishError("timeline_invalid", "timeline.json 缺 scenes/lines 数组：章节起点无从核对")
    return tl


def _start_by_id(timeline):
    """timeline 场景/句子 id -> start（写实线 scenes[] 与素材线 lines[] 两种形态）。"""
    rows = timeline.get("scenes") if isinstance(timeline.get("scenes"), list) else timeline.get("lines")
    out = {}
    for sc in rows or []:
        if not isinstance(sc, dict) or sc.get("id") is None:
            continue
        st = sc.get("start")
        if isinstance(st, bool) or not isinstance(st, (int, float)) or not math.isfinite(float(st)) or float(st) < 0:
            continue
        out[str(sc.get("id"))] = float(st)
    return out


def _verification(film_path, work, film, timeline, line, chapters):
    tl_path = os.path.join(str(work or "work"), "timeline.json")
    return {"schema": VERIFY_SCHEMA, "filmSha256": _sha256_file(film_path),
            "timelineSha256": _sha256_file(tl_path), "line": line,
            "title": str(film.get("title") or ""),
            "duration_seconds": round(float(timeline.get("total")), 2),
            "chapter_count": len(chapters)}


def verify_kit(film_path, work, out_dir):
    """核对已有 bilibili-publish.json 是否对应当前 film/timeline -> dict(state, stale, reason)。

    state: verified（与当前材料一致）/ stale（verification 与当前材料不一致或清单不合法）/
    unverified（旧版/外部产物或非 JSON，无法核对）。文件缺失由调用方先查。"""
    p = os.path.join(str(out_dir), "bilibili-publish.json")
    try:
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        return {"state": "unverified", "stale": [], "reason": "bilibili-publish.json 不是可解析 JSON：%s" % str(exc)[:120]}
    if not isinstance(doc, dict) or doc.get("ok") is not True or doc.get("kind") != "kit":
        return {"state": "stale", "stale": ["bilibili-publish.json(ok/kind 不合法)"],
                "reason": "发布文案清单自报非 ok 或结构不对"}
    v = doc.get("verification")
    if not isinstance(v, dict):
        return {"state": "unverified", "stale": [],
                "reason": "旧版/外部发布物料没有 verification 块（无法核对与当前 film/timeline 一致）"}
    if not film_path or not os.path.isfile(str(film_path)):
        return {"state": "stale", "stale": ["film.json(缺失，无法核对发布物料)"],
                "reason": "找不到当前 film.json，发布文案不可验证（%s）" % film_path}
    tl_path = os.path.join(str(work or "work"), "timeline.json")
    stale = []
    if v.get("filmSha256") != _sha256_file(film_path):
        stale.append("bilibili-publish.json(film 已变化)")
    if not os.path.isfile(tl_path) or v.get("timelineSha256") != _sha256_file(tl_path):
        stale.append("bilibili-publish.json(timeline 已变化/缺失)")
    try:
        cur_total = round(float((_load(tl_path, {}) or {}).get("total")), 2)
    except (TypeError, ValueError):
        cur_total = None
    if cur_total != v.get("duration_seconds"):
        stale.append("bilibili-publish.json(duration 与 timeline 不一致)")
    if stale:
        return {"state": "stale", "stale": stale,
                "reason": "发布物料生成后 film/timeline 已变化，需重跑 make publish-kit + cover：%s" % "；".join(stale)}
    return {"state": "verified", "stale": [], "reason": ""}


def _hex(c, default):
    if isinstance(c, str) and c.startswith("#"):
        return c
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        return "#%02x%02x%02x" % tuple(int(max(0, min(255, v))) for v in c[:3])
    return default


def _palette(design):
    vis = design.get("visual") if isinstance(design, dict) else {}
    pal = (vis or {}).get("palette") if isinstance(vis, dict) else {}
    if not isinstance(pal, dict):
        pal = {}
    bg = _hex(pal.get("bg"), "#0d1117")
    ink = _hex(pal.get("ink"), "#f2f5f7")
    accent = _hex(pal.get("accent"), "#4ea1ff")
    accent2 = _hex(pal.get("accent2"), "#ffb454")
    muted = _hex(pal.get("muted"), "#9aa7b4")
    return bg, ink, accent, accent2, muted


def _rgb(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- 字体与折行
def _cover_font_paths(work, design=None, override=None):
    """返回 {"serif": path|None, "sans": path|None}。缺字体不报错，回退 filmkit 默认链。"""
    out = {"serif": None, "sans": None}
    env = {"serif": os.environ.get("VSTUDIO_COVER_FONT") or "",
           "sans": os.environ.get("VSTUDIO_COVER_FONT_SANS") or os.environ.get("VSTUDIO_COVER_FONT") or ""}
    vis = (design or {}).get("visual") if isinstance(design, dict) else {}
    cfg = ((vis or {}).get("cover") or {}).get("font") if isinstance(vis, dict) else None
    if isinstance(cfg, str):
        cfg = {"serif": cfg, "sans": cfg}
    if not isinstance(cfg, dict):
        cfg = {}
    if override:
        cfg = dict(cfg, serif=override)
    wd = os.path.abspath(work or "work")
    cand = []
    for base in (wd, os.path.dirname(wd), os.path.dirname(os.path.dirname(wd))):
        cand.append(os.path.join(base, "assets", "fonts"))
    names = {"serif": ("NotoSerifSC-VF.ttf", "NotoSerifSC-Regular.ttf", "NotoSerifCJKsc-Regular.otf"),
             "sans": ("NotoSansSC-VF.ttf", "NotoSansSC-Regular.ttf", "NotoSansCJKsc-Regular.otf")}
    for fam in ("serif", "sans"):
        for c in (env.get(fam), cfg.get(fam)):
            if c and os.path.isfile(c):
                out[fam] = c
                break
        if out[fam]:
            continue
        for d in cand:
            for n in names[fam]:
                q = os.path.join(d, n)
                if os.path.isfile(q):
                    out[fam] = q
                    break
            if out[fam]:
                break
    return out


def _font(fonts, K, size, weight="bold", family="serif"):
    """优先加载随附的 Noto VF；无可用字体时回退 filmkit.font。"""
    path = (fonts or {}).get(family) or (fonts or {}).get("sans")
    if not path:
        return K.font(int(size), weight, family)
    key = (str(path), int(size), str(weight))
    cache = getattr(K, "_font_cache", None)
    if isinstance(cache, dict) and key in cache:
        return cache[key]
    from PIL import ImageFont
    try:
        f = ImageFont.truetype(path, int(size), index=0)
        try:
            axes = {"bold": 700, "reg": 400, "light": 300}
            f.set_variation_by_axes([axes.get(str(weight), 400)])
        except Exception:                              # noqa: BLE001
            pass
        if isinstance(cache, dict):
            cache[key] = f
        return f
    except Exception:                                  # noqa: BLE001
        return K.font(int(size), weight, family)


def _tokens(text):
    """把标题切成不可拆的最小单位：英文/数字连写为一个 token，中文按标点/单字。"""
    out = []
    for m in re.finditer(r"\s+|[A-Za-z0-9][A-Za-z0-9._\-+]*|[\u4e00-\u9fff]|[^\sA-Za-z0-9\u4e00-\u9fff]", text):
        out.append(m.group(0))
    return out


def _text_width(draw, s, font):
    try:
        return float(draw.textlength(s, font=font))
    except Exception:                                  # noqa: BLE001
        return float(font.getlength(s))


def _wrap_title(text, draw, font, max_w, max_lines=3):
    """按词/标点边界折行；长 token（超宽英文/中文串）再按字符折。优先词边界，绝不把“更新/了什么”拆开。"""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not text:
        return []
    # 优先在自然边界（空格、·、：、，等）处分段；不足两段时再按 token 累积。
    def greedy(tokens):
        lines, cur = [], ""
        for tok in tokens:
            trial = cur + tok
            if not cur or _text_width(draw, trial.strip(), font) <= max_w:
                cur = trial
                continue
            # 空白 token 不放到新行行首
            if tok.isspace():
                lines.append(cur.rstrip())
                cur = ""
            else:
                lines.append(cur.rstrip())
                cur = tok.lstrip() if tok.isspace() else tok
        if cur.strip():
            lines.append(cur.rstrip())
        return lines
    toks = []
    for t in _tokens(text):
        if toks and t.isspace():
            toks.append(t)
        elif t.isspace():
            toks.append(" ")
        else:
            toks.append(t)
    # 中文没有空格，给连续中文一个断点机会：每 4–6 字成一组，避免整句塞一行或单字成行。
    grouped = []
    run = ""
    for t in toks:
        if re.match(r"^[\u4e00-\u9fff]$", t):
            run += t
            if len(run) >= 5:
                grouped.append(run); run = ""
        else:
            if run:
                grouped.append(run); run = ""
            grouped.append(t)
    if run:
        grouped.append(run)
    lines = greedy(grouped)
    # 仍超宽（如超长英文 token）：按字符硬折
    fixed = []
    for ln in lines:
        if _text_width(draw, ln, font) <= max_w:
            fixed.append(ln); continue
        cur = ""
        for ch in ln:
            if cur and _text_width(draw, cur + ch, font) > max_w:
                fixed.append(cur); cur = ch
            else:
                cur += ch
        if cur:
            fixed.append(cur)
    # 超过 max_lines 时返回全部行：由 _fit_lines 换更小字号重排；正常短标题不会超。
    return fixed


def _fit_lines(text, K, sizes, max_w, weight="bold", fonts=None, family="serif"):
    """选最大可用字号；按词边界折行（不再按字硬切）。"""
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("RGB", (8, 8), (0, 0, 0)))
    for size in sizes:
        f = _font(fonts, K, size, weight, family)
        lines = _wrap_title(text, d, f, max_w, max_lines=3)
        if lines and len(lines) <= 3:
            return lines, size
    size = sizes[-1]
    f = _font(fonts, K, size, weight, family)
    lines = _wrap_title(text, d, f, max_w, max_lines=3)
    # 最小字号仍超 3 行：把第 3 行起的剩余内容并到第 3 行（宁可窄一点也不能丢字）。
    return (lines[:2] + ["".join(lines[2:])] if len(lines) > 3 else lines), size


def render_cover(film, design, timeline, size, title_override="", out_path="", fonts=None, work=None):
    from PIL import Image, ImageDraw
    import filmkit as K
    w, h = size
    bg, ink, accent, accent2, muted = _palette(design)
    bg_rgb = _rgb(bg)
    img = Image.new("RGB", (w, h), bg_rgb)
    d = ImageDraw.Draw(img, "RGBA")
    # 简单的层次背景：右侧径向亮区 + 底部色条
    for i in range(14):
        rr = int(max(w, h) * (0.18 + i * 0.055))
        a = max(0, 26 - i * 2)
        d.ellipse([w - rr, h // 2 - rr // 2, w + rr // 3, h // 2 + rr // 2],
                  fill=_rgb(accent) + (a,))
    d.rectangle([0, h - max(8, h // 80), w, h], fill=_rgb(accent))
    if fonts is None:
        fonts = _cover_font_paths(work or "work", design)
    title = str(title_override or film.get("title") or "未命名视频")
    lines = film.get("lines") or []
    sub = ""
    for ln in lines:
        if isinstance(ln, dict):
            sub = str(ln.get("kicker") or ln.get("sub") or "").strip()
            if sub:
                break
    pad_x = int(w * 0.07)
    max_w = w - pad_x * 2
    title_size = [max(30, int(w * 0.075)), max(30, int(w * 0.06)), max(30, int(w * 0.048))]
    tlines, tsz = _fit_lines(title, K, title_size, max_w, "bold", fonts=fonts, family="serif")
    kfont = _font(fonts, K, max(18, int(w * 0.021)), "bold", "sans")
    kicker = "BILIBILI · 视频简介"
    d.text((pad_x, int(h * 0.12)), kicker, font=kfont, fill=_rgb(accent))
    y = int(h * 0.2)
    tf = _font(fonts, K, tsz, "bold", "serif")
    lh = int(tsz * 1.22)
    for ln in tlines[:3]:
        d.text((pad_x, y), ln, font=tf, fill=_rgb(ink))
        y += lh
    if sub:
        sf = _font(fonts, K, max(16, int(w * 0.022)), "reg", "sans")
        d.text((pad_x, min(h - int(h * 0.16), y + int(h * 0.025))), sub[:60], font=sf, fill=_rgb(muted))
    # 时长角标：来自 timeline
    total = 0.0
    if isinstance(timeline, dict):
        try:
            total = float(timeline.get("total") or timeline.get("duration") or 0.0)
        except (TypeError, ValueError):
            total = 0.0
    if total <= 0 and isinstance(timeline, dict):
        for sc in timeline.get("scenes") or []:
            try:
                total = max(total, float(sc.get("end") or 0.0))
            except (TypeError, ValueError):
                pass
    if total > 0:
        mm, ss = divmod(int(round(total)), 60)
        label = "%d:%02d" % (mm, ss)
        f = _font(fonts, K, max(18, int(w * 0.024)), "bold", "sans")
        tw = _text_width(d, label, f)
        d.rounded_rectangle([w - pad_x - tw - 28, h - int(h * 0.15), w - pad_x, h - int(h * 0.075)],
                            radius=12, fill=(0, 0, 0, 150))
        d.text((w - pad_x - tw - 14, h - int(h * 0.138)), label, font=f, fill=_rgb(ink))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    # 先存 PNG，再转 JPG 白/黑背景不会透出（全 RGB）
    img.save(out_path)
    return out_path


def make_cover(film_path, work, out_dir, title_override="", cover_font=None):
    film, _fp = _strict_film(film_path, title_override)
    design = _load(os.path.join(work, "design.json"), {}) or {}
    if not isinstance(design, dict):
        design = {}
    timeline = _load(os.path.join(work, "timeline.json"), {}) or {}
    if not isinstance(timeline, dict):
        timeline = {}
    fonts = _cover_font_paths(work, design, cover_font)
    outputs = []
    for name, size in (("cover-bilibili-1920x1080", (1920, 1080)), ("cover-bilibili-1146x717", (1146, 717))):
        png = os.path.join(out_dir, name + ".png")
        jpg = os.path.join(out_dir, name + ".jpg")
        render_cover(film, design, timeline, size, title_override, png, fonts=fonts, work=work)
        from PIL import Image
        Image.open(png).convert("RGB").save(jpg, quality=92)
        outputs += [png, jpg]
    return {"ok": True, "kind": "cover", "files": outputs, "sizes": [[1920, 1080], [1146, 717]],
            "fonts": fonts, "line": _production_line(work)}


def _fmt_time(t):
    try:
        t = max(0.0, float(t))
    except (TypeError, ValueError):
        return "00:00"
    mm, ss = divmod(int(round(t)), 60)
    return "%02d:%02d" % (mm, ss)


def _highlights(lines):
    """从每段 line 的 sub（短副标）或 big（大字）提炼要点，去重保序。"""
    got, seen = [], set()
    for ln in lines:
        if not isinstance(ln, dict):
            continue
        txt = str(ln.get("sub") or ln.get("big") or ln.get("kicker") or "").strip()
        if txt and txt not in seen and len(txt) <= 28:
            seen.add(txt)
            got.append(txt)
    return got[:8]


def make_kit(film_path, work, out_dir):
    """生成 B 站发布文案 kit；缺/坏 film 或 timeline 抛 PublishError，不写 ok:true 的伪物料。"""
    film, film_path = _strict_film(film_path)
    timeline = _strict_timeline(work)
    title = str(film.get("title") or "").strip()
    if not title:
        raise PublishError("film_title_missing", "film.json 的 title 为空：不能生成无标题发布物料")
    lines = film.get("lines") or []
    total = float(timeline.get("total"))
    line_kind = _production_line(work)
    # 章节时间码：按 line 所属 chapter，取该章第一句（必须真实存在于 timeline 的 start 映射）
    chapters = []
    start_by_id = _start_by_id(timeline)
    missing_ch = []
    seen = set()
    for ln in lines:
        if not isinstance(ln, dict):
            continue
        ch = str(ln.get("chapter") or "").strip()
        if ch and ch not in seen:
            seen.add(ch)
            lid = str(ln.get("id") or "").strip()
            if lid and lid in start_by_id:
                chapters.append((ch, start_by_id[lid]))
            else:
                missing_ch.append("%s(line id=%r)" % (ch, lid))
    if missing_ch:
        raise PublishError("chapter_start_missing",
                           "timeline.json 里找不到这些章节首句的起点：%s；不能把章节时间码伪装成 00:00（重跑 layout/edl 或核对 line id）"
                           % "、".join(missing_ch[:5]))
    # 简介：优先 film.publish.description / highlights（作者显式给的），否则自动从 lines 提炼要点。
    pub = film.get("publish") if isinstance(film.get("publish"), dict) else {}
    explicit_desc = str(pub.get("description") or "").strip()
    hl = pub.get("highlights") if isinstance(pub.get("highlights"), list) else _highlights(lines)
    hl = [str(x).strip() for x in hl if str(x).strip()]
    desc = [title, ""]
    if hl:
        desc.append("本片要点：")
        desc += ["· " + h for h in hl]
        desc.append("")
    if chapters:
        desc.append("【章节】")
        for ch, t in chapters:
            desc.append("%s %s" % (_fmt_time(t), ch))
        desc.append("")
    desc += ["【制作说明】", LINES_NOTE[line_kind], ""]
    if explicit_desc:
        desc = [title, "", explicit_desc, ""] + desc[2:]
    out = {
        "ok": True, "kind": "kit", "title": title, "title_candidates": [title],
        "duration_seconds": round(total, 2), "chapters": [{"title": c, "start": round(t, 2),
                                                             "start_hms": _fmt_time(t)} for c, t in chapters],
        "highlights": hl,
        "description": "\n".join(desc).strip() + "\n",
        "platform": "bilibili", "note": "仅生成本地发布文案与封面，不自动上传、不调用平台 API。",
        "line": line_kind,
        "verification": _verification(film_path, work, film, timeline, line_kind, chapters),
    }
    os.makedirs(out_dir, exist_ok=True)
    kit_path = os.path.join(out_dir, "bilibili-publish.json")
    md_path = os.path.join(out_dir, "bilibili-publish.md")
    _atomic_write_text(kit_path, json.dumps(out, ensure_ascii=False, indent=2))
    _atomic_write_text(md_path, "# B 站发布文案\n\n## 标题\n\n%s\n\n## 简介\n\n%s\n" % (title, out["description"]))
    out["files"] = [kit_path, md_path]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="B 站发布物料：本地生成封面与简介（不上传）")
    ap.add_argument("action", nargs="?", default="cover", choices=("cover", "kit", "all"))
    ap.add_argument("--film", default="film.json")
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--cover-font", default="", help="封面主字体 TTF/OTF 路径（默认自动找 Noto Serif SC）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    out = a.out or os.path.join("out", "publish")
    res = []
    try:
        if a.action in ("cover", "all"):
            res.append(make_cover(a.film, a.work, out, a.title, a.cover_font or None))
        if a.action in ("kit", "all"):
            res.append(make_kit(a.film, a.work, out))
    except PublishError as exc:
        if a.json:
            print(json.dumps(exc.as_dict(), ensure_ascii=False))
        else:
            print("[publish] 失败（%s）：%s" % (exc.code, exc.message))
        return 1
    if a.json:
        print(json.dumps(res if len(res) > 1 else res[0], ensure_ascii=False))
    else:
        for r in res:
            print("[publish] %s" % r.get("kind"))
            for p in r.get("files", []):
                print("  " + p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
