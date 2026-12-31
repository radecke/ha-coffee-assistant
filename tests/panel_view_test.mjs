// The analysis panel in a browser: every view for espresso and pour-over and
// for each hardware stage, addresses and the back key, changes while a view is
// open, loading, themes and widths, with the card file's own brew view, rating
// and delete dialog. Skips without Playwright.
import assert from "node:assert/strict";
import { launch, openPanel, settle, ORIGIN } from "./panel_helper.mjs";
import { STAGES } from "./panel_data.mjs";

const browser = await launch();
if (!browser) {
  console.log("skip - no Playwright");
  process.exit(0);
}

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

const text = (p) => p.evaluate(() => window.__panel.shadowRoot.querySelector("main").innerText);
const q = (p, sel) => p.locator(sel); // Playwright pierces the shadow root
const count = (p, sel) => p.locator(sel).count();
const url = (p) => p.url().slice(ORIGIN.length);
const scroll = (p, v) => p.evaluate((v) => { const r = window.__panel.shadowRoot.querySelector(".root"); if (v !== undefined) r.scrollTop = v; return r.scrollTop; }, v);
const overflow = (p) => p.evaluate(() => { const r = window.__panel.shadowRoot.querySelector(".root"); return r.scrollWidth - r.clientWidth; });
const PATHS = (id, ids) => ["/coffee-assistant", `/coffee-assistant/brew/${id}`, `/coffee-assistant/same/${id}`, `/coffee-assistant/same/${id}?free=grind`, `/coffee-assistant/compare/${ids}`, "/coffee-assistant/trends"];

for (const stage of STAGES) {
  await test(`stage ${stage}: every view shows only what the station has, after a reload of its address`, async (panel) => {
    for (const path of PATHS("b00030", "b00030,b00029")) {
      const { page } = await panel({ stations: { one: { count: 30, stage, pourover: 0, oldFrom: 30 } }, path });
      await page.reload();
      await page.waitForFunction(() => window.__panel?.shadowRoot.querySelector("main"));
      await settle(page);
      assert.equal(url(page), path);
      const s = await text(page);
      assert.ok(s.length > 40, path);
      assert.doesNotMatch(s, /undefined|NaN|\[object/, path);
      const pressure = stage === "pressure" || stage === "esp32";
      if (!pressure) assert.doesNotMatch(s, /Druck|bar\b|Widerstand/, `${stage} ${path}\n${s}`);
      if (stage === "scale") assert.doesNotMatch(s, /Brühprofil|Phasen|Pumpenstart|ab Zeitmessung/, `${stage} ${path}`);
      if (stage !== "esp32") assert.doesNotMatch(s, /Kesseltemperatur/);
      assert.doesNotMatch(s, /Channeling/i);
    }
  });
}

await test("pour-over in every view: its own metrics, m:ss, no comparison across methods", async (panel) => {
  for (const path of PATHS("b00020", "b00020,b00019")) {
    const { page } = await panel({ stations: { one: { count: 20, pourover: 1, oldFrom: 20 } }, path });
    const s = await text(page);
    assert.doesNotMatch(s, /undefined|NaN|Erster Tropfen|1\. Tropfen|Puck|ab erstem|ab Zeitmessung/, path);
    assert.match(s, /\d:\d\d|Gewicht/, path);
  }
  const { page } = await panel({ stations: { one: { count: 20, pourover: 0.5 } } });
  const methods = await page.evaluate(() => window.__backend.data.get("one").slice(0, 10).map((r) => [r.id, r.method]));
  await q(page, `[data-act=pick][data-id="${methods[0][0]}"]`).click();
  const other = methods.find((m) => m[1] !== methods[0][1]);
  assert.equal(await q(page, `[data-act=pick][data-id="${other[0]}"]`).isDisabled(), true);
});

await test("mixed history: old and new brews, missing fields, long names", async (panel) => {
  const stations = { one: { count: 30, oldFrom: 10, pourover: 0.2 } };
  for (const width of [1180, 1024, 768, 390]) {
    for (const path of PATHS("b00030", "b00030,b00029")) {
      const { page } = await panel({ stations, width, height: 820, path, lang: "en" });
      await page.evaluate(() => {
        for (const r of window.__backend.data.get("one").slice(0, 6)) {
          Object.assign(r, { bean: null, recipe: null, profile: null, grind: null, yield: null, ratio: null, duration: null });
          window.__backend.change("one", "updated", r.id);
        }
      });
      await settle(page);
      assert.doesNotMatch(await text(page), /undefined|NaN|\[object/, `${width} ${path}`);
      assert.equal(await overflow(page), 0, `no sideways scroll at ${width} ${path}`);
    }
  }
});

await test("back key equals the back arrow; filters, scroll position and selection survive", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 60, pourover: 0 } } });
  await q(page, "[data-key=chip-grind]").click();
  await q(page, "[data-f=grind][data-v='13']").click();
  await q(page, "[data-act=panel][data-v='']").click();
  await q(page, "[data-act=pick]").nth(1).click();
  await scroll(page, 250);
  for (const back of [() => page.goBack(), () => q(page, "[data-act=back]").click()]) {
    await q(page, "tbody tr:nth-child(5) .lnk").first().click();
    assert.match(url(page), /\/brew\/b/);
    assert.match(await text(page), /Blättern in der gefilterten Liste/);
    // paging replaces the step: one "back" returns to the list
    await q(page, "[data-act=step]").first().click();
    await q(page, "[data-act=step]").first().click();
    await back();
    await settle(page);
    assert.equal(url(page), "/coffee-assistant");
    assert.equal(await scroll(page), 250);
    assert.match(await text(page), /Mahlgrad: 13/);
    assert.equal(await count(page, "[data-act=pick][aria-checked=true]"), 1);
  }
});

await test("a new brew while the list is open: filters, scroll and selection stay, nothing is reloaded", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 40, pourover: 0 } } });
  await q(page, "[data-act=pick]").first().click();
  await q(page, "[data-key=chip-rate]").click();
  await scroll(page, 300);
  await settle(page);
  const drawn = await count(page, "tbody tr"); // as far as scrolling has drawn
  assert.equal(drawn, 40, "scrolled near the end: every row is drawn");
  const before = await page.evaluate(() => window.__backend.log.filter((m) => m.type.endsWith("brew_index")).length);
  await page.evaluate(() => {
    const row = structuredClone(window.__backend.data.get("one")[0]);
    Object.assign(row, { id: "fresh", start: "2026-12-22T11:00:00.000Z" });
    window.__backend.change("one", "added", row);
  });
  await settle(page);
  assert.equal(await page.evaluate(() => window.__backend.log.filter((m) => m.type.endsWith("brew_index")).length), before);
  assert.equal(await scroll(page), 300);
  assert.equal(await count(page, "[data-act=pick][aria-checked=true]"), 1);
  assert.equal(await count(page, "tbody tr"), 41);
  assert.equal(await count(page, "[data-key=r-fresh]"), 1);
  assert.equal(await count(page, "[data-key=fpanel]"), 1);
});

await test("a message without a change reloads the rows and keeps the view as it is", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 40 } } });
  await q(page, "[data-act=pick]").first().click();
  await scroll(page, 200);
  await page.evaluate(() => { window.__backend.data.get("one")[0].grind = 99; window.__backend.push("one", {}); });
  await settle(page, 900);
  assert.match(await text(page), /99/);
  assert.equal(await scroll(page), 200);
  assert.equal(await count(page, "[data-act=pick][aria-checked=true]"), 1);
});

await test("deleting the open brew goes to its neighbour and says so", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 20 } }, path: "/coffee-assistant/brew/b00010" });
  await page.evaluate(() => window.__backend.change("one", "deleted", "b00010"));
  await settle(page);
  assert.equal(url(page), "/coffee-assistant/brew/b00009");
  assert.match(await text(page), /Der Bezug wurde gelöscht/);
  // by its own dialog
  await q(page, "[data-act=askDelete]").click();
  const dialog = q(page, "coffee-assistant-delete-dialog");
  assert.match(await dialog.locator(".confirm").innerText(), /löschen/i);
  // cancelling leaves the brew alone
  await dialog.locator(".confirm-actions button").first().click();
  assert.equal(await dialog.locator(".confirm").isVisible(), false);
  assert.equal(await page.evaluate(() => window.__backend.log.filter((m) => m.type === "coffee_assistant.delete_brew").length), 0);
  await q(page, "[data-act=askDelete]").click();
  await dialog.locator(".confirm-actions button").last().click();
  await settle(page);
  assert.deepEqual(await page.evaluate(() => window.__backend.log.filter((m) => m.type === "coffee_assistant.delete_brew").map((m) => [m.brew_id, m.entry_id])), [["b00009", "one"]]);
  assert.equal(url(page), "/coffee-assistant/brew/b00008");
  assert.match(await text(page), /18 \/ 18|\d+ \/ 18/);
});

await test("the last brew deleted shows the empty state; an unknown address says so", async (panel) => {
  const one = await panel({ stations: { one: { count: 1 } }, path: "/coffee-assistant/brew/b00001" });
  await one.page.evaluate(() => window.__backend.change("one", "deleted", "b00001"));
  await settle(one.page);
  assert.match(await text(one.page), /Noch keine Bezüge/);
  const two = await panel({ path: "/coffee-assistant/brew/nothing" });
  assert.match(await text(two.page), /gibt es nicht/);
});

await test("detail: the card parts get the brew, the notes and the target; the previous chart never shows", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 20, pourover: 0, oldFrom: 20 } }, path: "/coffee-assistant/brew/b00020" });
  const got = await page.evaluate(() => {
    const root = window.__panel.shadowRoot, view = root.querySelector("coffee-assistant-brew-view"), rating = root.querySelector("coffee-assistant-rating");
    return { brew: view.brew.id, notes: view.notes, max: view.maxPressure, entry: rating.target.entry_id, rated: rating.brew.id };
  });
  assert.deepEqual([got.brew, got.max, got.entry, got.rated], ["b00020", 12, "one", "b00020"]);
  assert.match(got.notes.dose, /^Soll 18 g$/);
  await q(page, "[data-act=step]").first().click();
  await settle(page);
  assert.deepEqual(await page.evaluate(() => window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").handed), [null, "b00020", null, "b00019"]);
  await q(page, "[data-act=toggleExcluded]").click();
  await settle(page);
  assert.match(await text(page), /nicht ausgewertet/);
  assert.equal(await page.evaluate(() => window.__backend.data.get("one").find((r) => r.id === "b00019").excluded), true);
});

await test("rating through the card's element reaches the row", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 5, pourover: 0 } }, path: "/coffee-assistant/brew/b00005" });
  await q(page, "coffee-assistant-rating").getByRole("button", { name: /^9\b/ }).or(q(page, "coffee-assistant-rating").getByRole("radio", { name: /^9\b/ })).first().click();
  await settle(page, 300);
  assert.equal(await page.evaluate(() => window.__backend.data.get("one").find((r) => r.id === "b00005").rating.overall), 9);
  await q(page, "[data-act=back]").click();
  await settle(page);
  assert.equal(await q(page, "[data-key=r-b00005] .rate").innerText(), "9");
});

await test("the resistance chart reads out at the time of the card's chart", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 5, pourover: 0, oldFrom: 5 } }, path: "/coffee-assistant/brew/b00005" });
  const val = q(page, "[data-res-val]");
  assert.equal(await val.innerText(), "bar je g/s");
  const chart = q(page, "coffee-assistant-brew-view svg.chart, coffee-assistant-brew-view .chart svg").first();
  const box = await chart.boundingBox();
  await page.evaluate(() => window.__panel.shadowRoot.addEventListener("coffee-brew-view-hover", (ev) => { window.__t = ev.detail.t; }));
  await page.mouse.move(box.x + box.width * 0.7, box.y + box.height * 0.5);
  await settle(page);
  assert.match(await val.innerText(), /^\d+,\d bar je g\/s$/);
  const x = () => page.evaluate(() => window.__panel.shadowRoot.querySelector("[data-res-cross]").getBoundingClientRect().x);
  assert.equal(await q(page, "[data-res-cross]").getAttribute("visibility"), "visible");
  // at the card's time, on the card's time axis
  const want = await page.evaluate(() => {
    const g = window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").geometry;
    const left = window.__panel.shadowRoot.querySelector("[data-res-cross]").ownerSVGElement.getBoundingClientRect().x;
    return left + g.padLeft + ((window.__t - g.tMin) / (g.tMax - g.tMin)) * (g.width - g.padLeft - g.padRight);
  });
  assert.ok(Math.abs((await x()) - want) < 2, `${await x()} ${want}`);
  assert.ok(Math.abs(want - (box.x + box.width * 0.7)) < 30, "near the pointer");
  // a redraw keeps it
  await page.evaluate(() => window.__backend.change("one", "updated", "b00004"));
  assert.match(await val.innerText(), /^\d+,\d bar/);
  await page.mouse.move(box.x + box.width * 0.7, 5);
  await settle(page);
  assert.equal(await val.innerText(), "bar je g/s");
  assert.equal(await q(page, "[data-res-cross]").getAttribute("visibility"), "hidden");
});

await test("the bean column keeps its width at every panel width", async (panel) => {
  for (const width of [1000, 1024, 1110, 1180, 1199, 1200, 1440]) {
    const { page } = await panel({ stations: { one: { count: 30, pourover: 0 } }, width });
    const bean = await page.evaluate(() => [...window.__panel.shadowRoot.querySelectorAll("thead th")].find((th) => /Bohne/.test(th.textContent)).getBoundingClientRect().width);
    assert.ok(bean >= 140, `${width}: ${bean}`);
  }
});

await test("a rating without a connection says so", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 5, pourover: 0 } }, path: "/coffee-assistant/brew/b00005" });
  // what home-assistant-js-websocket rejects with when the socket is gone: a code, or an object with it
  await page.evaluate(() => { const call = window.__backend.call.bind(window.__backend); window.__reject = 3; window.__backend.call = (m) => (m.type.endsWith("brew_update") ? Promise.reject(window.__reject) : call(m)); });
  const rating = q(page, "coffee-assistant-rating");
  await rating.getByRole("button", { name: /^9\b/ }).or(rating.getByRole("radio", { name: /^9\b/ })).first().click();
  await settle(page, 300);
  assert.match(await rating.locator(".error-text").innerText(), /keine Verbindung/);
  await page.evaluate(() => { window.__reject = { error: { code: 3, message: "Connection lost" } }; });
  await rating.locator(".retry").click();
  await settle(page, 300);
  assert.match(await rating.locator(".error-text").innerText(), /keine Verbindung/);
});

await test("a station that went away says so at the next step and comes back", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 5, pourover: 0 } } });
  await page.evaluate(() => { const call = window.__backend.call.bind(window.__backend); window.__away = true; window.__backend.call = (m) => (window.__away && m.type.endsWith("/stations") ? Promise.resolve({ stations: [] }) : call(m)); });
  await q(page, "[data-act=tab][data-v=trends]").click();
  await settle(page, 300);
  assert.match(await q(page, "main").innerText(), /lädt noch/);
  await page.evaluate(() => { window.__away = false; });
  await settle(page, 3500);
  assert.match(await q(page, "main").innerText(), /Was schmeckt wie/);
});

await test("same shots and comparison: release, mark from the timer, pick, remove", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 40, pourover: 0, oldFrom: 30 } }, path: "/coffee-assistant/same/b00040" });
  const members = () => count(page, ".mem");
  const locked = await members();
  await q(page, "[data-act=free][data-v=grind]").click();
  await settle(page);
  assert.ok((await members()) > locked);
  assert.match(url(page), /free=grind/);
  assert.match(await text(page), /Wirkung von Mahlgrad/);
  await q(page, "[data-act=older]").click();
  await settle(page);
  assert.match(await text(page), /älter, Profil nicht gesichert/);
  await q(page, "[data-act=align][data-v=drop]").click();
  assert.equal(await count(page, "[data-act=align][data-v=drop][aria-pressed=true]"), 1);
  const cmp = await panel({ stations: { one: { count: 20, pourover: 0, oldFrom: 10 } }, path: "/coffee-assistant/compare/b00020,b00005,b00018" });
  assert.match(await text(cmp.page), /ab Zeitmessung/);
  const dashes = await cmp.page.evaluate(() => [...window.__panel.shadowRoot.querySelectorAll("[data-plot] [data-line]")].map((p) => p.getAttribute("stroke-dasharray")));
  assert.equal(new Set(dashes).size, 3);
  await q(cmp.page, "[data-key=table] [data-act=pick]").first().click();
  await settle(cmp.page);
  assert.equal(url(cmp.page), "/coffee-assistant/compare/b00005,b00018");
});

await test("trends: own filters, colours instead of one median across recipes, keyboard picks a point", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 80, pourover: 0 } }, path: "/coffee-assistant/trends" });
  assert.match(await text(page), /Rezept: Recipe/);
  await q(page, "[data-act=resetF]").click();
  assert.match(await text(page), /nur für ein einzelnes Rezept/);
  assert.equal(await count(page, "[data-median]"), 0);
  await q(page, "[data-scatter]").focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Enter");
  await settle(page);
  assert.match(url(page), /\/brew\//);
  await page.goBack();
  await settle(page);
  assert.doesNotMatch(await text(page), /Rezept: Recipe/);
});

await test("loading: placeholders until all pages are there, a deletion meanwhile", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 1200 } }, hold: true });
  assert.match(await text(page), /lädt … 500 von 1200/);
  assert.ok((await count(page, ".skel")) >= 4);
  await page.evaluate(() => { window.__backend.change("one", "deleted", "b01200"); window.__release(); });
  await page.waitForFunction(() => !window.__panel.shadowRoot.querySelector(".skel"));
  assert.match(await text(page), /von 1199/);
});

await test("connection lost and back, station switch, integration still loading", async (panel) => {
  const { page } = await panel({ stations: { one: { count: 5 }, two: { count: 3 } } });
  await page.evaluate(() => window.__connection.emit("disconnected"));
  assert.match(await text(page), /Verbindung unterbrochen/);
  await page.evaluate(() => window.__connection.emit("ready"));
  await settle(page);
  assert.doesNotMatch(await text(page), /Verbindung unterbrochen/);
  assert.equal(await count(page, "tbody tr"), 5);
  await q(page, "select[data-change=station]").selectOption("two");
  await settle(page);
  assert.equal(url(page), "/coffee-assistant?entry_id=two");
  assert.equal(await count(page, "tbody tr"), 3);
  const single = await panel({ stations: { one: { count: 3 } } });
  assert.equal(await count(single.page, "select[data-change=station]"), 0);
  const none = await panel({ stations: {} });
  assert.match(await text(none.page), /lädt noch/);
});

await test("themes: light, dark and one without modes keep text and series readable", async (panel) => {
  const lum = (page, sel, prop) => page.evaluate(([sel, prop]) => getComputedStyle(window.__panel.shadowRoot.querySelector(sel))[prop], [sel, prop]);
  const custom = "--primary-color:#e91e63;--primary-text-color:#eee;--card-background-color:#202030;";
  for (const [opts, ramp] of [[{ theme: "light" }, "light"], [{ theme: "dark" }, "dark"], [{ themeCss: custom }, "dark"]]) {
    const { page } = await panel({ ...opts, stations: { one: { count: 12, pourover: 0, oldFrom: 12 } }, path: "/coffee-assistant/compare/b00012,b00011" });
    const stroke = await page.evaluate(() => window.__panel.shadowRoot.querySelector("[data-plot] [data-line]").getAttribute("stroke"));
    assert.equal(stroke, ramp === "light" ? "#257de0" : "#338ced");
    assert.notEqual(await lum(page, ".card", "backgroundColor"), await lum(page, ".card", "color"));
  }
});

await test("keyboard, names and hit areas", async (panel) => {
  for (const width of [1180, 390]) {
    for (const path of PATHS("b00020", "b00020,b00019")) {
      const { page } = await panel({ stations: { one: { count: 20, pourover: 0 } }, width, path });
      const bad = await page.evaluate(() => [...window.__panel.shadowRoot.querySelectorAll("button,select,input")]
        .filter((el) => el.offsetParent)
        .filter((el) => {
          const r = el.getBoundingClientRect();
          const name = el.getAttribute("aria-label") || el.textContent.trim() || el.labels?.[0]?.textContent || el.getAttribute("data-change");
          return !name || r.height < 43.5 || r.width < 43.5;
        })
        .map((el) => el.outerHTML.slice(0, 120)));
      assert.deepEqual(bad, [], `${width} ${path}`);
    }
  }
  const { page } = await panel({});
  await q(page, "[data-key=chip-grind]").focus();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Escape");
  assert.equal(await count(page, "[data-key=fpanel]"), 0);
  assert.equal(await page.evaluate(() => window.__panel.shadowRoot.activeElement.dataset.key), "chip-grind");
});

await test("a cached card without the shared parts asks for a reload; leaving the panel changes nothing", async (panel) => {
  const old = await panel({ cardJs: "customElements.define('coffee-assistant-brew-card', class extends HTMLElement {});" });
  assert.match(await text(old.page), /neu laden/);
  const { page } = await panel({ path: "/coffee-assistant/trends" });
  await page.evaluate(() => { history.pushState(null, "", "/lovelace/0"); window.dispatchEvent(new CustomEvent("location-changed")); });
  assert.equal(await count(page, "[data-key=trend]"), 1);
});

await test("5,000 brews stay fluid", async (panel) => {
  const t0 = Date.now();
  const { page } = await panel({ stations: { one: { count: 5000, gapHours: 2 } } });
  await page.waitForFunction(() => !window.__panel.shadowRoot.querySelector(".skel"), null, { timeout: 30000 });
  const load = Date.now() - t0;
  const ms = await page.evaluate(async () => {
    const root = window.__panel.shadowRoot;
    const time = (f) => { const t = performance.now(); f(); root.querySelector("main").getBoundingClientRect(); return Math.round(performance.now() - t); };
    const click = (s) => () => root.querySelector(s).click();
    const out = {};
    out.openFilter = time(click("[data-key=chip-grind]"));
    out.toggle = time(click("[data-f=grind][data-v='13']"));
    out.sort = time(click("[data-act=sortBy][data-v=dur]"));
    out.change = time(() => window.__backend.change("one", "updated", "b05000"));
    out.open = time(click("tbody .lnk"));
    out.back = time(click("[data-act=tab][data-v=list]"));
    out.same = time(click("[data-act=tab][data-v=same]"));
    out.trends = time(click("[data-act=tab][data-v=trends]"));
    out.allTrend = time(click("[data-act=resetF]"));
    return out;
  });
  console.log(`  5,000 brews: load ${load} ms incl. page and data generation; ms per action`, JSON.stringify(ms));
  for (const [k, v] of Object.entries(ms)) assert.ok(v < 500, `${k} ${v} ms`);
  assert.ok((await count(page, "[data-dots]")) > 0 && /\d{4} Espresso-Bezüge/.test(await text(page)), "trends over thousands");
  const calls = await page.evaluate(() => window.__backend.log.filter((m) => m.type.endsWith("brew_index")).length);
  assert.equal(calls, 10, "one call per page, none for a change");
});

await browser.close();
