// Browser test (Playwright; Chromium and WebKit) of the espresso brew card's
// motion system, on the real brew of 2026-12-13, in every hardware stage and
// with expand_when_active on and off:
//   a  stored -> Prepare brew          b  ready -> brew start
//   c  brew end -> morph, hold, collapse (provisional -> detail swap inside)
//   d  replay start                    e  replay end (natural, and the Stop button)
//   interruptions: Prepare on -> off at nine moments (0 ... 1500 ms at 0.25x); replay start -> stop
// Per scenario, in every frame of the slowed motion (Card.motion.scale = 4,
// the mockup's 0.25x): 0 pops (opacity step > 0.3), 0 jumps of HTML pieces
// (> 14 px), of axis labels and of the chart scales (> 6 %), 0 console errors,
// tick labels on the flow grid, time labels and marks exact. The same with
// reduced motion (only opacity animates; the axes snap under a crossfade).
// After each transition settles, the card equals a freshly mounted card in
// that state. Then a real-time pass (scale 1) counts frames >= 50 ms.
//
// The animations run on a driver that sets WAAPI to the fake clock (see
// motion_harness.mjs); waiting is on the fake clock only.
// Run: node tests/card_motion_test.mjs   (skips without Playwright)
//   MOTION_QUICK=1     stage 1 and 4 only, no reduced-motion runs of stage 2/3
//   MOTION_BROWSERS=chromium,webkit
//   MOTION_FULL=1      the full matrix (every combination; ~960 runs, ~25 min); the gate runs the pairwise matrix
//   MOTION_PLAN=1      print the run counts per scenario (pairwise / full) and exit
// The gate matrix is pairwise: per scenario, every PAIR of values of layout, hardware stage, expand_when_active,
// reduced motion and browser occurs in at least one run (hardware stage x layout: over the scenarios of a family, not
// in each one). Time sweeps (the Prepare cancel at nine moments) run in one configuration, the other
// configurations of that scenario use the representative moment (cancel 800 ms).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadPlaywright } from "./pw_helper.mjs";
import { openMotion, pairwise, analyse, tickChecks, effectiveOpacity, POP, JUMP_PX, SCALE_JUMP, ORIGIN_PX, ORIGIN_SWITCH_PX } from "./motion_harness.mjs";

const pw = loadPlaywright();
if (!pw) {
  console.log("card motion: SKIP (Playwright not available)");
  process.exit(0);
}
const here = path.dirname(fileURLToPath(import.meta.url));
const REAL = JSON.parse(fs.readFileSync(path.join(here, "fixtures/brew_espresso_2026-12-13.json"), "utf8"));
const POUR = JSON.parse(fs.readFileSync(path.join(here, "fixtures/pourover_replay_stored_2026-12-02.json"), "utf8")).brew;
const SCALE = 4;
const QUICK = !!process.env.MOTION_QUICK;
const WANT = (process.env.MOTION_BROWSERS || "chromium,webkit").split(",");
// ---- layouts -----------------------------------------------------------
// full: the slot is as wide as the expanded layer (the card morphs in place).
// The others: a phone viewport (the slot is the full width), and a slot of 360
// and 768 px in a 1180 px viewport (a dashboard column: the layer is wider than the slot).
const LAYOUTS = {
  full: { width: 1180, height: 820, slot: 0 },
  phone390: { width: 390, height: 844, slot: 0 },
  slot360: { width: 1180, height: 820, slot: 360 },
  slot768: { width: 1180, height: 820, slot: 768 },
};
const open = (browser, o) => openMotion({ browser, scale: SCALE, pour: POUR, ...LAYOUTS[o.layout || "full"], ...o });

// ---- the real brew in the four hardware stages -------------------------
function real(stage) {
  const b = structuredClone(REAL);
  const th = b.throttle;
  if (stage === 1) {
    th.pump = false;
    th.mode = "observe";
    delete th.power;
    delete th.power_measured;
    delete b.pressure;
    delete b.max_pressure;
  } else if (stage === 2) {
    th.pump = true;
    delete th.power_measured;
    delete b.pressure;
    delete b.max_pressure;
  } else if (stage === 3) {
    th.pump = true;
    delete th.power_measured;
  } else {
    assert.ok(Array.isArray(th.power_measured) && th.power_measured.length, "stage 4 has the measured power");
  }
  return b;
}

// ---- results -----------------------------------------------------------
let groups = 0;
const failures = []; // { run, check, detail }
const counts = {}; // browser -> { groups, failed }
function check(run, name, ok, detail) {
  groups++;
  const pb = (counts[run.split(" ")[0]] ||= { groups: 0, failed: 0 });
  pb.groups++;
  if (!ok) pb.failed++;
  if (!ok) failures.push({ run, check: name, detail: typeof detail === "function" ? detail() : detail });
}

// ---- fingerprint of a card's end state and its pixels ------------------
function fingerprint(live) {
  const mh = window.__mh;
  const c = mh.card;
  const r = c.shadowRoot;
  const norm = (t) => (t || "").replace(/\s+/g, " ").trim();
  const inLayer = (el) => !!el.closest(".m-layer");
  // What a person sees of a piece: nothing when it is not rendered (its stale
  // classes and text are then of no interest), else look and text.
  const look = (el) => {
    if (!el) return null;
    if (!el.getClientRects().length) return { hidden: true };
    const cs = getComputedStyle(el);
    const b = el.getBoundingClientRect();
    const o = c.getBoundingClientRect();
    const q = (v) => Math.round(v * 100) / 100;
    return { rect: [q(b.left - o.left), q(b.top - o.top), q(b.width), q(b.height)], cls: [...el.classList].sort().join(" "), o: cs.opacity, tr: cs.transform, fi: cs.filter, text: norm(el.textContent) };
  };
  const one = (sel) => look([...r.querySelectorAll(sel)].find((e) => !inLayer(e)));
  const fp = {};
  for (const s of [".badge", ".nav", ".recipe-chip", ".brew-switch", ".when", ".detail", ".note", ".title-text", ".basic-hint", ".message", ".legend"]) fp[s] = one(s);
  const ch = [...r.querySelectorAll(".chart")].find((e) => !inLayer(e));
  fp.chart = ch ? { ...look(ch), text: "", svgs: ch.querySelectorAll("svg").length, kids: ch.children.length } : null;
  fp.navButtons = [...r.querySelectorAll(".nav button")].filter((e) => !inLayer(e)).map((e) => ({ k: e.className, ...look(e) }));
  fp.stats = [...r.querySelectorAll(".stat")].filter((e) => !inLayer(e)).map((e) => {
    const l = look(e);
    // (A live card's numbers run with its clock; its labels are compared.)
    if (live && l.text) l.text = l.text.replace(/[\d.:]+/g, "#");
    return l;
  });
  fp.legend = [...r.querySelectorAll(".legend .key")].filter((e) => !inLayer(e)).map(look);
  // (The espresso chart or the pour-over chart: their parts are named alike.)
  const es = c._es || c._pc;
  const E = (es && es.els) || {};
  const d = (k) => (E[k] && E[k].getAttribute ? E[k].getAttribute("d") : null);
  fp.kind = c._chartKind;
  fp.paths = live ? null : { flow: d("flow"), weight: d("weight"), trend: d("trend"), press: d("press"), pumpLine: d("pumpLine"), area: d("area"), ramp: d("ramp") };
  fp.frame = es && es.svg ? [...es.svg.querySelectorAll('[data-layer="frame"] text')].map((t) => `${t.getAttribute("data-role") || ""}:${t.getAttribute("x")},${t.getAttribute("y")}:${t.textContent}:${t.getAttribute("opacity") || ""}`).sort() : null;
  fp.plotText = c._pc && c._pc.svg ? [...c._pc.svg.querySelectorAll('[data-layer="plot"] text')].map((t) => `${t.getAttribute("data-role") || ""}:${t.getAttribute("x")},${t.getAttribute("y")}:${t.textContent}`).sort() : null;
  // (The phase marks / pour numbers: after a transition settles they are those of a fresh card.)
  const svgOf = es && es.svg;
  fp.phaseMarks = svgOf ? [...svgOf.querySelectorAll('[data-role^="phase-"]')].map((n) => `${n.getAttribute("data-role")}:${n.getAttribute("x") || n.getAttribute("x1") || n.getAttribute("cx")},${n.getAttribute("y") || n.getAttribute("y1") || n.getAttribute("cy")}:${n.textContent}`) : null;
  fp.bands = c._pc && c._pc.svg ? [...c._pc.svg.querySelectorAll('[data-role="band"]')].map((t) => `${t.getAttribute("data-pour")}:${t.getAttribute("x")},${t.getAttribute("y")},${t.getAttribute("width")},${t.getAttribute("height")}`) : null;
  fp.layers = es && es.svg ? ["ghost", "exit", "out", "copy"].map((k) => es.svg.querySelectorAll(`[data-layer="${k}"]`).length) : null;
  fp.copies = { mLayer: r.querySelectorAll(".m-layer > *").length, haCards: r.querySelectorAll("ha-card").length };
  fp.state = { x: c._xPhase, expanded: !!c._expanded, live: !!c._live, ready: !!c._ready, chartH: c._chartH };
  const sh = c._geo && c._geo.shown;
  fp.shown = sh ? { t0: +(sh.tMin || 0).toFixed(6), t: +sh.tMax.toFixed(6), f: +sh.fMax.toFixed(6), w: +sh.wMax.toFixed(6), h: +sh.chartH.toFixed(3) } : null;
  return fp;
}

function diffFp(a, b, pre = "") {
  const out = [];
  if (a && b && typeof a === "object" && typeof b === "object") {
    for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) out.push(...diffFp(a[k], b[k], pre + "." + k));
  } else if (typeof a === "number" && typeof b === "number" && Math.abs(a - b) <= 0.05) {
    // (Layout positions differ by hundredths of a pixel between two layouts in WebKit.)
  } else if (JSON.stringify(a) !== JSON.stringify(b)) {
    const f = (v) => String(JSON.stringify(v)).slice(0, 90);
    out.push(`${pre}: ${f(a)} vs ${f(b)}`);
  }
  return out;
}

// The chart area as pixels; null when the card is in the expanded layer.
// (The chart, not the header: Chromium rasterises the rim of the Start brew
// pill differently from one fresh mount to the next, by up to 17 pixels.)
async function shoot(M) {
  const box = await M.ev(() => {
    const c = window.__mh.card;
    if (c._expanded) return null;
    const r = c.shadowRoot.querySelector(".chart").getBoundingClientRect();
    return { x: Math.floor(r.left), y: Math.floor(r.top), width: Math.ceil(r.width), height: Math.ceil(r.height) };
  });
  if (!box) return null;
  // Repaint the chart first: under CPU load Chromium sometimes keeps tile
  // content of an earlier frame (50-60 antialiased edge pixels, <= 30/255 off)
  // although DOM, styles and animations are identical (proven by a dump of both
  // pages); hiding the chart for two frames rasterises it from the current DOM.
  await M.ev(() => {
    const ch = window.__mh.card.shadowRoot.querySelector(".chart");
    // (display: none, not visibility: the chart's layers are dropped, and WebKit makes them anew.)
    ch.style.display = "none";
    void ch.offsetHeight;
  });
  await M.step(2);
  await M.ev(() => {
    window.__mh.card.shadowRoot.querySelector(".chart").style.display = "";
  });
  await M.step(3);
  return (await M.page.screenshot({ clip: box })).toString("base64");
}

// Differing pixels of two PNGs (base64), counted in the page.
async function pixelDiff(M, a, b) {
  return M.ev(
    async ({ a, b }) => {
      const load = async (s) => {
        const bytes = Uint8Array.from(atob(s), (ch) => ch.charCodeAt(0));
        const bmp = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
        const cv = document.createElement("canvas");
        cv.width = bmp.width;
        cv.height = bmp.height;
        const cx = cv.getContext("2d");
        cx.drawImage(bmp, 0, 0);
        return { w: bmp.width, h: bmp.height, d: cx.getImageData(0, 0, bmp.width, bmp.height).data };
      };
      const A = await load(a);
      const B = await load(b);
      if (A.w !== B.w || A.h !== B.h) return { size: [A.w, A.h, B.w, B.h] };
      let n = 0;
      let x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1;
      for (let i = 0; i < A.d.length; i += 4) {
        if (A.d[i] !== B.d[i] || A.d[i + 1] !== B.d[i + 1] || A.d[i + 2] !== B.d[i + 2] || A.d[i + 3] !== B.d[i + 3]) {
          n++;
          const p = i / 4;
          const x = p % A.w;
          const y = Math.floor(p / A.w);
          x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y);
        }
      }
      return { n, box: n ? [x0, y0, x1, y1] : null };
    },
    { a, b }
  );
}

// ---- scenarios ---------------------------------------------------------
// run(M) sets the start state up, starts the probe, plays the transition and
// returns { from } (the sample before the trigger). ``end``: the fresh state
// the settled card must equal (null: none); ``pixels``: compare the card area.
const probeFrom = async (M) => (await M.ev(() => window.__mh.probe.samples.length)) - 1;
// (60 frames after the last animation: the reduced crossfade is 150 ms x scale 4 = 38 frames, and the tick fades are not WAAPI.)
// Probe on, two idle frames, then the trigger: the sample before it is the baseline.
async function armed(M, opts, trigger) {
  await M.startProbe(opts);
  await M.step(2);
  const from = await probeFrom(M);
  await trigger();
  return from;
}
const finish = async (M) => {
  await M.until(() => !window.__mh.busy(), null, 3000);
  await M.step(Number(process.env.MOTION_EXTRA || 60));
  await M.until(() => !window.__mh.busy(), null, 3000);
};

// Prepare brew on, then off ``ms`` fake ms later (the stored curve must never be
// seen off its final scale; nothing pops or jumps whenever the cancel comes).
function cancelAfter(ms) {
  return {
    label: `a-cancel Prepare on -> off after ${ms / SCALE} ms (x${SCALE}: ${ms} ms)`,
    end: "stored",
    pixels: true,
    cancel: true,
    async run(M) {
      await M.mount("stored");
      const from = await armed(M, { curves: true }, () => M.ev(() => window.__mh.setSwitch(true)));
      await M.stepMs(ms);
      const cancelAt = await probeFrom(M);
      await M.ev(() => window.__mh.setSwitch(false));
      await M.stepMs(250);
      await finish(M);
      return { from, cancelAt };
    },
  };
}
// The cancel moments (fake ms at 0.25x; the Prepare expand lasts about 1.4 s): before, during and after its parts.
const CANCEL_AT = [0, 40, 80, 160, 240, 400, 600, 800, 1500];

const SCENARIOS = {
  a: {
    label: "a stored -> Prepare brew",
    end: "ready",
    async run(M) {
      await M.mount("stored");
      const from = await armed(M, {}, () => M.ev(() => window.__mh.setSwitch(true)));
      await M.stepMs(250);
      await finish(M);
      return { from };
    },
  },
  // The rating popover is open when the brew is prepared: it closes, the card moves as in "a".
  rate: {
    label: "rating popover open -> Prepare brew",
    end: "ready",
    only: { stages: [1], layouts: ["full"], reduced: false },
    brew: (stage) => ({ ...real(stage), rating: null }),
    async run(M) {
      await M.mount("stored");
      await M.ev(() => window.__mh.card.shadowRoot.querySelector("button.rate").click());
      const from = await armed(M, {}, () => M.ev(() => window.__mh.setSwitch(true)));
      await M.stepMs(250);
      await finish(M);
      const open = await M.ev(() => window.__mh.card.shadowRoot.querySelector(".ratepop").classList.contains("on"));
      if (open) throw new Error("the rating popover stayed open");
      return { from };
    },
  },
  // A slow espresso brew (the real one 1.3x longer, no pressure sensor): its flow stays below the first flow range, the
  // weight and flow ranges grow together - the grid (flow, weight) is one decision per moment, every frame on its lines and inside the plot.
  slow: {
    label: "slow live brew (x1.3, no pressure sensor)",
    end: null,
    only: { stages: [1], layouts: ["full"], reduced: false },
    brew: (stage) => stretched(real(stage), 1.3),
    async run(M) {
      await M.mount("ready");
      const from = await armed(M, {}, () => M.ev(() => window.__mh.startStream(0)));
      // The grid decision of every moment: the flow target is exactly n intervals of a nice step, the weight axis (on the same
      // lines) reaches the weight so far, the flow range reaches the running flow peak.
      const grid = [];
      for (let i = 0; i < 1600 && (await M.ev(() => !!window.__mh.stream)); i++) {
        await M.step(4);
        grid.push(
          await M.ev(() => {
            const c = window.__mh.card;
            const m = customElements.get("coffee-assistant-brew-card").math;
            const la = c._liveAxes;
            if (!la) return null;
            const now = c._liveNow();
            // (The grid the chart draws: the one decided with the axes; a card that decides none draws the one of its flow target.)
            const grid = la.grid || m.sharedGrid(la.f.target, 3, la.w.target, null);
            const n = grid.fAxis.ticks.length - 1;
            return { n, fT: la.f.target, again: m.gridAxis(la.f.target, 0, n).max, wTop: la.f.target / grid.wAxis.ratio, w: now.weight, ticks: n };
          })
        );
      }
      await M.until(() => !window.__mh.stream, null, 6000, 4);
      await M.until(() => window.__mh.liveDone() && window.__mh.loaded() && !window.__mh.busy(), null, 4000);
      await finish(M);
      return { from, grid: grid.filter(Boolean) };
    },
  },
  b: {
    label: "b ready -> brew start",
    end: "live",
    async run(M) {
      await M.mount("ready");
      const from = await armed(M, {}, () => M.ev(() => window.__mh.startStream(0)));
      await M.stepMs(5000);
      // The live view stays; the feed stops so the end state can be compared.
      const liveT = await M.ev(() => {
        const st = window.__mh.stream && window.__mh.stream.st;
        window.__mh.stop();
        return st ? st.t : null;
      });
      await M.until(() => !window.__mh.busy(), null, 3000);
      await M.step(120);
      return { from, liveT };
    },
  },
  c: {
    label: "c brew end -> morph, hold, collapse",
    end: "stored-new",
    pixels: true,
    async run(M) {
      await M.mount("live@37");
      await M.ev(() => window.__mh.stop());
      const from = await armed(M, {}, () => M.ev(() => window.__mh.startStream(37)));
      await M.until(() => !window.__mh.stream, null, 2000);
      // The brew's end, then the provisional -> detail swap, hold and collapse.
      await M.until(() => window.__mh.liveDone() && window.__mh.loaded() && !window.__mh.busy(), null, 4000);
      await finish(M);
      return { from };
    },
  },
  d: {
    label: "d replay start",
    end: null,
    async run(M) {
      await M.mount("stored-new");
      const before = await M.ev(() => {
        const g = window.__mh.card._geo;
        return g ? { shown: { ...g.shown }, target: { ...g.target } } : null;
      });
      const from = await armed(M, {}, () => M.ev(() => window.__mh.clickReplay()));
      await M.stepMs(3500);
      await M.until(() => !window.__mh.busy(), null, 3000);
      return { from, before };
    },
  },
  eNatural: {
    label: "e replay end (natural)",
    end: "stored-new",
    pixels: true,
    async run(M) {
      await M.mount("stored-new");
      await M.ev(() => window.__mh.clickReplay());
      await M.stepMs(700);
      await M.ev(() => window.__mh.replaySeek(33.2));
      await M.stepMs(200);
      const from = await armed(M, {}, async () => {});
      await M.until(() => window.__mh.replayDone(), null, 3000);
      await finish(M);
      return { from, replayEnd: true };
    },
  },
  eStop: {
    label: "e replay end (Stop button)",
    end: "stored-new",
    pixels: true,
    async run(M) {
      await M.mount("stored-new");
      await M.ev(() => window.__mh.clickReplay());
      await M.stepMs(700);
      await M.ev(() => window.__mh.replaySeek(16));
      await M.stepMs(300);
      const from = await armed(M, {}, () => M.ev(() => window.__mh.clickReplay()));
      await M.stepMs(250);
      await finish(M);
      return { from, replayEnd: true };
    },
  },
  // The cancel at 800 ms (the mockup's check); the others below sweep the moment (CANCEL_AT).
  cancel: cancelAfter(200 * SCALE),
  flip: {
    label: "d-flip replay start -> stop",
    end: "stored-new",
    pixels: true,
    async run(M) {
      await M.mount("stored-new");
      const from = await armed(M, {}, () => M.ev(() => window.__mh.clickReplay()));
      await M.stepMs(150 * SCALE);
      await M.ev(() => window.__mh.clickReplay());
      await M.stepMs(250);
      await finish(M);
      return { from };
    },
  },
};
for (const ms of CANCEL_AT) if (ms !== 200 * SCALE) SCENARIOS[`cancel${ms}`] = cancelAfter(ms);
// A real brew stretched in time (the same shape, slower: the flow lower by the same factor).
function stretched(b, k) {
  const o = structuredClone(b);
  o.profile = o.profile.map(([t, w, f, ...r]) => [t * k, w, f / k, ...r]);
  if (o.pressure) o.pressure = o.pressure.map(([t, v]) => [t * k, v]);
  o.duration *= k;
  if (o.throttle) {
    delete o.throttle.power;
    delete o.throttle.power_measured;
    o.throttle.pump = false;
  }
  return o;
}
const SWEEP = (k) => /^cancel\d+$/.test(k);

// ---- fresh cards (end-state references) --------------------------------
const freshCache = new Map();
const openRefs = [];
function fresh(browser, key, stage, expand, reduced, withPixels, layout) {
  const id = [browser.browserType().name(), key, stage, expand, reduced, layout].join("|");
  if (!freshCache.has(id)) {
    freshCache.set(
      id,
      (async () => {
        const M = await open(browser, { brew: real(stage), expand, reduced, layout });
        try {
          // "live": the brew after a number of ticks; the others: the state itself.
          const m = /^live(\d+)$/.exec(key);
          await M.mount(m ? `live@${m[1]}` : key);
          await M.step(120);
          await M.until(() => !window.__mh.busy(), null, 3000);
          const fp = await M.ev(fingerprint, /^live/.test(key));
          // (A pixel reference keeps its page open, for a second look on a mismatch.)
          if (withPixels) openRefs.push(M);
          return { fp, png: withPixels ? await shoot(M) : null, M: withPixels ? M : null, errors: M.errors.slice() };
        } finally {
          if (!withPixels) await M.close();
        }
      })()
    );
  }
  return freshCache.get(id);
}

const runName = (bname, key, stage, expand, reduced, layout = "full") => `${bname}${layout === "full" ? "" : " " + layout} stage${stage} expand=${expand ? "on" : "off"}${reduced ? " reduced" : ""} ${key}`;

// ---- one run -----------------------------------------------------------
async function runOne(bname, browser, key, stage, expand, reduced, layout = "full") {
  const sc = SCENARIOS[key];
  const run = runName(bname, key, stage, expand, reduced, layout);
  let M;
  try {
    M = await open(browser, { brew: sc.brew ? sc.brew(stage) : real(stage), expand, reduced, layout });
  } catch (err) {
    check(run, "opens", false, String(err.message).split("\n")[0]);
    return;
  }
  try {
    const res = await sc.run(M);
    const out = await M.stopProbe();
    const samples = out.samples;
    check(run, "probe ran without error", !out.err && samples.length > 10, out.err || `${samples.length} samples`);
    // (A stream's new phase shows at once with its line: see analyse.)
    const a = analyse(samples, Math.max(0, res.from), samples[0] ? samples[0].t : 0, { phaseComes: key === "slow" || key === "live" || key === "grow" || key === "b" || key === "c" });
    const tk = tickChecks(samples, Math.max(0, res.from));
    const show = (list, n = 3) => JSON.stringify(list.slice(0, n)) + (list.length > n ? ` (+${list.length - n} more)` : "");
    check(run, `0 pops (opacity step > ${POP})`, a.pops.length === 0, () => `${a.pops.length}: ${show(a.pops)}`);
    check(run, "0 console / page errors", M.errors.length === 0, () => show(M.errors));
    check(run, "tick labels on the flow grid (pressure, weight)", tk.pressureOff < 1e-6 && tk.weightOff < 1e-6, `pressure ${tk.pressureOff} weight ${tk.weightOff}`);
    check(run, "time labels exact, marks at the label's x and opacity", tk.timeBad.length === 0 && tk.markBad.length === 0, () => show([...tk.timeBad, ...tk.markBad]));
    check(run, "time labels were seen", tk.timeLabels > 0, "none");
    if (res.grid) {
      const badG = res.grid.filter((g) => Math.abs(g.again - g.fT) > 1e-9 || g.ticks !== g.n || g.wTop < g.w - 1e-9);
      check(run, "live grid: one decision per moment (n intervals of the flow target, weight range reaches the weight)", res.grid.length > 50 && badG.length === 0, () => `${res.grid.length} moments, ${badG.length} off: ${show(badG)}`);
    }
    check(run, "0 chart pieces outside the chart box, no curve, dot, band or zone outside the plot", a.bounds.length === 0, () => `${a.bounds.length}: ${show(a.bounds)}`);
    check(run, `0 pieces that fade in more than ${ORIGIN_PX} px from where their fade-in ends`, a.crawl.length === 0, () => `${a.crawl.length}: ${show(a.crawl)}`);
    if (!reduced) {
      check(run, `0 position jumps (> ${JUMP_PX} px)`, a.pos.length === 0, () => `${a.pos.length}: ${show(a.pos)}`);
      check(run, "0 axis-label jumps", a.axis.length === 0, () => `${a.axis.length}: ${show(a.axis)}`);
      check(run, `0 scale jumps (> ${SCALE_JUMP * 100} %)`, a.scale.length === 0, () => `${a.scale.length}: ${show(a.scale)}`);
    } else {
      // Reduced motion: only opacity animates; the scales snap (no glide).
      const bad = out.anims.filter((x) => x.props.some((p) => p !== "opacity"));
      check(run, "reduced: only opacity animations", bad.length === 0, () => `${bad.length}: ${show(bad.map((x) => `${x.tag}.${x.cls} ${x.props}`))}`);
      const off = samples.filter((s) => s.shown && s.target && ["tMax", "fMax", "wMax", "chartH", "ratio", "wRatio", "band", "padRight"].some((k) => Math.abs(s.shown[k] - s.target[k]) > 1e-6 * Math.max(1, Math.abs(s.target[k]))));
      check(run, "reduced: scales snap (drawn scale = target in every frame)", off.length === 0, () => `${off.length} frames, first ${JSON.stringify(off[0] && { shown: off[0].shown, target: off[0].target })}`);
    }

    // ---- specific assertions
    const after = samples.slice(Math.max(0, res.from));
    if (key === "d") {
      const rep = after.filter((s) => s.mode === "replay" && s.shown);
      check(run, "replay start: replay ran", rep.length > 20, `${rep.length} replay frames`);
      // The stored axes stay: the drawn scales never move during the replay start ...
      const sk = ["tMax", "fMax", "wMax", "ratio", "wRatio"];
      const movedS = res.before ? rep.filter((s) => sk.some((k) => Math.abs(s.shown[k] - res.before.shown[k]) > 0.01)) : rep;
      check(run, "replay start: stored axes unchanged (card._geo.shown)", !!res.before && movedS.length === 0, () => (res.before ? `${movedS.length} frames, e.g. ${JSON.stringify(sk.map((k) => [k, res.before.shown[k], movedS[0].shown[k]]).filter((x) => Math.abs(x[1] - x[2]) > 0.01))}` : "the card has no _geo"));
      // ... and so does everything else of the geometry (the pump band, the right padding, the height).
      const tk = sk.concat(["band", "padRight"], expand ? [] : ["chartH"]);
      const movedT = res.before ? rep.filter((s) => tk.some((k) => Math.abs(s.target[k] - res.before.target[k]) > 1e-6)) : rep;
      check(run, "replay start: target geometry unchanged (pump band stays)", !!res.before && movedT.length === 0, () => {
        if (!res.before) return "the card has no _geo";
        const bands = rep.map((s) => s.shown.band);
        return `${movedT.length} frames, first ${JSON.stringify(tk.map((k) => [k, res.before.target[k], movedT[0].target[k]]).filter((x) => Math.abs(x[1] - x[2]) > 1e-6))}; drawn band min ${Math.min(...bands).toFixed(2)} (stored ${res.before.shown.band})`;
      });
      const g = rep.map((s) => s.ghostO).filter((o) => o != null);
      const last = g[g.length - 1];
      check(run, "replay start: stored curves become a 0.2 ghost", g.length > 5 && Math.abs(last - 0.2) < 0.01 && (reduced || Math.min(...g) >= 0.2 - 0.01), () => `ghost frames ${g.length}, last ${last}, min ${Math.min(...g)}`);
      // (Reduced: the whole chart crossfades, so the ghost's seen opacity rises with it.)
      if (!reduced) check(run, "replay start: ghost only fades down", g.every((o, i) => i === 0 || o <= g[i - 1] + 1e-3), "ghost opacity went up");
          }
    if (res.replayEnd) {
      // The first frame back in the stored view on.
      const i0 = after.findIndex((s, i) => i > 0 && after[i - 1].mode === "replay" && s.mode !== "replay");
      const st = i0 < 0 ? [] : after.slice(i0);
      const f = st.map((s) => s.flowO).filter((o) => o != null);
      check(run, "replay end: the replay ended", i0 >= 0, "mode never left replay");
      if (i0 >= 0) {
        check(run, "replay end: stored curve starts at the ghost and rises to 1", f.length > 3 && f[0] <= 0.5 && Math.abs(f[f.length - 1] - 1) < 0.01, () => `flow opacity first ${f[0]}, last ${f[f.length - 1]}, frames ${f.length}`);
        check(run, "replay end: stored curve only rises", f.every((o, k) => k === 0 || o >= f[k - 1] - 1e-3), "flow opacity went down");
        const ex = st.map((s) => s.exitO).filter((o) => o != null);
        const od = st.map((s) => s.outO).filter((o) => o != null);
        const nonInc = (arr) => arr.every((o, k) => k === 0 || o <= arr[k - 1] + 1e-3);
        if (!reduced) check(run, "replay end: replay lines fade above it, dots fade", ex.length > 0 && nonInc(ex) && (od.length === 0 || nonInc(od)), () => `exit frames ${ex.length}, dots frames ${od.length}`);
      }
    }
    if (sc.cancel) {
      // Prepare cancelled right away: the stored curve is never visible at a
      // scale other than its final one (from the cancel on).
      const fin = (await M.ev(() => {
        const E = window.__mh.card._es && window.__mh.card._es.els;
        return E ? { flow: E.flow && E.flow.getAttribute("d"), weight: E.weight && E.weight.getAttribute("d") } : null;
      })) || {};
      const wrong = [];
      samples.slice(res.cancelAt).forEach((s, i) => {
        for (const c of s.curves || []) if (c.d !== fin[c.k]) wrong.push({ frame: i, kind: c.k, o: c.o, shown: s.shown && { t: +s.shown.tMax.toFixed(2), f: +s.shown.fMax.toFixed(2), w: +s.shown.wMax.toFixed(2), h: +s.shown.chartH.toFixed(1) } });
      });
      check(run, "cancel: stored curve never visible off its final scale", wrong.length === 0, () => `${wrong.length} curve frames: ${show(wrong, 4)}`);
    }

    // ---- the end state
    if (sc.end) {
      const isLive = sc.end === "live";
      const fp = await M.ev(fingerprint, isLive);
      let ref;
      if (sc.end === "live") {
        // The live view of a fresh card started at the stream's position.
        ref = await fresh(browser, `live${res.liveT}`, stage, expand, reduced, false, layout);
      } else {
        ref = await fresh(browser, sc.end, stage, expand, reduced, !!sc.pixels, layout);
      }
      const d = diffFp(fp, ref.fp);
      check(run, "end state equals a fresh card (stats, legend, classes, paths, labels, nav)", d.length === 0, () => `${d.length} differences: ${d.slice(0, 4).join(" | ")}`);
      if (sc.pixels && ref.png) {
        let png = await shoot(M);
        let refPng = ref.png;
        let px = png ? await pixelDiff(M, png, refPng) : { n: -1 };
        if (png && px.n !== 0) {
          // A mismatch: two more frames, then both cards are shot again. Only a
          // second mismatch fails (Chromium sometimes rasterises a few pixels
          // differently under load).
          await M.step(2);
          await ref.M.step(2);
          png = await shoot(M);
          refPng = await shoot(ref.M);
          px = await pixelDiff(M, png, refPng);
        }
        if (px.n !== 0 && process.env.MOTION_SAVE) {
          const base = path.join(process.env.MOTION_SAVE, run.replace(/\W+/g, "_"));
          fs.writeFileSync(`${base}-after.png`, Buffer.from(png, "base64"));
          fs.writeFileSync(`${base}-fresh.png`, Buffer.from(refPng, "base64"));
        }
        check(run, "end state pixel-identical to a fresh stored card (chart area)", px.n === 0, () => `${JSON.stringify(px)}`);
      }
    }
  } catch (err) {
    check(run, "ran to the end", false, String(err.stack || err).split("\n").slice(0, 3).join(" / "));
  } finally {
    await M.close().catch(() => {});
  }
}

// ---- pour-over views ---------------------------------------------------
// The shared components (badge, note, date line, detail line, stats, nav,
// legend) and the chart on the pour-over views, with the same metric and
// thresholds as the espresso ones: stored (navigation between two stored
// brews), replay (start, natural end, Stop button), live (Prepare brew, the
// countdown, the run, the end), and the switch between an espresso and a
// pour-over brew in one card (buttons and swipe). Pops, jumps, errors, the
// end state against a fresh card and the pixels of the chart.
const swipeJs = (dir) => {
  const c = window.__mh.card;
  const t0 = performance.now();
  c._swipeStart({ isPrimary: true, pointerType: "touch", button: 0, pointerId: 1, clientX: 300, clientY: 300, timeStamp: t0 });
  for (let t = 8; t < 150; t += 8) c._swipeMove({ pointerId: 1, clientX: 300 + dir * 200 * (t / 150), clientY: 300, timeStamp: t0 + t });
  return c._swipeEnd({ pointerId: 1, clientX: 300 + dir * 200, clientY: 300, timeStamp: t0 + 150 });
};
// Two steps through a list of two brews (older, then newer) by ``how``; checks the chart kind at each stop.
async function twoSteps(M, stage, how, kinds) {
  await M.mount(stage);
  const from = await armed(M, {}, async () => {});
  const seen = [];
  const legs = [];
  for (const dir of [1, -1]) {
    if (how === "nav") await M.ev((dir) => window.__mh.card.shadowRoot.querySelector(dir > 0 ? ".nav .prev" : ".nav .next").click(), dir);
    else await M.ev(`(${swipeJs.toString()})(${dir})`);
    await finish(M);
    seen.push(await M.ev(() => ({ i: window.__mh.card._index, kind: window.__mh.card._chartKind })));
    legs.push(await M.ev(() => window.__mh.probe.samples.length));
  }
  const ok = seen[0].i === 1 && seen[1].i === 0 && seen[0].kind === kinds[0] && seen[1].kind === kinds[1];
  return { from, legs, ok, what: `after older ${JSON.stringify(seen[0])}, after newer ${JSON.stringify(seen[1])}` };
}
const POUR_SCENARIOS = {
  nav: { end: "pour-stored", run: (M) => twoSteps(M, "pour-stored", "nav", ["pour", "pour"]) },
  mixNav: { end: "mix-stored", mix: true, run: (M) => twoSteps(M, "mix-stored", "nav", ["pour", "esp"]) },
  mixSwipe: { end: "mix-stored", mix: true, run: (M) => twoSteps(M, "mix-stored", "swipe", ["pour", "esp"]) },
  replay: {
    end: "pour-stored",
    replayOf: "pour",
    async run(M) {
      await M.mount("pour-stored");
      const from = await armed(M, {}, () => M.ev(() => window.__mh.clickReplay()));
      await M.stepMs(3000);
      const on = await M.ev(() => !!window.__mh.card._preplay);
      await M.ev(() => window.__mh.pourReplaySeek(1.5, 600));
      await M.until(() => !window.__mh.card._preplay, null, 12000);
      await finish(M);
      return { from, ok: on, what: "the pour-over replay did not start" };
    },
  },
  replayStop: {
    end: "pour-stored",
    replayOf: "pour",
    async run(M) {
      await M.mount("pour-stored");
      const from = await armed(M, {}, () => M.ev(() => window.__mh.clickReplay()));
      await M.stepMs(2000);
      const on = await M.ev(() => !!window.__mh.card._preplay);
      await M.ev(() => window.__mh.clickReplay());
      await M.stepMs(250);
      await finish(M);
      return { from, ok: on, what: "the pour-over replay did not start" };
    },
  },
  live: {
    async run(M) {
      await M.mount("pour-stored");
      const from = await armed(M, {}, () => M.ev(() => window.__mh.pourReady()));
      await M.stepMs(600);
      const ready = await M.ev(() => window.__mh.pourView());
      await M.ev(() => window.__mh.pourRun(0));
      await M.stepMs(6000);
      const running = await M.ev(() => window.__mh.pourView() && window.__mh.card._pour.phase === "running");
      await M.ev(() => window.__mh.pourEnd());
      // (Measured whether it settles, not thrown: the pops and jumps are judged either way.)
      let settled = true;
      try {
        await finish(M);
      } catch (_e) {
        settled = false;
        await M.step(200);
      }
      return { from, ok: ready && running, what: `pour view: ready ${ready}, running ${running}`, settled, why: settled ? "" : await M.ev(() => ({ x: window.__mh.card._xPhase, geoTween: !!window.__mh.card._geoTw })) };
    },
  },
  // The weight reaches past the axis: the range glides to the new one (not at once, the plot clipped while it moves),
  // the labels move with it. (Reduced motion: no glide; the check "scales snap" judges it.)
  grow: {
    async run(M, reduced) {
      await M.mount("pour-stored");
      const from = await armed(M, {}, () => M.ev(() => window.__mh.pourReady()));
      await M.stepMs(600);
      await M.ev(() => window.__mh.pourRun(0));
      await M.stepMs(5000);
      const w0 = await M.ev(() => window.__mh.card._geo.shown.wMax);
      await M.ev(() => window.__mh.pourGrow(5.5));
      const seen = [];
      for (let i = 0; i < 330; i++) {
        seen.push(await M.ev(() => {
          const c = window.__mh.card;
          const plot = c._pc && c._pc.svg && c._pc.svg.querySelector('[data-layer="plot"]');
          return { w: c._geo.shown.wMax, target: c._geo.target.wMax, clip: !!(plot && plot.getAttribute("clip-path")) };
        }));
        await M.step(1);
      }
      // (The run is left running and the probe ends with it: a feed that stops, or a stored curve taking over, would move the marker, which is no glide to judge.)
      const w1 = seen[seen.length - 1].target;
      const between = seen.filter((o) => o.w > w0 + 1 && o.w < w1 - 1).length;
      const mono = seen.every((o, i) => i === 0 || o.w >= seen[i - 1].w - 1e-9);
      const clipped = seen.filter((o) => o.w > w0 + 1 && o.w < w1 - 1).every((o) => o.clip);
      const ok = w1 > w0 && Math.abs(seen[seen.length - 1].w - w1) < 1e-6 * w1 && mono && (reduced || (between >= 10 && clipped));
      return { from, ok, what: `weight range ${w0} -> ${w1}, ${between} frames between, monotonic ${mono}, clipped while it glides ${clipped}` };
    },
  },
  // Prepare brew, the countdown (the time axis starts at minus its length), the run: the axis glides to 0 s at the
  // run's start (not at once, the plot clipped while it glides), and no label, line or curve jumps.
  countdown: {
    async run(M, reduced) {
      await M.mount("pour-stored");
      const from = await armed(M, {}, () => M.ev(() => window.__mh.pourReady()));
      await M.stepMs(600);
      await M.ev(() => window.__mh.pourCountdown(5));
      await M.stepMs(4850);
      const origin = [];
      for (let i = 0; i < 130; i++) {
        origin.push(await M.ev(() => {
          const c = window.__mh.card;
          const plot = c._pc && c._pc.svg && c._pc.svg.querySelector('[data-layer="plot"]');
          return { t0: c._geo ? c._geo.shown.tMin : null, clip: !!(plot && plot.getAttribute("clip-path")), run: !!c._pour && c._pour.phase === "running" };
        }));
        await M.step(1);
      }
      await M.ev(() => window.__mh.pourEnd());
      await finish(M);
      const t = origin.map((o) => o.t0);
      const between = t.filter((v) => v > -4.9 && v < -0.1).length;
      const mono = t.every((v, i) => i === 0 || v >= t[i - 1] - 1e-9);
      const clipped = origin.filter((o) => o.t0 != null && o.t0 < -0.01 && o.t0 > -4.99 && o.run).every((o) => o.clip);
      const endClip = !origin[origin.length - 1].clip;
      // (Reduced motion: no glide, the origin snaps under the chart's crossfade.)
      const ok = t[0] < -4 && Math.abs(t[t.length - 1]) < 0.01 && mono && endClip && (reduced ? between === 0 : between >= 10 && clipped);
      return { from, ok, what: `origin ${t[0]} -> ${t[t.length - 1]}, ${between} frames between, monotonic ${mono}, clipped while it glides ${clipped}, no clip at the end ${endClip}` };
    },
  },
};
async function runPour(bname, browser, key, expand, layout, reduced) {
  const sc = POUR_SCENARIOS[key];
  const run = `${bname}${layout === "full" ? "" : " " + layout} pour-over${reduced ? " reduced" : ""} expand=${expand ? "on" : "off"} ${key}`;
  let M;
  try {
    M = await open(browser, { brew: real(4), expand, layout, reduced: !!reduced });
  } catch (err) {
    check(run, "opens", false, String(err.message).split("\n")[0]);
    return;
  }
  try {
    const res = await sc.run(M, !!reduced);
    const out = await M.stopProbe();
    const samples = out.samples;
    check(run, "pour-over: the view was reached", res.ok, res.what);
    check(run, "pour-over: the card settles after the run (nothing keeps moving)", res.settled !== false, () => JSON.stringify(res.why));
    check(run, "pour-over: probe ran without error", !out.err && samples.length > 10, out.err || `${samples.length} samples`);
    const a = analyse(samples, Math.max(0, res.from), samples[0] ? samples[0].t : 0, { settle: sc.mix ? res.legs : false, settleMax: ORIGIN_SWITCH_PX });
    const tk = tickChecks(samples, Math.max(0, res.from));
    const show = (list, n = 3) => JSON.stringify(list.slice(0, n)) + (list.length > n ? ` (+${list.length - n} more)` : "");
    check(run, `pour-over: 0 pops (opacity step > ${POP})`, a.pops.length === 0, () => `${a.pops.length}: ${show(a.pops)}`);
    check(run, "pour-over: 0 console / page errors", M.errors.length === 0, () => show(M.errors));
    // The pour-over chart draws the shared frame: weight labels on the flow grid, time labels and ticks exact.
    check(run, "pour-over: weight labels on the flow grid (and there are some)", tk.weightOff < 1e-6, `weight ${tk.weightOff}`);
    check(run, "pour-over: time labels exact, marks at the label's x and opacity", tk.timeBad.length === 0 && tk.markBad.length === 0, () => show([...tk.timeBad, ...tk.markBad]));
    check(run, "pour-over: time labels were seen", tk.timeLabels > 0, "none");
    check(run, "pour-over: 0 chart pieces outside the chart box, no curve, dot, band or zone outside the plot", a.bounds.length === 0, () => `${a.bounds.length}: ${show(a.bounds)}`);
    check(run, `pour-over: 0 pieces that fade in more than ${ORIGIN_PX} px from where their fade-in ends (on a switch between the methods' charts: ${ORIGIN_SWITCH_PX} px)`, a.crawl.length === 0, () => `${a.crawl.length}: ${show(a.crawl)}`);
    if (!reduced) {
      check(run, `pour-over: 0 position jumps (> ${JUMP_PX} px)`, a.pos.length === 0, () => `${a.pos.length}: ${show(a.pos)}`);
      check(run, "pour-over: 0 axis-label jumps", a.axis.length === 0, () => `${a.axis.length}: ${show(a.axis)}`);
      check(run, `pour-over: 0 scale jumps (> ${SCALE_JUMP * 100} %)`, a.scale.length === 0, () => `${a.scale.length}: ${show(a.scale)}`);
    } else {
      // Reduced motion: only opacity animates; the scales snap (no glide), under the chart's crossfade.
      const bad = out.anims.filter((x) => x.props.some((p) => p !== "opacity"));
      check(run, "pour-over reduced: only opacity animations", bad.length === 0, () => `${bad.length}: ${show(bad.map((x) => `${x.tag}.${x.cls} ${x.props}`))}`);
      const off = samples.filter((s) => s.shown && s.target && ["tMin", "tMax", "fMax", "wMax", "chartH", "ratio", "wRatio", "band", "padRight", "padL", "padT", "padB"].some((k) => Math.abs((s.shown[k] || 0) - (s.target[k] || 0)) > 1e-6 * Math.max(1, Math.abs(s.target[k] || 0))));
      check(run, "pour-over reduced: scales snap (drawn scale = target in every frame)", off.length === 0, () => `${off.length} frames, first ${JSON.stringify(off[0] && { shown: off[0].shown, target: off[0].target })}`);
    }
    // ---- the replay's ghost (the stored curves dim to 0.2 under the replay, rise to full at its end)
    if (sc.replayOf) {
      const after = samples.slice(Math.max(0, res.from));
      const g = after.map((s) => s.ghostO).filter((o) => o != null);
      const last = g[g.length - 1];
      check(run, "replay start: stored curves become a 0.2 ghost", g.length > 5 && Math.abs(last - 0.2) < 0.01 && (reduced || Math.min(...g) >= 0.2 - 0.01), () => `ghost frames ${g.length}, last ${last}, min ${Math.min(...g)}`);
      if (!reduced) check(run, "replay start: ghost only fades down", g.every((o, i) => i === 0 || o <= g[i - 1] + 1e-3), "ghost opacity went up");
      const iEnd = after.reduce((k, s, i) => (s.ghostO != null ? i : k), -1);
      const f = after.slice(iEnd + 1).map((s) => s.flowO).filter((o) => o != null);
      check(run, "replay end: stored curve starts at the ghost and rises to 1, only rises", f.length > 3 && f[0] <= 0.5 && Math.abs(f[f.length - 1] - 1) < 0.01 && f.every((o, k) => k === 0 || o >= f[k - 1] - 1e-3), () => `flow opacity first ${f[0]}, last ${f[f.length - 1]}, frames ${f.length}`);
    }
    // ---- the end state equals a fresh card in that view (stats, legend, labels, paths, bands, layers), then its pixels
    if (sc.end) {
      const fp = await M.ev(fingerprint, false);
      const ref = await fresh(browser, sc.end, 4, expand, reduced, true, layout);
      const d = diffFp(fp, ref.fp);
      check(run, "pour-over: end state equals a fresh card (stats, legend, classes, paths, labels, bands, layers)", d.length === 0, () => `${d.length} differences: ${d.slice(0, 4).join(" | ")}`);
      if (ref.png) {
        let png = await shoot(M);
        let refPng = ref.png;
        let px = png ? await pixelDiff(M, png, refPng) : { n: -1 };
        if (png && px.n !== 0) {
          await M.step(2);
          await ref.M.step(2);
          png = await shoot(M);
          refPng = await shoot(ref.M);
          px = await pixelDiff(M, png, refPng);
        }
        if (px.n !== 0 && process.env.MOTION_SAVE) {
          const base = path.join(process.env.MOTION_SAVE, run.replace(/\W+/g, "_"));
          fs.writeFileSync(`${base}-after.png`, Buffer.from(png, "base64"));
          fs.writeFileSync(`${base}-fresh.png`, Buffer.from(refPng, "base64"));
        }
        check(run, "pour-over: end state pixel-identical to a fresh card (chart area)", px.n === 0, () => `${JSON.stringify(px)}`);
      }
    }
  } catch (err) {
    check(run, "ran to the end", false, String(err.stack || err).split("\n").slice(0, 3).join(" / "));
  } finally {
    await M.close().catch(() => {});
  }
}

// ---- real-time pass: long frames ---------------------------------------
async function longFrames(bname, browser) {
  const stage = 4;
  const win = 1500;
  const sleep = (M, ms) => M.page.evaluate((ms) => new Promise((r) => setTimeout(r, ms)), ms);
  // [name, mount, trigger, window ms, prepare after the mount]. Every scenario
  // of the matrix: a, b, c (brew end: provisional -> detail, hold, collapse),
  // d, e natural, e Stop button, cancel.
  const runs = [
    ["a Prepare brew", "ready0", async (M) => M.ev(() => window.__mh.setSwitch(true))],
    ["b brew start", "ready", async (M) => M.ev(() => window.__mh.startStream(0))],
    ["c brew end", "live@37", async (M) => M.ev(() => window.__mh.startStream(37)), 9000, async (M) => M.ev(() => window.__mh.stop())],
    ["d replay start", "stored-new", async (M) => M.ev(() => window.__mh.clickReplay())],
    ["e replay end (natural)", "stored-new", async (M) => M.ev(() => window.__mh.replaySeek(33.2)), 3000, async (M) => {
      await M.ev(() => window.__mh.clickReplay());
      await sleep(M, 700);
    }],
    ["e replay end (Stop button)", "stored-new", async (M) => M.ev(() => window.__mh.clickReplay()), 1500, async (M) => {
      await M.ev(() => window.__mh.clickReplay());
      await sleep(M, 700);
      await M.ev(() => window.__mh.replaySeek(16));
      await sleep(M, 300);
    }],
    ["a-cancel Prepare on -> off", "ready0", async (M) => {
      await M.ev(() => window.__mh.setSwitch(true));
      await sleep(M, 200);
      await M.ev(() => window.__mh.setSwitch(false));
    }],
  ];
  // (A small fixed set: each run in one expand setting, alternating - the pairwise rule; MOTION_FULL runs both.)
  for (const [ri, [name, mount, trig, winMs, prep]] of runs.entries()) {
    for (const expand of process.env.MOTION_FULL ? [true, false] : [ri % 2 === 0]) {
      const run = `${bname} real-time ${name} expand=${expand ? "on" : "off"}`;
      let M;
      try {
        M = await openMotion({ browser, brew: real(stage), expand, scale: 1, fake: false });
        await M.page.evaluate((m) => window.__mh.mount(m), mount === "ready0" ? "stored" : mount);
        await M.page.waitForFunction(() => window.__mh.loaded(), null, { polling: "raf", timeout: 15000 });
        const measure = (ms, fn) =>
          M.page.evaluate(
            ({ ms, fn }) =>
              new Promise((res) => {
                const gaps = [];
                const lo = [];
                let po = null;
                try {
                  po = new PerformanceObserver((l) => {
                    for (const e of l.getEntries()) if (e.duration >= 50) lo.push(Math.round(e.duration));
                  });
                  po.observe({ type: "long-animation-frame", buffered: false });
                } catch (_e) {
                  // not supported here
                }
                const t0 = performance.now();
                let last = t0;
                const loop = () => {
                  const n = performance.now();
                  if (n - last >= 50) gaps.push(Math.round(n - last));
                  last = n;
                  if (n - t0 < ms) requestAnimationFrame(loop);
                  else {
                    if (po) po.disconnect();
                    res({ gaps, lo });
                  }
                };
                requestAnimationFrame(loop);
                if (fn) new Function(fn)();
              }),
            { ms, fn }
          );
        if (prep) await prep(M);
        await measure(1500, null); // settle (the card's own start-up)
        const t = await (async () => {
          const p = measure(winMs || win, null);
          await trig(M);
          return p;
        })();
        check(run, `0 long frames (rAF gaps >= 50 ms) in ${(winMs || win) / 1000} s after the trigger`, t.gaps.length === 0, `gaps ${JSON.stringify(t.gaps)}`);
        check(run, "0 long animation frames reported (>= 50 ms)", t.lo.length === 0, `loaf ${JSON.stringify(t.lo)}`);
        if (name === "d replay start") {
          const p = measure(win, null);
          await M.ev(() => window.__mh.clickReplay());
          const s = await p;
          check(run + " + stop", "0 long frames after the replay's Stop", s.gaps.length === 0 && s.lo.length === 0, `gaps ${JSON.stringify(s.gaps)} loaf ${JSON.stringify(s.lo)}`);
        }
        check(run, "0 console / page errors", M.errors.length === 0, () => JSON.stringify(M.errors.slice(0, 3)));
      } catch (err) {
        check(run, "ran to the end", false, String(err.stack || err).split("\n").slice(0, 3).join(" / "));
      } finally {
        if (M) await M.close().catch(() => {});
      }
    }
  }
}

// ---- the metric on made-up samples ---------------------------------------
// (analyse must catch what it claims to: a duplicate next to its ghost, a jump
// over two frames; and must let a crossfade and a glide pass.)
function metricSelfTest() {
  const mk = (n, f) => Array.from({ length: n }, (_, i) => ({ t: i * 16, items: {}, ...f(i) }));
  const run = "metric";
  // 1. a new element at full opacity next to a same-text ghost that fades
  const dup = mk(6, (i) => ({ items: { "t:A": { o: 1, x: 0, y: 0, kind: "html" } }, els: i < 3 ? { 1: ["t:A", 1, 0, 0] } : { 1: ["t:A", 1 - (i - 2) * 0.1, 0, 0], 2: ["t:A", 1, 50, 0] } }));
  check(run, "metric: a new element at full opacity beside a same-text ghost is a pop", analyse(dup, 0).pops.some((p) => p.duplicate), "not flagged");
  // 2. a crossfade (the new rises in steps of 0.1 as the old falls) is no pop
  const xf = mk(12, (i) => ({ items: { "t:A": { o: 1, x: 0, y: 0, kind: "html" } }, els: { 1: ["t:A", Math.max(0.01, 1 - i * 0.1), 0, 0], 2: ["t:A", Math.min(1, i * 0.1) || 0.01, 0, 0] } }));
  check(run, "metric: a crossfade is no pop", analyse(xf, 0).pops.length === 0, () => JSON.stringify(analyse(xf, 0).pops.slice(0, 2)));
  // 2b. a card copy that takes over the card's look in one frame (the card itself starts over) beside a fading ghost is none
  const swap = mk(4, (i) => ({ items: { "t:A": { o: 1, x: 0, y: 0, kind: "html" } }, els: i < 2 ? { 1: ["t:A", 0.64, 0, 0], 3: ["t:A", 0.4 - i * 0.04, 0, 0] } : { 1: ["t:A", 0.05, 0, 0], 2: ["t:A", 0.64, 0, 0], 3: ["t:A", 0.32 - (i - 2) * 0.04, 0, 0] } }));
  check(run, "metric: a copy handing the card's look over in one frame is no pop", analyse(swap, 0).pops.length === 0, () => JSON.stringify(analyse(swap, 0).pops.slice(0, 2)));
  // 3. a jump spread over two frames (9 + 9 px) is a jump; one glide (smooth, 6 px a frame) is not
  const path = (ys) => mk(ys.length, (i) => ({ inst: { 7: ["chart", 32, ys[i]] } }));
  const two = path([0, 0, 0, 9, 18, 18, 18, 18]);
  check(run, "metric: a jump over two frames is a jump", analyse(two, 0).pos.length === 1, () => JSON.stringify(analyse(two, 0).pos));
  const glide = path([0, 1, 3, 6, 10, 15, 21, 27, 33, 39, 44, 48, 51, 53, 54, 54]);
  check(run, "metric: a glide is no jump", analyse(glide, 0).pos.length === 0, () => JSON.stringify(analyse(glide, 0).pos));
  // 4. a lone step of 6 px or more (neighbours at ~0) is a jump, below 14 px too; a steady glide of 6 px a frame is none
  const lone7 = path([0, 0, 0, 7, 7, 7, 7]);
  check(run, "metric: a lone 7 px step is a jump", analyse(lone7, 0).pos.length === 1, () => JSON.stringify(analyse(lone7, 0).pos));
  const lone12 = path([0, 0, 0, 12, 12, 12, 12]);
  check(run, "metric: a lone 12 px step is a jump", analyse(lone12, 0).pos.length === 1, () => JSON.stringify(analyse(lone12, 0).pos));
  const lone5 = path([0, 0, 0, 5, 5, 5, 5]);
  check(run, "metric: a lone 5 px step is below the absolute rule", analyse(lone5, 0).pos.length === 0, () => JSON.stringify(analyse(lone5, 0).pos));
  const steady = path([0, 6, 12, 18, 24, 30, 36, 42, 48, 48, 48]);
  check(run, "metric: a steady 6 px/frame glide is no jump", analyse(steady, 0).pos.length === 0, () => JSON.stringify(analyse(steady, 0).pos));
  // ... the same for an axis label (a text piece at opacity 1)
  // (A label is followed by its text: the chart's frame is written anew at every frame; its places per element.)
  const lbl = (xs) => mk(xs.length, (i) => ({ items: { "svg:text:::30s": { o: 1, x: xs[i], y: 0, kind: "label" } }, els: { [100 + i]: ["svg:text:::30s", 1, xs[i], 0] } }));
  // ... two labels of one text (an old chart fading out beside the new one) are two pieces: no jump when the stronger one changes
  const two2 = mk(6, (i) => ({ els: { [10 + i]: ["svg:text:::30s", i < 3 ? 0.9 : 0.6, 100, 0], [20 + i]: ["svg:text:::30s", i < 3 ? 0.6 : 0.9, 400, 0] } }));
  check(run, "metric: two labels of one text crossfading beside each other are no jump", analyse(two2, 0).axis.length === 0, () => JSON.stringify(analyse(two2, 0).axis));
  // ... and a label that appears beside an old one at another place (a new chart, seen > 0.5) is no step
  const appear = mk(6, (i) => ({ els: i < 3 ? { [10 + i]: ["svg:text:::30s", 0.9, 100, 0] } : { [10 + i]: ["svg:text:::30s", 0.9, 100, 0], [30 + i]: ["svg:text:::30s", 0.7, 400, 0] } }));
  check(run, "metric: a label coming in beside an old one is no step", analyse(appear, 0).axis.length === 0, () => JSON.stringify(analyse(appear, 0).axis));
  check(run, "metric: a lone 7 px step of an axis label is a jump", analyse(lbl([0, 0, 0, 7, 7, 7]), 0).axis.length === 1, () => JSON.stringify(analyse(lbl([0, 0, 0, 7, 7, 7]), 0).axis));
  check(run, "metric: a steady 6 px/frame glide of an axis label is no jump", analyse(lbl([0, 6, 12, 18, 24, 30, 36, 36]), 0).axis.length === 0, "flagged");
  // 5. the effective opacity counts the computed opacity once (it includes the SVG opacity attribute)
  const el = (cs, parent, extra) => ({ nodeType: 1, localName: "g", parentNode: parent || null, cs, ...extra });
  const root = { nodeType: 11 };
  const haCard = el({ display: "block", visibility: "visible", opacity: "1" }, root, { localName: "ha-card" });
  const piece = el({ display: "inline", visibility: "visible", opacity: "0.5" }, haCard, { localName: "text", attr: 0.5 });
  const eff = effectiveOpacity(piece, root, (n) => n.cs);
  check(run, "metric: a piece with the attribute opacity 0.5 is measured 0.5, not 0.25", Math.abs(eff - 0.5) < 1e-9, `${eff}`);
  const grp = el({ display: "inline", visibility: "visible", opacity: "0.5" }, haCard);
  const inner = el({ display: "inline", visibility: "visible", opacity: "0.5" }, grp);
  check(run, "metric: a parent at 0.5 and a child at 0.5 are measured 0.25", Math.abs(effectiveOpacity(inner, root, (n) => n.cs) - 0.25) < 1e-9, "wrong product");
  // 6. no weight label seen is a failure of the tick check
  const smp = (wN, wOff) => ({ tN: 0, tBad: [], mBad: [], tickN: 0, tickOff: null, wN, wOff });
  check(run, "metric: no weight labels seen fails weightOff", !(tickChecks([smp(0, null), smp(0, null)], 0).weightOff < 1e-6), () => `${tickChecks([smp(0, null)], 0).weightOff}`);
  check(run, "metric: weight labels on the grid pass weightOff", tickChecks([smp(3, 0), smp(3, 0)], 0).weightOff < 1e-6, "failed");
  check(run, "metric: weight labels off the grid fail weightOff", !(tickChecks([smp(3, 0), smp(3, 2.5)], 0).weightOff < 1e-6), "passed");
  // 7. the bounds rules: a piece outside its room is reported (once per piece and kind), pieces inside are not
  const badAt = (list) => mk(4, (i) => ({ bad: i === 2 ? list : [], cp: {} }));
  const outBox = analyse(badAt([["box", "text||| 233 g", 1, 600, 300, 640, 314]]), 0).bounds;
  check(run, "metric: a piece outside the chart box is reported", outBox.length === 1 && outBox[0].kind === "box" && outBox[0].frame === 2, () => JSON.stringify(outBox));
  const outPlot = analyse(badAt([["plot", "path|weight||", 1, 40, -135.6, 900, 100]]), 0).bounds;
  check(run, "metric: a curve outside the plot is reported", outPlot.length === 1 && outPlot[0].kind === "plot", () => JSON.stringify(outPlot));
  check(run, "metric: a clean run has no bound violations", analyse(badAt([]), 0).bounds.length === 0, "flagged");
  const twice = analyse(mk(5, () => ({ bad: [["box", "rect|band|1|", 1, -20, 10, 20, 60]], cp: {} })), 0).bounds;
  check(run, "metric: one piece outside in every frame is one entry", twice.length === 1 && twice[0].frames === 5, () => JSON.stringify(twice));
  // 8. the origin rule: a piece that fades in far from where its fade-in ends is reported; in place, or there from the start, it is not
  const mkp = (xs, os, id = 4) => mk(xs.length, (i) => ({ bad: [], cp: { [id]: ["text|||233 g", os[i], xs[i], 100 + 0 * i] } }));
  const fade = [0.1, 0.3, 0.5, 0.7, 0.9, 1];
  const crawlA = analyse(mkp([300, 250, 220, 190, 160, 150], fade).map((x, i) => (i === 0 ? { ...x, cp: {} } : x)), 0).crawl;
  check(run, "metric: a piece that fades in and crawls 100 px is reported", crawlA.length === 1 && crawlA[0].d > ORIGIN_PX, () => JSON.stringify(crawlA));
  const crawlB = analyse(mkp([150, 150, 150, 150, 150, 150], fade).map((x, i) => (i === 0 ? { ...x, cp: {} } : x)), 0).crawl;
  check(run, "metric: a piece that fades in in place is no crawl", crawlB.length === 0, () => JSON.stringify(crawlB));
  // (A switch to another chart, ending still: a piece that is there at the end stands near it from its first frame.)
  const endAt = (xs) => mkp(xs, [0.1, 0.3, 0.6, 1, 1, 1]).map((x, i) => (i === 0 ? { ...x, cp: {} } : x)).map((x, i) => ({ ...x, cp: Object.fromEntries(Object.entries(x.cp).map(([, v]) => [i, v])) }));
  const settleA = analyse(endAt([400, 380, 340, 300, 250, 200]), 0, 0, { settle: [6] }).crawl;
  check(run, "metric: a piece that first shows 200 px from where it ends is reported on a settled switch", settleA.some((c) => c.settle), () => JSON.stringify(settleA));
  check(run, "metric: on a method switch a piece that first shows 10 px from where it ends is reported, one 1 px away is not", analyse(endAt([210, 210, 210, 200, 200, 200]), 0, 0, { settle: [6], settleMax: ORIGIN_SWITCH_PX }).crawl.length === 1 && analyse(endAt([201, 201, 201, 200, 200, 200]), 0, 0, { settle: [6], settleMax: ORIGIN_SWITCH_PX }).crawl.length === 0, "wrong");
  check(run, "metric: a piece that shows where it ends is no crawl on a settled switch", analyse(endAt([200, 200, 200, 200, 200, 200]), 0, 0, { settle: [6] }).crawl.length === 0, "flagged");
  const crawlC = analyse(mkp([100, 150, 200, 250, 300, 350], [1, 1, 1, 1, 1, 1]), 0).crawl;
  check(run, "metric: a piece that was there from the start and moves is no crawl", crawlC.length === 0, () => JSON.stringify(crawlC));
}
metricSelfTest();

// ---- main --------------------------------------------------------------
const started = Date.now();
const browsers = [];
for (const name of WANT) {
  const bt = pw[name];
  if (!bt) {
    console.log(`card motion [${name}]: SKIP (not installed)`);
    continue;
  }
  try {
    browsers.push([name, await bt.launch({ headless: true })]);
  } catch (err) {
    console.log(`card motion [${name}]: SKIP (${String(err).split("\n")[0]})`);
  }
}
if (!browsers.length) {
  console.log("card motion: SKIP (no browser)");
  process.exit(0);
}

// ---- the run list ----------------------------------------------------------
const FULL = !!process.env.MOTION_FULL;
const ALL_LAYOUTS = ["full", "phone390", "slot360", "slot768"];
const STAGES = QUICK ? [1, 4] : [1, 2, 3, 4];
const fits = (key, stage, reduced, layout) => {
  const o = SCENARIOS[key].only;
  return !o || (o.stages.includes(stage) && o.layouts.includes(layout) && o.reduced === reduced);
};
function buildJobs(bnames) {
  const jobs = [];
  const J = (browser, key, stage, expand, reduced, layout, pour) => jobs.push({ browser, key, stage, expand, reduced, layout, pour: !!pour });
  if (FULL) {
    for (const b of bnames) {
      // (The cancel moments, a sweep, on the stages 1 and 4 only: 2 and 3 differ from them in the chart's pieces, not in the transitions.)
      for (const stage of STAGES) for (const expand of [true, false]) for (const key of Object.keys(SCENARIOS)) if ((!SWEEP(key) || stage === 1 || stage === 4) && fits(key, stage, false, "full")) J(b, key, stage, expand, false, "full");
      for (const stage of [1, 4]) for (const expand of [true, false]) for (const key of Object.keys(SCENARIOS)) if (fits(key, stage, true, "full")) J(b, key, stage, expand, true, "full");
      for (const layout of ALL_LAYOUTS.slice(1)) for (const stage of [1, 4]) for (const expand of [true, false]) for (const key of Object.keys(SCENARIOS)) if (fits(key, stage, false, layout)) J(b, key, stage, expand, false, layout);
      for (const reduced of [false, true]) for (const layout of ALL_LAYOUTS) for (const expand of [true, false]) for (const key of Object.keys(POUR_SCENARIOS)) J(b, key, 0, expand, reduced, layout, true);
    }
    return jobs;
  }
  // Pairwise: one list per scenario over (layout, stage, expand, reduced, browser); a run belongs to one browser.
  const espresso = Object.keys(SCENARIOS).filter((k) => !SWEEP(k) && !SCENARIOS[k].only);
  // (Hardware stage x layout is not required per scenario: the wish set carries the pairs from one scenario to the next, so that
  // over the scenarios every stage meets every layout.)
  const wish = new Set(ALL_LAYOUTS.flatMap((l) => STAGES.map((st) => `layout=${l}|stage=${st}`)));
  espresso.forEach((key, i) => {
    const rows = pairwise({ layout: ALL_LAYOUTS, stage: STAGES, expand: [true, false], reduced: [false, true], browser: bnames }, { skip: ["layout|stage"], rot: 5 * i, wish });
    for (const r of rows) J(r.browser, key, r.stage, r.expand, r.reduced, r.layout);
  });
  // (A scenario with a fixed configuration, run in every browser.)
  for (const key of Object.keys(SCENARIOS)) if (SCENARIOS[key].only) for (const b of bnames) J(b, key, SCENARIOS[key].only.stages[0], true, false, SCENARIOS[key].only.layouts[0]);
  // The sweep: one configuration (stage 1, full, expand on), every moment once, the browsers alternating (the representative
  // moment, cancel 800 ms, runs in both browsers in the pairwise list).
  Object.keys(SCENARIOS).filter(SWEEP).forEach((key, i) => J(bnames[i % bnames.length], key, 1, true, false, "full"));
  Object.keys(POUR_SCENARIOS).forEach((key, i) => {
    const rows = pairwise({ layout: ALL_LAYOUTS, expand: [true, false], reduced: [false, true], browser: bnames }, { rot: 3 * i });
    for (const r of rows) J(r.browser, key, 0, r.expand, r.reduced, r.layout, true);
  });
  return jobs;
}
if (process.env.MOTION_PLAN) {
  const bn = WANT;
  const count = (jobs) => jobs.reduce((m, j) => ((m[j.key] = (m[j.key] || 0) + 1), m), {});
  const wasFull = FULL;
  const pw2 = count(buildJobs(bn));
  const ls = [...Object.keys(SCENARIOS), ...Object.keys(POUR_SCENARIOS).map((k) => k)];
  console.log(`${wasFull ? "full" : "pairwise"} plan, browsers ${bn.join(",")}:`);
  let tot = 0;
  for (const k of ls) {
    tot += pw2[k] || 0;
    console.log(`  ${k}: ${pw2[k] || 0}`);
  }
  console.log(`  total ${tot}`);
  process.exit(0);
}

const matrix = [];
async function perBrowser([bname, browser]) {
  // Is there a motion system at all? (The base card has none.)
  const probeM = await openMotion({ browser, brew: real(4), expand: true, scale: SCALE });
  const hasMotion = !probeM.noMotion;
  // The card is loaded as an ES module, as Home Assistant loads it (strict mode): an undeclared variable is a ReferenceError.
  const loadErrors = probeM.errors.slice();
  await probeM.close();
  check(`${bname}`, "the card has a motion system (Card.motion)", hasMotion, "Card.motion is missing");
  check(`${bname}`, "the card loads as a module with 0 page errors", loadErrors.length === 0, () => JSON.stringify(loadErrors.slice(0, 3)));
  const jobs = JOBS.filter((j) => j.browser === bname);
  const only = process.env.MOTION_ONLY; // e.g. "stage1 expand=on c" (a run's name contains it)
  const name = ({ key, stage, expand, reduced, layout, pour }) => (pour ? `${bname}${layout === "full" ? "" : " " + layout} pour-over${reduced ? " reduced" : ""} expand=${expand ? "on" : "off"} ${key}` : runName(bname, key, stage, expand, reduced, layout));
  const queue = jobs.filter((j) => !only || (only !== "long" && name(j).includes(only)));
  const worker = async () => {
    for (let j = queue.shift(); j; j = queue.shift()) {
      const { key, stage, expand, reduced, layout, pour } = j;
      matrix.push(name(j));
      if (pour) await runPour(bname, browser, key, expand, layout, reduced);
      else await runOne(bname, browser, key, stage, expand, reduced, layout);
    }
  };
  await Promise.all(Array.from({ length: Number(process.env.MOTION_WORKERS || 2) }, worker)); // pages at once per browser (the fake clock keeps a run deterministic)
  const tLong = Date.now();
  if (!only || only === "long") await longFrames(bname, browser);
  if (process.env.MOTION_TIMES) console.log(`  ${bname}: matrix ${((tLong - started) / 1000).toFixed(0)} s, real-time pass ${((Date.now() - tLong) / 1000).toFixed(0)} s`);
  await browser.close();
}
const JOBS = buildJobs(browsers.map(([n]) => n));
await Promise.all(browsers.map(perBrowser));

for (const M of openRefs) await M.close().catch(() => {});

// ---- report ------------------------------------------------------------
const byCheck = new Map();
for (const f of failures) {
  const k = f.check;
  if (!byCheck.has(k)) byCheck.set(k, []);
  byCheck.get(k).push(f);
}
const secs = ((Date.now() - started) / 1000).toFixed(0);
console.log(`card motion: ${matrix.length} scenario runs, ${groups} assertion groups, ${failures.length} failed, ${secs} s`);
for (const [b, c] of Object.entries(counts)) console.log(`  ${b}: ${c.groups} groups, ${c.groups - c.failed} passed, ${c.failed} failed`);
for (const [k, list] of byCheck) {
  console.log(`FAIL ${k}: ${list.length}x`);
  for (const f of list.slice(0, Number(process.env.MOTION_LINES || 6))) console.log(`   [${f.run}] ${f.detail}`);
}
if (failures.length) process.exit(1);
console.log("card motion: OK");
