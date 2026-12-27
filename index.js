/**
 * @dsh-gis/dsh-video-studio-skill — DeepSeek Harness 技能插件
 *
 * 用代码从零生成中文视频：剧本 → edge-tts 旁白 → 实测时长排时间轴 →
 * 逐帧渲染 → ffmpeg 编码 → numpy 采样级混音 → 自动质检。
 *
 * 启动时把包内 skills/ 挂成技能提供方（provider），不改动 ~/.dsh/skills，
 * 也不写任何用户目录；卸载插件即整体消失。
 *
 * ## 为什么自带 provider，而不是复用 @deepseek-ai/dsh-skill-filesystem
 *
 * DSH 0.2.x / 0.3.x / 0.4.x 的技能注册接口是 ctx.skills.registerProvider(create)：create 收到
 * { signal, invalidate }，同步返回一个 { name, list, get } 形式的 provider。0.3.0 与 0.4.0-rc.1 都没改这个
 * 契约（实测见 tools/host_contract_check.mjs），所以同一个 provider 在几代宿主上都直接可用。
 * 老版本（0.1.x）才提供 dsh-skill-filesystem 的 apply(ctx, config) 形态。
 *
 * 以前这里只走老形态，而且是拿一个可选 peer 去调它。在 DSH 0.2.2-rc.5 上实测：
 * 插件包所在目录解析不到那个包（运行时自带的那份在 app.asar 里，插件看不到），
 * 于是 import 抛 ERR_MODULE_NOT_FOUND -> 打一条「缺少可选依赖」的日志后静默降级：
 * registerProvider 调用次数 0、技能一个都没挂上，而插件行看上去完全正常。
 *
 * 所以现在：
 *   1) 有 ctx.skills.registerProvider 就注册自带 provider（0.2.x / 0.3.x / 0.4.x，主路径）；
 *   2) 没有才回退到老的 filesystem provider（0.1.x，兼容路径）。
 * 主路径不 import 任何 @deepseek-ai/* 运行时包，装到哪种 DSH 都能自己跑起来。
 *
 * 自带 provider 的语义对齐官方 dsh-skill-filesystem 的 bundled 根：
 *   - list 只读每个 SKILL.md 的 YAML frontmatter（正文按需在 get 里读）；
 *   - rank = 600（BUNDLED_SKILL_RANK：打包技能根的标准优先级）；
 *   - resourceBase = 技能目录，保证 SKILL.md 里的相对引用能解析；
 *   - frontmatter 非法只告警并跳过该技能，绝不抛错——挂不上技能是降级，不是崩溃。
 *
 * ## 配置面：apply(ctx, config)
 *
 * 可选第二参 config = { mode, optionalModules, strictGates, routing }（见 README「插件配置」）：
 *   - mode: "auto" | "footage" | "draw"，缺省 auto = 按问诊第 2 题落地（行为与不传配置一致）；
 *   - optionalModules: string[]，声明 sfxkit / scorekit / webengine / qa_frames 在本会话可用；
 *   - strictGates: boolean，交付前是否把 skipped 当失败（--strict-gates / --require-proposal）；
 *   - routing: { schema, tiers, stages, costGate }，能力档位路由覆盖（schema 目前只认 1；
 *     tiers 必须 fast / balanced / quality 三档齐全且每档至少一个 impl；stages 是
 *     "阶段 id -> { tier }" 的覆盖表；costGate 覆盖 G16 阈值）。路由表里只写 provider /
 *     实现的**引用名**——凭证走 DSH 凭证管理，出现 api_key / password / token 类键或
 *     http(s) 字面 endpoint 一律抛错（与 providers/flash.js、llmroute.py 同口径）。
 * 配置以**追加块**的形式拼进 get() 返回的技能正文（不落盘、不改 SKILL.md 源文件），
 * 卸载插件即整体消失。没传 config 时返回的内容与未配置版本逐字节相同（向后兼容有测试守着）；
 * 配置非法（未知 mode / 未知 module / 类型不对 / 未知键）直接抛错，不静默忽略。
 *
 * ## 诊断入口：diagnose()
 *
 * 一个只读、不联网、不写盘的导出函数，回答「技能为什么没出现」：
 * 技能数 / 可见数 / 缺失 / 降级原因 / 正文与 references 之间的悬空引用 /
 * 技能目录的 token 估算 / 宿主版本提示 / healthy。入口脚本见 tools/diagnose.mjs
 * （npm run diagnose，healthy=false 时退出码 1）。
 */
import { access, readFile, readdir } from "node:fs/promises";
// 能力档位 → 实现的解析层（providers/flash.js）在 buildRoutingBlock 里**动态导入**：
// 静态 import 会让"只拷了 index.js + skills/ 的最小包"直接 import 失败，
// 而 providers/ 只是本会话显式配了 routing 时才需要的可选能力（diag 自检也按最小包造）。
const FLASH_MODULE = "./providers/flash.js";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

/** 包内技能根：<pkg>/skills/<name>/SKILL.md */
const bundledSkillDir = fileURLToPath(new URL("./skills/", import.meta.url));
/** 老版本（0.1.x）才需要的 provider 包；缺失不影响 0.2.x 主路径。 */
const LEGACY_PROVIDER_PKG = "@deepseek-ai/dsh-skill-filesystem";
/** 打包技能根的 rank（与 dsh-skill 的 BUNDLED_SKILL_RANK 同值）。 */
const BUNDLED_SKILL_RANK = 600;
/** 技能名语法（与 @deepseek-ai/dsh-skill 的 SKILL_NAME 同口径；注册表按它校验候选）。 */
const SKILL_NAME_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
/** 本 provider 在 ctx.skills 里的名字（"runtime" 是注册表保留名，不能用）。 */
const PROVIDER_NAME = "video-studio";

/** apply(ctx, config) 允许的配置键。未知键一律抛错：写错的配置静默忽略等于没配。 */
const CONFIG_KEYS = ["mode", "optionalModules", "strictGates", "routing", "native"];
/** 产线模式：auto = 按问诊第 2 题落地（默认，行为与未配置版本一致）。 */
const MODES = {
  auto: "按问诊第 2 题「制作方式」落地（默认；显式选择永远优先于推荐）",
  footage: "只走素材剪辑线（footage.json + scripts/footage.py）；有素材/能下载就先走它，别自己画帧；提案层不适用",
  draw: "只走零素材线（film.json + scripts/render.py + work/design.json）；确实没有画面素材时用它",
};
/** optionalModules 允许的名字：都在本包内，声明的是"本会话可用"，不是"要加载"。 */
const OPTIONAL_MODULES = {
  sfxkit: "音效轨（--stage sfx；sfxkit.py 物理建模配方）",
  scorekit: "配乐合成原语（--stage score 的底层；配乐编排器是 musicgen.py）",
  webengine: "浏览器逐帧渲染（--engine web；缺 playwright/Chromium 时不可用）",
  qa_frames: "帧级深检（--stage qa 的闪烁/空窗/音画同步；qa_frames.py）",
};
/** 打包里"应该存在"的技能名（缺了要在 diagnose 的 missing 里点名）。 */
const EXPECTED_SKILLS = ["video-studio"];
/** costGate 数值的合法写法：十进制数字（与 scripts/llmroute.py 的 float("0.8") 对齐）。 */
const DECIMAL_NUMBER_RE = /^-?\d+(\.\d+)?$/;

/**
 * 严格解析 costGate 的数值。
 *
 * 为什么不用 Number(val)：Number(null) === 0、Number("") === 0、Number(true) === 1，
 * 这些值都能"转换成功"，于是 `cacheHitMin: null` 会被静默当成 0（正文打印 "≥ 0%"）；
 * 而 scripts/llmroute.py 走 float()，对 None / bool 直接 TypeError 报"必须是数字"。
 * 同一个配置在 JS 与 Python 两侧的判定必须一致：只收 number 或十进制数字字符串。
 *
 * @param val - 配置里的原始值。
 * @returns {number|undefined} 合法数值；非法时 undefined（由调用方抛错并附字段名）。
 */
function parseCostGateNumber(val) {
  if (typeof val === "number" && Number.isFinite(val)) return val;
  if (typeof val === "string" && DECIMAL_NUMBER_RE.test(val)) return Number(val);
  return undefined;
}

/** Cordis 插件名（与 cordis.patch.yml 的 row id 一致）。 */
export const name = "video-studio";
/** 依赖 DSH 技能注册表。 */
export const inject = ["skills"];

/**
 * 注册 bundled 技能根。
 *
 * 任何一步失败都只打日志、不抛错——插件本身没有「必须成功」的业务，
 * 挂不上技能是降级，不是崩溃。**唯一的例外是配置非法**：那种情况必须当场报错，
 * 否则"写了 mode: footage 却按 auto 跑"会一路跑到成片才被发现。
 *
 * @param ctx - 携带 skills 服务的 Cordis 上下文。
 * @param config - 可选配置（见文件头「配置面」）；非法配置抛错。
 */
export function apply(ctx, config) {
  // 先校验再注册：配置写错时 provider 一个都不该挂，避免"半配置"状态。
  const normalized = normalizeConfig(config);
  const registry = ctx?.skills;
  if (typeof registry?.registerProvider === "function") {
    try {
      registry.registerProvider(() => createBundledProvider(ctx, normalized));
    } catch (error) {
      warn(ctx, "注册技能 provider 失败（本次只是空行）：" + errorText(error));
    }
  }
  // 可选原生入口：只给已经提供 tools/commands 的宿主；无服务或包内缺模块时静默降级，技能照常。
  attachNative(ctx, normalized?.native);
  if (typeof registry?.registerProvider === "function") return;
  // 0.1.x 形态：没有 registerProvider 时才走老的 filesystem provider。
  // apply 必须同步返回，所以异步工作挂到浮空 Promise 上，并保证 reject 不会变成
  // unhandledRejection（Node >=15 默认让进程退出，"挂不上技能只是降级"就变成崩进程）。
  if (normalized !== undefined) {
    // 老路径由外部 provider 挂载，没有注入点；不能假装生效——打一条明确的降级日志。
    warn(ctx, "当前 DSH 走 0.1.x 回退路径，apply 配置（mode/optionalModules/strictGates）无法注入技能正文，本次按默认行为挂载");
  }
  applyLegacy(ctx).catch((error) => {
    warn(ctx, "回退到老版 filesystem provider 失败（本次只是空行）：" + errorText(error));
  });
}

/** 动态加载可选 native 入口；不阻塞 apply，也不把任何失败抛回宿主。 */
function attachNative(ctx, nativeConfig) {
  if (!ctx || (typeof ctx.inject !== "function" && typeof ctx.tools !== "object"
      && typeof ctx.commands !== "object")) return;
  import("./providers/native-entry.js").then((mod) => {
    if (typeof mod.applyNative !== "function") return;
    const handle = mod.applyNative(ctx, nativeConfig);
    for (const line of handle?.warnings || []) warn(ctx, line);
  }).catch((error) => warn(ctx, "原生入口不可用，已仅保留技能模式：" + errorText(error)));
}

/**
 * 校验并归一化 apply(ctx, config) 的配置。
 *
 * 语义：没传（undefined/null）返回 undefined = 完全按未配置版本跑（向后兼容的判据）；
 * 传了就必须逐项合法——未知 mode / 未知 module / 类型不对 / 未知键都抛错。
 * 这些错误发生在加载期，比"配置了 footage 却按 auto 出了一片代码画的图文"便宜得多。
 *
 * @param raw - apply 的第二参。
 * @returns {{mode: string, optionalModules: string[], strictGates: boolean, routing?: object}|undefined}
 *   归一化配置（routing 原样带回：这里只做加载期的结构性/凭证最小校验，完整校验在
 *   providers/flash.js 的 validateRouting，两层都要有）。
 */
function normalizeConfig(raw) {
  if (raw === undefined || raw === null) return undefined;
  if (typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error("video-studio: apply(ctx, config) 的 config 必须是对象（收到 "
      + (Array.isArray(raw) ? "数组" : typeof raw) + "）");
  }
  const unknownKeys = Object.keys(raw).filter((key) => !CONFIG_KEYS.includes(key));
  if (unknownKeys.length > 0) {
    throw new Error("video-studio: config 里有未知配置项 " + JSON.stringify(unknownKeys)
      + "（支持 " + CONFIG_KEYS.join(" / ") + "）");
  }
  const mode = raw.mode === undefined ? "auto" : raw.mode;
  if (typeof mode !== "string" || !Object.hasOwn(MODES, mode)) {
    throw new Error("video-studio: config.mode=" + JSON.stringify(raw.mode)
      + " 非法（支持 auto / footage / draw）");
  }
  const strictGates = raw.strictGates === undefined ? false : raw.strictGates;
  if (typeof strictGates !== "boolean") {
    throw new Error("video-studio: config.strictGates 必须是布尔值（收到 " + JSON.stringify(raw.strictGates) + "）");
  }
  let optionalModules = [];
  if (raw.optionalModules !== undefined) {
    if (!Array.isArray(raw.optionalModules)) {
      throw new Error("video-studio: config.optionalModules 必须是字符串数组（收到 " + JSON.stringify(raw.optionalModules) + "）");
    }
    const bad = raw.optionalModules.filter((item) => typeof item !== "string" || !Object.hasOwn(OPTIONAL_MODULES, item));
    if (bad.length > 0) {
      throw new Error("video-studio: config.optionalModules 里有未知模块 " + JSON.stringify(bad)
        + "（支持 " + Object.keys(OPTIONAL_MODULES).join(" / ") + "）");
    }
    optionalModules = [...new Set(raw.optionalModules)];
  }
  // routing：能力档位路由覆盖（对象）。在这里就校验，是因为"配了 routing 却拼错一个
  // 字段"如果等到真跑模型时才发现，代价是整个会话换一次上下文。校验器在
  // providers/flash.js（与 llmroute.py 同一套规则：三档齐全、不许凭证/字面 endpoint）。
  let routing;
  let native;
  if (raw.native !== undefined) {
    if (!raw.native || typeof raw.native !== "object" || Array.isArray(raw.native)) {
      throw new Error("video-studio: config.native 必须是对象（收到 " + JSON.stringify(raw.native) + "）");
    }
    if (raw.native.enabled !== undefined && typeof raw.native.enabled !== "boolean") {
      throw new Error("video-studio: config.native.enabled 必须是布尔值");
    }
    for (const key of ["projectRoot", "python"]) {
      if (raw.native[key] !== undefined && (typeof raw.native[key] !== "string" || raw.native[key].trim() === "")) {
        throw new Error("video-studio: config.native." + key + " 必须是非空字符串");
      }
    }
    native = raw.native;
  }
  if (raw.routing !== undefined) {
    if (!raw.routing || typeof raw.routing !== "object" || Array.isArray(raw.routing)) {
      throw new Error("video-studio: config.routing 必须是对象（收到 "
        + JSON.stringify(raw.routing) + "）");
    }
    routing = raw.routing;
    // 加载期就把结构性错误与凭证字样挡掉：apply 是同步的，不能 await 动态导入的
    // providers/flash.js，所以这里做一份"最小但够用"的同步校验（完整校验在 get() 里
    // 由 flash.validateRouting 再做一遍——两层都要有，配置错必须当场报错）。
    // schema 只收数值 1：Number([1])===1、Number(true)===1 会把数组/布尔放进来，而 Python 侧
    // 拒绝这些写法——同一份配置不能在 apply 成功、执行侧失败。
    if (routing.schema !== 1) {
      throw new Error("video-studio: config.routing.schema 必须是 1（收到 "
        + JSON.stringify(routing.schema) + "）");
    }
    if (!routing.tiers || typeof routing.tiers !== "object" || Array.isArray(routing.tiers)) {
      throw new Error("video-studio: config.routing 缺 tiers 对象");
    }
    // 三档齐全 + 每档至少一个 impl：与 providers/flash.js 的校验同口径。
    // 少一档在 get() 里也能报，但那是异步注入阶段；配置错该在 apply 就炸。
    for (const tid of ["fast", "balanced", "quality"]) {
      const spec = routing.tiers[tid];
      if (!spec || typeof spec !== "object" || Array.isArray(spec)) {
        throw new Error("video-studio: config.routing 缺档位 " + tid);
      }
      if (!Array.isArray(spec.impls) || spec.impls.length === 0
          || spec.impls.some((im) => !im || typeof im !== "object" || Array.isArray(im)
            || !String(im.id || "").trim())) {
        throw new Error("video-studio: config.routing 的档位 " + tid + " 至少要有一个带 id 的 impl");
      }
      for (const im of spec.impls) {
        const caps = im.capabilities;
        if (caps === undefined || caps === null) continue;
        if (typeof caps !== "object" || Array.isArray(caps)
            || Object.values(caps).some((v) => v !== null && typeof v !== "boolean" && typeof v !== "string")) {
          throw new Error("video-studio: config.routing 档位 " + tid + " 的 capabilities 必须是布尔/字符串/null 字典");
        }
      }
    }
    // stages 的对齐口径以 llmroute._validate_routing 为准（audit-media 归一化后语义未变）：
    //   null / [] / {} 都是「没有阶段覆盖」（Python 侧 `raw.get("stages") or {}`）；
    //   非空数组、字符串、数字等非映射直接抛错；stages[sid] 必须是非数组对象，
    //   tier 为 null 视同缺省（Python 侧 `tier is not None` 才校验）。
    if (routing.stages !== undefined && routing.stages !== null) {
      const stagesIsMapping = typeof routing.stages === "object" && !Array.isArray(routing.stages);
      const stagesIsEmptyArray = Array.isArray(routing.stages) && routing.stages.length === 0;
      if (!stagesIsMapping && !stagesIsEmptyArray) {
        throw new Error("video-studio: config.routing.stages 必须是对象（阶段 id -> {tier}）");
      }
    }
    const COST_KEYS = ["cacheHitMin", "outputBudgetBase", "outputBudgetPerMinute", "staleIsFail"];
    const cg = routing.costGate;
    // Python 侧 `if cg is not None`：costGate: null 等同缺省，不校验也不覆盖默认阈值。
    if (cg !== undefined && cg !== null) {
      if (!cg || typeof cg !== "object" || Array.isArray(cg)) {
        throw new Error("video-studio: config.routing.costGate 必须是对象");
      }
      for (const [key, val] of Object.entries(cg)) {
        if (!COST_KEYS.includes(key)) {
          throw new Error("video-studio: config.routing.costGate 里有未知键 " + JSON.stringify(key)
            + "（可选 " + COST_KEYS.join(" / ") + "）");
        }
        if (key === "staleIsFail") {
          if (typeof val !== "boolean") {
            throw new Error("video-studio: config.routing.costGate.staleIsFail 必须是布尔值");
          }
          continue;
        }
        // 口径必须与 scripts/llmroute.py 的 float() 一致：Number(null) = 0、Number("") = 0、
        // Number(true) = 1 都能"转换成功"，于是 `cacheHitMin: null` 会被静默当成 0；
        // 而 Python 侧 float(None) 直接报错。只收 number 或十进制数字字符串，其余抛错。
        const num = parseCostGateNumber(val);
        if (num === undefined) {
          throw new Error("video-studio: config.routing.costGate." + key + " 必须是数字（收到 "
            + JSON.stringify(val) + "）");
        }
        if (num < 0 || (key === "cacheHitMin" && num > 1)) {
          throw new Error("video-studio: config.routing.costGate." + key + " 越界（"
            + JSON.stringify(val) + "）");
        }
      }
    }
    // 已知阶段 id（与 scripts/llmroute.py 的 STAGES 同集）：Python 执行侧拒绝未知 stage，
    // 这里以前放行，会让 apply 成功、执行侧才失败。
    const STAGE_IDS = ["intake.classify", "script.draft", "script.polish", "storyboard.prompts",
      "scene.code", "timeline.replan", "qc.assertion", "qc.attribution", "review.final",
      "delivery.report", "aesthetic.final"];
    const stagesObj = routing.stages && !Array.isArray(routing.stages) ? routing.stages : {};
    for (const [sid, spec] of Object.entries(stagesObj)) {
      if (!STAGE_IDS.includes(sid)) {
        throw new Error("video-studio: config.routing.stages 里有未知阶段 " + JSON.stringify(sid)
          + "（可选：" + STAGE_IDS.join(" / ") + "）");
      }
      if (!spec || typeof spec !== "object" || Array.isArray(spec)) {
        throw new Error("video-studio: config.routing 的 stages." + sid + " 必须是对象");
      }
      if (spec.tier !== undefined && spec.tier !== null && !["fast", "balanced", "quality"].includes(spec.tier)) {
        throw new Error("video-studio: config.routing 的 stages." + sid + " tier="
          + JSON.stringify(spec.tier) + " 非法（fast / balanced / quality）");
      }
    }
    const SECRET_WORDS = ["api_key", "apikey", "api-key", "secret", "password", "bearer", "token"];
    const stack = [routing];
    while (stack.length > 0) {
      const node = stack.pop();
      if (Array.isArray(node)) {
        stack.push(...node);
        continue;
      }
      if (!node || typeof node !== "object") continue;
      for (const [key, value] of Object.entries(node)) {
        const k = key.toLowerCase();
        if (SECRET_WORDS.some((w) => k.includes(w))) {
          throw new Error("video-studio: config.routing 里不该出现凭证类键 "
            + JSON.stringify(key) + "（凭证走 DSH 凭证管理，这里只写引用名）");
        }
        if (typeof value === "string" && /^https?:\/\//i.test(value.trim())) {
          throw new Error("video-studio: config.routing 里不该出现字面 endpoint（"
            + JSON.stringify(value) + "）；endpoint 由 provider 配置提供");
        }
        stack.push(value);
      }
    }
  }
  return native === undefined ? { mode, optionalModules, strictGates, routing }
    : { mode, optionalModules, strictGates, routing, native };
}

/**
 * 把能力档位路由摘要渲染成追加块（只在本会话显式配了 routing 时注入）。
 *
 * 为什么不在正文里写死模型名：档位 → 实现的映射是**会话配置**，不是技能内容。
 * 路由表被换掉时（换更便宜的档、切到别的 provider），技能正文一行都不用改。
 *
 * @param config - normalizeConfig 的返回值（带 routing）。
 * @returns {Promise<string>} Markdown 块。
 */
async function buildRoutingBlock(config) {
  const lines = [
    "## 本会话能力档位路由（由 config.routing 解析；模型名来自配置，不在技能正文里）",
    "",
    "> 阶段声明能力档；下表是**提示词层的建议映射**，不是执行强制，也不会切换 DSH 当前会话模型。"
    + "实际由用户在 DSH 配置/选择的模型执行。可用性以 DSH 模型目录和真实调用为准。看全表："
      + "`python <SKILL_DIR>/scripts/llmroute.py --print-routing`。",
    "",
  ];
  try {
    // 动态导入：providers/ 缺失时降级成"路由未生效"而不是整个插件挂不上。
    const flash = await import(FLASH_MODULE);
    const routing = await flash.loadRouting(config.routing);
    for (const line of flash.summarize(routing)) lines.push(line);
    // 与 llmroute.STAGES 的 multimodal 声明对齐：只解释能力卡，不假装探测了 DSH 模型目录。
    const vision = ((routing.stages || {})["review.final"] || {});
    const tier = vision.tier || "balanced";
    const base = Array.isArray(((routing.tiers || {})[tier] || {}).impls)
      ? routing.tiers[tier].impls : [];
    const impls = vision.impl
      ? base.filter((im) => im.id === vision.impl).concat(base.filter((im) => im.id !== vision.impl))
      : base;
    const first = impls[0] || {};
    const caps = first.capabilities;
    const state = !caps || caps.vision == null
      ? "未声明（不能假定支持）"
      : caps.vision ? "声明支持" : "声明不支持（需切换模型、文本降级或人工看图）";
    lines.push("- 视觉评审能力（配置声明，不等于已探测模型可用性）：`review.final` → `"
      + String(first.id || "-") + "`：" + state + "。");
    lines.push("- 成本纪律：能用确定性代码的阶段（问诊 / 排轴 / 门禁计数 / 最小重跑）**不要调模型**；"
      + "每阶段用 `llmroute.py --record` 记账，G16 才会判你便宜得对不对。");
    // 执行侧与这段文字不是同一个读取点：这段路由表只影响本段正文，**不会**写任何
    // 文件给 llmroute.py 用。不写清楚的话，用户改了 config.routing（尤其 costGate）
    // 会以为 G16 阈值也变了，实际 Python 侧仍按默认/示例文件判定。
    lines.push("- **执行侧仍读自己的路由来源**：`llmroute.py` 的顺序是"
      + " `--routing` > `LLM_ROUTING_JSON` > `assets/llm-routing.example.json`。"
      + "要让 G16 / `--print-routing` 跟本节一致，加 `--routing` 指向同一份 JSON，"
      + "或设 `LLM_ROUTING_JSON` 为该 JSON 的字符串。");
  } catch (error) {
    // 配置在 normalizeConfig 里已校验过一次；这里失败只可能是路由表文件读不到。
    // 不抛错：技能仍该挂上，但要明说"这段路由没生效"，别让人以为配上了。
    lines.push("- **路由解析失败**：" + errorText(error) + "（本次按技能正文的默认档位口径执行）");
  }
  return lines.join("\n");
}

/**
 * 把配置渲染成追加到技能正文末尾的 Markdown 块。
 *
 * 为什么是"追加块"而不是改 SKILL.md：正文是包内只读资产（npm 包内容），
 * 配置是**加载期**的会话状态；拼在 get() 的返回值上，卸载插件后什么都不留，
 * 也不存在"改了源文件忘了改回来"。参考 opengis 的 adaptations 注入做法。
 *
 * @param config - normalizeConfig 的返回值。
 * @returns Markdown 文本（不含前后空行）。
 */
function buildConfigBlock(config) {
  const lines = [
    "## 本会话配置（插件 apply(ctx, config) 在加载时注入；不是 SKILL.md 源文件内容）",
    "",
    "> 这一段由 `@dsh-gis/dsh-video-studio-skill` 在挂载技能时**追加**在正文末尾，用来把本次会话的配置告诉模型。",
    "> SKILL.md 源文件里没有这段；插件没有收到 config 时也不会有这段（行为与未配置版本完全一致）。",
    "> 与正文冲突时，本节只覆盖它点名的那几件事；铁律与门禁命令仍以正文为准。",
    "",
    "- **mode: `" + config.mode + "`** —— " + MODES[config.mode] + "。",
  ];
  if (config.optionalModules.length === 0) {
    lines.push("- **optionalModules: 未声明** —— 可选模块按环境探测；缺失时相关门禁记 `skipped`，"
      + "**skipped 不等于通过**，报告里要说明为什么没跑。");
  } else {
    const detail = config.optionalModules.map((item) => "`" + item + "`（" + OPTIONAL_MODULES[item] + "）");
    lines.push("- **optionalModules** —— 本会话声明可用：" + detail.join("、") + "；"
      + "没声明的模块仍按环境探测。");
  }
  if (config.strictGates) {
    // 两件事分开写：--require-proposal 只在出片阶段（--stage all / frames）生效，
    // 只跑 --stage qa 时它零效果（argparse 接受但不调用提案闸）。旧文案把两者并列，
    // 会让人以为交付前的 qa 已经把提案闸过了一遍。
    lines.push("- **strictGates: true** —— 出片（`--stage all` / `frames`）时加 `--strict-gates`"
      + "（skipped 也算失败）与 `--require-proposal`（提案闸真的拦）；"
      + "交付前另跑一次 `--stage qa --strict-gates`，报告里 skipped 项仍要逐条说明原因。");
  } else {
    lines.push("- **strictGates: false / 未声明** —— 沿用默认门禁口径（skipped 只告警，不阻断）。");
  }
  return lines.join("\n");
}
/**
 * 自带 provider：发现并加载 package 内 skills/ 下的技能。
 *
 * 发现阶段只读 frontmatter，get 阶段才读全文——与官方 provider 同口径，
 * 保证 list 在会话启动时不会因为技能正文很大而变慢。
 *
 * @param ctx - Cordis 上下文（只用于日志）。
 * @returns 符合 dsh-skill SkillProvider 契约的对象。
 */
function createBundledProvider(ctx, config) {
  return {
    name: PROVIDER_NAME,
    async list(options) {
      options?.signal?.throwIfAborted();
      const candidates = [];
      let entries;
      try {
        entries = await readdir(bundledSkillDir, { withFileTypes: true });
      } catch (error) {
        // 返回 {candidates, complete:false} 而不是裸数组：宿主对 Array.isArray(output) 直接判
        // complete:true，只有 complete 才会写缓存——一次 IO 抖动（权限/临时 EMFILE）就会把
        // "本次一个技能都没有"缓存成会话内的最终答案，之后不再重试，技能永久消失。
        // 官方 provider 在根读取失败时同样返回 {candidates, complete:false}。
        warn(ctx, "读不到技能根 " + bundledSkillDir + "：" + errorText(error) + "（本次不提供技能）");
        return { candidates, complete: false };
      }
      for (const entry of entries) {
        if (!entry.isDirectory()) continue;
        const dir = join(bundledSkillDir, entry.name);
        const file = join(dir, "SKILL.md");
        let parsed;
        try {
          parsed = parseSkillFile(await readFile(file, "utf8"));
        } catch (error) {
          // 技能目录被裁剪/漏打包时 ENOENT 属正常，静默跳过；其它错误（权限、坏编码）才告警。
          if (error?.code !== "ENOENT") {
            warn(ctx, "跳过技能 " + entry.name + "：" + errorText(error));
          }
          continue;
        }
        if (parsed === undefined) {
          warn(ctx, "跳过技能 " + entry.name + "：SKILL.md 缺少合法 frontmatter"
            + "（需要合法 name（小写 kebab-case）与 description；invocation 策略的取值也要合法）");
          continue;
        }
        if (parsed.name !== entry.name) {
          // 注册表按 name 寻址；两者不一致时，加载会拿到「另一个名字的技能」。
          warn(ctx, "跳过技能 " + entry.name + '：frontmatter name="' + parsed.name + '" 与目录名不一致');
          continue;
        }
        candidates.push({
          name: parsed.name,
          description: parsed.description,
          invocation: parsed.invocation,
          source: "bundled",
          provider: PROVIDER_NAME,
          rank: BUNDLED_SKILL_RANK,
          locator: file,
          path: file,
          resourceBase: { kind: "directory", path: dir },
        });
      }
      // 成功路径也返回同一形状：宿主契约允许数组或 {candidates, complete}，但混用两种形状时
      // "本次读全了"与"本次读挂了"在外层无法区分，缓存决策会随路径不同而变。
      return { candidates, complete: true };
    },
    async get(candidate, options) {
      options?.signal?.throwIfAborted();
      const file = typeof candidate?.locator === "string" ? candidate.locator : undefined;
      if (file === undefined) {
        throw new Error('video-studio: candidate "' + candidate?.name + '" 没有可读的 locator');
      }
      let raw;
      try {
        raw = await readFile(file, "utf8");
      } catch (error) {
        // 契约：发现之后文件消失应返回 undefined，而不是抛错（上层据一次「找不到」处理）。
        if (error?.code === "ENOENT") return undefined;
        throw error;
      }
      const parsed = parseSkillFile(raw);
      if (parsed === undefined) {
        // 与文件头「frontmatter 非法只告警、绝不抛错」和官方 get() 契约一致：返回 undefined
        // （上层按一次"找不到"处理）而不是 throw。抛错会让一次编辑中的中间态把整个技能
        // 从会话里打掉，且错误发生在模型读技能时，用户看到的只是"技能加载失败"。
        warn(ctx, "技能 " + file + " 的 frontmatter 已失效，本次不返回该技能"
          + "（需要合法 name（小写 kebab-case）与 description；invocation 策略的取值也要合法）");
        return undefined;
      }
      if (parsed.name !== candidate.name) {
        // 同上：发现时是按 name 索引的，现在 name 变了属于"这个技能已经不存在"，返回 undefined；
        // 这里只告警不抛错，宁可在目录里少一个，也不让会话里的技能列表整体失败。
        warn(ctx, "技能 " + file + ' 现在声明 name="' + parsed.name + '"，但发现时是 "'
          + candidate.name + '"，本次不返回该技能');
        return undefined;
      }
      // 配置块只拼在**返回给模型的内容**上：SKILL.md 源文件永远保持原样，
      // 也没往磁盘写任何东西（卸载插件后不留被改写的文档）。
      let content = config === undefined
        ? parsed.content
        : parsed.content + "\n\n" + buildConfigBlock(config) + "\n";
      // 路由矩阵只在**本会话显式配了 routing** 时注入：没配时正文必须与未配置版本
      // 逐字节一致（向后兼容契约，plugin_entry_check / diagnose_selftest 都守着）。
      // 没配的会话仍可用 `llmroute.py --print-routing` 现场看路由。
      if (config !== undefined && config.routing !== undefined) {
        content += "\n" + await buildRoutingBlock(config) + "\n";
      }
      return {
        name: parsed.name,
        description: parsed.description,
        invocation: parsed.invocation,
        source: "bundled",
        provider: PROVIDER_NAME,
        resourceBase: { kind: "directory", path: dirname(file) },
        path: file,
        content,
      };
    },
  };
}

/** 双引号标量里的单字符转义。 */
const SIMPLE_ESCAPES = { n: "\n", t: "\t", r: "\r", b: "\b", f: "\f", v: "\v", "0": "\0", '"': '"', "\\": "\\", "/": "/" };

/**
 * 把双引号标量还原成真实字符。
 *
 * @param text - 去掉两端引号后的文本。
 * @returns 还原后的字符串。
 */
function unescapeDoubleQuoted(text) {
  // 必须**单趟从左到右**扫：先做 \\uXXXX 替换再处理反斜杠的写法有个真 bug——
  // YAML 里的 "\\\\u0041"（字面量 \\u0041）会先被 \\u 规则命中变成 \\A，再被单字符规则吃掉，
  // 结果既不是字面量也不是 \u0041。逐字符消费就天然正确：遇到 \\\\ 先吃掉转义反斜杠，
  // 后面的 u0041 就是普通文本，不会再被当成一次转义。
  let out = "";
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch !== "\\") {
      out += ch;
      continue;
    }
    const next = text[i + 1];
    if (next === "u" || next === "x") {
      const hexLen = next === "u" ? 4 : 2;
      const hex = text.slice(i + 2, i + 2 + hexLen);
      if (hex.length === hexLen && /^[0-9A-Fa-f]+$/.test(hex)) {
        out += String.fromCharCode(parseInt(hex, 16));
        i += 1 + hexLen;
        continue;
      }
    }
    if (next !== undefined && Object.hasOwn(SIMPLE_ESCAPES, next)) {
      out += SIMPLE_ESCAPES[next];
      i += 1;
      continue;
    }
    // 未知转义（如 "\q"）在 YAML 双引号标量里是非法序列：拒绝整份 frontmatter，不猜。
    return undefined;
  }
  return out;
}

/**
 * 去掉 YAML 标量行尾的注释（# 到行尾），但只认**引号外**的 #。
 *
 * 为什么需要：YAML 里 `description: "hello: world" # note` 是合法的（yaml.safe_load 能读），
 * 但旧实现把 " # note" 当成标量的一部分，于是 text.endsWith('"') 判负，整条 frontmatter
 * 被判非法、技能被静默跳过。真正属于内容的 # 必须保留：`"a#b"`（引号内）与 `a#b`（# 前面
 * 没有空白，YAML 的注释必须由一个空白引导）都不是注释。
 *
 * 注意：单引号里的 '' 是转义的单引号，不切换引号状态；反斜杠在单引号里没有转义语义。
 *
 * @param text - 已 trim 的标量文本（含键值分隔符之后的全部）。
 * @returns {string} 去掉行尾注释后的文本（再 trim）。
 */
function stripInlineComment(text) {
  // 只有**以引号开头**的标量才是引号标量。裸标量里的撇号（Don't panic # note）不是引号起点：
  // 旧实现把中段撇号当单引号，后面的行尾注释被吞成内容。引号标量里仍逐字符跳过转义。
  const head = text[0];
  if (head === '"' || head === "'") {
    const quote = head;
    let close = -1;
    for (let i = 1; i < text.length; i += 1) {
      const ch = text[i];
      if (quote === '"') {
        if (ch === "\\") { i += 1; continue; }
        if (ch === '"') { close = i; break; }
      } else {
        // 单引号里 '' 是两个字符表示一个单引号：跳过第二个。
        if (ch === "'" && text[i + 1] === "'") { i += 1; continue; }
        if (ch === "'") { close = i; break; }
      }
    }
    if (close < 0) return text.trim();
    // 闭合引号之后只能是空白或 " #..." 注释；quote 后面还有非注释内容（如 "a" b）是非法写法，
    // 原样返回交给 parseScalar 的引号闭合判定拒绝（不能把它悄悄截成合法值）。
    const tail = text.slice(close + 1);
    if (tail.trim() === "" || /^[ \t]+#/.test(tail)) return text.slice(0, close + 1).trim();
    return text.trim();
  }
  const hash = text.search(/(^|[ \t])#/);
  return (hash >= 0 ? text.slice(0, hash) : text).trim();
}

/**
 * 解析一个 YAML 标量：裸标量 / 单引号 / 双引号。
 *
 * @param value - "key:" 之后的部分（行尾空白已在调用方去掉）。
 * @returns 字符串值；块标量（| >）与流式集合（[ {）返回 undefined（本解析器不支持）。
 */
function parseScalar(value) {
  const text = stripInlineComment(value.trim());
  if (text === "") return "";
  const head = text[0];
  if (head === "|" || head === ">" || head === "[" || head === "{") return undefined;
  if (head === '"') {
    if (text.length < 2 || !text.endsWith('"')) return undefined;
    const out = unescapeDoubleQuoted(text.slice(1, -1));
    return out === undefined ? undefined : out;
  }
  if (head === "'") {
    if (text.length < 2 || !text.endsWith("'")) return undefined;
    return text.slice(1, -1).replace(/''/g, "'");
  }
  return text;
}

/**
 * 把 frontmatter 的顶层标量读成对象。
 *
 * 为什么只支持「顶层 key: 标量」这一小撮：插件要在用户机器上、没有 node_modules
 * 的环境里直接运行，引一个 YAML 库就多一种装不上的可能；而 SKILL.md 的 frontmatter
 * 只需要 name / description（本技能没写 invocation 键）。超出能力的写法一律返回
 * undefined，由调用方按「frontmatter 非法」告警跳过——宁可不挂，也不猜错描述。
 *
 * @param yaml - frontmatter 的 YAML 文本。
 * @returns 顶层标量映射，或 undefined（说明超出本解析器能力）。
 */
function parseFrontmatterScalars(yaml) {
  const data = {};
  for (const rawLine of yaml.split("\n")) {
    const line = rawLine.replace(/\r$/, "");
    if (line.trim() === "" || line.trimStart().startsWith("#")) continue;
    // 缩进块、制表符缩进、列表都不在支持范围；YAML 本身也不允许 tab 用于缩进。
    if (line[0] === " " || line[0] === "\t" || line[0] === "-") return undefined;
    const colon = line.indexOf(":");
    if (colon <= 0) return undefined;
    const key = line.slice(0, colon).trim();
    if (!/^[A-Za-z][A-Za-z0-9_-]*$/.test(key)) return undefined;
    if (Object.hasOwn(data, key)) return undefined; // 重复键是非法/有歧义的 YAML
    const scalar = parseScalar(line.slice(colon + 1));
    if (scalar === undefined) return undefined;
    data[key] = scalar;
  }
  return data;
}

/**
 * 解析 SKILL.md：YAML frontmatter -> { name, description, invocation, content }。
 *
 * 与官方 dsh-skill-filesystem 的 parseSkillFile 同口径：frontmatter 必须以 --- 开头、
 * 以单独一行的 --- 结束；缺 name / description、name 不是小写 kebab-case、或
 * invocation 取值读不懂，一律视为非法（返回 undefined）。
 *
 * 为什么 name 语法也要在这里拦：注册表对非法 name 是 **抛错**（validateCandidate），
 * 不是跳过该技能——一个不合法的名字会让整个 provider 的 list() 失败，全部自带技能消失。
 *
 * @param raw - SKILL.md 全文。
 * @returns 解析结果；不合规时返回 undefined。
 */
export function parseSkillFile(raw) {
  // 先剥 UTF-8 BOM：Windows 编辑器（记事本"UTF-8 带 BOM"）保存过的 SKILL.md 会以 \uFEFF 开头，
  // 不剥的话 startsWith("---") 判负，整个技能被判"缺 frontmatter"并静默跳过。
  const text = String(raw ?? "").replace(/^\uFEFF/, "");
  if (!text.startsWith("---")) return undefined;
  const lines = text.split("\n");
  if (lines[0].replace(/\r$/, "") !== "---") return undefined;
  let closeIndex = -1;
  for (let i = 1; i < lines.length; i += 1) {
    if (lines[i].replace(/\r$/, "") === "---") {
      closeIndex = i;
      break;
    }
  }
  if (closeIndex < 0) return undefined;
  const data = parseFrontmatterScalars(lines.slice(1, closeIndex).join("\n"));
  if (data === undefined) return undefined;
  const name = typeof data.name === "string" ? data.name.trim() : "";
  const description = typeof data.description === "string" ? data.description.trim() : "";
  if (name === "" || description === "" || !SKILL_NAME_RE.test(name)) return undefined;
  const invocation = parseInvocation(data);
  if (invocation === undefined) return undefined;
  return {
    name,
    description,
    invocation,
    content: lines.slice(closeIndex + 1).join("\n").trim(),
  };
}

/**
 * 读 invocation 策略。
 *
 * 与官方 dsh-skill-filesystem 的 parseInvocationPolicy 同口径：只认标准键
 * disable-model-invocation / user-invocable，缺省 = 模型与用户都可调用。
 * 但值读不懂（例如 true/false/yes/no/on/off/1/0 之外的字符串）或用了旧版驼峰键时，
 * 返回 undefined（= frontmatter 非法、跳过该技能并告警），**不能**静默退回「都可调用」：
 * 那会把一条写错的 disable-model-invocation 悄悄变成放行。
 *
 * @param data - 顶层标量映射。
 * @returns 调用策略对象；取值非法时返回 undefined。
 */
function parseInvocation(data) {
  // 旧版驼峰键在官方 provider 里是显式拒绝的（rejectLegacyInvocationKey）；这里同样不当默认值忽略。
  for (const legacy of ["disableModelInvocation", "modelInvocable", "userInvocable"]) {
    if (Object.hasOwn(data, legacy)) return undefined;
  }
  const asBoolean = (value) => {
    const text = String(value).trim().toLowerCase();
    if (text === "true" || text === "yes" || text === "on" || text === "1") return true;
    if (text === "false" || text === "no" || text === "off" || text === "0") return false;
    return undefined;
  };
  const disableModelInvocation = Object.hasOwn(data, "disable-model-invocation")
    ? asBoolean(data["disable-model-invocation"])
    : undefined;
  const userInvocable = Object.hasOwn(data, "user-invocable")
    ? asBoolean(data["user-invocable"])
    : undefined;
  if ((Object.hasOwn(data, "disable-model-invocation") && disableModelInvocation === undefined)
      || (Object.hasOwn(data, "user-invocable") && userInvocable === undefined)) {
    return undefined;
  }
  return {
    modelInvocable: disableModelInvocation !== true,
    userInvocable: userInvocable !== false,
  };
}

/**
 * 0.1.x 兼容路径：交给老的 filesystem provider 挂 bundled 根。
 *
 * 只有 ctx.skills.registerProvider 不存在时才走到这里；0.2.x / 0.3.x / 0.4.x 永不执行。
 *
 * @param ctx - Cordis 上下文。
 */
async function applyLegacy(ctx) {
  let applyFilesystemProvider;
  try {
    ({ apply: applyFilesystemProvider } = await import(LEGACY_PROVIDER_PKG));
  } catch (error) {
    warn(
      ctx,
      "缺少 " + LEGACY_PROVIDER_PKG + "，本次不挂载技能。当前 DSH 既没有 " +
        "ctx.skills.registerProvider，也解析不到该包：升级 DSH，或 " +
        "dsh plugin --profile <profile> add " + LEGACY_PROVIDER_PKG + "（" + errorText(error) + "）",
    );
    return;
  }
  try {
    // 必须 await：provider 的 apply 允许返回 Promise，不 await 时这里只能拦住同步 throw。
    await applyFilesystemProvider(ctx, {
      providerName: PROVIDER_NAME,
      includeDefaultRoots: false,
      bundledSkillDir,
      watch: false,
    });
  } catch (error) {
    warn(
      ctx,
      "挂载 bundled 技能根失败（本次只是空行，不影响 profile 里其它插件）：" + errorText(error) +
        "；检查 " + LEGACY_PROVIDER_PKG + " 的版本与 " + bundledSkillDir + " 是否可读",
    );
  }
}

/**
 * 取错误文本（带 code，便于区分「缺包」与「包坏了」）。
 *
 * @param error - 捕获到的任意值。
 * @returns 一行可读文本。
 */
function errorText(error) {
  return error?.code ?? error?.message ?? String(error);
}

/**
 * 打一条降级日志。
 *
 * Cordis 的 logger 是可选注入（不同版本形态不同：有的是 logger 服务、有的只有
 * console 桥接），这里按能力探测，永不因为「日志打不出来」而让插件加载失败。
 *
 * @param ctx - Cordis 上下文。
 * @param message - 面向用户的说明（中文，带下一步动作）。
 */
function warn(ctx, message) {
  const text = "[video-studio] " + message;
  for (const logger of [ctx?.logger, ctx?.root?.logger]) {
    try {
      if (typeof logger?.warn === "function") {
        logger.warn(text);
        return;
      }
    } catch {
      /* 日志失败不归插件管，落到下面的 console 兜底 */
    }
  }
  console.warn(text);
}

/** 包根（诊断结果里的 from / 相对路径都按它算）。 */
const PACKAGE_ROOT = fileURLToPath(new URL("./", import.meta.url));
/** 正文里指向 references 文件的路径写法；只认包内相对路径，不碰外链。 */
const REFERENCE_REF_RE = /references\/[A-Za-z0-9_.\-\/]+/g;

/**
 * 只读诊断（P0-4）：回答"技能为什么没出现 / 正文里引用是不是悬空"。
 *
 * 契约（与 opengis 共享，见 plugin-analysis/改造契约）：返回**纯 JSON 可序列化**对象，
 * 字段名不许改；不得抛错（内部异常一律转成诊断项）、不得写盘、不得联网。
 * healthy 由其余字段机械推导：missing / degraded / danglingRefs / hashMismatch 全空。
 *
 * 字段：
 *   provider / packageVersion / skills / visible / missing / degraded /
 *   danglingRefs / hashMismatch（本包无 vendored 哈希清单，这个字段**承载 IO 异常**：
 *   目录/文件读不到时 push "<io-error>: ..."，保证健康判定与契约同构）/
 *   orphanRefs（**本包多出的字段**：references 里存在、但正文一次都没提到的文件——双向自检的另一半）/
 *   catalogTokens / hostVersionHint / healthy。
 *
 * 注意 healthy 的口径严格遵守契约（missing/degraded/danglingRefs/hashMismatch 全空）；
 * orphanRefs 只是附加信号，不影响 healthy（正文精简后"没被引用到的 reference"不算坏包）。
 *
 * @returns {Promise<object>} 诊断结果（可直接 JSON.stringify）。
 */
export async function diagnose() {
  const result = {
    provider: name,
    packageVersion: null,
    skills: 0,
    visible: 0,
    missing: [],
    degraded: [],
    danglingRefs: [],
    hashMismatch: [],
    orphanRefs: [],
    catalogTokens: 0,
    hostVersionHint: null,
    healthy: false,
  };
  try {
    result.packageVersion = await readPackageVersion();
  } catch (error) {
    result.hashMismatch.push("<io-error>: package.json " + errorText(error));
  }
  let entries = [];
  try {
    entries = await readdir(bundledSkillDir, { withFileTypes: true });
  } catch (error) {
    result.hashMismatch.push("<io-error>: skills/ " + errorText(error));
  }
  const dirs = entries.filter((entry) => entry.isDirectory()).map((entry) => entry.name).sort();
  result.skills = dirs.length;
  // 目录文本估算：只算**当前配置（默认）下对模型可见**的技能，name + description 是常驻目录内容。
  const catalog = [];
  for (const dir of dirs) {
    const file = join(bundledSkillDir, dir, "SKILL.md");
    let parsed;
    try {
      parsed = parseSkillFile(await readFile(file, "utf8"));
    } catch (error) {
      // 技能目录被裁剪/漏打包时 ENOENT 属正常：记一条降级，不是让诊断崩掉。
      if (error && error.code === "ENOENT") {
        result.degraded.push({ skill: dir, reason: "skill-md-missing" });
      } else {
        result.hashMismatch.push("<io-error>: " + packageRelativePath(file) + " " + errorText(error));
      }
      continue;
    }
    if (parsed === undefined) {
      result.degraded.push({ skill: dir, reason: "frontmatter-invalid" });
      continue;
    }
    if (parsed.name !== dir) {
      result.degraded.push({ skill: dir, reason: "name-mismatch" });
      continue;
    }
    if (parsed.invocation.modelInvocable === false) {
      result.degraded.push({ skill: dir, reason: "model-invocation-disabled" });
      continue;
    }
    result.visible += 1;
    catalog.push(parsed.name + " " + parsed.description);
  }
  // "应存在但缺失"：本包只有一个随包分发的技能，缺了要能一眼看到（而不是"目录里 0 个技能"）。
  for (const expected of EXPECTED_SKILLS) {
    if (!dirs.includes(expected)) result.missing.push(expected);
  }
  // 目录/文件的 IO 错误在收集函数**内部**逐条写进 hashMismatch，而不是靠外层 catch：
  // 抛错只能带回"第一条"，其余目录的坏状态全丢，而且诊断契约要求 diagnose() 不抛错。
  // 返回类型不变（仍是数组）；这里保留 try 只兜"收集逻辑本身写崩了"这类非 IO 异常。
  try {
    result.danglingRefs = await collectDanglingRefs(dirs, result.hashMismatch);
  } catch (error) {
    result.hashMismatch.push("<io-error>: references " + errorText(error));
  }
  try {
    result.orphanRefs = await collectOrphanRefs(dirs, result.hashMismatch);
  } catch (error) {
    result.hashMismatch.push("<io-error>: references " + errorText(error));
  }
  result.catalogTokens = estimateTokens(catalog.join("\n"));
  // 探测失败返回 null（契约允许）；探测本身绝不抛错。
  result.hostVersionHint = await probeHostVersion();
  result.healthy = result.missing.length === 0
    && result.degraded.length === 0
    && result.danglingRefs.length === 0
    && result.hashMismatch.length === 0;
  return result;
}

/**
 * 读 package.json 的 version（诊断字段 packageVersion）。
 *
 * @returns {Promise<string>} 版本号。
 */
async function readPackageVersion() {
  const meta = JSON.parse(await readFile(new URL("./package.json", import.meta.url), "utf8"));
  if (meta && typeof meta.version === "string" && meta.version.trim() !== "") return meta.version.trim();
  throw new Error("package.json 没有 version 字段");
}

/**
 * 估算一段文本的 token 数。
 *
 * 口径：ASCII 按 4 字符/token、非 ASCII（中文为主）按 1 字符/token 的粗估。
 * 只用于"这份目录占多少上下文"的量级判断，不追求与具体 tokenizer 对齐。
 *
 * @param text - 待估算文本。
 * @returns {number} 估算 token 数。
 */
function estimateTokens(text) {
  let ascii = 0;
  let wide = 0;
  for (const ch of String(text ?? "")) {
    if (ch.codePointAt(0) < 0x80) ascii += 1;
    else wide += 1;
  }
  return Math.ceil(ascii / 4 + wide);
}

/**
 * 把绝对路径压成"相对包根、正斜杠分隔"的展示形式。
 *
 * @param file - 绝对路径。
 * @returns {string} 例如 skills/video-studio/SKILL.md。
 */
function packageRelativePath(file) {
  return relative(PACKAGE_ROOT, file).split(sep).join("/");
}

/**
 * 把一次 IO 异常记成 hashMismatch 里的一行（去重）。
 *
 * 为什么收在一个函数里：悬空引用与孤儿引用两个收集器各有两处 catch，四处各拼一遍
 * 字符串时格式会漂移；统一走这里，"<io-error>: <包内相对路径> <错误>" 只有一个来源。
 * 去重是必要的：同一个 SKILL.md 被两个收集器各读一次，读失败时两处会报同一条。
 *
 * @param ioErrors - 目标诊断数组（diagnose 的 result.hashMismatch）。
 * @param file - 读失败的文件或目录（绝对路径）。
 * @param error - 捕获到的错误。
 */
function recordIoError(ioErrors, file, error) {
  const line = "<io-error>: " + packageRelativePath(file) + " " + errorText(error);
  if (!ioErrors.includes(line)) ioErrors.push(line);
}

/**
 * 扫描每个技能的 SKILL.md 与 references/*.md，找出指向不存在的 references 文件的引用。
 *
 * 这是本包最需要的一条自检：正文历史上有 36 处 references 引用，删/改名任意一个文件
 * 时正文会留下"点进去 404"的指针，而模型只会照着读、不会报错。
 * 只在包内解析，不跟随外链、不解析网络路径。
 *
 * @param dirs - skills/ 下的技能目录名。
 * @param {string[]} ioErrors - 收集到的 IO 诊断项写进这里（由 diagnose 并入 hashMismatch）。
 * @returns {Promise<Array<{from: string, ref: string}>>} 悬空引用（去重、按 from+ref 排序）。
 */
async function collectDanglingRefs(dirs, ioErrors) {
  const found = new Map();
  for (const dir of dirs) {
    const skillDir = join(bundledSkillDir, dir);
    const mdFiles = [join(skillDir, "SKILL.md")];
    let refEntries = [];
    try {
      refEntries = await readdir(join(skillDir, "references"));
    } catch (error) {
      // 只有 ENOENT（该技能没有 references/ 目录）是合法结构，静默跳过；
      // EACCES/EMFILE 之类读不到时若也当"没有 references/"，悬空引用会静默漏检，
      // 所以其余错误记为 IO 诊断项，让 healthy 变 false 而不是假装健康。
      if (error?.code !== "ENOENT") recordIoError(ioErrors, join(skillDir, "references"), error);
      refEntries = [];
    }
    for (const entry of refEntries) {
      if (entry.endsWith(".md")) mdFiles.push(join(skillDir, "references", entry));
    }
    for (const file of mdFiles) {
      let text;
      try {
        text = await readFile(file, "utf8");
      } catch (error) {
        // SKILL.md 缺失已由 diagnose 主循环记成 degraded（skill-md-missing），这里不重复；
        // 但读失败（权限、坏编码）必须记 IO 项——catch 成空 continue 会把"没读到"
        // 伪装成"没有悬空引用"，这正是"诊断报健康、实际没查"的来源。
        if (error?.code !== "ENOENT") recordIoError(ioErrors, file, error);
        continue;
      }
      const from = packageRelativePath(file);
      for (const match of text.matchAll(REFERENCE_REF_RE)) {
        const ref = match[0].replace(/[.,;:)\]}]+$/, "");
        // 占位符（<SKILL_DIR>/references/{...}）不是真引用，别误报。
        if (ref === "references/" || /[{}*<>]/.test(ref)) continue;
        let exists = true;
        try {
          await access(join(skillDir, ref));
        } catch {
          exists = false;
        }
        if (!exists) found.set(from + "\u0000" + ref, { from, ref });
      }
    }
  }
  return [...found.values()].sort((a, b) => (a.from === b.from ? a.ref.localeCompare(b.ref) : a.from.localeCompare(b.from)));
}

/**
 * 反向自检：references/ 里存在、但该技能的 SKILL.md 一次都没提到的文件。
 *
 * 正向（danglingRefs）查"正文指向的文件在不在"；反向查"文件在但正文没指向"——
 * 正文瘦身时最容易留下的形态是"材料还在、目录表漏登记"，模型永远不会知道该读它。
 * 只在 SKILL.md 里找文件名主干（带不带 .md 都算），不把 references 之间互引当正文引用。
 *
 * @param dirs - skills/ 下的技能目录名。
 * @param {string[]} ioErrors - 同 collectDanglingRefs：IO 异常写这里，不靠抛错。
 * @returns {Promise<string[]>} 未被正文引用的 references 路径（相对技能目录，排序）。
 */
async function collectOrphanRefs(dirs, ioErrors) {
  const orphans = [];
  for (const dir of dirs) {
    const skillDir = join(bundledSkillDir, dir);
    let text = "";
    try {
      text = await readFile(join(skillDir, "SKILL.md"), "utf8");
    } catch (error) {
      // 与正向扫描同口径：缺失（ENOENT）已由主循环记 degraded，这里跳过；
      // 其余读失败记 IO 项——否则"反向扫描没跑"会被当成"没有孤儿引用"。
      if (error?.code !== "ENOENT") recordIoError(ioErrors, join(skillDir, "SKILL.md"), error);
      continue;
    }
    let refEntries = [];
    try {
      refEntries = await readdir(join(skillDir, "references"));
    } catch (error) {
      // 没有 references/ 目录是合法结构（ENOENT）；其它错误（权限、IO）记 IO 项，
      // 静默 continue 等于把"没扫到"当成"没有孤儿引用"。
      if (error?.code !== "ENOENT") recordIoError(ioErrors, join(skillDir, "references"), error);
      continue;
    }
    for (const entry of refEntries) {
      if (!entry.endsWith(".md")) continue;
      const stem = entry.slice(0, -3);
      // 只认"引用形态"的命中，不认正文里的独立英文词：旧实现用词边界正则（audio 能对上
      // 正文的 "audio"），于是 references/audio.md 这类文件名与正文常用词重名时，
      // 孤儿永远报不出来——反向自检形同虚设。两种合法引用写法：
      //   1) 带路径：references/audio.md 或 references/audio（目录表里的省略扩展名写法）；
      //   2) 带扩展名且左边界干净：audio.md（正文里单独点名某个 reference 文件）。
      // 裸词 audio 不算——它在正文里的含义与"读过这份 reference"无关。
      const escaped = stem.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const pathRe = new RegExp("references\\/" + escaped + "(?:\\.md)?(?![A-Za-z0-9_.-])");
      const fileRe = new RegExp("(^|[^A-Za-z0-9_.-])" + escaped + "\\.md(?![A-Za-z0-9_.-])");
      if (!pathRe.test(text) && !fileRe.test(text)) {
        orphans.push("references/" + entry);
      }
    }
  }
  return orphans.sort();
}

/**
 * 探测宿主 DSH 版本（只读、不联网）。探不到给 null。
 *
 * 只认**确定性来源**，不从日志/进程名/安装目录名里猜：
 *   1) 环境变量 DSH_VERSION（CI 或宿主可显式注入）；
 *   2) 环境变量 DSH_INSTALL_DIR/package.json 的 version（桌面端这条路径在 app.asar 里，
 *      普通 Node 读不到属正常——读到才用）；
 *   3) 都不成立 → null。
 *
 * 为什么不扫 $DSH_HOME/logs 的 startup-*.log：实测那些日志停在三个月前（0.1.x 时代），
 * 拿它当"当前版本"会报一个**能用但过期**的版本号，比 null 更误导。诊断的诚实优先于填满字段。
 *
 * @returns {Promise<string|null>} 版本号或 null。
 */
async function probeHostVersion() {
  try {
    const envVersion = typeof process.env.DSH_VERSION === "string" ? process.env.DSH_VERSION.trim() : "";
    if (envVersion !== "") return envVersion;
    const installDir = typeof process.env.DSH_INSTALL_DIR === "string" ? process.env.DSH_INSTALL_DIR.trim() : "";
    if (installDir !== "") {
      try {
        const meta = JSON.parse(await readFile(join(installDir, "package.json"), "utf8"));
        if (meta && typeof meta.version === "string" && meta.version.trim() !== "") return meta.version.trim();
      } catch {
        // app.asar 内的路径普通 Node 读不到：当作"探不到"，返回 null。
      }
    }
  } catch {
    // 探测失败不是诊断失败：hostVersionHint 给 null，其余字段照常返回。
  }
  return null;
}
