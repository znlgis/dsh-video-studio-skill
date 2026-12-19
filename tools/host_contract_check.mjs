/**
 * host_contract_check.mjs — 在**真实 DSH 宿主**上验插件契约（不是桩）。
 *
 * 为什么需要：tools/plugin_entry_check.mjs 用的是自造的最小 ctx 桩（自己实现
 * registerProvider），它能证明"入口跑得通"，但证明不了"宿主的校验器接受这些返回值"。
 * 宿主侧有两处会**静默**把插件拒掉，桩都测不出来：
 *   1) dsh-app-boot 的 evaluatePluginCompatibility()——拿 engines.dsh 判插件能不能装。
 *      判负时插件被整行禁用（incompatible-version），界面只显示"已安装但未启用"；
 *   2) ctx.skills 注册表对候选做硬校验（name 语法、description 非空、invocation 必须是
 *      { modelInvocable, userInvocable } 布尔对象、rank 有限、provider 必须等于注册名），
 *      对 get() 的返回再做一次（validateDefinition）。一处不符就 SKILL_INVALID_DEFINITION，
 *      技能列表整体消失，而插件行、node --check、selfcheck 全绿。
 *
 * 做法：从**正在运行的**那份安装（DSH_INSTALL_DIR）里 import 真实的
 * dsh-app-boot / dsh-skill / cordis，然后
 *   1) 用宿主自己的 evaluatePluginCompatibility 判本包 package.json 是否兼容这一台的版本；
 *   2) new 一个真 Context、挂上真 SkillRegistry，调本包 apply()，再走真注册表的
 *      list() / get()，断言 video-studio 真的能被列出、正文与磁盘 SKILL.md 逐字节一致。
 * 两者都不自己实现判据——判据只允许有一份，就是宿主里那份。
 *
 * 退出码（三档，与 ci_check 的 PASS/FAIL/SKIP 同口径）：
 *   0 = 真跑了且通过；
 *   1 = 真跑了但契约不成立（消息里写明哪一条）；
 *   3 = **没跑**（没设 DSH_INSTALL_DIR / 这台机器装的是纯 JS 的 DSH 但读不到 asar /
 *       宿主包里没有对应模块）——未执行，**不等于通过**。
 *
 * 用法（DSH 装在 app.asar 里时，普通 node 读不了 asar，脚本会自己换成
 * DSH_NODE_EXECUTABLE + ELECTRON_RUN_AS_NODE 重跑一遍；这一步不需要手工做）：
 *   node tools/host_contract_check.mjs
 *   DSH_INSTALL_DIR=<...>/app.asar/dsh/node_modules/@deepseek-ai/dsh node tools/host_contract_check.mjs
 */
import { spawnSync } from "node:child_process";
import { readFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

/** 包根（本文件在 tools/ 下）。 */
const ROOT = fileURLToPath(new URL("../", import.meta.url));
/** 预期技能名。 */
const SKILL_NAME = "video-studio";
/** 重跑标记：防止"换成 Electron 运行时"那一步无限递归。 */
const REEXEC_FLAG = "DSH_HOST_CONTRACT_REEXEC";
/** 未执行的退出码（chmod 之外还有语义：compat_report 据此写 not-run）。 */
const EXIT_NOT_RUN = 3;

/** 环境缺东西（缺宿主 / 缺模块）：与"契约不成立"是两回事，按未执行处理。 */
class MissingRuntime extends Error {}

/**
 * 断言，失败时抛错（由 main 统一打印成一行）。
 *
 * @param {boolean} condition - 必须为真的条件。
 * @param {string} message - 不成立时的说明。
 */
function check(condition, message) {
  if (!condition) throw new Error(message);
}

/**
 * 打印"未执行"并给出退出码。
 *
 * 文案里必须同时出现「未执行」与「不等于通过」：这是本仓库三档口径的硬要求，
 * 缺了任何一个词，读者就会把 SKIP 当成 pass。
 *
 * @param {string} reason - 为什么没跑。
 * @returns {number} 退出码（3）。
 */
function notRun(reason) {
  console.log("SKIP 宿主契约：" + reason + "（未执行，不等于通过）");
  return EXIT_NOT_RUN;
}

/**
 * 换成能读 asar 的运行时重跑本脚本。
 *
 * @param {string} executable - DSH 的 Electron 可执行文件。
 * @returns {number} 子进程退出码（拿不到就按未执行处理）。
 */
function reexec(executable) {
  const child = spawnSync(executable, [fileURLToPath(import.meta.url)], {
    stdio: "inherit",
    env: { ...process.env, ELECTRON_RUN_AS_NODE: "1", [REEXEC_FLAG]: "1" },
  });
  if (child.error) {
    return notRun("换用 " + executable + " 重跑失败：" + child.error.message);
  }
  return typeof child.status === "number" ? child.status : 1;
}

/**
 * 从一个绝对路径 import 宿主模块。
 *
 * 不用 require.resolve：DSH 的安装目录不在本包的 node_modules 链上，
 * 按安装目录拼绝对路径才是"这一台正在跑的版本"。
 *
 * @param {string} file - 模块文件绝对路径。
 * @param {string} label - 报错里用的名字。
 * @returns {Promise<object>} 模块命名空间。
 */
async function loadHostModule(file, label) {
  try {
    return await import(pathToFileURL(file).href);
  } catch (error) {
    const code = error && error.code ? error.code : "";
    throw new MissingRuntime("这台机器上拿不到宿主的 " + label + "（" + file + "）："
      + (code || (error && error.message ? error.message : String(error))));
  }
}

/**
 * 轮询等待一个值出现（Cordis 的 plugin() 是异步生效的）。
 *
 * 不用固定 sleep：慢机器上 50ms 不够、快机器上白等，
 * 超时后返回 undefined 由调用方断言成"真跑了但不成立"。
 *
 * @param {() => unknown} read - 取值函数。
 * @param {number} timeoutMs - 超时毫秒。
 * @returns {Promise<unknown>} 取到的值或 undefined。
 */
async function waitFor(read, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const value = read();
    if (value !== undefined && value !== null) return value;
    await new Promise((done) => setTimeout(done, 10));
  }
  return undefined;
}

/**
 * 从 SKILL.md 全文里切出正文（frontmatter 之后的部分）。
 *
 * 口径与 tools/plugin_entry_check.mjs 完全一致：两边必须切出同一串，
 * 否则"正文逐字节一致"的断言会因为切法不同而假红/假绿。
 *
 * @param {string} raw - SKILL.md 全文。
 * @returns {string} 正文。
 */
function bodyOf(raw) {
  const start = raw.indexOf("\n---", raw.indexOf("\n"));
  return start >= 0 ? raw.slice(start + 4).replace(/^\r?\n/, "").trim() : "";
}

/**
 * 主流程：定位宿主 -> 兼容判据 -> 真注册表上的 list/get。
 *
 * @returns {Promise<number>} 进程退出码。
 */
async function main() {
  const installDir = String(process.env.DSH_INSTALL_DIR ?? "").trim();
  if (installDir === "") {
    return notRun("没有 DSH_INSTALL_DIR：本脚本只验\"正在运行的 DSH\"，不去猜别的安装");
  }
  // DSH 装在 app.asar 里时，普通 Node 连 package.json 都读不到（不是 ENOENT 就是
  // 一个空目录）：必须在动任何文件之前换成 Electron 运行时。
  if (installDir.includes(".asar") && process.env[REEXEC_FLAG] !== "1") {
    const executable = String(process.env.DSH_NODE_EXECUTABLE ?? "").trim();
    if (executable === "") {
      return notRun("DSH 装在 app.asar 里，而当前 Node 读不了 asar，也没有 DSH_NODE_EXECUTABLE 可换");
    }
    return reexec(executable);
  }

  const cliManifest = JSON.parse(await readFile(join(installDir, "package.json"), "utf8"));
  check(cliManifest.name === "@deepseek-ai/dsh",
    "DSH_INSTALL_DIR 指向的不是 @deepseek-ai/dsh（package.json name=" + JSON.stringify(cliManifest.name) + "）");

  // 宿主包与 dsh 同级（<...>/node_modules/@deepseek-ai/）。
  const scopeDir = resolve(installDir, "..");
  const boot = await loadHostModule(join(scopeDir, "dsh-app-boot", "lib", "index.js"), "dsh-app-boot");
  const registryModule = await loadHostModule(join(scopeDir, "dsh-skill", "lib", "index.js"), "dsh-skill");
  const cordis = await loadHostModule(join(scopeDir, "cordis", "lib", "index.js"), "cordis");

  const runtimeVersion = boot.getDshRuntimeVersion();
  const pluginManifest = JSON.parse(await readFile(join(ROOT, "package.json"), "utf8"));
  check(typeof pluginManifest.version === "string" && pluginManifest.version !== "",
    "package.json 没有 version：兼容性判定与报告都依赖它");
  check(cliManifest.version === runtimeVersion,
    "两处宿主版本不一致：@" + "deepseek-ai/dsh=" + cliManifest.version
      + "，dsh-app-boot=" + runtimeVersion + "（判定以 app-boot 为准，但先查清哪份在跑）");

  // ① 宿主自己的兼容性判据：这一条过不了，插件会被整行禁用，技能永远不会出现。
  const issue = boot.evaluatePluginCompatibility(pluginManifest, {}, runtimeVersion);
  check(issue === undefined,
    "宿主 " + runtimeVersion + " 拒绝本包（engines.dsh=" + JSON.stringify(pluginManifest.engines?.dsh)
      + "）：" + JSON.stringify(issue));

  // ② 真注册表：new 真 Context、挂真 SkillRegistry、调真 apply()，再走真 list()/get()。
  const ctx = new cordis.Context();
  ctx.plugin(registryModule.SkillRegistry);
  const skills = await waitFor(() => ctx.skills, 5000);
  check(skills !== undefined, "宿主的 SkillRegistry 没有挂到 ctx.skills（dsh-skill 与 cordis 版本对不上？）");
  const plugin = await import(pathToFileURL(join(ROOT, "index.js")).href);
  plugin.apply(ctx);

  const listed = await skills.list({ cwd: ROOT });
  const candidate = (listed || []).find((item) => item && item.name === SKILL_NAME);
  check(Boolean(candidate), "宿主 list() 里没有 " + SKILL_NAME
    + "（实际：" + (listed || []).map((item) => item && item.name).join(" / ") + "）");
  check(candidate.provider === plugin.name,
    "候选 provider 必须是 " + plugin.name + "（收到 " + candidate.provider + "）");
  check(candidate.invocation && candidate.invocation.modelInvocable === true
    && candidate.invocation.userInvocable === true,
    "宿主里的 invocation 必须是 { modelInvocable: true, userInvocable: true }（收到 "
      + JSON.stringify(candidate.invocation) + "）");
  check(candidate.resourceBase && candidate.resourceBase.kind === "directory",
    "候选必须带 directory 型 resourceBase（收到 " + JSON.stringify(candidate.resourceBase) + "）");

  const definition = await skills.get(SKILL_NAME, { cwd: ROOT });
  check(definition !== undefined, "宿主 get() 对 " + SKILL_NAME + " 返回 undefined");
  const expectedBody = bodyOf(await readFile(join(ROOT, "skills", SKILL_NAME, "SKILL.md"), "utf8"));
  check(expectedBody.length > 0, "磁盘上的 SKILL.md 切不出正文（frontmatter 之后是空的）");
  check(definition.content === expectedBody,
    "宿主 get() 的正文与磁盘 SKILL.md 不一致（" + definition.content.length
      + " 字 vs 期望 " + expectedBody.length + " 字）");

  // ②b 带 config 的真实宿主路径：只验证默认配置会漏掉配置注入/能力声明的回归。
  // 用自造的配置 id，不依赖任何具体模型名；声明只作能力匹配，不是真实调用证明。
  const ctxConfig = new cordis.Context();
  ctxConfig.plugin(registryModule.SkillRegistry);
  const skillsConfig = await waitFor(() => ctxConfig.skills, 5000);
  check(skillsConfig !== undefined, "带配置的第二实例没有挂到 ctx.skills");
  plugin.apply(ctxConfig, {
    mode: "draw",
    strictGates: true,
    routing: {
      schema: 1,
      tiers: {
        fast: { impls: [{ id: "contract-text-only", capabilities: { vision: false } }] },
        balanced: { impls: [{ id: "contract-text-only", capabilities: { vision: false } }] },
        quality: { impls: [{ id: "contract-other", capabilities: {} }] },
      },
      costGate: { cacheHitMin: 0.8 },
    },
  });
  const cfgDef = await skillsConfig.get(SKILL_NAME, { cwd: ROOT });
  check(cfgDef !== undefined, "带 config 时宿主 get() 返回 undefined");
  check(cfgDef.content.startsWith(expectedBody + "\n\n"), "带 config 时正文必须是原文 + 追加块");
  check(cfgDef.content.includes("## 本会话配置"), "带 config 时缺配置注入块");
  check(cfgDef.content.includes("mode: `draw`") && cfgDef.content.includes("strictGates: true"),
    "带 config 时 mode / strictGates 未注入");
  check(cfgDef.content.includes("提示词层的建议映射") && cfgDef.content.includes("声明不支持"),
    "路由块必须说明仅是提示层建议，并按能力卡给出视觉降级提示");
  check(cfgDef.content.includes("执行侧仍读自己的路由来源"), "路由块必须保留执行侧配置来源说明");

  // 只打印摘要里真有的字段：ctx.skills.list() 返回的是 SkillSummary（rank / locator 属于
  // 注册表内部的候选，不对外），拿它当契约断言会在每个版本上假红。
  console.log("PASS 宿主契约：" + runtimeVersion + " 上 evaluatePluginCompatibility 判本包兼容；"
    + "真 SkillRegistry 上 list() 列出 " + listed.length + " 个技能（" + candidate.name
    + " / provider=" + candidate.provider + " / source=" + candidate.source
    + " / resourceBase=" + candidate.resourceBase.kind + "）；get() 读出 " + definition.content.length
    + " 字，与磁盘 SKILL.md 一致；带 config 的真实宿主路径通过（能力降级声明仅解释配置）");
  return 0;
}

main().then((code) => {
  process.exitCode = code;
}).catch((error) => {
  if (error instanceof MissingRuntime) {
    process.exitCode = notRun(error.message);
    return;
  }
  console.log("FAIL 宿主契约：" + (error && error.message ? error.message : String(error)));
  process.exitCode = 1;
});
