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
// The date line is a row of its own (the rating button shares it): it and
// the detail line are direct children of .head.
const dateLine = find(head, "whenl");
for (const [cls, parent] of [["whenl", head], ["when", dateLine], ["rate", dateLine], ["detail", head]]) {
  const n = find(head, cls);
  assert.ok(n && n.parent === parent, `.${cls} sits below the title row`);
  assert.ok(!within(n, row), `.${cls} is not in the title row (full card width)`);
}
// Order: row first, then the date line, then detail.
const order = head.children.map((c) => c.classes[0]);
assert.deepEqual(order, ["head-row", "whenl", "detail"]);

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
// The lead is clipped itself (nothing may paint over the measurements) and
// the bean keeps a minimum width, so it never shrinks to nothing.
assert.match(rule(".detail-lead"), /overflow:\s*hidden/);
assert.match(rule(".detail-lead"), /min-width:\s*0/);
assert.match(style, /\.detail-lead \.brew-bean \{[^}]*min-width:\s*[1-9]/);
assert.match(style, /\.detail \.brew-grind, \.detail \.sep \{[^}]*flex:\s*none/);
// The title row has the height of a button, the detail area a fixed height
// (the header does not jump between live, stored and replay).
assert.match(rule(".head-row"), /min-height:\s*36px/);
assert.match(rule(".detail"), /\bheight:\s*1\.3em/);
assert.match(rule(".detail"), /min-height:\s*1\.3em/);
// Narrow cards (container query on the card, not the screen): two detail
// rows (lead / measurements) with a fixed two-row height, compact brew switch.
assert.match(style, /ha-card \{[^}]*container-type:\s*inline-size/);
const q = style.match(/@container \(max-width:\s*(\d+)px\)\s*\{([\s\S]*?)\n        \}/);
assert.ok(q, "a narrow-card container rule exists");
assert.ok(Number(q[1]) >= 500 && Number(q[1]) <= 600, "threshold near 560 px card width");
assert.match(q[2], /\.detail \{[^}]*flex-direction:\s*column[^}]*height:\s*2\.6em[^}]*min-height:\s*2\.6em/);
assert.match(q[2], /\.detail-metrics > \.sep:first-child \{[^}]*display:\s*none/);
// Three tiers (N5): the title row wraps, the title takes a full row and the
// buttons follow on the row below; the switch text only shortens further down.
assert.match(q[2], /\.head-row \{[^}]*flex-wrap:\s*wrap/);
assert.match(q[2], /\.head-row \.title \{[^}]*flex:\s*1 1 100%/);
assert.match(q[2], /\.head-row \.nav \{[^}]*margin-left:\s*auto/);
assert.doesNotMatch(q[2], /\.brew-switch-text \{[^}]*display:\s*none/);
// Wide: the short word is hidden. The title text keeps a minimum width.
assert.match(style, /\.brew-switch \.brew-switch-short, \.brew-switch \.brew-switch-icon \{ display: none; \}/);
assert.match(rule(".title-text"), /min-width:\s*[1-9]/);
// No colour inside the container rules either.
assert.doesNotMatch(q[2], /#[0-9a-f]{3,8}\b|rgb\(/i);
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

// ---------------------------------------- compact brew switch (narrow)
// Short word per language next to the full text (the full text is the
// aria-label/title; see card_station_test.mjs).
for (const [lng, key, full, word] of [
  ["en", "start", "Start brew", "Start"],
  ["en", "stop", "Stop brew", "Stop"],
  ["de", "start", "Bezug starten", "Start"],
  ["de", "stop", "Bezug stoppen", "Stopp"],
]) {
  const c = new Card();
  c._hass = { language: lng };
  assert.equal(c._t(`brew_${key}`), full);
  assert.equal(c._t(`brew_${key}_short`), word);
}
assert.match(markup, /<span class="brew-switch-text"><\/span><span class="brew-switch-short"><\/span>/);

// ---------------------- very narrow card: short word, then symbol (N1/N5)
const blocks = style.match(/@container \(max-width:\s*(\d+)px\)\s*\{([\s\S]*?)\n        \}/g);
const short = blocks.find((b) => /max-width:\s*320px/.test(b));
assert.ok(short, "a short-word container rule exists");
assert.match(short, /\.brew-switch-text \{[^}]*display:\s*none/);
assert.match(short, /\.brew-switch-short \{[^}]*display:\s*inline/);
const veryNarrow = blocks.find((b) => /max-width:\s*260px/.test(b));
assert.ok(veryNarrow, "a very-narrow container rule exists");
assert.match(veryNarrow, /\.brew-switch \.brew-switch-icon \{[^}]*display:\s*block/);
assert.match(veryNarrow, /\.brew-switch-dot \{ display: none; \}/);
assert.match(style, /\.brew-switch \.brew-switch-short, \.brew-switch \.brew-switch-icon \{ display: none; \}/);
for (const b of [short, veryNarrow]) assert.doesNotMatch(b, /#[0-9a-f]{3,8}\b|rgb\(/i);
assert.match(markup, /<svg class="brew-switch-icon"[^>]*><path d="[^"]+"><\/path><\/svg>/);
// The icon follows the switch state; the full text stays aria-label and title.
{
  class FakeEl {
    constructor() { this.attrs = {}; this.textContent = ""; this.title = ""; this.classList = { toggle() {} }; }
    setAttribute(k, v) { this.attrs[k] = v; }
  }
  for (const [lng, state, label, d] of [
    ["en", "off", "Start brew", "M8,5.14V19.14L19,12.14L8,5.14Z"],
    ["en", "on", "Stop brew", "M18,18H6V6H18V18Z"],
    ["de", "off", "Bezug starten", "M8,5.14V19.14L19,12.14L8,5.14Z"],
    ["de", "on", "Bezug stoppen", "M18,18H6V6H18V18Z"],
  ]) {
    const c = new Card();
    c._built = true;
    c._config = {};
    c._hass = {
      language: lng,
      entities: { "switch.b": { entity_id: "switch.b", platform: "coffee_assistant", translation_key: "brew", device_id: "d" } },
      states: { "switch.b": { state } },
    };
    c._els = { brewSwitch: new FakeEl(), brewSwitchText: new FakeEl(), brewSwitchShort: new FakeEl(), brewSwitchIcon: new FakeEl() };
    c._syncBrewSwitch();
    assert.equal(c._els.brewSwitchIcon.attrs.d, d, `${lng}/${state}: icon path`);
    assert.equal(c._els.brewSwitch.attrs["aria-label"], label);
    assert.equal(c._els.brewSwitch.title, label);
  }
}

// ------------------- profile name keeps a minimum width, like the bean (N2)
assert.match(style, /\.detail-lead \.brew-profile \{[^}]*min-width:\s*[1-9]/);

// A short name keeps only its own length as the floor (no gap before the
// separator), a longer one 6ch from the stylesheet.
assert.match(card._detailHtml({ throttle: { profile: "Turbo" } }), /class="brew-profile"[^>]*style="min-width: 0; flex-shrink: 0"/);
assert.match(card._detailHtml({ bean: "Kenya" }), /class="brew-bean"[^>]*style="min-width: 0; flex-shrink: 0"/);
assert.doesNotMatch(card._detailHtml({ throttle: { profile: "Londinium" } }), /class="brew-profile"[^>]*style=/);

// ---- the live values follow the container's width, never run together (T2)
assert.match(style, /\.stats\.live \.stat\.big \.value \{[^}]*font-size:\s*clamp\([^}]*cqw[^}]*2rem\)/);
assert.match(statsQ0(), /ha-card \.stat \.value \{[^}]*font-size:\s*clamp\([^}]*cqw/);
function statsQ0() { return blocks.find((b) => /max-width:\s*340px/.test(b)); }

// ------------------ stats row: column heads never overlap (N6)
assert.match(style, /\n\s+\.stat \{ min-width: 0; \}/);
assert.match(style, /\n\s+\.stat \.label \{[^}]*overflow:\s*hidden/);
assert.match(style, /\n\s+\.stat \.label \{[^}]*text-overflow:\s*ellipsis/);
const statsQ = blocks.find((b) => /max-width:\s*340px/.test(b));
assert.ok(statsQ, "a narrow stats container rule exists");
assert.match(statsQ, /ha-card \.stats \{[^}]*repeat\(4, auto\)[^}]*space-between/);
assert.match(statsQ, /ha-card \.stat \.label \{[^}]*font-size:\s*0\.62rem[^}]*letter-spacing:\s*0/);
assert.doesNotMatch(statsQ, /#[0-9a-f]{3,8}\b|rgb\(/i);
// Wide cards keep the four equal columns.
assert.match(style, /\n\s+\.stats \{[^}]*repeat\(4, minmax\(0, 1fr\)\)/);

// ------------- recipe chip stays visible in the title row (N5, replaces N4)
// The buttons moved to their own row, so nothing hides the chip any more.
assert.doesNotMatch(style, /\.recipe-chip \{[^}]*display:\s*none/);
assert.doesNotMatch(style, /:has\(\.brew-switch[^)]*\)\s*\.recipe-chip/);
assert.match(rule(".recipe-chip"), /min-width:\s*0/);

console.log("8 scenarios OK");
