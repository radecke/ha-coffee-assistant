// Node-only test of the replay of a stored pour-over brew (1.1.3): it plays in
// the pour-over live view of the running phase (recipe chip, bean / grind /
// dose / ratio / temperature, pour segments, the four figures, legend, chart
// with the now line), in real time, from the stored structure alone: the
// pour by the plan's time (like the integration), the pouring end like the
// integration works it out. It has its own
// state (never the server's live_pour); a real brew or a pour-over view of
// the server ends it; the espresso replay stays as it is. No browser.
// Run: node tests/card_pour_replay_test.mjs (also run by test_card.py).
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
const stats = (card) => text(card._els.stats.innerHTML);

// A stored pour-over brew like the integration's _result_of / the brew list.
function brewOf(steps, o = {}) {
  return {
    id: "p1", start: "2026-11-29T08:00:00+00:00", duration: 100, dose: 15, dose_source: "auto", yield: 225, ratio: 15,
    bean: "Test bean", grind: 14, grind_step: 1, recipe: "One and Done", profile_name: "One and Done", method: "pourover", temperature: 93,
    time_window: { min: 90, max: 120 }, throttle: null, target: null, target_source: null, pours: steps, ...o,
  };
}
const FIXTURE = JSON.parse(fs.readFileSync(path.join(here, "fixtures/pourover_replay_stored_2026-12-02.json"), "utf8"));
const THREE = [
  { n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, actual_start: 0, end_weight: 46, flow_mean: 7.1 },
  { n: 2, start: 30, target: 90, flow_min: 5, flow_max: 10, actual_start: 34, end_weight: 92, flow_mean: 6.4 },
  { n: 3, start: 60, target: 225, flow_min: 9, flow_max: 10, actual_start: 61, end_weight: 231, flow_mean: 9.2 },
];
const FOUR = [
  { n: 1, start: 0, target: 60, flow_min: 4, flow_max: 6, actual_start: 0, end_weight: 61, flow_mean: 5 },
  { n: 2, start: 20, target: 120, flow_min: null, flow_max: null, actual_start: 21, end_weight: 121, flow_mean: 6 },
  { n: 3, start: 40, target: 180, flow_min: null, flow_max: null, actual_start: 42, end_weight: 181, flow_mean: 6 },
  { n: 4, start: 60, target: 300, flow_min: null, flow_max: null, actual_start: 63, end_weight: 298, flow_mean: 7 },
];
// The curve [t, g, g/s] every 0.5 s: flow windows [from, to, g/s].
function curve(until, windows) {
  const pts = [];
  let w = 0;
  for (let t = 0; t <= until + 1e-9; t += 0.5) {
    const f = windows.reduce((a, [x, y, r]) => (t >= x && t < y ? r : a), 0);
    if (t > 0) w += f * 0.5;
    pts.push([t, Math.round(w * 10) / 10, f]);
  }
  return pts;
}
const THREE_FLOW = [[0, 6.5, 7], [34, 40, 7.5], [61, 75, 9.5]];
const FOUR_FLOW = [[0, 10, 6], [21, 30, 6.5], [42, 52, 6.5], [63, 100, 6.5]];
const pwr = (card, t) => {
  card._preplay.startedAt = performance.now() - t * 1000;
  card._pourReplayTick();
};
function setup({ brew, pts, language = "en" }) {
  const card = makeCard({ language });
  card._brews = [brew, { id: "older", method: "pourover", pours: [] }];
  card._cache.set(brew.id, { ...brew, profile: pts });
  card._index = 0;
  return card;
}
let scenarios = 0;

// 1. Three pours, weighed dose: the replay shows the pour-over live view, not
//    the espresso one. In the 2nd pour: segment 2 is the current one, poured =
//    the point's weight, the plan distance from the ramps, next pour from the
//    plan; Replay badge, no "Done", only the stop button of the navigation.
{
  const card = setup({ brew: brewOf(THREE), pts: curve(100, THREE_FLOW) });
  card._renderContent();
  assert.equal(card._pourView(), false, "stored brew first");
  card._toggleReplay();
  assert.ok(card._preplay, "pour-over replay");
  assert.equal(card._live, null, "not the espresso live path");
  assert.equal(card._pour, null, "the server state is not touched");
  assert.equal(card._pourView(), true);
  assert.equal(card._kind(), "pourover");
  assert.equal(card._pourActive(), false, "a replay is not active (expand_when_active)");
  pwr(card, 36);
  const p = card._preplay.p;
  assert.equal(p.pour, 2, "plan start 30 s: the 2nd pour holds at 36 s");
  const pt = card._preplay._pourPts[card._preplay._pourPts.length - 1];
  // Poured = the stored curve at the clock, interpolated between its points (the label beside the line shows the same).
  const stored = card._preplay.src;
  const k = stored.findIndex((q) => q[0] > p.elapsed) - 1;
  const want = stored[k][1] + ((stored[k + 1][1] - stored[k][1]) * (p.elapsed - stored[k][0])) / (stored[k + 1][0] - stored[k][0]);
  assert.ok(Math.abs(p.water - want) < 1e-9, `poured = the curve at the clock: ${p.water} vs ${want}`);
  assert.ok(Math.abs(p.water - pt[1]) < 0.5, "and close to the last played point");
  const s = stats(card);
  assert.match(s, new RegExp(`Poured ${Math.round(pt[1])} g`));
  assert.match(s, /Target 90 g/);
  assert.match(s, /Next pour 0:24 from 1:00/);
  assert.match(s, /Time 0:36/);
  assert.match(card._els.pourNo.innerHTML, /aria-label="Pour 2 of 3"><i class="done"><\/i><i class="cur"><\/i><i class=""><\/i>/);
  assert.equal(card._els.badgeText.textContent, "Replay");
  assert.equal(card._els.badge.hidden, false);
  assert.equal(card._els.pourFinish.hidden, true, "nothing to end");
  assert.equal(card._els.nav.hidden, false);
  assert.equal(card._els.nav.classList.contains("replaying"), true);
  assert.equal(card._els.stats.classList.contains("pv"), true);
  assert.equal(card._els.recipeChipText.textContent, "One and Done");
  const detail = text(card._els.detail.innerHTML);
  assert.match(detail, /Test bean/);
  assert.match(detail, /Dose 15\.0 g/);
  assert.doesNotMatch(detail, /recipe dose/, "weighed dose: no note");
  assert.match(detail, /Ratio 1:15/, "final target over dose");
  assert.match(detail, /93 °C/);
  assert.notEqual(card._els.when.textContent, "");
  const spec = card._pourChartSpec();
  assert.equal(spec.mode, "live");
  assert.equal(spec.cur, 1);
  assert.deepEqual(spec.zeit, [90, 120]);
  assert.equal(spec.steps.length, 3);
  assert.ok(spec.pts.length > 10 && spec.pts[spec.pts.length - 1][0] <= 36.1, "the curve is drawn up to the clock (its end interpolated)");
  // The plan distance: the ramps' target at 36 s against the weight.
  assert.match(s, /(on plan|g behind plan|g ahead of plan)/);
  scenarios++;
}

// 2. Four pours, recipe dose (not weighed): the note comes along; a pour with
//    flow that stopped at the final target ends the pouring (drain figure).
{
  const card = setup({ brew: brewOf(FOUR, { dose: 20, dose_source: "set", yield: 300 }), pts: curve(100, FOUR_FLOW) });
  card._renderContent();
  card._toggleReplay();
  pwr(card, 65);
  assert.equal(card._preplay.p.pour, 4, "4th pour (actual_start 63)");
  assert.match(card._els.pourNo.innerHTML, /aria-label="Pour 4 of 4"/);
  const detail = text(card._els.detail.innerHTML);
  assert.match(detail, /Dose 20\.0 g \( ?reference dose ?\)/, "the source is not stored: the neutral note");
  assert.doesNotMatch(detail, /recipe dose/);
  assert.match(detail, /Ratio 1:15/, "300 / 20");
  assert.equal(card._preplay.p.pour_end, false, "water still flows");
  // Flow goes on to 100 s in this curve: no end; cut it: flow ends at 80 s.
  const card2 = setup({ brew: brewOf(FOUR, { dose: 20, dose_source: "set", yield: 300 }), pts: curve(100, [[0, 10, 6], [21, 30, 6.5], [42, 52, 6.5], [63, 85, 10.8]]) });
  card2._renderContent();
  card2._toggleReplay();
  pwr(card2, 85.2);
  assert.ok(card2._preplay.p.water >= 297, "close to the final target");
  assert.equal(card2._preplay.p.pour_end, false, "less than 1 s without flow");
  pwr(card2, 85.6);
  assert.equal(card2._preplay.p.pour_end, true, "1 s without flow, within 3 g of the final target");
  assert.match(stats(card2), /Final weight/);
  assert.match(stats(card2), /Let it drain/);
  scenarios++;
}

// 3. The pour holds by the plan's time, with or without actual_start.
{
  const old = THREE.map(({ actual_start, ...rest }) => rest);
  const card = setup({ brew: brewOf(old), pts: curve(100, THREE_FLOW) });
  card._renderContent();
  card._toggleReplay();
  pwr(card, 31);
  assert.equal(card._preplay.p.pour, 2, "plan start 30 s");
  const mixed = THREE.map((s, i) => (i === 1 ? { ...s, actual_start: null } : s));
  const card2 = setup({ brew: brewOf(mixed), pts: curve(100, THREE_FLOW) });
  card2._renderContent();
  card2._toggleReplay();
  pwr(card2, 31);
  assert.equal(card2._preplay.p.pour, 2, "null falls back to the plan");
  pwr(card2, 5);
  assert.equal(card2._preplay.p.pour, 1);
  scenarios++;
}

// 4. The server's live_pour does not change the replay (ready without a
//    countdown, dose phase); running / the countdown end it and the card shows
//    the server's state.
{
  const card = setup({ brew: brewOf(THREE), pts: curve(100, THREE_FLOW) });
  card._renderContent();
  card._toggleReplay();
  pwr(card, 36);
  const msg = { type: "live_pour", entry_id: "e", phase: "ready", dose: null, total: 225, steps: THREE, ref_dose: 15, recipe: "Other", ratio: 16, time_window: { min: 1, max: 2 }, brew_id: null };
  card._onLive(msg);
  assert.ok(card._preplay, "ready without a countdown: unchanged");
  assert.equal(card._pour.recipe, "Other", "the server's state is kept apart");
  assert.equal(card._preplay.p.recipe, "One and Done");
  assert.equal(card._els.recipeChipText.textContent, "One and Done");
  pwr(card, 37);
  assert.equal(card._preplay.p.pour, 2, "and it runs on");
  card._onLive({ ...msg, countdown: true, countdown_left: 4, countdown_total: 5 });
  assert.equal(card._preplay, null, "the countdown ends it");
  assert.equal(card._pourView(), true, "the server's guidance shows");
  assert.equal(card._els.badgeText.textContent === "Replay", false);

  const card2 = setup({ brew: brewOf(THREE), pts: curve(100, THREE_FLOW) });
  card2._renderContent();
  card2._toggleReplay();
  card2._onLive({ type: "live_pour", entry_id: "e", phase: "running", dose: 15, dose_known: true, total: 225, steps: THREE, elapsed: 1, water: 5, pour: 1, pours: 3, flow: 5, brew_id: null });
  assert.equal(card2._preplay, null, "a run ends it");
  assert.equal(card2._pour.phase, "running");
  // A real espresso brew ends it too.
  const card3 = setup({ brew: brewOf(THREE), pts: curve(100, THREE_FLOW) });
  card3._renderContent();
  card3._toggleReplay();
  card3._setLive({ points: [], phase: "brewing" });
  assert.equal(card3._preplay, null);
  scenarios++;
}

// 5. The end and the stop: after the last point and the duration the card is
//    back at the stored brew (same index); the stop button does the same; no
//    state of the replay stays (clock, caches).
{
  const card = setup({ brew: brewOf(THREE), pts: curve(100, THREE_FLOW) });
  card._renderContent();
  card._toggleReplay();
  pwr(card, 99);
  assert.ok(card._preplay, "still playing at 99 s");
  pwr(card, 101);
  assert.equal(card._preplay, null);
  assert.equal(card._pourView(), false);
  assert.equal(card._index, 0);
  assert.equal(card._els.nav.classList.contains("replaying"), false);
  assert.equal(card._pourClock, null, "the clock stops");
  assert.equal(card._els.badge.hidden, true);
  // The stop button.
  card._toggleReplay();
  assert.ok(card._preplay);
  card._toggleReplay();
  assert.equal(card._preplay, null);
  assert.equal(card._pourView(), false);
  assert.equal(card._index, 0);
  scenarios++;
}

// 6. No pours / no curve: the replay stays the espresso one (no regression);
//    an espresso brew replays as before.
{
  const noPlan = setup({ brew: brewOf([]), pts: curve(100, THREE_FLOW) });
  noPlan._renderContent();
  noPlan._toggleReplay();
  assert.equal(noPlan._preplay, null);
  assert.ok(noPlan._live && noPlan._live.replay, "espresso path as before");
  const esp = makeCard();
  esp._brews = [{ id: "e1", method: "espresso", duration: 28, dose: 18, yield: 36 }];
  esp._cache.set("e1", { profile: [[0, 0, 0], [5, 3, 1], [10, 9, 2]], duration: 28 });
  esp._renderContent();
  esp._toggleReplay();
  assert.equal(esp._preplay, null);
  assert.ok(esp._live && esp._live.replay);
  assert.equal(esp._pourView(), false);
  scenarios++;
}

// 7. German (the replay adds no styles of its own: no colours).
{
  const card = setup({ brew: brewOf(THREE), pts: curve(100, THREE_FLOW), language: "de" });
  card._renderContent();
  card._toggleReplay();
  pwr(card, 36);
  assert.equal(card._els.badgeText.textContent, "Wiedergabe");
  assert.match(stats(card), /Gegossen/);
  scenarios++;
}

// 8. A brew in the stored structure (irregular point spacing, the curve ends
//    before the duration, actual_start after the plan): pour, target, next
//    pour and the pouring end at every time equal the integration's state
//    (fixture: the backend's values for this very brew). Between the plan's
//    and the real start the new pour already holds, like live.
{
  const { brew, backend } = FIXTURE;
  const card = setup({ brew, pts: brew.profile });
  card._renderContent();
  card._toggleReplay();
  const timer = card._preplayTimer;
  assert.ok(live.has(timer));
  for (const [t, want] of Object.entries(backend)) {
    pwr(card, Number(t));
    const p = card._preplay.p;
    assert.equal(p.pour, want.pour, `pour at ${t} s`);
    assert.equal(p.target, want.target, `target at ${t} s`);
    assert.equal(p.next_in, want.next_in, `next pour at ${t} s`);
    assert.equal(p.pour_end, want.pour_end, `pouring end at ${t} s`);
  }
  // actual_start 30.6 / 61.6: at 30.3 s / 60.3 s the next pour holds already.
  pwr(card, 30.3);
  assert.equal(card._preplay.p.pour, 2);
  assert.match(card._els.pourNo.innerHTML, /aria-label="Pour 2 of 3"/);
  pwr(card, 60.3);
  assert.equal(card._preplay.p.pour, 3);
  assert.equal(card._preplay.p.next_in, null);
  // The curve ends at 85.5 s, the brew lasts 121.4 s: it plays on to the end.
  const last = brew.profile[brew.profile.length - 1][0];
  assert.ok(last < brew.duration - 30);
  pwr(card, last + 1);
  assert.ok(card._preplay, "all points are out, the duration is not");
  pwr(card, brew.duration - 1);
  assert.ok(card._preplay, "still before the duration");
  assert.equal(card._preplay.p.pour_end, true);
  pwr(card, brew.duration + 0.5);
  assert.equal(card._preplay, null, "over after the duration");
  assert.equal(live.has(timer), false, "no timer left");
  assert.equal(card._index, 0);
  scenarios++;
}

// 9. The pouring end: the last pour's water within 3 g of the final target
//    ends it; 20 g short does not; flow that stopped before the last pour began
//    (plan) is no flow in it.
{
  const mk = (windows) => {
    const c = setup({ brew: brewOf(THREE), pts: curve(100, windows) });
    c._renderContent();
    c._toggleReplay();
    return c;
  };
  // 227 g of 225 g at the end of the flow.
  const near = mk([[0, 6.5, 7], [34, 40, 7.5], [61, 75, 10]]);
  pwr(near, 80);
  assert.ok(near._preplay.p.water >= 222);
  assert.equal(near._preplay.p.pour_end, true, "within 3 g");
  // Stopped 20 g short.
  const short = mk([[0, 6.5, 7], [34, 40, 7.5], [61, 73, 9.5]]);
  pwr(short, 80);
  assert.ok(short._preplay.p.water < 222 && short._preplay.p.water > 195, "about 20 g short");
  assert.equal(short._preplay.p.pour_end, false, "20 g short: not ended");
  // All water in before the last pour began (60 s): no flow in the last pour.
  const early = mk([[0, 6.5, 7], [30, 50, 9.5], [50, 57, 3]]);
  pwr(early, 62);
  assert.equal(early._preplay.p.pour, 3);
  assert.ok(early._preplay.p.water >= 222, "the final target is reached");
  assert.equal(early._preplay.p.pour_end, false, "but no flow in the last pour");
  scenarios++;
}

// 10. The ratio is the final target over the dose, not the stored ratio; a
//     dose of another source carries the neutral reference note, a weighed
//     or hand-set one none.
{
  const card = setup({ brew: brewOf(THREE, { ratio: 17, dose: 15 }), pts: curve(100, THREE_FLOW) });
  card._renderContent();
  card._toggleReplay();
  pwr(card, 36);
  const detail = text(card._els.detail.innerHTML);
  assert.match(detail, /Ratio 1:15/);
  assert.doesNotMatch(detail, /1:17/);
  for (const [src, note] of [["auto", false], ["manual", false], ["set", true]]) {
    const c = setup({ brew: brewOf(THREE, { dose_source: src }), pts: curve(100, THREE_FLOW) });
    c._renderContent();
    c._toggleReplay();
    pwr(c, 36);
    const d = text(c._els.detail.innerHTML);
    assert.equal(/reference dose/.test(d), note, `dose_source ${src}`);
    assert.doesNotMatch(d, /recipe dose/);
  }
  scenarios++;
}

// 11. No device notes in a replay (a failed finish, a discarded run, no scale
//     signal): they belong to the running device.
{
  const card = setup({ brew: brewOf(THREE), pts: curve(100, THREE_FLOW) });
  card._renderContent();
  card._toggleReplay();
  pwr(card, 36);
  card._pourNote = "Finish failed";
  card._preplay.p.signal = false;
  card._preplay.p.discarded = "short";
  card._renderPourView(true);
  assert.equal(card._els.note.textContent, "", "no note in the replay");
  assert.equal(card._els.note.hidden, true);
  scenarios++;
}

// 12. What ends the replay, and that nothing is left: the card removed, a
//     real brew, "Prepare brew" with the expand option, "Prepare brew" once
//     the server's pour-over view takes over (also in the other order).
{
  const fresh = (config) => {
    const c = makeCard({ config });
    const brew = brewOf(THREE);
    c._brews = [brew];
    c._cache.set(brew.id, { ...brew, profile: curve(100, THREE_FLOW) });
    c._index = 0;
    c._renderContent();
    c._toggleReplay();
    pwr(c, 36);
    assert.ok(c._preplay);
    assert.ok(live.has(c._preplayTimer), "a timer while playing");
    c.timerId = c._preplayTimer;
    return c;
  };
  const ready = { type: "live_pour", entry_id: "e", phase: "ready", dose: null, total: 225, steps: THREE, ref_dose: 15, recipe: "Other", ratio: 15, time_window: { min: 90, max: 120 }, brew_id: null };
  const c1 = fresh();
  c1.disconnectedCallback();
  assert.equal(c1._preplay, null, "disconnected ends it");
  assert.equal(live.has(c1.timerId), false, "and the timer");
  const c2 = fresh();
  c2._setLive({ points: [], phase: "brewing" });
  assert.equal(c2._preplay, null);
  assert.equal(live.has(c2.timerId), false);
  const c3 = fresh({ expand_when_active: true });
  c3._onLive({ type: "live_ready", ready: true, dose: null });
  assert.equal(c3._preplay, null, "ready + expand ends it");
  assert.equal(live.has(c3.timerId), false);
  const c4 = fresh();
  c4._onLive({ type: "live_ready", ready: true, dose: null });
  assert.ok(c4._preplay, "no pour-over view, no option: it runs on");
  c4._endPourReplay();
  assert.equal(live.has(c4.timerId), false);
  const c5 = fresh();
  c5._onLive(ready);
  assert.ok(c5._preplay, "ready without Prepare brew: unchanged");
  c5._onLive({ type: "live_ready", ready: true, dose: null });
  assert.equal(c5._preplay, null, "Prepare brew + the pour-over view of the server ends it");
  assert.equal(c5._pourView(), true);
  assert.equal(c5._els.badgeText.textContent === "Replay", false);
  assert.equal(live.has(c5.timerId), false);
  const c6 = fresh();
  c6._onLive({ type: "live_ready", ready: true, dose: null });
  assert.ok(c6._preplay);
  c6._onLive(ready);
  assert.equal(c6._preplay, null);
  assert.equal(live.has(c6.timerId), false);
  scenarios++;
}

console.log(`card pour replay: ${scenarios} scenarios OK`);
