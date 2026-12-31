// The detail view's head (the brew card's order, nothing on top of anything),
// its replay icon against the card's, and the Brews table's date column.
import assert from "node:assert/strict";
import { launch, openPanel, settle } from "./panel_helper.mjs";
import { generate, curvesOf, brewOf } from "./panel_data.mjs";

const browser = await launch();
if (!browser) {
  console.log("skip - no Playwright");
  process.exit(0);
}
const only = process.argv[2];
const test = async (name, fn) => {
  if (only && !name.includes(only)) return;
  const open = [];
  const panel = async (opts) => { const x = await openPanel(browser, opts); open.push(x); await settle(x.page, 500); return x; };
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

const LONG = "A recipe with a very long name that also has sixty character";
const NOSPACE = "Arecipewithaverylongnamethathasnospacesatallandsixtycharacte";

// The boxes of everything in the head, and what is cut inside it.
const head = (p) => p.evaluate(() => {
  const root = window.__panel.shadowRoot;
  const h = root.querySelector('[data-key="d-head"]');
  const card = root.querySelector('[data-key="d-top"]').getBoundingClientRect();
  const parts = { back: '[data-act="back"]', title: "h2", pill: ".pill", tag: ".tag", del: '[data-act="askDelete"]', replay: '[data-act="replay"]', older: '[data-act="step"]:first-of-type', count: ".grp span", newer: '[data-act="step"]:last-of-type' };
  const boxes = {};
  for (const [name, sel] of Object.entries(parts)) {
    [...root.querySelectorAll('[data-key="d-head"] ' + sel + ', [data-key="d-tags"] ' + sel)].forEach((el, i) => {
      const r = el.getBoundingClientRect();
      boxes[name + (i || "")] = { x: r.x, y: r.y, r: r.right, b: r.bottom, w: r.width, h: r.height, cut: el.scrollWidth - el.clientWidth };
    });
  }
  const cuts = [...root.querySelectorAll('[data-key="d-head"] h2, .pill .el, .grp span')].filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent);
  const count = root.querySelector(".grp span").getClientRects().length;
  return { boxes, cuts, count, card: { x: card.x, r: card.right }, page: root.querySelector(".root").scrollWidth - root.querySelector(".root").clientWidth, text: h.textContent.replace(/\s+/g, " ") };
});

for (const width of [320, 360, 390, 430]) {
  for (const lang of ["de", "en"]) {
    await test(`head ${width} ${lang}: nothing overlaps or is cut, rows as on the brew card`, async (panel) => {
      for (const [po, name] of [[false, LONG], [true, NOSPACE]]) {
        const list = generate({ count: 159, pourover: po ? 1 : 0, oldFrom: 159 });
        // newest ("159 / 159") and the twelfth oldest ("12 / 159")
        for (const i of [0, 147]) {
          list[i].recipe = { id: "long", name, modified: true };
          list[i].excluded = true;
          const { page } = await panel({ width, height: 800, lang, stations: { one: { rows: list } }, path: `/coffee-assistant/brew/${list[i].id}` });
          const s = await head(page);
          assert.ok(s.text.includes(`${159 - i} / 159`), s.text);
          const names = Object.keys(s.boxes);
          for (const n of ["back", "title", "pill", "del", "replay", "older", "count", "newer"]) assert.ok(names.includes(n), `${n} missing: ${names}`);
          for (let a = 0; a < names.length; a++) {
            for (let b = a + 1; b < names.length; b++) {
              const x = s.boxes[names[a]], y = s.boxes[names[b]];
              const over = Math.min(x.r, y.r) - Math.max(x.x, y.x) > 0.5 && Math.min(x.b, y.b) - Math.max(x.y, y.y) > 0.5;
              assert.ok(!over, `${width} ${i}: ${names[a]} lies on ${names[b]}`);
            }
          }
          for (const [n, x] of Object.entries(s.boxes)) assert.ok(x.x >= s.card.x - 0.5 && x.r <= s.card.r + 0.5, `${n} leaves the card: ${x.x}..${x.r} in ${s.card.x}..${s.card.r}`);
          assert.deepEqual(s.cuts, [], "cut text");
          assert.equal(s.count, 1, "the counter on one line");
          assert.equal(s.page, 0, "no sideways scroll");
          for (const n of ["back", "del", "replay", "older", "newer"]) assert.ok(s.boxes[n].w >= 44 && s.boxes[n].h >= 44, `${n} hit area ${s.boxes[n].w}x${s.boxes[n].h}`);
          // the card's order: title row, then delete, replay, browse, at the right
          const row = ["del", "replay", "older", "count", "newer"].map((n) => s.boxes[n]);
          assert.ok(row.every((x, k) => k === 0 || x.x >= row[k - 1].r - 0.5), "order of the buttons");
          assert.ok(row.every((x) => x.y >= s.boxes.title.b - 0.5 && x.y >= s.boxes.back.b - 0.5), "buttons below the title");
          assert.ok(s.boxes.newer.r > s.card.r - 24, "buttons at the right");
          assert.ok(s.boxes.back.x < s.boxes.title.x && Math.abs((s.boxes.back.y + s.boxes.back.b) - (s.boxes.title.y + s.boxes.title.b)) < 4, "back and title in one row");
          list[i].recipe = { id: "r", name: "Recipe One", modified: false };
        }
      }
    });
  }
}

for (const theme of ["light", "dark"]) {
  await test(`replay icon as on the brew card, ${theme}`, async (panel) => {
    const list = generate({ count: 4, pourover: 0, oldFrom: 4 });
    const { page } = await panel({ theme, stations: { one: { rows: list } }, path: `/coffee-assistant/brew/${list[1].id}` });
    await page.evaluate(() => {
      const c = document.createElement("coffee-assistant-brew-card");
      c.id = "ref";
      c.setConfig({});
      c.hass = window.__hass;
      document.body.appendChild(c);
    });
    const look = () => page.evaluate(() => {
      const of = (svg) => { const g = getComputedStyle(svg); const path = getComputedStyle(svg.querySelector("path")); return { fill: path.fill, stroke: path.stroke, color: g.color, width: g.width, height: g.height }; };
      return {
        card: of(document.getElementById("ref").shadowRoot.querySelector(".nav .replay svg")),
        panel: of(window.__panel.shadowRoot.querySelector('[data-act="replay"] svg')),
      };
    });
    const s = await look();
    assert.notEqual(s.card.fill, "none");
    assert.deepEqual(s.panel, s.card);
    await page.locator("[data-act=replay]").click();
    await settle(page, 300);
    assert.deepEqual((await look()).panel, s.card, "the stop icon");
  });
}

for (const lang of ["de", "en"]) {
  await test(`table 1180 ${lang}: the date stays on one line for every weekday`, async (panel) => {
    // every weekday of September and December (two digits in day and month)
    for (const end of ["2026-09-30T09:00:00Z", "2026-12-20T09:00:00Z"]) {
      const list = generate({ count: 9, pourover: 0, oldFrom: 9, gapHours: 24, end: Date.parse(end) });
      const { page } = await panel({ lang, stations: { one: { rows: list } } });
      const days = await page.evaluate(() => [...window.__panel.shadowRoot.querySelectorAll("tbody td:nth-child(2) .el")].map((e) => ({ t: e.textContent, lines: Math.round(e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight)), cut: e.scrollWidth - e.clientWidth })));
      assert.equal(days.length, 9);
      assert.deepEqual(days.filter((d) => d.lines !== 1 || d.cut > 0), [], "wrapped or cut");
    }
  });
}

// A damaged store: the panel's own drawings (list, resistance) and the view.
await test("a stored curve with unreadable points: list and detail without them", async (panel) => {
  const list = generate({ count: 4, pourover: 0, oldFrom: 4 });
  const curves = {};
  const brews = {};
  const spoil = (l) => [null, ...l.slice(0, 10), null, ["x", 1], [3], ...l.slice(10), null];
  for (const r of list) {
    const c = curvesOf(r);
    curves[r.id] = { ...c, profile: spoil(c.profile), pressure: spoil(c.pressure), resistance: spoil(c.resistance) };
    brews[r.id] = { ...brewOf(r), profile: spoil(c.profile), pressure: spoil(c.pressure) };
  }
  const { page } = await panel({ stations: { one: { rows: list } }, fixed: { curves, brews } });
  const paths = () => page.evaluate(() => [...window.__panel.shadowRoot.querySelectorAll(".spark path, .res-hold path")].map((p) => p.getAttribute("d")));
  const spark = await paths();
  assert.ok(spark.length >= 8 && spark.every((d) => d && !/NaN|undefined/.test(d)), `list: ${spark.length}`);
  await page.locator("tbody .lnk").first().click();
  await settle(page, 800);
  const detail = await paths();
  assert.ok(detail.length >= 1 && detail.every((d) => d && !/NaN|undefined/.test(d)), "detail");
  await page.locator("[data-act=replay]").click();
  await settle(page, 600);
});

await browser.close();
