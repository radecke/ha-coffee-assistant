// Browser test (headless Chromium and WebKit) of the recipe button and its ⋮
// button: the recipe button is as wide as the bean and brew profile buttons,
// ⋮ lies in its top right corner as a second target beside it, no text runs
// under it, and none of the three buttons has a chevron. All by measured
// boxes.
// Run: node tests/card_recipe_menu_test.mjs (also run by test_card.py;
// skips without Playwright / Chromium).
import assert from "node:assert/strict";
import { loadPlaywright } from "./pw_helper.mjs";
import { PROFILE, RECIPE, day, inFeature, openPicker, setup } from "./card_choices_harness.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card recipe menu: SKIP (Playwright not available)");
  process.exit(0);
}
const browsers = {};
for (const name of ["chromium", "webkit"]) {
  if (!pw[name]) continue;
  try {
    browsers[name] = await pw[name].launch({ headless: true });
  } catch (err) {
    console.log(`card recipe menu: no ${name}: ${String(err).split("\n")[0]}`);
  }
}
if (!browsers.chromium) {
  console.log("card recipe menu: SKIP (no Chromium)");
  process.exit(0);
}
let scenarios = 0;
// ONLY=<part of a name> runs those scenarios.
const scenario = async (name, fn) => {
  if (process.env.ONLY && !name.includes(process.env.ONLY)) return;
  for (const [b, browser] of Object.entries(browsers)) {
    try {
      await fn(browser, b);
    } catch (err) {
      console.error(`scenario "${name}" failed in ${b}`);
      throw err;
    }
  }
  scenarios++;
};

const R = "recipe-select";
const B = "bean-select";
const P = "profile-select";
const FEATURES = [R, B, P];
const LONG = "Sample Bean Very slow long preinfusion turbo bloom experiment with a long name";
const rec = (id, name, method) => ({
  id, name, bean: "b1", bean_name: "Sample Bean", method, dose: 17, grind: 9, uses: 1, last_used: day(1), params: {},
});
const RECIPES = [rec("r1", "Sample Bean Morning", "espresso"), rec("r2", "Sample Bean One and Done", "pourover"), rec("r3", LONG, "espresso")];
const LIST = { entry_id: "e1", recipes: RECIPES, active: null, pourover_profiles: [], current: {}, pourover_limits: {} };

// The options of one case: which recipe the select shows.
const chosen = (id, modified = false) => {
  const r = RECIPES.find((x) => x.id === id);
  return {
    recipes: LIST,
    recipeState: { state: r ? r.name : "none", attributes: { options: ["none", ...RECIPES.map((x) => x.name)], recipe_id: r ? r.id : null, modified, modified_fields: modified ? ["grind"] : [] } },
  };
};
const CASES = [
  ["espresso", chosen("r1")],
  ["espresso modified", chosen("r1", true)],
  ["pour-over", chosen("r2")],
  ["pour-over modified", chosen("r2", true)],
  ["long name", chosen("r3")],
  ["long name modified", chosen("r3", true)],
  ["no recipe", chosen(null)],
  ["list loading", { ...chosen("r3", true), holdRecipes: true }],
  ["unavailable", { recipeState: { state: "unavailable", attributes: {} } }],
];
// Feature width in a phone and in an iPad (landscape) viewport.
const WIDTHS = [
  { width: 338, viewport: [390, 844] },
  { width: 358, viewport: [390, 844] },
  { width: 338, viewport: [1180, 820] },
  { width: 560, viewport: [1180, 820] },
];

const boxes = (page) => page.evaluate(({ R, B, P }) => {
  const f = window.__m.features;
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
  };
  const root = f[R].shadowRoot;
  const btn = root.querySelector("button.rbtn");
  const more = root.querySelector("button.more");
  // Every line box of every text of the button, and the badge.
  const texts = [];
  const walker = document.createTreeWalker(btn.querySelector(".rmid"), NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const range = document.createRange();
    range.selectNodeContents(n);
    for (const r of range.getClientRects()) if (r.width > 0) texts.push({ left: r.left, right: r.right, top: r.top, bottom: r.bottom, text: n.data });
  }
  const badge = btn.querySelector(".badge");
  if (badge) texts.push({ ...box(badge), text: "(badge)" });
  return {
    buttons: [R, B, P].map((t) => box(f[t].shadowRoot.querySelector("button.rbtn"))),
    chevrons: [R, B, P].map((t) => f[t].shadowRoot.querySelectorAll(".rchev").length),
    more: box(more), host: box(f[R]), texts,
    nested: !!btn.querySelector("button"),
    after: !!(btn.compareDocumentPosition(more) & Node.DOCUMENT_POSITION_FOLLOWING),
    disabled: [btn.disabled, more.disabled],
  };
}, { R, B, P });

const near = (a, b, msg) => assert.ok(Math.abs(a - b) <= 0.6, `${msg}: ${a} != ${b}`);
const inCorner = (m, where) => {
  const b = m.buttons[0];
  near(m.more.width, 44, `${where} ⋮ width`);
  near(m.more.height, 44, `${where} ⋮ height`);
  near(m.more.top - b.top, 6, `${where} ⋮ from the top`);
  near(b.right - m.more.right, 6, `${where} ⋮ from the right`);
};

await scenario("same width, ⋮ in the corner, text clear of it, no chevron", async (browser) => {
  const heights = new Set();
  for (const { width, viewport } of WIDTHS) {
    for (const language of ["en", "de"]) {
      for (const [name, opts] of CASES) {
        const { ctx, page, errors } = await setup(browser, { width, viewport, language, features: FEATURES, ...opts });
        const m = await boxes(page);
        const where = `${language} ${name} ${width}/${viewport[0]}`;
        const [recipe, ...others] = m.buttons;
        for (const o of others) {
          near(recipe.left, o.left, `${where} left edge`);
          near(recipe.width, o.width, `${where} width`);
        }
        near(recipe.width, width, `${where} full feature row`);
        inCorner(m, where);
        assert.ok(m.texts.length >= 2, where);
        for (const t of m.texts) assert.ok(t.right <= m.more.left + 0.5, `${where}: "${t.text}" ends at ${t.right}, ⋮ starts at ${m.more.left}`);
        assert.deepEqual(m.chevrons, [0, 0, 0], `${where} chevrons`);
        assert.equal(m.nested, false, where);
        assert.equal(m.after, true, `${where}: ⋮ follows the recipe button`);
        if (name === "unavailable") assert.deepEqual(m.disabled, [true, true], where);
        heights.add(Math.round(recipe.height));
        assert.deepEqual(errors, []);
        await ctx.close();
      }
    }
  }
  assert.ok(Math.min(...heights) <= 60 && Math.max(...heights) >= 90, `buttons of the minimum height and higher ones: ${[...heights]}`);
});

await scenario("a feature row higher than the button: ⋮ stays with the button", async (browser) => {
  for (const [name, opts] of [CASES[0], CASES[5]]) {
    const { ctx, page, errors } = await setup(browser, { features: FEATURES, ...opts });
    await page.evaluate((R) => { window.__m.features[R].style.height = "220px"; }, R);
    const m = await boxes(page);
    assert.ok(m.buttons[0].top - m.host.top > 20, `${name}: the button is centred in the row`);
    inCorner(m, name);
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});

await scenario("right-to-left page: ⋮ stays in the right corner, clear of the text", async (browser) => {
  for (const { width, viewport } of [WIDTHS[0], WIDTHS[3]]) {
    for (const [name, opts] of [CASES[0], CASES[3], CASES[5]]) {
      const { ctx, page, errors } = await setup(browser, { width, viewport, features: FEATURES, ...opts });
      await page.evaluate(() => { document.documentElement.dir = "rtl"; });
      const m = await boxes(page);
      const where = `rtl ${name} ${width}`;
      inCorner(m, where);
      for (const t of m.texts) assert.ok(t.right <= m.more.left + 0.5, `${where}: "${t.text}" ends at ${t.right}, ⋮ starts at ${m.more.left}`);
      const icon = await inFeature(page, R, (root) => root.querySelector(".rbadge").getBoundingClientRect().right);
      assert.ok(icon <= m.more.left + 0.5, `${where}: the method icon ends at ${icon}`);
      assert.deepEqual(errors, []);
      await ctx.close();
    }
  }
});

// What is open in the recipe feature.
const open = (page) => inFeature(page, "recipe-select", (root) => {
  const menu = root.querySelector(".menu");
  return { menu: !!menu && menu.matches(":popover-open, [open]"), picker: !!root.querySelector("dialog.picker") };
});
const closeAll = async (page) => {
  await page.keyboard.press("Escape");
  // (A click on ⋮ right after a light dismiss does not reopen the menu.)
  await page.waitForTimeout(350);
  assert.deepEqual(await open(page), { menu: false, picker: false });
};
const MENU = { menu: true, picker: false };
const PICKER = { menu: false, picker: true };

await scenario("two targets by click and by keyboard", async (browser, name) => {
  for (const { width, viewport } of [WIDTHS[0], WIDTHS[3]]) {
    const { ctx, page, errors } = await setup(browser, { width, viewport, features: FEATURES, ...chosen("r3", true) });
    const m = await boxes(page);
    const [btn] = m.buttons;
    const midY = m.more.top + 22;
    const click = async (x, y) => {
      await page.mouse.click(x, y);
      await page.waitForTimeout(100);
      return open(page);
    };
    for (const [x, y] of [[m.more.left + 22, midY], [m.more.left + 2, midY], [m.more.right - 2, m.more.bottom - 2], [m.more.left + 2, m.more.top + 2]]) {
      assert.deepEqual(await click(x, y), MENU, `⋮ at ${x},${y}`);
      // Under ⋮, aligned to its right edge.
      const menu = await inFeature(page, R, (root) => { const r = root.querySelector(".menu").getBoundingClientRect(); return [r.top, r.right]; });
      assert.ok(Math.abs(menu[0] - (m.more.bottom + 4)) <= 1 && Math.abs(menu[1] - m.more.right) <= 1, `menu at ${menu}`);
      await closeAll(page);
    }
    for (const [what, x, y] of [["beside", m.more.left - 4, midY], ["far left", btn.left + 8, midY], ["below", m.more.left + 22, m.more.bottom + 4], ["right of", m.more.right + 3, midY]]) {
      assert.deepEqual(await click(x, y), PICKER, what);
      await closeAll(page);
    }
    // Keyboard: the recipe button, then ⋮.
    // (WebKit on macOS tabs to buttons with Alt only.)
    const tab = name === "webkit" ? "Alt+Tab" : "Tab";
    const focused = () => inFeature(page, R, (root) => (root.activeElement ? root.activeElement.classList[0] : null));
    await page.evaluate(() => {
      const before = document.createElement("input");
      before.id = "before";
      document.getElementById("box").prepend(before);
      before.focus();
    });
    await page.keyboard.press(tab);
    assert.equal(await focused(), "rbtn");
    await page.keyboard.press(tab);
    assert.equal(await focused(), "more");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(100);
    assert.deepEqual(await open(page), MENU, "Enter on ⋮");
    await closeAll(page);
    await inFeature(page, R, (root) => root.querySelector("button.rbtn").focus());
    await page.keyboard.press("Enter");
    await page.waitForTimeout(100);
    assert.deepEqual(await open(page), PICKER, "Enter on the recipe button");
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});

await scenario("unavailable: neither target opens anything", async (browser) => {
  const { ctx, page, errors } = await setup(browser, { features: FEATURES, ...CASES[8][1] });
  const m = await boxes(page);
  for (const x of [m.more.left + 22, m.buttons[0].left + 8]) {
    await page.mouse.click(x, m.more.top + 22);
    await page.waitForTimeout(80);
    assert.deepEqual(await open(page), { menu: false, picker: false });
  }
  assert.deepEqual(errors, []);
  await ctx.close();
});

const DARK = { "--primary-color": "#4fc3f7", "--primary-text-color": "#e1e1e1", "--secondary-text-color": "#9b9b9b", "--card-background-color": "#1c1c1c", "--primary-background-color": "#111111", "--divider-color": "#333333" };

await scenario("⋮ looks like the ⋮ of the bean dialog, light and dark", async (browser) => {
  for (const theme of [{}, DARK]) {
    const { ctx, page, errors } = await setup(browser, { features: FEATURES, ...chosen("r1") });
    await page.evaluate((t) => { for (const [k, v] of Object.entries(t)) document.documentElement.style.setProperty(k, v); }, theme);
    // At rest, hovered and focused by keyboard.
    const look = async (type, sel) => {
      const read = () => inFeature(page, type, (root, sel) => {
        const el = root.querySelector(sel);
        const s = getComputedStyle(el);
        const svg = el.querySelector("svg");
        const i = getComputedStyle(svg);
        const out = {};
        for (const k of ["width", "height", "border-top-left-radius", "border-bottom-right-radius", "background-color", "border-top-style", "padding-left", "color", "cursor", "opacity", "display"]) out[k] = s.getPropertyValue(k);
        out.icon = [i.width, i.height, i.fill, svg.querySelector("path").getAttribute("d")];
        out.before = getComputedStyle(el, "::before").content;
        out.ring = el.matches(":focus-visible") ? [s.outlineStyle, s.outlineWidth, s.outlineColor, s.outlineOffset] : null;
        return out;
      }, sel);
      await page.mouse.move(1, 1);
      const rest = await read();
      const r = await inFeature(page, type, (root, sel) => { const b = root.querySelector(sel).getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; }, sel);
      await page.mouse.move(r[0], r[1]);
      const hover = await read();
      await page.mouse.move(1, 1);
      await page.keyboard.press("Shift");
      await inFeature(page, type, (root, sel) => root.querySelector(sel).focus(), sel);
      const focus = await read();
      await inFeature(page, type, (root) => root.activeElement.blur());
      return { rest, hover, focus };
    };
    const got = await look(R, "button.more");
    await openPicker(page, B);
    const want = await look(B, "button.pmore");
    assert.equal(want.focus.ring && want.focus.ring[0], "solid");
    assert.equal(got.rest["background-color"], "rgba(0, 0, 0, 0)");
    assert.notEqual(got.hover["background-color"], got.rest["background-color"]);
    assert.deepEqual(got, want);
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});

console.log(`card recipe menu: ${scenarios} scenarios OK (${Object.keys(browsers).join(", ")})`);
for (const b of Object.values(browsers)) await b.close();
