// Browser test (headless Chromium) of the bean and brew profile buttons of
// the recipe tile (decision 0095): the buttons look like the recipe button,
// the profile's graph stands in its button in the size the preview draws it,
// a tile never shows the graph twice or not at all.
// Run: node tests/card_choice_button_test.mjs (also run by test_card.py;
// skips without Playwright / Chromium).
import assert from "node:assert/strict";
import { loadPlaywright } from "./pw_helper.mjs";
import { BEAN, PROFILE, RECIPE, choices, inFeature, mount, setup } from "./card_choices_harness.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card choice buttons: SKIP (Playwright not available)");
  process.exit(0);
}
let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card choice buttons: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}
let scenarios = 0;

const text = (page, type) => inFeature(page, type, (root) => root.querySelector("button.rbtn").innerText.replace(/\s+/g, " ").trim());
// The graphs a tile draws: the preview's own and the button's.
const graphs = (page) => page.evaluate(() => {
  const count = (el) => (el ? el.shadowRoot.querySelectorAll("svg").length : 0);
  const select = window.__m.features["profile-select"];
  const child = select && select.isConnected && select.shadowRoot.querySelector("coffee-assistant-profile-preview");
  const preview = window.__m.features["profile-preview"];
  return {
    button: child && child.style.display !== "none" ? count(child) : 0,
    preview: preview ? preview.shadowRoot.querySelectorAll(".graph > svg").length : 0,
  };
});
// Sizes and places of the graph parts inside the graph element, relative to its width.
const graphBoxes = (root) => {
  const host = root.host;
  const base = host.getBoundingClientRect();
  return [".chips", ".graph > svg", ".phases"].map((s) => {
    const r = root.querySelector(s).getBoundingClientRect();
    return [Math.round(r.x - base.x), Math.round(r.width), Math.round(r.height)];
  });
};

// 1. Both buttons: the texts, a dialog button, the recipe button's tokens.
for (const [language, bean, profile] of [["en", "Bean Sample Bean", "Brew profile Zeta flow"], ["de", "Bohne Sample Bean", "Brühprofil Zeta flow"]]) {
  const { ctx, page, errors } = await setup(browser, { language, features: ["bean-select", "profile-select", "recipe-select"] });
  assert.equal(await text(page, "bean-select"), bean);
  assert.equal(await text(page, "profile-select"), profile);
  const look = (type) => inFeature(page, type, (root) => {
    const s = (sel, keys) => { const st = getComputedStyle(root.querySelector(sel)); return keys.map((k) => st.getPropertyValue(k)); };
    return {
      button: s("button.rbtn", ["border-radius", "background-color", "color", "border-top-style", "font-family", "cursor"]),
      badge: s(".rbadge", ["width", "height", "border-radius", "background-color", "color"]),
      top: s(".rtop", ["font-size", "color", "font-weight"]),
      name: s(".rname", ["font-size", "font-weight", "color"]),
    };
  });
  const recipe = await look("recipe-select");
  for (const type of ["recipe-select", "bean-select", "profile-select"]) {
    assert.equal(await inFeature(page, type, (root) => root.querySelectorAll(".rchev").length), 0, `${type}: no chevron`);
  }
  for (const type of ["bean-select", "profile-select"]) assert.deepEqual(await look(type), recipe, type);
  // Padding and gap of the button's row, as the recipe button's.
  const row = (type, sel) => inFeature(page, type, (root, sel) => { const s = getComputedStyle(root.querySelector(sel)); return [s.paddingTop, s.paddingLeft, s.columnGap, s.minHeight]; }, sel);
  const want = await row("recipe-select", "button.rbtn");
  assert.deepEqual(await row("bean-select", "button.rbtn"), want);
  assert.deepEqual(await row("profile-select", ".rrow"), want);
  for (const type of ["bean-select", "profile-select"]) {
    const attrs = await inFeature(page, type, (root) => { const b = root.querySelector("button.rbtn"); return [b.localName, b.getAttribute("aria-haspopup"), b.getAttribute("aria-expanded"), b.disabled, Math.round(b.getBoundingClientRect().height) >= 56]; });
    assert.deepEqual(attrs, ["button", "dialog", "false", false, true], type);
  }
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 2. Without beans "No bean"; without the bean entity nothing; unavailable
//    disabled.
{
  const { ctx, page, errors } = await setup(browser, { bean: "none", data: choices({ beans: [] }) });
  assert.equal(await text(page, "bean-select"), "Bean No bean");
  assert.equal(await page.evaluate(() => window.__m.features["bean-select"].style.display), "block");
  await page.evaluate(({ BEAN, PROFILE }) => window.__m.update({ [BEAN]: { state: "unavailable", attributes: { options: undefined } }, [PROFILE]: { state: "unavailable", attributes: { options: undefined } } }), { BEAN, PROFILE });
  for (const type of ["bean-select", "profile-select"]) {
    assert.equal(await inFeature(page, type, (root) => root.querySelector("button.rbtn").disabled), true, type);
    await inFeature(page, type, (root) => root.querySelector("button.rbtn").click());
    assert.equal(await inFeature(page, type, (root) => !!root.querySelector("dialog")), false, type);
  }
  await page.evaluate(() => {
    const m = window.__m;
    const states = { ...m.hass.states };
    delete states["select.kitchen_scale_bean"];
    m.hass = { ...m.hass, states };
    m.features["bean-select"].hass = m.hass;
  });
  assert.equal(await page.evaluate(() => window.__m.features["bean-select"].style.display), "none");
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 3. The graph in the button has the size the preview draws it, at 308 and
//    342 px, pump and pour-over profiles; the parameter rows stay.
for (const width of [308, 342]) {
  for (const profile of ["Zeta flow", "Gentle six", "Two Pours"]) {
    const alone = await setup(browser, { width, profile, features: ["profile-preview"] });
    const want = await inFeature(alone.page, "profile-preview", graphBoxes);
    await alone.ctx.close();
    const { ctx, page, errors } = await setup(browser, { width, profile });
    await page.waitForTimeout(100);
    const got = await page.evaluate(({ src }) => {
      const child = window.__m.features["profile-select"].shadowRoot.querySelector("coffee-assistant-profile-preview");
      return new Function("root", `return (${src})(root)`)(child.shadowRoot);
    }, { src: graphBoxes.toString() });
    assert.deepEqual(got, want, `${profile} at ${width}`);
    assert.equal(got[1][1], width, "the full width of the feature row, not the button's padding");
    assert.deepEqual(got.map((b) => b[2]), [14, 36, 12]);
    assert.deepEqual(await graphs(page), { button: 1, preview: 0 }, `${profile} once`);
    if (profile === "Two Pours") {
      assert.equal(await inFeature(page, "profile-preview", (root) => root.querySelectorAll("[data-role=param-row]").length), 2);
    }
    assert.deepEqual(errors, []);
    await ctx.close();
    scenarios++;
  }
}

// 4. Never twice, never none: the order of the features, without the button,
//    a failing fetch of the button, another tile without a button, and the
//    button leaving the tile.
{
  const late = await setup(browser, { features: ["profile-preview", "profile-select"] });
  assert.deepEqual(await graphs(late.page), { button: 1, preview: 0 }, "preview first");
  await late.page.evaluate(() => window.__m.features["profile-select"].remove());
  assert.deepEqual(await graphs(late.page), { button: 0, preview: 1 }, "button gone");
  await late.page.evaluate(() => window.__m.card.appendChild(window.__m.features["profile-select"]));
  await late.page.waitForTimeout(100);
  assert.deepEqual(await graphs(late.page), { button: 1, preview: 0 }, "back");
  // Another card with a preview only keeps its graph.
  await late.page.evaluate(() => {
    const m = window.__m;
    document.getElementById("box").insertAdjacentHTML("beforeend", "<ha-card></ha-card>");
    const card = document.getElementById("box").lastElementChild;
    const el = document.createElement("coffee-assistant-profile-preview");
    el.setConfig({ type: "custom:coffee-assistant-profile-preview" });
    el.hass = m.hass;
    el.context = m.context;
    card.appendChild(el);
    m.features.other = el;
  });
  await late.page.waitForTimeout(100);
  assert.equal(await inFeature(late.page, "other", (root) => root.querySelectorAll(".graph > svg").length), 1);
  assert.deepEqual(await graphs(late.page), { button: 1, preview: 0 });
  await late.ctx.close();
  scenarios++;

  const { ctx, page } = await setup(browser, { features: [] });
  await page.evaluate(() => {
    const m = window.__m;
    const callWS = m.hass.callWS;
    let first = true;
    // The button's own fetch fails, the preview's works.
    m.hass = { ...m.hass, callWS: (msg) => (msg.type.endsWith("/profile") && first ? ((first = false), Promise.reject(new Error("x"))) : callWS(msg)) };
    for (const type of ["profile-select", "profile-preview"]) {
      const el = document.createElement(`coffee-assistant-${type}`);
      el.setConfig({ type: `custom:coffee-assistant-${type}` });
      el.hass = m.hass;
      el.context = m.context;
      m.card.appendChild(el);
      m.features[type] = el;
    }
  });
  await page.waitForTimeout(150);
  assert.deepEqual(await graphs(page), { button: 0, preview: 1 }, "the preview draws what the button cannot");
  await ctx.close();
  scenarios++;
}

// 5. Standard and Target time have no graph in the button; their rows stay.
for (const profile of ["Standard", "Target time"]) {
  const { ctx, page, errors } = await setup(browser, { profile });
  assert.deepEqual(await graphs(page), { button: 0, preview: 0 }, profile);
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 6. Another profile loading: the graph's height stays reserved, no old
//    picture; then the new graph.
{
  const { ctx, page, errors } = await setup(browser);
  const height = () => inFeature(page, "profile-select", (root) => Math.round(root.querySelector("button.rbtn").getBoundingClientRect().height));
  const before = await height();
  await page.evaluate((id) => {
    window.__m.holds.profile = true;
    window.__m.update({ [id]: { state: "Gentle six" } });
  }, PROFILE);
  assert.equal(await height(), before, "reserved");
  assert.deepEqual(await graphs(page), { button: 0, preview: 0 }, "no old picture");
  await page.evaluate(() => { window.__m.holds.profile = false; window.__m.held.splice(0).forEach((r) => r()); });
  await page.waitForTimeout(100);
  assert.deepEqual(await graphs(page), { button: 1, preview: 0 });
  assert.equal(await height(), before);
  assert.equal(await text(page, "profile-select").then((t) => t.startsWith("Brew profile Gentle six")), true);
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 7. The bean that differs from the recipe is marked.
{
  const { ctx, page } = await setup(browser);
  const outline = () => inFeature(page, "bean-select", (root) => root.querySelector(".choice").style.outline);
  assert.equal(await outline(), "");
  await page.evaluate((RECIPE) => window.__m.update({ [RECIPE]: { state: "r", attributes: { modified: true, modified_fields: ["bean"] } } }), RECIPE);
  assert.match(await outline(), /solid/);
  await ctx.close();
  scenarios++;
}

// 8. Touching a button sends a grind setting tapped in the grind feature.
for (const type of ["bean-select", "profile-select"]) {
  const { ctx, page } = await setup(browser, { features: [] });
  await page.evaluate((type) => {
    const m = window.__m;
    const GRIND = "number.kitchen_scale_grind_setting";
    m.hass = {
      ...m.hass,
      entities: { ...m.hass.entities, [GRIND]: { entity_id: GRIND, platform: "coffee_assistant", translation_key: "grind_setting", device_id: "d1" } },
      states: { ...m.hass.states, [GRIND]: { entity_id: GRIND, state: "8", attributes: { min: 0, max: 40, step: 1 } } },
    };
    for (const t of ["grind-select", type]) {
      const el = document.createElement(`coffee-assistant-${t}`);
      el.setConfig({ type: `custom:coffee-assistant-${t}` });
      el.hass = m.hass;
      el.context = m.context;
      m.card.appendChild(el);
      m.features[t] = el;
    }
  }, type);
  await page.waitForTimeout(100);
  const sent = () => page.evaluate(() => window.__m.calls.filter((c) => c[1] === "set_value").map((c) => c[2].value));
  await inFeature(page, "grind-select", (root) => {
    const plus = root.querySelector("[data-action$='-inc']");
    plus.click();
  });
  assert.deepEqual(await sent(), [], "still waiting");
  await inFeature(page, type, (root) => root.querySelector("button.rbtn").dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, composed: true })));
  assert.deepEqual(await sent(), [9], type);
  await ctx.close();
  scenarios++;
}

// 9. The text outline in the button's graph has the button's surface.
{
  const { ctx, page } = await setup(browser, { profile: "Zeta flow" });
  const got = await page.evaluate(() => {
    const root = window.__m.features["profile-select"].shadowRoot;
    const graph = root.querySelector("coffee-assistant-profile-preview").shadowRoot;
    const probe = document.createElementNS("http://www.w3.org/2000/svg", "text");
    graph.querySelector(".graph svg").appendChild(probe);
    const ref = document.createElement("i");
    ref.style.color = "color-mix(in srgb, var(--primary-text-color) 6%, var(--card-background-color))";
    root.querySelector("button.rbtn").appendChild(ref);
    return [getComputedStyle(probe).stroke, getComputedStyle(ref).color];
  });
  assert.equal(got[0], got[1]);
  await ctx.close();
  scenarios++;
}

console.log(`card choice buttons: ${scenarios} scenarios OK`);
await browser.close();
