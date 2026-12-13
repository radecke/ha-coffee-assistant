// Browser test (headless Chromium by Playwright) of the replay of a stored
// espresso brew and of the pump line while a brew is drawn (1.3.2): the pump
// line is shown up to the same end as the flow line (never ahead of it,
// never back), has an end dot in the pump colour, the end of the lines moves
// with the replay's clock (no stop each second), and the Start brew switch is
// out of the way during a replay (espresso and pour-over) and back after it.
// Every hardware stage: scale only, pump with the command trace, pump with
// the measured trace. A fake clock drives the frames (60 Hz).
// Run: node tests/card_replay_pump_test.mjs   (also run by test_card.py;
// skips without Playwright / Chromium).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadPlaywright, makePage } from "./pw_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card replay pump: SKIP (Playwright not available)");
  process.exit(0);
}
let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card replay pump: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}
const here = path.dirname(fileURLToPath(import.meta.url));
const POUR = JSON.parse(fs.readFileSync(path.join(here, "fixtures/pourover_replay_stored_2026-12-02.json"), "utf8")).brew;

// A stored espresso brew: the scale's points every 0.3 s (a batch of the
// replay is 0.25 s), pressure, the commanded pump power and the power the pump
// device reported (its own rhythm).
function espresso(stage) {
  const profile = [];
  let w = 0;
  for (let k = 0; k <= 60; k++) {
    const t = +(0.1 + k * 0.3).toFixed(2);
    const f = t < 4 ? 0 : t < 9 ? (t - 4) * 0.5 : 2.5;
    w += f * 0.3;
    profile.push([t, +w.toFixed(1), +f.toFixed(1)]);
  }
  const pressure = [];
  for (let k = 0; k <= 200; k++) pressure.push([+(k * 0.1).toFixed(1), +Math.min(9, k * 0.1 * 1.2).toFixed(1)]);
  const brew = {
    id: "s1", start: "2026-12-13T12:00:00+00:00", duration: 18, dose: 18, yield: 36, ratio: 2, relay_offset: 0.4,
    method: "espresso", profile, pressure, pressure_points: pressure.length,
  };
  if (stage === "scale") return { ...brew, throttle: { mode: "observe", pump: false } };
  const th = { mode: "throttle", applied: true, controlled: true, pump: true, profile: "Lever", power: [[-0.4, 100], [6.1, 60], [11.3, 90]] };
  if (stage === "measured") {
    const m = [];
    for (let k = 0; k < 40; k++) m.push([+(0.1 + k * 0.43).toFixed(2), k < 14 ? 100 - k : 60 + (k % 5) * 3]);
    th.power_measured = m;
  }
  return { ...brew, throttle: th };
}

async function mount(brewDetail) {
  const { ctx, page, errors } = await makePage(browser, 900);
  const summary = { ...brewDetail, points: (brewDetail.profile || []).length };
  delete summary.profile;
  delete summary.pressure;
  if (summary.throttle) {
    summary.throttle = { ...summary.throttle };
    delete summary.throttle.power_measured;
  }
  await page.evaluate(async ({ summary, detail }) => {
    const c = document.createElement("coffee-assistant-brew-card");
    c.setConfig({});
    c.hass = {
      language: "en", locale: { language: "en" },
      states: { "switch.coffee_station_brew": { state: "off", attributes: {} } },
      entities: { "switch.coffee_station_brew": { platform: "coffee_assistant", translation_key: "brew", entity_id: "switch.coffee_station_brew" } },
      connection: { subscribeMessage: async () => () => {}, addEventListener() {}, removeEventListener() {} },
      callWS: async (m) => {
        if (m.type.endsWith("/brews")) return { brews: [summary], pressure: { max_pressure: 9 } };
        if (m.type.endsWith("/brew")) return { brew: detail };
        return {};
      },
    };
    document.getElementById("box").appendChild(c);
    window.__card = c;
    await new Promise((r) => setTimeout(r, 800));
  }, { summary, detail: brewDetail });
  return { ctx, page, errors };
}

// Samples every frame of a replay on the fake clock.
async function installSampler(page) {
  await page.clock.install({ time: 0 });
  // Record at every animation frame of the fake clock.
  await page.evaluate(() => {
    const c = window.__card;
    const step = () => {
      const es = c._es;
      const E = es && es.els;
      const f = { sw: c._els.brewSwitch.classList.contains("hidden"), replay: !!(c._live && c._live.replay) };
      if (E && c._live) {
        const g = c._geometry(c._espBrew());
        const tOf = (x) => (x - g.x(0)) / (g.x(1) - g.x(0));
        const num = (d) => {
          const m = d ? [...d.matchAll(/[ML]([-\d.]+),/g)] : [];
          return m.length ? Number(m[m.length - 1][1]) : null;
        };
        f.flowDot = E.dot && E.dot.getAttribute("display") !== "none" ? tOf(Number(E.dot.getAttribute("cx"))) : null;
        f.hasPumpLine = !!E.pumpLine;
        if (E.pumpLine) {
          const end = num(E.pumpLine.getAttribute("d"));
          const clipped = E.pumpLine.getAttribute("clip-path") === "url(#ca-reveal)";
          const clip = E.revealRect ? Number(E.revealRect.getAttribute("width")) : null;
          f.pumpEnd = end == null ? null : Math.max(0, tOf(clipped && clip != null ? Math.min(end, clip) : end));
          f.pumpStroke = E.pumpLine.getAttribute("stroke");
        }
        if (E.pumpDot) {
          f.pumpDot = E.pumpDot.getAttribute("display") !== "none" ? tOf(Number(E.pumpDot.getAttribute("cx"))) : null;
          f.pumpDotFill = E.pumpDot.getAttribute("fill");
        }
      }
      window.__frames.push(f);
      requestAnimationFrame(step);
    };
    window.__frames = [];
    requestAnimationFrame(step);
  });
}

async function sampleReplay(page, seconds) {
  await installSampler(page);
  const hiddenBefore = await page.evaluate(() => window.__card._els.brewSwitch.classList.contains("hidden"));
  await page.evaluate(() => window.__card.shadowRoot.querySelector(".replay").click());
  for (let s = 0; s < seconds; s++) await page.clock.runFor(1000);
  const frames = await page.evaluate(() => window.__frames);
  return { frames, hiddenBefore };
}

let scenarios = 0;
const STAGES = ["scale", "commanded", "measured"];
for (const stage of STAGES) {
  const { ctx, page, errors } = await mount(espresso(stage));
  const { frames, hiddenBefore } = await sampleReplay(page, 24);
  const play = frames.filter((f) => f.replay);
  assert.ok(play.length > 600, `${stage}: the replay ran (${play.length} frames)`);
  assert.equal(hiddenBefore, false, `${stage}: Start brew shown before the replay`);
  assert.ok(play.every((f) => f.sw), `${stage}: Start brew hidden at every frame of the replay`);
  // The end of the flow line moves with the clock: no stop of three frames or more.
  const dots = play.filter((f) => f.flowDot != null).map((f) => f.flowDot);
  let run = 0;
  let stops = 0;
  for (let i = 1; i < dots.length - 60; i++) {
    if (dots[i] === dots[i - 1]) run++;
    else {
      if (run >= 3 && i > 120) stops++;
      run = 0;
    }
  }
  assert.equal(stops, 0, `${stage}: the shown end of the line stopped ${stops}x (every ~1.5 s: the replay's batches against the scale's rate)`);
  if (stage === "scale") {
    assert.ok(play.every((f) => !f.hasPumpLine && f.pumpDot === undefined), "scale only: no pump line, no pump dot");
  } else {
    const withLine = play.filter((f) => f.pumpEnd != null);
    assert.ok(withLine.length > 400, `${stage}: the pump line is drawn`);
    let prev = -1;
    let ahead = 0;
    let back = 0;
    for (const f of withLine) {
      if (f.flowDot != null && f.pumpEnd > f.flowDot + 0.02) ahead++;
      if (f.pumpEnd < prev - 1e-6) back++;
      prev = f.pumpEnd;
    }
    assert.equal(ahead, 0, `${stage}: the pump line was ahead of the flow line in ${ahead} frames`);
    assert.equal(back, 0, `${stage}: the pump line moved back in ${back} frames`);
    const dotted = withLine.filter((f) => f.pumpDot != null);
    assert.ok(dotted.length > 400, `${stage}: the pump line has an end dot (${dotted.length} frames)`);
    for (const f of dotted) {
      // (After the timer stop the pump line has ended; its dot stays at its end.)
      if (f.flowDot != null && f.flowDot < 17.9) assert.ok(Math.abs(f.pumpDot - f.flowDot) < 0.02, `${stage}: the pump dot sits at the flow dot's time (${f.pumpDot} / ${f.flowDot})`);
    }
    assert.equal(dotted[0].pumpDotFill, dotted[0].pumpStroke, `${stage}: the dot has the pump line's colour token`);
    assert.match(dotted[0].pumpDotFill, /var\(--/, `${stage}: the colour is a theme token`);
  }
  assert.deepEqual(errors, [], `${stage}: no console errors`);
  // After the end of the replay the switch is back.
  const after = frames[frames.length - 1];
  assert.equal(after.replay, false, `${stage}: the replay ended`);
  assert.equal(after.sw, false, `${stage}: Start brew back after the replay`);
  await ctx.close();
  scenarios++;
}

// The live view draws the pump line with the same code: a stream whose newest
// power point is ahead of the newest flow point (the points come in their own
// rhythm) never puts the pump line ahead of the flow line.
{
  const { ctx, page, errors } = await mount(espresso("measured"));
  await installSampler(page);
  await page.evaluate(() => {
    const c = window.__card;
    const th = { relay_offset: 0.4, mode: "throttle", applied: true, controlled: true, pump: true, profile: "Lever" };
    const flowT = (j) => +(0.1 + j * 0.3).toFixed(2);
    let sent = 0;
    let mSent = 0;
    for (let k = 0; k <= 80; k++) {
      const t = k * 0.25;
      setTimeout(() => {
        const pts = [];
        while (flowT(sent) <= t) {
          const f = flowT(sent) < 3 ? 0 : 2.5;
          pts.push([flowT(sent), +(Math.max(0, flowT(sent) - 3) * 2.5).toFixed(1), f]);
          sent++;
        }
        // The measured power: its newest point leads the newest flow point.
        const mp = [];
        while (mSent * 0.37 <= t + 0.2) mp.push([+(mSent++ * 0.37).toFixed(2), 100 - (mSent % 7)]);
        const common = { weight: pts.length ? pts[pts.length - 1][1] : 0, flow: pts.length ? pts[pts.length - 1][2] : 0, timer: t, elapsed: t, phase: "brewing", stop: null, cut: null, target: 36, target_source: "ratio", throttle: th, open_point: null };
        if (k === 0) c._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: pts, ...common, power_points: [[-0.4, 100]], power_reset: true, measured_points: mp, measured_reset: true, flow_phases: [], pressure_phases: [] });
        else c._onLive({ type: "live_points", points: pts, ...common, power_points: [], measured_points: mp });
      }, k * 250);
    }
  });
  for (let s = 0; s < 20; s++) await page.clock.runFor(1000);
  const frames = (await page.evaluate(() => window.__frames)).filter((f) => f.pumpEnd != null);
  assert.ok(frames.length > 400, `live: the pump line is drawn (${frames.length} frames)`);
  let prev = -1;
  let ahead = 0;
  let back = 0;
  for (const f of frames) {
    if (f.flowDot != null && f.pumpEnd > f.flowDot + 0.02) ahead++;
    if (f.pumpEnd < prev - 1e-6) back++;
    prev = f.pumpEnd;
  }
  assert.equal(ahead, 0, `live: the pump line was ahead of the flow line in ${ahead} frames`);
  assert.equal(back, 0, `live: the pump line moved back in ${back} frames`);
  const dotted = frames.filter((f) => f.pumpDot != null);
  assert.ok(dotted.length > 400, `live: the pump line has an end dot (${dotted.length} frames)`);
  for (const f of dotted) if (f.flowDot != null) assert.ok(Math.abs(f.pumpDot - f.flowDot) < 0.02, "live: the pump dot sits at the flow dot's time");
  assert.deepEqual(errors, [], "live: no console errors");
  await ctx.close();
  scenarios++;
}

// Stopping the replay brings the switch back at once; a pour-over replay hides it too.
{
  const { ctx, page } = await mount(espresso("measured"));
  const r = await page.evaluate(async () => {
    const c = window.__card;
    const hidden = () => c._els.brewSwitch.classList.contains("hidden");
    const out = { before: hidden() };
    c.shadowRoot.querySelector(".replay").click();
    await new Promise((x) => setTimeout(x, 400));
    out.during = hidden();
    c.shadowRoot.querySelector(".replay").click();
    await new Promise((x) => setTimeout(x, 100));
    out.stopped = hidden();
    out.live = !!c._live;
    return out;
  });
  assert.deepEqual(r, { before: false, during: true, stopped: false, live: false });
  await ctx.close();
  scenarios++;
}
{
  const { ctx, page } = await mount(POUR);
  const r = await page.evaluate(async () => {
    const c = window.__card;
    const hidden = () => c._els.brewSwitch.classList.contains("hidden");
    const out = { before: hidden() };
    c.shadowRoot.querySelector(".replay").click();
    await new Promise((x) => setTimeout(x, 400));
    out.replaying = !!c._preplay;
    out.during = hidden();
    c.shadowRoot.querySelector(".replay").click();
    await new Promise((x) => setTimeout(x, 100));
    out.stopped = hidden();
    out.replayingAfter = !!c._preplay;
    return out;
  });
  assert.deepEqual(r, { before: false, replaying: true, during: true, stopped: false, replayingAfter: false }, "pour-over replay");
  await ctx.close();
  scenarios++;
}

await browser.close();
console.log(`card replay pump: ${scenarios} scenarios OK`);
