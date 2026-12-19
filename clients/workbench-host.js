/**
 * Read-only Host half of the video review workbench.
 *
 * Routes are registered on DSH's own webServer (default `auth: required`),
 * only answer GET/HEAD through `resource`, and never accept filesystem paths
 * from the browser. Projects are discovered from the explicit native config
 * projectRoot plus the Host's workspaceRegistry; a project id is an opaque
 * hash re-resolved on every request. Image requests are limited to an
 * allow-list under <project>/work/review (sheet or frames/<file>), must have a
 * sniff-matched raster format, and are rejected when their realpath escapes
 * the review directory. The browser only builds URLs from snapshot paths.
 */

import { createHash } from "node:crypto";
import { readFile, realpath, stat } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { getService, resolveNativeOptions, runManagedProcess } from "../providers/native-entry.js";
import {
  WORKBENCH_API, WORKBENCH_SCHEMA, PROJECT_ID_RE, MAX_ASSET_BYTES, MAX_JSON_BYTES, MAX_ISSUES,
  MAX_SCENES, GATE_ORDER, REVIEW_STATE_LABEL, canonicalPath, isInsideRoot, safeImageRel, sniffImage,
  summarizeEvidence, normalizeEvidence, normalizeScenes, normalizeGateItems, countGateStatuses, mergeIssues,
} from "./workbench-core.js";

export { WORKBENCH_API, WORKBENCH_SCHEMA } from "./workbench-core.js";
export const WORKBENCH_ROUTE_PATHS = Object.freeze(Object.values(WORKBENCH_API));

const PACKAGE_ROOT = fileURLToPath(new URL("../", import.meta.url));
const SCRIPTS_DIR = join(PACKAGE_ROOT, "skills", "video-studio", "scripts");
const MARKER_FILES = Object.freeze([
  "film.json", "work/gates.json", "work/manifest.json", "work/issues.json",
  "work/review/EVIDENCE.json", "work/review/REVIEW.json", "work/review/SCORE.json",
  "work/review/PACKET.md", "work/review/packet.json",
]);
const STAGE_ORDER = Object.freeze([
  "style", "tts", "layout", "cues", "score", "beats", "editlist", "jianying",
  "sfx", "audio", "frames", "mux", "qa", "stills", "review",
]);
const REVIEW_SCORE_CODES_MAX = 40;

function errorMessage(error) {
  if (error && typeof error === "object" && typeof error.code === "string") return error.code + ": " + String(error.message || "");
  return String(error && error.message ? error.message : error);
}
function str(v) { return typeof v === "string" ? v : ""; }
function arr(v) { return Array.isArray(v) ? v : []; }
function clip(v, n = 600) { const s = String(v == null ? "" : v); return s.length > n ? s.slice(0, n - 1) + "…" : s; }

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff" },
  });
}
function fail(status, code, message) { return jsonResponse({ schema: WORKBENCH_SCHEMA, ok: false, code, message }, status); }

function projectIdOf(canonical) {
  return createHash("sha256").update(canonicalPath(canonical)).digest("hex").slice(0, 24);
}

async function inspectCandidate(candidatePath, source, configured) {
  let real;
  try { real = await realpath(candidatePath); } catch { return { missing: true }; }
  let st;
  try { st = await stat(real); } catch { return { missing: true }; }
  if (!st.isDirectory()) return { missing: true };
  const markers = [];
  let latestMtime = 0;
  for (const rel of MARKER_FILES) {
    try {
      const mst = await stat(join(real, rel));
      if (mst.isFile()) { markers.push(rel); if (mst.mtimeMs > latestMtime) latestMtime = mst.mtimeMs; }
    } catch { /* absent marker is normal */ }
  }
  if (!configured && markers.length === 0) return { missing: false, ignored: true };
  const canonical = canonicalPath(real);
  return {
    id: projectIdOf(canonical), root: real, canonical, source, configured,
    title: real.split(/[\\/]/).filter(Boolean).pop() || real, markers, activityAt: latestMtime,
  };
}

/** Discover projects without exposing directory paths in the API payload. */
export async function discoverProjects(options = {}, ctx) {
  const diagnostics = [];
  const candidates = [];
  if (options.projectRoot) candidates.push({ path: options.projectRoot, source: "config", configured: true });
  const registry = getService(ctx, "workspaceRegistry");
  if (registry && typeof registry.list === "function") {
    try {
      for (const ws of registry.list() || []) {
        if (ws && typeof ws.path === "string" && ws.path) candidates.push({ path: ws.path, source: "workspace", configured: false });
      }
    } catch (error) { diagnostics.push({ code: "workspace_registry_unavailable", message: clip(errorMessage(error), 240) }); }
  } else {
    diagnostics.push({ code: "workspace_registry_optional_absent", message: "未发现 workspaceRegistry；仅使用显式配置的 projectRoot。" });
  }
  const byCanonical = new Map();
  let configFound = false;
  for (const candidate of candidates) {
    let info;
    try { info = await inspectCandidate(candidate.path, candidate.source, candidate.configured); }
    catch (error) { diagnostics.push({ code: "project_probe_failed", message: clip(errorMessage(error), 240) }); continue; }
    if (info.configured && info.root) configFound = true;
    if (!info.root) continue;
    const prev = byCanonical.get(info.canonical);
    if (prev) { if (info.configured) { prev.configured = true; prev.source = "config"; prev.markers = [...new Set([...prev.markers, ...info.markers])]; } continue; }
    byCanonical.set(info.canonical, info);
  }
  if (options.projectRoot && !configFound) {
    diagnostics.push({ code: "project_root_unavailable", message: "配置的 native.projectRoot 不存在或不是可读目录。" });
  }
  const projects = [...byCanonical.values()].map((p) => ({
    id: p.id, title: p.title, source: p.source, configured: p.configured, markers: p.markers.slice(), activityAt: p.activityAt || null,
  }));
  projects.sort((a, b) => (Number(b.configured) - Number(a.configured)) || ((b.activityAt || 0) - (a.activityAt || 0)) || a.title.localeCompare(b.title));
  const defaultProject = projects.find((p) => p.configured) || projects[0];
  return { projects, entries: [...byCanonical.values()], defaultId: defaultProject ? defaultProject.id : null, diagnostics };
}

export async function resolveProjectById(id, options = {}, ctx) {
  if (typeof id !== "string" || !PROJECT_ID_RE.test(id)) return { error: "invalid_project_id" };
  const found = await discoverProjects(options, ctx);
  return found.entries.find((p) => p.id === id) || { error: "project_not_found" };
}

async function readJsonInProject(rootReal, rel, fs = {}) {
  const realpathFn = fs.realpath || realpath;
  const statFn = fs.stat || stat;
  const readFileFn = fs.readFile || readFile;
  if (!rel || rel.includes("..") || /^[\\/]/.test(rel) || rel.includes(":") || /[\\]/.test(rel)) return { status: "rejected", message: "unsafe relative path" };
  const rootCanonical = canonicalPath(rootReal);
  let target;
  try { target = await realpathFn(join(rootReal, rel)); }
  catch (error) { return { status: error && error.code === "ENOENT" ? "missing" : "unreadable", message: clip(errorMessage(error), 240) }; }
  if (!isInsideRoot(rootCanonical, canonicalPath(target))) return { status: "outside", message: "resolved outside project root" };
  let st;
  try { st = await statFn(target); } catch (error) { return { status: "unreadable", message: clip(errorMessage(error), 240) }; }
  if (!st.isFile()) return { status: "unreadable", message: "not a regular file" };
  if (st.size > MAX_JSON_BYTES) return { status: "too_large", message: "state file exceeds 2 MiB" };
  let text;
  try { text = await readFileFn(target, "utf8"); } catch (error) { return { status: "unreadable", message: clip(errorMessage(error), 240) }; }
  try { return { status: "ok", value: JSON.parse(text) }; }
  catch (error) { return { status: "invalid", message: "invalid JSON: " + clip(errorMessage(error), 160) }; }
}

async function runWorkbenchScript(scriptName, args, root, options, deps) {
  const scriptPath = join(SCRIPTS_DIR, scriptName);
  const timeoutMs = Math.min(60000, Math.max(3000, Number(options.timeoutMs) || 20000));
  const runner = typeof deps.runner === "function" ? deps.runner : runManagedProcess;
  let res;
  try {
    res = await runner({
      command: options.python || "python", args: [scriptPath, ...args], cwd: root,
      timeoutMs, maxStdoutBytes: 4 * 1024 * 1024, maxStderrBytes: 32 * 1024,
    });
  } catch (error) { return { ok: false, code: "runner_error", message: clip(errorMessage(error), 400) }; }
  res = res || {};
  const base = { exitCode: res.exitCode ?? null, durationMs: typeof res.durationMs === "number" ? res.durationMs : null };
  if (res.spawnError) return { ok: false, code: res.spawnError.code === "ENOENT" ? "python_unavailable" : "spawn_failed", message: res.spawnError.code === "ENOENT" ? "无法启动 Python（命令不存在）：请配置 native.python" : "无法启动审查脚本：" + clip(res.spawnError.message, 300), ...base };
  if (res.timedOut) return { ok: false, code: "timeout", message: "审查脚本超时（" + timeoutMs + " ms）已终止", ...base };
  if (res.aborted) return { ok: false, code: "aborted", message: "审查请求已取消", ...base };
  if (res.outputLimitExceeded) return { ok: false, code: "output_limit", message: "审查脚本输出超过上限，已终止", ...base };
  let payload;
  try { payload = JSON.parse(String(res.stdout || "").trim()); } catch { payload = undefined; }
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return { ok: false, code: "bad_output", message: "审查脚本没有返回合法 JSON 对象（退出码 " + String(res.exitCode ?? "null") + "）", stderrTail: clip(res.stderr, 400), ...base };
  }
  return { ok: true, payload, exitCode: res.exitCode ?? null, durationMs: base.durationMs };
}

function reviewUnavailable(code, message) {
  return { schema: 1, kind: "video-studio.reviewloop", ok: false, state: "unavailable", stale: false, round: null,
    binding: { bundleSha256: null, contentHash: null, matches: null },
    review: { present: false, template: false, passed: false, weightedScore: null, problems: 0 },
    ledger: { present: false, total: 0, openCritical: 0, openMajor: 0, openBlocking: 0, carriedForward: [], error: null },
    project: { work: "work", reviewDir: "work/review", receipt: null, score: null, ledger: null },
    codes: [], warnings: [], next: { step: "", reason: "", command: "" }, message, error: code };
}
function evidenceUnavailable(code, message) {
  return { schema: 1, kind: "video-studio.evidence", ok: false, state: "missing", stale: false, title: "",
    message, hint: "", generatedAt: null, fingerprint: null, contentHash: "", changedSources: [], staleHints: [],
    counts: { error: 0, warning: 0, skipped: 0, total: 0 }, gateCounts: { pass: 0, fail: 0, skipped: 0 },
    visual: { status: "missing", foundFrames: 0, expectedFrames: 0, sheet: { exists: false, path: null } },
    scenes: [], evidence: [], gates: [], error: code };
}

function summarizeReview(payload) {
  const p = payload && typeof payload === "object" ? payload : {};
  const r = p.review && typeof p.review === "object" ? p.review : {};
  const l = p.ledger && typeof p.ledger === "object" ? p.ledger : {};
  const n = p.next && typeof p.next === "object" ? p.next : {};
  const state = str(p.state) || "unavailable";
  const stale = p.stale === true || state === "stale";
  const reviewPassed = state === "scored-pass" && r.passed === true && !stale;
  return {
    ok: p.ok === true, state, stateLabel: REVIEW_STATE_LABEL[state] || state, stale, round: Number.isInteger(p.round) ? p.round : null,
    present: r.present === true, template: r.template === true, passed: reviewPassed, weightedScore: finiteOrNull(r.weightedScore), problems: Number.isFinite(r.problems) ? r.problems : 0,
    binding: { bundleSha256: p.binding && typeof p.binding.bundleSha256 === "string" ? p.binding.bundleSha256 : null, contentHash: p.binding && typeof p.binding.contentHash === "string" ? p.binding.contentHash : null, matches: p.binding && p.binding.matches === true ? true : p.binding && p.binding.matches === false ? false : null },
    message: clip(p.message, 600), codes: arr(p.codes).slice(0, 30).map(String), warnings: arr(p.warnings).slice(0, 30).map(String),
    ledger: { present: l.present === true, total: Number(l.total) || 0, openCritical: Number(l.openCritical) || 0, openMajor: Number(l.openMajor) || 0, openBlocking: Number(l.openBlocking) || 0, carriedForward: arr(l.carriedForward).slice(0, 100).map(String), error: l.error ? clip(l.error, 240) : null },
    next: { step: str(n.step), reason: clip(n.reason, 400), command: clip(n.command, 400) },
    project: { work: str(p.project && p.project.work), reviewDir: str(p.project && p.project.reviewDir), receipt: str(p.project && p.project.receipt) || null, score: str(p.project && p.project.score) || null, ledger: str(p.project && p.project.ledger) || null },
  };
}

function publicStageRows(manifest) {
  const stages = manifest && typeof manifest.stages === "object" && manifest.stages ? manifest.stages : {};
  const seen = new Set();
  const rows = [];
  for (const id of STAGE_ORDER) {
    const rec = stages[id];
    if (!rec || typeof rec !== "object") continue;
    seen.add(id);
    rows.push({ id, status: "recorded", at: finiteOrNull(rec.at), atText: str(rec.atText), outputs: Object.keys(rec.outputs || {}).slice(0, 20) });
  }
  for (const id of Object.keys(stages)) {
    if (seen.has(id) || !stages[id] || typeof stages[id] !== "object") continue;
    const rec = stages[id];
    rows.push({ id, status: "recorded", at: finiteOrNull(rec.at), atText: str(rec.atText), outputs: Object.keys(rec.outputs || {}).slice(0, 20) });
  }
  return rows;
}

function signoffRows(doc, gates) {
  const signed = doc && typeof doc === "object" && doc.signed && typeof doc.signed === "object" ? doc.signed : {};
  const currentHash = gates && typeof gates.contentHash === "string" ? gates.contentHash : "";
  return GATE_ORDER.map((gid) => {
    const rec = signed[gid] && typeof signed[gid] === "object" ? signed[gid] : null;
    if (!rec) return { id: gid, status: "skipped", detail: "未签核" };
    if (str(rec.verdict) !== "approved") return { id: gid, status: "fail", detail: "已记录否决" };
    const recHash = str(rec.contentHash);
    if (!recHash || !currentHash) return { id: gid, status: "skipped", detail: "签核未绑定当前内容" };
    if (recHash !== currentHash) return { id: gid, status: "stale", detail: "内容已变化，签核已失效" };
    return { id: gid, status: "pass", detail: "已签", atText: str(rec.atText), by: clip(rec.by, 80) };
  });
}

function attachImages(root, issues, evidenceSnapshot) {
  const sheet = safeImageRel(evidenceSnapshot?.visual?.sheet?.path)?.rel || null;
  const sceneById = new Map();
  for (const scene of arr(evidenceSnapshot && evidenceSnapshot.scenes)) {
    if (scene && typeof scene.id === "string") sceneById.set(scene.id, scene);
  }
  const imagesForScene = (sen) => arr(sen.marks).map((m) => safeImageRel(m && m.path)).filter(Boolean).map((p) => p.rel);
  const basenameToPaths = new Map();
  for (const scene of sceneById.values()) {
    for (const rel of imagesForScene(scene)) {
      const base = rel.slice(rel.lastIndexOf("/") + 1);
      if (!basenameToPaths.has(base)) basenameToPaths.set(base, []);
      basenameToPaths.get(base).push(rel);
    }
  }
  const dedupe = (list) => [...new Set(list)].slice(0, 8);
  for (const issue of issues) {
    const found = [];
    const labels = new Map();
    const addScene = (sceneId) => {
      const s = sceneById.get(sceneId);
      if (!s) return;
      for (const p of imagesForScene(s)) { found.push(p); if (!labels.has(p)) labels.set(p, "场景 " + sceneId + (s.timecode ? " · " + s.timecode : "")); }
    };
    if (issue.scene && sceneById.has(issue.scene)) addScene(issue.scene);
    const haystack = [issue.id, issue.evidence, issue.message, issue.code, issue.dimension, issue.title].filter((v) => typeof v === "string").join(" ");
    const pathHit = haystack.match(/work\/review\/(?:frames\/[A-Za-z0-9_.-]+|_sheet\.png)/g) || [];
    for (const p of pathHit) { const safe = safeImageRel(p); if (safe) { found.push(safe.rel); if (!labels.has(safe.rel)) labels.set(safe.rel, safe.rel === sheet ? "联系表" : "证据引用"); } }
    for (const base of basenameToPaths.keys()) {
      if (base.length < 5 || !haystack.includes(base)) continue;
      for (const rel of basenameToPaths.get(base)) if (!labels.has(rel)) { found.push(rel); labels.set(rel, "证据引用 · " + base); }
    }
    if (/\b_sheet\.png\b/.test(haystack) && sheet) { found.push(sheet); if (!labels.has(sheet)) labels.set(sheet, "联系表"); }
    for (const sceneId of sceneById.keys()) {
      if (haystack.includes(sceneId) && sceneId.length >= 2) addScene(sceneId);
    }
    const finalList = dedupe(found);
    issue.evidenceImages = finalList.map((p) => ({ path: p, label: labels.get(p) || (p === sheet ? "联系表" : "证据帧"), url: assetUrl(issue._projectId, p), isSheet: p === sheet }));
    if (issue.evidenceImages.length === 0 && sheet) {
      issue.evidenceImages.push({ path: sheet, label: "联系表（未精确定位到该问题）", url: assetUrl(issue._projectId, sheet), isSheet: true, fallback: true });
    }
  }
}
function assetUrl(projectId, rel) { return WORKBENCH_API.asset + "?id=" + encodeURIComponent(projectId) + "&path=" + encodeURIComponent(rel); }

/** Aggregate the read-only states for one validated project. */
export async function buildOverview(project, options = {}, deps = {}, ctx) {
  const root = project.root;
  const runner = deps.runner;
  const statusJob = runWorkbenchScript("reviewloop.py", ["status", "--work", "work", "--json"], root, options, { ...deps, runner });
  const evidenceJob = runWorkbenchScript("evidencepack.py", ["query", "--work", "work", "--json"], root, options, { ...deps, runner });
  const fileNames = { review: "work/review/REVIEW.json", score: "work/review/SCORE.json", evidence: "work/review/EVIDENCE.json", issues: "work/issues.json", manifest: "work/manifest.json", gates: "work/gates.json", signoff: "work/signoff.json" };
  const [statusRes, evidenceRes, ...files] = await Promise.all([
    statusJob, evidenceJob, ...Object.values(fileNames).map((rel) => readJsonInProject(root, rel, deps.fs)),
  ]);
  const file = Object.fromEntries(Object.keys(fileNames).map((k, i) => [k, files[i]]));
  const reviewPayload = statusRes.ok ? statusRes.payload : reviewUnavailable(statusRes.code || "review_unavailable", statusRes.message || "评审状态不可用");
  const rawEvidence = evidenceRes.ok ? evidenceRes.payload : evidenceUnavailable(evidenceRes.code || "evidence_unavailable", evidenceRes.message || "证据包状态不可用");
  const evidenceSummary = summarizeEvidence(rawEvidence);
  const review = summarizeReview(reviewPayload);
  if (!evidenceRes.ok) evidenceSummary.error = evidenceRes.code || "evidence_unavailable";

  const receipt = file.review.status === "ok" && file.review.value && typeof file.review.value === "object" ? file.review.value : {};
  const score = file.score.status === "ok" && file.score.value && typeof file.score.value === "object" ? file.score.value : {};
  const ledgerDoc = file.issues.status === "ok" && file.issues.value && typeof file.issues.value === "object" ? file.issues.value : {};
  const manifest = file.manifest.status === "ok" && file.manifest.value && typeof file.manifest.value === "object" ? file.manifest.value : {};
  const gatesDoc = file.gates.status === "ok" && file.gates.value && typeof file.gates.value === "object" ? file.gates.value : {};
  const signoffDoc = file.signoff.status === "ok" && file.signoff.value && typeof file.signoff.value === "object" ? file.signoff.value : {};

  const scoreNested = score.score && typeof score.score === "object" ? score.score : {};
  const blockingIds = arr(score.blocking_issue_ids).length ? score.blocking_issue_ids : arr(scoreNested.blocking_issue_ids);
  const issues = mergeIssues({ receiptIssues: arr(receipt.issues), ledgerIssues: arr(ledgerDoc.issues), blockingIds }, MAX_ISSUES);
  const evidenceRows = normalizeEvidence(rawEvidence.evidence, 500);
  for (const ev of evidenceRows) {
    if (ev.level !== "error" && ev.level !== "warning") continue;
    if (issues.length >= MAX_ISSUES) break;
    issues.push({ id: "evidence:" + ev.id, severity: ev.level === "error" ? "MAJOR" : "MINOR", status: "OPEN", dimension: ev.source, ownerStage: "", revision: null, fixRevision: null, evidence: clip((ev.code ? "[" + ev.code + "] " : "") + ev.message, 1200), origin: "evidence", blockingByScore: false, blocking: ev.level === "error", scene: ev.scene, evidenceCode: ev.code, evidenceLevel: ev.level, evidenceTimecode: ev.timecode });
  }
  for (const [i, code] of arr(score.codes).slice(0, REVIEW_SCORE_CODES_MAX).entries()) {
    if (issues.length >= MAX_ISSUES) break;
    const text = typeof code === "string" ? code : clip(code && (code.code || code.message) || JSON.stringify(code), 400);
    issues.push({ id: "score:" + String(i + 1), severity: "CRITICAL", status: "OPEN", dimension: "delivery", ownerStage: "", revision: null, fixRevision: null, evidence: text, origin: "score", blockingByScore: true, blocking: true, scene: null });
  }
  issues.sort((a, b) => (Number(b.blocking) - Number(a.blocking)) || ((SEVERITY_RANK_LOCAL[b.severity] || 0) - (SEVERITY_RANK_LOCAL[a.severity] || 0)) || a.id.localeCompare(b.id));
  for (const issue of issues) issue._projectId = project.id;
  attachImages(root, issues, rawEvidence);
  for (const issue of issues) delete issue._projectId;

  let gateRows = normalizeGateItems(gatesDoc.items);
  let gateCounts = countGateStatuses(gateRows);
  let gateSource = "gates.json";
  if (gateRows.length === 0 && arr(rawEvidence.gates).length > 0) {
    gateRows = normalizeGateItems(rawEvidence.gates); gateSource = "evidence"; gateCounts = summarizeEvidence(rawEvidence).gateCounts;
  } else if (gateRows.length === 0) { gateSource = "none"; gateCounts = summarizeEvidence(rawEvidence).gateCounts; }
  const evidenceGateCounts = summarizeEvidence(rawEvidence).gateCounts;
  const gates = {
    items: gateRows, counts: gateCounts, source: gateSource,
    evidenceCounts: evidenceGateCounts, gatesHash: str(gatesDoc.contentHash) || null, evidenceHash: str(rawEvidence.contentHash) || null,
    match: str(gatesDoc.contentHash) && str(rawEvidence.contentHash) ? str(gatesDoc.contentHash) === str(rawEvidence.contentHash) : null,
    bypassed: arr(gatesDoc.bypassed).slice(0, 20).map((x) => ({ what: clip(x && x.what, 160), why: clip(x && x.why, 240) })),
  };
  const signoff = signoffRows(signoffDoc, gatesDoc);
  const stages = publicStageRows(manifest);
  const openBlocking = issues.filter((i) => i.blocking).length;
  const gateFail = gateCounts.fail;
  const hasError = issues.some((i) => i.origin === "evidence" && i.evidenceLevel === "error");
  let verdict = "pending";
  if (review.state === "stale") verdict = "stale";
  else if (review.state === "scored-fail" || openBlocking > 0 || gateFail > 0) verdict = "blocked";
  else if (review.passed) verdict = "passed";
  else if (hasError) verdict = "blocked";
  const verdictLabel = { passed: "审片通过（不代表交付签核）", blocked: "存在阻断项", pending: "待评审 / 尚无结论", stale: "材料已变，结论过期" }[verdict];
  const diagnostics = [];
  for (const [key, res] of Object.entries(file)) {
    if (["missing"].includes(res.status)) continue;
    if (res.status !== "ok") diagnostics.push({ code: "state_file_" + res.status, message: key + ": " + clip(res.message || res.status, 200) });
  }
  if (review.error) diagnostics.push({ code: review.error, message: review.message || "评审状态不可用" });
  if (evidenceSummary.error && evidenceSummary.error !== "not_found") diagnostics.push({ code: evidenceSummary.error, message: "证据包状态不可用" });
  if (evidenceSummary.stale) diagnostics.push({ code: "evidence_stale", message: "证据包已过期：" + (evidenceSummary.message || "源文件与生成时不一致") });
  return {
    schema: WORKBENCH_SCHEMA, ok: true, projectId: project.id, title: project.title, generatedAt: new Date().toISOString(),
    summary: {
      verdict, verdictLabel, reviewState: review.state, reviewStateLabel: review.stateLabel, reviewPassed: review.passed,
      reviewRound: review.round, reviewWeightedScore: review.weightedScore,
      openBlocking, issueCount: issues.length, gateCounts, evidenceState: evidenceSummary.state, evidenceOk: evidenceSummary.ok,
      evidenceStale: evidenceSummary.stale, evidenceErrors: evidenceSummary.counts.error, evidenceWarnings: evidenceSummary.counts.warning,
      signoffPassed: signoff.filter((s) => s.status === "pass").length, signoffTotal: signoff.length,
      stageRecorded: stages.length, stageTotal: STAGE_ORDER.length,
    },
    review, evidence: { ...evidenceSummary, evidence: evidenceRows, scenes: normalizeScenes(rawEvidence.scenes, MAX_SCENES) },
    issues, gates, signoff, stages,
    ledger: { present: file.issues.status === "ok", path: "work/issues.json", count: arr(ledgerDoc.issues).length, error: file.issues.status === "ok" ? null : file.issues.status === "missing" ? null : clip(file.issues.message || file.issues.status, 240) },
    diagnostics,
  };
}
const SEVERITY_RANK_LOCAL = { CRITICAL: 3, MAJOR: 2, MINOR: 1 };
function finiteOrNull(v) { return typeof v === "number" && Number.isFinite(v) ? v : null; }

/** Resolve and read one allow-listed evidence image for a validated project. */
export async function readEvidenceAsset(project, rel, options = {}, ctx) {
  const safe = safeImageRel(rel);
  if (!safe) return { ok: false, status: 400, code: "invalid_asset_path", message: "仅允许评审联系表或 work/review/frames 下的图片" };
  const reviewRoot = join(project.root, "work", "review");
  let reviewReal; try { reviewReal = await realpath(reviewRoot); } catch { return { ok: false, status: 404, code: "asset_missing", message: "评审目录不存在" }; }
  let target; try { target = await realpath(join(project.root, safe.rel)); } catch { return { ok: false, status: 404, code: "asset_missing", message: "证据图片不存在" }; }
  if (!isInsideRoot(canonicalPath(reviewReal), canonicalPath(target))) return { ok: false, status: 403, code: "asset_outside_review", message: "图片不在评审目录内" };
  let st; try { st = await stat(target); } catch { return { ok: false, status: 404, code: "asset_missing", message: "证据图片不存在" }; }
  if (!st.isFile()) return { ok: false, status: 404, code: "asset_missing", message: "不是文件" };
  if (st.size <= 0 || st.size > MAX_ASSET_BYTES) return { ok: false, status: 413, code: "asset_too_large", message: "证据图片为空或超过 16 MiB 上限" };
  let bytes; try { bytes = await readFile(target); } catch { return { ok: false, status: 500, code: "asset_unreadable", message: "证据图片读取失败" }; }
  const sniffed = sniffImage(bytes);
  if (sniffed !== safe.mime) return { ok: false, status: 415, code: "asset_type_mismatch", message: "文件内容与允许的图片类型不符" };
  return { ok: true, status: 200, mime: sniffed, bytes };
}

async function handleResource(request, ctx, config, deps) {
  let url;
  try { url = new URL(request.url); } catch { return fail(400, "bad_url", "无效请求地址"); }
  const options = deps.options || resolveWorkbenchOptions(config);
  if (url.pathname === WORKBENCH_API.projects) {
    const found = await discoverProjects(options, ctx);
    return jsonResponse({ schema: WORKBENCH_SCHEMA, ok: true, projects: found.projects, defaultId: found.defaultId, diagnostics: found.diagnostics });
  }
  if (url.pathname === WORKBENCH_API.overview) {
    const project = await resolveProjectById(url.searchParams.get("id") || "", options, ctx);
    if (!project || project.error) return fail(project && project.error === "invalid_project_id" ? 400 : 404, project && project.error || "project_not_found", "未知或非法的视频工程标识");
    try { return jsonResponse(await buildOverview(project, options, deps, ctx)); }
    catch (error) { return fail(500, "overview_failed", "生成审片概览失败：" + clip(errorMessage(error), 300)); }
  }
  if (url.pathname === WORKBENCH_API.asset) {
    const project = await resolveProjectById(url.searchParams.get("id") || "", options, ctx);
    if (!project || project.error) return fail(project && project.error === "invalid_project_id" ? 400 : 404, project && project.error || "project_not_found", "未知或非法的视频工程标识");
    const asset = await readEvidenceAsset(project, url.searchParams.get("path") || "", options, ctx);
    if (!asset.ok) return fail(asset.status, asset.code, asset.message);
    return new Response(asset.bytes, { status: 200, headers: { "content-type": asset.mime, "content-length": String(asset.bytes.length), "cache-control": "no-store", "x-content-type-options": "nosniff", "cross-origin-resource-policy": "same-origin", "content-security-policy": "default-src 'none'; sandbox" } });
  }
  return fail(404, "not_found", "未知的审片工作台端点");
}

/** Normalize either the plugin's full config or a native-only object. */
export function resolveWorkbenchOptions(rawConfig) {
  const native = rawConfig && typeof rawConfig === "object" && !Array.isArray(rawConfig) && rawConfig.native && typeof rawConfig.native === "object"
    ? rawConfig.native : (rawConfig && typeof rawConfig === "object" && ["projectRoot", "python", "timeoutMs", "enabled"].some((k) => k in rawConfig) ? rawConfig : undefined);
  return resolveNativeOptions(native).options;
}

/** Build the three exact GET/HEAD resource routes; each object is ready for ctx.webServer.register. */
export function createWorkbenchRoutes(config, deps = {}, ctx) {
  const options = deps.options || resolveWorkbenchOptions(config);
  const routeDeps = { ...deps, options };
  const make = (path) => ({
    kind: "exact", path, auth: "required",
    resource: async (request) => {
      try { return await handleResource(request, ctx, config, routeDeps); }
      catch (error) { return fail(500, "workbench_error", "审片工作台只读请求失败：" + clip(errorMessage(error), 300)); }
    },
  });
  return [make(WORKBENCH_API.projects), make(WORKBENCH_API.overview), make(WORKBENCH_API.asset)];
}

/**
 * Register the workbench HTTP routes through the optional webServer service.
 * Never throws into the Host; without a web server the skill and native tools
 * keep working and this returns a handle explaining that the UI backend is off.
 */
export function registerWorkbench(ctx, rawConfig, deps = {}) {
  const options = deps.options || resolveWorkbenchOptions(rawConfig);
  const state = { registered: false, waiting: false, warnings: [], routes: [] };
  const routeDisposers = [];
  const fibers = [];
  let disposed = false;
  const install = (childCtx) => {
    if (disposed) return;
    const register = () => {
      if (disposed) return () => {};
      const webServer = getService(childCtx, "webServer");
      if (!webServer || typeof webServer.register !== "function") { state.warnings.push("webServer 不可用，审片工作台未注册路由"); return () => {}; }
      const routes = createWorkbenchRoutes(rawConfig, { ...deps, options }, ctx);
      const offs = [];
      for (const route of routes) {
        try { const off = webServer.register(route); if (typeof off === "function") { offs.push(off); state.routes.push(route.path); } }
        catch (error) { state.warnings.push("注册 " + route.path + " 失败：" + errorMessage(error)); }
      }
      if (offs.length > 0) state.registered = true;
      return () => { for (const off of offs.splice(0).reverse()) { try { off(); } catch { /* route already gone */ } } state.registered = false; state.routes = []; };
    };
    if (childCtx && typeof childCtx.effect === "function") {
      const fiber = childCtx.effect(register, "video-studio review workbench routes");
      if (fiber && typeof fiber.dispose === "function") fibers.push(fiber); else if (typeof fiber === "function") routeDisposers.push(fiber);
    } else { const off = register(); if (typeof off === "function") routeDisposers.push(off); }
  };
  if (ctx && typeof ctx.inject === "function") {
    state.waiting = true;
    try {
      const fiber = ctx.inject(["webServer"], (childCtx) => { state.waiting = false; if (!disposed) install(childCtx); });
      if (fiber && typeof fiber.dispose === "function") fibers.push(fiber);
      else if (fiber && typeof fiber.then === "function") Promise.resolve(fiber).catch((error) => state.warnings.push("等待 webServer 失败：" + errorMessage(error)));
    } catch (error) { state.waiting = false; state.warnings.push("注入 webServer 失败：" + errorMessage(error)); }
  } else if (ctx) {
    install(ctx);
  } else {
    state.warnings.push("没有可用的 Cordis ctx，审片工作台未注册路由");
  }
  return {
    getState() { return { registered: state.registered, waiting: state.waiting, warnings: [...state.warnings], routes: [...state.routes] }; },
    get warnings() { return state.warnings; },
    async dispose() {
      if (disposed) return; disposed = true;
      for (const off of routeDisposers.splice(0).reverse()) { try { await off(); } catch { /* ignore */ } }
      for (const fiber of fibers.splice(0).reverse()) { try { if (typeof fiber.dispose === "function") await fiber.dispose(); } catch { /* ignore */ } }
      state.registered = false;
      state.routes = [];
    },
  };
}
