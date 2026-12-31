// Node-only test of the brew card's pour-over views (1.1.0, decision 0061,
// T3c / D95-D101, following the approved mock-up): the guidance takes the
// espresso live frame (head with recipe chip, LIVE from the first flow and
// "Done"; figures Poured / Target / Next pour / Time; two fixed panels, pace
// and action; legend; chart with the weight, the pace, the target ramps and
// the target pace band), the ready view (figures, the recipe's pours, chart
// with every ramp and band), the stored brew (figures, target time chip,
// chart with the ramps and a band per pour, no list), the title by kind of
// coffee, German, theme tokens only. No browser: the markup is read as text.
// Run: node tests/card_pour_live_test.mjs (also run by test_card.py).
import assert from "node:assert/strict";
import { chartBox, installFakeDom } from "./svg_fake.mjs";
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
globalThis.navigator ??= { language: "en" };
globalThis.requestAnimationFrame = () => 1;
globalThis.cancelAnimationFrame = () => {};
let timers = 0;
const live = new Set();
globalThis.setInterval = () => {
  live.add(++timers);
  return timers;
};
globalThis.clearInterval = (id) => live.delete(id);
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


const STEPS_READY = [
  { n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, last: false, state: "pending" },
  { n: 2, start: 30, target: 90, flow_min: 5, flow_max: 10, last: false, state: "pending" },
  { n: 3, start: 60, target: 225, flow_min: 9, flow_max: 10, last: true, state: "pending" },
];
const TWO_STEPS = [
  { n: 1, start: 0, target: 90, flow_min: 4, flow_max: 6, last: false, state: "pending" },
  { n: 2, start: 20, target: 155, flow_min: null, flow_max: null, last: false, state: "pending" },
  { n: 3, start: 40, target: 205, flow_min: null, flow_max: null, last: false, state: "pending" },
  { n: 4, start: 60, target: 450, flow_min: null, flow_max: null, last: true, state: "pending" },
];
const base = {
  type: "live_pour", entry_id: "e", recipe: "One and Done", temperature: 93, ratio: 15,
  time_window: { min: 120, max: 150 }, ref_dose: 15, weight: 0, signal: true, discarded: null,
  bean: "Test bean", grind: 14, grind_step: 1,
};
const ready = (o = {}) => ({ ...base, phase: "ready", dose: null, total: 225, steps: STEPS_READY, brew_id: null, ...o });
const dosePhase = (o = {}) => ({ ...base, phase: "dose", dose: 15, dose_source: "auto", total: 225, steps: STEPS_READY, brew_id: null, ...o });
const stepsAt = (steps, k) => steps.map((s, i) => ({ ...s, state: i < k ? "done" : i === k ? "current" : "pending", actual_start: i <= k ? s.start : null, end_weight: null, flow_mean: null }));
const running = (o = {}) => {
  const k = (o.pour || 1) - 1;
  const steps = o.steps || STEPS_READY;
  return {
    ...base, phase: "running", dose: 15, dose_known: true, total: steps[steps.length - 1].target,
    steps: stepsAt(steps, k),
    elapsed: 12.3, water: 38, pour: 1, pours: steps.length, target: steps[k].target, deviation: -7, progress: 0.844, pour_start: steps[k].start,
    next_in: 17.7, flow: 7.2, flow_min: steps[k].flow_min, flow_max: steps[k].flow_max, brew_id: null,
    point: [12.3, 38, 7.2], ...o,
  };
};
const done = (o = {}) => ({
  ...base, phase: "done", dose: 15, dose_known: true, total: 225,
  steps: [
    { n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, last: false, state: "done", actual_start: 0, end_weight: 46, flow_mean: 7.1 },
    { n: 2, start: 30, target: 90, flow_min: 5, flow_max: 10, last: false, state: "done", actual_start: 33, end_weight: 92, flow_mean: 6.4 },
    { n: 3, start: 60, target: 225, flow_min: 9, flow_max: 10, last: true, state: "done", actual_start: 61, end_weight: 231, flow_mean: 9.2 },
  ],
  elapsed: 135.4, water: 231, end_reason: "finish", window_state: "within", flow: null, pours: 3, brew_id: "b1", ...o,
});
// "Prepare brew" on (live_ready) - the ready state of D56.
const arm = (card, o = {}) => card._onLive({ type: "live_ready", ready: true, ...o });
const text = (html) => html.replace(/<[^>]*>/g, " ").replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim();
const stats = (card) => text(card._els.stats.innerHTML);
const POUR_BREW = (o = {}) => ({
  id: "p1", start: "2026-11-29T08:00:00+00:00", duration: 135.4, dose: 15, dose_source: "auto", yield: 231, ratio: 15.4,
  bean: "Test bean", grind: 14, grind_step: 1, recipe: "One and Done", target: null, target_source: null, switch_latency: null,
  method: "pourover", temperature: 93, time_window: { min: 120, max: 150 }, throttle: null, points: 270,
  pours: [
    { n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, actual_start: 0, end_weight: 46, flow_mean: 7.1 },
    { n: 2, start: 30, target: 90, flow_min: 5, flow_max: 10, actual_start: 33, end_weight: 92, flow_mean: 6.4 },
    { n: 3, start: 60, target: 225, flow_min: 9, flow_max: 10, actual_start: 61, end_weight: 231, flow_mean: 9.2 },
  ], ...o,
});
const ESPRESSO_BREW = () => ({
  id: "e1", start: "2026-11-29T07:00:00+00:00", duration: 28.4, shot_time: 27.9, dose: 18, yield: 36, ratio: 2, bean: "Espresso bean",
  target: 36, target_source: "ratio", metrics: { first_drop: 6.1, peak_flow: 2.4, mean_flow: 1.3 },
});
// A curve of the One and Done run: [t, g, g/s] every 0.5 s.
function curve(until, flowFn) {
  const pts = [];
  let w = 0;
  for (let t = 0; t <= until + 1e-9; t += 0.5) {
    const f = flowFn(t);
    if (t > 0) w += f * 0.5;
    pts.push([t, Math.round(w * 10) / 10, f]);
  }
  return pts;
}
const oneFlow = (t) => (t < 6.5 ? 7.5 : t >= 40 && t < 44.5 ? 11.8 : t >= 62 && t < 75.5 ? 9.2 : 0);
// A pour message at t seconds of that run (the snapshot with its curve).
function at(t, o = {}) {
  const pts = curve(t, oneFlow);
  const [, w, f] = pts[pts.length - 1];
  const k = t >= 60 ? 2 : t >= 30 ? 1 : 0;
  return running({ elapsed: t, water: w, flow: f, pour: k + 1, target: STEPS_READY[k].target, next_in: k < 2 ? STEPS_READY[k + 1].start - t : null,
    flow_min: STEPS_READY[k].flow_min, flow_max: STEPS_READY[k].flow_max, point: pts[pts.length - 1], profile: pts, ...o });
}
const svgOf = (card) => card._chartBox.innerHTML;
// The chart frame as numbers (the shared frame of the espresso and the pour-over chart, 1.4.0b1): the time
// labels with their ticks, the flow labels (left), the weight labels (right) and the grid lines.
function frameOf(svg) {
  const attrs = (tag) => Object.fromEntries([...tag.matchAll(/([\w-]+)="([^"]*)"/g)].map((m) => [m[1], m[2]]));
  const texts = [...svg.matchAll(/<text\b([^>]*)>([^<]*)<\/text>/g)].map((m) => ({ ...attrs(m[1]), text: m[2] }));
  const lines = [...svg.matchAll(/<line\b([^>]*?)\/?>/g)].map((m) => attrs(m[1]));
  const num = (t) => ({ text: t.text, x: Number(t.x), y: Number(t.y) });
  return {
    time: texts.filter((t) => t["data-role"] === "time-tick").map((t) => ({ ...num(t), t: Number(t["data-v"]) })),
    marks: lines.filter((l) => l["data-role"] === "time-mark"),
    right: texts.filter((t) => t["data-role"] === "weight-tick").map(num),
    left: texts.filter((t) => t["text-anchor"] === "end" && Number(t.x) === 38 && /^[\d.]+$/.test(t.text)).map(num),
    grid: lines.filter((l) => l.y1 === l.y2 && l.stroke === "var(--divider-color)" && !l["data-role"]).map((l) => Number(l.y1)),
    axisHeads: texts.filter((t) => /^axis-/.test(t["data-role"] || "")).length,
  };
}
let scenarios = 0;

// 1. D56 - when the guidance takes the card: a chosen pour-over recipe alone
//    (ready, no dose) leaves the history; "Prepare brew" on = the pour-over
//    ready view and no history; off = the history again; a recognised dose or
//    a running pour = the guidance even without "Prepare brew"; idle gives the
//    espresso view back; an espresso brew (live_start) wins over a pour state.
//    The guidance uses the espresso frame: figures, legend and chart shown,
//    the history navigation away, the state row only while pouring.
{
  const card = makeCard();
  card._brews = [POUR_BREW(), ESPRESSO_BREW()];
  card._renderContent();
  assert.equal(card._pourView(), false);
  // Recipe chosen, nothing prepared: the history (browse, delete, replay).
  card._onLive(ready());
  assert.equal(card._pourView(), false, "ready without Prepare brew: history");
  assert.equal(card._els.nav.hidden, false, "the history navigation is there");
  assert.equal(card._navOpen(), true, "browse / delete / replay are reachable");
  assert.equal(card._els.stats.hidden, false);
  assert.equal(card._els.stats.classList.contains("pv"), false);
  // Prepare brew on: the pour-over ready view, no history.
  arm(card);
  assert.equal(card._readyView(), false, "not the espresso ready view");
  assert.equal(card._pourView(), true);
  for (const k of ["message", "nav", "pourFinish", "pourNo"]) assert.equal(card._els[k].hidden, true, k);
  for (const k of ["stats", "legend", "pourHist"]) assert.equal(card._els[k].hidden, false, k);
  assert.equal(card._chartBox.hidden, false);
  assert.equal(card._els.stats.classList.contains("pv"), true);
  // Off again: the history.
  card._onLive({ type: "live_ready", ready: false });
  assert.equal(card._pourView(), false);
  assert.equal(card._els.nav.hidden, false);
  assert.equal(card._els.stats.classList.contains("pv"), false);
  assert.equal(card._els.pourHist.hidden, true, "1.1.0b3: no target time chip under the stored pour-over brew");
  // A weighed dose alone (F2-5, as at an espresso): the history, no guidance,
  // not active (no expansion); with Prepare brew the plan table like the
  // dose number shows it, not the live figures.
  card._onLive(dosePhase({ weight: 15 }));
  assert.equal(card._pourView(), false, "dose without Prepare brew: history");
  assert.equal(card._isActive(), false, "a weighed dose does not make the card active");
  assert.equal(card._els.stats.classList.contains("pv"), false);
  arm(card);
  assert.equal(card._pourView(), true, "dose + Prepare brew: guidance");
  assert.equal(card._isActive(), true);
  assert.equal("pourState" in card._els, false, "1.1.0b3: no pace / action panels in the card at all");
  assert.equal(card._els.pourNo.hidden, true, "the plan table, not the live segments");
  assert.equal(card._els.pourHist.hidden, false, "the plan table");
  assert.equal(card._els.pourFinish.hidden, true, "no Done before the run");
  const readyHtml = (() => { const c = makeCard(); arm(c); c._onLive(ready({ dose: null, ref_dose: 15 })); return c._els.pourHist.innerHTML; })();
  assert.equal(card._els.pourHist.innerHTML, readyHtml, "a weighed dose shows the table of the dose number");
  card._onLive({ type: "live_ready", ready: false });
  card._onLive(running());
  assert.equal(card._pourView(), true, "running: guidance");
  assert.equal(card._els.pourFinish.hidden, false, "Done while a run goes on");
  assert.equal(card._ready, false);
  card._onLive({ type: "live_pour", entry_id: "e", phase: "idle" });
  assert.equal(card._pourView(), false);
  assert.equal(card._els.pourFinish.hidden, true);
  assert.equal(card._els.message.hidden, true, "the history shows its brews");
  card._onLive({ type: "live_pour", entry_id: "e", phase: "idle" }); // a second idle changes nothing
  // An espresso brew owns the card even over a pour state.
  arm(card);
  card._onLive(ready());
  assert.equal(card._pourView(), true);
  card._onLive({ type: "live_start", start_ts: 0, dose: 18, points: [], weight: 0, flow: 0, elapsed: 0, phase: "brewing" });
  assert.equal(card._pourView(), false, "an espresso brew owns the card");
  // A new subscription (live_idle) drops the old pour state; live_pour brings it back.
  const c2 = makeCard();
  arm(c2);
  c2._onLive(ready());
  c2._onLive({ type: "live_idle" });
  assert.equal(c2._pour, null);
  c2._onLive(ready());
  assert.equal(c2._pourView(), true);
  // Espresso recipe chosen (no live_pour): the espresso ready view, unchanged.
  const c3 = makeCard();
  arm(c3);
  assert.equal(c3._readyView(), true);
  assert.equal(c3._pourView(), false);
  c3._onLive(ready());
  assert.equal(c3._readyView(), false, "pour-over recipe: not the espresso ready view");
  assert.equal(c3._pourView(), true);
  c3._onLive({ type: "live_pour", entry_id: "e", phase: "idle" });
  assert.equal(c3._readyView(), true, "back to the espresso ready view");
  scenarios++;
}

// 2. Ready ("Prepare brew" on, no dose yet; replaces the T3 ready view with
//    its dose hint, scale weight and step list): the figures Dose (recipe
//    dose), Target (final, number of pours), Ratio, Target time; the recipe's
//    pours as a table with the target pace; the detail line; no state row.
//    A weight that is no dose and a missing signal are said in the note.
{
  const card = makeCard();
  arm(card);
  card._onLive(ready({ weight: 0.2 }));
  assert.match(stats(card), /Dose 15,0 g recipe dose Target 225 g 3 pours Ratio 1:15 Target time 2:00–2:30|Dose 15\.0 g recipe dose Target 225 g 3 pours Ratio 1:15 Target time 2:00–2:30/);
  const tbl = text(card._els.pourHist.innerHTML);
  assert.match(tbl, /Pour Start Target Target pace/);
  assert.match(tbl, /1 0:00 45 g 5–10 g\/s/);
  assert.match(tbl, /2 0:30 90 g 5–10 g\/s/);
  assert.match(tbl, /3 · End 1:00 225 g 9–10 g\/s/);
  const detail = text(card._els.detail.innerHTML);
  assert.match(detail, /Test bean · Grind setting 14 · Dose 15[.,]0 g \(recipe dose\) · Ratio 1:15 · 93 °C/);
  assert.equal(card._els.detail.classList.contains("invisible"), false);
  assert.equal(card._els.when.textContent, "Start the scale's timer or turn on the Brew switch"); // ADR 0065: timer or switch
  assert.equal(card._els.recipeChipText.textContent, "One and Done");
  assert.equal(card._els.recipeChip.hidden, false);
  assert.equal(card._els.badge.hidden, true, "no LIVE before anything flows");
  assert.equal(card._els.note.hidden, true);
  assert.equal(card._els.pourHist.hidden, false);
  assert.match(text(card._els.legend.innerHTML), /Pace \(g\/s\) Weight \(g\) Target \(g\) Target pace \(g\/s\)/);
  // Without any band: the band key is left out; one pour: singular.
  card._onLive(ready({ steps: [{ n: 1, start: 0, target: 225, flow_min: null, flow_max: null, last: true, state: "pending" }] }));
  assert.doesNotMatch(text(card._els.legend.innerHTML), /Target pace/);
  assert.match(stats(card), /1 pour/);
  assert.match(text(card._els.pourHist.innerHTML), /1 · End 0:00 225 g none/);
  // The old dose_hint field is gone: a message that still carries it shows no note.
  card._onLive(ready({ dose_hint: "out_of_range", weight: 90 }));
  assert.equal(card._els.note.hidden, true);
  card._onLive(ready({ signal: false, weight: null }));
  assert.equal(card._els.note.textContent, "No scale signal");
  card._onLive(ready({ discarded: "low_yield" }));
  assert.match(card._els.note.textContent, /Last brew not saved: too little water/);
  // A measured dose before the run (dose phase): the scaled targets, no "recipe dose".
  const scaled = STEPS_READY.map((s) => ({ ...s, target: s.target * 2 }));
  card._onLive(dosePhase({ dose: 30.4, weight: 30.4, steps: scaled, total: 450 }));
  assert.match(text(card._els.detail.innerHTML), /Dose 30[.,]4 g · Ratio 1:15/);
  assert.doesNotMatch(text(card._els.detail.innerHTML), /recipe dose/);
  scenarios++;
}

// 3. Pouring, before the first drop (phase dose, and a run whose brew time
//    runs without water, 1.1.0b3): no pace / action panel; no LIVE in the dose
//    phase, LIVE from the running brew time (not from the first water); the
//    first target; "Next pour" counts down to its planned start; the shortfall
//    to the plan is said and warned.
{
  const card = makeCard();
  card._onLive(dosePhase({ countdown: true, countdown_left: 5, countdown_total: 5 }));
  assert.match(stats(card), /Poured 0 g 45 g to go Target 45 g Next pour 0:05 from 0:00 Time −0:05 Countdown/);
  assert.equal(card._els.badge.hidden, true, "no LIVE before the brew time runs");
  // Running (the countdown ended, no water yet): LIVE at once, Done there.
  card._onLive(running({ elapsed: 0.4, water: 0, flow: 0, deviation: 0, progress: 0, next_in: 29.6, point: [0.4, 0, 0], profile: [] }));
  assert.equal(card._els.badge.hidden, false, "1.1.0b3: LIVE with the brew time, not with the first water");
  assert.equal(card._els.badgeText.textContent, "Live");
  assert.equal(card._els.pourFinish.hidden, false);
  assert.match(stats(card), /Poured 0 g 45 g to go on plan Target 45 g Next pour 0:30 from 0:30 Time 0:00/);
  // The brew time runs on without water: the shortfall grows and is warned.
  card._onLive(running({ elapsed: 4, water: 0, flow: 0, deviation: -26, point: [4, 0, 0], steps: STEPS_READY.map((s, i) => ({ ...s, state: i ? "pending" : "current", actual_start: null, end_weight: null, flow_mean: null })) }));
  assert.match(stats(card), /Poured 0 g 45 g to go 30 g behind plan/);
  assert.match(card._els.stats.innerHTML, /pv-plan warn/);
  // The first flow, later than planned: the clock of "paused" starts then.
  card._onLive(running({ elapsed: 5.2, water: 6, flow: 6.5, point: [5.2, 6, 6.5] }));
  assert.equal(card._els.badge.hidden, false);
  // LIVE stays (also during a pause) until the run ends.
  card._onLive(running({ elapsed: 20, water: 45, flow: 0, point: [20, 45, 0] }));
  assert.equal(card._els.badge.hidden, false);
  card._onLive(done());
  assert.equal(card._pourView(), false);
  assert.equal(card._pourSeen && Object.keys(card._pourSeen).length, 0, "the next run starts clean");
  scenarios++;
}

// 4. Pouring, first pour (replaces the T3 target / deviation / chip view):
//    Poured with "n g to go" and the progress bar, the plan distance in
//    words, Target, the countdown, Time, the segments in the head, the
//    detail, "Done" in the Stop brew's place.
{
  const card = makeCard();
  card._onLive(at(12));
  assert.match(stats(card), /Poured 45 g Target reached/);
  // A pour in the middle of its ramp.
  card._onLive(running());
  const s = stats(card);
  assert.match(s, /Poured 38 g 7 g to go/);
  assert.match(s, /Target 45 g/);
  assert.match(s, /Next pour 0:18 from 0:30/, "17.7 s rounds up to 0:18");
  assert.match(s, /Time 0:12/);
  assert.match(card._els.stats.innerHTML, /role="progressbar"[^>]*aria-valuenow="84"[^>]*><i style="width:84%"/);
  assert.match(card._els.pourNo.innerHTML, /<span class="pv-cap">Pour<\/span><span class="pv-segs" role="img" aria-label="Pour 1 of 3"><i class="cur"><\/i><i class=""><\/i><i class=""><\/i>/);
  assert.equal(card._els.pourFinish.hidden, false);
  assert.equal(card._els.pourFinishText.textContent, "Done");
  assert.equal(card._els.nav.hidden, true);
  assert.equal(card._els.stats.classList.contains("live"), true);
  assert.match(text(card._els.detail.innerHTML), /Test bean · Grind setting 14 · Dose 15[.,]0 g · Ratio 1:15 · 93 °C/);
  assert.equal(card._els.recipeChipText.textContent, "One and Done");
  // Second / third pour: segments, "Last pour".
  card._onLive(running({ pour: 2, target: 90, water: 60, deviation: -2, elapsed: 40, next_in: 20, flow: 7.5, point: [40, 60, 7.5] }));
  assert.match(card._els.pourNo.innerHTML, /aria-label="Pour 2 of 3"><i class="done"><\/i><i class="cur"><\/i><i class=""><\/i>/);
  card._onLive(running({ pour: 3, target: 225, water: 150, deviation: -75, elapsed: 80, next_in: null, flow: 9.5, point: [80, 150, 9.5] }));
  assert.match(stats(card), /Last pour Now since 1:00/);
  assert.match(stats(card), /Poured 150 g 75 g to go/);
  // A dose that was not weighed says so in the detail line.
  card._onLive(running({ dose_known: false }));
  assert.match(text(card._els.detail.innerHTML), /Dose 15[.,]0 g \(recipe dose\)/);
  scenarios++;
}

// 5. Plan distance in words: "on plan" within 5 g; behind / ahead with the
//    number; a warning when action is needed (behind; ahead by more than
//    12 g); 1.1.0b3: no pace verdict, so no "catching up" / "evening out"
//    (the words are gone, the warning no longer depends on a verdict); after
//    the pouring the distance to the final target, neutral.
{
  const card = makeCard();
  // On the ramp at 12.3 s (45 g by ~6 s, flat): target 45 -> within 5 g.
  card._onLive(at(10));
  assert.match(stats(card), /on plan/);
  assert.doesNotMatch(card._els.stats.innerHTML, /pv-plan warn/);
  // Behind (the first pour only half done at 20 s) with a normal pace: warning.
  card._onLive(at(20, { water: 20, flow: 0 }));
  assert.match(stats(card), /25 g behind plan/);
  assert.match(card._els.stats.innerHTML, /pv-plan warn">25 g behind plan</);
  // ... also with a fast flow (no verdict softens it any more).
  card._onLive(at(20, { water: 20, flow: 12 }));
  assert.match(card._els.stats.innerHTML, /pv-plan warn">25 g behind plan</);
  // Ahead: a few grams is on plan; 7 g ahead is just said; more than 12 g warns.
  card._onLive(at(20, { water: 51, flow: 0 }));
  assert.match(stats(card), /6 g ahead of plan/);
  assert.doesNotMatch(card._els.stats.innerHTML, /pv-plan warn/);
  card._onLive(at(20, { water: 60, flow: 8 }));
  assert.match(card._els.stats.innerHTML, /pv-plan warn">15 g ahead of plan</);
  card._onLive(at(20, { water: 60, flow: 3 }));
  assert.match(card._els.stats.innerHTML, /pv-plan warn">15 g ahead of plan</);
  assert.doesNotMatch(stats(card), /evening out|catching up/);
  // The end: final weight against the final target.
  card._onLive(at(90, { pour: 3, water: 233, flow: 0 }));
  assert.match(stats(card), /Poured 233 g Final weight/);
  assert.match(stats(card), /\+8 g to target/);
  assert.doesNotMatch(card._els.stats.innerHTML, /pv-plan warn/);
  // F2-4: a pause 3 g short of the final target is no end (only "Done" or the
  // target ends it); the figure goes on counting to the target.
  card._onLive(at(90, { pour: 3, water: 222, flow: 0 }));
  assert.match(stats(card), /3 g to go/);
  assert.doesNotMatch(stats(card), /to target/);
  scenarios++;
}

// 6. D98: once the target of the running pour is reached, or the pouring
//    pauses (flow gone after it was seen), the figure shows "Next target" with
//    the next pour's weight and "Pour n · from m:ss"; the countdown goes on;
//    in the last pour nothing changes.
{
  const card = makeCard();
  card._onLive(at(10, { water: 45, flow: 0 }));
  assert.match(stats(card), /Next target 90 g Pour 2 · from 0:30/);
  assert.match(stats(card), /Next pour 0:20 from 0:30/);
  // Paused before the target (flow gone, 30 g): also the next target.
  card._onLive(at(10, { water: 30, flow: 0 }));
  assert.match(stats(card), /Next target 90 g/);
  // Pouring towards the target: still the running pour's target.
  card._onLive(at(3, { water: 20, flow: 7.5 }));
  assert.match(stats(card), /Target 45 g/);
  assert.doesNotMatch(stats(card), /Next target/);
  // The first moment of a pour (no flow seen yet) is no pause.
  const c2 = makeCard();
  c2._onLive(running({ elapsed: 31, water: 45, pour: 2, target: 90, deviation: -45, flow: 0, next_in: 29, point: [31, 45, 0], profile: curve(31, (t) => (t < 6 ? 7.5 : 0)) }));
  assert.match(stats(c2), /Target 90 g/, "pour 2 has not been poured yet");
  // Last pour: never "Next target".
  card._onLive(at(70, { pour: 3, water: 225, flow: 0 }));
  assert.doesNotMatch(stats(card), /Next target/);
  scenarios++;
}

// 7. Countdown: the last 5 s are highlighted (not at 0, not before); the last
//    pour has "Last pour" while it runs and "Let it drain" with the time to
//    the target time once the pouring stopped ("Target time running" after
//    its start; never below 0:00).
{
  const card = makeCard();
  card._onLive(at(10, { next_in: 20 }));
  assert.doesNotMatch(card._els.stats.innerHTML, /pv-hot/);
  card._onLive(at(26, { next_in: 4.2 }));
  assert.match(card._els.stats.innerHTML, /value pv-hot">0:05</, "4.2 s is shown as 0:05 and highlighted");
  card._onLive(at(26, { next_in: 5.4 }));
  assert.doesNotMatch(card._els.stats.innerHTML, /pv-hot/, "more than 5 s: calm");
  card._onLive(at(29.9, { next_in: 0.1 }));
  assert.match(card._els.stats.innerHTML, /pv-hot">0:01</);
  card._onLive(at(29.9, { next_in: 0 }));
  assert.doesNotMatch(card._els.stats.innerHTML, /pv-hot/, "at 0 the next pour starts");
  // Last pour, pouring still: "Last pour"; poured over the end target: still not "drain".
  card._onLive(at(70, { next_in: null, flow: 9.2 }));
  assert.match(stats(card), /Last pour Now since 1:00/);
  assert.doesNotMatch(stats(card), /Let it drain/);
  // Stopped: "Let it drain" until the target time begins, then "running".
  card._onLive(at(85, { next_in: null, flow: 0, water: 230 }));
  assert.match(stats(card), /Let it drain 0:35 until target time/);
  card._onLive(at(125, { next_in: null, flow: 0, water: 230 }));
  assert.match(stats(card), /Let it drain 0:25 Target time running/);
  // F2-6: after the end of the target time the time since then, calmly.
  card._onLive(at(160, { next_in: null, flow: 0, water: 230 }));
  assert.match(stats(card), /Let it drain \+0:10 over the target time/);
  assert.doesNotMatch(stats(card), /Target time running/);
  scenarios++;
}

// 8. 1.1.0b3 (decision 0063): no pace field and no action field, in no
//    state (this replaces the former action-panel and pace-panel scenarios:
//    their subject is gone): the card has neither the element nor its markup
//    nor its words; the figures, the head and the note still carry what is
//    left (no signal, the band stays in the legend and the chart).
{
  const card = makeCard();
  const WORDS = /Too slow|Too fast|On pace|Pour now|Pouring finished|Stop pouring|Water runs through|Pouring starts the clock|Planned start/;
  const MARKUP = /pv-panel|pv-tempo|pv-act|data-act|data-tempo|pv-state/;
  const states = [
    dosePhase(), running({ elapsed: 0.4, water: 0, flow: 0, point: [0.4, 0, 0], profile: [] }), at(33, { water: 46, flow: 0 }), at(41, { water: 60, flow: 8 }),
    at(44, { water: 91, flow: 3 }), at(50, { water: 70, flow: 0 }), at(85, { pour: 3, next_in: null, water: 225, flow: 0 }),
    running({ flow: 11.8, flow_state: "fast" }), running({ flow: 3.1, flow_state: "slow" }), // an older backend still sending the verdict: ignored
  ];
  for (const m of states) {
    card._onLive(m);
    assert.equal("pourState" in card._els, false, "no pace / action element");
    assert.doesNotMatch(card._els.stats.innerHTML, MARKUP);
    assert.doesNotMatch(card._els.stats.innerHTML, WORDS);
    assert.doesNotMatch(text(card._els.legend.innerHTML), WORDS);
    assert.equal(card._pourTempo, undefined, "no held verdict");
  }
  // The no-signal note is kept.
  card._onLive(running({ flow: null, signal: false }));
  assert.match(card._els.note.textContent, /No scale signal/);
  // The source holds none of it either (element, class, logic, strings).
  const src = fs.readFileSync(CARD, "utf8");
  for (const gone of ["pv-state", "pv-tempo", "pv-panel", "_pourTempo", "p.flow_state", "pv_act_", "pv_catching_up", "pv_evening_out", "pv_too_early", "pv_in_window", "pv-chip", "_pourBrewHtml"]) {
    assert.equal(src.includes(gone), false, `${gone} is gone from the card`);
  }
  scenarios++;
}

// 10. Ramps (D95/D97): both built-in recipes, scaled to another dose, a pour
//     without a band, a target too high for the pace, one-sided pace; the
//     target at a time.
{
  const card = makeCard();
  const { ramps, targetAt } = Card.pourChart;
  const plan = (steps) => card._pourPlan(steps);
  const r1 = (v) => Math.round(v * 10) / 10;
  // One and Done: bands 5-10 (middle 7.5 g/s), the last 9-10 (9.5 g/s).
  let r = ramps(plan(STEPS_READY), 120);
  assert.deepEqual(r.pts.map((p) => p.map(r1)), [[0, 0], [6, 45], [30, 45], [36, 90], [60, 90], [74.2, 225], [120, 225]]);
  assert.deepEqual(r.ends.map((e) => [r1(e.t), e.w, e.reached]), [[6, 45, true], [36, 90, true], [74.2, 225, true]]);
  assert.deepEqual(r.rampEnd.map(r1), [6, 36, 74.2]);
  assert.equal(targetAt(r, 3), 22.5);
  assert.equal(targetAt(r, 20), 45);
  assert.equal(targetAt(r, 33), 67.5);
  assert.equal(r1(targetAt(r, 100)), 225);
  assert.equal(targetAt(r, -5), 0);
  // Scaled to 30 g (double targets, from steps[].target): the rises take twice as long.
  r = ramps(plan(STEPS_READY.map((s) => ({ ...s, target: s.target * 2 }))), 120);
  assert.deepEqual(r.rampEnd.map(r1), [12, 42, 88.4]);
  // Two and Done: the first pour has a band (middle 5 g/s), the others none:
  // even until the next start, the last until the target time begins.
  r = ramps(plan(TWO_STEPS), 120);
  assert.deepEqual(r.pts.map((p) => p.map(r1)), [[0, 0], [18, 90], [20, 90], [40, 155], [60, 205], [120, 450]]);
  assert.deepEqual(r.rampEnd.map(r1), [18, 40, 60, 120]);
  assert.deepEqual(r.ends.map((e) => [e.w, e.reached]), [[90, true], [155, true], [205, true], [450, true]]);
  assert.equal(targetAt(r, 30), 122.5);
  assert.equal(targetAt(r, 90), 327.5);
  // A target too high for the pace: the ramp ends where the next pour starts,
  // lower than the target; the next one continues from there.
  r = ramps(plan([{ n: 1, start: 0, target: 300, flow_min: 4, flow_max: 6 }, { n: 2, start: 20, target: 400, flow_min: 4, flow_max: 6 }]), 60);
  assert.deepEqual(r.ends.map((e) => [e.t, e.w, e.reached]), [[20, 100, false], [60, 300, false]]);
  assert.deepEqual(r.pts, [[0, 0], [20, 100], [60, 300]]);
  // A one-sided pace has no middle: no band, an even rise.
  assert.equal(plan([{ start: 0, target: 45, flow_min: 5, flow_max: null }])[0].band, null);
  assert.equal(plan([{ start: 0, target: 45, flow_min: 5, flow_max: 10 }])[0].band.join(), "5,10");
  r = ramps(plan([{ n: 1, start: 0, target: 45, flow_min: 5, flow_max: null }, { n: 2, start: 30, target: 90 }]), 120);
  assert.deepEqual(r.pts.map((p) => p.map(r1)), [[0, 0], [30, 45], [120, 90]]);
  // No target time: the last pour's even rise takes a minute.
  r = ramps(plan([{ n: 1, start: 0, target: 45 }]), null);
  assert.deepEqual(r.pts, [[0, 0], [60, 45]]);
  assert.equal(Card.pourChart.stepAt(plan(STEPS_READY), 45), 1);
  scenarios++;
}

// 11. The chart in the guidance: fixed axes (time to the end of the target
//     time + 10 %, weight above the final target, pace above the highest
//     band, right ticks on the grid lines), time as m:ss every 30 s, axis
//     heads in the colour of their line, the weight line 3 px, the target
//     ramps dashed with their weights, the target time zone named, the pour
//     marks with numbers, the "now" line 2 px with the end values; the band
//     hatched only over the ramp of the running pour (live), over every ramp
//     (ready); no curves in the ready view.
{
  const card = makeCard({ realChart: true });
  const W = 600;
  const plotW = W - 44 - 48;
  const px = (t) => 44 + (t / 180) * plotW; // (the time axis ends on a label: 165 s -> 180 s)
  card._onLive(at(33, { water: 46, flow: 0 }));
  let svg = svgOf(card);
  assert.match(svg, /^<svg width="600" height="300"/);
  // Axes by the rules of the espresso chart (1.4.0b1): time in whole seconds (0-180 s, a label every 30 s, each with
  // its tick), the pace on the shared grid of 5 intervals (0-10 g/s in steps of 2; the 225 g of weight on the same
  // grid: 0-250 g in steps of 50, the least headroom of the 3, 4 or 5 intervals); no unit text on the chart but the "s" of the time labels.
  const fr = frameOf(svg);
  assert.deepEqual(fr.time.map((t) => t.text), ["0s", "30s", "1:00", "1:30", "2:00", "2:30", "3:00"]);
  assert.equal(fr.marks.length, fr.time.length, "a tick for every time label");
  assert.equal(fr.grid.length, 6, "grid lines at 0, 1/5, ... and the top");
  assert.deepEqual(fr.left.map((t) => t.text), ["0", "2", "4", "6", "8", "10"]);
  assert.deepEqual(fr.right.map((t) => t.text), ["0", "50", "100", "150", "200", "250"]);
  assert.deepEqual(fr.left.map((t) => t.y), fr.grid.map((y) => y + 4), "left ticks on the grid");
  assert.deepEqual(fr.right.map((t) => t.y), fr.grid.map((y) => y + 4), "right ticks on the same grid lines");
  assert.equal(fr.axisHeads, 0, "no axis captions with units (the legend names the lines)");
  assert.doesNotMatch(svg, /data-role="axis-/);
  // Target time zone, named; begin and end marked (two dashed lines).
  assert.match(svg, /data-role="zone" x="[\d.]+" y="38" width="[\d.]+"/);
  assert.match(svg, /data-role="zone-label"[^>]*>Target time 2:00–2:30</);
  assert.equal([...svg.matchAll(/stroke-dasharray="6 3"/g)].length, 2);
  // Pour marks: their numbers like a phase name, in the names' strip above the plot (the plot starts at 22 + 16); a line at every start but the first (the axis).
  for (const n of ["1", "2", "3"]) assert.match(svg, new RegExp(`data-role="phase-name" data-phase="${n - 1}"[^>]*>${n}</text>`));
  assert.equal([...svg.matchAll(/data-role="phase-line"/g)].length, 2);
  // The weight line: 3 px; the ramp dashed; the pace thin.
  assert.match(svg, /data-role="weight"[^>]*stroke="var\(--primary-text-color\)" stroke-width="3"/);
  assert.match(svg, /data-role="ramp"[^>]*stroke-dasharray="7 3"/);
  assert.match(svg, /stroke="var\(--primary-color\)" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/);
  for (const g of ["45 g", "90 g", "225 g"]) assert.match(svg, new RegExp(`font-weight="600"[^>]*>${g}</text>`), g);
  // "Now": 2 px, the end values at the line.
  assert.match(svg, /data-role="now" x1="[\d.]+" x2="[\d.]+"[^>]*stroke-width="2"/);
  // (The figure beside the line is the state's water, the one of the "Poured" card: 46 g; the curve's end point is 45 g.)
  assert.match(svg, /data-role="now-weight"[^>]*>46 g</);
  assert.doesNotMatch(svg, /data-role="now-flow"/, "no pace figure while nothing flows");
  card._onLive(at(41, { water: 60, flow: 8 }));
  svg = svgOf(card);
  // (The pace beside the line is that of the curve's end, where its marker stands: 11.8 g/s; the state's 8.0 does not count.)
  // (The curve's end has caught up with the newest point here, as after a moment without news.)
  card._pourRev.drawT = 41;
  svg = (card._renderPourView(true), svgOf(card));
  assert.match(svg, /data-role="now-flow"[^>]*>11[.,]8 g\/s</);
  // The band: only the running pour (2), only over its ramp (30 s to 36 s).
  const bands = [...svg.matchAll(/data-role="band" data-pour="(\d)" x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"/g)];
  assert.deepEqual(bands.map((m) => m[1]), ["2"]);
  assert.ok(Math.abs(Number(bands[0][2]) - px(30)) < 0.2, "from the pour's start");
  assert.ok(Math.abs(Number(bands[0][4]) - (px(36) - px(30))) < 0.2, "6 s wide: the ramp, not the time to the next start");
  const yF = (f) => 38 + (300 - 38 - 26) - (f / 12.5) * (300 - 38 - 26); // (the pace axis: 11.8 g/s -> 0-12.5 in steps of 2.5: 5 intervals, the least headroom)
  assert.ok(Math.abs(Number(bands[0][3]) - yF(10)) < 0.2 && Math.abs(Number(bands[0][3]) + Number(bands[0][5]) - yF(5)) < 0.2, "5 to 10 g/s");
  assert.match(svg, /data-role="band-hatch" data-pour="2" d="M[\d.]+ [\d.]+L/);
  // Pour 1 (before): its band is gone again; pour 3: the band of 9-10 over 14.2 s.
  card._onLive(at(10, { water: 45, flow: 0 }));
  assert.deepEqual([...svgOf(card).matchAll(/data-role="band" data-pour="(\d)"/g)].map((m) => m[1]), ["1"]);
  card._onLive(at(70));
  const b3 = [...svgOf(card).matchAll(/data-role="band" data-pour="3" x="[\d.]+" y="[\d.]+" width="([\d.]+)"/g)];
  assert.ok(Math.abs(Number(b3[0][1]) - (px(74.2) - px(60))) < 0.3);
  // Ready: every ramp with its band, no curves, no "now".
  const c2 = makeCard({ realChart: true });
  c2._onLive(ready());
  arm(c2);
  const rs = svgOf(c2);
  assert.deepEqual([...rs.matchAll(/data-role="band" data-pour="(\d)"/g)].map((m) => m[1]), ["1", "2", "3"]);
  assert.doesNotMatch(rs, /data-role="weight"|data-role="now"/);
  assert.match(rs, /data-role="ramp"/);
  // Countdown (a dose weighed): the line at the start with 0 g, no curve.
  c2._onLive(dosePhase({ countdown: true, countdown_left: 5, countdown_total: 5 }));
  assert.match(svgOf(c2), /data-role="now-weight"[^>]*>0 g</);
  assert.doesNotMatch(svgOf(c2), /data-role="weight"/);
  // Two and Done: weight axis 0-450 in steps of 150, pace 0-6; only the first pour has a band.
  const c3 = makeCard({ realChart: true });
  c3._onLive(ready({ recipe: "Two and Done", steps: TWO_STEPS, time_window: { min: 120, max: 130 } }));
  arm(c3);
  const ts = svgOf(c3);
  assert.deepEqual([...ts.matchAll(/data-role="band" data-pour="(\d)"/g)].map((m) => m[1]), ["1"]);
  // Shared rules: pace 0-6 in steps of 2 (3 intervals), 450 g on the same grid: the smallest whole-gram step with 3 x step >= 450 is 200 (0-600); time 0-150 s.
  const tf = frameOf(ts);
  assert.deepEqual(tf.left.map((t) => t.text), ["0", "2", "4", "6"]);
  assert.deepEqual(tf.right.map((t) => t.text), ["0", "200", "400", "600"]);
  assert.deepEqual(tf.time.map((t) => t.text), ["0s", "30s", "1:00", "1:30", "2:00", "2:30"]);
  assert.match(ts, /Target time 2:00–2:10/);
  // The axes only widen for what does not fit: a pace above the band, a longer brew.
  const ax = Card.pourChart.axes;
  const plan2 = card._pourPlan(STEPS_READY);
  // (The time axis ends on a label: a 400 px wide chart has 5 labels at most, so 60 s steps for these brews.)
  assert.equal(ax({ steps: plan2, zeit: [120, 150], pts: [], mode: "ready" }).tMax, 180);
  assert.equal(ax({ steps: plan2, zeit: [120, 150], pts: [[1, 0, 15]], mode: "live", now: [1, 0, 15] }).fMax, 15);
  assert.equal(ax({ steps: plan2, zeit: [120, 150], pts: [], mode: "history", end: 200 }).tMax, 240);
  assert.equal(ax({ steps: plan2, zeit: [120, 150], pts: [], mode: "live", now: [170, 225, 0] }).tMax, 180);
  // The weight scale is on the pace grid, with the same number of intervals.
  const a15 = ax({ steps: plan2, zeit: [120, 150], pts: [[1, 0, 15]], mode: "live", now: [1, 0, 15] });
  assert.equal(a15.wAxis.ticks.length, a15.fAxis.ticks.length);
  assert.equal(a15.wAxis.max, a15.wMax);
  // A narrow card: the zone's name low inside the zone, clear of the pour numbers.
  const c4 = makeCard({ realChart: true });
  c4._width = 326;
  c4._onLive(at(33, { water: 46, flow: 0 }));
  assert.match(svgOf(c4), /<text x="[\d.]+" y="252\.0" text-anchor="end"[^>]*data-role="zone-label"/);
  scenarios++;
}

// 12. Stored pour-over brew (Verlauf; replaces the T3 history with its list of
//     pours and its "Total time" figure; D100): Dose, Water ("Target x g ·
//     ±y g"), Ratio, Time; 1.1.0b3: no target time chip and no text beside
//     it (the chart's target time zone and end mark carry it); no list of pours; the chart with the curves, the ramps and a band for every
//     pour, the end as a mark; the detail line; an espresso brew unchanged.
{
  const card = makeCard({ realChart: true });
  card._brews = [POUR_BREW(), ESPRESSO_BREW()];
  card._index = 0;
  card._cache.set("p1", { profile: curve(135, oneFlow) });
  card._onLive(ready()); // recipe chosen: still the history
  assert.equal(card._pourView(), false);
  card._renderContent();
  assert.match(stats(card), /Dose 15,0 g Water 231,0 g Target 225 g · \+6 g Ratio 1:15,4 Time 2:15|Dose 15\.0 g Water 231\.0 g Target 225 g · \+6 g Ratio 1:15\.4 Time 2:15/);
  const h = card._els.pourHist.innerHTML;
  assert.equal(card._els.pourHist.hidden, true, "no chip row under the figures");
  assert.equal(h, "");
  assert.doesNotMatch(card._els.stats.innerHTML, /In the target time|Too early|Too late|pv-chip/);
  assert.match(text(card._els.detail.innerHTML), /Test bean · Grind setting 14 · 93 °C/);
  assert.equal(card._els.nav.hidden, false);
  assert.equal(card._els.legend.hidden, false);
  assert.equal(card._els.stats.classList.contains("pv"), false);
  assert.equal(card._els.legend.classList.contains("pv"), true);
  assert.match(text(card._els.legend.innerHTML), /Pace \(g\/s\) Weight \(g\) Target \(g\) Target pace \(g\/s\)/);
  // The chart: the curves, a band for every pour (over its ramp), the end mark.
  let svg = svgOf(card);
  assert.deepEqual([...svg.matchAll(/data-role="band" data-pour="(\d)"/g)].map((m) => m[1]), ["1", "2", "3"]);
  assert.match(svg, /data-role="weight"/);
  assert.match(svg, /data-role="end-mark"/);
  assert.match(svg, />End 2:15</);
  assert.doesNotMatch(svg, /data-role="now"/, "no live line in the history");
  assert.match(svg, /Target time 2:00–2:30/);
  // Too early / too late / on the edge: no verdict chip either (the end mark says where the brew ended).
  for (const d of [101, 171, 120]) {
    card._brews = [POUR_BREW({ duration: d })];
    card._renderContent();
    assert.equal(card._els.pourHist.hidden, true, `duration ${d}`);
    assert.equal(card._els.pourHist.innerHTML, "");
    assert.match(svgOf(card), new RegExp(`>End ${Math.floor(d / 60)}:${String(d % 60).padStart(2, "0")}<`));
  }
  card._brews = [POUR_BREW({ time_window: null })];
  card._renderContent();
  assert.equal(card._els.pourHist.hidden, true);
  assert.match(stats(card), /Time 2:15/);
  // Water below the target, exactly on it.
  card._brews = [POUR_BREW({ yield: 219.6 })];
  card._renderContent();
  assert.match(stats(card), /Target 225 g · −5 g/);
  card._brews = [POUR_BREW({ yield: 225.2 })];
  card._renderContent();
  assert.match(stats(card), /Target 225 g · ±0 g/);
  // No pours / nothing known: nothing breaks (the espresso chart and a calm figure row).
  card._brews = [POUR_BREW({ duration: null, time_window: { min: null, max: null }, pours: undefined, yield: null, ratio: null })];
  card._renderContent();
  assert.match(stats(card), /Water – Ratio – Time –/);
  assert.equal(card._pourChartSpec(), null);
  // Old brews (stored before the band): ramps even until the next start, no band.
  card._brews = [POUR_BREW({ pours: POUR_BREW().pours.map(({ flow_min, flow_max, ...rest }) => rest) })];
  card._renderContent();
  svg = svgOf(card);
  assert.doesNotMatch(svg, /data-role="band"/);
  assert.match(svg, /data-role="ramp"/);
  assert.doesNotMatch(text(card._els.legend.innerHTML), /Target pace/, "no band key without a band");
  const spec = card._pourChartSpec();
  assert.deepEqual(Card.pourChart.ramps(spec.steps, 120).pts.map((p) => p.map((v) => Math.round(v))), [[0, 0], [30, 45], [60, 90], [120, 225]]);
  // Espresso brew in the history: the old four figures, no pour-over parts.
  card._brews = [ESPRESSO_BREW(), POUR_BREW()];
  card._index = 0;
  card._renderContent();
  const es = stats(card);
  assert.match(es, /Time 27[,.]9 s/);
  assert.match(es, /Yield 36[,.]0 g/);
  assert.match(es, /Ratio 1:2[,.]00/);
  assert.equal(card._els.pourHist.hidden, true);
  assert.equal(card._els.legend.classList.contains("pv"), false);
  assert.equal(card._pourChartSpec(), null);
  // Browsing from the espresso brew to the pour-over brew and back.
  card._index = 1;
  card._renderContent();
  assert.equal(card._els.pourHist.hidden, true);
  assert.match(stats(card), /Water/);
  card._index = 0;
  card._renderContent();
  assert.equal(card._els.pourHist.hidden, true);
  // The chip is gone in the guidance and in the espresso live view.
  card._brews = [POUR_BREW()];
  card._index = 0;
  card._renderContent();
  arm(card);
  assert.equal(card._els.pourHist.hidden, false, "the pour-over ready view uses it for its table");
  assert.doesNotMatch(card._els.pourHist.innerHTML, /pv-chip/);
  card._onLive({ type: "live_pour", entry_id: "e", phase: "idle" });
  card._onLive({ type: "live_start", start_ts: 0, dose: 18, points: [], weight: 0, flow: 0, elapsed: 0, phase: "brewing" });
  assert.equal(card._els.pourHist.hidden, true, "espresso live view");
  scenarios++;
}

// 12b. Stored pour-over brew -> espresso brew -> the same pour-over brew: the
//      pour-over chart is drawn again (the chart cache is reset by the espresso
//      chart; the picture is the same as before, so it must not be skipped as unchanged).
{
  const card = makeCard({ realChart: true });
  card._brews = [POUR_BREW(), ESPRESSO_BREW()];
  card._index = 0;
  card._cache.set("p1", { profile: curve(135, oneFlow) });
  card._cache.set("e1", { profile: [[0, 0, 0], [10, 8, 1], [20, 20, 1.5], [28, 36, 1]] });
  card._renderContent();
  const before = svgOf(card);
  assert.match(before, /data-role="weight"/);
  assert.match(before, />End 2:15</);
  card._index = 1;
  card._renderContent();
  assert.match(svgOf(card), /aria-label="Flow \/ Weight"/, "the espresso chart took the box over");
  assert.doesNotMatch(svgOf(card), /data-role="weight"|band-hatch/, "no pour-over chart is left in the box");
  card._index = 0;
  card._renderContent();
  assert.equal(svgOf(card), before, "back at the pour-over brew: its chart is there again");
  scenarios++;
}

// 13. Title by kind of coffee (D96): the default title follows what the card
//     shows - the guidance and the ready view (the chosen recipe's method), a
//     stored brew (its method), espresso views; a configured title stays.
{
  const t = (card) => card._els.title.textContent;
  const card = makeCard();
  card._brews = [POUR_BREW(), ESPRESSO_BREW()];
  card._renderContent();
  assert.equal(t(card), "Pour-over", "history, a pour-over brew shown");
  card._index = 1;
  card._renderContent();
  assert.equal(t(card), "Espresso", "history, an espresso brew shown");
  card._index = 0;
  arm(card);
  card._onLive(ready());
  assert.equal(t(card), "Pour-over", "ready view of a pour-over recipe");
  card._onLive(running());
  assert.equal(t(card), "Pour-over", "guidance");
  card._onLive({ type: "live_pour", entry_id: "e", phase: "idle" });
  assert.equal(t(card), "Espresso", "the espresso ready view (Prepare brew on)");
  card._onLive({ type: "live_start", start_ts: 0, dose: 18, points: [], weight: 0, flow: 0, elapsed: 0, phase: "brewing" });
  assert.equal(t(card), "Espresso", "espresso live");
  // A pour-over recipe chosen, an espresso brew shown in the history: the brew's kind.
  const c2 = makeCard();
  c2._brews = [ESPRESSO_BREW()];
  c2._onLive(ready());
  assert.equal(t(c2), "Espresso");
  // Nothing to show yet: the kind of the chosen recipe.
  const c3 = makeCard();
  c3._brews = [];
  c3._onLive(ready());
  assert.equal(t(c3), "Pour-over");
  const c4 = makeCard();
  c4._brews = [];
  c4._renderContent();
  assert.equal(t(c4), "Espresso");
  // German.
  const de = makeCard({ language: "de" });
  de._brews = [POUR_BREW()];
  de._renderContent();
  assert.equal(t(de), "Pourover");
  de._brews = [ESPRESSO_BREW()];
  de._renderContent();
  assert.equal(t(de), "Espresso");
  // A configured title is fixed whatever is shown.
  const c5 = makeCard({ config: { title: "Küche" } });
  c5._brews = [POUR_BREW()];
  c5._renderContent();
  assert.equal(t(c5), "Küche");
  arm(c5);
  c5._onLive(ready());
  assert.equal(t(c5), "Küche");
  c5._onLive(running());
  assert.equal(t(c5), "Küche");
  scenarios++;
}

// 14. What the card keeps from the messages: the curve (the snapshot's
//     profile, then the newest point of each message; older or invalid points
//     and the same half second replace/skip), the first flow of each pour, the
//     clean start of the next run; the header time of the run.
{
  const card = makeCard();
  card._onLive(at(33));
  assert.equal(card._pourPts.length, 67, "the snapshot's curve (0 to 33 s)");
  assert.deepEqual(card._pourPts[66], at(33).point);
  card._onLive(running({ elapsed: 33.5, water: 47, pour: 2, flow: 2, point: [33.5, 47, 2], next_in: 26.5 }));
  assert.equal(card._pourPts.length, 68);
  assert.deepEqual(card._pourPts[67], [33.5, 47, 2]);
  card._onLive(running({ elapsed: 33.7, water: 48, pour: 2, flow: 2.5, point: [33.7, 48, 2.5], next_in: 26.3 }));
  assert.equal(card._pourPts.length, 68, "the same half second: the newest wins");
  assert.deepEqual(card._pourPts[67], [33.7, 48, 2.5]);
  card._onLive(running({ elapsed: 33.0, water: 40, pour: 2, flow: 1, point: [33.0, 40, 1], next_in: 27 }));
  assert.equal(card._pourPts.length, 68, "an older point is ignored");
  card._onLive(running({ elapsed: 34.5, water: 50, pour: 2, flow: 3, point: [34.5, "x", 3] }));
  card._onLive(running({ elapsed: 34.5, water: 50, pour: 2, flow: 3, point: null }));
  card._onLive(running({ elapsed: 34.5, water: 50, pour: 2, flow: 3, point: [1, 2] }));
  assert.equal(card._pourPts.length, 68, "invalid points are ignored");
  // First flow per pour: pour 1 at 0 s, pour 2 at 33.5 s (flow >= 0.5 g/s).
  assert.equal(card._pourSeen[1], 0);
  assert.equal(card._pourSeen[2], 33.5);
  assert.equal(card._pourSeen[3], undefined);
  assert.ok(card._pourStartMs > 0);
  // A message with a curve replaces it (a new subscription mid-run).
  card._onLive(at(10));
  assert.equal(card._pourPts.length, 21);
  // The end and the idle message clear it; the next run starts clean.
  card._onLive(done());
  assert.deepEqual(card._pourPts, []);
  assert.deepEqual(card._pourSeen, {});
  assert.equal(card._pourStartMs, null);
  card._onLive(running({ elapsed: 0.5, water: 0, flow: 0, point: [0.5, 0, 0] }));
  assert.equal(card._pourPts.length, 1);
  assert.equal(card._els.badge.hidden, false, "1.1.0b3: a new run is LIVE with its brew time, before its first flow");
  // The ready and dose phases carry no curve.
  card._onLive(ready());
  assert.deepEqual(card._pourPts, []);
  // The header shows the run's start as a date and time.
  card._onLive(running({ elapsed: 90 }));
  assert.match(card._els.when.textContent, /\d/);
  assert.equal(card._pourStartText(), card._els.when.textContent);
  scenarios++;
}

// 15. The end (D56): done / a discarded run goes back to the history like
//     live_end does after an espresso brew - the list reloads at the newest
//     brew; a lost connection and a discarded run are said once; the guidance
//     is not shown for done. (Kept from T3, adapted to the new elements.)
{
  const card = makeCard();
  card._onLive(running());
  assert.equal(card._pourView(), true);
  card._index = 3;
  card._onLive(done());
  assert.equal(card._pourView(), false, "done: history");
  assert.equal(card._els.pourFinish.hidden, true);
  assert.equal(card._index, 0, "newest first: the new brew on top");
  assert.deepEqual(card.loads, [null], "the list is reloaded");
  card._onLive(done());
  assert.equal(card.loads.length, 1, "done messages that follow do not reload again");
  const c2 = makeCard();
  c2._cache.set("b1", { id: "b1" });
  c2._onLive(running());
  c2._onLive(done());
  assert.equal(c2._cache.has("b1"), false, "a stale cached copy of that brew id is dropped");
  const c3 = makeCard();
  c3._onLive(running());
  c3._onLive(done({ end_reason: "lost" }));
  assert.equal(c3._note, "Ended: scale connection lost.");
  c3._noteTimer && clearTimeout(c3._noteTimer);
  const c4 = makeCard();
  c4._onLive(running());
  c4._onLive(done({ brew_id: null }));
  assert.equal(c4._pourView(), false);
  assert.equal(c4._index, 0);
  assert.equal(c4.loads.length, 1);
  assert.equal(c4._note, "Not saved");
  c4._noteTimer && clearTimeout(c4._noteTimer);
  const c5 = makeCard();
  c5._onLive(running());
  c5._onLive(ready({ discarded: "too_short" }));
  assert.equal(c5._pourView(), false);
  assert.equal(c5._note, "Last brew not saved: too short.");
  c5._noteTimer && clearTimeout(c5._noteTimer);
  const c6 = makeCard();
  arm(c6);
  c6._onLive(ready({ discarded: "low_yield" }));
  assert.match(c6._els.note.textContent, /Last brew not saved: too little water/);
  const c7 = makeCard();
  arm(c7);
  c7._onLive(running());
  assert.equal(c7._pourView(), true);
  c7._onLive(done());
  assert.equal(c7._pourView(), false);
  assert.equal(c7._readyView(), false);
  c7._onLive(ready());
  assert.equal(c7._pourView(), true, "ready again while still prepared");
  assert.equal(c7._els.pourFinish.hidden, true);
  scenarios++;
}

// 16. The clocks run on between messages (never more than 1 s ahead; texts
//     only, the chart waits for the next message) and the server wins at
//     every message; the local clock runs only while pouring.
{
  const card = makeCard();
  card._onLive(running({ elapsed: 12.3, next_in: 17.7 }));
  assert.match(stats(card), /Next pour 0:18 .* Time 0:12/);
  card._pour.recvAt -= 600; // 0.6 s later: 12.9 s, 17.1 s to go
  card._renderPourView(false);
  assert.match(stats(card), /Next pour 0:18 .* Time 0:12/);
  card._pour.recvAt -= 600; // 1.2 s later: capped at 1 s: 13.3 s, 16.7 s
  card._renderPourView(false);
  assert.match(stats(card), /Next pour 0:17 .* Time 0:13/);
  card._pour.recvAt -= 10000; // a long gap: still 1 s only
  card._renderPourView(false);
  assert.match(stats(card), /Time 0:13/);
  card._onLive(running({ elapsed: 12.3, next_in: 17.7 }));
  assert.match(stats(card), /Time 0:12/, "the server's value again");
  card._onLive(running({ next_in: 0.4 }));
  card._pour.recvAt -= 900;
  card._renderPourView(false);
  assert.match(stats(card), /Next pour 0:00/, "never below 0:00");
  // The tick redraws the texts, not the chart.
  let charts = 0;
  card._renderChart = () => charts++;
  card._renderPourView(false);
  assert.equal(charts, 0);
  card._renderPourView();
  assert.equal(charts, 1);
  // The markup is written only when it changed (taps and focus are kept).
  const el = card._els.stats;
  let writes = 0;
  Object.defineProperty(el, "innerHTML", { get: () => el._h || "", set: (v) => { writes++; el._h = v; } });
  card._renderPourView(false);
  const n = writes;
  card._renderPourView(false);
  assert.equal(writes, n, "unchanged markup is not written again");
  // The local clock runs only while pouring.
  const c2 = makeCard();
  const n0 = live.size;
  c2._onLive(running());
  assert.equal(live.size, n0 + 1);
  c2._onLive(done());
  assert.equal(live.size, n0, "stopped when the pour is done");
  c2._onLive(running());
  assert.equal(live.size, n0 + 1);
  c2._teardownExpansion = () => {};
  c2._unwatchViewport = () => {};
  c2.disconnectedCallback();
  assert.equal(live.size, n0, "stopped when the card is removed");
  assert.equal(c2._pour, null);
  assert.deepEqual(c2._pourPts, []);
  scenarios++;
}

// 17. "Done": the finish command (no confirmation), the card's target; a pour
//     that has already ended is said calmly, any other error plainly; the
//     button is locked meanwhile; the notes show in the card's note line.
{
  const calls = [];
  const card = makeCard({ calls, config: { device_id: "dev1" } });
  card._onLive(running());
  let release;
  card._hass.callWS = (msg) => {
    calls.push(msg);
    return new Promise((r) => (release = r));
  };
  const p = card._finishPour();
  assert.deepEqual(calls, [{ type: "coffee_assistant/pourover/finish", device_id: "dev1" }]);
  assert.equal(card._els.pourFinish.disabled, true, "locked in flight");
  await card._finishPour();
  assert.equal(calls.length, 1, "a second tap while in flight does nothing");
  release({ entry_id: "e", brew_id: "b1" });
  await p;
  assert.equal(card._els.pourFinish.disabled, false);
  assert.equal(card._els.note.hidden, true);
  const c2 = makeCard({ fail: { code: "pour_not_running", message: "pour_not_running" } });
  c2._onLive(running());
  await c2._finishPour();
  assert.equal(c2._els.note.textContent, "This brew has already ended.");
  assert.equal(c2._els.note.hidden, false);
  assert.equal(c2._els.pourFinish.disabled, false);
  c2._onLive(done());
  assert.equal(c2._pourNote, null, "the note goes with the phase");
  const c3 = makeCard({ fail: { code: "home_assistant_error" } });
  c3._onLive(running());
  await c3._finishPour();
  assert.equal(c3._els.note.textContent, "Could not finish the brew.");
  const c4 = makeCard();
  await c4._finishPour();
  assert.equal(c4._els.note.hidden, true, "no Done outside a pour view");
  // Done takes the Brew switch's place while a run goes on, and gives it back.
  const c5 = makeCard();
  c5._brewSwitchId = null;
  c5._onLive(running());
  assert.equal(c5._els.pourFinish.hidden, false);
  c5._syncBrewSwitch();
  assert.equal(c5._els.brewSwitch.hidden, true, "the switch stays away while Done shows, also on a state update");
  scenarios++;
}

// 18. German: every phase (Bereit, Gießen, Verlauf), the terms Tempo, Ratio,
//     Ziel; the finish note.
{
  const card = makeCard({ language: "de" });
  arm(card);
  card._onLive(ready());
  assert.match(stats(card), /Dosis 15,0 g Rezeptdosis Ziel 225 g 3 Aufgüsse Ratio 1:15 Zielzeit 2:00–2:30/);
  assert.match(text(card._els.pourHist.innerHTML), /Aufguss Start Ziel Soll-Tempo/);
  assert.match(text(card._els.pourHist.innerHTML), /3 · Ende 1:00 225 g 9–10 g\/s/);
  assert.match(text(card._els.legend.innerHTML), /Tempo \(g\/s\) Gewicht \(g\) Ziel \(g\) Soll-Tempo \(g\/s\)/);
  assert.match(text(card._els.detail.innerHTML), /Test bean · Mahlgrad 14 · Dosis 15,0 g \(Rezeptdosis\) · Ratio 1:15 · 93 °C/);
  assert.equal(card._els.when.textContent, "Waagen-Timer starten oder Bezug einschalten"); // ADR 0065
  card._onLive(dosePhase());
  card._onLive(at(41, { water: 82, flow: 11.8 }));
  assert.match(stats(card), /Gegossen 82 g noch 8 g 8 g hinter Plan Ziel/);
  assert.doesNotMatch(stats(card), /holt auf|gleicht aus/);
  assert.match(stats(card), /Ziel 90 g Nächster Aufguss 0:19 ab 1:00/);
  assert.match(stats(card), /Zeit 0:41/);
  assert.equal(card._els.pourFinishText.textContent, "Fertig");
  assert.match(card._els.pourNo.innerHTML, /Aufguss<\/span><span class="pv-segs" role="img" aria-label="Aufguss 2 von 3"/);
  card._onLive(at(44, { water: 97, flow: 0 }));
  assert.match(stats(card), /Nächstes Ziel 225 g Aufguss 3 · ab 1:00/);
  assert.match(stats(card), /Gegossen 97 g Ziel erreicht/);
  card._onLive(at(85, { pour: 3, next_in: null, water: 233, flow: 0 }));
  assert.match(stats(card), /Durchlaufen lassen 0:35 bis Zielzeit/);
  assert.match(stats(card), /Endstand/);
  assert.match(stats(card), /\+8 g zum Ziel/);
  card._onLive(ready({ discarded: "too_short" }));
  assert.match(card._els.note.textContent, /Letzter Bezug nicht gespeichert: zu kurz/);
  // The stored brew, German.
  const h = makeCard({ language: "de" });
  h._brews = [POUR_BREW({ duration: 101 })];
  h._renderContent();
  assert.match(stats(h), /Dosis 15,0 g Wasser 231,0 g Ziel 225 g · \+6 g Ratio 1:15,4 Zeit 1:41/);
  assert.equal(h._els.pourHist.hidden, true, "1.1.0b3: no target time chip (Zu früh / Zu spät / In der Zielzeit)");
  assert.doesNotMatch(h._els.stats.innerHTML, /Zu früh|Zu spät|In der Zielzeit/);
  const c2 = makeCard({ language: "de", fail: { code: "pour_not_running" } });
  c2._onLive(running());
  await c2._finishPour();
  assert.equal(c2._els.note.textContent, "Dieser Bezug ist schon beendet.");
  scenarios++;
}

// 19. Strings: every pv_ key exists in English and German (and the other way
//     round), the texts with {placeholders} have the same ones in both.
{
  const src = fs.readFileSync(CARD, "utf8");
  const block = (name, next) => src.slice(src.indexOf(`  ${name}: {`), next ? src.indexOf(`  ${next}: {`) : src.indexOf("\n};", src.indexOf(`  ${name}: {`)));
  const en = block("en", "de");
  const de = block("de", null);
  const keys = (b) => new Map([...b.matchAll(/^\s{4}((?:pv_|title)[a-z_]*): "((?:[^"\\]|\\.)*)"/gm)].map((m) => [m[1], m[2]]));
  const ke = keys(en);
  const kd = keys(de);
  assert.ok(ke.size > 50, "found the strings");
  assert.deepEqual([...ke.keys()].sort(), [...kd.keys()].sort());
  for (const [k, v] of ke) {
    const ph = (s) => (s.match(/\{[a-z]+\}/g) || []).sort().join();
    assert.equal(ph(v), ph(kd.get(k)), `${k}: placeholders`);
  }
  // Every key used in the code exists.
  const used = new Set([...src.matchAll(/["'`](pv_[a-z_]+)["'`]/g)].map((m) => m[1]));
  for (const k of used) assert.ok(ke.has(k), `used key ${k}`);
  // No unused pv_ key is left behind (dynamic ones: discard, end reasons).
  const dynamic = /^pv_(discard_.*|end_.*)$/;
  for (const k of ke.keys()) if (k.startsWith("pv_")) assert.ok(used.has(k) || dynamic.test(k), `unused key ${k}`);
  // The terms: "Tempo" (not "Fluss") in the German pour-over texts, "Ratio", "Ziel".
  for (const [k, v] of kd) if (k.startsWith("pv_")) assert.doesNotMatch(v, /Fluss|Verhältnis/, k);
  assert.equal(kd.get("pv_flow"), "Tempo");
  assert.equal(kd.get("pv_ratio"), "Ratio");
  assert.equal(kd.get("pv_target"), "Ziel");
  scenarios++;
}

// 20. The expansion (expand_when_active) counts the guidance as active: a
//     pouring run, the countdown, and the ready view while "Prepare brew" is
//     on - not a merely chosen recipe, not a weighed dose alone (F2-5), not
//     done; the basic-mode hint
//     (about the espresso auto-stop) stays away from the guidance.
{
  const card = makeCard();
  assert.equal(card._isActive(), false);
  card._onLive(ready());
  assert.equal(card._isActive(), false, "recipe chosen only");
  arm(card);
  assert.equal(card._isActive(), true, "pour-over ready view, like the espresso one");
  card._onLive({ type: "live_ready", ready: false });
  assert.equal(card._isActive(), false);
  card._onLive(dosePhase());
  assert.equal(card._isActive(), false, "a weighed dose alone: not active, like at an espresso");
  card._onLive(dosePhase({ countdown: true, countdown_left: 4, countdown_total: 5 }));
  assert.equal(card._isActive(), true, "the countdown");
  card._onLive(running());
  assert.equal(card._isActive(), true);
  card._onLive(done());
  assert.equal(card._isActive(), false);
  arm(card, { basic_mode: true });
  card._onLive(ready());
  card._syncBasicHint();
  assert.equal(card._els.basicHint.hidden, true, "no espresso hint over the guidance");
  card._onLive({ type: "live_pour", entry_id: "e", phase: "idle" });
  card._syncBasicHint();
  assert.equal(card._els.basicHint.hidden, false, "and back with the espresso view");
  scenarios++;
}

// 21. Theme tokens only: the guidance's CSS (the figures, the panels, the
//     legend keys, the segments, the chip, the table) has no literal colours
//     and uses only tokens every theme sets (surfaces by color-mix); no
//     card-mod; the chart markup carries tokens only; status is never colour
//     alone (symbol and words).
{
  const src = fs.readFileSync(CARD, "utf8");
  const from = src.indexOf("/* Pour-over guidance (1.1.0): the espresso live frame");
  const to = src.indexOf(".hidden { display: none !important; }", from);
  assert.ok(from > 0 && to > from);
  const css = src.slice(from, to) + src.split("\n").filter((l) => /^\s*\.(legend\.pv|head-row \.pour-finish|stats\.pv|stats\.live \.stat\.big \.value\.(pv-hot|txt))/.test(l)).join("\n");
  assert.ok(css.length > 4000, "found the guidance rules");
  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/);
  assert.doesNotMatch(css, /input-fill-color|mdc-text-field-fill-color|card-mod/);
  const allowed = ["--primary-text-color", "--secondary-text-color", "--primary-color", "--warning-color", "--success-color", "--accent-color", "--card-background-color", "--secondary-background-color", "--divider-color"];
  const used = new Set([...css.matchAll(/var\((--[a-z-]+)/g)].map((m) => m[1]));
  for (const k of used) assert.ok(allowed.includes(k), `token ${k}`);
  assert.match(css, /color-mix\(in srgb, var\(--primary-color\)/);
  // The chart: tokens only (no literal colour in the markup).
  const card = makeCard({ realChart: true });
  card._onLive(at(41, { water: 60, flow: 8 }));
  const svg = svgOf(card);
  assert.doesNotMatch(svg, /#[0-9a-fA-F]{3,8}["']|rgba?\(|hsla?\(|fill="(red|green|blue|black|white)"/);
  for (const m of svg.matchAll(/var\((--[a-z-]+)/g)) assert.ok(allowed.includes(m[1]) || m[1] === "--ha-card-background", `chart token ${m[1]}`);
  // The markup of the figures and panels sets only widths inline.
  assert.doesNotMatch(card._els.stats.innerHTML, /style="[^"]*(#|rgb|color)/);
  // The countdown's chart (1.1.0b3): the tint is a colour-mix of a Theme token.
  card._onLive(ready({ countdown: true, countdown_left: 3.2, countdown_total: 5 }));
  const cdSvg = svgOf(card);
  assert.match(cdSvg, /data-role="countdown"[^>]*fill="color-mix\(in srgb, var\(--primary-text-color\) 14%, transparent\)"/);
  assert.doesNotMatch(cdSvg, /#[0-9a-fA-F]{3,8}["']|rgba?\(|hsla?\(/);
  // Status carries words / numbers, not colour alone: the shortfall is a sentence.
  card._onLive(running({ elapsed: 4, water: 0, flow: 0, point: [4, 0, 0] }));
  assert.match(stats(card), /behind plan/);
  scenarios++;
}

// 22. Narrow cards: figures in two columns that wrap, pace and action
//     (pace and action panels are gone, 1.1.0b3), the legend wrapping, nothing wider than the card (rules
//     present; the measured render is in the T3c report).
{
  const src = fs.readFileSync(CARD, "utf8");
  assert.match(src, /@container \(max-width: 528px\) \{\s*\.stats\.pv \{ grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/);
  assert.match(src, /\.pv-note1, \.pv-plan \{ white-space: normal; \}/);
  assert.match(src, /\.legend\.pv \{ flex-wrap: wrap;/);
  scenarios++;
}

// 23. The pour state is also tolerated incomplete (an older/odd message):
//     nothing throws, the card shows what it has.
{
  const card = makeCard({ realChart: true });
  card._onLive({ type: "live_pour", entry_id: "e", phase: "running" });
  assert.equal(card._pourView(), true);
  assert.equal(card._els.stats.innerHTML, "");
  assert.equal(svgOf(card), "", "no pours: nothing to draw");
  card._onLive({ type: "live_pour", entry_id: "e", phase: "done" });
  assert.equal(card._pourView(), false);
  arm(card);
  card._onLive({ type: "live_pour", entry_id: "e", phase: "ready", steps: [] });
  assert.equal(card._pourView(), true);
  assert.equal(card._els.pourHist.innerHTML, "");
  card._onLive({ type: "live_pour", entry_id: "e", phase: "running", steps: STEPS_READY, pour: 9, water: "x", flow: "y", elapsed: null, next_in: "z" });
  assert.ok(stats(card).length > 0, "a pour number beyond the list, odd values");
  card._onLive({ type: "live_pour", entry_id: "e", phase: "running", steps: [{ n: 1, start: "a", target: null }], pour: 1 });
  assert.ok(svgOf(card).startsWith("<svg"));
  scenarios++;
}

// 24. T12: a pour-over that begins (countdown, running) ends a replay and the
//     guidance shows, like a real espresso brew does; ready/done leave it.
{
  const card = makeCard();
  arm(card);
  card._onLive(ready());
  assert.equal(card._pourView(), true);
  card._live = { replay: true, source: [], points: [] };
  assert.equal(card._pourView(), false, "a replay is showing");
  card._onLive(ready({ weight: 0 }));
  assert.ok(card._live && card._live.replay, "ready does not end the replay");
  card._onLive(dosePhase({ weight: 15 }));
  assert.ok(card._live && card._live.replay, "a weighed dose alone does not end the replay (F2-5)");
  card._onLive(dosePhase({ weight: 15, countdown: true, countdown_left: 4, countdown_total: 5 }));
  assert.equal(card._live, null, "the countdown ends the replay");
  assert.equal(card._pourView(), true);
  assert.match(text(card._els.detail.innerHTML), /Dose 15[.,]0 g/);
  card._live = { replay: true, source: [], points: [] };
  card._onLive(running());
  assert.equal(card._live, null, "running ends the replay");
  assert.match(stats(card), /Poured 38 g/);
  scenarios++;
}

// F1-2 (D131): the reference dose is named by its source: a recipe's ("recipe
// dose"), the Dose number; the middle of the range is no dose to name (the
// backend says dose_missing then), without a source field and without a
// recipe the neutral "reference dose" (never "recipe dose").
{
  const card = makeCard();
  arm(card);
  card._onLive(ready({ recipe: null }));
  assert.match(stats(card), /Dose 15[.,]0 g reference dose/);
  assert.doesNotMatch(stats(card), /recipe dose/);
  assert.match(text(card._els.detail.innerHTML), /Dose 15[.,]0 g \(reference dose\)/);
  // With the source named by the integration.
  card._onLive(ready({ recipe: null, ref_dose_source: "setting" }));
  assert.match(stats(card), /Dose 15[.,]0 g Dose number/);
  card._onLive(ready({ recipe: null, ref_dose_source: "range", weight: 90 }));
  assert.match(stats(card), /reference dose/);
  // A recipe: as before.
  card._onLive(ready({ ref_dose_source: "recipe", weight: 90 }));
  assert.match(stats(card), /recipe dose/);
  scenarios++;
}

// ---- Fix round 2 (card): F2-3 ... T2-7, D120, D122. Run against another card
// file with CARD_JS=... and RED=1 to list which of these fail there.
const failedR2 = [];
function r2(name, fn) {
  try {
    fn();
    scenarios++;
  } catch (err) {
    if (!process.env.RED) throw err;
    failedR2.push(name);
  }
}
const textsOf = (svg, role) => [...svg.matchAll(new RegExp(`<text x="([\\d.]+)" y="([\\d.]+)"[^>]*data-role="${role}"[^>]*>([^<]*)<`, "g"))].map((m) => ({ x: +m[1], y: +m[2], t: m[3] }));

// F2-3 (T4b): in phase dose (a dose is weighed) and counting down (the start
// came with the timer or the Brew switch) nothing is poured yet: the figure stays at 0 whatever the
// weight does (no provisional water; armed / dose_source "measured" are gone).
r2("F2-3", () => {
  const card = makeCard();
  for (const w of [30.4, 15.3, 12.4, 40, 27.6]) {
    card._onLive(dosePhase({ weight: w, dose: 15, countdown: true, countdown_left: 3, countdown_total: 5 }));
    assert.match(stats(card), /Poured 0 g/);
  }
  // The weighed dose shows as the dose (no "recipe dose" note).
  card._onLive(dosePhase({ weight: 15.2, dose: 15.2, countdown: true, countdown_left: 3, countdown_total: 5 }));
  assert.match(text(card._els.detail.innerHTML), /Dose 15[.,]2 g/);
  assert.doesNotMatch(text(card._els.detail.innerHTML), /recipe dose/);
  // The confirmed run starts at its own water.
  card._onLive(at(2.6, { water: 12.6, flow: 6, point: [2.6, 12.6, 6] }));
  assert.match(stats(card), /Poured 13 g/);
});

// F2-4: a pause in the last pour ends nothing before the final target (rounded)
// is reached.
r2("F2-4", () => {
  const card = makeCard();
  card._onLive(at(80, { pour: 3, next_in: null, water: 151, flow: 0 }));
  assert.match(stats(card), /Poured 151 g 74 g to go/);
  assert.doesNotMatch(stats(card), /Final weight|Let it drain/);
  card._onLive(at(80, { pour: 3, next_in: null, water: 224.6, flow: 0 }));
  assert.doesNotMatch(stats(card), /to go/, "224.6 rounds to 225");
  assert.match(stats(card), /Final weight/);
  // A pour that is not the last still ends with the pause.
  card._onLive(at(10, { water: 30, flow: 0 }));
  assert.match(stats(card), /Next target 90 g/);
});

// F2-6: after the end of the target time the time since then, calmly, in both languages.
r2("F2-6", () => {
  const card = makeCard();
  card._onLive(at(160, { next_in: null, flow: 0, water: 230 }));
  assert.match(stats(card), /Let it drain \+0:10 over the target time/);
  const de = makeCard({ language: "de" });
  de._onLive(at(160, { next_in: null, flow: 0, water: 230 }));
  assert.match(stats(de), /Durchlaufen lassen \+0:10 über der Zielzeit/);
  assert.doesNotMatch(stats(de), /Zielzeit läuft/);
  de._onLive(at(140, { next_in: null, flow: 0, water: 230 }));
  assert.match(stats(de), /Durchlaufen lassen 0:10 Zielzeit läuft/);
});

// D122 / F3-1 (removed in 1.1.0b3, decision 0063): the pace verdict and its
// holding after the target are gone with the pace field; what the figures say
// after the target does not depend on any verdict (the words are not there).
r2("D122", () => {
  const card = makeCard();
  card._onLive(at(70, { pour: 3, next_in: null, water: 200, flow: 11, flow_state: "fast" }));
  card._onLive(at(72, { pour: 3, next_in: null, water: 226, flow: 11, flow_state: "fast" }));
  assert.match(stats(card), /Poured 226 g Target reached/);
  card._onLive(at(73, { pour: 3, next_in: null, water: 230, flow: 11 }));
  assert.match(stats(card), /Poured 230 g Target reached/);
  assert.doesNotMatch(stats(card), /Too fast|catching up/);
  assert.equal(card._pourTempo, undefined);
});

// F2-5 (card): the first running message's profile is the curve from t0; the
// later points are appended once, without duplicates.
r2("F2-5", () => {
  const card = makeCard();
  card._onLive(dosePhase({ weight: 30, dose: 15 }));
  const prof = curve(2.5, () => 6);
  card._onLive(running({ elapsed: 2.5, water: 15, flow: 6, point: prof[prof.length - 1], profile: prof }));
  assert.equal(card._pourPts[0][0], 0, "starts at t0");
  assert.equal(card._pourPts.length, prof.length);
  card._onLive(running({ elapsed: 3, water: 18, flow: 6, point: [3, 18, 6] }));
  card._onLive(running({ elapsed: 3, water: 18, flow: 6, point: [3, 18, 6] }));
  card._onLive(running({ elapsed: 3.5, water: 21, flow: 6, point: [3.5, 21, 6] }));
  const ts = card._pourPts.map((q) => q[0]);
  assert.deepEqual(ts, [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5]);
  // A later message that carries the profile again replaces, nothing doubles.
  const longer = curve(4, () => 6);
  card._onLive(running({ elapsed: 4, water: 24, flow: 6, point: longer[longer.length - 1], profile: longer }));
  assert.equal(card._pourPts.length, longer.length);
});

// T2-3: thinning like the backend: past 800 points every other goes and the
// step doubles; a 1 h run keeps an even spacing.
r2("T2-3", () => {
  const card = makeCard();
  card._onLive(running({ elapsed: 0, water: 0, flow: 0, point: [0, 0, 0], profile: [[0, 0, 0]] }));
  for (let t = 0.5; t <= 3600; t += 0.5) card._addPourPoint([t, t / 10, 1]);
  const pts = card._pourPts;
  assert.ok(pts.length <= 800 && pts.length > 300, `points ${pts.length}`);
  const gaps = pts.slice(1, -1).map((q, i) => q[0] - pts[i][0]);
  const med = [...gaps].sort((a, b) => a - b)[gaps.length >> 1];
  assert.equal(med, 8, "the step doubled four times: 8 s");
  assert.ok(gaps.filter((g) => g !== med).length <= 6 && Math.max(...gaps) <= 1.5 * med, "even spacing (the backend's one off-grid point aside)");
  assert.ok(gaps[0] <= 12, `first gap ${gaps[0]}`);
  assert.ok(pts[pts.length - 1][0] > 3595, "ends at the newest point");
});

// T2-4: time ticks scale with the run, never overlap.
r2("T2-4", () => {
  const card = makeCard({ realChart: true });
  card._width = 600;
  const pts = [];
  for (let t = 0; t <= 3600; t += 8) pts.push([t, Math.min(225, t), 1]);
  card._onLive(running({ elapsed: 3600, water: 225, pour: 3, flow: 0, point: pts[pts.length - 1], profile: pts, next_in: null }));
  const svg = svgOf(card);
  const ticks = frameOf(svg).time.map((t) => ({ x: t.x, t: t.text, v: t.t }));
  // (Shared time axis: at most 9 intervals, only whole-second labels; past 60 s steps only multiples of 60.)
  assert.ok(ticks.length >= 3 && ticks.length <= 10, `ticks ${ticks.length}`);
  for (let i = 1; i < ticks.length; i++) assert.ok(ticks[i].x - ticks[i - 1].x >= 40, `ticks ${ticks[i - 1].t} / ${ticks[i].t}`);
  const tl = (v) => (v < 60 ? `${v}s` : `${Math.floor(v / 60)}:${String(v % 60).padStart(2, "0")}`);
  for (const t of ticks) assert.equal(t.t, tl(t.v));
  assert.equal((ticks[1].v - ticks[0].v) % 60, 0, "past one minute the steps are whole minutes");
  // The short run keeps its 30 s ticks.
  const c2 = makeCard({ realChart: true });
  c2._onLive(at(33, { water: 46, flow: 0 }));
  const t2 = frameOf(svgOf(c2)).time.map((t) => t.text);
  assert.deepEqual(t2.slice(0, 3), ["0s", "30s", "1:00"]);
});

// T2-6: the now-line stands at the running clock, the curve ends at the last point.
r2("T2-6", () => {
  const card = makeCard({ realChart: true });
  card._onLive(at(10, { water: 75, flow: 7.5 }));
  card._pour.recvAt = performance.now() - 5000;
  const spec = card._pourChartSpec();
  assert.ok(spec.now[0] >= 14.9 && spec.now[0] <= 16, `clock ${spec.now[0]}`);
  card._renderChart = Card.prototype._renderChart;
  const svg = Card.pourChart.svg(spec, 600, 300, card._pourChartLabels(), (v, d) => v.toFixed(d));
  const line = /data-role="now" x1="([\d.]+)"/.exec(svg);
  const dot = /<circle cx="([\d.]+)"/.exec(svg);
  assert.ok(line && dot && +line[1] - +dot[1] > 10, "the line is right of the curve end");
  const wp = /data-role="weight" d="M[^"]*?([\d.]+),[\d.]+"/.exec(svg);
  assert.ok(wp && Math.abs(+wp[1] - +dot[1]) < 1.5, "the curve ends at the marker");
});

// T2-7: 280 px: the zone is named by its range in the strip above the plot, clear of the target weights;
// the detail line gives way (the recipe-dose note is its own element).
r2("T2-7", () => {
  const card = makeCard({ realChart: true });
  card._width = 236;
  arm(card);
  card._onLive(ready());
  const svg = svgOf(card);
  const z = textsOf(svg, "zone-label");
  assert.equal(z.length, 1);
  assert.equal(z[0].t, "2:00–2:30");
  assert.equal(z[0].y, 16);
  const weights = [...svg.matchAll(/<text x="([\d.]+)" y="([\d.]+)"[^>]*>(\d+ g)</g)].map((m) => +m[2]);
  assert.ok(weights.every((y) => Math.abs(y - z[0].y) > 14), "target weights clear of the zone name");
  assert.match(card._els.detail.innerHTML, /<span class="dose-src"> \(recipe dose\)<\/span>/);
});

// T4b (ADR 0065): the hint before the pour says how the run starts - the
// scale's timer or the Brew switch - in the ready and in the dose phase, in
// both languages; the old tare / pour hints are gone.
r2("T4b hint", () => {
  const card = makeCard();
  arm(card);
  card._onLive(ready());
  assert.equal(card._els.when.textContent, "Start the scale's timer or turn on the Brew switch");
  const off = makeCard();
  arm(off);
  off._onLive(dosePhase({ weight: 15.2, dose: 15 }));
  assert.equal(off._els.when.textContent, "Start the scale's timer or turn on the Brew switch");
  off._onLive(dosePhase({ weight: 0.1, dose: 15 }));
  assert.equal(off._els.when.textContent, "Start the scale's timer or turn on the Brew switch", "after a tare: the same");
  const de = makeCard({ language: "de" });
  arm(de);
  de._onLive(ready());
  assert.equal(de._els.when.textContent, "Waagen-Timer starten oder Bezug einschalten");
  assert.equal(Card.prototype._pourHint.call({ _t: (k) => k }), "pv_hint_start");
  for (const k of ["pv_hint_prepared", "pv_hint_filter", "pv_hint_tare", "pv_hint_pour", "pv_dose_range", "pv_dose_range_ref"]) {
    assert.equal(Card.prototype._t.call({ _hass: { language: "en" } }, k), undefined, `${k} is gone`);
  }
});
// F3-2 (1.1.0b2): the server's pour_end (a pause up to 3 g below the final
// target) ends the pouring. (F3-1, "no too slow held past the target", is gone
// with the pace verdict, 1.1.0b3.)
{
  const card = makeCard();
  card._onLive(at(90, { pour: 3, water: 222, flow: 0 }));
  assert.match(stats(card), /3 g to go/);
  card._onLive(at(90, { pour: 3, water: 222, flow: 0, pour_end: true }));
  assert.match(stats(card), /Final weight/);
  assert.doesNotMatch(stats(card), /3 g to go/);
  scenarios++;
}

// 27. The countdown before the brew time (1.1.0b3, decision 0063, backend
//     D202): in phase ready / dose with countdown true the card shows the live
//     layout (not the ready table), the chart gets an empty phase before 0:00
//     (the time axis starts at minus the countdown) with the seconds left; the
//     clock runs on between messages (never more than 1 s); the figures say
//     the time as minus and the first pour as the next one; no LIVE, no Done;
//     the card follows the backend (F2-5): a weight that rises in the
//     countdown (a pour, or the knock of the timer key) does not hide it, only
//     the backend's end does; the end (running, no water) is LIVE.
{
  const cd = (left, o = {}) => ready({ countdown: true, countdown_left: left, countdown_total: 5, ...o });
  const card = makeCard({ realChart: true });
  arm(card);
  card._onLive(cd(3.2));
  assert.equal(card._pourView(), true);
  assert.equal(card._els.pourHist.hidden, true, "no ready table while the countdown runs");
  assert.equal(card._els.badge.hidden, true, "no LIVE before the brew time");
  assert.equal(card._els.pourFinish.hidden, true);
  assert.match(stats(card), /Poured 0 g 45 g to go Target 45 g Next pour 0:04 from 0:00 Time −0:04 Countdown/);
  assert.match(card._els.stats.innerHTML, /pv-hot/, "the first pour is due: highlighted");
  assert.equal(card._els.when.textContent, "Ready – brew starts soon", "a state text, not the tare hint (F1-7)");
  assert.doesNotMatch(card._els.stats.innerHTML, /on plan/, "no plan verdict while counting down");
  const deCd = makeCard({ language: "de" });
  arm(deCd);
  deCd._onLive(cd(3.2));
  assert.equal(deCd._els.when.textContent, "Bereit – Bezug startet gleich");
  assert.doesNotMatch(deCd._els.stats.innerHTML, /im Plan/);
  const spec = card._pourChartSpec();
  assert.equal(spec.mode, "live");
  assert.equal(spec.pre, 5);
  assert.ok(Math.abs(spec.preLeft - 3.2) < 0.05);
  assert.deepEqual(spec.pts, []);
  assert.ok(Math.abs(spec.now[0] + 3.2) < 0.05, "the line stands at minus the seconds left");
  let svg = svgOf(card);
  assert.match(svg, /data-role="countdown"/);
  assert.match(svg, /data-role="countdown-left"[^>]*>4 s</, "whole seconds, rounded up");
  assert.match(svg, /data-role="now"/);
  assert.match(svg, /data-role="zone"/, "the target time zone stays");
  // The axis: 0 is where the brew time begins, the countdown lies left of it.
  const ax = Card.pourChart.axes(spec);
  assert.equal(ax.tMin, -5);
  const x0 = frameOf(svg).time.find((t) => t.text === "0s").x;
  const xr = +/data-role="countdown" x="([\d.]+)" y="[\d.]+" width="([\d.]+)"/.exec(svg)[1];
  assert.ok(Math.abs(xr + +/data-role="countdown" x="[\d.]+" y="[\d.]+" width="([\d.]+)"/.exec(svg)[1] - x0) < 0.1, "the empty phase ends at 0 s");
  // Without a countdown the axis starts at 0 and nothing of it is drawn.
  card._onLive(ready());
  assert.equal(Card.pourChart.axes(card._pourChartSpec()).tMin, 0);
  assert.doesNotMatch(svgOf(card), /data-role="countdown"/);
  assert.equal(card._els.pourHist.hidden, false, "the ready table is back");
  // The clock runs on between messages, but never more than 1 s.
  card._onLive(cd(3.2));
  card._pour.recvAt -= 600;
  assert.equal(card._pourCountdown().left.toFixed(1), "2.6");
  card._pour.recvAt -= 10000;
  assert.equal(card._pourCountdown().left.toFixed(1), "2.2");
  card._renderPourView(true);
  assert.match(stats(card), /Time −0:03/);
  assert.equal(card._pourClock != null, true, "the clock ticks during the countdown");
  card._onLive(cd(0.1));
  card._pour.recvAt -= 900;
  assert.equal(card._pourCountdown().left, 0, "never below 0");
  card._renderPourView(true);
  assert.match(svgOf(card), /data-role="countdown-left"[^>]*>0 s</);
  // The backend keeps the countdown at 0 while it judges a pour that began
  // at its end (D260): the live layout stays, no ready table, no "-0:00".
  card._onLive(cd(0));
  assert.equal(card._pourCountdown().left, 0);
  card._pour.recvAt -= 5000;
  assert.equal(card._pourCountdown().left, 0, "the run-on clock never goes below 0");
  assert.equal(card._els.pourHist.hidden, true, "countdown at 0: no jump to the ready table");
  assert.notEqual(card._pourChartSpec().mode, "ready", "the live chart, not the ready one");
  card._renderPourView(true);
  assert.match(stats(card), /Time 0:00/);
  assert.doesNotMatch(stats(card), /−0:00|-0:00/);
  assert.match(svgOf(card), /data-role="countdown-left"[^>]*>0 s</);
  // A weight that rises in the countdown does not hide it: the backend starts
  // the run only for a rise that holds, so a spike (the key press) must not
  // make the countdown flicker away. The backend's end does.
  const c2 = makeCard({ realChart: true });
  arm(c2);
  c2._onLive(cd(4, { weight: 0 }));
  c2._onLive(cd(3.5, { weight: 1.2 }));
  assert.notEqual(c2._pourCountdown(), null, "1.2 g is noise");
  c2._onLive(cd(3.2, { weight: 6 }));
  assert.notEqual(c2._pourCountdown(), null, "a rise alone does not end the countdown");
  c2._onLive(cd(3.0, { weight: 40 }));
  c2._onLive(cd(2.8, { weight: 0 }));
  assert.notEqual(c2._pourCountdown(), null, "a spike that went back: the countdown stays");
  assert.match(svgOf(c2), /data-role="countdown"/);
  assert.equal(c2._pourChartSpec().mode, "live");
  assert.equal(c2._els.pourHist.hidden, true, "the live layout, not the ready table");
  c2._onLive({ ...cd(null), phase: "running", countdown: false, countdown_left: null, countdown_total: null, weight: 6 });
  assert.equal(c2._pourCountdown(), null, "the backend started the run: no countdown");
  // A scale that already carries a dose (15 g) is no pouring: relative to the lowest.
  const c3 = makeCard({ realChart: true });
  c3._onLive(cd(4, { weight: 15.2 }));
  c3._onLive(cd(3.7, { weight: 15.3 }));
  assert.notEqual(c3._pourCountdown(), null);
  // A tare during the countdown lowers the base.
  c3._onLive(cd(3.2, { weight: 0 }));
  c3._onLive(cd(2.9, { weight: 0.1 }));
  assert.notEqual(c3._pourCountdown(), null);
  // Incomplete messages never break it: no total, no left, no weight, not boolean true.
  for (const o of [{ countdown_total: null }, { countdown_left: null }, { weight: null }, { countdown: "yes" }, { countdown_total: 0 }]) {
    const c = makeCard({ realChart: true });
    c._onLive(cd(2, o));
    assert.doesNotThrow(() => c._renderPourView(true));
  }
  // Dose phase: the same view; an old backend (no countdown fields): none.
  const c4 = makeCard({ realChart: true });
  arm(c4);
  c4._onLive(dosePhase({ countdown: true, countdown_left: 2, countdown_total: 5 }));
  assert.match(svgOf(c4), /data-role="countdown-left"[^>]*>2 s</);
  assert.equal(c4._pourCountdown().total, 5);
  c4._onLive(dosePhase());
  assert.equal(c4._pourCountdown(), null);
  // German.
  const de = makeCard({ language: "de", realChart: true });
  arm(de);
  de._onLive(cd(3.2));
  assert.match(stats(de), /Zeit −0:04 Countdown/);
  assert.match(stats(de), /Nächster Aufguss 0:04 ab 0:00/);
  scenarios++;
}

// 28. The end of the countdown (backend D211): phase running from 0:00 without
//     water. LIVE and Done are there at once (the brew time runs); no first
//     water is waited for (_pourSeen empty); actual_start null on the first
//     step and profile [] (the first running message) break nothing; the chart
//     shows the plan running and the weight at 0 (the shortfall); a late first
//     pour shows up as it comes; a run that ended without water (phase ready,
//     discarded null) goes back to the history without a note.
{
  const card = makeCard({ realChart: true });
  arm(card);
  card._onLive(ready({ countdown: true, countdown_left: 0.2, countdown_total: 5 }));
  const first = running({
    elapsed: 0, water: 0, flow: 0, pour: 1, next_in: 30, point: [0, 0, 0], profile: [], countdown: false, countdown_left: null, countdown_total: null,
    steps: STEPS_READY.map((s, i) => ({ ...s, state: i ? "pending" : "current", actual_start: null, end_weight: null, flow_mean: null })),
  });
  card._onLive(first);
  assert.equal(card._pourCountdown(), null);
  assert.equal(card._els.badge.hidden, false, "LIVE at the end of the countdown");
  assert.equal(card._els.pourFinish.hidden, false);
  assert.deepEqual(card._pourSeen, {}, "no water seen yet, and nothing waits for it");
  let svg = svgOf(card);
  assert.doesNotMatch(svg, /data-role="countdown"/);
  assert.match(svg, /data-role="now"/);
  assert.match(svg, /data-role="now-weight"[^>]*>0 g</);
  assert.match(stats(card), /Poured 0 g 45 g to go on plan/);
  // 12 s on, still no water: the plan has run away, the shortfall says so.
  const idle = (t) => running({
    elapsed: t, water: 0, flow: 0, pour: 1, next_in: 30 - t, point: [t, 0, 0],
    steps: STEPS_READY.map((s, i) => ({ ...s, state: i ? "pending" : "current", actual_start: null, end_weight: null, flow_mean: null })),
  });
  for (let t = 0.5; t <= 12; t += 0.5) card._onLive(idle(t));
  assert.match(stats(card), /Poured 0 g 45 g to go 45 g behind plan/);
  assert.match(card._els.stats.innerHTML, /pv-plan warn">45 g behind plan</);
  svg = svgOf(card);
  assert.match(svg, /data-role="ramp"/);
  assert.match(svg, /data-role="weight"/, "the flat weight line is drawn (points every 0.5 s)");
  assert.equal(card._els.badge.hidden, false);
  // The water comes late (13 s): the line lifts off, nothing breaks.
  card._onLive(running({ elapsed: 13, water: 8, flow: 7, point: [13, 8, 7], steps: stepsAt(STEPS_READY, 0).map((s, i) => (i ? s : { ...s, actual_start: 12.5 })) }));
  assert.match(stats(card), /Poured 8 g 37 g to go/);
  assert.equal(card._pourSeen[1], 13);
  // The run ends without any water: back to the history, no note, no crash.
  const c2 = makeCard();
  c2._brews = [POUR_BREW()];
  arm(c2);
  c2._onLive(idle(0.5));
  c2._onLive(ready({ discarded: null, brew_id: null, end_reason: "timer" }));
  assert.equal(c2._els.note.textContent === "" || c2._els.note.hidden, true, "no note for a run without water");
  assert.equal(c2._els.pourFinish.hidden, true);
  scenarios++;
}

// T2 (release 1.1.0, ADR 0064 point 4, D300): "no dose, no guidance". The
// backend sends dose_missing (ready phase; a dose-phase message that carries it is read alike) with steps [], total null,
// no countdown, dose null: the card shows the hint (note + state
// line), no figures, no table, no chart, no legend, no countdown, no NaN /
// null - and goes back to the guidance without a reload once a dose is there.
{
  const noDose = (o = {}) => ready({ dose_missing: true, dose: null, total: null, steps: [], countdown: false, ref_dose_source: "range", ref_dose: 18.5, ...o });
  const dosePh = (o = {}) => noDose({ phase: "dose", dose_source: null, ...o });
  const withDose = (o = {}) => ready({ dose_missing: false, ref_dose_source: "setting", ref_dose: 15, ...o });
  const clean = (card, what) => {
    const all = [card._els.stats.innerHTML, card._els.pourHist.innerHTML, card._els.pourNo.innerHTML, card._els.legend.innerHTML, card._els.note.textContent, card._els.detail.innerHTML, card._els.when.textContent, card._chartBox.innerHTML].join("|");
    assert.doesNotMatch(all, /NaN|null|undefined|Infinity/, `${what}: no NaN/null in the markup`);
  };
  for (const [name, mk] of [["ready", noDose], ["dose", dosePh]]) {
    const card = makeCard({ realChart: true });
    card._brews = [ESPRESSO_BREW()];
    arm(card);
    card._onLive(mk());
    assert.equal(card._pourView(), true, `${name}: the pour-over view shows`);
    // The hint: note and state line; no dose figure (the reference is only the middle of the range).
    assert.equal(card._els.note.hidden, false);
    assert.match(card._els.note.textContent, /No dose to guide the pour by\. Weigh the coffee on the scale, or set the dose with the Dose number or in the recipe's dose row/);
    assert.doesNotMatch(card._els.note.textContent, /filter|dripper/i, "one word for where the coffee goes: the scale");
    assert.equal(card._els.when.textContent, "No dose yet");
    assert.doesNotMatch(card._els.detail.innerHTML, /Dose|18\.5/, "no reference dose shown as a dose");
    // No plan: no figures, no table, no segments, no legend, no chart.
    for (const k of ["stats", "legend", "pourHist", "pourNo"]) {
      assert.equal(card._els[k].hidden, true, `${name}: ${k} hidden`);
      assert.equal(card._els[k].innerHTML, "", `${name}: ${k} empty`);
    }
    assert.equal(card._chartBox.hidden, true);
    assert.equal(card._chartBox.innerHTML, "");
    assert.equal(card._pourChartSpec(), null);
    assert.equal(card._pourCountdown(), null, "no countdown without a dose");
    assert.equal(card._pourClock, null, "no clock runs");
    assert.doesNotMatch(card._els.note.textContent, /expected/, "not the out-of-range note");
    clean(card, name);
    // A stale countdown flag cannot start one: the card follows dose_missing.
    card._onLive(mk({ countdown: true, countdown_left: 20, countdown_total: 30 }));
    assert.equal(card._pourCountdown(), null);
    assert.equal(card._pourClock, null);
    assert.equal(card._els.when.textContent, "No dose yet");
    // A dose arrives (weighed / set): the guidance is back, without a reload.
    card._onLive(name === "ready" ? withDose() : dosePhase({ dose_missing: false }));
    assert.equal(card._els.note.hidden || !/No dose to guide/.test(card._els.note.textContent), true, "hint gone");
    for (const k of ["stats", "legend"]) assert.equal(card._els[k].hidden, false, `${name}: ${k} back`);
    assert.equal(card._chartBox.hidden, false);
    assert.match(stats(card), /Dose 15.* Target 225 g/, `${name}: the plan table's figures (a weighed dose shows what the dose number shows)`);
    assert.match(svgOf(card), /data-role="ramp"/, `${name}: the target curve is back`);
    if (name === "ready") {
      assert.equal(card._els.pourHist.hidden, false);
      assert.match(card._els.pourHist.innerHTML, /pv-steps/);
      assert.match(card._els.when.textContent, /Start the scale.s timer or turn on the Brew switch/);
    }
    clean(card, `${name} back`);
    // ... and away again (the dose is cleared): the hint returns.
    card._onLive(mk());
    assert.match(card._els.note.textContent, /No dose to guide/);
    assert.equal(card._chartBox.hidden, true);
    assert.equal(card._els.stats.innerHTML, "");
  }
  // German.
  {
    const card = makeCard({ language: "de", realChart: true });
    arm(card);
    card._onLive(noDose());
    assert.match(card._els.note.textContent, /Keine Dosis, nach der der Aufguss geführt werden kann\. Den Kaffee auf der Waage wiegen oder die Dosis mit der Dosis-Zahl bzw\. in der Dosis-Zeile des Rezepts setzen/);
    assert.equal(card._els.when.textContent, "Noch keine Dosis");
  }
  // Other notes keep their place next to the hint.
  {
    const card = makeCard();
    arm(card);
    card._onLive(noDose({ signal: false }));
    assert.match(card._els.note.textContent, /No scale signal · No dose to guide/);
  }
  // Empty steps / total null never crash a part view, whatever the phase flags say.
  {
    const card = makeCard({ realChart: true });
    arm(card);
    for (const o of [{ dose_missing: undefined }, { dose_missing: false }, { dose_missing: true }]) {
      card._onLive(ready({ steps: [], total: null, ...o }));
      card._renderContent();
      card._renderChart();
      clean(card, `empty steps ${JSON.stringify(o)}`);
      assert.equal(card._pourChartSpec(), null);
      assert.equal(card._els.pourHist.innerHTML, "", "no table with empty values");
    }
    card._onLive(dosePhase({ steps: [], total: null }));
    card._renderContent();
    clean(card, "dose phase empty steps");
    assert.equal(card._chartBox.innerHTML, "");
    assert.equal(card._pourChartSpec(), null);
  }
  scenarios++;
}

// T4b (ADR 0065, D321, D330): the countdown comes with the Brew switch as it
// does with the scale's timer. live_pour carries no start_source (it is the
// Brew switch's attribute); the card follows the countdown flag alone, so a
// message that happens to carry one makes no difference: same state line, same
// chart pre-phase, own clock.
{
  const cdw = (src, left, o = {}) => ready({ countdown: true, countdown_left: left, countdown_total: 5, start_source: src, ...o });
  const views = {};
  for (const src of ["switch", "timer", undefined]) {
    const card = makeCard({ realChart: true });
    arm(card);
    card._onLive(cdw(src, 3.2));
    assert.equal(card._pourView(), true, `${src}: the pour-over view shows`);
    assert.equal(card._pourCountdown().total, 5);
    assert.equal(card._els.when.textContent, "Ready – brew starts soon", `${src}: the state text of the espresso ready view`);
    assert.equal(card._pourClock != null, true, `${src}: the clock ticks`);
    assert.match(svgOf(card), /data-role="countdown"/, `${src}: the countdown in the chart`);
    assert.match(stats(card), /Time −0:04/);
    views[src] = [stats(card), card._els.when.textContent];
    // The run begins when the backend says so, whoever started it.
    card._onLive(running({ elapsed: 0.2, water: 0, flow: 0, point: [0.2, 0, 0], start_source: src }));
    assert.equal(card._pourCountdown(), null);
    assert.equal(card._els.badge.hidden, false, `${src}: LIVE once the brew time runs`);
  }
  assert.deepEqual(views.switch, views.timer, "the same view for both starts");
  // Without a dose the switch's countdown does not show either (the backend refuses the start).
  const nd = makeCard({ realChart: true });
  arm(nd);
  nd._onLive(cdw("switch", 3, { dose_missing: true, steps: [], total: null, ref_dose_source: "range" }));
  assert.equal(nd._pourCountdown(), null);
  assert.equal(nd._els.when.textContent, "No dose yet");
  scenarios++;
}

// T4b: states without the removed fields (armed, dose_hint, dose_source
// "measured" / "remembered") render without an error in every phase, and a
// leftover of the old fields changes nothing.
{
  const cleanAll = (card) => {
    const all = [card._els.stats.innerHTML, card._els.pourHist.innerHTML, card._els.legend.innerHTML, card._els.note.textContent, card._els.detail.innerHTML, card._els.when.textContent, card._chartBox.innerHTML].join("|");
    assert.doesNotMatch(all, /NaN|null|undefined|Infinity/);
  };
  for (const msg of [ready(), dosePhase(), dosePhase({ dose: null, dose_source: null }), ready({ countdown: true, countdown_left: 2, countdown_total: 5 }), running(), done()]) {
    for (const key of ["armed", "dose_hint"]) assert.equal(key in msg, false, `${key} is not in the test messages`);
    const card = makeCard({ realChart: true });
    arm(card);
    assert.doesNotThrow(() => card._onLive(msg));
    assert.doesNotThrow(() => { card._renderContent(); card._renderChart(); });
    cleanAll(card);
    const old = makeCard({ realChart: true });
    arm(old);
    old._onLive({ ...msg, armed: true, dose_hint: "out_of_range", dose_source: msg.dose_source ? "measured" : null });
    assert.equal(old._els.note.hidden, card._els.note.hidden, `${msg.phase}: a leftover of the old fields shows no note`);
    assert.equal(old._els.stats.innerHTML, card._els.stats.innerHTML, `${msg.phase}: nor changes the figures`);
  }
  scenarios++;
}

// R3-7: the chart of the guidance with a weighed dose (phase dose) and "Prepare
// brew" on, no countdown: the ready layout (every ramp, no running curve), like
// the phase ready; with the countdown the live layout with the countdown.
{
  for (const make of [ready, dosePhase]) {
    const card = makeCard({ realChart: true });
    arm(card);
    card._onLive(make({ weight: 15 }));
    const spec = card._pourChartSpec();
    assert.ok(spec, `${make().phase}: the guidance shows a chart`);
    assert.equal(spec.mode, "ready", `${make().phase} without the countdown: the ready layout`);
    assert.deepEqual(spec.pts, []);
    assert.equal(spec.now, undefined);
    card._onLive(make({ weight: 15, countdown: true, countdown_left: 3, countdown_total: 5 }));
    assert.equal(card._pourChartSpec().mode, "live", `${make().phase} with the countdown: the live layout`);
  }
  scenarios++;
}

if (process.env.RED) {
  console.log(`RED: ${failedR2.length} fail: ${failedR2.join(", ")}`);
  process.exit(0);
}

console.log(`card pour live: ${scenarios} scenarios OK`);
