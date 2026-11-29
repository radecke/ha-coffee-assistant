// Node-only test of the brew card's pour-over views (1.1.0, decision 0061,
// T3 + T3b / D56): like espresso, the history shows while nothing is going
// on (also with a pour-over recipe chosen); "Prepare brew" on = the pour-over
// ready view (no history); a recognised dose and the running pour = the
// guidance (target, deviation, countdown, pace against the band, "Done");
// the end goes back to the history with the new brew on top; a stored
// pour-over brew shows its total time against the window and the pours
// planned / actual; the clock texts run on between messages, German, theme
// tokens only. No browser: the markup is read as text.
// Run: node tests/card_pour_live_test.mjs (also run by test_card.py).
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

const here = path.dirname(fileURLToPath(import.meta.url));
const CARD = path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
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

function makeCard({ language = "en", calls = [], fail = null, config = {} } = {}) {
  const card = new Card();
  card._built = true;
  card._syncExpansion = () => {};
  card._afterRender = () => {};
  card._renderChart = () => {};
  card._renderLegend = () => {};
  card._renderLiveStats = () => {};
  card.loads = [];
  card._load = (id) => card.loads.push(id);
  const els = {};
  card._els = new Proxy(els, { get: (t, k) => (t[k] ??= new FakeEl()) });
  card._chartBox = new FakeEl();
  card.setConfig(config);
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
const base = {
  type: "live_pour", entry_id: "e", recipe: "One and Done", temperature: 93, ratio: 15,
  time_window: { min: 120, max: 150 }, ref_dose: 15, weight: 0, signal: true, discarded: null,
};
const ready = (o = {}) => ({ ...base, phase: "ready", dose: null, dose_hint: null, total: 225, steps: STEPS_READY, brew_id: null, ...o });
const scaled = STEPS_READY.map((s) => ({ ...s, target: s.target * 2 }));
const running = (o = {}) => ({
  ...base, phase: "running", dose: 15, dose_known: true, dose_hint: null, total: 225,
  steps: STEPS_READY.map((s, i) => ({ ...s, state: i === 0 ? "current" : "pending", actual_start: i === 0 ? 0 : null, end_weight: null, flow_mean: null })),
  elapsed: 12.3, water: 38, pour: 1, pours: 3, target: 45, deviation: -7, progress: 0.844, pour_start: 0, next_in: 17.7,
  flow: 7.2, flow_state: "ok", flow_min: 5, flow_max: 10, brew_id: null, ...o,
});
const done = (o = {}) => ({
  ...base, phase: "done", dose: 15, dose_known: true, dose_hint: null, total: 225,
  steps: [
    { n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, last: false, state: "done", actual_start: 0, end_weight: 46, flow_mean: 7.1 },
    { n: 2, start: 30, target: 90, flow_min: 5, flow_max: 10, last: false, state: "done", actual_start: 33, end_weight: 92, flow_mean: 6.4 },
    { n: 3, start: 60, target: 225, flow_min: 9, flow_max: 10, last: true, state: "done", actual_start: 61, end_weight: 231, flow_mean: 9.2 },
  ],
  elapsed: 135.4, water: 231, end_reason: "finish", window_state: "within", flow: null, flow_state: null, pours: 3, brew_id: "b1", ...o,
});
// "Prepare brew" on (live_ready) - the ready state of D56.
const arm = (card, o = {}) => card._onLive({ type: "live_ready", ready: true, ...o });
const body = (card) => card._els.pourBody.innerHTML;
const text = (html) => html.replace(/<[^>]*>/g, " ").replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim();
const POUR_BREW = (o = {}) => ({
  id: "p1", start: "2026-11-29T08:00:00+00:00", duration: 135.4, dose: 15, dose_source: "auto", yield: 231, ratio: 15.4,
  bean: "Test bean", recipe: "One and Done", target: null, target_source: null, switch_latency: null,
  method: "pourover", temperature: 93, time_window: { min: 120, max: 150 }, throttle: null, points: 270,
  pours: [
    { n: 1, start: 0, target: 45, actual_start: 0, end_weight: 46, flow_mean: 7.1 },
    { n: 2, start: 30, target: 90, actual_start: 33, end_weight: 92, flow_mean: 6.4 },
    { n: 3, start: 60, target: 225, actual_start: 61, end_weight: 231, flow_mean: 9.2 },
  ], ...o,
});
const ESPRESSO_BREW = () => ({
  id: "e1", start: "2026-11-29T07:00:00+00:00", duration: 28.4, shot_time: 27.9, dose: 18, yield: 36, ratio: 2, bean: "Espresso bean",
  target: 36, target_source: "ratio", metrics: { first_drop: 6.1, peak_flow: 2.4, mean_flow: 1.3 },
});
let scenarios = 0;

// 1. D56 - when the guidance takes the body: a chosen pour-over recipe alone
//    (ready, no dose) leaves the history; "Prepare brew" on = the pour-over
//    ready view and no history; off = the history again; a recognised dose or
//    a running pour = the guidance even without "Prepare brew"; idle gives the
//    espresso view back; an espresso brew (live_start) wins over a pour state.
{
  const card = makeCard();
  card._brews = [POUR_BREW(), ESPRESSO_BREW()];
  card._renderContent();
  assert.equal(card._els.pour.hidden, true);
  assert.equal(card._pourView(), false);
  // Recipe chosen, nothing prepared: the history (browse, delete, replay).
  card._onLive(ready());
  assert.equal(card._pourView(), false, "ready without Prepare brew: history");
  assert.equal(card._els.pour.hidden, true);
  assert.equal(card._els.nav.hidden, false, "the history navigation is there");
  assert.equal(card._navOpen(), true, "browse / delete / replay are reachable");
  assert.equal(card._els.stats.hidden, false);
  // Prepare brew on: the pour-over ready view, no history.
  arm(card);
  assert.equal(card._readyView(), false, "not the espresso ready view");
  assert.equal(card._pourView(), true);
  assert.equal(card._els.pour.hidden, false);
  for (const k of ["stats", "legend", "message", "nav", "pourHist"]) assert.equal(card._els[k].hidden, true, k);
  assert.equal(card._chartBox.hidden, true);
  // Off again: the history.
  card._onLive({ type: "live_ready", ready: false });
  assert.equal(card._pourView(), false);
  assert.equal(card._els.pour.hidden, true);
  assert.equal(card._els.nav.hidden, false);
  // A dose on the scale / the run: the guidance without Prepare brew.
  card._onLive(ready({ phase: "dose", dose: 15, weight: 15 }));
  assert.equal(card._pourView(), true, "dose: guidance");
  card._onLive(running());
  assert.equal(card._pourView(), true, "running: guidance");
  assert.equal(card._ready, false);
  card._onLive({ type: "live_pour", entry_id: "e", phase: "idle" });
  assert.equal(card._pourView(), false);
  assert.equal(card._els.pour.hidden, true, "espresso view restored");
  assert.equal(card._els.message.hidden, true, "the history shows its brews");
  card._onLive({ type: "live_pour", entry_id: "e", phase: "idle" }); // a second idle changes nothing
  // An espresso brew owns the card even over a pour state.
  arm(card);
  card._onLive(ready());
  assert.equal(card._pourView(), true);
  card._onLive({ type: "live_start", start_ts: 0, dose: 18, points: [], weight: 0, flow: 0, elapsed: 0, phase: "brewing" });
  assert.equal(card._pourView(), false, "an espresso brew owns the card");
  assert.equal(card._els.pour.hidden, true);
  // A new subscription (live_idle) drops the old pour state; live_pour brings it back.
  const c2 = makeCard();
  arm(c2);
  c2._onLive(ready());
  c2._onLive({ type: "live_idle" });
  assert.equal(c2._pour, null);
  assert.equal(c2._els.pour.hidden, true);
  c2._onLive(ready());
  assert.equal(c2._pourView(), true);
  // Espresso recipe chosen (no live_pour): the espresso ready view, unchanged.
  const c3 = makeCard();
  arm(c3);
  assert.equal(c3._readyView(), true);
  assert.equal(c3._pourView(), false);
  // Switching the recipe espresso <-> pour-over while prepared.
  c3._onLive(ready());
  assert.equal(c3._readyView(), false, "pour-over recipe: not the espresso ready view");
  assert.equal(c3._pourView(), true);
  c3._onLive({ type: "live_pour", entry_id: "e", phase: "idle" });
  assert.equal(c3._readyView(), true, "back to the espresso ready view");
  assert.equal(c3._pourView(), false);
  scenarios++;
}

// 2. Ready: the steps (recipe values), temperature, ratio, window; no dose
//    yet = hint with the recipe dose; a dose = "recognised" and the scaled
//    targets from the message; dose_hint out_of_range and no signal.
{
  const card = makeCard();
  arm(card);
  card._onLive(ready({ weight: 0.2 }));
  let h = body(card);
  let t = text(h);
  assert.match(t, /One and Done/);
  assert.match(t, /93 °C · 1:15 · 2:00–2:30/);
  assert.match(t, /Add the coffee to the dripper on the scale, or tare and start pouring: then the dose weighed before the tare counts, else the recipe dose \(15 g\)/);
  assert.match(t, /0:00 → 45 g/);
  assert.match(t, /0:30 → 90 g/);
  assert.match(t, /3 · End 1:00 → 225 g/);
  assert.match(t, /5–10 g\/s/);
  assert.equal(card._els.pourActions.hidden, true, "no Done button before the pour");
  assert.doesNotMatch(h, /pv-alert/);
  card._onLive(ready({ phase: "dose", dose: 30.4, weight: 30.4, steps: scaled, total: 450 }));
  t = text(body(card));
  assert.match(t, /Dose 30,4 g recognised|Dose 30\.4 g recognised/);
  assert.match(t, /Targets are scaled to your dose/);
  assert.match(t, /0:00 → 90 g/);
  assert.match(t, /3 · End 1:00 → 450 g/);
  card._onLive(ready({ dose_hint: "out_of_range", weight: 90 }));
  h = body(card);
  assert.match(text(h), /That weight is not a dose for this recipe \(about 15 g expected\)\. Check the coffee, or tare and start pouring to use the recipe dose/);
  assert.match(h, /pv-dose warn/);
  card._onLive(ready({ signal: false, weight: null }));
  h = body(card);
  assert.match(h, /pv-alert[^>]*>No scale signal/);
  assert.doesNotMatch(h, /pv-scale/, "no weight without a signal");
  scenarios++;
}

// 3. Running, first pour: pour n/N, the target big, progress bar, "still to
//    pour" (−), the countdown, the pace against the band, total time, the
//    Done button.
{
  const card = makeCard();
  card._onLive(running());
  const h = body(card);
  const t = text(h);
  assert.match(t, /Pour 1 \/ 3/);
  assert.match(h, /pv-target"><span class="pv-num">45<\/span><span class="pv-unit">g<\/span>/);
  assert.match(h, /role="progressbar"[^>]*aria-valuenow="84"[^>]*><i style="width:84\.4%"/);
  assert.match(t, /Poured 38 g/);
  assert.match(h, /pv-dev under">−7 g <span class="cap">still to pour/);
  assert.match(t, /Next pour in 0:18/, "17.7 s rounds up to 0:18");
  assert.match(t, /Pace.*Target pace 5–10 g\/s/);
  assert.match(h, /pv-val">7,2|pv-val">7\.2/);
  assert.match(h, /pv-chip ok">On pace/);
  assert.match(t, /Total time 0:12/);
  assert.match(t, /Dose 15,0 g|Dose 15\.0 g/);
  assert.equal(card._els.pourActions.hidden, false);
  assert.equal(card._els.pourFinish.textContent, "Done");
  assert.match(h, /tr class="cur"/);
  scenarios++;
}

// 4. Over the target (+), exactly on target, the middle pour, the last pour
//    (no countdown: "Let it drain"), a dose that was not weighed.
{
  const card = makeCard();
  card._onLive(running({ pour: 2, target: 90, water: 97, deviation: 7, progress: 1, elapsed: 45, next_in: 15,
    steps: STEPS_READY.map((s, i) => ({ ...s, state: i === 0 ? "done" : i === 1 ? "current" : "pending", actual_start: i < 2 ? i * 31 : null, end_weight: i === 0 ? 46 : null, flow_mean: i === 0 ? 7.1 : null })) }));
  let h = body(card);
  assert.match(h, /pv-dev over">\+7 g <span class="cap">over target/);
  assert.match(h, /aria-valuenow="100"/);
  assert.match(text(h), /Pour 2 \/ 3/);
  assert.match(text(h), /✓ 1 0:00 → 45 g 0:00 → 46 g · 7,1 g\/s|✓ 1 0:00 → 45 g 0:00 → 46 g · 7\.1 g\/s/);
  card._onLive(running({ deviation: 0.2, water: 45.2 }));
  assert.match(body(card), /pv-dev on">±0 g <span class="cap">on target/);
  card._onLive(running({ pour: 3, target: 225, water: 150, deviation: -75, progress: 0.667, elapsed: 80, next_in: null, flow_state: null, flow: 9.5 }));
  h = body(card);
  assert.match(text(h), /Pour 3 \/ 3/);
  assert.match(h, /pv-num">225</);
  // F12: the end target is not reached yet: no "Let it drain", no countdown.
  assert.match(text(h), /Last pour/);
  assert.doesNotMatch(text(h), /Let it drain|Next pour in/);
  assert.match(h, /pv-dev under">−75 g/);
  card._onLive(running({ pour: 3, target: 225, water: 224.4, deviation: -0.6, progress: 0.997, next_in: null }));
  assert.match(text(body(card)), /Last pour/, "rounds to -1 g: still short");
  card._onLive(running({ pour: 3, target: 225, water: 224.6, deviation: -0.4, progress: 0.998, next_in: null }));
  assert.match(text(body(card)), /Let it drain/, "shown as ±0 g (on target)");
  card._onLive(running({ pour: 3, target: 225, water: 225.2, deviation: 0.2, progress: 1, next_in: null }));
  assert.match(text(body(card)), /Let it drain/);
  assert.doesNotMatch(text(body(card)), /Last pour|Next pour in/);
  card._onLive(running({ pour: 3, target: 225, water: 240, deviation: 15, progress: 1, next_in: null }));
  assert.match(text(body(card)), /Let it drain/);
  card._onLive(running({ dose_known: false }));
  assert.match(text(body(card)), /recipe dose, not weighed/);
  scenarios++;
}

// 5. The pace against the band: slow / ok / fast get their word (not only a
//    colour); no rating (null) shows none; no flow value shows a dash and no
//    chip; a signal that is gone shows the alert.
{
  const card = makeCard();
  for (const [state, word] of [["slow", "Too slow"], ["ok", "On pace"], ["fast", "Too fast"]]) {
    card._onLive(running({ flow_state: state }));
    assert.match(body(card), new RegExp(`pv-chip ${state}">${word}<`), state);
  }
  card._onLive(running({ flow_state: null }));
  assert.doesNotMatch(body(card), /pv-chip/);
  assert.match(body(card), /pv-val">7[,.]2/);
  card._onLive(running({ flow: null, flow_state: null, signal: false }));
  const h = body(card);
  assert.doesNotMatch(h, /pv-chip/);
  assert.match(h, /pv-val">–<span class="pv-unit sm"> g\/s/);
  assert.match(h, /pv-alert[^>]*>No scale signal/);
  // A pour without a band: no band text, the flow is still shown.
  card._onLive(running({ flow_min: null, flow_max: null, flow_state: null }));
  assert.doesNotMatch(text(body(card)), /Target pace/);
  card._onLive(running({ flow_min: 5, flow_max: null }));
  assert.match(text(body(card)), /Target pace ≥ 5 g\/s/);
  scenarios++;
}

// 6. The end (D56): done / a discarded run goes back to the history like
//    live_end does after an espresso brew - the list reloads at the newest
//    brew; a lost connection and a discarded run are said once; the guidance
//    is not shown for done.
{
  const card = makeCard();
  card._onLive(running());
  assert.equal(card._pourView(), true);
  card._index = 3;
  card._onLive(done());
  assert.equal(card._pourView(), false, "done: history");
  assert.equal(card._els.pour.hidden, true);
  assert.equal(card._index, 0, "newest first: the new brew on top");
  assert.deepEqual(card.loads, [null], "the list is reloaded");
  // done messages that follow (same phase) do not reload again.
  card._onLive(done());
  assert.equal(card.loads.length, 1);
  // A cached copy of that brew id is dropped (a stale provisional one).
  const c2 = makeCard();
  c2._cache.set("b1", { id: "b1" });
  c2._onLive(running());
  c2._onLive(done());
  assert.equal(c2._cache.has("b1"), false);
  // Ended by a lost connection / after an hour: stored, said once.
  const c3 = makeCard();
  c3._onLive(running());
  c3._onLive(done({ end_reason: "lost" }));
  assert.equal(c3._note, "Ended: scale connection lost.");
  c3._noteTimer && clearTimeout(c3._noteTimer);
  // done without a brew id (nothing stored): back in the history with a note.
  const c4 = makeCard();
  c4._onLive(running());
  c4._onLive(done({ brew_id: null }));
  assert.equal(c4._pourView(), false);
  assert.equal(c4._index, 0);
  assert.equal(c4.loads.length, 1);
  assert.equal(c4._note, "Not saved");
  c4._noteTimer && clearTimeout(c4._noteTimer);
  // Discarded (too short): back to ready with the reason; history unless prepared.
  const c5 = makeCard();
  c5._onLive(running());
  c5._onLive(ready({ discarded: "too_short" }));
  assert.equal(c5._pourView(), false);
  assert.equal(c5._note, "Last brew not saved: too short.");
  c5._noteTimer && clearTimeout(c5._noteTimer);
  // ... and prepared: the ready view says it too.
  const c6 = makeCard();
  arm(c6);
  c6._onLive(ready({ discarded: "low_yield" }));
  assert.match(text(body(c6)), /Last brew not saved: too little water/);
  // Prepared and done: the history (the switch is not turned off by the
  // pour-over flow); the next ready phase shows the ready view again.
  const c7 = makeCard();
  arm(c7);
  c7._onLive(running());
  assert.equal(c7._pourView(), true);
  c7._onLive(done());
  assert.equal(c7._pourView(), false);
  assert.equal(c7._readyView(), false);
  c7._onLive(ready());
  assert.equal(c7._pourView(), true, "ready again while still prepared");
  scenarios++;
}

// 6b. A stored pour-over brew in the history: total time against the window
//     (under / within / over, as words), the pours planned / actual; chart,
//     dose, water and ratio in the usual places; no throttle/metrics needed.
//     An espresso brew in the history is unchanged (no pour block).
{
  const card = makeCard();
  card._brews = [POUR_BREW(), ESPRESSO_BREW()];
  card._index = 0;
  card._onLive(ready()); // recipe chosen: still the history
  assert.equal(card._pourView(), false);
  card._renderContent();
  const stats = text(card._els.stats.innerHTML);
  assert.match(stats, /Dose 15[,.]0 g/);
  assert.match(stats, /Yield 231[,.]0 g/);
  assert.match(stats, /Ratio 1:15[,.]4(?!\d)/, "one decimal for a pour-over ratio");
  assert.match(stats, /Total time 2:15/);
  const h = card._els.pourHist.innerHTML;
  const t = text(h);
  assert.equal(card._els.pourHist.hidden, false);
  assert.match(h, /pv-chip ok">Within the target time/);
  assert.match(t, /Target time 2:00–2:30/);
  assert.match(t, /Planned Actual/);
  assert.match(t, /1 0:00 → 45 g 0:00 → 46 g · 7[,.]1 g\/s/);
  assert.match(t, /2 0:30 → 90 g 0:33 → 92 g · 6[,.]4 g\/s/);
  assert.match(t, /3 · End 1:00 → 225 g 1:01 → 231 g/);
  assert.doesNotMatch(h, /class="mk"/, "no live markers in the history");
  assert.equal(card._els.stats.hidden, false);
  assert.equal(card._els.nav.hidden, false);
  assert.equal(card._els.legend.hidden, false);
  assert.equal(card._chartBox.hidden, false);
  assert.equal(card._els.pour.hidden, true);
  // under / over (words, not colour alone)
  card._brews = [POUR_BREW({ duration: 101 })];
  card._renderContent();
  assert.match(card._els.pourHist.innerHTML, /pv-chip off">Under the target time/);
  card._brews = [POUR_BREW({ duration: 171 })];
  card._renderContent();
  assert.match(card._els.pourHist.innerHTML, /pv-chip off">Over the target time/);
  // Window edges count as within; no window / no pours: no verdict, no list, nothing breaks.
  card._brews = [POUR_BREW({ duration: 120 })];
  card._renderContent();
  assert.match(card._els.pourHist.innerHTML, /Within the target time/);
  card._brews = [POUR_BREW({ time_window: null, pours: [] })];
  card._renderContent();
  assert.equal(card._els.pourHist.hidden, true);
  assert.match(text(card._els.stats.innerHTML), /Total time 2:15/);
  card._brews = [POUR_BREW({ duration: null, time_window: { min: null, max: null }, pours: undefined, yield: null, ratio: null })];
  card._renderContent();
  assert.match(text(card._els.stats.innerHTML), /Total time –/);
  // Espresso brew in the history: the old four tiles, no pour block.
  card._brews = [ESPRESSO_BREW(), POUR_BREW()];
  card._index = 0;
  card._renderContent();
  const es = text(card._els.stats.innerHTML);
  assert.match(es, /Time 27[,.]9 s/);
  assert.match(es, /Ratio 1:2[,.]00/);
  assert.doesNotMatch(es, /Total time/);
  assert.equal(card._els.pourHist.hidden, true);
  assert.equal(card._els.pourHist.innerHTML, "");
  // Browsing from the espresso brew to the pour-over brew and back.
  card._index = 1;
  card._renderContent();
  assert.equal(card._els.pourHist.hidden, false);
  card._index = 0;
  card._renderContent();
  assert.equal(card._els.pourHist.hidden, true);
  // The block is gone in the guidance and in the espresso live view.
  card._brews = [POUR_BREW()];
  card._index = 0;
  card._renderContent();
  arm(card);
  assert.equal(card._els.pourHist.hidden, true, "pour-over ready view: no history");
  card._onLive({ type: "live_pour", entry_id: "e", phase: "idle" });
  card._onLive({ type: "live_start", start_ts: 0, dose: 18, points: [], weight: 0, flow: 0, elapsed: 0, phase: "brewing" });
  assert.equal(card._els.pourHist.hidden, true, "espresso live view");
  scenarios++;
}

// 7. The clocks run on between messages (never more than 1 s ahead) and the
//    server wins at every message.
{
  const card = makeCard();
  card._onLive(running({ elapsed: 12.3, next_in: 17.7 }));
  assert.match(text(body(card)), /Total time 0:12/);
  card._pour.recvAt -= 600; // 0.6 s later: 12.9 s, 17.1 s to go
  card._renderPourView();
  assert.match(text(body(card)), /Total time 0:12/);
  assert.match(text(body(card)), /Next pour in 0:18/);
  card._pour.recvAt -= 600; // 1.2 s later: capped at 1 s: 13.3 s, 16.7 s
  card._renderPourView();
  assert.match(text(body(card)), /Total time 0:13/);
  assert.match(text(body(card)), /Next pour in 0:17/);
  card._pour.recvAt -= 10000; // a long gap: still 1 s only
  card._renderPourView();
  assert.match(text(body(card)), /Total time 0:13/);
  card._onLive(running({ elapsed: 12.3, next_in: 17.7 }));
  assert.match(text(body(card)), /Total time 0:12/, "the server's value again");
  // The countdown never goes below 0:00; done does not run on.
  card._onLive(running({ next_in: 0.4 }));
  card._pour.recvAt -= 900;
  card._renderPourView();
  assert.match(text(body(card)), /Next pour in 0:00/);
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
  scenarios++;
}

// 8. "Done": the finish command (no confirmation), the card's target; a pour
//    that has already ended is said calmly, any other error plainly; the
//    button is locked meanwhile.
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
  await card._finishPour(); // a second tap while in flight does nothing
  assert.equal(calls.length, 1);
  release({ entry_id: "e", brew_id: "b1" });
  await p;
  assert.equal(card._els.pourFinish.disabled, false);
  assert.equal(card._els.pourNote.hidden, true);
  // Already ended.
  const c2 = makeCard({ fail: { code: "pour_not_running", message: "pour_not_running" } });
  c2._onLive(running());
  await c2._finishPour();
  assert.equal(c2._els.pourNote.textContent, "This brew has already ended.");
  assert.equal(c2._els.pourNote.hidden, false);
  assert.equal(c2._els.pourFinish.disabled, false);
  // The note goes with the phase.
  c2._onLive(done());
  assert.equal(c2._pourNote, null);
  // Anything else.
  const c3 = makeCard({ fail: { code: "home_assistant_error" } });
  c3._onLive(running());
  await c3._finishPour();
  assert.equal(c3._els.pourNote.textContent, "Could not finish the brew.");
  // No Done outside a running pour (the call needs a pour view).
  const c4 = makeCard();
  await c4._finishPour();
  assert.equal(c4._els.pourNote.hidden, true);
  scenarios++;
}

// 9. German: the guidance in every phase.
{
  const card = makeCard({ language: "de" });
  arm(card);
  card._onLive(ready());
  let t = text(body(card));
  assert.match(t, /Kaffee in den Dripper auf der Waage füllen, oder tarieren und losgießen: dann gilt die vor dem Tarieren gewogene Dosis, sonst die Rezeptdosis \(15 g\)/);
  assert.match(t, /Aufguss Start → Ziel Tempo/);
  card._onLive(running({ pour: 2, target: 90, water: 97, deviation: 7, flow_state: "fast" }));
  t = text(body(card));
  assert.match(t, /Aufguss 2 \/ 3/);
  assert.match(t, /\+7 g über Ziel/);
  assert.match(t, /Nächster Aufguss in 0:18/);
  assert.match(t, /Zu schnell/);
  assert.match(t, /Gesamtzeit/);
  assert.match(t, /Gegossen 97 g/);
  assert.equal(card._els.pourFinish.textContent, "Fertig");
  card._onLive(running({ pour: 3, next_in: null, deviation: -12 }));
  assert.match(text(body(card)), /Letzter Aufguss/);
  assert.doesNotMatch(text(body(card)), /Durchlaufen lassen/);
  assert.match(text(body(card)), /−12 g noch zu gießen/);
  card._onLive(running({ pour: 3, next_in: null, deviation: 1 }));
  assert.match(text(body(card)), /Durchlaufen lassen/);
  card._onLive(ready({ discarded: "too_short" }));
  assert.match(text(body(card)), /Letzter Bezug nicht gespeichert: zu kurz/);
  // The history of a pour-over brew, German.
  const h = makeCard({ language: "de" });
  h._brews = [POUR_BREW({ duration: 101 })];
  h._renderContent();
  assert.match(text(h._els.stats.innerHTML), /Gesamtzeit 1:41/);
  assert.match(text(h._els.pourHist.innerHTML), /Unter der Zielzeit Zielzeit 2:00–2:30/);
  assert.match(text(h._els.pourHist.innerHTML), /Geplant Ist/);
  h._brews = [POUR_BREW()];
  h._renderContent();
  assert.match(text(h._els.pourHist.innerHTML), /In der Zielzeit/);
  const c2 = makeCard({ language: "de", fail: { code: "pour_not_running" } });
  c2._onLive(running());
  await c2._finishPour();
  assert.equal(c2._els.pourNote.textContent, "Dieser Bezug ist schon beendet.");
  scenarios++;
}

// 10. The expansion (expand_when_active) counts the guidance as active: a
//     dose on the scale, a pouring run, and the ready view while "Prepare
//     brew" is on - not a merely chosen recipe, not done; the basic-mode hint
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
  card._onLive(ready({ phase: "dose", dose: 15 }));
  assert.equal(card._isActive(), true);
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

// 11. Theme tokens only: the guidance's CSS has no literal colours and uses
//     only tokens every theme sets (surfaces by color-mix); no card-mod.
{
  const src = fs.readFileSync(CARD, "utf8");
  const css = src
    .split("\n")
    .filter((l) => /^\s*\.(pv-|pour \{)/.test(l))
    .join("\n");
  assert.ok(css.length > 1000, "found the guidance rules");
  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/);
  assert.doesNotMatch(css, /input-fill-color|mdc-text-field-fill-color|card-mod/);
  const allowed = ["--primary-text-color", "--secondary-text-color", "--primary-color", "--warning-color", "--card-background-color"];
  for (const m of css.matchAll(/var\((--[a-z-]+)/g)) assert.ok(allowed.includes(m[1]), `token ${m[1]}`);
  assert.match(css, /color-mix\(in srgb, var\(--primary-text-color\)/);
  // Status is never colour alone: the chips carry words, the deviation a sign and a caption.
  const card = makeCard();
  card._onLive(running({ flow_state: "slow", deviation: 7 }));
  const h = body(card);
  assert.doesNotMatch(h, /style="[^"]*(#|rgb|color)/, "only a width is set inline");
  assert.match(h, />Too slow</);
  scenarios++;
}

// 12. The pour state is also tolerated incomplete (an older/odd message):
//     nothing throws, the card shows what it has.
{
  const card = makeCard();
  card._onLive({ type: "live_pour", entry_id: "e", phase: "running" });
  assert.ok(body(card).length > 0);
  card._onLive({ type: "live_pour", entry_id: "e", phase: "done" });
  assert.equal(card._pourView(), false);
  arm(card);
  card._onLive({ type: "live_pour", entry_id: "e", phase: "ready", steps: [] });
  assert.ok(body(card).length > 0);
  scenarios++;
}

// 13. T12: a pour-over that begins (dose, running) ends a replay and the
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
  card._onLive(ready({ phase: "dose", dose: 15, weight: 15 }));
  assert.equal(card._live, null, "dose ends the replay");
  assert.equal(card._pourView(), true);
  assert.match(text(body(card)), /Dose 15,0 g|Dose 15\.0 g/);
  card._live = { replay: true, source: [], points: [] };
  card._onLive(running());
  assert.equal(card._live, null, "running ends the replay");
  assert.match(text(body(card)), /Pour 1 \/ 3/);
  // F11: the poured weight is a class of its own (bigger than the sub line).
  assert.match(body(card), /<span class="pv-poured">Poured 38 g<\/span>/);
  scenarios++;
}


console.log(`card pour live: ${scenarios} scenarios OK`);
