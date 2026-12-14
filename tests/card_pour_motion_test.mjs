// Node-only test of the pour-over chart's motion (1.1.3b3): it moves as
// smoothly as the espresso chart, live and in the replay of a stored brew -
// the now line and the markers with the clock every frame (also in the
// countdown), the curve's end gliding after the newest point, the axes gliding
// when they grow, nothing back behind a shown place, no frame loop without
// movement, reduced motion at once. A fake browser moves the clock, the frames
// and the intervals. No browser.
// Run: node tests/card_pour_motion_test.mjs (also run by test_card.py).
import assert from "node:assert/strict";
import { chartBox, installFakeDom, stats } from "./svg_fake.mjs";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

class FakeHTMLElement {
  attachShadow() {
    this.shadowRoot = {};
    return this.shadowRoot;
  }
}
const registry = new Map();
globalThis.HTMLElement = FakeHTMLElement;
globalThis.customElements = { get: (n) => registry.get(n), define: (n, c) => registry.set(n, c) };
globalThis.window = globalThis;
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.navigator ??= { language: "en" };
// A fake browser: a clock the test moves, frames (requestAnimationFrame) and
// intervals that run when their time has come.
let NOW = 100000;
Object.defineProperty(globalThis.performance, "now", { value: () => NOW, configurable: true, writable: true });
const rafs = new Map();
let rafId = 0;
let frames = 0;
globalThis.requestAnimationFrame = (cb) => {
  rafs.set(++rafId, cb);
  return rafId;
};
globalThis.cancelAnimationFrame = (id) => rafs.delete(id);
const intervals = new Map();
let timers = 0;
globalThis.setInterval = (cb, ms) => {
  intervals.set(++timers, { cb, ms, due: NOW + ms });
  return timers;
};
globalThis.clearInterval = (id) => intervals.delete(id);
let reduced = false;
// (``matches`` is live, like a browser's media query list.)
globalThis.matchMedia = () => ({ get matches() { return reduced; } });
// Moves the clock by ms in steps of one 60 Hz frame: what is due runs, then
// the frames; each() looks at the picture after every step.
function advance(ms, each) {
  const end = NOW + ms;
  while (NOW < end) {
    NOW = Math.min(end, NOW + 1000 / 60);
    for (const [id, t] of [...intervals]) {
      while (intervals.get(id) === t && NOW >= t.due - 1e-6) {
        t.due += t.ms;
        t.cb();
      }
    }
    const q = [...rafs.values()];
    rafs.clear();
    frames += q.length;
    for (const f of q) f(NOW);
    if (each) each();
  }
}
console.info = () => {};
// A stored brew without pours falls back to the espresso chart, which builds
// DOM nodes: a stub is enough here (the markup is not looked at).
installFakeDom();

const here = path.dirname(fileURLToPath(import.meta.url));
const CARD = process.env.CARD_JS || path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
await import(CARD);
const Card = customElements.get("coffee-assistant-brew-card");

class FakeEl {
  constructor() {
    this.set = new Set(["hidden"]);
    this.textContent = "";
    this.innerHTML = "";
    this.title = "";
    this.disabled = false;
    this.style = {};
    this.classList = {
      add: (...c) => c.forEach((x) => this.set.add(x)),
      remove: (...c) => c.forEach((x) => this.set.delete(x)),
      toggle: (c, f) => {
        const on = f === undefined ? !this.set.has(c) : !!f;
        if (on) this.set.add(c);
        else this.set.delete(c);
        return on;
      },
      contains: (c) => this.set.has(c),
    };
  }
  setAttribute() {}
  get hidden() {
    return this.set.has("hidden");
  }
}

function makeCard({ language = "en", calls = [], fail = null, config = {}, realChart = false } = {}) {
  // One card at a time: the former one's clocks and frames are gone.
  intervals.clear();
  rafs.clear();
  const card = new Card();
  card._built = true;
  card._syncExpansion = () => {};
  card._afterRender = () => {};
  card._renderLiveStats = () => {};
  if (!realChart) {
    card._renderChart = () => {};
    card._renderLegend = () => {};
  }
  card.loads = [];
  card._load = (id) => card.loads.push(id);
  const els = {};
  card._els = new Proxy(els, { get: (t, k) => (t[k] ??= new FakeEl()) });
  card._chartBox = chartBox(new FakeEl());
  card.setConfig(config);
  card._chartH = 300;
  card._width = 600;
  card._hass = {
    language,
    callWS: async (msg) => {
      calls.push(msg);
      if (fail) throw fail;
      return { entry_id: "e", brew_id: "b1" };
    },
  };
  card._brews = [];
  return card;
}




const text = (html) => html.replace(/<[^>]*>/g, " ").replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim();
const svgOf = (card) => card._chartBox.innerHTML;

// ---- the live messages (like the integration's live_pour)
const STEPS = [
  { n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, last: false, state: "pending" },
  { n: 2, start: 30, target: 90, flow_min: 5, flow_max: 10, last: false, state: "pending" },
  { n: 3, start: 60, target: 225, flow_min: 9, flow_max: 10, last: true, state: "pending" },
];
const base = {
  type: "live_pour", entry_id: "e", recipe: "One and Done", temperature: 93, ratio: 15,
  time_window: { min: 120, max: 150 }, ref_dose: 15, weight: 0, signal: true, discarded: null,
  bean: "Test bean", grind: 14, grind_step: 1,
};
const running = (o = {}) => ({
  ...base, phase: "running", dose: 15, dose_known: true, total: 225,
  steps: STEPS.map((s, i) => ({ ...s, state: i === 0 ? "current" : "pending", actual_start: i === 0 ? 0 : null, end_weight: null, flow_mean: null })),
  elapsed: 12, water: 38, pour: 1, pours: 3, target: 45, deviation: 0, progress: 0.8, pour_start: 0, next_in: 18, flow: 7,
  flow_min: 5, flow_max: 10, brew_id: null, point: [12, 38, 7], ...o,
});
const countdown = (left) => ({
  ...base, phase: "ready", dose: 15, dose_source: "auto", total: 225, steps: STEPS, brew_id: null,
  countdown: true, countdown_total: 5, countdown_left: left,
});
const readyMsg = () => ({ ...base, phase: "ready", dose: null, total: 225, steps: STEPS, brew_id: null });
// The curve of a run: [t, g, g/s] every 0.5 s, 7 g/s.
const run = (until) => {
  const pts = [];
  for (let t = 0; t <= until + 1e-9; t += 0.5) pts.push([t, Math.round(t * 7 * 10) / 10, 7]);
  return pts;
};
const arm = (card) => card._onLive({ type: "live_ready", ready: true });
// A card in the running view at t seconds, the curve as a snapshot.
function liveAt(t, o = {}) {
  const card = makeCard({ realChart: true });
  arm(card);
  const pts = run(t);
  card._onLive(running({ elapsed: t, water: pts[pts.length - 1][1], point: pts[pts.length - 1], profile: pts, ...o }));
  return card;
}

// ---- reading the picture
const nums = (svg, re) => [...svg.matchAll(re)].map((m) => Number(m[1]));
// The time axis from its labels (the shared frame, 1.4.0b1: "0s", "30s" ...): x of 0 s and pixels per second.
function timeScale(svg) {
  const ticks = [...svg.matchAll(/<text\b[^>]*?\bx="(-?[\d.]+)"[^>]*data-role="time-tick" data-v="(-?[\d.]+)"/g)].map((m) => ({ x: Number(m[1]), v: Number(m[2]) }));
  const t0 = ticks.find((t) => t.v === 0);
  const t1 = ticks.find((t) => t.v > 0);
  return { x0: t0.x, per: (t1.x - t0.x) / t1.v };
}
// Seconds per pixel from the time ticks.
function secOf(svg) {
  const { x0, per } = timeScale(svg);
  return (px) => (px - x0) / per;
}
// The now line's place in seconds (the axis may be negative: the countdown).
function lineT(card) {
  const svg = svgOf(card);
  const { x0, per } = timeScale(svg);
  return (Number(/data-role="now" x1="([\d.]+)"/.exec(svg)[1]) - x0) / per;
}
// The markers' place (the curve's drawn end) in seconds.
function markT(card) {
  const svg = svgOf(card);
  const { x0, per } = timeScale(svg);
  return (Number(/<circle cx="([\d.]+)"/.exec(svg)[1]) - x0) / per;
}
const rightTicks = (svg) => [...svg.matchAll(/<text\b[^>]*data-role="weight-tick"[^>]*>(\d+)<\/text>/g)].map((m) => Number(m[1]));
const distinct = (a) => new Set(a.map((v) => v.toFixed(2))).size;
// (The markup has 0.1 px: half of it, plus a little, is the most a place can be off; the tolerance of 0.01 s was that at 3 px per second.)
const PX = 0.06;
const near = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, `${msg}: ${a} vs ${b}`);
// The line's place in pixels (x1 of the now line).
const lineX = (card) => Number(/data-role="now" x1="(-?[\d.]+)"/.exec(svgOf(card))[1]);
// The figure beside the line (g) and the one of the "Poured" card.
const labelG = (card) => Number(/data-role="now-weight"[^>]*>(\d+) g</.exec(svgOf(card))[1]);
const pouredG = (card) => Number(/class="value">(\d+)<span/.exec(card._els.stats.innerHTML)[1]);
const stills = (v) => v.filter((x, i) => i && Math.abs(x - v[i - 1]) < 1e-9).length;
// Frames after which the value has not moved by `min` within `n` frames (a standstill of n frames, seen at the pixel's rounding too).
const stalls = (v, n, min) => v.filter((x, i) => i >= n && x - v[i - n] < min).length;
// The newest curve point at t as the backend keeps it: one per step (0.5 s), 7 g/s.
const gridRun = (until, step = 0.5) => {
  const pts = [];
  for (let t = 0; t <= until + 1e-9; t += step) pts.push([Math.round(t * 1000) / 1000, Math.round(t * 7 * 10) / 10, 7]);
  return pts;
};
// Live feed from t0 to t1 (seconds of the brew, the clock of the fake browser runs along): a message every
// `every` s carrying the newest point of a curve with a point every `step` s; silent = [from, to] sends none.
// each() looks at the picture after every 60 Hz step.
function feedLive(card, t0, t1, { every = 0.25, step = 0.5, each, silent = null, first = true } = {}) {
  const grid = (t) => gridRun(t, step);
  const msg = (t, snap) => {
    const g = grid(t);
    const pt = g[g.length - 1];
    return running({ elapsed: t, water: pt[1], flow: pt[2], point: pt, ...(snap ? { profile: g } : {}) });
  };
  const start = NOW;
  if (first) card._onLive(msg(t0, true));
  // (After a snapshot the next message is the following one; a continued feed starts with the one that is due.)
  let next = Math.round((first ? Math.floor(t0 / every + 1e-9) + 1 : Math.ceil(t0 / every - 1e-9)) * every * 1000) / 1000;
  for (let t = t0; t < t1; t = t0 + (NOW - start) / 1000) {
    while (next <= t + 1e-9) {
      if (!silent || next < silent[0] || next >= silent[1]) card._onLive(msg(next, false));
      next = Math.round((next + every) * 1000) / 1000;
    }
    advance(1000 / 60, each);
  }
}

let scenarios = 0;
// MOTION_REPORT=1 lists every scenario as green or red instead of stopping at the first failure.
const report = !!process.env.MOTION_REPORT;
let red = 0;
function scenario(name, fn) {
  try {
    fn();
  } catch (e) {
    if (!report) throw e;
    red++;
    console.log(`RED   ${name}: ${String(e.message).split("\n")[0].slice(0, 110)}`);
    return;
  }
  if (report) console.log(`green ${name}`);
}

// 1. Live, running: the now line runs with the clock, not once a second. At
//    x.5 s it stands at x.5 (between the messages, none arrives), and within
//    one second it takes many places.
scenario('1 Live, running: the now line runs with the clock, not once a second. At', () => {
  const card = liveAt(12);
  advance(500);
  near(lineT(card), 12.5, 0.1, "at 12.5 s the line stands at 12.5");
  const seen = [];
  advance(1000, () => seen.push(lineT(card)));
  // (The line's x is written to 0.1 px: a second at p px per second has at most 10 p places; 90 % of them, 30 at the old 165 s axis.)
  const most = Math.floor(9 * timeScale(svgOf(card)).per);
  assert.ok(distinct(seen) >= most, `many places within a second: ${distinct(seen)} of ${most}`);
  assert.deepEqual(seen, [...seen].sort((a, b) => a - b), "the line only goes forwards");
  near(seen[seen.length - 1], 13.5, 0.1, "13.5 s after 1.5 s");
  scenarios++;
});

// 2. Live, countdown: the line runs with the seconds left, every frame.
scenario('2 Live, countdown: the line runs with the seconds left, every frame.', () => {
  const card = makeCard({ realChart: true });
  arm(card);
  card._onLive(countdown(3.2));
  advance(400);
  near(lineT(card), -2.8 + 0, 0.15, "400 ms into the countdown");
  const seen = [];
  advance(500, () => seen.push(lineT(card)));
  assert.ok(distinct(seen) >= 12, `many places: ${distinct(seen)}`);
  assert.deepEqual(seen, [...seen].sort((a, b) => a - b));
  scenarios++;
});

// 3. Live: the curve's end follows the clock a little behind the newest point
//    (the lag covers the spacing of the points), and a new point does not make
//    it jump: it glides on at its pace.
scenario("3 Live: the curve's end follows the clock a little behind the newest", () => {
  const card = makeCard({ realChart: true });
  arm(card);
  const marks = [];
  const lines = [];
  // (From the first frame after the snapshot: the lag is learned on the way, without a jump or a stop.)
  feedLive(card, 20, 27, { each: () => (marks.push(markT(card)), lines.push(lineT(card))) });
  assert.equal(stalls(marks, 6, 0.05), 0, "no stop from the first frame on");
  const lag = lines.map((l, i) => l - marks[i]);
  assert.ok(Math.min(...lag) >= -1e-6 && Math.max(...lag) <= 1.0, `behind the clock by up to a second: ${Math.min(...lag)}..${Math.max(...lag)}`);
  assert.deepEqual(marks, [...marks].sort((a, b) => a - b), "never back");
  const steps = marks.map((m, i) => (i ? m - marks[i - 1] : 0));
  assert.ok(Math.max(...steps) < 0.05, `no jump when a point arrives: ${Math.max(...steps)} s in a frame`);
  scenarios++;
});

// 3b. The end of a live curve never stands while the run goes on: a point every
//     0.5 s with a message every 0.25 s, and the slower 0.6 s / 0.3 s - the
//     lag follows what is seen. Without messages it stays at the newest point
//     (nothing is guessed ahead), then goes on when they come again.
scenario("3b Live: no standstill of the curve's end; no signal: it waits at the newest point", () => {
  for (const [step, every] of [[0.5, 0.25], [0.6, 0.3], [0.5, 0.5]]) {
    const card = makeCard({ realChart: true });
    arm(card);
    feedLive(card, 10, 13, { step, every });
    const marks = [];
    const ends = [];
    feedLive(card, 13, 19, { first: false, step, every, each: () => (marks.push(markT(card)), ends.push(card._pourRev.drawT)) });
    assert.equal(stills(ends), 0, `step ${step}: frames without movement: ${stills(ends)} of ${ends.length}`);
    assert.equal(stalls(marks, 6, 0.05), 0, `step ${step}: the drawn end moves 0.05 s within 100 ms, always`);
    assert.deepEqual(marks, [...marks].sort((a, b) => a - b), "never back");
    near(marks[marks.length - 1], 19 - 0.4, 0.5, `step ${step}: close behind the clock`);
  }
  const card = makeCard({ realChart: true });
  arm(card);
  feedLive(card, 10, 14);
  const newest = card._pourPts[card._pourPts.length - 1][0];
  const quiet = [];
  const quietT = [];
  advance(4000, () => (quiet.push(markT(card)), quietT.push(card._pourRev.drawT)));
  assert.ok(Math.max(...quietT) <= newest + 1e-9, `no extrapolation: ${Math.max(...quietT)} vs ${newest}`);
  assert.equal(quiet[quiet.length - 1], quiet[quiet.length - 2], "it waits");
  const after = [];
  const afterT = [];
  let behind = 0;
  feedLive(card, 18, 22, { first: false, each: () => (after.push(markT(card)), afterT.push(card._pourRev.drawT), (behind = lineT(card) - markT(card))) });
  assert.deepEqual([...quietT, ...afterT], [...quietT, ...afterT].sort((a, b) => a - b), "never back, also when the lag has to grow");
  assert.ok(after[0] >= quiet[quiet.length - 1] - 1e-6, "never back after the signal came again");
  assert.ok(after[after.length - 1] > newest + 2, "and it goes on");
  assert.ok(behind < 1.0, `back at its lag after the pause: ${behind} s behind`);
  assert.ok(card._pourLag(card._pourRev) < 0.7, `the pause did not set the lag: ${card._pourLag(card._pourRev)} s`);
  // A late message (a second and more between two points) makes the lag grow; the end never goes back.
  const slow = makeCard({ realChart: true });
  arm(slow);
  const ends = [];
  const lags = [];
  feedLive(slow, 10, 14, { each: () => ends.push(slow._pourRev.drawT) });
  feedLive(slow, 14, 20, { first: false, silent: [14.6, 15.4], each: () => (ends.push(slow._pourRev.drawT), lags.push(slow._pourLag(slow._pourRev))) });
  assert.deepEqual(ends, [...ends].sort((a, b) => a - b), "never back when the lag grows");
  assert.ok(Math.max(...lags) > 0.9, `(the lag grew: ${Math.max(...lags)} s)`);
  scenarios++;
});

// 3c. The curve's end does not stand and never goes back when the stream is the
//     backend's: elapsed rounded to 0.1 s, the 0.25 s tick at any phase against
//     the run's start, arrivals late by 60 or 150 ms (the clock the end follows
//     never steps back on a late arrival). 150 ms is reported (the lag has seen
//     nothing wider yet): the count must stay small.
scenario("3c Live: no standstill with rounded times, any tick phase and late arrivals", () => {
  // (Seeded random: the same stream on every run.)
  for (const [ph, net, maxStops, step] of [[0.13, 0, 0, 0.5], [0.07, 60, 0, 0.5], [0.19, 150, 2, 0.5], [0.13, 0, 0, 0.25], [0.07, 60, 0, 0.25], [0.19, 150, 2, 0.25]]) {
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    const card = makeCard({ realChart: true });
    arm(card);
    const t0 = 10;
    const grid = gridRun(t0, step);
    card._onLive(running({ elapsed: t0, water: grid[grid.length - 1][1], flow: 7, point: grid[grid.length - 1], profile: grid }));
    // The ticks (brew time) with their arrival; the message carries the tick's time.
    const due = [];
    for (let k = 1; k < 40; k++) due.push({ at: t0 + ph + k * 0.25 + (net ? Math.round(rnd() * net) / 1000 : 0), e: t0 + ph + k * 0.25 });
    const start = NOW;
    const ends = [];
    const lags = [];
    let ahead = 0;
    while (due.length && due[0].at < 19) {
      const t = t0 + (NOW - start) / 1000;
      while (due.length && due[0].at <= t + 1e-9) {
        const { e } = due.shift();
        const g = gridRun(e, step);
        const pt = g[g.length - 1];
        card._onLive(running({ elapsed: Math.round(e * 10) / 10, water: pt[1], flow: 7, point: pt }));
      }
      advance(1000 / 60, () => {
        const d = card._pourRev.drawT;
        const newest = card._pourPts[card._pourPts.length - 1][0];
        ends.push(d);
        lags.push(newest - d);
        if (d > newest + 1e-9) ahead++;
      });
    }
    let run = 0;
    let n = 0;
    for (let i = 1; i < ends.length; i++) {
      if (ends[i] === ends[i - 1]) run++;
      else {
        if (run >= 4) n++;
        run = 0;
      }
    }
    if (process.env.COUNT || net === 150) console.log(`pour live step ${step} phase ${ph} jitter ${net} ms: ${n} stops, max lag ${Math.max(...lags).toFixed(2)}`);
    assert.ok(n <= maxStops, `step ${step}, phase ${ph}, ${net} ms: the end stood still (4 frames or more) ${n}x`);
    assert.deepEqual(ends, [...ends].sort((a, b) => a - b), `step ${step}, phase ${ph}, ${net} ms: never back`);
    assert.equal(ahead, 0, "never past the newest point");
    assert.ok(Math.max(...lags) <= 1.5 + 1e-6, `step ${step}, phase ${ph}, ${net} ms: at most the limit behind: ${Math.max(...lags)} s`);
  }
  scenarios++;
});

// 4. Live: an axis that has to grow (the weight reaches past the axis) gets its
//    new range on the shared rules; ticks and plot follow. (This DOM has no Web
//    Animations: the glide to the new range is the card's shared one,
//    _glideGeometry, tested in the browser tests card_motion_test.mjs and
//    card_chart_grid_test.mjs; here the range is there at once.)
scenario('4 Live: an axis that has to grow gets its new range (the weight reaches past the', () => {
  const card = liveAt(30);
  advance(100);
  assert.deepEqual(rightTicks(svgOf(card)), [0, 50, 100, 150, 200, 250], "weight axis to 250 g (5 intervals on the pace grid: the least headroom)");
  card._onLive(running({ elapsed: 31, water: 430, flow: 9, point: [31, 430, 9], pour: 2, target: 90 }));
  card._renderPourView(true);
  advance(1500);
  assert.deepEqual(rightTicks(svgOf(card)), [0, 100, 200, 300, 400, 500], "the axis of the new range (5 intervals: 430 g of weight, the least headroom)");
  assert.ok(!/clip-path/.test(svgOf(card)), "settled: no clip");
  scenarios++;
});

// 4b. A range that shrinks (a new run) shows at once, not gliding down.
scenario('4b A range that shrinks (a new run) shows at once, not gliding down.', () => {
  const card = liveAt(30);
  card._onLive(running({ elapsed: 31, water: 430, flow: 9, point: [31, 430, 9], pour: 2, target: 90 }));
  advance(2000);
  card._onLive(readyMsg());
  assert.deepEqual(rightTicks(svgOf(card)), [0, 50, 100, 150, 200, 250], "ready view: its own range at once");
  scenarios++;
});

// 4c. A range that shrinks in a live run (a snapshot with less than before) shows at once.
scenario('4c A range that shrinks in a live run shows at once, not held at the old size', () => {
  const card = liveAt(30);
  card._onLive(running({ elapsed: 31, water: 430, flow: 9, point: [31, 430, 9], pour: 2, target: 90 }));
  advance(2000);
  assert.deepEqual(rightTicks(svgOf(card)), [0, 100, 200, 300, 400, 500], "(settled at the large range)");
  card._onLive(running({ elapsed: 31, water: 38, flow: 7, point: [31, 38, 7], profile: run(5), pour: 2, target: 90 }));
  assert.deepEqual(rightTicks(svgOf(card)), [0, 50, 100, 150, 200, 250], "the smaller range at once");
  scenarios++;
});

// 5. The line never goes back behind a place it has shown: a message whose
//    clock is behind the local clock waits.
scenario('5 The line never goes back behind a place it has shown: a message whose', () => {
  const card = liveAt(12);
  advance(800);
  const shown = lineT(card);
  near(shown, 12.8, 0.1, "the local clock");
  const pts = run(12.5);
  card._onLive(running({ elapsed: 12.5, water: pts[pts.length - 1][1], point: pts[pts.length - 1] }));
  card._renderChart();
  assert.ok(lineT(card) >= shown - 1e-6, `not back: ${lineT(card)} vs ${shown}`);
  // A new run starts anew (the line may stand at its beginning again).
  card._onLive(readyMsg());
  card._onLive(running({ elapsed: 1, water: 7, point: [1, 7, 7], profile: run(1) }));
  card._renderChart();
  near(lineT(card), 1, 0.2, "a new run");
  scenarios++;
});

// 6. No frame loop without movement: the ready view without a countdown, a
//    stored brew and the run's end ask for no frames.
scenario('6 No frame loop without movement: the ready view without a countdown, a', () => {
  const card = makeCard({ realChart: true });
  arm(card);
  card._onLive(readyMsg());
  const f0 = frames;
  advance(1000);
  assert.equal(frames, f0, "ready: no frames");
  assert.equal(rafs.size, 0);
  // A run: frames while the clock runs ...
  card._onLive(running({ elapsed: 5, point: [5, 35, 7], profile: run(5) }));
  const f1 = frames;
  advance(1000);
  assert.ok(frames - f1 >= 55, `a run: a frame per 60 Hz step: ${frames - f1}`);
  // ... and none after its end (the state is back to the history).
  card._onLive({ ...base, phase: "done", dose: 15, dose_known: true, total: 225, brew_id: null });
  card._onLive(readyMsg());
  advance(100);
  const f2 = frames;
  advance(1000);
  assert.equal(frames, f2, "after the run: the loop has stopped");
  // The stored brew: no frames.
  const st = makeCard({ realChart: true });
  st._brews = [{ id: "p1", method: "pourover", duration: 100, pours: [{ n: 1, start: 0, target: 45 }], time_window: { min: 90, max: 120 } }];
  st._cache.set("p1", { id: "p1", profile: run(60) });
  st._index = 0;
  st._renderChart();
  const f3 = frames;
  advance(1000);
  assert.equal(frames, f3, "stored brew: no frames");
  assert.match(svgOf(st), /data-role="end-mark"/, "(its chart stands)");
  scenarios++;
});

// 7. Reduced motion: no frames; the curve's end and the axes are at once
//    where a message put them; the line moves as it did, once a second.
scenario("7 Reduced motion: no frames; the curve's end and the axes are at once", () => {
  reduced = true;
  try {
    const card = liveAt(20);
    const f0 = frames;
    advance(500);
    assert.equal(frames, f0, "no frames");
    const pts = run(21.5);
    card._onLive(running({ elapsed: 21.5, water: pts[pts.length - 1][1], point: pts[pts.length - 1] }));
    near(markT(card), 21.5, PX / timeScale(svgOf(card)).per, "the end is at the newest point at once");
    card._onLive(running({ elapsed: 22, water: 430, flow: 9, point: [22, 430, 9], pour: 2, target: 90 }));
    assert.deepEqual(rightTicks(svgOf(card)), [0, 100, 200, 300, 400, 500], "the axis at once");
    assert.ok(!/clip-path/.test(svgOf(card)), "no clip");
    const seen = [];
    advance(3000, () => seen.push(lineT(card)));
    assert.ok(distinct(seen) <= 5, `once a second: ${distinct(seen)}`);
    assert.equal(frames, f0, "still no frames");
  } finally {
    reduced = false;
  }
  scenarios++;
});

// ---- the replay of a stored pour-over brew
const brewOf = (steps) => ({
  id: "p1", start: "2026-11-29T08:00:00+00:00", duration: 100, dose: 15, dose_source: "auto", yield: 225, ratio: 15,
  bean: "Test bean", grind: 14, grind_step: 1, recipe: "One and Done", profile_name: "One and Done", method: "pourover", temperature: 93,
  time_window: { min: 90, max: 120 }, throttle: null, target: null, target_source: null, pours: steps,
});
const THREE = [
  { n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, actual_start: 0 },
  { n: 2, start: 30, target: 90, flow_min: 5, flow_max: 10, actual_start: 34 },
  { n: 3, start: 60, target: 225, flow_min: 9, flow_max: 10, actual_start: 61 },
];
function replayCard(pts) {
  const card = makeCard({ realChart: true });
  const brew = brewOf(THREE);
  card._brews = [brew];
  card._cache.set(brew.id, { ...brew, profile: pts });
  card._index = 0;
  card._renderContent();
  card._toggleReplay();
  assert.ok(card._preplay, "the replay runs");
  return card;
}
const fullCurve = () => {
  const pts = [];
  let w = 0;
  for (let t = 0; t <= 100 + 1e-9; t += 0.5) {
    const f = t < 6.5 ? 7 : t >= 34 && t < 40 ? 7.5 : t >= 61 && t < 75 ? 9.5 : 0;
    if (t > 0) w += f * 0.5;
    pts.push([t, Math.round(w * 10) / 10, f]);
  }
  return pts;
};

// 8. Replay: the line runs with the clock, the end of the curve glides between
//    the played points (a point every 0.5 s arrives in batches of 250 ms), and
//    it ends once the whole curve is drawn.
scenario('8 Replay: the line runs with the clock, the end of the curve glides between', () => {
  const card = replayCard(fullCurve());
  advance(10250);
  const t0 = lineT(card);
  near(t0, 10.25, 0.15, "the line at the replay's clock");
  const line = [];
  const mark = [];
  advance(1000, () => {
    line.push(lineT(card));
    mark.push(markT(card));
  });
  assert.ok(distinct(line) >= 30, `the line: many places within a second: ${distinct(line)}`);
  assert.ok(distinct(mark) >= 10, `the end of the curve glides: ${distinct(mark)}`);
  assert.deepEqual(mark, [...mark].sort((a, b) => a - b), "never back");
  // To the end: the whole curve is drawn before the replay ends.
  let lastMark = 0;
  let guard = 0;
  while (card._preplay && guard++ < 100000) advance(1000 / 60, () => (card._preplay ? (lastMark = markT(card)) : 0));
  assert.equal(card._preplay, null, "the replay has ended");
  assert.ok(lastMark >= 99.4, `the curve was drawn to its end: ${lastMark}`);
  scenarios++;
});

// 9. Replay: stop ends the frames; reduced motion plays without frames and the
//    chart follows the batches at once.
scenario('9 Replay: stop ends the frames; reduced motion plays without frames and the', () => {
  const card = replayCard(fullCurve());
  advance(3000);
  card._toggleReplay();
  advance(100);
  const f0 = frames;
  advance(1000);
  assert.equal(frames, f0, "stopped: no frames");
  reduced = true;
  try {
    const r = replayCard(fullCurve());
    const f1 = frames;
    advance(5200);
    assert.equal(frames, f1, "reduced motion: no frames");
    // The chart is drawn at every batch of the replay, its end at the clock then.
    near(markT(r), 5.0, 0.2, "at the replay's clock");
    const at5 = markT(r);
    advance(1000);
    assert.ok(markT(r) > at5 + 0.7, `drawn again at the next batches: ${at5} -> ${markT(r)}`);
    assert.equal(frames, f1, "still no frames");
  } finally {
    reduced = false;
  }
  scenarios++;
});


// 4d. What a run leaves behind is cleared where a new view starts: the floor of the line
//     (the replay starts at its beginning, the ready view starts afresh).
scenario("4d The floor of the line is cleared by a replay and by the ready view", () => {
  const rc = replayCard(fullCurve());
  rc._endPourReplay();
  rc._pourNowMax = 50;
  rc._toggleReplay();
  rc._renderChart();
  assert.ok(lineT(rc) < 2, `a replay starts without the floor of an earlier run, its line at its beginning: ${lineT(rc)}`);
  const card = makeCard({ realChart: true });
  arm(card);
  card._onLive(readyMsg());
  card._pourNowMax = 50;
  card._pourChartSpec();
  assert.equal(card._pourNowMax, null, "the ready view clears it");
  scenarios++;
});

// 10. Replay: no standstill of the curve's end. The stored points come 0.3-0.6 s
//     apart (the replay plays them in batches of 250 ms); the drawn end still
//     stands at the replay's clock, between the points, every frame.
const uneven = () => {
  const gaps = [0.3, 0.6, 0.45, 0.35, 0.55, 0.4];
  const pts = [];
  let t = 0;
  let w = 0;
  for (let i = 0; t <= 100; i++) {
    const f = t < 6.5 ? 7 : t >= 34 && t < 40 ? 7.5 : t >= 61 && t < 75 ? 9.5 : 0;
    pts.push([Math.round(t * 100) / 100, Math.round(w * 10) / 10, f]);
    const g = gaps[i % gaps.length];
    w += f * g;
    t += g;
  }
  return pts;
};
scenario("10 Replay: the curve's end stands at the clock every frame (points 0.3-0.6 s apart)", () => {
  const card = replayCard(uneven());
  advance(10250);
  const marks = [];
  const ends = [];
  const gap = [];
  advance(5000, () => {
    const clock = (NOW - card._preplay.startedAt) / 1000;
    marks.push(markT(card));
    ends.push(card._preplay._pourRev.drawT);
    gap.push(Math.abs(card._preplay._pourRev.drawT - clock));
  });
  assert.equal(stills(ends), 0, `frames without movement: ${stills(ends)} of ${ends.length}`);
  assert.equal(stalls(marks, 6, 0.05), 0, "the drawn end moves 0.05 s within 100 ms, always");
  assert.ok(Math.max(...gap) < 0.03, `no lag behind the replay clock: ${Math.max(...gap)} s`);
  assert.deepEqual(marks, [...marks].sort((a, b) => a - b), "never back");
  scenarios++;
});

// 11. The figure beside the line (g) is the one of the "Poured" card, live and in
//     the replay: every frame; in the replay both are the curve at the clock,
//     interpolated. The pace beside the line is that of the curve's end (the marker).
scenario('11 The label beside the line shows what the "Poured" card shows', () => {
  const card = makeCard({ realChart: true });
  arm(card);
  feedLive(card, 20, 22);
  const diffs = [];
  const shown = [];
  feedLive(card, 22, 28, { first: false, each: () => (diffs.push(Math.abs(labelG(card) - pouredG(card))), shown.push(labelG(card))) });
  assert.equal(Math.max(...diffs), 0, `live: label = card in every frame (up to ${Math.max(...diffs)} g apart)`);
  // The pace beside the line is the curve's value at its end (where its marker stands), not the state's flow.
  const endFlow = (c) => {
    const v = c._visiblePts(c._pourPts, c._pourRev.drawT);
    return v[v.length - 1][2];
  };
  const flowLabel = (c) => Number(/data-role="now-flow"[^>]*>(\d+)[.,](\d) g\/s</.exec(svgOf(c)).slice(1, 3).join("."));
  card._onLive(running({ elapsed: 28, water: 196, flow: 5, point: [28, 196, 7] }));
  assert.ok(Math.abs(endFlow(card) - 5) > 0.5, "(the end's pace differs from the state's)");
  assert.ok(Math.abs(flowLabel(card) - endFlow(card)) < 0.06, `the pace of the curve's end ${endFlow(card)}, not the state's 5.0: ${flowLabel(card)}`);
  assert.ok(distinct(shown) >= 8, "(and it moves on)");
  const rep = replayCard(uneven());
  advance(34250);
  const d2 = [];
  const s2 = [];
  const curveAt = (t) => {
    const p = rep._preplay.src;
    const k = p.findIndex((q) => q[0] > t) - 1;
    return p[k][1] + ((p[k + 1][1] - p[k][1]) * (t - p[k][0])) / (p[k + 1][0] - p[k][0]);
  };
  const off = [];
  advance(5000, () => {
    d2.push(Math.abs(labelG(rep) - pouredG(rep)));
    s2.push(labelG(rep));
    off.push(Math.abs(pouredG(rep) - curveAt((NOW - rep._preplay.startedAt) / 1000)));
  });
  assert.equal(Math.max(...d2), 0, `replay: label = card in every frame (up to ${Math.max(...d2)} g apart)`);
  assert.ok(distinct(s2) >= 8, "(and it moves on)");
  assert.ok(Math.max(...off) <= 1.2, `replay: both are the curve at the clock (up to ${Math.max(...off)} g off)`);
  scenarios++;
});

// 12. Countdown -> run: the time axis loses its negative start. (The origin glides to 0 s on the card's shared
//     glide, _glideGeometry; this DOM has no Web Animations, so it is at 0 s at once here. The glide itself - no jump
//     of the line, of the labels or of the scale - is measured in card_motion_test.mjs and card_chart_grid_test.mjs.)
scenario("12 The countdown's end: the axis starts at 0 s, no clip left behind", () => {
  const card = makeCard({ realChart: true });
  arm(card);
  card._onLive(countdown(1));
  advance(980);
  const zero = (c) => timeScale(svgOf(c)).x0;
  assert.ok(zero(card) > 50, `in the countdown the axis starts before 0 s: ${zero(card)}`);
  card._onLive(running({ elapsed: 0, water: 0, flow: 0, point: [0, 0, 0], profile: [[0, 0, 0]], pour: 1, target: 45 }));
  advance(1500);
  near(zero(card), 44, 0.1, "settled: the axis starts at 0 s");
  assert.ok(!/clip-path/.test(svgOf(card)), "settled: no clip");
  scenarios++;
});

// 13. Reduced motion switched on in the middle of a live run: the curve's end
//     goes to the newest point at once and follows it on.
scenario("13 Reduced motion in a live run: the end jumps to the newest point and follows", () => {
  const card = makeCard({ realChart: true });
  arm(card);
  feedLive(card, 10, 13);
  assert.ok(lineT(card) - markT(card) > 0.4, "(it runs behind the clock)");
  rafs.clear();
  reduced = true;
  try {
    // (No frame is pending: the drawing itself puts the end at the newest point.)
    card._renderChart();
    near(markT(card), card._pourPts[card._pourPts.length - 1][0], PX / timeScale(svgOf(card)).per, "at the newest point at the next drawing");
    advance(1100);
    const marks = [];
    feedLive(card, 13, 17, { first: false, each: () => marks.push(markT(card)) });
    const newest = card._pourPts[card._pourPts.length - 1][0];
    near(markT(card), newest, PX / timeScale(svgOf(card)).per, "it follows the newest point");
    assert.ok(distinct(marks) >= 6, `and goes on: ${distinct(marks)} places`);
  } finally {
    reduced = false;
  }
  scenarios++;
});

// 14. The chart is one SVG that stays: a picture that did not change writes
//     nothing into the DOM, and a frame that moved only the curve's end and the
//     marker writes only attributes (no markup, no new elements).
scenario("14 The chart writes only what changed", () => {
  const card = liveAt(12);
  card._renderChart();
  const svg = card._chartBox.children[0];
  assert.ok(svg, "the chart is in the box");
  const n = stats.writes;
  card._renderChart();
  card._renderChart();
  assert.equal(stats.writes, n, "the same picture writes nothing again");
  advance(500);
  assert.ok(stats.writes > n, "a picture that moved is written");
  assert.equal(card._chartBox.children[0], svg, "the SVG itself stays");
  // (Frames that move nothing - the clock does not change a drawn 0.1 px - leave the DOM alone.)
  let moved = 0;
  let drawn = 0;
  const frame = card._pourFrame.bind(card);
  card._pourFrame = () => {
    const w = stats.writes;
    frame();
    drawn++;
    if (stats.writes !== w) moved++;
  };
  advance(1000);
  assert.ok(drawn > 0 && moved < drawn * 0.8, `frames that moved nothing leave the DOM alone: ${moved} of ${drawn} frames wrote`);
  assert.equal(card._chartBox.children[0], svg, "still the same SVG after the frames");
  const box2 = chartBox(new FakeEl());
  card._chartBox = box2;
  card._renderChart();
  assert.equal(box2.children.length, 1, "another box gets the picture");
  scenarios++;
});

// 15. The replay ends only when its curve is drawn to the end (the clock is past
//     the end and all points are played, but no frame has drawn the end yet).
scenario("15 Replay: it ends when the curve is drawn, not before", () => {
  const card = replayCard(fullCurve());
  advance(1000);
  card._preplay.startedAt = NOW - 101000;
  card._pourReplayTick();
  assert.ok(card._preplay, "the end of the curve is not drawn yet: it plays on");
  advance(600);
  assert.equal(card._preplay, null, "drawn: it has ended");
  scenarios++;
});

// 16. Reduced motion: the replay draws its chart at every batch, the live run at
//     the seconds of its clock.
scenario("16 Reduced motion: the chart is drawn at the batches (replay) and at the seconds (live)", () => {
  reduced = true;
  try {
    const live = liveAt(12);
    const l0 = lineT(live);
    advance(2100);
    assert.ok(lineT(live) >= l0 + 1.9, `live: the line goes on with the seconds: ${l0} -> ${lineT(live)}`);
    const r = replayCard(fullCurve());
    const marks = [];
    advance(1000, () => marks.push(markT(r)));
    assert.ok(distinct(marks) >= 5, `replay: drawn at the batches (4 a second), not only at the seconds: ${distinct(marks)} places`);
  } finally {
    reduced = false;
  }
  scenarios++;
});

// 17. Leaving the page takes the pending frame back.
scenario("17 Disconnect: the pending frame is cancelled", () => {
  const card = liveAt(12);
  advance(100);
  assert.ok(rafs.size > 0 && card._pourRaf, "a frame is asked for");
  card.disconnectedCallback();
  assert.equal(rafs.size, 0, "no frame left");
  assert.equal(card._pourRaf, 0);
  scenarios++;
});

// 18. The lag of the live curve's end is capped like the espresso line's
//     (REVEAL_MAX_LAG): the slowest news seen (1.45 s) plus the margin would be 1.55 s.
scenario("18 The lag behind the newest point never exceeds 1.5 s", () => {
  const card = makeCard({ realChart: true });
  assert.equal(card._pourLag({ stale: [0.4, 1.45, 0.5] }), 1.5, "capped");
  near(card._pourLag({ stale: [0.4, 0.8] }), 0.9, 1e-9, "below the cap: the slowest news plus the margin");
  scenarios++;
});

// 19. A replay starts with the time axis at 0 s (the stored brew's scales: no leftover from a live run).
scenario("19 Replay start: the time axis starts at 0 s", () => {
  const zero = (c) => timeScale(svgOf(c)).x0;
  const rc = replayCard(fullCurve());
  rc._endPourReplay();
  rc._geo = { mode: "pour:live", width: 600, target: { tMin: -5, tMax: 100, fMax: 10, wMax: 400, band: 0, padRight: 48, chartH: 300, ratio: 1, wRatio: 1 }, shown: { tMin: -4, tMax: 100, fMax: 10, wMax: 400, band: 0, padRight: 48, chartH: 300, ratio: 1, wRatio: 1 }, pad: { left: 44, right: 48, top: 34, bottom: 26 } };
  rc._toggleReplay();
  rc._renderChart();
  near(zero(rc), 44, 0.1, "the axis starts at 0 s at once");
  scenarios++;
});

// 20. The time axis's origin is the countdown's negative start, then 0 s: it never lies beyond 0 s.
scenario("20 The axis origin is 0 s once the run is on", () => {
  const zero = (c) => timeScale(svgOf(c)).x0;
  const card = makeCard({ realChart: true });
  arm(card);
  card._onLive(running({ elapsed: 0, water: 0, flow: 0, point: [0, 0, 0], profile: [[0, 0, 0]], pour: 1, target: 45 }));
  advance(1000);
  near(zero(card), 44, 0.1, "settled at 0 s");
  card._renderChart();
  near(zero(card), 44, 0.1, "and it stays there");
  assert.equal(card._geo.shown.tMin, 0, "the drawn origin is 0 s");
  scenarios++;
});

console.log(report ? `card pour motion: ${scenarios} green, ${red} red` : `card pour motion: ${scenarios} scenarios OK`);
