// Node-only test of the pour-over profiles in the profile editor card
// (1.1.0b2, decisions 0062, D90-D94, D99): the old separate pour-over editor
// is a note now; the profile chooser lists pump and pour-over profiles in
// four groups; "New" asks the kind; the pour-over form (name, default
// ratio / temperature, target time, preview dose, pours with the share in
// percent, the last pour locked at 100 %); every client check with its
// message at the field; the exact websocket payloads; built-ins read-only
// (copy only); delete locked while recipes use the profile; the server's
// errors at their field; unsaved changes; German; theme tokens only.
// Run: node tests/card_pour_profile_editor_test.mjs (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { buttonName, choicesFor, dialog } from "./card_editor_pick.mjs";

class FakeHTMLElement {
  constructor() {
    this.style = {};
  }
  attachShadow() {
    const listeners = [];
    let html = "";
    this.shadowRoot = {
      listeners,
      activeElement: null,
      get innerHTML() { return html; },
      set innerHTML(v) { html = v; },
      addEventListener: (type, fn, capture) => listeners.push({ type, fn, capture: !!capture }),
      fire: (type, ev) => {
        for (const l of listeners.filter((x) => x.type === type)) l.fn(ev);
      },
    };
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
globalThis.document = { createElement: () => ({ style: {} }) };
globalThis.window = globalThis;
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.navigator ??= { language: "en" };
globalThis.requestAnimationFrame = (cb) => setTimeout(cb, 0);
globalThis.cancelAnimationFrame = () => {};
console.info = () => {};

const here = path.dirname(fileURLToPath(import.meta.url));
const CARD = path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");
await import(CARD);
const Editor = customElements.get("coffee-assistant-profile-editor");
const Old = customElements.get("coffee-assistant-pourover-editor");
let scenarios = 0;
const flush = () => new Promise((r) => setTimeout(r, 5));

// ---------------------------------------------------------------- backend
const LIMITS = {
  name_max: 60, pours_min: 1, pours_max: 10, ratio_min: 10, ratio_max: 20, ratio_step: 0.5,
  temperature_min: 70, temperature_max: 100, temperature_step: 1, time_min: 10, time_max: 1800, flow_max: 50,
};
const pp = (id, name, builtin, p) => ({ id, name, builtin, revision: `r-${id}`, ...p });
const V60 = pp("u_v60", "V60 four pours", false, {
  ratio: 16, temperature: 94, time_min: 180, time_max: 210,
  pours: [{ start: 0, share: 0.2 }, { start: 45, share: 0.4 }, { start: 90, share: 0.7 }, { start: 135, share: 1 }],
});
const CHEMEX = pp("u_chemex", "Chemex calm", false, {
  ratio: 15, temperature: 92, time_min: 240, time_max: 270,
  pours: [{ start: 0, share: 0.15, flow_min: 3, flow_max: 6 }, { start: 40, share: 0.55, flow_min: 3, flow_max: 6 }, { start: 100, share: 1, flow_min: 3, flow_max: 6 }],
});
const ONE = pp("builtin_one_and_done", "One and Done", true, {
  ratio: 15, temperature: 93, time_min: 120, time_max: 150,
  pours: [{ start: 0, share: 0.2, flow_min: 5, flow_max: 10 }, { start: 30, share: 0.4, flow_min: 5, flow_max: 10 }, { start: 60, share: 1, flow_min: 9, flow_max: 10 }],
});
const TWO = pp("builtin_two_and_done", "Two and Done", true, {
  ratio: 15, temperature: 87, time_min: 120, time_max: 130,
  pours: [{ start: 0, share: 0.2, flow_min: 4, flow_max: 6 }, { start: 20, share: 0.344444 }, { start: 40, share: 0.455556 }, { start: 60, share: 1 }],
});
const PUMPS = [
  { id: "blooming", label: "blooming", name: "Blooming", builtin: true, revision: "rb" },
  { id: "u1", label: "Low Contact", name: "Low Contact", builtin: false, revision: "r1" },
];
const PUMP_DEF = { label: "Low Contact", type: "pro", x_format: 2, phases: [{ name: "Fill", phase: "preinfusion", valve: 1, duration: 8, pump: 100, targets: [{ type: "volumetric", operator: "gte", value: 1.5 }] }] };
const pumpGet = (p) => ({
  ...p, copyable: true, recipe_overrides: null, recipes: [], draft: { ...PUMP_DEF, label: p.name },
  preview: { label: p.name, name: p.name, revision: "x", builtin: p.builtin, standard: false, throttle: null, phases: [{ name: "Fill", key: "Fill", duration: 8, power: 100, pause: false, flow: null, transition: "instant", transition_duration: 0, targets: [] }] },
  pump_min: 40, auto_stop_target: true, limits: { label_max: 60, phases_max: 20, targets_max: 8, duration_max: 600, power_max: 100, flow_max: 10, weight_max: 500, ratio_max: 20 },
});
const err = (code, vars = {}) => ({ code, message: code, translation_key: code, translation_domain: "coffee_assistant", translation_placeholders: vars });

function makeBackend({ pour = true, method = "espresso", recipes = [] } = {}) {
  const store = pour ? [V60, CHEMEX, ONE, TWO].map((p) => JSON.parse(JSON.stringify(p))) : [];
  const calls = [];
  const be = {
    calls, store, recipes, saveError: null, deleteError: null, method,
    async callWS(msg) {
      calls.push(JSON.parse(JSON.stringify(msg)));
      const type = msg.type.replace("coffee_assistant/", "");
      if (type === "profile/list") return { profiles: PUMPS, active: "u1" };
      if (type === "choices") return choicesFor(PUMPS, pour ? be.store : []);
      if (type === "profile/get") return pumpGet(PUMPS.find((p) => p.id === msg.profile));
      if (type === "profile/validate") return { valid: true, errors: [] };
      if (type === "profile/preview") return { valid: true, errors: [], profile: pumpGet(PUMPS[1]).preview, pump_min: 40, auto_stop_target: true };
      if (type === "recipes") {
        return {
          entry_id: "entry1", recipes: be.recipes, method: be.method, current: { profile: be.currentProfile ?? "u1", method: be.method },
          pourover_profiles: be.store,
        };
      }
      if (!pour) throw { code: "unknown_command" };
      if (type === "pourover_profile/list") return { profiles: JSON.parse(JSON.stringify(be.store)), limits: LIMITS };
      if (type === "pourover_profile/save") {
        if (be.saveError) throw be.saveError;
        const { type: _t, language: _l, entity_id: _e, profile_id: pid, revision, ...fields } = msg;
        if (pid) {
          const i = be.store.findIndex((p) => p.id === pid);
          if (be.store[i].revision !== revision) throw err("pour_profile_revision_conflict");
          be.store[i] = { ...be.store[i], ...fields, revision: `${revision}+` };
          return { created: false, profile: JSON.parse(JSON.stringify(be.store[i])) };
        }
        const names = [...be.store.map((p) => p.name), ...PUMPS.map((p) => p.name)].map((n) => n.toLowerCase());
        if (names.includes(fields.name.toLowerCase())) throw err("pour_profile_name_taken", { name: fields.name });
        const created = { id: `new${be.store.length}`, builtin: false, revision: "rn", ...fields };
        be.store.splice(be.store.filter((p) => !p.builtin).length, 0, created);
        return { created: true, profile: JSON.parse(JSON.stringify(created)) };
      }
      if (type === "pourover_profile/duplicate") {
        const src = be.store.find((p) => p.id === msg.profile);
        const copy = { ...JSON.parse(JSON.stringify(src)), id: `copy${be.store.length}`, name: `${src.name} copy`, builtin: false, revision: "rc" };
        be.store.push(copy);
        return { profile: JSON.parse(JSON.stringify(copy)) };
      }
      if (type === "pourover_profile/delete") {
        if (be.deleteError) throw be.deleteError;
        be.store = be.store.filter((p) => p.id !== msg.profile);
        return { deleted: msg.profile };
      }
      throw { code: "unknown_command" };
    },
  };
  return be;
}

function makeHass(be, language = "en") {
  return { language, locale: { language }, states: {}, entities: {}, callWS: (msg) => be.callWS(msg) };
}

async function make({ language = "en", width = 900, config = {}, ...opts } = {}) {
  const be = makeBackend(opts);
  const el = new Editor();
  el._debounceMs = 0;
  el._width = width;
  el.setConfig({ type: "custom:coffee-assistant-profile-editor", ...config });
  el.hass = makeHass(be, language);
  await flush();
  await flush();
  const html = () => el.shadowRoot.innerHTML;
  const open = async (id) => {
    el._act("choose", {}, `pour:${id}`);
    await flush();
  };
  const set = (field, value, uid) => {
    el._act("p-set", { field, ...(uid ? { uid } : {}) }, value);
  };
  return { el, be, html, open, set };
}
const calls = (be, t) => be.calls.filter((c) => c.type === `coffee_assistant/${t}`);
// The message of a field's error ("" if none).
const errOf = (html, key) => {
  const m = new RegExp(`data-error="${key.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"[^>]*>(?:<svg.*?</svg>)?<span>(.*?)</span>`, "s").exec(html);
  return m ? m[1].replaceAll("&quot;", '"').replaceAll("&#39;", "'").replaceAll("&lt;", "<").replaceAll("&gt;", ">") : "";
};
const uids = (el) => el._pour.draft.pours.map((p) => p.uid);
const value = (html, key) => new RegExp(`data-focus="f:${key.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}" value="([^"]*)"`).exec(html)?.[1];

// 1. The old separate editor card is a note now, nothing breaks; the
// picker offers the profile editor only.
{
  assert.ok(Old, "an old dashboard still finds the element");
  const el = new Old();
  el.setConfig({ type: "custom:coffee-assistant-pourover-editor" });
  el.hass = { language: "en", locale: { language: "en" } };
  assert.match(el.shadowRoot.innerHTML, /replaced by the profile editor/);
  const de = new Old();
  de.hass = { language: "de", locale: { language: "de" } };
  assert.match(de.shadowRoot.innerHTML, /durch den Profil-Editor ersetzt/);
  assert.ok(!window.customCards.some((c) => c.type === "coffee-assistant-pourover-editor"));
  assert.ok(window.customCards.some((c) => c.type === "coffee-assistant-profile-editor"));
  assert.match(window.customCards.find((c) => c.type === "coffee-assistant-profile-editor").description, /pour-over/);
  scenarios++;
}

// 2. Loading: pump profiles first, then pour-over profiles, in four groups
// (own before built-in), the pour-over ones as "pour:<id>"; the active pump
// profile is shown; an older integration without pour-over profiles keeps
// the two plain groups and no kind badge.
{
  const { el, be, html } = await make();
  assert.deepEqual(be.calls.map((c) => c.type.replace("coffee_assistant/", "")), ["profile/list", "pourover_profile/list", "recipes", "profile/get", "profile/validate"]);
  const h = html();
  const d = await dialog(el);
  assert.deepEqual(d.groups, ["Flow", "Pump power", "Pour-over"]);
  assert.match(d.chips, /data-action="pick-origin" data-value="own"[\s\S]*data-action="pick-origin" data-value="builtin"/);
  assert.equal(buttonName(el), "Low Contact");
  assert.deepEqual(d.current, ["u1"]);
  assert.equal(d.row("blooming").name, "Blooming");
  assert.equal(d.row("pour:u_v60").name, "V60 four pours");
  assert.equal(d.row("pour:builtin_one_and_done").name, "One and Done");
  assert.match(h, /data-role="type" data-type="pump">Pump profile</);
  assert.equal(el._isPour, false);
  const old = await make({ pour: false });
  const od = await dialog(old.el);
  assert.deepEqual(od.groups, ["Flow", "Pump power"]);
  assert.deepEqual(od.ids, ["u1", "blooming"]);
  assert.doesNotMatch(old.html(), /data-role="type"/);
  // The configured profile may be a pour-over one (by id or name); with the
  // select on a pour-over profile the editor opens that one.
  const cfg = await make({ config: { profile: "Chemex calm" } });
  assert.equal(cfg.el._selected, "pour:u_chemex");
  const run = await make({ method: "pourover", currentProfile: undefined });
  run.be.currentProfile = "builtin_two_and_done";
  const again = new Editor();
  again.setConfig({ type: "custom:coffee-assistant-profile-editor" });
  again.hass = makeHass(run.be);
  await flush();
  await flush();
  assert.equal(again._selected, "pour:builtin_two_and_done");
  scenarios++;
}

// 3. An own pour-over profile: kind badge, own badge, the form with the
// stored values (the share in percent with two decimals, D92), the last
// pour locked at 100 % (D91) with its grams, the preview in the pump
// preview's parts (chips, plot with the target-time band, names).
{
  const { el, html, open } = await make();
  await open("u_v60");
  const h = html();
  assert.equal(el._isPour, true);
  assert.match(h, /data-role="type" data-type="pour">Pour-over profile</);
  assert.match(h, /data-role="kind">own</);
  assert.doesNotMatch(h, /data-role="modified"/);
  assert.equal(value(h, "name"), "V60 four pours");
  assert.equal(value(h, "ratio"), "16");
  assert.equal(value(h, "temperature"), "94");
  assert.equal(value(h, "time_min"), "3:00");
  assert.equal(value(h, "time_max"), "3:30");
  assert.equal(value(h, "pdose"), "15");
  const ids = uids(el);
  assert.equal(value(h, `${ids[0]}:start`), "0:00");
  assert.equal(value(h, `${ids[0]}:share`), "20.00");
  assert.equal(value(h, `${ids[2]}:share`), "70.00");
  assert.equal((h.match(/data-role="pour"/g) || []).length, 4);
  assert.match(h, /data-role="share-locked"[^]*?100\.00 %[^]*?fixed, locked/);
  assert.match(h, /Pour 4 · end/);
  // Water at the preview dose (15 g x 16 = 240 g): 20 % = 48 g, +48 g to pour.
  assert.match(h, /Water at 15 g[^]*?<b>48 g<\/b><small>\+48 g to pour<\/small>/);
  assert.match(h, /Final water = dose × ratio = <b>240 g<\/b>/);
  assert.match(h, /View only: the profile has no dose/);
  // The preview: chips with the water at each pour, names, the band, the course.
  assert.match(h, /data-kind="pour"/);
  const chips = [...h.matchAll(/data-role="chip"[^>]*>([^<]*)</g)].map((m) => m[1]);
  assert.deepEqual(chips, ["48 g", "96 g", "168 g", "240 g"]);
  assert.match(h, /data-role="window"/);
  assert.match(h, /data-role="fixed"/);
  assert.match(h, />Pour 1</);
  assert.match(h, /class="axis">240 g</);
  // Own: Save (disabled until changed), New, Duplicate, Delete (enabled: unused).
  assert.match(h, /<button class="btn primary" data-action="save" disabled>/);
  assert.match(h, /data-action="new"/);
  assert.match(h, /data-action="duplicate"/);
  assert.doesNotMatch(h, /data-action="delete"[^>]*disabled/);
  // The recipe-less one is not "used".
  assert.doesNotMatch(h, /data-role="in-recipes"/);
  scenarios++;
}

// 4. Editing: "modified" and Save appear, the exact payload (shares as
// fractions with the untouched one as stored, the last 1, the pace only when
// set), profile_id and revision; the saved profile is shown, a saved message.
{
  const { el, be, html, open, set } = await make();
  await open("builtin_two_and_done");
  await el._act("duplicate");
  await flush();
  const copy = el._pour.loaded;
  assert.equal(copy.id, "copy4");
  await open("u_chemex");
  set("ratio", "15,5");
  set("temperature", "93");
  const ids = uids(el);
  set("share", "30,5", ids[0]);
  set("fmin", "", ids[1]);
  set("fmax", "", ids[1]);
  el._render(true);
  assert.match(html(), /data-role="modified">modified</);
  assert.match(html(), /<button class="btn primary" data-action="save">/);
  assert.equal(Object.keys(el._pErrors()).length, 0);
  await el._act("save");
  await flush();
  await flush();
  const save = calls(be, "pourover_profile/save").at(-1);
  assert.deepEqual(save, {
    type: "coffee_assistant/pourover_profile/save", language: "en",
    name: "Chemex calm", ratio: 15.5, temperature: 93, time_min: 240, time_max: 270,
    pours: [
      { start: 0, share: 0.305, flow_min: 3, flow_max: 6 },
      { start: 40, share: 0.55 },
      { start: 100, share: 1, flow_min: 3, flow_max: 6 },
    ],
    profile_id: "u_chemex", revision: "r-u_chemex",
  });
  assert.match(html(), /data-role="message"[^>]*>Saved/);
  assert.doesNotMatch(html(), /data-role="modified"/);
  assert.equal(el._pour.loaded.revision, "r-u_chemex+");
  // An untouched share keeps the stored fraction (155/450 is 0.344444).
  await open("builtin_two_and_done");
  await el._act("duplicate");
  await flush();
  const cp = el._pour.loaded.id;
  set("name", "Two copy 2");
  await el._act("save");
  await flush();
  assert.equal(calls(be, "pourover_profile/save").at(-1).pours[1].share, 0.344444);
  assert.ok(cp);
  scenarios++;
}

// 5. Every client check with its message at the field (the server's codes).
{
  const { el, html, open, set } = await make();
  await open("u_v60");
  const ids = uids(el);
  const check = (field, v, key, re, uid) => {
    set(field, v, uid);
    el._render(true);
    assert.match(errOf(html(), key), re, `${field}=${v}: ${errOf(html(), key)}`);
    assert.ok(el._pErrors()[key], key);
  };
  check("name", "", "name", /Enter a name/);
  check("name", "x".repeat(61), "name", /longer than 60/);
  check("name", "Low Contact", "name", /“Low Contact” exists already/);
  check("name", "One and Done", "name", /exists already/);
  check("name", "None", "name", /not allowed/);
  set("name", "V60 four pours");
  check("ratio", "abc", "ratio", /“Ratio” must be a number/);
  check("ratio", "21", "ratio", /“Ratio” must be between 10 and 20/);
  check("ratio", "15.3", "ratio", /“Ratio” must be in steps of 0\.5/);
  check("temperature", "69", "temperature", /“Temperature” must be between 70 and 100/);
  check("temperature", "93.5", "temperature", /steps of 1/);
  check("tmin", "0:05", "time_min", /between 0:10 and 30:00/);
  set("tmin", "3:00");
  check("tmax", "2:00", "time_max", /target time must start before it ends/i);
  set("ratio", "16");
  set("temperature", "94");
  set("tmax", "3:30");
  check("start", "0:10", `${ids[0]}:start`, /first pour starts at 0:00/, ids[0]);
  set("start", "0:00", ids[0]);
  check("start", "0:00", `${ids[1]}:start`, /Pour 2 must start later/, ids[1]);
  check("start", "x", `${ids[1]}:start`, /“Pour 2 · start” must be a number/, ids[1]);
  set("start", "0:45", ids[1]);
  check("share", "0", `${ids[0]}:share`, /share of pour 1 must be above 0 %/, ids[0]);
  check("share", "100", `${ids[0]}:share`, /below 100 %/, ids[0]);
  set("share", "60", ids[0]);
  check("share", "50", `${ids[1]}:share`, /above that of the pour before/, ids[1]);
  check("share", "abc", `${ids[1]}:share`, /“Pour 2 · share” must be a number/, ids[1]);
  set("share", "20", ids[0]);
  set("share", "40", ids[1]);
  set("fmax", "5", ids[2]);
  check("fmin", "8", `${ids[2]}:flow`, /pace of pour 3 is invalid/, ids[2]);
  set("fmax", "", ids[2]);
  set("fmin", "0", ids[2]);
  assert.ok(el._pErrors()[`${ids[2]}:flow`]);
  set("fmin", "", ids[2]);
  set("fmax", "60", ids[2]);
  assert.ok(el._pErrors()[`${ids[2]}:flow`], "above 50 g/s");
  set("fmax", "", ids[2]);
  assert.equal(Object.keys(el._pErrors()).length, 0, JSON.stringify(el._pErrors()));
  // The error count line, then a refused save with the summary.
  set("ratio", "x");
  el._render(true);
  assert.match(html(), /data-role="error-count"[^>]*>(?:<svg.*?<\/svg>)?1 error – not saved/);
  await el._act("save");
  assert.match(html(), /data-role="message"[^>]*>Fix the marked fields first/);
  scenarios++;
}

// 6. Pours: add (the former last becomes halfway to 100 %, the new last 30 s
// later and locked), remove (the last stays 100 %, the first starts at 0:00),
// no move buttons (F1-8), the
// limits (1 to 10) lock the buttons.
{
  const { el, html, open } = await make();
  await open("u_chemex");
  let ids = uids(el);
  el._act("p-add");
  let d = el._pour.draft.pours;
  assert.equal(d.length, 4);
  assert.equal(d[2].share, "77.50");
  assert.equal(d[2].start, "1:40");
  assert.equal(d[3].start, "2:10");
  assert.equal(d[3].share, "100.00");
  assert.match(html(), /Pour 4 · end/);
  assert.equal(el._pErrors()[`${d[3].uid}:start`], undefined);
  // F1-8 (D132): no move buttons at a pour-over profile (they only swapped
  // the pace band; start and share belong to the position), no handler.
  assert.doesNotMatch(html(), /data-action="p-(up|down)"/);
  assert.doesNotMatch(html(), /Move up|Move down/);
  assert.equal(typeof el._pMove, "undefined");
  const before = JSON.stringify(el._pour.draft.pours.map((x) => [x.fmin, x.fmax]));
  el._act("p-down", { uid: d[0].uid });
  assert.equal(JSON.stringify(el._pour.draft.pours.map((x) => [x.fmin, x.fmax])), before, "p-down does nothing");
  // Remove pour 2: the last stays 100 %, numbering follows.
  el._act("p-remove", { uid: d[1].uid });
  d = el._pour.draft.pours;
  assert.equal(d.length, 3);
  assert.equal(d.at(-1).share, "100.00");
  assert.equal(d[0].start, "0:00");
  // The limits.
  for (let i = 0; i < 10; i++) el._act("p-add");
  assert.equal(el._pour.draft.pours.length, 10);
  assert.match(html(), /data-action="p-add" disabled/);
  assert.match(html(), /10 of 10/);
  while (el._pour.draft.pours.length > 1) el._act("p-remove", { uid: el._pour.draft.pours[0].uid });
  assert.equal(el._pour.draft.pours[0].share, "100.00");
  assert.match(html(), /data-action="p-remove"[^>]*disabled/);
  assert.ok(ids.length);
  scenarios++;
}

// 7. The preview dose (view only): it changes the grams and the chart, not
// the profile (no "modified", nothing sent); a wrong dose says so.
{
  const { el, be, html, open, set } = await make();
  await open("u_v60");
  set("pdose", "20");
  el._render(true);
  assert.match(html(), /Water at 20 g[^]*?<b>64 g<\/b>/);
  assert.match(html(), /Final water = dose × ratio = <b>320 g<\/b>/);
  assert.deepEqual([...html().matchAll(/data-role="chip"[^>]*>([^<]*)</g)].map((m) => m[1]), ["64 g", "128 g", "224 g", "320 g"]);
  assert.doesNotMatch(html(), /data-role="modified"/);
  assert.equal(el._dirty, false);
  set("pdose", "0");
  el._render(true);
  assert.match(errOf(html(), "pdose"), /Enter a number above 0/);
  assert.match(html(), /Final water: check dose and ratio/);
  assert.equal(calls(be, "pourover_profile/save").length, 0);
  // Also for a built-in.
  await open("builtin_one_and_done");
  set("pdose", "18");
  assert.equal(el._pour.dose, "18");
  scenarios++;
}

// 8. A built-in: read only (fields, pours, Save, Delete), only Duplicate;
// the copy is stored at once under a free name and opens; unsaved changes
// of an own profile go to the copy.
{
  const { el, be, html, open, set } = await make();
  await open("builtin_one_and_done");
  let h = html();
  assert.equal(el._readOnly, true);
  assert.match(h, /data-role="kind">built-in</);
  assert.match(h, /data-role="readonly">Built-in profiles are read-only/);
  assert.doesNotMatch(h, /data-action="save"/);
  assert.doesNotMatch(h, /data-action="delete"/);
  assert.match(h, /data-focus="f:name" value="One and Done" readonly/);
  assert.match(h, /data-action="p-add" disabled/);
  assert.match(h, /data-action="p-remove"[^>]*disabled/);
  assert.equal(errOf(h, "name"), "", "no check of a built-in");
  set("ratio", "12");
  el._act("p-add");
  assert.equal(el._pour.draft.ratio, "15");
  assert.equal(el._pour.draft.pours.length, 3);
  await el._act("save");
  assert.equal(calls(be, "pourover_profile/save").length, 0);
  await el._act("duplicate");
  await flush();
  assert.deepEqual(calls(be, "pourover_profile/duplicate").at(-1).profile, "builtin_one_and_done");
  assert.equal(el._pour.loaded.name, "One and Done copy");
  assert.equal(el._readOnly, false);
  assert.equal(el._selected, `pour:${el._pour.loaded.id}`);
  assert.equal(buttonName(el), "One and Done copy");
  assert.deepEqual((await dialog(el)).current, ["pour:copy4"]);
  // Unsaved changes carry over to a copy.
  set("ratio", "17");
  await el._act("duplicate");
  await flush();
  assert.equal(el._pour.draft.ratio, "17");
  assert.equal(el._pour.draft.name, "One and Done copy copy");
  assert.equal(el._dirty, true);
  scenarios++;
}

// 9. "New" asks the kind (D94): the pour-over profile starts with a free
// name, one pour at 100 %, the standards; not stored before Save; shown in
// the chooser as not saved; Save without a profile_id; the kind is fixed
// (the badge, no switch); the server's name error lands at the name field.
{
  const { el, be, html, open, set } = await make();
  el._act("new");
  assert.match(html(), /data-kind="newkind"/);
  assert.match(html(), /Which kind of profile should it be\?/);
  assert.match(html(), /<b>Pump profile<\/b><small>Espresso/);
  assert.match(html(), /<b>Pour-over profile<\/b><small>Filter coffee/);
  el._act("confirm-cancel");
  assert.doesNotMatch(html(), /data-kind="newkind"/);
  el._act("new");
  const n = be.calls.length;
  el._act("pick-pour");
  assert.equal(be.calls.length, n, "nothing is sent");
  assert.equal(el._isPour, true);
  assert.equal(el._isNew, true);
  assert.equal(el._pour.draft.name, "New pour-over profile");
  assert.equal(buttonName(el), "New pour-over profile (not saved yet)");
  assert.deepEqual((await dialog(el)).current, []);
  assert.match(html(), /data-role="type" data-type="pour">Pour-over profile</);
  assert.match(html(), /data-role="kind">new</);
  assert.doesNotMatch(html(), /data-action="duplicate"|data-action="delete"/);
  assert.match(html(), /<button class="btn primary" data-action="save">/);
  assert.equal(value(html(), "ratio"), "15");
  assert.equal(value(html(), "temperature"), "93");
  assert.equal(value(html(), "time_min"), "2:00");
  assert.equal(value(html(), "time_max"), "2:30");
  assert.equal((html().match(/data-role="pour"/g) || []).length, 1);
  // A second new one gets a free name.
  set("name", "Low Contact");
  await el._act("save");
  assert.match(errOf(html(), "name"), /“Low Contact” exists already/, "taken by a pump profile");
  assert.equal(calls(be, "pourover_profile/save").length, 0);
  set("name", "Kalita");
  await el._act("save");
  await flush();
  await flush();
  const save = calls(be, "pourover_profile/save").at(-1);
  assert.equal("profile_id" in save && save.profile_id !== undefined, false);
  assert.deepEqual(save.pours, [{ start: 0, share: 1 }]);
  assert.equal(save.name, "Kalita");
  assert.equal(el._isNew, false);
  assert.equal(el._pour.loaded.id, "new4");
  assert.equal(buttonName(el), "Kalita");
  assert.deepEqual((await dialog(el)).current, ["pour:new4"]);
  // The server's name error (a profile created meanwhile) at the name field.
  el._act("new");
  el._act("pick-pour");
  be.store.push(pp("other", "Other", false, { ratio: 15, temperature: 93, time_min: 120, time_max: 150, pours: [{ start: 0, share: 1 }] }));
  set("name", "Other");
  assert.equal(el._pErrors().name, undefined, "unknown to the card until the list is reloaded");
  await el._act("save");
  await flush();
  assert.match(errOf(html(), "name"), /“Other” exists already/);
  assert.doesNotMatch(html(), /data-role="message"/);
  set("name", "Other 2");
  assert.equal(el._pour.server, null, "typing clears the server's error");
  // A pump profile from the dialog: the pump editor, as before.
  el._act("new");
  el._act("pick-pump");
  assert.equal(el._isPour, false);
  assert.equal(el._draft.phases.length, 0);
  assert.match(html(), /data-role="type" data-type="pump">Pump profile</);
  await open("u_v60");
  assert.equal(el._isPour, true);
  scenarios++;
}

// 10. Unsaved changes (the pump editor's question) between the kinds, in both
// directions, and when asking for "New".
{
  const { el, be, html, open, set } = await make();
  await open("u_v60");
  set("ratio", "17");
  el._act("choose", {}, "u1");
  assert.match(html(), /data-kind="switch"/);
  assert.match(html(), /“V60 four pours” has unsaved changes\. Discard them and open the other profile\?/);
  el._act("switch-keep");
  assert.equal(el._isPour, true);
  assert.equal(el._pour.draft.ratio, "17");
  el._act("choose", {}, "u1");
  el._act("switch-discard");
  await flush();
  await flush();
  assert.equal(el._isPour, false);
  assert.equal(el._loaded.id, "u1");
  assert.equal(buttonName(el), "Low Contact");
  assert.deepEqual((await dialog(el)).current, ["u1"]);
  await open("u_v60");
  assert.equal(el._pour.draft.ratio, "16", "the stored version");
  set("ratio", "17");
  el._act("new");
  assert.match(html(), /Discard them and start a new profile\?/);
  el._act("switch-discard");
  assert.match(html(), /data-kind="newkind"/, "then the kind");
  el._act("pick-pour");
  assert.equal(el._isNew, true);
  // A new, untouched profile: choosing another one asks nothing.
  el._act("choose", {}, "pour:u_chemex");
  assert.equal(el._pour.loaded.id, "u_chemex");
  // A pour-over profile made elsewhere: the lists are fetched again.
  be.store.push(pp("u_new", "Made elsewhere", false, { ratio: 15, temperature: 93, time_min: 120, time_max: 150, pours: [{ start: 0, share: 1 }] }));
  el._act("choose", {}, "pour:u_new");
  await flush();
  assert.equal(el._pour.loaded.id, "u_new");
  scenarios++;
}

// 11. Delete: locked while recipes use the profile ("Used by ..."), else the
// question, then the profile is gone and the first pour-over profile opens;
// the server's refusal names the recipes.
{
  const recipes = [
    { id: "r1", name: "Sunday V60", profile: "u_v60", method: "pourover" },
    { id: "r2", name: "Monday V60", profile: "u_v60", method: "pourover" },
    { id: "r3", name: "Espresso", profile: "blooming", method: "espresso" },
  ];
  const { el, be, html, open } = await make({ recipes });
  await open("u_v60");
  assert.match(html(), /data-role="in-recipes">Used by the recipes Sunday V60, Monday V60: it cannot be deleted\./);
  assert.match(html(), /data-action="delete"[^>]*disabled/);
  await open("u_chemex");
  assert.doesNotMatch(html(), /data-role="in-recipes"/);
  assert.doesNotMatch(html(), /data-action="delete"[^>]*disabled/);
  el._act("delete");
  assert.match(html(), /Delete the pour-over profile “Chemex calm”\? This cannot be undone\./);
  el._act("delete-cancel");
  assert.equal(calls(be, "pourover_profile/delete").length, 0);
  // Refused by the server (a recipe made meanwhile).
  be.deleteError = err("pour_profile_in_use", { name: "Chemex calm", recipes: "Evening" });
  el._act("delete");
  el._act("delete-ok");
  await flush();
  await flush();
  assert.match(html(), /data-role="message"[^>]*>Used by the recipe Evening: not deleted\./);
  assert.equal(el._pour.loaded.id, "u_chemex");
  be.deleteError = null;
  el._act("delete");
  el._act("delete-ok");
  await flush();
  await flush();
  assert.deepEqual(calls(be, "pourover_profile/delete").at(-1).profile, "u_chemex");
  assert.ok(!be.store.some((p) => p.id === "u_chemex"));
  assert.equal(el._pour.loaded.id, "u_v60");
  assert.match(html(), /data-role="message"[^>]*>Profile deleted/);
  // A used one that was reached through the recipes of the select: one recipe.
  be.recipes.splice(1, 1);
  await el._pRefreshUses();
  assert.match(html(), /Used by the recipe Sunday V60: it cannot be deleted\./);
  scenarios++;
}

// 12. The server's errors: at the field where it has one (share, start,
// pace), on top otherwise; a changed profile offers Reload.
{
  const { el, be, html, open, set } = await make();
  await open("u_v60");
  const ids = uids(el);
  set("ratio", "17");
  be.saveError = err("pour_profile_share_order", { n: "2" });
  await el._act("save");
  await flush();
  assert.match(errOf(html(), `${ids[1]}:share`), /share of pour 2 must be above that of the pour before it/);
  be.saveError = err("pour_profile_start_order", { n: "3" });
  await el._act("save");
  await flush();
  assert.match(errOf(html(), `${ids[2]}:start`), /Pour 3 must start later/);
  be.saveError = err("pour_profile_flow", { n: "1" });
  await el._act("save");
  await flush();
  assert.match(errOf(html(), `${ids[0]}:flow`), /pace of pour 1 is invalid/);
  be.saveError = err("pour_profile_window");
  await el._act("save");
  await flush();
  assert.match(errOf(html(), "time_max"), /target time must start before it ends/i);
  be.saveError = err("pour_profile_builtin", { name: "V60 four pours" });
  await el._act("save");
  await flush();
  assert.match(html(), /data-role="message"[^>]*>A built-in profile cannot be changed/);
  be.saveError = { code: "unknown_thing", message: "boom" };
  await el._act("save");
  await flush();
  assert.match(html(), /data-role="message"[^>]*>Could not save the profile: boom/);
  be.saveError = err("pour_profile_revision_conflict");
  await el._act("save");
  await flush();
  assert.match(html(), /data-role="message"[^>]*>This profile was changed elsewhere since it was loaded\.[^]*?data-action="reload"/);
  // Reload: the stored version, nothing of the draft left.
  be.saveError = null;
  be.store.find((p) => p.id === "u_v60").ratio = 18;
  el._act("reload");
  await flush();
  await flush();
  assert.equal(el._pour.draft.ratio, "18");
  assert.equal(el._dirty, false);
  scenarios++;
}

// 13. German: texts, decimal comma, the kind dialog, the errors.
{
  const { el, html, open, set } = await make({ language: "de", width: 390 });
  const h = html();
  const d = await dialog(el);
  assert.ok(d.groups.includes("Pourover"));
  assert.match(d.chips, />Eigene<[\s\S]*>Vorlagen</);
  assert.match(h, /data-role="type" data-type="pump">Pumpenprofil</);
  assert.match(h, /data-action="new" aria-label="Neu"/);
  await open("u_v60");
  const g = html();
  assert.match(g, /data-role="type" data-type="pour">Pourover-Profil</);
  assert.match(g, /Standard-Ratio \(1 : x\)/);
  assert.match(g, /Anteil am Endwasser/);
  assert.match(g, /Wasser bei 15 g/);
  assert.match(g, /\+48 g gießen/);
  assert.match(g, /fest, gesperrt/);
  assert.match(g, /Aufguss 4 · Ende/);
  assert.match(g, /Aufguss hinzufügen/);
  assert.match(g, /Dosis für die Vorschau/);
  assert.equal(value(g, `${uids(el)[0]}:share`), "20,00");
  assert.match(g, /pform"/);
  assert.match(g, /class="pgrid narrow"/);
  set("ratio", "21");
  el._render(true);
  assert.match(errOf(html(), "ratio"), /„Ratio“ muss zwischen 10 und 20 liegen/);
  set("ratio", "16");
  set("share", "0", uids(el)[0]);
  el._render(true);
  assert.match(errOf(html(), `${uids(el)[0]}:share`), /muss über 0 % und höchstens bei 100 % liegen/);
  set("share", "20,00", uids(el)[0]);
  el._act("new");
  assert.match(html(), /Welche Art von Profil soll es werden\?/);
  assert.match(html(), /Filterkaffee: Aufgüsse mit Start/);
  scenarios++;
}

// 14. Typing keeps the focus: while a text field has it, only the patch
// regions (header, errors, grams, chart) are replaced, not the fields.
{
  const { el, html, open, set } = await make();
  await open("u_v60");
  el._textFocused = () => true;
  const before = html();
  const input = { dataset: { action: "p-set", field: "ratio" }, value: "17" };
  el._onEvent({ target: { closest: () => ({ ...input, dataset: input.dataset }) }, stopPropagation() {} }, "input");
  assert.equal(el._pour.draft.ratio, "17");
  assert.equal(html(), before, "the field area was not rebuilt while typing");
  assert.equal(el._dirty, true);
  set("ratio", "16");
  scenarios++;
}

// 15. Theme tokens only: no literal colours in the editor's styles or in the
// markup it draws.
{
  const css = Editor.styles || "";
  assert.doesNotMatch(css, /#[0-9a-f]{3,6}\b|rgba?\(/i);
  assert.match(css, /\.kindbtn/);
  const { html, open } = await make();
  await open("u_v60");
  assert.doesNotMatch(html(), /#[0-9a-f]{3,6}\b|rgba?\(/i);
  assert.doesNotMatch(html(), /--input-fill-color|--mdc-text-field-fill-color/);
  scenarios++;
}

console.log(`card pour profile editor: ${scenarios} scenarios OK`);
