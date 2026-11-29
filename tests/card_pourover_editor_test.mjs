// Node-only test of the pour-over recipe editor card (1.1.0, decision 0061):
// registration, loading (own recipes first, built-ins read-only: only "save
// as new"), editing an own recipe (the exact websocket payload), a new
// recipe, adding / removing / moving pours (the last one without a target),
// every client check with its message at the field, the server's errors at
// the field (or on top), delete only after the confirmation, German, theme
// tokens only (no literal colours).
// Run: node tests/card_pourover_editor_test.mjs (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";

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
const Editor = customElements.get("coffee-assistant-pourover-editor");
let scenarios = 0;
const flush = () => new Promise((r) => setTimeout(r, 5));

// ---------------------------------------------------------------- backend
const LIMITS = {
  dose: { min: 5, max: 100 },
  ratio: { min: 10, max: 20, step: 0.5 },
  temperature: { min: 70, max: 100, step: 1 },
  time: { min: 10, max: 1800 },
  pours: { min: 1, max: 10 },
  flow_max: 50,
};
const entry = (id, name, p, extra = {}) => ({
  id, name, method: "pourover", builtin: false, bean: null, bean_name: null, profile: null, ratio: null,
  params: {}, grind: null, dose: null, pourover: p, ...extra,
});
const ONE = entry("builtin_one_and_done", "One and Done", {
  dose: 15, ratio: 15, temperature: 93, time_min: 120, time_max: 150,
  pours: [
    { start: 0, target: 45, flow_min: 5, flow_max: 10 },
    { start: 30, target: 90, flow_min: 5, flow_max: 10 },
    { start: 60, flow_min: 9, flow_max: 10 },
  ],
}, { builtin: true });
const TWO = entry("builtin_two_and_done", "Two and Done", {
  dose: 30, ratio: 15, temperature: 87, time_min: 120, time_max: 130,
  pours: [{ start: 0, target: 90, flow_min: 4, flow_max: 6 }, { start: 20, target: 155 }, { start: 40, target: 205 }, { start: 60 }],
}, { builtin: true });
const MINE = entry("r1", "Morning V60", {
  dose: 18, ratio: 16.5, temperature: 94, time_min: 150, time_max: 195,
  pours: [{ start: 0, target: 50 }, { start: 45, target: 150, flow_min: 3, flow_max: 6 }, { start: 90 }],
}, { bean: "b1", bean_name: "Ethiopia", grind: 12 });
const ESPRESSO = { id: "e1", name: "Standard", method: "espresso", builtin: false, bean: "b2", bean_name: "Brazil", profile: "p", ratio: 2, params: {}, grind: null, dose: 18 };

function makeBackend() {
  const store = [JSON.parse(JSON.stringify(MINE)), JSON.parse(JSON.stringify(ESPRESSO)), ONE, TWO];
  const calls = [];
  const services = [];
  const be = {
    calls, services, store, saveError: null, deleteError: null,
    async callWS(msg) {
      calls.push(JSON.parse(JSON.stringify(msg)));
      if (msg.type === "coffee_assistant/recipes") {
        return {
          entry_id: "entry1", recipes: JSON.parse(JSON.stringify(store)), active: null, pourover_running: null,
          pourover_limits: LIMITS, current: { bean: "b2", bean_name: "Brazil" },
        };
      }
      if (msg.type === "coffee_assistant/recipe/save_pourover") {
        if (be.saveError) throw be.saveError;
        const { type: _t, language: _l, entity_id: _e, recipe_id: rid, ...fields } = msg;
        const names = store.map((r) => r.name.toLowerCase());
        const clash = names.includes(fields.name.toLowerCase()) && !(rid && store.find((r) => r.id === rid).name.toLowerCase() === fields.name.toLowerCase());
        if (clash) throw { code: "recipe_name_taken", message: "recipe_name_taken", translation_key: "recipe_name_taken", translation_placeholders: { name: fields.name, max: "60" } };
        const { name, bean, grind, ...pour } = fields;
        const next = entry(rid || `new${store.length}`, name, pour, { bean, bean_name: bean ? "Ethiopia" : null, grind: grind ?? null });
        const i = store.findIndex((r) => r.id === rid);
        if (i >= 0) store[i] = next;
        else store.splice(store.length - 2, 0, next);
        return { entry_id: "entry1", created: i < 0, recipe: JSON.parse(JSON.stringify(next)) };
      }
      throw { code: "unknown_command" };
    },
  };
  return be;
}

function makeHass(be, language = "en") {
  return {
    language, locale: { language }, states: {}, entities: {},
    callWS: (msg) => be.callWS(msg),
    callService: async (domain, service, data) => {
      be.services.push({ domain, service, data: JSON.parse(JSON.stringify(data)) });
      if (be.deleteError) throw be.deleteError;
      be.store.splice(be.store.findIndex((r) => r.id === data.recipe), 1);
    },
  };
}

async function make({ language = "en", width = 900, config = {} } = {}) {
  const be = makeBackend();
  const el = new Editor();
  el._width = width;
  el.setConfig({ type: "custom:coffee-assistant-pourover-editor", entity: "sensor.x", ...config });
  el.hass = makeHass(be, language);
  await flush();
  await flush();
  const set = async (field, value, uid) => {
    el._act("set", { field, ...(uid ? { uid } : {}) }, value);
    await flush();
  };
  return { el, be, html: () => el.shadowRoot.innerHTML, set };
}
const saves = (be) => be.calls.filter((c) => c.type === "coffee_assistant/recipe/save_pourover");
// The message of a field's error ("" if none).
const errOf = (html, key) => {
  const m = new RegExp(`data-error="${key.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"[^>]*>(?:<svg.*?</svg>)?<span>(.*?)</span>`, "s").exec(html);
  return m ? m[1].replaceAll("&quot;", '"').replaceAll("&#39;", "'") : "";
};
const uids = (el) => el._draft.pours.map((p) => p.uid);

// 1. Registration and the card picker.
{
  assert.ok(Editor, "coffee-assistant-pourover-editor is defined");
  const entryOf = window.customCards.find((c) => c.type === "coffee-assistant-pourover-editor");
  assert.ok(entryOf && entryOf.name && entryOf.description);
  assert.deepEqual(Editor.getStubConfig(), { type: "custom:coffee-assistant-pourover-editor" });
  assert.ok(window.customCards.some((c) => c.type === "coffee-assistant-profile-editor"), "the profile editor stays");
  scenarios++;
}

// 2. Loading: the recipes of the scale, own pour-over recipes first (no
// espresso recipe), the first one shown; the beans from the answer.
{
  const { el, be, html } = await make();
  assert.deepEqual(be.calls[0], { type: "coffee_assistant/recipes", entity_id: "sensor.x", language: "en" });
  assert.equal(el._selected, "r1");
  const h = html();
  assert.match(h, /<option value="r1" selected>Morning V60<\/option>/);
  assert.match(h, /<option value="builtin_one_and_done">One and Done<\/option>/);
  assert.doesNotMatch(h, /Standard/, "an espresso recipe is no pour-over recipe");
  assert.ok(h.indexOf("Morning V60") < h.indexOf("One and Done"), "own first");
  assert.match(h, /data-f="name" value="Morning V60"/);
  assert.match(h, /data-f="dose" value="18"/);
  assert.match(h, /data-f="ratio" value="16.5"/);
  assert.match(h, /data-f="temperature" value="94"/);
  assert.match(h, /data-f="time_min" value="2:30"/);
  assert.match(h, /data-f="time_max" value="3:15"/);
  assert.match(h, /<option value="b1" selected>Ethiopia<\/option>/);
  assert.match(h, /<option value="b2">Brazil<\/option>/, "the current bean is offered too");
  // Three pours: the last one shows the end weight instead of a target.
  assert.equal((h.match(/data-role="pour"/g) || []).length, 3);
  assert.match(h, /data-role="end-target"[^]*?End = dose × ratio = 297 g/);
  assert.match(h, /data-action="save"/);
  assert.match(h, /data-action="save-new"/);
  assert.match(h, /data-action="delete"/);
  assert.doesNotMatch(h, /data-role="badge-modified"/);
  // The configured recipe is the one shown at the start.
  const cfg = await make({ config: { recipe: "Two and Done" } });
  assert.equal(cfg.el._selected, "builtin_two_and_done");
  // No scale / failing list.
  const bad = makeBackend();
  bad.callWS = async () => { throw { code: "not_found" }; };
  const e2 = new Editor();
  e2.setConfig({ type: "custom:coffee-assistant-pourover-editor" });
  e2.hass = makeHass(bad);
  await flush();
  assert.match(e2.shadowRoot.innerHTML, /No Coffee Assistant scale found/);
  scenarios++;
}

// 3. A built-in recipe: read only (fields locked, no Save, no Delete), only
// "save as new": a copy named "(copy)", without recipe_id.
{
  const { el, be, html } = await make();
  el._act("choose", {}, "builtin_one_and_done");
  await flush();
  let h = html();
  assert.equal(el._readOnly, true);
  assert.match(h, /data-role="badge-builtin"/);
  assert.match(h, /data-role="readonly"/);
  assert.doesNotMatch(h, /data-action="save"/);
  assert.doesNotMatch(h, /data-action="delete"/);
  assert.match(h, /data-action="save-new"/);
  assert.match(h, /data-f="name" value="One and Done" readonly/);
  assert.match(h, /<select data-action="bean" data-f="bean" disabled>/);
  assert.match(h, /data-action="add" disabled/);
  assert.match(h, /data-action="remove" data-uid="u\d+" aria-label="Remove pour" title="Remove pour" disabled/);
  // Edits and saving are refused.
  el._act("set", { field: "dose" }, "99");
  await el._act("save");
  await el._act("delete");
  el._act("add");
  assert.equal(el._draft.dose, "15");
  assert.equal(saves(be).length, 0);
  assert.equal(el._confirm, false);
  await el._act("save-new");
  await flush();
  assert.equal(saves(be).length, 1);
  assert.deepEqual(saves(be)[0], {
    type: "coffee_assistant/recipe/save_pourover", entity_id: "sensor.x", language: "en",
    name: "One and Done (copy)", bean: null, dose: 15, ratio: 15, temperature: 93, time_min: 120, time_max: 150,
    pours: [
      { start: 0, target: 45, flow_min: 5, flow_max: 10 },
      { start: 30, target: 90, flow_min: 5, flow_max: 10 },
      { start: 60, flow_min: 9, flow_max: 10 },
    ],
  });
  // The copy is shown afterwards, editable.
  assert.equal(el._readOnly, false);
  assert.equal(el._draft.name, "One and Done (copy)");
  assert.match(html(), /data-role="message">[^]*Saved as a new recipe/);
  // A second copy of the built-in gets the next free name.
  el._act("choose", {}, "builtin_one_and_done");
  await el._act("save-new");
  await flush();
  assert.equal(saves(be)[1].name, "One and Done (copy 2)");
  scenarios++;
}

// 4. Editing an own recipe: the exact payload (the grind stays), the list is
// read again, the "modified" badge follows the changes.
{
  const { el, be, html, set } = await make();
  await set("dose", "16");
  assert.match(html(), /data-role="badge-modified"/);
  await set("ratio", "16,5");
  await set("temperature", "95");
  await set("tmin", "160");
  await set("tmax", "3:20");
  await set("name", "  Morning V60 light ");
  el._act("bean", {}, "b2");
  const p1 = el._draft.pours[1];
  await set("target", "140,5", p1.uid);
  await set("fmax", "7", p1.uid);
  await set("start", "0:50", p1.uid);
  await el._act("save");
  await flush();
  assert.equal(saves(be).length, 1);
  assert.deepEqual(saves(be)[0], {
    type: "coffee_assistant/recipe/save_pourover", entity_id: "sensor.x", language: "en", recipe_id: "r1",
    name: "Morning V60 light", bean: "b2", grind: 12, dose: 16, ratio: 16.5, temperature: 95, time_min: 160, time_max: 200,
    pours: [{ start: 0, target: 50 }, { start: 50, target: 140.5, flow_min: 3, flow_max: 7 }, { start: 90 }],
  });
  assert.equal(be.calls.filter((c) => c.type === "coffee_assistant/recipes").length, 2, "the list is read again");
  assert.equal(el._selected, "r1");
  assert.equal(el._draft.name, "Morning V60 light");
  assert.equal(el._dirty, false);
  assert.match(html(), /data-role="message">[^]*Saved/);
  assert.doesNotMatch(html(), /data-role="badge-modified"/);
  // Typing alone (input events) moves the draft without a redraw; a change redraws.
  const before = html();
  el.shadowRoot.fire("input", { target: { closest: () => ({ dataset: { action: "set", field: "dose" }, value: "17" }) } });
  assert.equal(el._draft.dose, "17");
  assert.equal(html(), before);
  el.shadowRoot.fire("change", { target: { closest: () => ({ dataset: { action: "set", field: "dose" }, value: "17" }) } });
  await flush();
  assert.match(html(), /data-f="dose" value="17"/);
  assert.match(html(), /data-role="badge-modified"/);
  scenarios++;
}

// 5. A new recipe: sensible start values, no recipe_id, no grind; the list
// then shows it.
{
  const { el, be, html, set } = await make();
  el._act("choose", {}, "__new__");
  await flush();
  assert.equal(el._isNew, true);
  assert.match(html(), /New pour-over recipe \(not saved yet\)/);
  assert.doesNotMatch(html(), /data-action="delete"/);
  assert.doesNotMatch(html(), /data-action="save-new"/);
  assert.equal(el._draft.name, "New pour-over recipe");
  await set("name", "Evening");
  await el._act("save");
  await flush();
  assert.deepEqual(saves(be)[0], {
    type: "coffee_assistant/recipe/save_pourover", entity_id: "sensor.x", language: "en",
    name: "Evening", bean: null, dose: 15, ratio: 15, temperature: 93, time_min: 120, time_max: 150,
    pours: [{ start: 0, target: 45 }, { start: 30 }],
  });
  assert.ok(!("recipe_id" in saves(be)[0]));
  assert.equal(el._selected, "new4");
  assert.match(html(), /Saved as a new recipe/);
  assert.match(html(), /data-action="delete"/);
  scenarios++;
}

// 6. Pours: add (the former last one gets a target, the start 30 s later),
// remove (the last never keeps a target, the first starts at 0:00), move
// (start and target stay with the position, the pace moves), at most 10.
{
  const { el, html } = await make();
  const d = () => el._draft.pours.map((p) => [p.start, p.target, p.fmin, p.fmax]);
  assert.deepEqual(d(), [["0:00", "50", "", ""], ["0:45", "150", "3", "6"], ["1:30", "", "", ""]]);
  el._act("add");
  assert.deepEqual(d()[2], ["1:30", "225", "", ""], "halfway between 150 and 297, in 5 g steps");
  assert.deepEqual(d()[3], ["2:00", "", "", ""]);
  assert.equal((html().match(/data-role="pour"/g) || []).length, 4);
  assert.match(html(), /data-role="end-target"[^]*?297 g/);
  assert.equal((html().match(/data-role="end-target"/g) || []).length, 1, "only the last one has no target field");
  assert.equal(Object.keys(el._errors()).length, 0);
  // Move: the second pour's pace goes down, start and target stay.
  const [a, b] = uids(el);
  el._act("down", { uid: b });
  assert.deepEqual(d()[1], ["0:45", "150", "", ""]);
  assert.deepEqual(d()[2], ["1:30", "225", "3", "6"]);
  el._act("up", { uid: uids(el)[2] }); // the third pour moves its pace back up
  assert.deepEqual(d()[1], ["0:45", "150", "3", "6"]);
  el._act("up", { uid: a }); // the first one cannot go up
  assert.deepEqual(d()[0], ["0:00", "50", "", ""]);
  assert.match(html(), new RegExp(`data-action="up" data-uid="${a}"[^>]*disabled`));
  // Remove the last: the one before loses its target; remove the first: the next starts at 0:00.
  const last = uids(el)[3];
  el._act("remove", { uid: last });
  assert.deepEqual(d()[2], ["1:30", "", "", ""]);
  el._act("remove", { uid: a });
  assert.deepEqual(d(), [["0:00", "150", "3", "6"], ["1:30", "", "", ""]]);
  // At most 10: the button locks.
  while (el._draft.pours.length < 10) el._act("add");
  assert.match(html(), /data-action="add" disabled/);
  el._act("add");
  assert.equal(el._draft.pours.length, 10);
  // Without a pour: the count error.
  for (const u of uids(el)) el._act("remove", { uid: u });
  assert.match(errOf(html(), "pours"), /A pour-over recipe has 1 to 10 pours\./);
  scenarios++;
}

// 7. Every client check, with its message at the field.
{
  const { el, html, set } = await make();
  const [p0, p1, p2] = uids(el);
  // name
  await set("name", "   ");
  assert.equal(errOf(html(), "name"), "Enter a name for the recipe.");
  await set("name", "x".repeat(61));
  assert.equal(errOf(html(), "name"), "The recipe name is longer than 60 characters.");
  await set("name", "Fine");
  assert.equal(errOf(html(), "name"), "");
  // numbers and ranges
  await set("dose", "abc");
  assert.equal(errOf(html(), "dose"), "“Reference dose” must be a number.");
  await set("dose", "4");
  assert.equal(errOf(html(), "dose"), "“Reference dose” must be between 5 and 100.");
  await set("dose", "18");
  await set("ratio", "9");
  assert.equal(errOf(html(), "ratio"), "“Ratio” must be between 10 and 20.");
  await set("ratio", "16.5");
  await set("temperature", "101");
  assert.equal(errOf(html(), "temperature"), "“Temperature” must be between 70 and 100.");
  await set("temperature", "94");
  // time window
  await set("tmin", "0:05");
  assert.equal(errOf(html(), "time_min"), "“Target time from” must be between 0:10 and 30:00.");
  await set("tmin", "2:99");
  assert.equal(errOf(html(), "time_min"), "“Target time from” must be a number.");
  await set("tmin", "3:30");
  await set("tmax", "3:30");
  assert.equal(errOf(html(), "time_max"), "The target time must start before it ends.");
  await set("tmin", "150");
  assert.equal(errOf(html(), "time_max"), "");
  // pours
  await set("start", "0:05", p0);
  assert.equal(errOf(html(), `${p0}:start`), "The first pour starts at 0:00.");
  await set("start", "0", p0);
  await set("start", "0:40", p2);
  await set("start", "0:45", p1);
  assert.equal(errOf(html(), `${p2}:start`), "Pour 3 must start later than the pour before it.");
  await set("start", "1:30", p2);
  await set("start", "x", p1);
  assert.equal(errOf(html(), `${p1}:start`), "“Pour 2 · start” must be a number.");
  await set("start", "0:45", p1);
  await set("target", "", p0);
  assert.equal(errOf(html(), `${p0}:target`), "Pour 1 needs a target weight (only the last pour has none).");
  await set("target", "x", p0);
  assert.equal(errOf(html(), `${p0}:target`), "“Pour 1 · target weight” must be a number.");
  await set("target", "160", p0);
  assert.equal(errOf(html(), `${p1}:target`), "The target weight of pour 2 must be above that of the pour before it.");
  await set("target", "300", p1);
  assert.equal(errOf(html(), `${p1}:target`), "The target weight of pour 2 must be below the final water weight (297 g).");
  await set("target", "50", p0);
  await set("target", "150", p1);
  assert.equal(Object.keys(el._errors()).length, 0);
  // pace band
  await set("fmin", "7", p1);
  assert.match(errOf(html(), `${p1}:fmin`.replace(":fmin", ":flow")), /^The pace of pour 2 is invalid/);
  await set("fmin", "0", p1);
  assert.match(errOf(html(), `${p1}:flow`), /^The pace of pour 2 is invalid/);
  await set("fmin", "3", p1);
  await set("fmax", "51", p1);
  assert.match(errOf(html(), `${p1}:flow`), /at most 50 g\/s/);
  await set("fmax", "x", p1);
  assert.equal(errOf(html(), `${p1}:flow`), "“Pour 2 · fastest pace” must be a number.");
  await set("fmax", "", p1);
  await set("fmin", "", p1);
  assert.equal(Object.keys(el._errors()).length, 0);
  // The field and its pour are marked.
  await set("dose", "4");
  assert.match(html(), /class="text invalid"[^>]*data-field="dose"/);
  assert.match(html(), /aria-invalid="true" aria-describedby="e-dose"/);
  await set("start", "x", p1);
  assert.match(html(), new RegExp(`<li class="pour bad" data-role="pour" data-uid="${p1}"`));
  // Limits from the answer: the dose range follows pourover_limits.
  const lim = await make();
  lim.el._list.pourover_limits = { ...LIMITS, dose: { min: 5, max: 10 } };
  await lim.set("dose", "18");
  assert.equal(errOf(lim.html(), "dose"), "“Reference dose” must be between 5 and 10.");
  // Saving with a check failing sends nothing, says so on top.
  const { el: e2, be, html: h2, set: s2 } = await make();
  await s2("dose", "4");
  await e2._act("save");
  await e2._act("save-new");
  assert.equal(saves(be).length, 0);
  assert.match(h2(), /data-role="message">[^]*Fix the marked fields first\./);
  scenarios++;
}

// 8. The server's errors at the field they belong to; unknown ones on top;
// a change clears them.
{
  const { el, be, html, set } = await make();
  const [p0, p1, p2] = uids(el);
  const fail = async (code, vars = {}, message) => {
    be.saveError = { code, message: message ?? code, translation_key: code, translation_placeholders: vars };
    await el._act("save");
    await flush();
  };
  await fail("recipe_name_taken", { name: "Morning V60", max: "60" });
  assert.equal(errOf(html(), "name"), "A recipe “Morning V60” already exists.");
  assert.doesNotMatch(html(), /data-role="message"/);
  await set("name", "Other");
  assert.equal(errOf(html(), "name"), "", "a change clears the server's message");
  await fail("recipe_name_reserved", { name: "none" });
  assert.equal(errOf(html(), "name"), "“none” is not allowed as a recipe name.");
  await fail("recipe_name_empty");
  assert.equal(errOf(html(), "name"), "Enter a name for the recipe.");
  await fail("recipe_name_too_long", { max: "60" });
  assert.match(errOf(html(), "name"), /longer than 60/);
  await fail("recipe_bean_unknown", { bean: "b1" });
  assert.equal(errOf(html(), "bean"), "There is no such bean any more.");
  await fail("recipe_pour_range", { field: "dose", min: "5", max: "100" });
  assert.equal(errOf(html(), "dose"), "“Reference dose” must be between 5 and 100.");
  await fail("recipe_pour_number", { field: "pours[2].target" });
  assert.equal(errOf(html(), `${p1}:target`), "“Pour 2 · target weight” must be a number.");
  await fail("recipe_pour_number", { field: "time_max" });
  assert.equal(errOf(html(), "time_max"), "“Target time to” must be a number.");
  await fail("recipe_pour_window");
  assert.equal(errOf(html(), "time_max"), "The target time must start before it ends.");
  await fail("recipe_pour_count", { min: "1", max: "10" });
  assert.match(errOf(html(), "pours"), /1 to 10 pours/);
  await fail("recipe_pour_first_start");
  assert.equal(errOf(html(), `${p0}:start`), "The first pour starts at 0:00.");
  await fail("recipe_pour_start_order", { n: "3" });
  assert.match(errOf(html(), `${p2}:start`), /^Pour 3 must start later/);
  await fail("recipe_pour_target_missing", { n: "1" });
  assert.match(errOf(html(), `${p0}:target`), /^Pour 1 needs a target/);
  await fail("recipe_pour_target_order", { n: "2" });
  assert.match(errOf(html(), `${p1}:target`), /^The target weight of pour 2 must be above/);
  await fail("recipe_pour_target_total", { n: "2", total: "297" });
  assert.match(errOf(html(), `${p1}:target`), /final water weight \(297 g\)/);
  await fail("recipe_pour_flow", { n: "2" });
  assert.match(errOf(html(), `${p1}:flow`), /^The pace of pour 2 is invalid/);
  // On top: no field of the editor / unknown code / no code at all.
  await fail("recipe_unknown", { recipe: "r1" });
  assert.match(html(), /data-role="message">[^]*This recipe no longer exists\./);
  assert.equal(errOf(html(), "name"), "");
  await fail("recipe_pour_unknown_field", { field: "pours[1].x" });
  assert.match(html(), /data-role="message">[^]*“pours\[1\]\.x” is not a field of a pour\./);
  await fail("recipe_pour_number", { field: "grind" });
  assert.match(html(), /data-role="message">[^]*“Grind setting” must be a number\./);
  be.saveError = { code: "home_assistant_error", message: "boom" };
  await el._act("save");
  assert.match(html(), /data-role="message">[^]*Not saved: boom/);
  // Nothing was stored, the draft is as it was.
  assert.equal(el._draft.name, "Other");
  assert.equal(el._busy, false);
  scenarios++;
}

// 9. Delete: only after the confirmation (the only one); cancel keeps it;
// a refusal is shown; afterwards the list is read again.
{
  const { el, be, html } = await make();
  el._act("delete");
  assert.match(html(), /data-role="confirm"/);
  assert.match(html(), /Delete “Morning V60”\? This cannot be undone\./);
  assert.equal(be.services.length, 0, "nothing deleted before the confirmation");
  el._act("delete-cancel");
  assert.doesNotMatch(html(), /data-role="confirm"/);
  assert.equal(be.services.length, 0);
  // Saving and "save as new" ask nothing.
  await el._act("save");
  await el._act("save-new");
  await flush();
  assert.equal(be.services.length, 0);
  assert.doesNotMatch(html(), /data-role="confirm"/);
  el._act("choose", {}, "r1");
  el._act("delete");
  be.deleteError = { code: "recipe_builtin", message: "x", translation_key: "recipe_builtin", translation_placeholders: { recipe: "r1" } };
  await el._act("delete-ok");
  assert.deepEqual(be.services, [{ domain: "coffee_assistant", service: "delete_recipe", data: { config_entry_id: "entry1", recipe: "r1" } }]);
  assert.match(html(), /data-role="message">[^]*A built-in recipe cannot be changed\./);
  assert.doesNotMatch(html(), /data-role="confirm"/);
  be.deleteError = null;
  el._act("delete");
  const reads = be.calls.filter((c) => c.type === "coffee_assistant/recipes").length;
  await el._act("delete-ok");
  await flush();
  assert.equal(be.services.length, 2);
  assert.equal(be.calls.filter((c) => c.type === "coffee_assistant/recipes").length, reads + 1);
  assert.equal(be.store.some((r) => r.id === "r1"), false);
  assert.notEqual(el._selected, "r1");
  assert.doesNotMatch(html(), /data-role="confirm"/);
  scenarios++;
}

// 10. German, the phone layout.
{
  const { el, html } = await make({ language: "de", width: 390 });
  const h = html();
  assert.match(h, /<span class="lbl">Rezept<\/span>/);
  assert.match(h, />Speichern<\/button>/);
  assert.match(h, /<span>Als neu speichern<\/span>/);
  assert.match(h, /aria-label="Rezept löschen"/);
  assert.match(h, /Referenzdosis/);
  assert.match(h, /Zielzeit von/);
  assert.match(h, /Aufguss 1/);
  assert.match(h, /Zielgewicht/);
  assert.match(h, /Ende = Dosis × Ratio = 297 g/);
  assert.match(h, /Eigene Rezepte/);
  assert.match(h, /Eingebaute Rezepte/);
  assert.match(h, /Aufguss hinzufügen/);
  assert.match(h, /class="head narrow"/);
  // A decimal comma in the fields; errors in German.
  assert.match(h, /data-f="ratio" value="16,5"/);
  el._act("set", { field: "dose" }, "4");
  await flush();
  assert.equal(errOf(html(), "dose"), "„Referenzdosis“ muss zwischen 5 und 100 liegen.");
  el._act("set", { field: "name" }, "");
  await flush();
  assert.equal(errOf(html(), "name"), "Gib dem Rezept einen Namen.");
  el._act("choose", {}, "builtin_two_and_done");
  assert.match(html(), />eingebaut</);
  assert.match(html(), /Ein eingebautes Rezept lässt sich nicht ändern\./);
  // Server error in German at the field.
  el._act("choose", {}, "r1");
  const be = el._hass;
  be.callWS = async () => {
    throw { code: "recipe_pour_target_total", message: "x", translation_placeholders: { n: "2", total: "297" } };
  };
  await el._act("save");
  assert.match(errOf(html(), `${uids(el)[1]}:target`), /^Das Zielgewicht von Aufguss 2 muss unter dem Endgewicht \(297 g\) liegen\./);
  const dec = Editor.math;
  assert.equal(dec.pourTime("2:30"), 150);
  assert.equal(dec.pourTime("90"), 90);
  assert.equal(dec.pourTime("1:5.5"), 65.5);
  assert.equal(dec.pourTime("1:75"), null);
  assert.equal(dec.pourNum("15,5"), 15.5);
  assert.equal(dec.pourNum("1e3"), null);
  assert.equal(dec.pourFmtTime(150), "2:30");
  assert.equal(dec.pourFmtTime(65.5), "1:05.5");
  scenarios++;
}

// 11. The list follows the recipe select's options (not over unsaved
// changes); the card works without a registry.
{
  const { el, be } = await make();
  const ents = { "select.recipe": { platform: "coffee_assistant", translation_key: "recipe", device_id: "d1" } };
  const hass = (opts) => ({ ...makeHass(be), entities: ents, states: { "select.recipe": { state: "x", attributes: { options: opts } } } });
  el._config = { ...el._config, device_id: "d1" };
  el.hass = hass(["a"]);
  const reads = () => be.calls.filter((c) => c.type === "coffee_assistant/recipes").length;
  const r0 = reads();
  el.hass = hass(["a", "b"]);
  await flush();
  assert.equal(reads(), r0 + 1, "reloaded after the options changed");
  await el._set({ field: "dose" }, "17");
  el.hass = hass(["a", "b", "c"]);
  await flush();
  assert.equal(reads(), r0 + 1, "not over unsaved changes");
  assert.equal(el._draft.dose, "17");
  scenarios++;
}

// 12. Theme tokens only: no literal colours, no input fill tokens, no card-mod.
{
  const css = Editor.styles;
  assert.doesNotMatch(css, /#[0-9a-f]{3,6}\b|rgba?\(|hsla?\(/i);
  assert.doesNotMatch(css, /input-fill-color|mdc-text-field-fill-color|card-mod/);
  for (const m of css.matchAll(/var\((--[a-z-]+)/g)) {
    assert.ok(
      ["--primary-text-color", "--secondary-text-color", "--card-background-color", "--primary-color", "--text-primary-color", "--error-color", "--warning-color", "--ha-font-family-body", "--ha-font-weight-medium"].includes(m[1]),
      `token ${m[1]}`,
    );
  }
  assert.match(css, /color-mix\(in srgb, var\(--primary-text-color\)/);
  const { html } = await make();
  assert.doesNotMatch(html(), /style="[^"]*#[0-9a-f]{3,6}/i);
  scenarios++;
}

// 13. T5 follow-up: the recipes answer's `beans` (all beans of the station, in
// the bean select's order) are the editor's bean list: a bean no recipe uses
// and that is not the current one is offered, in the answer's order, and is
// sent as the recipe's bean.
{
  const be = makeBackend();
  const inner = be.callWS;
  const BEANS = [{ id: "b3", name: "Kenya" }, { id: "b1", name: "Ethiopia" }, { id: "b2", name: "Brazil" }];
  be.callWS = async (msg) => {
    const r = await inner(msg);
    return msg.type === "coffee_assistant/recipes" ? { ...r, beans: BEANS } : r;
  };
  const el = new Editor();
  el.setConfig({ type: "custom:coffee-assistant-pourover-editor", entity: "sensor.x" });
  el.hass = makeHass(be);
  await flush();
  await flush();
  const h = el.shadowRoot.innerHTML;
  const opts = [...h.matchAll(/<option value="(b\d)"[^>]*>([^<]*)<\/option>/g)].map((m) => [m[1], m[2]]);
  assert.deepEqual(opts, [["b3", "Kenya"], ["b1", "Ethiopia"], ["b2", "Brazil"]], "answer order, all beans");
  assert.match(h, /<option value="b1" selected>Ethiopia<\/option>/);
  el._act("bean", {}, "b3");
  await el._act("save");
  await flush();
  const sent = saves(be).at(-1);
  assert.equal(sent.bean, "b3", "a bean with no recipe is saved");
  scenarios++;
}

console.log(`card pourover editor: ${scenarios} scenarios OK`);
