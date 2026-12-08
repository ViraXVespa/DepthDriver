// Smoke: this PC's live generation checks — real workflows and studio actions run against
// ComfyUI one at a time and judged by the studio's own checkers. The runs happen on the PC
// (dd smoke, or the background watcher when the card is idle); this page is where the results
// live: coverage at a glance, every case's last run, and the kept outputs each verdict was
// based on, so anything can be eyeballed from here instead of trusting the numbers.
import { get, post } from "./api.js";
import * as live from "./live.js";
import { app } from "./state.js";
import { errorBox, h, showError, toast, when } from "./ui.js";
import { viewer } from "./glb.js";

const STATE_WORDS = {
  pass: "Passed", fail: "Failed", unjudged: "Ran, unjudged", stale: "Stale",
  never: "Never run", skipped: "Skipped", missing: "No workflow saved",
  interrupted: "Interrupted", "workflow-only": "Workflows pass",
  "no-prompt": "Prompt not recorded — redo queued",
  uncovered: "Uncovered", "not-wired": "Not set up yet",
};
const stateWord = (s) => STATE_WORDS[s] || s;

// Model rows name the workflows that load a file by their labels, like
// everywhere else in the studio — ids are for the catalog, not the screen.
const workflowLabel = (id) => ((app.info || {}).registry?.setups?.[id] || {}).label || id;

// What a state means, where it is not obvious from the word itself.
const STATE_NOTES = {
  stale: "What this case tests changed since its last run — the workflow, its catalog entry, or the case definition. Run the smoke checks again to refresh it.",
  never: "Not run yet on this PC.",
  missing: "No saved workflow yet, so there is no case to run.",
  "workflow-only": "The workflows behind this action pass; the action's own wiring has no case of its own.",
  uncovered: "No case of its own, and the workflows behind it are not all passing.",
  "not-wired": "Not set up yet, so there is nothing to run.",
  interrupted: "The last run was interrupted (the card was needed for other work). It counts as still owed, not as a failure.",
  "no-prompt": "This run is on record, but what was asked — the prompt — was not recorded for it. The case is queued for a redo, behind everything that has not been tested yet; the redo records the prompt and clears this.",
};

// Measurement keys arrive from the checkers; the page speaks plainly.
const MEASURE_WORDS = {
  width: "Width", height: "Height", saturation: "Saturation", brightness_std: "Brightness spread",
  seam_ratio_x: "Seam step, across", seam_ratio_y: "Seam step, down", seam_worst: "Worst seam step",
  seam_wrap_step_x: "Wrap step, across", seam_wrap_step_y: "Wrap step, down", seam_verdict: "Seam check",
  guide_iou: "Guide overlap", guide_box_iou: "Guide box overlap", guide_centroid_shift: "Guide shift",
  verts: "Vertices", faces: "Faces", one_body_ok: "One body", one_body_share: "Largest piece share",
  pieces: "Pieces", reply_chars: "Answer length", bytes: "Size in bytes", tiles: "Tiles", columns: "Columns",
};

function measureWord(key) {
  if (MEASURE_WORDS[key]) return MEASURE_WORDS[key];
  const k = key.startsWith("action_seam_") ? "Action seam " + key.slice("action_seam_".length) : key;
  const w = k.replace(/_/g, " ");
  return w.charAt(0).toUpperCase() + w.slice(1);
}

function measureValue(v) {
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : String(Math.round(v * 1000) / 1000);
  return String(v);
}

function duration(s) {
  if (s === null || s === undefined) return "";
  if (s < 60) return `${Math.round(s)} seconds`;
  return `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
}

// ---- kept outputs -------------------------------------------------------------------

function meshView(ref) {
  const holder = h("div");
  const det = h("details", { class: "details" }, h("summary", {}, "Look at the mesh"), holder);
  det.addEventListener("toggle", () => {
    if (det.open && !holder.childNodes.length) holder.append(viewer(ref.url, () => {}));
  });
  return det;
}

function textView(ref) {
  const pre = h("pre", { class: "log" }, "Loading…");
  const det = h("details", { class: "details" }, h("summary", {}, "Read the model's answer"), pre);
  let loaded = false;
  det.addEventListener("toggle", async () => {
    if (!det.open || loaded) return;
    loaded = true;
    try { pre.textContent = await (await fetch(ref.url)).text(); }
    catch (e) { pre.textContent = "Could not load it."; }
  });
  return det;
}

function artifactView(ref) {
  if (!ref.exists || !ref.url) return h("p", { class: "small muted" }, "A kept output was recorded for this run, but its file is no longer there.");
  if (ref.kind === "image") return h("a", { href: ref.url, target: "_blank", rel: "noopener" },
    h("img", { class: "smoke-img", src: ref.url, alt: "What the run made", loading: "lazy" }));
  if (ref.kind === "mesh") return meshView(ref);
  if (ref.kind === "sound") return h("audio", { controls: true, src: ref.url, style: { width: "100%" } });
  if (ref.kind === "video") return h("video", { controls: true, src: ref.url, class: "smoke-img" });
  if (ref.kind === "text") return textView(ref);
  return h("a", { class: "btn small-btn", href: ref.url, download: "" }, "Download the kept output");
}

function artifactBlock(title, refs) {
  if (!refs || !refs.length) return null;
  return h("div", { class: "smoke-artifacts" }, h("p", { class: "small" }, title),
    refs.map((r) => artifactView(r)));
}

// ---- what it was given: the recorded reference media ---------------------------------
// A verdict can only be judged against what the model was sent, so every run
// keeps the media it consumed (see smoke/artifacts.py) and shows it beside
// what the run made — each input under the plain words for what it was to
// the run (the test card, the guide it had to follow, the first frame).
// Runs from before input recording landed carry no record: the row says so
// in plain words rather than reconstructing what the run must have eaten.

function inputView(ref) {
  return h("div", { class: "smoke-input" },
    ref.role ? h("p", { class: "small muted" }, ref.role) : null,
    artifactView(ref));
}

function inputsBlock(title, refs) {
  if (!refs || !refs.length) return null;
  return h("div", { class: "smoke-artifacts" }, h("p", { class: "small" }, title),
    h("div", { class: "smoke-input-row" }, refs.map((r) => inputView(r))));
}

// ---- what was asked: the recorded request --------------------------------------------
// Every run records what was actually sent (see smoke/runner.py) so a kept output can
// be judged against its request. The block is a fold, closed by default — the prompt
// shows only when someone opens it, and nothing of it leaks into a summary line.

function requestKids(req) {
  const kids = [];
  if (req.prompt) kids.push(h("p", { class: "small smoke-prompt" }, req.prompt));
  if (req.negative) kids.push(h("p", { class: "small muted" }, `Not this: ${req.negative}`));
  const facts = [];
  if (req.workflow) facts.push(["Setup", workflowLabel(req.workflow)]);
  if (req.seed !== null && req.seed !== undefined) facts.push(["Seed", req.seed]);
  if (req.size) facts.push(["Size", `${req.size[0]} × ${req.size[1]}`]);
  for (const m of req.models || []) facts.push(["Model file", m]);
  if (req.action) facts.push(["Action", req.action]);
  for (const [k, v] of Object.entries(req.args || {}))
    if (v !== null && typeof v !== "object") facts.push([measureWord(k), measureValue(v)]);
  for (const [k, v] of Object.entries(req.settings || {}))
    if (v !== null && typeof v !== "object") facts.push([measureWord(k), measureValue(v)]);
  if (facts.length)
    kids.push(h("div", { class: "smoke-measures" },
      facts.map(([k, v]) => h("div", { class: "smoke-measure" },
        h("span", { class: "muted" }, k), h("b", {}, measureValue(v))))));
  for (const s of req.setups || []) {
    const sub = requestKids(s);
    if (sub.length) kids.push(h("div", { class: "smoke-setup-request" },
      h("p", { class: "small" }, `Set up with ${s.action || "a setup job"}:`), ...sub));
  }
  return kids;
}

function requestBlock(title, req) {
  if (!req || typeof req !== "object") return null;
  const kids = requestKids(req);
  if (!kids.length) return null;
  return h("details", { class: "details" }, h("summary", {}, title), ...kids);
}

// ---- the VL review: a model's second opinion on a result ------------------------------
// After generation, the review model is sent a case's kept pictures (with
// the media the run was given) and asked three Yes/No questions about
// them. The review is a layer over the checkers' verdict, recorded on the
// entry; this fold is where its answers and its explanation are read. A
// failed review also stands as a flagged note below, authored "VL review".

const REVIEW_QUESTIONS = ["Did the test successfully perform the requested work?",
  "Does the result look correct?",
  "Is the image clear of any generation errors and evidence of model failures?"];
const REVIEW_KEYS = ["performed", "looks_correct", "clear"];

function reviewBlock(e) {
  const r = e.review;
  if (!r) return null;
  const title = r.outcome === "fail" ? "VL review — flagged for a recheck"
    : r.outcome === "unparseable" ? "VL review — couldn't judge this result"
    : "VL review — passed";
  const kids = [];
  if (r.fingerprint && e.fingerprint && r.fingerprint !== e.fingerprint)
    kids.push(h("p", { class: "small muted" },
      "This review judged an earlier run of this case; the run above has not been reviewed yet."));
  if (r.answers) {
    kids.push(h("ul", { class: "small" }, REVIEW_QUESTIONS.map((q, i) =>
      h("li", {}, `${q} `, h("b", {}, r.answers[REVIEW_KEYS[i]] ? "Yes" : "No")))));
  } else if (r.outcome === "fail") {
    kids.push(h("p", { class: "small" },
      "The review model answered No overall; its reply did not split the answer question by question. What it said is below."));
  } else {
    kids.push(h("p", { class: "small" },
      "The review model's reply held no three Yes/No answers, so no verdict could be read from it. What it said is below."));
  }
  if (r.explanation) kids.push(h("p", { class: "small" }, r.explanation));
  const meta = [];
  if (r.workflow) meta.push(`reviewed by ${r.workflow}`);
  if (r.model) meta.push(r.model);
  if (r.at) meta.push(when(r.at));
  if (meta.length) kids.push(h("p", { class: "small muted" }, meta.join(" · ")));
  return h("details", { class: "details" }, h("summary", {}, title), ...kids);
}

// ---- notes: a person's comments and flags on a result --------------------------------
// The ledger says what the checkers found; these notes are what a person found. A note
// is written about the run that was showing when it was left, and it stays about that
// run — a later run does not clear a flag. A note is closed out deliberately instead:
// whoever addressed it marks it done with a short account of what was done, and the
// note stays as history with that resolution on it, no longer counted as flagged.
// The store is the machine's own notes file (never the ledger); in practice mode the
// notes are kept in memory only.

function runLine(note, e) {
  if (!note.run) return e ? "Written before this case had run." : null;
  if (e && note.run.at === e.at && note.run.fingerprint === e.fingerprint) return "About this run.";
  return `About the run on ${when(note.run.at)}${e ? " — this case has run since." : "."}`;
}

// Which note, per case, is open in its editor. Editing is local page
// state: a live redraw rebuilds the row from fresh data, which would
// close the editor mid-sentence — so the block remembers the open
// editor and reopens it on the redraw, and live.js carries the
// half-typed words back into the reopened box (the boxes carry
// data-field names so live.js can tell the editor from the new-note
// box in the same row).
const editingNotes = new Map();

// The same memory for the resolve form (marking a note done): which
// note, per case, is being resolved, so a live redraw reopens the form
// and live.js carries the half-written account into it the same way.
const resolvingNotes = new Map();

function notesBlock(row, refresh) {
  const e = row.entry;
  let notes = row.notes || [];
  const holder = h("div", { class: "smoke-notes" });

  const noteEditor = (n) => {
    const box = h("textarea", { class: "note-input", rows: "3", "data-field": "note-edit" });
    box.value = n.text;
    const flag = h("input", { type: "checkbox", "data-field": "note-edit-flag" });
    flag.checked = !!n.flagged;
    return h("span", { class: "grow" }, box,
      h("label", { class: "check" }, flag, h("span", {}, "Flagged for a look")),
      h("div", { class: "btn-row" },
        h("button", { class: "btn small-btn", onclick: async () => {
          if (!box.value.trim()) { box.focus(); return toast("Write the note first."); }
          const res = await post(`/smoke/notes/${n.id}/edit`,
            { case: row.case, text: box.value.trim(), flagged: flag.checked });
          if (!res.ok) return showError(res);
          editingNotes.delete(row.case);
          toast("Note saved");
          refresh();
        } }, "Save"),
        h("button", { class: "btn ghost small-btn", onclick: () => { editingNotes.delete(row.case); draw(); } }, "Cancel")));
  };

  const draw = () => {
    const kids = [];
    if (editingNotes.has(row.case) && !notes.some((n) => n.id === editingNotes.get(row.case)))
      editingNotes.delete(row.case);
    if (resolvingNotes.has(row.case) && !notes.some((n) => n.id === resolvingNotes.get(row.case)))
      resolvingNotes.delete(row.case);
    if (notes.length) {
      kids.push(h("ul", { class: "notes" }, notes.map((n) => {
        if (editingNotes.get(row.case) === n.id) return h("li", {}, noteEditor(n));
        if (resolvingNotes.get(row.case) === n.id) return h("li", {}, noteResolver(n));
        const done = n.resolution || null;
        const meta = [!done && n.flagged ? "Flagged for a look" : null, when(n.at),
          n.by ? `by ${n.by}` : null, n.edited_at ? "edited" : null].filter(Boolean).join(" · ");
        const li = h("li", done ? { class: "resolved" } : {},
          h("span", { class: "grow" }, n.text,
            h("small", { class: "muted" }, ` — ${meta}`),
            runLine(n, e) ? h("small", { class: "muted" }, ` ${runLine(n, e)}`) : null,
            done ? h("small", { class: "note-resolution" },
              ` Addressed: ${done.text}` +
              `${done.by ? ` — ${done.by}` : ""} · ${when(done.at)}`) : null),
          done ? null : h("button", { class: "btn ghost small-btn", onclick: () => resolveNote(n, li) }, "Mark done"),
          h("button", { class: "btn ghost small-btn", onclick: () => editNote(n, li) }, "Edit"),
          h("button", { class: "btn ghost small-btn", onclick: async () => {
            const res = await post(`/smoke/notes/${n.id}/delete`, { case: row.case });
            if (!res.ok) return showError(res);
            toast("Note removed");
            refresh();
          } }, "Remove"));
        return li;
      })));
    }
    // The new-note form belongs to a result: a note is written about a
    // run, and the flag's words ("the checks passed this") are only true
    // where a run is on record. A case with no run gets no form — on a
    // fresh game that was most rows on this page, each carrying a form
    // whose words stated something untrue (UX audit F1). The notes a
    // case already carries still list above, in every state, with
    // their Mark done flow: they are history, and closing one out must
    // keep working whether or not the case has run since.
    if (e) {
      const box = h("textarea", { class: "note-input", rows: "3", "data-field": "note-new",
        placeholder: "What do you see that the checks did not?" });
      const flag = h("input", { type: "checkbox", "data-field": "note-new-flag" });
      kids.push(
        h("label", { class: "field" }, h("span", {}, "Leave a note on this result"), box),
        h("label", { class: "check" }, flag, h("span", {}, h("b", {}, "Flag it for a look"),
          h("small", { class: "help" }, " The checks passed this, but it is wrong — flag it so it gets looked at."))),
        h("button", { class: "btn small-btn", onclick: async () => {
          if (!box.value.trim()) { box.focus(); return toast("Write the note first."); }
          const res = await post("/smoke/notes", { case: row.case, text: box.value.trim(), flagged: flag.checked });
          if (!res.ok) return showError(res);
          toast(flag.checked ? "Saved, and flagged for a look" : "Note saved");
          refresh();
        } }, "Save the note"));
    }
    holder.replaceChildren(...kids);
  };

  const noteResolver = (n) => {
    const box = h("textarea", { class: "note-input", rows: "3", "data-field": "note-resolve",
      placeholder: "What was done about it?" });
    return h("span", { class: "grow" }, box,
      h("div", { class: "btn-row" },
        h("button", { class: "btn small-btn", onclick: async () => {
          if (!box.value.trim()) { box.focus(); return toast("Say what was done about it first."); }
          const res = await post(`/smoke/notes/${n.id}/resolve`,
            { case: row.case, resolution: box.value.trim() });
          if (!res.ok) return showError(res);
          resolvingNotes.delete(row.case);
          toast("Marked done");
          refresh();
        } }, "Mark it done"),
        h("button", { class: "btn ghost small-btn", onclick: () => { resolvingNotes.delete(row.case); draw(); } }, "Cancel")));
  };

  const resolveNote = (n, li) => {
    resolvingNotes.set(row.case, n.id);
    li.replaceChildren(noteResolver(n));
    const box = li.querySelector("textarea");
    if (box) box.focus();
  };

  const editNote = (n, li) => {
    editingNotes.set(row.case, n.id);
    li.replaceChildren(noteEditor(n));
    const box = li.querySelector("textarea");
    if (box) box.focus();
  };

  draw();
  return holder;
}

// ---- one case -------------------------------------------------------------------------

// A case row's heading: its name and its badges. Built on its own so a
// note save can rewrite just the heading (and the notes block) of the row
// it touched, instead of redrawing the page (see smoke() below).
// The VL review's badge on a row's heading: the outcome of the review
// follow-up on the entry's run, at a glance. Absent until the entry
// carries a review; the answers and explanation live in the fold below.
function vlBadge(e) {
  const r = e && e.review;
  if (!r) return null;
  if (r.outcome === "fail") return h("span", { class: "badge fail" }, "VL review: needs a look");
  if (r.outcome === "unparseable") return h("span", { class: "badge unjudged" }, "VL review: couldn't judge");
  return h("span", { class: "badge pass" }, "VL review: passed");
}

function rowHead(row) {
  return h("div", { class: "row between" }, h("b", {}, row.label),
    h("span", { class: "row" },
      row.flagged ? h("span", { class: "badge flagged" }, "Flagged for a look") : null,
      vlBadge(row.entry),
      h("span", { class: "badge " + row.state }, stateWord(row.state))));
}

function caseRow(row, skipReasons, onNotes, inGroup = false, groupShared = false) {
  const e = row.entry;
  const kids = [rowHead(row)];
  if (row.state === "skipped" && row.case && skipReasons[row.case])
    kids.push(h("p", { class: "small muted" }, skipReasons[row.case]));
  else if (STATE_NOTES[row.state])
    kids.push(h("p", { class: "small muted" }, STATE_NOTES[row.state]));
  // Everything past the head is the row's detail. A row standing on its
  // own shows it all, as it always has. A member of a comparison group
  // keeps only its head and its state note on show: the record sits
  // behind the member's own fold, opened on demand, with the notes
  // inside it — the group's grid above is the comparison surface, and
  // the page stays a list of heads until a member is opened.
  const detail = [];
  if (e) {
    if (inGroup) {
      // The member's grid cell carries this run's last-run time, its
      // machine, how long it took and its peak card memory — each of
      // those facts lives there and nowhere else. Who ran it is the
      // one meta fact the cell does not carry, so that is all the
      // row's own meta line keeps.
      if (e.by) detail.push(h("p", { class: "small muted" }, `Run by ${e.by}`));
    } else {
      const meta = [`Last run ${when(e.at)}`];
      if (e.by) meta.push(`by ${e.by}`);
      if (e.machine) meta.push(`on ${e.machine}`);
      if (e.seconds !== null && e.seconds !== undefined) meta.push(`took ${duration(e.seconds)}`);
      if (e.vram_mib) meta.push(`peak card memory ${Number(e.vram_mib).toLocaleString()} MB`);
      detail.push(h("p", { class: "small muted" }, meta.join(" · ")));
    }
    if (row.state === "stale" && e.verdict)
      detail.push(h("p", { class: "small" }, `That run ${e.verdict === "pass" ? "passed" : e.verdict === "fail" ? "failed" : "ran unjudged"}.`));
    if ((e.problems || []).length)
      detail.push(h("ul", { class: "small" }, e.problems.map((p) => h("li", {}, p))));
    const measures = Object.entries(e.measurements || {}).filter(([, v]) => v !== null && typeof v !== "object");
    if (measures.length)
      detail.push(h("div", { class: "smoke-measures" },
        measures.map(([k, v]) => h("div", { class: "smoke-measure" },
          h("span", { class: "muted" }, measureWord(k)), h("b", {}, measureValue(v))))));
    // What it was given sits beside what it made, so the output can be
    // judged against its inputs. In a comparison group whose members'
    // records agree on the inputs, they are shared and show once, at
    // the group — the row does not repeat them. When the group's
    // records do not agree (a run can be fed more than its ask
    // declares — a setup may auto-attach a reference the ask never
    // names), the media belongs to the member that was fed it and shows
    // here, on its own row, as that one's. A case that is fed media
    // whose run predates input recording says so in plain words. A run
    // recorded under a different shape of the case (its fingerprint is
    // not the case's current one) was fed whatever that shape asked
    // for, which may be media this test is not fed at all: its kept
    // inputs are not shown as this test's, and the row says why
    // instead (in a group, the group words that case instead).
    if (!inGroup || !groupShared) {
      const given = row.entry_current
        ? inputsBlock(inGroup ? "What this one was given" : "What it was given", e.inputs) : null;
      if (given) detail.push(given);
      else if (!inGroup && !row.entry_current && (e.inputs || []).length)
        detail.push(h("p", { class: "small muted" },
          "That run was made under a different shape of this test, so the inputs it kept are not shown as this test's — the test has changed since the run."));
      else if (!inGroup && row.expects_inputs && e.inputs === undefined)
        detail.push(h("p", { class: "small muted" },
          "The reference media wasn't recorded for this run — only runs since inputs started being kept carry it."));
    }
    // In a comparison group the latest outputs are already side by side
    // in the grid above; the row keeps the rest of the record (and the
    // failing run's kept outputs, which the grid does not show).
    if (inGroup && (e.artifacts || []).length)
      detail.push(h("p", { class: "small muted" }, "What it made is in the comparison grid above."));
    else detail.push(artifactBlock("What it made", e.artifacts));
    const reqBlock = requestBlock("What was asked", e.request);
    if (reqBlock) detail.push(reqBlock);
    else detail.push(h("p", { class: "small muted" },
      "The prompt wasn't recorded for this run — only runs since prompts started being kept carry one."));
    const revBlock = reviewBlock(e);
    if (revBlock) detail.push(revBlock);
    // The failing run's inputs stay with its row even in a group — like
    // its kept outputs, they are that run's own record, not the group's.
    // The same currency rule as the latest run's inputs applies: a
    // record from a different shape of the case is not shown as this
    // test's.
    const failGiven = row.entry_current
      ? inputsBlock("What it was given (the failing run)", e.fail_inputs) : null;
    if (e.fail_at && e.fail_at !== e.at && ((e.fail_artifacts || []).length || failGiven)) {
      if (failGiven) detail.push(failGiven);
      if ((e.fail_artifacts || []).length)
        detail.push(artifactBlock(`Kept from the failing run (${when(e.fail_at)})`, e.fail_artifacts));
      const failReqBlock = requestBlock("What was asked (the failing run)", e.fail_request);
      if (failReqBlock) detail.push(failReqBlock);
      else if ((e.fail_artifacts || []).length)
        detail.push(h("p", { class: "small muted" }, "The prompt wasn't recorded for the failing run either."));
    }
    if ((e.notProven || []).length)
      detail.push(h("details", { class: "details" }, h("summary", {}, "What this run does not prove"),
        h("ul", { class: "small" }, e.notProven.map((t) => h("li", {}, t)))));
  }
  if (row.case) detail.push(notesBlock(row, () => onNotes(row.case)));
  if (!inGroup)
    return h("div", { class: "card smoke-row", "data-case": row.case || "" }, [...kids, ...detail]);
  // A group member: the head and the state note are the row; the rest
  // of the record — and the notes, so a note is left from inside the
  // expanded view without leaving the group — sits behind the fold.
  if (detail.length)
    kids.push(h("details", { class: "details smoke-member" },
      h("summary", {}, "Full record and notes"), detail));
  return h("div", { class: "card smoke-row", "data-case": row.case || "" }, kids);
}

// ---- categories: the cases grouped by what they test ---------------------------
// Workflow cases group under the kind of work their setup does (the words
// the studio already uses for setup kinds), the hand-declared action cases
// under Studio actions, and the model files under their own heading. The
// grouping derives from the registry the page already has — no second
// taxonomy. Each heading carries its own counts; the coverage summary at
// the top stays global.

const KIND_WORDS = { still: "Pictures", edit: "Changing pictures", "multi-ref-still": "Pictures from several references",
  review: "Checking pictures", mesh: "3D models", refine: "Refining 3D", inpaint: "Masked fixes",
  denoise: "Denoising", tile: "Tiles", "wang-tile": "Tile edges", frames: "Flat frames", video: "Video", audio: "Sound" };
const KIND_ORDER = ["still", "edit", "multi-ref-still", "inpaint", "denoise", "review",
  "mesh", "refine", "tile", "wang-tile", "frames", "audio", "video"];

function kindOf(row) {
  const id = String(row.case || "").replace(/^workflow:/, "");
  return ((app.info || {}).registry?.setups?.[id] || {}).kind || "";
}

// ---- comparison groups: one ask, several models --------------------------------
// Inside a category, cases whose definitions ask the same thing the same
// way — the `ask` coverage attaches from each case definition: same
// prompt, same input pictures, same mask/mesh fixtures — differ only in
// which model runs them. Those form a comparison group: the shared ask
// shown once, the members' kept outputs side by side in a grid with the
// facts comparison needs, and each case's own row below for the record.
// A case whose ask no sibling in its category shares keeps its plain
// row, unchanged; a case with no ask on record (an action case, a
// workflow with no case) never groups.

function askKey(row) {
  const a = row.ask;
  if (!a) return null;
  return JSON.stringify([a.prompt || null, a.negative || null,
    a.pictures || [], a.mask || null, a.mesh || null]);
}

// Fixture names are the case layer's words for its test pictures; the
// page names them plainly.
const FIXTURE_WORDS = { card: "the test card", guide: "the guide render",
  silhouette: "the test silhouette", mesh: "the test mesh" };
const fixtureWord = (name) => FIXTURE_WORDS[name] || `the ${name}`;

// How the shared ask was fed, in one plain line: which fixture pictures
// went in, and what else went in with them.
function methodLine(ask) {
  const bits = [];
  const pics = ask.pictures || [];
  if (pics.length) {
    const counts = new Map();
    for (const p of pics) counts.set(p, (counts.get(p) || 0) + 1);
    const words = [...counts].map(([p, n]) =>
      n > 1 ? `${fixtureWord(p)}, in ${n} slots` : fixtureWord(p));
    bits.push(`Fed ${words.join(" and ")}`);
  } else bits.push("Fed words only — no input picture");
  if (ask.mask) bits.push("a mask over the centre of the picture");
  if (ask.mesh) bits.push(`${fixtureWord(ask.mesh)} to work on`);
  return bits.join(", ") + ".";
}

// One member of the comparison grid: its name, its verdict, the facts
// comparison needs, and what its last run kept — at a size where the
// outputs can actually be told apart.
function compareCell(row) {
  const e = row.entry;
  const kids = [h("div", { class: "row between" }, h("b", {}, row.label),
    h("span", { class: "row" },
      row.flagged ? h("span", { class: "badge flagged" }, "Flagged for a look") : null,
      h("span", { class: "badge " + row.state }, stateWord(row.state))))];
  if (e) {
    const facts = [];
    if (e.seconds !== null && e.seconds !== undefined) facts.push(`took ${duration(e.seconds)}`);
    if (e.vram_mib) facts.push(`peak card memory ${Number(e.vram_mib).toLocaleString()} MB`);
    facts.push(`last run ${when(e.at)}${e.machine ? ` on ${e.machine}` : ""}`);
    kids.push(h("p", { class: "small muted" }, facts.join(" · ")));
    if ((e.artifacts || []).length) kids.push(...e.artifacts.map((r) => artifactView(r)));
    else kids.push(h("p", { class: "small muted" }, "The last run kept no output."));
  } else if (row.state === "skipped")
    kids.push(h("p", { class: "small muted" }, "Skipped — its row below says why."));
  else kids.push(h("p", { class: "small muted" }, "Not run yet on this PC."));
  return h("div", { class: "compare-cell" }, kids);
}

// ---- state filters -------------------------------------------------------------
// The header's filter row narrows the whole page to one kind of case —
// just the failures for a review session, just the passes, everything
// still short of a pass, or the flagged ones — so a state can be
// reviewed as its own organised set of groups instead of one mixed
// scroll. Two more cuts serve the ends of a big run: Completed is
// everything with a current run on record, passes and failures
// together (the after-a-run review), and Queued is everything still
// owed one. The filter lives here, not in the page data, so it rides
// through the live beat's redraws like the reader's place does. The
// chips are the page's only numeric accounting of case state — a fact
// appears once per page, in the place it's used — and the combined
// progress bar above them is drawn from this same set of rows, so
// what a filter offers is what it shows, and what the bar shows is
// what the chips count.
// The states a case is owed a run in — the smoke CLI's own default
// selection (OWED in depthdriver/smoke/cli.py), which is the set the
// watcher works through: never run, stale, failed, interrupted, or a
// run that recorded no prompt. A skipped case is in none of them: it
// was set aside on purpose, with its reason on its row, and is not in
// line for anything.
const OWED_STATES = ["never", "stale", "fail", "interrupted", "no-prompt"];
const SMOKE_FILTERS = [
  ["all", "Everything", () => true],
  ["fail", "Failed", (r) => r.state === "fail"],
  ["pass", "Passed", (r) => r.state === "pass"],
  ["notpass", "Not passed yet", (r) => r.state !== "pass"],
  ["flagged", "Flagged for a look", (r) => !!r.flagged],
  ["done", "Completed", (r) => !!(r.entry_current && r.entry)],
  ["queued", "Queued", (r) => OWED_STATES.includes(r.state)],
];
let smokeFilter = "all";
let smokeRedraw = null;
const filterDef = () => SMOKE_FILTERS.find(([k]) => k === smokeFilter) || SMOKE_FILTERS[0];

function pickFilter(key) {
  if (key === smokeFilter) return;
  smokeFilter = key;
  if (smokeRedraw) smokeRedraw();
}

function compareGroup(key, ask, rows, skipReasons, open, onNotes, total = null) {
  const passed = rows.filter((r) => r.state === "pass").length;
  const failed = rows.filter((r) => r.state === "fail").length;
  const bits = [`Same ask · ${total && total !== rows.length ? `${rows.length} of ${total} models` : `${rows.length} models`}`];
  if (passed) bits.push(`${passed} passed`);
  if (failed) bits.push(`${failed} failed`);
  const askKids = [];
  if (ask.prompt) askKids.push(h("p", { class: "small smoke-prompt" }, ask.prompt));
  if (ask.negative) askKids.push(h("p", { class: "small muted" }, `Not this: ${ask.negative}`));
  askKids.push(h("p", { class: "small muted" }, methodLine(ask)));
  // The group's inputs. The members share an ask — the words and the
  // fixtures the case definitions name — but a run can be fed more
  // than its ask declares: a setup may auto-attach a reference at run
  // time (the SD stills' IPAdapter reference is one), and that lands
  // in the run's own record, not in the ask. So the recorded inputs
  // are the group's only when the records agree: every member that
  // has run as its test now stands recorded the same inputs (same
  // roles, same kept files — a member that has not run yet has no
  // record to disagree). Then they show once, here, one member's
  // copies standing for all. When the records disagree — some members
  // fed media the others were not, or different media — nothing shows
  // here as the group's: the group words the disagreement, and each
  // fed member's own row shows what that one was given. The records
  // that count are runs of the tests as they now stand: an entry
  // recorded under a different shape of its case (its fingerprint is
  // not the case's current one — the definition changed after that
  // run, wherever the run was made) kept whatever THAT shape was fed,
  // which may be media this group is not fed at all. Such an entry
  // never supplies the group's inputs; when it is the only input
  // record the group has, the group says so in plain words instead.
  // A group whose members all predate input recording says so too.
  const ran = rows.filter((r) => r.entry_current && r.entry);
  const fed = ran.filter((r) => (r.entry.inputs || []).length);
  const sameInputs = (a, b) => a.length === b.length
    && a.every((ref, i) => ref.role === b[i].role && ref.name === b[i].name);
  const shared = fed.length > 0 && fed.length === ran.length
    && fed.every((r) => sameInputs(r.entry.inputs, fed[0].entry.inputs));
  if (shared) askKids.push(inputsBlock("What they were all given", fed[0].entry.inputs));
  else if (fed.length)
    askKids.push(h("p", { class: "small muted" },
      "These runs were not all fed the same media — what a run was given is on its own row below."));
  else if (rows.some((r) => !r.entry_current && r.entry && (r.entry.inputs || []).length))
    askKids.push(h("p", { class: "small muted" },
      "The only inputs on record for this group were kept by a run made under a different shape of its test — " +
      "the test has changed since that run — so they are not what this group is fed and are not shown as the group's."));
  else if (rows.some((r) => r.expects_inputs && r.entry && r.entry.inputs === undefined))
    askKids.push(h("p", { class: "small muted" },
      "The reference media wasn't recorded for these runs — only runs since inputs started being kept carry it."));
  return h("details", { class: "smoke-group", "data-group": key, open: open || undefined },
    h("summary", {}, bits.join(" · ")),
    h("div", { class: "smoke-ask" }, askKids),
    h("div", { class: "compare-grid" }, rows.map((r) => compareCell(r))),
    h("div", { class: "list" }, rows.map((r) => caseRow(r, skipReasons, onNotes, true, shared))));
}

// A category's contents: comparison groups and single rows, in the order
// the rows arrive — a group renders where its first member sits, and the
// first group of an open-by-default category starts open with it. The
// rows handed in are the ones the state filter lets through; a group
// forms from the members on show (two or more), and a member left on
// its own by the filter stands as a plain row with its full record —
// for a review of one state, that is the row wanted anyway. The group's
// own heading keeps the whole group's size, so a filtered group says
// how much of it is being shown.
function categoryKids(key, rows, totals, skipReasons, openCategory, onNotes) {
  const byKey = new Map();
  for (const r of rows) {
    const k = askKey(r);
    if (k) {
      if (!byKey.has(k)) byKey.set(k, []);
      byKey.get(k).push(r);
    }
  }
  const kids = [];
  const done = new Set();
  let groups = 0, openedGroup = false;
  for (const r of rows) {
    const k = askKey(r);
    if (k && byKey.get(k).length > 1) {
      if (done.has(k)) continue;
      done.add(k);
      groups += 1;
      const open = openCategory && !openedGroup;
      openedGroup = true;
      kids.push(compareGroup(`${key}/compare:${groups}`, byKey.get(k)[0].ask,
        byKey.get(k), skipReasons, open, onNotes, totals.get(k)));
    } else kids.push(caseRow(r, skipReasons, onNotes));
  }
  return kids;
}

function category(key, label, rows, skipReasons, open, onNotes) {
  const [, , matches] = filterDef();
  const shown = rows.filter(matches);
  if (!shown.length) return null;
  const passed = shown.filter((r) => r.state === "pass").length;
  const failed = shown.filter((r) => r.state === "fail").length;
  const bits = [`${label} · ${shown.length !== rows.length ? `${shown.length} of ${rows.length}` : `${rows.length}`}`];
  if (passed) bits.push(`${passed} passed`);
  if (failed) bits.push(`${failed} failed`);
  const totals = new Map();
  for (const r of rows) {
    const k = askKey(r);
    if (k) totals.set(k, (totals.get(k) || 0) + 1);
  }
  return h("details", { class: "card verify-group", "data-group": key, open: open || undefined },
    h("summary", {}, bits.join(" · ")),
    h("div", { class: "list" }, categoryKids(key, shown, totals, skipReasons, open, onNotes)));
}

function smokePage(d, onNotes) {
  // One accounting of case state, stated where it's used: the filter
  // chips below carry every count as a number, and the header's one
  // combined progress bar (Vira's design, 2026-12-08) is the same
  // accounting drawn as a shape — green for passed, yellow for warn
  // (a result that ran but is neither a clean pass nor a fail: flagged
  // for a look, or unjudged), red for failed — over the cases that can
  // hold a result. The bar fills as cases complete; a case with no
  // current result is the track showing through. Skipped cases (set
  // aside on purpose) and missing ones (no workflow saved) can't hold
  // a result, so they sit outside the bar's denominator; the split
  // the bar's title names still counts them, so the bar, its title
  // and the chips' Everything reconcile. The header used to state all
  // this two more times — a "covered" line on a workflows-and-actions
  // denominator, a "cases failed" line and a state pills row on this
  // one — and three accountings of one state could not be reconciled
  // at a glance, which is why the lines came out.
  const caseRows = [...d.workflows, ...d.actions, ...(d.territory || [])];
  const barRows = caseRows.filter((r) => r.state !== "skipped" && r.state !== "missing");
  const ranRows = barRows.filter((r) => r.entry_current && r.entry);
  const barFail = ranRows.filter((r) => r.state === "fail").length;
  const barPass = ranRows.filter((r) => r.state === "pass" && !r.flagged).length;
  const barWarn = ranRows.length - barPass - barFail;
  const barSkipped = caseRows.filter((r) => r.state === "skipped").length;
  const barMissing = caseRows.filter((r) => r.state === "missing").length;
  const barSplit = `${barPass} passed, ${barWarn} to look at, ${barFail} failed, ` +
    `${barRows.length - ranRows.length} not run yet` +
    (barSkipped ? `, ${barSkipped} skipped` : "") +
    (barMissing ? `, ${barMissing} with no workflow saved` : "");
  const barPct = (n) => (barRows.length ? `${(100 * n / barRows.length).toFixed(2)}%` : "0%");
  const byKind = new Map();
  for (const row of d.workflows) {
    const k = kindOf(row);
    if (!byKind.has(k)) byKind.set(k, []);
    byKind.get(k).push(row);
  }
  const kinds = [...KIND_ORDER.filter((k) => byKind.has(k)),
    ...[...byKind.keys()].filter((k) => !KIND_ORDER.includes(k)).sort()];
  const cats = [];
  let opened = false;
  for (const k of kinds) {
    const cat = category(`kind:${k || "other"}`, KIND_WORDS[k] || "Other workflows",
      byKind.get(k), d.skip_reasons || {}, !opened, onNotes);
    if (cat) { cats.push(cat); opened = true; }
  }
  if (d.actions.length) {
    const cat = category("actions", "Studio actions", d.actions, d.skip_reasons || {}, !opened, onNotes);
    if (cat) { cats.push(cat); opened = true; }
  }
  if ((d.territory || []).length) {
    const cat = category("territory", "Territory cases", d.territory, d.skip_reasons || {}, !opened, onNotes);
    if (cat) { cats.push(cat); opened = true; }
  }
  if (!cats.length)
    cats.push(h("div", { class: "card" },
      h("p", { class: "small muted" }, "No cases match this filter.")));
  return h("div", {},
    h("div", { class: "card" },
      h("p", { class: "small muted" }, d.simulated
        ? "Practice results — made up by the studio, so nothing here ran on a PC."
        : "Smoke runs are real generations on this PC, judged by the studio's own checkers."),
      h("details", { class: "details" },
        h("summary", {}, "How Smoke works"),
        h("p", { class: "small muted" },
          (d.simulated
            ? "In the real studio, smoke runs are real generations on the PC, one workflow or action at a time, judged by the studio's own checkers. "
            : "One workflow or action at a time. ") +
          "They run from the PC with dd smoke, or in the background when the card is idle. " +
          "Each run keeps what it was given and what it made, below, so a verdict can be checked by eye " +
          "against both — and, folded beside it, " +
          "what was asked, so the result can be judged against its prompt. Cases that were asked the same " +
          "thing sit together in a comparison group, so the models can be judged against each other. Inside a group, " +
          "a case's full record — and its notes — sit behind its own fold, opened on demand. Picture results also get a " +
          "second opinion from the review model — its fold on a row — and when it answers No it flags " +
          "the result itself. If your eye disagrees " +
          "with a verdict, leave a note on the result, or flag it for a look.")),
      h("div", { class: "smoke-bar", role: "img", "aria-label": barSplit, title: barSplit },
        h("div", { class: "seg pass", style: { width: barPct(barPass) } }),
        h("div", { class: "seg warn", style: { width: barPct(barWarn) } }),
        h("div", { class: "seg fail", style: { width: barPct(barFail) } })),
      h("div", { class: "chips-pick smoke-filters" },
        SMOKE_FILTERS.map(([k, word, fn]) => h("button",
          { class: "chip" + (smokeFilter === k ? " on" : ""), onclick: () => pickFilter(k) },
          `${word} · ${caseRows.filter(fn).length}`)))),
    cats,
    h("details", { class: "card verify-group", "data-group": "models" },
      h("summary", {}, `Model files · ${d.models.length}`),
      h("div", { class: "list" }, d.models.map((m) => h("div", { class: "card smoke-row" },
        h("div", { class: "row between" }, h("b", {}, m.file),
          h("span", { class: "badge " + m.state }, stateWord(m.state))),
        h("p", { class: "small muted" }, `Loaded by ${m.workflows.map(workflowLabel).join(", ")}`))))));
}

export async function smoke() {
  const holder = h("div");
  // A note save (or edit, or removal) rewrites only its own row — the
  // heading and the notes block — from a fresh read. It used to redraw
  // the whole page: the rebuild destroyed the control that had focus
  // (focus fell to the page body) and, together with the toast's
  // room-making, the page leapt. Now nothing outside the row is touched,
  // the scroll never moves, and focus lands back in the row's new note
  // box — the same place it was. The header counts catch up on the next
  // live beat, like everything else.
  const updateCase = async (caseId) => {
    const res = await get("/smoke");
    if (!res.ok) return;
    const fresh = [...res.data.workflows, ...res.data.actions, ...(res.data.territory || [])]
      .find((r) => r.case === caseId);
    const rowEl = holder.querySelector(`[data-case="${caseId}"]`);
    if (!fresh || !rowEl) return;
    const hadFocus = rowEl.contains(document.activeElement);
    if (rowEl.firstElementChild) rowEl.firstElementChild.replaceWith(rowHead(fresh));
    const notesEl = rowEl.querySelector(".smoke-notes");
    if (notesEl) notesEl.replaceWith(notesBlock(fresh, () => updateCase(caseId)));
    if (hadFocus) {
      const box = rowEl.querySelector(".smoke-notes textarea");
      if (box) box.focus({ preventScroll: true });
    }
  };
  // The live beat: the watcher writes results from another process, so the
  // page re-reads them while it sits open. A failed read keeps the page as
  // it is (the next beat tries again), and the redraw carries the reader's
  // place — open folds, focus, the scroll and any half-typed note stay
  // put (live.js); a draft never holds the beat back. The state filter's
  // buttons redraw through this same path, so a filter change keeps the
  // reader's place too.
  const liveRefresh = async () => {
    const res = await get("/smoke");
    if (!res.ok) return;
    await live.preserve(holder, async () => holder.replaceChildren(smokePage(res.data, updateCase)));
  };
  smokeRedraw = liveRefresh;
  const res = await get("/smoke");
  if (!res.ok) return { title: "Smoke", node: errorBox(res.data), tab: "smoke", back: "#/" };
  holder.append(smokePage(res.data, updateCase));
  return { title: "Smoke", node: holder, tab: "smoke", back: "#/", refresh: liveRefresh, refreshSeconds: 4 };
}
