// Node-only test of the hold-to-repeat helper (1.1.3b5, D420-D424): a tap is
// one step, holding repeats (400 ms, then 10/s, after 1.5 s 25/s) until the
// finger lets go; the press ends on up, cancel, moving away, hiding, a
// disconnect and at a limit; a redraw that replaces the button does not end
// it; the click that follows a pointer press is not a second step; a
// keyboard click is one step; no context menu on a stepper.
// Run: node tests/card_step_hold_test.mjs (also run by test_card.py)
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { fakeClock, fakeWindow } from "./step_hold_clock.mjs";

class FakeHTMLElement {
  constructor() { this.style = {}; }
  attachShadow() { this.shadowRoot = {}; return this.shadowRoot; }
}
const registry = new Map();
globalThis.HTMLElement = FakeHTMLElement;
globalThis.customElements = { get: (n) => registry.get(n), define: (n, c) => registry.set(n, c) };
globalThis.window = globalThis;
globalThis.navigator ??= { language: "en" };
globalThis.requestAnimationFrame = () => 1;
globalThis.cancelAnimationFrame = () => {};
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
console.info = () => {};
const win = fakeWindow();
const here = path.dirname(fileURLToPath(import.meta.url));
await import(path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js"));
const { StepHold, HOLD_DELAY_MS, HOLD_INTERVAL_MS, HOLD_FAST_AFTER_MS, HOLD_FAST_INTERVAL_MS } =
  customElements.get("coffee-assistant-brew-card").math;
let scenarios = 0;

// Named constants: the numbers of the decision.
assert.deepEqual([HOLD_DELAY_MS, HOLD_INTERVAL_MS, HOLD_FAST_AFTER_MS, HOLD_FAST_INTERVAL_MS], [400, 100, 1500, 40]);

// A fake root; one button "+" ({dataset: {step}}), steps counted.
function setup({ limit = Infinity } = {}) {
  const listeners = [];
  const root = {
    addEventListener: (type, fn) => listeners.push({ type, fn }),
    fire: (type, ev) => listeners.filter((l) => l.type === type).forEach((l) => l.fn(ev)),
  };
  const log = { steps: [], ends: 0, taps: 0 };
  const btn = { dataset: { step: "1" }, disabled: false, isConnected: true, addEventListener() {}, removeEventListener() {} };
  const hold = new StepHold();
  hold.bind(root, {
    match: (ev) => (ev.target === btn ? btn : null),
    begin: () => ({
      step: (repeating) => {
        if (log.steps.length >= limit) return false;
        log.steps.push(!!repeating);
        return true;
      },
      end: () => { log.ends++; },
    }),
  });
  const down = (extra = {}) => root.fire("pointerdown", { target: btn, button: 0, isPrimary: true, clientX: 10, clientY: 10, ...extra });
  const click = (extra = {}) => root.fire("click", { target: btn, stopPropagation() {}, ...extra });
  return { root, btn, hold, log, down, click };
}
const clock = fakeClock();
clock.install();

// 1. A tap: one step at the lift (not at the press), one end; the click
//    that follows is no second step.
{
  const { hold, log, down, click } = setup();
  down();
  clock.advance(150);
  assert.equal(log.steps.length, 0);
  win.fire("pointerup");
  assert.deepEqual(log.steps, [false]);
  assert.equal(log.ends, 1);
  click({ detail: 1 });
  assert.equal(log.steps.length, 1, "pointer click swallowed");
  assert.equal(hold.active, false);
  assert.equal(win.list.length, 0, "window listeners removed");
  clock.advance(600); // the click guard
  assert.equal(clock.pending(), 0);
  scenarios++;
}

// 2. Holding 1.2 s: steps at 400, 500 ... 1200 ms = 9; no tap step on the
//    lift; one end; the click is swallowed.
{
  const { log, down, click } = setup();
  down();
  clock.advance(1200);
  assert.equal(log.steps.length, 9);
  assert.ok(log.steps.every((r) => r === true));
  win.fire("pointerup");
  assert.equal(log.steps.length, 9, "no extra step on the lift");
  assert.equal(log.ends, 1);
  click({ detail: 1 });
  assert.equal(log.steps.length, 9);
  clock.advance(5000);
  assert.equal(log.steps.length, 9, "stopped");
  scenarios++;
}

// 3. Speed-up: 2 s = 12 steps up to 1.5 s (400..1500 every 100 ms), then
//    12 more every 40 ms (1540..1980).
{
  const { log, down } = setup();
  down();
  clock.advance(1500);
  assert.equal(log.steps.length, 12);
  clock.advance(500);
  assert.equal(log.steps.length, 24);
  win.fire("pointerup");
  assert.equal(log.ends, 1);
  scenarios++;
}

// 4. Cancel, the finger sliding away, the window blurring and the page
//    hiding end a hold (the shown value is kept: end is called); before the
//    first repeat they end a tap without a step.
{
  for (const [type, ev] of [["pointercancel", {}], ["blur", {}], ["pointermove", { clientX: 200, clientY: 10 }]]) {
    const h = setup();
    h.down();
    clock.advance(700); // 4 steps
    assert.equal(h.log.steps.length, 4);
    win.fire(type, ev);
    assert.equal(h.log.ends, 1, type);
    clock.advance(1000);
    assert.equal(h.log.steps.length, 4, `${type}: no more steps`);
    win.fire("pointerup"); // a finger still down lifts later
    clock.advance(600);
    assert.equal(win.list.length, 0);
    const t = setup();
    t.down();
    clock.advance(200);
    win.fire(type, ev);
    win.fire("pointerup");
    assert.deepEqual([t.log.steps.length, t.log.ends], [0, 0], `${type} before the first repeat: dropped`);
  }
  // A small move is no leave.
  const m = setup();
  m.down();
  win.fire("pointermove", { clientX: 15, clientY: 12 });
  clock.advance(1000);
  assert.ok(m.log.steps.length > 5);
  win.fire("pointerup");
  const docL = [];
  globalThis.document = {
    hidden: false,
    addEventListener: (t, fn) => docL.push({ t, fn }),
    removeEventListener: (t, fn) => { const i = docL.findIndex((l) => l.t === t && l.fn === fn); if (i >= 0) docL.splice(i, 1); },
  };
  const v = setup();
  v.down();
  clock.advance(500);
  document.hidden = true;
  docL.filter((l) => l.t === "visibilitychange").forEach((l) => l.fn());
  assert.equal(v.log.ends, 1);
  assert.equal(docL.length, 0, "document listener removed");
  delete globalThis.document;
  scenarios++;
}

// 5. A limit ends the hold by itself (step returns false), once, with end;
//    a press that cannot step at all steps nothing.
{
  const { log, down, hold } = setup({ limit: 3 });
  down();
  clock.advance(5000);
  assert.equal(log.steps.length, 3);
  assert.equal(log.ends, 1);
  assert.equal(hold.active, false);
  clock.advance(600);
  assert.equal(clock.pending(), 0, "no timer left");
  win.fire("pointerup"); // the late lift changes nothing
  assert.equal(log.ends, 1);
  assert.equal(win.list.length, 0);
  scenarios++;
}

// 6. A redraw that replaces the button does not end the hold, and the old
//    button's events (leave, lost capture) are ignored once it is gone.
{
  const h = setup();
  const handlers = {};
  h.btn.addEventListener = (type, fn) => { handlers[type] = fn; };
  h.down();
  clock.advance(700);
  h.btn.isConnected = false; // innerHTML replaced it
  handlers.pointerleave({ pointerType: "mouse" });
  handlers.lostpointercapture({});
  clock.advance(300);
  assert.equal(h.log.steps.length, 7);
  win.fire("pointerup"); // arrives on the window whatever the target
  assert.equal(h.log.ends, 1);
  // The pressed button itself: a mouse leaving ends the hold; a touch's
  // leave (after its lift) is nothing.
  const g = setup();
  const gh = {};
  g.btn.addEventListener = (type, fn) => { gh[type] = fn; };
  g.down();
  clock.advance(500);
  gh.pointerleave({ pointerType: "touch" });
  assert.equal(g.hold.active, true);
  gh.pointerleave({ pointerType: "mouse" });
  assert.equal(g.hold.active, false);
  assert.equal(g.log.ends, 1);
  scenarios++;
}

// 7. stop() (the card left the page): ends a hold with its end, drops the
//    timers; a second finger and the other mouse buttons start nothing.
win.fire("pointerup"); // the earlier scenario's finger lifts
clock.advance(600);
{
  const h = setup();
  h.down();
  clock.advance(600);
  h.down({ pointerId: 2, isPrimary: false });
  h.hold.stop();
  assert.equal(h.log.ends, 1);
  assert.equal(clock.pending(), 0, "stop() leaves no timer");
  assert.equal(win.list.length, 0);
  const r = setup();
  r.down({ button: 2 });
  r.down({ isPrimary: false });
  assert.equal(r.hold.active, false);
  r.btn.disabled = true;
  r.down();
  assert.equal(r.hold.active, false);
  scenarios++;
}

// 8. Keyboard / assistive click (no pointer press, detail 0): one step and
//    one end; the next pointer click is not mistaken for it. A click with
//    no lift seen ends a stuck press quietly; the context menu is blocked.
{
  const { log, click, root, btn, down, hold } = setup();
  click({ detail: 0 });
  assert.deepEqual([log.steps.length, log.ends], [1, 1]);
  click({}); // a synthetic click (no detail)
  assert.deepEqual([log.steps.length, log.ends], [2, 2]);
  down();
  clock.advance(100);
  click({}); // detail missing: a stuck press ends, one step
  assert.equal(hold.active, false);
  assert.deepEqual([log.steps.length, log.ends], [3, 3]);
  let prevented = 0;
  root.fire("contextmenu", { target: btn, preventDefault() { prevented++; } });
  root.fire("contextmenu", { target: {}, preventDefault() { prevented++; } });
  assert.equal(prevented, 1);
  scenarios++;
}

// 9. R2-1: a redraw removes the focused, pressed button: the browser fires
//    ``blur`` on that element, and a capture listener on the window sees it.
//    It must not end the press (nor lose the step in progress); only the
//    window's own blur does. Chromium focuses a button on click.
{
  const listeners = [];
  const root = {
    addEventListener: (type, fn) => listeners.push({ type, fn }),
    fire: (type, ev) => listeners.filter((l) => l.type === type).forEach((l) => l.fn(ev)),
  };
  const log = { steps: 0, ends: 0 };
  const btn = { dataset: {}, disabled: false, isConnected: true, addEventListener() {}, removeEventListener() {} };
  const hold = new StepHold();
  hold.bind(root, {
    match: (ev) => (ev.target === btn ? btn : null),
    // As the cards: each step redraws, which blurs the focused button.
    begin: () => ({
      step: () => { win.fire("blur", { target: btn }); log.steps++; return true; },
      end: () => { log.ends++; },
    }),
  });
  const down = () => root.fire("pointerdown", { target: btn, button: 0, isPrimary: true, pointerId: 1, clientX: 1, clientY: 1 });
  // A tap: the step, then its end (the send) - the blur on the way is nothing.
  down();
  win.fire("pointerup", { pointerId: 1 });
  assert.deepEqual([log.steps, log.ends], [1, 1], "tap: one step, one end");
  // A hold of 1.25 s: 9 steps although every step blurs.
  log.steps = log.ends = 0;
  down();
  clock.advance(1250);
  assert.equal(log.steps, 9);
  assert.equal(hold.active, true);
  win.fire("pointerup", { pointerId: 1 });
  assert.equal(log.ends, 1);
  // Another finger's pointer events do not end it.
  down();
  clock.advance(500);
  win.fire("pointerup", { pointerId: 2 });
  win.fire("pointercancel", { pointerId: 2 });
  assert.equal(hold.active, true);
  // The window losing focus does end it.
  win.fire("blur", { target: globalThis });
  assert.equal(hold.active, false);
  assert.equal(log.ends, 2);
  clock.advance(600);
  scenarios++;
}

// 10. R2-6: the claim on a press's click ends with the press: a click with
//    detail > 0 and no press of ours (the button was replaced, the press
//    cancelled) after the guard time is a real click and steps.
{
  const { log, down, click } = setup();
  down();
  clock.advance(100);
  win.fire("pointercancel"); // no click follows
  clock.advance(100);
  click({ detail: 1 }); // within the guard: still the cancelled press's
  assert.equal(log.steps.length, 0);
  down();
  clock.advance(100);
  win.fire("pointercancel");
  clock.advance(600);
  click({ detail: 1 }); // later: its own
  assert.deepEqual([log.steps.length, log.ends], [1, 1]);
  // A press's own click soon after the lift is swallowed, then a later
  // detail-click (no pointerdown seen) goes through.
  const t = setup();
  t.down();
  win.fire("pointerup");
  t.click({ detail: 1 });
  assert.equal(t.log.steps.length, 1);
  t.click({ detail: 1 });
  assert.equal(t.log.steps.length, 2, "no claim left");
  clock.advance(600);
  // A hold that ended by itself (a limit) long before the lift: the click of
  // that press comes after the lift, however late, and is still its own
  // (a tap on "-" at the minimum would else clear the value).
  const l = setup({ limit: 2 });
  l.down();
  clock.advance(3000);
  assert.equal(l.log.steps.length, 2);
  assert.equal(l.hold.active, false);
  win.fire("pointerup");
  l.click({ detail: 1 });
  assert.equal(l.log.steps.length, 2, "the click is swallowed");
  clock.advance(600);
  assert.equal(win.list.length, 0);
  scenarios++;
}

clock.restore();
console.log(`${scenarios} scenarios OK`);
