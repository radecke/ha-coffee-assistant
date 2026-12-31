// Invented data and a mock Home Assistant for the bean and brew profile
// picker tests (the shapes of the websocket answers ``choices``, ``profile``
// and ``recipes``). Used by card_choice_*_test.mjs.
import { makePage } from "./pw_helper.mjs";

export const PROFILE = "select.kitchen_scale_pump_profile";
export const BEAN = "select.kitchen_scale_bean";
export const RECIPE = "select.kitchen_scale_recipe";
export const SWITCH = "switch.kitchen_scale_brew";

// Local calendar days back from today at noon.
export const day = (d) => { const t = new Date(); t.setDate(t.getDate() - d); t.setHours(12, 0, 0, 0); if (d === 0) t.setHours(0, 1, 0, 0); return t.toISOString(); };

const phase = (name, extra = {}) => ({
  name, key: name.toLowerCase(), duration: 10, time_exit: true, power: 100, pause: false, flow: null,
  transition: "instant", transition_duration: 0, targets: [], ...extra,
});
export const definition = (label, phases, extra = {}) => ({
  label, name: label, revision: "a1", builtin: false, standard: false, throttle: null, phases, stop_exits: [], manual_stop: false, ...extra,
});
export const POUR_DEF = {
  id: "p1", name: "Two Pours", builtin: true, ratio: 16, temperature: 94, time_min: 150, time_max: 180,
  pours: [{ start: 0, share: 0.2, flow_min: 5, flow_max: 10 }, { start: 45, share: 1, flow_min: 5, flow_max: 10 }],
};

const profileEntry = (id, name, group, extra = {}) => ({
  id, label: name, name, method: group === "pourover" ? "pourover" : "espresso", builtin: false, unavailable: null, group,
  phases: group === "pourover" ? [] : ["Preinfusion", "Extraction"],
  definition: group === "pourover" ? POUR_DEF : definition(name, [
    phase("Preinfusion", { power: 40 }),
    group === "flow" ? phase("Extraction", { power: null, flow: 2, duration: 30 })
      : group === "pressure" ? phase("Extraction", { power: null, pressure: 6, duration: 30 })
        : phase("Extraction", { duration: 30 }),
  ]),
  uses: 0, last_used: null, recipes: 0, ...extra,
});

export function choices(over = {}) {
  return {
    entry_id: "e1", pump_min: 30, full_flow: 6.5, model_min: 25, max_pressure: 9,
    profiles: [
      profileEntry("standard", "Standard", "power", { builtin: true, definition: definition("standard", [phase("Brew")], { standard: true }), phases: ["Brew"], uses: 3, last_used: day(20), recipes: 1 }),
      profileEntry("target", "Target time", "power", { builtin: true, definition: definition("target_time", [phase("Brew")], { throttle: "target_time" }), phases: ["Brew"] }),
      profileEntry("u2", "Zeta flow", "flow", { uses: 5, last_used: day(1), recipes: 2 }),
      profileEntry("u1", "Alpha flow", "flow", { recipes: 0 }),
      profileEntry("u3", "Gentle six", "pressure", { phases: ["Bloom", "Hóld"], uses: 2, last_used: day(3), recipes: 1 }),
      profileEntry("u4", "Lever", "pressure", { unavailable: "needs_pressure_sensor", uses: 9, last_used: day(0) }),
      profileEntry("p1", "Two Pours", "pourover", { builtin: true, uses: 1, last_used: day(8), recipes: 1 }),
    ],
    beans: [
      { id: "b3", name: "Zulu Roast", uses: 0, last_used: null, recipes: [] },
      { id: "b4", name: "Alpine Blend", uses: 0, last_used: null, recipes: [] },
      { id: "b1", name: "Sample Bean", uses: 4, last_used: day(2), recipes: [
        { id: "r1", name: "Sample Bean Morning", method: "espresso", follows_rename: true },
        { id: "r2", name: "Sunday", method: "pourover", follows_rename: false },
      ] },
      { id: "b2", name: "Harbour", uses: 2, last_used: day(14), recipes: [{ id: "r3", name: "Harbour Soup", method: "pourover", follows_rename: true }] },
      { id: "b5", name: "Old Town", uses: 1, last_used: day(15), recipes: [] },
    ],
    bean_name: { max: 60, reserved: ["keine", "none", "unavailable", "unknown"] },
    ...over,
  };
}

// Installs a mock ``hass`` and the features in one card (``ha-card``) of the
// page's box. ``opts``: {language, features: [type…], data, profile (select
// label), bean (select state), method, recipeState, pressure, entities}.
export async function mount(page, opts = {}) {
  await page.evaluate(async (o) => {
    const state = (entity_id, st, attributes = {}) => ({ entity_id, state: st, attributes });
    const ent = (id, translation_key) => [id, { entity_id: id, platform: "coffee_assistant", translation_key, device_id: "d1" }];
    const data = o.data;
    const names = data.profiles.map((p) => p.label);
    const m = { calls: [], ws: [], held: [], holds: {}, fail: {}, data, answers: {} };
    window.__m = m;
    const profileSel = o.profile || "Zeta flow";
    const methodOf = (label) => (data.profiles.find((p) => p.label === label) || {}).method || "espresso";
    const extra = o.extra || [];
    const hass = {
      language: o.language, locale: { language: o.language },
      entities: Object.fromEntries([ent(o.ids.PROFILE, "pump_profile"), ent(o.ids.BEAN, "bean"), ent(o.ids.RECIPE, "recipe"),
        ...extra.map(([id, key]) => ent(id, key))]),
      states: {
        ...Object.fromEntries(extra.map(([id, , st, attributes]) => [id, state(id, st, attributes)])),
        [o.ids.PROFILE]: state(o.ids.PROFILE, profileSel, { options: names, method: methodOf(profileSel), profile_revision: "a1", pump_controllable: true, auto_stop_target: true }),
        [o.ids.BEAN]: state(o.ids.BEAN, o.bean, { options: o.bean === "none" ? ["none"] : data.beans.map((b) => b.name) }),
        [o.ids.RECIPE]: o.recipeState
          ? state(o.ids.RECIPE, o.recipeState.state, o.recipeState.attributes)
          : state(o.ids.RECIPE, "none", { options: ["none"], recipe_id: null, modified: false, modified_fields: [] }),
      },
      callService(domain, service, sdata, target, notify, ret) {
        m.calls.push([domain, service, sdata, notify, ret]);
        if (m.fail[service]) return Promise.reject({ message: m.fail[service] });
        const result = m.answers[service] ? { response: m.answers[service] } : {};
        if (m.holds[service]) return new Promise((res) => { m.release = () => res(result); });
        return Promise.resolve(result);
      },
      callWS(msg) {
        m.ws.push(msg.type.split("/").pop());
        const kind = msg.type.split("/").pop();
        if (m.fail[kind]) return Promise.reject({ message: m.fail[kind] });
        if (kind === "choices") {
          if (m.holds.choices) return new Promise((res) => { m.release = () => res(structuredClone(m.data)); });
          return Promise.resolve(structuredClone(m.data));
        }
        if (kind === "profile") {
          const p = m.data.profiles.find((x) => x.label === msg.label);
          if (!p) return Promise.reject({ message: "unknown" });
          const res = { profile: structuredClone(p.definition), pump_min: 30, full_flow: 6.5, model_min: 25, auto_stop_target: true, max_pressure: 9 };
          if (m.holds.profile) return new Promise((r) => { m.held.push(() => r(res)); });
          return Promise.resolve(res);
        }
        if (kind === "recipes") {
          if (o.holdRecipes) return new Promise(() => {});
          if (o.recipes) return Promise.resolve(structuredClone(o.recipes));
          const cur = hass.states[o.ids.PROFILE].state;
          return Promise.resolve({ entry_id: "e1", recipes: [], active: null, pourover_profiles: [m.data.profiles.find((x) => x.method === "pourover")?.definition].filter(Boolean), current: { profile: "p1", profile_label: cur }, pourover_running: { ratio: 16, temperature: 94 }, pourover_limits: {} });
        }
        return Promise.resolve({});
      },
    };
    m.hass = hass;
    m.features = {};
    // (The helper's ha-card sets a style in its constructor: parsed, not created.)
    document.getElementById("box").insertAdjacentHTML("beforeend", "<ha-card></ha-card>");
    const card = document.getElementById("box").lastElementChild;
    m.card = card;
    const context = { entity_id: o.ids.PROFILE };
    m.context = context;
    for (const type of o.features) {
      const el = document.createElement(`coffee-assistant-${type}`);
      el.setConfig({ type: `custom:coffee-assistant-${type}` });
      el.hass = hass;
      el.context = context;
      card.appendChild(el);
      m.features[type] = el;
    }
    // A change of states as Home Assistant sends it: a new hass object.
    m.update = (changes) => {
      const states = { ...m.hass.states };
      for (const [id, st] of Object.entries(changes)) {
        const old = states[id] || { entity_id: id, attributes: {} };
        states[id] = { ...old, ...st, attributes: { ...old.attributes, ...(st.attributes || {}) } };
      }
      m.hass = { ...m.hass, states };
      for (const el of Object.values(m.features)) el.hass = m.hass;
    };
    await new Promise((r) => setTimeout(r, 120));
  }, {
    language: opts.language || "en", features: opts.features || ["bean-select", "profile-select", "profile-preview"],
    data: opts.data || choices(), profile: opts.profile, bean: opts.bean ?? "Sample Bean",
    ids: { PROFILE, BEAN, RECIPE }, extra: opts.extra, recipes: opts.recipes, recipeState: opts.recipeState, holdRecipes: opts.holdRecipes,
  });
}

// Runs ``fn(root, arg)`` with the shadow root of a mounted feature.
export const inFeature = (page, type, fn, arg) => page.evaluate(({ type, src, arg }) => {
  const root = window.__m.features[type].shadowRoot;
  return new Function("root", "arg", `return (${src})(root, arg)`)(root, arg);
}, { type, src: fn.toString(), arg });

export async function openPicker(page, type) {
  await inFeature(page, type, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(100);
}

export async function setup(browser, { width = 342, viewport = [1180, 820], ...opts } = {}) {
  const env = await makePage(browser, width);
  await env.page.setViewportSize({ width: viewport[0], height: viewport[1] });
  await mount(env.page, opts);
  return env;
}
