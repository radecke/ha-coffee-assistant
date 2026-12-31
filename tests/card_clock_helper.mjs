// One espresso shot with a pump start, stored and as the live stream sends
// it (made up), and readers for what the card draws of it. Used by
// card_clock_test.mjs and card_replay_view_test.mjs.
import { makePage } from "./pw_helper.mjs";

export const OFF = 0.6; // s from the pump start to the timer start
export const STOP = 34.7; // the brew time: 35.3 s from the pump start
export const END = 41.5; // the last recorded sample (drip)

const round = (v, d = 2) => Math.round(v * 10 ** d) / 10 ** d;

function curves() {
  const profile = [];
  let w = 0;
  for (let i = 0; i * 0.25 <= END; i++) {
    const t = i * 0.25;
    const f = t < 5 ? 0 : t <= STOP ? 1.6 : Math.max(0, 1.6 - (t - STOP) * 0.6);
    w += f * 0.25;
    profile.push([t, round(w, 1), round(f, 1)]);
  }
  const pressure = [];
  for (let i = 0; i * 0.1 <= END + 0.1; i++) {
    const t = round(i * 0.1);
    pressure.push([t, t <= STOP ? round(Math.min(9, t * 1.4), 1) : 3]);
  }
  return { profile, pressure };
}

export function stored({ offset = OFF, pressure: withPressure = true, id = "c1" } = {}) {
  const { profile, pressure } = curves();
  const off = offset ?? 0;
  const brew = {
    id,
    start: "2026-12-21T12:54:00+00:00",
    method: "espresso",
    duration: STOP,
    dose: 18,
    yield: profile[profile.length - 1][1],
    ratio: 2.3,
    target: 46,
    bean: "Bean",
    recipe: "Recipe",
    profile,
    throttle: {
      mode: "throttle", applied: true, controlled: true, pump: true, profile: "Lever", target_time: 31.2,
      power: [[-off, 100], [8.4, 60]],
      phases: [[-off, 0, "Preinfusion", null], [8.4, 1, "Ramp", "duration"]],
    },
    profile_phase_count: 2,
    metrics: {},
  };
  if (offset != null) Object.assign(brew, { relay_offset: offset, shot_time: round(STOP + offset, 1), first_drop_shot: round(5 + offset, 1) });
  if (withPressure) Object.assign(brew, { pressure, pressure_points: pressure.length, metrics: { peak_pressure: 9, mean_pressure: 8.6 } });
  return brew;
}

const hass = () => ({
  language: "en",
  locale: { language: "en" },
  states: {},
  entities: {},
  connection: { subscribeMessage: async () => () => {}, addEventListener() {}, removeEventListener() {} },
  callWS: async () => ({}),
});

async function page(browser, width) {
  const m = await makePage(browser, width);
  await m.page.clock.install({ time: 0 });
  return { ...m };
}

// The card showing the stored brew.
export async function mountStored(browser, brew, width = 600) {
  const m = await page(browser, width);
  const summary = { ...brew, points: brew.profile.length };
  delete summary.profile;
  delete summary.pressure;
  await m.page.evaluate(
    async ({ summary, brew, hass }) => {
      const c = document.createElement("coffee-assistant-brew-card");
      c.setConfig({});
      c.hass = { ...new Function(`return (${hass})()`)(), callWS: async (msg) => (msg.type.endsWith("/brews") ? { brews: [summary], pressure: brew.pressure ? { max_pressure: 9 } : {} } : { brew }) };
      document.getElementById("box").appendChild(c);
      window.__card = c;
    },
    { summary, brew, hass: hass.toString() }
  );
  await m.page.clock.runFor(1500);
  return m;
}

// The card without a backend, fed by the test (live messages).
export async function mountIdle(browser, width = 600) {
  const m = await page(browser, width);
  await m.page.evaluate((hass) => {
    const c = document.createElement("coffee-assistant-brew-card");
    c._load = () => {};
    c._subscribe = () => {};
    c.setConfig({});
    c.hass = new Function(`return (${hass})()`)();
    document.getElementById("box").appendChild(c);
    window.__card = c;
  }, hass.toString());
  await m.page.clock.runFor(200);
  return m;
}

// The stream as the backend sends it: points every 0.25 s with 2-decimal
// times, ``elapsed`` rounded to 0.1 s, messages that arrive unevenly, the
// auto-stop cut at STOP and the drip after it.
export function liveMessages(offset = OFF) {
  const { profile, pressure } = curves();
  const throttle = { relay_offset: offset, mode: "throttle", applied: true, controlled: true, pump: true, profile: "Lever", target_time: 31.2 };
  const jitter = [250, 180, 330, 260, 90, 410, 250, 240];
  const during = [
    [0, { type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [], pressure_points: [], max_pressure: 9, pressure: 0, pressure_lost: null, weight: 0, flow: 0, timer: 0, elapsed: 0, phase: "brewing", stop: null, cut: null, target: 46, target_source: "ratio", throttle, power_points: [[-offset, 100]], power_reset: true, profile_phases: [[-offset, 0, "Preinfusion", null]], profile_phase_count: 2, open_point: null }],
  ];
  let i = 0;
  let p = 0;
  let clock = 0;
  let ramp = false;
  for (let k = 0; clock < 40; k++) {
    const wait = jitter[k % jitter.length];
    clock += wait / 1000;
    const points = [];
    while (i < profile.length && profile[i][0] <= clock) points.push(profile[i++]);
    const pps = [];
    while (p < pressure.length && pressure[p][0] <= clock) pps.push(pressure[p++]);
    const cut = clock >= STOP;
    const msg = { type: "live_points", points, pressure_points: pps, pressure: pps.length ? pps[pps.length - 1][1] : 0, weight: points.length ? points[points.length - 1][1] : 0, flow: 1.6, elapsed: round(Math.min(clock, STOP), 1) };
    if (cut) Object.assign(msg, { cut: STOP, phase: "brewing" });
    if (!ramp && clock >= 8.4) {
      ramp = true;
      msg.profile_phases = [[-offset, 0, "Preinfusion", null], [8.4, 1, "Ramp", "duration"]];
      msg.power_points = [[8.4, 60]];
    }
    during.push([wait, msg]);
  }
  const brew = stored({ offset });
  const summary = { ...brew, points: brew.profile.length };
  delete summary.profile;
  delete summary.pressure;
  during.push([250, { type: "live_points", points: [], elapsed: STOP, stop: STOP, cut: STOP, phase: "tail" }]);
  return { during, end: { type: "live_end", brew_id: brew.id, brew: summary } };
}

// What the espresso chart draws, in px, and the labelled time axis: ``x(s)``
// is where the label of second ``s`` would be.
export const readClock = (p) =>
  p.evaluate(() => {
    const root = window.__card.shadowRoot;
    const svg = root.querySelector(".chart svg");
    const num = (e, a) => (e ? Number(e.getAttribute(a)) : null);
    const ticks = [...svg.querySelectorAll('[data-role="time-tick"]')].map((t) => ({ x: num(t, "x"), v: Number(t.getAttribute("data-v")), s: t.textContent })).sort((a, b) => a.v - b.v);
    const a = ticks[0];
    const b = ticks[ticks.length - 1];
    const ends = (el) => {
      const n = el ? el.getAttribute("d").match(/-?\d+(\.\d+)?/g) : null;
      return n ? [Number(n[0]), Number(n[n.length - 2])] : [null, null];
    };
    const flow = svg.querySelector('path[stroke-width="2.25"]:not([data-layer="ghost"] path)');
    const press = svg.querySelector('[data-role="pressure-line"]:not([data-layer="ghost"] path)');
    const pump = svg.querySelector('[data-role="pump-power"]:not([data-layer="ghost"] path)');
    const tiles = {};
    for (const s of root.querySelectorAll(".stats .stat")) tiles[s.querySelector(".label").textContent.toLowerCase()] = s.querySelector(".value").textContent.trim();
    return {
      ticks,
      per: (b.x - a.x) / (b.v - a.v),
      x0: a.x - a.v * ((b.x - a.x) / (b.v - a.v)),
      padLeft: window.__card._geo.pad.left,
      plotClipLeft: num(svg.querySelector("#ca-plot rect"), "x"),
      stop: num(svg.querySelector('[data-layer="frame"] [data-role="timer-stop"]'), "x1"),
      target: num(svg.querySelector('[data-role="target-time"]'), "x1"),
      phaseLines: [...svg.querySelectorAll('[data-role="phase-line"]')].map((l) => num(l, "x1")),
      flowStart: ends(flow)[0],
      pressureEnd: ends(press)[1],
      pumpStart: ends(pump)[0],
      tiles,
    };
  }).then((r) => ({ ...r, x: (s) => r.x0 + r.per * s }));
