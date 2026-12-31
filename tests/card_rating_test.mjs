// Browser test (headless Chromium by Playwright) of the rating popover of the
// brew card and of what the card file hands the analysis panel: the card never
// changes its size, every field can be set, changed and cleared, a failed save
// keeps the input, a starting brew closes the popover without losing a note,
// brews load in pages, older backends still work, the brew view, the delete
// dialog. Run: node tests/card_rating_test.mjs (also run by test_card.py).
import assert from "node:assert/strict";
import { loadPlaywright } from "./pw_helper.mjs";
import { brews, mount, rects, settle } from "./card_shared_harness.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card rating: SKIP (Playwright not available)");
  process.exit(0);
}
let browser;
try {
  browser = await pw.chromium.launch({ headless: true });
} catch (err) {
  console.log(`card rating: SKIP (no Chromium: ${String(err).split("\n")[0]})`);
  process.exit(0);
}

let scenarios = 0;
async function scenario(name, opts, run) {
  const env = await mount(browser, opts);
  try {
    await run(env.page);
    assert.deepEqual(env.errors, [], `${name}: no console errors`);
  } catch (err) {
    console.log(`failed: ${name}`);
    throw err;
  }
  await env.ctx.close();
  scenarios++;
}

const rate = (page) => page.locator("coffee-assistant-brew-card button.rate");
const pop = (page) => page.locator("coffee-assistant-brew-card .ratepop-box");
const rating = (page) => page.locator("coffee-assistant-rating");
const open = async (page) => {
  await rate(page).click();
  await settle(page, 60);
};
const num = (page, v) => rating(page).locator(`.num[data-v="${v}"]`);
const taste = (page, k) => rating(page).locator(`.opt[data-taste="${k}"]`);
const sub = (page, key, v) => rating(page).locator(`.snr[data-sub="${key}"] .sn[data-v="${v}"]`);
const note = (page) => rating(page).locator("textarea");
const sent = (page) => page.evaluate(() => window.__mock.calls.filter((c) => c.type.endsWith("/brew_update")).map((c) => c.rating));
const stored = (page, id) => page.evaluate((id) => window.__mock.list.find((b) => b.id === id).rating, id);
const liveStart = (page) =>
  page.evaluate(() => window.__mock.live({ type: "live_start", brew_id: "live", points: [[0, 0, 0]], timer: 0, elapsed: 0, phase: "brewing", weight: 0, flow: 0, dose: 18, target: 36 }));

// ---- 1. the card's size: without ratings (older backend), with the button, open, with the scores open, closed again
for (const [width, expand] of [[1180, false], [1024, true], [768, false], [390, true], [390, false], [280, true]]) {
  for (const pourover of [false, true]) {
    const label = `size @${width} ${pourover ? "pour-over" : "espresso"} expand=${expand}`;
    const config = { expand_when_active: expand };
    let base;
    await scenario(`${label} (no ratings)`, { width, config, list: brews(3, { pourover, rating: false }) }, async (page) => {
      assert.equal(await rate(page).isVisible(), false, "no button without ratings");
      base = await rects(page);
    });
    const rated = brews(3, { pourover });
    rated[0].rating = { overall: 8, tastes: ["bitter", "umami"], note: "x" };
    for (const list of [brews(3, { pourover }), rated]) {
      await scenario(label, { width, config, list }, async (page) => {
        assert.equal(await rate(page).isVisible(), true);
        assert.deepEqual(await rects(page), base, "with the button");
        const hit = await rate(page).evaluate((b) => {
          const s = getComputedStyle(b, "::after");
          return b.getBoundingClientRect().height - parseFloat(s.top) - parseFloat(s.bottom);
        });
        assert.ok(hit >= 44, `44 px to hit (${hit})`);
        await open(page);
        assert.deepEqual(await rects(page), base, "popover open");
        await rating(page).locator(".tog").click();
        await settle(page, 60);
        assert.deepEqual(await rects(page), base, "scores open");
        const box = await pop(page).boundingBox();
        const vw = page.viewportSize().width;
        const vh = page.viewportSize().height;
        assert.ok(box.x >= 0 && box.x + box.width <= vw && box.y >= 0 && box.y + box.height <= vh, `inside the window ${JSON.stringify(box)}`);
        const widths = await rating(page).evaluate((r) => [...r.shadowRoot.querySelectorAll(".sn, .num, .opt")].map((b) => b.getBoundingClientRect()).map((q) => [q.width, q.height]));
        assert.ok(widths.every(([w]) => w >= 30), `scores at least 30 px wide (${Math.min(...widths.map((w) => w[0]))})`);
        await page.keyboard.press("Escape");
        assert.deepEqual(await rects(page), base, "closed again");
      });
    }
  }
}

// ---- 2. every field: set, change, clear; a third taste is locked
await scenario("fields", { list: brews(3) }, async (page) => {
  assert.equal(await rate(page).textContent(), "Rate");
  await open(page);
  assert.equal(await page.evaluate(() => window.__card.shadowRoot.activeElement?.tagName), "COFFEE-ASSISTANT-RATING", "focus goes in");
  await num(page, 7).click();
  await num(page, 8).click();
  assert.equal(await num(page, 8).getAttribute("aria-pressed"), "true");
  assert.equal(await rating(page).locator(".word").textContent(), "very high");
  await taste(page, "sweet").click();
  await taste(page, "sour").click();
  assert.equal(await taste(page, "bitter").isDisabled(), true, "third taste locked");
  await taste(page, "sour").click();
  assert.equal(await taste(page, "bitter").isDisabled(), false);
  await rating(page).locator(".tog").click();
  for (const key of ["flavor", "aftertaste", "acidity", "sweetness", "mouthfeel"]) {
    await sub(page, key, 3).click();
    await sub(page, key, 4).click();
    assert.equal(await sub(page, key, 4).getAttribute("aria-pressed"), "true");
    await sub(page, key, 4).click();
    assert.equal(await sub(page, key, 4).getAttribute("aria-pressed"), "false", "second tap clears");
    await sub(page, key, 6).click();
  }
  await note(page).fill("bright");
  await note(page).blur();
  await settle(page, 60);
  assert.deepEqual((({ overall, tastes, flavor, mouthfeel, note }) => ({ overall, tastes, flavor, mouthfeel, note }))(await stored(page, "b3")), { overall: 8, tastes: ["sweet"], flavor: 6, mouthfeel: 6, note: "bright" });
  assert.equal(await rate(page).textContent(), "8 · sweet");
  assert.match(await rate(page).getAttribute("aria-label"), /8 · sweet/);
  await num(page, 8).click();
  await taste(page, "sweet").click();
  for (const key of ["flavor", "aftertaste", "acidity", "sweetness", "mouthfeel"]) await sub(page, key, 6).click();
  await note(page).fill("");
  await note(page).blur();
  await settle(page, 60);
  assert.equal(await stored(page, "b3"), null, "everything cleared");
  assert.equal((await sent(page)).at(-1).note, null);
  assert.equal(await rate(page).textContent(), "Rate");
  // The link to the panel.
  assert.equal(await rating(page).locator("a.rate-link").getAttribute("href"), "/coffee-assistant/brew/b3?entry_id=e1");
});

// ---- 3. closing: Escape, a tap beside it, browsing; focus returns; Tab stays inside
await scenario("closing", { list: brews(3) }, async (page) => {
  const isOpen = () => pop(page).isVisible();
  const focused = () => page.evaluate(() => window.__card.shadowRoot.activeElement?.className);
  await open(page);
  for (let i = 0; i < 25; i++) {
    await page.keyboard.press("Tab");
    assert.ok(["COFFEE-ASSISTANT-RATING", "A"].includes(await page.evaluate(() => window.__card.shadowRoot.activeElement?.tagName)), `Tab ${i} stays inside`);
  }
  for (let i = 0; i < 25; i++) await page.keyboard.press("Shift+Tab");
  assert.ok(await page.evaluate(() => !!window.__card.shadowRoot.activeElement), "Shift+Tab stays inside");
  await page.keyboard.press("Escape");
  assert.equal(await isOpen(), false);
  assert.equal(await focused(), "rate", "focus back on the button");
  await page.keyboard.press("Enter");
  assert.equal(await isOpen(), true, "opens by keyboard");
  await page.mouse.click(5, page.viewportSize().height - 5);
  assert.equal(await isOpen(), false, "tap beside");
  await open(page);
  await page.evaluate(() => window.__card._navStep(1));
  await settle(page, 80);
  assert.equal(await isOpen(), false, "browsing closes");
  assert.equal(await page.locator("coffee-assistant-brew-card .pos").textContent(), "2 / 3");
});

// ---- 4. the popover is not cut and scrolls inside itself in a low window
await scenario("low window", { list: brews(3), height: 320, width: 390 }, async (page) => {
  await page.evaluate(() => {
    const box = document.getElementById("box");
    box.style.cssText += "overflow:hidden;height:200px";
  });
  await open(page);
  await rating(page).locator(".tog").click();
  await settle(page, 80);
  const s = await pop(page).evaluate((el) => ({ top: el.getBoundingClientRect().top, bottom: el.getBoundingClientRect().bottom, scroll: el.scrollHeight > el.clientHeight }));
  assert.ok(s.top >= 0 && s.bottom <= 320 && s.scroll, JSON.stringify(s));
  // It is on top, not clipped by the card's container.
  const hit = await pop(page).evaluate((el) => {
    const r = el.getBoundingClientRect();
    return window.__card.shadowRoot.elementFromPoint(r.left + 20, r.bottom - 20)?.getRootNode() !== document;
  });
  assert.ok(hit);
});

// ---- 5. a failed save is shown, the input stays, retry sends it
await scenario("save error", { list: brews(2) }, async (page) => {
  await open(page);
  await page.evaluate(() => window.__mock.fail("backend says no"));
  await num(page, 5).click();
  await rating(page).locator(".tog").click();
  await note(page).fill("keep me");
  await note(page).blur();
  await settle(page, 60);
  assert.match(await rating(page).locator(".error-text").textContent(), /backend says no/);
  assert.equal(await num(page, 5).getAttribute("aria-pressed"), "true");
  assert.equal(await note(page).inputValue(), "keep me");
  await page.keyboard.press("Escape");
  await open(page);
  assert.equal(await note(page).inputValue(), "keep me", "kept over closing");
  await page.evaluate(() => window.__mock.fail(null));
  await rating(page).locator(".retry").click();
  await settle(page, 60);
  assert.equal(await rating(page).locator(".error").isVisible(), false);
  assert.equal((await stored(page, "b2")).note, "keep me");
  assert.equal((await stored(page, "b2")).overall, 5);
});

// ---- 6. a brew starting closes the popover and keeps a started note; no button while it runs
for (const how of ["live", "ready", "pour"]) {
  await scenario(`brew starts (${how})`, { list: brews(2, { pourover: how === "pour" }) }, async (page) => {
    await open(page);
    await rating(page).locator(".tog").click();
    await note(page).fill("half a sente");
    if (how === "ready") await page.evaluate(() => window.__mock.live({ type: "live_ready", ready: true, dose: 18 }));
    else await liveStart(page);
    await settle(page, 100);
    assert.equal(await pop(page).isVisible(), false);
    assert.equal(await rate(page).isVisible(), false);
    assert.equal((await stored(page, "b2")).note, "half a sente");
  });
}

// ---- 7. a change from elsewhere shows up, but not over what is being typed
await scenario("elsewhere", { list: brews(2) }, async (page) => {
  await open(page);
  await rating(page).locator(".tog").click();
  await note(page).fill("typing");
  await page.evaluate(() => {
    window.__mock.list[0].rating = { overall: 3, tastes: ["salty"], note: "theirs" };
    window.__mock.changed({ kind: "updated", brew_id: "b2", row: null });
  });
  await settle(page, 150);
  assert.equal(await num(page, 3).getAttribute("aria-pressed"), "true");
  assert.equal(await note(page).inputValue(), "typing");
  assert.equal(await pop(page).isVisible(), true);
});

// ---- 8. brews in pages: n / total, older pages on browsing, only the window reloaded
await scenario("pages", { list: brews(100) }, async (page) => {
  const pos = () => page.locator("coffee-assistant-brew-card .pos").textContent();
  const lists = () => page.evaluate(() => window.__mock.calls.filter((c) => c.type.endsWith("/brews")).map((c) => [c.limit, c.before || null]));
  assert.equal(await pos(), "100 / 100");
  assert.deepEqual(await lists(), [[30, null]]);
  for (let i = 0; i < 40; i++) await page.evaluate(() => window.__card._step(1));
  await settle(page);
  assert.equal(await pos(), "60 / 100");
  assert.deepEqual((await lists()).slice(1), [[30, "b71"]]);
  // A change of an older, not loaded brew reloads nothing.
  await page.evaluate(() => window.__mock.changed({ kind: "updated", brew_id: "b1", row: null }));
  // Without ``change``: the loaded window only.
  await page.evaluate(() => window.__mock.changed(null));
  await settle(page);
  assert.deepEqual((await lists()).slice(2), [[50, null]]);
  assert.equal(await pos(), "60 / 100");
  // Deleted elsewhere (``row`` null): the list is one shorter.
  await page.evaluate(() => {
    window.__mock.list.splice(window.__mock.list.findIndex((b) => b.id === "b90"), 1);
    window.__mock.changed({ kind: "deleted", brew_id: "b90", row: null });
  });
  await settle(page);
  assert.equal(await pos(), "60 / 99");
});

// ---- 9. an older backend: no ratings, no paging
await scenario("older backend", { list: brews(40, { rating: false }), oldBackend: true }, async (page) => {
  assert.equal(await page.locator("coffee-assistant-brew-card .pos").textContent(), "40 / 40");
  assert.equal(await rate(page).isVisible(), false);
  await page.evaluate(() => window.__mock.changed(null));
  await settle(page);
  assert.equal(await page.locator("coffee-assistant-brew-card .pos").textContent(), "40 / 40");
});

// ---- 10. a shot stopped in its first phase names it (profile_phase_count)
for (const count of [3, undefined]) {
  const list = brews(1);
  list[0].throttle = { phases: [[0, 0, "Preinfusion", null], [28, 0, null, "end"]] };
  if (count) list[0].profile_phase_count = count;
  await scenario(`phase count ${count}`, { list }, async (page) => {
    const names = () => page.locator('coffee-assistant-brew-card [data-role="phase-name"]').count();
    assert.equal(await names(), count ? 1 : 0);
    await page.locator("coffee-assistant-brew-card button.replay").click();
    await settle(page, 700);
    assert.equal(await names(), count ? 1 : 0, "in the replay too");
  });
}

// ---- 11. the brew view: the card's parts for one brew, sub-lines replaced, the chart's geometry
for (const pourover of [false, true]) {
  await scenario(`brew view ${pourover ? "pour-over" : "espresso"}`, { list: brews(1, { pourover }), card: false, width: 390 }, async (page) => {
    const view = async () =>
      page.evaluate(async () => {
        const v = document.createElement("coffee-assistant-brew-view");
        window.__events = [];
        v.addEventListener("coffee-brew-view-layout", (ev) => window.__events.push(ev.detail));
        v.config = { chart_height: 300 };
        v.hass = window.__mock.hass;
        v.maxPressure = 9;
        window.__geo0 = v.geometry;
        v.brew = window.__mock.list[0];
        document.getElementById("box").appendChild(v);
        window.__view = v;
      });
    await view();
    await settle(page);
    const q = (s) => page.locator(`coffee-assistant-brew-view ${s}`);
    assert.equal(await page.evaluate(() => window.__geo0), null);
    assert.equal(await q(".head-row").isVisible(), false);
    assert.equal(await q(".chart svg").isVisible(), true);
    assert.equal(await q(".stats .stat").count(), pourover ? 4 : 5);
    const ev = await page.evaluate(() => window.__events);
    assert.equal(ev.length, 1, `one layout event ${JSON.stringify(ev)}`);
    assert.deepEqual(await page.evaluate(() => window.__view.geometry), ev[0]);
    assert.equal(ev[0].width, 390);
    assert.equal(ev[0].tMin, 0);
    assert.ok(ev[0].tMax >= 30 && ev[0].padLeft > 0 && ev[0].padRight > 0);
    const own = await q(".stats .stat-note").nth(1).textContent();
    const long = "target 36.0 g · set 1:2 · median 28.4 s of the same shots, <b>and more</b>";
    await page.evaluate((long) => (window.__view.notes = { dose: "set 18.0 g", yield: long, ratio: long, time: long, pressure: long }), long);
    await settle(page, 80);
    assert.equal(await q(".stats .stat-note").nth(1).textContent(), long, "plain text");
    const fits = await q(".stats").evaluate((el) => [...el.children].every((t) => t.scrollWidth <= t.clientWidth + 1) && el.scrollWidth <= el.clientWidth + 1);
    assert.ok(fits, "long sub-lines stay inside their tiles");
    await page.evaluate(() => (window.__view.notes = {}));
    assert.equal(await q(".stats .stat-note").nth(1).textContent(), own, "the card's own again");
    assert.equal((await page.evaluate(() => window.__events)).length, 1, "no event without a change");
    await page.evaluate(() => (document.getElementById("box").style.width = "300px"));
    await settle(page);
    assert.equal((await page.evaluate(() => window.__events)).at(-1).width, 300);
    const h = (await q("").boundingBox()).height;
    await page.evaluate(() => (window.__view.brew = null));
    assert.equal((await q("").boundingBox()).height, h, "loading keeps the height");
  });
}

// ---- 12. the brew view reports the time of its hover readout; the card does not
await scenario("hover", { list: brews(2), width: 600 }, async (page) => {
  await page.evaluate(() => {
    window.__times = [];
    document.addEventListener("coffee-brew-view-hover", (ev) => window.__times.push(ev.detail.t));
  });
  const times = () => page.evaluate(() => window.__times);
  const over = async (selector, f) => {
    const b = await page.locator(`${selector} .chart`).boundingBox();
    await page.mouse.move(b.x + b.width * f, b.y + b.height / 2);
    await settle(page, 60);
  };
  await over("coffee-assistant-brew-card", 0.5);
  assert.deepEqual(await times(), [], "nothing from the card");
  await page.mouse.move(1, 1);
  await page.evaluate(() => {
    window.__card.remove();
    const v = document.createElement("coffee-assistant-brew-view");
    v.config = { chart_height: 300 };
    v.hass = window.__mock.hass;
    v.brew = window.__mock.list[0];
    document.getElementById("box").appendChild(v);
    window.__view = v;
  });
  await settle(page);
  assert.deepEqual(await times(), [], "nothing before a readout");
  await over("coffee-assistant-brew-view", 0.5);
  await over("coffee-assistant-brew-view", 0.5005);
  let t = await times();
  assert.equal(t.length, 1, `once for one time ${t}`);
  const geo = await page.evaluate(() => window.__view.geometry);
  assert.ok(t[0] > geo.tMin && t[0] < geo.tMax);
  await page.mouse.move(1, 1);
  await settle(page, 60);
  assert.equal((await times()).at(-1), null, "pointer leaves");
  // Touch: the same events the readout itself follows.
  const touch = (type, ...at) =>
    page.evaluate(([type, at]) => {
      const el = window.__view.shadowRoot.querySelector(".chart");
      const r = el.getBoundingClientRect();
      for (const f of at) el.dispatchEvent(new PointerEvent(type, { pointerType: "touch", clientX: r.left + r.width * f, clientY: r.top + 20 }));
    }, [type, at]);
  // (Both moves in one task, so in one frame.)
  await touch("pointermove", 0.3, 0.6);
  await settle(page, 60);
  t = await times();
  assert.equal(t.length, 3, `two moves in one frame, one event ${t}`);
  await touch("pointerleave", 0.6);
  await settle(page, 60);
  assert.equal((await times()).at(-1), null);
  for (const next of ["window.__mock.list[1]", "null"]) {
    await over("coffee-assistant-brew-view", 0.7);
    assert.notEqual((await times()).at(-1), null);
    await page.evaluate((next) => (window.__view.brew = eval(next)), next);
    await settle(page, 60);
    assert.equal((await times()).at(-1), null, `brew replaced by ${next}`);
    await page.mouse.move(1, 1);
  }
});

// ---- 13. the delete dialog, and the shared helpers
await scenario("delete dialog", { list: brews(2), card: false }, async (page) => {
  await page.evaluate(() => {
    const d = document.createElement("coffee-assistant-delete-dialog");
    d.hass = window.__mock.hass;
    d.target = { entry_id: "e1" };
    window.__done = [];
    d.addEventListener("coffee-brew-deleted", (ev) => window.__done.push(ev.detail.brew_id));
    d.addEventListener("coffee-delete-closed", () => window.__done.push("closed"));
    document.body.appendChild(d);
    window.__d = d;
    d.show({ id: "b2", start: window.__mock.list[0].start, learned: true });
  });
  const q = (s) => page.locator(`coffee-assistant-delete-dialog ${s}`);
  assert.match(await q(".confirm-text").textContent(), /auto-stop learning/);
  await page.keyboard.press("Escape");
  assert.equal(await q(".confirm").isVisible(), false);
  await page.evaluate(() => {
    window.__mock.fail("busy");
    window.__d.show({ id: "b2", start: window.__mock.list[0].start });
  });
  await q(".confirm-ok").click();
  assert.equal(await q(".confirm-error").textContent(), "busy");
  await page.evaluate(() => window.__mock.fail(null));
  await q(".confirm-ok").click();
  assert.deepEqual(await page.evaluate(() => window.__done), ["closed", "b2", "closed"]);
  const shared = await page.evaluate(() => {
    const ca = customElements.get("coffee-assistant-brew-card").shared;
    const hass = window.__mock.hass;
    return [ca.fmt.ratio(hass, 2.43), ca.fmt.mmss(172), ca.fmt.target(hass, 40, "profile"), ca.fmt.number(hass, null, 1), ca.t(hass, "dose")];
  });
  assert.deepEqual(shared, ["1:2.43", "2:52", "target 40.0 g (profile)", "–", "Dose"]);
});

await browser.close();
console.log(`card rating: ${scenarios} scenarios OK`);
