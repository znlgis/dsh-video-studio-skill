/**
 * native_entry_host_check.mjs — 在真实 DSH 安装上验 providers/native-entry.js（不是桩）。
 *
 * 做法：从正在运行的安装里 import 真 cordis、dsh-tools、dsh-commands、dsh-tool-registry-native，
 * 用最少的 systemPrompt 服务桩挂起真 ToolRuntime + 真 NativeToolRegistry + 真 CommandRuntime，
 * 调 applyNative()，然后走宿主自己的注册表/流水线验证：
 *   - NATIVE_TOOL_NAMES 的全部工具真的可见（ctx.tools.get / getAll），NATIVE_COMMAND_NAMES 的命令真的 discovery 得到；
 *   - ctx.tools.execute() 能执行 video_status / video_next / video_evidence，返回规范 value；
 *   - 参数错误由宿主变成 isError 结果；
 *   - CommandRuntime.execute() 记录 command/run + command/done 并返回可直接渲染的文本；
 *   - handle.dispose() 后工具与命令全部消失。
 * 不写 profile、不启动 GUI、不读任何密钥/配置；只在系统临时目录建只读夹具工程。
 *
 * 退出码（与 host_contract_check / ci_check 同口径）：
 *   0 = 真跑了且通过；1 = 真跑了但契约不成立；
 *   3 = 未执行（没有 DSH_INSTALL_DIR / 读不到 asar 且没有可用重跑可执行文件 / 模块加载失败）——未执行不等于通过。
 *
 * 用法：node tools/native_entry_host_check.mjs
 *      DSH_INSTALL_DIR=... DSH_NODE_EXECUTABLE=... node tools/native_entry_host_check.mjs
 *      （DSH_VIDEO_PYTHON 可覆盖 Python 命令；默认按 native 默认值 python）
 */
import { spawnSync } from "node:child_process";
import { copyFile, mkdir, mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ROOT = fileURLToPath(new URL("../", import.meta.url));
const REEXEC_FLAG = "DSH_NATIVE_ENTRY_REEXEC";
const EXIT_NOT_RUN = 3;
let checks = 0;
const notes = [];

class MissingRuntime extends Error {}
function check(condition, message) {
  checks += 1;
  if (!condition) throw new Error(message);
}
function eq(actual, expected, message) {
  check(actual === expected, message + "（actual=" + JSON.stringify(actual) + " expected=" + JSON.stringify(expected) + "）");
}
function notRun(reason) {
  console.log("SKIP 原生入口宿主验证：" + reason + "（未执行，不等于通过）");
  return EXIT_NOT_RUN;
}
function reexec(executable) {
  const child = spawnSync(executable, [fileURLToPath(import.meta.url)], {
    stdio: "inherit",
    env: { ...process.env, ELECTRON_RUN_AS_NODE: "1", [REEXEC_FLAG]: "1" },
  });
  if (child.error) return notRun("换用 " + executable + " 重跑失败：" + child.error.message);
  return typeof child.status === "number" ? child.status : 1;
}
async function loadHostModule(file, label) {
  try {
    return await import(pathToFileURL(file).href);
  } catch (error) {
    throw new MissingRuntime("拿不到宿主模块 " + label + "（" + file + "）：" + ((error && (error.code || error.message)) || String(error)));
  }
}
async function waitFor(read, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const value = read();
    if (value !== undefined && value !== null) return value;
    await new Promise((done) => setTimeout(done, 20));
  }
  return undefined;
}

async function main() {
  const installDir = String(process.env.DSH_INSTALL_DIR ?? "").trim();
  if (installDir === "") return notRun("没有 DSH_INSTALL_DIR：只验正在运行的安装，不猜其他 DSH");
  if (installDir.includes(".asar") && process.env[REEXEC_FLAG] !== "1") {
    const executable = String(process.env.DSH_NODE_EXECUTABLE ?? "").trim();
    if (executable === "") return notRun("DSH 装在 app.asar 里，而当前 Node 读不了 asar，也没有 DSH_NODE_EXECUTABLE 可重跑");
    return reexec(executable);
  }
  if (installDir.includes(".asar") && process.versions.electron === undefined) {
    return notRun("当前运行时不是 Electron（无法读 app.asar）：意味着重跑环境没有生效");
  }
  const cliManifest = JSON.parse(await readFile(join(installDir, "package.json"), "utf8"));
  eq(cliManifest.name, "@deepseek-ai/dsh", "DSH_INSTALL_DIR 必须指向 @deepseek-ai/dsh");
  const scopeDir = resolve(installDir, "..");
  const cordis = await loadHostModule(join(scopeDir, "cordis", "lib", "index.js"), "cordis");
  const toolsMod = await loadHostModule(join(scopeDir, "dsh-tools", "lib", "index.js"), "dsh-tools");
  const commandsMod = await loadHostModule(join(scopeDir, "dsh-commands", "lib", "index.js"), "dsh-commands");
  const nativeMod = await loadHostModule(join(scopeDir, "dsh-tool-registry-native", "lib", "index.js"), "dsh-tool-registry-native");
  const toolsManifest = JSON.parse(await readFile(join(scopeDir, "dsh-tools", "package.json"), "utf8"));
  const commandsManifest = JSON.parse(await readFile(join(scopeDir, "dsh-commands", "package.json"), "utf8"));
  const plugin = await loadHostModule(join(ROOT, "providers", "native-entry.js"), "providers/native-entry.js");

  // 只提供 ToolsService 构造/注册所需的 systemPrompt 最小接口；不挂完整 SystemPrompt（它依赖 sessionProjections）。
  const ctx = new cordis.Context();
  ctx.provide("systemPrompt", {
    tools() { return () => {}; },
    section() { return () => {}; },
    getSectionOrder() { return 0; },
  });
  await ctx.plugin(toolsMod.default);
  await ctx.plugin(nativeMod);
  await ctx.plugin(commandsMod.default);
  const tools = await waitFor(() => ctx.get("tools"), 5000);
  check(tools !== undefined, "真 ToolRuntime 没有挂到 ctx.tools");
  const commands = await waitFor(() => ctx.get("commands"), 5000);
  check(commands !== undefined, "真 CommandRuntime 没有挂到 ctx.commands");

  // 临时夹具工程：用 bundled fixture design/film 做真实试渲，out/ 放哨兵确认不覆盖。
  const fixture = await mkdtemp(join(tmpdir(), "vs-native-host-"));
  let handle;
  try {
    const project = join(fixture, "project");
    await mkdir(join(project, "work"), { recursive: true });
    await mkdir(join(project, "out"), { recursive: true });
    await copyFile(join(ROOT, "skills/video-studio/assets/design_fixture.json"), join(project, "work/design.json"));
    await copyFile(join(ROOT, "skills/video-studio/assets/film.json"), join(project, "film.json"));
    await writeFile(join(project, "out/film.mp4"), "HOST-CHECK-ORIGINAL-FINAL", "utf8");
    // 用真 workingDirectory 形状：提供服务的 get(session) 返回夹具根；session 只作键。
    const cmdEvents = [];
    const fakeSession = { id: "host-check-session", append(type, payload) { cmdEvents.push({ type, payload }); } };
    ctx.provide("workingDirectory", { get: (session) => session === fakeSession ? project : undefined, host: () => undefined });
    const rawConfig = {};
    handle = plugin.applyNative(ctx, rawConfig);
    const ready = await waitFor(() => tools.get("video_status") && commands.find(undefined, "video-status"), 8000);
    check(ready !== undefined, "applyNative 后真工具注册表在 8s 内没有出现 video_status / video-status；handle=" + JSON.stringify(handle.getState()));
    eq(handle.status, "registered", "handle.status 应为 registered");
    const names = tools.getAll().map((t) => t.name).sort();
    eq(JSON.stringify(names), JSON.stringify([...plugin.NATIVE_TOOL_NAMES].sort()), "ctx.tools 可见工具恰为 4 个约定工具");
    const descriptors = commands.list(undefined);
    eq(JSON.stringify(descriptors.map((d) => d.name).sort()), JSON.stringify([...plugin.NATIVE_COMMAND_NAMES].sort()), "CommandRuntime.list 返回 2 个约定命令描述符");
    const statusDef = tools.get("video_status");
    check(descriptors.every((d) => typeof d.description === "string" && d.description.length > 0), "命令描述符带非空 description");
    const schemaCheck = [];
    for (const name of plugin.NATIVE_TOOL_NAMES) {
      const def = tools.get(name);
      try { toolsMod.assertSupportedJsonSchema(def.output.schema); } catch (e) { schemaCheck.push(name + ".output: " + e.message); }
      try { toolsMod.assertSupportedJsonSchema(def.parameters); } catch (e) { schemaCheck.push(name + ".parameters: " + e.message); }
      check(typeof def.execute === "function" && typeof def.output.render === "function", name + " 有 execute/output.render");
    }
    eq(schemaCheck.length, 0, "宿主 assertSupportedJsonSchema 接受所有工具 schema：" + schemaCheck.join("; "));

    const actor = { agent: { session: fakeSession }, signal: new AbortController().signal };
    const call = async (id, name, args, signal = new AbortController().signal) => {
      const out = await tools.execute({
        calls: [{ type: "tool-call", id, name, arguments: JSON.stringify(args ?? {}) }],
        signal, agent: actor.agent, log: undefined,
      });
      check(out.results.length === 1 && out.results[0].callId === id, "一次调用返回一条同 callId 的结果");
      return out.results[0].result;
    };

    // 1) video_status / video_next：真 make.py next --json（只读）
    const statusRes = await call("s1", "video_status", {});
    check(statusRes.isError === false, "video_status 被真流水线执行成功（isError=false）：" + JSON.stringify(statusRes.isError ? statusRes.error : "").slice(0, 300));
    const sv = statusRes.value;
    eq(sv.ok, true, "video_status 夹具工程 ok=true（" + JSON.stringify(sv).slice(0, 400) + "）");
    check(typeof sv.state.step === "string" && sv.state.step.length > 0, "video_status.state.step 非空");
    eq(sv.film.present, true, "静态事实读到 film.json");
    eq(sv.artifacts.design, true, "静态事实读到 work/design.json");
    check(statusRes.content?.[0]?.type === "text" && JSON.parse(statusRes.content[0].text).ok === true, "video_status 的文本投影是合法 JSON 且 ok=true");
    const nextRes = await call("s2", "video_next", {});
    check(nextRes.isError === false && nextRes.value.ok === true, "video_next 被真流水线执行成功");
    check(typeof nextRes.value.step === "string" && typeof nextRes.value.command === "string", "video_next 返回 step 与 command");
    notes.push("fixture step=" + sv.state.step + "; next.command=" + JSON.stringify(nextRes.value.command));

    // 2) video_evidence：真 evidencepack / reviewloop（只读，不 build）
    const evRes = await call("e1", "video_evidence", { view: "review" });
    check(evRes.isError === false, "video_evidence view=review 执行成功");
    eq(evRes.value.ok, true, "reviewloop.py status 读取成功 ok=true");
    check(typeof evRes.value.state === "string", "review 返回 state（" + evRes.value.state + "）");
    eq(evRes.value.passed, false, "空工程 no-packet 时 passed=false");
    const ev2 = await call("e2", "video_evidence", {});
    check(ev2.isError === false, "video_evidence 默认 view=evidence 被真流水线接受");
    eq(ev2.value.ok, false, "空夹具工程无证据包 => ok=false（不谎报成功）");
    check(typeof ev2.value.state === "string" && ev2.value.payload && typeof ev2.value.payload === "object", "evidence 返回 state 与有界 payload");
    const hist = await call("e3", "video_evidence", { view: "history" });
    check(hist.isError === false && hist.value.ok === true, "view=history 读取成功");

    // 3) 参数校验与失败不谎报：未知参数 / 不存在项目 / 确认门禁
    const badArgs = await call("b1", "video_next", { bogus: 1 });
    eq(badArgs.isError, true, "未知参数被手写校验拒绝 => 真流水线 isError=true");
    check(String(badArgs.error?.message ?? "").includes("未知参数"), "错误消息说明未知参数");
    const missingProject = await call("b2", "video_status", { project: join(fixture, "no-such-dir") });
    eq(missingProject.isError, false, "不存在的项目不是协议错误（工具返回结构化失败）");
    eq(missingProject.value.ok, false, "不存在项目 ok=false");
    eq(missingProject.value.code, "project_not_found", "不存在项目 code=project_not_found");
    const previewNoConfirm = await call("b3", "video_preview", { confirm: false });
    eq(previewNoConfirm.isError, false, "confirm:false 返回结构化失败");
    eq(previewNoConfirm.value.code, "confirmation_required", "confirm:false => confirmation_required");
    check(!existsSync(join(project, "work", "native-preview")), "confirm:false 不创建预览目录");

    // 4) 真 previewkit 局部试渲：1 帧；校验实际文件、只写新目录、正式产物未被覆盖。
    const previewRes = await call("p1", "video_preview", { confirm: true, frames: 1 });
    check(previewRes.isError === false, "video_preview 被真流水线执行（isError=false）：" + JSON.stringify(previewRes.isError ? previewRes.error : "").slice(0, 300));
    const pv = previewRes.value;
    if (pv.ok !== true) {
      // 缺 PIL 等环境原因不属于本模块契约失败：记为显式 SKIP 事实（仍计为未通过，退出码 1）。
      throw new Error("真 previewkit 未能完成试渲：" + JSON.stringify(pv).slice(0, 800));
    }
    check(pv.outdir.startsWith("work/native-preview/run-"), "试渲只写新建 work/native-preview/run-* 目录");
    check(pv.sheet && pv.sheet.path.startsWith(pv.outdir) && (await stat(join(project, pv.sheet.path))).size > 0, "联系表实际存在且非空");
    check(pv.frames.length === 1 && (await stat(join(project, pv.frames[0].path))).size > 0, "1 张静帧实际存在且非空");
    eq(await readFile(join(project, "out/film.mp4"), "utf8"), "HOST-CHECK-ORIGINAL-FINAL", "正式成片哨兵未被覆盖");
    eq(pv.downgrades.length, 0, "bundled fixture 设计无场景降级");
    notes.push("preview: " + pv.frames.length + " frame, sheetBytes=" + pv.sheet.bytes + ", frameBytes=" + pv.frames[0].bytes + ", seconds=" + pv.seconds);

    // 4b) 受控修改实验：经真流水线 create → patch → run（真 previewkit）→ 未确认 apply 被拒 → 确认后写回并备份。
    const originalFilm = await readFile(join(project, "film.json"), "utf8");
    const exCreate = await call("x1", "video_experiment", { action: "create", target: "film.json" });
    check(exCreate.isError === false && exCreate.value.ok === true && typeof exCreate.value.id === "string", "video_experiment create 经真流水线成功");
    const expId = exCreate.value.id;
    const exNoId = await call("x2", "video_experiment", { action: "patch", ops_json: "[]" });
    eq(exNoId.isError, true, "patch 缺 id 被工具参数校验拒绝");
    const exBadOps = await call("x3", "video_experiment", { action: "patch", id: expId, ops_json: "{}" });
    eq(exBadOps.isError, true, "patch 的 ops_json 非数组被拒绝");
    const exPatch = await call("x4", "video_experiment", { action: "patch", id: expId, ops_json: JSON.stringify([{ op: "set", path: "/title", value: "受控修改实验片" }]) });
    check(exPatch.isError === false && exPatch.value.ok === true && exPatch.value.revision === 1, "patch 在沙盒里改候选成功");
    eq(await readFile(join(project, "film.json"), "utf8"), originalFilm, "patch 阶段正式 film.json 字节未变");
    const exNoConfirm = await call("x5", "video_experiment", { action: "apply", id: expId });
    eq(exNoConfirm.isError, false, "未确认 apply 返回结构化失败");
    eq(exNoConfirm.value.code, "confirmation_required", "未确认 apply => confirmation_required");
    eq(await readFile(join(project, "film.json"), "utf8"), originalFilm, "未确认 apply 不写正式文件");
    const exRun = await call("x6", "video_experiment", { action: "run", id: expId, frames: 1 });
    check(exRun.isError === false, "video_experiment run 经真流水线执行（isError=false）");
    check(exRun.value.ok === true && exRun.value.verdict && exRun.value.verdict.filmcheckOk === true, "run 返回比较结论且候选 filmcheck 通过：" + JSON.stringify(exRun.value).slice(0, 800));
    const compareFile = join(project, exRun.value.compare);
    check(existsSync(compareFile) && (await stat(compareFile)).size > 0, "COMPARE.json 实际存在");
    eq(await readFile(join(project, "film.json"), "utf8"), originalFilm, "run 不改正式 film.json");
    if (exRun.value.verdict.hardChecksOk === true) {
      const exApply = await call("x7", "video_experiment", { action: "apply", id: expId, confirm: true });
      check(exApply.isError === false && exApply.value.ok === true && exApply.value.applied === true, "确认且候选通过后 apply 写入正式文件");
      check(JSON.parse(await readFile(join(project, "film.json"), "utf8")).title === "受控修改实验片", "应用后的 film.json 确实只带候选改动");
      check(typeof exApply.value.backup === "string" && (await readFile(join(project, exApply.value.backup), "utf8")) === originalFilm, "apply 前保存了逐字节备份");
      const exAgain = await call("x8", "video_experiment", { action: "apply", id: expId, confirm: true });
      eq(exAgain.value.ok, false, "同一实验不能重复 apply");
    } else {
      notes.push("experiment: run 未通过 filmcheck/precheck，apply 未执行（符合门禁）");
    }

    // 5) 真 CommandRuntime.execute：/video-status、/video-next；事件是 command/run + command/done，不产生模型消息。
    const fakeAgent = { session: fakeSession };
    const cmdSignal = new AbortController().signal;
    const cmd1 = await commands.execute(fakeAgent, "/video-status", [], cmdSignal);
    check(cmd1 !== undefined && cmd1.result.kind === "success", "/video-status 经真 CommandRuntime 执行成功：" + JSON.stringify(cmd1?.result).slice(0, 300));
    check(typeof cmd1.result.text === "string" && cmd1.result.text.includes("video-studio 状态") && cmd1.result.text.includes(sv.state.step), "/video-status 文本包含真实步骤（" + JSON.stringify(cmd1?.result?.text).slice(0, 500) + "）");
    check(cmd1.result.text.length <= 2500, "/video-status 文本有界");
    eq(JSON.stringify(cmdEvents.map((e) => e.type)), JSON.stringify(["command/run", "command/done"]), "命令只追加 command/run + command/done 两个日志事件（不是模型消息）");
    eq(cmdEvents[1].payload.kind, "success", "command/done 记录 success");
    const cmdEventsBefore = cmdEvents.length;
    const cmd2 = await commands.execute(fakeAgent, "/video-next", [], cmdSignal);
    check(cmd2 !== undefined && cmd2.result.kind === "success" && cmd2.result.text.includes(nextRes.value.command), "/video-next 经真 CommandRuntime 执行并返回下一步命令");
    eq(cmdEvents.length - cmdEventsBefore, 2, "第二次命令再追加一对生命周期事件");
    const withInput = await commands.execute(fakeAgent, "/video-status " + project, [], cmdSignal);
    check(withInput !== undefined && withInput.result.kind === "success", "/video-status 可带显式项目目录（rawInput）");
    const unknownCmd = await commands.execute(fakeAgent, "/video-nope", [], cmdSignal);
    eq(unknownCmd, undefined, "未知命令不被注册表接纳");
    const cmdBad = await commands.execute(fakeAgent, "/video-next " + "x".repeat(2000), [], cmdSignal);
    check(cmdBad !== undefined && cmdBad.result.kind === "error", "过长输入返回 command error 而非崩溃");

    // 6) 重复注册同名命令由真 CommandRuntime 拒绝，并只影响该实例（applyNative 必须捕获并告警）。
    const duplicate = plugin.applyNative(ctx, {});
    await waitFor(() => duplicate.getState().warnings.some((w) => w.includes("already registered")) || duplicate.status === "registered", 3000);
    check(duplicate.warnings.length > 0, "第二实例同名注册冲突必须反映在 warnings（" + JSON.stringify(duplicate.warnings).slice(0, 300) + "）");
    eq(handle.tools.length, plugin.NATIVE_TOOL_NAMES.length, "冲突的第二实例不影响第一实例的工具集合");
    await duplicate.dispose();
    eq(tools.get("video_status") !== undefined, true, "释放冲突第二实例后第一实例工具仍在");

    // 7) 释放：handle.dispose() 后真注册表里全部消失；重复 dispose 幂等。
    await handle.dispose();
    handle = undefined;
    const after = tools.getAll().map((t) => t.name).filter((n) => n.startsWith("video_"));
    eq(after.length, 0, "handle.dispose() 后 ctx.tools.getAll() 不再含 video_* 工具（实际 " + JSON.stringify(after) + "）");
    eq(commands.find(undefined, "video-status"), undefined, "handle.dispose() 后 video-status 命令已注销");
    eq(commands.find(undefined, "video-next"), undefined, "handle.dispose() 后 video-next 命令已注销");
    // 释放后新加载的注册不应复活；再 apply 一次应可重新注册（服务重载/插件重启用场景）。
    const again = plugin.applyNative(ctx, rawConfig);
    const readyAgain = await waitFor(() => tools.get("video_status") && commands.find(undefined, "video-status"), 5000);
    check(readyAgain !== undefined && again.status === "registered", "dispose 后可重新 applyNative 注册");
    await again.dispose();

    // 8) 经插件真实入口 index.apply(ctx, config) 接入：不只直接调 providers/native-entry.js。
    // 独立 Context + 最小 skills 桩，避免影响上方的 skills/host 生命周期。
    const entryMod = await loadHostModule(join(ROOT, "index.js"), "index.js");
    const ctxEntry = new cordis.Context();
    ctxEntry.provide("systemPrompt", {
      tools() { return () => {}; }, section() { return () => {}; }, getSectionOrder() { return 0; },
    });
    const providers = [];
    ctxEntry.provide("skills", { registerProvider(create) { providers.push(create); return () => {}; } });
    ctxEntry.provide("workingDirectory", { get: (session) => session === fakeSession ? project : undefined, host: () => undefined });
    await ctxEntry.plugin(toolsMod.default);
    await ctxEntry.plugin(nativeMod);
    await ctxEntry.plugin(commandsMod.default);
    const entryTools = await waitFor(() => ctxEntry.get("tools"), 5000);
    const entryCommands = await waitFor(() => ctxEntry.get("commands"), 5000);
    check(entryTools !== undefined && entryCommands !== undefined, "集成入口 Context 缺真 tools/commands 服务");
    entryMod.apply(ctxEntry, { native: { enabled: true, timeoutMs: 5000 } });
    const entryReady = await waitFor(() => entryTools.get("video_status") && entryCommands.find(undefined, "video-status"), 8000);
    check(entryReady !== undefined, "index.apply 后真宿主没有自动注册 video_status/video-status（检查 attachNative 动态 import）");
    eq(providers.length, 1, "index.apply 在注册原生入口的同时仍注册技能 provider");
    eq(JSON.stringify(entryTools.getAll().map((t) => t.name).filter((n) => n.startsWith("video_")).sort()), JSON.stringify([...plugin.NATIVE_TOOL_NAMES].sort()), "index.apply 后可见的 video_* 工具恰为约定的全部工具");
    eq(entryCommands.find(undefined, "video-next") !== undefined, true, "index.apply 后 video-next 命令已注册");
    try { await ctxEntry.fiber?.dispose?.(); } catch { /* 尽力清理 */ }

    console.log("PASS 原生入口宿主验证：DSH " + cliManifest.version + "（dsh-tools " + toolsManifest.version + " / dsh-commands " + commandsManifest.version
      + " / cordis " + (await readFile(join(scopeDir, "cordis/package.json"), "utf8").then((t) => JSON.parse(t).version).catch(() => "?")) + "）"
      + "：真 Cordis Context + ToolRuntime + NativeToolRegistry + CommandRuntime 上注册 " + plugin.NATIVE_TOOL_NAMES.length + " 工具/" + plugin.NATIVE_COMMAND_NAMES.length + " 命令，经宿主流水线执行 status/next/evidence/preview/experiment/review/history 与两条命令；index.apply 自动接入已验证；"
      + checks + " 条断言通过；" + notes.join("；"));
    return 0;
  } finally {
    try { if (handle) await handle.dispose(); } catch { /* ignore */ }
    try { await ctx.fiber.dispose(); } catch { /* ignore */ }
    await rm(fixture, { recursive: true, force: true });
  }
}

main().then((code) => { process.exitCode = code; }).catch((error) => {
  if (error instanceof MissingRuntime) { process.exitCode = notRun(error.message); return; }
  console.log("FAIL 原生入口宿主验证：" + (error && error.message ? error.message : String(error)));
  process.exitCode = 1;
});
