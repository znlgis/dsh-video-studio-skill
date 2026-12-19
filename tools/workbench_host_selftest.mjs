import test from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, mkdir, writeFile, rm, symlink, realpath, chmod } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { randomBytes } from "node:crypto";
import {
  WORKBENCH_API, discoverProjects, resolveProjectById, buildOverview, readEvidenceAsset, createWorkbenchRoutes, registerWorkbench, resolveWorkbenchOptions,
} from "../clients/workbench-host.js";
import { safeImageRel, canonicalPath, isInsideRoot, sniffImage, mergeIssues, normalizeEvidence } from "../clients/workbench-core.js";

const DIRECTORY = await mkdtemp(join(tmpdir(), "vs-workbench-test-"));
const PROJECT = join(DIRECTORY, "filmProject");
const OTHER = join(DIRECTORY, "unmarked");
const PNG = Buffer.from("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000a49444154789c6300010000050001", "hex");
async function setup() {
  await mkdir(join(PROJECT, "work", "review", "frames"), { recursive: true });
  await mkdir(join(PROJECT, "work", "qa"), { recursive: true });
  await mkdir(OTHER, { recursive: true });
  await writeFile(join(PROJECT, "film.json"), JSON.stringify({ title: "测试片" }));
  await writeFile(join(PROJECT, "work", "review", "frames", "f001.png"), PNG);
  await writeFile(join(PROJECT, "work", "review", "_sheet.png"), PNG);
  await writeFile(join(PROJECT, "work", "qa", "deep.png"), PNG);
  await writeFile(join(PROJECT, "work", "gates.json"), JSON.stringify({ contentHash: "hash-a", items: [{ id: "G1", title: "画面", status: "pass" }, { id: "G2", title: "声音", status: "fail", detail: "响度超标" }, { id: "G3", title: "字幕", status: "skipped" }], bypassed: [] }));
  await writeFile(join(PROJECT, "work", "manifest.json"), JSON.stringify({ stages: { style: { at: 1700000000, atText: "2026-01-01 00:00:00", outputs: { "style.json": "fp" } }, tts: { at: 1700000010, atText: "2026-01-01 00:00:10", outputs: { "tts.json": "fp" } } } }));
  await writeFile(join(PROJECT, "work", "signoff.json"), JSON.stringify({ signed: { style: { verdict: "approved", contentHash: "hash-a", by: "tester", atText: "now" }, release: { verdict: "approved", contentHash: "old-hash" } } }));
  await writeFile(join(PROJECT, "work", "issues.json"), JSON.stringify({ version: 1, issues: [{ id: "V1", severity: "CRITICAL", status: "OPEN", owner_stage: "visual", evidence: "f001.png 中字幕溢出", dimension: "visual" }] }));
  await writeFile(join(PROJECT, "work", "review", "REVIEW.json"), JSON.stringify({ dimensions: { visual: { score: 70, evidence: "f001.png" } }, issues: [{ id: "V1", severity: "CRITICAL", status: "OPEN", dimension: "visual", evidence: "f001.png 中字幕溢出" }, { id: "V2", severity: "MINOR", status: "OPEN", dimension: "audio", evidence: "轻微噪声" }] }));
  await writeFile(join(PROJECT, "work", "review", "SCORE.json"), JSON.stringify({ ok: false, passed: false, weighted_score: 72.5, round: 2, blocking_issue_ids: ["V1"], codes: ["REVIEW_HAS_BLOCKING_ISSUES"] }));
  await writeFile(join(OTHER, "notes.txt"), "not a project");
}
async function fakeRunner(spec) {
  const name = spec.args[0];
  if (name.endsWith("reviewloop.py")) return { ok: false, exitCode: 0, stdout: JSON.stringify({ schema: 1, kind: "video-studio.reviewloop", ok: true, state: "scored-fail", stale: false, round: 2, project: { work: "work", reviewDir: "work/review", receipt: "work/review/REVIEW.json", score: "work/review/SCORE.json", ledger: "work/issues.json" }, binding: { bundleSha256: "b", contentHash: "hash-a", matches: true }, review: { present: true, template: false, passed: false, weightedScore: 72.5, problems: 1 }, ledger: { present: true, total: 1, openCritical: 1, openMajor: 0, openBlocking: 1, carriedForward: ["V1"], error: null }, codes: [], warnings: [], next: { step: "fix", reason: "r", command: "c" }, message: "第二轮不通过" }), stderr: "" };
  if (name.endsWith("evidencepack.py")) return { ok: false, exitCode: 0, stdout: JSON.stringify({ schema: 1, kind: "video-studio.evidence", ok: true, state: "partial", stale: false, title: "测试片", message: "有证据但不全", hint: "h", generatedAt: "2026-01-01T00:00:10", fingerprint: "fp", contentHash: "hash-a", changedSources: [], staleHints: [], counts: { error: 1, warning: 1, skipped: 0, total: 2 }, gateCounts: { pass: 1, fail: 1, skipped: 1 }, visual: { status: "partial", foundFrames: 1, expectedFrames: 2, sheet: { exists: true, path: "work/review/_sheet.png" } }, scenes: [{ id: "S001", index: 0, start: 0, end: 2.5, dur: 2.5, timecode: "00:00.0", marks: [{ kind: "mid", frame: 1, sec: 1.2, timecode: "00:01.2", exists: true, path: "work/review/frames/f001.png" }, { kind: "bad", path: "../../secret.png", exists: true }] }], evidence: [{ id: "EV-0001", source: "gates", level: "error", code: "GATE_FAIL:G2", message: "G2 声音失败", scene: "S001", at: 1.2, timecode: "00:01.2" }, { id: "EV-0002", source: "deep", level: "warning", code: "DEEP_WARN", message: "细节警告", scene: null, at: null, timecode: null }], gates: [{ id: "G2", title: "声音", status: "fail", detail: "响度超标" }] }), stderr: "" };
  throw new Error("unexpected script " + name);
}

test("core: allow-listed evidence paths, image sniffing, and platform path boundaries", () => {
  assert.deepEqual(safeImageRel("work/review/frames/f001.png"), { rel: "work/review/frames/f001.png", mime: "image/png" });
  assert.equal(safeImageRel("work/review/frames/sub/f001.png"), null);
  assert.equal(safeImageRel("work/review/frames/../secret.png"), null);
  assert.equal(safeImageRel("work/review/frames/f001.svg"), null);
  assert.deepEqual(safeImageRel("work/review/_sheet.png"), { rel: "work/review/_sheet.png", mime: "image/png" });
  assert.equal(safeImageRel("work/review/frames/a\\b.png"), null);
  assert.equal(safeImageRel("C:/work/review/frames/a.png"), null);
  assert.equal(safeImageRel("work/review/frames/f001.png\u0000.js"), null);
  assert.equal(sniffImage(PNG), "image/png");
  assert.equal(sniffImage(Buffer.from("<html>not image</html>")), null);
  assert.equal(canonicalPath("C:\\Data\\Proj\\", "win32"), "c:\\data\\proj");
  assert.equal(isInsideRoot("c:\\data\\proj", "c:\\data\\proj\\work", "win32"), true);
  assert.equal(isInsideRoot("c:\\data\\proj", "c:\\data\\proj2\\work", "win32"), false);
  assert.equal(isInsideRoot("/data/proj", "/data/proj-other", "linux"), false);
});

test("core: issues merge dedupe by id, keep ledger lifecycle and score blockers", () => {
  const merged = mergeIssues({ receiptIssues: [{ id: "A", severity: "MAJOR", status: "RESOLVED", evidence: "old" }], ledgerIssues: [{ id: "A", severity: "MAJOR", status: "OPEN", owner_stage: "visual", evidence: "latest" }], blockingIds: ["B"] });
  assert.equal(merged.length, 2);
  const a = merged.find((x) => x.id === "A"); const b = merged.find((x) => x.id === "B");
  assert.equal(a.status, "OPEN"); assert.equal(a.evidence, "latest"); assert.equal(a.blocking, true);
  assert.equal(b.blocking, true); assert.equal(b.origin, "score");
  assert.equal(normalizeEvidence([{ id: "x", message: "m", level: "error" }])[0].level, "error");
});

test("discovery: config root always listed, registry workspace only with project markers, opaque ids", async () => {
  await setup();
  const registryCtx = { workspaceRegistry: { list: () => [{ path: OTHER }, { path: PROJECT }] } };
  const found = await discoverProjects({ projectRoot: PROJECT }, registryCtx);
  assert.equal(found.projects.length, 1);
  assert.equal(found.projects[0].title, "filmProject");
  assert.equal(found.defaultId, found.projects[0].id);
  assert.match(found.projects[0].id, /^[a-f0-9]{24}$/);
  assert.equal(JSON.stringify(found.projects).includes(PROJECT), false, "absolute path must not leak");
  assert.equal(found.projects[0].configured, true);
  const noConfig = await discoverProjects({}, registryCtx);
  assert.equal(noConfig.projects.length, 1);
  assert.equal(noConfig.projects[0].configured, false);
  const empty = await discoverProjects({}, {});
  assert.equal(empty.projects.length, 0);
  assert.ok(empty.diagnostics.some((d) => d.code === "workspace_registry_optional_absent"));
  const missing = await discoverProjects({ projectRoot: join(DIRECTORY, "absent") }, { workspaceRegistry: { list: () => [OTHER] } });
  assert.equal(missing.projects.length, 0);
  assert.ok(missing.diagnostics.some((d) => d.code === "project_root_unavailable"));
});

test("overview: aggregates review, evidence, gates, stages, signoff and maps issue evidence images", async () => {
  const found = await discoverProjects({ projectRoot: PROJECT }, {});
  const project = found.entries[0];
  const options = resolveWorkbenchOptions({ native: { projectRoot: PROJECT, python: "python" } });
  const calls = [];
  const overview = await buildOverview(project, options, { runner: async (spec) => { calls.push(spec); return fakeRunner(spec); } });
  assert.equal(calls.length, 2);
  assert.equal(calls[0].cwd, await realpath(PROJECT));
  assert.deepEqual(calls[0].args.slice(1), ["status", "--work", "work", "--json"]);
  assert.deepEqual(calls[1].args.slice(1), ["query", "--work", "work", "--json"]);
  assert.equal(overview.summary.verdict, "blocked");
  assert.equal(overview.summary.reviewRound, 2);
  assert.equal(overview.summary.reviewWeightedScore, 72.5);
  assert.equal(overview.summary.reviewPassed, false);
  assert.equal(overview.summary.openBlocking, 3); // V1 ledger blocking + evidence error + top-level score code
  assert.deepEqual(overview.summary.gateCounts, { pass: 1, fail: 1, skipped: 1 });
  assert.equal(overview.gates.match, true);
  assert.deepEqual(overview.stages.map((s) => s.id), ["style", "tts"]);
  assert.equal(overview.signoff.find((s) => s.id === "style").status, "pass");
  assert.equal(overview.signoff.find((s) => s.id === "release").status, "stale");
  const v1 = overview.issues.find((i) => i.id === "V1");
  assert.equal(v1.evidence, "f001.png 中字幕溢出");
  assert.equal(v1.ownerStage, "visual");
  assert.ok(v1.evidenceImages.some((img) => img.path === "work/review/frames/f001.png"));
  const ev1 = overview.issues.find((i) => i.id === "evidence:EV-0001");
  assert.equal(ev1.blocking, true);
  assert.ok(ev1.evidenceImages.some((img) => img.path === "work/review/frames/f001.png"));
  const ev2 = overview.issues.find((i) => i.id === "evidence:EV-0002");
  assert.equal(ev2.blocking, false);
  assert.equal(ev2.evidenceImages[0].fallback, true, "unlocated issue falls back to the sheet");
  assert.equal(overview.evidence.scenes[0].marks[1].path, null, "unsafe path is dropped");
  assert.ok(overview.issues.some((i) => i.origin === "score" && i.blocking));
  assert.equal(JSON.stringify(overview).includes(PROJECT), false, "overview must not expose absolute paths");
});

test("routes: projects/overview require valid ids and GET/HEAD semantics are resource-shaped", async () => {
  const ctx = { webServer: null };
  const options = { projectRoot: PROJECT, python: "python" };
  const routes = createWorkbenchRoutes({ native: { projectRoot: PROJECT } }, { options, runner: fakeRunner }, ctx);
  assert.deepEqual(routes.map((r) => r.path), [WORKBENCH_API.projects, WORKBENCH_API.overview, WORKBENCH_API.asset]);
  assert.ok(routes.every((r) => r.kind === "exact" && typeof r.resource === "function" && r.auth === "required"));
  const projectsRes = await routes[0].resource(new Request("http://127.0.0.1:1" + WORKBENCH_API.projects));
  const projectsJson = await projectsRes.json();
  assert.equal(projectsRes.status, 200); assert.equal(projectsRes.headers.get("cache-control"), "no-store");
  const id = projectsJson.defaultId;
  const bad = await routes[1].resource(new Request("http://127.0.0.1:1" + WORKBENCH_API.overview + "?id=../../etc"));
  assert.equal(bad.status, 400);
  const absent = await routes[1].resource(new Request("http://127.0.0.1:1" + WORKBENCH_API.overview + "?id=aaaaaaaaaaaaaaaaaaaaaaaa"));
  assert.equal(absent.status, 404);
  const okRes = await routes[1].resource(new Request("http://127.0.0.1:1" + WORKBENCH_API.overview + "?id=" + id));
  const okJson = await okRes.json();
  assert.equal(okRes.status, 200); assert.equal(okJson.summary.verdict, "blocked");
  const unknown = await routes[0].resource(new Request("http://127.0.0.1:1/api/video-studio/workbench/other"));
  assert.equal(unknown.status, 404);
});

test("asset route: serves only allow-listed review images and rejects traversal, symlink escape and bad magic", async () => {
  const options = { projectRoot: PROJECT };
  const ctx = {};
  const pid = (await discoverProjects(options, ctx)).defaultId;
  const requestAsset = async (rel) => createWorkbenchRoutes({ projectRoot: PROJECT }, { options }, ctx)[2].resource(new Request("http://127.0.0.1:1" + WORKBENCH_API.asset + "?id=" + pid + "&path=" + encodeURIComponent(rel)));
  const good = await requestAsset("work/review/frames/f001.png");
  assert.equal(good.status, 200);
  assert.equal(good.headers.get("content-type"), "image/png");
  assert.equal(good.headers.get("x-content-type-options"), "nosniff");
  assert.equal(good.headers.get("cache-control"), "no-store");
  assert.match(good.headers.get("content-security-policy"), /sandbox/);
  assert.equal(good.headers.get("cross-origin-resource-policy"), "same-origin");
  assert.equal(Buffer.from(await good.arrayBuffer()).subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
  assert.equal((await requestAsset("work/review/_sheet.png")).status, 200);
  for (const bad of ["work/qa/deep.png", "../film.json", "work/review/frames/../../gates.json", "work/review/frames/sub/f001.png", "work/review/frames/f001.svg", "C:/Windows/win.ini", "work/review/frames/f001.png\\..\\x.png", ""]) {
    const res = await requestAsset(bad); assert.equal(res.status, 400, bad);
  }
  assert.equal((await requestAsset("work/review/frames/absent.png")).status, 404);
  await writeFile(join(PROJECT, "work", "review", "frames", "fake.png"), "<html>not a png</html>");
  assert.equal((await requestAsset("work/review/frames/fake.png")).status, 415);
  await writeFile(join(PROJECT, "work", "review", "frames", "big.png"), Buffer.alloc(16 * 1024 * 1024 + 1));
  assert.equal((await requestAsset("work/review/frames/big.png")).status, 413);
  try { await symlink(join(PROJECT, "work", "qa", "deep.png"), join(PROJECT, "work", "review", "frames", "escape.png"), "file"); } catch (error) { if (error && ["EPERM", "EACCES", "ENOTSUP"].includes(error.code)) return; throw error; }
  assert.equal((await requestAsset("work/review/frames/escape.png")).status, 403);
});

test("registerWorkbench: registers exact webServer routes, handles missing server without throwing, and disposes", async () => {
  const options = { projectRoot: PROJECT };
  const registered = []; const disposed = [];
  const makeServer = () => ({ register(route) { registered.push(route); return () => disposed.push(route.path); } });
  const ctx = { inject(names, cb) { assert.deepEqual(names, ["webServer"]); const child = { effect(fn) { const off = fn(); return { dispose() { if (typeof off === "function") off(); } }; }, get(name) { return name === "webServer" ? makeServer() : undefined; } }; cb(child); return { dispose() {} }; } };
  const handle = registerWorkbench(ctx, { native: { projectRoot: PROJECT } }, { options });
  assert.equal(handle.getState().registered, true);
  assert.deepEqual(handle.getState().routes, Object.values(WORKBENCH_API));
  assert.equal(handle.warnings.length, 0);
  await handle.dispose();
  assert.equal(handle.getState().registered, false);
  assert.equal(disposed.length, 3);
  const noServer = registerWorkbench({ inject() { throw new Error("no server"); } }, { native: { projectRoot: PROJECT } }, { options });
  assert.equal(noServer.getState().registered, false);
  assert.ok(noServer.warnings.length > 0);
});

test("real Python bridge: reviewloop status on a blank fixture returns no-packet JSON; evidencepack missing is parsed as structured failure", async () => {
  const blank = join(DIRECTORY, "blankProject"); await mkdir(join(blank, "work"), { recursive: true });
  const project = { id: "b".repeat(24), root: await realpath(blank), canonical: canonicalPath(await realpath(blank)), source: "config", configured: true, title: "blank", markers: [], activityAt: 0 };
  const options = resolveWorkbenchOptions({ native: { projectRoot: blank } });
  const overview = await buildOverview(project, options, {});
  assert.equal(overview.ok, true);
  assert.equal(overview.review.state, "no-packet");
  assert.equal(overview.review.ok, true);
  assert.equal(overview.evidence.state, "missing");
  assert.equal(overview.summary.verdict, "pending");
  assert.ok(overview.review.message.length > 0, "reviewloop gives a user-readable next step");
  assert.ok(overview.evidence.hint.length > 0, "missing evidence keeps its build hint");
  console.log("blank overview issues:", overview.issues.map((i) => i.id + ":" + i.severity));
  await rm(DIRECTORY, { recursive: true, force: true });
});
