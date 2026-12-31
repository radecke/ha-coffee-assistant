// Generated brews in the shape of the websocket API (brew_index rows,
// brew_curves) and an in-memory backend for it. Used by the panel tests, in
// Node and in the browser page. No data of a real station.

export const STAGES = ["scale", "pump", "pressure", "esp32"];

function random(seed) {
  let s = seed >>> 0 || 1;
  return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 2 ** 32);
}
const r1 = (v) => Math.round(v * 10) / 10;
const r2 = (v) => Math.round(v * 100) / 100;

const BEANS = ["Bean Alpha", "Bean Beta", "A bean with a very long name that has sixty characters in all"];
const RECIPES = ["Recipe One", "Recipe Two", "A recipe with a very long name that also has sixty characters"];
const PROFILES = ["Profile Flat", "Profile Bloom"];
const POUR_RECIPES = ["Pour One", "Pour Two"];

// ``count`` brews, newest first, ending at ``end``. ``stage``: what the station
// has. ``pourover``: share of pour-overs. ``oldFrom``: index from which on the
// brews are older ones without saved set values.
export function generate({ count = 40, stage = "esp32", pourover = 0.2, oldFrom = Math.floor(count * 0.75), seed = 7, end = Date.parse("2026-12-22T09:00:00Z"), gapHours = 9 } = {}) {
  const rnd = random(seed);
  const rows = [];
  for (let i = 0; i < count; i++) rows.push(makeRow(`b${String(count - i).padStart(5, "0")}`, end - i * gapHours * 3600e3, { stage, po: rnd() < pourover, old: i >= oldFrom, rnd }));
  return rows;
}

export function makeRow(id, start, { stage = "esp32", po = false, old = false, rnd = random(3), grind, recipe } = {}) {
  const has = { pump: stage !== "scale", pressure: stage === "pressure" || stage === "esp32" };
  const ri = recipe ?? (rnd() < 0.7 ? 0 : rnd() < 0.7 ? 1 : 2);
  const bi = ri;
  const g = grind ?? 12 + Math.floor(rnd() * 3);
  const dose = r1(po ? 15 + rnd() * 0.3 : 18 + rnd() * 0.3);
  const target = po ? 250 : ri === 1 ? 45 : 36;
  const final = r1(target + (rnd() - 0.5) * 2.4);
  const duration = po ? r1(160 + rnd() * 50) : r1(24 + (13 - g) * 3 + rnd() * 5);
  const firstDrop = po ? null : r1(5 + rnd() * 3);
  const meanFlow = po ? null : r2(final / Math.max(1, duration - firstDrop));
  const peakP = has.pressure && !po ? r1(8 + rnd() * 1.5) : null;
  const rated = rnd() < 0.7;
  const name = po ? POUR_RECIPES[ri % 2] : RECIPES[ri];
  const profile = !po && has.pump ? { id: old ? PROFILES[ri % 2] : `p${ri % 2}`, name: PROFILES[ri % 2], rev: old ? null : `rev${ri % 2}` } : null;
  const phases = !po && has.pump && !old
    ? [
      { index: 0, name: "Fill", type: ri % 2 ? "flow" : "power", setpoint: ri % 2 ? 4 : 60, unit: ri % 2 ? "g/s" : "%", cap: null, ramp: false, start: -1, duration: 7, water: 0.5, mean_pressure: has.pressure ? 1.4 : null, exit: ri % 2 && has.pressure ? "pressure" : "duration" },
      { index: 1, name: "Extraction", type: has.pressure ? "pressure" : "flow", setpoint: has.pressure ? 9 : 2, unit: has.pressure ? "bar" : "g/s", cap: ri % 2 && has.pressure ? 9.5 : null, ramp: ri % 2 === 1, start: 6, duration: r1(duration - 6), water: r1(final - 0.5), mean_pressure: has.pressure ? r1(peakP - 0.4) : null, exit: null },
    ]
    : [];
  const metrics = {
    first_drop: firstDrop, peak_flow: po ? r2(5 + rnd()) : r2(meanFlow * 1.4), mean_flow: meanFlow, flow_cv: po ? null : r2(0.05 + rnd() * 0.1),
    peak_pressure: peakP, mean_pressure: peakP === null ? null : r1(peakP - 0.5), target_deviation: r1(final - target), drip: po ? null : r1(rnd()),
    time_to_peak_pressure: peakP === null ? null : r1(9 + rnd() * 3), end_pressure: peakP === null ? null : r1(peakP - 1.5),
    resistance: peakP === null ? null : r2(peakP / meanFlow), resistance_drop: peakP === null ? null : r2(0.1 + rnd() * 0.2),
    profile_deviation: peakP === null || old ? null : { value: r2(rnd() * 0.3), unit: "bar" },
  };
  const offset = has.pump && !po && !old ? r1(1.5 + rnd()) : null;
  return {
    id, method: po ? "pourover" : "espresso", start: new Date(start).toISOString(), duration,
    pump_offset: offset, shot_time: offset === null ? null : r1(duration + offset),
    dose, dose_source: "scale", set_dose: old ? null : po ? 15 : 18, yield: final, ratio: r2(final / dose),
    target, target_source: "ratio", set_target: old ? null : { type: "ratio", value: po ? 16.5 : ri === 1 ? 2.5 : 2 }, end: old ? null : "target",
    bean: { id: old ? null : `bean${bi}`, name: BEANS[bi] }, recipe: { id: old ? null : `rec-${name}`, name, modified: rnd() < 0.1 },
    profile, grind: g, grind_step: 1,
    values: old ? null : po ? [{ key: "temperature", label: "Temperature", value: 94, unit: "°C" }] : has.pump ? [{ key: "p0", label: "Extraction: Pressure", value: has.pressure ? 9 : 2, unit: has.pressure ? "bar" : "g/s" }] : [],
    secured: !old, phases, metrics,
    boiler_temperature: stage === "esp32" && !po ? r1(92 + rnd() * 2) : null,
    temperature: po ? 94 : null, time_window: po ? { min: 150, max: 210 } : null,
    pours: po ? [1, 2, 3].map((n) => ({ n, start: (n - 1) * 45, target: [50, 150, 250][n - 1], actual_start: (n - 1) * 45 + 1, end_weight: [52, 149, final][n - 1], flow_mean: 4.1 })) : null,
    rating: rated ? { overall: 3 + Math.floor(rnd() * 7), tastes: [["sweet", "sour", "bitter"][Math.floor(rnd() * 3)]] } : null,
    excluded: false, learned: false, points: 40, pressure_points: has.pressure && !po ? 40 : null,
  };
}

export function curvesOf(row) {
  const n = 40, profile = [], pressure = [], resistance = [];
  const first = row.metrics.first_drop ?? 4;
  for (let i = 0; i <= n; i++) {
    const t = r2((row.duration * i) / n);
    const flow = row.method === "pourover" ? r2(t % 45 < 25 ? 4 : 0.5) : t < first ? 0 : r2(Math.min(2.4, (t - first) / 4) * (0.85 + (row.grind - 12) * 0.1));
    // (a row without duration or yield still has curves: never NaN, no websocket sends it)
    const weight = r1(row.yield * Math.max(0, (t - (row.method === "pourover" ? 0 : first)) / (row.duration - (row.method === "pourover" ? 0 : first)))) || 0;
    profile.push([t, weight, flow]);
    if (row.metrics.peak_pressure !== null) {
      const bar = r2(Math.min(row.metrics.peak_pressure, t * 1.1));
      pressure.push([t, bar]);
      if (t > first + 4 && flow > 0.4) resistance.push([t, r2(bar / flow)]);
    }
  }
  return { profile, pressure: pressure.length ? pressure : null, power: null, power_measured: null, resistance: resistance.length ? resistance : null };
}

// What ``coffee_assistant/brew`` answers for a row.
export function brewOf(row) {
  const c = curvesOf(row);
  // the card names the profile from these, as the real answer carries it
  const named = !row.profile ? {} : row.method === "pourover" ? { profile_name: row.profile.name } : { throttle: { profile: row.profile.name } };
  // shot time and first drop from the pump start, as the real answer has them
  const off = row.pump_offset;
  const fromPump = (v) => (off === null || off === undefined || v === null || v === undefined ? null : r1(v + off));
  // the stored brew names the offset as the real answer does
  return { ...named, ...(off === null || off === undefined ? {} : { relay_offset: off }), shot_time: row.shot_time ?? null, first_drop_shot: fromPump(row.metrics.first_drop), id: row.id, start: row.start, duration: row.duration, method: row.method, dose: row.dose, yield: row.yield, ratio: row.ratio, target: row.target, profile: c.profile, pressure: c.pressure, rating: row.rating };
}

// The websocket API in memory. ``stations``: {entry_id: rows}. ``log`` keeps
// every call; ``change`` pushes to the subscribers like the integration.
// ``fixed``: recorded {curves, brews, listing} answered instead of generated.
export function backend(stations, fixed = {}) {
  const data = new Map(Object.entries(stations));
  const subs = [];
  const log = [];
  const fail = (code) => { throw Object.assign(new Error(code), { code }); };
  const sorted = (e) => [...data.get(e)].sort((a, b) => Date.parse(b.start) - Date.parse(a.start));
  const api = {
    data, log, subs, beforePage: null,
    async call(msg) {
      log.push(msg);
      const type = msg.type.split("/")[1];
      if (type === "stations") return { stations: [...data.keys()].map((entry_id, i) => ({ entry_id, title: `Station ${i + 1}` })) };
      const entry_id = msg.entry_id ?? [...data.keys()][0];
      if (type === "brew_index") {
        if (api.beforePage) await api.beforePage(msg);
        const all = sorted(entry_id);
        let from = 0;
        if (msg.before) { from = all.findIndex((r) => r.id === msg.before) + 1; if (!from) fail("not_found"); }
        const rows = all.slice(from, from + (msg.limit || 500));
        return { entry_id, total: all.length, rows: structuredClone(rows), next: from + rows.length < all.length ? rows[rows.length - 1].id : null };
      }
      const find = (id) => data.get(entry_id).find((r) => r.id === id);
      if (type === "brew_curves") {
        const curves = {}, missing = [];
        for (const id of msg.brew_ids) { const row = find(id); if (row) curves[id] = fixed.curves?.[id] ?? curvesOf(row); else missing.push(id); }
        return { entry_id, curves, missing };
      }
      if (type === "brew") { const row = find(msg.brew_id); if (!row) fail("not_found"); return { entry_id, brew: fixed.brews?.[row.id] ?? brewOf(row) }; }
      if (type === "brews") return { entry_id, brews: [], ...(fixed.listing ?? { pressure: { max_pressure: 12 } }) };
      if (type === "brew_update") {
        const row = find(msg.brew_id);
        if (!row) fail("not_found");
        if ("excluded" in msg) row.excluded = msg.excluded;
        if ("rating" in msg) row.rating = msg.rating;
        api.change(entry_id, "updated", row.id);
        return { entry_id, row: structuredClone(row) };
      }
      return fail("unknown_command");
    },
    async service(domain, service, data) {
      log.push({ type: `${domain}.${service}`, ...data });
      if (service !== "delete_brew") return fail("unknown_service");
      api.change(data.entry_id, "deleted", data.brew_id);
    },
    subscribe(callback, msg) {
      log.push(msg);
      const sub = { callback, entry_id: msg.entry_id };
      subs.push(sub);
      return Promise.resolve(() => { const i = subs.indexOf(sub); if (i >= 0) subs.splice(i, 1); });
    },
    push(entry_id, message) {
      for (const s of subs) if (s.entry_id === entry_id) s.callback({ entry_id, last: null, ...message });
    },
    // "added": pass the row; "deleted"/"updated": the id of a stored one.
    change(entry_id, kind, idOrRow) {
      const rows = data.get(entry_id);
      let id = idOrRow;
      if (kind === "added") { rows.unshift(idOrRow); id = idOrRow.id; }
      if (kind === "deleted") rows.splice(rows.findIndex((r) => r.id === id), 1);
      const row = kind === "deleted" ? null : structuredClone(rows.find((r) => r.id === id));
      api.push(entry_id, { change: { kind, brew_id: id, row } });
    },
  };
  return api;
}
