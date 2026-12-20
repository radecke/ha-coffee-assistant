// Browser test (headless Chromium by Playwright) of the phase marks in the
// brew chart (1.4.4): a dashed line at every phase boundary, the phase's name
// at the top of the plot behind it; the same block marks the pours of a
// pour-over chart (their numbers, no strip above the plot).
//   stored brew      3 phases = 2 lines + 3 names (the real brew of 2026-12-20:
//                    the time base is that of the pump power, profile time); one
//                    phase, no profile, scale only: nothing; observe: shown
//   hardware stages  scale only / pump (commanded) / pump (measured) / pressure sensor,
//                    each with a profile (marks) and without (none)
//   narrow           a name too long for its phase is cut with an ellipsis, a name
//                    that cannot fit one character is left out (its line stays)
//   replay           the phases come in by the clock, the running one is bold with
//                    a dot; nothing after the run's end (auto stop, drip window)
//   pour-over        numbers in the plot like names, lines like the phases', no strip,
//                    the running pour highlighted (replay), none highlighted stored
//   method switch    espresso <-> pour-over with the card open: nothing of the other stays
//   colours          theme tokens only; they follow the theme (light, dark, a theme
//                    without "modes": the card page sets the bare tokens)
// The live stream's own list (the live message) is the next step; the live
// cases here set the card's list by hand (``_live.phases``).
// Run: node tests/card_phase_marks_test.mjs   (also run by test_card.py; skips without Playwright / Chromium)
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadPlaywright, makePage } from "./pw_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card phase marks: SKIP (Playwright not available)");
  process.exit(0);
}
let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card phase marks: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}
const here = path.dirname(fileURLToPath(import.meta.url));
const POUR = JSON.parse(fs.readFileSync(path.join(here, "fixtures/pourover_replay_stored_2026-12-02.json"), "utf8")).brew;
const REAL = JSON.parse(fs.readFileSync(path.join(here, "fixtures/brew_espresso_2026-12-13.json"), "utf8"));

// The phase list of the real brew of 2026-12-20 12:15 (relay_offset 0.55; raw/ha-snapshots/2026-12-20-coffee-assistant-phasen-im-diagramm.md):
// the first entry is -relay_offset (the run's own 0), the unnamed last one is the end.
const PHASES = [[-0.55, 0, "Sättigen", null], [8.96, 1, "Pause", "volumetric"], [12.01, 2, "Bezug", "duration"], [28.48, 2, null, "end"]];

// A stored espresso brew of 32 s (the points every 0.3 s) with the throttle record of a hardware stage.
function espresso(stage, phases = PHASES, id = "e1") {
  const profile = [];
  let w = 0;
  for (let k = 0; k <= 106; k++) {
    const t = +(0.1 + k * 0.3).toFixed(2);
    const f = t < 4 ? 0 : t < 9 ? (t - 4) * 0.5 : 2.5;
    w += f * 0.3;
    profile.push([t, +w.toFixed(1), +f.toFixed(1)]);
  }
  const pressure = [];
  for (let k = 0; k <= 320; k++) pressure.push([+(k * 0.1).toFixed(1), +Math.min(9, k * 0.1 * 1.2).toFixed(1)]);
  const brew = { id, start: "2026-12-20T12:15:00+00:00", duration: 30, dose: 18, yield: 36, ratio: 2, relay_offset: 0.55, method: "espresso", profile };
  if (stage !== "scale" && stage !== "none") Object.assign(brew, { pressure, pressure_points: pressure.length });
  if (stage === "none") return brew;
  if (stage === "scale") return { ...brew, throttle: { mode: "observe", pump: false, controlled: false, ...(phases ? { phases } : {}) } };
  const th = { mode: "throttle", applied: true, controlled: true, pump: true, profile: "Slow soup", power: [[-0.55, 100], [8.96, 0], [12.01, 80]], ...(phases ? { phases } : {}) };
  if (stage === "measured") th.power_measured = [[0.1, 100], [5, 99], [9.2, 0], [12.3, 79], [20, 80]];
  return { ...brew, throttle: th };
}

async function mount(details, width = 900, opts = {}) {
  const { ctx, page, errors } = await makePage(browser, width, opts);
  const list = [].concat(details);
  const summaries = list.map((d) => {
    const s = { ...d, points: (d.profile || []).length };
    delete s.profile;
    delete s.pressure;
    if (s.throttle) {
      s.throttle = { ...s.throttle };
      delete s.throttle.power_measured;
    }
    return s;
  });
  await page.evaluate(async ({ summaries, list }) => {
    const c = document.createElement("coffee-assistant-brew-card");
    c.setConfig({});
    c.hass = {
      language: "en", locale: { language: "en" },
      states: { "switch.coffee_station_brew": { state: "off", attributes: {} } },
      entities: { "switch.coffee_station_brew": { platform: "coffee_assistant", translation_key: "brew", entity_id: "switch.coffee_station_brew" } },
      connection: { subscribeMessage: async () => () => {}, addEventListener() {}, removeEventListener() {} },
      callWS: async (m) => {
        if (m.type.endsWith("/brews")) return { brews: summaries, pressure: { max_pressure: 9 } };
        if (m.type.endsWith("/brew")) return { brew: list.find((b) => b.id === m.brew_id) || list[0] };
        return {};
      },
    };
    document.getElementById("box").appendChild(c);
    window.__card = c;
    await new Promise((r) => setTimeout(r, 800));
  }, { summaries, list });
  return { ctx, page, errors };
}

// What the chart shows of the marks (espresso or pour-over chart, whichever is drawn).
const read = (page) =>
  page.evaluate(() => {
    const c = window.__card;
    const svg = (c._es && c._es.svg) || (c._pc && c._pc.svg);
    if (!svg) return null;
    const num = (v) => (v == null ? null : Number(v));
    const lines = [...svg.querySelectorAll('[data-role="phase-line"]')].map((l) => ({
      x: num(l.getAttribute("x1")), x2: num(l.getAttribute("x2")), y1: num(l.getAttribute("y1")), y2: num(l.getAttribute("y2")),
      stroke: l.getAttribute("stroke"), dash: l.getAttribute("stroke-dasharray"), o: num(l.getAttribute("stroke-opacity")),
    }));
    const names = [...svg.querySelectorAll('[data-role="phase-name"]')].map((t) => ({
      text: t.textContent, x: num(t.getAttribute("x")), y: num(t.getAttribute("y")), fill: t.getAttribute("fill"), weight: t.getAttribute("font-weight"),
      run: t.hasAttribute("data-run"), size: num(t.getAttribute("font-size")), style: t.getAttribute("style"), phase: num(t.getAttribute("data-phase")),
      cfill: getComputedStyle(t).fill, w: t.getComputedTextLength(),
    }));
    const dots = [...svg.querySelectorAll('[data-role="phase-dot"]')].map((d) => ({ cx: num(d.getAttribute("cx")), cy: num(d.getAttribute("cy")), r: num(d.getAttribute("r")), fill: d.getAttribute("fill") }));
    const g = c._es ? c._geometry(c._espBrew()) : c._pc ? c._pourGeometry(c._pourChartSpec(), c._width || 300) : null;
    // The old strip: faint lines of the secondary colour above the plot.
    const strip = [...svg.querySelectorAll('line[stroke-opacity="0.22"]')].length;
    // Order in the plot: lines under the curves, names over them.
    const kids = c._es ? [...c._es.els.plot.children].map((n) => n.getAttribute("data-layer") || n.getAttribute("data-role") || n.tagName.toLowerCase()) : null;
    const colours = [...svg.querySelectorAll('[data-role^="phase-"]')].flatMap((n) => [n.getAttribute("fill"), n.getAttribute("stroke")]).filter(Boolean);
    return {
      kind: c._chartKind, lines, names, dots, strip, kids, colours, width: Number(svg.getAttribute("width")),
      g: g && { padLeft: g.pad.left, padTop: g.pad.top, plotW: g.plotW, plotH: g.plotH, band: g.band, x: [3, 8.96, 12.01, 28.48, 6, 6.2].map((t) => g.x(t)), tMin: g.tMin },
      layers: [...svg.querySelectorAll('[data-layer="phase-names"],[data-layer="phase-lines"]')].length,
    };
  });

let scenarios = 0;
const done = async (ctx, errors, label) => {
  assert.deepEqual(errors, [], `${label}: no console errors`);
  await ctx.close();
  scenarios++;
};
const TOKEN = /^var\(--[a-z-]+/;

// ---- 1. a stored brew with three phases, at several chart widths, with and without a pump band
for (const width of [390, 768, 1180]) {
  for (const stage of ["scale", "commanded", "measured"]) {
    const label = `stored ${stage} @${width}`;
    const { ctx, page, errors } = await mount(espresso(stage), width);
    const r = await read(page);
    assert.equal(r.kind, "esp", label);
    assert.equal(r.lines.length, 2, `${label}: 2 lines for 3 phases (none at the axis)`);
    // The time base is the pump power's (profile time): the boundary of the real brew at 8.96 s and 12.01 s.
    assert.ok(Math.abs(r.lines[0].x - r.g.x[1]) < 0.1 && Math.abs(r.lines[1].x - r.g.x[2]) < 0.1, `${label}: the lines stand at 8.96 s and 12.01 s of the chart's axis (${r.lines.map((l) => l.x)} vs ${r.g.x})`);
    const y2 = r.g.padTop + r.g.plotH + (r.g.band ? r.g.band - 2 : 0);
    for (const l of r.lines) {
      assert.equal(l.x, l.x2, `${label}: vertical`);
      assert.equal(l.y1, r.g.padTop, `${label}: from the plot's top`);
      assert.ok(Math.abs(l.y2 - y2) < 0.11, `${label}: to the pump band's baseline (${l.y2} / ${y2})`);
      assert.equal(l.dash, "3 3");
      assert.match(l.stroke, TOKEN);
    }
    assert.equal(stage === "scale", r.g.band === 0, `${label}: the band is there with a pump only`);
    // The names: at the top of the plot, behind their boundary; none highlighted in a stored brew.
    assert.ok(r.names.every((n) => !n.run && n.weight === "500" && n.fill === "var(--secondary-text-color)" && n.y === r.g.padTop + 15), `${label}: names in the secondary colour, 500, at the top`);
    assert.equal(r.dots.length, 0, `${label}: no dot in a stored brew`);
    assert.ok(r.names.every((n) => /paint-order:stroke/.test(n.style)), `${label}: the halo`);
    assert.ok(Math.abs(r.names[0].x - (r.g.padLeft + 6)) < 0.11, `${label}: the first name starts behind the axis`);
    for (const n of r.names.filter((q) => q.phase > 0)) assert.ok(Math.abs(n.x - (r.lines[n.phase - 1].x + 6)) < 0.11, `${label}: a name starts behind its boundary`);
    if (width >= 768) assert.deepEqual(r.names.map((n) => n.text), ["Sättigen", "Pause", "Bezug"], `${label}: 3 names`);
    else assert.ok(r.names.length >= 1 && r.names.length <= 3, `${label}: names fit or give way`);
    // Under the curves: the lines come before the area and the curves in the plot; the names after them.
    const iL = r.kids.indexOf("phase-lines");
    const iN = r.kids.indexOf("phase-names");
    assert.ok(iL >= 0 && iL < r.kids.length && iN > iL, `${label}: layers ${r.kids}`);
    const flowAt = r.kids.findIndex((k) => k === "path");
    assert.ok(flowAt < 0 || iL < flowAt, `${label}: lines under the curves`);
    assert.ok(iN > r.kids.lastIndexOf("path"), `${label}: names over the curves`);
    assert.ok(r.colours.every((c) => TOKEN.test(c)), `${label}: colours ${r.colours} are theme tokens`);
    await done(ctx, errors, label);
  }
}

// ---- 2. nothing: one phase, no profile, no throttle record, an empty list
const NONE = {
  "one phase": espresso("commanded", [[-0.55, 0, "Bezug", null], [28.48, 0, null, "end"]]),
  "one phase, no end entry": espresso("commanded", [[-0.55, 0, "Bezug", null]]),
  "scale only, no profile": espresso("scale", null),
  "pump, no profile": espresso("commanded", null),
  "no throttle record": espresso("none"),
  "empty list": espresso("measured", []),
  "unnamed entries": espresso("measured", [[-0.55, 0, null, null], [9, 1, "", null], [12, 2, null, "end"]]),
};
for (const [name, brew] of Object.entries(NONE)) {
  const { ctx, page, errors } = await mount(brew);
  const r = await read(page);
  assert.equal(r.lines.length + r.names.length + r.dots.length, 0, `${name}: no marks`);
  assert.equal(r.layers, 0, `${name}: no layer without marks`);
  await done(ctx, errors, name);
}

// ---- 3. observe (the profile is computed, the pump not written): shown, like the dashed pump line
{
  const b = espresso("commanded");
  b.throttle = { ...b.throttle, mode: "observe", applied: false, controlled: false };
  const { ctx, page, errors } = await mount(b);
  const r = await read(page);
  assert.equal(r.lines.length, 2);
  assert.deepEqual(r.names.map((n) => n.text), ["Sättigen", "Pause", "Bezug"], "observe shows the phases");
  await done(ctx, errors, "observe");
}

// ---- 4. the real brew of the fixture (phases from the throttle record), every stage of the motion test
{
  for (const stage of ["observe", "pump", "pump+pressure", "measured"]) {
    const b = structuredClone(REAL);
    const th = b.throttle;
    if (stage === "observe") { th.pump = false; th.mode = "observe"; delete th.power; delete th.power_measured; delete b.pressure; }
    if (stage === "pump") { th.pump = true; delete th.power_measured; delete b.pressure; }
    if (stage === "pump+pressure") { th.pump = true; delete th.power_measured; }
    const { ctx, page, errors } = await mount(b, 900);
    const r = await read(page);
    assert.deepEqual(r.names.map((n) => n.text), ["Fill", "Bloom", "Peak", "Decline"], `real ${stage}`);
    assert.equal(r.lines.length, 3, `real ${stage}: 3 lines for the 4 named phases`);
    await done(ctx, errors, `real ${stage}`);
  }
}

// ---- 5. narrow: a cut name, a name left out (its line stays)
{
  const phases = [[-0.55, 0, "Ein sehr langer Phasenname", null], [6, 1, "Zwei", "volumetric"], [6.2, 2, "Dritte Phase", "duration"], [28.48, 2, null, "end"]];
  const { ctx, page, errors } = await mount(espresso("commanded", phases), 390);
  const r = await read(page);
  assert.equal(r.lines.length, 2, "both boundaries have a line");
  const byPhase = Object.fromEntries(r.names.map((n) => [n.phase, n]));
  assert.ok(byPhase[0].text.endsWith("…") && byPhase[0].text.length < "Ein sehr langer Phasenname".length, `cut with an ellipsis: ${byPhase[0].text}`);
  assert.ok(byPhase[0].x + byPhase[0].w <= r.lines[0].x + 0.5, "the cut name ends before the next boundary");
  assert.equal(byPhase[1], undefined, "a phase of 0.2 s has no room for a character and the ellipsis: no name");
  assert.ok(byPhase[2] && byPhase[2].text.length >= 2, "the next phase has its name");
  await done(ctx, errors, "narrow");
}

// ---- 6. replay: the phases come in by the clock, the running one is bold with a dot
{
  const { ctx, page, errors } = await mount(espresso("commanded"), 900);
  await page.clock.install({ time: 0 });
  await page.evaluate(() => window.__card.shadowRoot.querySelector(".replay").click());
  let elapsed = 0;
  const to = async (sec) => {
    await page.clock.runFor((sec - elapsed) * 1000);
    elapsed = sec;
    return read(page);
  };
  let r = await to(5);
  assert.equal(r.names.length + r.lines.length, 0, "replay at 5 s: one phase so far: nothing");
  r = await to(10);
  assert.deepEqual(r.names.map((n) => [n.text, n.run]), [["Sättigen", false], ["Pause", true]], "replay at 10 s: Pause runs");
  assert.equal(r.lines.length, 1);
  assert.equal(r.dots.length, 1);
  const run = r.names.find((n) => n.run);
  assert.equal(run.weight, "600");
  assert.equal(run.fill, "var(--primary-text-color)");
  assert.equal(r.names[0].fill, "var(--secondary-text-color)");
  assert.equal(r.dots[0].fill, "var(--primary-color)", "the dot has the flow colour");
  assert.equal(r.dots[0].r, 3);
  assert.ok(r.dots[0].cx > run.x + run.w - 0.6 && r.dots[0].cx < run.x + run.w + 12, `the dot follows the name (${r.dots[0].cx} / ${run.x + run.w})`);
  r = await to(14);
  assert.deepEqual(r.names.map((n) => [n.text, n.run]), [["Sättigen", false], ["Pause", false], ["Bezug", true]], "replay at 14 s: Bezug runs");
  assert.equal(r.lines.length, 2);
  r = await to(29.4);
  // After the run's end entry (28.48 s) - the auto stop's drip window - nothing is running and nothing new came.
  assert.deepEqual(r.names.map((n) => [n.text, n.run]), [["Sättigen", false], ["Pause", false], ["Bezug", false]], "replay in the drip window: no running phase, no new one");
  assert.equal(r.lines.length, 2);
  assert.equal(r.dots.length, 0);
  for (let i = 0; i < 12; i++) await page.clock.runFor(1000);
  r = await read(page);
  assert.equal(await page.evaluate(() => !!window.__card._live), false, "the replay is over");
  assert.deepEqual(r.names.map((n) => n.text), ["Sättigen", "Pause", "Bezug"], "back to the stored view: all phases, none highlighted");
  assert.ok(r.names.every((n) => !n.run));
  await done(ctx, errors, "replay");
}

// ---- 6b. replay of a brew without a profile run (scale only) and stopping a replay half-way
{
  const { ctx, page, errors } = await mount(espresso("scale", null), 900);
  await page.clock.install({ time: 0 });
  await page.evaluate(() => window.__card.shadowRoot.querySelector(".replay").click());
  await page.clock.runFor(10000);
  const r = await read(page);
  assert.equal(r.names.length + r.lines.length, 0, "replay without a profile: no marks");
  await done(ctx, errors, "replay, scale only");
}
{
  const { ctx, page, errors } = await mount(espresso("commanded"), 900);
  await page.clock.install({ time: 0 });
  await page.evaluate(() => window.__card.shadowRoot.querySelector(".replay").click());
  await page.clock.runFor(10000);
  assert.equal((await read(page)).dots.length, 1);
  await page.evaluate(() => window.__card.shadowRoot.querySelector(".replay").click());
  await page.clock.runFor(1500);
  const r = await read(page);
  assert.ok(r.names.every((n) => !n.run) && r.dots.length === 0, "stopped: back to the stored view, nothing highlighted");
  assert.equal(r.names.length, 3);
  await done(ctx, errors, "replay stopped");
}

// ---- 7. a live run with the card's list (set by hand until the live message carries it): only begun phases, the running one highlighted; the end
{
  const { ctx, page, errors } = await mount(espresso("commanded"), 900);
  const live = (phases, extra = {}) =>
    page.evaluate(({ phases, extra }) => {
      const c = window.__card;
      if (!c._live) {
        c._onLive({ type: "live_start", live_format: 2, start_ts: 0, dose: 18, points: [[0.1, 0, 0], [3, 0, 0], [10, 8, 2]], weight: 8, flow: 2, timer: 10, elapsed: 10, phase: "brewing", stop: null, cut: null, target: 36, power_points: [[-0.55, 100]], power_reset: true, throttle: { mode: "throttle", pump: true, controlled: true, relay_offset: 0.55, profile: "Slow soup" } });
      }
      c._live.phases = phases;
      Object.assign(c._live, extra);
      c._renderChart();
    }, { phases, extra });
  const names = async () => (await read(page));
  await live([[-0.55, 0, "Sättigen", null]]);
  let r = await names();
  assert.equal(r.names.length + r.lines.length, 0, "live, first phase only: nothing (one phase)");
  await live([[-0.55, 0, "Sättigen", null], [8.96, 1, "Pause", "volumetric"]]);
  r = await names();
  assert.deepEqual(r.names.map((n) => [n.text, n.run]), [["Sättigen", false], ["Pause", true]]);
  assert.equal(r.lines.length, 1);
  assert.equal(r.dots.length, 1);
  await live([[-0.55, 0, "Sättigen", null], [8.96, 1, "Pause", "volumetric"], [12.01, 2, "Bezug", "duration"]]);
  r = await names();
  assert.deepEqual(r.names.map((n) => [n.text, n.run]), [["Sättigen", false], ["Pause", false], ["Bezug", true]]);
  // The run ended (the unnamed entry): nothing running, no new phase, while the drip window goes on (phase "tail").
  await live([[-0.55, 0, "Sättigen", null], [8.96, 1, "Pause", "volumetric"], [12.01, 2, "Bezug", "duration"], [28.48, 2, null, "end"]], { phase: "tail", stop: 28.4 });
  r = await names();
  assert.deepEqual(r.names.map((n) => [n.text, n.run]), [["Sättigen", false], ["Pause", false], ["Bezug", false]]);
  assert.equal(r.lines.length, 2);
  assert.equal(r.dots.length, 0);
  await done(ctx, errors, "live (list by hand)");
}

// ---- 8. pour-over: numbers in the plot, the same lines, no strip; the running pour highlighted (replay), none stored
for (const width of [390, 900]) {
  const label = `pour-over @${width}`;
  const { ctx, page, errors } = await mount(POUR, width);
  let r = await read(page);
  assert.equal(r.kind, "pour", label);
  const steps = await page.evaluate(() => window.__card._pourChartSpec().steps.length);
  assert.equal(r.names.length, steps, `${label}: a number per pour`);
  assert.deepEqual(r.names.map((n) => n.text), Array.from({ length: steps }, (_, i) => String(i + 1)));
  assert.equal(r.strip, 0, `${label}: no strip lines above the plot`);
  assert.ok(r.lines.every((l) => l.dash === "3 3" && /^var\(--/.test(l.stroke)), `${label}: the same dashed lines`);
  assert.equal(r.lines.length, steps - 1, `${label}: no line at the axis`);
  assert.ok(r.names.every((n) => !n.run && n.size === 11.5 && n.weight === "500"), `${label}: the style of a phase name, none highlighted stored`);
  await page.clock.install({ time: 0 });
  await page.evaluate(() => window.__card.shadowRoot.querySelector(".replay").click());
  await page.clock.runFor(1000);
  r = await read(page);
  const cur = await page.evaluate(() => window.__card._pourChartSpec().cur);
  assert.deepEqual(r.names.map((n) => n.run), r.names.map((_, i) => i === cur), `${label}: the running pour is highlighted (${cur + 1})`);
  assert.equal(r.dots.length, 1);
  assert.equal(r.names.find((n) => n.run).weight, "600");
  await page.clock.runFor(70000);
  r = await read(page);
  const cur2 = await page.evaluate(() => window.__card._pourChartSpec().cur);
  assert.ok(r.names.length === steps && r.names.findIndex((n) => n.run) === cur2 && cur2 > cur, `${label}: the highlight moved on to pour ${cur2 + 1}`);
  await done(ctx, errors, label);
}

// ---- 9. espresso <-> pour-over with the card open: nothing of the other method stays
{
  const { ctx, page, errors } = await mount([espresso("commanded"), { ...POUR, id: "p1", start: "2026-12-19T10:00:00+00:00" }], 900);
  const step = async (sel) => {
    await page.evaluate((s) => window.__card.shadowRoot.querySelector(s).click(), sel);
    await page.waitForTimeout(1600);
    return page.evaluate(() => {
      const c = window.__card;
      const root = c.shadowRoot;
      return {
        kind: c._chartKind,
        names: [...root.querySelectorAll('[data-role="phase-name"]')].map((n) => n.textContent),
        lines: root.querySelectorAll('[data-role="phase-line"]').length,
        layers: root.querySelectorAll('[data-layer="phase-names"],[data-layer="phase-lines"]').length,
        copies: root.querySelectorAll(".m-chart-copy").length,
        svgs: root.querySelectorAll(".chart svg").length,
      };
    });
  };
  let r = await page.evaluate(() => ({ kind: window.__card._chartKind, names: [...window.__card.shadowRoot.querySelectorAll('[data-role="phase-name"]')].map((n) => n.textContent) }));
  assert.equal(r.kind, "esp");
  assert.deepEqual(r.names, ["Sättigen", "Pause", "Bezug"]);
  for (let k = 0; k < 2; k++) {
    r = await step(".nav .prev");
    assert.equal(r.kind, "pour", `round ${k}: pour-over`);
    assert.ok(r.names.length >= 2 && r.names.every((t) => /^\d+$/.test(t)), `round ${k}: only pour numbers (${r.names})`);
    assert.equal(r.layers, 0, `round ${k}: no layer of the espresso chart`);
    assert.equal(r.copies, 0, `round ${k}: the old picture is gone`);
    r = await step(".nav .next");
    assert.equal(r.kind, "esp", `round ${k}: espresso`);
    assert.deepEqual(r.names, ["Sättigen", "Pause", "Bezug"], `round ${k}: only the phases`);
    assert.equal(r.copies, 0);
  }
  await done(ctx, errors, "method switch");
}

// ---- 10. colours follow the theme (tokens only): light, dark, and a page with only the bare tokens (no "modes")
{
  const { ctx, page, errors } = await mount(espresso("commanded"), 900);
  await page.clock.install({ time: 0 });
  await page.evaluate(() => window.__card.shadowRoot.querySelector(".replay").click());
  await page.clock.runFor(13000);
  const colours = () => page.evaluate(() => {
    const t = [...window.__card._es.svg.querySelectorAll('[data-role="phase-name"]')];
    const d = window.__card._es.svg.querySelector('[data-role="phase-dot"]');
    const l = window.__card._es.svg.querySelector('[data-role="phase-line"]');
    return { run: getComputedStyle(t.find((n) => n.hasAttribute("data-run"))).fill, done: getComputedStyle(t.find((n) => !n.hasAttribute("data-run"))).fill, dot: getComputedStyle(d).fill, line: getComputedStyle(l).stroke };
  });
  const light = await colours();
  assert.equal(light.run, "rgb(33, 33, 33)", "running: --primary-text-color");
  assert.equal(light.done, "rgb(114, 114, 114)", "done: --secondary-text-color");
  assert.equal(light.dot, "rgb(3, 169, 244)", "dot: --primary-color");
  assert.equal(light.line, "rgb(33, 33, 33)", "line: --primary-text-color (faint by its opacity)");
  await page.addStyleTag({ content: "html{--primary-color:#ff9800;--primary-text-color:#e1e1e1;--secondary-text-color:#9b9b9b;--card-background-color:#1c1c1c}" });
  const dark = await colours();
  assert.deepEqual([dark.run, dark.done, dark.dot, dark.line], ["rgb(225, 225, 225)", "rgb(155, 155, 155)", "rgb(255, 152, 0)", "rgb(225, 225, 225)"], "the same elements follow a dark theme");
  await done(ctx, errors, "themes");
}

await browser.close();
console.log(`card phase marks: ${scenarios} scenarios OK`);
