# -*- coding: utf-8 -*-
"""clean_work.py — 清理 work/ 目录的守卫式 CLI（默认 dry-run；--trash 回收；--force 才真删）。

为什么需要
----------
work/ 里全是 segments/*.mp4、frames/*.png、logs/*.log，一部片子几十 GB；历史实现直接
os.remove() 清分块目录，只要 work 变量算错一次，删掉的就是用户素材（render.py 的真实
事故，不可恢复）。本工具把"删"拆成三步：

  1) 先列清单：默认 dry-run，打印每一项、合计大小，一个文件都不动；
  2) 再按白名单校验：只看 <work>/segments、frames、logs 的内容与 work 根下的临时文件，
     其余一律不碰；紧接着跑 fsguard 的三条件（roots 内、非 root 本身、无渲染标记）；
  3) 最后才动手：真删必须显式 --force；想留后路用 --force --trash（移进 <work>/_trash）。

拒绝清理（退出码 1，并打印原因）：
  * work_dir 不存在 / 是文件；
  * work_dir 是盘符根或文件系统根（C:\\ / /）；
  * 存在 .lock / .rendering 标记（渲染/编码正在跑）；
  * 目标不在白名单子目录里（例如 work/important.json，用户自己的文件）。
退出码：0 成功（含 dry-run 与"没有可清理项"）；1 拒绝或失败；2 用法错误。

用法::

    python tools/clean_work.py work                       # 默认 dry-run 看清单
    python tools/clean_work.py work --what segments       # 只看分块视频
    python tools/clean_work.py work --force               # 真删（不可恢复）
    python tools/clean_work.py work --what all --force --trash   # 移进 work/_trash
    python tools/clean_work.py --selftest
"""
from __future__ import annotations

import argparse
import fnmatch
import io
import os
import shutil
import sys

# ---------------------------------------------------------------- 依赖装载
# tools/ 与技能脚本目录不同级：先补 sys.path，再 import fsguard（输出/删除守卫的唯一实现）。
# 为什么不复制一份判据到这里：删文件的判据必须只有一处，抄第二份迟早两边口径不一致。
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", "skills", "video-studio", "scripts"))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
try:
    import fsguard
except ImportError as e:
    sys.stderr.write(
        "clean_work 需要技能脚本目录里的 fsguard.py，但导入失败：%s\n"
        "  期望位置：%s\n"
        "  排查：1) 本脚本必须在仓库 tools/ 下（与 skills/ 同级）；\n"
        "        2) 确认 skills/video-studio/scripts/fsguard.py 存在且能单独跑 --selftest；\n"
        "        3) 若技能目录被整体拷到别处，用 --selftest 先验证依赖布局。\n"
        % (e, os.path.join(SCRIPTS, "fsguard.py")))
    sys.exit(1)

WHAT_CHOICES = ("segments", "frames", "logs", "all")
WHITELIST_DIRS = ("segments", "frames", "logs")
# work 根下的临时文件（分块落盘、导出中断的残留）。只认这些模式，别的文件一律不碰。
TEMP_GLOBS = ("_part_*", "*.part", "*.tmp", "*.temp", "tmp_*")
# 渲染/编码进行中的标记（与 render.py 同源约定；两处名字必须一致）。
MARKER_NAMES = (".lock", ".rendering")


def _setup_stdio():
    """非 tty 时切 UTF-8（与仓库其它脚本同口径；真终端保持用户编码不动）。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                   # noqa: BLE001
            pass


def _human_size(n):
    """字节数 -> 人话：B/KB/MB/GB/TB，保留一位小数（"释放多少"要能直接读）。"""
    size = float(max(0, int(n)))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0:
            return ("%d B" % int(size)) if unit == "B" else ("%.1f %s" % (size, unit))
        size /= 1024.0
    return "%.1f TB" % size


def _is_fs_root(path):
    """path 是不是盘符根 / 文件系统根（清理工具绝不接受它作为 work_dir）。"""
    real = os.path.abspath(path)
    drive, tail = os.path.splitdrive(real)
    if not tail.strip("\\/"):
        return True                     # "C:\\" 或 "/"
    return os.path.dirname(real) == real


def _entry_size(path):
    """单个条目的磁盘占用（字节）。目录递归，**不跟随符号链接**（否则可能扫到盘外去）。"""
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    if os.path.islink(path) or not os.path.isdir(path):
        return int(st.st_size)
    total = 0
    stack = [path]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for ent in it:
                    try:
                        est = ent.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if ent.is_dir(follow_symlinks=False):
                        stack.append(ent.path)
                    else:
                        total += int(est.st_size)
        except OSError:
            continue
    return total


def _whitelist_reason(work_real, path_real):
    """白名单判据：这个路径允许清理吗？返回 ""=允许，否则是拒绝原因。

    白名单只认三件事（其余一律不碰，包括用户自己的 json/素材）：
      * <work>/segments/**、<work>/frames/**、<work>/logs/** 下的条目；
      * <work> 根目录下匹配 TEMP_GLOBS 的条目（_part_*、*.part、*.tmp…）。
    """
    rel = os.path.relpath(path_real, work_real)
    if rel == os.curdir:
        return "work 根目录本身不是清理对象"
    if rel.startswith("..") or os.path.isabs(rel):
        return "不在 work 目录内"
    parts = rel.replace("\\", "/").split("/")
    if parts[0] in WHITELIST_DIRS and len(parts) >= 2:
        return ""
    if len(parts) == 1 and any(fnmatch.fnmatch(parts[0], pat) for pat in TEMP_GLOBS):
        return ""
    return "不在白名单（只清理 segments/ frames/ logs/ 的内容与 work 根下的 _part_*/临时文件）"


def _plan_targets(work_real, what):
    """枚举候选清理项。返回 (targets, notes)；notes 记录缺失/读不出的范围（不静默跳过）。"""
    targets = []
    notes = []
    wanted = list(WHITELIST_DIRS) if what == "all" else [what]
    for name in wanted:
        base = os.path.join(work_real, name)
        if not os.path.isdir(base):
            notes.append("%s/ 不存在，跳过" % name)
            continue
        try:
            entries = sorted(os.listdir(base))
        except OSError as e:
            notes.append("%s/ 读不出来（%s），跳过" % (name, e))
            continue
        for ent in entries:
            targets.append(os.path.join(base, ent))
    if what == "all":
        try:
            root_entries = sorted(os.listdir(work_real))
        except OSError as e:
            notes.append("work 根目录读不出来（%s）" % e)
            root_entries = []
        for ent in root_entries:
            full = os.path.join(work_real, ent)
            if os.path.isdir(full) and not os.path.islink(full):
                continue                # 白名单子目录本身另走上面的分支
            if any(fnmatch.fnmatch(ent, pat) for pat in TEMP_GLOBS):
                targets.append(full)
    return targets, notes


def _remove_entry(path):
    """删一个条目：链接/文件用 os.remove（只删链接本身），目录用 rmtree。"""
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
        return
    if os.path.isdir(path):
        shutil.rmtree(path)
        return
    raise OSError("既不是文件也不是目录（可能刚被别处删了）：%s" % path)


def _marker_paths(work_real):
    """所有会被检查的渲染标记：work 根 + 三个白名单子目录各一份。"""
    out = [os.path.join(work_real, name) for name in MARKER_NAMES]
    for sub in WHITELIST_DIRS:
        base = os.path.join(work_real, sub)
        if os.path.isdir(base):
            out.extend(os.path.join(base, name) for name in MARKER_NAMES)
    return out


def clean(work_dir, what="all", dry_run=True, use_trash=False):
    """执行一次清理。返回退出码（0 成功 / 1 拒绝或失败）。"""
    raw_work = str(work_dir or "").strip()
    if not raw_work:
        print("[clean_work] 拒绝：没有给 work_dir")
        return 1
    work = os.path.abspath(os.path.expanduser(raw_work))
    if not os.path.exists(work):
        print("[clean_work] 拒绝：work_dir 不存在：%s（先确认路径；本工具不会替你建目录）" % work)
        return 1
    if not os.path.isdir(work):
        print("[clean_work] 拒绝：work_dir 不是目录：%s" % work)
        return 1
    work_real = os.path.realpath(work)
    if _is_fs_root(work_real):
        print("[clean_work] 拒绝：%s 是盘符根/文件系统根，清理范围不可控" % work_real)
        return 1
    for marker in _marker_paths(work_real):
        if os.path.lexists(marker):
            print("[clean_work] 拒绝：检测到 %s（渲染/编码可能在跑）。等它结束、确认没有进程后再来；"
                  "若确认是残留，先手动删掉该标记。" % marker)
            return 1
    if what not in WHAT_CHOICES:
        print("[clean_work] 拒绝：--what 只能是 %s，实际 %r" % ("/".join(WHAT_CHOICES), what))
        return 2

    targets, notes = _plan_targets(work_real, what)
    planned = []                        # [(path, size)]
    skipped = []                        # [(path, reason)]
    for target in targets:
        real = os.path.realpath(target)
        why = _whitelist_reason(work_real, real)
        if why:
            skipped.append((target, why))
            continue
        chk = fsguard.guard_remove(target, roots=[work_real],
                                  active_marker=os.path.join(work_real, ".rendering"))
        if not chk["ok"]:
            skipped.append((target, chk["reason"]))
            continue
        planned.append((target, _entry_size(target)))

    mode = "dry-run（只打印，不动任何文件）" if dry_run else (
        "真删到回收目录" if use_trash else "真删（不可恢复）")
    print("[clean_work] work_dir = %s" % work_real)
    print("[clean_work] 范围 = %s / 模式 = %s" % (what, mode))
    for note in notes:
        print("  [范围跳过] %s" % note)
    if not planned:
        print("[clean_work] 没有可清理的条目（白名单内为空）。")
        if skipped:
            print("[clean_work] 跳过了 %d 项（见下）：" % len(skipped))
            for path, why in skipped:
                print("  - %s：%s" % (path, why))
        print("[clean_work] 合计 0 B。")
        return 0
    total = sum(size for _, size in planned)
    print("[clean_work] 待处理 %d 项，合计 %s：" % (len(planned), _human_size(total)))
    for path, size in planned:
        print("  %10s  %s" % (_human_size(size), path))
    if skipped:
        print("[clean_work] 跳过 %d 项（原因见下）：" % len(skipped))
        for path, why in skipped:
            print("  - %s：%s" % (path, why))
    if dry_run:
        print("[clean_work] 未删除任何文件（dry-run）。真删：加 --force；想先进回收目录：--force --trash。")
        print("[clean_work] 合计 %s。" % _human_size(total))
        return 0

    trash_dir = os.path.join(work_real, "_trash")
    removed = 0
    freed = 0
    failures = []
    for path, size in planned:
        try:
            if use_trash:
                dest = fsguard.trash(path, roots=[work_real], trash_dir=trash_dir)
                print("  [回收] %s -> %s" % (path, dest))
            else:
                _remove_entry(path)
                print("  [删除] %s" % path)
            removed += 1
            freed += size
        except (OSError, RuntimeError) as e:
            failures.append((path, str(e)))
    print("[clean_work] 已处理 %d 项，释放 %s；跳过 %d 项；失败 %d 项。"
          % (removed, _human_size(freed), len(skipped), len(failures)))
    if use_trash and removed:
        print("[clean_work] 回收目录：%s（确认无用后可整个删掉）" % trash_dir)
    for path, why in failures:
        print("  [失败] %s：%s" % (path, why))
    return 0 if not failures else 1


# ---------------------------------------------------------------- 自测
def _run_quiet(argv):
    """跑 main 并吞掉 stdout/stderr（自测要断言"说了什么"，也要断言"文件还在不在"）。"""
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    old_out, old_err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = out_buf, err_buf
    try:
        code = main(argv)
    except SystemExit as e:
        code = int(e.code if isinstance(e.code, int) else 1)
    finally:
        sys.stdout, sys.stderr = old_out, old_err
    return code, out_buf.getvalue() + err_buf.getvalue()


def _selftest():
    """内置回归：每种真实情形各造一个临时目录场景，断言"该删的删了、不该删的还在"。"""
    import tempfile

    stats = {"PASS": 0, "SKIP": 0, "FAIL": 0}

    def check(name, ok, detail=""):
        verdict = "PASS" if ok else "FAIL"
        stats[verdict] += 1
        print("[%s] %s：%s" % (verdict, name, detail if detail else ("OK" if ok else "断言不成立")))

    def make_work(root):
        seg = os.path.join(root, "segments")
        frames = os.path.join(root, "frames")
        logs = os.path.join(root, "logs")
        for d in (seg, frames, logs):
            os.makedirs(d)
        files = {}
        for name, blob in (("seg_001.mp4", b"a" * 2048), ("seg_002.mp4", b"b" * 1024)):
            path = os.path.join(seg, name)
            with open(path, "wb") as fh:
                fh.write(blob)
            files[name] = path
        with open(os.path.join(frames, "f0001.png"), "wb") as fh:
            fh.write(b"p" * 512)
        with open(os.path.join(logs, "render.log"), "w", encoding="utf-8") as fh:
            fh.write("log line\n")
        with open(os.path.join(root, "important.json"), "w", encoding="utf-8") as fh:
            fh.write("{\"keep\": true}\n")
        with open(os.path.join(root, "_part_000.video"), "wb") as fh:
            fh.write(b"c" * 256)
        return files

    with tempfile.TemporaryDirectory(prefix="clean-work-t-") as d:
        missing = os.path.join(d, "no-such-work")
        code, out = _run_quiet([missing])
        check("work_dir 不存在被拒", code == 1 and "不存在" in out, "code=%d" % code)

        root = os.path.join(d, "work")
        os.makedirs(root)
        fspath = os.path.abspath(os.sep)
        code, out = _run_quiet([fspath, "--dry-run"])
        check("盘符根被拒", code == 1 and "根" in out, "work_dir=%r code=%d" % (fspath, code))

        files = make_work(root)
        marker = os.path.join(root, ".rendering")
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write("pid 1\n")
        code, out = _run_quiet([root])
        check("渲染标记存在被拒", code == 1 and "渲染" in out, "code=%d" % code)
        os.remove(marker)

        # dry-run（默认）必须一个都不删，并且清单里要有真实条目
        code, out = _run_quiet([root])
        still_there = all(os.path.exists(p) for p in files.values())
        check("默认 dry-run 不删任何文件",
              code == 0 and still_there and "dry-run" in out and "seg_001.mp4" in out,
              "code=%d still=%s" % (code, still_there))
        check("dry-run 打印合计大小", "合计" in out and ("KB" in out or "B" in out), out.splitlines()[-1][:60])
        check("临时文件也进清单（--what all）", "_part_000.video" in out, "清单含 _part_000.video")

        # --what segments --force：只删 segments，frames/logs/用户文件/临时文件都不能少
        code, out = _run_quiet([root, "--what", "segments", "--force"])
        seg_gone = not os.path.exists(files["seg_001.mp4"]) and not os.path.exists(files["seg_002.mp4"])
        keep_ok = (os.path.exists(os.path.join(root, "frames", "f0001.png"))
                   and os.path.exists(os.path.join(root, "logs", "render.log"))
                   and os.path.exists(os.path.join(root, "important.json"))
                   and os.path.exists(os.path.join(root, "_part_000.video")))
        check("--what segments --force 只删 segments",
              code == 0 and seg_gone and keep_ok, "code=%d seg_gone=%s keep_ok=%s" % (code, seg_gone, keep_ok))
        check("真删后报告释放量", "释放" in out and "0 B" not in out.split("释放")[1][:12], out.strip().splitlines()[-1][:70])

        # 非白名单文件永不进清单（不能"顺手"清掉用户的 important.json）
        check("非白名单文件不被删", os.path.exists(os.path.join(root, "important.json")), "important.json 仍在")

        # --force --trash：搬进 work/_trash 而不是消失
        code, out = _run_quiet([root, "--what", "frames", "--force", "--trash"])
        trash_root = os.path.join(root, "_trash")
        moved = os.path.isdir(trash_root) and any(
            "f0001.png" in name for name in os.listdir(trash_root)) if os.path.isdir(trash_root) else False
        check("--trash 搬进回收目录且源消失",
              code == 0 and not os.path.exists(os.path.join(root, "frames", "f0001.png")) and moved,
              "code=%d moved=%s" % (code, moved))

        # --dry-run 与 --force 互斥 -> 用法错退出码 2
        code, out = _run_quiet([root, "--dry-run", "--force"])
        check("--dry-run 与 --force 互斥（退出码 2）", code == 2, "code=%d" % code)

        # 空 work：segments/frames/logs 都在但没东西 -> 0 且说"没有可清理"
        empty_root = os.path.join(d, "empty-work")
        os.makedirs(os.path.join(empty_root, "segments"))
        code, out = _run_quiet([empty_root])
        check("空 work 干净退出", code == 0 and "没有可清理" in out, "code=%d" % code)

        # fsguard 三条件真的接上了：注入拒绝后一项都不许删
        real_guard = fsguard.guard_remove
        injected = {"n": 0}

        def denying_guard(path, roots=None, active_marker=None):
            injected["n"] += 1
            return {"ok": False, "reason": "自测注入拒绝", "path": path}

        fsguard.guard_remove = denying_guard
        try:
            with open(os.path.join(root, "logs", "probe.log"), "w", encoding="utf-8") as fh:
                fh.write("probe\n")
            code, out = _run_quiet([root, "--what", "logs", "--force"])
        finally:
            fsguard.guard_remove = real_guard
        survived = os.path.exists(os.path.join(root, "logs", "probe.log"))
        check("fsguard 三条件真的接上（注入拒绝后不删）",
              code == 0 and injected["n"] > 0 and survived and "自测注入拒绝" in out,
              "code=%d guard_calls=%d survived=%s" % (code, injected["n"], survived))

        # marker 也可以只写在子目录里（渲染器可能把标记放 segments/ 下）
        sub_marker = os.path.join(root, "segments", ".lock")
        with open(sub_marker, "w", encoding="utf-8") as fh:
            fh.write("pid 2\n")
        code, out = _run_quiet([root])
        check("子目录 .lock 也拦得住", code == 1 and "渲染" in out, "code=%d" % code)
        os.remove(sub_marker)

    print("-" * 72)
    print("clean_work selftest：PASS %d / SKIP %d / FAIL %d（共 %d 条；SKIP = 这条没执行，不算通过）"
          % (stats["PASS"], stats["SKIP"], stats["FAIL"], sum(stats.values())))
    return 0 if stats["FAIL"] == 0 else 1


# ---------------------------------------------------------------- CLI
def _build_parser():
    ap = argparse.ArgumentParser(
        description="清理 work 目录（默认 dry-run 只打印；白名单 + fsguard 三条件；--force 才真删）")
    ap.add_argument("work_dir", nargs="?", default="", help="工作目录（例如 myfilm/work）")
    ap.add_argument("--what", choices=list(WHAT_CHOICES), default="all",
                    help="清理范围：segments / frames / logs / all（all = 三者 + work 根的临时文件）")
    ap.add_argument("--dry-run", action="store_true", help="只打印清单，不删（默认行为，写出来更醒目）")
    ap.add_argument("--trash", action="store_true", help="真删时改为移进 <work>/_trash（需配合 --force）")
    ap.add_argument("--force", action="store_true", help="真删。不给它永远是 dry-run")
    ap.add_argument("--selftest", action="store_true", help="跑内置用例（纯标准库、不联网、<3 秒）")
    return ap


def main(argv=None):
    _setup_stdio()
    ap = _build_parser()
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    if not a.work_dir:
        ap.error("缺少 <work_dir>（例如 python tools/clean_work.py myfilm/work）；只看用例：--selftest")
    if a.dry_run and a.force:
        ap.error("--dry-run 与 --force 互斥：要么看清单，要么真删")
    if a.trash and not a.force:
        print("[clean_work] 提示：--trash 只在真删时生效；当前是 dry-run，加 --force 才会搬动文件。")
    return clean(a.work_dir, what=a.what, dry_run=(not a.force), use_trash=a.trash)


if __name__ == "__main__":
    sys.exit(main())
