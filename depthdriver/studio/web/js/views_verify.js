// Verify: the place to clear what only a human can confirm (rebuild design
// §7.12). The page is the remaining work: the game's unmarked workflows,
// step actions and step kinds, grouped and folded, plus the repo plan items
// waiting for someone with the hardware and the setups whose workflow file
// is missing — counted in the totals, named below the groups, with nothing
// to run until the file is saved. Confirming writes through
// POST /status, so the Build list updates and the check leaves this list.
//
// The header is one line and its bar — "128 of 396 marked" over a single
// proportion — and nothing else on the page restates those numbers. Reports
// are a line, not a card: reporting itself lives behind the chrome's one
// bug button, and this line is the one place new reports are counted.
// Search is a first-class control (labelled, clearable, carrying its own
// result count) pinned above the list, outside the redrawn region, so what
// the person typed never moves while the list re-reads itself.
import { get, post } from "./api.js";
import * as live from "./live.js";
import { ensureName, sign } from "./me.js";
import { app, loadSubjects } from "./state.js";
import { errorBox, h, toast } from "./ui.js";
import { loadMarks, markSheet } from "./marks.js";

// Rows speak plainly: the first clause only, with the full text one tap away
// in the row's own fold — nothing is deleted, it just stops shouting where a
// choice is being presented. (The plan rows keep this shape; a pending row's
// description lives whole in its More fold, per §7.12's delta rows.)
const firstClause = (t) => String(t || "").split(/ \(|\. /)[0].trim();

// The one instruction, said once at the top of the first group (§7.12) —
// never repeated per row.
const INSTRUCTION = "Open a group, run each one, look at the result, then say if it worked.";

// The honest limit of a mark, in the design's words (§7.12), always visible.
const LIMITS = "A mark means it ran and looked right when someone ran it — it is not approval of the art.";

// Search appears when the list outgrows a screenful (design §10, rule E6's
// default) — below that the whole list is already in reach and the control
// would be furniture.
const SEARCH_MIN = 8;

// The chain kind an action belongs to, for finding a step that uses a kind.
// Mirrors chain.KIND_ALIAS in the backend — one entry — and is used only to
// place a link: a miss costs the row its link, never a count.
const kindOfAction = (a) => (a === "pixel" ? "pixelate" : a);

// ---- group progress -------------------------------------------------------
// §7.12 asks every group summary to carry its own share ("Pictures · 3 of
// 8 marked"). The payload counts each group's marks itself (#509), over
// the same sets the rows come from: data.groups maps a group word to its
// {marked, total}. A group the payload does not name falls back to a
// pending-only summary — no number on the page can be wrong.
function groupProgress(data) {
  const groups = data.groups || {};
  return (name) => groups[name] || null;
}

// ---- the row's one special thing, and its run link ------------------------

// The one thing special about this item, if anything (§7.12) — the row's
// only prose. The payload carries it as the row's note (#509): a workflow
// setup's LoRA note, an action's not-set-up note. Everything else about
// the item lives in its More fold.
function specialOf(row) {
  return row.note || null;
}

function firstSubjectOfType(t) {
  const s = (app.subjects || []).find((x) => x.type === t);
  return s ? s.id : null;
}

// A link that takes you to run the thing (§7.12): a workflow opens its
// setup; an action or a kind opens a step that uses it, on a subject of
// the step's type. When the game has no such subject yet there is no step
// to open, and the row honestly carries no link.
function linkOf(row) {
  if (row.scope === "workflows") return { href: "#/build?show=setups", words: "Open the setup" };
  if (row.scope === "actions") {
    const [t, st] = row.key.split("/");
    const sid = firstSubjectOfType(t);
    return sid ? { href: `#/s/${sid}/step/${st}`, words: "Open a step that uses this" } : null;
  }
  if (row.scope === "kinds") {
    const steps = (app.info && app.info.steps) || {};
    for (const [t, list] of Object.entries(steps)) {
      for (const st of list || []) {
        if (!(st.actions || []).some((a) => kindOfAction(a) === row.key)) continue;
        const sid = firstSubjectOfType(t);
        return sid ? { href: `#/s/${sid}/step/${st.id}`, words: "Open a step that uses this" } : null;
      }
    }
  }
  return null;
}

function verifyRow(row, onChange) {
  const confirm = async (ev) => {
    ev.currentTarget.disabled = true;
    await ensureName();
    const res = await post("/status", sign({ scope: row.scope, key: row.key, state: "working" }));
    if (!res.ok) { toast((res.data && res.data.error) || "Could not mark that."); ev.currentTarget.disabled = false; return; }
    await loadMarks();
    toast("Marked working");
    onChange();
  };
  const special = specialOf(row);
  const link = linkOf(row);
  const more = row.about || row.specs
    ? h("details", { class: "details" }, h("summary", {}, "More"),
        row.about ? h("p", { class: "small" }, row.about) : null,
        row.specs ? h("p", { class: "small" }, row.specs) : null)
    : null;
  return h("div", { class: "card verify-row", "data-key": row.key },
    h("div", { class: "grow" }, h("b", {}, row.title),
      special ? h("p", { class: "small" }, special) : null,
      link ? h("p", { class: "small" }, h("a", { href: link.href }, link.words)) : null,
      more),
    h("div", { class: "btn-row" },
      h("button", { class: "btn good", onclick: confirm }, "It works"),
      h("button", { class: "btn bad", onclick: () => markSheet({ scope: row.scope, key: row.key, title: row.title, about: row.how, onChange }) }, "It's broken")));
}

// Groups fold as the reader left them (§7.12): a group the reader has
// never touched starts with the first one open; once a group is toggled,
// its left state is authoritative across the redraw a mark causes.
const openGroups = new Set();
const touchedGroups = new Set();

// The filter text, kept across redraws like the open groups: the box itself
// lives outside the redrawn list, so what the person typed never moves
// while the list re-reads itself.
let filterText = "";

function groupOf(row) {
  if (row.group) return row.group;
  // Older snapshots (the practice demo) carry no group: fall back to the row kind.
  if (row.kind === "action") return "Step actions";
  if (row.kind === "kind") return "Step kinds";
  return "Model setups";
}

function verifyList(data, onChange, progress) {
  const left = data.pending.length;
  const pct = data.total ? Math.round((100 * data.checked) / data.total) : 0;
  const q = filterText.trim().toLowerCase();
  const shown = q
    ? data.pending.filter((row) => [row.title, row.about, row.how, groupOf(row)].join(" ").toLowerCase().includes(q))
    : data.pending;
  const groups = [];
  for (const row of shown) {
    const name = groupOf(row);
    const g = groups.find((x) => x.name === name);
    if (g) g.rows.push(row); else groups.push({ name, rows: [row] });
  }
  // A group's progress counts its whole population — the payload's marked
  // and total for the group, filtered or not; the filter's own accounting
  // is the search control's count, not the summaries'.
  const groupCard = (g, i) => {
    const prog = progress(g.name);
    const summary = prog
      ? h("span", { class: "g-name" }, `${g.name} · ${prog.marked} of ${prog.total} marked`)
      : h("span", { class: "g-name" }, `${g.name} · ${g.rows.length} to mark`);
    const fill = prog
      ? h("span", { class: "bar marked mini" }, h("span", { style: { width: `${prog.total ? Math.round((100 * prog.marked) / prog.total) : 0}%` } }))
      : null;
    return h("details", { class: "card verify-group",
        open: touchedGroups.has(g.name) ? openGroups.has(g.name) : i === 0,
        ontoggle: (ev) => { touchedGroups.add(g.name); if (ev.currentTarget.open) openGroups.add(g.name); else openGroups.delete(g.name); } },
      h("summary", {}, summary, fill),
      i === 0 ? h("p", { class: "small muted" }, INSTRUCTION) : null,
      h("div", { class: "list" }, g.rows.map((row) => verifyRow(row, onChange))));
  };
  // Waiting on hardware: last, folded, buttonless, plain about why. It
  // renders whatever state the list is in; when the groups render it joins
  // their grid as the last cell, otherwise it stands after them.
  const planCard = (data.plan || []).length ? h("details", { class: "card verify-group verify-plan" },
    h("summary", {}, h("span", { class: "g-name" }, `Waiting on hardware · ${data.plan.length}`)),
    h("p", { class: "small muted" }, "Needs the real hardware to run or confirm. Confirm it by updating the plan in the repo — there is no button here."),
    h("div", { class: "list" }, data.plan.map((row) => h("div", { class: "card verify-row", "data-key": row.key },
      h("div", { class: "grow" }, h("b", {}, row.title),
        row.about ? h("p", { class: "small" }, firstClause(row.about)) : null,
        row.about && firstClause(row.about) !== row.about
          ? h("details", { class: "details" }, h("summary", {}, "More"), h("p", { class: "small" }, row.about)) : null))))) : null;
  // Missing workflow files: counted in the header and group totals, but
  // there is nothing to run, so — like the plan card — words only, no
  // buttons, folded after the groups.
  const missingCard = (data.missing || []).length ? h("details", { class: "card verify-group verify-missing" },
    h("summary", {}, h("span", { class: "g-name" }, `Missing workflow files · ${data.missing.length}`)),
    h("p", { class: "small muted" }, "These setups are counted in the totals, but there is no saved workflow file to run yet. Save the file and the setup becomes a check to run — there is no button here."),
    h("div", { class: "list" }, data.missing.map((row) => h("div", { class: "card verify-row", "data-key": row.key },
      h("div", { class: "grow" }, h("b", {}, row.title),
        row.about ? h("p", { class: "small" }, firstClause(row.about)) : null,
        row.about && firstClause(row.about) !== row.about
          ? h("details", { class: "details" }, h("summary", {}, "More"), h("p", { class: "small" }, row.about)) : null))))) : null;
  const body = left === 0
    ? [h("div", { class: "card" }, h("p", {}, "All marked — nothing left to mark."),
        h("a", { class: "btn full", href: "#/build" }, "See the Build list")), planCard, missingCard]
    : q && !shown.length
      ? [h("div", { class: "card" }, h("p", { class: "muted" }, "Nothing left to mark matches that search.")), planCard, missingCard]
      : [h("div", { class: "verify-groups" }, groups.map((g, i) => groupCard(g, i)), planCard, missingCard)];
  return {
    shown: shown.length,
    node: h("div", {},
      h("div", { class: "card verify-head" },
        h("div", { class: "t-display" }, `${data.checked} of ${data.total} marked`),
        h("div", { class: "bar marked", style: { marginTop: "8px" } }, h("div", { style: { width: `${pct}%` } }))),
      h("p", { class: "verify-reports" },
        h("a", { href: "#/feedback" }, data.new_reports
          ? `${data.new_reports} new report${data.new_reports === 1 ? "" : "s"} →`
          : "No new reports →")),
      h("p", { class: "small verify-limits" }, LIMITS),
      (data.notProven || []).length ? h("details", { class: "card" },
        h("summary", {}, "What these checks do not prove"),
        h("ul", { class: "small" }, data.notProven.map((t) => h("li", {}, t)))) : null,
      body),
  };
}

export async function verify() {
  const holder = h("div");
  let lastData = null;
  // The search control: pinned above the list, outside the redrawn region.
  // Its count is painted from the same payload as the list, so the two can
  // never disagree.
  const count = h("span", { class: "verify-count" });
  const clear = h("button", { class: "btn", onclick: () => { filterText = ""; search.value = ""; paint(); } }, "Clear");
  const search = h("input", { type: "text", value: filterText,
    oninput: () => { filterText = search.value; paint(); } });
  const searchRow = h("div", { class: "verify-search" },
    h("label", { class: "field" }, h("span", {}, "Find in the list"), search),
    count, clear);
  const paint = () => {
    if (!lastData) return;
    // Below the search threshold the control goes away (rule E6) — and a
    // filter it can no longer clear goes with it, so the list it leaves
    // behind is the whole list.
    if (lastData.pending.length <= SEARCH_MIN && filterText) { filterText = ""; search.value = ""; }
    searchRow.hidden = lastData.pending.length <= SEARCH_MIN;
    const { shown, node } = verifyList(lastData, draw, groupProgress(lastData));
    count.textContent = `${shown} of ${lastData.total}`;
    clear.disabled = !filterText;
    holder.replaceChildren(node);
  };
  const draw = async () => {
    const res = await get("/verify");
    if (!res.ok) { holder.replaceChildren(errorBox(res.data)); return; }
    await loadMarks();
    lastData = res.data;
    paint();
  };
  // The live beat: marks land from other pages and windows too, so the
  // queue re-reads itself while it sits open — a failed read keeps the
  // page as it is, and the redraw keeps open groups, folds and scroll.
  const liveRefresh = async () => {
    const res = await get("/verify");
    if (!res.ok) return;
    await loadMarks();
    lastData = res.data;
    await live.preserve(holder, async () => paint());
  };
  if (!app.subjects) await loadSubjects();
  await draw();
  return { title: "Verify", node: h("div", {}, searchRow, holder),
    tab: "verify", back: "#/", refresh: liveRefresh, refreshSeconds: 5 };
}
