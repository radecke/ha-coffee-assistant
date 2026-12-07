// Node-only test of the profile select tile feature (1.2.0a7): Home
// Assistant's select-options feature hosted for the tile's own pump profile
// select (context = the tile's entity, profile icon, follows hass), the
// selection calling select.select_option, disabled while unavailable,
// nothing for other entities, waiting for the native element, and the bean
// dropdown's coffee bean icon.
// Run: node tests/card_profile_select_test.mjs (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";

class FakeHTMLElement {
  constructor() {
    this.style = {};
  }
  attachShadow() {
    const children = [];
    this.shadowRoot = { children, appendChild: (c) => children.push(c) };
    return this.shadowRoot;
  }
}
const registry = new Map();
const waiting = new Map();
globalThis.HTMLElement = FakeHTMLElement;
globalThis.customElements = {
  get: (n) => registry.get(n),
  define: (n, c) => {
    registry.set(n, c);
    for (const resolve of waiting.get(n) || []) resolve(c);
    waiting.delete(n);
  },
  whenDefined: (n) => registry.has(n)
    ? Promise.resolve(registry.get(n))
    : new Promise((resolve) => waiting.set(n, [...(waiting.get(n) || []), resolve])),
};
globalThis.document = { createElement: (n) => new (registry.get(n))() };
globalThis.window = globalThis;
globalThis.navigator ??= { language: "en" };
globalThis.requestAnimationFrame = () => 1;
globalThis.cancelAnimationFrame = () => {};
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
console.info = () => {};

const here = path.dirname(fileURLToPath(import.meta.url));
const CARD = path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
await import(CARD);
const Card = customElements.get("coffee-assistant-brew-card");
const Feature = customElements.get("coffee-assistant-profile-select");
const BeanFeature = customElements.get("coffee-assistant-bean-select");
const Preview = customElements.get("coffee-assistant-profile-preview");
let scenarios = 0;

const flush = () => new Promise((r) => setTimeout(r, 0));

// Stand-in for Home Assistant's hui-select-options-card-feature (until
// 2026.10 it reads hass.states[context.entity_id] and calls
// hass.callService; from 2026.11 the same through Lit contexts): renders
// a dropdown of the entity's options, disabled while unavailable.
class FakeSelectOptions {
  constructor() {
    this.config = null;
    this.hass = null;
    this.context = null;
    this._dropdownIconPath = undefined;
    this.style = {};
    FakeSelectOptions.made++;
  }
  setConfig(config) {
    this.config = config;
  }
  view() {
    const st = this.hass && this.context && this.hass.states[this.context.entity_id];
    if (!st) return null;
    return {
      value: st.state, options: st.attributes.options || [],
      disabled: st.state === "unavailable", icon: this._dropdownIconPath,
    };
  }
  select(option) {
    const st = this.hass.states[this.context.entity_id];
    if (option === st.state || !st.attributes.options.includes(option)) return;
    this.hass.callService("select", "select_option", { entity_id: this.context.entity_id, option });
  }
}
FakeSelectOptions.made = 0;


const PROFILE_A = "select.kitchen_scale_pump_profile";
const PROFILE_B = "select.office_scale_pump_profile";
const BEAN_A = "select.kitchen_scale_bean";
const ICON_PROFILE_START = "M3,14L3.5,14.07L8.07,9.5C7.89,8.85";

function makeHass({ state = "standard" } = {}) {
  const calls = [];
  return {
    language: "en",
    entities: {
      [PROFILE_A]: { entity_id: PROFILE_A, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "devA" },
      [PROFILE_B]: { entity_id: PROFILE_B, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "devB" },
      [BEAN_A]: { entity_id: BEAN_A, platform: "coffee_assistant", translation_key: "bean", device_id: "devA" },
      "select.other": { entity_id: "select.other", platform: "other", translation_key: "pump_profile", device_id: "devX" },
    },
    states: {
      [PROFILE_A]: { entity_id: PROFILE_A, state, attributes: state === "unavailable" ? {} : { options: ["standard", "blooming"], profile_revision: "a1b2c3d4e5f6" } },
      [PROFILE_B]: { entity_id: PROFILE_B, state: "standard", attributes: { options: ["standard"], profile_revision: "a1b2c3d4e5f6" } },
      [BEAN_A]: { entity_id: BEAN_A, state: "Ethiopia", attributes: { options: ["Ethiopia", "Brazil"] } },
      "select.other": { entity_id: "select.other", state: "x", attributes: { options: ["x"] } },
    },
    callService: (domain, service, data) => calls.push([domain, service, data]),
    calls,
  };
}
function mount(hass, context = { entity_id: PROFILE_A }, config = Feature.getStubConfig()) {
  const el = new Feature();
  el.setConfig(config);
  el.hass = hass;
  el.context = context;
  return el;
}
const inner = (el) => el.shadowRoot.children[0];

// 0. Waiting for the native element: nothing shown (no height), then the
//    feature appears when Home Assistant defines it.
{
  const el = mount(makeHass());
  assert.equal(inner(el), undefined, "no native element yet");
  assert.equal(el._featureHidden, true);
  customElements.define("hui-select-options-card-feature", FakeSelectOptions);
  await flush();
  assert.ok(inner(el), "the feature appears");
  assert.deepEqual(inner(el).context, { entity_id: PROFILE_A });
  assert.equal(el._featureHidden, false);
  scenarios++;
}

// 1. Registration: only for this integration's profile select, named.
{
  const reg = window.customCardFeatures.find((f) => f.type === "coffee-assistant-profile-select");
  assert.ok(reg, "registered");
  assert.equal(reg.name, "Coffee Assistant profile");
  assert.equal(reg.configurable, false);
  assert.equal(Feature.getStubConfig().type, "custom:coffee-assistant-profile-select");
  const hass = makeHass();
  assert.equal(reg.isSupported(hass, { entity_id: PROFILE_A }), true);
  assert.equal(reg.isSupported(hass, { entity_id: PROFILE_B }), true);
  assert.equal(reg.isSupported(hass, { entity_id: BEAN_A }), false);
  assert.equal(reg.isSupported(hass, { entity_id: "select.other" }), false);
  assert.equal(reg.isSupported(hass, {}), false);
  // The German name of the picker.
  const text = (await import("node:fs")).readFileSync(CARD, "utf8");
  assert.match(text, /profile_select_name: "Coffee Assistant Profil"/);
  scenarios++;
}

// 2. Hosted for the tile's own entity: select-options config, context = the
//    tile's profile select, the profile icon, options with the active one.
{
  const hass = makeHass();
  const el = mount(hass);
  const sel = inner(el);
  assert.deepEqual(sel.config, { type: "select-options" });
  assert.deepEqual(sel.context, { entity_id: PROFILE_A });
  assert.equal(sel.hass, hass);
  assert.ok(sel._dropdownIconPath.startsWith(ICON_PROFILE_START), "mdi:chart-timeline-variant");
  assert.deepEqual(sel.style, { display: "block", width: "100%" });
  assert.deepEqual(sel.view(), { value: "standard", options: ["standard", "blooming"], disabled: false, icon: sel._dropdownIconPath });
  // The second scale's tile hosts its own entity.
  const el2 = mount(hass, { entity_id: PROFILE_B });
  assert.deepEqual(inner(el2).context, { entity_id: PROFILE_B });
  scenarios++;
}

// 3. Choosing calls select.select_option on the tile's entity; the current
//    one again calls nothing; a new hass is followed.
{
  const hass = makeHass();
  const el = mount(hass);
  inner(el).select("blooming");
  assert.deepEqual(hass.calls, [["select", "select_option", { entity_id: PROFILE_A, option: "blooming" }]]);
  inner(el).select("standard");
  assert.equal(hass.calls.length, 1);
  const h2 = makeHass();
  h2.states[PROFILE_A] = { ...h2.states[PROFILE_A], state: "blooming" };
  el.hass = h2;
  assert.equal(inner(el).hass, h2);
  assert.equal(inner(el).view().value, "blooming");
  scenarios++;
}

// 4. Unavailable: the dropdown is disabled (the feature stays). Nothing for
//    an entity that is no profile select; one native element only.
{
  const el = mount(makeHass({ state: "unavailable" }));
  assert.equal(inner(el).view().disabled, true);
  const other = mount(makeHass(), { entity_id: "select.other" });
  assert.equal(inner(other), undefined, "no native feature for another entity");
  const none = mount(makeHass(), {});
  assert.equal(inner(none), undefined);
  const el3 = mount(makeHass());
  const first = inner(el3);
  el3.hass = makeHass();
  assert.equal(inner(el3), first);
  assert.equal(el3.shadowRoot.children.length, 1);
  scenarios++;
}

// 5. The bean dropdown shows a coffee bean of its own (filled oval, the
//    groove cut out with evenodd), not the cup.
{
  const hass = makeHass();
  const bean = new BeanFeature();
  bean.setConfig({ type: "custom:coffee-assistant-bean-select" });
  bean.hass = hass;
  bean.context = { entity_id: PROFILE_A };
  const sel = bean.shadowRoot.children[0];
  assert.ok(sel._dropdownIconPath.startsWith("M5.3,18.7A9.5,6.4 -45 1 1 18.7,5.3A9.5,6.4 -45 1 1 5.3,18.7Z"), "own bean");
  assert.ok(!sel._dropdownIconPath.startsWith("M2,21V19H20V21H2"), "not the cup");
  assert.equal((sel._dropdownIconPath.match(/Z/g) || []).length, 2, "outline plus groove");
  scenarios++;
}

console.log(`card profile select: ${scenarios} scenarios OK`);
