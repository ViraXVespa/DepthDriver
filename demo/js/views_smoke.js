// Smoke: this PC's live generation checks — real workflows and studio actions run against
// ComfyUI one at a time and judged by the studio's own checkers. The runs happen on the PC
// (dd smoke, or the background watcher when the card is idle); this page is where the results
// live. Rebuilt per the studio design (§7.11): the header is the one-glance status
// (running / waiting / complete / blocked), a verdict line and one combined bar — every
// number on the page counted from the same one set of cases, through the one bucketing
// in smoke_categories.js — with the accounting fields (the category toggles, the watcher
// heartbeat) behind a tap on the bar, over a body that lands on the review queue — what
// needs eyes stands in the review node (issues #582, #650), a node in this page's
// composition where the queue is worked. Everything else is a separate view (issue
// #584): the browse view,
// one selection away, driven by the category selection in the fields, grouped by
// method, glance-first — minimal info per case by default, the full record on demand.
// Inside it, cases asked the same thing sit in one comparison group: the shared ask
// shown once, one cell per model, and a case's full record — notes included — behind
// its own fold, opened on demand.
import { get, post } from "./api.js";
import * as live from "./live.js";
import { ensureName } from "./me.js";
import { app } from "./state.js";
import { errorBox, h, showError, toast, when } from "./ui.js";
import { badge, stateWord } from "./states.js";
import { CATEGORIES, COMPLETED_CATEGORIES, categoryOf, clearSelection, corroborationAuthor, dispositionOf,
  getSelection, inDispositioned, inFlagged, inKnown, inReviewed, isDispositioned, knownResurfaced, needsEyes,
  personFailOf, personFlagOf, reviewQueue, selectCategories, selectionMatches, setMachineAuthors, smokeCounts,
  toggleCategory } from "./smoke_categories.js";
import { viewer, present } from "./glb.js";
import { KIND_WORD } from "./views_build.js";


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
  timeout: "The last run's job hit its time limit and was cancelled at the deadline. It counts as still owed, not as a failure.",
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
    // The viewer judges shape from the preview-grade copy when the
    // backend made one; the true file stays at ref.url (issue #708).
    // Opening the fold presents its mesh on the shared stage at once.
    if (det.open && !holder.childNodes.length) holder.append(viewer(ref.preview_url || ref.url, () => {}));
    if (det.open) present(holder.firstChild);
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

// A record's media sections — what a run was given, what it made, and
// their failing-run and shared variants — are standing sections, not
// folds (issue #698, Vira's direction): the sections are the evidence
// a verdict is judged against, and there is no logical reason for
// results to ever be hidden, so no fold stands on them and the made
// sections carry no hide control at all. (They were folds, expanded
// by default, until #698.) A section's heading labels media, so it
// stands only while the reference pictures stand — the item view's
// reference switch (its state stands below, with the arrangement):
// with the references off, the made sections stand alone,
// unlabelled, and the given sections are the switch's to hide at
// their callers.
function artifactBlock(title, refs) {
  if (!refs || !refs.length) return null;
  return h("div", { class: "smoke-media" },
    itemRefs ? h("p", { class: "smoke-media-head" }, title) : null,
    h("div", { class: "smoke-artifacts" }, refs.map((r) => artifactView(r))));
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
  return h("div", { class: "smoke-media" },
    itemRefs ? h("p", { class: "smoke-media-head" }, title) : null,
    h("div", { class: "smoke-artifacts" },
      h("div", { class: "smoke-input-row" }, refs.map((r) => inputView(r)))));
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

// ---- the ask, standing in plain sight (issue #691) ----------------------
// In the review node the ask is not record detail: it is the standard
// the made picture is judged against, so it stands with the pictures,
// in the open — the request fold above stays the record's, this is the
// judging surface's. The payload already carries it (the run's recorded
// request rides in the entry, the case definition's ask on the row), so
// nothing new is fetched or derived to show it. The run's own recorded
// prompt is the standard for its run; the definition's ask stands in
// only where the run recorded none — the review queue stands current
// runs, whose definition is the one the run was made under. A run that
// sent no text prompt, and a run whose prompt was never recorded, say
// so in plain words rather than standing silent.

function reviewAskOf(row) {
  const req = (row.entry || {}).request;
  if (req && req.prompt) return { prompt: req.prompt, negative: req.negative || null };
  const a = row.ask;
  if (a && a.prompt) return { prompt: a.prompt, negative: a.negative || null };
  return null;
}

function standingAsk(title, ask) {
  if (!ask) return null;
  const kids = [h("p", { class: "small smoke-ask-head" }, title),
    h("p", { class: "small smoke-prompt" }, ask.prompt)];
  if (ask.negative) kids.push(h("p", { class: "small muted" }, `Not this: ${ask.negative}`));
  return h("div", { class: "smoke-ask-stand" }, kids);
}

// One case's standing ask, for the surfaces where a case stands on its
// own (the review item, a group member on its own ask): the ask itself
// where one is on record; where the run sent no text prompt, the plain
// fact under the same heading; where no request was recorded at all,
// the words the record itself uses for that absence.
function itemAsk(row, e) {
  const ask = reviewAskOf(row);
  if (ask) return standingAsk("What it was asked", ask);
  if (!e) return null;
  const line = e.request
    ? "No text prompt was sent for this run."
    : "The prompt wasn't recorded for this run — only runs since prompts started being kept carry one.";
  return h("div", { class: "smoke-ask-stand" },
    h("p", { class: "small smoke-ask-head" }, "What it was asked"),
    h("p", { class: "small muted" }, line));
}

// The ask a whole group shares, when it shares one: every member has
// an ask on record and they are all the same words. Anything else —
// a member with no ask, or asks that differ — is not a shared ask,
// and each member stands on its own.
function sharedAskOf(rows) {
  const asks = rows.map(reviewAskOf);
  if (!asks.length || asks.some((a) => !a)) return null;
  const first = asks[0];
  return asks.every((a) => a.prompt === first.prompt && a.negative === first.negative)
    ? first : null;
}

// ---- the VL review: a model's second opinion on a result ------------------------------
// After generation, the review model is sent a case's kept pictures (with
// the media the run was given) and asked three Yes/No questions about
// them. The review is a layer over the checkers' verdict, recorded on the
// entry; this fold is where its answers and its explanation are read. A
// failed review also stands as a flagged note below, authored "VL review"
// — except a mesh review, whose No raises suspicions that corroboration
// settles first (the section below): only a backed claim flags there,
// authored "Mesh corroboration", and the unbacked ones stand in the
// queue labelled unverified.

const REVIEW_QUESTIONS = ["Did the test successfully perform the requested work?",
  "Does the result look correct — does it show what the scenario and the prompt asked for?",
  "Is the image clear of generation artifacts — distorted or melted shapes, extra or missing parts, garbled text, or visible seams?"];
const REVIEW_KEYS = ["performed", "looks_correct", "clear"];

// ---- mesh corroboration: the review's suspicions, settled (issues #791, #800) ----------
// A mesh review's No raises suspicions, not a flag: each claim the
// review named was settled against the judged mesh itself by the
// geometry checks (smoke/review.py's corroboration step, slice 2),
// and the block rides the review record — {state, suspicions,
// flag_written}, each suspicion carrying its outcome and the
// measurements behind it. The presentation below is slice 3: a
// corroborated claim stands as a flag in its own right (the note it
// wrote is authored "Mesh corroboration", its text the claim plus
// the measurement); an unverified suspicion stands in the queue too
// (Vira's ruling on #791 question 3 — full visibility wins over
// queue quiet), labelled unverified wherever it shows, never read
// as a flag. The author name is smoke/review.py's
// CORROBORATION_AUTHOR, which the page reads from the payload's
// machine_authors (corroborationAuthor in smoke_categories.js,
// issue #2300) — never transcribed here.

// The corroboration block a row's current entry carries, when its
// review was a mesh review since slice 2. Only a current entry's
// block speaks — a review of a superseded run is history, the same
// rule the review itself follows.
function corroborationOf(row) {
  if (!row.entry_current || !row.entry || !row.entry.review) return null;
  return row.entry.review.corroboration || null;
}

// A suspicion's measurements as one compact line of numbers — the
// same words the corroborated flag's text carries (review.py's
// _measurement_words, mirrored).
function measurementWords(measurements) {
  return Object.entries(measurements || {})
    .map(([k, v]) => `${k} ${typeof v === "number" ? Math.round(v * 1000) / 1000 : v}`)
    .join(", ");
}

// One suspicion, worded by how it settled: corroborated — the claim,
// the reason, the measurement; refuted — checked, and the mesh
// measures whole; indeterminate — not settled by any check, which
// is a different thing from refuted and is worded differently.
function suspicionLine(s) {
  const claim = s.source === "structural"
    ? `Structural check — ${s.class || "structural break"}${s.part ? ` (${s.part})` : ""}`
    : (s.text || "").trim()
      ? `The reviewer said: ${(s.text || "").trim()}`
      : "The review answered No but named no defect a check can settle";
  let words;
  if (s.outcome === "corroborated")
    words = `${claim} — ${s.reason || "the measurement backs it"}`;
  else if (s.outcome === "refuted")
    words = `${claim} — checked: ${s.reason || "the mesh measures whole"}`;
  else
    words = `${claim} — not settled by any check${s.reason ? `: ${s.reason}` : ""}`;
  const measured = measurementWords(s.measurements);
  return measured ? `${words} [${measured}]` : words;
}

// The corroboration section of a mesh review's record: the backed
// claims first (they are the flag's evidence), then the ones no
// check backed — the unverified suspicions, each with its
// settlement and its measurements, so the queue's "Unverified
// suspicion" label opens onto exactly what was raised and what the
// mesh measured. A clean block says the checks ran and raised
// nothing; a block that could not run says so, and its suspicions
// stand unverified for that reason.
function corroborationKids(corr) {
  const kids = [];
  const suspicions = corr.suspicions || [];
  const backed = suspicions.filter((s) => s.outcome === "corroborated");
  const unbacked = suspicions.filter((s) => s.outcome !== "corroborated");
  if (corr.state === "not_run")
    kids.push(h("p", { class: "small" },
      `Mesh corroboration could not run — ${(corr.problems || []).join("; ") || "the mesh could not be measured"}. ` +
      "Nothing in this review was checked against the mesh, so its suspicions stand unverified."));
  if (backed.length) {
    kids.push(h("p", { class: "small" }, h("b", {}, "Checked against the mesh — backed by measurement:")));
    kids.push(h("ul", { class: "small" }, backed.map((s) => h("li", {}, suspicionLine(s)))));
  }
  if (unbacked.length) {
    kids.push(h("p", { class: "small" }, h("b", {}, corr.state === "unverified"
      ? "Unverified suspicions — the reviewer raised these; the geometry checks do not back them:"
      : "Raised, but not backed:")));
    kids.push(h("ul", { class: "small" }, unbacked.map((s) => h("li", {}, suspicionLine(s)))));
  }
  if (corr.state === "clean")
    kids.push(h("p", { class: "small muted" },
      "Mesh corroboration: the structural check raised nothing on this mesh, and no claim stood to settle."));
  return kids;
}

// A review that could not run (issue #811): the attempt errored
// before any review happened, and the entry's review_error trace is
// the only record — a different state from "couldn't judge", where a
// review DID run and no verdict could be read from it. The trace
// speaks only about the run it names (its fingerprint is the run's),
// so the match is the whole currency test.
function reviewErrorOf(e) {
  if (!e || e.review) return null;
  const err = e.review_error;
  return err && err.fingerprint === e.fingerprint ? err : null;
}

function reviewBlock(e) {
  const r = e.review;
  if (!r) {
    const err = reviewErrorOf(e);
    if (!err) return null;
    const kids = (err.problems || []).map((p) => h("p", { class: "small" }, p));
    if (err.at) kids.push(h("p", { class: "small muted" }, when(err.at)));
    return h("details", { class: "details" },
      h("summary", {}, "VL review — could not run"), ...kids);
  }
  const corr = r.corroboration || null;
  const title = corr && corr.flag_written ? "Mesh corroboration — flagged, backed by measurement"
    : corr && corr.state === "flagged" ? "Mesh review — a claim was checked and backed"
    : corr && corr.state === "unverified" ? "VL review — suspicions the checks do not back"
    : corr && corr.state === "not_run" ? "VL review — its suspicions could not be checked"
    : r.outcome === "fail" ? "VL review — flagged for a recheck"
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
  if (corr) kids.push(...corroborationKids(corr));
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
// run — a later run does not clear a flag. On a result the checkers passed, a person's
// worded note is her verdict on the run (issue #849): the case stands failed on it —
// a person fail — until the note is closed out. A note is closed out deliberately instead:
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

// On the review mode's judging surface (issue #650) the block is
// split (opts.judge): the new-note form — the flag/comment box —
// stands open as a working control, and the notes history folds
// away behind its own fold, opened on demand. Everywhere else the
// block is whole, as it has always stood in the record. The
// judging surface also passes opts.onNoteSaved (issue #693): a
// note added there is reported to the review node's handlers,
// because on that surface leaving a note IS the review act. The
// record's block passes no such hook — a note in the record is
// just a note.
function notesBlock(row, refresh, opts = {}) {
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
          if (!box.value.trim() && !flag.checked) { box.focus(); return toast("Write the note first."); }
          const res = await post(`/smoke/notes/${n.id}/edit`,
            { case: row.case, text: box.value.trim(), flagged: flag.checked });
          if (!res.ok) return showError(res);
          editingNotes.delete(row.case);
          toast("Note saved");
          refresh(res.data);
        } }, "Save"),
        h("button", { class: "btn ghost small-btn", onclick: () => { editingNotes.delete(row.case); draw(); } }, "Cancel")));
  };

  const draw = () => {
    const history = [];
    const form = [];
    if (editingNotes.has(row.case) && !notes.some((n) => n.id === editingNotes.get(row.case)))
      editingNotes.delete(row.case);
    if (resolvingNotes.has(row.case) && !notes.some((n) => n.id === resolvingNotes.get(row.case)))
      resolvingNotes.delete(row.case);
    if (notes.length) {
      history.push(h("ul", { class: "notes" }, notes.map((n) => {
        if (editingNotes.get(row.case) === n.id) return h("li", {}, noteEditor(n));
        if (resolvingNotes.get(row.case) === n.id) return h("li", {}, noteResolver(n));
        const done = n.resolution || null;
        // A corroborated mesh flag names its author in its flag
        // words (issue #800): it is a flag in its own right — a
        // claim plus the measurement that backs it — not a model's
        // or a person's "for a look", and its list row wears the
        // distinction (the .corroborated edge in studio.css).
        const flagWords = !done && n.flagged
          ? (n.by === corroborationAuthor() ? "Flagged by mesh corroboration" : "Flagged for a look")
          : null;
        const meta = [flagWords, when(n.at),
          n.by ? `by ${n.by}` : "no name", n.edited_at ? "edited" : null].filter(Boolean).join(" · ");
        const li = h("li", done ? { class: "resolved" }
          : (n.by === corroborationAuthor() && n.flagged ? { class: "corroborated" } : {}),
          h("span", { class: "grow" }, n.text || null,
            h("small", { class: "muted" }, n.text ? ` — ${meta}` : meta),
            runLine(n, e) ? h("small", { class: "muted" }, ` ${runLine(n, e)}`) : null,
            done ? h("small", { class: "note-resolution" },
              ` Addressed: ${done.text}` +
              ` — ${done.by || "no name"} · ${when(done.at)}`) : null),
          done ? null : h("button", { class: "btn ghost small-btn", onclick: () => resolveNote(n, li) }, "Mark done"),
          h("button", { class: "btn ghost small-btn", onclick: () => editNote(n, li) }, "Edit"),
          h("button", { class: "btn ghost small-btn", onclick: async () => {
            const res = await post(`/smoke/notes/${n.id}/delete`, { case: row.case });
            if (!res.ok) return showError(res);
            toast("Note removed");
            refresh(res.data);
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
      // On a case the checks passed, the form carries no flag tick
      // (issue #849): adding the note is the act — her words on a
      // passed result are her verdict on it, and the case stands
      // failed on them until the note is marked done, so a separate
      // tick would only ask her to say the same thing twice. A
      // wordless flag stays its own one-tap act on the row ("Flag
      // for a look"), here as everywhere: a flag alone is not a
      // verdict (issue #693). Every other case keeps the tick, as
      // it has always stood.
      const passed = row.state === "pass" || row.state === "workflow-only";
      const flag = passed ? null
        : h("input", { type: "checkbox", "data-field": "note-new-flag" });
      form.push(
        h("label", { class: "field" }, h("span", {}, "Leave a note on this result"), box),
        passed
          ? h("small", { class: "help" },
              "The checks passed this result — a note here is your verdict on it: "
              + "it stands failed on your words until the note is marked done.")
          : h("label", { class: "check" }, flag, h("span", {}, h("b", {}, "Flag it for a look"),
              h("small", { class: "help" }, " The checks passed this, but it is wrong — flag it so it gets looked at."))),
        h("button", { class: "btn small-btn", onclick: async () => {
          const flagged = flag ? flag.checked : false;
          if (!box.value.trim() && !flagged) { box.focus(); return toast("Write the note first."); }
          await ensureName();
          const text = box.value.trim();
          const res = await post("/smoke/notes", { case: row.case, text, flagged });
          if (!res.ok) return showError(res);
          toast(passed
            ? "Saved — this result stands failed on your note"
            : (flagged
              ? (text ? "Saved, and flagged for a look" : "Flagged for a look")
              : "Note saved"));
          refresh(res.data);
          if (opts.onNoteSaved) opts.onNoteSaved({ text, flagged });
        } }, "Save the note"));
    }
    if (opts.judge && history.length)
      holder.replaceChildren(
        h("details", { class: "details smoke-notes-history" },
          h("summary", {}, `Notes so far · ${notes.length}`), ...history),
        ...form);
    else holder.replaceChildren(...history, ...form);
  };

  const noteResolver = (n) => {
    const box = h("textarea", { class: "note-input", rows: "3", "data-field": "note-resolve",
      placeholder: "What was done about it?" });
    return h("span", { class: "grow" }, box,
      h("div", { class: "btn-row" },
        h("button", { class: "btn small-btn", onclick: async () => {
          if (!box.value.trim()) { box.focus(); return toast("Say what was done about it first."); }
          await ensureName();
          const res = await post(`/smoke/notes/${n.id}/resolve`,
            { case: row.case, resolution: box.value.trim() });
          if (!res.ok) return showError(res);
          resolvingNotes.delete(row.case);
          toast("Marked done");
          refresh(res.data);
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

// ---- the one population: rows, and a case's edge tone --------------------------------
// Every number on this page is counted from this one set of rows
// (every case the payload carries: workflows, actions, territory, op
// cases) through the one bucketing in smoke_categories.js — the
// categories, the queue predicates and the counts live there, shared
// with the views that follow this set (issues #582/#584).

const allRows = (d) => [...d.workflows, ...d.actions, ...(d.territory || []), ...(d.ops || [])];

// A case's verdict edge wears its category's meaning, muted where the
// category is a resting one (the chip dots and the bar wear the
// category tones themselves; the edge is a quieter instrument).
const EDGE_TONES = { passed: "ok", failed: "fail", look: "warn", stale: "warn",
  notrun: "unknown", skipped: "unknown", cantrun: "unknown" };
const bucketTone = (row) => EDGE_TONES[categoryOf(row)];

// ---- the one-glance status (issue #581) ----------------------------------------------
// The very top of the page answers one question — is the smoke
// running, waiting, complete, or blocked — from the watcher payload
// and the counts, and the answer shapes the rest of the page: Blocked
// puts its remedy at the top of the body (blockedNotice below), and
// every other state lets the queue lead as it does. The states are
// derived, never asserted: Complete is the owed set standing empty;
// Running is the watch's own activity record naming the case it is on
// right now; Waiting is a live watch between cases (or practice,
// where no watch ever runs); Blocked is work owed with nothing able
// to move it — no live watch at all, or one case holding the watch
// past the heartbeat's own stuck threshold, the same six hours.

const STUCK_MS = 6 * 3600 * 1000;

function smokeStatus(d, rows, c) {
  // The owed count keeps its own words (issues #604, #662): it is
  // the watcher's wider work list — it re-runs failed cases too —
  // while the verdict line's "still to run" names the partition's
  // smaller subset (Not run yet + Out of date). One name names one
  // number everywhere on the page, so the status spends the owed
  // count as "owed a run", exactly as the heartbeat below does —
  // never in the verdict's words.
  const owedWords = `${c.owed} owed a run`;
  if (!c.owed)
    return { key: "complete",
      sentence: "Nothing is waiting to run — every case has a current result." };
  const act = (d.watcher && d.watcher.activity) || null;
  if (act && (act.kind === "running" || act.kind === "reviewing")) {
    const row = rows.find((r) => r.case === act.case);
    const name = row ? row.label : (act.label || act.case || "a case");
    const verb = act.kind === "running" ? "running" : "reviewing";
    if (act.since && (Date.now() - Date.parse(act.since)) > STUCK_MS)
      return { key: "blocked", stuck: name,
        sentence: `The watcher has been ${verb} ${name} since ${when(act.since)} — it looks stuck.` };
    return { key: "running",
      sentence: `The watcher is ${verb} ${name} now · ${owedWords}.` };
  }
  if (d.watcher)
    return { key: "waiting",
      sentence: `The watcher is waiting for a quiet moment · ${owedWords}.` };
  if (d.simulated)
    return { key: "waiting", sentence: `${owedWords}.` };
  return { key: "blocked", noWatcher: true,
    sentence: `${owedWords}, but no smoke watcher is running on this PC.` };
}

function statusLine(d, rows, c) {
  const s = smokeStatus(d, rows, c);
  return h("div", { class: "smoke-status", "data-status": s.key },
    h("span", { class: "smoke-status-word" }, stateWord(s.key)),
    h("span", { class: "smoke-status-line" }, s.sentence));
}

// Blocked is the one status that changes the body: the remedy stands
// at its top, in plain words, instead of leaving the reader to infer
// it from a count. For a missing watch the remedy is starting it (the
// watch is `dd smoke --watch`, docs/SMOKE.md); for a stuck one it is
// the PC check the heartbeat already hints at.
function blockedNotice(d, rows, c) {
  const s = smokeStatus(d, rows, c);
  if (s.key !== "blocked") return null;
  const text = s.noWatcher
    ? "Nothing will run until the watcher starts. On the PC, start it with: dd smoke --watch"
    : `The watcher looks stuck on ${s.stuck}. Check on the PC — if that run has died, restarting the watcher (dd smoke --watch) clears it.`;
  return h("div", { class: "card smoke-blocked edge-fail" },
    h("p", { class: "small" }, h("b", {}, "Blocked. "), text));
}

// A ledger carrying sections this build does not know (issue #1517):
// a newer build — the watcher, which advances on its own clock —
// wrote them, and this studio predates them. The read tolerated them
// (ledger.unknown_sections), so the page renders; this line names
// what it is not showing instead of the page refusing the ledger.
function unknownSectionsNotice(d) {
  const names = d.unknown_sections || [];
  if (!names.length) return null;
  return h("div", { class: "card smoke-unknown edge-warn" },
    h("p", { class: "small" }, h("b", {}, "Written by a newer build. "),
      `The smoke ledger carries ${names.length === 1 ? "a section" : "sections"} this studio predates: ${names.join(", ")}. ` +
      "They are kept untouched, and everything this build knows is shown; deploy the studio onto current code to read them."));
}

// The verdict line: the page's one-sentence answer, in the design's
// words (§7.11). Practice is one clause here and nowhere else on the
// page. Every clause is a count from the one partition, so the
// numbers add back to the total the first clause names: passing, the
// queue's split of the failed/needs-a-look categories (need your eyes
// + reviewed + known issues + flagged + dispositioned), still to run
// (not run yet + out of date
// — no current verdict either way), and the declared resting states,
// each named only when it stands.
function verdictText(d, c) {
  const practice = d.simulated ? " Practice — nothing here ran on a PC." : "";
  const still = c.notrun + c.stale;
  if (!c.eyes && !c.failed && !still && !c.cantrun) {
    const skipped = c.skipped ? ` ${c.skipped} skipped.` : "";
    return `All clear — ${c.passed} of ${c.total} cases passing.${skipped}${practice}`;
  }
  const parts = [`${c.passed} of ${c.total} passing`];
  if (c.eyes) parts.push(`${c.eyes} need your eyes`);
  if (c.reviewed) parts.push(`${c.reviewed} reviewed`);
  if (c.known) parts.push(`${c.known} known issue${c.known === 1 ? "" : "s"}`);
  if (c.flagged) parts.push(`${c.flagged} flagged`);
  if (c.dispositioned) parts.push(`${c.dispositioned} dispositioned`);
  if (still) parts.push(`${still} still to run`);
  if (c.skipped) parts.push(`${c.skipped} skipped`);
  if (c.cantrun) parts.push(`${c.cantrun} can't run`);
  return `Not proven yet — ${parts.join(" · ")}.${practice}`;
}

// The verdict line as it stands on the page: the verdictText
// sentence, with its passing clause as the door to the passed cases
// (issue #655). The passed set is the biggest, healthiest set on
// the page, and the number she reads in the verdict is the thing
// she can tap: the tap selects Passed in the fields' selection and
// the browse view stands on those cases. Nothing else on the
// landing names that path — the chips sit behind the bar — so the
// clause she is already reading carries it.
function verdictLine(d, c) {
  const text = verdictText(d, c);
  if (!c.passed) return text;
  const m = text.match(/^(.*?— )(\d+ of \d+(?: cases)? passing)(.*)$/s);
  if (!m) return text;
  return [m[1],
    h("button", { class: "smoke-verdict-link",
        title: "Look at the cases that passed",
        onclick: () => { selectCategories(["passed"]); redraw(); } }, m[2]),
    m[3]];
}

// The code line: the checkout stamp of the code that computed this
// page's figures, named directly under the verdict (issue #833).
// Two surfaces on different code once presented as one contradiction
// with no visible cause — the watcher re-proving under old
// fingerprints while this page, on current code, read the results
// as stale — because neither surface said what code it ran. The
// watcher's own stamp rides the heartbeat below, so a page and a
// watcher on different code show both stamps on the one page. A
// payload whose code did not come from a readable checkout names
// that instead of staying silent.
//
// The stamp is the derivation's, kept truthful by the freshness
// clock (issue #1978): when the checkout has moved past the code
// this studio loaded, the figures are re-derived from the checkout
// as it stands, and the stamp is that checkout's. When the fresh
// read cannot be made, the payload carries the lag and the line
// words it in full: these are the older code's figures, both
// checkouts named, and verdicts a changed judge would stale may
// still show as current until the studio restarts.
function codeLine(d) {
  // Practice keeps its one clause in the verdict line and nowhere
  // else on the page; its payload claims no checkout stamp either.
  if (d.simulated) return null;
  const sha = d.code && d.code.checkout;
  if (d.code_lag) {
    const from = d.code_lag.computed_with
      ? `code from checkout ${d.code_lag.computed_with.slice(0, 12)}`
      : "code whose checkout could not be read";
    return h("p", { class: "small muted smoke-code" },
      `Figures computed with ${from}; the checkout has moved to ` +
      `${d.code_lag.checkout.slice(0, 12)} and a fresh read of its code ` +
      "could not be made, so verdicts a changed judge would mark out of " +
      "date may still show as current here. Restart the studio to serve " +
      "the new code.");
  }
  const text = sha
    ? `Figures computed with code from checkout ${sha.slice(0, 12)}.`
    : "Figures computed with code that did not come from a readable git checkout, so no checkout is named for them.";
  return h("p", { class: "small muted smoke-code" }, text);
}

// The combined bar (§3's aggregate pattern): one track, one
// denominator — the whole partition, one segment per category in the
// categories' order, so the bar accounts for every case the header
// counts, the not-run-yet share included (issue #581: a progress bar
// shows the queued items too). The bar carries no numbers — the
// category toggles in the fields are its legend and the page's only
// other accounting.
function aggBar(c) {
  if (!c.total) return null;
  return h("div", { class: "aggbar" },
    CATEGORIES.map((cat) => (c[cat.key] > 0
      ? h("div", { class: cat.seg, style: { width: `${(100 * c[cat.key]) / c.total}%` } }) : null)));
}

// The watcher heartbeat (real mode only): what the watcher is doing
// now, in its own record — the case it is running or reviewing at
// this moment, named in the present tense; that it is waiting, when
// it is between cases; and, when no live watch is reporting (none
// running, or one from before activity recording), the freshest true
// state the ledger holds, worded as it stands. How many cases it
// still owes rides on every form, worded as owed a run — the
// watcher's list is wider than the header's Queued figure (it
// re-runs failed cases too, issue #604), and the two counts never
// share a name. A watcher that owes work and has
// not run in a long while wears the warning colour — a dead or stuck
// watcher is visible on the page whose numbers depend on it.
function heartbeat(d, rows, c) {
  if (d.simulated) return null;
  let last = null;
  for (const r of rows)
    if (r.entry && r.entry.at && (last === null || Date.parse(r.entry.at) > Date.parse(last)))
      last = r.entry.at;
  const longAgo = !last || (Date.now() - Date.parse(last)) > 6 * 3600 * 1000;
  const act = (d.watcher && d.watcher.activity) || null;
  let text, warn = false;
  if (act && (act.kind === "running" || act.kind === "reviewing")) {
    const row = rows.find((r) => r.case === act.case);
    const name = row ? row.label : (act.label || act.case || "a case");
    const verb = act.kind === "running" ? "Running" : "Reviewing";
    // One case holding the card for hours is a stuck watch, not a
    // working one: the start time joins the sentence and the line
    // takes the warning colour, so the age is never hidden.
    const stuck = act.since && (Date.now() - Date.parse(act.since)) > 6 * 3600 * 1000;
    text = stuck
      ? `Watcher: ${verb.toLowerCase()} ${name} — started ${when(act.since)} · ${c.owed} owed a run.`
      : `Watcher: ${verb.toLowerCase()} ${name} now · ${c.owed} owed a run.`;
    warn = stuck && c.owed > 0;
  } else if (act && act.kind === "waiting") {
    text = last
      ? `Watcher: waiting for a quiet moment · last case ran ${when(last)} · ${c.owed} owed a run.`
      : `Watcher: waiting for a quiet moment · no case has run yet · ${c.owed} owed a run.`;
    warn = c.owed > 0 && longAgo;
  } else {
    text = last
      ? `Watcher: last case ran ${when(last)} · ${c.owed} owed a run.`
      : `Watcher: no case has run yet · ${c.owed} owed a run.`;
    warn = c.owed > 0 && longAgo;
  }
  // The watch's code rides its heartbeat when its lock records it
  // (issue #833): named beside the page's own code line above, a
  // watcher running different code from the page is visible as
  // exactly that. A lock that carries no stamp — its code record
  // was denied at startup, or the watch predates code recording —
  // names the absence on the payload (issue #2218), and the line
  // words it as the absence: a line that named nothing once left
  // room for a stale stamp to stand in for a live watch's code.
  if (d.watcher && d.watcher.code === "code unrecorded")
    text += " Its code is unrecorded.";
  else if (d.watcher && d.watcher.code)
    text += ` Its code is from checkout ${d.watcher.code.slice(0, 12)}.`;
  return h("p", { class: "small smoke-heartbeat" + (warn ? " warn" : " muted") }, text);
}

// Model files are not on this page — at most one line here, when
// changed files have staled their cases, pointing at where the files
// are managed.
function modelsLine(d) {
  const n = (d.models || []).filter((m) => m.state === "stale").length;
  if (!n) return null;
  return h("p", { class: "small muted smoke-models-line" },
    `${n} model file${n === 1 ? "" : "s"} changed — their cases read Out of date. `,
    h("a", { href: "#/build?show=setups" }, "Model setups"));
}

// The reviewer reliability readout (issue #800): the corroboration
// record read as production numbers, one line per suspicion source
// beside the model-files line in the header's counts. Per reviewer
// model: the suspicions it raised on mesh reviews, and how the
// geometry checks settled them — a reviewer that manufactures
// charges reads as a refuted count as large as its raised count, at
// a glance, which is the whole point of keeping the record. The
// structural source stands on its own line: its catches never pad a
// reviewer's row, and a reviewer that stayed silent is not credited
// with them.
function reviewersLine(d) {
  const rows = (d.reviewers || []).filter((r) => r.reviews > 0);
  if (!rows.length) return null;
  const line = (r) => {
    const who = r.structural ? "Structural check" : `Reviewer ${r.model}`;
    return `${who}: ${r.raised} suspicion${r.raised === 1 ? "" : "s"} raised over ` +
      `${r.reviews} mesh review${r.reviews === 1 ? "" : "s"} — ${r.corroborated} backed by measurement · ` +
      `${r.refuted} refuted · ${r.indeterminate} not settled.`;
  };
  return h("div", { class: "smoke-reviewers" },
    rows.map((r) => h("p", { class: "small muted smoke-reviewers-line" }, line(r))));
}

// ---- a case's face and its record ------------------------------------------------------
// A case shows its face — verdict colour, name, state word, when it
// last ran — and its record sits behind its own fold, opened on demand:
// the same shape on a plain row, in the review queue, and in a
// comparison cell, so there is one representation of a case anywhere
// on the page. The record is everything the old page laid out inline:
// what it was given, what it made, what was asked, the VL review,
// the failing run's kept record, the run's bookkeeping (behind its
// own fold, towards the end — issue #583), and the notes — a note is
// left from inside the expanded record, without leaving the page or
// the group the case sits in (issue #226).

// The face's one badge (issue #661): the case's CURRENT state —
// the reader word for its category in the one bucketing — and
// nothing else. A face used to stack every state the case had ever
// held (a reviewed, passed case still wearing "VL review: needs a
// look" and "Flagged for a look"; a proven failure wearing both
// "Proven by the checks" and "Failed"), so the reader had to
// reconcile the case's history before she could read its present.
// The history — it was flagged, the VL review said no, a person
// reviewed it, the checks proved the failure — lives in the
// record, where the design puts it (§7.11: reader states only;
// §4: one word per state). The same badge names the case wherever
// it stands: a row, a comparison cell, the queue browser, a group
// picture.
const CATEGORY_BADGE = { passed: "passed", failed: "failed", look: "needs_look",
  stale: "out_of_date", notrun: "not_run", skipped: "skipped", cantrun: "cant_run" };

function stateBadge(row) {
  return badge(CATEGORY_BADGE[categoryOf(row)]);
}

// The face's one qualifier (issue #661): where a second fact
// genuinely coexists with the state — the case is back because its
// tracked issue closed, the VL review on the current run is why it
// needs a look, a person's flag is still outstanding, the checks
// could not judge it — it rides beside the badge as words, never
// as a second state badge, and at most one stands: the first that
// applies, in the order above. Everything else is the record's.
function faceQualifier(row) {
  let words = null;
  if (knownResurfaced(row)) words = "Issue closed — back for a look";
  else {
    // A mesh review's corroboration speaks before the review's own
    // words (issue #800): a flag the corroboration step wrote is not
    // a VL opinion, and suspicions no check backed are labelled
    // unverified — the two never share the "needs a look" wording a
    // still's failed review wears.
    const corr = corroborationOf(row);
    const r = row.entry_current && row.entry ? row.entry.review : null;
    // A person fail is why the case stands failed (issue #849): her
    // note is the verdict, and the face names it before any machine
    // word — the machines' facts about the run are in the record.
    if (personFailOf(row)) words = "Person fail";
    else if (corr && corr.state === "flagged" && corr.flag_written) words = "Flagged by mesh corroboration";
    else if (corr && corr.state === "flagged") words = "Mesh corroboration: a claim was backed";
    else if (corr && (corr.state === "unverified" || corr.state === "not_run")) words = "Unverified suspicion";
    else if (r && r.outcome === "fail") words = "VL review: needs a look";
    else if (r && r.outcome === "unparseable") words = "VL review: couldn't judge";
    else if (row.entry_current && reviewErrorOf(row.entry)) words = "VL review: could not run";
    else if ((row.flagged || 0) > 0) words = "Flagged for a look";
    else if (row.state === "unjudged") words = "Couldn't judge";
  }
  return words ? h("span", { class: "small smoke-face-qual" }, words) : null;
}

// The face: the case's name and its badges, and — on a row, not in a
// grid cell (the cell's facts line carries its own copy) — a second
// line with when it last ran and, where a run exists and the case is
// not already flagged, the flag action. Flagging is one tap on the
// row (§7.11): the tap itself leaves a wordless flagged note — a flag
// is an act, not a form — and its words are added after, from the
// note's own Edit in the record.
function rowHead(row, ui, opts = {}) {
  const e = row.entry;
  const kids = [h("div", { class: "row between" }, h("b", {}, row.label),
    h("span", { class: "row" },
      faceQualifier(row),
      stateBadge(row)))];
  if (opts.meta) {
    const flagBtn = e && !row.flagged && row.case
      ? h("button", { class: "btn ghost small-btn", onclick: () => ui.onFlag(row.case) }, "Flag for a look")
      : null;
    // The queue's own acts, on a row that still needs eyes (issue
    // #561): Skip sends it to the back of the queue without judging
    // it; Mark reviewed records that it has had a person's eyes and
    // moves it to the Reviewed pool. One tap each, like the flag.
    const skipBtn = needsEyes(row) && row.case
      ? h("button", { class: "btn ghost small-btn", onclick: () => ui.onSkip(row.case) }, "Skip for now")
      : null;
    const reviewBtn = needsEyes(row) && row.case
      ? h("button", { class: "btn ghost small-btn", onclick: () => ui.onReview(row.case) }, "Mark reviewed")
      : null;
    kids.push(h("div", { class: "row smoke-face-meta" },
      e ? h("span", { class: "small muted" }, `Last run ${when(e.at)}`) : null,
      h("span", { class: "grow" }),
      skipBtn, reviewBtn, flagBtn));
  }
  return h("div", { class: "smoke-head" }, kids);
}

// What stands on the face itself, under the head: a skipped case's
// reason, and a can't-run case's plain account of itself (with where
// the fix lives implied by the words — a workflow is saved from a
// subject's step pages). Every other state's note is bookkeeping and
// belongs inside the record (§4), not on the face.
function faceNote(row, skipReasons) {
  if (row.state === "skipped" && row.case && skipReasons[row.case])
    return h("p", { class: "small muted" }, skipReasons[row.case]);
  if (row.state === "missing" || row.state === "not-wired")
    return h("p", { class: "small muted" }, STATE_NOTES[row.state]);
  // A queue skip (not the declared state above): the case was sent to
  // the back of the review queue, and its face says so where it sits.
  if (row.skip && needsEyes(row))
    return h("p", { class: "small muted" }, "Skipped for now — this one sits at the back of the queue.");
  // A parked case (issue #622): out of the queue on the record of the
  // issue that tracks its fix — its face says so where it sits, in the
  // Known issues pool, so the park is never a silent disappearance.
  if (inKnown(row))
    return h("p", { class: "small muted" },
      "Parked as a known issue — the fix is tracked on the attached issue, in its record below.");
  // A dispositioned case (issue #695): out of the queue on the
  // verdict already recorded against this run — its face says so
  // where it sits, in the Dispositioned pool, so the stand-down is
  // never a silent disappearance either.
  if (inDispositioned(row))
    return h("p", { class: "small muted" },
      "Dispositioned — this run was already answered with a verdict, in its record below; it waits for its re-run, not for fresh eyes.");
  // A case standing on a person's unresolved flag (issue #1691):
  // out of the queue on her own word — she flagged it, and it waits
  // in the Flagged pool for the flag's disposition, not for a look
  // she already gave. Its face says so where it sits, with her
  // flag's words where the flag carries them.
  const pflag = inFlagged(row) ? personFlagOf(row) : null;
  if (pflag)
    return h("p", { class: "small muted" },
      `Flagged by ${pflag.by} — parked out of the queue until the flag is dispositioned.` +
      (pflag.text ? ` Her flag: “${pflag.text}”` : ""));
  return null;
}

// States whose note is part of the record rather than the face: what
// changed, what was interrupted, what the run did not record, and the
// two derived states that explain themselves.
const RECORD_NOTE_STATES = ["stale", "interrupted", "no-prompt", "workflow-only", "uncovered"];

// ---- known issues: the attached GitHub issues and the park (issue #622) --------
// A queue case's problem is sometimes already understood and filed:
// its record carries the attach — one or more GitHub issues, by
// number — and the park that takes the case out of the active queue
// while an attached issue tracks the fix. The block stands in the
// record wherever the case stands (the queue, the Known issues pool,
// the catalogue): one representation, like the notes. An attached
// issue's state rides on the row from the payload, read where the
// page's data is built; a parked case with an attached issue read as
// closed is back in the queue, and the block says why.

function knownBlock(row, ui) {
  const k = row.known || null;
  if (!row.case || (!k && !needsEyes(row))) return null;
  const kids = [];
  const issues = (k && k.issues) || [];
  for (const issue of issues) {
    kids.push(h("div", { class: "row smoke-known-issue" },
      h("span", { class: "grow" },
        h("b", {}, `Issue #${issue.number}`),
        issue.title ? ` — ${issue.title}` : "",
        issue.state ? h("span", { class: "small muted" }, ` · ${issue.state}`) : null,
        h("small", { class: "muted" },
          ` attached ${when(issue.at)}${issue.by ? ` by ${issue.by}` : ""}`)),
      h("button", { class: "btn ghost small-btn",
        onclick: () => ui.onKnownDetach(row.case, issue.number) }, "Detach")));
  }
  if (k && k.parked && !k.resurfaced)
    kids.push(h("p", { class: "small" },
      `Parked as a known issue ${when(k.parked.at)}${k.parked.by ? ` by ${k.parked.by}` : ""} — ` +
      "out of the review queue while the attached issue tracks the fix."));
  if (knownResurfaced(row))
    kids.push(h("p", { class: "small" },
      "An attached issue has closed, so this case is back in the queue — " +
      "the fix it was waiting on needs a fresh look."));
  const numBox = h("input", { type: "text", inputmode: "numeric", "data-field": "known-number",
    placeholder: "Issue number", "aria-label": "Issue number" });
  const titleBox = h("input", { type: "text", "data-field": "known-title",
    placeholder: "Its title (optional)", "aria-label": "Issue title" });
  kids.push(h("div", { class: "smoke-known-form" }, numBox, titleBox,
    h("button", { class: "btn small-btn", onclick: () =>
      ui.onKnownAttach(row.case, numBox.value, titleBox.value, numBox) }, "Attach issue")));
  if (k && k.parked && !k.resurfaced)
    kids.push(h("div", { class: "btn-row" },
      h("button", { class: "btn ghost small-btn", onclick: () => ui.onKnownUnpark(row.case) },
        "Un-park — back in the queue")));
  else if (issues.length && (needsEyes(row) || inKnown(row)))
    kids.push(h("div", { class: "btn-row" },
      h("button", { class: "btn ghost small-btn", onclick: () => ui.onKnownPark(row.case) },
        "Park as a known issue")));
  return h("div", { class: "smoke-known" },
    h("p", { class: "small" }, h("b", {}, "Known issue")), ...kids);
}

// ---- the item view's own arrangement (issue #583) ------------------------------
// How one case's record presents what the run was given against what
// it made is the reader's standing choice, not each record's: the
// pair stands side by side or top and bottom, the reference pictures
// can be switched off, and the pictures are sized the same unless
// that is switched off. The three choices hold for every item view —
// the review node's standing case and a browse row's record alike —
// until changed, and they survive a full page reload (issue #659):
// they are the reader's own presentation choices, so they live in
// the browser's local storage on her PC (the jobs list's pattern,
// jobs.js), not in any game's data — leaving a game and coming back
// to another finds the same setup standing. Storage that refuses
// (private mode) leaves the choices standing for the session, as
// they did before #659.
// The arrangement belongs to the standalone record; a comparison
// cell's record keeps the grid's own presentation (its outputs
// already stand sized alike in the grid). The reference switch is
// the one choice that reaches into a cell's record too: it governs
// the given sections wherever a record shows them, and the media
// sections' headings with them (issue #698). The controls
// themselves stand on the review node's banner (issue #698 —
// Vira's direction: the item view settings are global toggles
// there, not controls inside each case's area), applying in both
// of the node's arrangements; a record outside the node presents
// by the standing choices, with no toggles of its own.
let itemLayout = "side";
let itemRefs = true;
let itemEqualSize = true;

const ITEM_VIEW_KEY = "dd.studio.smoke.itemView";
try {
  const saved = JSON.parse(localStorage.getItem(ITEM_VIEW_KEY) || "null");
  if (saved) {
    if (saved.layout === "side" || saved.layout === "stack") itemLayout = saved.layout;
    if (typeof saved.refs === "boolean") itemRefs = saved.refs;
    if (typeof saved.equalSize === "boolean") itemEqualSize = saved.equalSize;
  }
} catch (e) { /* private mode: the defaults stand */ }
function saveItemView() {
  try {
    localStorage.setItem(ITEM_VIEW_KEY, JSON.stringify(
      { layout: itemLayout, refs: itemRefs, equalSize: itemEqualSize }));
  } catch (e) { /* private mode: the session's choices stand */ }
}

// The item view's controls, standing on the review node's banner
// (issue #698): the arrangement as two chips, the reference
// pictures and the same-sizing as toggle chips — the review
// node's chip pattern, in the banner's own rows.
function itemControls() {
  const pick = (on, word, set) => h("button",
    { class: "chip" + (on ? " on" : ""), "aria-pressed": on ? "true" : "false",
      onclick: () => { set(); saveItemView(); redraw(); } }, word);
  return h("div", { class: "chips-pick smoke-item-controls" },
    h("span", { class: "small muted" }, "Item view:"),
    pick(itemLayout === "side", "Side by side", () => { itemLayout = "side"; }),
    pick(itemLayout === "stack", "Top and bottom", () => { itemLayout = "stack"; }),
    pick(itemRefs, "Reference images", () => { itemRefs = !itemRefs; }),
    pick(itemEqualSize, "Same size", () => { itemEqualSize = !itemEqualSize; }));
}

// Given and made as one pair, in the standing arrangement: the two
// folds in a two-column grid, or one under the other, their pictures
// sized the same while same-sizing is on. With only one side
// standing there is no pair to arrange — the side stands as it
// always did.
function givenMadePair(given, made) {
  if (!given || !made) return given || made;
  return h("div", { class: "smoke-pair " + itemLayout + (itemEqualSize ? " eq" : "") },
    given, made);
}

// The run's bookkeeping — when it ran, who and what machine ran it,
// how long it took, its peak card memory, and the checkers'
// measures — demoted out of the record's default view (issue #583):
// it stands behind this fold, towards the record's end, never at
// its top. In a comparison cell the face already carries the timing
// facts; the fold there keeps who ran it and the measures.
function runDetailsFold(row, e, inGroup) {
  const kids = [];
  if (inGroup) {
    if (e.by) kids.push(h("p", { class: "small muted" }, `Run by ${e.by}`));
  } else {
    const meta = [`Last run ${when(e.at)}`];
    if (e.by) meta.push(`by ${e.by}`);
    if (e.machine) meta.push(`on ${e.machine}`);
    if (e.seconds !== null && e.seconds !== undefined) meta.push(`took ${duration(e.seconds)}`);
    if (e.vram_mib) meta.push(`peak card memory ${Number(e.vram_mib).toLocaleString()} MB`);
    kids.push(h("p", { class: "small muted" }, meta.join(" · ")));
  }
  const measures = Object.entries(e.measurements || {})
    .filter(([, v]) => v !== null && typeof v !== "object");
  if (measures.length)
    kids.push(h("div", { class: "smoke-measures" },
      measures.map(([k, v]) => h("div", { class: "smoke-measure" },
        h("span", { class: "muted" }, measureWord(k)), h("b", {}, measureValue(v))))));
  if (!kids.length) return null;
  return h("details", { class: "details smoke-run-details" },
    h("summary", {}, "Timing, machine and measures"), kids);
}

// The given side of a run's pair, resolved once for every surface
// that shows it: the kept inputs under their fold, or — standalone
// only — the plain-words account of why they are not shown (a run
// made under a different shape of the case, or a run from before
// inputs were recorded). In a comparison group whose records agree,
// the given is the group's, shared — this returns nothing and the
// group shows it once, at the group.
function givenNodeFor(row, e, inGroup = false, groupShared = false) {
  if (inGroup && groupShared) return null;
  const node = row.entry_current
    ? inputsBlock(inGroup ? "What this one was given" : "What it was given", e.inputs) : null;
  if (node) return node;
  if (!inGroup && !row.entry_current && (e.inputs || []).length)
    return h("p", { class: "small muted" },
      "That run was made under a different shape of this test, so the inputs it kept are not shown as this test's — the test has changed since the run.");
  if (!inGroup && row.expects_inputs && e.inputs === undefined)
    return h("p", { class: "small muted" },
      "The reference media wasn't recorded for this run — only runs since inputs started being kept carry it.");
  return null;
}

// The pictures of a standalone record (issue #583): the given/made
// pair itself in the standing arrangement. The item view's controls
// stood here once, decided by the kept media in the record's data;
// they stand on the review node's banner now (issue #698), where
// switching the reference pictures off can never strand the switch
// that brings them back. The review mode's judging surface (issue
// #650) leads with exactly this section.
function pairKids(row, e, givenNode) {
  const kids = [];
  const pair = givenMadePair(itemRefs ? givenNode : null,
    artifactBlock("What it made", e.artifacts));
  if (pair) kids.push(pair);
  return kids;
}

// The case's full record. With opts.surface (the review mode's
// judging surface, issue #650) the record is what stands behind
// that surface's fold: the pictures, the flag/comment box and the
// known-issue block stand on the surface itself, so they are not
// repeated here — everything else is, unchanged.
function recordKids(row, skipReasons, ui, inGroup = false, groupShared = false, opts = {}) {
  const e = row.entry;
  const detail = [];
  if (RECORD_NOTE_STATES.includes(row.state))
    detail.push(h("p", { class: "small muted" }, STATE_NOTES[row.state]));
  // The queue's records about this run (issue #561): a proof-failed
  // case stands in the Reviewed pool on the checks' proof, and a
  // reviewed case carries who gave it their eyes, and when — both are
  // part of the run's record, said once, here.
  if (row.proof_failed)
    detail.push(h("p", { class: "small" },
      "The checks proved this failure, so it never queued for eyes — it stands in the Reviewed pool on that proof."));
  if (row.review)
    detail.push(h("p", { class: "small muted" },
      `Reviewed ${when(row.review.at)}${row.review.by ? ` by ${row.review.by}` : ""} — this run has had a person's eyes.`));
  // The disposition (issue #695): the verdict a burn-down or judging
  // pass recorded against this run, quoted from the resolution on
  // the VL review's flag — the account that stands the case down
  // into the Dispositioned pool, said once, here, so the stand-down
  // is never a silent disappearance wherever the record opens. The
  // line stands only while the disposition is in force (the same
  // predicate the pools read): a case with a flag still outstanding
  // is not dispositioned, whatever was resolved beside it.
  const disposition = isDispositioned(row) ? dispositionOf(row) : null;
  if (disposition)
    detail.push(h("p", { class: "small" },
      `Dispositioned ${when(disposition.at)}${disposition.by ? ` by ${disposition.by}` : ""} — ${disposition.text}`));
  // The person's flag (issue #1691): the flag that parks this case
  // out of the active review queue, said once, here — who flagged
  // it, when, and her words where the flag carries them — so the
  // stand-down is never a silent disappearance wherever the record
  // opens. The line stands only while the flag is the reason the
  // case rests: the same predicate the Flagged pool stands on. (A
  // flagged case that has since been reviewed rests on the review;
  // its flag still stands in the notes below, as it should.)
  const pflag = inFlagged(row) ? personFlagOf(row) : null;
  if (pflag)
    detail.push(h("p", { class: "small" },
      `Flagged ${when(pflag.at)} by ${pflag.by} — parked out of the review queue until the flag is dispositioned.` +
      (pflag.text ? ` Her flag: “${pflag.text}”` : "")));
  // The known-issue block (issue #622): the attached issues and the
  // park, in the record wherever the case stands — in the queue, in
  // the Known issues pool, in the catalogue. On the judging surface
  // it stands on the surface itself, beside the other controls.
  if (!opts.surface) {
    const known = knownBlock(row, ui);
    if (known) detail.push(known);
  }
  if (e) {
    // The run's timing, machine and measures are not here any more:
    // they stand behind the run-details fold towards the record's
    // end (runDetailsFold, issue #583). What opens the record is the
    // verdict's own evidence — the stale run's outcome and the
    // problems the checks found.
    if (row.state === "stale" && e.verdict)
      detail.push(h("p", { class: "small" }, `That run ${e.verdict === "pass" ? "passed" : e.verdict === "fail" ? "failed" : "ran unjudged"}.`));
    if ((e.problems || []).length)
      detail.push(h("ul", { class: "small" }, e.problems.map((p) => h("li", {}, p))));
    // What it was given sits beside what it made, so the output can
    // be judged against its inputs (givenNodeFor resolves the given
    // side, including the shared case in a comparison group, whose
    // given shows once at the group instead). In the browse view the
    // grid above shows only the first kept output per member (the
    // glance — issue #584), so the record carries the whole of what
    // the run made, first output included: the record is the full
    // record, wherever it is opened from. On the judging surface
    // (opts.surface) the pair stands on the surface, not here.
    const givenNode = givenNodeFor(row, e, inGroup, groupShared);
    if (inGroup) {
      if (itemRefs && givenNode) detail.push(givenNode);
      detail.push(artifactBlock("What it made", e.artifacts));
    } else if (!opts.surface) {
      detail.push(...pairKids(row, e, givenNode));
    }
    const reqBlock = requestBlock("What was asked", e.request);
    if (reqBlock) detail.push(reqBlock);
    else detail.push(h("p", { class: "small muted" },
      "The prompt wasn't recorded for this run — only runs since prompts started being kept carry one."));
    const revBlock = reviewBlock(e);
    if (revBlock) detail.push(revBlock);
    // The failing run's inputs stay with its record even in a group —
    // like its kept outputs, they are that run's own record, not the
    // group's. The same currency rule as the latest run's inputs
    // applies: a record from a different shape of the case is not shown
    // as this test's.
    const failGiven = itemRefs && row.entry_current
      ? inputsBlock("What it was given (the failing run)", e.fail_inputs) : null;
    if (e.fail_at && e.fail_at !== e.at && ((e.fail_artifacts || []).length || failGiven)) {
      const failMade = (e.fail_artifacts || []).length
        ? artifactBlock(`Kept from the failing run (${when(e.fail_at)})`, e.fail_artifacts) : null;
      if (inGroup) {
        if (failGiven) detail.push(failGiven);
        if (failMade) detail.push(failMade);
      } else {
        // The failing run's given and made are a pair too, under the
        // same standing arrangement as the latest run's.
        const failPair = givenMadePair(failGiven, failMade);
        if (failPair) detail.push(failPair);
      }
      const failReqBlock = requestBlock("What was asked (the failing run)", e.fail_request);
      if (failReqBlock) detail.push(failReqBlock);
      else if ((e.fail_artifacts || []).length)
        detail.push(h("p", { class: "small muted" }, "The prompt wasn't recorded for the failing run either."));
    }
    // The bookkeeping fold stands here, towards the record's end —
    // after the evidence, before what the run does not prove.
    const runDetails = runDetailsFold(row, e, inGroup);
    if (runDetails) detail.push(runDetails);
    if ((e.notProven || []).length)
      detail.push(h("details", { class: "details" }, h("summary", {}, "What this run does not prove"),
        h("ul", { class: "small" }, e.notProven.map((t) => h("li", {}, t)))));
  }
  // The notes ride at the end of the record — listed whenever the case
  // carries any (history stays reachable in every state), with the
  // new-note form wherever a run is on record. On the judging surface
  // the notes block stands on the surface, split (form open, history
  // folded), so it is not repeated here.
  if (!opts.surface && row.case && ((row.notes || []).length || e))
    detail.push(notesBlock(row, (answer) => ui.onNotes(row.case, answer)));
  return detail;
}

// The record fold: one fold per case, carrying the record and the
// notes. (The class is the fold's established name — the e2e and the
// live machinery know it — on a plain row and in a grid cell alike.)
function recordFold(row, skipReasons, ui, inGroup = false, groupShared = false) {
  const detail = recordKids(row, skipReasons, ui, inGroup, groupShared);
  if (!detail.length) return null;
  return h("details", { class: "details smoke-member" },
    h("summary", {}, "Full record and notes"), detail);
}

// One case standing on its own — in the review queue or in the
// browse view: its face, its face note, and its record behind the fold.
// In a review group whose members do not share one ask, each member
// stands on its own ask in plain sight (opts.standAsk, issue #691) —
// the standard it is judged against is not left inside its fold.
function caseRow(row, skipReasons, ui, opts = {}) {
  const kids = [rowHead(row, ui, { meta: true })];
  const note = faceNote(row, skipReasons);
  if (note) kids.push(note);
  if (opts.standAsk) {
    const askNode = standingAsk("What it was asked", reviewAskOf(row));
    if (askNode) kids.push(askNode);
  }
  const fold = recordFold(row, skipReasons, ui);
  if (fold) kids.push(fold);
  return h("div", { class: `card smoke-row edge-${bucketTone(row)}`, "data-case": row.case || "" }, kids);
}

// ---- categories: the cases grouped by what they test ---------------------------
// Workflow cases group under the kind of work their setup does (the words
// the studio already uses for setup kinds), the hand-declared action cases
// under Studio actions, and the territory cases under their own heading.
// The grouping derives from the registry the page already has — no second
// taxonomy. Each heading carries its own counts; the header's accounting
// stays global, over the one population.

// The kind words are the studio's one table (views_build.js's KIND_WORD,
// mirroring the catalog's): this page kept a hand copy once and it drifted
// — denoise worded "Denoising" here and "Cleaning pictures" everywhere
// else, segment missing entirely (#527). One taxonomy, read from its home.
const KIND_WORDS = KIND_WORD;
const KIND_ORDER = ["still", "edit", "multi-ref-still", "inpaint", "denoise", "review",
  "mesh", "refine", "tile", "wang-tile", "frames", "audio", "video", "segment"];

function kindOf(row) {
  const id = String(row.case || "").replace(/^workflow:/, "");
  return ((app.info || {}).registry?.setups?.[id] || {}).kind || "";
}

// ---- comparison groups: one ask, several models --------------------------------
// Inside a category, cases whose definitions ask the same thing the same
// way — the `ask` coverage attaches from each case definition: same
// prompt, same input pictures, same mask/mesh fixtures — differ only in
// which model runs them. Those form a comparison group: one card for
// the shared ask (shown once, and hidden by closing the card), one cell
// per model in the grid, and each member's full record inside its own
// cell, behind its fold — there is no second representation of a member
// anywhere (design §6, issue #226). A case whose ask no sibling in its
// category shares keeps its plain row, unchanged; a case with no ask on
// record (an action case, a workflow with no case) never groups.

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

// One member of the comparison grid: the member itself — its face, the
// facts comparison needs, and the first of what its last run kept, at a
// size where the outputs can actually be told apart — with its full
// record behind its fold inside the cell, so tapping the cell open is
// the only way into the record and the grid stays the comparison
// surface. The browse view is glance-first (issue #584): a member
// whose run kept several outputs shows the first one here and counts
// the rest in small print — the whole set stands in its record, one
// tap away, not stacked in the grid by default.
function compareCell(row, skipReasons, ui, groupShared = false) {
  const e = row.entry;
  const kids = [rowHead(row, ui)];
  const note = faceNote(row, skipReasons);
  if (note) kids.push(note);
  if (e) {
    const facts = [];
    if (e.seconds !== null && e.seconds !== undefined) facts.push(`took ${duration(e.seconds)}`);
    if (e.vram_mib) facts.push(`peak card memory ${Number(e.vram_mib).toLocaleString()} MB`);
    facts.push(`last run ${when(e.at)}${e.machine ? ` on ${e.machine}` : ""}`);
    kids.push(h("p", { class: "small muted" }, facts.join(" · ")));
    const kept = e.artifacts || [];
    if (kept.length) {
      kids.push(artifactView(kept[0]));
      if (kept.length > 1)
        kids.push(h("p", { class: "small muted" },
          `And ${kept.length - 1} more in its record.`));
    }
    else kids.push(h("p", { class: "small muted" }, "The last run kept no output."));
  } else if (row.state !== "skipped" && !note)
    kids.push(h("p", { class: "small muted" }, "Not run yet on this PC."));
  const fold = recordFold(row, skipReasons, ui, true, groupShared);
  if (fold) kids.push(fold);
  return h("div", { class: `compare-cell smoke-row edge-${bucketTone(row)}`, "data-case": row.case || "" }, kids);
}

// The inputs a set of rows shares, when they share any: every
// member that has run as its test now stands must have been fed,
// and all of them the same media (same roles, same kept files) —
// one member's copies then stand for all. Returns the shared refs
// (or null) and how many of the current runs were fed at all, so
// callers can word the disagreement cases themselves.
function sharedInputsOf(rows) {
  const ran = rows.filter((r) => r.entry_current && r.entry);
  const fed = ran.filter((r) => (r.entry.inputs || []).length);
  const sameInputs = (a, b) => a.length === b.length
    && a.every((ref, i) => ref.role === b[i].role && ref.name === b[i].name);
  const shared = fed.length > 0 && fed.length === ran.length
    && fed.every((r) => sameInputs(r.entry.inputs, fed[0].entry.inputs));
  return { inputs: shared ? fed[0].entry.inputs : null, fedCount: fed.length };
}

function compareGroup(key, ask, rows, skipReasons, open, ui, total = null) {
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
  // fed member's own record shows what that one was given. The records
  // that count are runs of the tests as they now stand: an entry
  // recorded under a different shape of its case (its fingerprint is
  // not the case's current one — the definition changed after that
  // run, wherever the run was made) kept whatever THAT shape was fed,
  // which may be media this group is not fed at all. Such an entry
  // never supplies the group's inputs; when it is the only input
  // record the group has, the group says so in plain words instead.
  // A group whose members all predate input recording says so too.
  const { inputs: sharedInputs, fedCount } = sharedInputsOf(rows);
  if (sharedInputs) {
    // The group's given is a given section like any other: the
    // reference switch governs it wherever it shows (issue #698).
    if (itemRefs) askKids.push(inputsBlock("What they were all given", sharedInputs));
  }
  else if (fedCount)
    askKids.push(h("p", { class: "small muted" },
      "These runs were not all fed the same media — what a run was given is on its own record below."));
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
    h("div", { class: "compare-grid" }, rows.map((r) => compareCell(r, skipReasons, ui, !!sharedInputs))));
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
function categoryKids(key, rows, totals, skipReasons, openCategory, ui) {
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
        byKey.get(k), skipReasons, open, ui, totals.get(k)));
    } else kids.push(caseRow(r, skipReasons, ui));
  }
  return kids;
}

// The browse view's find (the audit's J3): the catalogue holds
// every case behind method folds, and a case whose method the
// reader does not know could only be found by opening folds
// blind. The find is Verify's pattern (§7.12) carried to the page
// that needs it more: a labelled control in the browse head, its
// count on the control itself, narrowing the catalogue as she
// types — presentation only, over the payload the page already
// holds (issue #647's architecture: no read stands behind a tap).
// A case matches on its name — which carries its model in
// parentheses — or on its method or model words, so "mesh" and
// "Klein" both find their cases. The find's own accounting is the
// control's count; a method fold's summary keeps counting its
// selected population, exactly as Verify's groups count theirs.
let browseQuery = "";

function findMatches(row) {
  const q = browseQuery.trim().toLowerCase();
  if (!q) return true;
  const hay = `${row.label || ""} ${methodOf(row)} ${modelOf(row)}`.toLowerCase();
  return hay.includes(q);
}

const browseMatches = (row) => selectionMatches(row) && findMatches(row);

function category(key, label, rows, skipReasons, open, ui) {
  const shown = rows.filter(selectionMatches);
  const matched = shown.filter(findMatches);
  if (!matched.length) return null;
  const passed = shown.filter((r) => r.state === "pass").length;
  const failed = shown.filter((r) => r.state === "fail").length;
  const bits = [`${label} · ${shown.length !== rows.length ? `${shown.length} of ${rows.length}` : `${rows.length}`}`];
  if (passed) bits.push(`${passed} passed`);
  if (failed) bits.push(`${failed} failed`);
  // While a find stands, the fold's summary says how much of it
  // matches — the reader hunting a case can see which fold holds
  // it without opening folds blind (and the changed summary is
  // what lets the fold stand open under the find: the redraw's
  // fold preservation keys on the summary's words, so a fold
  // whose contents the find changed is a new fold to it).
  if (browseQuery.trim())
    bits.push(`${matched.length} match${matched.length === 1 ? "" : "es"}`);
  const totals = new Map();
  for (const r of rows) {
    const k = askKey(r);
    if (k) totals.set(k, (totals.get(k) || 0) + 1);
  }
  return h("details", { class: "card verify-group", "data-group": key, open: open || undefined },
    h("summary", {}, bits.join(" · ")),
    h("div", { class: "list" }, categoryKids(key, matched, totals, skipReasons, open, ui)));
}

// ---- the header's fields: category toggles and select actions -------------------
// The fields beneath the bar — the category toggles, the watcher
// heartbeat, the model-files line — are hidden by default and shown
// by tapping the bar (issue #581): the top of the page is the status
// and the verdict, and the accounting is one tap away, on the bar
// itself. The open/closed state is page state, like the selection,
// so it rides through the live beat's redraws.
//
// The colour buttons are toggleable visibility categories: each wears
// its category's dot and count, and tapping toggles that category in
// or out of the selection (smoke_categories.js) that the browse
// view lists by. Completed and Everything are not categories — they are
// select/deselect actions over the categories: Completed selects the
// categories with a current result, Everything selects them all, and
// tapping one while its set stands deselects back to the landing.
// Their counts are their sets' sizes — sums of the one partition, so
// they reconcile with the category counts beside them. Queued is not
// a category either (issue #604): it is a figure in the row — the
// partition's still-to-run subset, Not run yet + Out of date — with
// no tap on it, so the row's only accounting stays the partition's.
// The landing is not a chip: it is the review queue (see queueBody),
// and while a selection stands, a Review queue button returns to it.

let smokeRedraw = null;
let smokeFieldsOpen = false;

// The payload the page last rendered from (issue #647): the live beat
// replaces it with a fresh read every few seconds, and between beats
// the page's own acts work from what it holds — a tap that only
// rearranges what is already on screen re-renders from this, never
// from a refetch, and an act that posts a record applies the record
// the post returns to these rows. It is module state like the
// selection and the review mode's arrangement: one page, one holder.
let smokeData = null;

function redraw() {
  if (smokeRedraw) smokeRedraw();
}

function barToggle(c) {
  const bar = aggBar(c);
  if (!bar) return null;
  return h("button", { class: "smoke-bar", "aria-expanded": smokeFieldsOpen ? "true" : "false",
      "aria-label": smokeFieldsOpen ? "Hide the counts" : "Show the counts",
      onclick: () => { smokeFieldsOpen = !smokeFieldsOpen; redraw(); } },
    bar,
    h("span", { class: "smoke-bar-chev", "aria-hidden": "true" }, smokeFieldsOpen ? "▴" : "▾"));
}

function categoryChips(c) {
  const sel = getSelection();
  const kids = [];
  if (sel)
    kids.push(h("button", { class: "chip smoke-queue-btn",
      onclick: () => { clearSelection(); redraw(); } }, "Review queue"));
  for (const cat of CATEGORIES)
    kids.push(h("button",
      { class: "chip" + (sel && sel.has(cat.key) ? " on" : ""),
        "aria-pressed": sel && sel.has(cat.key) ? "true" : "false",
        onclick: () => { toggleCategory(cat.key); redraw(); } },
      h("span", { class: `fdot tone-${cat.tone}` }),
      `${cat.word} · ${c[cat.key]}`));
  // Queued (issue #604): not a toggle and not an eighth category — a
  // figure standing in the row, the still-to-run subset of the
  // partition beside it (Not run yet + Out of date), drawn from the
  // same counts so it reconciles by construction and never absorbs
  // Failed the way the old chip did. It always stands, at zero
  // included: "Queued · 0" is the truthful read when nothing waits.
  kids.push(h("span",
    { class: "chip smoke-queued",
      title: "Cases waiting to be run — Out of date + Not run yet. Already counted in those categories; Queued is their still-to-run total, not a category of its own." },
    h("span", { class: "fdot tone-run" }),
    `Queued · ${c.queued}`));
  const completedN = COMPLETED_CATEGORIES.reduce((n, k) => n + c[k], 0);
  kids.push(h("button",
    { class: "chip smoke-select" + (sel && sel.size === COMPLETED_CATEGORIES.length
        && COMPLETED_CATEGORIES.every((k) => sel.has(k)) ? " on" : ""),
      onclick: () => { selectCategories(COMPLETED_CATEGORIES); redraw(); } },
    `Completed · ${completedN}`));
  kids.push(h("button",
    { class: "chip smoke-select" + (sel && sel.size === CATEGORIES.length ? " on" : ""),
      onclick: () => { selectCategories(CATEGORIES.map((cat) => cat.key)); redraw(); } },
    `Everything · ${c.total}`));
  return h("div", { class: "chips-pick smoke-filters" }, kids);
}

function fieldsBlock(d, rows, c) {
  return h("div", { class: "smoke-fields", hidden: !smokeFieldsOpen || undefined },
    categoryChips(c),
    modelsLine(d),
    reviewersLine(d),
    heartbeat(d, rows, c));
}

// ---- the review queue: the landing body -----------------------------------------
// The landing carries the review node first (reviewNode below) —
// the working surface for what needs eyes, standing in the page
// while the queue is non-empty and absent when it empties (issues
// #582, #650) — then the Reviewed pool (what has had eyes, and
// what never needed them because the checks proved the failure),
// the Known issues pool, the Flagged pool (what stands on a
// person's unresolved flag, issue #1691), the Dispositioned pool
// (what a verdict on record already answered, issue #695), and
// out of date, each band
// a fold whose summary carries its count. The bands wait folded,
// all alike, so
// a fresh page (nothing run, nothing owed a look) is the header
// alone, not ninety rows announcing their own emptiness (§7.11's
// fresh state). And
// everything else is NOT a band here either: it is the browse
// view (browseBody below), a separate view driven by the category
// selection (issue #584).
function queueBand(key, label, rows, skipReasons, ui, open) {
  if (!rows.length) return null;
  return h("details", { class: "card smoke-band", "data-group": `queue:${key}`, open: open || undefined },
    h("summary", {}, `${label} · ${rows.length} case${rows.length === 1 ? "" : "s"}`),
    h("div", { class: "list" }, rows.map((r) => caseRow(r, skipReasons, ui))));
}

function queueBody(rows, skipReasons, ui) {
  const inBand = (r, bs) => bs.includes(categoryOf(r));
  // The pools wait folded, all three alike (the audit found the
  // Out of date band standing open while its neighbours stood
  // folded — one rule for the pools: their summaries carry their
  // counts, and the node above them is the standing surface).
  // The wrapper is the desktop composition's frame (issue #663):
  // at desk width the node and the pools sit side by side; on the
  // phone they stack in this same order.
  const node = reviewNode(rows, skipReasons, ui);
  const pools = h("div", { class: "smoke-pools" },
    queueBand("reviewed", "Reviewed", rows.filter(inReviewed), skipReasons, ui, false),
    queueBand("known", "Known issues", rows.filter(inKnown), skipReasons, ui, false),
    queueBand("flagged", "Flagged", rows.filter(inFlagged), skipReasons, ui, false),
    queueBand("dispositioned", "Dispositioned", rows.filter(inDispositioned), skipReasons, ui, false),
    queueBand("stale", "Out of date", rows.filter((r) => inBand(r, ["stale"])), skipReasons, ui, false));
  return h("div", { class: "smoke-body" + (node ? " has-node" : "") }, node, pools);
}

// ---- the review node (issues #582, #650) ------------------------------------------
// The review surface is a node in this page's composition, not a
// separate page or a mode the page swaps into (Vira's correction,
// issue #650): it stands in the landing, above the pools, while
// the queue is non-empty, and when the queue empties it is simply
// not there — no entering it, no leaving it. Inside it, the one
// queue (reviewQueue, the one order) is worked two ways,
// switchable, with the last-used arrangement remembered: one case
// at a time, on the streamlined judging surface (reviewOne), a
// verdict or a skip moving the stand to the next case; or in
// groups — cases gathered by the method that generated them or by
// the model they are related to — where a skip, a review, or the
// same flag/comment can land on the whole group at once. An
// expandable browser lists the whole queue inside the node, so
// any item is one tap away. The arrangement is page state, like
// the selection: it rides through the live beat's redraws. Which
// arrangement is the permanent default is Vira's call, left open
// on the issue until she has seen both; the node opens one at a
// time, because the queue order is the working order and verdicts
// are per-run judgements asked for in that order.

let reviewKind = "one";
let reviewGroupBy = "method";
let reviewCurrent = null;
let reviewGroupOpen = null;
let queueOrderIds = [];
let groupOrderKeys = [];

// The node itself is one singular node in one order (issue #698,
// Vira's direction): its head — the Reviewing banner, carrying the
// count still to go, the arrangement chips, and the item view's
// settings as global toggles on the banner — then the working
// arrangement (the standing case, or the groups), then the queue
// browser. The case being worked stands between the banner and
// the browser, never below a card that holds both. It returns
// nothing when the queue is empty — the node is absent from the
// page, and the landing is the header and the pools alone.
function reviewNode(rows, skipReasons, ui) {
  const queue = reviewQueue(rows);
  queueOrderIds = queue.map((r) => r.case);
  if (!queue.length) return null;
  if (!reviewCurrent || !queue.some((r) => r.case === reviewCurrent))
    reviewCurrent = queue[0].case;
  const modeBtn = (kind, word) => h("button",
    { class: "chip" + (reviewKind === kind ? " on" : ""),
      "aria-pressed": reviewKind === kind ? "true" : "false",
      onclick: () => { reviewKind = kind; redraw(); } }, word);
  const byBtn = (by, word) => h("button",
    { class: "chip" + (reviewGroupBy === by ? " on" : ""),
      "aria-pressed": reviewGroupBy === by ? "true" : "false",
      onclick: () => { reviewGroupBy = by; reviewGroupOpen = null; redraw(); } }, word);
  const head = h("div", { class: "card smoke-review-head" },
    h("div", { class: "row between" },
      h("b", {}, `Reviewing · ${queue.length} to go`)),
    h("div", { class: "chips-pick smoke-review-modes" },
      modeBtn("one", "One at a time"), modeBtn("group", "In groups"),
      reviewKind === "group" ? byBtn("method", "By method") : null,
      reviewKind === "group" ? byBtn("model", "By model") : null),
    itemControls());
  return h("div", { class: "smoke-review-node" },
    head, ...(reviewKind === "one"
      ? [reviewOne(queue, skipReasons, ui)]
      : [reviewGroups(queue, skipReasons, ui)]),
    reviewBrowser(queue));
}

// What a queue case is grouped by, under each grouping: its method
// is the kind of work its setup does (the studio's one kind table,
// as the browse view reads it), with the non-workflow cases under
// their own headings; its model is the setup that ran it, named as
// the studio names setups everywhere.
function methodOf(row) {
  const id = String(row.case || "");
  if (id.startsWith("workflow:")) return KIND_WORDS[kindOf(row)] || "Other workflows";
  if (id.startsWith("action:")) return "Studio actions";
  if (id.startsWith("territory:")) return "Territory cases";
  if (id.startsWith("op:")) return "Op cases";
  return "Other cases";
}

function modelOf(row) {
  const id = String(row.case || "");
  if (id.startsWith("workflow:")) return workflowLabel(id.slice("workflow:".length));
  return "Not a model run";
}

// Groups formed over the queue, in queue order: a group stands where
// its first member stands, and its members keep the queue's order —
// so a skipped case sits at the back of its group as it does of the
// queue, and a group of skipped cases sinks as a whole.
function groupQueue(queue, by) {
  const groups = new Map();
  for (const r of queue) {
    const label = by === "model" ? modelOf(r) : methodOf(r);
    const key = `${by}:${label}`;
    if (!groups.has(key)) groups.set(key, { key, label, rows: [] });
    groups.get(key).rows.push(r);
  }
  return [...groups.values()];
}

// The browser: the whole queue behind one fold, for finding
// things — names, state, and the queue's structure. In the
// one-at-a-time arrangement it is a flat jump list, and a tap
// stands the mode on that item. In the grouped arrangement it
// presents the groups themselves (issue #649): each group stands
// under its own heading with its member count, its members listed
// under it, and a tap on a member — or on the heading — opens
// that group.
function reviewBrowser(queue) {
  const groups = reviewKind === "group" ? groupQueue(queue, reviewGroupBy) : null;
  const jump = (r) => () => {
    if (reviewKind === "one") reviewCurrent = r.case;
    else {
      const g = groups.find((gr) => gr.rows.some((x) => x.case === r.case));
      if (g) reviewGroupOpen = g.key;
    }
    redraw();
  };
  const jumpBtn = (r) => h("button", { class: "smoke-review-jump" +
        (reviewKind === "one" && r.case === reviewCurrent ? " on" : ""),
        onclick: jump(r) },
      h("span", { class: "grow" }, r.label),
      r.skip ? h("span", { class: "small muted" }, "skipped") : null,
      knownResurfaced(r) ? h("span", { class: "small muted" }, "issue closed") : null,
      stateBadge(r));
  let kids;
  if (groups) {
    kids = [];
    for (const g of groups) {
      kids.push(h("button", { class: "smoke-review-browser-group",
          onclick: () => { reviewGroupOpen = g.key; redraw(); } },
        h("span", { class: "grow" }, g.label),
        h("span", { class: "small muted" },
          `${g.rows.length} case${g.rows.length === 1 ? "" : "s"}`)));
      kids.push(...g.rows.map(jumpBtn));
    }
  } else kids = queue.map(jumpBtn);
  return h("details", { class: "details smoke-review-browser" },
    h("summary", {}, `Browse the queue · ${queue.length} case${queue.length === 1 ? "" : "s"}`),
    h("div", { class: "smoke-review-jumps" }, kids));
}

// One case at a time: the streamlined judging surface (Vira's
// spec, issue #650). The standing case leads with what it was
// asked (issue #691) and its pictures, large — the given/made pair
// in the item view's standing arrangement — under one line carrying
// its name and verdict state, with the working controls immediately
// to hand: skip, mark reviewed, the wordless flag, and the
// flag/comment box standing open (the notes form, its history
// folded away). The known-issue block stands beside the controls,
// as it does in the record. The full record — the request in its
// fold, the VL review, the failing runs, the timing and settings,
// what the run does not prove — is present but folded away behind
// one fold, opened on demand; nothing beyond the judgement and
// the ask stands open. A verdict or a skip moves the mode to the
// next case (the handlers in smoke() advance reviewCurrent); a
// note left on the standing case is a verdict too (issue #693).
// The position line says where in the queue this one stands.
function reviewOne(queue, skipReasons, ui) {
  const row = queue.find((r) => r.case === reviewCurrent) || queue[0];
  reviewCurrent = row.case;
  const pos = queue.indexOf(row);
  const e = row.entry;
  const kids = [rowHead(row, ui)];
  const note = faceNote(row, skipReasons);
  if (note) kids.push(note);
  if (e) {
    const askNode = itemAsk(row, e);
    if (askNode) kids.push(askNode);
    kids.push(...pairKids(row, e, givenNodeFor(row, e)));
  }
  const acts = [];
  if (needsEyes(row) && row.case) {
    acts.push(h("button", { class: "btn ghost small-btn",
      onclick: () => ui.onSkip(row.case) }, "Skip for now"));
    acts.push(h("button", { class: "btn ghost small-btn",
      onclick: () => ui.onReview(row.case) }, "Mark reviewed"));
  }
  if (e && !row.flagged && row.case)
    acts.push(h("button", { class: "btn ghost small-btn",
      onclick: () => ui.onFlag(row.case) }, "Flag for a look"));
  if (acts.length) kids.push(h("div", { class: "row smoke-review-acts" }, acts));
  if (row.case && ((row.notes || []).length || e))
    kids.push(notesBlock(row, (answer) => ui.onNotes(row.case, answer),
      { judge: true, onNoteSaved: (info) => ui.onNoteSaved(row.case, info) }));
  const known = knownBlock(row, ui);
  if (known) kids.push(known);
  const rest = recordKids(row, skipReasons, ui, false, false, { surface: true });
  if (rest.length)
    kids.push(h("details", { class: "details smoke-review-record" },
      h("summary", {}, "The full record"), rest));
  return h("div", {},
    h("p", { class: "small muted smoke-review-progress" },
      `Case ${pos + 1} of ${queue.length}` +
      (row.skip ? " · skipped earlier — it sits at the back of the queue" : "")),
    h("div", { class: `card smoke-row smoke-review-item edge-${bucketTone(row)}`,
      "data-case": row.case || "" }, kids));
}

// The group's pictures, at a glance (issue #650): the given shown
// once where the members share it (the same agreement the
// comparison groups read — sharedInputsOf; where they do not
// share it, each member's own record carries its given, as it
// does there), and a grid of what the members made — one cell per
// member, its first kept picture, its name and its state — so the
// group's behaviour can be judged from the pictures before any
// record is opened. A member whose run kept no picture says so in
// its cell.
function reviewGroupPictures(g) {
  const kids = [];
  const { inputs } = sharedInputsOf(g.rows);
  if (inputs && itemRefs) kids.push(inputsBlock("What they were all given", inputs));
  const cells = g.rows.map((r) => {
    const e = r.entry;
    const arts = (e && e.artifacts) || [];
    const art = arts.find((a) => a.kind === "image") || arts[0] || null;
    return h("div", { class: "smoke-review-shot" },
      art ? artifactView(art)
        : h("p", { class: "small muted" }, "Nothing kept from its last run"),
      h("p", { class: "small smoke-review-shot-name" }, r.label),
      stateBadge(r));
  });
  if (cells.length) kids.push(h("div", { class: "smoke-review-grid" }, cells));
  return kids;
}

// One group in the grouped arrangement: its acts first — the same
// words left on every member at once (each member gets its own
// note in the store, naming this group, so the member's own record
// shows where the words came from), the whole group skipped to the
// back of the queue, or the whole group reviewed — then the
// group's pictures at a glance, then its members as plain rows
// (each with its own record behind its fold). The group stands
// open when it is the one being worked; the toggle keeps that
// memory in step with the reader. The ask stands with the group's
// given (issue #691): once, at the group, where every member was
// asked the same thing; on each member instead where they were not.
function reviewGroupCard(g, skipReasons, ui) {
  const n = g.rows.length;
  const sharedAsk = sharedAskOf(g.rows);
  const box = h("textarea", { class: "note-input", rows: "3",
    "data-field": `group-note-${g.key}`,
    placeholder: "What do these all show?" });
  const flag = h("input", { type: "checkbox", "data-field": `group-flag-${g.key}` });
  flag.checked = true;
  const issueBox = h("input", { type: "text", inputmode: "numeric",
    "data-field": `group-issue-${g.key}`, placeholder: "Issue number",
    "aria-label": "Issue number" });
  const issueTitle = h("input", { type: "text",
    "data-field": `group-issue-title-${g.key}`, placeholder: "Its title (optional)",
    "aria-label": "Issue title" });
  const det = h("details", { class: "card smoke-review-group",
      "data-group": `review:${g.key}`, open: g.key === reviewGroupOpen || undefined },
    h("summary", {}, `${g.label} · ${n} case${n === 1 ? "" : "s"}`),
    // The shared ask stands with the shared given, above the
    // pictures it is the standard for (issue #691).
    ...(sharedAsk ? [standingAsk("What they were all asked", sharedAsk)] : []),
    // The pictures lead (issue #650, audit #664): what the group
    // made is what is being judged, so the grid stands above the
    // group's acts, not below its comment form.
    ...reviewGroupPictures(g),
    h("div", { class: "smoke-review-group-actions" },
      h("label", { class: "field" }, h("span", {}, "Leave the same words on all of them"), box),
      h("label", { class: "check" }, flag, h("span", {}, h("b", {}, "Flag them all for a look"),
        h("small", { class: "help" },
          " Each case gets its own note in its record, naming this group."))),
      h("div", { class: "btn-row" },
        h("button", { class: "btn small-btn", onclick: () =>
          ui.onGroupApply(g, box.value.trim(), flag.checked, box) },
          `Leave it on all ${n}`),
        h("button", { class: "btn ghost small-btn", onclick: () => ui.onGroupSkip(g) },
          "Skip the group"),
        h("button", { class: "btn ghost small-btn", onclick: () => ui.onGroupReview(g) },
          "Mark the group reviewed")),
      h("div", { class: "smoke-review-group-known" },
        h("span", { class: "small" }, h("b", {}, "Known issue"),
          " — the group's problem is already filed: attach its issue to every member, then park them all."),
        h("div", { class: "smoke-known-form" }, issueBox, issueTitle,
          h("button", { class: "btn small-btn", onclick: () =>
            ui.onGroupKnownAttach(g, issueBox.value, issueTitle.value, issueBox) },
            `Attach to all ${n}`)),
        h("div", { class: "btn-row" },
          h("button", { class: "btn ghost small-btn", onclick: () => ui.onGroupKnownPark(g) },
            "Park the group as known issues")))),
    h("div", { class: "list" }, g.rows.map((r) =>
      caseRow(r, skipReasons, ui, { standAsk: !sharedAsk }))));
  det.addEventListener("toggle", () => { if (det.open) reviewGroupOpen = g.key; });
  return det;
}

function reviewGroups(queue, skipReasons, ui) {
  const groups = groupQueue(queue, reviewGroupBy);
  groupOrderKeys = groups.map((g) => g.key);
  if (!groups.some((g) => g.key === reviewGroupOpen))
    reviewGroupOpen = groups[0].key;
  return h("div", { class: "list" },
    groups.map((g) => reviewGroupCard(g, skipReasons, ui)));
}

// ---- the browse view: everything else, as its own view (issue #584) ----------------
// The landing is the review view; this is the other body, and it
// stands only while a category selection stands in the header's
// fields. It works as a browser for whatever that selection selects
// — the same rows, through the same predicates (selectionMatches) —
// grouped by method type: the workflow kinds in the studio's one
// kind order, then Studio actions, Territory cases and Op cases,
// the same method grouping the review mode's By method arrangement
// reads (methodOf). Glance-first: a method group is one fold whose
// summary carries its counts; inside it, a case is its face (name,
// verdict badges, last run) with its first kept output where a
// comparison grid stands — everything beyond the glance is the
// case's full record, behind its fold, on demand. The view names
// itself and its selection in its head, so arriving here reads as
// arriving somewhere, not as the landing changing shape.
function browseHead(rows) {
  const sel = getSelection();
  const words = CATEGORIES.filter((cat) => sel && sel.has(cat.key)).map((cat) => cat.word);
  const shown = rows.filter(selectionMatches).length;
  const matched = rows.filter(browseMatches).length;
  return h("div", { class: "card smoke-browse-head" },
    h("div", { class: "row between" },
      h("b", {}, "Browse"),
      h("button", { class: "btn ghost small-btn",
        onclick: () => { clearSelection(); redraw(); } }, "Review queue")),
    h("p", { class: "small muted" },
      `${words.join(" · ")} — ${shown} of ${rows.length} case${rows.length === 1 ? "" : "s"}, ` +
      "grouped by method. Open a case's record for the whole of its run."),
    h("div", { class: "smoke-find" },
      h("label", { class: "field" }, h("span", {}, "Find in the list"),
        h("input", { type: "text", "data-field": "smoke-find", value: browseQuery,
          placeholder: "Case name or model",
          oninput: (ev) => { browseQuery = ev.target.value; redraw(); } })),
      h("span", { class: "small muted smoke-find-count" }, `${matched} of ${shown}`),
      h("button", { class: "btn", disabled: browseQuery ? undefined : true,
        onclick: () => { browseQuery = ""; redraw(); } }, "Clear")));
}

function browseBody(d, ui) {
  const byKind = new Map();
  for (const row of d.workflows) {
    const k = kindOf(row);
    if (!byKind.has(k)) byKind.set(k, []);
    byKind.get(k).push(row);
  }
  const kinds = [...KIND_ORDER.filter((k) => byKind.has(k)),
    ...[...byKind.keys()].filter((k) => !KIND_ORDER.includes(k)).sort()];
  const cats = [browseHead(allRows(d))];
  // Glance-first (issue #584: "make it easy to quickly look over
  // everything at a glance"): when the reader has asked for one
  // set — a single category, the passed set above all (issue
  // #655) — or is hunting with the find, the method folds stand
  // open on what she asked for; a many-category catalogue keeps
  // its folds shut past the first, so the page stays a page of
  // headings she can scan. The reader's own fold choices ride
  // through redraws as always (live.preserve).
  const sel = getSelection();
  const openAll = !!browseQuery.trim() || (sel && sel.size === 1);
  let opened = false;
  const foldOpen = () => openAll || !opened;
  for (const k of kinds) {
    const cat = category(`kind:${k || "other"}`, KIND_WORDS[k] || "Other workflows",
      byKind.get(k), d.skip_reasons || {}, foldOpen(), ui);
    if (cat) { cats.push(cat); opened = true; }
  }
  if (d.actions.length) {
    const cat = category("actions", "Studio actions", d.actions, d.skip_reasons || {}, foldOpen(), ui);
    if (cat) { cats.push(cat); opened = true; }
  }
  if ((d.territory || []).length) {
    const cat = category("territory", "Territory cases", d.territory, d.skip_reasons || {}, foldOpen(), ui);
    if (cat) { cats.push(cat); opened = true; }
  }
  if ((d.ops || []).length) {
    const cat = category("ops", "Op cases", d.ops, d.skip_reasons || {}, foldOpen(), ui);
    if (cat) { cats.push(cat); opened = true; }
  }
  if (cats.length === 1)
    cats.push(h("div", { class: "card" },
      h("p", { class: "small muted" }, browseQuery.trim()
        ? "No cases match that search."
        : "No cases match this filter.")));
  return cats;
}

function smokePage(d, ui) {
  const rows = allRows(d);
  const c = smokeCounts(rows);
  return h("div", {},
    h("div", { class: "card smoke-top" },
      statusLine(d, rows, c),
      h("p", { class: "t-display smoke-verdict" }, verdictLine(d, c)),
      codeLine(d),
      barToggle(c),
      fieldsBlock(d, rows, c)),
    blockedNotice(d, rows, c),
    unknownSectionsNotice(d),
    ...(getSelection() === null
      ? [queueBody(rows, d.skip_reasons || {}, ui)]
      : browseBody(d, ui)));
}

export async function smoke() {
  const holder = h("div");
  // The page works from the payload it holds (smokeData, above): a
  // re-render from the held rows, with the reader's place carried
  // across it by the live machinery, exactly like a beat's redraw —
  // but with no read standing between the tap and the response
  // (issue #647: every tap used to refetch the whole payload and
  // rebuild the whole page, seconds a tap on a phone).
  const renderLocal = async () => {
    if (!smokeData) return;
    await live.preserve(holder, async () => holder.replaceChildren(smokePage(smokeData, ui)));
  };
  const heldRow = (caseId) => (smokeData
    ? allRows(smokeData).find((r) => r.case === caseId) : null);
  // The acts below post a record and apply the record the post
  // returns to the held rows — the post's answer is the store's own
  // words for what now stands, so the re-render shows exactly what a
  // refetch would, without the refetch. Anything another process
  // changes (the watcher running a case) still lands on the live
  // beat, which replaces the held payload whole.
  //
  // A note write returns the case's notes as they now stand; the
  // held row takes them, and its flagged count is recounted the
  // coverage layer's way — flagged and not yet addressed. The
  // write's answer also carries the coverage layer's accounting
  // for the row — its person verdict and flag (issue #2005),
  // recomputed by the server from the store the write landed in —
  // and the held row takes those too, so the re-render shows
  // exactly what a refetch would. An answer without the accounting
  // (an older server) leaves the held fields standing until the
  // next live beat.
  const applyNotes = (caseId, answer) => {
    const row = heldRow(caseId);
    if (!row || !answer || !answer.notes) return;
    row.notes = answer.notes;
    row.flagged = answer.notes.filter((n) => n.flagged && !n.resolution).length;
    if ("person_fail" in answer) row.person_fail = answer.person_fail;
    if ("person_flag" in answer) row.person_flag = answer.person_flag;
  };
  // A review settles the case's queue position: the store clears
  // any skip it was carrying (notes.record_review), so the held row
  // drops its skip with the review applied.
  const applyReview = (caseId, record) => {
    const row = heldRow(caseId);
    if (!row) return;
    row.review = record;
    row.skip = null;
  };
  const applySkip = (caseId, record) => {
    const row = heldRow(caseId);
    if (row) row.skip = record;
  };
  // A known-issue write returns the stored record; the page's shape
  // of it also carries each attached issue's state, read in where
  // the payload is built. The held row keeps the states it already
  // read for the issues that stay attached, reads a newly attached
  // issue's state as unknown until the next beat reads it in, and
  // recomputes the resurfaced flag the payload's way: parked, with
  // an attached issue read as closed.
  const applyKnown = (caseId, record) => {
    const row = heldRow(caseId);
    if (!row) return;
    if (!record) { row.known = null; return; }
    const before = new Map(((row.known || {}).issues || []).map((i) => [i.number, i.state]));
    const issues = (record.issues || []).map((i) => ({ ...i,
      state: before.has(i.number) ? before.get(i.number) : null }));
    row.known = { ...record, issues,
      resurfaced: !!record.parked && issues.some((i) => i.state === "closed") };
  };
  // Flagging from the row's face is the one tap itself (§7.11): it
  // posts a wordless flagged note about the run that is showing, and
  // the case's head and notes redraw with the flag standing on them.
  // Words are added after, from that note's Edit in the record.
  const flagCase = async (caseId) => {
    await ensureName();
    const res = await post("/smoke/notes", { case: caseId, text: "", flagged: true });
    if (!res.ok) return showError(res);
    toast("Flagged for a look");
    applyNotes(caseId, res.data);
    updateCase(caseId);
  };
  // A note save (or edit, or removal) rewrites only its own case — the
  // heading and the notes block — from the write's answer, applied to
  // the held row. It used to redraw the whole page: the
  // rebuild destroyed the control that had focus (focus fell to the
  // page body) and, together with the toast's room-making, the page
  // leapt. Now nothing outside the case is touched, the scroll never
  // moves, and focus lands back in the case's new note box — the
  // same place it was. The header counts catch up on the next live
  // beat, like everything else.
  const updateCase = (caseId, freshAnswer) => {
    if (freshAnswer) applyNotes(caseId, freshAnswer);
    const fresh = heldRow(caseId);
    const rowEl = holder.querySelector(`[data-case="${caseId}"]`);
    if (!fresh || !rowEl) return;
    const hadFocus = rowEl.contains(document.activeElement);
    // The review node's standing item carries its own head and its
    // own split notes block (issues #650, #693): rebuilding either
    // in a plain row's shape would stack the row's acts beside the
    // surface's and drop the note-is-the-review hook, so the item
    // is rebuilt as the item it is.
    const inReview = rowEl.classList.contains("smoke-review-item");
    const head = rowEl.querySelector(":scope > .smoke-head");
    if (head) head.replaceWith(rowHead(fresh, ui,
      rowEl.classList.contains("compare-cell") || inReview ? {} : { meta: true }));
    const notesEl = rowEl.querySelector(".smoke-notes");
    if (notesEl) notesEl.replaceWith(inReview
      ? notesBlock(fresh, (answer) => updateCase(caseId, answer),
          { judge: true, onNoteSaved: (info) => noteSavedInReview(caseId, info) })
      : notesBlock(fresh, (answer) => updateCase(caseId, answer)));
    if (hadFocus) {
      const box = rowEl.querySelector(".smoke-notes textarea");
      if (box) box.focus({ preventScroll: true });
    }
  };
  // The queue's acts move a case between bands (Skip reorders it,
  // Mark reviewed moves it to the Reviewed pool), so they redraw the
  // whole page from the held rows — the reader's place is carried
  // across it like any other update. Inside the review mode
  // (issue #582), the same acts advance the one-at-a-time stand to
  // the next case in the queue order as it stood — the case that
  // followed the one just worked, or the queue's new head when that
  // case was the last unworked one. The queue is recomputed from the
  // held rows with the acted case's returned record already applied.
  const advanceLocal = (actedCase) => {
    if (!smokeData) return;
    const queue = reviewQueue(allRows(smokeData));
    const old = queueOrderIds;
    const next = old.slice(old.indexOf(actedCase) + 1)
      .find((id) => queue.some((r) => r.case === id));
    reviewCurrent = next || (queue[0] || {}).case || null;
    renderLocal();
  };
  // The grouped arrangement's advance (issue #687), the counterpart
  // of advanceLocal: a group act completes the group being worked —
  // the same words left on all of it, the whole group skipped,
  // reviewed or parked — so the stand moves to the next group: the
  // one that followed the acted group in the group order as it
  // stood, or the queue's new head when it was the last. The
  // re-render alone cannot present that group: the live machinery
  // carries the reader's place across the rebuild — every fold back
  // to the state it stood in before the act (the next group shut)
  // and the scroll back to where it was — so a card the render
  // opened is shut again and wherever it stands is wherever the
  // page happened to be. After the render, then, the acted group's
  // card is shut and the next group's card is opened and brought
  // into view, by name: the next group presents itself, ready to
  // work, whichever of the acts was taken.
  const advanceGroupLocal = async (actedKey) => {
    if (!smokeData) return;
    const groups = groupQueue(reviewQueue(allRows(smokeData)), reviewGroupBy);
    const old = groupOrderKeys;
    const next = old.slice(old.indexOf(actedKey) + 1)
      .find((key) => groups.some((g) => g.key === key));
    reviewGroupOpen = next || (groups[0] || {}).key || null;
    await renderLocal();
    if (!reviewGroupOpen) return;
    if (actedKey && actedKey !== reviewGroupOpen) {
      const acted = holder.querySelector(
        `details.smoke-review-group[data-group="review:${actedKey}"]`);
      if (acted) acted.open = false;
    }
    const el = holder.querySelector(
      `details.smoke-review-group[data-group="review:${reviewGroupOpen}"]`);
    if (!el) return;
    el.open = true;
    el.scrollIntoView({ block: "start" });
  };
  const skipCase = async (caseId) => {
    const res = await post("/smoke/skip", { case: caseId });
    if (!res.ok) return showError(res);
    applySkip(caseId, res.data.skip);
    toast("Skipped — moved to the back of the queue");
    if (reviewKind === "one") advanceLocal(caseId);
    else renderLocal();
  };
  const reviewCase = async (caseId) => {
    const res = await post("/smoke/review", { case: caseId });
    if (!res.ok) return showError(res);
    applyReview(caseId, res.data.review);
    toast("Marked reviewed");
    if (reviewKind === "one") advanceLocal(caseId);
    else renderLocal();
  };
  // A note left on the review node's standing case is its review
  // (issue #693, Vira's direction): she has looked at it, judged
  // it and written down what she saw, so requiring a separate Mark
  // reviewed tap afterwards is one more tap gate. Words make the
  // note; a flag alone is not a verdict — flagging says "needs
  // another look", so a flag-only save (the Flag for a look act,
  // or the form's flag ticked with no words) leaves the case
  // standing exactly as it was.
  const noteSavedInReview = async (caseId, info) => {
    if (!info.text) return;
    const res = await post("/smoke/review", { case: caseId });
    if (!res.ok) return showError(res);
    applyReview(caseId, res.data.review);
    toast("Note saved — marked reviewed");
    if (reviewKind === "one") advanceLocal(caseId);
    else renderLocal();
  };
  // The review mode's group acts (issue #582): the one per-case
  // endpoints, landed on every member in turn — no group state of
  // their own. A group comment writes one note per case, its words
  // naming the group, so each member's own record carries the note
  // and where it came from; a flag-only leave writes a wordless flag
  // on each member — a flag is an act, not words (issue #693), and
  // a label the act writes on itself would read as the person's
  // words, which on a passed member would stand as her verdict
  // (issue #849) when all she did was flag the group. A group skip
  // stamps each member's skip in turn (the queue order does the
  // rest); a group review records each member's review.
  const groupApply = async (g, text, flagged, box) => {
    if (!text && !flagged) { box.focus(); return toast("Write the words, or tick the flag."); }
    await ensureName();
    const noteText = text
      ? `${text} (Left for the whole group: ${g.label}.)`
      : "";
    for (const r of g.rows) {
      const res = await post("/smoke/notes", { case: r.case, text: noteText, flagged });
      if (!res.ok) return showError(res);
      applyNotes(r.case, res.data);
    }
    box.value = "";
    // Words on the group are a note on every member, and a note
    // is the review (issue #693): the members are reviewed as the
    // group act lands. A flag-only leave — no words — is not a
    // verdict, and the members stay standing.
    if (text) {
      for (const r of g.rows) {
        const res = await post("/smoke/review", { case: r.case });
        if (!res.ok) return showError(res);
        applyReview(r.case, res.data.review);
      }
      toast(`Left on all ${g.rows.length} cases — marked reviewed`);
    } else {
      toast(`Left on all ${g.rows.length} cases`);
    }
    await advanceGroupLocal(g.key);
  };
  const groupSkip = async (g) => {
    for (const r of g.rows) {
      const res = await post("/smoke/skip", { case: r.case });
      if (!res.ok) return showError(res);
      applySkip(r.case, res.data.skip);
    }
    toast("Skipped the group — moved to the back of the queue");
    await advanceGroupLocal(g.key);
  };
  const groupReview = async (g) => {
    for (const r of g.rows) {
      const res = await post("/smoke/review", { case: r.case });
      if (!res.ok) return showError(res);
      applyReview(r.case, res.data.review);
    }
    toast("Marked the group reviewed");
    await advanceGroupLocal(g.key);
  };
  // The known-issue acts (issue #622): attach and park, per case and
  // per group — the group forms land as per-case records through the
  // same endpoints, like the other group acts. Parking the case
  // standing in the one-at-a-time arrangement advances the mode, as
  // a verdict does: the parked case has left the queue.
  const issueNumber = (text, box) => {
    const digits = String(text || "").trim().replace(/^#/, "");
    if (!/^\d+$/.test(digits) || parseInt(digits, 10) <= 0) {
      box.focus();
      toast("Give the issue's number.");
      return null;
    }
    return parseInt(digits, 10);
  };
  const knownAttach = async (caseId, numberText, titleText, box) => {
    const number = issueNumber(numberText, box);
    if (number === null) return;
    await ensureName();
    const res = await post("/smoke/known/attach",
      { case: caseId, number, title: (titleText || "").trim() || undefined });
    if (!res.ok) return showError(res);
    applyKnown(caseId, res.data.known);
    toast(`Issue #${number} attached`);
    renderLocal();
  };
  const knownDetach = async (caseId, number) => {
    const res = await post("/smoke/known/detach", { case: caseId, number });
    if (!res.ok) return showError(res);
    applyKnown(caseId, res.data.known);
    toast(`Issue #${number} detached`);
    renderLocal();
  };
  const knownPark = async (caseId) => {
    await ensureName();
    const res = await post("/smoke/known/park", { case: caseId });
    if (!res.ok) return showError(res);
    applyKnown(caseId, res.data.known);
    toast("Parked as a known issue — out of the queue");
    if (reviewKind === "one") advanceLocal(caseId);
    else renderLocal();
  };
  const knownUnpark = async (caseId) => {
    const res = await post("/smoke/known/unpark", { case: caseId });
    if (!res.ok) return showError(res);
    applyKnown(caseId, res.data.known);
    toast("Back in the review queue");
    renderLocal();
  };
  const groupKnownAttach = async (g, numberText, titleText, box) => {
    const number = issueNumber(numberText, box);
    if (number === null) return;
    await ensureName();
    for (const r of g.rows) {
      const res = await post("/smoke/known/attach",
        { case: r.case, number, title: (titleText || "").trim() || undefined });
      if (!res.ok) return showError(res);
      applyKnown(r.case, res.data.known);
    }
    toast(`Issue #${number} attached to all ${g.rows.length} cases`);
    renderLocal();
  };
  const groupKnownPark = async (g) => {
    await ensureName();
    for (const r of g.rows) {
      const res = await post("/smoke/known/park", { case: r.case });
      if (!res.ok) return showError(res);
      applyKnown(r.case, res.data.known);
    }
    toast("Parked the group as known issues — out of the queue");
    await advanceGroupLocal(g.key);
  };
  const ui = { onNotes: updateCase, onNoteSaved: noteSavedInReview, onFlag: flagCase, onSkip: skipCase, onReview: reviewCase,
    onGroupApply: groupApply, onGroupSkip: groupSkip, onGroupReview: groupReview,
    onKnownAttach: knownAttach, onKnownDetach: knownDetach, onKnownPark: knownPark,
    onKnownUnpark: knownUnpark, onGroupKnownAttach: groupKnownAttach,
    onGroupKnownPark: groupKnownPark };
  // The live beat: the watcher writes results from another process, so the
  // page re-reads them while it sits open — this is the one path that
  // fetches, and it replaces the held payload whole. A failed read keeps
  // the page as it is (the next beat tries again), and the redraw carries
  // the reader's place — open folds, focus, the scroll and any half-typed
  // note stay put (live.js); a draft never holds the beat back. The
  // page's own taps never travel this path: they render from the held
  // payload (renderLocal above), so a tap's response is the re-render
  // and nothing else (issue #647).
  const liveRefresh = async () => {
    const res = await get("/smoke");
    if (!res.ok) return;
    smokeData = res.data;
    setMachineAuthors(smokeData.machine_authors);
    await live.preserve(holder, async () => holder.replaceChildren(smokePage(smokeData, ui)));
  };
  smokeRedraw = renderLocal;
  const res = await get("/smoke");
  if (!res.ok) return { title: "Smoke", node: errorBox(res.data), tab: "smoke", back: "#/" };
  smokeData = res.data;
  // The machine note authors' names ride the payload (issue
  // #2300): the bucketing and the record read them from where each
  // fetch lands them, so a rename on the backend alone changes
  // what the page treats as a machine author.
  setMachineAuthors(smokeData.machine_authors);
  holder.append(smokePage(smokeData, ui));
  return { title: "Smoke", node: holder, tab: "smoke", back: "#/", refresh: liveRefresh, refreshSeconds: 4 };
}
