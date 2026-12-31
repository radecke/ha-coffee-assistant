// Browser test (headless Chromium by Playwright) of the recipe picker
// (1.2.0a6, decision 0079): the recipe button and the dialog in a real
// layout. Modal dialog of 620 px on a tablet, full screen on a phone; Escape,
// the close button and a click on the backdrop close it; the focus goes into
// the search field only with a fine pointer (not on touch); touch targets of
// at least 44 px (chips, close button, search field, rows); typing and the
// filters narrow the list; a choice calls the select; the colours come from
// the theme (an unusual token value shows up in the chosen chip and row).
// Run: node tests/card_recipe_picker_dom_test.mjs   (also run by test_card.py;
// skips without Playwright / Chromium).
import assert from "node:assert/strict";
import { loadPlaywright, makePage } from "./pw_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card recipe picker dom: SKIP (Playwright not available)");
  process.exit(0);
}
let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card recipe picker dom: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}
let scenarios = 0;

const PROFILE = "select.kitchen_scale_pump_profile";
const RECIPE = "select.kitchen_scale_recipe";
// Local calendar days back from today at hour:minute (today 00:0x is always "today").
const day = (d, h, m) => { const t = new Date(); t.setDate(t.getDate() - d); t.setHours(h ?? 12, m ?? 0, 0, 0); return t.toISOString(); };
const rec = (id, name, bean, extra = {}) => ({
  id, name, bean: bean ? bean[0] : null, bean_name: bean ? bean[1] : null,
  method: "espresso", grind: 8, dose: 17, uses: 0, last_used: null, params: {}, ...extra,
});
const CAI = ["B1", "Pacandé Caicedonia"];
const PIT = ["B2", "Pacandé El Pital"];
const LIST = {
  entry_id: "e1",
  grind_config: { step: 1 },
  dose_config: { step: 0.5 },
  recipes: [
    rec("a", "Pacandé Caicedonia Americano", CAI, { uses: 1, last_used: day(0, 0, 2) }),
    rec("b", "Pacandé Caicedonia Slow soup", CAI, { grind: 17, dose: 16, uses: 2, last_used: day(1) }),
    rec("c", "Pacandé El Pital Soup", PIT, { grind: 18, dose: 16, uses: 8, last_used: day(3) }),
    rec("d", "Pacandé El Pital Americano", PIT, { uses: 4, last_used: day(0, 0, 1) }),
    rec("e", "Aero Press", null, { method: "pourover", grind: 35, dose: 11 }),
    rec("f", "Nairo Soup", null, { grind: 18, dose: 16, uses: 1, last_used: day(20) }),
  ],
};

const setup = (width) => makePage(browser, width);

async function mountFeature(page, over = {}) {
  await page.evaluate(async (list) => {
    const hass = {
      language: list.lang || "en", locale: { language: list.lang || "en" },
      entities: {
        [list.profile]: { entity_id: list.profile, platform: "coffee_assistant", translation_key: "pump_profile", device_id: "d1" },
        [list.recipe]: { entity_id: list.recipe, platform: "coffee_assistant", translation_key: "recipe", device_id: "d1" },
      },
      states: {
        [list.profile]: { entity_id: list.profile, state: "standard", attributes: { options: ["standard"] } },
        [list.recipe]: { entity_id: list.recipe, state: list.chosen || "Pacandé El Pital Soup", attributes: { options: ["none", ...list.data.recipes.map((r) => r.name)], recipe_id: list.chosenId || "c", modified: !!list.modified, modified_fields: list.modified ? ["grind"] : [] } },
      },
      calls: [],
      callService(domain, service, data) { hass.calls.push([domain, service, data]); return Promise.resolve(); },
      callWS: () => {
        // ``second``: the first answer is the cached list; the fetch of an opening waits for window.__release().
        if (list.second && (window.__calls = (window.__calls || 0) + 1) > 1) return new Promise((res) => { window.__release = () => res(list.second); });
        return list.hold ? new Promise(() => {}) : Promise.resolve(list.data);
      },
    };
    const el = document.createElement("coffee-assistant-recipe-select");
    el.setConfig({ type: "custom:coffee-assistant-recipe-select" });
    el.hass = hass;
    el.context = { entity_id: list.profile };
    document.getElementById("box").appendChild(el);
    window.__hass = hass;
    window.__el = el;
    await new Promise((r) => setTimeout(r, 100));
  }, { profile: PROFILE, recipe: RECIPE, data: LIST, ...over });
}

const inShadow = (page, fn, arg) => page.evaluate(({ src, arg }) => {
  const root = window.__el.shadowRoot;
  return new Function("root", "arg", `return (${src})(root, arg)`)(root, arg);
}, { src: fn.toString(), arg });

// 1. The button: two lines of text and the values, a real button, closed.
{
  const { ctx, page, errors } = await setup(560);
  await mountFeature(page);
  const info = await inShadow(page, (root) => {
    const b = root.querySelector("button.rbtn");
    const r = b.getBoundingClientRect();
    return {
      tag: b.localName, h: Math.round(r.height), text: b.innerText.replace(/\s+/g, " ").trim(),
      expanded: b.getAttribute("aria-expanded"), popup: b.getAttribute("aria-haspopup"),
      open: !!root.querySelector("dialog"),
    };
  });
  assert.equal(info.tag, "button");
  assert.ok(info.h >= 56, `height ${info.h}`);
  assert.equal(info.text, "Recipe · Pacandé El Pital Soup Dose 16.0 g · Grind setting 18");
  assert.equal(info.expanded, "false");
  assert.equal(info.popup, "dialog");
  assert.equal(info.open, false);
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 2. Tablet (1180 wide): a modal dialog of 620 px; focus in the search
//    field (a desktop pointer); touch targets; texts; the chosen row.
{
  const { ctx, page, errors } = await setup(1180);
  await page.setViewportSize({ width: 1180, height: 820 });
  await mountFeature(page);
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(150);
  const info = await inShadow(page, (root) => {
    const d = root.querySelector("dialog.picker");
    const r = d.getBoundingClientRect();
    const h = (sel) => [...root.querySelectorAll(sel)].map((e) => Math.round(e.getBoundingClientRect().height));
    const w = (sel) => [...root.querySelectorAll(sel)].map((e) => Math.round(e.getBoundingClientRect().width));
    const active = root.activeElement;
    return {
      modal: d.matches(":modal"), width: Math.round(r.width), height: Math.round(r.height),
      focus: active && active.dataset && active.dataset.role,
      chipH: h("button.chip"), closeH: h("button.pclose"), closeW: w("button.pclose"), searchH: h("label.search"), rowH: h("button.prow"),
      sections: [...root.querySelectorAll(".ghead")].map((e) => e.textContent),
      recent: [...root.querySelectorAll(".rcard")].map((e) => e.innerText.replace(/\s+/g, " ").trim()),
      current: [...root.querySelectorAll("[aria-current=true]")].map((e) => e.innerText.replace(/\s+/g, " ").trim()),
      pressed: [...root.querySelectorAll("[aria-pressed=true]")].map((e) => e.textContent),
      title: root.querySelector("h2").textContent,
      label: root.querySelector("label.search").innerText.trim(),
      scrolls: root.querySelector(".pbody").scrollHeight >= root.querySelector(".pbody").clientHeight,
      expanded: root.querySelector("button.rbtn").getAttribute("aria-expanded"),
    };
  });
  assert.equal(info.modal, true);
  assert.equal(info.width, 620);
  assert.ok(info.height <= 820 - 48 + 1, `dialog height ${info.height}`);
  assert.equal(info.focus, "search", "a desktop pointer: the search field has the focus");
  for (const [name, hs] of [["chips", info.chipH], ["close", info.closeH], ["close w", info.closeW], ["search", info.searchH]]) {
    assert.ok(hs.length && hs.every((v) => v >= 44), `${name} >= 44: ${hs}`);
  }
  assert.ok(info.rowH.length === 6 && info.rowH.every((v) => v >= 52), `rows ${info.rowH}`);
  assert.deepEqual(info.sections, ["Pacandé Caicedonia", "Pacandé El Pital", "No bean"]);
  assert.equal(info.recent.length, 3);
  assert.equal(info.recent[0], "Pacandé Caicedonia Americano today 00:02");
  assert.match(info.recent[1], /^Pacandé El Pital Americano today 00:01$/);
  assert.deepEqual(info.current.length, 1);
  assert.match(info.current[0], /^Soup Dose 16\.0 g · Grind setting 18 3 days ago brewed 8×$/);
  assert.deepEqual(info.pressed.sort(), ["All", "All beans"]);
  assert.equal(info.title, "Choose a recipe");
  assert.equal(info.label, "Search recipes");
  assert.equal(info.expanded, "true");
  if (process.env.PICKER_SHOTS) await page.screenshot({ path: `${process.env.PICKER_SHOTS}/picker-1180.png` });
  // Typing narrows the list, no "Recently used" while searching.
  await page.keyboard.type("pacande am");
  const typed = await inShadow(page, (root) => ({
    rows: [...root.querySelectorAll("button.prow .pname")].map((e) => e.textContent),
    recent: !!root.querySelector(".rcard"),
    value: root.querySelector("input").value,
    focus: root.activeElement && root.activeElement.dataset.role,
  }));
  assert.deepEqual(typed.rows, ["Americano", "Americano"]);
  assert.equal(typed.recent, false);
  assert.equal(typed.focus, "search", "typing keeps the focus in the field");
  // Escape closes; the focus is back on the button; opening again resets.
  await page.keyboard.press("Escape");
  await page.waitForTimeout(50);
  const closed = await inShadow(page, (root) => ({
    open: !!root.querySelector("dialog"), expanded: root.querySelector("button.rbtn").getAttribute("aria-expanded"),
    focus: root.activeElement && root.activeElement.className,
  }));
  assert.equal(closed.open, false);
  assert.equal(closed.expanded, "false");
  assert.match(closed.focus, /rbtn/);
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(100);
  const again = await inShadow(page, (root) => ({
    value: root.querySelector("input").value, rows: root.querySelectorAll("button.prow").length,
    pressed: [...root.querySelectorAll("[aria-pressed=true]")].map((e) => e.textContent).sort(),
  }));
  assert.equal(again.value, "");
  assert.equal(again.rows, 6);
  assert.deepEqual(again.pressed, ["All", "All beans"]);
  // The backdrop closes.
  await page.mouse.click(5, 5);
  await page.waitForTimeout(50);
  assert.equal(await inShadow(page, (root) => !!root.querySelector("dialog")), false);
  // The close button closes.
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(100);
  await inShadow(page, (root) => root.querySelector("button.pclose").click());
  assert.equal(await inShadow(page, (root) => !!root.querySelector("dialog")), false);
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 3. Filters (method, bean) and a choice: the select is called, the picker closes.
{
  const { ctx, page, errors } = await setup(1180);
  await page.setViewportSize({ width: 1180, height: 820 });
  await mountFeature(page);
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(100);
  await inShadow(page, (root) => [...root.querySelectorAll("button.chip")].find((b) => b.textContent === "Pour-over").click());
  const pour = await inShadow(page, (root) => [...root.querySelectorAll("button.prow .pname")].map((e) => e.textContent));
  assert.deepEqual(pour, ["Aero Press"]);
  await inShadow(page, (root) => [...root.querySelectorAll("button.chip")].find((b) => b.textContent === "All").click());
  await inShadow(page, (root) => [...root.querySelectorAll("button.chip")].find((b) => b.textContent === "Pacandé Caicedonia").click());
  const cai = await inShadow(page, (root) => [...root.querySelectorAll("button.prow .pname")].map((e) => e.textContent));
  assert.deepEqual(cai, ["Americano", "Slow soup"]);
  await inShadow(page, (root) => [...root.querySelectorAll("button.prow")].find((b) => b.textContent.includes("Slow soup")).click());
  await page.waitForTimeout(50);
  const calls = await page.evaluate(() => window.__hass.calls);
  assert.deepEqual(calls, [["select", "select_option", { entity_id: RECIPE, option: "Pacandé Caicedonia Slow soup" }]]);
  assert.equal(await inShadow(page, (root) => !!root.querySelector("dialog")), false);
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 4. Phone (390 wide, touch): full screen; the search field is not focused
//    (no on-screen keyboard); the rows fit the width.
{
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const helper = await import("./pw_helper.mjs");
  await page.setContent(helper.pageHtml(360).replace("<head>", '<head><meta name="viewport" content="width=device-width, initial-scale=1">'));
  await page.evaluate(() => window.customElements.define("ha-card", class extends HTMLElement {}));
  await page.addScriptTag({ path: helper.CARD_PATH, type: "module" });
  await mountFeature(page);
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(150);
  const info = await inShadow(page, (root) => {
    const d = root.querySelector("dialog.picker");
    const r = d.getBoundingClientRect();
    const active = root.activeElement;
    const body = root.querySelector(".pbody");
    return {
      w: Math.round(r.width), h: Math.round(r.height), left: Math.round(r.left), top: Math.round(r.top),
      focus: active && active.dataset && active.dataset.role,
      dialogFocus: active === d,
      hOverflow: body.scrollWidth > body.clientWidth,
      radius: getComputedStyle(d).borderRadius,
    };
  });
  assert.equal(info.w, 390);
  assert.equal(info.h, 844);
  assert.equal(info.left, 0);
  assert.equal(info.top, 0);
  assert.notEqual(info.focus, "search", "touch: no focus in the search field");
  assert.equal(info.dialogFocus, true, "touch: the dialog itself has the focus (no ring on the close button)");
  assert.equal(info.hOverflow, false);
  assert.equal(info.radius, "0px");
  if (process.env.PICKER_SHOTS) await page.screenshot({ path: `${process.env.PICKER_SHOTS}/picker-390.png` });
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 5. Colours from the theme: the tokens of the page change the chosen chip,
//    the chosen row, the current card, the focus ring and the icon badges.
{
  const { ctx, page, errors } = await setup(1180);
  await page.setViewportSize({ width: 1180, height: 820 });
  await page.evaluate(() => {
    document.documentElement.style.setProperty("--primary-color", "rgb(200, 10, 30)");
    document.documentElement.style.setProperty("--primary-text-color", "rgb(10, 20, 30)");
    document.documentElement.style.setProperty("--warning-color", "rgb(160, 114, 25)");
    document.documentElement.style.setProperty("--ha-color-on-warning-quiet", "rgb(220, 20, 20)");
    document.documentElement.style.setProperty("--card-background-color", "rgb(250, 250, 240)");
    document.documentElement.style.setProperty("--primary-background-color", "rgb(250, 250, 240)");
  });
  await mountFeature(page);
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(100);
  const c = await inShadow(page, (root) => {
    const st = (sel, prop) => getComputedStyle(root.querySelector(sel))[prop];
    return {
      chipBorder: st("button.chip[aria-pressed=true] span", "borderTopColor"),
      pcheck: st(".pcheck", "color"),
      cardBorder: [...root.querySelectorAll(".rcard.current")].length,
      last: st(".rc-last", "color"),
      text: st("h2", "color"),
      dialogBg: st("dialog.picker", "backgroundColor"),
      pourBadge: (() => { const b = [...root.querySelectorAll(".pbadge.pourover")][0]; return b ? getComputedStyle(b).color : null; })(),
    };
  });
  assert.equal(c.chipBorder, "rgb(200, 10, 30)");
  assert.equal(c.pcheck, "rgb(200, 10, 30)");
  assert.equal(c.last, "rgb(200, 10, 30)");
  assert.equal(c.text, "rgb(10, 20, 30)");
  assert.equal(c.dialogBg, "rgb(250, 250, 240)");
  assert.equal(c.pourBadge, "rgb(160, 114, 25)", "pour-over badge: the plain warning colour");
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 6. A modified recipe (realistic names): the badge sits in the name line
//    after the name, never under the ⋮ target; the bean and values lines keep
//    their whole text (no padding cut). Phone and tablet widths.
for (const width of [390, 1180]) {
  const { ctx, page, errors } = await setup(width);
  const chosen = "19grams Tres Potros Slow soup";
  const data = { ...LIST, recipes: [...LIST.recipes, rec("t", chosen, ["B3", "19grams Tres Potros"], { grind: 18, dose: 17, method: "espresso" })] };
  await mountFeature(page, { lang: "de", chosen, chosenId: "t", modified: true, data });
  const info = await inShadow(page, (root) => {
    const q = (s) => root.querySelector(s);
    const r = (s) => q(s).getBoundingClientRect();
    const fits = (s) => q(s).scrollWidth <= q(s).clientWidth;
    return {
      badge: r(".badge").right, more: r(".more").left, btnRight: r(".rbtn").right,
      textRight: Math.max(...[...root.querySelectorAll(".rbtn .rtop, .rbtn .rname, .rbtn .rvals")].map((e) => e.getBoundingClientRect().right)),
      badgeLeft: r(".badge").left, nameRight: r(".rname").right,
      valsW: Math.round(r(".rvals").width), midW: Math.round(r(".rmid").width),
      vals: q(".rvals").textContent, valsFit: fits(".rvals"), topFit: fits(".rtop"), nameFit: fits(".rname"),
      top: q(".rtop").textContent, name: q(".rname").textContent, badgeText: q(".badge").textContent,
      inButton: !!q(".rbtn .rline .badge"),
    };
  });
  assert.equal(info.inButton, true);
  assert.ok(info.badge <= info.more, `${width}: badge right ${info.badge} under the ⋮ target at ${info.more}`);
  assert.ok(info.textRight <= info.more, `${width}: a text line ends at ${info.textRight}, ⋮ starts at ${info.more}`);
  assert.ok(info.badgeLeft >= info.nameRight, `${width}: the badge follows the name`);
  assert.equal(info.valsW, info.midW, `${width}: the values line has the full width`);
  assert.equal(info.vals, "Dosis 17,0 g · Mahlgrad 18");
  assert.equal(info.top, "Rezept · 19grams Tres Potros");
  assert.equal(info.name, "Slow soup");
  assert.equal(info.valsFit && info.topFit && info.nameFit, true, `${width}: nothing is cut`);
  await ctx.close();
  scenarios++;
}

// 7. A picker opened before the list is there: a placeholder of reserved
//    height, no "No recipe matches"; then the list.
{
  const { ctx, page, errors } = await setup(560);
  await page.setViewportSize({ width: 560, height: 820 });
  await mountFeature(page, { hold: true });
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(150);
  const info = await inShadow(page, (root) => {
    const b = root.querySelector(".pbody");
    return { text: b.innerText, loading: !!b.querySelector(".ploading[role=status]"), h: Math.round(b.querySelector(".ploading").getBoundingClientRect().height), rows: b.querySelectorAll(".prow").length };
  });
  assert.equal(info.loading, true);
  assert.ok(info.h >= 240, `placeholder height ${info.h}`);
  assert.equal(info.rows, 0);
  assert.doesNotMatch(info.text, /No recipe matches/);
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 8. Nothing of the button is cut or jumps (390 px phone, the tile's feature
//    row is 338 px wide): the real recipes of the station (espresso and
//    pour-over, the pour-over ones with the pour-over sign beside the
//    button), German and English, modified or not. No line is truncated,
//    nothing breaks inside a word or inside "Dosis 15,0 g" / "Mahlgrad 75"
//    (the values line wraps only between its two parts), no line box is
//    empty (no hidden stand-in), badge and lines stay clear of ⋮, and
//    the button keeps its height when "modified" toggles wherever the
//    badge fits into a line of the name; where it does not (narrow
//    pour-over button) it may grow by the badge's own line.
{
  const real = (id, name, bean, method, grind, dose) => ({
    id, name, bean: bean ? bean[0] : null, bean_name: bean ? bean[1] : null,
    method, grind, dose, uses: 1, last_used: null, params: {},
  });
  const TRES = ["b3", "19grams Tres Potros"];
  const SOL = ["b4", "Del Sol"];
  const NAI = ["b5", "Nairo"];
  const REAL = {
    ...LIST,
    recipes: [
      real("r1", "Pacandé Caicedonia Americano", CAI, "espresso", 8, null),
      real("r2", "Pacandé El Pital Americano", PIT, "espresso", 8, 17),
      real("r3", "19grams Tres Potros Americano", TRES, "espresso", 8, 17),
      real("r4", "Aero Press", null, "pourover", 35, 11),
      real("r5", "Del Sol One and Done", SOL, "pourover", 75, 15),
      real("r6", "Nairo One and Done", NAI, "pourover", 75, 15),
      real("r7", "Pacandé El Pital Soup", PIT, "espresso", 18, 16),
      real("r8", "Pacandé Caicedonia Slow soup", CAI, "espresso", 17, 16),
      real("r9", "Nairo Soup", NAI, "espresso", 18, 16),
      real("r10", "19grams Tres Potros Slow soup", TRES, "espresso", 18, 17),
    ],
  };
  const measure = (root) => {
    const b = root.querySelector("button.rbtn");
    const lines = [...b.querySelectorAll(".rtop, .rname, .rvals")];
    const badge = b.querySelector(".badge:not(.ghost)");
    const more = root.querySelector("button.more").getBoundingClientRect();
    return {
      h: Math.round(b.getBoundingClientRect().height),
      w: Math.round(b.getBoundingClientRect().width),
      mark: !!root.querySelector(".mark"),
      cut: lines.filter((e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1).map((e) => e.textContent),
      badgeClear: badge ? badge.getBoundingClientRect().right <= more.left : true,
      linesClear: lines.every((e) => e.getBoundingClientRect().right <= more.left),
      badgeHidden: badge ? badge.getBoundingClientRect().width === 0 : false,
      // a word split over two lines, and each value part's boxes (1 = whole)
      splitWords: (() => {
        const out = [];
        for (const el of lines) {
          const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
          for (let n = walker.nextNode(); n; n = walker.nextNode()) {
            for (const w of n.data.matchAll(/[^\s\u00a0]+/g)) {
              const r = document.createRange();
              r.setStart(n, w.index); r.setEnd(n, w.index + w[0].length);
              const tops = new Set([...r.getClientRects()].map((x) => Math.round(x.top)));
              if (tops.size > 1) out.push(w[0]);
            }
          }
        }
        return out;
      })(),
      parts: [...b.querySelectorAll(".rpart")].map((p) => [p.textContent, p.getClientRects().length]),
      // a block taller than its visible content = an empty row somewhere
      emptyRows: [...b.querySelectorAll(".rtop, .rline, .rvals")].filter((el) => {
        const r = document.createRange();
        r.selectNodeContents(el);
        const rects = [...r.getClientRects()].filter((x) => x.width > 0 && x.height > 0);
        const top = Math.min(...rects.map((x) => x.top));
        const bottom = Math.max(...rects.map((x) => x.bottom));
        return el.getBoundingClientRect().height > bottom - top + 3;
      }).map((el) => el.className),
      rmidGap: (() => {
        const mid = b.querySelector(".rmid");
        const sum = [...mid.children].reduce((a, c) => a + c.getBoundingClientRect().height, 0) + 2 * (mid.children.length - 1);
        return Math.abs(mid.getBoundingClientRect().height - sum);
      })(),
      // the badge shares a line with the (last line of the) name
      badgeFits: badge ? (() => {
        const nm = document.createRange();
        nm.selectNodeContents(b.querySelector(".rname"));
        const last = [...nm.getClientRects()].pop();
        const br = badge.getBoundingClientRect();
        return br.top < last.bottom && br.bottom > last.top;
      })() : null,
      text: b.innerText.replace(/\s+/g, " ").trim(),
    };
  };
  const grew = [];
  for (const lang of ["de", "en"]) {
    for (const r of REAL.recipes) {
      const heights = [];
      let fits = null;
      for (const modified of [false, true]) {
        const { ctx, page, errors } = await setup(338);
        await mountFeature(page, { data: REAL, lang, chosen: r.name, chosenId: r.id, modified });
        const m = await inShadow(page, measure);
        const where = `${lang} ${r.name} modified=${modified}: ${JSON.stringify(m)}`;
        assert.deepEqual(m.cut, [], `truncated: ${where}`);
        assert.equal(m.badgeClear, true, `badge under the ⋮ target: ${where}`);
        assert.equal(m.linesClear, true, `a text line under the ⋮ target: ${where}`);
        assert.equal(m.badgeHidden, false, where);
        assert.deepEqual(m.splitWords, [], `a word breaks over two lines: ${where}`);
        assert.ok(m.parts.length === 2 && m.parts.every(([, n]) => n === 1), `a value part breaks: ${where}`);
        assert.deepEqual(m.emptyRows, [], `empty row: ${where}`);
        assert.ok(m.rmidGap <= 1, `hidden space in the text column: ${where}`);
        if (modified) fits = m.badgeFits;
        assert.equal(m.mark, false, `1.4.4: no pour-over sign beside the button: ${where}`);
        if (r.bean) assert.ok(m.text.includes(r.bean_name || r.bean) || m.text.includes(r.name.split(" ")[0]), where);
        if (modified) assert.match(m.text, lang === "de" ? /geändert/ : /modified/, where);
        heights.push(m.h);
        assert.deepEqual(errors, []);
        await ctx.close();
      }
      if (fits) {
        assert.equal(heights[0], heights[1], `${lang} ${r.name}: height ${heights[0]} without, ${heights[1]} with "modified" although the badge fits`);
      } else {
        // only the narrow pour-over button may grow, by the badge's own line
        assert.equal(r.method, "pourover", `${lang} ${r.name}: the badge does not fit on an espresso button`);
        assert.ok(heights[1] - heights[0] >= 0 && heights[1] - heights[0] <= 24, `${lang} ${r.name}: grows ${heights[0]} -> ${heights[1]}`);
        grew.push(`${lang} ${r.name} ${heights[0]}->${heights[1]}`);
      }
      scenarios++;
    }
  }
  console.log(`  button grows with "modified" (badge cannot fit): ${grew.length ? grew.join("; ") : "none"}`);
}

// 9. One scroll surface (N1): the dialog scrolls as a whole, only the title
//    row with the close button stays; no second scrollbar. Phone and tablet.
for (const width of [390, 1180]) {
  const { ctx, page, errors } = await setup(width);
  const height = width === 390 ? 500 : 420; // short enough that the content overflows
  await page.setViewportSize({ width, height });
  const many = [...LIST.recipes];
  for (let i = 0; i < 14; i++) many.push(rec(`x${i}`, `Bohne ${i} Rezept`, [`BX${i}`, `Bohne ${i}`], { uses: 1 }));
  await mountFeature(page, { data: { ...LIST, recipes: many } });
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(150);
  const probe = (root) => {
    const d = root.querySelector("dialog.picker");
    const rect = (s) => root.querySelector(s).getBoundingClientRect();
    const scrollers = [...root.querySelectorAll("*")].filter((e) => {
      const o = getComputedStyle(e).overflowY;
      return (o === "auto" || o === "scroll") && e.scrollHeight > e.clientHeight + 1;
    }).map((e) => e.className || e.localName);
    const inView = (s) => { const r = rect(s); const dr = d.getBoundingClientRect(); return r.bottom > dr.top && r.top < dr.bottom; };
    return {
      scrollTop: d.scrollTop, canScroll: d.scrollHeight > d.clientHeight + 1,
      scrollers, bodyOverflow: getComputedStyle(root.querySelector(".pbody")).overflowY,
      titleTop: Math.round(rect(".prow1").top - d.getBoundingClientRect().top), closeTop: Math.round(rect(".pclose").top - d.getBoundingClientRect().top),
      titleVisible: inView("h2"), closeVisible: inView(".pclose"), searchVisible: inView(".search"),
      headBg: getComputedStyle(root.querySelector(".phead")).backgroundImage, headPos: getComputedStyle(root.querySelector(".phead")).position,
    };
  };
  const top = await inShadow(page, probe);
  assert.equal(top.canScroll, true, `${width}: the dialog scrolls`);
  assert.deepEqual(top.scrollers, ["picker"], `${width}: exactly one scroll surface`);
  assert.equal(top.bodyOverflow, "visible");
  assert.equal(top.headPos, "sticky");
  assert.match(top.headBg, /linear-gradient/, "the sticky row is opaque (the dialog's own surface layers)");
  assert.equal(top.searchVisible, true);
  await inShadow(page, (root) => { const d = root.querySelector("dialog.picker"); d.scrollTop = 400; });
  await page.waitForTimeout(80);
  const down = await inShadow(page, probe);
  assert.ok(down.scrollTop >= 300, `${width}: scrolled ${down.scrollTop}`);
  assert.equal(down.searchVisible, false, `${width}: the search field scrolled out`);
  assert.equal(down.titleVisible && down.closeVisible, true, `${width}: title and close stay`);
  assert.equal(down.titleTop, top.titleTop, `${width}: the title row keeps its position`);
  assert.equal(down.closeTop, top.closeTop);
  assert.deepEqual(down.scrollers, ["picker"]);
  // Escape still closes.
  await page.keyboard.press("Escape");
  await page.waitForTimeout(80);
  assert.equal(await inShadow(page, (root) => !!root.querySelector("dialog")?.open), false);
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 10. Pour-over icon: the hand filter in the rows and the button badge, in
//     the warning colour, outline style (stroke 1.8); 1.4.4: no mark beside the button.
for (const width of [390, 1180]) {
  const { ctx, page, errors } = await setup(width);
  await page.evaluate(() => {
    document.documentElement.style.setProperty("--primary-color", "rgb(200, 10, 30)");
    document.documentElement.style.setProperty("--warning-color", "rgb(160, 114, 25)");
    document.documentElement.style.setProperty("--ha-color-on-warning-quiet", "rgb(220, 20, 20)");
  });
  await mountFeature(page, { chosen: "Aero Press", chosenId: "e" });
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(150);
  const info = await inShadow(page, (root) => {
    const sv = (s) => { const e = root.querySelector(s); return e ? { d: [...e.querySelectorAll("path")].map((p) => p.getAttribute("d")).join("|"), fill: getComputedStyle(e).fill, stroke: getComputedStyle(e).stroke, sw: getComputedStyle(e).strokeWidth, color: getComputedStyle(e).color } : null; };
    return { row: sv(".pbadge.pourover svg"), badge: sv(".rbadge svg"), mark: root.querySelector(".mark"), espressoRow: sv(".pbadge.espresso svg") };
  });
  const FILTER = "M5 6h14l-5 8h-4z|M10 14v2M14 14v2M7 20h10";
  for (const k of ["row", "badge"]) {
    assert.equal(info[k].d, FILTER, `${width} ${k}: hand filter`);
    assert.equal(info[k].fill, "none");
    assert.equal(info[k].stroke, "rgb(160, 114, 25)", `${width} ${k}: the plain warning colour (not the on-warning-quiet red)`);
    assert.equal(info[k].sw, "1.8px");
  }
  assert.equal(info.mark, null, `${width}: no pour-over mark beside the button`);
  assert.equal(info.espressoRow.stroke, "rgb(200, 10, 30)", "espresso stays primary");
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 11. Nothing in a row or card is cut (N1d): the values are two parts that
//     never break inside (the line wraps only between them), no ellipsis,
//     names wrap by words. Real recipes, German and English, 390 and 1180.
for (const width of [390, 1180]) {
  for (const lang of ["de", "en"]) {
    const { ctx, page, errors } = await setup(width);
    const data = { ...LIST, recipes: [...LIST.recipes,
      rec("g", "19grams Tres Potros Slow soup", ["B3", "19grams Tres Potros"], { grind: 18, dose: 17, uses: 3, last_used: day(2) }),
      rec("h", "Del Sol One and Done", ["B4", "Del Sol"], { method: "pourover", grind: 75, dose: 15, uses: 2, last_used: day(1) }),
      rec("i", "Nairo One and Done", null, { method: "pourover", grind: 75, dose: 15, uses: 2, last_used: day(4) })] };
    await mountFeature(page, { lang, data });
    await inShadow(page, (root) => root.querySelector("button.rbtn").click());
    await page.waitForTimeout(150);
    const info = await inShadow(page, (root) => {
      const q = (s) => [...root.querySelectorAll(s)];
      const cut = q(".pname,.pvals,.rc-name,.rc-bean,.rc-last,.pright span,.ghead").filter((e) => e.scrollWidth > e.clientWidth + 1 || getComputedStyle(e).textOverflow === "ellipsis").map((e) => e.textContent);
      const parts = q(".pvals .rpart").map((e) => ({ t: e.textContent, boxes: e.getClientRects().length, h: Math.round(e.getBoundingClientRect().height), ws: getComputedStyle(e).whiteSpace }));
      const vals = q(".pvals").map((e) => ({ t: e.textContent, n: e.querySelectorAll(".rpart").length, ws: getComputedStyle(e).whiteSpace, ov: getComputedStyle(e).overflow }));
      const rowsOk = q(".prow").every((r) => r.scrollWidth <= r.clientWidth + 1);
      return { cut, parts, vals, rowsOk, rows: q(".prow").length };
    });
    const where = `${width} ${lang}`;
    assert.ok(info.rows >= 9, `${where}: rows ${info.rows}`);
    assert.deepEqual(info.cut, [], `${where}: nothing cut`);
    assert.ok(info.vals.every((v) => v.n === 2 && v.ws !== "nowrap" && v.ov === "visible"), `${where}: two parts per values line, the line itself may wrap, no clipping`);
    assert.ok(info.parts.every((p) => p.boxes === 1 && p.ws === "nowrap" && p.h <= 20), `${where}: each value part is one box on one line: ${JSON.stringify(info.parts.filter((p) => p.boxes !== 1 || p.h > 20))}`);
    assert.ok(info.parts.some((p) => /Grind|Mahl/.test(p.t)) && info.parts.some((p) => /Dose|Dosis/.test(p.t)));
    assert.equal(info.rowsOk, true, `${where}: no horizontal overflow`);
    assert.deepEqual(errors, []);
    await ctx.close();
    scenarios++;
  }
}

// 11. A filter never sticks on a hidden chip (N1 fix): the picker opens with the cached
//     mixed list, a filter is chosen, then the fresh list has only one method / one
//     bean: the chip row is gone, the filter counts as "all", the list shows.
for (const kind of ["method", "bean"]) {
  const { ctx, page, errors } = await setup(390);
  const espresso = LIST.recipes.filter((r) => r.method === "espresso" && r.bean === "B1");
  await mountFeature(page, { second: { ...LIST, recipes: kind === "method" ? LIST.recipes.filter((r) => r.method === "espresso") : espresso } });
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(150);
  const pick = kind === "method" ? "[data-action=pick-method][data-value=pourover]" : "[data-action=pick-bean][data-value=B2]";
  await inShadow(page, (root, sel) => root.querySelector(sel).click(), pick);
  await page.waitForTimeout(80);
  await page.evaluate(() => window.__release());
  await page.waitForTimeout(150);
  const info = await inShadow(page, (root) => ({
    rows: root.querySelectorAll(".prow").length, empty: !!root.querySelector(".pempty"),
    chips: root.querySelectorAll(".chip-row").length, pressed: root.querySelectorAll(".chip[aria-pressed=true]").length,
  }));
  assert.equal(info.empty, false, `${kind}: no empty text`);
  assert.ok(info.rows >= 1, `${kind}: rows ${info.rows}`);
  assert.equal(info.chips, kind === "method" ? 1 : 0, `${kind}: only the row that still has a choice`);
  assert.equal(info.pressed, info.chips, `${kind}: the remaining row shows "all" as chosen`);
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

// 12. Divider under the sticky title row only while content is under it; keyboard
//     focus is never hidden under the head (scroll-padding-top = head height).
for (const width of [390, 1180]) {
  const { ctx, page, errors } = await setup(width);
  await page.setViewportSize({ width, height: width === 390 ? 500 : 420 });
  const many = [...LIST.recipes];
  for (let i = 0; i < 14; i++) many.push(rec(`x${i}`, `Bohne ${i} Rezept`, [`BX${i}`, `Bohne ${i}`], { uses: 1 }));
  await mountFeature(page, { data: { ...LIST, recipes: many } });
  await inShadow(page, (root) => root.querySelector("button.rbtn").click());
  await page.waitForTimeout(150);
  const probe = (root) => {
    const dlg = root.querySelector("dialog.picker"), head = root.querySelector(".phead");
    return { top: dlg.scrollTop, cls: head.classList.contains("scrolled"), shadow: getComputedStyle(head).boxShadow, h: head.getBoundingClientRect().height, pad: parseFloat(getComputedStyle(dlg).scrollPaddingTop) };
  };
  const at = await inShadow(page, probe);
  assert.equal(at.top, 0);
  assert.equal(at.cls, false, `${width}: no divider at the top`);
  assert.equal(at.shadow, "none");
  assert.equal(at.pad, at.h, `${width}: scroll-padding-top equals the head height`);
  await inShadow(page, (root) => { root.querySelector("dialog.picker").scrollTop = 200; });
  await page.waitForTimeout(100);
  const sc = await inShadow(page, probe);
  assert.ok(sc.top > 0, `${width}: scrolled ${sc.top}`);
  assert.equal(sc.cls, true, `${width}: divider while scrolled`);
  assert.notEqual(sc.shadow, "none");
  assert.equal(sc.h, at.h, `${width}: head height unchanged`);
  await inShadow(page, (root) => { root.querySelector("dialog.picker").scrollTop = 0; });
  await page.waitForTimeout(100);
  assert.equal((await inShadow(page, probe)).cls, false, `${width}: divider gone at the top`);
  assert.deepEqual(errors, []);
  await ctx.close();
  scenarios++;
}

await browser.close();
console.log(`card recipe picker dom: ${scenarios} scenarios OK`);
