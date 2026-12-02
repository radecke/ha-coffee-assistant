// Node-only test of the pour-over chart's motion (1.1.3b2): it moves as
// smoothly as the espresso chart, live and in the replay of a stored brew -
// the now line and the markers with the clock every frame (also in the
// countdown), the curve's end gliding after the newest point, the axes gliding
// when they grow, nothing back behind a shown place, no frame loop without
// movement, reduced motion at once. A fake browser moves the clock, the frames
// and the intervals. No browser.
// Run: node tests/card_pour_motion_test.mjs (also run by test_card.py).
import assert from "node:assert/strict";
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
globalThis.matchMedia = () => ({ matches: reduced });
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
globalThis.document = { createElementNS: () => ({ setAttribute() {}, appendChild() {}, textContent: "" }) };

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
  card._chartBox = new FakeEl();
  card._chartBox.appendChild = () => {};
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
// Seconds per pixel from the time ticks 0:00 and 0:30.
function secOf(svg) {
  const x = (label) => Number(new RegExp(`<text x="([\\d.]+)"[^>]*>${label}</text>`).exec(svg)[1]);
  const x0 = x("0:00");
  const per = (x("0:30") - x0) / 30;
  return (px) => (px - x0) / per;
}
// The now line's place in seconds (the axis may be negative: the countdown).
function lineT(card) {
  const svg = svgOf(card);
  const tx = /<text x="([\d.]+)"[^>]*>0:00<\/text>/.exec(svg);
  const x0 = Number(tx[1]);
  const per = (Number(/<text x="([\d.]+)"[^>]*>0:30<\/text>/.exec(svg)[1]) - x0) / 30;
  return (Number(/data-role="now" x1="([\d.]+)"/.exec(svg)[1]) - x0) / per;
}
// The markers' place (the curve's drawn end) in seconds.
function markT(card) {
  const svg = svgOf(card);
  const x0 = Number(/<text x="([\d.]+)"[^>]*>0:00<\/text>/.exec(svg)[1]);
  const per = (Number(/<text x="([\d.]+)"[^>]*>0:30<\/text>/.exec(svg)[1]) - x0) / 30;
  return (Number(/<circle cx="([\d.]+)"/.exec(svg)[1]) - x0) / per;
}
const rightTicks = (svg) => [...svg.matchAll(/<text x="558\.0" y="[\d.]+"[^>]*>(\d+)<\/text>/g)].map((m) => Number(m[1]));
const distinct = (a) => new Set(a.map((v) => v.toFixed(2))).size;
const near = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, `${msg}: ${a} vs ${b}`);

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
  assert.ok(distinct(seen) >= 30, `many places within a second: ${distinct(seen)}`);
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

// 3. Live: the curve's end glides after a newest point (like the espresso
//    line): the markers take places between the old end and the new point, in
//    order, and arrive.
scenario("3 Live: the curve's end glides after a newest point (like the espresso", () => {
  const card = liveAt(20);
  advance(100);
  const before = markT(card);
  near(before, 20, 0.01, "the end of the curve");
  const pts = run(21.5);
  card._onLive(running({ elapsed: 21.5, water: pts[pts.length - 1][1], point: pts[pts.length - 1] }));
  const seen = [];
  advance(1500, () => seen.push(markT(card)));
  assert.ok(seen[0] < 21.5 - 0.2, `the end does not jump to the point: ${seen[0]}`);
  assert.ok(seen.some((v) => v > 20.2 && v < 21.3), "places between the two points");
  assert.deepEqual(seen, [...seen].sort((a, b) => a - b), "never back");
  near(seen[seen.length - 1], 21.5, 0.01, "arrived");
  assert.ok(distinct(seen) >= 10, `moves over several frames: ${distinct(seen)}`);
  scenarios++;
});

// 4. Live: an axis that has to grow glides there (the weight reaches past the
//    axis); the ticks follow, the plot does not draw outside itself.
scenario('4 Live: an axis that has to grow glides there (the weight reaches past the', () => {
  const card = liveAt(30);
  advance(100);
  assert.deepEqual(rightTicks(svgOf(card)), [0, 100, 200, 300], "weight axis to 300 g");
  card._onLive(running({ elapsed: 31, water: 330, flow: 9, point: [31, 330, 9], pour: 2, target: 90 }));
  card._renderPourView(true);
  assert.notDeepEqual(rightTicks(svgOf(card)), [0, 150, 300, 450], "not at once");
  const sets = new Set();
  let clipped = false;
  advance(1500, () => {
    sets.add(rightTicks(svgOf(card)).join(","));
    if (/clip-path="url\(#pv-clip\)"/.test(svgOf(card))) clipped = true;
  });
  assert.ok(clipped, "the plot is clipped while an axis glides");
  assert.ok(sets.size >= 2, `it passes places on the way: ${[...sets].join(" | ")}`);
  assert.deepEqual(rightTicks(svgOf(card)), [0, 150, 300, 450], "arrived: the axis of the new range");
  assert.ok(!/clip-path/.test(svgOf(card)), "settled: no clip");
  scenarios++;
});

// 4b. A range that shrinks (a new run) shows at once, not gliding down.
scenario('4b A range that shrinks (a new run) shows at once, not gliding down.', () => {
  const card = liveAt(30);
  card._onLive(running({ elapsed: 31, water: 330, flow: 9, point: [31, 330, 9], pour: 2, target: 90 }));
  advance(2000);
  card._onLive(readyMsg());
  assert.deepEqual(rightTicks(svgOf(card)), [0, 100, 200, 300], "ready view: its own range at once");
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
    near(markT(card), 21.5, 0.01, "the end is at the newest point at once");
    card._onLive(running({ elapsed: 22, water: 330, flow: 9, point: [22, 330, 9], pour: 2, target: 90 }));
    assert.deepEqual(rightTicks(svgOf(card)), [0, 150, 300, 450], "the axis at once");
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
    const end = r._preplay._pourPts[r._preplay._pourPts.length - 1][0];
    near(markT(r), end, 0.01, "the end is at the played point at once");
    near(markT(r), 5, 0.6, "at the replay's clock");
  } finally {
    reduced = false;
  }
  scenarios++;
});

console.log(report ? `card pour motion: ${scenarios} green, ${red} red` : `card pour motion: ${scenarios} scenarios OK`);
