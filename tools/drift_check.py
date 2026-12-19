#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""drift_check.py — 文档-代码漂移守卫：断言条数口径 + 文档引用必须同时存在实现。

为什么需要它
------------
这个仓库吃过两类"文档说得很对，代码里没有"的亏，而且都不报错：

  1. **条数口径漂移**：CHANGELOG 记着 selfcheck 的编号表落后过两次（停在 43 而 CASES
     已 51、停在 51 而 CASES 已 58）；README / SKILL.md / references / ci.yml /
     pyproject.toml / marketplace-entry.json 里"自检 137 条"这一类总数，写错不会让
     片子出问题，但会让"我查过了"这句话贬值——读者发现一处对不上，就会怀疑其余每一处。
     数字的唯一真源是 selfcheck.CASES 的实际长度，文档只能跟随它。
  2. **文档引用了不存在的实现**（反向教训来自 montagex）：文档里写"跑
     scripts/video/seam-check.sh"，仓库里却没有这个文件。正向检查（文件存在但没被
     文档提到）拦不住这一类；这里反过来断言：**凡是文档点名要跑/要读的路径，必须
     同时存在实现**，否则照着文档做的人会在第一步就撞空。

本工具用 ast 读 CASES（不 import selfcheck：import 会拉起 numpy / Pillow，
裸机器上跑不起来）；扫描范围与仓库口径一致——README、README.en、SKILL.md、
references/*.md、ci.yml、pyproject.toml、marketplace-entry.json。

用法
----
    python tools/drift_check.py               # 人读结论，有漂移退出码 1
    python tools/drift_check.py -v            # 额外打印每条命中与每个路径
    python tools/drift_check.py --json        # 机读（stdout 只有 JSON）
    python tools/drift_check.py --selftest    # 临时目录伪造文档做正反例

退出码
------
    0  没有漂移
    1  有漂移（error）
    2  仓库结构不对（缺 selfcheck.py / 读不了），此时"没查"不能算通过
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SKILL_REL = Path("skills") / "video-studio"

# 断言总数句式：只认"总数"，序数（第 54 条）在匹配前会被剥掉。
_ORDINAL_RE = re.compile(r"第\s*\d+(?:\s*[、,，/–\-~至]\s*\d+)*\s*(?:条|项)")
_EMPHASIS_RE = re.compile(r"\*\*|__|\*|\x60")
_CN_TOTAL_RE = re.compile(r"(?<![第\d/])(\d{1,3})\s*条(?=全绿|断言|回归护栏|针对真实缺陷)")
_CN_SELF_RE = re.compile(r"自检\s*(\d{1,3})\s*条")
_EN_TOTAL_RE = re.compile(r"(?<![\d/])(\d{1,3})\s*assertions?")
_EN_SELF_RE = re.compile(r"self-check\s*(\d{1,3})\s*assertions?")
# 「138 self-check assertions」：数字在前、self-check 在后的写法，上面两条 EN 正则都套不上
# （实测 marketplace-entry.json 英文简介就是这个句式，于是它长期停在旧数字而门禁全绿）。
_EN_SELF_NUM_FIRST_RE = re.compile(r"(?<![\d/])(\d{1,3})\s+self-check\s+assertions?")
# 宽口径兜底：「全 PASS（77 条）」「（当前 85 条）」这类写法——一行只要在讲
# selfcheck / 自检 / 回归，又出现 "N 条"，那个 N 就必须是 CASES 真值。
_CTX_TOTAL_RE = re.compile(r"(?<![第\d/、,，])(\d{1,3})\s*条")
_CTX_WORDS = ("selfcheck", "自检", "回归")

# 文档里点名的实现路径：scripts/、tools/、assets/ 三种前缀；允许 <SKILL_DIR>/ 这类
# 占位前缀（占位符本身不参与存在性判定，只看它后面的相对路径）。
_REF_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_.\-:])((?:skills/video-studio/)?(?:scripts|tools|assets)/[A-Za-z0-9_.\-/]+)")
_URL_RE = re.compile(r"https?://\S+")
_PLACEHOLDER_CHARS = set("{}*<>")
# 文档还会写 DSH 宿主的运行时服务/事件路径（例如“给 systemPrompt 桩 tools/section/getSectionOrder”、
# “ctx 的 tools/commands 服务”“tools/result 事件”）。它们不是本仓库文件，不该被存在性检查误判为
# 缺失实现。只豁免这些确定的 DSH API 名；真仓库路径（tools/xxx.py、scripts/xxx.py）不受影响。
_DSH_RUNTIME_REFS = frozenset({
    "tools/commands",
    "tools/result",
    "tools/fs/agents/workingDirectory",
    "tools/section/getSectionOrder",
})


class DriftError(Exception):
    """查不了（不是漂移，是缺真源）：CLI 用退出码 2 与"有漂移"区分。"""


def _setup_stdio():
    """非 tty（管道 / 日志 / CI）时把 stdout/stderr 切到 UTF-8。

    tools/ 目录里没有 stdio_setup（那是技能脚本目录里的模块），所以这里照抄
    precheck.py 的那段循环：真控制台保持系统编码，非 tty 才切。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is None or stream.isatty():
                continue
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                      # noqa: BLE001
            # 老 Python / 被替换过的流 / 已关闭的流：不致命，保持原样。
            pass


def _skill_dir(root):
    return Path(root) / SKILL_REL


def _rel(root, path):
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except (OSError, ValueError):
        return Path(path).as_posix()


def _error(code, path, line, message):
    return {"code": code, "path": path, "line": int(line), "message": message}


def load_cases(root):
    """用 ast 读 scripts/selfcheck.py 里 CASES 的实际条数（不 import）。

    不 import 的原因：selfcheck 顶层 import numpy 等可选依赖，裸机器上 import 会失败，
    而这条检查在裸机器上恰恰最该能跑。CASES 目前是顶层 list 字面量；找不到就报
    DriftError（"查不了"），绝不默认 0 或猜测。
    """
    src = _skill_dir(root) / "scripts" / "selfcheck.py"
    if not src.is_file():
        raise DriftError("缺 scripts/selfcheck.py：断言条数的唯一真源不存在（%s）" % src)
    try:
        tree = ast.parse(src.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as e:
        raise DriftError("scripts/selfcheck.py 解析失败：%s" % e) from None
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == "CASES" for t in node.targets):
            continue
        if isinstance(node.value, (ast.List, ast.Tuple)):
            return len(node.value.elts)
    raise DriftError("scripts/selfcheck.py 顶层找不到 CASES = [...]（断言清单）")


def docs(root):
    """本次要核对的文档清单（顺序固定，输出可复现）。"""
    root = Path(root)
    skill = _skill_dir(root)
    out = []
    for name in ("README.md", "README.en.md"):
        p = root / name
        if p.is_file():
            out.append(p)
    if (skill / "SKILL.md").is_file():
        out.append(skill / "SKILL.md")
    refs = skill / "references"
    if refs.is_dir():
        out.extend(sorted(refs.glob("*.md")))
    for extra in (root / ".github" / "workflows" / "ci.yml",
                  root / "pyproject.toml",
                  root / "marketplace-entry.json"):
        if extra.is_file():
            out.append(extra)
    return out


def _strip_for_claim(line):
    """剥掉序数与 Markdown 强调符，避免把序数当总数、把 **137 条** 漏掉。"""
    return _EMPHASIS_RE.sub("", _ORDINAL_RE.sub("第N条", line))


def _claim_numbers(line):
    """一行里所有"断言总数"声称（去重后返回）。"""
    stripped = _strip_for_claim(line)
    found = set()
    for rx in (_CN_TOTAL_RE, _CN_SELF_RE, _EN_TOTAL_RE, _EN_SELF_RE, _EN_SELF_NUM_FIRST_RE):
        for m in rx.finditer(stripped):
            found.add(int(m.group(1)))
    if any(k in stripped for k in _CTX_WORDS):
        for m in _CTX_TOTAL_RE.finditer(stripped):
            found.add(int(m.group(1)))
    return sorted(found)


def scan_case_claims(root, cases, verbose=False):
    """断言文档里的 "selfcheck N 条" 全部等于 CASES 实际条数。"""
    errors = []
    hits = []
    for doc in docs(root):
        rel = _rel(root, doc)
        try:
            text = doc.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            errors.append(_error("doc_unreadable", rel, 0, "文档读不了：%s" % e))
            continue
        for line_no, line in enumerate(text.splitlines(), 1):
            numbers = _claim_numbers(line)
            for n in numbers:
                hits.append({"path": rel, "line": line_no, "value": n, "text": line.strip()})
                if n != cases:
                    errors.append(_error(
                        "case_count_drift", rel, line_no,
                        "写 %d 条，但 selfcheck.CASES 实际 %d 条（唯一真源是 CASES）"
                        % (n, cases)))
    if verbose:
        for h in hits:
            print("  [条数] %s:%d -> %d" % (h["path"], h["line"], h["value"]))
    return errors, hits


def _resolve_doc_path(root, rel):
    """文档里写的相对路径在仓库里的候选位置（技能目录 / 仓库根 / skills/ 下）。"""
    root = Path(root)
    skill = _skill_dir(root)
    return [root / rel, skill / rel, skill.parent / rel]


def scan_path_refs(root, verbose=False):
    """文档里点名的 scripts/xxx、tools/xxx、assets/xxx 必须真实存在。

    反向教训（来自 montagex）：文档写"跑 scripts/video/seam-check.sh"，仓库没这个文件，
    读者照着做就会撞空；正向的"文件没被文档提到"检查完全拦不住这一类。
    """
    errors = []
    checked = []
    for doc in docs(root):
        rel_doc = _rel(root, doc)
        try:
            text = doc.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            errors.append(_error("doc_unreadable", rel_doc, 0, "文档读不了：%s" % e))
            continue
        for line_no, line in enumerate(text.splitlines(), 1):
            line = _URL_RE.sub(" ", line)          # 外链里的路径不属于本仓库
            for m in _REF_PATH_RE.finditer(line):
                rel = m.group(1).rstrip(".,;:!?、。；：）)】」”’'")
                if not rel or any(ch in rel for ch in _PLACEHOLDER_CHARS):
                    continue
                if rel in _DSH_RUNTIME_REFS:
                    continue                       # DSH 运行时服务/事件名，不是仓库文件
                cands = _resolve_doc_path(root, rel)
                checked.append({"path": rel_doc, "line": line_no, "target": rel})
                if not any(c.exists() for c in cands):
                    errors.append(_error(
                        "missing_referenced_file", rel_doc, line_no,
                        "文档引用了 %s，但仓库里没有这个文件（文档引用必须同时存在实现）" % rel))
                elif verbose:
                    print("  [路径] %s:%d -> %s（存在）" % (rel_doc, line_no, rel))
    if verbose and not any(e["code"] == "missing_referenced_file" for e in errors):
        print("  [路径] 共 %d 处引用，全部存在" % len(checked))
    return errors, checked


def check(root, verbose=False):
    """跑两项漂移检查。

    返回 {"ok","root","cases","docs","errors","warns","claims","path_refs"}；
    ok 只看 errors。缺真源（selfcheck.py / CASES）抛 DriftError，由 CLI 转成退出码 2。
    verbose=True 时把每条命中与每个路径打到 stdout（CLI 的 -v）。
    """
    root = Path(root).expanduser().resolve()
    cases = load_cases(root)
    doc_list = docs(root)
    if not doc_list:
        raise DriftError("在 %s 下没找到任何待核对文档（README / SKILL.md / references）" % root)
    case_errors, claims = scan_case_claims(root, cases, verbose=verbose)
    path_errors, path_refs = scan_path_refs(root, verbose=verbose)
    errors = case_errors + path_errors
    return {
        "ok": not errors,
        "root": str(root),
        "cases": cases,
        "docs": len(doc_list),
        "errors": errors,
        "warns": [],
        "claims": len(claims),
        "path_refs": len(path_refs),
    }


# ------------------------------------------------------------------ selftest
def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture(td, cases=3, readme=None, readme_en=None, skill_note="", ref_body=None,
             extra_files=(), missing_line=""):
    """造一套最小仓库：selfcheck(CASES) + 六类文档 + 技能目录。

    参数故意做成"按需覆盖"：每个用例只改一处，失败时能直接看出是哪份文档漂移。
    """
    root = Path(td)
    skill = _skill_dir(root)
    scripts = skill / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    lines = ["# 测试用 selfcheck（只给 ast 数条数）", "CASES = ["]
    for i in range(cases):
        lines.append('    ("%d 用例", fn_%d),' % (i + 1, i + 1))
    lines.append("]")
    _write(scripts / "selfcheck.py", "\n".join(lines) + "\n")
    _write(scripts / "make.py", "# 存在的脚本\n")
    # pyproject / ci.yml 的示例行会提到这些真实存在的仓库文件；夹具必须同样具备，
    # 否则 good fixture 会因为"文档引用缺实现"变红，测不出它本来要测的条数口径。
    _write(root / "tools" / "ci_check.py", "# 存在的工具\n")
    _write(skill / "assets" / "scenes.py", "# 存在的资产脚本\n")
    for name in extra_files:
        _write(root / name, "# 存在的文件\n")
    _write(skill / "references" / "guide.md",
           ref_body if ref_body is not None else "# 指南\n\n> 一句话摘要。\n\n自检 %d 条全绿。\n" % cases)
    _write(skill / "SKILL.md",
           "# 技能\n\n自检 %d 条（不联网）。\n\n- [guide](references/guide.md)\n"
           "- scripts/make.py\n%s\n%s"
           % (cases, missing_line, skill_note))
    _write(root / "README.md",
           readme if readme is not None
           else "回归自检（%d 条针对真实缺陷的断言）。\n" % cases)
    _write(root / "README.en.md",
           readme_en if readme_en is not None else "(%d assertions).\n" % cases)
    _write(root / ".github" / "workflows" / "ci.yml",
           "# skill: selfcheck.py：%d 条针对真实缺陷的回归断言\n" % cases)
    _write(root / "pyproject.toml",
           "# 回归由 scripts/selfcheck.py（%d 条）与 tools/ci_check.py 真跑\n" % cases)
    _write(root / "marketplace-entry.json",
           '{"description": {"zh": "自检 %d 条", "en": "%d self-check assertions"}}\n'
           % (cases, cases))
    return root


def _codes(errors):
    return [e["code"] for e in errors]


def _run_main(argv):
    """调 main() 并抓 stdout（selftest 不 spawn 子进程：更快，也不依赖 shell）。"""
    import contextlib
    import io as _io
    buf = _io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = main(argv)
    return rc, buf.getvalue()


def _selftest():
    """临时目录伪造一半好一半坏的文档，逐条断言 check()/CLI 的判定。"""
    import tempfile

    results = []

    def ok(name, cond):
        results.append((name, bool(cond)))
        print(("PASS  " if cond else "FAIL  ") + name)

    # 1) 好仓库全绿
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3)
        rep = check(root)
        ok("1 好仓库全绿（cases=3 / 0 error）",
           rep["ok"] and not rep["errors"] and rep["cases"] == 3 and rep["docs"] >= 7)

    # 2) README 条数漂移
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3, readme="回归自检（4 条针对真实缺陷的断言）。\n")
        rep = check(root)
        ok("2 README 条数漂移报 error",
           "case_count_drift" in _codes(rep["errors"]) and not rep["ok"])

    # 3) 英文口径漂移
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3, readme_en="(4 assertions).\n")
        rep = check(root)
        ok("3 README.en 条数漂移报 error",
           any(e["path"] == "README.en.md" for e in rep["errors"]))

    # 4) references 里的条数漂移也要抓
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3, ref_body="# 指南\n\n> 摘要。\n\n自检 9 条全绿。\n")
        rep = check(root)
        ok("4 references 条目数漂移报 error",
           any(e["path"].endswith("references/guide.md") for e in rep["errors"]))

    # 5) 文档引用不存在的实现（montagex 反向教训）
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3, missing_line="跑 scripts/video/seam-check.sh 校验接缝。\n")
        rep = check(root)
        ok("5 文档引用不存在的 scripts/video/seam-check.sh 报 error",
           "missing_referenced_file" in _codes(rep["errors"])
           and any("seam-check.sh" in e["message"] for e in rep["errors"]))

    # 6) 同一路径只要存在就不报
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3,
                        missing_line="跑 scripts/video/seam-check.sh 校验接缝。\n",
                        extra_files=("skills/video-studio/scripts/video/seam-check.sh",))
        rep = check(root)
        ok("6 引用路径存在时不报", "missing_referenced_file" not in _codes(rep["errors"]))

    # 7) tools/ 引用缺失同样报
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3, missing_line="再跑 tools/ghost.py 复核。\n")
        rep = check(root)
        ok("7 文档引用不存在的 tools/ghost.py 报 error",
           any("tools/ghost.py" in e["message"] for e in rep["errors"]))

    # 7b) DSH 运行时服务/事件路径（tools/commands、tools/result 等）不是仓库文件，不误报
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3,
                        missing_line="调用 tools/commands 服务；订阅 tools/result 事件；"
                                     "桩 tools/section/getSectionOrder；依赖 tools/fs/agents/workingDirectory。\n")
        rep = check(root)
        ok("7b DSH 运行时服务名不误报为缺失文件", not any(
            e["code"] == "missing_referenced_file" for e in rep["errors"]))

    # 8) 序数（第 54 条）不当成总数
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3, skill_note="\nselfcheck 第 54 条盯着场景类型集合。\n")
        rep = check(root)
        ok("8 序数『第 54 条』不误报", rep["ok"])

    # 9) ast 读出的 CASES 条数正确（5 条）
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=5)
        ok("9 ast 读 CASES 条数 = 5", load_cases(root) == 5)

    # 10) 缺 selfcheck.py 是"查不了"（DriftError），不是通过
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3)
        (root / "skills" / "video-studio" / "scripts" / "selfcheck.py").unlink()
        raised = False
        try:
            check(root)
        except DriftError:
            raised = True
        ok("10 缺 selfcheck.py 报 DriftError（没查 != 通过）", raised)

    # 11) --json 输出可解析，且有漂移时退出码 1
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3, readme="回归自检（4 条断言）。\n")
        rc, out = _run_main(["--json", "--root", str(root)])
        parsed = None
        try:
            parsed = json.loads(out)
        except ValueError:
            parsed = None
        ok("11 --json 可解析且漂移时退出码 1",
           parsed is not None and parsed["ok"] is False and rc == 1)
        # --json 与 -v 同用：stdout 仍必须是一份可解析的 JSON（-v 不得污染机读输出）
        rc_v, out_v = _run_main(["--json", "-v", "--root", str(root)])
        parsed_v = None
        try:
            parsed_v = json.loads(out_v)
        except ValueError:
            parsed_v = None
        ok("11b --json -v 的 stdout 仍是合法 JSON", parsed_v is not None and rc_v == 1)

    # 12) -v 人读输出会打印命中
    with tempfile.TemporaryDirectory() as td:
        root = _fixture(td, cases=3)
        rc, out = _run_main(["-v", "--root", str(root)])
        ok("12 -v 打印条数命中且退出码 0", rc == 0 and "[条数]" in out)

    failed = [name for name, passed in results if not passed]
    print("")
    print("drift_check selftest：%d/%d PASS%s" % (len(results) - len(failed), len(results),
                                                  "" if not failed else "，FAIL: " + "；".join(failed)))
    return 0 if not failed else 1


# ------------------------------------------------------------------ CLI
def _print_human(rep, verbose):
    print("[drift_check] root=%s" % rep["root"])
    print("  CASES = %d 条（ast 读 scripts/selfcheck.py，未 import）" % rep["cases"])
    print("  扫描文档 %d 篇，断言总数声称 %d 处，实现路径引用 %d 处"
          % (rep["docs"], rep["claims"], rep["path_refs"]))
    for e in rep["errors"]:
        print("  [ERROR] %s:%d %s：%s" % (e["path"], e["line"], e["code"], e["message"]))
    if rep["ok"]:
        print("  结论：0 漂移（文档口径与 CASES / 仓库实现一致）")
    else:
        print("  结论：%d 处漂移 → 失败（先改文档或补实现，再复跑本检查）" % len(rep["errors"]))


def main(argv=None):
    _setup_stdio()
    ap = argparse.ArgumentParser(
        description="文档-代码漂移守卫：selfcheck 条数口径 + 文档引用必须同时存在实现")
    ap.add_argument("-v", "--verbose", action="store_true", help="打印每条命中与每个路径")
    ap.add_argument("--json", action="store_true", dest="as_json", help="机读输出（stdout 只有 JSON）")
    ap.add_argument("--root", default="", help="仓库根（缺省为本文件上两级）")
    ap.add_argument("--selftest", action="store_true", help="在临时目录跑正反例断言（不联网）")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    root = Path(args.root).expanduser() if args.root else ROOT
    try:
        # --json 的契约是 stdout 只有一份 JSON：-v 不向 stdout 打逐条命中（不污染机读输出）
        rep = check(root, verbose=args.verbose and not args.as_json)
    except DriftError as e:
        msg = "查不了（不是漂移）：%s" % e
        if args.as_json:
            sys.stdout.write(json.dumps({"ok": False, "error": msg}, ensure_ascii=False) + "\n")
        else:
            print("[drift_check] " + msg)
        return 2
    if args.as_json:
        sys.stdout.write(json.dumps(rep, ensure_ascii=False, indent=2) + "\n")
    else:
        _print_human(rep, args.verbose)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
