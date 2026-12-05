// Node-only test of the brew card on a station without a machine switch
// (onboarding, ADR 0073): such a station has none of the 14 pump entities
// (no target shot time, pump minimum, standard pump power number), so the
// websocket answers null for their ids. The card must run without them: no
// console error, no empty placeholder (a feature without anything to show is
// hidden and has no height), and no hint that names a setting that does not
// exist (the "Save as new recipe" dialog).
// Run: node tests/card_onboarding_test.mjs (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";
import fs from "node:fs";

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
    return null; // the test drives the element's methods directly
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
      addEventListener: () => {},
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

// Stand-in for Home Assistant's hui-select-options-card-feature.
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

const here = path.dirname(fileURLToPath(import.meta.url));
const CARD = path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
await import(CARD);
const Card = customElements.get("coffee-assistant-brew-card");
const Feature = customElements.get("coffee-assistant-recipe-select");
const Preview = customElements.get("coffee-assistant-profile-preview");
const BeanSelect = customElements.get("coffee-assistant-bean-select");
const { findRecipeSelect, recipeModified, recipeMenu, suggestRecipeName } = Card.math;
let scenarios = 0;
const flush = () => new Promise((r) => setTimeout(r, 0));

const PROFILE_A = "select.kitchen_scale_pump_profile";
const RECIPE_A = "select.kitchen_scale_recipe";
const BEAN_A = "select.kitchen_scale_bean";
const RATIO_A = "number.kitchen_scale_target_ratio";
const TIME_A = "number.kitchen_scale_target_shot_time";
const PROFILE_B = "select.office_scale_pump_profile";
const RECIPE_B = "select.office_recipe";
const ENTRY_A = "entryA";

function recipeState(state, attrs = {}) {
  return {
    entity_id: RECIPE_A,
    state,
    attributes: state === "unavailable" || state === "unknown"
      ? {}
      : { options: ["none", "Morgen-Espresso", "Allongé"], modified: false, modified_fields: [], recipe_id: state === "none" ? null : "R1", ...attrs },
  };
}

// The websocket list as ``coffee_assistant/recipes`` sends it (test_recipes.py).
const LIST = {
  entry_id: ENTRY_A,
  recipes: [{ id: "R1", name: "Morgen-Espresso" }, { id: "R2", name: "Allongé" }],
  active: "R1",
  modified_fields: ["ratio"],
  current: {
    bean: "01KBEAN1", bean_name: "Pacandé Caicedonia", profile: "target_time",
    profile_label: "target_time", profile_name: "Target time", ratio: 2.6,
    params: { target_shot_time: 30 },
  },
  // 1.0.0b2: the pump minimum is no recipe parameter any more.
  param_entities: { target_shot_time: TIME_A, standard_pump_power: null, allonge_flow: null },
};

function makeHass({ recipe = recipeState("Morgen-Espresso"), withRecipeA = true, language = "en" } = {}) {
  const calls = [];
  const ws = [];
  const hass = {
    language,
    entities: {
      [PROFILE_A]: { entity_id: PROFILE_A, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "devA" },
      [BEAN_A]: { entity_id: BEAN_A, platform: "coffee_assistant", translation_key: "bean", device_id: "devA" },
      [PROFILE_B]: { entity_id: PROFILE_B, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "devB" },
      [RECIPE_B]: { entity_id: RECIPE_B, platform: "coffee_assistant", translation_key: "recipe", device_id: "devB" },
      "select.other_recipe": { platform: "other", translation_key: "recipe", device_id: "devA" },
      ...(withRecipeA ? { [RECIPE_A]: { entity_id: RECIPE_A, platform: "coffee_assistant", translation_key: "recipe", device_id: "devA" } } : {}),
    },
    states: {
      [PROFILE_A]: { entity_id: PROFILE_A, state: "target_time", attributes: { options: ["standard", "target_time"], profile_revision: "a1b2c3d4e5f6" } },
      [BEAN_A]: { entity_id: BEAN_A, state: "Pacandé Caicedonia", attributes: { options: ["Pacandé Caicedonia", "Kenya"] } },
      [PROFILE_B]: { entity_id: PROFILE_B, state: "standard", attributes: { options: ["standard"] } },
      [RECIPE_B]: { entity_id: RECIPE_B, state: "none", attributes: { options: ["none"] } },
      "select.other_recipe": { state: "x", attributes: {} },
      [TIME_A]: { entity_id: TIME_A, state: "30.0", attributes: { unit_of_measurement: "s", min: 10, max: 90, step: 1 } },
      [RATIO_A]: { entity_id: RATIO_A, state: "2.6", attributes: { min: 0, max: 5, step: 0.1 } },
    },
    calls,
    ws,
    fail: null,
    callService(domain, service, data) {
      calls.push([domain, service, data]);
      if (hass.fail) return Promise.reject(new Error(hass.fail));
      return Promise.resolve();
    },
    callWS: async (msg) => {
      ws.push(msg);
      return LIST;
    },
  };
  if (withRecipeA) hass.states[RECIPE_A] = recipe;
  return hass;
}

function mount(hass, context = { entity_id: PROFILE_A }) {
  const el = new Feature();
  el.setConfig(Feature.getStubConfig());
  el.hass = hass;
  el.context = context;
  return el;
}
const native = (el) => el.shadowRoot.children[0];
const bar = (el) => el._bar.innerHTML;
const dialog = (el) => el._dlg.innerHTML;


const DEFS = JSON.parse(fs.readFileSync(path.join(here, "fixtures/profile_definitions.json"), "utf8"));
const NO_PUMP_ENTITIES = { target_shot_time: null, standard_pump_power: null, allonge_flow: null };
const errors = [];
console.error = (...a) => errors.push(a.join(" "));

// 1. "Save as new recipe" on a station without the target shot time number:
//    the values are listed, the hint about the "Target shot time setting" is
//    not shown. With the number it is (as before).
{
  const hass = makeHass({ recipe: recipeState("Morgen-Espresso", { modified: true }) });
  const el = mount(hass);
  const list = { ...LIST, param_entities: NO_PUMP_ENTITIES };
  hass.callWS = async (msg) => {
    hass.ws.push(msg);
    return list;
  };
  await el._action("save_new");
  assert.equal(el._dialog.kind, "save_new");
  const html = dialog(el);
  assert.match(html, /<span class="k">Target time<\/span><span class="v">30 s<\/span>/, "the value is still listed");
  assert.match(html, /The card(&#39;|')s current settings are taken over/);
  assert.doesNotMatch(html, /Target shot time setting/, "no hint about a setting that is not there");
  const withNumber = mount(makeHass({ recipe: recipeState("Morgen-Espresso", { modified: true }) }));
  await withNumber._action("save_new");
  assert.match(dialog(withNumber), /The target time is also set as the Target shot time setting/);
  scenarios++;
}

// 2. The profile preview of every built-in profile on such a station: the
//    websocket names no pump entity (pump minimum, target time, standard
//    power, ratio), the select says the pump is not controllable and there is
//    no auto-stop target. A graph profile draws; the adaptive "Target time"
//    and "Standard" (a row of a number that does not exist) are hidden with
//    no markup and no height.
{
  const flushAll = () => new Promise((r) => setTimeout(r, 0));
  const shown = [];
  for (const def of DEFS.builtins) {
    const hass = {
      language: "en",
      entities: { [PROFILE_A]: { entity_id: PROFILE_A, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "devA" } },
      states: {
        [PROFILE_A]: {
          entity_id: PROFILE_A, state: def.label,
          attributes: { options: DEFS.builtins.map((p) => p.label), pump_controllable: false, auto_stop_target: false },
        },
      },
      callService() {},
      callWS: async () => ({
        entry_id: ENTRY_A, profile: def, pump_min: 0, full_flow: null, model_min: 0,
        pump_min_entity: null, target_time_entity: null, standard_power_entity: null, ratio_entity: null,
        pump_controllable: false, auto_stop_target: false,
      }),
    };
    const el = new Preview();
    el._width = 320;
    el.setConfig(Preview.getStubConfig());
    el.hass = hass;
    el.context = { entity_id: PROFILE_A };
    await flushAll();
    const html = el.shadowRoot.innerHTML || "";
    if (def.throttle === "target_time" || def.standard) {
      assert.equal(html, "", `${def.label}: nothing to show, no placeholder`);
      assert.equal(el.style.display, "none", `${def.label}: hidden`);
      assert.doesNotMatch(html, /placeholder|data-role="loading"/);
    } else {
      assert.match(html, /<svg/, `${def.label}: the graph is drawn`);
      assert.doesNotMatch(html, /data-role="loading"/);
      shown.push(def.label);
    }
  }
  assert.ok(shown.length >= 3, "graph profiles draw");
  scenarios++;
}

// 3. The websocket may leave the entity ids out altogether (an older
//    backend): the same, no error.
{
  const def = DEFS.builtins.find((p) => !p.standard && p.throttle !== "target_time");
  const hass = makeHass();
  hass.callWS = async () => ({ entry_id: ENTRY_A, profile: def, pump_min: 0 });
  hass.states[PROFILE_A].state = def.label;
  const el = new Preview();
  el._width = 320;
  el.setConfig(Preview.getStubConfig());
  el.hass = hass;
  el.context = { entity_id: PROFILE_A };
  await flush();
  assert.match(el.shadowRoot.innerHTML || "", /<svg/);
  scenarios++;
}

assert.deepEqual(errors, [], "no console error");
await flush();
console.log(`card onboarding: ${scenarios} scenarios OK`);
