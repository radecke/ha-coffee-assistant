// Node-only test of the pour-over recipe in the recipe tile (1.1.0, decision
// 0061): the recipe select (pour-over recipes marked, built-ins first, Home
// Assistant's own hass object untouched when there is nothing to change),
// the step list instead of the pump profile preview (both built-ins, an own
// recipe with and without a pace band), the − value + rows for ratio and
// temperature (limits, step, one call when the taps pause, a value from
// outside wins, "modified", a recipe switch inside the window, a stale list,
// unavailable is no switch), German, espresso recipes unchanged.
// Run: node tests/card_pourover_test.mjs (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";

class FakeNode {
  constructor(tag) {
    this.localName = tag;
    this.style = {};
    this.innerHTML = "";
    this.className = "";
  }
  addEventListener() {}
  querySelector() {
    return null;
  }
}
class FakeHTMLElement {
  constructor() {
    this.style = {};
  }
  attachShadow() {
    const children = [];
    this.shadowRoot = { children, appendChild: (c) => children.push(c), addEventListener: () => {} };
    return this.shadowRoot;
  }
  dispatchEvent() {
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
globalThis.document = { createElement: (n) => (registry.has(n) ? new (registry.get(n))() : new FakeNode(n)) };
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

const here = path.dirname(fileURLToPath(import.meta.url));
await import(path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js"));
const Select = customElements.get("coffee-assistant-recipe-select");
const Preview = customElements.get("coffee-assistant-profile-preview");
Preview.PARAM_DEBOUNCE_MS = 20;
const { orderRecipeOptions, recipeMenu, suggestCopyName } = customElements.get("coffee-assistant-brew-card").math;
let scenarios = 0;
const flush = () => new Promise((r) => setTimeout(r, 0));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const PROFILE = "select.scale_pump_profile";
const RECIPE = "select.scale_recipe";
const SET = "coffee_assistant/recipe/set_param";

const ONE = {
  id: "builtin_one_and_done", name: "One and Done", method: "pourover", builtin: true,
  pourover: {
    dose: 15, ratio: 15, temperature: 93, time_min: 120, time_max: 150,
    pours: [{ start: 0, target: 45, flow_min: 5, flow_max: 10 }, { start: 30, target: 90, flow_min: 5, flow_max: 10 }, { start: 60, flow_min: 9, flow_max: 10 }],
  },
};
const TWO = {
  id: "builtin_two_and_done", name: "Two and Done", method: "pourover", builtin: true,
  pourover: {
    dose: 30, ratio: 15, temperature: 87, time_min: 120, time_max: 130,
    pours: [{ start: 0, target: 90, flow_min: 4, flow_max: 6 }, { start: 20, target: 155 }, { start: 40, target: 205 }, { start: 60 }],
  },
};
const OWN = {
  id: "R9", name: "Mein V60", method: "pourover", builtin: false,
  pourover: { dose: 18, ratio: 16, temperature: 94, time_min: 150, time_max: 180, pours: [{ start: 0, target: 50 }, { start: 40 }] },
};
const OWN_BAND = {
  id: "R8", name: "Mit Band", method: "pourover", builtin: false,
  pourover: { dose: 20, ratio: 16, temperature: 92, time_min: 150, time_max: 180, pours: [{ start: 0, target: 60, flow_min: 4 }, { start: 30, target: 120, flow_max: 8 }, { start: 70 }] },
};
const ESP = { id: "R1", name: "Morgen", method: "espresso", builtin: false, ratio: 2.5 };
const RECIPES = [ESP, OWN, OWN_BAND, ONE, TWO];
const LIMITS = { ratio: { min: 10, max: 20, step: 0.5 }, temperature: { min: 70, max: 100, step: 1 } };

const PROF = {
  label: "std", name: "Standard", builtin: true, throttle: null,
  phases: [{ name: "Main", key: "main", duration: 30, power: 100, pause: false, flow: null, transition: "instant", transition_duration: 0, targets: [] }],
};

// A recipe select that answers ``recipes`` from ``h.list``.
function setup({ chosen = ONE, modified = [], recipes = RECIPES, running = null, lang = "en", state } = {}) {
  const ws = [];
  const options = ["none", ...recipes.filter((r) => !r.builtin).map((r) => r.name), ...recipes.filter((r) => r.builtin).map((r) => r.name)];
  const h = {
    language: lang,
    entities: {
      [PROFILE]: { entity_id: PROFILE, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "d1" },
      [RECIPE]: { entity_id: RECIPE, platform: "coffee_assistant", translation_key: "recipe", device_id: "d1" },
    },
    states: {
      [PROFILE]: { entity_id: PROFILE, state: "std", attributes: { options: ["std"], profile_revision: "" } },
      [RECIPE]: {
        entity_id: RECIPE, state: state ?? (chosen ? chosen.name : "none"),
        attributes: { options, modified: modified.length > 0, modified_fields: modified, recipe_id: chosen ? chosen.id : null },
      },
    },
    formatEntityState: (st, v) => `fmt:${v ?? st.state}`,
    callService: () => Promise.resolve(),
    ws,
    list: {
      entry_id: "e1", recipes, active: chosen ? chosen.id : null, pourover_running: running,
      pourover_limits: LIMITS, modified_fields: modified,
    },
    setResult: null,
  };
  h.callWS = async (msg) => {
    ws.push(msg);
    if (msg.type === SET) return h.setResult ? h.setResult(msg, h) : { entry_id: "e1", key: msg.key, value: msg.value };
    if (msg.type === "coffee_assistant/recipes") return JSON.parse(JSON.stringify(h.list));
    return { entry_id: "e1", profile: PROF, pump_min: 30, pump_min_entity: null, ratio_entity: null, param_details: [], recipe: null };
  };
  return h;
}
// The recipe the select shows now (the list answer follows).
function choose(h, recipe, { modified = [], running = null } = {}) {
  const st = h.states[RECIPE];
  h.states[RECIPE] = {
    ...st, state: recipe ? recipe.name : "none",
    attributes: { ...st.attributes, modified: modified.length > 0, modified_fields: modified, recipe_id: recipe ? recipe.id : null },
  };
  h.list = { ...h.list, active: recipe ? recipe.id : null, pourover_running: running, modified_fields: modified };
}
async function mount(h, Ctor = Preview) {
  const el = new Ctor();
  el._width = 320;
  el.setConfig(Ctor.getStubConfig());
  el.hass = h;
  el.context = { entity_id: PROFILE };
  await flush();
  await flush();
  return el;
}
const html = (el) => el.shadowRoot.innerHTML;
const stepRows = (el) => [...html(el).matchAll(/<div class="pour-step[^"]*" data-role="pour-step"[^>]*>([\s\S]*?)<\/div>/g)]
  .map((m) => m[1].replace(/<span class="ps-total">/, "").replace(/<\/span><span class="ps-water">|<\/span><span class="ps-pace">/g, "|").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim());
const rowOf = (el, key) => {
  const m = html(el).match(new RegExp(`<div class="(row[^"]*)" data-role="param-row" data-key="pour:${key}"([^>]*)>([\\s\\S]*?)</div>\\s*(?=<div class="row|</div>)`));
  return m && { cls: m[1], attrs: m[2], text: m[3].replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim(), html: m[3] };
};
const btn = (row, dir) => row.html.match(new RegExp(`<button class="button ${dir}"[^>]*>`))[0];
const disabled = (row, dir) => /disabled/.test(btn(row, dir));
const tap = (el, key, dir) => el._stepPour(dir, key);
const sets = (h) => h.ws.filter((m) => m.type === SET);
const summary = (el) => html(el).match(/data-role="pour-summary">([^<]*)</)[1];

// 1. D59: the select feature gets Home Assistant's own hass (since frontend
//    20260930 it reads state and labels from contexts, so a derived hass
//    would be ignored); the pour-over mark is a symbol in the tile's bar,
//    only for a pour-over recipe (title and label), the order is the
//    integration's.
{
  const h = setup({ chosen: ONE });
  const el = await mount(h, Select);
  const inner = el.shadowRoot.children[0];
  assert.equal(inner.hass, h, "HA's own hass, nothing derived");
  assert.equal(el._innerHass, undefined);
  assert.equal(orderRecipeOptions, undefined, "no card-side ordering any more");
  assert.deepEqual(inner.hass.states[RECIPE].attributes.options, h.states[RECIPE].attributes.options);
  const bar = () => el._barHtml;
  assert.match(bar(), /data-role="pour-mark" role="img" title="Pour-over recipe" aria-label="Pour-over recipe"/);
  const hm = setup({ chosen: ONE, modified: ["ratio"] });
  const em = await mount(hm, Select);
  assert.match(em._barHtml, /<span class="badge shifted" data-role="modified"/, "the modified badge makes room for the mark");
  // An espresso recipe, none: no mark.
  choose(h, ESP);
  el.hass = { ...h };
  await flush(); await flush();
  assert.doesNotMatch(bar(), /pour-mark/);
  choose(h, null);
  el.hass = { ...h };
  await flush(); await flush();
  assert.doesNotMatch(bar(), /pour-mark/);
  // An own pour-over recipe, German.
  const hd = setup({ chosen: OWN, lang: "de" });
  const ed = await mount(hd, Select);
  assert.match(ed._barHtml, /data-role="pour-mark"[^>]*title="Pourover-Rezept" aria-label="Pourover-Rezept"/);
  assert.match(ed._barHtml, /fill|<svg/);
  // Theme token only (no colour literal in the mark's style).
  assert.match(Select.styles, /\.mark \{[^}]*color: var\(--primary-color\)/);
  scenarios++;
}

// 1b. F7: a built-in recipe offers only "save as new" (and discard when
//     modified); save / rename / delete are disabled with the reason.
{
  const h = setup({ chosen: ONE });
  const el = await mount(h, Select);
  const b = el._barHtml;
  assert.match(b, /data-action="save" title="A built-in recipe cannot be changed\. Save it as a new recipe instead\." disabled/);
  assert.match(b, /data-action="rename" title="A built-in recipe cannot be changed[^"]*" disabled/);
  assert.match(b, /data-action="delete" title="A built-in recipe cannot be changed[^"]*" disabled/);
  assert.doesNotMatch(b, /data-action="save_new"[^>]*disabled/);
  const m = recipeMenu(h.states[RECIPE], ONE);
  assert.deepEqual(m.items, { save: false, save_new: true, discard: false, rename: false, delete: false });
  assert.equal(m.builtin, true);
  assert.equal(m.pour, true);
  // An own recipe keeps all its entries; no recipe known (list not loaded): as before.
  const own = recipeMenu(setup({ chosen: OWN }).states[RECIPE], OWN);
  assert.deepEqual(own.items, { save: true, save_new: true, discard: false, rename: true, delete: true });
  assert.equal(recipeMenu(h.states[RECIPE]).items.save, true);
  // The disabled entries do nothing.
  await el._action("delete");
  assert.equal(el._dialog, null);
  // German reason.
  const ed = await mount(setup({ chosen: TWO, lang: "de" }), Select);
  assert.match(ed._barHtml, /data-action="rename" title="Ein eingebautes Rezept lässt sich nicht ändern\. Speichere es stattdessen als neues Rezept\." disabled/);
  scenarios++;
}

// 1c. F6: "save as new" with a pour-over recipe shows its own values (bean,
//     grind setting, ratio and temperature as they run, reference dose, number
//     of pours - no pump profile, no Brew Ratio) and suggests "<name> (copy)".
{
  const h = setup({ chosen: ONE, modified: ["ratio"], running: { ratio: 14.5, temperature: 93 } });
  h.list.current = { bean: "b1", bean_name: "Ethiopia", profile: "std", profile_name: "Standard", ratio: 2, params: {}, grind: 4.5, dose: null };
  h.list.grind_config = { min: 1, max: 10, step: 0.5 };
  const el = await mount(h, Select);
  await el._action("save_new");
  await flush();
  const d = el._dialog;
  assert.equal(d.kind, "save_new");
  assert.equal(d.loading, false);
  assert.equal(d.name, "One and Done (copy)");
  const dlg = el._dlg.innerHTML;
  const rows = [...dlg.matchAll(/<span class="k">([^<]*)<\/span><span class="v">([^<]*)<\/span>/g)].map((m) => `${m[1]}=${m[2]}`);
  assert.deepEqual(rows, ["Bean=Ethiopia", "Grind setting=4.5", "Ratio=1 : 14.5", "Temperature=93 °C", "Reference dose=15 g", "Pours=3"]);
  assert.doesNotMatch(dlg, /Pump profile|Brew Ratio|Standard/);
  assert.match(dlg, /value="One and Done \(copy\)"/);
  assert.equal(h.ws.filter((m) => m.type === "coffee_assistant/profile").length, 0, "no profile definition fetched");
  // A taken copy name is numbered; German.
  const COPY = { ...OWN, id: "R5", name: "Mein V60 (Kopie)" };
  const hd = setup({ chosen: OWN, lang: "de", recipes: [OWN, COPY] });
  hd.list.current = { bean: null, bean_name: null, profile: "std", ratio: 2, params: {}, grind: null };
  const ed = await mount(hd, Select);
  await ed._action("save_new");
  await flush();
  assert.equal(ed._dialog.name, "Mein V60 (Kopie 2)");
  const dd = ed._dlg.innerHTML;
  assert.match(dd, /Referenzdosis/);
  assert.match(dd, /Aufgüsse/);
  assert.match(dd, /Mahlgrad<\/span><span class="v">Nicht gesetzt/);
  // An espresso recipe still shows the pump values.
  const he = setup({ chosen: ESP });
  he.list.current = { bean: "b1", bean_name: "Ethiopia", profile: "std", profile_name: "Standard", ratio: 2, params: {}, grind: null, dose: null };
  const ee = await mount(he, Select);
  await ee._action("save_new");
  await flush();
  assert.match(ee._dlg.innerHTML, /Pump profile|Profile|Standard/);
  assert.equal(ee._dialog.name, "Ethiopia Standard");
  // The helper alone.
  assert.equal(suggestCopyName("A", ["a (copy)"], "copy"), "A (copy 2)");
  assert.equal(Array.from(suggestCopyName("x".repeat(70), [], "copy")).length <= 60, true);
  scenarios++;
}

// 2. The step list of both built-in recipes; the profile preview is gone.
{
  const h = setup({ chosen: ONE });
  const el = await mount(h);
  assert.deepEqual(stepRows(el), ["0:00|45 g|5–10 g/s", "0:30|90 g|5–10 g/s", "1:00|End = dose × ratio (225 g)|9–10 g/s"]);
  assert.equal(summary(el), "Dose 15 g · target time 2:00–2:30");
  assert.doesNotMatch(html(el), /class="graph"|data-role="param-row" data-key="p_/);
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 15");
  assert.equal(rowOf(el, "temperature").text, "Temperature 93 °C");
  const h2 = setup({ chosen: TWO });
  const e2 = await mount(h2);
  assert.deepEqual(stepRows(e2), ["0:00|90 g|4–6 g/s", "0:20|155 g|–", "0:40|205 g|–", "1:00|End = dose × ratio (450 g)|–"]);
  assert.equal(summary(e2), "Dose 30 g · target time 2:00–2:10");
  assert.equal(rowOf(e2, "temperature").text, "Temperature 87 °C");
  scenarios++;
}

// 3. An own recipe: with a band (both ends, one end), without (a dash);
//    a single pour is only the end line; the running ratio sets the end weight.
{
  const el = await mount(setup({ chosen: OWN }));
  assert.deepEqual(stepRows(el), ["0:00|50 g|–", "0:40|End = dose × ratio (288 g)|–"]);
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 16");
  const e2 = await mount(setup({ chosen: OWN_BAND }));
  assert.deepEqual(stepRows(e2), ["0:00|60 g|≥ 4 g/s", "0:30|120 g|≤ 8 g/s", "1:10|End = dose × ratio (320 g)|–"]);
  const single = { ...OWN, id: "R7", name: "Eins", pourover: { ...OWN.pourover, pours: [{ start: 0 }] } };
  const e3 = await mount(setup({ chosen: single, recipes: [single] }));
  assert.deepEqual(stepRows(e3), ["0:00|End = dose × ratio (288 g)|–"]);
  // The value that runs (set by hand) counts: 1 : 14.5 -> 15 x 14.5.
  const e4 = await mount(setup({ chosen: ONE, modified: ["ratio"], running: { ratio: 14.5, temperature: 93 } }));
  assert.equal(rowOf(e4, "ratio").text, "Ratio 1 : 14.5");
  assert.match(stepRows(e4)[2], /\(217\.5 g\)/);
  scenarios++;
}

// 4. − / + ratio: step 0.5, one call after the taps, the value they ended on.
{
  const h = setup({ chosen: ONE });
  const el = await mount(h);
  tap(el, "ratio", 1);
  tap(el, "ratio", 1);
  tap(el, "ratio", -1);
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 15.5", "shown at once");
  assert.equal(sets(h).length, 0, "not sent while tapping");
  await sleep(60);
  assert.deepEqual(sets(h).map((m) => [m.key, m.value, m.entity_id]), [["ratio", 15.5, PROFILE]]);
  assert.match(stepRows(el)[2], /\(232\.5 g\)/, "the end weight follows the ratio");
  scenarios++;
}

// 5. − / + temperature: step 1, key temperature; both rows independent.
{
  const h = setup({ chosen: ONE });
  const el = await mount(h);
  tap(el, "temperature", -1);
  tap(el, "ratio", 1);
  await sleep(60);
  assert.deepEqual(sets(h).map((m) => [m.key, m.value]).sort(), [["ratio", 15.5], ["temperature", 92]]);
  assert.equal(rowOf(el, "temperature").text, "Temperature 92 °C");
  scenarios++;
}

// 6. Limits: the buttons lock at the ends and nothing goes beyond.
{
  const lo = setup({ chosen: { ...ONE, pourover: { ...ONE.pourover, ratio: 10, temperature: 70 } } });
  lo.list.recipes = [{ ...ONE, pourover: { ...ONE.pourover, ratio: 10, temperature: 70 } }];
  const el = await mount(lo);
  assert.ok(disabled(rowOf(el, "ratio"), "minus") && !disabled(rowOf(el, "ratio"), "plus"));
  assert.ok(disabled(rowOf(el, "temperature"), "minus") && !disabled(rowOf(el, "temperature"), "plus"));
  tap(el, "ratio", -1);
  tap(el, "temperature", -1);
  await sleep(60);
  assert.equal(sets(lo).length, 0);
  const hi = setup({ chosen: ONE });
  hi.list.recipes = [{ ...ONE, pourover: { ...ONE.pourover, ratio: 19.5, temperature: 100 } }];
  const e2 = await mount(hi);
  assert.ok(disabled(rowOf(e2, "temperature"), "plus") && !disabled(rowOf(e2, "temperature"), "minus"));
  tap(e2, "ratio", 1);
  tap(e2, "ratio", 1);
  tap(e2, "ratio", 1);
  assert.equal(rowOf(e2, "ratio").text, "Ratio 1 : 20");
  assert.ok(disabled(rowOf(e2, "ratio"), "plus"));
  await sleep(60);
  assert.deepEqual(sets(hi).map((m) => m.value), [20]);
  scenarios++;
}

// 7. "modified": from the recipe select's modified_fields, per row.
{
  const el = await mount(setup({ chosen: ONE, modified: ["temperature"] }));
  assert.match(rowOf(el, "temperature").cls, /modified/);
  assert.match(rowOf(el, "temperature").attrs, /data-modified="true"/);
  assert.doesNotMatch(rowOf(el, "ratio").cls, /modified/);
  const e2 = await mount(setup({ chosen: ONE, modified: ["bean", "ratio"] }));
  assert.match(rowOf(e2, "ratio").cls, /modified/);
  assert.doesNotMatch(rowOf(e2, "temperature").cls, /modified/);
  scenarios++;
}

// 8. A value from outside wins: after our taps (answered), a new list with
//    another value is what is shown; a tap still waiting survives a list
//    that changed only the other value, and is dropped by one that changes
//    this very value.
{
  const h = setup({ chosen: ONE });
  const el = await mount(h);
  tap(el, "ratio", 1);
  await sleep(60);
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 15.5");
  // From outside: ratio 17, the select's modified_fields change.
  choose(h, ONE, { modified: ["ratio"], running: { ratio: 17, temperature: 93 } });
  el.hass = { ...h };
  await flush();
  await flush();
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 17");
  // A tap waiting while only the temperature changed from outside.
  tap(el, "ratio", 1);
  choose(h, ONE, { modified: ["ratio", "temperature"], running: { ratio: 17, temperature: 90 } });
  el.hass = { ...h };
  await flush();
  await flush();
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 17.5", "our tap stays");
  assert.equal(rowOf(el, "temperature").text, "Temperature 90 °C");
  await sleep(60);
  assert.equal(sets(h).at(-1).value, 17.5);
  // A tap waiting while this very value changed from outside: outside wins.
  const h2 = setup({ chosen: ONE });
  const e2 = await mount(h2);
  tap(e2, "ratio", 1);
  choose(h2, ONE, { modified: ["ratio"], running: { ratio: 12, temperature: 93 } });
  e2.hass = { ...h2 };
  await flush();
  await flush();
  assert.equal(rowOf(e2, "ratio").text, "Ratio 1 : 12");
  await sleep(60);
  assert.equal(sets(h2).length, 0, "the dropped tap is never sent");
  scenarios++;
}

// 9. A refused change: back to the server's value, no dialog.
{
  const h = setup({ chosen: ONE });
  h.setResult = () => Promise.reject(new Error("recipe_param_range"));
  const el = await mount(h);
  tap(el, "temperature", 1);
  await sleep(60);
  assert.equal(sets(h).length, 1);
  assert.equal(rowOf(el, "temperature").text, "Temperature 93 °C");
  scenarios++;
}

// 10. A recipe switch inside the tap window: the taps belong to the old
//     recipe and are never sent to the new one; an espresso recipe brings
//     the pump profile preview back.
{
  const h = setup({ chosen: ONE });
  const el = await mount(h);
  tap(el, "ratio", 1);
  choose(h, TWO);
  el.hass = { ...h };
  await sleep(60);
  await flush();
  assert.equal(sets(h).length, 0);
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 15");
  assert.equal(rowOf(el, "temperature").text, "Temperature 87 °C");
  // Switch to espresso inside a window.
  tap(el, "ratio", 1);
  choose(h, ESP);
  el.hass = { ...h };
  await sleep(60);
  await flush();
  assert.equal(sets(h).length, 0);
  assert.doesNotMatch(html(el), /data-role="pour"/);
  assert.match(html(el), /class="graph"/, "the pump profile preview is back");
  // No recipe at all: no pour-over view either.
  choose(h, null);
  el.hass = { ...h };
  await flush();
  assert.doesNotMatch(html(el), /data-role="pour"/);
  scenarios++;
}

// 11. A stale list (a pour-over recipe just chosen, its list still on the
//     way): the buttons are locked, nothing is sent.
{
  const h = setup({ chosen: ONE });
  const el = await mount(h);
  h.callWS = (msg) => { h.ws.push(msg); return new Promise(() => {}); };
  choose(h, TWO);
  // The old list has no "active" TWO; TWO's own saved values are shown.
  el.hass = { ...h, list: h.list };
  await flush();
  const r = rowOf(el, "ratio");
  assert.ok(disabled(r, "minus") && disabled(r, "plus"));
  tap(el, "ratio", 1);
  await sleep(60);
  assert.equal(sets(h).length, 0);
  assert.equal(rowOf(el, "temperature").text, "Temperature 87 °C", "the new recipe's own value, not the previous running one");
  scenarios++;
}

// 12. unavailable / unknown is no switch: the view stays and nothing is sent
//     meanwhile; it is sent when the select is back.
{
  const h = setup({ chosen: ONE });
  const el = await mount(h);
  tap(el, "temperature", 1);
  const known = h.states[RECIPE];
  h.states[RECIPE] = { entity_id: RECIPE, state: "unavailable", attributes: {} };
  el.hass = { ...h };
  await sleep(60);
  assert.match(html(el), /data-role="pour"/, "the view stays");
  assert.equal(rowOf(el, "temperature").text, "Temperature 94 °C", "the tap is kept");
  assert.equal(sets(h).length, 0);
  h.states[RECIPE] = { ...known };
  el.hass = { ...h };
  await sleep(60);
  assert.deepEqual(sets(h).map((m) => [m.key, m.value]), [["temperature", 94]]);
  scenarios++;
}

// 13. German: texts and number format; an espresso recipe: no pour-over view
//     and the recipe list is only read (no set_param).
{
  const h = setup({ chosen: ONE, lang: "de", running: null });
  const el = await mount(h);
  assert.equal(summary(el), "Dosis 15 g · Zielzeit 2:00–2:30");
  assert.match(stepRows(el)[2], /Ende = Dosis × Ratio \(225 g\)/);
  assert.match(html(el), />Wasser</);
  assert.equal(rowOf(el, "temperature").text, "Temperatur 93 °C");
  assert.match(btn(rowOf(el, "ratio"), "minus"), /aria-label="Ratio verringern"/);
  tap(el, "ratio", 1);
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 15,5");
  await sleep(60);
  const e = setup({ chosen: ESP });
  const esp = await mount(e);
  assert.doesNotMatch(html(esp), /data-role="pour"/);
  assert.equal(sets(e).length, 0);
  scenarios++;
}

// 14. Themes: no fixed colours in the new rules.
{
  const css = Preview.styles.split("\n").filter((l) => /\.pour/.test(l)).join("\n");
  assert.ok(css.length > 200);
  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/);
  assert.match(css, /color-mix\(in srgb, var\(--primary-text-color\)/);
  scenarios++;
}

console.log(`card pourover: ${scenarios} scenarios OK`);
