// A virtual clock for the hold-to-repeat tests: replaces setTimeout /
// clearTimeout until ``restore()``. Timers made before ``install()`` stay real.
export function fakeClock() {
  const real = { st: globalThis.setTimeout, ct: globalThis.clearTimeout };
  let now = 0;
  let id = 1000000;
  const queue = new Map();
  const clock = {
    get now() { return now; },
    pending: () => queue.size,
    install() {
      globalThis.setTimeout = (fn, ms = 0) => { queue.set(++id, { at: now + ms, fn }); return id; };
      globalThis.clearTimeout = (i) => { queue.delete(i); };
    },
    advance(ms) {
      const end = now + ms;
      for (;;) {
        let next = null;
        for (const [i, t] of queue) if (t.at <= end && (!next || t.at < next[1].at)) next = [i, t];
        if (!next) break;
        queue.delete(next[0]);
        now = next[1].at;
        next[1].fn();
      }
      now = end;
    },
    restore() {
      globalThis.setTimeout = real.st;
      globalThis.clearTimeout = real.ct;
    },
  };
  return clock;
}

// Window listeners for the tests (the hold ends on the window).
export function fakeWindow() {
  const list = [];
  globalThis.addEventListener = (type, fn) => list.push({ type, fn });
  globalThis.removeEventListener = (type, fn) => {
    const i = list.findIndex((l) => l.type === type && l.fn === fn);
    if (i >= 0) list.splice(i, 1);
  };
  return {
    list,
    fire: (type, ev = {}) => { for (const l of list.filter((x) => x.type === type)) l.fn(ev); },
  };
}
