// Feedback: report a gap from anywhere in the studio, and read the reports back.
// A report is a file in the game (depthdriver/feedback/), never a message anywhere:
// nothing leaves the PC. Practice reports stay in practice mode.
import { get, post } from "./api.js";
import { ensureName, sign } from "./me.js";
import { app, loadSubjects } from "./state.js";
import { closeSheet, errorBox, h, openSheet, showError, toast, when } from "./ui.js";
import { actionLabel } from "./subject_ui.js";

export const KINDS = {
  gap: { label: "Gap", about: "something is missing or not set up" },
  bug: { label: "Bug", about: "something went wrong" },
  feedback: { label: "Feedback", about: "an idea or a wording fix" },
  "checker-miss": { label: "Checker miss", about: "the checker passed something a person fails" },
};
// The kinds the generic report sheet offers. Checker miss is not one of them: it has
// its own sheet (the trait picker on a picture), which files a stronger report than
// this sheet's free-text kind ever could. KINDS still labels old checker-miss
// reports on the Feedback page.
const SHEET_KINDS = ["gap", "bug", "feedback"];
const VIEW_WORDS = { "/": "Home", "/coverage": "Coverage", "/build": "Build", "/verify": "Verify", "/jobs": "Jobs", "/feedback": "Feedback" };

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
  const kindBtns = SHEET_KINDS.map((id) => { const k = KINDS[id]; return h("button", { class: "btn full" + (id === kind ? " primary" : ""), "aria-pressed": id === kind ? "true" : "false",
      onclick: (ev) => {
        kind = id;
        kindBtns.forEach((b, i) => {
          const on = SHEET_KINDS[i] === kind;
          b.classList.toggle("primary", on);
          b.setAttribute("aria-pressed", on ? "true" : "false");
        });
      } }, h("b", {}, k.label), ` — ${k.about}`); });
  const send = async (ev) => {
    const words = box.value.trim();
    if (!words) { box.focus(); toast("Write what is wrong first."); return; }
    ev.currentTarget.disabled = true;
    await ensureName();
    const res = await post("/feedback", sign({ kind, words, location: loc }));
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

// A check's trait in plain words: the label the backend attached from the game's
// checklist file first; a prompt-clause check carries a hash id, so the trait shown
// (and filed) for those is the clause text instead. Shared by the miss sheet and
// the "Did that work?" card, so both name a trait the same way.
export function checkTrait(c, clauses) {
  const id = c.id || c.check || "";
  const clause = (clauses || {})[id];
  return { value: clause ? clause.text : id, label: c.label || (clause ? clause.text : (c.text || id || "a check")) };
}

const UNLISTED = "not listed";

// The sheet for "The checker missed this", opened from a rated picture: pick the trait
// the checker got wrong (or that the checklist does not list) and say what is wrong in
// your own words. It files a feedback report of kind checker-miss and changes no mark.
export async function checkerMissSheet({ sid, stepId, image, checks, clauses }) {
  if (!app.info) { toast("The studio is still loading."); return; }
  let trait = "";
  let said = "";
  const box = h("textarea", { class: "note-input", rows: "4", maxlength: "2000",
    placeholder: "What did the checker get wrong?" });
  // The findings log's other rows, all optional: where the fix belongs (the owning
  // layer), what the fix is, and whether it was checked again afterwards.
  const layerBox = h("input", { class: "note-input", maxlength: "200", placeholder: "For example: the picture itself, the checklist, the prompt" });
  const fixBox = h("input", { class: "note-input", maxlength: "500", placeholder: "What fixes it, if you know" });
  const reverifiedBox = h("input", { type: "checkbox" });
  const seen = new Set();
  const traitOf = (c) => checkTrait(c, clauses);
  const pick = (btn, value, saidText) => {
    trait = value; said = saidText || "";
    [...btn.parentElement.children].forEach((b) => b.classList.remove("primary"));
    btn.classList.add("primary");
  };
  const traitBtns = (checks || []).flatMap((c) => {
    const { value, label } = traitOf(c);
    if (!value || seen.has(value)) return [];
    seen.add(value);
    const passed = c.pass !== false && c.ok !== false && c.result !== "fail";
    const reason = c.reason || c.note || c.why || "";
    const saidText = `${passed ? "passed" : "failed"}${reason ? ": " + reason : ""}`;
    return [h("button", { class: "btn full", onclick: (ev) => pick(ev.currentTarget, value, saidText) },
      h("b", {}, label), ` — checker ${passed ? "passed" : "failed"} it${reason ? ` — ${reason}` : ""}`)];
  });
  traitBtns.push(h("button", { class: "btn full", onclick: (ev) => pick(ev.currentTarget, UNLISTED, "") },
    h("b", {}, "A problem the checklist does not list"), " — the trait that matters is not on the checklist"));
  const send = async (ev) => {
    if (!trait) { toast("Pick the trait the checker got wrong first."); return; }
    const words = box.value.trim();
    if (!words) { box.focus(); toast("Write what is wrong first."); return; }
    ev.currentTarget.disabled = true;
    await ensureName();
    const loc = { route: stepId ? `/s/${sid}/step/${stepId}` : `/s/${sid}`, subject_id: sid };
    if (stepId) loc.step_id = stepId;
    if (image) loc.image = image;
    const res = await post("/feedback", sign({ kind: "checker-miss", trait, checker_said: said || undefined,
      layer: layerBox.value.trim() || undefined, fix: fixBox.value.trim() || undefined,
      reverified: reverifiedBox.checked ? true : undefined,
      words, location: loc }));
    if (!res.ok) { showError(res); ev.currentTarget.disabled = false; return; }
    toast("Thanks — the miss is counted");
    openSheet(
      h("h2", {}, "Miss flagged"),
      h("p", { class: "muted" }, "It is in the game under Feedback, counted with the other misses for that trait. It changes no mark."),
      h("a", { class: "btn primary full", href: "#/feedback", onclick: closeSheet }, "See your reports"),
      h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Close"));
  };
  openSheet(
    h("h2", {}, "The checker missed this"),
    h("p", { class: "small muted" }, "Which trait did the checker get wrong?"),
    h("div", { class: "list" }, traitBtns),
    h("label", { class: "field" }, h("span", {}, "What did the checker get wrong?"), box),
    h("label", { class: "field" }, h("span", {}, "Where does the fix belong? (optional)"), layerBox),
    h("label", { class: "field" }, h("span", {}, "What fixes it? (optional)"), fixBox),
    h("label", { class: "check" }, reverifiedBox, h("span", {}, "Checked again after the fix")),
    h("button", { class: "btn primary full", onclick: send }, "Flag the miss"),
    h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Not now"));
}

function reportRow(r, onChange) {
  const seen = r.state === "seen";
  return h("div", { class: "card" },
    h("div", { class: "row between" },
      h("b", {}, KINDS[r.kind] ? KINDS[r.kind].label : r.kind),
      h("span", { class: "chip " + (seen ? "mark-working" : "mark-untested") }, seen ? "Seen" : "New")),
    h("p", { class: "small muted" }, `${r.where || "the studio"} · ${when(r.at)} · ${r.by || "no name"}`),
    r.kind === "checker-miss" && r.trait
      ? h("p", { class: "small" }, r.trait === UNLISTED ? "A problem the checklist does not list" : `Trait: ${r.trait_label || r.trait}`) : null,
    r.kind === "checker-miss" && r.checker_said
      ? h("p", { class: "small muted" }, `Checker said: ${r.checker_said}`) : null,
    h("p", {}, r.words),
    r.kind === "checker-miss" && r.layer
      ? h("p", { class: "small" }, `Fix belongs in: ${r.layer}`) : null,
    r.kind === "checker-miss" && r.fix
      ? h("p", { class: "small" }, `Fix: ${r.fix}`) : null,
    r.kind === "checker-miss" && r.reverified != null
      ? h("p", { class: "small muted" }, r.reverified ? "Checked again after the fix: yes" : "Checked again after the fix: not yet") : null,
    seen
      ? h("p", { class: "small muted" }, `Seen by ${r.seen_by || "someone"}${r.seen_at ? " · " + when(r.seen_at) : ""}`)
      : h("button", { class: "btn full", onclick: async (ev) => {
          ev.currentTarget.disabled = true;
          await ensureName();
          const res = await post(`/feedback/${r.id}/seen`, sign({}));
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
    const misses = res.data.checker_misses || [];
    holder.replaceChildren(h("div", {},
      h("div", { class: "card" },
        h("p", { class: "small muted" }, rows.length
          ? `${rows.length} report${rows.length === 1 ? "" : "s"}, newest first. These stay in the game — nothing here is sent anywhere.`
          : "No reports yet. When something is missing or wrong, tell us from any screen and it lands here.")),
      misses.length ? h("div", { class: "card" },
        h("b", {}, "Checker misses by trait"),
        h("p", { class: "small muted" }, "How often the checker was wrong, per trait. Flagging a miss never changes a mark."),
        h("ul", { class: "small" }, misses.map((m) => h("li", {}, h("b", {}, m.trait === UNLISTED ? "Not listed in the checklist" : (m.label || m.trait)),
          ` — missed ${m.count} time${m.count === 1 ? "" : "s"}`)))) : null,
      rows.length ? h("div", { class: "list" }, rows.map((r) => reportRow(r, draw))) : null));
  };
  await draw();
  return { title: "Feedback", node: holder, tab: "feedback", back: "#/" };
}
