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
  if (Number(raw.schema) !== 1) {
    throw new Error("flash: 路由配置 schema 必须是 1（收到 " + JSON.stringify(raw.schema) + "）");
  }
  if (!raw.tiers || typeof raw.tiers !== "object") {
    throw new Error("flash: 路由配置缺 tiers 对象");
  }
  for (const tid of TIER_ORDER) {
    const spec = raw.tiers[tid];
    if (!spec || typeof spec !== "object") throw new Error("flash: 路由配置缺档位 " + tid);
    if (!Array.isArray(spec.impls) || spec.impls.length === 0) {
      throw new Error("flash: 档位 " + tid + " 至少要有一个 impl");
    }
    spec.impls.forEach((im, i) => {
      if (!im || typeof im !== "object" || !String(im.id || "").trim()) {
        throw new Error("flash: 档位 " + tid + " 的第 " + (i + 1) + " 个 impl 缺 id");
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
  if (stages !== undefined) {
    if (!stages || typeof stages !== "object" || Array.isArray(stages)) {
      throw new Error("flash: 路由配置的 stages 必须是对象");
    }
    for (const [sid, spec] of Object.entries(stages)) {
      if (!spec || typeof spec !== "object") {
        throw new Error("flash: 阶段 " + sid + " 的配置必须是对象");
      }
      if (spec.tier !== undefined && !TIER_ORDER.includes(spec.tier)) {
        throw new Error("flash: 阶段 " + sid + " 的 tier=" + JSON.stringify(spec.tier)
          + " 非法（可选：" + TIER_ORDER.join(" / ") + "）");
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
 * 阶段 → 实现解析（纯函数，不读盘）。
 *
 * 解析顺序：stages[stage].impl 显式指定 > stages[stage].tier 覆盖 > 该阶段缺省档
 * > tiers[档].impls[0]，其余 impl 作为兜底。
 *
 * @param {string} stage - 阶段 id（如 script.draft）。
 * @param {object} routing - 已校验的路由配置。
 * @param {Record<string, {tier?: string}>} stageDefaults - 阶段缺省档（由 llmroute.py 的
 *   STAGES 派生；本文件不重复维护那张表，避免两处漂移）。
 * @returns {{stage: string, tier: string, impl: string, provider: string,
 *   fallbacks: string[], credentialRef: string}} 解析结果。
 */
export function resolve(stage, routing, stageDefaults) {
  const defaults = stageDefaults && stageDefaults[stage];
  if (!defaults) throw new Error("flash: 未知阶段 " + JSON.stringify(stage));
  const override = (routing.stages && routing.stages[stage]) || {};
  const tier = override.tier || defaults.tier;
  if (!TIER_ORDER.includes(tier)) {
    throw new Error("flash: 阶段 " + stage + " 解析到未知档位 " + JSON.stringify(tier));
  }
  let impls = [...((routing.tiers[tier] || {}).impls || [])];
  if (override.impl) {
    const hit = impls.filter((im) => im.id === override.impl);
    if (hit.length === 0) {
      throw new Error("flash: 阶段 " + stage + " 指定 impl=" + override.impl
        + "，但档位 " + tier + " 里没有这个实现");
    }
    impls = hit.concat(impls.filter((im) => im.id !== override.impl));
  }
  const first = impls[0];
  return {
    stage,
    tier,
    impl: String(first.id || ""),
    provider: String(first.provider || ""),
    model: String(first.model || first.id || ""),
    credentialRef: String(first.credentialRef || ""),
    fallbacks: impls.slice(1).map((im) => String(im.id || "")),
  };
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

/** Cordis 插件名（这是子能力，不是技能 provider，故与 index.js 的名字区分）。 */
export const name = "video-studio-routing";

/**
 * Cordis 插件入口：把路由解析器挂到宿主（若有该 seam）。
 *
 * 刻意做成"可选注册"：宿主没有 ctx.llmRouting 时不抛错、不写死模型——
 * 技能正文里的路由矩阵由 index.js 注入，不依赖这个 service 是否可用。
 *
 * @param {object} ctx - Cordis 上下文。
 * @param {object} config - 插件配置（含 routing 覆盖，可缺省）。
 * @returns {Promise<object>} 解析后的路由配置（供调用方注入正文）。
 */
export async function apply(ctx, config) {
  const routing = await loadRouting(config && config.routing);
  if (ctx && ctx.llmRouting && typeof ctx.llmRouting.register === "function") {
    try {
      ctx.llmRouting.register({ name, resolve, routing });
    } catch {
      // 注册失败不影响技能可用性：路由表仍会以正文注入块的形式交给模型。
    }
  }
  return routing;
}
