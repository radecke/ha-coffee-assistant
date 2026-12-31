// The detail view's replay (S6) and its resistance chart on the view's clock
// (S7): the button, the chart following the replay, every way it ends.
import assert from "node:assert/strict";
import { launch, openPanel, settle } from "./panel_helper.mjs";
import { generate, curvesOf } from "./panel_data.mjs";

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

const rows = (opts = {}) => generate({ count: 6, pourover: 0, oldFrom: 6, stage: "esp32", ...opts });
// The brew in the middle, with a pump start before the timer.
const detail = async (panel, o = {}) => {
  const list = rows(o.data);
  const brew = list[2];
  if (o.offset !== undefined) brew.pump_offset = o.offset;
  const x = await panel({ stations: { one: { rows: list } }, path: `/coffee-assistant/brew/${brew.id}`, ...o });
  return { ...x, list, brew };
};

const read = (p) => p.evaluate(() => {
  const root = window.__panel.shadowRoot;
  const view = root.querySelector("coffee-assistant-brew-view");
  const b = root.querySelector('[data-act="replay"]');
  const svg = root.querySelector(".res-hold svg");
  const line = svg?.querySelector("[data-res-cross]");
  return {
    button: b ? { shown: getComputedStyle(b).visibility !== "hidden", label: b.getAttribute("aria-label"), d: b.querySelector("path").getAttribute("d") } : null,
    replaying: !!view?.replaying,
    t: view ? view.replayTime : null,
    geo: view?.geometry ?? null,
    res: svg ? {
      clip: Number(svg.querySelector("[data-res-clip]").getAttribute("width")),
      width: svg.viewBox.baseVal.width,
      ghost: svg.querySelector("[data-res-ghost]").getAttribute("visibility"),
      cross: line.getAttribute("visibility") === "visible" ? Number(line.getAttribute("x1")) : null,
      first: Number(svg.querySelector("[data-res-line]").getAttribute("d").match(/-?[\d.]+/)[0]),
      value: root.querySelector("[data-res-val]").textContent,
    } : null,
    height: root.querySelector('[data-key="d-top"]')?.getBoundingClientRect().height,
  };
});
const press = (p, act) => p.locator(`[data-act=${act}]`).first().click();
const playing = async (p) => { await press(p, "replay"); await p.waitForTimeout(300); const s = await read(p); assert.equal(s.replaying, true); return s; };
const over = async (p, what) => {
  await p.waitForTimeout(600);
  const s = await read(p);
  assert.equal(s.replaying, false, what);
  if (s.res) {
    assert.equal(s.res.ghost, "hidden", `${what}: no faint curve`);
    assert.ok(Math.abs(s.res.clip - s.res.width) < 0.01, `${what}: the whole curve`);
    assert.equal(s.res.cross, null, `${what}: no time line`);
  }
  if (s.button) assert.match(s.button.label, /abspielen|^Replay|wiedergeben|Play/i, what);
};

await test("button: the card's, plays and stops, by keyboard with a visible focus", async (panel) => {
  const { page } = await detail(panel);
  const s = await read(page);
  assert.equal(s.button.shown, true);
  const names = await page.evaluate(() => {
    const View = customElements.get("coffee-assistant-brew-card");
    return { icons: View.shared.icons, start: View.shared.t(window.__hass, "replay_start"), stop: View.shared.t(window.__hass, "replay_stop") };
  });
  assert.equal(s.button.label, names.start);
  assert.equal(s.button.d, names.icons.play);
  await page.locator("[data-act=askDelete]").focus();
  await page.keyboard.press("Tab");
  const focus = await page.evaluate(() => { const b = window.__panel.shadowRoot.activeElement; return { act: b.dataset.act, outline: getComputedStyle(b).outlineStyle }; });
  assert.equal(focus.act, "replay");
  assert.notEqual(focus.outline, "none");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(300);
  let n = await read(page);
  assert.equal(n.replaying, true);
  assert.equal(n.button.label, names.stop);
  assert.equal(n.button.d, names.icons.stop);
  await page.keyboard.press("Enter");
  await over(page, "stop button");
  assert.equal(await page.evaluate(() => window.__panel.shadowRoot.activeElement?.dataset.act), "replay", "focus stays");
});

for (const offset of [0, 2, -2]) {
  await test(`resistance chart on the view's clock, offset ${offset}`, async (panel) => {
    const { page, brew } = await detail(panel, { offset });
    const s = await read(page);
    assert.equal(s.geo.offset, offset);
    const first = await page.evaluate(async (id) => (await window.__backend.call({ type: "coffee_assistant/brew_curves", entry_id: "one", brew_ids: [id] })).curves[id].resistance.map((p) => p[0]), brew.id);
    const x = (t) => s.geo.padLeft + ((t - s.geo.tMin) / (s.geo.tMax - s.geo.tMin)) * (s.res.width - s.geo.padLeft - s.geo.padRight);
    const want = x(first.find((t) => t + offset >= s.geo.tMin) + offset);
    assert.ok(Math.abs(s.res.first - want) < 1, `first point ${s.res.first} != ${want}`);
  });
}

for (const width of [1180, 390]) {
  await test(`${width}: resistance chart follows the replay; it ends by itself without residue, same height`, async (panel) => {
  const { page } = await detail(panel, { offset: 2, width });
  const before = await read(page);
  await playing(page);
  let prev = 0;
  let valued = false;
  for (let i = 0; i < 8; i++) {
    await page.waitForTimeout(1500);
    const s = await read(page);
    if (!s.replaying) break;
    const x = (t) => s.geo.padLeft + ((t - s.geo.tMin) / (s.geo.tMax - s.geo.tMin)) * (s.res.width - s.geo.padLeft - s.geo.padRight);
    // (the view reports the time once a frame)
    assert.ok(Math.abs(s.res.clip - x(s.t)) < 8, `clip ${s.res.clip} at ${s.t} (${x(s.t)})`);
    assert.ok(s.res.clip >= prev, "never back");
    prev = s.res.clip;
    assert.equal(s.res.ghost, "visible");
    assert.equal(s.height, before.height, "height");
    valued ||= /\d/.test(s.res.value);
  }
  assert.ok(prev > 0);
  await page.evaluate(() => { const v = window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view"); v._live.startedAt -= 120000; });
  await page.waitForFunction(() => !window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").replaying, null, { timeout: 15000 });
  await over(page, "natural end");
  assert.equal((await read(page)).height, before.height, "height after");
});
}

// The value beside the chart, not only its line: a curve that rises with its
// stored time, shown 2 s later on the view's clock.
await test("resistance value at the replay's and the hover's time, offset 2", async (panel) => {
  const list = rows();
  const brew = list[2];
  brew.pump_offset = 2;
  const resistance = [];
  for (let t = 0; t <= brew.duration; t += 0.25) resistance.push([t, t / 2]);
  const { page } = await panel({ stations: { one: { rows: list } }, path: `/coffee-assistant/brew/${brew.id}`, fixed: { curves: { [brew.id]: { ...curvesOf(brew), resistance } } } });
  const value = async () => parseFloat((await read(page)).res.value.replace(",", "."));
  const g = (await read(page)).geo;
  const svg = await page.locator("coffee-assistant-brew-view .chart svg").first().boundingBox();
  await page.mouse.move(svg.x + g.padLeft + ((12 - g.tMin) / (g.tMax - g.tMin)) * (g.width - g.padLeft - g.padRight), svg.y + 40);
  await page.waitForTimeout(300);
  assert.ok(Math.abs((await value()) - (12 - 2) / 2) < 0.15, `hover at 12 s: ${await value()}`);
  await page.mouse.move(0, 0);
  await playing(page);
  await page.waitForTimeout(6000);
  const s = await read(page);
  const shown = parseFloat(s.res.value.replace(",", "."));
  assert.ok(s.replaying && s.t > 5, `t ${s.t}`);
  assert.ok(Math.abs(shown - (s.t - 2) / 2) < 0.3, `replay at ${s.t} s: ${shown}`);
});

const WAYS = {
  "next brew": (p) => p.locator('[data-act=step]:not([disabled])').last().click(),
  "previous brew": (p) => p.locator('[data-act=step]:not([disabled])').first().click(),
  back: (p) => press(p, "back"),
  "tab change": (p) => p.locator('[data-act=tab][data-v=trends]').click(),
  delete: (p) => press(p, "askDelete"),
  "panel hidden": (p) => p.evaluate(() => { Object.defineProperty(document, "hidden", { configurable: true, get: () => true }); document.dispatchEvent(new Event("visibilitychange")); }),
  "a real brew starts": async (p) => {
    await p.evaluate(() => window.__backend.push("one", { type: "live_ready", ready: false }));
    await p.evaluate(() => window.__backend.push("one", { type: "live_start", start_ts: 0, points: [] }));
  },
};
for (const [name, way] of Object.entries(WAYS)) {
  await test(`ends on: ${name}`, async (panel) => {
    const { page } = await detail(panel);
    await playing(page);
    await way(page);
    await over(page, name);
  });
}

await test("rating and \"do not evaluate\" neither end nor restart it", async (panel) => {
  const { page } = await detail(panel);
  await playing(page);
  await page.waitForTimeout(1500);
  const t = (await read(page)).t;
  await page.locator('coffee-assistant-rating .num[data-v="6"]').click();
  await page.waitForTimeout(600);
  await press(page, "toggleExcluded");
  await page.waitForTimeout(600);
  const s = await read(page);
  assert.equal(s.replaying, true);
  assert.ok(s.t > t + 0.8, `${t} -> ${s.t}`);
  assert.equal(s.res.ghost, "visible");
  assert.ok(s.res.clip < s.res.width - 1);
  assert.equal(s.button.shown, true);
});

await test("pour-over replays too, in English", async (panel) => {
  const list = generate({ count: 4, pourover: 1, oldFrom: 4 });
  const { page } = await panel({ lang: "en", stations: { one: { rows: list } }, path: `/coffee-assistant/brew/${list.find((r) => r.method === "pourover").id}` });
  const s = await read(page);
  assert.equal(s.button.shown, true);
  await playing(page);
  await press(page, "replay");
  await over(page, "pour-over");
});

await test("old brew replays what it has; a brew without curves has no button", async (panel) => {
  const list = rows({ stage: "scale" });
  const a = await panel({ stations: { one: { rows: list } }, path: `/coffee-assistant/brew/${list[2].id}` });
  assert.equal((await read(a.page)).button.shown, true);
  await playing(a.page);
  const b = await panel({ stations: { one: { rows: list } }, fixed: { brews: { [list[2].id]: { id: list[2].id, method: "espresso", duration: 30, profile: [] } } }, path: `/coffee-assistant/brew/${list[2].id}` });
  assert.equal((await read(b.page)).button.shown, false);
});

for (const pourover of [0, 6]) {
  await test(`${pourover ? "pour-over" : "espresso"}: a saved rating leaves chart and legend as they are, a replay goes on`, async (panel) => {
    const { page } = await detail(panel, { data: { pourover } });
    const chart = () => page.evaluate(() => {
      const view = window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").shadowRoot;
      return view.querySelector(".chart").innerHTML + view.querySelector(".legend").innerHTML;
    });
    const rate = async (v) => { await page.locator(`coffee-assistant-rating .num[data-v="${v}"]`).click(); await settle(page, 700); };
    const before = await chart();
    await rate(6);
    assert.equal(await chart(), before);
    // the replay's tiles: its clock among them
    const tiles = () => page.evaluate(() => window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").shadowRoot.querySelector(".stats").textContent.replace(/\s+/g, " "));
    await page.locator('[data-act="replay"]').click();
    await settle(page, 1200);
    await rate(7);
    const at = await tiles();
    await settle(page, 1500);
    assert.equal((await read(page)).replaying, true);
    assert.notEqual(await tiles(), at, "goes on");
  });
}

await browser.close();
