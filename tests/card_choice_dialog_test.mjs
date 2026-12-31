// Browser test (headless Chromium) of the brew profile and bean picker
// dialogs (decision 0095), against a mock of the ``choices`` websocket
// answer: groups, sorting, filters, search, rows, choosing, the bean
// management and everything that must not lose a typed entry.
// Run: node tests/card_choice_dialog_test.mjs (also run by test_card.py;
// skips without Playwright / Chromium).
import assert from "node:assert/strict";
import { loadPlaywright } from "./pw_helper.mjs";
import { BEAN, PROFILE, RECIPE, SWITCH, choices, day, inFeature, openPicker, setup } from "./card_choices_harness.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card choice dialogs: SKIP (Playwright not available)");
  process.exit(0);
}
let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card choice dialogs: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}
let scenarios = 0;
const scenario = async (name, fn) => {
  try {
    await fn();
  } catch (err) {
    console.error(`scenario "${name}" failed`);
    throw err;
  }
  scenarios++;
};

const P = "profile-select";
const B = "bean-select";
const flat = (s) => s.replace(/\s+/g, " ").trim();
const list = (page, type, sel) => inFeature(page, type, (root, sel) => [...root.querySelectorAll(sel)].map((e) => e.textContent.replace(/\s+/g, " ").trim()), sel);
const groups = (page, type) => inFeature(page, type, (root) => [...root.querySelectorAll(".grp")].map((g) => [g.querySelector(".ghead").textContent, [...g.querySelectorAll(".pname")].map((e) => e.textContent)]));
const names = async (page, type) => (await groups(page, type)).flatMap((g) => g[1]);
const chips = (page, type) => list(page, type, "button.chip");
const click = (page, type, sel) => inFeature(page, type, (root, sel) => root.querySelector(sel).click(), sel);
const chip = (page, type, label) => inFeature(page, type, (root, label) => [...root.querySelectorAll("button.chip")].find((c) => c.textContent === label).click(), label);
const type = (page, feature, sel, value) => inFeature(page, feature, (root, a) => {
  const el = root.querySelector(a.sel);
  el.focus();
  el.value = a.value;
  el.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
}, { sel, value });
const search = (page, feature, value) => type(page, feature, "input[data-role=search]", value);
const isOpen = (page, feature) => inFeature(page, feature, (root) => !!root.querySelector("dialog.picker[open]"));
const calls = (page) => page.evaluate(() => window.__m.calls.map((c) => c.slice(0, 3)));
const rowOf = (page, feature, name, sel = "button.prow") => inFeature(page, feature, (root, a) => {
  const row = [...root.querySelectorAll("button.prow")].find((r) => r.querySelector(".pname").textContent === a.name);
  if (!row) return null;
  (a.sel === "button.prow" ? row : row.parentElement.querySelector(a.sel)).click();
  return true;
}, { name, sel });
const menuAction = async (page, name, action) => {
  await rowOf(page, B, name, ".pmore");
  await click(page, B, `.pmenu [data-action=${action}]`);
};
const open = async (opts, feature = P) => {
  const env = await setup(browser, opts);
  await openPicker(env.page, feature);
  return env;
};

// ------------------------------------------------ brew profile dialog

await scenario("groups in fixed order, alphabetical in each, recents, rows", async () => {
  const { ctx, page, errors } = await open();
  assert.equal(await isOpen(page, P), true);
  assert.equal(await inFeature(page, P, (r) => r.querySelector("h2").textContent), "Choose a brew profile");
  assert.deepEqual(await groups(page, P), [
    ["Flow", ["Alpha flow", "Zeta flow"]],
    ["Pressure", ["Gentle six", "Lever"]],
    ["Pump power", ["Standard", "Target time"]],
    ["Pour-over", ["Two Pours"]],
  ]);
  // Recent: newest three with a use, without the unusable profile.
  assert.deepEqual(await list(page, P, ".rcard .rc-name"), ["Zeta flow", "Gentle six", "Two Pours"]);
  assert.equal(await inFeature(page, P, (r) => r.querySelectorAll(".rcard .mini path").length >= 3), true);
  const rows = await inFeature(page, P, (r) => Object.fromEntries([...r.querySelectorAll("button.prow")].map((b) => [b.querySelector(".pname").textContent, {
    sub: b.querySelector(".pvals").firstChild.textContent, right: b.querySelector(".pright").innerText.replace(/\s+/g, " ").trim(), current: b.getAttribute("aria-current"), disabled: b.disabled, mini: !!b.querySelector("svg.mini"),
  }])));
  assert.equal(rows["Zeta flow"].sub, "2 recipes");
  assert.equal(rows["Zeta flow"].right, "yesterday brewed 5×");
  assert.equal(rows["Zeta flow"].current, "true");
  assert.equal(rows["Alpha flow"].sub, "No recipe");
  assert.equal(rows["Alpha flow"].right, "never");
  assert.equal(rows.Standard.sub, "Built-in · 1 recipe");
  assert.equal(rows["Target time"].sub, "Built-in");
  assert.equal(rows.Lever.sub, "Needs a pressure sensor");
  assert.equal(rows.Lever.disabled, true);
  assert.ok(Object.values(rows).every((x) => x.mini));
  // Standard: a line at 100 %; Target time: dashed.
  const line = (name) => inFeature(page, P, (r, name) => {
    const row = [...r.querySelectorAll("button.prow")].find((b) => b.querySelector(".pname").textContent === name);
    return [...row.querySelectorAll("path")].map((p) => [p.getAttribute("d"), p.getAttribute("stroke-dasharray")]);
  }, name);
  assert.deepEqual(await line("Standard"), [["M1,4L99,4", null]]);
  assert.deepEqual(await line("Target time"), [["M1,4L99,4", "4 3"]]);
  // No text and no hatching in the mini graphs.
  assert.equal(await inFeature(page, P, (r) => r.querySelectorAll(".mini text, .mini pattern").length), 0);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("filters and search", async () => {
  const { ctx, page, errors } = await open();
  assert.deepEqual(await chips(page, P), ["All", "Flow", "Pressure", "Power", "Pour-over", "Own", "Built-in"]);
  await chip(page, P, "Pressure");
  assert.deepEqual(await names(page, P), ["Gentle six", "Lever"]);
  assert.equal(await inFeature(page, P, (r) => r.querySelectorAll(".rcard").length), 0, "no recents with a filter");
  await chip(page, P, "All");
  await chip(page, P, "Built-in");
  assert.deepEqual(await names(page, P), ["Standard", "Target time", "Two Pours"]);
  await chip(page, P, "Own");
  assert.deepEqual(await names(page, P), ["Alpha flow", "Zeta flow", "Gentle six", "Lever"], "only one of the two is on");
  await chip(page, P, "Own");
  assert.equal((await names(page, P)).length, 7, "off again");
  // Phase names, no case or accents, several words with AND.
  await search(page, P, "HOLD gentle");
  assert.deepEqual(await names(page, P), ["Gentle six"]);
  assert.equal(await inFeature(page, P, (r) => r.querySelectorAll(".rcard").length), 0);
  await search(page, P, "preinfusion zeta");
  assert.deepEqual(await names(page, P), ["Zeta flow"]);
  await search(page, P, "nothing");
  assert.deepEqual(await list(page, P, ".pempty"), ["No profile matches. Change the search or the filters."]);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("a filter without a choice is not drawn; without a pressure sensor no empty group", async () => {
  const data = choices();
  data.profiles = data.profiles.filter((p) => p.group === "flow");
  const only = await open({ data });
  assert.deepEqual(await chips(only.page, P), []);
  assert.deepEqual((await groups(only.page, P)).map((g) => g[0]), ["Flow"]);
  await only.ctx.close();
  const noSensor = choices({ max_pressure: null });
  noSensor.profiles = noSensor.profiles.filter((p) => p.group !== "pressure");
  const { ctx, page } = await open({ data: noSensor });
  assert.deepEqual(await chips(page, P), ["All", "Flow", "Power", "Pour-over", "Own", "Built-in"]);
  assert.deepEqual((await groups(page, P)).map((g) => g[0]), ["Flow", "Pump power", "Pour-over"]);
  await ctx.close();
});

await scenario("choosing sets the select and closes; the chosen one only closes; pour-over too", async () => {
  const { ctx, page, errors } = await open();
  await rowOf(page, P, "Zeta flow");
  await page.waitForTimeout(50);
  assert.equal(await isOpen(page, P), false);
  assert.deepEqual(await calls(page), []);
  assert.equal(await inFeature(page, P, (r) => r.activeElement.className), "rbtn profile", "focus back on the button");
  await openPicker(page, P);
  await rowOf(page, P, "Lever");
  assert.equal(await isOpen(page, P), true, "unusable: no choice");
  await rowOf(page, P, "Two Pours");
  await page.waitForTimeout(50);
  assert.deepEqual(await calls(page), [["select", "select_option", { entity_id: PROFILE, option: "Two Pours" }]]);
  assert.equal(await isOpen(page, P), false);
  // Recent card chooses as well, from a pour-over profile back to espresso.
  await page.evaluate((id) => window.__m.update({ [id]: { state: "Two Pours", attributes: { method: "pourover" } } }), PROFILE);
  await openPicker(page, P);
  await click(page, P, ".rcard[data-id=u3]");
  await page.waitForTimeout(50);
  assert.deepEqual((await calls(page))[1], ["select", "select_option", { entity_id: PROFILE, option: "Gentle six" }]);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("closing and reset", async () => {
  const { ctx, page } = await open();
  await search(page, P, "zeta");
  await chip(page, P, "Flow");
  await click(page, P, "button.pclose");
  assert.equal(await isOpen(page, P), false);
  await openPicker(page, P);
  assert.equal(await inFeature(page, P, (r) => r.querySelector("input").value), "");
  assert.equal((await names(page, P)).length, 7);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(50);
  assert.equal(await isOpen(page, P), false);
  assert.equal(await inFeature(page, P, (r) => r.activeElement.className), "rbtn profile");
  await ctx.close();
});

await scenario("loading and load errors", async () => {
  const { ctx, page } = await setup(browser);
  await page.evaluate(() => { window.__m.holds.choices = true; });
  await openPicker(page, P);
  assert.equal(await inFeature(page, P, (r) => r.querySelector(".ploading").getAttribute("aria-label")), "Loading profiles");
  await page.evaluate(() => window.__m.release());
  await page.waitForTimeout(50);
  assert.equal((await names(page, P)).length, 7);
  await click(page, P, "button.pclose");
  await page.evaluate(() => { window.__m.holds.choices = false; window.__m.fail.choices = "lost"; });
  await openPicker(page, P);
  assert.deepEqual(await list(page, P, ".pempty"), ["Could not load the profiles"]);
  await openPicker(page, B);
  assert.deepEqual(await list(page, B, ".pempty"), ["Could not load the beans"]);
  await ctx.close();
});

// ------------------------------------------------ bean dialog

await scenario("bean groups by usage, alphabetical in each, rows, filters, search", async () => {
  const { ctx, page, errors } = await open({}, B);
  assert.deepEqual(await groups(page, B), [
    ["New", ["Alpine Blend", "Zulu Roast"]],
    ["Recently used", ["Harbour", "Sample Bean"]],
    ["Not used for a while", ["Old Town"]],
  ]);
  const rows = await inFeature(page, B, (r) => Object.fromEntries([...r.querySelectorAll("button.prow")].map((b) => [b.querySelector(".pname").textContent, [b.querySelector(".pvals").firstChild.textContent, b.querySelector(".pright").innerText.replace(/\s+/g, " ").trim(), b.getAttribute("aria-current"), !!b.querySelector(".pbadge svg")]])));
  assert.deepEqual(rows["Sample Bean"], ["2 recipes", "2 days ago brewed 4×", "true", true]);
  assert.deepEqual(rows.Harbour, ["1 recipe", rows.Harbour[1], null, true]);
  assert.deepEqual(rows["Zulu Roast"], ["No recipe", "never", null, true]);
  assert.deepEqual(await chips(page, B), ["All", "Espresso", "Pour-over"]);
  await chip(page, B, "Espresso");
  assert.deepEqual(await names(page, B), ["Sample Bean"]);
  await chip(page, B, "Pour-over");
  assert.deepEqual(await names(page, B), ["Harbour", "Sample Bean"]);
  await chip(page, B, "All");
  await search(page, B, "OLD");
  assert.deepEqual(await names(page, B), ["Old Town"]);
  assert.equal(await inFeature(page, B, (r) => r.querySelectorAll(".rcard").length), 0, "no cards");
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("a method filter needs both methods; no beans yet", async () => {
  const data = choices();
  data.beans = data.beans.filter((b) => b.id !== "b2").map((b) => ({ ...b, recipes: b.recipes.filter((r) => r.method === "espresso") }));
  const one = await open({ data }, B);
  assert.deepEqual(await chips(one.page, B), []);
  await one.ctx.close();
  const { ctx, page } = await open({ data: choices({ beans: [] }), bean: "none" }, B);
  assert.deepEqual(await list(page, B, ".pempty"), ["No beans yet."]);
  assert.equal(await inFeature(page, B, (r) => !!r.querySelector("[data-action=bean-add]")), true);
  await ctx.close();
});

await scenario("choosing a bean", async () => {
  const { ctx, page } = await open({}, B);
  await rowOf(page, B, "Harbour");
  await page.waitForTimeout(50);
  assert.deepEqual(await calls(page), [["select", "select_option", { entity_id: BEAN, option: "Harbour" }]]);
  assert.equal(await isOpen(page, B), false);
  assert.equal(await inFeature(page, B, (r) => r.activeElement.className), "rbtn");
  await ctx.close();
});

await scenario("add a bean: not chosen, dialog stays, under New", async () => {
  const { ctx, page, errors } = await open({}, B);
  await click(page, B, "[data-action=bean-add]");
  assert.equal(await inFeature(page, B, (r) => r.activeElement.dataset.role), "name");
  assert.equal(await inFeature(page, B, (r) => r.querySelector("[data-action=bean-ok]").disabled), true);
  await type(page, B, "input[data-role=name]", "harbour");
  assert.deepEqual(await list(page, B, ".pform .error"), ["This bean exists already."]);
  assert.equal(await inFeature(page, B, (r) => r.querySelector("[data-action=bean-ok]").disabled), true);
  await type(page, B, "input[data-role=name]", "None");
  assert.deepEqual(await list(page, B, ".pform .error"), ["This name is reserved."]);
  assert.equal(await inFeature(page, B, (r) => r.querySelector("input[data-role=name]").maxLength), 60);
  await type(page, B, "input[data-role=name]", "  Fresh Crop ");
  assert.equal(await inFeature(page, B, (r) => r.querySelector("[data-action=bean-ok]").disabled), false);
  await page.evaluate(() => { window.__m.data.beans.push({ id: "b9", name: "Fresh Crop", uses: 0, last_used: null, recipes: [] }); });
  await page.keyboard.press("Enter");
  await page.waitForTimeout(100);
  assert.deepEqual(await calls(page), [["coffee_assistant", "add_bean", { config_entry_id: "e1", name: "Fresh Crop", activate: false }]]);
  assert.equal(await isOpen(page, B), true);
  assert.equal(await inFeature(page, B, (r) => !!r.querySelector(".pform")), false);
  assert.deepEqual((await groups(page, B))[0], ["New", ["Alpine Blend", "Fresh Crop", "Zulu Roast"]]);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("a search without a hit offers to add the text", async () => {
  const { ctx, page } = await open({}, B);
  await search(page, B, "Fresh Crop");
  assert.deepEqual(await list(page, B, ".paddq"), ["Add “Fresh Crop”"]);
  await click(page, B, "[data-action=bean-add-query]");
  await page.waitForTimeout(100);
  assert.deepEqual(await calls(page), [["coffee_assistant", "add_bean", { config_entry_id: "e1", name: "Fresh Crop", activate: false }]]);
  assert.equal(await isOpen(page, B), true);
  await search(page, B, "none");
  assert.equal(await inFeature(page, B, (r) => !!r.querySelector("[data-action=bean-add-query]")), false, "a reserved name");
  await ctx.close();
});

await scenario("rename: in place, prefilled, hint, call", async () => {
  const { ctx, page, errors } = await open({}, B);
  await menuAction(page, "Sample Bean", "bean-rename");
  assert.equal(await inFeature(page, B, (r) => r.querySelector("input[data-role=name]").value), "Sample Bean");
  assert.equal(await inFeature(page, B, (r) => r.querySelector("[data-role=note]").hidden), true);
  assert.equal(await inFeature(page, B, (r) => [...r.querySelectorAll(".pname")].some((e) => e.textContent === "Sample Bean")), false, "the form stands in place of the row");
  await type(page, B, "input[data-role=name]", "Sample Decaf");
  assert.deepEqual(await list(page, B, "[data-role=note]"), ["The recipe is then named “Sample Decaf Morning”."]);
  // Only the spelling of its own name is fine.
  await type(page, B, "input[data-role=name]", "sample bean");
  assert.equal(await inFeature(page, B, (r) => r.querySelector("[data-action=bean-ok]").disabled), false);
  await type(page, B, "input[data-role=name]", "Harbour");
  assert.deepEqual(await list(page, B, ".pform .error"), ["This bean exists already."]);
  await type(page, B, "input[data-role=name]", "Sample Decaf");
  await page.evaluate(() => { window.__m.answers.rename_bean = { skipped_recipes: [{ recipe_id: "r9", name: "Sample Bean Late", reason: "recipe_name_taken" }] }; window.__m.toasts = []; document.addEventListener("hass-notification", (e) => window.__m.toasts.push(e.detail.message)); });
  await click(page, B, "[data-action=bean-ok]");
  await page.waitForTimeout(100);
  assert.deepEqual(await page.evaluate(() => window.__m.calls[0]), ["coffee_assistant", "rename_bean", { config_entry_id: "e1", bean: "b1", name: "Sample Decaf" }, false, true]);
  assert.deepEqual(await page.evaluate(() => window.__m.toasts), ["Kept their name, the new one is taken or too long: Sample Bean Late"]);
  assert.equal(await isOpen(page, B), true);
  assert.equal(await inFeature(page, B, (r) => !!r.querySelector(".pform")), false);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("delete: all recipes named, button text, field sent", async () => {
  const { ctx, page } = await open({}, B);
  await menuAction(page, "Sample Bean", "bean-delete");
  const form = flat(await inFeature(page, B, (r) => r.querySelector(".pform").innerText));
  assert.ok(form.includes("Sample Bean Morning") && form.includes("Sunday") && form.includes("Stored brews are kept."), form);
  assert.deepEqual(await list(page, B, ".pform .filled-btn"), ["Delete bean and 2 recipes"]);
  await click(page, B, "[data-action=bean-ok]");
  await page.waitForTimeout(100);
  assert.deepEqual(await calls(page), [["coffee_assistant", "delete_bean", { config_entry_id: "e1", bean_id: "b1", delete_recipes: true }]]);
  await menuAction(page, "Zulu Roast", "bean-delete");
  assert.deepEqual(await list(page, B, ".pform .filled-btn"), ["Delete bean"]);
  await click(page, B, "[data-action=bean-cancel]");
  assert.equal(await inFeature(page, B, (r) => !!r.querySelector(".pform")), false);
  await menuAction(page, "Zulu Roast", "bean-delete");
  await click(page, B, "[data-action=bean-ok]");
  await page.waitForTimeout(100);
  assert.deepEqual((await calls(page))[1], ["coffee_assistant", "delete_bean", { config_entry_id: "e1", bean_id: "b3" }]);
  await menuAction(page, "Harbour", "bean-delete");
  assert.deepEqual(await list(page, B, ".pform .filled-btn"), ["Delete bean and 1 recipe"]);
  await ctx.close();
});

await scenario("a service error stays at the field with the entry", async () => {
  const { ctx, page } = await open({}, B);
  await menuAction(page, "Harbour", "bean-rename");
  await type(page, B, "input[data-role=name]", "Harbour Two");
  await page.evaluate(() => { window.__m.fail.rename_bean = "Name refused"; });
  await page.keyboard.press("Enter");
  await page.waitForTimeout(100);
  assert.deepEqual(await list(page, B, ".pform .error"), ["Name refused"]);
  assert.equal(await inFeature(page, B, (r) => r.querySelector("input[data-role=name]").value), "Harbour Two");
  assert.equal(await inFeature(page, B, (r) => r.activeElement.dataset.role), "name");
  await ctx.close();
});

await scenario("Escape closes menu or entry first, then the dialog; focus returns", async () => {
  const { ctx, page } = await open({}, B);
  await rowOf(page, B, "Harbour", ".pmore");
  assert.equal(await inFeature(page, B, (r) => r.activeElement.textContent), "Rename");
  await page.keyboard.press("Escape");
  assert.equal(await inFeature(page, B, (r) => !!r.querySelector(".pmenu")), false);
  assert.equal(await isOpen(page, B), true);
  assert.equal(await inFeature(page, B, (r) => r.activeElement.getAttribute("aria-label")), "Actions for Harbour");
  await menuAction(page, "Harbour", "bean-rename");
  await page.keyboard.press("Escape");
  assert.equal(await isOpen(page, B), true);
  assert.equal(await inFeature(page, B, (r) => !!r.querySelector(".pform")), false);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(50);
  assert.equal(await isOpen(page, B), false);
  assert.equal(await inFeature(page, B, (r) => r.activeElement.className), "rbtn");
  await ctx.close();
});

await scenario("a typed entry survives every change outside", async () => {
  const { ctx, page, errors } = await open({}, B);
  await search(page, B, "a");
  await click(page, B, "[data-action=bean-add]");
  await type(page, B, "input[data-role=name]", "Half typ");
  await inFeature(page, B, (r) => r.querySelector("input[data-role=name]").setSelectionRange(2, 2));
  const kept = async (what) => {
    await page.waitForTimeout(80);
    assert.equal(await isOpen(page, B), true, what);
    assert.deepEqual(await inFeature(page, B, (r) => {
      const n = r.querySelector("input[data-role=name]");
      return [n.value, n.selectionStart, r.activeElement === n, r.querySelector("input[data-role=search]").value];
    }), ["Half typ", 2, true, "a"], what);
  };
  await page.evaluate((id) => window.__m.update({ [id]: { state: "Harbour" } }), BEAN);
  await kept("another bean chosen elsewhere");
  await page.evaluate((id) => window.__m.update({ [id]: { state: "Gentle six" } }), PROFILE);
  await kept("another profile");
  await page.evaluate((id) => window.__m.update({ [id]: { state: "x", attributes: { recipe_id: "r1", modified: true, modified_fields: ["bean"] } } }), RECIPE);
  await kept("another recipe");
  await page.evaluate((id) => window.__m.update({ [id]: { state: "on", attributes: {} } }), SWITCH);
  await kept("a brew starts");
  // A bean added elsewhere: the list is fetched again.
  await page.evaluate((id) => {
    window.__m.data.beans.push({ id: "b9", name: "Arriving", uses: 0, last_used: null, recipes: [] });
    window.__m.update({ [id]: { attributes: { options: window.__m.data.beans.map((b) => b.name) } } });
  }, BEAN);
  await kept("options changed");
  assert.ok((await names(page, B)).includes("Arriving"), "refetched");
  await page.evaluate((id) => window.__m.update({ [id]: { state: "unavailable", attributes: { options: undefined } } }), BEAN);
  await kept("connection lost");
  assert.equal(await inFeature(page, B, (r) => r.querySelector("button.prow").disabled), true);
  assert.deepEqual(errors, []);
  await ctx.close();

  // The bean being renamed disappears: the entry stays, saving is off.
  const gone = await open({}, B);
  await menuAction(gone.page, "Harbour", "bean-rename");
  await type(gone.page, B, "input[data-role=name]", "Harbour Two");
  await gone.page.evaluate((id) => {
    window.__m.data.beans = window.__m.data.beans.filter((b) => b.id !== "b2");
    window.__m.update({ [id]: { attributes: { options: window.__m.data.beans.map((b) => b.name) } } });
  }, BEAN);
  await gone.page.waitForTimeout(100);
  assert.equal(await inFeature(gone.page, B, (r) => r.querySelector("input[data-role=name]").value), "Harbour Two");
  assert.deepEqual(await list(gone.page, B, ".pform .error"), ["This bean no longer exists."]);
  assert.equal(await inFeature(gone.page, B, (r) => r.querySelector("[data-action=bean-ok]").disabled), true);
  await gone.ctx.close();
});

await scenario("a late answer leaves a newer entry alone", async () => {
  for (const failing of [false, true]) {
    const { ctx, page } = await open({}, B);
    await click(page, B, "[data-action=bean-add]");
    await type(page, B, "input[data-role=name]", "Slow One");
    await page.evaluate((failing) => {
      const m = window.__m;
      const call = m.hass.callService;
      m.hass.callService = (...a) => new Promise((res, rej) => { m.release = () => (failing ? rej({ message: "late failure" }) : res(call(...a))); });
    }, failing);
    await click(page, B, "[data-action=bean-ok]");
    await click(page, B, "button.pclose");
    await openPicker(page, B);
    await click(page, B, "[data-action=bean-add]");
    await type(page, B, "input[data-role=name]", "Typed again");
    await page.evaluate(() => window.__m.release());
    await page.waitForTimeout(100);
    assert.equal(await inFeature(page, B, (r) => r.querySelector("input[data-role=name]").value), "Typed again");
    assert.deepEqual(await list(page, B, ".pform .error"), [""]);
    assert.equal(await inFeature(page, B, (r) => r.querySelector("[data-action=bean-ok]").disabled), false);
    await ctx.close();
  }
});

await scenario("add and delete errors stay in the form", async () => {
  const { ctx, page } = await open({}, B);
  await click(page, B, "[data-action=bean-add]");
  await type(page, B, "input[data-role=name]", "Refused");
  await page.evaluate(() => { window.__m.fail.add_bean = "Add refused"; window.__m.fail.delete_bean = "Delete refused"; });
  await click(page, B, "[data-action=bean-ok]");
  await page.waitForTimeout(50);
  assert.deepEqual(await list(page, B, ".pform .error"), ["Add refused"]);
  assert.equal(await inFeature(page, B, (r) => r.querySelector("input[data-role=name]").value), "Refused");
  await click(page, B, "[data-action=bean-cancel]");
  await menuAction(page, "Harbour", "bean-delete");
  await click(page, B, "[data-action=bean-ok]");
  await page.waitForTimeout(50);
  assert.deepEqual(await list(page, B, ".pform .error"), ["Delete refused"]);
  await ctx.close();
});

await scenario("without any counted brew no empty 'Recently used'", async () => {
  // Scale only: an espresso brew keeps no pump profile, so nothing is counted.
  const data = choices();
  data.profiles = data.profiles.map((p) => ({ ...p, uses: 0, last_used: null }));
  const { ctx, page, errors } = await open({ data });
  assert.equal(await inFeature(page, P, (r) => r.querySelectorAll(".plabel, .recent, .rcard").length), 0);
  assert.equal((await names(page, P)).length, 7);
  assert.equal(await inFeature(page, P, (r) => r.querySelector(".pbody").firstElementChild.querySelector(".ghead").textContent), "Flow");
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("closing while a service call runs", async () => {
  const { ctx, page, errors } = await open({}, B);
  await click(page, B, "[data-action=bean-add]");
  await type(page, B, "input[data-role=name]", "Slow One");
  await page.evaluate(() => { window.__m.holds.add_bean = true; });
  await click(page, B, "[data-action=bean-ok]");
  assert.equal(await inFeature(page, B, (r) => r.querySelector("[data-action=bean-ok]").disabled), true, "no second call");
  await page.keyboard.press("Enter");
  await click(page, B, "button.pclose");
  await page.evaluate(() => window.__m.release());
  await page.waitForTimeout(100);
  assert.equal(await isOpen(page, B), false);
  assert.equal((await calls(page)).length, 1);
  // The next opening is fresh and works.
  await openPicker(page, B);
  assert.equal(await inFeature(page, B, (r) => !!r.querySelector(".pform")), false);
  await click(page, B, "[data-action=bean-add]");
  await type(page, B, "input[data-role=name]", "Next");
  assert.equal(await inFeature(page, B, (r) => r.querySelector("[data-action=bean-ok]").disabled), false);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------ layouts, touch, colours

const layout = (page, feature) => inFeature(page, feature, (r) => {
  const d = r.querySelector("dialog.picker").getBoundingClientRect();
  const rows = [...r.querySelectorAll(".chip-row")].map((e) => [...e.querySelectorAll(".chip")].map((c) => Math.round(c.getBoundingClientRect().top)));
  const h = (sel) => [...r.querySelectorAll(sel)].map((e) => Math.round(e.getBoundingClientRect().height));
  const shown = (sel) => [...r.querySelectorAll(sel)].some((e) => getComputedStyle(e).display !== "none");
  const sep = r.querySelector(".chip-sep");
  const dlg = r.querySelector("dialog.picker");
  return {
    width: Math.round(d.width), height: Math.round(d.height), rows, overflowX: dlg.scrollWidth > dlg.clientWidth,
    sep: !!sep && getComputedStyle(sep).display !== "none", pright: shown(".pright"), inline: shown(".inl"),
    chip: h("button.chip"), face: h("button.chip span"), row: h("button.prow"), close: h("button.pclose"),
    more: h("button.pmore"), add: h("button.padd"), search: h("label.search"), focus: (r.activeElement && r.activeElement.dataset.role) || null,
  };
});

for (const language of ["en", "de"]) {
  for (const [vw, vh, width] of [[1180, 820, 620], [390, 844, 390], [600, 800, 600], [601, 800, 569]]) {
    await scenario(`layout ${vw} ${language}`, async () => {
      const { ctx, page, errors } = await open({ language, viewport: [vw, vh], width: 308 });
      const got = await layout(page, P);
      assert.equal(got.width, width);
      assert.equal(got.overflowX, false);
      const tops = got.rows.map((r) => new Set(r));
      assert.ok(tops.every((t) => t.size === 1), `each filter in one line: ${JSON.stringify(got.rows)}`);
      const phone = vw <= 600;
      if (phone) {
        assert.equal(got.height, vh);
        assert.notEqual(got.rows[0][0], got.rows[1][0], "two lines");
      } else if (vw === 1180) assert.equal(got.rows[0][0], got.rows[1][0], "one line");
      if (phone) assert.equal(got.sep, false);
      else if (vw === 1180) assert.equal(got.sep, true);
      assert.equal(got.pright, !phone);
      assert.equal(got.inline, phone);
      assert.ok(got.chip.every((h) => h >= 44) && got.face.every((h) => h === 36), "chips");
      assert.ok(got.row.every((h) => h >= 44) && got.close[0] >= 44 && got.search[0] >= 44);
      assert.deepEqual(errors, []);
      await click(page, P, "button.pclose");
      await openPicker(page, B);
      const bean = await layout(page, B);
      assert.equal(bean.width, width);
      assert.equal(bean.overflowX, false);
      assert.ok(bean.more.every((h) => h >= 44) && bean.add[0] >= 44 && bean.row.every((h) => h >= 44));
      await ctx.close();
    });
  }
}

await scenario("the search field gets the focus only with a fine pointer", async () => {
  const desk = await open({});
  assert.equal((await layout(desk.page, P)).focus, "search");
  await desk.ctx.close();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const page = await ctx.newPage();
  const { pageHtml, CARD_PATH } = await import("./pw_helper.mjs");
  await page.setContent(pageHtml(342));
  await page.evaluate(() => customElements.define("ha-card", class extends HTMLElement {}));
  await page.addScriptTag({ path: CARD_PATH, type: "module" });
  const { mount } = await import("./card_choices_harness.mjs");
  await mount(page);
  await openPicker(page, P);
  assert.equal((await layout(page, P)).focus, null);
  await ctx.close();
});

await scenario("colours come from theme tokens", async () => {
  const { ctx, page } = await setup(browser);
  await page.addStyleTag({ content: "html{--primary-color:rgb(1,2,3);--color-42:rgb(4,5,6);--color-36:rgb(7,8,9)}" });
  await openPicker(page, P);
  const got = await inFeature(page, P, (r) => {
    const strokes = [...r.querySelectorAll(".prow .mini path")].map((p) => getComputedStyle(p).stroke);
    return { strokes: [...new Set(strokes)], current: getComputedStyle(r.querySelector("button.rcard.current")).borderTopColor, check: getComputedStyle(r.querySelector(".pcheck")).color };
  });
  assert.ok(got.strokes.includes("rgb(1, 2, 3)") && got.strokes.includes("rgb(4, 5, 6)") && got.strokes.includes("rgb(7, 8, 9)"), String(got.strokes));
  assert.equal(got.current, "rgb(1, 2, 3)");
  assert.equal(got.check, "rgb(1, 2, 3)");
  await ctx.close();
});

console.log(`card choice dialogs: ${scenarios} scenarios OK`);
await browser.close();
