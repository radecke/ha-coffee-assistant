// Node-only test of the brew card's pressure view (1.2.0a1, optional pressure
// sensor): fixed axis, line, tile, detail, hover, live card, clipping, sensor
// loss, and "no pressure data = the 1.1.3 card".
// Run: node tests/card_pressure_test.mjs   (also run by test_card.py)
import assert from "node:assert/strict";
import { FakeSvg, installFakeDom } from "./svg_fake.mjs";
import { fileURLToPath } from "node:url";
import path from "node:path";
import fs from "node:fs";

const plain = (html) => html.replace(/<[^>]*>/g, "");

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

const node = (tag) => new FakeSvg(tag);
installFakeDom();

const here = path.dirname(fileURLToPath(import.meta.url));
const CARD = path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
await import(CARD);
const Card = customElements.get("coffee-assistant-brew-card");
const { sharedPressureAxis, pressureAt } = Card.math;
let scenarios = 0;

const PROFILE = [];
for (let i = 0; i <= 120; i++) {
  const t = i * 0.25;
  PROFILE.push([t, t < 7 ? 0 : +((t - 7) * 1.6).toFixed(1), t < 7 ? 0 : 3.2]);
}
// [t, bar]: a ramp to 9 bar, a spike to 10.5 bar (above the 9 bar maximum, inside the 10 % buffer ends at 9.9)
const PRESSURE = [];
for (let i = 0; i <= 250; i++) {
  const t = i * 0.1;
  PRESSURE.push([+t.toFixed(1), +(t < 5 ? t * 1.8 : t < 20 ? 9 : 6).toFixed(2)]);
}
const SUMMARY = {
  id: "b1", start: "2026-12-04T14:15:00+01:00", dose: 16, yield: 47.9, ratio: 2.99, duration: 25,
  relay_offset: 0.6, shot_time: 25.6, first_drop_shot: 8.1,
  metrics: { first_drop: 7.5, peak_flow: 3.4, mean_flow: 3.2, flow_cv: 0.16, peak_pressure: 9.0, mean_pressure: 8.4 },
  pressure_points: PRESSURE.length,
};
const FULL = { ...SUMMARY, profile: PROFILE, pressure: PRESSURE };

function walk(el, out = []) {
  out.push(el);
  for (const c of el.children || []) walk(c, out);
  return out;
}
function renderCard(setup, width = 400) {
  const card = new Card();
  card._load = () => {};
  card._render = () => {};
  card.setConfig({});
  delete card._render;
  card._built = true;
  const cls = () => {
    const set = new Set();
    return { toggle(k, on) { (on === undefined ? !set.has(k) : on) ? set.add(k) : set.delete(k); }, add: (k) => set.add(k), remove: (k) => set.delete(k), contains: (k) => set.has(k) };
  };
  const el = () => ({ classList: cls(), setAttribute() {}, style: {}, textContent: "", innerHTML: "", title: "" });
  card._els = Object.fromEntries(
    ["title", "badge", "badgeText", "note", "when", "detail", "nav", "prev", "replay", "replayIcon", "next", "pos",
     "message", "stats", "legend", "del", "confirm", "confirmText", "confirmError", "confirmCancel", "confirmOk"].map((k) => [k, el()])
  );
  const box = node("div");
  box.clientWidth = width;
  box.classList = cls();
  card._chartBox = box;
  card._width = width;
  card._chartH = 220;
  setup(card);
  card._render();
  const svg = box.children[0];
  return { card, svg, all: svg ? walk(svg) : [] };
}
const role = (all, r) => all.filter((e) => e.attrs["data-role"] === r);
const stored = (summary, full, max = 9) => (c) => {
  c._pressureMax = max;
  c._brews = [summary];
  c._index = 0;
  c._cache.set(summary.id, full);
};

// 1. Helpers: the pressure scale sits on the flow grid (the smallest of 1-5 bar per flow interval).
{
  const grid = (n, step = 1) => ({ max: n * step, step });
  assert.equal(sharedPressureAxis(grid(3), 9).step, 3);
  assert.equal(sharedPressureAxis(grid(4), 9).step, 3);
  assert.equal(sharedPressureAxis(grid(3), 12).step, 4);
  assert.equal(sharedPressureAxis(grid(2), 9).step, 5);
  assert.equal(sharedPressureAxis(grid(6), 9).step, 2);
  assert.equal(sharedPressureAxis(grid(2), 40).step, 5, "never above 5 bar per interval");
  const a = sharedPressureAxis(grid(3, 1), 9);
  assert.equal(a.ratio, 1 / 3, "flow per bar");
  assert.equal(a.top, 9, "bar at the plot top");
  // Value at a time: interpolated, none before / after / past a loss / across a gap.
  const pts = [[1, 2], [2, 4], [5, 4]];
  assert.equal(pressureAt(pts, 1.5, null), 3);
  assert.equal(pressureAt(pts, 0, null), null);
  assert.equal(pressureAt(pts, 5.2, null), 4);
  assert.equal(pressureAt(pts, 6, null), null);
  assert.equal(pressureAt(pts, 4, 2.5), null);
  assert.equal(pressureAt([], 1, null), null);
  scenarios++;
}

// 2. History with pressure: line, fixed axis labels, tile, detail, legend key.
{
  const { card, all } = renderCard(stored(SUMMARY, FULL));
  const line = role(all, "pressure-line");
  assert.equal(line.length, 1, "pressure line drawn");
  assert.equal(line[0].attrs.stroke, "var(--coffee-assistant-pressure-color, var(--color-36))");
  assert.equal(line[0].attrs["clip-path"], "url(#ca-pressure-clip)");
  const ticks = role(all, "pressure-tick").map((e) => e.textContent);
  assert.equal(role(all, "pressure-unit").length, 0, "no unit on the chart");
  const g = card._geometry(card._chartBrew());
  assert.deepEqual(ticks, g.fAxis.ticks.map((f) => String(Math.round(f / g.fAxis.step) * g.pAxis.step)), "labels on the flow grid");
  assert.ok(g.pAxis && g.pAxis.step * g.pAxis.n >= 9);
  assert.equal(g.plotW, 400 - 36 - 72, "room for the second right axis");
  // 0 bar is at the bottom; the label k * step is on the flow line k * fStep.
  const base = 10 + g.plotH;
  assert.ok(Math.abs(g.yP(0) - base) < 1e-9);
  assert.ok(Math.abs(g.yP(g.pAxis.step) - g.yF(g.fAxis.step)) < 1e-9);
  const stats = card._els.stats.innerHTML;
  assert.match(stats, /class="stat pressure"/);
  assert.match(plain(stats), /Pressure\s*9\.0bar\s*max · Ø 8\.4 bar main phase/);
  assert.ok(card._els.stats.classList.contains("p5"));
  assert.match(plain(card._els.detail.innerHTML), /Ø 3\.2 g\/s ±16 %\s*·\s*peak pressure 9\.0 bar/);
  assert.match(card._els.legend.innerHTML, /key pressure/);
  assert.match(card._els.legend.innerHTML, /Pressure \(bar\)/);
  assert.ok(card._els.legend.classList.contains("wrap"));
  assert.match(role(all, "pressure-tick")[0].attrs.fill, /^color-mix\(in srgb, var\(--coffee-assistant-pressure-color/);
  // Only theme colours.
  for (const e of all) for (const k of ["stroke", "fill"]) {
    const v = e.attrs[k];
    if (v === undefined || v === "none") continue;
    assert.match(v, /^(var\(--|color-mix\(in srgb, var\(--)/, `${k}=${v}`);
  }
  scenarios++;
}

// 3. Hover: the pressure at the time in the readout and a marker on the line.
{
  const { card, all } = renderCard((c) => {
    stored(SUMMARY, FULL)(c);
    c._hover = PROFILE[Math.round(10 / 0.25)];
  });
  assert.equal(role(all, "pressure-hover").length, 1, "marker on the pressure line");
  assert.match(card._els.legend.innerHTML, /^<span class="readout">10\.6 s · 3\.2 g\/s.* g · 9\.0 bar<\/span>$/);
  scenarios++;
}

// 4. Clipping: a value above the scale's top is cut by the plot (the y lies
//    above the plot top), values below it are not; the labels stay on the grid.
{
  const high = PRESSURE.map(([t, p]) => [t, t > 8 && t < 12 ? 40 : p]);
  const full = { ...FULL, pressure: high };
  const { card, all } = renderCard(stored(SUMMARY, full));
  const g = card._geometry(card._chartBrew());
  assert.ok(g.yP(g.pAxis.top + 1) < 10, "above the top lies above the plot top");
  assert.ok(Math.abs(g.yP(g.pAxis.top) - 10) < 1e-9, "the scale's top is the plot top");
  assert.equal(role(all, "pressure-line")[0].attrs["clip-path"], "url(#ca-pressure-clip)");
  const clip = all.find((e) => e.tag === "clipPath");
  const rect = clip.children[0];
  assert.equal(Number(rect.attrs.y), 10);
  assert.equal(Number(rect.attrs.height), g.plotH);
  // A machine with a 12 bar valve: a steeper step on the same grid.
  const r = renderCard(stored(SUMMARY, FULL, 12));
  const g12 = r.card._geometry(r.card._chartBrew());
  assert.ok(g12.pAxis.step > g.pAxis.step || g12.pAxis.n * g12.pAxis.step >= 12);
  assert.equal(role(r.all, "pressure-tick").length, g12.fAxis.ticks.length);
  scenarios++;
}

// 5. Sensor loss: the line ends at the last good value, the note under the time says where.
{
  const lostAt = 12.3;
  const sum = { ...SUMMARY, pressure_lost: lostAt };
  const full = { ...FULL, pressure_lost: lostAt, pressure: PRESSURE.filter((p) => p[0] <= 14) };
  const { card, all } = renderCard(stored(sum, full));
  const d = role(all, "pressure-line")[0].attrs.d;
  const g = card._geometry(card._chartBrew());
  const xs = [...d.matchAll(/[MC]?([\d.]+),([\d.]+)/g)].map((m) => Number(m[1]));
  // (Path coordinates carry one decimal.)
  assert.ok(Math.max(...xs) <= g.x(lostAt) + 0.05, "line ends at the loss");
  assert.match(plain(card._els.stats.innerHTML), /pressure sensor lost at 12\.9 s/); // (from the pump start, 0.6 s before the timer start)
  // German.
  const de = renderCard((c) => { c._hass = { language: "de" }; stored(sum, full)(c); });
  assert.match(plain(de.card._els.stats.innerHTML), /Drucksensor ausgefallen bei 12,9 s/);
  assert.match(plain(de.card._els.stats.innerHTML), /Druck/);
  scenarios++;
}

// 6. Brews without the field (old brew, or no sensor): the 1.1.3 card, nothing of pressure.
{
  const old = { ...SUMMARY, pressure_points: undefined, metrics: { first_drop: 7.5, peak_flow: 3.4, mean_flow: 3.2, flow_cv: 0.16 } };
  delete old.pressure_points;
  const full = { ...old, profile: PROFILE };
  // The sensor is set up now (axis known), but this brew has no pressure.
  for (const max of [9, null]) {
    const { card, all } = renderCard(stored(old, full, max));
    assert.equal(role(all, "pressure-line").length, 0);
    assert.equal(role(all, "pressure-tick").length, 0);
    assert.equal(role(all, "pressure-unit").length, 0);
    assert.equal(all.filter((e) => e.tag === "clipPath" && e.attrs.id !== "ca-plot").length, 0, "no pressure or reveal clip");
    assert.ok(!/pressure|Pressure/.test(card._els.stats.innerHTML + card._els.detail.innerHTML + card._els.legend.innerHTML));
    assert.ok(!card._els.stats.classList.contains("p5"));
    assert.ok(!card._els.detail.classList.contains("p3"));
    assert.ok(!card._els.legend.classList.contains("wrap"));
    const g = card._geometry(card._chartBrew());
    assert.equal(g.pAxis, null);
    assert.equal(g.plotW, 400 - 36 - 40, "the 1.1.3 plot width");
    // (30 s on the timer are 30.6 s from the pump start: the next tick.)
    assert.equal(g.tAxis.max, 40);
  }
  scenarios++;
}

// 7. A sensor with no value yet in a stored brew ([]): axis and tile stay, the tile shows a dash.
{
  const sum = { ...SUMMARY, pressure_points: 0, metrics: { ...SUMMARY.metrics, peak_pressure: null, mean_pressure: null } };
  const { card, all } = renderCard(stored(sum, { ...sum, profile: PROFILE, pressure: [] }));
  assert.equal(role(all, "pressure-line").length, 0);
  assert.equal(role(all, "pressure-tick").length, card._geometry(card._chartBrew()).fAxis.ticks.length, "labels on every flow line");
  assert.match(plain(card._els.stats.innerHTML), /Pressure\s*–/);
  assert.ok(!/peak pressure/.test(card._els.detail.innerHTML));
  scenarios++;
}

// 8. Live card: the keys of the stream, current value and maximum so far, the line grows.
{
  const msgStart = {
    type: "live_start", start_ts: 0, dose: 16, points: PROFILE.slice(0, 60), weight: 10, flow: 3.2,
    elapsed: 15, phase: "tail", stop: 15, target: 48,
    pressure_points: PRESSURE.slice(0, 150), max_pressure: 9, pressure: 6.5, pressure_lost: null,
  };
  const { card, all } = renderCard((c) => { c._onLive(msgStart); });
  assert.equal(role(all, "pressure-line").length, 1);
  assert.deepEqual(role(all, "pressure-tick").map((e) => e.textContent), ["0", "3", "6", "9"]);
  const stats = plain(card._els.stats.innerHTML);
  // (1.4.0b6) after the stop (phase tail): the last value up to the stop, not the valve pressure of the message.
  assert.match(stats, /Pressure\s*9\.0bar\s*max 9\.0 bar so far/);
  assert.ok(card._els.stats.classList.contains("p5"));
  // New points are appended, a later value updates the tile.
  card._onLive({ type: "live_points", points: [], pressure_points: [[15.1, 9.2], [15.2, 9.4]], weight: 10, flow: 3.2, elapsed: 15, phase: "tail", stop: 15, pressure: 9.4, pressure_lost: null });
  assert.equal(card._live.pressurePts.length, 152);
  card._renderLiveStats();
  assert.match(plain(card._els.stats.innerHTML), /Pressure\s*9\.0bar\s*max 9\.0 bar so far/, "points after the stop change nothing");
  // The time axis follows a pressure line that runs ahead of the flow points.
  assert.ok(card._liveAxes.t.target >= 20);
  // Sensor loss in the live stream: the note and the line stop, the tile keeps its space (dash).
  card._onLive({ type: "live_points", points: [], weight: 10, flow: 3.2, elapsed: 16, phase: "tail", stop: 16, pressure: null, pressure_lost: 15.2 });
  card._renderLiveStats();
  assert.match(plain(card._els.stats.innerHTML), /pressure sensor lost at 15\.2 s/);
  assert.match(plain(card._els.stats.innerHTML), /Pressure\s*–/);
  card._renderChart();
  scenarios++;
}

// 9. Live card without the keys (no sensor): the 1.1.3 card.
{
  const { card, all } = renderCard((c) => {
    c._onLive({ type: "live_start", start_ts: 0, dose: 16, points: PROFILE.slice(0, 60), weight: 10, flow: 3.2, elapsed: 15, phase: "tail", stop: 15, target: 48 });
  });
  assert.equal(role(all, "pressure-line").length, 0);
  assert.equal(role(all, "pressure-tick").length, 0);
  assert.ok(!/ressure/.test(card._els.stats.innerHTML));
  assert.ok(!card._els.stats.classList.contains("p5"));
  const g = card._geometry(card._chartBrew());
  assert.equal(g.plotW, 400 - 36 - 40);
  scenarios++;
}

// 10. Ready view: with a configured sensor the tile and the axis are already there (space kept).
{
  const ready = renderCard((c) => { c._pressureMax = 9; c._ready = true; c._liveKnown = true; });
  assert.match(plain(ready.card._els.stats.innerHTML), /Pressure\s*–/);
  assert.equal(role(ready.all, "pressure-tick").length, 4);
  const none = renderCard((c) => { c._ready = true; c._liveKnown = true; });
  assert.ok(!/ressure/.test(none.card._els.stats.innerHTML));
  assert.equal(role(none.all, "pressure-tick").length, 0);
  scenarios++;
}

// 11. Provisional brew after live_end keeps the live pressure until the stored one is loaded.
{
  const card = new Card();
  card._load = () => {};
  card._render = () => {};
  card.setConfig({});
  card._onLive({ type: "live_start", start_ts: 0, dose: 16, points: PROFILE.slice(0, 20), weight: 1, flow: 1, elapsed: 5, phase: "brewing", pressure_points: PRESSURE.slice(0, 40), max_pressure: 9, pressure: 3, pressure_lost: null });
  card._onLive({ type: "live_end", brew_id: "n1", brew: { ...SUMMARY, id: "n1" } });
  assert.deepEqual(card._cache.get("n1").pressure, PRESSURE.slice(0, 40));
  scenarios++;
}

// 12. Server-less fallback: no known maximum falls back to the observed peak (4.5 bar: the shared grid takes 5 flow
//     intervals, the least headroom, and the smallest step that covers it on them is 1 bar).
{
  const { all } = renderCard(stored(SUMMARY, { ...FULL, pressure: PRESSURE.map(([t, p]) => [t, p * 0.5]) }, null));
  assert.deepEqual(role(all, "pressure-tick").map((e) => e.textContent), ["0", "1", "2", "3", "4", "5"]);
  scenarios++;
}

// 13. No hard colours in the source.
{
  const src = fs.readFileSync(CARD, "utf8");
  assert.ok(!/(stroke|fill|color)\s*[:=]\s*["']?#[0-9a-fA-F]{3,8}/.test(src), "no hex colours");
  assert.ok(!/rgba?\(/.test(src), "no rgb() colours");
  assert.match(src, /--coffee-assistant-pressure-color, var\(--color-36\)/);
  scenarios++;
}

// 14. Narrow card (390 px): the five tiles wrap in three columns, the sub-lines wrap (no truncation);
//     the wide layout (five columns) and the 1.1.3 four-column grid stay as they were.
{
  const src = fs.readFileSync(CARD, "utf8");
  const block = src.match(/@container \(max-width: 440px\) \{\s*ha-card \.stats\.p5 \{([^}]*)\}\s*ha-card \.stats\.p5 \.stat-note \{([^}]*)\}/);
  assert.ok(block, "a container rule for the five tiles on a narrow card");
  assert.match(block[1], /grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)/);
  assert.match(block[2], /white-space: normal/);
  assert.match(src, /\.stats\.p5 \{ grid-template-columns: repeat\(5, minmax\(0, 1fr\)\); \}/);
  assert.match(src, /\.stats \{ display: grid; grid-template-columns: repeat\(4, minmax\(0, 1fr\)\); gap: 8px; \}/);
  scenarios++;
}

// 15. Pressure colour 4c (1.2.0a2): raspberry (--color-36) after the card token;
//     text in that colour (value, scale) is darkened, line and swatch are not.
{
  const src = fs.readFileSync(CARD, "utf8");
  const PURE = "var(--coffee-assistant-pressure-color, var(--color-36))";
  const TEXT = `color-mix(in srgb, ${PURE} 80%, var(--primary-text-color))`;
  assert.ok(src.includes(`const PRESSURE_COLOR = "${PURE}";`), "token first, --color-36 as fallback");
  assert.ok(!/pressure-color[^"]*info-color/.test(src), "no info-color for pressure");
  assert.ok(src.includes("const PRESSURE_TEXT_COLOR = `color-mix(in srgb, ${PRESSURE_COLOR} 80%, var(--primary-text-color))`;"));
  assert.match(src, /\.stat\.pressure \.value \{ color: \$\{PRESSURE_TEXT_COLOR\}; \}/, "value on top");
  assert.match(src, /\.legend \.pressure \.swatch \{ border-color: \$\{PRESSURE_COLOR\}; \}/, "swatch: pure colour");
  const { all } = renderCard(stored(SUMMARY, FULL));
  for (const r of ["pressure-tick"]) {
    const els = role(all, r);
    assert.ok(els.length > 0, r);
    for (const e of els) assert.equal(e.attrs.fill, TEXT, `${r} uses the text colour`);
  }
  assert.equal(role(all, "pressure-line")[0].attrs.stroke, PURE, "curve: pure colour");
  scenarios++;
}

// 20. Live: the pressure line is shown up to the same end as flow and weight (drawT), its marker is
// interpolated there; once drawT reaches the newest point the clip is the whole plot again.
{
  const msg = {
    type: "live_start", start_ts: 0, dose: 16, points: PROFILE.slice(0, 60), weight: 10, flow: 3.2,
    elapsed: 15, phase: "brewing", stop: null, target: 48,
    pressure_points: PRESSURE.slice(0, 151), max_pressure: 9, pressure: 9, pressure_lost: null,
  };
  const frame = (drawT) => {
    const { card, all } = renderCard((c) => { c._onLive(msg); c._live.drawT = drawT; });
    const clip = all.find((e) => e.attrs.id === "ca-pressure-clip");
    const rect = clip.children[0];
    const dot = all.find((e) => e.tag === "circle" && Number(e.attrs.r) === 3.5);
    return { card, rect, dot };
  };
  const shown = frame(10);
  const full = frame(null);
  const w = (f) => Number(f.rect.attrs.width);
  assert.ok(w(shown) < w(full), "the line is cut at the shown end while it is revealed");
  const cx = (f) => Number(f.dot.attrs.cx);
  const x10 = frame(10).card._geometry(frame(10).card._espBrew()).x(10);
  assert.ok(Math.abs(cx(shown) - x10) < 1e-6, "the marker sits at the shown end");
  assert.ok(cx(shown) < cx(full), "the marker moves on with the shown end");
  // Between two points the marker is interpolated: the ramp 0 to 5 s rises 1.8 bar/s.
  const mid = frame(2.55);
  const cy = Number(mid.dot.attrs.cy);
  const gm = mid.card._geometry(mid.card._espBrew());
  assert.ok(Math.abs(cy - gm.yP(2.55 * 1.8)) < 0.1, "marker value interpolated between points");
  scenarios++;
}

// 21. Live: the server sends closed buckets only, so flow's shown end can pass the newest pressure
// point. The line holds the last value up to that end and the marker sits there; not after a loss.
{
  const msg = {
    type: "live_start", start_ts: 0, dose: 16, points: PROFILE.slice(0, 60), weight: 10, flow: 3.2,
    elapsed: 15, phase: "brewing", stop: null, target: 48,
    pressure_points: PRESSURE.slice(0, 151), max_pressure: 9, pressure: 9, pressure_lost: null,
  };
  const frame = (drawT, lostAt = null) => {
    const { card, all } = renderCard((c) => { c._onLive({ ...msg, pressure_lost: lostAt }); c._live.drawT = drawT; });
    const g = card._geometry(card._espBrew());
    const press = card._espBrew().pressure;
    const hold = role(all, "pressure-hold")[0];
    const dot = all.find((e) => e.tag === "circle" && Number(e.attrs.r) === 3.5);
    return { g, hold, dot, lastP: press[press.length - 1] };
  };
  const a = frame(null);
  const lastT = a.lastP[0];
  const f = frame(lastT + 0.15);
  const y = f.g.yP(f.lastP[1]);
  assert.ok(f.hold && f.hold.attrs.d, "a held piece is drawn");
  assert.equal(f.hold.attrs.d, `M${f.g.x(lastT).toFixed(1)},${y.toFixed(1)}L${f.g.x(lastT + 0.15).toFixed(1)},${y.toFixed(1)}`, "flat from the last value to the shown end");
  assert.ok(Math.abs(Number(f.dot.attrs.cx) - f.g.x(lastT + 0.15)) < 1e-6, "the marker sits at the shown end");
  assert.ok(Math.abs(Number(f.dot.attrs.cy) - y) < 1e-6, "at the held value");
  const e = frame(lastT);
  assert.ok(!e.hold || !e.hold.attrs.d, "no piece when the shown end is the newest point");
  assert.ok(!frame(null).hold.attrs.d, "no piece without a shown end");
  const g2 = frame(lastT + 0.15, lastT - 1);
  assert.ok(!g2.hold, "after a sensor loss nothing is held");
  scenarios++;
}

// 12. Timer stop: pressure after the stop (the sensor then measures against the valve) is
//     neither drawn nor read, in the history, the hover and the live view after the stop.
{
  const STOP = 20;
  const sum = { ...SUMMARY, duration: STOP, shot_time: STOP + 0.6 };
  const full = { ...FULL, duration: STOP };
  const maxX = (all, g) => Math.max(...[...role(all, "pressure-line")[0].attrs.d.matchAll(/[MC]?([\d.]+),([\d.]+)/g)].map((m) => Number(m[1])));
  const { card, all } = renderCard(stored(sum, full));
  const g = card._geometry(card._chartBrew());
  assert.ok(PRESSURE[PRESSURE.length - 1][0] > STOP + 3, "the data runs on after the stop");
  assert.equal(role(all, "timer-stop").length, 1);
  assert.ok(maxX(all, g) <= g.x(STOP) + 0.06, "the line ends at the timer stop");
  assert.ok(maxX(all, g) >= g.x(STOP) - 5, "and reaches it");
  // Hover after the stop: no marker, no value; before it: both.
  const hov = (t) => renderCard((c) => { stored(sum, full)(c); c._hover = [t, 20, 3]; });
  const after = hov(22);
  assert.equal(role(after.all, "pressure-hover").length, 0, "no marker after the stop");
  assert.ok(!/bar/.test(after.card._els.legend.innerHTML), "no pressure in the readout after the stop");
  const before = hov(15);
  assert.equal(role(before.all, "pressure-hover").length, 1);
  assert.match(before.card._els.legend.innerHTML, / bar<\/span>$/);
  // Live, after the stop (phase tail): the same end, nothing held beyond it.
  const live = renderCard((c) => c._onLive({
    type: "live_start", start_ts: 0, dose: 16, points: PROFILE.slice(0, 120), weight: 10, flow: 3.2,
    elapsed: 24, phase: "tail", stop: STOP, target: 48,
    pressure_points: PRESSURE.slice(0, 240), max_pressure: 9, pressure: 6, pressure_lost: null,
  }));
  const gl = live.card._geometry(live.card._espBrew());
  assert.ok(maxX(live.all, gl) <= gl.x(STOP) + 0.06, "live: the line ends at the stop");
  assert.equal(role(live.all, "pressure-hold").length, 0);
  scenarios++;
}

// 13. After the timer stop the pressure tile (live tail and replay) holds the last value up to
//     the stop and its maximum counts the points up to the stop; the axis (peak, time end) too.
{
  const STOP = 20;
  const AFTER = [[21, 14], [30, 12], [60, 13]]; // the valve: above the machine maximum, far later
  const withAfter = PRESSURE.filter((p) => p[0] <= STOP).concat(AFTER);
  const upTo = withAfter.filter((p) => p[0] <= STOP);
  const lastUp = upTo[upTo.length - 1][1];
  const peakUp = Math.max(...upTo.map((p) => p[1]));
  const live = (phase, stop, pts, now) => renderCard((c) => c._onLive({
    type: "live_start", start_ts: 0, dose: 16, points: PROFILE.slice(0, 120), weight: 10, flow: 3.2,
    elapsed: 24, phase, stop, target: 48, pressure_points: pts, max_pressure: 9, pressure: now, pressure_lost: null,
  }));
  // Before the stop: unchanged (the current value of the message, the maximum so far).
  const brewing = live("brewing", null, withAfter, 13);
  assert.match(plain(brewing.card._els.stats.innerHTML), /Pressure\s*13\.0bar\s*max 14\.0 bar so far/);
  // Tail: the value at the stop, the maximum up to it.
  const tail = live("tail", STOP, withAfter, 13);
  assert.match(plain(tail.card._els.stats.innerHTML), new RegExp(`Pressure\\s*${lastUp.toFixed(1)}bar\\s*max ${peakUp.toFixed(1)} bar so far`));
  // Replay of the stored brew, run past its stop.
  const sum = { ...SUMMARY, duration: STOP };
  const rp = renderCard((c) => {
    stored(sum, { ...FULL, duration: STOP, pressure: withAfter })(c);
    c._inView = true;
    c._toggleReplay();
    c._live.startedAt = performance.now() - 70000;
    c._replayTick();
    c._renderLiveStats();
  });
  // The replay ends at the stop: nothing recorded after it is played.
  assert.equal(rp.card._live.phase, "brewing");
  assert.deepEqual(rp.card._live.pressurePts, upTo, "the points up to the stop");
  assert.match(plain(rp.card._els.stats.innerHTML), new RegExp(`Time\\s*${(STOP + 0.6).toFixed(1)}s`), "the clock stands at the brew time");
  assert.match(plain(rp.card._els.stats.innerHTML), new RegExp(`Pressure\\s*${lastUp.toFixed(1)}bar\\s*max ${peakUp.toFixed(1)} bar so far`));
  // The axes: the peak (bar) and the end of the time axis ignore what came after the stop.
  const clean = { ...FULL, duration: STOP, pressure: upTo };
  const a = renderCard(stored(sum, { ...FULL, duration: STOP, pressure: withAfter })).card;
  const b = renderCard(stored(sum, clean)).card;
  const ga = a._geometry(a._chartBrew());
  const gb = b._geometry(b._chartBrew());
  assert.equal(ga.pAxis.top, gb.pAxis.top, "the pressure axis ignores the peak after the stop");
  assert.ok(ga.pAxis.top <= 12, "not scaled to the 14 bar of the valve");
  assert.equal(ga.tMax, gb.tMax, "the time axis ends where it does without the points after the stop");
  scenarios++;
}

// 14. The tile after the stop also when the sensor is lost later; the live axis ignores the valve after the stop.
{
  const STOP = 20;
  const pts = PRESSURE.filter((p) => p[0] <= STOP).concat([[21, 14], [30, 12], [40, 13]]);
  const lastUp = PRESSURE.filter((p) => p[0] <= STOP).pop()[1];
  const peakUp = Math.max(...PRESSURE.filter((p) => p[0] <= STOP).map((p) => p[1]));
  const mk = (extra, points = pts) => renderCard((c) => c._onLive({
    type: "live_start", start_ts: 0, dose: 16, points: PROFILE.slice(0, 120), weight: 10, flow: 3.2,
    elapsed: 24, phase: "tail", stop: STOP, target: 48, pressure_points: points, max_pressure: 9, pressure: 13, pressure_lost: null, ...extra,
  }));
  const lostLater = mk({ pressure_lost: 50 });
  assert.match(plain(lostLater.card._els.stats.innerHTML), new RegExp(`Pressure\\s*${lastUp.toFixed(1)}bar\\s*max ${peakUp.toFixed(1)} bar so far`));
  // Lost before the stop: the dash, as before.
  assert.match(plain(mk({ pressure_lost: 12, pressure: null }).card._els.stats.innerHTML), /Pressure\s*–/);
  // The live pressure axis in the tail is that of the points up to the stop.
  const a = mk({}).card;
  const b = mk({}, pts.filter((p) => p[0] <= STOP)).card;
  assert.ok(a._live.axP <= 12, `axis need ${a._live.axP}: not the 14 bar of the valve`);
  assert.equal(a._live.axP, b._live.axP);
  scenarios++;
}

console.log(`card_pressure_test: ${scenarios} scenarios OK`);
