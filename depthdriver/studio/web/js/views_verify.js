// Verify: one place to run through everything nobody has marked yet. The list is the game's
// unmarked workflows and step actions — saved workflows and step actions with no Working or
// Broken mark yet — plus the repo plan
// items waiting for someone with the hardware. The rows arrive grouped (setup kind, then type
// and step, then step kinds) and each group folds, so a long queue is a short page of sections
// instead of one flat scroll. Confirming writes through POST /status, so the Build list updates
// and the check leaves this list.
import { get, post } from "./api.js";
import * as live from "./live.js";
import { app } from "./state.js";
import { errorBox, h, toast } from "./ui.js";
import { loadMarks, markSheet } from "./marks.js";
import { feedbackSheet } from "./views_feedback.js";

// Rows speak plainly: the first clause only, with the full text one tap away in
// the row's own fold — nothing is deleted, it just stops shouting where a
// choice is being presented.
const firstClause = (t) => String(t || "").split(/ \(|\. /)[0].trim();

function verifyRow(row, onChange) {
  const confirm = async (ev) => {
    ev.currentTarget.disabled = true;
    const res = await post("/status", { scope: row.scope, key: row.key, state: "working" });
    if (!res.ok) { toast((res.data && res.data.error) || "Could not mark that."); ev.currentTarget.disabled = false; return; }
    await loadMarks();
    toast("Marked working");
    onChange();
  };
  return h("div", { class: "card verify-row", "data-key": row.key },
    h("div", { class: "grow" }, h("b", {}, row.title),
      row.about ? h("p", { class: "small" }, firstClause(row.about)) : null,
      row.about && firstClause(row.about) !== row.about
        ? h("details", { class: "details" }, h("summary", {}, "Full description"), h("p", { class: "small" }, row.about)) : null,
      row.specs ? h("details", { class: "details" }, h("summary", {}, "Details"), h("p", { class: "small" }, row.specs)) : null,
      h("p", { class: "small muted" }, row.how)),
    h("div", { class: "btn-row" },
      h("button", { class: "btn good", onclick: confirm }, "It works"),
      h("button", { class: "btn bad", onclick: () => markSheet({ scope: row.scope, key: row.key, title: row.title, about: row.how, onChange }) }, "It's broken")));
}

// Groups the person left open stay open across the redraw a mark causes.
const openGroups = new Set();

// The filter text, kept across redraws like the open groups: the box itself
// lives outside the redrawn list (the Coverage page's shape), so what the
// person typed never moves while the list re-reads itself.
let filterText = "";

function groupOf(row) {
  if (row.group) return row.group;
  // Older snapshots (the practice demo) carry no group: fall back to the row kind.
  if (row.kind === "action") return "Step actions";
  if (row.kind === "kind") return "Step kinds";
  return "Model setups";
}

function verifyList(data, onChange) {
  const left = data.pending.length;
  const done = data.total ? Math.round((100 * data.checked) / data.total) : 100;
  const q = filterText.trim().toLowerCase();
  const shown = q ? data.pending.filter((row) => [row.title, row.about, row.how].join(" ").toLowerCase().includes(q)) : data.pending;
  const groups = [];
  for (const row of shown) {
    const name = groupOf(row);
    const g = groups.find((x) => x.name === name);
    if (g) g.rows.push(row); else groups.push({ name, rows: [row] });
  }
  return h("div", {},
    h("div", { class: "card" },
      h("div", { class: "row between" }, h("b", {}, `${data.checked} of ${data.total} marked`),
        app.info.simulated ? h("span", { class: "chip sim" }, "Practice") : null),
      h("div", { class: "bar", style: { marginTop: "8px" } }, h("div", { style: { width: `${done}%` } })),
      h("p", { class: "small muted" },
        left === 0 ? "Nothing left to mark. Every workflow and action on this game's steps has a mark."
          : q ? `${shown.length} of the ${left} still to mark match the filter, in ${groups.length} group${groups.length === 1 ? "" : "s"}.`
            : `${left} still to mark, in ${groups.length} group${groups.length === 1 ? "" : "s"}. Open a group, run each one, look at the result, then say if it worked. ` +
              (app.info.simulated ? "Practice marks stay in practice mode; the game's real list only changes in real mode."
                : "Marks land in the game's real Build list."))),
    (data.notProven || []).length ? h("details", { class: "card" },
      h("summary", {}, "What these checks do not prove"),
      h("p", { class: "small muted" }, "A check passing — or a mark of Working — is not visual approval. These checks do not prove:"),
      h("ul", { class: "small" }, data.notProven.map((t) => h("li", {}, t)))) : null,
    h("div", { class: "card" },
      h("div", { class: "row between" }, h("b", {}, "Reports"),
        data.new_reports
          ? h("a", { class: "btn small-btn", href: "#/feedback" }, `${data.new_reports} new report${data.new_reports === 1 ? "" : "s"}`)
          : h("a", { class: "btn small-btn", href: "#/feedback" }, "See past reports")),
      h("button", { class: "btn full", style: { marginTop: "8px" }, onclick: () => feedbackSheet() }, "Report a gap")),
    left === 0
      ? h("div", { class: "card" }, h("p", {}, "All marked. Nice work."),
          h("a", { class: "btn full", href: "#/build" }, "See the Build list"))
      : q && !shown.length
        ? h("div", { class: "card" }, h("p", { class: "muted" }, "Nothing left to mark matches that filter."))
        : groups.map((g, i) => h("details", { class: "card verify-group", open: i === 0 || openGroups.has(g.name),
            ontoggle: (ev) => { if (ev.currentTarget.open) openGroups.add(g.name); else openGroups.delete(g.name); } },
          h("summary", {}, `${g.name} · ${g.rows.length} to mark`),
          h("div", { class: "list" }, g.rows.map((row) => verifyRow(row, onChange))))),
    (data.plan || []).length ? h("details", { class: "card verify-group" },
      h("summary", {}, `Waiting on hardware · ${data.plan.length}`),
      h("p", { class: "small muted" }, "These wait for someone with the hardware. Confirming one means updating the plan in the repo — there is no button here."),
      h("div", { class: "list" }, data.plan.map((row) => h("div", { class: "card verify-row", "data-key": row.key },
        h("div", { class: "grow" }, h("b", {}, row.title),
          h("p", { class: "small" }, firstClause(row.about)),
          row.about && firstClause(row.about) !== row.about
            ? h("details", { class: "details" }, h("summary", {}, "Full description"), h("p", { class: "small" }, row.about)) : null,
          h("p", { class: "small muted" }, row.how)))))) : null);
}

export async function verify() {
  const holder = h("div");
  const draw = async () => {
    const res = await get("/verify");
    if (!res.ok) { holder.replaceChildren(errorBox(res.data)); return; }
    holder.replaceChildren(verifyList(res.data, draw));
  };
  // The live beat: marks land from other pages and windows too, so the
  // queue re-reads itself while it sits open — a failed read keeps the
  // page as it is, and the redraw keeps open groups, folds and scroll.
  const liveRefresh = async () => {
    const res = await get("/verify");
    if (!res.ok) return;
    await live.preserve(holder, async () => holder.replaceChildren(verifyList(res.data, draw)));
  };
  const search = h("input", { type: "text", placeholder: "Filter the list", value: filterText,
    oninput: () => { filterText = search.value; draw(); } });
  await draw();
  return { title: "Verify", node: h("div", {}, search, h("div", { style: { height: "8px" } }), holder),
    tab: "verify", back: "#/", refresh: liveRefresh, refreshSeconds: 5 };
}
