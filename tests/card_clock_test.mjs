// The espresso chart counts from the pump start (S7): axis, curves, phase and
// stop marks, target, pump band, hover readout, tiles and the live view. The
// stored times (0 = timer start) are converted once: everything sits at
// stored + relay_offset on the labelled axis.
import assert from "node:assert/strict";
import { loadPlaywright, makePage } from "./pw_helper.mjs";
import { OFF, STOP, stored, liveMessages, mountStored, mountIdle, readClock } from "./card_clock_helper.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card clock: skipped (no Playwright)");
  process.exit(0);
}
const browser = await pw.chromium.launch();
let failed = 0;
let count = 0;
async function scenario(name, fn) {
  count++;
  let page = null;
  try {
    await fn((p) => (page = p));
    assert.deepEqual(page ? page.errors : [], [], "no page errors");
  } catch (err) {
    failed++;
    console.log(`  - ${name}: ${err.message.split("\n").slice(0, 6).join(" | ")}`);
  } finally {
    if (page) await page.ctx.close();
  }
}
const near = (a, b, what) => assert.ok(Math.abs(a - b) <= 0.6, `${what}: ${a} != ${b}`);

await scenario("stored: every time sits on the shown clock", async (use) => {
  const m = use(await mountStored(browser, stored()));
  const r = await readClock(m.page);
  assert.equal(r.ticks[0].s, "0s");
  near(r.ticks[0].x, r.padLeft, "the axis starts at the pump start");
  near(r.stop, r.x(STOP + OFF), "stop mark");
  near(r.pressureEnd, r.x(STOP + OFF), "pressure line ends at the stop");
  near(r.flowStart, r.x(OFF), "the curve starts when the timer starts");
  near(r.phaseLines[0], r.x(9), "phase mark at its time from the pump start");
  near(r.pumpStart, r.x(0), "pump power from the pump start");
  near(r.target, r.x(31.2), "target shot time");
  assert.equal(r.tiles.time, "35.3s");
});

await scenario("hover reads the shown clock", async (use) => {
  const m = use(await mountStored(browser, stored()));
  const r = await readClock(m.page);
  const box = await m.page.locator(".chart svg").boundingBox();
  // The pointer at shown 10.6 s is over the sample stored at 10 s.
  await m.page.mouse.move(box.x + r.x(10.6), box.y + 40);
  await m.page.clock.runFor(100);
  const text = await m.page.locator(".legend .readout").textContent();
  assert.ok(text.startsWith("10.6 s"), text);
  const cross = await m.page.evaluate(() => Number(window.__card.shadowRoot.querySelector('[data-layer="hover"] line').getAttribute("x1")));
  near(cross, r.x(10.6), "readout line");
});

await scenario("a lost pressure sensor is named on the shown clock", async (use) => {
  const b = stored();
  b.pressure = b.pressure.filter((p) => p[0] <= 20);
  b.pressure_lost = 20;
  const m = use(await mountStored(browser, b));
  assert.ok((await m.page.locator(".stats .lost").textContent()).includes("20.6 s"));
});

await scenario("a pump start a fraction after the timer: no empty interval, no sample before 0", async (use) => {
  const m = use(await mountStored(browser, stored({ offset: -0.13 })));
  const r = await readClock(m.page);
  near(r.ticks[0].x, r.padLeft, "axis starts at 0");
  near(r.stop, r.x(STOP - 0.13), "stop mark");
  near(r.plotClipLeft, r.padLeft - 1, "what lies before the start is cut");
});

await scenario("a pump start seconds after the timer keeps the earlier curve", async (use) => {
  const m = use(await mountStored(browser, stored({ offset: -3 })));
  const r = await readClock(m.page);
  assert.equal(r.ticks[0].s, "0s");
  near(r.ticks[0].x, r.x(0), "0 s");
  assert.ok(r.x(0) > r.padLeft + 5, "the axis starts before 0");
  near(r.flowStart, r.padLeft, "the curve from its first sample");
});

await scenario("without a pump offset the clock is the timer's", async (use) => {
  const m = use(await mountStored(browser, stored({ offset: null })));
  const r = await readClock(m.page);
  near(r.flowStart, r.x(0), "curve");
  near(r.stop, r.x(STOP), "stop mark");
  assert.equal(r.tiles.time, "34.7s");
});

await scenario("live: tile, axis and stop mark on one clock, no step when the brew is stored", async (use) => {
  const m = use(await mountIdle(browser));
  const msgs = liveMessages();
  let lastElapsed = 0;
  for (const [wait, msg] of msgs.during) {
    await m.page.clock.runFor(wait);
    await m.page.evaluate((msg) => window.__card._onLive(msg), msg);
    lastElapsed = msg.elapsed ?? lastElapsed;
    await m.page.clock.runFor(20);
    const tile = await m.page.evaluate(() => window.__card.shadowRoot.querySelector(".stat .value").textContent);
    const want = (msg.cut ?? lastElapsed) + OFF;
    const got = parseFloat(tile);
    assert.ok(got >= want - 0.11 && got <= want + 1.01, `tile ${tile} at elapsed ${lastElapsed}`);
    assert.equal(await m.page.evaluate(() => window.__card._geo.shown.off), OFF, "the line never moves to another clock");
  }
  await m.page.clock.runFor(1500);
  const before = await readClock(m.page);
  assert.equal(before.tiles.time, "35.3s", "the live tile at the cut");
  near(before.stop, before.x(STOP + OFF), "live stop mark");
  near(before.flowStart, before.x(OFF), "live line start");
  await m.page.evaluate((msg) => window.__card._onLive(msg), msgs.end);
  await m.page.clock.runFor(2000);
  const after = await readClock(m.page);
  assert.equal(after.tiles.time, "35.3s", "the stored tile");
  near(after.stop, after.x(STOP + OFF), "stored stop mark");
  near(after.flowStart, after.x(OFF), "stored line start");
});

for (const at of [0, 3, 20]) {
  await scenario(`live: aborted after ${at} messages`, async (use) => {
    const m = use(await mountIdle(browser));
    const msgs = liveMessages();
    await m.page.evaluate((msg) => window.__card._onLive(msg), msgs.during[0][1]);
    for (const [wait, msg] of msgs.during.slice(1, at + 1)) {
      await m.page.clock.runFor(wait);
      await m.page.evaluate((msg) => window.__card._onLive(msg), msg);
    }
    await m.page.evaluate(() => window.__card._onLive({ type: "live_end", reason: "discarded" }));
    await m.page.clock.runFor(2000);
    assert.equal(await m.page.evaluate(() => !!window.__card._live), false);
  });
}

// The line end trails the time tile by the card's release delay (about half a
// second; in a live brew less). That lag is the line's easing and must not
// depend on the pump offset: an offset missing or added twice would show here.
const lineEnd = (p, id) =>
  p.evaluate((id) => {
    const root = window[id].shadowRoot;
    const svg = root.querySelector(".chart svg");
    const ticks = [...svg.querySelectorAll('[data-role="time-tick"]')].map((t) => ({ x: +t.getAttribute("x"), v: +t.getAttribute("data-v") })).sort((a, b) => a.v - b.v);
    const a = ticks[0];
    const b = ticks[ticks.length - 1];
    const per = (b.x - a.x) / (b.v - a.v);
    const at = (sel) => {
      const e = [...svg.querySelectorAll(sel)].find((c) => c.getAttribute("display") !== "none" && !c.closest('[data-layer="out"],[data-layer="ghost"],[data-layer="exit"]'));
      return e ? a.v + (Number(e.getAttribute("cx")) - a.x) / per : null;
    };
    const tile = [...root.querySelectorAll(".stats .stat")].find((s) => s.querySelector(".label").textContent === "Time");
    return { tile: tile ? parseFloat(tile.querySelector(".value").textContent) : null, flow: at('circle[r="4"]'), press: at('circle[r="3.5"]:not([data-role="pump-dot"])'), pump: at('[data-role="pump-dot"]') };
  }, id);

function checkGaps(rows, offset, what) {
  for (const key of ["flow", "press", "pump"]) {
    const gaps = rows.filter((r) => r[key] != null && r.tile > 4 && r.tile < STOP + offset - 0.2).map((r) => r.tile - r[key]).sort((x, y) => x - y);
    assert.ok(gaps.length > 40, `${what} ${key}: ${gaps.length} samples`);
    assert.ok(gaps[0] > 0 && gaps[gaps.length - 1] <= 0.75, `${what} ${key}: line end behind the tile by ${gaps[0].toFixed(2)} to ${gaps[gaps.length - 1].toFixed(2)} s`);
  }
}

for (const offset of [0, OFF, 3, -2]) {
  await scenario(`offset ${offset}: card replay, line end against the time tile`, async (use) => {
    const m = use(await mountStored(browser, stored({ offset })));
    await m.page.evaluate(() => window.__card._els.replay.click());
    const rows = [];
    for (let i = 0; i < 230; i++) {
      await m.page.clock.runFor(200);
      if (!(await m.page.evaluate(() => !!window.__card._live))) break;
      rows.push(await lineEnd(m.page, "__card"));
    }
    checkGaps(rows, offset, "replay");
  });

  await scenario(`offset ${offset}: live, line end against the time tile`, async (use) => {
    const m = use(await mountIdle(browser));
    const rows = [];
    for (const [wait, msg] of liveMessages(offset).during) {
      await m.page.clock.runFor(wait);
      await m.page.evaluate((msg) => window.__card._onLive(msg), msg);
      await m.page.clock.runFor(20);
      rows.push(await lineEnd(m.page, "__card"));
    }
    checkGaps(rows, offset, "live");
  });
}

await browser.close();
if (failed) {
  console.log(`card clock: ${failed} of ${count} failed`);
  process.exit(1);
}
console.log(`card clock: ${count} scenarios OK`);
