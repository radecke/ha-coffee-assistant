// A mock backend in the shape of the websocket commands (brews in pages,
// brew, brew_update, subscribe_brews with ``change``) around the real card in
// a page. Used by card_rating_test.mjs.
import { makePage } from "./pw_helper.mjs";

export const BEAN = "A very long bean name that goes on and on and on, roasted somewhere far away";

// ``n`` stored brews, newest first.
export function brews(n, { pourover = false, rating = true, pressure = true } = {}) {
  return Array.from({ length: n }, (_, i) => {
    const profile = [];
    let w = 0;
    for (let k = 0; k <= 120; k++) {
      const t = k / 4;
      const f = t < 6 ? 0 : 1.8;
      w += f / 4;
      profile.push([t, Math.round(w * 10) / 10, f]);
    }
    const b = {
      id: `b${n - i}`,
      start: new Date(Date.UTC(2026, 11, 12, 6, 42) - i * 3600000).toISOString(),
      method: pourover ? "pourover" : "espresso",
      duration: 30,
      dose: 18,
      yield: w,
      ratio: w / 18,
      target: 36,
      bean: BEAN,
      grind: 12,
      recipe: "A recipe with a rather long name for a narrow card",
      profile,
    };
    if (pourover) b.pours = [{ start: 0, target: 45 }, { start: 30, target: 250 }];
    else if (pressure) {
      b.pressure = profile.map((p) => [p[0], p[0] < 6 ? 2 : 8.5]);
      b.pressure_points = b.pressure.length;
      b.metrics = { peak_pressure: 8.5, mean_pressure: 8.1, first_drop: 6, peak_flow: 1.9, mean_flow: 1.8 };
    }
    if (rating) {
      b.rating = null;
      b.excluded = false;
    }
    return b;
  });
}

// Runs in the page: the backend and a card (or nothing) on it.
function install(opts) {
  const list = opts.list;
  const subs = { brews: null, live: null };
  const calls = [];
  let fail = null;
  const summary = (b) => {
    const { profile, pressure, ...rest } = b;
    return structuredClone(rest);
  };
  const empty = () => ({ overall: null, tastes: [], flavor: null, aftertaste: null, acidity: null, sweetness: null, mouthfeel: null, note: null });
  const hass = {
    language: opts.language,
    locale: { language: opts.language },
    states: {},
    entities: {},
    connection: {
      subscribeMessage: async (cb, msg) => {
        subs[msg.type.endsWith("subscribe_live") ? "live" : "brews"] = cb;
        return () => {};
      },
      addEventListener() {},
      removeEventListener() {},
    },
    callService: async (domain, service, data) => {
      calls.push({ type: `${domain}.${service}`, ...data });
      if (fail) throw new Error(fail);
      list.splice(list.findIndex((b) => b.id === data.brew_id), 1);
    },
    callWS: async (m) => {
      calls.push(structuredClone(m));
      const type = m.type.split("/")[1];
      if (opts.oldBackend && ("limit" in m || "before" in m)) throw Object.assign(new Error("extra keys"), { code: "invalid_format" });
      if (type === "brews") {
        let from = 0;
        if (m.before) from = list.findIndex((b) => b.id === m.before) + 1;
        const page = list.slice(from, m.limit ? from + m.limit : undefined).map(summary);
        return { entry_id: "e1", brews: page, ...(m.limit || m.before ? { total: list.length } : {}), ...(opts.pressure ? { pressure: { max_pressure: 9 } } : {}) };
      }
      if (type === "brew") return { entry_id: "e1", brew: structuredClone(list.find((b) => b.id === m.brew_id)) };
      if (type === "brew_update") {
        if (fail) throw Object.assign(new Error(fail), { code: "invalid_format" });
        const b = list.find((x) => x.id === m.brew_id);
        if ("rating" in m) {
          const r = m.rating === null ? null : { ...empty(), ...(b.rating || {}), ...m.rating };
          b.rating = r && (r.tastes.length || Object.entries(r).some(([k, v]) => k !== "tastes" && v != null)) ? r : null;
        }
        return { entry_id: "e1", row: { id: b.id, rating: structuredClone(b.rating), excluded: b.excluded } };
      }
      return {};
    },
  };
  window.__mock = {
    hass,
    list,
    calls,
    fail: (message) => (fail = message),
    changed: (change) => subs.brews({ entry_id: "e1", last: summary(list[0]), ...(change ? { change } : {}) }),
    live: (msg) => subs.live(msg),
  };
}

// opts: list, width, config, language, oldBackend, pressure, card (false: no card).
export async function mount(browser, opts) {
  const width = opts.width || 600;
  const { ctx, page, errors } = await makePage(browser, width);
  await page.setViewportSize({ width: opts.viewport || width + 40, height: opts.height || 900 });
  await page.evaluate(install, { list: opts.list, language: opts.language || "en", oldBackend: !!opts.oldBackend, pressure: opts.pressure !== false });
  if (opts.card !== false) {
    await page.evaluate(async (config) => {
      const c = document.createElement("coffee-assistant-brew-card");
      c.setConfig(config);
      c.hass = window.__mock.hass;
      document.getElementById("box").appendChild(c);
      window.__card = c;
    }, opts.config || {});
    await settle(page);
  }
  return { ctx, page, errors };
}

export const settle = (page, ms = 250) => page.evaluate((ms) => new Promise((r) => setTimeout(r, ms)), ms);

// The rectangles of the card and of its blocks (the date line's own included).
export const rects = (page) =>
  page.evaluate(() => {
    const root = window.__card.shadowRoot;
    const out = {};
    for (const s of ["ha-card", ".head", ".when", ".detail", ".stats", ".legend", ".chart"]) {
      const r = root.querySelector(s).getBoundingClientRect();
      out[s] = [r.x, r.y, s === ".when" ? 0 : r.width, r.height].map((v) => Math.round(v * 100) / 100);
    }
    const h = window.__card.getBoundingClientRect();
    out.host = [h.width, h.height];
    out.page = [document.documentElement.scrollWidth, document.documentElement.scrollHeight];
    return out;
  });
