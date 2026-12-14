// Node-only test of the pour-over chart's markup function (pourChartSvg):
// 400 seeded specs (ready, live with and without a countdown, gliding axes,
// history; three widths) give markup whose hashes are those of the card at the
// time the chart took the espresso chart's axes (1.4.0b1; the hashes taken
// at 65946e4, when the chart was made persistent, held until then:
// tests/fixtures/pour_chart_markup.json). Every chart also keeps the
// shared frame's rules (whole-second time labels with a tick each, flow and
// weight labels on the same grid lines, no unit captions). The persistent
// chart is held to this function in tests/card_dom_test.mjs.
// Run: node tests/card_pour_markup_test.mjs   (also run by test_card.py)
// (Regenerate the fixture from a card file: CARD_JS=<file> WRITE=1 node ...)
import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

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
const CARD = process.env.CARD_JS || path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
await import(CARD);
const Card = customElements.get("coffee-assistant-brew-card");
const FIXTURE = path.join(here, "fixtures/pour_chart_markup.json");

// The shared frame's rules, read from the markup.
const STEPS = [1, 2, 5, 10, 15, 30, 60]; // the card's time tick step list
function frameRules(svg, it, spec) {
  const attrs = (tag) => Object.fromEntries([...tag.matchAll(/([\w-]+)="([^"]*)"/g)].map((m) => [m[1], m[2]]));
  const texts = [...svg.matchAll(/<text\b([^>]*)>([^<]*)<\/text>/g)].map((m) => ({ ...attrs(m[1]), text: m[2] }));
  const lines = [...svg.matchAll(/<line\b([^>]*?)\/?>/g)].map((m) => attrs(m[1]));
  const time = texts.filter((t) => t["data-role"] === "time-tick");
  const marks = lines.filter((l) => l["data-role"] === "time-mark");
  const left = texts.filter((t) => t["text-anchor"] === "end" && Number(t.x) === 38 && /^[\d.]+$/.test(t.text));
  const right = texts.filter((t) => t["data-role"] === "weight-tick");
  const grid = lines.filter((l) => l.y1 === l.y2 && l.stroke === "var(--divider-color)" && !l["data-role"]).map((l) => Number(l.y1));
  assert.ok(time.length >= 1, `chart ${it}: time labels`);
  // A time label: whole seconds below a minute, from 60 s on m:ss.
  const tl = (v) => (v < 60 ? `${v}s` : `${Math.floor(v / 60)}:${String(v % 60).padStart(2, "0")}`);
  for (const t of time) assert.equal(t.text, tl(Number(t["data-v"])), `chart ${it}: a time label is its value, "Ns" below a minute, m:ss from then on`);
  assert.deepEqual(marks.map((m) => m["data-v"]), time.map((t) => t["data-v"]), `chart ${it}: a tick for every time label`);
  // Every label has its tick line at the same x.
  for (const t of time) assert.ok(marks.some((m) => m["data-v"] === t["data-v"] && Number(m.x1) === Number(t.x) && Number(m.x2) === Number(t.x)), `chart ${it}: the tick of ${t.text} sits at the label's x`);
  // The labels are the step list's ticks up to the drawn range; a range of two or more steps has at least two labels.
  const gridLine = lines.find((l) => l.y1 === l.y2 && l.stroke === "var(--divider-color)" && !l["data-role"]);
  assert.ok(gridLine, `chart ${it}: a grid line gives the plot width`);
  const plotW = Number(gridLine.x2) - Number(gridLine.x1);
  assert.ok(plotW > 0, `chart ${it}: the plot width is readable`);
  const tAxis = Card.pourChart.axes(spec, plotW).tAxis;
  const tMax = spec.axes ? spec.axes.tMax : tAxis.max;
  assert.ok(STEPS.includes(tAxis.step) || tAxis.step % 60 === 0, `chart ${it}: the time step ${tAxis.step} is from the step list`);
  for (const t of time) assert.ok(Number.isInteger(Number(t["data-v"])) && Number(t["data-v"]) % tAxis.step === 0, `chart ${it}: the label ${t.text} is a multiple of the ${tAxis.step} s step`);
  if (tMax >= 2 * tAxis.step - 1e-9) assert.ok(time.length >= 2, `chart ${it}: a range of ${tMax.toFixed(1)} s (step ${tAxis.step}) has at least two time labels, has ${time.length}`);
  assert.equal(left.length, right.length, `chart ${it}: flow and weight labels in pairs`);
  assert.equal(left.length, grid.length, `chart ${it}: one grid line each`);
  // (A gliding axis shows the ticks it has reached.)
  if (!spec.axes) assert.ok(grid.length === 4 || grid.length === 5, `chart ${it}: the shared grid has 3 or 4 intervals, has ${grid.length - 1}`);
  assert.doesNotMatch(svg, /data-role="axis-/, `chart ${it}: no axis captions with units`);
}

let seed = 7;
const rnd = () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296;
const fmt = (v, d) => Number(v).toFixed(d);
const labels = { zone: "Target time", end: "End", aria: "chart" };
const hashes = [];
for (let it = 0; it < 400; it++) {
  const steps = [];
  let st = 0;
  const k = 1 + Math.floor(rnd() * 4);
  for (let i = 0; i < k; i++) {
    st += i ? 20 + rnd() * 40 : 0;
    steps.push({ n: i + 1, start: st, target: 40 + i * 60 + rnd() * 30, band: rnd() < 0.6 ? [3 + rnd() * 3, 7 + rnd() * 4] : null });
  }
  const mode = ["live", "ready", "history"][Math.floor(rnd() * 3)];
  const pts = [];
  let w = 0;
  const T = rnd() * 200;
  for (let t = 0; t <= T; t += 0.5) {
    const f = rnd() < 0.5 ? rnd() * 10 : 0;
    w += f * 0.5;
    pts.push([t, +w.toFixed(1), +f.toFixed(1)]);
  }
  const spec = { steps, zeit: rnd() < 0.7 ? [100 + rnd() * 50, 150 + rnd() * 60] : null, pts, mode, cur: Math.floor(rnd() * k) };
  if (mode === "history") spec.end = T;
  if (mode === "live") {
    const last = pts[pts.length - 1];
    spec.now = last ? [last[0] + rnd() * 2, last[1], last[2], last[0], w] : [rnd() * 5, 0, 0, null, 0];
    if (rnd() < 0.2) {
      spec.pre = 5 + rnd() * 5;
      spec.preLeft = rnd() * spec.pre;
      spec.pts = [];
      spec.now = [-spec.preLeft, 0, 0];
    }
  }
  if (rnd() < 0.3) spec.axes = { tMax: 60 + rnd() * 60, wMax: 100 + rnd() * 100, fMax: 6 + rnd() * 6, tMin: spec.pre ? -spec.pre * rnd() : 0 };
  const W = [280, 400, 600][Math.floor(rnd() * 3)];
  const H = 200 + Math.floor(rnd() * 100);
  const svg = Card.pourChart.svg(spec, W, H, labels, fmt);
  frameRules(svg, it, spec);
  hashes.push(crypto.createHash("sha256").update(svg).digest("hex").slice(0, 16));
}
if (process.env.WRITE === "1") {
  fs.writeFileSync(FIXTURE, `${JSON.stringify(hashes)}\n`);
  console.log(`wrote ${hashes.length} hashes`);
} else {
  const want = JSON.parse(fs.readFileSync(FIXTURE, "utf8"));
  assert.equal(hashes.length, want.length);
  const bad = hashes.map((h, i) => (h === want[i] ? -1 : i)).filter((i) => i >= 0);
  assert.deepEqual(bad, [], `the markup of ${bad.length} charts changed (regenerate with WRITE=1 after a deliberate change) (first: ${bad[0]})`);
  console.log(`card pour markup: ${hashes.length} charts the same as at the last deliberate change (shared frame, m:ss labels, 3/4-interval grid) - 1 scenarios OK`);
}
