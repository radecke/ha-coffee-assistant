/*
 * Coffee Assistant brew card: flow-rate profile of the brews recorded by the
 * coffee_assistant integration. Plain custom element, no dependencies.
 * All colours come from Home Assistant theme variables.
 *
 * Live mode: subscribes to coffee_assistant/subscribe_live. While a brew runs
 * the card switches to it (even from an older brew), draws flow and weight
 * as they arrive and shows time, flow and weight. Rendering is batched to
 * requestAnimationFrame; axes only grow and ease to their new range.
 *
 * Replay: a stored brew can be played back in real time through the same
 * live view (points released by their recorded time, 0.25 s batches).
 *
 * Ready: while the integration's "Prepare brew" switch is on (live_ready)
 * and no brew runs, the live view shows empty axes and zero values; the
 * brew then continues in it seamlessly.
 *
 * Flow curve (flow_smoothing > 0): recomputed from the weight instead of the
 * scale's flow value, which is a trailing ~3 s regression (lags 1-1.5 s).
 * The weight may only rise (vibration makes it fall back after upward
 * jumps; drops are ignored), then flow = least-squares slope over the last
 * flow_smoothing seconds. Both use only earlier points, so the live curve is
 * never revised. Plotted weight, hover and live stats use these values.
 *
 * Smoothed flow (stored brews only): a second, calm flow line. The whole
 * brew is known, so it is centred: single outlier frames (more than
 * TREND_SPIKE_G from the median of their neighbours) are replaced, the
 * weight is fitted non-decreasing (isotonic regression), then flow = slope
 * of a Gaussian-weighted local linear fit (sigma TREND_SIGMA s). Only points
 * from the first drop (FLOW_START_DELTA above the start weight) to the brew
 * end (the stored duration: auto-stop cut, else timer stop) count, and the
 * line spans exactly that range, so the kernel neither invents flow before
 * the drops nor gets pulled down by the drips after the cut.
 *
 * Delete (stored brews only): a bin button next to the navigation asks in
 * the card itself (no window.confirm, which the iOS app's web view may not
 * show) and then calls the delete_brew service; the card moves on to the
 * next older brew (else the newer one, else the empty state). Never in the
 * live, ready or replay view.
 *
 * Detail line (stored brews): bean and the shot metrics the integration
 * computes per brew (time to first drop, peak flow, mean flow and its
 * variation in the main phase); parts that are missing are left out.
 *
 * Rating (stored brews of a backend with ratings): a small button on the
 * date line opens a popover in the top layer; the card never changes its
 * size for it. A starting brew, browsing and a deletion close it; unsaved
 * input is kept per brew. The list is loaded in pages (the newest, older
 * ones while browsing).
 *
 * The analysis panel imports this same file and uses the card's own pieces:
 * ``shared`` on the card class and the brew view, rating and delete dialog
 * elements below.
 *
 * Target: under the yield (stored brew) or the weight (live, ready) the
 * auto-stop target of that brew in small text; nothing while the auto-stop
 * is off or for brews stored without one. The line is always reserved, so
 * the stats do not change height between the views.
 *
 * Expansion (expand_when_active): while the card is active (ready view, or
 * a real live brew incl. its tail; not a replay) it lifts itself out of its
 * grid slot into a position: fixed layer over the dashboard view (below the
 * app header, inset like the sections view) on an opaque theme backdrop,
 * with the chart filling the height. Its slot keeps the old size, so the
 * grid does not reflow. The surface opens with a clip-path reveal from the
 * old rect, then the content enters; collapsing reverses it and the saved
 * brew fades in. Web Animations, cancellable mid-way; instant with reduced
 * motion and when the card appears while active (after the live
 * subscription's snapshot); never in edit mode or the editor.
 *
 * Pump throttle (0.6.0): for a brew with a known pump relay start the time
 * stat shows the shot time (relay on -> end) and the first drop in the
 * detail line is in shot time too. A brew the throttle followed gets a band
 * under the chart with the pump power as a step line (0-100 %, dashed when
 * only observed: what it would have set), a marker at the target shot time
 * (in profile time: target - relay offset) and "grind finer" under the
 * time when the shot was predicted too fast. Live and stored alike.
 *
 * Pump profiles (0.7.0): the same band shows a profile shot's commanded
 * power (dashed when only observed); the legend names the profile. The
 * target time marker only for the Zielzeit profile (its records alone
 * carry a target time). A profile skipped because the brew was not
 * prepared ("Prepare brew" off at the relay start) is named under the time
 * ("<profile> skipped (not prepared): full power").
 *
 * 0.7.0b3: the pump line, its hover marker and the legend key in the pump
 * colour token (--coffee-assistant-pump-color, default yellow); the key dashed like
 * the line when only observed (record "controlled": the pump was not
 * controlled; older records: observe or not applied); the hover readout
 * adds the pump power at that time (from the drawn step line), only when
 * the pump was controlled. No band, key or hover value without a pump
 * power entity (record "pump"; older records: only applied ones). The target time marker keeps the accent colour. The same file
 * registers the tile feature "custom:coffee-assistant-profile-preview" (below).
 *
 * 0.7.0b4: the profile preview has no axis labels: chips over the graph
 * name what ends each phase (exits, duration; "target weight" at the end),
 * the phase names under it, fine ticks at the borders, a flow phase's
 * target flow in its hatched area. Standard shows its power setting as
 * − value + (fixed 100 %, greyed out, without a pump entity); every view
 * ends with a Brew Ratio row.
 *
 * 0.7.0b5: built-in profiles by id, their names (and the preview's phase
 * names, sent by the integration) in Home Assistant's language; older
 * records' German labels shown as the built-in's name. The preview's
 * target time and pump power inputs are labelled rows like the ratio
 * row, with more room around the blocks.
 *
 * 0.7.0b6: live points from a backlog (frames held back, then delivered at
 * once) are replaced at their scale time (``replace_from``); the pump
 * profile of a brew shows in its info line.
 *
 * 0.7.0b7: swipe between brews - a quick horizontal flick anywhere on the
 * card does what "older" (finger to the right) / "newer" do, with the same
 * locks; a slow drag on the chart stays the hover readout.
 *
 * 0.7.0b8: the end-of-list spring only when the navigation was open as the
 * finger went down (no spring when a brew started or ended meanwhile).
 *
 * 0.8.0b1: tile feature coffee-assistant-bean-select - the bean select of the same
 * scale as a dropdown in the recipe tile (Home Assistant's own
 * select-options feature, pointed at the bean entity, with a coffee bean icon).
 */

const CARD_VERSION = "1.7.0";
const DOMAIN = "coffee_assistant";

// The floor of a name that gives way to an ellipsis (6ch in the stylesheet):
// a name of fewer than 6 characters does not give way at all (no estimate
// in "ch": wide letters and CJK would be cut) and is not padded out either.
function nameFloor(text) {
  const n = [...String(text)].length;
  return n < 6 ? ` style="min-width: 0; flex-shrink: 0"` : "";
}

const STRINGS = {
  en: {
    rate: "Rate",
    rate_label: "Rate this brew",
    rate_label_value: "Rating {v}, change",
    rating: "Rating",
    rating_close: "Close rating",
    rating_unrated: "not yet rated",
    rating_no_score: "no score",
    rating_word_1: "extremely low",
    rating_word_2: "very low",
    rating_word_3: "rather low",
    rating_word_4: "slightly low",
    rating_word_5: "neutral",
    rating_word_6: "slightly high",
    rating_word_7: "rather high",
    rating_word_8: "very high",
    rating_word_9: "extremely high",
    rating_scale: "Overall, 1 to 9",
    taste_group: "Main taste",
    taste_heading: "Main taste, at most two",
    taste_sweet: "sweet",
    taste_sour: "sour",
    taste_bitter: "bitter",
    taste_salty: "salty",
    taste_umami: "umami",
    sub_show: "Scores and note",
    sub_hide: "Hide scores and note",
    sub_title: "How much do you like …",
    sub_scale: "1 not at all, 9 very much",
    sub_low: "not at all",
    sub_high: "very much",
    sub_aria: "How much you like it: {l}, 1 not at all to 9 very much",
    sub_flavor: "Flavour",
    sub_aftertaste: "Aftertaste",
    sub_acidity: "Acidity",
    sub_sweetness: "Sweetness",
    sub_mouthfeel: "Mouthfeel",
    note: "Note",
    rating_error: "Not saved: {e}",
    rating_retry: "Try again",
    rating_offline: "no connection",
    open_analysis: "Open analysis",
    title: "Espresso",
    title_pourover: "Pour-over",
    dose: "Dose",
    yield: "Yield",
    ratio: "Ratio",
    time: "Time",
    flow: "Flow",
    trend: "Smoothed flow",
    weight: "Weight",
    corrected: "corrected",
    older: "Older brew",
    newer: "Newer brew",
    delete: "Delete this brew",
    delete_confirm: "Delete the brew of {when}?",
    delete_confirm_learned: "It is also removed from the auto-stop learning.",
    delete_cancel: "Cancel",
    delete_ok: "Delete",
    delete_error: "Could not delete the brew",
    empty: "No brews yet. Start a brew (Brew switch or the scale's timer) to record one.",
    loading: "Loading…",
    error: "Could not load brews",
    device: "Station",
    card_title: "Title",
    picker_name: "Coffee Assistant brew profile",
    picker_desc: "Flow-rate curve, dose, yield and ratio of the last brews.",
    live: "Live",
    brewing: "Brewing",
    tail: "Catching the last drops",
    parked: "Connection lost, waiting for the scale",
    brew_start: "Start brew",
    brew_stop: "Stop brew",
    brew_start_short: "Start",
    brew_stop_short: "Stop",
    basic_mode_hint: "Basic mode (scale from entities): the auto-stop is less precise, because the weight arrives only at the sensor's update rate and the station cannot stop the scale's timer.",
    pv_pour: "Pour",
    pv_pour_of: "Pour {n} of {m}",
    pv_target: "Target",
    pv_poured: "Poured",
    pv_to_go: "{n} g to go",
    pv_reached: "Target reached",
    pv_final: "Final weight",
    pv_on_plan: "on plan",
    pv_behind: "{n} g behind plan",
    pv_ahead: "{n} g ahead of plan",
    pv_to_target: "{d} g to target",
    pv_next_target: "Next target",
    pv_next_pour_note: "Pour {n} · from {t}",
    pv_next_pour: "Next pour",
    pv_from: "from {t}",
    pv_countdown: "Countdown",
    pv_drain: "Let it drain",
    pv_until_window: "until target time",
    pv_window_running: "Target time running",
    pv_hint_start: "Start the scale's timer or turn on the Brew switch",
    pv_dose_missing_when: "No dose yet",
    pv_dose_missing: "No dose to guide the pour by. Weigh the coffee on the scale, or set the dose with the Dose number or in the recipe's dose row, then the guidance starts.",
    pv_over_window: "over the target time",
    pv_last: "Last pour",
    pv_now: "Now",
    pv_since: "since {t}",
    pv_flow: "Pace",
    pv_band: "Target pace",
    pv_none: "none",
    pv_finish: "Done",
    pv_dose: "Dose",
    pv_dose_recipe_short: "recipe dose",
    pv_dose_ref_short: "reference dose",
    pv_dose_setting_short: "Dose number",
    pv_pours_n: "{n} pours",
    pv_pours_one: "{n} pour",
    pv_no_signal: "No scale signal",
    pv_window: "Target time",
    pv_ratio: "Ratio",
    pv_water: "Water",
    pv_water_note: "Target {t} g · {d} g",
    pv_end: "End",
    pv_start: "Start",
    pv_discard_too_short: "Last brew not saved: too short.",
    pv_discard_low_yield: "Last brew not saved: too little water.",
    pv_end_lost: "Ended: scale connection lost.",
    pv_end_timeout: "Ended: no end after an hour.",
    pv_finish_ended: "This brew has already ended.",
    pv_finish_failed: "Could not finish the brew.",
    discarded: "Not saved",
    discard_too_short: "Not saved: too short for a brew",
    discard_low_yield: "Not saved: too little in the cup",
    discard_no_samples: "Not saved: no data from the scale",
    flow_rate: "Flow",
    replay: "Replay",
    replay_start: "Replay this brew",
    replay_stop: "Stop replay",
    chart_height: "Chart height",
    chart_height_helper: "Pixels (e.g. 320) or \"fill\" to fill the screen below the card's top. Empty: default.",
    expand_when_active: "Full screen while active",
    expand_when_active_helper: "While \"Prepare brew\" is on or a brew runs, the card expands over the dashboard view and collapses afterwards.",
    ready: "Ready – brew starts soon",
    flow_smoothing: "Flow smoothing",
    flow_smoothing_helper: "Seconds (0–10): flow curve computed from the weight over this window. 0: the scale's raw values. Empty: 3.",
    first_drop: "first drop",
    peak_flow: "peak flow",
    pressure: "Pressure",
    pressure_unit: "Pressure (bar)",
    peak_pressure: "peak pressure",
    pressure_main: "max · Ø {mean} bar main phase",
    pressure_max: "max",
    pressure_so_far: "max {max} bar so far",
    pressure_lost: "pressure sensor lost at {t} s",
    target: "target",
    detail_hint: "Bean · pump profile · time to first drop · peak flow · mean flow ± variation in the main phase",
    pump_profile: "Pump profile",
    pump: "Pump",
    preview_name: "Coffee Assistant pump profile",
    bean_select_name: "Coffee Assistant bean",
    profile_select_name: "Coffee Assistant profile",
    preview_target_weight: "Target weight",
    preview_label_stop: "Target",
    preview_from_profile: "(from profile)",
    param_field_power: "Pump power",
    param_field_flow: "Flow",
    param_field_duration: "Time",
    param_field_volumetric: "Exit weight",
    param_field_target_flow: "Exit flow",
    param_field_pressure: "Pressure",
    param_field_target_pressure: "Exit pressure",
    param_field_ratio: "Exit ratio",
    param_dec: "Decrease {name}",
    param_inc: "Increase {name}",
    pour_n: "Pour {n}",
    recipe_profile_pour: "Pour-over profile",
    recipe_hint_pour: "Final water {water} g · Target time {window}",
    recipe_hint_pour_nodose: "Target time {window}",
    recipe_hint_espresso: "Yield {yield} g",
    pour_ratio: "Ratio",
    pour_temperature: "Temperature",
    preview_manual: "Manual",
    preview_or: "or",
    target_from_profile: "profile",
    no_target: "no target",
    profile_end: "profile end",
    preview_label_time: "Target time",
    preview_label_power: "Pump power",
    preview_label_ratio: "Brew Ratio",
    preview_off: "off",
    preview_dec_time: "Decrease target shot time",
    preview_inc_time: "Increase target shot time",
    preview_dec_power: "Decrease pump power",
    preview_inc_power: "Increase pump power",
    preview_dec_ratio: "Decrease Brew Ratio",
    preview_inc_ratio: "Increase Brew Ratio",
    grind_finer: "grind finer",
    profile_skipped: "skipped (not prepared): full power",
    profile_skipped_no_tare: "skipped (no tare): full power",
    unreachable_floor: "pump minimum reached",
    unreachable_rate_limit: "corrections limited",
    unreachable_late_trigger: "triggered too late",
    unreachable_trigger_cap: "pump not learned – enable learning",
    recipe: "Recipe",
    recipe_select_name: "Coffee Assistant recipe",
    grind_select_name: "Coffee Assistant grind setting",
    recipe_modified: "modified",
    recipe_modified_hint: "The settings differ from this recipe",
    param_refused: "That value could not be set",
    recipe_actions: "Recipe actions",
    recipe_save: "Save",
    recipe_save_new: "Save as new recipe…",
    recipe_discard: "Discard changes",
    recipe_rename: "Rename…",
    recipe_delete: "Delete…",
    recipe_save_new_title: "Save as new recipe",
    recipe_copy_suffix: "copy",
    recipe_rename_title: "Rename recipe",
    recipe_delete_title: "Delete recipe",
    recipe_delete_text: "Delete the recipe “{name}”? The bean, the pump profile and the current settings stay as they are.",
    recipe_name: "Name",
    recipe_values_hint: "The card's current settings are taken over. The pump profile decides which values are added.",
    recipe_target_time_hint: "The target time is also set as the Target shot time setting and stays there, also without a recipe.",
    recipe_name_required: "Enter a name",
    recipe_cancel: "Cancel",
    recipe_ok_save: "Save",
    recipe_ok_rename: "Rename",
    recipe_ok_delete: "Delete",
    recipe_error: "Could not save the recipe",
    recipe_bean: "Bean",
    recipe_grind: "Grind setting",
    grind_dec: "Lower grind setting",
    grind_inc: "Higher grind setting",
    grind_out_of_range: "Outside the range {min}–{max}",
    grind_unset: "Not set",
    recipe_dose: "Dose",
    recipe_steam: "Heat for steam after brew",
    dose_dec: "Lower dose",
    dose_inc: "Higher dose",
    dose_clear: "Clear dose",
    grind_clear: "Clear grind setting",
    recipe_profile: "Pump profile",
    recipe_ratio: "Brew Ratio",
    recipe_none: "—",
    param_target_shot_time: "Target time",
    param_standard_pump_power: "Pump power",
    param_allonge_flow: "Flow target",
    recipe_chip_hint: "Recipe of this brew",
    profile_chip_hint: "Brew profile of this brew",
    recipe_chip_modified: "changed from the recipe",
    choice_bean: "Bean",
    choice_no_bean: "No bean",
    choice_profile: "Brew profile",
    choice_add: "Add",
    choice_error: "That did not work",
    choice_recipes: "{n} recipes",
    choice_recipes_one: "1 recipe",
    choice_recipes_none: "No recipe",
    profile_picker_title: "Choose a brew profile",
    profile_search: "Search profile or phase",
    profile_filter_label: "Control",
    profile_origin_label: "Origin",
    profile_group_flow: "Flow",
    profile_group_pressure: "Pressure",
    profile_group_power: "Pump power",
    profile_filter_power: "Power",
    profile_own: "Own",
    profile_builtins: "Built-in",
    profile_builtin: "Built-in",
    profile_needs_pressure: "Needs a pressure sensor",
    profile_empty: "No profile matches. Change the search or the filters.",
    profile_load_error: "Could not load the profiles",
    profile_loading: "Loading profiles",
    bean_picker_title: "Choose a bean",
    bean_search: "Search bean",
    bean_group_new: "New",
    bean_group_old: "Not used for a while",
    bean_empty: "No bean matches.",
    bean_none_yet: "No beans yet.",
    bean_load_error: "Could not load the beans",
    bean_loading: "Loading beans",
    bean_add_query: "Add “{name}”",
    bean_new_label: "Name of the new bean",
    bean_new_name: "New name",
    bean_actions: "Actions for {name}",
    bean_taken: "This bean exists already.",
    bean_reserved: "This name is reserved.",
    bean_gone: "This bean no longer exists.",
    bean_delete_changed: "The recipes of this bean changed. Check the list and confirm again.",
    bean_rename_one: "The recipe is then named “{example}”.",
    bean_rename_many: "{n} recipes are renamed too, for example “{example}”.",
    bean_rename_skipped: "Kept their name, the new one is taken or too long: {names}",
    bean_delete_question: "Delete the bean “{name}”?",
    bean_delete_recipes: "These recipes are deleted too:",
    bean_brews_stay: "Stored brews are kept.",
    bean_delete_ok: "Delete bean",
    bean_delete_ok_one: "Delete bean and 1 recipe",
    bean_delete_ok_many: "Delete bean and {n} recipes",
    picker_recipe: "Recipe",
    picker_no_recipe: "No recipe",
    picker_title: "Choose a recipe",
    picker_close: "Close",
    picker_search_label: "Search recipes",
    picker_search_placeholder: "Search recipe or bean",
    picker_method: "Method",
    picker_method_all: "All",
    picker_method_espresso: "Espresso",
    picker_method_pourover: "Pour-over",
    picker_beans_all: "All beans",
    picker_no_bean: "No bean",
    picker_recent: "Recently used",
    picker_empty: "No recipe matches. Change the search or the filters.",
    picker_error: "Could not load the recipes",
    picker_loading: "Loading recipes",
    picker_today: "today {time}",
    picker_yesterday: "yesterday",
    picker_days_ago: "{n} days ago",
    picker_never: "never",
    picker_brewed: "brewed {n}×",
  },
  de: {
    rate: "Bewerten",
    rate_label: "Bezug bewerten",
    rate_label_value: "Bewertung {v}, ändern",
    rating: "Bewertung",
    rating_close: "Bewertung schließen",
    rating_unrated: "noch offen",
    rating_no_score: "ohne Note",
    rating_word_1: "extrem niedrig",
    rating_word_2: "sehr niedrig",
    rating_word_3: "eher niedrig",
    rating_word_4: "etwas niedrig",
    rating_word_5: "neutral",
    rating_word_6: "etwas hoch",
    rating_word_7: "eher hoch",
    rating_word_8: "sehr hoch",
    rating_word_9: "extrem hoch",
    rating_scale: "Gesamteindruck von 1 bis 9",
    taste_group: "Hauptgeschmack",
    taste_heading: "Hauptgeschmack, höchstens zwei",
    taste_sweet: "süß",
    taste_sour: "sauer",
    taste_bitter: "bitter",
    taste_salty: "salzig",
    taste_umami: "umami",
    sub_show: "Einzelnoten und Notiz",
    sub_hide: "Einzelnoten ausblenden",
    sub_title: "Wie gut gefällt dir …",
    sub_scale: "1 gar nicht, 9 sehr",
    sub_low: "gar nicht",
    sub_high: "sehr",
    sub_aria: "Wie gut gefällt dir: {l}, 1 gar nicht bis 9 sehr",
    sub_flavor: "Geschmack",
    sub_aftertaste: "Nachgeschmack",
    sub_acidity: "Säure",
    sub_sweetness: "Süße",
    sub_mouthfeel: "Mundgefühl",
    note: "Notiz",
    rating_error: "Nicht gespeichert: {e}",
    rating_retry: "Erneut versuchen",
    rating_offline: "keine Verbindung",
    open_analysis: "Auswertung öffnen",
    title: "Espresso",
    title_pourover: "Pourover",
    dose: "Dosis",
    yield: "Ausbeute",
    ratio: "Verhältnis",
    time: "Zeit",
    flow: "Fluss",
    trend: "Fluss geglättet",
    weight: "Gewicht",
    corrected: "korrigiert",
    older: "Älterer Bezug",
    newer: "Neuerer Bezug",
    delete: "Diesen Bezug löschen",
    delete_confirm: "Bezug vom {when} löschen?",
    delete_confirm_learned: "Er wird auch aus dem Lernstopp entfernt.",
    delete_cancel: "Abbrechen",
    delete_ok: "Löschen",
    delete_error: "Bezug konnte nicht gelöscht werden",
    empty: "Noch keine Bezüge. Starte einen Bezug (Bezug-Schalter oder Timer der Waage), um einen aufzuzeichnen.",
    loading: "Lädt …",
    error: "Bezüge konnten nicht geladen werden",
    device: "Station",
    card_title: "Titel",
    picker_name: "Coffee Assistant Bezugsprofil",
    picker_desc: "Flusskurve, Dosis, Ausbeute und Verhältnis der letzten Bezüge.",
    live: "Live",
    brewing: "Bezug läuft",
    tail: "Letzte Tropfen",
    parked: "Verbindung unterbrochen, warte auf die Waage",
    brew_start: "Bezug starten",
    brew_stop: "Bezug stoppen",
    brew_start_short: "Start",
    brew_stop_short: "Stopp",
    basic_mode_hint: "Basis-Modus (Waage aus Entitäten): Der Auto-Stopp ist weniger genau, weil das Gewicht nur im Takt des Sensors ankommt und die Station den Timer der Waage nicht anhalten kann.",
    pv_pour: "Aufguss",
    pv_pour_of: "Aufguss {n} von {m}",
    pv_target: "Ziel",
    pv_poured: "Gegossen",
    pv_to_go: "noch {n} g",
    pv_reached: "Ziel erreicht",
    pv_final: "Endstand",
    pv_on_plan: "im Plan",
    pv_behind: "{n} g hinter Plan",
    pv_ahead: "{n} g voraus",
    pv_to_target: "{d} g zum Ziel",
    pv_next_target: "Nächstes Ziel",
    pv_next_pour_note: "Aufguss {n} · ab {t}",
    pv_next_pour: "Nächster Aufguss",
    pv_from: "ab {t}",
    pv_countdown: "Countdown",
    pv_drain: "Durchlaufen lassen",
    pv_until_window: "bis Zielzeit",
    pv_window_running: "Zielzeit läuft",
    pv_hint_start: "Waagen-Timer starten oder Bezug einschalten",
    pv_dose_missing_when: "Noch keine Dosis",
    pv_dose_missing: "Keine Dosis, nach der der Aufguss geführt werden kann. Den Kaffee auf der Waage wiegen oder die Dosis mit der Dosis-Zahl bzw. in der Dosis-Zeile des Rezepts setzen, dann beginnt die Führung.",
    pv_over_window: "über der Zielzeit",
    pv_last: "Letzter Aufguss",
    pv_now: "Jetzt",
    pv_since: "seit {t}",
    pv_flow: "Tempo",
    pv_band: "Soll-Tempo",
    pv_none: "ohne",
    pv_finish: "Fertig",
    pv_dose: "Dosis",
    pv_dose_recipe_short: "Rezeptdosis",
    pv_dose_ref_short: "Referenzdosis",
    pv_dose_setting_short: "Dosis-Zahl",
    pv_pours_n: "{n} Aufgüsse",
    pv_pours_one: "{n} Aufguss",
    pv_no_signal: "Kein Signal von der Waage",
    pv_window: "Zielzeit",
    pv_ratio: "Ratio",
    pv_water: "Wasser",
    pv_water_note: "Ziel {t} g · {d} g",
    pv_end: "Ende",
    pv_start: "Start",
    pv_discard_too_short: "Letzter Bezug nicht gespeichert: zu kurz.",
    pv_discard_low_yield: "Letzter Bezug nicht gespeichert: zu wenig Wasser.",
    pv_end_lost: "Beendet: Verbindung zur Waage verloren.",
    pv_end_timeout: "Beendet: nach einer Stunde kein Ende.",
    pv_finish_ended: "Dieser Bezug ist schon beendet.",
    pv_finish_failed: "Der Bezug konnte nicht beendet werden.",
    discarded: "Nicht gespeichert",
    discard_too_short: "Nicht gespeichert: zu kurz für einen Bezug",
    discard_low_yield: "Nicht gespeichert: zu wenig in der Tasse",
    discard_no_samples: "Nicht gespeichert: keine Daten von der Waage",
    flow_rate: "Fluss",
    replay: "Wiedergabe",
    replay_start: "Bezug abspielen",
    replay_stop: "Wiedergabe beenden",
    chart_height: "Diagrammhöhe",
    chart_height_helper: "Pixel (z. B. 320) oder \"fill\", um den Bildschirm unterhalb des Kartenanfangs zu füllen. Leer: Standard.",
    expand_when_active: "Vollbild während aktiv",
    expand_when_active_helper: "Solange \"Bezug vorbereiten\" an ist oder ein Bezug läuft, legt sich die Karte über die Dashboard-Ansicht und kehrt danach zurück.",
    ready: "Bereit – Bezug startet gleich",
    flow_smoothing: "Flussglättung",
    flow_smoothing_helper: "Sekunden (0–10): Flusskurve aus dem Gewicht über dieses Fenster berechnet. 0: Rohwerte der Waage. Leer: 3.",
    first_drop: "erster Tropfen",
    peak_flow: "Spitzenfluss",
    pressure: "Druck",
    pressure_unit: "Druck (bar)",
    peak_pressure: "Spitzendruck",
    pressure_main: "max · Ø {mean} bar Hauptphase",
    pressure_max: "max",
    pressure_so_far: "max {max} bar bisher",
    pressure_lost: "Drucksensor ausgefallen bei {t} s",
    target: "Ziel",
    detail_hint: "Bohne · Brühprofil · Zeit bis zum ersten Tropfen · Spitzenfluss · mittlerer Fluss ± Schwankung in der Hauptphase",
    pump_profile: "Brühprofil",
    pump: "Pumpe",
    preview_name: "Coffee Assistant Brühprofil",
    bean_select_name: "Coffee Assistant Bohne",
    profile_select_name: "Coffee Assistant Profil",
    preview_target_weight: "Zielgewicht",
    preview_label_stop: "Ziel",
    preview_from_profile: "(aus Profil)",
    param_field_power: "Pumpenleistung",
    param_field_flow: "Fluss",
    param_field_duration: "Zeit",
    param_field_volumetric: "Ausstieg Gewicht",
    param_field_target_flow: "Ausstieg Fluss",
    param_field_pressure: "Druck",
    param_field_target_pressure: "Ausstieg Druck",
    param_field_ratio: "Ausstieg Ratio",
    param_dec: "{name} verringern",
    param_inc: "{name} erhöhen",
    pour_n: "Aufguss {n}",
    recipe_profile_pour: "Brühprofil",
    recipe_hint_pour: "Endwasser {water} g · Zielzeit {window}",
    recipe_hint_pour_nodose: "Zielzeit {window}",
    recipe_hint_espresso: "Ausbeute {yield} g",
    pour_ratio: "Ratio",
    pour_temperature: "Temperatur",
    preview_manual: "Manuell",
    preview_or: "oder",
    target_from_profile: "Profil",
    no_target: "kein Ziel",
    profile_end: "Profilende",
    preview_label_time: "Zielzeit",
    preview_label_power: "Pumpenleistung",
    preview_label_ratio: "Brew Ratio",
    preview_off: "aus",
    preview_dec_time: "Zielzeit verringern",
    preview_inc_time: "Zielzeit erhöhen",
    preview_dec_power: "Pumpenleistung verringern",
    preview_inc_power: "Pumpenleistung erhöhen",
    preview_dec_ratio: "Brew Ratio verringern",
    preview_inc_ratio: "Brew Ratio erhöhen",
    grind_finer: "feiner mahlen",
    profile_skipped: "übersprungen (nicht vorbereitet): volle Leistung",
    profile_skipped_no_tare: "übersprungen (nicht tariert): volle Leistung",
    unreachable_floor: "Fördergrenze erreicht",
    unreachable_rate_limit: "Korrekturen begrenzt",
    unreachable_late_trigger: "zu spät ausgelöst",
    unreachable_trigger_cap: "Pumpe nicht gelernt – Lernen einschalten",
    recipe: "Rezept",
    recipe_select_name: "Coffee Assistant Rezept",
    grind_select_name: "Coffee Assistant Mahlgrad",
    recipe_modified: "geändert",
    recipe_modified_hint: "Die Einstellungen weichen von diesem Rezept ab",
    param_refused: "Der Wert konnte nicht gesetzt werden",
    recipe_actions: "Rezept-Aktionen",
    recipe_save: "Speichern",
    recipe_save_new: "Als neues Rezept …",
    recipe_discard: "Änderungen verwerfen",
    recipe_rename: "Umbenennen …",
    recipe_delete: "Löschen …",
    recipe_save_new_title: "Als neues Rezept speichern",
    recipe_copy_suffix: "Kopie",
    recipe_rename_title: "Rezept umbenennen",
    recipe_delete_title: "Rezept löschen",
    recipe_delete_text: "Das Rezept „{name}“ löschen? Bohne, Brühprofil und die aktuellen Einstellungen bleiben, wie sie sind.",
    recipe_name: "Name",
    recipe_values_hint: "Übernommen wird der aktuelle Stand der Karte. Welche Werte dazukommen, legt das Brühprofil fest.",
    recipe_target_time_hint: "Die Zielzeit wird auch als Einstellung Zielzeit gesetzt und bleibt, auch ohne Rezept.",
    recipe_name_required: "Namen eingeben",
    recipe_cancel: "Abbrechen",
    recipe_ok_save: "Speichern",
    recipe_ok_rename: "Umbenennen",
    recipe_ok_delete: "Löschen",
    recipe_error: "Das Rezept konnte nicht gespeichert werden",
    recipe_bean: "Bohne",
    recipe_grind: "Mahlgrad",
    grind_dec: "Mahlgrad verringern",
    grind_inc: "Mahlgrad erhöhen",
    grind_out_of_range: "Außerhalb des Bereichs {min}–{max}",
    grind_unset: "Nicht gesetzt",
    recipe_dose: "Dosis",
    recipe_steam: "Nach Bezug für Dampf aufheizen",
    dose_dec: "Dosis verringern",
    dose_inc: "Dosis erhöhen",
    dose_clear: "Dosis leeren",
    grind_clear: "Mahlgrad leeren",
    recipe_profile: "Brühprofil",
    recipe_ratio: "Brew Ratio",
    recipe_none: "—",
    param_target_shot_time: "Zielzeit",
    param_standard_pump_power: "Pumpenleistung",
    param_allonge_flow: "Sollfluss",
    recipe_chip_hint: "Rezept dieses Bezugs",
    profile_chip_hint: "Brühprofil dieses Bezugs",
    recipe_chip_modified: "vom Rezept abgewichen",
    choice_bean: "Bohne",
    choice_no_bean: "Keine Bohne",
    choice_profile: "Brühprofil",
    choice_add: "Hinzufügen",
    choice_error: "Das hat nicht geklappt",
    choice_recipes: "{n} Rezepte",
    choice_recipes_one: "1 Rezept",
    choice_recipes_none: "Kein Rezept",
    profile_picker_title: "Brühprofil wählen",
    profile_search: "Profil oder Phase suchen",
    profile_filter_label: "Steuerung",
    profile_origin_label: "Herkunft",
    profile_group_flow: "Fluss",
    profile_group_pressure: "Druck",
    profile_group_power: "Pumpenleistung",
    profile_filter_power: "Leistung",
    profile_own: "Eigene",
    profile_builtins: "Vorlagen",
    profile_builtin: "Vorlage",
    profile_needs_pressure: "Braucht einen Drucksensor",
    profile_empty: "Kein Profil passt. Suche oder Filter ändern.",
    profile_load_error: "Die Profile konnten nicht geladen werden",
    profile_loading: "Profile werden geladen",
    bean_picker_title: "Bohne wählen",
    bean_search: "Bohne suchen",
    bean_group_new: "Neu",
    bean_group_old: "Länger nicht benutzt",
    bean_empty: "Keine Bohne passt.",
    bean_none_yet: "Noch keine Bohne.",
    bean_load_error: "Die Bohnen konnten nicht geladen werden",
    bean_loading: "Bohnen werden geladen",
    bean_add_query: "„{name}“ hinzufügen",
    bean_new_label: "Name der neuen Bohne",
    bean_new_name: "Neuer Name",
    bean_actions: "Aktionen für {name}",
    bean_taken: "Diese Bohne gibt es schon.",
    bean_reserved: "Dieser Name ist reserviert.",
    bean_gone: "Diese Bohne gibt es nicht mehr.",
    bean_delete_changed: "Die Rezepte dieser Bohne haben sich geändert. Prüfe die Liste und bestätige erneut.",
    bean_rename_one: "Das Rezept heißt dann „{example}“.",
    bean_rename_many: "{n} Rezepte werden mit umbenannt, z. B. „{example}“.",
    bean_rename_skipped: "Name behalten, der neue ist vergeben oder zu lang: {names}",
    bean_delete_question: "Bohne „{name}“ löschen?",
    bean_delete_recipes: "Diese Rezepte werden mit gelöscht:",
    bean_brews_stay: "Gespeicherte Bezüge bleiben erhalten.",
    bean_delete_ok: "Bohne löschen",
    bean_delete_ok_one: "Bohne und 1 Rezept löschen",
    bean_delete_ok_many: "Bohne und {n} Rezepte löschen",
    picker_recipe: "Rezept",
    picker_no_recipe: "Kein Rezept",
    picker_title: "Rezept wählen",
    picker_close: "Schließen",
    picker_search_label: "Rezept suchen",
    picker_search_placeholder: "Rezept oder Bohne suchen",
    picker_method: "Methode",
    picker_method_all: "Alle",
    picker_method_espresso: "Espresso",
    picker_method_pourover: "Pourover",
    picker_beans_all: "Alle Bohnen",
    picker_no_bean: "Ohne Bohne",
    picker_recent: "Zuletzt benutzt",
    picker_empty: "Kein Rezept passt. Suche oder Filter ändern.",
    picker_error: "Die Rezepte konnten nicht geladen werden",
    picker_loading: "Rezepte werden geladen",
    picker_today: "heute {time}",
    picker_yesterday: "gestern",
    picker_days_ago: "vor {n} Tagen",
    picker_never: "noch nie",
    picker_brewed: "{n}× gebrüht",
  },
};

const ICON_LEFT = "M15.41,16.58L10.83,12L15.41,7.41L14,6L8,12L14,18L15.41,16.58Z";
// mdi:file-document-outline (a recipe)
const ICON_RECIPE = "M6,2A2,2 0 0,0 4,4V20A2,2 0 0,0 6,22H18A2,2 0 0,0 20,20V8L14,2H6M6,4H13V9H18V20H6V4M8,12V14H16V12H8M8,16V18H13V16H8Z";
// F1-11 (D133): the chip of a brew without a recipe shows the profile (sliders).
const ICON_PROFILE = "M3,17V19H9V17H3M3,5V7H13V5H3M13,21V19H21V17H13V15H11V21H13M7,9V11H3V13H7V15H9V9H7M21,13V11H11V13H21M15,9H17V7H21V5H17V3H15V9Z";
const ICON_RIGHT = "M8.59,16.58L13.17,12L8.59,7.41L10,6L16,12L10,18L8.59,16.58Z";
const ICON_PLAY = "M8,5.14V19.14L19,12.14L8,5.14Z";
const ICON_STOP = "M18,18H6V6H18V18Z";
const ICON_DELETE = "M6,19A2,2 0 0,0 8,21H16A2,2 0 0,0 18,19V7H6V19M8,9H16V19H8V9M15.5,4L14.5,3H9.5L8.5,4H5V6H19V4H15.5Z"; // mdi:delete-outline
const REPLAY_BATCH_MS = 250; // like the integration's live push
const SVG_NS = "http://www.w3.org/2000/svg";
const CHART_HEIGHT = 200; // default; also the minimum in fill mode
const CHART_HEIGHT_MIN = 100; // bounds for a fixed chart_height (px)
const CHART_HEIGHT_MAX = 2000;
const FILL_MARGIN = 8; // px kept free below the card in fill mode
// Expansion (expand_when_active): fixed layer over the dashboard view.
const EXPAND_Z = 3; // HA's app header is z-index 4, the sections lie below
const EXPAND_INSET = 16; // px around the card when the view padding is unknown
const EXPAND_INSET_MAX = 64; // a measured inset above this is not the padding
// =====================================================================
// MOTION: every duration, delay and curve of the card's state transitions,
// in one place. Only transform, opacity, clip-path and filter are animated
// (WAAPI); the chart's scales glide in their own frame loop with the same
// curves. Every animation starts from the values on screen, so a new state
// mid-way retargets and never snaps. ``scale`` multiplies every duration and
// delay (the tests slow the motion down with it, see ``.motion`` at the end).
// =====================================================================
// The only thing that may change at run time is ``scale`` (the tests slow the motion down with it; 1 = as designed).
let motionScale = 1;
const MOTION = Object.freeze({
  get scale() {
    return motionScale;
  },
  set scale(v) {
    motionScale = Number(v) > 0 ? Number(v) : 1;
  },
  // Curves: things that enter / on-screen moves (axes, surface, FLIP) / exits.
  EASE_ENTER: "cubic-bezier(0.23, 1, 0.32, 1)",
  EASE_MOVE: "cubic-bezier(0.77, 0, 0.175, 1)",
  EASE_EXIT: "cubic-bezier(0.55, 0, 1, 0.45)",
  ENTER_MS: 300, // a piece coming in (tile, key, badge, line)
  EXIT_MS: 160, // a piece going out (exits are faster than enters)
  MOVE_MS: 340, // axes glide, FLIP moves, the expand/collapse surface
  STAGGER_MS: 50, // between tiles, between legend keys
  ENTER_AFTER_EXIT: 0.45, // a crossfade's new piece starts after this share of the exit
  BLUR_PX: 2, // crossfade between tile sets (and other text swaps)
  LIFT_PX: 6, // entering pieces rise this far
  RISE_PX: 3, // leaving pieces rise this far while they fade (same direction as the new ones)
  BADGE_FROM: 0.95, // the badge scales in from here (never from 0)
  GHOST: 0.2, // opacity of a stored curve under its replay
  HOLD_MS: 1000, // end of a brew: the result shown large before the collapse
  BACKDROP_MS: 220,
  REDUCED_MS: 150, // reduced motion: opacity crossfades only, this long
  CHART_ENTER_DELAY_MS: 40, // the layer's chart starts this long after the surface's content
  CHART_ENTER_MS: 260, // and comes in this long
});
const mt = (ms) => ms * MOTION.scale;
// The expand overlay's own timings, on the shared curves.
const EXPAND_MS = MOTION.MOVE_MS; // surface reveal
const EXPAND_EASE = MOTION.EASE_MOVE;
const BACKDROP_MS = MOTION.BACKDROP_MS;
const ENTER_MS = MOTION.ENTER_MS; // the layer's content coming in
const ENTER_STAGGER = MOTION.STAGGER_MS;
const CHART_ENTER_DELAY = MOTION.CHART_ENTER_DELAY_MS;
const CHART_ENTER_MS = MOTION.CHART_ENTER_MS;
const COLLAPSE_MS = MOTION.MOVE_MS;
const COLLAPSE_EASE = MOTION.EASE_MOVE;
// Ancestors that mean "dashboard edit mode / card editor": never expand.
const EDITOR_TAGS = new Set([
  "hui-card-preview",
  "hui-card-picker",
  "hui-dialog-edit-card",
  "hui-card-edit-mode",
  "hui-card-options",
  "hui-dialog-edit-section",
  "hui-section-edit-mode",
]);
const PAD = { left: 36, right: 40, top: 10, bottom: 24 };
const BAND_H = 26; // pump power band under the plot (gap + band)
// Pump power line, its hover marker, legend key and the profile editor's
// curve: the card's theme token first, then the petrol of Home Assistant's
// chart palette (the same in light and dark).
const PUMP_COLOR = "var(--coffee-assistant-pump-color, var(--color-42))";
// The area under the pump step line in the brew chart and its legend key.
const PUMP_AREA = `color-mix(in srgb, ${PUMP_COLOR} 16%, transparent)`;
// Warnings and "modified" marks: Home Assistant's readable warning text colour.
const WARN_COLOR = "var(--ha-color-on-warning-quiet, var(--warning-color))";
const BAND_GAP = 6;
const TIME_MARK_LEN = 5; // px: the time ticks, pointing up from the plot's 0 line and from the pump band's baseline
// Pressure line, hover marker, hatching and legend key: a theme token,
// raspberry (--color-36, the chart palette of HA) by default. 1.2.0a1, only
// with a pressure sensor.
const PRESSURE_COLOR = "var(--coffee-assistant-pressure-color, var(--color-36))";
// Text in the pressure colour (value, scale numbers, unit): darkened towards
// the text colour so it stays readable in the light and the dark mode.
const PRESSURE_TEXT_COLOR = `color-mix(in srgb, ${PRESSURE_COLOR} 80%, var(--primary-text-color))`;
// Flow in the profile preview and the editor: the colour of the flow curve.
const FLOW_COLOR = "var(--primary-color)";
const PRESSURE_PAD_RIGHT = 72; // px: the weight labels plus the pressure axis
const PRESSURE_HOVER_GAP = 0.6; // s: further from a point there is no value to read
const PRESSURE_SHARED_STEPS = [1, 2, 3, 4, 5]; // bar per flow grid interval (smallest that covers the need)

// Pressure scale on the flow grid (no lines of its own): with n flow
// intervals, the smallest step that covers ``need`` bar (5 at most; the plot
// clip cuts the rest). Pressure v is drawn at flow v * ratio, so the label
// k * step sits on the flow grid line k * fStep.
function sharedPressureAxis(fAxis, need) {
  const n = Math.max(1, Math.round(fAxis.max / fAxis.step));
  let step = PRESSURE_SHARED_STEPS[PRESSURE_SHARED_STEPS.length - 1];
  for (const s of PRESSURE_SHARED_STEPS) {
    if (n * s >= need - 1e-9) {
      step = s;
      break;
    }
  }
  return { n, step, need, ratio: fAxis.step / step, top: (fAxis.max * step) / fAxis.step };
}

// Weight scale on the flow grid (no lines of its own), as the pressure one:
// with n flow intervals, the smallest step of 1, 2, 2.5, 5 x 10^k (whole
// grams only: 1, 2, 5, 10, 20, 25, 50, 100, ...) with n * step >= ``need``.
// Weight w is drawn at flow w * ratio, so the label k * step sits on the
// flow grid line k * fStep.
function sharedWeightAxis(fAxis, need) {
  const n = Math.max(1, Math.round(fAxis.max / fAxis.step));
  const want = (Number.isFinite(need) && need > 0 ? need : 1) / n;
  let step = null;
  for (let e = 1; step == null && e < 1e9; e *= 10) {
    for (const m of [1, 2, 2.5, 5]) {
      const s = m * e;
      if (Number.isInteger(s) && s >= want - 1e-9) {
        step = s;
        break;
      }
    }
  }
  if (step == null) step = 1e9;
  const ticks = [];
  for (let i = 0; i <= n; i++) ticks.push(i * step);
  return { n, step, need, ratio: fAxis.step / step, max: n * step, ticks };
}

// Time axis ticks: only steps whose labels are exact whole seconds, the
// smallest with at most ``count`` intervals (the width budget) and at most
// TIME_TICKS_MAX up to ``max`` (5 to 10 labels on a wide chart). The ticks
// stop at ``max``; ``max`` itself need not be one (the live axis). With
// ``roundUp`` the range is rounded up to the next tick instead, so a stored
// brew's axis ends on a label as it always did.
const TIME_TICK_STEPS = [1, 2, 5, 10, 15, 30, 60];
const TIME_TICKS_MAX = 9;
// A time label (both charts): whole seconds below a minute ("45s"), from 60 s on m:ss ("1:00", "12:30").
function timeLabel(t) {
  const n = Math.round(t);
  return n < 60 ? `${n}s` : `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
}
// How many time labels fit a plot of ``plotW`` px up to ``max`` s (both charts): the label's
// width is measured on its text (the widest, the one of ``max``), with the gap between two.
const TIME_LABEL_CHAR_PX = 6.4;
const TIME_LABEL_GAP_PX = 44.4;
function timeBudget(plotW, max) {
  const chars = Math.max(4, timeLabel(max).length);
  return Math.max(2, Math.floor(plotW / (chars * TIME_LABEL_CHAR_PX + TIME_LABEL_GAP_PX)));
}
function timeTicks(max, count, roundUp) {
  const budget = Math.max(1, Math.min(TIME_TICKS_MAX, count));
  let step = null;
  for (const s of TIME_TICK_STEPS) {
    if (max / s <= budget + 1e-9) {
      step = s;
      break;
    }
  }
  if (step == null) step = 60 * Math.ceil(max / budget / 60);
  if (roundUp) max = Math.ceil(max / step - 1e-9) * step;
  const ticks = [];
  for (let i = 0; i * step <= max + 1e-9; i++) ticks.push(i * step);
  return { max, step, ticks };
}

// Fields of a stored brew the card draws nowhere but in the rate button (and
// the delete question, which reads them when it is asked).
const UNDRAWN = new Set(["rating", "rated_at", "excluded", "learned"]);

// Pressure (bar) at brew time t from [[t, bar], ...]; null before the first
// value, after the last one (or the sensor loss) and where the gap is wide.
function pressureAt(points, t, lost) {
  if (!Array.isArray(points) || !points.length) return null;
  if (lost != null && t > lost + 1e-6) return null;
  let k = 0;
  while (k < points.length && points[k][0] <= t) k++;
  const a = points[k - 1];
  const b = points[k];
  if (!a) return b && b[0] - t <= PRESSURE_HOVER_GAP ? b[1] : null;
  if (!b) return t - a[0] <= PRESSURE_HOVER_GAP ? a[1] : null;
  const r = (t - a[0]) / (b[0] - a[0] || 1);
  return a[1] + (b[1] - a[1]) * r;
}
// A damaged store can hold a point that is null, short or not a number: it is
// left out where stored curves come in, so nothing that reads them has to
// expect it. The same object when there is nothing to leave out.
const CURVE_KEYS = ["profile", "pressure", "power", "power_measured", "resistance"];
const readablePoint = (q) => Array.isArray(q) && q.length >= 2 && q.slice(0, 3).every(finiteNum);
function readableCurves(data) {
  if (!data) return data;
  let out = data;
  const set = (key, value) => (out = { ...out, [key]: value });
  for (const key of CURVE_KEYS) {
    const list = data[key];
    if (Array.isArray(list) && !list.every(readablePoint)) set(key, list.filter(readablePoint));
  }
  if (data.throttle) {
    const throttle = readableCurves(data.throttle);
    if (throttle !== data.throttle) set("throttle", throttle);
  }
  return out;
}
// The pressure points of a brew up to its timer stop (``duration``): after the
// stop the sensor measures against the valve, not the puck, so nothing later is
// drawn or read. The same array without a stop (a live brew before it, no pressure).
const _pressureClipCache = new WeakMap();
function brewPressure(brew) {
  const p = brew ? brew.pressure : null;
  if (!Array.isArray(p) || !p.length) return p;
  const d = brew.duration != null ? Number(brew.duration) : null;
  if (d == null || !(d >= 0) || p[p.length - 1][0] <= d + 1e-9) return p;
  const c = _pressureClipCache.get(p);
  if (c && c.d === d && c.n === p.length) return c.out;
  const out = p.filter((q) => q[0] <= d + 1e-9);
  _pressureClipCache.set(p, { d, n: p.length, out });
  return out;
}
// The pressure at time t of a brew; none after its timer stop.
function brewPressureAt(brew, t) {
  if (!brew) return null;
  if (brew.duration != null && Number(brew.duration) >= 0 && t > Number(brew.duration) + 1e-9) return null;
  return pressureAt(brewPressure(brew), t, brew.pressure_lost);
}
// Live axes start at an espresso-sized range and only grow.
const LIVE_MIN = { t: 30, f: 3, w: 40 };
const LIVE_GRID_ROOM = 1.2; // a new live grid reaches this much beyond what the brew needs
const LIVE_T_STEP = 10; // seconds the time axis extends by
const NOTE_MS = 6000;
// Backoff (ms) for retrying a failed subscribe/load; the last value repeats.
const RETRY_MS = [2000, 5000, 10000, 30000];
// Live line reveal: drawn up to a time that advances continuously (real
// time, faster when behind) instead of jumping with every 0.25 s batch.
const REVEAL_LAG = 0.3; // s behind the newest point before catching up
const REVEAL_MAX_LAG = 1.5; // never further behind than this
const REVEAL_CREEP = 0.4; // the end's pace (of the clock's) while its goal is behind it
const LIVE_PUSH_S = 0.25; // the integration's live push (its brew tick), s; the lag before any arrival was seen
const BREW_SWITCH_SETTLE_MS = 2500; // after the call: the entity has this long to show the tapped state
// The pour-over curve's end follows the clock this far behind the newest point
// (seen: how late the newest point was when the next one came, plus this).
const POUR_LAG_MARGIN = 0.1;
const POUR_LAG_SAMPLES = 8;
// Flow from weight (see the header). Window in seconds; 0 = raw scale values.
const FLOW_SMOOTHING_DEFAULT = 3;
const FLOW_SMOOTHING_MAX = 10;
// Flow starts at the first point this far above the initial weight (g);
// before it flow is 0, so the centred window shows no flow before the drops.
const FLOW_START_DELTA = 1.0;
const FLOW_MIN_POINTS = 3; // fewer points in the window: flow 0
// Smoothed flow line of stored brews (see the header).
const TREND_SIGMA = 2.5; // s, Gaussian kernel of the local slope
const TREND_SPIKE_K = 2; // neighbours on each side for the outlier median
const TREND_SPIKE_G = 1.0; // g away from that median: outlier frame
// Swipe between brews (0.7.0b7): a quick, mostly horizontal flick with a
// finger or pen anywhere on the card (never with a mouse: there dragging
// reads values or selects text). A slow drag or a hold on the chart stays
// the hover readout.
// SWIPE_MIN_PX: well above finger jitter on a tap (~10 px) and about a
// sixth of a phone-width card, so a readout drag ending in a twitch is no
// swipe.
// SWIPE_MIN_SPEED (px/ms) over the last SWIPE_SPEED_MS before lifting the
// finger: a flick is fast as it leaves the glass (0.8-3 px/ms), even after
// resting first (70 px in 80 ms = 0.88); a quick readout drag moves evenly
// at up to ~0.65 px/ms (200 px in 300 ms) and must not switch. 80 ms is a
// few pointer samples (60-120 Hz) and no more than a flick itself lasts.
// SWIPE_MAX_MS: a hold longer than this is a readout, whatever follows.
// SWIPE_RATIO: |dx| > 2 |dy| (within ~27 degrees of horizontal), so a
// scroll (vertical, handed to the browser by touch-action) never counts.
const SWIPE_MIN_PX = 60;
const SWIPE_MIN_SPEED = 0.8;
const SWIPE_SPEED_MS = 80;
const SWIPE_MAX_MS = 800;
const SWIPE_RATIO = 2;
// Clicks right after a swipe (its pointerup lands on a button) are dropped:
// a swipe never presses "delete" or "replay".
const SWIPE_CLICK_GUARD_MS = 400;
const SWIPE_SLIDE_PX = 24; // the new brew slides in from this far
const SWIPE_ANIM_MS = 180;
const SWIPE_BOUNCE_PX = 10; // end of the list: a small spring, no change

// The media query is made once per matchMedia function (``matches`` stays
// live in a browser: the setting can change while the card runs).
let REDUCED_FN = null;
let REDUCED_QUERY = null;
const reducedMotion = () => {
  if (typeof matchMedia !== "function") return false;
  if (matchMedia !== REDUCED_FN) {
    REDUCED_FN = matchMedia;
    REDUCED_QUERY = matchMedia("(prefers-reduced-motion: reduce)");
  }
  return !!REDUCED_QUERY.matches;
};

// ------------------------------------------------------------ motion helpers

// cubic-bezier(x1, y1, x2, y2) as a function of progress 0..1 (for the
// chart's own frame loop, which cannot use a CSS easing).
function cubicBezier(x1, y1, x2, y2) {
  const A = (a, b) => 1 - 3 * b + 3 * a;
  const B = (a, b) => 3 * b - 6 * a;
  const C = (a) => 3 * a;
  const at = (t, a, b) => ((A(a, b) * t + B(a, b)) * t + C(a)) * t;
  const slope = (t, a, b) => 3 * A(a, b) * t * t + 2 * B(a, b) * t + C(a);
  return (x) => {
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    let t = x;
    for (let i = 0; i < 8; i++) {
      const s = slope(t, x1, x2);
      if (Math.abs(s) < 1e-6) break;
      t -= (at(t, x1, x2) - x) / s;
    }
    if (!(t >= 0 && t <= 1)) {
      // Bisection when Newton left the interval.
      let lo = 0;
      let hi = 1;
      t = x;
      for (let i = 0; i < 30; i++) {
        const v = at(t, x1, x2);
        if (Math.abs(v - x) < 1e-6) break;
        if (v < x) lo = t;
        else hi = t;
        t = (lo + hi) / 2;
      }
    }
    return at(t, y1, y2);
  };
}
const easeFn = (css) => {
  const m = /cubic-bezier\(([^)]*)\)/.exec(css);
  return m ? cubicBezier(...m[1].split(",").map(Number)) : (x) => x;
};
const EASE_MOVE_FN = easeFn(MOTION.EASE_MOVE);
const EASE_ENTER_FN = easeFn(MOTION.EASE_ENTER);

// Element animation under the motion rules: durations scaled; with reduced
// motion only the opacity of the keyframes is kept (a short crossfade), and
// an animation that only moves does not run at all.
function animateM(el, frames, opts) {
  if (!el || typeof el.animate !== "function") return null;
  const o = { ...opts };
  let f = frames;
  if (reducedMotion()) {
    f = frames.map((k) => {
      const r = {};
      if ("opacity" in k) r.opacity = k.opacity;
      if ("offset" in k) r.offset = k.offset;
      return r;
    });
    if (!f.some((k) => "opacity" in k)) return null;
    o.duration = MOTION.REDUCED_MS;
    o.delay = 0;
    o.easing = "linear";
  }
  o.duration = mt(o.duration || 0);
  if (o.delay) o.delay = mt(o.delay);
  return el.animate(f, o);
}

// What an element shows right now (a running animation included).
function shownStyle(el) {
  const cs = getComputedStyle(el);
  return {
    opacity: parseFloat(cs.opacity),
    transform: cs.transform && cs.transform !== "none" ? cs.transform : "none",
    filter: cs.filter && cs.filter !== "none" ? cs.filter : "none",
  };
}

// A deep copy of `el` that looks as it does now: what running animations
// show (opacity, transform, filter) is written onto the copy's nodes. With
// `cancel`, the original's descendants stop animating (they are replaced).
let CLONE_SEQ = 0;
function cloneShown(el, cancel) {
  const clone = el.cloneNode(true);
  // The copy lives beside the original in one shadow root: its ids (and the
  // references to them, e.g. clip paths) are renamed so none is twice there.
  const withId = [clone, ...clone.querySelectorAll("[id]")].filter((n) => n.getAttribute && n.hasAttribute("id"));
  if (withId.length) {
    const sfx = `-c${++CLONE_SEQ}`;
    const map = new Map(withId.map((n) => [n.getAttribute("id"), `${n.getAttribute("id")}${sfx}`]));
    for (const n of withId) n.setAttribute("id", map.get(n.getAttribute("id")));
    for (const n of [clone, ...clone.querySelectorAll("*")]) {
      for (const at of Array.from(n.attributes)) {
        if (!at.value.includes("#")) continue;
        let v = at.value;
        for (const [id, nid] of map) v = v.split(`url(#${id})`).join(`url(#${nid})`);
        if (at.name === "href" || at.name === "xlink:href") if (map.has(v.slice(1))) v = `#${map.get(v.slice(1))}`;
        if (v !== at.value) n.setAttribute(at.name, v);
      }
    }
  }
  const walk = (a, b, root) => {
    if (a.nodeType !== 1) return;
    if (typeof a.getAnimations === "function") {
      const anims = a.getAnimations().filter((x) => !x.animationName);
      if (anims.length) {
        const s = shownStyle(a);
        b.style.opacity = String(s.opacity);
        if (!root) {
          b.style.transform = s.transform;
          b.style.filter = s.filter;
        }
        if (cancel && !root) for (const x of anims) x.cancel();
      }
    }
    for (let i = 0; i < a.children.length && i < b.children.length; i++) walk(a.children[i], b.children[i], false);
  };
  walk(el, clone, true);
  return clone;
}

// An element made anew goes on with the old one's running animations.
function carryAnims(from, to, anims) {
  for (const a of anims || from.getAnimations().filter((x) => !x.animationName && x.playState === "running")) {
    const e = a.effect;
    const kf = e.getKeyframes();
    // (The animation itself moves to the new node, so its clock, its place among the others and its way of combining stay: a copy made while the first is still waiting for its start would begin at 0 again at every rewrite, and one that lost its "add" would wipe out the others on the node.)
    try {
      a.effect = new KeyframeEffect(to, kf, { ...e.getTiming(), composite: e.composite });
      continue;
    } catch (err) {
      // (No settable effect: a copy that goes on from the same time.)
    }
    const b = to.animate(kf, { ...e.getTiming(), composite: e.composite });
    b.currentTime = a.currentTime;
  }
}

// Cancels the running animations of an element (and, with `deep`, of its
// subtree) after reading what they show; returns the shown values.
function stopAnims(el, deep) {
  if (!el || typeof el.getAnimations !== "function") return null;
  // (CSS animations such as the badge's pulse are left alone.)
  const anims = el.getAnimations(deep ? { subtree: true } : undefined).filter((a) => !a.animationName);
  if (!anims.length) return null;
  const seen = shownStyle(el);
  for (const a of anims) a.cancel();
  return seen;
}

function lang(hass) {
  const l = (hass && (hass.locale?.language || hass.language)) || "en";
  return l.toLowerCase().startsWith("de") ? "de" : "en";
}

// Axis with a "nice" step; the maximum is the first step at or above value.
function axis(value, minimum, count) {
  const v = Math.max(value, minimum);
  const raw = v / count;
  const exp = Math.pow(10, Math.floor(Math.log10(raw)));
  let step = 10 * exp;
  for (const m of [1, 2, 2.5, 5]) {
    if (m * exp >= raw) {
      step = m * exp;
      break;
    }
  }
  const max = Math.ceil(v / step - 1e-9) * step;
  const ticks = [];
  for (let i = 0; i * step <= max + 1e-9; i++) ticks.push(Math.round(i * step * 100) / 100);
  return { max, step, ticks };
}

// The flow grid with exactly ``n`` intervals: the smallest nice step (1, 2, 2.5, 5 x 10^k) with
// n * step >= value; the range is n * step.
function gridAxis(value, minimum, n) {
  const v = Math.max(value, minimum);
  const raw = v / n;
  const exp = Math.pow(10, Math.floor(Math.log10(raw)));
  let step = 10 * exp;
  for (const m of [1, 2, 2.5, 5]) {
    if (m * exp >= raw - 1e-9) {
      step = m * exp;
      break;
    }
  }
  const max = Math.round(step * n * 1e6) / 1e6;
  const ticks = [];
  for (let i = 0; i <= n; i++) ticks.push(Math.round(i * step * 100) / 100);
  return { max, step, ticks };
}

// The shared grid of the value axes (both charts): 3, 4 or 5 flow intervals, whichever leaves the
// least headroom over what the flow, the weight and (with a sensor) the pressure need - the
// weight and pressure labels lie on the flow grid's lines (sharedWeightAxis, sharedPressureAxis).
// The flow range counts three quarters (it is the grid itself, the labels read weight and pressure).
// A tie keeps 4, then 5, then 3 (the order tried). {n, fAxis, wAxis, pAxis, head}.
function sharedGrid(fPeak, fMin, wNeed, pNeed) {
  const over = (max, need) => (need > 0 ? max / need - 1 : 0);
  let best = null;
  for (const n of [4, 5, 3]) {
    const fAxis = gridAxis(fPeak, fMin, n);
    const wAxis = sharedWeightAxis(fAxis, wNeed);
    const pAxis = pNeed != null ? sharedPressureAxis(fAxis, pNeed) : null;
    // (The weight and the pressure are what the labels read; the flow range is the grid itself and counts three quarters.)
    const head = 0.75 * over(fAxis.max, Math.max(fPeak, fMin)) + over(wAxis.max, Math.max(wNeed, 1e-9)) + (pAxis ? over(pAxis.top, pNeed) : 0);
    if (!best || head < best.head - 1e-9) best = { n, fAxis, wAxis, pAxis, head };
  }
  return best;
}

// The live brew's grid: one decision per moment, and a range never shrinks. The grid in force stays as long as it reaches
// what the flow (``fPeak``, with its headroom), the weight and the pressure need; only then another is chosen (sharedGrid), from
// ranges no smaller than the ones drawn. An n that was left is not taken again in this brew (``left``, a Set of the n values):
// no label set crossfades back to where it came from.
function liveGrid(prev, fPeak, wNeed, pNeed, left) {
  if (prev) {
    const fits = prev.fAxis.max >= fPeak - 1e-9 && prev.wAxis.max >= wNeed - 1e-9 && (pNeed == null || (prev.pAxis && prev.pAxis.top >= pNeed - 1e-9));
    if (fits) return prev;
  }
  // (A change comes with room to grow into: a brew that is rising does not ask for the next grid a moment later.)
  const room = prev ? LIVE_GRID_ROOM : 1;
  fPeak *= room;
  const fMin = Math.max(LIVE_MIN.f, prev ? prev.fAxis.max : 0);
  const w = Math.max(wNeed, prev ? prev.wAxis.max : 0);
  const p = pNeed == null ? null : Math.max(pNeed, prev && prev.pAxis ? prev.pAxis.top : 0);
  const over = (max, need) => (need > 0 ? max / need - 1 : 0);
  let best = null;
  for (const n of [4, 5, 3]) {
    if (left && left.has(n) && !(prev && prev.n === n)) continue;
    const fAxis = gridAxis(Math.max(fPeak, fMin), fMin, n);
    const wAxis = sharedWeightAxis(fAxis, w);
    const pAxis = p != null ? sharedPressureAxis(fAxis, p) : null;
    const head = 0.75 * over(fAxis.max, Math.max(fPeak, fMin)) + over(wAxis.max, Math.max(w, 1e-9)) + (pAxis ? over(pAxis.top, p) : 0);
    if (!best || head < best.head - 1e-9) best = { n, fAxis, wAxis, pAxis, head };
  }
  if (prev && left && best.n !== prev.n) left.add(prev.n);
  return best;
}

// The scales of a chart as functions - the one place of these formulas, for both charts, drawn and target geometry:
// time to x, flow to y, weight and pressure on the flow grid (y of w = y of w * wRatio flow).
function chartScales({ pad, plotW, plotH, tMin, tMax, fMax, wRatio, pRatio }) {
  const yF = (f) => pad.top + plotH - (Math.max(0, f) / fMax) * plotH;
  return {
    x: (t) => pad.left + ((t - tMin) / (tMax - tMin)) * plotW,
    yF,
    yW: (w) => yF(w * wRatio),
    yP: pRatio != null ? (v) => yF(v * pRatio) : null,
  };
}

// The live axes' glide: each drawn range moves from where it was to its new
// target on MOTION's on-screen curve (time-based); true while one moves.
function glideAxes(axes, now) {
  let moving = false;
  for (const a of Object.values(axes)) {
    if (a.t0 == null) {
      a.cur = a.target;
      continue;
    }
    const p = Math.min(1, (now - a.t0) / Math.max(1, mt(MOTION.MOVE_MS)));
    a.cur = a.from + (a.target - a.from) * EASE_MOVE_FN(p);
    if (p >= 1) a.t0 = null;
    else moving = true;
  }
  return moving;
}

// ---- the chart frame shared by the espresso and the pour-over chart
// Both charts draw their grid, their value labels and their time axis with the
// same functions: the flow grid (n intervals), the weight (and pressure)
// labels on its lines, the time labels with their ticks. ``g`` is the chart's
// geometry: {pad, plotW, plotH, chartH, band, bandShown, fAxis, wAxis, pAxis,
// tAxis, fMax, tMax, x, yF}.

// What the frame wants to show, by axis: [flow values], ["gram@flow" labels],
// ["bar@flow" labels], [seconds]. A tick is wanted while it lies inside the
// drawn range (a range that is still gliding shows the ticks it has reached).
// The number of decimals of the whole flow axis ("0.0 0.5 1.0", "0 5 10").
function flowDecimals(ticks) {
  return ticks.every((v) => Number.isInteger(v)) ? 0 : ticks.every((v) => Number.isInteger(Math.round(v * 10 * 1e6) / 1e6)) ? 1 : 2;
}

function axesWanted(g) {
  const upTo = (ticks, max) => ticks.filter((v) => v <= max * 1.0005 + 1e-9);
  // A flow tick is keyed "value#decimals": when the axis changes its decimals, the old label fades out and the new one
  // fades in (a text never changes in place).
  const fDec = flowDecimals(g.fAxis.ticks);
  const f = upTo(g.fAxis.ticks, g.fMax).map((v) => `${v}#${fDec}`);
  // Keyed "unit@flow" like the pressure labels: a label stays on its line and
  // fades when the pairing changes (the ratio glides).
  const fv = f.map((k) => Number(k.split("#")[0]));
  const pair = (step) => fv.map((v) => `${Math.round(v / g.fAxis.step) * step}@${v}`);
  return { f, w: pair(g.wAxis.step), p: g.pAxis ? pair(g.pAxis.step) : [], t: upTo(g.tAxis.ticks, g.tMax + (g.off || 0)) };
}

// The frame as elements: [{tag, layer, attrs, text, o}], layer "frame" (grid and
// labels), "marks" (the time ticks up from the plot's 0 line) or "marksLow"
// (up from the pump band's baseline, only with a band); ``o`` the opacity.
// ``shown``: {f, w, p, t} = [{v, o}] per axis (the card's tick state; all at 1
// for a static chart). No units except the time labels' "s".
function axesFrameItems(g, fmt, shown) {
  const items = [];
  const pad = g.pad;
  const line = (layer, attrs, o) => items.push({ tag: "line", layer, attrs, o });
  const text = (attrs, label, o) =>
    items.push({ tag: "text", layer: "frame", attrs: { "font-size": 11, fill: "var(--secondary-text-color)", ...attrs }, text: label, o });
  // Grid + left (flow) axis
  // (One number of decimals for the whole axis: "0.0 0.5 1.0", "0 5 10".)
  for (const { v: key, o } of shown.f) {
    const [f, fDec] = String(key).split("#").map(Number);
    const y = g.yF(f);
    line("frame", { x1: pad.left, x2: pad.left + g.plotW, y1: y, y2: y, stroke: "var(--divider-color)", "stroke-width": 1 }, o);
    text({ x: pad.left - 6, y: y + 4, "text-anchor": "end" }, fmt(f, fDec), o);
  }
  // Right (weight) axis on the flow grid: the label k * wStep at the flow grid line k * fStep.
  for (const { v: key, o } of shown.w) {
    const [w, f] = key.split("@").map(Number);
    text({ x: pad.left + g.plotW + 6, y: g.yF(f) + 4, "text-anchor": "start", "data-role": "weight-tick", "data-v": w }, fmt(w, 0), o);
  }
  // Pressure axis (only with pressure data), the same way, in the pressure colour right of the weight labels.
  for (const { v: key, o } of shown.p) {
    const [v, f] = key.split("@").map(Number);
    text({ x: pad.left + g.plotW + 36, y: g.yF(f) + 4, "text-anchor": "start", fill: PRESSURE_TEXT_COLOR, "data-role": "pressure-tick" }, fmt(v, 0), o);
  }
  // Time axis: the label and a short mark pointing up from the plot's 0 line
  // (TIME_MARK_LEN), one per tick at the label's x; a second set pointing up from
  // the pump band's baseline, with a band. crispEdges keeps the 1 px mark sharp.
  const markY = pad.top + g.plotH;
  const lowY = g.bandShown ? pad.top + g.plotH + g.band - 2 : null;
  const mark = (layer, y, role, t, x, o) =>
    line(layer, { x1: x, x2: x, y1: y - TIME_MARK_LEN, y2: y, stroke: "var(--divider-color)", "stroke-width": 1, "shape-rendering": "crispEdges", "data-role": role, "data-v": t }, o);
  for (const { v: t, o } of shown.t) {
    // (The ticks are on the shown clock, ``g.x`` takes stored times: see _clockOff.)
    const x = g.x(t - (g.off || 0));
    mark("marks", markY, "time-mark", t, x, o);
    if (lowY != null) mark("marksLow", lowY, "time-mark-low", t, x, o);
    text({ x, y: g.chartH - 6, "text-anchor": "middle", "data-role": "time-tick", "data-v": t }, timeLabel(t), o);
  }
  return items;
}

// The frame items as markup (a static chart: all at full opacity), by layer.
function axesFrameMarkup(g, fmt) {
  const w = axesWanted(g);
  const all = (list) => list.map((v) => ({ v, o: 1 }));
  const out = { frame: "", marks: "", marksLow: "" };
  for (const it of axesFrameItems(g, fmt, { f: all(w.f), w: all(w.w), p: all(w.p), t: all(w.t) })) {
    const attrs = Object.entries(it.attrs).map(([k, v]) => `${k}="${typeof v === "number" ? Math.round(v * 100) / 100 : v}"`).join(" ");
    out[it.layer] += it.tag === "text" ? `<text ${attrs}>${it.text}</text>` : `<line ${attrs}/>`;
  }
  return out;
}

// Smooth path through the points without overshoot (monotone cubic,
// Fritsch-Carlson tangents, as d3.curveMonotoneX): peaks stay where the
// data has them, flow never dips below zero between samples.
function monotonePath(xy) {
  const n = xy.length;
  const f = (v) => v.toFixed(1);
  if (n < 3) return xy.map((p, i) => `${i ? "L" : "M"}${f(p[0])},${f(p[1])}`).join("");
  const dx = [];
  const m = [];
  for (let i = 0; i < n - 1; i++) {
    dx.push(xy[i + 1][0] - xy[i][0]);
    m.push(dx[i] > 0 ? (xy[i + 1][1] - xy[i][1]) / dx[i] : 0);
  }
  const tan = new Array(n);
  tan[0] = m[0];
  tan[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) {
    if (m[i - 1] * m[i] <= 0 || dx[i - 1] <= 0 || dx[i] <= 0) tan[i] = 0;
    else
      tan[i] =
        (3 * (dx[i - 1] + dx[i])) /
        ((2 * dx[i] + dx[i - 1]) / m[i - 1] + (dx[i] + 2 * dx[i - 1]) / m[i]);
  }
  let d = `M${f(xy[0][0])},${f(xy[0][1])}`;
  for (let i = 0; i < n - 1; i++) {
    const [x0, y0] = xy[i];
    const [x1, y1] = xy[i + 1];
    if (dx[i] <= 0) {
      d += `L${f(x1)},${f(y1)}`;
      continue;
    }
    const h = dx[i] / 3;
    d += `C${f(x0 + h)},${f(y0 + tan[i] * h)},${f(x1 - h)},${f(y1 - tan[i + 1] * h)},${f(x1)},${f(y1)}`;
  }
  return d;
}

// Weight that only rises: a drop (machine vibration, the load cell springing
// back after a jump) is ignored, the last maximum is held. Causal, so a
// point once drawn never changes when later points arrive.
function monotone(values) {
  const out = [];
  let max = -Infinity;
  for (const v of values) {
    if (v > max) max = v;
    out.push(max);
  }
  return out;
}

// Flow at each point: least-squares slope of the weight over the points in
// [t - window, t] (only earlier points: the live curve is never revised). >= FLOW_MIN_POINTS points or 0;
// never negative; 0 before the flow starts (FLOW_START_DELTA).
function smoothedFlow(times, weights, window) {
  const n = times.length;
  const out = new Array(n).fill(0);
  if (!n) return out;
  let first = n;
  for (let i = 0; i < n; i++) {
    if (weights[i] > weights[0] + FLOW_START_DELTA) {
      first = i;
      break;
    }
  }
  let lo = 0;
  for (let i = 0; i < n; i++) {
    const t = times[i];
    while (lo < i && times[lo] < t - window - 1e-9) lo++;
    const hi = i;
    const count = hi - lo + 1;
    if (i < first || count < FLOW_MIN_POINTS) continue;
    let st = 0;
    let sw = 0;
    for (let j = lo; j <= hi; j++) {
      st += times[j];
      sw += weights[j];
    }
    const mt = st / count;
    const mw = sw / count;
    let num = 0;
    let den = 0;
    for (let j = lo; j <= hi; j++) {
      const d = times[j] - mt;
      num += d * (weights[j] - mw);
      den += d * d;
    }
    out[i] = den > 0 ? Math.max(0, num / den) : 0;
  }
  return out;
}

// Replace single outlier frames by the median of their neighbourhood. The
// window is symmetric (shrunk at the edges), so a steady rise is left alone.
function despike(values, k = TREND_SPIKE_K, limit = TREND_SPIKE_G) {
  const n = values.length;
  return values.map((v, i) => {
    const kk = Math.min(k, i, n - 1 - i);
    if (kk < 1) return v;
    const win = values.slice(i - kk, i + kk + 1).sort((a, b) => a - b);
    const m = win.length % 2 ? win[(win.length - 1) / 2] : (win[win.length / 2 - 1] + win[win.length / 2]) / 2;
    return Math.abs(v - m) > limit ? m : v;
  });
}

// Least-squares non-decreasing fit (pool adjacent violators).
function isotonic(values) {
  const blocks = []; // [mean, count]
  for (const v of values) {
    blocks.push([v, 1]);
    while (blocks.length > 1 && blocks[blocks.length - 2][0] > blocks[blocks.length - 1][0]) {
      const [m2, n2] = blocks.pop();
      const b = blocks[blocks.length - 1];
      b[0] = (b[0] * b[1] + m2 * n2) / (b[1] + n2);
      b[1] += n2;
    }
  }
  const out = [];
  for (const [m, n] of blocks) for (let i = 0; i < n; i++) out.push(m);
  return out;
}

// Smoothed flow of a stored brew: [[t, flow], ...] from the first drop to
// `end` (the stored duration; all points without one). Centred Gaussian
// local linear slope of the despiked, isotonic weight; never negative.
function trendFlow(points, end, sigma = TREND_SIGMA) {
  const upTo = end ? points.filter((p) => p[0] <= end + 1e-9) : points;
  if (upTo.length < FLOW_MIN_POINTS) return [];
  const all = isotonic(despike(upTo.map((p) => p[1])));
  const first = all.findIndex((w) => w > all[0] + FLOW_START_DELTA);
  if (first < 0 || upTo.length - first < FLOW_MIN_POINTS) return [];
  const times = upTo.slice(first).map((p) => p[0]);
  const weights = all.slice(first);
  const reach = 3 * sigma;
  return times.map((t0) => {
    let sk = 0;
    let sd = 0;
    let swt = 0;
    for (let j = 0; j < times.length; j++) {
      const d = times[j] - t0;
      if (Math.abs(d) > reach) continue;
      const k = Math.exp(-0.5 * (d / sigma) ** 2);
      sk += k;
      sd += k * d;
      swt += k * weights[j];
    }
    const md = sd / sk;
    const mw = swt / sk;
    let num = 0;
    let den = 0;
    for (let j = 0; j < times.length; j++) {
      const d = times[j] - t0;
      if (Math.abs(d) > reach) continue;
      const k = Math.exp(-0.5 * (d / sigma) ** 2);
      num += k * (d - md) * (weights[j] - mw);
      den += k * (d - md) ** 2;
    }
    return [t0, den > 0 ? Math.max(0, num / den) : 0];
  });
}

// Smoothed point at time t (same timestamps as the raw points); none after
// the line's end.
function trendAt(trend, t) {
  if (!trend || !trend.length || t > trend[trend.length - 1][0] + 1e-9) return null;
  let best = trend[0];
  for (const p of trend) if (Math.abs(p[0] - t) < Math.abs(best[0] - t)) best = p;
  return best;
}

// Points as drawn: [t, monotone weight, flow from weight]; the raw points
// unchanged for smoothing 0.
function displayProfile(points, smoothing) {
  if (!smoothing || !points.length) return points;
  const times = points.map((p) => p[0]);
  const weights = monotone(points.map((p) => p[1]));
  const flow = smoothedFlow(times, weights, smoothing);
  return points.map((p, i) => [p[0], weights[i], flow[i]]);
}

// The displayed points of a growing live curve, one point at a time: the
// same values displayProfile gives for the whole array (the smoothing only
// looks back, so a point never changes once it is computed), without
// recomputing the whole array at every message. ``sync`` takes the live
// points array (append only; ``reset`` after anything else) and, optionally,
// one provisional point after them, which is shown but not kept.
class LiveDisplay {
  constructor(smoothing) {
    this.smoothing = smoothing;
    this.reset();
  }

  reset() {
    this.out = [];
    this.times = [];
    this.weights = []; // the monotone weights
    this.n = 0; // points taken from the source
    this.first = -1; // index where the flow starts (-1: not yet)
    this.lo = 0;
  }

  // The flow at index i of (times, weights) as smoothedFlow gives it.
  _flowAt(i, times, weights, first, lo) {
    const t = times[i];
    const window = this.smoothing;
    while (lo < i && times[lo] < t - window - 1e-9) lo++;
    const count = i - lo + 1;
    if (i < first || count < FLOW_MIN_POINTS) return { flow: 0, lo };
    let st = 0;
    let sw = 0;
    for (let j = lo; j <= i; j++) {
      st += times[j];
      sw += weights[j];
    }
    const mt = st / count;
    const mw = sw / count;
    let num = 0;
    let den = 0;
    for (let j = lo; j <= i; j++) {
      const d = times[j] - mt;
      num += d * (weights[j] - mw);
      den += d * d;
    }
    return { flow: den > 0 ? Math.max(0, num / den) : 0, lo };
  }

  // The point after the last taken one, computed; ``keep`` false: not stored.
  _next(p, keep) {
    const i = this.n;
    const prevMax = i ? this.weights[i - 1] : -Infinity;
    const w = p[1] > prevMax ? p[1] : prevMax;
    this.times[i] = p[0];
    this.weights[i] = w;
    let first = this.first;
    if (first < 0 && i > 0 && w > this.weights[0] + FLOW_START_DELTA) first = i;
    const { flow, lo } = this._flowAt(i, this.times, this.weights, first < 0 ? Infinity : first, this.lo);
    const out = [p[0], w, flow];
    if (keep) {
      this.first = first;
      this.lo = lo;
      this.out.push(out);
      this.n = i + 1;
    } else {
      this.times.length = i;
      this.weights.length = i;
    }
    return out;
  }

  // The displayed array for ``points`` (+ ``extra``): the array itself with
  // smoothing 0 (as displayProfile), else the incrementally built one. The
  // provisional point is the last element of a copy, never part of ``out``.
  sync(points, extra) {
    if (!this.smoothing) {
      return extra ? points.concat([extra]) : points;
    }
    if (points.length < this.n) this.reset();
    while (this.n < points.length) this._next(points[this.n], true);
    return extra ? this.out.concat([this._next(extra, false)]) : this.out;
  }
}

// flow_smoothing option: absent -> default, else seconds 0..max.
function parseFlowSmoothing(value) {
  if (value === undefined || value === null || value === "") return FLOW_SMOOTHING_DEFAULT;
  const v = typeof value === "string" && /^\s*\d+(\.\d+)?\s*$/.test(value) ? Number(value) : value;
  if (typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= FLOW_SMOOTHING_MAX) return v;
  throw new Error(
    `flow_smoothing must be a number of seconds from 0 to ${FLOW_SMOOTHING_MAX} (0 = the scale's raw flow), got ${JSON.stringify(value)}`
  );
}

// ---- the replay's ghost and its end, one path for the espresso and the pour-over chart
// The stored curves under a replay: a group dimmed to MOTION.GHOST (from full opacity when they
// come from the stored view, a glide of the dimming).
function dimGhost(g, motion, fromStored) {
  g.style.opacity = String(MOTION.GHOST);
  if (motion && fromStored) animateM(g, [{ opacity: 1 }, { opacity: MOTION.GHOST }], { duration: MOTION.ENTER_MS, easing: MOTION.EASE_ENTER });
}

// The replay's end: the stored curves rise from the ghost's opacity ``o0`` (after ``delay``: the scales
// glide first, a curve is never drawn at a scale it does not keep), the replay's own lines
// (``exit``, copies clipped where they were) stay a beat above them, then fade.
function replayEnd(host, curves, exit, o0, delay = 0) {
  for (const n of curves) animateM(n, [{ opacity: o0 }, { opacity: 1 }], { duration: MOTION.ENTER_MS, delay, easing: MOTION.EASE_ENTER, fill: "backwards" });
  host.appendChild(exit);
  const a = animateM(exit, [{ opacity: 1 }, { opacity: 0 }], { duration: MOTION.EXIT_MS, delay: MOTION.ENTER_MS + delay, easing: MOTION.EASE_EXIT, fill: "forwards" });
  if (a) a.onfinish = a.oncancel = () => exit.remove();
  else exit.remove();
}

// ------------------------------------------------ pour-over guidance chart
// (1.1.0, T3c, D95-D101). Pure functions: the card turns a live_pour state or
// a stored pour-over brew into a spec and draws the SVG as markup. Colours are
// theme tokens only.

const POUR_PAD = { left: 44, right: 48, top: 22, bottom: 26 };
const POUR_FLOW_ACTIVE = 0.5; // g/s: water is being poured
const POUR_FLOW_MIN = 3; // g/s: the smallest pace range the pour-over chart draws
const POUR_END_QUIET = 1.0; // s without flow in the last pour: the pouring has ended (like the integration)
const POUR_END_TOLERANCE = 3.0; // g under the final target that still counts as reached

const finiteNum = (v) => typeof v === "number" && Number.isFinite(v);

// [min, max] of a pour's target pace; null unless both ends are set (a
// one-sided pace has no middle: its ramp is drawn evenly, with no band).
function pourBandOf(min, max) {
  return finiteNum(min) && finiteNum(max) && max >= min && max > 0 ? [min, max] : null;
}

// Target ramps: from each pour's start the target rises with the middle of
// its band up to the pour's target, then stays; without a band it rises
// evenly until the next start (the last: until the target time begins). A
// target too high for the pace stops at what the pace reaches by then, and
// the next pour continues from there. {pts: polyline [t, g], ends: per pour
// {t, w, reached}, rampEnd: per pour the end time of its rise}.
function pourRamps(steps, zeitStart) {
  const pts = [[0, 0]];
  const ends = [];
  const rampEnd = [];
  let w = 0;
  steps.forEach((st, i) => {
    const t0 = st.start;
    const next = i + 1 < steps.length ? steps[i + 1].start : finiteNum(zeitStart) ? zeitStart : t0 + 60;
    const tn = Math.max(next, t0);
    let tr;
    let tgt;
    if (st.band) {
      const rate = (st.band[0] + st.band[1]) / 2;
      const need = Math.max(0, (st.target - w) / rate);
      if (t0 + need <= tn) {
        tr = t0 + need;
        tgt = st.target;
      } else {
        tr = tn;
        tgt = w + rate * (tn - t0);
      }
    } else {
      tr = tn;
      tgt = st.target;
    }
    if (pts[pts.length - 1][0] < t0) pts.push([t0, w]);
    pts.push([tr, tgt]);
    ends.push({ t: tr, w: tgt, reached: tgt >= st.target - 1e-6 });
    rampEnd.push(tr);
    w = tgt;
    if (tr < tn) pts.push([tn, tgt]);
  });
  return { pts, ends, rampEnd };
}

// The target (g) of the ramps at time t.
function pourTargetAt(ramps, t) {
  const p = ramps.pts;
  if (t <= p[0][0]) return p[0][1];
  for (let i = 0; i < p.length - 1; i++) {
    const a = p[i][0];
    const b = p[i + 1][0];
    if (t >= a && t <= b) return b === a ? p[i + 1][1] : p[i][1] + ((p[i + 1][1] - p[i][1]) * (t - a)) / (b - a);
  }
  return p[p.length - 1][1];
}

// The pour that holds at time t (by start times), 0-based.
function pourStepAt(steps, t) {
  let k = 0;
  steps.forEach((s, i) => {
    if (t >= s.start) k = i;
  });
  return k;
}

// The final target (g) of a plan.
function pourTotal(steps) {
  return steps.length ? steps[steps.length - 1].target : null;
}

// The pour-over chart's scales, by the rules of the espresso chart: the flow
// grid (axis(), n intervals), the weight on it (sharedWeightAxis) and the time
// axis in exact whole seconds (timeTicks, at most as many labels as fit
// ``plotW``, the range ending on a label). Time reaches the end of the target
// time + 10 %, weight the final target, pace the highest band; they widen only
// for what does not fit (a long brew, a faster pace than planned).
function pourAxes(spec, plotW = 400) {
  const steps = spec.steps;
  const pts = spec.pts || [];
  const last = steps.length ? steps[steps.length - 1] : { start: 0, target: 0 };
  let tNeed = spec.zeit ? spec.zeit[1] * 1.1 : last.start + 60;
  if (spec.mode === "history" && finiteNum(spec.end)) tNeed = Math.max(tNeed, spec.end * 1.05);
  if (spec.mode === "live" && spec.now) tNeed = Math.max(tNeed, spec.now[0] + 5);
  let wPeak = last.target;
  let fPeak = 0;
  for (const s of steps) if (s.band && s.band[1] > fPeak) fPeak = s.band[1];
  for (const p of pts) {
    if (p[0] > tNeed) tNeed = p[0] * 1.02;
    if (p[1] > wPeak) wPeak = p[1];
    if (p[2] > fPeak) fPeak = p[2];
  }
  // (The curve that is drawn counts too: its points may run ahead of the spec's.)
  if (spec.curve && spec.curve.pts && spec.curve.pts !== pts) for (const p of spec.curve.pts) {
    if (p[1] > wPeak) wPeak = p[1];
    if (p[2] > fPeak) fPeak = p[2];
  }
  const tAxis = timeTicks(tNeed, timeBudget(plotW, tNeed), true);
  const { fAxis, wAxis } = sharedGrid(fPeak, POUR_FLOW_MIN, wPeak, null);
  // The countdown (live, before 0:00) is an empty phase: the time axis then
  // starts at minus its length.
  const tMin = spec.pre > 0 ? -spec.pre : 0;
  return { tMin, tMax: tAxis.max, tAxis, fAxis, wAxis, fMax: fAxis.max, wMax: wAxis.max };
}

// The pour-over chart's target geometry (no motion) for a chart of W x H: the
// scales, ticks and sizes in the shape the espresso chart's _geometryRaw has,
// so that the card glides it with the same code (_glideGeometry).
function pourGeometryRaw(spec, W, H) {
  // (Every pour has its number, so the strip of the names is there with any plan.)
  const P = spec.steps.length ? padWithStrip(POUR_PAD) : POUR_PAD;
  const plotW = Math.max(10, W - P.left - P.right);
  const a = pourAxes(spec, plotW);
  return {
    mode: "pour",
    kind: "pour",
    pad: P,
    width: W,
    chartH: H,
    padRight: P.right,
    band: 0,
    pts: [],
    pAxis: null,
    tAxis: a.tAxis,
    fAxis: a.fAxis,
    wAxis: a.wAxis,
    tMin: a.tMin,
    tMax: a.tMax,
    fMax: a.fMax,
    wMax: a.wMax,
    plotW,
    plotH: Math.max(10, H - P.top - P.bottom),
  };
}

// A raw geometry's scales as functions (the static chart; the card's gliding
// geometry has its own, _glideGeometry). ``over``: ranges drawn instead of the
// target ones while an axis glides ({tMin, tMax, fMax, wMax}).
function pourScales(raw, over) {
  const g = { ...raw, ...(over || {}), bandShown: false };
  const { x, yF, yW } = chartScales({ pad: g.pad, plotW: g.plotW, plotH: g.plotH, tMin: g.tMin, tMax: g.tMax, fMax: g.fMax, wRatio: g.fMax / g.wMax });
  g.x = x;
  g.yF = yF;
  g.yW = yW;
  return g;
}

// The pour-over curve as the backend keeps it: one point per step (0.5 s),
// thinned past 800 points with the step doubling.
const POUR_PROFILE_STEP = 0.5;
const POUR_PROFILE_RUN_POINTS = 800;

// The step a profile was thinned to (0.5 s times a power of two), from its
// typical spacing.
function pourStepOf(profile) {
  const gaps = [];
  for (let i = 1; i < (profile || []).length; i++) {
    const g = Number(profile[i][0]) - Number(profile[i - 1][0]);
    if (Number.isFinite(g) && g > 0) gaps.push(g);
  }
  if (gaps.length < 2) return POUR_PROFILE_STEP;
  gaps.sort((a, b) => a - b);
  const med = gaps[Math.floor(gaps.length / 2)];
  return POUR_PROFILE_STEP * Math.pow(2, Math.max(0, Math.round(Math.log2(med / POUR_PROFILE_STEP))));
}

const mmssOf = (sec) => {
  const n = Math.max(0, Math.round(Number(sec) || 0));
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
};

// An element's attributes as markup; the same lists make the DOM elements of
// the persistent chart (``d: null`` marks where the path data goes).
const attrStr = (attrs) => Object.entries(attrs).map(([k, v]) => `${k}="${v}"`).join(" ");
const POUR_PATHS = {
  area: { d: null, fill: "var(--primary-color)", "fill-opacity": "0.12", stroke: "none" },
  ramp: { "data-role": "ramp", d: null, fill: "none", stroke: "var(--primary-text-color)", "stroke-opacity": "0.85", "stroke-width": "1.5", "stroke-dasharray": "7 3", "stroke-linejoin": "round" },
  flow: { d: null, fill: "none", stroke: "var(--primary-color)", "stroke-width": "1.5", "stroke-linejoin": "round", "stroke-linecap": "round" },
  weight: { "data-role": "weight", d: null, fill: "none", stroke: "var(--primary-text-color)", "stroke-width": "3", "stroke-linejoin": "round", "stroke-linecap": "round" },
};
const pourPathEl = (name, d) => `<path ${attrStr({ ...POUR_PATHS[name], d })}/>`;
const POUR_HALO = "paint-order:stroke;stroke:var(--card-background-color, var(--ha-card-background));stroke-width:4px;stroke-linejoin:round";

// ------------------------------------------------ phase marks (1.4.4)
// One block for both brew methods: a dashed line at every boundary (from the
// names' strip to the pump band's baseline) and a name in that strip, just
// behind the boundary. The strip lies above the plot's top grid line and takes
// its height from the plot (1.7.0b6), so no curve can run through a name. An espresso chart names the profile's phases, a
// pour-over chart numbers its pours. The running one (live and replay) is
// bold in the primary text colour with a dot in the flow colour; the others
// are secondary text, weight 500. Colours are theme tokens only.
const PHASE_FONT = 11.5;
const PHASE_CHAR_W = 0.6; // x font size: a mean character width, estimated (the cut errs on the safe side)
const PHASE_PAD_X = 6; // px between a boundary and its name
const PHASE_GAP = 4; // px that stay free before the next boundary
const PHASE_DOT_R = 3;
const PHASE_DOT_ROOM = 10; // px after a running name: the gap and the dot
const PHASE_STRIP = 16; // px above the plot's top that the names stand in
const PHASE_NAME_UP = 7; // px from a name's baseline to the plot's top
const PHASE_MEASURE_MIN = 8; // px of room under which no name is tried

// A chart's paddings with the names' strip above its plot.
const padWithStrip = (pad) => ({ ...pad, top: pad.top + PHASE_STRIP, strip: PHASE_STRIP });

// A name cut to ``room`` px with an ellipsis; "" when not even one character
// and the ellipsis fit.
function phaseFit(label, room, size = PHASE_FONT) {
  const chars = Array.from(String(label));
  const fit = Math.floor(room / (size * PHASE_CHAR_W));
  if (chars.length <= fit) return chars.join("");
  if (fit < 2) return "";
  const cut = chars.slice(0, fit - 1).join("").trimEnd();
  return cut ? `${cut}…` : "";
}

// The marks of a list of phase changes [[t, index, name, reason], ...] (the
// stored brew's throttle.phases, a live or replayed run's begun ones): the
// named entries (one without a name is the end of the run); [] unless there
// are two or more phases. ``running``: live or replay, the last named entry
// is the running phase unless the run has ended. ``count``: the number of
// phases of the profile where it is known (the live stream's
// ``profile_phase_count``, a replay's stored list): a profile of two or more
// phases shows its first phase from the start; without it the named entries
// themselves are the count. [{t, label, run}].
function phaseMarksOf(entries, running, count) {
  if (!Array.isArray(entries)) return [];
  const rows = entries.filter((e) => Array.isArray(e) && finiteNum(e[0])).sort((a, b) => a[0] - b[0]);
  const named = rows.filter((e) => typeof e[2] === "string" && e[2].trim() !== "");
  if (!named.length || Math.max(named.length, finiteNum(count) ? count : 0) < 2) return [];
  const last = rows[rows.length - 1];
  const open = !!running && last === named[named.length - 1];
  return named.map((e, i) => ({ t: e[0], label: e[2].trim(), run: open && i === named.length - 1 }));
}

// The markup of marks [{t, label, run}] on geometry ``g`` ({x, pad, plotW,
// plotH, band, tMin}): {lines, names}. The lines go under the curves, the
// names (with the card's halo) over them. No line at the axis (the first
// phase starts there); a name that does not fit its phase (up to the next
// boundary, the last up to the plot's end) is cut with an ellipsis, or left
// out - its line stays.
function phaseMarkParts(g, marks, n1 = (v) => Number(v).toFixed(1), measure = false) {
  const P = g.pad;
  const left = P.left;
  const right = P.left + g.plotW;
  // (While the strip still glides open or shut, names and line ends stand at its final place.)
  const y1 = P.top - (P.strip || 0);
  const ty = y1 + PHASE_STRIP - PHASE_NAME_UP;
  const y2 = P.top + g.plotH + (g.band ? g.band - 2 : 0);
  const tMin = g.tMin == null ? 0 : g.tMin;
  const xs = marks.map((m) => g.x(m.t));
  let lines = "";
  let names = "";
  marks.forEach((m, i) => {
    const x = xs[i];
    if (m.t > tMin + 1e-9 && x <= right + 0.5) {
      lines += `<line data-role="phase-line" data-phase="${i}" x1="${n1(x)}" x2="${n1(x)}" y1="${n1(y1)}" y2="${n1(y2)}" stroke="var(--primary-text-color)" stroke-opacity="0.32" stroke-width="1" stroke-dasharray="3 3"/>`;
    }
    const tx = Math.max(x, left) + PHASE_PAD_X;
    const end = i + 1 < marks.length ? Math.min(xs[i + 1], right) : right;
    const room = end - tx - PHASE_GAP - (m.run ? PHASE_DOT_ROOM : 0);
    const label = phaseFit(m.label, room);
    // (``measure``: a chart in the page cuts the name by the drawn text afterwards, fitPhaseNames: the estimate is the start.)
    if (!label && !(measure && room >= PHASE_MEASURE_MIN)) return;
    names += `<text data-role="phase-name" data-phase="${i}"${m.run ? ' data-run="1"' : ""} data-full="${escapeHtml(m.label)}" data-room="${n1(room)}" x="${n1(tx)}" y="${n1(ty)}" text-anchor="start" font-size="${PHASE_FONT}" font-weight="${m.run ? 600 : 500}" fill="${m.run ? "var(--primary-text-color)" : "var(--secondary-text-color)"}" style="${POUR_HALO}">${escapeHtml(label)}</text>`;
    if (m.run) {
      // The dot follows the name (its place is refitted to the drawn text, fitPhaseDots).
      names += `<circle data-role="phase-dot" cx="${n1(tx + Array.from(label).length * PHASE_FONT * PHASE_CHAR_W * 0.9 + 7)}" cy="${n1(ty - 4)}" r="${PHASE_DOT_R}" fill="${FLOW_COLOR}"/>`;
    }
  });
  return { lines, names };
}

// The names as drawn (1.4.4): each is cut by its measured width, not the
// estimate - the longest text that fits its room, else the "…" form, else
// none (its line stays). Without a layout engine, or while the chart is not
// shown, the estimate stays (an empty one goes). Then the running name's dot.
function fitPhaseNames(node) {
  if (!node || typeof node.querySelectorAll !== "function") return;
  for (const t of Array.from(node.querySelectorAll('[data-role="phase-name"][data-full]'))) {
    const full = t.getAttribute("data-full");
    const room = Number(t.getAttribute("data-room"));
    const est = t.textContent;
    let pick = est;
    if (typeof t.getComputedTextLength === "function") {
      const len = (txt) => {
        t.textContent = txt;
        return t.getComputedTextLength();
      };
      if (len(full) > 0) {
        if (len(full) <= room) pick = full;
        else {
          const chars = Array.from(full);
          let lo = 1;
          let hi = chars.length - 1;
          pick = "";
          while (lo <= hi) {
            const mid = (lo + hi) >> 1;
            const cut = chars.slice(0, mid).join("").trimEnd();
            if (cut && len(`${cut}…`) <= room) {
              pick = `${cut}…`;
              lo = mid + 1;
            } else hi = mid - 1;
          }
        }
      }
    }
    if (pick) t.textContent = pick;
    else {
      const dot = t.hasAttribute("data-run") ? node.querySelector('[data-role="phase-dot"]') : null;
      if (dot) dot.remove();
      t.remove();
    }
  }
  fitPhaseDots(node);
}

// The running name's dot goes to the end of the text as drawn (the markup
// estimates it). A text that cannot be measured keeps the estimate.
function fitPhaseDots(node) {
  if (!node || typeof node.querySelector !== "function") return;
  const text = node.querySelector('[data-role="phase-name"][data-run]');
  const dot = node.querySelector('[data-role="phase-dot"]');
  if (!text || !dot || typeof text.getComputedTextLength !== "function") return;
  const w = text.getComputedTextLength();
  if (!(w > 0)) return;
  dot.setAttribute("cx", (parseFloat(text.getAttribute("x")) + w + 7).toFixed(1));
}
// The "now" marker's own elements (the line stands at the running clock, the
// two markers on the curve's end).
const POUR_NOW = {
  line: { "data-role": "now", stroke: "var(--primary-text-color)", "stroke-width": "2", opacity: "0.85" },
  wDot: { r: "4.5", fill: "var(--primary-text-color)" },
  fDot: { r: "4", fill: "var(--primary-color)", stroke: "var(--card-background-color, var(--ha-card-background))", "stroke-width": "2" },
};

// The hatching of a pace band: the lines x + y = 8 k at 45 degrees (one every 8 px, the same phase in every band), cut to the
// band's rectangle by arithmetic. The stroke is 0.75 px: the old pattern tile cut its 1.5 px line in half, and the band
// keeps that weight.
function hatchPath(pour, x0, y0, w, h, n1) {
  const STEP = 8;
  let d = "";
  for (let k = Math.ceil((x0 + y0) / STEP); k * STEP <= x0 + w + y0 + h; k++) {
    const c = k * STEP;
    const xa = Math.max(x0, c - (y0 + h));
    const xb = Math.min(x0 + w, c - y0);
    if (xb - xa < 0.05) continue;
    d += `M${n1(xa)} ${n1(c - xa)}L${n1(xb)} ${n1(c - xb)}`;
  }
  return d ? `<path data-role="band-hatch" data-pour="${pour}" d="${d}" fill="none" stroke="var(--primary-color)" stroke-opacity="0.5" stroke-width="0.75"/>` : "";
}

// The pour-over chart in parts: the frame (axes, grid), the fixed part of the
// plot (countdown, target time, bands, pour marks), the data of the curves,
// the target labels and the end mark as markup, and a function for the "now"
// marker. pourChartSvg puts them together; the card's persistent chart
// (PourChart) writes each part only when it changed. ``axes``
// ({target, ax, glide}) is for a caller that already has the ranges.
function pourChartParts(spec, W, H, labels, fmt, geo) {
  // ``geo``: the geometry as drawn (the card's gliding one); without it the target
  // geometry, with ``spec.axes`` (the ranges drawn while an axis still glides:
  // {tMin, tMax, wMax, fMax}) instead of the target ones.
  const g = geo || pourScales(pourGeometryRaw(spec, W, H), spec.axes);
  const glide = geo ? !!geo.moving : !!spec.axes;
  const ax = g;
  const P = g.pad;
  const plotW = g.plotW;
  const plotH = g.plotH;
  const x = g.x;
  const yF = g.yF;
  const yW = g.yW;
  const base = P.top + plotH;
  const n1 = (v) => Number(v).toFixed(1);
  const mode = spec.mode;
  const halo = `style="${POUR_HALO}"`;
  const text = (X, Y, anchor, label, size, fill, weight, extra) =>
    `<text x="${n1(X)}" y="${n1(Y)}" text-anchor="${anchor}" font-size="${size || 11}" fill="${fill || "var(--secondary-text-color)"}"${weight ? ` font-weight="${weight}"` : ""}${extra ? ` ${extra}` : ""}>${label}</text>`;
  const head = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${labels.aria}">`;
  // The pace bands' hatching is drawn as plain diagonal lines (hatchPath), not as a pattern: a pattern tile is rasterised
  // a little differently from one draw to the next by WebKit.
  const hatch = "";
  const clip = `<clipPath id="pv-clip"><rect x="${P.left - 2}" y="0" width="${plotW + 4}" height="${H}"/></clipPath>`;
  const defs = `<defs>${glide ? clip : ""}${hatch}</defs>`;
  const defsAll = clip + hatch;
  // The frame: the grid, the value labels and the time axis as the espresso chart draws them (axesFrameItems); the time ticks apart (they sit above the fill).
  const fr = axesFrameMarkup(g, fmt);
  const marks = fr.marks;
  const frame = fr.frame;
  let s = "";
  // Countdown (live, before 0:00): an empty phase, tinted from the Theme's
  // text colour, with the seconds left beside it (the zone itself is narrow:
  // its width follows the axis, 5 s of a brew's minutes).
  if (mode === "live" && spec.pre > 0) {
    s += `<rect data-role="countdown" x="${n1(x(-spec.pre))}" y="${P.top}" width="${n1(x(0) - x(-spec.pre))}" height="${n1(plotH)}" fill="color-mix(in srgb, var(--primary-text-color) 14%, transparent)"/>`;
    if (finiteNum(spec.preLeft)) {
      // Under the first pour's number, above its pace band.
      s += text(x(0) + 10, P.top + 44, "start", `${fmt(Math.max(0, Math.ceil(spec.preLeft - 1e-6)), 0)} s`, 26, "var(--primary-text-color)", 700, `data-role="countdown-left" ${halo}`);
    }
  }
  // Target time: a tinted zone, begin and end marked, named.
  if (spec.zeit) {
    const [z0, z1] = spec.zeit;
    s += `<rect data-role="zone" x="${n1(x(z0))}" y="${P.top}" width="${n1(x(z1) - x(z0))}" height="${n1(plotH)}" fill="var(--accent-color, var(--primary-color))" fill-opacity="0.14"/>`;
    for (const z of [z0, z1]) {
      s += `<line x1="${n1(x(z))}" x2="${n1(x(z))}" y1="${P.top}" y2="${n1(base)}" stroke="var(--accent-color, var(--primary-color))" stroke-width="1.5" stroke-dasharray="6 3"/>`;
    }
    // On a narrow card the name sits low inside the zone, clear of the pour numbers and the curves.
    const narrow = W < 480;
    // Very narrow: only the range, in the strip above the plot (the pour
    // numbers sit left of it, the target weights below).
    const tiny = W < 300;
    const zText = tiny ? `${mmssOf(z0)}–${mmssOf(z1)}` : `${labels.zone} ${mmssOf(z0)}–${mmssOf(z1)}`;
    // A long run squeezes the pours to the left: the name then goes right of the zone, not over the pour numbers.
    const lastX = spec.steps.length ? x(spec.steps[spec.steps.length - 1].start) : P.left;
    const right = !tiny && !narrow && x(z1) - zText.length * 6.5 < lastX + 16;
    const above = P.top - 6 - (P.strip || 0); // the row above the pour numbers' strip
    s += text(tiny ? P.left + plotW : right ? x(z1) + 4 : narrow ? x(z1) - 4 : x(z1), tiny ? above : narrow ? base - 22 : above, right ? "start" : "end", zText, tiny ? 11 : 12, "var(--primary-text-color)", 600, `data-role="zone-label"${narrow && !tiny ? ` ${halo}` : ""}`);
  }
  const ramps = pourRamps(spec.steps, spec.zeit ? spec.zeit[0] : null);
  // Target pace band, hatched, only over the duration of the pour's ramp: all
  // pours when nothing runs (ready, history), else the running one.
  spec.steps.forEach((st, i) => {
    if (!st.band || (mode === "live" && i !== spec.cur)) return;
    const x0 = x(st.start);
    const x1 = x(ramps.rampEnd[i]);
    const y0 = yF(st.band[1]);
    const y1 = yF(st.band[0]);
    s += `<rect data-role="band" data-pour="${i + 1}" x="${n1(x0)}" y="${n1(y0)}" width="${n1(x1 - x0)}" height="${n1(y1 - y0)}" fill="none" stroke="var(--primary-color)" stroke-opacity="0.7" stroke-width="1" stroke-dasharray="4 3"/>`;
    s += hatchPath(i + 1, x0, y0, x1 - x0, y1 - y0, n1);
  });
  // Pour marks: the shared phase marks (phaseMarkParts) - a dashed line at every pour's start, its number above the
  // plot like a phase name. Live (after the countdown) the running pour is the highlighted one.
  const pourMarks = phaseMarkParts(g, spec.steps.map((st, i) => ({ t: st.start, label: String(i + 1), run: mode === "live" && !(spec.pre > 0) && i === spec.cur })), n1, !!spec.measure);
  s += pourMarks.lines;
  const plot = s;
  s = "";
  const pts = mode === "ready" ? [] : spec.pts || [];
  let flowPath = "";
  let areaD = "";
  if (pts.length > 1) {
    const lastP = pts[pts.length - 1];
    flowPath = monotonePath(pts.map((p) => [x(p[0]), yF(p[2])]));
    areaD = `${flowPath}L${n1(x(lastP[0]))},${n1(base)}L${n1(x(pts[0][0]))},${n1(base)}Z`;
  }
  const rp = ramps.pts.concat([[Math.max(ax.tMax, ramps.pts[ramps.pts.length - 1][0]), ramps.pts[ramps.pts.length - 1][1]]]);
  const rampD = rp.map((p, i) => `${i ? "L" : "M"}${n1(x(p[0]))},${n1(yW(p[1]))}`).join("");
  let wPath = null;
  let weightD = "";
  if (pts.length > 1) {
    wPath = pts.map((p) => [x(p[0]), yW(p[1])]);
    weightD = monotonePath(wPath);
  }
  // The target of every pour that is reached, above its plateau (below when
  // the weight curve is in the way).
  ramps.ends.forEach((e) => {
    if (!e.reached) return;
    const label = `${fmt(Math.round(e.w), 0)} g`;
    // A target at the right end of the plot would run over the weight axis: the label ends at the plot edge then.
    const flip = x(e.t) + 5 + label.length * 7 > P.left + plotW;
    const X = flip ? P.left + plotW - 4 : x(e.t) + 5;
    const Y = yW(e.w);
    const ya = Y - 7;
    const yb = Y + 16;
    const x0 = flip ? X - 40 : X - 2;
    const hit = (yy) => wPath && wPath.some((p) => p[0] >= x0 && p[0] <= x0 + 42 && p[1] >= yy - 13 && p[1] <= yy + 9);
    let yy = hit(ya) && !hit(yb) ? yb : ya;
    if (yy < P.top + 24) yy = yb;
    s += text(X, yy, flip ? "end" : "start", label, 12, "var(--primary-text-color)", 600, halo);
  });
  const targets = pourMarks.names + s;
  s = "";
  if (mode === "history" && finiteNum(spec.end)) {
    const xe = x(spec.end);
    s += `<polygon data-role="end-mark" points="${n1(xe - 6)},${n1(base + 10)} ${n1(xe + 6)},${n1(base + 10)} ${n1(xe)},${n1(base + 2)}" fill="var(--primary-text-color)"/>`;
    s += text(xe, base - 7, "middle", `${labels.end} ${mmssOf(spec.end)}`, 12, "var(--primary-text-color)", 600, halo);
  }
  const endMark = s;
  // The "now" marker for [t of the line, weight, pace, t of the markers, weight beside the line].
  const nowOf = (now) => {
    const [tn, wn, fn, tp, lw] = now;
    // The weight beside the line (default: that of the marker); the pace is that of its marker.
    const labelW = finiteNum(lw) ? lw : wn;
    const xl = x(tn);
    // The markers sit on the curve's end, the line on the running clock.
    const xc = x(finiteNum(tp) ? tp : tn);
    const wy = yW(wn) + 4;
    let fy = yF(fn) + 4;
    const showF = fn > POUR_FLOW_ACTIVE;
    if (showF && Math.abs(fy - wy) < 16) fy = wy - 16;
    // Near the right edge the values go to the left of the line.
    const left = xl + 70 > W - 4;
    return {
      xl, xc, cyW: yW(wn), cyF: yF(fn), wy, fy, tx: left ? xl - 10 : xl + 10, anchor: left ? "end" : "start",
      wLabel: `${fmt(Math.round(labelW), 0)} g`, fLabel: showF ? `${fmt(fn, 1)} g/s` : null,
    };
  };
  const nowHtml = (m) => {
    let t = `<line ${attrStr({ "data-role": "now", x1: n1(m.xl), x2: n1(m.xl), y1: P.top, y2: n1(base), stroke: POUR_NOW.line.stroke, "stroke-width": POUR_NOW.line["stroke-width"], opacity: POUR_NOW.line.opacity })}/>`;
    t += `<circle cx="${n1(m.xc)}" cy="${n1(m.cyW)}" r="4.5" fill="var(--primary-text-color)"/><circle cx="${n1(m.xc)}" cy="${n1(m.cyF)}" r="4" fill="var(--primary-color)" stroke="var(--card-background-color, var(--ha-card-background))" stroke-width="2"/>`;
    t += text(m.tx, m.wy, m.anchor, m.wLabel, 13, "var(--primary-text-color)", 700, `data-role="now-weight" ${halo}`);
    if (m.fLabel != null) t += text(m.tx, m.fy, m.anchor, m.fLabel, 13, "var(--primary-color)", 700, `data-role="now-flow" ${halo}`);
    return t;
  };
  return { head, defs, defsAll, glide, frame, marks, plot, areaD, rampD, flowD: flowPath, weightD, targets, endMark, nowOf, nowHtml, P, plotW, plotH, base, n1, x, yF, yW, ax, g };
}

// The chart as SVG markup. spec: {steps: [{start, target, band}], zeit: [min,
// max] | null, pts: [[t, g, g/s]], mode: "live" | "ready" | "history", cur
// (live: the running pour, 0-based), now ([t, g, g/s] the live line), end
// (history: the brew's end, s)}; labels: {zone, end, aria}; fmt(n, digits).
function pourChartSvg(spec, W, H, labels, fmt) {
  const c = pourChartParts(spec, W, H, labels, fmt);
  let s = c.head + c.defs + c.frame;
  // While an axis glides, the plot's content stays inside the plot.
  if (c.glide) s += `<g clip-path="url(#pv-clip)">`;
  s += c.plot;
  if (c.areaD) s += pourPathEl("area", c.areaD);
  s += `<g data-layer="time-marks">${c.marks}</g>`;
  s += pourPathEl("ramp", c.rampD);
  if (c.flowD) s += pourPathEl("flow", c.flowD);
  if (c.weightD) s += pourPathEl("weight", c.weightD);
  s += c.targets + c.endMark;
  if (spec.mode === "live" && spec.now) s += c.nowHtml(c.nowOf(spec.now));
  return `${s}${c.glide ? "</g>" : ""}</svg>`;
}

// The pour-over chart as one SVG that stays (the espresso chart's technique):
// the frame, the fixed part of the plot and the target labels are markup
// written when their inputs change; the curves are persistent paths whose
// ``d`` follows the data, and what moves at every frame - the shown end of the
// curve (a clip) and the "now" marker - changes by attribute only.
class PourChart {
  constructor(box) {
    this.box = box;
    this.svg = null;
    this.key = "";
    this.parts = null;
    this.sig = "";
    this.revealing = null;
  }

  // spec: as pourChartSvg, with ``pts`` the points up to the shown end; for a
  // live curve ``spec.curve`` = {pts (all known points), rev, end (the shown
  // end, s)}: the paths take all of them and the clip shows up to ``end``.
  // ``geo``: the geometry as drawn (the card's gliding one, with ``moving``);
  // ``frame``: {draw(frameEl, marksEl), stamp()} - the card draws the grid, the
  // labels and the time ticks (with fading ticks), stamp() changes while they
  // still fade. Without them the chart is static: the target geometry (with
  // ``spec.axes`` as the drawn ranges) and the frame as markup.
  update(spec, W, H, labels, fmt, geo, frame) {
    const put = setAttr;
    const g = geo || pourScales(pourGeometryRaw(spec, W, H), spec.axes);
    const glide = geo ? !!geo.moving : !!spec.axes;
    const curve = spec.curve || null;
    const full = curve ? curve.pts : spec.pts || [];
    const key = [
      W, H, labels.zone, labels.end, labels.aria, glide, g.tMin, g.tMax, g.fMax, g.wMax, g.chartH, g.plotW, g.plotH, g.padRight, g.pad.left, g.pad.top, g.pad.bottom,
      `${g.fAxis.step}:${g.fAxis.ticks.join(",")}`, `${g.wAxis.step}:${g.wAxis.ratio}`, `${g.tAxis.step}:${g.tAxis.ticks.join(",")}`,
      spec.mode, !!spec.replay, spec.cur, spec.pre, finiteNum(spec.preLeft) ? Math.max(0, Math.ceil(spec.preLeft - 1e-6)) : "",
      spec.zeit ? spec.zeit.join(",") : "", spec.steps.map((s) => `${s.start}:${s.target}:${s.band ? s.band.join("-") : ""}`).join(","),
      refId(full), full.length, curve ? curve.rev : 0, spec.end, frame ? frame.stamp() : "",
    ].join("|");
    if (key !== this.key || !this.svg) {
      this.key = key;
      // (The pieces stand on the final scales while the frame of another chart's switch glides: geo.piece.)
      this.parts = pourChartParts({ ...spec, pts: full, measure: true }, W, H, labels, fmt, geo ? geo.piece || g : null);
      // (Another chart came in: its pieces stand at their final place and fade in with the chart - none moves there from where
      // the pieces of an earlier look of this chart stood.)
      this.arriving = !!(geo && geo.piece);
      this._write(spec, W, H, labels, glide, frame);
    }
    const c = this.parts;
    const E = this.els;
    // The shown end of the curve.
    if (E.reveal.length) {
      const lastT = full.length ? full[full.length - 1][0] : 0;
      const end = curve && curve.end != null ? curve.end : lastT;
      const revealing = end < lastT - 1e-9;
      if (revealing) {
        put(E.clipRect, "width", Math.max(0, c.x(end)));
        put(E.clipRect, "height", H);
        if (this.revealing !== true) for (const n of E.reveal) put(n, "clip-path", "url(#pv-reveal)");
      } else if (this.revealing !== false) {
        for (const n of E.reveal) dropAttr(n, "clip-path");
      }
      this.revealing = revealing;
    }
    // The "now" marker.
    if (spec.mode === "live" && spec.now) {
      const m = c.nowOf(spec.now);
      const n1 = c.n1;
      const sig = `${m.fLabel != null}`;
      if (sig !== this.sig) {
        this.sig = sig;
        this._now(m.fLabel != null);
      }
      put(E.nowLine, "x1", n1(m.xl));
      put(E.nowLine, "x2", n1(m.xl));
      put(E.nowW, "cx", n1(m.xc));
      put(E.nowW, "cy", n1(m.cyW));
      put(E.nowF, "cx", n1(m.xc));
      put(E.nowF, "cy", n1(m.cyF));
      // (The figures dodge each other and the plot's edge; where one jumps, it glides: at most 3 px (sideways) or 2 px (up and down) per frame.)
      this._text(E.nowWText, m.tx, m.wy, m.anchor, m.wLabel, n1, this.smooth);
      if (m.fLabel != null) this._text(E.nowFText, m.tx, m.fy, m.anchor, m.fLabel, n1, this.smooth);
    }
  }

  // A figure of the "now" marker: its text and place. ``smooth``: it stands left-anchored (a figure that
  // changes sides keeps its anchor) and moves towards its place by at most 3 px (sideways) or 2 px (up and down) per frame.
  _text(node, x, y, anchor, label, n1, smooth) {
    const put = setAttr;
    // Where it stood (drawn, before this call): a smoothing that starts now goes on from there.
    const c0 = node._cv || {};
    const was = { x: parseFloat(c0.x), y: parseFloat(c0.y), end: c0["text-anchor"] === "end" };
    put(node, "x", n1(x));
    put(node, "y", n1(y));
    put(node, "text-anchor", anchor);
    const c = node._cv;
    if (c.text !== label) {
      c.text = label;
      node.textContent = label;
    }
    if (!smooth) return;
    if (anchor === "end") {
      const w = typeof node.getComputedTextLength === "function" ? node.getComputedTextLength() : label.length * 7.5;
      x -= w;
    }
    const wText = () => (typeof node.getComputedTextLength === "function" ? node.getComputedTextLength() : node.textContent.length * 7.5);
    // (The step is per frame, by the time since the last drawing: a frame drawn twice, or on a 120 Hz screen, moves it no further.)
    const nowT = performance.now();
    const frames = node._gt == null ? 1 : Math.min(4, Math.max(0, (nowT - node._gt) / (1000 / 60)));
    const step = (key, target, max0) => {
      const max = max0 * frames;
      let cur = node[key];
      if (cur == null && Number.isFinite(was[key === "_gx" ? "x" : "y"])) cur = key === "_gx" ? was.x - (was.end ? wText() : 0) : was.y;
      node[key] = cur == null || Math.abs(target - cur) > 260 ? target : cur + Math.max(-max, Math.min(max, target - cur));
      return node[key];
    };
    put(node, "x", n1(step("_gx", x, 3)));
    put(node, "y", n1(step("_gy", y, 2)));
    node._gt = nowT;
    put(node, "text-anchor", "start");
  }

  // The marker's elements; the pace text only while water flows.
  _now(withFlow) {
    const E = this.els;
    const P = this.parts.P;
    // (A pace figure that goes fades out where it was.)
    const oldF = E.nowFText && E.nowFText.parentNode === E.now && this.motion && !this.fresh ? E.nowFText : null;
    const goneF = !withFlow ? oldF : null;
    const seenO = oldF ? parseFloat(getComputedStyle(oldF).opacity) : 0;
    E.nowFText = null;
    const oldW = E.nowWText;
    E.now.replaceChildren();
    E.nowLine = svgEl("line", { "data-role": "now", x1: 0, x2: 0, y1: P.top, y2: this.parts.n1(this.parts.base), stroke: POUR_NOW.line.stroke, "stroke-width": POUR_NOW.line["stroke-width"], opacity: POUR_NOW.line.opacity });
    E.nowW = svgEl("circle", { cx: 0, cy: 0, ...POUR_NOW.wDot });
    E.nowF = svgEl("circle", { cx: 0, cy: 0, ...POUR_NOW.fDot });
    const text = (role, fill) =>
      svgEl("text", { x: 0, y: 0, "text-anchor": "start", "font-size": 13, fill, "font-weight": 700, "data-role": role, style: POUR_HALO });
    E.nowWText = text("now-weight", "var(--primary-text-color)");
    // (Made again: it stands where the old one stood.)
    if (oldW) {
      E.nowWText._gx = oldW._gx;
      E.nowWText._gy = oldW._gy;
    }
    for (const n of [E.nowLine, E.nowW, E.nowF, E.nowWText]) E.now.appendChild(n);
    if (withFlow) {
      E.nowFText = text("now-flow", "var(--primary-color)");
      // (Made again: it stands where the old one stood.)
      const from = oldF || this.lastF;
      if (from) {
        E.nowFText._gx = from._gx;
        E.nowFText._gy = from._gy;
      }
      E.now.appendChild(E.nowFText);
      // (The pace figure comes in when water starts to flow.)
      // (Made again while it still came in: it goes on from where it was.)
      if (this.motion && !this.fresh && !(oldF && seenO >= 0.999)) animateM(E.nowFText, [{ opacity: oldF && Number.isFinite(seenO) ? seenO : 0 }, { opacity: 1 }], { duration: MOTION.ENTER_MS, easing: MOTION.EASE_ENTER });
    }
    if (goneF) this.lastF = { _gx: goneF._gx, _gy: goneF._gy };
    if (goneF && E.now.parentNode) {
      const out = svgEl("g", { "data-layer": "out" });
      for (const a of goneF.getAnimations()) a.cancel();
      out.appendChild(goneF);
      E.now.parentNode.appendChild(out);
      const a = animateM(out, [{ opacity: Number.isFinite(seenO) ? seenO : 1 }, { opacity: 0 }], { duration: MOTION.EXIT_MS, easing: MOTION.EASE_EXIT, fill: "forwards" });
      if (a) a.onfinish = a.oncancel = () => out.remove();
      else out.remove();
    }
  }

  // The elements and the markup of the parts (written when the key changed).
  // Motion (``this.motion``, set by the card): a group of pieces that another
  // view brings (the mode changed) crossfades; a curve or the marker that comes
  // fades in, one that goes fades out; a replay keeps the stored curves under it
  // as a ghost (MOTION.GHOST) and, ending, lets them rise (like the espresso
  // chart, _chartArrive).
  _write(spec, W, H, labels, glide, frame) {
    const put = setAttr;
    const c = this.parts;
    const mk = (name, attrs) => svgEl(name, attrs);
    if (!this.svg) {
      this.svg = mk("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": labels.aria });
      this.box.textContent = "";
      this.box.appendChild(this.svg);
      const E = (this.els = {});
      E.defs = mk("defs");
      E.frame = mk("g", { "data-layer": "frame" });
      E.content = mk("g", { "data-layer": "plot" });
      E.plot = mk("g", { "data-layer": "fixed" });
      E.marks = mk("g", { "data-layer": "time-marks" });
      E.area = mk("path", { ...POUR_PATHS.area, d: "" });
      E.ramp = mk("path", { ...POUR_PATHS.ramp, d: "" });
      E.flow = mk("path", { ...POUR_PATHS.flow, d: "" });
      E.weight = mk("path", { ...POUR_PATHS.weight, d: "" });
      E.targets = mk("g", { "data-layer": "targets" });
      E.end = mk("g", { "data-layer": "end" });
      E.now = mk("g", { "data-layer": "now" });
      E.clipPath = mk("clipPath", { id: "pv-reveal" });
      E.clipRect = mk("rect", { x: 0, y: 0 });
      E.clipPath.appendChild(E.clipRect);
      E.reveal = [];
      for (const n of [E.defs, E.frame, E.content]) this.svg.appendChild(n);
      this.sig = "";
      this.revealing = null;
      this.mode = null;
      this.fresh = true;
    }
    const E = this.els;
    const motion = !!this.motion && !this.fresh && !this.xfade;
    // A view with other pieces (ready, running, stored, replay): its groups crossfade.
    const modeKey = `${spec.mode}|${!!spec.replay}|${finiteNum(spec.pre) && spec.pre > 0}`;
    const modeChanged = this.mode != null && this.mode !== modeKey;
    const wasMode = this.mode;
    const wasRevealing = this.revealing;
    this.mode = modeKey;
    put(this.svg, "width", W);
    put(this.svg, "height", H);
    put(this.svg, "viewBox", `0 0 ${W} ${H}`);
    put(this.svg, "aria-label", labels.aria);
    // (The glide's clip is always defined; only a gliding axis uses it.)
    if (E.defsHtml !== c.defsAll) {
      E.defsHtml = c.defsAll;
      E.defs.innerHTML = c.defsAll;
      E.defs.appendChild(E.clipPath);
    }
    // The grid, the labels and the time ticks: drawn by the card (fading ticks) or static markup.
    if (frame) {
      frame.draw(E.frame, E.marks);
      E.frameHtml = E.marksHtml = null;
    } else {
      if (E.frameHtml !== c.frame) {
        E.frameHtml = c.frame;
        E.frame.innerHTML = c.frame;
      }
      if (E.marksHtml !== c.marks) {
        E.marksHtml = c.marks;
        E.marks.innerHTML = c.marks;
      }
    }
    if (glide) put(E.content, "clip-path", "url(#pv-clip)");
    else dropAttr(E.content, "clip-path");
    // A group written with new content: crossfades when the view changed (the old look stays as a copy that fades out).
    const copies = [];
    // A group written with new content. A label that stays but stands elsewhere
    // (it dodged the curve, the zone's name changed sides) moves there; when the
    // view changed, pieces that go fade out where they were and pieces that come fade in.
    const group = (node, htmlKey, html) => {
      if (E[htmlKey] === html) return;
      const had = E[htmlKey] != null && E[htmlKey] !== "";
      E[htmlKey] = html;
      if (!had) {
        node.innerHTML = html;
        // (A piece that comes with another view fades in.)
        if (motion && modeChanged && html) for (const el of Array.from(node.children)) animateM(el, [{ opacity: 0 }, { opacity: 1 }], { duration: MOTION.ENTER_MS, easing: MOTION.EASE_ENTER });
        return;
      }
      // A piece is the same piece by its text, or by its kind, role and place in the row.
      const keysOf = (els) => {
        const n = {};
        return new Map(els.map((el) => {
          const role = el.getAttribute("data-role") || "";
          // (The seconds left of the countdown are one piece whatever number they show: only the text changes.)
          if (role === "countdown-left") return [el, role];
          if (el.localName === "text") return [el, `${role}|${el.textContent}`];
          // A pour's band is that pour's: it never slides to another pour (it fades in or out).
          if (el.hasAttribute("data-pour")) return [el, `${el.localName}|${role}|pour${el.getAttribute("data-pour")}`];
          const k = `${el.localName}|${role}`;
          n[k] = (n[k] || 0) + 1;
          return [el, `${k}|${n[k]}`];
        }));
      };
      const old = Array.from(node.children);
      const oldKeys = keysOf(old);
      const oldBy = new Map(old.map((el) => [oldKeys.get(el), el]));
      // (Where they are drawn now, a move under way included.)
      const seen = motion ? new Map(Array.from(oldBy, ([k, el]) => [el, el.getBoundingClientRect()])) : null;
      // (Their running animations, read while they are still in the document.)
      const running = new Map(old.map((el) => [el, typeof el.getAnimations === "function" ? el.getAnimations().filter((a) => !a.animationName && a.playState === "running") : []]));
      node.innerHTML = html;
      const kept = new Set();
      const fresh = Array.from(node.children);
      const freshKeys = keysOf(fresh);
      const now = performance.now();
      const steps = new Map();
      for (const el of fresh) {
        const o = oldBy.get(freshKeys.get(el)) || null;
        if (o) {
          kept.add(o);
          // (One that was coming in or moving goes on from where it was, whether or not a motion starts now.)
          carryAnims(null, el, running.get(o));
          if (!motion || this.arriving) continue;
          const r = el.getBoundingClientRect();
          const mx = seen.get(o).left - r.left;
          const my = seen.get(o).top - r.top;
          // (A piece that is rewritten every frame while the chart's scale glides moves a little each time; that is its way, not a hop. Only what it moves beyond its last step is a move to glide: the same step again goes on by itself.)
          const was = E[`${htmlKey}Mv`] && E[`${htmlKey}Mv`].get(freshKeys.get(el));
          // The same frame drawn again (a chart frame and a layout glide both draw it): what moved now is more of
          // that frame's step, not a step of its own.
          if (was && now - was.t < 4 && Math.hypot(mx, my) < 12) {
            steps.set(freshKeys.get(el), { x: was.x + mx, y: was.y + my, t: was.t });
            continue;
          }
          const ex = was && now - was.t < 80 ? was.x : 0;
          const ey = was && now - was.t < 80 ? was.y : 0;
          const dx = mx - ex;
          const dy = my - ey;
          const hop = Math.hypot(dx, dy) >= 12;
          steps.set(freshKeys.get(el), { x: hop ? ex : mx, y: hop ? ey : my, t: now });
          if (hop) {
            animateM(el, [{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "translate(0px, 0px)" }], { duration: MOTION.MOVE_MS, easing: MOTION.EASE_MOVE, composite: "add", fill: "backwards" });
          }
        } else if (motion && (modeChanged || el.hasAttribute("data-pour"))) {
          animateM(el, [{ opacity: 0 }, { opacity: 1 }], { duration: MOTION.ENTER_MS, easing: MOTION.EASE_ENTER });
        }
      }
      E[`${htmlKey}Mv`] = steps;
      if (!motion) return;
      if (modeChanged || old.some((o) => !kept.has(o) && o.hasAttribute("data-pour"))) {
        const stale = svgEl("g", { "data-layer": "copy", "aria-hidden": "true" });
        for (const o of old) if (!kept.has(o) && (modeChanged || o.hasAttribute("data-pour"))) stale.appendChild(o);
        if (stale.children.length) copies.push([node, stale]);
      }
    };
    group(E.plot, "plotHtml", c.plot);
    put(E.ramp, "d", c.rampD);
    put(E.area, "d", c.areaD);
    put(E.flow, "d", c.flowD);
    put(E.weight, "d", c.weightD);
    group(E.targets, "targetsHtml", c.targets);
    group(E.end, "endHtml", c.endMark);
    // The curves exist only with something to draw (like the markup).
    const live = spec.mode === "live" && !!spec.now;
    const layout = `${!!c.areaD}${!!c.flowD}${!!c.weightD}${live}`;
    if (layout !== E.layout) {
      const was = Array.from(E.content.children);
      E.layout = layout;
      // (The groups of pieces that are fading out stay; they go on top.)
      const fading = Array.from(E.content.children).filter((n) => /^(out|exit|copy)$/.test(n.getAttribute("data-layer") || ""));
      E.content.replaceChildren();
      E.reveal = [];
      E.content.appendChild(E.plot);
      if (E.ghost && E.ghost.isConnected === false) E.content.appendChild(E.ghost);
      if (c.areaD) E.reveal.push(E.content.appendChild(E.area));
      E.content.appendChild(E.marks);
      E.content.appendChild(E.ramp);
      if (c.flowD) E.reveal.push(E.content.appendChild(E.flow));
      if (c.weightD) E.reveal.push(E.content.appendChild(E.weight));
      E.content.appendChild(E.targets);
      E.content.appendChild(E.end);
      if (live) E.content.appendChild(E.now);
      for (const n of fading) E.content.appendChild(n);
      this.revealing = null;
      this.sig = "";
      // Pieces that came or went fade (the curves and the marker).
      if (motion) {
        const came = [E.area, E.flow, E.weight, E.now].filter((n) => n.parentNode === E.content && !was.includes(n));
        const gone = [E.area, E.flow, E.weight, E.now].filter((n) => n.parentNode !== E.content && was.includes(n));
        if (gone.length) {
          const out = svgEl("g", { "data-layer": "out" });
          for (const n of gone) out.appendChild(n.cloneNode(true));
          E.content.appendChild(out);
          const a = animateM(out, [{ opacity: 1 }, { opacity: 0 }], { duration: MOTION.EXIT_MS, easing: MOTION.EASE_EXIT, fill: "forwards" });
          if (a) a.onfinish = a.oncancel = () => out.remove();
          else out.remove();
        }
        for (const n of came) animateM(n, [{ opacity: 0 }, { opacity: 1 }], { duration: MOTION.ENTER_MS, easing: MOTION.EASE_ENTER });
      }
    }
    // (The old looks fade out where they were, above the new ones.)
    for (const [node, copy] of copies) {
      if (!node.parentNode) continue;
      node.parentNode.insertBefore(copy, node.nextSibling);
      const a = animateM(copy, [{ opacity: 1 }, { opacity: 0 }], { duration: MOTION.EXIT_MS, easing: MOTION.EASE_EXIT, fill: "forwards" });
      if (a) a.onfinish = a.oncancel = () => copy.remove();
      else copy.remove();
    }
    // The names are cut by the drawn text once the groups stand in the chart (only when their markup changed).
    if (E.targetsFitted !== E.targetsHtml) {
      E.targetsFitted = E.targetsHtml;
      fitPhaseNames(E.targets);
    }
    this._ghost(spec, c, motion, wasMode, wasRevealing, frame && frame.glideLeft ? frame.glideLeft() : 0);
    this.fresh = false;
  }

  // A replay: the stored curves stay below it as a ghost; when it ends they rise
  // to full and the replay's lines (copies, clipped where they were) fade out above.
  _ghost(spec, c, motion, wasMode, wasRevealing, glideLeft = 0) {
    const E = this.els;
    const want = !!spec.replay && !!c.flowD;
    if (want) {
      if (!E.ghost) {
        E.ghost = svgEl("g", { "data-layer": "ghost" });
        E.ghostPaths = [["area", c.areaD], ["flow", c.flowD], ["weight", c.weightD]].map(([k]) => {
          const n = svgEl("path", { ...POUR_PATHS[k], d: "" });
          E.ghost.appendChild(n);
          return [k, n];
        });
        E.content.insertBefore(E.ghost, E.content.children[1] || null);
        // (From the stored view: its curves dim to the ghost.)
        dimGhost(E.ghost, motion, !!(wasMode && /^history/.test(wasMode)));
      }
      const d = { area: c.areaD, flow: c.flowD, weight: c.weightD };
      for (const [k, n] of E.ghostPaths) setAttr(n, "d", d[k]);
      return;
    }
    if (!E.ghost) return;
    const ghost = E.ghost;
    E.ghost = null;
    E.ghostPaths = null;
    let o0 = MOTION.GHOST;
    if (motion) {
      const cs = getComputedStyle(ghost);
      if (cs && cs.opacity !== "") o0 = parseFloat(cs.opacity);
    }
    if (ghost.parentNode) ghost.parentNode.removeChild(ghost);
    if (!motion) return;
    // The stored curves rise from the ghost's opacity; the replay's own lines stay above them for a beat, then fade.
    const exit = svgEl("g", { "data-layer": "exit" });
    const defs = svgEl("defs");
    exit.appendChild(defs);
    const seq = (this._seq = (this._seq || 0) + 1);
    const clip = E.clipPath.cloneNode(true);
    clip.setAttribute("id", `pv-reveal-x${seq}`);
    defs.appendChild(clip);
    const curves = [];
    for (const k of ["area", "flow", "weight"]) {
      if (E[k].parentNode !== E.content) continue;
      const n = E[k].cloneNode(true);
      if (wasRevealing === true) n.setAttribute("clip-path", `url(#pv-reveal-x${seq})`);
      else n.removeAttribute("clip-path");
      exit.appendChild(n);
      curves.push(E[k]);
    }
    replayEnd(E.content, curves, exit, o0, glideLeft);
  }
}

// Writes only what differs (a DOM write that changes nothing still costs
// style work): the text of an element; an attribute, remembered per element
// (``setAttr`` for attributes only this code sets); dropping one again.
function setText(el, value) {
  if (el.textContent !== value) el.textContent = value;
}
function setAttr(el, name, value) {
  const c = el._cv || (el._cv = {});
  if (c[name] !== value) {
    c[name] = value;
    el.setAttribute(name, value);
  }
}
function dropAttr(el, name) {
  el.removeAttribute(name);
  if (el._cv) el._cv[name] = undefined;
}

// A small number for an object (to tell in a string key whether it is the
// same one as before).
const REF_IDS = new WeakMap();
let REF_COUNT = 0;
function refId(obj) {
  if (!obj) return 0;
  let id = REF_IDS.get(obj);
  if (!id) REF_IDS.set(obj, (id = ++REF_COUNT));
  return id;
}

function svgEl(name, attrs) {
  const el = document.createElementNS(SVG_NS, name);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, String(v));
  return el;
}

// clip-path inset() with [top, right, bottom, left] in px.
function insetCss(v, radius) {
  return `inset(${v.map((n) => `${Math.round(n * 10) / 10}px`).join(" ")} round ${radius}px)`;
}

// Computed clip-path "inset(a b c d round r)" -> [top, right, bottom, left];
// null for anything else (none, unparsable).
function parseInset(value) {
  const m = /^\s*inset\(([^)]*)\)/.exec(value || "");
  if (!m) return null;
  const nums = m[1].split(/\s+round\s+/)[0].trim().split(/\s+/).map(parseFloat);
  if (!nums.length || nums.some((n) => !Number.isFinite(n))) return null;
  const [t, r = t, b = t, l = r] = nums;
  return [t, r, b, l];
}

// Inset that clips the rect `outer` down to the rect `inner` (both
// viewport rects); parts of `inner` outside `outer` are clamped.
function insetBetween(inner, outer) {
  return [
    Math.max(0, inner.top - outer.top),
    Math.max(0, outer.right - inner.right),
    Math.max(0, outer.bottom - inner.bottom),
    Math.max(0, inner.left - outer.left),
  ];
}

// Composed parent: through shadow roots to their host.
function composedParent(node) {
  if (!node) return null;
  if (node.assignedSlot) return node.assignedSlot;
  return node.parentNode || node.host || null;
}

// chart_height option: absent -> null (default), "fill", or pixels.
// Throws a readable error for anything else (shown by setConfig).
function parseChartHeight(value) {
  if (value === undefined || value === null || value === "") return null;
  if (typeof value === "string") {
    const v = value.trim().toLowerCase();
    if (v === "fill") return "fill";
    const m = /^(\d+)(px)?$/.exec(v);
    if (m) value = Number(m[1]);
  }
  if (
    typeof value === "number" &&
    Number.isInteger(value) &&
    value >= CHART_HEIGHT_MIN &&
    value <= CHART_HEIGHT_MAX
  ) {
    return value;
  }
  throw new Error(
    `chart_height must be a whole number of pixels from ${CHART_HEIGHT_MIN} to ${CHART_HEIGHT_MAX} or "fill", got ${JSON.stringify(value)}`
  );
}

// Which scale the card shows (websocket target fields), not a brew target.
// Pump throttle view of a brew: power trace [[t, %]] in profile time (the
// measured one, ``power_measured``, when the record has it), the
// target shot time in profile time, observe mode, grind-finer hint.
// ``throttle``: the brew's (or live) throttle record; ``offset``: relay on ->
// profile t = 0 (s). Null when there is nothing to draw.
// ``pump``: the power is real (set or read through a configured pump power
// entity). Without one the trace is an assumption and is not shown: no band,
// no legend key, no hover value; the target time marker stays.
function throttleView(throttle, offset) {
  if (!throttle || !throttle.mode || throttle.mode === "off") return null;
  const pump = hasPump(throttle);
  // The power the pump device reports (``power_measured``, 1.3.1) is the
  // line where there is one; else the power Home Assistant commanded.
  const measured =
    pump && Array.isArray(throttle.power_measured) && throttle.power_measured.length
      ? throttle.power_measured
      : null;
  const power = measured || (pump && Array.isArray(throttle.power) ? throttle.power : []);
  const target =
    throttle.target_time != null && offset != null ? throttle.target_time - offset : null;
  if (!pump && target == null) return null;
  if (power.length < 1 && target == null) return null;
  return {
    pump,
    power,
    measured: !!measured,
    targetT: target,
    observe: observedOnly(throttle),
    grindFiner: !!throttle.grind_finer,
    profile: typeof throttle.profile === "string" && throttle.profile ? throttle.profile : null,
  };
}

// Whether the power was only observed (dashed line, no hover value): the
// engine did not control the pump (mode observe, or no usable pump entity).
// Since 0.7.0b3 the record and the live info say so ("controlled"), the
// same for a brew live and stored. Older records: mode observe or not
// applied (a controlled shot that never had to write the pump counts as
// observed there).
function observedOnly(throttle) {
  if (typeof throttle.controlled === "boolean") return !throttle.controlled;
  return throttle.mode === "observe" || throttle.applied === false;
}

// Whether a throttle record had a pump power entity. Since 0.7.0b3 the
// record says so ("pump"). Older records: only a brew whose power was really
// written ("applied") proves a pump; an observed one may have had none (its
// trace then is a 100 % assumption), so it shows no band.
function hasPump(throttle) {
  if (typeof throttle.pump === "boolean") return throttle.pump;
  return throttle.applied === true;
}

// Built-in pump profiles (0.7.0b5): ids, their names (the same as the
// integration's select state translations; a test keeps them equal) and
// the German labels they had up to 0.7.0b4 (older records carry those).
const BUILTIN_PROFILES = {
  standard: { en: "Standard", de: "Standard" },
  soft_preinfusion: { en: "Soft preinfusion", de: "Sanfte Vorbrühung" },
  blooming: { en: "Blooming", de: "Blooming" },
  allonge: { en: "Allongé", de: "Allongé" },
  lever: { en: "Lever approximation", de: "Hebel-Annäherung" },
  target_time: { en: "Target time", de: "Zielzeit" },
  classic_9_bar: { en: "Classic 9 bar", de: "Klassisch 9 bar" },
  lever_9_6_bar: { en: "Lever 9→6 bar", de: "Hebel 9→6 bar" },
};
const LEGACY_PROFILES = {
  "sanfte vorbrühung": "soft_preinfusion",
  "allongé": "allonge",
  "hebel-annäherung": "lever",
  zielzeit: "target_time",
};

// A profile's name for people: built-ins (by id or old label) in the
// language, imported ones as they are.
function profileName(label, language) {
  const key = String(label).trim().toLowerCase();
  const id = BUILTIN_PROFILES[key] ? key : LEGACY_PROFILES[key];
  return id ? BUILTIN_PROFILES[id][language === "de" ? "de" : "en"] : label;
}

// Text for innerHTML (profile labels are user data).
function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

// Step line points for a power trace up to tEnd: each value holds until the
// next change.
function powerSteps(power, tEnd) {
  const out = [];
  for (let i = 0; i < power.length; i++) {
    const [t, d] = power[i];
    if (out.length) out.push([t, out[out.length - 1][1]]);
    out.push([t, d]);
  }
  if (out.length && tEnd != null && tEnd > out[out.length - 1][0]) {
    out.push([tEnd, out[out.length - 1][1]]);
  }
  return out;
}

// Value of a drawn step line (powerSteps points) at t: the step that holds
// there (at a change the new value), null outside the drawn line.
// ``from``: where the drawn window starts.
function stepAt(pts, t, from = 0) {
  if (!pts.length || t == null) return null;
  if (t < Math.max(from, pts[0][0]) - 1e-6 || t > pts[pts.length - 1][0] + 1e-6) return null;
  let v = pts[0][1];
  for (const p of pts) {
    if (p[0] <= t + 1e-6) v = p[1];
    else break;
  }
  return v;
}

function scaleOf(config) {
  const t = {};
  if (config.device_id) t.device_id = config.device_id;
  if (config.entry_id) t.entry_id = config.entry_id;
  return t;
}

// ---- pieces the card shares with the analysis panel (see SHARED below) ------

// The brews the card holds: the newest ones, older pages as it is browsed.
const BREW_PAGE = 30;
const BREW_PAGE_SPARE = 10; // reload this far beyond the shown brew
const BREW_LIMIT_MAX = 1000; // the backend's cap

const ICON_STAR = "M12 3.6l2.6 5.3 5.8.8-4.2 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z";
const RATING_TASTES = ["sweet", "sour", "bitter", "salty", "umami"];
const RATING_SUBS = ["flavor", "aftertaste", "acidity", "sweetness", "mouthfeel"];
const RATING_NOTE_MAX = 500;

const textOf = (hass, key) => STRINGS[lang(hass)][key];

function fmtNumber(hass, value, digits) {
  if (value === null || value === undefined) return "–";
  return Number(value).toLocaleString(lang(hass), { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

// A damaged stored brew has no start, or text that is no date: shown as "–"
// (``new Date(null)`` would be 1970).
const hasStart = (start) => typeof start === "string" && Number.isFinite(Date.parse(start));

// The card's date line: "Sat, Dec 12, 07:42 AM".
function fmtWhen(hass, start) {
  if (!hasStart(start)) return "–";
  return new Date(start).toLocaleString(lang(hass), { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

// "23.11. 19:47" (de) / "Nov 23, 7:47 PM" (en), local time.
function fmtWhenShort(hass, start) {
  if (!hasStart(start)) return "–";
  const d = new Date(start);
  const l = lang(hass);
  const date = d.toLocaleDateString(l, l === "de" ? { day: "2-digit", month: "2-digit" } : { day: "numeric", month: "short" });
  const time = d.toLocaleTimeString(l, { hour: "2-digit", minute: "2-digit" });
  return l === "de" ? `${date} ${time}` : `${date}, ${time}`;
}

// A failed call's message in the UI language (the integration's translated
// exception, as HA's own toast does), else its raw message.
async function serviceErrorText(hass, err) {
  const key = err && err.translation_key;
  if (key && hass && typeof hass.loadBackendTranslation === "function") {
    try {
      const domain = err.translation_domain || DOMAIN;
      const localize = (await hass.loadBackendTranslation("exceptions", domain)) || hass.localize;
      const text =
        typeof localize === "function" &&
        localize(`component.${domain}.exceptions.${key}.message`, err.translation_placeholders || {});
      if (text) return text;
    } catch (_e) {
      // fall through to the raw message
    }
  }
  return (err && err.message) || textOf(hass, "delete_error");
}

// No HA toast (notifyOnError false): the asking dialog shows the error.
function deleteBrew(hass, brewId, target) {
  return hass.callService(DOMAIN, "delete_brew", { brew_id: brewId, ...target }, undefined, false);
}

function updateBrew(hass, brewId, patch, target) {
  return hass.callWS({ type: `${DOMAIN}/brew_update`, brew_id: brewId, ...patch, ...target });
}

const BUTTON_CSS = `
        button { all: unset; cursor: pointer; width: 36px; height: 36px; display: grid; place-items: center; border-radius: 50%; color: var(--primary-text-color); }
        button:hover { background: var(--secondary-background-color); }
        button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
        button[disabled] { cursor: default; color: var(--disabled-text-color, var(--secondary-text-color)); opacity: 0.4; background: none; }`;

const CONFIRM_CSS = `
        .confirm { position: absolute; inset: 0; z-index: 1; display: grid; place-items: center; padding: 16px; border-radius: inherit; background: color-mix(in srgb, var(--ha-card-background, var(--card-background-color)) 85%, transparent); }
        .confirm-box { max-width: 320px; display: flex; flex-direction: column; gap: 12px; padding: 16px; border-radius: 12px; background: var(--ha-card-background, var(--card-background-color)); border: 1px solid var(--divider-color); color: var(--primary-text-color); font-size: 0.95rem; line-height: 1.4; }
        .confirm-error { font-size: 0.85rem; color: var(--error-color); }
        .confirm-actions { display: flex; justify-content: flex-end; gap: 8px; }
        .confirm-actions button { width: auto; height: 36px; padding: 0 12px; border-radius: 18px; font-weight: 500; }
        .confirm-actions .confirm-cancel { color: var(--primary-color); }
        .confirm-actions .confirm-ok { color: var(--error-color); }`;

const CONFIRM_HTML = `<div class="confirm hidden" role="alertdialog" aria-modal="true">
          <div class="confirm-box">
            <div class="confirm-text"></div>
            <div class="confirm-error hidden" role="alert"></div>
            <div class="confirm-actions">
              <button class="confirm-cancel"></button>
              <button class="confirm-ok"></button>
            </div>
          </div>
        </div>`;

// ``els``: confirmText, confirmError, confirmCancel, confirmOk; ``c``: {start, learned, busy, error}.
function fillConfirm(els, c, hass) {
  const ask = textOf(hass, "delete_confirm").replace("{when}", fmtWhenShort(hass, c.start));
  els.confirmText.textContent = c.learned ? `${ask} ${textOf(hass, "delete_confirm_learned")}` : ask;
  els.confirmError.textContent = c.error || "";
  els.confirmError.classList.toggle("hidden", !c.error);
  els.confirmCancel.textContent = textOf(hass, "delete_cancel");
  els.confirmOk.textContent = textOf(hass, "delete_ok");
  els.confirmCancel.disabled = c.busy;
  els.confirmOk.disabled = c.busy;
}

// The rating button of the date line and its popover. The button shares the
// line (it never adds height); the popover lies in the top layer, outside
// every card, section and the expanded layer.
const RATE_CSS = `
        .whenl { display: flex; align-items: center; gap: 12px; min-width: 0; }
        .whenl .when { flex: 1 1 auto; min-width: 0; }
        button.rate { position: relative; flex: 0 1 auto; max-width: 60%; min-width: 0; width: auto; height: auto; align-self: stretch; display: inline-flex; align-items: center; gap: 5px; border-radius: 4px; font-size: 0.85rem; white-space: nowrap; color: var(--secondary-text-color); }
        button.rate:hover { background: none; color: var(--primary-text-color); }
        button.rate.failed { color: var(--error-color); }
        /* 44 px to hit, mostly downwards: nothing there takes taps. */
        button.rate::after { content: ""; position: absolute; inset: -6px -8px -24px; }
        button.rate svg { width: 1em; height: 1em; flex: none; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linejoin: round; }
        .rate-text { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
        @container (max-width: 340px) { .rate-tastes { display: none; } }
        .ratepop { position: fixed; inset: 0; z-index: 999; box-sizing: border-box; width: 100%; height: 100%; max-width: none; max-height: none; margin: 0; padding: 0; border: 0; overflow: hidden; background: transparent; color: inherit; touch-action: none; }
        .ratepop:not(.on) { display: none; }
        .ratepop-box { position: absolute; box-sizing: border-box; width: min(460px, calc(100vw - 16px)); overflow: auto; overscroll-behavior: contain; touch-action: pan-y; padding: 14px 16px 12px; border-radius: 12px; border: 1px solid var(--divider-color); background: var(--ha-card-background, var(--card-background-color)); box-shadow: var(--ha-dialog-box-shadow, 0 6px 24px color-mix(in srgb, black 25%, transparent)); color: var(--primary-text-color); }
        .rate-link { display: inline-flex; align-items: center; min-height: 44px; color: var(--primary-color); font-size: 0.9rem; text-decoration: none; }`;

class CoffeeAssistantBrewCard extends HTMLElement {
  // What the panel takes from this file (the card stays one resource and one classic module).
  static get shared() {
    return SHARED;
  }

  // The pour-over chart's pure functions (for the tests).
  static get pourChart() {
    return { ramps: pourRamps, targetAt: pourTargetAt, axes: pourAxes, svg: pourChartSvg, parts: pourChartParts, Chart: PourChart, stepAt: pourStepAt, fitNames: fitPhaseNames };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._brews = null; // summaries, newest first
    this._index = 0;
    this._total = 0; // stored brews; _brews holds the newest of them
    this._more = null; // the older page in flight
    this._noPaging = false; // the backend does not know limit/before
    this._entryId = null;
    this._rate = null; // open rating popover: { id, el }
    this._cache = new Map(); // brew id -> full brew
    this._stale = new Set(); // cached brews to read again before the next use
    this._drawn = null; // the stored brews as the last render drew them
    this._error = null;
    this._confirm = null; // brew asked to delete: { id, start, busy, error }
    this._pendingDelete = null; // { id, keep }: delete call running
    this._unsub = null;
    this._loadToken = 0;
    this._loadDone = 0; // the last load that has finished
    this._hover = null;
    this._width = 0;
    this._built = false;
    this._live = null; // active brew from subscribe_live
    this._liveAxes = null;
    this._liveUnsub = null;
    this._liveIdles = 0; // live_idle messages since our own subscribe
    this._ready = false; // "Prepare brew" switch (live_ready)
    this._readyDose = null; // dose of the next brew (live_ready)
    this._readyTarget = null; // its auto-stop target in g (live_ready)
    this._readyTargetSource = null; // "none": a machine switch but no target
    this._smoothing = FLOW_SMOOTHING_DEFAULT;
    this._displayCache = new WeakMap(); // points array -> displayed points
    this._trendCache = new WeakMap(); // stored brew -> smoothed flow line
    this._basicMode = false; // live_ready.basic_mode: the scale comes from entities
    this._pour = null; // pour-over flow (live_pour) + recvAt; null = none
    this._pourClock = null; // local counting between live_pour messages
    this._pourRaf = 0; // frame of the pour-over chart (see _pourFrame)
    this._pourRev = { drawT: null }; // drawn end of the pour-over curve
    this._pourNowMax = null; // furthest place of the now-line this run
    this._pourPts = []; // the running pour's curve [t, g, g/s] so far
    this._pourSeen = {}; // pour n -> elapsed s when water was first seen flowing
    this._pourStartMs = null; // wall clock of the run's start (header time)
    this._pourNote = null; // calm text (the finish call failed)
    this._preplay = null; // replay of a stored pour-over brew (own state; never this._pour)
    this._preplayTimer = null;
    this._pourBusy = false; // the finish call is in flight
    this._brewSwitchBusy = false; // a turn_on/turn_off call is in flight
    this._brewSwitchWant = null; // the state a tap asked for, shown until the entity has it
    this._brewSwitchTimer = null;
    this._brewSwitchSig = "";
    this._brewSwitchId = null;
    this._readyConn = null;
    this._onReady = () => {
      // Reconnected: make what failed meanwhile, then reload.
      this._cancelRetry();
      this._retryCount = 0;
      this._subscribe();
      this._resync();
    };
    this._retryTimer = null;
    this._retryCount = 0;
    this._brewFailed = false; // fetching the shown brew failed (_step): retried
    this._resyncing = null; // { keepId } of the reconnect reload in flight
    this._conn = null; // connection the last hass object carried
    this._note = null;
    this._noteTimer = null;
    this._clock = null;
    this._raf = 0;
    this._pending = { stats: false, chart: false };
    this._inView = true; // the card is on screen (IntersectionObserver; true until it says otherwise)
    this._wasVisible = true;
    this._onVisibility = () => this._syncVisible();
    this._chartKind = null; // what the chart box holds: "esp" (persistent SVG, this._es) | "pour" (this._pc) | null
    this._es = null;
    this._pc = null;
    this._heightMode = null; // null (default) | "fill" | pixels
    this._chartH = CHART_HEIGHT; // current chart height in px
    this._fitRaf = 0;
    this._onViewport = () => this._scheduleFit();
    // Expansion state: idle | expanding | expanded | collapsing.
    this._xPhase = "idle";
    this._expanded = false; // card in the fixed layer (incl. both animations)
    this._expandRect = null; // card rect while expanded (viewport px)
    this._anims = { surface: null, backdrop: null, content: [] };
    this._enterPending = false; // content enters after the next render
    this._relayout = false; // chart width/height to re-measure after render
    this._renderHeld = false; // collapse running: keep the live view
    this._renderDeferred = false;
    this._instant = true; // initial state snapshot: expand without animation
    this._liveKnown = false; // live_start or live_ready arrived since (re)subscribing
    this._enterFrom = null; // content opacities when an expand interrupts a collapse
    this._hostHeight = null; // host's inline height before the placeholder
    this._editMode = false;
    this._preview = false;
    this._onExpandResize = () => {
      if (!this._expanded) return;
      // A running animation ends at its end state first (its rects are
      // stale), then the layer is laid out anew.
      if (this._xPhase === "collapsing") {
        this._finishCollapse("morph");
        return;
      }
      if (this._xPhase === "expanding") {
        this._stopExpandAnims();
        this._xPhase = "expanded";
      }
      this._layoutExpanded();
      this._fit();
    };
    // Swipes and wheel on the fixed layer must not scroll the dashboard
    // underneath (the slot would move away from the collapse target).
    this._blockScroll = (ev) => {
      if (ev.cancelable) ev.preventDefault();
    };
  }

  // Set by Home Assistant on cards in edit mode / the editor preview.
  set editMode(v) {
    if (!!v === this._editMode) return;
    this._editMode = !!v;
    if (this._built) this._render();
  }

  get editMode() {
    return this._editMode;
  }

  set preview(v) {
    if (!!v === this._preview) return;
    this._preview = !!v;
    if (this._built) this._render();
  }

  get preview() {
    return this._preview;
  }

  static getStubConfig() {
    return {};
  }

  static getConfigElement() {
    return document.createElement("coffee-assistant-brew-card-editor");
  }

  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    const heightMode = parseChartHeight(config.chart_height);
    this._smoothing = parseFlowSmoothing(config.flow_smoothing);
    const changed =
      JSON.stringify(scaleOf(config)) !== JSON.stringify(scaleOf(this._config));
    this._config = { ...config };
    // A confirmation or a delete in flight belongs to the old config.
    this._confirm = null;
    this._pendingDelete = null;
    this._setHeightMode(heightMode);
    if (changed) {
      this._brews = null;
      this._cache.clear();
      this._stale.clear();
      this._index = 0;
      this._total = 0;
      this._error = null;
      this._brewFailed = false;
      this._ready = false;
      this._basicMode = false;
      this._readyDose = null;
      this._setLive(null);
      this._instant = true;
      this._liveKnown = false;
      if (this._hass && this.isConnected) {
        this._unsubscribe();
        this._subscribe();
        this._load();
      }
    }
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    const newConn = !first && hass && hass.connection !== this._conn;
    this._conn = hass ? hass.connection : null;
    if (this._rate) this._rate.el.hass = hass;
    if (first && this.isConnected) {
      this._subscribe();
      this._load();
    } else if (newConn && this.isConnected) {
      // New websocket connection object: retry at once what failed.
      this._retryNow();
    }
    this._syncBrewSwitch();
    // Edit mode is not always announced to the card: re-check it.
    if (this._built && this._config.expand_when_active === true) {
      const on = this._xPhase === "expanding" || this._xPhase === "expanded";
      if (this._wantExpanded() !== on) this._render();
    }
  }

  get hass() {
    return this._hass;
  }

  getCardSize() {
    // Units of ~50 px. Fill: about the visible viewport.
    if (this._heightMode === "fill") {
      const vh = typeof window !== "undefined" && window.innerHeight ? window.innerHeight : 800;
      return Math.max(5, Math.ceil(vh / 50));
    }
    if (typeof this._heightMode === "number") {
      return Math.max(3, 5 + Math.ceil((this._heightMode - CHART_HEIGHT) / 50));
    }
    return 5;
  }

  getGridOptions() {
    // The card's height depends on its content (empty state, stored brew,
    // live view, custom chart height); a fixed row count let a stored brew
    // overflow into the sections below. Let the row follow the card.
    return { columns: 12, min_columns: 6, rows: "auto", min_rows: 4 };
  }

  // ------------------------------------------------------- chart height

  _setHeightMode(mode) {
    const wasFill = this._heightMode === "fill";
    this._heightMode = mode;
    if (mode !== "fill") this._unwatchViewport();
    if (this._expanded) {
      // Expanded: the chart fills the layer whatever the configured mode;
      // the mode applies again after the collapse.
      if (mode === "fill" && this.isConnected) this._watchViewport();
      this._scheduleFit();
      return;
    }
    // Fill keeps its fitted height across setConfig calls (no flicker).
    if (!(mode === "fill" && wasFill)) {
      this._applyChartHeight(typeof mode === "number" ? mode : CHART_HEIGHT);
    }
    if (mode === "fill" && this.isConnected) {
      this._watchViewport();
      this._scheduleFit();
    }
  }

  _applyChartHeight(h) {
    const changed = h !== this._chartH;
    this._chartH = h;
    if (this._chartBox) this._chartBox.style.height = `${h}px`;
    if (this._card) this._card.classList.toggle("fill", this._fills());
    return changed;
  }

  // Chart fills the height: chart_height: fill, or expanded.
  _fills() {
    return this._heightMode === "fill" || this._expanded;
  }

  // Configured chart height again (after a collapse).
  _restoreHeight() {
    if (this._heightMode === "fill") {
      if (this._card) this._card.classList.add("fill");
      if (this.isConnected) this._watchViewport();
      this._fit();
    } else {
      this._applyChartHeight(typeof this._heightMode === "number" ? this._heightMode : CHART_HEIGHT);
    }
  }

  // Fill mode: grow the chart so the card ends at the bottom of the visible
  // viewport. Only what lies above the chart (card offset, head, stats,
  // legend) and the card's bottom padding count, so the chart's own height
  // never feeds back into the result.
  _fit() {
    this._fitRaf = 0;
    if (!this._fills() || !this._chartBox || !this.isConnected) return;
    const box = this._chartBox.getBoundingClientRect();
    if (this._expanded) {
      // The card has a fixed height: the chart takes what is left of it.
      // (Motion: from the layout, not the drawn rects - a FLIP may move the chart.)
      const c = this._card;
      const pad = parseFloat(getComputedStyle(c).paddingBottom) || 0;
      const fit = Math.max(CHART_HEIGHT_MIN, Math.floor(c.offsetHeight - c.clientTop - this._chartBox.offsetTop - pad));
      if (this._cg) {
        this._cg.H1 = fit; // (the glide ends at the new height)
        return;
      }
      if (this._applyChartHeight(fit)) this._renderChart();
      return;
    }
    if (!box.width && !box.height) return; // hidden (e.g. conditional section)
    // Document coordinates: window scrolling does not change the result.
    const top = box.top + (window.scrollY || 0);
    // Layout viewport: pinch zoom must not shrink the chart.
    const vh = window.innerHeight;
    const padBottom = parseFloat(getComputedStyle(this._card).paddingBottom) || 0;
    const h = Math.max(CHART_HEIGHT, Math.floor(vh - top - padBottom - FILL_MARGIN));
    if (this._applyChartHeight(h)) this._renderChart();
  }

  _scheduleFit() {
    if (!this._fills() || this._fitRaf) return;
    this._fitRaf = requestAnimationFrame(() => this._fit());
  }

  _watchViewport() {
    if (this._fillObs) return;
    window.addEventListener("resize", this._onViewport);
    window.addEventListener("orientationchange", this._onViewport);
    // The card's own size (head/stats change, section shown) and the page
    // layout above it (moves the card) both trigger a refit.
    this._fillObs = new ResizeObserver(() => this._scheduleFit());
    this._fillObs.observe(this);
    this._fillObs.observe(document.documentElement);
  }

  _unwatchViewport() {
    if (this._fitRaf) cancelAnimationFrame(this._fitRaf);
    this._fitRaf = 0;
    if (!this._fillObs) return;
    window.removeEventListener("resize", this._onViewport);
    window.removeEventListener("orientationchange", this._onViewport);
    this._fillObs.disconnect();
    this._fillObs = null;
  }

  connectedCallback() {
    this._build();
    if (this._hass) {
      this._subscribe();
      this._load();
    }
    this._resize = new ResizeObserver((entries) => {
      const w = Math.round(entries[0].contentRect.width);
      if (w && w !== this._width) {
        this._width = w;
        this._renderChart();
      }
    });
    this._resize.observe(this._chartBox);
    this._watchVisible();
    if (this._heightMode === "fill") {
      this._watchViewport();
      this._scheduleFit();
    }
    // (Re)connected: no expansion until the live subscription's snapshot
    // has arrived, then at once without animation (page load or view
    // switch during a brew, edit mode left).
    this._instant = true;
    this._liveKnown = false;
    if (this._hass) this._render();
  }

  disconnectedCallback() {
    this._closeRate(false);
    this._teardownExpansion();
    this._unsubscribe();
    this._cancelRetry();
    if (this._resize) this._resize.disconnect();
    this._unwatchVisible();
    this._unwatchViewport();
    this._setLive(null);
    this._endPourReplay();
    // The pour-over state comes again with the next subscription's snapshot.
    this._pour = null;
    this._pourNote = null;
    this._pourBusy = false;
    this._trackPour({ phase: "idle" }, null);
    this._syncPourClock();
    // The ready state comes again with the next subscription's snapshot.
    this._ready = false;
    this._basicMode = false;
    this._readyDose = null;
    this._readyTarget = null;
    this._readyTargetSource = null;
    this._liveKnown = false;
    if (this._pourRaf) cancelAnimationFrame(this._pourRaf);
    this._pourRaf = 0;
    if (this._raf) cancelAnimationFrame(this._raf);
    this._raf = 0;
    clearTimeout(this._holdTimer);
    this._holdExpanded = false;
    if (this._glideRaf) cancelAnimationFrame(this._glideRaf);
    this._glideRaf = 0;
    this._pending = { stats: false, chart: false };
    clearTimeout(this._noteTimer);
    this._note = null;
    this._settleBrewSwitch();
  }

  // ---- visibility: no loops, clocks or frames for a card nobody sees (a
  // hidden tab, a view that is not shown, a card scrolled away); once it is
  // there again it is drawn at once.
  _visible() {
    return this._inView && !(typeof document !== "undefined" && document.hidden);
  }

  _watchVisible() {
    this._inView = true;
    this._wasVisible = true;
    if (typeof IntersectionObserver === "function" && !this._io) {
      this._io = new IntersectionObserver((entries) => {
        const last = entries[entries.length - 1];
        this._inView = !!last.isIntersecting;
        this._syncVisible();
      });
      this._io.observe(this);
    }
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
      document.addEventListener("visibilitychange", this._onVisibility);
    }
  }

  _unwatchVisible() {
    if (this._io) this._io.disconnect();
    this._io = null;
    if (typeof document !== "undefined" && typeof document.removeEventListener === "function") {
      document.removeEventListener("visibilitychange", this._onVisibility);
    }
  }

  _syncVisible() {
    const visible = this._visible();
    if (visible === this._wasVisible) return;
    this._wasVisible = visible;
    if (!visible) {
      if (this._raf) cancelAnimationFrame(this._raf);
      this._raf = 0;
      if (this._pourRaf) cancelAnimationFrame(this._pourRaf);
      this._pourRaf = 0;
      if (this._clock) clearInterval(this._clock);
      this._clock = null;
      if (this._pourClock) clearInterval(this._pourClock);
      this._pourClock = null;
      this._pending = { stats: false, chart: false };
      return;
    }
    // Back: the clocks again, and the picture once at the state it has now.
    if (this._live && !this._clock) this._clock = setInterval(() => this._schedule(true, false), 100);
    this._syncPourClock();
    if (this._live) {
      this._schedule(true, true);
    } else if (this._pourView()) {
      this._renderPourView(true);
      this._pourKick();
    } else if (this._built && this._readyView()) {
      this._renderLiveStats();
      this._renderChart();
    }
  }

  _t(key) {
    return STRINGS[lang(this._hass)][key];
  }

  // ------------------------------------------------------------------ data

  _subscribe() {
    if (!this._hass) return;
    const conn = this._hass.connection;
    const scale = scaleOf(this._config);
    // The websocket library resubscribes by itself after a reconnect;
    // anything saved or corrected meanwhile was missed: reload then.
    if (this._readyConn !== conn) {
      if (this._readyConn) this._readyConn.removeEventListener("ready", this._onReady);
      conn.addEventListener("ready", this._onReady);
      this._readyConn = conn;
    }
    // Each subscription separately: only a missing one is (re)made.
    if (!this._unsub) {
      this._unsub = this._track("_unsub", conn.subscribeMessage((msg) => this._onUpdate(msg), {
        type: `${DOMAIN}/subscribe_brews`,
        ...scale,
      }));
    }
    if (!this._liveUnsub) {
      this._liveIdles = 0;
      this._liveUnsub = this._track("_liveUnsub", conn.subscribeMessage((msg) => this._onLive(msg), {
        type: `${DOMAIN}/subscribe_live`,
        ...scale,
      }));
    }
  }

  _track(key, promise) {
    // A failed subscribe frees its slot and is retried with backoff.
    const tracked = Promise.resolve(promise).then(
      (unsub) => {
        if (this[key] === tracked) this._retrySucceeded();
        return unsub;
      },
      () => {
        if (this[key] === tracked) {
          this[key] = null;
          this._scheduleRetry();
        }
        return null;
      }
    );
    return tracked;
  }

  _scheduleRetry() {
    if (this._retryTimer || !this.isConnected) return;
    const delay = RETRY_MS[Math.min(this._retryCount, RETRY_MS.length - 1)];
    this._retryCount++;
    this._retryTimer = setTimeout(() => {
      this._retryTimer = null;
      this._retry();
    }, delay);
  }

  _retrySucceeded() {
    // Backoff starts over once nothing is failing any more.
    if (
      !this._retryTimer &&
      this._unsub &&
      this._liveUnsub &&
      this._brews !== null &&
      !this._brewFailed
    ) {
      this._retryCount = 0;
    }
  }

  _retryNow() {
    this._cancelRetry();
    this._retryCount = 0;
    this._retry();
  }

  _retry() {
    if (!this.isConnected || !this._hass) return;
    const failed =
      !this._unsub || !this._liveUnsub || this._brews === null || this._brewFailed;
    if (!failed) return;
    this._subscribe();
    if (this._brews === null) this._load();
    else if (this._brewFailed) this._fetchBrew();
  }

  _cancelRetry() {
    clearTimeout(this._retryTimer);
    this._retryTimer = null;
  }

  _unsubscribe() {
    this._cancelRetry();
    this._retryCount = 0;
    if (this._readyConn) {
      this._readyConn.removeEventListener("ready", this._onReady);
      this._readyConn = null;
    }
    for (const key of ["_unsub", "_liveUnsub"]) {
      const pending = this[key];
      this[key] = null;
      if (pending) pending.then((unsub) => unsub && unsub()).catch(() => {});
    }
  }

  // ------------------------------------------------------------------ live

  _onLive(msg) {
    if (!msg || !msg.type) return;
    if (msg.type === "live_start") {
      this._liveKnown = true;
      this._setLive({
        startTs: msg.start_ts,
        dose: msg.dose,
        points: (msg.points || []).slice(),
        // 1.2.0a1: pressure keys exist only with a working sensor.
        pressureOn: "pressure_points" in msg || "max_pressure" in msg || "pressure" in msg,
        pressurePts: (msg.pressure_points || []).slice(),
        pressurePeak: null,
        maxPressure: msg.max_pressure != null ? Number(msg.max_pressure) : null,
        rev: 0, // counts what changes the drawn curves (points, open point, pump power, pressure)
        openPt: null, // the still open bucket (provisional last point)
        power: [], // pump power points [t, %] (the deltas' sum)
        measured: null, // measured pump power points [t, %] (null: no sensor)
        powerRev: 0,
        throttleRaw: null,
        throttle: null,
        flowPhases: [],
        pressurePhases: [],
        phases: [], // the profile run's phase changes so far [t, index, name, reason] (``profile_phases``, profile time like the power)
        phaseCount: null, // the number of phases of the profile (``profile_phase_count``)
        display: new LiveDisplay(this._smoothing),
      });
      this._livePressurePeak(this._live.pressurePts);
      // (The first message carries ``power_reset``: the whole power list.)
      this._applyLiveValues(msg);
      // Motion: from the ready view the axes glide from its range (no snap).
      if (!this._instant && this._ready && !this._liveAxes) {
        const at = (v) => ({ cur: v, target: v, from: v, t0: null });
        const grid = this._liveStartGrid();
        this._liveAxes = { t: at(LIVE_MIN.t), f: at(grid.fAxis.max), w: at(LIVE_MIN.w), grid };
      }
      this._growAxes(!!this._instant);
      this._live.drawT = this._live.points.length ? this._live.points[this._live.points.length - 1][0] : 0;
      this._liveArrived(msg, false);
      // Opened mid-brew: the end starts where the clock puts it (the newest
      // point minus the lag), not at the newest point, where it would stand.
      const lv = this._live;
      if (lv.clockBase != null && !lv.replay && !reducedMotion() && lv.points.length) {
        const goal = (performance.now() - lv.clockBase) / 1000 - REVEAL_LAG - LIVE_PUSH_S;
        lv.drawT = Math.max(lv.points[0][0], Math.min(lv.drawT, goal));
      }
      this._hover = null;
      this._render();
      // (An end behind the newest point is on its way to it: frames.)
      if (lv.drawT < (lv.openPt ? lv.openPt[0] : lv.points.length ? lv.points[lv.points.length - 1][0] : 0)) this._schedule(false, true);
    } else if (msg.type === "live_points") {
      // Start missed (wait for the next subscribe), or a replay is showing.
      if (!this._live || this._live.replay) return;
      const pts = msg.points || [];
      // 0.7.0b6: frames that came in a backlog (held back, then delivered
      // at once) were placed back at their scale time: the points from
      // replace_from on are replaced by this message's points. Live points
      // are otherwise never changed once drawn.
      if (msg.replace_from != null) {
        const live = this._live.points;
        let cut = live.length;
        while (cut > 0 && live[cut - 1][0] >= msg.replace_from) cut--;
        live.splice(cut);
        this._live.rev++;
        // Displayed points before the cut stay; the rest is computed anew.
        this._live.display.reset();
        this._live.axScan = 0;
      }
      for (const p of pts) this._live.points.push(p);
      if (msg.pressure_points) {
        this._live.pressureOn = true;
        for (const p of msg.pressure_points) this._live.pressurePts.push(p);
        this._livePressurePeak(msg.pressure_points);
      }
      // A compact stream leaves out what did not change (absent: unchanged).
      const phaseChanged = "phase" in msg && msg.phase !== this._live.phase;
      if (pts.length || msg.pressure_points) this._live.rev++;
      this._applyLiveValues(msg);
      this._liveArrived(msg, true);
      this._growAxes(false);
      const redraw = pts.length > 0 || phaseChanged || this._live.chartDirty || !!(msg.pressure_points && msg.pressure_points.length);
      this._live.chartDirty = false;
      this._schedule(true, redraw);
    } else if (msg.type === "live_end") {
      const live = this._live;
      const wasLive = !!live;
      this._setLive(null);
      if (msg.brew_id && msg.brew) {
        // Show the stored brew at once (live points as a stand-in profile
        // until the stored one is fetched), no flash of the previous brew.
        const brews = (this._brews || []).filter((b) => b.id !== msg.brew_id);
        if (this._total && brews.length === (this._brews || []).length) this._total++;
        this._brews = [msg.brew, ...brews];
        this._cache.set(msg.brew_id, {
          ...msg.brew,
          profile: live ? live.points : [],
          ...(live && live.pressureOn ? { pressure: live.pressurePts } : {}),
          // The summary has no measured trace (it comes with the detail): keep
          // the live one so the stored view still draws it meanwhile.
          ...(live && Array.isArray(live.measured) && live.measured.length && msg.brew.throttle
            ? { throttle: { ...msg.brew.throttle, power_measured: live.measured } }
            : {}),
          provisional: true,
        });
      } else if (msg.brew_id) {
        this._cache.delete(msg.brew_id);
      } else if (wasLive && msg.reason !== "unloaded") {
        this._showNote(this._t(`discard_${msg.reason}`) || this._t("discarded"));
      }
      // The stored brew, or back to the previous latest one.
      this._index = 0;
      // Motion: the result first morphs in the expanded layer and is shown
      // large for a moment (MOTION.HOLD_MS); then the card collapses.
      if (wasLive && msg.brew_id && msg.brew && this._expanded && this._xPhase !== "collapsing" && this._motionOn()) {
        this._holdExpanded = true;
        clearTimeout(this._holdTimer);
        this._holdTimer = setTimeout(() => {
          this._holdExpanded = false;
          this._render();
        }, mt(MOTION.MOVE_MS) + mt(MOTION.HOLD_MS));
      }
      this._render();
      this._load(null);
    } else if (msg.type === "live_ready") {
      const ready = !!msg.ready;
      const dose = ready && msg.dose != null ? msg.dose : null;
      const target = ready && msg.target != null ? msg.target : null;
      const targetSource = ready && msg.target_source != null ? msg.target_source : null;
      const known = this._liveKnown;
      this._liveKnown = true;
      const basic = msg.basic_mode === true;
      const basicChanged = basic !== this._basicMode;
      this._basicMode = basic;
      // With expand_when_active, "Prepare brew" turned on ends a replay so
      // the ready view shows and the card expands. Without it: unchanged.
      const endReplay =
        ready &&
        this._config.expand_when_active === true &&
        !!((this._live && this._live.replay) || this._preplay);
      if (endReplay) {
        this._setLive(null);
        this._endPourReplay();
      }
      if (
        endReplay ||
        !known ||
        basicChanged ||
        ready !== this._ready ||
        dose !== this._readyDose ||
        target !== this._readyTarget ||
        targetSource !== this._readyTargetSource
      ) {
        this._ready = ready;
        this._readyDose = dose;
        this._readyTarget = target;
        this._readyTargetSource = targetSource;
        // "Prepare brew" on with a pour-over recipe chosen: the server's
        // pour-over view takes the card, the replay of a stored brew ends.
        if (this._preplay && this._pourServerView()) {
          this._endPourReplay();
          this._hover = null;
        }
        // Only the empty ready view changes; a live brew goes on.
        if (!this._live) {
          this._hover = null;
          this._render();
        }
      }
      // live_ready closes the snapshot a new subscription starts with;
      // from now on (de)activation is animated.
      this._instant = false;
    } else if (msg.type === "live_pour") {
      this._onPour(msg);
    } else if (msg.type === "live_idle") {
      // A new subscription starts with live_idle: the pour-over state, if
      // there is one, follows (live_pour) and is not taken from before.
      if (this._pour) {
        this._pour = null;
        this._trackPour({ phase: "idle" }, null);
        this._syncPourClock();
        this._render();
      }
      // Not yet known: the ready state follows in live_ready.
      const resubscribed = this._liveIdles++ > 0;
      if (this._live && !this._live.replay) {
        // Missed the end (e.g. websocket reconnect): back to the history.
        this._setLive(null);
        this._index = 0;
        this._resync();
      } else if (resubscribed) {
        this._resync();
      }
    }
  }

  // The play / stop button of the navigation and the replay look of the nav.
  _syncReplayButton() {
    const e = this._els;
    const replaying = !!((this._live && this._live.replay) || this._preplay);
    const replayLabel = this._t(replaying ? "replay_stop" : "replay_start");
    if (e.replay.title !== replayLabel) e.replay.title = replayLabel;
    setAttr(e.replay, "aria-label", replayLabel);
    const icon = replaying ? ICON_STOP : ICON_PLAY;
    if (this._replayIconD !== icon) {
      const svg = this._replayIconD && this._motionOn() ? e.replayIcon.ownerSVGElement : null;
      if (svg) this._crossfade(svg, () => setAttr(e.replayIcon, "d", icon), { from: "scale(0.8)" });
      else setAttr(e.replayIcon, "d", icon);
      this._replayIconD = icon;
    }
    this._navMorph(replaying);
    const del = this._t("delete");
    if (e.del.title !== del) e.del.title = del;
    setAttr(e.del, "aria-label", del);
  }

  _syncBasicHint() {
    const e = this._els;
    if (!e || !e.basicHint) return; // test doubles without it
    e.basicHint.textContent = this._basicMode ? this._t("basic_mode_hint") : "";
    e.basicHint.classList.toggle("hidden", !this._basicMode || !(this._live || this._readyView()) || this._pourView());
  }

  // ---------------------------------------------------- pour-over guidance

  // live_pour (1.1.0): the whole pour-over state in one message. The server's
  // state wins at every message; between messages only the clock texts run on.
  _onPour(msg) {
    const was = this._pour;
    if (!msg.phase || msg.phase === "idle") {
      // No pour-over recipe chosen any more: the espresso view comes back.
      if (!was) return;
      this._pour = null;
      this._pourNote = null;
      this._trackPour({ phase: "idle" }, null);
      this._syncPourClock();
      this._hover = null;
      this._render();
      return;
    }
    // A note about a finish that failed belongs to that phase only.
    if (!was || was.phase !== msg.phase) this._pourNote = null;
    this._pour = { ...msg, recvAt: performance.now() };
    this._trackPour(msg, was);
    // A pour-over that begins (countdown, running) ends a replay, like a real
    // espresso brew does: the guidance shows.
    if ((msg.phase === "running" || msg.countdown === true) && this._live && this._live.replay) {
      this._setLive(null);
      this._hover = null;
    }
    // The same for the replay of a stored pour-over brew: any pour-over view
    // that takes over ends it. Other messages leave it as it is.
    if (this._preplay && (msg.phase === "running" || msg.countdown === true || this._pourServerView())) {
      this._endPourReplay();
      this._hover = null;
    }
    this._syncPourClock();
    // The run ended (D56): like after an espresso brew (live_end) the card
    // goes back to the history, the stored brew on top. brew_id null: no
    // brew was stored (one calm note, like a discarded espresso brew).
    const ended = !!was && was.phase === "running" && (msg.phase === "done" || msg.phase === "ready");
    if (ended) {
      this._hover = null;
      const lost = msg.end_reason === "lost" || msg.end_reason === "timeout";
      if (msg.phase === "done" && msg.brew_id) this._cache.delete(msg.brew_id);
      if (msg.phase === "done" && lost) {
        // The stored brew does not keep the reason: said once here.
        this._showNote(this._t(`pv_end_${msg.end_reason}`));
      } else if (msg.discarded) {
        this._showNote(this._t(`pv_discard_${msg.discarded}`) || this._t("discarded"));
      } else if (msg.phase === "done" && !msg.brew_id) {
        this._showNote(this._t("discarded"));
      }
      this._index = 0;
      // Motion: as at an espresso brew's end, the result stays large for a moment (MOTION.HOLD_MS), then the card collapses.
      if (msg.phase === "done" && msg.brew_id && this._expanded && this._xPhase !== "collapsing" && this._motionOn()) {
        this._holdExpanded = true;
        clearTimeout(this._holdTimer);
        this._holdTimer = setTimeout(() => {
          this._holdExpanded = false;
          this._render();
        }, mt(MOTION.MOVE_MS) + mt(MOTION.HOLD_MS));
        // (The stored brew shows as soon as it is loaded - once, not the previous brew first.)
        this._load(null);
        return;
      }
      this._render();
      this._load(null);
      return;
    }
    // The whole content only when what the card shows changed (another
    // phase or view); a state update of the same view is the figures and the
    // chart (the clock texts and the frames do the rest).
    const sameView =
      !!was && was.phase === msg.phase && (was.countdown === true) === (msg.countdown === true) && this._pourViewShown === this._pourView() && this._pourView();
    if (sameView) this._renderPourView(true);
    else this._render();
  }

  // A pour-over recipe is chosen (live_pour in any phase but idle).
  _pourChosen() {
    const p = this._pour;
    return !!p && !!p.phase && p.phase !== "idle";
  }

  // The guidance takes the card like the espresso live view does: while a
  // run goes on, and before it while "Prepare brew" is on or the countdown
  // counts (the pour-over ready view instead of the espresso one). A weighed
  // dose alone (phase dose) does not: it shows the same as a dose number,
  // and only with "Prepare brew". Otherwise - and after the end (done) - the
  // history shows.
  _pourView() {
    return !!this._preplay || this._pourServerView();
  }

  // The server's state (live_pour) asks for the guidance.
  _pourServerView() {
    const p = this._pour;
    if (!this._pourChosen() || this._live) return false;
    return p.phase === "running" || ((p.phase === "ready" || p.phase === "dose") && (this._ready || p.countdown === true));
  }

  // What the pour-over view reads: the replay's own state while a stored
  // brew plays, else the server's (live_pour). The replay never touches
  // this._pour.
  _pourSrc() {
    return this._preplay ? this._preplay.p : this._pour;
  }

  // Where the curve and the "water first seen" marks live (the replay's own).
  _pourTrack() {
    return this._preplay || this;
  }

  // The countdown before the brew time: {left, total} in seconds, the left
  // run on from the message's arrival; null without one. It comes with both
  // starts (the scale's timer and the Brew switch); the card only follows the
  // backend's flag, and the run begins when the backend says so.
  _pourCountdown(p = this._pourSrc()) {
    if (!p || p.countdown !== true || p.phase === "running" || p.phase === "idle" || this._pourNoDose(p)) return null;
    const total = Number(p.countdown_total);
    const left0 = Number(p.countdown_left);
    if (!(total > 0) || !Number.isFinite(left0)) return null;
    // Like the running clock: never more than 1 s ahead of the last message.
    const left = Math.max(0, left0 - Math.min(1, Math.max(0, (performance.now() - (p.recvAt || 0)) / 1000)));
    return { left, total };
  }

  // No dose to guide by (ADR 0064, 4; the backend's ``dose_missing``, ready
  // phase; a message of the dose phase that still carries it counts too): no
  // plan, no targets, no countdown, only the hint.
  _pourNoDose(p = this._pourSrc()) {
    return !!p && p.dose_missing === true && (p.phase === "ready" || p.phase === "dose");
  }

  // Counts as "active" (expand_when_active): the guidance is showing (the
  // replay of a stored brew is not).
  _pourActive() {
    return !this._preplay && this._pourView();
  }

  _syncPourClock() {
    const want = this._pourView() && this._visible() && (this._pourSrc().phase === "running" || !!this._pourCountdown());
    if (want && !this._pourClock) {
      // The texts follow the clock every 100 ms. The chart follows it every
      // frame (_pourFrame: the now-line stands at the running clock, also when
      // no message arrives); with reduced motion it stays at once a second.
      this._pourClock = setInterval(() => {
        const p = this._pourSrc();
        const cd = this._pourCountdown();
        const sec = cd ? -Math.ceil(cd.left * 10) : p ? Math.floor((Number(p.elapsed) || 0) + (performance.now() - (p.recvAt || 0)) / 1000) : 0;
        // The replay's figures follow its clock at the same pace.
        if (this._preplay) this._pourReplayStep();
        const chart = reducedMotion() && sec !== this._pourChartSec;
        this._pourChartSec = sec;
        this._renderPourView(chart);
        this._pourKick();
      }, 100);
    } else if (!want && this._pourClock) {
      clearInterval(this._pourClock);
      this._pourClock = null;
    }
    if (want) this._pourKick();
  }

  // ---- frames of the pour-over chart (like the espresso chart's _frame)

  // Asks for one frame; none with reduced motion (the chart then moves at
  // the messages and once a second) or without a pour-over view.
  _pourKick() {
    if (this._pourRaf || reducedMotion() || typeof requestAnimationFrame !== "function" || !this._pourView() || !this._visible()) return;
    this._pourRaf = requestAnimationFrame(() => this._pourFrame());
  }

  // One frame: the curve's end and the axes move on, the chart is drawn at
  // the clock; the next frame follows only while something still moves (the
  // clock runs, the end or an axis has not arrived). Nothing runs for the
  // ready view without a countdown or for a stored brew; a hidden tab gets no
  // frames from the browser.
  _pourFrame() {
    this._pourRaf = 0;
    if (!this._pourView()) return;
    const moving = this._pourAdvance();
    this._renderChart();
    const p = this._pourSrc();
    if (moving || p.phase === "running" || this._pourCountdown(p)) this._pourKick();
  }

  // Moves the drawn end of the curve and the axes one step; true while one
  // moves. The curve's end follows the clock (see _pourFollowLive and
  // _pourReplayEnd).
  _pourAdvance() {
    const tr = this._pourTrack();
    const rev = tr._pourRev || (tr._pourRev = { drawT: null });
    const before = rev.drawT;
    if (this._preplay) rev.drawT = this._pourReplayEnd();
    else this._pourFollowLive(rev, tr._pourPts);
    let moving = rev.drawT !== before;
    return moving;
  }

  // The live curve's end (pour-over): see _followEnd. No signal: it stays at
  // the newest point, nothing is guessed ahead. Reduced motion: the newest
  // point at once.
  _pourFollowLive(rev, pts) {
    const p = this._pour;
    if (!pts.length || !p || p.phase !== "running") return;
    const newest = pts[pts.length - 1][0];
    if (reducedMotion()) {
      rev.drawT = newest;
      return;
    }
    const now = performance.now();
    // (The anchor is the earliest start the messages imply: see _clockAnchor.)
    rev.clockBase = this._clockAnchor(rev.clockBase, (p.recvAt || 0) - (Number(p.elapsed) || 0) * 1000);
    const clock = (now - rev.clockBase) / 1000;
    this._followEnd(rev, newest, clock, now, pts[0][0], (this._pourStep || POUR_PROFILE_STEP) + REVEAL_LAG);
  }

  // The live curve's end, espresso and pour-over alike: the clock minus a lag,
  // never past the newest point and never back. The lag covers what was seen
  // between two newest points (so the end does not catch up with the newest
  // point and wait: a stop at every batch); a shorter lag is reached by
  // running a little faster, not by a jump. `first`: where an end that has no
  // place yet starts; `seen0`: what the lag is before anything was seen.
  _followEnd(rev, newest, clock, now, first, seen0) {
    // (A clock that is behind never leaves the end further than the limit behind.)
    const goal = Math.max(newest - REVEAL_MAX_LAG, Math.min(newest, clock - this._liveLag(rev, seen0)));
    const from = rev.drawT;
    if (from == null) {
      rev.drawT = Math.max(first, goal);
    } else {
      const dt = rev.lastFrame == null ? 0 : Math.min(0.1, (now - rev.lastFrame) / 1000);
      // Far behind (a hidden tab): no crawling.
      const start = Math.max(from, goal - REVEAL_MAX_LAG);
      // (A lag that has just grown leaves the goal behind the end: it creeps on, never stands.)
      rev.drawT = Math.max(from, goal > from ? Math.min(goal, start + dt * 1.5) : Math.min(newest, from + dt * REVEAL_CREEP));
    }
    rev.lastFrame = now;
  }

  // The brew clock's anchor (the performance time of the brew's start): every
  // message implies one (its arrival minus its elapsed time), but a late
  // arrival or a rounded elapsed time would put the clock back, and the timer
  // that stands still after the auto-stop's cut would stop it. So the anchor
  // only ever moves to an earlier start: the clock keeps running locally and
  // never steps back within a brew. A new brew starts a new anchor.
  _clockAnchor(old, implied) {
    return old == null ? implied : Math.min(old, implied);
  }

  // How far behind the newest point the live curve's end runs, in seconds.
  _liveLag(rev, seen0) {
    const seen = rev.stale && rev.stale.length ? Math.max(...rev.stale) : seen0;
    return Math.min(REVEAL_MAX_LAG, seen + POUR_LAG_MARGIN);
  }

  // A newest point has come (`elapsed`: the clock of its message): how late it
  // was is what the lag has to cover.
  _liveObserve(rev, newest, elapsed) {
    if (rev.seenT != null && newest > rev.seenT + 1e-6) {
      const late = (Number(elapsed) || 0) - rev.seenT;
      // (A long pause - no signal - says nothing about the usual spacing.)
      if (late > 0 && late <= REVEAL_MAX_LAG) rev.stale = (rev.stale || []).concat(late).slice(-POUR_LAG_SAMPLES);
    }
    rev.seenT = newest;
  }

  _pourLag(rev) {
    return this._liveLag(rev, (this._pourStep || POUR_PROFILE_STEP) + REVEAL_LAG);
  }

  _pourObserve(rev, pts, msg) {
    if (!pts.length) return;
    this._liveObserve(rev, pts[pts.length - 1][0], msg.profile ? null : msg.elapsed);
  }

  // The replay's drawn end: its clock (the stored points are all known, the
  // curve is interpolated between them), no further than the last point.
  _pourReplayEnd() {
    const r = this._preplay;
    if (!r || !r.src.length) return null;
    return Math.min(Math.max(0, (performance.now() - r.startedAt) / 1000), r.src[r.src.length - 1][0]);
  }

  // The pour-over chart's geometry as drawn: the target geometry (_pourGeometryRaw) glides
  // like the espresso chart's (_glideGeometry): another view's scales, the
  // countdown's start of the time axis, a range that has to grow.
  _pourGeometry(spec, width) {
    return this._glideGeometry(this._pourGeometryRaw(spec, width));
  }

  // The target geometry of the pour-over chart: its scales by the shared rules
  // (pourAxes). A replay keeps the stored brew's scales (its curves stay as a
  // ghost), as the espresso replay does.
  _pourGeometryRaw(spec, width) {
    const chartH = this._chartHGoal != null ? this._chartHGoal : this._chartH;
    const r = this._preplay;
    const axesSpec = r ? { mode: "history", steps: spec.steps, zeit: spec.zeit, pts: r.src, end: finiteNum(Number(r.brew.duration)) ? Number(r.brew.duration) : r.end } : spec;
    const raw = pourGeometryRaw(axesSpec, width, chartH);
    // (Stored brew and its replay are one view: same id, no scale change; a swipe between stored brews does not glide.)
    const id = r ? (r.brew.id || refId(r.brew)) : this._brews && this._brews[this._index] ? this._brews[this._index].id : "";
    raw.mode = spec.mode === "history" || r ? `stored:${id}` : `pour:${spec.mode}`;
    return raw;
  }

  // Seconds as m:ss.
  _mmss(sec) {
    const n = Math.max(0, Math.floor(Number(sec) || 0));
    return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
  }

  // Grams of the guidance: whole numbers.
  _g(v) {
    return v == null || !Number.isFinite(Number(v)) ? "–" : this._fmt(Math.round(Number(v)), 0);
  }

  // Keeps what the guidance needs from the messages: the curve so far (the
  // snapshot's ``profile``, then every message's newest ``point``) and when
  // water was first seen flowing in each pour (the clock of "paused" and
  // "LIVE").
  _trackPour(msg, was) {
    if (msg.phase !== "running") {
      this._pourPts = [];
      this._pourRev = { drawT: null };
      this._pourNowMax = null;
      this._pourSeen = {};
      this._pourStep = POUR_PROFILE_STEP;
      this._pourStartMs = null;
      return;
    }
    if (!was || was.phase !== "running") {
      this._pourPts = [];
      this._pourRev = { drawT: null };
      this._pourNowMax = null;
      this._pourSeen = {};
      this._pourStep = POUR_PROFILE_STEP;
      this._pourStartMs = Date.now() - (Number(msg.elapsed) || 0) * 1000;
    }
    if (Array.isArray(msg.profile)) {
      // The curve since t0 (the first running message, a snapshot): it
      // replaces what the card has; its spacing tells the backend's step.
      this._pourPts = [];
      this._pourSeen = {};
      this._pourStep = pourStepOf(msg.profile);
      for (const pt of msg.profile) this._addPourPoint(pt);
    } else if (msg.point) {
      this._addPourPoint(msg.point);
    }
    // The end of the drawn curve (at once for the first point of a run, else
    // on its way with the frames) and how late the newest point came.
    this._pourObserve(this._pourRev, this._pourPts, msg);
    this._pourFollowLive(this._pourRev, this._pourPts);
    if (finiteNum(msg.flow) && msg.flow >= POUR_FLOW_ACTIVE && msg.pour != null) {
      if (this._pourSeen[msg.pour] == null) this._pourSeen[msg.pour] = Number(msg.elapsed) || 0;
    }
  }

  _addPourPoint(pt, tr = this, p = this._pour) {
    if (!Array.isArray(pt) || pt.length < 3 || !pt.slice(0, 3).every(finiteNum)) return;
    const pts = tr._pourPts;
    const step = tr._pourStep || POUR_PROFILE_STEP;
    const last = pts.length ? pts[pts.length - 1] : null;
    const point = [pt[0], pt[1], pt[2]];
    if (last && point[0] < last[0] - 1e-6) return; // older than the curve
    tr._pourN = (tr._pourN || 0) + 1; // (what the chart's paths are made from changed)
    if (last && Math.floor(point[0] / step) === Math.floor(last[0] / step)) pts[pts.length - 1] = point;
    else pts.push(point);
    if (point[2] >= POUR_FLOW_ACTIVE && p) {
      const k = pourStepAt(this._pourPlan(p.steps), point[0]) + 1;
      if (tr._pourSeen[k] == null) tr._pourSeen[k] = point[0];
    }
    // Like the backend (D95): past 800 points every other point goes and the
    // step doubles, so the old part is thinned once and later points keep the
    // coarser step (an even spacing, however long the run).
    if (pts.length > POUR_PROFILE_RUN_POINTS) {
      tr._pourPts = pts.filter((_, i) => i % 2 === 0 || (i === pts.length - 1 && (pts.length - 1) % 2));
      tr._pourStep = step * 2;
    }
  }

  // The pours of a state or of a stored brew as guidance / chart input.
  _pourPlan(steps) {
    return (Array.isArray(steps) ? steps : []).map((s, i) => ({
      n: s.n != null ? s.n : i + 1,
      start: finiteNum(Number(s.start)) ? Number(s.start) : 0,
      target: finiteNum(Number(s.target)) ? Number(s.target) : 0,
      band: pourBandOf(s.flow_min, s.flow_max),
      min: s.flow_min,
      max: s.flow_max,
    }));
  }

  // [min, max] of the target time, or null.
  _pourZeit(w) {
    return w && finiteNum(w.min) && finiteNum(w.max) ? [w.min, w.max] : null;
  }

  // Kind of coffee the card shows right now: "pourover" or "espresso" (D96).
  _kind() {
    if (this._pourView()) return "pourover";
    if (this._live && !this._live.replay) return "espresso";
    if (this._readyView()) return "espresso";
    const shown = this._brews && this._brews[this._index];
    if (shown) return this._isPourBrew(shown) ? "pourover" : "espresso";
    return this._pourChosen() && !this._live ? "pourover" : "espresso";
  }

  _titleText() {
    return this._t(this._kind() === "pourover" ? "title_pourover" : "title");
  }

  // What to do before the pour starts (ADR 0065): the run starts only with
  // the scale's timer or the Brew switch (each with the countdown), never
  // from the weight - the one hint for the ready and the dose phase.
  _pourHint() {
    return this._t("pv_hint_start");
  }

  _pourStartText() {
    const ms = this._preplay ? this._preplay.startMs : this._pourStartMs;
    if (!ms) return "";
    // (Formatting a date is slow: the text of a start is made once.)
    const language = lang(this._hass);
    const c = this._startText;
    if (c && c.ms === ms && c.language === language) return c.text;
    const text = new Date(ms).toLocaleString(language, {
      weekday: "short",
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
    this._startText = { ms, language, text };
    return text;
  }

  // "Bean · Grind" (names give way) and the figures that follow, like the
  // espresso info line; "" without anything.
  _pourDetailHtml(bean, grindText, items) {
    const sep = '<span class="sep"> · </span>';
    const lead = [];
    if (bean) {
      const b = escapeHtml(bean);
      lead.push(`<span class="brew-bean" title="${b}"${nameFloor(bean)}>${b}</span>`);
    }
    if (grindText) lead.push(`<span class="brew-grind">${escapeHtml(grindText)}</span>`);
    const rest = items.filter(Boolean).map((s) => (typeof s === "object" ? s.html : `<span>${escapeHtml(s)}</span>`));
    const leadHtml = lead.length ? `<span class="detail-lead">${lead.join(sep)}</span>` : "";
    const restHtml = rest.length
      ? `<span class="detail-metrics">${(lead.length ? [sep] : []).concat(rest.join(sep)).join("")}</span>`
      : "";
    return leadHtml + restHtml;
  }

  _pourRatioText(ratio) {
    return ratio == null ? "" : `1:${this._fmt(ratio, ratio % 1 ? 1 : 0)}`;
  }

  _pourStat(cls, label, value, unit, note, vcls) {
    return `
      <div class="stat ${cls}">
        <div class="label">${label}</div>
        <div class="value${vcls ? ` ${vcls}` : ""}">${value}${unit ? `<span class="unit">${unit}</span>` : ""}</div>
        <div class="stat-note">${note || ""}</div>
      </div>`;
  }

  // The legend of the pour-over chart; the band key only with a band.
  _pourLegendHtml(plan) {
    const t = (k) => this._t(k);
    const key = (cls, text, swatch = '<span class="swatch"></span>') =>
      `<span class="key ${cls}">${swatch}<span class="key-text">${text}</span></span>`;
    return (
      key("flow", `${t("pv_flow")} (g/s)`) +
      key("weight", `${t("weight")} (g)`) +
      key("target", `${t("pv_target")} (g)`) +
      (plan.some((s) => s.band) ? key("band", `${t("pv_band")} (g/s)`, '<span class="box"></span>') : "")
    );
  }

  // Spec of the pour-over chart for what the card shows, or null (the
  // espresso chart then): the guidance (ready / dose / running) and a stored
  // pour-over brew with its pours.
  _pourChartSpec() {
    if (this._pourView()) {
      const p = this._pourSrc();
      const steps = this._pourPlan(p.steps);
      if (!steps.length || this._pourNoDose(p)) return null;
      const zeit = this._pourZeit(p.time_window);
      const cd = this._pourCountdown(p);
      // (A countdown hidden because water goes in keeps the live layout: no flicker back to the ready table.)
      if ((p.phase === "ready" || p.phase === "dose") && p.countdown !== true) {
        this._pourNowMax = null;
        return { mode: "ready", steps, zeit, pts: [] };
      }
      const running = p.phase === "running";
      // The curve up to its drawn end (it glides after the newest point like
      // the espresso line; no frame yet: all of it).
      const tr = this._pourTrack();
      // (The replay knows its curve beforehand: all stored points, the end at its clock.)
      const pts = running
        ? this._preplay
          ? this._visiblePts(this._preplay.src, this._pourReplayEnd())
          : this._visiblePts(tr._pourPts, tr._pourRev ? tr._pourRev.drawT : null)
        : [];
      const last = pts.length ? pts[pts.length - 1] : null;
      // All known points and the shown end: the chart's paths take them whole, a clip shows up to the end.
      const curve = running
        ? this._preplay
          ? { pts: this._preplay.src, rev: 0, end: this._pourReplayEnd() }
          : { pts: tr._pourPts, rev: tr._pourN || 0, end: tr._pourRev ? tr._pourRev.drawT : null }
        : null;
      // The line stands at the running clock (elapsed + the local clock since
      // the message), the markers at the curve's end (T2-6). It never goes
      // back behind a place it has shown: a message with an older clock waits.
      const clock = running ? (Number(p.elapsed) || 0) + Math.max(0, (performance.now() - (p.recvAt || 0)) / 1000) : 0;
      const lineAt = (t) => (this._pourNowMax = Math.max(t, this._pourNowMax == null ? -Infinity : this._pourNowMax));
      // The countdown: an empty phase before 0:00, the line standing at minus the seconds left.
      if (cd) return { mode: "live", steps, zeit, pts: [], now: [lineAt(-cd.left), 0, 0], cur: 0, pre: cd.total, preLeft: cd.left };
      // The weight beside the line is the one of the "Poured" card (the state's
      // water); the pace beside it is the curve's value at its end (the marker).
      const water = running ? Number(p.water) || 0 : 0;
      const flow = running && finiteNum(p.flow) ? p.flow : 0;
      const now = last
        ? [lineAt(Math.max(clock, last[0])), last[1], last[2], last[0], water]
        : [lineAt(clock), water, flow, null, water];
      return { mode: "live", steps, zeit, pts, curve, now, cur: running && p.pour ? p.pour - 1 : 0, ...(this._preplay ? { replay: true } : {}) };
    }
    this._pourNowMax = null;
    if (this._live || this._readyView()) return null;
    const summary = this._brews && this._brews[this._index];
    if (!this._isPourBrew(summary)) return null;
    const steps = this._pourPlan(summary.pours);
    if (!steps.length) return null;
    const stored = this._cache.get(summary.id);
    return {
      mode: "history",
      steps,
      zeit: this._pourZeit(summary.time_window),
      pts: stored && Array.isArray(stored.profile) ? stored.profile.filter((q) => Array.isArray(q) && q.length >= 3) : [],
      end: summary.duration,
    };
  }

  _pourChartLabels() {
    return {
      zone: this._t("pv_window"),
      end: this._t("pv_end"),
      aria: `${this._t("pv_flow")} / ${this._t("weight")} / ${this._t("pv_target")}`,
    };
  }

  // The guidance in the espresso live frame (D95): header, figures, two fixed
  // panels (pace, action), legend, chart. The server's state wins at every
  // message; between messages only the clock texts run on (``chart`` false).
  _renderPourView(chart = true) {
    const e = this._els;
    const p = this._pourSrc();
    if (!e || !p || !this._pourView()) return;
    const replay = !!this._preplay;
    const t = (k) => this._t(k);
    const ready = (p.phase === "ready" || p.phase === "dose") && p.countdown !== true;
    const running = p.phase === "running";
    for (const el of [e.message, e.confirm]) if (el) el.classList.add("hidden");
    // A replay keeps its stop button, like the espresso replay (the rest of the
    // navigation shrinks away, _navMorph); another view has no navigation.
    this._syncReplayButton();
    this._presence(e.nav, replay);
    for (const el of [e.stats, e.legend, this._chartBox]) if (el) el.classList.remove("hidden");
    this._presence(e.pourHist, ready);
    this._hover = null;
    if (this._confirm && !this._confirm.busy) this._confirm = null;
    // Header: recipe chip, LIVE while the brew time runs (from the end of the countdown, with or without water), Done while a run goes on.
    this._renderRecipeChip({ recipe: p.recipe, profile_name: p.profile_name, profile: p.profile, method: "pourover" });
    setText(e.badgeText, t(replay ? "replay" : "live"));
    e.badge.classList.remove("parked", "tail");
    e.pourFinish.disabled = this._pourBusy;
    setText(e.pourFinishText, t("pv_finish"));
    // Countdown: the state text of the espresso ready view, no hint (the tare is done).
    const noDose = this._pourNoDose(p);
    this._setLine(e.when, running ? this._pourStartText() : noDose ? t("pv_dose_missing_when") : p.countdown === true ? t("ready") : this._pourHint());
    const plan = noDose ? [] : this._pourPlan(p.steps);
    // Detail line: bean, grind, dose, ratio, temperature.
    // No dose: the reference dose is only the middle of the range, no dose to show.
    const dose = noDose ? null : p.dose != null ? p.dose : p.ref_dose;
    const doseText =
      dose == null
        ? ""
        : {
            // The recipe-dose note gives way on a narrow card (the figure and its note carry it).
            html: `<span>${escapeHtml(`${t("pv_dose")} ${this._fmt(dose, 1)} g`)}${
              p.dose == null || p.dose_known === false ? `<span class="dose-src"> (${escapeHtml(this._pourRefShort(p))})</span>` : ""
            }</span>`,
          };
    const ratio = this._pourRatioText(p.ratio);
    const detail = this._pourDetailHtml(
      p.bean,
      this._grindText({ grind: p.grind, grind_step: p.grind_step }),
      [doseText, ratio ? `${t("pv_ratio")} ${ratio}` : "", p.temperature != null ? `${this._fmt(p.temperature, p.temperature % 1 ? 1 : 0)} °C` : ""]
    );
    if (detail !== this._pvDetail) {
      this._pvDetail = detail;
      this._setDetail(detail, "", !!detail);
      if (this._expanded) this._scheduleFit();
    }
    // Calm notes: a failed finish, a discarded run, no scale signal, no dose.
    const notes = [];
    // (A replay shows none: they belong to the running device.)
    if (!replay && this._pourNote) notes.push(this._pourNote);
    if (!replay && p.discarded) notes.push(t(`pv_discard_${p.discarded}`) || "");
    if (!replay && p.signal === false) notes.push(t("pv_no_signal"));
    if (noDose) notes.push(t("pv_dose_missing"));
    const noteText = notes.filter(Boolean).join(" · ");
    // (The text stays while the note fades out.)
    if (noteText && e.note.textContent !== noteText) {
      if (e.note.classList.contains("hidden")) e.note.textContent = noteText;
      else this._setLine(e.note, noteText);
      if (this._expanded) this._scheduleFit();
    }
    this._presence(e.note, !!noteText);
    if (noDose) {
      // No plan, no figures, no table, no chart: the hint (note) is the content.
      for (const el of [e.stats, e.legend, e.pourHist, e.pourNo, this._chartBox]) if (el) el.classList.add("hidden");
      e.stats.innerHTML = "";
      this._statsHtml = this._statsSet = null;
      this._legendHtml = null;
      e.legend.innerHTML = "";
      this._setHtml(e.pourHist, "_pvTable", "");
      this._setHtml(e.pourNo, "_pvNo", "");
    } else if (ready) {
      this._presence(e.pourNo, false);
      this._swapStats(this._pourReadyStatsHtml(p, plan), true, "ready");
      this._setHtml(e.pourHist, "_pvTable", this._pourTableHtml(plan));
      this._syncPourLegend(plan);
    } else {
      const m = this._pourLive(p, plan);
      this._setHtml(e.pourNo, "_pvNo", this._pourSegsHtml(m.k, plan.length));
      this._presence(e.pourNo, !!plan.length);
      this._swapStats(m.stats, true, "run");
      this._syncPourLegend(plan);
    }
    // The badge and "Done" last: a presence of another piece (a copy of its row, with reduced motion) must not stop theirs.
    // ("Done" ends a real run; a replay has nothing to end.)
    this._presence(e.pourFinish, running && !replay);
    this._presence(e.badge, running, "badge");
    if (chart) this._renderChart();
  }

  // The pour-over keys, written (with the keys' motion, _renderLegendNow) only when they changed.
  _syncPourLegend(plan) {
    const html = this._pourLegendHtml(plan);
    const el = this._els.legend;
    if (html === this._pvLegend && el.classList.contains("pv")) return;
    this._pvLegend = html;
    // (Without motion: the keys are written at once.)
    if (!this._motionOn()) {
      el.classList.add("pv");
      el.classList.remove("wrap");
      el.innerHTML = html;
      this._legendHtml = html;
      return;
    }
    this._renderLegend();
  }

  // innerHTML only when the markup changed (no flicker, taps are kept).
  _setHtml(el, key, html) {
    if (this[key] === html) return;
    this[key] = html;
    if (el === this._els.stats) this._tileEls = null;
    el.innerHTML = html;
  }

  _pourSegsHtml(k, n) {
    let segs = "";
    for (let i = 0; i < n; i++) segs += `<i class="${i < k ? "done" : i === k ? "cur" : ""}"></i>`;
    const label = this._t("pv_pour_of").replace("{n}", String(k + 1)).replace("{m}", String(n));
    return `<span class="pv-cap">${this._t("pv_pour")}</span><span class="pv-segs" role="img" aria-label="${label}">${segs}</span>`;
  }

  // F1-2 (D131): what the reference dose (the dose shown before one is
  // weighed) is: a recipe's or the Dose number's. The
  // integration's source field is ``ref_dose_source`` ("recipe" | "setting" |
  // "range"); without it: "recipe" only while a pour-over recipe is
  // chosen, else neutral "reference".
  _pourRefSource(p) {
    const v = p.ref_dose_source;
    if (v === "recipe" || v === "setting" || v === "range" || v === "reference") return v;
    return p.recipe != null && p.recipe !== "" ? "recipe" : "reference";
  }

  _pourRefShort(p) {
    const k = { recipe: "pv_dose_recipe_short", setting: "pv_dose_setting_short" }[this._pourRefSource(p)] || "pv_dose_ref_short";
    return this._t(k);
  }

  // Ready ("Prepare brew" on, no dose yet): dose, final target, ratio,
  // target time.
  _pourReadyStatsHtml(p, plan) {
    const t = (k) => this._t(k);
    const dose = p.dose != null ? p.dose : p.ref_dose;
    const total = p.total != null ? p.total : plan.length ? plan[plan.length - 1].target : null;
    const z = this._pourZeit(p.time_window);
    return (
      this._pourStat("big", t("pv_dose"), this._fmt(dose, 1), dose == null ? "" : "g", p.dose == null ? this._pourRefShort(p) : "") +
      this._pourStat("big", t("pv_target"), this._g(total), "g", plan.length ? t(plan.length === 1 ? "pv_pours_one" : "pv_pours_n").replace("{n}", String(plan.length)) : "") +
      this._pourStat("big", t("pv_ratio"), this._pourRatioText(p.ratio) || "–", "", "") +
      this._pourStat("big", t("pv_window"), z ? `${this._mmss(z[0])}–${this._mmss(z[1])}` : "–", "", "", "txt")
    );
  }

  // The recipe's pours: start, target, target pace.
  _pourTableHtml(plan) {
    if (!plan.length) return "";
    const t = (k) => this._t(k);
    const rows = plan.map((s, i) => {
      const label = i === plan.length - 1 ? `${s.n} · ${t("pv_end")}` : String(s.n);
      const band = this._bandText(s.min, s.max) || t("pv_none");
      return `<tr><td class="n">${escapeHtml(label)}</td><td>${this._mmss(s.start)}</td><td>${this._g(s.target)} g</td><td>${escapeHtml(band)}</td></tr>`;
    });
    return `<table class="pv-steps"><thead><tr><th>${t("pv_pour")}</th><th>${t("pv_start")}</th><th>${t("pv_target")}</th><th>${t("pv_band")}</th></tr></thead><tbody>${rows.join("")}</tbody></table>`;
  }

  // The four figures of a pour that waits for the dose to be poured, counts
  // down or runs (D95-D101). 1.1.0b3 (decision 0063): no pace verdict and no
  // action panel; the chart carries it.
  _pourLive(p, plan) {
    const t = (k) => this._t(k);
    const running = p.phase === "running";
    if (!plan.length) return { k: 0, stats: "" };
    const ahead = running ? Math.min(1, Math.max(0, (performance.now() - (p.recvAt || 0)) / 1000)) : 0;
    const cd = running ? null : this._pourCountdown(p);
    // In the countdown the brew clock stands below zero.
    const elapsed = running ? (Number(p.elapsed) || 0) + ahead : cd ? -cd.left : 0;
    const k = Math.max(0, Math.min(plan.length - 1, running && p.pour ? p.pour - 1 : 0));
    const s = plan[k];
    const nxt = plan[k + 1];
    const last = !nxt;
    const zeit = this._pourZeit(p.time_window);
    const ramps = pourRamps(plan, zeit ? zeit[0] : null);
    // Water only counts in a run (the countdown's water is the backend's).
    const w = running ? Number(p.water) || 0 : 0;
    const f = running && finiteNum(p.flow) ? p.flow : null;
    const seen = (this._pourTrack()._pourSeen || {})[k + 1];
    const stopped = seen != null && elapsed > seen + 1 && f != null && f < 0.2;
    const wr = Math.round(w);
    const goal = Math.round(s.target);
    // A pause ends a pour that is not the last; the pouring ends only with
    // the final target (rounded) reached (F2-4).
    // F3-2: the server's ``pour_end`` (a pause up to 3 g below the final
    // target after flow in the last pour) also ends the pouring.
    const done = last && (p.pour_end === true || (stopped && wr >= goal));
    const reached = (stopped && !last) || wr >= goal || done;
    const upNext = reached && !!nxt;
    const rest = Math.max(0, goal - wr);
    const dev = wr - Math.round(pourTargetAt(ramps, elapsed));
    // Distance to the plan in words; coloured when action is needed. Water
    // that does not come at all (the brew time runs, the weight stands) shows
    // here as the growing shortfall.
    let plan_ = "";
    let planWarn = false;
    if (cd) {
      // Counting down: no pace to judge yet.
      plan_ = "";
    } else if (done) {
      const d = wr - goal;
      plan_ = t("pv_to_target").replace("{d}", `${d >= 0 ? "+" : "−"}${Math.abs(d)}`);
    } else if (Math.abs(dev) <= 5) {
      plan_ = t("pv_on_plan");
    } else if (dev < 0) {
      plan_ = t("pv_behind").replace("{n}", String(Math.abs(dev)));
      planWarn = true;
    } else {
      plan_ = t("pv_ahead").replace("{n}", String(dev));
      planWarn = dev > 12;
    }
    const pct = goal > 0 ? Math.max(0, Math.min(100, Math.round((wr / goal) * 100))) : 0;
    const note1 = done ? t("pv_final") : rest > 0 ? t("pv_to_go").replace("{n}", String(rest)) : t("pv_reached");
    const gStat = `
      <div class="stat big pv-poured">
        <div class="label">${t("pv_poured")}</div>
        <div class="value">${this._fmt(wr, 0)}<span class="unit">g</span></div>
        <div class="pv-note1">${note1}</div>
        <div class="pv-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><i style="width:${pct}%"></i></div>
        <div class="pv-plan${planWarn ? " warn" : ""}">${plan_}</div>
      </div>`;
    const zStat = upNext
      ? this._pourStat("big", t("pv_next_target"), this._g(nxt.target), "g", t("pv_next_pour_note").replace("{n}", String(nxt.n)).replace("{t}", this._mmss(nxt.start)))
      : this._pourStat("big", t("pv_target"), this._g(s.target), "g", "");
    let nLabel;
    let nVal;
    let nNote;
    let hot = false;
    if (cd) {
      // Counting down: the first pour is the next one, due at the countdown's end.
      nLabel = t("pv_next_pour");
      nVal = this._mmss(Math.ceil(cd.left + plan[0].start - 1e-6));
      nNote = t("pv_from").replace("{t}", this._mmss(plan[0].start));
      hot = true;
    } else if (nxt) {
      const left = running && p.next_in != null ? Math.max(0, p.next_in - ahead) : Math.max(0, nxt.start - elapsed);
      nLabel = t("pv_next_pour");
      nVal = this._mmss(Math.ceil(left));
      nNote = t("pv_from").replace("{t}", this._mmss(nxt.start));
      hot = left <= 5 && left > 0;
    } else if (done) {
      nLabel = t("pv_drain");
      const before = zeit && elapsed < zeit[0];
      const over = !!zeit && !before && elapsed > zeit[1];
      nVal = over
        ? `+${this._mmss(Math.floor(elapsed - zeit[1]))}`
        : this._mmss(zeit ? Math.ceil(Math.max(0, (before ? zeit[0] : zeit[1]) - elapsed)) : 0);
      nNote = before ? t("pv_until_window") : over ? t("pv_over_window") : t("pv_window_running");
    } else {
      nLabel = t("pv_last");
      nVal = t("pv_now");
      nNote = t("pv_since").replace("{t}", this._mmss(s.start));
    }
    const nStat = this._pourStat("big", nLabel, nVal, "", nNote, hot ? "pv-hot" : "");
    const tStat = cd
      ? this._pourStat("big", t("time"), `${cd.left > 1e-6 ? "−" : ""}${this._mmss(Math.ceil(cd.left - 1e-6))}`, "", t("pv_countdown"))
      : this._pourStat("big", t("time"), this._mmss(elapsed), "", "");
    return { k, stats: gStat + zStat + nStat + tStat };
  }

  // "Done": ends the run by hand (no confirmation). A pour that already ended
  // is told calmly, nothing else changes.
  async _finishPour() {
    if (this._pourBusy || !this._hass || !this._pourView()) return;
    this._pourBusy = true;
    this._pourNote = null;
    this._renderPourView();
    try {
      await this._hass.callWS({ type: `${DOMAIN}/pourover/finish`, ...scaleOf(this._config) });
    } catch (err) {
      const code = err && (err.code || err.translation_key);
      this._pourNote = this._t(code === "pour_not_running" ? "pv_finish_ended" : "pv_finish_failed");
    } finally {
      this._pourBusy = false;
      this._renderPourView();
    }
  }

  // "5–10 g/s"; one open end as "≥ 5 g/s" / "≤ 10 g/s"; "" without a band.
  _bandText(min, max) {
    const f = (v) => this._fmt(v, v % 1 ? 1 : 0);
    if (min != null && max != null) return `${f(min)}–${f(max)} g/s`;
    if (min != null) return `≥ ${f(min)} g/s`;
    if (max != null) return `≤ ${f(max)} g/s`;
    return "";
  }

  // A stored brew is a pour-over brew (D17: method "pourover").
  _isPourBrew(summary) {
    return !!summary && summary.method === "pourover";
  }

  // The Brew switch control: shown when the station's Brew switch exists;
  // its state is "a brew runs" (however it started). Tapping calls
  // switch.turn_on / turn_off; the state follows from the entity.
  _syncBrewSwitch() {
    const e = this._els;
    if (!this._built || !e || !e.brewSwitch) return; // (test doubles without it)
    const id = this._hass ? findBrewSwitch(this._hass, this._config) : null;
    const st = id && this._hass.states ? this._hass.states[id] : null;
    this._brewSwitchId = id;
    // A tap shows its result at once; the entity's state takes over when it
    // has caught up (see _toggleBrewSwitch).
    if (this._brewSwitchWant != null && st && (st.state === "on") === this._brewSwitchWant) this._settleBrewSwitch();
    const on = this._brewSwitchWant != null ? this._brewSwitchWant : !!st && st.state === "on";
    const usable = !!st && st.state !== "unavailable" && st.state !== "unknown";
    // While a pour-over run goes on "Done" takes the switch's place.
    // A replay (espresso or pour-over) is no brew: the switch is out of the way until it ends.
    const replaying = !!(this._live && this._live.replay) || !!this._preplay;
    const hidden = !id || replaying || (this._pourView() && this._pourSrc().phase === "running");
    // Nothing changed: nothing is written (this runs at every Home Assistant update).
    const sig = `${hidden}|${on}|${usable}|${lang(this._hass)}`;
    if (sig === this._brewSwitchSig) return;
    this._brewSwitchSig = sig;
    const label = this._t(on ? "brew_stop" : "brew_start");
    const write = () => {
      e.brewSwitch.classList.toggle("on", on);
      setAttr(e.brewSwitch, "aria-pressed", on ? "true" : "false");
      // (A tap under way does not grey the button: its label already shows the result.)
      if (e.brewSwitch.disabled !== !usable) e.brewSwitch.disabled = !usable;
      setText(e.brewSwitchText, label);
      // Narrow cards show the short word; the full text stays for assistive tech and the tooltip.
      setText(e.brewSwitchShort, this._t(on ? "brew_stop_short" : "brew_start_short"));
      // Very narrow cards show a play / stop symbol instead (same label).
      if (e.brewSwitchIcon) setAttr(e.brewSwitchIcon, "d", on ? ICON_STOP : ICON_PLAY);
      if (e.brewSwitch.title !== label) e.brewSwitch.title = label;
      setAttr(e.brewSwitch, "aria-label", label);
    };
    // Its state and label change with a crossfade; it comes and goes with a fade.
    if (this._motionOn() && e.brewSwitch.classList.contains("on") !== on && !e.brewSwitch.classList.contains("hidden") && !hidden) this._crossfade(e.brewSwitch, write);
    else write();
    this._presence(e.brewSwitch, !hidden);
  }

  // The tap's expected state is dropped: the entity shows it, or the call
  // failed, or it did not arrive in time (then the entity's state shows).
  _settleBrewSwitch() {
    clearTimeout(this._brewSwitchTimer);
    this._brewSwitchTimer = null;
    this._brewSwitchWant = null;
  }

  async _toggleBrewSwitch() {
    const id = this._brewSwitchId;
    const st = id && this._hass && this._hass.states ? this._hass.states[id] : null;
    if (!id || !st || this._brewSwitchBusy) return;
    const want = st.state !== "on";
    this._brewSwitchBusy = true;
    // Label and state change with the tap, not with the answer (no confirmation).
    this._brewSwitchWant = want;
    this._syncBrewSwitch();
    try {
      await this._hass.callService("switch", want ? "turn_on" : "turn_off", { entity_id: id });
      // Called: the entity's state is on its way; if it stays away the real state shows again.
      clearTimeout(this._brewSwitchTimer);
      this._brewSwitchTimer = setTimeout(() => {
        this._settleBrewSwitch();
        this._syncBrewSwitch();
      }, BREW_SWITCH_SETTLE_MS);
    } catch (err) {
      // Home Assistant shows the error (e.g. the machine switch failed); the button goes back.
      this._settleBrewSwitch();
    } finally {
      this._brewSwitchBusy = false;
      this._syncBrewSwitch();
    }
  }

  _resync() {
    // After a reconnect: brews saved or corrected meanwhile were missed.
    // One reconnect asks twice (the connection's ready event, then the
    // resubscribed live snapshot): while that reload is in flight a second
    // one for the same brew would only fetch the same list again.
    const keepId =
      (this._index > 0 && this._brews ? this._brews[this._index]?.id : null) || null;
    if (this._resyncing && this._resyncing.keepId === keepId) return;
    this._cache.clear();
    const run = { keepId };
    this._resyncing = run;
    Promise.resolve(this._load(keepId)).finally(() => {
      if (this._resyncing === run) this._resyncing = null;
    });
  }

  // Takes the current values of a live message. A compact stream (1.2.0a3,
  // ``LIVE_LEGACY_TRACES`` off) sends ``throttle``, ``target``,
  // ``target_source``, ``timer``, ``phase``, ``stop``, ``cut`` and
  // ``pressure_lost`` only when they changed: an absent key keeps the value.
  _applyLiveValues(msg) {
    const l = this._live;
    l.weight = msg.weight;
    l.flow = msg.flow;
    if ("timer" in msg) l.timer = msg.timer;
    l.elapsed = msg.elapsed || 0;
    if ("phase" in msg) l.phase = msg.phase || "brewing";
    else if (l.phase == null) l.phase = "brewing";
    if ("stop" in msg) l.stop = msg.stop;
    if ("cut" in msg) l.cut = msg.cut != null ? msg.cut : null;
    // Replay ticks carry no target: the stored brew's one stays.
    if ("target" in msg) {
      l.target = msg.target;
      l.targetSource = msg.target_source != null ? msg.target_source : null;
    } else if ("target_source" in msg) {
      l.targetSource = msg.target_source != null ? msg.target_source : null;
    }
    // Delta format (D33): the pump power as new points, whole after a
    // reset; the other throttle fields as they come (a copy carries the list).
    let throttleChanged = false;
    if ("throttle" in msg) {
      l.throttleRaw = msg.throttle || null;
      throttleChanged = true;
    }
    if (Array.isArray(msg.power_points)) {
      if (msg.power_reset === true) l.power = msg.power_points.slice();
      else for (const p of msg.power_points) l.power.push(p);
      if (msg.power_points.length || msg.power_reset === true) {
        l.powerRev++;
        l.rev++;
        throttleChanged = true;
      }
    }
    // The measured pump power (1.3.1, additive): drawn instead of the
    // commanded one as soon as it has a point.
    if (Array.isArray(msg.measured_points)) {
      if (msg.measured_reset === true || !Array.isArray(l.measured)) l.measured = msg.measured_points.slice();
      else for (const p of msg.measured_points) l.measured.push(p);
      if (msg.measured_points.length || msg.measured_reset === true) {
        l.powerRev++;
        l.rev++;
        throttleChanged = true;
      }
    }
    if (throttleChanged) {
      l.throttle = l.throttleRaw
        ? { ...l.throttleRaw, power: l.power, ...(Array.isArray(l.measured) ? { power_measured: l.measured } : {}) }
        : null;
      l.chartDirty = true;
    }
    if (Array.isArray(msg.flow_phases)) l.flowPhases = msg.flow_phases;
    if (Array.isArray(msg.pressure_phases)) l.pressurePhases = msg.pressure_phases;
    // The profile run's phase changes (whole list, live_start / live_points / snapshot) and the profile's phase count.
    if (Array.isArray(msg.profile_phases)) {
      l.phases = msg.profile_phases;
      l.rev++;
      l.chartDirty = true;
    }
    if (finiteNum(msg.profile_phase_count) && l.phaseCount !== msg.profile_phase_count) {
      l.phaseCount = msg.profile_phase_count;
      l.chartDirty = true;
    }
    // The open bucket, replaced by every message.
    if ("open_point" in msg) {
      const open = Array.isArray(msg.open_point) && msg.open_point.length >= 3 ? msg.open_point : null;
      if (open !== null || l.openPt !== null) {
        l.openPt = open;
        l.rev++;
        l.chartDirty = true;
      }
    }
    if ("pressure" in msg) l.pressureNow = msg.pressure != null ? Number(msg.pressure) : null;
    if ("pressure_lost" in msg) l.pressureLost = msg.pressure_lost != null ? Number(msg.pressure_lost) : null;
    l.recvAt = performance.now();
  }

  // A live message came: the brew clock the line's end follows (the message's
  // time plus what has run since; frozen with the timer, so after the stop it
  // runs on locally) and how late the newest point was (see _followEnd).
  _liveArrived(msg, observe) {
    const l = this._live;
    if (l.phase === "brewing" && finiteNum(msg.elapsed)) l.clockBase = this._clockAnchor(l.clockBase, l.recvAt - msg.elapsed * 1000);
    const pts = l.points;
    const newest = l.openPt ? l.openPt[0] : pts.length ? pts[pts.length - 1][0] : null;
    if (newest == null) return;
    if (observe) this._liveObserve(l, newest, msg.elapsed);
    else l.seenT = newest;
  }

  // The highest pressure of the points so far (the tile's "max so far").
  _livePressurePeak(points) {
    const l = this._live;
    for (const q of points) if (l.pressurePeak == null || q[1] > l.pressurePeak) l.pressurePeak = q[1];
  }

  _setLive(live) {
    if (live && !live.replay) {
      this._holdExpanded = false;
      clearTimeout(this._holdTimer);
    }
    // Any change (real brew starting, end, card removed) ends a replay.
    clearInterval(this._replayTimer);
    this._replayTimer = null;
    // A real brew taking over ends the replay of a pour-over brew too.
    if (live) this._endPourReplay();
    if (live) {
      // (A replay builds its own state: the fields of the delta format.)
      if (live.rev == null) live.rev = 0;
      if (live.openPt === undefined) live.openPt = null;
      if (!Array.isArray(live.power)) live.power = [];
      if (live.measured === undefined) live.measured = null;
      if (live.powerRev == null) live.powerRev = 0;
      if (!live.display) live.display = new LiveDisplay(this._smoothing);
    }
    this._live = live;
    if (!live) this._liveAxes = null;
    if (live && !this._clock && this._visible()) {
      // Elapsed time runs on locally between messages (text only).
      this._clock = setInterval(() => this._schedule(true, false), 100);
    } else if (!live && this._clock) {
      clearInterval(this._clock);
      this._clock = null;
    }
  }

  _liveElapsed() {
    const l = this._live;
    if (!l) return 0;
    // Auto-stop cut: the brew time stops there (pump off), weighing goes on.
    if (l.cut != null) return l.cut;
    if (l.phase === "tail" && l.stop != null) return l.stop;
    if (l.phase === "tail") return l.elapsed;
    // Between messages, run on locally; never more than 1 s ahead.
    const ahead = Math.min(1, (performance.now() - (l.recvAt || 0)) / 1000);
    return l.elapsed + Math.max(0, ahead);
  }

  // The flow range a live brew starts with: the shared grid's for the start ranges (with the pressure
  // sensor's range, when there is one).
  _liveStartGrid(pn) {
    if (pn === undefined) pn = this._pressureMax != null ? this._pressureNeedOf({ pressure: [], max_pressure: this._pressureMax }) : null;
    return sharedGrid(LIVE_MIN.f, LIVE_MIN.f, LIVE_MIN.w, pn);
  }

  _liveStartF() {
    return this._liveStartGrid().fAxis.max;
  }

  // Grow-only targets; the drawn range eases towards them (see _frame). The
  // highest flow and weight are running maxima over the closed points (their
  // displayed values never change); the open bucket and the current values
  // only count once they are above them.
  _growAxes(snap) {
    const l = this._live;
    const pts = this._liveSeries(); // the displayed (smoothed) values
    const closed = pts.length - (l.openPt ? 1 : 0);
    let fMax = l.axF || 0;
    let wMax = l.axW || 0;
    for (let i = l.axScan || 0; i < closed; i++) {
      if (pts[i][2] > fMax) fMax = pts[i][2];
      if (pts[i][1] > wMax) wMax = pts[i][1];
    }
    l.axScan = closed;
    l.axF = fMax;
    l.axW = wMax;
    let tLast = pts.length ? pts[pts.length - 1][0] : 0;
    if (l.openPt) {
      const o = pts[pts.length - 1];
      if (o[2] > fMax) fMax = o[2];
      if (o[1] > wMax) wMax = o[1];
    }
    // The pressure line may run ahead of the flow points: the time axis follows it.
    if (l.pressureOn && l.pressurePts.length) tLast = Math.max(tLast, l.pressurePts[l.pressurePts.length - 1][0]);
    const now = this._liveNow();
    if (now.weight > wMax) wMax = now.weight;
    if (now.flow > fMax) fMax = now.flow;
    const th = l.throttle ? throttleView(l.throttle, l.throttle.relay_offset) : null;
    const tTarget = th && th.targetT != null ? th.targetT + 1 : 0;
    // (On the shown clock, like the axis.)
    const off = this._clockOff();
    const tSpan = Math.max(tLast + off, (l.elapsed || 0) + off, tTarget && tTarget + off) + 3;
    const tNeed = Math.max(LIVE_MIN.t, Math.ceil(tSpan / LIVE_T_STEP) * LIVE_T_STEP);
    // Weight: the raw need (the scale's step comes from the flow grid, see
    // sharedWeightAxis); it does not glide itself, the drawn ratio does.
    const wNeed = Math.max(LIVE_MIN.w, wMax * 1.05);
    const prev = this._liveAxes;
    // ONE grid decision per moment (n, flow, weight and pressure range together), grow-only in every
    // range; the geometry draws exactly this grid, never a recomputed one (_geometryRaw).
    let pNeedLive = l.pressureOn ? this._pressureNeedOf({ pressure: l.pressurePts, duration: l.phase === "tail" ? l.stop : null, max_pressure: l.maxPressure }) : null;
    if (pNeedLive != null) pNeedLive = l.axP = Math.max(pNeedLive, l.axP || 0);
    const wGrid = Math.max(wNeed, prev ? prev.w.target : 0);
    if (!l.gridLeft) l.gridLeft = new Set();
    const grid = liveGrid(prev ? prev.grid : null, Math.max(fMax * 1.1, LIVE_MIN.f), wGrid, pNeedLive, l.gridLeft);
    const fNeed = grid.fAxis.max;
    const clock = performance.now();
    // Motion: a new target glides from the drawn value (EASE_MOVE, see glideAxes).
    const grow = (key, need) => {
      const target = Math.max(need, prev ? prev[key].target : 0);
      if (snap || !prev || reducedMotion() || !this._motionOn()) return { cur: target, target, from: target, t0: null };
      const a = prev[key];
      if (target === a.target) return a;
      return { cur: a.cur, target, from: a.cur, t0: clock };
    };
    const wTarget = wGrid;
    this._liveAxes = { t: grow("t", tNeed), f: grow("f", fNeed), w: { cur: wTarget, target: wTarget, from: wTarget, t0: null }, grid };
  }

  _schedule(stats, chart) {
    this._pending.stats = this._pending.stats || stats;
    this._pending.chart = this._pending.chart || chart;
    if (this._raf || !this._visible()) return;
    this._raf = requestAnimationFrame(() => this._frame());
  }

  _frame() {
    this._raf = 0;
    const { stats, chart } = this._pending;
    this._pending = { stats: false, chart: false };
    if (!this._live) return;
    if (stats) this._renderLiveStats();
    // The live throttle info (pump key, observed or applied) can arrive or
    // change after the brew start: the legend follows without a full render.
    if (this._pumpKey() !== this._legendPumpKey) this._renderLegend();
    if (stats) this._syncLiveDetail();
    let animating = this._advanceReveal();
    const axes = this._liveAxes;
    if (axes && glideAxes(axes, performance.now())) animating = true;
    if (chart || animating) this._renderChart();
    if (animating) this._schedule(false, true);
  }

  // Moves the drawn end of the live line one step; true while it still has to
  // move (keeps the frame loop running). The end follows the brew clock minus
  // a lag (_followEnd), the same rule as the pour-over chart's. Reduced
  // motion: the newest point at once. No clock (a view that began after the
  // stop): the newest point.
  _advanceReveal() {
    const l = this._live;
    const pts = l.points;
    // The curve's end: the open bucket's time, else the newest closed point.
    const target = l.openPt ? l.openPt[0] : pts.length ? pts[pts.length - 1][0] : 0;
    const now = performance.now();
    if (l.drawT == null || reducedMotion() || (l.clockBase == null && !l.replay)) l.drawT = target;
    // The first point is shown at once (its dot and the line's start with it), the lag only delays what follows.
    if (!l.replay && pts.length && l.drawT < pts[0][0]) l.drawT = pts[0][0];
    if (l.replay && !reducedMotion()) return this._advanceReplayReveal(l, target, now);
    if (l.drawT >= target) {
      l.lastFrame = null; // idle: next batch starts moving from here
      return false;
    }
    this._followEnd(l, target, (now - l.clockBase) / 1000, now, 0, REVEAL_LAG + LIVE_PUSH_S);
    return l.drawT < target;
  }

  // The replay's drawn end: its clock minus a fixed lag, never past the
  // newest released point and never back. The points come in batches
  // (REPLAY_BATCH_MS) and are spaced by the scale's rate; a line that
  // follows the newest point at its own speed catches up with it between
  // two batches and waits (a stop about every second, the beat of the two).
  // The lag covers a batch and the widest gap between two stored points, so
  // the end keeps moving at the clock's pace. True while it has to move.
  _advanceReplayReveal(l, target, now) {
    const clock = (now - l.startedAt) / 1000;
    if (l.lag == null) {
      let gap = 0;
      for (let i = 1; i < l.source.length; i++) gap = Math.max(gap, l.source[i][0] - l.source[i - 1][0]);
      l.lag = Math.min(REVEAL_MAX_LAG, gap + REPLAY_BATCH_MS / 1000 + POUR_LAG_MARGIN);
    }
    const goal = Math.min(target, clock - l.lag);
    if (goal > l.drawT) l.drawT = goal;
    return l.drawT < target;
  }

  // Displayed points (see displayProfile), cached per points array; live
  // and replay arrays only grow, so their length tells when to recompute.
  _display(points) {
    const hit = this._displayCache.get(points);
    if (hit && hit.length === points.length && hit.smoothing === this._smoothing) {
      return hit.out;
    }
    const out = displayProfile(points, this._smoothing);
    this._displayCache.set(points, { length: points.length, smoothing: this._smoothing, out });
    return out;
  }

  // The displayed points of the live brew (see displayProfile) with the open
  // bucket as the provisional last point; cached per change of the curves.
  _liveSeries() {
    const l = this._live;
    if (l._series && l._seriesRev === l.rev && l._seriesLen === l.points.length && l.display && l.display.smoothing === this._smoothing) {
      return l._series;
    }
    if (!l.display || l.display.smoothing !== this._smoothing) l.display = new LiveDisplay(this._smoothing);
    l._series = l.display.sync(l.points, l.openPt);
    l._seriesRev = l.rev;
    l._seriesLen = l.points.length;
    l._seriesClosed = l.points.length;
    return l._series;
  }

  // Current live flow and weight as displayed: the smoothed values at the
  // newest point (the scale's values with smoothing 0 or before any point).
  _liveNow() {
    const l = this._live;
    if (!l) return { weight: 0, flow: 0 };
    if (this._smoothing && l.points.length) {
      const pts = this._liveSeries();
      const last = pts[pts.length - 1];
      return { weight: last[1], flow: last[2] };
    }
    return { weight: l.weight, flow: l.flow };
  }

  // Ready view: "Prepare brew" is on and no brew (or replay) is showing.
  _readyView() {
    // With a pour-over recipe chosen the pour-over views take over.
    return this._ready && !this._live && !this._pourChosen();
  }

  // Active: the ready view, or a real live brew (any phase incl. tail);
  // a replay of a stored brew is not.
  _isActive() {
    return this._readyView() || !!(this._live && !this._live.replay) || this._pourActive();
  }

  // Live points up to the drawn end, with an interpolated end point.
  _liveVisible(pts) {
    return this._visiblePts(pts, this._live.drawT);
  }

  // The points up to the drawn end (null: all), the end interpolated between
  // the two points around it.
  _visiblePts(pts, end) {
    const drawT = end == null ? Infinity : end;
    let k = pts.length;
    while (k > 0 && pts[k - 1][0] > drawT) k--;
    const out = pts.slice(0, k);
    if (k > 0 && k < pts.length) {
      const a = pts[k - 1];
      const b = pts[k];
      const r = (drawT - a[0]) / (b[0] - a[0] || 1);
      out.push([drawT, a[1] + (b[1] - a[1]) * r, a[2] + (b[2] - a[2]) * r]);
    }
    return out;
  }

  // ---------------------------------------------------------------- replay

  _toggleReplay() {
    if (this._preplay) {
      this._endPourReplay();
      this._render();
      return;
    }
    if (!this._live && !this._pourServerView() && this._startPourReplay()) return;
    if (this._live && this._live.replay) {
      this._setLive(null);
      this._render();
      return;
    }
    const brew = this._currentBrew();
    let src = (brew && brew.profile) || [];
    if (this._live || !src.length) return;
    // The replay ends at the stop (the drip is in the stored view it returns
    // to); a curve that ends before it, at its own end.
    const stop = finiteNum(brew.duration) && brew.duration > 0 ? brew.duration : null;
    if (stop != null) {
      const cut = this._visiblePts(src, stop);
      if (cut.length) src = cut;
    }
    // Motion: the replay keeps the stored brew's scales (no jump to the live
    // range); its curves stay below as a ghost (see _chartArrive).
    const stored = this._chartBrew();
    const sg = stored && this._chartBox ? this._geometryRaw(stored) : null;
    const off = this._clockOff();
    this._setLive({
      off,
      fixed: sg ? { off: sg.off, tAxis: sg.tAxis, fAxis: sg.fAxis, wAxis: sg.wAxis, tMax: sg.tMax, fMax: sg.fMax, wMax: sg.wMax, band: sg.band } : null,
      fixedId: brew.id || refId(brew),
      replay: true,
      source: src,
      cursor: 0,
      duration: brew.duration,
      dose: brew.dose,
      target: brew.target != null ? brew.target : null,
      targetSource: brew.target_source != null ? brew.target_source : null,
      points: [],
      pressureOn: Array.isArray(brew.pressure),
      pressureSource: (stop != null ? brewPressure(brew) : brew.pressure) || [],
      pressureCursor: 0,
      pressurePts: [],
      pressureLostAt: brew.pressure_lost != null ? Number(brew.pressure_lost) : null,
      maxPressure: this._pressureMax,
      startedAt: performance.now(),
      phases: [],
      // (Without the end entry: the replay ends at the stop, and the running phase's mark leaves with its view.)
      phaseSource: this._replayPhases(brew).filter((e) => stop == null || e[0] < stop - 1e-9 || (typeof e[2] === "string" && e[2].trim() !== "")),
      phaseCursor: 0,
      // (A stored brew does not know its profile's phase count: the named entries of its list are the count.)
      phaseCount: finiteNum(brew.profile_phase_count) ? brew.profile_phase_count : this._replayPhases(brew).filter((e) => typeof e[2] === "string" && e[2].trim() !== "").length,
      ...this._replayPower(brew),
    });
    this._applyLiveValues({
      weight: 0,
      flow: 0,
      elapsed: 0,
      phase: "brewing",
      stop: null,
      ...(this._live.powerSource
        ? {
            throttle: { ...brew.throttle, power: [], power_measured: undefined },
            power_points: [],
            power_reset: true,
            ...(this._live.powerMeasured ? { measured_points: [], measured_reset: true } : {}),
            flow_phases: Array.isArray(brew.throttle.flow_phases) ? brew.throttle.flow_phases : [],
            pressure_phases: Array.isArray(brew.throttle.pressure_phases) ? brew.throttle.pressure_phases : [],
          }
        : {}),
    });
    this._growAxes(true);
    this._live.drawT = 0;
    this._hover = null;
    this._render();
    this._replayTimer = setInterval(() => this._replayTick(), REPLAY_BATCH_MS);
  }

  // The stored brew's phase changes for the replay, in time order; they come
  // out by the clock like the power points.
  _replayPhases(brew) {
    const list = brew && brew.throttle && brew.throttle.phases;
    return Array.isArray(list) ? list.filter((e) => Array.isArray(e) && finiteNum(e[0])).sort((a, b) => a[0] - b[0]) : [];
  }

  // The stored brew's pump power for the replay (1.3.1): the line the
  // stored view draws (the measured one when the brew has it, else the
  // commanded one), released by time like the other series. Empty without a
  // pump line.
  _replayPower(brew) {
    const th = brew && brew.throttle;
    const view = th ? throttleView(th, brew.relay_offset) : null;
    if (!view || !view.pump || !view.power.length) return {};
    return { powerSource: view.power, powerMeasured: view.measured, powerCursor: 0 };
  }

  // ---- replay of a stored pour-over brew
  // It plays in the pour-over live view of the running phase, from the stored
  // brew alone: the curve's points as they came, the pour, the next pour and
  // "pouring has ended" like the integration works them out (the pour by the
  // plan's time). It has its own state and never touches
  // the server's (this._pour). Returns false when the brew has no plan or
  // curve to play (the espresso replay then runs as before).
  _startPourReplay() {
    const summary = this._brews && this._brews[this._index];
    if (!this._isPourBrew(summary)) return false;
    const brew = { ...summary, ...(this._cache.get(summary.id) || {}) };
    const steps = this._pourPlan(brew.pours);
    const src = (Array.isArray(brew.profile) ? brew.profile : []).filter((q) => Array.isArray(q) && q.length >= 3 && q.slice(0, 3).every(finiteNum));
    if (!steps.length || !src.length) return false;
    const total = steps[steps.length - 1].target;
    this._preplay = {
      brew,
      src,
      steps,
      cursor: 0,
      startedAt: performance.now(),
      startMs: brew.start != null && finiteNum(new Date(brew.start).getTime()) ? new Date(brew.start).getTime() : null,
      end: Math.max(finiteNum(Number(brew.duration)) ? Number(brew.duration) : 0, src[src.length - 1][0]),
      _pourPts: [],
      _pourRev: { drawT: null },
      _pourSeen: {},
      _pourStep: pourStepOf(src),
      p: null,
    };
    this._preplay.p = this._pourReplayState(0);
    this._pourChartSec = null;
    this._pourNowMax = null;
    this._hover = null;
    this._syncPourClock();
    this._render();
    this._preplayTimer = setInterval(() => this._pourReplayTick(), REPLAY_BATCH_MS);
    return true;
  }

  // The state a live_pour message of the running phase would carry at t
  // seconds, from the points played so far.
  _pourReplayState(t) {
    const r = this._preplay;
    const b = r.brew;
    const pts = r._pourPts;
    // Water and flow at the clock: between the stored points interpolated, as the curve is drawn.
    const seen = this._visiblePts(r.src, t);
    const last = seen.length ? seen[seen.length - 1] : null;
    const water = last ? last[1] : 0;
    const flow = last ? last[2] : 0;
    const n = r.steps.length;
    // The pour that holds: by the plan's time, like the integration changes
    // the pour (not by when the water came).
    let k = 0;
    for (let i = 0; i < n; i++) if (t >= r.steps[i].start) k = i;
    const cur = r.steps[k];
    const nxt = r.steps[k + 1];
    // The pouring has ended (like the integration, D123): the last pour, no
    // flow for POUR_END_QUIET s after flow in it, the final target reached
    // or missed by at most POUR_END_TOLERANCE g.
    let flowT = null;
    for (const q of pts) if (q[2] >= POUR_FLOW_ACTIVE && q[0] <= t) flowT = q[0];
    const pourEnd = !nxt && flowT != null && flowT >= cur.start && t - flowT >= POUR_END_QUIET && water >= cur.target - POUR_END_TOLERANCE;
    const dose = b.dose != null ? Number(b.dose) : null;
    const wr = dose > 0 ? pourTotal(r.steps) / dose : null;
    return {
      phase: "running",
      recvAt: performance.now(),
      recipe: b.recipe,
      profile_name: b.profile_name,
      bean: b.bean,
      grind: b.grind,
      grind_step: b.grind_step,
      temperature: b.temperature,
      time_window: b.time_window,
      dose,
      // Only a weighed dose is known; the source of another one is not
      // stored: the neutral reference note.
      dose_known: b.dose_source !== "set",
      ref_dose_source: "reference",
      // The recipe's ratio is not stored: final target over dose.
      ratio: wr,
      total: cur ? pourTotal(r.steps) : null,
      steps: r.steps.map((s) => ({ ...s, flow_min: s.min, flow_max: s.max })),
      elapsed: t,
      water,
      flow,
      pour: k + 1,
      pours: n,
      target: cur.target,
      next_in: nxt ? Math.round(Math.max(0, nxt.start - t) * 10) / 10 : null,
      pour_end: pourEnd,
      signal: true,
    };
  }

  // The replay's state at its clock: the points played so far, the figures
  // interpolated to the clock. Returns the clock (s).
  _pourReplayStep() {
    const r = this._preplay;
    const t = (performance.now() - r.startedAt) / 1000;
    while (r.cursor < r.src.length && r.src[r.cursor][0] <= t) this._addPourPoint(r.src[r.cursor++], r, r.p);
    r.p = this._pourReplayState(t);
    return t;
  }

  _pourReplayTick() {
    const r = this._preplay;
    if (!r || !this._visible()) return;
    const t = this._pourReplayStep();
    // Done once the whole brew has played and its end is drawn: back to the stored brew.
    const drawn = !r._pourRev || r._pourRev.drawT == null || r._pourRev.drawT >= r.src[r.src.length - 1][0];
    if (r.cursor >= r.src.length && t >= r.end && drawn) {
      this._endPourReplay();
      this._render();
      return;
    }
    this._pourChartSec = Math.floor(t);
    // The frames draw the chart (see _pourFrame); with reduced motion it is drawn here.
    this._renderPourView(reducedMotion());
    this._pourKick();
  }

  // Ends the replay (the stop button, the end, a real brew or a pour-over
  // view of the server taking over, the card removed). Leaves the redraw to
  // the caller.
  _endPourReplay() {
    clearInterval(this._preplayTimer);
    this._preplayTimer = null;
    if (!this._preplay) return;
    this._preplay = null;
    this._pvLegend = this._pvTable = this._pvNo = null;
    this._syncPourClock();
  }

  _replayTick() {
    const l = this._live;
    if (!l || !l.replay || !this._visible()) return;
    const t = (performance.now() - l.startedAt) / 1000;
    const src = l.source;
    let added = 0;
    while (l.cursor < src.length && src[l.cursor][0] <= t) {
      l.points.push(src[l.cursor++]);
      added++;
    }
    if (l.pressureOn) {
      const ps = l.pressureSource;
      while (l.pressureCursor < ps.length && ps[l.pressureCursor][0] <= t) {
        l.pressurePts.push(ps[l.pressureCursor++]);
        this._livePressurePeak([l.pressurePts[l.pressurePts.length - 1]]);
        added++;
      }
      const pl = l.pressurePts[l.pressurePts.length - 1];
      l.pressureNow = pl ? pl[1] : null;
      l.pressureLost = l.pressureLostAt != null && t >= l.pressureLostAt ? l.pressureLostAt : null;
    }
    // The pump power line: its points up to now (as the live stream sends
    // them: measured or commanded, never both).
    let powerNew = null;
    if (l.powerSource) {
      powerNew = [];
      while (l.powerCursor < l.powerSource.length && l.powerSource[l.powerCursor][0] <= t) {
        powerNew.push(l.powerSource[l.powerCursor++]);
      }
    }
    // The phase changes up to now.
    while (l.phaseSource && l.phaseCursor < l.phaseSource.length && l.phaseSource[l.phaseCursor][0] <= t) {
      l.phases.push(l.phaseSource[l.phaseCursor++]);
      added++;
    }
    if (added) l.rev++;
    const last = l.points[l.points.length - 1];
    // It ends at the stop (see _toggleReplay): the clock stands there while the line's end arrives.
    this._applyLiveValues({
      ...(powerNew && powerNew.length ? (l.powerMeasured ? { measured_points: powerNew } : { power_points: powerNew }) : {}),
      weight: last ? last[1] : 0,
      flow: last ? last[2] : 0,
      elapsed: l.duration > 0 ? Math.min(t, l.duration) : t,
      // (Held: between two ticks the clock would run on past it.)
      cut: l.duration > 0 && t >= l.duration ? l.duration : null,
      phase: "brewing",
      stop: null,
    });
    this._growAxes(false);
    this._schedule(true, added > 0);
    // Done once every point is out and drawn: back to the stored view.
    if (l.cursor >= src.length && l.drawT >= src[src.length - 1][0] && (!l.pressureOn || l.pressureCursor >= l.pressureSource.length)) {
      // (Unlike the stop button, the end comes while a phase still runs: its dot fades, see _phaseFade.)
      this._replayDone = true;
      this._setLive(null);
      this._render();
      this._replayDone = false;
    }
  }

  _showNote(text) {
    clearTimeout(this._noteTimer);
    this._note = text;
    this._noteTimer = setTimeout(() => {
      this._note = null;
      this._render();
    }, NOTE_MS);
  }

  _onUpdate(msg) {
    const change = msg && msg.change;
    if (change) {
      // A change of a brew that is not loaded (an older one rated or corrected) changes nothing shown.
      // (While a list is on its way it may bring that brew as it was before.)
      const loading = this._loadDone !== this._loadToken;
      if (change.kind === "updated" && !loading && this._brews && !this._brews.some((x) => x.id === change.brew_id)) return;
      // "updated" keeps what is shown until the brew has been read again: a
      // rating changes nothing on the card, and a render in between would
      // draw it without its curves.
      if (change.kind === "updated") this._stale.add(change.brew_id);
      else this._cache.delete(change.brew_id);
    } else {
      // No ``change`` (learned flags, metrics added after an upgrade, an older backend): every cached brew may be old.
      for (const id of this._cache.keys()) this._stale.add(id);
    }
    // While it is being rated the shown brew stays, also when it is the latest.
    const viewingLatest = this._index === 0 && !this._rate;
    const currentId = this._brews && this._brews[this._index]?.id;
    const pending = this._pendingDelete;
    if (pending && currentId === pending.id) {
      // Our own delete: go on to its neighbour, not to the newest brew.
      this._load(pending.keep);
      return;
    }
    const gone = change && change.kind === "deleted" && change.brew_id === currentId;
    this._load(viewingLatest || gone ? null : currentId, !change || change.kind === "updated");
  }

  // What of the stored brews is on screen when the card is rendered now.
  _shownParts() {
    const shown = this._brews && this._brews[this._index];
    if (!this._brews || this._error || this._brewFailed) return null;
    return [this._index, this._total, this._entryId, this._pressureMax, this._brews[0], shown, shown && this._cache.get(shown.id)];
  }

  // Whether a render would draw what the last one drew (the fields only the
  // rate button shows aside: rating, "not evaluated", learned).
  _isDrawn() {
    const sig = (parts) => JSON.stringify(parts, (key, value) => (UNDRAWN.has(key) ? undefined : value));
    const now = this._shownParts();
    return !!now && !!this._drawn && sig(now) === sig(this._drawn);
  }

  // --------------------------------------------------------------- delete

  _askDelete() {
    if (this._live || this._readyView() || this._pourView() || !this._brews) return;
    const summary = this._brews[this._index];
    if (!summary) return;
    this._confirm = {
      id: summary.id,
      start: summary.start,
      learned: summary.learned === true, // in the auto-stop learning journal
      busy: false,
      error: null,
    };
    this._render();
    this._els.confirmCancel.focus?.();
  }

  _cancelDelete() {
    if (!this._confirm || this._confirm.busy) return;
    this._confirm = null;
    this._render();
  }

  // "23.11. 19:47" (de) / "Nov 23, 7:47 PM" (en): the brew start, local time.
  _deleteWhen(start) {
    return fmtWhenShort(this._hass, start);
  }

  _renderConfirm() {
    const e = this._els;
    const c = this._confirm;
    e.confirm.classList.toggle("hidden", !c);
    if (!c) return;
    fillConfirm(e, c, this._hass);
  }

  // A failed service call's message in the UI language.
  _serviceError(err) {
    return serviceErrorText(this._hass, err);
  }

  async _confirmDelete() {
    const c = this._confirm;
    if (!c || c.busy || !this._hass) return;
    // The next older one may not be loaded yet.
    if (this._brews && this._brews.length < this._total && this._brews[this._brews.length - 1].id === c.id) await this._loadMore();
    const brews = this._brews || [];
    const idx = brews.findIndex((b) => b.id === c.id);
    // Next older brew, else the newer one, else none (empty state).
    const neighbour = idx >= 0 ? brews[idx + 1] || brews[idx - 1] || null : null;
    const keep = neighbour ? neighbour.id : null;
    c.busy = true;
    c.error = null;
    const pending = { id: c.id, keep };
    this._pendingDelete = pending;
    this._renderConfirm();
    try {
      await deleteBrew(this._hass, c.id, scaleOf(this._config));
    } catch (err) {
      if (this._pendingDelete === pending) this._pendingDelete = null;
      const message = await this._serviceError(err);
      if (this._confirm === c) {
        c.busy = false;
        c.error = message;
        this._render();
      }
      return;
    }
    // setConfig meanwhile (other scale): its state is not ours to change.
    if (this._pendingDelete !== pending) return;
    this._pendingDelete = null;
    if (this._confirm === c) this._confirm = null;
    this._cache.delete(c.id);
    if (this._brews) {
      if (this._total && this._brews.some((b) => b.id === c.id)) this._total--;
      this._brews = this._brews.filter((b) => b.id !== c.id);
      const k = keep ? this._brews.findIndex((b) => b.id === keep) : -1;
      this._index = k > 0 ? k : 0;
    }
    this._hover = null;
    this._render();
    this._load(keep);
  }

  // A brew read for a load that another one has overtaken: that one may have
  // drawn it as it was before.
  _drawLate() {
    if (this._shownParts() && !this._isDrawn()) this._render();
  }

  // ``quiet``: after a change of a stored brew; nothing is rendered when
  // nothing the card draws is different.
  async _load(keepId, quiet = false) {
    if (!this._hass) return;
    const token = ++this._loadToken;
    const from = this._index;
    try {
      const res = await this._listBrews(keepId);
      if (token !== this._loadToken) return;
      const brews = res.brews || [];
      // The brew asked for - or the one the user has stepped to meanwhile.
      const target = () => {
        const id = (this._index !== from && this._brews?.[this._index]?.id) || keepId;
        return Math.max(0, id ? brews.findIndex((b) => b.id === id) : 0);
      };
      // The brew is read first: the list, the index and the screen then change
      // together, so what is shown is what is rated, deleted and replayed.
      let index;
      do {
        index = target();
        await this._ensureBrew(brews[index] || null);
        if (token !== this._loadToken) return this._drawLate();
      } while (index !== target());
      this._brews = brews;
      this._total = Math.max(res.total || 0, brews.length);
      this._entryId = res.entry_id || null;
      // 1.2.0a1: only with a working pressure sensor (the key is absent otherwise).
      this._pressureMax = res.pressure && Number(res.pressure.max_pressure) > 0 ? Number(res.pressure.max_pressure) : null;
      this._index = index;
      this._error = null;
      this._brewFailed = false;
      this._retrySucceeded();
    } catch (err) {
      if (token !== this._loadToken) return;
      this._error = (err && err.message) || this._t("error");
      this._brews = null;
      this._scheduleRetry();
    }
    this._loadDone = token;
    if (quiet && this._isDrawn()) {
      this._syncRate();
      return;
    }
    this._render();
  }

  // The newest brews, far enough back to hold the shown one. An older backend
  // rejects ``limit`` (and sends everything).
  async _listBrews(keepId) {
    const all = () => this._hass.callWS({ type: `${DOMAIN}/brews`, ...scaleOf(this._config) });
    const limit = Math.max(BREW_PAGE, keepId ? this._index + BREW_PAGE_SPARE : 0);
    if (this._noPaging || limit > BREW_LIMIT_MAX) return all();
    let res;
    try {
      res = await this._hass.callWS({ type: `${DOMAIN}/brews`, limit, ...scaleOf(this._config) });
    } catch (err) {
      if (!err || err.code !== "invalid_format") throw err;
      this._noPaging = true;
      return all();
    }
    const list = res.brews || [];
    return keepId && res.total > list.length && !list.some((b) => b.id === keepId) ? all() : res;
  }

  // The next older page, appended (nothing shown changes).
  _loadMore() {
    if (this._more) return this._more;
    const brews = this._brews;
    if (!this._hass || !brews || !brews.length || brews.length >= this._total) return Promise.resolve();
    const token = this._loadToken;
    const run = this._hass
      .callWS({ type: `${DOMAIN}/brews`, limit: BREW_PAGE, before: brews[brews.length - 1].id, ...scaleOf(this._config) })
      .then(
        (res) => {
          if (token !== this._loadToken || !this._brews) return;
          const have = new Set(this._brews.map((b) => b.id));
          this._brews = this._brews.concat((res.brews || []).filter((b) => !have.has(b.id)));
          if (res.total != null) this._total = Math.max(res.total, this._brews.length);
        },
        (err) => {
          // (The oldest loaded one is gone: start over.)
          if (token === this._loadToken && err && err.code === "not_found") return this._load(this._brews?.[this._index]?.id);
        }
      )
      .finally(() => {
        if (this._more === run) this._more = null;
      });
    this._more = run;
    return run;
  }

  async _ensureBrew(summary = this._brews && this._brews[this._index]) {
    if (!summary) return;
    const cached = this._cache.get(summary.id);
    const stale = this._stale.delete(summary.id); // (a change while it is read marks it again)
    if (cached && !cached.provisional && !stale) return;
    let res;
    try {
      res = await this._hass.callWS({
        type: `${DOMAIN}/brew`,
        brew_id: summary.id,
        ...scaleOf(this._config),
      });
    } catch (err) {
      if (stale) this._stale.add(summary.id);
      throw err;
    }
    if (!res.brew) return;
    const next = readableCurves(res.brew);
    // The same drawn brew stays the same object: the chart is not drawn again.
    const drawn = (b) => JSON.stringify(b, (key, value) => (UNDRAWN.has(key) ? undefined : value));
    if (cached && !cached.provisional && drawn(cached) === drawn(next)) {
      for (const key of UNDRAWN) {
        if (key in next) cached[key] = next[key];
        else delete cached[key];
      }
    } else this._cache.set(summary.id, next);
  }

  // Whether the "older" (delta 1) / "newer" (-1) button can be used right
  // now: shown (not live, ready, replaying, no message, no confirmation
  // open) and enabled (not at the end of the list). The swipe uses the same.
  _navUsable(delta) {
    if (!this._navOpen()) return false;
    const btn = delta > 0 ? this._els.prev : this._els.next;
    return !!btn && !btn.disabled;
  }

  // The navigation is shown at all (stored brews, no live/ready view, no
  // replay, no message, no confirmation open); a button may still be
  // disabled at the end of the list.
  _navOpen() {
    const e = this._els;
    if (!e || !this._brews || !this._brews.length) return false;
    if (this._live || this._readyView() || this._pourView() || this._confirm) return false;
    return !(e.nav.classList.contains("hidden") || e.nav.classList.contains("replaying"));
  }

  // The buttons' path (and the swipe's): one step if the button is usable.
  _navStep(delta) {
    if (!this._navUsable(delta)) return false;
    this._step(delta);
    return true;
  }

  // --------------------------------------------------------------- rating

  // The stored brew that can be rated now: none while the card shows anything
  // else, and none from a backend without ratings.
  _rateable() {
    if (this._live || this._readyView() || this._pourView() || this._confirm || this._error || !this._brews) return null;
    const summary = this._brews[this._index];
    return summary && summary.rating !== undefined ? summary : null;
  }

  _syncRate() {
    const e = this._els;
    if (!e || !e.rate) return; // test doubles without it
    const summary = this._rateable();
    // A brew starting, browsing, a deletion: the popover goes (a started note is saved).
    if (this._rate && (!summary || summary.id !== this._rate.id)) this._closeRate(!!summary);
    e.rate.classList.toggle("hidden", !summary);
    if (!summary) return;
    // (Only a reloaded summary: the same one would take a just saved rating back.)
    if (this._rate && this._rate.summary !== summary) this._rate.el.brew = this._rate.summary = summary;
    const rating = (this._rate && this._rate.el.rating) || summary.rating || {};
    const score = rating.overall ? String(rating.overall) : "";
    const tastes = (rating.tastes || []).map((t) => this._t(`taste_${t}`)).join(", ");
    const value = [score, tastes].filter(Boolean).join(" · ");
    const html = value
      ? `${score}<span class="rate-tastes">${escapeHtml(`${score && tastes ? " · " : ""}${tastes}`)}</span>`
      : escapeHtml(this._t("rate"));
    if (this._rateHtml !== html || !e.rateText.firstChild) {
      this._rateHtml = html;
      // (Narrow card: the score alone; tastes without a score stay.)
      e.rateText.innerHTML = score ? html : escapeHtml(value || this._t("rate"));
    }
    e.rate.setAttribute("aria-label", value ? this._t("rate_label_value").replace("{v}", value) : this._t("rate_label"));
    e.rate.classList.toggle("failed", CoffeeAssistantRating.failed(summary.id));
  }

  _rated({ brew_id, row }) {
    const saved = row && this._brews && this._brews.find((b) => b.id === brew_id);
    if (saved) saved.rating = row.rating;
    this._syncRate();
  }

  _openRate() {
    const summary = this._rateable();
    const e = this._els;
    if (!summary || this._rate) return;
    const el = document.createElement("coffee-assistant-rating");
    el.variant = "popover";
    el.hass = this._hass;
    el.target = scaleOf(this._config);
    el.brew = summary;
    const link = document.createElement("a");
    link.className = "rate-link";
    link.slot = "aside";
    link.href = `/coffee-assistant/brew/${encodeURIComponent(summary.id)}${this._entryId ? `?entry_id=${encodeURIComponent(this._entryId)}` : ""}`;
    link.textContent = this._t("open_analysis");
    link.addEventListener("click", (ev) => this._openAnalysis(ev, link.getAttribute("href")));
    el.appendChild(link);
    // Focus stays inside: leaving at one end comes back at the other.
    const guard = (first) => {
      const g = document.createElement("span");
      g.tabIndex = 0;
      g.addEventListener("focus", () => (first ? el.focusLast(link) : el.focusFirst()));
      return g;
    };
    e.rateBox.replaceChildren(guard(true), el, guard(false));
    e.rateBox.setAttribute("aria-label", this._t("rate_label"));
    this._rate = { id: summary.id, el, summary };
    el.addEventListener("coffee-rating-changed", () => this._syncRate());
    // (Also after closing: a note saved then shows on the button.)
    el.addEventListener("coffee-rating-saved", (ev) => this._rated(ev.detail));
    e.ratePop.classList.add("on");
    try {
      e.ratePop.showPopover?.();
    } catch (_e) {
      // (no top layer: the fixed overlay does)
    }
    e.rate.setAttribute("aria-expanded", "true");
    const place = () => this._placeRate();
    const keys = (ev) => {
      if (ev.key !== "Escape") return;
      ev.stopPropagation();
      ev.preventDefault();
      this._closeRate(true);
    };
    const vv = window.visualViewport;
    window.addEventListener("keydown", keys, true);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    vv?.addEventListener("resize", place);
    const size = typeof ResizeObserver === "function" ? new ResizeObserver(place) : null;
    size?.observe(el);
    this._rate.off = () => {
      window.removeEventListener("keydown", keys, true);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
      vv?.removeEventListener("resize", place);
      size?.disconnect();
    };
    this._placeRate();
    el.focusFirst();
  }

  // Below the button, else above it, else against the bottom edge; never
  // taller than the window (it scrolls inside then).
  _placeRate() {
    if (!this._rate) return;
    const { rate, rateBox: box } = this._els;
    const vv = window.visualViewport;
    const top0 = vv ? vv.offsetTop : 0;
    const vh = vv ? vv.height : window.innerHeight;
    const vw = document.documentElement.clientWidth || window.innerWidth;
    const r = rate.getBoundingClientRect();
    const cap = Math.min(640, vh - 16);
    box.style.maxHeight = `${cap}px`;
    const h = Math.min(box.scrollHeight + 2, cap);
    const w = box.offsetWidth;
    const right = this._card.getBoundingClientRect().right - 16;
    box.style.left = `${Math.max(8, Math.min(right - w, vw - w - 8))}px`;
    const below = r.bottom + 6;
    const above = r.top - 6 - h;
    const top = below + h <= top0 + vh - 8 ? below : above >= top0 + 8 ? above : Math.max(top0 + 8, top0 + vh - 8 - h);
    box.style.top = `${top}px`;
  }

  _closeRate(refocus) {
    const open = this._rate;
    if (!open) return;
    this._rate = null;
    open.off();
    open.el.flush();
    const e = this._els;
    try {
      e.ratePop.hidePopover?.();
    } catch (_e) {
      // (not shown as a popover)
    }
    e.ratePop.classList.remove("on");
    e.rateBox.replaceChildren();
    e.rate.setAttribute("aria-expanded", "false");
    if (refocus) e.rate.focus({ preventScroll: true });
    this._syncRate();
  }

  // Into the panel without a page load (Home Assistant's own navigation).
  _openAnalysis(ev, url) {
    if (ev.button || ev.metaKey || ev.ctrlKey || ev.shiftKey) return;
    ev.preventDefault();
    this._closeRate(false);
    history.pushState(null, "", url);
    window.dispatchEvent(new CustomEvent("location-changed", { bubbles: true, composed: true }));
  }

  // --------------------------------------------------------------- swipe

  // Swipe between brews (0.7.0b7), anywhere on the card.
  _wireSwipe(card) {
    card.addEventListener("pointerdown", (ev) => this._swipeStart(ev));
    card.addEventListener("pointermove", (ev) => this._swipeMove(ev));
    card.addEventListener("pointerup", (ev) => this._swipeEnd(ev));
    card.addEventListener("pointercancel", () => { this._swipe = null; });
    // Capture: a click from a swipe's pointerup never reaches a button.
    card.addEventListener("click", (ev) => this._swipeClickGuard(ev), true);
  }

  _swipeStart(ev) {
    // Touch and pen only; a second finger (pinch) ends a running swipe.
    if (!ev.isPrimary || ev.pointerType === "mouse") {
      this._swipe = null;
      return;
    }
    this._swipe = {
      id: ev.pointerId,
      x: ev.clientX,
      y: ev.clientY,
      t: ev.timeStamp,
      samples: [[ev.timeStamp, ev.clientX]],
      // The buttons' locks as the finger went down: a brew that starts
      // (or ends) meanwhile does not make the card jump.
      usable: { 1: this._navUsable(1), [-1]: this._navUsable(-1) },
      open: this._navOpen(),
    };
  }

  _swipeMove(ev) {
    const s = this._swipe;
    if (!s || ev.pointerId !== s.id) return;
    s.samples.push([ev.timeStamp, ev.clientX]);
    // Keep only what the end speed needs (and one sample before it).
    const from = ev.timeStamp - SWIPE_SPEED_MS;
    while (s.samples.length > 2 && s.samples[1][0] <= from) s.samples.shift();
  }

  // Speed (px/ms) over the last SWIPE_SPEED_MS up to (t, x): from the
  // newest sample at or before that window's start.
  static _endSpeed(samples, t, x) {
    const from = t - SWIPE_SPEED_MS;
    let ref = samples[0];
    for (const smp of samples) {
      if (smp[0] <= from) ref = smp;
    }
    return Math.abs(x - ref[1]) / Math.max(1, t - ref[0]);
  }

  // Classify the gesture at pointerup: a swipe needs distance, speed, a
  // short duration and a mostly horizontal direction (constants above).
  // Returns the step made (1 older, -1 newer), 0 for a swipe without a
  // step, null for no swipe.
  _swipeEnd(ev) {
    const s = this._swipe;
    this._swipe = null;
    if (!s || ev.pointerId !== s.id) return null;
    const dx = ev.clientX - s.x;
    const dy = ev.clientY - s.y;
    const dt = Math.max(1, ev.timeStamp - s.t);
    const swipe =
      Math.abs(dx) >= SWIPE_MIN_PX &&
      Math.abs(dx) > SWIPE_RATIO * Math.abs(dy) &&
      dt <= SWIPE_MAX_MS &&
      CoffeeAssistantBrewCard._endSpeed(s.samples, ev.timeStamp, ev.clientX) >= SWIPE_MIN_SPEED;
    if (!swipe) return null;
    this._swipedAt = ev.timeStamp;
    // Finger to the right = the older brew (as the "older" button).
    const dir = dx > 0 ? 1 : -1;
    // Usable when the finger went down and still now.
    this._inSwipe = true;
    const ghosts = s.usable[dir] ? this._swipeGhosts() : null;
    const moved = s.usable[dir] ? this._navStep(dir) : false;
    this._inSwipe = false;
    if (moved) {
      this._swipeSlide(dir, ghosts);
      return dir;
    }
    (ghosts || []).forEach((g) => g && g.el.remove());
    // No step (end of the list, live, ...): no readout left frozen by the
    // swipe's pointermoves; at the end of the list a small spring.
    if (this._hover) {
      this._hover = null;
      this._renderChart();
      this._renderLegend();
    }
    // A spring only at the end of the list: the navigation was open when
    // the finger went down (and still is), this direction only blocked by
    // the list's end - not by a brew that started or ended meanwhile.
    if (s.open && !s.usable[dir] && this._navOpen()) this._swipeBounce(dir);
    return 0;
  }

  _swipeClickGuard(ev) {
    if (this._swipedAt != null && ev.timeStamp - this._swipedAt <= SWIPE_CLICK_GUARD_MS) {
      ev.stopPropagation();
      ev.preventDefault();
    }
  }

  // The content a swipe moves: header, stats, legend, chart.
  _swipeTargets() {
    return [this._head, this._els.stats, this._els.legend, this._chartBox].filter(
      (el) => el && typeof el.animate === "function"
    );
  }

  // An expand/collapse animation still runs on the content (e.g. the
  // fade-in after a live brew collapsed): no swipe animation on top.
  _contentAnimating() {
    return (this._anims.content || []).some((a) => a && a.playState === "running");
  }

  // The content a swipe moves as it is now (copies in the motion layer): they leave as the new brew comes in.
  _swipeGhosts() {
    if (!this._motionOn() || !this._mLayer || reducedMotion() || this._contentAnimating()) return null;
    return this._swipeTargets().map((el) => (el.offsetParent ? this._ghost(el, undefined, true) : null));
  }

  // New brew: slides in from the side the finger came from while the old one slides out
  // the other way (``ghosts``: copies of what was there), a crossfade - nothing jumps.
  _swipeSlide(dir, ghosts) {
    const drop = () => (ghosts || []).forEach((g) => g && g.el.remove());
    if (reducedMotion() || this._contentAnimating()) return drop();
    // (The slide adds to what the layout's glide moves (composite add), the fade is its own animation: neither hides the other.)
    const delay = ghosts ? mt(MOTION.EXIT_MS * MOTION.ENTER_AFTER_EXIT) : 0;
    this._swipeTargets().forEach((el, i) => {
      el.animate([{ opacity: ghosts ? 0 : 0.4 }, { opacity: 1 }], { duration: mt(SWIPE_ANIM_MS), delay, easing: MOTION.EASE_ENTER, fill: "backwards" });
      el.animate([{ transform: `translateX(${-dir * SWIPE_SLIDE_PX}px)` }, { transform: "translateX(0px)" }], { duration: mt(SWIPE_ANIM_MS), delay, easing: MOTION.EASE_ENTER, composite: "add", fill: "backwards" });
      const g = ghosts && ghosts[i];
      if (g) {
        const a = animateM(g.el, [{ opacity: g.opacity, transform: "none" }, { opacity: 0, transform: `translateX(${dir * SWIPE_SLIDE_PX}px)` }], { duration: MOTION.EXIT_MS, easing: MOTION.EASE_EXIT, fill: "forwards" });
        if (a) a.onfinish = a.oncancel = () => g.el.remove();
        else g.el.remove();
      }
    });
  }

  // End of the list: a small spring in the swipe's direction, no change.
  _swipeBounce(dir) {
    if (reducedMotion() || this._contentAnimating()) return;
    const frames = [
      { transform: "none" },
      { transform: `translateX(${dir * SWIPE_BOUNCE_PX}px)` },
      { transform: "none" },
    ];
    for (const el of this._swipeTargets()) {
      el.animate(frames, { duration: mt(SWIPE_ANIM_MS + 60), easing: MOTION.EASE_ENTER });
    }
  }

  async _step(delta) {
    if (!this._brews) return;
    if (this._index + delta >= this._brews.length && this._index + delta < this._total) await this._loadMore();
    const next = this._index + delta;
    if (next < 0 || next >= this._brews.length) return;
    this._index = next;
    this._hover = null;
    this._render();
    await this._fetchBrew();
  }

  // The shown brew's profile (after a step, or retried after it failed).
  // A failure shows the error (which hides the navigation), so it is
  // retried with the subscribe/load backoff until the brew arrives; the
  // list and the position are kept.
  async _fetchBrew() {
    const token = this._loadToken;
    const index = this._index;
    try {
      await this._ensureBrew();
    } catch (err) {
      // A reload or another step since then owns the card now.
      if (token !== this._loadToken || index !== this._index) return;
      this._error = (err && err.message) || this._t("error");
      this._brewFailed = true;
      this._scheduleRetry();
      this._render();
      return;
    }
    if (token !== this._loadToken || index !== this._index) return this._drawLate();
    if (this._brewFailed) {
      this._brewFailed = false;
      this._error = null;
      this._retrySucceeded();
    }
    this._render();
  }

  // ------------------------------------------------------------- expansion

  _wantExpanded() {
    // (A boolean: ``set hass`` compares it, and renders when it differs.)
    return !!(
      this._built &&
      this.isConnected &&
      this._config.expand_when_active === true &&
      this._liveKnown &&
      (this._isActive() || (this._holdExpanded && this._expanded)) &&
      !this._inEditor()
    );
  }

  // Dashboard edit mode or the card editor preview: properties Home
  // Assistant sets on the card, an editor ancestor, or a lovelace object in
  // edit mode on the way up to hui-root.
  _inEditor() {
    if (this._editMode || this._preview) return true;
    let n = composedParent(this);
    for (let i = 0; n && i < 200; i++) {
      const tag = (n.localName || "").toLowerCase();
      if (EDITOR_TAGS.has(tag)) return true;
      if (n.editMode === true || n.preview === true) return true;
      if (n.lovelace && n.lovelace.editMode) return true;
      if (tag === "hui-root") break;
      n = composedParent(n);
    }
    return false;
  }

  // Area the card expands over (viewport px): the dashboard view below the
  // app header, to the viewport's right and bottom edges; the whole viewport
  // when HA's structure is not found. Plus the inset the sections view uses.
  _expandArea() {
    const de = document.documentElement || {};
    const vw = de.clientWidth || window.innerWidth || 0;
    const vh = de.clientHeight || window.innerHeight || 0;
    const path = [];
    let view = null;
    let root = null;
    let n = composedParent(this);
    for (let i = 0; n && i < 200; i++) {
      const tag = (n.localName || "").toLowerCase();
      if (tag) path.push(n);
      if (tag === "hui-view-container" || tag === "hui-view") view = n; // outermost wins
      if (tag === "hui-root") {
        root = n;
        break;
      }
      n = composedParent(n);
    }
    let left = 0;
    let top = 0;
    if (view && view.getBoundingClientRect) {
      left = Math.max(0, Math.min(vw, view.getBoundingClientRect().left));
    }
    const header = root && root.shadowRoot && root.shadowRoot.querySelector(".header");
    if (header && header.getBoundingClientRect) {
      const cs = getComputedStyle(header);
      const r = header.getBoundingClientRect();
      if (cs.display !== "none" && cs.visibility !== "hidden" && r.height > 0) {
        top = Math.max(0, Math.min(vh, r.bottom));
      }
    }
    return { left, top, right: vw, bottom: vh, inset: this._expandInset(path, view) };
  }

  // Padding of the view around its sections: the computed paddings of the
  // ancestors between the card's section and the view (inclusive). The
  // default when the structure is not found or the sum is implausible.
  _expandInset(path, view) {
    const fallback = { x: EXPAND_INSET, y: EXPAND_INSET };
    if (!view) return fallback;
    const end = path.indexOf(view);
    let start = path.findIndex((el) => /^hui-(grid-)?section$/.test(el.localName || ""));
    if (end < 0 || start < 0 || start >= end) return fallback;
    let x = 0;
    let y = 0;
    for (let i = start + 1; i <= end; i++) {
      const cs = getComputedStyle(path[i]);
      x += (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.borderLeftWidth) || 0);
      y += (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.borderTopWidth) || 0);
    }
    if (!(x >= 0 && x <= EXPAND_INSET_MAX && y >= 0 && y <= EXPAND_INSET_MAX)) return fallback;
    return { x, y };
  }

  // Positions backdrop and card in the fixed layer (also on resize).
  _layoutExpanded() {
    const a = this._expandArea();
    const w = Math.max(0, a.right - a.left);
    const h = Math.max(0, a.bottom - a.top);
    const ix = Math.min(a.inset.x, w / 4);
    const iy = Math.min(a.inset.y, h / 4);
    const rect = {
      left: a.left + ix,
      top: a.top + iy,
      width: Math.max(0, w - 2 * ix),
      height: Math.max(0, h - 2 * iy),
    };
    rect.right = rect.left + rect.width;
    rect.bottom = rect.top + rect.height;
    this._expandRect = rect;
    const bs = this._backdrop.style;
    bs.left = `${a.left}px`;
    bs.top = `${a.top}px`;
    bs.width = `${w}px`;
    bs.height = `${h}px`;
    this._backdrop.classList.add("on");
    const cs = this._card.style;
    cs.left = `${rect.left}px`;
    cs.top = `${rect.top}px`;
    cs.width = `${rect.width}px`;
    cs.height = `${rect.height}px`;
    this._card.classList.add("expanded");
    this._relayout = true;
  }

  _cardRadius() {
    const r = parseFloat(getComputedStyle(this._card).borderTopLeftRadius);
    return Number.isFinite(r) ? r : 12;
  }

  // Cancels every expansion animation; returns what was visible just before
  // (clip inset of the surface, backdrop opacity, content opacities), so the
  // next animation starts where the last one stopped.
  _cgReset() {
    if (!this._cg) return;
    const H1 = this._cg.H1;
    this._cg = null;
    if (this._chartBox) this._chartBox.style.transform = "";
    if (this._expanded && H1) this._applyChartHeight(H1);
  }

  _stopExpandAnims() {
    const a = this._anims;
    const seen = { clip: null, backdrop: null, content: new Map() };
    if (a.surface) seen.clip = parseInset(getComputedStyle(this._card).clipPath);
    if (a.backdrop) {
      const o = parseFloat(getComputedStyle(this._backdrop).opacity);
      if (Number.isFinite(o)) seen.backdrop = o;
    }
    for (const anim of a.content) {
      const el = anim.effect && anim.effect.target;
      if (el && !seen.content.has(el)) {
        const o = parseFloat(getComputedStyle(el).opacity);
        if (Number.isFinite(o)) seen.content.set(el, o);
      }
    }
    for (const anim of [a.surface, a.backdrop, ...a.content]) if (anim) anim.cancel();
    this._anims = { surface: null, backdrop: null, content: [], move: a.move || [] };
    return seen;
  }

  // Called by every render: expands or collapses when the wanted state
  // differs from the current one.
  _syncExpansion() {
    const want = !!this._wantExpanded();
    const on = this._xPhase === "expanding" || this._xPhase === "expanded";
    if (want === on) return;
    const animate =
      !this._instant && typeof this._card.animate === "function";
    // Reduced motion: no surface movement, a short crossfade of the layer.
    if (animate && reducedMotion()) {
      if (want) this._expandReduced();
      else this._collapseReduced();
      return;
    }
    if (want) this._expand(animate);
    else this._collapse(animate);
  }

  _expand(animate) {
    const seen = this._stopExpandAnims();
    let from = seen.clip;
    let slotCopy = null;
    this._enterBase = EXPAND_MS;
    if (this._xPhase === "idle") {
      // The host stays in the grid with its current size (placeholder).
      const slot = this.getBoundingClientRect();
      this._enterBase = EXPAND_MS;
      // A slot of another width than the layer: the content cannot move
      // over, so the slot's look (a copy) fades out above the growing
      // surface while the layer's content comes in (see _layerCopy).
      if (animate && Math.abs(slot.width - this._expandAreaWidth()) > 2) slotCopy = this._layerCopy(slot);
      this._hostHeight = this.style.height;
      this.style.height = `${slot.height}px`;
      this._expanded = true;
      this._layoutExpanded();
      from = insetBetween(slot, this._expandRect);
      // Motion: the same width in the slot and expanded (a full-width card):
      // the content morphs in place - it moves with the surface from the
      // slot's place, the chart's height glides with the surface's edge
      // (_geometry), tiles and header pieces crossfade - instead of
      // fading out and in again.
      this._morphFrom = animate && Math.abs(slot.width - this._expandRect.width) <= 2 ? { dx: slot.left - this._expandRect.left, dy: slot.top - this._expandRect.top } : null;
      window.addEventListener("resize", this._onExpandResize);
      window.addEventListener("orientationchange", this._onExpandResize);
      for (const el of [this._backdrop, this._card]) {
        el.addEventListener("touchmove", this._blockScroll, { passive: false });
        el.addEventListener("wheel", this._blockScroll, { passive: false });
      }
      this._enterFrom = null;
    } else {
      // Interrupting a collapse: the content fades in from where it is.
      this._enterFrom = seen.content;
    }
    // From collapsing: the deferred render now shows the active view.
    this._chartHGoal = null;
    this._collapseMorph = null;
    this._renderHeld = false;
    this._renderDeferred = false;
    this._card.classList.add("fill");
    if (!animate) {
      this._xPhase = "expanded";
      this._enterPending = false;
      return;
    }
    this._xPhase = "expanding";
    const radius = this._cardRadius();
    const surface = this._card.animate(
      [{ clipPath: insetCss(from || [0, 0, 0, 0], radius) }, { clipPath: insetCss([0, 0, 0, 0], radius) }],
      { duration: mt(EXPAND_MS), easing: EXPAND_EASE }
    );
    surface.onfinish = () => {
      if (this._anims.surface !== surface) return;
      this._anims.surface = null;
      this._xPhase = "expanded";
    };
    this._anims.surface = surface;
    const b0 = seen.backdrop != null ? seen.backdrop : 0;
    this._anims.backdrop = this._backdrop.animate([{ opacity: b0 }, { opacity: 1 }], {
      duration: mt(BACKDROP_MS * (1 - b0)),
      easing: "linear",
    });
    const morph = this._morphFrom;
    this._morphFrom = null;
    if (morph || this._morphing) {
      // Morph: the content moves from where it was; it changes with the render.
      this._morphing = true;
      this._enterPending = false;
      this._moveContent(morph ? [morph.dx, morph.dy] : null, [0, 0]);
      return;
    }
    if (slotCopy) {
      this._enterBase = MOTION.EXIT_MS * MOTION.ENTER_AFTER_EXIT;
      this._plainRender = true; // (the render that follows is the new look at once; the old one is the copy)
      this._copyOut(slotCopy, MOTION.EXIT_MS);
    }
    this._enterPending = true; // after the render: the new elements enter
  }

  // The width the layer will have (before it is laid out).
  _expandAreaWidth() {
    const a = this._expandArea();
    const w = Math.max(0, a.right - a.left);
    return Math.max(0, w - 2 * Math.min(a.inset.x, w / 4));
  }

  // A copy of the card as it looks now (running animations included) in a
  // fixed layer above everything of the card, at `rect`. It is what the
  // user saw; it fades out where it is while the card changes underneath.
  _layerCopy(rect) {
    const copy = cloneShown(this._card, false);
    copy.style.opacity = "";
    copy.classList.add("m-card-copy");
    copy.setAttribute("aria-hidden", "true");
    Object.assign(copy.style, {
      position: "fixed",
      left: `${rect.left}px`,
      top: `${rect.top}px`,
      width: `${rect.width}px`,
      height: `${rect.height}px`,
      margin: "0",
      zIndex: String(EXPAND_Z + 2),
      pointerEvents: "none",
      clipPath: "none",
    });
    this.shadowRoot.appendChild(copy);
    (this._xCopies || (this._xCopies = new Set())).add(copy);
    // (Pieces still fading out in the card's motion layer are in the copy now.)
    if (this._mLayer) for (const g of Array.from(this._mLayer.children)) g.remove();
    return copy;
  }

  _copyAnim(a) {
    this._xCopyAnims = (this._xCopyAnims || []).filter((x) => x.playState === "running" || x.playState === "pending");
    if (a) this._xCopyAnims.push(a);
    return a;
  }

  // A layer copy leaves: it fades (on the exit curve) and is removed.
  _copyOut(copy, ms, extra) {
    const a = animateM(copy, [{ opacity: 1 }, { opacity: 0 }], { duration: ms, easing: MOTION.EASE_EXIT, fill: "forwards" });
    if (a) this._copyAnim(a);
    const done = () => {
      copy.remove();
      if (this._xCopies) this._xCopies.delete(copy);
      if (extra) extra();
    };
    if (a) a.onfinish = a.oncancel = done;
    else done();
    return a;
  }

  // The content's move with the surface (morph): from `from` to `to`
  // ([dx, dy] px; null: from where it is drawn now).
  _moveContent(from, to) {
    const kids = Array.from(this._card.children).filter((el) => el !== this._backdrop);
    const old = this._anims.move || [];
    let cur = from;
    if (!cur && old.length) {
      const m = new DOMMatrixReadOnly(getComputedStyle(kids[0]).transform === "none" ? undefined : getComputedStyle(kids[0]).transform);
      cur = [m.m41, m.m42];
    }
    for (const a of old) a.cancel();
    cur = cur || [0, 0];
    this._anims.move = kids.map((el) =>
      el.animate([{ transform: `translate(${cur[0]}px, ${cur[1]}px)` }, { transform: `translate(${to[0]}px, ${to[1]}px)` }], {
        duration: mt(MOTION.MOVE_MS),
        easing: MOTION.EASE_MOVE,
        fill: "forwards",
        composite: "add",
      })
    );
    const last = this._anims.move[0];
    if (last) last.onfinish = () => {
      if (this._anims.move && this._anims.move[0] === last && to[0] === 0 && to[1] === 0) {
        for (const a of this._anims.move) a.cancel();
        this._anims.move = [];
      }
    };
  }

  // Reduced motion: the layer changes at once under a crossfade - a copy of
  // the card as it was fades out where it was, the card fades in where it
  // is now (with the backdrop).
  _layerCrossfade(apply, backdropTo) {
    const r = this._card.getBoundingClientRect();
    const copy = cloneShown(this._card, false);
    // The copy shows the card as it is drawn now: a crossfade still under way (interrupted) is in its opacity.
    const co = parseFloat(getComputedStyle(this._card).opacity);
    const o1 = Number.isFinite(co) ? co : 1;
    copy.style.opacity = String(o1);
    copy.classList.add("m-card-copy");
    copy.setAttribute("aria-hidden", "true");
    Object.assign(copy.style, { position: "fixed", left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px`, margin: "0", zIndex: String(EXPAND_Z + 1), pointerEvents: "none", clipPath: "none" });
    this.shadowRoot.appendChild(copy);
    const b0 = parseFloat(getComputedStyle(this._backdrop).opacity) || 0;
    apply();
    const o = { duration: MOTION.REDUCED_MS, easing: "linear" };
    const out = animateM(copy, [{ opacity: o1 }, { opacity: 0 }], { ...o, fill: "forwards" });
    if (out) out.onfinish = () => copy.remove();
    else copy.remove();
    animateM(this._card, [{ opacity: 0 }, { opacity: 1 }], o);
    if (backdropTo) {
      this._backdrop.classList.add("on");
      this._anims.backdrop = animateM(this._backdrop, [{ opacity: backdropTo > 0 ? 0 : b0 || 1 }, { opacity: backdropTo > 0 ? 1 : 0 }], { ...o, fill: "forwards" });
    }
  }

  _expandReduced() {
    this._layerCrossfade(() => this._expand(false), 1);
  }

  _collapseReduced() {
    if (!this._expandRect) return this._collapse(false);
    // (The backdrop fades on its own: the copy above it shows the layer.)
    const bd = this._backdrop;
    this._layerCrossfade(() => this._collapse(false));
    bd.classList.add("on");
    const a = animateM(bd, [{ opacity: 1 }, { opacity: 0 }], { duration: MOTION.REDUCED_MS, easing: "linear", fill: "forwards" });
    if (a) a.onfinish = () => {
      if (!this._expanded) bd.classList.remove("on");
      a.cancel();
    };
  }

  _collapse(animate) {
    // (The layer's copy is made before the animations stop: it shows what is on screen.)
    const slotH = this._heightMode === "fill" ? null : typeof this._heightMode === "number" ? this._heightMode : CHART_HEIGHT;
    const sameSlot = slotH != null && !!this._expandRect && Math.abs(this.getBoundingClientRect().width - this._expandRect.width) <= 2;
    const copy = animate && this._expandRect && !sameSlot ? this._layerCopy(this._expandRect) : null;
    // A chart glide under way (the expanded chart's top) goes on through the morph, from where it is drawn;
    // it ends with the collapse (_finishCollapse). Every other way back starts from the settled chart.
    if (!(animate && this._expandRect && sameSlot)) this._cgReset();
    const seen = this._stopExpandAnims();
    this._enterPending = false;
    if (!animate || !this._expandRect) {
      this._finishCollapse(false);
      return;
    }
    // Motion: the same width in the slot (and a chart of a known height
    // there): the content stays and moves with the surface; the chart's
    // height glides to the slot's. No fade to empty, no swap at the end.
    const slotChartH = this._heightMode === "fill" ? null : typeof this._heightMode === "number" ? this._heightMode : CHART_HEIGHT;
    if (slotChartH != null && Math.abs(this.getBoundingClientRect().width - this._expandRect.width) <= 2) {
      // The surface's target needs the view now being rendered: set up
      // right after the render (_afterRender), before the frame is drawn.
      this._xPhase = "collapsing";
      this._morphing = true;
      this._renderHeld = false;
      this._renderDeferred = false;
      this._chartHGoal = slotChartH;
      this._collapseMorph = { seen, slotChartH };
      return;
    }
    this._collapseCrossfade(seen, copy);
  }

  // The collapse into a slot of another width: the layer as it is (the
  // finished curve, the result) becomes a copy that shrinks into the slot's
  // rect on the surface's curve and fades out above the card, which is back
  // in its slot at once and shows what belongs there. No blank layer, no
  // cut: the one look goes while the other is already there.
  _collapseCrossfade(seen, copy) {
    const card = this._card;
    const radius = this._cardRadius();
    const slot = this.getBoundingClientRect();
    const rect = this._expandRect;
    const to = insetBetween(slot, rect);
    const surface = this._copyAnim(animateM(copy, [{ clipPath: insetCss(seen.clip || [0, 0, 0, 0], radius) }, { clipPath: insetCss(to, radius) }], {
      duration: COLLAPSE_MS,
      easing: COLLAPSE_EASE,
      fill: "forwards",
    }));
    // The card in the slot is above the backdrop (which fades with the layer).
    card.style.position = "relative";
    card.style.zIndex = String(EXPAND_Z + 1);
    const bd = this._backdrop;
    const b0 = seen.backdrop != null ? seen.backdrop : 1;
    this._unfix();
    this._xPhase = "idle";
    this._chartHGoal = null;
    this._restoreHeight();
    this._relayout = true;
    this._renderHeld = false;
    this._renderDeferred = false;
    for (const a of this._anims.move || []) a.cancel();
    this._anims.move = [];
    // (The slot lays the chart out anew: the layer's ticks stay with the copy.)
    this._chartFresh();
    this._morphing = false;
    this._plainRender = true; // (the render that follows shows the new view at once, under the copy)
    bd.classList.add("on");
    const ba = animateM(bd, [{ opacity: b0 }, { opacity: 0 }], { duration: BACKDROP_MS, delay: COLLAPSE_MS - BACKDROP_MS, easing: "linear", fill: "both" });
    this._anims.backdrop = ba;
    const finish = () => {
      if (!this._expanded) bd.classList.remove("on");
      if (ba) ba.cancel();
      card.style.position = "";
      card.style.zIndex = "";
    };
    if (ba) ba.onfinish = finish;
    else finish();
    this._copyOut(copy, COLLAPSE_MS);
    if (surface) surface.onfinish = () => surface.cancel();
    // What belongs in the slot comes in as the layer's look goes. The chart
    // (its labels would stand twice at other places) changes as fast as an
    // expand's content does: the copy's chart leaves first, the slot's comes in.
    const cc = copy.querySelector(":scope > .chart");
    // (From what the layer's chart shows: it may still be coming in.)
    const cc0 = cc && cc.style.opacity !== "" && Number.isFinite(parseFloat(cc.style.opacity)) ? parseFloat(cc.style.opacity) : 1;
    const chartOut = this._copyAnim(animateM(cc, [{ opacity: cc0 }, { opacity: 0 }], { duration: MOTION.EXIT_MS, easing: MOTION.EASE_EXIT, fill: "forwards" }));
    for (const el of Array.from(card.children)) {
      if (el === this._mLayer || el === bd || el.classList.contains("hidden")) continue;
      const isChart = el === this._chartBox;
      const ea = animateM(el, [{ opacity: 0 }, { opacity: 1 }], {
        duration: MOTION.ENTER_MS,
        delay: isChart && chartOut ? MOTION.EXIT_MS * MOTION.ENTER_AFTER_EXIT + CHART_ENTER_DELAY : MOTION.MOVE_MS * 0.4,
        easing: MOTION.EASE_ENTER,
        fill: "backwards",
      });
      if (ea) this._anims.content.push(ea);
    }
  }

  // The chart starts over (a new width or place): no old scales or ticks
  // to glide from.
  _chartFresh() {
    this._geo = null;
    this._geoTw = null;
    this._tickSt = null;
    this._tickReset = true;
    this._es = null;
    this._pc = null;
    this._chartKind = null;
    if (this._chartBox) this._chartBox.textContent = "";
  }

  // The collapse as a morph (see _collapse): the slot gets the height the
  // view just rendered will have there (same width: same head, tiles and
  // legend; the chart at its slot height), the content moves with the
  // surface, the chart's height glides to the slot's. No fade to empty.
  _startCollapseMorph(seen, slotChartH) {
    const c = this._card;
    const pad = parseFloat(getComputedStyle(c).paddingBottom) || 0;
    const natural = Math.ceil(this._chartBox.offsetTop + slotChartH + pad + 2 * c.clientTop);
    let slot = this.getBoundingClientRect();
    if (Math.abs(natural - slot.height) > 0.5) {
      this.style.height = `${natural}px`;
      slot = this.getBoundingClientRect();
    }
    const radius = this._cardRadius();
    const to = insetBetween(slot, this._expandRect);
    this._renderChart();
    this._moveContent(null, [slot.left - this._expandRect.left, slot.top - this._expandRect.top]);
    const surface = c.animate([{ clipPath: insetCss(seen.clip || [0, 0, 0, 0], radius) }, { clipPath: insetCss(to, radius) }], {
      duration: mt(COLLAPSE_MS),
      easing: COLLAPSE_EASE,
      fill: "both",
    });
    surface.onfinish = () => {
      if (this._anims.surface === surface) this._finishCollapse("morph");
    };
    this._anims.surface = surface;
    const b0 = seen.backdrop != null ? seen.backdrop : 1;
    this._anims.backdrop = this._backdrop.animate([{ opacity: b0 }, { opacity: 0 }], {
      duration: mt(BACKDROP_MS),
      delay: mt(COLLAPSE_MS - BACKDROP_MS),
      easing: "linear",
      fill: "both",
    });
  }

  // Back into the grid slot. `fade` "morph": after the collapse morph, the
  // view is rendered at once (the same picture).
  _finishCollapse(fade) {
    this._stopExpandAnims();
    this._unfix();
    this._cgReset();
    this._xPhase = "idle";
    this._chartHGoal = null;
    this._restoreHeight();
    this._relayout = true;
    this._renderHeld = false;
    this._renderDeferred = false;
    for (const a of this._anims.move || []) a.cancel();
    this._anims.move = [];
    if (fade === "morph") {
      // The content is where the slot shows it: no fade, the same picture.
      this._morphing = false;
      this._render();
      return;
    }
    this._morphing = false; // (called from a render, which goes on)
  }

  // Removes the fixed layer and the placeholder size.
  _unfix() {
    window.removeEventListener("resize", this._onExpandResize);
    window.removeEventListener("orientationchange", this._onExpandResize);
    for (const el of [this._backdrop, this._card]) {
      if (!el) continue;
      el.removeEventListener("touchmove", this._blockScroll, { passive: false });
      el.removeEventListener("wheel", this._blockScroll, { passive: false });
    }
    this._expanded = false;
    this._expandRect = null;
    this._enterFrom = null;
    if (this._card) {
      this._card.classList.remove("expanded");
      for (const k of ["left", "top", "width", "height"]) this._card.style[k] = "";
      this._card.classList.toggle("fill", this._heightMode === "fill");
    }
    if (this._backdrop) this._backdrop.classList.remove("on");
    if (this._hostHeight !== null) {
      this.style.height = this._hostHeight;
      this._hostHeight = null;
    }
  }

  // Card removed: nothing may stay fixed, clipped or animating.
  _teardownExpansion() {
    if (!this._built) return;
    this._cgReset();
    for (const c of this._xCopies || []) {
      for (const a of c.getAnimations ? c.getAnimations() : []) a.cancel();
      c.remove();
    }
    if (this._xCopies) this._xCopies.clear();
    for (const a of this._xCopyAnims || []) a.cancel();
    this._xCopyAnims = [];
    if (this._card) {
      this._card.style.position = "";
      this._card.style.zIndex = "";
    }
    this._stopExpandAnims();
    for (const a of this._anims.move || []) a.cancel();
    this._anims.move = [];
    this._chartHGoal = null;
    this._morphing = false;
    const wasExpanded = this._expanded;
    this._unfix();
    this._xPhase = "idle";
    this._enterPending = false;
    this._renderHeld = false;
    this._renderDeferred = false;
    if (wasExpanded) this._restoreHeight();
  }

  // After the content is rendered: re-measure the chart for a new layout,
  // then let the content enter (expand animation).
  _afterRender() {
    if (this._relayout) {
      this._relayout = false;
      const w = Math.round(this._chartBox.getBoundingClientRect().width);
      if (w && w !== this._width) {
        this._width = w;
        this._renderChart();
      }
    }
    if (this._expanded) this._fit();
    if (this._collapseMorph) {
      const { seen, slotChartH } = this._collapseMorph;
      this._collapseMorph = null;
      if (this._xPhase === "collapsing") this._startCollapseMorph(seen, slotChartH);
    }
    if (this._enterPending) {
      this._enterPending = false;
      this._enter();
    }
  }

  // Ready/live content entering after the surface: head, stats and legend
  // (stable containers; the live stats replace their children every frame)
  // fade in and move up a little, staggered; the chart wipes in from the
  // left. After an interrupted collapse each starts at its current opacity.
  _enter() {
    if (typeof this._card.animate !== "function") return;
    const from = this._enterFrom;
    this._enterFrom = null;
    const o0 = (el) => (from && from.has(el) ? from.get(el) : 0);
    const base = this._enterBase != null ? this._enterBase : EXPAND_MS;
    const opts = (delay, duration) => ({ duration: mt(duration), delay: mt(delay), easing: MOTION.EASE_ENTER, fill: "backwards" });
    const lift = (el) => [
      { opacity: o0(el), transform: from ? "none" : `translateY(${MOTION.LIFT_PX}px)` },
      { opacity: 1, transform: "none" },
    ];
    const content = this._anims.content;
    // The legend ends ENTER_STAGGER * 2 + ENTER_MS (400 ms), the chart
    // CHART_ENTER_DELAY + CHART_ENTER_MS (300 ms) after the surface.
    [this._head, this._els.stats, this._els.legend].forEach((el, i) =>
      content.push(el.animate(lift(el), opts(base + i * ENTER_STAGGER, ENTER_MS)))
    );
    const chart = this._chartBox;
    const chartFrames = from
      ? [{ opacity: o0(chart) }, { opacity: 1 }]
      : [
          { opacity: 0, clipPath: "inset(0 100% 0 0)" },
          { opacity: 1, clipPath: "inset(0 0 0 0)" },
        ];
    content.push(chart.animate(chartFrames, opts(base + CHART_ENTER_DELAY, CHART_ENTER_MS)));
  }

  // ---------------------------------------------------------------- motion
  // Pieces of the card come and go with a fade (presence), change with a
  // crossfade (a copy of the old state fades out above the new one, which
  // comes in) and move with FLIP (laid out at once, drawn from the old
  // place to the new one). See MOTION for the timings.

  // Animations only once the card shows a state the user sees change
  // (not the snapshot a new subscription starts with, not hidden).
  _motionOn() {
    return this._built && !this._plainRender && !this._instant && this.isConnected && this._visible() && typeof this._card.animate === "function";
  }

  // A copy of `el` as it looks now (running animations included, then
  // stopped) in the card's motion layer, at its place. `wrap`: classes of
  // a holder the copy needs for its styles (e.g. "legend" for a key).
  _ghost(el, wrap, keep = false) {
    // What the original's animated nodes show goes onto the copy (``keep``: the original goes on animating).
    const clone = cloneShown(el, !keep);
    clone.style.opacity = "";
    // The element's own opacity as shown; its place as drawn (incl. moves,
    // which the motion layer shares when they are the content's).
    const own = el.getAnimations().some((a) => !a.animationName) ? shownStyle(el) : null;
    const r = el.getBoundingClientRect();
    const L = this._mLayer.getBoundingClientRect();
    const holder = wrap ? document.createElement("div") : clone;
    if (wrap) {
      holder.className = wrap;
      holder.appendChild(clone);
    }
    holder.classList.add("m-ghost");
    holder.classList.remove("hidden");
    holder.removeAttribute("id");
    holder.setAttribute("aria-hidden", "true");
    Object.assign(holder.style, {
      left: `${(r.left - L.left)}px`,
      top: `${(r.top - L.top)}px`,
      // (Fractional: a rounded width would cut a text to an ellipsis.)
      width: `${Math.max(el.offsetWidth, r.width)}px`,
      height: `${Math.max(el.offsetHeight, r.height)}px`,
    });
    if (own) holder.style.opacity = String(own.opacity);
    this._mLayer.appendChild(holder);
    return { el: holder, opacity: own ? own.opacity : 1 };
  }

  // A ghost leaving: fades (and rises a little, blurred), then is removed.
  _ghostOut(g, opts = {}) {
    const blur = opts.blur ? `blur(${MOTION.BLUR_PX}px)` : "blur(0px)";
    const a = animateM(
      g.el,
      [
        { opacity: g.opacity, transform: "none", filter: "blur(0px)" },
        { opacity: 0, transform: opts.scale ? `scale(${MOTION.BADGE_FROM})` : opts.still ? "none" : `translateY(${-MOTION.RISE_PX}px)`, filter: blur },
      ],
      { duration: opts.duration || MOTION.EXIT_MS, delay: opts.delay || 0, easing: MOTION.EASE_EXIT, fill: "forwards" }
    );
    if (!a) g.el.remove();
    else a.onfinish = a.oncancel = () => g.el.remove();
    return a;
  }

  // Pieces coming in: fade, rise and (with blur) sharpen, staggered.
  _enterEls(els, opts = {}) {
    const from = { opacity: 0, transform: opts.from || `translateY(${MOTION.LIFT_PX}px)` };
    if (opts.blur) from.filter = `blur(${MOTION.BLUR_PX}px)`;
    // (To the element's own opacity: a disabled button stays at its 0.4.)
    const base = (el) => (el.getAnimations().some((a) => !a.animationName) ? 1 : parseFloat(getComputedStyle(el).opacity) || 1);
    return els.map((el, i) =>
      animateM(el, [from, { opacity: base(el), transform: "none", ...(opts.blur ? { filter: "blur(0px)" } : {}) }], {
        duration: opts.duration || MOTION.ENTER_MS,
        delay: (opts.delay || 0) + i * (opts.stagger != null ? opts.stagger : MOTION.STAGGER_MS),
        easing: MOTION.EASE_ENTER,
        fill: "backwards",
      })
    );
  }

  // An element shown or hidden (the "hidden" class). Going: a copy fades
  // where it was while the element leaves the layout at once and its
  // neighbours move up after a beat. Coming: the neighbours make room, then
  // it fades and rises in (kind "badge": scales in from MOTION.BADGE_FROM),
  // a beat later when something just left there. Interrupted: from what it
  // shows now.
  _presence(el, on, kind) {
    if (!el) return;
    if (!this._motionOn()) {
      el.classList.toggle("hidden", !on);
      return;
    }
    const shown = !el.classList.contains("hidden");
    if (shown === on) return;
    const prev = el._mPres && el._mPres.playState !== "finished" && el._mPres.playState !== "idle" ? el._mPres : null;
    const seen = prev ? shownStyle(el) : null;
    if (prev) prev.cancel();
    el._mPres = null;
    if (!this._motionOn() || (!on && !el.offsetParent)) {
      el.classList.toggle("hidden", !on);
      return;
    }
    const off = kind === "badge" ? `scale(${MOTION.BADGE_FROM})` : `translateY(${MOTION.LIFT_PX / 2}px)`;
    const mates = () => Array.from(el.parentElement ? el.parentElement.children : []).filter((x) => x !== el && !x.classList.contains("hidden") && x !== this._mLayer);
    const now = performance.now();
    if (on) {
      const moved = this._flip(mates(), () => el.classList.remove("hidden"));
      const afterExit = now - (this._lastExit || -1e9) < 32;
      const delay = seen ? 0 : moved ? MOTION.MOVE_MS * 0.5 : afterExit ? MOTION.EXIT_MS * 0.9 : 0;
      el._mPres = animateM(el, [{ opacity: seen ? seen.opacity : 0, transform: seen ? seen.transform : off }, { opacity: 1, transform: "none" }], {
        duration: MOTION.ENTER_MS,
        delay,
        easing: MOTION.EASE_ENTER,
        fill: "backwards",
      });
      return;
    }
    const g = this._ghost(el);
    // (It leaves from what it shows: an animation of its own - a crossfade still coming in - is in the ghost's opacity already.)
    if (seen) {
      g.el.style.opacity = String(seen.opacity);
      g.opacity = seen.opacity;
    }
    this._lastExit = now;
    this._flip(mates(), () => el.classList.add("hidden"), MOTION.EXIT_MS * 0.6);
    this._ghostOut(g, { still: true, scale: kind === "badge" });
  }

  // Changes an element's content with a crossfade: the old look fades out
  // (a ghost), `mutate()` writes the new one, which comes in. `children`:
  // the new children enter one by one (tiles). Without motion: mutate only.
  _crossfade(el, mutate, opts = {}) {
    if (!el || !this._motionOn() || el.classList.contains("hidden") || !el.offsetParent) {
      mutate();
      return;
    }
    const g = this._ghost(el, opts.wrap);
    mutate();
    this._ghostOut(g, { blur: opts.blur });
    const targets = opts.children ? Array.from(el.children) : [el];
    this._enterEls(targets, { blur: opts.blur, from: opts.from, delay: MOTION.EXIT_MS * MOTION.ENTER_AFTER_EXIT });
  }

  // FLIP: `mutate()` changes the layout; each element in `els` is drawn
  // from its old place to the new one (an on-screen move).
  _flip(els, mutate, delay = 0) {
    if (!this._motionOn()) {
      mutate();
      return false;
    }
    let moved = false;
    // Additive: a move already under way (another FLIP, the expand morph)
    // goes on; this one adds the new layout's offset on top.
    const before = els.map((el) => {
      const r = el.getBoundingClientRect();
      return { el, x: r.left, y: r.top };
    });
    if (reducedMotion()) {
      // No movement: a copy fades where it was, the element fades in where it is.
      const wrapOf = (el) => (el.parentElement && el.parentElement !== this._card ? el.parentElement.className : undefined);
      // (The pieces inside go on animating: the copy only shows how they are drawn now.)
      const ghosts = els.map((el) => (el.offsetParent ? this._ghost(el, wrapOf(el), true) : null));
      mutate();
      els.forEach((el, i) => {
        const g = ghosts[i];
        if (!g) return;
        const r = el.getBoundingClientRect();
        if (Math.abs(r.left - before[i].x) < 0.5 && Math.abs(r.top - before[i].y) < 0.5) {
          g.el.remove();
          return;
        }
        moved = true;
        this._ghostOut(g, { still: true });
        animateM(el, [{ opacity: 0 }, { opacity: 1 }], { duration: MOTION.REDUCED_MS });
      });
      return moved;
    }
    mutate();
    for (const b of before) {
      const r = b.el.getBoundingClientRect();
      const dx = (b.x - r.left);
      const dy = (b.y - r.top);
      if (Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) continue;
      // The expanded chart takes the rest of the layer: its top glides and its height with it (a drawn move alone
      // would leave the height to change at once). Inside a render the render's own glide does it (_glideApply).
      if (b.el === this._chartBox && this._expanded) {
        moved = true;
        if (!this._inGlide) {
          this._fit();
          this._chartGlideStart(dy);
        }
        continue;
      }
      moved = true;
      animateM(b.el, [{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "translate(0px, 0px)" }], {
        duration: MOTION.MOVE_MS,
        delay,
        easing: MOTION.EASE_MOVE,
        composite: "add",
        fill: "backwards",
      });
    }
    return moved;
  }

  // A button enabled or disabled: its look (opacity 0.4 when disabled) changes
  // with a fade, not at once.
  _setDisabled(btn, disabled) {
    if (btn.disabled === disabled) return;
    const live = btn._mDis && btn._mDis.playState === "running";
    const seen = this._motionOn() && btn.offsetParent ? parseFloat(getComputedStyle(btn).opacity) : null;
    if (btn._mDis) btn._mDis.cancel();
    btn._mDis = null;
    btn.disabled = disabled;
    if (seen == null || !Number.isFinite(seen)) return;
    const to = parseFloat(getComputedStyle(btn).opacity);
    if (Math.abs(to - seen) < 0.05 && !live) return;
    btn._mDis = animateM(btn, [{ opacity: seen }, { opacity: to }], { duration: MOTION.ENTER_MS, easing: MOTION.EASE_ENTER });
  }

  // A text line that changes with the state (not with every number):
  // crossfade when the text is new.
  _setLine(el, text) {
    if (!el || el.textContent === text) return;
    if (!el.textContent) {
      // From nothing: it only comes in.
      el.textContent = text;
      if (this._motionOn()) this._enterEls([el], {});
      return;
    }
    this._crossfade(el, () => {
      el.textContent = text;
    });
  }

  // The detail line: its markup and whether it is shown (visibility, the
  // space stays). A change crossfades.
  _setDetail(html, title, visible) {
    const e = this._els;
    const el = e.detail;
    const write = () => {
      el.innerHTML = html;
      el._mHtml = html;
      el.title = title;
      el.classList.toggle("invisible", !visible);
    };
    if (!this._motionOn()) return write();
    const was = !el.classList.contains("invisible");
    if (el._mHtml === html && was === visible) {
      if (el.title !== title) el.title = title;
      return;
    }
    if (!was) {
      write();
      if (visible) this._enterEls([el], {});
      return;
    }
    this._crossfade(el, write, { blur: true });
  }

  // The detail line of a live brew or replay: its pump profile (the space
  // stays when there is none). Also from the frame loop: the throttle
  // record can arrive after the brew start.
  _syncLiveDetail() {
    const l = this._live;
    if (!l && !this._readyView()) return;
    const shown = l && l.replay ? (this._brews || [])[this._index] : null;
    const liveProfile = l ? this._profileHtml(shown ? shown.throttle : l.throttle) : "";
    this._setDetail(liveProfile ? `<span class="detail-lead">${liveProfile}</span>` : "", liveProfile ? this._t("pump_profile") : "", !!liveProfile);
  }

  // Writes the figure tiles. Between tile sets (stored <-> live) the old
  // tiles fade out and the new ones come in one by one, slightly blurred;
  // what lies below moves to its new place (see _swapLayout).
  _swapStats(html, live, pv = false, pour = false) {
    const el = this._els.stats;
    const p5 = !!this._pressureLayout;
    // The set of tiles: another set (stored <-> live, a pour-over view's
    // ready tiles <-> its running ones) crossfades; the same set is written in place.
    const set = pv ? `pv-${pv}` : live ? "live" : pour ? "stored-pour" : "stored";
    const write = () => {
      el.classList.toggle("live", live);
      el.classList.toggle("p5", p5);
      el.classList.toggle("pv", !!pv);
      el.innerHTML = html;
      this._statsHtml = html;
      this._statsLive = live;
      this._statsSet = set;
      this._statsP5 = p5;
    };
    // (The markup is written only when it changed: taps and focus are kept.)
    if (!this._motionOn()) {
      if (html === this._statsHtml && set === this._statsSet && p5 === this._statsP5) return;
      return write();
    }
    const wasLive = el.classList.contains("live");
    const was = this._statsSet || (el.classList.contains("pv") ? "pv-run" : wasLive ? "live" : "stored");
    if (html === this._statsHtml && was === set && el.classList.contains("p5") === p5) return;
    // Same set (another stored brew: the swipe has its own motion; a live
    // tile added or reshaped): written at once; tiles still coming in go
    // on from where they are.
    if (was === set || !el.children.length || el.classList.contains("hidden")) {
      const running = Array.from(el.children).map((k) => k.getAnimations().filter((a) => !a.animationName && a.playState === "running"));
      // A tile that becomes another (its label changes: "Target" -> "Next target") crossfades.
      const labelOf = (k) => (k.querySelector(".label") ? k.querySelector(".label").textContent : "");
      const oldLabels = Array.from(el.children).map(labelOf);
      const ghosts =
        was === set && el.offsetParent
          ? Array.from(el.children).map((k) => {
              const g = this._ghost(k, el.className);
              g.el.style.display = "block"; // (one tile: not a grid of its own)
              return g;
            })
          : [];
      write();
      const kids = Array.from(el.children);
      kids.forEach((k, i) => carryAnims(null, k, running[i] || []));
      ghosts.forEach((g, i) => {
        if (kids[i] && labelOf(kids[i]) !== oldLabels[i]) {
          this._ghostOut(g, { still: true });
          this._enterEls([kids[i]], { from: "none" });
        } else g.el.remove();
      });
      return;
    }
    this._swapLayout(() => this._crossfade(el, write, { children: true, blur: true }));
  }

  // A change of the content's height (`mutate`): legend and chart move to
  // their new place. Expanded (or fill) the chart takes the difference;
  // otherwise the card's edge follows the content: it grows behind a clip
  // that opens, or keeps its height until the content has moved up.
  _swapLayout(mutate) {
    // (Inside a render everything the layout does is glided as one, see _glideLayout.)
    if (!this._motionOn() || this._inGlide) return mutate();
    if (this._shrinkDone) this._shrinkDone();
    const card = this._card;
    const h0 = card.offsetHeight;
    this._flip([this._els.legend, this._chartBox], mutate);
    if (this._expanded || this._fills()) return;
    this._cardEdge(card.offsetHeight - h0);
  }

  // Every change of the layout's height during a render glides: what lies
  // below the change (legend, chart) is drawn from its old place to the new
  // one, the card's edge follows, and an expanded chart (which takes the rest
  // of the layer) changes its height with the same curve, so no label jumps.
  // `fn` renders; places are compared by what is drawn (running moves count).
  _glideLayout(fn) {
    if (reducedMotion() && !this._inGlide && this._motionOn() && (this._xPhase === "idle" || this._xPhase === "expanded") && !this._morphing) return this._fadeLayout(fn);
    const steady =
      !this._inGlide && this._motionOn() && !reducedMotion() && ((this._xPhase === "idle" || this._xPhase === "expanded") && !this._morphing || ((this._xPhase === "expanding" || this._xPhase === "collapsing") && this._morphing));
    if (!steady) return fn();
    if (this._shrinkDone) this._shrinkDone();
    const card = this._card;
    const blocks = [this._els.legend, this._chartBox];
    const vis0 = new Map(blocks.map((el) => [el, el.offsetParent ? el.getBoundingClientRect().top : null]));
    const h0 = card.offsetHeight;
    this._glide = { vis0, blocks };
    this._inGlide = true;
    try {
      fn();
    } finally {
      this._inGlide = false;
    }
    // (The expanded chart takes what the layout leaves it: the height before the glide.)
    if (this._expanded) this._fit();
    this._glideApply(true);
    this._glide = null;
    if (!this._fills()) this._cardEdge(card.offsetHeight - h0);
  }

  // Reduced motion: nothing moves; what the layout puts elsewhere (legend, chart) is shown at its
  // new place under a crossfade: a copy fades out where it was, the block fades in where it is.
  _fadeLayout(fn) {
    const blocks = [this._els.legend, this._chartBox];
    const top0 = blocks.map((el) => (el.offsetParent ? el.getBoundingClientRect().top : null));
    const ghosts = blocks.map((el, i) => (top0[i] == null ? null : this._ghost(el, undefined, true)));
    this._inGlide = true;
    try {
      fn();
    } finally {
      this._inGlide = false;
    }
    if (this._expanded) this._fit();
    blocks.forEach((el, i) => {
      const g = ghosts[i];
      if (!g) return;
      if (!el.offsetParent || Math.abs(el.getBoundingClientRect().top - top0[i]) < 0.5) {
        g.el.remove();
        return;
      }
      this._ghostOut(g, { still: true, duration: MOTION.REDUCED_MS });
      animateM(el, [{ opacity: 0 }, { opacity: 1 }], { duration: MOTION.REDUCED_MS });
    });
  }

  // Draws legend and chart from where they were to where the layout has
  // them now (additive: moves already under way go on). `last`: the render
  // is done, an expanded chart takes the difference as height.
  _glideApply(last) {
    const gl = this._glide;
    if (!gl) return;
    for (const el of gl.blocks) {
      const t0 = gl.vis0.get(el);
      if (t0 == null || !el.offsetParent) continue;
      const dy = t0 - el.getBoundingClientRect().top;
      if (Math.abs(dy) < 0.5) continue;
      if (el === this._chartBox && this._expanded) {
        if (last) this._chartGlideStart(dy);
        continue;
      }
      animateM(el, [{ transform: `translateY(${dy}px)` }, { transform: "translateY(0px)" }], {
        duration: MOTION.MOVE_MS,
        easing: MOTION.EASE_MOVE,
        composite: "add",
        fill: "backwards",
      });
    }
  }

  // The expanded chart's top moved by `o0` (px, drawn minus laid out) while
  // its bottom stays: the box is drawn from the old top and its height grows
  // (or shrinks) by the same share, frame by frame on the move curve.
  _chartGlideStart(o0) {
    const prev = this._cg;
    const now = performance.now();
    // (A glide under way goes on: its remaining offset is part of the start.)
    const rest = prev ? prev.o0 * (1 - EASE_MOVE_FN(Math.min(1, (now - prev.t0) / Math.max(1, mt(MOTION.MOVE_MS))))) : 0;
    this._cg = { o0: o0 + rest, t0: now, H1: prev ? prev.H1 : this._chartH };
    // (Drawn from the old place in this very frame, not from the next one: the chart too - a fit just before drew it on
    // the new height, which the box no longer has.)
    this._renderChart();
  }

  // One step of that glide (from _renderChart); true while it goes on.
  _chartGlideTick() {
    const g = this._cg;
    if (!g) return false;
    const p = Math.min(1, (performance.now() - g.t0) / Math.max(1, mt(MOTION.MOVE_MS)));
    const o = p >= 1 ? 0 : g.o0 * (1 - EASE_MOVE_FN(p));
    this._chartBox.style.transform = o ? `translateY(${o}px)` : "";
    this._applyChartHeight(g.H1 - o);
    if (p >= 1) this._cg = null;
    return p < 1;
  }

  // The card's edge after the content's height changed by `d` (not
  // expanded): it grows behind a clip that opens, or keeps its height until
  // the content has moved up.
  _cardEdge(d) {
    const card = this._card;
    if (Math.abs(d) < 0.5) return;
    const r = this._cardRadius();
    const clip = (b) => `inset(0px 0px ${b}px 0px round ${r}px)`;
    if (d > 0) {
      animateM(card, [{ clipPath: clip(d) }, { clipPath: clip(0) }], { duration: MOTION.MOVE_MS, easing: MOTION.EASE_MOVE });
      return;
    }
    // Shrinks: extra padding keeps the old height; the clip's bottom moves up
    // with the content, then both go at once (the same picture).
    const pad0 = card.style.paddingBottom;
    const base = parseFloat(getComputedStyle(card).paddingBottom) || 0;
    card.style.paddingBottom = `${base - d}px`;
    const a = animateM(card, [{ clipPath: clip(0) }, { clipPath: clip(-d) }], { duration: MOTION.MOVE_MS, easing: MOTION.EASE_MOVE, fill: "forwards" });
    const done = () => {
      if (this._shrinkDone !== done) return;
      this._shrinkDone = null;
      card.style.paddingBottom = pad0;
      if (a) a.cancel();
    };
    this._shrinkDone = done;
    if (a) a.onfinish = done;
    else done();
  }

  // The navigation of a stored brew shrinks to the replay's stop button
  // (the others fade where they are, the button moves to its place) and
  // grows back when the replay ends.
  _navMorph(replaying) {
    const e = this._els;
    const nav = e.nav;
    if (!this._motionOn()) {
      nav.classList.toggle("replaying", replaying);
      return;
    }
    if (nav.classList.contains("replaying") === replaying) return;
    if (nav.classList.contains("hidden")) {
      nav.classList.toggle("replaying", replaying);
      return;
    }
    const others = [e.del, e.prev, e.pos, e.next];
    if (replaying) {
      const ghosts = others.map((el) => this._ghost(el, "nav"));
      this._flip([e.replay, e.brewSwitch, e.pourFinish].filter(Boolean), () => nav.classList.add("replaying"));
      ghosts.forEach((g, i) => this._ghostOut(g, { still: true, delay: i * 20 }));
    } else {
      this._flip([e.replay, e.brewSwitch, e.pourFinish].filter(Boolean), () => nav.classList.remove("replaying"));
      // (Once the switch has moved out of their way.)
      this._enterEls(others, { from: `translateX(${MOTION.LIFT_PX}px)`, delay: MOTION.MOVE_MS * 0.65, stagger: 30 });
    }
  }

  // ---------------------------------------------------------------- render

  _build() {
    if (this._built) return;
    this._built = true;
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; }
        ha-card { container-type: inline-size; height: 100%; box-sizing: border-box; padding: 16px; display: flex; flex-direction: column; gap: 12px; touch-action: pan-y pinch-zoom; }
        .head { display: flex; flex-direction: column; min-width: 0; }
        /* First row: title (cuts itself) | switch | navigation; the buttons never move. */
        .head-row { display: flex; align-items: center; gap: 8px; min-width: 0; min-height: 36px; }
        .head-row .title { flex: 1; min-width: 0; overflow: hidden; }
        .head-row .brew-switch, .head-row .nav { flex: none; }
        .title { font-size: 1.1rem; font-weight: 500; color: var(--primary-text-color); line-height: 1.3; }
        .title-text { flex: 0 1 auto; min-width: 6ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .title .badge { flex: none; }
        .when { font-size: 0.85rem; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .detail { display: flex; font-size: 0.75rem; line-height: 1.3; min-height: 1.3em; height: 1.3em; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; font-variant-numeric: tabular-nums; }
        /* Bean and profile name give way (ellipsis); grind and the shot metrics keep their width. */
        .detail-lead { display: flex; flex: 0 1 auto; min-width: 0; max-width: 100%; overflow: hidden; }
        .detail-lead .brew-bean, .detail .brew-profile { flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        /* Floor against a cut to a few pixels: 6ch, or the name's own length (inline style) when it is shorter, so "Turbo" keeps no gap (a short name: flex-shrink 0, inline). */
        .detail-lead .brew-bean { min-width: 6ch; }
        .detail-lead .brew-profile { min-width: 6ch; }
        .detail .brew-grind, .detail .sep { flex: none; white-space: pre; }
        .detail-metrics { display: flex; flex: none; white-space: pre; }
        .invisible { visibility: hidden; }
        .brew-switch .brew-switch-short, .brew-switch .brew-switch-icon { display: none; }
        /* Narrow card (width of the card, not of the screen): the detail line
           takes two rows (bean, grind, profile / measurements) and the buttons
           move to their own row below the title. The heights are fixed so
           the header does not jump between live, stored and replay. */
        @container (max-width: 528px) {
          .detail { flex-direction: column; height: 2.6em; min-height: 2.6em; }
          .detail-metrics > .sep:first-child { display: none; }
          .detail.p3 { height: 3.9em; min-height: 3.9em; }
          /* Three tiers: the title with the recipe chip on a row of its own,
             the buttons (brew switch left, delete / replay / browse right) on
             the row below, then the rest of the header. */
          .head-row { flex-wrap: wrap; row-gap: 4px; min-height: 0; }
          .head-row .title { flex: 1 1 100%; }
          .head-row .nav { margin-left: auto; }
        }
        @container (max-width: 340px) {
          /* Four columns share little width: smaller column heads, no tracking, sized by content (not equal quarters), so "VERHÄLTNIS" and "ZEIT" never touch. */
          ha-card .stats { grid-template-columns: repeat(4, auto); justify-content: space-between; gap: 4px; }
          ha-card .stats.p5 { grid-template-columns: repeat(5, auto); }
          ha-card .stat .label { font-size: 0.62rem; letter-spacing: 0; }
          /* The values give way too (stored 280 px: they overran the content edge by a few px). */
          ha-card .stat .value { font-size: 1.35rem; font-size: clamp(1.05rem, 7.5cqw, 1.35rem); }
        }
        /* Narrower still: the switch shortens to a dot and a short word ... */
        @container (max-width: 340px) { .detail .dose-src { display: none; } }
        @container (max-width: 320px) {
          .detail { font-size: 0.68rem; }
          .head-row .brew-switch { padding: 0 8px; gap: 5px; }
          .brew-switch .brew-switch-text { display: none; }
          .brew-switch .brew-switch-short { display: inline; }
        }
        /* ... and when even that does not fit its row, to a round play / stop button. */
        @container (max-width: 260px) {
          .brew-switch .brew-switch-short, .brew-switch .brew-switch-dot { display: none; }
          .brew-switch .brew-switch-icon { display: block; width: 20px; height: 20px; fill: currentColor; }
          .brew-switch.on .brew-switch-icon { color: var(--primary-color); }
          .head-row .brew-switch { width: 32px; padding: 0; gap: 0; }
        }
        .nav { display: flex; align-items: center; gap: 2px; color: var(--secondary-text-color); font-size: 0.8rem; font-variant-numeric: tabular-nums; }
        ${BUTTON_CSS}
        button svg { width: 22px; height: 22px; fill: currentColor; }
        .stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }
        .stat { min-width: 0; }
        .stat .label { font-size: 0.75rem; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: 0.04em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .stat .value { font-size: 1.35rem; color: var(--primary-text-color); font-variant-numeric: tabular-nums; white-space: nowrap; }
        .stat .unit { font-size: 0.85rem; color: var(--secondary-text-color); margin-left: 2px; }
        .stat-note { font-size: 0.7rem; line-height: 1.3; min-height: 1.3em; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        /* One row that never wraps (the chart height counts it): on a narrow
           card long keys shrink with an ellipsis instead of
           overflowing the card. */
        .legend { display: flex; gap: 16px; font-size: 0.8rem; color: var(--secondary-text-color); align-items: center; min-height: 1.2em; min-width: 0; overflow: hidden; white-space: nowrap; }
        .legend .key { display: inline-flex; align-items: center; gap: 6px; flex: 0 1 auto; min-width: 0; }
        .legend .key-text { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .legend .swatch { width: 14px; height: 0; border-top: 2px solid; flex: none; }
        .legend .flow .swatch { border-color: var(--primary-color); }
        .legend .trend .swatch { border-color: var(--primary-color); border-top-style: dotted; }
        .legend .weight .swatch { border-color: var(--secondary-text-color); border-top-style: dashed; }
        .legend .pump .swatch { border-color: ${PUMP_COLOR}; }
        .legend .pump .swatch { height: 6px; background: ${PUMP_AREA}; }
        .legend .pressure .swatch { border-color: ${PRESSURE_COLOR}; }
        .stats.p5 { grid-template-columns: repeat(5, minmax(0, 1fr)); }
        .stat.pressure .value { color: ${PRESSURE_TEXT_COLOR}; }
        /* Narrow card: five tiles do not fit in one row ("PRESSURE" and the sub-lines were cut); they wrap in three columns, as in the mockup. */
        @container (max-width: 440px) {
          ha-card .stats.p5 { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; justify-content: stretch; }
          ha-card .stats.p5 .stat-note { white-space: normal; overflow: visible; text-overflow: clip; min-height: 0; }
        }
        .stat-note .lost { display: inline-block; white-space: normal; vertical-align: top; }
        .legend.wrap { flex-wrap: wrap; gap: 2px 14px; white-space: normal; }
        .legend.wrap .key { flex: none; }
        .legend .pump.observe .swatch { border-top-style: dashed; }
        .legend .readout { margin-left: auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-variant-numeric: tabular-nums; color: var(--primary-text-color); }
        .chart { position: relative; height: ${CHART_HEIGHT}px; touch-action: pan-y; }
        .chart svg { display: block; overflow: visible; pointer-events: none; }
        .message { color: var(--secondary-text-color); padding: 24px 0; text-align: center; }
        .title { display: flex; align-items: center; gap: 8px; }
        /* 0.9.0: the recipe chosen at a stored brew's start, next to the title. */
        .recipe-chip { display: inline-flex; align-items: center; gap: 4px; min-width: 0; max-width: 60%; padding: 2px 8px; border-radius: 10px; font-size: 0.72rem; line-height: 1.4; color: var(--primary-text-color); background: color-mix(in srgb, var(--primary-color) 18%, transparent); }
        .recipe-chip svg { width: 12px; height: 12px; fill: currentColor; flex: none; }
        .recipe-chip-text { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .nav.replaying .prev, .nav.replaying .next, .nav.replaying .pos { display: none; }
        .nav .replay svg { width: 20px; height: 20px; }
        .nav .delete svg { width: 20px; height: 20px; }
        .nav.replaying .delete { display: none; }
        ha-card { position: relative; }
        ${CONFIRM_CSS}
        .badge { display: inline-flex; align-items: center; gap: 6px; font-size: 0.72rem; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; color: var(--primary-color); padding: 1px 8px 1px 6px; border-radius: 999px; border: 1px solid currentColor; line-height: 1.4; }
        .badge .dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; animation: pulse 1.6s ease-in-out infinite; }
        .badge.parked { color: ${WARN_COLOR}; }
        .badge.parked .dot, .badge.tail .dot { animation: none; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.25; } }
        @media (prefers-reduced-motion: reduce) { .badge .dot { animation: none; } }
        .brew-switch { width: auto; height: 32px; padding: 0 12px; gap: 6px; grid-auto-flow: column; border-radius: 16px; font-size: 0.85rem; font-weight: 500; white-space: nowrap; border: 1px solid var(--divider-color); color: var(--primary-text-color); }
        .brew-switch .brew-switch-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--secondary-text-color); }
        .brew-switch.on { border-color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 18%, transparent); }
        .brew-switch.on .brew-switch-dot { background: var(--primary-color); }
        .basic-hint { font-size: 0.8rem; line-height: 1.35; color: var(--secondary-text-color); }
        .note { font-size: 0.85rem; color: var(--secondary-text-color); background: var(--secondary-background-color); border-radius: 8px; padding: 6px 10px; }
        /* The big live values follow the card's width (cqw: the container, i.e. the content box): 2rem from 427 px on, smaller below, so "123,4 g" and "12,3 g/s" never run into the next column. */
        .stats.live .stat.big .value { font-size: 2rem; font-size: clamp(1.1rem, 7.5cqw, 2rem); font-weight: 500; line-height: 1.15; }
        .stats.live .stat.big .unit { font-size: 0.95rem; font-size: clamp(0.7rem, 3cqw, 0.95rem); }
        .stats.live .stat.flow .value { color: var(--primary-color); }
        ha-card.fill .stats.live .stat.big .value { font-size: 2.75rem; font-size: clamp(1.1rem, 8.3cqw, 2.75rem); }
        ha-card.fill .stats.live .stat.big .unit { font-size: 1.1rem; font-size: clamp(0.7rem, 3cqw, 1.1rem); }
        ha-card.fill .stats.live .stat.big .label { font-size: 0.85rem; }
        /* Pour-over guidance (1.1.0): the espresso live frame (head, big figures, legend, chart); 1.1.0b3: no pace and action panels. Theme tokens only: surfaces by color-mix, status = token + symbol + words. Sizes follow the card width (cqw). */
        .stats.pv { align-items: start; }
        .pv-note1 { font-size: 0.8rem; line-height: 1.3; min-height: 1.3em; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .pv-bar { height: 6px; border-radius: 3px; background: var(--divider-color); margin: 4px 0 6px; overflow: hidden; max-width: 220px; }
        .pv-bar i { display: block; height: 100%; border-radius: 3px; background: var(--primary-color); }
        .pv-plan { font-size: 1.2rem; font-size: clamp(0.8rem, 3.2cqw, 1.2rem); line-height: 1.5; min-height: 1.5em; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .pv-plan.warn { color: ${WARN_COLOR}; font-weight: 600; }
        .stats.live .stat.big .value.txt { font-size: 1.4rem; font-size: clamp(0.95rem, 5cqw, 2rem); line-height: 1.3; }
        .stats.live .stat.big .value.pv-hot { color: var(--primary-text-color); background: color-mix(in srgb, var(--primary-color) 24%, transparent); border-radius: 10px; padding: 0 10px; margin-left: -10px; display: inline-block; font-weight: 700; }
        .legend.pv { flex-wrap: wrap; gap: 2px 14px; white-space: normal; overflow: visible; }
        .legend.pv .key { flex: none; }
        .legend.pv .weight .swatch { border-color: var(--primary-text-color); border-top-style: solid; border-top-width: 3px; }
        .legend.pv .target .swatch { border-color: var(--primary-text-color); border-top-style: dashed; }
        .legend.pv .band .box { width: 14px; height: 9px; flex: none; border: 1px dashed var(--primary-color); background: color-mix(in srgb, var(--primary-color) 14%, transparent); }
        .pv-no { display: flex; align-items: center; gap: 6px; flex: none; font-size: 0.95rem; font-weight: 500; color: var(--primary-text-color); font-variant-numeric: tabular-nums; }
        .pv-cap { font-size: 0.75rem; font-weight: 400; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: 0.04em; }
        .pv-segs { display: inline-flex; gap: 4px; align-items: center; }
        .pv-segs i { display: block; width: 22px; height: 8px; border-radius: 4px; background: var(--divider-color); }
        .pv-segs i.done { background: color-mix(in srgb, var(--primary-color) 55%, transparent); }
        .pv-segs i.cur { background: var(--primary-color); }
        .head-row .pour-finish { width: auto; padding: 0 12px; gap: 6px; }
        .pv-steps { width: 100%; border-collapse: collapse; font-size: 0.9rem; color: var(--primary-text-color); font-variant-numeric: tabular-nums; }
        ha-card.fill .pv-steps { font-size: 1rem; }
        .pv-steps th { text-align: left; font-size: 0.7rem; font-weight: 500; text-transform: uppercase; letter-spacing: 0.04em; color: var(--secondary-text-color); padding: 2px 6px 4px 0; }
        .pv-steps td { padding: 4px 6px 4px 0; border-top: 1px solid color-mix(in srgb, var(--primary-text-color) 12%, transparent); white-space: nowrap; }
        .pour-hist { display: flex; flex-direction: column; gap: 10px; min-width: 0; margin: 8px 0 4px; }
        /* Narrow card: the figures in two columns, wrapping. */
        @container (max-width: 528px) {
          .stats.pv { grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 8px; }
          .pv-note1, .pv-plan { white-space: normal; }
          .pv-plan { font-size: 0.95rem; line-height: 1.3; min-height: 2.6em; }
          .head-row .pv-no { margin-left: auto; }
        }
        ${RATE_CSS}
        .hidden { display: none !important; }
        .backdrop { display: none; position: fixed; z-index: ${EXPAND_Z}; background: var(--lovelace-background, var(--primary-background-color)); background-attachment: fixed; }
        .backdrop.on { display: block; }
        ha-card.expanded { position: fixed; z-index: ${EXPAND_Z}; margin: 0; overflow: hidden; transition: none; overscroll-behavior: contain; }
        .backdrop.on { overscroll-behavior: contain; }
        ha-card.expanded .chart { touch-action: none; }
        /* Motion: copies of a leaving state fade out here, above the content. */
        .m-layer { position: absolute; inset: 0; pointer-events: none; z-index: 2; }
        .m-ghost { position: absolute; margin: 0; box-sizing: border-box; pointer-events: none; max-width: none; }
      </style>
      <div class="backdrop" aria-hidden="true"></div>
      <ha-card>
        <div class="head">
          <div class="head-row">
            <div class="title"><span class="title-text"></span><span class="recipe-chip hidden"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON_RECIPE}"></path></svg><span class="recipe-chip-text"></span></span><span class="badge hidden"><span class="dot"></span><span class="badge-text"></span></span></div>
            <button class="brew-switch hidden" aria-pressed="false"><span class="brew-switch-dot"></span><svg class="brew-switch-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON_PLAY}"></path></svg><span class="brew-switch-text"></span><span class="brew-switch-short"></span></button>
            <button class="brew-switch on pour-finish hidden" type="button"><span class="brew-switch-dot"></span><span class="pour-finish-text"></span></button>
            <div class="nav">
              <button class="delete"><svg viewBox="0 0 24 24"><path d="${ICON_DELETE}"></path></svg></button>
              <button class="replay"><svg viewBox="0 0 24 24"><path d="${ICON_PLAY}"></path></svg></button>
              <button class="prev"><svg viewBox="0 0 24 24"><path d="${ICON_LEFT}"></path></svg></button>
              <span class="pos"></span>
              <button class="next"><svg viewBox="0 0 24 24"><path d="${ICON_RIGHT}"></path></svg></button>
            </div>
            <div class="pv-no hidden"></div>
          </div>
          <div class="whenl"><div class="when"></div><button class="rate hidden" type="button" aria-haspopup="dialog" aria-expanded="false"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON_STAR}"></path></svg><span class="rate-text"></span></button></div>
          <div class="detail invisible"></div>
        </div>
        <div class="message hidden"></div>
        <div class="note hidden" role="status"></div>
        <div class="basic-hint hidden" role="note"></div>
        <div class="stats"></div>
        <div class="pour-hist hidden"></div>
        <div class="legend"></div>
        <div class="chart"></div>
        ${CONFIRM_HTML}
        <div class="m-layer" aria-hidden="true"></div>
      </ha-card>
      <div class="ratepop" popover="manual"><div class="ratepop-box" role="dialog" aria-modal="true" tabindex="-1"></div></div>`;
    const $ = (s) => this.shadowRoot.querySelector(s);
    this._pressureLayout = false; // the classes of the new elements start off
    this._els = {
      title: $(".title-text"),
      recipeChip: $(".recipe-chip"),
      recipeChipText: $(".recipe-chip-text"),
      recipeChipPath: $(".recipe-chip path"),
      badge: $(".badge"),
      badgeText: $(".badge-text"),
      note: $(".note"),
      basicHint: $(".basic-hint"),
      brewSwitch: $(".brew-switch"),
      brewSwitchText: $(".brew-switch-text"),
      brewSwitchShort: $(".brew-switch-short"),
      brewSwitchIcon: $(".brew-switch-icon path"),
      when: $(".when"),
      rate: $(".rate"),
      rateText: $(".rate-text"),
      ratePop: $(".ratepop"),
      rateBox: $(".ratepop-box"),
      detail: $(".detail"),
      nav: $(".nav"),
      prev: $(".prev"),
      replay: $(".replay"),
      replayIcon: $(".replay path"),
      del: $(".delete"),
      confirm: $(".confirm"),
      confirmText: $(".confirm-text"),
      confirmError: $(".confirm-error"),
      confirmCancel: $(".confirm-cancel"),
      confirmOk: $(".confirm-ok"),
      next: $(".next"),
      pos: $(".pos"),
      message: $(".message"),
      stats: $(".stats"),
      pourHist: $(".pour-hist"),
      legend: $(".legend"),
      pourNo: $(".pv-no"),
      pourFinish: $(".pour-finish"),
      pourFinishText: $(".pour-finish-text"),
    };
    this._chartBox = $(".chart");
    this._card = $("ha-card");
    this._backdrop = $(".backdrop");
    this._head = $(".head");
    this._mLayer = $(".m-layer");
    this._applyChartHeight(this._chartH);
    // Brews are newest first: "older" moves up the list.
    this._els.prev.addEventListener("click", () => this._navStep(1));
    this._els.next.addEventListener("click", () => this._navStep(-1));
    this._wireSwipe(this._card);
    this._els.replay.addEventListener("click", () => this._toggleReplay());
    if (this._els.pourFinish) this._els.pourFinish.addEventListener("click", () => this._finishPour());
    if (this._els.brewSwitch) this._els.brewSwitch.addEventListener("click", () => this._toggleBrewSwitch());
    this._els.del.addEventListener("click", () => this._askDelete());
    this._els.rate?.addEventListener("click", () => this._openRate());
    this._els.ratePop?.addEventListener("click", (ev) => {
      if (ev.target === this._els.ratePop) this._closeRate(true);
    });
    this._els.confirmCancel.addEventListener("click", () => this._cancelDelete());
    this._els.confirmOk.addEventListener("click", () => this._confirmDelete());
    this._chartBox.addEventListener("pointermove", (ev) => this._onPointer(ev));
    this._chartBox.addEventListener("pointerleave", () => {
      this._hover = null;
      this._renderChart();
      this._renderLegend();
    });
  }

  _fmt(value, digits) {
    if (value === null || value === undefined) return "–";
    return Number(value).toLocaleString(lang(this._hass), {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
  }

  _render() {
    if (!this._built) this._build();
    this._syncRate();
    this._syncExpansion();
    if (this._renderHeld) {
      // Collapsing: the live view stays until the card is back in its slot.
      this._renderDeferred = true;
      this._plainRender = false;
      return;
    }
    this._glideLayout(() => {
      this._renderContent();
      this._afterRender();
    });
    this._plainRender = false;
  }

  _renderContent() {
    const e = this._els;
    this._drawn = this._shownParts();
    this._setLine(e.title, this._config.title || this._titleText());
    e.prev.title = this._t("older");
    e.prev.setAttribute("aria-label", this._t("older"));
    e.next.title = this._t("newer");
    e.next.setAttribute("aria-label", this._t("newer"));
    // (The note keeps its text while it fades out.)
    if (this._note) e.note.textContent = this._note;
    const readyView = this._readyView();
    // Basic mode (the scale comes from entities): the auto-stop is less
    // precise. Shown where a brew is about to run or runs.
    this._syncBasicHint();
    this._syncBrewSwitch();
    // Pour-over guidance (live_pour) takes the card's body in the espresso
    // live frame, with the same motion components (_renderPourView).
    const pourView = this._pourView();
    // (The pour-over view's own pieces - note, badge, chip - are set there.)
    if (!pourView) this._presence(e.note, !!this._note && !this._live && !readyView);
    // (What goes, before what comes: the chip and the badge share a row.)
    if (e.recipeChip && (this._live || readyView)) this._presence(e.recipeChip, false);
    if (!pourView) this._presence(e.badge, !!this._live, "badge");
    this._syncPressureLayout(false);
    if (!pourView) {
      this._presence(e.pourNo, false);
      this._presence(e.pourFinish, false);
      this._pvLegend = this._pvTable = this._pvNo = this._pvDetail = null;
    }
    this._pourViewShown = pourView;
    if (pourView) {
      this._lastStatsHtml = null;
      this._tileEls = null;
      this._renderPourView();
      return;
    }
    const replaying = !!(this._live && this._live.replay);
    this._syncReplayButton();
    if (this._live || readyView) {
      // Deleting is for stored brews only: a brew (or replay) taking over
      // the card drops an open confirmation.
      if (this._confirm && !this._confirm.busy) this._confirm = null;
      e.confirm.classList.add("hidden");
      // Space kept (not hidden): the header does not jump at the brew end.
      // A running brew shows its pump profile there (0.7.0b6).
      const l = this._live;
      const shown = l && l.replay ? (this._brews || [])[this._index] : null;
      this._syncLiveDetail();
      if (e.recipeChip) this._presence(e.recipeChip, false);
      e.message.classList.add("hidden");
      this._presence(e.pourHist, false);
      // A real live brew has no navigation; a replay keeps its stop button.
      this._presence(e.nav, replaying);
      for (const el of [e.stats, e.legend, this._chartBox]) el.classList.remove("hidden");
      this._hover = null;
      this._renderLegend();
      this._renderLiveStats();
      this._renderChart();
      return;
    }
    this._lastStatsHtml = null;
    this._tileEls = null;

    let message = null;
    if (this._error) message = this._error;
    else if (this._brews === null) message = this._t("loading");
    else if (this._brews.length === 0) message = this._t("empty");

    const showData = message === null;
    e.message.textContent = message || "";
    e.message.classList.toggle("hidden", showData);
    for (const el of [e.stats, e.legend, this._chartBox]) {
      el.classList.toggle("hidden", !showData);
    }
    this._presence(e.nav, showData);
    if (!showData && this._confirm && !this._confirm.busy) this._confirm = null;
    this._renderConfirm();
    this._presence(e.pourHist, false);
    if (!showData) {
      e.when.textContent = "";
      e.detail.classList.add("invisible");
      if (e.recipeChip) e.recipeChip.classList.add("hidden");
      return;
    }

    const summary = this._brews[this._index];
    const total = Math.max(this._total || 0, this._brews.length);
    e.pos.textContent = `${total - this._index} / ${total}`;
    if (total > this._brews.length && this._index >= this._brews.length - 5) this._loadMore();
    this._setDisabled(e.prev, this._index >= total - 1);
    this._setDisabled(e.replay, !((this._currentBrew() || {}).profile || []).length);
    this._setDisabled(e.next, this._index <= 0);
    this._setDisabled(e.del, !!this._confirm);
    this._setLine(e.when, fmtWhen(this._hass, summary.start));

    this._renderRecipeChip(summary);
    const detail = this._isPourBrew(summary)
      ? this._pourDetailHtml(summary.bean, this._grindText(summary), [
          summary.temperature != null ? `${this._fmt(summary.temperature, summary.temperature % 1 ? 1 : 0)} °C` : "",
        ])
      : this._detailHtml(summary);
    this._setDetail(detail, this._t("detail_hint"), !!detail);

    const stat = (label, value, unit, note) => `
      <div class="stat">
        <div class="label">${label}</div>
        <div class="value">${value}${unit ? `<span class="unit">${unit}</span>` : ""}</div>
        <div class="stat-note">${note || ""}</div>
      </div>`;
    // Stored brews: two decimals (1:2.43), as stored.
    const pourBrew = this._isPourBrew(summary);
    const ratio = summary.ratio == null ? "–" : `1:${this._fmt(summary.ratio, pourBrew ? 1 : 2)}`;
    // Pour-over brew: the total time as m:ss; water against its final target.
    const timeStat = pourBrew
      ? stat(this._t("time"), summary.duration == null ? "–" : this._mmss(summary.duration), "", "")
      : stat(
          this._t("time"),
          this._fmt(summary.shot_time != null ? summary.shot_time : summary.duration, 1),
          "s",
          this._lostNote(this._timeNote(summary.throttle), summary.pressure_lost != null ? Number(summary.pressure_lost) + this._clockOff() : null)
        );
    // 1.2.0a1: the pressure tile only for a brew with pressure data (else the 1.1.3 tiles).
    const pressureStat = !pourBrew && this._pressureStored(summary) ? this._pressureStat(summary) : "";
    this._syncPressureLayout(!!pressureStat);
    this._tileEls = null;
    this._tileShape = null;
    this._swapStats(
      stat(
        this._t("dose"),
        this._fmt(summary.dose, 1),
        summary.dose == null ? "" : "g",
        summary.dose_source === "manual" ? this._t("corrected") : ""
      ) +
      (pourBrew
        ? stat(this._t("pv_water"), this._fmt(summary.yield, 1), summary.yield == null ? "" : "g", this._pourWaterNote(summary))
        : stat(this._t("yield"), this._fmt(summary.yield, 1), "g", this._targetText(summary.target, this._endedByProfile(summary) ? "profile_end" : summary.target_source))) +
      stat(this._t(pourBrew ? "pv_ratio" : "ratio"), ratio, "") +
      timeStat +
      pressureStat,
      false,
      false,
      pourBrew
    );
    // (1.1.0b3, decision 0063: no target-time chip under a stored pour-over brew; the chart carries it.)
    // (The table's content stays while it fades out; _renderPourView rewrites it.)
    this._presence(e.pourHist, false);

    this._renderLegend();
    this._renderChart();
  }

  // Under the water of a pour-over brew: the final target and how far the
  // brew ended from it ("target 225 g · +6 g"); "" without pours.
  _pourWaterNote(summary) {
    const pours = Array.isArray(summary.pours) ? summary.pours : [];
    const final = pours.length ? Number(pours[pours.length - 1].target) : NaN;
    if (!Number.isFinite(final) || summary.yield == null) return "";
    const d = Math.round(summary.yield) - Math.round(final);
    const sign = d > 0 ? "+" : d < 0 ? "−" : "±";
    return this._t("pv_water_note").replace("{t}", this._g(final)).replace("{d}", `${sign}${Math.abs(d)}`);
  }

  // The recipe chosen at the brew's start (0.9.0, ``recipe``), as a chip
  // next to the title; none for brews without one (or stored before).
  _renderRecipeChip(summary) {
    const e = this._els;
    if (!e.recipeChip) return; // test doubles without it
    let name = summary && summary.recipe != null ? String(summary.recipe).trim() : "";
    // 1.1.0b2: a pour-over brew may have no recipe (a profile alone): the
    // profile's name then, with the profile symbol and its own tooltip
    // (F1-11); a string ``profile`` is a name (the espresso ``profile`` of a
    // stored brew is its curve).
    let profileOnly = false;
    if (!name && summary && summary.method === "pourover") {
      for (const k of ["profile_name", "profile"]) {
        if (typeof summary[k] === "string" && summary[k].trim()) {
          name = summary[k].trim();
          profileOnly = true;
          break;
        }
      }
    }
    const writeChip = () => {
      if (name) setText(e.recipeChipText, name);
      if (e.recipeChipPath && e.recipeChipPath.setAttribute) setAttr(e.recipeChipPath, "d", profileOnly ? ICON_PROFILE : ICON_RECIPE);
    };
    // A shown chip that gets another name (another brew, the other method) crossfades.
    if (name && e.recipeChipText.textContent !== name && !e.recipeChip.classList.contains("hidden") && e.recipeChipText.textContent) this._crossfade(e.recipeChip, writeChip);
    else writeChip();
    this._presence(e.recipeChip, !!name);
    const base = this._t(profileOnly ? "profile_chip_hint" : "recipe_chip_hint");
    const hint = summary && summary.recipe_modified && !profileOnly
      ? `${base}: ${name} (${this._t("recipe_chip_modified")})`
      : `${base}: ${name}`;
    const title = name ? hint : "";
    if (e.recipeChip.title !== title) e.recipeChip.title = title;
  }

  // Under the time: "grind finer" for a shot the throttle found too fast.
  // With the reason when the target time was not reached.
  _timeNote(throttle) {
    // A pump profile that did not run: "Prepare brew" was off at the relay
    // start. Brews stored before 0.7.0b2 carry the old gate "no_tare"; they
    // keep their own text, which is what really happened to them.
    const reason = throttle && throttle.profile ? throttle.profile_reason : null;
    const skipped = reason === "not_prepared"
      ? "profile_skipped"
      : reason === "no_tare" ? "profile_skipped_no_tare" : null;
    if (skipped) return `${escapeHtml(profileName(throttle.profile, lang(this._hass)))} ${this._t(skipped)}`;
    if (!throttle || !throttle.grind_finer) return "";
    const why = throttle.unreachable && throttle.unreachable_reason
      ? this._t(`unreachable_${throttle.unreachable_reason}`)
      : "";
    return why ? `${this._t("grind_finer")} · ${why}` : this._t("grind_finer");
  }

  // Throttle view of what the chart shows (live or stored), or null. Kept
  // while its source (and the live power list) is the same.
  _chartThrottle() {
    if (this._readyView()) return null;
    let src = null;
    let offset = null;
    let rev = 0;
    if (this._live) {
      src = this._live.throttle;
      offset = src ? src.relay_offset : null;
      rev = this._live.powerRev;
    } else {
      const summary = this._brews && this._brews[this._index];
      if (!summary) return null;
      src = summary.throttle;
      offset = summary.relay_offset;
    }
    if (!src) return this._live ? null : throttleView(src, offset);
    // The list carries no measured trace (like pressure, it comes with the
    // brew detail, 1.3.1): a stored brew takes it from the detail cache.
    let measured = src.power_measured;
    if (!this._live && !Array.isArray(measured)) {
      const detail = this._cache.get(this._brews[this._index].id);
      measured = detail && detail.throttle ? detail.throttle.power_measured : undefined;
    }
    const c = this._thView;
    if (c && c.src === src && c.offset === offset && c.rev === rev && c.power === src.power && c.measured === measured) return c.view;
    const view = throttleView(measured && measured !== src.power_measured ? { ...src, power_measured: measured } : src, offset);
    this._thView = { src, offset, rev, power: src.power, measured, view };
    return view;
  }

  // A stored brew that the pump profile ended (its last phase ran out): the
  // profile run's end reason in the throttle record. The stored
  // ``target_source`` keeps the planned target and is never "profile_end".
  _endedByProfile(summary) {
    const th = summary && summary.throttle;
    return !!th && th.profile_end_reason === "profile_end";
  }

  // "target 40.0 g" for a target in grams; "" without one. 1.0.0b3: a
  // target from the profile's last phase exit (``target_source``
  // "profile") says so: "target 40.0 g (profile)". 1.0.0b9: a machine switch
  // but no target (``target_source`` "none": no dose for the ratio, no
  // weight exit) shows "no target": the machine is not stopped.
  // 1.1.4b4 (``target_source`` "profile_end"): the last phase ended before a
  // target was reached and ended the shot: "profile end", not a target.
  _targetText(target, source) {
    if (source === "profile_end") return this._t("profile_end");
    if (source === "none") return this._t("no_target");
    if (target === null || target === undefined) return "";
    const from = source === "profile" ? ` (${this._t("target_from_profile")})` : "";
    return `${this._t("target")} ${this._fmt(target, 1)} g${from}`;
  }

  // The pump profile a brew ran with (0.7.0b6, its throttle record's
  // profile), as HTML: a span of its own so a long name is cut by an
  // ellipsis without pushing the rest out. "" for records without one
  // (before 0.7.0) - never a made-up "Standard".
  _profileHtml(throttle) {
    const label = throttle && throttle.profile;
    if (label == null || String(label).trim() === "") return "";
    const name = escapeHtml(profileName(label, lang(this._hass)));
    return `<span class="brew-profile" title="${name}"${nameFloor(profileName(label, lang(this._hass)))}>${name}</span>`;
  }

  // Bean, grind, pump profile and shot metrics of a stored brew as HTML
  // (user data escaped), "" when there is nothing. Two spans: the lead
  // (bean, grind, profile - names that may be cut by an ellipsis) and the
  // metrics (first drop, peak flow, mean flow - never cut), so a long bean
  // name cannot push a measurement out of the card.
  _detailHtml(summary) {
    const sep = '<span class="sep"> · </span>';
    const lead = [];
    if (summary.bean) {
      const bean = escapeHtml(summary.bean);
      lead.push(`<span class="brew-bean" title="${bean}"${nameFloor(summary.bean)}>${bean}</span>`);
    }
    const grind = this._grindText(summary);
    if (grind) lead.push(`<span class="brew-grind">${escapeHtml(grind)}</span>`);
    const profile = this._profileHtml(summary.throttle);
    if (profile) lead.push(profile);
    const metrics = this._metricParts(summary).map((p) => `<span>${escapeHtml(p)}</span>`);
    // 1.2.0a1: the pressure peak after the metrics (a row of its own on a narrow card).
    const pm = summary.metrics || {};
    const pressureHtml = pm.peak_pressure != null
      ? `<span class="detail-metrics detail-pressure">${(lead.length || metrics.length ? [sep] : []).concat(`<span>${escapeHtml(`${this._t("peak_pressure")} ${this._fmt(pm.peak_pressure, 1)} bar`)}</span>`).join("")}</span>`
      : "";
    const leadHtml = lead.length ? `<span class="detail-lead">${lead.join(sep)}</span>` : "";
    const metricsHtml = metrics.length
      ? `<span class="detail-metrics">${(lead.length ? [sep] : []).concat(metrics.join(sep)).join("")}</span>`
      : "";
    return leadHtml + metricsHtml + pressureHtml;
  }

  // The grind setting of a stored brew as text (1.0.0b5: right after the
  // bean, only when the brew stored one), "" without. With the range's step
  // at the brew (``grind_step``), like the tile; without one the value's own
  // decimals.
  _grindText(summary) {
    if (summary.grind == null || !Number.isFinite(Number(summary.grind))) return "";
    return `${this._t("recipe_grind")} ${formatGrind(summary.grind, summary.grind_step, lang(this._hass))}`;
  }

  // Shot metrics of a stored brew (plain text parts).
  _metricParts(summary) {
    const parts = [];
    const m = summary.metrics || {};
    // In shot time (relay on) when known, else from the scale timer start.
    const drop = summary.first_drop_shot != null ? summary.first_drop_shot : m.first_drop;
    if (drop != null) parts.push(`${this._t("first_drop")} ${this._fmt(drop, 1)} s`);
    if (m.peak_flow != null) parts.push(`${this._t("peak_flow")} ${this._fmt(m.peak_flow, 1)} g/s`);
    if (m.mean_flow != null) {
      const cv = m.flow_cv != null ? ` ±${this._fmt(m.flow_cv * 100, 0)} %` : "";
      parts.push(`Ø ${this._fmt(m.mean_flow, 1)} g/s${cv}`);
    }
    return parts;
  }

  // The five tiles of a pressure card, and the third detail row on a narrow one.
  _syncPressureLayout(on) {
    const e = this._els;
    // Only a change touches the classes (the 1.1.3 card is left alone).
    if (!!this._pressureLayout === on) return;
    this._pressureLayout = on;
    // (Motion: the tiles' "p5" goes on with the tiles themselves, see _swapStats.)
    if (e.detail) e.detail.classList[on ? "add" : "remove"]("p3");
  }

  // A stored brew with pressure data (1.2.0a1; the keys are absent otherwise).
  _pressureStored(summary) {
    return summary.pressure_points != null || summary.pressure_lost != null || Array.isArray(summary.pressure);
  }

  // The "Pressure" tile of a stored brew: the peak, and the peak and mean of
  // the main phase below it. The space is kept without a value.
  _pressureStat(summary) {
    const m = summary.metrics || {};
    const peak = m.peak_pressure;
    const note =
      peak == null
        ? ""
        : m.mean_pressure != null
          ? this._t("pressure_main").replace("{mean}", this._fmt(m.mean_pressure, 1))
          : this._t("pressure_max");
    return `
      <div class="stat pressure">
        <div class="label">${this._t("pressure")}</div>
        <div class="value">${peak == null ? "–" : this._fmt(peak, 1)}${peak == null ? "" : '<span class="unit">bar</span>'}</div>
        <div class="stat-note">${note}</div>
      </div>`;
  }

  // The note under the time: the existing one, then "pressure sensor lost at x s".
  _lostNote(note, lostAt) {
    if (lostAt == null) return note;
    // May wrap (a narrow tile would cut the one hint that says why the line ends).
    const lost = `<span class="lost">${this._t("pressure_lost").replace("{t}", this._fmt(lostAt, 1))}</span>`;
    return note ? `${note} · ${lost}` : lost;
  }

  _renderLiveStats() {
    // (Also from the frame loop: a tile's note appearing changes the height.)
    if (!this._inGlide) return this._glideLayout(() => this._renderLiveStatsNow());
    return this._renderLiveStatsNow();
  }

  _renderLiveStatsNow() {
    const e = this._els;
    const l = this._live;
    if (!e || (!l && !this._readyView())) return;
    let elapsed = 0;
    let now = { weight: 0, flow: 0 };
    let dose = null;
    let target = null;
    let targetSource = null;
    if (l) {
      const phase = l.phase || "brewing";
      e.badgeText.textContent = this._t(l.replay ? "replay" : "live");
      e.badge.classList.toggle("parked", phase === "parked");
      e.badge.classList.toggle("tail", phase === "tail");
      this._setLine(e.when, this._t(phase) || "");
      elapsed = this._liveElapsed();
      now = this._liveNow();
      dose = l.dose;
      target = l.target;
      targetSource = l.targetSource || null;
    } else {
      this._setLine(e.when, this._t("ready"));
      dose = this._readyDose;
      target = this._readyTarget;
      targetSource = this._readyTargetSource;
    }
    const tile = (cls, label, value, unit, note) => ({ cls, label, value, unit, note: note || "" });
    // Shot time (from the pump relay) once the relay start is known.
    const th = l ? l.throttle : null;
    const offset = this._clockOff();
    // 1.2.0a1: with a pressure sensor the current pressure and the maximum so far.
    let pressureTile = null;
    if (l ? l.pressureOn : this._pressureMax != null) {
      let peak = l ? l.pressurePeak : null;
      let nowP = l && l.pressureNow != null ? l.pressureNow : null;
      // After the timer stop the tile holds the last value up to the stop and
      // its maximum counts the points up to the stop only (as the line and the stored peak).
      if (l && l.pressureOn && l.phase === "tail" && l.stop != null && (l.pressureLost == null || l.pressureLost > Number(l.stop))) {
        const upTo = brewPressure({ pressure: l.pressurePts, duration: l.stop });
        nowP = upTo.length ? upTo[upTo.length - 1][1] : null;
        peak = upTo.length ? Math.max(...upTo.map((q) => q[1])) : null;
      }
      if (nowP != null && (peak == null || nowP > peak)) peak = nowP;
      pressureTile = tile(
        "big pressure",
        this._t("pressure"),
        nowP == null ? "–" : this._fmt(nowP, 1),
        nowP == null ? "" : "bar",
        peak == null ? "" : this._t("pressure_so_far").replace("{max}", this._fmt(peak, 1))
      );
    }
    const tiles = [
      tile("big", this._t("time"), this._fmt(elapsed + offset, 1), "s", this._lostNote(this._timeNote(th), l && l.pressureLost != null ? l.pressureLost + offset : null)),
      tile("big flow", this._t("flow_rate"), this._fmt(now.flow, 1), "g/s"),
      tile("big", this._t("weight"), this._fmt(now.weight, 1), "g", this._targetText(target, targetSource)),
      tile("big", this._t("dose"), this._fmt(dose, 1), dose == null ? "" : "g"),
    ];
    if (pressureTile) tiles.push(pressureTile);
    this._syncPressureLayout(!!pressureTile);
    this._setTiles(e.stats, tiles);
  }

  // The figure tiles of the live view: built once, then only the texts that
  // changed are written (the markup is the same as writing them all anew).
  _setTiles(el, tiles) {
    const shape = tiles.map((t) => `${t.cls}\u0000${t.label}\u0000${t.unit ? 1 : 0}`).join("\u0001");
    if (shape !== this._tileShape || !this._tileEls) {
      const html = tiles
        .map(
          (t) => `
      <div class="stat ${t.cls}">
        <div class="label">${t.label}</div>
        <div class="value">${t.value}${t.unit ? `<span class="unit">${t.unit}</span>` : ""}</div>
        <div class="stat-note">${t.note}</div>
      </div>`
        )
        .join("");
      if (!this._tileEls && shape === this._tileShape && html === this._lastStatsHtml && this._statsLive === true) return;
      this._swapStats(html, true);
      this._tileShape = shape;
      const kids = el.children;
      this._tileEls =
        kids && kids.length === tiles.length
          ? Array.from(kids).map((k, i) => ({
              text: k.children[1] && k.children[1].firstChild,
              unit: k.children[1] && k.children[1].children[0],
              note: k.children[2],
              value: tiles[i].value,
              unitText: tiles[i].unit,
              noteHtml: tiles[i].note,
            }))
          : null;
      // (Without child nodes to patch - a stand-in element - every change is written whole.)
      if (this._tileEls && this._tileEls.some((r) => !r.text || !r.note)) this._tileEls = null;
      this._lastStatsHtml = html;
      return;
    }
    tiles.forEach((t, i) => {
      const r = this._tileEls[i];
      if (t.value !== r.value) {
        r.value = t.value;
        r.text.nodeValue = t.value;
      }
      if (t.unit !== r.unitText && r.unit) {
        r.unitText = t.unit;
        r.unit.textContent = t.unit;
      }
      if (t.note !== r.noteHtml) {
        r.noteHtml = t.note;
        r.note.innerHTML = t.note;
      }
    });
  }

  _renderLegend() {
    // (Also on its own, from a frame: the keys wrapping changes the height.)
    if (!this._inGlide) return this._glideLayout(() => this._renderLegendNow());
    return this._renderLegendNow();
  }

  _renderLegendNow() {
    // (The keys measure their old places: the legend is where it will be.)
    if (this._glide) this._glideApply(false);
    const e = this._els;
    if (!e) return;
    // The pour-over chart has its own keys (and no hover readout).
    const pour = this._pourChartSpec();
    e.legend.classList.toggle("pv", !!pour);
    if (!pour && this._pourView()) return; // guidance without a plan: no keys
    let readout = "";
    let pressureKey = "";
    let html;
    if (pour) {
      html = this._pourLegendHtml(pour.steps);
      this._legendPumpKey = "";
    } else {
      ({ readout, pressureKey, html } = this._espLegend());
    }
    const write = () => {
      e.legend.classList.toggle("wrap", !!pressureKey);
      e.legend.innerHTML = html;
    };
    // Motion: between two sets of keys (not the picked point's readout),
    // a key that stays slides to its place, one that goes fades where it
    // was, a new one fades in.
    const wasKeys = this._motionOn() && !!e.legend.querySelector(".key");
    if (readout || !wasKeys || e.legend.classList.contains("hidden") || html === this._legendHtml) {
      if (!readout) this._legendMethod = pour ? "pour" : "esp";
      if (html !== this._legendHtml || readout) write();
      else e.legend.classList.toggle("wrap", !!pressureKey); // (the render clears it)
      this._legendHtml = readout ? null : html;
    } else {
      // (Another method's keys - the pour-over chart's pace and weight symbols - are other pieces: they come and go, none slides or changes in place.)
      const method = pour ? "pour" : "esp";
      const was = this._legendMethod != null ? this._legendMethod : method;
      this._legendMethod = method;
      const idIn = (m) => (k) => `${m}|${Array.from(k.classList).find((c) => c !== "key" && c !== "observe")}`;
      const idOf = idIn(method);
      const oldIdOf = idIn(was);
      const old = new Map(
        Array.from(e.legend.querySelectorAll(".key")).map((k) => {
          const anims = k.getAnimations().filter((a) => !a.animationName && a.playState === "running");
          return [oldIdOf(k), { el: k, anims, r: k.getBoundingClientRect(), g: this._ghost(k, "legend") }];
        })
      );
      write();
      this._legendHtml = html;
      const fresh = [];
      for (const k of e.legend.querySelectorAll(".key")) {
        const o = old.get(idOf(k));
        if (!o) {
          fresh.push(k);
          continue;
        }
        o.g.el.remove();
        old.delete(idOf(k));
        carryAnims(o.el, k, o.anims);
        const r = k.getBoundingClientRect();
        const dx = (o.r.left - r.left);
        const dy = (o.r.top - r.top);
        if (Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5) {
          animateM(k, [{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "translate(0px, 0px)" }], { duration: MOTION.MOVE_MS, easing: MOTION.EASE_MOVE });
        }
      }
      for (const o of old.values()) this._ghostOut(o.g, { still: true });
      // New keys come in once the others have made room.
      this._enterEls(fresh, { from: `translateX(${-MOTION.LIFT_PX}px)`, delay: MOTION.MOVE_MS * 0.55 });
    }
    if (pressureKey) {
      if (!readout) this._legendKeysH = e.legend.offsetHeight || 0;
      e.legend.style.minHeight = readout && this._legendKeysH ? `${this._legendKeysH}px` : "";
    } else if (e.legend.style) {
      e.legend.style.minHeight = "";
    }
  }

  // The espresso chart's keys: {readout (a picked point replaces the keys), pressureKey, html}.
  _espLegend() {
    let readout = "";
    const trend = !this._live && !this._readyView() ? this._chartBrew()?.trend || [] : [];
    if (this._hover) {
      const [t, w, f] = this._hover;
      const tp = trendAt(trend, t);
      const smooth = tp ? ` (Ø ${this._fmt(tp[1], 1)})` : "";
      const pump = this._pumpAt(t);
      const pumpText = pump != null ? ` · ${this._t("pump")} ${this._fmt(pump, 0)} %` : "";
      const hb = !this._live && !this._readyView() ? this._chartBrew() : null;
      const hp = hb && Array.isArray(hb.pressure) ? brewPressureAt(hb, t) : null;
      const pressureText = hp != null ? ` · ${this._fmt(hp, 1)} bar` : "";
      readout = `${this._fmt(t + this._clockOff(), 1)} s · ${this._fmt(f, 1)} g/s${smooth} · ${this._fmt(w, 1)} g${pumpText}${pressureText}`;
    }
    const cb = this._chartBrew();
    const pressureKey = cb && Array.isArray(cb.pressure)
      ? `<span class="key pressure"><span class="swatch"></span><span class="key-text">${this._t("pressure_unit")}</span></span>`
      : "";
    const trendKey = trend.length
      ? `<span class="key trend"><span class="swatch"></span><span class="key-text">${this._t("trend")}</span></span>`
      : "";
    // A picked point replaces the keys, so the row never wraps on a phone
    // (the chart height counts the legend and would jump).
    this._legendPumpKey = this._pumpKey();
    // With a pressure line there are five keys: they wrap on a narrow card, and
    // the row keeps its height while a picked point replaces them.
    const html = readout
      ? `<span class="readout">${readout}</span>`
      : `
      <span class="key flow"><span class="swatch"></span><span class="key-text">${this._t("flow")} (g/s)</span></span>
      ${trendKey}
      <span class="key weight"><span class="swatch"></span><span class="key-text">${this._t("weight")} (g)</span></span>
      ${this._legendPumpKey}
      ${pressureKey}
      <span class="readout"></span>`;
    return { readout, pressureKey, html };
  }

  // Legend key of the pump band: "Pump (%)"; its swatch shows the line and
  // the area, the line dashed when the power was only observed.
  _pumpKey() {
    const view = this._chartThrottle();
    if (!view || !view.pump) return "";
    const cls = view.observe ? "key pump observe" : "key pump";
    return `<span class="${cls}"><span class="swatch"></span><span class="key-text">${this._t("pump")} (%)</span></span>`;
  }

  // Drawn pump power step line of the chart's brew (profile time, like the
  // flow points), [] when there is none. ``g``: geometry; ``tLast``: the
  // newest drawn point (the end without a timer stop).
  _pumpSteps(view, brew, g, tLast) {
    if (!view || !view.pump || !g.band || !view.power.length) return [];
    let tEnd = brew.duration != null ? brew.duration : tLast;
    if (tEnd == null || tEnd > g.tMax) tEnd = g.tMax;
    return powerSteps(view.power, tEnd).filter((p) => p[0] <= g.tMax + 1e-6);
  }

  // Pump power (%) at chart time t as drawn; null without a pump band and
  // when the power was only observed (not set: no value to read).
  _pumpAt(t) {
    const view = this._chartThrottle();
    if (!view || !view.pump || view.observe || !view.power.length) return null;
    const brew = this._chartBrew();
    if (!brew) return null;
    const g = this._geometry(brew);
    const pts = g.pts;
    return stepAt(this._pumpSteps(view, brew, g, pts.length ? pts[pts.length - 1][0] : null), t, g.tMin);
  }

  // The espresso chart counts from the pump start (S7): the shown time is the
  // stored one (0 = timer start: rows, curves, phases) plus this, in s. 0 without
  // a pump offset, for pour-over and in the ready view. Every stored time is
  // converted once: the geometry's x() takes stored times, only the tick labels
  // and the texts add it.
  _clockOff() {
    const l = this._live;
    let v;
    if (l) v = l.replay ? l.off : l.throttle && l.throttle.relay_offset;
    else if (!this._readyView()) {
      const s = this._brews && this._brews[this._index];
      if (s && !this._isPourBrew(s)) v = s.relay_offset;
    }
    return finiteNum(v) ? v : 0;
  }

  _currentBrew() {
    if (this._live) {
      const l = this._live;
      return {
        profile: l.points,
        duration: l.phase === "tail" ? l.stop : null,
        live: true,
        ...(l.pressureOn ? { pressure: l.pressurePts, pressure_lost: l.pressureLost, max_pressure: l.maxPressure } : {}),
      };
    }
    const summary = this._brews && this._brews[this._index];
    return summary ? this._cache.get(summary.id) : null;
  }

  // What the chart draws: displayed points (live: up to the drawn end);
  // the ready view is an empty live chart.
  _chartBrew() {
    if (this._readyView()) {
      return {
        profile: [],
        duration: null,
        live: true,
        ...(this._pressureMax != null ? { pressure: [], max_pressure: this._pressureMax } : {}),
      };
    }
    const brew = this._currentBrew();
    if (!brew) return null;
    if (brew.live) return { ...brew, profile: this._liveVisible(this._liveSeries()) };
    const pts = this._display(brew.profile || []);
    let trend = this._trendCache.get(brew);
    if (!trend) {
      trend = trendFlow(brew.profile || [], brew.duration);
      this._trendCache.set(brew, trend);
    }
    return { ...brew, profile: pts, trend };
  }

  // The pressure a brew's scale must reach (bar), or null without pressure
  // data (``pressure`` is absent for old brews and without a sensor): the
  // max_pressure option if known, the highest value so far if higher.
  _pressureNeedOf(brew) {
    if (!brew || !Array.isArray(brew.pressure)) return null;
    const max = brew.max_pressure != null ? Number(brew.max_pressure) : this._pressureMax;
    let peak = 0;
    for (const p of brewPressure(brew)) if (p[1] > peak) peak = p[1];
    return Math.max(max > 0 ? max : 0, peak, 0.5);
  }

  // The chart's geometry as drawn: the target scales (_geometryRaw) with
  // their discontinuous changes - another view's scale, the pump band or the
  // pressure axis coming, the chart height - gliding (MOTION.MOVE_MS,
  // EASE_MOVE) from what is on screen. A live brew's growing axes glide on
  // their own (_growAxes); a swipe to another brew does not glide.
  _geometry(brew) {
    return this._glideGeometry(this._geometryRaw(brew));
  }

  // The same for any chart's target geometry (``raw``: the espresso chart's
  // _geometryRaw or the pour-over chart's _pourGeometryRaw): it carries its
  // ``pad`` and the time axis's start ``tMin``.
  _glideGeometry(raw) {
    const now = performance.now();
    const prev = this._geo;
    // The pressure scale's ratio (flow per bar) glides like a scale; without
    // pressure it keeps the last one (nothing to draw, no glide to start).
    const ratio = raw.pAxis ? raw.pAxis.ratio : prev ? prev.target.ratio : 1;
    // The weight scale's ratio (flow per gram) glides the same way.
    const wRatio = raw.wAxis.ratio;
    // (The plot's padding glides too: another chart - the pour-over one needs a strip above its plot - has other paddings.)
    const rp = raw.pad || PAD;
    const vals = { off: raw.off || 0, tMin: raw.tMin || 0, tMax: raw.tMax, fMax: raw.fMax, wMax: raw.wMax, band: raw.band, padRight: raw.padRight, chartH: raw.chartH, ratio, wRatio, padL: rp.left, padT: rp.top, padB: rp.bottom, strip: rp.strip || 0 };
    let tw = this._geoTw;
    // (Only a swipe: it slides the content in; another brew by the buttons glides like any view.)
    // (Between the two methods' charts it glides: they have other paddings and scales.)
    const swiped = prev && prev.mode !== raw.mode && prev.kind === raw.kind && /^stored:/.test(prev.mode) && /^stored:/.test(raw.mode) && !!this._inSwipe;
    if (!prev || swiped) this._tickReset = true;
    const jump =
      !!prev &&
      (prev.mode !== raw.mode ||
        ["off", "band", "padRight", "chartH", "padL", "padT", "padB"].some((k) => Math.abs(vals[k] - prev.target[k]) > 0.01) ||
        Math.abs(vals.ratio - prev.target.ratio) > 1e-9 ||
        Math.abs(vals.wRatio - prev.target.wRatio) > 1e-9 ||
        (!/^live/.test(raw.mode) && ["tMin", "tMax", "fMax", "wMax"].some((k) => Math.abs(vals[k] - prev.target[k]) > 1e-6)));
    if (!prev || swiped || !this._motionOn() || reducedMotion() || raw.width !== prev.width) {
      tw = null;
      // Reduced motion: the chart crossfades instead of gliding.
      if (jump && !swiped && this._motionOn() && reducedMotion() && raw.width === prev.width) this._chartXfade = true;
    } else if (jump) {
      tw = { from: { ...(prev.free || prev.shown) }, t0: now };
    }
    let shown = vals;
    if (tw) {
      const p = Math.min(1, (now - tw.t0) / Math.max(1, mt(MOTION.MOVE_MS)));
      const k = EASE_MOVE_FN(p);
      shown = {};
      for (const key of Object.keys(vals)) shown[key] = tw.from[key] + (vals[key] - tw.from[key]) * k;
      // (The end is the target itself, not its rounded sum.)
      if (p >= 1) {
        tw = null;
        shown = { ...vals };
      }
    }
    // Never drawn taller than the box: the SVG has the layout's height (the surface's edge may be moving it, see
    // _chartGlideTick, which is a glide of its own), so a drawing that still carries the old height would reach below it
    // (its time labels cut). The glide's own values (`free`) go on from where they are.
    const free = shown;
    if (shown.chartH > this._chartH) shown = { ...shown, chartH: this._chartH };
    // Drawn weight range: tied to the flow scale (wMax = drawn fMax / wRatio).
    shown.wMax = shown.fMax / shown.wRatio;
    this._geoTw = tw;
    const pad = { left: shown.padL, top: shown.padT, bottom: shown.padB, right: shown.padRight, strip: shown.strip };
    this._geo = { mode: raw.mode, kind: raw.kind, width: raw.width, target: vals, shown, free, pad };
    // The geometry of a set of drawn values (the frame's, or the final one for the pieces).
    const make = (sh, moving) => {
      const pd = { left: sh.padL, top: sh.padT, bottom: sh.padB, right: sh.padRight, strip: sh.strip };
      const plotW = Math.max(10, raw.width - pd.left - sh.padRight);
      const plotH = sh.chartH - pd.top - pd.bottom - sh.band;
      const { tMin, tMax, fMax, wMax } = sh;
      // Drawn pressure scale: tied to the flow scale (top = drawn fMax / ratio).
      const pAxis = raw.pAxis ? { ...raw.pAxis, ratio: sh.ratio, top: fMax / sh.ratio } : null;
      const sc = chartScales({ pad: pd, plotW, plotH, tMin, tMax, fMax, wRatio: sh.wRatio, pRatio: pAxis ? sh.ratio : null });
      return { ...raw, moving, band: sh.band, bandShown: raw.band > 0 || sh.band > 0.5, chartH: sh.chartH, pad: pd, plotW, plotH, off: sh.off, tMin, tMax, fMax, wMax, pAxis, yP: sc.yP, x: sc.x, yF: sc.yF, yW: sc.yW };
    };
    const out = make(shown, !!tw);
    // Another chart came in (the method changed): its frame - the axes, the grid, the paddings - glides from the old one's,
    // but its pieces (curves, bands, zones, figures) are drawn on the final scales: they never carry a place from the old
    // chart (``piece``).
    if (this._kindGlide && tw) out.piece = make({ ...vals, wMax: vals.fMax / vals.wRatio }, false);
    if (!tw) this._kindGlide = false;
    return out;
  }

  // The chart's target geometry (no motion): scales, ticks, band, sizes.
  _geometryRaw(brew) {
    const pts = brew.profile || [];
    const width = this._width || this._chartBox.clientWidth || 300;
    const pNeed = this._pressureNeedOf(brew);
    const padRight = pNeed != null ? PRESSURE_PAD_RIGHT : PAD.right;
    const plotW = Math.max(10, width - PAD.left - padRight);
    let tAxis;
    let fAxis;
    let wAxis;
    let pAxis;
    let tMax;
    let fMax;
    let wMax;
    const fixed = brew.live && this._live && this._live.fixed;
    // The time axis: ``tAxis`` is on the shown clock, ``tMin``/``tMax`` on the
    // stored one like every drawn time. It starts at the pump start; samples less
    // than a second before it open no empty interval, earlier ones stay.
    const off = fixed ? fixed.off : this._clockOff();
    const from = off <= -1 ? off : 0;
    const tMin = from - off;
    if (fixed) {
      // A replay keeps the stored brew's scales (its curves stay as a ghost).
      ({ tAxis, fAxis, wAxis, tMax, fMax, wMax } = fixed);
    } else if (brew.live) {
      // Ticks from the target range, drawn on the (easing) current range.
      // Ready view (no live axes yet): the range a live brew starts with.
      const start = (v) => ({ cur: v, target: v });
      // (The start range of the flow axis is the shared grid's for the start ranges.)
      const startGrid = this._liveAxes ? null : this._liveStartGrid(pNeed);
      const a = this._liveAxes || { t: start(LIVE_MIN.t), f: start(startGrid.fAxis.max), w: start(LIVE_MIN.w), grid: startGrid };
      const keep = (ax, max) => ({ ...ax, ticks: ax.ticks.filter((v) => v <= max + 1e-6) });
      tMax = a.t.cur;
      fMax = a.f.cur;
      tAxis = keep(timeTicks(a.t.target, timeBudget(plotW, a.t.target)), tMax);
      tMax -= off;
      // The grid decided in _growAxes (n, flow, weight, pressure together; its flow range is the
      // target flow axis), drawn on the current range.
      const grid = a.grid;
      fAxis = keep(grid.fAxis, fMax);
      wAxis = grid.wAxis;
      pAxis = pNeed != null ? grid.pAxis || sharedPressureAxis(grid.fAxis, pNeed) : null;
      wMax = fMax / wAxis.ratio;
    } else {
      let fPeak = 0;
      let wPeak = 0;
      for (const p of pts) {
        if (p[2] > fPeak) fPeak = p[2];
        if (p[1] > wPeak) wPeak = p[1];
      }
      for (const p of brew.trend || []) if (p[1] > fPeak) fPeak = p[1];
      // The axis reaches the target shot time marker too (a shot that
      // ended early still shows where it should have ended).
      const view = this._chartThrottle();
      const tTarget = view && view.targetT != null ? view.targetT + 1 : 0;
      const bp = pNeed != null ? brewPressure(brew) : null;
      const pLast = bp && bp.length ? bp[bp.length - 1][0] : 0;
      // Exact whole-second ticks; the range ends on the last one.
      const shown = (t) => (t ? t + off : 0);
      const tNeed = Math.max(shown(pts.length ? pts[pts.length - 1][0] : 0), shown(tTarget), shown(pLast), 5);
      tAxis = timeTicks(tNeed, timeBudget(plotW, tNeed), true);
      tMax = tAxis.max - off;
      ({ fAxis, wAxis, pAxis } = sharedGrid(fPeak, 1, Math.max(wPeak, 10), pNeed));
      fMax = fAxis.max;
      wMax = wAxis.max;
    }
    if (pAxis === undefined) pAxis = pNeed != null ? sharedPressureAxis(fAxis, pNeed) : null;
    const th = this._chartThrottle();
    // A replay keeps the stored view's pump band from its first frame (its
    // power trace fills in later).
    const band = fixed ? fixed.band : th && th.pump ? BAND_H : 0;
    const chartH = this._chartHGoal != null ? this._chartHGoal : this._chartH;
    const pad = this._phaseStrip() ? padWithStrip(PAD) : PAD;
    const plotH = chartH - pad.top - pad.bottom - band;
    const l = this._live;
    const mode = fixed ? `fixed:${l.fixedId}` : brew.live ? "live" : `stored:${brew.id || refId(brew)}`;
    const sc = chartScales({ pad, plotW, plotH, tMin, tMax, fMax, wRatio: wAxis.ratio, pRatio: pAxis ? pAxis.ratio : null });
    return {
      mode,
      kind: "esp",
      pad,
      off,
      tMin,
      chartH,
      padRight,
      band,
      pts,
      width,
      pAxis,
      yP: sc.yP,
      tAxis,
      fAxis,
      wAxis,
      tMax,
      fMax,
      wMax,
      plotW,
      plotH,
      x: sc.x,
      yF: sc.yF,
      yW: sc.yW,
    };
  }

  _renderChart() {
    this._renderChartNow();
    if (this._xswitch) this._chartSwitchEnd();
  }

  // Another chart takes the box (an espresso brew <-> a pour-over brew): the old picture, as it
  // is drawn, stays as a copy that fades out above the new chart, which fades in
  // (_chartSwitchEnd); the scales and paddings glide from the old ones (_glideGeometry).
  _chartSwitchBegin(box, kind) {
    if (!this._chartKind || this._chartKind === kind || !this._motionOn()) return;
    const old = box.querySelector(":scope > svg:not(.m-chart-copy)");
    if (!old || !old.firstChild) return;
    const copy = cloneShown(old, false);
    this._xswitch = { copy };
    this._kindGlide = true;
    this._chartXfade = false;
    this._tickReset = true;
  }

  _chartSwitchEnd() {
    const { copy } = this._xswitch;
    this._xswitch = null;
    // (The geometry's jump set the reduced crossfade flag in this very drawing: the copy is that crossfade.)
    this._chartXfade = false;
    const box = this._chartBox;
    const svg = box.querySelector(":scope > svg:not(.m-chart-copy)");
    for (const old of box.querySelectorAll(".m-chart-copy")) old.remove();
    Object.assign(copy.style, { position: "absolute", left: "0", top: "0" });
    copy.setAttribute("aria-hidden", "true");
    copy.setAttribute("data-switch", "1");
    copy.classList.add("m-chart-copy");
    box.appendChild(copy);
    const r = reducedMotion();
    const o0 = parseFloat(copy.style.opacity);
    const out = animateM(copy, [{ opacity: Number.isFinite(o0) ? o0 : 1 }, { opacity: 0 }], { duration: r ? MOTION.REDUCED_MS : MOTION.EXIT_MS, easing: r ? "linear" : MOTION.EASE_EXIT, fill: "forwards" });
    if (out) out.onfinish = out.oncancel = () => copy.remove();
    else copy.remove();
    if (svg) animateM(svg, [{ opacity: 0 }, { opacity: 1 }], { duration: r ? MOTION.REDUCED_MS : MOTION.ENTER_MS, delay: r ? 0 : MOTION.EXIT_MS * MOTION.ENTER_AFTER_EXIT, easing: r ? "linear" : MOTION.EASE_ENTER, fill: "backwards" });
  }

  _renderChartNow() {
    const box = this._chartBox;
    if (!box) return;
    const cgMoving = this._chartGlideTick();
    if (cgMoving) this._chartKick();
    // Reduced motion has no frames: the curve's end is where the clock or the newest point puts it, at every drawing.
    if (reducedMotion() && this._pourView()) this._pourAdvance();
    const pour = this._pourChartSpec();
    if (!pour && this._pourView()) {
      // Guidance without a plan (no dose): no chart, never the espresso one.
      box.textContent = "";
      this._pc = null;
      this._chartKind = null;
      this._es = null;
      return;
    }
    if (pour) {
      const width = this._width || box.clientWidth || 300;
      // The chart stays; each part is written when its inputs changed (see PourChart).
      if (this._chartKind !== "pour" || !this._pc || this._pc.box !== box) {
        this._chartSwitchBegin(box, "pour");
        this._chartKind = "pour";
        this._es = null;
        this._pc = new PourChart(box);
        this._tickReset = true;
      }
      const g = this._pourGeometry(pour, width);
      // (Reduced motion) the old chart fades out above the new one.
      // (The whole picture crossfades then: the chart's own fades of what comes and goes stay out of it.)
      this._pc.xfade = !!(this._chartXfade && this._pc.svg && this._pc.svg.firstChild);
      if (this._pc.xfade) this._crossfadeChart(this._pc.svg, box);
      this._chartXfade = false;
      // Something still on its way (the curve's end): a frame follows (_pourFrame); an axis or a tick that still moves: a chart frame.
      const tr = this._pourTrack();
      const curve = this._preplay ? this._preplay.src : tr._pourPts;
      if (pour.mode === "live" && tr._pourRev && tr._pourRev.drawT != null && curve.length && tr._pourRev.drawT < curve[curve.length - 1][0]) this._pourKick();
      this._pc.motion = this._motionOn();
      this._pc.smooth = this._pc.motion && !reducedMotion();
      const frame = {
        draw: (f, m) => this._chartFrame(f, g, m, null),
        stamp: () => (this._ticksAnimating ? performance.now() : ""),
        glideLeft: () => this._glideLeft(),
      };
      this._pc.update(pour, width, this._chartH, this._pourChartLabels(), (v, d) => this._fmt(v, d), g, frame);
      if (g.moving || this._ticksAnimating || this._cg) this._chartKick();
      return;
    }
    this._pc = null;
    this._renderEspresso(box);
  }

  // (Reduced motion) the chart's old picture fades out above the new one; the chart's SVG fades in.
  _crossfadeChart(svg, box) {
    // (The other chart is still fading in over the old one's copy: that is the crossfade.)
    if (box.querySelector(".m-chart-copy[data-switch]")) return;
    // (A crossfade of an earlier change still runs - the data of the new view came a moment after its first drawing: it goes on, the new chart's content is already the newest.)
    if (box.querySelector(".m-chart-copy")) return;
    const copy = cloneShown(svg, false);
    copy.style.position = "absolute";
    copy.style.left = "0";
    copy.style.top = "0";
    copy.setAttribute("aria-hidden", "true");
    copy.classList.add("m-chart-copy");
    box.appendChild(copy);
    const a = animateM(copy, [{ opacity: 1 }, { opacity: 0 }], { duration: MOTION.REDUCED_MS, fill: "forwards" });
    if (a) a.onfinish = a.oncancel = () => copy.remove();
    else copy.remove();
    animateM(svg, [{ opacity: 0 }, { opacity: 1 }], { duration: MOTION.REDUCED_MS });
  }

  // What the espresso chart draws (see _renderEspresso): live and replay: the
  // displayed points whole (the line is shown up to ``drawT`` by a clip), the
  // ready view an empty live chart, a stored brew its displayed points.
  _espBrew() {
    if (this._readyView()) {
      return {
        profile: [],
        duration: null,
        live: true,
        rev: 0,
        ...(this._pressureMax != null ? { pressure: [], max_pressure: this._pressureMax } : {}),
      };
    }
    const l = this._live;
    if (l) {
      return {
        profile: this._liveSeries(),
        duration: l.phase === "tail" ? l.stop : null,
        live: true,
        replay: !!l.replay,
        rev: l.rev,
        drawT: l.drawT,
        ...(l.pressureOn ? { pressure: l.pressurePts, pressure_lost: l.pressureLost, max_pressure: l.maxPressure } : {}),
      };
    }
    return this._chartBrew();
  }

  // The espresso chart is one SVG that stays: the frame (grid, axes, labels)
  // is redone when an axis, the size or the labels change, the lines when
  // their data or the geometry change (``d`` of persistent paths), and what
  // moves from frame to frame - the shown end of the live line (a clip) and
  // the "now" marker - only by attribute. The elements themselves are made
  // again only when one kind of them comes or goes (first point, pressure
  // line, pump band ...).
  _renderEspresso(box) {
    if (this._chartKind !== "esp" || !this._es || this._es.box !== box) {
      this._chartSwitchBegin(box, "esp");
      box.textContent = "";
      this._chartKind = "esp";
      this._es = { box, svg: null, layout: "", frame: "", data: "", hoverKey: "", els: {}, revealing: null };
    }
    const es = this._es;
    const brew = this._espBrew();
    // Live: draw the empty axes right away, the lines grow into them.
    if (!brew || (!(brew.profile || []).length && !brew.live)) {
      if (es.svg) {
        box.textContent = "";
        es.svg = null;
        es.layout = "";
      }
      return;
    }
    const g = this._geometry(brew);
    // (The pieces of the plot stand on the final scales while the frame of another chart's switch glides: see _glideGeometry.)
    const gp = g.piece || g;
    if (this._chartXfade && es.svg && es.svg.firstChild) this._crossfadeChart(es.svg, box);
    this._chartXfade = false;
    const view = this._chartThrottle();
    const pts = g.pts;
    const hasPts = pts.length > 0;
    const first = hasPts ? pts[0] : null;
    const last = hasPts ? pts[pts.length - 1] : null;
    const lost = brew.pressure_lost != null ? Number(brew.pressure_lost) : null;
    const press = g.pAxis ? brewPressure(brew) : null;
    const hasPress = !!press && press.length > 0 && (lost == null || press[0][0] <= lost + 1e-6);
    // The "now" dot of the pressure line: the newest value, inside the axis.
    let pressDot = false;
    if (hasPress && brew.live && lost == null && brew.duration == null) {
      const q = press[press.length - 1];
      pressDot = q[1] <= g.pAxis.top && q[0] >= g.tMin;
    }
    const hasTrend = !!(brew.trend && brew.trend.length);
    const band = g.bandShown;
    const pump = band && !!view && view.pump && view.power.length > 0;
    const target = !!view && view.targetT != null && view.targetT > 0 && view.targetT <= g.tMax;
    // The phase marks (1.4.4): their groups exist while there are marks, so that they come and go with a fade like the curves.
    const phaseMarks = this._phaseMarks();
    const layout = [hasPts, !!g.pAxis, hasPress, pressDot, hasTrend, band, pump, target, !!brew.live, !!(brew.live && hasPts), !!(pressDot && hasPts), !!(pump && brew.live), !!brew.replay, phaseMarks.length > 0].map(Number).join("");
    const mode = brew.live ? (brew.replay ? "replay" : "live") : "stored";
    const aria = `${this._t("flow")} / ${this._t("weight")}${g.pAxis ? ` / ${this._t("pressure")}` : ""}`;
    const el = es.els;
    const put = setAttr;

    // ---- the elements (made again only when the set of them changes)
    if (!es.svg || es.layout !== layout) {
      if (!es.svg) {
        es.svg = svgEl("svg", { role: "img" });
        box.appendChild(es.svg);
      }
      const svg = es.svg;
      // Motion: what the old elements show is carried over (see _chartArrive).
      const prevE = svg.firstChild ? es.els : null;
      const prevMode = es.mode;
      const ghostO = es.ghost && es.ghost.isConnected ? parseFloat(getComputedStyle(es.ghost).opacity) : null;
      // Pieces still leaving from an earlier change (a view cancelled half-way) go on leaving.
      const leaving = prevE && prevE.plot ? [...prevE.plot.children, ...svg.children].filter((n) => /^(out|exit)$/.test(n.getAttribute("data-layer") || "")) : [];
      svg.replaceChildren();
      es.frame = es.data = "";
      es.els = {};
      const E = es.els;
      // Motion: the data sit in a group clipped to the plot, so curves drawn
      // on a gliding scale never spill over the axes or the card.
      const add = (key, name, attrs) => {
        E[key] = svgEl(name, attrs);
        (E.plot && key !== "bandLine" && key !== "hover" ? E.plot : svg).appendChild(E[key]);
        return E[key];
      };
      // The clip paths: the plot's, the live line's reveal, the pressure line's.
      const defs = svgEl("defs");
      svg.appendChild(defs);
      if (brew.live) {
        E.revealClip = svgEl("clipPath", { id: "ca-reveal" });
        E.revealRect = svgEl("rect", { x: 0, y: 0 });
        E.revealClip.appendChild(E.revealRect);
        defs.appendChild(E.revealClip);
      }
      if (hasPress) {
        E.pressClip = svgEl("clipPath", { id: "ca-pressure-clip" });
        E.pressRect = svgEl("rect");
        E.pressClip.appendChild(E.pressRect);
        defs.appendChild(E.pressClip);
      }
      add("frame", "g", { "data-layer": "frame" });
      E.plotClip = svgEl("clipPath", { id: "ca-plot" });
      E.plotRect = svgEl("rect");
      E.plotClip.appendChild(E.plotRect);
      defs.appendChild(E.plotClip);
      E.plot = svgEl("g", { "data-layer": "plot", "clip-path": "url(#ca-plot)" });
      svg.appendChild(E.plot);
      E.reveal = [];
      const shown = (key, name, attrs) => {
        const node = add(key, name, attrs);
        E.reveal.push(node);
        return node;
      };
      // The phase boundaries (1.4.4) stand under the curves, the names over them; both outside the plot's clip, which ends
      // below the names' strip.
      if (phaseMarks.length) {
        E.phLines = svgEl("g", { "data-layer": "phase-lines" });
        svg.insertBefore(E.phLines, E.plot);
      }
      if (hasPts) {
        shown("area", "path", { fill: "var(--primary-color)", "fill-opacity": 0.12, stroke: "none" });
      }
      // The time marks (drawn with the frame, _espFrame): above the flow
      // fill, under the curves; the plot clip reaches past them.
      E.marks = svgEl("g", { "data-layer": "time-marks" });
      E.plot.appendChild(E.marks);
      if (hasPts) {
        shown("weight", "path", {
          fill: "none",
          stroke: "var(--secondary-text-color)",
          "stroke-width": 1.5,
          "stroke-dasharray": "4 3",
          "stroke-linejoin": "round",
        });
        shown("flow", "path", {
          fill: "none",
          stroke: "var(--primary-color)",
          "stroke-width": 2.25,
          "stroke-linejoin": "round",
          "stroke-linecap": "round",
        });
      }
      if (hasPress) {
        add("press", "path", {
          fill: "none",
          stroke: PRESSURE_COLOR,
          "stroke-width": 2,
          "stroke-linejoin": "round",
          "stroke-linecap": "round",
          "clip-path": "url(#ca-pressure-clip)",
          "data-role": "pressure-line",
        });
        // Live: the short flat piece from the newest closed value to the shown end
        // (the sensor holds its value; the server sends closed buckets only).
        if (pressDot && hasPts) {
          add("pressHold", "path", {
            fill: "none",
            stroke: PRESSURE_COLOR,
            "stroke-width": 2,
            "stroke-linecap": "round",
            "clip-path": "url(#ca-pressure-clip)",
            "data-role": "pressure-hold",
          });
        }
        if (pressDot) {
          add("pressDot", "circle", {
            r: 3.5,
            fill: PRESSURE_COLOR,
            stroke: "var(--card-background-color, var(--ha-card-background))",
            "stroke-width": 2,
          });
        }
      }
      if (hasTrend) {
        add("trend", "path", {
          fill: "none",
          stroke: "var(--primary-color)",
          "stroke-width": 1.5,
          "stroke-dasharray": "1 4",
          "stroke-linejoin": "round",
          "stroke-linecap": "round",
        });
      }
      if (band) {
        add("bandLine", "line", { stroke: "var(--divider-color)", "stroke-width": 1 });
      }
      // The pump line is shown up to the same end as the flow line at every
      // frame of a live brew or replay (a clip kept on, see below): its newest
      // power point can lie ahead of the newest flow point.
      E.pumpNodes = [];
      const pumpShown = (key, name, attrs) => {
        const node = add(key, name, attrs);
        E.pumpNodes.push(node);
        return node;
      };
      if (pump) pumpShown("pumpArea", "path", { fill: PUMP_AREA, stroke: "none", "data-role": "pump-area" });
      // The lower time marks, up from the band's baseline: above the pump fill.
      if (band) {
        E.marksLow = svgEl("g", { "data-layer": "time-marks-low" });
        E.plot.appendChild(E.marksLow);
      }
      if (target) {
        add("target", "line", {
          "stroke-width": 1,
          "stroke-dasharray": "6 3",
          opacity: 0.8,
          stroke: "var(--accent-color, var(--primary-text-color))",
          "data-role": "target-time",
        });
      }
      if (pump) pumpShown("pumpLine", "path", { fill: "none", stroke: PUMP_COLOR, "stroke-width": 1.5, "stroke-linejoin": "round", "data-role": "pump-power" });
      if (brew.live && hasPts) {
        add("dot", "circle", {
          r: 4,
          fill: "var(--primary-color)",
          stroke: "var(--card-background-color, var(--ha-card-background))",
          "stroke-width": 2,
        });
      }
      // The "now" dot of the pump line (live and replay), like the flow's and the pressure's.
      if (pump && brew.live) {
        add("pumpDot", "circle", {
          r: 3.5,
          fill: PUMP_COLOR,
          stroke: "var(--card-background-color, var(--ha-card-background))",
          "stroke-width": 2,
          "data-role": "pump-dot",
        });
      }
      if (phaseMarks.length) {
        E.phNames = svgEl("g", { "data-layer": "phase-names" });
        svg.appendChild(E.phNames);
      }
      add("hover", "g", { "data-layer": "hover" });
      es.phLinesHtml = es.phNamesHtml = null;
      es.layout = layout;
      es.revealing = null;
      es.hoverKey = "";
      this._chartArrive(es, prevE, prevMode, mode, ghostO, leaving);
      es.mode = mode;
    }
    const E = es.els;
    const svg = es.svg;
    put(svg, "width", g.width);
    put(svg, "height", this._chartH);
    put(svg, "viewBox", `0 0 ${g.width} ${this._chartH}`);
    put(svg, "aria-label", aria);
    // (A window that starts after the first stored sample leaves that sample out.)
    const lead = g.tMin > 0 ? 1 : 6;
    put(E.plotRect, "x", g.pad.left - lead);
    // (With the names' strip the curves end closer above the top grid line: below the names, mid-glide too.)
    const over = 6 - 2 * Math.min(1, (g.pad.strip || 0) / PHASE_STRIP);
    put(E.plotRect, "y", g.pad.top - over);
    put(E.plotRect, "width", g.plotW + 6 + lead);
    put(E.plotRect, "height", g.plotH + g.band + over + 6);

    // ---- the frame: grid, axes, labels, the timer stop
    const frame = [
      g.width, this._chartH, aria, lang(this._hass), g.band, g.plotW, g.plotH,
      g.tMax, g.tAxis.ticks.join(","), g.fMax, g.fAxis.step, g.fAxis.ticks.join(","),
      g.wMax, `${g.wAxis.step}/${g.wAxis.ratio}`, g.tAxis.step,
      g.pAxis ? `${g.pAxis.top}/${g.pAxis.step}/${g.pAxis.ratio}` : "",
      brew.duration && brew.duration < g.tMax ? brew.duration : "",
      g.chartH, this._ticksAnimating ? performance.now() : "", g.off, g.tMin, g.pad.top,
    ].join("|");
    if (frame !== es.frame) {
      es.frame = frame;
      this._chartFrame(E.frame, g, E.marks, E.marksLow, (now) => this._espStop(E.frame, g, brew, now));
    }

    // ---- the lines: their data (and the geometry they sit in)
    const data = [
      frame, refId(pts), pts.length, brew.rev || 0, refId(press), press ? press.length : 0, lost,
      refId(brew.trend), brew.duration, refId(view), view ? view.power.length : 0, view ? view.targetT : "", view && view.observe ? 1 : 0,
    ].join("|");
    const base = gp.pad.top + gp.plotH;
    if (data !== es.data) {
      es.data = data;
      const f1 = (v) => v.toFixed(1);
      if (hasPts) {
        const line = (yFn, idx) => monotonePath(pts.map((p) => [gp.x(p[0]), yFn(p[idx])]));
        const flowPath = line(gp.yF, 2);
        put(E.area, "d", `${flowPath}L${f1(gp.x(last[0]))},${base}L${f1(gp.x(first[0]))},${base}Z`);
        put(E.weight, "d", line(gp.yW, 1));
        put(E.flow, "d", flowPath);
      }
      if (hasPress) {
        put(E.pressRect, "x", gp.pad.left);
        put(E.pressRect, "y", gp.pad.top);
        put(E.pressRect, "width", gp.plotW);
        put(E.pressRect, "height", gp.plotH);
        const pp = lost == null ? press : press.filter((p) => p[0] <= lost + 1e-6);
        put(E.press, "d", monotonePath(pp.map((p) => [gp.x(p[0]), gp.yP(p[1])])));
        if (pressDot) {
          const q = pp[pp.length - 1];
          put(E.pressDot, "cx", gp.x(q[0]));
          put(E.pressDot, "cy", gp.yP(q[1]));
        }
      }
      if (hasTrend) put(E.trend, "d", monotonePath(brew.trend.map((p) => [gp.x(p[0]), gp.yF(p[1])])));
      if (band) {
        const top = gp.pad.top + gp.plotH + BAND_GAP;
        const h = gp.band - BAND_GAP - 2;
        put(E.bandLine, "x1", gp.pad.left);
        put(E.bandLine, "x2", gp.pad.left + gp.plotW);
        put(E.bandLine, "y1", top + h);
        put(E.bandLine, "y2", top + h);
        const bo = Math.max(0, Math.min(1, gp.band / BAND_H)).toFixed(3);
        put(E.bandLine, "opacity", bo);
      }
      if (target) {
        const xt = gp.x(view.targetT);
        put(E.target, "x1", xt);
        put(E.target, "x2", xt);
        put(E.target, "y1", gp.pad.top);
        put(E.target, "y2", gp.pad.top + gp.plotH + (gp.band ? gp.band - 2 : 0));
      }
      if (pump) {
        const top = gp.pad.top + gp.plotH + BAND_GAP;
        const h = gp.band - BAND_GAP - 2;
        const yP = this._bandY(gp);
        // The step line runs to the newest point (a stored brew: to its timer stop).
        const steps = this._pumpSteps(view, brew, gp, hasPts ? last[0] : null);
        es.pumpSteps = steps;
        if (steps.length) {
          const d = steps
            .map((p, i) => `${i ? "L" : "M"}${gp.x(Math.max(gp.tMin, p[0])).toFixed(1)},${yP(p[1]).toFixed(1)}`)
            .join("");
          const x0 = gp.x(Math.max(gp.tMin, steps[0][0])).toFixed(1);
          const x1 = gp.x(Math.max(gp.tMin, steps[steps.length - 1][0])).toFixed(1);
          put(E.pumpArea, "d", `${d}L${x1},${(top + h).toFixed(1)}L${x0},${(top + h).toFixed(1)}Z`);
          put(E.pumpLine, "d", d);
        } else {
          put(E.pumpArea, "d", "");
          put(E.pumpLine, "d", "");
        }
        put(E.pumpLine, "stroke-dasharray", view.observe ? "3 3" : "none");
      }
    }

    // ---- the pump line follows the same shown end as the flow line (never
    // ahead of it, never back): a clip that stays on, and its "now" dot.
    if (brew.live && E.revealRect && E.pumpNodes && E.pumpNodes.length) {
      const endT = hasPts ? Math.min(brew.drawT == null ? last[0] : brew.drawT, last[0]) : 0;
      put(E.revealRect, "x", 0);
      put(E.revealRect, "y", 0);
      put(E.revealRect, "width", hasPts ? Math.max(0, gp.x(Math.max(gp.tMin, endT))) : 0);
      put(E.revealRect, "height", this._chartH);
      for (const n of E.pumpNodes) put(n, "clip-path", "url(#ca-reveal)");
      if (E.pumpDot) {
        // (A line that has ended - the timer stop - keeps its dot at its end.)
        const st = es.pumpSteps || [];
        const tDot = st.length ? Math.min(endT, st[st.length - 1][0]) : endT;
        const v = hasPts ? stepAt(st, tDot, gp.tMin) : null;
        if (v != null) {
          put(E.pumpDot, "cx", gp.x(Math.max(gp.tMin, tDot)));
          put(E.pumpDot, "cy", this._bandY(gp)(v));
          this._dotShown(E.pumpDot, true);
        } else this._dotShown(E.pumpDot, false);
      }
    }

    // ---- the phase marks: written when their markup changed (it follows the gliding scales)
    if (phaseMarks.length) {
      const parts = phaseMarkParts(gp, phaseMarks, undefined, true);
      if (es.phLinesHtml !== parts.lines) {
        es.phLinesHtml = parts.lines;
        E.phLines.innerHTML = parts.lines;
      }
      if (es.phNamesHtml !== parts.names) {
        es.phNamesHtml = parts.names;
        E.phNames.innerHTML = parts.names;
        fitPhaseNames(E.phNames);
      }
    }

    // ---- what moves at every frame: the shown end of the live line
    if (brew.live && hasPts) {
      const drawT = brew.drawT == null ? last[0] : brew.drawT;
      const revealing = drawT < last[0] - 1e-9;
      if (revealing) {
        const xr = gp.x(Math.max(gp.tMin, drawT));
        put(E.revealRect, "width", Math.max(0, xr));
        put(E.revealRect, "height", this._chartH);
        if (es.revealing !== true) for (const n of E.reveal) put(n, "clip-path", "url(#ca-reveal)");
      } else if (es.revealing !== false) {
        for (const n of E.reveal) dropAttr(n, "clip-path");
      }
      es.revealing = revealing;
      // The marker sits on the curve at its shown end (between the two points around it).
      let q = last;
      if (revealing) {
        let k = pts.length;
        while (k > 0 && pts[k - 1][0] > drawT) k--;
        if (k === 0) q = null;
        else if (k < pts.length) {
          const a = pts[k - 1];
          const b = pts[k];
          const r = (drawT - a[0]) / (b[0] - a[0] || 1);
          q = [drawT, a[1] + (b[1] - a[1]) * r, a[2] + (b[2] - a[2]) * r];
        }
      }
      if (q) {
        put(E.dot, "cx", gp.x(q[0]));
        put(E.dot, "cy", gp.yF(q[2]));
        this._dotShown(E.dot, true);
      } else this._dotShown(E.dot, false);
    }

    // The live pressure line is shown up to the same end as flow and weight
    // (a clip), its marker sits on it at that end.
    if (brew.live && hasPress) {
      const lastP = press[press.length - 1];
      const endT = brew.drawT == null || !hasPts ? Infinity : brew.drawT;
      const cut = endT < lastP[0] - 1e-9;
      // Beyond the newest closed value (not after a loss, not without a shown end)
      // the line holds that value up to the shown end; a short extra segment, so
      // the curve path is not rebuilt per frame.
      const hold = pressDot && hasPts && lost == null && brew.drawT != null && endT > lastP[0] + 1e-9;
      if (E.pressHold) {
        put(E.pressHold, "d", hold ? `M${gp.x(lastP[0]).toFixed(1)},${gp.yP(lastP[1]).toFixed(1)}L${gp.x(endT).toFixed(1)},${gp.yP(lastP[1]).toFixed(1)}` : "");
      }
      put(E.pressRect, "width", cut ? Math.min(gp.plotW, Math.max(0, gp.x(Math.max(gp.tMin, endT)) - gp.pad.left)) : gp.plotW);
      if (pressDot) {
        const pp = press;
        let k = pp.length;
        while (k > 0 && pp[k - 1][0] > endT) k--;
        let q = null;
        if (hold) q = [endT, lastP[1]];
        else if (k > 0) {
          q = pp[k - 1];
          if (k < pp.length) {
            const a = pp[k - 1];
            const b = pp[k];
            const r = (endT - a[0]) / (b[0] - a[0] || 1);
            q = [endT, a[1] + (b[1] - a[1]) * r];
          }
        }
        if (q && q[0] >= gp.tMin && q[1] <= gp.pAxis.top) {
          put(E.pressDot, "cx", gp.x(q[0]));
          put(E.pressDot, "cy", gp.yP(q[1]));
          this._dotShown(E.pressDot, true);
        } else this._dotShown(E.pressDot, false);
      }
    }

    // ---- the picked point of a stored brew
    const hover = this._hover && !brew.live ? this._hover : null;
    const hoverKey = hover ? `${frame}|${refId(hover)}|${data}` : "";
    if (hoverKey !== es.hoverKey) {
      es.hoverKey = hoverKey;
      E.hover.replaceChildren();
      if (hover) this._espHover(E.hover, gp, brew, hover, base);
    }
    // Motion: a scale or a tick still on its way: another frame.
    if (g.moving || this._ticksAnimating || this._cg) this._chartKick();
  }

  // Whether the espresso chart keeps the strip for the phase names: it has
  // marks, or will have. A live brew of a profile of two or more phases keeps it
  // from the start, so the plot does not move when a phase begins.
  _phaseStrip() {
    if (this._readyView()) return false;
    const l = this._live;
    if (!l) return this._phaseMarks().length > 0;
    if (!l.replay && l.phaseCount >= 2) return true;
    return phaseMarksOf(l.replay ? l.phaseSource : l.phases, false, l.phaseCount).length > 0;
  }

  // The phase marks of the espresso chart as drawn: a stored brew's all (its
  // throttle record's phases), a live or replayed run's begun ones; none in the
  // ready view and without a profile run (see phaseMarksOf).
  _phaseMarks() {
    if (this._readyView()) return [];
    const l = this._live;
    // (From the stop on - the drip window - nothing runs any more, whether or not the end entry has come.)
    if (l) {
      // A change shows with the curve that draws it: never ahead of the shown end of the line.
      const lim = l.drawT;
      const shown = lim == null || !Array.isArray(l.phases) ? l.phases : l.phases.filter((e) => !Array.isArray(e) || !(e[0] > lim + 1e-9));
      return phaseMarksOf(shown, l.phase !== "tail", l.phaseCount);
    }
    const summary = this._brews && this._brews[this._index];
    // (``profile_phase_count``: a shot stopped in its first phase names it too; absent for older brews.)
    return phaseMarksOf(summary && summary.throttle ? summary.throttle.phases : null, false, summary && summary.profile_phase_count);
  }

  _chartKick() {
    if (this._glideRaf) return;
    this._glideRaf = requestAnimationFrame(() => {
      this._glideRaf = 0;
      this._renderChart();
    });
  }

  // Motion of the chart's elements when its set of them changed (the SVG's
  // children were made anew; `prevE` holds the old ones, detached):
  // - a stored brew's replay: its curves stay below as a ghost
  //   (MOTION.GHOST), the replay draws over them;
  // - a replay ending: the stored curves rise from the ghost to full, then
  //   the replay's lines and markers fade out above them;
  // - otherwise an element that is new fades in (the smoothed flow line
  //   draws in from the left), one that is gone fades out.
  // What is left of the scales' glide (ms, as the animations' delays are given: before the slowing by MOTION.scale).
  _glideLeft() {
    const tw = this._geoTw;
    return tw ? Math.max(0, mt(MOTION.MOVE_MS) - (performance.now() - tw.t0)) / MOTION.scale : 0;
  }

  _chartArrive(es, prevE, prevMode, mode, ghostO, leaving = []) {
    const E = es.els;
    const svg = es.svg;
    const motion = !!prevE && this._motionOn();
    for (const n of leaving) {
      if (n.hasAttribute("data-marks")) svg.insertBefore(n, E.hover);
      else E.plot.appendChild(n);
    }
    const lineKeys = ["area", "weight", "flow", "press", "trend", "pumpArea", "pumpLine"];
    // An emptied chart (a visit whose detail had to load) is drawn while the plot's top may still glide open for the
    // names' strip: the marks wait for it, as on a loaded visit, or the curves would pass through the names. (Not on a
    // change of method: there every piece stands on its final scale.)
    const tw = this._geoTw;
    if (!prevE && !this._kindGlide && this._motionOn() && tw && this._geo.target.padT - tw.from.padT > 0.5) {
      const delay = this._glideLeft();
      for (const n of [E.phLines, E.phNames]) {
        if (n) n._mAnim = animateM(n, [{ opacity: 0 }, { opacity: 1 }], { duration: MOTION.ENTER_MS, delay, easing: MOTION.EASE_ENTER, fill: "backwards" });
      }
    }
    if (mode === "replay") {
      if (prevE && prevMode === "stored") {
        const g = svgEl("g", { "data-layer": "ghost" });
        const stop = prevE.frame && prevE.frame.querySelector('[data-role="timer-stop"]');
        if (stop) g.appendChild(stop);
        for (const k of lineKeys) {
          if (!prevE[k]) continue;
          prevE[k].removeAttribute("clip-path");
          g.appendChild(prevE[k]);
        }
        es.ghost = g;
        E.plot.insertBefore(g, E.plot.firstChild);
        dimGhost(g, motion, true);
      } else if (es.ghost) {
        E.plot.insertBefore(es.ghost, E.plot.firstChild);
      }
    } else if (prevMode === "replay" && prevE && motion) {
      // The replay's elements, still clipped where they were, above the new.
      const exit = svgEl("g", { "data-layer": "exit" });
      const defs = svgEl("defs");
      exit.appendChild(defs);
      const seq = (this._clipSeq = (this._clipSeq || 0) + 1);
      for (const [clipKey, id] of [["revealClip", "ca-reveal"], ["pressClip", "ca-pressure-clip"]]) {
        const c = prevE[clipKey];
        if (!c) continue;
        const nid = `${id}-x${seq}`;
        c.setAttribute("id", nid);
        defs.appendChild(c);
        for (const k of Object.keys(prevE)) {
          const n = prevE[k];
          if (n && n.getAttribute && n.getAttribute("clip-path") === `url(#${id})`) n.setAttribute("clip-path", `url(#${nid})`);
        }
      }
      for (const k of [...lineKeys, "pressHold"]) if (prevE[k]) exit.appendChild(prevE[k]);
      E.plot.appendChild(exit);
      // The "now" dots go at once.
      const dots = svgEl("g", { "data-layer": "out" });
      for (const k of ["pressDot", "dot", "pumpDot"]) if (prevE[k]) dots.appendChild(prevE[k]);
      E.plot.appendChild(dots);
      const ad = animateM(dots, [{ opacity: 1 }, { opacity: 0 }], { duration: MOTION.EXIT_MS, easing: MOTION.EASE_EXIT, fill: "forwards" });
      if (ad) ad.onfinish = () => dots.remove();
      else dots.remove();
      replayEnd(E.plot, lineKeys.map((k) => E[k]).filter(Boolean), exit, ghostO != null ? ghostO : MOTION.GHOST, this._glideLeft());
      es.ghost = null;
      this._phaseFade(es, prevE, leaving);
      return;
    }
    if (mode !== "replay") es.ghost = null;
    if (!motion) return;
    // Gone: fades out where it was (dots, the pressure hold, a marker ...).
    const skip = new Set(["frame", "hover", "reveal", "pumpNodes", "revealClip", "revealRect", "pressClip", "pressRect", "plot", "plotClip", "plotRect"]);
    let out = null;
    for (const k of Object.keys(prevE)) {
      if (skip.has(k) || E[k] || !prevE[k] || (mode === "replay" && prevMode === "stored" && lineKeys.includes(k))) continue;
      if (k === "phLines" || k === "phNames") {
        this._marksLeave(es, prevE[k], k);
        continue;
      }
      if (!out) {
        out = svgEl("g", { "data-layer": "out" });
        E.plot.appendChild(out);
      }
      prevE[k].setAttribute("data-k", k);
      out.appendChild(prevE[k]);
    }
    if (out) {
      const g = out;
      const a = animateM(g, [{ opacity: 1 }, { opacity: 0 }], { duration: MOTION.EXIT_MS, easing: MOTION.EASE_EXIT, fill: "forwards" });
      if (a) a.onfinish = () => g.remove();
      else g.remove();
    }
    // New: fades in; the smoothed flow line draws in from the left. Made
    // again while it still came in: it goes on from where it was.
    // While the scales still glide (a view cancelled half-way, for example)
    // the new curves wait for the glide to end: never a curve at a scale it
    // does not keep.
    const glideLeft = this._glideLeft();
    // A curve that was leaving and comes back (a cancel) takes over from what is on screen: it rises
    // from its opacity (not while the scales still glide: it then waits, see above).
    const takeover = (k) => {
      if (glideLeft > 0) return null;
      for (const n of leaving) {
        const old = n.querySelector(`:scope > [data-k="${k}"]`);
        if (!old) continue;
        const o = (parseFloat(getComputedStyle(old).opacity) || 0) * (parseFloat(getComputedStyle(n).opacity) || 0);
        old.remove();
        return o;
      }
      return null;
    };
    for (const k of Object.keys(E)) {
      if (skip.has(k) || !E[k] || typeof E[k].animate !== "function") continue;
      if (prevE[k]) {
        const a = prevE[k]._mAnim;
        if (a && a.playState === "running" && a.effect) {
          const b = E[k].animate(a.effect.getKeyframes(), a.effect.getTiming());
          b.currentTime = a.currentTime;
          E[k]._mAnim = b;
        }
        continue;
      }
      if (k === "trend") {
        E[k]._mAnim = animateM(E[k], [{ clipPath: "inset(0 100% 0 0)", opacity: 0 }, { clipPath: "inset(0 0% 0 0)", opacity: 1 }], {
          duration: MOTION.MOVE_MS,
          delay: MOTION.EXIT_MS * MOTION.ENTER_AFTER_EXIT + glideLeft,
          easing: MOTION.EASE_ENTER,
          fill: "backwards",
        });
      } else if (k === "dot" || k === "pumpDot" || k === "pressDot") {
        E[k]._mShown = false; // fades in when it is first shown (_dotShown)
      } else {
        const o0 = takeover(k);
        E[k]._mAnim = animateM(E[k], [{ opacity: o0 != null ? o0 : 0 }, { opacity: 1 }], { duration: MOTION.ENTER_MS, delay: glideLeft, easing: MOTION.EASE_ENTER, fill: "backwards" });
      }
    }
  }

  // A group for phase marks that leave: beside the plot's clipped group, under the picked point.
  _marksOut(es) {
    const out = svgEl("g", { "data-layer": "out", "data-marks": "1" });
    es.svg.insertBefore(out, es.els.hover);
    return out;
  }

  // Marks (the lines' or the names' group, ``key``) that go fade out where they were.
  _marksLeave(es, node, key) {
    // (A swipe puts the other brew's chart in place at once: its curves stand where the marks were, and the old picture
    // slides out beside it.)
    if (this._inSwipe) return;
    const out = this._marksOut(es);
    node.setAttribute("data-k", key);
    out.appendChild(node);
    const a = animateM(out, [{ opacity: 1 }, { opacity: 0 }], { duration: MOTION.EXIT_MS, easing: MOTION.EASE_EXIT, fill: "forwards" });
    if (a) a.onfinish = () => out.remove();
    else out.remove();
  }

  // The phase marks when a replay ends (the branch of _chartArrive that returns early): marks that
  // come fade in (from where a leaving copy of them stood), marks that go fade out.
  _phaseFade(es, prevE, leaving) {
    const E = es.els;
    // The running phase's dot goes with the run (the replay ends at the stop, while the phase still runs): it fades.
    const dot = prevE.phNames && prevE.phNames.querySelector('[data-role="phase-dot"]');
    // (A stored view has no running phase.)
    if (dot && this._replayDone) {
      const out = this._marksOut(es);
      out.appendChild(dot);
      const a = animateM(out, [{ opacity: 1 }, { opacity: 0 }], { duration: MOTION.EXIT_MS, easing: MOTION.EASE_EXIT, fill: "forwards" });
      if (a) a.onfinish = () => out.remove();
      else out.remove();
    }
    for (const k of ["phLines", "phNames"]) {
      if (E[k] && prevE[k]) {
        // (Marks that were still coming in go on from where they were.)
        const a = prevE[k]._mAnim;
        if (a && a.playState === "running" && a.effect) {
          const b = E[k].animate(a.effect.getKeyframes(), a.effect.getTiming());
          b.currentTime = a.currentTime;
          E[k]._mAnim = b;
        }
      } else if (E[k] && !prevE[k]) {
        let o0 = 0;
        for (const n of leaving) {
          const old = n.querySelector(`:scope > [data-k="${k}"]`);
          if (!old) continue;
          o0 = (parseFloat(getComputedStyle(old).opacity) || 0) * (parseFloat(getComputedStyle(n).opacity) || 0);
          old.remove();
          break;
        }
        E[k]._mAnim = animateM(E[k], [{ opacity: o0 }, { opacity: 1 }], { duration: MOTION.ENTER_MS, easing: MOTION.EASE_ENTER, fill: "backwards" });
      } else if (!E[k] && prevE[k]) this._marksLeave(es, prevE[k], k);
    }
  }

  // A "now" dot shown or hidden by the frame loop: it fades in the first
  // time it shows on a chart that was already there.
  _dotShown(node, on) {
    setAttr(node, "display", on ? "inline" : "none");
    if (on && node._mShown === false) {
      node._mShown = true;
      if (this._motionOn()) node._mAnim = animateM(node, [{ opacity: 0 }, { opacity: 1 }], { duration: MOTION.ENTER_MS, easing: MOTION.EASE_ENTER });
    }
  }

  // The ticks of one axis (`kind`) as drawn: [{v, o}] - a tick that comes
  // fades in, one that goes fades out (where its value now lies). Without
  // motion, and on a new chart or another brew, all at once.
  _ticksShown(kind, wanted, now) {
    const all = this._tickSt || (this._tickSt = {});
    const dur = (dir) => Math.max(1, mt(reducedMotion() ? MOTION.REDUCED_MS : dir > 0 ? MOTION.ENTER_MS : MOTION.EXIT_MS));
    if (!this._motionOn() || this._tickReset) {
      all[kind] = new Map(wanted.map((v) => [v, { dir: 1, t0: -Infinity, o0: 1 }]));
      return wanted.map((v) => ({ v, o: 1 }));
    }
    const m = all[kind] || (all[kind] = new Map());
    const cur = (st) => Math.max(0, Math.min(1, st.o0 + (st.dir * (now - st.t0)) / dur(st.dir)));
    // What is drawn (a tick coming in is eased, one going is linear): a tick that turns round
    // continues from that, not from its progress.
    const drawn = (st) => (st.dir > 0 ? EASE_ENTER_FN(cur(st)) : cur(st));
    const progressOf = (o) => {
      let lo = 0;
      let hi = 1;
      for (let i = 0; i < 24; i++) {
        const mid = (lo + hi) / 2;
        if (EASE_ENTER_FN(mid) < o) lo = mid;
        else hi = mid;
      }
      return (lo + hi) / 2;
    };
    const want = new Set(wanted);
    // While the scales glide to another view's, new ticks come in late (the
    // old ones go at once): never two sets of labels at full strength.
    const late = this._geoTw && !reducedMotion() ? mt(MOTION.MOVE_MS) * 0.45 : 0;
    for (const v of wanted) {
      const st = m.get(v);
      if (!st) m.set(v, { dir: 1, t0: now + late, o0: 0 });
      else if (st.dir < 0) m.set(v, { dir: 1, t0: now, o0: progressOf(cur(st)) });
    }
    for (const [v, st] of m) if (!want.has(v) && st.dir > 0) m.set(v, { dir: -1, t0: now, o0: drawn(st) });
    const out = [];
    for (const [v, st] of m) {
      const o = cur(st);
      if (st.dir < 0 && o <= 0) {
        m.delete(v);
        continue;
      }
      if (o < 1 || st.dir < 0) this._ticksAnimating = true; // (a tick that just started to go is still at 1)
      out.push({ v, o: st.dir > 0 ? EASE_ENTER_FN(o) : o });
    }
    return out;
  }

  // The grid, the axes' labels and the time ticks of a chart (the shared
  // frame, axesFrameItems) into `frame`, the time ticks into `marks` (and
  // `marksLow`). Motion: every tick and label comes and goes with a fade
  // (_ticksShown); positions follow the gliding scales. `extra(now, op)`
  // draws what only that chart has (the espresso timer stop).
  _chartFrame(frame, g, marks, marksLow, extra) {
    frame.replaceChildren();
    if (marks) marks.replaceChildren();
    if (marksLow) marksLow.replaceChildren();
    const now = performance.now();
    this._ticksAnimating = false;
    const op = (el, o) => {
      if (o < 0.999) el.setAttribute("opacity", o.toFixed(3));
      return el;
    };
    const want = axesWanted(g);
    const shown = {};
    for (const k of ["f", "w", "p", "t"]) shown[k] = this._ticksShown(k, want[k], now);
    const layers = { frame, marks: marks || frame, marksLow };
    for (const it of axesFrameItems(g, (v, d) => this._fmt(v, d), shown)) {
      const to = layers[it.layer];
      if (!to) continue;
      const el = svgEl(it.tag, it.attrs);
      if (it.tag === "text") el.textContent = it.text;
      to.appendChild(op(el, it.o));
    }
    if (extra) extra(now, op);
    this._tickReset = false;
  }

  // The espresso chart's timer stop marker (the rest is the capture tail).
  _espStop(frame, g, brew, now) {
    const stops = this._ticksShown("stop", brew.duration && brew.duration < g.tMax ? [brew.duration] : [], now);
    for (const { v: d, o } of stops) {
      const xs = g.x(d);
      frame.appendChild(
        svgEl("line", {
          x1: xs,
          x2: xs,
          y1: g.pad.top,
          y2: g.pad.top + g.plotH,
          stroke: "var(--secondary-text-color)",
          "stroke-width": 1,
          "stroke-dasharray": "2 3",
          opacity: (0.6 * o).toFixed(3),
          "data-role": "timer-stop",
        })
      );
    }
  }

  // The picked point of a stored brew: line, flow, weight, trend, pressure
  // and pump markers.
  _espHover(layer, g, brew, hover, base) {
    const [t, w, f] = hover;
    const xh = g.x(t);
    layer.appendChild(
      svgEl("line", { x1: xh, x2: xh, y1: g.pad.top, y2: base, stroke: "var(--primary-text-color)", "stroke-width": 1, opacity: 0.35 })
    );
    layer.appendChild(
      svgEl("circle", {
        cx: xh,
        cy: g.yF(f),
        r: 4,
        fill: "var(--primary-color)",
        stroke: "var(--card-background-color, var(--ha-card-background))",
        "stroke-width": 2,
      })
    );
    layer.appendChild(svgEl("circle", { cx: xh, cy: g.yW(w), r: 3, fill: "var(--secondary-text-color)" }));
    const tp = trendAt(brew.trend, t);
    if (tp) layer.appendChild(svgEl("circle", { cx: xh, cy: g.yF(tp[1]), r: 3, fill: "var(--primary-color)" }));
    const hp = g.pAxis ? brewPressureAt(brew, t) : null;
    if (hp != null && hp <= g.pAxis.top) {
      layer.appendChild(svgEl("circle", { cx: xh, cy: g.yP(hp), r: 3, fill: PRESSURE_COLOR, "data-role": "pressure-hover" }));
    }
    const pump = this._pumpAt(t);
    if (pump != null) {
      layer.appendChild(
        svgEl("circle", { cx: xh, cy: this._bandY(g)(pump), r: 3, fill: PUMP_COLOR, "data-role": "pump-hover" })
      );
    }
  }

  // y of a pump power (0-100 %) in the band.
  _bandY(g) {
    const top = g.pad.top + g.plotH + BAND_GAP;
    const h = g.band - BAND_GAP - 2;
    return (d) => top + h - (Math.max(0, Math.min(100, d)) / 100) * h;
  }

  _onPointer(ev) {
    if (this._live || this._readyView() || this._pourChartSpec()) return;
    const brew = this._chartBrew();
    if (!brew || !(brew.profile || []).length) return;
    const g = this._geometry(brew);
    const rect = this._chartBox.getBoundingClientRect();
    const t = g.tMin + ((ev.clientX - rect.left - PAD.left) / g.plotW) * (g.tMax - g.tMin);
    // (A sample left out before the axis start is not read.)
    const read = g.pts.filter((p) => p[0] >= g.tMin - 1e-9);
    let best = read[0];
    for (const p of read) {
      if (Math.abs(p[0] - t) < Math.abs(best[0] - t)) best = p;
    }
    if (this._hover === best) return;
    this._hover = best;
    this._renderChart();
    this._renderLegend();
  }
}

// ---- the rating of one brew (the card's popover and the panel) --------------

// Unsaved input per brew id, kept until the backend has it: it outlives the
// element (a popover closed by a starting brew, a failed save).
const RATING_DRAFTS = new Map();
const ratingDraft = (id) => {
  let d = RATING_DRAFTS.get(id);
  if (!d) RATING_DRAFTS.set(id, (d = { pending: {}, note: null, error: null }));
  return d;
};

const RATING_STYLE = `
  :host { display: flex; flex-direction: column; gap: 10px; container-type: inline-size; color: var(--primary-text-color); font-variant-numeric: tabular-nums; font-size: 0.95rem; }
  button { font: inherit; color: inherit; cursor: pointer; background: none; border: 0; padding: 0; margin: 0; }
  button:focus-visible, textarea:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  button:disabled { cursor: default; opacity: 0.45; }
  h3 { margin: 0; font-size: 0.9rem; font-weight: 500; color: var(--secondary-text-color); }
  .hidden { display: none !important; }
  .head { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
  .head b { font-weight: 600; }
  .word { color: var(--secondary-text-color); font-size: 0.85rem; }
  .nums { display: grid; grid-template-columns: repeat(9, minmax(0, 1fr)); gap: 4px; }
  .num, .opt, .sn i { border: 1px solid color-mix(in srgb, var(--primary-text-color) 24%, transparent); }
  .num { height: 44px; border-radius: 10px; font-size: 1rem; }
  :host([variant="panel"]) .num { height: 48px; }
  .num[aria-pressed="true"], .sn[aria-pressed="true"] i { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, var(--card-background-color)); font-weight: 600; }
  .tst { display: grid; grid-template-columns: repeat(5, minmax(0, auto)); gap: 4px; }
  .opt { min-height: 44px; min-width: 0; padding: 0 4px; border-radius: 999px; font-size: 0.9rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .opt[aria-pressed="true"] { background: color-mix(in srgb, var(--primary-color) 18%, transparent); border-color: var(--primary-color); font-weight: 600; }
  .row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0 12px; }
  .tog { min-height: 44px; color: var(--primary-color); font-size: 0.9rem; }
  .more { display: flex; flex-direction: column; gap: 6px; }
  .snh { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 0 8px; }
  .snh span, .ends { font-size: 0.75rem; color: var(--secondary-text-color); }
  .snh span { display: none; }
  .ends { display: flex; justify-content: space-between; margin: 0 0 -4px 122px; }
  .snr { display: flex; align-items: center; gap: 10px; border-bottom: 1px solid var(--divider-color); }
  .snr > span { width: 112px; flex: none; }
  .snr > div { display: flex; flex: 1; min-width: 0; }
  .sn { flex: 1; min-width: 0; height: 44px; padding: 0 1px; display: flex; align-items: center; }
  .sn i { flex: 1; height: 30px; line-height: 28px; border-radius: 8px; font-style: normal; font-size: 0.85rem; text-align: center; }
  textarea { box-sizing: border-box; width: 100%; min-height: 72px; padding: 10px 12px; border-radius: 8px; resize: vertical; font: inherit; font-size: 16px; color: inherit; background: transparent; border: 1px solid color-mix(in srgb, var(--primary-text-color) 24%, transparent); }
  .error { display: flex; flex-wrap: wrap; align-items: center; gap: 0 12px; color: var(--error-color); font-size: 0.85rem; }
  .retry { min-height: 44px; color: var(--primary-color); font-weight: 500; }
  @container (max-width: 420px) {
    .nums { grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 6px; }
    .snr { display: block; padding-top: 5px; }
    .snr > span { display: block; width: auto; }
    .sn { height: 38px; }
    .snh span { display: inline; }
    .ends { display: none; }
    .opt { font-size: 0.85rem; }
  }`;

class CoffeeAssistantRating extends HTMLElement {
  static get observedAttributes() {
    return ["open", "variant"];
  }

  // Whether the brew has input that could not be saved.
  static failed(id) {
    return !!RATING_DRAFTS.get(id)?.error;
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._brew = null;
    this._target = {};
    this._built = false;
    this._lang = null;
  }

  set hass(hass) {
    this._hass = hass;
    if (this._built && lang(hass) !== this._lang) this._build();
    else if (!this._built) this._build();
  }

  get hass() {
    return this._hass;
  }

  set target(target) {
    this._target = target || {};
  }

  get target() {
    return this._target;
  }

  set brew(brew) {
    // Another brew: what was typed belongs to the old one.
    if (this._brew && (!brew || brew.id !== this._brew.id)) this.flush();
    this._brew = brew ? { id: brew.id, rating: brew.rating || null } : null;
    if (this._built) this._render();
    else this._build();
  }

  get brew() {
    return this._brew;
  }

  // The rating as shown: saved, with the unsaved input on top.
  get rating() {
    if (!this._brew) return null;
    const d = RATING_DRAFTS.get(this._brew.id);
    return { ...(this._brew.rating || {}), ...(d ? d.pending : {}) };
  }

  set open(on) {
    this.toggleAttribute("open", !!on);
  }

  get open() {
    return this.hasAttribute("open");
  }

  set variant(v) {
    this.setAttribute("variant", v);
  }

  get variant() {
    return this.getAttribute("variant") || "panel";
  }

  attributeChangedCallback() {
    if (this._built) this._render();
  }

  connectedCallback() {
    this._build();
  }

  disconnectedCallback() {
    this.flush();
  }

  focusFirst() {
    this.shadowRoot.querySelector(".num")?.focus({ preventScroll: true });
  }

  focusLast(after) {
    if (after) after.focus();
    else this.shadowRoot.querySelector(".tog")?.focus();
  }

  // Saves a started note.
  flush() {
    const id = this._brew && this._brew.id;
    const d = id != null && RATING_DRAFTS.get(id);
    if (!d || d.note == null) return Promise.resolve();
    const note = d.note;
    d.note = null;
    if (note === (d.pending.note !== undefined ? d.pending.note : this._brew.rating?.note) || (!note && !this._brew.rating?.note && d.pending.note === undefined)) return Promise.resolve();
    d.pending.note = note || null;
    return this._send();
  }

  _set(patch) {
    if (!this._brew) return;
    Object.assign(ratingDraft(this._brew.id).pending, patch);
    this._send();
  }

  // All unsaved fields; each stays until the backend has taken exactly it.
  async _send() {
    const brew = this._brew;
    const d = brew && RATING_DRAFTS.get(brew.id);
    if (!d || !this._hass || !Object.keys(d.pending).length) return;
    const sent = { ...d.pending };
    d.error = null;
    this._render();
    this._changed();
    try {
      const res = await updateBrew(this._hass, brew.id, { rating: sent }, this._target);
      for (const [key, value] of Object.entries(sent)) if (d.pending[key] === value) delete d.pending[key];
      const rating = res && res.row ? res.row.rating : { ...(brew.rating || {}), ...sent };
      if (this._brew && this._brew.id === brew.id) this._brew.rating = rating;
      this._event("coffee-rating-saved", { brew_id: brew.id, row: res && res.row });
    } catch (err) {
      // A lost connection rejects with code 3, bare or with an English message of HA.
      const code = typeof err === "number" ? err : err?.error?.code;
      d.error = (code !== 3 && (err?.message || err?.error?.message)) || textOf(this._hass, "rating_offline");
      this._event("coffee-rating-error", { brew_id: brew.id, error: d.error });
    }
    if (!d.error && d.note == null && !Object.keys(d.pending).length && RATING_DRAFTS.get(brew.id) === d) RATING_DRAFTS.delete(brew.id);
    this._render();
    this._changed();
  }

  _changed() {
    this._event("coffee-rating-changed", { brew_id: this._brew?.id });
  }

  _event(name, detail) {
    this.dispatchEvent(new CustomEvent(name, { detail, bubbles: true, composed: true }));
  }

  _build() {
    if (!this._hass) return;
    this._built = true;
    this._lang = lang(this._hass);
    const t = (k) => escapeHtml(textOf(this._hass, k));
    const nine = [1, 2, 3, 4, 5, 6, 7, 8, 9];
    this.shadowRoot.innerHTML = `<style>${RATING_STYLE}</style>
      <div class="head"><b class="title">${t("rating")}</b><span class="word" aria-live="polite"></span></div>
      <div class="nums" role="group" aria-label="${t("rating_scale")}">${nine.map((n) => `<button type="button" class="num" data-v="${n}">${n}</button>`).join("")}</div>
      <div class="taste"><h3 class="taste-h">${t("taste_heading")}</h3><div class="tst" role="group" aria-label="${t("taste_group")}">${RATING_TASTES.map((k) => `<button type="button" class="opt" data-taste="${k}">${t(`taste_${k}`)}</button>`).join("")}</div></div>
      <div class="row"><button type="button" class="tog"></button><slot name="aside"></slot></div>
      <div class="more">
        <h3 class="snh">${t("sub_title")}<span>${t("sub_scale")}</span></h3>
        <div class="ends" aria-hidden="true"><span>${t("sub_low")}</span><span>${t("sub_high")}</span></div>
        ${RATING_SUBS.map((k) => `<div class="snr" role="group" aria-label="${escapeHtml(textOf(this._hass, "sub_aria").replace("{l}", textOf(this._hass, `sub_${k}`)))}" data-sub="${k}"><span>${t(`sub_${k}`)}</span><div>${nine.map((n) => `<button type="button" class="sn" data-v="${n}"><i>${n}</i></button>`).join("")}</div></div>`).join("")}
        <label><h3>${t("note")}</h3><textarea maxlength="${RATING_NOTE_MAX}"></textarea></label>
      </div>
      <div class="error hidden" role="alert"><span class="error-text"></span><button type="button" class="retry">${t("rating_retry")}</button></div>`;
    const root = this.shadowRoot;
    root.querySelector(".nums").addEventListener("click", (ev) => {
      const b = ev.target.closest(".num");
      if (!b) return;
      const n = Number(b.dataset.v);
      this._set({ overall: this.rating?.overall === n ? null : n });
    });
    root.querySelector(".tst").addEventListener("click", (ev) => {
      const b = ev.target.closest(".opt");
      if (!b) return;
      const now = this.rating?.tastes || [];
      const k = b.dataset.taste;
      if (!now.includes(k) && now.length > 1) return;
      this._set({ tastes: now.includes(k) ? now.filter((x) => x !== k) : [...now, k] });
    });
    root.querySelector(".more").addEventListener("click", (ev) => {
      const b = ev.target.closest(".sn");
      if (!b) return;
      const key = b.closest(".snr").dataset.sub;
      const n = Number(b.dataset.v);
      this._set({ [key]: this.rating?.[key] === n ? null : n });
    });
    root.querySelector(".tog").addEventListener("click", () => {
      this.open = !this.open;
    });
    root.querySelector(".retry").addEventListener("click", () => this._send());
    const note = root.querySelector("textarea");
    note.addEventListener("input", () => {
      if (this._brew) ratingDraft(this._brew.id).note = note.value;
    });
    note.addEventListener("change", () => this.flush());
    note.addEventListener("blur", () => this.flush());
    this._render();
  }

  _render() {
    if (!this._built) return;
    const root = this.shadowRoot;
    const r = this.rating || {};
    const d = this._brew ? RATING_DRAFTS.get(this._brew.id) : null;
    const tastes = r.tastes || [];
    const word = r.overall ? textOf(this._hass, `rating_word_${r.overall}`) : textOf(this._hass, tastes.length ? "rating_no_score" : "rating_unrated");
    root.querySelector(".word").textContent = word;
    root.querySelector(".taste-h").classList.toggle("hidden", this.variant === "popover");
    for (const b of root.querySelectorAll(".num")) b.setAttribute("aria-pressed", String(Number(b.dataset.v) === r.overall));
    for (const b of root.querySelectorAll(".opt")) {
      const on = tastes.includes(b.dataset.taste);
      b.setAttribute("aria-pressed", String(on));
      b.disabled = !on && tastes.length > 1;
    }
    const tog = root.querySelector(".tog");
    tog.textContent = textOf(this._hass, this.open ? "sub_hide" : "sub_show");
    tog.setAttribute("aria-expanded", String(this.open));
    root.querySelector(".more").classList.toggle("hidden", !this.open);
    for (const row of root.querySelectorAll(".snr")) {
      for (const b of row.querySelectorAll(".sn")) b.setAttribute("aria-pressed", String(Number(b.dataset.v) === r[row.dataset.sub]));
    }
    // Never over what is being typed.
    const note = root.querySelector("textarea");
    const text = d && d.note != null ? d.note : r.note || "";
    if (note.value !== text) note.value = text;
    const error = root.querySelector(".error");
    error.classList.toggle("hidden", !(d && d.error));
    root.querySelector(".error-text").textContent = d && d.error ? textOf(this._hass, "rating_error").replace("{e}", d.error) : "";
  }
}

// ---- one stored brew with the card's look (the panel's detail) --------------

const VIEW_STYLE = `
  ha-card { padding: 0; background: none; border: 0; box-shadow: none; }
  .head-row, .whenl, .confirm, .backdrop, .ratepop { display: none !important; }
  /* A sub-line may carry more here (target, median): it wraps in its tile. */
  .stat-note { white-space: normal; overflow: visible; text-overflow: clip; overflow-wrap: anywhere; }
  /* The detail line wraps as far as it needs: here nothing has to keep the card's height. */
  .detail, .detail.p3 { flex-wrap: wrap; height: auto; overflow: visible; white-space: normal; }
  .detail-lead, .detail-metrics { flex-wrap: wrap; min-width: 0; max-width: 100%; overflow: visible; }
  .detail-lead .brew-bean, .detail .brew-profile { overflow: visible; white-space: normal; overflow-wrap: anywhere; }
  /* A pour-over brew: the guidance tiles of its replay come in two rows on the card. Here they stand in one row, and
     the stored tiles keep the same room (the replay's tiles are a little taller), so a replay moves nothing below. */
  ha-card .stats.live:not(.pv) .stat.big .value { font-size: 1.35rem; font-size: clamp(1.05rem, 7.5cqw, 1.35rem); font-weight: 400; line-height: inherit; }
  ha-card .stats.live:not(.pv) .stat.big .unit { font-size: 0.85rem; }
  ha-card .stats.pourover { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; height: 3.75rem; align-content: start; }
  ha-card .stats.pourover.live .stat.big .value { font-size: clamp(1.1rem, 6cqw, 1.6rem); }
  ha-card .stats.pourover.live .stat.big .value.pv-hot { margin-left: 0; padding: 0 4px; }
  /* The small guidance lines (bar, on plan, to go) are the card's: without them the stored tiles keep little
     room free. display: none takes them from screen readers too. */
  ha-card .stats.pourover :is(.pv-bar, .pv-plan, .pv-note1) { display: none; }
  @container (max-width: 440px) {
    ha-card .stats.pourover { height: 5.25rem; }
    ha-card .stats.pourover .stat-note { line-height: 1.2; }
    ha-card .stats.pourover .stat .label { white-space: normal; overflow-wrap: anywhere; letter-spacing: 0; line-height: 1.2; min-height: 2.4em; }
  }`;

const NOTE_KEYS = ["dose", "yield", "ratio", "time", "pressure"]; // the tiles in their order

// Whether two brews draw the same: id and everything a replay plays.
function sameCurves(a, b) {
  if (!a || !b) return false;
  const key = (x) => {
    const th = x.throttle || {};
    return JSON.stringify([x.id, x.method, x.duration, x.relay_offset, x.profile, x.pressure, x.pressure_lost, th.power, th.power_measured, th.phases, x.pours]);
  };
  return a === b || key(a) === key(b);
}

class CoffeeAssistantBrewView extends CoffeeAssistantBrewCard {
  constructor() {
    super();
    this._viewBrew = null;
    this._notes = {};
    this._layoutSent = null;
    this._hoverSent = null;
    this._hoverQueued = false;
    this._target = null; // {entry_id}: the station whose real brews end a replay
    this._brewWatch = null; // its live subscription, while a replay runs
    this._replaySent = { replaying: false, t: null };
    this._replayQueued = false;
    this.setConfig({});
  }

  // No websocket, no navigation: the brew is handed in.
  _subscribe() {}
  _load() {}
  _syncBrewSwitch() {}
  _rateable() {
    return null;
  }

  _build() {
    if (this._built) return;
    super._build();
    const style = document.createElement("style");
    style.textContent = VIEW_STYLE;
    this.shadowRoot.appendChild(style);
  }

  set config(config) {
    this.setConfig(config || {});
  }

  get config() {
    return this._config;
  }

  set hass(hass) {
    const first = !this._hass;
    super.hass = hass;
    if (first && this._viewBrew) this._show();
  }

  get hass() {
    return this._hass;
  }

  set brew(raw) {
    const brew = readableCurves(raw);
    // (The same brew again - rated, excluded, learned - neither ends nor restarts a replay.)
    if (this.replaying && !(brew && sameCurves(this._viewBrew, brew))) this.stopReplay();
    this._viewBrew = brew || null;
    this._show();
  }

  get brew() {
    return this._viewBrew;
  }

  set maxPressure(max) {
    this._pressureMax = Number(max) > 0 ? Number(max) : null;
    this._show();
  }

  get maxPressure() {
    return this._pressureMax ?? null;
  }

  set notes(notes) {
    this._notes = notes || {};
    this._show();
  }

  get notes() {
    return this._notes;
  }

  // The chart as drawn; times on the shown clock (0 = pump start with a pump
  // offset, else timer start). ``offset``: shown time = stored time + offset.
  get geometry() {
    return this._layoutSent ? { ...this._layoutSent } : null;
  }

  connectedCallback() {
    super.connectedCallback();
    this._show();
  }

  // ---- replay of the shown brew: the card's own, started from outside.
  // ``coffee-brew-view-replay`` {replaying, t}: at the start, as its time
  // goes on (at most once per frame) and at the end (t null).

  set target(target) {
    this._target = target && (target.entry_id || target.device_id) ? scaleOf(target) : null;
  }

  get target() {
    return this._target;
  }

  // There is a curve to play.
  get replayable() {
    const b = this._viewBrew;
    return !!(b && Array.isArray(b.profile) && b.profile.length);
  }

  get replaying() {
    return !!((this._live && this._live.replay) || this._preplay);
  }

  // Where the replay is, s on the shown clock (the drawn end of the lines); null without one.
  get replayTime() {
    if (this._preplay) return this._preplay.p ? this._preplay.p.elapsed : 0;
    const l = this._live;
    if (!l || !l.replay) return null;
    return (l.drawT || 0) + this._clockOff();
  }

  startReplay() {
    if (this.replaying || !this.replayable || !this.isConnected || !this._hass || !this._built) return false;
    this._holdHeight();
    this._toggleReplay();
    if (!this.replaying) {
      this._releaseHeight();
      return false;
    }
    this._watchBrews();
    this._queueReplay();
    return true;
  }

  stopReplay() {
    if (this.replaying) this._toggleReplay();
  }

  // Every way a replay ends goes through one of these two.
  _setLive(live) {
    const was = this.replaying;
    super._setLive(live);
    if (was && !this.replaying) this._replayOver();
  }

  _endPourReplay() {
    const was = this.replaying;
    super._endPourReplay();
    if (was && !this.replaying) this._replayOver();
  }

  _replayOver() {
    this._unwatchBrews();
    this._releaseHeight();
    this._queueReplay();
  }

  _queueReplay() {
    if (this._replayQueued) return;
    this._replayQueued = true;
    requestAnimationFrame(() => {
      this._replayQueued = false;
      const next = { replaying: this.replaying, t: this.replayTime };
      const was = this._replaySent;
      if (next.replaying === was.replaying && next.t === was.t) return;
      this._replaySent = next;
      this.dispatchEvent(new CustomEvent("coffee-brew-view-replay", { detail: { ...next }, bubbles: true, composed: true }));
    });
  }

  // A real brew or pour-over that starts ends the replay. What runs already
  // when the subscription begins does not count: the espresso snapshot comes up
  // to ``live_ready``, the pour-over's right after it, so its first message
  // only tells what is going on and a start is a change from there on. (A
  // station that can start one has a recipe chosen and therefore sends it.)
  _watchBrews() {
    const conn = this._hass.connection;
    if (!this._target || !conn || typeof conn.subscribeMessage !== "function") return;
    let snapshot = true;
    let pouring = null; // null: no live_pour yet
    const watch = conn.subscribeMessage(
      (msg) => {
        if (this._brewWatch !== watch || !msg) return;
        if (msg.type === "live_ready") snapshot = false;
        else if (msg.type === "live_idle") {
          snapshot = true;
          pouring = null;
        } else if (msg.type === "live_pour") {
          const on = msg.phase === "running" || msg.countdown === true;
          const starts = !snapshot && on && pouring === false;
          pouring = on;
          if (starts) this.stopReplay();
        } else if (!snapshot && msg.type === "live_start") this.stopReplay();
      },
      { type: `${DOMAIN}/subscribe_live`, ...this._target }
    );
    this._brewWatch = watch;
    Promise.resolve(watch).catch(() => {});
  }

  _unwatchBrews() {
    const watch = this._brewWatch;
    this._brewWatch = null;
    if (watch) Promise.resolve(watch).then((unsub) => typeof unsub === "function" && unsub(), () => {});
  }

  // The replay shows less than the stored brew (no metrics, no sub-lines):
  // each block keeps the room it had, so the page below does not move.
  _holdHeight() {
    this._held = [this._els.detail, this._els.stats, this._els.legend].map((el) => [el, el.getBoundingClientRect().height]);
    this._heldWidth = this._width;
    // (``height``, not ``min-height``: the card sets the legend's min-height itself.)
    for (const [el, h] of this._held) el.style.height = `${h}px`;
  }

  _releaseHeight() {
    for (const [el] of this._held || []) el.style.height = "";
    this._held = null;
  }

  // Drawn (no card scrolled away: the figures below a chart out of sight follow
  // the replay); a hidden page ends it.
  _visible() {
    return !(typeof document !== "undefined" && document.hidden);
  }

  _syncVisible() {
    if (typeof document !== "undefined" && document.hidden) this.stopReplay();
    super._syncVisible();
  }

  _show() {
    if (!this.isConnected || !this._hass || !this._built) return;
    const brew = this._viewBrew;
    // (Loading: the last brew keeps its room, unseen.)
    this._card.style.visibility = brew ? "" : "hidden";
    if (!brew) {
      this._hover = null;
      this._queueHover();
      return;
    }
    if (!this._brews || this._brews[0] !== brew) this._hover = null;
    this._brews = [brew];
    this._total = 1;
    this._index = 0;
    this._error = null;
    this._cache.set(brew.id, brew);
    this._render();
  }

  _renderContent() {
    this._els.stats.classList.toggle("pourover", this._isPourBrew(this._viewBrew));
    super._renderContent();
    // (The notes belong to the stored tiles; the replay's tiles are other ones.)
    if (this.replaying) return;
    const tiles = this._els.stats.children || [];
    NOTE_KEYS.forEach((key, i) => {
      const note = tiles[i] && tiles[i].querySelector(".stat-note");
      if (!note) return;
      const own = this._notes[key];
      if (own != null) {
        if (note._own === undefined) note._own = note.innerHTML;
        note.textContent = own;
      } else if (note._own !== undefined) {
        note.innerHTML = note._own;
        delete note._own;
      }
    });
  }

  _render() {
    super._render();
    this._sendLayout();
  }

  _renderChart() {
    // (Another width: the held heights are those of the old one.)
    if (this._held && this._width !== this._heldWidth) this._releaseHeight();
    super._renderChart();
    this._sendLayout();
    this._queueHover();
    if (this.replaying) this._queueReplay();
  }

  // The time of the hover readout (null: none), for a listener that shows its
  // own value at that moment. Every start and end of the readout redraws the
  // chart; at most one event per frame, only when the time changed.
  _queueHover() {
    if (this._hoverQueued) return;
    this._hoverQueued = true;
    requestAnimationFrame(() => {
      this._hoverQueued = false;
      const t = this._hover ? this._hover[0] + this._clockOff() : null;
      if (t === this._hoverSent) return;
      this._hoverSent = t;
      this.dispatchEvent(new CustomEvent("coffee-brew-view-hover", { detail: { t }, bubbles: true, composed: true }));
    });
  }

  _sendLayout() {
    const g = this._geo;
    // (The pour-over replay draws the live chart; nothing outside follows its axis.)
    if (!g || !this._chartBox || !this._chartBox.clientWidth || !this._viewBrew || this._preplay) return;
    const round = (v) => Math.round(v * 100) / 100;
    const off = g.shown.off;
    const next = { width: round(g.width), padLeft: round(g.pad.left), padRight: round(g.pad.right), tMin: round(g.shown.tMin + off), tMax: round(g.shown.tMax + off), offset: round(off) };
    const was = this._layoutSent;
    if (was && Object.keys(next).every((k) => was[k] === next[k])) return;
    this._layoutSent = next;
    this.dispatchEvent(new CustomEvent("coffee-brew-view-layout", { detail: { ...next }, bubbles: true, composed: true }));
  }
}

// ---- the delete confirmation on its own (the panel) -------------------------

class CoffeeAssistantDeleteDialog extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>${BUTTON_CSS}${CONFIRM_CSS}
        .hidden { display: none !important; }
        .confirm { position: fixed; z-index: 999; }
      </style>${CONFIRM_HTML}`;
    const $ = (s) => this.shadowRoot.querySelector(s);
    this._els = { confirm: $(".confirm"), confirmText: $(".confirm-text"), confirmError: $(".confirm-error"), confirmCancel: $(".confirm-cancel"), confirmOk: $(".confirm-ok") };
    this._hass = null;
    this.target = {};
    this._c = null;
    this._els.confirmCancel.addEventListener("click", () => this._close());
    this._els.confirmOk.addEventListener("click", () => this._confirm());
    this._els.confirm.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        ev.stopPropagation();
        this._close();
      } else if (ev.key === "Tab") {
        // Two buttons: the focus stays on them.
        ev.preventDefault();
        const { confirmCancel: a, confirmOk: b } = this._els;
        (this.shadowRoot.activeElement === a ? b : a).focus();
      }
    });
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  get hass() {
    return this._hass;
  }

  // ``brew``: {id, start, learned}.
  show(brew) {
    this._back = document.activeElement;
    for (let n = this._back; n && n.shadowRoot && n.shadowRoot.activeElement; n = n.shadowRoot.activeElement) this._back = n.shadowRoot.activeElement;
    this._c = { id: brew.id, start: brew.start, learned: brew.learned === true, busy: false, error: null };
    this._render();
    this._els.confirmCancel.focus();
  }

  _render() {
    this._els.confirm.classList.toggle("hidden", !this._c);
    if (this._c && this._hass) fillConfirm(this._els, this._c, this._hass);
  }

  _close() {
    if (!this._c || this._c.busy) return;
    this._c = null;
    this._render();
    this._back?.focus?.();
    this.dispatchEvent(new CustomEvent("coffee-delete-closed", { bubbles: true, composed: true }));
  }

  async _confirm() {
    const c = this._c;
    if (!c || c.busy) return;
    c.busy = true;
    c.error = null;
    this._render();
    try {
      await deleteBrew(this._hass, c.id, this.target);
    } catch (err) {
      c.busy = false;
      c.error = await serviceErrorText(this._hass, err);
      this._render();
      return;
    }
    c.busy = false;
    this.dispatchEvent(new CustomEvent("coffee-brew-deleted", { detail: { brew_id: c.id }, bubbles: true, composed: true }));
    this._close();
  }
}

// What the panel uses: the card's own functions, never a second implementation.
const SHARED = Object.freeze({
  version: CARD_VERSION,
  lang,
  t: textOf,
  icons: Object.freeze({ play: ICON_PLAY, stop: ICON_STOP }),
  readableCurves,
  updateBrew,
  deleteBrew,
  errorText: serviceErrorText,
  fmt: Object.freeze({
    number: fmtNumber,
    ratio: (hass, ratio, digits = 2) => (ratio == null ? "–" : `1:${fmtNumber(hass, ratio, digits)}`),
    mmss: mmssOf,
    timeLabel,
    when: fmtWhen,
    whenShort: fmtWhenShort,
    grind: formatGrind,
    profileName,
    target: (hass, target, source) => CoffeeAssistantBrewCard.prototype._targetText.call({ _t: (k) => textOf(hass, k), _fmt: (v, d) => fmtNumber(hass, v, d) }, target, source),
    escape: escapeHtml,
  }),
  chart: Object.freeze({
    PAD,
    POUR_PAD,
    PRESSURE_PAD_RIGHT,
    axis,
    gridAxis,
    sharedGrid,
    sharedWeightAxis,
    sharedPressureAxis,
    timeTicks,
    timeBudget,
    chartScales,
    axesFrameMarkup,
    monotonePath,
    displayProfile,
    brewPressure,
    phaseMarksOf,
    phaseMarkParts,
    fitPhaseNames,
  }),
  colors: Object.freeze({
    flow: FLOW_COLOR,
    weight: "var(--secondary-text-color)",
    pressure: PRESSURE_COLOR,
    pressureText: PRESSURE_TEXT_COLOR,
    pump: PUMP_COLOR,
    pumpArea: PUMP_AREA,
    warn: WARN_COLOR,
    grid: "var(--divider-color)",
    text: "var(--primary-text-color)",
    secondary: "var(--secondary-text-color)",
    card: "var(--ha-card-background, var(--card-background-color))",
  }),
});

class CoffeeAssistantBrewCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._hass || !this._config) return;
    const s = STRINGS[lang(this._hass)];
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (schema) =>
        ({
          device_id: s.device,
          chart_height: s.chart_height,
          expand_when_active: s.expand_when_active,
          flow_smoothing: s.flow_smoothing,
        }[schema.name] || s.card_title);
      this._form.computeHelper = (schema) =>
        ({
          chart_height: s.chart_height_helper,
          expand_when_active: s.expand_when_active_helper,
          flow_smoothing: s.flow_smoothing_helper,
        }[schema.name]);
      this._form.addEventListener("value-changed", (ev) => {
        const value = { ...ev.detail.value };
        for (const k of Object.keys(value)) {
          if (value[k] === "" || value[k] === undefined || value[k] === null) delete value[k];
        }
        // "320" from the text field -> 320 in the YAML.
        if (typeof value.chart_height === "string" && /^\s*\d+\s*$/.test(value.chart_height)) {
          value.chart_height = Number(value.chart_height);
        }
        this._config = { type: this._config.type, ...value };
        this.dispatchEvent(
          new CustomEvent("config-changed", {
            detail: { config: this._config },
            bubbles: true,
            composed: true,
          })
        );
      });
      this.appendChild(this._form);
    }
    this._form.schema = [
      { name: "device_id", selector: { device: { integration: DOMAIN } } },
      { name: "title", selector: { text: {} } },
      { name: "chart_height", selector: { text: {} } },
      { name: "expand_when_active", selector: { boolean: {} } },
      {
        name: "flow_smoothing",
        selector: { number: { min: 0, max: FLOW_SMOOTHING_MAX, step: 0.5, mode: "box", unit_of_measurement: "s" } },
      },
    ];
    this._form.hass = this._hass;
    // The text field shows numbers as strings.
    const data = { ...this._config };
    if (typeof data.chart_height === "number") data.chart_height = String(data.chart_height);
    this._form.data = data;
  }
}

// ------------------------------------------------- profile preview feature
//
// Tile feature "custom:coffee-assistant-profile-preview" (0.7.0b3) for the pump
// profile select of this integration: the selected profile's pump power
// course as a small graph; for the adaptive throttle profile (x_throttle
// "target_time", the built-in Zielzeit) the target shot time number of the
// same scale as − value + buttons instead. The definition comes from the
// websocket command coffee_assistant/profile (built-in and imported alike).

// A last phase whose cap is longer than this runs "until the shot ends"
// (built-ins: 120 s, longer than any espresso; the auto-stop ends it).
const PREVIEW_OPEN_PHASE = 60; // s
// A phase before the last one without a time exit ends at a target, not at
// a time: drawn this long (schematic, not a time).
const PREVIEW_UNTIMED_PHASE = 10; // s
const PREVIEW_SAMPLES = 12; // points per eased transition
const PREVIEW_TAIL_MIN = 4; // s, open end drawn after the defined part
const PREVIEW_TAIL_SHARE = 0.25; // of the defined part
// Layout (px): end criteria chips over the graph, the graph, the phase
// names under it; the brew ratio row under everything.
const PREVIEW_CHIP_H = 14;
const PREVIEW_GRAPH_H = 36;
const PREVIEW_NAMES_H = 12;
const PREVIEW_LABEL_PAD = 2; // px between neighbouring names
const PREVIEW_LABEL_MIN = 20; // px: narrower sections get no name (< ~3 characters)
const PREVIEW_CHAR_W = 5.6; // px, estimated mean character width at 10 px
const PREVIEW_CHIP_PAD = 12; // px, a chip's horizontal padding (both sides)
const PREVIEW_CHIP_GAP = 3; // px, at least between two chips
const PREVIEW_RATIO_W = 156; // px, a compact − value + input
const PREVIEW_ROW_H = 32; // px, a labelled input row
const PREVIEW_TOP = 4; // px over the tile's feature gap (12): room under the dropdown
const PREVIEW_BLOCK_GAP = 16; // px between the graph (or the main row) and the ratio row
const PREVIEW_PARAM_GAP = 8; // px between the rows of the profile's adjustable values
const PARAM_DEBOUNCE_MS = 400; // a tapped value is sent when the taps pause
const PREVIEW_RETRY_MS = 10000; // first retry after a failed fetch
// Longest time the recipe hint line keeps its Brew Ratio while another
// profile's definition loads (1.1.1b2); a normal answer takes well under it.
const PREVIEW_HOLD_MS = 5000;
const PAUSE_MIN_W = 6; // px, the narrowest drawn pause
const PREVIEW_RETRY_MAX_MS = 300000; // longest pause between retries

// Transition curve 0..1 -> 0..1 (profiles.ease).
function previewEase(kind, x) {
  x = Math.min(1, Math.max(0, x));
  if (kind === "ease-in") return x * x;
  if (kind === "ease-out") return 1 - (1 - x) ** 2;
  if (kind === "ease-in-out") return 3 * x * x - 2 * x * x * x;
  if (kind === "linear") return x;
  return 1;
}

// A profile power on the preview's y axis (1.0.0b2): profile % 0-100,
// where 0 % is the pump minimum (the engine scales it onto [F, 100]); a
// pause (pump off) is no power and drawn apart.
function previewPower(value) {
  return Math.min(100, Math.max(0, Number(value) || 0));
}

// A flow phase's place on the profile % axis (1.0.0b2, decision U1): the
// flow's share of the flow at 100 %, flow / fullFlow x 100, 0-100 %. The
// pump model works in profile % too (the flow is ~0 at 0 % = the pump
// minimum), so no pump minimum term.
// 1.1.3b7: with a measured flow at the pump minimum the model's flow is 0
// at ``modelMin`` (physical %, below the pump minimum ``pumpMin``; both from
// the server, which derives ``modelMin``): the flow's share lies at the
// physical power modelMin + share x (100 - modelMin), and the axis is
// profile % relative to the pump minimum, so a flow at or below the
// pump minimum's own flow is 0 %. Without ``modelMin`` (or when it is not
// below ``pumpMin``) the formula above applies unchanged.
function previewFlowLevel(flow, fullFlow, pumpMin = 0, modelMin = null) {
  const share = Number(flow) / fullFlow;
  const f = Number(pumpMin);
  const m = Number(modelMin);
  if (modelMin == null || !Number.isFinite(m) || !Number.isFinite(f) || !(m < f) || f >= 100) {
    return Math.min(100, Math.max(0, share * 100));
  }
  const physical = m + share * (100 - m);
  return Math.min(100, Math.max(0, ((physical - f) / (100 - f)) * 100));
}

// What ends a phase, for its chip (tile and editor alike): the exit
// targets in their order — weight = the cup weight the scale shows (net,
// after the tare), flow = the scale flow (after the first drops), ratio =
// x the brew's dose as "1 : x"; "≤" before a weight or ratio exit that ends
// the phase when the value falls to it, "≥"/"≤" before a flow — then the
// duration, which ends it at the latest. ``num`` formats a number.
// The exits that end the shot (1.0.0b3, profiles.stop_exits): the
// last phase's "≥" weight and ratio exits, the auto-stop's target instead
// of the Brew Ratio. From the definition's ``stop_exits``, else from its
// last phase (a definition from an older integration has none: []).
function stopExits(profile) {
  if (!profile) return [];
  if (Array.isArray(profile.stop_exits)) return profile.stop_exits;
  const phases = Array.isArray(profile.phases) ? profile.phases : [];
  const last = phases[phases.length - 1];
  return ((last && last.targets) || [])
    .filter((t) => (t.type === "volumetric" || t.type === "ratio") && (t.operator || "gte") === "gte")
    .map((t) => ({ type: t.type, value: t.value }));
}

// The keys of the adjustable values that the tile shows as "Target" rows
// (and the recipe dialog likewise): the auto-stop ends the shot at a target
// (``autoStop``), the profile is not stopped by hand and the values cover
// every stop exit.
function stopTargetKeys(def, autoStop) {
  if (!def || !def.profile || def.profile.manual_stop || !autoStop) return [];
  const exits = stopExits(def.profile);
  const rows = (Array.isArray(def.param_details) ? def.param_details : []).filter((d) => d.stop);
  return exits.length && rows.length === exits.length ? rows.map((d) => d.key) : [];
}

// A stop exit is one of ``exits`` (same type and value).
function isStopExit(tg, exits) {
  return (tg.operator || "gte") === "gte"
    && exits.some((e) => e.type === tg.type && Number(e.value) === Number(tg.value));
}

// "1 : 2.7", "40 g", both joined with ``or``.
function stopTargetText(exits, num, or) {
  return exits
    .map((e) => (e.type === "ratio" ? `1 : ${num(Number(e.value))}` : `${num(Number(e.value))} g`))
    .join(` ${or} `);
}

function previewCriteria(ph, num) {
  const out = [];
  for (const tg of ph.targets || []) {
    const lte = tg.operator === "lte";
    const v = Number(tg.value);
    if (tg.type === "volumetric") out.push(`${lte ? "≤ " : ""}${num(v)} g`);
    else if (tg.type === "flow") out.push(`${lte ? "≤" : "≥"} ${num(v)} g/s`);
    else if (tg.type === "ratio") out.push(`${lte ? "≤ " : ""}1 : ${num(v)}`);
    else if (tg.type === "pressure") out.push(`${lte ? "≤" : "≥"} ${num(v)} bar`);
  }
  // 1.2.0a1: the limits of the phase (a pressure cap, the flow limit of a pressure phase).
  if (ph.pressureCap != null) out.push(`≤ ${num(Number(ph.pressureCap))} bar`);
  if (ph.flowLimit != null) out.push(`≤ ${num(Number(ph.flowLimit))} g/s`);
  if (ph.duration != null) out.push(`${num(ph.duration)} s`);
  return out;
}

// Profile definition (websocket coffee_assistant/profile) -> what the feature
// shows. {kind: "target"} for the adaptive throttle profile; null without
// phases; else {kind: "graph", segments, phases, defined, tMax}. Segments:
// {type: "line", pts: [[t, %]], dashed, fade} or {type: "open", t0, t1,
// fade} (a range where the power is not fixed: 0-100 % open). Rules (what
// the engine does, nothing invented):
// - phases in order, each from the power at its start; transitions sampled
//   with their curve, cut at the phase end;
// - a power phase is drawn to its cap, solid also with exit targets
//   (1.0.0b5: every phase has an exit, at least its duration); only a
//   pause's frame and a flow phase's edge are dashed for exits;
// - a flow phase: the controller sets the power live: an open range over
//   the full height; a transition starting after it starts from an unknown
//   power: open as well until it ends;
// - the last phase with a cap over PREVIEW_OPEN_PHASE runs until the shot
//   ends: drawn to the end of its transition, then an open end that fades
//   out (schematic length, not a time); after a shorter last phase the
//   shot ends (1.1.4b4: no return to 100 %, the drawing stops there);
// - 1.1.4b4: time is an exit; a phase without one (``time_exit`` false, or
//   no ``duration``) ends at a target: the last one is open, an earlier one
//   is drawn PREVIEW_UNTIMED_PHASE long (schematic);
// ``defined``: where the defined part ends (s; the open end follows);
// ``phases``: [{name, t0, t1}] per profile phase, for the labels on the
// x axis. A phase includes its own transition (the engine runs a phase's
// transition from the phase start: ProfileRun._transition); the open last
// phase runs to the end of the drawing; after a short last phase the shot
// ends (the drawing stops). ``targets`` (exit targets)
// and ``duration`` (s; null for the open last phase): its end criteria;
// ``open``: the last phase runs until the shot ends. Open segments of a
// flow phase carry its target ``flow`` (g/s).
// 1.0.0, ``fullFlow`` (g/s, the measured flow at 100 %; optional): a flow
// phase is drawn at ``level`` (previewFlowLevel, profile %) on the power
// axis (open segments carry it), and transitions into and out of flow
// phases are drawn like power transitions. Without it flow phases stay
// over the full height and those transitions are not drawn.
// 1.0.0b2: the y axis is profile % (0 % = the pump minimum ``pumpMin``,
// physical %); a pause (``pause``: pump off) is a {type: "pause", t0, t1}
// segment, drawn apart from a 0 % line; a transition into a pause runs to
// 0 % first, one out of it starts at 0 %.
// The drawing is in profile % and needs no pump minimum (1.1.3b7: only a flow phase's
// place uses it with ``modelMin``, see previewFlowLevel).
const PRESSURE_DEFAULT_MAX = 9; // the pressure option's default (bar)
function profilePreview(profile, fullFlow = null, pumpMin = 0, modelMin = null, maxPressure = null) {
  if (!profile || !Array.isArray(profile.phases) || !profile.phases.length) return null;
  if (profile.throttle === "target_time") return { kind: "target" };
  const cal = Number.isFinite(Number(fullFlow)) && Number(fullFlow) > 0 ? Number(fullFlow) : null;
  // 1.2.0a1: a pressure phase stands at its target's share of the machine maximum.
  // Without the maximum (no sensor, so the server sends none) the option's default of 9 bar stands in, so 3 bar and 9 bar differ in height.
  const mp = maxPressure != null && Number(maxPressure) > 0 ? Number(maxPressure) : PRESSURE_DEFAULT_MAX;
  const segments = [];
  let t = 0;
  let prev = 100; // the engine's start power; null: unknown (after a flow phase)
  let tail = null; // {type: "line", value} | {type: "open"}
  let prevPause = false; // the phase before was a pause (pump off)
  const phases = profile.phases;
  const labels = [];
  for (let i = 0; i < phases.length; i++) {
    const ph = phases[i];
    const last = i === phases.length - 1;
    const isPressure = ph.pressure != null;
    const isFlow = !isPressure && ph.flow != null;
    const hasTargets = Array.isArray(ph.targets) && ph.targets.length > 0;
    // 1.1.4b4: time is an exit; ``time_exit`` false (or no duration, the
    // editor's draft): the phase has none. The last such phase runs until
    // the shot ends (open); an earlier one gets a schematic length.
    const timed = ph.time_exit !== false && ph.duration != null;
    const open = last && (!timed || ph.duration > PREVIEW_OPEN_PHASE);
    const span = open ? null : timed ? Number(ph.duration) : PREVIEW_UNTIMED_PHASE;
    labels.push({
      name: typeof ph.name === "string" && ph.name.trim() ? ph.name.trim() : `Phase ${i + 1}`,
      t0: t,
      t1: open ? null : t + span, // null: to the end of the drawing
      // End criteria (ProfileRun._exit): the exit targets, whichever is
      // met first, and the duration, a maximum beside targets. The open
      // last phase's cap is no criterion (it runs until the shot ends).
      targets: hasTargets ? ph.targets.map((tg) => ({ ...tg })) : [],
      duration: open || !timed ? null : Number(ph.duration),
      open, // runs until the shot ends (at the target weight)
      flow: isFlow ? Number(ph.flow) : null, // a flow phase's target (g/s)
      ...(isPressure ? { pressure: Number(ph.pressure) } : {}), // a pressure phase's target (bar)
      ...(ph.flow_limit != null ? { flowLimit: Number(ph.flow_limit) } : {}),
      ...(ph.pressure_cap != null ? { pressureCap: Number(ph.pressure_cap) } : {}),
    });
    // What an open (targeted) phase carries into its segments: a flow phase
    // its flow (as before), a pressure phase its target and ``kind``.
    const tag = isPressure ? { flow: null, pressure: Number(ph.pressure), kind: "pressure" } : { flow: ph.flow };
    // The line into a flow (pressure) phase has the phase's colour, as the area has.
    const lineKind = isPressure ? { kind: "pressure" } : isFlow ? { kind: "flow" } : {};
    const pressureLevel = isPressure && mp != null ? Math.min(100, Math.max(0, (Number(ph.pressure) / mp) * 100)) : null;
    // A first pressure phase starts at its own level (not at the maximum pressure, 100 %).
    if (i === 0 && pressureLevel != null) prev = pressureLevel;
    if ((isFlow && cal != null) || pressureLevel != null) {
      // Calibrated: the flow's (pressure's) place on the power axis, reached
      // by the phase's transition like a power.
      const level = isPressure ? pressureLevel : previewFlowLevel(ph.flow, cal, pumpMin, modelMin);
      const td = ph.transition === "instant" || !ph.transition ? 0 : Number(ph.transition_duration) || 0;
      const tdEff = span == null ? td : Math.min(td, span);
      let start = t;
      if (prev != null && tdEff > 0) {
        const pts = [[t, prev]];
        for (let k = 1; k <= PREVIEW_SAMPLES; k++) {
          const x = (k / PREVIEW_SAMPLES) * tdEff;
          pts.push([t + x, prev + (level - prev) * previewEase(ph.transition, x / td)]);
        }
        segments.push({ type: "line", pts, dashed: false, fade: false, ...lineKind });
        start = t + tdEff;
      } else if (prev != null && prev !== level) {
        segments.push({ type: "line", pts: [[t, prev], [t, level]], dashed: false, fade: false, ...lineKind });
      }
      if (open) {
        t = start;
        tail = { type: "open", ...tag, level };
      } else {
        if (t + span > start) {
          segments.push({ type: "open", t0: start, t1: t + span, fade: false, dashed: hasTargets, ...tag, level });
        }
        t += span;
        if (last) tail = { type: "end" };
      }
      prev = level;
      prevPause = false;
      continue;
    }
    if (isFlow || isPressure) {
      if (open) {
        tail = { type: "open", ...tag };
      } else {
        segments.push({ type: "open", t0: t, t1: t + span, fade: false, dashed: hasTargets, ...tag });
        t += span;
        if (last) tail = { type: "end" };
      }
      prev = null;
      prevPause = false;
      continue;
    }
    const pause = ph.pause === true;
    const goal = pause ? 0 : previewPower(ph.power);
    const td = ph.transition === "instant" || !ph.transition ? 0 : Number(ph.transition_duration) || 0;
    const tdEff = span == null ? td : Math.min(td, span);
    if (pause) {
      // Pump off: a transition first runs to 0 % (the engine turns the
      // pump off at its end), then the pause.
      let start = t;
      if (prevPause) {
        // Pause after a pause: the pump stays off (no ramp to 0 %).
      } else if (prev != null && tdEff > 0) {
        const pts = [[t, prev]];
        for (let k = 1; k <= PREVIEW_SAMPLES; k++) {
          const xx = (k / PREVIEW_SAMPLES) * tdEff;
          pts.push([t + xx, previewPower(prev + (0 - prev) * previewEase(ph.transition, xx / td))]);
        }
        segments.push({ type: "line", pts, dashed: false, fade: false });
        start = t + tdEff;
      } else if (prev == null && tdEff > 0) {
        segments.push({ type: "open", t0: t, t1: t + tdEff, fade: false, dashed: false });
        start = t + tdEff;
      } else if (prev != null && prev !== 0) {
        segments.push({ type: "line", pts: [[t, prev], [t, 0]], dashed: false, fade: false });
      }
      if (open) {
        t = start;
        tail = { type: "pause" };
      } else {
        t += span;
        if (t > start) segments.push({ type: "pause", t0: start, t1: t, fade: false, dashed: hasTargets });
        if (last) tail = { type: "end" };
      }
      prev = 0; // out of a pause: from 0 % (the pump minimum)
      prevPause = true;
      continue;
    }
    prevPause = false;
    let pts;
    if (prev == null) {
      // From an unknown power: open until the transition's end.
      if (tdEff > 0) {
        segments.push({ type: "open", t0: t, t1: t + tdEff, fade: false, dashed: false });
      }
      const v = tdEff > 0 && tdEff < td ? null : goal; // cut transition: still unknown
      pts = v == null ? null : [[t + tdEff, v]];
    } else {
      pts = [[t, prev]];
      if (tdEff > 0) {
        for (let k = 1; k <= PREVIEW_SAMPLES; k++) {
          const x = (k / PREVIEW_SAMPLES) * tdEff;
          const v = prev + (goal - prev) * previewEase(ph.transition, x / td);
          pts.push([t + x, previewPower(v)]);
        }
      } else {
        pts.push([t, goal]);
      }
    }
    const value = pts ? pts[pts.length - 1][1] : null;
    if (open) {
      t += tdEff;
      tail = value == null ? { type: "open" } : { type: "line", value };
    } else {
      t += span;
      // (Without pts the transition from an unknown power fills the
      // whole phase: already open.)
      if (pts) pts.push([t, value]);
      if (last) tail = { type: "end" };
    }
    if (pts && (pts[pts.length - 1][0] > pts[0][0] || pts.some((p) => p[1] !== pts[0][1]))) {
      // 1.0.0b5 (decision 2026-11-28): a power phase is always solid, also
      // with exits (every phase has one, at least its duration); drawn to
      // its cap.
      segments.push({ type: "line", pts, dashed: false, fade: false });
    }
    prev = value;
  }
  const defined = t;
  // 1.1.4b4: a closed last phase ends the shot: no return to 100 %, no tail.
  const len = tail.type === "end" ? 0 : Math.max(PREVIEW_TAIL_MIN, defined * PREVIEW_TAIL_SHARE);
  if (tail.type === "end") {
    // The drawing ends with the last phase.
  } else if (tail.type === "open") {
    segments.push({ type: "open", t0: defined, t1: defined + len, fade: true, dashed: false, flow: tail.flow ?? null, level: tail.level ?? null,
      ...(tail.kind ? { pressure: tail.pressure, kind: tail.kind } : {}),
    });
  } else if (tail.type === "pause") {
    segments.push({ type: "pause", t0: defined, t1: defined + len, fade: true, dashed: false });
  } else {
    const from = prev == null ? tail.value : prev;
    segments.push({
      type: "line",
      pts: [[defined, from], [defined, tail.value], [defined + len, tail.value]],
      dashed: false,
      fade: true,
    });
  }
  const tMax = defined + len;
  for (const l of labels) if (l.t1 == null) l.t1 = tMax;
  return { kind: "graph", segments, phases: labels, defined, tMax };
}

// The drawing of a profile preview (profilePreview) in an SVG, shared by
// the profile preview feature and the profile editor: lines for set
// powers (solid, 1.0.0b5; fading at the open end),
// hatched areas where the power is open (a flow phase: from the axis up to
// its ``level`` when the flow at 100 % is known, else the full height),
// with the target flow in the middle where it fits. opts: x(t), y(%),
// top, bottom, H (px), num(v) for the flow label, color (default the pump
// colour).
function previewArt(preview, opts) {
  const { x, y, top, bottom, H, num } = opts;
  const color = opts.color || PUMP_COLOR;
  // 1.2.0a1: flow green, pressure raspberry, pump power yellow (``color``), everywhere.
  const flowColor = opts.flowColor || FLOW_COLOR;
  const pressureColor = opts.pressureColor || PRESSURE_COLOR;
  const last = preview.segments[preview.segments.length - 1];
  const span = last.type === "open" || last.type === "pause";
  const tailT0 = span ? last.t0 : last.pts[0][0];
  const tailT1 = span ? last.t1 : last.pts[last.pts.length - 1][0];
  const marks = preview.segments.map((seg) => {
    if (seg.type === "pause") {
      // Pump off (1.0.0b2): a dotted line on the axis and an unfilled
      // band above it, never a solid 0 % line (that is the pump minimum).
      // Very short pauses stay visible: at least PAUSE_MIN_W px wide,
      // centred on their place.
      const xa = x(seg.t0);
      const wa = Math.max(0, x(seg.t1) - xa);
      const w = Math.max(wa, PAUSE_MIN_W);
      const x0 = xa - (w - wa) / 2;
      const yb = bottom;
      const mask = seg.fade ? ' mask="url(#coffee-assistant-fade-mask)"' : "";
      // May end early (exits): its frame dashed like the other phases'
      // uncertain lines and stronger.
      const frame = seg.dashed
        ? 'stroke-opacity="0.7" stroke-width="1" stroke-dasharray="4 3"'
        : 'stroke-opacity="0.35" stroke-width="1" stroke-dasharray="2 3"';
      return `<g data-role="pause"${seg.dashed ? ' data-uncertain="true"' : ""}${mask}>`
        + `<rect x="${x0.toFixed(1)}" y="${top.toFixed(1)}" width="${w.toFixed(1)}" height="${Math.max(0, yb - top).toFixed(1)}" fill="none" stroke="${color}" ${frame}></rect>`
        + `<line x1="${x0.toFixed(1)}" x2="${(x0 + w).toFixed(1)}" y1="${yb.toFixed(1)}" y2="${yb.toFixed(1)}" stroke="${color}" stroke-width="2" stroke-dasharray="1 4" stroke-linecap="round"></line>`
        + `</g>`;
    }
    if (seg.type === "open") {
      const x0 = x(seg.t0);
      const w = Math.max(0, x(seg.t1) - x0);
      // Pressure phases are raspberry, flow phases green; other open ranges (an unknown power) keep the pump colour.
      const isP = seg.kind === "pressure";
      const segColor = isP ? pressureColor : seg.flow != null ? flowColor : color;
      const hatch = isP ? "coffee-assistant-hatch-pressure" : seg.flow != null ? "coffee-assistant-hatch-flow" : "coffee-assistant-hatch";
      const y0 = seg.level != null ? y(seg.level) : top;
      const h = Math.max(0, bottom - y0);
      const mask = seg.fade ? ' mask="url(#coffee-assistant-fade-mask)"' : "";
      const edge = seg.dashed
        ? `<rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" fill="none" stroke="${segColor}" stroke-width="1" stroke-dasharray="4 3"></rect>`
        : "";
      // The level as a line on top of a calibrated flow phase.
      const levelLine = seg.level != null
        ? `<line x1="${x0.toFixed(1)}" x2="${(x0 + w).toFixed(1)}" y1="${y0.toFixed(1)}" y2="${y0.toFixed(1)}" stroke="${segColor}" stroke-width="2" data-role="${isP ? "pressure-level" : "flow-level"}"></line>`
        : "";
      const flowText = isP ? `${num(seg.pressure)} bar` : seg.flow != null ? `${num(seg.flow)} g/s` : "";
      // In the middle of the area; above it when the area is too low.
      const ty = h >= 14 ? (y0 + bottom) / 2 + 3.5 : Math.max(top + 8, y0 - 3);
      const label = flowText && flowText.length * PREVIEW_CHAR_W + 8 <= w
        ? `<text x="${(x0 + w / 2).toFixed(1)}" y="${ty.toFixed(1)}" text-anchor="middle" data-role="${isP ? "pressure-target" : "flow-target"}">${escapeHtml(flowText)}</text>`
        : "";
      return `<g data-role="${seg.fade ? "open-end" : "open"}"${seg.level != null ? ` data-level="${seg.level.toFixed(1)}"` : ""}${mask}>`
        + `<rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" fill="${segColor}" fill-opacity="0.15"></rect>`
        + `<rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" fill="url(#${hatch})"></rect>`
        + `${edge}${levelLine}</g>${label}`;
    }
    const d = seg.pts
      .map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`)
      .join("");
    const lineColor = seg.kind === "pressure" ? pressureColor : seg.kind === "flow" ? flowColor : color;
    const stroke = seg.fade ? "url(#coffee-assistant-fade)" : lineColor;
    const dash = seg.dashed ? ' stroke-dasharray="4 3"' : "";
    const role = seg.fade ? "end" : seg.dashed ? "uncertain" : "fixed";
    // The ramp into a flow (pressure) phase is hatched like the phase's area: from the axis up to the curve.
    let ramp = "";
    if ((seg.kind === "pressure" || seg.kind === "flow") && seg.pts.length > 1 && seg.pts[seg.pts.length - 1][0] > seg.pts[0][0]) {
      const xa = x(seg.pts[0][0]).toFixed(1);
      const xb = x(seg.pts[seg.pts.length - 1][0]).toFixed(1);
      const area = `${d}L${xb},${bottom.toFixed(1)}L${xa},${bottom.toFixed(1)}Z`;
      const hatchId = seg.kind === "pressure" ? "coffee-assistant-hatch-pressure" : "coffee-assistant-hatch-flow";
      ramp = `<g data-role="ramp-area"><path d="${area}" fill="${lineColor}" fill-opacity="0.15"></path>`
        + `<path d="${area}" fill="url(#${hatchId})"></path></g>`;
    }
    return `${ramp}<path d="${d}" fill="none" stroke="${stroke}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"${dash} data-role="${role}"></path>`;
  }).join("");
  const x0 = x(tailT0).toFixed(1);
  const x1 = x(tailT1).toFixed(1);
  // The flow and pressure hatches only where a phase uses them.
  const open = preview.segments.filter((sg) => sg.type === "open");
  const ramps = preview.segments.filter((sg) => sg.type === "line");
  const usesPressure = open.some((sg) => sg.kind === "pressure") || ramps.some((sg) => sg.kind === "pressure");
  const usesFlow = open.some((sg) => sg.kind !== "pressure" && sg.flow != null) || ramps.some((sg) => sg.kind === "flow");
  const defs = `<defs>
            <linearGradient id="coffee-assistant-fade" gradientUnits="userSpaceOnUse" x1="${x0}" y1="0" x2="${x1}" y2="0">
              <stop offset="0" style="stop-color: ${color}; stop-opacity: 1"></stop>
              <stop offset="1" style="stop-color: ${color}; stop-opacity: 0"></stop>
            </linearGradient>
            <mask id="coffee-assistant-fade-mask" maskUnits="userSpaceOnUse" style="mask-type: alpha">
              <rect x="${x0}" y="0" width="${Math.max(0, x1 - x0).toFixed(1)}" height="${H}" fill="url(#coffee-assistant-fade)"></rect>
            </mask>
            <pattern id="coffee-assistant-hatch" patternUnits="userSpaceOnUse" width="6" height="6" patternTransform="rotate(45)">
              <line x1="0" y1="0" x2="0" y2="6" stroke="${color}" stroke-width="1.5" stroke-opacity="0.6"></line>
            </pattern>
            ${usesFlow ? `<pattern id="coffee-assistant-hatch-flow" patternUnits="userSpaceOnUse" width="6" height="6" patternTransform="rotate(45)">
              <line x1="0" y1="0" x2="0" y2="6" stroke="${flowColor}" stroke-width="1.5" stroke-opacity="0.6"></line>
            </pattern>` : ""}
            ${usesPressure ? `<pattern id="coffee-assistant-hatch-pressure" patternUnits="userSpaceOnUse" width="6" height="6" patternTransform="rotate(45)">
              <line x1="0" y1="0" x2="0" y2="6" stroke="${pressureColor}" stroke-width="1.5" stroke-opacity="0.6"></line>
            </pattern>` : ""}
          </defs>`;
  return { defs, marks };
}

// Whether a card context is this integration's pump profile select.
function isProfileSelect(hass, context) {
  const id = context && context.entity_id;
  if (!hass || !id || !id.startsWith("select.")) return false;
  const ent = hass.entities && hass.entities[id];
  if (!ent || ent.platform !== DOMAIN) return false;
  if (ent.translation_key != null) return ent.translation_key === "pump_profile";
  // Without the translation key: the select's own attribute (a key, not a
  // display name).
  const st = hass.states && hass.states[id];
  return !!(st && st.attributes && "profile_revision" in st.attributes);
}

// Whether a new ``hass`` changes anything a companion element reads: the
// entity registry, the language, and the state objects of this
// integration's entities (and the extra ids given). Home Assistant replaces
// a state object when the entity changes and sends a new ``hass`` at every
// change anywhere, so an element that is not affected skips its update.
const OWN_IDS = new WeakMap();
function ownEntityIds(hass) {
  let ids = OWN_IDS.get(hass.entities);
  if (!ids) {
    ids = Object.keys(hass.entities).filter((eid) => {
      const e = hass.entities[eid];
      return e && e.platform === DOMAIN;
    });
    OWN_IDS.set(hass.entities, ids);
  }
  return ids;
}

function hassMoved(el, hass, extra = []) {
  if (!hass || !hass.entities) {
    el._hassSig = null;
    return true;
  }
  const own = ownEntityIds(hass);
  const sig = el._hassSig;
  const states = hass.states || {};
  const n = own.length + extra.length;
  let moved =
    !sig || sig.entities !== hass.entities || sig.language !== hass.language || sig.locale !== hass.locale || sig.states.length !== n;
  const next = moved ? new Array(n) : sig.states;
  for (let i = 0; i < n; i++) {
    const st = states[i < own.length ? own[i] : extra[i - own.length]];
    if (next[i] !== st) moved = true;
    next[i] = st;
  }
  el._hassSig = { entities: hass.entities, language: hass.language, locale: hass.locale, states: next };
  return moved;
}

// Candidates for the bean select of the scale a card context belongs to,
// from the entity registry only (no states; ``findBeanSelect`` picks from
// them): an explicit ``entity`` from the feature config (a select or
// input_select), otherwise this integration's selects with the translation
// key "bean" on the context entity's device.
function beanCandidates(hass, context, config) {
  if (!hass) return [];
  if (config && config.entity) {
    const id = String(config.entity);
    return id.startsWith("select.") || id.startsWith("input_select.") ? [id] : [];
  }
  // (Cached per registry object, like the other sibling lookups.)
  return siblingSelects(hass, context, "bean");
}

// This integration's selects with translation key ``key`` on the device of
// a card context's entity (0.9.0: the recipe select), from the registry.
// Cached per registry object (it changes only when the registry does).
const SIBLING_CACHE = new WeakMap();
function siblingSelects(hass, context, key, domain = "select") {
  const id = context && context.entity_id;
  const own = id && hass && hass.entities && hass.entities[id];
  if (!own || !own.device_id) return [];
  let byKey = SIBLING_CACHE.get(hass.entities);
  if (!byKey) {
    byKey = new Map();
    SIBLING_CACHE.set(hass.entities, byKey);
  }
  const cacheKey = `${own.device_id}\u0000${domain}\u0000${key}`;
  if (!byKey.has(cacheKey)) {
    byKey.set(cacheKey, Object.keys(hass.entities)
      .filter((eid) => {
        const e = hass.entities[eid];
        return eid.startsWith(`${domain}.`) && e && e.platform === DOMAIN && e.translation_key === key
          && e.device_id === own.device_id;
      })
      .sort());
  }
  return byKey.get(cacheKey);
}

// The station's Brew switch (T7, ADR 0059): this integration's switch with
// the translation key "brew". The station is the card config's device_id or
// entry_id; without either, the only station's (more than one: none, the
// card would have to guess). Registry only.
// Cached per registry object and config (it changes only when the registry
// does; this runs at every Home Assistant update).
const BREW_SWITCH_CACHE = new WeakMap();
function findBrewSwitch(hass, config) {
  if (!hass || !hass.entities) return null;
  const c = config || {};
  let byConfig = BREW_SWITCH_CACHE.get(hass.entities);
  if (!byConfig) {
    byConfig = new Map();
    BREW_SWITCH_CACHE.set(hass.entities, byConfig);
  }
  const key = `${c.device_id || ""}\u0000${c.entry_id || ""}\u0000${c.entity || ""}`;
  const hit = byConfig.get(key);
  if (hit && hit.devices === hass.devices) return hit.id;
  const id = searchBrewSwitch(hass, c);
  byConfig.set(key, { devices: hass.devices, id });
  return id;
}

function searchBrewSwitch(hass, c) {
  const ids = Object.keys(hass.entities).filter((eid) => {
    const e = hass.entities[eid];
    return eid.startsWith("switch.") && e && e.platform === DOMAIN && e.translation_key === "brew";
  }).sort();
  const entity = c.entity && hass.entities[c.entity] ? hass.entities[c.entity] : null;
  const device = c.device_id || (entity && entity.device_id) || null;
  if (device) return ids.find((id) => hass.entities[id].device_id === device) || null;
  if (c.entry_id) {
    const devices = hass.devices || {};
    return ids.find((id) => {
      const d = devices[hass.entities[id].device_id];
      return d && (d.primary_config_entry === c.entry_id
        || (Array.isArray(d.config_entries) && d.config_entries.includes(c.entry_id)));
    }) || null;
  }
  return ids.length === 1 ? ids[0] : null;
}

// The recipe select of the scale a card context belongs to (0.9.0), or
// null.
// unavailable / unknown is "not known", not a state.
function isKnownState(st) {
  return !!st && st.state !== "unavailable" && st.state !== "unknown";
}

function findRecipeSelect(hass, context) {
  return pickBean(hass, siblingSelects(hass, context, "recipe"));
}

// The grind setting number of the scale a card context belongs to
// (1.0.0b5), or null (an older integration without it).
function findGrindNumber(hass, context) {
  return pickBean(hass, siblingSelects(hass, context, "grind_setting", "number"));
}

// The dose number of the scale a card context belongs to (1.0.0b8: the
// dose a brew gets when none was weighed), or null (an older integration).
function findDoseNumber(hass, context) {
  return pickBean(hass, siblingSelects(hass, context, "fallback_dose", "number"));
}

// Decimals of a number (at most 3), e.g. 0.5 -> 1, 14 -> 0.
function grindDecimals(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return 0;
  const text = n.toFixed(3).replace(/0+$/, "");
  const dot = text.indexOf(".");
  return dot < 0 ? 0 : text.length - dot - 1;
}

// A grind setting as text: as many decimals as the step (or the value
// itself, if it has more): step 1 -> "14", step 0.5 -> "14.5" / "14.0".
function formatGrind(value, step, language) {
  const d = Math.max(grindDecimals(step), grindDecimals(value));
  return Number(value).toLocaleString(language, { minimumFractionDigits: d, maximumFractionDigits: d });
}

// The value after − on the range's minimum (1.0.0b8, decision
// 2026-11-28): no value ("—"), sent with the service ``clear_value``.
const STEP_CLEAR = "clear";

// The grind setting (or dose) after a − (dir -1) or + (dir 1) tap
// (1.0.0b5), STEP_CLEAR (1.0.0b8: − on the minimum clears it) or null
// (nothing to do). ``value`` null (not set): + gives ``start`` if given
// (1.0.0b8, the dose: the last brew's), else the range's minimum; − does
// nothing (decision 2026-11-28, fix round 2). Outside the range: the first tap towards it lands
// on its edge, away from it nothing. Else one step on the grid from min,
// stopped at the maximum.
function grindStep(value, dir, min, max, step, start = null) {
  const lo = Number(min);
  const hi = Number(max);
  const st = Number(step) > 0 ? Number(step) : 1;
  const fix = (v) => Number(v.toFixed(6));
  if (!Number.isFinite(lo) || !Number.isFinite(hi) || hi < lo) return null;
  if (value == null || !Number.isFinite(Number(value))) {
    if (dir < 0) return null;
    const s0 = start == null || start === "" ? NaN : Number(start);
    return Number.isFinite(s0) ? fix(Math.min(hi, Math.max(lo, s0))) : fix(lo);
  }
  const v = Number(value);
  if (dir < 0 && Math.abs(v - lo) < 1e-9) return STEP_CLEAR;
  if (v > hi) return dir < 0 ? fix(hi) : null;
  if (v < lo) return dir > 0 ? fix(lo) : null;
  // The next grid point in that direction (an off-grid value: the
  // neighbouring one, not one further).
  const k = (v - lo) / st;
  let next = lo + (dir > 0 ? Math.floor(k + 1e-9) + 1 : Math.ceil(k - 1e-9) - 1) * st;
  next = fix(Math.min(hi, Math.max(lo, next)));
  return next === v ? null : next;
}

// Where the settings differ from the chosen recipe (the recipe select's
// ``modified_fields``): a Set, empty without a recipe select.
function recipeModified(hass, context) {
  const id = findRecipeSelect(hass, context);
  const st = id ? hass.states[id] : null;
  const fields = st && st.attributes && Array.isArray(st.attributes.modified_fields)
    ? st.attributes.modified_fields : [];
  return new Set(fields);
}

// 1.1.0 (D59): the recipe select's order (built-ins first) comes from the
// integration; a pour-over recipe is marked by the symbol in the tile's
// recipe bar (Home Assistant's select feature takes its state and labels
// from contexts since frontend 20260930, so nothing can be handed to it).
// The names of the pour-over recipes of a ``recipes`` answer.
function pourRecipeNames(list) {
  const recipes = list && Array.isArray(list.recipes) ? list.recipes : [];
  return new Set(recipes.filter((r) => r && r.method === "pourover").map((r) => r.name));
}

// 1.1.0b2 (decision 0062): the tile's pour-over state follows the PROFILE
// select (its ``method`` attribute), not the recipe: a pour-over profile is
// chosen, with or without a recipe. ``list``: the ``recipes`` answer.
// Returns {profile, list, stale} or null (a pump profile, no list yet).
// ``stale``: the list is still the previous profile's.
function pourSelection(hass, context, list) {
  const id = context && context.entity_id;
  const st = hass && id ? hass.states[id] : null;
  if (!st || !list || !Array.isArray(list.pourover_profiles)) return null;
  if (((st.attributes || {}).method) !== "pourover") return null;
  const cur = list.current || {};
  const profile = list.pourover_profiles.find((p) => String(p.id) === String(cur.profile));
  if (!profile) return null;
  const stale = cur.profile_label != null && String(cur.profile_label) !== String(st.state);
  return { profile, list, stale, fits: pourRecipeFits(list, profile) };
}

// F1-1 (D130): ratio and temperature can be set by hand only while a recipe
// FOR THIS pour-over profile is chosen (the integration refuses otherwise:
// ``recipe_param_no_recipe`` / ``recipe_param_profile``); else they are the
// profile's standard and shown without − / +, like the espresso tile.
function pourRecipeFits(list, profile) {
  const recipes = list && Array.isArray(list.recipes) ? list.recipes : [];
  const active = list ? list.active : null;
  if (active == null || !profile) return false;
  const r = recipes.find((x) => x && String(x.id) === String(active));
  return !!r && r.method === "pourover" && String(r.profile) === String(profile.id);
}

// ratio / temperature as they run: set by hand, else the recipe's, else the
// profile's standard (the list's ``pourover_running``); the profile's
// standard while the list is stale.
function pourRunning(sel, key) {
  const run = !sel.stale && sel.list.pourover_running;
  const v = run && run[key] != null ? run[key] : sel.profile[key];
  return v == null ? null : Number(v);
}

// What the preview feature shows, for the hint line of the last feature of the
// tile (``RECIPE_SHARED``); listeners are redrawn.
// ``pour``: by profile select entity {profile, ratio, temperature}: the
// ratio / temperature the pour-over preview shows (taps included).
// ``espresso``: by profile select entity, then by publishing preview
// (Map owner -> {label, kind, value}): what the yield is made from, as the
// preview shows it (taps included): kind "ratio" = the Brew Ratio (the
// adjustable row, or the one ratio stop exit, 1.1.1b2), the yield is the dose
// x value; kind "weight" = the one weight stop exit, the yield is the value.
// kind null: the preview shows neither (no line). A preview withdraws its
// entry when it leaves the page; the newest live one is read.
const RECIPE_SHARED = { pour: new Map(), espresso: new Map(), listeners: new Set() };
function notifyRecipeShared() {
  for (const fn of [...RECIPE_SHARED.listeners]) fn();
}
function publishEspressoRatio(owner, entity, label, basis) {
  const kind = basis ? basis.kind : null;
  const value = basis ? basis.value : null;
  const before = basis && basis.was ? basis.was : null;
  const owners = RECIPE_SHARED.espresso.get(entity);
  const was = owners && owners.get(owner);
  if (was ? was.label === label && was.kind === kind && was.value === value && was.was === before : kind == null) return;
  const next = owners || new Map();
  next.delete(owner);
  next.set(owner, { label, kind, value, was: before });
  RECIPE_SHARED.espresso.set(entity, next);
  notifyRecipeShared();
}
function withdrawEspressoRatio(owner, entity) {
  const owners = RECIPE_SHARED.espresso.get(entity);
  if (!owners || !owners.delete(owner)) return;
  if (!owners.size) RECIPE_SHARED.espresso.delete(entity);
  notifyRecipeShared();
}
// The newest live preview's value for the entity, or null.
function espressoShared(entity) {
  const owners = RECIPE_SHARED.espresso.get(entity);
  if (!owners || !owners.size) return null;
  return [...owners.values()].pop();
}
function publishPour(entity, profile, ratio, temperature) {
  const was = RECIPE_SHARED.pour.get(entity);
  if (was && was.profile === profile && was.ratio === ratio && was.temperature === temperature) return;
  RECIPE_SHARED.pour.set(entity, { profile, ratio, temperature });
  for (const fn of [...RECIPE_SHARED.listeners]) fn();
}

// The tiles whose profile button draws the graph (owner -> entity). The
// profile preview of the same tile then leaves its own graph out.
const PROFILE_GRAPH = { owners: new Map(), listeners: new Set() };
function claimGraph(owner, entity) {
  if (PROFILE_GRAPH.owners.get(owner) === entity) return;
  PROFILE_GRAPH.owners.set(owner, entity);
  for (const fn of [...PROFILE_GRAPH.listeners]) fn();
}
function releaseGraph(owner) {
  if (!PROFILE_GRAPH.owners.delete(owner)) return;
  for (const fn of [...PROFILE_GRAPH.listeners]) fn();
}
// The card an element stands in: its nearest ``ha-card``, else the first
// ancestor that is no card feature wrapper.
function tileOf(el) {
  let first = null;
  for (let n = composedParent(el); n; n = composedParent(n)) {
    if (n.localName === "ha-card") return n;
    if (!first && n.nodeType === 1 && n.localName !== "hui-card-feature" && !String(n.localName).startsWith("coffee-assistant-")) first = n;
  }
  return first;
}
function graphElsewhere(preview) {
  const id = preview._entityId();
  if (!PROFILE_GRAPH.owners.size || !id) return false;
  const tile = tileOf(preview);
  return [...PROFILE_GRAPH.owners].some(([owner, entity]) => entity === id && tile && tileOf(owner) === tile);
}

// What the extra key of the list loader holds for a profile select: the
// brew method and the chosen recipe (its modified fields change when a value
// is set by hand elsewhere).
function pourListKey(hass, context) {
  const rid = findRecipeSelect(hass, context);
  const rst = rid && hass ? hass.states[rid] : null;
  const ra = (rst && rst.attributes) || {};
  const id = context && context.entity_id;
  const st = hass && id ? hass.states[id] : null;
  return [((st && st.attributes) || {}).method ?? "", rst ? rst.state : "", ra.recipe_id ?? "", (ra.modified_fields || []).join("\u0001")].join("\u0002");
}

// The ``recipes`` answer of a scale for a tile feature, refetched when the
// recipe select changes (chosen recipe, options, where it is modified).
// unavailable / unknown fetch nothing and keep what is known. A failed
// fetch is retried on a later sync with a growing pause.
class RecipeListLoader {
  constructor(onChange) {
    this.data = null;
    this.key = null;
    this.rid = null;
    this.token = 0;
    this.failures = 0;
    this.retryAt = null;
    this.onChange = onChange;
  }

  sync(hass, rid, language, wanted = () => true, extra = "") {
    if (rid !== this.rid) {
      this.rid = rid;
      this.data = null;
      this.key = null;
      this.token++;
    }
    const st = rid && hass ? hass.states[rid] : null;
    if (!st || !isKnownState(st) || !wanted(st)) return;
    const a = st.attributes || {};
    const key = [rid, st.state, a.recipe_id ?? "", (a.options || []).join("\u0001"),
      (a.modified_fields || []).join("\u0001"), language || "", extra].join("\u0000");
    if (key !== this.key) {
      this.key = key;
      this.failures = 0;
      this._fetch(hass, rid, language, key);
    } else if (this.retryAt != null && Date.now() >= this.retryAt) {
      this._fetch(hass, rid, language, key);
    }
  }

  async _fetch(hass, rid, language, key) {
    const token = ++this.token;
    this.retryAt = null;
    let res = null;
    try {
      res = await hass.callWS({ type: `${DOMAIN}/recipes`, entity_id: rid, language });
    } catch (_err) {
      res = null;
    }
    if (token !== this.token || key !== this.key) return;
    if (res && Array.isArray(res.recipes)) {
      this.failures = 0;
      this.data = res;
      this.onChange(res);
    } else {
      this.failures++;
      this.retryAt = Date.now() + Math.min(PREVIEW_RETRY_MAX_MS, PREVIEW_RETRY_MS * 2 ** (this.failures - 1));
    }
  }
}

// The first candidate with a state, or null.
function pickBean(hass, candidates) {
  const states = hass && hass.states;
  return (states && candidates.find((eid) => states[eid])) || null;
}

// The bean select of the scale a card context belongs to, or null.
function findBeanSelect(hass, context, config) {
  return pickBean(hass, beanCandidates(hass, context, config));
}

// Whether a bean select only offers "none" (no bean profiles yet: the
// integration's placeholder option). Unavailable (no options): false.
function beanNoneOnly(stateObj) {
  const opts = stateObj && stateObj.attributes && stateObj.attributes.options;
  return Array.isArray(opts) && !opts.some((o) => o !== "none");
}

// Hides a tile feature completely: its own host and the hui-card-feature
// wrapper around it (else the wrapper stays a grid/flex item and the card
// features' gap leaves an empty row). The wrapper's display is put back on
// showing again, on leaving it, or without a wrapper nothing else changes.
// shown: the host's display while visible.
function setFeatureHidden(el, hidden, shown = "") {
  el._featureHidden = hidden;
  el._featureShown = shown;
  if (el.style) el.style.display = hidden ? "none" : shown;
  const root = el.getRootNode ? el.getRootNode() : null;
  const host = root && root.host;
  const wrap = host && host.localName === "hui-card-feature" && host.style ? host : null;
  if (el._hiddenWrap && el._hiddenWrap !== wrap) restoreFeatureWrapper(el);
  if (!wrap) return;
  if (hidden && el._hiddenWrap !== wrap) {
    el._wrapDisplay = wrap.style.display;
    wrap.style.display = "none";
    el._hiddenWrap = wrap;
  } else if (!hidden && el._hiddenWrap === wrap) {
    restoreFeatureWrapper(el);
  }
}

function restoreFeatureWrapper(el) {
  if (!el._hiddenWrap) return;
  el._hiddenWrap.style.display = el._wrapDisplay || "";
  el._hiddenWrap = null;
  el._wrapDisplay = undefined;
}

// Places the end criteria chips: each centred on its x, kept inside
// [0, width]; overlapping neighbours are moved apart (each by half the
// overlap, inside the edges), but never further than half their width
// from their border. What does not fit that way is left out whole, never
// shortened (a chip without its duration would claim the phase ends only
// at its exit): first the end chip (``end``: the shot's end), then the
// latest chip that is still in conflict. items: [{x, parts, end?}] in x
// order.
// Chip items of a preview (shared by the tile and the editor): at every
// phase end the criteria that end it; at the right end an open last
// phase's own exits and, when the auto-stop has a target (``target``), the
// shot's end: the generic target weight, or (1.0.0b3) the profile's own
// target ``stopText(stop)`` when its last phase ends the shot (``stop``:
// its stop exits, which then leave the last phase's own chip). A closed
// last phase (a maximum of up to 60 s) carries that target in its own chip
// ("Target 1 : 3 / 60 s"): one chip at its end, not two that would collide.
function previewChipItems(preview, x, o) {
  const items = [];
  const last = [];
  const stop = o.target && Array.isArray(o.stop) ? o.stop : [];
  const n = preview.phases.length;
  let merged = false;
  preview.phases.forEach((ph, i) => {
    const isLast = stop.length && i === n - 1;
    const own = isLast
      ? { ...ph, targets: (ph.targets || []).filter((tg) => !isStopExit(tg, stop)) }
      : ph;
    if (ph.open) last.push(...o.criteria(own));
    else if (isLast) {
      items.push({ x: x(ph.t1), parts: [o.stopText(stop), ...o.criteria(own)] });
      merged = true;
    } else if (i === n - 1 && o.target && !stop.length) {
      // 1.1.4b4: a closed last phase ends the shot (nothing follows it): the
      // generic target weight shares its chip.
      items.push({ x: x(ph.t1), parts: [o.targetWeight, ...o.criteria(own)] });
      merged = true;
    } else items.push({ x: x(ph.t1), parts: o.criteria(own) });
  });
  if (o.target && !merged) last.push(stop.length ? o.stopText(stop) : o.targetWeight);
  if (last.length) items.push({ x: x(preview.tMax), parts: last, end: true });
  return items.filter((it) => it.parts.length);
}

function layoutChips(items, width) {
  const chips = items.map((it) => ({
    x: it.x, end: !!it.end, text: it.parts.join(" / "),
    width: it.parts.join(" / ").length * PREVIEW_CHAR_W + PREVIEW_CHIP_PAD,
  }));
  for (;;) {
    if (!chips.length) return [];
    const placed = chips.map((c) => ({ ...c, left: Math.min(Math.max(0, c.x - c.width / 2), width - c.width) }));
    // Overlapping neighbours share the move (half each), inside the edges,
    // until nothing overlaps (or nothing moves any more).
    for (let round = 0; round < 100; round++) {
      let moved = false;
      for (let i = 1; i < placed.length; i++) {
        const a = placed[i - 1];
        const b = placed[i];
        const overlap = a.left + a.width + PREVIEW_CHIP_GAP - b.left;
        if (overlap <= 1e-6) continue;
        const aLeft = Math.max(0, a.left - overlap / 2);
        const bLeft = Math.min(width - b.width, b.left + overlap / 2);
        if (aLeft !== a.left || bLeft !== b.left) moved = true;
        a.left = aLeft;
        b.left = bLeft;
      }
      if (!moved) break;
    }
    const overlaps = (i) => i > 0
      && placed[i - 1].left + placed[i - 1].width + PREVIEW_CHIP_GAP - placed[i].left > 1e-6;
    const bad = placed.map((c, i) => c.left < -1e-6 || c.width > width + 1e-6 || overlaps(i)
      || Math.abs(c.left + c.width / 2 - c.x) > c.width / 2 + 1e-6);
    if (!bad.some(Boolean)) {
      return placed.map((c) => ({ text: c.text, left: Math.max(0, c.left), width: c.width, x: c.x }));
    }
    const end = chips.findIndex((c) => c.end);
    if (end >= 0) chips.splice(end, 1);
    else chips.splice(bad.lastIndexOf(true), 1);
  }
}

const ICON_MINUS = "M19,13H5V11H19V13Z";
const ICON_PLUS = "M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z";

// ---------------------------------------------------------------- hold
// 1.1.3b5: holding a − / + repeats its step until the finger lets go (one
// helper for every stepper of the tile and the profile editor, D420-D424).
// A short press is one step, taken when the finger lifts (as the click did);
// from HOLD_DELAY_MS on the step repeats every HOLD_INTERVAL_MS, from
// HOLD_FAST_AFTER_MS of holding every HOLD_FAST_INTERVAL_MS. The hold follows
// the finger, not the button: the cards redraw (and replace the button) at
// each step, so the end is found on the window.
const HOLD_DELAY_MS = 400; // first repeat (a tap is shorter)
const HOLD_INTERVAL_MS = 100; // ~10 steps/s
const HOLD_FAST_AFTER_MS = 1500; // held this long: faster
const HOLD_FAST_INTERVAL_MS = 40; // ~25 steps/s
const HOLD_MOVE_PX = 24; // the finger slid this far: not a hold
const HOLD_CLICK_GUARD_MS = 500; // after a press: the click of that press is still ours

// ``bind(root, {match(ev) -> button|null, begin(button) -> {step, end}|null})``:
// ``step(repeating)`` does one step and returns false when nothing more can
// change (the hold ends; ``repeating``: not the tap's step); ``end(repeated)`` is called once when the press ends
// (``repeated``: it was a hold, or a tap that stepped) so the card can send.
class StepHold {
  constructor() {
    this._run = null;
    this._pressed = false; // a pointer press was seen: its click is ours
    this._off = null;
  }

  get active() {
    return !!this._run;
  }

  bind(root, opts) {
    if (!root || !root.addEventListener) return;
    root.addEventListener("pointerdown", (ev) => this._down(ev, opts));
    root.addEventListener("click", (ev) => this._click(ev, opts));
    // Long press on a touch screen: no context menu / callout.
    root.addEventListener("contextmenu", (ev) => {
      if (opts.match(ev) && ev.preventDefault) ev.preventDefault();
    });
  }

  _down(ev, opts) {
    if (this._run || !ev || ev.isPrimary === false || (ev.button != null && ev.button > 0)) return;
    const btn = opts.match(ev);
    if (!btn || btn.disabled) return;
    const act = opts.begin(btn);
    if (!act) return;
    this._pressed = true;
    clearTimeout(this._guard);
    this._guard = null;
    if (this._liftOff) this._liftOff();
    const run = { act, btn, repeated: false, held: 0, timer: null, x: ev.clientX, y: ev.clientY, id: ev.pointerId };
    this._run = run;
    const on = (target, type, fn) => {
      if (target && target.addEventListener) target.addEventListener(type, fn, true);
      return () => target && target.removeEventListener && target.removeEventListener(type, fn, true);
    };
    // The window's own events only: ``blur`` does not bubble but is captured
    // from every element, and a redraw that removes the focused (pressed)
    // button fires one on it. Pointer events of another pointer (a second
    // finger) are not this press's.
    const mine = (e) => !e || e.pointerId == null || run.id == null || e.pointerId === run.id;
    const offs = [
      on(globalThis, "pointerup", (e) => { if (mine(e)) this._release(); }),
      on(globalThis, "pointercancel", (e) => { if (mine(e)) this._abort(true); }),
      on(globalThis, "blur", (e) => { if (!e || e.target == null || e.target === globalThis) this._abort(); }),
      on(globalThis, "pointermove", (e) => {
        if (Math.hypot((e.clientX ?? run.x) - run.x, (e.clientY ?? run.y) - run.y) > HOLD_MOVE_PX) this._abort();
      }),
      on(globalThis.document, "visibilitychange", () => {
        if (globalThis.document && globalThis.document.hidden) this._abort();
      }),
    ];
    // Left the button (mouse) or lost the pointer: only while it is still
    // the pressed one; a redraw that replaced it is not a leave.
    for (const type of ["pointerleave", "lostpointercapture"]) {
      if (btn.addEventListener) {
        const fn = (e) => {
          if (this._run === run && btn.isConnected !== false && (type !== "pointerleave" || !e || e.pointerType === "mouse")) this._abort();
        };
        btn.addEventListener(type, fn);
        offs.push(() => btn.removeEventListener && btn.removeEventListener(type, fn));
      }
    }
    this._off = () => offs.forEach((f) => f());
    run.timer = setTimeout(() => this._tick(run, HOLD_DELAY_MS), HOLD_DELAY_MS);
  }

  _tick(run, waited) {
    if (this._run !== run) return;
    run.timer = null;
    run.held += waited;
    run.repeated = true;
    if (run.act.step(true) === false) {
      this._finish(true);
      return;
    }
    const wait = run.held >= HOLD_FAST_AFTER_MS ? HOLD_FAST_INTERVAL_MS : HOLD_INTERVAL_MS;
    run.timer = setTimeout(() => this._tick(run, wait), wait);
  }

  _release() {
    const run = this._run;
    if (!run) return;
    if (!run.repeated) run.act.step(false); // a tap: the one step
    this._finish(true, true);
  }

  // The press did not end in a lift (cancel, left, hidden, disconnected):
  // a tap that never stepped is dropped; a hold keeps what was shown.
  _abort(lifted = false) {
    const run = this._run;
    if (!run) return;
    this._finish(run.repeated, lifted);
  }

  stop() {
    this._abort();
    if (this._liftOff) this._liftOff();
    clearTimeout(this._guard);
    this._guard = null;
    this._pressed = false;
  }

  // ``lifted``: the finger is up already (its click, if any, follows at
  // once). Otherwise (a limit, sliding away, blur) the finger may still be
  // down and its click comes after the real lift, however late.
  _finish(notify, lifted = false) {
    const run = this._run;
    this._run = null;
    if (!run) return;
    if (run.timer) clearTimeout(run.timer);
    run.timer = null;
    if (this._off) this._off();
    this._off = null;
    if (lifted) this._armGuard();
    else this._armOnLift();
    if (notify) run.act.end(true);
  }

  // The claim on the press's click ends shortly after the lift: without a
  // click (cancel, the button replaced) a later click is not this press's.
  _armGuard() {
    clearTimeout(this._guard);
    this._guard = setTimeout(() => { this._pressed = false; this._guard = null; }, HOLD_CLICK_GUARD_MS);
  }

  _armOnLift() {
    if (this._liftOff) this._liftOff();
    const g = globalThis;
    if (!g.addEventListener) {
      this._armGuard();
      return;
    }
    const fn = () => {
      this._liftOff();
      this._armGuard();
    };
    this._liftOff = () => {
      g.removeEventListener("pointerup", fn, true);
      g.removeEventListener("pointercancel", fn, true);
      this._liftOff = null;
    };
    g.addEventListener("pointerup", fn, true);
    g.addEventListener("pointercancel", fn, true);
  }

  _click(ev, opts) {
    const btn = opts.match(ev);
    if (!btn) return;
    if (ev.stopPropagation) ev.stopPropagation();
    // The click of a press already handled on pointerdown/up: nothing more.
    // (A keyboard or assistive click has no pointer press: detail 0.)
    if (this._pressed && ev.detail > 0) {
      this._pressed = false;
      return;
    }
    this._pressed = false;
    // A click without the lift (no pointerup seen) ends the press quietly.
    this._finish(false, true);
    const act = opts.begin(btn);
    if (!act) return;
    act.step(false);
    act.end(true);
  }
}

class CoffeeAssistantProfilePreview extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = null;
    this._hass = null;
    this._context = null;
    this._def = null; // websocket result
    this._key = null; // what the definition was fetched for
    this._token = 0;
    this._width = 0;
    this._pending = {}; // entity id -> {value sent, for: the state object it was sent from}
    this._lastHeight = 0;
    this._pumpMinEntity = null; // from the first definition (refetch key)
    this._loading = false;
    this._failures = 0;
    this._retryAt = null; // a failed fetch: retry from this time (ms)
    this._html = null;
    // 1.1.1b2: the height the hint line reserves (no text) while another
    // profile's definition loads: {timer}, or null.
    this._hold = null;
    // Decision 0095: the instance inside the profile button draws only the
    // graph (no rows, publishes nothing).
    this._graphOnly = false;
    this._onGraph = null;
    this._hasGraph = false;
    this._hadGraph = false;
    this._relayout = () => this._render();
    // 1.0.2b2: the adjustable profile values being tapped, by key:
    // {wanted, timer, inflight, server, own: [values we sent]}.
    this._pv = {};
    this._identity = null; // profile + recipe the taps belong to
    // 1.1.0: the scale's recipes (a pour-over recipe replaces the pump
    // profile preview); its taps live in ``_pv`` under "pour:<key>".
    this._rl = new RecipeListLoader(() => this._onRecipeList());
    // 1.1.3b5: − / + : a tap is one step, holding repeats (StepHold).
    this._press = new StepHold();
    this._press.bind(this.shadowRoot, {
      match: (ev) => (ev.target && ev.target.closest ? ev.target.closest("[data-step]") : null),
      begin: (btn) => this._pressAct(btn),
    });
    // Deferred sends of the held main/ratio buttons: {entity: value}.
    this._sendLater = {};
  }

  // What a press of one − / + does: ``step`` shows the next value (false:
  // nothing more to step), ``end`` sends what the finger left (the recipe
  // values are sent by their own debounce, so their end is a no-op).
  _pressAct(btn) {
    const dir = Number(btn.dataset.step);
    const target = btn.dataset.target || "main";
    const noop = () => {};
    if (target.startsWith("param:")) return { step: () => this._stepParam(dir, target.slice(6)), end: noop };
    if (target.startsWith("pour:")) return { step: () => this._stepPour(dir, target.slice(5)), end: noop };
    return { step: () => this._step(dir, target, true), end: () => this._flushSteps() };
  }

  static getStubConfig() {
    return { type: "custom:coffee-assistant-profile-preview" };
  }

  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    this._config = config;
    this._update();
  }

  set hass(hass) {
    this._hass = hass;
    // Not affected by this update (no state of ours changed): nothing to do.
    // (A failed fetch waiting for its retry goes on at any update.)
    if (this._retryAt == null && (!this._rl || this._rl.retryAt == null) && !hassMoved(this, hass, this._hassExtra())) return;
    this._update();
  }

  // The entities of the definition that are no entities of this integration's registry list.
  _hassExtra() {
    const d = this._def;
    const ids = [];
    if (this._pumpMinEntity) ids.push(this._pumpMinEntity);
    if (d) for (const k of ["ratio_entity", "target_time_entity", "standard_power_entity"]) if (typeof d[k] === "string") ids.push(d[k]);
    return ids;
  }

  get hass() {
    return this._hass;
  }

  set context(context) {
    this._context = context;
    this._update();
  }

  // Before the context API (older Home Assistant): the entity's state.
  set stateObj(stateObj) {
    if (!this._context && stateObj) this._context = { entity_id: stateObj.entity_id };
    this._update();
  }

  connectedCallback() {
    if (!this._resize && typeof ResizeObserver !== "undefined") {
      this._resize = new ResizeObserver((entries) => {
        const w = Math.round(entries[0].contentRect.width);
        if (w && w !== this._width) {
          this._width = w;
          this._render();
        }
      });
      this._resize.observe(this);
    }
    // The wrapper is known only now (hidden before it was attached).
    if (this._featureHidden != null) setFeatureHidden(this, this._featureHidden, this._featureShown);
    if (this._graphOnly) {
      // A ratio tapped in the preview shows in the button's water course.
      RECIPE_SHARED.listeners.add(this._relayout);
      return;
    }
    PROFILE_GRAPH.listeners.add(this._relayout);
    if (PROFILE_GRAPH.owners.size) this._render();
    // Back on the page: publish the Brew Ratio again.
    this._espGone = false;
    const p = this._espShared;
    if (p) publishEspressoRatio(this, p.eid, p.label, p.basis);
  }

  disconnectedCallback() {
    PROFILE_GRAPH.listeners.delete(this._relayout);
    if (this._graphOnly) RECIPE_SHARED.listeners.delete(this._relayout);
    // A hold under way ends (its timer goes; what was shown is sent).
    if (this._press) this._press.stop();
    this._flushSteps();
    if (this._resize) this._resize.disconnect();
    this._resize = null;
    // The Brew Ratio is no longer shown: withdraw it for the hint line.
    this._espGone = true;
    // A hold ends with the leave: coming back must not publish the old value
    // again, as its timer is gone (the next render decides).
    if (this._hold && this._espShared) this._espShared = { ...this._espShared, basis: null };
    this._endHold();
    if (this._espShared) withdrawEspressoRatio(this, this._espShared.eid);
    // Taps still waiting are sent now (the tile is leaving), not lost.
    for (const key of Object.keys(this._pv)) {
      const p = this._pv[key];
      if (p && p.timer) {
        clearTimeout(p.timer);
        this._sendParam(key);
      }
    }
    restoreFeatureWrapper(this);
  }

  _t(key) {
    return STRINGS[lang(this._hass)][key] || STRINGS.en[key] || key;
  }

  _entityId() {
    return this._context && this._context.entity_id;
  }

  // Refetch when the entity, the selected profile, its definition
  // (revision: a profile imported over it), the profile list or the pump
  // minimum change.
  _fetchKey() {
    const id = this._entityId();
    const st = this._hass && id ? this._hass.states[id] : null;
    if (!st) return null;
    const a = st.attributes || {};
    const minId = this._pumpMinEntity;
    const pumpMin = minId && this._hass.states[minId] ? this._hass.states[minId].state : "";
    const options = a.options || [];
    // 1.0.2b2: the chosen recipe and where it differs (the adjustable
    // values come with the definition).
    const rid = findRecipeSelect(this._hass, this._context);
    const rst = rid ? this._hass.states[rid] : null;
    const ra = (rst && rst.attributes) || {};
    const recipeKey = rst
      ? [rst.state, ra.recipe_id ?? "", (ra.modified_fields || []).join("\u0001")].join("\u0002")
      : "";
    // The language too: the phase names come translated (0.7.0b5).
    return [id, st.state, a.profile_revision ?? "", options.join("\u0001"), pumpMin, this._language() || "", recipeKey]
      .join("\u0000");
  }

  // The frontend's language (the user's profile first).
  _language() {
    const h = this._hass;
    return (h && ((h.locale && h.locale.language) || h.language)) || undefined;
  }

  _update() {
    if (!this._hass || !this._config || !this._entityId()) {
      this._render();
      return;
    }
    const key = this._fetchKey();
    this._dropTapsOnSwitch();
    // A pour-over profile chosen (the select's method): its definition comes
    // with the list; a pump profile needs no list.
    this._rl.sync(this._hass, this._entityId(), this._language(), (st) => (st.attributes || {}).method === "pourover", pourListKey(this._hass, this._context));
    if (key !== null && key !== this._key) {
      this._key = key;
      this._failures = 0;
      // Another profile (or entity): its old definition is not shown while
      // the new one loads, a placeholder of the same height instead (no
      // jump). The same profile (pump minimum, list, revision changed) stays until
      // the answer.
      const sel = key.split("\u0000").slice(0, 2).join("\u0000");
      if (sel !== this._defSel) {
        this._def = null;
        this._loading = true;
        this._startHold();
      }
      this._defSel = sel;
      this._fetch(key);
    } else if (key !== null && this._retryAt != null && Date.now() >= this._retryAt) {
      // A failed fetch is retried on a later update, with a growing pause.
      this._fetch(key);
    }
    this._render();
  }

  // 1.1.1b2: another profile loads. The hint line shows no value then (the
  // old one may be wrong for the new profile), but it keeps its height: an
  // empty placeholder, so the tile does not jump twice. Only the loaded
  // definition decides after that. A failed fetch ends the reserve at once
  // (``_fetch``); a fetch that never answers ends it after HOLD_MS.
  _startHold() {
    const was = this._espShared;
    const eid = this._entityId();
    if (!(was && was.eid === eid && was.basis && !this._espGone)) return;
    this._endHold();
    const hold = { timer: null };
    // The kind of line shown before the switch ("ratio" or "weight"); a second
    // switch while loading keeps the first one's kind.
    hold.was = was.basis.kind === "reserve" ? was.basis.was : was.basis.kind;
    hold.timer = setTimeout(() => {
      if (this._hold !== hold) return;
      this._hold = null;
      this._render();
    }, CoffeeAssistantProfilePreview.HOLD_MS);
    this._hold = hold;
  }

  _endHold() {
    if (this._hold && this._hold.timer) clearTimeout(this._hold.timer);
    this._hold = null;
  }

  // Another recipe or profile chosen: taps still waiting belonged to the
  // old one and are dropped (never sent to the new one), before its
  // definition is there.
  _dropTapsOnSwitch() {
    const id = this._entityId();
    const st = this._hass && id ? this._hass.states[id] : null;
    const rid = findRecipeSelect(this._hass, this._context);
    const rst = rid ? this._hass.states[rid] : null;
    const ra = (rst && rst.attributes) || {};
    // unavailable / unknown is not knowing, not a switch (Reload): the last
    // known value stays, only a change between known values drops the taps.
    const prev = this._identParts || [];
    const parts = [
      id,
      st ? (isKnownState(st) ? st.state : (prev[1] ?? "")) : "",
      rst ? (isKnownState(rst) ? (ra.recipe_id ?? rst.state) : (prev[2] ?? "")) : "",
    ];
    this._identParts = parts;
    const ident = parts.join("\u0000");
    if (this._identity != null && ident !== this._identity) {
      for (const k of Object.keys(this._pv)) {
        if (this._pv[k].timer) clearTimeout(this._pv[k].timer);
        delete this._pv[k];
      }
    }
    this._identity = ident;
  }

  // The recipe or profile select is unavailable / unknown: nothing is sent
  // meanwhile (a tap waits).
  _selectsUnknown() {
    const h = this._hass;
    if (!h) return false;
    const id = this._entityId();
    const rid = findRecipeSelect(h, this._context);
    return [id && h.states[id], rid && h.states[rid]].some((s) => s && !isKnownState(s));
  }

  // The loaded definition belongs to another recipe than the chosen one (a
  // recipe was just switched, the new definition is still on its way): its
  // values are not adjustable (the select's recipe_id is the id the profile
  // answer carries as recipe.id).
  _defStale() {
    if (!(this._def && this._def.recipe)) return false;
    const rid = findRecipeSelect(this._hass, this._context);
    if (!rid) return false;
    const st = this._hass.states[rid];
    // unavailable / unknown: the last known id counts.
    if (st && isKnownState(st)) this._curRecipeId = (st.attributes || {}).recipe_id ?? null;
    if (this._curRecipeId === undefined) return false;
    return String(this._curRecipeId ?? "") !== String(this._def.recipe.id);
  }

  async _fetch(key) {
    const token = ++this._token;
    this._retryAt = null;
    const id = this._entityId();
    const st = this._hass.states[id];
    let def = null;
    let failed = false;
    try {
      def = await this._hass.callWS({
        type: `${DOMAIN}/profile`,
        entity_id: id,
        label: st ? st.state : undefined,
        // Built-in profile and phase names in the frontend's language.
        language: this._language(),
      });
    } catch (_err) {
      failed = true; // unknown profile, scale not loaded, connection lost
    }
    // A newer fetch (or a newer selection) wins, in any answer order.
    if (token !== this._token || key !== this._key) return;
    this._loading = false;
    this._endHold();
    if (failed) {
      this._failures = (this._failures || 0) + 1;
      this._retryAt = Date.now() + Math.min(
        PREVIEW_RETRY_MAX_MS, PREVIEW_RETRY_MS * 2 ** (this._failures - 1));
      this._def = null;
    } else {
      this._failures = 0;
      this._def = def;
      this._reconcileParams(def);
      if (def && def.pump_min_entity !== this._pumpMinEntity) {
        // The pump minimum entity is known now: key it in (no refetch).
        this._pumpMinEntity = def.pump_min_entity;
        this._key = this._fetchKey();
      }
    }
    this._render();
  }

  // What the feature shows: {mode: "graph", preview} | {mode: "target"} |
  // {mode: "standard"} (0.7.0b4: the Standard power instead of a flat
  // line), each with the brew ratio row when its number exists; null:
  // nothing (no definition; Zielzeit/Standard without their number).
  _view() {
    const def = this._def;
    if (!def || !def.profile) return null;
    const preview = profilePreview(def.profile, def.full_flow, def.pump_min, def.model_min, def.max_pressure);
    if (!preview) return null;
    const ratio = this._numberState(def.ratio_entity);
    let view;
    if (preview.kind === "target") {
      const st = this._numberState(def.target_time_entity);
      view = st ? { mode: "target", entity: def.target_time_entity, state: st } : null;
    } else if (def.profile.standard) {
      const st = this._numberState(def.standard_power_entity);
      view = st ? { mode: "standard", entity: def.standard_power_entity, state: st } : null;
    } else {
      view = { mode: "graph", preview };
    }
    // Zielzeit/Standard without their number: the ratio row alone.
    if (!view) view = ratio ? { mode: "none" } : null;
    if (!view) return null;
    // 1.0.0b3: a profile whose last phase ends the shot (weight or ratio
    // exit) while the auto-stop has a target (a machine switch): its target,
    // read-only, instead of the Brew Ratio row.
    // 1.0.0b4: an own profile without such an exit is stopped by hand
    // (``manual_stop``): no Brew Ratio applies, a read-only "Manual" row.
    const stop = this._flag("auto_stop_target") ? stopExits(def.profile) : [];
    if (def.profile.manual_stop) view.manual = true;
    else if (stop.length) view.stop = stop;
    else if (ratio) view.ratio = { entity: def.ratio_entity, state: ratio };
    // 1.0.2b2: the profile's adjustable values, one row each; when they
    // cover every stop exit, the "Target" rows replace the read-only one.
    const details = Array.isArray(def.param_details) ? def.param_details : [];
    const stopRows = details.filter((d) => d.stop);
    const covered = stopTargetKeys(def, this._flag("auto_stop_target")).length > 0;
    view.params = details.filter((d) => !(covered && d.stop));
    view.stopParams = covered ? stopRows : [];
    if (covered) delete view.stop;
    return view;
  }

  // What the recipe tile's yield line is made from (1.1.1b2), decided where
  // the rows are decided: the Brew Ratio row (the shown ratio), or exactly
  // one effective stop exit (the auto-stop has a target, not a manual stop):
  // its running value (the "Target" row with taps, else the profile's), a
  // ratio exit as "ratio", a weight exit as "weight". Else null.
  _yieldBasis(view) {
    if (view.ratio) return { kind: "ratio", value: this._shownValue(view.ratio.entity, view.ratio.state) };
    const def = this._def;
    if (!def || !def.profile || view.manual || !this._flag("auto_stop_target")) return null;
    const exits = stopExits(def.profile);
    if (exits.length !== 1 || !(view.stop || (view.stopParams || []).length === 1)) return null;
    const e = exits[0];
    const kind = e.type === "ratio" ? "ratio" : e.type === "volumetric" ? "weight" : null;
    if (!kind) return null;
    const row = (view.stopParams || [])[0];
    return { kind, value: row ? this._paramValue(row) : Number(e.value) };
  }

  _numberState(id) {
    return id && this._hass ? this._hass.states[id] || null : null;
  }

  // A flag of the integration: the select's attribute (live: mode,
  // options, pump state, auto-stop changes), else the definition's.
  // "pump_controllable": the pump power is really controlled;
  // "auto_stop_target": the auto-stop ends the shot at a target.
  _flag(key) {
    const st = this._hass && this._entityId() ? this._hass.states[this._entityId()] : null;
    const attr = st && st.attributes ? st.attributes[key] : undefined;
    if (typeof attr === "boolean") return attr;
    return !!(this._def && this._def[key]);
  }

  // The graph alone, for the profile button: chips, plot and names, the
  // same size as the preview draws it. While another profile loads an empty
  // place of the same height, never the old picture.
  _renderGraph() {
    const st = this._hass && this._entityId() ? this._hass.states[this._entityId()] : null;
    let html = "";
    let busy = false;
    if (st && (st.attributes || {}).method === "pourover") {
      const pour = this._pourView();
      if (pour && !pour.stale) html = this._pourGraph(pour);
      else busy = !!this._rl && this._rl.retryAt == null;
    } else if (st) {
      const view = this._view();
      if (view) html = view.mode === "graph" ? this._graphHtml(view.preview) : "";
      else busy = this._loading;
    }
    this._hasGraph = !!html || busy;
    if (!html && busy && this._hadGraph) {
      html = `<div class="placeholder" data-role="loading" style="height: ${PREVIEW_CHIP_H + 4 + PREVIEW_GRAPH_H + PREVIEW_NAMES_H}px"></div>`;
    }
    this._hadGraph = !!html;
    setFeatureHidden(this, !html, "block");
    if (html !== this._html) {
      this._html = html;
      this.shadowRoot.innerHTML = html
        ? `<style>${CoffeeAssistantProfilePreview.styles}:host { padding: 0 0 8px; } .graph svg text { stroke: var(--ca-graph-surface); }</style>${html}` : "";
    }
    if (this._onGraph) this._onGraph();
  }

  _render() {
    if (this._graphOnly) {
      this._renderGraph();
      return;
    }
    const omit = graphElsewhere(this);
    const pour = this._pourView();
    const view = pour ? null : this._view();
    // The yield basis for the recipe tile's hint line: the Brew Ratio number,
    // or the single stop target's value; null if the profile has neither;
    // {kind: "reserve", was} while another profile loads (height only, no
    // value; ``was`` = the basis kind of the line shown before the switch).
    const eid = this._entityId();
    if (eid && this._hass) {
      let basis = null;
      if (pour) this._endHold();
      else if (this._hold && !this._def) {
        // Loading: no value, only the reserved height (kind "reserve").
        basis = { kind: "reserve", value: 1, was: this._hold.was };
      } else if (view) {
        basis = this._yieldBasis(view);
      }
      if (basis && !(Number.isFinite(basis.value) && basis.value > 0)) basis = null;
      const est = this._hass.states[eid];
      const label = est ? est.state : null;
      if (this._espShared && this._espShared.eid !== eid) withdrawEspressoRatio(this, this._espShared.eid);
      this._espShared = { eid, label, basis };
      if (!this._espGone) publishEspressoRatio(this, eid, label, basis);
    }
    let html = "";
    if (pour) {
      html = this._pourHtml(pour, omit);
    } else if (view) {
      // 0.9.0: a control whose value differs from the chosen recipe is
      // marked (the recipe select's modified_fields).
      const mod = this._hass ? recipeModified(this._hass, this._context) : new Set();
      let main;
      if (view.mode === "graph") main = omit ? "" : this._graphHtml(view.preview);
      else if (view.mode === "target") {
        main = this._rowHtml("main", view.state, { kind: "time", modified: mod.has("target_shot_time") });
      } else if (view.mode === "standard") {
        main = this._rowHtml("main", view.state, {
          kind: "power", locked: !this._flag("pump_controllable"), modified: mod.has("standard_pump_power"),
        });
      } else main = "";
      const stopKeys = (this._def && this._def.stop_param_keys) || [];
      const ratio = view.manual
        ? this._manualRowHtml()
        : view.stop
        ? this._stopRowHtml(view.stop, stopKeys.some((k) => mod.has(k)))
        : view.ratio
          ? this._rowHtml("ratio", view.ratio.state, { kind: "ratio", modified: mod.has("ratio") })
          : "";
      const params = this._paramsHtml(view, mod);
      html = main || params || ratio ? `<div class="mode-${view.mode}">${main}${params}${ratio}</div>` : "";
    } else if (this._loading && this._html) {
      // Same height as before while the next definition loads.
      html = `<div class="placeholder" data-role="loading" style="height: ${Math.max(0, (this._lastHeight || 46) - PREVIEW_TOP)}px"></div>`;
    }
    // Nothing to show: no height of its own.
    setFeatureHidden(this, !html);
    if (html === this._html) return;
    this._html = html;
    if (pour) this._lastHeight = this._pourHeight(omit);
    else if (view) this._lastHeight = this._heightOf(view, omit);
    this.shadowRoot.innerHTML = html ? `<style>${CoffeeAssistantProfilePreview.styles}</style>${html}` : "";
  }

  // Height of a view (px): stable per kind, whatever the profile. The top
  // padding adds to the tile's own feature gap (more room under the
  // dropdown); the block gap separates the graph or the main row from the
  // ratio row.
  _heightOf(view, omit = false) {
    const main = view.mode === "graph"
      ? omit ? 0 : PREVIEW_CHIP_H + 4 + PREVIEW_GRAPH_H + PREVIEW_NAMES_H
      : view.mode === "none" ? 0 : PREVIEW_ROW_H;
    const row = view.ratio || view.stop || view.manual;
    const n = (view.params || []).length + (view.stopParams || []).length;
    let h = PREVIEW_TOP + main;
    if (n) h += (main ? PREVIEW_BLOCK_GAP : 0) + n * PREVIEW_ROW_H + (n - 1) * PREVIEW_PARAM_GAP;
    if (row) h += (main || n ? PREVIEW_BLOCK_GAP : 0) + PREVIEW_ROW_H;
    return h;
  }

  // ---- 1.0.2b2: the profile's adjustable values (decision 0060) ----

  // A number as text with the decimals it needs (up to two), no trailing
  // zeros ("20 g", "12 s", "12,5 s", "2,1 g/s"): the same as the ratio, the
  // chips and the dialog. The row's value field has a fixed width, so a
  // changing number of digits does not move anything.
  _paramNum(v) {
    return this._num(Math.round(v * 100) / 100);
  }

  _paramText(d, v) {
    const n = this._paramNum(v);
    if (d.target_type === "ratio") return `1 : ${this._num(Math.round(v * 100) / 100)}`;
    return d.unit ? `${n} ${d.unit}` : n;
  }

  // The field's name; an exit carries its operator ("Exit weight ≥" /
  // "Exit weight ≤"), so two exits of a phase can be told apart (the
  // operator from the definition's phase). A stop exit shown as "Target"
  // row does not come here (``_paramRowHtml``).
  _paramLabel(d) {
    if (d.field === "target") {
      const name = this._t(d.target_type === "flow" ? "param_field_target_flow" : d.target_type === "pressure" ? "param_field_target_pressure" : d.target_type === "ratio" ? "param_field_ratio" : "param_field_volumetric");
      const phase = this._def && this._def.profile && (this._def.profile.phases || [])[d.phase];
      const tg = phase && (phase.targets || [])[d.target_index];
      return tg ? `${name} ${tg.operator === "lte" ? "≤" : "≥"}` : name;
    }
    return this._t(`param_field_${d.field}`);
  }

  _toast(message) {
    if (typeof this.dispatchEvent !== "function" || typeof CustomEvent === "undefined") return;
    this.dispatchEvent(new CustomEvent("hass-notification", {
      detail: { message }, bubbles: true, composed: true,
    }));
  }

  // The value shown: a tapped one until the server has it, else the
  // server's last answer, else the definition's.
  _paramValue(d) {
    const p = this._pv[d.key];
    if (p && p.wanted != null) return p.wanted;
    if (p && p.server != null) return p.server;
    return Number(d.value);
  }

  // One − value + row (a recipe is chosen) or a read-only one.
  _paramRowHtml(d, view, mod, stop) {
    const editable = !!(this._def && this._def.recipe);
    const stale = editable && this._defStale();
    const field = stop ? this._t("preview_label_stop") : this._paramLabel(d);
    const phaseName = stop ? "" : `${d.phase_name || d.phase_key}`;
    const label = phaseName ? `${phaseName} · ${field}` : field;
    const value = this._paramValue(d);
    const rid = findRecipeSelect(this._hass, this._context);
    const modified = editable && (rid ? mod.has(d.key) : !!d.modified);
    const mark = modified ? ` data-modified="true" title="${escapeHtml(this._t("recipe_modified_hint"))}"` : "";
    const cls = `row param${modified ? " modified" : ""}${!editable && stop ? " stop" : ""}`;
    let body;
    if (!editable) {
      body = `<span class="stop-value" data-role="param-value">${escapeHtml(this._paramText(d, value))}</span>`
        + (stop ? `<span class="stop-from">${escapeHtml(this._t("preview_from_profile"))}</span>` : "");
    } else {
      const step = Number(d.step) || 1;
      const icon = (p) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${p}"></path></svg>`;
      const dis = (c) => (c || stale ? ' disabled aria-disabled="true"' : "");
      body = `<div class="number compact" data-role="param">
          <button class="button minus" data-step="-1" data-target="param:${escapeHtml(d.key)}" aria-label="${escapeHtml(this._t("param_dec").replace("{name}", label))}"${dis(value <= Number(d.min) + 1e-9)}>${icon(ICON_MINUS)}</button>
          <span class="value" data-role="param-value">${escapeHtml(this._paramText(d, value))}</span>
          <button class="button plus" data-step="1" data-target="param:${escapeHtml(d.key)}" aria-label="${escapeHtml(this._t("param_inc").replace("{name}", label))}"${dis(value >= Number(d.max) - 1e-9)}>${icon(ICON_PLUS)}</button>
        </div>`;
    }
    return `
      <div class="${cls}" data-role="param-row" data-key="${escapeHtml(d.key)}"${mark}>
        <span class="row-label" title="${escapeHtml(label)}">${phaseName ? `<span class="phase-name">${escapeHtml(phaseName)}</span><span class="phase-sep"> · </span>` : ""}<span class="field-name">${escapeHtml(field)}</span></span>
        ${body}
      </div>`;
  }

  _paramsHtml(view, mod) {
    const rows = [
      ...(view.params || []).map((d) => this._paramRowHtml(d, view, mod, false)),
      ...(view.stopParams || []).map((d) => this._paramRowHtml(d, view, mod, true)),
    ];
    return rows.length ? `<div class="params" data-role="params">${rows.join("")}</div>` : "";
  }

  _paramDetail(key) {
    const list = (this._def && this._def.param_details) || [];
    return list.find((d) => d.key === key) || null;
  }

  // − / + of one adjustable value: shown at once, sent once the taps pause
  // (the tapped value is the one that counts; the answer or the next
  // definition brings the server's value).
  _stepParam(dir, key) {
    const d = this._paramDetail(key);
    if (!d || !this._hass || !(this._def && this._def.recipe) || this._defStale()) return false;
    const step = Number(d.step) || 1;
    const base = this._paramValue(d);
    let next = Math.round((base + dir * step) / step) * step;
    next = Math.min(Number(d.max), Math.max(Number(d.min), next));
    next = Math.round(next * 100) / 100;
    if (Math.abs(next - base) < 1e-9) return false;
    const p = this._pv[key] || (this._pv[key] = { wanted: null, timer: null, inflight: 0, server: null, own: [], known: Number(d.value) });
    p.wanted = next;
    if (p.timer) clearTimeout(p.timer);
    p.timer = setTimeout(() => this._sendParam(key), CoffeeAssistantProfilePreview.PARAM_DEBOUNCE_MS);
    this._render();
    return true;
  }

  _sendParam(key) {
    const p = this._pv[key];
    if (!p) return;
    p.timer = null;
    const value = p.wanted;
    if (value == null || !this._hass) return;
    if (this._selectsUnknown()) {
      p.timer = setTimeout(() => this._sendParam(key), CoffeeAssistantProfilePreview.PARAM_DEBOUNCE_MS);
      return;
    }
    p.inflight++;
    p.own.push(value);
    const done = (fn) => {
      p.inflight--;
      fn();
      // Nothing more tapped or open: the row follows the server again.
      if (!p.timer && !p.inflight) p.wanted = null;
      this._render();
    };
    Promise.resolve(this._hass.callWS({
      type: `${DOMAIN}/recipe/set_param`, entity_id: this._entityId(), key: key.replace(/^pour:/, ""), value,
    })).then(
      (res) => done(() => {
        if (res && res.value != null) {
          p.server = Number(res.value);
          p.own.push(p.server);
        }
      }),
      // Refused: back to the server's value and a readable message (F1-1).
      (err) => done(() => this._toast((err && (err.message || (err.error && err.error.message))) || this._t("param_refused"))),
    );
  }

  // A fresh definition: its values win, except those of our own taps
  // still on their way. A tap not yet sent survives a definition that only
  // changed OTHER values: "from outside" is this very field differing from
  // the server value known so far (p.known).
  _reconcileParams(def) {
    const list = (def && def.param_details) || [];
    this._reconcileTaps((key) => {
      const d = list.find((x) => x.key === key);
      return d ? Number(d.value) : null;
    }, (key) => !key.startsWith("pour:"));
  }

  // ``valueOf(key)``: the fresh server value of a tapped field (null:
  // the field is gone); ``mine(key)``: which taps this answer concerns.
  _reconcileTaps(valueOf, mine) {
    for (const key of Object.keys(this._pv)) {
      if (!mine(key)) continue;
      const p = this._pv[key];
      const v = valueOf(key);
      const ours = v != null && (p.own.some((x) => Math.abs(x - v) < 1e-9)
        || (p.wanted != null && Math.abs(p.wanted - v) < 1e-9));
      const unchanged = v != null && p.known != null && Math.abs(v - p.known) < 1e-9;
      if ((p.timer || p.inflight) && (ours || unchanged)) {
        if (ours) p.server = null;
        if (v != null) p.known = v;
        continue;
      }
      if (p.timer) clearTimeout(p.timer);
      delete this._pv[key];
    }
  }

  // ---- 1.1.0: a pour-over recipe (decision 0061) ----

  // The recipe list arrived: a tap not yet sent survives like those of the
  // profile values, anything else follows the server.
  _onRecipeList() {
    this._reconcileTaps((key) => this._pourServer(key.slice(5)), (key) => key.startsWith("pour:"));
    this._render();
  }

  // The chosen pour-over profile and how its tile is drawn, or null (no
  // list yet, a pump profile: the pump profile preview). ``stale``: the list
  // is still the previous profile's.
  _pourView() {
    return pourSelection(this._hass, this._context, this._rl.data);
  }

  // The server's value of ratio / temperature: as it runs.
  _pourServer(key) {
    const view = this._pourView();
    return view ? pourRunning(view, key) : null;
  }

  _pourValue(view, key) {
    const p = this._pv[`pour:${key}`];
    if (p && p.wanted != null) return p.wanted;
    if (p && p.server != null) return p.server;
    return this._pourServer(key);
  }

  _pourLimits(view, key) {
    const lim = (view.list.pourover_limits || {})[key] || {};
    const dflt = key === "ratio" ? { min: 10, max: 20, step: 0.5 } : { min: 70, max: 100, step: 1 };
    return { min: Number(lim.min ?? dflt.min), max: Number(lim.max ?? dflt.max), step: Number(lim.step ?? dflt.step) };
  }

  _pourHeight(omit = false) {
    const graph = omit ? 0 : PREVIEW_CHIP_H + 4 + PREVIEW_GRAPH_H + PREVIEW_NAMES_H + PREVIEW_BLOCK_GAP;
    return PREVIEW_TOP + graph + 2 * PREVIEW_ROW_H + PREVIEW_PARAM_GAP;
  }

  // The dose the water course is drawn for: the dose number of the tile, null
  // when it has none (the chips then show the share in percent).
  _pourDose() {
    const id = findDoseNumber(this._hass, this._context);
    const st = id && this._hass ? this._hass.states[id] : null;
    const v = st && isKnownState(st) ? Number(st.state) : NaN;
    return Number.isFinite(v) && v > 0 ? v : null;
  }

  // The water course of the profile in the pump preview's parts (chips with
  // the water at the end of each pour, the plot with the target-time band,
  // the names) and below it the rows of ratio and temperature (− value +,
  // like the profile values of decision 0060).
  _pourGraph(view) {
    const profile = view.profile;
    let ratio = this._pourValue(view, "ratio");
    if (this._graphOnly) {
      // The preview of this tile publishes its tapped ratio.
      const shared = RECIPE_SHARED.pour.get(this._entityId());
      if (shared && shared.profile === profile.id && shared.ratio != null) ratio = shared.ratio;
    }
    const dose = this._pourDose();
    const total = dose != null && Number.isFinite(ratio) ? dose * ratio : null;
    const W = this._width || this.clientWidth || 300;
    const H = PREVIEW_GRAPH_H;
    const plotW = Math.max(20, W - 8);
    const model = pourModel(profile, total != null ? total : 100);
    return pourGraphHtml(model, {
      W, H, left: 4, right: 4 + plotW, top: 3, bottom: H - 2,
      fmt: (g) => (total != null ? `${this._paramNum(g)} g` : `${this._paramNum(g)} %`),
      name: (n, short) => (short ? String(n) : this._t("pour_n").replace("{n}", String(n))),
      cls: { graph: "graph", chips: "chips", chip: "chip", names: "phases", name: "phase" },
      axis: null,
    });
  }

  _pourHtml(view, omit = false) {
    const profile = view.profile;
    if (!view.stale) publishPour(this._entityId(), profile.id, this._pourValue(view, "ratio"), this._pourValue(view, "temperature"));
    const graph = omit ? "" : this._pourGraph(view);
    const mod = recipeModified(this._hass, this._context);
    const row = (key, label, text) => {
      const lim = this._pourLimits(view, key);
      const value = this._pourValue(view, key);
      const modified = mod.has(key);
      const mark = modified ? ` data-modified="true" title="${escapeHtml(this._t("recipe_modified_hint"))}"` : "";
      if (!view.fits) {
        return `
      <div class="row param stop" data-role="param-row" data-key="pour:${key}" data-readonly="true">
        <span class="row-label" title="${escapeHtml(label)}"><span class="field-name">${escapeHtml(label)}</span></span>
        <span class="stop-value" data-role="param-value">${escapeHtml(text(value))}</span><span class="stop-from">${escapeHtml(this._t("preview_from_profile"))}</span>
      </div>`;
      }
      const dis = (c) => (c || view.stale ? ' disabled aria-disabled="true"' : "");
      const icon = (path) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"></path></svg>`;
      return `
      <div class="row param${modified ? " modified" : ""}" data-role="param-row" data-key="pour:${key}"${mark}>
        <span class="row-label" title="${escapeHtml(label)}"><span class="field-name">${escapeHtml(label)}</span></span>
        <div class="number compact" data-role="param">
          <button class="button minus" data-step="-1" data-target="pour:${key}" aria-label="${escapeHtml(this._t("param_dec").replace("{name}", label))}"${dis(value <= lim.min + 1e-9)}>${icon(ICON_MINUS)}</button>
          <span class="value" data-role="param-value">${escapeHtml(text(value))}</span>
          <button class="button plus" data-step="1" data-target="pour:${key}" aria-label="${escapeHtml(this._t("param_inc").replace("{name}", label))}"${dis(value >= lim.max - 1e-9)}>${icon(ICON_PLUS)}</button>
        </div>
      </div>`;
    };
    return `<div class="mode-graph" data-role="pour">${graph}<div class="params" data-role="params">${row("ratio", this._t("pour_ratio"), (v) => `1 : ${this._paramNum(v)}`)}${row("temperature", this._t("pour_temperature"), (v) => `${this._paramNum(v)} °C`)}</div></div>`;
  }

  // − / + of ratio or temperature: shown at once, sent when the taps pause
  // (as _stepParam); locked while the list is the previous recipe's.
  _stepPour(dir, key) {
    const view = this._pourView();
    if (!view || view.stale || !view.fits || !this._hass || (key !== "ratio" && key !== "temperature")) return false;
    const lim = this._pourLimits(view, key);
    const base = this._pourValue(view, key);
    if (!Number.isFinite(base)) return false;
    let next = Math.round((base + dir * lim.step) / lim.step) * lim.step;
    next = Math.min(lim.max, Math.max(lim.min, next));
    next = Math.round(next * 100) / 100;
    if (Math.abs(next - base) < 1e-9) return false;
    const pk = `pour:${key}`;
    const p = this._pv[pk] || (this._pv[pk] = { wanted: null, timer: null, inflight: 0, server: null, own: [], known: this._pourServer(key) });
    p.wanted = next;
    if (p.timer) clearTimeout(p.timer);
    p.timer = setTimeout(() => this._sendParam(pk), CoffeeAssistantProfilePreview.PARAM_DEBOUNCE_MS);
    this._render();
    return true;
  }

  // The profile's own target (1.0.0b3), read-only: "Target 1 : 2.7 (from
  // profile)" in place of the Brew Ratio row.
  // ``modified``: the chosen recipe differs in a value of a stop exit.
  _stopRowHtml(stop, modified = false) {
    const value = stopTargetText(stop, (v) => this._num(v), this._t("preview_or"));
    const mark = modified
      ? ` data-modified="true" title="${escapeHtml(this._t("recipe_modified_hint"))}"`
      : "";
    return `
      <div class="row stop${modified ? " modified" : ""}" data-role="stop-row"${mark}>
        <span class="row-label">${escapeHtml(this._t("preview_label_stop"))}</span>
        <span class="stop-value" data-role="stop-target">${escapeHtml(value)}</span>
        <span class="stop-from">${escapeHtml(this._t("preview_from_profile"))}</span>
      </div>`;
  }

  // 1.0.0b4: a profile stopped by hand, read-only, in place of the Brew
  // Ratio row (styled as the profile's own target row).
  _manualRowHtml() {
    return `
      <div class="row stop" data-role="manual-row">
        <span class="row-label">${escapeHtml(this._t("preview_manual"))}</span>
      </div>`;
  }

  _fmt(value, digits) {
    return Number(value).toLocaleString(lang(this._hass), {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
  }

  // A number with as many decimals as it has (up to 2).
  _num(v) {
    const d = Number.isInteger(v) ? 0 : Number.isInteger(Math.round(v * 1000) / 100) ? 1 : 2;
    return this._fmt(v, d);
  }

  // What ends a phase (ProfileRun._exit), for its chip: the exit targets in
  // their order — weight = the cup weight the scale shows (net, after the
  // tare), flow = the scale flow (after the first drops), ratio = x the
  // brew's dose as a weight; "≥" (gte, the default) or "≤" (lte); a weight or
  // ratio exit counts at the second fresh scale frame that meets it, a flow
  // exit when held 1 s; the first met ends the phase — then the duration, which ends it at
  // the latest. The open last phase's cap is not shown (it runs until the
  // shot ends).
  _criteria(ph) {
    return previewCriteria(ph, (v) => this._num(v));
  }

  // Chips: at every phase end the criteria that end it; at the right end
  // an open last phase's own exits and, when the auto-stop has a target,
  // the shot's end at the target weight (without exits and target the shot
  // ends by hand and there is no end chip).
  _chipItems(preview, x) {
    return previewChipItems(preview, x, {
      criteria: (ph) => this._criteria(ph),
      // 1.0.0b4: never a target weight for a profile stopped by hand.
      target: this._flag("auto_stop_target") && !(this._def && this._def.profile && this._def.profile.manual_stop),
      stop: stopExits(this._def && this._def.profile),
      targetWeight: this._t("preview_target_weight"),
      stopText: (stop) => `${this._t("preview_label_stop")} ${stopTargetText(stop, (v) => this._num(v), this._t("preview_or"))}`,
    });
  }

  _graphHtml(preview) {
    const W = this._width || this.clientWidth || 300;
    const H = PREVIEW_GRAPH_H;
    const plotW = Math.max(20, W - 8);
    const top = 3;
    const bottom = H - 2;
    const x = (t) => 4 + (t / preview.tMax) * plotW;
    const y = (p) => bottom - (Math.max(0, Math.min(100, p)) / 100) * (bottom - top);
    const art = previewArt(preview, { x, y, top, bottom, H, num: (v) => this._num(v) });
    // Phase borders: fine ticks, not at the drawing's ends.
    const ticks = preview.phases
      .filter((ph) => ph.t1 < preview.tMax - 1e-9)
      .map((ph) => {
        const xt = x(ph.t1).toFixed(1);
        return `<line x1="${xt}" x2="${xt}" y1="${top}" y2="${H}" stroke="var(--divider-color)" stroke-width="1" data-role="phase-tick"></line>`;
      })
      .join("");
    const chips = layoutChips(this._chipItems(preview, x), W)
      .map((c) => `<span class="chip" data-role="chip" style="left: ${c.left.toFixed(1)}px; width: ${c.width.toFixed(1)}px">${escapeHtml(c.text)}</span>`)
      .join("");
    // Names centred under their section, cut with an ellipsis (CSS); left
    // out where the section is too narrow for a few characters.
    const names = preview.phases
      .map((ph) => {
        const left = x(ph.t0) + PREVIEW_LABEL_PAD;
        const width = x(ph.t1) - x(ph.t0) - 2 * PREVIEW_LABEL_PAD;
        if (width < PREVIEW_LABEL_MIN) return "";
        return `<span class="phase" data-role="phase-label" style="left: ${left.toFixed(1)}px; width: ${width.toFixed(1)}px">${escapeHtml(ph.name)}</span>`;
      })
      .join("");
    return `
      <div class="graph">
        <div class="chips">${chips}</div>
        <svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" aria-hidden="true">
          ${art.defs}
          <line x1="4" x2="${(4 + plotW).toFixed(1)}" y1="${bottom}" y2="${bottom}" stroke="var(--divider-color)" stroke-width="1"></line>
          ${ticks}
          ${art.marks}
        </svg>
        <div class="phases">${names}</div>
      </div>`;
  }

  // The value a number shows: a sent one until the entity's state changes
  // (to it, or by anyone else) or the call fails; else its state.
  _shownValue(id, st) {
    const p = this._pending[id];
    if (p && p.for !== st) delete this._pending[id];
    return this._pending[id] ? this._pending[id].value : Number(st.state);
  }

  // − value + (HA's number buttons, their tokens), compact. opts.kind:
  // "time", "power" (locked: the power is not controlled, fixed 100 %, not
  // operable) or "ratio" ("1 : x").
  _buttonsHtml(role, st, opts) {
    const a = st.attributes || {};
    const locked = !!opts.locked;
    const unavailable = st.state === "unavailable" || st.state === "unknown";
    const current = this._shownValue(st.entity_id, st);
    const step = Number(a.step) || 1;
    const digits = step < 1 ? Math.min(3, String(step).split(".")[1]?.length || 1) : 0;
    let value;
    if (locked) value = "100 %";
    else if (unavailable || !Number.isFinite(current)) value = "–";
    else if (opts.kind === "ratio") value = current > 0 ? `1 : ${this._num(Math.round(current * 100) / 100)}` : this._t("preview_off");
    else value = `${this._fmt(current, digits)}${a.unit_of_measurement ? ` ${escapeHtml(a.unit_of_measurement)}` : ""}`;
    const off = locked || unavailable;
    const dis = (cond) => (off || cond ? ' disabled aria-disabled="true"' : "");
    const atMin = a.min != null && current <= Number(a.min);
    const atMax = a.max != null && current >= Number(a.max);
    const icon = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"></path></svg>`;
    const cls = ["number", "compact", off ? "unavailable" : "", locked ? "locked" : ""]
      .filter(Boolean).join(" ");
    const what = opts.kind;
    return `
      <div class="${cls}" data-role="${role}">
        <button class="button minus" data-step="-1" data-target="${role}" aria-label="${this._t(`preview_dec_${what}`)}"${dis(atMin)}>${icon(ICON_MINUS)}</button>
        <span class="value" data-role="value">${value}</span>
        <button class="button plus" data-step="1" data-target="${role}" aria-label="${this._t(`preview_inc_${what}`)}"${dis(atMax)}>${icon(ICON_PLUS)}</button>
      </div>`;
  }

  // A labelled row: the label right next to the compact − value +, the
  // pair right-aligned; the label outside the grey area (greyed out with
  // a locked input).
  _rowHtml(role, st, opts) {
    const label = this._t(`preview_label_${opts.kind}`);
    const rowRole = role === "ratio" ? "ratio-row" : "main-row";
    const modified = opts.modified
      ? ` data-modified="true" title="${escapeHtml(this._t("recipe_modified_hint"))}"`
      : "";
    return `
      <div class="row${opts.locked ? " locked" : ""}${opts.modified ? " modified" : ""}" data-role="${rowRole}"${modified}>
        <span class="row-label">${escapeHtml(label)}</span>
        ${this._buttonsHtml(role, st, opts)}
      </div>`;
  }

  // − / + : one step, snapped and clamped like HA's number buttons; sent
  // at once (number.set_value). target: "main" (target shot time or
  // Standard power) or "ratio".
  // ``defer`` (a held button, D423): the value is shown at once and sent by
  // ``_flushSteps`` when the finger lets go. Returns false if nothing can
  // be stepped (a hold ends there).
  _step(dir, target = "main", defer = false) {
    const view = this._view();
    if (!view || !this._hass) return false;
    let entity;
    let st;
    if (target === "ratio") {
      if (!view.ratio) return false;
      ({ entity, state: st } = view.ratio);
    } else {
      if (view.mode === "graph") return false;
      if (view.mode === "none") return false;
      if (view.mode === "standard" && !this._flag("pump_controllable")) return false; // locked
      ({ entity, state: st } = view);
    }
    if (st.state === "unavailable" || st.state === "unknown") return false;
    const a = st.attributes || {};
    const base = this._shownValue(entity, st);
    if (!Number.isFinite(base)) return false;
    const step = Number(a.step) || 1;
    let value = Math.round((base + dir * step) / step) * step;
    if (a.min != null) value = Math.max(Number(a.min), value);
    if (a.max != null) value = Math.min(Number(a.max), value);
    value = Number(value.toFixed(6));
    if (value === base) return false;
    this._pending[entity] = { value, for: st };
    this._render();
    if (defer) {
      (this._sendLater || (this._sendLater = {}))[entity] = value;
      return true;
    }
    this._sendNumber(entity, value);
    return true;
  }

  // The values a held button left: one number.set_value each.
  _flushSteps() {
    const later = this._sendLater;
    if (!later) return;
    this._sendLater = {};
    for (const [entity, value] of Object.entries(later)) {
      if (this._hass) this._sendNumber(entity, value);
    }
  }

  _sendNumber(entity, value) {
    const done = this._hass.callService("number", "set_value", { entity_id: entity, value });
    if (done && typeof done.catch === "function") {
      done.catch(() => {
        // Failed: back to the entity's state.
        const p = this._pending[entity];
        if (p && p.value === value) {
          delete this._pending[entity];
          this._render();
        }
      });
    }
  }
}

// Theme tokens only (the graph's yellow is the pump colour token); the
// buttons use the tokens of HA's number buttons (numeric-input feature).
CoffeeAssistantProfilePreview.styles = `
  :host { display: block; width: 100%; padding-top: ${PREVIEW_TOP}px; box-sizing: border-box; }
  .graph { position: relative; display: flex; flex-direction: column; gap: 0; border-radius: var(--feature-border-radius, 12px); }
  .graph svg { display: block; }
  .graph svg text { font-family: var(--ha-font-family-body, inherit); font-size: 10px; fill: var(--primary-text-color); font-variant-numeric: tabular-nums; paint-order: stroke; stroke: var(--card-background-color, var(--ha-card-background, var(--primary-background-color))); stroke-width: 4px; stroke-linejoin: round; }
  .chips { position: relative; height: ${PREVIEW_CHIP_H}px; margin-bottom: 4px; }
  .chip { position: absolute; top: 0; box-sizing: border-box; height: ${PREVIEW_CHIP_H}px; padding: 0 6px; border-radius: 7px; background: color-mix(in srgb, var(--primary-text-color) 9%, transparent); color: var(--secondary-text-color); font-family: var(--ha-font-family-body, inherit); font-size: 10px; line-height: ${PREVIEW_CHIP_H}px; text-align: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-variant-numeric: tabular-nums; }
  .phases { position: relative; height: ${PREVIEW_NAMES_H}px; }
  .phase { position: absolute; top: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: center; font-family: var(--ha-font-family-body, inherit); font-size: var(--ha-font-size-xs, 10px); line-height: ${PREVIEW_NAMES_H}px; color: var(--secondary-text-color); }
  .number { pointer-events: auto; position: relative; display: flex; align-items: center; justify-content: space-between; height: var(--feature-height, 42px); border-radius: var(--feature-border-radius, 12px); overflow: hidden; color: var(--primary-text-color); font-weight: var(--ha-font-weight-medium, 500); }
  .number::before { content: ""; position: absolute; inset: 0; background-color: var(--control-number-buttons-background-color, var(--disabled-color)); opacity: var(--control-number-buttons-background-opacity, 0.2); pointer-events: none; }
  .number.unavailable { color: var(--disabled-text-color, var(--disabled-color)); }
  .number.locked { opacity: 0.6; }
  .number.compact { width: ${PREVIEW_RATIO_W}px; height: ${PREVIEW_ROW_H}px; flex: none; }
  .value { position: relative; flex: 1; text-align: center; font-variant-numeric: tabular-nums; }
  .button { -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; touch-action: manipulation; position: relative; width: 35px; height: 100%; padding: 0; border: none; background: none; color: inherit; cursor: pointer; display: flex; align-items: center; justify-content: center; }
  .button svg { width: 16px; height: 16px; fill: currentColor; }
  .button[disabled] { opacity: 0.4; cursor: not-allowed; }
  .button:focus-visible { outline: 2px solid var(--control-number-buttons-focus-color, var(--secondary-text-color)); outline-offset: -2px; border-radius: var(--feature-border-radius, 12px); }
  .row { display: flex; align-items: center; justify-content: flex-end; gap: 10px; height: ${PREVIEW_ROW_H}px; min-width: 0; }
  .graph + .row, .row + .row { margin-top: ${PREVIEW_BLOCK_GAP}px; }
  .row-label { flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; font-family: var(--ha-font-family-body, inherit); font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; }
  .row.locked .row-label { color: var(--disabled-text-color, var(--disabled-color)); }
  .row.stop { gap: 6px; }
  .stop-value { font-size: 14px; color: var(--primary-text-color); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .stop-from { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; }
  .row.modified .row-label { color: ${WARN_COLOR}; }
  .row.modified .row-label::after { content: " ●"; }
  .row.modified .number { outline: 1px solid ${WARN_COLOR}; outline-offset: -1px; }
  .params { display: flex; flex-direction: column; gap: ${PREVIEW_PARAM_GAP}px; min-width: 0; }
  .graph + .params, .params + .row { margin-top: ${PREVIEW_BLOCK_GAP}px; }
  .params .row + .row { margin-top: 0; }
  .params .row-label { flex: 1 1 auto; display: flex; justify-content: flex-end; }
  .row-label .phase-sep { flex: none; white-space: pre; }
  .row-label .phase-name { flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: pre; }
  .row-label .field-name { flex: none; white-space: nowrap; }
  .params .row.modified .row-label::after { flex: none; white-space: pre; }
`;
CoffeeAssistantProfilePreview.PARAM_DEBOUNCE_MS = PARAM_DEBOUNCE_MS;
CoffeeAssistantProfilePreview.HOLD_MS = PREVIEW_HOLD_MS;

const ICON_COFFEE = "M2,21V19H20V21H2M20,8V5H18V8H20M20,3A2,2 0 0,1 22,5V8A2,2 0 0,1 20,10H18V13A4,4 0 0,1 14,17H8A4,4 0 0,1 4,13V3H20M16,5H6V13A2,2 0 0,0 8,15H14A2,2 0 0,0 16,13V5Z";
// A coffee bean of its own (filled oval, the S-shaped groove cut out: evenodd)
// for the bean dropdown, and mdi:chart-timeline-variant for the profile one.
const ICON_BEAN = "M5.28,18.72A9.5,6.4 -45 1 1 18.72,5.28A9.5,6.4 -45 1 1 5.28,18.72ZM6.90,17.10C12.20,18.16 13.92,7.96 17.10,6.90C11.80,5.84 10.08,16.04 6.90,17.10Z";
const ICON_PROFILE_SELECT = "M3,14L3.5,14.07L8.07,9.5C7.89,8.85 8.06,8.11 8.59,7.59C9.37,6.8 10.63,6.8 11.41,7.59C11.94,8.11 12.11,8.85 11.93,9.5L14.5,12.07L15,12C15.18,12 15.35,12 15.5,12.07L19.07,8.5C19,8.35 19,8.18 19,8A2,2 0 0,1 21,6A2,2 0 0,1 23,8A2,2 0 0,1 21,10C20.82,10 20.65,10 20.5,9.93L16.93,13.5C17,13.65 17,13.82 17,14A2,2 0 0,1 15,16A2,2 0 0,1 13,14L13.07,13.5L10.5,10.93C10.18,11 9.82,11 9.5,10.93L4.93,15.5L5,16A2,2 0 0,1 3,18A2,2 0 0,1 1,16A2,2 0 0,1 3,14Z";
const NATIVE_SELECT = "hui-select-options-card-feature";

// mdi:coffee (the pour-over mark in the tile's recipe bar)
const ICON_POUR = "M2,21H20V19H2M20,8H18V5H20M20,3H4V13A4,4 0 0,0 8,17H14A4,4 0 0,0 18,13V10H20A2,2 0 0,0 22,8V5C22,3.89 21.1,3 20,3Z";
// mdi:dots-vertical, content-save-outline, undo, pencil-outline
const ICON_MORE = "M12,16A2,2 0 0,1 14,18A2,2 0 0,1 12,20A2,2 0 0,1 10,18A2,2 0 0,1 12,16M12,10A2,2 0 0,1 14,12A2,2 0 0,1 12,14A2,2 0 0,1 10,12A2,2 0 0,1 12,10M12,4A2,2 0 0,1 14,6A2,2 0 0,1 12,8A2,2 0 0,1 10,6A2,2 0 0,1 12,4Z";
const ICON_SAVE = "M17 3H5C3.89 3 3 3.9 3 5V19C3 20.1 3.89 21 5 21H19C20.1 21 21 20.1 21 19V7L17 3M19 19H5V5H16.17L19 7.83V19M12 12C10.34 12 9 13.34 9 15S10.34 18 12 18 15 16.66 15 15 13.66 12 12 12M6 6H15V10H6V6Z";
const ICON_UNDO = "M12.5,8C9.85,8 7.45,9 5.6,10.6L2,7V16H11L7.38,12.38C8.77,11.22 10.54,10.5 12.5,10.5C16.04,10.5 19.05,12.81 20.1,16L22.47,15.22C21.08,11.03 17.15,8 12.5,8Z";
const ICON_RENAME = "M14.06,9L15,9.94L5.92,19H5V18.08L14.06,9M17.66,3C17.41,3 17.15,3.1 16.96,3.29L15.13,5.12L18.88,8.87L20.71,7.04C21.1,6.65 21.1,6 20.71,5.63L18.37,3.29C18.17,3.09 17.92,3 17.66,3M14.06,6.19L3,17.25V21H6.75L17.81,9.94L14.06,6.19Z";

// Whether the browser has the Popover API (Safari before 17 has not; Home
// Assistant still serves them its legacy build).
function popoverSupported() {
  const proto = globalThis.HTMLElement && globalThis.HTMLElement.prototype;
  return !!proto && typeof proto.showPopover === "function";
}

// The units of the profile parameters in the dialog's list.
const PARAM_UNITS = {
  target_shot_time: "s",
  standard_pump_power: "%",
  allonge_flow: "g/s",
};

// What the recipe feature offers for a recipe select state: the chosen
// recipe (null: none), whether it is modified, and which menu entries work.
// Save, discard, rename and delete need a chosen recipe (discard: a
// modified one); "save as new" always works while the select is available.
function recipeMenu(stateObj, entry = null) {
  const st = stateObj && stateObj.state;
  const available = !!st && st !== "unavailable" && st !== "unknown";
  const a = (stateObj && stateObj.attributes) || {};
  const chosen = available && st !== "none" ? st : null;
  const modified = !!(chosen && a.modified);
  // 1.1.0b2: a recipe for a pour-over profile is marked (``entry``: the
  // chosen recipe of the list); there are no built-in recipes any more.
  const pour = !!(chosen && entry && entry.method === "pourover");
  return {
    available,
    pour,
    chosen,
    id: chosen ? a.recipe_id || null : null,
    modified,
    items: {
      save: !!chosen,
      save_new: available,
      discard: modified,
      rename: !!chosen,
      delete: !!chosen,
    },
  };
}

// A suggested name for "save as new recipe" (1.0.0b5, decision 2026-11-28):
// "<bean> <profile>" — the profile as shown (built-ins translated, own
// profiles by their label, both from the websocket's ``profile_name``),
// only the profile without a bean; numbered " (2)", " (3)" … while taken.
const RECIPE_NAME_MAX = 60; // the integration's limit (recipes.NAME_MAX)

// "<bean> <profile><suffix>" within RECIPE_NAME_MAX characters (code
// points, as the integration counts): the bean is shortened with "…", the
// profile stays whole (only a profile that alone does not fit is cut).
function fitRecipeName(bean, profile, suffix) {
  const len = (t) => Array.from(t).length;
  const cut = (t, n) => `${Array.from(t).slice(0, Math.max(0, n - 1)).join("").trimEnd()}…`;
  const full = [bean, profile].filter(Boolean).join(" ") + suffix;
  if (len(full) <= RECIPE_NAME_MAX) return full;
  if (bean && profile) {
    const room = RECIPE_NAME_MAX - len(profile) - len(suffix) - 1; // the space
    if (room >= 2) return `${cut(bean, room)} ${profile}${suffix}`;
  }
  const only = profile || bean;
  return cut(only, RECIPE_NAME_MAX - len(suffix)) + suffix;
}

// "<name> (copy)", "<name> (copy 2)", … while taken (the editor's style,
// decision 42), within RECIPE_NAME_MAX characters (the name is shortened).
function suggestCopyName(name, taken, word) {
  const lower = new Set((taken || []).map((n) => String(n).toLowerCase()));
  const base = String(name || "").trim();
  for (let n = 1; ; n++) {
    const suffix = ` (${word}${n === 1 ? "" : ` ${n}`})`;
    const room = RECIPE_NAME_MAX - Array.from(suffix).length;
    const cut = Array.from(base).length > room ? `${Array.from(base).slice(0, Math.max(0, room - 1)).join("").trimEnd()}…` : base;
    const candidate = cut + suffix;
    if (!lower.has(candidate.toLowerCase())) return candidate;
  }
}

function suggestRecipeName(current, taken) {
  const c = current || {};
  const [bean, profile] = [c.bean_name, c.profile_name || c.profile_label].map((v) => (v == null ? "" : String(v).trim()));
  if (!bean && !profile) return "";
  const lower = new Set((taken || []).map((n) => String(n).toLowerCase()));
  let candidate = fitRecipeName(bean, profile, "");
  for (let n = 2; lower.has(candidate.toLowerCase()); n++) candidate = fitRecipeName(bean, profile, ` (${n})`);
  return candidate;
}

// ------------------------------------------------------ recipe picker
//
// 1.2.0a6 (decision 0079): the recipe tile's first row is a button that
// opens a picker dialog: search, filters (method, bean), the last used
// recipes and the list grouped by bean. The functions here hold the logic
// (no DOM), the class below draws it.

const PICK_NO_BEAN = "__no_bean__"; // the group / chip of recipes without a (known) bean
const PICK_ALL = "all";
const PICK_RECENT_MAX = 3;

// A text for comparing: no accents, no case.
function foldText(text) {
  return String(text == null ? "" : text).normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase();
}

// The recipe's name without its leading bean name and a space (case does
// not matter); else the whole name (also when nothing would be left).
function recipeShortName(name, bean) {
  const full = String(name == null ? "" : name);
  const b = String(bean == null ? "" : bean);
  if (!b || full.length <= b.length + 1) return full;
  if (full.slice(0, b.length).toLowerCase() !== b.toLowerCase() || full[b.length] !== " ") return full;
  const rest = full.slice(b.length + 1).trim();
  return rest || full;
}

// The picker's group key of a recipe: its bean, or PICK_NO_BEAN (no bean,
// or a bean that no longer exists: the list has no name for it).
function recipeBeanKey(recipe) {
  return recipe && recipe.bean && recipe.bean_name ? String(recipe.bean) : PICK_NO_BEAN;
}

function recipeMethodOf(recipe) {
  return recipe && recipe.method === "pourover" ? "pourover" : "espresso";
}

// Number of brews / last use of a recipe as the websocket sends them
// (1.2.0a6; absent: none).
function recipeUses(recipe) {
  const n = Number(recipe && recipe.uses);
  return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
}

function recipeLastUsed(recipe) {
  const t = recipe && recipe.last_used ? Date.parse(recipe.last_used) : NaN;
  return Number.isFinite(t) ? t : null;
}

// Alphabetical, digits as numbers ("Soup 2" before "Soup 10"), in the
// language of the card.
function pickerCompare(a, b, language) {
  return String(a).localeCompare(String(b), language, { numeric: true });
}

// What the picker shows for a list of recipes and the user's choices
// (``state``: {query, method: "all" | "espresso" | "pourover", bean: "all" |
// bean key | PICK_NO_BEAN}): the bean chips, the last used recipes (only
// with no search and no filter), the groups by bean and whether nothing
// matches. Every recipe gets its ``short`` name.
function pickerModel(recipes, state, language) {
  const all = (Array.isArray(recipes) ? recipes : []).map((r) => ({
    recipe: r,
    key: recipeBeanKey(r),
    beanName: recipeBeanKey(r) === PICK_NO_BEAN ? "" : r.bean_name,
    short: recipeShortName(r.name, recipeBeanKey(r) === PICK_NO_BEAN ? "" : r.bean_name),
    method: recipeMethodOf(r),
  }));
  const cmp = (a, b) => pickerCompare(a, b, language);
  const beans = new Map();
  for (const e of all) if (e.key !== PICK_NO_BEAN && !beans.has(e.key)) beans.set(e.key, e.beanName);
  const chips = [...beans.entries()].map(([key, name]) => ({ key, name })).sort((a, b) => cmp(a.name, b.name) || cmp(a.key, b.key));
  const hasNoBean = all.some((e) => e.key === PICK_NO_BEAN);
  const terms = foldText(state.query || "").split(/\s+/).filter(Boolean);
  // A filter whose chip is not drawn (one method only, one bean group only) or whose value
  // is not in the loaded list any more counts as "all": it can never hide the whole list.
  const methodCount = new Set(all.map((e) => e.method)).size;
  const beanGroups = beans.size + (hasNoBean ? 1 : 0);
  const method = methodCount > 1 && all.some((e) => e.method === state.method) ? state.method : PICK_ALL;
  const bean = beanGroups > 1 && (beans.has(state.bean) || (state.bean === PICK_NO_BEAN && hasNoBean)) ? state.bean : PICK_ALL;
  const filtered = !terms.length && method === PICK_ALL && bean === PICK_ALL ? false : true;
  const shown = all.filter((e) => {
    if (method !== PICK_ALL && e.method !== method) return false;
    if (bean !== PICK_ALL && e.key !== bean) return false;
    const hay = foldText(`${e.recipe.name} ${e.beanName}`);
    return terms.every((t) => hay.includes(t));
  });
  const groups = new Map();
  for (const e of shown) {
    if (!groups.has(e.key)) groups.set(e.key, { key: e.key, name: e.beanName, items: [] });
    groups.get(e.key).items.push(e);
  }
  const list = [...groups.values()];
  for (const g of list) g.items.sort((a, b) => cmp(a.short, b.short) || cmp(a.recipe.name, b.recipe.name));
  list.sort((a, b) => {
    if (a.key === PICK_NO_BEAN || b.key === PICK_NO_BEAN) return (a.key === PICK_NO_BEAN) - (b.key === PICK_NO_BEAN);
    return cmp(a.name, b.name) || cmp(a.key, b.key);
  });
  const recent = filtered ? [] : all
    .filter((e) => recipeLastUsed(e.recipe) != null)
    .sort((a, b) => recipeLastUsed(b.recipe) - recipeLastUsed(a.recipe) || cmp(a.recipe.name, b.recipe.name))
    .slice(0, PICK_RECENT_MAX);
  // methodCount/beanGroups come from the loaded list, not the filter: a row of chips that has nothing to choose between is not drawn.
  return { chips, hasNoBean, recent, groups: list, empty: shown.length === 0, filtered, methodCount, beanGroups, method, bean };
}

// The time of a recipe's last brew as the picker shows it: "today 08:25",
// "yesterday", "3 days ago" (2 to 6), then the date ("28.11."), "never".
// ``words``: the card's texts {today, yesterday, days_ago, never}; days are
// calendar days of the browser's time zone.
function formatLastUsed(iso, now, language, words) {
  const t = iso ? Date.parse(iso) : NaN;
  if (!Number.isFinite(t)) return words.never;
  const d = new Date(t);
  const day = (x) => Date.UTC(x.getFullYear(), x.getMonth(), x.getDate());
  const diff = Math.round((day(now) - day(d)) / 86400000);
  if (diff <= 0) {
    const time = d.toLocaleTimeString(language, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
    return words.today.replace("{time}", time);
  }
  if (diff === 1) return words.yesterday;
  if (diff < 7) return words.days_ago.replace("{n}", String(diff));
  return d.toLocaleDateString(language, { day: "2-digit", month: "2-digit" });
}

// "Dose 17 g · Grind setting 18": "–" for a value the recipe does not have.
// Number format as the tile's rows (steps from the grind and dose numbers).
function recipeValueParts(recipe, grindConfig, doseConfig, language, words) {
  const dose = recipe && recipe.dose != null
    ? `${formatGrind(recipe.dose, (doseConfig && doseConfig.step) || 0.5, language)} g` : "–";
  const grind = recipe && recipe.grind != null
    ? formatGrind(recipe.grind, grindConfig && grindConfig.step, language) : "–";
  return [`${words.dose} ${dose}`, `${words.grind} ${grind}`];
}

function recipeValuesLine(recipe, grindConfig, doseConfig, language, words) {
  return recipeValueParts(recipe, grindConfig, doseConfig, language, words).join(" · ");
}

// Whether the device has a pointer that hovers (a desktop): only there the
// search field gets the focus on opening (touch: no on-screen keyboard).
function finePointer() {
  return typeof matchMedia === "function" && !!matchMedia("(hover: hover) and (pointer: fine)").matches;
}

// Method icons: the espresso cup (strokes) and the card's pour-over icon.
const PICK_ESPRESSO_ICON = `<path d="M4 9h12v5a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5z"/><path d="M16 10h1.5a2.5 2.5 0 0 1 0 5H16"/>`;
const PICK_ESPRESSO_STEAM = `<path d="M8 3v3M12 3v3"/>`;
// The pour-over hand filter, same outline style as the espresso cup (1.2.0a7).
const PICK_POUR_ICON = `<path d="M5 6h14l-5 8h-4z"/><path d="M10 14v2M14 14v2M7 20h10"/>`;
const PICK_ICON_ATTRS = `viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"`;
function methodIconSvg(method, size, steam = false) {
  if (method === "pourover") {
    return `<svg ${PICK_ICON_ATTRS} width="${size}" height="${size}">${PICK_POUR_ICON}</svg>`;
  }
  return `<svg ${PICK_ICON_ATTRS} width="${size}" height="${size}">${PICK_ESPRESSO_ICON}${steam ? PICK_ESPRESSO_STEAM : ""}</svg>`;
}

// ------------------------------------------------------- shared picker
//
// Decision 0095: the recipe, bean and brew profile features of the recipe
// tile share the button (.rbtn) and the dialog (head, search, filter chips,
// list, loading, opening and closing). A subclass says what the dialog holds:
// _pickerTitle, _pickerSearchTexts, _pickerChipsHtml, _pickerBodyHtml,
// _pickerAvailable, _pickerState, _renderTrigger, _fetchPick / _pickArrived /
// _pickFailed, _onClick (and, if wanted, _pickerHeadHtml, _pickerClasses).

// The page behind an open modal dialog does not scroll (1.7.0b3). The top
// layer alone does not stop it: wheel, touch and keys go on to the page
// once the dialog is at an end, is too short to scroll or is not under the
// pointer, and ``overscroll-behavior`` only acts on a box that scrolls.
// As Home Assistant does for its own dialogs: ``overflow: hidden`` on the
// body and a reserved scrollbar gutter, so that nothing moves. The lock is
// an attribute and a style of our own on the document: no class, no inline
// style that Home Assistant sets is written or removed.
const SCROLL_LOCK_ATTR = "data-coffee-assistant-scroll-lock";
const SCROLL_LOCK_PAD = "--coffee-assistant-scroll-lock-pad";
const scrollLocks = new Set(); // the dialogs that hold the lock

// Home Assistant hides a section or card (``display: none``) without taking
// it off the page: an open modal dialog inside it loses its box, is not seen
// and keeps the whole dashboard inert. Such a dialog closes, the normal way
// (its ``close`` listeners). Scrolled or resized it keeps its box.
let dialogBoxes = null; // one ResizeObserver: it reports a box that goes

function closeWhenHidden(dlg) {
  if (typeof ResizeObserver !== "function") return;
  dialogBoxes = dialogBoxes || new ResizeObserver((entries) => {
    for (const { target } of entries) {
      if (target.open && target.isConnected && !target.getClientRects().length) target.close();
    }
  });
  dialogBoxes.observe(dlg);
}

function lockPageScroll(dlg) {
  const root = typeof document === "undefined" ? null : document.documentElement;
  if (!root || !dlg || !dlg.addEventListener || !document.head) return;
  syncPageScrollLock();
  const first = !scrollLocks.size;
  // Held from here on: whatever fails below, closing lets go of all of it.
  scrollLocks.add(dlg);
  // Closed by itself (Escape).
  dlg.addEventListener("close", syncPageScrollLock);
  try {
    closeWhenHidden(dlg);
    if (first) holdPage(root);
  } catch (err) {
    console.warn("coffee-assistant: the page behind the dialog is not held", err);
  }
}

// The page's side of the lock.
function holdPage(root) {
  if (!document.getElementById(SCROLL_LOCK_ATTR)) {
    const style = document.createElement("style");
    style.id = SCROLL_LOCK_ATTR;
    // The body's overflow is the window's, unless the root has one of its
    // own: then only the root, or the body would become a second scroller
    // and sticky elements would jump.
    style.textContent = `html[${SCROLL_LOCK_ATTR}]:not([${SCROLL_LOCK_ATTR}~="root"]) body, html[${SCROLL_LOCK_ATTR}~="root"] { overflow: hidden !important; }
html[${SCROLL_LOCK_ATTR}~="gutter"] { scrollbar-gutter: stable !important; }
html[${SCROLL_LOCK_ATTR}~="pad"] body { padding-right: var(${SCROLL_LOCK_PAD}) !important; }`;
    document.head.appendChild(style);
  }
  const flags = ["on"];
  const css = getComputedStyle(root);
  // A page that sets its own overflow on the root scrolls there.
  if (css.overflowY && css.overflowY !== "visible") flags.push("root");
  const width = root.clientWidth;
  if (window.innerWidth > width && (!css.scrollbarGutter || css.scrollbarGutter === "auto")) flags.push("gutter");
  root.setAttribute(SCROLL_LOCK_ATTR, flags.join(" "));
  // No gutter kept (an older engine, or a ``::-webkit-scrollbar`` styled
  // one): the body gives up the width the scrollbar had.
  void document.body.offsetHeight; // the viewport's width follows only a layout
  const grown = root.clientWidth - width;
  if (grown > 0) {
    root.style.setProperty(SCROLL_LOCK_PAD, `${grown + (parseFloat(getComputedStyle(document.body).paddingRight) || 0)}px`);
    root.setAttribute(SCROLL_LOCK_ATTR, [...flags, "pad"].join(" "));
  }
}

// Lets go for every dialog that is closed or gone from the page; after
// every way a dialog can go.
function syncPageScrollLock() {
  if (!scrollLocks.size) return;
  for (const dlg of scrollLocks) {
    if (!dlg.open || dlg.isConnected === false) {
      scrollLocks.delete(dlg);
      if (dialogBoxes) dialogBoxes.unobserve(dlg);
    }
  }
  if (scrollLocks.size) return;
  document.documentElement.removeAttribute(SCROLL_LOCK_ATTR);
  document.documentElement.style.removeProperty(SCROLL_LOCK_PAD);
}

// The picker button: badge and the lines (``mid``).
function pickerButtonHtml({ cls, expanded, disabled, badgeCls = "", icon, mid }) {
  return `<button class="${cls}" type="button" data-action="pick-open" aria-haspopup="dialog" aria-expanded="${expanded}"${disabled ? " disabled" : ""}>`
    + `<span class="rbadge${badgeCls}" aria-hidden="true">${icon}</span>`
    + `<span class="rmid">${mid}</span>`
    + `</button>`;
}

// The check of the chosen row.
const PICK_CHECK = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10"/></svg>`;

// One filter chip.
function pickerChipHtml(action, value, label, on, extra = "") {
  return `<button class="chip${extra}" type="button" data-action="${action}" data-value="${escapeHtml(value)}" aria-pressed="${on}"><span>${escapeHtml(label)}</span></button>`;
}

class CoffeeAssistantPickerElement extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = null;
    this._hass = null;
    this._context = null;
    this._inner = null; // the button's wrapper
    this._pick = null; // the dialog host
    this._picker = null; // the dialog's state while it is open
    this._pickError = false;
    this._pickToken = 0;
    this._pickChipsHtml = null;
    this._pickBodyHtml = null;
    if (this.shadowRoot && this.shadowRoot.addEventListener) {
      this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
      this.shadowRoot.addEventListener("input", (ev) => {
        const t = ev.target;
        if (t && t.dataset && t.dataset.role === "search") this._pickerInput(t.value);
      });
    }
  }

  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    this._config = config;
    this._update();
  }

  get hass() {
    return this._hass;
  }

  set context(context) {
    this._context = context;
    this._update();
  }

  // Before the context API (older Home Assistant): the entity's state.
  set stateObj(stateObj) {
    if (!this._context && stateObj) this._context = { entity_id: stateObj.entity_id };
    this._update();
  }

  connectedCallback() {
    if (this._featureHidden != null) setFeatureHidden(this, this._featureHidden, this._featureShown);
  }

  _t(key) {
    return STRINGS[lang(this._hass)][key] || STRINGS.en[key] || key;
  }

  _language() {
    const h = this._hass;
    return (h && ((h.locale && h.locale.language) || h.language)) || undefined;
  }

  _q(root, sel) {
    return root && root.querySelector ? root.querySelector(sel) : null;
  }

  // ---- a grind setting or dose tapped in the grind feature goes first

  // The grind setting controller of this scale (shared with the grind
  // feature), or null without a grind number.
  _grindCtrl() {
    const id = this._hass ? findGrindNumber(this._hass, this._context) : null;
    return id ? grindController(id, this._hass) : null;
  }

  // The steppers of the grind feature (grind setting, 1.0.0b8 also the
  // dose) of this scale that exist.
  _stepperCtrls() {
    if (!this._hass) return [];
    const grind = this._grindCtrl();
    const id = findDoseNumber(this._hass, this._context);
    const dose = id ? grindController(id, this._hass) : null;
    return [grind, dose].filter(Boolean);
  }

  // Before an action: a waiting grind (or dose) tap is sent and open calls
  // awaited, then the tap series ends (any later value is from elsewhere).
  async _flushGrind() {
    const ctrls = this._stepperCtrls();
    await Promise.all(ctrls.map((c) => c.flush()));
    for (const ctrl of ctrls) ctrl.end();
  }

  // Touching the button sends a grind setting tapped in the grind feature
  // first (long before a choice can be made) and ends that tap series: a
  // choice made after the taps wins (1.0.0b7: the grind row is a feature of
  // its own, see GrindController).
  _sendGrindOnTouch(el) {
    if (!el.addEventListener) return;
    for (const type of ["pointerdown", "keydown", "focusin"]) {
      el.addEventListener(type, () => {
        for (const ctrl of this._stepperCtrls()) {
          ctrl.sendNow();
          ctrl.end();
        }
      });
    }
  }

  // ---- the dialog

  _pickerHeadHtml() {
    return "";
  }

  _pickerClasses() {
    return "";
  }

  _beforePick() {}

  _now() {
    return new Date();
  }

  _pickerShellHtml() {
    const e = escapeHtml;
    const p = this._picker;
    const texts = this._pickerSearchTexts();
    return `<dialog class="picker${this._pickerClasses()}" tabindex="-1" aria-labelledby="coffee-assistant-picker-title">`
      + `<div class="phead"><div class="prow1"><h2 id="coffee-assistant-picker-title">${e(this._pickerTitle())}</h2>`
      + this._pickerHeadHtml()
      + `<button class="pclose" type="button" data-action="pick-close" aria-label="${e(this._t("picker_close"))}"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button></div></div>`
      + `<div class="psub"><label class="search"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/></svg>`
      + `<span class="sr">${e(texts.label)}</span>`
      + `<input type="text" data-role="search" autocomplete="off" enterkeyhint="search" placeholder="${e(texts.placeholder)}" value="${e(p ? p.query : "")}"></label>`
      + `<div class="chips${this._pickerChipsClass()}" data-role="chips">${this._pickerChipsHtml()}</div></div>`
      + `<div class="pbody" data-role="body">${this._pickerBodyHtml()}</div></dialog>`;
  }

  _pickerChipsClass() {
    return "";
  }

  // Redraws the parts that change (never the search field: it keeps focus).
  _pickerRefresh() {
    if (!this._pickerAvailable()) {
      this._closePicker();
      return;
    }
    const chips = this._q(this._pick, "[data-role=chips]");
    const body = this._q(this._pick, "[data-role=body]");
    const chipsHtml = this._pickerChipsHtml();
    const bodyHtml = this._pickerBodyHtml();
    if (chips && chipsHtml !== this._pickChipsHtml) chips.innerHTML = chipsHtml;
    if (body && bodyHtml !== this._pickBodyHtml) body.innerHTML = bodyHtml;
    this._pickChipsHtml = chipsHtml;
    this._pickBodyHtml = bodyHtml;
  }

  // Opens the dialog, always reset (search empty, no filter), and fetches
  // its data.
  async _openPicker() {
    if (this._picker || !this._pick) return;
    if (!this._pickerAvailable()) return;
    this._beforePick();
    this._picker = this._pickerState();
    this._pickError = false;
    this._renderTrigger();
    this._pick.innerHTML = this._pickerShellHtml();
    this._pickChipsHtml = this._pickerChipsHtml();
    this._pickBodyHtml = this._pickerBodyHtml();
    const dlg = this._q(this._pick, "dialog");
    if (dlg) {
      dlg.addEventListener("cancel", () => this._closePicker(true));
      // Closed from outside (no ``cancel``). The event comes late: only for
      // the dialog that is still the shown one.
      dlg.addEventListener("close", () => {
        if (!dlg.open && this._q(this._pick, "dialog") === dlg) this._closePicker(true);
      });
      // Divider under the sticky title row only while the list is scrolled under it.
      dlg.addEventListener("scroll", () => {
        const head = this._q(dlg, ".phead");
        if (head) head.classList.toggle("scrolled", dlg.scrollTop > 0);
      }, { passive: true });
      // A click on the backdrop (the dialog itself, it has no padding).
      dlg.addEventListener("click", (ev) => {
        if (ev.target === dlg) this._closePicker();
      });
      if (typeof dlg.showModal === "function") {
        try {
          dlg.showModal();
        } catch (_err) {
          dlg.setAttribute("open", "");
        }
      } else {
        dlg.setAttribute("open", "");
      }
      lockPageScroll(dlg);
      const input = this._q(dlg, "input[data-role=search]") || this._q(dlg, "input");
      if (input && finePointer() && typeof input.focus === "function") input.focus();
      // Touch: the dialog itself (no on-screen keyboard, no ring on the close button).
      else if (!finePointer() && typeof dlg.focus === "function") dlg.focus();
    }
    const token = ++this._pickToken;
    try {
      const res = await this._fetchPick();
      if (token !== this._pickToken || !this._picker) return;
      this._pickArrived(res);
    } catch (_err) {
      if (token !== this._pickToken || !this._picker) return;
      this._pickFailed();
    }
    this._pickerRefresh();
    this._renderTrigger();
  }

  // Closes the dialog (``native``: it closed itself, Escape).
  _closePicker(native = false) {
    if (!this._picker) return;
    this._picker = null;
    this._pickToken++;
    const dlg = this._q(this._pick, "dialog");
    try {
      if (!native && dlg && dlg.open && typeof dlg.close === "function") dlg.close();
    } catch (_err) {
      // closed
    }
    if (this._pick) this._pick.innerHTML = "";
    syncPageScrollLock();
    if (this._inner) {
      this._renderTrigger();
      // The button was drawn anew: the focus goes back to it.
      const btn = this._q(this._inner, ".rbtn");
      if (btn && typeof btn.focus === "function") btn.focus({ preventScroll: true });
    }
  }

  _pickerInput(value) {
    if (!this._picker) return;
    this._picker = { ...this._picker, query: String(value == null ? "" : value) };
    this._pickerRefresh();
  }

  _pickerFilter(kind, value) {
    if (!this._picker) return;
    this._picker = { ...this._picker, [kind]: value };
    this._pickerRefresh();
  }
}

// The button (.rbtn) of the three pickers.
CoffeeAssistantPickerElement.buttonStyles = `  .rbtn { width: 100%; min-height: 56px; box-sizing: border-box; display: flex; align-items: center; gap: 12px; padding: 10px 12px; border: none; border-radius: 10px; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); color: var(--primary-text-color); font-family: var(--ha-font-family-body, inherit); text-align: left; cursor: pointer; }
  .rbtn:hover:not([disabled]), .rbtn.open { background: color-mix(in srgb, var(--primary-text-color) 10%, transparent); }
  .rbtn[disabled] { opacity: 0.4; cursor: not-allowed; }
  .rbtn:focus-visible, .pclose:focus-visible, .prow:focus-visible, .rcard:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .rbadge, .pbadge { flex: none; display: flex; align-items: center; justify-content: center; border-radius: 50%; background: color-mix(in srgb, var(--primary-color) 16%, transparent); color: var(--primary-color); }
  .rbadge { width: 36px; height: 36px; }
  .rbadge.pourover, .pbadge.pourover { background: color-mix(in srgb, var(--warning-color) 16%, transparent); color: var(--warning-color); }
  .rmid { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .rline { min-width: 0; line-height: 21px; word-spacing: 8px; }
  .rline .badge { display: inline-block; margin: -3px 0; vertical-align: middle; word-spacing: normal; }
  .rpart { display: inline-block; white-space: nowrap; }
  .rtop { font-size: 12px; color: var(--secondary-text-color); }
  .rname { word-spacing: normal; font-size: 16px; font-weight: var(--ha-font-weight-medium, 500); }
  .rvals { font-size: 13px; color: var(--secondary-text-color); }
  .rtop, .rvals, .rname, .pname, .pvals { overflow-wrap: break-word; }
`;
CoffeeAssistantPickerElement.menuStyles = `  .menu-items { display: flex; flex-direction: column; padding: 6px 0; }
  .menu { display: none; position: absolute; top: calc(100% + 4px); right: 0; z-index: 8; margin: 0; min-width: 220px; padding: 0; border: none; border-radius: var(--ha-card-border-radius, 12px); background: var(--card-background-color, var(--ha-card-background, var(--primary-background-color))); color: var(--primary-text-color); box-shadow: var(--ha-card-box-shadow, 0 4px 16px var(--shadow-color, color-mix(in srgb, black 25%, transparent))); box-sizing: border-box; }
  .menu:popover-open { display: flex; flex-direction: column; }
  /* a modal like the other dialogs: HA's shadow colour, not the theme's card shadow */
  .menu-dialog { overscroll-behavior: contain; position: fixed; inset: 0; margin: auto; height: fit-content; max-width: calc(100vw - 32px); box-shadow: 0 12px 40px var(--shadow-color, color-mix(in srgb, black 30%, transparent)); }
  .menu-dialog[open] { display: flex; flex-direction: column; }
  .menu-dialog::backdrop { background: var(--mdc-dialog-scrim-color, transparent); backdrop-filter: var(--ha-dialog-scrim-backdrop-filter, var(--dialog-backdrop-filter, brightness(68%))); }
  .item { display: flex; align-items: center; gap: 12px; min-height: 44px; padding: 0 16px; border: none; background: none; color: inherit; font-family: var(--ha-font-family-body, inherit); font-size: 14px; text-align: left; cursor: pointer; }
  .item:hover:not([disabled]) { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .item[disabled] { color: var(--disabled-text-color, var(--disabled-color)); cursor: not-allowed; }
  .item.danger:not([disabled]) { color: var(--error-color); }
  .item svg { position: relative; width: 20px; height: 20px; fill: currentColor; flex: none; }
  .item:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .sep { height: 1px; margin: 4px 0; background: var(--divider-color); }
`;
CoffeeAssistantPickerElement.fieldStyles = `  .field { display: flex; flex-direction: column; gap: 6px; margin-bottom: 18px; }
  .lbl { font-size: 12px; color: var(--secondary-text-color); }
  .field input { height: 48px; box-sizing: border-box; padding: 0 14px; border: none; border-bottom: 2px solid var(--primary-color); border-radius: 8px 8px 0 0; background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); color: var(--primary-text-color); caret-color: var(--primary-color); outline: none; font: inherit; font-size: 16px; }
`;
CoffeeAssistantPickerElement.formStyles = `  .error { margin: 12px 0 0; font-size: 13px; color: var(--error-color); }
  .actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 24px; }
  .text-btn, .filled-btn { height: 40px; padding: 0 16px; border: none; border-radius: 20px; font: inherit; font-size: 14px; font-weight: var(--ha-font-weight-medium, 500); cursor: pointer; }
  .text-btn { background: none; color: var(--primary-color); }
  .filled-btn { padding: 0 20px; background: var(--primary-color); color: var(--text-primary-color); }
  .filled-btn.danger { background: var(--error-color); }
  .filled-btn[disabled] { opacity: 0.5; cursor: not-allowed; }
`;
// The dialog's rules (1.2.0a6), drawn together with the styles above.
CoffeeAssistantPickerElement.pickerStyles = `
  .picker { width: min(620px, calc(100vw - 32px)); max-width: calc(100vw - 32px); max-height: min(760px, calc(100dvh - 48px)); --phead-h: 68px; scroll-padding-top: var(--phead-h); box-sizing: border-box; padding: 0; border: none; border-radius: 16px; overflow-x: hidden; overflow-y: auto; /* opaque: the page colour under the theme's surface */ background-color: var(--primary-background-color); background-image: linear-gradient(var(--ha-dialog-surface-background, var(--card-background-color, var(--primary-background-color))), var(--ha-dialog-surface-background, var(--card-background-color, var(--primary-background-color)))); color: var(--primary-text-color); font-family: var(--ha-font-family-body, inherit); box-shadow: 0 12px 40px var(--shadow-color, color-mix(in srgb, black 30%, transparent)); }
  .picker { overscroll-behavior: contain; }
  .picker[open] { display: block; }
  .picker:focus { outline: none; }
  .picker::backdrop { background: var(--mdc-dialog-scrim-color, transparent); backdrop-filter: var(--ha-dialog-scrim-backdrop-filter, var(--dialog-backdrop-filter, brightness(68%))); }
  @media (max-width: 600px) { .picker { width: 100vw; max-width: 100vw; height: 100dvh; max-height: 100dvh; margin: 0; border-radius: 0; } }
  .phead { position: sticky; top: 0; z-index: 2; box-sizing: border-box; height: var(--phead-h); padding: 16px 16px 8px; background-color: var(--primary-background-color); background-image: linear-gradient(var(--ha-dialog-surface-background, var(--card-background-color, var(--primary-background-color))), var(--ha-dialog-surface-background, var(--card-background-color, var(--primary-background-color)))); }
  /* The divider shows only while content has scrolled under the title row (class set on scroll); a shadow, so the head keeps its height. */
  .phead.scrolled { box-shadow: 0 1px 0 var(--divider-color); }
  .psub { display: flex; flex-direction: column; gap: 12px; padding: 4px 16px 12px; border-bottom: 1px solid var(--divider-color); }
  .prow1 { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .phead h2 { margin: 0; font-size: 18px; font-weight: var(--ha-font-weight-medium, 500); }
  .pclose { flex: none; width: 44px; height: 44px; padding: 0; border: none; border-radius: 50%; background: none; color: inherit; display: flex; align-items: center; justify-content: center; cursor: pointer; }
  .pclose:hover { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .search { position: relative; display: flex; align-items: center; gap: 8px; height: 44px; box-sizing: border-box; padding: 0 12px; border-radius: 10px; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); color: var(--secondary-text-color); }
  .search:focus-within { outline: 2px solid var(--primary-color); }
  .search svg { flex: none; }
  .search input { flex: 1; min-width: 0; height: 100%; padding: 0; border: none; outline: none; background: none; color: var(--primary-text-color); caret-color: var(--primary-color); font: inherit; font-size: 15px; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
  .chips { display: flex; flex-wrap: wrap; align-items: center; column-gap: 8px; }
  .chips:empty { display: none; }
  .chip-row { display: flex; flex-wrap: wrap; column-gap: 8px; }
  .chip-sep { flex: none; width: 1px; height: 24px; margin: 0 4px; background: var(--divider-color); }
  .chip { position: relative; display: inline-flex; align-items: center; min-height: 44px; padding: 0; border: none; background: none; color: var(--primary-text-color); font: inherit; cursor: pointer; }
  .chip span { display: inline-flex; align-items: center; height: 36px; box-sizing: border-box; padding: 0 14px; border: 1px solid var(--divider-color); border-radius: 18px; font-size: 13px; font-weight: var(--ha-font-weight-medium, 500); white-space: nowrap; }
  .chip.bean span { padding: 0 12px; }
  .chip[aria-pressed="true"] span { border-color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 14%, transparent); }
  .chip:focus-visible span { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .pbody { padding: 8px 0; }
  .plabel, .ghead { margin: 0; font-size: 12px; font-weight: var(--ha-font-weight-medium, 500); letter-spacing: 0.06em; text-transform: uppercase; color: var(--secondary-text-color); }
  .plabel { padding: 8px 16px 4px; }
  .ghead { padding: 10px 16px 4px; }
  .recent { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; padding: 4px 16px 12px; }
  .rcard { display: flex; flex-direction: column; gap: 2px; min-width: 0; min-height: 72px; box-sizing: border-box; padding: 10px 12px; border: 1px solid transparent; border-radius: 10px; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .rcard.current { border-color: var(--primary-color); }
  .rc-bean { font-size: 11px; color: var(--secondary-text-color); overflow-wrap: anywhere; }
  .rc-name { font-size: 14px; font-weight: var(--ha-font-weight-medium, 500); overflow-wrap: anywhere; }
  .rc-last { margin-top: auto; font-size: 12px; color: var(--primary-color); }
  .prow { display: flex; align-items: center; gap: 12px; width: 100%; min-height: 52px; box-sizing: border-box; padding: 8px 16px; border: none; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .prow:hover { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .prow.current { background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  .pbadge { width: 32px; height: 32px; }
  .pmid { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
  .pname { font-size: 15px; font-weight: var(--ha-font-weight-medium, 500); }
  .pvals { font-size: 13px; color: var(--secondary-text-color); }
  .pright { flex: none; display: flex; flex-direction: column; align-items: flex-end; min-width: 96px; font-size: 12px; color: var(--secondary-text-color); }
  .pcheck { flex: none; width: 20px; height: 20px; color: var(--primary-color); }
  .ploading { display: flex; flex-direction: column; gap: 8px; min-height: 240px; padding: 8px 16px; box-sizing: border-box; }
  .pskel { display: block; height: 52px; border-radius: 10px; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); }
  .pempty { margin: 0; padding: 24px 16px; font-size: 14px; color: var(--secondary-text-color); }
`;

// Tile feature (0.9.0): the recipe of the same scale in the pump profile
// tile, first row (decision 0055, variant A). Home Assistant's own
// select-options feature, pointed at the recipe select (like the bean
// select), with the "modified" badge and a ⋮ menu: save, save as new
// recipe…, discard changes, rename…, delete… (only delete asks). The
// controls a recipe differs in are marked by the profile preview (ratio,
// target time / pump power) and the bean select; the tile's own profile
// dropdown cannot be marked from a feature.
class CoffeeAssistantRecipeSelect extends CoffeeAssistantPickerElement {
  constructor() {
    super();
    this._recipe = null; // the recipe select's entity id
    this._btnHtml = null;
    this._pickList = null; // the list the picker last fetched
    this._bar = null;
    this._barHtml = null;
    this._dlg = null;
    this._dialog = null; // {kind: "save_new" | "rename" | "delete", ...}
    this._menuOpen = false;
    this._entryId = null; // from the websocket list (services need it)
    this._busy = false;
    // 1.1.0: which recipes are built in / pour-over (marked, built-ins first).
    this._rl = new RecipeListLoader(() => this._update());
    if (this.shadowRoot && this.shadowRoot.addEventListener) {
      this.shadowRoot.addEventListener("keydown", (ev) => {
        if (ev.target && ev.target.dataset && ev.target.dataset.role === "search") return;
        if (ev.key === "Enter" && ev.target && ev.target.localName === "input") {
          ev.preventDefault();
          this._submit(ev.target.value);
        }
      });
    }
  }

  static getStubConfig() {
    return { type: "custom:coffee-assistant-recipe-select" };
  }

  set hass(hass) {
    this._hass = hass;
    // Nothing of ours changed: no update (a recipe list waiting for its retry goes on).
    if ((!this._rl || this._rl.retryAt == null) && !hassMoved(this, hass)) return;
    this._update();
  }

  disconnectedCallback() {
    restoreFeatureWrapper(this);
    // Moved or removed (dashboard edit, view change): an open menu or
    // dialog is dropped, not shown again in place on reattaching.
    this._unwatchAnchor();
    this._menuOpen = false;
    this._barHtml = null;
    this._dialog = null;
    this._busy = false;
    this._closePicker();
    if (this._dlg) this._dlg.innerHTML = "";
    syncPageScrollLock(); // the ⋮ menu's dialog went with the element
  }

  // The recipe button (in a wrapper), the bar (badge, mark, ⋮ menu) and the
  // dialog host (name dialogs and the picker); made once.
  _native() {
    if (this._inner) return this._inner;
    const el = document.createElement("div");
    el.className = "recipe";
    if (el.style) {
      el.style.display = "block";
      el.style.minWidth = "0";
    }
    const bar = document.createElement("div");
    bar.className = "bar";
    const dlg = document.createElement("div");
    dlg.className = "dlg-host";
    this._sendGrindOnTouch(el);
    this.shadowRoot.appendChild(el);
    this.shadowRoot.appendChild(bar);
    this.shadowRoot.appendChild(dlg);
    this._inner = el;
    this._bar = bar;
    this._dlg = dlg;
    this._pick = dlg; // the picker is a dialog too: it uses the dialog host (never both open)
    return el;
  }

  _state() {
    return this._recipe && this._hass ? this._hass.states[this._recipe] || null : null;
  }

  _update() {
    if (!this._config || !this._hass) return;
    const recipe = findRecipeSelect(this._hass, this._context);
    const inner = recipe ? this._native() : null;
    if (!inner) {
      // A dialog of a hidden feature is not seen, but it blocks the page.
      this._closePicker();
      this._closeMenu();
      if (this._dialog) this._closeDialog();
    }
    setFeatureHidden(this, !inner, "grid");
    if (!inner) return;
    if (recipe !== this._recipe) {
      this._closePicker();
      this._recipe = recipe;
      this._entryId = null;
      this._pickList = null;
    }
    // The bean's options too: a renamed bean that renames no recipe changes
    // nothing of the recipe select, but the name the button shows.
    const beanId = pickBean(this._hass, siblingSelects(this._hass, this._context, "bean"));
    const beanState = beanId ? this._hass.states[beanId] : null;
    const beanOptions = ((beanState && beanState.attributes && beanState.attributes.options) || []).join("\u0001");
    this._rl.sync(this._hass, recipe, this._language(), undefined, beanOptions);
    this._renderButton();
    this._renderBar();
    if (this._picker) this._pickerRefresh();
  }

  // The chosen recipe's entry of the ``recipes`` answer (null: not loaded
  // or none chosen), by its name as the select shows it.
  _chosenEntry(list = this._rl.data) {
    const st = this._state();
    if (!st || !list || !Array.isArray(list.recipes)) return null;
    const id = st.attributes && st.attributes.recipe_id;
    return list.recipes.find((r) => (id ? r.id === id : r.name === st.state)) || null;
  }

  _renderBar() {
    const menu = recipeMenu(this._state(), this._chosenEntry());
    const item = (action, icon, label, opts = {}) => {
      const off = !menu.items[action];
      return `<button class="item${opts.danger ? " danger" : ""}" role="menuitem" data-action="${action}"${off ? ' disabled aria-disabled="true"' : ""}>`
        + `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icon}"></path></svg>${escapeHtml(this._t(label))}</button>`;
    };
    const html = `<style>${CoffeeAssistantRecipeSelect.styles}${CoffeeAssistantRecipeSelect.pickerStyles}</style>`
      + `<button class="more" data-action="menu" aria-haspopup="menu" aria-expanded="${this._menuOpen}" aria-label="${escapeHtml(this._t("recipe_actions"))}" title="${escapeHtml(this._t("recipe_actions"))}"${menu.available ? "" : " disabled"}>`
      + `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON_MORE}"></path></svg></button>`
      + this._menuHtml(item);
    if (html === this._barHtml) return;
    this._barHtml = html;
    this._bar.innerHTML = html;
    if (this._menuOpen) this._showMenu();
    syncPageScrollLock();
  }

  // The words the picker and the button use for times and values.
  _pickWords() {
    return {
      today: this._t("picker_today"),
      yesterday: this._t("picker_yesterday"),
      days_ago: this._t("picker_days_ago"),
      never: this._t("picker_never"),
      dose: this._t("recipe_dose"),
      grind: this._t("recipe_grind"),
    };
  }

  // The button's values line as two parts that never break inside; the line
  // wraps only between them, the separator staying at the end of the first.
  _buttonValuesHtml(recipe) {
    const list = this._pickList || this._rl.data || {};
    const [a, b] = recipeValueParts(recipe, list.grind_config, list.dose_config, lang(this._hass), this._pickWords());
    const e = (t) => escapeHtml(t);
    return `<span class="rpart">${e(a)} ·</span> <span class="rpart">${e(b)}</span>`;
  }

  // Row 1: the recipe button (1.2.0a6): icon of the method, "Recipe · bean",
  // the short name, "Dose … · Grind setting …". Without a chosen
  // recipe "No recipe"; while the list is not loaded the name of the select
  // and a reserved values line (never another recipe's values).
  _buttonHtml() {
    const entry = this._chosenEntry();
    const menu = recipeMenu(this._state(), entry);
    const e = (text) => escapeHtml(text);
    const bean = entry && entry.bean_name ? entry.bean_name : "";
    const top = this._t("picker_recipe") + (menu.chosen && bean ? ` · ${bean}` : "");
    const name = menu.chosen ? recipeShortName(menu.chosen, bean) : this._t("picker_no_recipe");
    let values = "";
    if (menu.chosen) values = entry ? this._buttonValuesHtml(entry) : "&nbsp;";
    // The "modified" badge sits in the name line after the name (the name
    // truncates first); the bean and values lines keep their full width.
    // Lines wrap between words (never inside a value part) instead of
    // cutting; when the badge does not fit beside the last line of the name
    // it wraps below it. No hidden stand-in: no empty row anywhere.
    const badge = menu.modified
      ? `<span class="badge" data-role="modified" title="${e(this._t("recipe_modified_hint"))}">${e(this._t("recipe_modified"))}</span>`
      : "";
    return pickerButtonHtml({
      cls: `rbtn${menu.modified ? " mod" : ""}${this._picker ? " open" : ""}`,
      expanded: !!this._picker,
      disabled: !menu.available,
      badgeCls: menu.pour ? " pourover" : "",
      icon: methodIconSvg(menu.pour ? "pourover" : "espresso", 20, !menu.pour),
      mid: `<span class="rtop">${e(top)}</span><span class="rline"><span class="rname">${e(name)}</span>${badge ? " " + badge : ""}</span>`
        + (menu.chosen ? `<span class="rvals">${values}</span>` : ""),
    });
  }

  _renderButton() {
    const html = this._buttonHtml();
    if (html === this._btnHtml) return;
    this._btnHtml = html;
    this._inner.innerHTML = html;
  }

  // ---- the picker (dialog)

  _now() {
    return new Date();
  }

  // The list the picker draws: the freshest fetched, else the tile's.
  _pickRecipes() {
    const list = this._pickList || this._rl.data;
    return list && Array.isArray(list.recipes) ? list.recipes : [];
  }

  _currentRecipe() {
    const st = this._state();
    const a = (st && st.attributes) || {};
    return { id: a.recipe_id || null, name: st && st.state };
  }

  _isCurrent(recipe) {
    const c = this._currentRecipe();
    return c.id ? recipe.id === c.id : recipe.name === c.name && c.name !== "none";
  }

  _pickerChipsHtml() {
    const p = this._picker;
    if (!p) return "";
    const model = pickerModel(this._pickRecipes(), p, lang(this._hass));
    p.method = model.method;
    p.bean = model.bean;
    const e = escapeHtml;
    const chip = pickerChipHtml;
    const methods = [[PICK_ALL, "picker_method_all"], ["espresso", "picker_method_espresso"], ["pourover", "picker_method_pourover"]]
      .map(([v, k]) => chip("pick-method", v, this._t(k), p.method === v)).join("");
    const beans = chip("pick-bean", PICK_ALL, this._t("picker_beans_all"), p.bean === PICK_ALL, " bean")
      + model.chips.map((b) => chip("pick-bean", b.key, b.name, p.bean === b.key, " bean")).join("")
      + (model.hasNoBean ? chip("pick-bean", PICK_NO_BEAN, this._t("picker_no_bean"), p.bean === PICK_NO_BEAN, " bean") : "");
    const showMethods = model.methodCount > 1;
    const showBeans = model.beanGroups > 1;
    return (showMethods ? `<div class="chip-row" role="group" aria-label="${e(this._t("picker_method"))}">${methods}</div>` : "")
      + (showMethods && showBeans ? `<span class="chip-sep" aria-hidden="true"></span>` : "")
      + (showBeans ? `<div class="chip-row" role="group" aria-label="${e(this._t("recipe_bean"))}">${beans}</div>` : "");
  }

  _pickerBodyHtml() {
    const p = this._picker;
    if (!p) return "";
    const language = lang(this._hass);
    const model = pickerModel(this._pickRecipes(), p, language);
    p.method = model.method;
    p.bean = model.bean;
    const e = escapeHtml;
    const words = this._pickWords();
    const now = this._now();
    let html = "";
    if (this._pickList == null && this._pickError) {
      return `<p class="pempty" role="alert">${e(this._t("picker_error"))}</p>`;
    }
    // No list yet (the tile's answer and the fetch of this opening are both
    // outstanding): a placeholder that reserves the height, never the empty
    // text of a list that has not been seen.
    if (this._pickList == null && !(this._rl.data && Array.isArray(this._rl.data.recipes))) {
      return `<div class="ploading" role="status" aria-busy="true" aria-label="${e(this._t("picker_loading"))}">`
        + `<span class="pskel"></span><span class="pskel"></span><span class="pskel"></span><span class="pskel"></span></div>`;
    }
    if (model.recent.length) {
      html += `<h3 class="plabel">${e(this._t("picker_recent"))}</h3><div class="recent">`
        + model.recent.map((r) => `<button class="rcard${this._isCurrent(r.recipe) ? " current" : ""}" type="button" data-action="pick" data-id="${e(r.recipe.id)}"${this._isCurrent(r.recipe) ? ' aria-current="true"' : ""}>`
          + `<span class="rc-bean">${e(r.beanName)}</span><span class="rc-name">${e(r.short)}</span>`
          + `<span class="rc-last">${e(formatLastUsed(r.recipe.last_used, now, language, words))}</span></button>`).join("")
        + `</div>`;
    }
    for (const g of model.groups) {
      html += `<div class="grp"><h3 class="ghead">${e(g.key === PICK_NO_BEAN ? this._t("picker_no_bean") : g.name)}</h3>`
        + g.items.map((r) => {
          const cur = this._isCurrent(r.recipe);
          const n = recipeUses(r.recipe);
          return `<button class="prow${cur ? " current" : ""}" type="button" data-action="pick" data-id="${e(r.recipe.id)}"${cur ? ' aria-current="true"' : ""}>`
            + `<span class="pbadge ${r.method}" aria-hidden="true">${methodIconSvg(r.method, 18)}</span>`
            + `<span class="pmid"><span class="pname">${e(r.short)}</span><span class="pvals">${this._buttonValuesHtml(r.recipe)}</span></span>`
            + `<span class="pright"><span>${e(formatLastUsed(r.recipe.last_used, now, language, words))}</span><span>${n ? e(this._t("picker_brewed").replace("{n}", String(n))) : "&nbsp;"}</span></span>`
            + `<span class="pcheck" aria-hidden="true">${cur ? PICK_CHECK : ""}</span></button>`;
        }).join("") + `</div>`;
    }
    if (model.empty) html += `<p class="pempty">${e(this._t("picker_empty"))}</p>`;
    return html;
  }

  _pickerTitle() {
    return this._t("picker_title");
  }

  _pickerSearchTexts() {
    return { label: this._t("picker_search_label"), placeholder: this._t("picker_search_placeholder") };
  }

  _pickerAvailable() {
    return recipeMenu(this._state()).available;
  }

  _pickerState() {
    return { query: "", method: PICK_ALL, bean: PICK_ALL };
  }

  _beforePick() {
    this._closeMenu();
  }

  _renderTrigger() {
    this._renderButton();
  }

  // Fetches the list again (the counts and last uses change with every
  // brew; what is known shows meanwhile).
  _fetchPick() {
    return this._list();
  }

  _pickArrived(res) {
    this._pickList = res && Array.isArray(res.recipes) ? res : null;
    this._pickError = !this._pickList;
  }

  _pickFailed() {
    this._pickError = !this._pickRecipes().length;
  }

  // A recipe chosen in the picker: a grind tap first (the tap series ends),
  // then the select entity sets it (as the dropdown did); the picker closes.
  // The recipe that is chosen already: only closes (choosing it again would
  // discard the changes, that is the menu's "Discard changes").
  async _choose(id) {
    const recipe = this._pickRecipes().find((r) => r.id === id);
    if (!recipe) return;
    if (this._isCurrent(recipe)) {
      this._closePicker();
      return;
    }
    await this._flushGrind();
    this._closePicker();
    try {
      await this._hass.callService("select", "select_option", { entity_id: this._recipe, option: recipe.name });
    } catch (err) {
      this._toast(this._errorText(err));
    }
  }

  // The menu: a popover under the ⋮ button; without the Popover API a
  // small modal dialog (like the name dialog), never inside the tile where
  // the card would clip it.
  _menuHtml(item) {
    const items = item("save", ICON_SAVE, "recipe_save")
      + item("save_new", ICON_PLUS, "recipe_save_new")
      + item("discard", ICON_UNDO, "recipe_discard")
      + `<div class="sep" role="separator"></div>`
      + item("rename", ICON_RENAME, "recipe_rename")
      + item("delete", ICON_DELETE, "recipe_delete", { danger: true });
    const label = escapeHtml(this._t("recipe_actions"));
    const inner = `<div class="menu-items" role="menu" aria-label="${label}">${items}</div>`;
    if (popoverSupported()) return `<div class="menu" popover="auto">${inner}</div>`;
    // No padding on the dialog itself: a click on it is a backdrop click.
    return `<dialog class="menu menu-dialog">${inner}</dialog>`;
  }

  // The ⋮ button moves while the menu is open (the page or one of Home
  // Assistant's scroll areas scrolls, the layout changes): the menu closes
  // (it would no longer sit under the button). Checked once per frame
  // while open.
  _watchAnchor(btn) {
    this._unwatchAnchor();
    if (typeof requestAnimationFrame !== "function" || !btn || !btn.getBoundingClientRect) return;
    const start = btn.getBoundingClientRect();
    const check = () => {
      this._anchorFrame = null;
      if (!this._menuOpen) return;
      const r = btn.getBoundingClientRect();
      if (Math.abs(r.top - start.top) > 1 || Math.abs(r.left - start.left) > 1) {
        this._closeMenu();
        return;
      }
      this._anchorFrame = requestAnimationFrame(check);
    };
    this._anchorFrame = requestAnimationFrame(check);
  }

  _unwatchAnchor() {
    if (this._anchorFrame != null && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(this._anchorFrame);
    }
    this._anchorFrame = null;
  }

  _showMenu() {
    const menu = this._q(this._bar, ".menu");
    const btn = this._q(this._bar, ".more");
    if (!menu) return;
    if (menu.localName === "dialog") {
      if (!menu._coffeeAssistantClose) {
        menu._coffeeAssistantClose = true;
        const closed = () => {
          if (!this._menuOpen) return;
          this._menuOpen = false;
          this._barHtml = null;
          this._renderBar();
        };
        menu.addEventListener("cancel", closed); // Escape
        menu.addEventListener("close", () => { // from outside
          if (!menu.open && this._q(this._bar, ".menu") === menu) closed();
        });
        // A click on the backdrop (outside the dialog's box) closes it.
        menu.addEventListener("click", (ev) => {
          const box = menu.querySelector && menu.querySelector(".menu-items");
          const r = box && box.getBoundingClientRect ? box.getBoundingClientRect() : null;
          const outside = r
            ? ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom
            : ev.target === menu;
          if (outside) {
            menu.close();
            closed();
          }
        });
      }
      if (typeof menu.showModal === "function" && !menu.open) {
        try {
          menu.showModal();
        } catch (_err) {
          menu.setAttribute("open", "");
        }
        lockPageScroll(menu);
      }
      return;
    }
    if (typeof menu.showPopover === "function" && btn && btn.getBoundingClientRect) {
      this._watchAnchor(btn);
      // Top layer: not clipped by the card; placed under the ⋮ button.
      const r = btn.getBoundingClientRect();
      menu.style.position = "fixed";
      menu.style.top = `${Math.round(r.bottom + 4)}px`;
      menu.style.left = "auto";
      menu.style.bottom = "auto";
      menu.style.right = `${Math.max(8, Math.round((window.innerWidth || 0) - r.right))}px`;
      if (!menu._coffeeAssistantToggle) {
        menu._coffeeAssistantToggle = true;
        menu.addEventListener("toggle", (ev) => {
          if (ev.newState === "closed" && this._menuOpen) {
            // Light dismiss; a click on ⋮ right after it must not reopen.
            this._menuClosedAt = Date.now();
            this._menuOpen = false;
            this._barHtml = null;
            this._renderBar();
          }
        });
      }
      try {
        menu.showPopover();
      } catch (_err) {
        // already open
      }
    }
  }

  _onClick(ev) {
    const target = ev.target && ev.target.closest ? ev.target.closest("[data-action]") : null;
    if (!target || target.disabled) return;
    ev.stopPropagation();
    const action = target.dataset.action;
    if (action === "menu") {
      if (!this._menuOpen && this._menuClosedAt && Date.now() - this._menuClosedAt < 300) return;
      this._menuOpen = !this._menuOpen;
      if (!this._menuOpen) {
        this._menuOpen = true;
        this._closeMenu();
        return;
      }
      this._barHtml = null;
      this._renderBar();
      return;
    }
    if (action === "pick-open") {
      this._openPicker();
      return;
    }
    if (action === "pick-close") {
      this._closePicker();
      return;
    }
    if (action === "pick-method" || action === "pick-bean") {
      this._pickerFilter(action === "pick-method" ? "method" : "bean", target.dataset.value);
      return;
    }
    if (action === "pick") {
      this._choose(target.dataset.id);
      return;
    }
    if (action === "cancel") {
      this._closeDialog();
      return;
    }
    if (action === "ok") {
      const input = this._q(this._dlg, "input");
      this._submit(input ? input.value : undefined);
      return;
    }
    this._action(action);
  }

  _closeMenu() {
    this._unwatchAnchor();
    if (!this._menuOpen) return;
    this._menuOpen = false;
    const menu = this._q(this._bar, ".menu");
    try {
      if (menu && menu.localName === "dialog" && menu.open && typeof menu.close === "function") menu.close();
      else if (menu && typeof menu.hidePopover === "function") menu.hidePopover();
    } catch (_err) {
      // closed
    }
    this._barHtml = null;
    this._renderBar();
  }

  // The scale's recipes, the current settings and the config entry (the
  // services need it), from the websocket list.
  async _list() {
    const result = await this._hass.callWS({
      type: `${DOMAIN}/recipes`,
      entity_id: this._recipe,
      language: this._language(),
    });
    this._entryId = result && result.entry_id ? result.entry_id : null;
    return result;
  }

  async _call(service, data) {
    if (!this._entryId) await this._list();
    return this._hass.callService(DOMAIN, service, { ...data, config_entry_id: this._entryId });
  }

  _toast(message) {
    if (typeof this.dispatchEvent !== "function" || typeof CustomEvent === "undefined") return;
    this.dispatchEvent(new CustomEvent("hass-notification", {
      detail: { message }, bubbles: true, composed: true,
    }));
  }

  _errorText(err) {
    return (err && (err.message || (err.error && err.error.message))) || this._t("recipe_error");
  }

  // A menu entry. Save, discard: at once (no confirmation); save as new and
  // rename: a dialog with the name; delete: a confirmation.
  async _action(action) {
    const menu = recipeMenu(this._state(), this._chosenEntry());
    if (!menu.items[action]) return;
    this._closeMenu();
    await this._flushGrind(); // a grind tap first; the tap series ends
    if (action === "save") {
      try {
        await this._call("save_recipe", {});
      } catch (err) {
        this._toast(this._errorText(err));
      }
    } else if (action === "discard") {
      // Choosing the chosen recipe again applies it again.
      try {
        await this._hass.callService("select", "select_option", {
          entity_id: this._recipe, option: menu.chosen,
        });
      } catch (err) {
        this._toast(this._errorText(err));
      }
    } else if (action === "rename") {
      this._openDialog({ kind: "rename", recipe: menu.id || menu.chosen, name: menu.chosen });
    } else if (action === "delete") {
      this._openDialog({ kind: "delete", recipe: menu.id || menu.chosen, name: menu.chosen });
    } else if (action === "save_new") {
      this._openDialog({ kind: "save_new", loading: true, name: "" });
      let list = null;
      try {
        list = await this._list();
      } catch (err) {
        if (this._dialog && this._dialog.kind === "save_new") {
          this._dialog = { ...this._dialog, loading: false, error: this._errorText(err) };
          this._renderDialog();
        }
        return;
      }
      // 1.1.0b2: a pour-over profile has no pump parameters: ratio and
      // temperature as they run are the values it adds (and no profile
      // definition to ask for).
      if (list.method === "pourover" && (list.current || {}).method === "pourover") {
        if (!this._dialog || this._dialog.kind !== "save_new") return;
        const current = list.current || {};
        this._dialog = {
          ...this._dialog,
          loading: false,
          current,
          pour: this._pourDialogValues(list),
          grindConfig: list.grind_config || null,
          doseConfig: list.dose_config || null,
          name: suggestRecipeName(current, (list.recipes || []).map((r) => r.name)),
        };
        this._renderDialog();
        return;
      }
      // Which values the tile calls "Target" (same rule as the tile); without
      // the definition the dialog names them by their field.
      let targetKeys = [];
      try {
        const def = await this._hass.callWS({
          type: `${DOMAIN}/profile`, entity_id: this._recipe,
          label: (list.current || {}).profile, language: this._language(),
        });
        targetKeys = stopTargetKeys(def, !!(def && def.auto_stop_target));
      } catch (_err) { /* the field's name then */ }
      if (!this._dialog || this._dialog.kind !== "save_new") return;
      const current = list.current || {};
      this._dialog = {
        ...this._dialog,
        loading: false,
        current,
        paramEntities: list.param_entities || {},
        // 1.0.0: an own profile's adjustable values (phase and field).
        paramInfo: Object.fromEntries(Object.entries((list.param_info || {})[current.profile] || {})
          .map(([k, v]) => [k, targetKeys.includes(k) ? { ...v, target: true } : v])),
        grindConfig: list.grind_config || null,
        doseConfig: list.dose_config || null,
        name: suggestRecipeName(current, (list.recipes || []).map((r) => r.name)),
      };
      this._renderDialog();
    }
  }

  _fmtNum(v) {
    const n = Number(v);
    const d = Number.isInteger(n) ? 0 : Number.isInteger(Math.round(n * 1000) / 100) ? 1 : 2;
    return n.toLocaleString(lang(this._hass), { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  // The values "save as new" adds for a pour-over profile: ratio and
  // temperature as they run (set by hand, else the recipe's, else the
  // profile's standard).
  _pourDialogValues(list) {
    const cur = list.current || {};
    const profile = (list.pourover_profiles || []).find((p) => String(p.id) === String(cur.profile)) || {};
    const run = list.pourover_running || {};
    return {
      ratio: run.ratio != null ? run.ratio : profile.ratio,
      temperature: run.temperature != null ? run.temperature : profile.temperature,
    };
  }

  _openDialog(dialog) {
    this._dialog = dialog;
    this._renderDialog();
  }

  _closeDialog() {
    const el = this._q(this._dlg, "dialog");
    if (el && typeof el.close === "function" && el.open) {
      try {
        el.close();
      } catch (_err) {
        // closed
      }
    }
    this._dialog = null;
    this._renderDialog();
  }

  // The values "save as new recipe" takes over: bean, profile, ratio, the
  // profile's parameters (units from their numbers).
  _valuesHtml(current, paramEntities, paramInfo = {}, grindConfig = null, doseConfig = null, pour = null) {
    const row = (label, value) => `<div class="kv"><span class="k">${escapeHtml(label)}</span><span class="v">${escapeHtml(value)}</span></div>`;
    const rows = [
      row(this._t("recipe_bean"), current.bean_name || this._t("recipe_none")),
      row(this._t(pour ? "recipe_profile_pour" : "recipe_profile"), current.profile_name || this._t("recipe_none")),
    ];
    // 1.1.0b2: a pour-over profile: ratio and temperature as they run.
    if (pour) {
      if (pour.ratio != null) rows.push(row(this._t("pour_ratio"), `1 : ${this._fmtNum(pour.ratio)}`));
      if (pour.temperature != null) rows.push(row(this._t("pour_temperature"), `${this._fmtNum(pour.temperature)} °C`));
    } else if (current.ratio != null) {
      // 1.0.0b3: no ratio for a profile that ends the shot by itself (null).
      rows.push(row(this._t("recipe_ratio"), current.ratio > 0 ? `1 : ${this._fmtNum(current.ratio)}` : this._t("preview_off")));
    }
    // 1.0.0b5: the grind setting, when set (with the step's decimals).
    if (current.grind != null) {
      rows.push(row(this._t("recipe_grind"), formatGrind(current.grind, grindConfig && grindConfig.step, lang(this._hass))));
    }
    // 1.0.0b8: the dose, when set.
    if (current.dose != null) {
      rows.push(row(this._t("recipe_dose"), `${formatGrind(current.dose, (doseConfig && doseConfig.step) || 0.5, lang(this._hass))} g`));
    }
    for (const [key, value] of Object.entries(current.params || {})) {
      const info = paramInfo && paramInfo[key];
      if (info) {
        // An own profile's value (1.0.0): its phase and field.
        const { label, unit, ratio } = ownParamLabel(info, lang(this._hass));
        rows.push(row(label, ratio ? `1 : ${this._fmtNum(value)}` : `${this._fmtNum(value)}${unit ? ` ${unit}` : ""}`));
        continue;
      }
      const eid = paramEntities && paramEntities[key];
      const st = eid && this._hass && this._hass.states[eid];
      const unit = (st && st.attributes && st.attributes.unit_of_measurement) || PARAM_UNITS[key] || "";
      rows.push(row(this._t(`param_${key}`), `${this._fmtNum(value)}${unit ? ` ${unit}` : ""}`));
    }
    return `<div class="values" data-role="values">${rows.join("")}</div>`;
  }

  _renderDialog() {
    if (!this._dlg) return;
    const d = this._dialog;
    if (!d) {
      this._dlg.innerHTML = "";
      syncPageScrollLock();
      return;
    }
    const title = this._t(d.kind === "save_new" ? "recipe_save_new_title"
      : d.kind === "rename" ? "recipe_rename_title" : "recipe_delete_title");
    const ok = this._t(d.kind === "save_new" ? "recipe_ok_save"
      : d.kind === "rename" ? "recipe_ok_rename" : "recipe_ok_delete");
    let body = "";
    if (d.kind === "delete") {
      body = `<p class="text">${escapeHtml(this._t("recipe_delete_text").replace("{name}", d.name || ""))}</p>`;
    } else {
      body = `<label class="field"><span class="lbl">${escapeHtml(this._t("recipe_name"))}</span>`
        + `<input type="text" maxlength="60" autocomplete="off" value="${escapeHtml(d.name || "")}"${d.loading ? " disabled" : ""}></label>`;
      if (d.kind === "save_new" && d.current) {
        body += this._valuesHtml(d.current, d.paramEntities, d.paramInfo, d.grindConfig, d.doseConfig, d.pour || null);
        // Only when a target shot time is taken over (profile Target time)
        // and its number exists (a station without a machine switch has
        // none: the hint would name a setting that is not there).
        const timeHint = d.current.params && d.current.params.target_shot_time != null
          && d.paramEntities && d.paramEntities.target_shot_time
          ? ` ${this._t("recipe_target_time_hint")}` : "";
        body += `<p class="hint">${escapeHtml(this._t("recipe_values_hint") + timeHint)}</p>`;
      }
    }
    const error = d.error ? `<p class="error" role="alert">${escapeHtml(d.error)}</p>` : "";
    const busy = this._busy || d.loading;
    this._dlg.innerHTML = `<dialog class="dialog" aria-labelledby="coffee-assistant-recipe-title" data-kind="${d.kind}">`
      + `<h2 id="coffee-assistant-recipe-title">${escapeHtml(title)}</h2>${body}${error}`
      + `<div class="actions"><button class="text-btn" data-action="cancel">${escapeHtml(this._t("recipe_cancel"))}</button>`
      + `<button class="filled-btn${d.kind === "delete" ? " danger" : ""}" data-action="ok"${busy ? " disabled" : ""}>${escapeHtml(ok)}</button></div>`
      + `</dialog>`;
    const el = this._q(this._dlg, "dialog");
    if (el) {
      el.addEventListener("cancel", () => {
        this._dialog = null;
        this._renderDialog();
      });
      el.addEventListener("close", () => { // without ``cancel``: hidden, or from outside
        if (!el.open && this._q(this._dlg, "dialog") === el) {
          this._dialog = null;
          this._renderDialog();
        }
      });
      if (typeof el.showModal === "function") {
        try {
          el.showModal();
        } catch (_err) {
          el.setAttribute("open", "");
        }
      } else {
        el.setAttribute("open", "");
      }
      lockPageScroll(el);
      const input = this._q(el, "input");
      if (input && typeof input.focus === "function" && !d.loading) {
        input.focus();
        if (typeof input.select === "function") input.select();
      }
    }
  }

  // The dialog's main button (name: the text field's value).
  async _submit(name) {
    const d = this._dialog;
    if (!d || this._busy || d.loading) return;
    await this._flushGrind();
    const typed = String(name !== undefined ? name : d.name || "").trim();
    if ((d.kind === "save_new" || d.kind === "rename") && !typed) {
      // An empty name would mean "overwrite the chosen recipe" to the
      // service: refused here, the dialog says why.
      this._dialog = { ...d, name: name !== undefined ? name : d.name, error: this._t("recipe_name_required") };
      this._renderDialog();
      return;
    }
    this._busy = true;
    const submitted = { ...d, name: name !== undefined ? name : d.name, error: null };
    this._dialog = submitted;
    this._renderDialog();
    try {
      if (d.kind === "save_new") {
        await this._call("save_recipe", { name: (name ?? d.name ?? "").trim() });
      } else if (d.kind === "rename") {
        await this._call("rename_recipe", { recipe: d.recipe, name: (name ?? d.name ?? "").trim() });
      } else if (d.kind === "delete") {
        await this._call("delete_recipe", { recipe: d.recipe });
      }
      this._busy = false;
      // Cancelled (or another dialog opened) meanwhile: leave it alone.
      if (this._dialog === submitted) this._closeDialog();
    } catch (err) {
      this._busy = false;
      if (this._dialog !== submitted) return;
      // Stays open with the reason (e.g. a name that is taken).
      this._dialog = { ...submitted, error: this._errorText(err) };
      this._renderDialog();
    }
  }
}

// Theme tokens only: the badge and the marked controls in the warning
// colour, the dialog like Home Assistant's dialogs (surface, primary).
CoffeeAssistantRecipeSelect.styles = `
  /* one grid cell: the recipe button and, over its top right corner, ⋮ (both
     start at the row's top, also in a feature row higher than the button) */
  :host { position: relative; grid-template-columns: minmax(0, 1fr); align-content: center; width: 100%; }
  .recipe { display: block; grid-area: 1 / 1; min-width: 0; }
${CoffeeAssistantPickerElement.buttonStyles}  .bar { display: contents; }
  .badge { flex: none; padding: 2px 8px; border-radius: 10px; font-family: var(--ha-font-family-body, inherit); font-size: 11px; font-weight: var(--ha-font-weight-medium, 500); line-height: 1.4; color: var(--primary-text-color); background: color-mix(in srgb, ${WARN_COLOR} 22%, transparent); border: 1px solid ${WARN_COLOR}; white-space: nowrap; }
  .recipe .rbtn { padding-right: 56px; } /* the ⋮ target (44px, 6px from the edge) and 6px to the text */
  .more { grid-area: 1 / 1; justify-self: right; align-self: start; position: relative; width: 44px; height: 44px; margin: 6px 6px 0 0; padding: 0; border: none; border-radius: 50%; color: var(--primary-text-color); background: none; cursor: pointer; display: flex; align-items: center; justify-content: center; }
  .more::after { content: ""; position: absolute; inset: 0; } /* the whole 44px square taps, also the corners the circle cuts */
  .more:hover:not([disabled]) { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .more[disabled] { opacity: 0.4; cursor: not-allowed; }
  .more svg { width: 20px; height: 20px; fill: currentColor; }
  .more:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .dlg-host { display: contents; } /* no grid row for the dialogs */
${CoffeeAssistantPickerElement.menuStyles}  .dialog { width: min(440px, calc(100vw - 32px)); box-sizing: border-box; padding: 24px; border: none; border-radius: var(--ha-dialog-border-radius, 24px); /* opaque: the page colour under the theme's surface (which may be translucent) */ background-color: var(--primary-background-color); background-image: linear-gradient(var(--ha-dialog-surface-background, var(--card-background-color, var(--primary-background-color))), var(--ha-dialog-surface-background, var(--card-background-color, var(--primary-background-color)))); color: var(--primary-text-color); font-family: var(--ha-font-family-body, inherit); }
  .dialog { overscroll-behavior: contain; }
  .dialog::backdrop { background: var(--mdc-dialog-scrim-color, transparent); backdrop-filter: var(--ha-dialog-scrim-backdrop-filter, var(--dialog-backdrop-filter, brightness(68%))); }
  .dialog h2 { margin: 0 0 18px; font-size: 22px; font-weight: 400; }
${CoffeeAssistantPickerElement.fieldStyles}  .values { display: flex; flex-direction: column; padding: 4px 14px; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 5%, transparent); }
  .kv { display: flex; justify-content: space-between; gap: 12px; padding: 10px 0; font-size: 13px; border-bottom: 1px solid var(--divider-color); }
  .kv:last-child { border-bottom: none; }
  .k { color: var(--secondary-text-color); }
  .v { text-align: right; overflow-wrap: anywhere; }
  .hint, .text { margin: 18px 0 0; font-size: 12px; line-height: 1.5; color: var(--secondary-text-color); }
  .text { font-size: 14px; color: var(--primary-text-color); margin-top: 0; }
${CoffeeAssistantPickerElement.formStyles}`;


// ------------------------------------------- bean and brew profile pickers
//
// Decision 0095: the bean and the brew profile of the recipe tile are buttons
// like the recipe button; each opens a picker dialog. Both dialogs read one
// websocket answer (``coffee_assistant/choices``). The functions here hold the
// logic (no DOM), the classes below draw it.

const PROFILE_GROUPS = ["flow", "pressure", "power", "pourover"];
const BEAN_RECENT_DAYS = 14;

// What the profile picker shows for the profiles of the answer and the
// user's choices (``state``: {query, group: "all" | group, origin: null |
// "own" | "builtin"}): the offered group and origin chips, the last used
// profiles (only with no search and no filter), the groups and whether
// nothing matches.
function profileModel(profiles, state, language) {
  const all = Array.isArray(profiles) ? profiles : [];
  const cmp = (a, b) => pickerCompare(a.name, b.name, language) || pickerCompare(a.id, b.id, language);
  const present = PROFILE_GROUPS.filter((g) => all.some((p) => p.group === g));
  const hasOrigins = all.some((p) => p.builtin) && all.some((p) => !p.builtin);
  // A filter whose chip is not drawn, or whose value is gone, counts as "all".
  const group = present.length > 1 && present.includes(state.group) ? state.group : PICK_ALL;
  const origin = hasOrigins && (state.origin === "own" || state.origin === "builtin") ? state.origin : null;
  const terms = foldText(state.query || "").split(/\s+/).filter(Boolean);
  const filtered = !!(terms.length || group !== PICK_ALL || origin);
  const shown = all.filter((p) => {
    if (group !== PICK_ALL && p.group !== group) return false;
    if (origin && p.builtin !== (origin === "builtin")) return false;
    const hay = foldText(`${p.name} ${(p.phases || []).join(" ")}`);
    return terms.every((t) => hay.includes(t));
  });
  const groups = PROFILE_GROUPS
    .map((g) => ({ key: g, items: shown.filter((p) => p.group === g).sort(cmp) }))
    .filter((g) => g.items.length);
  const recent = filtered ? [] : all
    .filter((p) => !p.unavailable && recipeLastUsed(p) != null)
    .sort((a, b) => recipeLastUsed(b) - recipeLastUsed(a) || cmp(a, b))
    .slice(0, PICK_RECENT_MAX);
  return { group, origin, present, hasOrigins, recent, groups, empty: !shown.length };
}

// The usage group of a bean: never brewed, brewed within the last
// BEAN_RECENT_DAYS calendar days, or longer ago.
function beanUsageGroup(bean, now) {
  const t = recipeLastUsed(bean);
  if (t == null) return "new";
  const day = (x) => Date.UTC(x.getFullYear(), x.getMonth(), x.getDate());
  return Math.round((day(now) - day(new Date(t))) / 86400000) <= BEAN_RECENT_DAYS ? "used" : "old";
}

// What the bean picker shows (``state``: {query, method: "all" | "espresso" |
// "pourover"}): the groups by usage, alphabetical in each. A method filter
// needs recipes of both methods; a bean without a recipe is under "all" only.
function beanModel(beans, state, now, language) {
  const all = Array.isArray(beans) ? beans : [];
  const has = (b, m) => (b.recipes || []).some((r) => r.method === m);
  const methods = all.some((b) => has(b, "espresso")) && all.some((b) => has(b, "pourover"));
  const method = methods && (state.method === "espresso" || state.method === "pourover") ? state.method : PICK_ALL;
  const terms = foldText(state.query || "").split(/\s+/).filter(Boolean);
  const shown = all.filter((b) => (method === PICK_ALL || has(b, method)) && terms.every((t) => foldText(b.name).includes(t)));
  const groups = ["new", "used", "old"]
    .map((key) => ({
      key,
      items: shown.filter((b) => beanUsageGroup(b, now) === key)
        .sort((a, b) => pickerCompare(a.name, b.name, language) || pickerCompare(a.id, b.id, language)),
    }))
    .filter((g) => g.items.length);
  return { method, methods, groups, empty: !shown.length };
}

// Why a bean name is refused (the integration's rules as ``bean_name`` of
// the answer lists them), or null. ``own``: the bean that is renamed.
function beanNameError(name, beans, own, rules) {
  const low = String(name || "").trim().toLowerCase();
  if (!low) return null;
  if (((rules && rules.reserved) || []).includes(low)) return "reserved";
  return (beans || []).some((b) => b.id !== own && String(b.name).trim().toLowerCase() === low) ? "taken" : null;
}

// The hint under the rename field: how many recipes are renamed with the
// bean, with one example (null: none, or nothing changes).
function beanRenameHint(bean, name) {
  const typed = String(name || "").trim();
  if (!bean || !typed || typed === bean.name) return null;
  const moved = (bean.recipes || []).filter((r) => r.follows_rename);
  if (!moved.length) return null;
  return { count: moved.length, example: `${typed} ${String(moved[0].name).slice(String(bean.name).length + 1)}` };
}

// A profile's shape, small: no texts, no hatching. ``data``: the answer's
// full_flow / pump_min / model_min / max_pressure.
function miniGraphHtml(profile, data, width, height) {
  const def = (profile && profile.definition) || {};
  const W = 100;
  const H = 36;
  const top = 4;
  const bottom = H - 2;
  const line = (d, color, extra = "") => `<path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"${extra}></path>`;
  const area = (d, color, opacity) => `<path d="${d}" fill="${color}" fill-opacity="${opacity}" stroke="none"></path>`;
  const y = (p) => bottom - (Math.max(0, Math.min(100, p)) / 100) * (bottom - top);
  let body = "";
  if (profile && profile.method === "pourover") {
    const model = pourModel(def, 100);
    const x = (t) => 1 + (t / model.xmax) * (W - 2);
    const gy = (g) => bottom - Math.max(0, Math.min(1, g / model.total)) * (bottom - top);
    body = line(model.ramps.pts.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${gy(p[1]).toFixed(1)}`).join(""), FLOW_COLOR);
  } else if (def.standard) {
    body = line(`M1,${top}L${W - 1},${top}`, PUMP_COLOR);
  } else if (def.throttle === "target_time") {
    body = line(`M1,${top}L${W - 1},${top}`, PUMP_COLOR, ' stroke-dasharray="4 3"');
  } else {
    const preview = profilePreview(def, data && data.full_flow, (data && data.pump_min) || 0, data && data.model_min, data && data.max_pressure);
    if (preview && preview.kind === "graph" && preview.tMax > 0) {
      const x = (t) => 1 + (t / preview.tMax) * (W - 2);
      const colorOf = (seg) => (seg.kind === "pressure" ? PRESSURE_COLOR : seg.kind === "flow" || seg.flow != null ? FLOW_COLOR : PUMP_COLOR);
      body = preview.segments.map((seg) => {
        const fade = seg.fade ? ' stroke-opacity="0.45"' : "";
        if (seg.type === "pause") {
          return line(`M${x(seg.t0).toFixed(1)},${bottom}L${x(seg.t1).toFixed(1)},${bottom}`, PUMP_COLOR, ' stroke-dasharray="1 4"' + fade);
        }
        const color = colorOf(seg);
        if (seg.type === "open") {
          const x0 = x(seg.t0).toFixed(1);
          const x1 = x(seg.t1).toFixed(1);
          const y0 = (seg.level != null ? y(seg.level) : top).toFixed(1);
          return area(`M${x0},${y0}L${x1},${y0}L${x1},${bottom}L${x0},${bottom}Z`, color, seg.fade ? 0.12 : 0.24)
            + (seg.level != null ? line(`M${x0},${y0}L${x1},${y0}`, color, fade) : "");
        }
        const d = seg.pts.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
        const ramp = (seg.kind === "pressure" || seg.kind === "flow") && seg.pts.length > 1
          ? area(`${d}L${x(seg.pts[seg.pts.length - 1][0]).toFixed(1)},${bottom}L${x(seg.pts[0][0]).toFixed(1)},${bottom}Z`, color, 0.24) : "";
        return ramp + line(d, color, (seg.dashed ? ' stroke-dasharray="4 3"' : "") + fade);
      }).join("");
    }
  }
  return `<svg class="mini" width="${width}" height="${height}" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">`
    + `<line x1="1" x2="${W - 1}" y1="${bottom}" y2="${bottom}" stroke="var(--divider-color)" stroke-width="1" vector-effect="non-scaling-stroke"></line>${body}</svg>`;
}

const PICK_PLUS = `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>`;

// What the bean and the profile feature share: the button's wrapper, one
// websocket answer per opening, rows of choices. A subclass gives the entity
// (``_entity``), the data key (``_dataKey``) and the texts.
class CoffeeAssistantChoiceElement extends CoffeeAssistantPickerElement {
  constructor() {
    super();
    this._entity = null;
    this._data = null; // the choices answer of this opening
    this._dataFor = null; // the option lists it was fetched for
    this._fresh = false; // the latest fetch answered
    this._fetchFailed = false;
    this._job = null; // the latest _refetch
    this._btnHtml = null;
  }

  disconnectedCallback() {
    restoreFeatureWrapper(this);
    this._closePicker();
  }

  set hass(hass) {
    this._hass = hass;
    // (An explicit entity of the config may be no entity of this integration.)
    if (!hassMoved(this, hass, this._config && this._config.entity ? [String(this._config.entity)] : [])) return;
    this._update();
  }

  get hass() {
    return this._hass;
  }

  _state() {
    return this._entity && this._hass ? this._hass.states[this._entity] || null : null;
  }

  // unavailable / unknown is not knowing: nothing can be chosen.
  _available() {
    return isKnownState(this._state());
  }

  // What the answer depends on: the options of the select, and the recipe
  // select of the scale (recipes are counted per bean and profile).
  _optionsKey() {
    const st = this._state();
    const rid = this._hass ? findRecipeSelect(this._hass, this._context) : null;
    const recipe = rid ? this._hass.states[rid] : null;
    const list = (x) => ((x && x.attributes && x.attributes.options) || []).join("\u0001");
    return [list(st), recipe ? recipe.state : "", list(recipe)].join("\u0000");
  }

  // The answer is there and belongs to the present options.
  _current() {
    return this._fresh && this._dataFor === this._optionsKey();
  }

  _build() {
    if (this._inner) return this._inner;
    const wrap = document.createElement("div");
    wrap.className = "choice";
    if (wrap.style) {
      wrap.style.display = "block";
      wrap.style.width = "100%";
    }
    const style = document.createElement("style");
    style.textContent = CoffeeAssistantPickerElement.buttonStyles + CoffeeAssistantPickerElement.menuStyles
      + CoffeeAssistantPickerElement.fieldStyles + CoffeeAssistantPickerElement.formStyles
      + CoffeeAssistantPickerElement.pickerStyles + CoffeeAssistantChoiceElement.styles;
    const dlg = document.createElement("div");
    dlg.className = "dlg-host";
    this._sendGrindOnTouch(wrap);
    this.shadowRoot.appendChild(wrap);
    this.shadowRoot.appendChild(style);
    this.shadowRoot.appendChild(dlg);
    this._inner = wrap;
    this._pick = dlg;
    return wrap;
  }

  _pickerAvailable() {
    // Once open, the dialog stays (a typed entry is never lost); choosing is
    // refused while the select is not available.
    return !!this._picker || this._available();
  }

  _pickerClasses() {
    return " compact";
  }

  _fetchChoices() {
    return this._hass.callWS({ type: `${DOMAIN}/choices`, entity_id: this._entity, language: this._language() });
  }

  _validChoices(res) {
    return !!res && Array.isArray(res.profiles) && Array.isArray(res.beans);
  }

  async _fetchPick() {
    this._dataFor = this._optionsKey();
    this._fresh = false;
    this._fetchFailed = false;
    return this._fetchChoices();
  }

  _pickArrived(res) {
    const valid = this._validChoices(res);
    if (valid) this._data = res;
    this._fresh = valid;
    this._fetchFailed = !valid;
    this._pickError = !this._data;
  }

  _pickFailed() {
    this._fresh = false;
    this._fetchFailed = true;
    this._pickError = !this._data;
  }

  _beforePick() {
    this._data = null;
    this._dataFor = null;
    this._fresh = false;
    this._fetchFailed = false;
  }

  // The options changed while the dialog is open (a bean, profile or recipe
  // added or removed elsewhere): fetch again, keeping what is shown
  // meanwhile. Resolves when the newest fetch is drawn.
  _refetch() {
    const token = ++this._pickToken;
    const job = (async () => {
      let res = null;
      let failed = false;
      try {
        res = await this._fetchPick();
      } catch (_err) {
        failed = true;
      }
      // Overtaken by a newer fetch: wait for that one.
      if (token !== this._pickToken) return this._job !== job ? this._job : undefined;
      if (!this._picker) return undefined;
      if (failed) this._pickFailed();
      else this._pickArrived(res);
      this._pickerRefresh();
      return undefined;
    })();
    this._job = job;
    return job;
  }

  // A button that is drawn anew (a chosen filter, the delete form while it
  // reads) keeps the focus.
  _pickerRefresh() {
    const active = this.shadowRoot.activeElement;
    const { action, id, value } = (active && active.dataset) || {};
    super._pickerRefresh();
    if (action && !this._focusNext && !active.isConnected) {
      const again = this._q(this._pick, `[data-action="${action}"]${id ? `[data-id="${id}"]` : ""}${value ? `[data-value="${value}"]` : ""}`);
      if (again && !again.disabled) again.focus({ preventScroll: true });
    }
  }

  _syncPicker() {
    if (!this._picker) return;
    if (this._dataFor != null && this._dataFor !== this._optionsKey()) this._refetch();
    this._pickerRefresh();
  }

  _loadingHtml(errorKey, loadingKey) {
    if (this._data) return null;
    if (this._pickError) return `<p class="pempty" role="alert">${escapeHtml(this._t(errorKey))}</p>`;
    return `<div class="ploading" role="status" aria-busy="true" aria-label="${escapeHtml(this._t(loadingKey))}">`
      + `<span class="pskel"></span><span class="pskel"></span><span class="pskel"></span><span class="pskel"></span></div>`;
  }

  // "3 recipes" / "1 recipe" / "No recipe".
  _recipeCount(n) {
    if (!n) return this._t("choice_recipes_none");
    return n === 1 ? this._t("choice_recipes_one") : this._t("choice_recipes").replace("{n}", String(n));
  }

  // The last use and the number of brews right of a row; on a phone the last
  // use stands in the second line (``.inl``) and the number is left out.
  _usageHtml(item) {
    const n = recipeUses(item);
    const last = escapeHtml(formatLastUsed(item.last_used, this._now(), lang(this._hass), this._pickWords()));
    return {
      right: `<span class="pright"><span>${last}</span><span>${n ? escapeHtml(this._t("picker_brewed").replace("{n}", String(n))) : "&nbsp;"}</span></span>`,
      inline: `<span class="inl"> · ${last}</span>`,
    };
  }

  _pickWords() {
    return {
      today: this._t("picker_today"),
      yesterday: this._t("picker_yesterday"),
      days_ago: this._t("picker_days_ago"),
      never: this._t("picker_never"),
    };
  }

  _toast(message) {
    if (typeof this.dispatchEvent !== "function" || typeof CustomEvent === "undefined") return;
    this.dispatchEvent(new CustomEvent("hass-notification", {
      detail: { message }, bubbles: true, composed: true,
    }));
  }

  _errorText(err) {
    return (err && (err.message || (err.error && err.error.message))) || this._t("choice_error");
  }

  // A choice: a grind tap first, then the select entity sets it (as the
  // dropdown did); the dialog closes. The chosen one already: only closes.
  async _select(option) {
    if (!this._available()) return;
    const st = this._state();
    if (st.state === option) {
      this._closePicker();
      return;
    }
    await this._flushGrind();
    this._closePicker();
    try {
      await this._hass.callService("select", "select_option", { entity_id: this._entity, option });
    } catch (err) {
      this._toast(this._errorText(err));
    }
  }
}

CoffeeAssistantChoiceElement.styles = `
  :host { display: block; width: 100%; }
  .choice { border-radius: 10px; }
  .choice .rbadge svg { width: 20px; height: 20px; }
  .rbtn.profile { display: block; padding: 0; --ca-graph-surface: color-mix(in srgb, var(--primary-text-color) 6%, var(--card-background-color, var(--ha-card-background))); }
  .rbtn.profile:hover:not([disabled]), .rbtn.profile.open { --ca-graph-surface: color-mix(in srgb, var(--primary-text-color) 10%, var(--card-background-color, var(--ha-card-background))); }
  .rrow { display: flex; align-items: center; gap: 12px; min-height: 56px; box-sizing: border-box; padding: 10px 12px; }
  .rbtn.profile coffee-assistant-profile-preview { display: block; width: 100%; }
  .chips.split { column-gap: 8px; }
  .chips.split .chip-row { column-gap: 8px; }
  .mini { display: block; flex: none; }
  .rcard .mini { width: 100%; margin-bottom: 4px; }
  .pline { position: relative; display: flex; align-items: center; }
  .pline:hover { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .pline.current { background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  .pline .prow, .pline .prow:hover, .pline .prow.current { flex: 1; min-width: 0; background: none; }
  .prow[disabled] { cursor: not-allowed; }
  .prow[disabled] .mini, .prow[disabled] .pname, .prow[disabled] .pbadge { opacity: 0.4; }
  .prow[disabled]:hover { background: none; }
  .pmore { flex: none; width: 44px; height: 44px; margin-right: 8px; padding: 0; border: none; border-radius: 50%; background: none; color: inherit; display: flex; align-items: center; justify-content: center; cursor: pointer; }
  .pmore:hover { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .pmore svg { width: 20px; height: 20px; fill: currentColor; }
  .pmenu { position: absolute; z-index: 1; right: 12px; top: calc(100% - 6px); min-width: 200px; border-radius: var(--ha-card-border-radius, 12px); background-color: var(--primary-background-color); background-image: linear-gradient(var(--card-background-color, var(--primary-background-color)), var(--card-background-color, var(--primary-background-color))); box-shadow: 0 4px 16px var(--shadow-color, color-mix(in srgb, black 25%, transparent)); }
  .padd { flex: none; display: flex; align-items: center; gap: 6px; height: 44px; padding: 0 12px; border: none; border-radius: 22px; background: none; color: var(--primary-color); font: inherit; font-size: 14px; font-weight: var(--ha-font-weight-medium, 500); cursor: pointer; margin-left: auto; }
  .prow1 h2 { flex: 0 1 auto; min-width: 0; }
  .prow1 .pclose { margin-left: auto; }
  .prow1 .padd + .pclose { margin-left: 0; }
  .prow1 { gap: 4px; }
  .pform { display: flex; flex-direction: column; gap: 10px; margin: 8px 16px; padding: 14px; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 5%, transparent); }
  .pform .field { margin-bottom: 0; }
  .pform .field input { width: 100%; }
  .pform .error { margin: 0; }
  .pform .note { margin: 0; font-size: 13px; color: var(--secondary-text-color); overflow-wrap: anywhere; }
  .pform .ptext { margin: 0; font-size: 14px; overflow-wrap: anywhere; }
  .pform ul { margin: 0; padding-left: 20px; font-size: 14px; overflow-wrap: anywhere; }
  .pform .actions { margin-top: 0; flex-wrap: wrap; }
  .pform .text-btn, .pform .filled-btn { height: 44px; border-radius: 22px; }
  .padd:focus-visible, .pmore:focus-visible, .text-btn:focus-visible, .filled-btn:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .paddq { margin: 0 16px; }
  .inl { display: none; }
  @media (max-width: 600px) {
    .compact .pright { display: none; }
    .compact .inl { display: inline; }
    .chips.split { flex-direction: column; align-items: flex-start; row-gap: 0; }
    .chips.split .chip-sep { display: none; }
    .chips.split .chip-row { column-gap: 6px; }
    .chips.split .chip span { padding: 0 11px; }
    .compact .mini { width: 92px; }
    .compact .rcard .mini { width: 100%; }
  }
`;

// Tile feature: the bean of the same scale. A button that opens the bean
// picker (choose, add, rename, delete). Without a bean entity nothing; without
// beans "No bean" (else the first could not be added). An explicit entity of
// another integration (YAML) keeps Home Assistant's own dropdown.
class CoffeeAssistantBeanSelect extends CoffeeAssistantChoiceElement {
  constructor() {
    super();
    this._native = null; // HA's dropdown for a foreign entity
    this._waiting = false;
    this._cacheKey = null; // [hass.entities, context entity, config]
    this._candidates = [];
    this._busy = false;
    this._form = 0; // counts forms and closings: a late answer is not a newer form's
    this._sending = null; // the form whose service call is on the way
    this._focusNext = null;
    if (this.shadowRoot.addEventListener) {
      this.shadowRoot.addEventListener("keydown", (ev) => this._onKey(ev));
      this.shadowRoot.addEventListener("input", (ev) => {
        const t = ev.target;
        if (t && t.dataset && t.dataset.role === "name") this._nameInput(t.value);
      });
    }
  }

  static getStubConfig() {
    return { type: "custom:coffee-assistant-bean-select" };
  }

  // Registry lookup only when the registry, the tile's entity or the
  // config changed; which candidate has a state on every update.
  _beanCandidates() {
    const hass = this._hass;
    const key = [hass.entities, this._context && this._context.entity_id, this._config];
    const old = this._cacheKey;
    if (!old || old.some((v, i) => v !== key[i])) {
      this._cacheKey = key;
      this._candidates = beanCandidates(hass, this._context, this._config);
      CoffeeAssistantBeanSelect.lookups++;
    }
    return this._candidates;
  }

  _isOwnBean(id) {
    const e = this._hass.entities && this._hass.entities[id];
    return !!e && e.platform === DOMAIN && e.translation_key === "bean";
  }

  _update() {
    if (!this._config || !this._hass) return;
    const bean = pickBean(this._hass, this._beanCandidates());
    if (bean && !this._isOwnBean(bean)) {
      this._updateNative(bean);
      return;
    }
    if (this._native) {
      this._native.remove();
      this._native = null;
    }
    const inner = bean ? this._build() : null;
    // Nothing to show: no height, no row of its own.
    setFeatureHidden(this, !inner, "block");
    if (inner && inner.style) inner.style.display = "block";
    if (!inner) {
      this._closePicker();
      return;
    }
    if (bean !== this._entity) {
      this._closePicker();
      this._entity = bean;
    }
    this._renderTrigger();
    // 0.9.0: marked when the bean differs from the chosen recipe.
    const modified = recipeModified(this._hass, this._context).has("bean");
    if (inner.style && (modified || inner.style.outline)) {
      inner.style.outline = modified ? `1px solid ${WARN_COLOR}` : "";
      inner.style.outlineOffset = modified ? "-1px" : "";
    }
    this._syncPicker();
  }

  // An explicit entity that is no bean select of this integration: Home
  // Assistant's own select-options feature (as before the picker).
  _updateNative(bean) {
    this._closePicker();
    if (this._inner && this._inner.style) this._inner.style.display = "none";
    this._entity = null;
    if (!this._native) {
      if (!customElements.get(NATIVE_SELECT)) {
        if (!this._waiting && customElements.whenDefined) {
          this._waiting = true;
          const timer = setTimeout(() => {
            if (customElements.get(NATIVE_SELECT) || CoffeeAssistantBeanSelect.warned) return;
            CoffeeAssistantBeanSelect.warned = true;
            console.warn(`coffee-assistant-bean-select: Home Assistant's ${NATIVE_SELECT} is not available; the bean select stays hidden`);
          }, CoffeeAssistantBeanSelect.WAIT_WARN_MS);
          customElements.whenDefined(NATIVE_SELECT).then(() => {
            clearTimeout(timer);
            this._update();
          });
        }
        setFeatureHidden(this, true, "block");
        return;
      }
      const el = document.createElement(NATIVE_SELECT);
      // Internal to Home Assistant: should it refuse the value, no icon.
      try {
        el._dropdownIconPath = ICON_BEAN;
      } catch (_err) {
        // no icon
      }
      el.setConfig({ type: "select-options" });
      if (el.style) {
        el.style.display = "block";
        el.style.width = "100%";
      }
      this.shadowRoot.appendChild(el);
      this._native = el;
    }
    setFeatureHidden(this, false, "block");
    this._native.context = { entity_id: bean };
    this._native.hass = this._hass;
  }

  _renderTrigger() {
    const st = this._state();
    const available = this._available();
    const none = !st || st.state === "none";
    const name = !available ? "–" : none ? this._t("choice_no_bean") : st.state;
    const html = pickerButtonHtml({
      cls: `rbtn${this._picker ? " open" : ""}`,
      expanded: !!this._picker,
      disabled: !available,
      icon: `<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="${ICON_BEAN}"/></svg>`,
      mid: `<span class="rtop">${escapeHtml(this._t("choice_bean"))}</span><span class="rline"><span class="rname">${escapeHtml(name)}</span></span>`,
    });
    if (html === this._btnHtml) return;
    this._btnHtml = html;
    this._inner.innerHTML = html;
  }

  // ---- the picker

  _pickerTitle() {
    return this._t("bean_picker_title");
  }

  _pickerSearchTexts() {
    return { label: this._t("bean_search"), placeholder: this._t("bean_search") };
  }

  _pickerState() {
    return { query: "", method: PICK_ALL, menu: null, edit: null, draft: "", error: null };
  }

  _pickerHeadHtml() {
    return `<button class="padd" type="button" data-action="bean-add">${PICK_PLUS}${escapeHtml(this._t("choice_add"))}</button>`;
  }

  _model() {
    return beanModel(this._data && this._data.beans, this._picker, this._now(), lang(this._hass));
  }

  _pickerChipsHtml() {
    const p = this._picker;
    if (!p || !this._data) return "";
    const model = this._model();
    p.method = model.method;
    if (!model.methods) return "";
    const chips = [[PICK_ALL, "picker_method_all"], ["espresso", "picker_method_espresso"], ["pourover", "picker_method_pourover"]]
      .map(([v, k]) => pickerChipHtml("pick-method", v, this._t(k), p.method === v)).join("");
    return `<div class="chip-row" role="group" aria-label="${escapeHtml(this._t("picker_method"))}">${chips}</div>`;
  }

  _beanOf(id) {
    return ((this._data && this._data.beans) || []).find((b) => b.id === id) || null;
  }

  _nameErrorText(name, own) {
    const code = beanNameError(name, this._data && this._data.beans, own, this._data && this._data.bean_name);
    return code ? this._t(code === "taken" ? "bean_taken" : "bean_reserved") : "";
  }

  // The message and hint under the name field, and whether it can be sent.
  _editFeedback() {
    const p = this._picker;
    const edit = p.edit;
    const bean = edit.kind === "rename" ? this._beanOf(edit.id) : null;
    const gone = edit.kind === "rename" && !bean;
    const error = p.error || (gone ? this._t("bean_gone") : this._nameErrorText(p.draft, edit.id || null));
    const hint = bean ? beanRenameHint(bean, p.draft) : null;
    const note = !hint ? "" : hint.count === 1
      ? this._t("bean_rename_one").replace("{example}", () => hint.example)
      : this._t("bean_rename_many").replace("{n}", String(hint.count)).replace("{example}", () => hint.example);
    const typed = p.draft.trim();
    const bad = !typed || gone || !!this._nameErrorText(p.draft, edit.id || null) || this._busy
      || !this._data || !this._available();
    return { error, note, bad };
  }

  _formHtml(title, ok) {
    const e = escapeHtml;
    const p = this._picker;
    const f = this._editFeedback();
    const max = (this._data && this._data.bean_name && this._data.bean_name.max) || 60;
    return `<div class="pform" data-form="${p.edit.kind}"><label class="field"><span class="lbl">${e(title)}</span>`
      + `<input type="text" data-role="name" maxlength="${max}" autocomplete="off" enterkeyhint="done" value="${e(p.draft)}"></label>`
      + `<p class="error" role="alert"${f.error ? "" : " hidden"}>${e(f.error)}</p>`
      + `<p class="note" data-role="note"${f.note ? "" : " hidden"}>${e(f.note)}</p>`
      + `<div class="actions"><button class="text-btn" type="button" data-action="bean-cancel">${e(this._t("recipe_cancel"))}</button>`
      + `<button class="filled-btn" type="button" data-action="bean-ok"${f.bad ? " disabled" : ""}>${e(ok)}</button></div></div>`;
  }

  _deleteHtml(bean) {
    const e = escapeHtml;
    const p = this._picker;
    const recipes = bean.recipes || [];
    const n = recipes.length;
    const ok = !n ? this._t("bean_delete_ok") : n === 1 ? this._t("bean_delete_ok_one") : this._t("bean_delete_ok_many").replace("{n}", String(n));
    const error = p.error || (this._fetchFailed ? this._t("bean_load_error") : "");
    // Only a list that was just read may be confirmed.
    const locked = this._busy || !this._current() || !this._available();
    return `<div class="pform" data-form="delete"><p class="ptext">${e(this._t("bean_delete_question").replace("{name}", () => bean.name))}</p>`
      + (n ? `<p class="note">${e(this._t("bean_delete_recipes"))}</p><ul>${recipes.map((r) => `<li>${e(r.name)}</li>`).join("")}</ul>` : "")
      + `<p class="note">${e(this._t("bean_brews_stay"))}</p>`
      + `<p class="error" role="alert"${error ? "" : " hidden"}>${e(error)}</p>`
      + `<div class="actions"><button class="text-btn" type="button" data-action="bean-cancel">${e(this._t("recipe_cancel"))}</button>`
      + `<button class="filled-btn danger" type="button" data-action="bean-ok"${locked ? " disabled" : ""}>${e(ok)}</button></div></div>`;
  }

  _beanRowHtml(bean) {
    const e = escapeHtml;
    const p = this._picker;
    if (p.edit && p.edit.id === bean.id) {
      return p.edit.kind === "delete" ? this._deleteHtml(bean) : this._formHtml(this._t("bean_new_name"), this._t("recipe_ok_rename"));
    }
    const st = this._state();
    const cur = !!st && st.state === bean.name;
    const usage = this._usageHtml(bean);
    const label = this._t("bean_actions").replace("{name}", () => bean.name);
    const menu = p.menu === bean.id
      ? `<div class="pmenu"><div class="menu-items" role="menu" aria-label="${e(label)}">`
        + `<button class="item" type="button" role="menuitem" data-action="bean-rename" data-id="${e(bean.id)}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON_RENAME}"></path></svg>${e(this._t("recipe_ok_rename"))}</button>`
        + `<button class="item danger" type="button" role="menuitem" data-action="bean-delete" data-id="${e(bean.id)}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON_DELETE}"></path></svg>${e(this._t("recipe_ok_delete"))}</button>`
        + `</div></div>`
      : "";
    const off = this._available() ? "" : " disabled";
    return `<div class="pline${cur ? " current" : ""}"><button class="prow" type="button" data-action="pick" data-id="${e(bean.id)}"${cur ? ' aria-current="true"' : ""}${off}>`
      + `<span class="pbadge" aria-hidden="true"><svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="${ICON_BEAN}"/></svg></span>`
      + `<span class="pmid"><span class="pname">${e(bean.name)}</span><span class="pvals">${e(this._recipeCount((bean.recipes || []).length))}${usage.inline}</span></span>`
      + usage.right
      + `<span class="pcheck" aria-hidden="true">${cur ? PICK_CHECK : ""}</span></button>`
      + `<button class="pmore" type="button" data-action="bean-menu" data-id="${e(bean.id)}" aria-haspopup="menu" aria-expanded="${p.menu === bean.id}" aria-label="${e(label)}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON_MORE}"></path></svg></button>`
      + menu + `</div>`;
  }

  _pickerBodyHtml() {
    const p = this._picker;
    if (!p) return "";
    const loading = this._loadingHtml("bean_load_error", "bean_loading");
    // "Add" shows its field at once, also without the list.
    if (loading) {
      return (p.edit && p.edit.kind === "add" ? this._formHtml(this._t("bean_new_label"), this._t("choice_add")) : "") + loading;
    }
    const e = escapeHtml;
    const model = this._model();
    p.method = model.method;
    let html = p.notice ? `<p class="pempty" role="alert">${e(p.notice)}</p>` : "";
    if (p.edit && (p.edit.kind === "add" || (p.edit.kind === "rename" && !this._beanOf(p.edit.id)))) {
      html += this._formHtml(this._t(p.edit.kind === "add" ? "bean_new_label" : "bean_new_name"),
        this._t(p.edit.kind === "add" ? "choice_add" : "recipe_ok_rename"));
    }
    // A form stays in the list even when the search or a filter hides its bean.
    const shownIds = new Set(model.groups.flatMap((g) => g.items.map((b) => b.id)));
    if (p.edit && p.edit.id && this._beanOf(p.edit.id) && !shownIds.has(p.edit.id)) {
      html += this._beanRowHtml(this._beanOf(p.edit.id));
    }
    const titles = { new: "bean_group_new", used: "picker_recent", old: "bean_group_old" };
    for (const g of model.groups) {
      html += `<div class="grp"><h3 class="ghead">${e(this._t(titles[g.key]))}</h3>${g.items.map((b) => this._beanRowHtml(b)).join("")}</div>`;
    }
    const query = p.query.trim();
    if (model.empty) {
      html += `<p class="pempty">${e(this._t(this._data.beans.length ? "bean_empty" : "bean_none_yet"))}</p>`;
      if (query && !p.edit && !this._nameErrorText(query, null)) {
        html += `<p class="paddq"><button class="padd" type="button" data-action="bean-add-query"${this._available() ? "" : " disabled"}>${PICK_PLUS}${e(this._t("bean_add_query").replace("{name}", () => query))}</button></p>`;
      }
    }
    return html;
  }

  // The bean of an open delete form is gone (and not by this form's own
  // call): the form closes, the dialog says why, the focus goes to "Add".
  _pickArrived(res) {
    super._pickArrived(res);
    const p = this._picker;
    if (!p || !p.edit || p.edit.kind !== "delete" || !this._fresh) return;
    if (this._sending === this._form || this._beanOf(p.edit.id)) return;
    this._form++;
    this._picker = { ...p, edit: null, error: null, notice: this._t("bean_gone") };
    this._focusNext = "[data-action=bean-add]";
    this._toTop = true; // drawn above the list: scroll there
  }

  // Redraws keep the focus and caret of the name field.
  _pickerRefresh() {
    const active = this.shadowRoot.activeElement;
    const inName = active && active.dataset && active.dataset.role === "name";
    const at = inName ? [active.selectionStart, active.selectionEnd] : null;
    const dlg = this._q(this._pick, "dialog");
    super._pickerRefresh();
    if (this._toTop) {
      this._toTop = false;
      if (dlg) dlg.scrollTop = 0;
    }
    const field = this._q(this._pick, "input[data-role=name]");
    if (inName && field && field !== this.shadowRoot.activeElement) {
      // Lay out first: else WebKit scrolls to the new field all the same.
      if (dlg) void dlg.scrollHeight;
      field.focus({ preventScroll: true });
      if (at[0] != null) field.setSelectionRange(at[0], at[1]);
    }
    const next = this._focusNext;
    if (next) {
      const el = this._q(this._pick, next);
      if (el && typeof el.focus === "function") {
        this._focusNext = null;
        el.focus();
        if (el.localName === "input" && typeof el.select === "function") el.select();
      }
    }
  }

  // Typing in the name field: only the message, the hint and the button.
  _nameInput(value) {
    const p = this._picker;
    if (!p || !p.edit) return;
    p.draft = String(value);
    p.error = null;
    const form = this._q(this._pick, "[data-form]");
    if (!form) return;
    const f = this._editFeedback();
    const set = (sel, text) => {
      const el = this._q(form, sel);
      if (!el) return;
      el.textContent = text;
      el.hidden = !text;
    };
    set(".error", f.error);
    set("[data-role=note]", f.note);
    const ok = this._q(form, "[data-action=bean-ok]");
    if (ok) ok.disabled = f.bad;
    this._pickBodyHtml = this._pickerBodyHtml();
  }

  _startEdit(edit, draft = "") {
    const p = this._picker;
    if (!p) return;
    this._focusNext = edit.kind === "delete" ? "[data-action=bean-cancel]" : "input[data-role=name]";
    this._form++;
    this._picker = { ...p, menu: null, edit, draft, error: null, notice: null };
    // Deleting takes the recipes along: read them again first.
    if (edit.kind === "delete") this._refetch();
    this._pickerRefresh();
  }

  _endEdit() {
    const p = this._picker;
    if (!p) return;
    const id = p.edit && p.edit.id;
    this._focusNext = id ? `[data-action=bean-menu][data-id="${id}"]` : "[data-action=bean-add]";
    this._form++;
    this._picker = { ...p, edit: null, draft: "", error: null };
    this._pickerRefresh();
    // The head's button is not redrawn with the body.
    const head = this._focusNext && this._q(this._pick, this._focusNext);
    if (head) {
      this._focusNext = null;
      head.focus();
    }
  }

  _setMenu(id) {
    const p = this._picker;
    if (!p) return;
    this._focusNext = id ? ".pmenu .item" : `[data-action=bean-menu][data-id="${p.menu}"]`;
    this._picker = { ...p, menu: id };
    this._pickerRefresh();
  }

  _onKey(ev) {
    const p = this._picker;
    if (!p) return;
    const role = ev.target && ev.target.dataset && ev.target.dataset.role;
    if (ev.key === "Escape") {
      // First the menu or the entry, then (the dialog's own) the dialog.
      if (p.menu) {
        ev.preventDefault();
        this._setMenu(null);
      } else if (p.edit) {
        ev.preventDefault();
        this._endEdit();
      }
    } else if (ev.key === "Enter" && role === "name") {
      ev.preventDefault();
      this._submit();
    }
  }

  _onClick(ev) {
    const target = ev.target && ev.target.closest ? ev.target.closest("[data-action]") : null;
    const action = target && !target.disabled ? target.dataset.action : null;
    const p = this._picker;
    if (p && p.menu && action !== "bean-menu" && action !== "bean-rename" && action !== "bean-delete") this._setMenu(null);
    if (!action) return;
    ev.stopPropagation();
    const id = target.dataset.id;
    if (action === "pick-open") this._openPicker();
    else if (action === "pick-close") this._closePicker();
    else if (action === "pick-method") this._pickerFilter("method", target.dataset.value);
    else if (action === "pick") {
      const bean = this._beanOf(id);
      if (bean) this._select(bean.name);
    } else if (action === "bean-menu") this._setMenu(p.menu === id ? null : id);
    else if (action === "bean-rename") {
      const bean = this._beanOf(id);
      if (bean) this._startEdit({ kind: "rename", id }, bean.name);
    } else if (action === "bean-delete") this._startEdit({ kind: "delete", id });
    else if (action === "bean-add") {
      // After a load error: try again.
      if (!this._data && this._pickError) {
        this._pickError = false;
        this._refetch();
      }
      this._startEdit({ kind: "add" }, this._picker.edit && this._picker.edit.kind === "add" ? this._picker.draft : "");
    }
    else if (action === "bean-add-query") {
      this._form++;
      this._picker = { ...p, edit: { kind: "add" }, draft: p.query.trim(), error: null, notice: null };
      this._submit();
    } else if (action === "bean-cancel") this._endEdit();
    else if (action === "bean-ok") this._submit();
  }

  _recipeIds(bean) {
    return ((bean && bean.recipes) || []).map((r) => r.id).sort().join("\u0001");
  }

  // A fresh answer that belongs to the present options, or null.
  async _recheck() {
    for (let i = 0; i < 3; i++) {
      const key = this._optionsKey();
      let res = null;
      try {
        res = await this._fetchChoices();
      } catch (_err) {
        return null;
      }
      if (key !== this._optionsKey()) continue;
      return this._validChoices(res) ? { res, key } : null;
    }
    return null;
  }

  // Add, rename or delete. The dialog stays open; a failure shows at the
  // field and keeps the entry. Closing meanwhile leaves the call running.
  async _submit() {
    const p = this._picker;
    if (!p || !p.edit || this._busy || !this._data) return;
    const { kind, id } = p.edit;
    let bean = id ? this._beanOf(id) : null;
    const name = p.draft.trim();
    if (kind !== "delete" && (!name || this._nameErrorText(name, id || null))) return;
    if (kind !== "add" && !bean) return;
    if (!this._available() || (kind === "delete" && !this._current())) return;
    const shown = this._recipeIds(bean); // the recipes in the confirmation
    const form = this._form;
    const open = () => form === this._form && !!this._picker && !!this._picker.edit;
    this._busy = true;
    this._picker = { ...p, error: null };
    this._pickerRefresh();
    try {
      await this._flushGrind();
      if (kind === "delete") {
        // Read once more: never delete a recipe the confirmation did not show.
        const now = await this._recheck();
        // Closed or cancelled before anything was sent: nothing is deleted.
        if (!open() || !this._available()) {
          this._busy = false;
          if (this._picker) this._pickerRefresh();
          return;
        }
        if (now) {
          this._dataFor = now.key;
          this._pickArrived(now.res); // a bean that is gone closes the form
          bean = this._beanOf(id);
        }
        if (!now || !bean || this._recipeIds(bean) !== shown) {
          this._busy = false;
          if (!now) this._pickFailed();
          if (open()) {
            this._focusNext = "[data-action=bean-cancel]";
            if (now) this._picker = { ...this._picker, error: this._t("bean_delete_changed") };
          }
          this._pickerRefresh();
          return;
        }
      }
      const entry = { config_entry_id: this._data.entry_id };
      let response = null;
      this._sending = form;
      if (kind === "add") {
        await this._hass.callService(DOMAIN, "add_bean", { ...entry, name, activate: false }, undefined, false);
      } else if (kind === "rename") {
        const res = await this._hass.callService(DOMAIN, "rename_bean", { ...entry, bean: id, name }, undefined, false, true);
        response = res && res.response;
      } else {
        await this._hass.callService(DOMAIN, "delete_bean", {
          ...entry, bean_id: id, ...((bean.recipes || []).length ? { delete_recipes: true } : {}),
        }, undefined, false);
      }
      this._busy = false;
      this._sending = null;
      const skipped = (response && response.skipped_recipes) || [];
      if (skipped.length) {
        this._toast(this._t("bean_rename_skipped").replace("{names}", () => skipped.map((r) => r.name).join(", ")));
      }
      if (!open()) {
        if (this._picker) this._refetch();
        return;
      }
      // Added: it stands under "New" in the whole list.
      this._picker = { ...this._picker, edit: null, draft: "", error: null, ...(kind === "add" ? { query: "", method: PICK_ALL } : {}) };
      if (kind === "add") {
        const search = this._q(this._pick, "input[data-role=search]");
        if (search) search.value = "";
      }
      const after = this._form;
      await this._refetch();
      if (after === this._form) this._focusDone(kind, id, name);
    } catch (err) {
      this._busy = false;
      this._sending = null;
      if (!open()) {
        this._toast(this._errorText(err));
        if (this._picker) this._pickerRefresh();
        return;
      }
      this._focusNext = kind === "delete" ? "[data-action=bean-cancel]" : "input[data-role=name]";
      this._picker = { ...this._picker, error: this._errorText(err) };
      // A failed delete: list the recipes that are there now.
      if (kind === "delete") this._refetch();
      this._pickerRefresh();
    }
  }

  // The form is gone: the focus goes to the bean's row (added, renamed) or
  // to "Add" (deleted, or the row is not shown). Buttons only, so no
  // on-screen keyboard opens.
  _focusDone(kind, id, name) {
    const p = this._picker;
    if (!p || p.edit || p.menu) return;
    const active = this.shadowRoot.activeElement;
    if (active && active.dataset && active.dataset.role === "search") return;
    const beans = (this._data && this._data.beans) || [];
    const bean = kind === "add" ? beans.find((b) => String(b.name).toLowerCase() === name.toLowerCase())
      : kind === "rename" ? this._beanOf(id) : null;
    const row = bean ? this._q(this._pick, `button.prow[data-id="${bean.id}"]`) : null;
    const el = row && !row.disabled ? row : this._q(this._pick, "[data-action=bean-add]");
    if (el && typeof el.focus === "function") el.focus();
  }

  _closePicker(native = false) {
    if (this._picker) this._form++;
    this._focusNext = null;
    super._closePicker(native);
  }
}
CoffeeAssistantBeanSelect.WAIT_WARN_MS = 10000;
CoffeeAssistantBeanSelect.warned = false;
CoffeeAssistantBeanSelect.lookups = 0; // registry lookups (tests)

// Tile feature: the brew profile select of the tile itself as a button with
// the profile's graph; it opens the profile picker. For the tile's profile
// select of this integration only.
class CoffeeAssistantProfileSelect extends CoffeeAssistantChoiceElement {
  constructor() {
    super();
    this._graph = null; // a profile preview drawing only the graph
  }

  static getStubConfig() {
    return { type: "custom:coffee-assistant-profile-select" };
  }

  connectedCallback() {
    super.connectedCallback();
    this._claimGraph();
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    releaseGraph(this);
  }

  _update() {
    if (!this._config || !this._hass) return;
    const id = isProfileSelect(this._hass, this._context) ? this._context.entity_id : null;
    const inner = id ? this._build() : null;
    setFeatureHidden(this, !inner, "block");
    if (!inner) {
      this._closePicker();
      releaseGraph(this);
      return;
    }
    if (id !== this._entity) {
      this._closePicker();
      this._entity = id;
    }
    this._renderTrigger();
    this._syncPicker();
  }

  // The option as Home Assistant shows it (built-in profiles translated).
  _optionName() {
    const st = this._state();
    if (!this._available()) return "–";
    const shown = this._hass.formatEntityState ? this._hass.formatEntityState(st) : null;
    return shown || profileName(st.state, lang(this._hass));
  }

  _renderTrigger() {
    let btn = this._q(this._inner, ".rbtn");
    if (!btn) {
      this._inner.innerHTML = `<button class="rbtn profile" type="button" data-action="pick-open" aria-haspopup="dialog"><span class="rrow"></span></button>`;
      btn = this._q(this._inner, ".rbtn");
      if (!btn) return;
      this._graph = document.createElement("coffee-assistant-profile-preview");
      this._graph._graphOnly = true;
      this._graph._onGraph = () => this._claimGraph();
      this._graph.setConfig({ type: "custom:coffee-assistant-profile-preview" });
      btn.appendChild(this._graph);
      this._btnHtml = null;
    }
    this._drawButton(btn, this._q(btn, ".rrow"));
    this._graph.context = this._context;
    this._graph.hass = this._hass;
    this._claimGraph();
  }

  // The button's state and its badge, label and name (drawn into ``host``).
  _drawButton(btn, host) {
    btn.disabled = !this._available();
    btn.setAttribute("aria-expanded", String(!!this._picker));
    btn.classList.toggle("open", !!this._picker);
    // Label and name only: without this the graph's texts are read as well.
    btn.setAttribute("aria-label", `${this._t("choice_profile")}: ${this._optionName()}`);
    const html = this._buttonHtml();
    if (html !== this._btnHtml) {
      this._btnHtml = html;
      host.innerHTML = html;
    }
  }

  _buttonHtml() {
    return `<span class="rbadge" aria-hidden="true"><svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="${ICON_PROFILE_SELECT}"/></svg></span>`
      + `<span class="rmid"><span class="rtop">${escapeHtml(this._t("choice_profile"))}</span><span class="rline"><span class="rname">${escapeHtml(this._optionName())}</span></span></span>`;
  }

  // This tile's button draws the graph: the profile preview of the same
  // tile leaves its own out (never twice, never none).
  _claimGraph() {
    const owns = !!(this.isConnected && this._graph && this._graph._hasGraph);
    if (owns) claimGraph(this, this._entity);
    else releaseGraph(this);
  }

  // ---- the picker

  _pickerTitle() {
    return this._t("profile_picker_title");
  }

  _pickerSearchTexts() {
    return { label: this._t("profile_search"), placeholder: this._t("profile_search") };
  }

  _pickerState() {
    return { query: "", group: PICK_ALL, origin: null };
  }

  // Two filters: one line on a tablet with a divider, two lines on a phone.
  _pickerChipsClass() {
    return " split";
  }

  _model() {
    return profileModel(this._data && this._data.profiles, this._picker, lang(this._hass));
  }

  _pickerChipsHtml() {
    const p = this._picker;
    if (!p || !this._data) return "";
    const model = this._model();
    p.group = model.group;
    p.origin = model.origin;
    const e = escapeHtml;
    let html = "";
    if (model.present.length > 1) {
      const names = { flow: "profile_group_flow", pressure: "profile_group_pressure", power: "profile_filter_power", pourover: "picker_method_pourover" };
      html += `<div class="chip-row" role="group" aria-label="${e(this._t("profile_filter_label"))}">`
        + pickerChipHtml("pick-group", PICK_ALL, this._t("picker_method_all"), p.group === PICK_ALL)
        + model.present.map((g) => pickerChipHtml("pick-group", g, this._t(names[g]), p.group === g)).join("") + `</div>`;
    }
    if (model.hasOrigins) {
      if (html) html += `<span class="chip-sep" aria-hidden="true"></span>`;
      html += `<div class="chip-row" role="group" aria-label="${e(this._t("profile_origin_label"))}">`
        + pickerChipHtml("pick-origin", "own", this._t("profile_own"), p.origin === "own")
        + pickerChipHtml("pick-origin", "builtin", this._t("profile_builtins"), p.origin === "builtin") + `</div>`;
    }
    return html;
  }

  _isChosen(profile) {
    const st = this._state();
    return !!st && st.state === profile.label;
  }

  _pickerBodyHtml() {
    const p = this._picker;
    if (!p) return "";
    const loading = this._loadingHtml("profile_load_error", "profile_loading");
    if (loading) return loading;
    const e = escapeHtml;
    const model = this._model();
    p.group = model.group;
    p.origin = model.origin;
    const off = (x) => (x.unavailable || !this._available() ? " disabled" : "");
    const words = this._pickWords();
    let html = "";
    if (model.recent.length) {
      html += `<h3 class="plabel">${e(this._t("picker_recent"))}</h3><div class="recent">`
        + model.recent.map((x) => {
          const cur = this._isChosen(x);
          return `<button class="rcard${cur ? " current" : ""}" type="button" data-action="pick" data-id="${e(x.id)}"${cur ? ' aria-current="true"' : ""}${off(x)}>`
            + miniGraphHtml(x, this._data, "100%", 30)
            + `<span class="rc-name">${e(x.name)}</span>`
            + `<span class="rc-last">${e(formatLastUsed(x.last_used, this._now(), lang(this._hass), words))}</span></button>`;
        }).join("") + `</div>`;
    }
    const titles = { flow: "profile_group_flow", pressure: "profile_group_pressure", power: "profile_group_power", pourover: "picker_method_pourover" };
    for (const g of model.groups) {
      html += `<div class="grp"><h3 class="ghead">${e(this._t(titles[g.key]))}</h3>`
        + g.items.map((x) => {
          const cur = this._isChosen(x);
          const usage = this._usageHtml(x);
          const count = x.recipes ? this._recipeCount(x.recipes) : x.builtin ? "" : this._recipeCount(0);
          const sub = x.unavailable
            ? e(this._t("profile_needs_pressure"))
            : e([x.builtin ? this._t("profile_builtin") : "", count].filter(Boolean).join(" · ")) + usage.inline;
          return `<button class="prow${cur ? " current" : ""}" type="button" data-action="pick" data-id="${e(x.id)}"${cur ? ' aria-current="true"' : ""}${off(x)}>`
            + miniGraphHtml(x, this._data, 112, 32)
            + `<span class="pmid"><span class="pname">${e(x.name)}</span><span class="pvals">${sub}</span></span>`
            + usage.right
            + `<span class="pcheck" aria-hidden="true">${cur ? PICK_CHECK : ""}</span></button>`;
        }).join("") + `</div>`;
    }
    if (model.empty) html += `<p class="pempty">${e(this._t("profile_empty"))}</p>`;
    return html;
  }

  _onClick(ev) {
    const target = ev.target && ev.target.closest ? ev.target.closest("[data-action]") : null;
    if (!target || target.disabled) return;
    ev.stopPropagation();
    const { action, value, id } = target.dataset;
    if (action === "pick-open") this._openPicker();
    else if (action === "pick-close") this._closePicker();
    else if (action === "pick-group") this._pickerFilter("group", value);
    else if (action === "pick-origin") this._pickerFilter("origin", this._picker.origin === value ? null : value);
    else if (action === "pick") {
      const profile = ((this._data && this._data.profiles) || []).find((x) => x.id === id);
      if (profile && !profile.unavailable) this._choose(profile);
    }
  }

  // A row or recent card was chosen: the tile sets the scale's profile.
  _choose(profile) {
    this._select(profile.label);
  }
}

// The profile editor's chooser (1.7.0b8): the tile's profile button, without
// the graph, and the same dialog. The editor is the source of the open
// profile, of availability and of the data; a choice only opens the profile
// there. The element is a light DOM child of the editor, shown through a
// slot, so the editor's redraws never replace it.
class CoffeeAssistantEditorProfilePick extends CoffeeAssistantProfileSelect {
  constructor() {
    super();
    this._editor = null;
  }

  // Called with every draw of the editor (and once it has a shadow root to
  // draw into).
  sync(editor) {
    this._editor = editor;
    this._hass = editor._hass;
    if (this.shadowRoot.appendChild && typeof document.createElement === "function") {
      this._build();
      this._renderTrigger();
    }
    this._syncPicker();
  }

  get isOpen() {
    return !!this._picker;
  }

  _renderTrigger() {
    let btn = this._q(this._inner, ".rbtn");
    if (!btn) {
      this._inner.innerHTML = `<button class="rbtn" type="button" data-action="pick-open" aria-haspopup="dialog"></button>`;
      btn = this._q(this._inner, ".rbtn");
      if (!btn) return;
      this._btnHtml = null;
    }
    this._drawButton(btn, btn);
  }

  // No grind setting in the editor: nothing to send before a touch.
  _stepperCtrls() {
    return [];
  }

  _available() {
    return !!this._editor && !this._editor._busy;
  }

  _optionName() {
    return this._editor ? this._editor._pickName() : "–";
  }

  // What the answer depends on: the profile lists the editor follows.
  _optionsKey() {
    const ed = this._editor;
    const list = (ed && ed._pourList && ed._pourList.profiles) || [];
    return [ed ? ed._optionsKey : null, ...list.map((p) => `${p.id}:${p.revision}`)].join("\u0001");
  }

  _fetchChoices() {
    return this._editor._ws("choices");
  }

  // The editor names a pour-over profile "pour:<id>".
  _pickArrived(res) {
    super._pickArrived(this._validChoices(res)
      ? { ...res, profiles: res.profiles.map((p) => (p.method === "pourover" ? { ...p, id: `pour:${p.id}` } : p)) }
      : res);
  }

  _isChosen(profile) {
    return !!this._editor && profile.id === this._editor._selected;
  }

  _choose(profile) {
    if (!this._available()) return;
    this._closePicker();
    this._editor._act("choose", {}, profile.id);
  }

  _closePicker(native = false) {
    const was = this.isOpen;
    super._closePicker(native);
    // The editor held its redraws while the dialog was open.
    if (was && this._editor) this._editor._render();
  }
}

// ------------------------------------------------- grind setting feature
//
// Tile feature "custom:coffee-assistant-grind-select" (1.0.0b7, decision
// 2026-11-28): the scale's grind setting number as a row "Grind setting"
// with − / value / +, meant as the last feature of the recipe tile (under
// the profile preview). Until 1.0.0b6 it was part of the recipe feature.
//
// Coordination (1.0.0b7): the stepper's state lives in one GrindController
// per number entity in this module (grindController), not in a feature.
// The grind feature taps and renders through it; the recipe feature of the
// same scale finds the same controller (findGrindNumber) and, before any
// action (choosing a recipe, a menu entry, a dialog), sends a waiting tap
// and awaits open calls (flush), then ends the tap series (end). Two tiles
// of the same scale share it too. Without a grind number nothing is shown.

// The stepper of one grind number: a value tapped in and not sent yet
// ({value}), the values sent and not confirmed yet ([{value, sentAt,
// done}]), the values this tap series sent and not confirmed ([{value,
// at}]: their late confirmations are no outside change), the last value
// tapped and whether it was confirmed, the state object last seen.
// A number's state as a stepper value (1.0.0b8): a number, STEP_CLEAR for
// "not set" (unknown: what a clear_value call ends in), null otherwise
// (unavailable, nothing usable).
function stepperValue(st) {
  if (!st) return null;
  if (st.state === "unknown") return STEP_CLEAR;
  const v = Number(st.state);
  return st.state === "" || !Number.isFinite(v) ? null : v;
}

// Two stepper values are the same (STEP_CLEAR only equals itself).
function sameStep(a, b) {
  if (a === STEP_CLEAR || b === STEP_CLEAR) return a === b;
  return a != null && b != null && Math.abs(a - b) < 1e-9;
}

class GrindController {
  constructor(entity) {
    this.entity = entity;
    this.hass = null;
    this.pending = null;
    this.timer = null;
    this.sent = [];
    this.own = [];
    this.wanted = null;
    this.resent = false;
    this.wantedConfirmed = false;
    this.seen = null;
    this.listeners = new Set(); // (event, detail) => void
  }

  _emit(event, detail) {
    for (const fn of [...this.listeners]) {
      try {
        fn(event, detail);
      } catch (_err) {
        // a listener's error is its own
      }
    }
  }

  // A new state of the number (1.0.0b5, fix rounds 2 and 3). Its value is
  // - a value we sent and is not confirmed yet: confirmed (taken out, with
  //   the ones sent before it; from then on it is ours no more);
  // - a value this tap series sent and not confirmed (a confirmation that
  //   came late or out of order): ours too;
  // - anything else: an outside change (an automation, a recipe chosen
  //   elsewhere, "not set"): a tap not sent yet is dropped and the series
  //   ends, the row follows the new value. An attribute change alone is no
  //   change.
  // A late value of ours once nothing is pending or open: the last tapped
  // value is sent again (once) only if it was never confirmed.
  observe(st) {
    const prev = this.seen;
    this.seen = st;
    if (!prev || prev === st || prev.state === st.state) return;
    // 1.0.0b8: "not set" (unknown) is a value too: the confirmation of a
    // clear_value call.
    const v = stepperValue(st);
    const i = v != null ? this.sent.findIndex((e) => sameStep(e.value, v)) : -1;
    if (i >= 0) {
      this.sent.splice(0, i + 1);
      const j = this.own.findIndex((x) => sameStep(x.value, v));
      if (j >= 0) this.own.splice(0, j + 1);
      if (this.wanted != null && sameStep(v, this.wanted)) this.wantedConfirmed = true;
      return;
    }
    if (!(v != null && this.own.some((x) => sameStep(x.value, v)))) {
      this.reset();
      return;
    }
    if (this.pending || this.sent.length || this.wanted == null) return;
    if (sameStep(v, this.wanted) || this.resent || this.wantedConfirmed) return;
    this.resent = true;
    this.pending = { value: this.wanted };
    this.send();
  }

  // The tap series ends (open calls are still recognised when confirmed).
  end() {
    this.own = [];
    this.wanted = null;
    this.resent = false;
    this.wantedConfirmed = false;
  }

  // Everything dropped: the row shows the state.
  reset() {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    this.pending = null;
    this.sent = [];
    this.end();
  }

  // Sent values without a confirmation for GRIND_CONFIRM_MS are given up
  // (e.g. a value the number already had: no state change comes); the
  // series' own values are remembered as long, then it is forgotten.
  expire() {
    const now = Date.now();
    const max = CoffeeAssistantGrindSelect.GRIND_CONFIRM_MS;
    this.sent = this.sent.filter((e) => now - e.sentAt < max);
    this.own = this.own.filter((e) => now - e.at < max);
    if (!this.sent.length && !this.pending && !this.own.length) this.end();
  }

  // The value to show: the last tapped one while a tap waits or a sent
  // value is open, else the number's state (null: none, also "cleared").
  shown(st) {
    this.observe(st);
    this.expire();
    let v;
    if (this.pending) v = this.pending.value;
    else if (this.sent.length) v = this.wanted != null ? this.wanted : this.sent[this.sent.length - 1].value;
    else v = stepperValue(st);
    return v === STEP_CLEAR ? null : v;
  }

  // Where the number ends if nothing more is sent: the newest open value,
  // else its state (STEP_CLEAR: not set).
  reference(st) {
    if (this.sent.length) return this.sent[this.sent.length - 1].value;
    return stepperValue(st);
  }

  // − / + (dir): shown at once, sent once the taps pause
  // (GRIND_DEBOUNCE_MS); back to where the number ends anyway: nothing
  // sent.
  // Returns false if nothing was stepped. ``repeating`` (a held button):
  // never into "not set" - that takes a tap of its own.
  tap(dir, repeating = false) {
    const st = this.hass && this.hass.states[this.entity];
    if (!st || st.state === "unavailable") return false;
    const a = st.attributes || {};
    const next = grindStep(this.shown(st), dir, Number(a.min), Number(a.max), Number(a.step) || 1, a.first_step);
    if (next === null || (repeating && next === STEP_CLEAR)) return false;
    this.wanted = next;
    this.resent = false;
    this.wantedConfirmed = false;
    const ref = this.reference(st);
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    if (this.pending && ref != null && sameStep(next, ref)) {
      this.pending = null;
    } else {
      this.pending = { value: next };
      this.timer = setTimeout(() => this.send(), CoffeeAssistantGrindSelect.GRIND_DEBOUNCE_MS);
    }
    this._emit("change");
    return true;
  }

  // A waiting tap is sent now (not awaited).
  sendNow() {
    if (this.timer) this.send();
  }

  // Before another action: a waiting tap is sent and every open call is
  // awaited (at most GRIND_FLUSH_MAX_MS: a call that never answers does not
  // block it). Resolves also when a call fails (that shows a toast).
  async flush() {
    this.sendNow();
    const open = this.sent.map((e) => e.done).filter(Boolean);
    if (!open.length) return;
    let timer = null;
    await Promise.race([
      Promise.allSettled(open),
      new Promise((resolve) => {
        timer = setTimeout(resolve, CoffeeAssistantGrindSelect.GRIND_FLUSH_MAX_MS);
      }),
    ]);
    clearTimeout(timer);
  }

  send() {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    const p = this.pending;
    if (!p || !this.hass) return;
    this.pending = null;
    const entry = { value: p.value, sentAt: Date.now(), done: null };
    this.sent.push(entry);
    this.own.push({ value: p.value, at: entry.sentAt });
    // 1.0.0b8: "no value" through the integration's service (set_value
    // knows none).
    const done = p.value === STEP_CLEAR
      ? this.hass.callService(DOMAIN, "clear_value", { entity_id: this.entity })
      : this.hass.callService("number", "set_value", { entity_id: this.entity, value: p.value });
    entry.done = done && typeof done.then === "function" ? done : null;
    // Shown again once a missing confirmation is given up.
    setTimeout(() => this._emit("change"), CoffeeAssistantGrindSelect.GRIND_CONFIRM_MS + 50);
    if (done && typeof done.catch === "function") {
      done.catch((err) => {
        // Failed: given up; with nothing else open the row shows the
        // number's state again, and why.
        this.sent = this.sent.filter((e) => e !== entry);
        this.own = this.own.filter((e) => e.at !== entry.sentAt || e.value !== entry.value);
        if (!this.sent.length && !this.pending) this.end();
        this._emit("error", err);
        this._emit("change");
      });
    }
  }
}

const GRIND_CONTROLLERS = new Map();
// The controller of a grind number (one per entity in this module);
// ``hass`` (optional) becomes its current one.
function grindController(entity, hass) {
  let ctrl = GRIND_CONTROLLERS.get(entity);
  if (!ctrl) {
    ctrl = new GrindController(entity);
    GRIND_CONTROLLERS.set(entity, ctrl);
  }
  if (hass) ctrl.hass = hass;
  return ctrl;
}
// Forget all controllers (tests: a fresh module state per scenario).
grindController.clear = () => GRIND_CONTROLLERS.clear();

// Heat for steam after brew (decision 0081): one checkbox row, last in the
// tile. The attribute names and the write call are here and nowhere else.
// The recipe select carries ``steam_switch`` (entity id, null: feature off),
// ``steam_after_brew`` (what the next brew runs with, null without a chosen
// espresso recipe) and ``steam_recipe``; "modified" is in ``modified_fields``.
// Written with ``recipe/set_steam`` (answer ``value``).
const STEAM_FIELD = "steam_after_brew";
const steamAdapter = {
  field: STEAM_FIELD,
  // The value of the row, or null: no row (feature off, no espresso recipe).
  read: (st) => {
    const a = (st && st.attributes) || {};
    return a.steam_switch != null && typeof a.steam_after_brew === "boolean" ? a.steam_after_brew : null;
  },
  send: (hass, entityId, value) =>
    hass.callWS({ type: `${DOMAIN}/recipe/set_steam`, entity_id: entityId, value }),
  sent: (res, value) => (res && typeof res.value === "boolean" ? res.value : value),
};

// The rows of the grind feature: the grind setting and (1.0.0b8) the dose,
// each a number of the scale with − / value / +. ``field``: its key in the
// recipe select's ``modified_fields``; ``unit``: shown after the value
// (the number's unit, the dose's default "g").
const STEPPER_ROWS = [
  { key: "grind", find: (hass, ctx) => findGrindNumber(hass, ctx), label: "recipe_grind", dec: "grind_dec", inc: "grind_inc", clear: "grind_clear", field: "grind", unit: false },
  { key: "dose", find: (hass, ctx) => findDoseNumber(hass, ctx), label: "recipe_dose", dec: "dose_dec", inc: "dose_inc", clear: "dose_clear", field: "dose", unit: true },
];

class CoffeeAssistantGrindSelect extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = null;
    this._hass = null;
    this._context = null;
    this._grindEl = null; // the rows' host
    this._grindHtml = null;
    this._grindEntity = null;
    this._ctrl = null; // the grind setting's controller
    this._doseEntity = null;
    this._doseCtrl = null; // the dose's controller (1.0.0b8)
    // The steam row: our own tap(s) on their way; the value just stored.
    this._steamTap = null; // {value, inflight}
    this._steamHold = null; // {value, from: the state's value before}
    // 1.1.0b2: the pour-over profile's definition (the hint line below the dose).
    this._rl = new RecipeListLoader(() => {
      this._grindHtml = null;
      this._render();
    });
    this._shared = () => {
      this._grindHtml = null;
      this._render();
    };
    this._listener = (event, detail) => {
      if (event === "error") this._toast(this._errorText(detail));
      else {
        this._grindHtml = null;
        this._render();
      }
    };
    // 1.1.3b5: a tap is one step, holding repeats (StepHold); the value is
    // sent by the controller once the steps pause.
    this._press = new StepHold();
    this._press.bind(this.shadowRoot, {
      match: (ev) => {
        const b = ev.target && ev.target.closest ? ev.target.closest("[data-action]") : null;
        return b && /^(grind|dose)-(dec|inc)$/.test(b.dataset.action || "") ? b : null;
      },
      begin: (btn) => this._pressAct(btn),
    });
    // The steam checkbox: its own change, or a tap on its label.
    this.shadowRoot.addEventListener("change", (ev) => this._onSteamChange(ev));
    this.shadowRoot.addEventListener("click", (ev) => this._onSteamLabel(ev));
  }

  static getStubConfig() {
    return { type: "custom:coffee-assistant-grind-select" };
  }

  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    this._config = config;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (!hassMoved(this, hass)) return;
    this._render();
  }

  get hass() {
    return this._hass;
  }

  set context(context) {
    this._context = context;
    this._render();
  }

  // Before the context API (older Home Assistant): the entity's state.
  set stateObj(stateObj) {
    if (!this._context && stateObj) this._context = { entity_id: stateObj.entity_id };
    this._render();
  }

  _ctrls() {
    return [this._ctrl, this._doseCtrl].filter(Boolean);
  }

  connectedCallback() {
    for (const ctrl of this._ctrls()) ctrl.listeners.add(this._listener);
    RECIPE_SHARED.listeners.add(this._shared);
    if (this._featureHidden != null) setFeatureHidden(this, this._featureHidden, this._featureShown);
  }

  disconnectedCallback() {
    if (this._press) this._press.stop();
    RECIPE_SHARED.listeners.delete(this._shared);
    restoreFeatureWrapper(this);
    // A tap waiting for the pause is sent now, not lost.
    for (const ctrl of this._ctrls()) {
      ctrl.sendNow();
      ctrl.listeners.delete(this._listener);
    }
  }

  _t(key) {
    return STRINGS[lang(this._hass)][key] || STRINGS.en[key] || key;
  }

  _toast(message) {
    if (typeof this.dispatchEvent !== "function" || typeof CustomEvent === "undefined") return;
    this.dispatchEvent(new CustomEvent("hass-notification", {
      detail: { message }, bubbles: true, composed: true,
    }));
  }

  _errorText(err) {
    return (err && (err.message || (err.error && err.error.message))) || this._t("recipe_error");
  }

  _host() {
    if (this._grindEl) return this._grindEl;
    const host = document.createElement("div");
    host.className = "grind";
    this.shadowRoot.appendChild(host);
    this._grindEl = host;
    return host;
  }

  // Follow the number of a row (another entity: another controller).
  _follow(entityProp, ctrlProp, id) {
    if (id === this[entityProp]) return;
    if (this[ctrlProp]) this[ctrlProp].listeners.delete(this._listener);
    this[entityProp] = id;
    this[ctrlProp] = id ? grindController(id, this._hass) : null;
    if (this[ctrlProp]) this[ctrlProp].listeners.add(this._listener);
    this._grindHtml = null;
  }

  // One row: label, − / value / +, "modified" against the chosen recipe,
  // values outside the range in the warning colour.
  _rowHtml(spec, st, ctrl, modifiedFields) {
    ctrl.hass = this._hass;
    const a = st.attributes || {};
    const lang_ = lang(this._hass);
    const off = st.state === "unavailable";
    const value = off ? null : ctrl.shown(st);
    const min = Number(a.min);
    const max = Number(a.max);
    const step = Number(a.step) || 1;
    const unit = spec.unit ? ` ${a.unit_of_measurement || "g"}` : "";
    const fmt = (v) => `${formatGrind(v, step, lang_)}${unit}`;
    const out = value != null && (value < min || value > max);
    const modified = modifiedFields.has(spec.field);
    const text = value == null ? "—" : fmt(value);
    const dis = (dir) => (off || grindStep(value, dir, min, max, step, a.first_step) === null ? ' disabled aria-disabled="true"' : "");
    // 1.0.0b8: − on the minimum clears the value: its own label.
    const clears = !off && grindStep(value, -1, min, max, step) === STEP_CLEAR;
    const icon = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"></path></svg>`;
    const outTitle = out
      ? this._t("grind_out_of_range").replace("{min}", fmt(min)).replace("{max}", fmt(max))
      : value == null ? this._t("grind_unset") : "";
    const mark = modified ? ` data-modified="true" title="${escapeHtml(this._t("recipe_modified_hint"))}"` : "";
    const k = spec.key;
    return `<div class="row${modified ? " modified" : ""}" data-role="${k}-row"${mark}>`
      + `<span class="row-label">${escapeHtml(this._t(spec.label))}</span>`
      + `<div class="number compact${off ? " unavailable" : ""}" data-role="${k}">`
      + `<button class="button minus" data-action="${k}-dec" aria-label="${escapeHtml(this._t(clears ? spec.clear : spec.dec))}"${dis(-1)}>${icon(ICON_MINUS)}</button>`
      + `<span class="value${out ? " out" : ""}" data-role="${k}-value"${outTitle ? ` title="${escapeHtml(outTitle)}"` : ""}>${escapeHtml(text)}</span>`
      + `<button class="button plus" data-action="${k}-inc" aria-label="${escapeHtml(this._t(spec.inc))}"${dis(1)}>${icon(ICON_PLUS)}</button>`
      + `</div></div>`;
  }

  _render() {
    if (!this._config || !this._hass) return;
    const [grindSpec, doseSpec] = STEPPER_ROWS;
    const grindId = grindSpec.find(this._hass, this._context);
    const doseId = doseSpec.find(this._hass, this._context);
    this._follow("_grindEntity", "_ctrl", grindId);
    this._follow("_doseEntity", "_doseCtrl", doseId);
    const grindSt = grindId ? this._hass.states[grindId] : null;
    const doseSt = doseId ? this._hass.states[doseId] : null;
    // Without either number (an older integration): nothing, no height.
    setFeatureHidden(this, !grindSt && !doseSt, "block");
    if (!grindSt && !doseSt) {
      if (this._grindEl) this._grindEl.innerHTML = "";
      this._grindHtml = "";
      return;
    }
    const host = this._host();
    const modifiedFields = recipeModified(this._hass, this._context);
    let rows = "";
    if (grindSt) rows += this._rowHtml(grindSpec, grindSt, this._ctrl, modifiedFields);
    if (doseSt) rows += this._rowHtml(doseSpec, doseSt, this._doseCtrl, modifiedFields);
    rows += this._steamRowHtml(modifiedFields);
    rows += this._recipeHintHtml(doseSt);
    const html = `<style>${CoffeeAssistantGrindSelect.styles}</style>${rows}`;
    if (html === this._grindHtml) return;
    this._grindHtml = html;
    host.innerHTML = html;
  }

  // The recipe select's state when it carries a steam value, else null.
  _steamState() {
    const h = this._hass;
    const rid = findRecipeSelect(h, this._context);
    const rst = rid ? h.states[rid] : null;
    return rst && isKnownState(rst) && steamAdapter.read(rst) !== null ? rst : null;
  }

  // The steam row: a checkbox "Heat for steam after brew", directly below
  // the dose row (the yield hint line stays the last element), marked like
  // a recipe row when it differs from the chosen recipe. No row without a
  // configured steam switch or an espresso recipe.
  // The value is an attribute of the recipe select, so it always belongs to
  // the chosen recipe (no value of another one while anything loads).
  _steamRowHtml(modifiedFields) {
    if (!this._steamState()) return "";
    const value = this._steamShown();
    const modified = modifiedFields.has(steamAdapter.field);
    const mark = modified ? ` data-modified="true" title="${escapeHtml(this._t("recipe_modified_hint"))}"` : "";
    return `<div class="row steam${modified ? " modified" : ""}" data-role="steam-row"${mark}>`
      + `<span class="row-label" data-role="steam-label">${escapeHtml(this._t("recipe_steam"))}</span>`
      + `<div class="check"><ha-checkbox data-role="steam-check" aria-label="${escapeHtml(this._t("recipe_steam"))}"${value ? " checked" : ""}></ha-checkbox></div>`
      + `</div>`;
  }

  // Our own tap on its way, else the value just stored until the state
  // moves on (anything the state says then wins), else the state's value.
  _steamShown() {
    const st = this._steamState();
    const attr = st ? steamAdapter.read(st) : null;
    if (this._steamTap) return this._steamTap.value;
    const hold = this._steamHold;
    if (hold) {
      if (attr === hold.value || attr !== hold.from) this._steamHold = null;
      else return hold.value;
    }
    return attr;
  }

  _onSteamChange(ev) {
    const t = ev && ev.target;
    if (!t || !t.dataset || t.dataset.role !== "steam-check") return;
    this._setSteam(!!t.checked);
  }

  _onSteamLabel(ev) {
    const t = ev && ev.target && ev.target.closest ? ev.target.closest('[data-role="steam-label"]') : null;
    if (!t) return;
    this._setSteam(!this._steamShown());
  }

  // Acts at once, like a recipe row: shown now, sent now; a refused value
  // goes back to what the state says, with a message.
  _setSteam(value) {
    const st = this._hass && this._steamState();
    if (!st || value === this._steamShown()) return;
    const from = steamAdapter.read(st);
    const tap = this._steamTap || (this._steamTap = { value, inflight: 0 });
    tap.value = value;
    tap.inflight++;
    this._grindHtml = null;
    this._render();
    const finish = (stored, error) => {
      tap.inflight--;
      if (tap.inflight > 0) return;
      this._steamTap = null;
      if (error) this._toast(this._errorText(error));
      else this._steamHold = { value: stored, from };
      this._grindHtml = null;
      this._render();
    };
    let call;
    try {
      call = Promise.resolve(steamAdapter.send(this._hass, st.entity_id, value));
    } catch (err) {
      call = Promise.reject(err);
    }
    call.then((res) => finish(steamAdapter.sent(res, value), null), (err) => finish(null, err || {}));
  }

  // One small line as the last element of the tile, the same for both methods
  // (D98, D100; 1.1.1b1): only its text parts depend on the method. Pour-over:
  // the final water (dose x ratio, when a dose is set) and the target time.
  // While another profile loads: an empty placeholder of the same height.
  // Espresso: the yield, from what the preview of the same tile publishes
  // (``RECIPE_SHARED.espresso``): dose x Brew Ratio or dose x a ratio stop
  // target (the dose must be known), or a weight stop target itself.
  // Ratio and temperature are input rows above, so they are not repeated.
  _recipeHintHtml(doseSt) {
    const h = this._hass;
    const id = this._context && this._context.entity_id;
    const st = id ? h.states[id] : null;
    if (!st) return "";
    const language = (h.locale && h.locale.language) || h.language;
    this._rl.sync(h, id, language, (s) => (s.attributes || {}).method === "pourover", pourListKey(h, this._context));
    const dose = doseSt && isKnownState(doseSt) && this._doseCtrl ? this._doseCtrl.shown(doseSt) : NaN;
    const num = (v) => Number(Math.round(v * 100) / 100).toLocaleString(lang(h), { maximumFractionDigits: 2 });
    let key;
    const vars = {};
    if ((st.attributes || {}).method === "pourover") {
      const sel = pourSelection(h, this._context, this._rl.data);
      if (!sel || sel.stale) return "";
      const shared = RECIPE_SHARED.pour.get(id);
      const own = shared && shared.profile === sel.profile.id ? shared : null;
      const ratio = own && Number.isFinite(own.ratio) ? own.ratio : pourRunning(sel, "ratio");
      const clock = (sec) => `${Math.floor(Math.round(sec) / 60)}:${String(Math.round(sec) % 60).padStart(2, "0")}`;
      vars.water = Number.isFinite(dose) && Number.isFinite(ratio) ? num(dose * ratio) : "";
      vars.window = `${clock(sel.profile.time_min)}–${clock(sel.profile.time_max)}`;
      key = vars.water ? "recipe_hint_pour" : "recipe_hint_pour_nodose";
    } else {
      const shared = espressoShared(id);
      const own = shared && shared.label === st.state ? shared : null;
      if (own && own.kind === "reserve") {
        // Reserve only what was shown before: a ratio line needs the dose (as a real line does).
        if (own.was === "ratio" && !(Number.isFinite(dose) && dose > 0)) return "";
        if (own.was !== "ratio" && own.was !== "weight") return "";
        return '<p class="recipe-hint reserve" data-role="recipe-hint" data-reserve="" aria-hidden="true">&nbsp;</p>';
      }
      const value = own ? own.value : NaN;
      if (!own || !Number.isFinite(value) || value <= 0) return "";
      if (own.kind === "ratio") {
        if (!Number.isFinite(dose) || dose <= 0) return "";
        vars.yield = num(dose * value);
      } else if (own.kind === "weight") vars.yield = num(value);
      else return "";
      key = "recipe_hint_espresso";
    }
    let text = this._t(key);
    for (const [k, v] of Object.entries(vars)) text = text.split(`{${k}}`).join(v);
    return `<p class="recipe-hint" data-role="recipe-hint">${escapeHtml(text)}</p>`;
  }

  // What a press of one − / + of the grind or dose row does (the
  // controller sends once the steps pause, so a press has no end work).
  _pressAct(target) {
    const m = /^(grind|dose)-(dec|inc)$/.exec((target.dataset && target.dataset.action) || "");
    if (!m) return null;
    const ctrl = m[1] === "grind" ? this._ctrl : this._doseCtrl;
    if (!ctrl) return null;
    return {
      step: (repeating) => {
        ctrl.hass = this._hass;
        return ctrl.tap(m[2] === "inc" ? 1 : -1, !!repeating);
      },
      end: () => {},
    };
  }

  // One tap (the click path).
  _onClick(ev) {
    const target = ev.target && ev.target.closest ? ev.target.closest("[data-action]") : null;
    if (!target || target.disabled) return;
    ev.stopPropagation();
    const act = this._pressAct(target);
    if (act) act.step(false);
  }
}

// Theme tokens only (HA's number button tokens, the warning colour for
// "modified" and values outside the range).
CoffeeAssistantGrindSelect.styles = `
  :host { display: block; width: 100%; }
  .grind { width: 100%; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
  .grind .row { display: flex; align-items: center; justify-content: flex-end; gap: 10px; height: ${PREVIEW_ROW_H}px; min-width: 0; }
  .grind .row-label { flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; font-family: var(--ha-font-family-body, inherit); font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; }
  .grind .number { position: relative; display: flex; align-items: center; justify-content: space-between; width: ${PREVIEW_RATIO_W}px; height: ${PREVIEW_ROW_H}px; flex: none; border-radius: var(--feature-border-radius, 12px); overflow: hidden; color: var(--primary-text-color); font-family: var(--ha-font-family-body, inherit); font-size: 14px; font-weight: var(--ha-font-weight-medium, 500); }
  .grind .number::before { content: ""; position: absolute; inset: 0; background-color: var(--control-number-buttons-background-color, var(--disabled-color)); opacity: var(--control-number-buttons-background-opacity, 0.2); pointer-events: none; }
  .grind .number.unavailable { color: var(--disabled-text-color, var(--disabled-color)); }
  .grind .value { position: relative; flex: 1; text-align: center; font-variant-numeric: tabular-nums; }
  .grind .value.out { color: ${WARN_COLOR}; }
  .grind .button { -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; touch-action: manipulation; position: relative; width: 35px; height: 100%; padding: 0; border: none; background: none; color: inherit; cursor: pointer; display: flex; align-items: center; justify-content: center; }
  .grind .button svg { width: 16px; height: 16px; fill: currentColor; }
  .grind .button[disabled] { opacity: 0.4; cursor: not-allowed; }
  .grind .button:focus-visible { outline: 2px solid var(--control-number-buttons-focus-color, var(--secondary-text-color)); outline-offset: -2px; border-radius: var(--feature-border-radius, 12px); }
  .grind .recipe-hint.reserve { visibility: hidden; }
  .grind .recipe-hint { margin: 0; font-family: var(--ha-font-family-body, inherit); font-size: 12px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .grind .check { flex: none; display: flex; align-items: center; justify-content: center; width: ${PREVIEW_ROW_H}px; height: ${PREVIEW_ROW_H}px; border-radius: var(--feature-border-radius, 12px); }
  .grind .row.steam .row-label { cursor: pointer; }
  /* The real ha-checkbox is the box plus an empty label slot that still takes the flex gap (20px + 8px wide): pinned to the box size, the box sits in the middle of .check, so the outline is centred around it. */
  .grind .check ha-checkbox { flex: none; width: var(--ha-checkbox-size, 20px); height: var(--ha-checkbox-size, 20px); }
  .grind .row.modified .check { outline: 1px solid ${WARN_COLOR}; outline-offset: -1px; }
  .grind .row.modified .row-label { color: ${WARN_COLOR}; }
  .grind .row.modified .row-label::after { content: " ●"; }
  .grind .row.modified .number { outline: 1px solid ${WARN_COLOR}; outline-offset: -1px; }
`;
CoffeeAssistantGrindSelect.GRIND_DEBOUNCE_MS = 400;
// A sent value without a confirmation (state change) is given up after this.
CoffeeAssistantGrindSelect.GRIND_CONFIRM_MS = 5000;
// Longest wait for open grind calls before another action goes ahead.
CoffeeAssistantGrindSelect.GRIND_FLUSH_MAX_MS = 3000;

// --------------------------------------------------- profile editor card
//
// Card "custom:coffee-assistant-profile-editor" (1.0.0): pick a pump profile, see its
// curve, edit an own profile's phases (variant A "phase list": the preview
// on top, below it sortable phase cards, one expanded with the full form).
// Built-in profiles are read-only (duplicate to change one). The definition
// is the GaggiMate-subset JSON the integration validates; the card keeps
// fields it does not know (round trip). Websocket: coffee_assistant/profile/
// list, get, validate, preview, save, duplicate, delete.

const EDITOR_DEBOUNCE_MS = 300; // draft change -> validate + preview
// 1.0.0b4: the chooser's value of a new, not yet saved profile ("New").
const EDITOR_NEW = "__new__";
const EDITOR_GRAPH_H = 96; // px, the preview's plot
const EDITOR_AXIS_W = 34; // px, the 100 % / 0 % labels left of the plot
const EDITOR_HIT_MIN = 44; // px, the narrowest tap area of a phase in the preview
const EDITOR_NARROW = 600; // px: below, the phone layout
const EDITOR_TRANSITIONS = ["instant", "linear", "ease-in", "ease-out", "ease-in-out"];

// The curve of a transition kind as a small inline SVG (the stroke is the
// button's text colour). The points come from previewEase, the same curve the
// preview draws; a step (instant) starts with a vertical segment.
const TRANSITION_GRAPH = { w: 28, h: 16, pad: 2.5, steps: 14 };
function transitionGraph(kind) {
  const { w, h, pad, steps } = TRANSITION_GRAPH;
  const pts = [];
  for (let i = 0; i <= steps; i++) {
    const x = i / steps;
    pts.push([x, previewEase(kind, x)]);
  }
  if (pts[0][1] > 0) pts.unshift([0, 0]);
  const at = ([x, y]) => `${(pad + x * (w - 2 * pad)).toFixed(2)},${(h - pad - y * (h - 2 * pad)).toFixed(2)}`;
  return `<svg class="tg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true" focusable="false"><polyline points="${pts.map(at).join(" ")}" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}
const EDITOR_TARGETS = ["volumetric", "flow", "ratio"];
const EDITOR_DEFAULT_VALUE = { volumetric: 36, flow: 1, ratio: 2 };
const EDITOR_LIMITS = {
  label_max: 60, phases_max: 20, targets_max: 8, duration_max: 600,
  power_max: 100, flow_max: 10, weight_min: 1, weight_max: 500, ratio_max: 20,
};
const ICON_DRAG = "M9,3A2,2 0 0,1 11,5A2,2 0 0,1 9,7A2,2 0 0,1 7,5A2,2 0 0,1 9,3M15,3A2,2 0 0,1 17,5A2,2 0 0,1 15,7A2,2 0 0,1 13,5A2,2 0 0,1 15,3M9,10A2,2 0 0,1 11,12A2,2 0 0,1 9,14A2,2 0 0,1 7,12A2,2 0 0,1 9,10M15,10A2,2 0 0,1 17,12A2,2 0 0,1 15,14A2,2 0 0,1 13,12A2,2 0 0,1 15,10M9,17A2,2 0 0,1 11,19A2,2 0 0,1 9,21A2,2 0 0,1 7,19A2,2 0 0,1 9,17M15,17A2,2 0 0,1 17,19A2,2 0 0,1 15,21A2,2 0 0,1 13,19A2,2 0 0,1 15,17Z";
const ICON_UP = "M7.41,15.41L12,10.83L16.59,15.41L18,14L12,8L6,14L7.41,15.41Z";
const ICON_DOWN = "M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z";
const ICON_COLLAPSE = "M16.59,5.41L15.17,4L12,7.17L8.83,4L7.41,5.41L12,10M7.41,18.59L8.83,20L12,16.83L15.17,20L16.59,18.59L12,14L7.41,18.59Z"; // mdi:unfold-less-horizontal
const ICON_COPY = "M19,21H8V7H19M19,5H8A2,2 0 0,0 6,7V21A2,2 0 0,0 8,23H19A2,2 0 0,0 21,21V7A2,2 0 0,0 19,5M16,1H4A2,2 0 0,0 2,3V17H4V3H16V1Z";
const ICON_CLOSE = "M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z";
const ICON_ALERT = "M13,13H11V7H13M13,17H11V15H13M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2Z";

const EDITOR_STRINGS = {
  en: {
    picker_name: "Coffee Assistant profile editor",
    picker_desc: "Edit pump profiles (phases, pump, transitions, exits) and pour-over profiles (pours, ratio, temperature, target time), with a live preview.",
    profile: "Profile",
    builtin: "built-in",
    own: "own",
    modified: "modified",
    save: "Save",
    saving: "Saving…",
    saved: "Saved",
    duplicate: "Duplicate",
    new: "New",
    new_label: "New profile",
    new_unsaved: "not saved yet",
    delete: "Delete profile",
    delete_title: "Delete profile",
    delete_text: "Delete the profile “{name}”? This cannot be undone.",
    cancel: "Cancel",
    delete_ok: "Delete",
    name: "Name",
    builtin_hint: "Built-in profiles are read-only. Duplicate it to change it.",
    in_recipes: "Used by the recipes {names}: it cannot be deleted.",
    errors_one: "1 error – not saved",
    errors_many: "{n} errors – not saved",
    conflict: "This profile was changed elsewhere since it was loaded. Your changes were not saved.",
    reload: "Reload",
    failed: "Could not save the profile",
    load_failed: "Could not load the profiles",
    profile_gone: "This profile no longer exists.",
    no_scale: "No coffee station found",
    loading: "Loading…",
    phases: "Phases",
    of: "{n} of {max}",
    add_phase: "Add phase",
    phase_default: "Phase {n}",
    phase_name: "Phase name",
    move: "Move phase (arrow keys)",
    move_up: "Move phase up",
    move_down: "Move phase down",
    remove_phase: "Remove phase",
    expand: "Show phase",
    collapse: "Hide phase",
    pump: "Pump",
    power: "Power",
    flow: "Flow",
    pause: "Pause",
    pressure: "Pressure",
    max_pressure: "Max. pressure",
    max_flow: "Max. flow",
    limit: "limit",
    flow_limit_hint: "via scale flow, from the first drop",
    pressure_hint: "Closed loop on the pressure sensor; the pump power follows. A pressure exit counts when the pressure holds for 0.3 s.",
    needs_pressure_sensor: "needs pressure sensor",
    target_weight: "Target weight",
    stop_target: "Target",
    or: "or",
    ends_shot: "Ends the shot. Without a target in the last phase the shot is stopped by hand.",
    manual_note: "Stopped by hand: the last phase has no target (Weight ≥ or Ratio ≥).",
    pump_min_hint: "0 % = pump minimum ({min} %)",
    pump_min_unmeasured: "Pump minimum not measured: 0 % = pump at 0 %; use Pause for a bloom",
    transition: "Transition",
    instant: "instant",
    linear: "linear",
    "ease-in": "ease-in",
    "ease-out": "ease-out",
    "ease-in-out": "ease-in-out",
    time: "Time",
    last_exit: "A phase needs at least one exit",
    exits: "Exit conditions – the first one met ends the phase",
    exits_short: "Exit conditions",
    no_exits: "no exits",
    add_exit: "Exit",
    add_exit_label: "Add exit condition",
    remove_exit: "Remove exit condition",
    weight: "Weight",
    ratio: "Ratio",
    gte: "at least",
    lte: "at most",
    recipe_switch: "adjustable in recipe",
    recipe_short: "Recipe",
    less: "less",
    more: "more",
    preview_label: "Preview: pump power over time",
    err_required: "Required",
    err_number: "Enter a number",
    err_range: "Must be {min}–{max}{unit}",
    err_range_open: "Must be > {min} and ≤ {max}{unit}",
    err_too_long: "At most {max} characters",
    err_too_many: "At most {max}",
    err_too_few: "At least one phase",
    err_reserved: "A built-in profile has this name",
    err_taken: "Another profile has this name",
    err_stage2: "Needs a pressure sensor (not supported)",
    err_param: "Not an adjustable value",
    err_no_exit: "A phase needs at least one exit",
    err_pause_no_time: "A pause needs a time",
    err_pause_time_only: "A pause allows only a time exit",
    pause_time_only: "A pause ends only by time",
    err_duplicate: "This exit is a duplicate: weight, ratio and time once, flow once as ≥ and once as ≤",
    err_invalid: "Invalid value",
    err_in_recipe: "Used by the recipes {names}: not deleted.",
    err_in_recipe_one: "Used by the recipe {names}: not deleted.",
    in_recipes_one: "Used by the recipe {names}: it cannot be deleted.",
    switch_title: "Unsaved changes",
    switch_text: "“{name}” has unsaved changes. Discard them and open the other profile?",
    switch_text_new: "“{name}” has unsaved changes. Discard them and start a new profile?",
    keep: "Keep editing",
    discard: "Discard",
    override_hint: "Recipe {recipe}: {value}",
    no_copy: "Target time cannot be duplicated: its adaptive throttle is not a phase course.",
    recipe_values: "Recipe values",
    valve: "Valve",
    moved: "{name} moved to position {n}",
    changed_elsewhere: "This profile was changed elsewhere. Reload to see it (unsaved changes are lost).",
    type_pump: "Pump profile",
    type_pour: "Pour-over profile",
    new_badge: "new",
    new_label_pour: "New pour-over profile",
    newkind_title: "New profile",
    newkind_text: "Which kind of profile should it be? The kind cannot be changed after it is created.",
    newkind_pump: "Pump profile",
    newkind_pump_d: "Espresso: phases with pump, transitions and exits",
    newkind_pour: "Pour-over profile",
    newkind_pour_d: "Filter coffee: pours with a start, a share of the final water and a pace",
    delete_text_pour: "Delete the pour-over profile “{name}”? This cannot be undone.",
    confirm_cancel: "Cancel",
    p_ratio: "Default ratio (1 : x)",
    p_temperature: "Default temperature",
    p_time_min: "Target time from",
    p_time_max: "Target time to",
    p_time_hint: "m:ss or seconds",
    p_preview: "Preview",
    p_preview_label: "Preview: water over time",
    p_dose: "Dose for the preview",
    p_dose_err: "Enter a number above 0.",
    p_total: "Final water = dose × ratio = ",
    p_total_open: "Final water: check dose and ratio",
    p_preview_hint: "View only: the profile has no dose; the grams follow the dose of the recipe.",
    p_pours: "Pours",
    p_pour_n: "Pour {n}",
    p_pour_end: "Pour {n} · end",
    p_start: "Start",
    p_share: "Share of the final water",
    p_locked: "fixed, locked",
    p_water: "Water at {dose} g",
    p_end_note: "End = dose × ratio",
    p_pour_more: "+{g} g to pour",
    p_slow: "Slowest pace",
    p_fast: "Fastest pace",
    p_optional: "optional",
    p_add: "Add pour",
    p_remove: "Remove pour",
    p_fix: "Fix the marked fields first.",
    p_deleted: "Profile deleted",
    pf_name: "Name",
    pf_ratio: "Ratio",
    pf_temperature: "Temperature",
    pf_time_min: "Target time from",
    pf_time_max: "Target time to",
    pf_start: "Pour {n} · start",
    pf_share: "Pour {n} · share",
    pf_flow_min: "Pour {n} · slowest pace",
    pf_flow_max: "Pour {n} · fastest pace",
    pour_profile_number: "“{field}” must be a number.",
    pour_profile_range: "“{field}” must be between {min} and {max}.",
    pour_profile_step: "“{field}” must be in steps of {step} from its lower limit.",
    pour_profile_count: "A pour-over profile has {min} to {max} pours.",
    pour_profile_first_start: "The first pour starts at 0:00.",
    pour_profile_start_order: "Pour {n} must start later than the pour before it.",
    pour_profile_share_range: "The share of pour {n} must be above 0 % and at most 100 %.",
    pour_profile_share_order: "The share of pour {n} must be above that of the pour before it and below 100 % (the last pour is always 100 %).",
    pour_profile_share_last: "The last pour must reach 100 % of the final water.",
    pour_profile_flow: "The pace of pour {n} is invalid: the slowest must be above 0, below the fastest and at most 50 g/s.",
    pour_profile_window: "The target time must start before it ends.",
    pour_profile_unknown_field: "“{field}” is not a field of a pour.",
    pour_profile_name_empty: "Enter a name for the profile.",
    pour_profile_name_too_long: "The profile name is longer than {max} characters.",
    pour_profile_name_reserved: "“{name}” is not allowed as a profile name.",
    pour_profile_name_taken: "A profile “{name}” exists already.",
    pour_profile_unknown: "This pour-over profile no longer exists.",
    pour_profile_builtin: "A built-in profile cannot be changed. Duplicate it to start from it.",
  },
  de: {
    picker_name: "Coffee Assistant Profil-Editor",
    picker_desc: "Pumpenprofile (Phasen, Pumpe, Übergänge, Ausstiege) und Pourover-Profile (Aufgüsse, Ratio, Temperatur, Zielzeit) bearbeiten, mit Live-Vorschau.",
    profile: "Profil",
    builtin: "eingebaut",
    own: "eigenes",
    modified: "geändert",
    save: "Speichern",
    saving: "Speichert…",
    saved: "Gespeichert",
    duplicate: "Duplizieren",
    new: "Neu",
    new_label: "Neues Profil",
    new_unsaved: "noch nicht gespeichert",
    delete: "Profil löschen",
    delete_title: "Profil löschen",
    delete_text: "Das Profil „{name}“ löschen? Das lässt sich nicht rückgängig machen.",
    cancel: "Abbrechen",
    delete_ok: "Löschen",
    name: "Name",
    builtin_hint: "Eingebaute Profile sind schreibgeschützt. Zum Ändern duplizieren.",
    in_recipes: "Verwendet von den Rezepten {names}: kann nicht gelöscht werden.",
    errors_one: "1 Fehler – nicht gespeichert",
    errors_many: "{n} Fehler – nicht gespeichert",
    conflict: "Das Profil wurde inzwischen anderswo geändert. Deine Änderungen wurden nicht gespeichert.",
    reload: "Neu laden",
    failed: "Profil konnte nicht gespeichert werden",
    load_failed: "Profile konnten nicht geladen werden",
    profile_gone: "Dieses Profil gibt es nicht mehr.",
    no_scale: "Keine Kaffeestation gefunden",
    loading: "Lädt…",
    phases: "Phasen",
    of: "{n} von {max}",
    add_phase: "Phase hinzufügen",
    phase_default: "Phase {n}",
    phase_name: "Phasenname",
    move: "Phase verschieben (Pfeiltasten)",
    move_up: "Phase nach oben",
    move_down: "Phase nach unten",
    remove_phase: "Phase entfernen",
    expand: "Phase zeigen",
    collapse: "Phase einklappen",
    pump: "Pumpe",
    power: "Leistung",
    flow: "Fluss",
    pause: "Pause",
    pressure: "Druck",
    max_pressure: "Max. Druck",
    max_flow: "Max. Fluss",
    limit: "Grenze",
    flow_limit_hint: "über den Waagenfluss, ab dem ersten Tropfen",
    pressure_hint: "Regelkreis auf den Drucksensor; die Pumpenleistung folgt. Ein Druck-Ausstieg gilt, wenn der Druck 0,3 s hält.",
    needs_pressure_sensor: "braucht Drucksensor",
    target_weight: "Zielgewicht",
    stop_target: "Ziel",
    or: "oder",
    ends_shot: "Beendet den Bezug. Ohne Ziel in der letzten Phase stoppt der Bezug von Hand.",
    manual_note: "Stopp von Hand: Die letzte Phase hat kein Ziel (Gewicht ≥ oder Ratio ≥).",
    pump_min_hint: "0 % = Fördergrenze ({min} %)",
    pump_min_unmeasured: "Fördergrenze nicht gemessen: 0 % = Pumpe auf 0 %; für ein Blooming Pause wählen",
    transition: "Übergang",
    instant: "sofort",
    linear: "linear",
    "ease-in": "ease-in",
    "ease-out": "ease-out",
    "ease-in-out": "ease-in-out",
    time: "Zeit",
    last_exit: "Eine Phase braucht mindestens einen Ausstieg",
    exits: "Ausstiegsbedingungen – die erste erfüllte beendet die Phase",
    exits_short: "Ausstiegsbedingungen",
    no_exits: "keine Ausstiege",
    add_exit: "Ausstieg",
    add_exit_label: "Ausstiegsbedingung hinzufügen",
    remove_exit: "Ausstiegsbedingung entfernen",
    weight: "Gewicht",
    ratio: "Ratio",
    gte: "mindestens",
    lte: "höchstens",
    recipe_switch: "im Rezept einstellbar",
    recipe_short: "Rezept",
    less: "weniger",
    more: "mehr",
    preview_label: "Vorschau: Pumpenleistung über die Zeit",
    err_required: "Pflichtfeld",
    err_number: "Zahl eingeben",
    err_range: "Muss {min}–{max}{unit} sein",
    err_range_open: "Muss > {min} und ≤ {max}{unit} sein",
    err_too_long: "Höchstens {max} Zeichen",
    err_too_many: "Höchstens {max}",
    err_too_few: "Mindestens eine Phase",
    err_reserved: "So heißt ein eingebautes Profil",
    err_taken: "So heißt schon ein anderes Profil",
    err_stage2: "Braucht einen Drucksensor (nicht unterstützt)",
    err_param: "Kein einstellbarer Wert",
    err_no_exit: "Eine Phase braucht mindestens einen Ausstieg",
    err_pause_no_time: "Eine Pause braucht eine Zeit",
    err_pause_time_only: "Eine Pause erlaubt nur einen Zeit-Ausstieg",
    pause_time_only: "Eine Pause endet nur nach Zeit",
    err_duplicate: "Dieser Ausstieg ist doppelt: Gewicht, Ratio und Zeit je einmal, Fluss einmal als ≥ und einmal als ≤",
    err_invalid: "Ungültiger Wert",
    err_in_recipe: "Verwendet von den Rezepten {names}: nicht gelöscht.",
    err_in_recipe_one: "Verwendet vom Rezept {names}: nicht gelöscht.",
    in_recipes_one: "Verwendet vom Rezept {names}: kann nicht gelöscht werden.",
    switch_title: "Ungespeicherte Änderungen",
    switch_text: "„{name}“ hat ungespeicherte Änderungen. Verwerfen und das andere Profil öffnen?",
    switch_text_new: "„{name}“ hat ungespeicherte Änderungen. Verwerfen und ein neues Profil beginnen?",
    keep: "Weiter bearbeiten",
    discard: "Verwerfen",
    override_hint: "Rezept {recipe}: {value}",
    no_copy: "Zielzeit lässt sich nicht duplizieren: ihre adaptive Drossel ist kein Phasenverlauf.",
    recipe_values: "Rezept-Werte",
    valve: "Ventil",
    moved: "{name} an Position {n} verschoben",
    changed_elsewhere: "Dieses Profil wurde anderswo geändert. Neu laden zeigt es (ungespeicherte Änderungen gehen verloren).",
    type_pump: "Pumpenprofil",
    type_pour: "Pourover-Profil",
    new_badge: "neu",
    new_label_pour: "Neues Pourover-Profil",
    newkind_title: "Neues Profil",
    newkind_text: "Welche Art von Profil soll es werden? Die Art lässt sich nach dem Anlegen nicht mehr ändern.",
    newkind_pump: "Pumpenprofil",
    newkind_pump_d: "Espresso: Phasen mit Pumpe, Übergängen und Ausstiegen",
    newkind_pour: "Pourover-Profil",
    newkind_pour_d: "Filterkaffee: Aufgüsse mit Start, Anteil am Endwasser und Tempo",
    delete_text_pour: "Das Pourover-Profil „{name}“ löschen? Das lässt sich nicht rückgängig machen.",
    confirm_cancel: "Abbrechen",
    p_ratio: "Standard-Ratio (1 : x)",
    p_temperature: "Standard-Temperatur",
    p_time_min: "Zielzeit von",
    p_time_max: "Zielzeit bis",
    p_time_hint: "m:ss oder Sekunden",
    p_preview: "Vorschau",
    p_preview_label: "Vorschau: Wasser über die Zeit",
    p_dose: "Dosis für die Vorschau",
    p_dose_err: "Zahl über 0 eingeben.",
    p_total: "Endwasser = Dosis × Ratio = ",
    p_total_open: "Endwasser: Dosis und Ratio prüfen",
    p_preview_hint: "Nur zur Ansicht: Das Profil kennt keine Dosis; die Gramm folgen der Dosis im Rezept.",
    p_pours: "Aufgüsse",
    p_pour_n: "Aufguss {n}",
    p_pour_end: "Aufguss {n} · Ende",
    p_start: "Start",
    p_share: "Anteil am Endwasser",
    p_locked: "fest, gesperrt",
    p_water: "Wasser bei {dose} g",
    p_end_note: "Ende = Dosis × Ratio",
    p_pour_more: "+{g} g gießen",
    p_slow: "Tempo langsamstes",
    p_fast: "Tempo schnellstes",
    p_optional: "optional",
    p_add: "Aufguss hinzufügen",
    p_remove: "Aufguss entfernen",
    p_fix: "Bitte zuerst die markierten Felder korrigieren.",
    p_deleted: "Profil gelöscht",
    pf_name: "Name",
    pf_ratio: "Ratio",
    pf_temperature: "Temperatur",
    pf_time_min: "Zielzeit von",
    pf_time_max: "Zielzeit bis",
    pf_start: "Aufguss {n} · Start",
    pf_share: "Aufguss {n} · Anteil",
    pf_flow_min: "Aufguss {n} · langsamstes Tempo",
    pf_flow_max: "Aufguss {n} · schnellstes Tempo",
    pour_profile_number: "„{field}“ muss eine Zahl sein.",
    pour_profile_range: "„{field}“ muss zwischen {min} und {max} liegen.",
    pour_profile_step: "„{field}“ muss in Schritten von {step} ab dem unteren Grenzwert liegen.",
    pour_profile_count: "Ein Pourover-Profil hat {min} bis {max} Aufgüsse.",
    pour_profile_first_start: "Der erste Aufguss beginnt bei 0:00.",
    pour_profile_start_order: "Aufguss {n} muss später beginnen als der davor.",
    pour_profile_share_range: "Der Anteil von Aufguss {n} muss über 0 % und höchstens bei 100 % liegen.",
    pour_profile_share_order: "Der Anteil von Aufguss {n} muss über dem des vorigen und unter 100 % liegen (der letzte Aufguss ist immer 100 %).",
    pour_profile_share_last: "Der letzte Aufguss muss 100 % des Endwassers erreichen.",
    pour_profile_flow: "Das Tempo von Aufguss {n} passt nicht: das langsamste muss über 0, unter dem schnellsten und höchstens bei 50 g/s liegen.",
    pour_profile_window: "Die Zielzeit muss beginnen, bevor sie endet.",
    pour_profile_unknown_field: "„{field}“ ist kein Feld eines Aufgusses.",
    pour_profile_name_empty: "Gib dem Profil einen Namen.",
    pour_profile_name_too_long: "Der Profilname ist länger als {max} Zeichen.",
    pour_profile_name_reserved: "„{name}“ ist als Profilname nicht erlaubt.",
    pour_profile_name_taken: "Ein Profil „{name}“ gibt es schon.",
    pour_profile_unknown: "Dieses Pourover-Profil gibt es nicht mehr.",
    pour_profile_builtin: "Ein eingebautes Profil lässt sich nicht ändern. Dupliziere es, um davon auszugehen.",
  },
};

// An own profile's adjustable value for people (recipe dialog, 1.0.0):
// "<phase> · <field>" and its unit. info: {phase, field, target_type}.
function ownParamLabel(info, language) {
  // The tile's names (STRINGS param_field_*), so a value is called the
  // same in the tile and in the dialog; a ratio is "1 : x" (``ratio``).
  const s = STRINGS[language === "de" ? "de" : "en"];
  let what;
  let unit = "";
  let ratio = false;
  if (info.field === "power") [what, unit] = [s.param_field_power, "%"];
  else if (info.field === "flow") [what, unit] = [s.param_field_flow, "g/s"];
  else if (info.field === "pressure") [what, unit] = [s.param_field_pressure, "bar"];
  else if (info.field === "duration") [what, unit] = [s.param_field_duration, "s"];
  else {
    const type = info.target_type || "volumetric";
    what = type === "flow" ? s.param_field_target_flow : type === "pressure" ? s.param_field_target_pressure : type === "ratio" ? s.param_field_ratio : s.param_field_volumetric;
    unit = type === "volumetric" ? "g" : type === "flow" ? "g/s" : type === "pressure" ? "bar" : "";
    ratio = type === "ratio";
  }
  // ``info.target``: the tile calls this stop exit "Target".
  if (info.target && info.field === "target") what = s.preview_label_stop;
  const out = { label: `${info.phase} · ${what}`, unit };
  if (ratio) out.ratio = true;
  return out;
}

let editorUid = 0;
const editorId = (prefix) => `${prefix}${++editorUid}`;

// Pump mode of a phase definition: "power" | "flow" | "pause". 1.0.0b2:
// a pause is ``{target: "pause"}``; a numeric 0 is 0 % power (the pump
// minimum). Drafts are in the current format (draftFromDefinition).
function editorPumpMode(raw) {
  const pump = raw && raw.pump;
  if (pump && typeof pump === "object") {
    if (pump.target === "pause") return "pause";
    if (pump.target === "pressure") return "pressure";
    // 1.2.0a1: a power phase with a pressure cap is {target: "power", power, pressure}.
    return pump.target === "power" ? "power" : "flow";
  }
  return "power";
}

// The power of a power phase (a number, or the object form with a pressure cap).
function editorPower(raw) {
  const pump = raw && raw.pump;
  return pump && typeof pump === "object" ? pump.power : pump;
}

// The pressure cap (bar) of a power or flow phase, or null.
function editorCap(raw) {
  const pump = raw && raw.pump;
  const mode = editorPumpMode(raw);
  return pump && typeof pump === "object" && (mode === "power" || mode === "flow") && pump.pressure != null ? pump.pressure : null;
}

// A pump value with a pressure cap set (``cap`` null: removed), the shape
// the server takes: a power without a cap stays a plain number.
function editorWithCap(raw, cap) {
  const pump = raw.pump;
  const mode = editorPumpMode(raw);
  if (mode === "power") {
    const power = editorPower(raw);
    return cap == null ? power : { target: "power", power, pressure: cap };
  }
  const next = { ...pump };
  if (cap == null) delete next.pressure;
  else next.pressure = cap;
  return next;
}

// The current profile format (1.0.0b2, ``x_format``): numeric 0 = 0 % (the
// pump minimum), a pause is ``{target: "pause"}``.
const PROFILE_FORMAT = 2;

// The editor's working copy of a definition. Phases and exits get ids
// (``uid``/``tuid``) so a reorder or a removal keeps what belongs to them:
// the "adjustable in recipe" switches (``x_params``: {key, phase index,
// field}) are held per phase id and field and turned back into indices
// when the draft is sent. Unknown fields stay in ``raw`` (round trip).
// 1.0.0b4 (profiles.manual_stop): the draft has phases and its last phase
// no "≥" weight or ratio exit, so an own profile of it is stopped by hand.
function editorManualStop(draft) {
  const phases = (draft && draft.phases) || [];
  const last = phases[phases.length - 1];
  if (!last) return false;
  return !last.targets.some((t) => (t.raw.type === "volumetric" || t.raw.type === "ratio") && (t.raw.operator || "gte") === "gte");
}

function draftFromDefinition(def) {
  const data = { ...(def || {}) };
  // A legacy definition (no format marker): its numeric 0 was a pause.
  const legacy = data.x_format !== PROFILE_FORMAT;
  data.x_format = PROFILE_FORMAT;
  const rawPhases = (Array.isArray(data.phases) ? data.phases : []).map((ph) => (
    legacy && ph && typeof ph === "object" && ph.pump === 0 ? { ...ph, pump: { target: "pause" } } : ph
  ));
  const rawParams = Array.isArray(data.x_params) ? data.x_params : null;
  delete data.phases;
  delete data.x_params;
  const phases = rawPhases.map((ph) => {
    const raw = { ...(ph || {}) };
    const targets = Array.isArray(raw.targets) ? raw.targets.map((t) => ({ tuid: editorId("t"), raw: { ...(t || {}) } })) : [];
    const hadTargets = Object.prototype.hasOwnProperty.call(raw, "targets");
    delete raw.targets;
    // 1.1.4b4: time is an exit like the others: a phase has one when it
    // has a duration (``time``); one without runs on its other exits.
    return { uid: editorId("p"), raw, targets, hadTargets, time: raw.duration != null };
  });
  const params = [];
  for (const p of rawParams || []) {
    if (!p || typeof p !== "object") continue;
    const ph = phases[p.phase];
    if (!ph) continue;
    const m = /^targets\[(\d)\]\.value$/.exec(p.field || "");
    if (m) {
      const t = ph.targets[Number(m[1])];
      if (t) params.push({ key: p.key || null, uid: ph.uid, field: "target", tuid: t.tuid });
    } else if (["power", "flow", "pressure", "duration"].includes(p.field)) {
      params.push({ key: p.key || null, uid: ph.uid, field: p.field, tuid: null });
    }
  }
  return { data, phases, params, hadParams: rawParams !== null, keys: {} };
}

// Whether a draft parameter still names a value of its phase.
function editorParamFits(draft, param) {
  const ph = draft.phases.find((p) => p.uid === param.uid);
  if (!ph) return false;
  const mode = editorPumpMode(ph.raw);
  if (param.field === "power") return mode === "power";
  if (param.field === "flow") return mode === "flow";
  if (param.field === "pressure") return mode === "pressure";
  if (param.field === "duration") return !!ph.time;
  return ph.targets.some((t) => t.tuid === param.tuid);
}

// The definition JSON of a draft (what the websocket gets).
function definitionFromDraft(draft) {
  const out = { ...draft.data, x_format: PROFILE_FORMAT };
  out.phases = draft.phases.map((ph) => {
    const raw = { ...ph.raw };
    if (ph.targets.length || ph.hadTargets) raw.targets = ph.targets.map((t) => ({ ...t.raw }));
    // No time exit: no duration (the integration limits the phase to 600 s).
    // An emptied field stays "" so the server names the field.
    if (!ph.time) delete raw.duration;
    else if (raw.duration == null) raw.duration = "";
    return raw;
  });
  const params = [];
  for (const p of draft.params) {
    if (!editorParamFits(draft, p)) continue;
    const i = draft.phases.findIndex((ph) => ph.uid === p.uid);
    const field = p.field === "target"
      ? `targets[${draft.phases[i].targets.findIndex((t) => t.tuid === p.tuid)}].value`
      : p.field;
    // A new switch has no key yet: the integration gives it one on save.
    params.push(p.key ? { key: p.key, phase: i, field } : { phase: i, field });
  }
  if (params.length || draft.hadParams) out.x_params = params;
  return out;
}

// Move an item of a list from index ``from`` to ``to`` (a copy).
function editorMove(list, from, to) {
  const out = list.slice();
  if (from < 0 || from >= out.length) return out;
  const [item] = out.splice(from, 1);
  out.splice(Math.max(0, Math.min(out.length, to)), 0, item);
  return out;
}

// Where a dragged row lands: rows are [{top, height}] in list order, the
// dragged one (index ``from``) moved by ``dy`` px; its new index is the
// number of other rows whose middle lies above its own middle.
function editorDropIndex(rows, from, dy) {
  const r = rows[from];
  if (!r) return from;
  const mid = r.top + r.height / 2 + dy;
  let index = 0;
  rows.forEach((o, i) => {
    if (i !== from && o.top + o.height / 2 < mid) index++;
  });
  return index;
}

// Tap areas of the phases in the preview: each phase's section [x0, x1],
// widened around its middle to at least ``min`` px (very short phases stay
// selectable) and kept inside [left, right]. Drawn widest first, so a
// narrow phase's area lies on top of its neighbours' (hits: [{index, x,
// width}] in drawing order).
function editorPhaseHits(sections, min, left, right) {
  const hits = sections.map((s, index) => {
    let x = s.x0;
    let width = Math.max(0, s.x1 - s.x0);
    if (width < min) {
      x = (s.x0 + s.x1) / 2 - min / 2;
      width = min;
    }
    x = Math.max(left, Math.min(x, right - width));
    return { index, x, width: Math.min(width, right - left), real: s.x1 - s.x0 };
  });
  return hits.sort((a, b) => b.real - a.real);
}

// The phase and exit ids of a draft by position (for values the server
// names by index): [{uid, targets: [tuid]}].
function draftUidsAt(draft) {
  return draft ? draft.phases.map((p) => ({ uid: p.uid, targets: p.targets.map((t) => t.tuid) })) : null;
}

// ---------------------------------------------------------------------
// Pour-over profiles (1.1.0b2, decision 0062): pure helpers of the
// profile editor and of the recipe tile (no DOM). A pour-over profile is
// {id, name, builtin, ratio, temperature, time_min, time_max, pours:
// [{start, share, flow_min?, flow_max?}]}; `share` is the part of the final
// water (dose x ratio, 0 < share <= 1) the scale shows when the pour ends.
// ---------------------------------------------------------------------

const POUR_LIMITS = {
  ratio: { min: 10, max: 20, step: 0.5 },
  temperature: { min: 70, max: 100, step: 1 },
  time: { min: 10, max: 1800 },
  pours: { min: 1, max: 10 },
  flow_max: 50,
  name_max: 60,
};
const POUR_RESERVED = new Set(["none", "—", "-", "keine", "kein", "unknown", "unavailable"]);
const POUR_SUGGEST_GAP = 30; // s between the start of a new pour and the one before
const POUR_PREVIEW_DOSE = "15"; // g, the editor preview's starting dose

// The limits of the profile websocket (``pourover_profile/list``) or of the
// ``recipes`` answer (``pourover_limits``) in one shape.
function pourLimitsOf(raw) {
  const r = raw || {};
  const pick = (a, b, d) => {
    const v = Number(a ?? b);
    return Number.isFinite(v) ? v : d;
  };
  return {
    ratio: {
      min: pick(r.ratio_min, r.ratio && r.ratio.min, POUR_LIMITS.ratio.min),
      max: pick(r.ratio_max, r.ratio && r.ratio.max, POUR_LIMITS.ratio.max),
      step: pick(r.ratio_step, r.ratio && r.ratio.step, POUR_LIMITS.ratio.step),
    },
    temperature: {
      min: pick(r.temperature_min, r.temperature && r.temperature.min, POUR_LIMITS.temperature.min),
      max: pick(r.temperature_max, r.temperature && r.temperature.max, POUR_LIMITS.temperature.max),
      step: pick(r.temperature_step, r.temperature && r.temperature.step, POUR_LIMITS.temperature.step),
    },
    time: {
      min: pick(r.time_min, r.time && r.time.min, POUR_LIMITS.time.min),
      max: pick(r.time_max, r.time && r.time.max, POUR_LIMITS.time.max),
    },
    pours: {
      min: pick(r.pours_min, r.pours && r.pours.min, POUR_LIMITS.pours.min),
      max: pick(r.pours_max, r.pours && r.pours.max, POUR_LIMITS.pours.max),
    },
    flow_max: pick(r.flow_max, null, POUR_LIMITS.flow_max),
    name_max: pick(r.name_max, null, POUR_LIMITS.name_max),
  };
}

// A number typed by a person ("15", "15,5", " 93 "), else null.
function pourNum(text) {
  if (typeof text === "number") return Number.isFinite(text) ? text : null;
  const s = String(text ?? "").trim().replace(",", ".");
  if (!/^[+-]?(\d+(\.\d*)?|\.\d+)$/.test(s)) return null;
  const v = Number(s);
  return Number.isFinite(v) ? v : null;
}

// Seconds from "m:ss" ("2:30", "0:05.5") or plain seconds ("150"), else null.
function pourTime(text) {
  if (typeof text === "number") return Number.isFinite(text) ? text : null;
  const s = String(text ?? "").trim();
  const m = /^(\d+):(\d{1,2}(?:[.,]\d+)?)$/.exec(s);
  if (m) {
    const sec = pourNum(m[2]);
    if (sec == null || sec >= 60) return null;
    return Number(m[1]) * 60 + sec;
  }
  return pourNum(s);
}

const pourRound = (v, d = 2) => Math.round(Number(v) * 10 ** d) / 10 ** d + 0;

// Seconds as "m:ss" (a fraction of a second after the point).
function pourFmtTime(sec) {
  const s = Number(sec);
  if (!Number.isFinite(s)) return "";
  const m = Math.floor(s / 60);
  const r = pourRound(s - m * 60);
  return `${m}:${r < 10 ? "0" : ""}${r}`;
}

// A limit or step as the server words it (10, 0.5).
const pourG = (v) => String(pourRound(v, 6));

// The draft (strings, as typed) of a stored profile. The share is typed in
// percent with two decimals (decision D92); the stored fraction stays
// attached (``exact``) so an untouched share is saved as it was.
let pourUid = 0;
function pourDraftOf(profile, fmtNum, fmtShare) {
  return {
    name: profile.name,
    ratio: fmtNum(profile.ratio),
    temperature: fmtNum(profile.temperature),
    tmin: pourFmtTime(profile.time_min),
    tmax: pourFmtTime(profile.time_max),
    pours: (profile.pours || []).map((x) => ({
      uid: `u${++pourUid}`,
      start: pourFmtTime(x.start),
      share: fmtShare(Number(x.share) * 100),
      exact: Number(x.share),
      fmin: x.flow_min == null ? "" : fmtNum(x.flow_min),
      fmax: x.flow_max == null ? "" : fmtNum(x.flow_max),
    })),
  };
}

// A draft's pour as the websocket takes it. The last pour is always 100 %
// (decision D91).
function pourPayload(draft) {
  const last = draft.pours.length - 1;
  return {
    name: String(draft.name).trim(),
    ratio: pourRound(pourNum(draft.ratio)),
    temperature: pourRound(pourNum(draft.temperature)),
    time_min: pourRound(pourTime(draft.tmin)),
    time_max: pourRound(pourTime(draft.tmax)),
    pours: draft.pours.map((x, i) => {
      const typed = pourNum(x.share);
      const keep = x.exact != null && typed != null && Math.abs(pourRound(x.exact * 100) - pourRound(typed)) < 1e-9;
      const o = {
        start: pourRound(pourTime(x.start)),
        share: i === last ? 1 : keep ? x.exact : pourRound(typed / 100, 6),
      };
      if (String(x.fmin).trim() !== "") o.flow_min = pourRound(pourNum(x.fmin));
      if (String(x.fmax).trim() !== "") o.flow_max = pourRound(pourNum(x.fmax));
      return o;
    }),
  };
}

// The checks of the server for a draft, as {key: {code, vars}} (the first
// problem of a field; the codes are the server's translation keys). Keys:
// name, ratio, temperature, time_min, time_max, pours, and
// `<uid>:start|share|flow` per pour. ``taken``: lower-cased names of the
// other profiles (pour-over and pump).
function pourValidate(draft, limits, taken) {
  const L = pourLimitsOf(limits);
  const errors = {};
  const put = (key, code, vars = {}) => {
    if (!errors[key]) errors[key] = { code, vars };
  };
  const name = String(draft.name ?? "").trim();
  if (!name) put("name", "pour_profile_name_empty");
  else if (name.length > L.name_max) put("name", "pour_profile_name_too_long", { max: L.name_max });
  else if (POUR_RESERVED.has(name.toLowerCase())) put("name", "pour_profile_name_reserved", { name });
  else if (taken && taken.has(name.toLowerCase())) put("name", "pour_profile_name_taken", { name });
  const stepped = (key, text, spec) => {
    const v = pourNum(text);
    if (v == null) return put(key, "pour_profile_number", { field: key });
    const r = pourRound(v);
    if (r < spec.min || r > spec.max) return put(key, "pour_profile_range", { field: key, min: pourG(spec.min), max: pourG(spec.max) });
    const k = (r - spec.min) / spec.step;
    if (Math.abs(k - Math.round(k)) > 1e-6) put(key, "pour_profile_step", { field: key, step: pourG(spec.step) });
    return undefined;
  };
  stepped("ratio", draft.ratio, L.ratio);
  stepped("temperature", draft.temperature, L.temperature);
  const timeNum = (key, text) => {
    const v = pourTime(text);
    if (v == null) {
      put(key, "pour_profile_number", { field: key });
      return null;
    }
    const r = pourRound(v);
    if (r < L.time.min || r > L.time.max) {
      put(key, "pour_profile_range", { field: key, min: pourFmtTime(L.time.min), max: pourFmtTime(L.time.max) });
      return null;
    }
    return r;
  };
  const tmin = timeNum("time_min", draft.tmin);
  const tmax = timeNum("time_max", draft.tmax);
  if (tmin != null && tmax != null && tmin >= tmax) put("time_max", "pour_profile_window");
  const pours = draft.pours || [];
  if (pours.length < L.pours.min || pours.length > L.pours.max) {
    put("pours", "pour_profile_count", { min: L.pours.min, max: L.pours.max });
  }
  let prevStart = null;
  let prevShare = 0;
  const last = pours.length - 1;
  pours.forEach((p, i) => {
    const n = i + 1;
    const start = pourTime(p.start);
    const sKey = `${p.uid}:start`;
    if (start == null) {
      put(sKey, "pour_profile_number", { field: `pours[${n}].start` });
    } else {
      const s = pourRound(start);
      if (s < 0 || s > L.time.max) {
        put(sKey, "pour_profile_range", { field: `pours[${n}].start`, min: pourFmtTime(0), max: pourFmtTime(L.time.max) });
      } else if (n === 1 && s !== 0) {
        put(sKey, "pour_profile_first_start");
      } else if (prevStart != null && s <= prevStart) {
        put(sKey, "pour_profile_start_order", { n });
      }
      prevStart = s;
    }
    if (i !== last) {
      const hKey = `${p.uid}:share`;
      const h = pourNum(p.share);
      if (h == null) put(hKey, "pour_profile_number", { field: `pours[${n}].share` });
      else if (pourRound(h) <= 0 || pourRound(h) > 100) put(hKey, "pour_profile_share_range", { n });
      else if (pourRound(h) >= 100 || pourRound(h) <= prevShare) put(hKey, "pour_profile_share_order", { n });
      else prevShare = pourRound(h);
    }
    const fKey = `${p.uid}:flow`;
    const band = {};
    for (const [prop, text] of [["flow_min", p.fmin], ["flow_max", p.fmax]]) {
      if (String(text ?? "").trim() === "") continue;
      const v = pourNum(text);
      if (v == null) {
        put(fKey, "pour_profile_number", { field: `pours[${n}].${prop}` });
        continue;
      }
      const r = pourRound(v);
      if (!(r > 0 && r <= L.flow_max)) put(fKey, "pour_profile_flow", { n });
      band[prop] = r;
    }
    if (band.flow_min != null && band.flow_max != null && band.flow_min >= band.flow_max) put(fKey, "pour_profile_flow", { n });
  });
  return errors;
}

// Where a server error belongs: the field key of `pourValidate`, or null
// (shown on top). `uids`: the pours' ids in order.
function pourErrorKey(code, vars, uids) {
  const v = vars || {};
  const uid = (n) => uids[Number(n) - 1];
  if (String(code).startsWith("pour_profile_name_")) return "name";
  switch (code) {
    case "pour_profile_count":
    case "pour_profile_share_last": return "pours";
    case "pour_profile_window": return "time_max";
    case "pour_profile_first_start": return uids[0] ? `${uids[0]}:start` : null;
    case "pour_profile_start_order": return uid(v.n) ? `${uid(v.n)}:start` : null;
    case "pour_profile_share_range":
    case "pour_profile_share_order": return uid(v.n) ? `${uid(v.n)}:share` : null;
    case "pour_profile_flow": return uid(v.n) ? `${uid(v.n)}:flow` : null;
    case "pour_profile_number":
    case "pour_profile_range":
    case "pour_profile_step": {
      const f = String(v.field ?? "");
      if (["ratio", "temperature", "time_min", "time_max"].includes(f)) return f;
      const m = /^pours\[(\d+)\]\.(start|share|flow_min|flow_max)$/.exec(f);
      if (m && uid(m[1])) return `${uid(m[1])}:${m[2].startsWith("flow") ? "flow" : m[2]}`;
      return null;
    }
    default: return null;
  }
}

// The water course of a profile for the previews: its pours as the guidance
// chart's steps (target = share x final water, the pace band) and the ramps
// the chart draws; ``total`` is the final water (g). {steps, ramps, xmax,
// segs: [{t0, t1, g, n}]}
function pourModel(profile, total) {
  const pours = profile.pours || [];
  const steps = pours.map((p) => ({
    start: Number(p.start),
    target: Number(p.share) * total,
    band: pourBandOf(p.flow_min, p.flow_max),
  }));
  const tmin = Number(profile.time_min);
  const tmax = Number(profile.time_max);
  const ramps = steps.length ? pourRamps(steps, Number.isFinite(tmin) ? tmin : null) : { pts: [[0, 0]], ends: [], rampEnd: [] };
  const end = ramps.pts[ramps.pts.length - 1][0];
  const xmax = Math.max(Number.isFinite(tmax) ? tmax : 0, end, 60) + 10;
  const segs = steps.map((s, i) => ({ t0: s.start, t1: i + 1 < steps.length ? steps[i + 1].start : xmax, g: s.target, n: i + 1 }));
  return { steps, ramps, xmax, total, segs, window: Number.isFinite(tmin) && Number.isFinite(tmax) && tmax > tmin ? [tmin, tmax] : null };
}

// The preview of a pour-over profile as markup, in the pump previews' parts:
// chips row (water at the end of each pour), the plot (axis line, pour
// starts as fine ticks, the target-time band, the water course) and the
// names row. o: {W, H, left, right, top, bottom, fmt(g) -> "45 g", name(n,
// narrow) -> text, cls: {graph, chips, chip, names, name}, axis: [top,
// bottom] | null, label, bandCls}.
function pourGraphHtml(m, o) {
  const { W, H, left, right, top, bottom } = o;
  const x = (t) => left + (t / m.xmax) * (right - left);
  const y = (g) => bottom - Math.max(0, Math.min(1, m.total > 0 ? g / m.total : 0)) * (bottom - top);
  let chips = "";
  let names = "";
  for (const s of m.segs) {
    const l = x(s.t0);
    const w = x(s.t1) - l;
    const chip = o.fmt(s.g);
    if (chip && w - 3 >= chip.length * PREVIEW_CHAR_W + PREVIEW_CHIP_PAD) {
      chips += `<span class="${o.cls.chip}" data-role="chip" style="left: ${(l + 1.5).toFixed(1)}px; width: ${(w - 3).toFixed(1)}px">${escapeHtml(chip)}</span>`;
    }
    let nm = o.name(s.n, false);
    if (nm && w - 4 < nm.length * PREVIEW_CHAR_W) nm = o.name(s.n, true);
    if (nm && w - 4 >= PREVIEW_LABEL_MIN) {
      names += `<span class="${o.cls.name}" data-role="phase-label" style="left: ${(l + 2).toFixed(1)}px; width: ${(w - 4).toFixed(1)}px">${escapeHtml(nm)}</span>`;
    }
  }
  const ticks = m.segs.filter((s) => s.t0 > 0)
    .map((s) => `<line x1="${x(s.t0).toFixed(1)}" x2="${x(s.t0).toFixed(1)}" y1="${top}" y2="${H}" stroke="var(--divider-color)" stroke-width="1" data-role="phase-tick"></line>`).join("");
  const win = m.window
    ? `<rect data-role="window" x="${x(m.window[0]).toFixed(1)}" y="${top}" width="${(x(m.window[1]) - x(m.window[0])).toFixed(1)}" height="${bottom - top}" fill="var(--primary-color)" fill-opacity="0.14"></rect>`
    : "";
  const d = m.ramps.pts.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
  const axis = o.axis
    ? `<text x="${left - 6}" y="${top + 8}" text-anchor="end" class="axis">${escapeHtml(o.axis[0])}</text><text x="${left - 6}" y="${bottom}" text-anchor="end" class="axis">${escapeHtml(o.axis[1])}</text>`
    : "";
  return `<div class="${o.cls.graph}" data-role="preview" data-kind="pour">
        <div class="${o.cls.chips}">${chips}</div>
        <svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" ${o.label ? `role="img" aria-label="${escapeHtml(o.label)}"` : 'aria-hidden="true"'}>
          ${axis}
          <line x1="${left}" x2="${right}" y1="${bottom}" y2="${bottom}" stroke="var(--divider-color)" stroke-width="1"></line>
          ${win}${ticks}
          <path d="${d}" fill="none" stroke="var(--primary-color)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" data-role="fixed"></path>
        </svg>
        <div class="${o.cls.names}">${names}</div>
      </div>`;
}

class CoffeeAssistantProfileEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = null;
    this._hass = null;
    this._width = 0;
    this._list = null; // profile/list result
    this._selected = null; // profile id
    this._loaded = null; // profile/get result
    this._draft = null;
    this._baseline = "";
    this._open = null; // uid of the expanded phase
    this._errors = []; // validate errors of the current draft
    this._preview = null; // {profile, pump_min, auto_stop_target} of the last valid draft
    this._state = "idle"; // idle | loading | error | noscale
    this._busy = false;
    this._message = null; // {kind: "error"|"info"|"conflict", text}
    this._confirm = null; // {kind: "delete"} | {kind: "switch", to}
    this._timer = null;
    this._token = 0;
    this._previewUids = []; // the phases (ids) the preview was drawn for
    this._hints = []; // the chosen recipe's values over this profile's: [{uid, field, tuid, value}]
    this._announce = ""; // live region text (reorder)
    this._selectCache = null;
    this._debounceMs = EDITOR_DEBOUNCE_MS;
    this._drag = null;
    this._optionsKey = null;
    this._html = null;
    this._actionSeq = 0; // counts the actions that replace the open profile
    // 1.7.0b8: the profile chooser, a light DOM child (see its class).
    this._profilePick = new CoffeeAssistantEditorProfilePick();
    // 1.1.0b2: the second kind of profile, the pour-over profile.
    this._kind = "pump"; // pump | pour: what the editor shows
    this._pourList = null; // pourover_profile/list result (null: none / not offered)
    this._recipesAnswer = null; // recipes result (which recipes use a profile)
    this._pour = null; // {loaded, draft, baseline, server, dose}
    const root = this.shadowRoot;
    if (root && root.addEventListener) {
      root.addEventListener("click", (ev) => this._onEvent(ev, "click"));
      root.addEventListener("change", (ev) => this._onEvent(ev, "change"));
      root.addEventListener("input", (ev) => this._onEvent(ev, "input"));
      root.addEventListener("keydown", (ev) => this._onKey(ev));
      root.addEventListener("pointerdown", (ev) => this._onPointerDown(ev));
      // A redraw postponed while a text field had the focus: once the
      // focus is on no text field any more and no tap is under way (the
      // tapped button must still be there for its click).
      root.addEventListener("focusout", () => {
        if (!this._patched) return;
        clearTimeout(this._focusTimer);
        this._focusTimer = setTimeout(() => this._settle(), 0);
      });
      root.addEventListener("pointerdown", (ev) => this._pointerStart(ev), true);
      // 1.1.3b5: − / + of a phase value: a tap is one step, holding repeats.
      this._press = new StepHold();
      this._press.bind(root, {
        match: (ev) => (ev.target && ev.target.closest ? ev.target.closest('[data-action="step"]') : null),
        begin: (btn) => this._pressAct(btn),
      });
    }
  }

  // What a press of one stepper button does. The draft follows each step and
  // the value field is set in place (the pressed button is not replaced while
  // the finger is on it); the redraw, validation and preview come once the
  // press ends.
  _pressAct(btn) {
    if (this._readOnly || !this._draft) return null;
    const d = { ...btn.dataset };
    let changed = false;
    return {
      step: () => {
        const ph = d.uid ? this._phase(d.uid) : null;
        if (!this._setNumber(ph, d, Number(d.dir))) return false;
        changed = true;
        const spec = this._numberSpec(ph, d);
        const input = btn.parentElement && btn.parentElement.querySelector ? btn.parentElement.querySelector("input") : null;
        if (input && spec) input.value = this._num(spec.get(), spec.digits);
        return true;
      },
      end: () => {
        // The press is over: the redraw must not wait for its click.
        this._endTap();
        if (changed) this._changed();
      },
    };
  }

  static getStubConfig() {
    return { type: "custom:coffee-assistant-profile-editor" };
  }

  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    this._config = config;
    this._start();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._start();
    else this._watchOptions();
  }

  get hass() {
    return this._hass;
  }

  getCardSize() {
    return 10;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  connectedCallback() {
    if (!this._resize && typeof ResizeObserver !== "undefined") {
      this._resize = new ResizeObserver((entries) => {
        const w = Math.round(entries[0].contentRect.width);
        if (w && w !== this._width) {
          this._width = w;
          this._render();
        }
      });
      this._resize.observe(this);
    }
  }

  disconnectedCallback() {
    // A tap or drag under way ends (their window listeners go); a held
    // stepper keeps what it showed.
    if (this._press) this._press.stop();
    this._endTap();
    clearTimeout(this._focusTimer);
    this._focusTimer = null;
    if (this._dragOff) this._dragOff();
    this._dragOff = null;
    this._drag = null;
    if (this._resize) this._resize.disconnect();
    this._resize = null;
    if (this._timer) clearTimeout(this._timer);
    this._timer = null;
  }

  // ------------------------------------------------------------ helpers

  _lang() {
    return lang(this._hass);
  }

  _t(key, vars) {
    const l = this._lang();
    let text = EDITOR_STRINGS[l][key] ?? EDITOR_STRINGS.en[key] ?? key;
    if (vars) for (const [k, v] of Object.entries(vars)) text = text.split(`{${k}}`).join(String(v));
    return text;
  }

  _language() {
    const h = this._hass;
    return (h && ((h.locale && h.locale.language) || h.language)) || undefined;
  }

  _num(v, maxDigits = 2) {
    const n = Number(v);
    if (!Number.isFinite(n)) return "";
    return n.toLocaleString(this._lang(), { minimumFractionDigits: 0, maximumFractionDigits: maxDigits });
  }

  get _narrow() {
    return this._width > 0 && this._width < EDITOR_NARROW;
  }

  get _limits() {
    return { ...EDITOR_LIMITS, ...((this._loaded && this._loaded.limits) || {}) };
  }

  get _readOnly() {
    if (this._isPour) return !!this._pour.loaded && !!this._pour.loaded.builtin;
    return !this._loaded || !!this._loaded.builtin;
  }

  get _dirty() {
    if (this._isPour) return this._pDirty();
    return !!this._draft && JSON.stringify(definitionFromDraft(this._draft)) !== this._baseline;
  }

  // 1.0.0b4: a new profile ("New"), not stored yet (no id).
  get _isNew() {
    if (this._isPour) return !this._pour.loaded;
    return !!this._loaded && !this._loaded.builtin && this._loaded.id == null;
  }

  // Save is possible: changes (a new profile: at least one phase, the
  // server refuses none with "at least one phase"; a new pour-over profile
  // is checked at the click).
  get _canSave() {
    if (this._isPour) return !this._readOnly && !this._busy && (this._isNew || this._pDirty());
    if (this._readOnly || this._busy || !this._draft) return false;
    if (this._isNew) return this._draft.phases.length > 0;
    return this._dirty;
  }

  // A free name for a new profile: "New profile", "New profile 2", ...
  // (unique among the listed profiles, case-insensitive; the server checks
  // it again on save and names a taken one at the name field).
  _newLabel() {
    const base = this._t("new_label");
    const taken = new Set();
    for (const p of (this._list && this._list.profiles) || []) {
      for (const v of [p.label, p.name]) if (v) taken.add(String(v).trim().toLocaleLowerCase());
    }
    let n = 1;
    for (;;) {
      const label = n === 1 ? base : `${base} ${n}`;
      if (!taken.has(label.toLocaleLowerCase())) return label;
      n++;
    }
  }

  // The scale the card is for: the configured entity (any of the
  // integration's), else device or entry, else the only one.
  _target() {
    const c = this._config || {};
    const t = {};
    if (c.entity) t.entity_id = c.entity;
    if (c.device_id) t.device_id = c.device_id;
    if (c.entry_id) t.entry_id = c.entry_id;
    return t;
  }

  _ws(type, extra = {}) {
    return this._hass.callWS({ type: `${DOMAIN}/${type}`, ...this._target(), language: this._language(), ...extra });
  }

  // The scale's pump profile select and recipe select (from the registry;
  // cached per registry object): the configured entity, else the
  // configured device's, else the only scale's.
  _selects() {
    const h = this._hass;
    const ents = (h && h.entities) || null;
    if (!ents) return { profile: null, recipe: null };
    if (this._selectCache && this._selectCache.ents === ents) return this._selectCache;
    const c = this._config || {};
    const ours = (key) => Object.keys(ents).filter((id) => ents[id] && ents[id].platform === DOMAIN && ents[id].translation_key === key);
    let device = c.device_id || null;
    if (!device && c.entity && ents[c.entity]) device = ents[c.entity].device_id || null;
    const pick = (key) => {
      const ids = ours(key);
      if (device) return ids.find((id) => ents[id].device_id === device) || null;
      return ids.length === 1 ? ids[0] : null;
    };
    this._selectCache = { ents, profile: pick("pump_profile"), recipe: pick("recipe") };
    return this._selectCache;
  }

  // The profile list follows imports, renames and deletes elsewhere (the
  // profile select's options); the recipe hints follow the chosen recipe.
  _watchOptions() {
    const { profile, recipe } = this._selects();
    const states = (this._hass && this._hass.states) || {};
    const st = profile ? states[profile] : null;
    const key = st && st.attributes && Array.isArray(st.attributes.options) ? st.attributes.options.join("\u0001") : null;
    const rs = recipe ? states[recipe] : null;
    // The chosen recipe and the profile revision (it also changes with the
    // flow at 100 %), also without a recipe select.
    const rkey = rs || st ? [
      rs ? rs.state : "", (rs && rs.attributes && rs.attributes.recipe_id) || "",
      st && st.attributes ? st.attributes.profile_revision || "" : "",
    ].join("\u0001") : null;
    if (key !== this._optionsKey) {
      const had = this._optionsKey !== null;
      this._optionsKey = key;
      if (had && key !== null && this._list) this._loadList(false);
    }
    if (rkey !== this._recipeKey) {
      const had = this._recipeKey !== undefined && this._recipeKey !== null;
      this._recipeKey = rkey;
      if (had && this._loaded && !this._busy) this._refreshHints();
    }
  }

  // The chosen recipe changed: its values over this profile (hints) and
  // the recipes using it, without touching the draft.
  async _refreshHints() {
    if (this._isPour) {
      // A pour-over profile: which recipes use it may have changed.
      this._pRefreshUses();
      return;
    }
    if (this._isNew) return; // nothing stored yet
    const id = this._loaded.id;
    let res;
    try {
      res = await this._ws("profile/get", { profile: id });
    } catch (_err) {
      return;
    }
    if (!this._loaded || this._loaded.id !== id) return;
    // The measured flow at 100 % may have changed (the preview draws with it).
    this._fullFlow = res.full_flow ?? null;
    this._pumpMin = Number(res.pump_min) || 0;
    this._modelMin = res.model_min ?? null;
    if (res.revision !== this._loaded.revision) {
      // Changed elsewhere: its hints would belong to another definition.
      this._message = { kind: "conflict", text: this._t("changed_elsewhere") };
      // In the message area: a field being typed in keeps its focus.
      this._render();
      return;
    }
    this._loaded = { ...this._loaded, recipes: res.recipes, recipe_overrides: res.recipe_overrides };
    this._hints = this._hintsFor(res.recipe_overrides, this._storedUids);
    this._render();
  }

  // Override values (phase index and field of the stored definition) on
  // the draft's phases and exits by their ids (they follow a reorder).
  _hintsFor(overrides, stored) {
    if (!overrides || !Array.isArray(overrides.values) || !stored) return [];
    const out = [];
    for (const v of overrides.values) {
      const ph = stored[v.phase];
      if (!ph) continue;
      const m = /^targets\[(\d)\]\.value$/.exec(v.field || "");
      if (m) {
        const tuid = ph.targets[Number(m[1])];
        if (tuid) out.push({ uid: ph.uid, field: "target", tuid, value: v.value, recipe: overrides.recipe });
      } else {
        out.push({ uid: ph.uid, field: v.field, tuid: null, value: v.value, recipe: overrides.recipe });
      }
    }
    return out;
  }

  // ------------------------------------------------------------ loading

  async _start() {
    if (!this._hass || !this._config || this._started) {
      this._render();
      return;
    }
    this._started = true;
    this._watchOptions();
    await this._loadList(true);
  }

  async _loadList(choose) {
    if (!this._list) this._state = "loading";
    this._render();
    let list;
    try {
      list = await this._ws("profile/list");
    } catch (err) {
      this._state = err && err.code === "not_found" ? "noscale" : "error";
      this._render();
      return;
    }
    // 1.1.0b2: the pour-over profiles and the recipes using them (an older
    // integration has none: the pump profiles only).
    const [pour, recipes] = await Promise.all([this._pFetchList(), this._pFetchRecipes()]);
    this._list = list;
    this._pourList = pour || (choose ? null : this._pourList);
    if (recipes) this._recipesAnswer = recipes;
    this._state = "idle";
    const ids = (list.profiles || []).map((p) => p.id);
    const pours = (this._pourList && this._pourList.profiles) || [];
    if (this._isPour) {
      // A pour-over profile stays open; one deleted elsewhere gives way to
      // the first one, an untouched one follows the stored profile.
      const cur = this._pour.loaded;
      const now = cur ? pours.find((p) => p.id === cur.id) : null;
      if (!cur) this._render();
      else if (!now) {
        if (pours[0]) this._pShow(pours[0]);
        else await this._load(list.active || ids[0]);
      } else if (!this._pDirty() && !this._busy && now.revision !== cur.revision) this._pShow(now);
      else this._render();
      return;
    }
    // A new, unsaved profile (1.0.0b4) stays open.
    if (!choose && this._isNew) {
      this._render();
    } else if (choose || !ids.includes(this._selected)) {
      const wanted = this._config && this._config.profile;
      const byLabel = wanted && (list.profiles || []).find((p) => p.id === wanted || p.label === wanted);
      const wantedPour = !byLabel && wanted ? pours.find((p) => p.id === wanted || p.name === wanted) : null;
      // Without a configured profile: the pour-over profile the select has
      // chosen (the recipes answer names it), else the active pump profile.
      const r = this._recipesAnswer;
      const running = !wanted && r && r.method === "pourover" && r.current ? pours.find((p) => p.id === r.current.profile) : null;
      await this._load(byLabel ? byLabel.id : list.active || ids[0]);
      const open = wantedPour || running;
      if (open) this._pShow(open);
    } else {
      this._render();
    }
  }

  async _load(id) {
    if (!id) return;
    this._selected = id;
    this._message = null;
    this._confirm = null;
    this._render();
    let res;
    try {
      res = await this._ws("profile/get", { profile: id });
    } catch (err) {
      if (this._selected !== id) return;
      // The chooser goes back to the profile still shown.
      this._selected = this._selectedValue();
      this._message = { kind: "error", text: this._t(err && err.code === "profile_unknown" ? "profile_gone" : "load_failed") };
      this._render();
      return;
    }
    if (this._selected !== id) return; // another profile was chosen meanwhile
    this._take(res);
  }

  // The chooser's value for what the editor shows.
  _selectedValue() {
    if (this._isPour) return this._pour.loaded ? `pour:${this._pour.loaded.id}` : EDITOR_NEW;
    return this._loaded ? (this._isNew ? EDITOR_NEW : this._loaded.id) : null;
  }

  // Opens a chooser value: a pump profile's id or "pour:<id>". The dialog
  // may be newer than the editor's lists (made elsewhere): they are fetched
  // again first. Whatever goes wrong, the open profile stays; and anything
  // the user did meanwhile (another choice or action, an edit) wins.
  async _go(value) {
    const pour = String(value).startsWith("pour:");
    const open = () => (pour ? this._pLoad(String(value).slice(5)) : this._load(value));
    if (this._listed(value)) {
      open();
      return;
    }
    const seq = this._actionSeq;
    const content = () => (this._isPour ? this._pSnapshot() : JSON.stringify(definitionFromDraft(this._draft)));
    const before = content();
    const [list, pours, recipes] = await Promise.all([
      this._ws("profile/list").catch(() => null), this._pFetchList(), this._pFetchRecipes(),
    ]);
    if (seq !== this._actionSeq || this._busy || (this._dirty && content() !== before)) return;
    const failed = !list || (pour && !pours);
    if (!failed) {
      this._list = list;
      this._pourList = pours || this._pourList;
      if (recipes) this._recipesAnswer = recipes;
      if (this._listed(value)) {
        open();
        return;
      }
    }
    this._message = { kind: "error", text: this._t(failed ? "load_failed" : "profile_gone") };
    this._render();
  }

  // The list entry of a chooser value, or null.
  _listed(value) {
    const v = String(value);
    const pour = v.startsWith("pour:");
    const list = (pour ? this._pourList : this._list) || {};
    return (list.profiles || []).find((p) => p.id === (pour ? v.slice(5) : v)) || null;
  }

  // The name on the chooser button: the open profile's, a new one's marked.
  _pickName() {
    const pour = this._isPour;
    if (this._isNew) {
      const name = pour ? (this._pour.draft.name || this._t("new_label_pour")) : (this._draft.data.label || this._t("new_label"));
      return `${name} (${this._t("new_unsaved")})`;
    }
    const open = this._selected == null ? null : this._listed(this._selected);
    if (open) return open.name;
    return (pour ? this._pour.loaded && this._pour.loaded.name : this._loaded && this._loaded.label) || "";
  }

  // A profile as the server has it: the draft starts from its definition.
  _take(res, carry = null) {
    this._kind = "pump";
    this._pour = null;
    // Answers for the draft before (validate, preview) no longer apply.
    this._token++;
    if (this._timer) clearTimeout(this._timer);
    this._timer = null;
    this._loaded = res;
    this._selected = res.id;
    this._fullFlow = res.full_flow ?? null;
    this._pumpMin = Number(res.pump_min) || 0;
    this._modelMin = res.model_min ?? null;
    // 1.2.0a1: only with a working pressure sensor the keys exist.
    this._pressureSensor = res.pressure_sensor === true;
    this._maxPressure = res.max_pressure != null ? Number(res.max_pressure) : null;
    this._draft = draftFromDefinition(res.draft);
    // Ids of the stored phases and exits by position (recipe hints).
    this._storedUids = draftUidsAt(this._draft);
    this._baseline = JSON.stringify(definitionFromDraft(this._draft));
    this._hints = carry ? [] : this._hintsFor(res.recipe_overrides, this._storedUids);
    if (carry) {
      // Unsaved changes carried over to a copy (duplicate while modified).
      this._draft = { ...carry, data: { ...carry.data, label: res.draft.label } };
    }
    this._errors = [];
    this._preview = res.preview ? { profile: res.preview, pump_min: res.pump_min, auto_stop_target: res.auto_stop_target, stop_switch: !!res.stop_switch } : null;
    // 1.0.0b3: a machine switch is configured (the last phase's weight/ratio
    // exits then end the shot: a note at them).
    this._stopSwitch = !!res.stop_switch;
    this._previewUids = carry ? [] : this._draft.phases.map((p) => p.uid);
    const first = this._draft.phases[0];
    this._open = first ? first.uid : null;
    this._render();
    if (carry) this._schedule();
    else this._checkOpen();
  }

  // An own profile that was just opened is checked at once, so that a stored
  // problem (a repeated exit) shows at its row. The draft stays clean.
  async _checkOpen() {
    if (!this._draft || !this._loaded || this._loaded.builtin) return;
    const token = this._token;
    const id = this._loaded.id;
    let res;
    try {
      res = await this._ws("profile/validate", { profile: definitionFromDraft(this._draft), profile_id: id });
    } catch (_err) {
      return; // connection lost: the first change checks again
    }
    if (token !== this._token || !this._loaded || this._loaded.id !== id) return;
    this._errors = (res && res.errors) || [];
    this._render();
  }

  // ------------------------------------------------- validate + preview

  _changed() {
    this._message = this._message && this._message.kind === "conflict" ? this._message : null;
    this._render();
    this._schedule();
  }

  _schedule() {
    // An answer still on its way is for an older draft.
    this._token++;
    if (this._timer) clearTimeout(this._timer);
    this._timer = setTimeout(() => {
      this._timer = null;
      this._refresh();
    }, this._debounceMs);
  }

  async _refresh() {
    if (!this._draft || !this._loaded) return;
    const token = ++this._token;
    const profile = definitionFromDraft(this._draft);
    const uids = this._draft.phases.map((p) => p.uid);
    const id = this._loaded.id;
    const own = !this._loaded.builtin;
    let preview = null;
    let errors = null;
    try {
      [preview, errors] = await Promise.all([
        // 1.0.0b4: the id tells a built-in's draft (stops at the Brew
        // Ratio) from an own one (by hand without a stop exit).
        this._ws("profile/preview", { profile, profile_id: id }),
        own ? this._ws("profile/validate", { profile, profile_id: id }) : Promise.resolve({ errors: [] }),
      ]);
    } catch (_err) {
      return; // connection lost: the next change tries again
    }
    if (token !== this._token) return;
    if (preview && preview.profile) {
      this._preview = { profile: preview.profile, pump_min: preview.pump_min, auto_stop_target: preview.auto_stop_target, stop_switch: !!preview.stop_switch };
      this._previewUids = uids;
      this._fullFlow = preview.full_flow ?? null;
      this._pumpMin = Number(preview.pump_min) || 0;
      this._modelMin = preview.model_min ?? null;
      this._pressureSensor = preview.pressure_sensor === true;
      this._maxPressure = preview.max_pressure != null ? Number(preview.max_pressure) : null;
    }
    this._errors = (errors && errors.errors) || [];
    this._render();
  }

  // ------------------------------------------------------------ actions

  _phase(uid) {
    return this._draft ? this._draft.phases.find((p) => p.uid === uid) : null;
  }

  _phaseIndex(uid) {
    return this._draft ? this._draft.phases.findIndex((p) => p.uid === uid) : -1;
  }

  // Every user action goes through here (also from the tests).
  _act(action, d = {}, value = undefined) {
    const ro = this._readOnly;
    const ph = d.uid ? this._phase(d.uid) : null;
    // A choice still waiting for the lists gives way to these (see ``_go``).
    if (["choose", "new", "save", "duplicate", "delete-ok", "reload"].includes(action)) this._actionSeq++;
    switch (action) {
      case "choose":
        if (!value || value === this._selected || value === EDITOR_NEW) return;
        if (!ro && this._dirty) {
          // The one question besides delete: unsaved changes would go.
          this._confirm = { kind: "switch", to: value };
          this._render(true);
          return;
        }
        this._go(value);
        return;
      case "switch-keep":
        this._confirm = null;
        this._render();
        return;
      case "switch-discard": {
        const to = this._confirm && this._confirm.to;
        this._confirm = null;
        if (to === EDITOR_NEW) this._askKind();
        else if (to) this._go(to);
        return;
      }
      case "new":
        if (this._busy || !this._loaded) return;
        if (!ro && this._dirty) {
          // As a profile change: unsaved changes would go.
          this._confirm = { kind: "switch", to: EDITOR_NEW };
          this._render(true);
          return;
        }
        this._askKind();
        return;
      case "pick-pump":
        this._confirm = null;
        this._startNew();
        return;
      case "pick-pour":
        this._confirm = null;
        this._pStartNew();
        return;
      case "confirm-cancel":
        this._confirm = null;
        this._render(true);
        return;
      case "p-set":
        this._pSet(d, value);
        this._render();
        return;
      case "p-add":
        this._pAdd();
        return;
      case "p-remove":
        this._pRemove(d.uid);
        return;
      case "expand":
        this._open = this._open === d.uid ? null : d.uid;
        this._render();
        return;
      case "tap-phase": {
        // The preview's phases by identity: after a reorder the drawn
        // section still belongs to the phase it was drawn for.
        const uid = this._previewUids[Number(d.index)];
        const p = uid ? this._phase(uid) : null;
        if (!p) return;
        // A second tap on the selected phase folds it and clears the selection.
        if (this._open === p.uid) {
          this._open = null;
          this._render();
          return;
        }
        this._open = p.uid;
        this._render();
        this._scrollTo(p.uid);
        return;
      }
      case "save":
        this._save();
        return;
      case "duplicate":
        if (this._isNew) return;
        this._duplicate();
        return;
      case "delete":
        if (ro || this._isNew) return;
        this._confirm = { kind: "delete" };
        this._render(true);
        return;
      case "delete-cancel":
        this._confirm = null;
        this._render();
        return;
      case "delete-ok":
        this._delete();
        return;
      case "reload":
        if (this._isPour) this._pReload();
        else this._load(this._selected);
        return;
      default:
        break;
    }
    // No edits while a save is on its way (they would be lost).
    if (ro || !this._draft || this._busy) return;
    const lim = this._limits;
    switch (action) {
      case "label":
        // Already taken over while typing: nothing to redraw.
        if (this._draft.data.label === String(value ?? "")) return;
        this._draft.data.label = String(value ?? "");
        break;
      case "phase-name":
        if (!ph || ph.raw.name === String(value ?? "")) return;
        ph.raw.name = String(value ?? "");
        break;
      case "pump-mode": {
        if (!ph) return;
        const mode = editorPumpMode(ph.raw);
        if (mode === d.value) return;
        if (mode === "power") ph.lastPower = editorPower(ph.raw);
        if (mode === "flow") ph.lastFlow = ph.raw.pump && ph.raw.pump.flow;
        if (mode === "pressure") ph.lastPressure = ph.raw.pump.pressure;
        // A pressure cap goes along between power and flow; a pressure phase keeps none.
        const cap = editorCap(ph.raw);
        if (mode === "power" || mode === "flow") ph.lastCap = cap;
        else if (mode === "pressure") ph.lastFlowLimit = ph.raw.pump.flow;
        const carried = mode === "pressure" || mode === "pause" ? ph.lastCap ?? null : cap;
        if (d.value === "pause") {
          ph.raw.pump = { target: "pause" };
          // A pause ends only by time: other exits go, a time stays or starts at 5 s.
          ph.targets = [];
          if (!ph.time) {
            ph.time = true;
            ph.raw.duration = 5;
          }
          ph.order = ["time"];
        }
        else if (d.value === "pressure") {
          ph.raw.pump = { target: "pressure", pressure: Number.isFinite(ph.lastPressure) ? ph.lastPressure : this._pressureStart() };
        } else if (d.value === "flow") {
          ph.raw.pump = { target: "flow", flow: Number.isFinite(ph.lastFlow) ? ph.lastFlow : 2 };
          if (carried != null) ph.raw.pump.pressure = carried;
        } else {
          ph.raw.pump = Number.isFinite(ph.lastPower) && ph.lastPower >= 0 ? ph.lastPower : 100;
          if (carried != null) ph.raw.pump = { target: "power", power: ph.raw.pump, pressure: carried };
        }
        this._dropUnfit();
        break;
      }
      case "cap-toggle": {
        // The pressure cap of a power or flow phase: on starts at the machine maximum.
        const mode = ph && editorPumpMode(ph.raw);
        if (mode !== "power" && mode !== "flow") return;
        ph.raw.pump = editorWithCap(ph.raw, editorCap(ph.raw) == null ? this._capStart() : null);
        break;
      }
      case "flimit-toggle": {
        // The flow limit of a pressure phase.
        if (!ph || editorPumpMode(ph.raw) !== "pressure") return;
        const next = { ...ph.raw.pump };
        if (next.flow == null) next.flow = Number.isFinite(ph.lastFlowLimit) && ph.lastFlowLimit > 0 ? ph.lastFlowLimit : 2;
        else {
          ph.lastFlowLimit = next.flow;
          delete next.flow;
        }
        ph.raw.pump = next;
        break;
      }
      case "transition": {
        if (!ph) return;
        const tr = ph.raw.transition && typeof ph.raw.transition === "object" ? { ...ph.raw.transition } : {};
        tr.type = value ?? d.value;
        // From "instant" (0 s) to a curve: a curve needs a duration.
        if (tr.type !== "instant" && !(Number(tr.duration) > 0)) tr.duration = 2;
        if (tr.duration == null) tr.duration = 0;
        ph.raw.transition = tr;
        break;
      }
      case "op": {
        const t = ph && ph.targets.find((x) => x.tuid === d.tuid);
        if (!t) return;
        // Two flow exits are one "≥" and one "≤": the other's operator is taken.
        if (t.raw.type === "flow" && this._otherFlows(ph, t.tuid).some((f) => (f.raw.operator || "gte") === d.value)) return;
        t.raw.operator = d.value;
        break;
      }
      case "target-type": {
        const t = ph && ph.targets.find((x) => x.tuid === d.tuid);
        if (!t || t.raw.type === d.value) return;
        const order = this._exitOrder(ph);
        if (d.value === "time") {
          // The exit becomes the phase's time exit (one at most; "≥" only),
          // in the same row.
          if (ph.time) return;
          ph.targets = ph.targets.filter((x) => x.tuid !== d.tuid);
          ph.time = true;
          ph.raw.duration = 30;
          ph.order = order.map((k) => (k === d.tuid ? "time" : k));
          this._dropUnfit();
          break;
        }
        // One weight and one ratio exit per phase, two flow exits at most.
        if (this._typeTaken(ph, d.value, d.tuid)) return;
        t.raw.type = d.value;
        if (d.value === "flow") this._flowOperator(ph, t);
        const v = Number(t.raw.value);
        const max = d.value === "volumetric" ? lim.weight_max : d.value === "flow" ? lim.flow_max : d.value === "pressure" ? lim.pressure_max : lim.ratio_max;
        if (!Number.isFinite(v) || v > max || (d.value === "volumetric" && v < (lim.weight_min ?? 1)) || (d.value === "pressure" && v < lim.pressure_min)) {
          t.raw.value = d.value === "volumetric" ? 36 : d.value === "flow" ? 1 : d.value === "pressure" ? this._pressureStart() : 2;
        }
        if (d.value === "flow") this._flowBand(ph, t);
        break;
      }
      case "add-exit": {
        // The first free type (weight, ratio, flow, time), as the last row.
        const next = ph && this._nextExit(ph);
        if (!next) return;
        const order = this._exitOrder(ph);
        if (next.type === "time") {
          ph.time = true;
          ph.raw.duration = 30;
          ph.order = [...order, "time"];
        } else {
          const tuid = editorId("t");
          const nt = { tuid, raw: { type: next.type, operator: next.operator, value: EDITOR_DEFAULT_VALUE[next.type] } };
          ph.targets.push(nt);
          if (next.type === "flow") this._flowBand(ph, nt);
          ph.order = [...order, tuid];
        }
        break;
      }
      case "remove-exit":
        // A phase keeps at least one exit.
        if (!ph || this._exitCount(ph) <= 1) return;
        ph.targets = ph.targets.filter((t) => t.tuid !== d.tuid);
        this._dropUnfit();
        break;
      case "remove-time":
        if (!ph || !ph.time || this._exitCount(ph) <= 1 || this._isPause(ph)) return;
        ph.time = false;
        delete ph.raw.duration;
        this._dropUnfit();
        break;
      case "time-type": {
        // The time exit becomes a weight, flow or ratio exit.
        if (!ph || !ph.time || this._isPause(ph) || d.value === "time" || !(EDITOR_TARGETS.includes(d.value) || (d.value === "pressure" && this._pressureOffered()))) return;
        if (ph.targets.length >= lim.targets_max || this._typeTaken(ph, d.value, null)) return;
        const order = this._exitOrder(ph);
        const tuid = editorId("t");
        ph.time = false;
        delete ph.raw.duration;
        const nt = { tuid, raw: { type: d.value, operator: "gte", value: d.value === "pressure" ? this._pressureStart() : EDITOR_DEFAULT_VALUE[d.value] } };
        // Stored targets keep the display order: the new one goes after the
        // targets shown before the time row.
        ph.targets.splice(this._targetsBefore(ph, order, "time"), 0, nt);
        if (d.value === "flow") {
          this._flowOperator(ph, nt);
          this._flowBand(ph, nt);
        }
        ph.order = order.map((k) => (k === "time" ? tuid : k));
        this._dropUnfit();
        break;
      }
      case "add-phase": {
        if (this._draft.phases.length >= lim.phases_max) return;
        const n = this._draft.phases.length + 1;
        const p = { uid: editorId("p"), raw: { name: this._t("phase_default", { n }), duration: 30, pump: 100 }, targets: [], hadTargets: false, time: true };
        this._draft.phases.push(p);
        this._open = p.uid;
        break;
      }
      case "remove-phase":
        if (!ph || this._draft.phases.length <= 1) return;
        this._draft.phases = this._draft.phases.filter((p) => p.uid !== d.uid);
        this._dropUnfit();
        if (this._open === d.uid) this._open = null;
        break;
      case "move-up":
      case "move-down": {
        const i = this._phaseIndex(d.uid);
        const j = action === "move-up" ? i - 1 : i + 1;
        if (i < 0 || j < 0 || j >= this._draft.phases.length) return;
        this._draft.phases = editorMove(this._draft.phases, i, j);
        this._announceMove(d.uid);
        break;
      }
      case "reorder": {
        const moved = this._draft.phases[Number(d.from)];
        this._draft.phases = editorMove(this._draft.phases, Number(d.from), Number(d.to));
        if (moved) this._announceMove(moved.uid);
        break;
      }
      case "step":
      case "set":
        if (!this._setNumber(ph, d, action === "step" ? Number(d.dir) : null, value)) return;
        break;
      case "param":
        if (!ph) return;
        this._toggleParam(d.uid, d.field, d.tuid || null);
        break;
      default:
        return;
    }
    this._changed();
  }

  // For screen readers: where a moved phase is now.
  _announceMove(uid) {
    const i = this._phaseIndex(uid);
    const ph = this._phase(uid);
    if (!ph) return;
    const name = ph.raw.name && String(ph.raw.name).trim() ? ph.raw.name : this._t("phase_default", { n: i + 1 });
    this._announce = this._t("moved", { name, n: i + 1 });
  }

  // Number fields: "power", "flow", "duration", "tduration", "target".
  _numberSpec(ph, d) {
    const lim = this._limits;
    if (d.field === "power") {
      return {
        get: () => editorPower(ph.raw),
        set: (v) => { ph.raw.pump = typeof ph.raw.pump === "object" && ph.raw.pump ? { ...ph.raw.pump, power: v } : v; },
        step: 5, min: 0, max: lim.power_max, digits: 0,
      };
    }
    // 1.2.0a1: the limits of the pressure fields are the server's (``limits``).
    if (d.field === "pressure") {
      return { get: () => ph.raw.pump && ph.raw.pump.pressure, set: (v) => { ph.raw.pump = { ...(ph.raw.pump || {}), target: "pressure", pressure: v }; }, step: lim.pressure_step, min: lim.pressure_min, max: lim.pressure_max, digits: 1 };
    }
    if (d.field === "cap") {
      return { get: () => editorCap(ph.raw), set: (v) => { ph.raw.pump = editorWithCap(ph.raw, v); }, step: lim.pressure_step, min: lim.pressure_min, max: lim.pressure_max, digits: 1 };
    }
    if (d.field === "flimit") {
      return { get: () => ph.raw.pump && ph.raw.pump.flow, set: (v) => { ph.raw.pump = { ...(ph.raw.pump || {}), flow: v }; }, step: 0.1, min: 0.1, max: lim.flow_max, digits: 1 };
    }
    if (d.field === "flow") {
      return { get: () => ph.raw.pump && ph.raw.pump.flow, set: (v) => { ph.raw.pump = { ...(ph.raw.pump || {}), target: "flow", flow: v }; }, step: 0.1, min: 0.1, max: lim.flow_max, digits: 1 };
    }
    // > 0 like the server: 0.5 s steps from 0.5 s.
    if (d.field === "duration") return { get: () => ph.raw.duration, set: (v) => { ph.raw.duration = v; }, step: 0.5, min: 0.5, max: lim.duration_max, digits: 1 };
    if (d.field === "tduration") {
      return {
        get: () => ph.raw.transition && ph.raw.transition.duration,
        set: (v) => { ph.raw.transition = { ...(ph.raw.transition || { type: "linear" }), duration: v }; },
        step: 0.5, min: 0, max: lim.duration_max, digits: 1,
      };
    }
    if (d.field === "target") {
      const t = ph.targets.find((x) => x.tuid === d.tuid);
      if (!t) return null;
      const type = t.raw.type;
      const spec = type === "flow" ? { min: 0, step: 0.1, max: lim.flow_max, digits: 1 }
        : type === "pressure" ? { min: lim.pressure_min, step: lim.pressure_step, max: lim.pressure_max, digits: 1 }
        : type === "ratio" ? { min: 0, step: 0.1, max: lim.ratio_max, digits: 1 }
          : { min: lim.weight_min ?? 1, step: 0.5, max: lim.weight_max, digits: 1 };
      return { get: () => t.raw.value, set: (v) => { t.raw.value = v; }, ...spec };
    }
    return null;
  }

  // A stepper press (dir ±1) or a typed value: true if the draft changed.
  _setNumber(ph, d, dir, typed) {
    if (!ph) return false;
    const spec = this._numberSpec(ph, d);
    if (!spec) return false;
    let v;
    if (dir != null) {
      const base = Number(spec.get());
      const start = Number.isFinite(base) ? base : spec.min;
      v = Math.round((start + dir * spec.step) / spec.step) * spec.step;
      v = Math.min(spec.max, Math.max(spec.min, v));
      v = Number(v.toFixed(3));
    } else {
      const text = String(typed ?? "").trim().replace(",", ".");
      v = text === "" ? null : Number(text);
      if (v !== null && !Number.isFinite(v)) v = text; // shown as an error by the server
    }
    if (v === spec.get()) return false;
    spec.set(v);
    return true;
  }

  // "adjustable in recipe": on keeps (or brings back) the value's key.
  _toggleParam(uid, field, tuid) {
    const d = this._draft;
    const at = d.params.findIndex((p) => p.uid === uid && p.field === field && (p.tuid || null) === tuid);
    const memo = `${uid}|${field}|${tuid || ""}`;
    if (at >= 0) {
      if (d.params[at].key) d.keys[memo] = d.params[at].key;
      d.params.splice(at, 1);
    } else {
      d.params.push({ key: d.keys[memo] || null, uid, field, tuid });
    }
  }

  // Parameters whose field is gone (pump mode changed, exit or phase
  // removed) are dropped.
  _dropUnfit() {
    const d = this._draft;
    d.params = d.params.filter((p) => editorParamFits(d, p));
  }

  _hasParam(uid, field, tuid = null) {
    return !!this._draft && this._draft.params.some((p) => p.uid === uid && p.field === field && (p.tuid || null) === tuid);
  }

  // ------------------------------------------------- save / copy / delete

  // "New": which kind of profile (decision D94; the kind is fixed after).
  _askKind() {
    this._confirm = { kind: "newkind" };
    this._render(true);
  }

  // Back to the stored version of the open pour-over profile.
  async _pReload() {
    await this._loadList(false);
    const cur = this._pour && this._pour.loaded;
    const now = cur ? ((this._pourList && this._pourList.profiles) || []).find((p) => p.id === cur.id) : null;
    if (now) this._pShow(now);
  }

  async _save() {
    if (this._isPour) {
      await this._pSave();
      return;
    }
    if (!this._canSave) return;
    this._busy = true;
    this._message = { kind: "info", text: this._t("saving") };
    this._render();
    let res;
    try {
      // A new profile (1.0.0b4): no id, stored as a new one.
      res = await this._ws("profile/save", {
        profile_id: this._loaded.id ?? null,
        revision: this._loaded.revision ?? null,
        profile: definitionFromDraft(this._draft),
      });
    } catch (err) {
      this._busy = false;
      this._message = err && err.code === "revision_conflict"
        ? { kind: "conflict", text: this._t("conflict") }
        : { kind: "error", text: `${this._t("failed")}${err && err.message ? `: ${err.message}` : ""}` };
      this._render();
      return;
    }
    this._busy = false;
    if (!res.saved) {
      this._errors = res.errors || [];
      this._message = null;
      this._render();
      return;
    }
    const open = this._phaseIndex(this._open);
    this._take(res);
    const reopened = this._draft.phases[open];
    if (reopened) this._open = reopened.uid;
    this._message = { kind: "info", text: this._t("saved") };
    this._render();
    this._loadList(false);
  }

  // 1.0.0b4 "New": an own profile from scratch, empty (no phase), with a
  // free name; stored by Save (profile/save without an id) once it has a
  // phase. Nothing is sent to the server before.
  _startNew() {
    if (this._busy || !this._loaded) return;
    const res = {
      id: null,
      label: null,
      builtin: false,
      revision: null,
      copyable: false,
      recipes: [],
      recipe_overrides: null,
      draft: { label: this._newLabel(), phases: [], x_format: PROFILE_FORMAT },
      preview: null,
      pump_min: this._pumpMin,
      full_flow: this._fullFlow,
      model_min: this._modelMin,
      auto_stop_target: false,
      stop_switch: this._stopSwitch,
      limits: this._loaded.limits,
    };
    this._selected = EDITOR_NEW;
    this._message = null;
    this._take(res);
    this._selected = EDITOR_NEW;
    this._schedule(); // the validation names the missing phase
    this._render();
  }

  async _duplicate() {
    if (this._isPour) {
      await this._pDuplicate();
      return;
    }
    if (this._busy || !this._loaded || this._loaded.copyable === false) return;
    this._busy = true;
    this._render();
    const carry = !this._readOnly && this._dirty ? this._draft : null;
    let res;
    try {
      res = await this._ws("profile/duplicate", { profile: this._loaded.id });
    } catch (err) {
      this._busy = false;
      this._message = { kind: "error", text: `${this._t("failed")}${err && err.message ? `: ${err.message}` : ""}` };
      this._render();
      return;
    }
    this._busy = false;
    this._take(res, carry);
    await this._loadList(false);
  }

  async _delete() {
    if (this._isPour) {
      await this._pDelete();
      return;
    }
    if (this._readOnly || this._busy) return;
    this._busy = true;
    this._render();
    try {
      await this._ws("profile/delete", { profile: this._loaded.id });
    } catch (err) {
      this._busy = false;
      this._confirm = false;
      const names = (this._loaded.recipes || []).length ? this._loaded.recipes : String((err && err.message) || "").split(", ");
      this._message = err && err.code === "profile_in_recipe"
        ? { kind: "error", text: this._t(names.length === 1 ? "err_in_recipe_one" : "err_in_recipe", { names: names.join(", ") }) }
        : { kind: "error", text: `${this._t("failed")}${err && err.message ? `: ${err.message}` : ""}` };
      this._render();
      return;
    }
    this._busy = false;
    this._confirm = false;
    this._selected = null;
    await this._loadList(true);
  }

  // ---------------------------------------------------------- events

  _onEvent(ev, kind) {
    const el = ev.target && ev.target.closest ? ev.target.closest("[data-action]") : null;
    if (!el) return;
    const action = el.dataset.action;
    const text = ["label", "phase-name", "p-set"].includes(action);
    const field = action === "set";
    if (kind === "input") {
      // Typing: the draft follows without a redraw (the field keeps its
      // focus and caret); validation and preview after a pause.
      if (action === "p-set") {
        if (this._busy) return;
        this._pSet({ ...el.dataset }, el.value);
        this._render();
        return;
      }
      if (!text || this._readOnly || !this._draft || this._busy) return;
      if (action === "label") this._draft.data.label = el.value;
      else {
        const ph = this._phase(el.dataset.uid);
        if (ph) ph.raw.name = el.value;
      }
      // The header (Save, "modified") follows at once; the field itself
      // is not rebuilt while it has the focus (``_render`` patches).
      this._render();
      this._schedule();
      return;
    }
    if (kind === "change") {
      if (text || field) this._act(action, { ...el.dataset }, el.value);
      return;
    }
    if (text || field || action === "drag") return;
    ev.stopPropagation();
    // The steppers' presses (tap, hold, keyboard) are StepHold's.
    if (action === "step") return;
    this._act(action, { ...el.dataset });
  }

  _onKey(ev) {
    const el = ev.target && ev.target.closest ? ev.target.closest('[data-action="drag"]') : null;
    if (!el || (ev.key !== "ArrowUp" && ev.key !== "ArrowDown")) return;
    ev.preventDefault();
    this._act(ev.key === "ArrowUp" ? "move-up" : "move-down", { uid: el.dataset.uid });
    this._focusHandle(el.dataset.uid);
  }

  _focusHandle(uid) {
    const h = this.shadowRoot.querySelector && this.shadowRoot.querySelector(`[data-action="drag"][data-uid="${uid}"]`);
    if (h && h.focus) h.focus();
  }

  // Drag a phase by its handle: the row follows the pointer; on release it
  // lands where its middle is (editorDropIndex).
  _onPointerDown(ev) {
    const handle = ev.target && ev.target.closest ? ev.target.closest('[data-action="drag"]') : null;
    if (!handle || this._readOnly) return;
    const rowsEls = Array.from(this.shadowRoot.querySelectorAll(".phase"));
    const rows = rowsEls.map((r) => { const b = r.getBoundingClientRect(); return { top: b.top, height: b.height }; });
    const from = this._phaseIndex(handle.dataset.uid);
    if (from < 0) return;
    ev.preventDefault();
    this._dragStart(from, ev.clientY, rows, rowsEls[from]);
    // On the window: the drag survives anything happening to the handle.
    const move = (e) => this._dragMove(e.clientY);
    const off = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      this._dragOff = null;
    };
    const up = () => {
      off();
      this._dragEnd();
    };
    this._dragOff = off;
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
  }

  _dragStart(from, y, rows, el = null) {
    this._drag = { from, y0: y, rows, dy: 0, el };
    if (el && el.classList) el.classList.add("dragging");
  }

  _dragMove(y) {
    const g = this._drag;
    if (!g) return;
    g.dy = y - g.y0;
    if (g.el && g.el.style) g.el.style.transform = `translateY(${g.dy}px)`;
  }

  _dragEnd() {
    const g = this._drag;
    this._drag = null;
    // The drag was the press: the new order is drawn at once.
    this._endTap();
    if (!g) return;
    if (g.el && g.el.style) g.el.style.transform = "";
    if (g.el && g.el.classList) g.el.classList.remove("dragging");
    const to = editorDropIndex(g.rows, g.from, g.dy);
    if (to !== g.from) this._act("reorder", { from: g.from, to });
    // Redraws held back during the drag (an answer arrived) happen now.
    this._render();
  }

  _scrollTo(uid) {
    const el = this.shadowRoot.querySelector && this.shadowRoot.querySelector(`.phase[data-uid="${uid}"]`);
    if (el && el.scrollIntoView) el.scrollIntoView({ block: "nearest", behavior: reducedMotion() ? "auto" : "smooth" });
  }

  // ---------------------------------------------------------- errors

  // Errors of the draft at a path (exact) or under it (prefix + "." / "[").
  _errorAt(path, under = false) {
    return this._errors.find((e) => e.path === path || (under && (e.path.startsWith(`${path}.`) || e.path.startsWith(`${path}[`))));
  }

  _errorText(err, unit = "") {
    if (!err) return "";
    const p = err.params || {};
    const u = unit ? ` ${unit}` : "";
    switch (err.code) {
      case "required": return this._t("err_required");
      case "number": return this._t("err_number");
      case "range":
        return this._t(p.min_open ? "err_range_open" : "err_range", { min: this._num(p.min), max: this._num(p.max), unit: u });
      case "too_long": return this._t("err_too_long", { max: p.max });
      case "too_many": return this._t("err_too_many", { max: p.max });
      case "too_few": return this._t("err_too_few");
      case "reserved": return this._t("err_reserved");
      case "taken": return this._t("err_taken");
      case "stage2": return this._t("err_stage2");
      case "param": return this._t("err_param");
      case "no_exit": return this._t("err_no_exit");
      case "pause_no_time": return this._t("err_pause_no_time");
      case "pause_time_only": return this._t("err_pause_time_only");
      case "duplicate": return this._t("err_duplicate");
      default: return this._t("err_invalid");
    }
  }

  // A field's error, in a slot that stays in place (patched while typing).
  _errHtml(err, unit = "", slot = "") {
    const inner = err
      ? `<span class="err" role="alert" data-role="error" data-path="${escapeHtml(err.path)}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON_ALERT}"></path></svg>${escapeHtml(this._errorText(err, unit))}</span>`
      : "";
    return `<span class="slot" data-patch="err-${escapeHtml(slot)}">${inner}</span>`;
  }

  // The chosen recipe's value for a field, under it (the field keeps the
  // profile's stored value).
  _hintHtml(uid, field, tuid, unit) {
    const h = this._hints.find((x) => x.uid === uid && x.field === field && (x.tuid || null) === (tuid || null));
    if (!h) return "";
    const value = `${this._num(h.value, 2)}${unit ? ` ${unit}` : ""}`;
    return `<span class="hint ov" data-role="override">${escapeHtml(this._t("override_hint", { recipe: h.recipe, value }))}</span>`;
  }

  // Where an error belongs, for people (errors without a field of their own).
  _pathLabel(path) {
    const m = /^phases\[(\d+)\]/.exec(path);
    if (m) {
      const ph = this._draft && this._draft.phases[Number(m[1])];
      const name = ph && ph.raw.name && String(ph.raw.name).trim() ? ph.raw.name : this._t("phase_default", { n: Number(m[1]) + 1 });
      return path.includes(".valve") ? `${name} · ${this._t("valve")}` : name;
    }
    if (path.startsWith("x_params")) return this._t("recipe_values");
    if (path === "label") return this._t("name");
    return path || this._t("profile");
  }

  // ---------------------------------------------------------- render

  // A text field of the card has the focus (typing).
  _textFocused() {
    const a = this.shadowRoot && this.shadowRoot.activeElement;
    return !!a && a.localName === "input" && a.type === "text";
  }

  // A tap starts: until its click is through, the card is not rebuilt.
  _pointerStart(ev) {
    // What the finger is on: never replaced before its click. A second
    // finger while a tap is under way changes nothing (the first counts).
    if (this._tap) return;
    this._pointerDown = true;
    this._pointerTarget = ev && ev.target ? ev.target : null;
    const tap = { timer: null };
    const finish = () => {
      this._endTap();
      // After the click's own handlers (one frame later).
      requestAnimationFrame(() => this._settle());
    };
    // However long the press: the click follows the pointerup; without
    // one (a drag, a scroll) shortly after the pointerup.
    const up = () => {
      clearTimeout(tap.timer);
      tap.timer = setTimeout(finish, 300);
    };
    tap.off = () => {
      window.removeEventListener("pointerup", up, true);
      window.removeEventListener("click", finish, true);
      window.removeEventListener("pointercancel", finish, true);
      clearTimeout(tap.timer);
    };
    this._tap = tap;
    window.addEventListener("pointerup", up, true);
    window.addEventListener("click", finish, true);
    window.addEventListener("pointercancel", finish, true);
  }

  // The tap is over (click, cancel, drag end, page left).
  _endTap() {
    if (this._tap) this._tap.off();
    this._tap = null;
    this._pointerDown = false;
    this._pointerTarget = null;
  }

  // The full redraw held back while typing, once nothing is in the way:
  // no text field focused, no tap under way, no open dropdown.
  _settle() {
    if (!this._patched || this._pointerDown || this._textFocused()) return;
    const a = this.shadowRoot && this.shadowRoot.activeElement;
    if (a && a.localName === "select") return; // its change redraws
    this._render();
  }

  _render(force = false) {
    const root = this.shadowRoot;
    if (!root) return;
    const pick = this._profilePick;
    // The open profile dialog stays untouched by redraws; the card is drawn
    // when it closes. Without the card's content there is no chooser left.
    if (this._loaded && this._draft) {
      if (this.appendChild && pick.parentNode !== this) {
        pick.setAttribute("slot", "profile-pick");
        this.appendChild(pick);
      }
      const ready = this._state === "idle";
      if (!ready && pick.isOpen) pick._closePicker();
      pick.sync(this);
      if (pick.isOpen) return;
    }
    // While a phase is dragged the rows stay as they are (redrawn at the end).
    if (this._drag && !force) return;
    const html = `<style>${CoffeeAssistantProfileEditor.styles}</style><ha-card>${this._bodyHtml()}</ha-card>`;
    if (html === this._html) return;
    // ``force``: a confirmation must show even while a field has the focus.
    // A tap under way (a field's change fires as the finger goes down):
    // patch around the element under the finger, rebuild after its click.
    if (!force && (this._textFocused() || this._pointerDown) && typeof document.createElement === "function") {
      // Typing: rebuilding the card would take the field away (on phones
      // the keyboard closes). Only the parts that show results (badges,
      // messages, errors, preview, closed rows) are replaced; the rest is
      // redrawn once the focus has left the text fields.
      this._patch(html);
      return;
    }
    this._patched = false;
    this._html = html;
    // Keep the focus (and caret) of a field across the redraw.
    const active = root.activeElement;
    const key = active && active.dataset ? active.dataset.focus : null;
    const sel = key && active.selectionStart != null ? [active.selectionStart, active.selectionEnd] : null;
    root.innerHTML = html;
    if (key && root.querySelector) {
      const el = root.querySelector(`[data-focus="${key}"]`);
      if (el && el.focus) {
        el.focus();
        if (sel && el.setSelectionRange) {
          try { el.setSelectionRange(sel[0], sel[1]); } catch (_e) { /* not a text field */ }
        }
      }
    }
  }

  _patch(html) {
    this._patched = true;
    this._html = null;
    const tpl = document.createElement("template");
    tpl.innerHTML = html;
    const fresh = tpl.content || tpl;
    if (!fresh.querySelectorAll) return;
    const root = this.shadowRoot;
    const active = root.activeElement;
    const pressed = this._pointerTarget;
    for (const el of fresh.querySelectorAll("[data-patch]")) {
      const old = root.querySelector(`[data-patch="${el.dataset.patch}"]`);
      if (!old || old.contains(active) || (pressed && old.contains(pressed))) continue;
      if (old.outerHTML !== el.outerHTML) old.replaceWith(el.cloneNode(true));
    }
    this._patched = true;
    this._html = null;
  }

  _bodyHtml() {
    if (!this._hass || !this._config) return "";
    if (this._state === "noscale") return `<div class="state">${escapeHtml(this._t("no_scale"))}</div>`;
    if (this._state === "error") return `<div class="state">${escapeHtml(this._t("load_failed"))}</div>`;
    if (!this._list || !this._loaded || !this._draft) return `<div class="state">${escapeHtml(this._t("loading"))}</div>`;
    if (this._isPour) return this._pBodyHtml();
    return [
      this._headHtml(),
      this._nameHtml(),
      this._graphHtml(),
      this._phasesHtml(),
      this._confirm ? this._confirmHtml() : "",
    ].join("");
  }

  _icon(path) {
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"></path></svg>`;
  }

  _headHtml() {
    const ro = this._readOnly;
    const pour = this._isPour;
    const pours = !!this._pourList;
    const isNew = this._isNew;
    const kindBadge = pours ? `<span class="badge kind" data-role="type" data-type="${pour ? "pour" : "pump"}">${escapeHtml(this._t(pour ? "type_pour" : "type_pump"))}</span>` : "";
    const badges = kindBadge + `<span class="badge" data-role="kind">${escapeHtml(this._t(isNew && pour ? "new_badge" : ro ? "builtin" : "own"))}</span>`
      + (this._dirty ? `<span class="badge mod" data-role="modified">${escapeHtml(this._t("modified"))}</span>` : "");
    const narrow = this._narrow;
    const busy = this._busy ? " disabled" : "";
    const save = ro ? "" : `<button class="btn primary" data-action="save"${this._canSave ? "" : " disabled"}>${this._icon(ICON_SAVE)}<span>${escapeHtml(this._t("save"))}</span></button>`;
    const noCopy = !pour && this._loaded.copyable === false;
    // 1.0.0b4: an own profile from scratch; 1.1.0b2: it asks which kind.
    const add = `<button class="btn" data-action="new" aria-label="${escapeHtml(this._t("new"))}"${busy}>${this._icon(ICON_PLUS)}${narrow ? "" : `<span>${escapeHtml(this._t("new"))}</span>`}</button>`;
    const dup = isNew ? "" : `<button class="btn" data-action="duplicate" aria-label="${escapeHtml(this._t("duplicate"))}"${noCopy ? ` disabled title="${escapeHtml(this._t("no_copy"))}"` : busy}>${this._icon(ICON_COPY)}${narrow ? "" : `<span>${escapeHtml(this._t("duplicate"))}</span>`}</button>`;
    const users = pour ? (this._pour.loaded ? this._pUsedBy(this._pour.loaded.id) : []) : this._loaded.recipes || [];
    const used = !ro && users.length > 0;
    const del = ro || isNew ? "" : `<button class="btn icon danger" data-action="delete" aria-label="${escapeHtml(this._t("delete"))}"${busy || (used ? " disabled" : "")}>${this._icon(ICON_DELETE)}</button>`;
    return `
      <div class="head${narrow ? " narrow" : ""}" data-patch="head">
        <div class="chooser"><slot name="profile-pick"></slot></div>
        <div class="badges">${badges}</div>
        <div class="actions">${save}${add}${dup}${del}</div>
      </div>`;
  }

  _nameHtml() {
    const ro = this._readOnly;
    const lim = this._limits;
    const parts = [];
    if (ro) {
      parts.push(`<p class="hint" data-role="readonly">${escapeHtml(this._t("builtin_hint"))}</p>`);
    } else {
      const err = this._errorAt("label");
      parts.push(`<label class="name"><span class="lbl">${escapeHtml(this._t("name"))}</span>`
        + `<input type="text" class="text${err ? " invalid" : ""}" data-action="label" data-focus="label" maxlength="${lim.label_max}" autocomplete="off" value="${escapeHtml(this._draft.data.label ?? "")}"${err ? ' aria-invalid="true"' : ""}></label>`
        + this._errHtml(err, "", "label"));
    }
    const status = [];
    if (this._loaded.copyable === false && !this._isNew) {
      status.push(`<p class="hint" data-role="no-copy">${escapeHtml(this._t("no_copy"))}</p>`);
    }
    // 1.0.0b4: an own profile without a target in its last phase is
    // stopped by hand (no auto-stop target, no Brew Ratio).
    if (!ro && editorManualStop(this._draft)) {
      status.push(`<p class="hint" data-role="manual-stop">${escapeHtml(this._t("manual_note"))}</p>`);
    }
    const recipes = this._loaded.recipes || [];
    if (!ro && recipes.length) {
      status.push(`<p class="hint" data-role="in-recipes">${escapeHtml(this._t(recipes.length === 1 ? "in_recipes_one" : "in_recipes", { names: recipes.join(", ") }))}</p>`);
    }
    const n = this._errors.length;
    if (!ro && n && this._dirty) {
      status.push(`<p class="status bad" data-role="error-count">${this._icon(ICON_ALERT)}${escapeHtml(n === 1 ? this._t("errors_one") : this._t("errors_many", { n }))}</p>`);
    }
    // Errors that belong to no field shown here (e.g. a whole x_params entry).
    const shown = new Set(this._fieldPaths());
    const loose = this._errors.filter((e) => !shown.has(e.path) && e.path !== "label");
    if (loose.length) {
      status.push(`<ul class="loose" data-role="loose">${loose.map((e) => `<li class="status bad" data-role="error" data-path="${escapeHtml(e.path)}">${escapeHtml(`${this._pathLabel(e.path)}: ${e.code === "invalid" || e.code === "type" ? e.message : this._errorText(e)}`)}</li>`).join("")}</ul>`);
    }
    const m = this._message;
    if (m) {
      const reload = m.kind === "conflict" ? `<button class="btn" data-action="reload">${escapeHtml(this._t("reload"))}</button>` : "";
      status.push(`<p class="status ${m.kind === "info" ? "" : "bad"}" data-role="message" role="${m.kind === "info" ? "status" : "alert"}">${escapeHtml(m.text)}${reload}</p>`);
    }
    parts.push(`<div class="statuses" data-patch="status">${status.join("")}</div>`);
    return `<div class="namebox">${parts.join("")}</div>`;
  }

  // The paths the phase forms show at their fields.
  _fieldPaths() {
    const out = ["phases"];
    (this._draft ? this._draft.phases : []).forEach((ph, i) => {
      const b = `phases[${i}]`;
      out.push(`${b}.name`, `${b}.phase`, `${b}.valve`, `${b}.duration`, `${b}.pump`, `${b}.pump.flow`,
        `${b}.transition`, `${b}.transition.type`, `${b}.transition.target`, `${b}.transition.duration`, `${b}.targets`);
      ph.targets.forEach((_t, j) => out.push(`${b}.targets[${j}]`, `${b}.targets[${j}].type`, `${b}.targets[${j}].operator`, `${b}.targets[${j}].value`));
    });
    return out;
  }

  // What ends a phase, as the profile preview's chips word it.
  // The tile's wording (1.0.0b2: one style for both previews).
  _criteria(ph) {
    return previewCriteria(ph, (v) => this._num(v));
  }

  // The preview: the pump course of the last valid draft (profilePreview,
  // the profile preview's rules), the expanded phase's section marked; a
  // tap on a section expands that phase.
  _graphHtml() {
    const pv = this._preview;
    const preview = pv && pv.profile ? profilePreview(pv.profile, this._fullFlow, this._pumpMin, this._modelMin, this._maxPressure) : null;
    if (!preview) return `<div class="graph empty" data-role="preview" data-patch="graph"></div>`;
    if (preview.kind === "target") {
      return `<div class="graph note" data-role="preview" data-patch="graph">${escapeHtml(this._lang() === "de" ? "Zielzeit: die Leistung regelt die Drossel live." : "Target time: the throttle sets the power live.")}</div>`;
    }
    const W = Math.max(200, this._width ? this._width - 32 : 600);
    const H = EDITOR_GRAPH_H;
    const left = EDITOR_AXIS_W;
    const right = W - 4;
    const top = 4;
    const bottom = H - 2;
    const x = (t) => left + (t / preview.tMax) * (right - left);
    const y = (p) => bottom - (Math.max(0, Math.min(100, p)) / 100) * (bottom - top);
    // The open phase's section in the preview as drawn (by identity).
    const openIndex = this._previewUids.indexOf(this._open);
    const sections = preview.phases.map((ph) => ({ x0: x(ph.t0), x1: x(ph.t1) }));
    const band = openIndex >= 0 && sections[openIndex]
      ? `<rect class="band" data-role="selected" x="${sections[openIndex].x0.toFixed(1)}" y="${top}" width="${Math.max(1, sections[openIndex].x1 - sections[openIndex].x0).toFixed(1)}" height="${bottom - top}"></rect>`
      : "";
    const art = previewArt(preview, { x, y, top, bottom, H, num: (v) => this._num(v), color: PUMP_COLOR });
    const ticks = preview.phases
      .filter((ph) => ph.t1 < preview.tMax - 1e-9)
      .map((ph) => `<line x1="${x(ph.t1).toFixed(1)}" x2="${x(ph.t1).toFixed(1)}" y1="${top}" y2="${H}" class="tick"></line>`)
      .join("");
    const hits = editorPhaseHits(sections, EDITOR_HIT_MIN, left, right)
      .map((h) => `<rect class="hit" data-action="tap-phase" data-index="${h.index}" x="${h.x.toFixed(1)}" y="0" width="${h.width.toFixed(1)}" height="${H}" role="button" tabindex="-1" aria-label="${escapeHtml(preview.phases[h.index].name)}"></rect>`)
      .join("");
    // As the tile (1.0.0b2): the open last phase's exits at the end of the
    // drawing, with the target weight when the auto-stop has a target;
    // 1.0.0b3: the profile's own target when its last phase ends the shot
    // (with a machine switch).
    const stop = pv.stop_switch ? stopExits(pv.profile) : [];
    const chipItems = previewChipItems(preview, x, {
      criteria: (ph) => this._criteria(ph),
      target: !(pv.profile && pv.profile.manual_stop) && (!!pv.auto_stop_target || stop.length > 0),
      stop,
      targetWeight: this._t("target_weight"),
      stopText: (st) => `${this._t("stop_target")} ${stopTargetText(st, (v) => this._num(v), this._t("or"))}`,
    });
    const chips = layoutChips(
      chipItems,
      W,
    ).map((c) => `<span class="chip" style="left: ${c.left.toFixed(1)}px; width: ${c.width.toFixed(1)}px">${escapeHtml(c.text)}</span>`).join("");
    const names = preview.phases.map((ph, i) => {
      const l = x(ph.t0) + 2;
      const w = x(ph.t1) - x(ph.t0) - 4;
      if (w < PREVIEW_LABEL_MIN) return "";
      return `<span class="pname${i === openIndex ? " on" : ""}" style="left: ${l.toFixed(1)}px; width: ${w.toFixed(1)}px">${escapeHtml(ph.name)}</span>`;
    }).join("");
    return `
      <div class="graph" data-role="preview" data-patch="graph">
        <div class="chips">${chips}</div>
        <svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${escapeHtml(this._t("preview_label"))}">
          <text x="${left - 6}" y="${top + 8}" text-anchor="end" class="axis">100 %</text>
          <text x="${left - 6}" y="${bottom}" text-anchor="end" class="axis">0 %</text>
          <line x1="${left}" x2="${right}" y1="${bottom}" y2="${bottom}" class="base"></line>
          ${art.defs}
          ${band}${ticks}${art.marks}${hits}
        </svg>
        <div class="names">${names}</div>
      </div>`;
  }

  _phasesHtml() {
    const ro = this._readOnly;
    const lim = this._limits;
    const phases = this._draft.phases;
    const err = this._errorAt("phases");
    const rows = phases.map((ph, i) => (ph.uid === this._open ? this._openHtml(ph, i) : this._rowHtml(ph, i))).join("");
    const add = ro ? "" : `<button class="btn wide" data-action="add-phase"${phases.length >= lim.phases_max ? " disabled" : ""}>${this._icon(ICON_PLUS)}<span>${escapeHtml(this._t("add_phase"))}</span></button>`;
    return `
      <div class="phases-head" data-patch="phases-head"><span class="title">${escapeHtml(this._t("phases"))}</span><span class="lbl">${escapeHtml(this._t("of", { n: phases.length, max: lim.phases_max }))}</span></div>
      ${this._errHtml(err, "", "phases")}
      <div class="phases" data-role="phases">${rows}</div>
      <div class="sr" aria-live="polite" data-role="announce" data-patch="announce">${escapeHtml(this._announce)}</div>
      ${add}`;
  }

  // The value a new pressure target or exit starts with: 6 bar, within the server's limits.
  _pressureStart() {
    const lim = this._limits;
    return Math.min(lim.pressure_max, Math.max(lim.pressure_min, 6));
  }

  // A new pressure cap starts at the machine maximum (the option), within the limits.
  _capStart() {
    const lim = this._limits;
    const max = Number.isFinite(this._maxPressure) ? this._maxPressure : this._pressureStart();
    return Math.min(lim.pressure_max, Math.max(lim.pressure_min, max));
  }

  // Whether the draft's phase or exit already uses pressure. These show even
  // without a sensor (the draft is not hidden); what is new is offered only
  // with a sensor.
  _pressureUsed() {
    return !!this._draft && this._draft.phases.some((ph) => editorPumpMode(ph.raw) === "pressure" || editorCap(ph.raw) != null
      || ph.targets.some((t) => t.raw.type === "pressure"));
  }

  _pressureOffered() {
    return this._pressureSensor === true;
  }

  // The note at a pressure field the draft already has while no sensor is set
  // up (nothing new is offered then; the server also reports "stage2" on
  // saving). Empty with a sensor.
  _noSensorHint() {
    if (this._pressureOffered()) return "";
    return `<span class="hint pmin warn" data-role="needs-sensor">${escapeHtml(this._t("needs_pressure_sensor"))}</span>`;
  }

  _pumpText(raw) {
    const mode = editorPumpMode(raw);
    if (mode === "pause") return this._t("pause");
    if (mode === "flow") return `${this._num(raw.pump && raw.pump.flow, 1)} g/s`;
    if (mode === "pressure") return `${this._num(raw.pump.pressure, 1)} bar`;
    const power = editorPower(raw);
    return power == null ? "–" : `${this._num(power, 0)} %`;
  }

  // Exits of a phase: its targets and its time exit.
  _exitCount(ph) {
    return ph.targets.length + (ph.time ? 1 : 0);
  }

  // The display order of a phase's exits: keys (an exit's id, or "time").
  // Not stored: a loaded profile shows its time exit last. Edits keep the
  // order the user made.
  _isPause(ph) {
    return editorPumpMode(ph.raw) === "pause";
  }

  _exitOrder(ph) {
    const keys = [...ph.targets.map((t) => t.tuid), ...(ph.time ? ["time"] : [])];
    const order = (ph.order || []).filter((k) => keys.includes(k));
    for (const k of keys) if (!order.includes(k)) order.push(k);
    return order;
  }

  // A flow exit next to another one starts as a band with it: "≤" gets half
  // of the "≥" value (0.1 at least), "≥" gets double the "≤" value (the flow
  // maximum at most). Both at the same value would end the phase at once.
  _flowBand(ph, t) {
    const other = this._otherFlows(ph, t.tuid)[0];
    if (!other) return;
    const ov = Number(other.raw.value);
    if (!Number.isFinite(ov)) return;
    const r = (x) => Math.round(x * 10) / 10;
    t.raw.value = (t.raw.operator || "gte") === "lte" ? Math.max(0.1, r(ov / 2)) : Math.min(this._limits.flow_max, r(ov * 2));
  }

  // How many targets are shown before the row ``key`` (time excluded).
  _targetsBefore(ph, order, key) {
    return order.slice(0, order.indexOf(key)).filter((k) => k !== "time").length;
  }

  // The other flow exits of a phase (not the one with ``tuid``).
  _otherFlows(ph, tuid) {
    return ph.targets.filter((t) => t.tuid !== tuid && t.raw.type === "flow");
  }

  // A type that another exit of the phase already has and that cannot
  // repeat: weight and ratio once, flow twice ("≥" and "≤"), time once.
  _typeTaken(ph, type, tuid) {
    if (type === "time") return !!ph.time;
    const others = ph.targets.filter((t) => t.tuid !== tuid && t.raw.type === type);
    return type === "flow" ? others.length >= 2 : others.length >= 1;
  }

  // A flow exit next to another one gets the opposite operator.
  _flowOperator(ph, t) {
    const other = this._otherFlows(ph, t.tuid)[0];
    if (other) t.raw.operator = (other.raw.operator || "gte") === "gte" ? "lte" : "gte";
  }

  // What "add exit" adds: the first free type (weight, ratio, flow with a
  // free operator, time), or null if nothing is free.
  _nextExit(ph) {
    if (this._isPause(ph)) return null; // a pause has only its time exit
    const room = ph.targets.length < this._limits.targets_max;
    if (room) {
      for (const type of ["volumetric", "ratio"]) if (!this._typeTaken(ph, type, null)) return { type, operator: "gte" };
      if (!this._typeTaken(ph, "flow", null)) {
        const used = this._otherFlows(ph, null).map((f) => f.raw.operator || "gte");
        return { type: "flow", operator: used.includes("gte") ? "lte" : "gte" };
      }
    }
    return ph.time ? null : { type: "time", operator: "gte" };
  }

  _timeText(ph) {
    return `${this._t("time")} ≥ ${this._num(ph.raw.duration, 1)} s`;
  }

  _exitText(t) {
    const type = t.raw.type;
    const name = type === "flow" ? this._t("flow") : type === "ratio" ? this._t("ratio") : type === "pressure" ? this._t("pressure") : this._t("weight");
    const unit = type === "flow" ? "g/s" : type === "ratio" ? "×" : type === "pressure" ? "bar" : "g";
    return `${name} ${t.raw.operator === "lte" ? "≤" : "≥"} ${this._num(t.raw.value, 1)} ${unit}`;
  }

  // The limits of a phase for its summary: the flow limit of a pressure
  // phase, the pressure cap of a power or flow phase; "" without.
  _limitText(raw) {
    const mode = editorPumpMode(raw);
    if (mode === "pressure") return raw.pump.flow != null ? `≤ ${this._num(raw.pump.flow, 1)} g/s` : "";
    const cap = editorCap(raw);
    return cap != null ? `≤ ${this._num(cap, 1)} bar` : "";
  }

  _summary(ph) {
    const limit = this._limitText(ph.raw);
    const list = this._exitOrder(ph).map((k) => (k === "time" ? this._timeText(ph) : this._exitText(ph.targets.find((t) => t.tuid === k))));
    return `${this._t("pump")} ${this._pumpText(ph.raw)} · ${limit ? `${limit} · ` : ""}${list.length ? list.join(", ") : this._t("no_exits")}`;
  }

  _handleHtml(ph) {
    if (this._readOnly) return "";
    return `<button class="handle" data-action="drag" data-uid="${ph.uid}" data-focus="drag-${ph.uid}" aria-label="${escapeHtml(this._t("move"))}">${this._icon(ICON_DRAG)}</button>`;
  }

  _rowHtml(ph, i) {
    const bad = this._errorAt(`phases[${i}]`, true);
    const name = ph.raw.name && String(ph.raw.name).trim() ? ph.raw.name : this._t("phase_default", { n: i + 1 });
    return `
      <div class="phase${bad ? " bad" : ""}" data-uid="${ph.uid}" data-role="phase" data-patch="row-${ph.uid}">
        ${this._handleHtml(ph)}
        <button class="sum" data-action="expand" data-uid="${ph.uid}" aria-expanded="false" aria-label="${escapeHtml(`${this._t("expand")}: ${name}`)}">
          <span class="num">${i + 1}</span>
          <span class="txt"><span class="pn">${escapeHtml(name)}</span><span class="line" data-role="summary">${escapeHtml(this._summary(ph))}</span></span>
          ${bad ? `<span class="dot" aria-hidden="true">${this._icon(ICON_ALERT)}</span>` : ""}
          <span class="chev">${this._icon(ICON_DOWN)}</span>
        </button>
      </div>`;
  }

  // ``disabled``: all buttons off (read-only); ``off``: values that are off.
  _seg(action, options, current, extra, disabled, off = [], key = "") {
    return `<div class="seg" role="group">${options.map(([value, label]) => {
      const on = value === current;
      // The colour of what the button stands for (power yellow, flow green, pressure raspberry) when on.
      const kind = action === "pump-mode" || action === "target-type" || action === "time-type" ? ({ power: "pwr", flow: "flw", pressure: "prs" })[value] || "" : "";
      const dis = disabled || off.includes(value) ? " disabled" : "";
      if (action === "transition") {
        // The curve instead of the name; the name stays as label and tooltip.
        return `<button data-action="${action}" data-value="${escapeHtml(value)}"${extra} data-focus="tr-${escapeHtml(key)}-${escapeHtml(value)}" aria-pressed="${on}" aria-label="${escapeHtml(label)}" title="${escapeHtml(label)}" class="gr${on ? " on" : ""}"${dis}>${transitionGraph(value)}</button>`;
      }
      return `<button data-action="${action}" data-value="${escapeHtml(value)}"${extra} aria-pressed="${on}" class="${kind}${on ? " on" : ""}"${dis}>${escapeHtml(label)}</button>`;
    }).join("")}</div>`;
  }

  _stepper(ph, field, value, unit, opts = {}) {
    const ro = this._readOnly;
    const tuid = opts.tuid ? ` data-tuid="${opts.tuid}"` : "";
    const dis = ro ? " disabled" : "";
    const shown = value == null || value === "" ? "" : typeof value === "number" ? this._num(value, opts.digits ?? 2) : String(value);
    const key = `${field}-${ph.uid}${opts.tuid ? `-${opts.tuid}` : ""}`;
    return `<div class="step${opts.invalid ? " invalid" : ""}" data-role="step-${field}">
      <button data-action="step" data-dir="-1" data-field="${field}" data-uid="${ph.uid}"${tuid} aria-label="${escapeHtml(this._t("less"))}"${dis}>${this._icon(ICON_MINUS)}</button>
      <input type="text" inputmode="decimal" data-action="set" data-field="${field}" data-uid="${ph.uid}"${tuid} data-focus="${key}" value="${escapeHtml(shown)}" aria-label="${escapeHtml(opts.label || field)}"${opts.invalid ? ' aria-invalid="true"' : ""}${dis}>
      <span class="unit">${escapeHtml(unit)}</span>
      <button data-action="step" data-dir="1" data-field="${field}" data-uid="${ph.uid}"${tuid} aria-label="${escapeHtml(this._t("more"))}"${dis}>${this._icon(ICON_PLUS)}</button>
    </div>`;
  }

  _switch(ph, field, tuid = null, short = false) {
    if (this._readOnly) return "";
    const on = this._hasParam(ph.uid, field, tuid);
    const label = short || this._narrow ? this._t("recipe_short") : this._t("recipe_switch");
    return `<button class="sw${on ? " on" : ""}" data-action="param" data-uid="${ph.uid}" data-field="${field}"${tuid ? ` data-tuid="${tuid}"` : ""} role="switch" aria-checked="${on}" aria-label="${escapeHtml(this._t("recipe_switch"))}"><i><b></b></i><span>${escapeHtml(label)}</span></button>`;
  }

  // The on / off switch of a phase limit (a pressure cap, a flow limit), in the look of the recipe switch.
  _limitSwitch(action, ph, on) {
    if (this._readOnly) return on ? "" : `<span class="hint">–</span>`;
    return `<button class="sw lim${on ? " on" : ""}" data-action="${action}" data-uid="${ph.uid}" role="switch" aria-checked="${on}" aria-label="${escapeHtml(this._t("limit"))}"><i><b></b></i><span>${escapeHtml(this._t("limit"))}</span></button>`;
  }

  _openHtml(ph, i) {
    const ro = this._readOnly;
    const lim = this._limits;
    const b = `phases[${i}]`;
    const raw = ph.raw;
    const mode = editorPumpMode(raw);
    const dis = ro ? " disabled" : "";
    const uid = ` data-uid="${ph.uid}"`;
    const nameErr = this._errorAt(`${b}.name`);
    // Same box model as the folded row's .txt: the input is the name line,
    // the field label takes the place of the summary line.
    const nameInput = `<label class="txt pname-field"><input type="text" class="pn" data-action="phase-name"${uid} data-focus="name-${ph.uid}" maxlength="40" aria-label="${escapeHtml(this._t("phase_name"))}" value="${escapeHtml(raw.name ?? "")}"${dis}><span class="line">${escapeHtml(this._t("phase_name"))}</span></label>`;
    // A built-in profile is read-only: the name is text, as in the folded row.
    const shownName = raw.name && String(raw.name).trim() ? raw.name : this._t("phase_default", { n: i + 1 });
    const name = ro
      ? `<span class="txt"><span class="pn" data-role="phase-name">${escapeHtml(shownName)}</span><span class="line" data-role="summary">${escapeHtml(this._summary(ph))}</span></span>`
      : nameInput;
    const tools = ro ? "" : `<span class="otools">
        <button class="btn icon" data-action="move-up"${uid} aria-label="${escapeHtml(this._t("move_up"))}"${i === 0 ? " disabled" : ""}>${this._icon(ICON_UP)}</button>
        <button class="btn icon" data-action="move-down"${uid} aria-label="${escapeHtml(this._t("move_down"))}"${i === this._draft.phases.length - 1 ? " disabled" : ""}>${this._icon(ICON_DOWN)}</button>
        <button class="btn icon" data-action="remove-phase"${uid} aria-label="${escapeHtml(this._t("remove_phase"))}"${this._draft.phases.length <= 1 ? " disabled" : ""}>${this._icon(ICON_DELETE)}</button></span>`;
    const pumpErr = this._errorAt(`${b}.pump`) || this._errorAt(`${b}.pump.flow`);
    // 1.2.0a1: Pressure next to Power / Flow / Pause with a sensor (or where the phase is one already).
    const showP = !ro && this._pressureOffered() || mode === "pressure";
    const pumpSeg = this._seg("pump-mode", [["power", this._t("power")], ["flow", this._t("flow")], ...(showP ? [["pressure", this._t("pressure")]] : []), ["pause", this._t("pause")]], mode, uid, ro);
    let pumpValue = "";
    if (mode === "power") {
      pumpValue = this._stepper(ph, "power", editorPower(raw), "%", { digits: 0, invalid: !!pumpErr, label: this._t("power") }) + this._switch(ph, "power");
      // 1.0.0b2: profile % above the measured pump minimum.
      const fmin = Number(this._pumpMin) || 0;
      const hint = fmin > 0 ? this._t("pump_min_hint", { min: this._num(fmin, 0) }) : this._t("pump_min_unmeasured");
      pumpValue += `<span class="hint pmin" data-role="pump-min-hint">${escapeHtml(hint)}</span>`;
    }
    else if (mode === "flow") pumpValue = this._stepper(ph, "flow", raw.pump && raw.pump.flow, "g/s", { digits: 1, invalid: !!pumpErr, label: this._t("flow") }) + this._switch(ph, "flow");
    else if (mode === "pressure") {
      pumpValue = this._stepper(ph, "pressure", raw.pump.pressure, "bar", { digits: 1, invalid: !!pumpErr, label: this._t("pressure") }) + this._switch(ph, "pressure")
        + `<span class="hint pmin" data-role="pressure-hint">${escapeHtml(this._t("pressure_hint"))}</span>`
        + this._noSensorHint();
    }
    // The limit of the phase (1.2.0a1): a flow limit in a pressure phase, a pressure cap in a power or flow phase.
    let limitRow = "";
    if (mode === "pressure") {
      const on = raw.pump.flow != null;
      limitRow = `<span class="lbl" data-role="limit-label">${escapeHtml(this._t("max_flow"))}</span>
          <div class="ctl" data-role="flow-limit">${this._limitSwitch("flimit-toggle", ph, on)}${on ? this._stepper(ph, "flimit", raw.pump.flow, "g/s", { digits: 1, invalid: !!this._errorAt(`${b}.pump.flow`), label: this._t("max_flow") }) : ""}<span class="hint">${escapeHtml(this._t("flow_limit_hint"))}</span></div>`;
    } else if ((mode === "power" || mode === "flow") && (this._pressureOffered() && !ro || editorCap(raw) != null)) {
      const cap = editorCap(raw);
      limitRow = `<span class="lbl" data-role="limit-label">${escapeHtml(this._t("max_pressure"))}</span>
          <div class="ctl" data-role="pressure-cap">${this._limitSwitch("cap-toggle", ph, cap != null)}${cap != null ? this._stepper(ph, "cap", cap, "bar", { digits: 1, invalid: !!this._errorAt(`${b}.pump.pressure`), label: this._t("max_pressure") }) : ""}${this._noSensorHint()}</div>`;
    }
    const tr = raw.transition && typeof raw.transition === "object" ? raw.transition : { type: "instant", duration: 0 };
    const trType = tr.type || "instant";
    const trErr = this._errorAt(`${b}.transition`, true);
    const trChoice = this._seg("transition", EDITOR_TRANSITIONS.map((t) => [t, this._t(t)]), trType, uid, ro, [], ph.uid);
    const trDur = trType === "instant" ? "" : this._stepper(ph, "tduration", tr.duration, "s", { digits: 1, invalid: !!this._errorAt(`${b}.transition.duration`), label: this._t("transition") });
    const durErr = this._errorAt(`${b}.duration`);
    const total = this._exitCount(ph);
    const exitsErr = this._errorAt(`${b}.targets`);
    const lastPhase = !!this._draft && i === this._draft.phases.length - 1;
    const exitRow = (t, j) => {
      const tb = `${b}.targets[${j}]`;
      const tErr = this._errorAt(tb, true);
      const tu = ` data-uid="${ph.uid}" data-tuid="${t.tuid}"`;
      const unit = t.raw.type === "flow" ? "g/s" : t.raw.type === "ratio" ? "×" : t.raw.type === "pressure" ? "bar" : "g";
      // The type list: weight, flow, ratio, pressure (with a sensor, or where the exit is one already), time.
      // A type that the phase has already is off (flow: when it has two; time: one per phase).
      const kinds = EDITOR_TARGETS.concat(!ro && this._pressureOffered() || t.raw.type === "pressure" ? ["pressure"] : []);
      const taken = [...kinds, "time"].filter((k) => k !== t.raw.type && this._typeTaken(ph, k, t.tuid));
      const typeSeg = this._seg("target-type", kinds.map((k) => [k, this._t(k === "volumetric" ? "weight" : k)]).concat([["time", this._t("time")]]), t.raw.type, tu, ro, taken);
      // A flow pair is one "≥" and one "≤": the other's operator is off.
      const otherOps = t.raw.type === "flow" ? this._otherFlows(ph, t.tuid).map((f) => f.raw.operator || "gte") : [];
      const opSeg = `<div class="seg op" role="group">${["gte", "lte"].map((op) => {
        const on = (t.raw.operator || "gte") === op;
        return `<button data-action="op" data-value="${op}"${tu} aria-pressed="${on}" aria-label="${escapeHtml(this._t(op))}" class="${on ? "on" : ""}"${dis || (!on && otherOps.includes(op)) ? " disabled" : ""}>${op === "gte" ? "≥" : "≤"}</button>`;
      }).join("")}</div>`;
      const remove = ro ? "" : `<button class="btn icon" data-action="remove-exit"${tu} aria-label="${escapeHtml(this._t("remove_exit"))}"${total <= 1 ? ` disabled title="${escapeHtml(this._t("last_exit"))}"` : ""}>${this._icon(ICON_CLOSE)}</button>`;
      return `<div class="exit" data-role="exit">
          ${typeSeg}${opSeg}
          ${this._stepper(ph, "target", t.raw.value, unit, { tuid: t.tuid, digits: 1, invalid: !!tErr, label: this._t("add_exit") })}
          ${this._switch(ph, "target", t.tuid, true)}${remove}
          ${this._hintHtml(ph.uid, "target", t.tuid, unit)}
          ${t.raw.type === "pressure" ? this._noSensorHint() : ""}
          ${lastPhase && this._stopSwitch && (t.raw.type === "volumetric" || t.raw.type === "ratio") && (t.raw.operator || "gte") === "gte"
            ? `<span class="hint ov" data-role="ends-shot">${escapeHtml(this._t("ends_shot"))}</span>` : ""}
          ${this._errHtml(tErr, unit, `${ph.uid}-t-${t.tuid}`)}
        </div>`;
    };
    // The time exit: a row like the others (type, "≥" only, value in s,
    // recipe switch, remove).
    const timeRow = () => {
      const tu = ` data-uid="${ph.uid}"`;
      // 1.2.0a1: the Pressure exit with a sensor, as in the other exit rows.
      const kinds = EDITOR_TARGETS.concat(!ro && this._pressureOffered() ? ["pressure"] : []);
      const typeSeg = this._seg("time-type", kinds.map((k) => [k, this._t(k === "volumetric" ? "weight" : k)]).concat([["time", this._t("time")]]), "time", tu, ro, this._isPause(ph) || ph.targets.length >= lim.targets_max ? kinds.slice() : kinds.filter((k) => this._typeTaken(ph, k, null)));
      const opSeg = `<div class="seg op" role="group">${["gte", "lte"].map((op) => `<button${ro || op !== "gte" ? " disabled" : ""} data-action="op" data-value="${op}"${tu} aria-pressed="${op === "gte"}" aria-label="${escapeHtml(this._t(op))}" class="${op === "gte" ? "on" : ""}">${op === "gte" ? "≥" : "≤"}</button>`).join("")}</div>`;
      const remove = ro ? "" : `<button class="btn icon" data-action="remove-time"${tu} aria-label="${escapeHtml(this._t("remove_exit"))}"${total <= 1 || this._isPause(ph) ? ` disabled title="${escapeHtml(this._t(this._isPause(ph) ? "pause_time_only" : "last_exit"))}"` : ""}>${this._icon(ICON_CLOSE)}</button>`;
      return `<div class="exit" data-role="exit" data-kind="time">
          ${typeSeg}${opSeg}
          ${this._stepper(ph, "duration", raw.duration, "s", { digits: 1, invalid: !!durErr, label: this._t("time") })}
          ${this._switch(ph, "duration", null, true)}${remove}
          ${this._hintHtml(ph.uid, "duration", null, "s")}
          ${this._errHtml(durErr, "s", `${ph.uid}-dur`)}
        </div>`;
    };
    // The rows in the order the user made them.
    const exits = this._exitOrder(ph).map((k) => {
      if (k === "time") return timeRow();
      const j = ph.targets.findIndex((t) => t.tuid === k);
      return exitRow(ph.targets[j], j);
    }).join("");
    const lockHint = !ro && (total <= 1 || this._isPause(ph)) ? `<span class="hint" data-role="exit-lock">${escapeHtml(this._t(this._isPause(ph) ? "pause_time_only" : "last_exit"))}</span>` : "";
    const addExit = ro ? "" : `<button class="btn" data-action="add-exit"${uid} aria-label="${escapeHtml(this._t("add_exit_label"))}"${this._nextExit(ph) ? "" : " disabled"}>${this._icon(ICON_PLUS)}<span>${escapeHtml(this._t("add_exit"))}</span></button>`;
    return `
      <div class="phase open" data-uid="${ph.uid}" data-role="phase">
        <div class="ohead">
          ${this._handleHtml(ph)}
          <div class="sum">
            <span class="num">${i + 1}</span>
            ${name}
            ${this._narrow ? "" : tools}
            <button class="btn icon chev" data-action="expand"${uid} aria-expanded="true" aria-label="${escapeHtml(this._t("collapse"))}">${this._icon(ICON_COLLAPSE)}</button>
          </div>
        </div>
        <div class="obody">
        ${this._errHtml(nameErr, "", `${ph.uid}-name`)}
        ${this._narrow ? tools : ""}
        <div class="form${this._narrow ? " narrow" : ""}">
          <span class="lbl">${escapeHtml(this._t("pump"))}</span>
          <div class="ctl">${pumpSeg}${pumpValue}${this._hintHtml(ph.uid, mode, null, mode === "flow" ? "g/s" : mode === "pressure" ? "bar" : "%")}${this._errHtml(pumpErr, mode === "flow" ? "g/s" : mode === "pressure" ? "bar" : "%", `${ph.uid}-pump`)}${this._errHtml(this._errorAt(`${b}.valve`), "", `${ph.uid}-valve`)}</div>
          ${limitRow}
          <span class="lbl">${escapeHtml(this._t("transition"))}</span>
          <div class="ctl">${trChoice}${trDur}${this._errHtml(trErr, "s", `${ph.uid}-tr`)}</div>
        </div>
        <div class="exits">
          <div class="exits-head"><span class="lbl">${escapeHtml(this._narrow ? this._t("exits_short") : this._t("exits"))}</span></div>
          ${this._errHtml(exitsErr, "", `${ph.uid}-exits`)}
          ${exits}
          ${lockHint}
          ${addExit}
        </div>
        </div>
      </div>`;
  }

  _confirmHtml() {
    const c = this._confirm;
    if (c.kind === "newkind") {
      // 1.1.0b2 (D94): "New" asks the kind of profile; it is fixed after.
      const kind = (act, icon, title, desc) => `<button class="kindbtn" type="button" data-action="${act}">${this._icon(icon)}<span><b>${escapeHtml(this._t(title))}</b><small>${escapeHtml(this._t(desc))}</small></span></button>`;
      return `
      <div class="confirm" role="dialog" aria-modal="true" aria-label="${escapeHtml(this._t("newkind_title"))}" data-role="confirm" data-kind="newkind">
        <div class="box wide">
          <p class="title">${escapeHtml(this._t("newkind_title"))}</p>
          <p>${escapeHtml(this._t("newkind_text"))}</p>
          <div class="kinds">${kind("pick-pump", ICON_COFFEE, "newkind_pump", "newkind_pump_d")}${kind("pick-pour", ICON_POUR, "newkind_pour", "newkind_pour_d")}</div>
          <div class="row"><button class="btn" type="button" data-action="confirm-cancel">${escapeHtml(this._t("cancel"))}</button></div>
        </div>
      </div>`;
    }
    const pour = this._isPour;
    const name = pour
      ? (this._pour.draft.name || (this._pour.loaded && this._pour.loaded.name) || "")
      : (this._loaded && this._loaded.label) || (this._draft && this._draft.data.label) || "";
    const sw = c.kind === "switch";
    const title = this._t(sw ? "switch_title" : "delete_title");
    const text = sw ? this._t(c.to === EDITOR_NEW ? "switch_text_new" : "switch_text", { name: pour ? name : (this._draft && this._draft.data.label) || name }) : this._t(pour ? "delete_text_pour" : "delete_text", { name });
    const cancel = sw ? `<button class="btn" data-action="switch-keep">${escapeHtml(this._t("keep"))}</button>`
      : `<button class="btn" data-action="delete-cancel">${escapeHtml(this._t("cancel"))}</button>`;
    const ok = sw ? `<button class="btn danger-fill" data-action="switch-discard">${escapeHtml(this._t("discard"))}</button>`
      : `<button class="btn danger-fill" data-action="delete-ok"${this._busy ? " disabled" : ""}>${escapeHtml(this._t("delete_ok"))}</button>`;
    return `
      <div class="confirm" role="dialog" aria-modal="true" aria-label="${escapeHtml(title)}" data-role="confirm" data-kind="${c.kind}">
        <div class="box">
          <p class="title">${escapeHtml(title)}</p>
          <p>${escapeHtml(text)}</p>
          <div class="row">${cancel}${ok}</div>
        </div>
      </div>`;
  }

  // ------------------------------------------------ pour-over profiles
  //
  // 1.1.0b2 (decision 0062, D90): a pour-over profile is a second kind of
  // profile in this editor. The kind is chosen at "New" and fixed after
  // that; the shared parts (chooser, badges, Save / New / Duplicate /
  // Delete, the discard and delete questions) are the pump profiles' own.
  // The checks run in the card (`pourValidate`, the server's codes); the
  // server checks again and its errors land at the field.

  get _isPour() {
    return this._kind === "pour" && !!this._pour;
  }

  _pNum(v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return "";
    return n.toLocaleString(this._lang(), { minimumFractionDigits: 0, maximumFractionDigits: 2, useGrouping: false });
  }

  _pShare(v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return "";
    return n.toLocaleString(this._lang(), { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: false });
  }

  get _pLimits() {
    return pourLimitsOf(this._pourList && this._pourList.limits);
  }

  _pSnapshot() {
    const d = this._pour && this._pour.draft;
    return d ? JSON.stringify({ ...d, pours: d.pours.map(({ uid: _u, exact: _e, ...rest }) => rest) }) : "";
  }

  _pDirty() {
    return !!this._pour && this._pSnapshot() !== this._pour.baseline;
  }

  // The recipes using a pour-over profile (the `recipes` answer).
  _pUsedBy(id) {
    const list = (this._recipesAnswer && this._recipesAnswer.recipes) || [];
    return list.filter((r) => r && String(r.profile) === String(id)).map((r) => r.name);
  }

  // Names of all other profiles, lower-cased (a name is free across both kinds).
  _pTaken() {
    const own = this._pour && this._pour.loaded ? this._pour.loaded.id : null;
    const out = new Set();
    for (const p of (this._pourList && this._pourList.profiles) || []) if (p.id !== own) out.add(String(p.name).trim().toLowerCase());
    for (const p of (this._list && this._list.profiles) || []) {
      for (const v of [p.label, p.name]) if (v) out.add(String(v).trim().toLowerCase());
    }
    return out;
  }

  // A free name: "New pour-over profile", "New pour-over profile 2", ...
  _pNewLabel() {
    const base = this._t("new_label_pour");
    const taken = this._pTaken();
    for (let n = 1; ; n++) {
      const label = n === 1 ? base : `${base} ${n}`;
      if (!taken.has(label.toLowerCase())) return label;
    }
  }

  _pFieldLabel(field) {
    const f = String(field ?? "");
    const m = /^pours\[(\d+)\]\.(start|share|flow_min|flow_max)$/.exec(f);
    if (m) return this._t(`pf_${m[2]}`, { n: m[1] });
    return EDITOR_STRINGS.en[`pf_${f}`] !== undefined ? this._t(`pf_${f}`) : f;
  }

  // The text of a server code in the UI language, null for an unknown one.
  _pErrText(code, vars) {
    if (!String(code).startsWith("pour_profile_") || EDITOR_STRINGS.en[code] === undefined) return null;
    const v = { ...(vars || {}) };
    if (v.field !== undefined) v.field = this._pFieldLabel(v.field);
    return this._t(code, v);
  }

  // The checks of the draft (field key -> {code, vars, text}); the server's
  // error of the last save at its field.
  _pErrors(withServer = true) {
    const p = this._pour;
    if (!p) return {};
    const errors = this._readOnly ? {} : pourValidate(p.draft, this._pLimits, this._pTaken());
    for (const e of Object.values(errors)) e.text = this._pErrText(e.code, e.vars);
    if (withServer && p.server) errors[p.server.key] = { text: p.server.text };
    return errors;
  }

  async _pFetchList() {
    try {
      const res = await this._ws("pourover_profile/list");
      return res && Array.isArray(res.profiles) ? res : null;
    } catch (_err) {
      return null;
    }
  }

  async _pFetchRecipes() {
    try {
      const res = await this._ws("recipes");
      return res && Array.isArray(res.recipes) ? res : null;
    } catch (_err) {
      return null;
    }
  }

  async _pRefreshUses() {
    const res = await this._pFetchRecipes();
    if (res) {
      this._recipesAnswer = res;
      this._render();
    }
  }

  // Shows a stored pour-over profile.
  _pShow(profile) {
    this._token++;
    if (this._timer) clearTimeout(this._timer);
    this._timer = null;
    const draft = pourDraftOf(profile, (v) => this._pNum(v), (v) => this._pShare(v));
    this._kind = "pour";
    this._pour = { loaded: profile, draft, baseline: "", server: null, dose: POUR_PREVIEW_DOSE };
    this._pour.baseline = this._pSnapshot();
    this._selected = `pour:${profile.id}`;
    this._message = null;
    this._confirm = null;
    this._render(true);
  }

  _pLoad(id) {
    const profile = ((this._pourList && this._pourList.profiles) || []).find((p) => p.id === id);
    if (profile) this._pShow(profile);
  }

  // "New" > Pour-over profile: nothing is sent before Save.
  _pStartNew() {
    if (this._busy) return;
    this._token++;
    if (this._timer) clearTimeout(this._timer);
    this._timer = null;
    const draft = {
      name: this._pNewLabel(),
      ratio: this._pNum(15),
      temperature: this._pNum(93),
      tmin: pourFmtTime(120),
      tmax: pourFmtTime(150),
      pours: [{ uid: `u${++pourUid}`, start: pourFmtTime(0), share: this._pShare(100), exact: null, fmin: "", fmax: "" }],
    };
    this._kind = "pour";
    this._pour = { loaded: null, draft, baseline: "", server: null, dose: POUR_PREVIEW_DOSE };
    this._pour.baseline = this._pSnapshot();
    this._selected = EDITOR_NEW;
    this._message = null;
    this._confirm = null;
    this._render(true);
  }

  // A field changed (typing: no redraw here).
  _pSet(data, value) {
    const p = this._pour;
    if (!p) return;
    const text = String(value ?? "");
    const f = data.field;
    if (f === "pdose") {
      p.dose = text; // a view setting: also for a built-in profile
      return;
    }
    if (this._readOnly) return;
    if (data.uid) {
      const q = p.draft.pours.find((x) => x.uid === data.uid);
      if (q && ["start", "share", "fmin", "fmax"].includes(f)) q[f] = text;
    } else if (["name", "ratio", "temperature", "tmin", "tmax"].includes(f)) {
      p.draft[f] = text;
    }
    // The server's error belonged to the text before.
    p.server = null;
    if (this._message && this._message.kind !== "conflict") this._message = null;
  }

  // Add a pour: the one that was the last (100 %) becomes an intermediate one
  // halfway to 100 %, the new last starts 30 s later.
  _pAdd() {
    const p = this._pour;
    if (!p || this._readOnly) return;
    const d = p.draft;
    if (d.pours.length >= this._pLimits.pours.max) return;
    const li = d.pours[d.pours.length - 1];
    const before = d.pours.length > 1 ? pourNum(d.pours[d.pours.length - 2].share) : 0;
    const mid = pourRound(((before == null ? 0 : before) + 100) / 2);
    li.share = this._pShare(mid >= 100 ? 99 : mid);
    li.exact = null;
    const start = pourTime(li.start);
    d.pours.push({ uid: `u${++pourUid}`, start: start == null ? "" : pourFmtTime(start + POUR_SUGGEST_GAP), share: this._pShare(100), exact: null, fmin: "", fmax: "" });
    p.server = null;
    this._message = null;
    this._render(true);
  }

  _pRemove(uid) {
    const p = this._pour;
    if (!p || this._readOnly) return;
    const d = p.draft;
    const i = d.pours.findIndex((x) => x.uid === uid);
    if (i < 0 || d.pours.length <= this._pLimits.pours.min) return;
    d.pours.splice(i, 1);
    // The last pour is always 100 %; the first starts at 0:00.
    d.pours[d.pours.length - 1].share = this._pShare(100);
    d.pours[d.pours.length - 1].exact = null;
    d.pours[0].start = pourFmtTime(0);
    p.server = null;
    this._message = null;
    this._render(true);
  }

  async _pSave() {
    const p = this._pour;
    if (!p || this._busy || this._readOnly || !this._canSave) return;
    if (Object.keys(this._pErrors(false)).length) {
      this._message = { kind: "error", text: this._t("p_fix") };
      this._render(true);
      return;
    }
    const payload = pourPayload(p.draft);
    const extra = p.loaded ? { profile_id: p.loaded.id, revision: p.loaded.revision ?? null } : {};
    this._busy = true;
    this._message = { kind: "info", text: this._t("saving") };
    p.server = null;
    this._render(true);
    let res;
    try {
      res = await this._ws("pourover_profile/save", { ...payload, ...extra });
    } catch (err) {
      this._busy = false;
      this._pFail(err);
      return;
    }
    this._busy = false;
    const saved = res && res.profile;
    if (saved) {
      const list = (this._pourList && this._pourList.profiles) || [];
      const at = list.findIndex((x) => x.id === saved.id);
      if (this._pourList) {
        if (at >= 0) list[at] = saved;
        else this._pourList.profiles = [...list.filter((x) => x.builtin), saved, ...list.filter((x) => !x.builtin)];
      }
      this._pShow(saved);
    }
    this._message = { kind: "info", text: this._t("saved") };
    this._render(true);
    this._loadList(false);
  }

  // A server error: at its field, else on top.
  _pFail(err) {
    const code = err && err.code;
    const vars = (err && err.translation_placeholders) || {};
    const p = this._pour;
    if (code === "pour_profile_revision_conflict") {
      this._message = { kind: "conflict", text: this._t("conflict") };
    } else if (code === "pour_profile_in_use") {
      const names = String(vars.recipes || "").split(", ").filter(Boolean);
      this._message = { kind: "error", text: this._t(names.length === 1 ? "err_in_recipe_one" : "err_in_recipe", { names: names.join(", ") }) };
    } else {
      const text = this._pErrText(code, vars);
      const key = text && p ? pourErrorKey(code, vars, p.draft.pours.map((x) => x.uid)) : null;
      if (key && p) {
        p.server = { key, text };
        this._message = null;
      } else {
        this._message = { kind: "error", text: text || `${this._t("failed")}${err && err.message ? `: ${err.message}` : ""}` };
      }
    }
    this._render(true);
  }

  async _pDuplicate() {
    const p = this._pour;
    if (!p || !p.loaded || this._busy) return;
    this._busy = true;
    this._render();
    const carry = !this._readOnly && this._pDirty() ? p.draft : null;
    let res;
    try {
      res = await this._ws("pourover_profile/duplicate", { profile: p.loaded.id });
    } catch (err) {
      this._busy = false;
      this._pFail(err);
      return;
    }
    this._busy = false;
    const copy = res && res.profile;
    if (!copy) return;
    if (this._pourList) this._pourList.profiles = [...this._pourList.profiles.filter((x) => x.builtin), ...this._pourList.profiles.filter((x) => !x.builtin), copy];
    this._pShow(copy);
    // Unsaved changes carry over to the copy (as with a pump profile).
    if (carry) this._pour.draft = { ...JSON.parse(JSON.stringify(carry)), name: copy.name };
    this._render(true);
    this._loadList(false);
  }

  async _pDelete() {
    const p = this._pour;
    if (!p || !p.loaded || this._readOnly || this._busy) return;
    this._busy = true;
    this._render(true);
    try {
      await this._ws("pourover_profile/delete", { profile: p.loaded.id });
    } catch (err) {
      this._busy = false;
      this._confirm = null;
      this._pFail(err);
      return;
    }
    this._busy = false;
    this._confirm = null;
    const rest = ((this._pourList && this._pourList.profiles) || []).filter((x) => x.id !== p.loaded.id);
    if (this._pourList) this._pourList.profiles = rest;
    const first = rest[0];
    if (first) {
      this._pShow(first);
      this._message = { kind: "info", text: this._t("p_deleted") };
      this._render(true);
    } else {
      this._pour = null;
      await this._load(this._list.active || ((this._list.profiles || [])[0] || {}).id);
    }
    this._loadList(false);
  }

  // ---- rendering

  _pInput(fkey, label, value, { field, uid, unit = "", error = null, hint = "", decimal = false, errKey = fkey, quiet = false, readonly = false } = {}) {
    const id = `e-${String(errKey).replace(/[^a-z0-9]/gi, "-")}`;
    const msg = error && !quiet
      ? `<span class="err" id="${id}" role="alert" data-role="error" data-error="${escapeHtml(errKey)}">${this._icon(ICON_ALERT)}<span>${escapeHtml(error.text)}</span></span>`
      : "";
    return `<label class="fld${error ? " bad" : ""}"><span class="lbl">${escapeHtml(label)}</span>
      <span class="in"><input class="text${error ? " invalid" : ""}" type="text" inputmode="${decimal ? "decimal" : "text"}" autocomplete="off" data-action="p-set" data-field="${field}"${uid ? ` data-uid="${uid}"` : ""} data-focus="f:${escapeHtml(fkey)}" value="${escapeHtml(value)}"${readonly ? " readonly" : ""}${error ? ` aria-invalid="true" aria-describedby="${id}"` : ""} placeholder="${escapeHtml(hint)}">${unit ? `<span class="unit">${escapeHtml(unit)}</span>` : ""}</span>
      <span class="slot" data-patch="perr-${escapeHtml(String(errKey).replace(/[^a-z0-9:_-]/gi, "-"))}">${msg}</span></label>`;
  }

  _pBodyHtml() {
    const errors = this._pErrors();
    return [
      this._headHtml(),
      this._pStatusHtml(errors),
      this._pFormHtml(errors),
      this._pPreviewHtml(errors),
      this._pPoursHtml(errors),
      this._confirm ? this._confirmHtml() : "",
    ].join("");
  }

  _pStatusHtml(errors) {
    const ro = this._readOnly;
    const p = this._pour;
    const status = [];
    if (ro) status.push(`<p class="hint" data-role="readonly">${escapeHtml(this._t("builtin_hint"))}</p>`);
    const used = !ro && p.loaded ? this._pUsedBy(p.loaded.id) : [];
    if (used.length) {
      status.push(`<p class="hint" data-role="in-recipes">${escapeHtml(this._t(used.length === 1 ? "in_recipes_one" : "in_recipes", { names: used.join(", ") }))}</p>`);
    }
    const n = Object.keys(errors).length;
    if (!ro && n && this._dirty) {
      status.push(`<p class="status bad" data-role="error-count">${this._icon(ICON_ALERT)}${escapeHtml(n === 1 ? this._t("errors_one") : this._t("errors_many", { n }))}</p>`);
    }
    // An error without a field of its own (the server's, e.g. an unknown field).
    const m = this._message;
    if (m) {
      const reload = m.kind === "conflict" ? `<button class="btn" data-action="reload">${escapeHtml(this._t("reload"))}</button>` : "";
      status.push(`<p class="status ${m.kind === "info" ? "" : "bad"}" data-role="message" role="${m.kind === "info" ? "status" : "alert"}">${escapeHtml(m.text)}${reload}</p>`);
    }
    return `<div class="statuses" data-patch="status">${status.join("")}</div>`;
  }

  _pFormHtml(errors) {
    const d = this._pour.draft;
    const ro = this._readOnly;
    const f = (key, label, val, o = {}) => this._pInput(key, label, val, { error: errors[o.errKey || key], readonly: ro, ...o });
    return `<div class="pgrid${this._narrow ? " narrow" : ""}" data-role="pform">
      <div class="wide">${f("name", this._t("name"), d.name, { field: "name" })}</div>
      ${f("ratio", this._t("p_ratio"), d.ratio, { field: "ratio", decimal: true })}
      ${f("temperature", this._t("p_temperature"), d.temperature, { field: "temperature", unit: "°C", decimal: true })}
      ${f("time_min", this._t("p_time_min"), d.tmin, { field: "tmin", unit: "m:ss", hint: this._t("p_time_hint") })}
      ${f("time_max", this._t("p_time_max"), d.tmax, { field: "tmax", unit: "m:ss", hint: this._t("p_time_hint") })}
    </div>`;
  }

  // The values the previews draw with: the pours of the draft that parse
  // (a pour with a broken number is left out until it is fixed).
  _pLenient() {
    const d = this._pour.draft;
    const pours = [];
    let lastStart = -1;
    let lastShare = 0;
    d.pours.forEach((x, i) => {
      const s = pourTime(x.start);
      const last = i === d.pours.length - 1;
      const h = last ? 1 : (pourNum(x.share) ?? NaN) / 100;
      if (s == null || !Number.isFinite(h) || h <= lastShare || s <= lastStart || h > 1) return;
      lastStart = s;
      lastShare = h;
      const lo = String(x.fmin).trim() === "" ? null : pourNum(x.fmin);
      const hi = String(x.fmax).trim() === "" ? null : pourNum(x.fmax);
      pours.push({ start: s, share: h, flow_min: lo, flow_max: hi });
    });
    const a = pourTime(d.tmin);
    const b = pourTime(d.tmax);
    return { pours, time_min: a == null ? 120 : a, time_max: b == null ? 150 : b };
  }

  _pTotal() {
    const p = this._pour;
    const dose = pourNum(p.dose);
    const ratio = pourNum(p.draft.ratio);
    return dose != null && dose > 0 && ratio != null && ratio > 0 ? { dose, ratio, total: dose * ratio } : null;
  }

  // The preview: the profile's water course for a chosen dose (view only),
  // as the pump profile's preview (decision D99).
  _pPreviewHtml(_errors) {
    const p = this._pour;
    const t = this._pTotal();
    const doseBad = pourNum(p.dose) == null || pourNum(p.dose) <= 0;
    const total = t ? t.total : 15 * (pourNum(p.draft.ratio) || 15);
    const m = pourModel(this._pLenient(), total);
    const W = Math.max(200, this._width ? this._width - 32 - 26 : 560);
    const H = EDITOR_GRAPH_H;
    const graph = pourGraphHtml(m, {
      W, H, left: EDITOR_AXIS_W, right: W - 4, top: 4, bottom: H - 2,
      fmt: (g) => `${this._num(Math.round(g * 10) / 10, 1)} g`,
      name: (n, short) => (short ? String(n) : this._t("p_pour_n", { n })),
      cls: { graph: "graph", chips: "chips", chip: "chip", names: "names", name: "pname" },
      axis: [`${this._num(Math.round(total))} g`, "0 g"],
      label: this._t("p_preview_label"),
    });
    const err = doseBad
      ? `<span class="err" role="alert" data-error="pdose">${this._icon(ICON_ALERT)}<span>${escapeHtml(this._t("p_dose_err"))}</span></span>`
      : "";
    return `<div class="pv" data-role="pv">
      <div class="phead"><span class="title">${escapeHtml(this._t("p_preview"))}</span></div>
      <div class="prow${this._narrow ? " narrow" : ""}">
        <label class="fld${doseBad ? " bad" : ""}"><span class="lbl">${escapeHtml(this._t("p_dose"))}</span>
          <span class="in"><input class="text${doseBad ? " invalid" : ""}" type="text" inputmode="decimal" autocomplete="off" data-action="p-set" data-field="pdose" data-focus="f:pdose" value="${escapeHtml(p.dose)}"${doseBad ? ' aria-invalid="true"' : ""}><span class="unit">g</span></span></label>
        <div class="tot" data-role="total" data-patch="ptot">${t ? `${escapeHtml(this._t("p_total"))}<b>${escapeHtml(this._num(Math.round(t.total * 10) / 10, 1))} g</b>` : escapeHtml(this._t("p_total_open"))}</div>
      </div>
      ${err}
      <p class="hint">${escapeHtml(this._t("p_preview_hint"))}</p>
      <div class="gwrap" data-patch="graph">${graph}</div>
    </div>`;
  }

  _pPoursHtml(errors) {
    const p = this._pour;
    const d = p.draft;
    const ro = this._readOnly;
    const L = this._pLimits;
    const t = this._pTotal();
    const last = d.pours.length - 1;
    let prevG = 0;
    const items = d.pours.map((x, i) => {
      const n = i + 1;
      const isLast = i === last;
      const h = isLast ? 100 : pourNum(x.share);
      const g = h != null && t ? (h / 100) * t.total : null;
      const inc = g != null ? g - prevG : null;
      if (g != null) prevG = g;
      const share = isLast
        ? `<div class="fld ro" data-role="share-locked"><span class="lbl">${escapeHtml(this._t("p_share"))}</span><span class="endv"><b>${escapeHtml(this._pShare(100))} %</b><small>${escapeHtml(this._t("p_locked"))}</small></span></div>`
        : this._pInput(`${x.uid}:share`, this._t("p_share"), x.share, { field: "share", uid: x.uid, unit: "%", decimal: true, error: errors[`${x.uid}:share`], readonly: ro });
      const water = `<div class="fld ro" data-role="grams" data-patch="pg-${x.uid}"><span class="lbl">${escapeHtml(this._t("p_water", { dose: p.dose }))}</span><span class="endv">${g != null
        ? `<b>${escapeHtml(this._num(Math.round(g * 10) / 10, 1))} g</b><small>${escapeHtml(isLast ? this._t("p_end_note") : inc >= 0 ? this._t("p_pour_more", { g: this._num(Math.round(inc * 10) / 10, 1) }) : "–")}</small>`
        : "<b>–</b>"}</span></div>`;
      const bad = ["start", "share", "flow"].some((k) => errors[`${x.uid}:${k}`]);
      return `<li class="pour${bad ? " bad" : ""}" data-role="pour" data-uid="${x.uid}">
        <div class="phead"><span class="pn">${escapeHtml(this._t(isLast ? "p_pour_end" : "p_pour_n", { n }))}</span>
          <span class="pbtn"><button class="btn icon danger" type="button" data-action="p-remove" data-uid="${x.uid}" aria-label="${escapeHtml(this._t("p_remove"))}" title="${escapeHtml(this._t("p_remove"))}"${ro || d.pours.length <= L.pours.min ? " disabled" : ""}>${this._icon(ICON_CLOSE)}</button></span></div>
        <div class="pfields${this._narrow ? " narrow" : ""}">
          ${this._pInput(`${x.uid}:start`, this._t("p_start"), x.start, { field: "start", uid: x.uid, unit: "m:ss", error: errors[`${x.uid}:start`], readonly: ro })}
          ${share}
          ${water}
          ${this._pInput(`${x.uid}:fmin`, this._t("p_slow"), x.fmin, { field: "fmin", uid: x.uid, unit: "g/s", decimal: true, hint: this._t("p_optional"), error: errors[`${x.uid}:flow`], errKey: `${x.uid}:flow`, readonly: ro })}
          ${this._pInput(`${x.uid}:fmax`, this._t("p_fast"), x.fmax, { field: "fmax", uid: x.uid, unit: "g/s", decimal: true, hint: this._t("p_optional"), error: errors[`${x.uid}:flow`], errKey: `${x.uid}:flow`, quiet: true, readonly: ro })}
        </div></li>`;
    }).join("");
    const cerr = errors.pours;
    return `<div class="pours">
      <div class="phases-head" data-patch="phases-head"><span class="title">${escapeHtml(this._t("p_pours"))}</span><span class="lbl">${escapeHtml(this._t("of", { n: d.pours.length, max: L.pours.max }))}</span></div>
      <span class="slot" data-patch="perr-pours">${cerr ? `<p class="err" role="alert" data-error="pours">${this._icon(ICON_ALERT)}<span>${escapeHtml(cerr.text)}</span></p>` : ""}</span>
      <ol class="plist" data-role="pours">${items}</ol>
      <div class="sr" aria-live="polite" data-role="announce" data-patch="announce">${escapeHtml(this._announce)}</div>
      <button class="btn wide" type="button" data-action="p-add"${ro || d.pours.length >= L.pours.max ? " disabled" : ""}>${this._icon(ICON_PLUS)}<span>${escapeHtml(this._t("p_add"))}</span></button>
    </div>`;
  }
}

// Theme tokens only: fields and surfaces from the text and card colours
// (color-mix), never the input fill tokens (unset in themes without modes).
CoffeeAssistantProfileEditor.styles = `
  :host { display: block; }
  ha-card { position: relative; display: flex; flex-direction: column; gap: 12px; padding: 16px; box-sizing: border-box; color: var(--primary-text-color); font-family: var(--ha-font-family-body, inherit); }
  svg { fill: currentColor; }
  button svg { width: 20px; height: 20px; flex: none; }
  .state { padding: 8px 0; color: var(--secondary-text-color); }
  .lbl { font-size: 12px; color: var(--secondary-text-color); letter-spacing: 0.2px; }
  .head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .chooser { display: flex; flex-direction: column; gap: 4px; flex: 1 1 220px; min-width: 0; }
  select, input.text { height: 44px; box-sizing: border-box; border: 1px solid color-mix(in srgb, var(--primary-text-color) 18%, transparent); border-radius: 12px; padding: 0 12px; background: color-mix(in srgb, var(--primary-text-color) 7%, var(--card-background-color, transparent)); color: var(--primary-text-color); font: inherit; font-size: 16px; min-width: 0; width: 100%; }
  select option, select optgroup { background: var(--card-background-color); color: var(--primary-text-color); }
  input.text.invalid { border-color: var(--error-color); }
  input:focus-visible, select:focus-visible, button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
  .badges { display: flex; gap: 6px; align-items: center; min-height: 44px; }
  .badge { padding: 2px 8px; border-radius: 10px; font-size: 11px; line-height: 1.5; color: var(--secondary-text-color); background: color-mix(in srgb, var(--primary-text-color) 9%, transparent); white-space: nowrap; }
  .badge.mod { color: var(--primary-text-color); background: color-mix(in srgb, ${WARN_COLOR} 22%, transparent); border: 1px solid ${WARN_COLOR}; }
  .actions { display: flex; gap: 8px; margin-left: auto; }
  .btn { display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-width: 44px; height: 44px; padding: 0 14px; border: none; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 10%, transparent); color: var(--primary-text-color); font: inherit; font-size: 14px; cursor: pointer; box-sizing: border-box; }
  .btn.icon { width: 44px; padding: 0; }
  .btn.primary { background: var(--primary-color); color: var(--text-primary-color); }
  .btn.danger { color: var(--error-color); }
  .btn.danger-fill { background: var(--error-color); color: var(--text-primary-color); }
  .btn.wide, .exits > .btn { align-self: flex-start; }
  .btn[disabled], .seg button[disabled], .step button[disabled] { opacity: 0.45; cursor: not-allowed; }
  .namebox { display: flex; flex-direction: column; gap: 6px; }
  .name { display: flex; flex-direction: column; gap: 4px; max-width: 420px; }
  .hint { margin: 0; font-size: 13px; color: var(--secondary-text-color); }
  .status { margin: 0; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; color: var(--secondary-text-color); }
  .status.bad, .err { color: var(--error-color); }
  .status svg, .err svg { width: 16px; height: 16px; }
  .err { display: flex; align-items: center; gap: 6px; font-size: 12px; flex-basis: 100%; }
  .graph { position: relative; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
  .slot { display: contents; }
  .statuses { display: flex; flex-direction: column; gap: 6px; }
  .statuses:empty { display: none; }
  .loose { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 4px; }
  .hint.ov { flex-basis: 100%; font-size: 12px; color: var(--secondary-text-color); }
  .hint.pmin { flex-basis: 100%; font-size: 12px; color: var(--secondary-text-color); }
  .hint.warn { color: ${WARN_COLOR}; }
  .graph.empty { height: ${EDITOR_GRAPH_H + 34}px; }
  .graph.note { padding: 8px 0; color: var(--secondary-text-color); font-size: 13px; }
  .graph svg { display: block; width: 100%; }
  .graph .axis { font-size: 10px; fill: var(--secondary-text-color); }
  .graph svg text[data-role="flow-target"], .graph svg text[data-role="pressure-target"] { font-size: 10px; fill: var(--primary-text-color); paint-order: stroke; stroke: var(--card-background-color); stroke-width: 4px; stroke-linejoin: round; }
  .graph .base, .graph .tick { stroke: var(--divider-color); stroke-width: 1; }
  .graph .band { fill: color-mix(in srgb, var(--primary-color) 16%, transparent); }
  .graph svg { -webkit-tap-highlight-color: transparent; }
  .graph .hit { fill: transparent; cursor: pointer; outline: none; -webkit-tap-highlight-color: transparent; }
  .graph .hit:focus, .graph .hit:focus-visible { outline: none; }
  .chips, .names { position: relative; height: 16px; }
  .chip { position: absolute; top: 0; box-sizing: border-box; height: 14px; padding: 0 6px; border-radius: 7px; background: color-mix(in srgb, var(--primary-text-color) 9%, transparent); color: var(--secondary-text-color); font-size: 10px; line-height: 14px; text-align: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .pname { position: absolute; top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: center; font-size: 11px; color: var(--secondary-text-color); }
  .pname.on { color: var(--primary-text-color); font-weight: var(--ha-font-weight-medium, 500); }
  .phases-head { display: flex; justify-content: space-between; align-items: baseline; }
  .phases-head .title { font-weight: var(--ha-font-weight-medium, 500); }
  .phases { display: flex; flex-direction: column; gap: 8px; }
  .phase { display: flex; align-items: center; gap: 4px; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 5%, var(--card-background-color, transparent)); border: 1px solid color-mix(in srgb, var(--primary-text-color) 10%, transparent); }
  .phase.bad { border-color: var(--error-color); }
  .phase.dragging { position: relative; z-index: 2; box-shadow: 0 4px 12px color-mix(in srgb, var(--primary-text-color) 30%, transparent); }
  .phase.open { flex-direction: column; align-items: stretch; gap: 0; }
  .obody { display: flex; flex-direction: column; gap: 12px; padding: 4px 12px 12px; }
  .handle { width: 44px; height: 44px; flex: none; border: none; background: none; color: var(--secondary-text-color); cursor: grab; touch-action: none; display: flex; align-items: center; justify-content: center; }
  .sum { box-sizing: border-box; flex: 1; min-width: 0; min-height: 56px; display: flex; align-items: center; gap: 10px; border: none; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; padding: 6px 0 6px 0; }
  .num { min-width: 20px; font-variant-numeric: tabular-nums; color: var(--secondary-text-color); font-size: 13px; }
  .txt { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .pn { font-size: 14px; font-weight: var(--ha-font-weight-medium, 500); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .line { font-size: 12px; color: var(--secondary-text-color); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .dot { color: var(--error-color); display: flex; }
  .chev { width: 44px; height: 44px; flex: none; align-items: center; justify-content: center; color: var(--secondary-text-color); display: flex; }
  /* The open head repeats the folded row's geometry: handle, number, name and
     the fold button keep their place; only the tools are added. */
  .ohead { display: flex; align-items: center; gap: 4px; }
  .otools { display: flex; align-items: center; gap: 4px; flex: none; }
  .phase .pn { font-size: 16px; line-height: 22px; }
  .phase > .sum:first-child, .ohead > .sum:first-child { padding-left: 14px; }
  .pname-field { cursor: text; }
  .ohead .sum { cursor: default; }
  .ohead .btn.chev { background: none; }
  .phase input.pn { display: block; width: 100%; box-sizing: border-box; height: 22px; line-height: 22px; margin: 0; padding: 0; border: none; border-radius: 0; background: transparent; color: inherit; font: inherit; font-size: 16px; font-weight: var(--ha-font-weight-medium, 500); box-shadow: 0 1px 0 color-mix(in srgb, var(--primary-text-color) 30%, transparent); outline: none; text-overflow: ellipsis; }
  .phase input.pn:focus { box-shadow: 0 2px 0 var(--primary-color); }
  .form { display: grid; grid-template-columns: max-content 1fr; align-items: center; gap: 10px 14px; }
  .ctl { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
  .seg { display: flex; border-radius: 12px; overflow: hidden; background: color-mix(in srgb, var(--primary-text-color) 7%, var(--card-background-color, transparent)); min-width: 0; }
  .seg button { flex: 1 1 auto; height: 44px; min-width: 44px; padding: 0 12px; border: none; background: transparent; color: var(--secondary-text-color); font: inherit; font-size: 13px; cursor: pointer; white-space: nowrap; }
  .seg button.on { color: var(--primary-text-color); background: color-mix(in srgb, var(--primary-color) 24%, transparent); box-shadow: inset 0 0 0 1px var(--primary-color); border-radius: 12px; }
  /* One colour system (1.2.0a1): power yellow (the pump token), flow green, pressure raspberry. */
  .seg button.gr { padding: 0 8px; }
  .seg button.gr svg { display: block; width: 28px; height: 16px; margin: 0 auto; pointer-events: none; }
  .seg button.pwr.on { background: color-mix(in srgb, ${PUMP_COLOR} 22%, transparent); box-shadow: inset 0 0 0 1px ${PUMP_COLOR}; }
  .seg button.flw.on { background: color-mix(in srgb, ${FLOW_COLOR} 24%, transparent); box-shadow: inset 0 0 0 1px ${FLOW_COLOR}; }
  .seg button.prs.on { background: color-mix(in srgb, ${PRESSURE_COLOR} 20%, transparent); box-shadow: inset 0 0 0 1px ${PRESSURE_COLOR}; }
  .sw.lim.on i { background: ${PRESSURE_COLOR}; }
  .step { display: flex; align-items: center; height: 44px; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 7%, var(--card-background-color, transparent)); box-sizing: border-box; }
  .step.invalid { box-shadow: inset 0 0 0 1px var(--error-color); }
  .step button { -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; touch-action: manipulation; width: 44px; height: 44px; border: none; background: none; color: var(--primary-text-color); cursor: pointer; display: flex; align-items: center; justify-content: center; }
  .step input { width: 56px; height: 44px; box-sizing: border-box; border: none; background: transparent; color: var(--primary-text-color); font: inherit; font-size: 16px; font-weight: var(--ha-font-weight-medium, 500); text-align: right; font-variant-numeric: tabular-nums; }
  .step .unit { min-width: 24px; padding-left: 4px; font-size: 13px; color: var(--secondary-text-color); }
  .sw { height: 44px; border: none; background: none; color: var(--secondary-text-color); display: flex; align-items: center; gap: 8px; font: inherit; font-size: 12px; padding: 0 4px; cursor: pointer; white-space: nowrap; }
  .sw i { display: block; width: 34px; height: 20px; border-radius: 10px; background: color-mix(in srgb, var(--primary-text-color) 25%, transparent); position: relative; }
  .sw i b { position: absolute; top: 3px; left: 3px; width: 14px; height: 14px; border-radius: 7px; background: var(--card-background-color); }
  .sw.on { color: var(--primary-text-color); }
  .sw.on i { background: var(--primary-color); }
  .sw.on i b { left: 17px; }
  .exits { display: flex; flex-direction: column; gap: 8px; }
  .exits-head { display: flex; justify-content: space-between; gap: 8px; }
  .exit { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 8px; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 4%, transparent); }
  .seg.op button { min-width: 44px; padding: 0; font-size: 16px; }
  .obody > .otools { justify-content: flex-end; }
  .head.narrow .actions { margin-left: 0; width: 100%; justify-content: flex-end; }
  .confirm { position: absolute; inset: 0; z-index: 5; display: grid; place-items: center; padding: 16px; border-radius: inherit; background: color-mix(in srgb, var(--card-background-color) 85%, transparent); }
  .confirm .box { max-width: 360px; padding: 16px; border-radius: 12px; background: var(--card-background-color); box-shadow: 0 4px 16px color-mix(in srgb, var(--primary-text-color) 25%, transparent); }
  .confirm .title { font-weight: var(--ha-font-weight-medium, 500); margin-top: 0; }
  .confirm .row { display: flex; justify-content: flex-end; gap: 8px; }
  .form.narrow { grid-template-columns: 1fr; gap: 6px; }
  .badge.kind { color: var(--primary-text-color); background: color-mix(in srgb, var(--primary-color) 18%, transparent); }
  .pgrid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }
  .pgrid .wide { grid-column: 1 / -1; }
  .fld { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .fld.bad input.text { border-color: var(--error-color); }
  .in { display: flex; align-items: center; gap: 6px; min-width: 0; }
  .unit { min-width: 28px; font-size: 13px; color: var(--secondary-text-color); white-space: nowrap; }
  .err { align-items: flex-start; }
  .pv { display: flex; flex-direction: column; gap: 8px; padding: 8px 12px 12px; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 5%, var(--card-background-color, transparent)); border: 1px solid color-mix(in srgb, var(--primary-text-color) 10%, transparent); }
  .pv .prow { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px; }
  .pv .prow .fld { flex: 0 0 150px; }
  .pv .tot { font-size: 14px; min-height: 44px; display: flex; align-items: center; font-variant-numeric: tabular-nums; }
  .pv .tot b { font-weight: var(--ha-font-weight-medium, 500); margin: 0 4px; }
  .pv .title, .pours .title, .phead .title { font-weight: var(--ha-font-weight-medium, 500); }
  .gwrap { min-width: 0; }
  .graph .win { fill: color-mix(in srgb, var(--primary-color) 14%, transparent); }
  .pours { display: flex; flex-direction: column; gap: 8px; }
  .phead { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .plist { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; }
  .pour { display: flex; flex-direction: column; gap: 8px; padding: 8px 12px 12px; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 5%, var(--card-background-color, transparent)); border: 1px solid color-mix(in srgb, var(--primary-text-color) 10%, transparent); }
  .pour.bad { border-color: var(--error-color); }
  .pbtn { display: flex; gap: 4px; }
  .pfields { display: grid; grid-template-columns: repeat(auto-fit, minmax(128px, 1fr)); gap: 10px; }
  .fld.ro .endv { font-size: 14px; min-height: 44px; display: flex; flex-direction: column; justify-content: center; font-variant-numeric: tabular-nums; }
  .endv b { font-weight: var(--ha-font-weight-medium, 500); font-size: 16px; }
  .endv small { font-size: 12px; color: var(--secondary-text-color); }
  .confirm .box.wide { max-width: 440px; width: 100%; }
  .kinds { display: flex; flex-direction: column; gap: 8px; margin: 12px 0; }
  .kindbtn { display: flex; align-items: center; gap: 14px; text-align: left; min-height: 64px; padding: 10px 14px; border: 1px solid color-mix(in srgb, var(--primary-text-color) 18%, transparent); border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 7%, var(--card-background-color, transparent)); color: var(--primary-text-color); font: inherit; cursor: pointer; }
  .kindbtn:hover { border-color: var(--primary-color); }
  .kindbtn svg { width: 24px; height: 24px; flex: none; color: var(--primary-color); }
  .kindbtn span { display: flex; flex-direction: column; gap: 2px; }
  .kindbtn b { font-weight: var(--ha-font-weight-medium, 500); font-size: 15px; }
  .kindbtn small { font-size: 12px; color: var(--secondary-text-color); }
  .pgrid.narrow, .pfields.narrow { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pv .prow.narrow .fld { flex: 1 1 130px; }
`;

CoffeeAssistantProfileEditor.math = { previewEase, transitionGraph, editorPower, editorCap, editorWithCap, pourNum, pourTime, pourFmtTime, pourValidate, pourErrorKey, pourPayload, pourDraftOf, pourModel, pourLimitsOf, draftFromDefinition, definitionFromDraft, editorMove, editorDropIndex, editorPhaseHits, editorPumpMode, ownParamLabel };

// ===================================================================
// The separate pour-over recipe editor card of 1.1.0b1
// (`custom:coffee-assistant-pourover-editor`) is gone: pour-over profiles
// are a kind of profile in `custom:coffee-assistant-profile-editor`
// (1.1.0b2, decision 0062, D90). A dashboard that still has the old card
// shows a note instead of breaking.
// ===================================================================

const POUR_EDITOR_MOVED = {
  en: "The pour-over editor was replaced by the profile editor: use the card “custom:coffee-assistant-profile-editor” and choose a pour-over profile.",
  de: "Der Pourover-Editor wurde durch den Profil-Editor ersetzt: Nimm die Karte „custom:coffee-assistant-profile-editor“ und wähle ein Pourover-Profil.",
};

class CoffeeAssistantPouroverEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._render();
  }

  static getStubConfig() {
    return { type: "custom:coffee-assistant-profile-editor" };
  }

  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  get hass() {
    return this._hass;
  }

  getCardSize() {
    return 2;
  }

  _render() {
    const html = `<style>:host { display: block; } ha-card { display: block; padding: 16px; color: var(--secondary-text-color); font-family: var(--ha-font-family-body, inherit); font-size: 14px; }</style><ha-card data-role="moved">${escapeHtml(POUR_EDITOR_MOVED[lang(this._hass)] || POUR_EDITOR_MOVED.en)}</ha-card>`;
    if (html !== this._html) {
      this._html = html;
      this.shadowRoot.innerHTML = html;
    }
  }
}

// Pure helpers, for tests (tests/card_flow_test.mjs).
CoffeeAssistantBrewCard.math = { LiveDisplay, StepHold, HOLD_DELAY_MS, HOLD_INTERVAL_MS, HOLD_FAST_AFTER_MS, HOLD_FAST_INTERVAL_MS, HOLD_MOVE_PX, observedOnly, monotone, smoothedFlow, displayProfile, parseFlowSmoothing, despike, isotonic, trendFlow, throttleView, powerSteps, stepAt, hasPump, escapeHtml, profilePreview, previewFlowLevel, previewArt, isProfileSelect, findBeanSelect, beanNoneOnly, setFeatureHidden, layoutChips, profileName, BUILTIN_PROFILES, foldText, recipeShortName, pickerModel, profileModel, beanModel, beanUsageGroup, beanNameError, beanRenameHint, miniGraphHtml, formatLastUsed, recipeValuesLine, findRecipeSelect, findGrindNumber, findDoseNumber, findBrewSwitch, grindStep, STEP_CLEAR, formatGrind, grindController, recipeModified, recipeMenu, suggestRecipeName, suggestCopyName, pourRecipeNames, stopExits, stopTargetKeys, isStopExit, stopTargetText, previewChipItems, sharedPressureAxis, sharedWeightAxis, sharedGrid, gridAxis, timeTicks, timeLabel, timeBudget, pressureAt };
// The motion settings, for tests (``scale`` slows every transition down).
CoffeeAssistantBrewCard.motion = MOTION;

if (!customElements.get("coffee-assistant-brew-card")) {
  customElements.define("coffee-assistant-brew-card", CoffeeAssistantBrewCard);
}
if (!customElements.get("coffee-assistant-brew-view")) {
  customElements.define("coffee-assistant-brew-view", CoffeeAssistantBrewView);
}
if (!customElements.get("coffee-assistant-rating")) {
  customElements.define("coffee-assistant-rating", CoffeeAssistantRating);
}
if (!customElements.get("coffee-assistant-delete-dialog")) {
  customElements.define("coffee-assistant-delete-dialog", CoffeeAssistantDeleteDialog);
}
if (!customElements.get("coffee-assistant-brew-card-editor")) {
  customElements.define("coffee-assistant-brew-card-editor", CoffeeAssistantBrewCardEditor);
}
if (!customElements.get("coffee-assistant-profile-preview")) {
  customElements.define("coffee-assistant-profile-preview", CoffeeAssistantProfilePreview);
}

if (!customElements.get("coffee-assistant-bean-select")) {
  customElements.define("coffee-assistant-bean-select", CoffeeAssistantBeanSelect);
}
if (!customElements.get("coffee-assistant-profile-select")) {
  customElements.define("coffee-assistant-profile-select", CoffeeAssistantProfileSelect);
}
if (!customElements.get("coffee-assistant-recipe-select")) {
  customElements.define("coffee-assistant-recipe-select", CoffeeAssistantRecipeSelect);
}
if (!customElements.get("coffee-assistant-editor-profile-pick")) {
  customElements.define("coffee-assistant-editor-profile-pick", CoffeeAssistantEditorProfilePick);
}
if (!customElements.get("coffee-assistant-profile-editor")) {
  customElements.define("coffee-assistant-profile-editor", CoffeeAssistantProfileEditor);
}
if (!customElements.get("coffee-assistant-pourover-editor")) {
  customElements.define("coffee-assistant-pourover-editor", CoffeeAssistantPouroverEditor);
}
// Tile feature (1.0.0b7): the grind setting, last in the recipe tile.
if (!customElements.get("coffee-assistant-grind-select")) {
  customElements.define("coffee-assistant-grind-select", CoffeeAssistantGrindSelect);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "coffee-assistant-brew-card")) {
  const l = (navigator.language || "en").toLowerCase().startsWith("de") ? "de" : "en";
  window.customCards.push({
    type: "coffee-assistant-brew-card",
    name: STRINGS[l].picker_name,
    description: STRINGS[l].picker_desc,
    preview: false,
    documentationURL: "https://github.com/radecke/ha-coffee-assistant",
  });
}

// Card (1.0.0): the profile editor.
if (!window.customCards.some((c) => c.type === "coffee-assistant-profile-editor")) {
  const l = (navigator.language || "en").toLowerCase().startsWith("de") ? "de" : "en";
  window.customCards.push({
    type: "coffee-assistant-profile-editor",
    name: EDITOR_STRINGS[l].picker_name,
    description: EDITOR_STRINGS[l].picker_desc,
    preview: false,
    documentationURL: "https://github.com/radecke/ha-coffee-assistant",
  });
}

// Tile feature: under the profile select's select-options feature.
window.customCardFeatures = window.customCardFeatures || [];
if (!window.customCardFeatures.some((f) => f.type === "coffee-assistant-profile-preview")) {
  const l = (navigator.language || "en").toLowerCase().startsWith("de") ? "de" : "en";
  window.customCardFeatures.push({
    type: "coffee-assistant-profile-preview",
    name: STRINGS[l].preview_name,
    configurable: false,
    isSupported: (hass, context) => isProfileSelect(hass, context),
  });
}
// Tile feature: the bean, first in the profile select's tile.
if (!window.customCardFeatures.some((f) => f.type === "coffee-assistant-bean-select")) {
  const l = (navigator.language || "en").toLowerCase().startsWith("de") ? "de" : "en";
  window.customCardFeatures.push({
    type: "coffee-assistant-bean-select",
    name: STRINGS[l].bean_select_name,
    configurable: false,
    isSupported: (hass, context) => isProfileSelect(hass, context),
  });
}

// Tile feature (1.2.0a7): the tile's own profile select with its icon.
if (!window.customCardFeatures.some((f) => f.type === "coffee-assistant-profile-select")) {
  const l = (navigator.language || "en").toLowerCase().startsWith("de") ? "de" : "en";
  window.customCardFeatures.push({
    type: "coffee-assistant-profile-select",
    name: STRINGS[l].profile_select_name,
    configurable: false,
    isSupported: (hass, context) => isProfileSelect(hass, context),
  });
}

// Tile feature (0.9.0): the recipe, first row in the profile select's tile.
if (!window.customCardFeatures.some((f) => f.type === "coffee-assistant-recipe-select")) {
  const l = (navigator.language || "en").toLowerCase().startsWith("de") ? "de" : "en";
  window.customCardFeatures.push({
    type: "coffee-assistant-recipe-select",
    name: STRINGS[l].recipe_select_name,
    configurable: false,
    isSupported: (hass, context) => isProfileSelect(hass, context),
  });
}

// Tile feature (1.0.0b7): the grind setting, last row in the recipe tile.
if (!window.customCardFeatures.some((f) => f.type === "coffee-assistant-grind-select")) {
  const l = (navigator.language || "en").toLowerCase().startsWith("de") ? "de" : "en";
  window.customCardFeatures.push({
    type: "coffee-assistant-grind-select",
    name: STRINGS[l].grind_select_name,
    configurable: false,
    isSupported: (hass, context) => isProfileSelect(hass, context),
  });
}

console.info(`%c COFFEE-ASSISTANT-BREW-CARD %c ${CARD_VERSION} `, "font-weight:600", "");
