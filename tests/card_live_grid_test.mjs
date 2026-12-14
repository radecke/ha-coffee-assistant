// Node-only test of the live chart's grid (1.4.0b2): per moment of a live brew - over a sweep of the hardware stage
// (scale only, pump, pressure), the yield (20 - 60 g), the peak flow (1.5 - 6 g/s) and the pressure (6 - 12 bar), the real
// brew of 2026-12-13 stretched to those values and fed like the integration feeds it - the grid decided by _growAxes
// (the card's one decision per moment) holds: no range ever shrinks (flow, weight, pressure), the number of flow
// intervals never returns to one it has left, a change of the grid only comes when the range in force no longer reaches
// what the brew needs, the curves stay inside the ranges, the weight and pressure labels lie on the flow grid's lines.
// Run: node tests/card_live_grid_test.mjs   (also run by test_card.py; CARD_PATH_OVERRIDE tests another card file)
import assert from "node:assert/strict";
import fs from "node:fs";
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
const CARD = process.env.CARD_PATH_OVERRIDE || path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
await import(CARD);
const Card = customElements.get("coffee-assistant-brew-card");
const REAL = JSON.parse(fs.readFileSync(path.join(here, "fixtures/brew_espresso_2026-12-13.json"), "utf8"));

function makeCard() {
  const card = new Card();
  card._render = () => {};
  card._load = () => {};
  card.setConfig({});
  card._schedule = () => {};
  return card;
}

// One brew: {stage, yield, peak, bar}. Returns what happened at every message.
function run(s) {
  const WS = s.yield / 50.4;
  const TS = (3.1 * WS) / s.peak;
  const prof = REAL.profile.map(([t, w, f]) => [+(t * TS).toFixed(2), +(w * WS).toFixed(1), +((f * WS) / TS).toFixed(1)]);
  const press = (REAL.pressure || []).map(([t, v]) => [+(t * TS).toFixed(2), +((v * (s.bar || 9)) / 5.27).toFixed(1)]);
  const pressureOn = s.stage >= 3;
  const card = makeCard();
  card._ready = true;
  const TH = { relay_offset: 0.4, mode: "throttle", applied: true, controlled: true, pump: s.stage >= 2, profile: "x" };
  const base = (t, w, f) => ({ weight: w, flow: f, timer: t, elapsed: t, phase: "brewing", stop: null, cut: null, target: s.yield, target_source: "ratio", throttle: TH, ...(pressureOn ? { pressure: 9, pressure_lost: null } : {}) });
  const steps = [];
  const seen = (t) => {
    const la = card._liveAxes;
    const g = la.grid;
    steps.push({ t, n: g.n, f: g.fAxis.max, w: g.wAxis.max, p: g.pAxis ? g.pAxis.top : null, fT: la.f.target, grid: g, fStep: g.fAxis.step, pLen: pressureOn, l: card._live });
  };
  let sent = 0;
  let sentP = 0;
  card._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [], open_point: null, ...base(0, 0, 0), power_points: [], power_reset: true, flow_phases: [], pressure_phases: [], ...(pressureOn ? { pressure_points: [], max_pressure: s.bar || 9 } : {}) });
  seen(0);
  const tEnd = prof[prof.length - 1][0];
  for (let t = 0.25; t < tEnd + 0.5; t += 0.25) {
    // The backend's push: the buckets closed since the last message are points, the newest sample is the open point.
    const upTo = prof.filter((p) => p[0] <= t);
    const closedTo = upTo.length ? Math.floor(upTo[upTo.length - 1][0] / 0.25) : -1;
    const pts = [];
    while (sent < upTo.length && Math.floor(upTo[sent][0] / 0.25) < closedTo) pts.push(upTo[sent++]);
    const open = upTo.length > sent ? upTo[upTo.length - 1] : null;
    const cur = open || pts[pts.length - 1] || [0, 0, 0];
    const m = { type: "live_points", points: pts, open_point: open, ...base(t, cur[1], cur[2]) };
    if (pressureOn) {
      m.pressure_points = [];
      while (sentP < press.length && press[sentP][0] <= t) m.pressure_points.push(press[sentP++]);
    }
    card._onLive(m);
    seen(t);
  }
  return { steps, card };
}

const SCEN = [];
for (const stage of [1, 2, 3, 4]) for (const y of [20, 30, 40, 50, 60]) for (const peak of [1.5, 2.2, 3, 4, 5, 6]) for (const bar of stage >= 3 ? [6, 9, 12] : [9]) SCEN.push({ stage, yield: y, peak, bar });

let moments = 0;
let minGap = Infinity;
const gaps = [];
let changes = 0;
let nChanged = 0;
const bad = [];
for (const s of SCEN) {
  const { steps, card } = run(s);
  const tag = JSON.stringify(s);
  const left = [];
  let lastChange = null;
  let prev = null;
  for (const st of steps) {
    moments++;
    if (prev) {
      if (st.f < prev.f - 1e-9) bad.push(`${tag} t=${st.t}: the flow range shrank ${prev.f} -> ${st.f}`);
      if (st.w < prev.w - 1e-9) bad.push(`${tag} t=${st.t}: the weight range shrank ${prev.w} -> ${st.w}`);
      if (st.p != null && prev.p != null && st.p < prev.p - 1e-9) bad.push(`${tag} t=${st.t}: the pressure range shrank ${prev.p} -> ${st.p}`);
      if (st.fT < prev.fT - 1e-9) bad.push(`${tag} t=${st.t}: the flow target shrank ${prev.fT} -> ${st.fT}`);
      if (st.n !== prev.n) {
        nChanged++;
        left.push(prev.n);
        if (left.includes(st.n)) bad.push(`${tag} t=${st.t}: n went back to ${st.n} (left: ${left})`);
      }
      if (st.grid !== prev.grid) {
        changes++;
        if (lastChange != null) gaps.push(st.t - lastChange);
        if (process.env.COUNT && lastChange != null && st.t - lastChange < 0.8) console.log(tag, lastChange, st.t, `n ${prev.n}->${st.n} f ${prev.f}->${st.f} w ${prev.w}->${st.w} p ${prev.p}->${st.p}`);
        lastChange = st.t;
      }
    }
    const g = st.grid;
    // Every tick on the flow grid: as many weight (and pressure) intervals as flow intervals.
    assert.equal(g.wAxis.n, g.fAxis.ticks.length - 1, `${tag}: weight labels on the flow lines`);
    if (g.pAxis) assert.equal(g.pAxis.n, g.fAxis.ticks.length - 1, `${tag}: pressure labels on the flow lines`);
    prev = st;
  }
  // The curves stay inside: the ranges reach the highest values (displayed, with the open bucket).
  const l = card._live;
  const series = card._liveSeries();
  const g = steps[steps.length - 1].grid;
  const fPeak = Math.max(...series.map((p) => p[2]));
  const wPeak = Math.max(...series.map((p) => p[1]));
  if (g.fAxis.max < fPeak - 1e-9) bad.push(`${tag}: the flow ${fPeak} is above the range ${g.fAxis.max}`);
  if (g.wAxis.max < wPeak - 1e-9) bad.push(`${tag}: the weight ${wPeak} is above the range ${g.wAxis.max}`);
  if (g.pAxis && l.pressurePts.length) {
    const pPeak = Math.max(...l.pressurePts.map((p) => p[1]));
    if (g.pAxis.top < pPeak - 1e-9) bad.push(`${tag}: the pressure ${pPeak} is above the range ${g.pAxis.top}`);
  }
}
if (process.env.COUNT) console.log(`shortest time between two grid changes ${Math.min(...gaps)} s; `);
if (process.env.COUNT) console.log(`${SCEN.length} brews, ${moments} moments, ${changes} grid changes, ${nChanged} changes of n, ${bad.length} faults`);
assert.ok(gaps.length > 20 && Math.min(...gaps) >= 0.34 - 1e-9, `two grid changes ${Math.min(...gaps)} s apart (a glide is 0.34 s)`);
assert.equal(bad.length, 0, `${bad.length} faults, e.g.:\n${bad.slice(0, 8).join("\n")}`);
console.log(`card live grid: ${SCEN.length} scenarios OK`);
if (process.env.SHOW) {
  for (const s of [{ stage: 1, yield: 50, peak: 2, bar: 9 }, { stage: 4, yield: 36, peak: 3, bar: 9 }, { stage: 1, yield: 36, peak: 3, bar: 9 }, { stage: 4, yield: 20, peak: 1.5, bar: 6 }]) {
    const { steps } = run(s);
    const out = [];
    for (const st of steps) {
      const k = `n${st.n} f0-${st.f} w0-${st.w}${st.p != null ? ` p0-${st.p}` : ""}`;
      if (!out.length || out[out.length - 1].k !== k) out.push({ k, t: st.t });
    }
    console.log(JSON.stringify(s), out.map((o) => `${o.t}s ${o.k}`).join(" | "));
  }
}
