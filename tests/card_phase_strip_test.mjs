// Browser test (headless Chromium and WebKit by Playwright) of the strip the
// phase names stand in (1.7.0b6): a chart with phase marks keeps that strip
// free above the top grid line, so no curve can run through a name.
//   stored espresso  flow, weight and pressure at the top of their axis: no
//                    sampled point of a curve lies in a name's box, at 390 and
//                    900 px; the plot starts lower by the strip, the chart's
//                    height and the plot's bottom stay; nothing clips a name
//   no marks         geometry as before (the paddings of 1.7.0b5)
//   live             the strip is there from the start of a brew whose profile
//                    has two or more phases, and stays when a phase begins
//   pour-over        the same for the numbers of the pours; the target zone's
//                    name keeps its own row above them
//   frame by frame   between a brew without marks and one with: the first visit
//                    (its detail still to load, after 0 or 80 ms) and a loaded
//                    one by the arrows, and a swipe back: no visible curve in a
//                    visible name in any frame
// Run: node tests/card_phase_strip_test.mjs   (also run by test_card.py; skips without Playwright / Chromium)
import assert from "node:assert/strict";
import { loadPlaywright, makePage, mountCard } from "./pw_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card phase strip: SKIP (Playwright not available)");
  process.exit(0);
}

const STRIP = 16; // px the plot gives up for the names
const ESP_TOP = 10, POUR_TOP = 22; // the plot's top without the strip
const T = 30;

const times = (step) => Array.from({ length: Math.floor(T / step) + 1 }, (_, k) => +(k * step).toFixed(2));
const PHASES = [[-0.5, 0, "Preinfusion long", null], [6, 1, "Ramping slowly", "duration"], [14, 2, "Holding the top", "duration"], [22, 3, "Declining gently", "duration"], [T, 3, null, "end"]];
// One brew per curve that reaches the top of its axis for most of the shot.
const BREWS = {
  flow: { profile: times(0.5).map((t) => [t, +Math.min(36, t).toFixed(1), t < 2 ? t * 3 : 6]) },
  weight: { profile: times(0.5).map((t) => [t, t < 2 ? t * 30 : 60, t < 2 ? 1 : 2]) },
  pressure: { profile: times(0.5).map((t) => [t, +t.toFixed(1), t < 2 ? t : 3]), pressure: times(0.1).map((t) => [t, t < 2 ? t * 4.5 : 9]) },
};
const brewOf = (name, phases = PHASES) => ({
  id: name, start: "2026-01-10T08:00:00+00:00", duration: T, dose: 18, yield: 36, ratio: 2, relay_offset: 0.5, method: "espresso", ...BREWS[name],
  throttle: { mode: "throttle", applied: true, controlled: true, pump: true, profile: "Test", power: [[-0.5, 100], [6, 80]], ...(phases ? { phases } : {}) },
});
const POUR = {
  id: "pour", start: "2026-01-10T09:00:00+00:00", duration: 90, dose: 15, yield: 250, ratio: 16.7, method: "pourover", time_window: { min: 80, max: 100 },
  pours: [{ n: 1, start: 0, target: 50 }, { n: 2, start: 30, target: 150 }, { n: 3, start: 55, target: 250 }],
  // The weight stands at the top of its axis from the first seconds on, the pace at the top of its own.
  profile: times(0.5).concat(times(0.5).map((t) => t + 30.5), times(0.5).map((t) => t + 61)).map((t) => [t, t < 1 ? t * 300 : 300, t < 1 ? 3 * t : 3]),
};

// (WebKit runs the card's module script a moment after it was added.)
const defined = (page) => page.evaluate(() => customElements.whenDefined("coffee-assistant-brew-card").then(() => null));

async function mount(browser, detail, width) {
  const { ctx, page, errors } = await makePage(browser, width);
  await defined(page);
  await page.evaluate(async (detail) => {
    const summary = { ...detail, points: detail.profile.length };
    delete summary.profile;
    delete summary.pressure;
    const c = document.createElement("coffee-assistant-brew-card");
    c.setConfig({});
    c.hass = {
      language: "en", locale: { language: "en" },
      states: { "switch.coffee_station_brew": { state: "off", attributes: {} } },
      entities: { "switch.coffee_station_brew": { platform: "coffee_assistant", translation_key: "brew", entity_id: "switch.coffee_station_brew" } },
      connection: { subscribeMessage: async () => () => {}, addEventListener() {}, removeEventListener() {} },
      callWS: async (m) => (m.type.endsWith("/brews") ? { brews: [summary], pressure: { max_pressure: 9 } } : m.type.endsWith("/brew") ? { brew: detail } : {}),
    };
    document.getElementById("box").appendChild(c);
    window.__card = c;
    await new Promise((r) => setTimeout(r, 900));
  }, detail);
  return { ctx, page, errors };
}

// The drawn chart: the names' boxes, every curve sampled, the plot's edges.
const look = (page) =>
  page.evaluate(() => {
    const c = window.__card;
    const pour = c._chartKind === "pour";
    const svg = pour ? c._pc.svg : c._es.svg;
    const E = pour ? c._pc.els : c._es.els;
    const g = pour ? c._pourGeometry(c._pourChartSpec(), c._width || 300) : c._geometry(c._espBrew());
    const boxes = [...svg.querySelectorAll('[data-role="phase-name"]')].map((t) => {
      const b = t.getBBox();
      return { text: t.textContent, x0: b.x, x1: b.x + b.width, y0: b.y, y1: b.y + b.height };
    });
    const curves = {};
    for (const k of pour ? ["flow", "weight", "ramp"] : ["flow", "weight", "press", "trend"]) {
      const p = E[k];
      if (!p || !p.isConnected || !p.getAttribute("d")) continue;
      const len = p.getTotalLength();
      let inside = 0, top = Infinity;
      for (let l = 0; l <= len; l += 0.5) {
        const q = p.getPointAtLength(l);
        top = Math.min(top, q.y);
        if (boxes.some((b) => q.x >= b.x0 && q.x <= b.x1 && q.y >= b.y0 && q.y <= b.y1)) inside++;
      }
      curves[k] = { inside, top };
    }
    // The part of the chart a name's clipping ancestors leave: the highest y they cut at.
    const clipTop = [...svg.querySelectorAll('[data-role="phase-name"], [data-role="phase-line"]')].flatMap((n) => {
      const out = [];
      for (let a = n; a && a !== svg; a = a.parentNode) {
        const m = /url\(#([^)]+)\)/.exec(a.getAttribute("clip-path") || "");
        const r = m && svg.querySelector(`#${m[1]} rect`);
        if (r) out.push(Number(r.getAttribute("y") || 0));
      }
      return out;
    });
    const plotClip = !pour && svg.querySelector("#ca-plot rect");
    return {
      boxes, curves, clipTop, plotClip: plotClip ? Number(plotClip.getAttribute("y")) : null,
      lines: [...svg.querySelectorAll('[data-role="phase-line"]')].map((l) => [Number(l.getAttribute("y1")), Number(l.getAttribute("y2"))]),
      zone: [...svg.querySelectorAll('[data-role="zone-label"]')].map((t) => { const b = t.getBBox(); return { y0: b.y, y1: b.y + b.height }; }),
      height: Number(svg.getAttribute("height")), top: g.pad.top, plotH: g.plotH, band: g.band, bottom: g.pad.top + g.plotH,
    };
  });

let scenarios = 0;
const done = async (ctx, errors, label) => {
  assert.deepEqual(errors, [], `${label}: no console errors`);
  await ctx.close();
  scenarios++;
};

// An unmarked brew (the newest, shown first) and a marked one behind the arrow; the card moves (not "instant").
async function mountTwo(browser, name, delay) {
  const { ctx, page, errors } = await makePage(browser, 390);
  await defined(page);
  const list = [{ ...brewOf(name, null), id: "plain", start: "2026-01-11T08:00:00+00:00" }, brewOf(name)];
  await page.evaluate(async ({ list, delay }) => {
    const summaries = list.map((d) => {
      const s = { ...d, points: d.profile.length };
      delete s.profile;
      delete s.pressure;
      return s;
    });
    const c = document.createElement("coffee-assistant-brew-card");
    c.setConfig({});
    let late = false;
    c.hass = {
      language: "en", locale: { language: "en" },
      states: { "switch.coffee_station_brew": { state: "off", attributes: {} } },
      entities: { "switch.coffee_station_brew": { platform: "coffee_assistant", translation_key: "brew", entity_id: "switch.coffee_station_brew" } },
      connection: { subscribeMessage: async () => () => {}, addEventListener() {}, removeEventListener() {} },
      callWS: async (m) => {
        if (m.type.endsWith("/brews")) return { brews: summaries, pressure: { max_pressure: 9 } };
        if (!m.type.endsWith("/brew")) return {};
        if (late) await new Promise((r) => setTimeout(r, delay));
        return { brew: list.find((b) => b.id === m.brew_id) };
      },
    };
    document.getElementById("box").appendChild(c);
    window.__card = c;
    await new Promise((r) => setTimeout(r, 900));
    c._onLive({ type: "live_idle" });
    c._instant = false;
    await new Promise((r) => setTimeout(r, 400));
    late = true;
  }, { list, delay });
  return { ctx, page, errors };
}

// Does ``action`` and looks at every frame of the next 900 ms: the frames in which a curve that is seen runs through a
// name that is seen, and how often the plot's top moved.
const watch = (page, action) =>
  page.evaluate(async (action) => {
    const c = window.__card;
    const look = () => {
      const svg = c._es && c._es.svg;
      if (!svg) return null;
      const seen = (n) => {
        let o = 1;
        for (let a = n; a && a !== svg; a = a.parentNode) o *= parseFloat(getComputedStyle(a).opacity);
        return o > 0.05;
      };
      const boxes = [...svg.querySelectorAll('[data-role="phase-name"]')].filter(seen).map((t) => t.getBBox());
      const clip = svg.querySelector("#ca-plot rect");
      const clipTop = clip ? Number(clip.getAttribute("y")) : 0;
      let hit = false;
      for (const p of svg.querySelectorAll('path[fill="none"]')) {
        if (hit || !boxes.length || !p.getAttribute("d") || !seen(p)) continue;
        const len = p.getTotalLength();
        for (let l = 0; l <= len && !hit; l += 1) {
          const q = p.getPointAtLength(l);
          hit = q.y >= clipTop && boxes.some((b) => q.x >= b.x && q.x <= b.x + b.width && q.y >= b.y && q.y <= b.y + b.height);
        }
      }
      return { hit, names: boxes.length, top: c._geo.pad.top };
    };
    const frames = [];
    let on = true;
    const step = () => {
      if (!on) return;
      const f = look();
      if (f) frames.push(f);
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
    if (action === "swipe back") {
      c._inSwipe = true;
      const ghosts = c._swipeGhosts();
      const moved = c._navStep(-1);
      c._inSwipe = false;
      if (moved) c._swipeSlide(-1, ghosts);
    } else c.shadowRoot.querySelector(action).click();
    await new Promise((r) => setTimeout(r, 900));
    on = false;
    return { hits: frames.filter((f) => f.hit).length, named: frames.at(-1).names, tops: new Set(frames.map((f) => f.top)).size, end: frames.at(-1).top };
  }, action);

// The strip's rules of a chart with marks; ``curve`` must reach the top of the plot.
function checkStrip(r, base, curve, label) {
  assert.ok(r.boxes.length >= 2, `${label}: names drawn (${r.boxes.length})`);
  for (const [k, c] of Object.entries(r.curves)) assert.equal(c.inside, 0, `${label}: the ${k} curve has ${c.inside} sampled points in a name's box`);
  assert.ok(r.curves[curve].top <= r.top + 1, `${label}: the ${curve} curve reaches the top of the plot (${r.curves[curve].top} / ${r.top})`);
  assert.equal(r.top, base + STRIP, `${label}: the plot starts lower by the strip`);
  for (const b of r.boxes) assert.ok(b.y0 >= 0 && b.y1 <= r.top - 2, `${label}: "${b.text}" stands above the top grid line (${b.y0}..${b.y1} / ${r.top})`);
  for (const y of r.clipTop) assert.ok(y <= Math.min(...r.boxes.map((b) => b.y0)), `${label}: nothing clips a name (${y})`);
  if (r.plotClip != null) assert.ok(r.plotClip >= Math.max(...r.boxes.map((b) => b.y1)) - 0.5, `${label}: the curves' clip ends below the names (${r.plotClip})`);
  for (const [y1, y2] of r.lines) assert.ok(Math.abs(y1 - base) < 0.11 && y2 >= r.bottom - 0.11, `${label}: a line from the strip down (${y1}..${y2})`);
}

for (const type of ["chromium", "webkit"]) {
  if (!pw[type]) {
    console.log(`card phase strip: ${type} not installed`);
    continue;
  }
  let browser;
  try {
    browser = await pw[type].launch({ headless: true });
  } catch (err) {
    console.log(`card phase strip: SKIP (no ${type}: ${String(err).split("\n")[0]})`);
    process.exit(0);
  }
  for (const width of [390, 900]) {
    for (const name of Object.keys(BREWS)) {
      const label = `${type} ${name} @${width}`;
      const marked = await mount(browser, brewOf(name), width);
      const r = await look(marked.page);
      await done(marked.ctx, marked.errors, label);
      checkStrip(r, ESP_TOP, name === "pressure" ? "press" : name, label);
      const plain = await mount(browser, brewOf(name, null), width);
      const p = await look(plain.page);
      await done(plain.ctx, plain.errors, `${label}, no marks`);
      assert.equal(p.boxes.length, 0);
      assert.equal(p.top, ESP_TOP, `${label}: without marks the plot starts where it did`);
      assert.equal(p.plotH, p.height - ESP_TOP - 24 - p.band, `${label}: and has its height`);
      assert.equal(p.plotClip, ESP_TOP - 6, `${label}: and its clip`);
      assert.equal(r.height, p.height, `${label}: the chart's height is the same`);
      assert.equal(r.bottom, p.bottom, `${label}: the plot's bottom is the same`);
    }
    const label = `${type} pour-over @${width}`;
    const { ctx, page, errors } = await mount(browser, POUR, width);
    const r = await look(page);
    await done(ctx, errors, label);
    checkStrip(r, POUR_TOP, "weight", label);
    assert.equal(r.bottom, r.height - 26, `${label}: the plot's bottom is the same`);
    assert.equal(r.zone.length, 1);
    // (A narrow chart has the zone's name low inside the zone; a wide one in its own row above the numbers.)
    if (width < 480) assert.ok(r.zone[0].y0 > r.top, `${label}: the zone's name is in the plot`);
    else assert.ok(r.zone[0].y1 <= Math.min(...r.boxes.map((b) => b.y0)) + 0.5 && r.zone[0].y0 >= 0, `${label}: the zone's name is above the pour numbers (${r.zone[0].y0}..${r.zone[0].y1} / ${r.boxes[0].y0})`);
  }
  // Frame by frame, between a brew without marks and one with (a curve at the top of its axis).
  for (const name of ["flow", "pressure"]) {
    for (const delay of [0, 80]) {
      const label = `${type} ${name} to and from the marks, detail after ${delay} ms`;
      const { ctx, page, errors } = await mountTwo(browser, name, delay);
      const first = await watch(page, ".nav .prev");
      assert.ok(first.tops > 2 && first.end === ESP_TOP + STRIP && first.named >= 2, `${label}: the first visit glides the strip open (${JSON.stringify(first)})`);
      assert.equal(first.hits, 0, `${label}: first visit: ${first.hits} frames with a curve in a name`);
      // (Away by the arrow the leaving names fade while the curve rises: not judged here.)
      await watch(page, ".nav .next");
      const again = await watch(page, ".nav .prev");
      assert.equal(again.hits, 0, `${label}: loaded visit: ${again.hits} frames with a curve in a name`);
      const swiped = await watch(page, "swipe back");
      assert.equal(swiped.end, ESP_TOP, `${label}: swiped to the brew without marks`);
      assert.equal(swiped.hits, 0, `${label}: swipe back: ${swiped.hits} frames with a curve in a name`);
      await done(ctx, errors, label);
    }
  }
  // Live: the strip from the start (profile_phase_count), none without a second phase.
  for (const [count, scale] of [[3, false], [1, false], [null, true]]) {
    const label = `${type} live count=${count}${scale ? " scale" : ""}`;
    const { ctx, page, errors } = await makePage(browser, 390);
    await defined(page);
    await mountCard(page, {});
    const seen = await page.evaluate(async ({ count, scale }) => {
      const c = window.__card;
      const wait = () => new Promise((r) => setTimeout(r, 700));
      const read = () => {
        const g = c._geometry(c._espBrew());
        return { top: g.pad.top, names: c._es.svg.querySelectorAll('[data-role="phase-name"]').length, y: [...c._es.svg.querySelectorAll('[data-role="phase-name"]')].map((n) => Number(n.getAttribute("y"))) };
      };
      const msg = (type, t, extra) => c._onLive({ type, live_format: 2, start_ts: 0, dose: 18, weight: t * 2, flow: 2, timer: t, elapsed: t, phase: "brewing", stop: null, cut: null, target: 36, points: [[t, t * 2, 2]], power_points: [], ...extra });
      const phases = count == null ? {} : { profile_phases: [], profile_phase_count: count };
      msg("live_start", 0.5, { ...(scale ? {} : { throttle: { mode: "throttle", applied: true, controlled: true, pump: true, profile: "Test" } }), ...phases });
      await wait();
      const out = [read()];
      for (const [t, list] of [[3, [[-0.5, 0, "One", null]]], [6, [[-0.5, 0, "One", null], [4, 1, "Two", "duration"]]]]) {
        msg("live_points", t, count == null ? {} : { profile_phases: count < 2 ? list.slice(0, 1) : list });
        await wait();
        out.push(read());
      }
      return out;
    }, { count, scale });
    const top = count >= 2 ? ESP_TOP + STRIP : ESP_TOP;
    assert.deepEqual(seen.map((s) => s.top), [top, top, top], `${label}: the plot's top through the brew`);
    if (count >= 2) {
      assert.deepEqual(seen.map((s) => s.names), [0, 1, 2], `${label}: the names come in`);
      assert.equal(new Set(seen.flatMap((s) => s.y)).size, 1, `${label}: and stand in one row`);
    }
    await done(ctx, errors, label);
  }
  await browser.close();
}

console.log(`card phase strip: ${scenarios} scenarios OK`);
