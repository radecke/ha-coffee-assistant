// Node-only test of the brew profile tile feature (1.2.0a7; since decision
// 0095 a button that opens the profile picker, with the graph in it): for
// this integration's profile select only, registration, the button's label,
// name (as Home Assistant formats the option) and icon, following hass,
// disabled while unavailable, the bean icon. The button, graph and dialog in
// a browser: card_choice_*_test.mjs.
// Run: node tests/card_profile_select_test.mjs (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";

class FakeHTMLElement {
  constructor() {
    this.style = {};
    this.attributes = {};
    this.classList = { toggle() {} };
    this.innerHTML = "";
    this.parts = {};
  }
  attachShadow() {
    const children = [];
    this.shadowRoot = { children, appendChild: (c) => children.push(c) };
    return this.shadowRoot;
  }
  setAttribute(k, v) {
    this.attributes[k] = v;
  }
  appendChild() {}
  // The wrapper's button and the button's row, made on first use.
  querySelector(sel) {
    if (sel !== ".rbtn" && sel !== ".rrow") return null;
    if (sel === ".rbtn" && !this.innerHTML) return null;
    return (this.parts[sel] ||= new FakeHTMLElement());
  }
}
// Stands in for the graph element in the button.
class FakeGraph extends FakeHTMLElement {
  setConfig(config) {
    this.config = config;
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
  createElement: (n) => (n === "coffee-assistant-profile-preview" ? new FakeGraph() : new FakeHTMLElement()),
};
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
const wrapper = (el) => el.shadowRoot.children[0];
const btn = (el) => wrapper(el).parts[".rbtn"];
const row = (el) => btn(el).parts[".rrow"].innerHTML;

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

// 2. The tile's own entity: a button with label, name and the profile icon;
//    the second scale's tile has its own.
{
  const el = mount(makeHass());
  assert.match(row(el), /<span class="rtop">Brew profile<\/span>/);
  assert.match(row(el), /<span class="rname">Standard<\/span>/);
  assert.ok(row(el).includes(ICON_PROFILE_START), "mdi:chart-timeline-variant");
  assert.equal(btn(el).disabled, false);
  assert.equal(el._graph.config.type, "custom:coffee-assistant-profile-preview");
  assert.equal(el._graph._graphOnly, true);
  const hass = makeHass();
  hass.states[PROFILE_B].state = "blooming";
  const el2 = mount(hass, { entity_id: PROFILE_B });
  assert.match(row(el2), /<span class="rname">Blooming/);
  scenarios++;
}

// 3. A new hass is followed; Home Assistant's state formatting names the
//    option.
{
  const el = mount(makeHass());
  const h2 = makeHass();
  h2.states[PROFILE_A] = { ...h2.states[PROFILE_A], state: "blooming" };
  h2.formatEntityState = () => "Blooming (shown)";
  el.hass = h2;
  assert.match(row(el), />Blooming \(shown\)</);
  assert.equal(el._graph.hass, h2);
  scenarios++;
}

// 3b. Throttle: a hass in which none of this integration's states changed
//     does not reach the graph; a changed own state does.
{
  const hass = makeHass();
  const el = mount(hass);
  el._graph.hass = null;
  el.hass = hass;
  assert.equal(el._graph.hass, null, "same hass: no update");
  el.hass = { ...hass, states: { ...hass.states, "light.x": { entity_id: "light.x", state: "on", attributes: {} } } };
  assert.equal(el._graph.hass, null, "an unrelated state changed: no update");
  const moved = { ...hass, states: { ...hass.states, [PROFILE_A]: { ...hass.states[PROFILE_A], state: "blooming" } } };
  el.hass = moved;
  assert.equal(el._graph.hass, moved, "an own state changed: update");
  scenarios++;
}

// 4. Unavailable: disabled (the feature stays). Nothing for an entity that
//    is no profile select; one wrapper only.
{
  const el = mount(makeHass({ state: "unavailable" }));
  assert.equal(btn(el).disabled, true);
  const other = mount(makeHass(), { entity_id: "select.other" });
  assert.equal(wrapper(other), undefined, "no button for another entity");
  assert.equal(other._featureHidden, true);
  assert.equal(wrapper(mount(makeHass(), {})), undefined);
  const el3 = mount(makeHass());
  const first = wrapper(el3);
  el3.hass = makeHass();
  assert.equal(wrapper(el3), first);
  assert.equal(el3.shadowRoot.children.length, 3);
  scenarios++;
}

// 5. The bean button shows a coffee bean of its own (filled oval, the
//    groove cut out), not the cup.
{
  const hass = makeHass();
  const bean = new BeanFeature();
  bean.setConfig({ type: "custom:coffee-assistant-bean-select" });
  bean.hass = hass;
  bean.context = { entity_id: PROFILE_A };
  const path = bean.shadowRoot.children[0].innerHTML.match(/<path d="(M5\.28[^"]*)"/)[1];
  assert.equal((path.match(/Z/g) || []).length, 2, "outline plus groove");
  // N1 fix: the groove is two cubic Beziers (smooth S, tapered ends), no straight segments.
  assert.equal(path, "M5.28,18.72A9.5,6.4 -45 1 1 18.72,5.28A9.5,6.4 -45 1 1 5.28,18.72ZM6.90,17.10C12.20,18.16 13.92,7.96 17.10,6.90C11.80,5.84 10.08,16.04 6.90,17.10Z", "bean icon path");
  assert.ok(!/L/.test(path), "no straight segments");
  scenarios++;
}

console.log(`card profile select: ${scenarios} scenarios OK`);
