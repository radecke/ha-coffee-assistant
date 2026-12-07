// Browser test (headless Chromium by Playwright) of the dialog shadow and
// scrim (1.2.0a8): the recipe picker, the card dialogs (name dialog) and the
// menu dialog darken the page with black, never with a theme colour that
// turns light in a dark theme. Shadow = HA's --shadow-color, scrim =
// --mdc-dialog-scrim-color or black derived from --shadow-color; measured
// with getComputedStyle in a light and a dark theme (and with neither token
// set), the red, green and blue channels are 0.
// Run: node tests/card_dialog_shadow_test.mjs   (also run by test_card.py;
// skips without Playwright / Chromium).
import assert from "node:assert/strict";
import fs from "node:fs";
import { loadPlaywright, makePage, CARD_PATH } from "./pw_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card dialog shadow: SKIP (Playwright not available)");
  process.exit(0);
}
let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card dialog shadow: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}
let scenarios = 0;

// 1. Static: no text/background colour of the theme in a shadow or scrim.
{
  const src = fs.readFileSync(CARD_PATH, "utf8");
  const lines = src.split("\n").filter((l) => /^\s*\.(picker|dialog|menu|menu-dialog)(::backdrop)?\s*\{/.test(l) || /^\s*\.(picker|dialog|menu-dialog)::backdrop/.test(l));
  const decls = [];
  for (const l of lines) {
    for (const m of l.matchAll(/(box-shadow|background)\s*:\s*([^;]*(?:\([^)]*\)[^;]*)*);/g)) {
      if (m[1] === "box-shadow" || /::backdrop/.test(l)) decls.push([l.trim().split("{")[0].trim(), m[1], m[2]]);
    }
  }
  const named = (sel) => decls.filter((d) => d[0] === sel);
  for (const sel of [".picker", ".picker::backdrop", ".dialog::backdrop", ".menu-dialog::backdrop", ".menu"]) {
    assert.ok(named(sel).length >= 1, `declaration found for ${sel}`);
  }
  for (const [sel, prop, val] of decls) {
    assert.ok(!/--primary-text-color|--primary-background-color/.test(val), `${sel} ${prop} uses a text/background token: ${val}`);
  }
  for (const sel of [".picker::backdrop", ".dialog::backdrop", ".menu-dialog::backdrop"]) {
    assert.match(named(sel)[0][2], /^var\(--mdc-dialog-scrim-color, /, `${sel} scrim token`);
    assert.match(named(sel)[0][2], /--shadow-color/, `${sel} scrim falls back to the shadow colour`);
  }
  for (const sel of [".picker", ".menu-dialog"]) {
    assert.match(named(sel).find((d) => d[1] === "box-shadow")[2], /var\(--shadow-color/, `${sel} shadow token`);
  }
  assert.ok(src.includes("backdrop-filter: var(--ha-dialog-scrim-backdrop-filter"), "backdrop-filter stays");
  scenarios++;
}

const PROFILE = "select.kitchen_scale_pump_profile";
const RECIPE = "select.kitchen_scale_recipe";
const rec = (id, name, extra = {}) => ({ id, name, bean: null, bean_name: null, method: "espresso", grind: 8, dose: 17, uses: 0, last_used: null, params: {}, ...extra });
const LIST = { entry_id: "e1", grind_config: { step: 1 }, dose_config: { step: 0.5 }, recipes: [rec("a", "Americano"), rec("b", "Soup", { uses: 2 })] };

// Light and dark with HA's own defaults (a bare page has none), plus a theme
// card shadow in a warm colour that must NOT reach the modal menu dialog.
const THEMES = {
  light: "--primary-text-color:#212121;--primary-background-color:#fafafa;--card-background-color:#fff;--shadow-color:rgba(0,0,0,.16);--ha-card-box-shadow:0 1px 2px rgba(40,30,20,.09),0 4px 12px rgba(40,30,20,.1);",
  dark: "--primary-text-color:#e1e1e1;--primary-background-color:#111111;--card-background-color:#1c1c1c;--shadow-color:rgba(0,0,0,.48);--ha-card-box-shadow:0 1px 2px rgba(0,0,0,.32),0 4px 14px rgba(0,0,0,.26);",
  none: "--primary-text-color:#e1e1e1;--primary-background-color:#111111;--card-background-color:#1c1c1c;",
};

async function open(theme, what) {
  const { ctx, page, errors } = await makePage(browser, 560);
  await page.setViewportSize({ width: 1180, height: 820 });
  if (what === "menu-dialog") await page.evaluate(() => { delete HTMLElement.prototype.showPopover; });
  await page.evaluate((css) => { document.documentElement.style.cssText += css; }, THEMES[theme]);
  await page.evaluate(async ({ list, profile, recipe }) => {
    const hass = {
      language: "en", locale: { language: "en" },
      entities: {
        [profile]: { entity_id: profile, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "d1" },
        [recipe]: { entity_id: recipe, platform: "coffee_assistant", translation_key: "recipe", device_id: "d1" },
      },
      states: {
        [profile]: { entity_id: profile, state: "standard", attributes: { options: ["standard"] } },
        [recipe]: { entity_id: recipe, state: "Soup", attributes: { options: ["none", "Americano", "Soup"], recipe_id: "b", modified: false, modified_fields: [] } },
      },
      callService: async () => {}, callWS: async () => list,
    };
    const el = document.createElement("coffee-assistant-recipe-select");
    el.setConfig({ type: "custom:coffee-assistant-recipe-select" });
    el.hass = hass; el.context = { entity_id: profile };
    document.getElementById("box").appendChild(el);
    window.__el = el;
    await new Promise((r) => setTimeout(r, 100));
  }, { list: LIST, profile: PROFILE, recipe: RECIPE });
  const click = (sel) => page.evaluate((s) => window.__el.shadowRoot.querySelector(s).click(), sel);
  if (what === "picker") await click("button.rbtn");
  else {
    await click("button.more");
    await page.waitForTimeout(100);
    if (what === "name-dialog") { await click('.item[data-action="rename"]'); }
  }
  await page.waitForTimeout(250);
  return { ctx, page, errors };
}

// Colour string of getComputedStyle (rgb/rgba or color(srgb ...)) -> [r,g,b,a] in 0..255 / 0..1.
const parse = (s) => {
  let m = /^rgba?\(([^)]*)\)$/.exec(s);
  if (m) { const p = m[1].split(/[ ,\/]+/).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; }
  m = /^color\(srgb ([^)]*)\)$/.exec(s);
  if (m) { const p = m[1].split(/[ \/]+/).map(Number); return [p[0] * 255, p[1] * 255, p[2] * 255, p.length > 3 ? p[3] : 1]; }
  throw new Error(`unparsed colour ${s}`);
};
const measure = (page, sel) => page.evaluate((s) => {
  const e = window.__el.shadowRoot.querySelector(s);
  const bd = getComputedStyle(e, "::backdrop");
  const cs = getComputedStyle(e);
  return { modal: e.matches(":modal"), scrim: bd.backgroundColor, filter: bd.backdropFilter, shadow: cs.boxShadow };
}, sel);
const shadowColours = (v) => [...v.matchAll(/(rgba?\([^)]*\)|color\(srgb [^)]*\))/g)].map((m) => parse(m[1]));
const black = (c, what) => assert.ok(c[0] === 0 && c[1] === 0 && c[2] === 0, `${what} is not black: ${c}`);

const CASES = [["picker", "dialog.picker"], ["name-dialog", "dialog.dialog"], ["menu-dialog", "dialog.menu-dialog"]];
const alphas = {};
for (const theme of ["light", "dark", "none"]) {
  for (const [what, sel] of CASES) {
    const { ctx, page, errors } = await open(theme, what);
    const m = await measure(page, sel);
    assert.ok(m.modal, `${theme} ${what}: modal`);
    const scrim = parse(m.scrim);
    black(scrim, `${theme} ${what} scrim`);
    assert.ok(scrim[3] >= 0.2 && scrim[3] <= 0.6, `${theme} ${what} scrim opacity ${scrim[3]}`);
    // (The menu dialog never had a backdrop filter; picker and name dialog keep theirs.)
    if (what !== "menu-dialog") assert.ok(/brightness/.test(m.filter), `${theme} ${what}: backdrop-filter stays (${m.filter})`);
    if (what !== "name-dialog") {
      const sh = shadowColours(m.shadow);
      assert.ok(sh.length >= 1, `${theme} ${what} shadow present: ${m.shadow}`);
      for (const c of sh) { black(c, `${theme} ${what} shadow`); assert.ok(c[3] > 0, `${theme} ${what} shadow visible`); }
      alphas[`${theme}-${what}`] = [scrim[3], sh[0][3]];
    }
    assert.deepEqual(errors, []);
    await ctx.close();
    scenarios++;
  }
}
// HA's own defaults: the dark theme shades more strongly than the light one.
assert.ok(alphas["dark-picker"][1] > alphas["light-picker"][1], "dark shadow stronger than light");
assert.ok(alphas["dark-picker"][0] >= alphas["light-picker"][0], "dark scrim not weaker than light");

// A theme that sets the scrim itself wins (HA's own token).
{
  const { ctx, page } = await open("light", "picker");
  await page.evaluate(() => { document.documentElement.style.setProperty("--mdc-dialog-scrim-color", "rgba(0, 0, 0, 0.5)"); });
  const s = parse((await measure(page, "dialog.picker")).scrim);
  assert.deepEqual(s, [0, 0, 0, 0.5]);
  await ctx.close();
  scenarios++;
}
await browser.close();
console.log(`${scenarios} scenarios OK`);
