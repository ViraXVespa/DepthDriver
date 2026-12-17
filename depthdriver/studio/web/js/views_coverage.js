// Coverage: "which of the game's slots are filled?" (rebuild design
// §7.9). The first line is the state, in words — "0 of 2 slots filled" —
// and there is no bar: a lone fill echoing its own number is prohibited
// (§3, §11 resolution 1), so the words carry it until slot states could
// give a bar segments that mean something. Every slot is a row: its
// name, what the game needs it for in the game's words, its state, and
// one primary action whose label matches what happens. Search and type
// filters are furniture at scale only (rule E6) — a 2-slot game gets
// two rows, immediately. What counts as done lives behind its
// disclosure; explanation stands in front of data only where data is
// absent (the zero-slot state).
import { get } from "./api.js";
import * as live from "./live.js";
import { app, go } from "./state.js";
import { errorBox, h } from "./ui.js";
import { human } from "./subject_ui.js";
import { badge } from "./states.js";

// Search and filters appear when the list outgrows a screenful — the
// same threshold Verify uses (rule E6's uniform default).
const SEARCH_MIN = 8;

// The game's own words for what a type is for, when the game gave any.
const typeNote = (t) => ((app.info.type_meta || {})[t] || {}).note || "";

let filterType = "", filterText = "";

function slotRow(s) {
  const name = human(s.id);
  const action = s.subject
    ? h("a", { class: "btn", href: `#/s/${s.id}` }, `Open ${name}`)
    : h("a", { class: "btn primary", href: `#/new/${s.type}?name=${encodeURIComponent(s.id)}&id=${encodeURIComponent(s.id)}` }, `Start ${name}`);
  return h("div", { class: "slot-row" },
    h("div", { class: "grow" }, h("b", {}, name),
      h("small", {}, typeNote(s.type) || human(s.type))),
    badge(s.state),
    action);
}

function coveragePage(data) {
  const all = data.all || [];
  const filled = all.filter((s) => s.state === "sent").length;
  if (!all.length) {
    // The zero-slot state keeps its explanation: slots are defined by
    // the game, and until it names any there is nothing to track.
    return h("div", {},
      h("p", { class: "muted" },
        "A slot is something the game uses — a character, a place, a sound — that the studio can make and send back. "
        + "This game has not named any slots yet: the game names them in its settings file on the PC (depthdriver.toml, the coverage list). "
        + "Until it does, there is nothing for Coverage to track — everything you make from Home works as usual."));
  }
  const q = filterText.trim().toLowerCase();
  const shown = all.filter((s) => (!filterType || s.type === filterType)
    && (!q || s.id.includes(q) || human(s.type).toLowerCase().includes(q)));
  const types = [...new Set(all.map((s) => s.type))].sort();
  return h("div", {},
    h("div", { class: "verdict-line" }, h("div", { class: "t-display" }, `${filled} of ${all.length} slots filled.`)),
    h("details", { class: "details" }, h("summary", {}, "What counts as done?"),
      h("p", { class: "small" }, "A slot is filled when something made here for it has been sent to the game. "
        + "A subject standing in a slot reads In progress until it is sent; a slot with no subject yet reads Empty. "
        + "A slot whose subject changed after it was sent reads Out of date, and counts as unfilled until it is sent again.")),
    types.length > 1 && all.length > SEARCH_MIN
      ? h("div", { class: "row", style: { margin: "10px 0" } },
          ...["", ...types].map((t) => h("button", { class: "chip" + (t === filterType ? " link" : ""),
            onclick: () => { filterType = t; paint(); } },
            t ? `${human(t)} (${all.filter((s) => s.type === t).length})` : `All (${all.length})`)))
      : null,
    shown.length
      ? h("div", { class: "slot-list" }, shown.map(slotRow))
      : h("p", { class: "muted" }, "No slots match that search."));
}

// The search control lives outside the redrawn region (like Verify's),
// so what the person typed never moves while the page re-reads itself.
let paint = () => {};

export async function coverage({ query }) {
  // The Build list has its own page now (the Build tab); old links land there.
  if (query.show === "build") {
    go("#/build");
    return { title: "Build", node: h("p", { class: "muted pad" }, "Taking you to the Build page…"), tab: "build" };
  }
  const holder = h("div");
  let lastData = null;
  const count = h("span", { class: "verify-count" });
  const search = h("input", { type: "text", value: filterText,
    oninput: () => { filterText = search.value; paint(); } });
  const clear = h("button", { class: "btn", onclick: () => { filterText = ""; search.value = ""; paint(); } }, "Clear");
  const searchRow = h("div", { class: "verify-search" },
    h("label", { class: "field" }, h("span", {}, "Find a slot"), search), count, clear);
  paint = () => {
    if (!lastData) return;
    const all = lastData.all || [];
    if (all.length <= SEARCH_MIN && filterText) { filterText = ""; search.value = ""; }
    searchRow.hidden = all.length <= SEARCH_MIN;
    count.textContent = `${all.filter((s) => !filterText || s.id.includes(filterText.trim().toLowerCase())).length} of ${all.length}`;
    clear.disabled = !filterText;
    holder.replaceChildren(coveragePage(lastData));
  };
  const draw = async () => {
    const res = await get("/coverage");
    if (!res.ok) { holder.replaceChildren(errorBox(res.data)); return; }
    lastData = res.data;
    paint();
  };
  // The live beat: slots fill as subjects are sent to the game, so the
  // page re-reads while it sits open — a failed read keeps the page.
  const refresh = async () => {
    const res = await get("/coverage");
    if (!res.ok) return;
    lastData = res.data;
    await live.preserve(holder, async () => paint());
  };
  await draw();
  return { title: "Coverage", node: h("div", {}, searchRow, holder), tab: "coverage", refresh, refreshSeconds: 5 };
}
