// Browser test (headless Chromium by Playwright) of the live espresso line's
// end (1.4.0b2): it follows the brew clock minus a lag measured from the
// arrivals, the way the pour-over chart's does, and does not stop about every
// 1.5 s (the beat of the scale's points, ~0.3 s apart, and the integration's
// live push, every 0.25 s: live.py update_message / brew.py live_points_since).
// The stream is made like the backend makes it: samples in their own rhythm,
// 0.25 s buckets (the newest sample of a bucket is its point), at every tick
// the closed buckets since the last one as points and the newest sample of the
// still open bucket as open_point. A jittered variant moves the samples and
// the arrivals. Every hardware stage: scale only, pump (commanded trace), pump
// (measured trace), pressure. A fake clock drives the frames (60 Hz).
// More variants make the stream as faithful as the backend's (live.py rounds
// elapsed to 0.1 s; the 0.25 s tick has any phase against the brew's start;
// arrivals are late by 60 or 150 ms) and add the auto-stop's cut: elapsed
// frozen at the cut while the phase stays brewing and the drips go on for 4 s,
// then the stop. The clock the line follows must not step back on a late
// arrival or a rounded time, nor freeze with the timer.
// Run: node tests/card_live_follow_test.mjs   (also run by test_card.py;
// skips without Playwright / Chromium). CARD_PATH_OVERRIDE tests another card file.
import assert from "node:assert/strict";
import { loadPlaywright, makePage } from "./pw_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card live follow: SKIP (Playwright not available)");
  process.exit(0);
}
const engines = [["chromium", pw.chromium]];
if (pw.webkit) engines.push(["webkit", pw.webkit]);

const REVEAL_MAX_LAG = 1.5;
const STAGES = ["scale", "commanded", "measured", "pressure"];

// Runs one brew's stream on the fake clock; returns the frames of the line's end.
async function runBrew(browser, stage, v) {
  const { ctx, page, errors } = await makePage(browser, 900);
  await page.clock.install({ time: 0 });
  await page.evaluate(({ stage, v, STRONG }) => {
    const jitter = v.sj;
    const c = document.createElement("coffee-assistant-brew-card");
    c.setConfig({});
    c.hass = {
      language: "en", locale: { language: "en" },
      states: { "switch.coffee_station_brew": { state: "on", attributes: {} } },
      entities: { "switch.coffee_station_brew": { platform: "coffee_assistant", translation_key: "brew", entity_id: "switch.coffee_station_brew" } },
      connection: { subscribeMessage: async () => () => {}, addEventListener() {}, removeEventListener() {} },
      callWS: async (m) => (m.type.endsWith("/brews") ? { brews: [], pressure: stage === "pressure" ? { max_pressure: 9 } : {} } : {}),
    };
    document.getElementById("box").appendChild(c);
    window.__card = c;
    // A seeded random (the same stream on every run and engine).
    let seed = jitter ? 7 : 1;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    // The scale's samples: 0.3 s apart (jittered: 0.25 - 0.35 s; JIT=strong: 0.22 - 0.42 s, a gap wider than the last eight
    // leaves a stop of a few frames: the lag has measured nothing wider yet).
    const samples = [];
    for (let t = 0.1; t < 22; t += jitter ? (STRONG ? 0.22 + rnd() * 0.2 : 0.25 + rnd() * 0.1) : 0.3) {
      const f = t < 4 ? 0 : t < 9 ? (t - 4) * 0.55 : 2.75;
      samples.push([+t.toFixed(2), 0, f]);
    }
    let w = 0;
    for (let i = 1; i < samples.length; i++) {
      w += samples[i][2] * (samples[i][0] - samples[i - 1][0]);
      samples[i][1] = +w.toFixed(1);
    }
    const TH = { relay_offset: 0.4, mode: "throttle", applied: true, controlled: true, pump: true, profile: "Lever" };
    const pump = stage === "commanded" || stage === "measured";
    const press = stage === "pressure";
    const buckets = new Map();
    let lastKey = -1;
    let sentKey = -1;
    let sentP = 0;
    const frames = [];
    window.__frames = frames;
    // The backend's elapsed: rounded to 0.1 s; frozen at the cut, and at the stop 4 s later.
    const elapsedOf = (t) => {
      if (v.cut && t > v.cut) return t > v.cut + 4 ? v.cut + 4 : v.cut;
      return v.rnd ? Math.round(t * 10) / 10 : t;
    };
    // Opened mid-brew (v.mid): the first message the card gets is the start with every point so far.
    const kStart = v.mid ? Math.round(v.mid * 4) : 0;
    const sentAll = [];
    const tick = (k) => {
      const t = k * 0.25 + v.ph;
      // The samples that have arrived by now go into their buckets.
      for (const s of samples) {
        if (s[0] > t || s.done) continue;
        s.done = true;
        const key = Math.floor(s[0] / 0.25);
        buckets.set(key, s);
        lastKey = Math.max(lastKey, key);
      }
      const pts = [];
      for (let key = sentKey + 1; key < lastKey; key++) if (buckets.has(key)) pts.push(buckets.get(key).slice());
      sentKey = Math.max(sentKey, lastKey - 1);
      const open = lastKey > sentKey && buckets.has(lastKey) ? buckets.get(lastKey).slice() : null;
      const last = open || (pts.length ? pts[pts.length - 1] : [0, 0, 0]);
      const m = {
        weight: last[1], flow: last[2], timer: t, elapsed: elapsedOf(t), phase: v.cut && t > v.cut + 4 ? "tail" : "brewing", stop: v.cut && t > v.cut + 4 ? v.cut + 4 : null, cut: v.cut && t > v.cut ? v.cut : null, target: 36, target_source: "ratio",
        open_point: open, points: pts,
      };
      if (k < kStart) {
        sentAll.push(...pts);
        return;
      }
      if (k === kStart) m.points = sentAll.concat(pts);
      if (press) {
        m.pressure_points = [];
        while (sentP * 0.1 <= t) m.pressure_points.push([+(sentP * 0.1).toFixed(1), +Math.min(9, sentP * 0.12).toFixed(1)]), sentP++;
        m.pressure = 9;
        m.pressure_lost = null;
      }
      if (pump) {
        m.throttle = TH;
        m.power_points = k === kStart ? [[-0.4, 100], [6.1, 60]] : [];
        if (stage === "measured") m.measured_points = [[+(t).toFixed(2), 80]];
      }
      if (k === kStart) c._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, ...m, power_reset: true, ...(stage === "measured" ? { measured_reset: true } : {}), flow_phases: [], pressure_phases: [], ...(press ? { max_pressure: 9 } : {}) });
      else c._onLive({ type: "live_points", ...m });
    };
    for (let k = 0; k <= 88; k++) {
      // (Jittered: an arrival up to net ms late; its time stays the tick's.)
      setTimeout(() => tick(k), k * 250 + Math.round(v.ph * 1000) + (v.net && k ? Math.round(rnd() * v.net) : 0));
    }
    const step = () => {
      const es = c._es;
      const E = es && es.els;
      const l = c._live;
      if (E && l) {
        const g = c._geometry(c._espBrew());
        const tOf = (x) => (x - g.x(0)) / (g.x(1) - g.x(0));
        const pts = l.points;
        const newest = l.openPt ? l.openPt[0] : pts.length ? pts[pts.length - 1][0] : 0;
        frames.push({
          now: performance.now(),
          dot: E.dot && E.dot.getAttribute("display") !== "none" ? tOf(Number(E.dot.getAttribute("cx"))) : null,
          drawT: l.drawT, newest, tail: l.phase !== "brewing",
        });
      }
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }, { stage, v, STRONG: !!process.env.JIT });
  for (let s = 0; s < 24; s++) await page.clock.runFor(1000);
  const frames = await page.evaluate(() => window.__frames);
  await ctx.close();
  return { frames, errors };
}

// Frames in a row that show the same end while the clock runs (a stop).
function stops(frames, minRun, from = 3000) {
  const sel = frames.filter((f) => f.dot != null && f.now > from && f.now < 21000);
  let run = 0;
  let n = 0;
  for (let i = 1; i < sel.length; i++) {
    if (Math.abs(sel[i].dot - sel[i - 1].dot) < 1e-9) run++;
    else {
      if (run >= minRun) {
        n++;
        if (process.env.DBG) console.log("stop at", Math.round(sel[i].now), "run", run, "drawT", sel[i].drawT.toFixed(2), "newest", sel[i].newest);
      }
      run = 0;
    }
  }
  return n;
}

// The stream variants. sj: the samples' own jitter; ph: the tick's phase against the brew's start (s); net: arrival
// jitter (ms); rnd: elapsed rounded to 0.1 s; run: frames in a row that count as a stop (4; the rounding alone moves it by 3); mid: the card opens at this second (its first message holds every point so far); cut: the auto-stop's cut (s), then 4 s of drips, then the stop.
// `strong`: reported, the lag has measured nothing wider than 150 ms yet (stops are counted, never back/ahead/far asserted).
const VARIANTS = [
  { name: "", sj: false, ph: 0, net: 0, rnd: false, cut: 0 },
  { name: " jittered", sj: true, ph: 0, net: 60, rnd: false, cut: 0 },
  { name: " rounded phase .13", sj: false, ph: 0.13, net: 0, rnd: true, cut: 0, run: 3 },
  { name: " rounded phase .07 jitter 60", sj: true, ph: 0.07, net: 60, rnd: true, cut: 0 },
  { name: " rounded phase .19 jitter 150", sj: true, ph: 0.19, net: 150, rnd: true, cut: 0, strong: true },
  { name: " cut at 15 s, drips", sj: false, ph: 0.09, net: 0, rnd: true, cut: 15 },
  { name: " opened mid-brew at 10 s", sj: false, ph: 0.11, net: 0, rnd: true, cut: 0, mid: 10 },
  { name: " cut at 15 s jitter 60", sj: true, ph: 0.16, net: 60, rnd: true, cut: 15 },
];

let scenarios = 0;
for (const [engine, type] of engines) {
  const browser = await type.launch({ headless: true });
  for (const v of VARIANTS) {
    for (const stage of STAGES) {
      const { frames, errors } = await runBrew(browser, stage, v);
      const tag = `${engine} ${stage}${v.name}`;
      assert.ok(frames.length > (v.mid ? 600 : 1000), `${tag}: the brew ran (${frames.length} frames)`);
      const from = v.mid ? v.mid * 1000 + 100 : 3000;
      const n = stops(frames, v.run || 4, from);
      const lags = frames.filter((f) => f.dot != null && f.now > from && f.now < 21000).map((f) => f.newest - f.drawT).sort((a, b) => a - b);
      const lagText = `lag median ${lags[lags.length >> 1].toFixed(2)} p95 ${lags[Math.floor(lags.length * 0.95)].toFixed(2)} max ${lags[lags.length - 1].toFixed(2)}`;
      if (process.env.COUNT || v.strong) console.log(`${tag}: ${n} stops in 18 s, ${lagText}`);
      if (process.env.COUNT) continue;
      if (!v.strong) assert.equal(n, 0, `${tag}: the end of the line stood still (${v.run || 4} frames or more) ${n}x in 18 s`);
      let prev = -1;
      let back = 0;
      let ahead = 0;
      let far = 0;
      for (const f of frames) {
        if (f.drawT < prev - 1e-9) back++;
        prev = f.drawT;
        if (f.drawT > f.newest + 1e-9) ahead++;
        if (f.newest - f.drawT > REVEAL_MAX_LAG + 1e-6) far++;
      }
      assert.equal(back, 0, `${tag}: the end moved back in ${back} frames`);
      assert.equal(ahead, 0, `${tag}: the end was past the newest point in ${ahead} frames`);
      assert.equal(far, 0, `${tag}: the end was more than ${REVEAL_MAX_LAG} s behind the newest point in ${far} frames`);
      assert.deepEqual(errors, [], `${tag}: no console errors`);
      scenarios++;
    }
  }
  await browser.close();
}
console.log(`card live follow: ${scenarios} scenarios OK`);
