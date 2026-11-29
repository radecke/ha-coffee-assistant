// Node-only test of the brew card's pour-over guidance in the live view
// (1.1.0, decision 0061, T3): live_pour switches the card body to the
// guidance (ready / dose, running with the pour, target, deviation, countdown,
// pace against the band, "Done", the result), idle brings the espresso view
// back, the clock texts run on between messages, "Done" calls the finish
// command, German, theme tokens only. No browser: the markup is read as text.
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
  card._load = () => {};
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
const body = (card) => card._els.pourBody.innerHTML;
const text = (html) => html.replace(/<[^>]*>/g, " ").replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim();
let scenarios = 0;

// 1. The switch: no live_pour = the espresso view (pour hidden); a pour-over
//    phase takes the body; idle gives the espresso view back; an espresso
//    brew (live_start) wins over a shown pour state.
{
  const card = makeCard();
  card._renderContent();
  assert.equal(card._els.pour.hidden, true);
  assert.equal(card._pourView(), false);
  card._onLive(ready());
  assert.equal(card._pourView(), true);
  assert.equal(card._els.pour.hidden, false);
  for (const k of ["stats", "legend", "message", "nav"]) assert.equal(card._els[k].hidden, true, k);
  assert.equal(card._chartBox.hidden, true);
  card._onLive({ type: "live_pour", entry_id: "e", phase: "idle" });
  assert.equal(card._pourView(), false);
  assert.equal(card._els.pour.hidden, true, "espresso view restored");
  assert.equal(card._els.message.hidden, false, "the history view's own message is back");
  card._onLive({ type: "live_pour", entry_id: "e", phase: "idle" }); // a second idle changes nothing
  card._onLive(ready());
  card._onLive({ type: "live_start", start_ts: 0, dose: 18, points: [], weight: 0, flow: 0, elapsed: 0, phase: "brewing" });
  assert.equal(card._pourView(), false, "an espresso brew owns the card");
  assert.equal(card._els.pour.hidden, true);
  // A new subscription (live_idle) drops the old pour state; live_pour brings it back.
  const c2 = makeCard();
  c2._onLive(ready());
  c2._onLive({ type: "live_idle" });
  assert.equal(c2._pour, null);
  assert.equal(c2._els.pour.hidden, true);
  c2._onLive(ready());
  assert.equal(c2._pourView(), true);
  scenarios++;
}

// 2. Ready: the steps (recipe values), temperature, ratio, window; no dose
//    yet = hint with the recipe dose; a dose = "recognised" and the scaled
//    targets from the message; dose_hint out_of_range and no signal.
{
  const card = makeCard();
  card._onLive(ready({ weight: 0.2 }));
  let h = body(card);
  let t = text(h);
  assert.match(t, /One and Done/);
  assert.match(t, /93 °C · 1:15 · 2:00–2:30/);
  assert.match(t, /Put the dose on the scale, or just start pouring \(recipe dose 15 g\)/);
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
  assert.match(text(h), /This weight is no dose for this recipe \(about 15 g expected\)/);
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
  assert.match(t, /Flow.*Band 5–10 g\/s/);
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
  assert.match(text(h), /Let it drain/);
  assert.doesNotMatch(text(h), /Next pour in/);
  assert.match(h, /pv-dev under">−75 g/);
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
  assert.doesNotMatch(text(body(card)), /Band/);
  card._onLive(running({ flow_min: 5, flow_max: null }));
  assert.match(text(body(card)), /Band ≥ 5 g\/s/);
  scenarios++;
}

// 6. Done: the total time against the window (within / under / over), water
//    and ratio, the pours planned against actual; discarded and ended by a
//    lost connection are said.
{
  const card = makeCard();
  card._onLive(done());
  let h = body(card);
  let t = text(h);
  assert.match(t, /Total time 2:15/);
  assert.match(h, /pv-chip ok">Within the target window/);
  assert.match(t, /Target window 2:00–2:30/);
  assert.match(t, /Water 231 g · Ratio 1:15[,.]4 · Dose 15[,.]0 g/);
  assert.match(t, /Planned Actual/);
  assert.match(t, /2 0:30 → 90 g 0:33 → 92 g · 6[,.]4 g\/s/);
  assert.match(t, /3 · End 1:00 → 225 g 1:01 → 231 g/);
  assert.equal(card._els.pourActions.hidden, true);
  card._onLive(done({ window_state: "under", elapsed: 101 }));
  assert.match(body(card), /pv-chip off">Under the target window/);
  assert.match(text(body(card)), /Total time 1:41/);
  card._onLive(done({ window_state: "over", elapsed: 171 }));
  assert.match(body(card), /pv-chip off">Over the target window/);
  card._onLive(done({ end_reason: "lost" }));
  assert.match(text(body(card)), /Ended: scale connection lost/);
  card._onLive(ready({ discarded: "too_short" }));
  assert.match(text(body(card)), /Last pour not saved: too short/);
  card._onLive(ready({ discarded: "low_yield" }));
  assert.match(text(body(card)), /Last pour not saved: too little water/);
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
  assert.equal(c2._els.pourNote.textContent, "This pour has already ended.");
  assert.equal(c2._els.pourNote.hidden, false);
  assert.equal(c2._els.pourFinish.disabled, false);
  // The note goes with the phase.
  c2._onLive(done());
  assert.equal(c2._els.pourNote.hidden, true);
  // Anything else.
  const c3 = makeCard({ fail: { code: "home_assistant_error" } });
  c3._onLive(running());
  await c3._finishPour();
  assert.equal(c3._els.pourNote.textContent, "Could not finish the pour.");
  // No Done outside a running pour (the call needs a pour view).
  const c4 = makeCard();
  await c4._finishPour();
  assert.equal(c4._els.pourNote.hidden, true);
  scenarios++;
}

// 9. German: the guidance in every phase.
{
  const card = makeCard({ language: "de" });
  card._onLive(ready());
  let t = text(body(card));
  assert.match(t, /Dosis auf die Waage stellen oder einfach losgießen \(Rezeptdosis 15 g\)/);
  assert.match(t, /Aufguss Start → Ziel Fluss/);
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
  assert.match(text(body(card)), /Durchlaufen lassen/);
  assert.match(text(body(card)), /−12 g noch zu gießen/);
  card._onLive(done({ window_state: "under" }));
  t = text(body(card));
  assert.match(t, /Unter dem Zielfenster/);
  assert.match(t, /Geplant Ist/);
  card._onLive(ready({ discarded: "too_short" }));
  assert.match(text(body(card)), /Letzter Aufguss nicht gespeichert: zu kurz/);
  const c2 = makeCard({ language: "de", fail: { code: "pour_not_running" } });
  c2._onLive(running());
  await c2._finishPour();
  assert.equal(c2._els.pourNote.textContent, "Dieser Aufguss ist schon beendet.");
  scenarios++;
}

// 10. The expansion counts the guidance as active while a dose is on the
//     scale or a pour runs (not in plain ready, not when done); the basic-mode
//     hint (about the espresso auto-stop) stays away from it.
{
  const card = makeCard();
  assert.equal(card._isActive(), false);
  card._onLive(ready());
  assert.equal(card._isActive(), false);
  card._onLive(ready({ phase: "dose", dose: 15 }));
  assert.equal(card._isActive(), true);
  card._onLive(running());
  assert.equal(card._isActive(), true);
  card._onLive(done());
  assert.equal(card._isActive(), false);
  card._onLive({ type: "live_ready", ready: true, basic_mode: true });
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
  assert.ok(body(card).length > 0);
  card._onLive({ type: "live_pour", entry_id: "e", phase: "ready", steps: [] });
  assert.ok(body(card).length > 0);
  scenarios++;
}

console.log(`card pour live: ${scenarios} scenarios OK`);
