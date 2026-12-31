// The panel on real answers of the websocket commands
// (fixtures/panel_contract.json, written and checked by
// test_panel_contract.py): an older store, pump control, a pressure sensor
// and a pour-over. A field the panel reads that is renamed or retyped on the
// Python side fails there, and here once the file is written anew.
import assert from "node:assert/strict";
import fs from "node:fs";
import { launch, openPanel, settle, PANEL_PATH } from "./panel_helper.mjs";

const contract = JSON.parse(fs.readFileSync(new URL("./fixtures/panel_contract.json", import.meta.url), "utf8"));
const defined = new Map();
globalThis.customElements = { define: (n, c) => defined.set(n, c), get: (n) => defined.get(n) };
await import(PANEL_PATH);
const L = defined.get("coffee-assistant-panel").logic;

let browser = null;
const test = async (name, fn) => {
  try { await fn(); console.log("ok -", name); }
  catch (err) { console.log("FAIL -", name); console.log(err); process.exitCode = 1; }
};
const rowsOf = (s) => contract[s].index.rows;

await test("every field the panel reads is in the rows, curves and messages", () => {
  const fields = ["id", "method", "start", "duration", "pump_offset", "dose", "set_dose", "yield", "ratio", "target", "set_target", "end", "bean", "recipe", "profile", "grind", "grind_step", "values", "secured", "phases", "metrics", "boiler_temperature", "temperature", "time_window", "pours", "rating", "excluded", "learned", "pressure_points"];
  const metrics = ["first_drop", "peak_flow", "mean_flow", "flow_cv", "peak_pressure", "mean_pressure", "target_deviation", "drip", "time_to_peak_pressure", "end_pressure", "resistance", "resistance_drop", "profile_deviation"];
  for (const [name, a] of Object.entries(contract)) {
    for (const row of a.index.rows) {
      for (const f of fields) assert.ok(f in row, `${name}: row.${f}`);
      for (const f of metrics) assert.ok(f in row.metrics, `${name}: metrics.${f}`);
      for (const f of ["profile", "pressure", "resistance"]) assert.ok(f in a.curves.curves[row.id], `${name}: curves.${f}`);
    }
    for (const k of ["entry_id", "total", "rows", "next"]) assert.ok(k in a.index, `${name}: index.${k}`);
    assert.deepEqual(Object.keys(a.message.change).sort(), ["brew_id", "kind", "row"]);
    assert.deepEqual(a.message.change.row, a.update.row);
    assert.ok(a.stations.stations[0].entry_id && a.stations.stations[0].title);
  }
});

await test("the logic reads the real values", () => {
  const older = rowsOf("older"), pressure = rowsOf("pressure")[0], pump = rowsOf("pump")[0], pour = rowsOf("pourover")[0];
  const caps = L.capabilities(older);
  assert.deepEqual([caps.pressure, caps.pump, caps.profile, caps.grind, caps.bean, caps.resistance], [true, true, true, true, true, true]);
  assert.equal(L.capabilities([pump]).pressure, false);
  assert.equal(L.capabilities([pour]).target, true, "a pour-over target is the last pour");
  assert.equal(L.alignOffset(older.find((r) => r.id === "old-pressure"), "pump"), 0.43);
  const defs = L.filterDefs();
  const ctx = L.makeFilterContext({ rows: older, day: L.dayNumberer("UTC") });
  const avail = L.availableOptions(older, defs, ctx);
  assert.deepEqual(avail.get("bean"), ["Recorded Bean"]);
  assert.ok(avail.get("exit").includes("volumetric"));
  assert.deepEqual(L.availableOptions([pressure], defs, ctx).get("ptype"), ["pressure"]);
  assert.equal(L.sameGroup([pressure], pressure).length, 1);
  assert.equal(L.sameGroup(older, older.find((r) => r.id === "old-pressure"), [], true).length, 1);
});

browser = await launch();
if (!browser) {
  console.log("skip - no Playwright");
} else {
  // what each scenario must show in its views
  const SEEN = {
    older: { brew: /Fill[\s\S]*Decline[\s\S]*1,8 bar je g\/s/, list: /Recorded Bean/ },
    pump: { brew: /Leistung 100 %/, card: /Target time|Zielzeit/, list: /Leistung/ },
    pressure: { brew: /Preinfusion[\s\S]*Brew[\s\S]*± 1,00 bar[\s\S]*5,3 bar je g\/s/, card: /(Klassisch|Classic) 9 bar/, list: /Classic 9 bar/ },
    pourover: { brew: /Aufgüsse[\s\S]*45 g/, list: /Morning Pour/ },
  };
  for (const [name, a] of Object.entries(contract)) {
    await test(`${name}: list, detail, same shots, comparison and trends from real answers`, async () => {
      const rows = a.index.rows;
      const newest = [...rows].sort((x, y) => Date.parse(y.start) - Date.parse(x.start))[0];
      const shown = name === "older" ? "old-pressure" : newest.id;
      const fixed = { curves: a.curves.curves, brews: a.brews, listing: a.listing };
      const views = ["", `/brew/${shown}`, `/same/${shown}`, `/compare/${rows.map((r) => r.id).join(",")}`, "/trends"];
      for (const view of views) {
        const x = await openPanel(browser, { stations: { entry: { rows } }, fixed, path: `/coffee-assistant${view}` });
        await settle(x.page, 300);
        const s = await x.page.evaluate(() => window.__panel.shadowRoot.querySelector("main").innerText);
        assert.doesNotMatch(s, /undefined|NaN|\[object/, view);
        if (view === "") assert.match(s, SEEN[name].list);
        if (view.startsWith("/brew")) {
          assert.match(s, SEEN[name].brew);
          const chart = await x.page.evaluate(() => !!window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").geometry);
          assert.ok(chart, "the card's chart drew the real brew");
          // bean, grind and profile are in the card's own lines
          const card = await x.page.evaluate(() => window.__panel.shadowRoot.querySelector("coffee-assistant-brew-view").shadowRoot.querySelector(".detail").textContent);
          if (SEEN[name].card) assert.match(card, SEEN[name].card);
        }
        assert.deepEqual(x.errors, [], view);
        await x.close();
      }
    });
  }
  await browser.close();
}
