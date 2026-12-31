// Browser test (headless Chromium by Playwright) of the espresso chart's shared
// grid and time axis, and of the Dosis tile:
//  - pressure and weight tick labels sit on the flow grid lines (offset 0) for
//    2 to 6 flow intervals, with and without pressure or weight, 3-digit weights;
//  - every time label equals its value ("12s"), has one mark up from the plot's
//    0 line and, with a pump band, one more up from the band's baseline;
//  - the marks are drawn above the flow fill and under the curves;
//  - the chart shows no unit text except the "s" of the time labels;
//  - the time steps are exact (1, 2, 5, 10, 15, 30, 60 s), at most 9 intervals;
//  - stored views of all four hardware stages render (the real brew of
//    2026-12-13 and variants of it), at the widths 390 and 900;
//  - the live view and the ready view obey the same rules;
//  - the Dosis tile looks like the Zeit tile (size, weight, unit, baseline, colour);
//  - the pour-over chart draws the same frame (stored, ready, live and replay views,
//    at 390 and 1180 px): weight labels on the flow grid, exact whole-second time
//    labels with their ticks, no unit captions, its big tiles typed like the espresso tiles,
//    the replay's ghost.
// Waiting is on a fake clock only. Run: node tests/card_chart_grid_test.mjs
// (skips without Playwright / Chromium).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadPlaywright, makePage } from "./pw_helper.mjs";
import { openMotion } from "./motion_harness.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card chart grid: SKIP (Playwright not available)");
  process.exit(0);
}
let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card chart grid: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}
const here = path.dirname(fileURLToPath(import.meta.url));
const REAL = JSON.parse(fs.readFileSync(path.join(here, "fixtures/brew_espresso_2026-12-13.json"), "utf8"));

const EPS = 1e-6;
const STEPS = [1, 2, 5, 10, 15, 30, 60];
let groups = 0;
const failures = [];

// One assertion group: a failure is recorded (and the run goes on), so the
// final report says how many groups fail.
// A time label: whole seconds below a minute ("45s"), from 60 s on m:ss ("1:00").
const tl = (v) => (v < 60 ? `${v}s` : `${Math.floor(v / 60)}:${String(v % 60).padStart(2, "0")}`);
function group(name, fn) {
  groups++;
  try {
    fn();
  } catch (err) {
    failures.push(`${name}: ${String(err.message).split("\n")[0]}`);
  }
}

// ---- brews -------------------------------------------------------------

// A synthetic stored brew: ramp up to ``peak`` g/s, then hold. Options: pump (band), measured, pressure, weights.
function synth({ peak = 2.5, duration = 30, pump = true, measured = false, pressure = true, weights = true, id = "s" }) {
  const profile = [];
  if (weights) {
    // Flow ramps 0 -> peak over a third of the brew and holds; the weight is its integral
    // (the card derives the displayed flow from the weight, so both must agree).
    let w = 0;
    for (let k = 0; k * 0.25 <= duration; k++) {
      const t = k * 0.25;
      const f = t < 4 ? 0 : Math.min(peak, ((t - 4) / (duration / 3)) * peak);
      w += f * 0.25;
      profile.push([+t.toFixed(2), +w.toFixed(2), +f.toFixed(2)]);
    }
  }
  // Without weights the scale delivered nothing but zeros (an empty profile draws no chart at all).
  if (!weights) profile.push([0, 0, 0], [duration, 0, 0]);
  const brew = { id, start: "2026-12-13T12:00:00+00:00", duration, dose: 18, yield: profile.length ? profile[profile.length - 1][1] : 0, ratio: 2, relay_offset: 0.4, method: "espresso", profile };
  if (pressure) {
    brew.pressure = [];
    for (let k = 0; k <= duration * 10; k++) brew.pressure.push([+(k * 0.1).toFixed(1), +Math.min(9, k * 0.1 * 1.4).toFixed(1)]);
    brew.pressure_points = brew.pressure.length;
  }
  const th = { mode: pump ? "throttle" : "observe", applied: pump, controlled: pump, pump };
  if (pump) th.power = [[-0.4, 100], [6, 60], [12, 90]];
  if (pump && measured) {
    th.power_measured = [];
    for (let k = 0; k < 30; k++) th.power_measured.push([+(0.1 + k * 0.9).toFixed(2), 60 + (k % 5) * 6]);
  }
  brew.throttle = th;
  return brew;
}

// The real brew in the four hardware stages.
function real(stage) {
  const b = structuredClone(REAL);
  const th = b.throttle;
  if (stage === 1) {
    th.pump = false;
    th.mode = "observe";
    delete th.power;
    delete th.power_measured;
    delete b.pressure;
  } else if (stage === 2) {
    th.pump = true;
    delete th.power_measured;
    delete b.pressure;
  } else if (stage === 3) {
    th.pump = true;
    delete th.power_measured;
  } else {
    th.pump = true;
    assert.ok(Array.isArray(th.power_measured) && th.power_measured.length, "stage 4 has the measured power");
  }
  delete b.max_pressure;
  return b;
}

// ---- page helpers ------------------------------------------------------

// A card showing one stored brew, on a fake clock (nothing waits for real).
async function mountStored(detail, width) {
  const { ctx, page, errors } = await makePage(browser, width);
  await page.clock.install({ time: 0 });
  const summary = { ...detail, points: (detail.profile || []).length };
  delete summary.profile;
  delete summary.pressure;
  if (summary.throttle) {
    summary.throttle = { ...summary.throttle };
    delete summary.throttle.power_measured;
  }
  const hasPressure = Array.isArray(detail.pressure);
  await page.evaluate(({ summary, detail, hasPressure }) => {
    const c = document.createElement("coffee-assistant-brew-card");
    c.setConfig({});
    c.hass = {
      language: "en", locale: { language: "en" },
      states: { "switch.coffee_station_brew": { state: "off", attributes: {} } },
      entities: { "switch.coffee_station_brew": { platform: "coffee_assistant", translation_key: "brew", entity_id: "switch.coffee_station_brew" } },
      connection: { subscribeMessage: async () => () => {}, addEventListener() {}, removeEventListener() {} },
      callWS: async (m) => {
        if (m.type.endsWith("/brews")) return { brews: [summary], pressure: hasPressure ? { max_pressure: 9 } : {} };
        if (m.type.endsWith("/brew")) return { brew: detail };
        return {};
      },
    };
    document.getElementById("box").appendChild(c);
    window.__card = c;
  }, { summary, detail, hasPressure });
  await page.clock.runFor(1500);
  return { ctx, page, errors };
}

// A card without a stored brew (live and ready views are fed by messages).
async function mountEmpty(width, pressureMax) {
  const { ctx, page, errors } = await makePage(browser, width);
  await page.clock.install({ time: 0 });
  await page.evaluate((pressureMax) => {
    const c = document.createElement("coffee-assistant-brew-card");
    c._load = () => {};
    c._subscribe = () => {};
    c.setConfig({});
    c.hass = { language: "en", locale: { language: "en" }, states: {}, entities: {}, connection: { subscribeMessage: async () => () => {}, addEventListener() {}, removeEventListener() {} }, callWS: async () => ({}) };
    document.getElementById("box").appendChild(c);
    if (pressureMax != null) c._pressureMax = pressureMax;
    window.__card = c;
  }, pressureMax);
  await page.clock.runFor(500);
  return { ctx, page, errors };
}

// Reads the drawn chart: frame lines and labels, time marks, layer order,
// every text. Plain numbers only (no DOM nodes leave the page).
function readChart(page) {
  return page.evaluate(() => {
    const c = window.__card;
    const svg = c._es.svg;
    const num = (e, a) => Number(e.getAttribute(a));
    const frame = svg.querySelector('[data-layer="frame"]');
    const hlines = [...frame.querySelectorAll("line:not([data-role])")]
      .filter((l) => l.getAttribute("y1") === l.getAttribute("y2"))
      .map((l) => num(l, "y1"));
    const leftTexts = [...frame.querySelectorAll("text:not([data-role])")]
      .filter((t) => t.getAttribute("text-anchor") === "end")
      .map((t) => ({ y: num(t, "y"), s: t.textContent }));
    const roleTexts = (role) => [...svg.querySelectorAll(`text[data-role="${role}"]`)].map((t) => ({ x: num(t, "x"), y: num(t, "y"), v: Number(t.getAttribute("data-v")), s: t.textContent }));
    const marks = (role) => [...svg.querySelectorAll(`line[data-role="${role}"]`)].map((l) => ({ x1: num(l, "x1"), x2: num(l, "x2"), y1: num(l, "y1"), y2: num(l, "y2"), v: Number(l.getAttribute("data-v")), stroke: l.getAttribute("stroke") }));
    // Document order of the layers and the curves.
    const plot = svg.querySelector('[data-layer="plot"]');
    const kids = [...(plot || svg).children];
    const idx = (pred) => kids.findIndex(pred);
    const order = {
      area: idx((n) => n.tagName === "path" && n.getAttribute("fill-opacity") === "0.12"),
      marks: idx((n) => n.getAttribute("data-layer") === "time-marks"),
      weight: idx((n) => n.tagName === "path" && n.getAttribute("stroke-dasharray") === "4 3"),
      flow: idx((n) => n.tagName === "path" && n.getAttribute("stroke-width") === "2.25"),
      pumpArea: idx((n) => n.getAttribute("data-role") === "pump-area"),
      marksLow: idx((n) => n.getAttribute("data-layer") === "time-marks-low"),
      pumpLine: idx((n) => n.getAttribute("data-role") === "pump-power"),
    };
    const texts = [];
    const walker = document.createTreeWalker(svg, NodeFilter.SHOW_TEXT);
    // (The phase names are profile text, not axis text: tests/card_phase_marks_test.mjs.)
    while (walker.nextNode()) if (walker.currentNode.nodeValue.trim() && !walker.currentNode.parentNode.closest('[data-role="phase-name"]')) texts.push(walker.currentNode.nodeValue.trim());
    const g = c._geometry(c._espBrew());
    // (The geometry's times are stored ones; the labels are on the shown clock, ``off`` later: from the pump start.)
    return {
      hlines, leftTexts,
      weight: roleTexts("weight-tick"), pressure: roleTexts("pressure-tick"), time: roleTexts("time-tick"),
      up: marks("time-mark"), low: marks("time-mark-low"), order, texts,
      geo: { n: Math.round(g.fAxis.max / g.fAxis.step), fStep: g.fAxis.step, band: g.band, plotH: g.plotH, tMax: g.tMax + (g.off || 0), tTicks: g.tAxis.ticks, tStep: g.tAxis.step, wStep: g.wAxis.step, pStep: g.pAxis ? g.pAxis.step : null, hasP: !!g.pAxis, padTop: g.yF(0) - g.plotH, x0: g.x(g.tMin || 0), x1: g.x(g.tMax) },
      chartH: c._chartH,
    };
  });
}

// ---- the checks (each one assertion group) -----------------------------

// ``want``: { pressure: bool, band: bool }
function checkChart(label, r, want) {
  const { geo } = r;
  group(`${label}: flow grid has n+1 lines`, () => {
    assert.equal(r.hlines.length, r.leftTexts.length);
    assert.ok(r.hlines.length >= 3, `lines ${r.hlines.length}`);
  });
  // Offset of a label to its flow line: the same constant as the flow axis' own label.
  const base = r.leftTexts.length ? r.leftTexts[0].y - r.hlines[0] : 0;
  for (const [name, list, stepKey] of [["weight", r.weight, "wStep"], ["pressure", r.pressure, "pStep"]]) {
    if (name === "pressure" && !want.pressure) {
      group(`${label}: no pressure axis`, () => {
        assert.equal(list.length, 0);
        assert.equal(geo.hasP, false);
      });
      continue;
    }
    group(`${label}: ${name} labels on the flow lines (offset 0)`, () => {
      assert.equal(list.length, r.hlines.length, "one label per flow line");
      list.forEach((t, k) => {
        assert.ok(Math.abs(t.y - (r.hlines[k] + base)) < EPS, `${name} label ${k} y ${t.y} vs line ${r.hlines[k]} + ${base}`);
        assert.ok(Math.abs(t.y - r.leftTexts[k].y) < EPS, `${name} label ${k} is level with the flow label`);
      });
    });
    group(`${label}: ${name} labels are k * step`, () => {
      const step = geo[stepKey];
      assert.ok(step > 0);
      list.forEach((t, k) => {
        // (The pressure labels carry no data-v: the number is read from the text.)
        const v = name === "pressure" ? Number(t.s) : t.v;
        assert.ok(Math.abs(v - k * step) < EPS, `${name} label ${k}: ${v} vs ${k * step}`);
        assert.equal(t.s, String(v), `${name} label text`);
      });
    });
  }
  group(`${label}: time labels equal their value and are exact steps`, () => {
    assert.ok(r.time.length >= 2);
    r.time.forEach((t) => assert.equal(t.s, tl(t.v)));
    const step = r.time[1].v - r.time[0].v;
    assert.ok(STEPS.includes(step), `step ${step}`);
    assert.equal(r.time[0].v, 0);
    r.time.forEach((t, k) => assert.ok(Math.abs(t.v - k * step) < EPS, "even steps"));
    assert.ok(r.time.length - 1 <= 9, `${r.time.length - 1} intervals`);
  });
  group(`${label}: each time label has one upper mark, 5 px up from the 0 line, same x`, () => {
    assert.equal(r.up.length, r.time.length);
    const y0 = geo.padTop + geo.plotH;
    r.time.forEach((t, k) => {
      const m = r.up[k];
      assert.equal(m.v, t.v);
      assert.ok(Math.abs(m.x1 - t.x) < EPS && Math.abs(m.x2 - t.x) < EPS, "x");
      assert.ok(Math.abs(m.y2 - y0) < EPS, `y2 ${m.y2} vs ${y0}`);
      assert.ok(Math.abs(m.y1 - (y0 - 5)) < EPS, "5 px long, pointing up");
      assert.equal(m.stroke, "var(--divider-color)");
    });
  });
  group(`${label}: lower marks only with a pump band, from the band's baseline`, () => {
    if (!want.band) {
      assert.equal(geo.band > 0, false);
      assert.equal(r.low.length, 0);
      assert.equal(r.order.marksLow, -1, "no lower mark group");
      return;
    }
    assert.ok(geo.band > 0);
    assert.equal(r.low.length, r.time.length);
    const yb = geo.padTop + geo.plotH + geo.band - 2;
    r.time.forEach((t, k) => {
      const m = r.low[k];
      assert.equal(m.v, t.v);
      assert.ok(Math.abs(m.x1 - t.x) < EPS, "x");
      assert.ok(Math.abs(m.y2 - yb) < EPS && Math.abs(m.y1 - (yb - 5)) < EPS, "5 px up from the baseline");
      assert.equal(m.stroke, "var(--divider-color)");
    });
  });
  group(`${label}: layer order (fill, marks, curves${want.band ? ", pump fill, lower marks, pump line" : ""})`, () => {
    const o = r.order;
    assert.ok(o.marks >= 0);
    if (o.area >= 0) assert.ok(o.area < o.marks, "marks above the flow fill");
    if (o.weight >= 0) assert.ok(o.marks < o.weight, "marks under the weight curve");
    if (o.flow >= 0) assert.ok(o.marks < o.flow, "marks under the flow curve");
    if (want.band) {
      assert.ok(o.pumpArea >= 0 && o.marksLow > o.pumpArea, "lower marks above the pump fill");
      if (o.pumpLine >= 0) assert.ok(o.marksLow < o.pumpLine, "lower marks under the pump line");
    }
  });
  group(`${label}: no unit text but the s of the time labels`, () => {
    r.texts.forEach((s) => {
      assert.match(s, /^(-?\d+(\.\d+)?s?|\d+:\d\d)$/, `text "${s}"`);
      assert.doesNotMatch(s, /bar|%|g/);
    });
    const withS = r.texts.filter((s) => s.endsWith("s"));
    assert.equal(withS.length, r.time.filter((t) => t.v < 60).length, "only the time labels below a minute carry an s (from 60 s on: m:ss)");
  });
}

// ---- 1. stored views of the four hardware stages -----------------------
for (const width of [390, 900]) {
  for (const stage of [1, 2, 3, 4]) {
    const label = `real stage ${stage} @${width}`;
    const { ctx, page, errors } = await mountStored(real(stage), width);
    const r = await readChart(page);
    group(`${label}: renders`, () => assert.ok(r.hlines.length >= 3 && r.time.length >= 2));
    checkChart(label, r, { pressure: stage >= 3, band: stage >= 2 });
    if (width === 900) {
      // (The brew ran 33.8 s; the scale kept recording until 40.1 s.)
      group(`${label}: the 40.1 s record shows 0..45 s in 5 s steps`, () => {
        assert.equal(r.geo.tMax, 45);
        assert.deepEqual(r.time.map((t) => t.v), [0, 5, 10, 15, 20, 25, 30, 35, 40, 45]);
      });
    }
    group(`${label}: stored axis ends on its last label`, () => {
      assert.equal(r.geo.tTicks[r.geo.tTicks.length - 1], r.geo.tMax);
      assert.ok(Math.abs(r.time[r.time.length - 1].x - r.geo.x1) < EPS);
    });
    group(`${label}: no page errors`, () => assert.deepEqual(errors, []));
    await ctx.close();
  }
}

// ---- 2. synthetic brews: n = 2..6, 3-digit weights, no pressure, no weight
const seenN = new Set();
const cases = [];
for (const peak of [0.5, 0.8, 1.2, 1.5, 1.8, 2.2, 2.6, 3, 3.5, 4, 4.8, 5.5, 6, 7, 9, 12]) {
  for (const duration of [30, 60]) cases.push({ name: `peak ${peak} ${duration} s`, brew: synth({ peak, duration, measured: peak > 4, id: `p${peak}d${duration}` }) });
}
cases.push({ name: "3 digits, 42 s", brew: synth({ peak: 6, duration: 42 }) });
cases.push({ name: "no pressure", brew: synth({ peak: 3, pressure: false }) });
cases.push({ name: "no pressure, no pump", brew: synth({ peak: 3, pressure: false, pump: false }) });
cases.push({ name: "pressure, no pump", brew: synth({ peak: 3, pump: false }) });
cases.push({ name: "no weight points", brew: synth({ peak: 3, weights: false, duration: 20 }) });
cases.push({ name: "no weight points, no pressure", brew: synth({ peak: 3, weights: false, pressure: false, pump: false, duration: 20 }) });
for (const width of [390, 900]) {
  for (const c of cases) {
    const label = `${c.name} @${width}`;
    const { ctx, page, errors } = await mountStored(c.brew, width);
    const r = await readChart(page);
    checkChart(label, r, { pressure: Array.isArray(c.brew.pressure), band: !!c.brew.throttle.pump });
    if (c.brew.profile.length && width === 900) seenN.add(r.geo.n);
    if (process.env.DBG) console.log(label, r.geo.n, r.geo.fStep);
    group(`${label}: no page errors`, () => assert.deepEqual(errors, []));
    await ctx.close();
  }
}
// The card's flow axis (four-ish steps of 1, 2, 2.5, 5 x 10^k) yields 2 to 4 intervals for a stored brew; the
// drawn charts above cover those. 5 and 6 intervals are checked on the scales' own arithmetic: the
// label k * step lies on flow line k * fStep exactly (ratio * step = fStep).
group("flow interval counts 3, 4 and 5 were drawn, no other", () => {
  // (The shared grid has 3, 4 or 5 flow intervals, whichever leaves the least headroom.)
  for (const n of [3, 4, 5]) assert.ok(seenN.has(n), `n=${n} missing, saw ${[...seenN]}`);
  for (const n of seenN) assert.ok(n === 3 || n === 4 || n === 5, `n=${n} is not 3, 4 or 5`);
});
{
  const { ctx, page } = await makePage(browser, 600);
  const rows = await page.evaluate(() => {
    const { sharedPressureAxis, sharedWeightAxis } = customElements.get("coffee-assistant-brew-card").math;
    if (!sharedPressureAxis || !sharedWeightAxis) return null;
    const out = [];
    for (const n of [2, 3, 4, 5, 6]) {
      for (const fStep of [0.25, 0.5, 1, 2, 2.5, 5]) {
        const fAxis = { max: n * fStep, step: fStep };
        for (const need of [10, 40, 99, 180, 250, 999]) {
          const w = sharedWeightAxis(fAxis, need);
          out.push({ n, fStep, need, kind: "w", step: w.step, got: w.n, ticks: w.ticks, onGrid: w.ticks.map((v) => v * w.ratio), covers: w.max >= need });
        }
        for (const need of [0.5, 3, 6, 9, 9.9, 12]) {
          const p = sharedPressureAxis(fAxis, need);
          const ticks = [];
          for (let k = 0; k <= p.n; k++) ticks.push(k * p.step);
          out.push({ n, fStep, need, kind: "p", step: p.step, got: p.n, ticks, onGrid: ticks.map((v) => v * p.ratio), covers: p.n * p.step >= need || p.step === 5 });
        }
      }
    }
    return out;
  });
  // The grid's n is 3, 4 or 5, whichever leaves the least headroom over weight and pressure (the flow range counts three quarters); labels on the lines.
  const grids = await page.evaluate(() => {
    const m = customElements.get("coffee-assistant-brew-card").math;
    if (!m.sharedGrid) return null;
    const out = [];
    for (const fPeak of [0.5, 1, 1.8, 2.5, 3, 4.2, 5.5, 7, 9.5, 12]) {
      for (const wNeed of [10, 40, 99, 180, 225, 300, 400]) {
        for (const pNeed of [null, 3, 9]) {
          const pick = m.sharedGrid(fPeak, 1, wNeed, pNeed);
          const heads = [3, 4, 5].map((n) => {
            const f = m.gridAxis(fPeak, 1, n);
            const w = m.sharedWeightAxis(f, wNeed);
            const p = pNeed != null ? m.sharedPressureAxis(f, pNeed) : null;
            return { n, f: f.max / Math.max(fPeak, 1) - 1, w: w.max / wNeed - 1, p: p ? p.top / pNeed - 1 : 0 };
          });
          out.push({ fPeak, wNeed, pNeed, wMax: pick.wAxis.max, n: Math.round(pick.fAxis.max / pick.fAxis.step), head: pick.head, heads, wTicks: pick.wAxis.ticks.map((v) => v * pick.wAxis.ratio), fStep: pick.fAxis.step, pTicks: pick.pAxis ? Array.from({ length: pick.pAxis.n + 1 }, (_, k) => k * pick.pAxis.step * pick.pAxis.ratio) : [] });
        }
      }
    }
    return out;
  });
  group("the shared grid: n is 3, 4 or 5, the least headroom, weight and pressure ticks exactly on the flow lines", () => {
    assert.ok(grids, "sharedGrid is not exported");
    for (const g of grids) {
      assert.ok(g.n === 3 || g.n === 4 || g.n === 5, `n ${g.n}`);
      const sum = (h) => 0.75 * h.f + h.w + h.p;
      assert.ok(g.head <= Math.min(...g.heads.map(sum)) + 1e-9, `headroom ${g.head} is not minimal for ${JSON.stringify(g.heads)}`);
      g.wTicks.forEach((y, k) => assert.ok(Math.abs(y - k * g.fStep) < EPS, `weight tick ${k} off the flow line: ${y}`));
      g.pTicks.forEach((y, k) => assert.ok(Math.abs(y - k * g.fStep) < EPS, `pressure tick ${k} off the flow line: ${y}`));
    }
    // A 225 g plan: 0-300 g (3 intervals of 100 g), not 0-400.
    const plan = grids.find((g) => g.wNeed === 225 && g.pNeed == null && g.fPeak === 3);
    assert.equal(plan.wMax, 300, "225 g: 0-300");
    assert.equal(plan.n, 3);
  });
  group("the shared-axis helpers are exported", () => assert.ok(rows, "sharedPressureAxis / sharedWeightAxis missing"));
  for (const n of rows ? [2, 3, 4, 5, 6] : []) {
    group(`n=${n}: weight and pressure tick values sit on the flow grid lines (arithmetic)`, () => {
      for (const r of rows.filter((x) => x.n === n)) {
        assert.equal(r.got, n);
        r.onGrid.forEach((y, k) => assert.ok(Math.abs(y - k * r.fStep) < EPS, `${r.kind} need ${r.need} fStep ${r.fStep} k ${k}: ${y}`));
        r.ticks.forEach((v, k) => assert.ok(Math.abs(v - k * r.step) < EPS, "label sequence k * step"));
        assert.ok(r.covers, `${r.kind} step covers need ${r.need}`);
      }
    });
  }
  await ctx.close();
}

// 3-digit weights really occur on the weight axis.
{
  const { ctx, page } = await mountStored(synth({ peak: 6, duration: 42 }), 900);
  const r = await readChart(page);
  group("3-digit weight labels", () => assert.ok(r.weight.some((t) => t.v >= 100), `labels ${r.weight.map((t) => t.v)}`));
  group("42 s brew: ticks 0..45 in steps of 5 s", () => {
    assert.deepEqual(r.time.map((t) => t.s), ["0s", "5s", "10s", "15s", "20s", "25s", "30s", "35s", "40s", "45s"]);
    assert.equal(r.geo.tMax, 45);
  });
  await ctx.close();
}

// ---- 3. live view -------------------------------------------------------
async function liveCase(label, { width, pressure, pump, duration }) {
  const { ctx, page, errors } = await mountEmpty(width, pressure ? 9 : null);
  await page.evaluate(({ pressure, pump, duration }) => {
    const c = window.__card;
    const pts = [];
    let w = 0;
    for (let i = 0; i * 0.25 <= duration; i++) {
      const t = i * 0.25;
      const f = t < 5 ? 0 : 2.4;
      w += f * 0.25;
      pts.push([t, +w.toFixed(2), f]);
    }
    const n = pts.length - 1;
    const th = pump ? { relay_offset: 0.4, mode: "throttle", applied: true, controlled: true, pump: true, profile: "Lever" } : null;
    const msg = { type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: pts, weight: pts[n][1], flow: pts[n][2], timer: pts[n][0], elapsed: pts[n][0] + 0.1, phase: "brewing", stop: null, cut: null, target: 36, target_source: "ratio", throttle: th, open_point: null, flow_phases: [], pressure_phases: [] };
    if (pump) Object.assign(msg, { power_points: [[-0.4, 100], [6, 60]], power_reset: true });
    if (pressure) {
      const pp = [];
      for (let i = 0; i <= duration * 10; i++) pp.push([+(i * 0.1).toFixed(1), +Math.min(9, i * 0.1 * 1.4).toFixed(1)]);
      Object.assign(msg, { pressure_points: pp, max_pressure: 9, pressure: 9, pressure_lost: null });
    }
    c._onLive(msg);
  }, { pressure, pump, duration });
  await page.clock.runFor(2000);
  const r = await readChart(page);
  checkChart(label, r, { pressure, band: pump });
  group(`${label}: live axis labels stay within the plot`, () => {
    r.time.forEach((t) => assert.ok(t.x >= r.geo.x0 - EPS && t.x <= r.geo.x1 + EPS, `x ${t.x}`));
  });
  group(`${label}: no page errors`, () => assert.deepEqual(errors, []));
  await ctx.close();
}
for (const width of [390, 900]) {
  await liveCase(`live scale only @${width}`, { width, pressure: false, pump: false, duration: 12 });
  await liveCase(`live pump @${width}`, { width, pressure: false, pump: true, duration: 12 });
  await liveCase(`live pump+pressure @${width}`, { width, pressure: true, pump: true, duration: 12 });
  await liveCase(`live long @${width}`, { width, pressure: true, pump: true, duration: 42 });
}

// The ready view (empty live chart): grid, marks, labels like any other.
for (const width of [390, 900]) {
  for (const pressure of [false, true]) {
    const label = `ready view ${pressure ? "with" : "no"} pressure @${width}`;
    const { ctx, page, errors } = await mountEmpty(width, pressure ? 9 : null);
    await page.evaluate(() => window.__card._onLive({ type: "live_ready", ready: true, dose: 18, target: 36, target_source: "ratio" }));
    await page.clock.runFor(1500);
    const r = await readChart(page);
    checkChart(label, r, { pressure, band: false });
    group(`${label}: no page errors`, () => assert.deepEqual(errors, []));
    await ctx.close();
  }
}

// ---- 4. the Dosis tile looks like the Zeit tile -------------------------
function tileStyles(page) {
  return page.evaluate(() => {
    const c = window.__card;
    const find = (key) => {
      const label = c._t(key);
      return [...c.shadowRoot.querySelectorAll(".stats .stat")].find((s) => s.querySelector(".label").textContent.trim() === label);
    };
    const read = (stat) => {
      const v = stat.querySelector(".value");
      const u = stat.querySelector(".unit");
      const cv = getComputedStyle(v);
      const cu = getComputedStyle(u);
      const vr = v.getBoundingClientRect();
      const ur = u.getBoundingClientRect();
      return {
        cls: stat.className,
        vFont: cv.fontSize, vWeight: cv.fontWeight, vColor: cv.color, vLine: cv.lineHeight,
        uFont: cu.fontSize, uWeight: cu.fontWeight, uColor: cu.color, uMargin: cu.marginLeft,
        vH: vr.height, baselineGap: vr.bottom - ur.bottom,
        unit: u.textContent,
      };
    };
    const out = { zeit: read(find("time")), dosis: read(find("dose")), flow: read(find("flow_rate")) };
    const p = c.shadowRoot.querySelector(".stats .stat.pressure");
    // (The pressure tile has no unit until a value arrives: only its value colour is read.)
    if (p) out.pressure = { vColor: getComputedStyle(p.querySelector(".value")).color };
    return out;
  });
}
function checkTiles(label, s) {
  group(`${label}: Dosis is a big tile`, () => assert.match(s.dosis.cls, /\bbig\b/));
  group(`${label}: Dosis value typography equals Zeit's`, () => {
    for (const k of ["vFont", "vWeight", "vLine", "vH"]) assert.equal(s.dosis[k], s.zeit[k], k);
    assert.ok(parseFloat(s.dosis.vFont) > 16, "big font");
  });
  group(`${label}: Dosis unit equals Zeit's`, () => {
    for (const k of ["uFont", "uWeight", "uColor", "uMargin"]) assert.equal(s.dosis[k], s.zeit[k], k);
    assert.equal(s.dosis.unit, "g");
  });
  group(`${label}: Dosis baseline relation equals Zeit's`, () => {
    assert.ok(Math.abs(s.dosis.baselineGap - s.zeit.baselineGap) < 0.5, `${s.dosis.baselineGap} vs ${s.zeit.baselineGap}`);
  });
  group(`${label}: Dosis colour is neutral (Zeit's), not flow or pressure colour`, () => {
    assert.equal(s.dosis.vColor, s.zeit.vColor);
    assert.notEqual(s.dosis.vColor, s.flow.vColor);
    if (s.pressure) assert.notEqual(s.dosis.vColor, s.pressure.vColor);
  });
}
for (const pressure of [false, true]) {
  // ready view
  {
    const { ctx, page, errors } = await mountEmpty(600, pressure ? 9 : null);
    await page.evaluate(() => window.__card._onLive({ type: "live_ready", ready: true, dose: 18, target: 36, target_source: "ratio" }));
    await page.clock.runFor(1500);
    checkTiles(`ready ${pressure ? "with" : "no"} pressure`, await tileStyles(page));
    group(`ready tiles ${pressure}: no page errors`, () => assert.deepEqual(errors, []));
    await ctx.close();
  }
  // live view
  {
    const { ctx, page, errors } = await mountEmpty(600, pressure ? 9 : null);
    await page.evaluate((pressure) => {
      const c = window.__card;
      const pts = [[0, 0, 0], [0.25, 0, 0], [0.5, 1, 4], [0.75, 2, 4]];
      const msg = { type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: pts, weight: 2, flow: 4, timer: 0.75, elapsed: 0.8, phase: "brewing", stop: null, cut: null, target: 36, target_source: "ratio", throttle: null, open_point: null, flow_phases: [], pressure_phases: [] };
      if (pressure) Object.assign(msg, { pressure_points: [[0, 1], [0.5, 4]], max_pressure: 9, pressure: 4, pressure_lost: null });
      c._onLive(msg);
    }, pressure);
    await page.clock.runFor(1500);
    checkTiles(`live ${pressure ? "with" : "no"} pressure`, await tileStyles(page));
    group(`live tiles ${pressure}: no page errors`, () => assert.deepEqual(errors, []));
    await ctx.close();
  }
}

// ---- 5. the pour-over chart: the same frame, in every view --------------
const POUR = JSON.parse(fs.readFileSync(path.join(here, "fixtures/pourover_replay_stored_2026-12-02.json"), "utf8")).brew;

// Reads the pour-over chart's frame (the shared one) and its layers; plain numbers only.
function readPour(M) {
  return M.ev(() => {
    const c = window.__mh.card;
    const svg = c._pc.svg;
    const num = (e, a) => Number(e.getAttribute(a));
    const frame = svg.querySelector('[data-layer="frame"]');
    const hlines = [...frame.querySelectorAll("line:not([data-role])")].filter((l) => l.getAttribute("y1") === l.getAttribute("y2")).map((l) => num(l, "y1"));
    const left = [...frame.querySelectorAll("text:not([data-role])")].filter((t) => t.getAttribute("text-anchor") === "end").map((t) => ({ y: num(t, "y"), s: t.textContent }));
    const role = (r) => [...svg.querySelectorAll(`text[data-role="${r}"]`)].map((t) => ({ x: num(t, "x"), y: num(t, "y"), v: Number(t.getAttribute("data-v")), s: t.textContent }));
    const marks = (r) => [...svg.querySelectorAll(`line[data-role="${r}"]`)].map((l) => ({ x1: num(l, "x1"), x2: num(l, "x2"), y1: num(l, "y1"), y2: num(l, "y2"), v: Number(l.getAttribute("data-v")) }));
    const plot = svg.querySelector('[data-layer="plot"]');
    const kids = [...plot.children];
    const idx = (f) => kids.findIndex(f);
    const order = {
      area: idx((n) => n.tagName === "path" && n.getAttribute("fill-opacity") === "0.12"),
      marks: idx((n) => n.getAttribute("data-layer") === "time-marks"),
      flow: idx((n) => n.tagName === "path" && n.getAttribute("stroke") === "var(--primary-color)" && n.getAttribute("fill") === "none" && !n.getAttribute("data-role")),
      weight: idx((n) => n.getAttribute("data-role") === "weight"),
    };
    const frameTexts = [...frame.querySelectorAll("text")].map((t) => t.textContent.trim());
    const g = c._geo;
    const pad = g.pad;
    const sh = g.shown;
    const plotW = Math.max(10, g.width - pad.left - sh.padRight);
    const plotH = sh.chartH - pad.top - pad.bottom - sh.band;
    return {
      hlines, left, weight: role("weight-tick"), time: role("time-tick"), up: marks("time-mark"), low: marks("time-mark-low"), order, frameTexts,
      ghost: [...svg.querySelectorAll('[data-layer="ghost"]')].map((n) => ({ paths: n.querySelectorAll("path").length, opacity: getComputedStyle(n).opacity })),
      geo: { tMin: sh.tMin, tMax: sh.tMax, x: (t) => 0, plotH, plotW, padLeft: pad.left, padTop: pad.top, wStep: Number(c._geo.target.wRatio) },
      x: { x0: pad.left + ((0 - sh.tMin) / (sh.tMax - sh.tMin)) * plotW, per: plotW / (sh.tMax - sh.tMin) },
      baseline: pad.top + plotH,
      moving: !!c._geoTw,
    };
  });
}

function checkPour(label, r) {
  group(`${label}: weight labels on the flow grid lines (offset 0)`, () => {
    assert.ok(r.hlines.length >= 3, `grid lines ${r.hlines.length}`);
    assert.equal(r.left.length, r.hlines.length);
    assert.equal(r.weight.length, r.hlines.length);
    // (By place, not by order: the labels of an earlier view may still be fading in the list.)
    for (const w of r.weight) assert.ok(r.left.some((l) => Math.abs(l.y - w.y) < EPS), `weight label ${w.s} level with a flow label`);
    const ws = [...r.weight].sort((a, b) => a.y - b.y).reverse();
    const step = ws[1].v - ws[0].v;
    ws.forEach((w, k) => assert.equal(w.v, k * step, "k x step"));
    assert.ok(Number.isInteger(step) && [1, 2, 2.5, 5].some((m) => Number.isInteger(Math.log10(step / m))), `whole-gram nice step ${step}`);
  });
  group(`${label}: time labels exact whole seconds on the 1/2/5/10/15/30/60 s steps, at most 9 intervals`, () => {
    assert.ok(r.time.length >= 2 && r.time.length <= 10, `labels ${r.time.length}`);
    for (const t of r.time) assert.equal(t.s, tl(t.v), `label of ${t.v}`);
    const step = r.time[1].v - r.time[0].v;
    assert.ok(STEPS.includes(step) || (step > 60 && step % 60 === 0), `step ${step}`);
    r.time.forEach((t, k) => assert.equal(t.v, k * step));
  });
  group(`${label}: time labels at their x, one tick 5 px up from the 0 line, none from a band`, () => {
    for (const t of r.time) assert.ok(Math.abs(t.x - (r.x.x0 + t.v * r.x.per)) < 0.01, `x of ${t.v}`);
    assert.equal(r.up.length, r.time.length);
    for (const m of r.up) {
      const t = r.time.find((q) => q.v === m.v);
      assert.ok(t, `tick ${m.v} has its label`);
      assert.ok(Math.abs(m.x1 - t.x) < 1e-9 && m.x1 === m.x2, "tick at the label's x");
      assert.equal(m.y2 - m.y1, 5);
      assert.ok(Math.abs(m.y2 - r.baseline) < 0.01, `tick stands on the 0 line (${m.y2} vs ${r.baseline})`);
    }
    assert.equal(r.low.length, 0, "no band: no lower ticks");
  });
  group(`${label}: the ticks lie above the fill and under the curves`, () => {
    assert.ok(r.order.marks >= 0);
    if (r.order.area >= 0) assert.ok(r.order.marks > r.order.area, "above the flow fill");
    for (const k of ["flow", "weight"]) if (r.order[k] >= 0) assert.ok(r.order.marks < r.order[k], `under the ${k} curve`);
  });
  group(`${label}: no unit on the axes but the "s" of the time labels`, () => {
    for (const t of r.frameTexts) assert.match(t, /^(\d+(\.\d)?|\d+s|\d+:\d\d)$/, `frame text "${t}"`);
  });
}

const pourLayouts = [["wide", { width: 1180, height: 820 }], ["phone", { width: 390, height: 844 }]];
for (const [lname, layout] of pourLayouts) {
  const M = await openMotion({ browser, scale: 1, pour: POUR, brew: REAL, expand: false, ...layout, slot: 0 });
  try {
    // stored
    await M.mount("pour-stored");
    checkPour(`pour stored @${lname}`, await readPour(M));
    // ready (Prepare brew)
    await M.ev(() => window.__mh.pourReady());
    await M.stepMs(1500);
    await M.settle();
    checkPour(`pour ready @${lname}`, await readPour(M));
    // live
    await M.ev(() => window.__mh.pourRun(0));
    await M.stepMs(8000);
    checkPour(`pour live @${lname}`, await readPour(M));
    await M.ev(() => window.__mh.pourEnd());
    await M.stepMs(4000);
    await M.settle();
    checkPour(`pour stored again @${lname}`, await readPour(M));
    group(`pour @${lname}: no page errors`, () => assert.deepEqual(M.errors, []));
  } catch (err) {
    group(`pour @${lname}: ran`, () => { throw err; });
  } finally {
    await M.close();
  }
}
// replay: the stored curves stay as a ghost under it (MOTION.GHOST = 0.2); the axes keep the stored scale; it ends with the ghost gone.
{
  const M = await openMotion({ browser, scale: 1, pour: POUR, brew: REAL, expand: false, width: 1180, height: 820, slot: 0 });
  try {
    await M.mount("pour-stored");
    const before = await readPour(M);
    await M.ev(() => window.__mh.clickReplay());
    await M.stepMs(1500);
    const r = await readPour(M);
    checkPour("pour replay @wide", r);
    group("pour replay: the axes keep the stored scale", () => {
      assert.equal(r.x.per, before.x.per);
      assert.deepEqual(r.time.map((t) => t.v), before.time.map((t) => t.v));
      assert.deepEqual(r.weight.map((t) => t.s), before.weight.map((t) => t.s));
    });
    group("pour replay: the stored curves stay as a ghost (area, flow, weight at 0.2)", () => {
      assert.equal(r.ghost.length, 1);
      assert.equal(r.ghost[0].paths, 3);
      assert.equal(Number(r.ghost[0].opacity), 0.2);
    });
    await M.ev(() => window.__mh.clickReplay());
    await M.stepMs(2500);
    await M.settle();
    const after = await readPour(M);
    group("pour replay: stopped - the ghost is gone and the view equals the stored one", () => {
      assert.equal(after.ghost.length, 0);
      assert.deepEqual(after.time.map((t) => t.s), before.time.map((t) => t.s));
      assert.deepEqual(after.weight.map((t) => t.s), before.weight.map((t) => t.s));
    });
    group("pour replay: no page errors", () => assert.deepEqual(M.errors, []));
  } catch (err) {
    group("pour replay: ran", () => { throw err; });
  } finally {
    await M.close();
  }
}
// The big tiles of the pour-over views are typed like the espresso tiles (the same classes and rules).
{
  const read = (M) => M.ev(() => {
    const c = window.__mh.card;
    const big = [...c.shadowRoot.querySelectorAll(".stats .stat.big")].map((s) => {
      const v = s.querySelector(".value");
      const u = s.querySelector(".unit");
      const cv = getComputedStyle(v);
      return { txt: s.querySelector(".value").classList.contains("txt"), label: s.querySelector(".label").textContent.trim(), vFont: cv.fontSize, vWeight: cv.fontWeight, vLine: cv.lineHeight, uFont: u ? getComputedStyle(u).fontSize : null, uWeight: u ? getComputedStyle(u).fontWeight : null };
    });
    return big;
  });
  const E = await openMotion({ browser, scale: 1, pour: POUR, brew: REAL, expand: false, width: 1180, height: 820, slot: 0 });
  const P = await openMotion({ browser, scale: 1, pour: POUR, brew: REAL, expand: false, width: 1180, height: 820, slot: 0 });
  try {
    await E.mount("ready");
    const esp = await read(E);
    await P.mount("pour-stored");
    await P.ev(() => window.__mh.pourReady());
    await P.stepMs(1500);
    await P.settle();
    const pour = await read(P);
    group("pour ready tiles: Dose is typed like the espresso Dose tile", () => {
      const ed = esp.find((t) => /dos/i.test(t.label));
      const pd = pour.find((t) => /dos/i.test(t.label));
      assert.ok(ed && pd, `tiles ${esp.map((t) => t.label)} / ${pour.map((t) => t.label)}`);
      for (const k of ["vFont", "vWeight", "vLine", "uFont", "uWeight"]) assert.equal(pd[k], ed[k], k);
    });
    group("pour ready tiles: every big tile has the same value typography", () => {
      // (The target time is text, not a figure: its own, smaller value type.)
      const figs = pour.filter((t) => !t.txt);
      assert.ok(figs.length >= 3, `figures ${figs.length}`);
      for (const t of figs) for (const k of ["vFont", "vWeight", "vLine"]) assert.equal(t[k], figs[0][k], `${t.label} ${k}`);
    });
  } catch (err) {
    group("pour tiles: ran", () => { throw err; });
  } finally {
    await E.close();
    await P.close();
  }
}

await browser.close();
if (failures.length) {
  console.log(`card chart grid: ${failures.length} of ${groups} assertion groups FAILED`);
  // Failed groups by kind (the case name, width and brew, stripped).
  const byKind = new Map();
  for (const f of failures) {
    const kind = f.slice(0, f.indexOf(": ", f.indexOf(": ") + 2) > 0 ? f.indexOf(": ", f.indexOf(": ") + 2) : undefined).replace(/^.*?(@\d+)?: /, "").replace(/^.*@\d+: /, "");
    byKind.set(kind, (byKind.get(kind) || 0) + 1);
  }
  for (const [k, n] of byKind) console.log(`  ${String(n).padStart(4)} x ${k}`);
  for (const f of failures.slice(0, 40)) console.log("  - " + f);
  if (failures.length > 40) console.log(`  ... ${failures.length - 40} more`);
  process.exit(1);
}
console.log(`card chart grid: ${groups} assertion groups OK`);
