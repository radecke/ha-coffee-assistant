// Node-only test of the "Heat for steam after brew" row (decision 0081): a
// checkbox as the LAST row of the grind tile feature (below the dose, no new
// feature), only with a configured steam switch and a chosen espresso recipe;
// acts at once (recipe/set_param), "modified" like the recipe rows, a value
// from outside wins, no value of another recipe while loading (height kept),
// German and English, theme tokens only.
// Run: node tests/card_steam_test.mjs (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { fakeClock, fakeWindow } from "./step_hold_clock.mjs";

class FakeNode {
  constructor(tag) {
    this.localName = tag;
    this.style = {};
    this.innerHTML = "";
    this.className = "";
    this.listeners = {};
  }
  addEventListener(type, fn) {
    (this.listeners[type] ||= []).push(fn);
  }
  querySelector() {
    return null;
  }
}

class FakeHTMLElement {
  constructor() {
    this.style = {};
    this.events = [];
  }
  attachShadow() {
    const children = [];
    this.shadowRoot = {
      children,
      appendChild: (c) => children.push(c),
      _l: [],
      addEventListener(t, f) { this._l.push({ t, f }); },
      fire(t, ev) { this._l.filter((x) => x.t === t).forEach((x) => x.f(ev)); },
    };
    return this.shadowRoot;
  }
  dispatchEvent(ev) {
    this.events.push(ev);
    return true;
  }
}
const registry = new Map();
globalThis.HTMLElement = FakeHTMLElement;
globalThis.customElements = {
  get: (n) => registry.get(n),
  define: (n, c) => registry.set(n, c),
  whenDefined: (n) => Promise.resolve(registry.get(n)),
};
globalThis.document = {
  createElement: (n) => (registry.has(n) ? new (registry.get(n))() : new FakeNode(n)),
};
globalThis.CustomEvent ??= class CustomEvent {
  constructor(type, init) {
    this.type = type;
    this.detail = init && init.detail;
  }
};
globalThis.window = globalThis;
globalThis.navigator ??= { language: "en" };
globalThis.requestAnimationFrame = () => 1;
globalThis.cancelAnimationFrame = () => {};
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
console.info = () => {};

class FakeSelectOptions {
  constructor() {
    this.style = {};
    this.context = null;
    this.hass = null;
  }
  setConfig(config) {
    this.config = config;
  }
}
registry.set("hui-select-options-card-feature", FakeSelectOptions);
FakeSelectOptions.prototype.addEventListener = function (type, fn) {
  ((this.listeners ||= {})[type] ||= []).push(fn);
};

const here = path.dirname(fileURLToPath(import.meta.url));
const CARD = path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
await import(CARD);
const Card = customElements.get("coffee-assistant-brew-card");
const Feature = customElements.get("coffee-assistant-recipe-select");
const Grind = customElements.get("coffee-assistant-grind-select");
const { findDoseNumber, findGrindNumber } = Card.math;
let scenarios = 0;
const flush = () => new Promise((r) => setTimeout(r, 0));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
Grind.GRIND_DEBOUNCE_MS = 20;


const PROFILE = "select.kitchen_scale_pump_profile";
const RECIPE = "select.kitchen_scale_recipe";
const GRIND = "number.kitchen_scale_grind_setting";
const DOSE = "number.kitchen_scale_dose";
const PROFILE_B = "select.office_pump_profile";

// The provisional payload shape lives in the card's steamAdapter; the test
// builds the answer through these two helpers only.
const answer = ({ configured = true, value = false } = {}) => ({
  entry_id: "e1", recipes: [],
  steam_configured: configured,
  current: { bean_name: "Kenya", profile_name: "Standard", grind: 14, dose: 18, steam_after_brew: value },
  grind_config: { min: 0, max: 100, step: 1 },
  dose_config: { min: 12, max: 25, step: 0.5 },
});

function makeHass({ configured = true, value = false, recipeId = "R1", method = "espresso", modified = [], language = "en", sendFails = null } = {}) {
  const calls = [];
  const hass = {
    language,
    entities: {
      [PROFILE]: { entity_id: PROFILE, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "devA" },
      [RECIPE]: { entity_id: RECIPE, platform: "coffee_assistant", translation_key: "recipe", device_id: "devA" },
      [GRIND]: { entity_id: GRIND, platform: "coffee_assistant", translation_key: "grind_setting", device_id: "devA" },
      [DOSE]: { entity_id: DOSE, platform: "coffee_assistant", translation_key: "fallback_dose", device_id: "devA" },
    },
    states: {
      [PROFILE]: { entity_id: PROFILE, state: "standard", attributes: { options: ["standard"], method } },
      [RECIPE]: { entity_id: RECIPE, state: recipeId ? "Morgen" : "none", attributes: { options: ["none", "Morgen"], modified: modified.length > 0, modified_fields: modified, recipe_id: recipeId } },
      [GRIND]: { entity_id: GRIND, state: "14", attributes: { min: 0, max: 100, step: 1, mode: "box", in_range: true } },
      [DOSE]: { entity_id: DOSE, state: "18.0", attributes: { min: 12, max: 25, step: 0.5, mode: "box", unit_of_measurement: "g", in_range: true } },
    },
    calls,
    server: { configured, value },
    sendFails,
    pending: null, // a held answer of the recipes call
    callService() { return Promise.resolve(); },
    callWS: (msg) => {
      calls.push(msg);
      if (msg.type === "coffee_assistant/recipes") {
        const res = answer(hass.server);
        return hass.pending ? hass.pending.then(() => res) : Promise.resolve(res);
      }
      if (msg.type === "coffee_assistant/recipe/set_param") {
        if (hass.sendFails) return Promise.reject(new Error(hass.sendFails));
        hass.server.value = msg.value;
        return Promise.resolve({ entry_id: "e1", key: msg.key, value: msg.value, modified_fields: ["steam_after_brew"] });
      }
      return Promise.resolve({});
    },
  };
  return hass;
}

function mount(hass, context = { entity_id: PROFILE }) {
  Card.math.grindController.clear();
  const recipe = new Feature();
  recipe.setConfig(Feature.getStubConfig());
  recipe.hass = hass;
  recipe.context = context;
  const el = new Grind();
  el.recipe = recipe;
  el.setConfig(Grind.getStubConfig());
  el.hass = hass;
  el.context = context;
  return el;
}
const html = (el) => (el._grindEl ? el._grindEl.innerHTML.replace(/<style>[\s\S]*?<\/style>/, "") : "");
const steamRow = (el) => (/<div class="row steam[^"]*" data-role="steam-row"[\s\S]*?<\/div><\/div>/.exec(html(el)) || [""])[0];
const checked = (el) => /<ha-checkbox [^>]*\bchecked\b/.test(steamRow(el));
const setCalls = (hass) => hass.calls.filter((c) => c.type === "coffee_assistant/recipe/set_param");
const recipeCalls = (hass) => hass.calls.filter((c) => c.type === "coffee_assistant/recipes");
const tick = async () => { await flush(); await flush(); await flush(); };
const toggleBox = (el, on) => el.shadowRoot.fire("change", { target: { dataset: { role: "steam-check" }, checked: on } });
const tapLabel = (el) => el.shadowRoot.fire("click", { target: { closest: (sel) => (sel.includes("steam-label") ? {} : null) } });
// Another change of the recipe state (what the select attributes carry).
const refresh = (el, hass, attrs = {}) => {
  hass.states[RECIPE] = { ...hass.states[RECIPE], attributes: { ...hass.states[RECIPE].attributes, ...attrs } };
  el.hass = { ...hass };
};

// 1. Visible only with a configured steam switch and a chosen espresso recipe;
//    the last row, below the dose; no new feature type.
{
  const hass = makeHass();
  const el = mount(hass);
  await tick();
  const rows = [...html(el).matchAll(/data-role="(grind|dose|steam)-row"/g)].map((m) => m[1]);
  assert.deepEqual(rows, ["grind", "dose", "steam"]);
  assert.match(steamRow(el), /<span class="row-label" data-role="steam-label">Heat for steam after brew<\/span>/);
  assert.match(steamRow(el), /<ha-checkbox /);
  assert.equal(checked(el), false);
  assert.equal(Grind.getStubConfig().type, "custom:coffee-assistant-grind-select");
  assert.equal(customElements.get("coffee-assistant-steam-select"), undefined);
  // Not configured: no row, no reserved space.
  const off = mount(makeHass({ configured: false }));
  await tick();
  assert.doesNotMatch(html(off), /steam/);
  // No recipe chosen: no row.
  const none = mount(makeHass({ recipeId: null }));
  await tick();
  assert.doesNotMatch(html(none), /steam/);
  // A pour-over profile: no row.
  const pour = mount(makeHass({ method: "pourover" }));
  await tick();
  assert.doesNotMatch(html(pour), /steam-row/);
  assert.doesNotMatch(html(pour), /class="row steam/);
  // Theme tokens only; no scrolling sideways (the row shrinks, the label ellipsizes).
  assert.doesNotMatch(Grind.styles, /#[0-9a-fA-F]{3,8}\b|rgba?\(/);
  assert.match(Grind.styles, /\.grind \.row-label \{[^}]*overflow: hidden[^}]*text-overflow: ellipsis/);
  scenarios++;
}

// 2. Acts at once: the checkbox and the label both set the value, shown at
//    once, sent through recipe/set_param; "modified" follows the answer.
{
  const hass = makeHass();
  const el = mount(hass);
  await tick();
  toggleBox(el, true);
  assert.equal(checked(el), true); // shown before the answer
  assert.equal(setCalls(hass).length, 1);
  assert.equal(setCalls(hass)[0].key, "steam_after_brew");
  assert.equal(setCalls(hass)[0].value, true);
  await tick();
  assert.equal(checked(el), true);
  // The select now says "modified" for the field.
  refresh(el, hass, { modified: true, modified_fields: ["steam_after_brew"] });
  await tick();
  assert.match(html(el), /<div class="row steam modified" data-role="steam-row" data-modified="true" title="The settings differ from this recipe"/);
  assert.doesNotMatch(html(el), /<div class="row modified" data-role="(grind|dose)-row"/);
  assert.equal(checked(el), true);
  // The label turns it off again.
  tapLabel(el);
  assert.equal(checked(el), false);
  assert.equal(setCalls(hass).at(-1).value, false);
  await tick();
  assert.equal(checked(el), false);
  // The same value again sends nothing.
  const n = setCalls(hass).length;
  toggleBox(el, false);
  assert.equal(setCalls(hass).length, n);
  // The mark is the same one as the recipe rows have.
  assert.match(Grind.styles, /\.row\.modified \.row-label \{ color: \$\{WARN\}|\.row\.modified \.row-label \{ color: var\(/);
  assert.match(Grind.styles, /\.row\.modified \.check \{ outline: 1px solid var\(/);
  scenarios++;
}

// 3. A value from outside wins; a refused value goes back with a message.
{
  const hass = makeHass({ value: false });
  const el = mount(hass);
  await tick();
  assert.equal(checked(el), false);
  hass.server.value = true; // set by another client; the select's modified_fields change
  refresh(el, hass, { modified: true, modified_fields: ["steam_after_brew"] });
  await tick();
  assert.equal(checked(el), true);
  // Our tap done; then the outside value changes again: it wins.
  toggleBox(el, false);
  await tick();
  assert.equal(checked(el), false);
  hass.server.value = true;
  refresh(el, hass, { modified: true, modified_fields: [] });
  await tick();
  assert.equal(checked(el), true);
  // Refused.
  const h2 = makeHass({ value: false, sendFails: "Nope" });
  const e2 = mount(h2);
  await tick();
  toggleBox(e2, true);
  assert.equal(checked(e2), true);
  await tick();
  assert.equal(checked(e2), false);
  assert.equal(e2.events.at(-1).detail.message, "Nope");
  scenarios++;
}

// 4. Never the value of another recipe: while the answer of a changed recipe
//    loads, the row keeps its height but shows no value; a context that was
//    never configured gets no space.
{
  const hass = makeHass({ value: true });
  const el = mount(hass);
  await tick();
  assert.equal(checked(el), true);
  let release;
  hass.pending = new Promise((r) => { release = r; });
  hass.server.value = false; // the other recipe
  refresh(el, hass, { recipe_id: "R2" });
  assert.match(html(el), /<div class="row steam reserve" data-role="steam-row" data-reserve="" aria-hidden="true">/);
  assert.doesNotMatch(html(el), /ha-checkbox/);
  assert.doesNotMatch(html(el), /Heat for steam/);
  release();
  hass.pending = null;
  await tick();
  assert.equal(checked(el), false);
  assert.doesNotMatch(html(el), /steam reserve/);
  // A tap while loading does nothing.
  hass.pending = new Promise((r) => { release = r; });
  refresh(el, hass, { recipe_id: "R3" });
  toggleBox(el, true);
  tapLabel(el);
  assert.equal(setCalls(hass).length, 0);
  release();
  hass.pending = null;
  await tick();
  // Never configured: nothing while loading.
  const h2 = makeHass({ configured: false });
  let r2;
  h2.pending = new Promise((r) => { r2 = r; });
  const e2 = mount(h2);
  assert.doesNotMatch(html(e2), /steam/);
  r2();
  await tick();
  assert.doesNotMatch(html(e2), /steam/);
  // Another scale (another context): no value carried over.
  const h3 = makeHass({ value: true });
  const e3 = mount(h3);
  await tick();
  assert.equal(checked(e3), true);
  e3.context = { entity_id: PROFILE_B };
  assert.doesNotMatch(html(e3), /steam-label/);
  scenarios++;
}

// 5. German; recipe text; the recipes answer is asked for with the recipe's
//    espresso state too (not only pour-over).
{
  const hass = makeHass({ language: "de" });
  const el = mount(hass);
  await tick();
  assert.match(steamRow(el), /Nach Bezug für Dampf aufheizen/);
  assert.ok(recipeCalls(hass).length >= 1);
  scenarios++;
}

console.log(`card_steam_test: ${scenarios} scenarios ok`);
