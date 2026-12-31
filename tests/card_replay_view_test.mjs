// The replay (S6): it ends at the stop on the brew card, and the brew view of
// the analysis panel plays it with the card's code - its API and event, every
// interruption, the height, the hardware stages, pour-over.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadPlaywright, makePage } from "./pw_helper.mjs";
import { OFF, STOP, stored, mountStored, readClock } from "./card_clock_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card replay view: skipped (no Playwright)");
  process.exit(0);
}
const here = path.dirname(fileURLToPath(import.meta.url));
const POUR = JSON.parse(fs.readFileSync(path.join(here, "fixtures/pourover_replay_stored_2026-12-02.json"), "utf8")).brew;
const browser = await pw.chromium.launch();
let failed = 0;
let count = 0;
async function scenario(name, fn) {
  count++;
  let page = null;
  try {
    await fn((p) => (page = p));
    assert.deepEqual(page ? page.errors : [], [], "no page errors");
  } catch (err) {
    failed++;
    console.log(`  - ${name}: ${err.message.split("\n").slice(0, 6).join(" | ")}`);
  } finally {
    if (page) await page.ctx.close();
  }
}

const tileTime = (p, sel) => p.evaluate((sel) => [...document.querySelector(sel).shadowRoot.querySelectorAll(".stats .stat")].find((s) => s.querySelector(".label").textContent === "Time").querySelector(".value").textContent.trim(), sel);
const run = async (p, ms) => p.clock.runFor(ms);

// ---- the brew card

for (const reducedMotion of [false, true]) {
  await scenario(`card: the replay ends at the stop${reducedMotion ? " (reduced motion)" : ""}`, async (use) => {
    const m = use(await mountStored(browser, stored()));
    if (reducedMotion) await m.page.emulateMedia({ reducedMotion: "reduce" });
    await m.page.evaluate(() => {
      window.__card.id = "c";
      window.__card._els.replay.click();
    });
    let last = 0;
    let seconds = 0;
    const tiles = [];
    for (; seconds < 45; seconds += 0.5) {
      await run(m.page, 500);
      const st = await m.page.evaluate(() => {
        const l = window.__card._live;
        return l ? { drawn: l.drawT, newest: l.points.length ? l.points[l.points.length - 1][0] : 0 } : null;
      });
      if (!st) break;
      last = st.newest;
      assert.ok(st.drawn <= STOP + 1e-9 && st.newest <= STOP + 1e-9, `nothing after the stop: ${JSON.stringify(st)}`);
      tiles.push(await tileTime(m.page, "#c"));
    }
    // (With reduced motion the last tick that releases the point at the stop ends it at once.)
    assert.ok(reducedMotion ? last >= STOP - 0.5 : Math.abs(last - STOP) < 1e-9, `the line reached the stop: ${last}`);
    // (Never past the tile of the stored brew; with motion the line arrives after the clock, which stands there.)
    assert.ok(tiles.every((v) => parseFloat(v) <= STOP + OFF + 1e-9), `no tile past the brew time: ${tiles.slice(-3)}`);
    if (!reducedMotion) assert.equal(tiles[tiles.length - 1], "35.3s", "the replay's end time is the time tile's");
    assert.ok(seconds < STOP + 2.5, `ended after ${seconds} s`);
    await run(m.page, 1500);
    assert.equal(await tileTime(m.page, "#c"), "35.3s", "the stored view");
    assert.ok((await readClock(m.page)).tiles.yield.startsWith(String(stored().yield.toFixed(1))), "with the whole yield");
  });
}

await scenario("card: a curve that ends before the stop ends at its own end", async (use) => {
  const b = stored({ pressure: false });
  b.profile = b.profile.filter((p) => p[0] <= 20);
  const m = use(await mountStored(browser, b));
  await m.page.evaluate(() => window.__card._els.replay.click());
  await run(m.page, 19000);
  assert.ok(await m.page.evaluate(() => !!window.__card._live), "still running");
  await run(m.page, 3000);
  assert.ok(await m.page.evaluate(() => !window.__card._live), "over");
});

// A damaged store: points that are null, short or not numbers are left out.
function damaged() {
  const b = stored();
  const spoil = (list) => [null, ...list.slice(0, 40), null, ["x", 1, 2], [13], {}, [14, null, 1], ...list.slice(40), null];
  return { ...b, profile: spoil(b.profile), pressure: spoil(b.pressure), throttle: { mode: "fixed", power: [[0, 60], null, [10, 70], null], power_measured: [null, [0, 61], null, [10, 71]] } };
}

await scenario("card: a stored curve with unreadable points draws and replays without them", async (use) => {
  const m = use(await mountStored(browser, damaged()));
  const drawn = () => m.page.evaluate(() => [...window.__card.shadowRoot.querySelectorAll(".chart svg path")].map((p) => p.getAttribute("d") || "").join(" "));
  const d = await drawn();
  assert.ok(d.length > 500 && !/NaN|undefined/.test(d), "curves drawn");
  await m.page.mouse.move(200, 200);
  await run(m.page, 200);
  await m.page.evaluate(() => window.__card._els.replay.click());
  await run(m.page, 5000);
  assert.ok(await m.page.evaluate(() => !!window.__card._live), "replaying");
  assert.ok(!/NaN|undefined/.test(await drawn()));
});

// ---- the brew view

async function mountView(brew, { width = 600, reducedMotion = false, engine = browser, language = "en", notes } = {}) {
  const m = await makePage(engine, width, { reducedMotion });
  await m.page.clock.install({ time: 0 });
  await m.page.evaluate(({ brew, language, notes }) => {
    const subs = [];
    const events = [];
    const hass = {
      language,
      locale: { language },
      states: {},
      entities: {},
      connection: {
        subscribeMessage: async (cb, msg) => {
          const s = { cb, msg, open: true };
          subs.push(s);
          return () => (s.open = false);
        },
        addEventListener() {},
        removeEventListener() {},
      },
      callWS: async () => ({}),
    };
    const v = document.createElement("coffee-assistant-brew-view");
    v.id = "v";
    v.addEventListener("coffee-brew-view-replay", (ev) => events.push(ev.detail));
    v.addEventListener("coffee-brew-view-layout", (ev) => events.push({ layout: ev.detail }));
    v.hass = hass;
    v.target = { entry_id: "e1" };
    v.maxPressure = brew.pressure ? 9 : null;
    v.brew = brew;
    v.notes = notes || { dose: "set 18.0 g", ratio: "set 1:2.5 and a long note that wraps onto a second line in its tile", time: "median 33.0 s of 8 shots", yield: "target 46.0 g" };
    document.getElementById("box").appendChild(v);
    window.__view = v;
    window.__subs = subs;
    window.__events = events;
    // The live messages a watching view gets: the snapshot, then what happens.
    window.__send = (msg) => subs.filter((s) => s.open).forEach((s) => s.cb(msg));
  }, { brew, language, notes });
  await run(m.page, 1500);
  return m;
}
const view = (p, fn, arg) => p.evaluate(fn, arg);
const state = (p) =>
  p.evaluate(() => {
    const v = window.__view;
    const root = v.shadowRoot;
    return {
      replaying: v.replaying,
      replayable: v.replayable,
      t: v.replayTime,
      height: v.getBoundingClientRect().height,
      timers: [v._replayTimer, v._preplayTimer].filter(Boolean).length,
      open: window.__subs.filter((s) => s.open).length,
      held: [...root.querySelectorAll(".detail, .stats, .legend")].map((e) => e.style.height).join(""),
      // (The held tiles must not run over the legend below them.)
      over: ((s) => Math.max(0, s.scrollHeight - s.clientHeight - 1))(root.querySelector(".stats")),
      ghosts: root.querySelectorAll('[data-layer="ghost"]').length,
      time: [...root.querySelectorAll(".stats .stat")].find((s) => s.querySelector(".label").textContent === "Time")?.querySelector(".value").textContent.trim(),
      notes: [...root.querySelectorAll(".stats .stat-note")].map((e) => e.textContent.trim()),
    };
  });
const start = (p) => view(p, () => window.__view.startReplay());
const replayEvents = (p) => view(p, () => window.__events.filter((e) => !e.layout));
const clean = (s, before, what) => {
  assert.equal(s.replaying, false, `${what}: not replaying`);
  assert.equal(s.t, null, `${what}: no time`);
  assert.equal(s.timers, 0, `${what}: no timer`);
  assert.equal(s.open, 0, `${what}: not subscribed`);
  assert.equal(s.held, "", `${what}: heights free`);
  if (before) assert.equal(s.height, before.height, `${what}: the height`);
};

for (const [width, reducedMotion] of [[1140, false], [600, false], [390, true], [390, false]]) {
  await scenario(`view ${width}${reducedMotion ? " reduced" : ""}: plays to the stop, same height all along`, async (use) => {
    const m = use(await mountView(stored(), { width, reducedMotion }));
    const before = await state(m.page);
    assert.equal(before.replayable, true);
    assert.equal(before.replaying, false);
    assert.equal(before.t, null);
    assert.equal(await start(m.page), true);
    assert.equal(await start(m.page), false, "not twice");
    const heights = new Set([before.height]);
    let prev = -1;
    let s;
    for (let i = 0; i < 100; i++) {
      await run(m.page, 400);
      s = await state(m.page);
      heights.add(s.height);
      if (!s.replaying) break;
      assert.equal(s.over, 0, "tiles fit");
      assert.ok(s.t >= prev && s.t <= STOP + OFF + 1e-9, `t ${s.t} after ${prev}`);
      prev = s.t;
      assert.ok(!s.notes.some((n) => n.startsWith("set ") || n.startsWith("median")), `no stored sub-lines in the replay: ${s.notes}`);
    }
    await run(m.page, 1500);
    clean(await state(m.page), before, "at the end");
    assert.deepEqual([...heights], [before.height], "height");
    assert.ok(Math.abs(prev - (STOP + OFF)) < 1, `followed to ${prev}`);
    const ev = await replayEvents(m.page);
    assert.ok(ev[0].replaying && ev[0].t >= OFF - 1e-9, JSON.stringify(ev[0]));
    assert.ok(ev.length > 20, `${ev.length} events`);
    assert.deepEqual(ev[ev.length - 1], { replaying: false, t: null });
    assert.equal((await state(m.page)).notes[0], "set 18.0 g", "the sub-lines are back");
  });
}

await scenario("view: a stored curve with unreadable points draws and replays without them", async (use) => {
  const m = use(await mountView(damaged()));
  const drawn = () => view(m.page, () => [...window.__view.shadowRoot.querySelectorAll(".chart svg path")].map((p) => p.getAttribute("d") || "").join(" "));
  const d = await drawn();
  assert.ok(d.length > 500 && !/NaN|undefined/.test(d), "curves drawn");
  assert.equal(await start(m.page), true);
  await run(m.page, 5000);
  assert.equal((await state(m.page)).replaying, true);
  assert.ok(!/NaN|undefined/.test(await drawn()));
});

await scenario("view: the geometry and the hover are on the shown clock", async (use) => {
  const m = use(await mountView(stored()));
  const g = await view(m.page, () => window.__view.geometry);
  assert.equal(g.offset, OFF);
  assert.equal(g.tMin, 0);
  assert.ok(g.tMax >= 42.1 && g.tMax <= 50, `tMax ${g.tMax}`);
  await view(m.page, () => {
    window.__events.length = 0;
    window.__view.addEventListener("coffee-brew-view-hover", (ev) => window.__events.push({ layout: 1, hover: ev.detail.t }));
  });
  const box = await m.page.locator("#v .chart svg").boundingBox();
  const x = g.padLeft + ((10.6 - g.tMin) / (g.tMax - g.tMin)) * (g.width - g.padLeft - g.padRight);
  await m.page.mouse.move(box.x + x, box.y + 40);
  await run(m.page, 100);
  const hover = await view(m.page, () => window.__events.filter((e) => "hover" in e).map((e) => e.hover));
  assert.ok(Math.abs(hover[0] - 10.6) < 1e-6, String(hover));
});

await scenario("view: a brew without an offset", async (use) => {
  const m = use(await mountView(stored({ offset: null })));
  const g = await view(m.page, () => window.__view.geometry);
  assert.equal(g.offset, 0);
});

// The view's replay: the line end against its time tile, whatever the offset
// (see card_clock_test); replayTime is the time of that line end.
for (const offset of [0, OFF, 3, -2]) {
  await scenario(`view offset ${offset}: line end against the time tile`, async (use) => {
    const m = use(await mountView(stored({ offset }), { width: 900 }));
    await start(m.page);
    const gaps = [];
    const lag = [];
    for (let i = 0; i < 230; i++) {
      await run(m.page, 200);
      const r = await view(m.page, () => {
        const v = window.__view;
        const svg = v.shadowRoot.querySelector(".chart svg");
        const ticks = [...svg.querySelectorAll('[data-role="time-tick"]')].map((t) => ({ x: +t.getAttribute("x"), v: +t.getAttribute("data-v") })).sort((a, b) => a.v - b.v);
        const a = ticks[0];
        const b = ticks[ticks.length - 1];
        const dot = svg.querySelector('circle[r="4"]');
        const tile = [...v.shadowRoot.querySelectorAll(".stats .stat")].find((s) => s.querySelector(".label").textContent === "Time");
        return {
          on: v.replaying,
          t: v.replayTime,
          tile: parseFloat(tile.querySelector(".value").textContent),
          end: dot && dot.getAttribute("display") !== "none" ? a.v + ((Number(dot.getAttribute("cx")) - a.x) / (b.x - a.x)) * (b.v - a.v) : null,
        };
      });
      if (!r.on) break;
      if (r.end == null || r.tile <= 4 || r.tile >= STOP + offset - 0.2) continue;
      gaps.push(r.tile - r.end);
      lag.push(Math.abs(r.t - r.end));
    }
    gaps.sort((x, y) => x - y);
    assert.ok(gaps.length > 40 && gaps[0] > 0 && gaps[gaps.length - 1] <= 0.75, `gap ${gaps[0]} to ${gaps[gaps.length - 1]} (${gaps.length})`);
    assert.ok(Math.max(...lag) < 0.2, `replayTime against the line end: ${Math.max(...lag)}`);
  });
}

// Every interruption, at once and in the middle of the transitions.
const INTERRUPTIONS = {
  "stop button": (p) => view(p, () => window.__view.stopReplay()),
  "another brew": (p) => view(p, (b) => (window.__view.brew = b), { ...stored({ id: "c2" }), duration: 30 }),
  "the next one still loading": (p) => view(p, () => (window.__view.brew = null)),
  "the same brew with another curve": (p) => view(p, (b) => (window.__view.brew = b), { ...stored(), profile: stored().profile.slice(0, 40) }),
  "panel hidden (page hidden)": (p) =>
    view(p, () => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
      document.dispatchEvent(new Event("visibilitychange"));
    }),
  "removed from the page (back, tab change)": (p) => view(p, () => window.__view.remove()),
  "a real brew starts": (p) => view(p, () => window.__send({ type: "live_start" })),
  "a real pour-over starts": (p) => view(p, () => window.__send({ type: "live_pour", phase: "running" })),
  "a real pour-over counts down": (p) => view(p, () => window.__send({ type: "live_pour", phase: "ready", countdown: true })),
};
for (const [name, interrupt] of Object.entries(INTERRUPTIONS)) {
  for (const after of [40, 6000]) {
    await scenario(`view interrupted after ${after} ms: ${name}`, async (use) => {
      const m = use(await mountView(stored()));
      const before = await state(m.page);
      await start(m.page);
      await view(m.page, () => {
        window.__send({ type: "live_idle" });
        window.__send({ type: "live_ready", ready: false });
        // (websocket.py sends the pour-over's state after live_ready)
        window.__send({ type: "live_pour", phase: "ready", countdown: false });
      });
      await run(m.page, after);
      await interrupt(m.page);
      await run(m.page, 2000);
      const s = await state(m.page);
      const same = !/another|loading|another curve|removed/.test(name);
      clean(s, same ? before : null, name);
      assert.deepEqual((await replayEvents(m.page)).pop(), { replaying: false, t: null });
      if (!/removed|loading/.test(name)) assert.equal(s.ghosts, 0, "no faint curves left");
      if (name === "removed from the page (back, tab change)") {
        await view(m.page, () => document.getElementById("box").appendChild(window.__view));
        await run(m.page, 500);
        clean(await state(m.page), before, "attached again");
      }
    });
  }
}

await scenario("view: what runs when the replay starts does not end it", async (use) => {
  const m = use(await mountView(stored()));
  await start(m.page);
  await view(m.page, () => {
    window.__send({ type: "live_start" });
    window.__send({ type: "live_ready", ready: false });
  });
  await run(m.page, 1000);
  assert.equal((await state(m.page)).replaying, true);
  assert.deepEqual(await view(m.page, () => window.__subs.map((s) => s.msg)), [{ type: "coffee_assistant/subscribe_live", entry_id: "e1" }]);
  // The pour-over ready view of the station is no brew that starts.
  await view(m.page, () => window.__send({ type: "live_pour", phase: "ready" }));
  assert.equal((await state(m.page)).replaying, true);
});

// The pour-over's snapshot follows live_ready (websocket.py): one that is
// already going on when the replay starts must not end it.
for (const [name, running] of Object.entries({ "running": { phase: "running", countdown: false }, "counting down": { phase: "ready", countdown: true } })) {
  await scenario(`view: a pour-over already ${name} does not end the replay, the next one does`, async (use) => {
    const m = use(await mountView(stored()));
    await start(m.page);
    const send = async (msg) => {
      await view(m.page, (msg) => window.__send(msg), msg);
      await run(m.page, 300);
      return (await state(m.page)).replaying;
    };
    await send({ type: "live_idle" });
    await send({ type: "live_ready", ready: false });
    assert.equal(await send({ type: "live_pour", ...running }), true, "snapshot");
    assert.equal(await send({ type: "live_pour", phase: "running", elapsed: 12 }), true, "it goes on");
    assert.equal(await send({ type: "live_pour", phase: "done" }), true, "it ends");
    assert.equal(await send({ type: "live_pour", phase: "ready", countdown: true }), false, "a new countdown");
  });
}

await scenario("view: a pour-over that starts later ends the replay", async (use) => {
  const m = use(await mountView(stored()));
  await start(m.page);
  await view(m.page, () => {
    window.__send({ type: "live_idle" });
    window.__send({ type: "live_ready", ready: false });
    window.__send({ type: "live_pour", phase: "done" });
  });
  await run(m.page, 500);
  assert.equal((await state(m.page)).replaying, true);
  await view(m.page, () => window.__send({ type: "live_pour", phase: "running" }));
  await run(m.page, 500);
  assert.equal((await state(m.page)).replaying, false);
});

await scenario("view: rating the brew neither ends nor restarts the replay", async (use) => {
  const m = use(await mountView(stored()));
  await start(m.page);
  await run(m.page, 8000);
  const t = (await state(m.page)).t;
  await view(m.page, (b) => (window.__view.brew = b), { ...stored(), rating: { overall: 8 }, excluded: true, learned: true });
  await run(m.page, 500);
  const s = await state(m.page);
  assert.equal(s.replaying, true);
  assert.ok(s.t > t && s.t < t + 1.5, `${t} -> ${s.t}`);
});

await scenario("view: stopped and started again", async (use) => {
  const m = use(await mountView(stored()));
  const before = await state(m.page);
  for (let i = 0; i < 3; i++) {
    assert.equal(await start(m.page), true);
    await run(m.page, 60);
    await view(m.page, () => window.__view.stopReplay());
    await run(m.page, 60);
  }
  await run(m.page, 1500);
  clean(await state(m.page), before, "after three");
});

await scenario("view: a narrower window during a replay frees the heights", async (use) => {
  const m = use(await mountView(stored()));
  await start(m.page);
  await run(m.page, 2000);
  await view(m.page, () => (document.getElementById("box").style.width = "360px"));
  await m.page.waitForTimeout(200); // the resize observer needs real frames
  await run(m.page, 1000);
  const s = await state(m.page);
  assert.equal(s.replaying, true);
  assert.equal(s.held, "");
});

// Every hardware stage, and an old record.
const scaleOnly = () => {
  const b = stored({ offset: null, pressure: false });
  delete b.throttle;
  delete b.profile_phase_count;
  return b;
};
const STAGES = {
  "scale only": scaleOnly,
  "pump control": () => stored({ pressure: false }),
  "pressure sensor": () => stored(),
  "device mode (measured power)": () => {
    const b = stored();
    b.throttle.power_measured = [[-OFF, 98], [8.4, 61], [20, 58]];
    return b;
  },
  "old brew: no phases, no pressure, no pump": () => ({ ...scaleOnly(), throttle: { mode: "off" }, id: "old" }),
};
for (const [name, make] of Object.entries(STAGES)) {
  await scenario(`view ${name}: replays what it has`, async (use) => {
    const m = use(await mountView(make(), { width: 390 }));
    const before = await state(m.page);
    assert.equal(await start(m.page), true);
    await run(m.page, 12000);
    const s = await state(m.page);
    assert.equal(s.replaying, true);
    assert.equal(s.height, before.height);
    const has = await view(m.page, () => ({
      press: !!window.__view.shadowRoot.querySelector('[data-role="pressure-line"]'),
      pump: !!window.__view.shadowRoot.querySelector('[data-role="pump-power"]'),
    }));
    assert.equal(has.press, !!make().pressure);
    assert.equal(has.pump, !!make().throttle?.power);
    await run(m.page, 30000);
    clean(await state(m.page), before, "end");
  });
}

await scenario("view: nothing to replay without curves", async (use) => {
  const m = use(await mountView({ ...stored(), profile: [] }));
  assert.equal((await state(m.page)).replayable, false);
  assert.equal(await start(m.page), false);
  clean(await state(m.page), null, "no start");
});

for (const width of [600, 390]) {
  await scenario(`view ${width} pour-over: replays, same height, ends`, async (use) => {
    const m = use(await mountView(structuredClone(POUR), { width }));
    const before = await state(m.page);
    assert.equal(await start(m.page), true);
    const heights = new Set([before.height]);
    let prev = -1;
    for (let i = 0; i < 700; i++) {
      await run(m.page, 1000);
      const s = await state(m.page);
      heights.add(s.height);
      if (!s.replaying) break;
      assert.ok(s.t >= prev, `t ${s.t}`);
      assert.equal(s.over, 0, "tiles fit");
      prev = s.t;
    }
    await run(m.page, 1500);
    clean(await state(m.page), before, "end");
    assert.ok(prev > POUR.duration - 3, `played to ${prev} of ${POUR.duration}`);
    assert.deepEqual([...heights], [before.height], "height");
  });
}

// The small guidance lines (bar, on plan, to go) are the card's only; without
// them the stored pour-over tiles keep little room free and nothing moves.
const GUIDANCE = ".pv-bar, .pv-plan, .pv-note1";
const tiles = (p) =>
  view(p, (sel) => {
    const root = window.__view.shadowRoot;
    const stats = root.querySelector(".stats");
    const box = stats.getBoundingClientRect();
    let low = box.top;
    for (const e of stats.querySelectorAll("*")) if (e.textContent.trim() && e.getClientRects().length) low = Math.max(low, e.getBoundingClientRect().bottom);
    const lines = [...root.querySelectorAll(sel)];
    return { replaying: window.__view.replaying, room: box.bottom - low, stats: box.height, height: window.__view.getBoundingClientRect().height, lines: lines.length, shown: lines.filter((e) => getComputedStyle(e).display !== "none").length };
  }, GUIDANCE);
for (const name of ["chromium", "webkit"]) {
  const engine = name === "chromium" ? browser : await pw.webkit.launch().catch(() => null);
  if (!engine) {
    console.log("skip - no WebKit");
    continue;
  }
  for (const language of ["de", "en"]) {
    await scenario(`${name} ${language}: the pour-over view leaves the guidance lines out and keeps little room free`, async (use) => {
      const notes = language === "de" ? { dose: "Soll 15 g", ratio: "Soll 1:16,5" } : { dose: "set 15 g", ratio: "set 1:16.5" };
      let lines = 0;
      for (const width of [300, 340, 360, 390, 440, 441, 600, 1130]) {
        const m = use(await mountView(structuredClone(POUR), { width, engine, language, notes }));
        const before = await tiles(m.page);
        // Stored: the free room is what the replay needs more, 16 px at most.
        assert.ok(before.room <= 16.5, `${width}: ${before.room} px free below the stored tiles`);
        assert.equal(await start(m.page), true);
        for (let i = 0; i < 135; i++) {
          await run(m.page, 1000);
          const s = await tiles(m.page);
          if (!s.replaying) break;
          lines = Math.max(lines, s.lines);
          assert.equal(s.shown, 0, `${width}: guidance lines in the view`);
          assert.equal(s.height, before.height, `${width}: height`);
          assert.ok(s.room > -0.5, `${width}: the tiles run over their room by ${-s.room} px at ${i} s`);
        }
        if (width !== 1130) {
          assert.deepEqual([...m.errors], []);
          await m.ctx.close();
          use(null);
        }
      }
      assert.ok(lines > 0, "the replay has such lines to leave out");
    });
  }
  if (engine !== browser) await engine.close();
}

// The same replay on the card keeps them.
await scenario("card: the pour-over replay keeps the guidance lines", async (use) => {
  const m = use(await mountStored(browser, structuredClone(POUR)));
  await m.page.evaluate(() => window.__card._els.replay.click());
  await run(m.page, 5000);
  const shown = await m.page.evaluate((sel) => [...window.__card.shadowRoot.querySelectorAll(sel)].filter((e) => getComputedStyle(e).display !== "none").length, GUIDANCE);
  assert.ok(shown >= 2, `${shown} lines`);
});

await browser.close();
if (failed) {
  console.log(`card replay view: ${failed} of ${count} failed`);
  process.exit(1);
}
console.log(`card replay view: ${count} scenarios OK`);
