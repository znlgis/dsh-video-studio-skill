/**
 * native_entry_selftest.mjs — providers/native-entry.js 的 Node 桩自检（不需要 DSH 运行时）。
 *
 * 覆盖：配置容错、可选服务缺失降级、tools/commands 注册与释放、手写 ToolDefinition 形状、
 * 结果有界与严格 JSON、runManagedProcess 的真实超时/取消/输出上限/环境白名单、
 * video_status / video_next / video_evidence / video_preview 的失败与成功路径、命令文本。
 *
 * 这不是宿主验证：真实 DSH 0.3.0-rc.4 的注册/执行契约由 tools/native_entry_host_check.mjs
 * 单独验证（读不到宿主时为 SKIP，未执行不等于通过）。
 *
 * 用法：node tools/native_entry_selftest.mjs [--verbose]
 * 退出码：0 = 全部桩断言通过；1 = 有断言失败。
 */
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, readFile, rm, stat, symlink, unlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("../", import.meta.url));
const mod = await import(new URL("../providers/native-entry.js", import.meta.url).href);
const VERBOSE = process.argv.includes("--verbose");
let checks = 0;

function check(condition, message) {
  checks += 1;
  if (!condition) throw new Error("断言失败：" + message);
  if (VERBOSE) console.log("  ok  " + message);
}
function eq(actual, expected, message) {
  check(actual === expected, message + "（actual=" + JSON.stringify(actual) + " expected=" + JSON.stringify(expected) + "）");
}
function jsonClone(value) { return JSON.parse(JSON.stringify(value)); }
function isStrictJson(value) {
  // JSON.stringify 会丢 undefined 属性；round-trip 后必须深相等，且任何位置不得出现 undefined。
  const text = JSON.stringify(value);
  if (text === undefined) return false;
  try {
    const back = JSON.parse(text);
    if (JSON.stringify(back) !== text) return false;
    const walk = (v) => {
      if (v === undefined) return false;
      if (Array.isArray(v)) return v.every(walk);
      if (v && typeof v === "object") return Object.values(v).every(walk);
      return true;
    };
    return walk(value);
  } catch { return false; }
}

function nextPayload(step = "intake") {
  return { step, why: "还差 2 题", cmd: "python <SKILL_DIR>/scripts/make.py auto --brief \"题材\"", detail: "先问诊" };
}
function procResult({ stdout = "", stderr = "", exitCode = 0, ...rest } = {}) {
  return {
    ok: exitCode === 0 && !rest.timedOut && !rest.aborted && !rest.spawnError && !rest.outputLimitExceeded,
    exitCode, signal: null, stdout, stderr, timedOut: false, aborted: false,
    stdoutTruncated: false, stderrTruncated: false, outputLimitExceeded: false, durationMs: 1, ...rest,
  };
}

function makeServiceStub(name, registry, failOn = null) {
  return {
    register(definition) {
      if (failOn && failOn === definition.name) throw new Error("stub reject " + definition.name);
      if (registry.has(definition.name)) throw new Error("duplicate " + definition.name);
      registry.set(definition.name, definition);
      return () => { registry.delete(definition.name); };
    },
  };
}

function makeStubCtx(wdRoot) {
  const tools = new Map();
  const commands = new Map();
  const ctx = {
    workingDirectory: { get: () => wdRoot, host: () => undefined },
    tools: makeServiceStub("tools", tools),
    commands: makeServiceStub("commands", commands),
  };
  return { ctx, tools, commands };
}

function makeRunner(handler) {
  const calls = [];
  const runner = async (spec) => {
    calls.push(spec);
    return handler(spec);
  };
  runner.calls = calls;
  return runner;
}

function parseArgs(args) {
  const out = {};
  for (let i = 0; i < args.length; i++) {
    if (args[i].startsWith("--")) { out[args[i].slice(2)] = args[i + 1]; i += 1; }
  }
  return out;
}

function standardFakeRunner(overrides = {}) {
  return makeRunner(async (spec) => {
    const script = spec.args[0].split(/[\\/]/).pop();
    if (script === "make.py") return overrides.make ? overrides.make(spec) : procResult({ stdout: JSON.stringify(nextPayload()) });
    if (script === "previewkit.py") return overrides.preview ? overrides.preview(spec) : procResult({ stdout: "{}", exitCode: 1 });
    return procResult({ stdout: "{}", exitCode: 1 });
  });
}

async function main() {
  const fixture = await mkdtemp(join(tmpdir(), "vs-native-selftest-"));
  try {
    /* ---------- 1. 配置归一化 ---------- */
    {
      const normalized = mod.resolveNativeOptions(undefined);
      eq(normalized.options.enabled, true, "默认启用原生入口");
      eq(normalized.options.previewMaxFrames, 4, "默认 previewMaxFrames=4");
      eq(normalized.warnings.length, 0, "无配置时无告警");
      const bad = mod.resolveNativeOptions("oops");
      eq(bad.options.enabled, false, "非对象配置 => 安全禁用");
      check(bad.warnings.length > 0, "非对象配置有告警");
      const clamped = mod.resolveNativeOptions({ timeoutMs: 1, previewTimeoutMs: 1e9, previewMaxFrames: 99, python: "  python  ", unknownKey: 1 });
      eq(clamped.options.timeoutMs, 1000, "timeoutMs 下界 1000");
      eq(clamped.options.previewTimeoutMs, 900000, "previewTimeoutMs 上界 900000");
      eq(clamped.options.previewMaxFrames, 8, "previewMaxFrames 上界 8");
      eq(clamped.options.python, "python", "python 单可执行名去空白");
      check(clamped.warnings.some((w) => w.includes("unknownKey")), "未知配置项有告警");
      // 多词命令（"py -3"）不再被静默接受：spawn 用 shell:false 无法执行，旧实现让所有 native 工具
      // 报 python_unavailable；现在明确告警并回退默认解释器。真实存在、含空格的单路径仍放行。
      const envPy = (process.env.DSH_VIDEO_PYTHON || "").trim();
      const multi = mod.resolveNativeOptions({ python: "  py -3  " });
      check(multi.warnings.some((w) => w.includes("只接受单个可执行文件名/路径") && w.includes("py -3") && w.includes("DSH_VIDEO_PYTHON")),
        "native.python 多词命令必须给出可操作告警（" + JSON.stringify(multi.warnings) + "）");
      eq(multi.options.python, envPy || "python", "多词命令回退默认解释器而不是把整串当命令");
      const spacedDir = join(fixture, "dir with space");
      await mkdir(spacedDir, { recursive: true });
      const spacedPy = join(spacedDir, "python.exe");
      await writeFile(spacedPy, "not-a-real-exe", "utf8");
      const spaced = mod.resolveNativeOptions({ python: "  " + spacedPy + "  " });
      eq(spaced.options.python, spacedPy, "带空格的已存在可执行文件完整路径仍被接受");
      check(!spaced.warnings.some((w) => w.includes("native.python")), "带空格路径不应产生 python 告警");
      const handleWarn = mod.applyNative(makeStubCtx(fixture).ctx, { python: "py -3" });
      check(handleWarn.warnings.some((w) => w.includes("只接受单个可执行文件名/路径")), "多词命令告警经 applyNative 暴露给宿主");
      eq(mod.resolveNativeOptions({ enabled: false }).options.enabled, false, "显式禁用");
    }

    /* ---------- 2. 真实子进程管理 ---------- */
    {
      const okRes = await mod.runManagedProcess({
        command: process.execPath, args: ["-e", "console.log('hello-native')"], cwd: fixture, timeoutMs: 5000,
      });
      check(okRes.ok === true && okRes.exitCode === 0, "runManagedProcess 正常命令成功");
      eq(okRes.stdout.trim(), "hello-native", "stdout 原样取回");
      process.env.DSH_NATIVE_SELFTEST_SECRET = "must-not-leak";
      try {
        const envRes = await mod.runManagedProcess({
          command: process.execPath,
          args: ["-e", "console.log(JSON.stringify({secret:process.env.DSH_NATIVE_SELFTEST_SECRET??null,utf8:process.env.PYTHONUTF8,pyio:process.env.PYTHONIOENCODING}))"],
          cwd: fixture, timeoutMs: 5000,
        });
        const envSeen = JSON.parse(envRes.stdout);
        eq(envSeen.secret, null, "子进程拿不到非白名单环境变量（密钥不泄露）");
        eq(envSeen.utf8, "1", "子进程有 PYTHONUTF8=1");
        eq(envSeen.pyio, "utf-8", "子进程有 PYTHONIOENCODING=utf-8");
      } finally { delete process.env.DSH_NATIVE_SELFTEST_SECRET; }
      const timeoutRes = await mod.runManagedProcess({
        command: process.execPath, args: ["-e", "setInterval(()=>{},1000)"], cwd: fixture, timeoutMs: 200,
      });
      check(timeoutRes.timedOut === true && timeoutRes.ok === false, "超时被终止并标记 timedOut");
      check(timeoutRes.durationMs < 4000, "超时子进程及时退出（" + timeoutRes.durationMs + "ms）");
      const ac = new AbortController();
      setTimeout(() => ac.abort(), 120);
      const abortRes = await mod.runManagedProcess({
        command: process.execPath, args: ["-e", "setInterval(()=>{},1000)"], cwd: fixture, timeoutMs: 10000, signal: ac.signal,
      });
      check(abortRes.aborted === true && abortRes.ok === false, "AbortSignal 取消子进程并标记 aborted");
      const capped = await mod.runManagedProcess({
        command: process.execPath, args: ["-e", "process.stdout.write('x'.repeat(200000))"], cwd: fixture, timeoutMs: 5000, maxStdoutBytes: 2048,
      });
      check(capped.outputLimitExceeded === true && capped.stdoutTruncated === true, "stdout 超限标记截断并终止");
      check(Buffer.byteLength(capped.stdout, "utf8") <= 2048, "stdout 保留长度不超过上限");
      eq(capped.ok, false, "输出超限不算成功");
      const missing = await mod.runManagedProcess({ command: "definitely-not-a-command-vs-native-selftest", args: [], cwd: fixture, timeoutMs: 3000 });
      check(missing.spawnError && missing.spawnError.code === "ENOENT" && missing.ok === false, "不存在的命令返回 spawnError(ENOENT)");
    }

    /* ---------- 3. 夹具工程 ---------- */
    const project = join(fixture, "film-project");
    await mkdir(join(project, "work"), { recursive: true });
    await mkdir(join(project, "out"), { recursive: true });
    await writeFile(join(project, "film.json"), JSON.stringify({ title: "原生入口自检片", lines: [{ id: "l01", text: "你好", sub: "你好" }] }), "utf8");
    await writeFile(join(project, "work", "design.json"), JSON.stringify({ designs: [{ id: "candA" }, { id: "candB" }] }), "utf8");
    await writeFile(join(project, "out", "film.mp4"), "ORIGINAL-FINAL-VIDEO", "utf8");
    await writeFile(join(project, "out", "QC-REPORT.md"), "ORIGINAL-QC", "utf8");

    /* ---------- 4. 无宿主 / 缺服务降级 ---------- */
    {
      const noCtx = mod.applyNative(undefined, {});
      eq(noCtx.status, "unavailable", "无 ctx 时安全降级");
      check(noCtx.warnings.length > 0 && Array.isArray(noCtx.tools) && noCtx.tools.length === 0, "无 ctx 有告警且无注册");
      await noCtx.dispose();
      const emptyHandle = mod.applyNative({}, {});
      eq(emptyHandle.status, "unavailable", "空 ctx 无服务时 unavailable");
      check(emptyHandle.warnings.length >= 2, "缺少 tools 与 commands 各有一条告警");
      const disabledHandle = mod.applyNative(makeStubCtx(project).ctx, { enabled: false });
      eq(disabledHandle.status, "disabled", "enabled:false => disabled");
      eq(disabledHandle.tools.length, 0, "disabled 不注册工具");
      const toolsOnly = makeStubCtx(project); delete toolsOnly.ctx.commands;
      const h = mod.applyNative(toolsOnly.ctx, {}, { runner: standardFakeRunner() });
      eq(h.tools.length, mod.NATIVE_TOOL_NAMES.length, "缺 commands 仍注册全部约定工具");
      eq(h.commands.length, 0, "缺 commands 不注册命令");
      check(h.warnings.some((w) => w.includes("ctx.commands")), "缺 commands 有告警");
      await h.dispose();
    }

    /* ---------- 5. 注册 / 释放 / 单项失败容错 ---------- */
    {
      const stub = makeStubCtx(project);
      const runner = standardFakeRunner();
      const handle = mod.applyNative(stub.ctx, {}, { runner });
      eq(handle.status, "registered", "有 tools/commands 服务 => registered");
      eq(JSON.stringify(handle.tools), JSON.stringify(mod.NATIVE_TOOL_NAMES), "注册全部约定的工具名");
      eq(JSON.stringify(handle.commands), JSON.stringify(mod.NATIVE_COMMAND_NAMES), "注册 2 个约定的命令名");
      for (const [name, def] of stub.tools) {
        check(typeof def.description === "string" && def.description.length > 20, name + " 有工具描述");
        check(def.parameters && def.parameters.type === "object" && def.parameters.properties, name + " 有参数 JSON Schema");
        check(typeof def.output?.render === "function" && def.output?.schema?.type === "object", name + " 有 output.schema/render");
        check(typeof def.execute === "function" && Object.keys(def).every((k) => ["name", "description", "parameters", "output", "execute"].includes(k)), name + " 只暴露 ToolDefinition 字段");
      }
      const rendered = stub.tools.get("video_next").output.render({}, { ok: true, text: "x" });
      check(Array.isArray(rendered) && rendered[0]?.type === "text" && JSON.parse(rendered[0].text).text === "x", "output.render 返回 text ContentBlock");
      await handle.dispose();
      eq(stub.tools.size, 0, "dispose 后工具全部注销");
      eq(stub.commands.size, 0, "dispose 后命令全部注销");
      eq(handle.status, "disposed", "dispose 后状态 disposed");
      check(Array.isArray(handle.getState().warnings), "getState() 可机读");
      await handle.dispose();
      check(true, "dispose 可重复调用不抛错");
    }
    {
      const tools = new Map();
      const commands = new Map();
      const ctx = {
        tools: makeServiceStub("tools", tools, "video_next"),
        commands: makeServiceStub("commands", commands, "video-next"),
      };
      const h = mod.applyNative(ctx, {}, { runner: standardFakeRunner() });
      eq(h.tools.length, mod.NATIVE_TOOL_NAMES.length - 1, "一个工具注册失败时其余约定工具仍注册");
      eq(h.commands.length, 1, "一个命令注册失败时另一个仍注册");
      check(h.warnings.some((w) => w.includes("video_next")) && h.warnings.some((w) => w.includes("video-next")), "注册失败有明确告警");
      await h.dispose();
    }

    /* ---------- 6. 工具行为（stub runner + 真文件） ---------- */
    const stub = makeStubCtx(project);
    const runnerState = { mode: "ok" };
    const runner = makeRunner(async (spec) => {
      const script = spec.args[0].split(/[\\/]/).pop();
      if (script === "make.py") {
        if (runnerState.mode === "ok") return procResult({ stdout: JSON.stringify(nextPayload()) });
        if (runnerState.mode === "enoent") return procResult({ exitCode: null, spawnError: { code: "ENOENT", message: "spawn python ENOENT" } });
        if (runnerState.mode === "garbage") return procResult({ stdout: "not json" });
        if (runnerState.mode === "nonzero") return procResult({ exitCode: 1, stderr: "boom" });
        if (runnerState.mode === "timeout") return procResult({ exitCode: null, timedOut: true, stderr: "still running" });
        if (runnerState.mode === "aborted") return procResult({ exitCode: null, aborted: true });
        if (runnerState.mode === "limit") return procResult({ exitCode: null, outputLimitExceeded: true, stdoutTruncated: true });
      }
      if (script === "previewkit.py") {
        if (runnerState.mode === "preview-fail") return procResult({ exitCode: 1, stdout: JSON.stringify({ ok: false, error: "stub preview exploded" }) });
        if (runnerState.mode === "preview-garbage") return procResult({ stdout: "<html>oops" });
        if (runnerState.mode === "preview-timeout") return procResult({ exitCode: null, timedOut: true });
        if (runnerState.mode === "preview-ok" || runnerState.mode === "preview-missing-file") {
          const a = parseArgs(spec.args);
          const outdir = a.outdir;
          const design = JSON.parse(await readFile(a.design, "utf8"));
          const frame = join(outdir, "frame_00.png");
          const sheet = join(outdir, "_sheet.png");
          if (runnerState.mode === "preview-ok") {
            await writeFile(frame, "PNG-FAKE");
            await writeFile(sheet, "PNG-SHEET");
          }
          return procResult({ stdout: JSON.stringify({ ok: true, wall_s: 0.42, candidates: [{ id: design.id, sheet, frames: [frame], secs: 0.2, design_fp: "fp", downgrades: [] }] }) });
        }
      }
      return procResult({ exitCode: 1 });
    });
    const handle = mod.applyNative(stub.ctx, {}, { runner });
    const getTool = (name) => stub.tools.get(name);
    const exec = { agent: { session: {} }, signal: new AbortController().signal };
    {
      runnerState.mode = "ok";
      const status = await getTool("video_status").execute({}, exec);
      check(isStrictJson(status), "video_status 返回严格 JSON");
      eq(status.ok, true, "video_status 成功时 ok=true");
      eq(status.readOnly, true, "video_status 标记只读");
      eq(status.project.root, project, "默认项目根来自会话 workingDirectory");
      eq(status.project.source, "session", "项目根 source=session");
      eq(status.state.step, "intake", "state.step 来自 make.py next --json");
      eq(status.state.command, nextPayload().cmd, "state.command 为原文命令");
      eq(status.film.title, "原生入口自检片", "静态事实读到 film.json 标题");
      eq(status.film.lines, 1, "静态事实读到 lines 数");
      eq(status.artifacts.design, true, "静态事实 design=true");
      eq(status.artifacts.outputVideo, true, "静态事实 outputVideo=true");
      eq(status.artifacts.qcReport, true, "静态事实 qcReport=true");
      eq(runner.calls.at(-1).cwd, project, "make.py 的 cwd 为项目根");
      check(runner.calls.at(-1).args[1] === "next" && runner.calls.at(-1).args.includes("--json"), "调用 make.py next --json");
      const n = await getTool("video_next").execute({}, exec);
      check(isStrictJson(n) && n.ok === true && n.next.step === "intake" && n.step === "intake", "video_next 返回归一化下一步");
      check(typeof n.hint === "string" && n.hint.includes("SKILL_DIR"), "video_next 解释 <SKILL_DIR> 占位符");
      const rel = await getTool("video_next").execute({ project: "." }, exec);
      check(rel.ok === true && rel.project.root === project, "相对 project 按会话工作目录解析");
      // config.projectRoot 只作「未显式传 project」时的默认项目；显式相对 project 的锚点仍是
      // 会话 workingDirectory，与工具描述/命令口径一致，否则会静默解析到另一个项目。
      {
        const alt = makeStubCtx(project);
        const altHandle = mod.applyNative(alt.ctx, { projectRoot: fixture }, { runner: standardFakeRunner() });
        const altExec = { agent: { session: {} }, signal: new AbortController().signal };
        const altRel = await alt.tools.get("video_next").execute({ project: "." }, altExec);
        eq(altRel.ok, true, "有 config.projectRoot 时显式相对 project 仍成功");
        eq(altRel.project?.root, project, "显式相对 project 锚定会话工作目录（不是 config.projectRoot）");
        const altDefault = await alt.tools.get("video_next").execute({}, altExec);
        eq(altDefault.ok, true, "有 config.projectRoot 时省略 project 使用配置目录");
        eq(altDefault.project?.root, fixture, "省略 project 回退 config.projectRoot");
        await altHandle.dispose();
      }
      const missingProject = await getTool("video_next").execute({ project: join(fixture, "no-such-project") }, exec);
      eq(missingProject.ok, false, "不存在项目返回 ok=false");
      eq(missingProject.code, "project_not_found", "不存在项目 code=project_not_found");
      let threw = false;
      try { await getTool("video_next").execute({ nope: 1 }, exec); } catch { threw = true; }
      check(threw, "未知参数抛错（由宿主转为错误结果）");
      threw = false;
      try { await getTool("video_status").execute({ project: 42 }, exec); } catch { threw = true; }
      check(threw, "project 类型错误抛错");
      threw = false;
      try { await getTool("video_status").execute(null, exec); } catch { threw = true; }
      check(threw, "非对象参数抛错");
    }
    {
      runnerState.mode = "enoent";
      const s = await getTool("video_status").execute({}, exec);
      check(isStrictJson(s) && s.ok === false && s.code === "python_unavailable", "python 缺失：video_status ok=false/degraded");
      eq(s.degraded, true, "python 缺失时标记 degraded");
      eq(s.state, null, "拿不到权威状态时 state=null");
      eq(s.film.present, true, "python 缺失仍有静态事实");
      check(typeof s.hint === "string" && s.hint.includes("DSH_VIDEO_PYTHON"), "python 缺失给出配置提示");
      const n = await getTool("video_next").execute({}, exec);
      check(n.ok === false && n.code === "python_unavailable" && typeof n.hint === "string", "python 缺失：video_next 明确失败不猜测");
      for (const [mode, code] of [["garbage", "invalid_cli_output"], ["nonzero", "cli_failed"], ["timeout", "timeout"], ["aborted", "aborted"], ["limit", "output_limit"]]) {
        runnerState.mode = mode;
        const r = await getTool("video_next").execute({}, exec);
        eq(r.ok, false, mode + " 返回 ok=false");
        eq(r.code, code, mode + " 映射到 " + code);
      }
      runnerState.mode = "garbage";
      const s2 = await getTool("video_status").execute({}, exec);
      check(s2.degraded === true && s2.code === "invalid_cli_output" && s2.film.present === true, "make 输出非法：status 降级但保留静态事实");
      runnerState.mode = "ok";
      const recovered = await getTool("video_next").execute({}, exec);
      eq(recovered.ok, true, "runner 恢复后无需重启即恢复 ok");
    }

    /* ---------- 7. 证据工具：延迟发现 + JSON 有界 ---------- */
    {
      const evidenceExists = existsSync(join(ROOT, "skills/video-studio/scripts/evidencepack.py"));
      const reviewExists = existsSync(join(ROOT, "skills/video-studio/scripts/reviewloop.py"));
      runnerState.mode = "ok";
      const ev = await getTool("video_evidence").execute({}, exec);
      check(isStrictJson(ev) && ev.tool === "video_evidence" && ev.readOnly === true && ev.view === "evidence", "video_evidence 结构正确");
      if (!evidenceExists) {
        eq(ev.ok, false, "evidencepack.py 未落盘 => ok=false");
        eq(ev.code, "evidence_unavailable", "未落盘 => code=evidence_unavailable");
        eq(ev.missingScript, "skills/video-studio/scripts/evidencepack.py", "未落盘点名缺哪个脚本");
      } else {
        check(ev.ok === false || ev.ok === true, "evidencepack.py 已落盘：真实只读调用返回布尔 ok");
        check(typeof ev.code === "string" || typeof ev.state === "string", "已落盘：带 code 或 state");
        eq(ev.ok, false, "空夹具工程没有可用证据 => ok=false");
        check(JSON.stringify(ev).length < 25000, "证据输出有界（<25k 字符）");
      }
      const rv = await getTool("video_evidence").execute({ view: "review" }, exec);
      check(isStrictJson(rv) && rv.tool === "video_evidence" && rv.view === "review" && rv.readOnly === true, "view=review 结构正确");
      if (!reviewExists) {
        eq(rv.code, "review_loop_unavailable", "reviewloop.py 未落盘 => review_loop_unavailable");
      } else {
        check(typeof rv.ok === "boolean", "reviewloop.py 已落盘：review 返回布尔 ok");
        check(JSON.stringify(rv).length < 25000, "review 输出有界");
      }
      let threw = false;
      try { await getTool("video_evidence").execute({ view: "bogus" }, exec); } catch { threw = true; }
      check(threw, "未知 view 抛错");
      threw = false;
      try { await getTool("video_evidence").execute({ view: "review", scene: "s1" }, exec); } catch { threw = true; }
      check(threw, "scene 仅用于 view=evidence");
      threw = false;
      try { await getTool("video_evidence").execute({ at: -1 }, exec); } catch { threw = true; }
      check(threw, "at 不能为负");
      // fake runner 永远不被证据工具调用（证据只走自己的脚本），这里验证 boundJson 的截断行为
      const bounded = mod.boundJson({ a: "x".repeat(5000), b: Array.from({ length: 80 }, (_, i) => i), c: { d: 1 } }, { maxString: 100, maxArray: 5, maxTotalChars: 500 });
      eq(bounded.truncated, true, "boundJson 标记截断");
      check(bounded.value.a.length <= 101 && bounded.value.b.length <= 5, "boundJson 限制字符串与数组长度");
      check(JSON.stringify(bounded.value).length <= 700, "boundJson 总预算受控");
    }

    /* ---------- 8. 局部试渲：确认门禁、路径边界、输出核验、不覆盖正式产物 ---------- */
    {
      let threw = false;
      try { await getTool("video_preview").execute({}, exec); } catch { threw = true; }
      check(threw, "video_preview 缺 confirm 抛错");
      runnerState.mode = "preview-ok";
      const noConfirm = await getTool("video_preview").execute({ confirm: false }, exec);
      eq(noConfirm.ok, false, "confirm:false => ok=false");
      eq(noConfirm.code, "confirmation_required", "confirm:false => confirmation_required");
      check(!existsSync(join(project, "work", "native-preview")), "未确认时没有创建预览目录");
      const missingDesign = await getTool("video_preview").execute({ confirm: true, design: "work/nope.json" }, exec);
      eq(missingDesign.code, "design_missing", "设计缺失明确诊断");
      const traversal = await getTool("video_preview").execute({ confirm: true, design: "../outside.json" }, exec);
      eq(traversal.code, "invalid_design", "design 路径越界被拒");
      const absolute = await getTool("video_preview").execute({ confirm: true, design: join(project, "work", "design.json") }, exec);
      eq(absolute.code, "invalid_design", "design 绝对路径被拒");
      // 项目内符号链接/junction 指向项目外：词法路径在项目内，但 realpath 在项目外，必须拒绝。
      let linked = false;
      const outsideFile = join(fixture, "outside-design.json");
      await writeFile(outsideFile, JSON.stringify({ designs: [{ id: "outside" }] }), "utf8");
      const linkPath = join(project, "work", "linked-design.json");
      await unlink(linkPath).catch(() => {});
      try {
        await symlink(outsideFile, linkPath, "file");
        linked = true;
      } catch { linked = false; }
      if (linked) {
        const escaped = await getTool("video_preview").execute({ confirm: true, design: "work/linked-design.json" }, exec);
        eq(escaped.ok, false, "项目内符号链接指向外部时不得成功");
        eq(escaped.code, "invalid_design", "符号链接越界被拒");
        await unlink(linkPath).catch(() => {});
      } else {
        check(true, "当前环境不能创建符号链接，越界链接回归跳过（Linux CI 会执行）");
      }
      const badFrames = await (async () => { try { await getTool("video_preview").execute({ confirm: true, frames: 99 }, exec); return null; } catch (e) { return e; } })();
      check(badFrames instanceof Error, "frames 超过 previewMaxFrames 被拒");
      const noCandidate = await getTool("video_preview").execute({ confirm: true, candidate: "Z" }, exec);
      eq(noCandidate.code, "candidate_not_found", "找不到 candidate 明确失败");
      const p1 = await getTool("video_preview").execute({ confirm: true, candidate: "candB", frames: 1 }, exec);
      check(isStrictJson(p1) && p1.ok === true, "fake preview 产出有效 PNG => ok=true（" + JSON.stringify(p1).slice(0, 300) + "）");
      eq(p1.candidate.id, "candB", "按 candidate id 选择设计");
      eq(p1.candidate.index, 2, "candidate index 为 1 起始");
      eq(p1.candidate.count, 2, "报告候选总数");
      check(p1.outdir.startsWith("work/native-preview/run-"), "输出目录位于新建 work/native-preview/run-*（" + p1.outdir + "）");
      check(p1.sheet && p1.sheet.path.startsWith(p1.outdir) && p1.frames.length === 1 && p1.frames[0].path.startsWith(p1.outdir), "返回项目相对路径的 sheet/frames");
      check((await stat(join(project, p1.outdir))).isDirectory(), "预览目录实际存在");
      eq(await readFile(join(project, "out", "film.mp4"), "utf8"), "ORIGINAL-FINAL-VIDEO", "正式成片未被覆盖");
      eq(await readFile(join(project, "out", "QC-REPORT.md"), "utf8"), "ORIGINAL-QC", "正式 QC 报告未被覆盖");
      const scriptArgs = runner.calls.at(-1).args;
      check(scriptArgs.includes("--outdir") && scriptArgs[scriptArgs.indexOf("--outdir") + 1].startsWith(join(project, "work", "native-preview", "run-")), "previewkit 的 --outdir 是唯一新目录");
      check(scriptArgs.includes("--n-frames") && scriptArgs[scriptArgs.indexOf("--n-frames") + 1] === "1", "frames 参数下达给 previewkit");
      check(runner.calls.at(-1).cwd === project, "previewkit 以项目目录为 cwd 运行");
      runnerState.mode = "preview-ok";
      const p2 = await getTool("video_preview").execute({ confirm: true }, exec);
      check(p2.ok === true && p2.outdir !== p1.outdir, "两次试渲使用不同新目录，不互相覆盖");
      eq(p2.candidate.id, "candA", "省略 candidate 默认第一个设计");
      runnerState.mode = "preview-fail";
      const fail = await getTool("video_preview").execute({ confirm: true }, exec);
      check(fail.ok === false && fail.code === "preview_failed" && String(fail.message).includes("stub preview exploded"), "previewkit 失败 => ok=false 并带原因");
      runnerState.mode = "preview-garbage";
      const garbage = await getTool("video_preview").execute({ confirm: true }, exec);
      check(garbage.ok === false && garbage.code === "invalid_preview_output", "previewkit 输出非 JSON => invalid_preview_output");
      runnerState.mode = "preview-timeout";
      const to = await getTool("video_preview").execute({ confirm: true }, exec);
      check(to.ok === false && to.code === "timeout" && to.timedOut !== false, "试渲超时 => ok=false/timeout");
      runnerState.mode = "preview-missing-file";
      const mf = await getTool("video_preview").execute({ confirm: true }, exec);
      check(mf.ok === false && mf.code === "preview_files_missing", "previewkit 报 success 但文件不存在 => 不谎报成功");
      runnerState.mode = "ok";
    }

    /* ---------- 9. 命令：直接返回文本、不进模型消息（桩层验证） ---------- */
    {
      const inv = { agent: { session: {} }, rawInput: "", signal: new AbortController().signal, attachments: [] };
      runnerState.mode = "ok";
      const statusCmd = stub.commands.get("video-status");
      const res = await statusCmd.handler(inv);
      eq(res.kind, "success", "/video-status 成功时 kind=success");
      check(typeof res.text === "string" && res.text.includes("intake") && res.text.includes("唯一下一步"), "/video-status 文本包含步骤与下一步");
      check(res.text.length <= 2401, "/video-status 文本有界");
      const nextCmd = stub.commands.get("video-next");
      const res2 = await nextCmd.handler(inv);
      eq(res2.kind, "success", "/video-next 成功时 kind=success");
      check(res2.text.includes("命令：") && res2.text.includes(nextPayload().cmd), "/video-next 文本含原样命令");
      const quoted = await nextCmd.handler({ ...inv, rawInput: '  "' + project + '"  ' });
      eq(quoted.kind, "success", "命令 rawInput 支持带引号的项目目录");
      runnerState.mode = "enoent";
      const errRes = await statusCmd.handler(inv);
      eq(errRes.kind, "error", "状态读取失败时命令 kind=error");
      check(errRes.text.includes("python_unavailable") && errRes.text.includes("静态事实"), "失败文本带 code 与静态事实");
      const badInput = await nextCmd.handler({ ...inv, rawInput: "x".repeat(2000) });
      eq(badInput.kind, "error", "过长的项目目录输入返回 kind=error 而不抛错");
      const noInput = await nextCmd.handler(undefined);
      eq(noInput.kind, "error", "缺失 invocation 也容错返回 error 文本");
      runnerState.mode = "ok";
      check(typeof mod.formatStatusText({ ok: false, code: "x", message: "y" }) === "string", "formatStatusText 容错失败结果");
      check(typeof mod.formatNextText({ ok: false, code: "x", message: "y" }) === "string", "formatNextText 容错失败结果");
    }
    await handle.dispose();
    eq(stub.tools.size, 0, "stub handle.dispose 清空工具");
    eq(stub.commands.size, 0, "stub handle.dispose 清空命令");

    /* ---------- 10. 模拟 ctx.inject + ctx.effect 的 Cordis 清理路径 ---------- */
    {
      const tools = new Map();
      const commands = new Map();
      const services = { tools: makeServiceStub("tools", tools), commands: makeServiceStub("commands", commands) };
      const injectLog = [];
      const ctx = {
        workingDirectory: { get: () => project, host: () => undefined },
        inject(deps, callback) {
          injectLog.push(deps.join(","));
          const disposers = [];
          const child = {
            get(name) { return services[name]; },
            effect(fn) { const off = fn(); disposers.push(off); return off; },
          };
          callback(child);
          return { dispose() { while (disposers.length) { const off = disposers.pop(); if (typeof off === "function") off(); } } };
        },
        effect(fn) { return fn(); },
      };
      const h = mod.applyNative(ctx, {}, { runner: standardFakeRunner() });
      eq(JSON.stringify(injectLog), JSON.stringify(["tools", "commands"]), "tools/commands 分别通过 ctx.inject 注入");
      eq(tools.size, mod.NATIVE_TOOL_NAMES.length, "inject 路径注册全部约定工具");
      eq(commands.size, 2, "inject 路径注册 2 个命令");
      eq(h.status, "registered", "inject 路径 handle 状态 registered");
      await h.dispose();
      eq(tools.size, 0, "inject 路径 handle.dispose 清理工具");
      eq(commands.size, 0, "inject 路径 handle.dispose 清理命令");
    }
    /* ---------- 11. 远程执行主机保护（不误读本机） ---------- */
    {
      const remoteCtx = {
        workingDirectory: { get: () => project, host: () => ({ id: "host-remote", cwd: project }) },
        tools: makeServiceStub("tools", new Map()),
        commands: makeServiceStub("commands", new Map()),
      };
      const h = mod.registerVideoStudioHost(remoteCtx, {}, { runner: standardFakeRunner() });
      await h.dispose();
      check(h.status === "disposed", "registerVideoStudioHost 也返回可释放 handle");
      // 通过纯工厂直接验证远程主机拒绝
      const directTools = mod.createVideoStudioTools({}, { runner: standardFakeRunner(), ctx: remoteCtx });
      const st = await directTools.find((t) => t.name === "video_status").execute({}, { agent: { session: {} }, signal: new AbortController().signal });
      eq(st.ok, false, "远程执行主机默认拒绝");
      eq(st.code, "remote_host_unsupported", "远程执行主机 code=remote_host_unsupported");
      const explicit = await directTools.find((t) => t.name === "video_next").execute({ project }, { agent: { session: {} }, signal: new AbortController().signal });
      eq(explicit.ok, true, "显式传本机 project 可绕过远程主机限制");
    }

    console.log("PASS native-entry 桩自检：" + checks + " 条断言全部通过（真实 DSH 宿主验证请另跑 tools/native_entry_host_check.mjs；后者未执行不等于通过）");
  } finally {
    await rm(fixture, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error("FAIL native-entry 桩自检：" + (error && error.message ? error.message : String(error)));
  if (VERBOSE && error && error.stack) console.error(error.stack);
  process.exitCode = 1;
});
