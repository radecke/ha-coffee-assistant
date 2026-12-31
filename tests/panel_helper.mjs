// The panel in a real browser: a fake origin serves the page, the panel file,
// the card file and the generated data; the websocket API runs in the page.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadPlaywright, CARD_PATH } from "./pw_helper.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
export const PANEL_PATH = path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-panel.js");
export const ORIGIN = "http://ha.test";

const TOKENS = {
  light: "--primary-color:#03a9f4;--primary-text-color:#212121;--secondary-text-color:#727272;--card-background-color:#fff;--primary-background-color:#fafafa;--divider-color:#e0e0e0;--error-color:#db4437;--color-36:#ad1457;--color-42:#00796b;",
  dark: "--primary-color:#03a9f4;--primary-text-color:#e1e1e1;--secondary-text-color:#9b9b9b;--card-background-color:#1c1c1c;--primary-background-color:#111;--divider-color:rgba(225,225,225,.12);--error-color:#db4437;--color-36:#ad1457;--color-42:#00796b;",
};

const page = (theme) => `<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>html{${TOKENS[theme]}}body{margin:0;font-family:Helvetica,Arial,sans-serif}</style></head><body><script type="module">
import { generate, backend } from "/data.mjs";
const opts = window.__opts;
const stations = {};
for (const [id, o] of Object.entries(opts.stations)) stations[id] = o.rows || generate(o);
const api = window.__backend = backend(stations, opts.fixed);
if (opts.hold) { const gate = new Promise((r) => { window.__release = r; }); api.beforePage = (m) => (m.before ? gate : null); }
const listeners = {};
window.__connection = {
  subscribeMessage: (cb, msg) => api.subscribe(cb, msg),
  addEventListener: (n, f) => (listeners[n] ||= []).push(f),
  removeEventListener: (n, f) => { listeners[n] = (listeners[n] || []).filter((x) => x !== f); },
  emit: (n) => (listeners[n] || []).forEach((f) => f()),
};
window.__hass = { language: opts.lang, locale: { language: opts.lang, time_zone: "local" }, themes: { darkMode: opts.theme === "dark", theme: "default" }, config: { time_zone: "UTC" }, connection: window.__connection, callWS: (m) => api.call(m), callService: (domain, service, data) => api.service(domain, service, data) };
// what the panel hands the card's brew view, in order
customElements.whenDefined("coffee-assistant-brew-view").then((View) => {
  const d = Object.getOwnPropertyDescriptor(View.prototype, "brew");
  Object.defineProperty(View.prototype, "brew", { ...d, set(b) { (this.handed ||= []).push(b ? b.id : null); d.set.call(this, b); } });
});
await import("/panel.js");
const el = document.createElement("coffee-assistant-panel");
el.panel = { config: { card_url: "/card.js" } };
el.hass = window.__hass;
el.narrow = window.innerWidth < 870;
window.__panel = el;
document.body.appendChild(el);
</script></body></html>`;

export async function launch() {
  const pw = loadPlaywright();
  if (!pw) return null;
  return pw.chromium.launch();
}

// opts: stations {entry: generate-options}, width, height, lang, theme
// ("light"|"dark"), themeCss (instead of the tokens), path, hold (pages after
// the first wait for ``window.__release()``), cardJs (served instead of the
// card file), fixed (recorded answers, see ``backend``).
export async function openPanel(browser, opts = {}) {
  const o = { stations: { one: {} }, width: 1180, height: 820, lang: "de", theme: "light", path: "/coffee-assistant", hold: false, ...opts };
  const ctx = await browser.newContext({ viewport: { width: o.width, height: o.height }, timezoneId: "Europe/Berlin", hasTouch: o.width < 500 });
  const p = await ctx.newPage();
  const errors = [];
  p.on("pageerror", (e) => errors.push(String(e)));
  p.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await p.clock.setFixedTime(new Date("2026-12-22T12:00:00Z"));
  await p.addInitScript((x) => { window.__opts = x; }, o);
  const js = (body) => ({ status: 200, contentType: "text/javascript", body });
  await p.route(`${ORIGIN}/**`, (route) => {
    const url = new URL(route.request().url()).pathname;
    if (url === "/panel.js") return route.fulfill(js(fs.readFileSync(PANEL_PATH, "utf8")));
    if (url === "/card.js") return route.fulfill(js(o.cardJs ?? fs.readFileSync(CARD_PATH, "utf8")));
    if (url === "/data.mjs") return route.fulfill(js(fs.readFileSync(path.join(here, "panel_data.mjs"), "utf8")));
    if (url === "/favicon.ico") return route.fulfill({ status: 204 });
    let html = page(o.theme);
    if (o.themeCss !== undefined) html = html.replace(TOKENS[o.theme], o.themeCss);
    return route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: html });
  });
  await p.goto(ORIGIN + o.path);
  await p.waitForFunction(() => window.__panel?.shadowRoot.querySelector("main"));
  return { page: p, errors, close: () => ctx.close() };
}

export const settle = (p, ms = 120) => p.waitForTimeout(ms);
