// Shared helper of the card motion tests: a real brew card in a fake Home
// Assistant, a live stream feeder, and a deterministic animation driver.
//
// Why a driver: the card animates with WAAPI, and WAAPI runs on the browser's
// real timeline, not on Playwright's fake clock. The page script recorded
// here (installed before the card loads) wraps Element.animate and the
// Animation.currentTime setter, and on every fake animation frame sets every
// unfinished animation to its own accumulated fake time (finishing it, with
// its onfinish / oncancel handler called at once, when it reached its end).
// The frame's probe runs in the same fake requestAnimationFrame, so one
// frame costs one round trip: step(n) = clock.runFor(n frames).
//
// Used by tests/card_motion_test.mjs. The page side is the function pageLib.
import { makePage } from "./pw_helper.mjs";

export const FRAME_MS = 16; // the fake clock's requestAnimationFrame spacing
export const TICK_MS = 250; // the integration's live push

// ---------------------------------------------------------------- page side
// The effective opacity of ``el``: its computed opacity times that of every
// ancestor up to ``root`` / ha-card, each counted once. The computed opacity
// of an SVG element already includes its ``opacity`` attribute, so the
// attribute is not multiplied in again. 0 when not rendered. (Injected into
// the page as text: it must not use anything from this module.)
export function effectiveOpacity(el, root, gcs) {
  let o = 1;
  for (let n = el; n && n !== root; n = n.parentNode || n.host) {
    if (n.nodeType !== 1) continue;
    const cs = gcs(n);
    if (cs.display === "none") return 0;
    if (n === el && cs.visibility === "hidden") return 0;
    o *= parseFloat(cs.opacity);
    if (n.localName === "ha-card") break;
  }
  return o;
}

// Runs in the page, before the card's script. ``opts.record``: wrap the
// animation methods (off for the real-time pass).
function pageLib(opts) {
  const mh = (window.__mh = { opts, recs: [], anims: [], probe: { on: false, samples: [], ids: new WeakMap(), n: 0, events: [], state: null, mark: 0 }, frames: 0 });
  const SWITCH = "switch.coffee_station_brew";
  const TICK = 250;

  // ---- animation recorder
  const byAnim = new WeakMap();
  const curDesc = Object.getOwnPropertyDescriptor(Animation.prototype, "currentTime");
  const origCancel = Animation.prototype.cancel;
  if (opts.record) {
    const origAnimate = Element.prototype.animate;
    Element.prototype.animate = function () {
      const a = origAnimate.apply(this, arguments);
      const rec = { a, base: performance.now() };
      byAnim.set(a, rec);
      mh.recs.push(rec);
      // Held: the animation moves only when the driver sets its time (it
      // would drift on the real timeline otherwise); it reports "running".
      a.pause();
      // What every animation animates (for the reduced-motion check).
      try {
        const props = new Set();
        for (const k of a.effect.getKeyframes()) for (const p of Object.keys(k)) if (!["offset", "easing", "composite", "computedOffset"].includes(p)) props.add(p);
        mh.anims.push({ t: performance.now(), tag: this.localName, cls: String(this.getAttribute("class") || this.getAttribute("data-layer") || "").slice(0, 40), props: [...props], dur: a.effect.getTiming().duration });
      } catch (_e) {
        // an effect without keyframes
      }
      return a;
    };
    Object.defineProperty(Animation.prototype, "currentTime", {
      configurable: true,
      enumerable: curDesc.enumerable,
      get() {
        return curDesc.get.call(this);
      },
      set(v) {
        const r = byAnim.get(this);
        if (r && v != null) r.base = performance.now() - Number(v);
        curDesc.set.call(this, v);
      },
    });
    // The cancel event comes on the browser's next real frame; the card's
    // oncancel handler runs now instead (a removed copy is gone at once).
    const psDesc = Object.getOwnPropertyDescriptor(Animation.prototype, "playState");
    mh.realPlayState = (a) => psDesc.get.call(a);
    Object.defineProperty(Animation.prototype, "playState", {
      configurable: true,
      enumerable: psDesc.enumerable,
      get() {
        const ps = psDesc.get.call(this);
        return ps === "paused" && byAnim.has(this) && !byAnim.get(this).userPaused ? "running" : ps;
      },
    });
    Animation.prototype.cancel = function () {
      const h = this.oncancel;
      const was = this.playState !== "idle";
      origCancel.call(this);
      if (was && h) {
        this.oncancel = null;
        h.call(this, { type: "cancel", target: this });
      }
    };
  }
  const sync = () => {
    if (!opts.record) return;
    const t = performance.now();
    // CSS transitions run on the real timeline too (the card has a few, e.g.
    // on a button's colours): they join the driven animations.
    if (typeof CSSTransition === "function") {
      for (const a of document.getAnimations()) {
        if (a instanceof CSSTransition && !byAnim.has(a)) {
          const rec = { a, base: t - (Number(curDesc.get.call(a)) || 0) };
          byAnim.set(a, rec);
          mh.recs.push(rec);
          a.pause();
        }
      }
    }
    const list = mh.recs.splice(0);
    const keep = [];
    for (const r of list) {
      const a = r.a;
      const ps = a.playState;
      if (ps === "finished" || ps === "idle") continue;
      if (ps === "paused") {
        keep.push(r);
        continue;
      }
      let end;
      try {
        end = a.effect.getComputedTiming().endTime;
      } catch (_e) {
        continue;
      }
      const cur = (t - r.base) * (a.playbackRate || 1);
      if (cur >= end) {
        curDesc.set.call(a, end);
        const h = a.onfinish;
        a.onfinish = null;
        a.finish();
        if (h) h.call(a, { type: "finish", target: a, currentTime: end });
      } else {
        curDesc.set.call(a, Math.max(0, cur));
        keep.push(r);
      }
    }
    mh.recs.push(...keep);
  };
  mh.sync = sync;

  // ---- the brew and the fake Home Assistant
  const lerpAt = (pts, t) => {
    if (!pts.length || t < pts[0][0]) return null;
    let k = 0;
    while (k < pts.length - 1 && pts[k + 1][0] <= t) k++;
    if (k >= pts.length - 1) return pts[pts.length - 1].slice();
    const a = pts[k];
    const b = pts[k + 1];
    const r = (t - a[0]) / (b[0] - a[0] || 1);
    return a.map((v, i) => (i === 0 ? t : +(v + (b[i] - v) * r).toFixed(2)));
  };
  const summaryOf = (b) => {
    const s = Object.assign({}, b, { points: b.profile.length, pressure_points: (b.pressure || []).length });
    delete s.profile;
    delete s.pressure;
    s.throttle = Object.assign({}, b.throttle);
    delete s.throttle.power_measured;
    return s;
  };

  mh.init = (cfg) => {
    mh.NEW = cfg.brew;
    mh.PREV = Object.assign(JSON.parse(JSON.stringify(cfg.brew)), { id: "01PREVIOUSBREW0000000000000", start: new Date(Date.parse(cfg.brew.start) - 26 * 3600 * 1000).toISOString() });
    if (cfg.pour) {
      mh.POUR = cfg.pour;
      mh.POURPREV = Object.assign(JSON.parse(JSON.stringify(cfg.pour)), { id: "01PREVPOUROVER00000000000", start: new Date(Date.parse(cfg.pour.start) - 26 * 3600 * 1000).toISOString() });
    }
    mh.expand = cfg.expand;
    mh.maxPressure = cfg.maxPressure;
    mh.detailDelay = 450; // the stored brew's detail after live_end (provisional -> detail)
    mh.switchOn = false;
    mh.liveCb = null;
    mh.stream = null;
    mh.card = null;
  };
  mh.hass = () => ({
    language: "en",
    locale: { language: "en", number_format: "language" },
    states: { [SWITCH]: { entity_id: SWITCH, state: mh.switchOn ? "on" : "off", attributes: { friendly_name: "Brew" } } },
    entities: { [SWITCH]: { entity_id: SWITCH, platform: "coffee_assistant", translation_key: "brew" } },
    devices: {},
    connection: {
      subscribeMessage: async (cb, msg) => {
        if (/subscribe_live$/.test(msg.type)) {
          mh.liveCb = cb;
          Promise.resolve().then(() => mh.onSubscribe && mh.onSubscribe());
        }
        return () => {};
      },
      addEventListener() {},
      removeEventListener() {},
    },
    callWS: async (m) => {
      if (/\/brews$/.test(m.type)) return { brews: mh.brews.map(summaryOf), pressure: mh.maxPressure != null ? { max_pressure: mh.maxPressure } : {} };
      if (/\/brew$/.test(m.type)) {
        const b = mh.details[m.brew_id];
        if (b === mh.NEW && mh.detailDelay) await new Promise((r) => setTimeout(r, mh.detailDelay));
        return { brew: b };
      }
      return {};
    },
    callService: async (domain, service) => {
      if (domain === "switch") mh.setSwitch(service === "turn_on");
    },
  });
  mh.pushHass = () => {
    if (mh.card) mh.card.hass = mh.hass();
  };
  mh.send = (msg) => {
    if (mh.liveCb) mh.liveCb(msg);
  };
  mh.readyMsg = (ready) =>
    ready
      ? { type: "live_ready", ready: true, dose: mh.NEW.dose, target: mh.NEW.target, target_source: mh.NEW.target_source, basic_mode: false }
      : { type: "live_ready", ready: false, dose: null, basic_mode: false };
  mh.setSwitch = (on) => {
    mh.switchOn = on;
    mh.pushHass();
    // The integration answers the switch with live_ready.
    setTimeout(() => mh.send(mh.readyMsg(on)), 40);
  };

  // A fresh card in a given state (its subscription starts with that
  // snapshot, so nothing animates): stored | stored-new | ready | live@<t>.
  mh.mount = (stage) => {
    mh.stop();
    const liveAt = /^live@([\d.]+)$/.exec(stage);
    mh.brews = stage === "stored-new" ? [mh.NEW, mh.PREV] : [mh.PREV];
    mh.details = { [mh.PREV.id]: mh.PREV, [mh.NEW.id]: mh.NEW };
    // Pour-over: the stored list of two pour-over brews (the newer first).
    if (stage === "mix-stored") {
      mh.brews = [mh.NEW, mh.POUR];
      mh.details = { [mh.NEW.id]: mh.NEW, [mh.POUR.id]: mh.POUR };
    }
    if (stage === "pour-stored") {
      mh.brews = [mh.POUR, mh.POURPREV];
      mh.details = { [mh.POUR.id]: mh.POUR, [mh.POURPREV.id]: mh.POURPREV };
    }
    mh.switchOn = stage === "ready" || !!liveAt;
    mh.onSubscribe = () => {
      if (liveAt) mh.startStream(Number(liveAt[1]));
      else mh.send({ type: "live_idle" });
      // A pour-over recipe is chosen: the integration tells the card so before "Prepare brew" (live_pour, phase ready).
      if (stage === "pour-stored") mh.send(mh.pourMsg("ready"));
      mh.send(mh.readyMsg(mh.switchOn));
    };
    if (mh.card) mh.card.remove();
    const c = document.createElement("coffee-assistant-brew-card");
    c.setConfig({ type: "custom:coffee-assistant-brew-card", grid_options: { columns: "full", rows: "auto" }, expand_when_active: mh.expand });
    mh.card = c;
    document.getElementById("box").appendChild(c);
    window.__card = c;
    c.hass = mh.hass();
  };
  // The stored list and the brew's detail are in.
  mh.loaded = () => {
    const c = mh.card;
    if (!c || !c._brews || !c._brews.length) return false;
    const d = c._cache.get(c._brews[c._index].id);
    return !!d && !d.provisional;
  };
  mh.stop = () => {
    if (mh.stream) clearInterval(mh.stream.timer);
    mh.stream = null;
  };

  // live_start (everything up to t0), then live_points every tick, then the end.
  mh.startStream = (t0) => {
    const NEW = mh.NEW;
    const prof = NEW.profile;
    const press = NEW.pressure || [];
    const power = (NEW.throttle && NEW.throttle.power) || [];
    const meas = (NEW.throttle && NEW.throttle.power_measured) || [];
    const tEnd = prof[prof.length - 1][0] + 0.5;
    const st = { t: t0, sent: 0, sentP: 0, sentPow: 0, sentMeas: 0, throttleSent: false };
    const take = (arr, key, t) => {
      const out = [];
      while (st[key] < arr.length && arr[st[key]][0] <= t) out.push(arr[st[key]++]);
      return out;
    };
    const current = (t) => {
      const now = lerpAt(prof, t) || [t, 0, 0];
      const tail = t >= NEW.duration;
      const pq = lerpAt(press, t);
      return {
        weight: now[1],
        flow: now[2],
        timer: tail ? NEW.duration : t,
        elapsed: tail ? NEW.duration : t,
        phase: tail ? "tail" : "brewing",
        stop: tail ? NEW.duration : null,
        cut: null,
        target: NEW.target,
        target_source: NEW.target_source,
        // (No pressure keys at all without a pressure sensor: their presence turns the pressure axis on.)
        ...(NEW.pressure ? { pressure: pq ? pq[1] : null, pressure_lost: null } : {}),
      };
    };
    const liveThrottle = () => {
      const th = Object.assign({}, NEW.throttle, { relay_offset: NEW.relay_offset });
      delete th.power;
      delete th.power_measured;
      return th;
    };
    const hasPump = !!(NEW.throttle && NEW.throttle.pump);
    const msgAt = (t, first) => {
      const m = Object.assign({}, current(t));
      const pts = take(prof, "sent", t);
      const next = prof[st.sent];
      m.open_point = next && next[0] <= t + TICK / 1000 ? lerpAt(prof, t) : null;
      if (NEW.pressure) m.pressure_points = take(press, "sentP", t);
      if (hasPump && t >= 0.5) {
        // The pump throttle's record arrives with the relay start (a moment in).
        if (!st.throttleSent) {
          m.throttle = liveThrottle();
          st.throttleSent = true;
          m.power_points = take(power, "sentPow", t);
          m.power_reset = true;
          if (meas.length) {
            m.measured_points = take(meas, "sentMeas", t);
            m.measured_reset = true;
          }
        } else {
          m.power_points = take(power, "sentPow", t);
          if (meas.length) m.measured_points = take(meas, "sentMeas", t);
        }
      } else if (first) {
        m.throttle = null;
        m.power_points = [];
        m.power_reset = true;
      }
      // The profile run's phase list (the backend's live_start / live_points keys): whole, when it changed; the phase count once.
      const phases = NEW.throttle && NEW.throttle.phases;
      if (Array.isArray(phases) && phases.length && t >= 0.5) {
        const known = phases.filter((e) => e[0] <= t);
        if (known.length !== st.phSent) {
          st.phSent = known.length;
          m.profile_phases = known;
        }
        if (!st.phCount) {
          st.phCount = true;
          m.profile_phase_count = phases.filter((e) => e[2] != null).length;
        }
      }
      if (first) {
        Object.assign(m, { type: "live_start", live_format: 2, start: NEW.start, start_ts: Date.parse(NEW.start) / 1000, dose: NEW.dose, points: pts, ...(mh.maxPressure != null ? { max_pressure: mh.maxPressure } : {}), flow_phases: [], pressure_phases: [] });
      } else {
        m.type = "live_points";
        m.points = pts;
      }
      return m;
    };
    mh.send(msgAt(t0, true));
    const timer = setInterval(() => {
      st.t += TICK / 1000;
      if (st.t >= tEnd) {
        clearInterval(timer);
        mh.stream = null;
        mh.endBrew();
        return;
      }
      mh.send(msgAt(st.t, false));
    }, TICK);
    mh.stream = { timer, st };
  };
  // The brew's end as the integration sends it: the switch off, live_ready
  // false, live_end with the stored summary.
  mh.endBrew = () => {
    mh.brews = [mh.NEW, mh.PREV];
    mh.switchOn = false;
    mh.pushHass();
    mh.send(mh.readyMsg(false));
    mh.send({ type: "live_end", brew_id: mh.NEW.id, brew: summaryOf(mh.NEW) });
  };
  // ---- the pour-over run (live_pour messages): "Prepare brew" on -> the
  // ready view, the run's snapshots every tick, the end ("done").
  const pourSteps = (state) => mh.POUR.pours.map((p, i, a) => ({ n: p.n, start: p.start, target: p.target, flow_min: p.flow_min, flow_max: p.flow_max, last: i === a.length - 1, ...state(p, i) }));
  const pourBase = () => ({ type: "live_pour", entry_id: "e", recipe: mh.POUR.recipe, temperature: mh.POUR.temperature, ratio: 15, time_window: mh.POUR.time_window, ref_dose: mh.POUR.dose, weight: 0, signal: true, discarded: null, bean: mh.POUR.bean, grind: mh.POUR.grind, grind_step: mh.POUR.grind_step });
  const pourTotal = () => mh.POUR.pours[mh.POUR.pours.length - 1].target;
  mh.pourMsg = (phase, t) => {
    const P = mh.POUR;
    if (phase === "ready") return { ...pourBase(), phase: "ready", dose: null, total: pourTotal(), steps: pourSteps(() => ({ state: "pending" })), brew_id: null };
    const pts = P.profile.filter((q) => q[0] <= t);
    const now = lerpAt(P.profile, t) || [t, 0, 0];
    const k = Math.max(0, P.pours.findLastIndex((p) => p.start <= t));
    const steps = pourSteps((p, i) => ({ state: phase === "done" || i < k ? "done" : i === k ? "current" : "pending", actual_start: phase === "done" || i <= k ? p.actual_start : null, end_weight: null, flow_mean: null }));
    if (phase === "done") return { ...pourBase(), phase: "done", dose: P.dose, dose_known: true, total: pourTotal(), steps, elapsed: P.duration, water: P.yield, end_reason: "finish", window_state: "within", flow: null, pours: P.pours.length, brew_id: P.id };
    const nx = P.pours[k + 1];
    return { ...pourBase(), phase: "running", dose: P.dose, dose_known: true, total: pourTotal(), steps, elapsed: t, water: now[1], pour: k + 1, pours: P.pours.length, target: P.pours[k].target, deviation: 0, progress: 0.5, pour_start: P.pours[k].start, next_in: nx ? nx.start - t : null, flow: now[2], flow_min: P.pours[k].flow_min, flow_max: P.pours[k].flow_max, brew_id: null, point: now, profile: pts.concat([now]) };
  };
  // The countdown before a run: "ready" with the seconds left (every tick), then the run starts at 0.
  mh.pourCountdown = (total = 5) => {
    const P = mh.POUR;
    let left = total;
    const send = () => mh.send({ ...mh.pourMsg("ready"), dose: P.dose, dose_source: "auto", countdown: true, countdown_total: total, countdown_left: left });
    send();
    const timer = setInterval(() => {
      left = Math.max(0, left - TICK / 1000);
      if (left <= 0) {
        clearInterval(timer);
        mh.pourRun(0);
      } else send();
    }, TICK);
    mh.stream = { timer, st: { t: -left } };
  };
  // Pour-over stage "mix-stored": an espresso and a pour-over brew in one list (the newer first).
  mh.pourReady = () => {
    mh.setSwitch(true);
    setTimeout(() => mh.send(mh.pourMsg("ready")), 45);
  };
  mh.pourRun = (t0 = 0) => {
    let t = t0;
    mh.send(mh.pourMsg("running", t));
    const timer = setInterval(() => {
      t += TICK / 1000;
      mh.send(mh.pourMsg("running", t));
    }, TICK);
    mh.stream = { timer, st: { t } };
  };
  // The run goes on from ``t0`` with the weight rising past the axis (a steady 100 g/s up to 380 g): the axis has to grow.
  mh.pourGrow = (t0) => {
    mh.stop();
    let t = t0;
    const base = mh.POUR.profile.filter((q) => q[0] < t0);
    const grown = [];
    const send = () => {
      const m = mh.pourMsg("running", t);
      // (A steady pour of 100 g/s to 380 g: the weight and its figure move on, no leap; it passes the 300 g axis.)
      const w = 46 + Math.min(334, 100 * (t - t0));
      m.water = w;
      m.flow = 9;
      m.point = [t, w, 9];
      grown.push(m.point);
      m.profile = base.concat(grown);
      mh.send(m);
    };
    send();
    const timer = setInterval(() => {
      t += TICK / 1000;
      send();
    }, TICK);
    mh.stream = { timer, st: { t } };
  };
  mh.pourEnd = () => {
    mh.stop();
    mh.switchOn = false;
    mh.pushHass();
    mh.send(mh.readyMsg(false));
    mh.send(mh.pourMsg("done", mh.POUR.duration));
  };
  mh.pourView = () => !!mh.card._pourView();
  // Skips a running pour-over replay to ``left`` s before its end.
  // ``frames`` > 1: the clock is fast-forwarded over that many frames (the marker runs, it does not leap).
  mh.pourReplaySeek = (left, frames = 1) => {
    const r = mh.card._preplay;
    if (!r) return false;
    const to = performance.now() - (r.end - left) * 1000;
    if (frames <= 1) r.startedAt = to;
    else mh.seek = { r, per: (r.startedAt - to) / frames, left: frames };
    return true;
  };
  mh.clickReplay = () => mh.card.shadowRoot.querySelector(".nav .replay").click();
  mh.clickStop = () => mh.card.shadowRoot.querySelector(".nav .replay").click();
  // Skip a running replay forward to t s (the replay runs on the card's clock).
  mh.replaySeek = (t) => {
    const l = mh.card._live;
    if (!l || !l.replay) return;
    l.startedAt = performance.now() - t * 1000;
    mh.card._replayTick();
    l.drawT = Math.max(0, t - 0.6);
  };
  mh.replayDone = () => !(mh.card && mh.card._live && mh.card._live.replay);
  mh.liveDone = () => !(mh.card && mh.card._live);

  // Nothing moves any more: no running animation, no glide, no surface morph.
  mh.busy = () => {
    sync();
    const c = mh.card;
    if (mh.recs.some((r) => r.a.playState === "running" || r.a.playState === "pending")) return true;
    if (!c) return false;
    return !!(c._geoTw || c._ticksAnimating || c._xPhase === "expanding" || c._xPhase === "collapsing" || c._holdExpanded);
  };

  // ---- the per-frame probe (one sample per animation frame)
  const HTML_SEL = [".badge", ".recipe-chip", ".brew-switch", ".nav .delete", ".nav .replay", ".nav .prev", ".nav .next", ".nav .pos", ".when", ".detail", ".note", ".title-text", ".stat", ".legend .key", ".basic-hint", ".message", ".chart"];
  const norm = (t) => (t || "").replace(/\s+/g, " ").trim();
  const probe = () => {
    const card = mh.card;
    if (!card || !card.shadowRoot) return;
    const root = card.shadowRoot;
    // What the eye sees of an element: its own computed opacity times its
    // ancestors' up to ha-card (effectiveOpacity).
    const eff = (el) => window.__effOf(el, root, getComputedStyle);
    const keyOf = (el) => {
      for (const s of HTML_SEL) {
        if (el.matches(s)) {
          if (s === ".stat") return "tile:" + norm(el.querySelector(".label") && el.querySelector(".label").textContent);
          if (s === ".chart") return "chart";
          if (s.startsWith(".nav")) return "nav:" + s.slice(5);
          return s + ":" + norm(el.textContent).slice(0, 60);
        }
      }
      return null;
    };
    const svgKey = (el) => {
      if (el.closest("defs,clipPath")) return null;
      if (el.closest('[data-layer="hover"]')) return null;
      const a = (n) => el.getAttribute(n) || "";
      // (A value that follows the clock - the pour-over "now" figures, the countdown - is one piece whatever number it shows, as a tile is by its label.)
      if (el.tagName === "text" && /^(now-weight|now-flow|countdown-left)$/.test(a("data-role"))) return "text:value:" + a("data-role");
      // (No anchor in the key: a label that changes its anchor - it dodges the plot's edge - is the same piece, moving.)
      // (A phase name or a pour number is one piece by its text: running or done changes its look, not the piece.)
      // (By its phase: a name cut shorter or longer as the plot's scale moves is the same piece.)
      if (el.tagName === "text" && a("data-role") === "phase-name") return "text:phase-name:" + a("data-phase");
      if (el.tagName === "text") return "text:" + a("fill").slice(0, 20) + ":" + norm(el.textContent);
      if (el.tagName === "line" && !a("data-role") && !a("stroke-dasharray")) return null; // grid lines (their labels carry them)
      if (a("data-role") === "time-mark" || a("data-role") === "time-mark-low") return a("data-role") + ":" + a("data-v");
      return [el.tagName, a("stroke"), a("fill"), a("stroke-width"), a("stroke-dasharray"), a("data-role"), a("r")].join("|");
    };
    const now = performance.now();
    const items = {};
    const pos = [];
    const add = (key, o, r, kind) => {
      if (!key) return;
      const it = items[key] || (items[key] = { o: 0 });
      if (o > it.o) {
        it.o = o;
        it.x = r.left;
        it.y = r.top;
        it.kind = kind;
      }
    };
    // The real card and any copy of it fading out: what the eye sees.
    const cards = Array.from(root.querySelectorAll("ha-card"));
    const all = (sel) => cards.flatMap((c) => Array.from(c.querySelectorAll(sel)));
    for (const el of all(HTML_SEL.join(","))) {
      const k = keyOf(el);
      const r = el.getBoundingClientRect();
      const o = eff(el);
      add(k, o, r, "html");
      if (o > 0.05 && k) pos.push({ el, k, x: r.left, y: r.top });
    }
    for (const el of all(".chart svg text, .chart svg path, .chart svg circle, .chart svg line")) {
      const k = svgKey(el);
      if (!k) continue;
      const o = eff(el);
      const r = el.getBoundingClientRect();
      add("svg:" + k, o, r, el.tagName === "text" ? "label" : "svg");

    }
    for (const c of cards) add("card", eff(c), c.getBoundingClientRect(), "html");
    const g = card._geo && card._geo.shown;
    const sample = { t: now, items, geo: g ? { t: g.tMax, f: g.fMax, w: g.wMax, h: g.chartH } : null };
    sample.shown = g ? { ...g } : null;
    sample.target = card._geo ? { ...card._geo.target } : null;
    const P = mh.probe;
    const st = `${card._xPhase}|${card._live ? (card._live.replay ? "replay" : "live") : "none"}`;
    sample.state = st;
    sample.xPhase = card._xPhase;
    sample.mode = card._live ? (card._live.replay ? "replay" : "live") : card._ready ? "ready" : "stored";
    if (st !== P.state) {
      P.events.push({ t: now, from: P.state, to: st });
      P.state = st;
    }
    // The same element: its position per instance (a jump is judged afterwards).
    sample.inst = {};
    const idOf = (el) => {
      let id = P.ids.get(el);
      if (!id) P.ids.set(el, (id = ++P.n));
      return id;
    };
    for (const p of pos) sample.inst[idOf(p.el)] = [p.k, Math.round(p.x * 10) / 10, Math.round(p.y * 10) / 10, p.o == null ? 1 : +p.o.toFixed(3)];
    // Every element (HTML pieces and chart labels) by identity: key, opacity
    // seen, place - so that a new element appearing next to a visible copy of
    // the same text (a ghost) is told from the ghost fading (a pop is judged afterwards).
    sample.els = {};
    for (const el of all(HTML_SEL.join(","))) {
      const k = keyOf(el);
      if (!k) continue;
      const o = eff(el);
      if (o <= 0.01) continue;
      const r = el.getBoundingClientRect();
      sample.els[idOf(el)] = [k, +o.toFixed(3), Math.round(r.left * 10) / 10, Math.round(r.top * 10) / 10];
    }
    for (const el of all(".chart svg text")) {
      const k = svgKey(el);
      if (!k) continue;
      const o = eff(el);
      if (o <= 0.01) continue;
      const r = el.getBoundingClientRect();
      sample.els[idOf(el)] = ["svg:" + k, +o.toFixed(3), Math.round(r.left * 10) / 10, Math.round(r.top * 10) / 10];
    }
    // Pressure and weight ticks on the flow grid: |label y - base - nearest
    // horizontal grid line y| in SVG units, for every label at opacity > 0.5.
    // (base: the flow label's own offset to its line, as the stored view has it.)
    for (const [role, offKey, nKey] of [["pressure-tick", "tickOff", "tickN"], ["weight-tick", "wOff", "wN"]]) {
      sample[offKey] = null;
      sample[nKey] = 0;
      for (const el of all(`.chart svg text[data-role="${role}"]`)) {
        if (eff(el) <= 0.5) continue;
        const fr = el.closest('g[data-layer="frame"]') || el.parentNode;
        const lines = [...fr.querySelectorAll("line:not([data-role])")].filter((l) => l.getAttribute("y1") === l.getAttribute("y2") && l.getAttribute("stroke") === "var(--divider-color)").map((l) => parseFloat(l.getAttribute("y1")));
        const left = [...fr.querySelectorAll("text:not([data-role])")].filter((t) => t.getAttribute("text-anchor") === "end");
        if (!lines.length || !left.length) continue;
        const base = parseFloat(left[0].getAttribute("y")) - lines[0];
        const ly = parseFloat(el.getAttribute("y")) - base;
        sample[nKey]++;
        sample[offKey] = Math.max(sample[offKey] || 0, Math.min(...lines.map((y) => Math.abs(ly - y))));
      }
    }
    // Time labels: the text is the tick value + "s", x = the drawn scale's
    // x(v); each visible label has its upper mark at the same x and opacity
    // (and the lower one with a pump band).
    sample.tN = 0;
    sample.tBad = [];
    sample.mN = 0;
    sample.mBad = [];
    // (The espresso chart's SVG or the pour-over chart's: they draw the same frame; ``pad`` is the chart's own.)
    const esSvg = (card._es && card._es.svg) || (card._pc && card._pc.svg);
    const gs = card._geo;
    if (esSvg && gs) {
      const pad = gs.pad || { left: 36, bottom: 24 };
      const plotW = Math.max(10, gs.width - pad.left - gs.shown.padRight);
      const tMin = gs.shown.tMin || 0;
      const labels = [...esSvg.querySelectorAll('text[data-role="time-tick"]')];
      const marks = [...esSvg.querySelectorAll('line[data-role="time-mark"]')];
      const marksLow = [...esSvg.querySelectorAll('line[data-role="time-mark-low"]')];
      const op = (el) => (el.hasAttribute("opacity") ? +el.getAttribute("opacity") : 1);
      const bottom = gs.shown.chartH - pad.bottom - gs.shown.band;
      for (const el of labels) {
        if (eff(el) <= 0.01) continue;
        const v = parseFloat(el.getAttribute("data-v"));
        // (A label below a minute is whole seconds, from a minute on m:ss: the card's own label rule.)
        const want = v < 60 ? card._fmt(v, 0) + "s" : `${Math.floor(v / 60)}:${String(v % 60).padStart(2, "0")}`;
        // (The label is on the shown clock, the drawn window on the stored one: ``off`` s apart.)
        const xWant = pad.left + ((v - (gs.shown.off || 0) - tMin) / (gs.shown.tMax - tMin)) * plotW;
        const x = parseFloat(el.getAttribute("x"));
        sample.tN++;
        if (el.textContent !== want || !Number.isInteger(v) || Math.abs(x - xWant) > 0.01) sample.tBad.push({ v, text: el.textContent, x: +x.toFixed(2), xWant: +xWant.toFixed(2) });
        sample.mN++;
        const dv = el.getAttribute("data-v");
        const m = marks.find((q) => q.getAttribute("data-v") === dv && q.closest("svg") === el.closest("svg"));
        const off = m ? Math.abs(+m.getAttribute("x1") - x) : Infinity;
        const len = m ? +m.getAttribute("y2") - +m.getAttribute("y1") : 0;
        if (!m || off > 1e-9 || m.getAttribute("x1") !== m.getAttribute("x2") || Math.abs(op(m) - op(el)) > 1e-9 || Math.abs(len - 5) > 1e-9 || Math.abs(+m.getAttribute("y2") - bottom) > 0.01)
          sample.mBad.push({ v, mark: !!m, off, len, y2: m ? +m.getAttribute("y2") : null, bottom: +bottom.toFixed(2) });
        if (gs.shown.band > 0.5) {
          const lo = marksLow.find((q) => q.getAttribute("data-v") === dv && q.closest("svg") === el.closest("svg"));
          // (A lower mark with a pump band: same x, same opacity.)
          if (lo && (Math.abs(+lo.getAttribute("x1") - x) > 1e-9 || Math.abs(op(lo) - op(el)) > 1e-9)) sample.mBad.push({ v, lower: true, off: Math.abs(+lo.getAttribute("x1") - x) });
        }
      }
      for (const m of marks) {
        if (eff(m) <= 0.01) continue;
        const v = m.getAttribute("data-v");
        if (!labels.some((q) => q.getAttribute("data-v") === v && q.closest("svg") === m.closest("svg") && eff(q) > 0.01)) sample.mBad.push({ v: +v, orphanMark: true });
      }
    }
    // The chart's pieces against the chart box and the plot (the bounds rules of analyse): every piece seen
    // (opacity > 0.05) with its box in the SVG's own units. ``bad``: what lies outside its own legitimate room -
    // any piece outside the chart box; a curve, a dot, a band or a zone outside the plot (what a clip path cuts is
    // not counted: the clip is the plot). ``cp``: the places of the pieces that come and go, for the origin rule.
    sample.bad = [];
    sample.cp = {};
    {
      const gs2 = card._geo;
      const TOL = 1.5;
      const none = { getAttribute: () => "" };
      const curSvg = (card._es && card._es.svg) || (card._pc && card._pc.svg);
      for (const el of all(".chart svg text, .chart svg rect, .chart svg circle, .chart svg path, .chart svg line")) {
        if (el.closest("defs,clipPath") || el.closest('[data-layer="hover"]')) continue;
        const o = eff(el);
        if (o <= 0.05) continue;
        const svg = el.closest("svg");
        const vb = svg.viewBox && svg.viewBox.baseVal;
        const sr = svg.getBoundingClientRect();
        if (!vb || !vb.width || !sr.width) continue;
        // (Per axis: a card copy that morphs between two sizes is scaled by x and y on its own.)
        const scx = sr.width / vb.width;
        const scy = sr.height / vb.height;
        const r = el.getBoundingClientRect();
        const b = [(r.left - sr.left) / scx, (r.top - sr.top) / scy, (r.right - sr.left) / scx, (r.bottom - sr.top) / scy];
        const role = el.getAttribute("data-role") || "";
        const layer = (el.closest("[data-layer]") || none).getAttribute("data-layer");
        const clipped = !!el.closest("[clip-path]");
        // (Old: a copy of the chart that was there before, fading out - its own geometry, not the drawn one's.)
        const old = svg !== curSvg || svg.classList.contains("m-chart-copy") || /^(copy|out|exit)$/.test((el.closest('[data-layer="copy"],[data-layer="out"],[data-layer="exit"]') || none).getAttribute("data-layer") || "");
        const tag = el.tagName;
        const axis = /^(time-tick|weight-tick|pressure-tick)$/.test(role) || /^time-mark/.test(role) || layer === "frame" || /^time-marks/.test(layer || "");
        const cls = axis ? "axis" : tag === "path" ? (/^pump/.test(role) ? "band-curve" : "curve") : tag === "text" ? "text" : tag === "line" ? "line" : "shape";
        const sw = parseFloat(el.getAttribute("stroke-width")) || 0;
        const key = `${tag}|${role}|${el.getAttribute("data-pour") || ""}|${tag === "text" ? norm(el.textContent) : ""}`;
        // (A clip path cuts a curve at the plot's edge: what the eye sees is inside, so a curve is judged by its full path -
        // a weight line that runs over the plot's top is cut there, which is the fault. Not while a range glides: the
        // plot is clipped then on purpose and the path may reach beyond it for a moment.)
        const gliding = !!card._geoTw || !!card._cg || (card._liveAxes && Object.values(card._liveAxes).some((a) => a && a.t0 != null));
        const judged = !clipped || (cls === "curve" && !gliding);
        // (An axis label or line is judged while it is seen well, above half: the ticks of an old range fade out on their way.)
        // (A path with no extent - an empty curve - has nothing to judge.)
        // (An axis label or line is judged at full strength: one on its way in or out - a tick of the old range - is not..)
        if (judged && (cls !== "axis" || o > 0.999) && b.every(Number.isFinite) && (b[2] - b[0] > 0.01 || b[3] - b[1] > 0.01)) {
          // (An axis label or line may reach past the box by up to a label's half height: while the scale glides, the tick of an old range fades out above or below the plot's edge.)
          // (A dot stands on the plot's edge with half of itself outside: the start of a curve at 0.)
          const t = TOL + sw / 2 + (cls === "axis" ? 7 : 0) + (tag === "circle" ? (b[2] - b[0]) / 2 : 0);
          if (!clipped && (b[0] < -t || b[1] < -t || b[2] > vb.width + t || b[3] > vb.height + t)) sample.bad.push(["box", key, +o.toFixed(2), ...b.map((v) => Math.round(v * 10) / 10)]);
          else if (gs2 && !old && (cls === "curve" || cls === "shape")) {
            const pd = gs2.pad;
            const pl = pd.left;
            const pr = gs2.width - gs2.shown.padRight;
            // (The running phase's dot belongs to its name, in the names' strip above the plot.)
            const pt = pd.top - (role === "phase-dot" ? pd.strip || 0 : 0);
            const pb = gs2.shown.chartH - pd.bottom - gs2.shown.band;
            // (A curve's data may start before the axis's 0: the clip cuts it at the plot's left edge, so the left is not judged for a clipped curve.)
            if ((!clipped && b[0] < pl - t) || b[2] > pr + t || b[1] < pt - t || b[3] > pb + t) sample.bad.push(["plot", key, +o.toFixed(2), ...b.map((v) => Math.round(v * 10) / 10)]);
          }
        }
        if (cls === "text" || cls === "shape") sample.cp[idOf(el)] = [key, +o.toFixed(3), Math.round(((b[0] + b[2]) / 2) * 10) / 10, Math.round(((b[1] + b[3]) / 2) * 10) / 10];
      }
    }
    // Replay pieces and the stored curves (for the specific assertions).
    // (The espresso chart's elements or the pour-over chart's: ``ghost`` and ``flow`` are named alike.)
    const es = card._es || card._pc;
    const gh = es && (es.ghost || (es.els && es.els.ghost)) && (es.ghost || es.els.ghost).isConnected ? es.ghost || es.els.ghost : null;
    sample.ghostO = gh ? eff(gh) : null;
    sample.flowO = es && es.els && es.els.flow && es.els.flow.isConnected ? eff(es.els.flow) : null;
    const exitG = esSvg && esSvg.querySelector('[data-layer="exit"]');
    sample.exitO = exitG ? eff(exitG) : null;
    const outG = esSvg && esSvg.querySelector('[data-layer="out"]');
    sample.outO = outG ? eff(outG) : null;
    // Every visible flow / weight curve in any layer (copies included): its path.
    if (P.curves) {
      sample.curves = [];
      for (const el of all(".chart svg path")) {
        const k = el.getAttribute("stroke-width") === "2.25" ? "flow" : el.getAttribute("stroke-dasharray") === "4 3" ? "weight" : null;
        if (!k) continue;
        const o = eff(el);
        if (o > 0.05) sample.curves.push({ k, o: +o.toFixed(3), d: el.getAttribute("d") });
      }
    }
    P.samples.push(sample);
  };
  mh.probeOnce = probe;

  // ---- the frame loop (fake requestAnimationFrame)
  const loop = () => {
    mh.frames++;
    if (mh.seek && mh.seek.left-- > 0) mh.seek.r.startedAt -= mh.seek.per;
    sync();
    // The probe samples after every other animation-frame callback of this frame (the card's drawing among them): in
    // a timer of this very instant, which the fake clock runs after the frame's callbacks, so that no frame is seen
    // before the card's drawing and the next one after it, whatever the order in which they were registered.
    if (mh.probe.on) {
      setTimeout(() => {
        sync();
        try {
          probe();
        } catch (e) {
          mh.probe.err = mh.probe.err || String(e && e.stack || e);
        }
      }, 0);
    }
    requestAnimationFrame(loop);
  };
  mh.startLoop = () => {
    if (!mh.looping) {
      mh.looping = true;
      requestAnimationFrame(loop);
    }
  };
  mh.reset = () => {
    const P = mh.probe;
    P.samples = [];
    P.events = [];
    P.state = null;
    P.mark = 0;
    mh.anims = [];
  };
}

// ---------------------------------------------------------------- node side
// The summary shape the card's list holds is built in the page; this opens a
// page with the card's script and the harness.
//   o.browser   a Playwright browser (chromium or webkit)
//   o.brew      the stored brew (detail) the stream and the list are made from
//   o.expand    expand_when_active
//   o.reduced   prefers-reduced-motion: reduce
//   o.scale     Card.motion.scale (4 = the mockup's 0.25x)
//   o.width, o.height  the viewport (default 1180 x 820); o.slot  the slot's width in px
//   o.fake      fake clock (default); false = real time, no animation driver
export async function openMotion(o) {
  const fake = o.fake !== false;
  const init = `window.__effOf = ${effectiveOpacity.toString()};(${pageLib.toString()})(${JSON.stringify({ record: fake })})`;
  const { ctx, page, errors } = await makePage(o.browser, 900, { reducedMotion: !!o.reduced, init });
  if (fake) {
    await page.clock.install({ time: 0 });
    // Paused: time moves only when the test plays frames (else it flows with real time).
    // After install the fake clock still runs with real time until it is paused,
    // and pauseAt() throws for a time already passed. Pausing at the clock's own
    // current time plus a margin of ten minutes (far above any stall of the two
    // calls, even on a loaded machine) cannot land in the past, so no retry is
    // needed. Nothing depends on the absolute time: the card and the harness
    // only use differences of performance.now() / Date.now().
    const nowMs = await page.evaluate(() => Date.now());
    await page.clock.pauseAt(nowMs + 600000);
  }
  // The slot is as wide as the expanded layer (a full-width dashboard card,
  // 16 px inset): the surface morphs in place, as the card does on a tablet.
  await page.setViewportSize({ width: o.width || 1180, height: o.height || 820 });
  // ``o.slot``: a narrower slot (px) in the viewport (a dashboard column; the
  // expanded layer is then wider than the slot); default as wide as the layer.
  await page.evaluate(({ w, slot }) => {
    document.getElementById("box").style.cssText = `width:${slot || w - 32}px;margin:16px`;
  }, { w: o.width || 1180, slot: o.slot || 0 });
  const page2 = page;
  const errs = errors;
  const has = await page2.evaluate(() => !!(window.__mh && customElements.get("coffee-assistant-brew-card")));
  if (!has) throw new Error("the card or the page harness did not load");
  const motionOk = await page2.evaluate((scale) => {
    const C = customElements.get("coffee-assistant-brew-card");
    if (!C.motion) return false;
    C.motion.scale = scale;
    return true;
  }, o.scale || 1);
  // (A card without .motion is the base card: it runs on, flagged, so a test
  // reports what it does instead of crashing.)
  await page2.evaluate((cfg) => {
    window.__mh.init(cfg);
  }, { brew: o.brew, pour: o.pour || null, expand: !!o.expand, maxPressure: Array.isArray(o.brew.pressure) ? 9 : null });
  if (fake) await page2.evaluate(() => window.__mh.startLoop());

  const M = {
    page: page2,
    ctx,
    errors: errs,
    noMotion: !motionOk,
    fake,
    frames: 0,
    ev: (fn, arg) => page2.evaluate(fn, arg),
    // Plays n animation frames (the fake clock); the loop in the page syncs
    // the animations and probes in each one.
    async step(n = 1) {
      M.frames += n;
      await page2.clock.runFor(FRAME_MS * n);
    },
    // Plays frames until pred (a page function) is true; at most max frames, then throws.
    async until(pred, arg, max = 3000, batch = 2) {
      for (let i = 0; i < max; i += batch) {
        if (await page2.evaluate(pred, arg)) return i;
        await M.step(batch);
      }
      throw new Error(`until: not reached in ${max} frames: ${String(pred).replace(/\s+/g, " ").slice(0, 120)}`);
    },
    async mount(stage) {
      await page2.evaluate((s) => window.__mh.mount(s), stage);
      await M.until(() => window.__mh.loaded(), null, 400);
      await M.step(6);
      await M.settle();
    },
    // Until nothing moves any more.
    async settle(max = 3000) {
      return M.until(() => !window.__mh.busy(), null, max);
    },
    async stepMs(ms) {
      await M.step(Math.max(1, Math.round(ms / FRAME_MS)));
    },
    async startProbe(opts = {}) {
      await page2.evaluate((opts) => {
        const P = window.__mh.probe;
        P.on = true;
        P.curves = !!opts.curves;
        P.samples = [];
        P.events = [];
        P.state = null;
        window.__mh.anims = [];
      }, opts);
    },
    async stopProbe() {
      return page2.evaluate(() => {
        const P = window.__mh.probe;
        P.on = false;
        return { samples: P.samples, events: P.events, err: P.err || null, anims: window.__mh.anims };
      });
    },
    async close() {
      await ctx.close();
    },
  };
  return M;
}

// ---------------------------------------------------------------- analysis
export const POP = 0.3; // opacity step per frame that counts as a pop
export const JUMP_PX = 14; // px per frame at 0.25x that counts as a jump
export const ABS_JUMP_PX = 6; // a lone one-frame step of this size is a jump (see loneSteps)
export const ORIGIN_SWITCH_PX = 2; // px: on a switch to another chart, a piece of the new chart first shows this near its final place (it fades in there; only the frame glides)
export const ORIGIN_PX = 40; // px: a piece that fades in stands this near where it is when its fade-in ends
export const SCALE_JUMP = 0.06; // relative scale step per frame at 0.25x

// A jump: a step far bigger than the steps around it (a glide's steps are
// smooth, even at its fastest).
function spikes(series, min) {
  const out = [];
  for (let i = 0; i < series.length; i++) {
    const d = series[i].d;
    if (d <= min) continue;
    const around = Math.max(i > 0 ? series[i - 1].d : 0, i + 1 < series.length ? series[i + 1].d : 0);
    if (d > 3 * around + 2) out.push(series[i]);
  }
  return out;
}

// An absolute rule: a one-frame step of at least ``min`` px that is not part
// of a running glide. A glide's neighbouring steps are of similar size; a step
// above 1.6 times the larger neighbour plus 2 px stands alone.
function loneSteps(series, min) {
  const out = [];
  for (let i = 0; i < series.length; i++) {
    const d = series[i].d;
    if (d < min) continue;
    const around = Math.max(i > 0 ? series[i - 1].d : 0, i + 1 < series.length ? series[i + 1].d : 0);
    if (d > 1.6 * around + 2) out.push(series[i]);
  }
  return out;
}

// The jumps of a position series: the relative rules above ``min`` and the
// absolute one (each step once).
function jumps(series, min) {
  return [...new Set([...spikes(series, min), ...spikes2(series, min), ...loneSteps(series, ABS_JUMP_PX)])];
}

// A jump spread over two consecutive frames: neither step is above ``min``
// (spikes() has those), but together they are, and far above the steps before
// and after the pair. A glide's two steps sum to about twice the step next to
// them, which stays below the 3x + 2 bound.
function spikes2(series, min) {
  const out = [];
  for (let i = 0; i + 1 < series.length; i++) {
    const a = series[i].d;
    const b = series[i + 1].d;
    if (a > min || b > min || a + b <= min) continue;
    const around = Math.max(i > 0 ? series[i - 1].d : 0, i + 2 < series.length ? series[i + 2].d : 0);
    if (a + b > 3 * around + 2) out.push({ ...series[i], d: Math.round((a + b) * 10) / 10, two: true, frames: [series[i].frame, series[i + 1].frame] });
  }
  return out;
}

// Pops, position jumps, axis-label jumps and scale jumps in a run of samples.
// ``from``: index of the first sample that counts (the one before the trigger).
// A pop is an opacity step > POP of a piece by its key (text), or - by element
// identity - a new element at once visible (step > POP) while another element
// of the same key is visible: a duplicate next to its ghost.
export function analyse(samples, from = 0, t0 = 0, opts = {}) {
  const pops = [];
  const axis = [];
  const scale = [];
  const pos = [];
  const lab = {};
  const inst = {};
  const geo = { t: [], f: [], w: [], h: [] };
  for (let i = Math.max(1, from + 1); i < samples.length; i++) {
    const a = samples[i - 1];
    const b = samples[i];
    const fr = i - from;
    const keys = new Set([...Object.keys(a.items), ...Object.keys(b.items)]);
    for (const k of keys) {
      const oa = a.items[k] ? a.items[k].o : 0;
      const ob = b.items[k] ? b.items[k].o : 0;
      // A live brew's new phase comes with its line and name at once (the stream's change draws it: no animation of its own).
      if (opts.phaseComes && oa === 0 && /^svg:(text:phase-name:|line\|var\(--primary-text-color\)\|\|1\|3 3\|phase-line)/.test(k)) continue;
      // (The running dot goes with the stop: no phase runs any more.)
      if (opts.phaseComes && ob === 0 && /^svg:circle\|\|var\(--primary-color\)\|\|\|phase-dot/.test(k)) continue;
      if (Math.abs(ob - oa) > POP) pops.push({ frame: fr, ms: Math.round(b.t - t0), key: k.slice(0, 90), from: +oa.toFixed(2), to: +ob.toFixed(2) });
    }
    // By identity: an element that steps up by more than POP while a second
    // element of its key is visible. (A key's step the merged check above
    // already reports is not repeated.)
    if (b.els) {
      const seen = new Set(pops.filter((p) => p.frame === fr).map((p) => p.key));
      const byKey = {};
      for (const id of Object.keys(b.els)) (byKey[b.els[id][0]] ||= []).push(id);
      for (const k of Object.keys(byKey)) {
        if (byKey[k].length < 2 || seen.has(k.slice(0, 90))) continue;
        for (const id of byKey[k]) {
          const eb = b.els[id];
          let ea = a.els && a.els[id];
          // An element re-created (the chart or the legend is rebuilt in some
          // frames, perhaps at another place): its predecessor - the same key,
          // gone in this frame - carries on its opacity. (A ghost that is
          // still there does not count: that is a duplicate.)
          if (!ea && a.els) {
            // (Or one that handed its look over in this very frame: it drops by about what the new one rises; a card
            // copy made of the card as drawn, while the card itself starts over.)
            const gone = Object.keys(a.els).filter((j) => a.els[j][0] === k && (!b.els[j] || (a.els[j][1] - b.els[j][1] > POP && Math.abs(a.els[j][1] - eb[1]) <= POP)));
            gone.sort((x, y) => Math.abs(a.els[x][1] - eb[1]) - Math.abs(a.els[y][1] - eb[1]));
            if (gone.length) ea = a.els[gone[0]];
          }
          const oa = ea ? ea[1] : 0;
          if (eb[1] - oa <= POP) continue;
          const other = byKey[k].find((j) => j !== id && b.els[j][1] > POP);
          if (other === undefined) continue;
          pops.push({ frame: fr, ms: Math.round(b.t - t0), key: k.slice(0, 90), from: +oa.toFixed(2), to: eb[1], duplicate: true, ghost: b.els[other][1] });
          break;
        }
      }
    }
    // Axis labels: the chart's frame is written again at every frame (its elements are new each time), so a label
    // is followed by its text. Of one text there can be several at once (an old chart fading out above the new one, a
    // label on the left and on the right): the labels seen (> 0.5) in both frames are paired one to one, nearest
    // first; a pair's distance is the step. A label that only comes (or goes) has no pair and no step.
    if (a.els && b.els) {
      const seenA = {};
      const seenB = {};
      for (const id of Object.keys(a.els)) if (/^svg:/.test(a.els[id][0]) && a.els[id][1] > 0.5) (seenA[a.els[id][0]] ||= []).push(a.els[id]);
      for (const id of Object.keys(b.els)) if (/^svg:/.test(b.els[id][0]) && b.els[id][1] > 0.5) (seenB[b.els[id][0]] ||= []).push(b.els[id]);
      for (const k of new Set([...Object.keys(seenA), ...Object.keys(seenB)])) {
        const A = seenA[k] || [];
        const B = seenB[k] || [];
        const pairs = [];
        for (const x of A) for (const y of B) pairs.push([Math.hypot(y[2] - x[2], y[3] - x[3]), x, y]);
        pairs.sort((p, q) => p[0] - q[0]);
        const usedA = new Set();
        const usedB = new Set();
        let step = 0;
        for (const [dist, x, y] of pairs) {
          if (usedA.has(x) || usedB.has(y)) continue;
          usedA.add(x);
          usedB.add(y);
          step = Math.max(step, dist);
        }
        (lab[k] || (lab[k] = [])).push({ frame: fr, key: k.slice(0, 60), d: Math.round(step * 10) / 10 });
      }
    }
    for (const id of Object.keys(b.inst || {})) {
      const pa = a.inst && a.inst[id];
      const pb = b.inst[id];
      if (!pa) continue;
      const d = Math.round(Math.hypot(pb[1] - pa[1], pb[2] - pa[2]) * 10) / 10;
      (inst[id] || (inst[id] = [])).push({ frame: fr, key: pb[0], d, from: [pa[1], pa[2]], to: [pb[1], pb[2]] });
    }
    if (a.geo && b.geo) {
      for (const ax of ["t", "f", "w", "h"]) {
        geo[ax].push({ frame: fr, axis: ax, from: +a.geo[ax].toFixed(2), to: +b.geo[ax].toFixed(2), d: Math.abs(b.geo[ax] - a.geo[ax]) / Math.max(1e-6, a.geo[ax]) });
      }
    }
  }
  // The bounds rules: a piece outside its room in some frame (one entry per piece key and kind, with its first frame
  // and its worst place), and the origin rule: a piece that comes in (a new element, fading in) stands within
  // ORIGIN_PX of where it is when its fade-in ends - no long glide from far away (an axis glides: its labels and
  // lines are not judged here, only the pieces of the picture).
  const bounds = [];
  const seenBad = new Map();
  for (let i = from; i < samples.length; i++) {
    for (const bd of samples[i].bad || []) {
      const id = `${bd[0]}|${bd[1]}`;
      const e = seenBad.get(id);
      if (!e) {
        const ent = { frame: i - from, kind: bd[0], key: bd[1].slice(0, 70), o: bd[2], box: bd.slice(3), frames: 1 };
        seenBad.set(id, ent);
        bounds.push(ent);
      } else e.frames++;
    }
  }
  const crawl = [];
  const life = {};
  for (let i = from; i < samples.length; i++) {
    for (const id of Object.keys(samples[i].cp || {})) {
      const c = samples[i].cp[id];
      const l = life[id] || (life[id] = { key: c[0], first: null, done: null });
      if (!l.first && c[1] > 0.05) l.first = { frame: i - from, x: c[2], y: c[3], o: c[1] };
      // (The pieces that were there from the first frame did not come in.)
      if (l.first && l.first.frame === 0 && i === from) l.first.old = true;
      if (l.first && !l.done && c[1] >= 0.95) l.done = { frame: i - from, x: c[2], y: c[3] };
    }
  }
  for (const id of Object.keys(life)) {
    const l = life[id];
    if (!l.first || !l.done || l.first.old) continue;
    // (A figure that follows a moving mark - the pour-over "now" figures, the countdown - travels with it: not judged.)
    if (/^text\|(now-|countdown)/.test(l.key)) continue;
    const d = Math.hypot(l.done.x - l.first.x, l.done.y - l.first.y);
    if (d > ORIGIN_PX) crawl.push({ key: l.key.slice(0, 70), from: [l.first.x, l.first.y], to: [l.done.x, l.done.y], d: Math.round(d), frames: l.done.frame - l.first.frame });
  }
  // ``opts.settle`` (a switch to another chart, which ends still): a piece that is there at the end - by its key, as the
  // chart writes its pieces again and again, the element is not the same - stands, when it first shows, within
  // ORIGIN_PX of where it ends: the new chart's pieces never glide in from a place of the old one.
  // (``settle`` is true - one run ending still - or the sample counts at which each step of a run ended.)
  const ends = opts.settle === true ? [samples.length] : Array.isArray(opts.settle) ? opts.settle : [];
  let segFrom = from;
  for (const end of ends) {
    const seg = samples.slice(segFrom, end);
    segFrom = end;
    if (seg.length < 2) continue;
    const byKey = (sm) => {
      const m = {};
      for (const id of Object.keys(sm.cp || {})) (m[sm.cp[id][0]] ||= []).push(sm.cp[id]);
      return m;
    };
    const fin = byKey(seg[seg.length - 1]);
    const firstAt = {};
    for (let i = 0; i < seg.length; i++) {
      const m = byKey(seg[i]);
      for (const k of Object.keys(m)) if (!firstAt[k] && m[k].length === 1 && m[k][0][1] > 0.05) firstAt[k] = { frame: i, x: m[k][0][2], y: m[k][0][3], start: i === 0 };
    }
    for (const k of Object.keys(fin)) {
      const f = firstAt[k];
      if (fin[k].length !== 1 || fin[k][0][1] < 0.5 || !f || f.start) continue;
      const d = Math.hypot(fin[k][0][2] - f.x, fin[k][0][3] - f.y);
      if (d > (opts.settleMax != null ? opts.settleMax : ORIGIN_PX)) crawl.push({ key: k.slice(0, 70), from: [f.x, f.y], to: [fin[k][0][2], fin[k][0][3]], d: Math.round(d), settle: true });
    }
  }
  for (const k of Object.keys(lab)) axis.push(...jumps(lab[k], JUMP_PX));
  for (const id of Object.keys(inst)) pos.push(...jumps(inst[id], JUMP_PX));
  for (const ax of Object.keys(geo)) scale.push(...spikes(geo[ax], SCALE_JUMP));
  return { pops, axis, scale, pos, bounds, crawl };
}

// The tick, time-label and mark checks over a run of samples.
export function tickChecks(samples, from = 0) {
  const ss = samples.slice(Math.max(0, from));
  const bad = (f) => ss.flatMap((s, i) => f(s).map((b) => ({ frame: i, ...b })));
  return {
    pressureOff: ss.reduce((m, s) => (s.tickOff != null ? Math.max(m, s.tickOff) : m), 0),
    pressureLabels: ss.reduce((n, s) => n + s.tickN, 0),
    weightLabels: ss.reduce((n, s) => n + s.wN, 0),
    // No weight label seen is a failure (Infinity), not a pass: both charts always draw them.
    weightOff: ss.reduce((n, s) => n + s.wN, 0) > 0 ? ss.reduce((m, s) => (s.wOff != null ? Math.max(m, s.wOff) : m), 0) : Infinity,
    timeLabels: ss.reduce((n, s) => n + s.tN, 0),
    timeBad: bad((s) => s.tBad),
    markBad: bad((s) => s.mBad),
  };
}

// ---- pairwise configuration lists -----------------------------------------
// A small deterministic greedy all-pairs generator (no dependency). `factors` is { name: [values] };
// `skip` lists factor pairs ("a|b") that need not be covered; `allow(row)` is a constraint on a whole row;
// `rot` rotates the tie-break order so that scenarios of one family do not all pick the same rows.
// Returns rows (objects) in which every required pair of values of two factors occurs at least once.
export function pairwise(factors, { skip = [], allow = () => true, rot = 0, wish = null } = {}) {
  const names = Object.keys(factors);
  let combos = [{}];
  for (const n of names) combos = combos.flatMap((c) => factors[n].map((v) => ({ ...c, [n]: v })));
  combos = combos.filter(allow);
  if (rot) combos = combos.slice(rot % combos.length).concat(combos.slice(0, rot % combos.length));
  const sk = new Set(skip);
  const pairs = (c) => {
    const out = [];
    for (let i = 0; i < names.length; i++) for (let j = i + 1; j < names.length; j++) if (!sk.has(`${names[i]}|${names[j]}`)) out.push(`${names[i]}=${c[names[i]]}|${names[j]}=${c[names[j]]}`);
    return out;
  };
  // `wish`: a Set of "a=v|b=w" strings, pairs that are not required here but wanted somewhere (tie-break; consumed when picked).
  const wishOf = (c) => {
    let n = 0;
    for (let i = 0; i < names.length; i++) for (let j = i + 1; j < names.length; j++) if (wish.has(`${names[i]}=${c[names[i]]}|${names[j]}=${c[names[j]]}`)) n++;
    return n;
  };
  const todo = new Set(combos.flatMap(pairs));
  const rows = [];
  while (todo.size) {
    let best = null;
    let bestN = 0;
    for (const c of combos) {
      const n = pairs(c).filter((p) => todo.has(p)).length * 1000 + (wish ? wishOf(c) : 0);
      if (n > bestN) {
        best = c;
        bestN = n;
      }
    }
    rows.push(best);
    if (wish) for (let i = 0; i < names.length; i++) for (let j = i + 1; j < names.length; j++) wish.delete(`${names[i]}=${best[names[i]]}|${names[j]}=${best[names[j]]}`);
    for (const p of pairs(best)) todo.delete(p);
  }
  return rows;
}
