// Node-only test of the recipe select tile feature (0.9.0, decision 0055,
// variant A): registration, the recipe select of the same scale (two
// scales, none), Home Assistant's select-options feature hosted for it, the
// startup sequence (unknown -> a recipe -> modified -> unavailable), the
// "modified" badge, the ⋮ menu (save, save as new recipe…, discard, rename…,
// delete… - only delete asks), the "save as new recipe" dialog with the
// values taken over, errors kept in the dialog, the marked controls in the
// profile preview and the bean select, the brew card's recipe chip, German.
// Run: node tests/card_recipe_select_test.mjs (also run by test_card.py)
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
      addEventListener: (type, fn) => { (this.shadowListeners ||= {})[type] = fn; },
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
      if (hass.wsFail) throw new Error("ws down");
      return hass.list || LIST;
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
const btn = (el) => el._inner.innerHTML;
const dialog = (el) => el._dlg.innerHTML;

// 1. Registration: for this integration's profile select only, translated
//    name, no editor.
{
  const reg = window.customCardFeatures.find((f) => f.type === "coffee-assistant-recipe-select");
  assert.ok(reg, "registered");
  assert.equal(reg.name, "Coffee Assistant recipe");
  assert.equal(reg.configurable, false);
  const hass = makeHass();
  assert.equal(reg.isSupported(hass, { entity_id: PROFILE_A }), true);
  assert.equal(reg.isSupported(hass, { entity_id: BEAN_A }), false);
  assert.equal(reg.isSupported(hass, { entity_id: RECIPE_A }), false);
  assert.equal(Feature.getStubConfig().type, "custom:coffee-assistant-recipe-select");
  scenarios++;
}

// 2. The recipe select of the same scale (device), never another scale's
//    or another integration's; none: hidden, no row of its own.
{
  const hass = makeHass();
  assert.equal(findRecipeSelect(hass, { entity_id: PROFILE_A }), RECIPE_A);
  assert.equal(findRecipeSelect(hass, { entity_id: PROFILE_B }), RECIPE_B);
  const el = mount(hass);
  assert.equal(el.style.display, "flex");
  // 1.2.0a6: row 1 is the recipe button (no hosted select-options feature).
  assert.equal(el._recipe, RECIPE_A);
  assert.equal(native(el).className, "recipe");
  assert.match(native(el).innerHTML, /<button class="rbtn" type="button" data-action="pick-open" aria-haspopup="dialog" aria-expanded="false">/);
  assert.equal(el.shadowRoot.children.some((c) => c instanceof FakeSelectOptions), false);
  const elB = mount(hass, { entity_id: PROFILE_B });
  assert.equal(elB._recipe, RECIPE_B);
  const none = mount(makeHass({ withRecipeA: false }));
  assert.equal(none.style.display, "none");
  assert.equal(none.shadowRoot.children.length, 0);
  scenarios++;
}

// 3. Startup sequence: unknown (HA starting) -> the recipe -> modified ->
//    unavailable. Badge only when modified; ⋮ disabled while there is no
//    state to act on.
{
  const hass = makeHass({ recipe: recipeState("unknown") });
  const el = mount(hass);
  assert.doesNotMatch(btn(el), /data-role="modified"/);
  assert.match(bar(el), /class="more"[^>]* disabled/);
  hass.states[RECIPE_A] = recipeState("Morgen-Espresso");
  el.hass = { ...hass };
  assert.doesNotMatch(btn(el), /data-role="modified"/);
  assert.doesNotMatch(bar(el), /class="more"[^>]* disabled/);
  hass.states[RECIPE_A] = recipeState("Morgen-Espresso", { modified: true, modified_fields: ["ratio"] });
  el.hass = { ...hass };
  assert.match(btn(el), /<span class="badge" data-role="modified"[^>]*>modified<\/span>/);
  assert.doesNotMatch(bar(el), /data-role="modified"/, "the badge is in the button, not over the chevron");
  hass.states[RECIPE_A] = recipeState("unavailable");
  el.hass = { ...hass };
  assert.doesNotMatch(btn(el), /data-role="modified"/);
  assert.match(bar(el), /class="more"[^>]* disabled/);
  // The same state again: no new markup.
  const before = el._bar.innerHTML;
  el._bar.innerHTML = "sentinel";
  el.hass = { ...hass };
  assert.equal(el._bar.innerHTML, "sentinel");
  el._bar.innerHTML = before;
  scenarios++;
}

// 4. Menu entries per state: without a recipe only "save as new"; discard
//    only when modified; delete is the danger entry.
{
  assert.deepEqual(recipeMenu(recipeState("none")).items, {
    save: false, save_new: true, discard: false, rename: false, delete: false,
  });
  assert.deepEqual(recipeMenu(recipeState("Morgen-Espresso")).items, {
    save: true, save_new: true, discard: false, rename: true, delete: true,
  });
  const mod = recipeMenu(recipeState("Morgen-Espresso", { modified: true }));
  assert.equal(mod.items.discard, true);
  assert.equal(mod.id, "R1");
  assert.equal(recipeMenu(recipeState("unavailable")).items.save_new, false);
  assert.equal(recipeMenu(null).available, false);
  const el = mount(makeHass({ recipe: recipeState("none") }));
  el._menuOpen = true;
  el._barHtml = null;
  el._renderBar();
  const html = bar(el);
  // Without the Popover API (Node here, Safari < 17): a modal dialog.
  assert.match(html, /<dialog class="menu menu-dialog"><div class="menu-items" role="menu"/);
  assert.doesNotMatch(html, /popover=/);
  assert.match(html, /data-action="save" disabled/);
  assert.doesNotMatch(html, /data-action="save_new" disabled/);
  assert.match(html, /class="item danger"[^>]*data-action="delete" disabled/);
  for (const label of ["Save", "Save as new recipe…", "Discard changes", "Rename…", "Delete…"]) {
    assert.ok(html.includes(`</svg>${label}</button>`), label);
  }
  scenarios++;
}

// 5. Save and discard act at once (no confirmation): save_recipe with the
//    scale's config entry (from the websocket list), discard = choosing
//    the chosen recipe again. Disabled entries call nothing.
{
  const hass = makeHass({ recipe: recipeState("Morgen-Espresso", { modified: true, modified_fields: ["ratio"] }) });
  const el = mount(hass);
  await el._action("save");
  assert.deepEqual(hass.ws[0], { type: "coffee_assistant/recipes", entity_id: RECIPE_A, language: "en" });
  assert.deepEqual(hass.calls.at(-1), ["coffee_assistant", "save_recipe", { config_entry_id: ENTRY_A }]);
  assert.equal(el._dialog, null);
  await el._action("discard");
  assert.deepEqual(hass.calls.at(-1), ["select", "select_option", { entity_id: RECIPE_A, option: "Morgen-Espresso" }]);
  // A failed save: a toast, no dialog.
  hass.fail = "Boom";
  await el._action("save");
  assert.equal(el.events.at(-1).type, "hass-notification");
  assert.equal(el.events.at(-1).detail.message, "Boom");
  hass.fail = null;
  const n = hass.calls.length;
  const plain = mount(makeHass({ recipe: recipeState("none") }));
  await plain._action("save");
  await plain._action("discard");
  await plain._action("delete");
  assert.equal(plain._dialog, null);
  assert.equal(hass.calls.length, n);
  scenarios++;
}

// 6. "Save as new recipe": a dialog with the name (suggested) and the
//    values taken over - bean, profile, ratio, the profile's parameters
//    with their units; saving calls save_recipe with the name; an error
//    keeps the dialog open with the reason.
{
  const hass = makeHass({ recipe: recipeState("Morgen-Espresso", { modified: true }) });
  const el = mount(hass);
  await el._action("save_new");
  assert.equal(el._dialog.kind, "save_new");
  const html = dialog(el);
  assert.match(html, /<dialog class="dialog"/);
  assert.match(html, /<h2[^>]*>Save as new recipe<\/h2>/);
  // 1.0.0b5: "<bean> <profile>" (was: the chosen recipe's name + ratio).
  assert.match(html, /value="Pacandé Caicedonia Target time"/);
  const kv = [...html.matchAll(/<span class="k">([^<]*)<\/span><span class="v">([^<]*)<\/span>/g)].map((m) => [m[1], m[2]]);
  assert.deepEqual(kv, [
    ["Bean", "Pacandé Caicedonia"],
    ["Pump profile", "Target time"],
    ["Brew Ratio", "1 : 2.6"],
    ["Target time", "30 s"],
  ]);
  assert.doesNotMatch(html, /Floor|Pump minimum/);
  assert.match(html, /The card(&#39;|')s current settings are taken over/);
  assert.match(html, /The target time is also set as the Target shot time setting/);
  hass.fail = "A recipe “Morgen-Espresso 2.6” already exists.";
  await el._submit("Morgen-Espresso 2.6");
  assert.deepEqual(hass.calls.at(-1), ["coffee_assistant", "save_recipe", { name: "Morgen-Espresso 2.6", config_entry_id: ENTRY_A }]);
  assert.equal(el._dialog.kind, "save_new");
  assert.match(dialog(el), /<p class="error" role="alert">A recipe “Morgen-Espresso 2.6” already exists.<\/p>/);
  assert.match(dialog(el), /value="Morgen-Espresso 2.6"/); // what was typed stays
  hass.fail = null;
  await el._submit("  Abend  ");
  assert.deepEqual(hass.calls.at(-1), ["coffee_assistant", "save_recipe", { name: "Abend", config_entry_id: ENTRY_A }]);
  assert.equal(el._dialog, null);
  assert.equal(dialog(el), "");
  // Name suggestions (1.0.0b5): bean and profile as shown, numbered
  // " (2)" while taken (case-insensitive); without a bean only the
  // profile; an own profile by its label.
  assert.equal(suggestRecipeName(LIST.current, []), "Pacandé Caicedonia Target time");
  assert.equal(suggestRecipeName(LIST.current, ["pacandé caicedonia target time"]), "Pacandé Caicedonia Target time (2)");
  assert.equal(suggestRecipeName(LIST.current, ["Pacandé Caicedonia Target time", "Pacandé Caicedonia Target time (2)"]), "Pacandé Caicedonia Target time (3)");
  assert.equal(suggestRecipeName({ ...LIST.current, bean_name: null, ratio: 0 }, []), "Target time");
  assert.equal(suggestRecipeName({ ...LIST.current, profile_name: "Zielzeit" }, []), "Pacandé Caicedonia Zielzeit");
  assert.equal(suggestRecipeName({ bean_name: null, profile_name: null }, []), "");
  // 1.0.0b3: a profile that ends the shot by itself has no ratio (null):
  // no Brew Ratio row; its exit is listed as a parameter; the suggested
  // name has no ratio.
  const stopCurrent = {
    ...LIST.current, profile: "u1", profile_name: "Blooming Ratio", ratio: null,
    params: { p_flow_exit1: 2.7 },
  };
  const info = { p_flow_exit1: { phase: "Flow", field: "target", type: "ratio" } };
  const vals = [...el._valuesHtml(stopCurrent, {}, info).matchAll(/<span class="k">([^<]*)<\/span><span class="v">([^<]*)<\/span>/g)].map((m) => m[1]);
  assert.equal(vals.length, 3, vals.join(" | "));
  assert.ok(!vals.includes("Brew Ratio"), vals.join(" | "));
  assert.equal(suggestRecipeName(stopCurrent, []), "Pacandé Caicedonia Blooming Ratio");
  scenarios++;
}

// 7. Rename: the name prefilled, rename_recipe by id. Delete: the only
//    entry that asks; cancel calls nothing.
{
  const hass = makeHass();
  const el = mount(hass);
  await el._action("rename");
  assert.match(dialog(el), /Rename recipe/);
  assert.match(dialog(el), /value="Morgen-Espresso"/);
  await el._submit("Weekend");
  assert.deepEqual(hass.calls.at(-1), ["coffee_assistant", "rename_recipe", { recipe: "R1", name: "Weekend", config_entry_id: ENTRY_A }]);
  const n = hass.calls.length;
  await el._action("delete");
  assert.equal(el._dialog.kind, "delete");
  assert.match(dialog(el), /Delete the recipe “Morgen-Espresso”\?/);
  assert.match(dialog(el), /class="filled-btn danger" data-action="ok"/);
  el._closeDialog();
  assert.equal(hass.calls.length, n);
  await el._action("delete");
  await el._submit(undefined);
  assert.deepEqual(hass.calls.at(-1), ["coffee_assistant", "delete_recipe", { recipe: "R1", config_entry_id: ENTRY_A }]);
  scenarios++;
}

// 8. Marked controls: the profile preview's rows (ratio, target time) and
//    the bean select, from the recipe select's modified_fields; nothing
//    without a recipe select.
{
  const hass = makeHass({ recipe: recipeState("Morgen-Espresso", { modified: true, modified_fields: ["bean", "ratio"] }) });
  assert.deepEqual([...recipeModified(hass, { entity_id: PROFILE_A })], ["bean", "ratio"]);
  assert.deepEqual([...recipeModified(hass, { entity_id: PROFILE_B })], []);
  const p = new Preview();
  p.setConfig({ type: "custom:coffee-assistant-profile-preview" });
  p._hass = hass;
  p._context = { entity_id: PROFILE_A };
  p._def = {
    profile: { label: "target_time", throttle: "target_time", phases: [{ duration: 120, power: 100, targets: [] }] },
    pump_min: 0, target_time_entity: TIME_A, ratio_entity: RATIO_A,
  };
  p._render();
  let html = p.shadowRoot.innerHTML;
  assert.match(html, /class="row modified" data-role="ratio-row"/);
  assert.match(html, /class="row" data-role="main-row"/);
  hass.states[RECIPE_A] = recipeState("Morgen-Espresso", { modified: true, modified_fields: ["target_shot_time"] });
  p._render();
  html = p.shadowRoot.innerHTML;
  assert.match(html, /class="row modified" data-role="main-row"/);
  assert.match(html, /class="row" data-role="ratio-row"/);
  assert.match(html, /\.row\.modified \.number \{ outline: 1px solid var\(--ha-color-on-warning-quiet, var\(--warning-color\)\)/);
  // The bean select: outlined while the bean differs.
  hass.states[RECIPE_A] = recipeState("Morgen-Espresso", { modified: true, modified_fields: ["bean"] });
  const b = new BeanSelect();
  b.setConfig(BeanSelect.getStubConfig());
  b.hass = hass;
  b.context = { entity_id: PROFILE_A };
  const inner = b.shadowRoot.children[0];
  assert.equal(inner.style.outline, "1px solid var(--ha-color-on-warning-quiet, var(--warning-color))");
  hass.states[RECIPE_A] = recipeState("Morgen-Espresso");
  b.hass = { ...hass };
  assert.equal(inner.style.outline, "");
  scenarios++;
}

// 9. Brew card: a stored brew's recipe as a chip next to the title; none
//    for brews without one.
{
  const card = new Card();
  const cls = () => {
    const set = new Set(["hidden"]);
    return { add: (c) => set.add(c), remove: (c) => set.delete(c), toggle: (c, on) => (on ? set.add(c) : set.delete(c)), contains: (c) => set.has(c) };
  };
  card._hass = { language: "en" };
  card._els = { recipeChip: { classList: cls(), title: "" }, recipeChipText: { textContent: "" } };
  card._renderRecipeChip({ recipe: "Morgen-Espresso" });
  assert.equal(card._els.recipeChip.classList.contains("hidden"), false);
  assert.equal(card._els.recipeChipText.textContent, "Morgen-Espresso");
  assert.equal(card._els.recipeChip.title, "Recipe of this brew: Morgen-Espresso");
  card._renderRecipeChip({ recipe: "Morgen-Espresso", recipe_modified: true });
  assert.match(card._els.recipeChip.title, /changed from the recipe/);
  // F1-11 (D133): a pour-over brew without a recipe: the profile symbol and
  // its own tooltip; with a recipe the recipe symbol and tooltip again.
  const path = { d: "", setAttribute(k, v) { this.d = v; } };
  card._els.recipeChipPath = path;
  card._renderRecipeChip({ recipe: "Morgen-Espresso" });
  const recipeIcon = path.d;
  assert.ok(recipeIcon);
  card._renderRecipeChip({ recipe: null, method: "pourover", profile_name: "One and Done" });
  assert.equal(card._els.recipeChipText.textContent, "One and Done");
  assert.equal(card._els.recipeChip.title, "Brew profile of this brew: One and Done");
  assert.notEqual(path.d, recipeIcon, "the profile symbol");
  card._hass = { language: "de" };
  card._renderRecipeChip({ recipe: null, method: "pourover", profile_name: "One and Done" });
  assert.equal(card._els.recipeChip.title, "Brühprofil dieses Bezugs: One and Done");
  card._renderRecipeChip({ recipe: "Filter", method: "pourover", profile_name: "One and Done" });
  assert.equal(card._els.recipeChip.title, "Rezept dieses Bezugs: Filter");
  assert.equal(path.d, recipeIcon, "with a recipe: the recipe symbol");
  card._hass = { language: "en" };
  card._renderRecipeChip({ recipe: null });
  assert.equal(card._els.recipeChip.classList.contains("hidden"), true);
  card._renderRecipeChip({});
  assert.equal(card._els.recipeChip.classList.contains("hidden"), true);
  scenarios++;
}

// 10. German.
{
  const hass = makeHass({ language: "de", recipe: recipeState("Morgen-Espresso", { modified: true }) });
  const el = mount(hass);
  assert.match(btn(el), />geändert<\/span>/);
  el._menuOpen = true;
  el._barHtml = null;
  el._renderBar();
  for (const label of ["Speichern", "Als neues Rezept …", "Änderungen verwerfen", "Umbenennen …", "Löschen …"]) {
    assert.ok(bar(el).includes(`</svg>${label}</button>`), label);
  }
  await el._action("save_new");
  const html = dialog(el);
  assert.match(html, /Als neues Rezept speichern/);
  assert.match(html, /<span class="k">Bohne<\/span>/);
  assert.match(html, /<span class="k">Zielzeit<\/span><span class="v">30 s<\/span>/);
  assert.doesNotMatch(html, /Untergrenze|Fördergrenze/);
  assert.match(html, /Übernommen wird der aktuelle Stand der Karte/);
  assert.match(html, /Die Zielzeit wird auch als Einstellung Zielzeit gesetzt/);
  assert.deepEqual(hass.ws.at(-1).language, "de");
  scenarios++;
}

// 10b. The target time note only when a target shot time is taken over.
{
  const hass = makeHass();
  hass.callWS = async (msg) => ({
    ...LIST,
    current: { ...LIST.current, profile: "standard", profile_name: "Standard", params: { standard_pump_power: 100 } },
  });
  const el = mount(hass);
  await el._action("save_new");
  assert.match(dialog(el), /The card(&#39;|')s current settings are taken over/);
  assert.doesNotMatch(dialog(el), /Target shot time setting/);
  scenarios++;
}

// 10d. K2: an own profile's stop exit that the tile shows as "Target" is
//      called "Ziel" in the dialog as well; another exit keeps its field name.
{
  const hass = makeHass();
  hass.callWS = async (msg) => {
    if (msg.type === "coffee_assistant/profile") {
      return {
        auto_stop_target: true,
        profile: { phases: [{ targets: [{ type: "volumetric", operator: "gte", value: 36 }] }], stop_exits: [{ type: "volumetric", value: 36 }] },
        param_details: [{ key: "own_x0", stop: true }, { key: "own_x1", stop: false }],
      };
    }
    return {
      ...LIST,
      current: { ...LIST.current, profile: "own", profile_name: "Own", params: { own_x0: 36, own_x1: 1.5 } },
      param_info: { own: {
        own_x0: { phase: "Main", field: "target", target_type: "volumetric" },
        own_x1: { phase: "Main", field: "target", target_type: "flow" },
      } },
    };
  };
  const el = mount(hass);
  await el._action("save_new");
  assert.match(dialog(el), /<span class="k">Main · Target<\/span><span class="v">36 g<\/span>/);
  assert.match(dialog(el), /<span class="k">Main · Exit flow<\/span>/);
  scenarios++;
}

// 10c. Device finding (0.9.0b2): the name input's fill comes from the
//      text colour (contrast in any theme), never from --input-fill-color
//      (HA's light default where a dark theme does not set it); the dialog
//      surface is opaque.
{
  const css = Feature.styles;
  const input = css.match(/\.field input \{([^}]*)\}/)[1];
  assert.doesNotMatch(input, /--input-fill-color|--mdc-text-field/);
  assert.match(input, /background: color-mix\(in srgb, var\(--primary-text-color\) 8%, transparent\)/);
  assert.match(input, /color: var\(--primary-text-color\)/);
  const dlg = css.match(/\.dialog \{([^}]*)\}/)[1];
  assert.match(dlg, /background-color: var\(--primary-background-color\)/);
  const src = await import("node:fs").then((fs) => fs.readFileSync(CARD, "utf8"));
  assert.doesNotMatch(src, /--input-fill-color/);
  scenarios++;
}

// 11. F4: a dialog cancelled while its call runs stays closed (no stray
//     dialog when the call fails or succeeds later); another dialog opened
//     meanwhile is left alone.
{
  const hass = makeHass();
  let reject;
  hass.callService = (domain, service, data) => {
    hass.calls.push([domain, service, data]);
    return new Promise((_res, rej) => { reject = rej; });
  };
  const el = mount(hass);
  await el._action("delete");
  const pending = el._submit(undefined);
  await flush();
  el._closeDialog();
  assert.equal(el._dialog, null);
  reject(new Error("Boom"));
  await pending;
  assert.equal(el._dialog, null);
  assert.equal(dialog(el), "");
  // Success after cancel + a new dialog: the new one stays.
  let resolve;
  hass.callService = () => new Promise((res) => { resolve = res; });
  await el._action("delete");
  const p2 = el._submit(undefined);
  await flush();
  el._closeDialog();
  await el._action("rename");
  resolve();
  await p2;
  assert.equal(el._dialog.kind, "rename");
  scenarios++;
}

// 12. F5: detached with an open menu and dialog: both are gone when it is
//     attached again.
{
  const el = mount(makeHass({ recipe: recipeState("Morgen-Espresso", { modified: true }) }));
  el._menuOpen = true;
  el._barHtml = null;
  el._renderBar();
  await el._action("rename");
  el.disconnectedCallback();
  assert.equal(el._menuOpen, false);
  assert.equal(el._dialog, null);
  assert.equal(dialog(el), "");
  el.connectedCallback();
  el.hass = makeHass({ recipe: recipeState("Morgen-Espresso", { modified: true }) });
  assert.doesNotMatch(bar(el), /<dialog class="menu[^>]* open/);
  assert.match(bar(el), /aria-expanded="false"/);
  scenarios++;
}

// 13. F6: with the Popover API a popover (not a dialog); a page scroll
//     closes an open menu.
{
  HTMLElement.prototype.showPopover = function showPopover() {};
  try {
    const el = mount(makeHass());
    el._menuOpen = true;
    el._barHtml = null;
    el._renderBar();
    assert.match(bar(el), /<div class="menu" popover="auto"><div class="menu-items" role="menu"/);
    assert.doesNotMatch(bar(el), /<dialog class="menu/);
    // The ⋮ button moves (any scroll area scrolled): the menu closes on
    // the next frame; while it stays, the check goes on.
    const frames = [];
    globalThis.requestAnimationFrame = (fn) => frames.push(fn);
    const pos = { top: 10, left: 400, bottom: 52, right: 442 };
    const btn = { getBoundingClientRect: () => ({ ...pos }) };
    el._watchAnchor(btn);
    assert.equal(frames.length, 1);
    frames.shift()();
    assert.equal(el._menuOpen, true);
    assert.equal(frames.length, 1);
    pos.top = 60;
    frames.shift()();
    assert.equal(el._menuOpen, false);
    assert.equal(frames.length, 0);
    assert.doesNotMatch(bar(el), /aria-expanded="true"/);
  } finally {
    delete HTMLElement.prototype.showPopover;
    globalThis.requestAnimationFrame = () => 1;
  }
  scenarios++;
}

// 14. N1: an empty name is refused in the card (it would mean "overwrite
//     the chosen recipe" to the service), for save as new and rename.
{
  const hass = makeHass();
  const el = mount(hass);
  for (const action of ["save_new", "rename"]) {
    await el._action(action);
    const n = hass.calls.length;
    await el._submit("   ");
    assert.equal(hass.calls.length, n, action);
    assert.equal(el._dialog.kind, action);
    assert.match(dialog(el), /<p class="error" role="alert">Enter a name<\/p>/);
    el._closeDialog();
  }
  const de = mount(makeHass({ language: "de" }));
  await de._action("rename");
  await de._submit("");
  assert.match(dialog(de), />Namen eingeben</);
  scenarios++;
}

// 15. Fallback menu dialog: a click inside the items' box is no backdrop
//     click (also on their padding); outside it closes the menu.
{
  const el = mount(makeHass());
  el._menuOpen = true;
  const listeners = {};
  const box = { getBoundingClientRect: () => ({ left: 100, right: 300, top: 100, bottom: 400 }) };
  const menu = {
    localName: "dialog", open: false,
    addEventListener: (t, fn) => { listeners[t] = fn; },
    querySelector: () => box,
    showModal() { this.open = true; },
    close() { this.open = false; },
  };
  el._q = (_root, sel) => (sel === ".menu" ? menu : null);
  el._showMenu();
  assert.equal(menu.open, true);
  listeners.click({ target: menu, clientX: 103, clientY: 102 }); // padding area
  assert.equal(menu.open, true);
  assert.equal(el._menuOpen, true);
  listeners.click({ target: menu, clientX: 20, clientY: 20 }); // backdrop
  assert.equal(menu.open, false);
  assert.equal(el._menuOpen, false);
  scenarios++;
}

// ---------------------------------------------------------------------
// 1.2.0a6 (decision 0079): the recipe button and the picker dialog.
// Data: the scale's real recipes and brews (snapshot 2026-12-07), with the
// websocket's `uses` / `last_used`; "now" is 7 Dec 2026, 10:50 (local).
const NOW = new Date(2026, 11, 7, 10, 50);
const at = (d, h, m) => new Date(2026, 11, d, h, m).toISOString();
const rec = (id, name, bean, extra = {}) => ({
  id, name, bean: bean ? bean[0] : null, bean_name: bean ? bean[1] : null,
  method: "espresso", grind: 8, dose: 17, uses: 0, last_used: null, params: {}, ...extra,
});
const CAI = ["B-CAI", "Pacandé Caicedonia"];
const PIT = ["B-PIT", "Pacandé El Pital"];
const TRES = ["B-TRES", "19grams Tres Potros"];
const SOL = ["B-SOL", "Del Sol"];
const PICK_LIST = {
  entry_id: ENTRY_A,
  grind_config: { step: 1 },
  dose_config: { step: 0.5 },
  active: "r-pit-soup",
  recipes: [
    rec("r-cai-am", "Pacandé Caicedonia Americano", CAI, { dose: null }),
    rec("r-pit-am", "Pacandé El Pital Americano", PIT, { uses: 4, last_used: at(7, 8, 25) }),
    rec("r-tres-am", "19grams Tres Potros Americano", TRES, { uses: 1, last_used: at(6, 9, 11) }),
    rec("r-aero", "Aero Press", null, { method: "pourover", grind: 35, dose: 11 }),
    rec("r-sol", "Del Sol One and Done", SOL, { method: "pourover", grind: 75, dose: 15, uses: 2, last_used: at(6, 15, 51) }),
    rec("r-nairo-od", "Nairo One and Done", null, { method: "pourover", grind: 75, dose: 15, uses: 2, last_used: at(4, 10, 30) }),
    rec("r-pit-soup", "Pacandé El Pital Soup", PIT, { grind: 18, dose: 16, uses: 8, last_used: at(6, 8, 10) }),
    rec("r-cai-slow", "Pacandé Caicedonia Slow soup", CAI, { grind: 17, dose: 16, uses: 2, last_used: at(7, 9, 11) }),
    rec("r-nairo-soup", "Nairo Soup", null, { grind: 18, dose: 16, uses: 1, last_used: at(5, 11, 19) }),
    rec("r-tres-slow", "19grams Tres Potros Slow soup", TRES, { grind: 18, dose: 17 }),
    // no bean in the list although the recipe names one (the bean is gone)
    rec("r-ghost", "Soup 10", ["B-GONE", null]),
    rec("r-soup2", "Soup 2", null),
    // a list from an integration without `uses` / `last_used`
    { id: "r-old", name: "Kenya Filter", bean: "B-KEN", bean_name: "Kenya", method: "espresso", grind: null, dose: 18 },
  ],
};
const WORDS = { today: "today {time}", yesterday: "yesterday", days_ago: "{n} days ago", never: "never" };
const WORDS_DE = { today: "heute {time}", yesterday: "gestern", days_ago: "vor {n} Tagen", never: "noch nie" };
const { recipeShortName, foldText, pickerModel, formatLastUsed, recipeValuesLine } = Card.math;
const ALL = { query: "", method: "all", bean: "all" };
const names = (groups) => groups.map((g) => [g.name, g.items.map((i) => i.short)]);

const row = (html, id) => (new RegExp(`<button class="prow[^"]*" type="button" data-action="pick" data-id="${id}"[\\s\\S]*?</button>`).exec(html) || [""])[0];

// 16. The short name: the recipe's name without its leading bean name and
//     a space (case does not matter); else the whole name.
{
  assert.equal(recipeShortName("Pacandé Caicedonia Americano", "Pacandé Caicedonia"), "Americano");
  assert.equal(recipeShortName("pacandé caicedonia Slow soup", "Pacandé Caicedonia"), "Slow soup");
  assert.equal(recipeShortName("Nairo Soup", "Pacandé El Pital"), "Nairo Soup");
  assert.equal(recipeShortName("Nairos Soup", "Nairo"), "Nairos Soup", "the bean must be followed by a space");
  assert.equal(recipeShortName("Pacandé Caicedonia", "Pacandé Caicedonia"), "Pacandé Caicedonia", "nothing would be left");
  assert.equal(recipeShortName("Pacandé Caicedonia ", "Pacandé Caicedonia"), "Pacandé Caicedonia ");
  assert.equal(recipeShortName("Aero Press", null), "Aero Press");
  assert.equal(foldText("Pacandé ÄÖ"), "pacande ao");
  scenarios++;
}

// 17. Grouping and sorting: beans alphabetical (digits as numbers), "No
//     bean" last (a recipe without a bean or with one that is gone), the
//     recipes of a group alphabetical by short name, numbers as numbers.
{
  const m = pickerModel(PICK_LIST.recipes, ALL, "en");
  assert.deepEqual(names(m.groups), [
    ["19grams Tres Potros", ["Americano", "Slow soup"]],
    ["Del Sol", ["One and Done"]],
    ["Kenya", ["Filter"]],
    ["Pacandé Caicedonia", ["Americano", "Slow soup"]],
    ["Pacandé El Pital", ["Americano", "Soup"]],
    ["", ["Aero Press", "Nairo One and Done", "Nairo Soup", "Soup 2", "Soup 10"]],
  ]);
  assert.equal(m.groups.at(-1).key, "__no_bean__");
  assert.deepEqual(m.chips.map((c) => c.name), ["19grams Tres Potros", "Del Sol", "Kenya", "Pacandé Caicedonia", "Pacandé El Pital"]);
  assert.equal(m.hasNoBean, true);
  assert.equal(m.empty, false);
  // Without a recipe lacking a bean: no "No bean" chip. Not a list: empty.
  assert.equal(pickerModel(PICK_LIST.recipes.slice(0, 2), ALL, "en").hasNoBean, false);
  assert.equal(pickerModel(null, ALL, "en").empty, true);
  // The bean order follows the language of the card (ä with a, not at the end).
  const de = pickerModel([rec("1", "Zebra", ["z", "Zebra"]), rec("2", "x", ["a", "Älpler"]), rec("3", "x", ["b", "Bohne"])], ALL, "de");
  assert.deepEqual(de.chips.map((c) => c.name), ["Älpler", "Bohne", "Zebra"]);
  scenarios++;
}

// 17b. A filter on a hidden or vanished chip counts as "all" (N1 fix): one method only,
//      one bean group only, or a bean / method that is not in the loaded list.
{
  const esp = (id, bean) => rec(id, `R${id}`, bean);
  const one = [esp("1", ["a", "A"]), esp("2", ["b", "B"])];
  const m1 = pickerModel(one, { ...ALL, method: "pourover" }, "en");
  assert.equal(m1.method, "all");
  assert.equal(m1.empty, false);
  assert.equal(pickerModel(one, { ...ALL, bean: "gone" }, "en").empty, false);
  assert.equal(pickerModel(one, { ...ALL, bean: "gone" }, "en").bean, "all");
  const single = [esp("1", ["a", "A"])];
  assert.equal(pickerModel(single, { ...ALL, bean: "a" }, "en").bean, "all", "no bean chip row: no filter");
  assert.equal(pickerModel(single, { ...ALL, bean: "__no_bean__" }, "en").empty, false);
  // Still valid filters stay.
  const mixed = [esp("1", ["a", "A"]), rec("2", "R2", ["b", "B"], { method: "pourover" })];
  const m2 = pickerModel(mixed, { ...ALL, method: "pourover", bean: "b" }, "en");
  assert.deepEqual([m2.method, m2.bean, m2.empty], ["pourover", "b", false]);
  scenarios++;
}

// 18. Search: recipe and bean name, accents and case do not matter, every
//     word must match; filters: method, bean, "No bean".
{
  const hit = (query, filter = {}) => pickerModel(PICK_LIST.recipes, { ...ALL, ...filter, query }, "en")
    .groups.flatMap((g) => g.items.map((i) => i.recipe.id));
  assert.deepEqual(hit("pacande").sort(), ["r-cai-am", "r-cai-slow", "r-pit-am", "r-pit-soup"]);
  assert.deepEqual(hit("PACANDÉ el pital").sort(), ["r-pit-am", "r-pit-soup"]);
  assert.deepEqual(hit("kenya"), ["r-old"], "the bean name finds a recipe whose name lacks it");
  assert.deepEqual(hit("tres soup"), ["r-tres-slow"], "all words must match");
  assert.deepEqual(hit("  ").sort(), PICK_LIST.recipes.map((r) => r.id).sort(), "blank = no search");
  assert.deepEqual(hit("", { method: "pourover" }).sort(), ["r-aero", "r-nairo-od", "r-sol"]);
  assert.equal(hit("", { method: "espresso" }).includes("r-aero"), false);
  assert.equal(hit("", { method: "espresso" }).includes("r-sol"), false);
  assert.deepEqual(hit("", { bean: "B-PIT" }).sort(), ["r-pit-am", "r-pit-soup"]);
  assert.deepEqual(hit("", { bean: "__no_bean__" }).sort(), ["r-aero", "r-ghost", "r-nairo-od", "r-nairo-soup", "r-soup2"]);
  assert.deepEqual(hit("soup", { bean: "B-PIT" }), ["r-pit-soup"]);
  assert.deepEqual(hit("nothing like it"), []);
  assert.equal(pickerModel(PICK_LIST.recipes, { ...ALL, query: "nothing like it" }, "en").empty, true);
  scenarios++;
}

// 19. "Recently used": up to three, latest first, only recipes with a last
//     use, only without search and filters (and absent without any brew).
{
  const m = pickerModel(PICK_LIST.recipes, ALL, "en");
  assert.deepEqual(m.recent.map((r) => r.recipe.id), ["r-cai-slow", "r-pit-am", "r-sol"]);
  assert.equal(m.recent[0].short, "Slow soup");
  assert.equal(m.recent[0].beanName, "Pacandé Caicedonia");
  for (const f of [{ query: "soup" }, { method: "espresso" }, { bean: "B-PIT" }]) {
    assert.deepEqual(pickerModel(PICK_LIST.recipes, { ...ALL, ...f }, "en").recent, [], JSON.stringify(f));
  }
  const none = pickerModel(PICK_LIST.recipes.map((r) => ({ ...r, last_used: null, uses: 0 })), ALL, "en");
  assert.deepEqual(none.recent, []);
  assert.equal(none.empty, false);
  scenarios++;
}

// 20. Time formats (the day counts in the local time zone), German and English.
{
  const f = (iso, w = WORDS, l = "en") => formatLastUsed(iso, NOW, l, w);
  assert.equal(f(at(7, 8, 25)), "today 08:25");
  assert.equal(f(at(7, 8, 25), WORDS_DE, "de"), "heute 08:25");
  assert.equal(f(at(7, 0, 5)), "today 00:05");
  assert.equal(f(at(6, 23, 59)), "yesterday");
  assert.equal(f(at(6, 23, 59), WORDS_DE, "de"), "gestern");
  assert.equal(f(at(5, 12, 0)), "2 days ago");
  assert.equal(f(at(4, 10, 30), WORDS_DE, "de"), "vor 3 Tagen");
  assert.equal(f(at(1, 8, 0), WORDS_DE, "de"), "vor 6 Tagen");
  assert.equal(f(new Date(2026, 10, 30, 9, 0).toISOString(), WORDS_DE, "de"), "30.11.", "7 days: the date");
  assert.equal(f(new Date(2026, 10, 28, 9, 0).toISOString(), WORDS_DE, "de"), "28.11.");
  assert.equal(f(new Date(2026, 10, 28, 9, 0).toISOString()), "11/28");
  // The backend's real format (microseconds, offset; tests/test_recipe_usage.py).
  assert.equal(f("2026-11-05T07:02:31.500000+00:00"), "11/05");
  assert.equal(f(null), "never");
  assert.equal(f(undefined, WORDS_DE, "de"), "noch nie");
  assert.equal(f("not a time"), "never");
  assert.equal(f(at(8, 7, 0)), "today 07:00", "a time after now (clock skew) is today");
  scenarios++;
}

// 21. The values line: number formats as the tile's rows; "–" for a value
//     the recipe does not have.
{
  const words = { dose: "Dose", grind: "Grind setting" };
  assert.equal(recipeValuesLine({ dose: 17, grind: 18 }, { step: 1 }, { step: 0.5 }, "en", words), "Dose 17.0 g · Grind setting 18");
  assert.equal(recipeValuesLine({ dose: 16.5, grind: 17.5 }, { step: 0.5 }, { step: 0.5 }, "de", { dose: "Dosis", grind: "Mahlgrad" }), "Dosis 16,5 g · Mahlgrad 17,5");
  assert.equal(recipeValuesLine({ dose: null, grind: 8 }, { step: 1 }, null, "en", words), "Dose – · Grind setting 8");
  assert.equal(recipeValuesLine({ grind: null, dose: 11 }, null, null, "en", words), "Dose 11.0 g · Grind setting –");
  assert.equal(recipeValuesLine({}, null, null, "en", words), "Dose – · Grind setting –");
  scenarios++;
}

const PICK_RECIPES = ["none", ...PICK_LIST.recipes.map((r) => r.name)];
const pickHass = (name = "Pacandé El Pital Soup", id = "r-pit-soup", extra = {}, language = "de") => {
  const h = makeHass({
    language,
    recipe: name === "none"
      ? recipeState("none")
      : recipeState(name, { options: PICK_RECIPES, recipe_id: id, ...extra }),
  });
  h.list = PICK_LIST;
  return h;
};
const mountPick = async (hass) => {
  const el = mount(hass);
  el._now = () => NOW;
  await flush();
  return el;
};
const body = (el) => el._pickerBodyHtml();
const chips = (el) => el._pickerChipsHtml();
const click = async (el, action, data = {}) => {
  const target = { disabled: false, dataset: { action, ...data }, closest: () => target };
  await el._onClick({ target, stopPropagation() {} });
  await flush();
};

// 22. The recipe button: method icon, "Recipe · bean", the short name and
//     the values line; no recipe: "No recipe" without values; before the
//     list is there: the select's name and a reserved line (no stale
//     values); badge room; pour-over icon; German; unavailable: disabled.
{
  const hass = pickHass("Pacandé El Pital Soup", "r-pit-soup", {}, "en");
  const el = await mountPick(hass);
  let html = native(el).innerHTML;
  assert.match(html, /<span class="rtop">Recipe · Pacandé El Pital<\/span>/);
  assert.match(html, /<span class="rname">Soup<\/span>/);
  assert.match(html, /<span class="rvals"><span class="rpart">Dose 16\.0 g ·<\/span> <span class="rpart">Grind setting 18<\/span><\/span>/);
  assert.match(html, /stroke-width="1\.8"[^>]*><path d="M4 9h12v5a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5z"\/>/, "espresso cup");
  assert.match(html, /<svg class="rchev"/);
  assert.doesNotMatch(html, /disabled/);
  // The picker is not opened by drawing the button.
  assert.equal(el._picker, null);
  // German.
  const de = await mountPick(pickHass());
  assert.match(native(de).innerHTML, /<span class="rtop">Rezept · Pacandé El Pital<\/span>/);
  assert.match(native(de).innerHTML, /Dosis 16,0 g ·<\/span> <span class="rpart">Mahlgrad 18/);
  // Modified: the badge sits in the name line of the button.
  const mod = await mountPick(pickHass("Pacandé El Pital Soup", "r-pit-soup", { modified: true, modified_fields: ["ratio"] }));
  assert.match(native(mod).innerHTML, /class="rbtn mod"/);
  assert.match(native(mod).innerHTML, /<span class="rline"><span class="rname">Soup<\/span> <span class="badge" data-role="modified"/);
  assert.doesNotMatch(bar(mod), /data-role="modified"/);
  // A recipe without values: "–".
  const dash = await mountPick(pickHass("Pacandé Caicedonia Americano", "r-cai-am"));
  assert.match(native(dash).innerHTML, /Dosis – ·<\/span> <span class="rpart">Mahlgrad 8/);
  // Pour-over: the card's pour-over icon in the button only.
  const pour = await mountPick(pickHass("Aero Press", "r-aero"));
  assert.match(native(pour).innerHTML, /fill="none" stroke="currentColor" stroke-width="1\.8"[^>]*width="20" height="20"><path d="M5 6h14l-5 8h-4z"\/><path d="M10 14v2M14 14v2M7 20h10"\/>/);
  assert.doesNotMatch(native(pour).innerHTML + bar(pour), /M2,21H20V19/, "the filled cup is gone");
  assert.doesNotMatch(bar(pour), /pour-mark|M5 6h14l-5 8h-4z/, "1.4.4: no pour-over icon beside the button, the button has one");
  assert.match(native(pour).innerHTML, /class="rbadge pourover"/, "pour-over badge carries the class for its warning colour");
  assert.doesNotMatch(native(await mountPick(pickHass("Pacandé El Pital Soup", "r-pit-soup"))).innerHTML, /rbadge pourover/);
  assert.match(native(pour).innerHTML, /<span class="rtop">Recipe<\/span>|<span class="rtop">Rezept<\/span>/);
  // No recipe.
  const none = await mountPick(pickHass("none"));
  assert.match(native(none).innerHTML, /<span class="rname">Kein Rezept<\/span>/);
  assert.doesNotMatch(native(none).innerHTML, /rvals/);
  // The list is not there yet: the name of the select, the line reserved.
  const slow = mount(Object.assign(pickHass("Pacandé El Pital Soup", "r-pit-soup"), { callWS: () => new Promise(() => {}) }));
  assert.match(native(slow).innerHTML, /<span class="rname">Pacandé El Pital Soup<\/span><\/span><span class="rvals">&nbsp;<\/span>/);
  // Unavailable / unknown: disabled, and it does not open.
  for (const state of ["unavailable", "unknown"]) {
    const off = await mountPick(makeHass({ recipe: recipeState(state) }));
    assert.match(native(off).innerHTML, /class="rbtn" type="button" data-action="pick-open" aria-haspopup="dialog" aria-expanded="false" disabled/);
    await off._openPicker();
    assert.equal(off._picker, null);
  }
  scenarios++;
}

// 23. Opening: always reset (search empty, All, All beans) and the list is
//     fetched again; groups with the bean name only (no count), the
//     chosen recipe marked, German texts.
{
  const hass = pickHass();
  const el = await mountPick(hass);
  const calls = hass.ws.length;
  await click(el, "pick-open");
  assert.deepEqual(el._picker, { query: "", method: "all", bean: "all" });
  assert.equal(hass.ws.length, calls + 1, "the list is fetched on opening");
  assert.deepEqual(hass.ws.at(-1), { type: "coffee_assistant/recipes", entity_id: RECIPE_A, language: "de" });
  assert.match(native(el).innerHTML, /aria-expanded="true"/);
  let html = body(el);
  assert.match(html, /<h3 class="plabel">Zuletzt benutzt<\/h3>/);
  assert.deepEqual([...html.matchAll(/<h3 class="ghead">([^<]*)<\/h3>/g)].map((m) => m[1]),
    ["19grams Tres Potros", "Del Sol", "Kenya", "Pacandé Caicedonia", "Pacandé El Pital", "Ohne Bohne"]);
  assert.doesNotMatch(html, /ghead">[^<]*\d+ Rezept/, "no count at the group");
  // The chosen recipe: aria-current, highlighted, with a check; others none.
  assert.equal([...html.matchAll(/aria-current="true"/g)].length, 1);
  assert.match(row(html, "r-pit-soup"), /class="prow current"[^>]*aria-current="true"[\s\S]*<path d="M5 12l5 5 9-10"\/>/);
  assert.doesNotMatch(row(html, "r-pit-am"), /aria-current|M5 12l5 5/);
  // The rows: method icon, short name, values, last use, count.
  assert.match(row(html, "r-pit-am"), /<span class="pname">Americano<\/span><span class="pvals"><span class="rpart">Dosis 17,0 g ·<\/span> <span class="rpart">Mahlgrad 8<\/span><\/span>/);
  assert.match(row(html, "r-pit-am"), /<span>heute 08:25<\/span><span>4× gebrüht<\/span>/);
  assert.match(row(html, "r-tres-am"), /<span>gestern<\/span><span>1× gebrüht<\/span>/);
  assert.match(row(html, "r-nairo-od"), /<span>vor 3 Tagen<\/span><span>2× gebrüht<\/span>/);
  // Never brewed, and a list without uses / last_used: "noch nie", no count.
  assert.match(row(html, "r-cai-am"), /<span>noch nie<\/span><span>&nbsp;<\/span>/);
  assert.match(row(html, "r-cai-am"), /Dosis – ·<\/span> <span class="rpart">Mahlgrad 8/);
  assert.match(row(html, "r-old"), /<span>noch nie<\/span><span>&nbsp;<\/span>/);
  assert.match(row(html, "r-old"), /Dosis 18,0 g ·<\/span> <span class="rpart">Mahlgrad –/);
  assert.doesNotMatch(row(html, "r-old"), /gebrüht/);
  assert.match(row(html, "r-aero"), /class="pbadge pourover"[^>]*><svg[^>]*fill="none" stroke="currentColor" stroke-width="1\.8"[^>]*><path d="M5 6h14l-5 8h-4z"\/><path d="M10 14v2M14 14v2M7 20h10"\/>/);
  assert.doesNotMatch(row(html, "r-aero"), /M2,21H20V19/);
  assert.match(row(html, "r-pit-am"), /class="pbadge espresso"/);
  // Recently used: three cards, latest first, no count.
  const cards = [...html.matchAll(/<button class="rcard[^"]*" type="button" data-action="pick" data-id="([^"]*)"/g)].map((m) => m[1]);
  assert.deepEqual(cards, ["r-cai-slow", "r-pit-am", "r-sol"]);
  assert.match(html, /<span class="rc-bean">Pacandé Caicedonia<\/span><span class="rc-name">Slow soup<\/span><span class="rc-last">heute 09:11<\/span>/);
  // Chips: methods (All pressed), "All beans" pressed, the beans, "No bean" last.
  const c = chips(el);
  assert.match(c, /data-action="pick-method" data-value="all" aria-pressed="true"><span>Alle<\/span>/);
  assert.match(c, /data-value="pourover" aria-pressed="false"><span>Pourover<\/span>/);
  assert.match(c, /data-action="pick-bean" data-value="all" aria-pressed="true"><span>Alle Bohnen<\/span>/);
  assert.deepEqual([...c.matchAll(/data-action="pick-bean" data-value="[^"]*" aria-pressed="[a-z]*"><span>([^<]*)<\/span>/g)].map((m) => m[1]),
    ["Alle Bohnen", "19grams Tres Potros", "Del Sol", "Kenya", "Pacandé Caicedonia", "Pacandé El Pital", "Ohne Bohne"]);
  // The shell: labelled search field, close button, no development texts.
  const shell = el._pickerShellHtml();
  assert.match(shell, /<dialog class="picker" tabindex="-1" aria-labelledby="coffee-assistant-picker-title">/);
  assert.match(shell, /<h2 id="coffee-assistant-picker-title">Rezept wählen<\/h2>/);
  assert.match(shell, /<label class="search">[\s\S]*<span class="sr">Rezept suchen<\/span><input type="text" data-role="search"[^>]*placeholder="Rezept oder Bohne suchen" value="">/);
  assert.match(shell, /<button class="pclose" type="button" data-action="pick-close" aria-label="Schließen">/);
  assert.doesNotMatch(shell + html + c, /Profil suchen|Beispiel|Ratio|Speichern|Stopp/);
  scenarios++;
}

// 24. Search and filters narrow the list live; "Recently used" is only
//     there without them; nothing found: the empty text; closing and
//     opening again: reset.
{
  const hass = pickHass();
  const el = await mountPick(hass);
  await click(el, "pick-open");
  const ids = (html) => [...html.matchAll(/data-action="pick" data-id="([^"]*)"/g)].map((m) => m[1]);
  el._pickerInput("Soup");
  assert.doesNotMatch(body(el), /Zuletzt benutzt/);
  assert.deepEqual(ids(body(el)).sort(), ["r-cai-slow", "r-ghost", "r-nairo-soup", "r-pit-soup", "r-soup2", "r-tres-slow"]);
  await click(el, "pick-method", { value: "pourover" });
  assert.deepEqual(ids(body(el)), [], "no pour-over recipe has soup in it");
  assert.match(body(el), /<p class="pempty">Kein Rezept passt\. Suche oder Filter ändern\.<\/p>/);
  assert.doesNotMatch(body(el), /class="prow/);
  assert.match(chips(el), /data-value="pourover" aria-pressed="true"/);
  assert.match(chips(el), /data-value="all" aria-pressed="false"><span>Alle<\/span>/);
  el._pickerInput("");
  assert.deepEqual(ids(body(el)).sort(), ["r-aero", "r-nairo-od", "r-sol"]);
  await click(el, "pick-method", { value: "all" });
  await click(el, "pick-bean", { value: "B-PIT" });
  assert.deepEqual(ids(body(el)).sort(), ["r-pit-am", "r-pit-soup"]);
  assert.deepEqual([...body(el).matchAll(/<h3 class="ghead">([^<]*)</g)].map((m) => m[1]), ["Pacandé El Pital"]);
  assert.match(chips(el), /data-action="pick-bean" data-value="B-PIT" aria-pressed="true"/);
  assert.doesNotMatch(body(el), /Zuletzt benutzt/);
  await click(el, "pick-bean", { value: "__no_bean__" });
  assert.deepEqual([...body(el).matchAll(/<h3 class="ghead">([^<]*)</g)].map((m) => m[1]), ["Ohne Bohne"]);
  // Nothing at all matches.
  el._pickerInput("zzz");
  assert.match(body(el), /Kein Rezept passt/);
  // Close, open: reset.
  await click(el, "pick-close");
  assert.equal(el._picker, null);
  assert.equal(dialog(el), "", "the dialog host is empty again");
  assert.match(native(el).innerHTML, /aria-expanded="false"/);
  await click(el, "pick-open");
  assert.deepEqual(el._picker, { query: "", method: "all", bean: "all" });
  assert.match(body(el), /Zuletzt benutzt/);
  assert.match(chips(el), /data-action="pick-bean" data-value="all" aria-pressed="true"/);
  assert.match(el._pickerShellHtml(), /value=""/);
  // Typing after it closed does nothing.
  await click(el, "pick-close");
  el._pickerInput("x");
  el._pickerFilter("method", "pourover");
  assert.equal(el._picker, null);
  scenarios++;
}

// 25. A choice sets the recipe through the select entity and closes the
//     picker; the recipe that is chosen already only closes it (choosing
//     it again would discard the changes); a failure is a toast.
{
  const hass = pickHass();
  const el = await mountPick(hass);
  await click(el, "pick-open");
  await click(el, "pick", { id: "r-pit-am" });
  assert.deepEqual(hass.calls.at(-1), ["select", "select_option", { entity_id: RECIPE_A, option: "Pacandé El Pital Americano" }]);
  assert.equal(el._picker, null);
  const n = hass.calls.length;
  await click(el, "pick-open");
  await click(el, "pick", { id: "r-pit-soup" });
  assert.equal(hass.calls.length, n, "the chosen recipe: no call");
  assert.equal(el._picker, null);
  await click(el, "pick-open");
  await click(el, "pick", { id: "gone" });
  assert.equal(hass.calls.length, n, "an unknown recipe: no call");
  assert.notEqual(el._picker, null);
  hass.fail = "Boom";
  await click(el, "pick", { id: "r-sol" });
  assert.equal(el.events.at(-1).type, "hass-notification");
  assert.equal(el.events.at(-1).detail.message, "Boom");
  assert.equal(el._picker, null);
  // Without a recipe chosen: any choice calls.
  const none = await mountPick(pickHass("none"));
  await click(none, "pick-open");
  assert.equal([...body(none).matchAll(/aria-current/g)].length, 0);
  await click(none, "pick", { id: "r-sol" });
  assert.deepEqual(none._hass.calls.at(-1), ["select", "select_option", { entity_id: RECIPE_A, option: "Del Sol One and Done" }]);
  scenarios++;
}

// 26. A grind setting tapped in the grind feature is sent first: when the
//     button is touched (pointer, key, focus) and again before the choice;
//     the tap series ends.
{
  const hass = pickHass();
  const el = await mountPick(hass);
  const order = [];
  const ctrl = { sendNow: () => order.push("send"), flush: async () => { order.push("flush"); }, end: () => order.push("end") };
  el._stepperCtrls = () => [ctrl];
  for (const type of ["pointerdown", "keydown", "focusin"]) {
    order.length = 0;
    native(el).listeners[type][0]();
    assert.deepEqual(order, ["send", "end"], type);
  }
  order.length = 0;
  const call = hass.callService;
  hass.callService = (...a) => { order.push("select"); return call(...a); };
  await click(el, "pick-open");
  await click(el, "pick", { id: "r-sol" });
  assert.deepEqual(order, ["flush", "end", "select"]);
  scenarios++;
}

// 27. The picker follows the select: closed when it becomes unavailable or
//     the recipe select is another, the chosen row follows the state.
{
  const hass = pickHass();
  const el = await mountPick(hass);
  await click(el, "pick-open");
  hass.states[RECIPE_A] = recipeState("Pacandé El Pital Americano", { options: PICK_RECIPES, recipe_id: "r-pit-am" });
  el.hass = { ...hass };
  assert.match(row(body(el), "r-pit-am"), /aria-current="true"/);
  assert.doesNotMatch(row(body(el), "r-pit-soup"), /aria-current/);
  hass.states[RECIPE_A] = recipeState("unavailable");
  el.hass = { ...hass };
  assert.equal(el._picker, null);
  assert.equal(dialog(el), "");
  assert.match(native(el).innerHTML, /disabled/);
  // Moved to another scale: closed.
  const h2 = pickHass();
  const e2 = await mountPick(h2);
  await click(e2, "pick-open");
  e2.context = { entity_id: PROFILE_B };
  assert.equal(e2._picker, null);
  scenarios++;
}

// 28. In the browser: the dialog is modal, Escape and a click on the
//     backdrop close it, the focus goes into the search field only with a
//     fine pointer (a desktop; no on-screen keyboard on touch).
{
  const open = async (fine) => {
    globalThis.matchMedia = (q) => ({ matches: fine && /hover: hover/.test(q) });
    const hass = pickHass();
    const el = await mountPick(hass);
    const listeners = {};
    const input = { focused: false, focus() { this.focused = true; } };
    const dlg = {
      localName: "dialog", open: false, attrs: {},
      addEventListener: (t, f) => { listeners[t] = f; },
      showModal() { this.open = true; },
      setAttribute(k) { this.attrs[k] = true; },
      close() { this.open = false; },
    };
    el._q = (_root, sel) => (sel === "dialog" ? dlg : sel === "input" ? input : null);
    await click(el, "pick-open");
    return { el, listeners, input, dlg };
  };
  try {
    const touch = await open(false);
    assert.equal(touch.dlg.open, true, "showModal");
    assert.equal(touch.input.focused, false, "touch: no focus, no keyboard");
    const desk = await open(true);
    assert.equal(desk.input.focused, true, "desktop: the search field has the focus");
    desk.listeners.click({ target: {} });
    assert.equal(desk.dlg.open, true, "a click inside does not close");
    desk.listeners.click({ target: desk.dlg });
    assert.equal(desk.dlg.open, false, "a click on the backdrop closes");
    assert.equal(desk.el._picker, null);
    const esc = await open(true);
    esc.listeners.cancel();
    assert.equal(esc.el._picker, null, "Escape closes");
    assert.equal(esc.dlg.open, true, "the browser closes the dialog itself on Escape");
  } finally {
    delete globalThis.matchMedia;
  }
  scenarios++;
}

// 29. The list cannot be fetched: what is known shows; else a message.
{
  const hass = pickHass();
  const el = await mountPick(hass);
  hass.wsFail = true;
  await click(el, "pick-open");
  assert.match(body(el), /class="prow/, "the known list stays");
  const bad = pickHass();
  bad.wsFail = true;
  const e2 = await mountPick(bad);
  await click(e2, "pick-open");
  assert.match(body(e2), /<p class="pempty" role="alert">Die Rezepte konnten nicht geladen werden<\/p>/);
  assert.doesNotMatch(body(e2), /Kein Rezept passt/);
  bad.wsFail = false;
  await click(e2, "pick-close");
  await click(e2, "pick-open");
  assert.match(body(e2), /class="prow/, "the next opening fetches again");
  scenarios++;
}

// 30. English texts; the same keys in both languages; colours only from
//     tokens, touch targets; Enter in the search field is no "OK" of a
//     name dialog; typing filters.
{
  const el = await mountPick(pickHass("Pacandé El Pital Soup", "r-pit-soup", {}, "en"));
  await click(el, "pick-open");
  const html = body(el) + chips(el) + el._pickerShellHtml();
  for (const text of ["Choose a recipe", "Search recipe or bean", "Recently used", "All beans", "No bean", "Pour-over",
    "Search recipes", "today 08:25", "yesterday", "3 days ago", "never", "brewed 4×", "Dose 17.0 g ·</span> <span class=\"rpart\">Grind setting 8"]) {
    assert.ok(html.includes(text), text);
  }
  el._pickerInput("zzz");
  assert.match(body(el), /No recipe matches\. Change the search or the filters\./);

  const src = fs.readFileSync(CARD, "utf8");
  const keys = ["recipe", "no_recipe", "title", "close", "search_label", "search_placeholder", "method", "method_all", "method_espresso",
    "method_pourover", "beans_all", "no_bean", "recent", "empty", "error", "today", "yesterday", "days_ago", "never", "brewed"].map((k) => `picker_${k}`);
  for (const k of keys) assert.equal([...src.matchAll(new RegExp(`^    ${k}:`, "gm"))].length, 2, `${k} in en and de`);

  const css = Feature.styles + Feature.pickerStyles;
  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b|rgba?\(|--input-fill-color|--mdc-text-field-fill-color/);
  assert.match(Feature.pickerStyles, /\.chip \{[^}]*min-height: 44px/);
  assert.match(Feature.pickerStyles, /\.pclose \{[^}]*width: 44px; height: 44px/);
  assert.match(Feature.pickerStyles, /\.search \{[^}]*height: 44px/);
  assert.match(Feature.pickerStyles, /\.prow \{[^}]*min-height: 52px/);
  assert.match(Feature.styles, /\.rbtn \{[^}]*min-height: 56px/);
  assert.match(Feature.pickerStyles, /@media \(max-width: 600px\) \{ \.picker \{[^}]*height: 100dvh/);

  const e2 = mount(pickHass());
  let submitted = null;
  e2._submit = (v) => { submitted = v; };
  const search = { localName: "input", dataset: { role: "search" }, value: "x" };
  e2.shadowListeners.keydown({ key: "Enter", target: search, preventDefault() {} });
  assert.equal(submitted, null);
  e2.shadowListeners.keydown({ key: "Enter", target: { localName: "input", dataset: {}, value: "Name" }, preventDefault() {} });
  assert.equal(submitted, "Name");
  await e2._openPicker();
  e2.shadowListeners.input({ target: { dataset: { role: "search" }, value: "Soup" } });
  assert.equal(e2._picker.query, "Soup");
  scenarios++;
}

// 34. A picker opened before any list has loaded shows a placeholder that
//     reserves height (no "No recipe matches"); the empty text only comes
//     with a loaded list that has no match.
{
  let release;
  const gate = new Promise((r) => { release = r; });
  const hass = pickHass("Pacandé El Pital Soup", "r-pit-soup");
  hass.callWS = () => gate.then(() => PICK_LIST);
  const el = await mountPick(hass);
  assert.equal(el._rl.data, null, "the tile's list is outstanding");
  const opening = el._openPicker();
  await flush();
  assert.match(body(el), /<div class="ploading" role="status" aria-busy="true" aria-label="Rezepte werden geladen">(<span class="pskel"><\/span>){4}<\/div>/);
  assert.doesNotMatch(body(el), /pempty|Kein Rezept passt/);
  assert.doesNotMatch(body(el), /class="prow/);
  assert.match(Feature.pickerStyles, /\.ploading \{[^}]*min-height: 240px/, "the placeholder reserves height");
  release();
  await opening;
  await flush();
  assert.doesNotMatch(body(el), /ploading/);
  assert.match(body(el), /class="prow/);
  el._pickerInput("zzz nothing");
  assert.match(body(el), /<p class="pempty">Kein Rezept passt\./);
  // A loaded list with no recipe at all: the empty text, no placeholder.
  const hass2 = pickHass("Pacandé El Pital Soup", "r-pit-soup");
  hass2.callWS = async () => ({ ...PICK_LIST, recipes: [] });
  const el2 = await mountPick(hass2);
  await click(el2, "pick-open");
  assert.doesNotMatch(body(el2), /ploading/);
  assert.match(body(el2), /<p class="pempty">Kein Rezept passt\./);
  scenarios++;
}

// 25. Chips only where there is something to choose (decision N1): from the
//     loaded list, not the filter; the separator only with both rows.
{
  const only = async (pred, recipes = PICK_LIST.recipes.filter(pred)) => {
    const h = pickHass("Pacandé El Pital Soup", "r-pit-soup");
    h.callWS = async () => ({ ...PICK_LIST, recipes });
    const el = await mountPick(h);
    await click(el, "pick-open");
    return chips(el);
  };
  const methodRow = (c) => /data-action="pick-method"/.test(c);
  const beanRow = (c) => /data-action="pick-bean"/.test(c);
  const sep = (c) => /chip-sep/.test(c);
  const mixed = await only(() => true);
  assert.ok(methodRow(mixed) && beanRow(mixed) && sep(mixed), "mixed list: both rows and the separator");
  const espresso = await only((r) => r.method !== "pourover");
  assert.ok(!methodRow(espresso) && beanRow(espresso) && !sep(espresso), "only espresso: no method chips, no separator");
  const pour = await only((r) => r.method === "pourover");
  assert.ok(!methodRow(pour) && beanRow(pour) && !sep(pour), "only pour-over (Del Sol and no bean): no method chips, bean chips stay");
  const oneBean = await only(null, [rec("a", "Kenya A", ["B-KEN", "Kenya"]), rec("b", "Kenya B", ["B-KEN", "Kenya"], { method: "pourover" })]);
  assert.ok(methodRow(oneBean) && !beanRow(oneBean) && !sep(oneBean), "one bean, two methods: method chips only, no separator");
  const noBeanOnly = await only(null, [rec("a", "Soup"), rec("b", "Brew", null, { method: "pourover" })]);
  assert.ok(methodRow(noBeanOnly) && !beanRow(noBeanOnly) && !sep(noBeanOnly), "only 'No bean': no bean chips");
  const single = await only(null, [rec("a", "Kenya A", ["B-KEN", "Kenya"])]);
  assert.equal(single, "", "one method and one bean: no chips at all");
  assert.equal(await only(null, []), "", "no recipe: no chips");
  // The filter does not bring a row back or take it away: it is the loaded list that counts.
  const h = pickHass();
  const el = await mountPick(h);
  await click(el, "pick-open");
  await click(el, "pick-method", { value: "pourover" });
  await click(el, "pick-bean", { value: "B-PIT" });
  assert.ok(methodRow(chips(el)) && beanRow(chips(el)) && sep(chips(el)), "filtered mixed list keeps both rows");
  assert.match(Feature.pickerStyles, /\.chips:empty \{[^}]*display: none/);
  scenarios++;
}

await flush();
console.log(`card recipe select: ${scenarios} scenarios OK`);
