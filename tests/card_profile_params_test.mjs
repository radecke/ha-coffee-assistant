// Node-only test of the adjustable profile values in the recipe tile's
// profile preview feature (1.0.2b2, decision 0060): one row per entry of the
// definition's param_details (each field kind), read-only without a chosen
// recipe, - / + with one (debounced websocket call recipe/set_param, a value
// from outside wins, limits lock the buttons, "modified" mark), the stop
// exits' "Target" rows replacing the read-only target row.
// Run: node tests/card_profile_params_test.mjs (also run by test_card.py)
// definition -> drawn points (every built-in profile, an imported one,
// phases of uncertain length, the adaptive throttle profile), the feature
// element (graph, target shot time buttons, switching on a profile change,
// nothing without its entity). Run: node tests/card_profile_preview_test.mjs
// (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";
import fs from "node:fs";
import { fakeClock, fakeWindow } from "./step_hold_clock.mjs";

class FakeHTMLElement {
  constructor() {
    this.style = {};
  }
  attachShadow() {
    const l = [];
    this.shadowRoot = {
      addEventListener: (t, f) => l.push({ t, f }),
      fire: (t, ev) => l.filter((x) => x.t === t).forEach((x) => x.f(ev)),
    };
    return this.shadowRoot;
  }
}
const registry = new Map();
globalThis.HTMLElement = FakeHTMLElement;
globalThis.customElements = {
  get: (n) => registry.get(n),
  define: (n, c) => registry.set(n, c),
};
globalThis.window = globalThis;
globalThis.navigator ??= { language: "en" };
globalThis.requestAnimationFrame = () => 1;
globalThis.cancelAnimationFrame = () => {};
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
console.info = () => {};


const here = path.dirname(fileURLToPath(import.meta.url));
const CARD = process.env.CARD_SRC || path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
await import(CARD);
const Feature = customElements.get("coffee-assistant-profile-preview");
Feature.PARAM_DEBOUNCE_MS = 20;
let scenarios = 0;
const flush = () => new Promise((r) => setTimeout(r, 0));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const SELECT = "select.scale_pump_profile";
const RECIPE = "select.scale_recipe";
const FLOOR_ENTITY = "number.scale_throttle_floor";
const ph = (name, extra = {}) => ({
  name, key: name, duration: 10, power: 100, pause: false, flow: null, transition: "instant",
  transition_duration: 0, targets: [], ...extra,
});
const PROFILE = {
  label: "own", name: "Own", builtin: false, throttle: null, phases: [
    ph("Fill", { power: 60 }), ph("Flow", { flow: 2, power: null }),
    ph("Main", { duration: 40, targets: [{ type: "volumetric", operator: "gte", value: 36 }, { type: "ratio", operator: "gte", value: 2.5 }] }),
  ],
  stop_exits: [{ type: "volumetric", value: 36 }, { type: "ratio", value: 2.5 }],
};
const D = (o) => ({
  phase: 0, phase_key: "Fill", phase_name: "Fill", unit: null, definition_value: o.value,
  recipe_value: o.value, stop: false, modified: false, ...o,
});
const DETAILS = () => [
  D({ key: "p_fill_power", field: "power", unit: "%", min: 0, max: 100, step: 1, value: 60 }),
  D({ key: "p_flow_flow", field: "flow", phase: 1, phase_key: "Flow", phase_name: "Flow", unit: "g/s", min: 0.1, max: 10, step: 0.1, value: 2 }),
  D({ key: "p_main_dur", field: "duration", phase: 2, phase_key: "Main", phase_name: "Main", unit: "s", min: 0.1, max: 120, step: 0.5, value: 40 }),
  D({ key: "p_main_x0", field: "target", target_type: "volumetric", target_index: 0, phase: 2, phase_key: "Main", phase_name: "Main", unit: "g", min: 1, max: 200, step: 1, value: 36, stop: true }),
  D({ key: "p_main_x1", field: "target", target_type: "ratio", target_index: 1, phase: 2, phase_key: "Main", phase_name: "Main", unit: null, min: 0.5, max: 10, step: 0.1, value: 2.5, stop: true }),
];

function setup({ details = DETAILS(), recipe = { id: "r1", name: "R" }, modified = [], lang = "en", profile = PROFILE, autoStopTarget = true, setParam } = {}) {
  const ws = [];
  const h = {
    language: lang,
    entities: {
      [SELECT]: { entity_id: SELECT, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "d1" },
      [RECIPE]: { entity_id: RECIPE, platform: "coffee_assistant", translation_key: "recipe", device_id: "d1" },
    },
    states: {
      [SELECT]: { entity_id: SELECT, state: "own", attributes: { options: ["own"], auto_stop_target: autoStopTarget, profile_revision: "" } },
      [RECIPE]: { entity_id: RECIPE, state: "R", attributes: { recipe_id: "r1", modified_fields: modified } },
      [FLOOR_ENTITY]: { entity_id: FLOOR_ENTITY, state: "30", attributes: {} },
    },
    callService: () => {},
    ws,
    details,
    recipe,
  };
  h.callWS = async (msg) => {
    ws.push(msg);
    if (msg.type === "coffee_assistant/recipe/set_param") {
      if (setParam) return setParam(msg, h);
      return { entry_id: "e1", key: msg.key, value: msg.value, modified_fields: [msg.key] };
    }
    if (h.slowMs) await sleep(h.slowMs);
    return {
      entry_id: "e1", profile, pump_min: 30, pump_min_entity: FLOOR_ENTITY, ratio_entity: null,
      auto_stop_target: autoStopTarget, stop_param_keys: h.details.filter((d) => d.stop).map((d) => d.key),
      param_details: h.details, recipe: h.recipe,
    };
  };
  return h;
}
async function mount(h) {
  const el = new Feature();
  el._width = 320;
  el.setConfig(Feature.getStubConfig());
  el.hass = h;
  el.context = { entity_id: SELECT };
  await flush();
  return el;
}
const rows = (el) => [...el.shadowRoot.innerHTML.matchAll(/<div class="(row[^"]*)" data-role="param-row" data-key="([^"]+)"[^>]*>([\s\S]*?)<\/div>(?=\s*(?:<div class="row|<\/div>))/g)]
  .map((m) => ({ cls: m[1], key: m[2], text: m[3].replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim(), html: m[3] }));
const rowOf = (el, key) => rows(el).find((r) => r.key === key);
const setCalls = (h) => h.ws.filter((m) => m.type === "coffee_assistant/recipe/set_param");

// 1. A row per adjustable value, every field kind, in the order given; the
//    stop exits' rows are the "Target" rows and replace the read-only one.
{
  const h = setup();
  const el = await mount(h);
  const r = rows(el);
  assert.deepEqual(r.map((x) => x.key), ["p_fill_power", "p_flow_flow", "p_main_dur", "p_main_x0", "p_main_x1"]);
  assert.equal(r[0].text, "Fill · Pump power 60 %");
  assert.equal(r[1].text, "Flow · Flow 2 g/s");
  assert.equal(r[2].text, "Main · Duration 40 s");
  assert.equal(r[3].text, "Target 36 g");
  assert.equal(r[4].text, "Target 1 : 2.5");
  assert.doesNotMatch(el.shadowRoot.innerHTML, /data-role="stop-row"|from profile/);
  assert.equal((el.shadowRoot.innerHTML.match(/class="button minus"/g) || []).length, 5);
  // The height covers the rows (placeholder while another definition loads).
  assert.ok(el._lastHeight >= 5 * 32 + 4 * 8);
  scenarios++;
}

// 2. German: decimal comma, labels in German.
{
  const el = await mount(setup({ lang: "de" }));
  assert.equal(rowOf(el, "p_flow_flow").text.endsWith("2 g/s"), true);
  assert.equal(rowOf(el, "p_main_x1").text, "Ziel 1 : 2,5");
  assert.match(rowOf(el, "p_main_dur").text, /^Main · Dauer 40 s$/);
  assert.match(rowOf(el, "p_fill_power").html, /aria-label="Fill · Pumpenleistung verringern"/);
  scenarios++;
}

// 3. Without a chosen recipe: the same rows, readable, no buttons; the
//    stop rows keep "(from profile)".
{
  const el = await mount(setup({ recipe: null }));
  const r = rows(el);
  assert.equal(r.length, 5);
  assert.equal(r[0].text, "Fill · Pump power 60 %");
  assert.equal(r[3].text, "Target 36 g (from profile)");
  assert.doesNotMatch(el.shadowRoot.innerHTML, /class="button/);
  const h = el._hass;
  el._stepParam(1, "p_fill_power");
  await sleep(50);
  assert.equal(setCalls(h).length, 0);
  scenarios++;
}

// 4. Fields of other kinds, profiles with 0, 1 and several marked values;
//    flow-profile exit; no param_details at all = old read-only row.
{
  let el = await mount(setup({ details: [] }));
  assert.equal(rows(el).length, 0);
  assert.match(el.shadowRoot.innerHTML, /data-role="stop-row"/);
  assert.match(el.shadowRoot.innerHTML, /Target 36 g or 1 : 2\.5|36 g or 1 : 2\.5/);
  el = await mount(setup({ details: [DETAILS()[0]] }));
  assert.equal(rows(el).length, 1);
  // Stop exits not all marked: the read-only row stays, the marked one is a normal row.
  el = await mount(setup({ details: [DETAILS()[3]] }));
  assert.match(el.shadowRoot.innerHTML, /data-role="stop-row"/);
  assert.equal(rows(el)[0].text, "Main · Exit weight ≥ 36 g");
  // Without the auto-stop target: the exit rows are normal rows, not "Target".
  el = await mount(setup({ autoStopTarget: false }));
  assert.equal(rowOf(el, "p_main_x1").text, "Main · Exit ratio ≥ 1 : 2.5");
  // A flow exit.
  const f = D({ key: "k", field: "target", target_type: "flow", target_index: 0, unit: "g/s", min: 0.1, max: 10, step: 0.1, value: 1.5 });
  el = await mount(setup({ details: [f] }));
  assert.equal(rows(el)[0].text, "Fill · Exit flow 1.5 g/s");
  scenarios++;
}

// 5. Tapping: shown at once, one call after several taps (debounced), the
//    value the taps ended on, entity + key + value.
{
  const h = setup();
  const el = await mount(h);
  el._stepParam(1, "p_fill_power");
  el._stepParam(1, "p_fill_power");
  el._stepParam(1, "p_fill_power");
  assert.equal(rowOf(el, "p_fill_power").text, "Fill · Pump power 63 %");
  assert.equal(setCalls(h).length, 0);
  await sleep(60);
  assert.deepEqual(setCalls(h), [{ type: "coffee_assistant/recipe/set_param", entity_id: SELECT, key: "p_fill_power", value: 63 }]);
  assert.equal(rowOf(el, "p_fill_power").text, "Fill · Pump power 63 %");
  // Step of the field: 0.1, 0.5; ratio.
  el._stepParam(-1, "p_flow_flow");
  el._stepParam(1, "p_main_dur");
  el._stepParam(-1, "p_main_x1");
  assert.match(rowOf(el, "p_flow_flow").text, /1\.9 g\/s$/);
  assert.match(rowOf(el, "p_main_dur").text, /40\.5 s$/);
  assert.equal(rowOf(el, "p_main_x1").text, "Target 1 : 2.4");
  await sleep(60);
  assert.deepEqual(setCalls(h).slice(1).map((c) => [c.key, c.value]), [["p_flow_flow", 1.9], ["p_main_dur", 40.5], ["p_main_x1", 2.4]]);
  // The buttons of the DOM pass the key (data-target).
  assert.match(rowOf(el, "p_fill_power").html, /data-step="1" data-target="param:p_fill_power"/);
  scenarios++;
}

// 6. Limits lock the buttons and the step does not go past them.
{
  const d = DETAILS();
  d[0].value = 100;
  d[1].value = 0.1;
  const h = setup({ details: d });
  const el = await mount(h);
  assert.match(rowOf(el, "p_fill_power").html, /class="button plus"[^>]*disabled/);
  assert.doesNotMatch(rowOf(el, "p_fill_power").html, /class="button minus"[^>]*disabled/);
  assert.match(rowOf(el, "p_flow_flow").html, /class="button minus"[^>]*disabled/);
  el._stepParam(1, "p_fill_power");
  el._stepParam(-1, "p_flow_flow");
  await sleep(50);
  assert.equal(setCalls(h).length, 0);
  // Down to the limit in one tap: the clamped value.
  const d2 = DETAILS();
  d2[2].min = 39.8;
  const el2 = await mount(setup({ details: d2 }));
  el2._stepParam(-1, "p_main_dur");
  assert.match(rowOf(el2, "p_main_dur").text, /39\.8 s$/);
  assert.match(rowOf(el2, "p_main_dur").html, /class="button minus"[^>]*disabled/);
  scenarios++;
}

// 7. "modified": by the recipe select's modified_fields (live), else by the
//    entry's own flag; never without a recipe.
{
  let el = await mount(setup({ modified: ["p_flow_flow"] }));
  assert.match(rowOf(el, "p_flow_flow").cls, /modified/);
  assert.match(el.shadowRoot.innerHTML, /data-modified="true"/);
  assert.doesNotMatch(rowOf(el, "p_fill_power").cls, /modified/);
  const h = setup();
  el = await mount(h);
  assert.doesNotMatch(rowOf(el, "p_flow_flow").cls, /modified/);
  h.states[RECIPE] = { ...h.states[RECIPE], attributes: { recipe_id: "r1", modified_fields: ["p_main_x1"] } };
  el.hass = { ...h };
  await flush();
  assert.match(rowOf(el, "p_main_x1").cls, /modified/);
  el = await mount(setup({ recipe: null, modified: ["p_flow_flow"] }));
  assert.doesNotMatch(el.shadowRoot.innerHTML, /data-modified/);
  scenarios++;
}

// 8. A refused value: back to the server's value, no dialog.
{
  const h = setup({ setParam: async () => { throw { code: "recipe_param_range" }; } });
  const el = await mount(h);
  el._stepParam(1, "p_fill_power");
  assert.equal(rowOf(el, "p_fill_power").text, "Fill · Pump power 61 %");
  await sleep(60);
  assert.equal(rowOf(el, "p_fill_power").text, "Fill · Pump power 60 %");
  assert.equal(setCalls(h).length, 1);
  scenarios++;
}

// 9. The server answers with another (rounded) value: that one is shown.
{
  const h = setup({ setParam: async (m) => ({ entry_id: "e1", key: m.key, value: 62.5, modified_fields: [m.key] }) });
  const el = await mount(h);
  el._stepParam(1, "p_fill_power");
  await sleep(60);
  assert.equal(rowOf(el, "p_fill_power").text, "Fill · Pump power 62.5 %");
  scenarios++;
}

// 10. A value from outside wins: a definition fetched after another change
//     (recipe chosen, profile saved) replaces the shown value, also over a
//     tap that was not sent yet; our own echo does not.
{
  const h = setup();
  const el = await mount(h);
  el._stepParam(1, "p_fill_power"); // 61, waiting
  // Outside: another recipe chosen, its value 75.
  h.details = DETAILS();
  h.details[0].value = 75;
  h.states[RECIPE] = { ...h.states[RECIPE], state: "R2", attributes: { recipe_id: "r2", modified_fields: [] } };
  el.hass = { ...h };
  await flush();
  assert.equal(rowOf(el, "p_fill_power").text, "Fill · Pump power 75 %");
  await sleep(60);
  assert.equal(setCalls(h).length, 0, "the dropped tap is not sent");
  // Our own echo (a refetch carrying the value we sent) keeps a newer tap.
  const h2 = setup();
  const el2 = await mount(h2);
  el2._stepParam(1, "p_fill_power");
  await sleep(40); // sent: 61
  el2._stepParam(1, "p_fill_power"); // 62 waiting
  h2.details = DETAILS();
  h2.details[0].value = 61;
  h2.states[RECIPE] = { ...h2.states[RECIPE], attributes: { recipe_id: "r1", modified_fields: ["p_fill_power"] } };
  el2.hass = { ...h2 };
  await flush();
  assert.equal(rowOf(el2, "p_fill_power").text, "Fill · Pump power 62 %");
  await sleep(60);
  assert.equal(setCalls(h2).at(-1).value, 62);
  scenarios++;
}

// 11. The recipe's state is part of the fetch key: a refetch after the
//     recipe's modified fields change (the row's server value follows).
{
  const h = setup();
  const el = await mount(h);
  const n = h.ws.filter((m) => m.type === "coffee_assistant/profile").length;
  h.states[RECIPE] = { ...h.states[RECIPE], attributes: { recipe_id: "r1", modified_fields: ["p_flow_flow"] } };
  el.hass = { ...h };
  await flush();
  assert.equal(h.ws.filter((m) => m.type === "coffee_assistant/profile").length, n + 1);
  scenarios++;
}

// 13. A definition that changed only ANOTHER value does not drop a tap
//     still waiting (two taps in a row; the first one's echo arrives while
//     the second waits): both are sent, neither jumps back.
{
  const h = setup();
  const el = await mount(h);
  el._stepParam(1, "p_fill_power"); // 61
  await sleep(40); // sent
  el._stepParam(-1, "p_flow_flow"); // 1.9, waiting
  h.details = DETAILS();
  h.details[0].value = 61; // the first value's echo; the flow row still old
  h.states[RECIPE] = { ...h.states[RECIPE], attributes: { recipe_id: "r1", modified_fields: ["p_fill_power"] } };
  el.hass = { ...h };
  await flush();
  assert.match(rowOf(el, "p_flow_flow").text, /1\.9 g\/s$/, "the waiting tap stays shown");
  await sleep(60);
  assert.deepEqual(setCalls(h).map((c) => [c.key, c.value]), [["p_fill_power", 61], ["p_flow_flow", 1.9]]);
  assert.match(rowOf(el, "p_flow_flow").text, /1\.9 g\/s$/);
  assert.match(rowOf(el, "p_fill_power").text, /61 %$/);
  scenarios++;
}

// 14. Another recipe (or profile) chosen during the pause: the waiting tap
//     is dropped before the new definition is there, never sent to the new one.
{
  const h = setup();
  const el = await mount(h);
  el._stepParam(1, "p_fill_power");
  h.slowMs = 80; // the new definition is slower than the pause
  h.states[RECIPE] = { ...h.states[RECIPE], state: "R2", attributes: { recipe_id: "r2", modified_fields: [] } };
  el.hass = { ...h };
  await sleep(120);
  assert.equal(setCalls(h).length, 0, "no set_param to the new recipe");
  // A profile change too.
  const h2 = setup();
  const el2 = await mount(h2);
  el2._stepParam(1, "p_fill_power");
  h2.slowMs = 80;
  h2.states[SELECT] = { ...h2.states[SELECT], state: "other", attributes: { options: ["own", "other"], profile_revision: "" } };
  el2.hass = { ...h2 };
  await sleep(120);
  assert.equal(setCalls(h2).length, 0);
  // Our own echo (modified fields only) is no switch.
  const h3 = setup();
  const el3 = await mount(h3);
  el3._stepParam(1, "p_fill_power");
  h3.states[RECIPE] = { ...h3.states[RECIPE], attributes: { recipe_id: "r1", modified_fields: ["p_fill_power"] } };
  el3.hass = { ...h3 };
  await sleep(60);
  assert.equal(setCalls(h3).length, 1);
  scenarios++;
}

// 15. The tile leaves the page while a tap waits: it is sent at once.
{
  const h = setup();
  const el = await mount(h);
  el._stepParam(1, "p_fill_power");
  el._stepParam(-1, "p_flow_flow");
  assert.equal(setCalls(h).length, 0);
  el.disconnectedCallback();
  assert.deepEqual(setCalls(h).map((c) => [c.key, c.value]), [["p_fill_power", 61], ["p_flow_flow", 1.9]]);
  await sleep(60);
  assert.equal(setCalls(h).length, 2, "the cleared timers do not send again");
  scenarios++;
}

// 16. F10/F2/F8: exits that do not stop the shot show their operator; the
//     field name is its own element (the phase name is what gets cut), the
//     title has both; a ratio shows no needless decimals.
{
  const profile = JSON.parse(JSON.stringify(PROFILE));
  profile.phases[0].targets = [{ type: "flow", operator: "gte", value: 1.5 }, { type: "flow", operator: "lte", value: 0.5 }];
  const e = (n, op) => D({ key: `e${n}`, field: "target", target_type: "flow", target_index: n, unit: "g/s", min: 0.1, max: 10, step: 0.1, value: op, phase_name: "Gentle long preinfusion ramp" });
  const r = DETAILS()[4];
  r.value = 3;
  const el = await mount(setup({ profile, details: [e(0, 1.5), e(1, 0.5), r] }));
  assert.equal(rowOf(el, "e0").text, "Gentle long preinfusion ramp · Exit flow ≥ 1.5 g/s");
  assert.equal(rowOf(el, "e1").text, "Gentle long preinfusion ramp · Exit flow ≤ 0.5 g/s");
  assert.match(rowOf(el, "e0").html, /<span class="phase-name">Gentle long preinfusion ramp<\/span><span class="phase-sep"> · <\/span><span class="field-name">Exit flow ≥<\/span>/);
  assert.match(rowOf(el, "e0").html, /title="Gentle long preinfusion ramp · Exit flow ≥"/);
  assert.equal(rowOf(el, "p_main_x1").text, "Main · Exit ratio ≥ 1 : 3");
  assert.match(Feature.styles, /\.field-name \{ flex: none;/);
  scenarios++;
}

// 17. R2-2: another recipe chosen, its definition still on its way: the old
//     one's - / + are disabled and a tap does nothing (it would be computed
//     from the old value and go to the new recipe); with the new definition
//     they work again.
{
  const h = setup();
  const el = await mount(h);
  assert.doesNotMatch(rowOf(el, "p_fill_power").html, /disabled/);
  h.slowMs = 80;
  h.recipe = { id: "r2", name: "R2" };
  h.states[RECIPE] = { ...h.states[RECIPE], state: "R2", attributes: { recipe_id: "r2", modified_fields: [] } };
  el.hass = { ...h };
  await flush();
  assert.equal((rowOf(el, "p_fill_power").html.match(/ disabled/g) || []).length, 2, "- and + locked");
  el._stepParam(1, "p_fill_power");
  await sleep(40);
  assert.equal(setCalls(h).length, 0);
  assert.equal(rowOf(el, "p_fill_power").text, "Fill · Pump power 60 %");
  await sleep(120);
  assert.doesNotMatch(rowOf(el, "p_fill_power").html, /disabled/);
  el._stepParam(1, "p_fill_power");
  await sleep(60);
  assert.deepEqual(setCalls(h).map((c) => [c.key, c.value]), [["p_fill_power", 61]]);
  scenarios++;
}

// 18. R2-4: the recipe select goes unavailable / unknown for a moment (a
//     reload) and comes back as it was: that is not a switch, the waiting
//     tap stays, nothing is sent meanwhile, then it is sent. A change
//     between known recipes still drops it.
{
  for (const gone of ["unavailable", "unknown"]) {
    const h = setup();
    const el = await mount(h);
    el._stepParam(1, "p_fill_power");
    h.states[RECIPE] = { entity_id: RECIPE, state: gone, attributes: {} };
    el.hass = { ...h };
    await sleep(80);
    assert.equal(setCalls(h).length, 0, `nothing is sent while ${gone}`);
    h.states[RECIPE] = { entity_id: RECIPE, state: "R", attributes: { recipe_id: "r1", modified_fields: [] } };
    el.hass = { ...h };
    await sleep(80);
    assert.deepEqual(setCalls(h).map((c) => [c.key, c.value]), [["p_fill_power", 61]]);
  }
  scenarios++;
}

// 12. Theme tokens only in the rows' styles.
{
  const css = Feature.styles;
  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b|rgba?\(|input-fill|mdc-text-field-fill/);
  scenarios++;
}

// 25. Holding a recipe value's − / + (1.1.3b5, D420-D424): each step shows
//     at once, the one debounced set_param goes after the lift with the
//     last value; a tap is still one step; a limit ends the hold.
{
  const win = fakeWindow();
  const clock = fakeClock();
  const press = (el, key, dir = "1") => {
    const btn = { dataset: { step: dir, target: `param:${key}` }, disabled: false, isConnected: true };
    // R2-1: every redraw removes the focused, pressed button: the browser
    // fires a blur on it that a window capture listener sees.
    if (!el._blurHooked) {
      const r = el._render;
      el._blurHooked = true;
      el._render = function (...a) { win.fire("blur", { target: btn }); return r.apply(this, a); };
    }
    el.shadowRoot.fire("pointerdown", { target: { closest: (sel) => (sel === "[data-step]" ? btn : null) }, button: 0, isPrimary: true, clientX: 1, clientY: 1 });
    return {
      lift: () => win.fire("pointerup"),
      click: () => el.shadowRoot.fire("click", { target: { closest: () => btn }, detail: 1, stopPropagation() {} }),
    };
  };
  Feature.PARAM_DEBOUNCE_MS = 400;
  {
    const h = setup();
    const el = await mount(h);
    clock.install();
    const p = press(el, "p_fill_power");
    clock.advance(1200); // 9 steps
    assert.equal(rowOf(el, "p_fill_power").text, "Fill · Pump power 69 %");
    assert.equal(setCalls(h).length, 0, "nothing sent while held");
    p.lift();
    p.click();
    clock.advance(399);
    assert.equal(setCalls(h).length, 0);
    clock.advance(2);
    assert.deepEqual(setCalls(h).map((m) => m.value), [69]);
    clock.advance(5000);
    assert.equal(setCalls(h).length, 1);
    // A tap: one step, one call.
    const t = press(el, "p_fill_power", "-1");
    clock.advance(80);
    t.lift();
    t.click();
    clock.advance(1000);
    assert.deepEqual(setCalls(h).map((m) => m.value), [69, 68]);
    clock.restore();
  }
  // The limit (max 100): a long hold stops there, one call with 100.
  {
    const h = setup();
    const el = await mount(h);
    clock.install();
    const p = press(el, "p_fill_power");
    clock.advance(60000);
    assert.equal(clock.pending(), 0, "no timer left: the hold ended at the limit, the send went");
    assert.equal(rowOf(el, "p_fill_power").text, "Fill · Pump power 100 %");
    assert.deepEqual(setCalls(h).map((m) => m.value), [100]);
    p.lift();
    clock.restore();
  }
  // Leaving the page while held: the shown value is sent at once.
  {
    const h = setup();
    const el = await mount(h);
    clock.install();
    press(el, "p_fill_power");
    clock.advance(700);
    el.disconnectedCallback();
    assert.deepEqual(setCalls(h).map((m) => m.value), [64]);
    clock.advance(5000);
    assert.equal(setCalls(h).length, 1);
    assert.equal(win.list.length, 0);
    clock.restore();
  }
  Feature.PARAM_DEBOUNCE_MS = 20;
  scenarios++;
}

console.log(`card profile params: ${scenarios} scenarios OK`);
