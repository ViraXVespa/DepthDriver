// Feedback: report a gap from anywhere in the studio, and read the reports back.
// A report is a file in the game (depthdriver/feedback/), never a message anywhere:
// nothing leaves the PC. Practice reports stay in practice mode.
import { get, post } from "./api.js";
import { app, loadSubjects } from "./state.js";
import { closeSheet, errorBox, h, openSheet, showError, toast, when } from "./ui.js";
import { actionLabel } from "./subject_ui.js";

export const KINDS = {
  gap: { label: "Gap", about: "something is missing or not set up" },
  bug: { label: "Bug", about: "something went wrong" },
  feedback: { label: "Feedback", about: "an idea or a wording fix" },
};
const VIEW_WORDS = { "/": "Home", "/coverage": "Coverage", "/verify": "Verify", "/jobs": "Jobs", "/feedback": "Feedback" };

function parseRoute() {
  const raw = (location.hash.slice(1) || "/").split("?")[0];
  return { route: raw, seg: raw.split("/").filter(Boolean) };
}

// Where you are, in plain words, from the route and what the page already knows.
// The server stores its own line too, so the report still reads right if the subject is renamed later.
async function describeLocation() {
  const { route, seg } = parseRoute();
  const loc = { route };
  let where = VIEW_WORDS[route] || "the studio";
  if (seg[0] === "s" && seg[1]) {
    loc.subject_id = seg[1];
    if (!app.subjects) await loadSubjects();
    const row = (app.subjects || []).find((s) => s.id === seg[1]);
    if (row) loc.subject_type = row.type;
    where = row ? row.name : seg[1];
    if (seg[2] === "step" && seg[3] && row) {
      loc.step_id = seg[3];
      const step = ((app.info.steps || {})[row.type] || []).find((s) => s.id === seg[3]);
      if (step) where += " › " + step.label;
      if (seg[4] === "do" && seg[5]) { loc.action = seg[5]; where += " › " + actionLabel(seg[5]); }
    }
  } else if (seg[0] === "job" && seg[1]) {
    loc.job_id = seg[1];
    where = "Jobs";
  }
  return { loc, where };
}

// The sheet: location already filled in, the user only picks a kind and writes the words.
export async function feedbackSheet() {
  if (!app.info) { toast("The studio is still loading."); return; }
  const { loc, where } = await describeLocation();
  let kind = "gap";
  const box = h("textarea", { class: "note-input", rows: "4", maxlength: "2000", placeholder: "What is missing, wrong, or could be better?" });
  const kindBtns = Object.entries(KINDS).map(([id, k]) =>
    h("button", { class: "btn full" + (id === kind ? " primary" : ""), "aria-pressed": id === kind ? "true" : "false",
      onclick: (ev) => {
        kind = id;
        kindBtns.forEach((b, i) => {
          const on = Object.keys(KINDS)[i] === kind;
          b.classList.toggle("primary", on);
          b.setAttribute("aria-pressed", on ? "true" : "false");
        });
      } }, h("b", {}, k.label), ` — ${k.about}`));
  const send = async (ev) => {
    const words = box.value.trim();
    if (!words) { box.focus(); toast("Write what is wrong first."); return; }
    ev.currentTarget.disabled = true;
    const res = await post("/feedback", { kind, words, location: loc, by: app.info.me || undefined });
    if (!res.ok) { showError(res); ev.currentTarget.disabled = false; return; }
    toast("Thanks — saved in the game");
    openSheet(
      h("h2", {}, "Report saved"),
      h("p", { class: "muted" }, "It is in the game, with where you were, so whoever builds next can find it."),
      h("a", { class: "btn primary full", href: "#/feedback", onclick: closeSheet }, "See your reports"),
      h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Close"));
  };
  openSheet(
    h("h2", {}, "Tell us what's wrong"),
    h("p", { class: "small muted" }, "Where you were: " + where),
    h("p", { class: "small muted" }, app.info.simulated
      ? "Practice mode — this stays in practice, it never reaches the real list."
      : "This stays in the game. Nothing is sent anywhere."),
    h("div", { class: "list" }, kindBtns),
    h("label", { class: "field" }, h("span", {}, "What happened?"), box),
    h("button", { class: "btn primary full", onclick: send }, "Send the report"),
    h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Not now"));
}

function reportRow(r, onChange) {
  const seen = r.state === "seen";
  return h("div", { class: "card" },
    h("div", { class: "row between" },
      h("b", {}, KINDS[r.kind] ? KINDS[r.kind].label : r.kind),
      h("span", { class: "chip " + (seen ? "mark-working" : "mark-untested") }, seen ? "Seen" : "New")),
    h("p", { class: "small muted" }, `${r.where || "the studio"} · ${when(r.at)}${r.by ? " · " + r.by : ""}`),
    h("p", {}, r.words),
    seen
      ? h("p", { class: "small muted" }, `Seen by ${r.seen_by || "someone"}${r.seen_at ? " · " + when(r.seen_at) : ""}`)
      : h("button", { class: "btn full", onclick: async (ev) => {
          ev.currentTarget.disabled = true;
          const res = await post(`/feedback/${r.id}/seen`, {});
          if (!res.ok) { showError(res); ev.currentTarget.disabled = false; return; }
          toast("Marked seen");
          onChange();
        } }, "Mark seen"));
}

export async function feedback() {
  const holder = h("div");
  const draw = async () => {
    const res = await get("/feedback");
    if (!res.ok) { holder.replaceChildren(errorBox(res.data)); return; }
    const rows = res.data.reports || [];
    holder.replaceChildren(h("div", {},
      h("div", { class: "card" },
        h("p", { class: "small muted" }, rows.length
          ? `${rows.length} report${rows.length === 1 ? "" : "s"}, newest first. These stay in the game — nothing here is sent anywhere.`
          : "No reports yet. When something is missing or wrong, tell us from any screen and it lands here.")),
      rows.length ? h("div", { class: "list" }, rows.map((r) => reportRow(r, draw))) : null));
  };
  await draw();
  return { title: "Feedback", node: holder, tab: "feedback", back: "#/" };
}
