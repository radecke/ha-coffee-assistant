/* Coffee Assistant: the analysis page in the sidebar (list, detail, same shots,
 * comparison, trends). Chart, number formats, rating and delete dialog come from
 * the card file (`shared`), so there is one implementation of each. No
 * dependencies; the pure logic hangs on the element class like the card's. */

const PANEL_TAG = "coffee-assistant-panel";
const CARD_TAG = "coffee-assistant-brew-card";
const DOMAIN = "coffee_assistant";
const MIN_N = 8; // fewer brews than this: a median is only a first hint (grey / "too few")
const SAME_MAX = 20; // curves drawn for "same shots"; the count names all
const CMP_MAX = 4;
const PAGE = 500;
const CURVE_BATCH = 25;
const CURVE_CACHE = 300;
const LIST_STEP = 10; // rows of a new list
// The widest day ("Wed, 30 Dec") on one line, with the cell's padding.
const DATE_W = 100;
const HITS_DELAY = 800; // ms without typing before the number of hits is read out
const MORE_STEP = 40; // rows added while scrolling
const LEAD = 1; // s before 0 that a chart of several brews does not open its axis for
const PHONE_W = 700;
const MID_W = 1000;
const TASTES = ["sweet", "sour", "bitter", "salty", "umami"];

// The validated series of the mockup: fixed colours per compared shot, a ramp
// for numeric values, categories for the rest.
const RAMP = {
  light: ["#c08400", "#cc4a24", "#a02468", "#64248a", "#1f1650"],
  dark: ["#f7dd7a", "#f39a4a", "#e0567f", "#a862d0", "#5b86ee"],
};
const CATS = {
  light: ["#257de0", "#f47230", "#00b894", "#2a2724"],
  dark: ["#338ced", "#e76624", "#00a888", "#e8e4dc"],
};
const DASHES = ["", "9 4", "3 4", "12 4 2 4"];

const STRINGS = {
  de: {
    panel_title: "Kaffee-Auswertung",
    tab_list: "Bezüge", tab_same: "Gleiche Shots", tab_trends: "Trends",
    menu: "Seitenleiste öffnen", back: "Zurück", station: "Station",
    stale: "Die Seite hat eine veraltete Brühkarte im Zwischenspeicher. Bitte die Seite neu laden.",
    reload: "Seite neu laden",
    integration_loading: "Die Integration lädt noch …",
    offline: "Verbindung unterbrochen. Sobald sie wieder da ist, wird neu geladen.",
    load_error: "Die Bezüge konnten nicht geladen werden.",
    retry: "Erneut versuchen",
    empty_title: "Noch keine Bezüge",
    empty_text: "Starte einen Bezug, dann erscheint er hier.",
    nomatch_title: "Kein Bezug passt zu diesen Filtern",
    nomatch_text: "Nimm einen Filter heraus oder setze alle zurück.",
    reset_filters: "Filter zurücksetzen", clear_all: "Alle löschen", close: "Schließen",
    more_filters: "Mehr Filter", chosen: "{n} gewählt",
    all_required: "alle gewählten müssen vorkommen",
    from: "Von", to: "bis", today_word: "heute",
    brews: "Bezüge", time: "Zeit", ratio: "Verhältnis", hit: "Ziel getroffen", rating: "Bewertung",
    of_total: "von {n}", excluded_n: "{n} nicht ausgewertet",
    median_espresso: "Median Espresso", median_pourover: "Median Pourover",
    within_1g: "auf 1 g genau", median_of: "Median aus {n}",
    loading_more: "lädt … {n} von {total}",
    col_date: "Datum", col_bean: "Bohne und Rezept", col_profile: "Brühprofil", col_grind: "Mahlgrad",
    col_dose: "Dosis → Ausbeute", col_time: "Zeit", col_pmax: "Druck max", col_curve: "Verlauf", col_rating: "Bewertung",
    sort: "Sortieren", sort_date_desc: "Neueste zuerst", sort_date_asc: "Älteste zuerst",
    sort_bean_asc: "Bohne und Rezept A–Z", sort_bean_desc: "Bohne und Rezept Z–A",
    sort_prof_asc: "Brühprofil A–Z", sort_prof_desc: "Brühprofil Z–A",
    sort_grind: "Feinster Mahlgrad zuerst", sort_grind_desc: "Gröbster Mahlgrad zuerst",
    sort_yield_desc: "Höchste Ausbeute zuerst", sort_yield_asc: "Niedrigste Ausbeute zuerst",
    sort_dur_asc: "Kürzeste Zeit zuerst", sort_dur_desc: "Längste Zeit zuerst",
    sort_pressure: "Höchster Druck zuerst", sort_pressure_asc: "Niedrigster Druck zuerst",
    sort_rate: "Beste Bewertung zuerst", sort_rate_asc: "Schlechteste Bewertung zuerst",
    search: "Bohne, Rezept oder Brühprofil suchen", search_clear: "Suche leeren", hits_1: "1 Treffer", hits_n: "{n} Treffer",
    show_more: "Weitere {n} von {rest} zeigen", show_rest: "Weitere {n} zeigen",
    select_brew: "Bezug {when} vergleichen", open_brew: "Bezug {when} öffnen",
    selected: "{n} von 4 ausgewählt", sel_full: ", für einen anderen erst einen abwählen", sel_only: " · nur {m}",
    clear_selection: "Auswahl aufheben", compare: "Vergleichen",
    today: "Heute", yesterday: "Gestern",
    not_evaluated: "nicht ausgewertet", modified: "verändert", from_timer: "ab Zeitmessung",
    pours_n: "{n} Aufgüsse", types_unknown: "Phasentypen unbekannt", no_recipe: "Ohne Rezept", unknown_bean: "Ohne Bohne",
    grind_n: "Mahlgrad {g}", in_filtered: "Blättern in der gefilterten Liste",
    set_dose: "Soll {v} g", set_ratio: "Soll {v}", same_median: "gleiche Shots ({n}): {v}", avg_main: "max · Ø {v} bar Hauptphase",
    resistance: "Puck-Widerstand", resistance_unit: "bar je g/s", resistance_hint: "höher: das Kaffeebett bremst stärker",
    same_btn: "Gleiche Shots ({n})", add_cmp: "Zum Vergleich", rm_cmp: "Aus Vergleich nehmen",
    cmp_full: "Vergleich ist voll", cmp_has: "Vergleich enthält {m}",
    exclude: "Nicht auswerten", include: "Wieder auswerten", update_failed: "Konnte nicht gespeichert werden.",
    phases: "Phasen", ph_phase: "Phase", ph_type: "Typ und Soll", ph_dur: "Dauer", ph_amount: "Menge", ph_press: "Ø Druck", ph_end: "Ende durch",
    phase_n: "Phase {n}", cap: "Deckel {v} bar",
    ty_power: "Leistung", ty_flow: "Fluss", ty_pressure: "Druck", ty_pause: "Pause", ty_unknown: "unbekannt",
    ex_volumetric: "Gewicht", ex_flow: "Fluss", ex_pressure: "Druck", ex_ratio: "Verhältnis", ex_duration: "Zeit", ex_end: "Ziel", ex_manual: "von Hand",
    pours_title: "Aufgüsse", pour_n: "Aufguss", pour_start: "Start", pour_target: "Ziel", pour_end: "Endstand", pour_dev: "Abweichung", pour_rate: "Tempo",
    g_result: "Ergebnis", g_flow: "Fluss", g_press: "Druck und Puck", g_pour: "Gießen",
    m_dev: "Zielabweichung", m_drip: "Nachlauf nach dem Stopp", m_vs_same: "Zeit gegen gleiche Shots", m_too_few: "zu wenig gleiche Shots",
    m_profile_dev: "Abweichung vom Profil", m_last_phase: "Mittel in der letzten Phase", m_not_secured: "Profil nicht gesichert", m_no_setpoint: "Profil ohne Sollwert",
    m_first_drop: "Erster Tropfen", m_peak_flow: "Spitzenfluss", m_mean_flow: "Mittlerer Fluss",
    m_tpeak: "Höchstdruck nach", m_endp: "Druck am Ende", m_boiler: "Kesseltemperatur beim Start",
    m_res_fall: "fällt im Shot um {n} %", m_res_rise: "steigt im Shot um {n} %", m_temp: "Wassertemperatur", m_first_pour: "Erster Aufguss", m_first_pour_x: "das {n}-Fache der Dosis", m_window: "Zielzeit",
    not_found: "Diesen Bezug gibt es nicht (mehr).", to_list: "Zu den Bezügen", was_deleted: "Der Bezug wurde gelöscht.",
    recipe: "Rezept", bean: "Bohne", k_grind: "Mahlgrad", k_dose: "Solldosis", k_target: "Ziel", k_values: "Rezeptwert", k_profile: "Brühprofil",
    k_all: "alle", k_unknown: "unbekannt", k_free: "{l} freigeben", k_lock: "{l} wieder festlegen",
    gain_one: "+1 Bezug", gain: "+{n} Bezüge", gain_none: "keine weiteren",
    profile_unknown: " (Fassung unbekannt)", profile_before: " (Fassung vor {d})",
    mt_weight: "Gewicht", mt_flow: "Fluss", mt_pressure: "Druck", mt_resistance: "Widerstand",
    al_pump: "ab Pumpenstart", al_drop: "ab erstem Tropfen", al_start: "ab Start",
    n_left_out: "{n} ohne ersten Tropfen nicht gezeichnet",
    median: "Median", others: "weitere", selected_shot: "gewählt: {when}", best_shot: "bester Shot: {when}",
    color_by: "Einfärben nach", also_free: "Auch frei und mitgerechnet: {l}.",
    few_hint: "Für diese Einstellungen gibt es erst wenige Bezüge. Gib einen Wert frei, um mehr zu sehen.",
    brews_one: "1 Bezug", brews_n: "{n} Bezüge", last_of: " (die letzten 20 von {n})",
    best: "am besten bewertet", best_ties: "am besten bewertet, neuester von {n}", highlight_best: "Besten Shot hervorheben",
    tag_excluded: "nicht ausgewertet, nicht im Median", tag_older: "älter als die letzten 20, nicht im Median", tag_old_data: "älter, Profil nicht gesichert",
    older_too: "Auch ältere Bezüge ohne gesichertes Profil (+{n})", old_ref: "Älterer Bezug: Verglichen werden nur Bohne, Mahlgrad, Rezeptname und Profilname.", open_selected: "Gewählten Bezug öffnen",
    effect: "Wirkung von {l}", effect_note: "Mediane. Unter 8 Bezügen je Wert sind sie nur ein erster Anhalt und grau.",
    spread: "Streuung", sp_measure: "Messwert", sp_median: "Median", sp_range: "Spanne", sp_sel: "Gewählter Bezug", range_to: "{a} bis {b}",
    yield: "Ausbeute", water: "Wasser", pmax: "Spitzendruck",
    cmp_title: "Vergleich", cmp_none_title: "Wähle mindestens zwei Bezüge", cmp_none_text: "Hake sie in der Liste an, höchstens vier.",
    remove_brew: "Bezug vom {when} entfernen", profile: "Brühprofil", dose: "Dosis", target: "Ziel", dev: "Zielabweichung", taste: "Hauptgeschmack", of9: "{n} von 9",
    by: "nach", date: "Datum", pmax_y: "Spitzendruck", yield_y: "Ausbeute",
    t_in: " in {u}", t_by: "{y} nach {x}", t_sub_e: "{n} Espresso-Bezüge", t_sub_p: "{n} Pourover-Bezüge", t_recipes: " aus {n} Rezepten", t_with: " mit {r}",
    too_few_title: "Zu wenig Daten", too_few_one: "Ein Trend braucht mindestens 8 Bezüge, hier ist es 1.", too_few: "Ein Trend braucht mindestens 8 Bezüge, hier sind es {n}.",
    leg_brew: "ein Bezug", leg_med: "Median ab 8 Bezügen", leg_roll: "gleitender Median", one_recipe: "Einen Median gibt es nur für ein einzelnes Rezept.",
    tap_point: "Punkt antippen zeigt den Bezug", open: "Öffnen", chart_points: "Diagramm mit {n} Punkten, Pfeiltasten wählen einen Punkt",
    tasting: "Was schmeckt wie?", tasting_sub: "Mediane je Hauptgeschmack", too_few_cell: "zu wenig", first_short: "1. Tropfen",
    f_bean: "Bohne", f_recipe: "Rezept", f_prof: "Brühprofil", f_ptype: "Phasentyp", f_grind: "Mahlgrad", f_rate: "Bewertung", f_range: "Zeitraum",
    f_taste: "Hauptgeschmack", f_method: "Methode", f_feat: "Phasenmerkmal", f_exit: "Phasenwechsel durch", f_end: "Shot-Ende durch", f_sdose: "Solldosis",
    f_dur: "Brühzeit Espresso", f_durp: "Brühzeit Pourover", f_ratio: "Verhältnis Espresso", f_ratiop: "Verhältnis Pourover",
    f_hit: "Ziel auf 1 g getroffen", f_mod: "Rezept verändert", f_gap: "Abstand zum letzten Bezug", f_off: "Auswertung",
    o_norate: "ohne", o_today: "Heute", o_d7: "Letzte 7 Tage", o_d30: "Letzte 30 Tage", o_d90: "Letzte 90 Tage", o_year: "Dieses Jahr",
    espresso: "Espresso", pourover: "Pourover", o_cap: "Druckdeckel", o_ramp: "Rampe", o_target: "Ziel", o_manual: "von Hand",
    o_yes: "ja", o_no: "nein", o_evaluated: "ausgewertet", o_excluded: "nicht ausgewertet",
    o_lt25: "unter 25 s", o_25_30: "25–30 s", o_30_35: "30–35 s", o_gt35: "über 35 s",
    o_lt150: "unter 2:30", o_150_180: "2:30–3:00", o_gt180: "über 3:00",
    o_r25: "bis 1:2,5", o_r3: "1:2,5–1:3", o_r3p: "über 1:3", o_p15: "bis 1:15", o_p16: "1:15–1:16", o_p16p: "über 1:16",
    o_g15: "unter 15 min", o_g60: "15–60 min", o_g60p: "über 1 h",
    taste_sweet: "süß", taste_sour: "sauer", taste_bitter: "bitter", taste_salty: "salzig", taste_umami: "umami",
  },
  en: {
    panel_title: "Coffee analysis",
    tab_list: "Brews", tab_same: "Same shots", tab_trends: "Trends",
    menu: "Open sidebar", back: "Back", station: "Station",
    stale: "This page has an outdated brew card cached. Please reload the page.",
    reload: "Reload page",
    integration_loading: "The integration is still loading …",
    offline: "Connection lost. The brews reload as soon as it is back.",
    load_error: "Could not load the brews.",
    retry: "Try again",
    empty_title: "No brews yet",
    empty_text: "Start a brew and it shows up here.",
    nomatch_title: "No brew matches these filters",
    nomatch_text: "Remove a filter or reset all of them.",
    reset_filters: "Reset filters", clear_all: "Clear all", close: "Close",
    more_filters: "More filters", chosen: "{n} selected",
    all_required: "all selected must occur",
    from: "From", to: "to", today_word: "today",
    brews: "Brews", time: "Time", ratio: "Ratio", hit: "Target hit", rating: "Rating",
    of_total: "of {n}", excluded_n: "{n} not evaluated",
    median_espresso: "Median espresso", median_pourover: "Median pour-over",
    within_1g: "within 1 g", median_of: "median of {n}",
    loading_more: "loading … {n} of {total}",
    col_date: "Date", col_bean: "Bean and recipe", col_profile: "Brew profile", col_grind: "Grind",
    col_dose: "Dose → yield", col_time: "Time", col_pmax: "Max pressure", col_curve: "Curve", col_rating: "Rating",
    sort: "Sort", sort_date_desc: "Newest first", sort_date_asc: "Oldest first",
    sort_bean_asc: "Bean and recipe A–Z", sort_bean_desc: "Bean and recipe Z–A",
    sort_prof_asc: "Brew profile A–Z", sort_prof_desc: "Brew profile Z–A",
    sort_grind: "Finest grind first", sort_grind_desc: "Coarsest grind first",
    sort_yield_desc: "Highest yield first", sort_yield_asc: "Lowest yield first",
    sort_dur_asc: "Shortest time first", sort_dur_desc: "Longest time first",
    sort_pressure: "Highest pressure first", sort_pressure_asc: "Lowest pressure first",
    sort_rate: "Best rating first", sort_rate_asc: "Worst rating first",
    search: "Search bean, recipe or brew profile", search_clear: "Clear search", hits_1: "1 result", hits_n: "{n} results",
    show_more: "Show {n} more of {rest}", show_rest: "Show {n} more",
    select_brew: "Compare brew {when}", open_brew: "Open brew {when}",
    selected: "{n} of 4 selected", sel_full: ", deselect one to add another", sel_only: " · {m} only",
    clear_selection: "Clear selection", compare: "Compare",
    today: "Today", yesterday: "Yesterday",
    not_evaluated: "not evaluated", modified: "modified", from_timer: "from the timer",
    pours_n: "{n} pours", types_unknown: "Phase types unknown", no_recipe: "No recipe", unknown_bean: "No bean",
    grind_n: "Grind {g}", in_filtered: "Browsing the filtered list",
    set_dose: "Set {v} g", set_ratio: "Set {v}", same_median: "same shots ({n}): {v}", avg_main: "max · avg {v} bar main phase",
    resistance: "Puck resistance", resistance_unit: "bar per g/s", resistance_hint: "higher: the coffee bed holds back more",
    same_btn: "Same shots ({n})", add_cmp: "Add to comparison", rm_cmp: "Remove from comparison",
    cmp_full: "Comparison is full", cmp_has: "Comparison holds {m}",
    exclude: "Do not evaluate", include: "Evaluate again", update_failed: "Could not be saved.",
    phases: "Phases", ph_phase: "Phase", ph_type: "Type and setpoint", ph_dur: "Duration", ph_amount: "Amount", ph_press: "Avg pressure", ph_end: "Ended by",
    phase_n: "Phase {n}", cap: "cap {v} bar",
    ty_power: "Power", ty_flow: "Flow", ty_pressure: "Pressure", ty_pause: "Pause", ty_unknown: "unknown",
    ex_volumetric: "Weight", ex_flow: "Flow", ex_pressure: "Pressure", ex_ratio: "Ratio", ex_duration: "Time", ex_end: "Target", ex_manual: "by hand",
    pours_title: "Pours", pour_n: "Pour", pour_start: "Start", pour_target: "Target", pour_end: "Reached", pour_dev: "Deviation", pour_rate: "Pace",
    g_result: "Result", g_flow: "Flow", g_press: "Pressure and puck", g_pour: "Pouring",
    m_dev: "Deviation from target", m_drip: "Drip after the stop", m_vs_same: "Time vs same shots", m_too_few: "too few same shots",
    m_profile_dev: "Deviation from profile", m_last_phase: "average in the last phase", m_not_secured: "profile not saved", m_no_setpoint: "profile without a setpoint",
    m_first_drop: "First drop", m_peak_flow: "Peak flow", m_mean_flow: "Mean flow",
    m_tpeak: "Peak pressure after", m_endp: "Pressure at the end", m_boiler: "Boiler temperature at start",
    m_res_fall: "falls by {n} % in the shot", m_res_rise: "rises by {n} % in the shot", m_temp: "Water temperature", m_first_pour: "First pour", m_first_pour_x: "{n} times the dose", m_window: "Target time",
    not_found: "This brew does not exist (any more).", to_list: "To the brews", was_deleted: "The brew was deleted.",
    recipe: "Recipe", bean: "Bean", k_grind: "Grind", k_dose: "Set dose", k_target: "Target", k_values: "Recipe value", k_profile: "Brew profile",
    k_all: "all", k_unknown: "unknown", k_free: "Release {l}", k_lock: "Fix {l} again",
    gain_one: "+1 brew", gain: "+{n} brews", gain_none: "no more",
    profile_unknown: " (version unknown)", profile_before: " (version before {d})",
    mt_weight: "Weight", mt_flow: "Flow", mt_pressure: "Pressure", mt_resistance: "Resistance",
    al_pump: "from pump start", al_drop: "from first drop", al_start: "from start",
    n_left_out: "{n} without a first drop not drawn",
    median: "Median", others: "others", selected_shot: "selected: {when}", best_shot: "best shot: {when}",
    color_by: "Colour by", also_free: "Also released and counted: {l}.",
    few_hint: "There are only a few brews with these settings. Release a value to see more.",
    brews_one: "1 brew", brews_n: "{n} brews", last_of: " (the last 20 of {n})",
    best: "rated best", best_ties: "rated best, newest of {n}", highlight_best: "Highlight best shot",
    tag_excluded: "not evaluated, not in the median", tag_older: "older than the last 20, not in the median", tag_old_data: "older, profile not saved",
    older_too: "Also older brews without a saved profile (+{n})", old_ref: "Older brew: only bean, grind setting, recipe name and profile name are compared.", open_selected: "Open selected brew",
    effect: "Effect of {l}", effect_note: "Medians. Below 8 brews per value they are only a first hint and shown in grey.",
    spread: "Spread", sp_measure: "Measure", sp_median: "Median", sp_range: "Range", sp_sel: "Selected brew", range_to: "{a} to {b}",
    yield: "Yield", water: "Water", pmax: "Peak pressure",
    cmp_title: "Comparison", cmp_none_title: "Pick at least two brews", cmp_none_text: "Tick them in the list, four at most.",
    remove_brew: "Remove brew of {when}", profile: "Brew profile", dose: "Dose", target: "Target", dev: "Deviation from target", taste: "Main taste", of9: "{n} of 9",
    by: "by", date: "Date", pmax_y: "Peak pressure", yield_y: "Yield",
    t_in: " in {u}", t_by: "{y} by {x}", t_sub_e: "{n} espresso brews", t_sub_p: "{n} pour-over brews", t_recipes: " from {n} recipes", t_with: " with {r}",
    too_few_title: "Too little data", too_few_one: "A trend needs at least 8 brews, there is 1.", too_few: "A trend needs at least 8 brews, there are {n}.",
    leg_brew: "one brew", leg_med: "median from 8 brews", leg_roll: "moving median", one_recipe: "There is a median only for a single recipe.",
    tap_point: "Tap a point to see the brew", open: "Open", chart_points: "Chart with {n} points, arrow keys select a point",
    tasting: "What tastes how?", tasting_sub: "Medians per main taste", too_few_cell: "too few", first_short: "1st drop",
    f_bean: "Bean", f_recipe: "Recipe", f_prof: "Brew profile", f_ptype: "Phase type", f_grind: "Grind", f_rate: "Rating", f_range: "Period",
    f_taste: "Main taste", f_method: "Method", f_feat: "Phase feature", f_exit: "Phase changed by", f_end: "Shot ended by", f_sdose: "Set dose",
    f_dur: "Espresso time", f_durp: "Pour-over time", f_ratio: "Espresso ratio", f_ratiop: "Pour-over ratio",
    f_hit: "Target hit within 1 g", f_mod: "Recipe modified", f_gap: "Time since previous brew", f_off: "Evaluation",
    o_norate: "none", o_today: "Today", o_d7: "Last 7 days", o_d30: "Last 30 days", o_d90: "Last 90 days", o_year: "This year",
    espresso: "Espresso", pourover: "Pour-over", o_cap: "Pressure cap", o_ramp: "Ramp", o_target: "Target", o_manual: "by hand",
    o_yes: "yes", o_no: "no", o_evaluated: "evaluated", o_excluded: "not evaluated",
    o_lt25: "under 25 s", o_25_30: "25–30 s", o_30_35: "30–35 s", o_gt35: "over 35 s",
    o_lt150: "under 2:30", o_150_180: "2:30–3:00", o_gt180: "over 3:00",
    o_r25: "up to 1:2.5", o_r3: "1:2.5–1:3", o_r3p: "over 1:3", o_p15: "up to 1:15", o_p16: "1:15–1:16", o_p16p: "over 1:16",
    o_g15: "under 15 min", o_g60: "15–60 min", o_g60p: "over 1 h",
    taste_sweet: "sweet", taste_sour: "sour", taste_bitter: "bitter", taste_salty: "salty", taste_umami: "umami",
  },
};

const tr = (lang, key, vars) => {
  let s = (STRINGS[lang] || STRINGS.en)[key] ?? STRINGS.en[key] ?? key;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.split(`{${k}}`).join(String(v));
  return s;
};

/* ------------------------------------------------------------------ logic */

const isNum = (v) => typeof v === "number" && Number.isFinite(v);

function median(values) {
  const v = values.filter(isNum).sort((a, b) => a - b);
  if (!v.length) return null;
  const m = v.length >> 1;
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}
const medianOf = (rows, get) => {
  const v = rows.map(get).filter(isNum);
  return { value: median(v), n: v.length, few: v.length < MIN_N };
};

// A damaged stored brew has no start, or text that is no date: null. It stays
// the oldest and takes no part in anything by time.
const startOf = (r) => { const t = typeof r.start === "string" ? Date.parse(r.start) : NaN; return Number.isFinite(t) ? t : null; };
const orderOf = (r) => startOf(r) ?? -Number.MAX_VALUE;
const metric = (r, k) => (r.metrics && isNum(r.metrics[k]) ? r.metrics[k] : null);
const espresso = (r) => r.method !== "pourover";
// One decimal as the backend rounds the card's values (Python: an exact half
// goes to the even digit), so no view differs from the card by 0.1.
function round1(v) {
  if (Number.isInteger(v * 4) && !Number.isInteger(v * 2)) {
    const d = Math.trunc(v * 10);
    return (d % 2 ? d + Math.sign(v) : d) / 10;
  }
  return Number(v.toFixed(1));
}
// The brew time as the brew card writes it: from the pump start where the row
// has it. Rows count points in time from the timer start; these move them to
// the same clock. Pour-over and brews without a pump start stay as stored.
const timeOf = (r) => (espresso(r) && isNum(r.shot_time) ? r.shot_time : r.duration);
const fromPump = (r, t) => (isNum(t) && espresso(r) && isNum(r.pump_offset) ? round1(t + r.pump_offset) : t);
const firstDropOf = (r) => fromPump(r, metric(r, "first_drop"));
const peakTimeOf = (r) => fromPump(r, metric(r, "time_to_peak_pressure"));
const ratingOf = (r) => (r.rating && isNum(r.rating.overall) ? r.rating.overall : null);
const tastesOf = (r) => (r.rating && r.rating.tastes) || [];
const beanName = (r) => (r.bean && r.bean.name) || null;
const recipeName = (r) => (r.recipe && r.recipe.name) || null;
const profileName = (r) => (r.profile && r.profile.name) || null;
// a pour-over row has no target of its own: it is the last planned pour
const targetOf = (r) => (isNum(r.target) ? r.target : r.pours?.at(-1)?.target ?? null);
// Never recomputed: the backend leaves it out where the weight proves nothing
// (a cup put on the scale after the stop).
const deviation = (r) => metric(r, "target_deviation");
const hitOf = (r) => { const d = deviation(r); return d === null ? null : Math.abs(d) <= 1; };
const uniq = (a) => [...new Set(a)];
// The reason a phase ended, where the record names one. "end" only closes the
// record (timer stopped, unload, cut): it is no reason.
const exitOf = (p) => (p.exit && p.exit !== "end" ? p.exit : null);
// Digits a set value needs, so that two different values never read the same.
function decimals(v) {
  let d = 0;
  while (d < 4 && Math.abs(v * 10 ** d - Math.round(v * 10 ** d)) > 1e-6) d++;
  return d;
}

// What the station can do, read from its history: what no brew ever had does
// not appear (no empty rows, axes, filters or switches).
function capabilities(rows) {
  const c = { pressure: false, pump: false, profile: false, drop: false, grind: false, bean: false, boiler: false, resistance: false, target: false };
  for (const r of rows) {
    if (metric(r, "peak_pressure") !== null || r.pressure_points > 0) c.pressure = true;
    if (isNum(r.pump_offset)) c.pump = true;
    if (r.profile) c.profile = true;
    if (metric(r, "first_drop") !== null) c.drop = true;
    if (isNum(r.grind)) c.grind = true;
    if (r.bean) c.bean = true;
    if (isNum(r.boiler_temperature)) c.boiler = true;
    if (metric(r, "resistance") !== null) c.resistance = true;
    if (isNum(targetOf(r))) c.target = true;
  }
  return c;
}

// Calendar day in the zone HA shows times in: {iso, n: day number}.
function dayNumberer(timeZone) { // undefined: the browser's
  const f = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone });
  const cache = new Map();
  return (ts) => {
    const quarter = Math.floor(ts / 9e5); // every zone's midnight is on a quarter hour
    let d = cache.get(quarter);
    if (d === undefined) {
      const iso = f.format(new Date(ts));
      d = { iso, n: Math.floor(Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) / 864e5) };
      cache.set(quarter, d);
    }
    return d;
  };
}

const bucket = (v, list) => {
  if (!isNum(v)) return [];
  for (const [lim, key] of list) if (v < lim) return [key];
  return [];
};

// The filters. ``values(row, ctx)`` gives canonical keys (names, not ids: one
// bean has other ids in old and new brews); ``label`` turns a key into text.
// ``all``: every chosen value must occur; ``one``: single choice; ``hideOnly``:
// a filter with only this value says nothing and is left out.
function filterDefs() {
  const I = Infinity;
  const opt = (prefix) => (k, t) => t(prefix + k);
  return [
    { id: "bean", l: "f_bean", values: (r) => (beanName(r) ? [beanName(r)] : []) },
    { id: "recipe", l: "f_recipe", values: (r) => (recipeName(r) ? [recipeName(r)] : []) },
    { id: "prof", l: "f_prof", values: (r) => (profileName(r) ? [profileName(r)] : []), label: (k, t, ctx) => ctx.profileLabel(k) },
    { id: "ptype", l: "f_ptype", all: true, order: ["power", "flow", "pressure", "pause", "unknown"], hideOnly: "unknown",
      values: (r) => {
        if (!espresso(r)) return [];
        const list = r.phases || [];
        const known = uniq(list.map((p) => p.type).filter(Boolean));
        if (known.length) return known;
        return list.length || !r.secured ? ["unknown"] : [];
      }, label: opt("ty_") },
    { id: "grind", l: "f_grind", num: true, values: (r) => (isNum(r.grind) ? [String(r.grind)] : []), label: (k, t, ctx) => ctx.num(Number(k)) },
    { id: "rate", l: "f_rate", order: ["r8", "r6", "r4", "r1", "norate"], hideOnly: "norate",
      values: (r) => (ratingOf(r) === null ? ["norate"] : bucket(ratingOf(r), [[4, "r1"], [6, "r4"], [8, "r6"], [I, "r8"]])),
      label: (k, t) => (k === "norate" ? t("o_norate") : { r8: "8–9", r6: "6–7", r4: "4–5", r1: "1–3" }[k]) },
    { id: "range", l: "f_range", one: true, dynamic: true, order: ["today", "d7", "d30", "d90", "year"],
      values: (r, ctx) => {
        if (startOf(r) === null) return [];
        const d = ctx.day(startOf(r));
        const ago = ctx.todayN - d.n;
        return [ago < 1 && "today", ago < 7 && "d7", ago < 30 && "d30", ago < 90 && "d90", d.iso.slice(0, 4) === ctx.todayIso.slice(0, 4) && "year"].filter(Boolean);
      }, label: opt("o_") },
    { id: "taste", l: "f_taste", more: true, order: TASTES, values: (r) => tastesOf(r), label: opt("taste_") },
    { id: "method", l: "f_method", more: true, needs: "both", order: ["espresso", "pourover"], values: (r) => [espresso(r) ? "espresso" : "pourover"], label: (k, t) => t(k) },
    { id: "feat", l: "f_feat", more: true, all: true, order: ["cap", "ramp"],
      values: (r) => [(r.phases || []).some((p) => isNum(p.cap)) && "cap", (r.phases || []).some((p) => p.ramp) && "ramp"].filter(Boolean), label: opt("o_") },
    { id: "exit", l: "f_exit", more: true, all: true, values: (r) => uniq((r.phases || []).slice(0, -1).map(exitOf).filter(Boolean)), label: opt("ex_") },
    { id: "end", l: "f_end", more: true, order: ["target", "manual"], values: (r) => (r.end ? [r.end] : []), label: opt("o_") },
    { id: "sdose", l: "f_sdose", more: true, num: true, values: (r) => (isNum(r.set_dose) ? [String(r.set_dose)] : []), label: (k, t, ctx) => `${ctx.num(Number(k))} g` },
    { id: "dur", l: "f_dur", more: true, order: ["lt25", "25_30", "30_35", "gt35"],
      values: (r) => (espresso(r) ? bucket(timeOf(r), [[25, "lt25"], [30, "25_30"], [35, "30_35"], [I, "gt35"]]) : []), label: opt("o_") },
    { id: "durP", l: "f_durp", more: true, order: ["lt150", "150_180", "gt180"],
      values: (r) => (espresso(r) ? [] : bucket(r.duration, [[150, "lt150"], [180, "150_180"], [I, "gt180"]])), label: opt("o_") },
    { id: "ratio", l: "f_ratio", more: true, order: ["r25", "r3", "r3p"],
      values: (r) => (espresso(r) ? bucket(r.ratio, [[2.5, "r25"], [3, "r3"], [I, "r3p"]]) : []), label: opt("o_") },
    { id: "ratioP", l: "f_ratiop", more: true, order: ["p15", "p16", "p16p"],
      values: (r) => (espresso(r) ? [] : bucket(r.ratio, [[15, "p15"], [16, "p16"], [I, "p16p"]])), label: opt("o_") },
    { id: "hit", l: "f_hit", more: true, order: ["yes", "no"], values: (r) => (hitOf(r) === null ? [] : [hitOf(r) ? "yes" : "no"]), label: opt("o_") },
    { id: "mod", l: "f_mod", more: true, order: ["yes", "no"], hideOnly: "no", values: (r) => (r.recipe ? [r.recipe.modified ? "yes" : "no"] : []), label: opt("o_") },
    { id: "gap", l: "f_gap", more: true, dynamic: true, order: ["g15", "g60", "g60p"],
      values: (r, ctx) => { const g = ctx.gaps.get(r.id); return g === undefined ? [] : bucket(g, [[15, "g15"], [60, "g60"], [I, "g60p"]]); }, label: opt("o_") },
    { id: "off", l: "f_off", more: true, order: ["evaluated", "excluded"], hideOnly: "evaluated", values: (r) => [r.excluded ? "excluded" : "evaluated"], label: opt("o_") },
  ];
}

// Values per row are computed once (5,000 brews, a dozen filters). ``rows``
// newest first; the gap is to the brew before.
function makeFilterContext({ rows, day, now = Date.now(), num = String, profileLabel = (s) => s, cache = new WeakMap() }) {
  const today = day(now);
  const gaps = new Map();
  for (let i = 0; i + 1 < rows.length; i++) {
    const at = startOf(rows[i]), before = startOf(rows[i + 1]);
    if (at !== null && before !== null) gaps.set(rows[i].id, (at - before) / 60000);
  }
  return {
    day, todayN: today.n, todayIso: today.iso, gaps, num, profileLabel,
    values(def, row) {
      if (def.dynamic) return def.values(row, this);
      let c = cache.get(row);
      if (!c) cache.set(row, (c = {}));
      return c[def.id] || (c[def.id] = def.values(row, this));
    },
  };
}

// ``filters`` = {id: [keys], span: [from, to]}. OR within a filter, AND between.
function passes(row, filters, defs, ctx, skip) {
  const span = filters.span;
  if (span && skip !== "range") {
    if (startOf(row) === null) return false;
    const iso = ctx.day(startOf(row)).iso;
    if ((span[0] && iso < span[0]) || (span[1] && iso > span[1])) return false;
  }
  for (const d of defs) {
    const chosen = filters[d.id];
    if (!chosen || !chosen.length || d.id === skip) continue;
    const v = ctx.values(d, row);
    if (d.all ? !chosen.every((x) => v.includes(x)) : !chosen.some((x) => v.includes(x))) return false;
  }
  return true;
}
const applyFilters = (rows, filters, defs, ctx) => rows.filter((r) => passes(r, filters, defs, ctx));

// Which filters exist at all for this history, with every value that occurs.
function availableOptions(rows, defs, ctx) {
  const out = new Map();
  for (const d of defs) {
    const seen = new Set();
    for (const r of rows) for (const v of ctx.values(d, r)) seen.add(v);
    if (!seen.size || (d.hideOnly && seen.size === 1 && seen.has(d.hideOnly))) continue;
    if (d.needs === "both" && seen.size < 2) continue;
    const keys = d.order ? d.order.filter((k) => seen.has(k)) : [...seen].sort(d.num ? (a, b) => Number(a) - Number(b) : (a, b) => a.localeCompare(b));
    // every period is offered
    out.set(d.id, d.id === "range" ? d.order : keys);
  }
  return out;
}

// Hit count per option: the other filters applied; for an "all" filter its own
// choices too.
function facetCounts(rows, filters, defs, ctx, def) {
  const counts = new Map();
  const skip = def.all ? null : def.id;
  for (const r of rows) {
    if (!passes(r, filters, defs, ctx, skip)) continue;
    for (const v of ctx.values(def, r)) counts.set(v, (counts.get(v) || 0) + 1);
  }
  return counts;
}

const SORTS = {
  date: orderOf,
  dur: timeOf,
  rate: ratingOf,
  grind: (r) => r.grind,
  peakP: (r) => metric(r, "peak_pressure"),
  yield: (r) => r.yield,
};
// Columns of names, compared part by part; their first order is A to Z.
const TEXT_SORTS = {
  bean: [beanName, recipeName],
  prof: [(r, label) => (profileName(r) ? label(profileName(r)) : null)],
};
// Names as people order them: upper and lower case alike, "9" before "10".
const collators = new Map();
function collatorOf(lang) {
  let c = collators.get(lang);
  if (!c) collators.set(lang, (c = new Intl.Collator(lang, { numeric: true, sensitivity: "accent" })));
  return c;
}
// A brew without a value goes last in both directions; equal values: newest first.
function sortRows(rows, key, dir, { lang, profileLabel = (s) => s } = {}) {
  const text = TEXT_SORTS[key];
  const gets = text || [SORTS[key] || SORTS.date];
  const has = text ? (v) => !!v : isNum;
  const cmp = text ? collatorOf(lang).compare : (a, b) => a - b;
  const keyed = rows.map((r) => ({ r, v: gets.map((get) => get(r, profileLabel)), t: orderOf(r) }));
  keyed.sort((a, b) => {
    for (let i = 0; i < gets.length; i++) {
      const ah = has(a.v[i]), bh = has(b.v[i]);
      if (ah !== bh) return ah ? -1 : 1;
      const d = ah ? cmp(a.v[i], b.v[i]) * dir : 0;
      if (d) return d;
    }
    return b.t - a.t;
  });
  return keyed.map((k) => k.r);
}

/* ---- search ---- */

// Upper and lower case and accents do not matter ("ä" = "a", "ß" = "ss"),
// also for letters that do not split into a base and a mark ("ø" = "o").
const PLAIN = { ß: "ss", æ: "ae", œ: "oe", ø: "o", ł: "l", đ: "d", ð: "d", ħ: "h", ŧ: "t", ı: "i", þ: "th" };
const PLAIN_RE = new RegExp(`[${Object.keys(PLAIN).join("")}]`, "g");
const fold = (s) => String(s).toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace(PLAIN_RE, (c) => PLAIN[c]);
const searchWords = (q) => fold(q || "").split(/\s+/).filter(Boolean);
// Every word must be in one of the brew's names: bean, recipe or brew profile.
function searchRows(rows, q, { profileLabel = (s) => s, cache = new WeakMap() } = {}) {
  const words = searchWords(q);
  if (!words.length) return rows;
  return rows.filter((r) => {
    let names = cache.get(r);
    if (!names) {
      const prof = profileName(r);
      cache.set(r, (names = [beanName(r), recipeName(r), prof && profileLabel(prof)].filter(Boolean).map(fold)));
    }
    return words.every((w) => names.some((n) => n.includes(w)));
  });
}

/* ---- same shots ---- */

const sameValues = (v) => (v ? v.map((x) => `${x.key}=${x.value}`).sort().join(";") : "");
// ``v``: canonical value; ``secured``: only a brew that saved its set values has it.
const SAME_KEYS = [
  { id: "bean", l: "bean", v: beanName },
  { id: "grind", l: "k_grind", num: true, v: (r) => (isNum(r.grind) ? r.grind : null) },
  { id: "dose", l: "k_dose", num: true, secured: true, v: (r) => (isNum(r.set_dose) ? r.set_dose : null) },
  { id: "target", l: "k_target", secured: true, v: (r) => (r.set_target ? `${r.set_target.type}:${r.set_target.value}` : null) },
  { id: "values", l: "k_values", num: true, secured: true, v: (r) => (r.values ? sameValues(r.values) : null) },
  { id: "profile", l: "k_profile", secured: true, v: (r) => (r.profile ? r.profile.rev : null) },
];

// Secured brews compare ids, the profile version and the set values. An older
// brew knows only bean, grind and names: bean and grind compare by value, the
// rest by profile and recipe name.
function sameMatch(key, a, b) {
  if (key.id === "bean" && a.secured && b.secured && a.bean?.id && b.bean?.id) return a.bean.id === b.bean.id;
  // two profiles can have the same definition: id and version
  if (key.id === "profile" && a.secured && b.secured) return (a.profile?.id ?? null) === (b.profile?.id ?? null) && (a.profile?.rev ?? null) === (b.profile?.rev ?? null);
  if (!key.secured || (a.secured && b.secured)) return key.v(a) === key.v(b);
  if (key.id === "profile") return profileName(a) === profileName(b);
  return recipeName(a) === recipeName(b);
}

function sameGroup(rows, ref, free = [], includeOld = false) {
  const keys = SAME_KEYS.filter((k) => !free.includes(k.id));
  const old = includeOld || !ref.secured; // an older reference compares names only: older brews are its peers
  return rows.filter((r) => r.method === ref.method && !r.excluded && (r.secured || r.id === ref.id || old) && keys.every((k) => sameMatch(k, r, ref)));
}

// The list drawn: the newest SAME_MAX; an excluded or older reference brew is
// drawn too, but counts in no median.
function sameView(rows, ref, free, includeOld) {
  const all = sameGroup(rows, ref, free, includeOld);
  const list = all.slice(0, SAME_MAX);
  const extra = !list.some((r) => r.id === ref.id);
  return { all, list, extra, show: extra ? [...list, ref] : list };
}

// How many brews releasing one more value would add.
function sameGain(rows, ref, free, includeOld, id) {
  return sameGroup(rows, ref, [...free, id], includeOld).length - sameGroup(rows, ref, free, includeOld).length;
}

/* ---- recipe picker ---- */

// Every recipe with evaluated brews, the one brewed last first: {key, ref}. The
// reference is its newest secured brew, else its newest. Brews carry the name
// of their time, so a deleted or renamed recipe keeps it. Two recipes under one
// name stay two; an older brew without an id cannot say which of them it was.
function recipePicks(rows) {
  const nameKey = (r) => JSON.stringify([r.method, recipeName(r)]);
  const ids = new Map();
  for (const r of rows) {
    if (r.excluded || !recipeName(r) || !r.recipe.id) continue;
    if (!ids.has(nameKey(r))) ids.set(nameKey(r), new Set());
    ids.get(nameKey(r)).add(r.recipe.id);
  }
  const keyOf = (r) => {
    if (!recipeName(r)) return null;
    if (!(ids.get(nameKey(r))?.size > 1)) return nameKey(r);
    return r.recipe.id ? nameKey(r) + r.recipe.id : null;
  };
  const picks = new Map();
  for (const r of rows) { // newest first
    const key = r.excluded ? null : keyOf(r);
    if (key === null) continue;
    const had = picks.get(key);
    if (!had || (r.secured && !had.secured)) picks.set(key, r);
  }
  return { picks: [...picks].map(([key, ref]) => ({ key, ref })), keyOf };
}

/* ---- time alignment ---- */

// Seconds added to a curve's time (0 = timer start). ``pump``: from the pump
// start (a brew without a saved one starts at the timer and is marked);
// ``drop``: from the first drop (none: null, the brew cannot be aligned).
function alignOffset(row, mode) {
  if (row.method === "pourover") return 0;
  if (mode === "drop") { const d = metric(row, "first_drop"); return d === null ? null : -d; }
  return isNum(row.pump_offset) ? row.pump_offset : 0;
}
// "ab Zeitmessung": only where the station otherwise has a pump start.
const startsAtTimer = (row, caps) => caps.pump && row.method !== "pourover" && !isNum(row.pump_offset);

function metricPoints(curves, met, displayProfile) {
  if (!curves) return [];
  if (met === "p") return curves.pressure || [];
  if (met === "r") return curves.resistance || [];
  let p = curves.profile || [];
  if (met === "f" && displayProfile) p = displayProfile(p, 3);
  const i = met === "w" ? 1 : 2;
  return p.map((x) => [x[0], x[i]]);
}
const shifted = (points, offset) => points.map((p) => [p[0] + offset, p[1]]);

// Nearest value at time t; null when the nearest point is further than 2 s.
function valueAt(points, t) {
  let lo = 0, hi = points.length - 1;
  if (hi < 0) return null;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (points[m][0] < t) lo = m; else hi = m; }
  const p = Math.abs(points[lo][0] - t) <= Math.abs(points[hi][0] - t) ? points[lo] : points[hi];
  return Math.abs(p[0] - t) > 2 ? null : p[1];
}

function medianCurve(series, tMin, tMax, step) {
  const out = [];
  for (let t = tMin; t <= tMax + 1e-9; t += step) {
    const v = series.map((s) => valueAt(s, t)).filter(isNum);
    if (v.length >= Math.max(2, series.length / 2)) out.push([t, median(v)]);
  }
  return out;
}

/* ---- trends ---- */

const TREND_Y = {
  dur: { l: "time", u: "s", get: timeOf },
  yield: { l: "yield_y", u: "g", get: (r) => r.yield },
  dev: { l: "m_dev", u: "g", get: deviation },
  first: { l: "m_first_drop", u: "s", get: firstDropOf, esp: true },
  meanF: { l: "m_mean_flow", u: "g/s", get: (r) => metric(r, "mean_flow"), esp: true },
  peakP: { l: "pmax_y", u: "bar", get: (r) => metric(r, "peak_pressure"), esp: true },
  res: { l: "resistance", u: "bar/(g/s)", get: (r) => metric(r, "resistance"), esp: true },
  rate: { l: "rating", u: "", get: ratingOf },
};
const TREND_X = {
  grind: { l: "k_grind", get: (r) => r.grind, discrete: true },
  ts: { l: "date", get: (r) => (startOf(r) === null ? null : startOf(r) / 864e5) },
  rate: { l: "rating", get: ratingOf, discrete: true },
  dur: { l: "time", get: timeOf },
};

// Median of a window sliding over values sorted by x (kept sorted), so 5,000
// points stay cheap.
function rollingMedian(sorted) {
  const out = [];
  const w = Math.max(5, Math.round(sorted.length / 6)), half = w >> 1;
  const win = [];
  const find = (v) => { let lo = 0, hi = win.length; while (lo < hi) { const m = (lo + hi) >> 1; if (win[m] < v) lo = m + 1; else hi = m; } return lo; };
  let start = 0, end = 0;
  for (let i = half; i < sorted.length - half; i++) {
    for (; end <= i + half && end < sorted.length; end++) win.splice(find(sorted[end].b), 0, sorted[end].b);
    for (; start < i - half; start++) win.splice(find(sorted[start].b), 1);
    const m = win.length >> 1;
    out.push([sorted[i].a, win.length % 2 ? win[m] : (win[m - 1] + win[m]) / 2]);
  }
  return out;
}

// ``rows`` already filtered and without excluded ones. Several recipes: colours
// instead of a common median.
function trendModel(rows, { tx = "grind", ty = "dur", method } = {}) {
  const methods = uniq(rows.map((r) => (espresso(r) ? "espresso" : "pourover")));
  const po = methods.length > 1 ? method === "pourover" : methods[0] === "pourover";
  const pool = rows.filter((r) => !espresso(r) === po);
  const has = (def) => !(po && def.esp) && pool.some((r) => isNum(def.get(r)));
  const xs = Object.keys(TREND_X).filter((k) => pool.some((r) => isNum(TREND_X[k].get(r))));
  if (!xs.includes(tx)) tx = xs[0] || "ts";
  const ys = Object.keys(TREND_Y).filter((k) => k !== tx && has(TREND_Y[k]));
  if (!ys.includes(ty)) ty = ys.includes("dur") ? "dur" : ys[0] || "rate";
  const fx = TREND_X[tx], fy = TREND_Y[ty];
  const points = [];
  for (const r of pool) { const a = fx.get(r), b = fy.get(r); if (isNum(a) && isNum(b)) points.push({ row: r, a, b }); }
  const names = uniq(points.map((p) => recipeName(p.row) || ""));
  const multi = names.length > 1;
  const medians = [];
  let rolling = [];
  if (fx.discrete) {
    const groups = new Map();
    for (const p of points) { if (!groups.has(p.a)) groups.set(p.a, []); groups.get(p.a).push(p.b); }
    for (const [a, v] of [...groups].sort((x, y) => x[0] - y[0])) medians.push({ a, n: v.length, value: median(v), ok: !multi && v.length >= MIN_N });
  } else if (!multi && points.length >= MIN_N) {
    rolling = rollingMedian([...points].sort((a, b) => a.a - b.a));
  }
  return { po, both: methods.length > 1, tx, ty, xs, ys, points, names, multi, medians, rolling, few: points.length < MIN_N };
}

function tasteTable(rows) {
  return TASTES.map((taste) => {
    const q = rows.filter((r) => tastesOf(r).includes(taste));
    return {
      taste, n: q.length, few: q.length < MIN_N,
      dur: median(q.map(timeOf)),
      first: median(q.map(firstDropOf)),
      yield: median(q.map((r) => r.yield)),
      rate: median(q.map(ratingOf)),
    };
  });
}

// What of a row its curves depend on: not the rating, "do not evaluate" or
// the learned flag.
const curveState = ({ rating, excluded, learned, ...rest }) => JSON.stringify(rest);

/* ---- addresses ---- */

// /coffee-assistant, .../brew/<id>, .../same/<id>, .../compare/<id>,<id>, .../trends
function parseRoute(pathname, search = "") {
  const parts = pathname.split("/").filter(Boolean);
  const base = "/" + (parts[0] || "coffee-assistant");
  const view = ["brew", "same", "compare", "trends"].includes(parts[1]) ? parts[1] : "list";
  const rest = parts[2] ? decodeURIComponent(parts[2]) : "";
  const q = new URLSearchParams(search);
  const out = { base, view, entry: q.get("entry_id") || null };
  if (view === "brew" || view === "same") out.id = rest || null;
  if (view === "compare") out.ids = uniq(rest.split(",").filter(Boolean)).slice(0, CMP_MAX);
  if (view === "same") out.free = (q.get("free") || "").split(",").filter((k) => SAME_KEYS.some((s) => s.id === k));
  return out;
}
function buildPath({ base = "/coffee-assistant", view = "list", id, ids, entry, free }) {
  let path = base;
  if (view !== "list") path += `/${view}`;
  if ((view === "brew" || view === "same") && id) path += `/${encodeURIComponent(id)}`;
  if (view === "compare" && ids && ids.length) path += `/${ids.map(encodeURIComponent).join(",")}`;
  const q = [];
  if (entry) q.push(`entry_id=${encodeURIComponent(entry)}`);
  if (view === "same" && free && free.length) q.push(`free=${free.join(",")}`);
  return q.length ? `${path}?${q.join("&")}` : path;
}

/* ---- data ---- */

// The rows of one station. Change messages win over pages: a row touched or
// deleted while a page was on its way is neither lost nor doubled.
function createStore() {
  const rows = new Map();
  const touched = new Set();
  const deleted = new Set();
  let version = 0;
  let sorted = null;
  return {
    total: 0,
    complete: false,
    get version() { return version; },
    get(id) { return rows.get(id) || null; },
    has(id) { return rows.has(id); },
    list() {
      if (!sorted) sorted = [...rows.values()].map((r) => [orderOf(r), r]).sort((a, b) => b[0] - a[0] || (a[1].id < b[1].id ? 1 : -1)).map((x) => x[1]);
      return sorted;
    },
    applyPage(page) {
      for (const r of page) if (!touched.has(r.id) && !deleted.has(r.id)) rows.set(r.id, r);
      version++; sorted = null;
    },
    applyChange({ kind, brew_id: id, row }) {
      if (kind === "deleted" || !row) { rows.delete(id); deleted.add(id); }
      else { deleted.delete(id); touched.add(id); rows.set(id, row); }
      version++; sorted = null;
    },
  };
}

// Loads all pages, newest first. A cursor brew deleted meanwhile answers
// ``not_found``: start over (rows stay, ids are unique).
async function loadIndex(call, store, { entryId, limit = PAGE, onPage, cancelled = () => false } = {}) {
  let before = null, restarts = 0;
  for (;;) {
    let res;
    try {
      res = await call({ type: `${DOMAIN}/brew_index`, entry_id: entryId, limit, ...(before ? { before } : {}) });
    } catch (err) {
      if (before && err && err.code === "not_found" && restarts++ < 5) { before = null; continue; }
      throw err;
    }
    if (cancelled()) return;
    store.total = res.total;
    store.applyPage(res.rows);
    before = res.next;
    if (!before) store.complete = true;
    if (onPage) onPage(res);
    if (!before) return;
    await new Promise((r) => setTimeout(r)); // let input and paint in between pages
  }
}

// n colours of the ramp, spread over it.
function ramp(n, dark) {
  const L = RAMP[dark ? "dark" : "light"];
  const pick = { 1: [2], 2: [1, 3], 3: [0, 2, 4], 4: [0, 1, 2, 4] }[n];
  return pick ? pick.map((i) => L[i]) : Array.from({ length: n }, (_, i) => L[Math.floor((i * L.length) / n)]);
}

const LOGIC = {
  MIN_N, SAME_MAX, CMP_MAX, STRINGS, tr, median, capabilities, dayNumberer, filterDefs, makeFilterContext, passes, applyFilters,
  availableOptions, facetCounts, sortRows, searchRows, SAME_KEYS, sameGroup, sameView, sameGain, alignOffset, startsAtTimer, metricPoints, shifted,
  timeOf, firstDropOf, peakTimeOf, recipePicks, valueAt, medianCurve, rollingMedian, trendModel, tasteTable, parseRoute, buildPath, createStore, loadIndex, ramp,
};

/* ------------------------------------------------------------------ view helpers */

const ICONS = {
  menu: "M4 7h16M4 12h16M4 17h16", back: "M15 5l-7 7 7 7", next: "M9 5l7 7-7 7", trash: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13",
  down: "M6 9l6 6 6-6", x: "M6 6l12 12M18 6L6 18", check: "M5 12l5 5 9-10", lock: "M7 11V8a5 5 0 0 1 10 0v3M6 11h12v9H6z",
  unlock: "M7 11V8a5 5 0 0 1 9.6-2M6 11h12v9H6z", stack: "M3 17c4 0 5-10 9-10s4 5 9 5M3 20c5 0 6-8 10-8s4 4 8 4",
};
const icon = (n) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[n]}"></path></svg>`;
// the card's recipe chip (mdi:file-document)
const ICON_RECIPE = "M6,2A2,2 0 0,0 4,4V20A2,2 0 0,0 6,22H18A2,2 0 0,0 20,20V8L14,2H6M6,4H13V9H18V20H6V4M8,12V14H16V12H8M8,16V18H13V16H8Z";
const escapeHtml = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// Bring the live DOM to the markup without rebuilding it: focus, scroll of
// inner boxes and the mounted card elements stay.
function morph(target, html) {
  const tpl = document.createElement("template");
  tpl.innerHTML = html;
  patchChildren(target, tpl.content);
}
function patchChildren(from, to) {
  const keyed = new Map();
  for (const n of from.childNodes) if (n.nodeType === 1 && n.dataset.key) keyed.set(n.dataset.key, n);
  let at = from.firstChild;
  const focused = from.getRootNode().activeElement;
  for (const next of [...to.childNodes]) {
    const key = next.nodeType === 1 ? next.dataset.key : null;
    let old = null;
    if (key) old = keyed.get(key) || null;
    else if (at && at.nodeType === next.nodeType && (at.nodeType !== 1 || (at.nodeName === next.nodeName && !at.dataset.key))) old = at;
    if (old && old.nodeName !== next.nodeName) old = null;
    if (!old) { from.insertBefore(next, at); continue; }
    if (old === at) at = at.nextSibling;
    else if (focused && old.contains(focused)) {
      // moving a node takes the focus and an input's cursor away: move what is in front of it
      const after = old.nextSibling;
      let first = null;
      while (at !== old) { const n = at; at = at.nextSibling; from.insertBefore(n, after); first ||= n; }
      at = first || after;
    } else from.insertBefore(old, at);
    patchNode(old, next);
  }
  while (at) { const n = at.nextSibling; from.removeChild(at); at = n; }
}
function patchNode(old, next) {
  if (old.nodeType !== 1) { if (old.data !== next.data) old.data = next.data; return; }
  if (next.hasAttribute("data-frozen")) return; // a row that is drawn as it is
  const keep = old.dataset.keep !== undefined;
  // (a kept element's style is set by its mount)
  for (const a of [...old.attributes]) if (!next.hasAttribute(a.name) && !(keep && a.name === "style")) old.removeAttribute(a.name);
  for (const a of [...next.attributes]) if (old.getAttribute(a.name) !== a.value) old.setAttribute(a.name, a.value);
  if (keep) return;
  patchChildren(old, next);
  const tag = old.nodeName;
  if (tag === "SELECT") old.value = old.getAttribute("data-value") ?? old.value;
  else if (tag === "INPUT" && old.getRootNode().activeElement !== old) old.value = old.getAttribute("value") || "";
}

/* ------------------------------------------------------------------ element */

const STYLE = `
:host{display:block;height:100vh;height:100dvh;--ca-bg:var(--primary-background-color,#fafafa);--ca-card:var(--card-background-color,#fff);--ca-ink:var(--primary-text-color,#212121);--ca-soft:var(--secondary-text-color,#727272);--ca-line:var(--divider-color,rgba(127,127,127,.2));--ca-edge:color-mix(in srgb,var(--ca-ink) 22%,transparent);--ca-flow:var(--primary-color,#03a9f4);--ca-tint:color-mix(in srgb,var(--ca-flow) 14%,transparent);--ca-tintink:color-mix(in srgb,var(--ca-flow) 45%,var(--ca-ink));--ca-bg2:color-mix(in srgb,var(--ca-ink) 6%,transparent);--ca-grid:color-mix(in srgb,var(--ca-ink) 11%,transparent);--ca-on:var(--text-primary-color,#fff)}
.root{height:100%;overflow-y:auto;background:var(--ca-bg);color:var(--ca-ink);font:15px/1.45 var(--ha-font-family-body,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif);font-variant-numeric:tabular-nums;overscroll-behavior:contain;box-sizing:border-box;padding-bottom:calc(32px + env(safe-area-inset-bottom))}
.root.list{overflow-anchor:none}
.root *{box-sizing:border-box;min-width:0}
button,select,input,textarea{font:inherit;color:inherit}
button{cursor:pointer;background:none;border:0;padding:0}
button:focus-visible,select:focus-visible,input:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--ca-flow);outline-offset:2px}
button:disabled{opacity:.35;cursor:default}
h1,h2,h3,p{margin:0;font-weight:inherit}
.bar{position:sticky;top:0;z-index:5;background:var(--ca-bg);display:flex;align-items:center;gap:4px;min-height:56px;padding:env(safe-area-inset-top) 16px 0 8px;border-bottom:1px solid var(--ca-line)}
.bar h1{font-size:20px;margin:0 20px 0 8px;white-space:nowrap}
.bar nav{display:flex}
.ico{width:44px;height:44px;display:inline-flex;align-items:center;justify-content:center;border-radius:50%;flex:none}
.ico:hover{background:var(--ca-bg2)}
svg.i{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none}
.tab{height:56px;padding:0 14px;color:var(--ca-soft);border-bottom:2px solid transparent;white-space:nowrap}
.tab.on{color:var(--ca-tintink);border-color:var(--ca-flow);font-weight:600}
.bar .st-sel{margin-left:auto}
.page{max-width:1400px;margin:0 auto;padding:16px 24px 0;display:flex;flex-direction:column;gap:16px}
.card{position:relative;background:var(--ca-card);border-radius:var(--ha-card-border-radius,10px);box-shadow:var(--ha-card-box-shadow,0 1px 2px rgba(0,0,0,.1),0 4px 12px rgba(0,0,0,.08));border:var(--ha-card-border-width,0) solid var(--ha-card-border-color,var(--ca-line));padding:16px 20px}
.row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.chip,.opt,.btn{min-height:44px;padding:0 14px;border-radius:999px;border:1px solid var(--ca-edge);background:var(--ca-card);display:inline-flex;align-items:center;gap:6px;white-space:nowrap}
.chip.act,.opt.on{background:var(--ca-tint);border-color:var(--ca-flow);color:var(--ca-tintink);font-weight:600}
.chip.open{border-color:var(--ca-ink)}
.opt.none{color:var(--ca-soft);border-style:dashed}
.opt small{font-size:13px;color:var(--ca-soft);font-weight:400}
.btn.pri{background:var(--ca-flow);border-color:var(--ca-flow);color:var(--ca-on);font-weight:600}
.btn.txt{border-color:transparent;background:none;color:var(--ca-tintink);padding:0 10px}
.tools{display:flex;align-items:flex-start;gap:8px}
.search{display:flex;align-items:center;width:100%;max-width:440px;border:1px solid var(--ca-edge);border-radius:999px;background:var(--ca-card);padding:0 0 0 16px}
.search input{flex:1;height:44px;border:0;background:none;padding:0;font-size:16px;appearance:none;-webkit-appearance:none}
.search input::-webkit-search-cancel-button{display:none}
.search input:focus-visible{outline:0}
.search:focus-within{outline:2px solid var(--ca-flow);outline-offset:2px}
.search .ico[hidden]{display:none}
.search input:last-child,.search .ico[hidden]{margin-right:16px}
.more .btn{opacity:0}
.more .btn:focus-visible{opacity:1}
.tools>.row{flex:1}
.btn.clear{flex:none;border-color:var(--ca-ink);font-weight:600}
.fpanel{display:grid;gap:16px}
.fpanel.cols{grid-template-columns:repeat(2,minmax(0,1fr))}
h3{font-size:14px;color:var(--ca-soft);margin-bottom:8px}
h2{font-size:17px;font-weight:600}
.sum{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}
.stat b{display:block;font-size:26px;line-height:1.2;font-weight:500;white-space:nowrap;min-height:32px}
.stat b small{font-size:15px;color:var(--ca-soft);font-weight:400;margin-left:3px}
.stat.few b{color:var(--ca-soft)}
.stat span,.stat i{display:block;font-size:13px;color:var(--ca-soft);font-style:normal;min-height:19px}
.stat span{font-size:14px}
.t{width:100%;border-collapse:separate;border-spacing:0;table-layout:fixed}
.t th,.t td{text-align:left;padding:8px;border-bottom:1px solid var(--ca-line);vertical-align:middle;font-weight:400;overflow-wrap:anywhere}
.t thead th{overflow-wrap:normal}
.t th[scope=col]{color:var(--ca-soft);font-size:14px}
.t th button{min-height:44px;min-width:44px;color:var(--ca-soft);font-size:14px;text-align:left}
.t th button:hover{color:var(--ca-ink)}
.t tbody tr:last-child td,.t tbody tr:last-child th{border-bottom:0}
.t .r,.t .r button{text-align:right}
.t .nw{white-space:nowrap}
.t small{display:block;font-size:13px;color:var(--ca-soft);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.el{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.t.hov .el,.t.hov small{white-space:normal}
.t small.words{overflow-wrap:normal}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.t.hov tbody tr:hover td{background:var(--ca-bg2)}
.t tr.sel td{background:var(--ca-tint)}
.t tr.off,.litem.off{opacity:.55}
.t tr.eq td,td.few{color:var(--ca-soft)}
.lnk{text-align:left;min-height:44px;width:100%}
.lnk:hover .el{text-decoration:underline}
.u{text-decoration:underline;text-decoration-color:var(--ca-edge);text-underline-offset:3px}
.check{width:44px;height:44px;display:inline-flex;align-items:center;justify-content:center;flex:none}
.box{width:22px;height:22px;border-radius:6px;border:1.5px solid var(--ca-soft);display:inline-flex;align-items:center;justify-content:center;color:transparent;flex:none}
[aria-checked=true] .box,[aria-pressed=true] .box{background:var(--ca-flow);border-color:var(--ca-flow);color:var(--ca-on)}
.box svg.i{width:16px;height:16px;stroke-width:2.6}
.pill{display:inline-flex;align-items:center;gap:6px;background:var(--ca-tint);color:var(--ca-tintink);border-radius:999px;padding:3px 12px;font-size:14px;max-width:100%}
.pill svg{width:16px;height:16px;flex:none;fill:currentColor}
.rate{display:inline-flex;align-items:center;justify-content:center;min-width:30px;height:30px;border-radius:8px;background:var(--ca-bg2);font-weight:600}
.spark{display:block;width:90px;height:30px}
.selbar{position:sticky;bottom:12px;z-index:4;display:flex;align-items:center;gap:10px;flex-wrap:wrap;background:var(--ca-ink);color:var(--ca-card);border-radius:14px;padding:8px 10px 8px 18px;box-shadow:0 4px 14px rgba(0,0,0,.26)}
.selbar .btn.txt{color:inherit}
.grow{flex:1}
.soft{color:var(--ca-soft)}
.err{color:var(--error-color,#db4437)}
.leg{display:flex;flex-wrap:wrap;gap:4px 18px;color:var(--ca-soft);font-size:14px;min-height:21px}
.leg span{display:inline-flex;align-items:center;gap:7px;white-space:nowrap}
.leg b{color:var(--ca-ink);font-weight:500}
.leg i{width:22px;height:0;border-top:2.5px solid;flex:none}
svg.ch{display:block;width:100%;touch-action:pan-y;font-size:12px}
svg.ch text{fill:var(--ca-soft)}
.gl{stroke:var(--ca-grid);stroke-width:1}
.two{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:16px;align-items:start}
.side{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:20px}
.side.w{grid-template-columns:minmax(0,1fr) 380px}
.side>div{display:flex;flex-direction:column;gap:8px}
.dl{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 16px;padding:7px 0;border-bottom:1px solid var(--ca-line)}
.dl:last-child{border-bottom:0}
.dl b{font-weight:500;text-align:right}
.dl b.few{color:var(--ca-soft)}
.dl small{grid-column:1/-1;font-size:13px;color:var(--ca-soft)}
.mg{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:28px}
select{height:44px;max-width:100%;border:1px solid var(--ca-edge);border-radius:8px;background:var(--ca-card);padding:0 12px;font-size:16px}
input[type=date]{height:44px;border:1px solid var(--ca-edge);border-radius:8px;background:var(--ca-card);padding:0 10px;font-size:16px}
.seg{display:inline-flex;flex-wrap:wrap;border:1px solid var(--ca-edge);border-radius:12px;padding:3px;gap:2px;background:var(--ca-card)}
.segb{min-height:44px;padding:0 13px;border-radius:9px;white-space:nowrap}
.segb.on{background:var(--ca-tint);color:var(--ca-tintink);font-weight:600}
.keys{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px}
.key{border:1px solid var(--ca-edge);background:var(--ca-card);border-radius:10px;padding:8px 10px 8px 12px;text-align:left;display:grid;grid-template-columns:minmax(0,1fr) auto;align-content:start;align-items:center;min-height:60px}
.key span{font-size:13px;color:var(--ca-soft)}
.key b{font-weight:500;grid-column:1/-1;overflow-wrap:anywhere;line-height:1.25}
.key small{grid-column:1/-1;font-size:13px;color:var(--ca-soft)}
.key svg.i{width:17px;height:17px;color:var(--ca-soft)}
.key.free{border:1.5px dashed var(--ca-flow);background:var(--ca-tint)}
.mems{display:flex;flex-direction:column;max-height:452px;overflow:auto;margin:0 -8px}
.mem{display:grid;grid-template-columns:14px minmax(0,1fr) auto;gap:10px;align-items:center;text-align:left;padding:8px;border-radius:8px;min-height:52px;flex:none}
.mem:hover{background:var(--ca-bg2)}.mem.on{background:var(--ca-tint)}
.mem small{display:block;font-size:13px;color:var(--ca-soft)}
.dot{width:12px;height:12px;border-radius:50%;flex:none;display:inline-block}
.tag{border:1px solid var(--ca-edge);border-radius:999px;padding:2px 10px;font-size:13px;color:var(--ca-soft);white-space:nowrap}
.empty{text-align:center;padding:40px 16px}
.scroll{overflow-x:auto;background:linear-gradient(to right,var(--ca-card) 40%,transparent) 0 0/40px 100% no-repeat local,linear-gradient(to left,var(--ca-card) 40%,transparent) 100% 0/40px 100% no-repeat local,linear-gradient(to right,rgba(0,0,0,.16),transparent) 0 0/12px 100% no-repeat,linear-gradient(to left,rgba(0,0,0,.16),transparent) 100% 0/12px 100% no-repeat}
.litem{display:grid;grid-template-columns:44px minmax(0,1fr) auto;gap:0 4px;align-items:center;border-bottom:1px solid var(--ca-line)}
.litem.sel{background:var(--ca-tint)}
.litem .lnk{padding:10px 0}
.litem small{display:block;font-size:13px;color:var(--ca-soft)}
.ttl{display:flex;align-items:center;gap:8px;flex:1}
.ttl h2{white-space:nowrap}
.grp{display:inline-flex;align-items:center;flex:none}
.dnav{display:flex;align-items:center;gap:2px;margin-left:auto}
.dnav svg.i.solid{width:20px;height:20px;fill:currentColor;stroke:none}
.phone .dhead{row-gap:4px}
.phone .dhead .ttl{flex:1 1 100%;flex-wrap:wrap}
.phone .dhead .pill .el{white-space:normal;overflow-wrap:anywhere}
.hold{min-height:360px}
.res-hold{min-height:120px;margin-bottom:10px}
.stack{display:flex;flex-direction:column;gap:10px}
.skel{display:inline-block;width:3em;height:.8em;border-radius:4px;background:var(--ca-bg2)}
.banner{background:var(--ca-tint);border-radius:10px;padding:10px 14px}
.mid .keys{grid-template-columns:repeat(3,minmax(0,1fr))}
.mid .two,.mid .side,.mid .side.w{grid-template-columns:minmax(0,1fr)}
.mid .mems{max-height:320px}
.phone .page{padding:12px 12px 0;gap:12px}
.phone .card{padding:12px}
.phone .bar{flex-wrap:wrap;padding:env(safe-area-inset-top) 4px 0}
.phone .bar nav{width:100%}.phone .tab{height:46px;flex:1;padding:0 4px}
.phone .fl{flex-wrap:nowrap;overflow-x:auto;margin:0 -12px;padding:2px 12px 4px}
.phone .fl>*{flex:none}
.phone .fl>.chip{max-width:100%;white-space:normal;overflow-wrap:anywhere;text-align:left}
.phone .search{max-width:none}
.end{justify-content:flex-end}
.phone .rec{flex-wrap:nowrap}
.phone .rec select{flex:1}
.phone .fpanel.cols,.phone .mg{grid-template-columns:minmax(0,1fr);gap:16px}
.phone .sum{grid-template-columns:repeat(3,minmax(0,1fr))}
.phone .stat b{font-size:22px}
.phone .keys{grid-template-columns:repeat(2,minmax(0,1fr))}
.phone .t thead th .el,.phone .t thead th small{white-space:normal}
.phone .t thead th .el.date{white-space:nowrap}
.t.hov .el.date{white-space:nowrap}
`;

// Remembered while the page lives, so leaving the panel and coming back (or the
// card's link) keeps filters and selection.
const MEMORY = new Map();
const freshUi = () => ({
  f: {}, q: "", tf: null, open: null, sort: "date", dir: -1, limit: LIST_STEP, cmp: [], by: null, best: false, old: false,
  met: "f", align: "pump", tx: "grind", ty: "peakP", tm: null, hover: null,
});

const Base = typeof HTMLElement !== "undefined" ? HTMLElement : class {};

class CoffeeAssistantPanel extends Base {
  constructor() {
    super();
    if (!this.attachShadow) return;
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><div class="root"></div>`;
    this._root = this.shadowRoot.querySelector(".root");
    this._ui = freshUi();
    this._store = createStore();
    this._curves = new Map();
    this._curvePending = new Set();
    this._staleCurves = new Set(); // cached curves a change has overtaken
    this._sparks = new Map(); // small curve per brew; outlives the cached curves
    this._rowHtml = new WeakMap(); // markup of list rows, per stored row
    this._names = new WeakMap(); // folded names of a row, for the search
    this._rowCache = new WeakMap();
    this._defs = filterDefs();
    this._phase = "boot";
    this._stations = [];
    this._entry = null;
    this._gen = 0;
    this._wire();
  }

  /* ---- home assistant ---- */

  set hass(hass) {
    this._hass = hass;
    // HA assigns on every state change: redraw only when something shown changed.
    const sig = `${hass.locale?.language || hass.language}|${hass.locale?.time_zone}|${hass.themes?.darkMode}|${hass.themes?.theme}|${hass.dockedSidebar}`;
    for (const el of [this._view, this._rating, this._dialog]) if (el) el.hass = hass;
    if (sig !== this._sig) { this._sig = sig; this._dayFn = null; this._dark = null; this._render(); }
    this._maybeStart();
  }
  get hass() { return this._hass; }
  set panel(panel) { this._panel = panel; this._maybeStart(); }
  set narrow(v) { if (v !== this._narrow) { this._narrow = v; this._render(); } }
  set route(_route) { this._syncRoute(); }

  connectedCallback() {
    this._on = true;
    this._onNav = (ev) => this._syncRoute(ev.type === "popstate" ? ev : null);
    window.addEventListener("popstate", this._onNav);
    window.addEventListener("location-changed", this._onNav);
    this._ro = new ResizeObserver(() => this._resized());
    this._ro.observe(this);
    this._path = null;
    this._syncRoute();
    this._maybeStart();
  }
  disconnectedCallback() {
    this._on = false;
    window.removeEventListener("popstate", this._onNav);
    window.removeEventListener("location-changed", this._onNav);
    if (this._ro) this._ro.disconnect();
    this._teardown();
    this._started = false;
  }
  _unsubscribe() {
    const u = this._unsub;
    this._unsub = null;
    if (u) Promise.resolve(u).then((f) => f && f()).catch(() => {});
  }
  _teardown() {
    this._gen++;
    clearTimeout(this._retry);
    clearTimeout(this._reloadTimer);
    this._unsubscribe();
    const c = this._conn;
    if (c && c.removeEventListener) { c.removeEventListener("ready", this._onReady); c.removeEventListener("disconnected", this._onDown); }
    this._conn = null;
  }

  async _maybeStart() {
    if (this._started || !this._on || !this._hass || !this._panel) return;
    this._started = true;
    try {
      const url = this._panel.config && this._panel.config.card_url;
      if (!customElements.get(CARD_TAG) && url) await import(url);
    } catch (_e) { /* reported below as a stale card */ }
    const card = customElements.get(CARD_TAG);
    this._ca = card && card.shared;
    if (!this._ca) { this._phase = "stale"; this._render(); return; }
    this._connect();
  }

  _connect() {
    const conn = this._hass.connection;
    if (conn && conn.addEventListener && this._conn !== conn) {
      this._conn = conn;
      this._onReady = () => { this._offline = false; for (const id of [...this._curves.keys(), ...this._sparks.keys()]) this._staleCurves.add(id); if (this._brew) this._brew.stale = true; this._load(true); };
      this._onDown = () => { this._offline = true; this._render(); };
      conn.addEventListener("ready", this._onReady);
      conn.addEventListener("disconnected", this._onDown);
    }
    this._load(false);
  }

  _call(msg) { return this._hass.callWS(msg); }

  async _load(again) {
    const gen = ++this._gen;
    clearTimeout(this._retry);
    const later = () => { this._retry = setTimeout(() => this._load(again), 3000); };
    try {
      const { stations } = await this._call({ type: `${DOMAIN}/stations` });
      if (gen !== this._gen) return;
      this._stations = stations;
      if (!stations.length) { this._phase = "integration"; this._render(); later(); return; }
      const wanted = this._route && this._route.entry;
      const entry = (stations.find((s) => s.entry_id === wanted) || stations.find((s) => s.entry_id === this._entry) || stations[0]).entry_id;
      const switched = entry !== this._entry;
      this._entry = entry;
      if (switched) {
        this._ui = MEMORY.get(entry) || freshUi();
        MEMORY.set(entry, this._ui);
        this._store = createStore();
        this._curves.clear();
        this._sparks.clear();
        this._staleCurves.clear();
        this._brew = null;
        this._unsubscribe();
        this._applyRoute();
      }
      // A reload builds a fresh store beside the shown one and swaps when done.
      const fresh = again && this._store.list().length ? createStore() : this._store;
      this._loading = fresh;
      this._phase = "ready";
      if (!this._unsub) await this._subscribe(entry);
      if (gen !== this._gen) return;
      this._render();
      await loadIndex((m) => this._call(m), fresh, {
        entryId: entry,
        cancelled: () => gen !== this._gen,
        onPage: () => { if (fresh === this._store) this._render(); },
      });
      if (gen !== this._gen) return;
      this._store = fresh;
      this._loading = null;
      this._failed = false;
      this._fetchMaxPressure();
      this._render();
    } catch (err) {
      if (gen !== this._gen) return;
      if (err && (err.code === "unknown_command" || (err.code === "not_found" && !this._store.complete))) {
        this._phase = "integration";
        this._unsubscribe();
        this._render();
        later();
      } else {
        this._failed = true; this._phase = "ready"; this._render();
      }
    }
  }

  async _subscribe(entry) {
    const p = this._hass.connection.subscribeMessage(
      (msg) => {
        if (msg.entry_id !== this._entry) return;
        if (msg.change) this._changed(msg.change);
        else this._reloadSoon(); // rows changed without naming one (learned flags, upgraded metrics)
      },
      { type: `${DOMAIN}/subscribe_brews`, entry_id: entry },
    );
    this._unsub = p;
    try {
      await p;
    } catch (err) {
      if (this._unsub === p) this._unsub = null;
      throw err;
    }
  }

  _reloadSoon() {
    clearTimeout(this._reloadTimer);
    this._reloadTimer = setTimeout(() => this._load(true), 500);
  }

  _changed(change) {
    const id = change.brew_id;
    const viewed = this._route && this._route.view === "brew" && this._route.id === id;
    const neighbour = change.kind === "deleted" && viewed ? this._navNeighbour(id) : null;
    const was = this._store.get(id);
    const had = !!was;
    const newCurves = !(was && change.row && curveState(was) === curveState(change.row));
    this._store.applyChange(change);
    if (this._loading && this._loading !== this._store) this._loading.applyChange(change);
    if (change.kind === "added" && !had) this._store.total += 1;
    if (change.kind === "deleted") {
      if (had) this._store.total = Math.max(0, this._store.total - 1);
      this._ui.cmp = this._ui.cmp.filter((c) => c.id !== id);
    }
    // What is shown stays until the new curves are here.
    if (change.kind === "deleted") {
      this._curves.delete(id);
      this._sparks.delete(id);
      this._staleCurves.delete(id);
      if (this._brew && this._brew.id === id) this._brew = null;
    } else if (newCurves) {
      this._staleCurves.add(id);
      if (this._brew && this._brew.id === id) this._brew.stale = true;
    }
    if (change.kind === "deleted" && viewed) {
      this._go(neighbour ? { view: "brew", id: neighbour } : { view: "list" }, { replace: true });
      this._notice = "was_deleted";
    }
    this._render();
  }

  _fetchMaxPressure() {
    const entry = this._entry;
    this._call({ type: `${DOMAIN}/brews`, entry_id: entry, limit: 1 }).then((r) => {
      this._maxPressure = r && r.pressure ? r.pressure.max_pressure : null;
      if (this._view && entry === this._entry) this._view.maxPressure = this._maxPressure;
    }).catch(() => {});
  }

  /* ---- curves ---- */

  // The curves of these brews, as far as cached; the rest is fetched in
  // batches and the page drawn again when they are here.
  _curvesFor(ids) {
    const out = new Map(), need = [];
    for (const id of ids) {
      if (this._curves.has(id)) out.set(id, this._curves.get(id));
      if ((!this._curves.has(id) || this._staleCurves.has(id)) && !this._curvePending.has(id)) need.push(id);
    }
    for (let i = 0; i < need.length; i += CURVE_BATCH) this._fetchCurves(need.slice(i, i + CURVE_BATCH));
    return out;
  }
  async _fetchCurves(ids) {
    const entry = this._entry;
    ids.forEach((id) => { this._curvePending.add(id); this._staleCurves.delete(id); }); // a change from here on marks again
    try {
      const res = await this._call({ type: `${DOMAIN}/brew_curves`, entry_id: entry, brew_ids: ids });
      if (entry !== this._entry) return;
      for (const id of ids) {
        const curves = this._ca.readableCurves(res.curves[id] || null);
        this._curves.set(id, curves);
        const row = this._store.get(id);
        if (row) this._sparks.set(id, this._spark(row, curves));
      }
      while (this._curves.size > CURVE_CACHE) this._curves.delete(this._curves.keys().next().value);
    } catch (_e) {
      // retried with the next render after a short pause
      await new Promise((r) => setTimeout(r, 3000));
      if (entry === this._entry) ids.forEach((id) => this._staleCurves.add(id));
    } finally {
      ids.forEach((id) => this._curvePending.delete(id));
    }
    this._render();
  }

  /* ---- routing ---- */

  _syncRoute(popEvent) {
    // HA announces the navigation away from the panel while it is still attached.
    if (!this._on || !window.location.pathname.startsWith("/coffee-assistant")) return;
    const path = window.location.pathname + window.location.search;
    if (path === this._path) return;
    this._path = path;
    const route = parseRoute(window.location.pathname, window.location.search);
    this._route = route;
    this._ui.open = null;
    this._ui.hover = null;
    this._error = null;
    this._notice = null;
    this._applyRoute();
    if (route.entry && this._entry && route.entry !== this._entry) { this._load(false); return; }
    this._render();
    const state = (popEvent && popEvent.state) || window.history.state;
    this._root.scrollTop = (state && state.caScroll) || 0;
    this._checkStation();
  }

  // A station that is away after a failed reload says so only when asked: at
  // each step the page asks, and shows "loading" until it is back.
  async _checkStation() {
    if (this._phase !== "ready" || !this._entry) return;
    const entry = this._entry;
    const res = await this._call({ type: `${DOMAIN}/stations` }).catch(() => null);
    if (res && entry === this._entry && this._phase === "ready" && !res.stations.some((s) => s.entry_id === entry)) this._load(true);
  }

  _applyRoute() {
    const r = this._route;
    if (!r) return;
    if (r.view === "compare" && r.ids && r.ids.length && r.ids.join() !== this._ui.cmp.map((c) => c.id).join()) {
      this._ui.cmp = r.ids.map((id, slot) => ({ id, slot }));
    }
  }

  // Each view is a step of the browser history; ``replace`` for paging.
  _go({ keepScroll, ...to }, { replace = false } = {}) {
    const route = { base: (this._route && this._route.base) || "/coffee-assistant", entry: this._stations.length > 1 ? this._entry : null, ...to };
    const url = buildPath(route);
    const state = window.history.state || {};
    const depth = state.caDepth || 0;
    const y = this._root.scrollTop;
    if (replace) window.history.replaceState({ ...state, caDepth: depth, caScroll: keepScroll ? y : 0 }, "", url);
    else {
      window.history.replaceState({ ...state, caScroll: y }, "");
      window.history.pushState({ caDepth: depth + 1, caScroll: 0 }, "", url);
    }
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace } }));
    this._syncRoute();
  }

  _back() {
    if ((window.history.state || {}).caDepth > 0) window.history.back();
    else this._go({ view: "list" }, { replace: true });
  }

  /* ---- formats ---- */

  get _lang() {
    if (this._ca) return this._ca.lang(this._hass);
    return String(this._hass?.locale?.language || this._hass?.language || "en").startsWith("de") ? "de" : "en";
  }
  _t(key, vars) { return tr(this._lang, key, vars); }
  _n(v, d = 1) { return this._ca.fmt.number(this._hass, v, d); }
  _nn(v) { return this._n(v, isNum(v) ? decimals(v) : 0); }
  _setRatio(v) { return this._ca.fmt.ratio(this._hass, v, Math.max(1, decimals(v))); }
  _sg(v, d = 1) { return v === null || v === undefined ? "–" : (Math.round(v * 10 ** d) > 0 ? "+" : "") + this._n(v, d).replace("-", "−"); }
  _grind(r) { return isNum(r.grind) ? this._ca.fmt.grind(r.grind, r.grind_step, this._lang) : "–"; }
  _profile(label) { return this._ca.fmt.profileName(label, this._lang); }
  _dur(r, d = timeOf(r)) { return !isNum(d) ? "–" : espresso(r) ? `${this._n(d)} s` : this._ca.fmt.mmss(d); }
  _when(iso) { return this._ca.fmt.when(this._hass, iso); }
  _shortWhen(iso) { return this._ca.fmt.whenShort(this._hass, iso); }
  // Days and times as the brew card shows them (``fmt.when``): the browser's
  // zone, the page language.
  _day(ts) {
    if (!this._dayFn) this._dayFn = dayNumberer();
    return this._dayFn(ts);
  }
  _shortDate(ts) {
    return new Intl.DateTimeFormat(this._lang, { day: "numeric", month: "numeric" }).format(ts);
  }
  // "Heute" / "Gestern" / "So, 20.12." and the time, for the list.
  _dateParts(iso) {
    if (!this._fmts || this._fmts.sig !== this._sig) {
      const l = this._lang;
      this._fmts = {
        sig: this._sig,
        time: new Intl.DateTimeFormat(l, { hour: "2-digit", minute: "2-digit" }),
        day: new Intl.DateTimeFormat(l, { weekday: "short", day: "numeric", month: "numeric" }),
      };
    }
    const ts = startOf({ start: iso });
    if (ts === null) return ["–", ""];
    const ago = this._day(Date.now()).n - this._day(ts).n;
    const day = ago === 0 ? this._t("today") : ago === 1 ? this._t("yesterday") : this._fmts.day.format(ts);
    return [day, this._fmts.time.format(ts)];
  }

  get _isDark() {
    if (this._dark === null || this._dark === undefined) {
      // A theme without modes keeps its colours in either mode: judge by the card background.
      const probe = document.createElement("i");
      probe.style.color = "var(--ca-card)";
      this._root.appendChild(probe);
      const m = getComputedStyle(probe).color.match(/[\d.]+/g);
      probe.remove();
      this._dark = m ? (0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]) / 255 < 0.45 : !!this._hass?.themes?.darkMode;
    }
    return this._dark;
  }

  /* ---- layout ---- */

  _resized() {
    const w = this.clientWidth;
    this._scheduleFill(); // a taller window shows more rows
    if (!w || w === this._w) return;
    this._w = w;
    this._render();
  }
  get _width() { return this._w || this.clientWidth || 1180; }
  get _phone() { return this._width < PHONE_W; }
  get _mid() { return this._width < MID_W; }
  // inner width of a card in the page
  get _inner() { return Math.min(1400, this._width) - (this._phone ? 24 : 48) - (this._phone ? 24 : 40); }

  /* ---- rendering ---- */

  _render() {
    if (!this._root || !this._hass || !this._on || this._rendering) return;
    this._rendering = true;
    try {
      const list = this._route?.view === "list";
      this._root.className = `root${this._phone ? " phone" : ""}${this._mid ? " mid" : ""}${list ? " list" : ""}`;
      // Brews that come or go above the screen must not move what is on it.
      const reset = this._reset;
      this._reset = false;
      const data = this._store && (this._drawnStore !== this._store || this._drawnVersion !== this._store.version);
      const anchors = list && data && !reset ? this._anchors() : [];
      this._drawnStore = this._store;
      this._drawnVersion = this._store?.version;
      this._mounts = [];
      morph(this._root, this._html());
      for (const m of this._mounts) m();
      for (const [key, top] of anchors) {
        const el = this._root.querySelector(`[data-key="${CSS.escape(key)}"]`);
        if (el) { this._root.scrollTop += el.getBoundingClientRect().top - top; break; }
      }
      // a new filter, search or sorting starts at the top of the list
      if (reset) {
        const start = this._root.querySelector('[data-key="list"],[data-key="nomatch"]');
        if (start && start.getBoundingClientRect().top < this._root.getBoundingClientRect().top) this._root.scrollTop = 0;
      }
    } finally {
      this._rendering = false;
    }
    this._scheduleFill();
  }

  // The first rows on screen and where they are, once the list's start is above it.
  _anchors() {
    const rows = this._root.querySelectorAll('[data-key="list"] [data-key^="r-"]');
    if (!rows.length) return [];
    const top = this._root.getBoundingClientRect().top;
    if (rows[0].getBoundingClientRect().top >= top) return [];
    let lo = 0, hi = rows.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (rows[mid].getBoundingClientRect().bottom > top) hi = mid; else lo = mid + 1;
    }
    return [...Array(3).keys()].map((i) => rows[lo + i]).filter(Boolean).map((el) => [el.dataset.key, el.getBoundingClientRect().top]);
  }

  // More rows are drawn before the end of the list comes on screen.
  _scheduleFill() {
    if (this._fillFrame || !this._root) return;
    this._fillFrame = requestAnimationFrame(() => { this._fillFrame = 0; this._fill(); });
  }
  _fill() {
    if (!this._on || this._route?.view !== "list") return;
    // rows drawn above a button reached by keyboard would push it away
    if (this.shadowRoot.activeElement?.matches('[data-act="more"]:focus-visible')) return;
    const end = this._root.querySelector('[data-key="more"]');
    const height = this._root.clientHeight;
    if (!end || !height) return;
    if (end.getBoundingClientRect().top - this._root.getBoundingClientRect().bottom > Math.max(600, height * 1.5)) return;
    this._ui.limit += MORE_STEP;
    this._render();
  }

  _toStart() {
    this._ui.limit = LIST_STEP;
    this._reset = true;
  }

  _html() {
    const t = (k, v) => escapeHtml(this._t(k, v));
    const route = this._route || { view: "list" };
    const tab = route.view === "same" ? "same" : route.view === "trends" ? "trends" : "list";
    const menu = this._narrow || this._hass.dockedSidebar === "always_hidden";
    const station = this._stations.length > 1
      ? `<select class="st-sel" data-key="station" data-change="station" aria-label="${t("station")}" data-value="${escapeHtml(this._entry)}">${this._stations.map((s) => `<option value="${escapeHtml(s.entry_id)}"${s.entry_id === this._entry ? " selected" : ""}>${escapeHtml(s.title)}</option>`).join("")}</select>` : "";
    const head = `<header class="bar" data-key="bar">${menu ? `<button class="ico" data-act="menu" aria-label="${t("menu")}">${icon("menu")}</button>` : ""}<h1>${t("panel_title")}</h1><nav>${["list", "same", "trends"].map((v) => `<button class="tab${tab === v ? " on" : ""}" data-act="tab" data-v="${v}"${tab === v ? ' aria-current="page"' : ""}>${t("tab_" + v)}</button>`).join("")}</nav>${station}</header>`;
    return `${head}<main class="page" data-key="page-${route.view}">${this._body(route)}</main>`;
  }

  _body(route) {
    const t = (k, v) => escapeHtml(this._t(k, v));
    const box = (title, text, extra = "") => `<div class="card empty"><h2>${title}</h2>${text ? `<p class="soft">${text}</p>` : ""}${extra}</div>`;
    if (this._phase === "stale") return box(t("stale"), "", `<p><button class="btn pri" data-act="reload">${t("reload")}</button></p>`);
    if (this._phase === "integration") return box(t("integration_loading"), "");
    if (this._phase === "boot") return `<div class="card hold" aria-busy="true"></div>`;
    const store = this._store;
    const banner = this._offline ? `<p class="banner" role="status" data-key="offline">${t("offline")}</p>`
      : this._failed ? `<p class="banner err" role="alert" data-key="failed">${t("load_error")} <button class="btn txt" data-act="retry">${t("retry")}</button></p>` : "";
    const notice = this._notice ? `<p class="banner" role="status" data-key="notice">${t(this._notice)}</p>` : "";
    const rows = store.list();
    if (store.complete && !rows.length) return banner + box(t("empty_title"), t("empty_text"));
    const c = this._capsCache;
    if (!c || c.s !== store || c.v !== store.version) this._capsCache = { s: store, v: store.version, c: capabilities(rows) };
    this._caps = this._capsCache.c;
    const need = route.view === "same" || route.view === "trends" || route.view === "compare";
    if (!rows.length || (need && !store.complete)) return banner + `<div class="card hold" aria-busy="true"></div>`;
    const view = { list: "_listHtml", brew: "_detailHtml", same: "_sameHtml", compare: "_compareHtml", trends: "_trendsHtml" }[route.view];
    return banner + notice + this[view](route);
  }

  /* ---- shared pieces ---- */

  _ctx() {
    const rows = this._store.list();
    const c = this._ctxCache;
    const today = this._day(Date.now()).iso;
    if (c && c.s === this._store && c.v === this._store.version && c.sig === this._sig && c.today === today) return c.ctx;
    // row values do not depend on other rows, so their cache survives new versions
    if (!c || c.sig !== this._sig) this._rowCache = new WeakMap();
    const ctx = makeFilterContext({
      rows, day: (ts) => this._day(ts), num: (v) => this._nn(v), profileLabel: (s) => this._profile(s), cache: this._rowCache,
    });
    this._ctxCache = { s: this._store, v: this._store.version, sig: this._sig, today, ctx, avail: availableOptions(rows, this._defs, ctx), filtered: new Map() };
    return ctx;
  }

  // The brews the search field lets through (the Brews view only).
  _searched(q) {
    if (this._namesSig !== this._sig) { this._namesSig = this._sig; this._names = new WeakMap(); }
    return searchRows(this._store.list(), q, { profileLabel: (s) => this._profile(s), cache: this._names });
  }

  _filtered(filters, q = "") {
    const ctx = this._ctx();
    const key = JSON.stringify([filters, searchWords(q)]);
    const c = this._ctxCache;
    let out = c.filtered.get(key);
    if (!out) c.filtered.set(key, (out = applyFilters(this._searched(q), filters, this._defs, ctx)));
    return out;
  }

  // One "clear all" for every view that narrows what is shown, at the right end
  // of its first row.
  _tools(row, on) {
    return `<div class="tools" data-key="tools">${row}${on ? this._clearButton() : ""}</div>`;
  }
  _clearButton() {
    return `<button class="btn clear" data-key="clear" data-act="resetF">${icon("x")}${escapeHtml(this._t("clear_all"))}</button>`;
  }

  _searchField() {
    const q = this._ui.q, t = (k) => escapeHtml(this._t(k));
    return `<div class="search" data-key="search" role="search"><input type="search" data-key="q" data-q value="${escapeHtml(q)}" placeholder="${t("search")}" aria-label="${t("search")}" enterkeyhint="search" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false"><button class="ico" data-key="qx" data-act="clearQ" aria-label="${t("search_clear")}"${q ? "" : " hidden"}>${icon("x")}</button></div>`;
  }

  _filterBar(which) {
    const t = (k, v) => escapeHtml(this._t(k, v));
    const ctx = this._ctx(), avail = this._ctxCache.avail, F = this._ui[which], open = this._ui.open;
    const defs = this._defs.filter((d) => avail.has(d.id));
    const prim = defs.filter((d) => !d.more), sec = defs.filter((d) => d.more);
    const label = (d, k) => (d.label ? d.label(k, (x) => this._t(x), ctx) : k);
    const span = F.span;
    const chip = (d) => {
      const chosen = F[d.id] || [];
      let val = chosen.length ? `: ${chosen.length > 1 ? this._t("chosen", { n: chosen.length }) : label(d, chosen[0])}` : "";
      if (d.id === "range" && span) val = `: ${span[0] || "…"} ${this._t("to")} ${span[1] || this._t("today_word")}`;
      const act = chosen.length || (d.id === "range" && span);
      return `<button class="chip${act ? " act" : ""}${open === d.id ? " open" : ""}" data-key="chip-${d.id}" data-act="panel" data-v="${d.id}" aria-expanded="${open === d.id}">${t(d.l)}${escapeHtml(val)}${icon("down")}</button>`;
    };
    const nsec = sec.filter((d) => (F[d.id] || []).length).length;
    // also a filter whose chip is gone (its last value left the history) is one to clear
    const q = which === "f" ? this._ui.q : "";
    const anyF = !!span || this._defs.some((d) => (F[d.id] || []).length) || searchWords(q).length > 0;
    let panel = "";
    const shown = open === "more" ? sec : prim.filter((d) => d.id === open);
    if (shown.length) {
      const rows = this._searched(q);
      const groups = shown.map((d) => {
        const counts = facetCounts(rows, F, this._defs, ctx, d);
        const chosen = F[d.id] || [];
        return `<div data-key="g-${d.id}"><h3>${t(d.l)}${d.all ? ` (${t("all_required")})` : ""}</h3><div class="row">${avail.get(d.id).map((k) => {
          const on = chosen.includes(k), n = counts.get(k) || 0;
          return `<button class="opt${on ? " on" : n ? "" : " none"}" data-key="o-${escapeHtml(k)}" data-act="opt" data-f="${d.id}" data-v="${escapeHtml(k)}" aria-pressed="${on}">${escapeHtml(label(d, k))} <small>${n}</small></button>`;
        }).join("")}</div></div>`;
      }).join("");
      const dates = open === "range" ? `<div class="row"><label>${t("from")} <input type="date" data-change="span0" value="${span?.[0] || ""}"></label><label>${t("to")} <input type="date" data-change="span1" value="${span?.[1] || ""}"></label></div>` : "";
      panel = `<div class="card" data-key="fpanel"><div class="fpanel${open === "more" ? " cols" : ""}">${groups}</div>${dates}<div class="row"><span class="grow"></span><button class="btn txt" data-act="panel" data-v="">${t("close")}</button></div></div>`;
    }
    const chips = `<div class="row fl" data-key="filters">${prim.map(chip).join("")}${sec.length ? `<button class="chip${nsec ? " act" : ""}${open === "more" ? " open" : ""}" data-key="chip-more" data-act="panel" data-v="more" aria-expanded="${open === "more"}">${t("more_filters")}${nsec ? ` (${nsec})` : ""}${icon("down")}</button>` : ""}</div>`;
    // on the phone the chips keep the whole width; "clear all" follows below
    if (!this._phone) return this._tools(chips, anyF) + panel;
    return this._tools(chips, false) + panel + (anyF ? `<div class="row end" data-key="clearrow">${this._clearButton()}</div>` : "");
  }

  _canCompare(row) {
    const cmp = this._ui.cmp;
    if (cmp.some((c) => c.id === row.id)) return true;
    const first = cmp.length ? this._store.get(cmp[0].id) : null;
    return cmp.length < CMP_MAX && (!first || first.method === row.method);
  }
  _pick(id) {
    const cmp = this._ui.cmp;
    if (cmp.some((c) => c.id === id)) this._ui.cmp = cmp.filter((c) => c.id !== id);
    else {
      const row = this._store.get(id);
      if (!row || !this._canCompare(row)) return;
      const slot = [0, 1, 2, 3].find((n) => !cmp.some((c) => c.slot === n));
      this._ui.cmp = [...cmp, { id, slot }]; // a shot keeps its colour
    }
    if (this._route.view === "compare") this._go({ view: "compare", ids: this._ui.cmp.map((c) => c.id), keepScroll: true }, { replace: true });
    this._render();
  }
  _method(row) { return this._t(espresso(row) ? "espresso" : "pourover"); }

  _selectionBar() {
    const cmp = this._ui.cmp;
    if (!cmp.length) return "";
    const t = (k, v) => escapeHtml(this._t(k, v));
    const first = this._store.get(cmp[0].id);
    const tail = cmp.length === CMP_MAX ? this._t("sel_full") : first ? this._t("sel_only", { m: this._method(first) }) : "";
    return `<div class="selbar" data-key="selbar" role="region" aria-label="${t("compare")}"><span role="status">${t("selected", { n: cmp.length })}${escapeHtml(tail)}</span><span class="grow"></span><button class="btn txt" data-act="clearCmp">${t("clear_selection")}</button><button class="btn pri" data-act="toCompare"${cmp.length < 2 ? " disabled" : ""}>${t("compare")}</button></div>`;
  }

  _spark(row, curves) {
    if (!curves) return `<svg class="spark" viewBox="0 0 90 30" aria-hidden="true"></svg>`;
    const pts = curves.profile || [];
    const tm = pts.length ? pts[pts.length - 1][0] : 1;
    const i = espresso(row) ? 2 : 1;
    let m = 0.1;
    for (const p of pts) if (p[i] > m) m = p[i];
    const x = (v) => 1 + (v / (tm || 1)) * 88;
    const path = (list, y) => this._ca.chart.monotonePath(list.map((p) => [x(p[0]), y(p)]));
    const main = path(pts, (p) => 27 - (p[i] / m) * 24);
    const press = curves.pressure ? path(curves.pressure, (p) => 27 - (p[1] / 10) * 24) : "";
    return `<svg class="spark" viewBox="0 0 90 30" aria-hidden="true">${press ? `<path d="${press}" fill="none" stroke="${this._ca.colors.pressure}" stroke-width="1"></path>` : ""}<path d="${main}" fill="none" stroke="${this._ca.colors.flow}" stroke-width="1.6"></path></svg>`;
  }

  /* ---- list ---- */

  _summary(pool) {
    const t = (k, v) => this._t(k, v);
    const done = this._store.complete;
    const val = pool.filter((r) => !r.excluded), esp = val.filter(espresso);
    const sp = esp.length ? esp : val, spo = !esp.length && val.length > 0;
    const med = t(spo ? "median_pourover" : "median_espresso");
    const dur = medianOf(sp, timeOf), ratio = medianOf(sp, (r) => r.ratio), rate = medianOf(val, ratingOf);
    const withTarget = val.filter((r) => hitOf(r) !== null);
    const out = pool.length - val.length;
    const items = [
      { l: t("brews"), v: done ? String(pool.length) : null, h: done ? (out ? t("excluded_n", { n: out }) : t("of_total", { n: this._store.total })) : t("loading_more", { n: this._store.list().length, total: this._store.total }) },
      { l: t("time"), v: !isNum(dur.value) ? "–" : spo ? this._ca.fmt.mmss(dur.value) : this._n(dur.value), u: spo ? "min" : "s", h: med, few: dur.few },
      { l: t("ratio"), v: isNum(ratio.value) ? this._ca.fmt.ratio(this._hass, ratio.value, spo ? 1 : 2) : "–", h: med, few: ratio.few },
      ...(this._caps.target ? [{ l: t("hit"), v: withTarget.length ? String(Math.round((withTarget.filter(hitOf).length / withTarget.length) * 100)) : "–", u: "%", h: t("within_1g"), few: withTarget.length < MIN_N }] : []),
      { l: t("rating"), v: this._n(rate.value, 1), h: t("median_of", { n: rate.n }), few: rate.few },
    ];
    return `<section class="card sum" data-key="sum">${items.map((q, i) => {
      // medians of a partly loaded history would be wrong: placeholders until it is complete
      const pending = !done && i > 0;
      return `<div class="stat${q.few ? " few" : ""}"><span>${escapeHtml(q.l)}</span><b>${pending || q.v === null ? '<span class="skel"></span>' : `${escapeHtml(q.v)}${q.u ? `<small>${q.u}</small>` : ""}`}</b><i>${pending ? "" : escapeHtml(q.h)}</i></div>`;
    }).join("")}</section>`;
  }

  _types(row) {
    if (!espresso(row)) return row.pours ? this._t("pours_n", { n: row.pours.length }) : "";
    const known = uniq((row.phases || []).map((p) => p.type).filter(Boolean));
    if (known.length) return known.map((k) => this._t("ty_" + k)).join(" · ");
    return !row.secured && this._caps.profile ? this._t("types_unknown") : "";
  }

  _listHtml() {
    const t = (k, v) => escapeHtml(this._t(k, v));
    const ui = this._ui, caps = this._caps;
    const pool = this._filtered(ui.f, ui.q);
    // (its text is set by the search, so a redraw leaves it alone)
    const hits = `<div class="sr" role="status" data-key="hits" data-keep></div>`;
    const body = this._searchField() + hits + this._filterBar("f") + this._summary(pool);
    const lang = this._hass.locale?.language || this._hass.language || "en";
    const order = `${ui.sort}|${ui.dir}|${this._sig}`;
    if (this._sortCache?.pool !== pool || this._sortCache.order !== order) this._sortCache = { pool, order, rows: sortRows(pool, ui.sort, ui.dir, { lang, profileLabel: (s) => this._profile(s) }) };
    const sorted = this._sortCache.rows;
    const shown = sorted.slice(0, ui.limit);
    if (!pool.length) {
      return body + (this._store.complete
        ? `<div class="card empty" data-key="nomatch"><h2>${t("nomatch_title")}</h2><p class="soft">${t("nomatch_text")}</p><p><button class="btn pri" data-act="resetF">${t("reset_filters")}</button></p></div>`
        : `<div class="card hold" aria-busy="true"></div>`) + this._selectionBar();
    }
    if (!this._phone) {
      const need = shown.filter((r) => !this._sparks.has(r.id) || this._staleCurves.has(r.id));
      for (const [id, c] of this._curvesFor(need.map((r) => r.id))) if (!this._sparks.has(id)) this._sparks.set(id, this._spark(this._store.get(id), c));
    }
    const cmpSet = new Set(ui.cmp.map((c) => c.id));
    // the time column is wider while it has to name the timer
    const timed = !this._phone && pool.some((r) => startsAtTimer(r, caps));
    const vals = (r, on, can) => {
      const [day, hm] = this._dateParts(r.start);
      const when = [day, hm].filter(Boolean).join(" ");
      const rate = ratingOf(r);
      return {
        day, hm, on, when, rate: rate === null ? "–" : String(rate), tastes: tastesOf(r).map((x) => this._t("taste_" + x)).join(", "),
        check: `<button class="check" role="checkbox" aria-checked="${on}" data-act="pick" data-id="${escapeHtml(r.id)}" aria-label="${t("select_brew", { when })}"${can ? "" : " disabled"}><span class="box">${icon("check")}</span></button>`,
        open: `data-act="open" data-id="${escapeHtml(r.id)}" aria-label="${t("open_brew", { when })}"`,
        timer: startsAtTimer(r, caps),
      };
    };
    const more = sorted.length - shown.length;
    // Scrolling draws the rest; the button is for who gets there without it.
    const moreBtn = more > 0 ? `<div class="row more" data-key="more"><span class="grow"></span><button class="btn txt" data-act="more">${t(more > MORE_STEP ? "show_more" : "show_rest", { n: Math.min(MORE_STEP, more), rest: more })}</button><span class="grow"></span></div>` : "";
    const recipe = (r) => recipeName(r) || this._t("no_recipe");
    // A row that is already drawn as it would be is left alone: deep in a long
    // list only the new rows cost time.
    const live = new Map();
    for (const el of this._root.querySelectorAll('[data-key="list"] [data-key^="r-"]')) live.set(el.dataset.key, el);
    const drawn = new Map();
    const today = this._day(Date.now()).iso;
    const locale = `${this._sig}|${this._hass.locale?.number_format}|${this._hass.locale?.time_format}|${today}`;
    const rows = (tag, mode, build) => shown.map((r) => {
      const on = cmpSet.has(r.id), can = this._canCompare(r), spark = this._sparks.get(r.id);
      const key = `${locale}|${mode}|${on}|${can}`;
      let c = this._rowHtml.get(r);
      if (!c || c.key !== key || c.spark !== spark) this._rowHtml.set(r, (c = { key, spark, html: build(r, vals(r, on, can)) }));
      const name = `r-${r.id}`;
      if (live.get(name)?._html === c.html) return `<${tag} data-key="${escapeHtml(name)}" data-frozen></${tag}>`;
      drawn.set(name, c.html);
      return c.html;
    }).join("");
    this._mounts.push(() => {
      if (drawn.size) for (const el of this._root.querySelectorAll('[data-key="list"] [data-key^="r-"]')) if (drawn.has(el.dataset.key)) el._html = drawn.get(el.dataset.key);
    });
    let table;
    if (this._phone) {
      // every column of the table, both ways
      const sorts = [["date:-1", "sort_date_desc"], ["date:1", "sort_date_asc"], ["rate:-1", "sort_rate"], ["rate:1", "sort_rate_asc"], ["dur:1", "sort_dur_asc"], ["dur:-1", "sort_dur_desc"], ["bean:1", "sort_bean_asc"], ["bean:-1", "sort_bean_desc"], ...(caps.profile ? [["prof:1", "sort_prof_asc"], ["prof:-1", "sort_prof_desc"]] : []), ["yield:-1", "sort_yield_desc"], ["yield:1", "sort_yield_asc"], ...(caps.pressure ? [["peakP:-1", "sort_pressure"], ["peakP:1", "sort_pressure_asc"]] : []), ...(caps.grind ? [["grind:1", "sort_grind"], ["grind:-1", "sort_grind_desc"]] : [])];
      table = `<div class="row" data-key="sortrow"><label for="ca-sort">${t("sort")}</label><select id="ca-sort" class="grow" data-change="sort" data-value="${ui.sort}:${ui.dir}">${sorts.map(([v, l]) => `<option value="${v}"${v === `${ui.sort}:${ui.dir}` ? " selected" : ""}>${t(l)}</option>`).join("")}</select></div>${rows("div", `phone|${caps.grind}|${caps.pump}`, (r, v) => {
        return `<div class="litem${v.on ? " sel" : ""}${r.excluded ? " off" : ""}" data-key="r-${escapeHtml(r.id)}">${v.check}<button class="lnk" ${v.open}><span class="el">${escapeHtml(recipe(r))}</span><small>${escapeHtml(v.when)}${caps.grind && isNum(r.grind) ? ` · ${t("grind_n", { g: this._grind(r) })}` : ""}</small><small>${this._n(r.dose)} → ${this._n(r.yield)} g · ${this._dur(r)}${v.timer ? ` · ${t("from_timer")}` : ""}</small></button><div style="text-align:right"><span class="rate">${v.rate}</span><small>${escapeHtml(r.excluded ? this._t("not_evaluated") : v.tastes)}</small></div></div>`;
      })}`;
    } else {
      const mid = this._mid;
      // only while the bean column keeps 140 px beside the fixed ones
      const durW = timed ? 100 : 76;
      const fixed = 50 + DATE_W + 130 + durW + 106 + 96 + (caps.grind && !mid ? 80 : 0) + (caps.pressure && !mid ? 80 : 0);
      const profileFits = caps.profile && this._inner - fixed >= 160 + 140;
      const cols = [
        { k: "check", w: 50 },
        { k: "date", w: DATE_W, h: "col_date", s: "date" },
        { k: "bean", h: "col_bean", s: "bean" },
        ...(profileFits ? [{ k: "prof", w: 160, h: "col_profile", s: "prof" }] : []),
        ...(caps.grind && !mid ? [{ k: "grind", w: 80, h: "col_grind", s: "grind", r: 1 }] : []),
        { k: "yield", w: 130, h: "col_dose", s: "yield", r: 1 },
        { k: "dur", w: durW, h: "col_time", s: "dur", r: 1 },
        ...(caps.pressure && !mid ? [{ k: "peakP", w: 80, h: "col_pmax", s: "peakP", r: 1 }] : []),
        { k: "curve", w: 106, h: "col_curve" },
        { k: "rate", w: 96, h: "col_rating", s: "rate" },
      ];
      const th = (c) => {
        if (c.k === "check") return `<th scope="col" style="width:${c.w}px"></th>`;
        const on = ui.sort === c.s;
        const inner = c.s ? `<button data-act="sortBy" data-v="${c.s}">${t(c.h)}${on ? (ui.dir < 0 ? " ↓" : " ↑") : ""}</button>` : t(c.h);
        return `<th scope="col"${c.w ? ` style="width:${c.w}px"` : ""}${c.r ? ' class="r"' : ""}${c.s ? ` aria-sort="${on ? (ui.dir < 0 ? "descending" : "ascending") : "none"}"` : ""}>${inner}</th>`;
      };
      const td = (c, r, v) => {
        switch (c.k) {
          case "check": return `<td>${v.check}</td>`;
          case "date": return `<td><button class="lnk" ${v.open}><span class="el date">${escapeHtml(v.day)}</span><small>${escapeHtml(v.hm)}</small></button></td>`;
          case "bean": return `<td><button class="lnk" ${v.open}><span class="el">${escapeHtml(beanName(r) || this._t("unknown_bean"))}</span><small>${escapeHtml(recipe(r))}</small></button></td>`;
          case "prof": return `<td><span class="el">${escapeHtml(profileName(r) ? this._profile(profileName(r)) : "–")}</span><small>${escapeHtml(this._types(r))}</small></td>`;
          case "grind": return `<td class="r">${this._grind(r)}</td>`;
          case "yield": return `<td class="r">${this._n(r.dose)} → ${this._n(r.yield)} g<small>${isNum(r.ratio) ? this._ca.fmt.ratio(this._hass, r.ratio, 2) : ""}</small></td>`;
          case "dur": return `<td class="r">${this._dur(r)}${v.timer ? `<small class="words">${t("from_timer")}</small>` : ""}</td>`;
          case "peakP": return `<td class="r">${metric(r, "peak_pressure") === null ? "–" : `${this._n(metric(r, "peak_pressure"))} bar`}</td>`;
          case "curve": return `<td>${this._sparks.get(r.id) || this._spark(r)}</td>`;
          default: return `<td><span class="rate">${v.rate}</span><small>${escapeHtml(r.excluded ? this._t("not_evaluated") : v.tastes)}</small></td>`;
        }
      };
      table = `<table class="t hov" data-key="table"><thead><tr>${cols.map(th).join("")}</tr></thead><tbody>${rows("tr", `${cols.map((c) => c.k)}|${caps.pump}`, (r, v) => `<tr data-key="r-${escapeHtml(r.id)}" class="${r.excluded ? "off" : v.on ? "sel" : ""}">${cols.map((c) => td(c, r, v)).join("")}</tr>`)}</tbody></table>`;
    }
    return body + `<section class="card" data-key="list">${table}${moreBtn}</section>` + this._selectionBar();
  }

  /* ---- detail ---- */

  // Paging runs through the filtered list when the brew is in it; the newest is n / n.
  _navList(id) {
    const filtered = this._filtered(this._ui.f, this._ui.q);
    const inF = filtered.some((r) => r.id === id);
    return { list: inF ? filtered : this._store.list(), filtered: inF && filtered.length < this._store.list().length };
  }
  _navNeighbour(id) {
    if (!this._store.has(id) || !this._hass || !this._ca) return null;
    const { list } = this._navList(id);
    const i = list.findIndex((r) => r.id === id);
    const n = list[i + 1] || list[i - 1];
    return n ? n.id : null;
  }

  // The brew with its curves as the card reads it (``coffee_assistant/brew``).
  _fetchBrew(id) {
    const entry = this._entry;
    const current = this._brew;
    if (current && current.id === id && !current.stale) return current;
    const slot = { id, data: current && current.id === id ? current.data : null, stale: false };
    this._brew = slot;
    this._call({ type: `${DOMAIN}/brew`, entry_id: entry, brew_id: id }).then((r) => {
      if (this._brew !== slot) return;
      slot.data = r.brew;
      this._render();
    }).catch(() => {
      if (this._brew !== slot) return;
      slot.failed = true;
      this._render();
    });
    return slot;
  }

  _detailHtml(route) {
    const t = (k, v) => escapeHtml(this._t(k, v));
    const row = this._store.get(route.id);
    if (!row) {
      if (!this._store.complete) return `<div class="card hold" aria-busy="true"></div>`;
      return `<div class="card empty"><h2>${t("not_found")}</h2><p><button class="btn pri" data-act="tab" data-v="list">${t("to_list")}</button></p></div>`;
    }
    const caps = this._caps, po = !espresso(row);
    const { list, filtered } = this._navList(row.id);
    const i = list.findIndex((r) => r.id === row.id);
    const newer = list[i - 1], older = list[i + 1];
    const group = sameGroup(this._store.list(), row);
    const brew = this._fetchBrew(row.id);
    const can = this._canCompare(row), inCmp = this._ui.cmp.some((c) => c.id === row.id);
    const first = this._ui.cmp.length ? this._store.get(this._ui.cmp[0].id) : null;
    const hint = can ? "" : this._ui.cmp.length >= CMP_MAX ? this._t("cmp_full") : this._t("cmp_has", { m: first ? this._method(first) : "" });
    const recipe = recipeName(row);
    // bean, grind and pump profile are in the card's own detail line below; it
    // names no pour-over profile
    const pourProfile = po && profileName(row) ? this._profile(profileName(row)) : null;
    const sub = [this._when(row.start), pourProfile, startsAtTimer(row, caps) ? this._t("from_timer") : null].filter(Boolean).join(" · ");
    const tags = `${recipe ? `<span class="pill"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON_RECIPE}"></path></svg><span class="el">${escapeHtml(recipe)}</span></span>` : ""}${row.recipe?.modified ? `<span class="tag">${t("modified")}</span>` : ""}${row.excluded ? `<span class="tag">${t("not_evaluated")}</span>` : ""}`;
    const curves = !po && caps.resistance ? this._curvesFor([row.id]).get(row.id) : null;
    const resist = !po && caps.resistance ? `<div class="res-hold" data-key="res-${escapeHtml(row.id)}">${this._resistanceHtml(row, curves)}</div>` : "";
    this._mounts.push(() => this._mountView(row, brew));
    this._mounts.push(() => this._mountRating(row));
    this._mounts.push(() => this._mountDialog(row));
    const top = `<section class="card" data-key="d-top">
<div class="row dhead" data-key="d-head"><div class="ttl"><button class="ico" data-act="back" aria-label="${t("back")}">${icon("back")}</button><h2>${escapeHtml(this._ca.t(this._hass, po ? "title_pourover" : "title"))}</h2>${tags}</div>
<div class="dnav"><button class="ico" data-act="askDelete" aria-label="${escapeHtml(this._ca.t(this._hass, "delete"))}">${icon("trash")}</button>
${this._replayButton(row)}
<span class="grp"><button class="ico" data-act="step" data-id="${escapeHtml(older?.id || "")}" aria-label="${escapeHtml(this._ca.t(this._hass, "older"))}"${older ? "" : " disabled"}>${icon("back")}</button><span>${list.length - i} / ${list.length}</span><button class="ico" data-act="step" data-id="${escapeHtml(newer?.id || "")}" aria-label="${escapeHtml(this._ca.t(this._hass, "newer"))}"${newer ? "" : " disabled"}>${icon("next")}</button></span></div></div>
<p class="soft" data-key="d-sub">${escapeHtml(sub)}${filtered ? ` · ${t("in_filtered")}` : ""}</p>
${brew.failed ? `<p class="err" role="alert" data-key="d-failed">${t("load_error")}</p>` : ""}
<div class="hold" data-key="view" data-keep data-mount="view"></div>${resist}
<div class="row" data-key="d-actions"><button class="btn pri" data-act="toSame" data-id="${escapeHtml(row.id)}">${icon("stack")}${t("same_btn", { n: group.length })}</button><button class="btn" data-act="pick" data-id="${escapeHtml(row.id)}"${can ? "" : " disabled"}>${t(inCmp ? "rm_cmp" : "add_cmp")}</button><span class="soft">${escapeHtml(hint)}</span><span class="grow"></span><button class="btn txt" data-act="toggleExcluded" data-id="${escapeHtml(row.id)}">${t(row.excluded ? "include" : "exclude")}</button></div>
${this._error ? `<p class="err" role="alert" data-key="d-err">${escapeHtml(this._error)}</p>` : ""}</section>`;
    const table = po ? this._poursHtml(row) : this._phasesHtml(row);
    const rating = `<section class="card" data-key="rating" data-keep data-mount="rating"></section>`;
    return `${top}<div class="two" data-key="two">${table || `<div data-key="notable"></div>`}${rating}</div>${this._metricsHtml(row, group)}<div data-key="dialog" data-keep data-mount="dialog"></div>` + this._selectionBar();
  }

  _mountView(row, brew) {
    const host = this._root.querySelector('[data-mount="view"]');
    if (!host) return;
    if (!this._view) {
      this._view = document.createElement("coffee-assistant-brew-view");
      this._view.addEventListener("coffee-brew-view-layout", () => this._render());
      this._view.addEventListener("coffee-brew-view-hover", (ev) => { this._resT = ev.detail.t; this._paintResistance(); });
      // The view plays the brew (the card's replay); this page draws the button and the resistance chart from its state.
      this._view.addEventListener("coffee-brew-view-replay", (ev) => { if (!ev.detail.replaying) this._resT = null; this._paintReplay(); this._paintResistance(); });
    }
    const view = this._view;
    // the mockup's plot (250 px, 190 px narrow); the card's default is too low here
    const chartH = this._inner < 560 ? 250 : 310;
    if (this._chartH !== chartH) { this._chartH = chartH; view.config = { chart_height: chartH }; }
    view.hass = this._hass;
    view.target = { entry_id: this._entry }; // a real brew at this station ends a replay
    view.maxPressure = this._maxPressure ?? null;
    if (view.parentNode !== host) host.appendChild(view);
    const notes = this._notes(row);
    const key = JSON.stringify(notes);
    if (this._notesKey !== key) { this._notesKey = key; view.notes = notes; }
    // Never the previous brew's curves while the next one loads.
    const data = brew.data || null;
    if (this._shownBrew !== data) { this._shownBrew = data; view.brew = data ? { ...data } : null; }
    host.style.minHeight = data ? "0" : `${chartH + 160}px`;
    this._paintReplay();
  }

  // The replay button of the brew shown: the card's icons and names. No button
  // while the curves load or where there are none (its place stays).
  _replayState(row) {
    const view = this._view, on = !!view && this._shownBrew?.id === row.id && view.replayable;
    const playing = on && view.replaying;
    return { on, playing, label: this._ca.t(this._hass, playing ? "replay_stop" : "replay_start"), path: this._ca.icons[playing ? "stop" : "play"] };
  }
  _replayButton(row) {
    const s = this._replayState(row);
    return `<button class="ico" data-key="d-replay" data-act="replay" data-id="${escapeHtml(row.id)}" aria-label="${escapeHtml(s.label)}" title="${escapeHtml(s.label)}"${s.on ? "" : ` style="visibility:hidden"`}><svg class="i solid" viewBox="0 0 24 24" aria-hidden="true"><path d="${s.path}"></path></svg></button>`;
  }
  _paintReplay() {
    const b = this._root.querySelector('[data-act="replay"]');
    const row = b && this._store.get(b.dataset.id);
    if (!row) return;
    const s = this._replayState(row);
    b.style.visibility = s.on ? "" : "hidden";
    b.setAttribute("aria-label", s.label);
    b.title = s.label;
    b.querySelector("path").setAttribute("d", s.path);
  }

  // Set values below the card's tiles (the card itself shows only the target).
  _notes(row) {
    const out = {};
    if (isNum(row.set_dose)) out.dose = this._t("set_dose", { v: this._nn(row.set_dose) });
    if (row.set_target?.type === "ratio") out.ratio = this._t("set_ratio", { v: this._setRatio(row.set_target.value) });
    const g = sameGroup(this._store.list(), row);
    const m = medianOf(g, timeOf);
    if (g.length > 2 && isNum(m.value)) out.time = this._t("same_median", { n: g.length, v: this._dur(row, m.value) });
    if (metric(row, "mean_pressure") !== null) out.pressure = this._t("avg_main", { v: this._n(metric(row, "mean_pressure")) });
    return out;
  }

  _mountRating(row) {
    const host = this._root.querySelector('[data-mount="rating"]');
    if (!host) return;
    if (!this._rating) {
      this._rating = document.createElement("coffee-assistant-rating");
      this._rating.addEventListener("coffee-rating-saved", (ev) => { const r = ev.detail.row; if (r) this._changed({ kind: "updated", brew_id: ev.detail.brew_id, row: r }); });
    }
    const el = this._rating;
    el.hass = this._hass;
    el.target = { entry_id: this._entry };
    el.variant = "panel";
    const key = `${row.id}|${JSON.stringify(row.rating)}`;
    if (this._ratingKey !== key) { this._ratingKey = key; el.brew = row; }
    if (el.parentNode !== host) host.appendChild(el);
  }

  _mountDialog(row) {
    const host = this._root.querySelector('[data-mount="dialog"]');
    if (!host) return;
    if (!this._dialog) {
      this._dialog = document.createElement("coffee-assistant-delete-dialog");
      this._dialog.addEventListener("coffee-brew-deleted", (ev) => {
        const id = ev.detail.brew_id;
        if (this._store.has(id)) this._changed({ kind: "deleted", brew_id: id, row: null });
        this._notice = null;
        this._render();
      });
    }
    this._dialog.hass = this._hass;
    this._dialog.target = { entry_id: this._entry };
    if (this._dialog.parentNode !== host) host.appendChild(this._dialog);
    this._dialogRow = row;
  }

  // The puck resistance on the time axis of the card's chart above it: the
  // view's clock (0 = pump start); the stored points count from the timer
  // start, ``geometry.offset`` earlier.
  _resistanceHtml(row, curves) {
    const t = (k) => escapeHtml(this._t(k));
    const head = `<div class="leg"><span><i style="border-color:var(--ca-ink)"></i>${t("resistance")} <b data-res-val>${t("resistance_unit")}</b></span><span>${t("resistance_hint")}</span></div>`;
    this._res = null;
    if (curves === undefined) return head;
    const pts = curves?.resistance || [];
    if (!pts.length || metric(row, "resistance") === null) return head + `<p class="soft">–</p>`;
    const g = (this._view && this._view.geometry) || {};
    const W = g.width || this._inner;
    const padL = g.padLeft ?? this._ca.chart.PAD.left;
    const padR = g.padRight ?? this._ca.chart.PRESSURE_PAD_RIGHT;
    const profile = curves.profile || [];
    const off = g.offset ?? (isNum(row.pump_offset) ? row.pump_offset : 0);
    const tMax = g.tMax ?? (profile.length ? profile[profile.length - 1][0] : pts[pts.length - 1][0]) + off;
    const tMin = g.tMin ?? 0;
    const H = 120, top = 8, bottom = 8;
    const yAxis = this._ca.chart.axis(pts.reduce((m, p) => Math.max(m, p[1]), 0), 1, 3);
    const x = (v) => padL + ((v - tMin) / (tMax - tMin || 1)) * (W - padL - padR);
    const y = (v) => top + (H - top - bottom) * (1 - Math.min(v, yAxis.max) / yAxis.max);
    const grid = yAxis.ticks.map((v) => `<line class="gl" x1="${padL}" x2="${W - padR}" y1="${y(v)}" y2="${y(v)}"></line><text x="${padL - 6}" y="${y(v) + 4}" text-anchor="end">${this._nn(v)}</text>`).join("");
    // (Samples before the axis - the timer ran before the pump - are not drawn.)
    const d = this._ca.chart.monotonePath(pts.filter((p) => p[0] + off >= tMin - 1e-9).map((p) => [x(p[0] + off), y(p[1])]));
    this._res = { id: row.id, pts, x, off, tMin, tMax, width: W };
    const at = this._resistanceAt();
    const shownHead = head.replace(`<b data-res-val>${t("resistance_unit")}</b>`, `<b data-res-val>${escapeHtml(at.text)}</b>`);
    return `${shownHead}<svg class="ch" viewBox="0 0 ${W} ${H}" role="img" aria-label="${t("resistance")}">${grid}<clipPath id="res-clip"><rect data-res-clip x="0" y="0" width="${at.clip}" height="${H}"></rect></clipPath><path data-res-ghost d="${d}" fill="none" stroke="var(--ca-ink)" stroke-width="1.8" opacity="0.18" visibility="${at.playing ? "visible" : "hidden"}"></path><path data-res-line clip-path="url(#res-clip)" d="${d}" fill="none" stroke="var(--ca-ink)" stroke-width="1.8"></path><line data-res-cross x1="${at.x}" x2="${at.x}" y1="${top}" y2="${H - bottom}" stroke="var(--ca-ink)" stroke-width="1" visibility="${at.on ? "visible" : "hidden"}"></line></svg>`;
  }

  // The value and line of the resistance chart at the time the card's chart
  // reads out, or at the replay's time: then the curve is drawn up to there,
  // over a faint whole one, as the card's chart is.
  _resistanceAt() {
    const r = this._res, unit = this._t("resistance_unit");
    const playing = !!r && !!this._view?.replaying && this._shownBrew?.id === r.id;
    const t = playing ? this._view.replayTime : this._resT;
    const on = !!r && isNum(t) && t >= r.tMin && t <= r.tMax;
    const v = on ? valueAt(r.pts, t - r.off) : null;
    const clip = !r ? 0 : playing && isNum(t) ? Math.max(0, r.x(Math.min(t, r.tMax))) : r.width;
    return { on, playing, clip, x: on ? r.x(t) : 0, text: isNum(v) ? `${this._n(v)} ${unit}` : unit };
  }
  _paintResistance() {
    const val = this._root.querySelector("[data-res-val]");
    if (!val) return;
    const at = this._resistanceAt();
    val.textContent = at.text;
    this._root.querySelector("[data-res-clip]")?.setAttribute("width", at.clip);
    this._root.querySelector("[data-res-ghost]")?.setAttribute("visibility", at.playing ? "visible" : "hidden");
    const line = this._root.querySelector("[data-res-cross]");
    if (!line) return;
    line.setAttribute("x1", at.x);
    line.setAttribute("x2", at.x);
    line.setAttribute("visibility", at.on ? "visible" : "hidden");
  }

  _phasesHtml(row) {
    const t = (k, v) => escapeHtml(this._t(k, v));
    const phases = row.phases || [];
    if (!phases.length) return "";
    const press = this._caps.pressure;
    const last = phases.length - 1;
    // How the shot ended is only what the row proves; the record's own code of
    // the last phase does not say it.
    const shotEnd = { manual: "ex_manual", target: "ex_end" };
    const ex = (p, i) => {
      const key = i === last ? shotEnd[row.end] : exitOf(p) && "ex_" + exitOf(p);
      return key ? this._t(key) : "–";
    };
    const soll = (p, i) => {
      if (!p.type) return this._t("ty_unknown");
      let s = this._t("ty_" + p.type);
      if (p.type !== "pause" && isNum(p.setpoint)) {
        // a ramp starts at the setpoint of the phase before, if it controlled the same
        const prev = p.ramp && i > 0 ? phases[i - 1] : null;
        if (prev && prev.type === p.type && isNum(prev.setpoint)) {
          const d = Math.max(decimals(prev.setpoint), decimals(p.setpoint));
          s += ` ${this._n(prev.setpoint, d)}→${this._n(p.setpoint, d)} ${p.unit || ""}`;
        } else s += ` ${p.ramp && i > 0 ? "→" : ""}${this._nn(p.setpoint)} ${p.unit || ""}`;
      }
      if (isNum(p.cap)) s += `, ${this._t("cap", { v: this._nn(p.cap) })}`;
      return s;
    };
    return `<section class="card" data-key="phases"><h2>${t("phases")}</h2><div class="scroll"><table class="t" style="min-width:${press ? 540 : 440}px"><thead><tr><th scope="col" style="width:110px">${t("ph_phase")}</th><th scope="col">${t("ph_type")}</th><th scope="col" class="r" style="width:70px">${t("ph_dur")}</th><th scope="col" class="r" style="width:70px">${t("ph_amount")}</th>${press ? `<th scope="col" class="r" style="width:86px">${t("ph_press")}</th>` : ""}<th scope="col" class="r" style="width:90px">${t("ph_end")}</th></tr></thead><tbody>${phases.map((p, i) => `<tr><th scope="row">${escapeHtml(p.name || this._t("phase_n", { n: i + 1 }))}</th><td>${escapeHtml(soll(p, i))}</td><td class="r">${isNum(p.duration) ? `${this._n(p.duration)} s` : "–"}</td><td class="r">${isNum(p.water) ? `${this._n(p.water)} g` : "–"}</td>${press ? `<td class="r">${isNum(p.mean_pressure) ? `${this._n(p.mean_pressure)} bar` : "–"}</td>` : ""}<td class="r">${escapeHtml(ex(p, i))}</td></tr>`).join("")}</tbody></table></div></section>`;
  }

  _poursHtml(row) {
    const t = (k) => escapeHtml(this._t(k));
    const pours = row.pours || [];
    if (!pours.length) return "";
    const mmss = (v) => (isNum(v) ? this._ca.fmt.mmss(v) : "–");
    const g = (v) => (isNum(v) ? `${this._nn(v)} g` : "–");
    return `<section class="card" data-key="pours"><h2>${t("pours_title")}</h2><div class="scroll"><table class="t" style="min-width:440px"><thead><tr><th scope="col">${t("pour_n")}</th><th scope="col" class="r">${t("pour_start")}</th><th scope="col" class="r">${t("pour_target")}</th><th scope="col" class="r">${t("pour_end")}</th><th scope="col" class="r">${t("pour_dev")}</th><th scope="col" class="r">${t("pour_rate")}</th></tr></thead><tbody>${pours.map((p, i) => `<tr><th scope="row">${p.n ?? i + 1}</th><td class="r">${mmss(p.actual_start ?? p.start)}</td><td class="r">${g(p.target)}</td><td class="r">${g(p.end_weight)}</td><td class="r">${isNum(p.end_weight) && isNum(p.target) ? `${this._sg(p.end_weight - p.target)} g` : "–"}</td><td class="r">${isNum(p.flow_mean) ? `${this._n(p.flow_mean)} g/s` : "–"}</td></tr>`).join("")}</tbody></table></div></section>`;
  }

  _metricsHtml(row, group) {
    const caps = this._caps, po = !espresso(row);
    const m = (l, v, h = "", few = false) => ({ l: this._t(l), v, h, few });
    const u = (v, unit, d = 1) => (v === null || v === undefined ? "–" : `${this._n(v, d)} ${unit}`);
    const med = medianOf(group, timeOf);
    const vsSame = group.length > 2 && isNum(med.value) && isNum(timeOf(row))
      ? m("m_vs_same", `${this._sg(timeOf(row) - med.value, po ? 0 : 1)} s`, this._t("median_of", { n: group.length }), group.length < MIN_N)
      : m("m_vs_same", "–", this._t("m_too_few"));
    const dev = deviation(row);
    const groups = [];
    const result = [];
    if (caps.target) result.push(m("m_dev", dev === null ? "–" : `${this._sg(dev)} g`));
    if (!po) result.push(m("m_drip", u(metric(row, "drip"), "g")));
    result.push(vsSame);
    if (!po && caps.profile) {
      const fid = row.metrics?.profile_deviation;
      result.push(fid ? m("m_profile_dev", `± ${this._n(fid.value, 2)} ${fid.unit}`, this._t("m_last_phase")) : m("m_profile_dev", "–", this._t(row.secured ? "m_no_setpoint" : "m_not_secured")));
    }
    groups.push(["g_result", result]);
    if (po) {
      const pour = [m("m_peak_flow", u(metric(row, "peak_flow"), "g/s"))];
      const first = row.pours?.[0];
      if (first && isNum(first.end_weight)) pour.push(m("m_first_pour", `${this._n(first.end_weight)} g`, row.dose > 0 ? this._t("m_first_pour_x", { n: this._n(first.end_weight / row.dose) }) : ""));
      if (isNum(row.temperature)) pour.push(m("m_temp", `${this._nn(row.temperature)} °C`));
      if (row.time_window && isNum(row.time_window.min)) pour.push(m("m_window", `${this._ca.fmt.mmss(row.time_window.min)}–${this._ca.fmt.mmss(row.time_window.max)}`));
      groups.push(["g_pour", pour]);
    } else {
      const flow = [];
      if (caps.drop) flow.push(m("m_first_drop", u(firstDropOf(row), "s")));
      flow.push(m("m_peak_flow", u(metric(row, "peak_flow"), "g/s")));
      const cv = metric(row, "flow_cv");
      flow.push(m("m_mean_flow", u(metric(row, "mean_flow"), "g/s"), cv === null ? "" : `± ${Math.round(cv * 100)} %`));
      groups.push(["g_flow", flow]);
      const press = [];
      if (caps.pressure) press.push(m("m_tpeak", u(peakTimeOf(row), "s")), m("m_endp", u(metric(row, "end_pressure"), "bar")));
      if (caps.boiler) press.push(m("m_boiler", u(row.boiler_temperature, "°C")));
      if (caps.resistance) {
        const drop = metric(row, "resistance_drop");
        press.push(m("resistance", u(metric(row, "resistance"), this._t("resistance_unit")), drop === null ? "" : this._t(drop >= 0 ? "m_res_fall" : "m_res_rise", { n: Math.abs(Math.round(drop * 100)) })));
      }
      if (press.length) groups.push(["g_press", press]);
    }
    return `<section class="card mg" data-key="metrics">${groups.map(([title, items]) => `<div data-key="${title}"><h2>${escapeHtml(this._t(title))}</h2>${items.map((x) => `<div class="dl"><span>${escapeHtml(x.l)}</span><b class="${x.few ? "few" : ""}">${escapeHtml(x.v)}</b>${x.h ? `<small>${escapeHtml(x.h)}</small>` : ""}</div>`).join("")}</div>`).join("")}</section>`;
  }

  /* ---- charts of many curves ---- */

  // Measure and zero point, only what the station can show.
  _switches(po) {
    const t = (k) => escapeHtml(this._t(k)), ui = this._ui, caps = this._caps;
    const mets = [["w", "mt_weight", "g"], ["f", "mt_flow", "g/s"], ...(!po && caps.pressure ? [["p", "mt_pressure", "bar"]] : []), ...(!po && caps.resistance ? [["r", "mt_resistance", "bar/(g/s)"]] : [])];
    const met = mets.some((m) => m[0] === ui.met) ? ui.met : "f";
    const seg = (items, on, act) => `<div class="seg" role="group">${items.map(([k, l]) => `<button class="segb${on === k ? " on" : ""}" data-act="${act}" data-v="${k}" aria-pressed="${on === k}">${t(l)}</button>`).join("")}</div>`;
    const drop = !po && caps.drop;
    const align = drop && ui.align === "drop" ? "drop" : "pump";
    const aligns = [["pump", po || !caps.pump ? "al_start" : "al_pump"], ...(drop ? [["drop", "al_drop"]] : [])];
    return { met, unit: mets.find((m) => m[0] === met)[2], align, html: `<div class="row" data-key="switches">${seg(mets.map((m) => [m[0], m[1]]), met, "met")}${aligns.length > 1 ? seg(aligns, align, "align") : ""}</div>` };
  }

  // rows -> aligned series of one measure; brews that cannot be aligned drop out.
  _series(rows, curves, met, align) {
    const series = [];
    let left = 0;
    for (const r of rows) {
      const c = curves.get(r.id);
      if (c === undefined) continue;
      const off = alignOffset(r, align);
      if (off === null) { left++; continue; }
      series.push({ row: r, pts: shifted(metricPoints(c, met, this._ca.chart.displayProfile), off) });
    }
    return { series, left };
  }

  // One measure over time: ``lines`` = [{pts, color, width, dash, opacity, id}].
  _overlaySvg(key, lines, { width, height, po, unit, label }) {
    let tMin = 0, tMax = 1, vMax = 0;
    for (const l of lines) for (const [x, v] of l.pts) { if (x < tMin) tMin = x; if (x > tMax) tMax = x; if (isNum(v) && v > vMax) vMax = v; }
    const chart = this._ca.chart;
    const yAxis = chart.axis(vMax, 1, 5);
    const step = po ? (width < 500 ? 60 : 30) : width < 500 ? 10 : 5;
    // A sample a fraction of a second before 0 (a sensor just before the pump
    // start) opens no empty interval; it is left out. Earlier data stays.
    const x0 = tMin > -LEAD ? 0 : Math.floor(tMin / step) * step, x1 = Math.ceil((tMax * 2) / step) * (step / 2);
    const pad = { l: 34, r: 16, t: 10, b: 24 };
    const x = (v) => pad.l + ((v - x0) / (x1 - x0 || 1)) * (width - pad.l - pad.r);
    const y = (v) => pad.t + (height - pad.t - pad.b) * (1 - v / yAxis.max);
    let grid = "";
    for (const v of yAxis.ticks) grid += `<line class="gl" x1="${pad.l}" x2="${width - pad.r}" y1="${y(v)}" y2="${y(v)}"></line><text x="${pad.l - 6}" y="${y(v) + 4}" text-anchor="end">${this._nn(v)}</text>`;
    for (let v = x0; v <= x1 + 1e-9; v += step) grid += `<text x="${x(v)}" y="${height - 6}" text-anchor="middle">${po ? (v < 0 ? "−" : "") + this._ca.fmt.mmss(Math.abs(v)) : `${String(v).replace("-", "−")} s`}</text>`;
    const paths = lines.map((l) => `<path d="${chart.monotonePath(l.pts.filter((p) => p[0] >= x0 && isNum(p[1])).map((p) => [x(p[0]), y(p[1])]))}" fill="none" stroke="${l.color}" stroke-width="${l.width || 1.5}" stroke-linejoin="round"${l.dash ? ` stroke-dasharray="${l.dash}"` : ""}${l.offset ? ` stroke-dashoffset="${l.offset}"` : ""}${l.opacity ? ` stroke-opacity="${l.opacity}"` : ""} data-line="${escapeHtml(l.id || "")}"></path>`).join("");
    this._plots = this._plots || {};
    this._plots[key] = { lines, x0, x1, width, l: pad.l, r: pad.r, po, unit };
    return `<svg class="ch" data-key="${key}" data-plot="${key}" viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(label)}">${grid}${paths}<line data-cross="${key}" x1="0" x2="0" y1="${pad.t}" y2="${height - pad.b}" stroke="var(--ca-ink)" stroke-width="1" visibility="hidden"></line></svg>`;
  }

  // Readout under the pointer: written straight into the legend, no redraw.
  _hover(svg, ev) {
    const key = svg.dataset.plot, p = this._plots && this._plots[key];
    if (!p) return;
    const rect = svg.getBoundingClientRect();
    const u = ((ev.clientX - rect.left) / rect.width) * p.width;
    const time = p.x0 + ((u - p.l) / (p.width - p.l - p.r)) * (p.x1 - p.x0);
    const on = time >= p.x0 && time <= p.x1;
    const cross = svg.querySelector(`[data-cross="${key}"]`);
    cross.setAttribute("visibility", on ? "visible" : "hidden");
    if (on) { cross.setAttribute("x1", u); cross.setAttribute("x2", u); }
    for (const el of svg.closest(".card").querySelectorAll("[data-read]")) {
      const id = el.dataset.read;
      if (id === "t") { el.textContent = on ? (p.po ? this._ca.fmt.mmss(Math.abs(time)) : `${this._n(time)} s`) : p.unit; continue; }
      const line = p.lines.find((l) => l.id === id);
      const v = on && line ? valueAt(line.pts, time) : null;
      el.textContent = isNum(v) ? `${this._n(v)} ${p.unit}` : "";
    }
  }

  /* ---- same shots ---- */

  _keyValue(key, row) {
    if (key.secured && !row.secured && key.id !== "profile") return this._t("k_unknown");
    switch (key.id) {
      case "bean": return beanName(row) || "–";
      case "grind": return this._grind(row);
      case "dose": return isNum(row.set_dose) ? `${this._nn(row.set_dose)} g` : "–";
      case "target": {
        const s = row.set_target;
        return !s ? "–" : s.type === "ratio" ? this._setRatio(s.value) : `${this._nn(s.value)} g`;
      }
      case "values": return row.values && row.values.length ? row.values.map((v) => `${isNum(v.value) ? this._nn(v.value) : v.value}${v.unit ? ` ${v.unit}` : ""}`).join(", ") : "–";
      default: {
        if (!profileName(row)) return "–";
        const name = this._profile(profileName(row));
        if (!row.secured || !row.profile.rev) return name + this._t("profile_unknown");
        const change = this._revisionChange(row);
        return change ? name + this._t("profile_before", { d: change }) : name;
      }
    }
  }

  // An older version of a profile is named by the date it was replaced.
  _revisionChange(row) {
    let change = null;
    for (const r of this._store.list()) { // newest first
      if (r.profile?.id !== row.profile.id || !r.profile.rev) continue;
      if (r.profile.rev === row.profile.rev) break;
      if (startOf(r) !== null) change = startOf(r);
    }
    return change === null ? null : this._shortDate(change);
  }

  // The brews drawn, grouped by the released value itself (not by its text):
  // [{label, rows}] in the order of the legend. Equal texts of different values
  // are told apart.
  _sameGroups(by, rows) {
    const known = (r) => !by.secured || r.secured;
    const beanIds = new Map(); // name -> ids of the brews that saved theirs
    for (const r of rows) {
      if (by.id !== "bean" || !r.secured || !r.bean?.id) continue;
      if (!beanIds.has(beanName(r))) beanIds.set(beanName(r), new Set());
      beanIds.get(beanName(r)).add(r.bean.id);
    }
    const keyOf = (r) => {
      switch (by.id) {
        case "bean": {
          // an older brew knows the name only: it goes with the one bean of that name
          const ids = beanIds.get(beanName(r));
          const id = (r.secured && r.bean?.id) || (ids && ids.size === 1 ? [...ids][0] : null);
          return id ? `id:${id}` : `name:${beanName(r)}`;
        }
        case "profile": return r.secured && r.profile?.rev ? `${r.profile.id}|${r.profile.rev}` : `name:${profileName(r)}`;
        case "values": return known(r) ? sameValues(r.values || []) : null;
        default: return known(r) ? by.v(r) : null;
      }
    };
    const groups = new Map();
    for (const r of rows) {
      const k = keyOf(r);
      if (!groups.has(k)) groups.set(k, { rows: [], label: this._keyValue(by, r) });
      groups.get(k).rows.push(r);
    }
    const out = [...groups.values()];
    const count = (label) => out.filter((g) => g.label === label).length;
    if (by.id === "values") {
      // the same numbers for other settings: name the settings
      const clash = out.filter((g) => count(g.label) > 1);
      for (const g of clash) g.label = (g.rows[0].values || []).map((v) => `${v.label} ${isNum(v.value) ? this._nn(v.value) : v.value}${v.unit ? ` ${v.unit}` : ""}`).join(", ") || g.label;
    }
    const seen = new Map();
    for (const g of out) {
      const n = (seen.get(g.label) || 0) + 1;
      seen.set(g.label, n);
      if (n > 1) g.label += ` (${n})`;
    }
    const num = (g) => {
      const r = g.rows[0];
      const v = !known(r) ? null : by.id === "grind" ? r.grind : by.id === "dose" ? r.set_dose : r.values?.[0]?.value;
      return isNum(v) ? v : Infinity;
    };
    return out.sort((a, b) => (by.num && num(a) !== num(b) ? num(a) - num(b) : a.label.localeCompare(b.label)));
  }

  _sameRef(route) {
    const rows = this._store.list();
    return (route.id && this._store.get(route.id)) || rows.find((r) => r.secured && !r.excluded) || rows[0] || null;
  }

  _sameHtml(route) {
    const t = (k, v) => escapeHtml(this._t(k, v));
    const ui = this._ui, caps = this._caps, rows = this._store.list();
    if (route.id && !this._store.get(route.id)) return `<div class="card empty"><h2>${t("not_found")}</h2><p><button class="btn pri" data-act="tab" data-v="list">${t("to_list")}</button></p></div>`;
    const ref = this._sameRef(route);
    if (!ref) return "";
    const free = route.free || [];
    const po = !espresso(ref);
    const sw = this._switches(po);
    const view = sameView(rows, ref, free, ui.old);
    const { list, show } = view;

    const recipes = recipePicks(rows);
    const own = recipes.keyOf(ref);
    const found = recipes.picks.find((p) => p.key === own);
    const picks = recipes.picks.map((p) => p.ref);
    const current = found ? found.ref : ref;
    if (!found) picks.unshift(ref);
    const labels = new Map(); // equal names are numbered, the one brewed last is plain
    const collator = collatorOf(this._hass.locale?.language || this._hass.language || "en");
    const options = picks.map((r) => {
      const name = recipeName(r) || `${this._t("no_recipe")}: ${beanName(r) || this._method(r)}`;
      const n = (labels.get(name) || 0) + 1;
      labels.set(name, n);
      return { r, name, n, bare: !recipeName(r) };
    }).sort((a, b) => a.bare - b.bare || collator.compare(a.name, b.name) || (a.name < b.name ? -1 : a.name > b.name ? 1 : a.n - b.n))
      .map(({ r, name, n }) => `<option value="${escapeHtml(r.id)}"${r.id === current.id ? " selected" : ""}>${escapeHtml(n > 1 ? `${name} (${n})` : name)}</option>`).join("");
    const recipeSel = this._tools(`<div class="row rec" data-key="recipe"><label for="ca-rec">${t("recipe")}</label><select id="ca-rec" data-change="recipe" data-value="${escapeHtml(current.id)}">${options}</select></div>`, free.length > 0);
    const oldRef = ref.secured ? "" : `<p class="soft" data-key="oldref">${t("old_ref")}</p>`;

    const keyDefs = SAME_KEYS.filter((k) => k.v(ref) !== null && !(k.id === "values" && !(ref.values || []).length));
    const keys = `<div class="keys" data-key="keys">${keyDefs.map((k) => {
      const isFree = free.includes(k.id);
      const gain = isFree ? null : sameGain(rows, ref, free, ui.old, k.id);
      const value = isFree ? this._t("k_all") : this._keyValue(k, ref);
      return `<button class="key${isFree ? " free" : ""}" data-key="k-${k.id}" data-act="free" data-v="${k.id}" aria-pressed="${isFree}" aria-label="${t(isFree ? "k_lock" : "k_free", { l: this._t(k.l) })}: ${escapeHtml(value)}"><span>${t(k.l)}</span>${icon(isFree ? "unlock" : "lock")}<b>${escapeHtml(value)}</b><small>${gain === null ? "" : escapeHtml(gain === 1 ? this._t("gain_one") : gain > 0 ? this._t("gain", { n: gain }) : this._t("gain_none"))}</small></button>`;
    }).join("")}</div>`;

    // colour by the released value
    const by = free.length ? SAME_KEYS.find((k) => k.id === (free.includes(ui.by) ? ui.by : free[free.length - 1])) : null;
    const dark = this._isDark;
    const groups = by ? this._sameGroups(by, show) : [];
    const groupOf = new Map();
    groups.forEach((g, i) => g.rows.forEach((r) => groupOf.set(r.id, i)));
    const cols = !by ? [] : by.num ? ramp(groups.length, dark) : CATS[dark ? "dark" : "light"];
    const colOf = (r) => cols[groupOf.get(r.id)] || "var(--ca-soft)";
    const labelOf = (r) => groups[groupOf.get(r.id)].label;
    const curves = this._curvesFor(show.map((r) => r.id));
    const { series, left } = this._series(show, curves, sw.met, sw.align);
    const inList = new Set(list.map((r) => r.id));
    const counted = series.filter((s) => inList.has(s.row.id));
    const rated = list.filter((r) => ratingOf(r) !== null).sort((a, b) => ratingOf(b) - ratingOf(a) || orderOf(b) - orderOf(a));
    const best = rated[0] || null;
    const ties = best ? rated.filter((r) => ratingOf(r) === ratingOf(best)).length : 0;
    const bestSeries = best && best.id !== ref.id && ui.best ? series.find((s) => s.row.id === best.id) : null;
    const lines = series.filter((s) => s.row.id !== ref.id).map((s) => ({ pts: s.pts, color: colOf(s.row), opacity: by ? 0.75 : 0.4, width: by ? 1.75 : 1.25 }));
    let med = [];
    if (!by && counted.length > 2) {
      let lo = 0, hi = 0;
      for (const s of counted) for (const p of s.pts) { if (p[0] < lo) lo = p[0]; if (p[0] > hi) hi = p[0]; }
      med = medianCurve(counted.map((s) => s.pts), lo, hi, po ? 2 : 0.5);
    }
    const medColor = counted.length < MIN_N ? "var(--ca-soft)" : "var(--ca-ink)";
    if (med.length) lines.push({ pts: med, color: medColor, width: 2.2, dash: "6 4", id: "med" });
    const bestColor = by ? "var(--ca-ink)" : this._ca.colors.pressure;
    // among coloured lines every dot gets a rim in the card colour, or it is lost on the darkest one
    const rim = by ? { color: "var(--ca-card)", width: 7, dash: "4 2", offset: 1 } : null;
    if (bestSeries) {
      if (rim) lines.push({ pts: bestSeries.pts, ...rim, id: "best-under" });
      lines.push({ pts: bestSeries.pts, color: bestColor, width: 3, dash: "2 4", id: "best" });
    }
    const selSeries = series.find((s) => s.row.id === ref.id);
    const selColor = by ? colOf(ref) : this._ca.colors.flow;
    // coloured by a value, the chosen one gets a dark outline: its colour is one of many
    const outline = by ? "var(--ca-ink)" : "var(--ca-card)";
    if (selSeries) lines.push({ pts: selSeries.pts, color: outline, width: by ? 7 : 6, id: "under" }, { pts: selSeries.pts, color: selColor, width: 3.2, id: "sel" });
    const cw = this._mid ? this._inner : this._inner - 340;
    const pending = show.some((r) => !curves.has(r.id));
    const height = this._phone ? 270 : 470;
    const chart = pending && !series.length ? `<div data-key="wait" style="min-height:${height}px" aria-busy="true"></div>` : this._overlaySvg("same", lines, { width: cw, height, po, unit: sw.unit, label: this._t("tab_same") });

    const legend = [];
    groups.forEach(({ label: v }, i) => {
      const c = cols[i] || "var(--ca-soft)";
      const last = legend[legend.length - 1];
      if (last && last.c === c) last.b = v;
      else legend.push({ c, a: v, b: v });
    });
    const leg = `<div class="leg" data-key="legend">${legend.map((z) => `<span><i style="border-color:${z.c}"></i>${z.c === "var(--ca-soft)" ? t("others") : `${t(by.l)} ${escapeHtml(z.a)}${z.a !== z.b ? ` – ${escapeHtml(z.b)}` : ""}`}</span>`).join("")}<span>${by ? `<svg width="22" height="8" aria-hidden="true" data-swatch="sel"><path d="M0 4H22" stroke="${outline}" stroke-width="7"></path><path d="M0 4H22" stroke="${selColor}" stroke-width="3"></path></svg>` : `<i style="border-color:${selColor};border-top-width:5px"></i>`}${t("selected_shot", { when: this._when(ref.start) })} <b data-read="sel"></b></span>${med.length ? `<span><i style="border-color:${medColor};border-top-style:dashed"></i>${t("median")} <b data-read="med"></b></span>` : ""}${!by && series.some((s) => s.row.id !== ref.id && s !== bestSeries) ? `<span><i style="border-color:var(--ca-soft);opacity:.5"></i>${t("others")}</span>` : ""}${bestSeries ? `<span>${rim ? `<svg width="22" height="8" aria-hidden="true" data-swatch="best"><path d="M0 4H22" stroke="${rim.color}" stroke-width="${rim.width}" stroke-dasharray="${rim.dash}" stroke-dashoffset="${rim.offset}" fill="none"></path><path d="M0 4H22" stroke="${bestColor}" stroke-width="3" stroke-dasharray="2 4" fill="none"></path></svg>` : `<i style="border-color:${bestColor};border-top-style:dotted"></i>`}${t("best_shot", { when: this._when(best.start) })}</span>` : ""}<b data-read="t">${escapeHtml(sw.unit)}</b></div>`;

    const byChips = by && free.length > 1 ? `<div class="row" data-key="by"><span class="soft">${t("color_by")}</span><div class="seg">${free.map((id) => SAME_KEYS.find((k) => k.id === id)).map((k) => `<button class="segb${k === by ? " on" : ""}" data-act="by" data-v="${k.id}" aria-pressed="${k === by}">${t(k.l)}</button>`).join("")}</div></div><p class="soft" data-key="alsofree">${t("also_free", { l: free.filter((id) => id !== by.id).map((id) => this._t(SAME_KEYS.find((k) => k.id === id).l)).join(", ") })}</p>` : "";
    const title = `${list.length === 1 ? this._t("brews_one") : this._t("brews_n", { n: list.length })}${view.all.length > SAME_MAX ? this._t("last_of", { n: view.all.length }) : ""}`;
    const older = sameGroup(rows, ref, free, true).length - sameGroup(rows, ref, free, false).length;
    const members = show.map((r) => {
      const extra = r.id === ref.id && view.extra;
      const tags = [extra ? (ref.excluded ? "tag_excluded" : "tag_older") : !r.secured ? "tag_old_data" : null, startsAtTimer(r, caps) && sw.align === "pump" ? "from_timer" : null].filter(Boolean);
      const value = `${this._dur(r)} · ${this._n(r.yield)} g${by ? ` · ${this._t(by.l)} ${labelOf(r)}` : ""}`;
      return `<button class="mem${r.id === ref.id ? " on" : ""}" data-key="m-${escapeHtml(r.id)}" data-act="ref" data-id="${escapeHtml(r.id)}" aria-pressed="${r.id === ref.id}"><span class="dot" style="background:${r.id === ref.id ? selColor : colOf(r)}"></span><span>${escapeHtml(this._when(r.start))}<small>${escapeHtml(value)}</small>${best && r.id === best.id ? `<small style="color:var(--ca-tintink)">${escapeHtml(ties > 1 ? this._t("best_ties", { n: ties }) : this._t("best"))}</small>` : ""}${tags.map((k) => `<small>${t(k)}</small>`).join("")}</span><span class="rate">${ratingOf(r) ?? "–"}</span></button>`;
    }).join("");
    const side = `<div data-key="side"><h2>${escapeHtml(title)}</h2><div class="mems" data-key="mems">${members}</div>${best && best.id !== ref.id ? `<p data-key="best"><button class="chip${ui.best ? " act" : ""}" data-act="best" aria-pressed="${ui.best}">${t("highlight_best")}</button></p>` : ""}${older > 0 ? `<button class="row lnk" data-key="oldtoo" data-act="older" aria-pressed="${ui.old}"><span class="box">${icon("check")}</span><span class="grow">${t("older_too", { n: older })}</span></button>` : ""}<p data-key="opensel"><button class="btn" data-act="open" data-id="${escapeHtml(ref.id)}">${t("open_selected")}</button></p></div>`;
    const chartCard = `<section class="card side" data-key="chart"><div data-key="plot">${sw.html}${byChips}${leg}${chart}${left ? `<p class="soft" data-key="left">${t("n_left_out", { n: left })}</p>` : ""}${list.length < 3 ? `<p class="soft" data-key="few">${t("few_hint")}</p>` : ""}</div>${side}</section>`;

    let effect = "";
    if (by) {
      const cell = (v, few) => `<td class="r${few ? " few" : ""}">${v}</td>`;
      const rowsBy = groups.map(({ label: v, rows: drawn }, i) => {
        const q = drawn.filter((r) => inList.has(r.id));
        if (!q.length) return "";
        const few = q.length < MIN_N;
        const m = (get) => median(q.map(get));
        const withUnit = (get, unit) => { const value = m(get); return isNum(value) ? `${this._n(value)} ${unit}` : "–"; };
        const time = m(timeOf);
        return `<tr class="${few ? "eq" : ""}"><th scope="row"><span class="dot" style="background:${cols[i] || "var(--ca-soft)"}"></span> ${escapeHtml(v)}</th>${cell(q.length, few)}${cell(time === null ? "–" : this._dur(q[0], time), few)}${caps.drop && !po ? cell(withUnit(firstDropOf, "s"), few) : ""}${caps.pressure && !po ? cell(withUnit((r) => metric(r, "peak_pressure"), "bar"), few) : ""}${po ? cell(withUnit((r) => r.yield, "g"), few) : ""}${cell(this._n(m(ratingOf), 1), few)}</tr>`;
      }).join("");
      const h = (k) => `<th scope="col" class="r">${t(k)}</th>`;
      effect = `<section class="card" data-key="effect"><h2>${t("effect", { l: this._t(by.l) })}</h2><div class="scroll"><table class="t" style="min-width:480px"><thead><tr><th scope="col">${t(by.l)}</th>${h("brews")}${h("time")}${caps.drop && !po ? h("m_first_drop") : ""}${caps.pressure && !po ? h("pmax") : ""}${po ? h("water") : ""}${h("rating")}</tr></thead><tbody>${rowsBy}</tbody></table></div><p class="soft">${t("effect_note")}</p></section>`;
    }
    const spread = (label, get, fmt, bare = (v) => this._n(v)) => {
      const v = list.map(get).filter(isNum);
      if (!v.length) return "";
      const own = get(ref);
      return `<tr><th scope="row">${t(label)}</th><td class="r${v.length < MIN_N ? " few" : ""}">${fmt(median(v))}</td><td class="r nw">${t("range_to", { a: bare(Math.min(...v)), b: fmt(Math.max(...v)) })}</td><td class="r">${isNum(own) ? fmt(own) : "–"}</td></tr>`;
    };
    const unit = (u) => (v) => `${this._n(v)} ${u}`;
    const spreadRows = [
      spread("time", timeOf, po ? (v) => this._ca.fmt.mmss(v) : unit("s"), po ? (v) => this._ca.fmt.mmss(v) : undefined),
      spread(po ? "water" : "yield", (r) => r.yield, unit("g")),
      !po && caps.drop ? spread("m_first_drop", firstDropOf, unit("s")) : "",
      !po && caps.pressure ? spread("pmax", (r) => metric(r, "peak_pressure"), unit("bar")) : "",
      !po && caps.resistance ? spread("resistance", (r) => metric(r, "resistance"), unit(this._t("resistance_unit"))) : "",
    ].join("");
    const spreadCard = `<section class="card" data-key="spread"><h2>${t("spread")}</h2><div class="scroll"><table class="t" style="min-width:540px"><thead><tr><th scope="col">${t("sp_measure")}</th><th scope="col" class="r">${t("sp_median")}</th><th scope="col" class="r">${t("sp_range")}</th><th scope="col" class="r">${t("sp_sel")}</th></tr></thead><tbody>${spreadRows}</tbody></table></div></section>`;
    return recipeSel + keys + oldRef + chartCard + effect + spreadCard;
  }

  /* ---- compare ---- */

  _compareHtml() {
    const t = (k, v) => escapeHtml(this._t(k, v));
    const ui = this._ui, caps = this._caps;
    let picked = ui.cmp.map((c) => ({ c, r: this._store.get(c.id) })).filter((x) => x.r);
    if (picked.length) picked = picked.filter((x) => x.r.method === picked[0].r.method); // never across methods
    const head = `<div class="row" data-key="head"><button class="ico" data-act="back" aria-label="${t("back")}">${icon("back")}</button><h2>${t("cmp_title")}</h2></div>`;
    if (picked.length < 2) return head + `<div class="card empty" data-key="none"><h2>${t("cmp_none_title")}</h2><p class="soft">${t("cmp_none_text")}</p><p><button class="btn pri" data-act="tab" data-v="list">${t("to_list")}</button></p></div>`;
    const po = !espresso(picked[0].r);
    const colors = CATS[this._isDark ? "dark" : "light"];
    const sw = this._switches(po);
    const curves = this._curvesFor(picked.map((x) => x.r.id));
    const { series, left } = this._series(picked.map((x) => x.r), curves, sw.met, sw.align);
    const slotOf = (id) => picked.find((x) => x.r.id === id).c.slot;
    const lines = series.map((s) => ({ pts: s.pts, color: colors[slotOf(s.row.id)], dash: DASHES[slotOf(s.row.id)], width: 2, id: s.row.id }));
    const height = this._phone ? 270 : 360;
    const chart = curves.size < picked.length ? `<div data-key="wait" style="min-height:${height}px" aria-busy="true"></div>` : this._overlaySvg("cmp", lines, { width: this._inner, height, po, unit: sw.unit, label: this._t("cmp_title") });
    // the legend line repeats the dash pattern of the curve
    const swatch = (slot) => `<svg width="28" height="8" aria-hidden="true"><line x1="0" x2="28" y1="4" y2="4" stroke="${colors[slot]}" stroke-width="2.5"${DASHES[slot] ? ` stroke-dasharray="${DASHES[slot]}"` : ""}></line></svg>`;
    const leg = `<div class="leg" data-key="legend">${picked.map(({ c, r }) => `<span>${swatch(c.slot)}${escapeHtml(this._when(r.start))} <b data-read="${escapeHtml(r.id)}"></b></span>`).join("")}<b data-read="t">${escapeHtml(sw.unit)}</b></div>`;
    const rows = picked.map((x) => x.r);
    const dev = (r) => (deviation(r) === null ? "–" : `${this._sg(deviation(r))} g`);
    const u = (get, unit) => (r) => (isNum(get(r)) ? `${this._n(get(r))} ${unit}` : "–");
    const spec = [
      caps.bean && ["bean", (r) => beanName(r) || "–"],
      caps.profile && ["profile", (r) => (profileName(r) ? this._profile(profileName(r)) : "–")],
      caps.grind && ["k_grind", (r) => this._grind(r)],
      ["dose", u((r) => r.dose, "g")],
      caps.target && ["target", u(targetOf, "g")],
      [po ? "water" : "yield", u((r) => r.yield, "g")],
      caps.target && ["dev", dev],
      ["ratio", (r) => (isNum(r.ratio) ? this._ca.fmt.ratio(this._hass, r.ratio, po ? 1 : 2) : "–")],
      ["time", (r) => this._dur(r)],
      !po && caps.drop && ["m_first_drop", u(firstDropOf, "s")],
      !po && ["m_mean_flow", u((r) => metric(r, "mean_flow"), "g/s")],
      !po && caps.pressure && ["pmax", u((r) => metric(r, "peak_pressure"), "bar")],
      !po && caps.resistance && ["resistance", u((r) => metric(r, "resistance"), this._t("resistance_unit"))],
      ["rating", (r) => (ratingOf(r) === null ? "–" : this._t("of9", { n: ratingOf(r) }))],
      ["taste", (r) => tastesOf(r).map((x) => this._t("taste_" + x)).join(", ") || "–"],
    ].filter(Boolean);
    const first = this._phone ? 152 : 200;
    // On the phone dot and remove button take a line of their own, so that the
    // date below has the whole column.
    const th = picked.map(({ c, r }) => {
      const open = `<button class="lnk grow" data-act="open" data-id="${escapeHtml(r.id)}"><span class="el u${this._phone ? " date" : ""}">${escapeHtml(this._phone ? this._shortWhen(r.start) : this._when(r.start))}</span><small>${escapeHtml(recipeName(r) || this._t("no_recipe"))}${startsAtTimer(r, caps) && sw.align === "pump" ? ` · ${t("from_timer")}` : ""}</small></button>`;
      const remove = `<button class="ico" data-act="pick" data-id="${escapeHtml(r.id)}" aria-label="${t("remove_brew", { when: this._when(r.start) })}">${icon("x")}</button>`;
      const dot = `<span class="dot" style="background:${colors[c.slot]}"></span>`;
      return `<th scope="col">${this._phone ? `<div class="row">${dot}<span class="grow"></span>${remove}</div>${open}` : `<div class="row" style="flex-wrap:nowrap">${dot}${open}${remove}</div>`}</th>`;
    }).join("");
    const body = spec.map(([l, f]) => {
      const v = rows.map(f);
      return `<tr class="${new Set(v).size === 1 ? "eq" : ""}"><th scope="row">${t(l)}</th>${v.map((x) => `<td>${escapeHtml(x)}</td>`).join("")}</tr>`;
    }).join("");
    return head + `<section class="card stack" data-key="chart">${sw.html}${leg}${chart}${left ? `<p class="soft" data-key="left">${t("n_left_out", { n: left })}</p>` : ""}</section><section class="card" data-key="table"><div class="scroll"><table class="t" style="min-width:${this._phone ? 152 + rows.length * 160 : 560}px"><thead><tr><th scope="col" style="width:${first}px"></th>${th}</tr></thead><tbody>${body}</tbody></table></div></section>`;
  }

  /* ---- trends ---- */

  _trendsHtml() {
    const t = (k, v) => escapeHtml(this._t(k, v));
    const ui = this._ui, caps = this._caps;
    if (ui.tf === null) {
      // Trends start on one recipe (the latest evaluated espresso), so a median can be shown.
      const last = this._store.list().find((r) => espresso(r) && !r.excluded && recipeName(r));
      ui.tf = last ? { recipe: [recipeName(last)] } : {};
    }
    const bar = this._filterBar("tf");
    const rows = this._filtered(ui.tf).filter((r) => !r.excluded);
    const model = trendModel(rows, { tx: ui.tx, ty: ui.ty, method: ui.tm });
    const { po, points } = model;
    const fx = TREND_X[model.tx], fy = TREND_Y[model.ty];
    const colors = CATS[this._isDark ? "dark" : "light"];
    const colOf = (r) => (model.multi ? colors[model.names.indexOf(recipeName(r) || "")] || "var(--ca-soft)" : this._ca.colors.flow);
    const unit = model.ty === "dur" && po ? "min" : fy.u;
    const yFmt = (v) => (po && model.ty === "dur" ? this._ca.fmt.mmss(v) : this._nn(v));
    const name = (table, k) => this._t(po && k === "yield" ? "water" : table[k].l);
    const title = this._t("t_by", { y: name(TREND_Y, model.ty) + (unit ? this._t("t_in", { u: unit }) : ""), x: name(TREND_X, model.tx) });
    const sub = this._t(po ? "t_sub_p" : "t_sub_e", { n: points.length }) + (model.names.length > 1 ? this._t("t_recipes", { n: model.names.length }) : model.names[0] ? this._t("t_with", { r: model.names[0] }) : "");
    const select = (act, value, keys, table) => `<select data-change="${act}" data-value="${value}" aria-label="${escapeHtml(table[value] ? name(table, value) : "")}">${keys.map((k) => `<option value="${k}"${k === value ? " selected" : ""}>${escapeHtml(name(table, k))}</option>`).join("")}</select>`;
    const methodSel = model.both ? `<div class="seg" role="group">${["espresso", "pourover"].map((v) => `<button class="segb${(v === "pourover") === po ? " on" : ""}" data-act="method" data-v="${v}" aria-pressed="${(v === "pourover") === po}">${t(v)}</button>`).join("")}</div>` : "";
    const W = this._mid ? this._inner : this._inner - 400, H = this._phone ? 280 : 400;
    let chart;
    if (model.few) {
      chart = `<div class="empty" data-key="toofew"><h2>${t("too_few_title")}</h2><p class="soft">${t(points.length === 1 ? "too_few_one" : "too_few", { n: points.length })}</p></div>`;
      this._scatter = null;
    } else {
      chart = this._scatterSvg(model, { W, H, yFmt, colOf, fx, title });
    }
    const dot = (c) => `<i style="border-color:${c};border-top-width:8px;width:8px;border-radius:8px"></i>`;
    const legend = model.few ? "" : `<div class="leg" data-key="legend">${model.multi ? model.names.map((n, i) => `<span>${dot(colors[i] || "var(--ca-soft)")}${escapeHtml(n || this._t("no_recipe"))}</span>`).join("") : `<span>${dot(this._ca.colors.flow)}${t("leg_brew")}</span><span><i style="border-color:var(--ca-ink)"></i>${t(fx.discrete ? "leg_med" : "leg_roll")}</span>`}</div>`;
    const picked = ui.hover && points.find((p) => p.row.id === ui.hover);
    const info = picked ? `${this._when(picked.row.start)} · ${recipeName(picked.row) || this._t("no_recipe")} · ${yFmt(picked.b)}${unit ? ` ${unit}` : ""}${ratingOf(picked.row) === null ? "" : ` · ${this._t("rating")} ${ratingOf(picked.row)}`}` : this._t("tap_point");
    const main = `<div data-key="main"><div class="row" data-key="selects">${methodSel}${select("ty", model.ty, model.ys, TREND_Y)}<span>${t("by")}</span>${select("tx", model.tx, model.xs.filter((k) => k !== model.ty), TREND_X)}</div><h2>${escapeHtml(title)}</h2><p class="soft">${escapeHtml(sub)}</p>${legend}${chart}${model.few ? "" : `<div class="row" data-key="info"><span class="soft" role="status">${escapeHtml(info)}</span>${picked ? `<button class="btn" data-act="open" data-id="${escapeHtml(picked.row.id)}">${t("open")}</button>` : ""}</div>`}${model.multi ? `<p class="soft" data-key="one">${t("one_recipe")}</p>` : ""}</div>`;
    const taste = tasteTable(rows.filter((r) => !espresso(r) === po));
    const second = po ? "water" : "first_short";
    const withSecond = po || caps.drop;
    const table = `<div data-key="taste"><h2>${t("tasting")}</h2><p class="soft">${t("tasting_sub")}</p><table class="t"><thead><tr><th scope="col"></th><th scope="col" class="r">${t("time")}</th>${withSecond ? `<th scope="col" class="r">${t(second)}</th>` : ""}<th scope="col" class="r">${t("rating")}</th></tr></thead><tbody>${taste.map((q) => `<tr><th scope="row">${t("taste_" + q.taste)}<small>${escapeHtml(q.n === 1 ? this._t("brews_one") : this._t("brews_n", { n: q.n }))}</small></th><td class="r${q.few ? " few" : ""}">${q.few ? t("too_few_cell") : po ? this._ca.fmt.mmss(q.dur) : `${this._n(q.dur)} s`}</td>${withSecond ? `<td class="r">${q.few ? "–" : po ? `${this._n(q.yield)} g` : isNum(q.first) ? `${this._n(q.first)} s` : "–"}</td>` : ""}<td class="r">${q.few ? "–" : this._n(q.rate, 1)}</td></tr>`).join("")}</tbody></table></div>`;
    return bar + `<section class="card side w" data-key="trend">${main}${table}</section>`;
  }

  // Thousands of dots as one path per colour (zero-length round strokes).
  _scatterSvg(model, { W, H, yFmt, colOf, fx, title }) {
    const { points } = model;
    let a0 = Infinity, a1 = -Infinity, b0 = Infinity, b1 = -Infinity;
    for (const p of points) { if (p.a < a0) a0 = p.a; if (p.a > a1) a1 = p.a; if (p.b < b0) b0 = p.b; if (p.b > b1) b1 = p.b; }
    const chart = this._ca.chart;
    const step = chart.axis((b1 - b0) || 1, 0.1, 5).step;
    const lo = Math.floor(b0 / step) * step;
    let hi = Math.ceil(b1 / step) * step;
    if (hi === lo) hi = lo + step;
    const disc = !!fx.discrete;
    const xstep = disc ? 1 : chart.axis((a1 - a0) || 1, 0.1, this._phone ? 4 : 8).step;
    const padX = disc ? 0.6 : (a1 - a0) * 0.03 || 1;
    const pad = { l: 44, r: 16, t: 12, b: disc ? 40 : 24 };
    const x = (v) => pad.l + ((v - (a0 - padX)) / (a1 - a0 + 2 * padX)) * (W - pad.l - pad.r);
    const y = (v) => pad.t + (H - pad.t - pad.b) * (1 - (v - lo) / (hi - lo));
    let grid = "";
    for (let i = 0; lo + i * step <= hi + 1e-9; i++) { const v = lo + i * step; grid += `<line class="gl" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"></line><text x="${pad.l - 6}" y="${y(v) + 4}" text-anchor="end">${yFmt(Math.round(v * 100) / 100)}</text>`; }
    const xLabel = model.tx === "ts" ? (v) => this._shortDate(v * 864e5) : (v) => this._nn(Math.round(v * 100) / 100);
    const ticks = disc ? model.medians.map((m) => m.a) : [];
    if (!disc) for (let v = Math.ceil(a0 / xstep) * xstep; v <= a1 + 1e-9; v += xstep) ticks.push(v);
    let lastX = -Infinity;
    for (const v of ticks) {
      if (x(v) - lastX < 34) continue;
      lastX = x(v);
      grid += `<text x="${x(v)}" y="${H - pad.b + 16}" text-anchor="middle">${xLabel(v)}</text>`;
      const m = disc && model.medians.find((q) => q.a === v);
      if (m) grid += `<text x="${x(v)}" y="${H - pad.b + 32}" text-anchor="middle">n=${m.n}</text>`;
    }
    // discrete x: spread the dots sideways so they do not cover each other
    const jitter = (i) => (disc ? (((i * 7) % 11) - 5) * 0.028 : 0);
    const placed = points.map((p, i) => ({ id: p.row.id, x: x(p.a + jitter(i)), y: y(p.b), c: colOf(p.row) }));
    const byColor = new Map();
    for (const p of placed) { if (!byColor.has(p.c)) byColor.set(p.c, []); byColor.get(p.c).push(`M${p.x.toFixed(1)} ${p.y.toFixed(1)}h0`); }
    let marks = "";
    for (const [c, d] of byColor) marks += `<path d="${d.join("")}" fill="none" stroke="${c}" stroke-width="9" stroke-linecap="round" stroke-opacity="0.65" data-dots="${d.length}"></path>`;
    if (disc) for (const m of model.medians) if (m.ok) marks += `<line x1="${x(m.a - 0.3)}" x2="${x(m.a + 0.3)}" y1="${y(m.value)}" y2="${y(m.value)}" stroke="var(--ca-ink)" stroke-width="3" data-median="${m.a}"></line>`;
    if (!disc && model.rolling.length) marks += `<path d="${model.rolling.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)} ${y(p[1]).toFixed(1)}`).join("")}" fill="none" stroke="var(--ca-ink)" stroke-width="2.5" data-rolling=""></path>`;
    const sel = this._ui.hover && placed.find((p) => p.id === this._ui.hover);
    if (sel) marks += `<circle cx="${sel.x}" cy="${sel.y}" r="8" fill="none" stroke="var(--ca-ink)" stroke-width="2"></circle>`;
    this._scatter = { placed: [...placed].sort((a, b) => a.x - b.x || a.y - b.y), W };
    return `<svg class="ch" data-key="scatter" data-scatter="" tabindex="0" viewBox="0 0 ${W} ${H}" role="img" aria-label="${escapeHtml(`${title}. ${this._t("chart_points", { n: points.length })}`)}">${grid}${marks}</svg>`;
  }

  _nearestPoint(svg, ev) {
    const s = this._scatter;
    if (!s) return;
    const rect = svg.getBoundingClientRect();
    const k = s.W / rect.width;
    const x = (ev.clientX - rect.left) * k, y = (ev.clientY - rect.top) * k;
    let best = null, d = 24 * 24;
    for (const p of s.placed) { const q = (p.x - x) ** 2 + (p.y - y) ** 2; if (q < d) { d = q; best = p; } }
    if (best && best.id !== this._ui.hover) { this._ui.hover = best.id; this._render(); }
  }
  _stepPoint(dir) {
    const s = this._scatter;
    if (!s || !s.placed.length) return;
    let i = s.placed.findIndex((p) => p.id === this._ui.hover);
    i = i < 0 ? (dir > 0 ? 0 : s.placed.length - 1) : Math.min(s.placed.length - 1, Math.max(0, i + dir));
    this._ui.hover = s.placed[i].id;
    this._render();
  }

  /* ---- events ---- */

  _wire() {
    const root = this._root;
    const find = (ev, test) => ev.composedPath().find((n) => n instanceof Element && test(n));
    root.addEventListener("click", (ev) => {
      const el = find(ev, (n) => n.dataset && n.dataset.act);
      if (el) { if (!el.disabled) this._act(el.dataset.act, el.dataset); return; }
      const scatter = find(ev, (n) => n.hasAttribute("data-scatter"));
      if (scatter) this._nearestPoint(scatter, ev);
    });
    root.addEventListener("change", (ev) => {
      const el = ev.target;
      if (el.dataset && el.dataset.change) this._input(el.dataset.change, el.value);
    });
    const move = (ev) => {
      const svg = find(ev, (n) => n.dataset && n.dataset.plot);
      if (svg) this._hover(svg, ev);
    };
    // also while composing (IME): the list follows each key
    root.addEventListener("input", (ev) => {
      const el = ev.target;
      if (el.dataset && el.dataset.q !== undefined) this._search(el.value);
    });
    root.addEventListener("scroll", () => this._scheduleFill(), { passive: true });
    root.addEventListener("pointermove", move);
    root.addEventListener("pointerdown", move);
    root.addEventListener("keydown", (ev) => {
      if (ev.isComposing) return;
      if (ev.key === "Escape" && ev.target.dataset?.q !== undefined) {
        ev.preventDefault();
        // an empty field has nothing to clear: an open filter panel closes
        if (this._ui.q) { this._act("clearQ", {}); return; }
      }
      if (ev.key === "Escape" && this._ui.open) {
        const open = this._ui.open;
        this._ui.open = null;
        this._render();
        root.querySelector(`[data-key="chip-${open}"]`)?.focus();
        return;
      }
      const target = ev.composedPath()[0];
      if (target instanceof Element && target.hasAttribute("data-scatter")) {
        if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") { ev.preventDefault(); this._stepPoint(ev.key === "ArrowRight" ? 1 : -1); }
        else if (ev.key === "Enter" && this._ui.hover) this._go({ view: "brew", id: this._ui.hover });
      }
    });
  }

  _search(q) {
    this._ui.q = q;
    this._toStart();
    this._render();
    // a value set from here reaches a focused field only this way
    const input = this._root.querySelector("[data-q]");
    if (input && input.value !== q) input.value = q;
    this._announceHits();
  }

  // Screen readers hear the number of hits once typing pauses.
  _announceHits() {
    clearTimeout(this._hitsTimer);
    this._hitsTimer = setTimeout(() => {
      const live = this._root.querySelector('[data-key="hits"]');
      if (!live) return;
      const n = searchWords(this._ui.q).length ? this._filtered(this._ui.f, this._ui.q).length : null;
      const text = n === null ? "" : this._t(n === 1 ? "hits_1" : "hits_n", { n });
      if (live.textContent !== text) live.textContent = text;
    }, HITS_DELAY);
  }

  _filterSet() { return this._route.view === "trends" ? "tf" : "f"; }

  _act(act, data) {
    const ui = this._ui, route = this._route;
    const id = data.id, v = data.v;
    this._notice = null;
    switch (act) {
      case "menu": this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true })); return;
      case "reload": window.location.reload(); return;
      case "retry": this._failed = false; this._load(false); break;
      case "tab":
        if (v === "same") this._go({ view: "same", id: this._sameRef({})?.id });
        else this._go({ view: v === "trends" ? "trends" : "list" });
        return;
      case "back": this._back(); return;
      case "open": this._go({ view: "brew", id }); return;
      case "step": if (id) this._go({ view: "brew", id, keepScroll: true }, { replace: true }); return;
      case "toSame": ui.by = null; this._go({ view: "same", id }); return;
      case "toCompare": this._go({ view: "compare", ids: ui.cmp.map((c) => c.id) }); return;
      case "pick": this._pick(id); return;
      case "clearCmp": ui.cmp = []; break;
      case "panel": ui.open = v && ui.open !== v ? v : null; break;
      case "opt": {
        const which = this._filterSet(), F = ui[which], def = this._defs.find((d) => d.id === data.f), chosen = F[data.f] || [];
        const next = chosen.includes(v) ? chosen.filter((x) => x !== v) : def.one ? [v] : [...chosen, v];
        ui[which] = { ...F, [data.f]: next, ...(data.f === "range" ? { span: null } : {}) };
        this._toStart();
        break;
      }
      case "resetF": this._clearAll(); return;
      case "clearQ": this._search(""); this._root.querySelector("[data-q]")?.focus(); return;
      case "more": {
        const drawn = ui.limit;
        ui.limit += MORE_STEP;
        this._render();
        // the keyboard goes on with the first row that is new
        this._root.querySelectorAll('[data-key="list"] [data-key^="r-"]')[drawn]?.querySelector('[data-act="open"]').focus();
        return;
      }
      case "sortBy": ui.dir = ui.sort === v ? -ui.dir : TEXT_SORTS[v] ? 1 : -1; ui.sort = v; this._toStart(); break;
      case "free": {
        const free = route.free || [];
        const next = free.includes(v) ? free.filter((x) => x !== v) : [...free, v];
        ui.by = free.includes(v) ? null : v;
        this._go({ view: "same", id: this._sameRef(route)?.id, free: next, keepScroll: true }, { replace: true });
        return;
      }
      case "ref": this._go({ view: "same", id, free: route.free, keepScroll: true }, { replace: true }); return;
      case "by": ui.by = v; break;
      case "best": ui.best = !ui.best; break;
      case "older": ui.old = !ui.old; break;
      case "met": ui.met = v; break;
      case "align": ui.align = v; break;
      case "method": ui.tm = v; ui.hover = null; break;
      case "replay": {
        const view = this._view;
        if (!view) return;
        if (view.replaying) view.stopReplay();
        else view.startReplay();
        return;
      }
      case "askDelete": {
        this._view?.stopReplay();
        const row = this._dialogRow;
        if (row && this._dialog) this._dialog.show({ id: row.id, start: row.start, learned: row.learned });
        return;
      }
      case "toggleExcluded": this._setExcluded(id); return;
      default: return;
    }
    this._render();
  }

  // Filters of the view, or every released value of "same shots". Sorting,
  // picked comparison and chosen recipe stay.
  _clearAll() {
    const route = this._route, ui = this._ui;
    // the button goes away with what it clears: a focused one hands the focus on
    const focused = this.shadowRoot.activeElement?.dataset.act === "resetF";
    let next = ['[data-key="filters"] button'];
    if (route.view === "same") {
      next = [`[data-key="k-${(route.free || [])[0]}"]`, '[data-key="recipe"] select'];
      ui.by = null;
      this._go({ view: "same", id: this._sameRef(route)?.id, free: [], keepScroll: true }, { replace: true });
    } else {
      const set = this._filterSet();
      ui[set] = {};
      this._toStart();
      if (set === "f") this._search("");
      else this._render();
    }
    if (focused) next.map((sel) => this._root.querySelector(sel)).find(Boolean)?.focus();
  }

  async _setExcluded(id) {
    const row = this._store.get(id);
    if (!row) return;
    this._error = null;
    try {
      const res = await this._ca.updateBrew(this._hass, id, { excluded: !row.excluded }, { entry_id: this._entry });
      if (res && res.row) { this._changed({ kind: "updated", brew_id: id, row: res.row }); return; }
    } catch (err) {
      this._error = (err && err.message) || this._t("update_failed");
    }
    this._render();
  }

  _input(what, value) {
    const ui = this._ui;
    if (what === "station") {
      // a brew of one station does not exist in the other: start at list or trends
      const view = this._route.view === "trends" ? "trends" : "list";
      this._go({ view, entry: value }, { replace: true });
      return;
    }
    if (what === "span0" || what === "span1") {
      const which = this._filterSet(), F = ui[which];
      const span = [...(F.span || ["", ""])];
      span[what === "span0" ? 0 : 1] = value;
      ui[which] = { ...F, range: [], span: span[0] || span[1] ? span : null };
      this._toStart();
    } else if (what === "sort") {
      const [k, d] = value.split(":");
      ui.sort = k; ui.dir = Number(d); this._toStart();
    } else if (what === "recipe") { ui.by = null; this._go({ view: "same", id: value }, { replace: true }); return; }
    else if (what === "ty") { ui.ty = value; ui.hover = null; }
    else if (what === "tx") { ui.tx = value; ui.hover = null; }
    this._render();
  }
}

CoffeeAssistantPanel.logic = LOGIC;

if (typeof customElements !== "undefined" && !customElements.get(PANEL_TAG)) customElements.define(PANEL_TAG, CoffeeAssistantPanel);
