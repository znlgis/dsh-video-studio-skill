/**
 * plugin_entry_check.mjs — 插件入口冒烟测试（不需要 DSH 运行时）。
 *
 * 为什么需要它：DSH 的技能注册接口在 0.2.x 换成了
 * ctx.skills.registerProvider(create)，而本插件曾经只走 0.1.x 的
 * dsh-skill-filesystem.apply()。换版本后那条路在运行期解析不到包，
 * 于是 apply() 只打一条「缺少可选依赖」的日志就返回——技能一个都没挂上，
 * 而插件行、node --check、selfcheck 全都显示正常。这类「静默降级」只能靠
 * 真的把入口跑一遍来发现。
 *
 * 做法：用一个最小 ctx 桩（只有 skills.registerProvider + logger）调 apply，
 * 断言它**确实注册了 provider**，并且 provider 的 list()/get() 能返回
 * skills/video-studio/SKILL.md 的内容。
 *
 * 除了入口本身，这个脚本还守着两条**运行期契约**（都是"静默失效"的高发区）：
 *   - apply(ctx, config)：配置面（P1-1）必须真的把 mode / optionalModules / strictGates
 *     与 config.routing 注入技能正文，且非法配置（未知 mode / 未知 module / 类型不对 / 未知键）必须抛错；
 *   - diagnose()：一行诊断（P0-4）在真包上必须 healthy=true——正文里只要有一个悬空的
 *     references 引用，这里就会红，而不是等用户点进 404 的说明书。
 *
 * 用法：node tools/plugin_entry_check.mjs [--verbose]
 * 退出码：0 = 通过；1 = 失败（消息里写明哪一步不成立）。
 */
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

/** 包根（本文件在 tools/ 下）。 */
const ROOT = fileURLToPath(new URL("../", import.meta.url));
/** 预期技能名。 */
const SKILL_NAME = "video-studio";
/** 打包技能根的标准 rank（dsh-skill 的 BUNDLED_SKILL_RANK）。 */
const BUNDLED_SKILL_RANK = 600;

const VERBOSE = process.argv.includes("--verbose");

/**
 * 断言，失败时抛错（由 main 统一打印成一行）。
 *
 * @param {boolean} condition - 必须为真的条件。
 * @param {string} message - 不成立时的说明。
 */
function check(condition, message) {
  if (!condition) throw new Error(message);
  if (VERBOSE) console.log("  ok  " + message);
}

/**
 * 构造最小 Cordis 上下文桩：只提供插件会碰的两样东西。
 *
 * @returns {{ctx: object, registered: object[]}} 桩上下文与注册记录。
 */
function makeContext() {
  const registered = [];
  const warnings = [];
  const ctx = {
    logger: { warn: (line) => warnings.push(String(line)) },
    skills: {
      registerProvider: (create) => {
        registered.push(create);
        return () => {};
      },
    },
  };
  return { ctx, registered, warnings };
}

/**
 * 造一个独立夹具包：把仓库 index.js + 最小 package.json 复制到系统临时目录。
 *
 * 为什么用副本而不是直接 load 仓库产物：要造"技能根不存在""references/ 文件名与正文常用词重名"
 * 这类坏包；副本在 tmpdir，删起来干净，也**不碰工作树**（诊断/入口自检都要求不写盘）。
 *
 * @returns {Promise<string>} 夹具包根。
 */
async function makeFixture() {
  const root = await mkdtemp(join(tmpdir(), "vs-entry-"));
  await writeFile(join(root, "index.js"), await readFile(ROOT + "index.js", "utf8"), "utf8");
  await writeFile(join(root, "package.json"),
    JSON.stringify({ name: "fixture", version: "9.9.9", type: "module" }, null, 2), "utf8");
  return root;
}

/**
 * 插件入口冒烟：apply 必须真的注册 provider，且 provider 能列出/加载技能。
 *
 * @returns {Promise<number>} 进程退出码。
 */
async function main() {
  const entry = pathToFileURL(ROOT + "index.js").href;
  const mod = await import(entry);

  check(mod.name === "video-studio", '入口必须导出 name = "video-studio"（cordis.patch.yml 的 row id 靠它对齐）');
  check(Array.isArray(mod.inject) && mod.inject.includes("skills"), '入口必须导出 inject 且包含 "skills"');
  check(typeof mod.apply === "function", "入口必须导出 apply(ctx)");

  const { ctx, registered, warnings } = makeContext();
  await mod.apply(ctx);
  check(
    registered.length === 1,
    "apply 必须注册 1 个技能 provider（实际 " + registered.length + " 个）。" +
      "为 0 通常意味着入口走了某条降级分支：" + (warnings.length > 0 ? warnings.join(" | ") : "无告警"),
  );

  const provider = registered[0]({ signal: new AbortController().signal, invalidate: () => {} });
  check(provider && typeof provider.list === "function", "provider 必须实现 list(options)");
  check(provider && typeof provider.get === "function", "provider 必须实现 get(candidate, options)");

  const listed = await provider.list({});
  // 宿主对 Array.isArray(output) 直接判 complete:true，只有 complete 才写缓存；所以 list() 的
  // **返回形状**本身就是契约的一部分（裸数组在"读失败"时会缓存成永久无技能）。成功路径也一样要钉。
  check(
    listed && !Array.isArray(listed) && Array.isArray(listed.candidates) && listed.complete === true,
    "list() 成功时必须返回 {candidates: 数组, complete: true}（实际：" + JSON.stringify(listed).slice(0, 200) + "）",
  );
  const candidates = listed.candidates;
  check(candidates.length >= 1, "list() 必须返回至少 1 个候选（skills/ 下的技能目录）");
  // 断言"包含 video-studio"，而不是"恰好 1 个"：入口是枚举 skills/ 的通用 provider，
  // 将来加第二个技能/包里多一个合法目录时插件正常，这条冒烟不该红（失败信息会误导成入口坏了）。
  const candidate = (candidates || []).find((c) => c && c.name === SKILL_NAME);
  check(Boolean(candidate), "list() 里必须包含 " + SKILL_NAME + "（实际：" + (candidates || []).map((c) => c && c.name).join(" / ") + "）");
  check(candidate.name === SKILL_NAME, "候选 name 必须是 " + SKILL_NAME + "（收到 " + candidate.name + "）");
  check(typeof candidate.description === "string" && candidate.description.length > 0, "候选必须带非空 description");
  check(candidate.rank === BUNDLED_SKILL_RANK, "候选 rank 必须是 " + BUNDLED_SKILL_RANK + "（打包技能根的标准优先级）");
  check(candidate.source === "bundled", '候选 source 必须是 "bundled"');
  check(candidate.provider === "video-studio", '候选 provider 必须是 "video-studio"');
  check(
    candidate.resourceBase && candidate.resourceBase.kind === "directory" && typeof candidate.resourceBase.path === "string",
    "候选必须带 directory 型 resourceBase（SKILL.md 里的相对引用靠它解析）",
  );
  check(
    candidate.invocation && candidate.invocation.modelInvocable === true && candidate.invocation.userInvocable === true,
    "缺省 invocation 必须允许模型与用户调用",
  );

  const definition = await provider.get(candidate, {});
  check(definition !== undefined, "get() 必须返回技能定义");
  check(definition.name === SKILL_NAME, "定义 name 必须是 " + SKILL_NAME);
  check(typeof definition.content === "string" && definition.content.length > 1000, "定义必须带 SKILL.md 正文");
  check(!definition.content.startsWith("---"), "正文不能包含 frontmatter（frontmatter 属于元数据，不属于正文）");

  // 正文必须与磁盘上的 SKILL.md 正文一致（frontmatter 之后的部分），防止解析器把分量弄丢。
  const raw = await readFile(ROOT + "skills/" + SKILL_NAME + "/SKILL.md", "utf8");
  const bodyStart = raw.indexOf("\n---", raw.indexOf("\n"));
  const expectedBody = bodyStart >= 0 ? raw.slice(bodyStart + 4).replace(/^\r?\n/, "").trim() : "";
  check(expectedBody.length > 0 && definition.content === expectedBody, "正文必须等于 SKILL.md 中 frontmatter 之后的部分");

  // ---- apply(ctx, config)：配置面（P1-1） ----
  // 带配置时必须"原文 + 追加块"，而不是改写正文；没有配置时正文必须与源文件逐字节一致（上面已断言）。
  const configCtx = makeContext();
  await mod.apply(configCtx.ctx, { mode: "footage", optionalModules: ["sfxkit", "qa_frames"], strictGates: true });
  check(configCtx.registered.length === 1, "带 config 时 apply 仍必须注册 1 个 provider");
  const configProvider = configCtx.registered[0]({ signal: new AbortController().signal, invalidate: () => {} });
  const configCandidate = (await configProvider.list({})).candidates.find((c) => c && c.name === SKILL_NAME);
  check(Boolean(configCandidate), "带 config 时 list() 仍要包含 " + SKILL_NAME);
  const configDefinition = await configProvider.get(configCandidate, {});
  check(
    configDefinition.content.startsWith(expectedBody + "\n\n"),
    "带 config 时正文必须是 SKILL.md 原文 + 空行 + 追加块（配置只允许追加，不许改写正文）",
  );
  // needle 只在**追加段**里查：--strict-gates / optionalModules / sfxkit 这些字样本来就在
  // SKILL.md 正文里，对整串 content.includes() 时，配置块整块丢失也照样通过——这条冒烟
  // 最该抓的正是"配置没注入却显示正常"的静默失效，所以先把正文切掉再查。
  const configAppended = configDefinition.content.slice(expectedBody.length);
  check(configAppended.startsWith("\n\n"), "追加段必须紧接正文空行落下（正文与配置块不粘连）");
  check(
    configAppended.includes("## 本会话配置"),
    "追加段必须含配置块标题（实际：" + JSON.stringify(configAppended.slice(0, 120)) + "）",
  );
  const configNeedles = [
    "mode: `footage`",
    "optionalModules",
    "`sfxkit`",
    "`qa_frames`",
    "strictGates: true",
    "--strict-gates",
    "--require-proposal",
  ];
  for (const needle of configNeedles) {
    check(configAppended.includes(needle), "配置块里必须出现 " + needle + "（只在追加段里查，正文自带同名字样不算数）");
  }
  // 合法 routing 的**成功路径**：buildRoutingBlock 动态 import providers/flash.js 并把三档
  // 渲染进正文。此前 routing 只在"非法配置必须抛错"里被路过（那时 apply 的同步校验就抛了），
  // "配一份合法表能不能真的注入"从没跑过——动态 import 路径写错、summarize 崩掉时，
  // 正文会静默变成"路由解析失败"的降级文案，而没有人断言过成功形态。
  const routingCtx = makeContext();
  await mod.apply(routingCtx.ctx, {
    routing: {
      schema: 1,
      tiers: {
        fast: { impls: [{ id: "a" }] },
        balanced: { impls: [{ id: "b" }] },
        quality: { impls: [{ id: "c" }] },
      },
      // 字符串写法必须被接受（llmroute.py 的 float("0.8") 也认），且渲染成 "≥ 80%"：
      // 这条同时守住"严格校验没有把合法输入一起拒掉"——只测非法输入会掩盖过度收紧。
      costGate: { cacheHitMin: "0.8" },
    },
  });
  check(routingCtx.registered.length === 1, "只传 routing 时 apply 仍必须注册 1 个 provider");
  const routingProvider = routingCtx.registered[0]({ signal: new AbortController().signal, invalidate: () => {} });
  const routingCandidate = (await routingProvider.list({})).candidates.find((c) => c && c.name === SKILL_NAME);
  check(Boolean(routingCandidate), "只传 routing 时 list() 仍要包含 " + SKILL_NAME);
  const routingDefinition = await routingProvider.get(routingCandidate, {});
  check(routingDefinition.content.includes("能力档位路由"), "配了 routing 时正文必须含路由块（覆盖 buildRoutingBlock 成功路径）");
  for (const tier of ["fast", "balanced", "quality"]) {
    // summarize 的行格式是 "- fast（…）：`a`"，三档各一行；缺一档说明路由表没渲染全。
    check(routingDefinition.content.includes("- " + tier + "（"), "路由块必须含 " + tier + " 档一行");
  }
  check(routingDefinition.content.includes("≥ 80%"), "costGate 的字符串数值必须被接受并渲染成 ≥ 80%（严格校验不能误伤合法写法）");
  // 非法配置必须抛错：静默忽略等于"配了 footage 却按 auto 跑"，一路跑到成片才被发现。
  const badConfigs = [
    [{ mode: "bogus" }, "未知 mode"],
    [{ optionalModules: ["no-such-module"] }, "未知 module"],
    [{ optionalModules: "sfxkit" }, "optionalModules 不是数组"],
    [{ strictGates: "yes" }, "strictGates 不是布尔"],
    [{ unknownKey: 1 }, "未知配置键"],
    [{ native: [] }, "native 必须是对象"],
    [{ native: { enabled: "yes" } }, "native.enabled 必须是布尔值"],
    [{ native: { projectRoot: "" } }, "native.projectRoot 不得为空"],
    [{ native: { python: 123 } }, "native.python 必须是字符串"],
    [{ routing: [] }, "routing 不是对象"],
    [{ routing: { schema: 1, tiers: { fast: { impls: [{ id: "x", api_key: "k" }] },
      balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } } } },
      "routing 里出现凭证类键"],
    // 下面两条是 costGate 数值口径的回归：Number(null)=0、Number(true)=1 旧写法能过，
    // 而 llmroute.py 的 float(None)/float(True) 直接报错——JS 侧必须同样拒绝，否则
    // `cacheHitMin: null` 会静默变成 "≥ 0%"。
    [{ routing: { schema: 1, tiers: { fast: { impls: [{ id: "x" }] },
      balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } },
      costGate: { cacheHitMin: null } } }, "costGate 数值为 null"],
    [{ routing: { schema: 1, tiers: { fast: { impls: [{ id: "x" }] },
      balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } },
      costGate: { outputBudgetBase: true } } }, "costGate 数值为布尔"],
    [{ routing: { schema: 1, tiers: { fast: { impls: [{ id: "x" }] },
      balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } },
      costGate: { cacheHitMin: "" } } }, "costGate 数值为空串"],
    [{ routing: { schema: [1], tiers: { fast: { impls: [{ id: "x" }] },
      balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } } } },
      "routing.schema 为数组（Number([1])===1 的强转漏洞）"],
    [{ routing: { schema: true, tiers: { fast: { impls: [{ id: "x" }] },
      balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } } } },
      "routing.schema 为布尔"],
    [{ routing: { schema: 1, tiers: { fast: { impls: [{ id: "x" }] },
      balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } },
      stages: { "no.such.stage": { tier: "fast" } } } }, "routing.stages 未知阶段"],
    [{ routing: { schema: 1, tiers: { fast: { impls: [{ id: "x", capabilities: [] }] },
      balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } } } },
      "routing capabilities 非对象"],
    [{ routing: { schema: 1, tiers: { fast: { impls: [{ id: "x" }] },
      balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } },
      costGate: { cacheHitMin: "inf" } } }, "costGate 数值为 inf 字符串"],
    // JS/Python routing 对称矩阵的拒绝用例（与下面 legalRoutingCases 成对；Python 侧同一批
    // 用例由本脚本里的 Python 对照一次性跑了，llmroute._validate_routing 必须同样拒绝）。
    [{ routing: { schema: 1, tiers: { fast: { impls: [{ id: "x" }] }, balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } },
      stages: { "script.draft": [] } } }, "stages[阶段] 为数组（Python 侧 isinstance(spec, dict) 拒绝）"],
    [{ routing: { schema: 1, tiers: { fast: { impls: [{ id: "x" }] }, balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } },
      stages: ["script.draft"] } }, "stages 为非空数组（只有空数组/null 表示无覆盖）"],
    [{ routing: { schema: 1, tiers: { fast: { impls: [{ id: "x" }] }, balanced: { impls: [{ id: "y" }] }, quality: { impls: [{ id: "z" }] } },
      costGate: [] } }, "costGate 为数组"],
    ["footage", "config 不是对象"],
  ];
  for (const [bad, why] of badConfigs) {
    let threw = false;
    try {
      await mod.apply(makeContext().ctx, bad);
    } catch {
      threw = true;
    }
    check(threw, "非法配置（" + why + "）必须抛错，不能静默忽略");
  }
  // ---- routing JS/Python 对称矩阵（stages.spec=[]、stages:null、stages:[]、costGate:null、tier:null） ----
  // 4.1.0 曾声称两侧同口径；实测 JS 接受 stages.spec=[] 而 Python 拒绝，Python 接受 null/[] 而 JS
  // 拒绝。现在以 llmroute._validate_routing 当前语义为准：null/空数组视作无覆盖，非映射/数组拒绝。
  const routingBase = { schema: 1, tiers: { fast: { impls: [{ id: "a" }] }, balanced: { impls: [{ id: "b" }] }, quality: { impls: [{ id: "c" }] } } };
  const routingCases = {
    stages_spec_array: { stages: { "script.draft": [] } },
    stages_spec_string: { stages: { "script.draft": "fast" } },
    stages_null: { stages: null },
    stages_empty_array: { stages: [] },
    stages_nonempty_array: { stages: ["script.draft"] },
    costGate_null: { costGate: null },
    costGate_array: { costGate: [] },
    stage_tier_null: { stages: { "script.draft": { tier: null } } },
    tiers_array: { tiers: [] },
    impl_id_array: { tiers: { fast: { impls: [{ id: [] }] }, balanced: { impls: [{ id: "b" }] }, quality: { impls: [{ id: "c" }] } } },
    impl_caps_number: { tiers: { fast: { impls: [{ id: "a", capabilities: 1 }] }, balanced: { impls: [{ id: "b" }] }, quality: { impls: [{ id: "c" }] } } },
  };
  const jsVerdicts = {};
  for (const [name, extra] of Object.entries(routingCases)) {
    const testCtx = makeContext();
    const routing = { ...routingBase, ...extra };
    let verdict = "accepted";
    try {
      await mod.apply(testCtx.ctx, { routing });
      if (testCtx.registered.length !== 1) throw new Error("no provider registered");
      const p = testCtx.registered[0]({});
      const c = (await p.list({})).candidates.find((x) => x && x.name === SKILL_NAME);
      const d = await p.get(c, {});
      if (!d || !d.content.includes("能力档位路由")) throw new Error("routing block missing");
    } catch {
      verdict = "throw";
    }
    jsVerdicts[name] = verdict;
  }
  const expectVerdicts = {
    stages_spec_array: "throw", stages_spec_string: "throw", stages_null: "accepted", stages_empty_array: "accepted",
    stages_nonempty_array: "throw", costGate_null: "accepted", costGate_array: "throw", stage_tier_null: "accepted",
    tiers_array: "throw", impl_id_array: "throw", impl_caps_number: "throw",
  };
  for (const [name, want] of Object.entries(expectVerdicts)) {
    check(jsVerdicts[name] === want, "JS routing 对称矩阵 " + name + " 应为 " + want + "（实际 " + jsVerdicts[name] + "）");
  }
  const pyScript = [
    "import sys, json, copy",
    "sys.path.insert(0, \"skills/video-studio/scripts\")",
    "import llmroute as L",
    "cases = json.load(sys.stdin)",
    "base = {\"schema\": 1, \"tiers\": {\"fast\": {\"impls\": [{\"id\": \"a\"}]}, \"balanced\": {\"impls\": [{\"id\": \"b\"}]}, \"quality\": {\"impls\": [{\"id\": \"c\"}]}}}",
    "out = {}",
    "for name, extra in cases.items():",
    "    cfg = copy.deepcopy(base); cfg.update(extra)",
    "    try:",
    "        L._validate_routing(cfg); L.resolve_all(cfg); L.routing_table(cfg)",
    "        out[name] = \"accepted\"",
    "    except Exception:",
    "        out[name] = \"throw\"",
    "print(json.dumps(out))",
  ].join("\n");
  let pyCmd = null;
  for (const candidate of [process.env.PYTHON, process.platform === "win32" ? "python" : "python3", "python", "python3"]) {
    if (!candidate) continue;
    const probeRes = spawnSync(candidate, ["-c", "print(1)"], { encoding: "utf8", timeout: 15000 });
    if (!probeRes.error && probeRes.status === 0) { pyCmd = candidate; break; }
  }
  if (pyCmd === null) {
    console.log("SKIP 与 Python llmroute._validate_routing 的对称矩阵对照（找不到 python；未执行不等于通过）");
  } else {
    const pr = spawnSync(pyCmd, ["-c", pyScript], {
      cwd: ROOT, input: JSON.stringify(routingCases), encoding: "utf8", timeout: 30000,
      env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONIOENCODING: "utf-8" },
    });
    check(!pr.error && pr.status === 0, "调用 Python llmroute 对称矩阵失败：" + String(pr.error ? pr.error.message : (pr.stderr || "").trim().slice(0, 200)));
    let pyVerdicts = null;
    try { pyVerdicts = JSON.parse((pr.stdout || "").trim().split(/\r?\n/).pop()); } catch { pyVerdicts = null; }
    check(pyVerdicts !== null && typeof pyVerdicts === "object", "Python llmroute 对称矩阵输出不是 JSON 对象");
    for (const name of Object.keys(expectVerdicts)) {
      check(pyVerdicts[name] === jsVerdicts[name],
        "JS/Python routing 口径不一致 " + name + "：JS=" + jsVerdicts[name] + " Python=" + pyVerdicts[name]);
    }
    console.log("routing JS/Python 对称矩阵：" + Object.keys(expectVerdicts).length + " 个用例两侧结论一致（stages.spec=[]/null/[]、costGate=null/[]、tier=null、tiers=[] 等）");
  }
  // native 是可选项：有合法配置仍注册技能；没有 tools 服务的桩上不阻塞、不拖垮技能（斜杠命令已移除）。
  const nativeCtx = makeContext();
  await mod.apply(nativeCtx.ctx, { native: { enabled: false, previewMaxFrames: 2 } });
  check(nativeCtx.registered.length === 1, "native.enabled=false 时技能 provider 仍应注册");
  const nativeDefaultCtx = makeContext();
  await mod.apply(nativeDefaultCtx.ctx, { native: { python: "python", timeoutMs: 5000 } });
  check(nativeDefaultCtx.registered.length === 1, "合法 native 配置时技能仍应注册");

  // ---- 头部契约的回归（J6/J7/J8/J9） ----
  // J6：技能根读失败时必须返回 {candidates: [], complete:false}。裸数组会被宿主判 complete=true
  // 并写缓存 -> 一次 IO 抖动就让会话内的技能永久消失且不再重试。
  const noSkillsRoot = await makeFixture();
  try {
    const fixtureMod = await import(pathToFileURL(join(noSkillsRoot, "index.js")).href);
    const fixtureCtx = makeContext();
    fixtureMod.apply(fixtureCtx.ctx);
    const fixtureProvider = fixtureCtx.registered[0]({ signal: new AbortController().signal, invalidate: () => {} });
    const failedList = await fixtureProvider.list({});
    check(
      failedList && !Array.isArray(failedList) && Array.isArray(failedList.candidates)
        && failedList.candidates.length === 0 && failedList.complete === false,
      "技能根读不到时 list() 必须返回 {candidates: [], complete: false}（防止空结果被缓存；实际："
        + JSON.stringify(failedList).slice(0, 200) + "）",
    );
  } finally {
    await rm(noSkillsRoot, { recursive: true, force: true });
  }

  // J7：YAML 行尾注释合法（yaml.safe_load 能读）。旧实现把 " # note" 当成标量的一部分，
  // 双引号闭合判定失败 -> 整条 frontmatter 非法 -> 技能被静默跳过。
  const commented = mod.parseSkillFile(
    "---\nname: video-studio\ndescription: \"hello: world\" # note\n---\n\nbody\n",
  );
  check(
    commented !== undefined && commented.description === "hello: world",
    "description 后带 YAML 行尾注释时必须能解析（实际：" + JSON.stringify(commented && commented.description) + "）",
  );
  const hashInside = mod.parseSkillFile(
    "---\nname: video-studio\ndescription: \"a#b\" # note\n---\n\nbody\n",
  );
  check(
    hashInside !== undefined && hashInside.description === "a#b",
    "引号内的 # 不是注释，必须原样保留（实际：" + JSON.stringify(hashInside && hashInside.description) + "）",
  );
  // J7b：坏 YAML 不得被手写解析器接受（与真实 YAML 解析器同口径）：
  // 裸标量里的撇号不是引号起点、双引号里未知转义非法、重复键有歧义、tab 缩进非法。
  const apostrophe = mod.parseSkillFile(
    "---\nname: video-studio\ndescription: Don't panic # trailing\n---\n\nbody\n",
  );
  check(
    apostrophe !== undefined && apostrophe.description === "Don't panic",
    "裸标量中的撇号不得被当成引号起点（实际：" + JSON.stringify(apostrophe && apostrophe.description) + "）",
  );
  for (const [yaml, why] of [
    ["---\nname: video-studio\ndescription: \"bad \\q escape\"\n---\n\nbody\n", "双引号未知转义"],
    ["---\nname: video-studio\ndescription: first\ndescription: second\n---\n\nbody\n", "重复键"],
    ["---\nname: video-studio\n\tdescription: tab-indented\n---\n\nbody\n", "tab 缩进"],
    ["---\nname: video-studio\ndescription: \"a\" trailing\n---\n\nbody\n", "闭合引号后有多余内容"],
  ]) {
    check(mod.parseSkillFile(yaml) === undefined, "非法 frontmatter 必须拒绝（" + why + "）");
  }

  // J8：get() 遇到失效 frontmatter 必须返回 undefined（官方契约），不能 throw——
  // 文件头写着"frontmatter 非法只告警、绝不抛错"，抛错会让一次编辑中的中间态打掉整个技能。
  const badRoot = await makeFixture();
  try {
    const badFile = join(badRoot, "bad-frontmatter.md");
    await writeFile(badFile, "---\nname: video-studio\n---\n\n正文\n", "utf8"); // 缺 description
    let threw = false;
    let got;
    try {
      got = await provider.get({ name: SKILL_NAME, locator: badFile }, {});
    } catch {
      threw = true;
    }
    check(!threw && got === undefined, "get() 遇到失效 frontmatter 必须返回 undefined，不能抛错");
  } finally {
    await rm(badRoot, { recursive: true, force: true });
  }

  // J9：孤儿引用的反向自检只认"引用形态"，不认正文里的独立英文词。旧实现用词边界正则，
  // references/audio.md 会被正文的 "audio" 一词蒙混成"已引用"，孤儿永远报不出来。
  const orphanRoot = await makeFixture();
  try {
    const skillDir = join(orphanRoot, "skills", SKILL_NAME);
    await mkdir(join(skillDir, "references"), { recursive: true });
    await writeFile(join(skillDir, "SKILL.md"),
      "---\nname: video-studio\ndescription: fixture\n---\n\n音轨由 audio 模块生成。\n", "utf8");
    await writeFile(join(skillDir, "references", "audio.md"), "参考。", "utf8");
    // 阳性对照：正文用 references/audio-variation.md 这种**同前缀**的引用形态点名另一个文件，
    // 不能因为前缀相同就把 audio.md 也当成已引用（正则必须整段匹配到文件名边界）。
    await writeFile(join(skillDir, "references", "audio-variation.md"), "参考。", "utf8");
    await writeFile(join(skillDir, "SKILL.md"),
      "---\nname: video-studio\ndescription: fixture\n---\n\n音轨由 audio 模块生成。"
        + "详见 [references/audio-variation.md](references/audio-variation.md)。\n", "utf8");
    const fixtureMod = await import(pathToFileURL(join(orphanRoot, "index.js")).href);
    const fixtureDiag = await fixtureMod.diagnose();
    check(
      fixtureDiag.orphanRefs.includes("references/audio.md"),
      "正文只出现独立英文词 audio 时，references/audio.md 仍必须报成孤儿（实际："
        + JSON.stringify(fixtureDiag.orphanRefs) + "）",
    );
    check(
      !fixtureDiag.orphanRefs.includes("references/audio-variation.md"),
      "正文以 references/ 路径点名时必须算已引用，不能误报孤儿（实际："
        + JSON.stringify(fixtureDiag.orphanRefs) + "）",
    );
  } finally {
    await rm(orphanRoot, { recursive: true, force: true });
  }

  // ---- diagnose()：一行诊断（P0-4） ----
  check(typeof mod.diagnose === "function", "入口必须导出 diagnose()（一行诊断入口）");
  const diag = await mod.diagnose();
  check(
    diag && diag.provider === SKILL_NAME && diag.healthy === true,
    "diagnose() 在真包上必须 healthy=true（实际：" + JSON.stringify({
      healthy: diag && diag.healthy,
      missing: diag && diag.missing,
      degraded: diag && diag.degraded,
      danglingRefs: diag && diag.danglingRefs && diag.danglingRefs.slice(0, 3),
    }) + "）",
  );
  check(typeof diag.catalogTokens === "number" && diag.catalogTokens > 0, "diagnose().catalogTokens 必须 > 0");

  console.log("PASS 插件入口：" + SKILL_NAME + " provider 注册成功 / list 1 个候选 / get " + definition.content.length
    + " 字 / 配置块只在追加段生效 + routing 三档渲染 / " + badConfigs.length + " 类非法配置全部报错（含 native 配置）/ list 形状与 get 契约回归 4 条 / "
    + "diagnose healthy=true（目录 " + diag.catalogTokens + " token）");
  return 0;
}

main().catch((error) => {
  console.error("FAIL 插件入口：" + (error && error.message ? error.message : String(error)));
  process.exitCode = 1;
});
