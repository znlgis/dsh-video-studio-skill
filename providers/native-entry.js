/**
 * providers/native-entry.js — video-studio 的可选 DSH Host 原生入口。
 *
 * 设计约束（2026-12-19 针对 DSH 0.3.0-rc.4 实测核对）：
 *   - 不静态 import 任何 @deepseek-ai/* 包：插件目录解析不到宿主包，缺包时
 *     整个入口直接 ERR_MODULE_NOT_FOUND，技能 provider 也会一起挂掉；
 *   - Host 服务通过 ctx.inject(['tools'], ...) / ctx.inject(['commands'], ...) 可选接入，
 *     两个服务彼此独立；服务不在时只是等待/跳过并告警，不抛错、不影响技能注册；
 *   - 注册返回的 disposer 显式收集，ctx.inject 的 fiber 交给 Cordis 生命周期并
 *     在 handle.dispose() 里一并释放；
 *   - 所有工具只读优先，不直调任何模型/HTTP API、不读取任何密钥或 profile 配置；
 *     子进程只拿到最小环境变量白名单（不透传 process.env 里的密钥）；
 *   - 工具结果是纯 JSON（有界），失败时 ok:false + code + message，绝不谎报成功。
 *
 * 入口：
 *   applyNative(ctx, config)              推荐接入；同步返回 handle（含 dispose/getState）
 *   registerVideoStudioHost(ctx, config)  只注册到「当前已经可用」的 tools/commands 服务
 *   createVideoStudioTools(config, deps)  纯工厂，供自检/宿主验证复用
 *   createVideoStudioCommands(config, deps)
 *   runManagedProcess(spec)               受控子进程（超时/取消/输出上限），自检直接覆盖
 *
 * 依赖说明：仅 Node 内置模块；Node >= 20。
 */
import { spawn } from "node:child_process";
import { constants as fsConstants, existsSync, statSync } from "node:fs";
import { access, lstat, mkdir, mkdtemp, readFile, realpath, stat, writeFile } from "node:fs/promises";
import { isAbsolute, join, relative, resolve as resolvePath, sep } from "node:path";
import { fileURLToPath } from "node:url";

/** 包根（本文件位于 providers/ 下）。 */
const PACKAGE_ROOT = fileURLToPath(new URL("../", import.meta.url));
/** 技能脚本目录（只读查询与 previewkit 都从这里启动）。 */
export const SKILL_SCRIPTS_DIR = join(PACKAGE_ROOT, "skills", "video-studio", "scripts");
/** 工具与命令的稳定名字（顺序也是注册顺序）。 */
export const NATIVE_TOOL_NAMES = Object.freeze(["video_status", "video_next", "video_evidence", "video_preview", "video_experiment"]);
export const NATIVE_COMMAND_NAMES = Object.freeze(["video-status", "video-next"]);

const MAX_STDOUT_BYTES = 512 * 1024;
const MAX_STDERR_BYTES = 16 * 1024;
const MAX_JSON_FILE_BYTES = 2 * 1024 * 1024;
const MAX_TEXT_CHARS = 2400;
const DEFAULT_TIMEOUT_MS = 20000;
const DEFAULT_PREVIEW_TIMEOUT_MS = 180000;
const DEFAULT_PREVIEW_MAX_FRAMES = 4;
const MIN_READ_TIMEOUT_MS = 1000;
const MAX_READ_TIMEOUT_MS = 120000;
const MIN_PREVIEW_TIMEOUT_MS = 5000;
const MAX_PREVIEW_TIMEOUT_MS = 900000;
const COMMON_OUTPUT_SCHEMA = Object.freeze({
  type: "object",
  additionalProperties: true,
  properties: {
    ok: { type: "boolean" },
    tool: { type: "string" },
    readOnly: { type: "boolean" },
    code: { type: "string" },
    message: { type: "string" },
    hint: { type: "string" },
  },
  required: ["ok"],
});

/** 取错误文本（带 code，便于区分缺命令与命令失败）。 */
export function errorText(error) {
  try {
    if (error && typeof error === "object") {
      const code = typeof error.code === "string" && error.code ? error.code : "";
      const msg = typeof error.message === "string" ? error.message : String(error);
      return code && !msg.includes(code) ? code + ": " + msg : msg;
    }
    return String(error);
  } catch {
    return "<unrenderable error>";
  }
}

/** 截断字符串并标记省略号（非字符串返回 undefined）。 */
function clip(value, max) {
  if (typeof value !== "string") return undefined;
  return value.length > max ? value.slice(0, max) + "…" : value;
}

/** 把绝对路径压成项目相对路径（项目外保留绝对路径并截断）。 */
function projectRelative(root, file) {
  if (typeof file !== "string" || file === "") return "";
  const abs = resolvePath(root, file);
  const rel = relative(root, abs);
  if (rel === "" || rel.startsWith("..") || isAbsolute(rel)) return clip(abs, 500);
  return rel.split(sep).join("/");
}

/** 有界 JSON 拷贝：限制深度、数组/对象条目数、单字符串与总字符预算。 */
export function boundJson(value, limits = {}) {
  const maxDepth = limits.maxDepth ?? 9;
  const maxArray = limits.maxArray ?? 30;
  const maxKeys = limits.maxKeys ?? 60;
  const maxString = limits.maxString ?? 1200;
  let budget = limits.maxTotalChars ?? 16000;
  const state = { truncated: false, path: new WeakSet() };
  function walk(v, depth) {
    if (v === null) return null;
    const t = typeof v;
    if (t === "string") {
      let s = v;
      if (s.length > maxString) { state.truncated = true; s = s.slice(0, maxString) + "…"; }
      if (s.length > budget) { s = s.slice(0, Math.max(0, budget)) + "…"; state.truncated = true; }
      budget -= s.length;
      return s;
    }
    if (t === "number") {
      if (!Number.isFinite(v)) { state.truncated = true; return null; }
      budget -= String(v).length;
      return v;
    }
    if (t === "boolean") { budget -= v ? 4 : 5; return v; }
    if (t !== "object") { state.truncated = true; return undefined; }
    if (depth >= maxDepth) { state.truncated = true; return "[truncated]"; }
    if (state.path.has(v)) { state.truncated = true; return "[circular]"; }
    state.path.add(v);
    if (Array.isArray(v)) {
      const out = [];
      const n = Math.min(v.length, maxArray);
      if (v.length > n) state.truncated = true;
      for (let i = 0; i < n; i++) {
        if (budget <= 0) { state.truncated = true; break; }
        const item = walk(v[i], depth + 1);
        if (item !== undefined) out.push(item);
      }
      budget -= 2;
      state.path.delete(v);
      return out;
    }
    const out = {};
    const keys = Object.keys(v);
    const n = Math.min(keys.length, maxKeys);
    if (keys.length > n) state.truncated = true;
    for (let i = 0; i < n; i++) {
      const key = keys[i];
      if (key.length > 128) { state.truncated = true; continue; }
      if (budget <= 0) { state.truncated = true; break; }
      const item = walk(v[key], depth + 1);
      if (item !== undefined) { out[key] = item; budget -= key.length; }
    }
    budget -= 2;
    state.path.delete(v);
    return out;
  }
  const protectedValue = walk(value, 0);
  return { value: protectedValue, truncated: state.truncated };
}

/** 数值参数解析：非数字/非有限值给告警并回退默认值，再夹到 [min,max]。 */
function readInteger(raw, key, fallback, min, max, warnings) {
  const value = raw[key];
  if (value === undefined) return fallback;
  if (typeof value !== "number" || !Number.isFinite(value)) {
    warnings.push("native." + key + " 必须是数字，收到 " + JSON.stringify(value) + "，用默认 " + fallback);
    return fallback;
  }
  const integer = Math.trunc(value);
  const clamped = Math.min(max, Math.max(min, integer));
  if (clamped !== value) warnings.push("native." + key + "=" + value + " 已夹到 " + clamped);
  return clamped;
}

/** 归一化 native 适配配置（永不抛错：可选适配器不能因为配置写错拖垮技能 provider）。 */
export function resolveNativeOptions(raw) {
  const warnings = [];
  const envPython = process.env && typeof process.env.DSH_VIDEO_PYTHON === "string"
    ? process.env.DSH_VIDEO_PYTHON.trim() : "";
  const defaults = {
    enabled: true,
    projectRoot: undefined,
    python: envPython || "python",
    timeoutMs: DEFAULT_TIMEOUT_MS,
    previewTimeoutMs: DEFAULT_PREVIEW_TIMEOUT_MS,
    previewMaxFrames: DEFAULT_PREVIEW_MAX_FRAMES,
  };
  if (raw === undefined || raw === null) return { options: defaults, warnings };
  if (typeof raw !== "object" || Array.isArray(raw)) {
    warnings.push("native 配置必须是对象，已禁用原生入口（技能 provider 不受影响）");
    return { options: { ...defaults, enabled: false }, warnings };
  }
  const allowed = new Set(["enabled", "projectRoot", "python", "timeoutMs", "previewTimeoutMs", "previewMaxFrames"]);
  for (const key of Object.keys(raw)) {
    if (!allowed.has(key)) warnings.push("忽略未知 native 配置项 " + JSON.stringify(key));
  }
  const options = { ...defaults };
  if (raw.enabled !== undefined) {
    if (typeof raw.enabled === "boolean") options.enabled = raw.enabled;
    else warnings.push("native.enabled 必须是布尔值，用默认 true");
  }
  if (raw.projectRoot !== undefined) {
    if (typeof raw.projectRoot === "string" && raw.projectRoot.trim() !== "") options.projectRoot = raw.projectRoot.trim();
    else warnings.push("native.projectRoot 必须是非空字符串（省略时用会话工作目录）");
  }
  if (raw.python !== undefined) {
    if (typeof raw.python === "string" && raw.python.trim() !== "") {
      const candidate = raw.python.trim();
      // 单路径允许含空格（如 C:\Program Files\Python\python.exe，必须是真实存在的文件）；
      // 其余含空白的值（"py -3"、"python -u"）是多词命令——spawn 用 shell:false 会把它当
      // 一个可执行文件名查 ENOENT。这种配置以前 apply 成功却让所有工具报 python_unavailable，
      // 现在明确告警并回退默认解释器，绝不静默接受。
      let spacePathOk = false;
      if (/\s/.test(candidate) && /[\\/]/.test(candidate)) {
        try { spacePathOk = existsSync(candidate) && statSync(candidate).isFile(); } catch { spacePathOk = false; }
      }
      if (/\s/.test(candidate) && !spacePathOk) {
        warnings.push("native.python 只接受单个可执行文件名/路径，不接受命令参数（收到 " + JSON.stringify(candidate)
          + "，如 \"py -3\"）；已回退默认 " + JSON.stringify(options.python)
          + "。请改为 python.exe 的完整路径，或用 DSH_VIDEO_PYTHON 指向解释器（子进程不经 shell）。");
      } else {
        options.python = candidate;
      }
    } else {
      warnings.push("native.python 必须是非空字符串，用默认 " + JSON.stringify(options.python));
    }
  }
  options.timeoutMs = readInteger(raw, "timeoutMs", defaults.timeoutMs, MIN_READ_TIMEOUT_MS, MAX_READ_TIMEOUT_MS, warnings);
  options.previewTimeoutMs = readInteger(raw, "previewTimeoutMs", defaults.previewTimeoutMs,
    MIN_PREVIEW_TIMEOUT_MS, MAX_PREVIEW_TIMEOUT_MS, warnings);
  options.previewMaxFrames = readInteger(raw, "previewMaxFrames", defaults.previewMaxFrames, 1, 8, warnings);
  return { options, warnings };
}

/** 从 Cordis 上下文安全读一个可选服务（未注入时用 ctx.get；桩上下文直接读属性）。 */
export function getService(ctx, name) {
  if (ctx === null || ctx === undefined) return undefined;
  try {
    if (typeof ctx.get === "function") {
      const service = ctx.get(name);
      if (service !== undefined && service !== null) return service;
    }
  } catch { /* 无注入权限/没有该服务：继续尝试直接属性 */ }
  try {
    const service = ctx[name];
    if (service !== undefined && service !== null) return service;
  } catch { /* 服务不存在时 Cordis 代理会抛错 */ }
  return undefined;
}

/** 构造给 Python 子进程的最小环境（白名单；不传 process.env 里的任何密钥）。 */
function minimalChildEnv(extra) {
  const keep = new Set([
    "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "USERPROFILE",
    "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA", "PROGRAMFILES",
    "PROGRAMFILES(X86)", "COMMONPROGRAMFILES", "OS", "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER",
    // Python 运行时定位与虚拟环境需要（不是密钥）：OSGeo4W 等环境依赖 PYTHONHOME。
    "PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "CONDA_PREFIX",
  ]);
  const env = {};
  for (const [key, value] of Object.entries(process.env)) {
    if (typeof value === "string" && keep.has(key.toUpperCase())) env[key] = value;
  }
  env.PYTHONIOENCODING = "utf-8";
  env.PYTHONUTF8 = "1";
  env.PYTHONDONTWRITEBYTECODE = "1";
  if (extra && typeof extra === "object") {
    for (const [key, value] of Object.entries(extra)) if (typeof value === "string") env[key] = value;
  }
  return env;
}

/** 终止子进程树：先 kill，Windows 再用 taskkill /T /F 清后代。 */
function terminateProcess(child, spawner) {
  try { child.kill("SIGKILL"); } catch { /* 已退出 */ }
  if (process.platform === "win32" && child.pid) {
    try {
      const tk = (spawner || spawn)("taskkill", ["/pid", String(child.pid), "/T", "/F"], {
        windowsHide: true, stdio: "ignore",
      });
      tk.on("error", () => {});
      if (typeof tk.unref === "function") tk.unref();
    } catch { /* taskkill 不存在也不影响主路径 */ }
  }
}

/**
 * 受控执行一个子进程：shell:false、最小环境、stdout/stderr 上限、超时、AbortSignal。
 * 永不 reject：所有失败都变成结构化结果。
 */
export function runManagedProcess(spec) {
  const {
    command, args = [], cwd, timeoutMs, signal, env: extraEnv, spawnImpl = spawn,
    maxStdoutBytes = MAX_STDOUT_BYTES, maxStderrBytes = MAX_STDERR_BYTES,
  } = spec || {};
  return new Promise((resolvePromise) => {
    const startedAt = Date.now();
    const result = {
      ok: false, exitCode: null, signal: null, stdout: "", stderr: "",
      timedOut: false, aborted: false, stdoutTruncated: false, stderrTruncated: false,
      outputLimitExceeded: false, durationMs: 0,
    };
    const finish = (extra = {}) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      if (forceTimer) clearTimeout(forceTimer);
      if (signal && onAbort) { try { signal.removeEventListener("abort", onAbort); } catch { /* ignore */ } }
      result.stdout = stdout.toString("utf8");
      result.stderr = stderr.toString("utf8");
      result.durationMs = Date.now() - startedAt;
      Object.assign(result, extra);
      result.ok = !result.timedOut && !result.aborted && !result.outputLimitExceeded
        && !result.spawnError && result.exitCode === 0;
      resolvePromise(result);
    };
    let settled = false;
    let timer = null;
    let forceTimer = null;
    let child = null;
    let onAbort = null;
    let stdout = Buffer.alloc(0);
    let stderr = Buffer.alloc(0);
    const stopChild = () => {
      if (!child) return;
      terminateProcess(child, spawn);
      if (!forceTimer) {
        forceTimer = setTimeout(() => finish(), 3000);
        if (typeof forceTimer.unref === "function") forceTimer.unref();
      }
    };
    if (typeof command !== "string" || command.trim() === "") {
      finish({ spawnError: { code: "EINVALIDCOMMAND", message: "command 必须是非空字符串" } });
      return;
    }
    if (signal && signal.aborted) {
      result.aborted = true;
      finish();
      return;
    }
    try {
      child = spawnImpl(command, Array.isArray(args) ? args.map(String) : [], {
        cwd, env: minimalChildEnv(extraEnv), shell: false, windowsHide: true,
        stdio: ["ignore", "pipe", "pipe"],
      });
    } catch (error) {
      finish({ spawnError: { code: error?.code || "ESPAWN", message: errorText(error) } });
      return;
    }
    child.stdout?.on("data", (chunk) => {
      const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(String(chunk));
      const room = maxStdoutBytes - stdout.length;
      if (room > 0) stdout = Buffer.concat([stdout, buf.subarray(0, room)]);
      if (buf.length > room) {
        result.stdoutTruncated = true;
        result.outputLimitExceeded = true;
        stopChild();
      }
    });
    child.stderr?.on("data", (chunk) => {
      const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(String(chunk));
      const room = maxStderrBytes - stderr.length;
      if (room > 0) stderr = Buffer.concat([stderr, buf.subarray(0, room)]);
      if (buf.length > room) result.stderrTruncated = true;
    });
    child.on("error", (error) => {
      finish({ spawnError: { code: error?.code || "ESPAWN", message: errorText(error) } });
    });
    child.on("close", (code, sig) => {
      finish({ exitCode: typeof code === "number" ? code : null, signal: sig ?? null });
    });
    if (timeoutMs && Number.isFinite(timeoutMs) && timeoutMs > 0) {
      timer = setTimeout(() => {
        result.timedOut = true;
        stopChild();
      }, timeoutMs);
    }
    if (signal && typeof signal.addEventListener === "function") {
      onAbort = () => { result.aborted = true; stopChild(); };
      signal.addEventListener("abort", onAbort, { once: true });
    }
  });
}

/** 运行一个包内 Python 脚本；脚本缺失/runner 异常都返回结构化信息而不抛错。 */
async function runCli(scriptName, cliArgs, { cwd, timeoutMs, signal, cfg, deps }) {
  const scriptPath = join(SKILL_SCRIPTS_DIR, scriptName);
  try {
    await access(scriptPath, fsConstants.R_OK);
  } catch {
    return { missing: true, scriptName, scriptPath };
  }
  const runner = typeof deps?.runner === "function" ? deps.runner : runManagedProcess;
  let res;
  try {
    res = await runner({
      command: cfg.python, args: [scriptPath, ...cliArgs], cwd, timeoutMs, signal,
      maxStdoutBytes: MAX_STDOUT_BYTES, maxStderrBytes: MAX_STDERR_BYTES, env: deps?.env,
    });
  } catch (error) {
    return { scriptName, runnerError: errorText(error) };
  }
  return { scriptName, scriptPath, res: res || {} };
}

/** 把 runner 的非成功结果转成工具可用的结构化失败；成功返回 null。 */
function processFailure(call, timeoutMs) {
  const res = call.res || {};
  const tail = (text) => clip(String(text ?? "").trim().slice(-800), 800);
  if (res.spawnError) {
    const code = res.spawnError.code === "ENOENT" ? "python_unavailable" : "spawn_failed";
    return {
      ok: false, code, exitCode: res.exitCode ?? null,
      message: (code === "python_unavailable"
        ? "无法启动 Python（命令不存在）：" + res.spawnError.message
        : "无法启动子进程：" + res.spawnError.message),
      stderrTail: tail(res.stderr) || undefined,
    };
  }
  if (res.aborted) return { ok: false, code: "aborted", message: "操作已被取消" };
  if (res.timedOut) return {
    ok: false, code: "timeout", message: "子进程超时（" + timeoutMs + " ms）已终止",
    timeoutMs, stderrTail: tail(res.stderr) || undefined,
  };
  if (res.outputLimitExceeded) return {
    ok: false, code: "output_limit", message: "子进程输出超过上限，已终止",
    stderrTail: tail(res.stderr) || undefined,
  };
  if (res.ok !== true) return {
    ok: false, code: "cli_failed", exitCode: res.exitCode ?? null,
    message: "CLI 退出码 " + (res.exitCode ?? "null") + (res.signal ? "（signal " + res.signal + "）" : ""),
    stderrTail: tail(res.stderr) || undefined, stdoutTail: tail(res.stdout) || undefined,
  };
  return null;
}

/** 解析 CLI 的 stdout JSON（仅接受单个 JSON 对象）。 */
function parseJsonObject(stdout) {
  if (typeof stdout !== "string") return undefined;
  const trimmed = stdout.trim();
  if (!trimmed) return undefined;
  try {
    const parsed = JSON.parse(trimmed);
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : undefined;
  } catch {
    return undefined;
  }
}

/** 子进程结果的手写参数校验：args 必须是纯对象且只含允许键，类型必须正确。 */
function checkArgs(args, spec) {
  if (args === null || typeof args !== "object" || Array.isArray(args)) {
    throw new TypeError("参数必须是对象");
  }
  for (const key of Object.keys(args)) {
    if (!Object.hasOwn(spec, key)) throw new TypeError("未知参数：" + key);
  }
  const out = {};
  for (const [key, rule] of Object.entries(spec)) {
    const value = args[key];
    if (value === undefined) {
      if (rule.required) throw new TypeError("缺少必填参数：" + key);
      continue;
    }
    if (rule.type === "string") {
      if (typeof value !== "string") throw new TypeError(key + " 必须是字符串");
      if (rule.allowEmpty === false && value.trim() === "") throw new TypeError(key + " 不能为空");
      if (value.length > (rule.maxLength ?? 1024)) throw new TypeError(key + " 过长（上限 " + (rule.maxLength ?? 1024) + "）");
      if (value.includes("\u0000")) throw new TypeError(key + " 不能包含 NUL");
      if (rule.noNewline && /[\r\n]/.test(value)) throw new TypeError(key + " 不能包含换行");
      if (rule.pattern && !rule.pattern.test(value)) throw new TypeError(key + " 取值不合法");
    } else if (rule.type === "boolean") {
      if (typeof value !== "boolean") throw new TypeError(key + " 必须是布尔值");
    } else if (rule.type === "number") {
      if (typeof value !== "number" || !Number.isFinite(value)) throw new TypeError(key + " 必须是有限数字");
      if (rule.min !== undefined && value < rule.min) throw new TypeError(key + " 必须 >= " + rule.min);
      if (rule.max !== undefined && value > rule.max) throw new TypeError(key + " 必须 <= " + rule.max);
    } else if (rule.type === "integer") {
      if (typeof value !== "number" || !Number.isInteger(value)) throw new TypeError(key + " 必须是整数");
      if (rule.min !== undefined && value < rule.min) throw new TypeError(key + " 必须 >= " + rule.min);
      if (rule.max !== undefined && value > rule.max) throw new TypeError(key + " 必须 <= " + rule.max);
    } else if (rule.type === "stringOrInteger") {
      const str = typeof value === "string";
      const num = typeof value === "number" && Number.isInteger(value);
      if (!str && !num) throw new TypeError(key + " 必须是字符串或整数");
      if (str && (value.trim() === "" || value.length > 120)) throw new TypeError(key + " 取值不合法");
    } else {
      throw new TypeError("内部错误：未知参数规则 " + key);
    }
    out[key] = value;
  }
  return out;
}

/** 默认 JSON 文本渲染（纯函数；永不抛错）。 */
function renderJsonValue(_args, value) {
  try {
    return [{ type: "text", text: JSON.stringify(value, null, 2) }];
  } catch {
    return [{ type: "text", text: "{\n  \"ok\": false,\n  \"code\": \"render_failed\",\n  \"message\": \"工具结果无法序列化\"\n}" }];
  }
}

/** 深拷贝为严格 JSON 安全值：去掉 undefined 属性、非有限数字转 null；工具返回值必须无损可序列化。 */
function toJsonSafe(value, seen = new WeakSet()) {
  if (value === null) return null;
  const t = typeof value;
  if (t === "string" || t === "boolean") return value;
  if (t === "number") return Number.isFinite(value) ? value : null;
  if (t !== "object") return undefined;
  if (seen.has(value)) return "[circular]";
  seen.add(value);
  if (Array.isArray(value)) return value.map((item) => { const safe = toJsonSafe(item, seen); return safe === undefined ? null : safe; });
  const out = {};
  for (const key of Object.keys(value)) {
    const safe = toJsonSafe(value[key], seen);
    if (safe !== undefined) out[key] = safe;
  }
  return out;
}

/** 工具定义构造（无 defineTool 包；字段按 rc.4 ToolDefinition 契约手写）。 */
function makeTool(name, description, parameters, execute) {
  return {
    name, description, parameters,
    output: { schema: COMMON_OUTPUT_SCHEMA, render: renderJsonValue },
    async execute(args, exec) {
      return toJsonSafe(await execute(args, exec || {}));
    },
  };
}

/** 定位项目根：显式参数 > config.projectRoot > 会话 workingDirectory > process.cwd()。 */
export function resolveProjectRoot(ctx, exec, options, explicitProject) {
  const fromWd = () => {
    const session = exec?.agent?.session;
    if (!session) return undefined;
    const wd = getService(ctx, "workingDirectory");
    if (!wd || typeof wd.get !== "function") return undefined;
    try {
      const value = wd.get(session);
      if (typeof value !== "string" || value === "") return undefined;
      let remoteHost;
      if (typeof wd.host === "function") {
        try { const host = wd.host(session); if (host && typeof host === "object") remoteHost = host; } catch { /* host 不可用按本地处理 */ }
      }
      return { root: resolvePath(value), source: "session", remoteHost };
    } catch {
      return undefined;
    }
  };
  if (typeof explicitProject === "string" && explicitProject.trim() !== "") {
    const raw = explicitProject.trim();
    if (isAbsolute(raw)) return { root: resolvePath(raw), source: "argument" };
    // 显式相对 project 锚定会话工作目录（与工具描述/命令口径一致）；只有拿不到会话目录时
    // 才退回 config.projectRoot，再退回 process.cwd()。以前 config 优先，模型按描述传相对路径
    // 会静默落到另一个项目。
    let anchor;
    anchor = fromWd()?.root;
    if (!anchor && typeof options.projectRoot === "string" && options.projectRoot.trim() !== "") {
      anchor = resolvePath(options.projectRoot.trim());
    }
    if (!anchor) anchor = process.cwd();
    return { root: resolvePath(anchor, raw), source: "argument" };
  }
  if (typeof options.projectRoot === "string" && options.projectRoot.trim() !== "") {
    return { root: resolvePath(options.projectRoot.trim()), source: "config" };
  }
  const wdInfo = fromWd();
  if (wdInfo) return wdInfo;
  return { root: process.cwd(), source: "process.cwd" };
}

/** 解析并验证项目目录：返回 {ok:true, root, source} 或 {ok:false, ...diagnostic}。 */
async function prepareProject(ctx, exec, options, explicitProject) {
  const info = resolveProjectRoot(ctx, exec, options, explicitProject);
  if (info.remoteHost && !explicitProject) {
    return {
      ok: false, code: "remote_host_unsupported",
      message: "当前会话的执行主机不是本机（" + String(info.remoteHost.id ?? "unknown") + "），本机原生入口无法读取/试渲远端项目",
      hint: "切回本机会话，或显式传 project 指向本机上的项目目录",
    };
  }
  let st;
  try {
    st = await stat(info.root);
  } catch (error) {
    return {
      ok: false, code: "project_not_found", root: info.root, source: info.source,
      message: "项目目录不存在或不可读：" + clip(info.root, 400) + "（" + errorText(error) + "）",
    };
  }
  if (!st.isDirectory()) {
    return { ok: false, code: "project_not_directory", root: info.root, source: info.source, message: "project 不是目录：" + clip(info.root, 400) };
  }
  return { ok: true, root: resolvePath(info.root), source: info.source };
}

/** 探测一个项目内相对路径是否存在（只读、不抛错）。 */
async function probePath(root, rel) {
  try {
    const st = await stat(join(root, rel));
    return { present: true, kind: st.isDirectory() ? "directory" : st.isFile() ? "file" : "other", bytes: st.isFile() ? st.size : undefined };
  } catch {
    return { present: false };
  }
}

/** 只读静态事实：不运行任何脚本，也不写盘。 */
async function collectStaticFacts(root) {
  const filmPath = join(root, "film.json");
  const film = { path: "film.json", present: false };
  try {
    const st = await stat(filmPath);
    if (st.isFile()) {
      film.present = true;
      film.bytes = st.size;
      if (st.size > MAX_JSON_FILE_BYTES) {
        film.readable = false; film.reason = "file_too_large";
      } else {
        try {
          const data = JSON.parse(await readFile(filmPath, "utf8"));
          if (data && typeof data === "object" && !Array.isArray(data)) {
            film.readable = true;
            if (typeof data.title === "string") film.title = clip(data.title, 120);
            if (Array.isArray(data.lines)) film.lines = data.lines.length;
          } else { film.readable = false; film.reason = "not_an_object"; }
        } catch { film.readable = false; film.reason = "invalid_json"; }
      }
    }
  } catch { /* film.json 不存在：保持 present:false */ }
  const probes = {
    design: "work/design.json", proposal: "work/proposal.json", timeline: "work/timeline.json",
    evidence: "work/review/EVIDENCE.json", reviewPacket: "work/review/PACKET.md",
    reviewReceipt: "work/review/REVIEW.json", qcReport: "out/QC-REPORT.md", outputVideo: "out/film.mp4",
  };
  const artifacts = {};
  for (const [key, rel] of Object.entries(probes)) {
    artifacts[key] = (await probePath(root, rel)).present;
  }
  return { film, artifacts };
}

/** 调 make.py next --json（只读），返回归一化的下一步或结构化失败。 */
async function readNextState(projectRoot, cfg, deps, exec) {
  const call = await runCli("make.py", ["next", "--json"], {
    cwd: projectRoot, timeoutMs: cfg.timeoutMs, signal: exec?.signal, cfg, deps,
  });
  if (call.missing) {
    return { ok: false, code: "make_cli_missing", message: "找不到技能脚本 skills/video-studio/scripts/make.py（包不完整？）" };
  }
  if (call.runnerError) return { ok: false, code: "runner_error", message: "执行 runner 抛出异常：" + call.runnerError };
  const failed = processFailure(call, cfg.timeoutMs);
  if (failed) return attachPythonHint(failed, cfg);
  const payload = parseJsonObject(call.res.stdout);
  if (!payload) {
    return { ok: false, code: "invalid_cli_output", message: "make.py next --json 的 stdout 不是 JSON 对象", stderrTail: clip(String(call.res.stderr ?? "").trim().slice(-800), 800) || undefined };
  }
  if (typeof payload.step !== "string" || typeof payload.why !== "string" || typeof payload.cmd !== "string") {
    return { ok: false, code: "invalid_cli_output", message: "make.py next --json 缺少 step/why/cmd 字符串字段" };
  }
  const state = { step: clip(payload.step, 80), why: clip(payload.why, 600), command: clip(payload.cmd, 900) };
  if (typeof payload.detail === "string" && payload.detail !== "") state.detail = clip(payload.detail, 600);
  return { ok: true, state };
}

/** 给 python 启动失败补上可操作的配置提示。 */
function attachPythonHint(failure, cfg) {
  if (failure.code === "python_unavailable") {
    failure.hint = "未找到 Python 命令 " + JSON.stringify(cfg.python) + "；请在 native 配置里设 python，或设置环境变量 DSH_VIDEO_PYTHON";
  }
  return failure;
}

/* ============================== 工具实现 ============================== */

async function toolStatus(args, exec, ctx, cfg, deps) {
  const a = checkArgs(args, { project: { type: "string", allowEmpty: false, maxLength: 1024, noNewline: true } });
  const proj = await prepareProject(ctx, exec, cfg, a.project);
  if (!proj.ok) return { ok: false, tool: "video_status", readOnly: true, ...proj };
  const facts = await collectStaticFacts(proj.root);
  const next = await readNextState(proj.root, cfg, deps, exec);
  if (!next.ok) {
    return {
      ok: false, tool: "video_status", readOnly: true, degraded: true,
      project: { root: clip(proj.root, 500), source: proj.source },
      state: null, ...facts, ...next,
      message: "未能取得权威进度（make.py next 失败）：" + next.message,
    };
  }
  return {
    ok: true, tool: "video_status", readOnly: true,
    project: { root: clip(proj.root, 500), source: proj.source },
    state: next.state, ...facts,
  };
}

async function toolNext(args, exec, ctx, cfg, deps) {
  const a = checkArgs(args, { project: { type: "string", allowEmpty: false, maxLength: 1024, noNewline: true } });
  const proj = await prepareProject(ctx, exec, cfg, a.project);
  if (!proj.ok) return { ok: false, tool: "video_next", readOnly: true, ...proj };
  const next = await readNextState(proj.root, cfg, deps, exec);
  if (!next.ok) return { ok: false, tool: "video_next", readOnly: true, ...next };
  return {
    ok: true, tool: "video_next", readOnly: true,
    project: { root: clip(proj.root, 500), source: proj.source },
    next: next.state, ...next.state,
    hint: "命令里的 <SKILL_DIR> 指 video-studio 技能的 resourceBase；本工具只读，不代跑写操作。",
  };
}

/** video_evidence 的统一失败形状。 */
function evidenceFailure(tool, view, failure) {
  return { ok: false, tool, readOnly: true, view, ...failure };
}

/** 调 evidencepack.py / reviewloop.py 的只读查询并做有界化。 */
async function toolEvidence(args, exec, ctx, cfg, deps) {
  const a = checkArgs(args, {
    project: { type: "string", allowEmpty: false, maxLength: 1024, noNewline: true },
    view: { type: "string", pattern: /^(evidence|review|history)$/ },
    scene: { type: "string", allowEmpty: false, maxLength: 128, noNewline: true },
    at: { type: "number", min: 0, max: 86400 },
  });
  const view = a.view ?? "evidence";
  if (view !== "evidence" && (a.scene !== undefined || a.at !== undefined)) {
    throw new TypeError("scene / at 只适用于 view=evidence");
  }
  if (a.scene !== undefined && a.scene.startsWith("-")) throw new TypeError("scene 不能以 - 开头");
  const proj = await prepareProject(ctx, exec, cfg, a.project);
  if (!proj.ok) return evidenceFailure("video_evidence", view, proj);
  const scriptName = view === "evidence" ? "evidencepack.py" : "reviewloop.py";
  let cliArgs;
  if (view === "evidence") {
    cliArgs = ["query", "--work", "work", "--json"];
    if (a.scene !== undefined) cliArgs.push("--scene=" + a.scene);
    if (a.at !== undefined) cliArgs.push("--at=" + String(a.at));
  } else {
    cliArgs = [view === "review" ? "status" : "history", "--work", "work", "--json"];
  }
  const call = await runCli(scriptName, cliArgs, {
    cwd: proj.root, timeoutMs: cfg.timeoutMs, signal: exec?.signal, cfg, deps,
  });
  if (call.missing) {
    const code = view === "evidence" ? "evidence_unavailable" : "review_loop_unavailable";
    return evidenceFailure("video_evidence", view, {
      code,
      message: "找不到 skills/video-studio/scripts/" + scriptName + "：该能力尚未安装/落盘或包不完整（延迟发现，不缓存失败）",
      missingScript: "skills/video-studio/scripts/" + scriptName,
      hint: view === "evidence"
        ? "先由工作流生成证据包；本工具只读，不调用 evidencepack.py build。也可用 view=review 查看评审闭环状态"
        : "reviewloop.py 尚未可用；先完成审查工作流，再重试",
    });
  }
  if (call.runnerError) {
    return evidenceFailure("video_evidence", view, { code: "runner_error", message: "执行 runner 抛出异常：" + call.runnerError });
  }
  const res = call.res;
  const transportFailure = processFailure({ res: { ...res, ok: true } }, cfg.timeoutMs);
  if (transportFailure) return evidenceFailure("video_evidence", view, attachPythonHint(transportFailure, cfg));
  const payload = parseJsonObject(res.stdout);
  if (!payload) {
    return evidenceFailure("video_evidence", view, {
      code: "invalid_cli_output",
      message: scriptName + " 的 stdout 不是 JSON 对象（退出码 " + (res.exitCode ?? "null") + "）",
      exitCode: res.exitCode ?? null,
      stderrTail: clip(String(res.stderr ?? "").trim().slice(-800), 800) || undefined,
      stdoutTail: clip(String(res.stdout ?? "").trim().slice(-400), 400) || undefined,
    });
  }
  const readOk = res.exitCode === 0 && payload.ok === true;
  const bounded = boundJson(payload);
  const result = {
    ok: readOk, tool: "video_evidence", readOnly: true, view,
    exitCode: res.exitCode ?? null,
  };
  if (typeof payload.state === "string") result.state = clip(payload.state, 80);
  if (view === "evidence") {
    if (typeof payload.message === "string") result.message = clip(payload.message, 800);
    if (typeof payload.hint === "string" && payload.hint.trim() !== "") result.hint = clip(payload.hint, 800);
    if (typeof payload.error === "string" && payload.error.trim() !== "") result.error = clip(payload.error, 200);
    if (payload.gateCounts && typeof payload.gateCounts === "object") result.gateCounts = bounded.value.gateCounts;
    if (typeof payload.ok !== "boolean") result.code = "invalid_cli_output";
    result.truncated = bounded.truncated;
    result.payload = bounded.value;
  } else if (view === "review") {
    if (payload.review && typeof payload.review === "object") {
      result.passed = payload.review.passed === true;
      if (typeof payload.review.problems === "number") result.problems = payload.review.problems;
    }
    result.note = "ok 只表示读取成功；是否通过看 state 与 passed（或 payload.review.passed）。";
    if (typeof payload.ok !== "boolean") result.code = "invalid_cli_output";
    result.truncated = bounded.truncated;
    result.payload = bounded.value;
  } else {
    if (typeof payload.ok !== "boolean") result.code = "invalid_cli_output";
    result.truncated = bounded.truncated;
    result.payload = bounded.value;
  }
  if (res.stderr) {
    const errTail = clip(String(res.stderr).trim().slice(-800), 800);
    if (errTail) result.stderrTail = errTail;
  }
  return result;
}

/** 删除 undefined 字段（返回 JSON 安全的浅层对象）。 */
function compact(obj) {
  const out = {};
  for (const [key, value] of Object.entries(obj)) if (value !== undefined) out[key] = value;
  return out;
}

/** 校验 preview 输入文件路径：必须是项目内相对路径且为普通文件。 */
async function resolveProjectFile(root, rawPath, label) {
  if (rawPath === undefined) return undefined;
  const p = rawPath.trim();
  if (p === "" || p.includes("\u0000")) return { ok: false, code: "invalid_" + label, message: label + " 路径不合法" };
  if (isAbsolute(p) || /^[A-Za-z]:/.test(p)) {
    return { ok: false, code: "invalid_" + label, message: label + " 必须是项目内相对路径" };
  }
  const full = resolvePath(root, p);
  const rel = relative(root, full);
  const outside = (r) => r === ".." || r.startsWith(".." + sep) || isAbsolute(r);
  if (rel === "" || outside(rel)) {
    return { ok: false, code: "invalid_" + label, message: label + " 越出项目目录：" + clip(p, 200) };
  }
  // 词法包含不够：项目内的符号链接/junction 可能指向项目外。按 realpath 复核真实落点仍在真实项目根内；
  // 根目录自身也可能经 8.3 短名/符号链接表达，所以两侧都取 realpath 再比。
  let realRoot;
  let realFull;
  try {
    realRoot = await realpath(root);
    realFull = await realpath(full);
  } catch {
    return { ok: false, code: label + "_missing", message: label + " 文件不存在：" + rel.split(sep).join("/") };
  }
  const realRel = relative(realRoot, realFull);
  if (realRel === "" || outside(realRel)) {
    return { ok: false, code: "invalid_" + label, message: label + " 经符号链接指向项目目录之外，拒绝读取：" + clip(p, 200) };
  }
  let st;
  try { st = await stat(realFull); } catch { return { ok: false, code: label + "_missing", message: label + " 文件不存在：" + rel.split(sep).join("/") }; }
  if (!st.isFile()) return { ok: false, code: "invalid_" + label, message: label + " 不是普通文件：" + rel.split(sep).join("/") };
  if (st.size > MAX_JSON_FILE_BYTES) return { ok: false, code: label + "_too_large", message: label + " 文件超过 " + MAX_JSON_FILE_BYTES + " 字节上限" };
  return { ok: true, full, rel: rel.split(sep).join("/"), bytes: st.size };
}

/** 受控局部试渲：只写新建的 work/native-preview/run-* 目录，不碰正式产物。 */
async function toolPreview(args, exec, ctx, cfg, deps) {
  const a = checkArgs(args, {
    confirm: { type: "boolean", required: true },
    project: { type: "string", allowEmpty: false, maxLength: 1024, noNewline: true },
    design: { type: "string", allowEmpty: false, maxLength: 512, noNewline: true },
    script: { type: "string", allowEmpty: false, maxLength: 512, noNewline: true },
    frames: { type: "integer", min: 1, max: cfg.previewMaxFrames },
    candidate: { type: "stringOrInteger" },
  });
  if (a.confirm !== true) {
    return {
      ok: false, tool: "video_preview", readOnly: false, code: "confirmation_required",
      message: "局部试渲会启动本地渲染子进程并在 work/native-preview/run-* 写 PNG；必须显式传 confirm:true",
      hint: "仅在用户同意试渲或明确要求看静帧预览时带 confirm:true 重试",
    };
  }
  const proj = await prepareProject(ctx, exec, cfg, a.project);
  if (!proj.ok) return { ok: false, tool: "video_preview", readOnly: false, ...proj };
  const root = proj.root;
  const design = await resolveProjectFile(root, a.design ?? "work/design.json", "design");
  if (!design.ok) return { ok: false, tool: "video_preview", readOnly: false, ...design };
  const script = await resolveProjectFile(root, a.script ?? "film.json", "script");
  if (!script.ok) return { ok: false, tool: "video_preview", readOnly: false, ...script };
  let payload;
  try { payload = JSON.parse(await readFile(design.full, "utf8")); }
  catch (error) { return { ok: false, tool: "video_preview", readOnly: false, code: "invalid_design_json", message: "design 不是合法 JSON：" + errorText(error) }; }
  let designs;
  if (Array.isArray(payload)) designs = payload;
  else if (payload && typeof payload === "object") {
    if (Array.isArray(payload.designs)) designs = payload.designs;
    else if (Array.isArray(payload.candidates)) designs = payload.candidates;
    else designs = [payload];
  } else designs = [];
  if (designs.length === 0 || !designs.every((d) => d && typeof d === "object" && !Array.isArray(d))) {
    return { ok: false, tool: "video_preview", readOnly: false, code: "invalid_design", message: "design 文件里没有可用的设计对象", design: design.rel };
  }
  let index = 0;
  if (a.candidate !== undefined) {
    if (typeof a.candidate === "number") index = a.candidate - 1;
    else {
      index = designs.findIndex((d) => String(d.id ?? "") === a.candidate);
      if (index < 0) index = designs.findIndex((d) => String(d.id ?? "") === a.candidate.trim());
    }
    if (!Number.isInteger(index) || index < 0 || index >= designs.length) {
      return {
        ok: false, tool: "video_preview", readOnly: false, code: "candidate_not_found", design: design.rel,
        message: "design 文件里找不到 candidate=" + JSON.stringify(a.candidate) + "（共 " + designs.length + " 个设计）",
        availableIds: designs.slice(0, 12).map((d) => String(d.id ?? "")).filter(Boolean),
      };
    }
  }
  const selected = designs[index];
  const selectedId = clip(String(selected.id ?? "cand"), 80);
  const frames = a.frames ?? Math.min(2, cfg.previewMaxFrames);
  const previewScript = join(SKILL_SCRIPTS_DIR, "previewkit.py");
  try { await access(previewScript, fsConstants.R_OK); } catch {
    return { ok: false, tool: "video_preview", readOnly: false, code: "preview_unavailable", message: "找不到 skills/video-studio/scripts/previewkit.py（包不完整？）" };
  }
  const baseDir = join(root, "work", "native-preview");
  try { await mkdir(baseDir, { recursive: true }); } catch (error) {
    return { ok: false, tool: "video_preview", readOnly: false, code: "preview_dir_failed", message: "无法创建预览目录 work/native-preview：" + errorText(error) };
  }
  try {
    const st = await lstat(baseDir);
    if (!st.isDirectory() || st.isSymbolicLink()) {
      return { ok: false, tool: "video_preview", readOnly: false, code: "preview_dir_unsafe", message: "work/native-preview 存在但不是普通目录（疑似符号链接），拒绝写入" };
    }
  } catch (error) {
    return { ok: false, tool: "video_preview", readOnly: false, code: "preview_dir_failed", message: "无法检查预览目录：" + errorText(error) };
  }
  let runDir;
  try { runDir = await mkdtemp(join(baseDir, "run-")); } catch (error) {
    return { ok: false, tool: "video_preview", readOnly: false, code: "preview_dir_failed", message: "无法创建唯一预览运行目录：" + errorText(error) };
  }
  const outdirRel = projectRelative(root, runDir);
  const inputDesign = join(runDir, "input-design.json");
  try { await writeFile(inputDesign, JSON.stringify(selected, null, 1) + "\n", "utf8"); } catch (error) {
    return { ok: false, tool: "video_preview", readOnly: false, code: "preview_input_failed", outdir: outdirRel, message: "无法写入只含单个设计的输入文件：" + errorText(error) };
  }
  const cli = await runCli("previewkit.py", [
    "--design", inputDesign, "--script", script.full, "--outdir", runDir,
    "--n-frames", String(frames), "--json",
  ], { cwd: root, timeoutMs: cfg.previewTimeoutMs, signal: exec?.signal, cfg, deps });
  if (cli.missing) return { ok: false, tool: "video_preview", readOnly: false, code: "preview_unavailable", message: "找不到 previewkit.py" };
  if (cli.runnerError) return { ok: false, tool: "video_preview", readOnly: false, code: "runner_error", message: "执行 runner 抛出异常：" + cli.runnerError };
  const res = cli.res;
  const base = { tool: "video_preview", readOnly: false, outdir: outdirRel, candidate: { id: selectedId, index: index + 1, count: designs.length } };
  const transportFailure = processFailure({ res: { ...res, ok: true } }, cfg.previewTimeoutMs);
  if (transportFailure) {
    return { ok: false, ...base, ...attachPythonHint(transportFailure, cfg), partialDirMayRemain: true };
  }
  const parsed = parseJsonObject(res.stdout);
  if (!parsed) {
    return {
      ok: false, ...base, code: "invalid_preview_output", exitCode: res.exitCode ?? null,
      message: "previewkit.py 的 stdout 不是 JSON 对象（退出码 " + (res.exitCode ?? "null") + "）",
      stderrTail: clip(String(res.stderr ?? "").trim().slice(-800), 800) || undefined,
      partialDirMayRemain: true,
    };
  }
  if (res.exitCode !== 0 || parsed.ok !== true) {
    return {
      ok: false, ...base, code: "preview_failed", exitCode: res.exitCode ?? null,
      message: "previewkit 未能完成试渲：" + clip(String(parsed.error ?? "未知错误"), 800),
      stderrTail: clip(String(res.stderr ?? "").trim().slice(-800), 800) || undefined,
      partialDirMayRemain: true,
    };
  }
  const candidates = Array.isArray(parsed.candidates) ? parsed.candidates : [];
  const row = candidates[0];
  if (candidates.length !== 1 || !row || typeof row !== "object") {
    return { ok: false, ...base, code: "invalid_preview_output", message: "previewkit 返回的候选数与输入（1 个设计）不一致" };
  }
  const verifiedFrames = [];
  let missingFrames = 0;
  if (Array.isArray(row.frames)) {
    for (const framePath of row.frames.slice(0, 64)) {
      if (typeof framePath !== "string") { missingFrames += 1; continue; }
      try {
        const st = await stat(framePath);
        if (st.isFile() && st.size > 0) verifiedFrames.push({ path: projectRelative(root, framePath), bytes: st.size });
        else missingFrames += 1;
      } catch { missingFrames += 1; }
    }
  }
  let sheet;
  if (typeof row.sheet === "string") {
    try {
      const st = await stat(row.sheet);
      if (st.isFile() && st.size > 0) sheet = { path: projectRelative(root, row.sheet), bytes: st.size };
    } catch { /* 下面按缺文件处理 */ }
  }
  if (!sheet || verifiedFrames.length === 0 || missingFrames > 0) {
    return {
      ok: false, ...base, code: "preview_files_missing",
      message: "previewkit 报成功，但核验输出文件失败（sheet " + (sheet ? "存在" : "缺失") + "，可用帧 " + verifiedFrames.length + "，缺失帧 " + missingFrames + "）",
      frames: verifiedFrames, sheet: sheet ?? null, partialDirMayRemain: true,
    };
  }
  const downgradesBound = boundJson(Array.isArray(row.downgrades) ? row.downgrades : [], { maxArray: 12, maxTotalChars: 1800 });
  return compact({
    ok: true, tool: "video_preview", readOnly: false, localPreviewOnly: true,
    project: { root: clip(root, 500), source: proj.source },
    outdir: outdirRel, candidate: { id: selectedId, index: index + 1, count: designs.length },
    frames: verifiedFrames, sheet, framesRequested: frames,
    seconds: typeof row.secs === "number" ? row.secs : undefined,
    wallSeconds: typeof parsed.wall_s === "number" ? parsed.wall_s : undefined,
    downgrades: downgradesBound.value, downgradesTruncated: downgradesBound.truncated || undefined,
    note: "离线合成时间轴的局部静帧与联系表（previewkit.py，无旁白/配乐）；不是正式成片，不替代 QA 或人工评审。",
  });
}

/** 受控改动实验：在 work/experiments/<id>/ 沙盒里 patch + 试渲对照；apply 必须 confirm:true。 */
async function toolExperiment(args, exec, ctx, cfg, deps) {
  const a = checkArgs(args, {
    action: { type: "string", required: true, allowEmpty: false, maxLength: 24, noNewline: true },
    project: { type: "string", allowEmpty: false, maxLength: 1024, noNewline: true },
    id: { type: "string", allowEmpty: false, maxLength: 80, noNewline: true },
    target: { type: "string", enum: ["film.json", "work/design.json"] },
    ops_json: { type: "string", allowEmpty: false, maxLength: 20000, noNewline: false },
    frames: { type: "integer", min: 1, max: 4 },
    confirm: { type: "boolean" },
  });
  if (!["create", "patch", "run", "apply", "discard", "status"].includes(a.action)) {
    throw new TypeError("video_experiment.action 非法：只能是 create/patch/run/apply/discard/status");
  }
  if (a.action === "apply" && a.confirm !== true) {
    return { ok: false, tool: "video_experiment", code: "confirmation_required", action: "apply",
      message: "把候选写回正式文件是不可逆操作（仍会先备份）；必须由用户明确同意后传 confirm:true" };
  }
  if (a.action === "patch") {
    if (!a.ops_json) throw new TypeError("video_experiment patch 需要 ops_json（JSON 数组字符串）");
    let parsed;
    try { parsed = JSON.parse(a.ops_json); } catch (error) { throw new TypeError("ops_json 不是合法 JSON：" + errorText(error)); }
    if (!Array.isArray(parsed)) throw new TypeError("ops_json 必须是 JSON 数组");
  }
  const proj = await prepareProject(ctx, exec, cfg, a.project);
  if (!proj.ok) return { ok: false, tool: "video_experiment", ...proj };
  const root = proj.root;
  const cliArgs = ["--project", root, "--json", a.action];
  if (a.action === "create") cliArgs.push("--target", a.target || "film.json");
  else if (a.action === "patch") cliArgs.push("--id", a.id, "--ops", a.ops_json);
  else if (a.action === "run") cliArgs.push("--id", a.id, "--frames", String(a.frames || 2));
  else if (a.action === "apply") { cliArgs.push("--id", a.id); if (a.confirm === true) cliArgs.push("--confirm"); }
  else if (a.action === "discard") cliArgs.push("--id", a.id);
  else if (a.action === "status" && a.id) cliArgs.push("--id", a.id);
  if (["patch", "run", "apply", "discard"].includes(a.action) && !a.id) throw new TypeError("video_experiment " + a.action + " 需要 id");
  const cli = await runCli("changekit.py", cliArgs, { cwd: root, timeoutMs: Math.max(cfg.previewTimeoutMs, 180000), signal: exec?.signal, cfg, deps });
  if (cli.missing) return { ok: false, tool: "video_experiment", code: "changekit_unavailable", message: "找不到 changekit.py" };
  if (cli.runnerError) return { ok: false, tool: "video_experiment", code: "runner_error", message: "执行 changekit.py 失败：" + cli.runnerError };
  const res = cli.res || {};
  const fail = processFailure({ ...cli, res: { ...res, ok: true } }, Math.max(cfg.previewTimeoutMs, 180000));
  if (fail) return { ok: false, tool: "video_experiment", ...fail, ...attachPythonHint(fail, cfg) };
  const parsed = parseJsonObject(res.stdout);
  if (!parsed) return { ok: false, tool: "video_experiment", code: "invalid_output", message: "changekit.py 的 stdout 不是 JSON 对象", exitCode: res.exitCode ?? null };
  const bound = boundJson(parsed, { maxTotalChars: 16000, maxArray: 40 });
  return compact({ tool: "video_experiment", action: a.action, ...(bound.value && typeof bound.value === "object" ? bound.value : { value: bound.value }), truncated: bound.truncated || undefined, note: "实验只写 work/experiments/<id>/；run 仅 filmcheck/precheck + 离线静帧预览，不是正式 QA。apply 必须用户明确 confirm:true，且候选已通过检查、正式文件未被改动。" });
}


/** 纯工厂：创建 Host 工具定义（不注册、不写盘）。 */
export function createVideoStudioTools(rawOptions, deps = {}) {
  const { options: cfg } = resolveNativeOptions(rawOptions);
  return [
    makeTool(
      "video_status",
      "只读查看当前 video-studio 项目的进度、下一步和关键产物（film.json / work/design.json / 成片 / QC 报告等）。" +
        "通过技能自带 make.py next --json 取得权威状态；不可用时返回 ok:false 和明确的降级/原因，不会猜测。不写盘、不联网。" +
        "project 省略时使用当前会话工作目录；相对 project 相对于会话工作目录解析。",
      {
        type: "object", additionalProperties: false,
        properties: { project: { type: "string", description: "可选的项目目录（相对路径按会话工作目录解析；省略=当前会话目录）" } },
      },
      (args, exec) => toolStatus(args, exec, deps.ctx, cfg, deps),
    ),
    makeTool(
      "video_next",
      "只读回答视频项目现在到哪一步、唯一该执行的下一步命令是什么（来自技能自带 make.py next --json）。" +
        "不执行该命令、不写盘、不联网。拿不到权威下一步时返回 ok:false 和原因，不回退为猜测。",
      {
        type: "object", additionalProperties: false,
        properties: { project: { type: "string", description: "可选的项目目录（相对路径按会话工作目录解析；省略=当前会话目录）" } },
      },
      (args, exec) => toolNext(args, exec, deps.ctx, cfg, deps),
    ),
    makeTool(
      "video_evidence",
      "只读查询 video-studio 的审查证据：默认 view=evidence 调 evidencepack.py query（返回证据切片/门禁/场景索引，只读，不 build）；" +
        "view=review 调 reviewloop.py status（审片闭环状态；ok 仅表示读取成功，通过与否看 state/passed）；view=history 列历史轮次。" +
        "脚本尚未安装时返回 ok:false + 明确诊断（不伪造证据）。scene/at 仅用于 evidence 切片；at 单位为秒。",
      {
        type: "object", additionalProperties: false,
        properties: {
          project: { type: "string", description: "可选的项目目录（省略=当前会话目录）" },
          view: { type: "string", enum: ["evidence", "review", "history"], description: "evidence（默认）/ review / history" },
          scene: { type: "string", description: "仅 view=evidence：只看某个场景 id 的证据切片" },
          at: { type: "number", description: "仅 view=evidence：只看某个时刻（秒，>=0）的证据切片" },
        },
      },
      (args, exec) => toolEvidence(args, exec, deps.ctx, cfg, deps),
    ),
    makeTool(
      "video_preview",
      "局部离线试渲：对项目内一份设计（默认 work/design.json）用 previewkit.py 在新建的 work/native-preview/run-* 目录渲染少量静帧+联系表，" +
        "返回产物路径。必须显式 confirm:true；默认禁止覆盖正式产物，只写新目录；有超时并由调用方取消信号终止子进程。" +
        "这是合成时间轴静帧预览（无旁白/配乐），不是成片，也不替代 QA。",
      {
        type: "object", additionalProperties: false,
        required: ["confirm"],
        properties: {
          confirm: { type: "boolean", description: "必须为 true 才执行试渲（写盘动作的显式确认）" },
          project: { type: "string", description: "可选的项目目录（省略=当前会话目录）" },
          design: { type: "string", description: "项目内相对路径的设计 JSON（默认 work/design.json；可为单设计/数组/{designs}/{candidates}）" },
          script: { type: "string", description: "项目内相对路径的剧本 JSON（默认 film.json）" },
          frames: { type: "integer", description: "静帧数量（1.." + cfg.previewMaxFrames + "，默认 2）" },
          candidate: { oneOf: [{ type: "string" }, { type: "integer" }], description: "多设计时选第几个：1 起始序号或设计 id；省略=第一个" },
        },
      },
      (args, exec) => toolPreview(args, exec, deps.ctx, cfg, deps),
    ),
    makeTool(
      "video_experiment",
      "受控改动实验：create 建沙盒 → patch 用 JSON 指针补丁改副本 → run 试渲前后静帧并跑 filmcheck/precheck → apply（需用户同意并 confirm:true；先备份）或 discard。只支持 film.json 与 work/design.json；不直接改正式文件。",
      {
        type: "object", additionalProperties: false, required: ["action"],
        properties: {
          action: { type: "string", enum: ["create", "patch", "run", "apply", "discard", "status"], description: "实验动作" },
          project: { type: "string", description: "可选的项目目录（省略=当前会话目录）" },
          id: { type: "string", description: "实验 id（create 返回）；patch/run/apply/discard 必填" },
          target: { type: "string", enum: ["film.json", "work/design.json"], description: "create 时的目标文件（默认 film.json）" },
          ops_json: { type: "string", description: "patch 用：JSON 数组 [{op:'set'|'delete', path:'/lines/0/text', value:...}]" },
          frames: { type: "integer", description: "run 的前后预览静帧数（1..4，默认 2；范围由工具校验）" },
          confirm: { type: "boolean", description: "apply 必须由用户同意后传 true；run 会启动本地 Pillow 试渲（耗时数秒）" },
        },
      },
      (args, exec) => toolExperiment(args, exec, deps.ctx, cfg, deps),
    ),
  ];
}

/* ============================== 命令实现 ============================== */

/** 命令文本安全截断。 */
function commandText(text, max = MAX_TEXT_CHARS) {
  return text.length > max ? text.slice(0, max) + "\n…（已截断）" : text;
}

/** 把命令的 rawInput 解析成可选的项目路径（去首尾空白/成对引号）。 */
function parseProjectInput(rawInput) {
  let text = typeof rawInput === "string" ? rawInput.trim() : "";
  if (text.length >= 2 && ((text.startsWith("\"") && text.endsWith("\"")) || (text.startsWith("'") && text.endsWith("'")))) {
    text = text.slice(1, -1).trim();
  }
  if (text === "") return undefined;
  if (text.length > 1024) throw new TypeError("项目目录过长（上限 1024 字符）");
  if (/[\r\n\u0000]/.test(text)) throw new TypeError("项目目录不能包含换行或 NUL");
  return text;
}

/** 状态结果 → 面向用户的中文摘要（有界）；成功/失败由调用方决定 kind。 */
export function formatStatusText(result) {
  const lines = ["video-studio 状态（只读）"];
  if (result.project?.root) lines.push("项目：" + result.project.root);
  if (result.ok) {
    const st = result.state || {};
    lines.push("管道步骤：" + String(st.step ?? "?") + " — " + String(st.why ?? ""));
    lines.push("唯一下一步：" + String(st.command ?? ""));
    if (st.detail) lines.push("说明：" + st.detail);
    const a = result.artifacts || {};
    const mark = (v) => (v ? "✓" : "✗");
    lines.push("产物：film.json " + mark(result.film?.present) + " · design " + mark(a.design) + " · proposal " + mark(a.proposal)
      + " · timeline " + mark(a.timeline) + " · 成片 " + mark(a.outputVideo) + " · QC 报告 " + mark(a.qcReport)
      + " · 证据 " + mark(a.evidence) + " · 评审回执 " + mark(a.reviewReceipt));
    if (result.film?.title) lines.push("标题：" + result.film.title + (typeof result.film.lines === "number" ? "（" + result.film.lines + " 段）" : ""));
  } else {
    lines.push("无法取得权威状态：" + String(result.code ?? "unknown") + " — " + String(result.message ?? ""));
    if (result.hint) lines.push("提示：" + result.hint);
    if (result.artifacts) {
      const a = result.artifacts;
      lines.push("静态事实（只读）：film.json " + (result.film?.present ? "存在" : "不存在") + " · design " + (a.design ? "存在" : "不存在") + " · 成片 " + (a.outputVideo ? "存在" : "不存在"));
    }
  }
  return commandText(lines.join("\n"));
}

/** 下一步结果 → 面向用户的中文摘要（有界）。 */
export function formatNextText(result) {
  const lines = ["video-studio 下一步（只读）"];
  if (result.project?.root) lines.push("项目：" + result.project.root);
  if (result.ok) {
    const st = result.next || result;
    lines.push("步骤：" + String(st.step ?? "?"));
    lines.push("原因：" + String(st.why ?? ""));
    lines.push("命令：" + String(st.command ?? ""));
    if (st.detail) lines.push("说明：" + st.detail);
    lines.push("提示：<SKILL_DIR> 为 video-studio 技能的 resourceBase；命令未被执行。");
  } else {
    lines.push("无法取得下一步：" + String(result.code ?? "unknown") + " — " + String(result.message ?? ""));
    if (result.hint) lines.push("提示：" + result.hint);
  }
  return commandText(lines.join("\n"));
}

/** 纯工厂：创建 /video-status 与 /video-next 两个直接面向用户的命令定义。 */
export function createVideoStudioCommands(rawOptions, deps = {}) {
  const { options: cfg } = resolveNativeOptions(rawOptions);
  const make = (name, description, runner, formatter) => ({
    name, description,
    input: { hint: "[项目目录]（省略=当前会话工作目录）" },
    async handler(invocation) {
      try {
        const invocationSafe = invocation || {};
        if (!invocationSafe.agent) {
          return { kind: "error", text: "video-studio 命令缺少 agent 上下文，无法定位会话项目目录" };
        }
        const explicit = parseProjectInput(invocationSafe.rawInput);
        const exec = { agent: invocationSafe.agent, signal: invocationSafe.signal };
        const args = explicit === undefined ? {} : { project: explicit };
        const result = await runner(args, exec, cfg, deps);
        return { kind: result.ok === true ? "success" : "error", text: formatter(result) };
      } catch (error) {
        return { kind: "error", text: commandText("video-studio 命令失败：" + errorText(error)) };
      }
    },
  });
  return [
    make("video-status", "只读查看 video-studio 项目进度与下一步（结果不进模型上下文）",
      async (args, exec, options, d) => {
        // 命令侧没有 tools 注入上下文：用主动捕获的 ctx 在下面 make() 调用处替换。
        return toolStatus(args, exec, commandCtx(d), options, d);
      }, formatStatusText),
    make("video-next", "只读查看 video-studio 唯一下一步命令（结果不进模型上下文）",
      async (args, exec, options, d) => toolNext(args, exec, commandCtx(d), options, d), formatNextText),
  ];
}

/** 占位：createVideoStudioCommands 的纯工厂版本默认不绑定 ctx；setCommandContext 由注册器注入。 */
function commandCtx(deps) { return deps && deps.ctx ? deps.ctx : undefined; }

/* ============================== 注册与生命周期 ============================== */

function pushWarning(state, message) {
  const text = "[video-studio:native] " + message;
  if (!state.warnings.includes(text)) state.warnings.push(text);
}

/** 把一组工具/命令注册到当前 ctx 已提供的服务上；返回幂等的清理函数。 */
function installOn(ctx, kind, options, deps, state) {
  const serviceName = kind;
  const service = getService(ctx, serviceName);
  if (!service || typeof service.register !== "function") {
    pushWarning(state, "宿主没有可用的 ctx." + serviceName + " 服务，跳过其原生注册");
    return () => {};
  }
  const childDeps = { ...deps, ctx };
  const defs = kind === "tools" ? createVideoStudioTools(options, childDeps) : createVideoStudioCommands(options, childDeps);
  const offs = [];
  const names = [];
  const bucket = kind === "tools" ? state.tools : state.commands;
  for (const def of defs) {
    try {
      const off = service.register(def);
      names.push(def.name);
      bucket.add(def.name);
      if (typeof off === "function") offs.push(off);
      else if (off && typeof off.dispose === "function") offs.push(() => off.dispose());
    } catch (error) {
      pushWarning(state, "注册 " + kind + "." + def.name + " 失败：" + errorText(error));
    }
  }
  let cleaned = false;
  return () => {
    if (cleaned) return;
    cleaned = true;
    for (const off of offs.reverse()) {
      try {
        const ret = off();
        if (ret && typeof ret.then === "function") ret.catch(() => {});
      } catch (error) {
        pushWarning(state, "清理 " + kind + " 注册失败：" + errorText(error));
      }
    }
    for (const name of names) bucket.delete(name);
  };
}

function buildHandle(options, state, disposeImpl) {
  let disposed = false;
  const status = () => {
    if (!options.enabled) return "disabled";
    if (disposed) return "disposed";
    if (state.tools.size > 0 || state.commands.size > 0) return "registered";
    if (state.waiting) return "waiting";
    return "unavailable";
  };
  return {
    name: "video-studio-native",
    get status() { return status(); },
    get tools() { return [...state.tools]; },
    get commands() { return [...state.commands]; },
    get warnings() { return state.warnings; },
    getState() {
      return { status: status(), tools: [...state.tools], commands: [...state.commands], warnings: [...state.warnings] };
    },
    async dispose() {
      if (disposed) return;
      disposed = true;
      await disposeImpl();
      state.tools.clear();
      state.commands.clear();
    },
  };
}

/**
 * 推荐入口：可选接入 Host 的 tools/commands 服务。同步返回 handle，永不抛错。
 * 有 ctx.inject 时按服务分别延迟等待（服务缺失/晚到不会阻塞技能 provider）；
 * 没有 ctx.inject 的桩/旧宿主退化为「仅注册当前已存在的服务」。
 */
export function applyNative(ctx, rawConfig, deps = {}) {
  const { options, warnings } = resolveNativeOptions(rawConfig);
  const state = { tools: new Set(), commands: new Set(), warnings: [...warnings], waiting: false };
  const fibers = [];
  const fallbackOffs = [];
  let effectDisposer = null;
  let disposed = false;
  const disposeImpl = async () => {
    if (disposed) return;
    disposed = true;
    for (const item of [...fallbackOffs].reverse()) {
      try { const ret = item(); if (ret && typeof ret.then === "function") await ret; } catch (error) { pushWarning(state, "清理注册失败：" + errorText(error)); }
    }
    fallbackOffs.length = 0;
    for (const fiber of fibers.reverse()) {
      try {
        if (typeof fiber.dispose === "function") { const ret = fiber.dispose(); if (ret && typeof ret.then === "function") await ret; }
      } catch (error) { pushWarning(state, "释放注入 fiber 失败：" + errorText(error)); }
    }
    fibers.length = 0;
    state.tools.clear();
    state.commands.clear();
  };
  const handle = buildHandle(options, state, disposeImpl);
  if (!options.enabled) return handle;
  if (ctx === null || (typeof ctx !== "object" && typeof ctx !== "function")) {
    pushWarning(state, "没有可用的 Cordis ctx，跳过原生入口");
    return handle;
  }
  const canInject = typeof ctx.inject === "function" && typeof ctx.effect === "function";
  if (canInject) {
    state.waiting = true;
    for (const kind of ["tools", "commands"]) {
      try {
        const fiber = ctx.inject([kind], (childCtx) => {
          if (childCtx && typeof childCtx.effect === "function") {
            childCtx.effect(() => {
              const off = installOn(childCtx, kind, options, deps, state);
              return () => off();
            }, "video-studio native " + kind);
          } else {
            const off = installOn(childCtx, kind, options, deps, state);
            fallbackOffs.push(off);
          }
        });
        if (fiber && typeof fiber.then === "function") {
          // 注入 fiber 以插件方式运行；加载失败只告警，不抛给技能入口。
          Promise.resolve(fiber).catch((error) => pushWarning(state, "等待 " + kind + " 服务失败：" + errorText(error)));
        }
        fibers.push(fiber);
      } catch (error) {
        pushWarning(state, "ctx.inject([\"" + kind + "\"]) 失败：" + errorText(error));
      }
    }
  } else {
    const off = installOn(ctx, "tools", options, deps, state);
    fallbackOffs.push(off);
    const off2 = installOn(ctx, "commands", options, deps, state);
    fallbackOffs.push(off2);
  }
  if (typeof ctx.effect === "function") {
    try {
      effectDisposer = ctx.effect(() => () => { handle.dispose(); }, "video-studio native entry");
    } catch (error) {
      pushWarning(state, "注册插件卸载清理失败：" + errorText(error));
    }
  }
  return handle;
}

/**
 * 立即注册入口：只使用调用当下已经可用的服务（不做等待/注入）。
 * 适用于已注入 tools/commands 的上下文，或自测的桩上下文。返回带 dispose 的 handle。
 */
export function registerVideoStudioHost(ctx, rawConfig, deps = {}) {
  const { options, warnings } = resolveNativeOptions(rawConfig);
  const state = { tools: new Set(), commands: new Set(), warnings: [...warnings], waiting: false };
  const offs = [];
  let disposed = false;
  const disposeImpl = async () => {
    if (disposed) return;
    disposed = true;
    for (const off of [...offs].reverse()) {
      try { const ret = off(); if (ret && typeof ret.then === "function") await ret; } catch (error) { pushWarning(state, "清理注册失败：" + errorText(error)); }
    }
    offs.length = 0;
    state.tools.clear();
    state.commands.clear();
  };
  const handle = buildHandle(options, state, disposeImpl);
  if (!options.enabled) return handle;
  if (ctx === null || (typeof ctx !== "object" && typeof ctx !== "function")) {
    pushWarning(state, "没有可用的 ctx，跳过原生入口");
    return handle;
  }
  offs.push(installOn(ctx, "tools", options, deps, state));
  offs.push(installOn(ctx, "commands", options, deps, state));
  return handle;
}
