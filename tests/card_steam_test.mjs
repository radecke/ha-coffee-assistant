// Node-only test of the "Heat for steam after brew" row (decision 0081): a
// checkbox row of the grind tile feature directly below the dose row (the
// yield hint line stays the last element; no new feature), only with a configured steam switch and a chosen espresso recipe;
// acts at once (recipe/set_steam), "modified" like the recipe rows, a value
// from outside wins, never the value of another recipe,
// German and English, theme tokens only. The values are attributes of the
// recipe select (steam_switch, steam_after_brew, steam_recipe); written with
// recipe/set_steam.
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

const STEAM = "switch.kitchen_machine_steam";

function makeHass({ configured = true, value = false, recipeId = "R1", method = "espresso", modified = [], language = "en", sendFails = null, hint = false } = {}) {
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
      [RECIPE]: { entity_id: RECIPE, state: recipeId ? "Morgen" : "none", attributes: {
        options: ["none", "Morgen"], modified: modified.length > 0, modified_fields: modified, recipe_id: recipeId,
        steam_switch: configured ? STEAM : null,
        steam_after_brew: recipeId && method !== "pourover" ? value : null,
        steam_recipe: recipeId && method !== "pourover" ? false : null,
      } },
      [GRIND]: { entity_id: GRIND, state: "14", attributes: { min: 0, max: 100, step: 1, mode: "box", in_range: true } },
      [DOSE]: { entity_id: DOSE, state: "18.0", attributes: { min: 12, max: 25, step: 0.5, mode: "box", unit_of_measurement: "g", in_range: true } },
    },
    calls,
    sendFails,
    hold: null, // a held answer of set_steam
    callService() { return Promise.resolve(); },
    callWS: (msg) => {
      calls.push(msg);
      if (msg.type === "coffee_assistant/recipes") {
        return Promise.resolve({
          entry_id: "e1", recipes: [], current: { bean_name: "Kenya", profile_name: "Standard", grind: 14, dose: 18 },
          grind_config: { min: 0, max: 100, step: 1 }, dose_config: { min: 12, max: 25, step: 0.5 },
          pourover_profiles: [], method, pourover_running: null,
        });
      }
      if (msg.type === "coffee_assistant/recipe/set_steam") {
        if (hass.sendFails) return Promise.reject({ code: hass.sendFails, message: "Refused " + hass.sendFails });
        const res = { entry_id: "e1", value: msg.value, steam_after_brew: msg.value, steam_recipe: false, modified_fields: ["steam_after_brew"] };
        return hass.hold ? hass.hold.then(() => res) : Promise.resolve(res);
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
const setCalls = (hass) => hass.calls.filter((c) => c.type === "coffee_assistant/recipe/set_steam");
const tick = async () => { await flush(); await flush(); await flush(); };
const toggleBox = (el, on) => el.shadowRoot.fire("change", { target: { dataset: { role: "steam-check" }, checked: on } });
const tapLabel = (el) => el.shadowRoot.fire("click", { target: { closest: (sel) => (sel.includes("steam-label") ? {} : null) } });
// A new state of the recipe select (the way a value from outside arrives).
const refresh = (el, hass, attrs = {}, state) => {
  hass.states[RECIPE] = { ...hass.states[RECIPE], ...(state ? { state } : {}), attributes: { ...hass.states[RECIPE].attributes, ...attrs } };
  el.hass = { ...hass };
};

// 1. Visible only with a steam switch and a value (a chosen espresso recipe);
//    directly below the dose row; the hint line stays the last element.
{
  const hass = makeHass();
  const el = mount(hass);
  await tick();
  const rows = [...html(el).matchAll(/data-role="(grind|dose|steam)-row"/g)].map((m) => m[1]);
  assert.deepEqual(rows, ["grind", "dose", "steam"]);
  assert.match(steamRow(el), /<span class="row-label" data-role="steam-label">Heat for steam after brew<\/span>/);
  assert.match(steamRow(el), /<ha-checkbox /);
  assert.equal(checked(el), false);
  assert.ok(html(el).trimEnd().endsWith(steamRow(el)), "without a hint line the steam row ends the tile");
  assert.equal(Grind.getStubConfig().type, "custom:coffee-assistant-grind-select");
  assert.equal(customElements.get("coffee-assistant-steam-select"), undefined);
  // With the hint line present, the row is directly after the dose row and the hint is last.
  hass.states[PROFILE].attributes.method = "espresso";
  const hinted = mount(hass);
  hinted._recipeHintHtml = () => '<p class="recipe-hint" data-role="recipe-hint">Yield 36 g</p>';
  hinted._grindHtml = null;
  hinted._render();
  assert.ok(html(hinted).indexOf('data-role="dose-row"') < html(hinted).indexOf('data-role="steam-row"'));
  assert.ok(html(hinted).indexOf('data-role="steam-row"') < html(hinted).indexOf('data-role="recipe-hint"'));
  assert.ok(html(hinted).trimEnd().endsWith("Yield 36 g</p>"), "the hint line is the last element");
  assert.match(html(hinted), /data-role="dose-row"[\s\S]*?<\/div><\/div><div class="row steam/);
  // Switch not set up: no row, no space.
  const off = mount(makeHass({ configured: false }));
  assert.doesNotMatch(html(off), /steam/);
  // No recipe chosen / a pour-over recipe: the value is null, no row.
  assert.doesNotMatch(html(mount(makeHass({ recipeId: null }))), /steam/);
  assert.doesNotMatch(html(mount(makeHass({ method: "pourover" }))), /steam/);
  // An older integration (no attributes): no row.
  const old = makeHass();
  delete old.states[RECIPE].attributes.steam_switch;
  delete old.states[RECIPE].attributes.steam_after_brew;
  assert.doesNotMatch(html(mount(old)), /steam/);
  // The select not known: no row.
  const unk = makeHass();
  unk.states[RECIPE].state = "unavailable";
  assert.doesNotMatch(html(mount(unk)), /steam/);
  // Theme tokens only; no scrolling sideways (the label ellipsizes).
  assert.doesNotMatch(Grind.styles, /#[0-9a-fA-F]{3,8}\b|rgba?\(/);
  assert.match(Grind.styles, /\.grind \.row-label \{[^}]*overflow: hidden[^}]*text-overflow: ellipsis/);
  scenarios++;
}

// 2. Acts at once: checkbox and label both set the value, shown at once,
//    sent with recipe/set_steam through the station's entity; "modified"
//    follows the select's modified_fields.
{
  const hass = makeHass();
  const el = mount(hass);
  toggleBox(el, true);
  assert.equal(checked(el), true); // shown before the answer
  assert.equal(setCalls(hass).length, 1);
  assert.deepEqual(setCalls(hass)[0], { type: "coffee_assistant/recipe/set_steam", entity_id: RECIPE, value: true });
  await tick();
  assert.equal(checked(el), true); // kept until the state moves on
  refresh(el, hass, { steam_after_brew: true, modified: true, modified_fields: ["steam_after_brew"] });
  assert.match(html(el), /<div class="row steam modified" data-role="steam-row" data-modified="true" title="The settings differ from this recipe"/);
  assert.doesNotMatch(html(el), /<div class="row modified" data-role="(grind|dose)-row"/);
  assert.equal(checked(el), true);
  tapLabel(el);
  assert.equal(checked(el), false);
  assert.equal(setCalls(hass).at(-1).value, false);
  await tick();
  refresh(el, hass, { steam_after_brew: false, modified: false, modified_fields: [] });
  assert.equal(checked(el), false);
  assert.doesNotMatch(html(el), /steam modified/);
  const n = setCalls(hass).length;
  toggleBox(el, false);
  assert.equal(setCalls(hass).length, n);
  // Same mark as the recipe rows.
  assert.match(Grind.styles, /\.row\.modified \.row-label \{ color: var\(/);
  assert.match(Grind.styles, /\.row\.modified \.check \{ outline: 1px solid var\(/);
  // The real ha-checkbox is 20px + the 8px gap of its empty label slot wide
  // (source reading, decision D19): pinned to the box so it centres in .check.
  assert.match(Grind.styles, /\.check ha-checkbox \{ flex: none; width: var\(--ha-checkbox-size, 20px\); height: var\(--ha-checkbox-size, 20px\); \}/);
  scenarios++;
}

// 3. A value from outside wins; a refused value goes back with a message.
{
  const hass = makeHass({ value: false });
  const el = mount(hass);
  assert.equal(checked(el), false);
  refresh(el, hass, { steam_after_brew: true, modified: true, modified_fields: ["steam_after_brew"] });
  assert.equal(checked(el), true);
  // Our tap is stored, then another client changes it: that wins.
  toggleBox(el, false);
  await tick();
  assert.equal(checked(el), false); // stored, state not yet moved
  refresh(el, hass, { steam_after_brew: false }); // the echo of our write
  assert.equal(checked(el), false);
  refresh(el, hass, { steam_after_brew: true }); // then another client
  assert.equal(checked(el), true);
  // An outside change while our tap is still on its way: ours shows until done.
  let release;
  hass.hold = new Promise((r) => { release = r; });
  toggleBox(el, false);
  assert.equal(checked(el), false);
  release();
  await tick();
  hass.hold = null;
  // Refused (each code): back to the state, a message.
  for (const code of ["recipe_steam_no_switch", "recipe_steam_no_recipe", "invalid_format"]) {
    const h2 = makeHass({ value: false, sendFails: code });
    const e2 = mount(h2);
    toggleBox(e2, true);
    assert.equal(checked(e2), true);
    await tick();
    assert.equal(checked(e2), false);
    assert.equal(e2.events.at(-1).detail.message, "Refused " + code);
  }
  scenarios++;
}

// 4. Never the value of another recipe or scale: the value is the select's
//    own attribute, so a recipe change shows the new one at once; a recipe
//    without a value drops the row.
{
  const hass = makeHass({ value: true });
  const el = mount(hass);
  assert.equal(checked(el), true);
  refresh(el, hass, { recipe_id: "R2", steam_after_brew: false }, "Abend");
  assert.equal(checked(el), false);
  refresh(el, hass, { recipe_id: "R3", steam_after_brew: null, steam_recipe: null }, "Pour");
  assert.doesNotMatch(html(el), /steam/);
  // A tap on a hidden row does nothing.
  tapLabel(el);
  toggleBox(el, true);
  assert.equal(setCalls(hass).length, 0);
  // Another scale: its own select.
  const h3 = makeHass({ value: true });
  const e3 = mount(h3);
  assert.equal(checked(e3), true);
  e3.context = { entity_id: PROFILE_B };
  assert.doesNotMatch(html(e3), /steam-label/);
  scenarios++;
}

// 5. German.
{
  const el = mount(makeHass({ language: "de" }));
  assert.match(steamRow(el), /Nach Bezug für Dampf aufheizen/);
  scenarios++;
}

console.log(`card_steam_test: ${scenarios} scenarios ok`);
