// Node-only test of the brew card's header layout: the buttons (brew switch,
// navigation) sit in the title row, the "when" and detail lines run below it
// over the full card width, and the shot metrics of the detail line are not
// in a part that is cut by an ellipsis. No browser: the shadow markup is
// captured and read with a small tag-nesting parser; the CSS is read as text.
// Visual correctness (real widths) is not tested here.
// Run: node tests/card_head_test.mjs (also run by test_card.py).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

// ------------------------------------------------------------ fake DOM
let markup = "";
const stub = () => {
  const el = {
    style: {},
    textContent: "",
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    addEventListener() {},
    setAttribute() {},
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 0, height: 0 }),
  };
  return el;
};
class FakeHTMLElement {
  constructor() {
    this.style = {};
  }
  attachShadow() {
    this.shadowRoot = {
      set innerHTML(v) {
        markup = v;
      },
      querySelector: () => stub(),
      addEventListener() {},
    };
    return this.shadowRoot;
  }
}
const registry = new Map();
globalThis.HTMLElement = FakeHTMLElement;
globalThis.customElements = { get: (n) => registry.get(n), define: (n, c) => registry.set(n, c), whenDefined: (n) => Promise.resolve(registry.get(n)) };
globalThis.window = globalThis;
globalThis.navigator ??= { language: "en" };
globalThis.requestAnimationFrame = () => 1;
globalThis.cancelAnimationFrame = () => {};
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
globalThis.matchMedia = () => ({ matches: false });
globalThis.ResizeObserver = class {
  observe() {}
  disconnect() {}
};
globalThis.document = { documentElement: { clientWidth: 400, clientHeight: 800 } };
console.info = () => {};

const here = path.dirname(fileURLToPath(import.meta.url));
const CARD = path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
await import(CARD);
const Card = customElements.get("coffee-assistant-brew-card");

// Build the shadow markup once (the constructor/_build do the rest).
const card = new Card();
card._hass = { language: "en" };
try {
  card._build();
} catch {
  // Only the markup matters; wiring on stub elements may stop early.
}
assert.ok(markup.includes('class="head"'), "the card builds a .head");

// ---------------------------------------------------- markup structure
// Minimal parser: returns nodes {tag, classes, parent, children}.
function parse(html) {
  const root = { tag: "#root", classes: [], children: [], parent: null };
  let cur = root;
  const VOID = new Set(["br", "img", "input"]);
  for (const m of html.matchAll(/<(\/)?([a-z][a-z0-9-]*)([^>]*?)(\/)?>/g)) {
    const [, closing, tag, attrs, selfClose] = m;
    if (closing) {
      if (cur.parent) cur = cur.parent;
      continue;
    }
    const cls = (attrs.match(/class="([^"]*)"/) || [, ""])[1].split(/\s+/).filter(Boolean);
    const node = { tag, classes: cls, children: [], parent: cur };
    cur.children.push(node);
    if (!selfClose && !VOID.has(tag)) cur = node;
  }
  return root;
}
const find = (node, cls) => {
  if (node.classes.includes(cls)) return node;
  for (const c of node.children) {
    const r = find(c, cls);
    if (r) return r;
  }
  return null;
};
const within = (node, ancestor) => {
  for (let n = node; n; n = n.parent) if (n === ancestor) return true;
  return false;
};

const tree = parse(markup);
const head = find(tree, "head");
const row = find(head, "head-row");
assert.ok(row && row.parent === head, "the title row is a direct child of .head");
for (const cls of ["title", "brew-switch", "nav"]) {
  const n = find(head, cls);
  assert.ok(n && n.parent === row, `.${cls} sits in the title row`);
}
for (const cls of ["when", "detail"]) {
  const n = find(head, cls);
  assert.ok(n && n.parent === head, `.${cls} is a direct child of .head, below the row`);
  assert.ok(!within(n, row), `.${cls} is not in the title row (full card width)`);
}
// Order: row first, then when, then detail.
const order = head.children.map((c) => c.classes[0]);
assert.deepEqual(order, ["head-row", "when", "detail"]);

// ------------------------------------------------------------------ CSS
const style = markup.slice(markup.indexOf("<style>"), markup.indexOf("</style>"));
const rule = (sel) => {
  const re = new RegExp(`(?:^|[\\s,}])${sel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?:,[^{]*)?\\s*\\{([^}]*)\\}`, "m");
  const m = style.match(re);
  return m ? m[1] : "";
};
assert.match(rule(".head"), /flex-direction:\s*column/);
assert.match(rule(".head-row"), /display:\s*flex/);
assert.match(rule(".head-row .title"), /min-width:\s*0/);
assert.match(rule(".head-row .title"), /flex:\s*1/);
assert.match(style, /\.head-row \.brew-switch, \.head-row \.nav \{[^}]*flex:\s*none/);
// Title, chip and badge: the title text and the chip cut, the badge and
// the buttons keep their size.
assert.match(rule(".title-text"), /overflow:\s*hidden/);
assert.match(rule(".title-text"), /text-overflow:\s*ellipsis/);
assert.match(rule(".recipe-chip-text"), /text-overflow:\s*ellipsis/);
assert.match(style, /\.title \.badge \{[^}]*flex:\s*none/);
// Detail line: bean and profile cut, grind and metrics do not.
assert.match(style, /\.brew-bean, \.detail \.brew-profile \{[^}]*text-overflow:\s*ellipsis/);
assert.match(style, /\.detail-metrics \{[^}]*flex:\s*none/);
assert.doesNotMatch(style, /\.detail-metrics \{[^}]*(overflow|ellipsis)/);
// No hard-coded colours in the header rules.
for (const sel of [".head", ".head-row", ".detail", ".detail-lead", ".detail-metrics"]) {
  assert.doesNotMatch(rule(sel), /#[0-9a-f]{3,8}\b|rgb\(/i, sel);
}

// ------------------------------------------------- detail line content
const LONG = "Finca El Paraíso Lychee Double Anaerobic Thermal Shock Castillo Reserva Especial 2026";
assert.ok(LONG.length >= 60);
const html = card._detailHtml({
  bean: LONG,
  grind: 14,
  throttle: { profile: "standard" },
  metrics: { first_drop: 8.8, peak_flow: 3.3, mean_flow: 2.8, flow_cv: 0.19 },
});
const d = parse(html);
const lead = find(d, "detail-lead");
const metrics = find(d, "detail-metrics");
assert.ok(lead && metrics, "lead and metrics parts");
assert.ok(find(lead, "brew-bean") && find(lead, "brew-profile"), "bean and profile are in the lead");
for (const text of ["first drop 8.8 s", "peak flow 3.3 g/s", "Ø 2.8 g/s ±19 %"]) {
  assert.ok(html.indexOf(text) > html.indexOf('class="detail-metrics"'), `${text} is in the metrics part`);
}
// The measurements are not inside the lead (the only part that is cut).
const leadHtml = html.slice(html.indexOf('class="detail-lead"'), html.indexOf('class="detail-metrics"'));
assert.ok(!/first drop|peak flow|Ø /.test(leadHtml), "no metric in the cut part");
assert.equal(
  html.replace(/<[^>]*>/g, ""),
  `${LONG} · Grind setting 14 · Standard · first drop 8.8 s · peak flow 3.3 g/s · Ø 2.8 g/s ±19 %`
);
// Only metrics: no lead, no leading separator; only a bean: no metrics part.
const onlyMetrics = card._detailHtml({ metrics: { mean_flow: 2.6 } });
assert.ok(!onlyMetrics.includes("detail-lead") && !onlyMetrics.includes('class="sep"'));
assert.ok(!card._detailHtml({ bean: "Kenya" }).includes("detail-metrics"));
// Markup in names is escaped.
assert.ok(!card._detailHtml({ bean: "<b>x</b>" }).includes("<b>"));

console.log("4 scenarios OK");
