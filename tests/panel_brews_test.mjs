// The Brews view: rows that draw themselves while scrolling, sorting by every
// column, the search field; and the recipe list of "same shots".
import assert from "node:assert/strict";
import { PANEL_PATH, launch, openPanel, settle, ORIGIN } from "./panel_helper.mjs";
import { generate, makeRow } from "./panel_data.mjs";

const defined = new Map();
globalThis.customElements = { define: (n, c) => defined.set(n, c), get: (n) => defined.get(n) };
await import(PANEL_PATH);
const L = defined.get("coffee-assistant-panel").logic;
const browser = await launch();

const run = async (name, fn) => {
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
const ui = async (name, fn) => (browser ? run(name, fn) : console.log("skip - no Playwright:", name));

const day = (n) => Date.parse("2026-12-20T08:00:00Z") - n * 86400e3;
// one row; ``n`` days old, ``change(row)`` shapes it
const row = (id, n, change = () => {}, opts = {}) => {
  const r = makeRow(id, day(n), { grind: 13, recipe: 0, ...opts });
  change(r);
  return r;
};
const named = (bean, recipe, profile, change = () => {}) => (r) => {
  r.bean = bean && { id: bean, name: bean };
  r.recipe = recipe && { id: recipe, name: recipe, modified: false };
  r.profile = profile && { id: profile, name: profile, rev: "1" };
  change(r);
};
const sr = (p, sel) => p.locator(sel);
const url = (p) => p.url().slice(ORIGIN.length);
const q = "[data-q]";
const rows = (p) => p.locator("[data-key=list] [data-key^=r-]");
const ids = (p) => rows(p).evaluateAll((els) => els.map((e) => e.dataset.key.slice(2)));
const scrollTop = (p, v) => p.evaluate((v) => { const r = window.__panel.shadowRoot.querySelector(".root"); if (v !== undefined) r.scrollTop = v; return r.scrollTop; }, v);
const frames = (p) => p.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
const focusState = (p) => p.evaluate(() => { const a = window.__panel.shadowRoot.activeElement; return a && { q: a.dataset.q !== undefined, value: a.value, start: a.selectionStart, end: a.selectionEnd }; });
const arrive = (p, id, change = {}) => p.evaluate(([id, change]) => {
  const r = structuredClone(window.__backend.data.get("one")[0]);
  Object.assign(r, { id, start: "2026-12-22T11:00:00.000Z" }, change);
  window.__backend.change("one", "added", r);
}, [id, change]);
// scroll to the end until every one of ``total`` rows is drawn
const toEnd = async (p, total) => {
  for (let i = 0; i < 400; i++) {
    const state = await p.evaluate(async (total) => {
      const root = window.__panel.shadowRoot.querySelector(".root");
      const before = root.scrollHeight - root.clientHeight;
      root.scrollTop = before;
      const at = root.scrollTop;
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      // rows drawn below leave the position alone
      return { at, now: root.scrollTop, n: root.querySelectorAll("[data-key=list] [data-key^=r-]").length, total };
    }, total);
    assert.equal(state.now, state.at, "no jump");
    if (state.n === total) return;
  }
  assert.fail("the end was not reached");
};

/* ---- S1: the recipe list of "same shots" ---- */

await ui("S1: the recipes are in alphabetical order, numbers naturally, none without a name in front, equal names together", async (panel) => {
  for (const po of [false, true]) {
    const names = ["zeta", "Recipe 10", "beta", "Recipe 9", "Ärger", "Twin", "Twin"];
    const list = names.map((n, i) => row(`s${i}`, i, (r) => { r.recipe = { id: `id${i}`, name: n, modified: false }; }, { po }));
    const none = row("none", 20, (r) => { r.recipe = null; r.bean = { id: "b", name: "Bean" }; }, { po });
    const { page } = await panel({ stations: { one: { rows: [...list, none] } }, path: "/coffee-assistant/same/none" });
    assert.deepEqual(await sr(page, "#ca-rec option").allInnerTexts(), ["Ärger", "beta", "Recipe 9", "Recipe 10", "Twin", "Twin (2)", "zeta", "Ohne Rezept: Bean"]);
    // opened by the tab: the recipe of the newest brew, as before
    await sr(page, "[data-act=tab][data-v=same]").click();
    await settle(page);
    assert.equal(await sr(page, "#ca-rec option:checked").innerText(), "zeta");
  }
});

/* ---- S3: rows while scrolling ---- */

for (const [width, total] of [[1280, 63], [390, 63], [1280, 5000], [390, 5000]]) {
  await ui(`S3: scrolling to the end draws all ${total} brews at ${width} px; back and a new brew keep the place; a filter starts at the top`, async (panel) => {
    const { page } = await panel({ stations: { one: { count: total, gapHours: 2 } }, width, height: 820 });
    await page.waitForFunction(() => !window.__panel.shadowRoot.querySelector(".skel"), null, { timeout: 60000 });
    const first = await rows(page).count();
    assert.ok(first >= 10 && first < total, `starts with a part: ${first}`);
    // the next rows are there before the end of the list is on screen
    for (let i = 1; i <= 12; i++) {
      await scrollTop(page, i * 500);
      await frames(page);
      const gap = await page.evaluate(() => {
        const s = window.__panel.shadowRoot, end = s.querySelector("[data-key=more]");
        return end ? end.getBoundingClientRect().top - s.querySelector(".root").getBoundingClientRect().bottom : 1e9;
      });
      assert.ok(gap > 0, `the end is not on screen at step ${i}: ${gap}`);
    }
    await toEnd(page, total);
    const all = await ids(page);
    assert.equal(new Set(all).size, total);
    assert.equal(await sr(page, "[data-act=more]").count(), 0);

    // back from a brew: the same rows and the same place
    await scrollTop(page, 1500);
    await frames(page);
    const at = await scrollTop(page);
    const open = sr(page, `[data-act=open][data-id="${all[30]}"]`).first();
    await open.evaluate((el) => el.click());
    await settle(page);
    assert.match(url(page), /\/brew\//);
    await page.goBack();
    await settle(page);
    assert.equal(await rows(page).count(), total);
    assert.equal(await scrollTop(page), at);

    // a new brew while scrolled down: what is on screen stays where it is
    const where = () => page.evaluate((id) => window.__panel.shadowRoot.querySelector(`[data-key="r-${id}"]`).getBoundingClientRect().top, all[30]);
    const y = await where();
    await arrive(page, "fresh");
    await settle(page);
    assert.equal((await ids(page))[0], "fresh");
    assert.ok(Math.abs(await where() - y) < 2, `${await where()} was ${y}`);

    // a new filter or sorting starts at the top with the first rows
    await scrollTop(page, 0);
    await sr(page, "[data-key=chip-grind]").click();
    await sr(page, "[data-f=grind][data-v='13']").click();
    await settle(page);
    const filtered = await rows(page).count();
    assert.ok(filtered < 100, `the first rows again: ${filtered}`);
    assert.ok(await scrollTop(page) < 100);
  });
}

await ui("S3: a sorting starts at the top; a tall window is filled without scrolling; the button is for who cannot scroll", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 300 } }, width: 390, height: 820 });
  await toEnd(page, 300);
  await page.locator("select[data-change=sort]").selectOption("dur:1");
  await settle(page);
  assert.ok(await rows(page).count() < 100);
  assert.ok(await scrollTop(page) < 300, `at the start of the list: ${await scrollTop(page)}`);
  const tall = await panel({ stations: { one: { count: 70 } }, height: 4000 });
  assert.equal(await rows(tall.page).count(), 70);
  // unseen, but in the page for a screen reader, and shown when focused
  const short = await panel({ stations: { one: { count: 300 } } });
  const more = sr(short.page, "[data-act=more]");
  assert.equal(await more.evaluate((el) => getComputedStyle(el).opacity), "0");
  const n = await rows(short.page).count();
  await more.focus();
  await short.page.keyboard.press("Enter");
  await settle(short.page);
  assert.ok(await rows(short.page).count() > n);
});

/* ---- S4: sorting by every column ---- */

const sorted = (list, key, dir, opts) => L.sortRows(list, key, dir, opts).map((r) => r.id);

await run("S4: names by the alphabet (bean, then recipe), numbers by value; no value last both ways; equal: newest first", () => {
  const list = [
    row("a", 0, named("beta", "Zig", "Profile 10")),
    row("b", 1, named("Beta", "apple", "Profile 9")),
    row("c", 2, named("Ärger", "m", "flat")),
    row("d", 3, named(null, "a", null)),
    row("e", 4, named("beta", null, "Profile 9")),
    row("f", 5, named("beta", "Zig", null)),
  ];
  assert.deepEqual(sorted(list, "bean", 1, { lang: "de" }), ["c", "b", "a", "f", "e", "d"]);
  assert.deepEqual(sorted(list, "bean", -1, { lang: "de" }), ["a", "f", "b", "e", "c", "d"]);
  assert.deepEqual(sorted(list, "prof", 1, { lang: "en" }), ["c", "b", "e", "a", "d", "f"]);
  assert.deepEqual(sorted(list, "prof", -1, { lang: "en" }), ["a", "b", "e", "c", "d", "f"]);
  assert.deepEqual(sorted(list, "prof", 1, { lang: "en", profileLabel: (s) => (s === "flat" ? "zz" : s) }), ["b", "e", "a", "c", "d", "f"], "by the name as shown");
  list.forEach((r, i) => { r.yield = i < 2 ? 36 : i === 2 ? null : 40 + i; });
  assert.deepEqual(sorted(list, "yield", 1), ["a", "b", "d", "e", "f", "c"]);
  assert.deepEqual(sorted(list, "yield", -1), ["f", "e", "d", "a", "b", "c"]);
});

await ui("S4: every column but the curve has a sorting header, both directions, first tap by its kind; the phone offers the same", async (panel) => {
  const stations = { one: { count: 25, pourover: 0, oldFrom: 25 } };
  const { page } = await panel({ stations, width: 1400 });
  const heads = await page.locator("thead th").evaluateAll((ths) => ths.map((th) => [th.querySelector("button")?.dataset.v || null, th.innerText.trim()]));
  const keys = heads.map((h) => h[0]).filter(Boolean);
  assert.deepEqual(keys, ["date", "bean", "prof", "grind", "yield", "dur", "peakP", "rate"]);
  assert.equal(heads.filter((h) => !h[0] && h[1]).length, 1, "only the curve has a title without a button");
  const data = await page.evaluate(() => window.__backend.data.get("one"));
  for (const k of keys.slice(1).concat("date")) {
    const first = k === "bean" || k === "prof" ? 1 : -1;
    for (const dir of [first, -first]) {
      await page.locator(`[data-act=sortBy][data-v=${k}]`).click();
      await settle(page, 60);
      assert.equal(await page.locator(`th:has([data-v=${k}])`).getAttribute("aria-sort"), dir > 0 ? "ascending" : "descending", `${k} ${dir}`);
      assert.equal(await page.locator("th[aria-sort=none]").count(), keys.length - 1);
      const got = await ids(page);
      assert.deepEqual(got, sorted(data, k, dir, { lang: "de" }).slice(0, got.length), `${k} ${dir}`);
    }
  }
  const phone = await panel({ stations, width: 390 });
  const values = await phone.page.locator("select[data-change=sort] option").evaluateAll((o) => o.map((x) => x.value));
  assert.deepEqual([...values].sort(), keys.flatMap((k) => [`${k}:1`, `${k}:-1`]).sort());
  const labels = await phone.page.locator("select[data-change=sort] option").allInnerTexts();
  assert.equal(new Set(labels).size, labels.length);
  for (const v of ["bean:1", "prof:-1", "yield:1", "grind:-1", "rate:1"]) {
    await phone.page.locator("select[data-change=sort]").selectOption(v);
    await settle(phone.page);
    const [k, d] = v.split(":");
    const got = await ids(phone.page);
    assert.deepEqual(got, sorted(data, k, Number(d), { lang: "de" }).slice(0, got.length), v);
  }
  // a station with a scale only: no columns it has no data for
  const scale = await panel({ stations: { one: { count: 10, stage: "scale" } }, width: 390 });
  const few = await scale.page.locator("select[data-change=sort] option").evaluateAll((o) => o.map((x) => x.value.split(":")[0]));
  assert.ok(!few.includes("peakP") && !few.includes("prof"), String(few));
});

/* ---- S5: search ---- */

await run("S5: every word in the bean, recipe or profile name; case and accents do not matter", () => {
  const list = [
    row("a", 0, named("Marlo", "Dawn Recipe", "Flat")),
    row("b", 1, named("Marlo", "Other", "Flat")),
    row("c", 2, named("Café Süß", null, "Bloom")),
    row("d", 3, named(null, null, null)),
  ];
  const find = (text, opts) => L.searchRows(list, text, opts).map((r) => r.id);
  assert.deepEqual(find("marlo dawn"), ["a"]);
  assert.deepEqual(find("  DAWN   marlo "), ["a"]);
  assert.deepEqual(find("flat marlo"), ["a", "b"]);
  assert.deepEqual(find("cafe suss"), ["c"]);
  assert.deepEqual(find("süss"), ["c"]);
  assert.deepEqual(find("uss"), ["c"]);
  assert.deepEqual(find("zzz"), []);
  assert.deepEqual(find(""), ["a", "b", "c", "d"]);
  assert.deepEqual(find("klassisch", { profileLabel: (s) => (s === "Bloom" ? "Klassisch" : s) }), ["c"], "the profile as shown");
});

const beans = () => [
  ...Array.from({ length: 3 }, (_, i) => row(`n${i}`, i, named("Marlo", "Dawn", "Flat", (r) => { r.grind = i ? 13 : 12; }))),
  ...Array.from({ length: 4 }, (_, i) => row(`o${i}`, 10 + i, named("Other", "Plain", "Bloom"))),
];

await ui("S5: the list, the summary and the filter counts follow what is typed; the field keeps focus and cursor", async (panel) => {
  for (const width of [1180, 390]) {
    const { page } = await panel({ stations: { one: { rows: beans() } }, width, height: 820 });
    const field = sr(page, q);
    assert.equal(await field.getAttribute("aria-label"), "Bohne, Rezept oder Brühprofil suchen");
    assert.equal(await sr(page, "[data-act=clearQ]").isVisible(), false);
    await field.click();
    await page.keyboard.type("marlo dawn", { delay: 5 });
    await settle(page);
    assert.deepEqual(await ids(page), ["n0", "n1", "n2"]);
    assert.deepEqual(await focusState(page), { q: true, value: "marlo dawn", start: 10, end: 10 });
    assert.match(await sr(page, "[data-key=sum]").innerText(), /3\s*\n?\s*von 7/);
    // typing in the middle stays in the middle, also when a brew arrives
    await field.evaluate((el) => el.setSelectionRange(5, 5));
    await arrive(page, "fresh", { grind: 13, bean: { id: "x", name: "Marlo" }, recipe: { id: "s", name: "Dawn" } });
    await settle(page);
    assert.deepEqual(await focusState(page), { q: true, value: "marlo dawn", start: 5, end: 5 });
    assert.deepEqual(await ids(page), ["fresh", "n0", "n1", "n2"]);
    // counts of the filters are of what the search lets through; both apply
    await sr(page, "[data-key=chip-grind]").click();
    assert.equal(await sr(page, "[data-f=grind][data-v='12'] small").innerText(), "1");
    await sr(page, "[data-f=grind][data-v='12']").click();
    await settle(page);
    assert.deepEqual(await ids(page), ["n0"]);
    // back from a brew the search stays
    await sr(page, "[data-act=open]").first().evaluate((el) => el.click());
    await settle(page);
    await page.goBack();
    await settle(page);
    assert.equal(await field.inputValue(), "marlo dawn");
    assert.deepEqual(await ids(page), ["n0"]);
    // no match: the empty state; its button empties search and filters
    await field.fill("nothing like this");
    await settle(page);
    assert.equal(await sr(page, "[data-key=nomatch]").count(), 1);
    assert.equal((await focusState(page)).value, "nothing like this");
    await sr(page, "[data-key=nomatch] [data-act=resetF]").click();
    await settle(page);
    assert.equal(await field.inputValue(), "");
    assert.equal(await rows(page).count(), 8);
    assert.equal(await sr(page, "[data-key=clear]").count(), 0);
    // "clear all" for a search alone, x in the field, Escape
    await field.fill("other");
    await settle(page);
    await sr(page, "[data-key=clear]").click();
    await settle(page);
    assert.equal(await field.inputValue(), "");
    await field.fill("other");
    await sr(page, "[data-act=clearQ]").click();
    await settle(page);
    assert.equal(await field.inputValue(), "");
    assert.equal((await focusState(page)).q, true);
    await page.keyboard.type("oth");
    await page.keyboard.press("Escape");
    await settle(page);
    assert.equal(await field.inputValue(), "");
    assert.equal(await rows(page).count(), 8);
  }
});

await ui("S5: composed input (IME) and a banner that comes and goes leave the field alone", async (panel) => {
  const { page } = await panel({ stations: { one: { rows: beans() } } });
  await sr(page, q).click();
  const cdp = await page.context().newCDPSession(page);
  for (const text of ["m", "ma", "mar"]) await cdp.send("Input.imeSetComposition", { text, selectionStart: text.length, selectionEnd: text.length });
  await settle(page);
  assert.deepEqual(await ids(page), ["n0", "n1", "n2"]);
  await arrive(page, "fresh");
  await settle(page);
  await cdp.send("Input.insertText", { text: "marlo" });
  await settle(page);
  assert.deepEqual(await focusState(page), { q: true, value: "marlo", start: 5, end: 5 });
  await page.evaluate(() => window.__connection.emit("disconnected"));
  await settle(page);
  assert.equal(await sr(page, "[data-key=offline]").count(), 1);
  await page.evaluate(() => window.__connection.emit("ready"));
  await page.waitForFunction(() => !window.__panel.shadowRoot.querySelector("[data-key=offline], .skel"));
  await settle(page);
  assert.deepEqual(await focusState(page), { q: true, value: "marlo", start: 5, end: 5 });
});

/* ---- S8 ---- */

await ui("S8 R5: an old brew without a pump start is marked as from the timer in same shots too", async (panel) => {
  const list = [row("new", 0), ...[1, 2].map((i) => row(`old${i}`, i, () => {}, { old: true }))];
  for (const r of list) { r.bean = { id: null, name: "Bean" }; r.recipe = { id: null, name: "Recipe" }; r.profile = { id: "p", name: "Profile", rev: null }; }
  const { page } = await panel({ stations: { one: { rows: list } }, path: "/coffee-assistant/same/old1", lang: "en" });
  const old = await sr(page, "[data-key=m-old2]").innerText();
  assert.match(old, /older, profile not saved/);
  assert.match(old, /from the timer/);
  assert.doesNotMatch(await sr(page, "[data-key=m-new]").innerText(), /from the timer/);
});

await ui("S8 R6: at 390 px search and chips take the whole width, a chosen filter reads in full, 'clear all' follows", async (panel) => {
  const long = "A bean with a very long name that has sixty characters in all";
  const list = [row("a", 0, named(long, "Recipe", "Profile")), row("b", 1, named("Short", "Recipe", "Profile"))];
  const { page } = await panel({ stations: { one: { rows: list } }, width: 390, height: 820 });
  await sr(page, "[data-key=chip-bean]").click();
  await sr(page, `[data-f=bean][data-v="${long}"]`).click();
  await sr(page, "[data-act=panel][data-v='']").click();
  await settle(page);
  const box = (s) => sr(page, s).evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, right: r.right, bottom: r.bottom, over: el.scrollWidth - el.clientWidth }; });
  const search = await box("[data-key=search]"), strip = await box("[data-key=filters]"), chip = await box("[data-key=chip-bean]"), clear = await box("[data-key=clear]");
  assert.ok(Math.abs(search.w - 366) <= 1, `search ${search.w}`);
  assert.ok(search.bottom <= strip.y + 1);
  assert.ok(Math.abs(strip.w - 390) <= 1, `strip ${strip.w}`);
  assert.ok(chip.x >= 0 && chip.right <= 390 && chip.over === 0, JSON.stringify(chip));
  assert.ok(clear.y >= strip.bottom - 1 && clear.right <= 390);
});

/* ---- review of 1.6.0b3 ---- */

// the focused element, the row it is in, and whether it is on screen
const where = (p) => p.evaluate(() => {
  const s = window.__panel.shadowRoot, a = s.activeElement;
  if (!a) return null;
  const box = a.getBoundingClientRect(), root = s.querySelector(".root").getBoundingClientRect();
  return { act: a.dataset.act, row: a.closest("[data-key^=r-]")?.dataset.key.slice(2) || null, seen: box.top >= root.top && box.bottom <= root.bottom };
});

await ui("P1: 'show more' by keyboard goes on with the first new row, on screen, also on the last step", async (panel) => {
  for (const width of [1180, 390]) {
    const { page } = await panel({ stations: { one: { count: 75 } }, width, height: 820 });
    await page.waitForFunction(() => !window.__panel.shadowRoot.querySelector(".skel"));
    const more = sr(page, "[data-act=more]");
    for (let step = 0; step < 2 && await more.count(); step++) {
      // reached by keyboard: the button stays where it is
      await page.keyboard.press("Shift");
      await more.evaluate((el) => el.focus({ focusVisible: true }));
      await frames(page);
      await settle(page);
      assert.equal((await where(page)).act, "more");
      assert.ok((await where(page)).seen, `the button stays on screen (${width}, ${step})`);
      const drawn = await ids(page);
      await page.keyboard.press("Enter");
      await frames(page);
      await settle(page);
      const at = await where(page), all = await ids(page);
      assert.ok(all.length > drawn.length);
      assert.deepEqual({ act: at.act, row: at.row, seen: at.seen }, { act: "open", row: all[drawn.length], seen: true }, `${width}, step ${step}`);
    }
    assert.equal(await more.count(), 0, "the last step was taken");
  }
});

await run("C2: letters that do not split into base and mark are found too", () => {
  const list = [
    row("a", 0, named("Brødre", "Łódź", "Đà Lạt")),
    row("b", 1, named("Æther", "Œuvre", "Þórr")),
  ];
  const find = (text) => L.searchRows(list, text).map((r) => r.id);
  for (const text of ["brodre", "lodz", "da lat", "BRØDRE", "łódź"]) assert.deepEqual(find(text), ["a"], text);
  for (const text of ["aether", "oeuvre", "thorr", "Æ"]) assert.deepEqual(find(text), ["b"], text);
});

await ui("C3: Escape in the empty search field closes the open filter panel", async (panel) => {
  const { page } = await panel({ stations: { one: { rows: beans() } } });
  await sr(page, "[data-key=chip-grind]").click();
  await sr(page, q).fill("nai");
  await sr(page, q).press("Escape");
  await settle(page);
  assert.equal(await sr(page, q).inputValue(), "");
  assert.equal(await sr(page, "[data-key=fpanel]").count(), 1, "a filled field is emptied first");
  await sr(page, q).press("Escape");
  await settle(page);
  assert.equal(await sr(page, "[data-key=fpanel]").count(), 0);
});

await ui("C4: the number of hits is announced once typing pauses", async (panel) => {
  const { page } = await panel({ stations: { one: { rows: beans() } } });
  const live = sr(page, "[data-key=hits]");
  assert.equal(await live.getAttribute("role"), "status");
  await page.evaluate(() => {
    const el = window.__panel.shadowRoot.querySelector("[data-key=hits]");
    window.__said = [];
    new MutationObserver(() => window.__said.push(el.textContent)).observe(el, { childList: true, characterData: true, subtree: true });
  });
  const said = () => page.evaluate(() => window.__said);
  await sr(page, q).click();
  await page.keyboard.type("marlo", { delay: 60 });
  assert.deepEqual(await said(), [], "nothing while typing");
  await settle(page, 1200);
  assert.deepEqual(await said(), ["3 Treffer"]);
  // redrawn without a change: not said again
  await arrive(page, "fresh");
  await sr(page, "[data-key=chip-grind]").click();
  await settle(page, 1200);
  assert.deepEqual(await said(), ["3 Treffer"]);
  await sr(page, q).fill("marlo dawn zzz");
  await settle(page, 1200);
  assert.equal(await live.textContent(), "0 Treffer");
  assert.equal((await live.boundingBox()).width, 1, "not shown");
});

await ui("O1: the mark of the timer in the time column breaks between words only", async (panel) => {
  const list = [row("new", 0), row("old", 1, () => {}, { old: true })];
  for (const lang of ["de", "en"]) {
    for (const width of [1180, 1024, 768]) {
      const { page } = await panel({ stations: { one: { rows: list } }, width, lang });
      const broken = await sr(page, "[data-key=r-old] small").evaluateAll((els) => {
        const out = [];
        for (const el of els.filter((e) => /Zeitmessung|from the timer/.test(e.textContent))) {
          const node = el.firstChild, box = el.closest("td").getBoundingClientRect();
          for (const m of node.data.matchAll(/\S+/g)) {
            const range = document.createRange();
            range.setStart(node, m.index);
            range.setEnd(node, m.index + m[0].length);
            const rects = [...range.getClientRects()];
            if (rects.length !== 1 || rects[0].right > box.right || rects[0].left < box.left) out.push(m[0]);
          }
        }
        return { n: els.filter((e) => /Zeitmessung|from the timer/.test(e.textContent)).length, out };
      });
      assert.equal(broken.n, 1, `${lang} ${width}`);
      assert.deepEqual(broken.out, [], `${lang} ${width}`);
    }
  }
});

await browser?.close();
