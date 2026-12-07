// Working / Broken marks and notes (status.json on the PC). A thing with no mark
// still runs; after a run the studio asks "Did that work?" and the answer lands
// in the Build list. A mark is a person's claim, not a test result — run proof
// lives in the smoke ledger and wears its own words.
import { fileUrl, get, post } from "./api.js";
import { app } from "./state.js";
import { closeSheet, h, openSheet, showError, toast, when } from "./ui.js";
import { checkTrait, checkerMissSheet } from "./views_feedback.js";

export const MARK = { working: "Working", broken: "Broken", untested: "Not marked" };
const MARK_ABOUT = {
  working: "It ran and the result was right.",
  broken: "It ran but the result was wrong, or it failed. Say what went wrong.",
  untested: "Nobody has said yet. It still runs.",
};

export async function loadMarks() {
  const res = await get("/status");
  if (res.ok) app.marks = res.data.marks;
  return res;
}

export function markOf(scope, key) {
  const row = ((app.marks || {})[scope] || {})[key] || {};
  return { state: row.state || "untested", notes: row.notes || [] };
}

export function markChip(state) {
  return h("span", { class: "chip mark-" + state }, MARK[state] || state);
}

function signed(body) {
  const me = app.info && app.info.me;
  return me ? { ...body, by: me } : body;
}

async function send(body) {
  const res = await post("/status", signed(body));
  if (!res.ok) { showError(res); return null; }
  app.marks = res.data.marks;
  return res.data;
}

function noteBox(placeholder) {
  return h("textarea", { class: "note-input", rows: "3", placeholder: placeholder || "What happened? (optional)" });
}

function noteList(scope, key, notes, onChange) {
  if (!notes.length) return h("p", { class: "small muted" }, "No notes yet.");
  return h("ul", { class: "notes" }, notes.map((n, i) => h("li", {},
    h("span", { class: "grow" }, n.text, h("small", { class: "muted" }, n.at ? ` - ${when(n.at)}` : "")),
    h("button", { class: "btn ghost small-btn", "aria-label": "Remove this note", onclick: async () => {
      const res = await post("/status/notes/delete", { scope, key, index: i });
      if (!res.ok) return showError(res);
      app.marks = res.data.marks;
      toast("Note removed");
      onChange && onChange();
    } }, "Remove"))));
}

// Sheet to mark one thing Working or Broken (or clear the mark), with its notes.
export function markSheet({ scope, key, title, about, onChange }) {
  const cur = markOf(scope, key);
  const box = noteBox();
  const pick = async (state) => {
    if (state === "broken" && !box.value.trim() && !cur.notes.length) { box.focus(); return toast("Say what went wrong first."); }
    const out = await send({ scope, key, state, note: box.value.trim() || null });
    if (!out) return;
    closeSheet();
    toast(state === "untested" ? "Mark cleared" : `Marked ${MARK[state].toLowerCase()}`);
    onChange && onChange();
  };
  openSheet(
    h("h2", {}, title),
    about ? h("p", { class: "muted small" }, about) : null,
    h("div", { class: "row between" }, h("span", { class: "small" }, "Right now:"), markChip(cur.state)),
    h("p", { class: "small muted" }, MARK_ABOUT[cur.state]),
    noteList(scope, key, cur.notes, () => { closeSheet(); onChange && onChange(); }),
    h("label", { class: "field" }, h("span", {}, "Add a note"), box),
    h("div", { class: "list" },
      h("button", { class: "btn good full", onclick: () => pick("working") }, "It works"),
      h("button", { class: "btn bad full", onclick: () => pick("broken") }, "It's broken"),
      cur.state !== "untested" ? h("button", { class: "btn full", onclick: () => pick("untested") }, "Clear the mark") : null,
      h("button", { class: "btn full", onclick: async () => {
        if (!box.value.trim()) { box.focus(); return toast("Write the note first."); }
        if (await send({ scope, key, note: box.value.trim() })) { closeSheet(); toast("Note saved"); onChange && onChange(); }
      } }, "Save the note only")),
    h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Close"));
}

// One tappable row: label, a short line, its mark chip.
export function markRow({ scope, key, title, sub, about, onChange }) {
  const cur = markOf(scope, key);
  return h("button", { class: "item", onclick: () => markSheet({ scope, key, title, about, onChange }) },
    h("div", { class: "grow" }, h("b", {}, title),
      h("small", {}, [sub, cur.notes.length ? `${cur.notes.length} note${cur.notes.length === 1 ? "" : "s"}` : null].filter(Boolean).join(" - "))),
    markChip(cur.state));
}

// A mark chip that is also the way in: tapping it opens the same mark sheet as
// everywhere else, so a chip is never a dead label. Used where a full markRow
// does not fit (the model picker's rows).
export function markChipButton({ scope, key, title, about, onChange }) {
  const cur = markOf(scope, key);
  return h("button", { class: "chip mark-" + cur.state, "aria-label": `Mark for ${title}: ${MARK[cur.state]}. Tap to change.`,
    onclick: (ev) => { ev.stopPropagation(); markSheet({ scope, key, title, about, onChange }); } }, MARK[cur.state]);
}

// Notes on a step (no mark: steps hold notes only).
export function stepNotes(key, onChange) {
  const box = noteBox("A note about this step, for whoever builds it next");
  const list = h("div");
  const draw = () => list.replaceChildren(noteList("steps", key, markOf("steps", key).notes, () => { draw(); onChange && onChange(); }));
  draw();
  return h("div", { class: "step-notes" },
    list,
    h("label", { class: "field" }, h("span", {}, "Add a note"), box),
    h("button", { class: "btn full", onclick: async () => {
      if (!box.value.trim()) { box.focus(); return toast("Write the note first."); }
      if (await send({ scope: "steps", key, note: box.value.trim() })) { box.value = ""; draw(); toast("Note saved"); onChange && onChange(); }
    } }, "Save the note"));
}

// "Did that work?" for one finished job. Resolves with the answered job, or null for "Not now".
export function askCard(job, { onDone, compact } = {}) {
  const about = job.ask_about || {};
  const setup = about.workflow && app.info.registry.setups[about.workflow];
  const box = noteBox();
  const markModel = h("input", { type: "checkbox" });
  markModel.checked = true;
  const answer = async (state) => {
    if (state === "broken" && !box.value.trim()) { box.focus(); return toast("Say what went wrong first."); }
    const body = { state, note: box.value.trim() || null };
    if (setup && !markModel.checked) body.marks = ["action"];
    const res = await post(`/jobs/${job.id}/worked`, signed(body));
    if (!res.ok) return showError(res);
    await loadMarks();
    toast(state === "working" ? "Marked working" : state === "broken" ? "Marked broken. It is at the top of the Build list." : "OK");
    onDone && onDone(res.data);
  };
  // The pictures this job made or checked. Their checklist traits are listed
  // once for the whole job, not once per picture: a multi-try run used to repeat
  // the same list under every try. A trait the checker failed on any picture is
  // listed as failed, with that picture's reason. Each picture keeps its own
  // "The checker missed this" button — a miss is about one picture.
  const pics = (job.pictures || []).filter((p) => p && p.path);
  const passed = (c) => c.pass !== false && c.ok !== false && c.result !== "fail";
  const traits = new Map();
  for (const pic of pics) {
    for (const c of pic.checks || []) {
      const { label } = checkTrait(c, pic.clauses || {});
      const cur = traits.get(label) || { label, failed: false, reason: "" };
      if (!passed(c)) { cur.failed = true; cur.reason = cur.reason || c.reason || c.note || c.why || ""; }
      traits.set(label, cur);
    }
  }
  const picRows = pics.map((pic) => h("div", { class: "card" },
    h("img", { class: "big-img", src: fileUrl(pic.path, pic.mtime), alt: "picture" }),
    (pic.checks || []).length ? h("button", { class: "btn ghost full", onclick: () => checkerMissSheet({
      sid: job.subject, stepId: job.step, image: pic.path, checks: pic.checks, clauses: pic.clauses || {},
    }) }, "The checker missed this") : null));
  return h("div", { class: compact ? "" : "card ask-card" },
    h("h2", {}, "Did that work?"),
    h("p", { class: "small muted" }, "Your answer goes on the Build list, so whoever sets things up knows what to fix first."),
    ...picRows,
    traits.size
      ? h("div", {}, h("p", { class: "small muted" }, pics.length > 1 ? `What the checker said, across the ${pics.length} pictures:` : "What the checker said:"),
          h("ul", { class: "small" }, [...traits.values()].map((t) =>
            h("li", {}, h("b", {}, t.label), ` — checker ${t.failed ? "failed" : "passed"} it${t.failed && t.reason ? ` — ${t.reason}` : ""}`))))
      : pics.length ? h("p", { class: "small muted" }, "No checklist review for these pictures yet.") : null,
    setup ? h("p", { class: "small" }, "It used: ", h("b", {}, setup.label)) : null,
    setup ? h("label", { class: "check card" }, markModel, h("span", {}, h("b", {}, "Mark the model too"),
      h("small", { class: "help" }, " On: your answer marks this step's action and the model setup it used. Off: only the action is marked."))) : null,
    h("label", { class: "field" }, h("span", {}, "Notes"), box),
    h("div", { class: "btn-row" },
      h("button", { class: "btn good", onclick: () => answer("working") }, "It worked"),
      h("button", { class: "btn bad", onclick: () => answer("broken") }, "It's broken")),
    compact ? h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: () => { closeSheet(); onDone && onDone(null); } }, "Not now") : null);
}

export function askSheet(job, label) {
  return new Promise((resolve) => {
    const done = (v) => { closeSheet(); resolve(v); };
    openSheet(h("p", { class: "small muted" }, label), askCard(job, { compact: true, onDone: done }));
    document.getElementById("sheet-back").onclick = () => done(null);
  });
}

export function answerLine(job) {
  const a = job.answer;
  if (!a || a.state === "skip") return null;
  return h("div", { class: "card" }, h("div", { class: "row between" }, h("b", {}, "You said"), markChip(a.state)),
    a.note ? h("p", { class: "small" }, a.note) : null);
}
