// Node-only test of the measured pump power in the brew card (1.3.1b2): the
// line is the power the pump device reports (``power_measured`` in the stored
// record, ``measured_points`` / ``measured_reset`` live) instead of the
// commanded one wherever a measured trace exists; the replay of a stored brew
// draws the same line, released by time.
// Run: node tests/card_measured_power_test.mjs   (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";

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
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
console.info = () => {};

const here = path.dirname(fileURLToPath(import.meta.url));
await import(path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js"));
const Card = customElements.get("coffee-assistant-brew-card");
const { throttleView } = Card.math;
let scenarios = 0;

function makeCard(config = {}) {
  const card = new Card();
  card._render = () => {};
  card._load = () => {};
  card.setConfig(config);
  card._visible = () => true;
  card._schedule = () => {};
  return card;
}
// Real shapes: the commanded power stays at 100 % while the device (cap mode)
// runs at 27 % (brew 2026-12-13); the measured trace has the start sequence.
const COMMAND = [[0, 100], [13.19, 100]];
const MEASURED = [[0, 100], [0.4, 63.5], [1.2, 27], [13.19, 27]];
const TH = { mode: "throttle", applied: true, controlled: true, pump: true, profile: "Lever", power: COMMAND };

// 1. throttleView: measured where there is one, else the commanded trace.
{
  const withM = throttleView({ ...TH, power_measured: MEASURED }, 0);
  assert.deepEqual(withM.power, MEASURED);
  assert.equal(withM.measured, true);
  const without = throttleView(TH, 0);
  assert.deepEqual(without.power, COMMAND, "old brew: the commanded trace as before");
  assert.equal(without.measured, false);
  assert.deepEqual(throttleView({ ...TH, power_measured: [] }, 0).power, COMMAND, "an empty measured trace: the commanded one");
  assert.equal(throttleView({ ...TH, pump: false, power_measured: MEASURED }, 0), null, "no pump: no line");
  scenarios++;
}

// 2. The stored view draws the measured trace.
{
  const card = makeCard();
  card._brews = [{ id: "b1", relay_offset: 0, throttle: { ...TH, power_measured: MEASURED } }];
  card._index = 0;
  assert.deepEqual(card._chartThrottle().power, MEASURED);
  card._brews = [{ id: "b2", relay_offset: 0, throttle: TH }];
  assert.deepEqual(card._chartThrottle().power, COMMAND);
  // The list carries no measured trace (like pressure): the stored view takes
  // it from the brew detail in the cache, and falls back to the commanded one
  // until the detail is there.
  card._brews = [{ id: "b3", relay_offset: 0, throttle: TH }];
  assert.deepEqual(card._chartThrottle().power, COMMAND, "detail not loaded yet");
  card._cache.set("b3", { id: "b3", relay_offset: 0, throttle: { ...TH, power_measured: MEASURED } });
  assert.deepEqual(card._chartThrottle().power, MEASURED, "from the detail");
  assert.equal(card._chartThrottle().measured, true);
  scenarios++;
}

// 3. Live: measured_points as deltas, measured_reset replaces; the commanded
//    trace is drawn until the first measured point; a late subscriber gets all.
{
  const card = makeCard();
  const start = (o = {}) => ({
    type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [[0, 0, 0]],
    weight: 0, flow: 0, timer: 0.25, elapsed: 0.3, phase: "brewing", stop: null, cut: null,
    target: 36, target_source: "ratio", throttle: { ...TH, power: undefined }, relay_offset: 0,
    power_points: COMMAND, power_reset: true, flow_phases: [], pressure_phases: [], open_point: null, ...o,
  });
  const more = (o = {}) => ({ type: "live_points", points: [], weight: 1, flow: 0.5, elapsed: 1, open_point: null, ...o });
  card._onLive(start({ measured_points: [], measured_reset: true }));
  assert.deepEqual(card._live.measured, []);
  assert.deepEqual(card._chartThrottle().power, COMMAND, "no measured point yet: the commanded trace");
  card._onLive(more({ measured_points: [[0, 100]] }));
  assert.deepEqual(card._chartThrottle().power, [[0, 100]]);
  const ref = card._live.measured;
  card._onLive(more({ measured_points: [[0.4, 63.5], [1.2, 27]] }));
  assert.deepEqual(card._live.measured, MEASURED.slice(0, 3));
  assert.equal(card._live.measured, ref, "added to the same list");
  assert.deepEqual(card._chartThrottle().power, MEASURED.slice(0, 3), "the drawn line follows");
  card._onLive(more({}));
  assert.equal(card._live.measured.length, 3, "no key: unchanged");
  card._onLive(more({ measured_points: MEASURED, measured_reset: true }));
  assert.deepEqual(card._live.measured, MEASURED, "reset: the whole list (a late subscriber)");
  // Without the sensor no measured key comes: the commanded trace is drawn.
  const plain = makeCard();
  plain._onLive(start());
  assert.equal(plain._live.measured, null);
  assert.deepEqual(plain._chartThrottle().power, COMMAND);
  scenarios++;
}

// 3b. Right after live_end the stored view still draws the measured line (the
//     summary has none; the provisional entry keeps the live list) until the
//     detail replaces it.
{
  const card = makeCard();
  card._onLive({
    type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [[0, 0, 0]],
    weight: 0, flow: 0, timer: 0.25, elapsed: 0.3, phase: "brewing", stop: null, cut: null,
    target: 36, target_source: "ratio", throttle: { ...TH, power: undefined }, relay_offset: 0,
    power_points: COMMAND, power_reset: true, measured_points: MEASURED, measured_reset: true,
    flow_phases: [], pressure_phases: [], open_point: null,
  });
  const summary = { id: "e1", start: "2026-12-13T12:52:55+00:00", dose: 18, yield: 36, ratio: 2, duration: 13.19, relay_offset: 0, throttle: TH };
  card._onLive({ type: "live_end", brew_id: "e1", brew: summary, reason: null });
  assert.equal(card._live, null);
  assert.equal(card._cache.get("e1").provisional, true);
  assert.deepEqual(card._chartThrottle().power, MEASURED, "before the detail: the measured line, not the command");
  card._cache.set("e1", { id: "e1", relay_offset: 0, throttle: { ...TH, power_measured: MEASURED.slice(0, 2) } });
  assert.deepEqual(card._chartThrottle().power, MEASURED.slice(0, 2), "the detail replaces it");
  scenarios++;
}

// 4. The replay of a stored espresso brew draws the power line (measured if
//    stored, else the commanded one) and takes the stored phases, released by time.
function replayOf(throttle) {
  const card = makeCard();
  const profile = [];
  for (let i = 0; i <= 80; i++) profile.push([i * 0.25, Math.max(0, i - 8) * 0.5, i < 8 ? 0 : 2]);
  card._brews = [{ id: "r1", start: "2026-12-13T12:52:55+00:00", dose: 18, duration: 20, relay_offset: 0, throttle }];
  card._index = 0;
  card._cache.set("r1", { id: "r1", dose: 18, duration: 20, profile, relay_offset: 0, throttle });
  card._toggleReplay();
  return card;
}
{
  const card = replayOf({ ...TH, power_measured: MEASURED, flow_phases: [{ n: 1 }], pressure_phases: [{ n: 2 }] });
  const l = card._live;
  assert.ok(l && l.replay);
  assert.deepEqual(l.measured, [], "nothing released at t = 0");
  assert.deepEqual(l.power, [], "the commanded trace is not played when a measured one exists");
  assert.deepEqual(l.flowPhases, [{ n: 1 }]);
  assert.deepEqual(l.pressurePhases, [{ n: 2 }]);
  l.startedAt = performance.now() - 1500; // 1.5 s into the replay
  card._replayTick();
  assert.deepEqual(l.measured, MEASURED.slice(0, 3), "points up to 1.5 s");
  assert.deepEqual(card._chartThrottle().power, MEASURED.slice(0, 3));
  l.startedAt = performance.now() - 14000;
  card._replayTick();
  assert.deepEqual(l.measured, MEASURED, "all points at 14 s");
  scenarios++;
}
{
  const card = replayOf(TH);
  const l = card._live;
  assert.deepEqual(l.power, []);
  l.startedAt = performance.now() - 14000;
  card._replayTick();
  assert.deepEqual(l.power, COMMAND, "a brew without a measured trace: the commanded one");
  assert.equal(l.measured, null);
  assert.deepEqual(card._chartThrottle().power, COMMAND);
  scenarios++;
}
{
  // No pump line in the record (scale only): nothing is drawn, the replay runs as before.
  const card = replayOf({ mode: "observe", pump: false });
  assert.deepEqual(card._live.power, []);
  assert.equal(card._live.powerSource, undefined);
  scenarios++;
}

console.log(`card measured power: ${scenarios} scenarios OK`);
