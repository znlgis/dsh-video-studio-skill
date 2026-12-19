/**
 * Sandbox-only component state-flow checks using a tiny React hook shim.
 * This is NOT browser rendering and does not replace real GUI verification.
 */
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFile } from "node:fs/promises";

const SOURCE = await readFile(new URL("../clients/workbench-client.js", import.meta.url), "utf8");
const PID = "a".repeat(24);
const FIXTURE_PROJECTS = { ok: true, projects: [{ id: PID, title: "样片", configured: true }], defaultId: PID, diagnostics: [] };
const FIXTURE_OVERVIEW = {
  schema: 1, ok: true, projectId: PID, title: "样片", generatedAt: "2026-01-01T00:00:00.000Z",
  summary: { verdict: "blocked", verdictLabel: "存在阻断项", reviewState: "scored-fail", reviewStateLabel: "评审不通过", reviewPassed: false, reviewRound: 2, reviewWeightedScore: 72.5, openBlocking: 1, issueCount: 2, gateCounts: { pass: 1, fail: 1, skipped: 0 }, evidenceState: "partial", evidenceOk: true, evidenceStale: false, evidenceErrors: 1, evidenceWarnings: 0, signoffPassed: 1, signoffTotal: 5, stageRecorded: 1, stageTotal: 15 },
  review: { state: "scored-fail", message: "第二轮不通过", weightedScore: 72.5 },
  evidence: { stale: false, message: "", visual: { foundFrames: 1, expectedFrames: 2 }, evidence: [{ id: "EV-0001", level: "error", code: "GATE_FAIL:G2", message: "响度超标", scene: "S001", timecode: "00:01.2" }] },
  gates: { source: "gates.json", match: true, items: [{ id: "G2", title: "声音", status: "fail", detail: "响度超标" }] },
  signoff: [{ id: "style", status: "pass", detail: "已签" }],
  stages: [{ id: "style", atText: "2026-01-01 00:00:00", outputs: ["style.json"] }],
  diagnostics: [],
  issues: [
    { id: "V1", severity: "MAJOR", status: "OPEN", origin: "ledger", blocking: true, evidence: "字幕遮挡主体", ownerStage: "visual", evidenceImages: [{ path: "work/review/frames/f001.png", label: "场景 S001 · 00:01.2", url: "/api/video-studio/workbench/asset?id=" + PID + "&path=work%2Freview%2Fframes%2Ff001.png" }] },
    { id: "V2", severity: "MINOR", status: "OPEN", origin: "receipt", blocking: false, evidence: "轻微噪声", evidenceImages: [{ path: "work/review/_sheet.png", label: "联系表（未精确定位到该问题）", url: "/api/video-studio/workbench/asset?id=" + PID + "&path=work%2Freview%2F_sheet.png", fallback: true }] },
  ],
};

function sleep(ms = 0) { return new Promise((resolve) => setTimeout(resolve, ms)); }

async function mount(fetchImpl) {
  let captured;
  const requests = [];
  const fetchMock = async (url, options) => { requests.push({ url, options }); return fetchImpl(url, options); };
  vm.runInNewContext(SOURCE, { window: { __ModuleLoader__: { load(entry) { captured = entry; } } }, console, AbortController, fetch: fetchMock }, { filename: "clients/workbench-client.js" });
  const Fragment = Symbol("Fragment");
  const instances = new Map();
  let current = null; let pending = false; let rootNode = null; let effectQueue = []; let lastTree = null;
  function schedule() { if (pending) return; pending = true; queueMicrotask(() => { pending = false; try { rerender(); } catch (error) { pendingError = error; } }); }
  let pendingError = null;
  const React = {
    Fragment,
    createElement(type, props, ...children) { return { type, props: props || {}, children: children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false) }; },
    useState(init) {
      if (!current) throw new Error("useState outside render");
      const inst = current; const i = inst.cursor++;
      if (!(i in inst.hooks)) inst.hooks[i] = typeof init === "function" ? init() : init;
      return [inst.hooks[i], (value) => { const next = typeof value === "function" ? value(inst.hooks[i]) : value; if (!Object.is(next, inst.hooks[i])) { inst.hooks[i] = next; schedule(); } }];
    },
    useEffect(fn, deps) {
      if (!current) throw new Error("useEffect outside render");
      const inst = current; const i = inst.cursor++;
      const prev = inst.effects[i];
      const changed = !prev || !deps || !prev.deps || deps.length !== prev.deps.length || deps.some((d, k) => !Object.is(d, prev.deps[k]));
      if (changed) { inst.effects[i] = { deps, fn, cleanup: prev && prev.cleanup }; effectQueue.push({ inst, i }); }
    },
  };
  const plugin = captured.factory(() => React);
  let mainComponent;
  plugin.apply({ get() { return undefined; }, slots: { inject(name, cb) { cb(); }, register(options, component) { if (options.name === "main") mainComponent = component; return null; } } });
  const tree = mainComponent({});
  const output = { type: tree.type, props: tree.props || {}, children: [] }; // h(ReviewWorkbench, {...}) element

  function renderNode(node, path) {
    if (node === null || node === undefined || node === false || node === true) return node;
    if (typeof node === "string" || typeof node === "number") return node;
    if (Array.isArray(node)) return node.map((child, i) => renderNode(child, path + "/" + i));
    if (node.type === Fragment) return node.children.flatMap((child, i) => renderNode(child, path + "/" + i));
    if (typeof node.type === "string") return { type: node.type, props: node.props, children: node.children.flatMap((child, i) => renderNode(child, path + "/" + i)) };
    if (typeof node.type !== "function") throw new Error("unexpected element type " + String(node.type) + " node=" + JSON.stringify(node, (k, v) => typeof v === "symbol" ? "SYMBOL" : v).slice(0, 500));
    let inst = instances.get(path);
    if (!inst) { inst = { hooks: [], effects: [], cursor: 0 }; instances.set(path, inst); }
    inst.cursor = 0;
    current = inst;
    let out; try { out = node.type({ ...node.props, children: node.children }); } finally { current = null; }
    return renderNode(out, path + "/out");
  }
  function runEffects() {
    while (effectQueue.length > 0) {
      const q = effectQueue.shift();
      const effect = q.inst.effects[q.i];
      if (q.inst.effects[q.i] !== effect) continue;
      if (typeof effect.cleanup === "function") { try { effect.cleanup(); } catch { /* ignore */ } }
      effect.cleanup = effect.fn();
    }
  }
  function rerender() { lastTree = renderNode(output, "root"); runEffects(); if (pendingError) throw pendingError; }
  rerender();
  for (let i = 0; i < 12; i++) { await sleep(0); }
  if (pendingError) throw pendingError;
  function textOf(node) {
    if (node === null || node === undefined || node === false || typeof node === "boolean") return "";
    if (typeof node === "string" || typeof node === "number") return String(node);
    if (Array.isArray(node)) return node.map(textOf).join(" ");
    if (node.type === "style") return "";
    return (node.children || []).map(textOf).join(" ");
  }
  function find(node, pred, out = []) {
    if (!node || typeof node !== "object") return out;
    if (Array.isArray(node)) { for (const child of node) find(child, pred, out); return out; }
    if (pred(node)) out.push(node);
    for (const child of node.children || []) find(child, pred, out);
    return out;
  }
  return {
    requests,
    get tree() { return lastTree; },
    get text() { return textOf(lastTree); },
    find(pred) { return find(lastTree, pred); },
    async click(pred, label) { const found = find(lastTree, pred); assert.equal(found.length, 1, "expected one clickable for " + label); found[0].props.onClick({ target: {}, preventDefault() {} }); for (let i = 0; i < 12; i++) await sleep(0); if (pendingError) throw pendingError; },
  };
}

const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

test("sandbox render: loads projects and overview, shows blocking issue with linked evidence image, and switches issues", async () => {
  const ui = await mount(async (url) => url.startsWith("/api/video-studio/workbench/projects") ? json(FIXTURE_PROJECTS) : json(FIXTURE_OVERVIEW));
  assert.equal(ui.requests.length, 2);
  assert.ok(ui.requests[0].url === "/api/video-studio/workbench/projects");
  assert.match(ui.requests[1].url, new RegExp("/api/video-studio/workbench/overview\\?id=" + PID));
  assert.equal(ui.requests[0].options.credentials, "same-origin");
  const text = ui.text;
  for (const expected of ["审片工作台", "存在阻断项", "审片通过不等于交付签核", "阻断项", "第二轮不通过", "问题清单（2）", "字幕遮挡主体", "场景 S001 · 00:01.2", "style", "G2", "响度超标", "GATE_FAIL:G2", "只读视图"]) {
    assert.ok(text.includes(expected), "missing rendered text: " + expected + " in " + text.slice(0, 1200));
  }
  const images = ui.find((n) => n.type === "img");
  assert.equal(images.length, 1);
  assert.equal(images[0].props.src, FIXTURE_OVERVIEW.issues[0].evidenceImages[0].url);
  const links = ui.find((n) => n.type === "a");
  assert.equal(links.length, 1); assert.equal(links[0].props.rel, "noopener noreferrer");
  // Click the second issue and verify the viewer swaps to the fallback sheet.
  await ui.click((n) => n.type === "button" && (n.props.className || "").includes("vswb-issue") && n.children.some((c) => JSON.stringify(c).includes("V2")) === false ? false : n.type === "button" && (n.props.className || "").includes("vswb-issue") && JSON.stringify(n).includes("V2"), "V2 issue");
  assert.ok(ui.text.includes("轻微噪声"));
  const afterImages = ui.find((n) => n.type === "img");
  assert.equal(afterImages[0].props.src, FIXTURE_OVERVIEW.issues[1].evidenceImages[0].url);
  const refresh = ui.find((n) => n.type === "button" && n.props.className === "vswb-control vswb-primary");
  assert.equal(refresh.length, 1);
  await ui.click((n) => n.type === "button" && n.props.className === "vswb-control vswb-primary", "refresh");
  assert.equal(ui.requests.length, 4, "refresh reloads projects and overview");
});

test("sandbox render: empty project list shows clear configuration guidance", async () => {
  const ui = await mount(async () => json({ ok: true, projects: [], defaultId: null, diagnostics: [] }));
  assert.equal(ui.requests.length, 1);
  assert.ok(ui.text.includes("还没有发现可查看的视频工程"));
  assert.ok(ui.text.includes("native.projectRoot"));
  assert.equal(ui.find((n) => n.type === "img").length, 0);
});

test("sandbox render: unauthorized project list surfaces the login message instead of a fake empty state", async () => {
  const ui = await mount(async () => json({ message: "no" }, 401));
  assert.ok(ui.text.includes("工程列表读取失败"));
  assert.ok(ui.text.includes("登录已失效"));
});

test("sandbox render: overview JSON error shows retry without crashing", async () => {
  const ui = await mount(async (url) => url.startsWith("/api/video-studio/workbench/projects") ? json(FIXTURE_PROJECTS) : json({ ok: false, message: "审查脚本超时" }, 500));
  assert.ok(ui.text.includes("审片概览读取失败：审查脚本超时"));
  assert.ok(ui.text.includes("重试"));
});
