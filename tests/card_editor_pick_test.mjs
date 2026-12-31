// Browser test (headless Chromium and WebKit): the profile editor's chooser
// is the profile dialog of the recipe tile (1.7.0b8). Same dialog, the data
// of the editor's scale, a choice only opens the profile in the editor, and
// the dialog stays as it is while the editor redraws.
// Run: node tests/card_editor_pick_test.mjs (also run by test_card.py;
// skips without Playwright / Chromium). ONLY / BROWSER narrow the run.
import assert from "node:assert/strict";
import { loadPlaywright, makePage } from "./pw_helper.mjs";
import { PROFILE, choices, inFeature, mount, openPicker } from "./card_choices_harness.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card editor pick: SKIP (Playwright not available)");
  process.exit(0);
}
const browsers = {};
for (const name of ["chromium", "webkit"]) {
  try {
    browsers[name] = await pw[name].launch({ headless: true });
  } catch (err) {
    console.log(`card editor pick: no ${name}: ${String(err).split("\n")[0]}`);
  }
}
if (!browsers.chromium) {
  console.log("card editor pick: SKIP (no Chromium)");
  process.exit(0);
}
let scenarios = 0;
const scenario = async (name, fn) => {
  if (process.env.ONLY && !name.includes(process.env.ONLY)) return;
  await Promise.all(Object.entries(browsers).filter(([b]) => !process.env.BROWSER || b === process.env.BROWSER)
    .map(async ([b, browser]) => {
      try {
        await fn(browser, b);
      } catch (err) {
        console.error(`scenario "${name}" failed in ${b}`);
        throw err;
      }
    }));
  scenarios++;
};

// The editor in the page with a mock Home Assistant answering from the same
// invented ``choices`` data as the tile. ``opts``: {width, viewport,
// language, config, data, scale (the scale's active profile), hold}.
async function editor(browser, opts = {}) {
  const env = await makePage(browser, opts.width || 700, { hasTouch: opts.touch });
  await env.page.setViewportSize({ width: (opts.viewport || [1180, 820])[0], height: (opts.viewport || [1180, 820])[1] });
  await env.page.evaluate(async (o) => {
    const data = o.data;
    const m = { calls: [], ws: [], data, hold: {}, release: {}, fail: {} };
    window.__e = m;
    const def = (p) => ({
      label: p.name, type: "pro", x_format: 2,
      phases: [{ name: "Fill", phase: "preinfusion", valve: 1, duration: 8, pump: 100, targets: [{ type: "volumetric", operator: "gte", value: 1.5 }] }],
    });
    const pumps = () => m.data.profiles.filter((p) => p.method === "espresso");
    const pours = () => m.data.profiles.filter((p) => p.method === "pourover");
    const pourEntry = (p) => ({ ...p.definition, id: p.id, name: p.name, builtin: p.builtin, revision: `r-${p.id}` });
    const get = (p) => ({
      id: p.id, label: p.label, builtin: p.builtin, revision: "r1", copyable: true, recipe_overrides: null, recipes: [],
      draft: def(p), preview: structuredClone(p.definition), pump_min: 30, full_flow: 6.5, model_min: 25, auto_stop_target: true,
      limits: { label_max: 60, phases_max: 20, targets_max: 8, duration_max: 600, power_max: 100, flow_max: 10, weight_min: 2, weight_max: 500, ratio_max: 20 },
      ...(p.definition.phases ? {} : {}),
    });
    const answer = (type, msg) => {
      if (type === "choices") return structuredClone(m.data);
      if (type === "profile/list") {
        return { profiles: pumps().map((p) => ({ id: p.id, label: p.label, name: p.name, builtin: p.builtin, revision: "r1", ...(p.unavailable ? { unavailable: p.unavailable } : {}) })), active: "u2" };
      }
      if (type === "profile/get") {
        const p = pumps().find((x) => x.id === msg.profile);
        if (!p) throw { code: "profile_unknown", message: "Unknown profile" };
        return get(p);
      }
      if (type === "profile/validate") return { valid: true, errors: [] };
      if (type === "profile/preview") return { valid: true, errors: [], profile: structuredClone(pumps()[0].definition), pump_min: 30, auto_stop_target: true };
      if (type === "pourover_profile/list") {
        return { profiles: pours().map(pourEntry), limits: { name_max: 60, pours_min: 1, pours_max: 10, ratio_min: 10, ratio_max: 20, ratio_step: 0.5, temperature_min: 70, temperature_max: 100, temperature_step: 1, time_min: 10, time_max: 1800, flow_max: 50 } };
      }
      if (type === "recipes") return { entry_id: "e1", recipes: [], method: "espresso", current: {}, pourover_profiles: [] };
      if (type === "profile/delete") {
        m.data.profiles = m.data.profiles.filter((p) => p.id !== msg.profile);
        return { deleted: msg.profile };
      }
      if (type === "profile/save") return { saved: true, ...get(pumps().find((x) => x.id === msg.profile_id)) };
      throw { code: "unknown_command" };
    };
    const sel = o.ids.PROFILE;
    const state = () => ({ entity_id: sel, state: o.scale || "Zeta flow", attributes: { options: m.data.profiles.map((p) => p.label), profile_revision: "a1" } });
    m.hass = {
      language: o.language, locale: { language: o.language },
      entities: { [sel]: { entity_id: sel, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "d1" } },
      states: { [sel]: state() },
      callService: (...a) => { m.calls.push(a); return Promise.resolve({}); },
      callWS(msg) {
        const type = msg.type.replace("coffee_assistant/", "");
        m.ws.push({ ...msg, type });
        const run = () => {
          if (m.fail[type]) return Promise.reject({ message: m.fail[type] });
          try { return Promise.resolve(answer(type, msg)); } catch (err) { return Promise.reject(err); }
        };
        if (m.hold[type]) return new Promise((res, rej) => { m.release[type] = () => run().then(res, rej); });
        return run();
      },
    };
    // The scale's state changed: a new hass object, as Home Assistant sends it.
    m.update = () => {
      m.hass = { ...m.hass, states: { [sel]: state() } };
      m.el.hass = m.hass;
    };
    document.getElementById("box").insertAdjacentHTML("beforeend", "");
    const el = document.createElement("coffee-assistant-profile-editor");
    el.setConfig({ type: "custom:coffee-assistant-profile-editor", ...o.config });
    el.hass = m.hass;
    document.getElementById("box").appendChild(el);
    m.el = el;
    await new Promise((r) => setTimeout(r, 120));
  }, {
    data: opts.data || choices(), language: opts.language || "en", config: opts.config || { entity: PROFILE }, scale: opts.scale, ids: { PROFILE },
  });
  return env;
}

// Runs ``fn(pickerShadowRoot, arg)``.
const inPick = (page, fn, arg) => page.evaluate(({ src, arg }) => {
  const root = window.__e.el._profilePick.shadowRoot;
  return new Function("root", "arg", `return (${src})(root, arg)`)(root, arg);
}, { src: fn.toString(), arg });
const open = async (page) => {
  await inPick(page, (r) => r.querySelector("button.rbtn").click());
  await page.waitForTimeout(100);
};
const choose = async (page, id) => {
  await inPick(page, (r, id) => r.querySelector(`button.prow[data-id="${id}"]`).click(), id);
  await page.waitForTimeout(100);
};
const view = (page) => page.evaluate(() => {
  const el = window.__e.el;
  const root = el._profilePick.shadowRoot;
  const q = (s) => el.shadowRoot.querySelector(s);
  return {
    open: !!root.querySelector("dialog[open]"),
    name: root.querySelector(".rname") && root.querySelector(".rname").textContent,
    disabled: !!(root.querySelector("button.rbtn") || {}).disabled,
    current: [...root.querySelectorAll("button.prow[aria-current=true]")].map((b) => b.dataset.id),
    selected: el._selected,
    confirm: q("[data-role=confirm]") && q("[data-role=confirm]").dataset.kind,
    message: q("[data-role=message]") && q("[data-role=message]").textContent,
    badges: [...el.shadowRoot.querySelectorAll(".badges .badge")].map((b) => b.textContent),
    focus: document.activeElement === el._profilePick && root.activeElement ? root.activeElement.className : null,
  };
});
const done = async (env) => {
  // (WebKit reports this for the editor's own resize observer, without the chooser too.)
  assert.deepEqual(env.errors.filter((e) => !e.startsWith("ResizeObserver loop")), []);
  await env.ctx.close();
};

// 1, 2: the button replaces the select; it opens the tile's dialog: same
// title, search, filters, groups, rows, graphs, styles and size, filled by
// the choices call for the editor's scale.
await scenario("same dialog", async (browser) => {
  for (const viewport of [[390, 844], [1180, 820]]) {
    const env = await editor(browser, { viewport, width: Math.min(700, viewport[0] - 40) });
    const { page } = env;
    const button = await page.evaluate(() => {
      const el = window.__e.el;
      const root = el._profilePick.shadowRoot;
      const b = root.querySelector("button.rbtn");
      return {
        select: !!el.shadowRoot.querySelector('[data-action="choose"]'),
        graph: !!root.querySelector("coffee-assistant-profile-preview, .rbtn svg.mini"),
        label: b.querySelector(".rtop").textContent, aria: b.getAttribute("aria-label"),
        popup: b.getAttribute("aria-haspopup"), height: b.getBoundingClientRect().height >= 56,
        icon: b.querySelector(".rbadge path").getAttribute("d").slice(0, 12),
      };
    });
    assert.deepEqual(button, { select: false, graph: false, label: "Brew profile", aria: "Brew profile: Zeta flow", popup: "dialog", height: true, icon: "M3,14L3.5,14" });
    await open(page);
    const read = (r) => {
      const d = r.querySelector("dialog[open]");
      const b = d.getBoundingClientRect();
      return {
        html: d.innerHTML.replace(/data-id="pour:/g, 'data-id="'), classes: d.className,
        size: [b.width, b.height].map(Math.round), style: r.querySelector("style").textContent,
      };
    };
    const mine = await inPick(page, read);
    const ws = await page.evaluate(() => window.__e.ws.filter((c) => c.type === "choices"));
    assert.equal(ws.length, 1);
    assert.equal(ws[0].entity_id, PROFILE, "the editor's target");
    const tile = await makePage(browser, 342);
    await tile.page.setViewportSize({ width: viewport[0], height: viewport[1] });
    await mount(tile.page, { features: ["profile-select"] });
    await openPicker(tile.page, "profile-select");
    const theirs = await inFeature(tile.page, "profile-select", read);
    assert.equal(mine.html, theirs.html);
    assert.equal(mine.classes, theirs.classes);
    assert.deepEqual(mine.size, theirs.size);
    assert.equal(mine.style, theirs.style);
    await done(tile);
    await done(env);
  }
});

// 3, 4: a choice opens the profile in the editor only; "current" is the open
// profile, not the scale's. Espresso to pour-over and back.
await scenario("choice", async (browser) => {
  const env = await editor(browser);
  const { page } = env;
  await open(page);
  await choose(page, "u1");
  let v = await view(page);
  assert.deepEqual([v.open, v.name, v.selected, v.focus], [false, "Alpha flow", "u1", "rbtn"]);
  await open(page);
  v = await view(page);
  assert.deepEqual(v.current, ["u1"], "the scale still has Zeta flow");
  await choose(page, "pour:p1");
  v = await view(page);
  assert.deepEqual([v.open, v.name, v.selected, v.focus], [false, "Two Pours", "pour:p1", "rbtn"]);
  assert.ok(v.badges.includes("Pour-over profile") && v.badges.includes("built-in"));
  await open(page);
  assert.deepEqual((await view(page)).current, ["pour:p1"]);
  await choose(page, "u2");
  assert.equal((await view(page)).name, "Zeta flow");
  assert.deepEqual(await page.evaluate(() => window.__e.calls), [], "no service is called");
  await done(env);
});

// 5: unsaved changes: the dialog closes, then the editor's question; keep or
// discard; the open profile only closes.
await scenario("unsaved", async (browser) => {
  const env = await editor(browser);
  const { page } = env;
  await page.evaluate(() => window.__e.el._act("label", {}, "Changed"));
  const gets = () => page.evaluate(() => window.__e.ws.filter((c) => c.type === "profile/get").length);
  const n = await gets();
  await open(page);
  await choose(page, "u2");
  let v = await view(page);
  assert.deepEqual([v.open, v.confirm, v.name], [false, null, "Zeta flow"]);
  assert.equal(await gets(), n);
  await open(page);
  await choose(page, "u1");
  v = await view(page);
  assert.deepEqual([v.open, v.confirm, v.name], [false, "switch", "Zeta flow"]);
  await page.evaluate(() => window.__e.el.shadowRoot.querySelector('[data-action="switch-keep"]').click());
  v = await view(page);
  assert.deepEqual([v.confirm, v.name, v.selected], [null, "Zeta flow", "u2"]);
  assert.equal(await page.evaluate(() => window.__e.el._draft.data.label), "Changed");
  await open(page);
  await choose(page, "u1");
  await page.evaluate(() => window.__e.el.shadowRoot.querySelector('[data-action="switch-discard"]').click());
  await page.waitForTimeout(80);
  v = await view(page);
  assert.deepEqual([v.confirm, v.name, v.selected], [null, "Alpha flow", "u1"]);
  await done(env);
});

// 6, 7: a new profile is named as not saved and nothing is current; a profile
// that needs the pressure sensor is listed, not choosable, and stays open.
await scenario("new and unavailable", async (browser) => {
  const env = await editor(browser);
  const { page } = env;
  await page.evaluate(() => { window.__e.el._act("new"); window.__e.el._act("pick-pump"); });
  await page.waitForTimeout(80);
  let v = await view(page);
  assert.equal(v.name, "New profile (not saved yet)");
  assert.deepEqual(v.badges.slice(0, 2), ["Pump profile", "own"]);
  await open(page);
  assert.deepEqual((await view(page)).current, []);
  const row = () => inPick(page, (r) => {
    const b = r.querySelector('button.prow[data-id="u4"]');
    return { disabled: b.disabled, sub: b.querySelector(".pvals").textContent, current: b.getAttribute("aria-current") };
  });
  assert.deepEqual(await row(), { disabled: true, sub: "Needs a pressure sensor", current: null });
  await inPick(page, (r) => r.querySelector(".pclose").click());
  // Open already (chosen while a sensor worked): it stays open.
  await page.evaluate(() => window.__e.el._load("u4"));
  await page.waitForTimeout(80);
  await open(page);
  assert.equal((await row()).current, "true");
  await inPick(page, (r) => r.querySelector(".pclose").click());
  v = await view(page);
  assert.deepEqual([v.name, v.selected], ["Lever", "u4"]);
  await done(env);
});

// 8: disabled while the editor is busy; the next opening shows the new list;
// a profile deleted elsewhere while the dialog is open breaks nothing.
await scenario("busy and changes", async (browser) => {
  const env = await editor(browser);
  const { page } = env;
  await page.evaluate(() => { const m = window.__e; m.hold["profile/save"] = true; m.el._act("label", {}, "Changed"); m.el._act("save"); });
  assert.equal((await view(page)).disabled, true);
  await open(page);
  assert.equal((await view(page)).open, false);
  await page.evaluate(() => window.__e.release["profile/save"]());
  await page.waitForTimeout(100);
  assert.equal((await view(page)).disabled, false);
  // Deleted in the editor itself: the next opening is without it.
  await page.evaluate(() => { window.__e.el._act("delete"); window.__e.el._act("delete-ok"); });
  await page.waitForTimeout(150);
  await open(page);
  const ids = () => inPick(page, (r) => [...r.querySelectorAll("button.prow")].map((b) => b.dataset.id));
  assert.ok(!(await ids()).includes("u2"));
  // Deleted elsewhere while open (the select's options follow): the row goes.
  await page.evaluate(() => { const m = window.__e; m.data.profiles = m.data.profiles.filter((p) => p.id !== "u1"); m.update(); });
  await page.waitForTimeout(150);
  assert.ok(!(await ids()).includes("u1"));
  assert.equal((await view(page)).open, true);
  // A row drawn before the deletion arrived: a message, the editor stays.
  await page.evaluate(() => { const m = window.__e; m.data.profiles = m.data.profiles.filter((p) => p.id !== "u3"); });
  const before = (await view(page)).selected;
  await choose(page, "u3");
  await page.waitForTimeout(100);
  const v = await view(page);
  assert.deepEqual([v.open, v.selected, v.message], [false, before, "This profile no longer exists."]);
  assert.equal(v.disabled, false);
  await open(page);
  assert.equal((await view(page)).open, true);
  await done(env);
});

// 9: the open dialog, its search text, scroll position and focus survive
// redraws of the editor; leaving closes it and frees the page; the focus
// returns to the button (keyboard).
await scenario("redraws", async (browser) => {
  const env = await editor(browser, { viewport: [1180, 500] });
  const { page } = env;
  await page.evaluate(() => window.__e.el._profilePick.shadowRoot.querySelector("button.rbtn").focus());
  await page.keyboard.press("Enter");
  await page.waitForTimeout(100);
  assert.equal((await view(page)).open, true);
  await page.keyboard.type("o");
  await inPick(page, (r) => { r.querySelector("dialog").scrollTop = 60; });
  const state = () => inPick(page, (r) => {
    const d = r.querySelector("dialog[open]");
    const a = r.activeElement;
    return d && {
      same: d === window.__dlg, query: r.querySelector("[data-role=search]").value, scroll: Math.round(d.scrollTop),
      focus: a && a.dataset.role, page: document.activeElement === window.__e.el._profilePick,
    };
  });
  await inPick(page, (r) => { window.__dlg = r.querySelector("dialog[open]"); });
  const before = await state();
  assert.deepEqual(before, { same: true, query: "o", scroll: 60, focus: "search", page: true });
  // A state update, a message, another width.
  await page.evaluate(() => {
    const el = window.__e.el;
    el._message = { kind: "info", text: "Saved." };
    el._render();
    window.__e.data.profiles[0].label = "Renamed";
    window.__e.update();
    document.getElementById("box").style.width = "360px";
  });
  await page.waitForTimeout(200);
  assert.deepEqual(await state(), before);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(100);
  let v = await view(page);
  assert.deepEqual([v.open, v.focus, v.message], [false, "rbtn", "Saved."]);
  // Keyboard choice: the focus is on the button afterwards, also after the
  // editor drew the chosen profile.
  await page.keyboard.press("Enter");
  await page.waitForTimeout(100);
  await inPick(page, (r) => r.querySelector('button.prow[data-id="u1"]').focus());
  await page.keyboard.press("Enter");
  await page.waitForTimeout(150);
  v = await view(page);
  assert.deepEqual([v.open, v.name, v.focus], [false, "Alpha flow", "rbtn"]);
  // Card removed (view switched) with the dialog open.
  await open(page);
  const locked = () => page.evaluate(() => getComputedStyle(document.body).overflowY === "hidden");
  assert.equal(await locked(), true);
  await page.evaluate(() => window.__e.el.remove());
  await page.waitForTimeout(100);
  assert.equal(await locked(), false);
  await page.evaluate(() => document.getElementById("box").appendChild(window.__e.el));
  await page.waitForTimeout(100);
  v = await view(page);
  assert.deepEqual([v.open, v.name], [false, "Alpha flow"]);
  await done(env);
});

// 10: skeleton rows while loading, the tile's error text; German; touch.
await scenario("loading, error, German", async (browser) => {
  const env = await editor(browser, { language: "de", viewport: [390, 844], width: 350 });
  const { page } = env;
  await page.evaluate(() => { window.__e.hold.choices = true; });
  await open(page);
  assert.equal(await inPick(page, (r) => r.querySelectorAll(".ploading .pskel").length), 4);
  await page.evaluate(() => { window.__e.fail.choices = "boom"; window.__e.release.choices(); });
  await page.waitForTimeout(80);
  assert.equal(await inPick(page, (r) => r.querySelector(".pempty[role=alert]").textContent), "Die Profile konnten nicht geladen werden");
  await inPick(page, (r) => r.querySelector(".pclose").click());
  await page.evaluate(() => { window.__e.hold.choices = false; window.__e.fail.choices = null; });
  await open(page);
  assert.equal(await inPick(page, (r) => r.querySelector("h2").textContent), "Brühprofil wählen");
  assert.equal(await inPick(page, (r) => r.activeElement.tagName), "INPUT");
  await done(env);
});

// The editor falls into its error state (the list fails after a change
// elsewhere): the open dialog closes and the page is free again.
await scenario("error state closes", async (browser) => {
  const env = await editor(browser);
  const { page } = env;
  await open(page);
  await page.evaluate(() => { const m = window.__e; m.fail["profile/list"] = "boom"; m.data.profiles[0].label = "Renamed"; m.update(); });
  await page.waitForTimeout(150);
  const state = await page.evaluate(() => ({
    open: !!window.__e.el._profilePick.shadowRoot.querySelector("dialog[open]"),
    text: window.__e.el.shadowRoot.querySelector(".state").textContent,
    locked: getComputedStyle(document.body).overflowY === "hidden",
  }));
  assert.deepEqual(state, { open: false, text: "Could not load the profiles", locked: false });
  await done(env);
});

// In one row the badges and the action buttons are centred on the button.
await scenario("head centred", async (browser) => {
  for (const width of [1100, 700, 420, 280]) {
    const env = await editor(browser, { width, viewport: [1180, 820] });
    const rows = await env.page.evaluate(() => {
      const el = window.__e.el;
      const mid = (n) => { const b = n.getBoundingClientRect(); return { y: b.y + b.height / 2, top: b.top, bottom: b.bottom }; };
      const button = mid(el._profilePick);
      return [".badges", ".actions"].map((s) => mid(el.shadowRoot.querySelector(s)))
        .filter((m) => m.top < button.bottom && m.bottom > button.top)
        .map((m) => Math.abs(m.y - button.y));
    });
    if (width === 1100) assert.equal(rows.length, 2, "one row at 1100 px");
    assert.ok(rows.every((d) => d < 1), `${width}: ${rows}`);
    await done(env);
  }
});

// Touch: a tap opens (no on-screen keyboard: the dialog has the focus, not
// the search field), a tap chooses, the close button closes.
await scenario("touch", async (browser) => {
  const env = await editor(browser, { viewport: [390, 844], width: 350, touch: true });
  const { page } = env;
  const tap = async (selector) => {
    const box = await inPick(page, (r, s) => {
      const el = r.querySelector(s);
      el.scrollIntoView({ block: "nearest" });
      const b = el.getBoundingClientRect();
      return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
    }, selector);
    await page.touchscreen.tap(box.x, box.y);
    await page.waitForTimeout(150);
  };
  await tap("button.rbtn");
  assert.equal((await view(page)).open, true);
  // (Desktop engines report a fine pointer even with touch: the focus rule
  // itself is the tile's, tested in card_recipe_picker_dom_test.mjs.)
  await tap('button.prow[data-id="u3"]');
  let v = await view(page);
  assert.deepEqual([v.open, v.name], [false, "Gentle six"]);
  await tap("button.rbtn");
  await tap(".pclose");
  v = await view(page);
  assert.deepEqual([v.open, v.name], [false, "Gentle six"]);
  await done(env);
});

for (const b of Object.values(browsers)) await b.close();
console.log(`card editor pick: ${scenarios} scenarios OK`);
