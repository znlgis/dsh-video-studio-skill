/**
 * providers/flash.js — 能力档位（fast / balanced / quality）→ 具体实现的解析层。
 *
 * 为什么单独一个 provider 模块，而不是在 index.js 里写死模型名
 * ---------------------------------------------------------------
 * 「全面适配 DeepSeek V4.1 Flash」不等于把 model 常量改成 flash。正确的 seam 是：
 *
 *   Skill / 阶段声明「我要什么能力档」
 *        ↓
 *   Provider（本文件）把档位解析成「哪个 provider 的哪个实现」
 *        ↓
 *   路由表（assets/llm-routing.example.json 或宿主配置）里只写实现 id 与凭证引用名
 *
 * 于是换模型 = 改配置，不是改代码；仓库代码里 grep 不到任何模型名。
 *
 * 本文件守三条约束（都是"硬编码"那类事故的防线）
 * ----------------------------------------------
 *   1) 不碰凭证：路由表里出现 api_key / secret / token 类键直接抛错；
 *   2) 不碰 endpoint：任何 http(s) 字面量直接抛错（endpoint 由 DSH provider 配置提供，
 *      这里只允许 endpointRef / credentialRef 这类引用名）；
 *   3) 不猜档位：阶段只能解析到 TIER_ORDER 里的三档，未知阶段/未知档一律抛错。
 *
 * Cordis seam
 * -----------
 * apply(ctx, config) 是标准插件入口：
 *   - 若宿主提供 ctx.llmRouting 注册表（未来 DSH 的 model routing service），把解析器注册进去；
 *   - 否则什么都不做（不抛错、不降级成硬编码）——本模块的返回值仍可被 index.js
 *     用于把路由摘要注入技能正文，属于"纯函数层"，不依赖宿主能力。
 *
 * 导出面（v3.5.0 第三轮精简后；v3.6.0 未改动）
 * -----------------------------
 * 只有两个消费者：index.js 用 `loadRouting` 读配置、`summarize` 渲染注入块。
 * 以前还导出了 `apply` / `resolve` / `name` 三个"等宿主 seam"的函数——0.2.2-rc.5 的 asar 里
 * 没有 ctx.llmRouting，全仓零调用，属于**没人跑的死代码**，已删（真接 seam 时再写，那时也有
 * 真实接口可对）。同理没有保留 `resolve` 的"阶段缺省档"表：那张表的真源在 llmroute.py。
 */
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

/** 包根（本文件在 providers/ 下）。 */
const PKG_ROOT = fileURLToPath(new URL("../", import.meta.url));
/** 技能目录（资产都在它下面）。 */
const SKILL_DIR = join(PKG_ROOT, "skills", "video-studio");
/** 缺省路由表（示例配置；真配置由宿主注入）。 */
const DEFAULT_ROUTING = join(SKILL_DIR, "assets", "llm-routing.example.json");

/** 能力档位顺序（与 scripts/llmroute.py 的 TIER_ORDER 逐字一致）。 */
export const TIER_ORDER = ["fast", "balanced", "quality"];

/** costGate 允许的键（与 scripts/llmroute.py 的 COST_DEFAULTS 逐字一致）。 */
export const COST_GATE_KEYS = ["cacheHitMin", "outputBudgetBase", "outputBudgetPerMinute", "staleIsFail"];

/** 档位的人话说明（写进技能正文的注入块）。 */
export const TIERS = {
  fast: "高频、多步、输入重、输出轻：分类 / 断言 / 短结构化输出 / 归因",
  balanced: "中长输出但仍结构化：剧本润色、分镜、终审可读报告、独立评审",
  quality: "主观判断 / 审美终裁：默认不自动调用，必须人工复核或显式开关",
};

/** 凭证类键的禁用词（命中即拒绝：凭证走 DSH 凭证管理）。 */
const SECRET_WORDS = ["api_key", "apikey", "api-key", "secret", "password", "bearer", "token"];

/**
 * 判断一个键名是不是凭证类（大小写不敏感，含子串）。
 *
 * @param {string} key - 配置键名。
 * @returns {boolean} 命中则 true。
 */
function looksSecret(key) {
  const k = String(key || "").toLowerCase();
  return SECRET_WORDS.some((w) => k.includes(w));
}

/**
 * 递归遍历键值对（只用于小配置对象校验）。
 *
 * @param {unknown} obj - 任意 JSON 值。
 * @returns {{key: string, value: unknown}[]} 键值对列表。
 */
function walk(obj) {
  const out = [];
  const visit = (node) => {
    if (Array.isArray(node)) {
      for (const item of node) visit(item);
      return;
    }
    if (node && typeof node === "object") {
      for (const [k, v] of Object.entries(node)) {
        out.push({ key: k, value: v });
        visit(v);
      }
    }
  };
  visit(obj);
  return out;
}

/** costGate 数值的合法写法：十进制数字（与 scripts/llmroute.py 的 float("0.8") 对齐）。 */
const COST_NUMBER_RE = /^-?\d+(\.\d+)?$/;

/**
 * 严格解析 costGate 的数值。
 *
 * 为什么不用 Number(val)：Number(null) === 0、Number("") === 0、Number(true) === 1，
 * 都能"转换成功"，于是 `cacheHitMin: null` 会被静默当成 0（summarize 打印 "≥ 0%"）；
 * 而 scripts/llmroute.py 走 float()，对 None / bool 直接 TypeError 报"必须是数字"。
 * 两份校验器对同一个配置必须给出同一个结论：只收 number 或十进制数字字符串。
 *
 * @param val - 配置里的原始值。
 * @returns {number|undefined} 合法数值；非法时 undefined（调用方抛错时带上字段名）。
 */
function costGateNumber(val) {
  if (typeof val === "number" && Number.isFinite(val)) return val;
  if (typeof val === "string" && COST_NUMBER_RE.test(val)) return Number(val);
  return undefined;
}

/**
 * 校验路由配置；非法直接抛错（加载期报错，比跑到一半才发现便宜）。
 *
 * @param {unknown} raw - 待校验的路由配置。
 * @returns {object} 同一份配置（校验通过）。
 */
export function validateRouting(raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error("flash: 路由配置必须是对象");
  }
  // 只收数值 1（不把 [1]/true 经 Number() 强转成 1）：与 Python _validate_routing 对齐。
  if (raw.schema !== 1) {
    throw new Error("flash: 路由配置 schema 必须是 1（收到 " + JSON.stringify(raw.schema) + "）");
  }
  if (!raw.tiers || typeof raw.tiers !== "object" || Array.isArray(raw.tiers)) {
    throw new Error("flash: 路由配置缺 tiers 对象");
  }
  for (const tid of TIER_ORDER) {
    const spec = raw.tiers[tid];
    if (!spec || typeof spec !== "object" || Array.isArray(spec)) throw new Error("flash: 路由配置缺档位 " + tid);
    if (!Array.isArray(spec.impls) || spec.impls.length === 0) {
      throw new Error("flash: 档位 " + tid + " 至少要有一个 impl");
    }
    spec.impls.forEach((im, i) => {
      if (!im || typeof im !== "object" || Array.isArray(im) || !String(im.id || "").trim()) {
        throw new Error("flash: 档位 " + tid + " 的第 " + (i + 1) + " 个 impl 缺 id");
      }
      const caps = im.capabilities;
      if (caps !== undefined && caps !== null
          && (typeof caps !== "object" || Array.isArray(caps)
              || Object.values(caps).some((v) => v !== null && typeof v !== "boolean" && typeof v !== "string"))) {
        throw new Error("flash: 档位 " + tid + " 的第 " + (i + 1) + " 个 impl 的 capabilities 必须是布尔/字符串/null 字典");
      }
    });
  }
  for (const { key, value } of walk(raw)) {
    if (looksSecret(key)) {
      throw new Error("flash: 路由配置里不该出现凭证类键 " + JSON.stringify(key)
        + "（凭证走 DSH 凭证管理，这里只写引用名）");
    }
    if (typeof value === "string" && /^https?:\/\//i.test(value.trim())) {
      throw new Error("flash: 路由配置里不该出现字面 endpoint（" + JSON.stringify(value)
        + "）；endpoint 由 provider 配置提供，这里只写引用名");
    }
  }
  const stages = raw.stages;
  // 与 llmroute._validate_routing 对齐：null / [] / {} 都视作"没有阶段覆盖"
  // （Python 侧 `raw.get("stages") or {}`）；非空数组或非对象拒绝；tier=null 等同缺省。
  if (stages !== undefined && stages !== null) {
    const stagesIsMapping = typeof stages === "object" && !Array.isArray(stages);
    const stagesIsEmptyArray = Array.isArray(stages) && stages.length === 0;
    if (!stagesIsMapping && !stagesIsEmptyArray) {
      throw new Error("flash: 路由配置的 stages 必须是对象");
    }
  }
  if (stages && !Array.isArray(stages)) {
    const STAGE_IDS = ["intake.classify", "script.draft", "script.polish", "storyboard.prompts",
      "scene.code", "timeline.replan", "qc.assertion", "qc.attribution", "review.final",
      "delivery.report", "aesthetic.final"];
    for (const [sid, spec] of Object.entries(stages)) {
      if (!STAGE_IDS.includes(sid)) {
        throw new Error("flash: 路由配置里有未知阶段 " + JSON.stringify(sid)
          + "（可选：" + STAGE_IDS.join(" / ") + "）");
      }
      if (!spec || typeof spec !== "object" || Array.isArray(spec)) {
        throw new Error("flash: 阶段 " + sid + " 的配置必须是对象");
      }
      if (spec.tier !== undefined && spec.tier !== null && !TIER_ORDER.includes(spec.tier)) {
        throw new Error("flash: 阶段 " + sid + " 的 tier=" + JSON.stringify(spec.tier)
          + " 非法（可选：" + TIER_ORDER.join(" / ") + "）");
      }
    }
  }
  // costGate：G16 阈值覆盖。llmroute.py 对未知键 / 非数字 / 越界直接报错，
  // 这里以前放行，于是 `cacheHitMin: "high"` 会让注入块打印 "≥ NaN%" 而不报错。
  const cg = raw.costGate;
  if (cg !== undefined && cg !== null) {
    if (!cg || typeof cg !== "object" || Array.isArray(cg)) {
      throw new Error("flash: 路由配置的 costGate 必须是对象");
    }
    for (const [key, val] of Object.entries(cg)) {
      if (!COST_GATE_KEYS.includes(key)) {
        throw new Error("flash: costGate 里有未知键 " + JSON.stringify(key)
          + "（可选：" + COST_GATE_KEYS.join(" / ") + "）");
      }
      if (key === "staleIsFail") {
        if (typeof val !== "boolean") throw new Error("flash: costGate.staleIsFail 必须是布尔值");
        continue;
      }
      // 同 index.js 的 parseCostGateNumber：只认 number / 十进制数字字符串。
      // Number(null)=0、Number(true)=1 这类"能转"的值必须在这里被拒——Python 侧
      // float(None) 直接报错，两边口径不一致时同一份配置会在两处得到不同结论。
      const num = costGateNumber(val);
      if (num === undefined) {
        throw new Error("flash: costGate." + key + " 必须是数字（收到 " + JSON.stringify(val) + "）");
      }
      if (num < 0 || (key === "cacheHitMin" && num > 1)) {
        throw new Error("flash: costGate." + key + " 越界（" + JSON.stringify(val) + "）");
      }
    }
  }
  return raw;
}

/**
 * 读路由配置：优先显式传入的对象，其次环境变量，最后包内示例配置。
 *
 * @param {object|string|undefined} override - 宿主注入的覆盖配置。
 * @returns {Promise<object>} 校验通过的路由配置。
 */
export async function loadRouting(override) {
  if (override !== undefined && override !== null && override !== "") {
    const raw = typeof override === "string" ? JSON.parse(override) : override;
    return validateRouting(raw);
  }
  const env = process.env.LLM_ROUTING_JSON;
  if (env && env.trim()) {
    return validateRouting(JSON.parse(env));
  }
  const text = await readFile(DEFAULT_ROUTING, "utf8");
  return validateRouting(JSON.parse(text));
}

/**
 * 路由摘要（index.js 把它拼进技能正文；纯字符串，不含凭证）。
 *
 * @param {object} routing - 已校验的路由配置。
 * @returns {string[]} markdown 行。
 */
export function summarize(routing) {
  const lines = [];
  for (const tid of TIER_ORDER) {
    const impls = ((routing.tiers[tid] || {}).impls || []).map((im) => im.id);
    lines.push("- " + tid + "（" + TIERS[tid] + "）：" + impls.map((x) => "\u0060" + x + "\u0060").join(" > "));
  }
  const cg = routing.costGate || {};
  lines.push("- G16 阈值：可缓存前缀占比/命中率 ≥ "
    + Math.round(Number(cg.cacheHitMin === undefined ? 0.8 : cg.cacheHitMin) * 100)
    + "%；output 预算 "
    + (cg.outputBudgetBase === undefined ? 8000 : cg.outputBudgetBase)
    + " + " + (cg.outputBudgetPerMinute === undefined ? 2500 : cg.outputBudgetPerMinute)
    + "/分钟；旧内容记录 " + (cg.staleIsFail === false ? "skipped" : "fail"));
  return lines;
}
