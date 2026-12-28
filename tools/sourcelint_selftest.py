#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""sourcelint_selftest.py — P1-7 源级确定性扫描 + 字体/许可体检自测（本地、不联网）。

覆盖：
  1. sourcelint Python 规则：random/clock/uuid/hash/id 命中与确定性写法零误报；
  2. JS/CSS/HTML 规则：Math.random/Date.now/rAF/CSS animation/network/timer/missing_asset；
     注释内不误报；wait-only 的 rAF 降为 info（rAF_wait）；
  3. 豁免：同行/上一行 ignore、按规则 ignore[...]、ignore-file；
  4. advisory 默认 gate=pass / --fail-on error|warn|info 与 CLI 退出码；
  5. 真实 assets/scenes.py 无 error/warn；真实 assets/web 模板无 error；
  6. preflight 字体体检：回退映射（PingFang/Microsoft YaHei -> Noto Sans SC）、
     字体文件 sha256/size/许可提示（bundled=False）、CJK 字形就绪、web @font-face 缺失 warning；
     既有 checks/ok/exit 语义不变；
  7. webengine.font_ready_report：playwright 缺失时返回 skipped=True 不抛异常；
     CLI fontcheck 退出码 2 且提示 skipped != 通过。

跑法：python tools/sourcelint_selftest.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

try:
    from stdio_setup import setup_stdio
    setup_stdio()
except Exception:                                           # noqa: BLE001
    for _s in (sys.stdout, sys.stderr):
        try:
            if _s is not None and not _s.isatty():
                _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                   # noqa: BLE001
            pass

import sourcelint as SL                                   # noqa: E402

RESULTS = []


def check(name, fn):
    try:
        detail = fn()
        RESULTS.append((name, True, str(detail or "")))
        print("  [PASS] %s  %s" % (name, detail or ""))
    except Exception as exc:                                # noqa: BLE001
        RESULTS.append((name, False, "%s: %s" % (type(exc).__name__, exc)))
        print("  [FAIL] %s  %s: %s" % (name, type(exc).__name__, exc))


def _tmp():
    return tempfile.mkdtemp(prefix="vs_sourcelint_st_")


def _rules(findings):
    return {f["rule"] for f in findings}


# ---------------------------------------------------------------- 1 Python 规则
def t_python_rules():
    src = (
        "import random, time, os, uuid, secrets\n"
        "from random import choice\n"
        "from datetime import datetime\n"
        "def draw(t):\n"
        "    a = random.random()\n"
        "    b = choice([1, 2])\n"
        "    c = time.time()\n"
        "    d = datetime.now()\n"
        "    e = os.urandom(4)\n"
        "    f = uuid.uuid4()\n"
        "    g = secrets.token_hex(4)\n"
        "    h = hash('x')\n"
        "    i = id(t)\n"
        "    return a, b, c, d, e, f, g, h, i\n"
    )
    fs = SL.scan_python_text(src, "bad.py")
    rs = _rules(fs)
    for need in ("nondet_random", "clock", "nondet_entropy", "nondet_hash", "id_cache_key"):
        assert need in rs, "缺规则 %s：%r" % (need, sorted(rs))
    by_line = {}
    for f in fs:
        by_line.setdefault(f["line"], set()).add(f["rule"])
    assert "nondet_random" in by_line.get(5, set()) and "nondet_random" in by_line.get(6, set()), \
        "random.random/from-import choice 所在行号不对：%r" % by_line
    assert all(isinstance(f["line"], int) and f["line"] > 0 for f in fs), "finding 缺行号"
    assert all(f.get("advisory") is True for f in fs), "finding 必须标 advisory"
    # 确定性写法：hashlib / 固定 seed 的 Random / 纯算术
    ok = ("import hashlib, random\n"
          "def draw(t, seed=7):\n"
          "    rng = random.Random(seed)\n"
          "    h = hashlib.sha1(str(seed).encode()).hexdigest()\n"
          "    return rng.random() + int(h[:4], 16) + t\n")
    ok_fs = SL.scan_python_text(ok, "ok.py")
    assert ok_fs == [], "独立 random.Random(seed) / hashlib 不应命中：%r" % [(f["rule"], f["line"]) for f in ok_fs]
    # 语法错误 -> 明确 error，不抛异常
    se = SL.scan_python_text("def broken(:\n  pass\n", "broken.py")
    assert _rules(se) == {"syntax_error"} and se[0]["severity"] == "error"
    return "random/clock/uuid/secrets/hash/id 全部命中且行号准确；确定性写法零误报"


# ---------------------------------------------------------------- 2 JS/CSS/HTML 规则
def t_js_css_html_rules():
    js = (
        "const a = Math.random();\n"
        "const b = Date.now();\n"
        "const c = new Date();\n"
        "const d = performance.now();\n"
        "fetch('/api/x');\n"
        "const ws = new WebSocket('ws://x');\n"
        "setTimeout(() => {}, 10);\n"
        "setInterval(() => {}, 100);\n"
        "requestAnimationFrame(function step() { advance(); });\n"
        "const img = new Image(); img.src = 'assets/gone.png';\n"
    )
    fs = SL.scan_js_text(js, "bad.js", kind="js")
    rs = _rules(fs)
    for need in ("nondet_random", "wall_clock", "network", "timer", "rAF_animation",
                 "missing_asset"):
        assert need in rs, "JS 缺规则 %s：%r" % (need, sorted(rs))
    # 注释里的违规不算；wait-only rAF 记为 info rAF_wait 而不是 rAF_animation
    js2 = ("// Math.random() 不许用\n"
           "/* fetch('https://x') */\n"
           "const x = 1;\n"
           "await new Promise((res) => requestAnimationFrame(function () { res(true); }));\n"
           "const t = new Date(123456);\n")
    fs2 = SL.scan_js_text(js2, "ok.js", kind="js")
    rs2 = _rules(fs2)
    assert "nondet_random" not in rs2 and "network" not in rs2 and "wall_clock" not in rs2, \
        "注释/确定性 new Date(ts) 不应命中：%r" % [(f["rule"], f["line"]) for f in fs2]
    assert "rAF_animation" not in rs2 and "rAF_wait" in rs2, "wait-only rAF 应只记 rAF_wait info：%r" % rs2
    assert all(f["severity"] == "info" for f in fs2 if f["rule"] == "rAF_wait")
    css = "@keyframes pop { from {opacity:0} to {opacity:1} }\n.a { animation: pop 1s; }\n.b { transition: all .2s; }\n"
    cf = SL.scan_js_text(css, "a.css", kind="css")
    assert _rules(cf) == {"css_animation"} and len(cf) >= 3, "CSS 动画规则计数不对：%r" % cf
    # HTML 外链 network + 内联 style 动画 + 本地缺失资源
    html = ('<!doctype html><html><head>'
            '<link rel="stylesheet" href="https://cdn.x/a.css">'
            '<style>.x { animation: k 1s; }</style>'
            '</head><body><img src="pics/gone.png"><script src="app.js"></script></body></html>')
    hf = SL.scan_js_text(html, "index.html", kind="html")
    hr = _rules(hf)
    assert "network" in hr and "css_animation" in hr and "missing_asset" in hr, \
        "HTML 规则缺项：%r" % sorted(hr)
    # 外链资源本身不报 missing_asset（只报 network）
    miss = [f.get("ref") for f in hf if f["rule"] == "missing_asset"]
    assert "https://cdn.x/a.css" not in miss, "外链被误报成 missing_asset"
    return "JS/CSS/HTML 规则齐全；注释与 new Date(ts) 不误报；wait-only rAF 降为 info"


# ---------------------------------------------------------------- 3 豁免
def t_exemptions():
    py = ("import random, time\n"
          "a = random.random()  # sourcelint: ignore\n"
          "b = time.time()\n"
          "# sourcelint: ignore[clock]\n"
          "c = time.time()\n"
          "d = time.time()\n")
    raw = SL.scan_python_text(py, "ex.py")
    kept, ex = SL._apply_exemptions(raw, SL._python_ignores(py))
    assert len(kept) == 1 and kept[0]["line"] == 6, "按规则/上一行豁免不对：kept=%r" % [(f["rule"], f["line"]) for f in kept]
    assert len(ex) == 3 and all(f.get("exempt") is True for f in ex), "被豁免的应标记 exempt"
    # JS：同行与上一行 ignore；ignore-file
    js = ("const a = Math.random();  // sourcelint: ignore\n"
          "// sourcelint: ignore[wall_clock]\n"
          "const b = Date.now();\n"
          "const c = fetch('/x');\n")
    k, e, _ef = SL.scan_web_text(js, "x.js", kind="js", base_dir=".", entry_dir=".")
    assert "nondet_random" not in _rules(k) and "wall_clock" not in _rules(k), \
        "JS 豁免没生效：%r" % _rules(k)
    assert "network" in _rules(k), "未豁免的规则不应被连带忽略"
    d = _tmp()
    try:
        p = os.path.join(d, "skip.js")
        open(p, "w", encoding="utf-8").write("// sourcelint: ignore-file\nMath.random();\n")
        r = SL.scan_paths(files=[p])
        assert r["findings"] == [] and r["exempt_files"], "ignore-file 未生效"
        assert r["exempt_files"][0]["file"] == "skip.js"
        # 整文件豁免要出现在人类可读输出里（不能静默当检查过）
        txt = SL.format_report(r)
        assert "整文件豁免" in txt and "skip.js" in txt, "报告未显示整文件豁免"
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return "同行/上一行/按规则/ignore-file 豁免均生效，且豁免可见"


# ---------------------------------------------------------------- 4 advisory / CLI
def t_advisory_cli():
    d = _tmp()
    try:
        bad = os.path.join(d, "bad.py")
        open(bad, "w", encoding="utf-8").write("import time\nx = time.time()\n")
        entry = os.path.join(d, "index.html")
        open(entry, "w", encoding="utf-8").write("<html><body><script src=\"https://cdn.x/a.js\"></script></body></html>")
        script = os.path.join(SCRIPTS, "sourcelint.py")
        # 默认 advisory：有 error/warn 也退出 0
        p = subprocess.run([sys.executable, script, "--file", bad, "--json"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120)
        assert p.returncode == 0, "advisory 默认应退 0：%s" % (p.stderr or p.stdout)[-300:]
        res = json.loads(p.stdout)
        assert res["advisory"] is True and res["gate"] == "pass" and res["counts"]["warn"] >= 1
        assert res["ok"] is True, "无 error 时 ok 应为 True"
        # --fail-on warn -> 退出 1
        p2 = subprocess.run([sys.executable, script, "--file", bad, "--fail-on", "warn"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=120)
        assert p2.returncode == 1 and "FAIL" in p2.stdout, "--fail-on warn 应退 1：%r" % p2.stdout[-300:]
        # --web 外链 error：默认退 0（advisory），--fail-on error 退 1
        p3 = subprocess.run([sys.executable, script, "--web", entry, "--json"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=120)
        r3 = json.loads(p3.stdout)
        assert p3.returncode == 0 and r3["counts"]["error"] >= 1 and r3["ok"] is False, \
            "web 外链 error 的 advisory 语义不对：%r rc=%r" % (r3.get("counts"), p3.returncode)
        p4 = subprocess.run([sys.executable, script, "--web", entry, "--fail-on", "error"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=120)
        assert p4.returncode == 1, "--fail-on error 应退 1"
        # 文件不存在 -> error finding（advisory 下仍退 0，fail-on error 退 1）
        p5 = subprocess.run([sys.executable, script, "--file", os.path.join(d, "nope.py"),
                             "--fail-on", "error", "--json"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=120)
        r5 = json.loads(p5.stdout)
        assert p5.returncode == 1 and any(f["rule"] == "read_error" for f in r5["findings"]), \
            "不存在文件应报 read_error 并按 --fail-on 退 1"
        return "advisory 默认退 0；--fail-on warn/error 退 1；web 外链 error + 缺失文件 read_error"
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 5 真实仓库扫描
def t_real_repo_scans():
    scenes = os.path.join(ROOT, "skills", "video-studio", "assets", "scenes.py")
    assert os.path.isfile(scenes), "缺 assets/scenes.py"
    r = SL.scan_paths(scenes=scenes)
    assert r["counts"]["error"] == 0 and r["counts"]["warn"] == 0, \
        "scenes.py 出现 error/warn 命中：%r" % [(f["rule"], f["line"], f["message"]) for f in r["findings"]][:6]
    assert r["ok"] is True, "scenes.py 扫描 ok 应为 True"
    web = os.path.join(ROOT, "skills", "video-studio", "assets", "web", "index.html")
    if os.path.isfile(web):
        w = SL.scan_paths(web=web)
        assert w["counts"]["error"] == 0, \
            "web 示例模板出现 error 命中（误报需修）：%r" % [(f["file"], f["line"], f["rule"]) for f in w["findings"] if f["severity"] == "error"][:6]
        assert w["scanned"], "web 扫描没有扫到任何文件"
        return "scenes.py: 0 error / 0 warn（info %d）；web 模板: 0 error / warn %d" % (
            r["counts"]["info"], w["counts"]["warn"])
    return "scenes.py: 0 error / 0 warn；web 模板不存在跳过"


# ---------------------------------------------------------------- 6 preflight 字体体检
def _write_project(d, *, web_font_missing=False):
    os.makedirs(os.path.join(d, "work"), exist_ok=True)
    film = {"title": "字体自检", "engine": "web" if web_font_missing else "pil",
            "lines": [{"id": "l01", "kind": "hook", "text": "中文字形测试，一二三。"},
                      {"id": "l02", "kind": "body", "text": "没有缺字。"}]}
    fp = os.path.join(d, "film.json")
    json.dump(film, open(fp, "w", encoding="utf-8"), ensure_ascii=False)
    web = os.path.join(d, "web")
    os.makedirs(web, exist_ok=True)
    css = ("@font-face { font-family: 'MyBrand'; src: url('fonts/brand.woff2') format('woff2'); }\n"
           "body { font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif; }\n"
           ".t { font-family: 'MyBrand', 'Noto Sans SC', sans-serif; }\n")
    open(os.path.join(web, "style.css"), "w", encoding="utf-8").write(css)
    open(os.path.join(web, "index.html"), "w", encoding="utf-8").write(
        "<!doctype html><html><head><link rel=\"stylesheet\" href=\"style.css\"></head>"
        "<body><canvas id=\"c\"></canvas><div class=\"t\">中文</div></body></html>")
    if not web_font_missing:
        os.makedirs(os.path.join(web, "fonts"), exist_ok=True)
        open(os.path.join(web, "fonts", "brand.woff2"), "wb").write(b"wOF2" + b"0" * 64)
    return fp, web


def t_preflight_fonts():
    try:
        import preflight as PF
    except Exception as exc:                                # noqa: BLE001
        return "SKIP: preflight 不可用（%s）" % exc
    # 回退映射
    assert "Noto Sans SC" in PF.font_fallbacks("PingFang SC"), "PingFang SC 未映射到 Noto Sans SC"
    assert "Noto Sans SC" in PF.font_fallbacks("Microsoft YaHei"), "Microsoft YaHei 未映射到 Noto Sans SC"
    assert "Noto Sans SC" in PF.font_fallbacks("微软雅黑"), "中文名 微软雅黑 未映射"
    assert "JetBrains Mono" in PF.font_fallbacks("Consolas"), "Consolas 未映射到等宽开源字体"
    assert PF.font_fallbacks("No Such Font") == [], "未知字体不应乱映射"
    d = _tmp()
    try:
        fp, web = _write_project(d, web_font_missing=False)
        res = PF.check(fp, work=os.path.join(d, "work"), engine="pil")
        assert isinstance(res.get("fonts"), dict), "preflight 结果缺 fonts 报告"
        fonts = res["fonts"]
        assert fonts.get("bundled") is False, "字体报告必须声明 bundled=False（不打包字体）"
        assert "PingFang SC" in fonts.get("fallback_map", {}), "回退映射未进报告：%r" % fonts.get("fallback_map")
        assert "Microsoft YaHei" in fonts["fallback_map"]
        # 字体文件元数据：大小/sha256/许可提示（能加载字体时）
        resolved = fonts.get("resolved") or {}
        if resolved:
            for wgt in ("bold", "reg", "light"):
                if wgt in resolved:
                    m = resolved[wgt]
                    assert m.get("bytes", 0) > 0 and len(m.get("sha256") or "") == 64, \
                        "字体元数据缺 bytes/sha256：%r" % m
                    assert m.get("license_note") and m.get("bundled") is False, "字体元数据缺许可说明"
        cjk = fonts.get("cjk") or {}
        assert cjk.get("ok") is True, "CJK 就绪检查未通过：%r" % cjk
        assert set((cjk.get("weights") or {}).keys()) >= {"bold", "reg", "light"}
        # 既有语义：pil 模式下 web_page skipped、其他检查照旧、ok 由 errors 决定
        st = {k: v.get("status") for k, v in res["checks"].items()}
        assert st.get("web_page") == "skipped", "pil 模式 web_page 应保持 skipped"
        assert "fonts" in res["checks"] and "fonts" in st
        # JSON 可序列化（CLI --json 契约）
        json.dumps(res, ensure_ascii=False)
        # CLI --json 输出仍为纯 JSON 且包含 fonts
        # repo 离线 job 不装 ffmpeg：preflight 的 deps 检查会（按设计 fail-closed）报
        # ffmpeg_missing/ffprobe_missing 并退出 1。字体体检断言照跑，但 CLI 的 rc==0
        # 只在本机有 ffmpeg/ffprobe 时才有意义；缺工具时显式跳过这一小段，不冒充通过。
        try:
            import filmkit as _K  # noqa: PLC0415
            _have_ff = bool(_K.FFMPEG) and os.path.exists(_K.FFMPEG) and bool(_K.ffprobe_path()) \
                and os.path.exists(_K.ffprobe_path())
        except Exception:                                   # noqa: BLE001
            _have_ff = False
        if not _have_ff:
            return ("回退映射/字体元数据 sha256+许可/CJK 就绪（缺 ffmpeg：preflight CLI rc==0 子项跳过；"
                    "字体体检本身已通过）")
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "preflight.py"),
                            "--script", fp, "--work", os.path.join(d, "work"), "--json"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120)
        if p.returncode != 0:
            # 失败时把关键诊断（errors + cjk 字重）带出来：CI 上只看到末尾 300 字符的 JSON 尾部时，
            # 根本看不出是哪条错误/哪个字重没就绪，排查要反复推 CI。
            _why = (p.stderr or "")[-400:]
            try:
                _j = json.loads(p.stdout)
                _why += " | errors=%r" % (_j.get("errors") or [])
                _cjk = ((_j.get("fonts") or {}).get("cjk") or {})
                _why += " | cjk=%r" % {k: (v.get("ok"), v.get("missing"), v.get("font"), v.get("error"))
                                            for k, v in (_cjk.get("weights") or {}).items()}
                _why += " | resolved=%r" % list(((_j.get("fonts") or {}).get("resolved") or {}).keys())
            except Exception:                           # noqa: BLE001
                _why += " | stdout=%r" % (p.stdout or "")[-600:]
            raise AssertionError("preflight CLI 失败（rc=%s）：%s" % (p.returncode, _why))
        out = json.loads(p.stdout)
        assert "fonts" in out and out["fonts"].get("cjk", {}).get("ok") is True, "CLI JSON 缺 fonts 报告"
        # web 模式：@font-face 字体存在 -> 无 web_font_missing；缺失 -> warning 且不阻断
        resw = PF.check(fp, work=os.path.join(d, "work"), engine="web")
        w = (resw.get("fonts") or {}).get("web") or {}
        assert w.get("families") and any(f.get("family") == "MyBrand" for f in w.get("faces") or []), \
            "web 字体引用未识别：%r" % w
        assert not w.get("missing") and not any(x.get("code") == "web_font_missing" for x in resw["warnings"]), \
            "字体存在时不应报 web_font_missing：%r" % resw["warnings"]
        fp2, _w2 = _write_project(os.path.join(d, "p2"), web_font_missing=True)
        resw2 = PF.check(fp2, work=os.path.join(d, "p2", "work"), engine="web")
        codes = [x.get("code") for x in resw2["warnings"]]
        assert "web_font_missing" in codes, "缺 @font-face 字体时应 warning：%r" % codes
        assert resw2["ok"] is True, "web_font_missing 是 warning，不应阻断 ok"
        return ("回退映射/字体元数据 sha256+许可/CJK 就绪/web 字体缺失 warning 均通过；"
                "既有 pd/exit 语义不变")
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 7 webengine font_ready
def t_webengine_font_ready():
    try:
        import webengine as WE
    except Exception as exc:                                # noqa: BLE001
        return "SKIP: webengine 不可用（%s）" % exc
    assert hasattr(WE, "font_ready_report"), "webengine 缺 font_ready_report"
    try:
        from importlib.util import find_spec
        has_pw = find_spec("playwright") is not None
    except Exception:                                       # noqa: BLE001
        has_pw = False
    html = os.path.join(ROOT, "skills", "video-studio", "assets", "web", "index.html")
    if not has_pw:
        rep = WE.font_ready_report(html)
        assert rep.get("skipped") is True and rep.get("ok") is False, \
            "playwright 缺失时应 skipped=True/ok=False：%r" % rep
        assert "playwright" in (rep.get("reason") or "").lower(), "skipped 原因应点名 playwright：%r" % rep
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "webengine.py"),
                            "fontcheck", html],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120)
        assert p.returncode == 2 and "skipped != 通过" in p.stdout, \
            "fontcheck 在缺 playwright 时应退 2 并明说未执行：rc=%r %r" % (p.returncode, p.stdout[-300:])
        return "playwright 未安装：font_ready_report 返回 skipped=True；CLI fontcheck 退 2 且明说未执行"
    rep = WE.font_ready_report(html)
    assert rep.get("skipped") is False and isinstance(rep.get("faces"), list), \
        "playwright 可用时 font_ready_report 返回异常：%r" % rep
    return "playwright 可用：font_ready_report 已执行（ok=%s, faces=%d）" % (
        rep.get("ok"), len(rep.get("faces") or []))


def main(argv=None):
    print("== sourcelint / font preflight selftest ==")
    check("1 Python 非确定性规则", t_python_rules)
    check("2 JS/CSS/HTML 规则与误报控制", t_js_css_html_rules)
    check("3 豁免标记（同行/上一行/按规则/ignore-file）", t_exemptions)
    check("4 advisory 默认与 --fail-on / CLI 退出码", t_advisory_cli)
    check("5 真实仓库 scenes.py / web 模板扫描", t_real_repo_scans)
    check("6 preflight 字体回退/元数据/CJK/web 字体", t_preflight_fonts)
    check("7 webengine font_ready_report（playwright 缺失降级）", t_webengine_font_ready)
    npass = sum(1 for _n, ok, _d in RESULTS if ok)
    nskip = sum(1 for _n, ok, d in RESULTS if ok and str(d).startswith("SKIP"))
    print("-" * 64)
    print("sourcelint selftest: PASS %d / %d（其中 SKIP %d）" % (npass, len(RESULTS), nskip))
    return 0 if npass == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
