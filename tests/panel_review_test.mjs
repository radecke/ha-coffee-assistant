// The analysis panel, what a review of it found: what may be said from a row,
// nothing blanks or jumps on a change, set values that differ read differently,
// one time per brew, and measured sizes of the things that looked wrong.
import assert from "node:assert/strict";
import fs from "node:fs";
import { launch, openPanel, settle } from "./panel_helper.mjs";
import { generate, brewOf } from "./panel_data.mjs";
import { CARD_PATH } from "./pw_helper.mjs";
import { brews, mount } from "./card_shared_harness.mjs";

const browser = await launch();
if (!browser) {
  console.log("skip - no Playwright");
  process.exit(0);
}

const only = process.argv[2];
const test = async (name, fn) => {
  if (only && !name.includes(only)) return;
  const open = [];
  const panel = async (opts) => { const x = await openPanel(browser, opts); open.push(x); await settle(x.page); return x; };
  try {
    await fn(panel);
    for (const x of open) assert.deepEqual(x.errors, [], "page errors");
    console.log("ok -", name);
  } catch (err) {
    console.log("FAIL -", name);
    console.log(String(err.message || err).slice(0, 900));
    process.exitCode = 1;
  }
  for (const x of open) await x.close();
};

const main = (p) => p.evaluate(() => window.__panel.shadowRoot.querySelector("main").innerText);
const all = (p, sel) => p.evaluate((sel) => [...window.__panel.shadowRoot.querySelectorAll(sel)].map((e) => e.innerText.replace(/\s+/g, " ").trim()), sel);
// espresso rows with saved set values; ``change(row, i)``
const rows = (n, change = () => {}, opts = {}) => generate({ count: n, pourover: 0, oldFrom: n, stage: "esp32", ...opts }).map((r, i) => { change(r, i); return r; });
const one = (list) => ({ one: { rows: list } });
const lastCells = (p) => all(p, "[data-key=phases] tbody tr td:last-child");

await test("F2 ended by: the last phase says only what the row proves, the code 'end' says nothing", async (panel) => {
  const list = rows(4, (r, i) => {
    r.end = [null, "target", "manual", null][i];
    const [a, b] = r.phases;
    a.exit = i === 3 ? "end" : "duration";
    b.exit = i === 3 ? "volumetric" : "end";
  });
  const want = [["Zeit", "–"], ["Zeit", "Ziel"], ["Zeit", "von Hand"], ["–", "–"]];
  for (let i = 0; i < 4; i++) {
    const { page } = await panel({ stations: one(list), path: `/coffee-assistant/brew/${list[i].id}` });
    assert.deepEqual(await lastCells(page), want[i], `row ${i}`);
  }
  // "Phase changed by" offers no "end" either
  const { page } = await panel({ stations: one(list) });
  await page.locator("[data-key=chip-more]").click();
  assert.deepEqual(await all(page, "[data-f=exit]"), ["Zeit 3"]);
});

await test("F3 deviation from target: only the row's value; left out is no miss", async (panel) => {
  const list = rows(10, (r, i) => {
    Object.assign(r, { yield: 36.5, target: 36 });
    r.metrics.target_deviation = 0.5;
    if (i === 0) { r.yield = 170; r.metrics.target_deviation = null; r.metrics.drip = null; }
  });
  const d = await panel({ stations: one(list), path: `/coffee-assistant/brew/${list[0].id}` });
  assert.match(await main(d.page), /Zielabweichung\s*\n?\s*–/);
  assert.doesNotMatch(await main(d.page), /134/);
  const l = await panel({ stations: one(list) });
  assert.match(await main(l.page), /Ziel getroffen\s*100\s*%/);
  await l.page.locator("[data-key=chip-more]").click();
  assert.deepEqual(await all(l.page, "[data-f=hit]"), ["ja 9", "nein 0"].slice(0, (await all(l.page, "[data-f=hit]")).length));
  const c = await panel({ stations: one(list), path: `/coffee-assistant/compare/${list[0].id},${list[1].id}` });
  const dev = await all(c.page, "tbody tr");
  assert.equal(dev.find((t) => t.startsWith("Zielabweichung")), "Zielabweichung – +0,5 g");
});

// The rating's place on the page and whether the curves are drawn, per frame.
const record = (p) => p.evaluate(() => {
  const root = window.__panel.shadowRoot;
  const seen = (window.__seen = []);
  window.__on = true;
  const frame = () => {
    const rating = root.querySelector("coffee-assistant-rating");
    const view = root.querySelector("coffee-assistant-brew-view");
    const now = [
      Math.round(rating.getBoundingClientRect().top + root.querySelector(".root").scrollTop),
      !!root.querySelector(".res-hold svg path"),
      !!view.shadowRoot.querySelector(".chart svg path") && view.shadowRoot.querySelector("ha-card").style.visibility !== "hidden",
    ].join(" ");
    if (seen.at(-1) !== now) seen.push(now);
    if (window.__on) requestAnimationFrame(frame);
  };
  frame();
});
const stop = (p) => p.evaluate(() => { window.__on = false; return window.__seen; });
const slow = (p) => p.evaluate(() => { const call = window.__backend.call; window.__backend.call = async (m) => { await new Promise((r) => setTimeout(r, 200)); return call(m); }; });
const curveCalls = (p) => p.evaluate(() => window.__backend.log.filter((m) => /\/(brew|brew_curves)$/.test(m.type)).length);

for (const width of [1180, 390]) {
  await test(`F8 ${width}: a rating and "do not evaluate" fetch nothing and move nothing`, async (panel) => {
    const list = rows(6);
    const { page } = await panel({ stations: one(list), width, path: `/coffee-assistant/brew/${list[2].id}` });
    await settle(page, 500);
    await slow(page);
    const before = await curveCalls(page);
    await record(page);
    await page.locator('coffee-assistant-rating .num[data-v="6"]').click();
    await settle(page, 700);
    await page.locator("[data-act=toggleExcluded]").click();
    await settle(page, 700);
    const seen = await stop(page);
    assert.equal(await curveCalls(page), before, "curves fetched again");
    assert.ok(seen.every((s) => s.endsWith("true true")), seen.join(" | "));
    // (on the phone the "not evaluated" tag may take a line of its own: one step, no way back)
    const tops = seen.map((s) => Number(s.split(" ")[0]));
    assert.ok(new Set(tops).size <= (width < 700 ? 2 : 1), seen.join(" | "));
    assert.ok(tops.every((t, i) => !i || t >= tops[i - 1]), seen.join(" | "));
  });
}

await test("F8: a continued brew and a reconnect keep the charts until the new ones are there", async (panel) => {
  const list = rows(6);
  const { page } = await panel({ stations: one(list), path: `/coffee-assistant/brew/${list[2].id}` });
  await settle(page, 500);
  await slow(page);
  const before = await curveCalls(page);
  await record(page);
  await page.evaluate((id) => { const r = window.__backend.data.get("one").find((x) => x.id === id); r.duration += 3; window.__backend.change("one", "updated", id); }, list[2].id);
  await settle(page, 900);
  assert.equal(await curveCalls(page), before + 2, "brew and curves are fetched again");
  await page.evaluate(() => window.__connection.emit("ready"));
  await settle(page, 900);
  const seen = await stop(page);
  assert.ok(seen.every((s) => s.endsWith("true true")), seen.join(" | "));
  assert.equal(new Set(seen.map((s) => s.split(" ")[0])).size, 1, seen.join(" | "));
});

await test("F9 set values that make different groups read differently", async (panel) => {
  const list = rows(12, (r, i) => {
    r.set_target = { type: "ratio", value: i % 2 ? 2.3 : 2.25 };
    r.set_dose = 18;
    r.grind = 13;
    Object.assign(r, { recipe: { id: "r", name: "R", modified: false }, bean: { id: "b", name: "B" }, profile: { id: "p", name: "P", rev: "1" }, values: [] });
  });
  const d = await panel({ stations: one(list), path: `/coffee-assistant/brew/${list[0].id}` });
  assert.ok((await d.page.locator(".stat-note", { hasText: "Soll 1:2,25" }).count()) === 1);
  const { page } = await panel({ stations: one(list), path: `/coffee-assistant/same/${list[0].id}` });
  assert.match((await all(page, "[data-key=k-target]"))[0], /1:2,25/);
  await page.locator("[data-key=k-target]").click();
  await settle(page, 300);
  assert.deepEqual(await all(page, "[data-key=effect] tbody th"), ["1:2,25", "1:2,3"]);
  assert.deepEqual(await all(page, "[data-key=effect] tbody td:first-of-type"), ["6", "6"]);
});

await test("F9 two beans of one name stay two groups", async (panel) => {
  const list = rows(8, (r, i) => {
    Object.assign(r, { bean: { id: `bean${i % 2}`, name: "Same name" }, grind: 13, set_dose: 18, set_target: { type: "ratio", value: 2 }, values: [], profile: { id: "p", name: "P", rev: "1" } });
  });
  const { page } = await panel({ stations: one(list), path: `/coffee-assistant/same/${list[0].id}?free=bean` });
  assert.deepEqual(await all(page, "[data-key=effect] tbody th"), ["Same name", "Same name (2)"]);
});

for (const lang of ["de", "en"]) {
  await test(`F11 ${lang}: one time per brew, as the card writes it, also with the server's zone chosen`, async (panel) => {
    const list = rows(3);
    const x = await panel({ stations: one(list), lang });
    await x.page.evaluate(() => { window.__panel.hass = { ...window.__hass, locale: { ...window.__hass.locale, time_zone: "server" }, config: { time_zone: "Asia/Tokyo" } }; });
    await settle(x.page);
    const clock = (s) => s.match(/\d{2}:\d{2}( [AP]M)?/)[0];
    const inList = clock((await all(x.page, "tbody tr"))[0]);
    const card = await x.page.evaluate(([iso, l]) => customElements.get("coffee-assistant-brew-card").shared.fmt.when({ language: l }, iso), [list[0].start, lang]);
    assert.equal(inList, clock(card));
    await x.page.locator("tbody .lnk").first().click();
    await settle(x.page);
    assert.match(await main(x.page), new RegExp(clock(card)));
  });
}

const viewSize = (p) => p.evaluate(() => {
  const v = window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").shadowRoot;
  return { chart: v.querySelector(".chart").getBoundingClientRect().height };
});

await test("O1 the chart is as high as in the mockup", async (panel) => {
  const list = rows(3);
  for (const [width, height] of [[1180, 310], [390, 250]]) {
    const { page } = await panel({ stations: one(list), width, path: `/coffee-assistant/brew/${list[0].id}` });
    assert.equal((await viewSize(page)).chart, height, String(width));
  }
});

await test("O2 the recipe pill has the card's recipe icon", async (panel) => {
  const list = rows(3);
  const icon = fs.readFileSync(CARD_PATH, "utf8").match(/const ICON_RECIPE = "([^"]+)"/)[1];
  const { page } = await panel({ stations: one(list), path: `/coffee-assistant/brew/${list[0].id}` });
  assert.equal(await page.locator(".pill svg path").getAttribute("d"), icon);
  const box = await page.locator(".pill svg").boundingBox();
  assert.equal(box.width, 16);
});

await test("O3 nothing of the detail line is cut at any width", async (panel) => {
  const list = rows(3, (r) => Object.assign(r, { grind: 14 }));
  // the line's measurements come from the brew as the card reads it
  const brews = Object.fromEntries(list.map((r) => [r.id, { ...brewOf(r), bean: "A bean with a long name that fills the line", grind: 14, grind_step: 1, metrics: { first_drop: 15.3, peak_flow: 3.3, mean_flow: 2.8, flow_cv: 0.1, peak_pressure: 8.6 } }]));
  for (const width of [390, 768, 1180]) {
    for (const lang of ["de", "en"]) {
      const { page } = await panel({ stations: one(list), fixed: { brews }, width, lang, path: `/coffee-assistant/brew/${list[0].id}` });
      await settle(page, 300);
      const cut = await page.evaluate(() => {
        const v = window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").shadowRoot;
        const d = v.querySelector(".detail"), box = d.getBoundingClientRect(), out = [];
        for (const e of d.querySelectorAll("span")) {
          const r = e.getBoundingClientRect();
          if (!r.width || !e.textContent.trim()) continue;
          if (r.right > box.right + 0.5 || r.bottom > box.bottom + 0.5 || e.scrollWidth > e.clientWidth + 1 && e.clientWidth) out.push(e.textContent);
        }
        return { out, text: d.textContent, over: d.scrollWidth - d.clientWidth };
      });
      assert.match(cut.text, /±10/, "the measurements are shown");
      assert.deepEqual([cut.out, cut.over], [[], 0], `${width} ${lang} ${cut.text}`);
    }
  }
});

for (const theme of ["light", "dark"]) {
  await test(`O4 ${theme}: coloured by a value, the selected curve and its key have a dark outline`, async (panel) => {
    const list = rows(12, (r, i) => Object.assign(r, { grind: 12 + (i % 3), bean: { id: "b", name: "B" }, set_dose: 18, set_target: { type: "ratio", value: 2 }, values: [], profile: { id: "p", name: "P", rev: "1" }, recipe: { id: "r", name: "R", modified: false } }));
    const { page } = await panel({ stations: one(list), theme, path: `/coffee-assistant/same/${list[0].id}?free=grind` });
    await settle(page, 300);
    const got = await page.evaluate(() => {
      const root = window.__panel.shadowRoot, css = (e) => e && getComputedStyle(e);
      const probe = document.createElement("i");
      probe.style.color = "var(--primary-text-color)";
      root.appendChild(probe);
      const under = css(root.querySelector('[data-line="under"]')), key = css(root.querySelector('[data-swatch="sel"] path'));
      return { ink: css(probe).color, under: under?.stroke, width: under && parseFloat(under.strokeWidth), key: key?.stroke ?? null };
    });
    assert.deepEqual(got, { ink: got.ink, under: got.ink, width: 7, key: got.ink });
  });
}

await test("O5 the date of a comparison column is one line on the phone", async (panel) => {
  const list = rows(3);
  for (const lang of ["de", "en"]) {
    const { page } = await panel({ stations: one(list), width: 390, lang, path: `/coffee-assistant/compare/${list[0].id},${list[1].id}` });
    const lines = await page.evaluate(() => [...window.__panel.shadowRoot.querySelectorAll("thead th .el.u")].map((e) => {
      const r = document.createRange();
      r.selectNodeContents(e);
      return [new Set([...r.getClientRects()].map((c) => Math.round(c.top))).size, e.scrollWidth - e.clientWidth];
    }));
    assert.deepEqual(lines, [[1, 0], [1, 0]], lang);
  }
});

await test("O6 a ramp shows where it starts, if the phase before controlled the same", async (panel) => {
  const list = rows(2, (r, i) => {
    Object.assign(r.phases[0], { type: i ? "flow" : "pressure", setpoint: 8.5, unit: i ? "g/s" : "bar", ramp: false });
    Object.assign(r.phases[1], { type: "pressure", setpoint: 6, unit: "bar", ramp: true, cap: null });
  });
  const types = async (i) => { const { page } = await panel({ stations: one(list), path: `/coffee-assistant/brew/${list[i].id}` }); return all(page, "[data-key=phases] tbody tr td:first-of-type"); };
  assert.equal((await types(0))[1], "Druck 8,5→6,0 bar");
  assert.equal((await types(1))[1], "Druck →6 bar");
});

await test("O7 list at 1180: the bean column is as wide as in the mockup", async (panel) => {
  const list = rows(5, (r) => Object.assign(r, { recipe: { id: "r", name: "Finca El Mirador Lever 9→6 bar", modified: false }, bean: { id: "b", name: "Finca El Mirador" } }));
  const { page } = await panel({ stations: one(list) });
  const got = await page.evaluate(() => {
    const root = window.__panel.shadowRoot, td = root.querySelector("tbody tr td:nth-child(3)");
    const lines = (e) => Math.round(e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight));
    return { width: Math.round(td.getBoundingClientRect().width), recipe: lines(td.querySelector("small")), heads: [...root.querySelectorAll("thead th")].filter((h) => h.scrollWidth > h.clientWidth).length };
  });
  assert.ok(got.width >= 210, JSON.stringify(got));
  assert.deepEqual([got.recipe, got.heads], [1, 0], JSON.stringify(got));
});

await test("the test page defines the chart palette: pressure is drawn in it", async (panel) => {
  const { page } = await panel({ stations: one(rows(3)) });
  await settle(page, 300);
  const stroke = await page.evaluate(() => getComputedStyle(window.__panel.shadowRoot.querySelector("svg.spark path")).stroke);
  assert.equal(stroke, "rgb(173, 20, 87)");
});

await test("a brew without a usable start: shown as \"–\", the oldest, outside everything by time, and it works", async (panel) => {
  for (const [lang, start] of [["de", null], ["en", undefined], ["de", "not a date"]]) {
    const list = rows(10, (r, i) => { if (i === 0) r.start = start; r.recipe = { id: "r", name: "R", modified: false }; });
    const bad = list[0].id;
    const l = await panel({ stations: one(list), lang });
    const table = await all(l.page, "tbody tr");
    assert.doesNotMatch(await main(l.page), /Invalid|NaN|1970|undefined/);
    assert.ok(table.at(-1).startsWith("–"), `${start}: last, ${table.at(-1)}`);
    // oldest first: it leads
    await l.page.locator("[data-act=sortBy][data-v=date]").click();
    assert.ok((await all(l.page, "tbody tr"))[0].startsWith("–"), "first when oldest first");
    // every period leaves it out
    await l.page.locator("[data-key=chip-range]").click();
    await l.page.locator("[data-f=range][data-v=year]").click();
    assert.equal(await l.page.locator(`[data-key="r-${bad}"]`).count(), 0, "period");

    const d = await panel({ stations: one(list), lang, path: `/coffee-assistant/brew/${bad}` });
    await settle(d.page, 500);
    assert.doesNotMatch(await main(d.page), /Invalid|NaN|1970|undefined/);
    assert.match(await main(d.page), /\b1 \/ 10\b/, "never the newest");
    const card = await d.page.evaluate(() => window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").shadowRoot.querySelector(".when").textContent);
    assert.equal(card, "–");
    await d.page.locator('coffee-assistant-rating .num[data-v="6"]').click();
    await settle(d.page);
    assert.equal(await d.page.evaluate((id) => window.__backend.data.get("one").find((r) => r.id === id).rating.overall, bad), 6);
    await d.page.locator("[data-act=askDelete]").click();
    const asked = await d.page.evaluate(() => window.__panel.shadowRoot.querySelector("coffee-assistant-delete-dialog").shadowRoot.querySelector(".confirm-text").textContent);
    assert.match(asked, /–/);
    assert.doesNotMatch(asked, /Invalid|NaN|1970/);
    await d.page.locator("coffee-assistant-delete-dialog .confirm-ok").click();
    await settle(d.page);
    assert.equal(await d.page.evaluate(() => window.__backend.data.get("one").length), 9);

    for (const path of [`/coffee-assistant/same/${bad}`, `/coffee-assistant/compare/${bad},${list[1].id}`, "/coffee-assistant/trends"]) {
      const x = await panel({ stations: one(list), lang, path });
      await settle(x.page, 300);
      assert.doesNotMatch(await main(x.page), /Invalid|NaN|1970|undefined/, path);
      if (path.endsWith("trends")) {
        await x.page.locator("select[data-change=tx]").selectOption("ts");
        await settle(x.page);
        const points = await x.page.evaluate(() => [...window.__panel.shadowRoot.querySelectorAll("[data-dots]")].reduce((a, p) => a + Number(p.dataset.dots), 0));
        const dated = await x.page.evaluate(() => Number(window.__panel.shadowRoot.querySelector("[data-key=main] p.soft").textContent.match(/\d+/)[0]));
        assert.equal(points, dated);
        assert.ok(points <= 9, "the brew without a start is no point over time");
      }
    }
  }
});

await test("the card: a brew without a usable start in the date line, the paging and the delete dialog", async () => {
  const list = brews(3);
  list[2].start = null;
  const env = await mount(browser, { list, width: 420, viewport: 430, height: 900, language: "de" });
  const p = env.page, q = (sel) => p.evaluate((sel) => window.__card.shadowRoot.querySelector(sel).textContent, sel);
  const older = p.locator("coffee-assistant-brew-card button[aria-label='Älterer Bezug']");
  await older.click();
  await older.click();
  await p.waitForTimeout(200);
  assert.equal(await q(".when"), "–");
  await p.locator("coffee-assistant-brew-card button[aria-label='Diesen Bezug löschen']").first().click();
  assert.match(await q(".confirm-text"), /–/);
  assert.doesNotMatch(await q(".confirm-text"), /Invalid|NaN|1970/);
  assert.deepEqual(env.errors, []);
  await env.ctx.close();
});

// pour-over rows as the backend keeps them: a named profile and a set ratio
const pours = (n, change = () => {}) => generate({ count: n, pourover: 1, oldFrom: n, stage: "esp32" }).map((r, i) => {
  r.profile = { id: "v60", name: "V60 four pours", rev: "r1" };
  change(r, i);
  return r;
});
const inView = (p, sel) => p.evaluate((sel) => [...window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").shadowRoot.querySelectorAll(sel)].map((e) => e.textContent.trim()), sel);
// how often the detail names it, in the panel's own text and in the card's lines
const named = async (p, name) => [await main(p), ...(await inView(p, ".detail"))].join(" | ").split(name).length - 1;

await test("the detail names the brew profile once, espresso and pour-over, also of an old brew", async (panel) => {
  const po = pours(4, (r, i) => { if (i === 1) Object.assign(r, { secured: false, set_target: null, profile: { id: "Old pour", name: "Old pour", rev: null } }); });
  const es = rows(4, (r, i) => { if (i === 1) Object.assign(r, { secured: false, profile: { id: "Old shot", name: "Old shot", rev: null } }); });
  for (const [list, i, name] of [[po, 0, "V60 four pours"], [po, 1, "Old pour"], [es, 0, es[0].profile.name], [es, 1, "Old shot"]]) {
    const { page } = await panel({ stations: one(list), path: `/coffee-assistant/brew/${list[i].id}` });
    await settle(page, 300);
    assert.equal(await named(page, name), 1, name);
  }
});

await test("the set ratio stands under the ratio, from set_target, espresso and pour-over; none without", async (panel) => {
  for (const [list, set, want] of [[pours(3), { type: "ratio", value: 16 }, "Soll 1:16,0"], [rows(3), { type: "ratio", value: 2.5 }, "Soll 1:2,5"], [pours(3), null, ""], [rows(3), null, ""]]) {
    list[0].set_target = set;
    const { page } = await panel({ stations: one(list), path: `/coffee-assistant/brew/${list[0].id}` });
    await settle(page, 300);
    assert.equal((await inView(page, ".stat-note"))[2], want);
  }
});

await test("pour-over: the comparison has a brew profile row, the list column names it", async (panel) => {
  const list = pours(4);
  const c = await panel({ stations: one(list), path: `/coffee-assistant/compare/${list[0].id},${list[1].id}` });
  assert.equal((await all(c.page, "tbody tr")).find((t) => t.startsWith("Brühprofil")), "Brühprofil V60 four pours V60 four pours");
  const l = await panel({ stations: one(list), width: 1180 });
  assert.match((await all(l.page, "tbody tr"))[0], /V60 four pours/);
});

await test("the best shot's line is dotted, its legend key too", async (panel) => {
  const list = rows(5, (r, i) => {
    Object.assign(r, { bean: { id: "b", name: "B" }, recipe: { id: "r", name: "R", modified: false }, grind: 14, profile: { id: "p", name: "P", rev: "1" }, set_target: { type: "ratio", value: 2 }, set_dose: 18, values: [] });
    r.rating = { overall: i === 3 ? 9 : 5, tastes: [] };
  });
  const { page } = await panel({ stations: one(list), path: `/coffee-assistant/same/${list[0].id}` });
  await page.locator("[data-act=best]").click();
  await settle(page, 300);
  const got = await page.evaluate(() => {
    const root = window.__panel.shadowRoot;
    const key = [...root.querySelectorAll("[data-key=legend] span")].find((s) => s.textContent.startsWith("bester Shot"));
    const dash = (id) => root.querySelector(`[data-line="${id}"]`).getAttribute("stroke-dasharray");
    return { best: dash("best"), med: dash("med"), sel: dash("sel"), key: getComputedStyle(key.querySelector("i")).borderTopStyle };
  });
  assert.deepEqual(got, { best: "2 4", med: "6 4", sel: null, key: "dotted" });
});

for (const theme of ["light", "dark"]) {
  await test(`N5 ${theme}: among coloured lines the best shot's dots have a rim in the card colour, its key too`, async (panel) => {
    const list = rows(12, (r, i) => {
      Object.assign(r, { grind: 12 + (i % 3), bean: { id: "b", name: "B" }, set_dose: 18, set_target: { type: "ratio", value: 2 }, values: [], profile: { id: "p", name: "P", rev: "1" }, recipe: { id: "r", name: "R", modified: false } });
      r.rating = { overall: i === 5 ? 9 : 5, tastes: [] };
    });
    const { page } = await panel({ stations: one(list), theme, path: `/coffee-assistant/same/${list[0].id}?free=grind` });
    await page.locator("[data-act=best]").click();
    await settle(page, 300);
    const got = await page.evaluate(() => {
      const root = window.__panel.shadowRoot, css = (e) => e && getComputedStyle(e);
      const probe = document.createElement("i");
      probe.style.color = "var(--card-background-color)";
      root.appendChild(probe);
      const line = root.querySelector('[data-line="best"]'), under = root.querySelector('[data-line="best-under"]');
      const key = [...root.querySelectorAll('[data-swatch="best"] path')];
      return {
        card: css(probe).color,
        under: under && [css(under).stroke, parseFloat(css(under).strokeWidth)],
        below: under && under.nextElementSibling === line,
        dots: [line, key[1]].map((e) => e && e.getAttribute("stroke-dasharray")),
        key: key[0] ? css(key[0]).stroke : null,
      };
    });
    assert.deepEqual(got, { card: got.card, under: [got.card, 7], below: true, dots: ["2 4", "2 4"], key: got.card });
    if (process.env.SHOTS) await page.locator("[data-key=plot]").screenshot({ path: `${process.env.SHOTS}/best-${theme}.png` });
  });
}

await browser.close();
