import test from "node:test";
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import vm from "node:vm";

const ROOT = new URL("../", import.meta.url);
const SOURCE = await readFile(new URL("clients/workbench-client.js", ROOT), "utf8");
const PKG = JSON.parse(await readFile(new URL("package.json", ROOT), "utf8"));

function loadBundle() {
  const calls = [];
  const sandbox = { window: { __ModuleLoader__: { load(entry) { calls.push(entry); } } }, console, AbortController, fetch: async () => { throw new Error("unexpected fetch during registration"); } };
  vm.runInNewContext(SOURCE, sandbox, { filename: "clients/workbench-client.js" });
  return calls;
}

function makeFakeReact() {
  const Fragment = Symbol("Fragment");
  function createElement(type, props, ...children) { return { type, props: props || {}, children: children.flat() }; }
  const states = [];
  let cursor = 0;
  const React = { Fragment, createElement, useState(init) { const i = cursor++; if (!(i in states)) states[i] = typeof init === "function" ? init() : init; return [states[i], (v) => { states[i] = typeof v === "function" ? v(states[i]) : v; }]; }, useEffect(fn) { fn(); }, __states: states, __resetCursor() { cursor = 0; } };
  return React;
}

function textOf(tree) {
  if (tree == null || tree === false || tree === true) return "";
  if (typeof tree === "string" || typeof tree === "number") return String(tree);
  if (Array.isArray(tree)) return tree.map(textOf).join(" ");
  if (typeof tree.type === "function") return textOf(tree.type({ ...(tree.props || {}), children: tree.children }));
  return (tree.children || []).map(textOf).join(" ");
}

function find(tree, pred, out = []) {
  if (!tree || typeof tree !== "object") return out;
  if (Array.isArray(tree)) { for (const child of tree) find(child, pred, out); return out; }
  if (pred(tree)) out.push(tree);
  for (const child of tree.children || []) find(child, pred, out);
  return out;
}

test("bundle: registers one lazy factory under the package name with no top-level side effects", async () => {
  const calls = loadBundle();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].id, PKG.name);
  assert.equal(PKG.name, "@dsh-gis/dsh-video-studio-skill");
  assert.equal(typeof calls[0].factory, "function");
  assert.equal(PKG.exports["./client"], "./clients/workbench-client.js", "manifest exposes the client bundle");
  assert.equal(PKG.dsh.client.platform, "web", "dsh.client.platform must be web");
  assert.ok(Array.isArray(PKG.files) && PKG.files.includes("clients"), "package files includes clients");
});

test("bundle: apply injects sidebar.panellist and main registrations with matching id and clean disposal", () => {
  const entry = loadBundle()[0];
  const required = [];
  const reactFake = makeFakeReact();
  const plugin = entry.factory((name) => { required.push(name); return reactFake; });
  assert.deepEqual(required, ["react"]);
  assert.deepEqual(Array.from(plugin.inject), ["slots"]);
  assert.equal(typeof plugin.apply, "function");
  const registrations = []; const injected = [];
  let selected = "__unset__";
  const ctx = {
    get(name) { if (name === "layout") return { selectPanel(id) { selected = id; } }; return undefined; },
    slots: {
      inject(name, cb) { injected.push(name); const off = cb(); return () => { registrations.splice(registrations.indexOf(off), 1); }; },
      register(options, component) { const record = { options, component }; registrations.push(record); return record; },
    },
  };
  plugin.apply(ctx);
  assert.deepEqual(injected.sort(), ["main", "sidebar.panellist"]);
  assert.equal(registrations.length, 2);
  const icon = registrations.find((r) => r.options.name === "sidebar.panellist");
  const main = registrations.find((r) => r.options.name === "main");
  assert.equal(icon.options.id, "video-review-workbench");
  assert.equal(icon.options.order, 35);
  assert.equal(icon.options.label, "审片工作台");
  assert.equal(main.options.key, icon.options.id);
  assert.equal(registrations.some((r) => r.options.locale), false, "no locale option without a registered dictionary");
  const svg = icon.component({ size: 18, active: true });
  assert.equal(svg.type, "svg");
  assert.equal(svg.props.width, 18);
  assert.equal(svg.props["aria-hidden"], "true");
  const panel = main.component({});
  assert.equal(panel.props.onReturnConversation === undefined, false);
  panel.props.onReturnConversation();
  assert.equal(selected, null);
});

test("bundle: styles use only --dsw/--dsh tokens and no client Harness package is imported", () => {
  assert.equal(SOURCE.includes("@deepseek-ai/"), false);
  const imports = [...SOURCE.matchAll(/require\(\s*["']([^"']+)["']\s*\)/g)].map((m) => m[1]);
  assert.deepEqual(imports, ["react"]);
  assert.ok(SOURCE.includes("var(--dsw-alias-bg-base)"));
  assert.ok(SOURCE.includes("var(--dsw-alias-brand-primary)"));
  assert.ok(SOURCE.includes("var(--dsw-alias-label-primary)"));
  assert.ok(SOURCE.includes("var(--dsw-alias-border-l1)"));
  const css = SOURCE.slice(SOURCE.indexOf("const CSS"));
  assert.equal(/#[0-9a-fA-F]{3,8}\b/.test(css), false, "no literal hex colors in CSS");
});

test("bundle: asset URL is same-origin and never becomes a filesystem path", async () => {
  assert.equal(SOURCE.includes("fs/promises"), false);
  assert.equal(SOURCE.includes("require('fs") || SOURCE.includes("require(\"fs"), false);
  assert.ok(SOURCE.includes("credentials: \"same-origin\""));
  assert.ok(SOURCE.includes("/api/video-studio/workbench/overview"));
  const files = await readdir(new URL("clients/", ROOT));
  assert.deepEqual(files.sort(), ["workbench-client.js", "workbench-core.js", "workbench-host.js"]);
});
