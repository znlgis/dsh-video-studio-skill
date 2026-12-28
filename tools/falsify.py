# -*- coding: utf-8 -*-
"""falsify.py — 门禁证伪矩阵：每条检查都必须被一个 mutant 打红。

为什么要它
----------
仓库里 144 条 selfcheck 断言 + 18 项 ci_check + 账本里的每一行判据，全绿只能证明
"判据在被测输入上没报错"，证明不了"判据会失败"。v3.9.1 在 141/141 + 18/18 全绿时
照样挖出 16 个真缺陷，其中 G5 的判据比文档宽 4 LU —— 这类"看着过了、其实没查"
只能靠**故意弄坏生产代码、要求对应用例当场失败**来证伪。

本工具做四件事：
  1. 从代码枚举目标（selfcheck 的 CASES / ci_check 的 checks 表 / 账本判据 id），
     不认任何手写清单；
  2. 载入 tools/mutants/*.json 里的 mutant（只改被测生产代码，禁改测试文件），
     在**独立副本**里打补丁、跑对应用例，期望失败；同时跑一个哨兵用例，期望仍通过
     （防止"把 import 弄炸 -> 所有用例都失败"被错记成 killed）；
  3. 对测试文件做 sha256，补丁前后必须不变；补丁后文件必须能编译（SyntaxError 记 DIRTY）；
  4. 输出矩阵：KILLED / SURVIVED / EQUIVALENT / DIRTY / BENCHED，并给出未覆盖目标清单。

用法
----
    python tools/falsify.py --enumerate          # 打印/落盘 targets.json
    python tools/falsify.py --run                # 跑全部 mutant（默认 4 并发）
    python tools/falsify.py --run --only m-g5    # 只跑某几条（逗号分隔 id 或 target）
    python tools/falsify.py --run --group audio  # 只跑某个分组
    python tools/falsify.py --self-test          # 证明本工具自己会红（3 个负例）
    python tools/falsify.py --report             # 只读上次报告渲染表格

诚实下限：证明不了的目标写进 tools/mutants/benched.json（为什么不能注入 / 证到哪一层 /
证据行号），benched 会在报告里单列并打印数量。benched != pass。
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures as cf
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

def _setup_stdio():
    """非 tty（管道 / CI 日志）时切 UTF-8：否则 Windows 下报告里的中文全成乱码。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                           # noqa: BLE001
            pass


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skills", "video-studio")
SCRIPTS = os.path.join(SKILL, "scripts")
SELFCHECK = os.path.join(SCRIPTS, "selfcheck.py")
CI_CHECK = os.path.join(ROOT, "tools", "ci_check.py")
MUT_DIR = os.path.join(ROOT, "tools", "mutants")
TARGETS_JSON = os.path.join(MUT_DIR, "targets.json")
BENCHED_JSON = os.path.join(MUT_DIR, "benched.json")
SCOPE_JSON = os.path.join(MUT_DIR, "scope.json")
REPORT_JSON = os.path.join(ROOT, "work", "falsify-report.json")

# 判据本体与测试本体不许被 mutant 改：能改测试的变异测试是"自证通过"。
PROTECTED = {
    os.path.normcase(SELFCHECK),
    os.path.normcase(CI_CHECK),
}
# 副本里的绝对路径和仓库里的常量永远不等，所以要按**相对路径**判；否则"改测试"只会
# 靠后面 sha256 兜底，protect 自身形同虚设（复核 agent 实测出来的漏洞）。
PROTECTED_REL = {
    os.path.normcase("skills/video-studio/scripts/selfcheck.py"),
    os.path.normcase("tools/ci_check.py"),
}
# 哨兵用例：纯 Python、无 ffmpeg、0.7s 内出结果。它必须始终 PASS ——
# 否则说明 mutant 把模块/环境弄炸了，目标用例的失败不足为证。
SENTINEL_CASE = "1"
PY = sys.executable or "python"
COPY_IGNORE = shutil.ignore_patterns(
    ".git", "node_modules", "__pycache__", "*.pyc", "work", "out",
    ".tmpcheck", ".venv", "venv", "*.tgz")


# --------------------------------------------------------------- 目标枚举（从代码）
def _assign_list(path, name):
    """返回模块里某个 "NAME = [ ... ]" 赋值的元素源码段（ast，不执行代码）。"""
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            tgt = node.targets[0]
            if isinstance(tgt, ast.Name) and tgt.id == name and isinstance(node.value, ast.List):
                return node.value.elts
    return []


def enum_selfcheck():
    out = []
    for elt in _assign_list(SELFCHECK, "CASES"):
        if not (isinstance(elt, ast.Tuple) and len(elt.elts) >= 2):
            continue
        label = getattr(elt.elts[0], "value", "")
        fn = getattr(elt.elts[1], "id", "")
        if not isinstance(label, str):
            continue
        num = label.split()[0] if label.split() else ""
        out.append({"id": "sc:" + num, "name": label, "fn": fn, "kind": "selfcheck"})
    return out


def enum_ci():
    out = []
    for elt in _assign_list(CI_CHECK, "checks"):
        if not (isinstance(elt, ast.Tuple) and len(elt.elts) >= 2):
            continue
        label = getattr(elt.elts[0], "value", "")
        fn = getattr(elt.elts[1], "id", "")
        if not isinstance(label, str):
            continue
        num = label.split()[0] if label.split() else ""
        out.append({"id": "ci:" + num, "name": label, "fn": fn, "kind": "ci"})
    return out


LEDGER_RE = re.compile(r'lg\.(?:ok|fail|skip)\(\s*"(G\d{1,2}|R\d)"')


def enum_ledger():
    seen = {}
    for fn in sorted(os.listdir(SCRIPTS)):
        if not fn.endswith(".py"):
            continue
        p = os.path.join(SCRIPTS, fn)
        try:
            src = open(p, encoding="utf-8").read()
        except OSError:
            continue
        for m in LEDGER_RE.finditer(src):
            gid = m.group(1)
            if gid not in seen:
                line = src[:m.start()].count(chr(10)) + 1
                seen[gid] = {"id": "ledger:" + gid, "name": gid + " 账本判据",
                             "fn": "", "kind": "ledger", "where": fn + ":" + str(line)}
    return list(seen.values())


def enumerate_targets(verbose=False):
    targets = enum_selfcheck() + enum_ci() + enum_ledger()
    os.makedirs(MUT_DIR, exist_ok=True)
    with open(TARGETS_JSON, "w", encoding="utf-8") as fh:
        json.dump({"targets": targets}, fh, ensure_ascii=False, indent=1)
    if verbose:
        by_kind = {}
        for t in targets:
            by_kind[t["kind"]] = by_kind.get(t["kind"], 0) + 1
        print("targets=%d  %s" % (len(targets), by_kind))
    return targets


# --------------------------------------------------------------- mutant 载入与校验
def load_mutants(group=None):
    mutants = []
    wanted = {g.strip() for g in str(group or "").split(",") if g.strip()}
    if not os.path.isdir(MUT_DIR):
        return mutants
    for fn in sorted(os.listdir(MUT_DIR)):
        if not fn.endswith(".json") or fn in ("targets.json", "benched.json", "scope.json"):
            continue
        data = json.load(open(os.path.join(MUT_DIR, fn), encoding="utf-8"))
        rows = data.get("mutants") if isinstance(data, dict) else data
        for row in rows or []:
            row.setdefault("source_file", fn)
            row.setdefault("equivalent", False)
            if wanted and row.get("group") not in wanted:
                continue
            mutants.append(row)
    return mutants


def load_benched():
    if not os.path.isfile(BENCHED_JSON):
        return []
    data = json.load(open(BENCHED_JSON, encoding="utf-8"))
    return data.get("benched", data if isinstance(data, list) else [])


def load_scope_config(path=None):
    """读取显式责任矩阵 tools/mutants/scope.json（与 mutants 声明无关）。

    格式：{"schema": 1, "jobs": {<job>: {"groups": [...], "targets": [...]}}}。
    旧实现把 `--scope` 定义成"本次选中 mutant 的 targets 并集"，于是新增的目标只要没有
    任何 mutant 声明，就永远不在责任范围内（UNCOVERED 恒 0）——那是假绿。现在范围只来自
    这份显式配置；配置缺失/格式错直接报错，不回落成从 mutants 反推。
    """
    p = path or SCOPE_JSON
    if not os.path.isfile(p):
        raise ValueError("缺 scope 配置：%s（--scope 需要显式的责任矩阵，不能从选中 mutants 反推）" % p)
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ValueError("scope 配置读不了/不是合法 JSON：%s" % exc) from None
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("jobs"), dict) or not data["jobs"]:
        raise ValueError("scope 配置格式不对：需要 {schema: 1, jobs: {name: {groups: [...], targets: [...]}}}")
    jobs = {}
    for name, spec in data["jobs"].items():
        if not isinstance(name, str) or not name or name == "all":
            raise ValueError("scope.jobs 的 job 名必须是非空字符串且不能叫 all：%r" % (name,))
        if not isinstance(spec, dict):
            raise ValueError("scope.jobs.%s 必须是对象" % name)
        groups, targets = spec.get("groups"), spec.get("targets")
        if not isinstance(groups, list) or not all(isinstance(g, str) and g for g in groups):
            raise ValueError("scope.jobs.%s.groups 必须是非空字符串数组" % name)
        if not isinstance(targets, list) or not all(isinstance(t, str) and t for t in targets):
            raise ValueError("scope.jobs.%s.targets 必须是非空字符串数组" % name)
        if len(set(groups)) != len(groups):
            raise ValueError("scope.jobs.%s.groups 有重复项" % name)
        if len(set(targets)) != len(targets):
            raise ValueError("scope.jobs.%s.targets 有重复项" % name)
        jobs[name] = {"groups": list(groups), "targets": list(targets)}
    return jobs


def scope_problems(jobs, target_index, mutants):
    """核对显式 scope 配置与当前 targets/mutants 的一致性；返回问题列表（空=通过）。

    三类硬约束：
      1. 所有 job 的 targets 并集必须恰好覆盖当前枚举出的全部目标（不能漏）。
      2. scope 里不能有枚举不存在的目标（改 ID 后忘了改 scope 会立刻报）。
      3. mutants 自己声明的 target 必须都存在于枚举结果里（拼错 target 会立刻报，
         不再出现"声明了一个不存在的目标却显示已证伪"的虚高）。
    注意这里只做校验，不把 mutants 的声明写回 scope。各 job 的分工（如 gamma 的 sc
    目标归 repo、alpha/beta 的同名目标归 skill）以 scope.json 的 targets 为准。
    """
    universe = set(target_index)
    group_targets = {}
    for m in mutants:
        g = str(m.get("group"))
        group_targets.setdefault(g, set()).update(resolve_targets(m))
    problems = []
    declared = set()
    for ts in group_targets.values():
        declared |= ts
    unknown_declared = sorted(declared - universe)
    if unknown_declared:
        problems.append("mutants 声明了枚举中不存在的目标：%s" % ", ".join(unknown_declared[:12]))
    union = set()
    for name, spec in jobs.items():
        ts = set(spec["targets"])
        union |= ts
        unknown = sorted(ts - universe)
        if unknown:
            problems.append("scope.jobs.%s 含枚举中不存在的目标：%s" % (name, ", ".join(unknown[:12])))
        for g in spec["groups"]:
            if g not in group_targets:
                problems.append("scope.jobs.%s 列出的 group=%r 没有任何 mutant" % (name, g))
    missing = sorted(universe - union)
    if missing:
        problems.append("scope 各 job 的 targets 并集漏了 %d 个枚举目标：%s"
                        % (len(missing), ", ".join(missing[:20])))
    return problems


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_targets(mutant):
    ts = mutant.get("targets") or ([mutant["target"]] if mutant.get("target") else [])
    return [str(t) for t in ts]


def probe_for(mutant, target_index):
    """返回 {kind, value}：默认按**第一个 selfcheck 目标**选例，ci 目标整跑 ci_check。"""
    probe = mutant.get("probe")
    if probe:
        return probe
    metas = [target_index.get(t) for t in resolve_targets(mutant)]
    for meta in metas:
        if meta and meta["kind"] == "selfcheck":
            return {"kind": "case", "value": meta["id"].split(":")[1]}
    for meta in metas:
        if meta and meta["kind"] == "ci":
            return {"kind": "ci", "value": meta["id"].split(":")[1]}
    return None


# --------------------------------------------------------------- 单 mutant 执行
def _run(cmd, cwd, timeout):
    t0 = time.time()
    try:
        # 子进程一律禁止写 .pyc：--env-skip 流程会"还原原文件跑基线 -> 重新写回同长度的变异"，
        # 若基线跑出了 __pycache__，同秒 mtime + 同尺寸会让注入后的探针命中旧字节码（实测
        # --self-test 的 env-skip 真实变异被误记为 SURVIVED）。显式设置后任何宿主环境都不再复现。
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout, text=True, encoding="utf-8", errors="replace", env=env)
        return {"rc": p.returncode, "out": p.stdout or "", "s": time.time() - t0}
    except subprocess.TimeoutExpired:
        return {"rc": -9, "out": "<timeout>", "s": time.time() - t0}


def _case_run(scratch, selector, timeout):
    return _run([PY, os.path.join(scratch, "skills", "video-studio", "scripts", "selfcheck.py"),
                 "--case", str(selector)], scratch, timeout)


def _ci_run(scratch, timeout):
    return _run([PY, os.path.join(scratch, "tools", "ci_check.py")], scratch, timeout)


def _script_argv(argv, scratch):
    """把 script probe 的 argv 变成真实命令行：@python -> sys.executable；相对脚本路径按副本根。

    显式写 "python" 在 Windows 上可能不存在；"@python" 让自证/CI 始终用启动本工具的
    同一个解释器。argv[1:] 里以 tools/ 或 skills/ 开头的相对路径补成副本内绝对路径，
    其余原样传给被测脚本。
    """
    out = []
    for i, token in enumerate(list(argv or [])):
        s = str(token)
        if i == 0:
            out.append(PY if s == "@python" else s)
            continue
        if s.startswith(("tools/", "skills/")) or s.startswith(("tools\\", "skills\\")):
            out.append(os.path.join(scratch, *s.replace("\\", "/").split("/")))
        else:
            out.append(s)
    return out


def _script_baseline(scratch, probe, timeout):
    """script 探针基线：未注入时必须 rc=0；否则探针自己坏了，注入后的红不能算 KILLED。"""
    r = _run(_script_argv(probe.get("argv"), scratch), scratch, timeout)
    return r, r["rc"] == 0


SUMMARY_RE = re.compile(r"PASS (\d+) / FAIL (\d+) / SKIP (\d+)")


def _summary_counts(out):
    """解析 selfcheck 汇总行。必须按数字判，不能搜 "FAIL" 子串 —— 汇总行本身含 "FAIL 0"。"""
    # 取**最后一条**汇总行：生产代码可以在前面先打印一行伪造的汇总，
    # 真汇总永远是进程末尾那条。取第一条会被"先骗一句再正常跑完"绕过。
    found = SUMMARY_RE.findall(out or "")
    if not found:
        # 缺汇总行 = 没证据，按"未杀死"处理（返回 (0,0) 让 FAIL>=1 不成立）。
        # 早先返回 (0,1) 会让"一行伪造 FAIL 行 + 进程退出"直接判红（复核 agent 实测）。
        return (0, 0)
    pass_n, fail_n, _skip = found[-1]
    return (int(pass_n), int(fail_n))


SUMMARY3_RE = re.compile(r"PASS (\d+) / FAIL (\d+) / SKIP (\d+)")


def _summary_triple(out):
    """最后的 PASS/FAIL/SKIP 三元组；没有汇总行返回 None（没证据）。"""
    found = SUMMARY3_RE.findall(out or "")
    if not found:
        return None
    p, f, s = found[-1]
    return (int(p), int(f), int(s))


SKIP_LINE_RE = re.compile(r"^\s*SKIP\s+(\S+)", re.MULTILINE)


def _skipped_case_numbers(out):
    return {m.group(1) for m in SKIP_LINE_RE.finditer(out or "")}


FAIL_LINE_RE = re.compile(r"^\s*FAIL\s+(\S+)", re.MULTILINE)


def _failed_case_numbers(out):
    """从输出里取"哪些编号的用例报了 FAIL"。

    必须按行首的 FAIL <编号> 判，不能做子串搜索：对抗测试会伪造一行
    `  FAIL 20 sfxkit …` 并让进程 exit 1，子串判据会把 import 崩溃记成 killed。
    """
    return {m.group(1) for m in FAIL_LINE_RE.finditer(out or "")}


def _out_shows_killed(out, want):
    """输出是否足以证明"目标用例自己失败了"。

    两个条件缺一不可：
      * 行首恰好有 `FAIL <want>` —— 目标用例自己报了失败；
      * 汇总行 FAIL >= 1 —— 整体结论也承认有失败。
    只满足第一条时，模块在 import 期伪造一行 FAIL 再 exit(1)，汇总里仍是
    `FAIL 0`（用例其实 SKIP 或被绕过），那种"伪造的认证"不能被记成 killed。
    """
    return _summary_counts(out)[1] >= 1 and want in _failed_case_numbers(out)


def _baseline_runnable(scratch, probe, timeout):
    """未变异时这条探针能不能真的跑起来？

    返回值：True = 基线正常执行了目标；False = 基线正常执行、但目标在本机明确 SKIP
    （缺 ffmpeg/npm/字体/跨机金帧指纹，== ENV_SKIP）；None = 基线自身坏了（崩溃、非零退出、
    缺汇总行等），调用方必须记 DIRTY 而不是 ENV_SKIP —— 把基线崩溃记成 ENV_SKIP 等于让
    --env-skip --strict 放过被改崩的自检脚本。
    """
    if probe["kind"] == "case":
        num = str(probe["value"])
        r = _case_run(scratch, num, timeout)
        triple = _summary_triple(r["out"])
        if triple is None:
            return None
        p, f, skip = triple
        if r["rc"] == 0 and f == 0:
            # --case N 只跑一条：skip==1 且确切是该用例 SKIP 才是"本机没跑成"（缺字体/缺 ffmpeg/
            # 跨机指纹）；crash + 伪造汇总行、别的用例 SKIP 都不算。
            if skip == 1 and p == 0 and num in _skipped_case_numbers(r["out"]):
                return False
            return True
        # 有些环境缺依赖时用例不是 return "skip"，而是直接 FAIL（例如没有 ffmpeg 的 repo job：
        # t_true_peak 调 ffmpeg 抛 FileNotFoundError，selfcheck.run 记 FAIL、main 退 1、汇总行
        # 仍是真实产出）。这种"目标用例自己因缺外部可执行文件而失败"也是环境不可观测，不是
        # 判据被杀：返回 False（ENV_SKIP）。只认目标编号所在 FAIL 行明确写 FileNotFoundError，
        # 其它非零退出/崩溃/别的用例 FAIL 仍是 None → DIRTY。
        fail_re = re.compile(r"^\s*FAIL\s+" + re.escape(num) + r"\b.*FileNotFoundError\s*:", re.MULTILINE)
        if r["rc"] == 1 and f >= 1 and p == 0 and skip == 0 and fail_re.search(r["out"] or ""):
            return False
        return None
    if probe["kind"] == "ci":
        r = _ci_run(scratch, timeout)
        if r["rc"] not in (0, 1):
            return None
        triple = _summary_triple(r["out"])
        if triple is None:
            return None
        num = str(probe["value"])
        skipped = False
        for line in r["out"].splitlines():
            head = line.strip().split()
            if len(head) >= 2 and head[0] == "SKIP" and head[1] == num:
                skipped = True
                break
        if skipped:
            return False if r["rc"] == 0 else None
        return True
    return True


def _target_failed(scratch, meta, probe, timeout):
    """目标是否真的变红了（不是只看退出码：要看那条用例自己报 FAIL）。"""
    if probe["kind"] == "case":
        r = _case_run(scratch, probe["value"], timeout)
        return r, (r["rc"] != 0 and _out_shows_killed(r["out"], str(probe["value"])))
    if probe["kind"] == "ci":
        r = _ci_run(scratch, timeout)
        num = str(probe["value"])
        hit = any(line.strip().startswith("FAIL") and (" " + num + " ") in (" " + line)
                  for line in r["out"].splitlines())
        return r, (r["rc"] != 0 and hit)
    if probe["kind"] == "script":
        r = _run(_script_argv(probe.get("argv"), scratch), scratch, timeout)
        # 语法炸/import 崩也会 rc!=0：可选的 fail_must 子串把"被测判据真的报红"与
        # "探针自己崩了"分开（script probe 用于 CI 都不跑的接线层，如 render 的 G17）。
        marker = probe.get("fail_must")
        if r["rc"] == 0:
            return r, False
        return r, (not isinstance(marker, str) or not marker or marker in (r["out"] or ""))
    raise ValueError("unknown probe kind: %r" % (probe,))


def run_mutant(mutant, target_index, scratch, timeout=240):
    mid = str(mutant.get("id") or "<no-id>")
    t0 = time.time()
    expect = mutant.get("expect")
    verdict = {"id": mid, "targets": resolve_targets(mutant), "verdict": "ERROR",
               "expect": expect or "KILLED",
               "why": mutant.get("why", ""), "detail": "", "elapsed": 0.0}
    # expect 只对 review / selftest 组开放：主组写"预期不被杀死"等于给假门禁开逃生门。
    if expect and mutant.get("group") not in ("review", "selftest"):
        verdict["verdict"] = "DIRTY"
        verdict["detail"] = "只有 review/selftest 组可以声明 expect（主组必须被 KILLED）"
        return verdict
    declared_equiv = bool(mutant.get("equivalent"))
    if declared_equiv:
        # 等价声明不能免检：缺 file/find 的"等价"只是作者一面之词。声明等价也照常注入补丁、
        # 编译并跑探针：目标仍然全绿才允许记 EQUIVALENT；补丁坏/探针红都不是等价。
        if not (mutant.get("file") and isinstance(mutant.get("find"), str) and mutant.get("find")):
            verdict["verdict"] = "DIRTY"
            verdict["detail"] = "声明等价但缺 file/find，无法核对"
            verdict["elapsed"] = round(time.time() - t0, 2)
            return verdict
        if not str(mutant.get("equivalent_reason") or "").strip():
            verdict["verdict"] = "DIRTY"
            verdict["detail"] = "声明等价但没写 equivalent_reason"
            verdict["elapsed"] = round(time.time() - t0, 2)
            return verdict

    rel = mutant.get("file")
    find = mutant.get("find")
    repl = mutant.get("replace")
    if not (rel and isinstance(find, str) and find and isinstance(repl, str)):
        verdict["detail"] = "mutant 缺 file/find/replace"
        return verdict
    # PROTECTED 必须先于"文件是否存在"判：否则 file 写成不存在的路径会返回 ERROR，
    # 让"改测试本体"这类作弊看起来只是笔误。
    rel_norm = os.path.normcase(rel.replace("\\", "/"))
    if rel_norm in PROTECTED_REL:
        verdict["verdict"] = "DIRTY"
        verdict["detail"] = "拒绝：mutant 不许改测试/判据本体（%s）" % rel
        return verdict
    path = os.path.join(scratch, rel)
    if not os.path.isfile(path):
        verdict["detail"] = "找不到目标文件 " + rel
        return verdict

    probe = probe_for(mutant, target_index)
    if not probe:
        verdict["detail"] = "无法推断 probe（ledger 目标必须显式写 probe）"
        return verdict
    if probe["kind"] == "script":
        br, baseline_ok = _script_baseline(scratch, probe, timeout)
        if not baseline_ok:
            verdict["verdict"] = "DIRTY"
            verdict["detail"] = "script 探针基线未通过（未注入时 rc=%s）：%s" % (
                br["rc"], (br.get("out") or "").strip().splitlines()[-1][:160] if br.get("out") else "")
    probed = None
    for t in resolve_targets(mutant):
        meta = target_index.get(t) or {}
        if probe["kind"] == "case" and meta.get("kind") == "selfcheck" and t.split(":")[1] == str(probe["value"]):
            probed = t
            break
        if probe["kind"] == "ci" and meta.get("kind") == "ci" and t.split(":")[1] == str(probe["value"]):
            probed = t
            break
    verdict["probed"] = probed

    src_before = open(path, "rb").read()
    n = src_before.decode("utf-8").count(find)
    if n != 1:
        verdict["detail"] = "find 文本在 %s 里出现 %d 次（必须恰好 1 次）" % (rel, n)
        return verdict
    test_hashes = {p: _sha256(os.path.join(scratch, p)) for p in
                   ("skills/video-studio/scripts/selfcheck.py", "tools/ci_check.py")}
    env_skip = bool(mutant.get("env_skip_aware"))
    patched_bytes = src_before.decode("utf-8").replace(find, repl, 1).encode("utf-8")
    try:
        with open(path, "wb") as fh:
            fh.write(patched_bytes)
        # 只有 .py 需要编译：对 README / schema 做 py_compile 会把正常文本记成 SyntaxError。
        if path.endswith(".py"):
            # 用内存 compile 做语法检查，不写 __pycache__：py_compile 会为**变异后的**源码落 .pyc，
            # 随后还原 src_before 跑基线时若文件大小与 mtime（秒）都没变，Python 会命中这份
            # 变异字节码，把正常基线误判成失败（--env-skip 下大量 DIRTY，实测 14 条）。
            comp = _run([PY, "-c", "import sys; p=sys.argv[1]; compile(open(p,'rb').read(), p, 'exec')", path],
                        scratch, 120)
            if comp["rc"] != 0:
                verdict["verdict"] = "DIRTY"
                lines = comp["out"].strip().splitlines()
                verdict["detail"] = "补丁后有 SyntaxError：" + (lines[-1][:200] if lines else "SyntaxError")
                return verdict
        for p, h in test_hashes.items():
            if _sha256(os.path.join(scratch, p)) != h:
                verdict["verdict"] = "DIRTY"
                verdict["detail"] = "测试文件被改动：" + p
                return verdict
        if env_skip:
            # 基线（未注入）必须用**原文件**跑，所以先还原、跑完再重新打补丁；
            # 该判断必须放在补丁语法编译之后——否则语法炸的补丁在缺 ffmpeg 的机器上会先命中
            # “基线 ENV_SKIP”而被放过（自测 broken/lying 在无 ffmpeg 环境实测假绿）。
            with open(path, "wb") as fh:
                fh.write(src_before)
            baseline_ok = _baseline_runnable(scratch, probe, timeout)
            with open(path, "wb") as fh:
                fh.write(patched_bytes)
            if baseline_ok is None:
                verdict["verdict"] = "DIRTY"
                verdict["detail"] = "基线探针自身崩溃/非零退出/缺汇总行，不能按缺依赖记 ENV_SKIP"
                verdict["elapsed"] = round(time.time() - t0, 2)
                return verdict
            if baseline_ok is False:
                verdict["verdict"] = "ENV_SKIP"
                verdict["eventual"] = "这台机器缺依赖，基线探针本身就没跑起来（SKIP != 通过，也不等于假门禁）"
                verdict["elapsed"] = round(time.time() - t0, 2)
                return verdict
        meta = target_index.get(resolve_targets(mutant)[0])
        tr, failed = _target_failed(scratch, meta, probe, timeout)
        # 注入后目标用例本身 SKIP 了（Linux 上金帧基线字体指纹不同、repo job 没 ffmpeg 等）：
        # 这不是"判据杀不掉"，是"这台机器根本看不到这条判据"。必须记 ENV_SKIP 而不是
        # SURVIVED —— 否则 CI 会在没有依赖的机器上把健康判据报成假门禁（3.9.3 首次推送实测）。
        skipped_now = False
        if probe["kind"] == "case":
            skipped_now = str(probe["value"]) in _skipped_case_numbers(tr["out"])
        elif probe["kind"] == "ci":
            num = str(probe["value"])
            skipped_now = any(line.strip().startswith("SKIP") and (" " + num + " ") in (" " + line)
                              for line in tr["out"].splitlines())
        if skipped_now and not failed and tr["rc"] == 0:
            verdict["verdict"] = "ENV_SKIP"
            verdict["eventual"] = "目标用例在本机 SKIP（缺依赖/跨机指纹），注入无法被观察"
            verdict["elapsed"] = round(time.time() - t0, 2)
            return verdict
        # 目标本身就是哨兵用例时，"哨兵必须通过"与"目标必须失败"互相矛盾：
        # 这种 mutant 只验目标失败，改用汇总行的用例总数兜底（--case N 只跑 N 条）。
        same_as_sentinel = (probe["kind"] == "case" and str(probe["value"]) == SENTINEL_CASE)
        if same_as_sentinel:
            sent_ok = tr["rc"] in (0, 1) and _summary_counts(tr["out"])[1] + _summary_counts(tr["out"])[0] <= 1
        else:
            sent = _case_run(scratch, SENTINEL_CASE, timeout)
            sent_pass, sent_fail = _summary_counts(sent["out"])
            sent_ok = sent["rc"] == 0 and sent_fail == 0 and sent_pass >= 1
        if not sent_ok:
            verdict["verdict"] = "DIRTY"
            verdict["detail"] = "哨兵用例都没过：失败原因不是被测判据（%s）" % sent["out"].strip().splitlines()[-1][:160]
        elif failed and declared_equiv:
            verdict["verdict"] = "DIRTY"
            verdict["detail"] = "声明等价但补丁让目标变红（不是等价变换）：" + (tr["out"].strip().splitlines() or [""])[-1][:160]
        elif failed:
            verdict["verdict"] = "KILLED"
            verdict["detail"] = (tr["out"].strip().splitlines() or [""])[-1][:200]
        elif probe["kind"] == "script" and tr["rc"] != 0:
            # 非零退出但输出里没有 fail_must 标记：多半是探针崩了，不能算判据被杀。
            verdict["verdict"] = "DIRTY"
            verdict["detail"] = "script 探针 rc=%s 但输出缺少 fail_must=%r：%s" % (
                tr["rc"], probe.get("fail_must", ""), (tr["out"].strip().splitlines() or [""])[-1][:160])
        elif declared_equiv:
            # 补丁真的应用了、编译通过、哨兵与目标探针都绿，才承认作者声明的等价。
            verdict["verdict"] = "EQUIVALENT"
            verdict["expect"] = "EQUIVALENT"
            verdict["detail"] = mutant.get("equivalent_reason") or "声明等价并验证探针仍绿"
        else:
            verdict["verdict"] = "SURVIVED"
            verdict["detail"] = "目标用例没红（rc=%s）" % tr["rc"]
    finally:
        with open(path, "wb") as fh:
            fh.write(src_before)
    got = verdict["verdict"]
    if expect and got != expect:
        verdict["verdict"] = "MISMATCH"
        verdict["actual"] = got
        verdict["detail"] = "预期 %s，实际 %s：%s" % (expect, got, verdict.get("detail", ""))
    verdict["elapsed"] = round(time.time() - t0, 2)
    return verdict


# --------------------------------------------------------------- 并行执行
def _worker_scratch(base, idx):
    d = os.path.join(base, "w%s" % idx)
    if os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(ROOT, d, ignore=COPY_IGNORE, symlinks=True)
    return d


def run_all(mutants, target_index, jobs=4, timeout=240, keep_scratch=False):
    base = os.path.join(ROOT, ".tmpcheck", "falsify")
    os.makedirs(base, exist_ok=True)
    results = [None] * len(mutants)
    # 每个**线程**独占一份副本。以前按 `idx % jobs` 分槽，但线程池不保证 idx 与线程绑定，
    # 两个线程会同时重建同一个 w0 —— 实测报 "FileExistsError: 当文件已存在时无法创建该文件"
    # 与 "FileNotFoundError: .../sfxkit.py"（副本被别人的 rmtree 删掉），把真实结论淹掉。
    local = threading.local()

    def task(item):
        scratch = getattr(local, "scratch", None)
        if scratch is None:
            scratch = _worker_scratch(base, "t%d-%d" % (threading.get_ident(), item[0]))
            local.scratch = scratch
        try:
            result = run_mutant(item[1], target_index, scratch, timeout)
            # 复位被 mutant 改过的文件已由 run_mutant 的 finally 处理；副本直接复用。
            return result
        finally:
            if not keep_scratch:
                shutil.rmtree(scratch, ignore_errors=True)
                local.scratch = None

    with cf.ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        futs = {ex.submit(task, it): it[0] for it in enumerate(mutants)}
        for fut in cf.as_completed(futs):
            idx = futs[fut]
            try:
                results[idx] = fut.result()
            except Exception as e:                                  # noqa: BLE001
                results[idx] = {"id": mutants[idx].get("id"), "verdict": "ERROR",
                                "detail": "%s: %s" % (type(e).__name__, e), "elapsed": 0.0,
                                "targets": resolve_targets(mutants[idx])}
            r = results[idx]
            print("[%d/%d] %-9s %s" % (sum(1 for x in results if x) if False else idx + 1,
                                       len(mutants), r.get("verdict"), r.get("id")),
                  flush=True)
    return results


# --------------------------------------------------------------- 汇总
def summarize(mutants, results, target_index, benched, allow_env_skip=False, scope=None):
    killed_targets = set()
    env_skipped = set()
    equiv_targets = set()
    for m, r in zip(mutants, results):
        if not r:
            continue
        if r["verdict"] == "KILLED":
            # sc 目标只算被 probe 的那个（plural targets 共享一个 --case 探针，全算会虚高）；
            # 但 ledger / ci 目标本来就只能**间接**观测（账本行由某个 selfcheck 用例覆盖），
            # 拿 probe 用例去比对会让 13 个 ledger 目标永远记 survivor —— 那是统计 bug，
            # 不是假门禁。所以这两类按 mutant 自己声明的 targets 计入。
            for t in resolve_targets(m):
                if t.startswith(("ledger:", "ci:")):
                    killed_targets.add(t)
                elif r.get("probed"):
                    killed_targets.add(r["probed"])
        elif r["verdict"] == "ENV_SKIP":
            env_skipped.update(resolve_targets(m))
        elif r["verdict"] == "EQUIVALENT":
            equiv_targets.update(resolve_targets(m))
    benched_all = {b["target"] for b in benched if b.get("target")}
    # scope：CI 按 job 拆跑时，每个 job 只负责一部分目标。范围由调用方传入的显式配置
    # （tools/mutants/scope.json）或全量 target_index 决定，**不再**从本次选中 mutants
    # 反推；不收窄 benched 也会让 targets_covered 扣出负数（旧实现实测 = -2）。
    all_targets = [t for t in target_index if not scope or t in scope]
    in_scope = set(all_targets)
    benched_targets = benched_all & in_scope
    injected = set()
    survived = set()
    for m, r in zip(mutants, results):
        if not r:
            continue
        injected.update(resolve_targets(m))
        if r["verdict"] in ("SURVIVED", "DIRTY", "ERROR"):
            survived.update(resolve_targets(m))
    # review 组用 expect 声明"预期就是 SURVIVED"的目标不算失败：它们证明的是工具能识破伪造，
    # 不是判据在守。把它们计入 --strict 会让对抗组永远红，等于逼人删掉对抗组。
    expected_ok = set()
    for m, r in zip(mutants, results):
        # 只算"预期就不是 KILLED"且真的符合的那些（对抗组）；KILLED mutant 的 probed
        # 目标不能借此混进 expected_ok —— 那会让 168 个已证伪目标都被标成"预期幸存"。
        if (r and r.get("expect") and r.get("expect") != "KILLED"
                and r.get("verdict") == r.get("expect")):
            expected_ok.update(resolve_targets(m))
            expected_ok.update(t for t in [r.get("probed")] if t)
    # ENV_SKIP 只有在 --env-skip 下才排除出失败：它记录的是"本机基线就 SKIP"（缺 ffmpeg /
    # npm / 字体的 job 上必然发生），而不是"判据被杀不掉"。默认仍按缺口算，避免本地拿它偷懒。
    skip_targets = env_skipped if allow_env_skip else set()
    survivors = [t for t in all_targets if t not in killed_targets
                 and t not in benched_targets and t not in equiv_targets
                 and t not in skip_targets]
    # 两类缺口必须分开报：没注入（UNCOVERED）和注入却没杀死（SURVIVED）。
    # 合成一个"幸存"数字会让"只写了 11 条 mutant"看起来像"矩阵已跑完但有漏网"。
    uncovered = [t for t in all_targets if t not in injected
                 and t not in benched_targets]
    counts = {}
    for r in results:
        if r:
            counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    return {
        "targets": len(all_targets),
        "targets_universe": len(target_index),
        "targets_out_of_scope": sorted(set(target_index) - in_scope),
        "targets_covered": len(all_targets) - len(survivors) - len(benched_targets),
        "killed_targets": len(killed_targets & set(all_targets)),
        "benched": len(benched_targets),
        "benched_total": len(benched_all),
        "survivors": survivors,
        "injected_targets": len(injected & set(all_targets)),
        "survived_targets": sorted(survived & set(all_targets)),
        "expected_ok": sorted(expected_ok & set(all_targets)),
        "env_skipped_targets": sorted(env_skipped & set(all_targets)),
        "uncovered_targets": uncovered,
        "mutant_verdicts": counts,
        "mismatches": [r for r in results if r and r["verdict"] == "MISMATCH"],
        "mutants": len(mutants),
    }


def write_report(summary, results, benched, elapsed, groups=None):
    """原子写 + 按组区分文件名。

    并发跑不同组时共写一个 work/falsify-report.json 会互相覆盖（复核 agent 实测：
    review 组跑完打开报告，里面是另一组的行）。文件名带组名，--run 结束时再原子
    覆盖一份汇总。
    """
    d = os.path.dirname(REPORT_JSON)
    os.makedirs(d, exist_ok=True)
    payload = {"summary": summary, "groups": groups or [], "benched": benched,
               "results": results, "elapsed_s": round(elapsed, 2),
               "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
    targets = [REPORT_JSON]
    if groups and len(groups) == 1:
        targets.append(os.path.join(d, "falsify-report-%s.json" % groups[0]))
    for out in targets:
        tmp = out + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, out)
    return REPORT_JSON


def print_report(summary, results, benched, elapsed):
    c = summary["mutant_verdicts"]
    print("-" * 66)
    print("mutants=%d  KILLED=%d EQUIVALENT=%d SURVIVED=%d DIRTY=%d ERROR=%d MISMATCH=%d  %s"
          % (summary["mutants"], c.get("KILLED", 0), c.get("EQUIVALENT", 0),
             c.get("SURVIVED", 0), c.get("DIRTY", 0), c.get("ERROR", 0),
             c.get("MISMATCH", 0), ("%.1fs" % elapsed)))
    print("targets=%d  已证伪=%d  benched=%d  UNCOVERED=%d  SURVIVED=%d  ENV_SKIP=%d"
          % (summary["targets"], summary["killed_targets"], summary["benched"],
             len(summary["uncovered_targets"]), len(summary["survived_targets"]),
             len(summary.get("env_skipped_targets", []))))
    if summary["survived_targets"]:
        print("\n注入后仍未变红（= 假门禁或 mutant 写错）：")
        for t in summary["survived_targets"][:60]:
            if t in summary.get("expected_ok", []):
                continue
            print("  - " + t)
    if summary["uncovered_targets"]:
        print("\n还没注入任何 mutant 的目标（矩阵未完成，不是通过）：")
        for t in summary["uncovered_targets"][:60]:
            print("  - " + t)
        if len(summary["uncovered_targets"]) > 60:
            print("  ... 还有 %d 条（见 %s）" % (len(summary["uncovered_targets"]) - 60, REPORT_JSON))
    unexpected = [t for t in summary["survivors"] if t not in summary.get("expected_ok", [])]
    if unexpected:
        print("\n幸存目标（= 假门禁：没有任何 mutant 能让它红）：")
        for t in unexpected[:60]:
            print("  - " + t)
        if len(unexpected) > 60:
            print("  ... 还有 %d 条（见 %s）" % (len(unexpected) - 60, REPORT_JSON))
    if summary.get("expected_ok"):
        print("\n按 expect 声明为非 KILLED 的目标（对抗组自我校验，不算失败）：%s"
              % ", ".join(summary["expected_ok"]))
    bad = [r for r in results if r and r["verdict"] in ("SURVIVED", "DIRTY", "ERROR", "MISMATCH")]
    if bad:
        print("\n未杀死 / 脏变异：")
        for r in bad[:40]:
            print("  %-9s %-28s %s" % (r["verdict"], str(r.get("id"))[:28],
                                       str(r.get("detail"))[:110]))
    if benched:
        print("\nbenched（证明不了，单列，不算通过）：")
        for b in benched[:40]:
            print("  - %-12s %s" % (b.get("target"), str(b.get("reason"))[:100]))


# --------------------------------------------------------------- 自证（工具必须会红）
def self_test(target_index, scratch):
    """三条负例：no-op mutant 必须 SURVIVED；改测试必须 DIRTY；语法炸必须 DIRTY。"""
    checks = []
    noop = {"id": "selftest-noop", "targets": ["sc:3"], "file": "skills/video-studio/scripts/filmkit.py",
            "find": "def loudness(", "replace": "def loudness(",
            "env_skip_aware": True,
            "why": "no-op：没有破坏任何语义，必须判 SURVIVED"}
    r1 = run_mutant(noop, target_index, scratch)
    # 没装 ffmpeg 的 repo job：case 3 基线自身 FileNotFoundError -> ENV_SKIP（不是 killed）。
    # 装了 ffmpeg 时必须 SURVIVED。两种环境都不允许把 no-op 记成 KILLED。
    checks.append(("no-op mutant 被标 SURVIVED（或环境缺 ffmpeg 时 ENV_SKIP）",
                   r1["verdict"] in ("SURVIVED", "ENV_SKIP"), r1["verdict"]))
    tamper = {"id": "selftest-tamper", "targets": ["sc:3"],
              "file": "skills/video-studio/scripts/selfcheck.py",
              "find": "def t_true_peak():", "replace": "def t_true_peak():  # tampered",
              "why": "改测试文件：必须拒绝"}
    r2 = run_mutant(tamper, target_index, scratch)
    checks.append(("改测试文件被拒 (DIRTY)", r2["verdict"] == "DIRTY", r2["verdict"]))
    broken = {"id": "selftest-broken", "targets": ["sc:3"],
              "file": "skills/video-studio/scripts/filmkit.py",
              "find": "def loudness(", "replace": "def loudness(:",
              "env_skip_aware": True,
              "why": "语法炸：必须记 DIRTY 而不是 KILLED"}
    r3 = run_mutant(broken, target_index, scratch)
    checks.append(("语法炸记 DIRTY 不是 KILLED", r3["verdict"] == "DIRTY", r3["verdict"]))
    # 判据本身的两条负例（纯字符串，不依赖真实模块行为）：
    fake = "  FAIL 20 sfxkit 伪造\n-\nPASS 0 / FAIL 0 / SKIP 1\n"
    checks.append(("伪造 FAIL 行 + 汇总结论 FAIL 0 不算 killed",
                   not _out_shows_killed(fake, "20"), "伪造被判通过"))
    real = "  FAIL 20 sfxkit 真红\n-\nPASS 0 / FAIL 1 / SKIP 0\n"
    checks.append(("真 FAIL 行 + 汇总 FAIL 1 才算 killed",
                   _out_shows_killed(real, "20"), "真红没被认"))
    # 自声明等价不能免检：坏补丁（语法炸）即使写着 equivalent:true 也必须 DIRTY。
    lying = {"id": "selftest-lying-equiv", "targets": ["sc:3"],
             "file": "skills/video-studio/scripts/filmkit.py",
             "find": "def loudness(", "replace": "def loudness(:",
             "env_skip_aware": True,
             "equivalent": True, "equivalent_reason": "自称等价"}
    r4 = run_mutant(lying, target_index, scratch)
    checks.append(("自称等价但补丁坏被拒 (DIRTY)", r4["verdict"] == "DIRTY", r4["verdict"]))
    # 基线探针崩溃/非零退出不能记成 ENV_SKIP：先用正常桩确认 True，再注入崩溃桩。
    orig_case_run = globals()["_case_run"]
    try:
        globals()["_case_run"] = lambda *_a, **_k: {"rc": 0, "out": "PASS 1 / FAIL 0 / SKIP 0\n", "s": 0.0}
        ok_run = _baseline_runnable(scratch, {"kind": "case", "value": "3"}, 10)
        globals()["_case_run"] = lambda *_a, **_k: {"rc": 9, "out": "", "s": 0.0}
        crashed = _baseline_runnable(scratch, {"kind": "case", "value": "3"}, 10)
        globals()["_case_run"] = lambda *_a, **_k: {"rc": 2, "out": "PASS 0 / FAIL 0 / SKIP 0\n", "s": 0.0}
        forged = _baseline_runnable(scratch, {"kind": "case", "value": "3"}, 10)
        globals()["_case_run"] = lambda *_a, **_k: {"rc": 0, "out": "PASS 0 / FAIL 0 / SKIP 1\n  SKIP 3 缺依赖\n", "s": 0.0}
        skipped = _baseline_runnable(scratch, {"kind": "case", "value": "3"}, 10)
    finally:
        globals()["_case_run"] = orig_case_run
    checks.append(("基线正常跑过探针才判可运行", ok_run is True, ok_run))
    checks.append(("基线崩溃不判 ENV_SKIP (None)", crashed is None, crashed))
    checks.append(("退出码非 0 的伪造汇总不判可运行 (None)", forged is None, forged))
    checks.append(("目标明确 SKIP 且 rc=0 才判缺依赖 (False)", skipped is False, skipped))
    # 真实 CI 形态（无 ffmpeg 的 repo job）：目标用例自身因 FileNotFoundError 记 FAIL、rc=1、
    # 汇总真实产出 → 仍是缺依赖（False），不能 DIRTY；普通断言失败/别的用例报错仍是 None。
    orig_case_run = globals()["_case_run"]
    try:
        globals()["_case_run"] = lambda *_a, **_k: {"rc": 1, "out":
            "  FAIL 3  loudness 测真峰  -> FileNotFoundError: [Errno 2] No such file or directory: 'ffmpeg'\n"
            "PASS 0 / FAIL 1 / SKIP 0\n", "s": 0.0}
        dep_fail = _baseline_runnable(scratch, {"kind": "case", "value": "3"}, 10)
        globals()["_case_run"] = lambda *_a, **_k: {"rc": 1, "out":
            "  FAIL 3  loudness 测真峰  -> AssertionError: 真峰丢了\nPASS 0 / FAIL 1 / SKIP 0\n", "s": 0.0}
        real_fail = _baseline_runnable(scratch, {"kind": "case", "value": "3"}, 10)
        globals()["_case_run"] = lambda *_a, **_k: {"rc": 1, "out":
            "  FAIL 4 别的用例  -> FileNotFoundError: x\nPASS 0 / FAIL 1 / SKIP 0\n", "s": 0.0}
        other_fail = _baseline_runnable(scratch, {"kind": "case", "value": "3"}, 10)
    finally:
        globals()["_case_run"] = orig_case_run
    checks.append(("目标因缺 ffmpeg 记 FAIL+rc=1 判缺依赖 (False)", dep_fail is False, dep_fail))
    checks.append(("目标普通断言失败不判缺依赖 (None)", real_fail is None, real_fail))
    checks.append(("别的用例报 FileNotFoundError 不判缺依赖 (None)", other_fail is None, other_fail))
    # ---- 显式 scope：范围来自 scope.json，不从选中 mutants 反推；benched 按 scope 过滤 ----
    try:
        jobs = load_scope_config()
        scope_err = scope_problems(jobs, target_index, load_mutants())
    except Exception as exc:                                    # noqa: BLE001
        jobs, scope_err = {}, ["加载 scope 配置抛异常：%s" % exc]
    checks.append(("scope.json 与枚举 targets/mutants 一致（并集=全集、无未知目标）",
                   scope_err == [], scope_err[:1]))
    try:
        _union = set()
        _sum = 0
        for _j in jobs.values():
            _union.update(_j["targets"])
            _sum += len(_j["targets"])
        scope_shape_ok = _union == set(target_index) and _sum == len(_union)
    except Exception:                                          # noqa: BLE001
        scope_shape_ok = False
    checks.append(("repo/skill 的 targets 不重不漏覆盖全部 %d 个目标（并集=全集）" % len(target_index),
                   scope_shape_ok, scope_shape_ok))
    try:
        _broken = {"one": {"groups": ["lead"], "targets": list(jobs["repo"]["targets"])[:-1]}}
        _bp = scope_problems(_broken, target_index, load_mutants())
        _caught = any("并集漏了" in p for p in _bp)
    except Exception:                                          # noqa: BLE001
        _caught = False
    checks.append(("scope 配置漏一个 target 会被 scope_problems 当场发现", _caught, _caught))
    _fake_index = {"sc:1": {"id": "sc:1", "kind": "selfcheck"},
                   "sc:2": {"id": "sc:2", "kind": "selfcheck"},
                   "ci:1": {"id": "ci:1", "kind": "ci"}}
    _fake_mut = [{"id": "fake-m", "group": "x", "targets": ["sc:1"]}]
    _fake_res = [{"id": "fake-m", "verdict": "KILLED", "targets": ["sc:1"], "probed": "sc:1", "expect": "KILLED"}]
    _s1 = summarize(_fake_mut, _fake_res, _fake_index, [{"target": "sc:2"}], scope={"sc:1", "ci:1"})
    _ok1 = (_s1["targets"] == 2 and _s1["benched"] == 0 and _s1["benched_total"] == 1)
    checks.append(("summarize 的 benched 只统计 scope 内目标（scope 外 sc:2 不扣 covered）", _ok1,
                   (_s1["targets"], _s1["benched"], _s1["benched_total"], _s1["targets_covered"])))
    _ok2 = (_s1["targets_covered"] == 1 and _s1["targets_universe"] == 3
            and _s1["uncovered_targets"] == ["ci:1"])
    checks.append(("scope 内未注入的 ci:1 如实记 UNCOVERED；covered 不因 scope 外 benched 变负", _ok2,
                   (_s1["targets_covered"], _s1["uncovered_targets"])))
    _s2 = summarize(_fake_mut, _fake_res, _fake_index, [{"target": "sc:2"}], scope={"sc:1", "sc:2"})
    _ok3 = (_s2["targets_covered"] == 1 and _s2["benched"] == 1 and _s2["targets_universe"] == 3
            and _s2["uncovered_targets"] == [])
    checks.append(("scope 内 benched=1 时 targets_covered=1（不再负值）", _ok3,
                   (_s2["targets_covered"], _s2["benched"], _s2["targets_out_of_scope"])))
    _argv = _script_argv(["@python", "tools/platform_gate_selftest.py", "literal"], scratch)
    _argv_ok = (_argv[0] == PY and _argv[1] == os.path.join(scratch, "tools", "platform_gate_selftest.py")
                and _argv[2] == "literal")
    checks.append(("script probe 的 @python 解析为当前解释器、相对路径锚定副本根", _argv_ok, _argv[:2]))
    _sr, _sok = _target_failed(scratch, {}, {"kind": "script",
                                              "argv": ["@python", "-c", "import sys; print('FAIL marker'); sys.exit(1)"],
                                              "fail_must": "FAIL marker"}, 30)
    checks.append(("script probe 输出带 fail_must 的非零退出才算 killed", _sok is True, _sok))
    _sr, _sok = _target_failed(scratch, {}, {"kind": "script",
                                              "argv": ["@python", "-c", "import sys; sys.exit(2)"],
                                              "fail_must": "FAIL marker"}, 30)
    checks.append(("script probe 崩溃(rc!=0)但缺 fail_must 不算 killed", _sok is False, _sok))
    _br, _bok = _script_baseline(scratch, {"argv": ["@python", "tools/platform_gate_selftest.py"]}, 120)
    checks.append(("G17 platform_gate_selftest 基线在副本里为绿（注入前 rc=0）", _bok is True, _br["rc"]))
    # --env-skip 下真实可杀死的 mutant 必须仍记 KILLED：语法检查不能留下变异字节码污染基线。
    # （回归：m-a07 同尺寸替换 + 同秒内恢复曾让 14 个 mutant 全记 DIRTY。）
    env_kill = {"id": "selftest-envskip-real-kill", "targets": ["sc:7"],
                "file": "skills/video-studio/scripts/filmkit.py",
                "find": '        "PlayResX: %d" % W,', "replace": '        "PlayResX: %d" % H,',
                "env_skip_aware": True, "why": "真实变异：PlayResX 写错必须让 #7 真红"}
    r5 = run_mutant(env_kill, target_index, scratch)
    checks.append(("--env-skip 下真实变异仍记 KILLED（基线不命中变异字节码）",
                   r5["verdict"] == "KILLED", r5["verdict"] + ":" + str(r5.get("detail"))[:80]))
    for name, ok, got in checks:
        print("  %s %s（实际 %s）" % ("PASS" if ok else "FAIL", name, got))
    return 0 if all(c[1] for c in checks) else 1


# --------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser(description="门禁证伪矩阵：每条检查都必须被 mutant 打红")
    ap.add_argument("--enumerate", action="store_true", help="从代码枚举目标并写 targets.json")
    ap.add_argument("--run", action="store_true", help="跑 mutant 矩阵")
    ap.add_argument("--only", default="", help="只跑指定 mutant id / target（逗号分隔）")
    ap.add_argument("--group", default="", help="只跑某个分组的 mutant")
    ap.add_argument("--include-review", action="store_true", dest="include_review",
                    help="把对抗组（group=review，带 expect）也并入本次运行")
    ap.add_argument("--env-skip", action="store_true", dest="env_skip",
                    help="允许 ENV_SKIP：基线探针在本机就 SKIP 的目标不算失败（CI 分 job 跑时用）")
    ap.add_argument("--scope", nargs="?", const="all", default=None, metavar="JOB", dest="scope",
                    help="按 tools/mutants/scope.json 的显式责任矩阵结算（JOB=repo/skill；省略 JOB 或 all=全部 job 的并集）")
    ap.add_argument("--jobs", type=int, default=4, help="并发数（默认 4）")
    ap.add_argument("--timeout", type=int, default=240, help="单次探测超时秒（默认 240）")
    ap.add_argument("--self-test", action="store_true", help="证明本工具自己会红")
    ap.add_argument("--strict", action="store_true", help="有幸存目标/未覆盖目标就 exit 1")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    _setup_stdio()

    targets = enumerate_targets(verbose=a.enumerate)
    index = {t["id"]: t for t in targets}
    if a.enumerate:
        print("已写 %s（%d 个目标）" % (TARGETS_JSON, len(targets)))
        return 0

    scratch = os.path.join(ROOT, ".tmpcheck", "falsify-selftest")
    if a.self_test:
        if os.path.isdir(scratch):
            shutil.rmtree(scratch, ignore_errors=True)
        shutil.copytree(ROOT, scratch, ignore=COPY_IGNORE, symlinks=True)
        try:
            return self_test(index, scratch)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)

    all_mutants = load_mutants()
    mutants = load_mutants(group=a.group or None)
    if a.env_skip:
        for m in mutants:
            m["env_skip_aware"] = True
    # review 组是**对抗组**（expect 声明"预期 SURVIVED/DIRTY"），默认不并入主矩阵：
    # 它的结论是"工具能识破伪造"，不该参与 --strict 的"每条检查都能被杀死"结算。
    if a.group != "review" and not getattr(a, "include_review", False):
        mutants = [m for m in mutants if m.get("group") != "review"]
    if a.only:
        want = {s.strip() for s in a.only.split(",") if s.strip()}
        mutants = [m for m in mutants
                   if str(m.get("id")) in want or (want & set(resolve_targets(m)))]
    if not mutants:
        print("没有可跑的 mutant（先写 tools/mutants/*.json）")
        return 2

    t0 = time.time()
    results = run_all(mutants, index, jobs=a.jobs, timeout=a.timeout)
    elapsed = time.time() - t0
    benched = load_benched()
    scope = None
    scope_name = "full"
    partial = False
    if a.scope is not None:
        try:
            jobs = load_scope_config()
        except ValueError as exc:
            print("FAIL scope 配置：%s" % exc)
            return 2
        problems = scope_problems(jobs, index, all_mutants)
        if problems:
            print("FAIL scope 配置与当前 targets/mutants 不一致：")
            for problem in problems:
                print("  - " + problem)
            return 2
        if a.scope == "all":
            scope_name = "all"
            scope = set()
            for spec in jobs.values():
                scope.update(spec["targets"])
        elif a.scope in jobs:
            scope_name = a.scope
            scope = set(jobs[a.scope]["targets"])
        else:
            print("FAIL 未知 scope %r（可选：all 或 %s；见 tools/mutants/scope.json）"
                  % (a.scope, " / ".join(sorted(jobs))))
            return 2
        partial = bool(a.only)
    elif a.only:
        # --only 是本地局部探测：范围 = 所选 mutants 声明的 targets，且报告必须显式标
        # partial；未选目标不能被当成"已完成"。要核对某个 CI job 的完整责任范围，
        # 应显式传 `--scope JOB`（此时范围来自文件，未选目标会如实报 UNCOVERED）。
        scope = set()
        for m in mutants:
            scope.update(resolve_targets(m))
        scope_name = "only"
        partial = True
    summary = summarize(mutants, results, index, benched,
                        allow_env_skip=a.env_skip, scope=scope)
    summary["scope"] = scope_name
    summary["partial"] = partial
    summary["probe_only"] = bool(a.only)
    groups = sorted({str(m.get("group")) for m in mutants if m.get("group")})
    write_report(summary, results, benched, elapsed, groups)
    print_report(summary, results, benched, elapsed)
    if partial and not a.scope:
        print("\n注意：--only 局部探测只核对所选 targets（%d/%d），未选目标不在本次责任范围；"
              "报告已标 partial，不等于全矩阵通过。"
              % (summary["targets"], summary["targets_universe"]))
    elif summary.get("partial"):
        print("\n注意：--only 只跑了选中 mutants；scope=%s 的其余目标会按配置如实记为 UNCOVERED。" % scope_name)
    print("\n报告：%s" % REPORT_JSON)
    # benched 是"显式承认证不了"的记录，不是失败：它已经在报告里单列，也有 reason + evidence。
    # --strict 只对**说得出却没做到**的东西报错：幸存目标、MISMATCH、DIRTY、ERROR。
    unexpected_survivors = [t for t in summary["survived_targets"]
                           if t not in summary.get("expected_ok", [])]
    if a.strict and (unexpected_survivors or summary["uncovered_targets"]
                     or summary["mutant_verdicts"].get("MISMATCH")
                     or summary["mutant_verdicts"].get("DIRTY")
                     or summary["mutant_verdicts"].get("ERROR")):
        return 1
    ok_verdicts = ("KILLED", "EQUIVALENT", "ENV_SKIP") if a.env_skip else ("KILLED", "EQUIVALENT")
    return 0 if all(r and r["verdict"] in ok_verdicts for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
