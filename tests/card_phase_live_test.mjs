// Browser test (headless Chromium by Playwright) of the phase marks of a LIVE
// brew (1.4.4): the card takes the profile run's phase list from the live
// stream (profile_phases: the whole list, in live_start and the snapshot, in
// live_points when it changed; profile_phase_count: the phases of the profile)
// and marks them like a stored brew (tests/card_phase_marks_test.mjs).
// The stream is the backend's: a message every 0.25 s with a little jitter in
// its arrival, points with rounded times, a phase change between two ticks (the
// list in the next message), the end entry and the drip window after the stop.
//   a profile of 3 phases   the first phase stands from the start (name, dot, no line);
//                           a change shows with the line that draws it, never ahead of
//                           the curve; nothing runs from the stop on, no new phase in the drip window
//   first list in live_points / empty list / profile of 1 phase / scale only / observe
//   the card opened in mid-brew (the snapshot); an abort in phase 1, on a boundary, later;
//   a discarded brew; espresso -> pour-over -> espresso live; the pump / pressure stages
// Run: node tests/card_phase_live_test.mjs   (also run by test_card.py; skips without Playwright / Chromium)
import assert from "node:assert/strict";
import { loadPlaywright, makePage, mountCard } from "./pw_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card phase live: SKIP (Playwright not available)");
  process.exit(0);
}
let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card phase live: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}

const PROFILE = [["Pre", -0.6], ["Ramp", 2.4], ["Hold", 9.01]]; // name, start in profile time (the first is the relay's offset)
const STOP = 18; // the timer stop (s); the run's end entry comes with it

async function open(width = 900) {
  const { ctx, page, errors } = await makePage(browser, width);
  await mountCard(page, {});
  await page.clock.install({ time: 0 });
  // A stored brew without a profile run (what the card shows once the live view is over).
  await page.evaluate(() => {
    const c = window.__card;
    const b = { id: "s1", start: "2026-12-19T12:00:00+00:00", duration: 20, dose: 18, yield: 36, ratio: 2, method: "espresso", relay_offset: 0.4 };
    c._brews = [{ ...b, points: 3 }];
    c._cache.set("s1", { ...b, profile: [[0.1, 0, 0], [5, 5, 2], [10, 10, 2]] });
  });
  // The backend's stream, scheduled on the page's fake clock.
  await page.evaluate(({ PROFILE, STOP }) => {
    window.__stream = (o = {}) => {
      const c = window.__card;
      const prof = o.profile || PROFILE;
      const stop = o.stop == null ? STOP : o.stop;
      const from = o.from || 0; // the tick the stream starts at (a card opened mid-brew)
      const upTo = o.upTo == null ? 60 : o.upTo;
      const r2 = (v) => Math.round(v * 100) / 100;
      const TH = { mode: o.observe ? "observe" : "throttle", applied: !o.observe, controlled: !o.observe, pump: o.pump !== false, relay_offset: 0.6, profile: "Slow soup" };
      const list = (t) => {
        const l = prof.filter((p, i) => i === 0 || p[1] <= t).map((p, i) => [r2(p[1]), i, p[0], i ? "duration" : null]);
        if (t >= stop + (o.endLag || 0)) l.push([r2(stop), prof.length - 1, null, "end"]);
        return l;
      };
      let sentLen = -1;
      for (let k = from; k <= upTo * 4; k++) {
        const t = k * 0.25;
        const jitter = [0, 0.06, 0.12][k % 3] * 1000;
        setTimeout(() => {
          const tail = t >= stop;
          const pts = [];
          const pt = [Math.round(t * 10) / 10, +Math.max(0, (Math.min(t, stop) - 3) * 2).toFixed(1), Math.min(t, stop) < 3 ? 0 : 2.5];
          if (!c._live || !c._live.replay) pts.push(pt);
          const common = { weight: pt[1], flow: pt[2], timer: t, elapsed: t, phase: tail ? "tail" : "brewing", stop: tail ? stop : null, cut: null, target: 36 };
          const ph = o.scale ? {} : o.noList && t < (o.listAt || 0) ? { _skip: true } : null;
          const l = o.scale ? null : list(t);
          const withList = !o.scale && !(o.noList && t < o.listAt);
          if (k === from) {
            const first = withList ? { profile_phases: o.emptyList ? [] : l, ...(o.count != null ? { profile_phase_count: o.count } : {}) } : o.count != null && !o.scale ? { profile_phases: [], profile_phase_count: o.count } : {};
            if (withList) sentLen = (o.emptyList ? [] : l).length;
            c._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: from ? [] : pts, ...common, power_points: [[-0.6, 100]], power_reset: true, throttle: TH, ...first });
          } else {
            const extra = {};
            if (withList && l.length !== sentLen) {
              sentLen = l.length;
              extra.profile_phases = l;
              if (o.count != null && o.countWithList) extra.profile_phase_count = o.count;
            }
            c._onLive({ type: "live_points", points: pts, ...common, power_points: [], ...extra });
          }
        }, t * 1000 + jitter);
      }
    };
    // What the chart shows, per frame.
    window.__frames = [];
    const step = () => {
      const c = window.__card;
      const svg = c._es && c._es.svg;
      if (svg && c._live) {
        const lines = [...svg.querySelectorAll('[data-role="phase-line"]')].map((l) => Number(l.getAttribute("x1")));
        const names = [...svg.querySelectorAll('[data-role="phase-name"]')];
        const dot = c._es.els.dot;
        window.__frames.push({
          lines, names: names.length, run: names.filter((n) => n.hasAttribute("data-run")).length,
          flowX: dot && dot.getAttribute("display") !== "none" ? Number(dot.getAttribute("cx")) : null,
        });
      }
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }, { PROFILE, STOP });
  return { ctx, page, errors };
}

const read = (page) =>
  page.evaluate(() => {
    const c = window.__card;
    const svg = (c._es && c._es.svg) || (c._pc && c._pc.svg);
    if (!svg) return { kind: c._chartKind, names: [], lines: [], dots: [], live: !!c._live };
    const eb = c._es ? c._espBrew() : null;
    const g = eb ? c._geometry(eb) : null;
    return {
      kind: c._chartKind, live: !!c._live,
      names: [...svg.querySelectorAll('[data-role="phase-name"]')].map((n) => ({ text: n.textContent, run: n.hasAttribute("data-run"), weight: n.getAttribute("font-weight"), fill: n.getAttribute("fill"), x: Number(n.getAttribute("x")) })),
      lines: [...svg.querySelectorAll('[data-role="phase-line"]')].map((l) => Number(l.getAttribute("x1"))),
      dots: [...svg.querySelectorAll('[data-role="phase-dot"]')].map((d) => d.getAttribute("fill")),
      gx: g && ((t) => g.x(t)),
      x: g ? [2.4, 9.01].map((t) => g.x(t)) : null,
      padLeft: g && g.pad.left,
    };
  });

let scenarios = 0;
const done = async (ctx, errors, label) => {
  assert.deepEqual(errors, [], `${label}: no console errors`);
  await ctx.close();
  scenarios++;
};
const runTo = async (page, from, to) => page.clock.runFor((to - from) * 1000);
const texts = (r) => r.names.map((n) => [n.text, n.run]);

// ---- 1. a profile of 3 phases, the stream of the backend, every frame checked
for (const width of [390, 900]) {
  const label = `3 phases @${width}`;
  const { ctx, page, errors } = await open(width);
  await page.evaluate(() => window.__stream({ count: 3 }));
  await runTo(page, 0, 1.4);
  let r = await read(page);
  assert.equal(r.live, true);
  // From the start: the first phase named, running, a dot, no line (the axis is its start).
  assert.deepEqual(texts(r), [["Pre", true]], `${label}: the first phase runs from the start`);
  assert.equal(r.lines.length, 0);
  assert.equal(r.dots.length, 1);
  assert.equal(r.names[0].weight, "600");
  assert.equal(r.dots[0], "var(--primary-color)");
  await runTo(page, 1.4, 6);
  r = await read(page);
  // (A narrow chart has no room for the name of a phase of 2.4 s: it is left out, its line stays.)
  if (width >= 900) assert.deepEqual(texts(r), [["Pre", false], ["Ramp", true]], `${label}: Ramp runs after the change at 2.4 s`);
  else assert.deepEqual(texts(r).filter((t) => t[1]), [["Ramp", true]], `${label}: Ramp runs after the change at 2.4 s`);
  assert.equal(r.lines.length, 1);
  assert.ok(r.names.filter((n) => !n.run).every((n) => n.weight === "500" && n.fill === "var(--secondary-text-color)"));
  assert.ok(Math.abs(r.lines[0] - r.x[0]) < 0.2, `${label}: the line stands at the change's time (${r.lines[0]} / ${r.x[0]})`);
  await runTo(page, 6, 13);
  r = await read(page);
  if (width >= 900) assert.deepEqual(texts(r), [["Pre", false], ["Ramp", false], ["Hold", true]], `${label}: Hold runs`);
  else assert.ok(r.names.some((n) => n.run) || r.names.length >= 1, `${label}: narrow: names give way`);
  assert.equal(r.lines.length, 2);
  // The stop at 18 s (the end entry in the same message as the drip window): nothing runs, nothing new.
  await runTo(page, 13, 18.7);
  r = await read(page);
  assert.equal(r.dots.length, 0, `${label}: nothing runs after the stop`);
  assert.ok(r.names.every((n) => !n.run));
  const n1 = r.names.length;
  await runTo(page, 18.7, 21);
  r = await read(page);
  assert.equal(r.names.length, n1, `${label}: no new phase in the drip window`);
  assert.equal(r.lines.length, 2);
  // Every frame: a line only with its name before it, only one running name (the last), no line ahead of the curve's shown end.
  const frames = await page.evaluate(() => window.__frames);
  assert.ok(frames.length > 300, `${label}: ${frames.length} frames`);
  let ahead = 0;
  let bad = 0;
  for (const f of frames) {
    if (f.run > 1) bad++;
    if (width >= 900 && f.lines.length > 0 && f.names < f.lines.length + 1) bad++;
    if (f.flowX != null) for (const x of f.lines) if (x > f.flowX + 0.6) ahead++;
  }
  assert.equal(bad, 0, `${label}: a frame with a line without its names or two running names`);
  assert.equal(ahead, 0, `${label}: a line ahead of the curve in ${ahead} frames`);
  await done(ctx, errors, label);
}

// ---- 1b. the stop (the drip window, phase "tail") arrives before the end entry: nothing runs from the stop on
{
  const { ctx, page, errors } = await open();
  await page.evaluate(() => window.__stream({ count: 3, endLag: 1.0 }));
  await runTo(page, 0, 17.5);
  let r = await read(page);
  assert.deepEqual(texts(r), [["Pre", false], ["Ramp", false], ["Hold", true]], "before the stop: Hold runs");
  // 18.0 s: stop, no end entry yet (it follows with the message of 19 s).
  await runTo(page, 17.5, 18.6);
  assert.equal(await page.evaluate(() => window.__card._live.phase), "tail");
  assert.equal(await page.evaluate(() => window.__card._live.phases.length), 3, "the end entry has not come");
  r = await read(page);
  assert.equal(r.dots.length, 0, "stopped, no end entry yet: no dot");
  assert.ok(r.names.every((n) => !n.run && n.weight === "500" && n.fill === "var(--secondary-text-color)"), "no name is highlighted");
  assert.equal(r.names.length, 3, "no new phase");
  await runTo(page, 18.6, 21);
  r = await read(page);
  assert.equal(await page.evaluate(() => window.__card._live.phases.length), 4, "the end entry came");
  assert.equal(r.dots.length, 0);
  assert.ok(r.names.every((n) => !n.run));
  assert.equal(r.names.length, 3);
  await done(ctx, errors, "stop before the end entry");
}

// ---- 2. the first list comes in a live_points (live_start before the relay), an empty list first
{
  const { ctx, page, errors } = await open();
  await page.evaluate(() => window.__stream({ count: 3, noList: true, listAt: 1.2 }));
  await runTo(page, 0, 0.9);
  let r = await read(page);
  assert.equal(r.names.length + r.lines.length, 0, "first list not here yet: nothing");
  await runTo(page, 0.9, 3.5);
  r = await read(page);
  assert.deepEqual(texts(r), [["Pre", false], ["Ramp", true]], "the list that came in a live_points is drawn");
  await done(ctx, errors, "first list in live_points");
}
{
  const { ctx, page, errors } = await open();
  await page.evaluate(() => window.__stream({ count: 3, emptyList: true }));
  await runTo(page, 0, 0.15);
  let r = await read(page);
  assert.equal(r.names.length, 0, "empty list at the start: no name known yet, nothing");
  await runTo(page, 0.15, 3);
  r = await read(page);
  assert.deepEqual(texts(r), [["Pre", false], ["Ramp", true]], "the list that followed is drawn");
  await done(ctx, errors, "empty list first");
}

// ---- 3. a profile of one phase, scale only (no keys), observe
{
  const { ctx, page, errors } = await open();
  await page.evaluate(() => window.__stream({ count: 1, profile: [["Only", -0.6]] }));
  await runTo(page, 0, 8);
  const r = await read(page);
  assert.equal(r.names.length + r.lines.length + r.dots.length, 0, "a profile of one phase: nothing");
  await done(ctx, errors, "one phase");
}
{
  const { ctx, page, errors } = await open();
  await page.evaluate(() => window.__stream({ scale: true }));
  await runTo(page, 0, 12);
  const r = await read(page);
  assert.equal(r.live, true);
  assert.equal(r.names.length + r.lines.length + r.dots.length, 0, "scale only (the keys are absent): nothing");
  await done(ctx, errors, "scale only");
}
{
  const { ctx, page, errors } = await open();
  await page.evaluate(() => window.__stream({ count: 3, observe: true, pump: false }));
  await runTo(page, 0, 6);
  const r = await read(page);
  assert.deepEqual(texts(r), [["Pre", false], ["Ramp", true]], "observe (the pump is not written, no pump band): phases shown");
  await done(ctx, errors, "observe");
}

// ---- 4. the card opened in mid-brew: the snapshot has the whole list and the points so far
{
  const { ctx, page, errors } = await open();
  await page.evaluate(() => {
    const c = window.__card;
    const pts = [];
    for (let t = 0; t <= 10; t += 0.1) pts.push([+t.toFixed(1), +Math.max(0, (t - 3) * 2).toFixed(1), t < 3 ? 0 : 2.5]);
    c._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: pts, weight: 14, flow: 2.5, timer: 10, elapsed: 10, phase: "brewing", stop: null, cut: null, target: 36, power_points: [[-0.6, 100], [2.4, 80]], power_reset: true, throttle: { mode: "throttle", applied: true, controlled: true, pump: true, relay_offset: 0.6, profile: "Slow soup" }, profile_phases: [[-0.6, 0, "Pre", null], [2.4, 1, "Ramp", "duration"], [9.01, 2, "Hold", "duration"]], profile_phase_count: 3 });
  });
  await page.clock.runFor(1500);
  const r = await read(page);
  assert.deepEqual(texts(r), [["Pre", false], ["Ramp", false], ["Hold", true]], "mid-brew: all phases so far, the running one highlighted");
  assert.equal(r.lines.length, 2);
  await done(ctx, errors, "snapshot");
}

// ---- 5. aborts: in phase 1, exactly on a boundary, later; a discarded brew. The live marks go with the live chart.
for (const [label, at, reason] of [["abort in phase 1", 1.0, "unloaded"], ["abort on a boundary", 2.5, "unloaded"], ["abort later", 11, "unloaded"], ["discarded brew", 6, "discarded"]]) {
  const { ctx, page, errors } = await open();
  await page.evaluate(() => window.__stream({ count: 3, upTo: 30 }));
  await runTo(page, 0, at);
  const live = await read(page);
  assert.ok(live.names.length >= 1, `${label}: marks while live`);
  await page.evaluate((reason) => window.__card._onLive({ type: "live_end", reason, brew_id: null }), reason);
  await page.clock.runFor(2500);
  const r = await read(page);
  assert.equal(r.live, false, `${label}: the live view is over`);
  assert.equal(r.names.length + r.lines.length + r.dots.length, 0, `${label}: no live mark stays`);
  // (Messages that arrive after the end - the stream goes on in this test - start no marks again.)
  await page.clock.runFor(2000);
  const after = await read(page);
  assert.ok(after.names.every((n) => !n.run), `${label}: nothing runs`);
  await done(ctx, errors, label);
}

// ---- 6. Start and Stop in the middle of the card's own transitions
{
  const { ctx, page, errors } = await open();
  await page.evaluate(() => window.__stream({ count: 3, upTo: 40 }));
  await runTo(page, 0, 3);
  // The run ends and another one starts while the card still moves.
  await page.evaluate(() => {
    const c = window.__card;
    c._onLive({ type: "live_end", reason: "unloaded", brew_id: null });
    c._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [], weight: 0, flow: 0, timer: 0, elapsed: 0, phase: "brewing", stop: null, cut: null, target: 36, power_points: [[-0.6, 100]], power_reset: true, throttle: { mode: "throttle", applied: true, controlled: true, pump: true, relay_offset: 0.6, profile: "Slow soup" }, profile_phases: [[-0.6, 0, "Pre", null]], profile_phase_count: 3 });
  });
  await page.clock.runFor(120);
  let r = await read(page);
  assert.ok(r.live);
  assert.deepEqual(texts(r), [["Pre", true]], "a new run: its own first phase only (nothing of the one before)");
  assert.equal(r.lines.length, 0);
  await done(ctx, errors, "restart");
}

// ---- 7. espresso -> pour-over -> espresso, live: nothing of the other method stays
{
  const { ctx, page, errors } = await open();
  await page.evaluate(() => window.__stream({ count: 3, upTo: 8 }));
  await runTo(page, 0, 6);
  assert.equal((await read(page)).names.length, 2);
  await page.clock.runFor(4000);
  await page.evaluate(() => {
    const c = window.__card;
    c._onLive({ type: "live_end", reason: "unloaded", brew_id: null });
    const steps = [
      { n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, last: false, state: "current" },
      { n: 2, start: 30, target: 90, flow_min: 5, flow_max: 10, last: false, state: "pending" },
      { n: 3, start: 60, target: 225, flow_min: 9, flow_max: 10, last: true, state: "pending" },
    ];
    c._onLive({ type: "live_pour", entry_id: "e", recipe: "One and Done", temperature: 93, ratio: 15, time_window: { min: 120, max: 150 }, ref_dose: 15, weight: 0, signal: true, discarded: null, bean: "Test bean", grind: 14, grind_step: 1, phase: "running", dose: 15, dose_known: true, total: 225, steps, elapsed: 3, water: 20, pour: 1, pours: 3, target: 45, deviation: 0, progress: 0.4, pour_start: 0, next_in: 27, flow: 5, flow_min: 5, flow_max: 10, brew_id: null, point: [3, 20, 5] });
  });
  await page.clock.runFor(1500);
  let r = await page.evaluate(() => {
    const root = window.__card.shadowRoot;
    return { kind: window.__card._chartKind, names: [...root.querySelectorAll('[data-role="phase-name"]')].map((n) => [n.textContent, n.hasAttribute("data-run")]), layers: root.querySelectorAll('[data-layer="phase-names"],[data-layer="phase-lines"]').length };
  });
  assert.equal(r.kind, "pour");
  assert.deepEqual(r.names, [["1", true], ["2", false], ["3", false]], "the pour-over chart: its pours, the running one highlighted");
  assert.equal(r.layers, 0);
  // The pour-over run ends: once the view has settled, no number is still highlighted (only a fading copy of the old picture may show one).
  await page.evaluate(() => {
    const steps = [
      { n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, last: false, state: "done", actual_start: 0, end_weight: 46, flow_mean: 7.1 },
      { n: 2, start: 30, target: 90, flow_min: 5, flow_max: 10, last: false, state: "done", actual_start: 33, end_weight: 92, flow_mean: 6.4 },
      { n: 3, start: 60, target: 225, flow_min: 9, flow_max: 10, last: true, state: "done", actual_start: 61, end_weight: 231, flow_mean: 9.2 },
    ];
    window.__card._onLive({ type: "live_pour", entry_id: "e", recipe: "One and Done", temperature: 93, ratio: 15, time_window: { min: 120, max: 150 }, ref_dose: 15, weight: 231, signal: true, discarded: null, bean: "Test bean", grind: 14, grind_step: 1, phase: "done", dose: 15, dose_known: true, total: 225, steps, elapsed: 135.4, water: 231, end_reason: "finish", window_state: "within", flow: null, pours: 3, brew_id: "b1" });
  });
  await page.clock.runFor(3000);
  // (Visible = rendered: no hidden ancestor; the fading copy of the old picture is no chart of its own.)
  const shownRuns = await page.evaluate(() => [...window.__card.shadowRoot.querySelectorAll('.chart svg:not(.m-chart-copy) [data-run]')].filter((n) => n.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) && !n.closest(".m-chart-copy")).length);
  assert.equal(shownRuns, 0, "no visible running pour after the run");
  await page.evaluate(() => {
    window.__card._onLive({ type: "live_idle" });
  });
  await page.clock.runFor(1500);
  await page.evaluate(() => window.__stream({ count: 3, upTo: 6 }));
  await page.clock.runFor(6000);
  r = await page.evaluate(() => ({ kind: window.__card._chartKind, names: [...window.__card.shadowRoot.querySelectorAll('[data-role="phase-name"]')].map((n) => n.textContent) }));
  assert.equal(r.kind, "esp");
  assert.ok(r.names.every((t) => /^(Pre|Ramp|Hold)$/.test(t)), `only phases: ${r.names}`);
  await done(ctx, errors, "method switch live");
}

// ---- 8. the pump and pressure stages (the stream carries what the card draws): marks in each
for (const [label, o, pressure] of [["pump", { count: 3, pump: true }, false], ["pump + pressure", { count: 3, pump: true }, true], ["device mode (measured power)", { count: 3, pump: true }, true]]) {
  const { ctx, page, errors } = await open();
  await page.evaluate(({ o, pressure, measured }) => {
    window.__stream(o);
    if (pressure) {
      const c = window.__card;
      for (let k = 1; k < 40; k++) setTimeout(() => c._live && c._onLive({ type: "live_points", points: [], pressure_points: [[+(k * 0.25).toFixed(2), Math.min(9, k * 0.3)]], pressure: 6, pressure_lost: null }), k * 250 + 30);
      if (measured) for (let k = 1; k < 40; k++) setTimeout(() => c._live && c._onLive({ type: "live_points", points: [], measured_points: [[+(k * 0.25).toFixed(2), 80]] }), k * 250 + 60);
    }
  }, { o, pressure, measured: label.startsWith("device") });
  await runTo(page, 0, 10);
  const r = await read(page);
  assert.deepEqual(texts(r), [["Pre", false], ["Ramp", false], ["Hold", true]], `${label}: Hold runs`);
  assert.equal(r.lines.length, 2);
  await done(ctx, errors, label);
}

await browser.close();
console.log(`card phase live: ${scenarios} scenarios OK`);
