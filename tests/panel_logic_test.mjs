// The pure logic of the analysis panel: filters and counts, same shots,
// alignment, medians, trends, addresses and paged loading.
import assert from "node:assert/strict";
import { PANEL_PATH } from "./panel_helper.mjs";
import { generate, makeRow, backend } from "./panel_data.mjs";

const defined = new Map();
globalThis.customElements = { define: (n, c) => defined.set(n, c), get: (n) => defined.get(n) };
await import(PANEL_PATH);
const L = defined.get("coffee-assistant-panel").logic;

const test = async (name, fn) => {
  try { await fn(); console.log("ok -", name); }
  catch (err) { console.log("FAIL -", name); console.log(err); process.exitCode = 1; }
};
const NOW = Date.parse("2026-12-22T12:00:00Z");
const day = L.dayNumberer("Europe/Berlin");
const defs = L.filterDefs();
const ctxOf = (rows) => L.makeFilterContext({ rows, day, now: NOW });
const at = (id, start, over = {}, opts = {}) => Object.assign(makeRow(id, Date.parse(start), { grind: 13, recipe: 0, ...opts }), over);

await test("texts exist in both languages", () => {
  assert.deepEqual(Object.keys(L.STRINGS.de).sort(), Object.keys(L.STRINGS.en).sort());
});

await test("OR within a filter, AND between filters; phase types require all", () => {
  const rows = generate({ count: 60 });
  const ctx = ctxOf(rows);
  const two = L.applyFilters(rows, { grind: ["12", "13"] }, defs, ctx);
  assert.equal(two.length, rows.filter((r) => r.grind === 12 || r.grind === 13).length);
  const both = L.applyFilters(rows, { grind: ["12"], recipe: ["Recipe One"] }, defs, ctx);
  assert.equal(both.length, rows.filter((r) => r.grind === 12 && r.recipe.name === "Recipe One").length);
  const phases = L.applyFilters(rows, { ptype: ["flow", "pressure"] }, defs, ctx);
  assert.ok(phases.length > 0);
  assert.ok(phases.every((r) => r.phases.some((p) => p.type === "flow") && r.phases.some((p) => p.type === "pressure")));
});

await test("hit counts: the other filters apply, the own one only when all are required", () => {
  const rows = generate({ count: 60 });
  const ctx = ctxOf(rows);
  const def = (id) => defs.find((d) => d.id === id);
  const F = { grind: ["12"], recipe: ["Recipe One"] };
  const counts = L.facetCounts(rows, F, defs, ctx, def("grind"));
  assert.equal(counts.get("13"), rows.filter((r) => r.grind === 13 && r.recipe.name === "Recipe One").length);
  const all = L.facetCounts(rows, { ptype: ["flow"] }, defs, ctx, def("ptype"));
  assert.equal(all.get("power") || 0, rows.filter((r) => r.phases.some((p) => p.type === "flow") && r.phases.some((p) => p.type === "power")).length);
});

await test("old and new brews of one bean, recipe and profile are one filter value", () => {
  const rows = [at("new", "2026-12-20T08:00:00Z"), at("old", "2026-12-01T08:00:00Z", {}, { old: true })];
  assert.notEqual(rows[0].bean.id, rows[1].bean.id);
  const avail = L.availableOptions(rows, defs, ctxOf(rows));
  for (const id of ["bean", "recipe", "prof"]) assert.equal(avail.get(id).length, 1, id);
  assert.deepEqual(L.trendModel(rows, {}).names, ["Recipe One"]);
});

await test("a brew without a usable start: in no period, no gap, no point over time, the oldest", () => {
  const rows = [at("a", "2026-12-22T08:00:00Z"), at("b", "2026-12-22T07:50:00Z"), at("x", "2026-12-22T07:00:00Z", { start: null }), at("y", "2026-12-22T07:00:00Z", { start: "gone" })];
  const store = L.createStore();
  store.applyPage([rows[2], rows[0], rows[3], rows[1]]);
  assert.deepEqual(store.list().slice(0, 2).map((r) => r.id), ["a", "b"]);
  const ctx = ctxOf(store.list());
  assert.deepEqual([...ctx.gaps.keys()], ["a"]);
  assert.deepEqual(L.applyFilters(rows, { range: ["year"] }, defs, ctx).map((r) => r.id), ["a", "b"]);
  assert.deepEqual(L.applyFilters(rows, { span: ["", "2027-01-01"] }, defs, ctx).map((r) => r.id), ["a", "b"]);
  assert.deepEqual(L.trendModel(rows, { tx: "ts" }).points.map((p) => p.row.id), ["a", "b"]);
  for (const dir of [1, -1]) {
    const order = L.sortRows(rows, "date", dir).map((r) => r.id).join("");
    assert.match(order, dir > 0 ? /ba$/ : /^ab/, order);
  }
});

await test("periods and gap to the brew before", () => {
  const rows = [at("a", "2026-12-22T08:00:00Z"), at("b", "2026-12-22T07:50:00Z"), at("c", "2026-11-30T08:00:00Z"), at("d", "2025-12-30T08:00:00Z")];
  const ctx = ctxOf(rows);
  const ids = (f) => L.applyFilters(rows, f, defs, ctx).map((r) => r.id).join("");
  assert.equal(ids({ range: ["today"] }), "ab");
  assert.equal(ids({ range: ["d30"] }), "abc");
  assert.equal(ids({ range: ["year"] }), "abc");
  assert.equal(ids({ span: ["2026-11-01", "2026-12-01"] }), "c");
  assert.equal(ids({ gap: ["g15"] }), "a");
});

await test("what a station lacks is no filter and no capability", () => {
  const rows = generate({ count: 30, stage: "scale", pourover: 0 });
  const caps = L.capabilities(rows);
  assert.deepEqual([caps.pressure, caps.pump, caps.profile, caps.resistance, caps.boiler], [false, false, false, false, false]);
  const avail = L.availableOptions(rows, defs, ctxOf(rows));
  for (const id of ["prof", "ptype", "feat", "exit", "method", "durP", "ratioP", "off"]) assert.ok(!avail.has(id), id);
  assert.ok(!rows.some((r) => L.startsAtTimer(r, caps)), "no mark without a pump start anywhere");
  const pump = L.capabilities(generate({ count: 30, stage: "pump", pourover: 0 }));
  assert.deepEqual([pump.pump, pump.profile, pump.pressure], [true, true, false]);
  const esp = L.capabilities(generate({ count: 30, stage: "esp32", pourover: 0 }));
  assert.deepEqual([esp.pressure, esp.resistance, esp.boiler], [true, true, true]);
});

await test("sorting puts unknown values last in both directions", () => {
  const rows = [at("a", "2026-12-20T08:00:00Z", { grind: 14 }), at("b", "2026-12-21T08:00:00Z", { grind: null }), at("c", "2026-12-22T08:00:00Z", { grind: 12 })];
  assert.equal(L.sortRows(rows, "grind", 1).map((r) => r.id).join(""), "cab");
  assert.equal(L.sortRows(rows, "grind", -1).map((r) => r.id).join(""), "acb");
});

await test("same shots: every key locked, releasable, old and excluded brews", () => {
  const ref = at("ref", "2026-12-22T08:00:00Z");
  const rows = [
    ref,
    at("same", "2026-12-21T08:00:00Z"),
    at("grind", "2026-12-20T08:00:00Z", { grind: 14 }),
    at("dose", "2026-12-19T08:00:00Z", { set_dose: 19 }),
    at("rev", "2026-12-18T08:00:00Z", { profile: { ...ref.profile, rev: "other" } }),
    at("twin", "2026-12-18T07:00:00Z", { profile: { ...ref.profile, id: "another" } }),
    at("excluded", "2026-12-17T08:00:00Z", { excluded: true }),
    at("po", "2026-12-16T08:00:00Z", {}, { po: true }),
    at("old", "2026-12-15T08:00:00Z", {}, { old: true }),
  ];
  const ids = (...a) => L.sameGroup(rows, ...a).map((r) => r.id);
  assert.deepEqual(ids(ref), ["ref", "same"]);
  assert.deepEqual(ids(ref, ["grind"]), ["ref", "same", "grind"]);
  assert.deepEqual(ids(ref, ["dose"]), ["ref", "same", "dose"]);
  assert.deepEqual(ids(ref, ["profile"]), ["ref", "same", "rev", "twin"]);
  assert.deepEqual(ids(ref, [], true), ["ref", "same", "old"], "an old brew compares by names");
  assert.equal(L.sameGain(rows, ref, [], false, "grind"), 1);
  const out = L.sameView(rows, rows.find((r) => r.id === "excluded"), [], false);
  assert.equal(out.extra, true);
  assert.ok(out.show.some((r) => r.id === "excluded") && !out.list.some((r) => r.id === "excluded"));
});

await test("same shots: at most 20 drawn, the count names all, an older chosen one is extra", () => {
  const rows = Array.from({ length: 30 }, (_, i) => at(`s${i}`, new Date(NOW - i * 3600e3).toISOString()));
  const v = L.sameView(rows, rows[25], [], false);
  assert.deepEqual([v.all.length, v.list.length, v.show.length, v.extra], [30, 20, 21, true]);
});

await test("curve start per zero point", () => {
  const caps = { pump: true };
  const row = at("a", "2026-12-22T08:00:00Z", { pump_offset: 1.8 });
  assert.equal(L.alignOffset(row, "pump"), 1.8);
  assert.equal(L.alignOffset(row, "drop"), -row.metrics.first_drop);
  const none = at("b", "2026-12-22T08:00:00Z", { pump_offset: null });
  assert.equal(L.alignOffset(none, "pump"), 0);
  assert.equal(L.startsAtTimer(none, caps), true);
  const po = at("c", "2026-12-22T08:00:00Z", {}, { po: true });
  assert.equal(L.alignOffset(po, "pump"), 0);
  assert.equal(L.startsAtTimer(po, caps), false);
  assert.equal(L.alignOffset(at("d", "2026-12-22T08:00:00Z", { metrics: {} }), "drop"), null);
});

await test("median curve, value lookup and rolling median", () => {
  const a = [[0, 1], [1, 2]], b = [[0, 3], [1, 4]];
  assert.deepEqual(L.medianCurve([a, b], 0, 1, 1), [[0, 2], [1, 3]]);
  assert.equal(L.valueAt(a, 9), null);
  const pts = Array.from({ length: 40 }, (_, i) => ({ a: i, b: (i * 17) % 23 }));
  for (const [x, m] of L.rollingMedian(pts)) {
    const half = Math.max(5, Math.round(40 / 6)) >> 1;
    assert.equal(m, L.median(pts.slice(x - half, x + half + 1).map((p) => p.b)));
  }
});

await test("trends: medians from 8, none across recipes, pour-over has no espresso metrics", () => {
  const rows = generate({ count: 60, pourover: 0 });
  const one = rows.filter((r) => r.recipe.name === "Recipe One");
  const m = L.trendModel(one, { tx: "grind", ty: "dur" });
  assert.ok(m.medians.every((q) => q.ok === (q.n >= 8)));
  assert.ok(L.trendModel(rows, {}).medians.every((q) => !q.ok));
  const po = L.trendModel(generate({ count: 20, pourover: 1 }), { ty: "first" });
  assert.deepEqual([po.po, po.ty, po.ys.includes("peakP")], [true, "dur", false]);
  assert.equal(L.trendModel(rows.slice(0, 7), {}).few, true);
  const t = L.tasteTable(one);
  assert.ok(t.every((q) => q.few === q.n < 8));
});

await test("every view has an address that reads back", () => {
  for (const route of [{ view: "list" }, { view: "brew", id: "b1" }, { view: "same", id: "b1", free: ["grind", "dose"] }, { view: "compare", ids: ["b1", "b2"] }, { view: "trends" }]) {
    const url = new URL(L.buildPath({ ...route, entry: "e1" }), "http://x");
    const back = L.parseRoute(url.pathname, url.search);
    assert.equal(back.view, route.view);
    assert.equal(back.entry, "e1");
    for (const k of ["id", "ids", "free"]) if (route[k]) assert.deepEqual(back[k], route[k]);
  }
  assert.equal(L.parseRoute("/coffee-assistant/compare/a,b,c,d,e").ids.length, 4);
});

const call = (api) => (m) => api.call(m);
await test("paged loading: changes and deletions while loading neither lose nor double", async () => {
  const rows = generate({ count: 23 });
  const api = backend({ one: rows });
  const store = L.createStore();
  let page = 0;
  api.subscribe((m) => store.applyChange(m.change), { entry_id: "one" });
  await L.loadIndex(call(api), store, {
    entryId: "one", limit: 5,
    onPage: () => {
      page++;
      if (page === 1) api.change("one", "deleted", store.list()[4].id); // the cursor itself
      if (page === 2) api.change("one", "added", makeRow("new", NOW, {}));
      if (page === 3) api.change("one", "deleted", api.data.get("one").at(-1).id); // not loaded yet
    },
  });
  const want = api.data.get("one").map((r) => r.id).sort();
  assert.deepEqual(store.list().map((r) => r.id).sort(), want);
  assert.equal(store.complete, true);
});

await test("a row changed during loading is not overwritten by an older page", async () => {
  const rows = generate({ count: 12 });
  const api = backend({ one: rows });
  const store = L.createStore();
  const last = rows.at(-1);
  api.beforePage = (m) => { if (m.before) store.applyChange({ kind: "updated", brew_id: last.id, row: { ...last, excluded: true } }); };
  await L.loadIndex(call(api), store, { entryId: "one", limit: 5 });
  assert.equal(store.get(last.id).excluded, true);
});
