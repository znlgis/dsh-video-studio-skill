/**
 * Pure, read-only helpers for the review workbench. No Node or DOM imports:
 * both the Host route layer and the browser bundle's tests can load this file.
 */

export const WORKBENCH_ID = "video-review-workbench";
export const WORKBENCH_API = Object.freeze({
  projects: "/api/video-studio/workbench/projects",
  overview: "/api/video-studio/workbench/overview",
  asset: "/api/video-studio/workbench/asset",
});
export const WORKBENCH_SCHEMA = 1;
export const PROJECT_ID_RE = /^[a-f0-9]{24}$/;
export const MAX_ASSET_BYTES = 16 * 1024 * 1024;
export const MAX_JSON_BYTES = 2 * 1024 * 1024;
export const MAX_ISSUES = 200;
export const MAX_EVIDENCE = 200;
export const MAX_SCENES = 120;

/** Image extensions that may ever be served as evidence, mapped to their sniffed MIME. */
export const IMAGE_MIME = Object.freeze({
  ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
});

export const SEVERITY_RANK = Object.freeze({ CRITICAL: 3, MAJOR: 2, MINOR: 1 });
export const BLOCKING_SEVERITIES = Object.freeze(["CRITICAL", "MAJOR"]);
export const ISSUE_OPEN_STATUSES = Object.freeze(["OPEN", "IN_PROGRESS", "RESOLVED"]);
export const GATE_ORDER = Object.freeze(["style", "stills", "facts", "review", "release"]);

/** Review/ledger state labels, kept in one place for both API summaries and the UI. */
export const REVIEW_STATE_LABEL = Object.freeze({
  "no-packet": "尚无评审包", "no-receipt": "尚无回执", "template": "回执待评分",
  "scored-pass": "评审通过", "scored-fail": "评审不通过", "stale": "回执已过期或不可信",
  unavailable: "回执状态不可用",
});

/** Project-relative evidence paths only: review sheet or one-level review frames. */
export function safeImageRel(value) {
  if (typeof value !== "string") return null;
  const rel = value.trim();
  if (rel === "" || rel.length > 300 || /[\\:\u0000-\u001f]/.test(rel)) return null;
  const parts = rel.split("/");
  if (parts.some((part) => part === "" || part === "." || part === "..")) return null;
  let ok = false;
  if (parts.length === 3 && parts[0] === "work" && parts[1] === "review") ok = parts[2] === "_sheet.png";
  else if (parts.length === 4 && parts[0] === "work" && parts[1] === "review" && parts[2] === "frames") ok = true;
  if (!ok) return null;
  const name = parts[parts.length - 1];
  const dot = name.lastIndexOf(".");
  if (dot <= 0) return null;
  const mime = IMAGE_MIME[name.slice(dot).toLowerCase()];
  return mime === undefined ? null : { rel, mime };
}

/** Normalize a realpath for stable project ids (strip Windows namespaces, fold case). */
export function canonicalPath(value, platform = platformName()) {
  let p = String(value || "");
  if (p.startsWith("\\\\?\\")) p = p.slice(4);
  if (p.length > 3) p = p.replace(/[\\/]+$/, "");
  return platform === "win32" ? p.toLowerCase() : p;
}

/** Whether target realpath is the root itself or lexically inside it (both canonical). */
export function isInsideRoot(rootCanonical, targetCanonical, platform = platformName()) {
  if (!rootCanonical || !targetCanonical) return false;
  const sep = platform === "win32" ? "\\" : "/";
  const root = rootCanonical.endsWith(sep) ? rootCanonical : rootCanonical + sep;
  return targetCanonical === rootCanonical || targetCanonical.startsWith(root);
}

function platformName() { return typeof process !== "undefined" && process.platform ? process.platform : "linux"; }

/** Sniff image bytes; the declared extension is not trusted on its own. */
export function sniffImage(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.length < 12) return null;
  if (bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47 && bytes[4] === 0x0d && bytes[5] === 0x0a && bytes[6] === 0x1a && bytes[7] === 0x0a) return "image/png";
  if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return "image/jpeg";
  if (bytes[0] === 0x52 && bytes[1] === 0x49 && bytes[2] === 0x46 && bytes[3] === 0x46 && bytes[8] === 0x57 && bytes[9] === 0x45 && bytes[10] === 0x42 && bytes[11] === 0x50) return "image/webp";
  return null;
}

/** Convert evidence rows into dashboard scene/evidence counts without trusting their shape. */
export function summarizeEvidence(snapshot) {
  if (!snapshot || typeof snapshot !== "object") return null;
  const visual = snapshot.visual && typeof snapshot.visual === "object" ? snapshot.visual : {};
  const sheet = visual.sheet && typeof visual.sheet === "object" ? visual.sheet : {};
  const counts = snapshot.counts && typeof snapshot.counts === "object" ? snapshot.counts : {};
  const gateCounts = snapshot.gateCounts && typeof snapshot.gateCounts === "object" ? snapshot.gateCounts : {};
  return {
    ok: snapshot.ok === true, state: str(snapshot.state, "missing"), stale: snapshot.stale === true,
    title: str(snapshot.title), message: str(snapshot.message), hint: str(snapshot.hint),
    generatedAt: str(snapshot.generatedAt), fingerprint: str(snapshot.fingerprint),
    contentHash: str(snapshot.contentHash), changedSources: arr(snapshot.changedSources).slice(0, 40).map(String),
    staleHints: arr(snapshot.staleHints).slice(0, 20).map(String),
    counts: { error: num(counts.error), warning: num(counts.warning), skipped: num(counts.skipped), total: num(counts.total) },
    gateCounts: { pass: num(gateCounts.pass), fail: num(gateCounts.fail), skipped: num(gateCounts.skipped) },
    visual: { status: str(visual.status, "missing"), foundFrames: num(visual.foundFrames), expectedFrames: num(visual.expectedFrames), sheet: { exists: sheet.exists === true, path: safeImageRel(sheet.path)?.rel ?? null } },
  };
}

/** Copy at most `max` evidence rows, retaining only display-safe scalar fields. */
export function normalizeEvidence(rows, max = MAX_EVIDENCE) {
  return arr(rows).filter((r) => r && typeof r === "object").slice(0, max).map((r, i) => ({
    id: str(r.id, "EV-" + String(i + 1).padStart(4, "0")), source: str(r.source), level: str(r.level, "warning"),
    code: str(r.code), message: str(r.message).slice(0, 600), scene: r.scene == null ? null : String(r.scene),
    at: typeof r.at === "number" && Number.isFinite(r.at) ? r.at : null, timecode: str(r.timecode),
  }));
}

/** Copy scene summaries; only image paths accepted by safeImageRel are kept. */
export function normalizeScenes(rows, max = MAX_SCENES) {
  return arr(rows).filter((s) => s && typeof s === "object").slice(0, max).map((s, i) => ({
    id: str(s.id, "scene-" + String(i + 1)), index: num(s.index), timecode: str(s.timecode),
    start: finiteOrNull(s.start), end: finiteOrNull(s.end), dur: finiteOrNull(s.dur),
    marks: arr(s.marks).filter((m) => m && typeof m === "object").slice(0, 30).map((m) => ({
      kind: str(m.kind), frame: finiteOrNull(m.frame), sec: finiteOrNull(m.sec), timecode: str(m.timecode),
      exists: m.exists === true, path: safeImageRel(m.path)?.rel ?? null,
    })),
  }));
}

/** Normalize gate items from work/gates.json. */
export function normalizeGateItems(raw) {
  return arr(raw).filter((x) => x && typeof x === "object").slice(0, 120).map((x) => ({
    id: str(x.id), title: str(x.title), status: str(x.status, "skipped"), detail: str(x.detail).slice(0, 300),
  }));
}

/** Count pass/fail/skipped from whatever gate rows are available. */
export function countGateStatuses(items) {
  const out = { pass: 0, fail: 0, skipped: 0 };
  for (const item of arr(items)) {
    const st = item && item.status;
    if (st === "pass" || st === "fail" || st === "skipped") out[st] += 1;
  }
  return out;
}

/** Merge ledger + receipt + score issues by id; ledger wins for lifecycle fields. */
export function mergeIssues(sources, max = MAX_ISSUES) {
  const byId = new Map();
  const put = (row, origin, extra = {}) => {
    const id = str(row && row.id);
    if (!id) return;
    const prev = byId.get(id) || { id };
    const merged = { ...prev, ...extra };
    for (const key of ["severity", "status", "dimension", "owner_stage", "ownerStage", "revision", "fix_revision", "evidence", "closed_by", "closedBy", "opened_round", "last_seen_round"]) {
      const v = row[key];
      if (typeof v === "string" && v.trim() !== "") merged[key === "ownerStage" ? "owner_stage" : key === "closedBy" ? "closed_by" : key] = v.trim();
      else if (typeof v === "number" && Number.isFinite(v) && merged[key] === undefined) merged[key] = v;
    }
    merged.origin = merged.origin || origin;
    if (extra.origin && merged.origin === "receipt") merged.origin = extra.origin;
    byId.set(id, merged);
  };
  for (const row of arr(sources.receiptIssues)) put(row, "receipt");
  for (const row of arr(sources.ledgerIssues)) put(row, "ledger");
  for (const id of arr(sources.blockingIds)) put({ id }, "score", { blockingByScore: true });
  const out = [];
  for (const row of byId.values()) {
    const severity = str(row.severity).toUpperCase();
    const status = str(row.status, "OPEN").toUpperCase();
    out.push({
      id: row.id, severity, status, dimension: str(row.dimension), ownerStage: str(row.owner_stage || row.ownerStage),
      revision: row.revision ?? null, fixRevision: row.fix_revision || null, evidence: str(row.evidence).slice(0, 1200),
      origin: row.origin, blockingByScore: row.blockingByScore === true,
      blocking: (BLOCKING_SEVERITIES.includes(severity) && status !== "VERIFIED") || row.blockingByScore === true,
    });
  }
  const rank = (i) => (i.blocking ? 100 : 0) + (SEVERITY_RANK[i.severity] || 0) * 10 + (ISSUE_OPEN_STATUSES.includes(i.status) ? 1 : 0);
  out.sort((a, b) => rank(b) - rank(a) || a.id.localeCompare(b.id));
  return out.slice(0, max);
}

function str(v, fallback = "") { return typeof v === "string" ? v : fallback; }
function arr(v) { return Array.isArray(v) ? v : []; }
function num(v) { return typeof v === "number" && Number.isFinite(v) ? v : 0; }
function finiteOrNull(v) { return typeof v === "number" && Number.isFinite(v) ? v : null; }
