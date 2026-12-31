// The profile editor's chooser for the Node-only editor tests (no real DOM):
// the button's name and the dialog body, as the chooser element draws them
// from a ``choices`` answer. Imported by card_*editor_test.mjs.

// The ``choices`` answer for the lists of a test backend (the fields the
// dialog reads).
export function choicesFor(pumps, pours = []) {
  const entry = (p, method, group, definition, unavailable = null) => ({
    id: p.id, label: p.name, name: p.name, method, group, builtin: !!p.builtin, unavailable,
    phases: [], definition, uses: 0, last_used: null, recipes: 0,
  });
  return {
    pump_min: 40, full_flow: 5, model_min: 25, max_pressure: 9, beans: [],
    profiles: [
      ...pumps.map((p) => entry(p, "espresso", p.builtin ? "power" : "flow", { standard: true }, p.unavailable || null)),
      ...pours.map((p) => entry(p, "pourover", "pourover", p)),
    ],
  };
}

export const buttonName = (el) => /<span class="rname">([^<]*)<\/span>/.exec(el._profilePick._buttonHtml())[1];

// The dialog's chips and body as a fresh opening draws them.
export async function dialog(el) {
  const pick = el._profilePick;
  pick._picker = pick._pickerState();
  pick._beforePick();
  pick._pickArrived(await pick._fetchPick());
  const chips = pick._pickerChipsHtml();
  const body = pick._pickerBodyHtml();
  pick._picker = null;
  const rows = [...body.matchAll(/<button class="prow[^"]*" type="button" data-action="pick" data-id="([^"]*)"([^>]*)>([\s\S]*?)<\/button>/g)]
    .map((m) => ({
      id: m[1],
      current: m[2].includes('aria-current="true"'),
      disabled: m[2].includes(" disabled"),
      name: /<span class="pname">([^<]*)</.exec(m[3])[1],
      sub: /<span class="pvals">([^<]*)/.exec(m[3])[1],
    }));
  return {
    chips,
    rows,
    ids: rows.map((r) => r.id),
    row: (id) => rows.find((r) => r.id === id),
    current: rows.filter((r) => r.current).map((r) => r.id),
    groups: [...body.matchAll(/<h3 class="ghead">([^<]*)<\/h3>/g)].map((m) => m[1]),
  };
}
