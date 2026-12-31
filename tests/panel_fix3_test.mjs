// Fix round 3 of the analysis panel: one brew time per brew (from the pump
// start), every recipe in "same shots", one "clear all" in every view that
// narrows, and "unknown" phase type only without any known one.
import assert from "node:assert/strict";
import { PANEL_PATH, launch, openPanel, settle, ORIGIN } from "./panel_helper.mjs";
import { makeRow } from "./panel_data.mjs";

const defined = new Map();
globalThis.customElements = { define: (n, c) => defined.set(n, c), get: (n) => defined.get(n) };
await import(PANEL_PATH);
const L = defined.get("coffee-assistant-panel").logic;
const browser = await launch();

const test = async (name, fn) => {
  const open = [];
  const panel = async (opts) => { const x = await openPanel(browser, opts); open.push(x); await settle(x.page); return x; };
  try {
    await fn(panel);
    for (const x of open) assert.deepEqual(x.errors, [], "page errors");
    console.log("ok -", name);
  } catch (err) {
    console.log("FAIL -", name);
    console.log(err);
    process.exitCode = 1;
  }
  for (const x of open) await x.close();
};
const ui = async (name, fn) => (browser ? test(name, fn) : console.log("skip - no Playwright:", name));

const day = (n) => Date.parse("2026-12-20T08:00:00Z") - n * 86400e3;
// brews of one setting; ``change(row, i)`` shapes them
const brews = (n, change = () => {}, opts = {}) => Array.from({ length: n }, (_, i) => {
  const r = makeRow(`r${String(n - i).padStart(3, "0")}`, day(i), { grind: 13, recipe: 0, ...opts });
  Object.assign(r, { bean: { id: "b", name: "Bean" }, recipe: { id: "rec", name: "Recipe", modified: false } });
  if (!opts.old && !opts.po) Object.assign(r, { profile: { id: "p", name: "Profile", rev: "1" }, set_dose: 18, set_target: { type: "ratio", value: 2 }, values: [] });
  change(r, i);
  return r;
});
// timer 34.9 s, pump 0.4 s before it: 35.3 s from the pump start, first drop 13.4 s
const shot = (r) => {
  Object.assign(r, { duration: 34.9, pump_offset: 0.4, shot_time: 35.3 });
  Object.assign(r.metrics, { first_drop: 13.0, time_to_peak_pressure: 9.0 });
  r.rating = { overall: 7, tastes: ["sweet"] };
};
const L_ctx = (rows) => L.makeFilterContext({ rows, day: L.dayNumberer("Europe/Berlin"), now: day(0) });
const apply = (rows, f) => L.applyFilters(rows, f, L.filterDefs(), L_ctx(rows)).map((r) => r.id);

const main = (p) => p.evaluate(() => window.__panel.shadowRoot.querySelector("main").innerText);
const sr = (p, sel) => p.locator(sel);
const url = (p) => p.url().slice(ORIGIN.length);

/* ---- B1: the time from the pump start ---- */

await test("B1: filter, sorting, trends and tastes take the time from the pump start", () => {
  const rows = brews(9, shot);
  rows.push(...brews(1, (r) => { r.id = "plain"; Object.assign(r, { duration: 35.1, pump_offset: null, shot_time: null }); }));
  assert.equal(apply(rows, { dur: ["gt35"] }).length, 10, "34.9 s on the timer is 35.3 s");
  // without a pump start the timer's time stays, and sorts below 35.3 s
  assert.equal(L.sortRows(rows, "dur", 1)[0].id, "plain");
  assert.equal(L.trendModel(rows, { ty: "dur", tx: "grind" }).points.filter((p) => p.b === 35.3).length, 9);
  assert.equal(L.trendModel(rows, { ty: "first", tx: "grind" }).points.filter((p) => p.b === 13.4).length, 9);
  assert.equal(L.trendModel(rows, { tx: "dur", ty: "yield" }).points.filter((p) => p.a === 35.3).length, 9);
  const sweet = L.tasteTable(rows.slice(0, 9))[0];
  assert.deepEqual([sweet.dur, sweet.first], [35.3, 13.4]);
});

await test("B1: pour-over and brews without a pump start are as stored; halves round as in the card", () => {
  const po = brews(1, (r) => Object.assign(r, { duration: 180, pump_offset: null }), { po: true })[0];
  assert.equal(L.timeOf(po), 180);
  const none = brews(1, (r) => Object.assign(r, { duration: 30, pump_offset: null, shot_time: null }))[0];
  none.metrics.first_drop = 6.2;
  assert.deepEqual([L.timeOf(none), L.firstDropOf(none)], [30, 6.2]);
  // Python: round(6.0 + 0.25, 1) == 6.2 and round(6.5 + 0.25, 1) == 6.8
  const at = (first_drop, pump_offset) => L.firstDropOf({ pump_offset, metrics: { first_drop } });
  assert.deepEqual([at(6.0, 0.25), at(6.5, 0.25), at(13, 0.4)], [6.2, 6.8, 13.4]);
});

await ui("B1: one time and one first drop per brew in every view", async (panel) => {
  const rows = brews(9, shot);
  const stations = { one: { rows } };
  const clean = (s, where) => {
    assert.match(s, /35,3/, where);
    assert.doesNotMatch(s, /34,9|13,0 s|(^|\s)9,0 s/, `${where}\n${s}`);
  };
  for (const path of ["/coffee-assistant", "/coffee-assistant/brew/r009", "/coffee-assistant/same/r009", "/coffee-assistant/compare/r009,r008"]) {
    const { page } = await panel({ stations, path });
    const s = await main(page);
    if (path.includes("/brew/")) assert.doesNotMatch(s, /34,9|13,0 s/, path); // its time is in the card, below
    else clean(s, path);
    if (path.includes("same") || path.includes("compare")) assert.match(s, /13,4 s/, path);
  }
  const phone = await panel({ stations, width: 390 });
  clean(await main(phone.page), "list 390");
  const { page } = await panel({ stations, path: "/coffee-assistant/brew/r009" });
  // the card's tile and detail line, the note under the tile, the metrics
  const card = await page.evaluate(() => [...window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").shadowRoot.querySelectorAll(".stats, .detail, ha-card")].map((e) => e.innerText).join("\n"));
  clean(card, "card view");
  assert.match(card, /13,4 s/);
  assert.match(card, /gleiche Shots \(9\): 35,3 s/);
  const s = await main(page);
  assert.match(s, /Erster Tropfen\s+13,4 s/);
  assert.match(s, /Höchstdruck nach\s+9,4 s/);
  assert.match(s, /Zeit gegen gleiche Shots\s+0,0 s/);
  const tr = await panel({ stations, path: "/coffee-assistant/trends" });
  await sr(tr.page, "[data-scatter]").focus();
  await tr.page.keyboard.press("ArrowRight");
  await tr.page.locator("select[data-change=ty]").selectOption("dur");
  await sr(tr.page, "[data-scatter]").focus();
  await tr.page.keyboard.press("ArrowRight");
  const t = await main(tr.page);
  clean(t, "trends");
  assert.match(t, /13,4 s/, "taste table");
});

/* ---- B2: every recipe in "same shots" ---- */

// one old brew per recipe name, newest first
const oldOf = (name, n, change = () => {}) => brews(n, (r, i) => {
  r.id = `${name}${i}`;
  r.recipe = { id: null, name, modified: false };
  r.bean = { id: null, name: "Bean" };
  r.profile = { id: "Profile", name: "Profile", rev: null };
  change(r, i);
}, { old: true });

await test("B2: every recipe with evaluated brews, with its newest secured brew, else its newest", () => {
  const rows = [
    ...brews(2, (r, i) => { r.id = `new${i}`; r.start = new Date(day(5 + i)).toISOString(); r.recipe = { id: "n", name: "Secured", modified: false }; }),
    ...oldOf("Secured", 1), // newer than the secured ones
    ...oldOf("Deleted", 3),
    ...oldOf("Skipped", 2, (r) => { r.excluded = true; }),
    ...oldOf("Half", 2, (r, i) => { r.excluded = i === 0; }),
    ...oldOf("None", 2, (r) => { r.recipe = null; }),
  ];
  const picks = L.recipePicks(rows).picks;
  assert.deepEqual(picks.map((p) => [p.ref.recipe.name, p.ref.id]).sort(), [["Deleted", "Deleted0"], ["Half", "Half1"], ["Secured", "new0"]]);
});

await test("B2: two recipes under one name stay two", () => {
  const rows = [
    ...brews(1, (r) => { r.id = "a"; r.recipe = { id: "one", name: "Twin", modified: false }; }),
    ...brews(1, (r) => { r.id = "b"; r.start = new Date(day(1)).toISOString(); r.recipe = { id: "two", name: "Twin", modified: false }; }),
    ...oldOf("Twin", 1),
  ];
  assert.deepEqual(L.recipePicks(rows).picks.map((p) => p.ref.id), ["a", "b"]);
});

await test("B2: an old reference compares with the older brews at once", () => {
  const rows = [...oldOf("A", 4), ...oldOf("B", 2)];
  assert.equal(L.sameView(rows, rows[0], [], false).all.length, 4);
  const secured = brews(1, (r) => { r.id = "s"; r.start = new Date(day(-1)).toISOString(); r.recipe.name = "A"; r.bean.name = "Bean"; r.grind = rows[0].grind; r.profile.name = rows[0].profile?.name ?? "Profile"; });
  const all = [...secured, ...rows];
  assert.equal(L.sameView(all, secured[0], [], false).all.length, 1, "a secured reference asks for them");
});

await ui("B2: the picker offers old recipes; an old one opens with its brews and a note", async (panel) => {
  const rows = [
    ...brews(2, (r, i) => { r.id = `new${i}`; r.start = new Date(day(-2 + i)).toISOString(); r.recipe = { id: "n", name: "Secured", modified: false }; }),
    ...oldOf("Secured", 1),
    ...oldOf("Old one", 5, (r, i) => { r.start = new Date(day(1 + i)).toISOString(); }),
    ...oldOf("Old two", 2, (r, i) => { r.start = new Date(day(9 + i)).toISOString(); }),
  ];
  const { page } = await panel({ stations: { one: { rows } }, path: "/coffee-assistant/same/new0" });
  const options = () => sr(page, "#ca-rec option").allInnerTexts();
  assert.deepEqual(await options(), ["Old one", "Old two", "Secured"]); // by name, not by the newest brew
  assert.equal(await sr(page, "[data-key=oldtoo]").count(), 1);
  assert.equal(await sr(page, "[data-key=oldref]").count(), 0);
  await sr(page, "#ca-rec").selectOption({ label: "Old one" });
  await settle(page);
  assert.equal(await sr(page, ".mem").count(), 5);
  assert.match(await main(page), /5 Bezüge/);
  assert.match(await sr(page, "[data-key=oldref]").innerText(), /nur Bohne, Mahlgrad, Rezeptname und Profilname/);
  assert.equal(await sr(page, "[data-key=oldtoo]").count(), 0);
  // the button of the detail names what it opens
  const d = await panel({ stations: { one: { rows } }, path: "/coffee-assistant/brew/Old one0", lang: "en" });
  assert.match(await main(d.page), /Same shots \(5\)/);
});

/* ---- B3: one "clear all" ---- */

const rect = (page, sel) => page.evaluate((s) => { const r = window.__panel.shadowRoot.querySelector(s)?.getBoundingClientRect(); return r && { x: r.x, y: r.y, w: r.width, h: r.height, right: r.right }; }, sel);
const focused = (page) => page.evaluate(() => { const a = window.__panel.shadowRoot.activeElement; return a && (a.dataset.key || a.id || a.tagName); });
const button = "[data-key=clear]";

await ui("B3: the same button in the three views, wide and narrow, only with something to clear", async (panel) => {
  const stations = { one: { count: 40, pourover: 0 } };
  for (const [width, lang, name, theme] of [[1180, "de", "Alle löschen", "light"], [390, "en", "Clear all", "dark"]]) {
    const views = {};
    const list = await panel({ stations, width, lang, theme });
    assert.equal(await sr(list.page, button).count(), 0);
    await sr(list.page, "[data-key=chip-grind]").click();
    await sr(list.page, "[data-f=grind][data-v='13']").click();
    views.list = list.page;
    views.trends = (await panel({ stations, width, lang, theme, path: "/coffee-assistant/trends" })).page; // starts on one recipe
    const same = await panel({ stations, width, lang, theme, path: "/coffee-assistant/same/b00040" });
    assert.equal(await sr(same.page, button).count(), 0);
    await sr(same.page, "[data-act=free][data-v=grind]").click();
    views.same = same.page;
    const look = new Set(), right = new Set();
    for (const [view, page] of Object.entries(views)) {
      await settle(page);
      assert.equal(await sr(page, button).innerText(), name, view);
      assert.equal(await sr(page, `${button} svg.i`).count(), 1);
      const b = await rect(page, button);
      assert.ok(b.h >= 43.5 && b.w >= 43.5 && b.x >= 0 && b.right <= width, `${view} ${width} ${JSON.stringify(b)}`);
      right.add(Math.round(b.right));
      look.add(await sr(page, button).evaluate((el) => { const s = getComputedStyle(el); return [el.className, s.borderColor, s.fontWeight, s.borderRadius, el.innerHTML].join("|"); }));
      // at the top of the view's first row; on the phone the filter chips keep
      // the width and the button follows below them
      const top = await rect(page, "[data-key=tools]");
      if (width < 700 && view !== "same") assert.ok(b.y >= top.y + top.h - 1, view);
      else assert.ok(Math.abs(b.y - top.y) <= 3, view);
      assert.equal(await page.evaluate(() => { const r = window.__panel.shadowRoot.querySelector(".root"); return r.scrollWidth - r.clientWidth; }), 0);
    }
    assert.deepEqual([look.size, right.size], [1, 1], `${width}: ${[...right]}`);
  }
});

await ui("B3: by keyboard it clears the view's filters; focus stays in the page, sorting and comparison stay", async (panel) => {
  const stations = { one: { count: 40, pourover: 0 } };
  const { page } = await panel({ stations });
  await sr(page, "[data-act=pick]").first().click();
  await sr(page, "[data-act=sortBy][data-v=dur]").click();
  await sr(page, "[data-key=chip-grind]").click();
  await sr(page, "[data-f=grind][data-v='13']").click();
  await sr(page, "[data-key=chip-range]").click();
  await sr(page, "input[data-change=span0]").fill("2026-01-01");
  await sr(page, button).focus();
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  assert.equal(await focused(page), "clear");
  assert.notEqual(await sr(page, button).evaluate((el) => getComputedStyle(el).outlineStyle), "none");
  await page.keyboard.press("Enter");
  await settle(page);
  assert.equal(await sr(page, button).count(), 0);
  assert.doesNotMatch(await main(page), /Mahlgrad: 13|2026-01-01 bis/);
  assert.equal(await focused(page), "chip-bean");
  assert.equal(await sr(page, "th[aria-sort=descending] [data-v=dur]").count(), 1);
  assert.match(await sr(page, "[data-key=selbar]").innerText(), /1 von 4/);
});

await ui("B3: same shots locks every released value and keeps the recipe", async (panel) => {
  const rows = [...oldOf("First", 3), ...oldOf("Other", 3, (r, i) => { r.start = new Date(day(10 + i)).toISOString(); r.grind = 12 + i; })];
  const { page } = await panel({ stations: { one: { rows } }, path: "/coffee-assistant/same/Other0?free=grind", lang: "en" });
  const recipe = () => sr(page, "#ca-rec option:checked").innerText();
  assert.equal(await recipe(), "Other");
  assert.equal(await sr(page, ".mem").count(), 3);
  await sr(page, button).focus();
  await page.keyboard.press("Space");
  await settle(page);
  assert.equal(url(page), "/coffee-assistant/same/Other0");
  assert.equal(await sr(page, button).count(), 0);
  assert.equal(await sr(page, ".key.free").count(), 0);
  assert.equal(await recipe(), "Other");
  assert.equal(await focused(page), "k-grind");
});

await ui("B3: a filter whose chip is gone can still be cleared", async (panel) => {
  const { page } = await panel({ stations: { one: { rows: brews(3, (r, i) => { r.excluded = i === 0; }) } } });
  await sr(page, "[data-key=chip-more]").click();
  await sr(page, "[data-f=off][data-v=excluded]").click();
  await page.evaluate(() => { const r = window.__backend.data.get("one").find((x) => x.excluded); r.excluded = false; window.__backend.change("one", "updated", r.id); });
  await settle(page);
  assert.equal(await sr(page, "[data-key=chip-off]").count(), 0);
  await sr(page, button).click();
  assert.equal(await sr(page, "tbody tr").count(), 3);
});

/* ---- B4: phase type "unknown" ---- */

const typed = (types) => (r) => { r.phases = types.map((type, index) => ({ index, name: `P${index}`, type, setpoint: null, unit: "", cap: null, ramp: false, start: index * 5, duration: 5, water: 0, mean_pressure: null, exit: null })); };

await test("B4: unknown only without any known phase type", () => {
  const rows = [
    ...brews(1, (r) => { r.id = "gap"; typed(["pressure", null, "flow"])(r); r.secured = false; }),
    ...brews(1, (r) => { r.id = "a7"; typed(["pressure", "pause", "flow"])(r); r.secured = false; }),
    ...brews(1, (r) => { r.id = "none"; typed([null, null])(r); }),
    ...brews(1, (r) => { r.id = "empty"; typed([])(r); r.secured = false; }),
  ];
  assert.deepEqual(apply(rows, { ptype: ["unknown"] }), ["none", "empty"]);
  assert.deepEqual(apply(rows, { ptype: ["pressure", "flow"] }), ["gap", "a7"]);
  assert.deepEqual(apply(rows, { ptype: ["pressure", "flow", "pause"] }), ["a7"]);
});

/* ---- O9: the time axis of several brews ---- */

await ui("O9: a sample just before the pump start opens no interval before 0; real data there stays", async (panel) => {
  const rows = brews(3, (r) => Object.assign(r, { duration: 30, pump_offset: 0.2, shot_time: 30.2 }));
  // timer clock: the first sample lies ``lead`` seconds before the pump start
  const curves = (lead) => {
    const t = [-0.2 - lead, 0.4, 8, 16, 24, 30];
    return { profile: t.map((x, i) => [x, i * 6, i ? 2 : 0]), pressure: t.map((x, i) => [x, i]), power: null, power_measured: null, resistance: null };
  };
  const axis = (page) => page.evaluate(() => {
    const svg = window.__panel.shadowRoot.querySelector("[data-plot]");
    const ticks = [...svg.querySelectorAll("text[text-anchor=middle]")].map((t) => t.textContent);
    const lefts = [...svg.querySelectorAll("[data-line]")].map((p) => p.getBBox().x);
    return { first: ticks[0], left: Math.min(...lefts), plot: Number(svg.querySelector("line.gl").getAttribute("x1")) };
  });
  for (const width of [1180, 390]) {
    for (const path of ["/coffee-assistant/same/r003", "/coffee-assistant/compare/r003,r002"]) {
      for (const [lead, first] of [[0.06, "0 s"], [0.57, "0 s"], [3, width < 500 ? "−10 s" : "−5 s"]]) {
        const fixed = { curves: Object.fromEntries(rows.map((r) => [r.id, curves(r.id === "r002" ? lead : 0)])) };
        const { page } = await panel({ stations: { one: { rows } }, fixed, path, width });
        for (const met of ["f", "p"]) {
          await sr(page, `[data-act=met][data-v=${met}]`).click();
          const a = await axis(page);
          assert.equal(a.first, first, `${width} ${path} ${met} ${lead}`);
          assert.ok(a.left >= a.plot - 0.5, `nothing left of the plot: ${a.left} < ${a.plot}`);
        }
        await sr(page, "[data-act=align][data-v=drop]").click();
        assert.match((await axis(page)).first, /^−/, "from the first drop");
      }
    }
  }
});

if (browser) await browser.close();
