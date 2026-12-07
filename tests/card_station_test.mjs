// Node-only test of the brew card's station parts (T7): the basic-mode hint
// from live_ready and the station's Brew switch control (ADR 0059).
// Run: node tests/card_station_test.mjs   (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";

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
await import(path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js"));
const Card = customElements.get("coffee-assistant-brew-card");
const { findBrewSwitch } = Card.math;

let scenarios = 0;

class FakeEl {
  constructor() {
    this.hiddenClass = true;
    this.on = false;
    this.attrs = {};
    this.textContent = "";
    this.title = "";
    this.disabled = false;
    this.classList = {
      toggle: (name, force) => {
        if (name === "hidden") this.hiddenClass = !!force;
        if (name === "on") this.on = !!force;
      },
    };
  }
  setAttribute(k, v) {
    this.attrs[k] = v;
  }
}

function makeCard(config = {}) {
  const card = new Card();
  card._render = () => {};
  card._renderChart = () => {};
  card._load = () => {};
  card.setConfig(config);
  card._built = true;
  card._els = {
    brewSwitch: new FakeEl(),
    brewSwitchText: new FakeEl(),
    brewSwitchShort: new FakeEl(),
    basicHint: new FakeEl(),
  };
  return card;
}

const reg = (entity_id, device_id, extra = {}) => ({
  entity_id,
  platform: "coffee_assistant",
  translation_key: "brew",
  device_id,
  ...extra,
});

function makeHass(state = "off", calls = [], fail = null) {
  return {
    language: "en",
    entities: {
      "switch.kitchen_brew": reg("switch.kitchen_brew", "devA"),
      "switch.kitchen_brew_ready": reg("switch.kitchen_brew_ready", "devA", { translation_key: "brew_ready" }),
      "switch.other_brew": { entity_id: "switch.other_brew", platform: "other", translation_key: "brew", device_id: "devX" },
    },
    devices: { devA: { id: "devA", primary_config_entry: "entryA" } },
    states: { "switch.kitchen_brew": { state, attributes: {} } },
    callService: async (domain, service, data) => {
      calls.push([domain, service, data]);
      if (fail) throw fail;
    },
  };
}

// 1. The basic-mode hint comes from live_ready.basic_mode and shows where a
//    brew is about to run or runs (ready view or live brew), same words as
//    common.basic_mode_auto_stop_hint in strings.json, en and de.
{
  const strings = JSON.parse(
    (await import("node:fs")).readFileSync(path.join(here, "../custom_components/coffee_assistant/strings.json"), "utf8")
  );
  const de = JSON.parse(
    (await import("node:fs")).readFileSync(path.join(here, "../custom_components/coffee_assistant/translations/de.json"), "utf8")
  );
  const card = makeCard();
  card._onLive({ type: "live_ready", ready: true, basic_mode: true });
  assert.equal(card._basicMode, true);
  card._syncBasicHint();
  assert.equal(card._els.basicHint.hiddenClass, false);
  assert.equal(card._els.basicHint.textContent, strings.common.basic_mode_auto_stop_hint);
  card._hass = { language: "de" };
  card._syncBasicHint();
  assert.equal(card._els.basicHint.textContent, de.common.basic_mode_auto_stop_hint);
  card._hass = null;
  // Not in the history view: the hint is about a brew that runs.
  card._onLive({ type: "live_ready", ready: false, basic_mode: true });
  card._syncBasicHint();
  assert.equal(card._els.basicHint.hiddenClass, true);
  // A running brew shows it again.
  card._onLive({ type: "live_start", start_ts: 0, dose: 18, points: [], weight: 0, flow: 0, elapsed: 0, phase: "brewing" });
  card._syncBasicHint();
  assert.equal(card._els.basicHint.hiddenClass, false);
  // A provider station (basic_mode false, or a message without the field).
  card._onLive({ type: "live_ready", ready: false, basic_mode: false });
  assert.equal(card._basicMode, false);
  card._syncBasicHint();
  assert.equal(card._els.basicHint.hiddenClass, true);
  card._onLive({ type: "live_ready", ready: false });
  assert.equal(card._basicMode, false, "older message: no hint");
  scenarios++;
}

// 2. A change of basic_mode alone re-renders the card.
{
  const card = makeCard();
  let renders = 0;
  card._render = () => renders++;
  card._onLive({ type: "live_ready", ready: false, basic_mode: false });
  const first = renders;
  card._onLive({ type: "live_ready", ready: false, basic_mode: false });
  assert.equal(renders, first, "unchanged: no render");
  card._onLive({ type: "live_ready", ready: false, basic_mode: true });
  assert.equal(renders, first + 1);
  scenarios++;
}

// 3. Finding the station's Brew switch: this integration's switch with the
//    translation key "brew", on the configured device or entry; without
//    either the only one; two stations and no target: none (no guessing).
{
  const hass = makeHass();
  assert.equal(findBrewSwitch(hass, {}), "switch.kitchen_brew");
  assert.equal(findBrewSwitch(hass, { device_id: "devA" }), "switch.kitchen_brew");
  assert.equal(findBrewSwitch(hass, { device_id: "devB" }), null);
  assert.equal(findBrewSwitch(hass, { entry_id: "entryA" }), "switch.kitchen_brew");
  assert.equal(findBrewSwitch(hass, { entry_id: "entryB" }), null);
  assert.equal(findBrewSwitch(hass, { entity: "switch.kitchen_brew_ready" }), "switch.kitchen_brew", "device of the entity");
  // (Home Assistant replaces the registry objects when they change; the lookup is kept per object.)
  hass.entities = { ...hass.entities, "switch.second_brew": reg("switch.second_brew", "devB") };
  hass.devices = { ...hass.devices, devB: { id: "devB", primary_config_entry: "entryB" } };
  assert.equal(findBrewSwitch(hass, {}), null, "two stations, no target");
  assert.equal(findBrewSwitch(hass, { entry_id: "entryB" }), "switch.second_brew");
  assert.equal(findBrewSwitch(null, {}), null);
  assert.equal(findBrewSwitch({}, {}), null);
  scenarios++;
}

// 4. The control follows the switch's state: off = "Start brew", on = "Stop
//    brew" (a brew running however it started), unavailable = disabled,
//    no switch (older station) = hidden. German too.
{
  const card = makeCard();
  const e = card._els.brewSwitch;
  card._hass = makeHass("off");
  card._syncBrewSwitch();
  assert.equal(e.hiddenClass, false);
  assert.equal(e.on, false);
  assert.equal(e.attrs["aria-pressed"], "false");
  assert.equal(card._els.brewSwitchText.textContent, "Start brew");
  // Compact form (narrow cards): short word, full text as aria-label and title.
  assert.equal(card._els.brewSwitchShort.textContent, "Start");
  assert.equal(e.attrs["aria-label"], "Start brew");
  assert.equal(e.disabled, false);
  card._hass = makeHass("on");
  card._syncBrewSwitch();
  assert.equal(e.on, true);
  assert.equal(e.attrs["aria-pressed"], "true");
  assert.equal(card._els.brewSwitchText.textContent, "Stop brew");
  assert.equal(e.title, "Stop brew");
  card._hass = { ...makeHass("on"), language: "de" };
  card._syncBrewSwitch();
  assert.equal(card._els.brewSwitchText.textContent, "Bezug stoppen");
  assert.equal(card._els.brewSwitchShort.textContent, "Stopp");
  assert.equal(e.attrs["aria-label"], "Bezug stoppen");
  for (const state of ["unavailable", "unknown"]) {
    card._hass = makeHass(state);
    card._syncBrewSwitch();
    assert.equal(e.disabled, true, state);
    assert.equal(e.on, false);
  }
  const noSwitch = makeHass("off");
  delete noSwitch.entities["switch.kitchen_brew"];
  card._hass = noSwitch;
  card._syncBrewSwitch();
  assert.equal(e.hiddenClass, true);
  card._hass = null;
  card._syncBrewSwitch();
  assert.equal(e.hiddenClass, true);
  scenarios++;
}

// 5. Tapping: off -> switch.turn_on, on -> switch.turn_off, with the Brew
//    switch's entity_id only; a second tap while the call runs does nothing;
//    a failing call (the machine switch could not be turned on) leaves the
//    control as it was, the error is Home Assistant's to show.
{
  const calls = [];
  const card = makeCard();
  card._hass = makeHass("off", calls);
  card._syncBrewSwitch();
  await card._toggleBrewSwitch();
  assert.deepEqual(calls, [["switch", "turn_on", { entity_id: "switch.kitchen_brew" }]]);
  card._settleBrewSwitch();
  card._hass = makeHass("on", calls);
  card._syncBrewSwitch();
  await card._toggleBrewSwitch();
  assert.deepEqual(calls[1], ["switch", "turn_off", { entity_id: "switch.kitchen_brew" }]);
  card._settleBrewSwitch();

  let release;
  const slow = makeHass("off", calls);
  slow.callService = (d, s, data) => {
    calls.push([d, s, data]);
    return new Promise((r) => (release = r));
  };
  card._hass = slow;
  card._syncBrewSwitch();
  const first = card._toggleBrewSwitch();
  await card._toggleBrewSwitch();
  assert.equal(calls.length, 3, "no second call while busy");
  release();
  await first;
  assert.equal(card._els.brewSwitch.disabled, false);
  card._settleBrewSwitch();

  card._hass = makeHass("off", calls, new Error("machine switch failed"));
  card._syncBrewSwitch();
  await card._toggleBrewSwitch();
  assert.equal(calls.length, 4);
  assert.equal(card._els.brewSwitch.disabled, false, "usable again after a failure");

  // No switch: nothing is called.
  card._hass = { ...makeHass("off", calls), entities: {} };
  card._syncBrewSwitch();
  await card._toggleBrewSwitch();
  assert.equal(calls.length, 4);
  scenarios++;
}

// 5b. T3.6: label and state change with the tap, not with the answer; the
//     entity's state takes over when it has caught up; a failed call (or an
//     entity that never follows) puts the control back. The button is not
//     greyed meanwhile, and there is no confirmation.
{
  const e = (card) => card._els.brewSwitch;
  const text = (card) => card._els.brewSwitchText.textContent;
  // The tap, the answer pending: "Stop brew" already shows.
  let release;
  let card = makeCard();
  const slow = makeHass("off");
  slow.callService = () => new Promise((r) => (release = r));
  card._hass = slow;
  card._syncBrewSwitch();
  assert.equal(text(card), "Start brew");
  const pending = card._toggleBrewSwitch();
  assert.equal(text(card), "Stop brew", "the label changed at once");
  assert.equal(e(card).on, true);
  assert.equal(e(card).attrs["aria-pressed"], "true");
  assert.equal(e(card).disabled, false, "not greyed");
  // A hass update that still shows "off" (the entity has not caught up) keeps the tapped state.
  card.hass = makeHass("off");
  assert.equal(text(card), "Stop brew");
  release();
  await pending;
  assert.equal(text(card), "Stop brew", "after the answer, before the entity follows");
  // The entity follows: its state shows (and the tap's expectation is gone).
  card.hass = makeHass("on");
  assert.equal(text(card), "Stop brew");
  assert.equal(card._brewSwitchWant, null);
  card.hass = makeHass("off");
  assert.equal(text(card), "Start brew", "later changes follow the entity again");
  card._settleBrewSwitch();

  // A failed call: back at once (and the state is the entity's).
  card = makeCard();
  card._hass = makeHass("off", [], new Error("machine switch failed"));
  card._syncBrewSwitch();
  const failed = card._toggleBrewSwitch();
  assert.equal(text(card), "Stop brew", "shown at the tap");
  await failed;
  assert.equal(text(card), "Start brew", "reverted by the error");
  assert.equal(e(card).on, false);
  assert.equal(card._brewSwitchWant, null);

  // The call went through but the entity never follows: after the grace time the real state shows.
  card = makeCard();
  card._hass = makeHass("off");
  card._syncBrewSwitch();
  const realSetTimeout = globalThis.setTimeout;
  let fire = null;
  globalThis.setTimeout = (fn) => ((fire = fn), 1);
  try {
    await card._toggleBrewSwitch();
  } finally {
    globalThis.setTimeout = realSetTimeout;
  }
  assert.equal(text(card), "Stop brew");
  assert.ok(fire, "a grace timer runs");
  fire();
  assert.equal(text(card), "Start brew", "the entity did not follow: its state shows");
  scenarios++;
}

// 6. The state follows hass updates without a websocket message: the hass
//    setter syncs the control.
{
  const card = makeCard();
  card.hass = makeHass("off");
  assert.equal(card._els.brewSwitch.on, false);
  card.hass = makeHass("on");
  assert.equal(card._els.brewSwitch.on, true);
  scenarios++;
}

// 7. Card identity: element and picker names (en/de), the version of the
//    manifest is checked in test_card.py.
{
  assert.ok(customElements.get("coffee-assistant-brew-card-editor"));
  const types = window.customCards.map((c) => c.type);
  assert.ok(types.includes("coffee-assistant-brew-card"));
  assert.ok(types.includes("coffee-assistant-profile-editor"));
  assert.ok(!types.some((t) => /difluid/.test(t)));
  for (const t of ["profile-preview", "bean-select", "profile-select", "recipe-select", "grind-select"]) {
    assert.ok(customElements.get(`coffee-assistant-${t}`), t);
  }
  scenarios++;
}

console.log(`card station: ${scenarios} scenarios OK`);
