// Node-only test of how the card finds this integration's profile select
// when the entity registry has no translation key (1.1.4b2): by its attribute
// "profile_revision" (the removed "first_drop_deadline" was the marker before).
// A select of another platform, or a select of this integration without the
// attribute (bean, recipe), is not a profile select.
// Run: node tests/card_profile_select_marker_test.mjs
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";

class FakeHTMLElement {
  constructor() {
    this.style = {};
  }
  attachShadow() {
    return { appendChild() {}, addEventListener() {} };
  }
}
const registry = new Map();
globalThis.HTMLElement = FakeHTMLElement;
globalThis.customElements = {
  get: (n) => registry.get(n),
  define: (n, c) => registry.set(n, c),
  whenDefined: (n) => Promise.resolve(registry.get(n)),
};
globalThis.document = { createElement: () => new FakeHTMLElement() };
globalThis.window = globalThis;
globalThis.navigator ??= { language: "en" };
globalThis.requestAnimationFrame = () => 1;
globalThis.cancelAnimationFrame = () => {};
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
console.info = () => {};

const here = path.dirname(fileURLToPath(import.meta.url));
await import(path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js"));
const { isProfileSelect } = customElements.get("coffee-assistant-brew-card").math;

const PROFILE = "select.kitchen_scale_pump_profile";
const RECIPE = "select.kitchen_scale_recipe";
const FOREIGN = "select.other_integration_mode";
const hass = (entities, states) => ({ entities, states });
const ctx = (id) => ({ entity_id: id });

// The server's own attributes of the profile select (1.1.4b2), no deadline.
const PROFILE_ATTRS = {
  options: ["standard", "blooming"], method: "espresso", profile_revision: "a1b2c3d4e5f6",
  pump_controllable: true, auto_stop_target: true, running: null, running_phase: null,
  last_outcome: null, last_outcome_profile: null, bloom_not_possible: null,
};
let scenarios = 0;

// 1. No translation key: the attribute decides.
{
  const h = hass(
    {
      [PROFILE]: { entity_id: PROFILE, platform: "coffee_assistant" },
      [RECIPE]: { entity_id: RECIPE, platform: "coffee_assistant" },
    },
    {
      [PROFILE]: { entity_id: PROFILE, state: "standard", attributes: PROFILE_ATTRS },
      [RECIPE]: {
        entity_id: RECIPE, state: "none",
        attributes: { options: ["none"], modified: false, modified_fields: [], recipe_id: null, method: "espresso" },
      },
    },
  );
  assert.equal(isProfileSelect(h, ctx(PROFILE)), true);
  // The removed attribute no longer marks a select.
  const old = hass(h.entities, { [PROFILE]: { state: "standard", attributes: { options: [], first_drop_deadline: null } } });
  assert.equal(isProfileSelect(old, ctx(PROFILE)), false);
  // A select of this integration without the marker (the recipe select).
  assert.equal(isProfileSelect(h, ctx(RECIPE)), false);
  scenarios++;
}

// 2. A foreign select is never found, even with the attribute.
{
  const h = hass(
    { [FOREIGN]: { entity_id: FOREIGN, platform: "other_integration" } },
    { [FOREIGN]: { entity_id: FOREIGN, state: "a", attributes: { options: ["a"], profile_revision: "x" } } },
  );
  assert.equal(isProfileSelect(h, ctx(FOREIGN)), false);
  assert.equal(isProfileSelect(h, ctx("sensor.kitchen_scale_weight")), false);
  assert.equal(isProfileSelect(h, null), false);
  scenarios++;
}

// 3. The server's translation key is the first rule and wins either way.
{
  const h = hass(
    { [PROFILE]: { entity_id: PROFILE, platform: "coffee_assistant", translation_key: "pump_profile" } },
    { [PROFILE]: { entity_id: PROFILE, state: "standard", attributes: { options: [] } } },
  );
  assert.equal(isProfileSelect(h, ctx(PROFILE)), true);
  const recipe = hass(
    { [RECIPE]: { entity_id: RECIPE, platform: "coffee_assistant", translation_key: "recipe" } },
    { [RECIPE]: { entity_id: RECIPE, state: "none", attributes: PROFILE_ATTRS } },
  );
  assert.equal(isProfileSelect(recipe, ctx(RECIPE)), false);
  scenarios++;
}

console.log(`card profile select marker: ${scenarios} scenarios OK`);
