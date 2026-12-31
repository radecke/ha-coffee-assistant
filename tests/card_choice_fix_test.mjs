// Browser test (headless Chromium and WebKit) of the bean and brew profile
// dialogs: the row menu, the delete confirmation against recipes changed
// elsewhere, the bean name on the recipe button, the focus after an action,
// user texts with "$", "Add" without a list, an unavailable select and the
// profile button's label.
// Run: node tests/card_choice_fix_test.mjs (also run by test_card.py;
// skips without Playwright / Chromium).
import assert from "node:assert/strict";
import { loadPlaywright } from "./pw_helper.mjs";
import { BEAN, PROFILE, RECIPE, choices, day, inFeature, openPicker, setup } from "./card_choices_harness.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card choice fixes: SKIP (Playwright not available)");
  process.exit(0);
}
const browsers = {};
for (const name of ["chromium", "webkit"]) {
  try {
    browsers[name] = await pw[name].launch({ headless: true });
  } catch (err) {
    console.log(`card choice fixes: no ${name}: ${String(err).split("\n")[0]}`);
  }
}
if (!browsers.chromium) {
  console.log("card choice fixes: SKIP (no Chromium)");
  process.exit(0);
}
let scenarios = 0;
// ONLY=<part of a name> runs those scenarios.
const scenario = async (name, fn, names = ["chromium"]) => {
  if (process.env.ONLY && !name.includes(process.env.ONLY)) return;
  for (const b of names) {
    if (!browsers[b]) continue;
    try {
      await fn(browsers[b]);
    } catch (err) {
      console.error(`scenario "${name}" failed in ${b}`);
      throw err;
    }
  }
  scenarios++;
};
const BOTH = ["chromium", "webkit"];

const B = "bean-select";
const P = "profile-select";
const R = "recipe-select";
const click = (page, type, sel) => inFeature(page, type, (root, sel) => root.querySelector(sel).click(), sel);
const text = (page, type, sel) => inFeature(page, type, (root, sel) => {
  const el = root.querySelector(sel);
  return el && !el.hidden ? el.textContent.replace(/\s+/g, " ").trim() : null;
}, sel);
const items = (page) => inFeature(page, B, (root) => [...root.querySelectorAll(".pform li")].map((e) => e.textContent));
const okButton = (page) => inFeature(page, B, (root) => {
  const b = root.querySelector("[data-action=bean-ok]");
  return b && { text: b.textContent, disabled: b.disabled };
});
const type = (page, sel, value) => inFeature(page, B, (root, a) => {
  const el = root.querySelector(a.sel);
  el.focus();
  el.value = a.value;
  el.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
}, { sel, value });
const calls = (page) => page.evaluate(() => window.__m.calls.map((c) => c.slice(0, 3)));
const wsCount = (page) => page.evaluate(() => window.__m.ws.filter((k) => k === "choices").length);
const action = async (page, id, what) => {
  await click(page, B, `[data-action=bean-menu][data-id=${id}]`);
  await click(page, B, `.pmenu [data-action=bean-${what}]`);
  await page.waitForTimeout(50);
};
const open = async (browser, opts = {}) => {
  const env = await setup(browser, opts);
  await openPicker(env.page, B);
  return env;
};
// A recipe added (or removed) elsewhere; ``tell``: the recipe select says so.
const recipesElsewhere = (page, beanId, list, tell = true) => page.evaluate(async ({ beanId, list, tell, RECIPE }) => {
  const m = window.__m;
  m.data.beans.find((b) => b.id === beanId).recipes = list;
  if (tell) m.update({ [RECIPE]: { attributes: { options: ["none", ...m.data.beans.flatMap((b) => b.recipes.map((r) => r.name))] } } });
  await new Promise((r) => setTimeout(r, 80));
}, { beanId, list, tell, RECIPE });
const rec = (id, name) => ({ id, name, method: "espresso", follows_rename: true });
const ok = async (page) => {
  await click(page, B, "[data-action=bean-ok]");
  await page.waitForTimeout(80);
};

await scenario("the bean menu looks like the recipe menu", async (browser) => {
  const recipe = { id: "r1", name: "Sample Bean Morning", bean: "b1", bean_name: "Sample Bean", method: "espresso", dose: 17, grind: 9, uses: 1, last_used: day(1) };
  const env = await setup(browser, {
    features: [R, B],
    recipes: { entry_id: "e1", recipes: [recipe], active: "r1", pourover_profiles: [], current: {}, pourover_limits: {} },
    recipeState: { state: recipe.name, attributes: { options: ["none", recipe.name], recipe_id: "r1", modified: false, modified_fields: [] } },
  });
  const { page, ctx, errors } = env;
  const look = (feature, sel) => inFeature(page, feature, (root, sel) => {
    const item = root.querySelector(sel);
    // A key press first: focus set by script then counts as keyboard focus.
    item.focus();
    const svg = item.querySelector("svg");
    const s = getComputedStyle(item);
    const box = svg.getBoundingClientRect();
    return {
      icon: [Math.round(box.width), Math.round(box.height)], fill: getComputedStyle(svg).fill === s.color,
      height: Math.round(item.getBoundingClientRect().height),
      ring: [s.outlineStyle, s.outlineWidth, s.outlineOffset],
    };
  }, sel);
  await click(page, R, "button.more");
  await page.waitForTimeout(80);
  await page.keyboard.press("Shift");
  const recipeMenu = { rename: await look(R, "[data-action=rename]"), delete: await look(R, "[data-action=delete]") };
  await click(page, R, "button.more");
  await openPicker(page, B);
  await click(page, B, "[data-action=bean-menu][data-id=b1]");
  await page.keyboard.press("Shift");
  const beanMenu = { rename: await look(B, "[data-action=bean-rename]"), delete: await look(B, "[data-action=bean-delete]") };
  assert.deepEqual(recipeMenu.rename, { icon: [20, 20], fill: true, height: 44, ring: ["solid", "2px", "-2px"] });
  assert.deepEqual(beanMenu, recipeMenu);
  assert.deepEqual(errors, []);
  await ctx.close();
}, BOTH);

await scenario("delete: the list is read when the form opens and follows the recipe select", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  // Added elsewhere, nothing told: the opening form reads it.
  await recipesElsewhere(page, "b2", [rec("r3", "Harbour Soup"), rec("r8", "Harbour Eight")], false);
  await page.evaluate(() => { window.__m.holds.choices = true; });
  await action(page, "b2", "delete");
  assert.equal((await okButton(page)).disabled, true, "locked until the answer is there");
  await page.evaluate(() => { window.__m.holds.choices = false; window.__m.release(); });
  await page.waitForTimeout(80);
  assert.deepEqual(await items(page), ["Harbour Soup", "Harbour Eight"]);
  assert.deepEqual(await okButton(page), { text: "Delete bean and 2 recipes", disabled: false });
  assert.equal(await inFeature(page, B, (r) => r.activeElement && r.activeElement.dataset.action), "bean-cancel", "focus stays");
  // Added while the form is open.
  await recipesElsewhere(page, "b2", [rec("r3", "Harbour Soup"), rec("r8", "Harbour Eight"), rec("r9", "Harbour Nine")]);
  assert.deepEqual(await items(page), ["Harbour Soup", "Harbour Eight", "Harbour Nine"]);
  assert.equal((await okButton(page)).text, "Delete bean and 3 recipes");
  // Removed while the form is open.
  await recipesElsewhere(page, "b2", [rec("r9", "Harbour Nine")]);
  assert.deepEqual(await items(page), ["Harbour Nine"]);
  assert.equal((await okButton(page)).text, "Delete bean and 1 recipe");
  await ok(page);
  assert.deepEqual(await calls(page), [["coffee_assistant", "delete_bean", { config_entry_id: "e1", bean_id: "b2", delete_recipes: true }]]);
  assert.deepEqual(errors, []);
  await ctx.close();
}, BOTH);

await scenario("delete: never a recipe the confirmation did not show", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  const CHANGED = "The recipes of this bean changed. Check the list and confirm again.";
  // A bean without recipes gets one, unnoticed.
  await action(page, "b5", "delete");
  assert.equal((await okButton(page)).text, "Delete bean");
  await recipesElsewhere(page, "b5", [rec("r7", "Old Town Seven")], false);
  await ok(page);
  assert.deepEqual(await calls(page), [], "nothing deleted");
  assert.deepEqual(await items(page), ["Old Town Seven"]);
  assert.equal(await text(page, B, ".pform .error"), CHANGED);
  // One more, after the form showed the list.
  await recipesElsewhere(page, "b5", [rec("r7", "Old Town Seven"), rec("r6", "Old Town Six")], false);
  await ok(page);
  assert.deepEqual(await calls(page), []);
  assert.deepEqual(await items(page), ["Old Town Seven", "Old Town Six"]);
  await ok(page);
  assert.deepEqual(await calls(page), [["coffee_assistant", "delete_bean", { config_entry_id: "e1", bean_id: "b5", delete_recipes: true }]]);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("delete: no answer no delete; after an error the list is read again", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  const FAILED = "Could not load the beans";
  await page.evaluate(() => { window.__m.fail.choices = "offline"; });
  await action(page, "b2", "delete");
  assert.equal(await text(page, B, ".pform .error"), FAILED);
  assert.equal((await okButton(page)).disabled, true);
  // Opened again with an answer, which is then missing at the confirmation.
  await click(page, B, "[data-action=bean-cancel]");
  await page.evaluate(() => { delete window.__m.fail.choices; });
  await action(page, "b2", "delete");
  assert.equal((await okButton(page)).disabled, false);
  await page.evaluate(() => { window.__m.fail.choices = "offline"; });
  await ok(page);
  assert.equal(await text(page, B, ".pform .error"), FAILED);
  assert.deepEqual(await calls(page), []);
  // The service refuses: its message, and the recipes as they are now.
  await click(page, B, "[data-action=bean-cancel]");
  await page.evaluate(() => { delete window.__m.fail.choices; });
  await action(page, "b2", "delete");
  await page.evaluate(() => {
    const m = window.__m;
    const call = m.hass.callService;
    m.hass.callService = (...a) => {
      m.data.beans.find((b) => b.id === "b2").recipes.push({ id: "r5", name: "Harbour Late", method: "espresso", follows_rename: true });
      m.fail.delete_bean = "Not possible";
      return call(...a);
    };
  });
  await ok(page);
  assert.equal(await text(page, B, ".pform .error"), "Not possible");
  assert.deepEqual(await items(page), ["Harbour Soup", "Harbour Late"]);
  assert.equal((await okButton(page)).disabled, false);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("delete: closed before anything was sent deletes nothing", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  await action(page, "b2", "delete");
  await page.evaluate(() => { window.__m.holds.choices = true; });
  await ok(page);
  await click(page, B, "button.pclose");
  await page.evaluate(() => { window.__m.holds.choices = false; window.__m.release(); });
  await page.waitForTimeout(80);
  assert.deepEqual(await calls(page), []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("the recipe button follows a bean rename that renames no recipe", async (browser) => {
  const recipe = { id: "r1", name: "Sunday", bean: "b1", bean_name: "Sample Bean", method: "espresso", dose: 17, grind: 9, uses: 1, last_used: day(1) };
  const env = await setup(browser, {
    features: [R],
    recipes: { entry_id: "e1", recipes: [recipe], active: "r1", pourover_profiles: [], current: {}, pourover_limits: {} },
    recipeState: { state: "Sunday", attributes: { options: ["none", "Sunday"], recipe_id: "r1", modified: false, modified_fields: [] } },
  });
  const { page, ctx, errors } = env;
  const top = () => inFeature(page, R, (r) => r.querySelector(".rtop").textContent);
  assert.equal(await top(), "Recipe · Sample Bean");
  await page.evaluate(() => {
    const m = window.__m;
    const call = m.hass.callWS;
    m.hass.callWS = async (msg) => {
      const res = await call(msg);
      if (msg.type.endsWith("/recipes")) res.recipes[0].bean_name = "Other Name";
      return res;
    };
    m.ws.length = 0;
  });
  // Unrelated state updates read nothing.
  await page.evaluate((id) => { window.__m.update({ [id]: { state: "Gentle six" } }); }, PROFILE);
  await page.evaluate((id) => { window.__m.update({ [id]: { state: "Harbour" } }); }, BEAN);
  await page.waitForTimeout(80);
  assert.deepEqual(await page.evaluate(() => window.__m.ws.filter((k) => k === "recipes")), []);
  await page.evaluate((id) => { window.__m.update({ [id]: { state: "Other Name", attributes: { options: ["Other Name"] } } }); }, BEAN);
  await page.waitForTimeout(80);
  assert.equal(await top(), "Recipe · Other Name");
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("focus after add, rename and delete", async (browser) => {
  const { page, ctx, errors } = await open(browser, { width: 342, viewport: [390, 844] });
  await page.evaluate((BEAN) => {
    const m = window.__m;
    const call = m.hass.callService;
    m.hass.callService = async (domain, service, data, ...rest) => {
      const res = await call(domain, service, data, ...rest);
      const beans = m.data.beans;
      if (service === "add_bean") beans.push({ id: "b9", name: data.name, uses: 0, last_used: null, recipes: [] });
      if (service === "rename_bean") beans.find((b) => b.id === data.bean).name = data.name;
      if (service === "delete_bean") m.data.beans = beans.filter((b) => b.id !== data.bean_id);
      // As Home Assistant does: the new options arrive before the answer.
      m.update({ [BEAN]: { attributes: { options: m.data.beans.map((b) => b.name) } } });
      return res;
    };
  }, BEAN);
  const focused = () => inFeature(page, B, (r) => {
    const a = r.activeElement;
    return a ? [a.localName, a.dataset.action || "", a.dataset.id || ""] : null;
  });
  await click(page, B, "[data-action=bean-add]");
  await type(page, "input[data-role=name]", "Fresh Bag");
  await ok(page);
  assert.deepEqual(await focused(), ["button", "pick", "b9"]);
  await action(page, "b3", "rename");
  await type(page, "input[data-role=name]", "Zulu Dark");
  await ok(page);
  assert.deepEqual(await focused(), ["button", "pick", "b3"]);
  await action(page, "b3", "delete");
  await ok(page);
  assert.deepEqual(await focused(), ["button", "bean-add", ""]);
  assert.deepEqual(errors, []);
  await ctx.close();
}, BOTH);

await scenario("names with $ stay as typed", async (browser) => {
  const name = "Cash $& $1 $$";
  const data = choices();
  Object.assign(data.beans.find((b) => b.id === "b1"), { name, recipes: [rec("r1", `${name} Morning`)] });
  const { page, ctx, errors } = await open(browser, { data, bean: name });
  assert.equal(await inFeature(page, B, (r) => r.querySelector("[data-action=bean-menu][data-id=b1]").getAttribute("aria-label")), `Actions for ${name}`);
  await action(page, "b1", "delete");
  assert.equal(await text(page, B, ".pform .ptext"), `Delete the bean “${name}”?`);
  await click(page, B, "[data-action=bean-cancel]");
  await action(page, "b1", "rename");
  await type(page, "input[data-role=name]", "New $& $1");
  assert.equal(await text(page, B, "[data-role=note]"), "The recipe is then named “New $& $1 Morning”.");
  await click(page, B, "[data-action=bean-cancel]");
  await type(page, "input[data-role=search]", "Big $& $$");
  assert.equal(await text(page, B, "[data-action=bean-add-query]"), "Add “Big $& $$”");
  const toast = await page.evaluate(async () => {
    const m = window.__m;
    let message = null;
    m.features["bean-select"].addEventListener("hass-notification", (ev) => { message = ev.detail.message; });
    m.answers.rename_bean = { skipped_recipes: [{ recipe_id: "x", name: "Old $& $$" }] };
    const root = m.features["bean-select"].shadowRoot;
    const search = root.querySelector("input[data-role=search]");
    search.value = "";
    search.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
    root.querySelector("[data-action=bean-menu][data-id=b1]").click();
    root.querySelector("[data-action=bean-rename]").click();
    const input = root.querySelector("input[data-role=name]");
    input.value = "Plain";
    input.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
    root.querySelector("[data-action=bean-ok]").click();
    await new Promise((r) => setTimeout(r, 80));
    return message;
  });
  assert.equal(toast, "Kept their name, the new one is taken or too long: Old $& $$");
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("add without a list: the field at once, a new fetch after an error", async (browser) => {
  const env = await setup(browser, {});
  const { page, ctx, errors } = env;
  await page.evaluate(() => { window.__m.holds.choices = true; });
  await openPicker(page, B);
  await click(page, B, "[data-action=bean-add]");
  assert.ok(await inFeature(page, B, (r) => !!r.querySelector("input[data-role=name]")), "field while loading");
  await type(page, "input[data-role=name]", "Early Bag");
  assert.equal((await okButton(page)).disabled, true, "nothing to send it to yet");
  await page.evaluate(() => { window.__m.holds.choices = false; window.__m.release(); });
  await page.waitForTimeout(80);
  assert.equal(await inFeature(page, B, (r) => r.querySelector("input[data-role=name]").value), "Early Bag");
  assert.equal((await okButton(page)).disabled, false);
  await click(page, B, "button.pclose");
  await page.evaluate(() => { window.__m.fail.choices = "offline"; });
  await openPicker(page, B);
  const before = await wsCount(page);
  await page.evaluate(() => { delete window.__m.fail.choices; });
  await click(page, B, "[data-action=bean-add]");
  await page.waitForTimeout(80);
  assert.equal(await wsCount(page), before + 1, "Add reads again");
  assert.ok(await inFeature(page, B, (r) => !!r.querySelector("input[data-role=name]") && r.querySelectorAll("button.prow").length > 0));
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("an unavailable select locks OK, the entry stays", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  await click(page, B, "[data-action=bean-add]");
  await type(page, "input[data-role=name]", "Later Bag");
  const set = (state) => page.evaluate(async ({ BEAN, state }) => {
    window.__m.update({ [BEAN]: { state } });
    await new Promise((r) => setTimeout(r, 80));
  }, { BEAN, state });
  await set("unavailable");
  assert.equal((await okButton(page)).disabled, true);
  await type(page, "input[data-role=name]", "Later Bag 2");
  assert.equal((await okButton(page)).disabled, true);
  await set("Sample Bean");
  assert.equal((await okButton(page)).disabled, false);
  assert.equal(await inFeature(page, B, (r) => r.querySelector("input[data-role=name]").value), "Later Bag 2");
  await click(page, B, "[data-action=bean-cancel]");
  await type(page, "input[data-role=search]", "Unknown Bag");
  await set("unavailable");
  assert.equal(await inFeature(page, B, (r) => r.querySelector("[data-action=bean-add-query]").disabled), true);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("the profile button is named by label and profile only", async (browser) => {
  const env = await setup(browser, {});
  const { page, ctx, errors } = env;
  assert.equal(await inFeature(page, P, (r) => r.querySelector("button.rbtn").getAttribute("aria-label")), "Brew profile: Zeta flow");
  await page.evaluate((id) => window.__m.update({ [id]: { state: "Gentle six" } }), PROFILE);
  assert.equal(await inFeature(page, P, (r) => r.querySelector("button.rbtn").getAttribute("aria-label")), "Brew profile: Gentle six");
  assert.deepEqual(errors, []);
  await ctx.close();
});

// Holds the next ``choices`` reads; ``release`` answers all of them.
const holdReads = (page) => page.evaluate(() => {
  const m = window.__m;
  const call = m.hass.callWS;
  const held = [];
  m.hass.callWS = (msg) => (msg.type.endsWith("/choices")
    ? new Promise((resolve) => held.push(() => resolve(call(msg))))
    : call(msg));
  m.releaseReads = () => {
    m.hass.callWS = call;
    held.splice(0).forEach((f) => f());
  };
});
const releaseReads = async (page) => {
  await page.evaluate(() => window.__m.releaseReads());
  await page.waitForTimeout(80);
};

await scenario("an old answer never acts on a newer form", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  await action(page, "b2", "delete");
  await holdReads(page);
  await ok(page);
  await click(page, B, "[data-action=bean-cancel]");
  await action(page, "b2", "delete");
  await releaseReads(page);
  assert.deepEqual(await calls(page), [], "the cancelled delete stays cancelled");
  assert.deepEqual(await items(page), ["Harbour Soup"]);
  assert.deepEqual(await okButton(page), { text: "Delete bean and 1 recipe", disabled: false });
  await ok(page);
  assert.equal((await calls(page)).length, 1, "the new form works");
  // A running add answers after a new "Add" form was opened.
  await page.evaluate(() => { window.__m.holds.add_bean = true; window.__m.calls.length = 0; });
  await click(page, B, "[data-action=bean-add]");
  await type(page, "input[data-role=name]", "First Bag");
  await ok(page);
  await click(page, B, "[data-action=bean-cancel]");
  await click(page, B, "[data-action=bean-add]");
  await type(page, "input[data-role=name]", "Second Bag");
  await page.evaluate(() => window.__m.release());
  await page.waitForTimeout(80);
  assert.equal(await inFeature(page, B, (r) => r.querySelector("input[data-role=name]").value), "Second Bag");
  assert.equal((await okButton(page)).disabled, false);
  assert.deepEqual(errors, []);
  await ctx.close();
}, BOTH);

await scenario("a chosen filter keeps the focus", async (browser) => {
  const { page, ctx, errors } = await setup(browser, {});
  const chosen = (feature) => inFeature(page, feature, (r) => {
    const a = r.activeElement;
    return [a && a.dataset.value, [...r.querySelectorAll(".chip[aria-pressed=true]")].map((c) => c.dataset.value)];
  });
  const press = async (feature, action, value) => {
    await inFeature(page, feature, (r, s) => r.querySelector(s).focus(), `.chip[data-action=${action}][data-value=${value}]`);
    await page.keyboard.press("Space");
    await page.waitForTimeout(50);
  };
  await openPicker(page, P);
  await press(P, "pick-group", "pressure");
  assert.deepEqual(await chosen(P), ["pressure", ["pressure"]]);
  await page.keyboard.press("Space");
  await page.waitForTimeout(50);
  assert.deepEqual(await chosen(P), ["pressure", ["pressure"]]);
  await press(P, "pick-origin", "builtin");
  assert.deepEqual(await chosen(P), ["builtin", ["pressure", "builtin"]]);
  await click(page, P, "button.pclose");
  await openPicker(page, B);
  await press(B, "pick-method", "pourover");
  await page.keyboard.press("Space");
  await page.waitForTimeout(50);
  assert.deepEqual(await chosen(B), ["pourover", ["pourover"]]);
  assert.deepEqual(errors, []);
  await ctx.close();
}, BOTH);

await scenario("the bean of the delete form is gone", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  const remove = (id, tell) => page.evaluate(async ({ id, tell, BEAN }) => {
    const m = window.__m;
    m.data.beans = m.data.beans.filter((b) => b.id !== id);
    if (tell) m.update({ [BEAN]: { attributes: { options: m.data.beans.map((b) => b.name) } } });
    await new Promise((r) => setTimeout(r, 80));
  }, { id, tell, BEAN });
  const state = () => inFeature(page, B, (r) => ({
    form: !!r.querySelector(".pform"),
    alert: [...r.querySelectorAll("[role=alert]")].filter((x) => !x.hidden).map((x) => x.textContent),
    focus: r.activeElement && r.activeElement.dataset.action,
  }));
  const GONE = { form: false, alert: ["This bean no longer exists."], focus: "bean-add" };
  // Reported by the bean select.
  await action(page, "b2", "delete");
  await remove("b2", true);
  assert.deepEqual(await state(), GONE);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(50);
  assert.equal(await inFeature(page, B, (r) => !!r.querySelector("dialog[open]")), false, "no hidden form takes the Escape");
  // Found at the confirmation.
  await openPicker(page, B);
  await action(page, "b5", "delete");
  await remove("b5", false);
  await ok(page);
  assert.deepEqual(await state(), GONE);
  assert.deepEqual(await calls(page), []);
  // The next form takes the message away.
  await action(page, "b1", "delete");
  assert.deepEqual((await state()).alert, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

for (const b of Object.values(browsers)) await b.close();
console.log(`card choice fixes: ${scenarios} scenarios OK`);
