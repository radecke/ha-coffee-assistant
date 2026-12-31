// A saved rating leaves the card still: chart, tiles, legend and navigation are
// not written again and nothing animates, only the rate button changes. Real
// changes of the stored brew are still drawn. Chromium (ENGINE=webkit).
import assert from "node:assert/strict";
import fs from "node:fs";
import { loadPlaywright, makePage } from "./pw_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("skip - no Playwright");
  process.exit(0);
}
const browser = await pw[process.env.ENGINE || "chromium"].launch();
const fixtures = JSON.parse(fs.readFileSync(new URL("./fixtures/panel_contract.json", import.meta.url)));
const brewOf = (scenario) => Object.values(fixtures[scenario].brews)[0];
const only = process.argv[2];

// ``order``: the answer of brew_update and the event of subscribe_brews.
// ``count``: stored brews, newest first ("b3", "b2", "b1": dose 13, 12, 11 g).
async function mount(brew, { order = "event-first", config = {}, delay = 100, count = 1 } = {}) {
  const m = await makePage(browser, 600);
  await m.page.evaluate(({ brew, order, config, delay, count }) => {
    const db = window.__db = { brew: { ...structuredClone(brew), rating: null }, newer: null, older: [], delay, rated: [], deleted: [] };
    if (count > 1) {
      const nth = (n) => ({ ...structuredClone(brew), id: `b${n}`, dose: 10 + n, rating: null, profile: brew.profile.map((p) => [p[0], p[1] * (1 + n / 5), ...p.slice(2)]) });
      db.brew = nth(count);
      for (let n = count - 1; n > 0; n--) db.older.push(nth(n));
    }
    const summary = (b) => {
      const s = structuredClone(b);
      delete s.profile; delete s.pressure; delete s.pours;
      if (s.throttle) { delete s.throttle.power; delete s.throttle.power_measured; }
      s.points = b.profile.length;
      return s;
    };
    const all = () => [db.newer, db.brew, ...db.older].filter((b) => b && !db.deleted.includes(b.id));
    let onBrews;
    window.__event = (change) => onBrews(change ? { change } : {});
    const hass = {
      language: "de", locale: { language: "de" }, states: {}, entities: {},
      connection: {
        subscribeMessage: async (cb, msg) => {
          if (msg.type.endsWith("subscribe_brews")) onBrews = cb;
          // (nothing moves on the card before it knows the live state)
          else setTimeout(() => cb({ type: "live_ready", ready: false }), 50);
          return () => {};
        },
        addEventListener() {}, removeEventListener() {},
      },
      callService: async (domain, service, data) => {
        db.deleted.push(data.brew_id);
        window.__event({ kind: "deleted", brew_id: data.brew_id });
      },
      callWS: async (msg) => {
        const type = msg.type.split("/")[1];
        if (type === "brew_update") {
          const stored = all().find((b) => b.id === msg.brew_id);
          db.rated.push(msg.brew_id);
          Object.assign(stored, { rating: { ...(stored.rating || {}), ...msg.rating }, rated_at: Date.now() / 1000 });
          const row = summary(stored);
          const event = () => window.__event({ kind: "updated", brew_id: stored.id });
          if (order === "event-first") event();
          else setTimeout(event, 40);
          return { row };
        }
        // (the answer is what the backend held when it was asked)
        const answer = type === "brews" ? { brews: all().map(summary), total: all().length, pressure: { max_pressure: 9 } }
          : type === "brew" ? { brew: structuredClone(all().find((b) => b.id === msg.brew_id)) } : {};
        await new Promise((r) => setTimeout(r, (type === "brew" && db.brewDelay) || db.delay));
        // (as the backend does for a brew that is gone)
        if (type === "brew" && !answer.brew) throw { code: "not_found", message: "Unknown brew" };
        return answer;
      },
    };
    const card = document.createElement("coffee-assistant-brew-card");
    card.setConfig(config);
    card.hass = hass;
    document.getElementById("box").appendChild(card);
    // As in Home Assistant: a new hass object at every state change anywhere.
    setInterval(() => { card.hass = { ...hass }; }, 40);
    window.__card = card;
  }, { brew, order, config, delay, count });
  await m.page.waitForTimeout(1500);
  return m;
}

// Counts what is written outside the rate button and its popover, and what animates there.
const watch = (page) => page.evaluate(() => {
  const root = window.__card.shadowRoot;
  const rating = (n) => !!(n.nodeType === 1 ? n : n.parentElement)?.closest(".ratepop, .rate");
  window.__seen?.disconnect();
  window.__writes = [];
  window.__anims = [];
  window.__seen = new MutationObserver((list) => {
    for (const r of list) {
      const el = r.target.nodeType === 1 ? r.target : r.target.parentElement;
      if (!rating(r.target)) window.__writes.push(`${el.tagName}.${el.getAttribute("class") || ""}${r.attributeName ? "@" + r.attributeName : ""}`);
    }
  });
  window.__seen.observe(root, { subtree: true, childList: true, attributes: true, characterData: true });
  if (window.__frame) cancelAnimationFrame(window.__frame);
  const frame = () => {
    for (const a of root.getAnimations()) if (!rating(a.effect.target)) window.__anims.push(a.effect.target.tagName);
    window.__frame = requestAnimationFrame(frame);
  };
  frame();
});
const still = async (page, what) => {
  const got = await page.evaluate(() => ({ writes: [...new Set(window.__writes)], count: window.__writes.length, anims: window.__anims.length }));
  assert.deepEqual(got, { writes: [], count: 0, anims: 0 }, what);
};
const button = (page) => page.evaluate(() => window.__card.shadowRoot.querySelector(".rate").textContent.trim());
const chart = (page) => page.evaluate(() => window.__card.shadowRoot.querySelector(".chart").innerHTML);

async function test(name, fn) {
  if (only && !name.includes(only)) return;
  const open = [];
  try {
    await fn(async (...args) => { const m = await mount(...args); open.push(m); return m; });
    for (const m of open) assert.deepEqual(m.errors, [], "page errors");
    console.log("ok -", name);
  } catch (err) {
    console.log("FAIL -", name);
    console.log(String(err.message || err).slice(0, 700));
    process.exitCode = 1;
  }
  for (const m of open) await m.ctx.close();
}

for (const [method, scenario] of [["espresso", "pressure"], ["pour-over", "pourover"]]) {
  for (const order of ["event-first", "answer-first"]) {
    for (const expand of [true, false]) {
      await test(`${method}, ${order}, expand_when_active ${expand}: every save of the popover`, async (open) => {
        const { page } = await open(brewOf(scenario), { order, config: { expand_when_active: expand } });
        await page.locator("coffee-assistant-brew-card .rate").click();
        await page.waitForTimeout(600);
        const rating = (sel) => page.locator(`coffee-assistant-rating ${sel}`).first();
        const steps = [
          ["score", () => rating('.num[data-v="6"]').click(), /6/],
          ["taste", () => rating(".opt").click(), /·/],
          ["single score", async () => { await rating(".tog").click(); await rating('.sn[data-v="7"]').click(); }, /6/],
          ["note", async () => { await rating("textarea").fill("Note"); await rating("textarea").blur(); }, /6/],
        ];
        for (const [what, act, text] of steps) {
          const stored = await page.evaluate(() => JSON.stringify(window.__db.brew.rating));
          await watch(page);
          await act();
          await page.waitForTimeout(900);
          assert.notEqual(await page.evaluate(() => JSON.stringify(window.__db.brew.rating)), stored, `${what} was saved`);
          await still(page, what);
          assert.match(await button(page), text, `${what}: rate button`);
        }
      });
    }
  }

  await test(`${method}: a rating or "not evaluated" from another view`, async (open) => {
    const { page } = await open(brewOf(scenario));
    for (const change of [{ rating: { overall: 8 } }, { excluded: true }, { learned: true }]) {
      await watch(page);
      await page.evaluate((change) => {
        Object.assign(window.__db.brew, change, { rated_at: Date.now() / 1000 });
        window.__event({ kind: "updated", brew_id: window.__db.brew.id });
      }, change);
      await page.waitForTimeout(500);
      await still(page, Object.keys(change)[0]);
    }
    assert.match(await button(page), /8/, "rate button");
    // learned flags and added metrics come without a change
    await watch(page);
    await page.evaluate(() => window.__event(null));
    await page.waitForTimeout(500);
    await still(page, "event without a change");
  });

  await test(`${method}: a render while the brew is read again keeps the curves`, async (open) => {
    const { page } = await open(brewOf(scenario), { config: { expand_when_active: true } });
    const before = await chart(page);
    await watch(page);
    const during = await page.evaluate(async () => {
      window.__db.delay = 200;
      window.__db.brew.rating = { overall: 3 };
      window.__event({ kind: "updated", brew_id: window.__db.brew.id });
      await new Promise((r) => setTimeout(r, 350)); // the list is here, the brew is not
      return window.__card.shadowRoot.querySelector(".chart").innerHTML;
    });
    await page.waitForTimeout(600);
    await page.waitForTimeout(600);
    assert.equal(await page.evaluate(() => window.__anims.length), 0, "nothing animates");
    assert.equal(during, before, "drawn while the brew is on its way");
    assert.equal(await chart(page), before);
  });

  await test(`${method}: a rating during a replay`, async (open) => {
    const { page } = await open(brewOf(scenario));
    await page.evaluate(() => window.__card._els.replay.click());
    await page.waitForTimeout(1200);
    const run = () => page.evaluate(() => { const c = window.__card, l = c._preplay || (c._live && c._live.replay ? c._live : null); if (!l) return null; window.__run ||= new WeakMap(); if (!window.__run.has(l)) window.__run.set(l, Math.random()); return { id: window.__run.get(l) }; });
    const at = await run();
    assert.ok(at, "replaying");
    await page.evaluate(() => {
      window.__db.brew.rating = { overall: 4 };
      window.__event({ kind: "updated", brew_id: window.__db.brew.id });
    });
    await page.waitForTimeout(700);
    const later = await run();
    assert.ok(later, "still replaying");
    assert.equal(later.id, at.id, "not started again");
  });

  await test(`${method}: real changes are still drawn`, async (open) => {
    const { page } = await open(brewOf(scenario));
    const update = async (fn, arg) => {
      await watch(page);
      await page.evaluate(([src, arg]) => {
        new Function("brew", "arg", src)(window.__db.brew, arg);
        window.__event({ kind: "updated", brew_id: window.__db.brew.id });
      }, [fn, arg]);
      await page.waitForTimeout(1500);
    };
    const stats = () => page.evaluate(() => window.__card.shadowRoot.querySelector(".stats").textContent);
    let was = await chart(page);
    await update("brew.profile = brew.profile.map((p) => [p[0], p[1] * 1.5, ...p.slice(2)])");
    assert.notEqual(await chart(page), was, "changed curves");
    was = await stats();
    await update("brew.dose = arg", 21.7);
    assert.notEqual(await stats(), was, "changed values");
    // continued: longer curves
    was = await chart(page);
    await update("const last = brew.profile.at(-1); brew.profile = [...brew.profile, [last[0] + 8, last[1] + 9, 1]]; brew.duration += 8");
    assert.notEqual(await chart(page), was, "continued brew");
    // a new brew, then deleted again
    was = await chart(page);
    await page.evaluate(() => {
      const next = structuredClone(window.__db.brew);
      next.id = "newer";
      next.dose = 12.3;
      next.profile = next.profile.map((p) => [p[0], p[1] / 2, ...p.slice(2)]);
      window.__db.newer = next;
      window.__event({ kind: "added", brew_id: "newer" });
    });
    await page.waitForTimeout(1500);
    assert.notEqual(await chart(page), was, "new brew");
    assert.match(await stats(), /12,3/);
    await page.evaluate(() => {
      window.__db.newer = null;
      window.__event({ kind: "deleted", brew_id: "newer" });
    });
    await page.waitForTimeout(1500);
    assert.doesNotMatch(await stats(), /12,3/, "deleted brew");
  });
}

// A step while a change is still being read: what is shown is what is rated,
// deleted and replayed, at once and afterwards.
const shown = (page) => page.evaluate(() => {
  const dose = window.__card.shadowRoot.querySelector(".stats").textContent.match(/(1[123]),0/);
  return dose ? `b${dose[1] - 10}` : null;
});
const acted = (page) => page.evaluate(() => window.__card._brews[window.__card._index].id);
const older = (page) => page.evaluate(() => window.__card._els.prev.click());
const STEPPED = {
  "after a rating": async (page) => {
    await page.locator("coffee-assistant-brew-card .rate").click();
    await page.waitForTimeout(400);
    await page.locator('coffee-assistant-rating .num[data-v="6"]').first().click();
    await page.keyboard.press("Escape");
  },
  "after a change from elsewhere": (page) => page.evaluate(() => window.__event({ kind: "updated", brew_id: "b3" })),
};
for (const [name, change] of Object.entries(STEPPED)) {
  for (const gap of [0, 200, 450]) {
    await test(`a step ${gap} ms ${name}: the shown brew is the rated one`, async (open) => {
      const { page } = await open(brewOf("pressure"), { count: 3, delay: 300 });
      await change(page);
      await page.waitForTimeout(gap);
      await older(page);
      await page.waitForTimeout(100);
      // (while the list and the brew are on their way)
      for (let i = 0; i < 6; i++) {
        assert.equal(await acted(page), await shown(page), `shown and acted on, ${i * 150} ms after the step`);
        await page.waitForTimeout(150);
      }
      await page.waitForTimeout(600);
      assert.equal(await shown(page), "b2", "the step stands");
      await page.locator("coffee-assistant-brew-card .rate").click();
      await page.waitForTimeout(400);
      await page.locator('coffee-assistant-rating .num[data-v="9"]').first().click();
      await page.waitForTimeout(900);
      assert.equal(await page.evaluate(() => window.__db.rated.at(-1)), "b2");
      assert.equal(await shown(page), "b2");
    });
  }

  await test(`a step ${name}: delete takes the shown brew`, async (open) => {
    const { page } = await open(brewOf("pressure"), { count: 3, delay: 300 });
    await change(page);
    await older(page);
    await page.waitForTimeout(1500);
    await page.evaluate(() => window.__card._els.del.click());
    await page.waitForTimeout(400);
    await page.evaluate(() => window.__card._els.confirmOk.click());
    await page.waitForTimeout(1500);
    assert.deepEqual(await page.evaluate(() => window.__db.deleted), ["b2"]);
    assert.equal(await acted(page), await shown(page));
  });

  await test(`a step ${name}: replay plays the shown brew`, async (open) => {
    const { page } = await open(brewOf("pressure"), { count: 3, delay: 300 });
    await change(page);
    await older(page);
    await page.waitForTimeout(1500);
    assert.equal(await shown(page), "b2");
    await page.evaluate(() => window.__card._els.replay.click());
    await page.waitForTimeout(500);
    assert.equal(await page.evaluate(() => window.__card._live?.fixedId), "b2");
  });
}

await test("a new brew while its curves are on their way: the shown brew is the rated one", async (open) => {
  const { page } = await open(brewOf("pressure"), { count: 2, delay: 300 });
  await page.evaluate(() => {
    const next = { ...structuredClone(window.__db.brew), id: "b3", dose: 13 };
    window.__db.newer = next;
    window.__event({ kind: "added", brew_id: "b3" });
  });
  for (let i = 0; i < 8; i++) {
    await page.waitForTimeout(100);
    assert.equal(await acted(page), await shown(page), `${(i + 1) * 100} ms after it`);
  }
  assert.equal(await shown(page), "b3");
});

for (const after of [50, 150]) {
  await test(`a new brew rated ${after} ms after it, while it is loading: the rating is shown`, async (open) => {
    const { page } = await open(brewOf("pressure"), { count: 2 });
    await page.evaluate(async (after) => {
      window.__db.newer = { ...structuredClone(window.__db.brew), id: "b3", dose: 13 };
      window.__event({ kind: "added", brew_id: "b3" });
      await new Promise((r) => setTimeout(r, after));
      window.__db.newer.rating = { overall: 7 };
      window.__event({ kind: "updated", brew_id: "b3" });
    }, after);
    await page.waitForTimeout(1200);
    assert.equal(await shown(page), "b3");
    assert.match(await button(page), /7/);
  });
}

await test("another brew changes while the shown one is read again: its new curves are drawn", async (open) => {
  const { page } = await open(brewOf("pressure"), { count: 3 });
  const was = await chart(page);
  await page.evaluate(async () => {
    // the list answers long before the brew: the second change overtakes the
    // first load while its brew is on the way, and is done before it
    Object.assign(window.__db, { delay: 50, brewDelay: 300 });
    window.__db.brew.profile = window.__db.brew.profile.map((p) => [p[0], p[1] * 1.6, ...p.slice(2)]);
    window.__event({ kind: "updated", brew_id: "b3" });
    await new Promise((r) => setTimeout(r, 120)); // the brew is on its way
    window.__db.older[1].rating = { overall: 5 };
    window.__event({ kind: "updated", brew_id: "b1" });
  });
  await page.waitForTimeout(1500);
  const now = await chart(page);
  assert.notEqual(now, was, "the changed curves");
  await page.evaluate(() => window.__card._render());
  await page.waitForTimeout(600);
  assert.equal(await chart(page), now, "nothing was left to draw");
});

await test("the last brew deleted elsewhere: the empty card, no error", async (open) => {
  const { page } = await open(brewOf("pressure"));
  await page.evaluate(() => {
    window.__db.deleted.push(window.__db.brew.id);
    window.__event({ kind: "deleted", brew_id: window.__db.brew.id });
  });
  await page.waitForTimeout(1200);
  const card = await page.evaluate(() => ({ error: window.__card._error, brews: window.__card._brews?.length }));
  assert.deepEqual(card, { error: null, brews: 0 });
});

await browser.close();
