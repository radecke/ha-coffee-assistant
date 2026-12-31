// Node-only test of the profile editor and the profile preview with a
// pressure sensor (1.2.0a1): the Pressure pump kind, the flow limit, the
// pressure cap, the Pressure exit, the summary line, the preview (blue,
// height from the machine maximum, chips), the colour system, and "no
// sensor = nothing new". Run: node tests/card_pressure_editor_test.mjs
// (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";
import fs from "node:fs";
import { choicesFor, dialog } from "./card_editor_pick.mjs";

class FakeHTMLElement {
  constructor() {
    this.style = {};
    this.events = [];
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
      querySelectorAll: () => [],
      querySelector: () => null,
    };
    return this.shadowRoot;
  }
  dispatchEvent(ev) { this.events.push(ev); return true; }
}
const registry = new Map();
globalThis.HTMLElement = FakeHTMLElement;
globalThis.customElements = { get: (n) => registry.get(n), define: (n, c) => registry.set(n, c), whenDefined: (n) => Promise.resolve(registry.get(n)) };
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
const Brew = customElements.get("coffee-assistant-brew-card");
const M = Editor.math;
const B = Brew.math;
let scenarios = 0;
const flush = () => new Promise((r) => setTimeout(r, 5));
const text = (html) => html.replace(/<[^>]*>/g, "").replace(/\s+/g, " ");

const LIMITS = {
  label_max: 60, phases_max: 20, targets_max: 8, duration_max: 600, power_max: 100, flow_max: 10,
  weight_min: 1, weight_max: 500, ratio_max: 20, pressure_min: 0.5, pressure_max: 12, pressure_step: 0.5,
};
// "Classic 9 bar" as an own copy, plus a flow phase with a cap and a power phase.
const CLASSIC = {
  label: "Classic 9 bar (copy)", type: "pro", x_format: 2,
  phases: [
    { name: "Pre-infusion", duration: 12, pump: { target: "pressure", pressure: 3 }, targets: [{ type: "pressure", operator: "gte", value: 2.8 }, { type: "volumetric", operator: "gte", value: 1 }] },
    { name: "Extraction", duration: 30, pump: { target: "pressure", pressure: 9, flow: 4 }, transition: { type: "ease-in", duration: 2 }, targets: [{ type: "ratio", operator: "gte", value: 2 }] },
    { name: "Finish", duration: 15, pump: { target: "flow", flow: 2, pressure: 8 } },
    { name: "Power", duration: 10, pump: { target: "power", power: 70, pressure: 7 } },
    { name: "Plain", duration: 10, pump: 60 },
  ],
  x_params: [{ key: "p_pre_pressure", phase: 0, field: "pressure" }],
};

function definition(def) {
  return {
    label: def.label, name: def.label, revision: "x", builtin: false, standard: false, throttle: null,
    phases: def.phases.map((p) => {
      const pump = p.pump;
      const obj = pump && typeof pump === "object";
      const out = {
        name: p.name, key: p.name, duration: p.duration,
        power: !obj ? pump : pump.target === "power" ? pump.power : pump.target === "pause" ? 0 : null,
        pause: !!(obj && pump.target === "pause"),
        flow: obj && pump.target === "flow" ? pump.flow : null,
        transition: (p.transition && p.transition.type) || "instant",
        transition_duration: (p.transition && p.transition.duration) || 0,
        targets: (p.targets || []).map((t) => ({ type: t.type, operator: t.operator || "gte", value: t.value })),
      };
      if (obj && pump.target === "pressure") {
        out.pressure = pump.pressure;
        if (pump.flow != null) out.flow_limit = pump.flow;
      } else if (obj && pump.pressure != null) out.pressure_cap = pump.pressure;
      return out;
    }),
  };
}

function backend({ sensor = true, unavailable = null } = {}) {
  const calls = [];
  const info = sensor ? { pressure_sensor: true, max_pressure: 9 } : {};
  const be = {
    calls,
    async callWS(msg) {
      calls.push(JSON.parse(JSON.stringify(msg)));
      const type = msg.type.replace("coffee_assistant/", "");
      const get = () => ({ id: "u1", label: "classic", name: "Classic 9 bar (copy)", builtin: false, revision: "r1", copyable: true, recipe_overrides: null, recipes: [], draft: JSON.parse(JSON.stringify(CLASSIC)), preview: { ...definition(CLASSIC), ...info }, pump_min: 40, full_flow: 5, auto_stop_target: true, limits: LIMITS, ...info });
      if (type === "choices") return choicesFor((await be.callWS({ type: "coffee_assistant/profile/list" })).profiles);
      if (type === "profile/list") {
        return {
          profiles: [
            { id: "u1", label: "classic", name: "Classic 9 bar (copy)", builtin: false, revision: "r1" },
            { id: "u2", label: "other", name: unavailable ? "With pressure" : "Other", builtin: false, revision: "r2", ...(unavailable ? { unavailable } : {}) },
          ],
          active: "u1",
        };
      }
      if (type === "profile/get") return get();
      if (type === "profile/validate") return { valid: true, errors: [] };
      if (type === "profile/preview") return { valid: true, errors: [], profile: definition(msg.profile), pump_min: 40, full_flow: 5, auto_stop_target: true, ...info };
      throw { code: "unknown_command" };
    },
  };
  return be;
}

async function makeEditor(opts = {}) {
  const be = backend(opts);
  const el = new Editor();
  el._debounceMs = 0;
  el._width = opts.width || 900;
  el.setConfig({ type: "custom:coffee-assistant-profile-editor" });
  el.hass = { language: opts.language || "en", locale: { language: opts.language || "en" }, states: {}, entities: {}, callWS: (m) => be.callWS(m) };
  await flush();
  await flush();
  return { el, be, html: () => el.shadowRoot.innerHTML };
}
const lastOf = (be, type) => [...be.calls].reverse().find((c) => c.type === `coffee_assistant/${type}`);

// 1. Draft helpers: power with a cap is the object form, a plain power stays a number.
{
  assert.equal(M.editorPower({ pump: 70 }), 70);
  assert.equal(M.editorPower({ pump: { target: "power", power: 70, pressure: 7 } }), 70);
  assert.equal(M.editorCap({ pump: { target: "power", power: 70, pressure: 7 } }), 7);
  assert.equal(M.editorCap({ pump: { target: "flow", flow: 2, pressure: 8 } }), 8);
  assert.equal(M.editorCap({ pump: { target: "pressure", pressure: 9 } }), null, "a pressure phase has no cap");
  assert.equal(M.editorCap({ pump: 60 }), null);
  assert.equal(M.editorPumpMode({ pump: { target: "pressure", pressure: 9 } }), "pressure");
  assert.equal(M.editorPumpMode({ pump: { target: "power", power: 70, pressure: 7 } }), "power");
  assert.deepEqual(M.editorWithCap({ pump: 70 }, 6), { target: "power", power: 70, pressure: 6 });
  assert.equal(M.editorWithCap({ pump: { target: "power", power: 70, pressure: 6 } }, null), 70);
  assert.deepEqual(M.editorWithCap({ pump: { target: "flow", flow: 2, pressure: 6 } }, null), { target: "flow", flow: 2 });
  scenarios++;
}

// 2. With a sensor: Pressure next to Power / Flow / Pause; value in bar, switch "adjustable in recipe",
//    the hint, "Max. flow" with its switch and hint; pressure color classes.
{
  const { el, html } = await makeEditor();
  const h = html();
  assert.match(h, /data-action="pump-mode" data-value="pressure"[^>]*class="prs on"/);
  assert.match(h, /data-action="pump-mode" data-value="power"[^>]*class="pwr"/);
  assert.match(h, /data-action="pump-mode" data-value="flow"[^>]*class="flw"/);
  const order = [...h.matchAll(/data-action="pump-mode" data-value="(\w+)"/g)].map((m) => m[1]);
  assert.deepEqual(order, ["power", "flow", "pressure", "pause"]);
  assert.match(h, /data-field="pressure"[^>]*value="3"/);
  assert.match(h, /data-action="param" data-uid="[^"]+" data-field="pressure" role="switch" aria-checked="true"/, "recipe switch as stored");
  assert.match(h, /data-role="pressure-hint"/);
  assert.match(h, /data-role="flow-limit"/);
  assert.match(text(h), /Max\. flow/);
  assert.match(text(h), /via scale flow, from the first drop/);
  // The flow limit is off in phase 1: only the switch.
  assert.match(h, /data-action="flimit-toggle"[^>]*aria-checked="false"/);
  assert.doesNotMatch(h, /data-field="flimit"/);
  // Exits: Pressure beside Weight / Flow / Ratio, ≥ / ≤, bar.
  const kinds = [...h.matchAll(/data-action="target-type" data-value="(\w+)"/g)].map((m) => m[1]);
  assert.ok(kinds.includes("pressure"));
  assert.deepEqual(kinds.slice(0, 4), ["volumetric", "flow", "ratio", "pressure"]);
  assert.match(h, /data-action="target-type" data-value="pressure"[^>]*class="prs on"/);
  assert.match(h, /data-field="target"[^>]*value="2\.8"/);
  assert.match(text(h), /2\.8 ?bar/);
  // Summary lines (folded phases): target, limit, exits.
  assert.match(h, /data-role="summary">Pump 9 bar · ≤ 4 g\/s · Ratio ≥ 2 ×, Time ≥ 30 s</);
  assert.match(h, /data-role="summary">Pump 2 g\/s · ≤ 8 bar · Time ≥ 15 s</);
  assert.match(h, /data-role="summary">Pump 70 % · ≤ 7 bar · Time ≥ 10 s</);
  assert.match(h, /data-role="summary">Pump 60 % · Time ≥ 10 s</);
  scenarios++;
}

// 3. The pressure value steps in the server's limits and step (nothing hard-wired), and is sent as
//    {target: "pressure", pressure}.
{
  const { el, be } = await makeEditor();
  const p0 = el._draft.phases[0];
  el._act("step", { uid: p0.uid, field: "pressure", dir: 1 });
  assert.equal(p0.raw.pump.pressure, 3.5, "step 0.5 from the server's limits");
  for (let i = 0; i < 40; i++) el._act("step", { uid: p0.uid, field: "pressure", dir: 1 });
  assert.equal(p0.raw.pump.pressure, 12, "server maximum");
  for (let i = 0; i < 60; i++) el._act("step", { uid: p0.uid, field: "pressure", dir: -1 });
  assert.equal(p0.raw.pump.pressure, 0.5, "server minimum");
  el._act("set", { uid: p0.uid, field: "pressure" }, "6,2");
  assert.equal(p0.raw.pump.pressure, 6.2);
  await flush();
  const v = lastOf(be, "profile/validate");
  assert.deepEqual(v.profile.phases[0].pump, { target: "pressure", pressure: 6.2 });
  assert.deepEqual(v.profile.x_params[0], { key: "p_pre_pressure", phase: 0, field: "pressure" });
  // Switch recipe off and on: the key stays.
  el._act("param", { uid: p0.uid, field: "pressure" });
  assert.equal(M.definitionFromDraft(el._draft).x_params.length, 0);
  el._act("param", { uid: p0.uid, field: "pressure" });
  assert.equal(M.definitionFromDraft(el._draft).x_params[0].key, "p_pre_pressure");
  scenarios++;
}

// 4. The flow limit of a pressure phase: switch, value > 0 up to the flow maximum, remembered.
{
  const { el, be } = await makeEditor();
  const p0 = el._draft.phases[0];
  el._act("flimit-toggle", { uid: p0.uid });
  assert.deepEqual(p0.raw.pump, { target: "pressure", pressure: 3, flow: 2 });
  el._act("step", { uid: p0.uid, field: "flimit", dir: -1 });
  assert.equal(p0.raw.pump.flow, 1.9);
  for (let i = 0; i < 40; i++) el._act("step", { uid: p0.uid, field: "flimit", dir: -1 });
  assert.equal(p0.raw.pump.flow, 0.1, "greater than 0");
  for (let i = 0; i < 200; i++) el._act("step", { uid: p0.uid, field: "flimit", dir: 1 });
  assert.equal(p0.raw.pump.flow, 10, "the server's flow maximum");
  el._act("flimit-toggle", { uid: p0.uid });
  assert.deepEqual(p0.raw.pump, { target: "pressure", pressure: 3 });
  el._act("flimit-toggle", { uid: p0.uid });
  assert.equal(p0.raw.pump.flow, 10, "the value comes back");
  await flush();
  assert.deepEqual(lastOf(be, "profile/validate").profile.phases[0].pump, { target: "pressure", pressure: 3, flow: 10 });
  scenarios++;
}

// 5. The pressure cap of power and flow phases: switch (starts at the machine maximum), stepper,
//    object form for power, plain number when off, carried between power and flow.
{
  const { el, be, html } = await makeEditor();
  const plain = el._draft.phases[4];
  el._act("expand", { uid: plain.uid });
  assert.match(html(), /data-role="pressure-cap"/);
  assert.match(text(html()), /Max\. pressure/);
  assert.equal(plain.raw.pump, 60);
  el._act("cap-toggle", { uid: plain.uid });
  assert.deepEqual(plain.raw.pump, { target: "power", power: 60, pressure: 9 }, "starts at the machine maximum");
  el._act("step", { uid: plain.uid, field: "power", dir: 1 });
  assert.deepEqual(plain.raw.pump, { target: "power", power: 65, pressure: 9 }, "the power keeps the cap");
  el._act("step", { uid: plain.uid, field: "cap", dir: -1 });
  assert.equal(plain.raw.pump.pressure, 8.5);
  el._act("pump-mode", { uid: plain.uid, value: "flow" });
  assert.deepEqual(plain.raw.pump, { target: "flow", flow: 2, pressure: 8.5 }, "the cap goes along");
  el._act("pump-mode", { uid: plain.uid, value: "pressure" });
  assert.deepEqual(plain.raw.pump, { target: "pressure", pressure: 6 }, "a pressure phase has no cap");
  el._act("pump-mode", { uid: plain.uid, value: "power" });
  assert.deepEqual(plain.raw.pump, { target: "power", power: 65, pressure: 8.5 }, "and gets it back");
  el._act("cap-toggle", { uid: plain.uid });
  assert.equal(plain.raw.pump, 65, "no cap: the plain number again");
  await flush();
  assert.equal(lastOf(be, "profile/validate").profile.phases[4].pump, 65);
  scenarios++;
}

// 6. The Pressure exit: type, operator, value in bar within the limits; a new pressure exit starts at 6 bar.
{
  const { el, be } = await makeEditor();
  const p1 = el._draft.phases[1];
  el._act("add-exit", { uid: p1.uid });
  const t = p1.targets[p1.targets.length - 1];
  el._act("target-type", { uid: p1.uid, tuid: t.tuid, value: "pressure" });
  assert.deepEqual(t.raw, { type: "pressure", operator: "gte", value: 6 });
  el._act("op", { uid: p1.uid, tuid: t.tuid, value: "lte" });
  el._act("step", { uid: p1.uid, tuid: t.tuid, field: "target", dir: 1 });
  assert.equal(t.raw.value, 6.5);
  for (let i = 0; i < 40; i++) el._act("step", { uid: p1.uid, tuid: t.tuid, field: "target", dir: 1 });
  assert.equal(t.raw.value, 12);
  await flush();
  assert.deepEqual(lastOf(be, "profile/validate").profile.phases[1].targets.at(-1), { type: "pressure", operator: "lte", value: 12 });
  assert.match(el._summary(p1), /Pressure ≤ 12 bar/);
  // From weight 36 g to pressure: a value out of the range moves into it.
  el._act("target-type", { uid: p1.uid, tuid: t.tuid, value: "volumetric" });
  t.raw.value = 36;
  el._act("target-type", { uid: p1.uid, tuid: t.tuid, value: "pressure" });
  assert.equal(t.raw.value, 6);
  scenarios++;
}

// 7. Preview: a pressure phase hatched blue, as high as target / machine maximum; the target as a label;
//    flow green, power yellow; limits and exits as chips.
{
  const { el, html } = await makeEditor({ width: 1400 });
  const h = html();
  assert.match(h, /<pattern id="coffee-assistant-hatch-pressure"[^>]*>\s*<line [^>]*stroke="var\(--coffee-assistant-pressure-color, var\(--color-36\)\)"/);
  assert.match(h, /<pattern id="coffee-assistant-hatch-flow"[^>]*>\s*<line [^>]*stroke="var\(--primary-color\)"/);
  assert.match(h, /fill="url\(#coffee-assistant-hatch-pressure\)"/);
  assert.match(h, /fill="url\(#coffee-assistant-hatch-flow\)"/);
  const lv = [...h.matchAll(/data-role="pressure-level"/g)].length;
  assert.ok(lv >= 2, "level lines of both pressure phases");
  const labels = [...h.matchAll(/data-role="pressure-target">([^<]*)</g)].map((m) => m[1]);
  assert.deepEqual(labels.slice(0, 2), ["3 bar", "9 bar"]);
  // Height: the share of the maximum (9 bar): 3 bar is a third, 9 bar the full axis.
  const levels = [...h.matchAll(/<g data-role="open" data-level="([\d.]+)"/g)].map((m) => Number(m[1]));
  assert.ok(Math.abs(levels[0] - 33.3) < 0.1, `3 / 9 bar = ${levels[0]} %`);
  assert.ok(Math.abs(levels[1] - 100) < 0.1);
  // The chips: exits, the flow limit and the cap.
  const chips = [...h.matchAll(/<span class="chip" style="[^"]*">([^<]*)</g)].map((m) => m[1]);
  const all = chips.join(" | ");
  assert.match(all, /≥ 2\.8 bar/);
  assert.match(all, /≤ 4 g\/s/);
  assert.match(all, /≤ 8 bar/);
  assert.match(all, /≤ 7 bar/);
  // The power phase keeps its colour: pump token on the solid line.
  assert.match(h, /data-role="fixed"[^>]*/);
  assert.match(h, /var\(--coffee-assistant-pump-color/);
  scenarios++;
}

// 8. profilePreview (tile and editor): a pressure phase needs the maximum; without it the full height.
{
  const def = { phases: [
    { name: "P", duration: 10, power: null, flow: null, pressure: 6, flow_limit: 3, transition: "instant", transition_duration: 0, targets: [] },
    { name: "Q", duration: 10, power: 50, flow: null, pressure_cap: 7, transition: "instant", transition_duration: 0, targets: [] },
  ] };
  const withMax = B.profilePreview(def, 5, 0, null, 12);
  const open = withMax.segments.find((s) => s.type === "open");
  assert.equal(open.kind, "pressure");
  assert.equal(open.pressure, 6);
  assert.equal(open.level, 50);
  assert.equal(open.flow, null);
  assert.equal(withMax.phases[0].pressure, 6);
  assert.equal(withMax.phases[0].flowLimit, 3);
  assert.equal(withMax.phases[1].pressureCap, 7);
  const noMax = B.profilePreview(def, 5, 0, null, null);
  const open2 = noMax.segments.find((s) => s.type === "open");
  assert.equal(open2.kind, "pressure");
  assert.equal(Math.round(open2.level), 67, "no machine maximum: the default of 9 bar (6 bar = two thirds)");
  // A level above the maximum is cut at 100 %.
  assert.equal(B.profilePreview({ phases: [{ ...def.phases[0], pressure: 20 }] }, 5, 0, null, 12).segments.find((s) => s.type === "open").level, 100);
  // Without pressure keys: the flow phase as before (no kind, no new keys on the labels).
  const flowOnly = B.profilePreview({ phases: [{ name: "F", duration: 10, power: null, flow: 2, transition: "instant", transition_duration: 0, targets: [] }] }, 5, 0, null, 9);
  const fs0 = flowOnly.segments.find((s) => s.type === "open");
  assert.equal(fs0.kind, undefined);
  assert.equal(fs0.flow, 2);
  assert.deepEqual(Object.keys(flowOnly.phases[0]).sort(), ["duration", "flow", "name", "open", "t0", "t1", "targets"].sort());
  scenarios++;
}

// 9. No sensor: nothing new is offered (no Pressure kind or exit, no limit rows); what the draft has is shown;
//    the profile with a pressure phase is listed greyed out with the reason.
{
  const { el, html } = await makeEditor({ sensor: false, unavailable: "needs_pressure_sensor" });
  const h = html();
  const d = await dialog(el);
  assert.equal(d.row("u2").name, "With pressure");
  assert.equal(d.row("u2").disabled, true);
  assert.equal(d.row("u2").sub, "Needs a pressure sensor");
  assert.equal(d.row("u1").disabled, false);
  // The open profile (the draft has pressure phases, so it shows them): they stay readable.
  assert.match(h, /data-action="pump-mode" data-value="pressure"/);
  // A phase without pressure gets nothing new: no pressure kind, no cap row, no pressure exit.
  const plain = el._draft.phases[4];
  el._act("expand", { uid: plain.uid });
  const open = html().match(/<div class="phase open"[\s\S]*?(?=<div class="phase"|<button class="btn wide")/)[0];
  assert.deepEqual([...open.matchAll(/data-action="pump-mode" data-value="(\w+)"/g)].map((m) => m[1]), ["power", "flow", "pause"]);
  assert.deepEqual([...open.matchAll(/data-action="target-type" data-value="(\w+)"/g)].map((m) => m[1]), []);
  assert.doesNotMatch(open, /data-role="pressure-cap"|cap-toggle|flimit-toggle/);
  assert.equal(el._pressureOffered(), false);
  assert.equal(el._maxPressure, null);
  scenarios++;
}

// 9b. No sensor, draft with pressure: a hint at the pressure target, the cap and the pressure exit (on open
//     as well); the preview stands on the option's default of 9 bar (3 bar and 9 bar differ in height).
{
  const { el, html } = await makeEditor({ sensor: false, unavailable: "needs_pressure_sensor" });
  const phase = (i) => { el._open = el._draft.phases[i].uid; el._render(); return html().match(/<div class="phase open"[\s\S]*?(?=<div class="phase"|<button class="btn wide")/)[0]; };
  const open1 = phase(0); // pressure target + pressure exit
  assert.match(open1, /data-role="pressure-hint"[\s\S]*data-role="needs-sensor">needs pressure sensor</);
  const exits = open1.slice(open1.indexOf('data-role="exit"'));
  assert.match(exits, /data-value="pressure"[^>]*class="prs on"[\s\S]*data-role="needs-sensor"/);
  const open3 = phase(2); // flow phase with a cap
  assert.match(open3, /data-role="pressure-cap"[\s\S]*data-role="needs-sensor"/);
  assert.doesNotMatch(phase(4), /needs-sensor/, "a plain phase: no hint");
  // German text.
  const de = await makeEditor({ sensor: false, language: "de" });
  de.el._open = de.el._draft.phases[0].uid; de.el._render();
  assert.match(de.html(), /data-role="needs-sensor">braucht Drucksensor</);
  // With a sensor no hint anywhere.
  const withS = await makeEditor();
  assert.doesNotMatch(withS.html(), /needs-sensor/);
  // Preview without the machine maximum: the default 9 bar (3 bar = a third of the height).
  const def = { phases: [{ name: "P", duration: 10, power: null, flow: null, pressure: 3, transition: "instant", transition_duration: 0, targets: [] },
    { name: "Q", duration: 10, power: null, flow: null, pressure: 9, transition: "instant", transition_duration: 0, targets: [] }] };
  const pv = B.profilePreview(def, 5, 0, null, null);
  const lv = pv.segments.filter((s) => s.level != null).map((s) => Math.round(s.level));
  assert.ok(lv.includes(33) && lv.includes(100), `levels ${lv}`);
  scenarios++;
}

// 10. No sensor and no pressure in the draft: the 1.1.3 editor (no word of pressure, no new rows).
{
  const be = backend({ sensor: false });
  const plainDef = { label: "Plain", type: "pro", x_format: 2, phases: [
    { name: "Fill", duration: 8, pump: 100, targets: [{ type: "volumetric", operator: "gte", value: 1.5 }] },
    { name: "Flow", duration: 30, pump: { target: "flow", flow: 2 } },
  ] };
  const orig = be.callWS;
  be.callWS = async (msg) => {
    const r = await orig(msg);
    if (msg.type.endsWith("profile/get")) return { ...r, draft: plainDef, preview: definition(plainDef) };
    return r;
  };
  const el = new Editor();
  el._debounceMs = 0;
  el._width = 900;
  el.setConfig({ type: "custom:coffee-assistant-profile-editor" });
  el.hass = { language: "en", locale: { language: "en" }, states: {}, entities: {}, callWS: (m) => be.callWS(m) };
  await flush();
  await flush();
  const h = el.shadowRoot.innerHTML;
  assert.doesNotMatch(h.replace(/<style>[\s\S]*?<\/style>/, ""), /ressure|"prs|bar</);
  const order = [...h.matchAll(/data-action="pump-mode" data-value="(\w+)"/g)].map((m) => m[1]);
  assert.deepEqual(order, ["power", "flow", "pause"]);
  assert.doesNotMatch(h, /cap-toggle|flimit-toggle|data-role="limit-label"/);
  const kinds = [...h.matchAll(/data-action="target-type" data-value="(\w+)"/g)].map((m) => m[1]);
  assert.deepEqual(kinds, ["volumetric", "flow", "ratio", "time"]);
  assert.match(h, /data-role="summary">Pump 2 g\/s · Time ≥ 30 s</);
  scenarios++;
}

// 11. German texts, and the recipe-value names of a pressure phase (tile and dialog).
{
  const { html } = await makeEditor({ language: "de" });
  const h = html();
  assert.match(text(h), /Druck/);
  assert.match(text(h), /Max\. Fluss/);
  assert.match(text(h), /über den Waagenfluss, ab dem ersten Tropfen/);
  assert.match(h, /data-role="summary">Pumpe 9 bar · ≤ 4 g\/s · Ratio ≥ 2 ×, Zeit ≥ 30 s</);
  const de = M.ownParamLabel({ phase: "Vorbrühung", field: "pressure" }, "de");
  assert.deepEqual(de, { label: "Vorbrühung · Druck", unit: "bar" });
  assert.deepEqual(M.ownParamLabel({ phase: "Extraction", field: "target", target_type: "pressure" }, "en"), { label: "Extraction · Exit pressure", unit: "bar" });
  scenarios++;
}

// 12. Only theme colours in everything the editor draws, and no hard colours in the source.
{
  const { html } = await makeEditor();
  const h = html();
  for (const m of h.matchAll(/(?:stroke|fill)="([^"]+)"/g)) {
    const v = m[1];
    if (v === "none" || v === "currentColor" || v.startsWith("url(")) continue;
    assert.match(v, /^var\(--/, `colour ${v}`);
  }
  assert.doesNotMatch(h, /#[0-9a-fA-F]{3,8}\b(?![^<]*<\/style)/.source ? /(?:stroke|fill)="#/ : /x/);
  const src = fs.readFileSync(CARD, "utf8");
  assert.ok(!/(stroke|fill|color)\s*[:=]\s*["']?#[0-9a-fA-F]{3,8}/.test(src));
  assert.ok(!/rgba?\(/.test(src));
  scenarios++;
}

console.log(`card_pressure_editor_test: ${scenarios} scenarios OK`);
