# -*- coding: utf-8 -*-
"""publishkit.py — 本地 B 站封面 / 简介物料生成（不联网、不上传）。

用法：
  python publishkit.py cover --film film.json --work work --out out/publish [--title "覆盖标题"]
  python publishkit.py kit   --film film.json --work work --out out/publish

只复用 film.json 的标题/行文本、work/timeline.json 的时间与 work/design.json 的配色；
成片文件不会被改动。
"""
from __future__ import annotations
import argparse
import json
import os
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


def _fit_lines(text, K, sizes, max_w, weight="bold"):
    for size in sizes:
        lines = K.wrap_cn_cached(text, size, max_w, weight)
        if lines and len(lines) <= 3:
            return lines, size
    size = sizes[-1]
    return K.wrap_cn_cached(text, size, max_w, weight), size


def render_cover(film, design, timeline, size, title_override="", out_path=""):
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
    tlines, tsz = _fit_lines(title, K, title_size, max_w, "bold")
    kfont = K.font(max(18, int(w * 0.021)), "bold")
    kicker = "BILIBILI · 视频简介"
    d.text((pad_x, int(h * 0.12)), kicker, font=kfont, fill=_rgb(accent))
    y = int(h * 0.2)
    tf = K.font(tsz, "bold")
    lh = int(tsz * 1.22)
    for ln in tlines[:3]:
        d.text((pad_x, y), ln, font=tf, fill=_rgb(ink))
        y += lh
    if sub:
        sf = K.font(max(16, int(w * 0.022)), "reg")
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
        f = K.font(max(18, int(w * 0.024)), "bold")
        tw = d.textlength(label, font=f)
        d.rounded_rectangle([w - pad_x - tw - 28, h - int(h * 0.15), w - pad_x, h - int(h * 0.075)],
                            radius=12, fill=(0, 0, 0, 150))
        d.text((w - pad_x - tw - 14, h - int(h * 0.138)), label, font=f, fill=_rgb(ink))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    # 先存 PNG，再转 JPG 白/黑背景不会透出（全 RGB）
    img.save(out_path)
    return out_path


def make_cover(film_path, work, out_dir, title_override=""):
    film = _load(film_path, {}) or {}
    design = _load(os.path.join(work, "design.json"), {}) or {}
    timeline = _load(os.path.join(work, "timeline.json"), {}) or {}
    outputs = []
    for name, size in (("cover-bilibili-1920x1080", (1920, 1080)), ("cover-bilibili-1146x717", (1146, 717))):
        png = os.path.join(out_dir, name + ".png")
        jpg = os.path.join(out_dir, name + ".jpg")
        render_cover(film, design, timeline, size, title_override, png)
        from PIL import Image
        Image.open(png).convert("RGB").save(jpg, quality=92)
        outputs += [png, jpg]
    return {"ok": True, "kind": "cover", "files": outputs, "sizes": [[1920, 1080], [1146, 717]]}


def _fmt_time(t):
    try:
        t = max(0.0, float(t))
    except (TypeError, ValueError):
        return "00:00"
    mm, ss = divmod(int(round(t)), 60)
    return "%02d:%02d" % (mm, ss)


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
    desc = [title, "", "如果这条视频对你有启发，欢迎点赞、投币、收藏。", ""]
    if chapters:
        desc.append("【章节】")
        for ch, t in chapters:
            desc.append("%s %s" % (_fmt_time(t), ch))
        desc.append("")
    desc += ["【说明】", "本片使用代码逐帧绘制画面与中文旁白/字幕；详情见视频内说明。", ""]
    out = {
        "ok": True, "kind": "kit", "title": title, "title_candidates": [title],
        "duration_seconds": round(total, 2), "chapters": [{"title": c, "start": round(t, 2),
                                                             "start_hms": _fmt_time(t)} for c, t in chapters],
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
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    out = a.out or os.path.join("out", "publish")
    res = []
    if a.action in ("cover", "all"):
        res.append(make_cover(a.film, a.work, out, a.title))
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
