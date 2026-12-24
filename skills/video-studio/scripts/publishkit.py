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
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def _load(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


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
    film = _load(film_path, {}) or {}
    design = _load(os.path.join(work, "design.json"), {}) or {}
    timeline = _load(os.path.join(work, "timeline.json"), {}) or {}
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
            "fonts": fonts}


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
    film = _load(film_path, {}) or {}
    timeline = _load(os.path.join(work, "timeline.json"), {}) or {}
    title = str(film.get("title") or "未命名视频")
    lines = film.get("lines") or []
    # 章节时间码：按 line 所属 chapter，取该章第一句 start
    chapters = []
    scenes = timeline.get("scenes") if isinstance(timeline, dict) else None
    start_by_id = {}
    if isinstance(scenes, list):
        for sc in scenes:
            if isinstance(sc, dict) and sc.get("id") is not None:
                try:
                    start_by_id[str(sc.get("id"))] = float(sc.get("start") or 0.0)
                except (TypeError, ValueError):
                    pass
    seen = set()
    for ln in lines:
        if not isinstance(ln, dict):
            continue
        ch = str(ln.get("chapter") or "").strip()
        if ch and ch not in seen:
            seen.add(ch)
            chapters.append((ch, start_by_id.get(str(ln.get("id")), 0.0)))
    total = 0.0
    try:
        total = float(timeline.get("total") or 0.0)
    except (TypeError, ValueError):
        total = 0.0
    if total <= 0 and start_by_id:
        total = max(start_by_id.values())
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
    desc += ["【制作说明】", "画面由代码逐帧绘制，旁白为本地/合成语音，配乐与音效为程序合成或授权素材；具体以片尾与工程素材清单为准。", ""]
    if explicit_desc:
        desc = [title, "", explicit_desc, ""] + desc[2:]
    out = {
        "ok": True, "kind": "kit", "title": title, "title_candidates": [title],
        "duration_seconds": round(total, 2), "chapters": [{"title": c, "start": round(t, 2),
                                                             "start_hms": _fmt_time(t)} for c, t in chapters],
        "highlights": hl,
        "description": "\n".join(desc).strip() + "\n",
        "platform": "bilibili", "note": "仅生成本地发布文案与封面，不自动上传、不调用平台 API。",
    }
    os.makedirs(out_dir, exist_ok=True)
    kit_path = os.path.join(out_dir, "bilibili-publish.json")
    md_path = os.path.join(out_dir, "bilibili-publish.md")
    with open(kit_path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write("# B 站发布文案\n\n## 标题\n\n%s\n\n## 简介\n\n%s\n" % (title, out["description"]))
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
    if a.action in ("cover", "all"):
        res.append(make_cover(a.film, a.work, out, a.title, a.cover_font or None))
    if a.action in ("kit", "all"):
        res.append(make_kit(a.film, a.work, out))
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
