// Browser test (headless Chromium and WebKit): the page behind an open dialog
// of the tile does not scroll (wheel, keys, touch), does not move when the
// dialog opens or closes, and is free again after every way a dialog goes.
// Also: the bean notice is in view, and a redraw never scrolls a dialog back.
// The test page is taller than the window and has classic scrollbars.
// Run: node tests/card_scroll_lock_test.mjs (also run by test_card.py;
// skips without Playwright / Chromium).
import assert from "node:assert/strict";
import { loadPlaywright } from "./pw_helper.mjs";
import { BEAN, PROFILE, RECIPE, choices, day, inFeature, openPicker, setup } from "./card_choices_harness.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card scroll lock: SKIP (Playwright not available)");
  process.exit(0);
}
const browsers = {};
for (const [name, args] of [["chromium", { ignoreDefaultArgs: ["--hide-scrollbars"] }], ["webkit", {}]]) {
  try {
    browsers[name] = await pw[name].launch({ headless: true, ...args });
  } catch (err) {
    console.log(`card scroll lock: no ${name}: ${String(err).split("\n")[0]}`);
  }
}
if (!browsers.chromium) {
  console.log("card scroll lock: SKIP (no Chromium)");
  process.exit(0);
}
let scenarios = 0;
const scenario = async (name, fn, names = ["chromium", "webkit"]) => {
  if (process.env.ONLY && !name.includes(process.env.ONLY)) return;
  // Both engines at once: the scenarios mostly wait.
  const started = Date.now();
  await Promise.all((process.env.BROWSER ? [process.env.BROWSER] : names).filter((b) => browsers[b]).map(async (b) => {
    try {
      await fn(browsers[b], b);
    } catch (err) {
      console.error(`scenario "${name}" failed in ${b}`);
      throw err;
    }
  }));
  if (process.env.TIMES) console.error(name, Date.now() - started);
  scenarios++;
};

const B = "bean-select";
const P = "profile-select";
const R = "recipe-select";

const recipe = (i) => ({ id: `r${i}`, name: `Sample Bean ${i}`, bean: "b1", bean_name: "Sample Bean", method: "espresso", dose: 17, grind: 9, uses: 1, last_used: day(1) });
const recipes = (n) => ({ entry_id: "e1", recipes: Array.from({ length: n }, (_, i) => recipe(i)), active: "r0", pourover_profiles: [], current: {}, pourover_limits: {} });
// Long lists (every dialog scrolls) or short ones (none does).
const data = (long) => {
  const d = choices();
  const flow = d.profiles.find((p) => p.group === "flow");
  if (long) {
    d.beans = d.beans.concat(Array.from({ length: 30 }, (_, i) => ({ id: `x${i}`, name: `Extra ${i}`, uses: 0, last_used: null, recipes: [] })));
    d.profiles = d.profiles.concat(Array.from({ length: 30 }, (_, i) => ({ ...flow, id: `x${i}`, label: `Extra ${i}`, name: `Extra ${i}` })));
  } else {
    d.beans = d.beans.filter((b) => b.id === "b1");
    d.profiles = [flow];
  }
  return d;
};

// The tile in a page that scrolls, with a fixed head and a sticky line.
const open = async (browser, { long = true, viewport = [1180, 700], bar = true, ...opts } = {}) => {
  const env = await setup(browser, {
    viewport, features: [R, B, P], data: data(long), recipes: recipes(long ? 30 : 1),
    recipeState: { state: "Sample Bean 0", attributes: { options: ["none", "Sample Bean 0"], recipe_id: "r0", modified: false, modified_fields: [] } },
    ...opts,
  });
  if (process.env.DBG) env.page.on("console", (m) => m.text().startsWith("LOCK") && console.log(m.text()));
  await env.page.evaluate((bar) => {
    const style = document.createElement("style");
    style.textContent = (bar ? "::-webkit-scrollbar { width: 14px; background: #eee; } ::-webkit-scrollbar-thumb { background: #888; } " : "")
      + "#before { height: 500px; } #after { height: 3000px; } #head { position: fixed; top: 0; right: 0; left: 0; height: 40px; background: #ccc; } #sticky { position: sticky; top: 40px; height: 20px; background: #ddd; }";
    document.head.appendChild(style);
    document.body.insertAdjacentHTML("afterbegin", '<div id="head"></div><div id="before"></div><div id="sticky"></div>');
    document.body.insertAdjacentHTML("beforeend", '<div id="after"></div>');
  }, bar);
  await env.page.evaluate(() => window.scrollTo(0, 400));
  await env.page.waitForTimeout(100);
  return env;
};

const metrics = (page) => page.evaluate(() => {
  const r = (sel) => {
    const b = document.querySelector(sel).getBoundingClientRect();
    return [b.x, b.y, b.width, b.height].map(Math.round).join(" ");
  };
  return { y: Math.round(window.scrollY), head: r("#head"), sticky: r("#sticky"), after: r("#after"), box: r("#box") };
});
const scrollY = (page) => page.evaluate(() => Math.round(window.scrollY));
const locked = (page) => page.evaluate(() => getComputedStyle(document.body).overflowY === "hidden");
const isOpen = (page, type) => inFeature(page, type, (r) => !!r.querySelector("dialog[open]"));

const openers = {
  recipe: (page) => openPicker(page, R),
  bean: (page) => openPicker(page, B),
  profile: (page) => openPicker(page, P),
  menu: async (page) => {
    // Without the Popover API the ⋮ menu is a modal dialog.
    await page.evaluate(() => { delete HTMLElement.prototype.showPopover; });
    await inFeature(page, R, (r) => r.querySelector("button.more").click());
    await page.waitForTimeout(80);
  },
  rename: async (page) => {
    await inFeature(page, R, (r) => r.querySelector("button.more").click());
    await inFeature(page, R, (r) => r.querySelector("[data-action=rename]").click());
    await page.waitForTimeout(100);
  },
  remove: async (page) => {
    await inFeature(page, R, (r) => r.querySelector("button.more").click());
    await inFeature(page, R, (r) => r.querySelector("[data-action=delete]").click());
    await page.waitForTimeout(100);
  },
};
const featureOf = { recipe: R, bean: B, profile: P, menu: R, rename: R, remove: R };

// Where the dialog of a feature is, on the screen.
const box = (page, type) => inFeature(page, type, (r) => {
  const b = r.querySelector("dialog[open]").getBoundingClientRect();
  return { x: b.x, y: b.y, width: b.width, height: b.height };
});

const wheel = async (page, x, y, dy) => {
  await page.mouse.move(x, y);
  for (let i = 0; i < 2; i++) {
    await page.mouse.wheel(0, dy);
    await page.waitForTimeout(40);
  }
  await page.waitForTimeout(150);
};
// Wheel in the middle, over the head and over the backdrop, to both ends.
const wheelEverywhere = async (page, type, what) => {
  const b = await box(page, type);
  const points = [["middle", b.x + b.width / 2, b.y + b.height / 2], ["head", b.x + b.width / 2, b.y + 12]];
  if (b.x > 20) points.push(["backdrop", 8, 350]);
  for (const [where, x, y] of points) {
    for (const dy of [2000, -2000, 2000]) {
      await wheel(page, x, y, dy);
      assert.equal(await scrollY(page), 400, `${what}: the page scrolled with the wheel over the ${where} (${dy})`);
    }
  }
};
const KEYS = ["ArrowDown", "PageDown", "End", "Space", "ArrowUp", "PageUp", "Home"];
const keys = async (page, type, what) => {
  // At the start of the list and at its end.
  for (const end of [false, true]) {
    await inFeature(page, type, (r, end) => {
      const d = r.querySelector("dialog[open]");
      d.setAttribute("tabindex", "-1");
      d.scrollTop = end ? d.scrollHeight : 0;
      d.focus();
    }, end);
    for (const key of KEYS) {
      await page.keyboard.press(key);
      await page.waitForTimeout(60);
    }
    await page.waitForTimeout(350);
    assert.equal(await scrollY(page), 400, `${what}: the page scrolled with the keys`);
  }
};

await scenario("closed: the test page scrolls", async (browser, name) => {
  const { page, ctx } = await open(browser);
  assert.ok(await page.evaluate(() => window.innerWidth - document.documentElement.clientWidth) > 0, `${name}: classic scrollbar`);
  await wheel(page, 800, 350, 200);
  assert.ok(await scrollY(page) > 400, "wheel");
  await page.evaluate(() => window.scrollTo(0, 400));
  await page.keyboard.press("PageDown");
  await page.waitForTimeout(400);
  assert.ok(await scrollY(page) > 400, "keys");
  await ctx.close();
});

for (const long of [true, false]) {
  await scenario(`wheel and keys stay in the dialog, ${long ? "long" : "short"} lists`, async (browser) => {
    const { page, ctx, errors } = await open(browser, { long });
    for (const kind of ["recipe", "bean", "profile"]) {
      const type = featureOf[kind];
      await openers[kind](page);
      if (long) {
        assert.ok(await inFeature(page, type, (r) => { const d = r.querySelector("dialog[open]"); return d.scrollHeight > d.clientHeight + 100; }), `${kind} scrolls`);
      }
      await wheelEverywhere(page, type, kind);
      await keys(page, type, kind);
      if (long) {
        // The list itself still scrolls.
        await inFeature(page, type, (r) => { r.querySelector("dialog[open]").scrollTop = 0; });
        const b = await box(page, type);
        await wheel(page, b.x + b.width / 2, b.y + b.height / 2, 200);
        assert.ok(await inFeature(page, type, (r) => r.querySelector("dialog[open]").scrollTop) > 0, `${kind}: the list scrolls`);
      }
      await inFeature(page, type, (r) => r.querySelector("button.pclose").click());
    }
    assert.deepEqual(errors, []);
    await ctx.close();
  });
}

await scenario("wheel and keys stay in the dialog on a phone", async (browser) => {
  const { page, ctx, errors } = await open(browser, { viewport: [390, 700] });
  for (const kind of ["recipe", "bean", "profile"]) {
    await openers[kind](page);
    await wheelEverywhere(page, featureOf[kind], kind);
    await inFeature(page, featureOf[kind], (r) => r.querySelector("button.pclose").click());
  }
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("the small dialogs hold the page too", async (browser) => {
  for (const kind of ["rename", "remove", "menu"]) {
    const { page, ctx, errors } = await open(browser);
    await openers[kind](page);
    assert.ok(await isOpen(page, R), kind);
    await wheelEverywhere(page, R, kind);
    await keys(page, R, kind);
    await page.keyboard.press("Escape");
    await page.waitForTimeout(100);
    assert.equal(await isOpen(page, R), false, `${kind} closed`);
    assert.equal(await locked(page), false, `${kind}: free after Escape`);
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});

await scenario("touch swipes stay in the dialog", async (browser) => {
  const { page, ctx, errors } = await open(browser, { viewport: [390, 700] });
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 1 });
  const swipe = async (x, y, distance) => {
    await cdp.send("Input.synthesizeScrollGesture", { x, y, yDistance: distance, gestureSourceType: "touch", speed: 4000 });
    await page.waitForTimeout(400);
  };
  await swipe(370, 400, -300);
  assert.ok(await scrollY(page) > 400, "closed: a swipe scrolls the page");
  await page.evaluate(() => window.scrollTo(0, 400));
  for (const kind of ["recipe", "bean", "profile"]) {
    const type = featureOf[kind];
    await openers[kind](page);
    for (const end of [true, false]) {
      await inFeature(page, type, (r, end) => { const d = r.querySelector("dialog[open]"); d.scrollTop = end ? d.scrollHeight : 0; }, end);
      for (const [x, y] of [[195, 450], [195, 30]]) {
        for (const distance of [-500, 500, -500]) {
          await swipe(x, y, distance);
          assert.equal(await scrollY(page), 400, `${kind}: the page scrolled with a swipe`);
        }
      }
    }
    await inFeature(page, type, (r) => { r.querySelector("dialog[open]").scrollTop = 0; });
    await swipe(195, 450, -300);
    assert.ok(await inFeature(page, type, (r) => r.querySelector("dialog[open]").scrollTop) > 0, `${kind}: the list scrolls`);
    await inFeature(page, type, (r) => r.querySelector("button.pclose").click());
  }
  assert.deepEqual(errors, []);
  await ctx.close();
}, ["chromium"]);

await scenario("nothing moves when a dialog opens or closes", async (browser) => {
  for (const bar of [true, false]) {
    for (const kind of ["recipe", "bean", "profile", "rename", "remove", "menu"]) {
      const { page, ctx, errors } = await open(browser, { bar });
      // The second round with the tile's buttons half under the window's edge.
      for (const y of [400, 560]) {
        await page.evaluate((y) => window.scrollTo(0, y), y);
        // (A scrollbar styled as here keeps no gutter: what is fixed to the
        // window, unlike the page's content, gets its width back.)
        const content = async () => { const { head, ...rest } = await metrics(page); return bar ? rest : { head, ...rest }; };
        const before = await content();
        await openers[kind](page);
        assert.equal(await locked(page), true, `${kind} locks`);
        // Where the engine keeps one (the normal scrollbar), the gutter does it.
        assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement).scrollbarGutter), bar ? "stable" : "auto", `${kind}: gutter`);
        assert.deepEqual(await content(), before, `${kind}: moved on open`);
        await page.keyboard.press("Escape");
        await page.waitForTimeout(100);
        if (await isOpen(page, featureOf[kind])) await page.keyboard.press("Escape");
        await page.waitForTimeout(100);
        assert.deepEqual(await content(), before, `${kind}: moved on close`);
        assert.equal(await locked(page), false, `${kind} lets go`);
      }
      assert.deepEqual(errors, []);
      await ctx.close();
    }
  }
});

await scenario("free again after every way a dialog goes", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  const free = async (what) => {
    await page.waitForTimeout(100);
    assert.equal(await locked(page), false, what);
    assert.equal(await page.evaluate(() => document.documentElement.getAttributeNames().join(" ").includes("scroll-lock")), false, `${what}: attribute`);
  };
  await openers.bean(page);
  await inFeature(page, B, (r) => r.querySelector("button.pclose").click());
  await free("close button");
  await openers.profile(page);
  await page.mouse.click(8, 350);
  await free("backdrop");
  await openers.profile(page);
  await inFeature(page, P, (r) => r.querySelector("button.prow:not([aria-current]):not([disabled])").click());
  await free("choice");
  await openers.rename(page);
  await inFeature(page, R, (r) => r.querySelector("[data-action=cancel]").click());
  await free("cancel button");
  await openers.rename(page);
  await inFeature(page, R, (r) => r.querySelector("[data-action=ok]").click());
  await free("saved");
  // One after the other: the menu dialog, then the name dialog.
  await openers.menu(page);
  assert.equal(await locked(page), true);
  await inFeature(page, R, (r) => r.querySelector("[data-action=rename]").click());
  await page.waitForTimeout(100);
  assert.equal(await locked(page), true, "the name dialog holds it");
  await inFeature(page, R, (r) => r.querySelector("[data-action=cancel]").click());
  await free("one after the other");
  await openers.menu(page);
  await page.mouse.click(8, 350);
  await free("menu backdrop");
  // Two at once: held until the last one goes.
  await openers.bean(page);
  await openers.profile(page);
  await inFeature(page, P, (r) => r.querySelector("button.pclose").click());
  await page.waitForTimeout(100);
  assert.equal(await locked(page), true, "one still open");
  await inFeature(page, B, (r) => r.querySelector("button.pclose").click());
  await free("nested");
  // The load fails: the dialog stays and holds, closing lets go.
  await page.evaluate(() => { window.__m.fail.choices = "offline"; });
  await openers.bean(page);
  assert.equal(await locked(page), true);
  await inFeature(page, B, (r) => r.querySelector("button.pclose").click());
  await free("load error");
  // showModal refuses: the fallback lets go as well.
  await page.evaluate(() => {
    delete window.__m.fail.choices;
    window.__show = HTMLDialogElement.prototype.showModal;
    HTMLDialogElement.prototype.showModal = () => { throw new Error("no"); };
  });
  await openers.bean(page);
  await inFeature(page, B, (r) => r.querySelector("button.pclose").click());
  await free("showModal refused");
  await page.evaluate(() => { HTMLDialogElement.prototype.showModal = window.__show; });
  // The tile leaves the page (view change) with each dialog open.
  for (const kind of ["recipe", "bean", "profile", "rename", "menu"]) {
    await openers[kind](page);
    assert.equal(await locked(page), true, kind);
    await page.evaluate(() => { window.__m.card.remove(); });
    await free(`removed with ${kind} open`);
    await page.evaluate(() => { document.getElementById("box").appendChild(window.__m.card); });
    await page.waitForTimeout(150);
    await page.evaluate(() => window.scrollTo(0, 400));
  }
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("a lock of Home Assistant stays as it is", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  const ha = () => page.evaluate(() => [document.body.style.overflow, document.documentElement.style.getPropertyValue("scrollbar-gutter"), document.documentElement.className]);
  await page.evaluate(() => {
    document.body.style.overflow = "hidden";
    document.documentElement.style.setProperty("scrollbar-gutter", "stable");
    document.documentElement.classList.add("wa-scroll-lock");
  });
  const before = await ha();
  await openers.bean(page);
  assert.deepEqual(await ha(), before);
  await inFeature(page, B, (r) => r.querySelector("button.pclose").click());
  await page.waitForTimeout(100);
  assert.deepEqual(await ha(), before, "not cleared");
  assert.equal(await locked(page), true);
  // Home Assistant lets go while ours is open: still held.
  await openers.bean(page);
  await page.evaluate(() => {
    document.body.style.overflow = "";
    document.documentElement.style.removeProperty("scrollbar-gutter");
    document.documentElement.classList.remove("wa-scroll-lock");
  });
  assert.equal(await locked(page), true);
  await inFeature(page, B, (r) => r.querySelector("button.pclose").click());
  await page.waitForTimeout(100);
  assert.equal(await locked(page), false);
  assert.deepEqual(await ha(), ["", "", ""]);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("the bean notice is in view in a scrolled list", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  await openers.bean(page);
  await inFeature(page, B, (r) => r.querySelector("[data-action=bean-menu][data-id=x29]").click());
  await inFeature(page, B, (r) => r.querySelector("[data-action=bean-delete]").click());
  await page.waitForTimeout(100);
  await inFeature(page, B, (r) => { const d = r.querySelector("dialog"); d.scrollTop = d.scrollHeight; });
  await page.evaluate(async (BEAN) => {
    const m = window.__m;
    m.data.beans = m.data.beans.filter((b) => b.id !== "x29");
    m.update({ [BEAN]: { attributes: { options: m.data.beans.map((b) => b.name) } } });
    await new Promise((r) => setTimeout(r, 100));
  }, BEAN);
  assert.equal(await inFeature(page, B, (r) => r.querySelector("dialog").scrollTop), 0);
  assert.equal(await inFeature(page, B, (r) => r.querySelector(".pbody [role=alert]").textContent), "This bean no longer exists.");
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("a redraw never scrolls the dialog back to the focus", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  await openers.bean(page);
  const top = () => inFeature(page, B, (r) => r.querySelector("dialog").scrollTop);
  // New data: the recipe select changes, the list is read and drawn again.
  const redraw = (name) => page.evaluate(async ({ RECIPE, name }) => {
    const m = window.__m;
    m.data.beans[0].uses += 1;
    m.data.beans[0].name = name;
    m.update({ [RECIPE]: { attributes: { options: ["none", name] } } });
    await new Promise((r) => setTimeout(r, 100));
  }, { RECIPE, name });
  await inFeature(page, B, (r) => r.querySelector("[data-action=bean-menu][data-id=x0]").focus());
  await inFeature(page, B, (r) => { r.querySelector("dialog").scrollTop = 1000; });
  const at = await top();
  assert.ok(at > 500);
  await redraw("Renamed One");
  assert.equal(await inFeature(page, B, (r) => r.activeElement.dataset.id), "x0", "focus back");
  assert.equal(await top(), at, "a button's focus");
  // The name field of a rename.
  await inFeature(page, B, (r) => r.querySelector("[data-action=bean-menu][data-id=x0]").click());
  await inFeature(page, B, (r) => r.querySelector("[data-action=bean-rename]").click());
  await page.waitForTimeout(300); // the form's own focus has scrolled to it
  await inFeature(page, B, (r) => { r.querySelector("dialog").scrollTop = 1000; });
  await page.waitForTimeout(100);
  const field = await top();
  await redraw("Renamed Two");
  await page.waitForTimeout(300); // (WebKit reveals a selection late)
  assert.equal(await inFeature(page, B, (r) => r.activeElement.dataset.role), "name");
  assert.equal(await top(), field, "the name field's focus");
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ---- the lock and the dialogs

const lockState = (page) => page.evaluate(() => document.documentElement.getAttributeNames().includes("data-coffee-assistant-scroll-lock"));
const shown = (page, type) => inFeature(page, type, (r) => {
  const d = r.querySelector("dialog[open]");
  return !!d && d.getBoundingClientRect().height > 0;
});

await scenario("a dialog of a vanished entity closes, the page is free", async (browser) => {
  for (const [kind, entity] of [["recipe", RECIPE], ["rename", RECIPE], ["menu", RECIPE], ["bean", BEAN], ["profile", PROFILE]]) {
    const { page, ctx, errors } = await open(browser);
    await openers[kind](page);
    await page.evaluate(async (id) => {
      const m = window.__m;
      const states = { ...m.hass.states };
      delete states[id];
      m.hass = { ...m.hass, states };
      for (const el of Object.values(m.features)) el.hass = m.hass;
      await new Promise((r) => setTimeout(r, 120));
    }, entity);
    // Locked exactly as long as a dialog is to be seen.
    const seen = await shown(page, featureOf[kind]);
    assert.equal(await lockState(page), seen, `${kind}: locked without a dialog to see`);
    if (kind !== "profile") assert.equal(seen, false, `${kind}: closed`);
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});

await scenario("a page with its own overflow on the root does not jump", async (browser) => {
  for (const css of ["html{overflow-y:scroll}", "html{overflow-y:auto}", "html{overflow-x:hidden}"]) {
    const { page, ctx, errors } = await open(browser, { bar: false });
    await page.addStyleTag({ content: css });
    await page.evaluate(() => window.scrollTo(0, 520));
    await page.waitForTimeout(80);
    const before = await metrics(page);
    await openers.bean(page);
    assert.deepEqual(await metrics(page), before, `${css}: moved on open`);
    await wheel(page, 8, 350, 800);
    assert.equal(await scrollY(page), 520, `${css}: held`);
    await inFeature(page, B, (r) => r.querySelector("button.pclose").click());
    await page.waitForTimeout(80);
    assert.deepEqual(await metrics(page), before, `${css}: moved on close`);
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});

await scenario("an error while locking still lets go", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  await page.evaluate(() => {
    const get = window.getComputedStyle;
    window.__get = get;
    window.getComputedStyle = (el, ...rest) => {
      if (el === document.body) throw new Error("forced");
      return get.call(window, el, ...rest);
    };
  });
  await openers.bean(page);
  await page.evaluate(() => { window.getComputedStyle = window.__get; });
  assert.equal(await isOpen(page, B), true, "the dialog opens");
  await page.waitForTimeout(100);
  assert.ok(await inFeature(page, B, (r) => r.querySelectorAll("button.prow").length) > 0, "and fills");
  await inFeature(page, B, (r) => r.querySelector("button.pclose").click());
  await page.waitForTimeout(100);
  assert.equal(await lockState(page), false, "let go");
  assert.equal(await locked(page), false);
  assert.deepEqual(errors, []);
  await ctx.close();
});

await scenario("closed from outside, a dialog opens again", async (browser) => {
  for (const kind of ["recipe", "bean", "profile", "menu"]) {
    const { page, ctx, errors } = await open(browser);
    const type = featureOf[kind];
    for (let i = 0; i < 2; i++) {
      await openers[kind](page);
      assert.equal(await isOpen(page, type), true, `${kind} opens (${i})`);
      await inFeature(page, type, (r) => r.querySelector("dialog[open]").close());
      await page.waitForTimeout(150);
      assert.equal(await lockState(page), false, `${kind}: free`);
    }
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});

// As Home Assistant hides a section or a card: it stays in the page.
const hide = (page, hidden) => page.evaluate(async (hidden) => {
  const box = document.getElementById("box");
  box.hidden = hidden;
  box.style.display = hidden ? "none" : "";
  await new Promise((r) => setTimeout(r, 150));
}, hidden);
// A click on the page would reach it: not inert behind an unseen dialog.
const reachable = (page) => page.evaluate(() => document.elementFromPoint(800, 350).id);

await scenario("a dialog of a hidden tile closes, the page is usable", async (browser) => {
  for (const kind of ["recipe", "bean", "profile", "rename", "remove", "menu"]) {
    const { page, ctx, errors } = await open(browser);
    const type = featureOf[kind];
    await openers[kind](page);
    assert.equal(await isOpen(page, type), true, kind);
    await hide(page, true);
    assert.equal(await isOpen(page, type), false, `${kind}: closed`);
    assert.equal(await lockState(page), false, `${kind}: free`);
    assert.equal(await reachable(page), "after", `${kind}: clickable`);
    const y = await scrollY(page);
    await wheel(page, 800, 350, 200);
    assert.ok(await scrollY(page) > y, `${kind}: scrolls`);
    await hide(page, false);
    await page.evaluate(() => window.scrollTo(0, 400));
    await openers[kind](page);
    assert.equal(await isOpen(page, type), true, `${kind}: opens again`);
    assert.equal(await lockState(page), true);
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});

await scenario("a dialog that is still seen stays; a sent call goes on", async (browser) => {
  const { page, ctx, errors } = await open(browser);
  await openers.bean(page);
  // Scrolled, resized, and a transition around the tile as of a section.
  await inFeature(page, B, (r) => { r.querySelector("dialog").scrollTop = 500; });
  await page.setViewportSize({ width: 390, height: 600 });
  await page.evaluate(async () => {
    const box = document.getElementById("box");
    const a = box.animate([{ opacity: 0, transform: "scale(0.9)" }, { opacity: 1, transform: "none" }], 120);
    await a.finished;
    await new Promise((r) => setTimeout(r, 100));
  });
  assert.equal(await isOpen(page, B), true);
  assert.equal(await lockState(page), true);
  // Deleting is on its way when the tile is hidden.
  await inFeature(page, B, (r) => r.querySelector("[data-action=bean-menu][data-id=b5]").click());
  await inFeature(page, B, (r) => r.querySelector("[data-action=bean-delete]").click());
  await page.waitForTimeout(100);
  await page.evaluate(() => { window.__m.holds.delete_bean = true; });
  await inFeature(page, B, (r) => r.querySelector("[data-action=bean-ok]").click());
  await page.waitForTimeout(100);
  await hide(page, true);
  await page.evaluate(() => window.__m.release());
  await page.waitForTimeout(100);
  await hide(page, false);
  assert.equal(await page.evaluate(() => window.__m.calls.filter((c) => c[1] === "delete_bean").length), 1);
  await openers.bean(page);
  assert.equal(await isOpen(page, B), true, "opens again");
  assert.equal(await inFeature(page, B, (r) => !!r.querySelector(".pform")), false, "with no form left");
  assert.deepEqual(errors, []);
  await ctx.close();
});

for (const b of Object.values(browsers)) await b.close();
console.log(`card scroll lock: ${scenarios} scenarios OK`);
