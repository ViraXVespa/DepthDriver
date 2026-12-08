// The big picture screen, the Adjust panel and the action form, all inside one step.
import { fileUrl, get, post } from "./api.js";
import { viewer } from "./glb.js";
import * as jobs from "./jobs.js";
import { app, command, go } from "./state.js";
import { choose, errorBox, h, haptic, showError, toast, when } from "./ui.js";
import { checkCard } from "./views_subject.js";
import { checkerMissSheet } from "./views_feedback.js";
import { adjustControl, buildForm } from "./form.js";
import { missingMessage } from "./form_plan.js";
import {
  actionLabel, details, gateText, guarded, human, loadSubject, MAP_WORD, notReady, PICTURE_STATE, pictureName, techRows, VIEW_WORD,
} from "./subject_ui.js";
import { badge } from "./states.js";

const refresh = () => window.dispatchEvent(new HashChangeEvent("hashchange"));
const picHref = (sid, step, path) => (step ? `#/s/${sid}/step/${step}/pic?path=${encodeURIComponent(path)}` : `#/s/${sid}/pic?path=${encodeURIComponent(path)}`);

// ---- big picture -------------------------------------------------------------------
export async function picture({ params, query }) {
  const [sid, stepId] = params;
  const path = query.path || "";
  const res = await loadSubject(sid);
  if (!res.ok) return { title: "Not found", node: errorBox(res.data), back: "#/" };
  const { subject: doc, stills, steps, reviews } = res.data;
  const pics = stills.filter((s) => (stepId ? s.step === stepId : !s.step));
  const idx = pics.findIndex((s) => s.path === path);
  const pic = pics[idx];
  const back = stepId ? `#/s/${sid}/step/${stepId}` : `#/s/${sid}`;
  if (!pic) return { title: doc.name, node: errorBox({ error: "That picture is not here any more." }), back };
  const s = steps.find((x) => x.id === stepId);
  const open = s ? s.available && s.status !== "done" : true;
  // Which side a picture shows matters only where front and side pictures feed a 3D model (that step and the ones before it).
  const meshAt = steps.findIndex((x) => x.actions.some((a) => ["body", "smooth", "mesh"].includes(a)));
  const asksView = pic.kind === "still" && meshAt >= 0 && (!s || steps.indexOf(s) <= meshAt);
  let view = pic.view || "";
  const viewSeg = h("div", { class: "seg" });
  const drawView = () => viewSeg.replaceChildren(...["front", "side", "back", "other"].map((v) => h("button", { class: v === view ? "on" : "", disabled: !open, onclick: () => { view = v; drawView(); } }, VIEW_WORD[v])));
  drawView();
  const setState = async (state) => {
    if (state === "approved" && asksView && !view) return toast("First say which side this picture shows.");
    const body = { path, state };
    if (asksView && view) body.view = view;
    const r = await post(`/subjects/${sid}/stills`, body);
    if (!r.ok) return showError(r);
    haptic(); toast({ approved: "Approved", rejected: "Rejected", hidden: "Hidden" }[state] || "Undone");
    const nextPending = pics.find((x, i) => i !== idx && x.state === "pending");
    const dest = () => { if (state !== "pending" && nextPending) go(picHref(sid, stepId, nextPending.path)); else go(back); };
    // The verdict lands on the picture itself: a stamp that scales in, given a
    // beat to be seen before the next picture is dealt in.
    if ((state === "approved" || state === "rejected") && pic.kind !== "sound") {
      stamp.textContent = state === "approved" ? "✓ Approved" : "Rejected";
      stamp.classList.toggle("bad", state === "rejected");
      stamp.classList.add("on");
      setTimeout(dest, 520);
    } else dest();
  };
  const stamp = h("div", { class: "stamp", "aria-hidden": "true" });
  const statsLine = h("span", {}, "");
  const media = pic.kind === "mesh" ? viewer(fileUrl(pic.path, pic.mtime), (t) => { statsLine.textContent = t; })
    : pic.kind === "sound" ? h("audio", { controls: true, src: fileUrl(pic.path, pic.mtime), style: { width: "100%" } })
    : pic.kind === "video" ? h("video", { controls: true, src: fileUrl(pic.path, pic.mtime), style: { width: "100%" } })
    : h("img", { class: "big-img", src: fileUrl(pic.path, pic.mtime), alt: pic.kind === "clip" ? "animation" : "picture" });
  const mediaWrap = h("div", { class: "media-wrap", style: { margin: "8px 0" } }, media, stamp);
  const nav = (d) => { const x = pics[idx + d]; if (x) go(picHref(sid, stepId, x.path)); };
  const ref = (doc.studio || {}).reference || {};
  const refImg = (ref.ingest && ref.ingest.image) || ref.path;
  const checks = reviews.filter((r) => r.image === pic.path);
  // Pictures not on a step yet: put them on one.
  const homes = steps.filter((x) => (x.kind === "pictures" || (pic.kind === "sound" && x.actions.includes("sound"))) && x.available && x.status !== "done");
  const place = h("select", {}, h("option", { value: "" }, "Pick a step"), homes.map((x) => h("option", { value: x.id }, x.label)));
  const approvedN = pics.filter((x) => x.state === "approved").length;
  const toGo = pics.filter((x) => x.state === "pending").length;
  const node = h("div", { class: "pic-screen" },
    h("div", { class: "row between" }, badge(pic.state, PICTURE_STATE[pic.state]), h("span", { class: "small muted" }, `${idx + 1} of ${pics.length}`)),
    pic.clip ? h("p", {}, h("b", {}, "Animation: "), human(pic.clip)) : null,
    pic.map ? h("p", {}, h("b", {}, "Material map: "), MAP_WORD[pic.map] || pic.map) : null,
    pics.length > 1 ? h("div", { class: "pic-progress" },
      h("div", { class: "row between" }, h("span", { class: "small" }, `${approvedN} approved`), h("span", { class: "small muted" }, toGo ? `${toGo} to go` : "None to go")),
      h("div", { class: "bar", style: { marginTop: "6px" } }, h("div", { style: { width: `${Math.round((100 * approvedN) / pics.length)}%` } }))) : null,
    h("div", { class: "pic-layout" },
      h("div", { class: "pic-main" }, mediaWrap,
        // With one picture there is nothing to navigate to: the buttons
        // would only be no-ops, so the row is not rendered (audit F12).
        pics.length > 1 ? h("div", { class: "btn-row" }, h("button", { class: "btn", onclick: () => nav(-1), disabled: idx <= 0 }, "Newer picture"), h("button", { class: "btn", onclick: () => nav(1), disabled: idx >= pics.length - 1 }, "Older picture")) : null,
        refImg && pic.kind === "still" ? h("details", { class: "card" }, h("summary", {}, "Compare with the reference"), h("div", { class: "compare" }, h("img", { src: fileUrl(pic.path, pic.mtime) }), h("img", { src: fileUrl(refImg) }))) : null),
      h("div", { class: "pic-rail" },
        asksView ? h("div", {}, h("p", { class: "small muted" }, "Which side does it show?"), viewSeg) : null,
        !stepId ? h("div", { class: "card" }, h("b", {}, "Put this on a step"), place,
          h("button", { class: "btn primary full", style: { marginTop: "8px" }, onclick: async () => {
            if (!place.value) return toast("Pick a step");
            const r = await post(`/subjects/${sid}/stills`, { path, state: pic.state, step: place.value });
            if (!r.ok) return showError(r);
            toast("Moved"); go(picHref(sid, place.value, path));
          } }, "Move it")) : null,
        stepId && !open ? h("div", { class: "note-box small" }, s.status === "done" ? "This step is approved. Reopen it to change its pictures." : `Finish ${s.blocked_by_label} first.`) : null,
        // The checker's verdict is part of the decision: it sits with the buttons,
        // not below them at the bottom of the scroll.
        checks.length ? h("div", { class: "card" }, h("b", {}, "Check results"), checks.map(checkCard)) : null,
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
          pic.state !== "pending" ? h("button", { class: "btn ghost full", onclick: () => setState("pending") }, pic.state === "hidden" ? "Show it again" : "Undo") : null] : null)),
    details("Details", techRows([["file", pic.path], pic.cmd ? ["made by", `${pic.cmd} (job ${pic.job})`] : null,
      pic.ingested ? ["brought in from", pic.ingested.frame != null
        ? `${pic.ingested.file} (frame ${pic.ingested.frame + 1} of the ${pic.ingested.grid[0]}×${pic.ingested.grid[1]} grid)`
        : pic.ingested.file] : null,
      pic.seed != null ? ["Variation number", String(pic.seed)] : null,
      pic.settings && Object.keys(pic.settings).length ? ["Settings used", pic.settings] : null,
      pic.args ? ["settings", pic.args] : null,
      ["size", `${Math.round(pic.size / 1024)} KB`], ["made", when(pic.mtime)], pic.simulated ? ["practice", "yes"] : null]),
      pic.kind === "mesh" ? h("p", { class: "small" }, h("b", {}, "Model: "), statsLine) : null));
  return { title: s ? `${doc.name}: ${s.label}` : doc.name, node, back, tab: "home" };
}

async function regenerate(sid, stepId, pic) {
  const how = await choose("Regenerate", "Make a new version with the same settings, or adjust them first.", [
    { label: "Same settings", value: "same", cls: "primary" }, { label: "Adjust first", value: "adjust" }]);
  if (!how) return;
  const step = (await loadSubject(sid)).data.steps.find((x) => x.id === stepId) || { actions: [] };
  const cmd = pic.cmd && command(pic.cmd) ? pic.cmd : pic.kind === "mesh" ? "body" : ["generate", "variant", "tile", "tune"].find((c) => step.actions.includes(c)) || "tune";
  if (how === "adjust") return go(`#/s/${sid}/step/${stepId}/adjust?then=${cmd}&from=${encodeURIComponent(pic.path)}`);
  if (pic.cmd && pic.args) {
    const job = await jobs.start(cmd, sid, pic.args, { step: stepId });
    if (job) go(`#/job/${job.id}`);
  } else go(`#/s/${sid}/step/${stepId}/do/${cmd}?from=${encodeURIComponent(pic.path)}`);
}

// ---- adjust ------------------------------------------------------------------------
export async function adjust({ params, query }) {
  const [sid, stepId] = params;
  const [res, shared] = await Promise.all([loadSubject(sid), get("/prompts")]);
  if (!res.ok) return { title: "Not found", node: errorBox(res.data), back: "#/" };
  const { subject: doc, steps, overrides, stills } = res.data;
  const s = steps.find((x) => x.id === stepId);
  const back = `#/s/${sid}/step/${stepId}`;
  if (!s || s.kind !== "pictures") return { title: doc.name, node: errorBox({ error: "This step has no pictures to adjust." }), back };
  const pool = await get(`/data/${doc.type}/${sid}/tags`);
  const p = shared.ok ? shared.data : {};
  const std = {
    prompt: [(p.types || {})[doc.type], (doc.prompts || {}).detail].filter(Boolean).join(" "),
    negative: (doc.prompts || {}).negative || (p.negatives || {})[doc.type] || "",
  };
  const mine = overrides[stepId] || {};
  const open = s.available && s.status !== "done";
  // The panel is built from the catalog's DD input declarations (app.info.adjust_fields):
  // text fields are the step's prompt and negative, number fields its settings.
  const fields = app.info.adjust_fields || [];
  const texts = {}, numbers = {};
  for (const f of fields) {
    const c = adjustControl(f, { value: f.in === "settings" ? (mine.settings || {})[f.name] ?? "" : mine[f.name] ?? std[f.name] ?? "", disabled: !open, onInput: () => drawChanges() });
    (f.in === "settings" ? numbers : texts)[f.name] = { f, ...c };
  }
  // Regenerating a picture offers its recorded seed here, so the same number can be reused by hand.
  const fromPic = query.from ? (stills || []).find((x) => x.path === query.from) : null;
  if (fromPic && fromPic.seed != null && (mine.settings || {}).seed === undefined && numbers.seed) numbers.seed.input.value = fromPic.seed;
  const changes = h("div");
  let saveBtn = null;
  const collect = () => {
    const out = { step: stepId, settings: {} };
    for (const [k, c] of Object.entries(texts)) if (c.get().trim() !== (std[k] || "").trim()) out[k] = c.get().trim();
    for (const [k, c] of Object.entries(numbers)) if (c.get() !== "") out.settings[k] = Number(c.get());
    return out;
  };
  const drawChanges = () => {
    const c = collect();
    const rows = [];
    for (const [k, t] of Object.entries(texts)) if (c[k] !== undefined) rows.push([k === "prompt" ? "Description" : t.f.label, k === "prompt" ? "changed" : c[k] || "cleared"]);
    for (const [k, n] of Object.entries(numbers)) if (c.settings[k] !== undefined) rows.push([n.f.label, String(c.settings[k])]);
    changes.replaceChildren(rows.length ? h("ul", { class: "small" }, rows.map(([a, b]) => h("li", {}, h("b", {}, a + ": "), b))) : h("p", { class: "small muted" }, "Nothing changed. The standard settings are used."));
    // Save only lights up once something actually changed.
    if (saveBtn) saveBtn.disabled = !rows.length;
  };
  drawChanges();
  const tags = pool && pool.ok ? (pool.data.tags || []) : [];
  const lockLoras = ((p.loras || {})[doc.type] || []);
  const loraCard = h("div", { class: "card" }, h("b", {}, "Style lock LoRAs"),
    lockLoras.length
      ? [h("p", { class: "small muted" }, "These reach a run when the model setup it uses takes a LoRA."),
        h("ul", { class: "small" }, lockLoras.map((l) => h("li", {}, `${l.name} at ${l.strength}`)))]
      : h("p", { class: "small muted" }, "No LoRAs in the style lock. Add one near the model picker on the Build page."));
  const promptInput = (texts.prompt || {}).input;
  const tagChips = tags.length && promptInput ? h("div", { class: "card" }, h("b", {}, "Tags to use"),
    h("p", { class: "small muted" }, "From this subject and what it links to. Tap one to add it to the description."),
    h("div", { class: "row" }, tags.map((t) => h("button", { class: "chip", title: `from ${t.name}`, onclick: () => {
      if (promptInput.disabled) return;
      if (!promptInput.value.includes(t.tag)) promptInput.value = (promptInput.value.trim() + " " + t.tag).trim();
      drawChanges();
    } }, t.tag)))) : null;
  const err = h("div");
  const save = async () => {
    const r = await post(`/subjects/${sid}/overrides`, collect());
    if (!r.ok) { err.replaceChildren(errorBox(r.data)); return false; }
    toast("Saved for this step");
    return true;
  };
  const then = query.then && s.actions.includes(query.then) && !guarded(sid).includes(query.then) ? query.then : null;
  if (open) {
    saveBtn = h("button", { class: "btn primary full", onclick: async () => {
      if (!(await save())) return;
      if (then) go(`#/s/${sid}/step/${stepId}/do/${then}${query.from ? "?from=" + encodeURIComponent(query.from) : ""}`); else go(back);
    } }, then ? "Save and continue" : "Save");
    drawChanges();
  }
  const node = h("div", {},
    h("p", { class: "small muted" }, `These settings apply to new pictures on ${s.label} for ${doc.name} only.`),
    fields.filter((f) => f.in !== "settings").flatMap((f) => [texts[f.name].el,
      f.name === "prompt" ? tagChips : null, f.name === "negative" ? loraCard : null]),
    h("details", { class: "card" }, h("summary", {}, "More settings"),
      fields.filter((f) => f.in === "settings").map((f) => numbers[f.name].el)),
    h("div", { class: "card" }, h("b", {}, "What changed"), changes),
    err,
    open ? [
      saveBtn,
      h("button", { class: "btn ghost full", onclick: async () => {
        const ok = await choose("Reset to standard?", "Your changes for this step are removed.", [{ label: "Reset", value: true, cls: "primary" }]);
        if (!ok) return;
        const r = await post(`/subjects/${sid}/overrides`, { step: stepId, reset: true });
        if (!r.ok) return showError(r);
        toast("Back to standard"); refresh();
      } }, "Reset to standard")] : h("div", { class: "note-box small" }, "This step is not open right now."),
    details("Details", techRows([["standard description", std.prompt], ["saved", mine.at ? when(mine.at) : "-"], ["saved values", mine]])));
  return { title: `${doc.name}: Adjust ${s.label}`, node, back, tab: "home" };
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
  const adjusted = Object.keys((data.overrides || {})[stepId] || {}).length > 1;
  const err = h("div");
  const run = h("button", { class: "btn primary full", disabled: blocked }, actionLabel(cmd));
  run.onclick = async () => {
    const args = {};
    for (const [k, r] of Object.entries(read)) { const v = r(); if (v !== "" && v !== null && v !== false) args[k] = v; }
    const missing = missingMessage(spec.fields, args);
    if (missing) return err.replaceChildren(errorBox({ error: missing }));
    run.disabled = true;
    const job = await jobs.start(cmd, sid, args, { step: stepId });
    run.disabled = false;
    if (job) go(`#/job/${job.id}`);
  };
  // The run form is the decision point, so it always says which words the
  // run will use and offers the way to change them — not only after the
  // step has been adjusted once (audit F4). The Adjust screen itself only
  // exists for picture steps and the word-driven actions.
  const steered = s.kind === "pictures" && ["generate", "tune", "smooth", "body", "edit", "variant", "icon", "tile"].includes(cmd);
  const node = h("div", {},
    visible, blocked ? h("div", { class: "note-box small" }, gateText(gate)) : null,
    steered ? h("p", { class: "small" }, adjusted ? "Uses your adjusted settings for this step. " : "Uses the standard words for this step. ",
      h("a", { href: `#/s/${sid}/step/${stepId}/adjust` }, "Change them")) : null,
    advanced.length ? h("details", { class: "card details", open: needsAdvanced }, h("summary", {}, "Details"), advanced) : null,
    err, run,
    app.info.simulated ? h("p", { class: "small muted" }, "Practice mode: shows made-up results.") : null);
  return { title: actionLabel(cmd), node, back, tab: "home" };
}
