// Browser test (headless Chromium by Playwright) of what the brew card costs
// while a brew runs (1.2.0a3, T3): a 40 s espresso with a pressure line and a
// 3 min pour-over are replayed at realistic rates (live push every 0.25 s,
// pour-over messages at 5 Hz, the 100 ms clocks, frames at 60 Hz) on a fake
// clock with the CPU throttled x4. The script time per frame (the time in the
// card's callbacks, layout work they force included) has to be at least 5
// times below what the card at the start of this run cost (the state of
// 1.1.6b1 with the pressure line, commit 65946e4, measured on the machine
// of the run and scaled by a calibration loop), the chart's SVG is made once,
// and nothing is logged as an error.
// Run: node tests/card_perf_test.mjs   (also run by test_card.py; skips
// without Playwright / Chromium).
import assert from "node:assert/strict";
import { loadPlaywright, makePage, mountCard } from "./pw_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card perf: SKIP (Playwright not available)");
  process.exit(0);
}

// Microseconds of script per displayed frame at the start of the run (commit
// 65946e4, CPU x4), and what the calibration loop took there (ms).
const BASELINE_US = { espresso: 1476, pour: 1431 };
const CALIBRATION_MS = 145;
const FACTOR = 5;

let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card perf: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}

async function replay(scenario) {
  const { ctx, page, errors } = await makePage(browser, 600);
  await page.evaluate(() => {
    window.__svgRoots = 0;
    const orig = document.createElementNS.bind(document);
    document.createElementNS = (ns, tag) => {
      if (tag === "svg") window.__svgRoots++;
      return orig(ns, tag);
    };
  });
  await mountCard(page);
  await page.evaluate(() => { window.__real = performance.now.bind(performance); });
  await page.clock.install({ time: 0 });
  await page.evaluate(() => {
    const real = window.__real;
    window.__acc = 0;
    const wrap = (cb) => (typeof cb === "function" ? function (...a) { const s = real(); try { return cb.apply(this, a); } finally { window.__acc += real() - s; } } : cb);
    for (const name of ["setTimeout", "setInterval", "requestAnimationFrame"]) {
      const o = window[name].bind(window);
      window[name] = (cb, ...r) => o(wrap(cb), ...r);
    }
  });
  await page.evaluate((scenario) => {
    const c = window.__card;
    const msgs = [];
    if (scenario === "espresso") {
      const T = 40, dt = 0.25;
      const flowAt = (t) => (t < 6 ? 0 : t < 12 ? (t - 6) * 0.4 : t < 34 ? 2.4 + 0.2 * Math.sin(t) : Math.max(0, 2.4 - (t - 34) * 0.6));
      let w = 0, pcount = 0;
      const power = [[-0.6, 40]];
      for (let k = 0; k <= T / dt; k++) {
        const t = k * dt, f = flowAt(t);
        w += f * dt;
        const pt = [t, +w.toFixed(2), +f.toFixed(2)];
        const newPower = [];
        for (let j = 0; j < 4; j++) {
          const tt = t - 0.75 + j * 0.25;
          const e = [+tt.toFixed(2), tt < 6 ? 40 : tt < 12 ? 70 : 100];
          power.push(e);
          newPower.push(e);
        }
        const newP = [];
        for (let j = 0; j < (k % 2 ? 3 : 2); j++) {
          const tt = pcount++ * 0.1;
          newP.push([+tt.toFixed(1), +(tt < 3 ? 0.5 : tt < 9 ? Math.min(9, (tt - 3) * 1.5) : tt < 34 ? 9 - 0.05 * (tt - 9) : 3).toFixed(2)]);
        }
        const th = { relay_offset: 0.6, mode: "throttle", applied: true, controlled: true, pump: true, target_time: 30, profile: "Classic 9 bar", phase: t < 6 ? "Preinfusion" : "Brew" };
        const common = { weight: pt[1], flow: pt[2], timer: t, elapsed: t, phase: "brewing", stop: null, cut: null, target: 36, target_source: "ratio", pressure: newP[newP.length - 1][1], pressure_lost: null };
        if (k === 0) msgs.push({ t: 0, m: { type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [pt], pressure_points: newP, max_pressure: 9, ...common, throttle: th, power_points: power.slice(), power_reset: true, flow_phases: [], pressure_phases: [], open_point: null } });
        else msgs.push({ t: k * 250, m: { type: "live_points", points: [pt], pressure_points: newP, ...common, throttle: th, power_points: newPower, open_point: [t + 0.1, +(w + 0.1).toFixed(2), pt[2]] } });
      }
    } else {
      const STEPS = [
        { n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, last: false },
        { n: 2, start: 45, target: 120, flow_min: 5, flow_max: 10, last: false },
        { n: 3, start: 90, target: 200, flow_min: 5, flow_max: 10, last: false },
        { n: 4, start: 130, target: 300, flow_min: 5, flow_max: 10, last: true },
      ];
      const base = { type: "live_pour", entry_id: "e", recipe: "One and Done", temperature: 93, ratio: 15, time_window: { min: 150, max: 190 }, ref_dose: 20, weight: 0, signal: true, discarded: null, bean: "B", grind: 14, grind_step: 1, phase: "running", dose: 20, dose_known: true, total: 300 };
      const flowAt = (t) => (t < 10 ? 6 : t >= 45 && t < 55 ? 7 : t >= 90 && t < 105 ? 6.5 : t >= 130 && t < 150 ? 8 : 0.02);
      let w = 0;
      const pts = [];
      for (let k = 0; k <= 180 / 0.2; k++) {
        const t = +(k * 0.2).toFixed(2), f = flowAt(t);
        w += f * 0.2;
        const bucket = Math.floor(t / 0.5) * 0.5, pt = [bucket, +w.toFixed(1), f];
        if (pts.length && pts[pts.length - 1][0] === bucket) pts[pts.length - 1] = pt; else pts.push(pt);
        const kk = t >= 130 ? 3 : t >= 90 ? 2 : t >= 45 ? 1 : 0;
        const m = { ...base, elapsed: t, water: +w.toFixed(1), flow: f, pour: kk + 1, pours: 4, target: STEPS[kk].target, steps: STEPS.map((s, i) => ({ ...s, state: i < kk ? "done" : i === kk ? "current" : "pending" })), point: pt, next_in: kk < 3 ? STEPS[kk + 1].start - t : null, flow_min: 5, flow_max: 10, brew_id: null };
        if (k === 0) m.profile = [pt];
        msgs.push({ t: k * 200, m });
      }
    }
    for (const { t, m } of msgs) setTimeout(() => c._onLive(m), t);
  }, scenario);
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
  const duration = scenario === "espresso" ? 40000 : 180000;
  const frames = duration / (1000 / 60);
  let svgBefore = null;
  for (let t = 0; t < duration; t += 5000) {
    await page.clock.runFor(5000);
    if (t === 0) svgBefore = await page.evaluate(() => { window.__svg0 = window.__card.shadowRoot.querySelector(".chart svg"); return !!window.__svg0; });
  }
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
  const res = await page.evaluate(() => ({
    acc: window.__acc,
    roots: window.__svgRoots,
    same: window.__svg0 === window.__card.shadowRoot.querySelector(".chart svg"),
  }));
  await ctx.close();
  return { us: (res.acc * 1000) / frames, roots: res.roots, same: res.same && svgBefore, errors };
}

// The calibration: a fixed piece of work, the same throttle.
async function calibrate() {
  const { ctx, page } = await makePage(browser, 300);
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
  const ms = await page.evaluate(() => {
    const s = performance.now();
    let x = 0;
    for (let i = 0; i < 6e6; i++) x += Math.sqrt(i) * Math.sin(i);
    window.__x = x;
    return performance.now() - s;
  });
  await ctx.close();
  return ms;
}

const cal = Math.min(await calibrate(), await calibrate());
const scale = cal / CALIBRATION_MS;
let scenarios = 0;
const lines = [];
for (const scenario of ["espresso", "pour"]) {
  const r = await replay(scenario);
  const budget = (BASELINE_US[scenario] * scale) / FACTOR;
  lines.push(`${scenario} ${r.us.toFixed(0)} us/frame (budget ${budget.toFixed(0)}, start of the run ${(BASELINE_US[scenario] * scale).toFixed(0)}), svg made ${r.roots}x`);
  assert.deepEqual(r.errors, [], `${scenario}: no console errors`);
  assert.equal(r.roots, 1, `${scenario}: the chart's SVG is made once, not per frame`);
  assert.ok(r.same, `${scenario}: the same SVG element at the end as after the first seconds`);
  assert.ok(r.us <= budget, `${scenario}: ${r.us.toFixed(0)} us per frame is above the budget of ${budget.toFixed(0)} us (1/${FACTOR} of the start of the run)`);
  scenarios++;
}
await browser.close();
console.log(lines.join("; "));
console.log(`card perf: ${scenarios} scenarios OK`);
