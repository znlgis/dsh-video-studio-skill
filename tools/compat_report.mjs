/**
 * compat_report.mjs — 生成 docs/compatibility.md（`npm run compat:report`）。
 *
 * 契约（plugin-analysis/改造契约 §3–§4）：
 *   - 内容必须来自**真实执行**：跑 tools/plugin_entry_check.mjs、tools/host_contract_check.mjs
 *     与 tools/ci_check.py，记录退出码与耗时，不手写"已验证"；
 *   - 缺 DSH 运行时/缺 node/python 导致跑不了时，必须写 `not-run` 与原因，**不得伪造 pass**；
 *   - package.json 的 dsh.compatibility.verified[].evidence 必须是真实存在的脚本路径。
 *
 * 与 ci_check 的分工：ci_check 是"仓库体检"（静态完整性），本脚本是"把兼容性结论
 * 落成一份可复跑的文档"。两者都真跑，报告里的每个数字都来自这一轮的退出码。
 *
 * 用法：npm run compat:report
 * 退出码：0 = 报告已生成且没有执行失败；1 = 有执行失败（报告仍会写出来，便于看原因）。
 * 注意：`not-run`（缺工具/依赖）默认不算失败（与 ci_check 的 SKIP 口径一致），
 * 但会在报告里单列——"没查"和"查了没事"不许混。
 */
import { spawnSync } from "node:child_process";
import { access, mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { diagnose } from "../index.js";

/** 包根（本文件在 tools/ 下）。 */
const ROOT = fileURLToPath(new URL("../", import.meta.url));
/** 报告输出路径。 */
const OUT = join(ROOT, "docs", "compatibility.md");
/** 未执行的退出码（与 tools/host_contract_check.mjs 同口径：3 = 没条件真跑）。 */
const EXIT_NOT_RUN = 3;

/**
 * 跑一条命令并记录退出码 / 耗时 / 输出尾行。
 *
 * @param {string} command - 可执行文件。
 * @param {string[]} args - 参数。
 * @param {number} timeoutMs - 超时（毫秒）。
 * @returns {{ok: boolean, notRun: boolean, reason: string, exitCode: number|null, seconds: number, tail: string}} 执行结果。
 */
function runCheck(command, args, timeoutMs) {
  const started = Date.now();
  // 不用 shell:true：带 args 数组时 Node 只会把参数拼成一行字符串，路径里有空格/引号就坏，
  // 而且会触发 DEP0190（"args 不被转义"）。Windows 上 python 是 python.exe，
  // CreateProcess 能按 PATH 直接找到，不需要 shell。
  let result;
  try {
    result = spawnSync(command, args, { cwd: ROOT, encoding: "utf8", timeout: timeoutMs });
  } catch (error) {
    return { ok: false, notRun: true, reason: "无法启动 " + command + "：" + (error && error.message ? error.message : String(error)), exitCode: null, seconds: 0, tail: "" };
  }
  const seconds = (Date.now() - started) / 1000;
  const text = ((result.stdout ?? "") + (result.stderr ?? "")).trim();
  const lines = text.split(/\r?\n/).filter((line) => line.trim() !== "");
  const tail = lines.length > 0 ? lines[lines.length - 1].trim() : "";
  if (result.error) {
    const notRun = result.error.code === "ENOENT";
    return { ok: false, notRun, reason: notRun ? "找不到 " + command + "（这台机器没装）" : "执行失败：" + result.error.message, exitCode: null, seconds, tail };
  }
  // 退出码 3 = 「这台机器没条件真跑」（tools/host_contract_check.mjs 的口径：没设
  // DSH_INSTALL_DIR / 读不到宿主的模块）。它必须记成 not-run 而不是 fail，也不能是 pass——
  // "没查"和"查了没事"混在一起，这份报告就不再是证据了。
  if (result.status === EXIT_NOT_RUN) {
    return { ok: false, notRun: true, reason: "这台机器没有可用的 DSH 运行时（" + tail + "）", exitCode: EXIT_NOT_RUN, seconds, tail };
  }
  return { ok: result.status === 0, notRun: false, reason: result.status === 0 ? "" : "退出码 " + result.status, exitCode: result.status, seconds, tail };
}

/**
 * 从 ci_check 的汇总行解析检查项总数。
 *
 * ci_check 最后一行固定是「PASS n / FAIL n / SKIP n」，总数 = 三者之和。
 * 这里不再手写 18：ci_check 的检查表加一项时，生成物里的「仓库体检 18 项」曾经照旧写着 18
 * ——生成器把过期数字固化进了对外文档。解析不到就返回 null，报告里不写数字（不写错的）。
 *
 * @param {string} tail - 命令输出的最后一行。
 * @returns {number|null} 总项数。
 */
function parseCiTotal(tail) {
  const m = /PASS\s+(\d+)\s*\/\s*FAIL\s+(\d+)\s*\/\s*SKIP\s+(\d+)/.exec(String(tail ?? ""));
  if (!m) return null;
  return Number(m[1]) + Number(m[2]) + Number(m[3]);
}

/**
 * 依次探测候选 python 命令，返回第一个能启动的。
 *
 * 去掉 shell 之后，命令名必须是能直接启动的可执行文件；有些机器只有 python3，
 * 或 PYTHON 指向一个装了但跑不起来的路径。全失败返回 null（报告写 not-run，不猜）。
 *
 * @param {string[]} candidates - 候选命令名。
 * @returns {string|null} 可用命令名。
 */
function resolvePython(candidates) {
  for (const name of candidates) {
    if (!name || typeof name !== "string") continue;
    const probe = spawnSync(name, ["-c", "print(1)"], { encoding: "utf8", timeout: 15000 });
    if (!probe.error && probe.status === 0) return name;
  }
  return null;
}
/**
 * 校验 dsh.compatibility 声明：证据脚本必须真实存在，字段不许缺。
 *
 * @param {object} pkg - package.json 解析结果。
 * @returns {Promise<{rows: object[], assumed: object[], problems: string[]}>} 声明行与问题清单。
 */
async function checkDeclarations(pkg) {
  const compat = (pkg.dsh && pkg.dsh.compatibility) || {};
  const verified = Array.isArray(compat.verified) ? compat.verified : [];
  const assumed = Array.isArray(compat.assumed) ? compat.assumed : [];
  const rows = [];
  const problems = [];
  if (verified.length === 0) problems.push("dsh.compatibility.verified 为空（至少要有一条实测证据）");
  for (const item of verified) {
    const evidence = typeof item.evidence === "string" ? item.evidence : "";
    let exists = false;
    if (evidence !== "") {
      try {
        await access(join(ROOT, evidence));
        exists = true;
      } catch {
        exists = false;
      }
    }
    if (evidence === "") problems.push("verified 条目缺 evidence");
    else if (!exists) problems.push("verified 条目的 evidence 不存在：" + evidence);
    rows.push({ version: item.version ?? "?", date: item.date ?? "?", result: item.result ?? "?", evidence, exists });
  }
  for (const item of assumed) {
    if (typeof item.range !== "string" || item.range === "") problems.push("assumed 条目缺 range");
    if (typeof item.reason !== "string" || item.reason === "") problems.push("assumed 条目缺 reason");
  }
  return { rows, assumed: assumed.map((item) => ({ range: item.range ?? "?", reason: item.reason ?? "?" })), problems };
}
/**
 * 渲染 Markdown 报告。
 *
 * @param {object} data - 汇总数据。
 * @returns {string} Markdown 文本。
 */
function render(data) {
  const lines = [];
  lines.push("# 兼容性报告（DSH）");
  lines.push("");
  lines.push("> 本文件由 `npm run compat:report`（`tools/compat_report.mjs`）**生成**，不是手写。");
  // 为什么不再拼「（<timezone>）」：generatedAt 已经自带时区标签（"… UTC"），
  // 外层再套一个 timezone 就成了「2026-12-04 12:07:30 UTC（UTC+08:00）」——
  // 同一行写着两个互相矛盾的时区，读者无法判断到底是 UTC 还是本地时间。
  // 时区标签只由 generatedAt 一处给出（见 main() 里的 stamp()）。
  lines.push("> 生成时间：" + data.generatedAt);
  lines.push("> 生成器版本：" + data.pkgName + " " + data.pkgVersion);
  lines.push("> 宿主版本提示：" + String(data.hostVersionHint) + "（diagnose().hostVersionHint；只认 DSH_VERSION 与 DSH_INSTALL_DIR/package.json，探不到就是 null）");
  lines.push("");
  lines.push("判据与证据分离：package.json 的 engines.dsh 是 npm 侧判据，dsh.compatibility 是证据侧；两者不合并。");
  lines.push("");
  lines.push("## 1 声明：dsh.compatibility");
  lines.push("");
  lines.push("### verified（实测通过，evidence 是真实存在的校验脚本）");
  lines.push("");
  lines.push("| DSH 版本 | 日期 | 结果 | evidence | evidence 是否存在 |");
  lines.push("|---|---|---|---|---|");
  if (data.verified.length === 0) {
    lines.push("| — | — | — | — | 无声明 |");
  } else {
    for (const row of data.verified) {
      lines.push("| " + row.version + " | " + row.date + " | " + row.result + " | " + row.evidence + " | " + (row.exists ? "是" : "**否**") + " |");
    }
  }
  lines.push("");
  lines.push("### assumed（engines.dsh 声明范围内、未逐一实测的版本）");
  lines.push("");
  lines.push("| 范围 | 原因 |");
  lines.push("|---|---|");
  if (data.assumed.length === 0) {
    lines.push("| — | 无 |");
  } else {
    for (const row of data.assumed) lines.push("| " + row.range + " | " + row.reason + " |");
  }
  lines.push("");
  lines.push("## 2 本轮真实执行");
  lines.push("");
  lines.push("| 检查 | 命令 | 退出码 | 耗时 | 结果 | 输出尾行 |");
  lines.push("|---|---|---|---|---|---|");
  for (const check of data.checks) {
    const result = check.notRun ? "**not-run**" : (check.ok ? "pass" : "**fail**");
    const tail = check.tail === "" ? "" : "`" + check.tail.replace(/[|]/g, "\\|").slice(0, 160) + "`";
    lines.push("| " + check.name + " | " + check.command + " | " + (check.notRun ? "—" : String(check.exitCode)) + " | "
      + check.seconds.toFixed(2) + " s | " + result + " | " + tail + " |");
  }
  lines.push("");
  lines.push("`not-run` = 这台机器跑不了（缺 node / python / DSH 运行时），**不等于通过**；`fail` 才是结论不成立。");
  if (data.notRunNotes.length > 0) {
    lines.push("");
    lines.push("未执行/声明问题：");
    for (const note of data.notRunNotes) lines.push("- " + note);
  }
  lines.push("");
  lines.push("## 3 怎么复跑");
  lines.push("");
  lines.push("```bash");
  lines.push("npm run compat:report                # 重新生成本文件（覆盖）");
  lines.push("node tools/plugin_entry_check.mjs    # 只跑入口/配置面/诊断冒烟");
  lines.push("node tools/host_contract_check.mjs   # 真实宿主：兼容判据 + 真 SkillRegistry 上的 list/get");
  lines.push("node tools/native_entry_host_check.mjs # 真实宿主：原生工具/命令注册与流水线（没装 DSH 退 3）");
  // 项数从本轮真实输出里取（解析不到就不写数字）：写死 18 会在检查表增长时变谎话。
  lines.push("python tools/ci_check.py -v          # "
    + (data.ciTotal === null || data.ciTotal === undefined
      ? "仓库体检" : "仓库体检 " + data.ciTotal + " 项"));
  lines.push("npm run diagnose                     # 一行诊断（JSON；healthy=false 退 1）");
  lines.push("```");
  lines.push("");
  return lines.join("\n");
}
/**
 * 入口：校验声明 -> 真跑两项检查 -> 写 docs/compatibility.md。
 *
 * @returns {Promise<number>} 进程退出码。
 */
async function main() {
  const pkg = JSON.parse(await readFile(join(ROOT, "package.json"), "utf8"));
  const decl = await checkDeclarations(pkg);
  const checks = [];

  const entry = runCheck(process.execPath, [join(ROOT, "tools", "plugin_entry_check.mjs")], 180000);
  checks.push({ name: "插件入口 / 配置面 / 诊断冒烟", command: "node tools/plugin_entry_check.mjs", ...entry });

  // 真实宿主契约：用**正在运行的** DSH 自己的兼容性判定（dsh-app-boot 的
  // evaluatePluginCompatibility）与真 SkillRegistry 验候选/定义契约。没装 DSH 的机器上
  // 这里会是 not-run（退出码 3），报告里单列——绝不折算成 pass。
  const host = runCheck(process.execPath, [join(ROOT, "tools", "host_contract_check.mjs")], 180000);
  checks.push({ name: "真实宿主契约（兼容判据 + SkillRegistry）", command: "node tools/host_contract_check.mjs", ...host });

  // 原生入口（5 工具 / 2 命令）另在真 Cordis / ToolRuntime / CommandRuntime 上验；没装 DSH 时同样退 3 记 not-run。
  const nativeHost = runCheck(process.execPath, [join(ROOT, "tools", "native_entry_host_check.mjs")], 180000);
  checks.push({ name: "真实宿主原生入口（tools/commands 流水线）", command: "node tools/native_entry_host_check.mjs", ...nativeHost });

  const python = resolvePython([
    process.env.PYTHON,
    process.platform === "win32" ? "python" : "python3",
    "python",
  ]);
  const repo = python === null
    ? { ok: false, notRun: true, reason: "找不到可用的 python（试过 PYTHON / python3 / python）", exitCode: null, seconds: 0, tail: "" }
    : runCheck(python, [join(ROOT, "tools", "ci_check.py")], 600000);
  const ciTotal = parseCiTotal(repo.tail);
  checks.push({
    name: ciTotal === null ? "仓库体检" : "仓库体检（" + ciTotal + " 项）",
    command: (python ?? "python") + " tools/ci_check.py",
    ...repo,
  });

  const diag = await diagnose().catch(() => null);
  const notRunNotes = checks.filter((check) => check.notRun).map((check) => check.name + "：" + check.reason);
  notRunNotes.push(...decl.problems.map((problem) => "声明校验：" + problem));

  const now = new Date();
  const offsetMinutes = -now.getTimezoneOffset();
  const sign = offsetMinutes >= 0 ? "+" : "-";
  const abs = Math.abs(offsetMinutes);
  const pad = (value) => String(value).padStart(2, "0");
  // 时间戳的时区标签只保留一个，且必须是**真实偏移**：
  // ① 旧实现 generatedAt 用 toISOString() 强制写出 " UTC"，而报告另一处又拼 timezone
  //    （"UTC+08:00"），生成物里就会出现「12:07:30 UTC（UTC+08:00）」这种自相矛盾的行；
  // ② 更不能只留 " UTC" 而时间是本地钟：中国机器上 20:07 会被标成 UTC，直接错 8 小时。
  // 这里统一成本地时间 + 明确偏移（"2026-12-04 20:07:30 UTC+08:00"）：读者一眼能换算，
  // 偏移为 0 时退化成 "UTC"（不写 "UTC+00:00" 这种绕口写法）。
  const timezone = offsetMinutes === 0
    ? "UTC"
    : "UTC" + sign + pad(Math.floor(abs / 60)) + ":" + pad(abs % 60);
  const stamp = (value) => {
    const date = [value.getFullYear(), value.getMonth() + 1, value.getDate()]
      .map((n) => String(n).padStart(2, "0")).join("-");
    const clock = [value.getHours(), value.getMinutes(), value.getSeconds()]
      .map((n) => String(n).padStart(2, "0")).join(":");
    return date + " " + clock + " " + timezone;
  };
  const markdown = render({
    generatedAt: stamp(now),
    pkgName: pkg.name ?? "?",
    pkgVersion: pkg.version ?? "?",
    hostVersionHint: diag ? diag.hostVersionHint : null,
    verified: decl.rows,
    assumed: decl.assumed,
    checks,
    notRunNotes,
    ciTotal,
  });
  await mkdir(dirname(OUT), { recursive: true });
  await writeFile(OUT, markdown, "utf8");
  const failed = checks.filter((check) => !check.ok && !check.notRun);
  const summary = checks.map((check) => check.name + "=" + (check.notRun ? "not-run" : (check.ok ? "pass" : "fail"))).join(" / ");
  console.log("生成 " + OUT + "：" + summary);
  if (decl.problems.length > 0) {
    console.error("声明问题：" + decl.problems.join("；"));
    return 1;
  }
  return failed.length > 0 ? 1 : 0;
}

main().then((code) => {
  process.exitCode = code;
}).catch((error) => {
  console.error("FAIL 兼容性报告：" + (error && error.message ? error.message : String(error)));
  process.exitCode = 1;
});
