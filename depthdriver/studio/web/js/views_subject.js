// Subject overview and the step screen. A subject is a row of steps: Start, one per section,
// then Send to the game. Each step is Done only when you approve it, in order.
import { fileUrl, get, post } from "./api.js";
import * as jobs from "./jobs.js";
import { fieldsEditor, schemaEditor } from "./fields.js";
import { app, go, loadSubjects } from "./state.js";
import { loadMarks, markChipButton, markOf, stepNotes } from "./marks.js";
import { closeSheet, errorBox, h, holdable, openSheet, showError, toast, when } from "./ui.js";
import { badge, jobStateKey, stateWord } from "./states.js";
import {
  actionLabel, banners, checkLabel, details, faceOf, finishStep, firstOpenStep, gateText, guarded, human, loadSubject, openEditSheet, primaryFor, reopenStep,
  notReady, PICTURE_STATE, runAction, statusChip, STATUS, techRows, thumb,
} from "./subject_ui.js";

const refresh = () => window.dispatchEvent(new HashChangeEvent("hashchange"));
const typeWord = (t) => human(t).toLowerCase();
const sectionData = (doc, id) => ((doc.sections || {})[id] || {}).data || {};

// The Details fold speaks plainly: how much of the section is filled in,
// never the raw record (the record itself is one tap away in Edit as text).
const sectionSummary = (doc, s) => {
  if (s.kind === "start" || s.kind === "export") return "-";
  const filled = Object.values(sectionData(doc, s.id))
    .filter((v) => v !== "" && v !== null && v !== undefined && !(Array.isArray(v) && !v.length)).length;
  return filled ? `${filled} field${filled === 1 ? "" : "s"} filled in` : "-";
};

// One facet (About, Lines, Tags) on a subject: edit its fields, save only what changed.
function facetBlock(doc, spec, sourceFile) {
  const current = (doc.facets || {})[spec.id];
  const err = h("div");
  if (spec.kind === "list") {
    const area = h("textarea", { rows: 3, placeholder: "One per line" });
    area.value = (Array.isArray(current) ? current : []).join("\n");
    const readTags = () => area.value.split("\n").map((s) => s.trim()).filter(Boolean);
    const saveTags = async () => {
      const r = await post(`/data/${doc.type}/${doc.id}`, { path: spec.id, value: readTags() });
      if (!r.ok) return err.replaceChildren(errorBox(r.data));
      toast("Saved");
      if (r.data.flagged && r.data.flagged.length) toast(`Connected things might need a look: ${r.data.flagged.map((f) => f.name || human(f.id)).join(", ")}`, 4000);
      refresh();
    };
    // Tag suggestions (question 42): a local model proposes, a person accepts.
    // Nothing is saved by asking, and nothing suggested is saved until the
    // ticked ones are added — the add goes through the same save as hand-written tags.
    const sugBox = h("div");
    const suggest = async () => {
      sugBox.replaceChildren(h("p", { class: "small muted" }, "Asking the local model…"));
      const r = await get(`/data/${doc.type}/${doc.id}/tag-suggestions`);
      if (!r.ok) return sugBox.replaceChildren(errorBox(r.data));
      const rows = (r.data.suggestions || []).map((tag) => {
        const box = h("input", { type: "checkbox", checked: true });
        const input = h("input", { type: "text", value: tag, class: "grow" });
        return { box, input, row: h("label", { class: "row" }, box, input) };
      });
      if (!rows.length) return sugBox.replaceChildren(
        h("p", { class: "small muted" }, "The model had no new tags to suggest. You can still write tags by hand above."));
      const addTicked = async () => {
        const picked = rows.filter((x) => x.box.checked).map((x) => x.input.value.trim()).filter(Boolean);
        const merged = [...readTags()];
        for (const tag of picked) if (!merged.includes(tag)) merged.push(tag);
        area.value = merged.join("\n");
        await saveTags();
      };
      sugBox.replaceChildren(
        h("b", {}, "Suggested tags"),
        h("p", { class: "small muted" }, "From a local model, reading what is written about this subject. Tick the ones to keep — you can change the words first. Nothing is saved until you add them."),
        ...rows.map((x) => x.row),
        h("div", { class: "row" },
          h("button", { class: "btn", onclick: addTicked }, "Add the ticked tags"),
          h("button", { class: "btn ghost", onclick: () => sugBox.replaceChildren() }, "Not now")));
    };
    return h("div", { class: "card" }, h("b", {}, spec.label),
      h("p", { class: "small muted" }, "One tag per line. Short words that describe this subject; they are saved with it and go out with the game's data."),
      area, err, h("button", { class: "btn full", onclick: saveTags }, `Save ${spec.label.toLowerCase()}`),
      h("button", { class: "btn full", onclick: suggest }, "Suggest tags"),
      sugBox);
  }
  const ed = schemaEditor(spec.fields, current || {}, { longRows: 8 });
  const saveFields = async () => {
    const values = ed.read();
    let flagged = [];
    for (const [key, value] of Object.entries(values)) {
      if (JSON.stringify(value) === JSON.stringify((current || {})[key])) continue;
      const r = await post(`/data/${doc.type}/${doc.id}`, { path: `${spec.id}.${key}`, value });
      if (!r.ok) return err.replaceChildren(errorBox(r.data));
      if (r.data.flagged && r.data.flagged.length) flagged = r.data.flagged;
    }
    toast("Saved");
    // A description or lore change on a type that opted in flags the things
    // connected to this one; say who, the way a step save does.
    if (flagged.length) toast(`Connected things might need a look: ${flagged.map((f) => f.name || human(f.id)).join(", ")}`, 4000);
    refresh();
  };
  return h("div", { class: "card" }, h("b", {}, spec.label), ed.node,
    spec.id === "lore" && sourceFile ? h("p", { class: "small muted" }, h("a", { href: fileUrl(sourceFile) }, "Original file")) : null,
    err, h("button", { class: "btn full", onclick: saveFields }, `Save ${spec.label.toLowerCase()}`));
}

// Link with a relation the game declares (its targets and values), not a free-text how.
function typedLinkForm(doc, rels) {
  const relSel = h("select", {}, rels.map((r) => h("option", { value: r.id }, human(r.id))));
  const toSel = h("select", {});
  const propsBox = h("div");
  const err = h("div");
  let propInputs = [];
  const draw = () => {
    const rel = rels.find((r) => r.id === relSel.value) || rels[0];
    const pool = (app.subjects || []).filter((s) => s.id !== doc.id && (rel.to || []).includes(s.type));
    toSel.replaceChildren(h("option", { value: "" }, pool.length ? "Pick one" : "None made yet"),
      ...pool.map((s) => h("option", { value: `${s.type}/${s.id}` }, `${s.name} (${typeWord(s.type)})`)));
    propInputs = Object.entries(rel.props || {}).map(([key, kind]) => {
      const input = kind === "bool" ? h("input", { type: "checkbox" }) : h("input", { type: kind === "number" ? "number" : "text" });
      return [key, kind, input, h("label", { class: "field" }, h("span", {}, human(key)), input)];
    });
    propsBox.replaceChildren(...propInputs.map(([, , , el]) => el));
  };
  relSel.addEventListener("change", draw);
  draw();
  const add = async () => {
    if (!toSel.value) return toast("Pick one to link to");
    const rel = rels.find((r) => r.id === relSel.value) || rels[0];
    const props = {};
    for (const [key, kind, input] of propInputs) {
      if (kind === "bool") props[key] = input.checked;
      else if (kind === "number") { if (input.value !== "") props[key] = Number(input.value); }
      else if (input.value.trim()) props[key] = input.value.trim();
    }
    const r = await post(`/data/${doc.type}/${doc.id}/links`, { rel: rel.id, target: toSel.value, props });
    if (!r.ok) return err.replaceChildren(errorBox(r.data));
    toast("Connected"); refresh();
  };
  return h("details", { class: "card" }, h("summary", {}, "Link to something"),
    h("label", { class: "field" }, h("span", {}, "How"), relSel),
    h("label", { class: "field" }, h("span", {}, "What"), toSel),
    propsBox, err, h("button", { class: "btn full", onclick: add }, "Connect"));
}

function linkChip(link) {
  const chip = h("button", { class: "chip link" + (link.missing ? " hard" : "") }, `${human(link.rel)}: ${link.name || human(link.id)}`);
  return holdable(chip, async () => {
    const target = await firstOpenStep(link.id);
    openSheet(
      h("h2", {}, link.name || human(link.id)),
      h("p", { class: "muted" }, `${human(link.rel)} - ${link.type ? typeWord(link.type) : "missing"}`),
      h("div", { class: "list" },
        h("button", { class: "btn primary full", disabled: link.missing, onclick: () => { closeSheet(); go(target.href); } }, "Edit"),
        h("button", { class: "btn full", disabled: link.missing, onclick: () => { closeSheet(); go(`#/s/${link.id}`); } }, "Open it"),
        h("button", { class: "btn ghost full", onclick: closeSheet }, "Close")),
    );
  }, () => { if (!link.missing) go(`#/s/${link.id}`); });
}

// One step row (§7.2): the step's own thumbnail — the picture the chain
// currently holds for it — its name, and its state as the canonical word
// (§4) on a badge (§6). A locked step carries no explanation here: what
// unlocks it is said when the row is tapped, on the step's own screen,
// and only there. A stale step's word is Out of date (§3: a result whose
// inputs changed), whatever its status underneath.
const STEP_BADGE = { done: "done", needs_ok: "needs_ok", in_progress: "in_progress", not_started: "not_started" };

function stepRow(sid, s, i) {
  const locked = !s.available && s.status !== "done" && s.status !== "bypassed";
  const row = h("a", { class: "item step-row" + (locked ? " locked" : ""), href: `#/s/${sid}/step/${s.id}` },
    s.preview ? h("img", { class: "step-thumb", src: fileUrl(s.preview), alt: "", loading: "lazy" })
      : h("span", { class: "num st-" + (locked ? "locked" : s.status) }, s.status === "done" ? "✓" : String(i + 1)),
    h("div", { class: "grow" }, h("b", {}, s.label),
      h("small", {}, s.status === "bypassed" ? "Switched off on this subject" : s.pending ? `${s.pending} picture${s.pending === 1 ? "" : "s"} waiting` : "")),
    s.job ? badge("running") : s.stale ? badge("out_of_date")
      : s.status === "bypassed" ? badge("unknown", "Switched off") : badge(STEP_BADGE[s.status] || "unknown"));
  // A long press offers Edit to this step; a normal tap still opens it.
  return holdable(row, () => openEditSheet(s.label, human(sid), `#/s/${sid}/step/${s.id}`));
}

// Steps grouped under their stage headings (the chain model, Part 7). The flat
// numbering stays, so "Step 3" still means the third step. Each group is a
// wrapper so the desktop layout can draw the groups as one pipeline (§8).
function stageGroups(sid, steps) {
  const groups = [];
  for (const [i, s] of steps.entries()) {
    const last = groups[groups.length - 1];
    if (last && last.stage === s.stage) last.rows.push([s, i]);
    else groups.push({ stage: s.stage, label: s.stage_label || s.stage, rows: [[s, i]] });
  }
  return groups.map((g) => h("div", { class: "stage-group" }, h("h4", { class: "stage" }, g.label),
    h("div", { class: "list" }, g.rows.map(([s, i]) => stepRow(sid, s, i)))));
}

// S9: per-step previews on or off for this subject (a test-run view; nothing new is made).
function previewToggle(sid, info) {
  const box = h("input", { type: "checkbox" });
  box.checked = !!(info && info.preview);
  box.onchange = async () => {
    const r = await post(`/subjects/${sid}/preview`, { on: box.checked });
    if (!r.ok) { box.checked = !box.checked; return showError(r); }
    refresh();
  };
  return h("label", { class: "check card" }, box, h("span", {}, h("b", {}, "Step previews"),
    h("small", { class: "help" }, " Shows the picture the chain holds after each step, like a test run. Nothing new is made.")));
}

const paramText = (params) => Object.entries(params || {}).map(([k, v]) => `${k} = ${Array.isArray(v) ? v.join(", ") : v}`).join("\n");

function parseParams(text, current) {
  const out = {};
  for (const line of String(text || "").split("\n")) {
    const t = line.trim();
    if (!t) continue;
    const at = t.indexOf("=");
    if (at < 0) continue;
    const key = t.slice(0, at).trim();
    let val = t.slice(at + 1).trim();
    const was = (current || {})[key];
    if (Array.isArray(was)) val = val ? val.split(",").map((x) => x.trim()).filter(Boolean) : [];
    else if (typeof was === "number") val = Number(val);
    else if (typeof was === "boolean") val = val === "true";
    out[key] = val;
  }
  return out;
}

// "Change the steps": the editor for a subject's own chain (S5 edits, S8 linked
// settings). Every control rewrites the subject's list of changes and saves it;
// the server checks the list against the chain and refuses in plain words.
function stepsEditor(sid, data) {
  const info = data.chain_info || { edits: [], base: [], kinds: [], marked: [] };
  const marked = new Set(info.marked || []);
  const working = data.steps.filter((s) => !["start", "export"].includes(s.id));
  const byId = Object.fromEntries(data.steps.map((s) => [s.id, s]));
  const err = h("div");
  const save = async (next) => {
    const r = await post(`/subjects/${sid}/chain`, { edits: next });
    if (!r.ok) return err.replaceChildren(errorBox(r.data));
    toast("Steps saved"); refresh();
  };
  const edits = () => JSON.parse(JSON.stringify(info.edits || []));
  const without = (list, pred) => list.filter((e) => !pred(e));
  const act = (fn) => () => save(fn(edits()));

  const rowFor = (s, i) => {
    const kids = [h("div", { class: "row between" },
      h("b", {}, s.label),
      h("span", { class: "chip" }, marked.has(s.id) ? "Needs your OK" : "Flows through")),
      h("p", { class: "small muted" }, [s.source === "pack" ? "From the style pack" : s.source === "added" ? "Added on this subject" : null,
        s.bypassed ? "Switched off" : null].filter(Boolean).join(" - ") || s.stage_label || "")];
    // The row's everyday controls are two chevrons; the rest lives under More,
    // so a page of steps is a page of compact rows, not a wall of grey buttons.
    const more = [
      s.bypassed
        ? h("button", { class: "btn full", onclick: act((l) => without(l, (e) => e.op === "bypass" && e.step === s.id)) }, "Switch on")
        : h("button", { class: "btn full", onclick: act((l) => [...l, { op: "bypass", step: s.id }]) }, "Switch off"),
      h("button", { class: "btn full", onclick: act((l) => s.source === "added"
          ? without(l, (e) => e.step === s.id || e.with === s.id)
          : [...without(l, (e) => e.op === "bypass" && e.step === s.id), { op: "remove", step: s.id }]) }, "Take out"),
    ];
    if (!s.link) {
      const linkSel = h("select", {}, h("option", { value: "" }, "Take settings from a step"),
        working.filter((x) => x.id !== s.id && !x.link).map((x) => h("option", { value: x.id }, x.label)));
      more.push(h("label", { class: "field" }, h("span", {}, "Settings come from"), linkSel),
        h("button", { class: "btn full", onclick: () => { if (linkSel.value) save([...edits(), { op: "link", step: s.id, with: linkSel.value }]); else toast("Pick a step first"); } }, "Link settings"));
    }
    kids.push(h("div", { class: "row" },
      i > 0 ? h("button", { class: "btn tiny", "aria-label": "Move up", onclick: act((l) => [...l, { op: "move", step: s.id, to: working[i - 1].id }]) }, "↑") : null,
      i < working.length - 1 ? h("button", { class: "btn tiny", "aria-label": "Move down", onclick: act((l) => [...l, { op: "move", step: s.id, to: i + 2 < working.length ? working[i + 2].id : null }]) }, "↓") : null,
      h("details", { class: "more-fold" }, h("summary", {}, "More"), h("div", { class: "list" }, more))));
    if (s.link) {
      kids.push(h("p", { class: "small" }, `Takes its settings from ${byId[s.link] ? byId[s.link].label : s.link}.`),
        h("button", { class: "btn full", onclick: act((l) => [...l, { op: "unlink", step: s.id }]) }, "Use its own settings"));
    } else {
      // Settings are labelled fields, like everywhere else in the studio; the
      // raw name = value text stays available under Edit as text. A step with
      // no settings yet folds the whole block into one row — a page of steps
      // was mostly empty-settings blocks before it did.
      const ed = fieldsEditor(s.params || {}, {});
      const area = h("textarea", { rows: 3, placeholder: "No settings" });
      area.value = paramText(s.params);
      const saveBtn = h("button", { class: "btn full", onclick: act((l) => [...without(l, (e) => e.op === "params" && e.step === s.id),
        { op: "params", step: s.id, params: ed.read() }]) }, "Save settings");
      const textFold = h("details", { class: "card details" }, h("summary", {}, "Edit as text"),
        h("label", { class: "field" }, h("span", {}, "Settings, one per line as name = value"), area),
        h("button", { class: "btn full", onclick: act((l) => [...without(l, (e) => e.op === "params" && e.step === s.id),
          { op: "params", step: s.id, params: parseParams(area.value, s.params) }]) }, "Save the text"));
      if (Object.keys(s.params || {}).length) kids.push(ed.node, saveBtn, textFold);
      else kids.push(h("details", { class: "more-fold" }, h("summary", {}, "Settings: none — Add"), ed.node, saveBtn, textFold));
    }
    return h("div", { class: "card step-edit" }, ...kids);
  };

  const current = new Set(working.map((s) => s.id));
  const removed = (info.base || []).filter((b) => !["start", "export"].includes(b.id) && !current.has(b.id));
  const taken = new Set([...current, ...(info.base || []).map((b) => b.id)]);
  const kindSel = h("select", {}, h("option", { value: "" }, "Pick a kind"),
    (info.kinds || []).map((k) => h("option", { value: k.id }, k.label)));
  const posSel = h("select", {}, h("option", { value: "" }, "At the end"),
    working.map((s) => h("option", { value: s.id }, `Before ${s.label}`)));
  const nameIn = h("input", { type: "text" });
  // The Name starts as the chosen kind's own label, in words; the step's id is
  // made from the name when the step is added. Kind starts unpicked, so no
  // step is ever added as a kind nobody chose, and a name the person typed is
  // never overwritten by picking another kind.
  let autoName = "";
  const suggest = () => {
    const kind = (info.kinds || []).find((k) => k.id === kindSel.value);
    if (!kind) return;
    if (!nameIn.value.trim() || nameIn.value === autoName) { nameIn.value = kind.label; autoName = kind.label; }
  };
  kindSel.addEventListener("change", suggest);
  const compiled = h("div");
  const compile = async () => {
    const r = await post(`/subjects/${sid}/compile`, {});
    if (!r.ok) return compiled.replaceChildren(errorBox(r.data));
    const words = [];
    if (r.data.steps.length) words.push(`Put together: ${r.data.steps.map((s) => s.label).join(", ")}.`);
    if (r.data.ops.length) words.push(`Staying as their own steps: ${r.data.ops.map((s) => s.label).join(", ")}.`);
    if (r.data.missing.length) words.push(`Not saved yet, so left out: ${r.data.missing.map((s) => s.label).join(", ")}.`);
    compiled.replaceChildren(h("p", { class: "small" }, words.join(" ")));
  };
  return h("details", { class: "card" }, h("summary", {}, "Change the steps"),
    h("p", { class: "small muted" }, "Your own version of this subject's steps. A step with a mark on it needs your OK before the next step; a step without one flows through."),
    ...working.map(rowFor),
    removed.length ? [h("h4", {}, "Taken out"), ...removed.map((b) => h("div", { class: "row between" },
      h("span", {}, b.label),
      h("button", { class: "btn", onclick: act((l) => without(l, (e) => e.op === "remove" && e.step === b.id)) }, "Put back")))] : null,
    h("h4", {}, "Add a step"),
    h("label", { class: "field" }, h("span", {}, "Kind"), kindSel),
    h("label", { class: "field" }, h("span", {}, "Name"), nameIn,
      h("span", { class: "small muted" }, "A short name for this step in the list. It starts as the kind's name — change it if this step needs its own.")),
    h("label", { class: "field" }, h("span", {}, "Where"), posSel),
    h("button", { class: "btn full", onclick: () => {
      if (!kindSel.value) return toast("Pick a kind first");
      const words = nameIn.value.trim();
      if (!words) return toast("Give the step a name");
      const base = words.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "step";
      let n = 2, id = base;
      while (taken.has(id)) { id = `${base}-${n}`; n += 1; }
      save([...edits(), { op: "insert", step: id, kind: kindSel.value, to: posSel.value || null, label: words }]);
    } }, "Add the step"),
    h("h4", {}, "One workflow"),
    h("p", { class: "small muted" }, "Put the steps that run as workflows together into one workflow for this subject. The steps stay separate too, and run one by one as usual."),
    h("button", { class: "btn full", onclick: compile }, "Put the steps together"),
    compiled, err,
    (info.edits || []).length ? h("button", { class: "btn ghost full", onclick: () => save([]) }, "Start over with the usual steps") : null);
}

// ---- overview ----------------------------------------------------------------------

// The subject page's doors (About, Lines, Links, the record) remember
// whether the reader left them open, per subject — saving a facet or
// adding a link re-renders the page, and the reader's place survives the
// shift (§8). A door's summary carries what decides whether to open it
// (§6): what is inside, or how much of it there is.
const doorOpen = {};

function door(sid, id, summary, ...children) {
  // The record door also wears the plain "details" class: it holds the
  // machine record (paths, ids), the one place machine text is allowed
  // to sit folded away — the same class the old Details fold wore.
  const el = h("details", { class: "card door" + (id === "record" ? " details" : ""), "data-door": id, open: doorOpen[`${sid}:${id}`] ? true : undefined },
    h("summary", {}, summary), h("div", { class: "door-body" }, ...children));
  el.addEventListener("toggle", () => { doorOpen[`${sid}:${id}`] = el.open; });
  return el;
}

// The current step, expanded in place at the top of the subject page
// (§7.2): its waiting pictures and its primary action. The current step
// IS the top of the page — there is no separate Continue button. Start
// and Send carry their whole work in their panels, so those panels are
// the expansion; a locked step says what unlocks it, here as on its own
// screen.
export function currentStepCard(data, s, next, name) {
  const sid = data.subject.id;
  const kids = [h("div", { class: "eyebrow" }, name ? `${name} · current step` : "Current step"), h("div", { class: "t-title" }, s.label)];
  if (!s.available && s.status !== "done") {
    kids.push(h("p", { class: "muted" }, `Finish ${s.blocked_by_label} first — steps are approved in order.`),
      h("a", { class: "btn primary full", href: `#/s/${sid}/step/${s.blocked_by}` }, `Go to ${s.blocked_by_label}`));
    return h("div", { class: "card current-step" }, ...kids);
  }
  if (s.kind === "start") {
    kids.push(startPanel(data, s));
    const primary = primaryFor(data, s, next);
    if (primary) kids.push(h("button", { class: "btn primary full", style: { marginTop: "12px" }, onclick: () => primary.run() }, primary.label));
    return h("div", { class: "card current-step" }, ...kids);
  }
  if (s.kind === "export") {
    kids.push(exportPanel(data, s));
    return h("div", { class: "card current-step" }, ...kids);
  }
  const waiting = (data.stills || []).filter((x) => x.step === s.id && x.state === "pending");
  if (waiting.length) kids.push(h("div", { class: "thumbs", style: { marginTop: "10px" } }, waiting.map((x) => thumb(x, sid, s.id))));
  const primary = primaryFor(data, s, next);
  let opened = false;
  if (primary && primary.label === "Approve this step" && !s.can_finish) {
    // Approving needs the step's own screen — its form, its blockers
    // stated in place (§7.3). From here the honest act is opening it.
    kids.push(h("a", { class: "btn primary full", style: { marginTop: "12px" }, href: `#/s/${sid}/step/${s.id}` }, `Open ${s.label}`));
    opened = true;
  } else if (primary) {
    kids.push(h("button", { class: "btn primary full", style: { marginTop: "12px" }, onclick: () => primary.run() }, primary.label));
  }
  if (!opened) kids.push(h("a", { class: "item open-step", href: `#/s/${sid}/step/${s.id}` },
    h("div", { class: "grow" }, h("b", {}, `Open ${s.label}`), h("small", {}, "The step's own screen — its fields and its other actions"))));
  return h("div", { class: "card current-step" }, ...kids);
}

export async function subject({ params }) {
  const sid = params[0];
  const res = await loadSubject(sid);
  if (!res.ok) return { title: "Not found", node: errorBox(res.data), back: "#/" };
  if (!app.subjects) await loadSubjects();
  const data = res.data;
  const { subject: doc, links, stills, steps, facets, relations, source_file, chain_info } = data;
  const done = steps.filter((s) => s.status === "done").length;
  const currentIdx = steps.findIndex((s) => s.status !== "done" && s.status !== "bypassed");
  const current = currentIdx >= 0 ? steps[currentIdx] : null;
  const unsorted = stills.filter((s) => !s.step);
  const linkTo = h("select", {}, h("option", { value: "" }, "Pick one"), (app.subjects || []).filter((s) => s.id !== sid).map((s) => h("option", { value: s.id }, `${s.name} (${typeWord(s.type)})`)));
  const rel = h("input", { type: "text", placeholder: "How they connect, e.g. wears, drops, talks to" });
  const addLink = async () => {
    if (!linkTo.value || !rel.value.trim()) return toast("Pick one and say how they connect");
    const r = await post(`/subjects/${sid}/links`, { rel: rel.value.trim(), to: linkTo.value });
    if (!r.ok) return showError(r);
    toast("Connected"); refresh();
  };
  const linkForm = (relations || []).length ? typedLinkForm(doc, relations)
    : h("details", { class: "card" }, h("summary", {}, "Connect to something"), h("label", { class: "field" }, h("span", {}, "What"), linkTo),
      h("label", { class: "field" }, h("span", {}, "How"), rel), h("button", { class: "btn full", onclick: addLink }, "Connect"));
  // Facets split the way they always have: About holds the facets that are
  // not tables (description, lore, tags), Lines the table facets. They are
  // doors at the bottom of the page now (§7.2), not tabs between the user
  // and the work; a door with nothing behind it is not shown.
  const allFacets = facets || [];
  const lineFacets = allFacets.filter((f) => (f.fields || []).some((x) => x.kind === "table"));
  const aboutFacets = allFacets.filter((f) => !lineFacets.includes(f));
  const face = faceOf(data);
  // The standing line (§7.2): name and type ride the header; this line says
  // where the subject stands — which step of how many, and what is true of
  // it — in canonical words, once. (The old header card restated the same
  // count as a bar; the fraction lives here and on the Home card, computed
  // from the same steps.)
  const clause = !current ? null
    : current.pending ? `${current.pending} picture${current.pending === 1 ? "" : "s"} waiting`
    : current.job ? "running" : "ready to run";
  const standing = current ? `Step ${currentIdx + 1} of ${steps.length} — ${current.label}, ${clause}`
    : done === steps.length ? `All ${steps.length} steps done` : `${done} of ${steps.length} steps done`;
  const node = h("div", { class: "subject-page" },
    h("div", { class: "card subj-head" },
      h("div", { class: "row" },
        face ? h("img", { class: "subject-face", src: fileUrl(face.path, face.mtime), alt: "" }) : null,
        h("div", { class: "grow" },
          h("div", { class: "small muted" }, human(doc.type)),
          h("div", { class: "t-title" }, standing)))),
    h("div", { class: "subj-banners" }, banners(doc, null, refresh)),
    current ? currentStepCard(data, current, steps[currentIdx + 1])
      : done === steps.length ? h("p", { class: "ok-text" }, "Every step is done.") : null,
    h("div", { class: "steps-section" },
      h("h3", {}, "Steps"),
      h("div", { class: "steps-groups" }, stageGroups(sid, steps))),
    unsorted.length ? h("div", { class: "unsorted-section" },
      h("h3", {}, "Pictures not on a step yet"),
      h("p", { class: "small muted" }, "Open one to put it on a step."),
      h("div", { class: "thumbs" }, unsorted.map((s) => thumb(s, sid, null)))) : null,
    previewToggle(sid, chain_info),
    stepsEditor(sid, data),
    aboutFacets.length ? door(sid, "about", `About — ${aboutFacets.map((f) => f.label).join(", ")}`,
      aboutFacets.map((spec) => facetBlock(doc, spec, source_file))) : null,
    lineFacets.length ? door(sid, "lines", `Lines — ${lineFacets.map((f) => f.label).join(", ")}`,
      lineFacets.map((spec) => facetBlock(doc, spec, source_file))) : null,
    door(sid, "links", links.length ? `Links — ${links.length} connected` : "Links — nothing connected yet",
      links.length ? h("div", { class: "row" }, links.map(linkChip)) : h("p", { class: "muted" }, "Nothing yet."),
      linkForm),
    door(sid, "record", "The record", techRows([["id", doc.id], ["type", doc.type], ["file", `${app.info.store_root}/${doc.type}/${doc.id}.json`],
      ...(doc.scenario ? [["from scenario", data.scenario_label ? `${data.scenario_label} (${doc.scenario})` : doc.scenario]] : []), ["sent to the game", doc.exported_at ? when(doc.exported_at) : "never"], ["redo flags", doc.dirty.hard.length ? doc.dirty.hard.map((r) => human(r)).join(", ") : "none"], ["look flags", doc.dirty.soft.map((f) => `${f.source}:${f.reason}`)]])));
  return { title: doc.name, node, back: `#/type/${doc.type}`, tab: "home" };
}

export const jobWord = (s) => stateWord(jobStateKey(s));

// ---- step screen -------------------------------------------------------------------
export async function step({ params }) {
  const [sid, stepId] = params;
  const res = await loadSubject(sid);
  if (!res.ok) return { title: "Not found", node: errorBox(res.data), back: "#/" };
  const data = res.data;
  if (!app.subjects) await loadSubjects();
  await loadMarks();
  const { subject: doc, steps } = data;
  const idx = steps.findIndex((s) => s.id === stepId);
  if (idx < 0) return { title: doc.name, node: errorBox({ error: "This step is not part of this subject." }), back: `#/s/${sid}` };
  const s = steps[idx];
  const next = steps[idx + 1];
  const locked = !s.available && s.status !== "done";
  const readOnly = s.status === "done";
  const head = h("div", { class: "step-head" },
    h("div", { class: "row between" }, h("span", { class: "small muted" }, `Step ${idx + 1} of ${steps.length}`), s.job ? badge("running") : statusChip(s)),
    h("div", { class: "dots" }, steps.map((x, i) => h("a", { class: "dot st-" + (!x.available && x.status !== "done" ? "locked" : x.status) + (i === idx ? " here" : ""), href: `#/s/${sid}/step/${x.id}`, "aria-label": x.label, style: `--i:${i}` }))));
  if (locked) {
    const node = h("div", {}, head,
      h("div", { class: "card locked-card" }, h("b", {}, `Finish ${s.blocked_by_label} first`),
        h("p", { class: "muted" }, "Steps are approved in order. This one opens when every step before it is done."),
        h("a", { class: "btn primary full", href: `#/s/${sid}/step/${s.blocked_by}` }, `Go to ${s.blocked_by_label}`)));
    return { title: `${doc.name}: ${s.label}`, node, back: `#/s/${sid}`, tab: "home" };
  }

  let body, beforeFinish = null;
  if (s.kind === "start") body = startPanel(data, s);
  else if (s.kind === "export") body = exportPanel(data, s);
  if (s.kind === "fields" || s.kind === "pictures") {
    const ed = sectionEditor(doc, s, readOnly, data.stills.some((x) => x.step === s.id && x.state === "pending"));
    beforeFinish = ed.save;
    body = [s.open_question ? h("div", { class: "note-box small" }, h("b", {}, "Still to decide: "), s.open_question) : null,
      s.kind === "pictures" || data.stills.some((x) => x.step === s.id) ? picturesPanel(data, s, readOnly) : null, ed.node];
  }

  const primary = primaryFor(data, s, next);
  const primaryBtn = primary ? h("button", { class: "btn primary full", onclick: async () => {
    if (primary.label === "Approve this step") return finishStep(sid, s, beforeFinish);
    primary.run();
  } }, primary.label) : null;

  const more = [];
  if (!readOnly) {
    // The step's actions live in one list only — the "Does it work?" card below,
    // where a row runs the action and its mark chip marks it. This fold keeps the
    // things that are not markable actions.
    if (PROMPTED.some((a) => s.actions.includes(a))) more.push(h("a", { class: "item", href: `#/s/${sid}/step/${s.id}/adjust` }, h("div", { class: "grow" }, h("b", {}, "Adjust how pictures are made"),
      Object.keys(data.overrides[s.id] || {}).length > 1 ? h("small", {}, "Adjusted for this step") : null)));
    if (s.kind !== "export" && s.kind !== "start" && primary?.label !== "Approve this step") {
      more.push(h("button", { class: "item", onclick: () => finishStep(sid, s, beforeFinish), disabled: !s.can_finish && s.finish_blocker !== "fields" && s.finish_blocker !== "empty" },
        h("div", { class: "grow" }, h("b", {}, "Approve this step"), !s.can_finish && s.finish_message ? h("small", {}, s.finish_message) : null)));
    }
  } else if (s.available) {
    more.push(h("button", { class: "item", onclick: () => reopenStep(sid, s) }, h("div", { class: "grow" }, h("b", {}, s.id === "export" ? "Reopen to send again" : "Reopen this step"),
      h("small", {}, "Lets you change it again."))));
  }

  const node = h("div", {}, head,
    banners(doc, s, refresh),
    readOnly ? h("div", { class: "note-box small" }, `Approved ${when(s.done_at)}. Reopen it to change it.`) : null,
    primaryBtn,
    !readOnly && s.available && TUNABLE.some((a) => s.actions.includes(a)) ? autotuneRow(sid, s) : null,
    more.length ? h("details", { class: "card more" }, h("summary", {}, "More actions"), h("div", { class: "list" }, more)) : null,
    body,
    s.preview ? h("div", { class: "card" }, h("b", {}, "Picture after this step"), h("img", { class: "big-img", src: fileUrl(s.preview) })) : null,
    marksCard(doc, s, data, primary, readOnly),
    next ? h("a", { class: "btn ghost full", href: `#/s/${sid}/step/${next.id}`, style: { marginTop: "12px" } }, `Next: ${next.label}`) : null,
    details("Details", techRows([["step", s.id], ["kind", s.kind], ["actions", s.actions.map(actionLabel).join(", ") || "-"],
      ["not set up", (s.not_ready || []).map(actionLabel).join(", ") || "-"], ["status", STATUS[s.status] || s.status],
      ["approved", s.done_at ? when(s.done_at) : "-"], ["section data", sectionSummary(doc, s)]])));
  return { title: `${doc.name}: ${s.label}`, node, back: `#/s/${sid}`, tab: "home" };
}

// One list for the step's actions: tap a row to run the action, tap its mark to say
// whether it works. This is the only list of actions on the page — the step used to
// list the same actions twice, once to run and once to mark, with no word about why.
// The card is titled by the making and stands open: running an action again is the
// playful door on this page, not something to unfold. On an approved step the rows
// offer the mark only; running waits for a reopen.
function marksCard(doc, s, data, primary, readOnly) {
  const key = `${doc.type}/${s.id}`;
  const sid = doc.id;
  const acts = s.actions.filter((cmd) => !guarded(sid).includes(cmd) && cmd !== "export"
    && !(primary && primary.label === actionLabel(cmd)));
  const broken = acts.filter((cmd) => markOf("actions", `${key}/${cmd}`).state === "broken").length;
  const notes = markOf("steps", key).notes.length;
  const summary = [broken ? `${broken} broken` : null, notes ? `${notes} note${notes === 1 ? "" : "s"}` : null].filter(Boolean).join(", ");
  const rowFor = (cmd) => {
    const gate = (cmd === "body" || cmd === "mesh") ? data.gates[cmd] : null;
    const gateLine = gate && !gate.ok ? h("small", {}, gateText(gate)) : null;
    if (notReady(s, cmd)) {
      return h("div", { class: "item" }, h("div", { class: "grow" }, h("b", {}, actionLabel(cmd))), h("span", { class: "chip locked" }, "Not set up yet"));
    }
    const chip = markChipButton({ scope: "actions", key: `${key}/${cmd}`, title: actionLabel(cmd),
      about: `${actionLabel(cmd)} on ${s.label} for every ${human(doc.type).toLowerCase()}.`, onChange: refresh });
    if (readOnly) {
      return h("div", { class: "item" }, h("div", { class: "grow" }, h("b", {}, actionLabel(cmd)), gateLine), chip);
    }
    return h("div", { class: "item" },
      h("a", { class: "grow", href: gate && !gate.ok ? undefined : `#/s/${sid}/step/${s.id}/do/${cmd}`, style: { color: "inherit", textDecoration: "none" } },
        h("b", {}, actionLabel(cmd)), gateLine),
      chip);
  };
  return h("details", { class: "card marks-card", open: true },
    h("summary", {}, "Make more" + (summary ? ` (${summary})` : "")),
    h("p", { class: "small muted" }, readOnly
      ? "This step is approved, so these run again once it is reopened. You can still tap a mark to say whether each one works."
      : "Tap an action to run it — make more, or try a different one. Tap its mark to say whether it works — things with no mark still run, and Broken ones go to the top of the Build list."),
    acts.length ? h("div", { class: "list" }, acts.map(rowFor)) : h("p", { class: "small muted" }, "Nothing on this step runs yet."),
    h("h3", {}, "Notes on this step"),
    stepNotes(key));
}

const PROMPTED = ["generate", "tune", "smooth", "body", "edit", "variant", "icon", "tile"];
const TUNABLE = ["generate", "variant", "icon", "tile"];

function autotuneRow(sid, s) {
  const box = h("input", { type: "checkbox" });
  box.checked = !!s.autotune;
  box.onchange = async () => {
    const r = await post(`/subjects/${sid}/steps/${s.id}`, { action: "autotune", on: box.checked });
    if (!r.ok) { box.checked = !box.checked; return showError(r); }
    toast(box.checked ? "New pictures will be checked on their own" : "New pictures will come straight to you");
  };
  return h("label", { class: "check card" }, box, h("span", {}, h("b", {}, "Check new pictures on their own"),
    h("small", { class: "help" }, " After a job makes pictures here, each new one is checked and retried until it passes. Off: pictures come straight to you.")));
}

function sectionEditor(doc, s, readOnly, foldWhileWaiting = false) {
  const sid = doc.id;
  const nameIn = h("input", { type: "text", value: doc.name, disabled: readOnly });
  let lastSaved = JSON.stringify({ d: sectionData(doc, s.id), n: doc.name });
  const err = h("div");
  let saving = false;
  async function save() {
    if (readOnly) return true;
    const next = ed.read();
    const body = { data: next };
    if (s.id === "details") {
      if (!nameIn.value.trim()) { err.replaceChildren(errorBox({ error: "Give it a name first." })); return false; }
      body.name = nameIn.value.trim();
    }
    const snap = JSON.stringify({ d: next, n: body.name || doc.name });
    if (snap === lastSaved) return true;
    if (saving) return false;
    saving = true;
    const r = await post(`/subjects/${sid}/sections/${s.id}`, body);
    saving = false;
    if (!r.ok) { err.replaceChildren(errorBox(r.data)); return false; }
    err.replaceChildren(); lastSaved = snap; ed.syncRaw();
    toast("Saved");
    if (r.data.flagged && r.data.flagged.length) toast(`Connected things might need a look: ${r.data.flagged.map((f) => f.name || human(f.id)).join(", ")}`, 4000);
    return true;
  }
  const ed = (s.fields || []).length ? schemaEditor(s.fields, sectionData(doc, s.id), { readOnly, onChange: () => save() })
    : fieldsEditor(sectionData(doc, s.id), { readOnly, onChange: () => save() });
  if (!readOnly) {
    app.beforeLeave = save;
    const onHide = () => { if (document.hidden) save(); };
    document.addEventListener("visibilitychange", onHide);
    app.cleanup = () => document.removeEventListener("visibilitychange", onHide);
    if (s.id === "details") nameIn.addEventListener("change", save);
  }
  const inner = [
    s.id === "details" ? h("label", { class: "field" }, h("span", {}, "Name"), nameIn) : null,
    ed.node, err,
    h("details", { class: "card details" }, h("summary", {}, "Edit as text"), ed.details),
    readOnly ? null : h("p", { class: "small muted" }, "Changes save on their own.")];
  // While a picture waits for its OK, the waiting picture and the actions are
  // the step's work and the form is its settings: the form folds behind its
  // own heading, so it stops standing between the two.
  const node = foldWhileWaiting
    ? h("details", { class: "card" }, h("summary", {}, "What the game needs"), ...inner)
    : h("div", {}, s.kind === "pictures" ? h("h3", {}, "What the game needs") : null, ...inner);
  return { node, save };
}

// A sound on its step: playable in place, with its state and a way through to
// the review screen where the verdict is given. A picture auditions itself in
// the grid; a sound needs its player, so it gets a row of its own.
function soundRow(x, sid, step) {
  const where = `#/s/${sid}/step/${step}/pic?path=${encodeURIComponent(x.path)}`;
  return h("div", { class: "sound-row" },
    h("audio", { controls: true, src: fileUrl(x.path, x.mtime), style: { width: "100%" } }),
    h("div", { class: "row between" },
      badge(x.state, PICTURE_STATE[x.state], "tag"),
      h("a", { href: where }, "Open to review")));
}

function picturesPanel(data, s, readOnly) {
  const sid = data.subject.id;
  const mine = data.stills.filter((x) => x.step === s.id);
  const group = (state, title) => {
    const rows = mine.filter((x) => x.state === state);
    if (!rows.length) return null;
    const pics = rows.filter((x) => x.kind !== "sound");
    const parts = [
      pics.length ? h("div", { class: "thumbs" }, pics.map((x) => thumb(x, sid, s.id))) : null,
      ...rows.filter((x) => x.kind === "sound").map((x) => soundRow(x, sid, s.id)),
    ];
    return state === "hidden" ? h("details", { class: "card" }, h("summary", {}, `${title} (${rows.length})`), ...parts) : [h("h3", {}, `${title} (${rows.length})`), ...parts];
  };
  const checks = data.reviews.filter((r) => mine.some((m) => m.path === r.image || (r.image && m.path.endsWith(r.image))));
  const gate = s.actions.includes("body") ? data.gates.body : null;
  const emptyWords = s.needs.includes("clips") ? "No animations on this step yet."
    : s.needs.includes("panels") ? "No panel pictures on this step yet."
    : s.kind !== "pictures" && s.actions.includes("sound") ? "No sounds on this step yet."
    : "No pictures on this step yet.";
  return h("div", {},
    gate && !gate.ok && !readOnly ? h("div", { class: "note-box small" }, "To build the 3D body: " + gateText(gate)) : null,
    mine.length ? [group("pending", "Waiting for your OK"), group("approved", "Approved"), group("rejected", "Rejected"), group("hidden", "Hidden")]
      : h("p", { class: "muted" }, emptyWords),
    checks.length ? h("details", { class: "card" }, h("summary", {}, `Check results (${checks.length})`), checks.map(checkCard)) : null);
}

export function checkCard(r) {
  const failed = r.checks.filter((c) => c.pass === false || c.ok === false || c.result === "fail");
  return h("div", { class: "check-card" },
    h("b", {}, failed.length ? `${failed.length} of ${r.checks.length} checks did not pass` : `All ${r.checks.length} checks passed`),
    failed.length ? h("ul", { class: "small" }, failed.map((c) => h("li", {}, h("b", {}, checkLabel(c, r.clauses || {})), c.reason ? ` — ${c.reason}` : ""))) : null,
    (r.notProven || []).length ? h("details", { class: "details" }, h("summary", {}, "What this does not prove"),
      h("ul", { class: "small" }, r.notProven.map((t) => h("li", {}, t)))) : null);
}

function startPanel(data, s) {
  const doc = data.subject;
  const sid = doc.id;
  const ref = (doc.studio || {}).reference;
  const ing = ref && ref.ingest;
  if (s.status === "done") {
    return h("div", { class: "card" }, ref ? h("p", {}, "Started from a reference picture.") : h("p", {}, "Started without a reference picture."),
      ref && ref.path ? h("img", { class: "big-img", src: fileUrl(ref.path) }) : null);
  }
  let mode = "upload";
  const err = h("div");
  const file = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp" });
  const url = h("input", { type: "url" });
  const box = h("div");
  const seg = h("div", { class: "seg" });
  const modes = [["upload", "From this phone"], ["url", "Picture link"], ["post", "X post"]];
  const draw = () => {
    seg.replaceChildren(...modes.map(([m, l]) => h("button", { class: m === mode ? "on" : "", onclick: () => { mode = m; draw(); } }, l)));
    url.placeholder = mode === "post" ? "https://x.com/NAME/status/ID" : "https://.../picture.png";
    box.replaceChildren(mode === "upload" ? file : url);
  };
  draw();
  const store = async () => {
    let payload;
    if (mode === "upload") {
      const f = file.files[0];
      if (!f) return toast("Pick a picture");
      const b64 = await new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = bad; r.readAsDataURL(f); });
      payload = { kind: "upload", filename: f.name, data: b64 };
    } else payload = { kind: mode, value: url.value.trim() };
    const r = await post(`/subjects/${sid}/reference`, payload);
    if (!r.ok) return err.replaceChildren(errorBox(r.data));
    toast("Reference saved"); refresh();
  };
  return h("div", {},
    ref ? h("div", { class: "card" }, h("b", {}, "Reference picture"), ref.path ? h("img", { class: "big-img", src: fileUrl(ref.path) }) : h("p", { class: "muted" }, "Saved as a link."),
      h("button", { class: (ing ? "btn" : "btn primary") + " full", onclick: () => runAction(sid, "start", "reference", {}) }, ing ? "Read it again" : actionLabel("reference"))) : null,
    ing ? h("div", { class: "card" }, h("b", {}, "What it shows"), h("p", {}, ing.description),
      ing.base && ing.base.length ? [h("b", {}, "Body"), h("ul", {}, ing.base.map((m) => h("li", {}, m)))] : null,
      ing.traits && ing.traits.length ? [h("b", {}, "Look"), h("ul", {}, ing.traits.map((m) => h("li", {}, m)))] : null) : null,
    h("details", { class: "card", open: !ref }, h("summary", {}, ref ? "Use a different reference" : "Add a reference picture (optional)"),
      seg, h("div", { style: { height: "8px" } }), box, err, h("button", { class: "btn full", style: { marginTop: "8px" }, onclick: store }, "Save the reference")),
    h("p", { class: "small muted" }, "No reference? Approve this step to start from the steps that follow."));
}

function exportPanel(data, s) {
  const doc = data.subject;
  const sid = doc.id;
  if (s.status === "done") {
    // The one full-screen beat in the app: the art, large, in the game.
    const face = faceOf(data);
    return h("div", { class: "card in-game" }, h("h2", {}, "In the game"),
      face ? h("img", { class: "big-img", src: fileUrl(face.path, face.mtime), alt: "" }) : null,
      h("p", { class: "ok-text" }, `Sent to the game ${when(doc.exported_at || s.done_at)}.`));
  }
  const sections = data.steps.filter((x) => !["start", "export"].includes(x.id));
  const bypass = h("input", { type: "checkbox" });
  const hard = doc.dirty.hard;
  const err = h("div");
  const send = async () => {
    if (hard.length && !bypass.checked) return err.replaceChildren(errorBox({ error: "Something needs a redo. Redo it, or tick “Send anyway”." }));
    const job = await jobs.start("export", sid, { areas: sections.map((x) => x.id), bypass: bypass.checked }, { step: "export" });
    if (job) go(`#/job/${job.id}`);
  };
  return h("div", {},
    h("div", { class: "card" }, h("b", {}, "What goes to the game"), h("ul", {}, sections.map((x) => h("li", {}, x.label)))),
    hard.length ? h("div", { class: "card" }, h("label", { class: "check" }, bypass, h("span", {}, "Send anyway, even though something needs a redo"))) : null,
    err,
    h("button", { class: "btn primary full", onclick: send }, actionLabel("export")),
    h("p", { class: "small muted" }, app.info.simulated ? "Practice mode: the game files do not change." : "This updates the game's copy of this subject."));
}

