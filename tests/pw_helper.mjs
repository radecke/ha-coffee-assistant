// Finds Playwright for the browser-based card tests; null when there is none
// (the tests then skip: ``npx playwright install chromium`` and a
// ``playwright`` package reachable from here or from PLAYWRIGHT_MODULES).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));

export function loadPlaywright() {
  const roots = [here, process.cwd()];
  if (process.env.PLAYWRIGHT_MODULES) roots.push(process.env.PLAYWRIGHT_MODULES);
  const npx = path.join(os.homedir(), ".npm/_npx");
  if (fs.existsSync(npx)) {
    for (const d of fs.readdirSync(npx)) roots.push(path.join(npx, d, "node_modules"));
  }
  for (const root of roots) {
    try {
      const req = createRequire(path.join(root, "x.js"));
      const { chromium, webkit } = req("playwright");
      // (A package whose Chromium build is not installed is no use; WebKit is
      // returned when its build is installed, for the tests that also run there.)
      if (chromium && fs.existsSync(chromium.executablePath())) {
        let wk = null;
        try {
          if (webkit && fs.existsSync(webkit.executablePath())) wk = webkit;
        } catch (_err) {
          // no WebKit build
        }
        return { chromium, webkit: wk };
      }
    } catch (_err) {
      // try the next place
    }
  }
  return null;
}

export const CARD_PATH = process.env.CARD_PATH_OVERRIDE || path.join(here, "../custom_components/coffee_assistant/www/coffee-assistant-card.js");

// A page with the theme tokens the card needs and ``ha-card`` defined.
export function pageHtml(width = 600) {
  return `<!doctype html><html><head><style>html{--primary-color:#03a9f4;--primary-text-color:#212121;--secondary-text-color:#727272;--card-background-color:#fff;--divider-color:#e0e0e0;--error-color:#db4437;--warning-color:#ffa600;--success-color:#43a047;--color-42:#1f7a8c;--color-36:#c2185b;--ha-card-border-radius:12px;}
body{margin:0;font-family:Helvetica,Arial,sans-serif} ha-card{display:block;background:var(--card-background-color);border-radius:12px} #box{width:${width}px;margin:20px}</style></head><body><div id="box"></div></body></html>`;
}

// ``opts``: reducedMotion (prefers-reduced-motion: reduce), init (a script
// that runs in the page before anything else, e.g. an animation recorder).
export async function makePage(browser, width = 600, opts = {}) {
  const ctx = await browser.newContext({
    viewport: { width: width + 100, height: 1400 },
    deviceScaleFactor: 1,
    ...(opts.reducedMotion ? { reducedMotion: "reduce" } : {}),
    ...(opts.hasTouch ? { hasTouch: true } : {}),
  });
  if (opts.init) await ctx.addInitScript(opts.init);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  await page.setContent(pageHtml(width));
  await page.evaluate(() => {
    window.customElements.define("ha-card", class extends HTMLElement { constructor() { super(); this.style.display = "block"; } });
  });
  await page.addScriptTag({ path: CARD_PATH, type: "module" });
  return { ctx, page, errors };
}

// The card in the page, without a websocket (messages are fed by the test).
export async function mountCard(page, config = {}) {
  await page.evaluate(async (config) => {
    const c = document.createElement("coffee-assistant-brew-card");
    c._load = () => {};
    c._subscribe = () => {};
    c.setConfig(config);
    c.hass = { language: "en", locale: { language: "en" }, states: {}, entities: {}, connection: { subscribeMessage: async () => () => {}, addEventListener() {}, removeEventListener() {} }, callWS: async () => ({}) };
    document.getElementById("box").appendChild(c);
    window.__card = c;
    await new Promise((r) => setTimeout(r, 150));
  }, config);
}
