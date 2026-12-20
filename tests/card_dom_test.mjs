// Browser test (headless Chromium by Playwright) of the brew card's persistent
// charts and live tiles (1.2.0a3, T3): the pour-over chart's persistent
// elements draw what the markup function draws (pixel for pixel; the markup
// function stays the reference), a chart built up through many updates is the
// one built at once, the same for the espresso chart and the figure tiles of a
// live brew, the shown end of the live line is a clip (and none at rest), the
// picked point of a stored brew, no frames or clocks while the card is out of
// sight (hidden tab, scrolled away) and one redraw when it is back.
// Run: node tests/card_dom_test.mjs   (also run by test_card.py; skips without
// Playwright / Chromium).
import assert from "node:assert/strict";
import { loadPlaywright, makePage, mountCard } from "./pw_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card dom: SKIP (Playwright not available)");
  process.exit(0);
}
let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card dom: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}
let scenarios = 0;
const allErrors = [];

// 1. The pour-over chart: persistent elements against the markup function.
{
  const { ctx, page, errors } = await makePage(browser, 600);
  const STEPS = [
    { start: 0, target: 45, band: [5, 10] },
    { start: 30, target: 90, band: [5, 10] },
    { start: 60, target: 225, band: [9, 10] },
  ];
  const curve = (until) => {
    const pts = [];
    let w = 0;
    for (let t = 0; t <= until + 1e-9; t += 0.5) {
      const f = t < 6.5 ? 7.5 : t >= 40 && t < 44.5 ? 11.8 : t >= 62 && t < 75.5 ? 9.2 : 0;
      if (t > 0) w += f * 0.5;
      pts.push([t, Math.round(w * 10) / 10, f]);
    }
    return pts;
  };
  const specs = {
    ready: { mode: "ready", steps: STEPS, zeit: [120, 150], pts: [] },
    history: { mode: "history", steps: STEPS, zeit: [120, 150], pts: curve(135), end: 135 },
    liveMid: { mode: "live", steps: STEPS, zeit: [120, 150], pts: curve(66), now: [66.4, 140, 9.2, 66, 140], cur: 2 },
    liveEarly: { mode: "live", steps: STEPS, zeit: [120, 150], pts: curve(12), now: [12.3, 38, 7.5, 12, 38], cur: 0 },
    liveNoPoints: { mode: "live", steps: STEPS, zeit: null, pts: [], now: [1.2, 0, 0, null, 0], cur: 0 },
    countdown: { mode: "live", steps: STEPS, zeit: [120, 150], pts: [], now: [-3.2, 0, 0], cur: 0, pre: 5, preLeft: 3.2 },
    glide: { mode: "live", steps: STEPS, zeit: [120, 150], pts: curve(66), now: [66.4, 140, 9.2, 66, 140], cur: 2, axes: { tMax: 90, wMax: 150, fMax: 9, tMin: 0 } },
    noZeit: { mode: "history", steps: STEPS.slice(0, 2), zeit: null, pts: curve(100), end: 100 },
  };
  // (One chart at a time: ids repeat in two charts, and the second would use the first one's pattern.)
  const draw = (mode, name, W) =>
    page.evaluate(({ specs, mode, name, W }) => {
      const { Chart, svg, fitNames } = customElements.get("coffee-assistant-brew-card").pourChart;
      const labels = { zone: "Target time", end: "End", aria: "chart" };
      const fmt = (v, d) => Number(v).toFixed(d);
      const host = document.getElementById("box");
      host.innerHTML = "";
      const el = document.createElement("div");
      el.id = "chart";
      el.style.cssText = `width:${W}px;height:300px;background:#fff`;
      host.append(el);
      if (mode === "persistent") new Chart(el).update(specs[name], W, 300, labels, fmt);
      else {
        // (The markup function's names are cut by the estimate; the page's chart cuts them by the drawn text: the same step here.)
        el.innerHTML = svg(specs[name], W, 300, labels, fmt);
        fitNames(el);
      }
    }, { specs, mode, name, W }).then(() => page.locator("#chart").screenshot());
  let identical = 0;
  let total = 0;
  for (const name of Object.keys(specs)) {
    for (const W of [400, 600]) {
      total++;
      const a = await draw("persistent", name, W);
      const b = await draw("markup", name, W);
      if (Buffer.compare(a, b) === 0) identical++;
      else assert.fail(`pour-over chart ${name} at ${W}: the persistent chart does not draw what the markup function draws`);
    }
  }
  assert.equal(identical, total);
  // Built up through many updates (the axes glide, the curve and the marker move) = built at once.
  const same = await page.evaluate(({ STEPS, points }) => {
    const { Chart } = customElements.get("coffee-assistant-brew-card").pourChart;
    const labels = { zone: "Target time", end: "End", aria: "chart" };
    const fmt = (v, d) => Number(v).toFixed(d);
    const a = document.createElement("div");
    const b = document.createElement("div");
    document.body.append(a, b);
    const chart = new Chart(a);
    let spec;
    for (let i = 4; i < points.length; i += 3) {
      const visible = points.slice(0, i + 1);
      const last = visible[visible.length - 1];
      spec = { mode: "live", steps: STEPS, zeit: [120, 150], pts: visible, curve: { pts: points, rev: 1, end: last[0] }, now: [last[0] + 0.3, last[1], last[2], last[0], last[1]], cur: last[0] >= 60 ? 2 : last[0] >= 30 ? 1 : 0, axes: i < 60 ? { tMax: 100 + i, wMax: 120 + i, fMax: 6, tMin: 0 } : undefined };
      chart.update(spec, 600, 300, labels, fmt);
    }
    new Chart(b).update(spec, 600, 300, labels, fmt);
    return a.innerHTML === b.innerHTML;
  }, { STEPS, points: curve(135) });
  assert.ok(same, "a chart updated many times is the chart built at once");
  allErrors.push(...errors);
  await ctx.close();
  scenarios++;
}

// 2. The espresso chart and the figure tiles of a live brew, built up message
//    by message, are those of a card that got the whole state at once; the
//    shown end of the line is a clip while it moves, none at rest.
{
  const { ctx, page, errors } = await makePage(browser, 600);
  await mountCard(page);
  const r = await page.evaluate(async () => {
    const mk = () => {
      const c = document.createElement("coffee-assistant-brew-card");
      c._load = () => {};
      c._subscribe = () => {};
      c.setConfig({});
      c.hass = { language: "en", locale: { language: "en" }, states: {}, entities: {}, connection: { subscribeMessage: async () => () => {}, addEventListener() {}, removeEventListener() {} }, callWS: async () => ({}) };
      document.getElementById("box").appendChild(c);
      return c;
    };
    const strip = (html) => html.replace(/<rect x="0" y="0"[^>]*>/, "");
    const TH = { relay_offset: 0.6, mode: "throttle", applied: true, controlled: true, pump: true, target_time: 30, profile: "Classic 9 bar" };
    const pts = [];
    let w = 0;
    for (let i = 0; i <= 120; i++) { const f = i < 24 ? 0 : 2 + 0.3 * Math.sin(i / 5); w += f * 0.25; pts.push([i * 0.25, +w.toFixed(2), +f.toFixed(2)]); }
    const pp = [];
    for (let i = 0; i <= 300; i++) pp.push([+(i * 0.1).toFixed(1), +Math.min(9, i * 0.08).toFixed(2)]);
    const power = [[-0.6, 40], [6, 40], [8, 100], [20, 70]];
    const common = (n) => ({ weight: pts[n][1], flow: pts[n][2], timer: pts[n][0], elapsed: pts[n][0] + 0.1, phase: "brewing", stop: null, cut: null, target: 36, target_source: "ratio", pressure: pp[Math.round(n * 2.5)][1], pressure_lost: null });
    const A = mk();
    A._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: pts.slice(0, 10), pressure_points: pp.slice(0, 25), max_pressure: 9, ...common(9), throttle: TH, power_points: power.slice(0, 2), power_reset: true, flow_phases: [], pressure_phases: [], open_point: null });
    const states = [];
    for (let n = 10; n <= 120; n += 2) {
      A._onLive({ type: "live_points", points: pts.slice(n, n + 2), pressure_points: pp.slice(Math.round(n * 2.5), Math.round((n + 2) * 2.5)), ...common(Math.min(120, n + 1)), ...(n === 20 ? { power_points: [power[2]] } : n === 40 ? { power_points: [power[3]] } : {}), open_point: null });
      if (n === 60) {
        // mid-motion: the shown end behind the newest point
        A._live.drawT = pts[n][0] - 1;
        A._renderChart();
        const svg = A.shadowRoot.querySelector(".chart svg");
        const flow = svg.querySelector('path[stroke-width="2.25"]');
        states.push({ clip: flow.getAttribute("clip-path"), width: Number(svg.querySelector("#ca-reveal rect").getAttribute("width")) });
      }
    }
    A._live.drawT = pts[pts.length - 1][0];
    // (The axes ease towards their targets over frames; at rest they are there.)
    for (const ax of Object.values(A._liveAxes)) ax.cur = ax.target;
    A._renderChart();
    A._renderLiveStats();
    const svgA = A.shadowRoot.querySelector(".chart svg");
    const rest = svgA.querySelector('path[stroke-width="2.25"]');
    const B = mk();
    B._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: pts, pressure_points: pp, max_pressure: 9, ...common(120), throttle: TH, power_points: power, power_reset: true, flow_phases: [], pressure_phases: [], open_point: null });
    B._live.drawT = pts[pts.length - 1][0];
    B._renderChart();
    B._renderLiveStats();
    const same = {
      // (Not counting the size the unused clip rect kept from the moving line.)
      chart: strip(A.shadowRoot.querySelector(".chart").innerHTML) === strip(B.shadowRoot.querySelector(".chart").innerHTML),
      stats: A.shadowRoot.querySelector(".stats").innerHTML === B.shadowRoot.querySelector(".stats").innerHTML,
      legend: A.shadowRoot.querySelector(".legend").innerHTML === B.shadowRoot.querySelector(".legend").innerHTML,
    };
    return { states, restClip: rest.getAttribute("clip-path"), same, tiles: A.shadowRoot.querySelectorAll(".stats .stat").length, svgs: A.shadowRoot.querySelectorAll(".chart svg").length, statsFirst: A.shadowRoot.querySelector(".stats").innerHTML.slice(0, 80) };
  });
  assert.equal(r.states[0].clip, "url(#ca-reveal)", "moving: the line is clipped at its shown end");
  assert.ok(r.states[0].width > 0 && r.states[0].width < 560, `the clip stops inside the plot (${r.states[0].width})`);
  assert.equal(r.restClip, null, "at rest: no clip");
  assert.equal(r.svgs, 1);
  assert.equal(r.tiles, 5, "four figures and the pressure");
  assert.ok(r.same.chart, "the chart built message by message is the one built at once");
  assert.ok(r.same.stats, "the figure tiles written by their changes are those written whole");
  assert.ok(r.same.legend);
  allErrors.push(...errors);
  await ctx.close();
  scenarios++;
}

// 3. The figure tiles are written by their texts: the tile elements stay.
{
  const { ctx, page, errors } = await makePage(browser, 600);
  await mountCard(page);
  const r = await page.evaluate(() => {
    const c = window.__card;
    c._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [[0, 0, 0], [0.25, 0, 0]], weight: 0, flow: 0, timer: 0, elapsed: 0.3, phase: "brewing", stop: null, cut: null, target: 36, target_source: "ratio", throttle: null, open_point: null });
    c._renderLiveStats();
    const stats = c.shadowRoot.querySelector(".stats");
    const before = [...stats.children];
    const values = (s) => [...s.querySelectorAll(".value")].map((v) => v.textContent);
    const v0 = values(stats);
    c._onLive({ type: "live_points", points: [[0.5, 1, 4]], weight: 1, flow: 4, elapsed: 2.4, open_point: null });
    c._renderLiveStats();
    const same = [...stats.children].every((el, i) => el === before[i]);
    return { same, v0, v1: values(stats), note: stats.querySelectorAll(".stat-note")[2].textContent };
  });
  assert.ok(r.same, "the tile elements stay, only their texts change");
  assert.notDeepEqual(r.v0, r.v1);
  assert.match(r.note, /target 36[.,]0 g/);
  allErrors.push(...errors);
  await ctx.close();
  scenarios++;
}

// 4. A stored brew's picked point: the chart stays, the hover layer fills and empties.
{
  const { ctx, page, errors } = await makePage(browser, 600);
  await mountCard(page);
  const r = await page.evaluate(async () => {
    const c = window.__card;
    const profile = [];
    for (let i = 0; i <= 120; i++) { const t = i * 0.25; profile.push([t, t < 7 ? 0 : +((t - 7) * 1.6).toFixed(1), t < 7 ? 0 : 3.2]); }
    const b = { id: "b1", start: "2026-12-04T14:15:00+01:00", dose: 16, yield: 47.9, ratio: 2.99, duration: 30, relay_offset: 0.6, shot_time: 25.6, metrics: {}, throttle: null };
    c._brews = [b];
    c._index = 0;
    c._cache.set("b1", { ...b, profile });
    c._render();
    await new Promise((res) => setTimeout(res, 50));
    const box = c.shadowRoot.querySelector(".chart");
    const svg = box.querySelector("svg");
    const rect = box.getBoundingClientRect();
    box.dispatchEvent(new PointerEvent("pointermove", { clientX: rect.left + 200, clientY: rect.top + 50, bubbles: true }));
    const hover = svg.querySelector('g[data-layer="hover"]').children.length;
    box.dispatchEvent(new PointerEvent("pointerleave", { bubbles: true }));
    const left = svg.querySelector('g[data-layer="hover"]').children.length;
    return { hover, left, same: box.querySelector("svg") === svg, svgs: box.querySelectorAll("svg").length };
  });
  assert.ok(r.hover >= 3, `a picked point draws its markers (${r.hover})`);
  assert.equal(r.left, 0, "leaving the chart takes them away");
  assert.ok(r.same && r.svgs === 1, "the same SVG throughout");
  allErrors.push(...errors);
  await ctx.close();
  scenarios++;
}

// 5. Out of sight: no frames, no clocks (a hidden tab; a card scrolled out of the viewport);
//    back in sight: one redraw at the state it has now.
{
  const { ctx, page, errors } = await makePage(browser, 600);
  await page.evaluate(() => {
    window.__raf = 0;
    const o = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb) => { window.__raf++; return o(cb); };
    window.__hidden = false;
    Object.defineProperty(document, "hidden", { get: () => window.__hidden, configurable: true });
  });
  await mountCard(page);
  await page.evaluate(() => {
    const c = window.__card;
    c._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [[0, 0, 0], [0.25, 0, 0]], weight: 0, flow: 0, timer: 0, elapsed: 0.3, phase: "brewing", stop: null, cut: null, target: 36, target_source: "ratio", throttle: null, open_point: null });
    c._onLive({ type: "live_points", points: [[0.5, 1, 2]], weight: 1, flow: 2, elapsed: 0.6, open_point: null });
  });
  await page.waitForTimeout(250);
  const running = await page.evaluate(() => ({ raf: window.__raf, clock: !!window.__card._clock }));
  assert.ok(running.clock, "a live brew runs its clock");
  // Hidden tab.
  await page.evaluate(() => { window.__hidden = true; document.dispatchEvent(new Event("visibilitychange")); });
  const hidden0 = await page.evaluate(() => ({ raf: window.__raf, clock: !!window.__card._clock }));
  assert.equal(hidden0.clock, false, "the clock stops with the tab");
  const dBefore = await page.evaluate(() => window.__card.shadowRoot.querySelector('.chart path[stroke-width="2.25"]').getAttribute("d"));
  await page.evaluate(() => {
    const c = window.__card;
    for (let i = 0; i < 6; i++) c._onLive({ type: "live_points", points: [[0.75 + i * 0.25, 2 + i, 2]], weight: 2 + i, flow: 2, elapsed: 0.85 + i * 0.25, open_point: null });
  });
  await page.waitForTimeout(300);
  const hidden1 = await page.evaluate(() => ({ raf: window.__raf }));
  assert.equal(hidden1.raf, hidden0.raf, "no frames while the tab is hidden, whatever arrives");
  // Back: one redraw to the state of now.
  await page.evaluate(() => { window.__hidden = false; document.dispatchEvent(new Event("visibilitychange")); });
  await page.waitForTimeout(400);
  const back = await page.evaluate(() => ({ raf: window.__raf, clock: !!window.__card._clock, d: window.__card.shadowRoot.querySelector('.chart path[stroke-width="2.25"]').getAttribute("d") }));
  assert.ok(back.clock, "the clock runs again");
  assert.ok(back.raf > hidden1.raf, "a frame draws the card again");
  assert.notEqual(back.d, dBefore, "the chart shows the points that came meanwhile");
  // Scrolled out of the viewport (IntersectionObserver).
  await page.evaluate(() => { window.__card.parentElement.style.marginTop = "4000px"; });
  await page.waitForTimeout(400);
  const away = await page.evaluate(() => ({ inView: window.__card._inView, clock: !!window.__card._clock }));
  assert.equal(away.inView, false, "scrolled away: not in view");
  assert.equal(away.clock, false, "scrolled away: no clock");
  await page.evaluate(() => window.__card.scrollIntoView());
  await page.waitForTimeout(400);
  const near = await page.evaluate(() => ({ inView: window.__card._inView, clock: !!window.__card._clock }));
  assert.ok(near.inView && near.clock, "in view again: the clock runs");
  allErrors.push(...errors);
  await ctx.close();
  scenarios++;
}

// 6. The chart box changes hands: live espresso -> the stored brew (live_end) ->
//    a pour-over run -> back to the history; always one SVG, the right one.
{
  const { ctx, page, errors } = await makePage(browser, 600);
  await mountCard(page);
  const r = await page.evaluate(async () => {
    const c = window.__card;
    const box = c.shadowRoot.querySelector(".chart");
    const info = () => ({ svgs: box.querySelectorAll("svg").length, reveal: !!box.querySelector("#ca-reveal"), hatch: !!box.querySelector("[data-role=\"band-hatch\"]"), aria: (box.querySelector("svg") || { getAttribute: () => null }).getAttribute("aria-label") });
    const out = [];
    c._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [[0, 0, 0], [0.25, 0, 0], [0.5, 1, 4]], weight: 1, flow: 4, timer: 0.5, elapsed: 0.6, phase: "brewing", stop: null, cut: null, target: 36, target_source: "ratio", throttle: null, open_point: null });
    out.push(info());
    c._onLive({ type: "live_end", brew_id: "b9", brew: { id: "b9", start: "2026-12-04T14:15:00+01:00", dose: 18, yield: 36, ratio: 2, duration: 28, shot_time: 27.5, metrics: {}, throttle: null }, reason: null });
    out.push(info());
    const STEPS = [{ n: 1, start: 0, target: 45, flow_min: 5, flow_max: 10, state: "current" }, { n: 2, start: 30, target: 90, flow_min: 5, flow_max: 10, state: "pending" }];
    c._onLive({ type: "live_pour", phase: "running", recipe: "R", dose: 15, dose_known: true, total: 90, steps: STEPS, elapsed: 5, water: 20, pour: 1, pours: 2, target: 45, flow: 5, point: [5, 20, 5], profile: [[0, 0, 0], [5, 20, 5]], time_window: { min: 100, max: 130 }, ratio: 15, brew_id: null });
    out.push(info());
    c._onLive({ type: "live_pour", phase: "idle" });
    out.push(info());
    return out;
  });
  assert.deepEqual(r.map((x) => x.svgs), [1, 1, 1, 1], "one SVG at every step");
  assert.equal(r[0].reveal, true, "live: the espresso chart with its reveal clip");
  assert.equal(r[1].reveal, false, "the stored brew: no live clip");
  assert.match(r[1].aria, /Flow/);
  assert.equal(r[2].hatch, true, "the pour-over chart");
  assert.ok(!r[3].hatch && !r[3].reveal, "back at the history");
  allErrors.push(...errors);
  await ctx.close();
  scenarios++;
}

await browser.close();
assert.deepEqual([...new Set(allErrors)], [], "no console errors");
console.log(`card dom: ${scenarios} scenarios OK`);
