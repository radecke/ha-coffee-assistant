// Node-only test of the pour-over profile in the recipe tile (1.1.0b2,
// decision 0062, D93-D98, D100): the tile follows the PROFILE select (its
// `method` attribute), with or without a recipe. The recipe select (a recipe
// for a pour-over profile is marked, no built-in recipes, all menu entries
// work, "save as new" takes ratio and temperature as they run), the water
// course in the pump preview's parts (chips in grams for the tile's dose,
// the target-time band) instead of the pump profile preview, the − value +
// rows for ratio and temperature (limits, step, one call when the taps
// pause, a value from outside wins, "modified", a profile switch inside the
// window, a stale list, unavailable is no switch), the one hint line as the
// last element of the tile (final water, target time, standards), German,
// espresso profiles unchanged.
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
const Grind = customElements.get("coffee-assistant-grind-select");
Preview.PARAM_DEBOUNCE_MS = 20;
const { recipeMenu, suggestCopyName, grindController } = customElements.get("coffee-assistant-brew-card").math;
let scenarios = 0;
const flush = () => new Promise((r) => setTimeout(r, 0));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const PROFILE = "select.scale_pump_profile";
const RECIPE = "select.scale_recipe";
const GRIND = "number.scale_grind_setting";
const DOSE = "number.scale_dose";
const SET = "coffee_assistant/recipe/set_param";

// Pour-over profiles as the `recipes` answer lists them.
const ONE = {
  id: "builtin_one_and_done", name: "One and Done", builtin: true, ratio: 15, temperature: 93, time_min: 120, time_max: 150,
  pours: [{ start: 0, share: 0.2, flow_min: 5, flow_max: 10 }, { start: 30, share: 0.4, flow_min: 5, flow_max: 10 }, { start: 60, share: 1, flow_min: 9, flow_max: 10 }],
};
const TWO = {
  id: "builtin_two_and_done", name: "Two and Done", builtin: true, ratio: 15, temperature: 87, time_min: 120, time_max: 130,
  pours: [{ start: 0, share: 0.2, flow_min: 4, flow_max: 6 }, { start: 20, share: 0.344444 }, { start: 40, share: 0.455556 }, { start: 60, share: 1 }],
};
const OWN = {
  id: "u_v60", name: "Mein V60", builtin: false, ratio: 16, temperature: 94, time_min: 150, time_max: 180,
  pours: [{ start: 0, share: 0.3 }, { start: 40, share: 1 }],
};
const PROFILES = [OWN, ONE, TWO];
// Recipes: a pour-over recipe is a recipe for a pour-over profile.
const ESP = { id: "R1", name: "Morgen", method: "espresso", profile: "std", profile_name: "Standard", ratio: 2.5 };
const R_ONE = { id: "R2", name: "Filter Äthiopien", method: "pourover", profile: ONE.id, profile_name: "One and Done", ratio: null, temperature: null, pourover: { ratio: 15, temperature: 93 } };
const R_OWN = { id: "R3", name: "V60 sonntags", method: "pourover", profile: OWN.id, profile_name: "Mein V60", ratio: 15.5, temperature: null, pourover: { ratio: 15.5, temperature: 94 } };
const RECIPES = [ESP, R_ONE, R_OWN];
const LIMITS = { ratio: { min: 10, max: 20, step: 0.5 }, temperature: { min: 70, max: 100, step: 1 } };

const PROF = {
  label: "std", name: "Standard", builtin: true, throttle: null,
  phases: [{ name: "Main", key: "main", duration: 30, power: 100, pause: false, flow: null, transition: "instant", transition_duration: 0, targets: [] }],
};

// The tile: a profile select (state = its option, attribute method), a
// recipe select, the grind and dose numbers, and the `recipes` answer.
function setup({ profile = ONE, recipe = R_ONE, modified = [], running = undefined, lang = "en", dose = "15" } = {}) {
  const ws = [];
  const pour = !!profile && profile.pours !== undefined;
  const h = {
    language: lang,
    entities: {
      [PROFILE]: { entity_id: PROFILE, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "d1" },
      [RECIPE]: { entity_id: RECIPE, platform: "coffee_assistant", translation_key: "recipe", device_id: "d1" },
      [GRIND]: { entity_id: GRIND, platform: "coffee_assistant", translation_key: "grind_setting", device_id: "d1" },
      [DOSE]: { entity_id: DOSE, platform: "coffee_assistant", translation_key: "fallback_dose", device_id: "d1" },
    },
    states: {
      [PROFILE]: { entity_id: PROFILE, state: pour ? profile.name : "Standard", attributes: { options: ["Standard", ...PROFILES.map((p) => p.name)], profile_revision: "", method: pour ? "pourover" : "espresso" } },
      [RECIPE]: {
        entity_id: RECIPE, state: recipe ? recipe.name : "none",
        attributes: { options: ["none", ...RECIPES.map((r) => r.name)], modified: modified.length > 0, modified_fields: modified, recipe_id: recipe ? recipe.id : null, method: recipe ? recipe.method : null },
      },
      [GRIND]: { entity_id: GRIND, state: "14", attributes: { min: 0, max: 100, step: 1, mode: "box" } },
      [DOSE]: { entity_id: DOSE, state: dose, attributes: { min: 5, max: 60, step: 0.5, mode: "box", unit_of_measurement: "g" } },
    },
    formatEntityState: (st, v) => `fmt:${v ?? st.state}`,
    callService: () => Promise.resolve(),
    ws,
    list: {
      entry_id: "e1", recipes: RECIPES, active: recipe ? recipe.id : null, pourover_profiles: PROFILES,
      method: pour ? "pourover" : "espresso",
      current: pour
        ? { profile: profile.id, profile_label: profile.name, profile_name: profile.name, method: "pourover", bean: null, grind: 14, dose: Number(dose) }
        : { profile: "std", profile_label: "Standard", method: "espresso", ratio: 2 },
      pourover_running: running === undefined ? (pour ? { ratio: profile.ratio, temperature: profile.temperature } : null) : running,
      pourover_limits: LIMITS, modified_fields: modified, grind_config: { min: 0, max: 100, step: 1 },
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
// The profile (and the recipe) the selects show now; the list follows.
function choose(h, profile, { recipe, modified = [], running } = {}) {
  const pour = !!profile && profile.pours !== undefined;
  const st = h.states[PROFILE];
  h.states[PROFILE] = { ...st, state: pour ? profile.name : "Standard", attributes: { ...st.attributes, method: pour ? "pourover" : "espresso" } };
  const rst = h.states[RECIPE];
  h.states[RECIPE] = {
    ...rst, state: recipe ? recipe.name : "none",
    attributes: { ...rst.attributes, modified: modified.length > 0, modified_fields: modified, recipe_id: recipe ? recipe.id : null, method: recipe ? recipe.method : null },
  };
  h.list = {
    ...h.list, active: recipe ? recipe.id : null, method: pour ? "pourover" : "espresso", modified_fields: modified,
    current: pour ? { ...h.list.current, profile: profile.id, profile_label: profile.name, profile_name: profile.name, method: "pourover" } : { profile: "std", profile_label: "Standard", method: "espresso", ratio: 2 },
    pourover_running: running === undefined ? (pour ? { ratio: profile.ratio, temperature: profile.temperature } : null) : running,
  };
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
const rowOf = (el, key) => {
  const m = html(el).match(new RegExp(`<div class="(row[^"]*)" data-role="param-row" data-key="pour:${key}"([^>]*)>([\\s\\S]*?)</div>\\s*(?=<div class="row|</div>)`));
  return m && { cls: m[1], attrs: m[2], text: m[3].replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim(), html: m[3] };
};
const btn = (row, dir) => row.html.match(new RegExp(`<button class="button ${dir}"[^>]*>`))[0];
const disabled = (row, dir) => /disabled/.test(btn(row, dir));
const tap = (el, key, dir) => el._stepPour(dir, key);
const sets = (h) => h.ws.filter((m) => m.type === SET);
const chips = (el) => [...html(el).matchAll(/data-role="chip"[^>]*>([^<]*)</g)].map((m) => m[1]);
// "RESERVED": the placeholder (empty, hidden from the eye and from screen readers, same height).
const hint = (el) => {
  const inner = el._grindEl ? el._grindEl.innerHTML : "";
  if (/<p class="recipe-hint reserve" data-role="recipe-hint" data-reserve="" aria-hidden="true">&nbsp;<\/p>/.test(inner)) return "RESERVED";
  return ((/data-role="recipe-hint">([^<]*)</.exec(inner) || [])[1] || "").replaceAll("&quot;", '"');
};

// 1. D59: the select feature gets Home Assistant's own hass; the pour-over
//    mark is a symbol in the tile's bar, only for a recipe for a pour-over
//    profile (title and label), the order is the integration's.
{
  const h = setup();
  const el = await mount(h, Select);
  const inner = el.shadowRoot.children[0];
  assert.equal(inner.className, "recipe", "1.2.0a6: the recipe button, no hosted select-options feature");
  assert.equal(el._innerHass, undefined);
  const bar = () => el._barHtml;
  assert.match(bar(), /data-role="pour-mark" role="img" title="Pour-over recipe" aria-label="Pour-over recipe"/);
  const hm = setup({ modified: ["ratio"] });
  const em = await mount(hm, Select);
  assert.match(em._btnHtml, /<span class="badge" data-role="modified"/, "the modified badge sits in the name line of the button");
  assert.doesNotMatch(em._barHtml, /data-role="modified"/);
  // An espresso recipe, none: no mark.
  choose(h, null, { recipe: ESP });
  el.hass = { ...h };
  await flush(); await flush();
  assert.doesNotMatch(bar(), /pour-mark/);
  choose(h, null, { recipe: null });
  el.hass = { ...h };
  await flush(); await flush();
  assert.doesNotMatch(bar(), /pour-mark/);
  // German.
  const ed = await mount(setup({ recipe: R_OWN, profile: OWN, lang: "de" }), Select);
  assert.match(ed._barHtml, /data-role="pour-mark"[^>]*title="Pourover-Rezept" aria-label="Pourover-Rezept"/);
  assert.match(Select.styles, /\.mark \{[^}]*color: var\(--warning-color\)/, "the mark: the plain warning colour (N1c)");
  assert.doesNotMatch(Select.styles + Select.pickerStyles, /\.(mark|rbadge\.pourover|pbadge\.pourover)[^{]*\{[^}]*(WARN_COLOR|on-warning-quiet)/);
  assert.match(ed._barHtml, /<svg [^>]*fill="none" stroke="currentColor" stroke-width="1\.8"[^>]*><path d="M5 6h14l-5 8h-4z"><\/path>|<svg [^>]*fill="none" stroke="currentColor" stroke-width="1\.8"[^>]*><path d="M5 6h14l-5 8h-4z"\/>/, "the mark is the outline hand filter");
  assert.doesNotMatch(ed._barHtml, /M2,21H20V19/);
  scenarios++;
}

// 1b. 1.1.0b2: there are no built-in recipes: every entry of the menu works
//     for a chosen recipe, also one for a pour-over profile.
{
  const h = setup();
  const el = await mount(h, Select);
  const b = el._barHtml;
  for (const a of ["save", "rename", "delete", "save_new"]) assert.doesNotMatch(b, new RegExp(`data-action="${a}"[^>]*disabled`), a);
  assert.doesNotMatch(b, /built-in recipe cannot be changed/);
  const m = recipeMenu(h.states[RECIPE], R_ONE);
  assert.deepEqual(m.items, { save: true, save_new: true, discard: false, rename: true, delete: true });
  assert.equal(m.pour, true);
  assert.equal("builtin" in m, false);
  assert.equal(recipeMenu(h.states[RECIPE]).items.save, true);
  // Without a chosen recipe: only "save as new".
  const none = recipeMenu(setup({ recipe: null }).states[RECIPE]);
  assert.deepEqual(none.items, { save: false, save_new: true, discard: false, rename: false, delete: false });
  scenarios++;
}

// 1c. "Save as new" with a pour-over profile shows the values it adds: bean,
//     profile, ratio and temperature as they run, grind setting, dose - as
//     for an espresso recipe in the same order, no pours, no reference dose.
{
  const h = setup({ modified: ["ratio"], running: { ratio: 14.5, temperature: 93 } });
  h.list.current = { ...h.list.current, bean: "b1", bean_name: "Ethiopia", grind: 4.5, dose: 16 };
  h.list.grind_config = { min: 1, max: 10, step: 0.5 };
  h.list.dose_config = { min: 5, max: 60, step: 0.5 };
  const el = await mount(h, Select);
  await el._action("save_new");
  await flush();
  const d = el._dialog;
  assert.equal(d.kind, "save_new");
  assert.equal(d.loading, false);
  assert.equal(d.name, "Ethiopia One and Done");
  const dlg = el._dlg.innerHTML;
  const rows = [...dlg.matchAll(/<span class="k">([^<]*)<\/span><span class="v">([^<]*)<\/span>/g)].map((m) => `${m[1]}=${m[2]}`);
  assert.deepEqual(rows, ["Bean=Ethiopia", "Pour-over profile=One and Done", "Ratio=1 : 14.5", "Temperature=93 °C", "Grind setting=4.5", "Dose=16.0 g"]);
  assert.doesNotMatch(dlg, /Brew Ratio|Pours|Reference dose/);
  assert.equal(h.ws.filter((m) => m.type === "coffee_assistant/profile").length, 0, "no profile definition fetched");
  // German.
  const hd = setup({ lang: "de", profile: OWN, recipe: R_OWN });
  hd.list.current = { ...hd.list.current, bean: null, bean_name: null, grind: null, dose: null };
  const ed = await mount(hd, Select);
  await ed._action("save_new");
  await flush();
  const dd = ed._dlg.innerHTML;
  // F1-9 (D134): the same row name as for an espresso recipe.
  assert.match(dd, /Brühprofil<\/span><span class="v">Mein V60/);
  assert.doesNotMatch(dd, /Pourover-Profil</);
  assert.match(dd, /Temperatur<\/span><span class="v">94 °C/);
  // An espresso profile still shows the pump values.
  const he = setup({ profile: null, recipe: ESP });
  he.list.current = { bean: "b1", bean_name: "Ethiopia", profile: "std", profile_name: "Standard", profile_label: "Standard", method: "espresso", ratio: 2, params: {}, grind: null, dose: null };
  const ee = await mount(he, Select);
  await ee._action("save_new");
  await flush();
  assert.match(ee._dlg.innerHTML, /Brew Ratio|Ratio/);
  assert.equal(ee._dialog.name, "Ethiopia Standard");
  assert.equal(suggestCopyName("A", ["a (copy)"], "copy"), "A (copy 2)");
  scenarios++;
}

// 2. The water course of the chosen profile replaces the pump profile
//    preview (D96): chips with the water at the end of each pour for the
//    tile's dose (D93), the pours' names, the target-time band; with a recipe
//    or without one; the rows of ratio and temperature below.
{
  const h = setup({ dose: "15" });
  const el = await mount(h);
  assert.match(html(el), /data-role="pour"/);
  assert.match(html(el), /class="graph"/, "the same graph parts as the pump preview");
  assert.deepEqual(chips(el), ["45 g", "90 g", "225 g"]);
  assert.match(html(el), /class="phase" data-role="phase-label"[^>]*>Pour 1</);
  assert.match(html(el), /data-role="window"/);
  assert.match(html(el), /data-role="fixed"/);
  assert.doesNotMatch(html(el), /pour-steps|pour-step"|pour-summary/, "no step table any more");
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 15");
  assert.equal(rowOf(el, "temperature").text, "Temperature 93 °C");
  // The dose of the tile counts: 18 g x 15 = 270 g.
  const h2 = setup({ dose: "18" });
  assert.deepEqual(chips(await mount(h2)), ["54 g", "108 g", "270 g"]);
  // No recipe chosen: the profile alone is enough (D93 / task).
  const h3 = setup({ profile: TWO, recipe: null, dose: "30" });
  const e3 = await mount(h3);
  assert.deepEqual(chips(e3), ["90 g", "155 g", "205 g", "450 g"].filter((c) => chips(e3).includes(c)));
  assert.ok(chips(e3).includes("450 g"));
  assert.equal(rowOf(e3, "temperature").text, "Temperature 87 °C (from profile)", "no recipe: the profile's standard, read-only (F1-1)");
  // Without a dose: the share in percent.
  const h4 = setup({ dose: "unknown" });
  const e4 = await mount(h4);
  assert.ok(chips(e4).every((c) => c.endsWith(" %")), chips(e4).join());
  // An own profile; the running ratio sets the water (a value set by hand).
  const h5 = setup({ profile: OWN, recipe: R_OWN, modified: ["ratio"], running: { ratio: 15.5, temperature: 94 }, dose: "20" });
  const e5 = await mount(h5);
  assert.equal(rowOf(e5, "ratio").text, "Ratio 1 : 15.5");
  assert.deepEqual(chips(e5), ["93 g", "310 g"]);
  scenarios++;
}

// 3. An espresso profile: the pump preview as before, no pour-over view, no
//    list is fetched for it.
{
  const h = setup({ profile: null, recipe: ESP });
  const el = await mount(h);
  assert.doesNotMatch(html(el), /data-role="pour"/);
  assert.equal(h.ws.filter((m) => m.type === "coffee_assistant/recipes").length, 0, "no recipes list for a pump profile");
  scenarios++;
}

// 4. − / + ratio: step 0.5, one call after the taps, the value they ended on;
//    the chips and the hint follow at once.
{
  const h = setup();
  const el = await mount(h);
  const grind = await mount(h, Grind);
  grind.connectedCallback();
  assert.equal(hint(grind), "Final water 225 g · Target time 2:00–2:30");
  tap(el, "ratio", 1);
  tap(el, "ratio", 1);
  tap(el, "ratio", -1);
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 15.5", "shown at once");
  assert.equal(sets(h).length, 0, "not sent while tapping");
  assert.deepEqual(chips(el), ["46.5 g", "93 g", "232.5 g"], "the water follows the ratio");
  assert.equal(hint(grind), "Final water 232.5 g · Target time 2:00–2:30", "also the hint line");
  await sleep(60);
  assert.deepEqual(sets(h).map((m) => [m.key, m.value, m.entity_id]), [["ratio", 15.5, PROFILE]]);
  scenarios++;
}

// 5. − / + temperature: step 1, key temperature; both rows independent.
{
  const h = setup();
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
  const lo = setup({ running: { ratio: 10, temperature: 70 } });
  const el = await mount(lo);
  assert.ok(disabled(rowOf(el, "ratio"), "minus") && !disabled(rowOf(el, "ratio"), "plus"));
  assert.ok(disabled(rowOf(el, "temperature"), "minus") && !disabled(rowOf(el, "temperature"), "plus"));
  tap(el, "ratio", -1);
  tap(el, "temperature", -1);
  await sleep(60);
  assert.equal(sets(lo).length, 0);
  const hi = setup({ running: { ratio: 19.5, temperature: 100 } });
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

// 7. "modified" (D93): from the recipe select's modified_fields, per row.
{
  const el = await mount(setup({ modified: ["temperature"] }));
  assert.match(rowOf(el, "temperature").cls, /modified/);
  assert.match(rowOf(el, "temperature").attrs, /data-modified="true"/);
  assert.doesNotMatch(rowOf(el, "ratio").cls, /modified/);
  const e2 = await mount(setup({ modified: ["bean", "ratio"] }));
  assert.match(rowOf(e2, "ratio").cls, /modified/);
  assert.doesNotMatch(rowOf(e2, "temperature").cls, /modified/);
  scenarios++;
}

// 8. A value from outside wins: after our taps (answered), a new list with
//    another value is what is shown; a tap still waiting survives a list
//    that changed only the other value, and is dropped by one that changes
//    this very value.
{
  const h = setup();
  const el = await mount(h);
  tap(el, "ratio", 1);
  await sleep(60);
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 15.5");
  choose(h, ONE, { recipe: R_ONE, modified: ["ratio"], running: { ratio: 17, temperature: 93 } });
  el.hass = { ...h };
  await flush();
  await flush();
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 17");
  tap(el, "ratio", 1);
  choose(h, ONE, { recipe: R_ONE, modified: ["ratio", "temperature"], running: { ratio: 17, temperature: 90 } });
  el.hass = { ...h };
  await flush();
  await flush();
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 17.5", "our tap stays");
  assert.equal(rowOf(el, "temperature").text, "Temperature 90 °C");
  await sleep(60);
  assert.equal(sets(h).at(-1).value, 17.5);
  const h2 = setup();
  const e2 = await mount(h2);
  tap(e2, "ratio", 1);
  choose(h2, ONE, { recipe: R_ONE, modified: ["ratio"], running: { ratio: 12, temperature: 93 } });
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
  const h = setup();
  h.setResult = () => Promise.reject(new Error("recipe_param_range"));
  const el = await mount(h);
  tap(el, "temperature", 1);
  await sleep(60);
  assert.equal(sets(h).length, 1);
  assert.equal(rowOf(el, "temperature").text, "Temperature 93 °C");
  scenarios++;
}

// 10. A profile switch (D93: the values set by hand fall back to the new
//     profile's standards) inside the tap window: the taps belong to the old
//     profile and are never sent to the new one; a pump profile brings the
//     pump preview back.
{
  const h = setup();
  const el = await mount(h);
  tap(el, "ratio", 1);
  choose(h, TWO, { recipe: null });
  el.hass = { ...h };
  await sleep(60);
  await flush();
  assert.equal(sets(h).length, 0);
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 15 (from profile)");
  assert.equal(rowOf(el, "temperature").text, "Temperature 87 °C (from profile)", "the new profile's standard");
  tap(el, "ratio", 1);
  choose(h, null, { recipe: ESP });
  el.hass = { ...h };
  await sleep(60);
  await flush();
  assert.equal(sets(h).length, 0);
  assert.doesNotMatch(html(el), /data-role="pour"/);
  assert.match(html(el), /class="graph"/, "the pump profile preview is back");
  scenarios++;
}

// 11. A stale list (another profile just chosen, its list still on the way):
//     the buttons are locked, nothing is sent, the hint line waits.
{
  const h = setup();
  const el = await mount(h);
  const grind = await mount(h, Grind);
  h.callWS = (msg) => { h.ws.push(msg); return new Promise(() => {}); };
  choose(h, TWO, { recipe: R_ONE });
  h.list = { ...h.list, current: { ...h.list.current, profile: ONE.id, profile_label: ONE.name } };
  el.hass = { ...h };
  grind.hass = { ...h };
  await flush();
  const r = rowOf(el, "ratio");
  assert.ok(disabled(r, "minus") && disabled(r, "plus"));
  tap(el, "ratio", 1);
  await sleep(60);
  assert.equal(sets(h).length, 0);
  assert.equal(hint(grind), "", "no hint for the previous profile's list");
  scenarios++;
}

// 12. unavailable / unknown is no switch: the view stays and nothing is sent
//     meanwhile; it is sent when the select is back.
{
  const h = setup();
  const el = await mount(h);
  tap(el, "temperature", 1);
  const known = h.states[PROFILE];
  h.states[PROFILE] = { entity_id: PROFILE, state: "unavailable", attributes: { method: "pourover" } };
  el.hass = { ...h };
  await sleep(60);
  assert.equal(sets(h).length, 0);
  h.states[PROFILE] = { ...known };
  el.hass = { ...h };
  await sleep(60);
  assert.deepEqual(sets(h).map((m) => [m.key, m.value]), [["temperature", 94]]);
  scenarios++;
}

// 13. The hint line (D98, D100): the last element of the tile, under dose;
//     final water (tile dose x running ratio), target time, the profile's
//     standards; without a dose no final water; nothing for a pump profile;
//     German.
{
  const h = setup({ dose: "18" });
  const grind = await mount(h, Grind);
  assert.equal(hint(grind), "Final water 270 g · Target time 2:00–2:30");
  const g = grind._grindEl.innerHTML;
  assert.ok(g.indexOf('data-role="dose-row"') < g.indexOf('data-role="recipe-hint"'), "after the dose row");
  const hn = setup({ dose: "unknown" });
  assert.equal(hint(await mount(hn, Grind)), "Target time 2:00–2:30");
  const hd = setup({ profile: OWN, recipe: R_OWN, lang: "de", dose: "20", running: { ratio: 15.5, temperature: 94 } });
  assert.equal(hint(await mount(hd, Grind)), "Endwasser 310 g · Zielzeit 2:30–3:00");
  const he = setup({ profile: null, recipe: ESP });
  assert.equal(hint(await mount(he, Grind)), "");
  assert.doesNotMatch(Grind.styles, /#[0-9a-fA-F]{3,8}\b|rgba?\(/);
  scenarios++;
}

// 14. German: texts and number format; an espresso profile: no pour-over view
//     and no set_param.
{
  const h = setup({ lang: "de" });
  const el = await mount(h);
  assert.match(html(el), /class="phase" data-role="phase-label"[^>]*>Aufguss 1</);
  assert.equal(rowOf(el, "temperature").text, "Temperatur 93 °C");
  assert.match(btn(rowOf(el, "ratio"), "minus"), /aria-label="Ratio verringern"/);
  tap(el, "ratio", 1);
  assert.equal(rowOf(el, "ratio").text, "Ratio 1 : 15,5");
  await sleep(60);
  const e = setup({ profile: null, recipe: ESP });
  const esp = await mount(e);
  assert.doesNotMatch(html(esp), /data-role="pour"/);
  assert.equal(sets(e).length, 0);
  scenarios++;
}

// 15. Themes: no fixed colours in the rules or the markup of the water course.
{
  const css = Preview.styles;
  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/);
  const el = await mount(setup());
  assert.doesNotMatch(html(el), /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/);
  assert.match(html(el), /var\(--primary-color\)/);
  scenarios++;
}

// 16. F1-1 (D130): ratio and temperature are set by hand only while a recipe
//     for THIS pour-over profile is chosen. Without a recipe, or with an
//     espresso recipe, or with a recipe for another profile they are the
//     profile's standard: a read-only line, no - / +, no call; a refusal by
//     the integration is said in a message instead of a silent jump back.
{
  const keys = ["ratio", "temperature"];
  const check = (el, readonly, why) => {
    for (const k of keys) {
      const r = rowOf(el, k);
      assert.ok(r, `${why}: row ${k}`);
      assert.equal(/data-readonly="true"/.test(html(el).match(new RegExp(`<div[^>]*data-key="pour:${k}"[^>]*>`))[0]), readonly, `${why}: ${k} read-only`);
      assert.equal(/<button/.test(r.html), !readonly, `${why}: ${k} buttons`);
      if (readonly) assert.match(r.text, /\(from profile\)/, why);
    }
  };
  // No recipe.
  const none = setup({ recipe: null });
  const en = await mount(none);
  check(en, true, "no recipe");
  tap(en, "ratio", 1);
  tap(en, "temperature", -1);
  await sleep(60);
  assert.equal(sets(none).length, 0, "no recipe: nothing is sent");
  assert.equal(rowOf(en, "ratio").text, "Ratio 1 : 15 (from profile)");
  // An espresso recipe with a pour-over profile.
  const esp = setup({ recipe: ESP });
  const ee = await mount(esp);
  check(ee, true, "espresso recipe");
  tap(ee, "ratio", 1);
  await sleep(60);
  assert.equal(sets(esp).length, 0);
  // A recipe for another pour-over profile.
  const other = setup({ profile: TWO, recipe: R_ONE });
  const eo = await mount(other);
  check(eo, true, "other profile's recipe");
  tap(eo, "temperature", 1);
  await sleep(60);
  assert.equal(sets(other).length, 0);
  // A recipe for this profile: - / + as before.
  const mine = setup({ profile: ONE, recipe: R_ONE });
  const em = await mount(mine);
  check(em, false, "own recipe");
  tap(em, "ratio", 1);
  await sleep(60);
  assert.equal(sets(mine).length, 1);
  // German: the standard line.
  const de = await mount(setup({ recipe: null, lang: "de" }));
  assert.match(rowOf(de, "ratio").text, /Ratio 1 : 15 \(aus Profil\)/);
  // The recipe is chosen later: the buttons come.
  choose(none, ONE, { recipe: R_ONE });
  en.hass = { ...none };
  await flush();
  check(en, false, "recipe chosen later");
  // A refusal: a message (the integration's own text, else ours), the value
  // back at the server's.
  const refuse = setup({ profile: ONE, recipe: R_ONE });
  refuse.setResult = () => { throw { message: "That recipe is for another profile" }; };
  const er = await mount(refuse);
  const toasts = [];
  er.dispatchEvent = (ev) => { toasts.push(ev.detail && ev.detail.message); return true; };
  tap(er, "ratio", 1);
  await sleep(60);
  await flush();
  assert.deepEqual(toasts, ["That recipe is for another profile"]);
  assert.equal(rowOf(er, "ratio").text, "Ratio 1 : 15");
  const silent = setup({ profile: ONE, recipe: R_ONE });
  silent.setResult = () => { throw {}; };
  const es = await mount(silent);
  const t2 = [];
  es.dispatchEvent = (ev) => { t2.push(ev.detail && ev.detail.message); return true; };
  tap(es, "temperature", 1);
  await sleep(60);
  await flush();
  assert.deepEqual(t2, ["That value could not be set"]);
  scenarios++;
}

// 16. One info line for both methods (1.1.1b1): pour-over without ratio and
//     temperature (they are rows above); espresso: "Yield" = dose x the
//     running Brew Ratio, only while the preview has the adjustable Brew
//     Ratio row and the dose is known. Ratio and dose taps update it at once.
{
  const RATIO = "number.scale_target_ratio";
  // An espresso tile: preview + grind feature, the Brew Ratio number, a stop
  // exit or manual_stop on the profile when asked.
  // Earlier tiles are gone (their previews disconnect), as on a page change.
  const live = [];
  const esp = async ({ dose = "18", ratio = "2", exits = [], manual = false, withRatio = true, lang = "en", target = true, order = "pg", noPreview = false, keep = false } = {}) => {
    if (!keep) for (const old of live.splice(0)) old.disconnectedCallback();
    grindController.clear();
    const h = setup({ profile: null, recipe: ESP, dose, lang });
    if (withRatio) h.states[RATIO] = { entity_id: RATIO, state: ratio, attributes: { min: 0, max: 5, step: 0.5 } };
    h.callWS = async (msg) => {
      if (msg.type === "coffee_assistant/recipes") return JSON.parse(JSON.stringify(h.list));
      return {
        entry_id: "e1", profile: { ...PROF, stop_exits: exits, manual_stop: manual }, pump_min: 30, pump_min_entity: null,
        ratio_entity: withRatio ? RATIO : null, param_details: [], recipe: null, auto_stop_target: target,
      };
    };
    let preview = null;
    let grind;
    if (order === "gp") {
      grind = await mount(h, Grind);
      grind.connectedCallback();
    }
    if (!noPreview) {
      preview = await mount(h, Preview);
      live.push(preview);
    }
    if (order === "pg") {
      grind = await mount(h, Grind);
      grind.connectedCallback();
    }
    await flush();
    return { h, preview, grind };
  };
  const setRatio = (h, v) => { h.states = { ...h.states, [RATIO]: { ...h.states[RATIO], state: v } }; };
  const push = (h, ...els) => { for (const e of els) if (e) e.hass = h; };
  const dose = (g, action) => g._onClick({ target: { closest: () => ({ dataset: { action }, disabled: false }) }, stopPropagation() {} });

  // Pour-over text: no ratio, no temperature; German; no dose: target time only.
  const p = setup({ dose: "18" });
  assert.equal(hint(await mount(p, Grind)), "Final water 270 g · Target time 2:00–2:30");
  assert.equal(hint(await mount(setup({ dose: "unknown" }), Grind)), "Target time 2:00–2:30");
  assert.equal(hint(await mount(setup({ dose: "unknown", lang: "de" }), Grind)), "Zielzeit 2:00–2:30");
  assert.doesNotMatch(hint(await mount(setup({ dose: "18" }), Grind)), /Default|Standard|°C|1 :/);

  // Espresso with the Brew Ratio row: dose x ratio, both languages.
  let t = await esp();
  assert.match(html(t.preview), /data-role="ratio-row"/);
  assert.equal(hint(t.grind), "Yield 36 g");
  assert.match(t.grind._grindEl.innerHTML, /<p class="recipe-hint" data-role="recipe-hint">/);
  const g = t.grind._grindEl.innerHTML;
  assert.ok(g.indexOf('data-role="dose-row"') < g.indexOf('data-role="recipe-hint"'), "after the dose row");
  assert.equal(hint((await esp({ lang: "de", ratio: "2.5" })).grind), "Ausbeute 45 g");
  assert.equal(hint((await esp({ dose: "18.5", ratio: "2.5", keep: true })).grind), "Yield 46.25 g");
  // A tap on the ratio and a tap on the dose update the line at once.
  t.preview._step(1, "ratio");
  assert.equal(hint(t.grind), "Yield 45 g", "ratio tap");
  dose(t.grind, "dose-inc");
  assert.equal(hint(t.grind), "Yield 46.25 g", "dose tap");
  await sleep(450);

  // No line: stop exit while the auto-stop has a target, manual stop, no
  // ratio number, ratio 0, unknown dose.
  // 1.1.1b2: exactly one effective stop exit gives the line (the ratio exit:
  // dose x its value); more exits, none of them known as ratio or weight: no line.
  assert.equal(hint((await esp({ exits: [{ type: "ratio", value: 2.7 }] })).grind), "Yield 48.6 g", "one ratio stop exit");
  assert.equal(hint((await esp({ exits: [{ type: "ratio", value: 2.7 }, { type: "volumetric", value: 40 }] })).grind), "", "two stop exits");
  assert.equal(hint((await esp({ manual: true })).grind), "", "manual stop");
  assert.equal(hint((await esp({ withRatio: false })).grind), "", "no ratio number");
  assert.equal(hint((await esp({ ratio: "0" })).grind), "", "ratio 0");
  assert.equal(hint((await esp({ dose: "unknown" })).grind), "", "no dose");
  assert.equal(hint((await esp({ exits: [{ type: "ratio", value: 2.7 }], target: false })).grind), "Yield 36 g", "stop exit without auto-stop target");
  assert.equal(hint((await esp({ dose: "18.5", ratio: "2.5", lang: "de" })).grind), "Ausbeute 46,25 g", "German decimal");

  // The grind feature mounted before the preview: the line comes with the preview.
  t = await esp({ order: "gp" });
  assert.equal(hint(t.grind), "Yield 36 g", "grind before preview");

  // The preview leaves the page (feature removed, view left): no line, also
  // when the ratio number changes and the grind feature gets a new hass.
  t = await esp();
  assert.equal(hint(t.grind), "Yield 36 g");
  t.preview.disconnectedCallback();
  assert.equal(hint(t.grind), "", "preview disconnected");
  setRatio(t.h, "3");
  push(t.h, t.grind);
  assert.equal(hint(t.grind), "", "preview disconnected, ratio 2 -> 3");
  // It comes back: the line returns with the shown ratio.
  t.preview.connectedCallback();
  push(t.h, t.preview);
  assert.equal(hint(t.grind), "Yield 54 g", "preview reconnected");

  // A tile of the same station without the preview feature, mounted after a
  // preview was there: no line.
  t = await esp();
  t.preview.disconnectedCallback();
  assert.equal(hint((await esp({ noPreview: true })).grind), "", "tile without preview");

  // Two previews for the same entity: one leaves, the other keeps the line.
  t = await esp();
  const second = await mount(t.h, Preview);
  live.push(second);
  t.preview.disconnectedCallback();
  assert.equal(hint(t.grind), "Yield 36 g", "other preview keeps the line");
  second.disconnectedCallback();
  assert.equal(hint(t.grind), "", "last preview left");

  // Profile switch: another label has no line until the preview shows it.
  t = await esp();
  const sel = t.h.states[PROFILE];
  t.h.states = { ...t.h.states, [PROFILE]: { ...sel, state: "Other" } };
  push(t.h, t.grind);
  assert.equal(hint(t.grind), "", "profile switched");
  push(t.h, t.preview);
  await flush();
  await flush();
  assert.equal(hint(t.grind), "Yield 36 g", "profile switched, preview follows");

  // Method switch espresso -> pour-over -> espresso.
  t = await esp();
  choose(t.h, ONE, { recipe: R_ONE });
  t.h.states = { ...t.h.states };
  push(t.h, t.preview, t.grind);
  await flush();
  await flush();
  assert.equal(hint(t.grind), "Final water 270 g · Target time 2:00–2:30", "method pour-over");
  choose(t.h, null, { recipe: ESP });
  t.h.states = { ...t.h.states };
  push(t.h, t.preview, t.grind);
  await flush();
  await flush();
  assert.equal(hint(t.grind), "Yield 36 g", "method espresso again");

  // A failed number.set_value: the line goes back to the state value.
  t = await esp();
  t.h.callService = () => Promise.reject(new Error("failed"));
  t.preview._step(1, "ratio");
  assert.equal(hint(t.grind), "Yield 45 g", "tap");
  await flush();
  await flush();
  assert.equal(hint(t.grind), "Yield 36 g", "failed call");
  // Teardown: no tile of this scenario stays an owner of the shared state.
  for (const old of live.splice(0)) old.disconnectedCallback();
  scenarios++;
}

// 17. Profile switch keeps the info line (1.1.1b2): while another profile's
//     definition loads, the line stays with the running Brew Ratio (the number
//     belongs to the station); then only the new profile decides.
{
  const RATIO = "number.scale_target_ratio";
  const live = [];
  const defOf = ({ exits = [], manual = false, ratio = true, details = [], recipe = null, auto = true } = {}) => ({
    entry_id: "e1", profile: { ...PROF, stop_exits: exits, manual_stop: manual }, pump_min: 30, pump_min_entity: null,
    ratio_entity: ratio ? RATIO : null, param_details: details, recipe, auto_stop_target: auto,
    stop_param_keys: details.filter((d) => d.stop).map((d) => d.key),
  });
  // A tile whose profile answer is held back until `release()` (or rejected).
  const tile = async () => {
    for (const old of live.splice(0)) old.disconnectedCallback();
    grindController.clear();
    const h = setup({ profile: null, recipe: ESP, dose: "18" });
    h.states[RATIO] = { entity_id: RATIO, state: "2", attributes: { min: 0, max: 5, step: 0.5 } };
    let next = defOf();
    let gate = null;
    h.callWS = async (msg) => {
      if (msg.type === "coffee_assistant/recipes") return JSON.parse(JSON.stringify(h.list));
      if (gate) await gate;
      if (next instanceof Error) throw next;
      return next;
    };
    const preview = await mount(h, Preview);
    live.push(preview);
    const grind = await mount(h, Grind);
    grind.connectedCallback();
    await flush();
    const seen = [];
    const look = (what) => seen.push([what, hint(grind)]);
    const push = () => { preview.hass = h; grind.hass = h; };
    return {
      h, preview, grind, seen, look, push,
      // Choose the next profile; its answer comes on release().
      switchTo: (label, answer) => {
        next = answer;
        let release;
        gate = new Promise((r) => { release = r; });
        h.states = { ...h.states, [PROFILE]: { ...h.states[PROFILE], state: label } };
        push();
        return async () => { gate = null; release(); await flush(); await flush(); };
      },
      defOf,
    };
  };
  const only = (seen, text) => assert.deepEqual(seen.map((x) => x[1]), seen.map(() => text), JSON.stringify(seen));

  // Espresso A -> espresso B, both with the Brew Ratio row: while B loads the line
  // shows no value, only a placeholder of the same height (empty, aria-hidden).
  let t = await tile();
  t.look("start");
  let release = t.switchTo("B", t.defOf());
  t.look("loading");
  await flush();
  t.look("loading, flushed");
  await release();
  t.look("loaded");
  assert.deepEqual(t.seen.map((x) => x[1]), ["Yield 36 g", "RESERVED", "RESERVED", "Yield 36 g"], "placeholder while loading, then the value");
  // A ratio tap while loading: still only the placeholder; the loaded profile shows the new number.
  release = t.switchTo("A", t.defOf());
  t.h.states = { ...t.h.states, [RATIO]: { ...t.h.states[RATIO], state: "2.5" } };
  t.push();
  assert.equal(hint(t.grind), "RESERVED", "ratio change while loading: no value");
  await release();
  assert.equal(hint(t.grind), "Yield 45 g", "loaded, new number");

  // Espresso A -> profile C without the row (stop exit with target, manual stop):
  // the line stays while loading, then goes away exactly once.
  for (const [what, def] of [["two stop exits", { exits: [{ type: "ratio", value: 2.7 }, { type: "volumetric", value: 40 }] }], ["manual stop", { manual: true }]]) {
    t = await tile();
    t.look("start");
    release = t.switchTo("C", t.defOf(def));
    t.look("loading");
    await flush();
    t.look("loading, flushed");
    assert.deepEqual(t.seen.map((x) => x[1]), ["Yield 36 g", "RESERVED", "RESERVED"], `${what}: while loading`);
    await release();
    t.look("loaded");
    assert.equal(hint(t.grind), "", `${what}: gone after loading`);
    assert.equal(t.seen.filter((x, i) => i && x[1] !== t.seen[i - 1][1]).length, 2, `${what}: value -> placeholder -> gone`);
  }

  // A profile with exactly one stop exit (the "Turbo" shape: one phase, a ratio
  // exit with its adjustable "Target" value): the line = dose x the running
  // target, live at - / + of the target and at the dose; a hold from a ratio row
  // goes over to it without a gap.
  const TURBO_ROW = { key: "p_phase_1_exit1", field: "target", target_type: "ratio", target_index: 0, phase: 0, phase_key: "phase_1", phase_name: "Phase 1", unit: null, min: 0.5, max: 10, step: 0.5, value: 3, definition_value: 3, recipe_value: 3, stop: true, modified: false };
  const TURBO = { exits: [{ type: "ratio", value: 3 }], details: [TURBO_ROW], recipe: { id: "R1", name: "Morgen" } };
  t = await tile();
  t.h.states = { ...t.h.states, [DOSE]: { ...t.h.states[DOSE], state: "16" } };
  t.push();
  t.look("ratio row");
  release = t.switchTo("Turbo", t.defOf(TURBO));
  t.look("loading");
  await release();
  t.look("loaded");
  assert.deepEqual(t.seen.map((x) => x[1]), ["Yield 32 g", "RESERVED", "Yield 48 g"], "placeholder while loading, then the target 3");
  assert.match(html(t.preview), /data-key="p_phase_1_exit1"/, "Target row shown");
  t.preview._stepParam(1, "p_phase_1_exit1");
  assert.equal(hint(t.grind), "Yield 56 g", "target tap 3 -> 3.5");
  t.preview._stepParam(-1, "p_phase_1_exit1");
  t.preview._stepParam(-1, "p_phase_1_exit1");
  assert.equal(hint(t.grind), "Yield 40 g", "target tap 3.5 -> 2.5");
  await sleep(450);
  await flush();
  for (const old of live.splice(0)) old.disconnectedCallback();
  // The shipped case: Turbo, dose 16, target 3 -> 48 g; read-only row (no recipe) too.
  for (const recipe of [TURBO.recipe, null]) {
    t = await tile();
    t.h.states = { ...t.h.states, [DOSE]: { ...t.h.states[DOSE], state: "16" } };
    t.switchTo("Turbo", t.defOf({ ...TURBO, recipe }))();
    await flush();
    await flush();
    assert.equal(hint(t.grind), "Yield 48 g", `Turbo ${recipe ? "with" : "without"} recipe`);
  }
  // A weight exit: the target itself, also without a dose; the dose does not matter.
  t = await tile();
  t.h.states = { ...t.h.states, [DOSE]: { ...t.h.states[DOSE], state: "unknown" } };
  await (t.switchTo("Weight", t.defOf({ exits: [{ type: "volumetric", value: 40 }] })))();
  assert.equal(hint(t.grind), "Yield 40 g", "weight exit, no dose");
  // The placeholder only holds the height of a line that was shown: a ratio line
  // without a known dose, or without a dose number, was no line -> no placeholder
  // at any step. A weight target needs no dose: placeholder, then "Yield 40 g" (the
  // switch from a weight line to a ratio profile: placeholder, then no line).
  for (const [what, dose] of [["unknown dose", "unknown"], ["no dose number", null]]) {
    t = await tile();
    if (dose === null) { delete t.h.states[DOSE]; t.push(); } else t.h.states = { ...t.h.states, [DOSE]: { ...t.h.states[DOSE], state: dose } };
    t.push();
    await flush();
    t.look("start");
    release = t.switchTo("B", t.defOf());
    t.look("loading");
    await flush();
    t.look("loading, flushed");
    await release();
    t.look("loaded");
    only(t.seen, "");
    assert.equal(hint(t.grind), "", `ratio row, ${what}`);
  }
  t = await tile();
  t.h.states = { ...t.h.states, [DOSE]: { ...t.h.states[DOSE], state: "unknown" } };
  await (t.switchTo("Weight", t.defOf({ exits: [{ type: "volumetric", value: 40 }], ratio: false })))();
  t.look("weight line");
  release = t.switchTo("Ratio", t.defOf({ exits: [{ type: "ratio", value: 3 }], ratio: false }));
  t.look("loading");
  await flush();
  t.look("loading, flushed");
  await release();
  t.look("loaded");
  assert.deepEqual(t.seen.map((x) => x[1]), ["Yield 40 g", "RESERVED", "RESERVED", ""], "weight target, no dose: placeholder, then no line (one change)");
  // A ratio exit needs the dose; two exits, manual stop and no auto-stop target: see above / below.
  await (t.switchTo("Ratio", t.defOf({ exits: [{ type: "ratio", value: 3 }] })))();
  assert.equal(hint(t.grind), "", "ratio exit, no dose");
  t = await tile();
  await (t.switchTo("Two", t.defOf({ exits: [{ type: "ratio", value: 3 }, { type: "volumetric", value: 40 }] })))();
  assert.equal(hint(t.grind), "", "two exits");
  // Without the auto-stop target the exit is no target: the Brew Ratio row decides.
  t = await tile();
  t.h.states = { ...t.h.states, [PROFILE]: { ...t.h.states[PROFILE], attributes: { ...t.h.states[PROFILE].attributes, auto_stop_target: false } } };
  await (t.switchTo("Auto off", t.defOf({ exits: [{ type: "ratio", value: 3 }], auto: false })))();
  assert.equal(hint(t.grind), "Yield 36 g", "exit without auto-stop target: Brew Ratio");

  // A failed fetch: no line (no old value stands). Same for an answer that never comes.
  t = await tile();
  release = t.switchTo("B", new Error("unknown profile"));
  assert.equal(hint(t.grind), "RESERVED", "failing fetch, loading");
  await release();
  assert.equal(hint(t.grind), "", "failed fetch");
  t = await tile();
  const holdMs = Preview.HOLD_MS;
  Preview.HOLD_MS = 30;
  try {
    t.switchTo("B", t.defOf());
    assert.equal(hint(t.grind), "RESERVED", "no answer yet");
    await sleep(80);
    assert.equal(hint(t.grind), "", "no answer within the time limit");
  } finally {
    Preview.HOLD_MS = holdMs;
  }

  // The preview leaves while loading: nothing stays published.
  t = await tile();
  t.switchTo("B", t.defOf());
  t.preview.disconnectedCallback();
  assert.equal(hint(t.grind), "", "left while loading");

  // The preview leaves while loading and comes back before the answer: the old
  // value is not published again, and no answer means no old value later either.
  t = await tile();
  Preview.HOLD_MS = 30;
  try {
    t.switchTo("B", t.defOf());
    assert.equal(hint(t.grind), "RESERVED", "loading");
    t.preview.disconnectedCallback();
    assert.equal(hint(t.grind), "", "left while loading");
    t.preview.connectedCallback();
    assert.equal(hint(t.grind), "", "back while loading: the old value is not published again");
    await sleep(80);
    assert.equal(hint(t.grind), "", "back while loading, no answer: no old value after the time limit");
  } finally {
    Preview.HOLD_MS = holdMs;
  }

  // Normal reconnect without a loading profile: the line comes back.
  t = await tile();
  t.preview.disconnectedCallback();
  await flush();
  assert.equal(hint(t.grind), "", "left");
  t.preview.connectedCallback();
  await flush();
  assert.equal(hint(t.grind), "Yield 36 g", "back without a hold");

  // Quick A -> B -> C: a late answer for B (it differs from C) never shows.
  t = await tile();
  const answers = {};
  const gates = {};
  t.h.callWS = async (msg) => {
    if (msg.type === "coffee_assistant/recipes") return JSON.parse(JSON.stringify(t.h.list));
    await new Promise((r) => { gates[msg.label] = r; });
    return answers[msg.label];
  };
  const pick = (label, answer) => {
    answers[label] = answer;
    t.h.states = { ...t.h.states, [PROFILE]: { ...t.h.states[PROFILE], state: label } };
    t.push();
  };
  const settle = async () => { await flush(); await flush(); };
  pick("B", t.defOf({ exits: [{ type: "volumetric", value: 40 }] }));
  pick("C", t.defOf());
  assert.equal(hint(t.grind), "RESERVED", "A -> B -> C loading");
  gates.C();
  await settle();
  assert.equal(hint(t.grind), "Yield 36 g", "C answered");
  gates.B();
  await settle();
  assert.equal(hint(t.grind), "Yield 36 g", "late answer for B is dropped");
  // And the other order: B answers first, C (no row) decides.
  t = await tile();
  t.h.callWS = async (msg) => {
    if (msg.type === "coffee_assistant/recipes") return JSON.parse(JSON.stringify(t.h.list));
    await new Promise((r) => { gates[msg.label] = r; });
    return answers[msg.label];
  };
  pick("B", t.defOf({ exits: [{ type: "volumetric", value: 40 }] }));
  pick("C", t.defOf({ manual: true }));
  gates.B();
  await settle();
  assert.equal(hint(t.grind), "RESERVED", "stale B answered first: C still loading, placeholder");
  gates.C();
  await settle();
  assert.equal(hint(t.grind), "", "C decides");

  // The hold times out, then the answer comes late: the new profile's value shows.
  t = await tile();
  t.h.states = { ...t.h.states, [DOSE]: { ...t.h.states[DOSE], state: "16" } };
  t.push();
  Preview.HOLD_MS = 30;
  try {
    release = t.switchTo("Turbo", t.defOf(TURBO));
    await sleep(80);
    assert.equal(hint(t.grind), "", "time limit over");
    await release();
    assert.equal(hint(t.grind), "Yield 48 g", "late answer: the new profile's value");
  } finally {
    Preview.HOLD_MS = holdMs;
  }

  // Two previews of one station, one leaves while loading: the other keeps
  // deciding; the one that left never brings the old value back.
  t = await tile();
  const second = await mount(t.h, Preview);
  live.push(second);
  t.push();
  second.hass = t.h;
  assert.equal(hint(t.grind), "Yield 36 g", "two previews");
  release = t.switchTo("C", t.defOf({ manual: true }));
  second.hass = t.h;
  assert.equal(hint(t.grind), "RESERVED", "loading");
  t.preview.disconnectedCallback();
  assert.equal(hint(t.grind), "RESERVED", "one left while loading: the other still reserves");
  await release();
  assert.equal(hint(t.grind), "", "the other preview decides, no old value from the one that left");

  // Espresso -> pour-over -> espresso: no held value from before the pour-over.
  t = await tile();
  choose(t.h, ONE, { recipe: R_ONE });
  t.h.states = { ...t.h.states };
  t.push();
  await flush();
  await flush();
  assert.equal(hint(t.grind), "Final water 270 g · Target time 2:00–2:30", "pour-over");
  release = t.switchTo("Standard", t.defOf());
  choose(t.h, null, { recipe: ESP });
  t.h.states = { ...t.h.states };
  t.push();
  assert.equal(hint(t.grind), "", "back to espresso, loading: nothing held from before the pour-over");
  await release();
  assert.equal(hint(t.grind), "Yield 36 g", "espresso again");
  for (const old of live.splice(0)) old.disconnectedCallback();
  scenarios++;
}

console.log(`card pourover: ${scenarios} scenarios OK`);
