// The big picture screen, the Adjust panel and the action form, all inside one step.
import { fileUrl, get, post } from "./api.js";
import { viewer } from "./glb.js";
import * as jobs from "./jobs.js";
import { app, command, go } from "./state.js";
import { choose, closeSheet, errorBox, h, haptic, openSheet, showError, toast, when } from "./ui.js";
import { checkCard } from "./views_subject.js";
import { checkerMissSheet } from "./views_feedback.js";
import { adjustControl, buildForm } from "./form.js";
import { missingMessage } from "./form_plan.js";
import {
  actionLabel, gateText, guarded, human, loadSubject, MAP_WORD, notReady, PICTURE_STATE, VIEW_WORD,
} from "./subject_ui.js";
import { badge } from "./states.js";

const refresh = () => window.dispatchEvent(new HashChangeEvent("hashchange"));
const picHref = (sid, step, path) => (step ? `#/s/${sid}/step/${step}/pic?path=${encodeURIComponent(path)}` : `#/s/${sid}/pic?path=${encodeURIComponent(path)}`);

// ---- big picture -------------------------------------------------------------------
// Judging is a queue (§7.5): the step's waiting pictures in the order the
// payload lists them. The session's place in it — and the verdicts given
// on the way — survive re-renders (a job finishing elsewhere refreshes
// the screen); after a reload the queue is simply what still waits.
const queues = new Map();

function queueFor(sid, stepId, pics, pic) {
  if (!pic || pic.state !== "pending") return null;
  const key = `${sid}|${stepId || ""}`;
  let q = queues.get(key);
  if (!q || !q.list.includes(pic.path)) {
    q = { list: pics.filter((x) => x.state === "pending").map((x) => x.path), verdicts: new Map() };
    queues.set(key, q);
  }
  return q;
}

// Words chosen for one run only (§7.4): when the Adjust sheet's scope is
// "For this run only", the words are stashed here instead of being saved
// to the step. The pre-flight card shows them as the run's words, and
// starting the run sends them as the job's own prompt/negative — the
// driver prefers them over the step's saved words for that run alone,
// and the step's words are never written. Keyed by subject and step.
const runWords = new Map();
const runWordsKey = (sid, stepId) => `${sid}|${stepId}`;

// What a picture is, in one word or two: the side it shows, the panel or
// map it is, the kind of thing it is.
export const picKindWord = (pic) => pic.kind === "mesh" ? "3D model"
  : pic.kind === "sound" ? "Sound"
  : pic.kind === "video" ? "Video"
  : pic.clip ? human(pic.clip)
  : pic.panel ? (pic.layer ? `${pic.panel} · ${pic.layer}` : pic.panel)
  : pic.view_for ? human(pic.view_for)
  : pic.map ? (MAP_WORD[pic.map] || pic.map)
  : pic.view ? (VIEW_WORD[pic.view] || pic.view)
  : pic.kind === "clip" ? "Animation" : "Picture";

// Provenance in plain words, one line (§7.5): who made it, with which
// words, when. Segments a picture cannot support are left out — no state
// of this line renders a path or a raw record.
function provenanceLine(pic, data) {
  const parts = [pic.cmd ? `Made by ${actionLabel(pic.cmd)}` : "Brought in"];
  const spec = pic.cmd ? command(pic.cmd) : null;
  if (spec && spec.prompt) {
    const ov = (data.overrides || {})[pic.step] || {};
    parts.push(pic.words === "run" ? "words: adjusted for this run"
      : ov.prompt || ov.negative ? "words: adjusted for this step" : "words: the step's standard words");
  }
  if (when(pic.mtime)) parts.push(when(pic.mtime));
  return parts.join(" · ");
}

// The provenance line, expandable: the exact words when the picture
// carries them, the settings that were used, rendered as words, and the
// way to change the words for what comes next.
function provenance(pic, data, sid, stepId, open) {
  const body = [];
  if (pic.prompt) body.push(h("p", { class: "small muted" }, "The words it was made with"), h("p", { class: "small" }, pic.prompt));
  if (pic.negative) body.push(h("p", { class: "small muted" }, "And what to avoid"), h("p", { class: "small" }, pic.negative));
  if (pic.ingested) body.push(h("p", { class: "small" }, pic.ingested.frame != null
    ? `Brought in from a sheet of pictures (frame ${pic.ingested.frame + 1} of the ${pic.ingested.grid[0]}×${pic.ingested.grid[1]} grid).`
    : "Brought in from a picture made elsewhere."));
  const labels = Object.fromEntries((app.info.adjust_fields || []).map((f) => [f.name, f.label]));
  if (pic.seed != null) body.push(h("p", { class: "small" }, h("b", {}, "Variation number: "), String(pic.seed)));
  if (pic.settings && Object.keys(pic.settings).length) {
    body.push(h("p", { class: "small muted" }, "Settings used"),
      h("ul", { class: "small" }, Object.entries(pic.settings).map(([k, v]) => h("li", {}, h("b", {}, `${labels[k] || human(k)}: `), String(v)))));
  }
  if (pic.job) body.push(h("p", { class: "small" }, h("a", { href: `#/job/${pic.job}` }, "See the run that made it")));
  const spec = pic.cmd ? command(pic.cmd) : null;
  if (stepId && open && spec && spec.prompt) {
    body.push(h("button", { class: "btn ghost", onclick: () => adjustSheet({ sid, stepId }) }, "Change the words"));
  }
  if (!body.length) return h("p", { class: "small muted prov-line" }, provenanceLine(pic, data));
  return h("details", { class: "prov" }, h("summary", { class: "prov-line" }, provenanceLine(pic, data)), h("div", { class: "prov-body" }, body));
}

export async function picture({ params, query }) {
  const [sid, stepId] = params;
  const path = query.path || "";
  const res = await loadSubject(sid);
  if (!res.ok) return { title: "Not found", node: errorBox(res.data), back: "#/" };
  const data = res.data;
  const { subject: doc, stills, steps, reviews } = data;
  const pics = stills.filter((s) => (stepId ? s.step === stepId : !s.step));
  const idx = pics.findIndex((s) => s.path === path);
  const pic = pics[idx];
  const back = stepId ? `#/s/${sid}/step/${stepId}` : `#/s/${sid}`;
  if (!pic) return { title: doc.name, node: errorBox({ error: "That picture is not here any more." }), back };
  const s = steps.find((x) => x.id === stepId);
  const open = s ? s.available && s.status !== "done" : true;
  const queue = queueFor(sid, stepId, pics, pic);
  // Which side a picture shows matters only where front and side pictures feed a 3D model (that step and the ones before it).
  const meshAt = steps.findIndex((x) => x.actions.some((a) => ["body", "smooth", "mesh"].includes(a)));
  const asksView = pic.kind === "still" && meshAt >= 0 && (!s || steps.indexOf(s) <= meshAt);
  let view = pic.view || "";
  const viewSeg = h("div", { class: "seg" });
  const drawView = () => viewSeg.replaceChildren(...["front", "side", "back", "other"].map((v) => h("button", { class: v === view ? "on" : "", disabled: !open, onclick: () => { view = v; drawView(); } }, VIEW_WORD[v])));
  drawView();
  // The side is the pipeline's claim (§7.5): a picture that carries one
  // states it in its identity line, and correction hides behind "Wrong
  // side?" — absent from the judgement path. Only a picture with no side
  // claimed, on a step that needs one, is asked outright.
  const viewBlock = !asksView ? null
    : pic.view ? h("div", {}, h("button", { class: "btn ghost small-btn", onclick: (e) => {
        const wrap = e.currentTarget.nextElementSibling;
        wrap.hidden = !wrap.hidden;
      } }, "Wrong side?"), h("div", { hidden: true }, viewSeg))
    : h("div", {}, h("p", { class: "small muted" }, "Which side does it show?"), viewSeg);
  const root = h("div", { class: "pic-screen" });
  const showDone = () => {
    queues.delete(`${sid}|${stepId || ""}`);
    root.replaceChildren(h("div", { class: "done-view" },
      h("div", { class: "t-display" }, "Done"),
      h("p", { class: "muted" }, s ? `All the ${s.media_word || "pictures"} on ${s.label} have your verdict.` : "Nothing left waiting for your OK."),
      h("a", { class: "btn primary full", href: back }, `Back to ${s ? s.label : doc.name}`)));
  };
  const setState = async (state) => {
    if (state === "approved" && asksView && !view) return toast("First say which side this picture shows.");
    const body = { path, state };
    if (asksView && view) body.view = view;
    const r = await post(`/subjects/${sid}/stills`, body);
    if (!r.ok) return showError(r);
    haptic(); toast({ approved: "Approved", rejected: "Rejected", hidden: "Hidden" }[state] || "Undone");
    if (queue) {
      if (state === "pending") { queue.verdicts.delete(path); return refresh(); } // an undo stays on the picture
      queue.verdicts.set(path, state);
      const nextPath = queue.list.find((p) => p !== path && !queue.verdicts.has(p));
      if (!nextPath) return showDone();
      return go(picHref(sid, stepId, nextPath));
    }
    go(back);
  };
  const statsLine = h("span", {}, "");
  const media = pic.kind === "mesh" ? viewer(fileUrl(pic.path, pic.mtime), (t) => { statsLine.textContent = t; })
    : pic.kind === "sound" ? h("audio", { controls: true, src: fileUrl(pic.path, pic.mtime), style: { width: "100%" } })
    : pic.kind === "video" ? h("video", { controls: true, src: fileUrl(pic.path, pic.mtime), style: { width: "100%" } })
    : h("img", { class: "big-img", src: fileUrl(pic.path, pic.mtime), alt: pic.kind === "clip" ? "animation" : "picture" });
  const mediaWrap = h("div", { class: "media-wrap", style: { margin: "8px 0" } }, media);
  const ref = (doc.studio || {}).reference || {};
  const refImg = (ref.ingest && ref.ingest.image) || ref.path;
  const checks = reviews.filter((r) => r.image === pic.path);
  // Pictures not on a step yet: put them on one.
  const homes = steps.filter((x) => (x.kind === "pictures" || (pic.kind === "sound" && x.actions.includes("sound"))) && x.available && x.status !== "done");
  const place = h("select", {}, h("option", { value: "" }, "Pick a step"), homes.map((x) => h("option", { value: x.id }, x.label)));
  const pos = queue ? queue.list.indexOf(path) + 1 : 0;
  const after = queue ? queue.list.filter((p) => p !== path && !queue.verdicts.has(p)).length : 0;
  const queueList = queue ? h("div", { class: "card queue-card" }, h("b", {}, "Waiting for your OK"),
    h("div", { class: "queue-list" }, queue.list.map((p) => {
      const q = pics.find((x) => x.path === p) || { path: p };
      const verdict = queue.verdicts.get(p);
      return h("a", { class: "q-row" + (p === path ? " on" : "") + (verdict ? " " + verdict : ""), href: picHref(sid, stepId, p) },
        q.kind === "mesh" ? h("span", { class: "glbmark step-thumb" }, "3D")
          : q.kind === "sound" ? h("span", { class: "glbmark step-thumb" }, "♪")
          : h("img", { class: "step-thumb", src: fileUrl(q.path, q.mtime), alt: "", loading: "lazy" }),
        h("span", { class: "grow" }, picKindWord(q)),
        verdict ? h("span", { class: "small muted" }, verdict === "approved" ? "Approved" : "Rejected") : null);
    }))) : null;
  root.append(
    h("div", { class: "row between" },
      h("div", { class: "t-title" }, when(pic.mtime) ? `${picKindWord(pic)} — made ${when(pic.mtime)}` : picKindWord(pic)),
      badge(pic.state, PICTURE_STATE[pic.state])),
    queue ? h("p", { class: "small muted queue-pos" }, `${pos} of ${queue.list.length}${after ? ` · ${after} more after this` : " · the last one"}`) : null,
    h("div", { class: "pic-layout" },
      h("div", { class: "pic-main" }, mediaWrap,
        // The judging core (§7.5): one thumb row under the picture — on
        // desktop the same row reads as a key row of full buttons.
        stepId && open ? [
          h("div", { class: "btn-row" },
            h("button", { class: "btn good", onclick: () => setState("approved") }, "Approve"),
            h("button", { class: "btn bad", onclick: () => setState("rejected") }, "Reject"),
            h("button", { class: "btn primary", onclick: () => regenerate(sid, stepId, pic) }, "Regenerate")),
          pic.kind === "still" ? h("button", { class: "btn ghost full", onclick: () => checkerMissSheet({
            sid, stepId, image: pic.path,
            checks: checks.flatMap((r) => r.checks || []),
            clauses: Object.assign({}, ...checks.map((r) => r.clauses || {})),
          }) }, "The checker missed this") : null,
          pic.state === "rejected" ? h("button", { class: "btn full", onclick: () => setState("hidden") }, "Hide it") : null,
          pic.state !== "pending" ? h("button", { class: "btn ghost full", onclick: () => setState("pending") }, pic.state === "hidden" ? "Show it again" : "Undo") : null] : null,
        provenance(pic, data, sid, stepId, open),
        viewBlock,
        pic.kind === "mesh" ? h("p", { class: "small" }, h("b", {}, "Model: "), statsLine) : null,
        refImg && pic.kind === "still" ? h("details", { class: "card" }, h("summary", {}, "Compare with the reference"), h("div", { class: "compare" }, h("img", { src: fileUrl(pic.path, pic.mtime) }), h("img", { src: fileUrl(refImg) }))) : null),
      h("div", { class: "pic-rail" },
        queueList,
        !stepId ? h("div", { class: "card" }, h("b", {}, "Put this on a step"), place,
          h("button", { class: "btn primary full", style: { marginTop: "8px" }, onclick: async () => {
            if (!place.value) return toast("Pick a step");
            const r = await post(`/subjects/${sid}/stills`, { path, state: pic.state, step: place.value });
            if (!r.ok) return showError(r);
            toast("Moved"); go(picHref(sid, place.value, path));
          } }, "Move it")) : null,
        stepId && !open ? h("div", { class: "note-box small" }, s.status === "done" ? "This step is approved. Reopen it to change its pictures." : `Finish ${s.blocked_by_label} first.`) : null,
        // The checker's verdict is part of the decision: it rides in the
        // rail beside the picture, not at the bottom of the scroll.
        checks.length ? h("div", { class: "card" }, h("b", {}, "Check results"), checks.map(checkCard)) : null)));
  return { title: s ? `${doc.name}: ${s.label}` : doc.name, node: root, back, tab: "home" };
}

async function regenerate(sid, stepId, pic) {
  const how = await choose("Regenerate", "Make a new version with the same settings, or adjust them first.", [
    { label: "Same settings", value: "same", cls: "primary" }, { label: "Adjust first", value: "adjust" }]);
  if (!how) return;
  const step = (await loadSubject(sid)).data.steps.find((x) => x.id === stepId) || { actions: [] };
  const cmd = pic.cmd && command(pic.cmd) ? pic.cmd : pic.kind === "mesh" ? "body" : ["generate", "variant", "tile", "tune"].find((c) => step.actions.includes(c)) || "tune";
  if (how === "adjust") return adjustSheet({ sid, stepId, then: cmd, from: pic.path });
  if (pic.cmd && pic.args) {
    const job = await jobs.start(cmd, sid, pic.args, { step: stepId });
    if (job) go(`#/job/${job.id}`);
  } else go(`#/s/${sid}/step/${stepId}/do/${cmd}?from=${encodeURIComponent(pic.path)}`);
}

// ---- adjust ------------------------------------------------------------------------
// The words-and-settings panel (§7.6): not a screen — a sheet (§6),
// summoned wherever words matter (the step page, the pre-flight card, a
// picture's provenance line, Regenerate's "Adjust first"). One save model
// with the rest of the loop: it saves as she types, the standing line
// reads "Saved", and the what-changed summary is the receipt. No Save
// button. Scope is the scope line at its head, kept from the old Adjust
// because it was right.

// The step's standard words, the way the old Adjust composed them: the
// type's words plus this subject's own detail.
export function standardWords(doc, shared) {
  const p = shared || {};
  return {
    prompt: [(p.types || {})[doc.type], (doc.prompts || {}).detail].filter(Boolean).join(" "),
    negative: (doc.prompts || {}).negative || (p.negatives || {})[doc.type] || "",
  };
}

const ADJUST_GROUPS = [
  ["words", "The words"],
  ["vary", "How much it may vary"],
  ["picture", "The picture"],
];
const adjustGroupOf = (f) => f.name === "prompt" || f.name === "negative" ? "words"
  : f.name === "seed" || f.name === "strength" ? "vary" : "picture";

export function adjustSheet({ sid, stepId, then = "", from = "" }) {
  openSheet(h("h2", {}, "Adjust how pictures are made"), h("p", { class: "muted" }, "Loading…"));
  (async () => {
    const [res, shared] = await Promise.all([loadSubject(sid), get("/prompts")]);
    if (!res.ok) return openSheet(h("h2", {}, "Adjust"), errorBox(res.data));
    const data = res.data;
    const { subject: doc, steps, overrides, stills } = data;
    const s = steps.find((x) => x.id === stepId);
    const title = h("h2", {}, "Adjust how pictures are made");
    if (!s || s.kind !== "pictures") {
      return openSheet(title, h("p", { class: "muted" }, "This step has no pictures to adjust."),
        h("button", { class: "btn primary full", onclick: closeSheet }, "Done"));
    }
    const open = s.available && s.status !== "done";
    const cont = then && s.actions.includes(then) && !guarded(sid).includes(then) ? then : null;
    const scope = h("p", { class: "small muted" }, `These settings apply to new pictures on ${s.label} for ${doc.name} only.`);
    if (!open) {
      return openSheet(title, scope, h("div", { class: "note-box small" }, "This step is not open right now."),
        h("button", { class: "btn primary full", onclick: closeSheet }, "Done"));
    }
    const pool = await get(`/data/${doc.type}/${sid}/tags`);
    const p = shared.ok ? shared.data : {};
    const std = standardWords(doc, p);
    const mine = overrides[stepId] || {};
    // A run waiting on this panel (the pre-flight card's "Change the
    // words", Regenerate's "Adjust first") gives the words a scope
    // (§7.4): for this run only, or for this step from now on. Words
    // stashed for a run by an earlier visit to this panel open in the
    // fields, under the run scope they were chosen with.
    const stashed = cont ? runWords.get(runWordsKey(sid, stepId)) : undefined;
    let wordScope = stashed ? "run" : "step";
    let wordsDirty = false;
    // The panel is built from the catalog's DD input declarations (app.info.adjust_fields):
    // text fields are the step's prompt and negative, number fields its settings.
    const fields = app.info.adjust_fields || [];
    const texts = {}, numbers = {};
    for (const f of fields) {
      const isText = f.in !== "settings";
      const c = adjustControl(f, { value: isText ? (stashed && stashed[f.name]) ?? mine[f.name] ?? std[f.name] ?? "" : (mine.settings || {})[f.name] ?? "", onInput: () => changed(isText) });
      (isText ? texts : numbers)[f.name] = { f, ...c };
    }
    // The word changes against the standard words, whichever scope they
    // take: the what-changed summary reads from this; the save reads
    // collect(), which routes the words by their scope.
    const wordDiff = () => {
      const out = {};
      for (const [k, c] of Object.entries(texts)) if (c.get().trim() !== (std[k] || "").trim()) out[k] = c.get().trim();
      return out;
    };
    const collect = () => {
      const out = { step: stepId, settings: {} };
      if (cont && wordScope === "run") {
        // The save replaces the step's entry whole, so the step's saved
        // words ride along exactly as they were: the run's words live in
        // the stash, and leaving the saved ones out here would erase them.
        if (mine.prompt) out.prompt = mine.prompt;
        if (mine.negative) out.negative = mine.negative;
      } else {
        Object.assign(out, wordDiff());
      }
      for (const [k, c] of Object.entries(numbers)) if (c.get() !== "") out.settings[k] = Number(c.get());
      return out;
    };
    const status = h("p", { class: "small adj-status" });
    const changes = h("div", { class: "adj-changes" });
    const err = h("div");
    // The scope choice (§7.4), at the head of the words group, stated at
    // the moment of change (§7.6): the words apply to the run that waits
    // on this panel, or are saved for the step — this run included.
    const scopeNote = h("p", { class: "small muted" }, "");
    const drawScopeNote = () => {
      scopeNote.textContent = wordScope === "run"
        ? "These words apply to this run only — the step keeps its saved words."
        : "These words are saved for this step — this run included.";
    };
    const scopeSeg = h("div", { class: "seg" });
    const drawScope = () => {
      scopeSeg.replaceChildren(...[["run", "For this run only"], ["step", "For this step from now on"]].map(([v, label]) =>
        h("button", { class: v === wordScope ? "on" : "", onclick: () => {
          if (wordScope === v) return;
          wordScope = v;
          drawScope(); drawScopeNote(); drawChanges();
          if (v === "step" && wordsDirty) { wordsDirty = false; changed(false); }
        } }, label)));
    };
    const scopeBlock = cont ? h("div", {}, scopeSeg, scopeNote) : null;
    if (cont) { drawScope(); drawScopeNote(); }
    const drawChanges = () => {
      const c = collect();
      const d = wordDiff();
      const rows = [];
      for (const [k, t] of Object.entries(texts)) if (d[k] !== undefined) rows.push([k === "prompt" ? "Description" : t.f.label, k === "prompt" ? "changed" : d[k] || "cleared"]);
      for (const [k, n] of Object.entries(numbers)) if (c.settings[k] !== undefined) rows.push([n.f.label, String(c.settings[k])]);
      changes.replaceChildren(rows.length ? h("ul", { class: "small" }, rows.map(([a, b]) => h("li", {}, h("b", {}, a + ": "), b))) : h("p", { class: "small muted" }, "Nothing changed. The standard settings are used."));
    };
    // Autosave: a change marks the panel unsaved, a short pause saves,
    // and the standing line follows the save — Saved, Saving, or the
    // error itself, inside the sheet where the typing happened.
    let timer = 0, saving = null, dirty = false;
    const saveNow = async () => {
      if (saving) return saving;
      if (!dirty) return true;
      dirty = false;
      status.textContent = "Saving…";
      saving = (async () => {
        const r = await post(`/subjects/${sid}/overrides`, collect());
        saving = null;
        if (!r.ok) { err.replaceChildren(errorBox(r.data)); status.textContent = "Not saved — see below."; return false; }
        err.replaceChildren();
        status.textContent = "Saved";
        return true;
      })();
      return saving;
    };
    const changed = (fromWords = false) => {
      drawChanges();
      if (fromWords && cont && wordScope === "run") {
        // Words scoped to the run are not the step's to save: they wait
        // in the fields for Continue, which stashes them for the run.
        wordsDirty = true;
        status.textContent = "Words will apply to this run only.";
        return;
      }
      dirty = true;
      status.textContent = "Not saved yet";
      clearTimeout(timer);
      timer = setTimeout(saveNow, 600);
    };
    // Regenerating a picture offers its recorded seed here, so the same number can be reused by hand.
    const fromPic = from ? (stills || []).find((x) => x.path === from) : null;
    if (fromPic && fromPic.seed != null && (mine.settings || {}).seed === undefined && numbers.seed) {
      numbers.seed.input.value = fromPic.seed;
      changed();
    } else status.textContent = "Saved";
    drawChanges();
    const tags = pool && pool.ok ? (pool.data.tags || []) : [];
    const lockLoras = ((p.loras || {})[doc.type] || []);
    // The style lock is stated, never assigned (§7.6): the LoRAs when
    // there are any; "No style lock" and nothing more when there are not.
    const lockBlock = h("div", {}, h("h3", { class: "t-micro" }, "Style lock"),
      lockLoras.length
        ? [h("p", { class: "small muted" }, "These reach a run when the model setup it uses takes a LoRA."),
          h("ul", { class: "small" }, lockLoras.map((l) => h("li", {}, `${l.name} at ${l.strength}`)))]
        : h("p", { class: "small muted" }, "No style lock"));
    const promptInput = (texts.prompt || {}).input;
    const tagChips = tags.length && promptInput ? h("div", {}, h("b", { class: "small" }, "Tags to use"),
      h("p", { class: "small muted" }, "From this subject and what it links to. Tap one to add it to the description."),
      h("div", { class: "row" }, tags.map((t) => h("button", { class: "chip", title: `from ${t.name}`, onclick: () => {
        if (!promptInput.value.includes(t.tag)) promptInput.value = (promptInput.value.trim() + " " + t.tag).trim();
        changed(true);
      } }, t.tag)))) : null;
    const groups = ADJUST_GROUPS.map(([id, label]) => {
      const members = fields.filter((f) => adjustGroupOf(f) === id);
      if (!members.length) return null;
      return h("div", { class: "adj-group" }, h("h3", { class: "t-micro" }, label),
        id === "words" ? scopeBlock : null,
        members.flatMap((f) => [(f.in === "settings" ? numbers : texts)[f.name].el, f.name === "prompt" ? tagChips : null]),
        id === "words" ? lockBlock : null);
    });
    const finish = async () => {
      clearTimeout(timer);
      if (saving) await saving;
      if (cont && wordScope === "run") {
        // The words as they stand become the waiting run's own words;
        // the step's saved words were never written. The panel's
        // settings still save to the step, as they always have.
        const stash = {};
        for (const [k, c] of Object.entries(texts)) { const v = c.get().trim(); if (v) stash[k] = v; }
        if (Object.keys(stash).length) runWords.set(runWordsKey(sid, stepId), stash);
        else runWords.delete(runWordsKey(sid, stepId));
        if (dirty && !(await saveNow())) return; // the error stands in the sheet; stay
      } else {
        if (dirty && !(await saveNow())) return; // the error stands in the sheet; stay
        runWords.delete(runWordsKey(sid, stepId)); // the step's words now speak for the run
      }
      closeSheet();
      if (cont) {
        const target = `#/s/${sid}/step/${stepId}/do/${cont}${from ? "?from=" + encodeURIComponent(from) : ""}`;
        // Returning to the very card this sheet was opened over: the
        // hash does not move, so no navigation re-renders it — refresh
        // in place, or the card would keep showing (and running with)
        // the words it was first drawn with.
        if (location.hash === target) refresh(); else go(target);
      } else refresh();
    };
    openSheet(title, scope,
      status, changes, groups, err,
      h("button", { class: "btn primary full", onclick: finish }, cont ? `Continue to ${actionLabel(cont)}` : "Done"),
      h("button", { class: "btn ghost full", onclick: async () => {
        const ok = await choose("Reset to standard?", "Your changes for this step are removed.", [{ label: "Reset", value: true, cls: "primary" }]);
        if (!ok) return;
        const r = await post(`/subjects/${sid}/overrides`, { step: stepId, reset: true });
        if (!r.ok) return showError(r);
        runWords.delete(runWordsKey(sid, stepId)); // standard words speak for the run too
        toast("Back to standard");
        adjustSheet({ sid, stepId, then, from });
      } }, "Reset to standard"));
  })();
}

// ---- action form -------------------------------------------------------------------
export async function action({ params, query }) {
  const [sid, stepId, cmd] = params;
  const res = await loadSubject(sid);
  if (!res.ok) return { title: "Not found", node: errorBox(res.data), back: "#/" };
  const data = res.data;
  const { subject: doc, steps } = data;
  const s = steps.find((x) => x.id === stepId);
  const back = `#/s/${sid}/step/${stepId}`;
  const spec = command(cmd);
  if (!s || !spec || !s.actions.includes(cmd) || guarded(sid).includes(cmd)) return { title: doc.name, node: errorBox({ error: "That is not something this step does." }), back };
  if (!s.available || s.status === "done") return { title: doc.name, node: errorBox({ error: s.status === "done" ? "This step is approved. Reopen it first." : `Finish ${s.blocked_by_label} first.` }), back };
  const onStep = data.stills.filter((x) => x.step === stepId);
  const pool = (kind) => {
    const want = kind === "glb" ? "mesh" : "still";
    const here = onStep.filter((x) => x.kind === want);
    return here.length ? here : data.stills.filter((x) => x.kind === want && x.state !== "rejected");
  };
  if (notReady(s, cmd)) {
    return { title: actionLabel(cmd), back, tab: "home", node: h("div", {},
      h("div", { class: "card locked-card" }, h("b", {}, "Not set up yet"),
        h("p", { class: "muted" }, `${actionLabel(cmd)} on ${s.label} is not set up yet. It works in practice mode. It is on the Build page.`),
        h("a", { class: "btn full", href: "#/build" }, "See what is left to build"))) };
  }
  const from = data.stills.find((x) => x.path === query.from);
  const stepData = ((doc.sections || {})[stepId] || {}).data || {};
  const clips = stepData.clips || [];
  // A panels step (needs: panels) names its panels in the step's table; the
  // generate form's panel picker offers them, starting from the first panel
  // with no approved picture yet — the same shape as the clip picker.
  const panelRows = s.needs.includes("panels") ? (stepData.panels || []).filter((r) => r && r.id) : [];
  const panels = panelRows.map((r) => ({ value: String(r.id), label: `${r.id} — ${String(r.description || "").slice(0, 48)}` }));
  const firstMissingPanel = (panels.find((p) => !data.stills.some((x) => x.step === stepId && x.panel === p.value && x.state === "approved")) || {}).value || "";
  // The whole form comes from the action's catalog fields: one generic builder
  // (form.js) renders each declared field; the catalog says what is asked, in
  // which group, and with what starting value (prefill_from names the step-data
  // table whose first row pre-fills the fields, e.g. a Wang tilesets table).
  const { plan, visible, advanced, read } = buildForm(spec.fields, {
    prefill: (spec.prefill_from && (stepData[spec.prefill_from] || [])[0]) || {},
    from: from ? { path: from.path, kind: from.kind === "mesh" ? "mesh" : "still" } : null,
    fromView: from && from.view && ["front", "side", "back"].includes(from.view) ? from.view : "",
    roles: app.info.roles || [],
    clips,
    firstMissingClip: clips.find((c) => !data.stills.some((x) => x.step === stepId && x.clip === c && x.state === "approved")) || "",
    panels,
    firstMissingPanel,
    views: stepData.views || [],
    firstMissingView: ((stepData.views || []).find((v) => v && v.id && !data.stills.some((x) => x.step === stepId && x.view_for === v.id && x.state === "approved")) || {}).id || "",
    pools: { still: pool("still"), mesh: pool("glb") },
    wip: app.info.wip_root, subject: sid, stamp: Date.now().toString(36),
  });
  const needsAdvanced = plan.some((p) => p.group === "advanced" && p.required && !p.value);
  const gate = (cmd === "body" || cmd === "mesh") ? data.gates[cmd] : null;
  const blocked = gate && !gate.ok;
  const err = h("div");
  // Words stashed for this run only (§7.4): they ride as the job's own
  // prompt/negative, ahead of the step's saved words, and are spent when
  // the run starts — the next visit to this card speaks with the step's
  // words again.
  const wordStash = runWords.get(runWordsKey(sid, stepId));
  // References picked, or left out, for this run only (issue #766): the
  // pre-flight card's refs line edits these, starting the run sends them
  // as the job's pick_refs/drop_refs, and they are spent with the run —
  // the pool and the defaults underneath are untouched.
  const refPick = [];
  const refDrop = [];
  const run = h("button", { class: "btn primary full", disabled: blocked }, actionLabel(cmd));
  run.onclick = async () => {
    const args = {};
    for (const [k, r] of Object.entries(read)) { const v = r(); if (v !== "" && v !== null && v !== false) args[k] = v; }
    const missing = missingMessage(spec.fields, args);
    if (missing) return err.replaceChildren(errorBox({ error: missing }));
    if (wordStash) {
      if (wordStash.prompt) args.prompt = wordStash.prompt;
      if (wordStash.negative) args.negative = wordStash.negative;
    }
    if (refPick.length) args.pick_refs = [...refPick];
    if (refDrop.length) args.drop_refs = [...refDrop];
    run.disabled = true;
    const job = await jobs.start(cmd, sid, args, { step: stepId });
    run.disabled = false;
    if (job) {
      if (wordStash) runWords.delete(runWordsKey(sid, stepId));
      go(`#/job/${job.id}`);
    }
  };
  // ---- the pre-flight card (§7.4) -------------------------------------------
  // The card states the whole commitment before its button: what, with
  // what words, with what setup — and the button completes the sentence.
  // The count, where the action has one, is edited inside the sentence
  // itself: its control is lifted out of the form (its reader travels
  // with it) and the button's words follow it.
  const PRODUCT = { still: "pictures", sound: "sounds", mesh: "3D models", clip: "animations", sheet: "sheets" };
  const verb = (spec.label || "").split(" ")[0];
  const product = PRODUCT[spec.makes] || human(spec.makes || "");
  let whatLine;
  const countEntry = plan.filter((p) => p.control !== "none" && p.group !== "advanced");
  const countAt = countEntry.findIndex((p) => p.name === "count");
  if (countAt >= 0) {
    const label = visible[countAt];
    const input = label.querySelector("input");
    input.classList.add("count-in");
    input.setAttribute("aria-label", "How many");
    visible.splice(countAt, 1);
    const drawRun = () => { run.textContent = `${verb} ${input.value || "…"} ${product}.`; };
    input.addEventListener("input", drawRun);
    drawRun();
    whatLine = h("p", { class: "what-line" }, `${verb} `, input, ` ${product} of ${doc.name}.`);
  } else {
    whatLine = h("p", { class: "what-line" }, `${spec.label} for ${doc.name}.`);
  }
  // With what words: the actual words the run will use — words stashed
  // for this run only when there are any, else the step's saved
  // adjustments over the standard words — in a quoted block, two lines
  // with the rest behind Show all. "Change the words" opens the Adjust
  // sheet over this card; continuing from it returns here (§7.6).
  let wordsBlock = null;
  if (spec.prompt && s.kind === "pictures") {
    const shared = await get("/prompts");
    const std = standardWords(doc, shared.ok ? shared.data : {});
    const ov = (data.overrides || {})[stepId] || {};
    const words = { prompt: (wordStash && wordStash.prompt) ?? ov.prompt ?? std.prompt, negative: (wordStash && wordStash.negative) ?? ov.negative ?? std.negative };
    const quote = h("div", { class: "words-quote" },
      h("div", { class: "words-text" }, words.prompt || "—"),
      words.negative ? h("div", { class: "words-text" }, `Not: ${words.negative}`) : null);
    const long = (words.prompt || "").length + (words.negative || "").length > 160;
    wordsBlock = h("div", { class: "words-block" },
      h("p", { class: "small muted" }, "With these words:"),
      quote,
      h("div", { class: "row" },
        h("button", { class: "btn ghost", onclick: () => adjustSheet({ sid, stepId, then: cmd, from: query.from || "" }) }, "Change the words"),
        long ? h("button", { class: "btn ghost", onclick: (e) => { quote.classList.toggle("open"); e.currentTarget.textContent = quote.classList.contains("open") ? "Show less" : "Show all"; } }, "Show all") : null,
        h("span", { class: "small muted" }, wordStash ? "Your words for this run only." : ov.prompt || ov.negative ? "Your adjusted words for this step." : "The step's standard words.")));
  }
  // With what setup: the resolved run record's answer — the setup the
  // run will actually use (a recipe may name its own model) and the size
  // it resolves to. The registry's words stand in until it answers, and
  // stay when nothing can be chosen. The record carries no time: no
  // trustworthy per-run timing exists to quote, so the line never
  // guesses one — that remainder stays filed as its own issue.
  const reg = app.info.registry || {};
  const wid = (reg.actions || {})[cmd] && reg.actions[cmd].setup;
  const setup = wid ? (reg.setups || {})[wid] : null;
  const setupParts = [];
  if (setup && (setup.models || setup.label)) setupParts.push(setup.models || setup.label);
  const stepSettings = ((data.overrides || {})[stepId] || {}).settings || {};
  if (stepSettings.width && stepSettings.height) setupParts.push(`${stepSettings.width} × ${stepSettings.height}`);
  // Shown which reference pictures: the run's reference assembly, from the
  // same run-plan read — what the run will be fed and who chose each ref
  // (issue #766, design Job 7). A variant's own picture takes one of the
  // workflow's picture slots before any reference does. Picking a pool ref
  // or leaving one out re-reads the plan, so the line never promises what
  // the run will not do; the run's own record afterwards names what it
  // was actually fed.
  const refWorking = cmd === "variant" && from ? 1 : 0;
  const refsUrl = () => `/subjects/${sid}/run-plan?step=${encodeURIComponent(stepId)}&cmd=${encodeURIComponent(cmd)}&working=${refWorking}`
    + (refPick.length ? `&pick=${encodeURIComponent(refPick.join(","))}` : "")
    + (refDrop.length ? `&drop=${encodeURIComponent(refDrop.join(","))}` : "");
  const rp = await get(refsUrl());
  const runPlan = rp.ok && rp.data ? rp.data.plan : null;
  if (runPlan) {
    setupParts.length = 0;
    if (runPlan.model) setupParts.push(runPlan.model);
    if (runPlan.width && runPlan.height) setupParts.push(`${runPlan.width} × ${runPlan.height}`);
  }
  let refsBlock = null;
  if (runPlan && runPlan.refs && (runPlan.refs.error || runPlan.refs.fed.length || runPlan.refs.pool.length)) {
    const refsNode = h("div", { class: "refs-block" });
    const associationWords = (e) => {
      const via = e.via || "";
      if (via.startsWith("workflow:")) return "This workflow brings it — its own setup asks for it.";
      if (via.startsWith("brick:")) {
        const [brick, step] = via.slice("brick:".length).split("/");
        return step ? `The ${human(brick)} brick's ${human(step)} step brings it.`
          : `The ${human(brick)} brick brings it.`;
      }
      return "The workflow or brick running this brings it.";
    };
    const choseWords = (e) => e.chose === "pick" ? "You picked this for this run."
      : e.chose === "association" ? associationWords(e)
      : e.chose === "rule" ? (e.via === "type" ? "A Situation from its type." : "One of its Situations.")
      : e.chose === "style" ? "The style lock."
      : `${human(e.family || "")}${e.slot ? ` · ${human(e.slot)}` : ""} — goes in by default.`;
    const thumb = (e) => e.file ? h("img", { class: "ref-thumb", src: fileUrl(e.file), alt: "", loading: "lazy" })
      : h("div", { class: "ref-thumb ref-gone" }, "Gone");
    const drawRefs = (refs) => {
      const rows = [h("p", { class: "small muted" }, "Shown these reference pictures:")];
      if (refs.error) rows.push(h("div", { class: "note-box small" }, refs.error));
      for (const e of refs.fed || []) {
        rows.push(h("div", { class: "row ref-row" }, thumb(e),
          h("div", { class: "grow" }, h("div", {}, e.name), h("div", { class: "small muted" }, choseWords(e))),
          h("button", { class: "btn ghost small-btn", onclick: () => {
            if (e.chose === "pick") { const i = refPick.indexOf(e.path); if (i >= 0) refPick.splice(i, 1); }
            else if (!refDrop.includes(e.path)) refDrop.push(e.path);
            refreshRefs();
          } }, "Leave out of this run")));
      }
      for (const e of refs.dropped || []) {
        rows.push(h("div", { class: "row ref-row" }, thumb(e),
          h("div", { class: "grow" }, h("div", {}, e.name),
            h("div", { class: "small muted" }, `Not fed — the run's ${refs.slots} picture slot(s) filled first. Leave another ref out to make room.`))));
      }
      const going = new Set([...(refs.fed || []), ...(refs.dropped || [])].map((e) => e.path));
      for (const e of refs.pool || []) {
        if (going.has(e.path)) continue;
        const leftOut = refDrop.includes(e.path);
        const acts = [];
        if (!e.exists) acts.push(h("span", { class: "small muted" }, "Its file is not there."));
        else if (leftOut) acts.push(h("button", { class: "btn ghost small-btn", onclick: () => { refDrop.splice(refDrop.indexOf(e.path), 1); refreshRefs(); } }, "Use it after all"));
        else {
          acts.push(h("button", { class: "btn ghost small-btn", onclick: () => { if (!refPick.includes(e.path)) refPick.push(e.path); refreshRefs(); } }, "Use for this run"));
          if (e.family === "identity") acts.push(h("button", { class: "btn ghost small-btn", onclick: () => { refDrop.push(e.path); refreshRefs(); } }, "Leave out of this run"));
        }
        rows.push(h("div", { class: "row ref-row" }, thumb(e),
          h("div", { class: "grow" }, h("div", {}, e.name),
            h("div", { class: "small muted" }, leftOut ? "You left this out of this run." : `${human(e.family || "pool")}${e.slot ? ` · ${human(e.slot)}` : ""}`)),
          ...acts));
      }
      if (!refs.error && !(refs.fed || []).length && !(refs.pool || []).length)
        rows.push(h("p", { class: "small muted" }, "None — this run works from its words alone."));
      refsNode.replaceChildren(...rows);
    };
    const refreshRefs = async () => {
      const next = await get(refsUrl());
      if (next.ok && next.data && next.data.plan && next.data.plan.refs) drawRefs(next.data.plan.refs);
    };
    drawRefs(runPlan.refs);
    refsBlock = refsNode;
  }
  const node = h("div", { class: "card preflight" },
    whatLine,
    wordsBlock,
    setupParts.length ? h("p", { class: "small muted setup-line" }, setupParts.join(" · ")) : null,
    refsBlock,
    visible,
    advanced.length ? h("details", { class: "card details", open: needsAdvanced }, h("summary", {}, `More settings (${advanced.length})`), advanced) : null,
    blocked ? h("div", { class: "note-box small" }, gateText(gate)) : null,
    err, run,
    app.info.simulated ? h("p", { class: "small muted" }, "Practice mode: shows made-up results.") : null);
  return { title: actionLabel(cmd), node, back, tab: "home" };
}
