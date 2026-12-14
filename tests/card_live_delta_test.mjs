// Node-only test of the brew card's live path in the delta format of 1.2.0a3
// (run decision D33, with the compact stream of live.py): the pump power as
// new points (``power_points`` / ``power_reset``), ``flow_phases`` /
// ``pressure_phases`` on the message level, the open bucket (``open_point``)
// as the provisional last point, values a compact stream leaves out (absent:
// unchanged), a late subscriber's snapshot (``live_start`` with
// ``power_reset``), and that the incremental display of the live curve is the
// one displayProfile gives for the whole array.
// Run: node tests/card_live_delta_test.mjs   (also run by test_card.py)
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
const { LiveDisplay, displayProfile, throttleView } = Card.math;
let scenarios = 0;

function makeCard(config = {}) {
  const card = new Card();
  card._render = () => {};
  card._load = () => {};
  card.setConfig(config);
  card._schedules = [];
  card._schedule = (stats, chart) => card._schedules.push([stats, chart]);
  return card;
}
const TH = { relay_offset: 0.6, mode: "throttle", applied: true, controlled: true, pump: true, target_time: 30, profile: "Classic 9 bar" };
const start = (o = {}) => ({
  type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [[0, 0, 0], [0.25, 0, 0]],
  weight: 0, flow: 0, timer: 0.25, elapsed: 0.3, phase: "brewing", stop: null, cut: null,
  target: 36, target_source: "ratio", throttle: TH,
  power_points: [[-0.6, 40], [6.4, 40]], power_reset: true, flow_phases: [{ n: 1 }], pressure_phases: [], open_point: null, ...o,
});
const more = (o = {}) => ({ type: "live_points", points: [], weight: 1, flow: 0.5, elapsed: 1, open_point: null, ...o });

// 1. power_points: the new points are added, power_reset replaces the list, a
//    message without them leaves it; the throttle view carries the list.
{
  const card = makeCard();
  card._onLive(start());
  assert.deepEqual(card._live.power, [[-0.6, 40], [6.4, 40]], "live_start: the whole list");
  const powerRef = card._live.power;
  card._onLive(more({ power_points: [[9.4, 100]] }));
  assert.deepEqual(card._live.power, [[-0.6, 40], [6.4, 40], [9.4, 100]], "new points are added");
  assert.equal(card._live.power, powerRef, "to the same list");
  card._onLive(more({}));
  assert.equal(card._live.power.length, 3, "no key: unchanged");
  card._onLive(more({ power_points: [[0, 50]], power_reset: true }));
  assert.deepEqual(card._live.power, [[0, 50]], "power_reset: the list is replaced");
  assert.equal(card._live.throttle.power, card._live.power, "the throttle carries the list");
  const view = throttleView(card._live.throttle, card._live.throttle.relay_offset);
  assert.deepEqual(view.power, [[0, 50]]);
  assert.equal(view.pump, true);
  // No power at all (no pump): an empty list, no band.
  const plain = makeCard();
  plain._onLive(start({ throttle: { relay_offset: 0.6, mode: "observe", pump: false }, power_points: undefined, power_reset: undefined }));
  assert.deepEqual(plain._live.power, []);
  scenarios++;
}

// 2. A compact stream leaves out what did not change: absent = unchanged
//    (throttle, target, target_source, timer, phase, stop, cut, pressure_lost;
//    replace_from absent = null). Present values are taken.
{
  const card = makeCard();
  card._onLive(start({ pressure_points: [[0, 0.5]], max_pressure: 9, pressure: 0.5, pressure_lost: null }));
  const th = card._live.throttle;
  card._onLive(more({ points: [[0.5, 0, 0]], pressure_points: [[0.1, 1]], pressure: 1 }));
  assert.equal(card._live.phase, "brewing");
  assert.equal(card._live.timer, 0.25, "timer unchanged");
  assert.equal(card._live.stop, null);
  assert.equal(card._live.cut, null);
  assert.equal(card._live.target, 36);
  assert.equal(card._live.targetSource, "ratio");
  assert.equal(card._live.throttle, th, "throttle unchanged");
  assert.equal(card._live.throttle.relay_offset, 0.6);
  assert.equal(card._live.pressureLost, null);
  assert.equal(card._live.points.length, 3, "the point was added");
  assert.equal(card._live.pressureNow, 1);
  card._onLive(more({ phase: "tail", stop: 28.2, timer: 28.2, cut: 27, target: 40, target_source: "profile", pressure_lost: 12.5 }));
  assert.equal(card._live.phase, "tail");
  assert.equal(card._live.stop, 28.2);
  assert.equal(card._live.cut, 27);
  assert.equal(card._live.timer, 28.2);
  assert.equal(card._live.target, 40);
  assert.equal(card._live.targetSource, "profile");
  assert.equal(card._live.pressureLost, 12.5);
  // Then absent again: still those.
  card._onLive(more({}));
  assert.equal(card._live.phase, "tail");
  assert.equal(card._live.stop, 28.2);
  assert.equal(card._live.cut, 27);
  // A new throttle replaces the old one but keeps the power list.
  card._onLive(more({ throttle: { ...TH, target_time: 25 } }));
  assert.equal(card._live.throttle.target_time, 25);
  assert.equal(card._live.throttle.power, card._live.power);
  scenarios++;
}

// 3. flow_phases / pressure_phases are message-level: kept as sent, an absent
//    key keeps the client's list.
{
  const card = makeCard();
  card._onLive(start({ pressure_phases: [{ n: 1, kind: "pressure" }] }));
  assert.deepEqual(card._live.flowPhases, [{ n: 1 }]);
  assert.deepEqual(card._live.pressurePhases, [{ n: 1, kind: "pressure" }]);
  card._onLive(more({ flow_phases: [{ n: 1 }, { n: 2 }] }));
  assert.equal(card._live.flowPhases.length, 2);
  assert.equal(card._live.pressurePhases.length, 1, "absent: unchanged");
  scenarios++;
}

// 4. open_point is the provisional last point: shown after the closed ones,
//    replaced by every message, gone with null; the line's end follows it.
for (const smoothing of [0, 1.5]) {
  const card = makeCard({ flow_smoothing: smoothing });
  const pts = [];
  for (let i = 0; i <= 40; i++) pts.push([i * 0.25, Math.max(0, i - 8) * 0.5, i < 8 ? 0 : 2]);
  card._onLive(start({ points: pts, open_point: [10.1, 16.5, 2.1], weight: 16.5, flow: 2.1, elapsed: 10.1 }));
  let series = card._liveSeries();
  assert.equal(series.length, pts.length + 1, `${smoothing}: the open bucket is the last point`);
  assert.equal(series[series.length - 1][0], 10.1);
  assert.equal(card._live.points.length, pts.length, "the closed points are untouched");
  // Opened mid-brew (1.4.0b2): drawT starts where the clock puts the end (the clock minus the lag, here 10.1 - 0.55 s), not at the newest closed point (10), where it would stand; the target of the reveal is the open one.
  assert.ok(Math.abs(card._live.drawT - 9.55) < 0.02, `the end starts at the clock's place: ${card._live.drawT}`);
  card._live.recvAt = performance.now();
  card._live.lastFrame = performance.now() - 50;
  // (The end follows the brew clock minus a lag, 1.4.0b2: the clock is a second past the open point's time.)
  card._live.clockBase = performance.now() - 11100;
  card._advanceReveal();
  assert.ok(card._live.drawT > 9.55 && card._live.drawT <= 10.1 + 1e-9, "the line goes on to the open point");
  // The next message: a new open bucket replaces the old one.
  card._onLive(more({ open_point: [10.3, 17, 2.2] }));
  series = card._liveSeries();
  assert.equal(series.length, pts.length + 1);
  assert.equal(series[series.length - 1][0], 10.3);
  // The bucket closes: its end point is in ``points``, the open one is the next.
  card._onLive(more({ points: [[10.25, 17.2, 2.2]], open_point: [10.4, 17.5, 2.3] }));
  series = card._liveSeries();
  assert.equal(series.length, pts.length + 2);
  assert.equal(series[series.length - 2][0], 10.25);
  assert.equal(series[series.length - 1][0], 10.4);
  card._onLive(more({ open_point: null }));
  assert.equal(card._liveSeries().length, pts.length + 1, "null: no provisional point");
  // The axes follow the open bucket's values without keeping a peak that never closed.
  const before = card._liveAxes.f.target;
  card._onLive(more({ open_point: [10.5, 18, 9.5] }));
  assert.ok(card._liveAxes.f.target >= before, "an open value above the axis grows it (the axes only grow)");
  scenarios++;
}

// 5. A late subscriber's live_start (power_reset, everything sent so far,
//    the open bucket) gives the state the stream built.
{
  const full = [];
  for (let i = 0; i <= 60; i++) full.push([i * 0.25, Math.max(0, i - 8) * 0.5, i < 8 ? 0 : 2]);
  const stream = makeCard();
  stream._onLive(start({ points: full.slice(0, 20), power_points: [[-0.6, 40]] }));
  for (let i = 20; i <= 60; i += 5) {
    stream._onLive(more({ points: full.slice(i, i + 5), power_points: [[i * 0.25, 50 + i]], pressure_points: undefined, weight: 9, flow: 2, elapsed: i * 0.25, open_point: [i * 0.25 + 1.3, 9, 2] }));
  }
  const late = makeCard();
  late._onLive(start({ points: full.slice(0, 61), power_points: stream._live.power.map((p) => p.slice()), power_reset: true, open_point: stream._live.openPt, weight: 9, flow: 2, elapsed: 16.25 }));
  assert.deepEqual(late._live.power, stream._live.power, "the power list");
  assert.deepEqual(late._liveSeries(), stream._liveSeries(), "the displayed curve");
  assert.equal(late._live.drawT, 15, "the line starts at the newest closed point");
  assert.deepEqual(late._liveAxes.t.target, stream._liveAxes.t.target);
  scenarios++;
}

// 6. The incremental display is displayProfile's: same values for the whole
//    array, for every smoothing, however the points come in; a provisional
//    point is shown and not kept; after a reset (replace_from) it is computed anew.
{
  let seed = 11;
  const rnd = () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296;
  for (const smoothing of [0, 0.5, 1.5, 3]) {
    const pts = [];
    let w = 0;
    for (let i = 0; i < 160; i++) {
      const f = i < 12 ? 0 : 1 + rnd() * 2;
      w += f * 0.25 + (rnd() < 0.05 ? -0.4 : 0);
      pts.push([i * 0.25, +w.toFixed(2), +f.toFixed(2)]);
    }
    const d = new LiveDisplay(smoothing);
    const live = [];
    for (let i = 0; i < pts.length; i += 1 + Math.floor(rnd() * 3)) {
      for (let j = live.length; j < Math.min(pts.length, i + 1); j++) live.push(pts[j]);
      const open = [live[live.length - 1][0] + 0.1, live[live.length - 1][1] + 0.3, 1.5];
      const withOpen = d.sync(live, open);
      const expectOpen = displayProfile(live.concat([open]), smoothing);
      assert.deepEqual(withOpen, expectOpen, `${smoothing}: with the provisional point at ${live.length}`);
      assert.deepEqual(d.sync(live, null), displayProfile(live, smoothing), `${smoothing}: without at ${live.length}`);
    }
    // Reset (replace_from): the tail is replaced, the display follows.
    live.splice(100);
    d.reset();
    for (let j = 100; j < 130; j++) live.push([j * 0.25, pts[99][1] + (j - 99) * 0.2, 0.8]);
    assert.deepEqual(d.sync(live, null), displayProfile(live, smoothing), `${smoothing}: after a reset`);
  }
  scenarios++;
}

// 7. replace_from (a backlog placed back at its scale time) still works with
//    the incremental display and the provisional point.
{
  const card = makeCard({ flow_smoothing: 1.5 });
  const pts = [];
  for (let i = 0; i <= 40; i++) pts.push([i * 0.25, Math.max(0, i - 8) * 0.5, i < 8 ? 0 : 2]);
  card._onLive(start({ points: pts }));
  card._liveSeries();
  card._onLive(more({ replace_from: 9.0, points: [[9.0, 15, 1.9], [9.25, 15.5, 2], [9.5, 16, 2.1]], open_point: [9.6, 16.2, 2.1] }));
  const expect = displayProfile(card._live.points.concat([[9.6, 16.2, 2.1]]), 1.5);
  assert.deepEqual(card._liveSeries(), expect);
  assert.equal(card._live.points[card._live.points.length - 1][0], 9.5);
  scenarios++;
}

// 8. A replay of a stored brew goes through the same state (no power, no open point).
{
  const card = makeCard();
  card._brews = [{ id: "b1", start: "2026-12-04T14:15:00+01:00", dose: 18, duration: 20 }];
  card._index = 0;
  const profile = [];
  for (let i = 0; i <= 80; i++) profile.push([i * 0.25, Math.max(0, i - 8) * 0.5, i < 8 ? 0 : 2]);
  card._cache.set("b1", { id: "b1", dose: 18, duration: 20, profile });
  card._toggleReplay();
  assert.ok(card._live && card._live.replay);
  assert.deepEqual(card._live.power, []);
  assert.equal(card._live.openPt, null);
  assert.equal(card._liveSeries().length, 0);
  scenarios++;
}

console.log(`card live delta: ${scenarios} scenarios OK`);
