// Shared pieces for the subject, step and picture screens: plain words, status chips,
// banners, picture thumbnails, and the one primary action a step offers.
import { fileUrl, get, post } from "./api.js";
import * as jobs from "./jobs.js";
import { app, go } from "./state.js";
import { basename, choose, closeSheet, h, holdable, openSheet, showError, toast } from "./ui.js";
import { badge, stateWord } from "./states.js";

export const STATUS = { not_started: stateWord("not_started"), in_progress: stateWord("in_progress"), needs_ok: stateWord("needs_ok"), done: stateWord("done"), bypassed: "Switched off" };
export const PICTURE_STATE = { pending: stateWord("needs_ok"), approved: stateWord("approved"), rejected: stateWord("rejected"), hidden: "Hidden" };
export const VIEW_WORD = { front: "Front", side: "Side", back: "Back", other: "Other" };
export const MAP_WORD = { height: "Height map", roughness: "Roughness map", emissive: "Emissive map", lit: "Lit preview" };

export const actionLabel = (cmd) => (app.info.action_labels || {})[cmd] || cmd;
// Type labels come from the game's type files; anything else is turned into plain words.
const typeLabel = (s) => (((app.info || {}).type_meta || {})[s] || {}).label;
export const human = (s) => typeLabel(s) || String(s || "").replace(/[-_]+/g, " ").replace(/^\w/, (c) => c.toUpperCase());
export const subjectName = (id) => ((app.subjects || []).find((s) => s.id === id) || {}).name || human(id);
export const guarded = (sid) => ((app.info || {}).protect || {})[sid] || [];
export const notReady = (step, cmd) => (step.not_ready || []).includes(cmd);

export async function loadSubject(id) { return get(`/subjects/${id}`); }

// First step still open for a subject (its Continue target), or its overview when every step is done.
export async function firstOpenStep(sid) {
  const res = await loadSubject(sid);
  if (!res.ok) return { href: `#/s/${sid}`, label: null };
  const cur = (res.data.steps || []).find((s) => s.status !== "done" && s.status !== "bypassed");
  return cur ? { href: `#/s/${sid}/step/${cur.id}`, label: cur.label } : { href: `#/s/${sid}`, label: null };
}

// Small sheet for a long press: Edit goes to that thing's step, Close leaves the page as it is.
export function openEditSheet(title, detail, target) {
  openSheet(
    h("h2", { text: title }),
    detail ? h("p", { class: "muted", text: detail }) : null,
    h("div", { class: "list" },
      h("button", { class: "btn primary full", onclick: () => { closeSheet(); go(target); } }, "Edit"),
      h("button", { class: "btn ghost full", onclick: closeSheet }, "Close")),
  );
}

export function statusChip(step) {
  if (step.status === "bypassed") return h("span", { class: "chip st-bypassed" }, "Switched off");
  if (!step.available && step.status !== "done") return h("span", { class: "chip locked" }, "Locked");
  return h("span", { class: "chip st-" + step.status }, STATUS[step.status]);
}

export function thumb(still, sid, step) {
  const inner = still.kind === "mesh" ? [h("div", { class: "glbmark" }, "3D")]
    : still.kind === "sound" ? [h("div", { class: "glbmark" }, "Sound")]
    : still.kind === "video" ? [h("div", { class: "glbmark" }, "Video")]
    : [h("img", { src: fileUrl(still.path, still.mtime), alt: still.kind === "clip" ? "animation" : "picture", loading: "lazy" })];
  const where = step ? `#/s/${sid}/step/${step}/pic?path=${encodeURIComponent(still.path)}` : `#/s/${sid}/pic?path=${encodeURIComponent(still.path)}`;
  const el = h("a", { class: "thumb " + still.state, href: where, "aria-label": PICTURE_STATE[still.state] },
    ...inner,
    still.clip ? h("span", { class: "view-tag" }, human(still.clip)) : still.panel ? h("span", { class: "view-tag" }, still.layer ? `${still.panel} · ${still.layer}` : still.panel) : still.view_for ? h("span", { class: "view-tag" }, human(still.view_for)) : still.map ? h("span", { class: "view-tag" }, MAP_WORD[still.map] || still.map) : still.view ? h("span", { class: "view-tag" }, VIEW_WORD[still.view] || still.view) : null,
    badge(still.state, PICTURE_STATE[still.state], "tag"));
  // A long press offers Edit to the step this picture is on (or to the picture itself when it has no step yet);
  // a normal tap still opens the picture.
  const target = step ? `#/s/${sid}/step/${step}` : where;
  const detail = step ? `${subjectName(sid)} - ${human(step)}` : `${subjectName(sid)} - not on a step yet`;
  return holdable(el, () => openEditSheet("Picture", detail, target));
}

// Banners: "needs a redo" (hard flags), "might need a look" (soft flags and changed earlier steps).
export function banners(doc, step, refresh) {
  const out = [];
  for (const reason of doc.dirty.hard) {
    out.push(h("div", { class: "banner redo" }, h("b", {}, "Needs a redo"), h("span", {}, ` because ${human(reason).toLowerCase()} changed.`),
      h("button", { class: "btn ghost small-btn", onclick: () => clearFlag(doc, "hard", reason, refresh) }, "Dismiss")));
  }
  for (const f of doc.dirty.soft) {
    out.push(h("div", { class: "banner look" }, h("b", {}, "Might need a look"), h("span", {}, ` because ${subjectName(f.source)} changed.`),
      h("button", { class: "btn ghost small-btn", onclick: () => clearFlag(doc, "soft", f.reason, refresh) }, "Dismiss")));
  }
  if (step && step.stale) {
    out.push(h("div", { class: "banner look" }, h("b", {}, "Might need a look"), h("span", {}, ` because ${step.stale_because} changed after this was approved.`)));
  }
  return out;
}

async function clearFlag(doc, kind, reason, refresh) {
  const ok = await choose("Dismiss this note?", "Only do this if nothing needs to change.", [{ label: "Dismiss", value: true, cls: "primary" }]);
  if (!ok) return;
  const res = await post(`/subjects/${doc.id}/clear`, { kind, reason });
  if (!res.ok) return showError(res);
  toast("Dismissed");
  refresh();
}

export function gateText(gate) {
  if (!gate || gate.ok) return null;
  if (gate.missing.includes("mesh")) return "Needs an approved 3D model first.";
  return "Needs an approved " + gate.missing.map((m) => VIEW_WORD[m].toLowerCase()).join(" and ") + " picture first.";
}

// The one primary action for a step, from its status. Returns {label, run} or null.
export function primaryFor(data, step, nextStep) {
  const sid = data.subject.id;
  if (!step.available && step.status !== "done") return null;
  if (step.status === "done") {
    return nextStep ? { label: `Continue to ${nextStep.label}`, run: () => go(`#/s/${sid}/step/${nextStep.id}`) } : null;
  }
  if (step.job) return { label: "See progress", run: () => go(`#/job/${step.job}`) };
  const mine = data.stills.filter((s) => s.step === step.id);
  const pending = mine.filter((s) => s.state === "pending");
  const has = (cmd) => step.actions.includes(cmd) && !guarded(sid).includes(cmd);
  if (step.kind !== "pictures" && pending.length) {
    // A step that holds its results as fields (a sounds step) still reviews
    // them first, the way a picture step does — approving the step outright
    // would only be refused for the results still waiting.
    const word = pending.every((s) => s.kind === "sound") ? "sounds" : "pictures";
    return { label: `Review ${word}`, run: () => go(`#/s/${sid}/step/${step.id}/pic?path=${encodeURIComponent(pending[0].path)}`) };
  }
  if (step.kind === "pictures") {
    if (pending.length) return { label: "Review pictures", run: () => go(`#/s/${sid}/step/${step.id}/pic?path=${encodeURIComponent(pending[0].path)}`) };
    const approvedMesh = mine.some((s) => s.kind === "mesh" && s.state === "approved");
    if (has("body") && data.gates.body.ok && !approvedMesh) return { label: actionLabel("body"), run: () => runAction(sid, step.id, "body", {}) };
    if (step.can_finish) return { label: "Approve this step", run: () => finishStep(sid, step) };
    const form = (cmd) => ({ label: actionLabel(cmd) + (notReady(step, cmd) ? " (not set up yet)" : ""), run: () => go(`#/s/${sid}/step/${step.id}/do/${cmd}`) });
    if (step.needs.includes("clips")) return has("animate") ? form("animate") : null;
    if (has("smooth") && step.needs.includes("mesh") && !notReady(step, "smooth")) return { label: mine.length ? "Make new body pictures" : actionLabel("smooth"), run: () => runAction(sid, step.id, "smooth", {}) };
    const maker = ["generate", "variant", "tile", "icon", "overlay"].find(has);
    if (maker) return form(maker);
    return step.finish_blocker === "fields" || step.finish_blocker === "empty" ? { label: "Approve this step", run: () => finishStep(sid, step) } : null;
  }
  if (step.kind === "export") return null; // the export panel owns its button
  return { label: "Approve this step", run: () => finishStep(sid, step) };
}

export async function finishStep(sid, step, before) {
  if (before && !(await before())) return;
  const res = await post(`/subjects/${sid}/steps/${step.id}`, { action: "finish" });
  if (!res.ok) return showError(res);
  toast(`${step.label} approved`);
  const next = res.data.steps.find((s) => s.status !== "done");
  go(next ? `#/s/${sid}/step/${next.id}` : `#/s/${sid}`);
}

export async function reopenStep(sid, step) {
  const ok = await choose(`Reopen ${step.label}?`, "You can change it again. Steps after it stay approved and show a note to look at them again.",
    [{ label: "Reopen", value: true, cls: "primary" }]);
  if (!ok) return;
  const res = await post(`/subjects/${sid}/steps/${step.id}`, { action: "reopen" });
  if (!res.ok) return showError(res);
  toast(`${step.label} reopened`);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

export async function runAction(sid, step, cmd, args) {
  const job = await jobs.start(cmd, sid, args, { step });
  if (job) go(`#/job/${job.id}`);
}

export function details(summary, ...kids) {
  return h("details", { class: "card details" }, h("summary", {}, summary), ...kids);
}

export function techRows(rows) {
  return h("dl", { class: "kv small" }, rows.filter(Boolean).map(([k, v]) => [h("dt", {}, k), h("dd", { class: "mono" }, typeof v === "object" ? JSON.stringify(v) : String(v))]));
}

export const pictureName = (still) => basename(still.path);

// A subject's face: its latest approved picture, else the latest one waiting,
// else the latest picture of any state. Stills arrive newest first.
export const faceOf = (data) => {
  const imgs = (data.stills || []).filter((x) => x.kind === "still" || x.kind === "clip");
  return imgs.find((x) => x.state === "approved") || imgs.find((x) => x.state === "pending") || imgs[0] || null;
};

// One checklist trait in plain words: the label the backend attached from the game's
// own checklist file, else the picture's clause text for it, else the id spelled out
// as words — a raw id like `no_text` never reaches the screen.
export const checkLabel = (c, clauses = {}) => c.label || (clauses[c.id] || {}).text || c.text || human(c.id || "a check");
