// Subject overview and the step screen. A subject is a row of steps: Start, one per section,
// then Send to the game. Each step is Done only when you approve it, in order.
import { fileUrl, get, post } from "./api.js";
import * as jobs from "./jobs.js";
import { fieldsEditor, schemaEditor } from "./fields.js";
import { app, command, go, loadSubjects } from "./state.js";
import { loadMarks, markOf, stepNotes } from "./marks.js";
import { ensureName, sign } from "./me.js";
import { closeSheet, errorBox, h, holdable, openSheet, showError, toast, when } from "./ui.js";
import { badge, jobStateKey, stateWord } from "./states.js";
import {
  actionLabel, banners, checkLabel, faceOf, firstOpenStep, gateText, guarded, human, loadSubject, openEditSheet, primaryFor, reopenStep,
  notReady, PICTURE_STATE, runAction, statusChip, STATUS, techRows, thumb,
} from "./subject_ui.js";
import { adjustSheet } from "./views_picture.js";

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
      await ensureName();
      const r = await post(`/data/${doc.type}/${doc.id}`, sign({ path: spec.id, value: readTags() }));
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
    let asked = false;
    for (const [key, value] of Object.entries(values)) {
      if (JSON.stringify(value) === JSON.stringify((current || {})[key])) continue;
      if (!asked) { await ensureName(); asked = true; }
      const r = await post(`/data/${doc.type}/${doc.id}`, sign({ path: `${spec.id}.${key}`, value }));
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

// A prop declaration read in full: the bare kind word (`note: text`) or the
// object form (`{kind: choice, values: [...], many: true}`) both read as
// {kind, values, many, required} — the same reading the data layer's
// prop_decl gives, so the form and the rows below are built from the
// declarations exactly as the game wrote them.
const propDecl = (declared) => (declared && typeof declared === "object")
  ? { kind: declared.kind, values: declared.values || [], many: !!declared.many, required: !!declared.required }
  : { kind: declared, values: [], many: false, required: false };

// One prop control, built from its declaration. A choice is picked from the
// declared values, in their declared order — for stance that order is the
// scale itself — never typed freehand; a many-choice picks any of them, a
// single choice picks one. read() returns undefined for "not given", which
// the Connect below leaves out of the props it sends.
function propControl(key, declared) {
  const decl = propDecl(declared);
  const label = human(key) + (decl.required ? "" : " (optional)");
  if (decl.kind === "choice") {
    const on = new Set();
    const box = h("div", { class: "chips-pick" }, decl.values.map((v) => {
      const b = h("button", { type: "button", class: "chip", "aria-pressed": "false", onclick: () => {
        if (on.has(v)) on.delete(v);
        else { if (!decl.many) on.clear(); on.add(v); }
        for (const c of box.children) { const picked = on.has(c.textContent); c.classList.toggle("on", picked); c.setAttribute("aria-pressed", String(picked)); }
      } }, v);
      return b;
    }));
    return { el: h("div", { class: "field" }, h("span", {}, label), box),
      read: () => { if (!on.size) return undefined; const ordered = decl.values.filter((v) => on.has(v)); return decl.many ? ordered : ordered[0]; } };
  }
  if (decl.kind === "bool") {
    const input = h("input", { type: "checkbox" });
    return { el: h("label", { class: "field" }, h("span", {}, label), input), read: () => input.checked };
  }
  const input = h("input", { type: decl.kind === "number" ? "number" : "text" });
  return { el: h("label", { class: "field" }, h("span", {}, label), input),
    read: () => { if (decl.kind === "number") return input.value === "" ? undefined : Number(input.value); const v = input.value.trim(); return v === "" ? undefined : v; } };
}

// Link with a relation the game declares (its targets and values), not a free-text how.
function typedLinkForm(doc, rels) {
  const relSel = h("select", {}, rels.map((r) => h("option", { value: r.id }, human(r.id))));
  const toSel = h("select", {});
  const aboutSel = h("select", {});
  const propsBox = h("div");
  const err = h("div");
  let propInputs = [];
  // The About picker (#839): what the link is about — a third subject,
  // never one of its ends, so the pool leaves out this subject and the
  // picked target. Available on every relation: aboutness is a link
  // field, not a prop the game declares.
  const drawAbout = () => {
    const was = aboutSel.value;
    const pool = (app.subjects || []).filter((s) => s.id !== doc.id && `${s.type}/${s.id}` !== toSel.value);
    aboutSel.replaceChildren(h("option", { value: "" }, "Not about anyone"),
      ...pool.map((s) => h("option", { value: `${s.type}/${s.id}` }, `${s.name} (${typeWord(s.type)})`)));
    if (pool.some((s) => `${s.type}/${s.id}` === was)) aboutSel.value = was;
  };
  const draw = () => {
    const rel = rels.find((r) => r.id === relSel.value) || rels[0];
    const pool = (app.subjects || []).filter((s) => s.id !== doc.id && (rel.to || []).includes(s.type));
    toSel.replaceChildren(h("option", { value: "" }, pool.length ? "Pick one" : "None made yet"),
      ...pool.map((s) => h("option", { value: `${s.type}/${s.id}` }, `${s.name} (${typeWord(s.type)})`)));
    propInputs = Object.entries(rel.props || {}).map(([key, declared]) => [key, propControl(key, declared)]);
    propsBox.replaceChildren(...propInputs.map(([, c]) => c.el));
    drawAbout();
  };
  // The Phase fields (#840): the link as one phase of the pair's
  // sequence — its place in the pair's story order, and the span it
  // covers. Available on every relation, like About: a phase is a link
  // field, not a prop. Both empty is an ordinary standing link.
  const phaseSeq = h("input", { type: "number", min: "1", step: "1" });
  const phaseScope = h("input", { type: "text" });
  // The kind and participation fields (#841): either end of the link
  // may name a kind rather than the individual — the claim is then of
  // members of that end's kind — and the claim may be only part of
  // its whole, the rest elsewhere and unstated. Available on every
  // relation, like About and Phase: link fields, not props. All
  // unticked is an ordinary individual link stated whole.
  const fromKindBox = h("input", { type: "checkbox" });
  const toKindBox = h("input", { type: "checkbox" });
  const partBox = h("input", { type: "checkbox" });
  relSel.addEventListener("change", draw);
  toSel.addEventListener("change", drawAbout);
  draw();
  const add = async () => {
    if (!toSel.value) return toast("Pick one to link to");
    const rel = rels.find((r) => r.id === relSel.value) || rels[0];
    const props = {};
    for (const [key, control] of propInputs) {
      const v = control.read();
      if (v !== undefined) props[key] = v;
    }
    await ensureName();
    const body = { rel: rel.id, target: toSel.value, props };
    if (aboutSel.value) body.about = aboutSel.value;
    if (phaseSeq.value) {
      const phase = { seq: Number(phaseSeq.value) };
      const scope = phaseScope.value.trim();
      if (scope) phase.scope = scope;
      body.phase = phase;
    }
    if (fromKindBox.checked) body.from_kind = true;
    if (toKindBox.checked) body.to_kind = true;
    if (partBox.checked) body.participation = "partial";
    const r = await post(`/data/${doc.type}/${doc.id}/links`, sign(body));
    if (!r.ok) return err.replaceChildren(errorBox(r.data));
    toast("Connected"); refresh();
  };
  return h("details", { class: "card" }, h("summary", {}, "Link to something"),
    h("label", { class: "field" }, h("span", {}, "How"), relSel),
    h("label", { class: "field" }, h("span", {}, "What"), toSel),
    h("label", { class: "field" }, h("span", {}, "About (optional)"), aboutSel),
    propsBox,
    h("label", { class: "field" }, h("span", {}, "Phase (optional)"), phaseSeq),
    h("label", { class: "field" }, h("span", {}, "Phase span (optional)"), phaseScope),
    h("label", { class: "field" }, h("span", {}, "This subject's end names a kind (optional)"), fromKindBox),
    h("label", { class: "field" }, h("span", {}, "The other end names a kind (optional)"), toKindBox),
    h("label", { class: "field" }, h("span", {}, "The claim is only part of the whole (optional)"), partBox),
    err, h("button", { class: "btn full", onclick: add }, "Connect"));
}

// Checked pairs (#838): the subject's pair records — pairs that were
// checked and are NOT links. They render as muted rows under their own
// heading: no arrow, no link styling (never the blue .chip.link), the
// claim as a grey chip, the other subject's name followable, and the
// record's note and source one tap away in its fold. Nothing here is
// counted in the page's link counts — a checked pair is not a connection.
const PAIR_CLAIM_WORD = { absent: "Absent — checked", unattested: "Unattested", distinct: "Distinct", "co-present": "Co-present only" };

function pairRow(r) {
  const other = r.direction === "in" ? r.from : r.with;
  const otherName = other.name || human(other.id);
  const nameLink = other.type ? h("a", { href: `#/s/${other.id}` }, otherName) : h("span", {}, otherName);
  let sentence;
  if (r.claim === "distinct") {
    sentence = h("span", {}, "Not the same being as ", nameLink, r.about_rel ? ` (${human(r.about_rel)})` : "");
  } else if (r.claim === "unattested") {
    sentence = h("span", {}, `${human(r.about_rel || "a relation")} checked for with `, nameLink, " — not there");
  } else if (r.claim === "co-present") {
    sentence = h("span", {}, "Appears with ", nameLink);
  } else {
    sentence = h("span", {}, "No relation with ", nameLink);
  }
  const scope = r.scope ? h("div", { class: "small muted" }, r.claim === "co-present" ? `in: ${r.scope}` : `searched: ${r.scope}`) : null;
  const foldBits = [];
  if (r.direction === "in") foldBits.push(h("div", {}, h("b", {}, "Checked by: "), otherName));
  if (r.note) foldBits.push(h("div", {}, h("b", {}, "Note: "), r.note));
  if (r.source) foldBits.push(h("div", {}, h("b", {}, "Source: "), r.source));
  const fold = foldBits.length ? h("details", { class: "pair-fold" },
    h("summary", { class: "small muted" }, "The record"), h("div", { class: "small" }, ...foldBits)) : null;
  return h("div", { class: "pair-row" },
    h("span", { class: "chip pair-claim" }, PAIR_CLAIM_WORD[r.claim] || r.claim),
    h("div", { class: "grow" }, sentence, scope, fold));
}

// A link's props as readable chips beside its row, so the shades a link
// carries are read on the page, not dug out of the record. A choice prop's
// values stand as chips in their declared order — for stance, the scale
// order, lowest disposition first — and register, the declared prose shade,
// stands as one chip carrying its own words. The other props (note, source,
// chance) stay in the record; the row carries what a reader acts on.
function propChips(link, rels) {
  const rel = (rels || []).find((r) => r.id === link.rel || r.inverse === link.rel);
  const declared = (rel && rel.props) || {};
  const chips = [];
  const done = new Set();
  const choiceChips = (key, value, order) => {
    const values = Array.isArray(value) ? value : [value];
    const sorted = [...values].sort((a, b) => {
      const ia = order.indexOf(a), ib = order.indexOf(b);
      return (ia < 0 ? order.length : ia) - (ib < 0 ? order.length : ib);
    });
    for (const v of sorted) chips.push(h("span", { class: "chip prop" }, `${human(key)}: ${v}`));
  };
  for (const [key, raw] of Object.entries(declared)) {
    if (!(key in link) || link[key] === "" || link[key] === null || link[key] === undefined) continue;
    if (propDecl(raw).kind === "choice") { choiceChips(key, link[key], propDecl(raw).values); done.add(key); }
    else if (key === "register") { chips.push(h("span", { class: "chip prop" }, String(link[key]))); done.add(key); }
  }
  if ("stance" in link && !done.has("stance")) choiceChips("stance", link.stance, []);
  if ("register" in link && !done.has("register") && link.register) chips.push(h("span", { class: "chip prop" }, String(link.register)));
  return chips;
}

function linkChip(link, rels, ownName) {
  // Kind-level ends (#841): which end of the stored link names a kind
  // depends on the row's direction — out, the neighbour is the link's
  // target end; in, the neighbour is its starting end. The qualifier
  // is part of the claim, so the row phrases it: a kind-level end is
  // named as the kind ("Lurker's kind"), never as the individual the
  // record warns against mistaking it for.
  const neighbourKind = link.direction === "out" ? link.to_kind : link.from_kind;
  const ownKind = link.direction === "out" ? link.from_kind : link.to_kind;
  const name = link.name || human(link.id);
  const chip = h("button", { class: "chip link" + (link.missing ? " hard" : "") },
    `${human(link.rel)}: ${neighbourKind ? `${name}'s kind` : name}`);
  const held = holdable(chip, async () => {
    const target = await firstOpenStep(link.id);
    openSheet(
      h("h2", {}, link.name || human(link.id)),
      h("p", { class: "muted" }, `${human(link.rel)} - ${link.type ? typeWord(link.type) : "missing"}`
        + (neighbourKind ? " · the claim is of its kind, not of it alone" : "")
        + (ownKind ? " · this subject stands as its kind in it" : "")
        + (link.participation ? " · in part" : "")),
      h("div", { class: "list" },
        h("button", { class: "btn primary full", disabled: link.missing, onclick: () => { closeSheet(); go(target.href); } }, "Edit"),
        h("button", { class: "btn full", disabled: link.missing, onclick: () => { closeSheet(); go(`#/s/${link.id}`); } }, "Open it"),
        h("button", { class: "btn ghost full", onclick: closeSheet }, "Close")),
    );
  }, () => { if (!link.missing) go(`#/s/${link.id}`); });
  const extras = propChips(link, rels);
  // The kind and partial chips (#841): a kind chip stands on the
  // endpoint that names a kind — beside the neighbour's name for its
  // end, and this subject's own kind-level end is named as the kind
  // ahead of the row ("Lurker's kind") — and a partial claim carries
  // its "in part" chip beside the verb, on both endpoints' pages.
  // Rendering any of it as a plain individual link would restate the
  // claim wrong.
  if (link.participation) extras.unshift(h("span", { class: "chip part" }, "in part"));
  if (neighbourKind) extras.unshift(h("span", { class: "chip kind" }, "kind"));
  // The about chip (#839): the link's subject matter, followable to that
  // subject's page. It is a chip beside the link, never a link itself —
  // being what a link is about is not being linked.
  if (link.about) {
    extras.push(h("button", { class: "chip about", onclick: () => go(`#/s/${link.about.id}`) },
      `about: ${link.about.name || human(link.about.id)}`));
  }
  const kids = ownKind
    ? [h("span", { class: "small muted" }, `${ownName || "This subject"}'s kind`), held, ...extras]
    : [held, ...extras];
  return extras.length || ownKind ? h("span", { class: "link-row" }, ...kids) : held;
}

// Phased pairs (#840): a pair whose relation changed over time holds
// one link per phase, and renders as ONE grouped row — the latest
// phase stands as the pair's present link, with its scope in words
// ("now: serves · the later chapters"), and an "N phases" fold
// unfolding the whole sequence in seq order: each phase with its own
// verb, stance, scope and note, the superseded ones muted. Then, not
// both — a superseded phase never merges into the present row's
// stance list, and the pair counts once in the door's count.
function phaseFoldRow(link, rels, isNow, ownName) {
  const kids = [h("span", { class: "chip phase-seq" }, `phase ${link.phase.seq}`), linkChip(link, rels, ownName)];
  if (link.phase.scope) kids.push(h("span", { class: "small muted" }, link.phase.scope));
  if (link.note) kids.push(h("div", { class: "small" }, link.note));
  return h("div", { class: "phase-row" + (isNow ? "" : " superseded") }, ...kids);
}

function phaseGroup(group, rels, ownName) {
  const sorted = [...group].sort((a, b) => a.phase.seq - b.phase.seq);
  const now = sorted[sorted.length - 1];
  const kids = [linkChip(now, rels, ownName),
    h("span", { class: "small muted" }, `now${now.phase.scope ? ` · ${now.phase.scope}` : ""}`)];
  if (sorted.length > 1) {
    kids.push(h("details", { class: "pair-fold" },
      h("summary", { class: "small muted" }, `${sorted.length} phases`),
      h("div", { class: "phase-list" }, sorted.map((l) => phaseFoldRow(l, rels, l === now, ownName)))));
  }
  return h("span", { class: "link-row phase-group" }, ...kids);
}

// The Links door's rows: standing links as their own chips, and each
// phased pair as one grouped row at its first phase's place.
function linkRows(links, rels, ownName) {
  const groups = new Map();
  for (const l of links) {
    if (l.phase) {
      if (!groups.has(l.id)) groups.set(l.id, []);
      groups.get(l.id).push(l);
    }
  }
  const rows = [];
  const grouped = new Set();
  for (const l of links) {
    if (!l.phase) { rows.push(linkChip(l, rels, ownName)); continue; }
    if (grouped.has(l.id)) continue;
    grouped.add(l.id);
    rows.push(phaseGroup(groups.get(l.id), rels, ownName));
  }
  return { rows, connected: rows.length };
}

// "Subject of" rows (#839): links that are about this subject — she is
// their subject matter, not an end of them. The row's arrow runs between
// the real pair (both names followable); nothing here points at her, and
// nothing in this section counts in the page's link counts.
function subjectOfRow(r) {
  const fromName = r.from.name || human(r.from.id);
  const toName = r.to.name || human(r.to.id);
  const fromBit = r.from.type ? h("a", { href: `#/s/${r.from.id}` }, fromName) : h("span", {}, fromName);
  const toBit = r.to.type ? h("a", { href: `#/s/${r.to.id}` }, toName) : h("span", {}, toName);
  return h("div", { class: "pair-row" },
    h("span", { class: "chip pair-claim" }, human(r.rel)),
    h("div", { class: "grow" }, h("span", {}, fromBit, " → ", toBit)));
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

// ---- references: the pool against the plan -----------------------------------------
// The pool is the pictures a subject owns as references; the plan — families
// of named slots — is worked out from the subject's type, never stored. This
// door is the pool worked by hand: set a pool up, see the plan, seed it from
// a sample, place pictures. Below the pool sit its Situations — the rules
// that choose references automatically when a run matches. Names shown are
// the pictures' own names in plain words — the file names themselves stay
// in the record door, where machine text belongs.

const REF_SOURCE_WORD = { provided: "Provided by you", generated: "Made by DepthDriver", kept: "One of its own pictures", external: "Made outside DepthDriver" };
const refName = (entry) => human(String(entry.name || "picture").replace(/\.[a-z0-9]+$/i, ""));

async function refPost(sid, tail, body, okWord) {
  const r = await post(`/subjects/${sid}/refs/${tail}`, body);
  if (!r.ok) return showError(r);
  if (okWord) toast(okWord);
  refresh();
}

function refPlaceSheet(sid, data, entry) {
  const rows = [];
  for (const fam of data.refs.families) {
    for (const slot of fam.slots) {
      const here = entry.family === fam.id && entry.slot === slot.id;
      rows.push(h("button", { class: "btn full" + (here ? " primary" : ""),
        onclick: async () => { closeSheet(); await refPost(sid, "place", { name: entry.path, family: fam.id, slot: slot.id }, `Now in ${fam.label} — ${slot.label}`); } },
        `${fam.label} — ${slot.label}${here ? " (where it is)" : ""}`));
    }
  }
  rows.push(h("button", { class: "btn full" + (!entry.family ? " primary" : ""),
    onclick: async () => { closeSheet(); await refPost(sid, "place", { name: entry.path }, "Back in the loose pool"); } },
    "Loose pool — placed nowhere"));
  openSheet(
    h("h2", {}, `Where should ${refName(entry)} sit?`),
    h("p", { class: "muted" }, "A slot says what a picture is for. The pool holds it either way."),
    h("div", { class: "list" }, ...rows),
    h("button", { class: "btn ghost full", onclick: closeSheet }, "Not now"));
}

function refAddSheet(sid, data, target) {
  const file = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp" });
  const err = h("div");
  const finish = async (r) => {
    if (!r.ok) return err.replaceChildren(errorBox(r.data));
    closeSheet(); toast("Added to the pool"); refresh();
  };
  const upload = async () => {
    const f = file.files[0];
    if (!f) return toast("Pick a picture");
    const b64 = await new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = bad; r.readAsDataURL(f); });
    const body = { filename: f.name, data: b64 };
    if (target) { body.family = target.family; body.slot = target.slot; }
    await finish(await post(`/subjects/${sid}/refs/upload`, body));
  };
  const kids = [
    h("h2", {}, target ? `Add a picture — ${target.label}` : "Add a picture"),
    h("p", { class: "muted" }, target
      ? "It lands in this slot. The picture is copied into the subject's own folder, so it stays with the game."
      : "It lands in the loose pool — place it afterwards to say what it is for. The picture is copied into the subject's own folder, so it stays with the game."),
    file, err,
    h("button", { class: "btn primary full", onclick: upload }, "Add it"),
  ];
  const addable = data.refs.addable || [];
  if (addable.length) {
    kids.push(h("b", {}, "Or one this subject already has"));
    for (const a of addable) {
      kids.push(h("button", { class: "btn full", onclick: async () => {
        const body = { path: a.path };
        if (target) { body.family = target.family; body.slot = target.slot; }
        await finish(await post(`/subjects/${sid}/refs/kept`, body));
      } }, human(a.name.replace(/\.[a-z0-9]+$/i, ""))));
    }
  }
  kids.push(h("button", { class: "btn ghost full", onclick: closeSheet }, "Not now"));
  openSheet(...kids);
}

function refEntryRow(sid, data, entry) {
  const isSample = data.refs.sample === entry.path;
  const kids = [
    entry.file ? h("img", { class: "ref-thumb", src: fileUrl(entry.file), alt: "", loading: "lazy" })
      : h("div", { class: "ref-thumb ref-gone" }, "Gone"),
    h("div", { class: "grow" },
      h("b", {}, refName(entry)),
      h("div", { class: "small muted" }, entry.exists
        ? (REF_SOURCE_WORD[entry.source] || "Provided by you")
        : "The file is not there — take it out, or put it back"),
      isSample ? h("span", { class: "chip" }, "Sample source") : null),
    h("button", { class: "btn ghost small-btn", onclick: () => refPlaceSheet(sid, data, entry) }, entry.family ? "Move" : "Place"),
  ];
  if (!isSample) kids.push(h("button", { class: "btn ghost small-btn",
    onclick: () => refPost(sid, "seed", { name: entry.path }, "Sample source set") }, "Make sample"));
  kids.push(h("button", { class: "btn ghost small-btn",
    onclick: () => refPost(sid, "remove", { name: entry.path }, "Taken out of the pool") }, "Take out"));
  return h("div", { class: "row ref-row" }, ...kids);
}

// ---- gap fills: the tree grown from the sample source ------------------------------
// A fill is a picture DepthDriver made for one slot, judged by the ref-fill
// checks before it is shown. It never drops into the pool on its own: it
// waits on its slot for the user's word — Approve takes it in, Turn back
// keeps the reason on the slot. The run that makes fills rides a background
// thread; the door follows it by reading the run's own status, and
// re-reads the subject once when the run stops.

const fillPolling = new Set();

function paintFillLog(run) {
  const log = document.querySelector('details[data-door="refs"] pre.log');
  if (log) log.textContent = (run.lines || []).join("\n") || "Starting…";
}

async function pollFillRun(sid) {
  if (fillPolling.has(sid)) return;
  fillPolling.add(sid);
  try {
    for (let i = 0; i < 240; i++) {
      await new Promise((r) => setTimeout(r, 2500));
      const res = await get(`/subjects/${sid}/refs/fill`);
      if (!res.ok) return;
      const run = res.data || {};
      if (!run.running) {
        refresh();
        return;
      }
      paintFillLog(run);
    }
  } finally {
    fillPolling.delete(sid);
  }
}

async function startFillRun(sid, only) {
  const r = await post(`/subjects/${sid}/refs/fill`, only ? { only } : {});
  if (!r.ok) return showError(r);
  toast("Growing the tree — fills land on their slots for your word");
  refresh();
  pollFillRun(sid);
}

function fillAttemptWords(attempt) {
  if (!attempt) return null;
  if (attempt.state === "rejected") return `Last try: you turned it back — ${attempt.reason || "no reason recorded"}. Name the slot to try again.`;
  if (attempt.state === "failed") return `Last try: the checks failed it (${((attempt.checks || {}).failed || []).join(", ") || "the checks"}), so nothing was proposed.`;
  if (attempt.state === "unjudged") return "Last try: the checks could not be read, so nothing was proposed.";
  return null;
}

function refRejectSheet(sid, fill, label) {
  const reason = h("textarea", { rows: 3, placeholder: "Why is it wrong? Your words are kept on the slot" });
  const err = h("div");
  openSheet(
    h("h2", {}, `Turn back the ${label} fill?`),
    h("p", { class: "muted" }, "The picture stays in the subject's folder as the record of the try — it never joins the pool. The slot is filled again only when a fill run names it."),
    reason, err,
    h("button", { class: "btn primary full", onclick: async () => {
      if (!reason.value.trim()) return err.replaceChildren(h("p", { class: "small" }, "Say why — the reason is kept on the slot, so the next try can do better."));
      const r = await post(`/subjects/${sid}/refs/fill/reject`, { name: fill.path, reason: reason.value.trim() });
      if (!r.ok) return err.replaceChildren(errorBox(r.data));
      closeSheet(); toast("Turned back"); refresh();
    } }, "Turn it back"),
    h("button", { class: "btn ghost full", onclick: closeSheet }, "Not now"));
}

function refFillRow(sid, fill, label) {
  return h("div", { class: "row ref-row" },
    fill.file ? h("img", { class: "ref-thumb", src: fileUrl(fill.file), alt: "", loading: "lazy" })
      : h("div", { class: "ref-thumb ref-gone" }, "Gone"),
    h("div", { class: "grow" },
      h("b", {}, human(String(fill.name || "fill").replace(/\.[a-z0-9]+$/i, ""))),
      h("div", { class: "small muted" }, fill.exists === false
        ? "The file is not there — turn it back, or put it back"
        : `Made by DepthDriver${fill.simulated ? " (practice)" : ""} — passed the checks${fill.tune ? ", after a repair" : ""}, and waits for your word`)),
    h("button", { class: "btn small-btn", onclick: () => refPost(sid, "fill/approve", { name: fill.path }, "In the pool") }, "Approve"),
    h("button", { class: "btn ghost small-btn", onclick: () => refRejectSheet(sid, fill, label) }, "Turn back"));
}

function fillsBlock(sid, data) {
  const fills = (data.refs && data.refs.fills) || { fills: [], targets: [], auto_accept: [], warnings: [], run: {} };
  const run = fills.run || {};
  const kids = [];
  if (run.running) {
    kids.push(h("b", {}, "Growing the tree"));
    kids.push(h("pre", { class: "log" }, (run.lines || []).join("\n") || "Starting…"));
    kids.push(h("button", { class: "btn full", onclick: async () => { await post(`/subjects/${sid}/refs/fill/cancel`, {}); toast("Cancelling — the fill in flight stops; the ones already settled stand."); refresh(); } }, "Cancel the fill run"));
    return h("div", {}, ...kids);
  }
  if (run.error) kids.push(h("p", { class: "small muted" }, `The last fill run stopped: ${run.error}`));
  if (run.report) {
    const rep = run.report;
    const bits = [];
    if ((rep.proposed || []).length) bits.push(`${rep.proposed.length} waiting for your word`);
    if ((rep.auto_accepted || []).length) bits.push(`${rep.auto_accepted.length} straight into the pool`);
    if ((rep.failed || []).length) bits.push(`${rep.failed.length} turned back by the checks`);
    if ((rep.unjudged || []).length) bits.push(`${rep.unjudged.length} the checks could not read`);
    if (bits.length) kids.push(h("p", { class: "small muted" }, `The last fill run: ${bits.join(", ")}.`));
  }
  if ((fills.targets || []).length) {
    kids.push(h("button", { class: "btn full", onclick: () => startFillRun(sid, null) },
      `Make fills for the ${fills.targets.length} gap${fills.targets.length === 1 ? "" : "s"} worth filling`));
    kids.push(h("p", { class: "small muted" }, data.refs.sample
      ? "Each fill is made from the sample source, judged by the checks, and lands on its slot for your word — nothing joins the pool unapproved."
      : "Seed a sample source first — every fill is made from it, so a fill is a picture of this subject."));
  }
  if ((fills.auto_accept || []).length) {
    kids.push(h("p", { class: "small muted" }, `Fills in ${fills.auto_accept.join(", ")} are approved into the pool on their own in this game. Identity always waits for your word.`));
  }
  for (const warning of fills.warnings || []) kids.push(h("p", { class: "small muted" }, warning));
  return kids.length ? h("div", {}, ...kids) : null;
}

function refsDoor(data) {
  const doc = data.subject;
  const sid = doc.id;
  const refs = data.refs || { families: [], loose: [], pool: [], counts: { pool: 0, gaps: 0 } };
  const c = refs.counts || { pool: 0, gaps: 0 };
  const summary = c.pool
    ? `References — ${c.pool} in the pool${c.gaps ? `, ${c.gaps} gap${c.gaps === 1 ? "" : "s"}` : ""}${c.awaiting ? `, ${c.awaiting} fill${c.awaiting === 1 ? "" : "s"} waiting` : ""}`
    : "References — none yet";
  const sampleEntry = (refs.pool || []).find((e) => e.path === refs.sample);
  const fillsData = refs.fills || { fills: [], targets: [], run: {} };
  const targetKeys = new Set((fillsData.targets || []).map((t) => `${t.family}/${t.slot}`));
  const runBusy = !!(fillsData.run && fillsData.run.running);
  const kids = [
    h("p", { class: "small muted" }, "The pictures that keep this subject looking like itself when new work is made from them. The plan below is worked out from the kind of subject this is — fill the gaps first; the rest is there when it is wanted."),
    sampleEntry ? h("p", {}, h("b", {}, "Sample source: "), `${refName(sampleEntry)} — new fills will be made from it.`) : null,
  ];
  for (const fam of refs.families || []) {
    kids.push(h("b", {}, fam.label));
    if (fam.about) kids.push(h("p", { class: "small muted" }, fam.about));
    for (const slot of fam.slots) {
      if (slot.state === "filled") {
        kids.push(h("p", { class: "small ref-slot" }, h("b", {}, slot.label)));
        kids.push(...slot.entries.map((e) => refEntryRow(sid, data, e)));
      } else if (slot.state === "awaiting") {
        kids.push(h("p", { class: "small ref-slot" }, h("b", {}, slot.label),
          h("span", { class: "small muted" }, " — a fill waits for your word")));
        kids.push(...(slot.fills || []).map((f) => {
          const full = (fillsData.fills || []).find((x) => x.path === f.path) || f;
          return refFillRow(sid, full, `${fam.label} — ${slot.label}`);
        }));
      } else {
        const worth = targetKeys.has(`${fam.id}/${slot.id}`);
        const row = [h("div", { class: "grow" }, h("b", {}, slot.label),
          h("div", { class: "small muted" }, slot.state === "gap"
            ? (worth ? "Gap — worth filling: DepthDriver can make this one from the sample source" : "Gap — nothing here yet, and the plan wants one")
            : "Proposed — the plan offers this slot; nothing is owed"))];
        if (worth && !runBusy) row.push(h("button", { class: "btn small-btn", onclick: () => startFillRun(sid, [`${fam.id}/${slot.id}`]) }, "Make a fill"));
        row.push(h("button", { class: "btn small-btn", onclick: () => refAddSheet(sid, data, { family: fam.id, slot: slot.id, label: `${fam.label} — ${slot.label}` }) }, "Add a picture"));
        kids.push(h("div", { class: "row ref-row" }, ...row));
      }
      const attemptWords = fillAttemptWords(slot.attempt);
      if (attemptWords && slot.state !== "filled") kids.push(h("p", { class: "small muted" }, attemptWords));
    }
  }
  if ((refs.loose || []).length) {
    kids.push(h("b", {}, "In the pool, placed nowhere"));
    kids.push(h("p", { class: "small muted" }, "Place a picture to say what it is for, or leave it loose — the pool holds it either way."));
    kids.push(...refs.loose.map((e) => refEntryRow(sid, data, e)));
  }
  kids.push(h("button", { class: "btn full", onclick: () => refAddSheet(sid, data, null) }, "Add a picture"));
  const block = fillsBlock(sid, data);
  if (block) kids.push(block);
  kids.push(situationsBlock(sid, data));
  const note = facetNoteBlock(sid, data);
  if (note) kids.push(note);
  kids.push(familiesBlock(sid, data));
  return door(sid, "refs", summary, ...kids);
}

// ---- the hand-written references note: the facet lift -----------------------------
// Before the pool existed, a subject's references lived in a hand-written
// refs facet — primary and pool prose naming its pictures. The lift turns
// that note into real pool entries; the facet itself is left as written.

function facetNoteBlock(sid, data) {
  const note = (data.refs || {}).facet_note;
  if (!note) return null;
  const kids = [
    h("b", {}, "Hand-written references note"),
    h("p", { class: "small muted" }, "This subject still carries the note its references were first written in, before the pool existed. Lifting it makes the pictures it names into real pool entries: the primary picture becomes the identity front and the sample source, and the pool's pictures join the loose pool. The note itself stays as written."),
  ];
  if (note.primary) kids.push(h("p", { class: "small" }, h("b", {}, "Primary: "), note.primary));
  if (note.pool) kids.push(h("p", { class: "small" }, h("b", {}, "Pool: "), note.pool));
  kids.push(h("button", { class: "btn full", onclick: async () => {
    const r = await post(`/subjects/${sid}/refs/lift`, {});
    if (!r.ok) return showError(r);
    const rep = r.data.report || {};
    const lines = [];
    if (rep.note) lines.push(h("p", {}, rep.note));
    if (rep.sample) lines.push(h("p", {}, `Sample source: ${rep.sample}`));
    for (const row of rep.lifted || []) lines.push(h("p", { class: "small" }, `Lifted ${row.path}${row.as ? ` as ${row.as}` : ""} (from ${row.from}).`));
    for (const row of rep.already || []) lines.push(h("p", { class: "small muted" }, `Already there: ${row.path} (from ${row.from}).`));
    for (const row of rep.skipped || []) lines.push(h("p", { class: "small muted" }, `Skipped ${row.name}: ${row.why}.`));
    if (!lines.length) lines.push(h("p", {}, "Nothing to lift."));
    openSheet(h("h2", {}, "The lift"), ...lines,
      h("button", { class: "btn primary full", onclick: () => { closeSheet(); refresh(); } }, "Done"));
  } }, "Lift these into the pool"));
  return h("div", { class: "list" }, ...kids);
}

// ---- Families: the game's own declarations -----------------------------------------
// The plan's families are two-tier data: the shipped set, plus the game's
// own declarations, which replace a shipped family whole or add new ones.
// The editor below writes the game's file through the same verb the CLI
// and the MCP tools use; the shipped catalog is never written. The draft
// lives outside the door, so a refresh of the page does not lose it.

const FAMILY_ORIGIN_WORD = { shipped: "Ships with DepthDriver", game: "Declared by this game", "game-replaces": "This game replaces the shipped family" };
let familyDraft = null;

function blankFamilyDraft() {
  return { id: "", label: "", about: "", typesMode: "all", types: [], slots: [{ id: "", label: "", core: false, words: "" }] };
}

function familiesBlock(sid, data) {
  const editor = ((data.refs || {}).families_editor) || { families: [], types: [] };
  if (!familyDraft) familyDraft = blankFamilyDraft();
  const box = h("div", { class: "list" });
  const draw = () => {
    const draft = familyDraft;
    const kids = [
      h("b", {}, "Families"),
      h("p", { class: "small muted" }, "The families are the plan every subject's pool is worked against. The shipped set is a starting set: declare a family here to add your own, or declare one with a shipped family's name to replace it whole for this game. The shipped catalog itself never changes."),
    ];
    for (const fam of editor.families || []) {
      const rows = [
        h("div", { class: "grow" }, h("b", {}, `${fam.label || fam.id} (${fam.id})`),
          h("div", { class: "small muted" }, `${FAMILY_ORIGIN_WORD[fam.origin] || fam.origin || ""} — plans for ${fam.types === "all" ? "every type" : (fam.types || []).join(", ")}`),
          fam.about ? h("div", { class: "small muted" }, fam.about) : null,
          h("div", { class: "small muted" }, (fam.slots || []).map((s) => `${s.label || s.id}${s.core ? " (core)" : ""}`).join(", "))),
        h("button", { class: "btn small-btn", onclick: () => {
          familyDraft = { id: fam.id, label: fam.label || "", about: fam.about || "",
            typesMode: fam.types === "all" ? "all" : "list", types: fam.types === "all" ? [] : [...(fam.types || [])],
            slots: (fam.slots || []).map((s) => ({ id: s.id, label: s.label || "", core: !!s.core, words: s.words || "" })) };
          draw();
        } }, fam.origin === "shipped" ? "Replace for this game" : "Edit"),
      ];
      if (fam.origin !== "shipped") {
        rows.push(h("button", { class: "btn ghost small-btn", onclick: async () => {
          const r = await post("/refs/families/remove", { family: fam.id });
          if (!r.ok) return showError(r);
          if (familyDraft && familyDraft.id === fam.id) familyDraft = blankFamilyDraft();
          toast(r.data.removed && r.data.removed.restored ? "Taken out — the shipped family stands again" : "Family taken out");
          refresh();
        } }, "Take out"));
      }
      kids.push(h("div", { class: "row ref-row" }, ...rows));
    }
    kids.push(h("b", {}, draft.id && (editor.families || []).some((f) => f.id === draft.id) ? `Declare ${draft.id}` : "Declare a family"));
    const idIn = h("input", { type: "text", placeholder: "Family name in the data, e.g. moods" });
    idIn.value = draft.id;
    idIn.onchange = () => { draft.id = idIn.value.trim(); };
    const labelIn = h("input", { type: "text", placeholder: "What it is called, e.g. Moods" });
    labelIn.value = draft.label;
    labelIn.onchange = () => { draft.label = labelIn.value; };
    const aboutIn = h("textarea", { rows: 2, placeholder: "What this family is for (optional)" });
    aboutIn.value = draft.about;
    aboutIn.onchange = () => { draft.about = aboutIn.value; };
    kids.push(h("label", { class: "field" }, h("span", {}, "Family id"), idIn));
    kids.push(h("label", { class: "field" }, h("span", {}, "Label"), labelIn));
    kids.push(h("label", { class: "field" }, h("span", {}, "About (optional)"), aboutIn));
    const modeSel = h("select", {}, h("option", { value: "all" }, "Every type"), h("option", { value: "list" }, "Only the types I pick"));
    modeSel.value = draft.typesMode;
    modeSel.onchange = () => { draft.typesMode = modeSel.value; draw(); };
    kids.push(h("label", { class: "field" }, h("span", {}, "Plans for"), modeSel));
    if (draft.typesMode === "list") {
      for (const t of editor.types || []) {
        const boxIn = h("input", { type: "checkbox" });
        boxIn.checked = draft.types.includes(t.id);
        boxIn.onchange = () => {
          draft.types = boxIn.checked ? [...new Set([...draft.types, t.id])] : draft.types.filter((x) => x !== t.id);
        };
        kids.push(h("label", { class: "check" }, boxIn, h("span", {}, t.label || t.id)));
      }
    }
    kids.push(h("b", {}, "Slots"));
    draft.slots.forEach((slot, i) => {
      const sId = h("input", { type: "text", placeholder: "Slot id, e.g. grin" });
      sId.value = slot.id;
      sId.onchange = () => { slot.id = sId.value.trim(); };
      const sLabel = h("input", { type: "text", placeholder: "Label, e.g. Grin" });
      sLabel.value = slot.label;
      sLabel.onchange = () => { slot.label = sLabel.value; };
      const sWords = h("input", { type: "text", placeholder: "Words a fill run would need (optional)" });
      sWords.value = slot.words;
      sWords.onchange = () => { slot.words = sWords.value; };
      const sCore = h("input", { type: "checkbox" });
      sCore.checked = !!slot.core;
      sCore.onchange = () => { slot.core = sCore.checked; };
      kids.push(h("div", { class: "card" },
        h("label", { class: "field" }, h("span", {}, "Slot id"), sId),
        h("label", { class: "field" }, h("span", {}, "Label"), sLabel),
        h("label", { class: "field" }, h("span", {}, "Words (optional)"), sWords),
        h("label", { class: "check" }, sCore, h("span", {}, "Core — the plan wants one")),
        h("button", { class: "btn ghost small-btn", onclick: () => { draft.slots.splice(i, 1); draw(); } }, "Take out this slot")));
    });
    kids.push(h("button", { class: "btn full", onclick: () => { draft.slots.push({ id: "", label: "", core: false, words: "" }); draw(); } }, "Add a slot"));
    kids.push(h("button", { class: "btn primary full", onclick: async () => {
      const family = { id: draft.id.trim(), label: draft.label.trim(), types: draft.typesMode === "all" ? "all" : [...draft.types],
        slots: draft.slots.filter((s) => s.id.trim() || s.label.trim()).map((s) => {
          const row = { id: s.id.trim(), label: s.label.trim() };
          if (s.core) row.core = true;
          if (s.words.trim()) row.words = s.words.trim();
          return row;
        }) };
      if (draft.about.trim()) family.about = draft.about.trim();
      const r = await post("/refs/families", { family });
      if (!r.ok) return showError(r);
      familyDraft = blankFamilyDraft();
      toast("Family declared");
      refresh();
    } }, "Save this family"));
    kids.push(h("button", { class: "btn ghost full", onclick: () => { familyDraft = blankFamilyDraft(); draw(); } }, "Start over"));
    box.replaceChildren(...kids);
  };
  draw();
  return box;
}

// ---- Situations: the rules that choose references for a run ------------------------
// A Situation is one rule: when a run matches (a step, a kind of run, and/or
// a workflow), the run is fed the families — or single slots — the rule
// names, in order. They speak after a per-run pick and before the identity
// that goes in by default. The draft being written lives outside the door,
// so a refresh of the page does not lose it; its preview is asked of the
// server on every change, so what it reads here is what saving will do.

const situationDrafts = {};

function situationDraft(sid) {
  return situationDrafts[sid] || (situationDrafts[sid] = { step: "", kind: "", workflow: "", use: [] });
}

function situationShown(shown, onRemove) {
  const kids = [h("p", {}, shown.words)];
  if ((shown.fed || []).length) kids.push(h("p", { class: "small muted" }, `Would feed: ${shown.fed.join(", ")}.`));
  else kids.push(h("p", { class: "small muted" }, "Would feed nothing yet — the families it names hold no pictures."));
  for (const name of shown.empty || []) kids.push(h("p", { class: "small muted" }, `${human(name)} holds no picture yet.`));
  for (const path of shown.missing || []) kids.push(h("p", { class: "small muted" }, `${path.split("/").pop()} names a file that is not there, so it would be skipped.`));
  if (onRemove) kids.push(h("button", { class: "btn ghost small-btn", onclick: onRemove }, "Take away"));
  return h("div", { class: "note-box" }, ...kids);
}

function situationsBlock(sid, data) {
  const sit = (data.refs && data.refs.situations) || { subject: [], type: [], steps: [], kinds: [], workflows: [] };
  const draft = situationDraft(sid);
  const own = sit.subject || [];
  const kids = [
    h("b", {}, "Situations"),
    h("p", { class: "small muted" }, "Rules that choose this subject's references for you. When a run matches, it is fed the families the rule names, in order — after anything picked for that run, before the identity that goes in by default. Set them up once; the common runs then go hands-off."),
  ];
  own.forEach((shown, i) => {
    kids.push(situationShown(shown, () => refPost(sid, "rules",
      { rules: own.filter((_, j) => j !== i).map((s) => s.rule) }, "Situation taken away")));
  });
  if (!own.length) kids.push(h("p", { class: "small muted" }, "None of its own yet — write the first one below."));
  if ((sit.type || []).length) {
    kids.push(h("b", {}, `From the ${human(data.subject.type)} type`));
    kids.push(h("p", { class: "small muted" }, "Every subject of this type follows these. They are the type's own — they change in the type's declaration, not here."));
    for (const shown of sit.type) kids.push(situationShown(shown, null));
  }

  kids.push(h("b", {}, "Write a Situation"));
  const whenSel = (choices, anyWord, key) => {
    const sel = h("select", {}, h("option", { value: "" }, anyWord),
      ...choices.map((c) => h("option", { value: c.id }, c.label || c.words)));
    sel.value = draft[key];
    sel.onchange = () => { draft[key] = sel.value; updatePreview(); };
    return sel;
  };
  kids.push(h("label", { class: "small muted" }, "The step it is for"));
  kids.push(whenSel(sit.steps || [], "Any step", "step"));
  kids.push(h("label", { class: "small muted" }, "The kind of run it is for"));
  kids.push(whenSel(sit.kinds || [], "Any kind of run", "kind"));
  kids.push(h("label", { class: "small muted" }, "The workflow it is for"));
  kids.push(whenSel(sit.workflows || [], "Any workflow", "workflow"));

  const chips = h("div", { class: "row" });
  const preview = h("div", { class: "note-box small" });
  const drawChips = () => {
    chips.replaceChildren(...(draft.use.length
      ? draft.use.map((name, i) => h("span", { class: "chip" }, `${human(name.replace("/", " — "))} `,
          h("button", { class: "btn ghost small-btn", onclick: () => { draft.use.splice(i, 1); drawChips(); updatePreview(); } }, "×")))
      : [h("span", { class: "small muted" }, "Nothing chosen yet — add families or slots below, in the order they should be fed.")]));
  };
  const updatePreview = async () => {
    const when = {};
    if (draft.step) when.step = draft.step;
    if (draft.kind) when.kind = draft.kind;
    if (draft.workflow) when.workflow = draft.workflow;
    if (!Object.keys(when).length || !draft.use.length) {
      preview.replaceChildren(document.createTextNode("Say when the rule is for and what it should feed — its effect reads here, in words, before you save it."));
      return;
    }
    const r = await post(`/subjects/${sid}/refs/rules/preview`, { rule: { when, use: draft.use } });
    if (!r.ok) return showError(r);
    if (r.data.error) preview.replaceChildren(document.createTextNode(r.data.error));
    else preview.replaceChildren(h("b", {}, r.data.words), ...(r.data.lines || []).map((line) => h("div", {}, line)));
  };
  kids.push(h("label", { class: "small muted" }, "What it feeds, in order"));
  kids.push(chips);
  for (const fam of data.refs.families || []) {
    kids.push(h("div", { class: "row" },
      h("div", { class: "grow" }, h("b", {}, fam.label), h("div", { class: "small muted" }, "The whole family, in the plan's order")),
      h("button", { class: "btn small-btn", onclick: () => { draft.use.push(fam.id); drawChips(); updatePreview(); } }, "Add")));
    for (const slot of fam.slots) {
      kids.push(h("div", { class: "row" },
        h("div", { class: "grow" }, h("div", {}, `${fam.label} — ${slot.label}`)),
        h("button", { class: "btn ghost small-btn", onclick: () => { draft.use.push(`${fam.id}/${slot.id}`); drawChips(); updatePreview(); } }, "Add")));
    }
  }
  kids.push(preview);
  kids.push(h("button", { class: "btn primary full", onclick: async () => {
    const when = {};
    if (draft.step) when.step = draft.step;
    if (draft.kind) when.kind = draft.kind;
    if (draft.workflow) when.workflow = draft.workflow;
    const rule = { when, use: [...draft.use] };
    const r = await post(`/subjects/${sid}/refs/rules`, { rules: [...own.map((s) => s.rule), rule] });
    if (!r.ok) return showError(r);
    situationDrafts[sid] = { step: "", kind: "", workflow: "", use: [] };
    toast("Situation saved");
    refresh();
  } }, "Save this Situation"));
  drawChips();
  updatePreview();
  return h("div", { class: "list" }, ...kids);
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
  const { subject: doc, links, pair_records, subject_of, stills, steps, facets, relations, source_file, chain_info } = data;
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
    door(sid, "links", links.length ? `Links — ${linkRows(links, relations, doc.name).connected} connected` : "Links — nothing connected yet",
      links.length ? h("div", { class: "row" }, linkRows(links, relations, doc.name).rows) : h("p", { class: "muted" }, "Nothing yet."),
      linkForm),
    pair_records && pair_records.length ? door(sid, "pairs", "Checked pairs — no link",
      h("div", { class: "pair-list" }, pair_records.map(pairRow))) : null,
    subject_of && subject_of.length ? door(sid, "subjectof", "Subject of — talked about, not linked",
      h("div", { class: "pair-list" }, subject_of.map(subjectOfRow))) : null,
    refsDoor(data),
    door(sid, "record", "The record", techRows([["id", doc.id], ["type", doc.type], ["file", `${app.info.store_root}/${doc.type}/${doc.id}.json`],
      ...(doc.scenario ? [["from scenario", data.scenario_label ? `${data.scenario_label} (${doc.scenario})` : doc.scenario]] : []), ["sent to the game", doc.exported_at ? when(doc.exported_at) : "never"], ["redo flags", doc.dirty.hard.length ? doc.dirty.hard.map((r) => human(r)).join(", ") : "none"], ["look flags", doc.dirty.soft.map((f) => `${f.source}:${f.reason}`)]])));
  return { title: doc.name, node, back: `#/type/${doc.type}`, tab: "home" };
}

export const jobWord = (s) => stateWord(jobStateKey(s));

// ---- step screen -------------------------------------------------------------------
// The workbench (§7.3), always in this order: the standing line, the
// primary slot, what waits, the step's fields, the other actions as a
// plain list of verbs, notes folded last. A section that is empty for a
// step's kind does not exist on its page. Form steps put their Approve
// after the fields (item 4); every other step's primary stands in the
// slot (item 2). No dots, no Next link, no raw record, no mark pills.

const NUM_WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];
export const numWord = (n) => NUM_WORDS[n] || String(n);

// Whether the step's saved Adjust values change anything for its runs.
export function hasOverrides(data, stepId) {
  const ov = (data.overrides || {})[stepId] || {};
  return Boolean(ov.prompt || ov.negative || Object.keys(ov.settings || {}).length);
}

// The standing line's clause: where this step stands, as the second half
// of one sentence ("Body — front picture approved; the 3D body can be
// built"). The step's own finish_message is the blocker's plain words.
function standingClause(data, s, next) {
  if (s.job) return "work is running on this step";
  if (s.status === "done") return `approved ${when(s.done_at)}${next ? `; ${next.label} can start` : ""}`;
  const mine = (data.stills || []).filter((x) => x.step === s.id);
  const pending = mine.filter((x) => x.state === "pending").length;
  const approved = mine.filter((x) => x.state === "approved").length;
  const word = s.media_word || "pictures";
  if (pending) return `${pending} ${word} waiting for your OK${approved ? `, ${approved} approved` : ""}`;
  if (s.can_finish) return approved ? `${approved} ${word} approved; ready to approve` : "ready to approve";
  if (s.finish_message) return s.finish_message.charAt(0).toLowerCase() + s.finish_message.slice(1);
  if (approved) return `${approved} ${word} approved`;
  return s.status === "in_progress" || s.status === "needs_ok" ? "in progress" : "not started yet";
}

// A pictures step's fields fold remembers the reader's choice per
// subject+step, the way the subject page's doors do (§8): a re-render
// never flips it, and approving never opens or closes it (§7.3).
const fieldsFoldOpen = {};

export async function step({ params, query }) {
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
  const clauseEl = h("span", {}, standingClause(data, s, next));
  const chip = s.job ? badge("running") : statusChip(s);
  const head = h("div", { class: "row between standing-line" },
    h("div", { class: "t-body" }, h("b", {}, `Step ${idx + 1} of ${steps.length} — ${s.label}`), h("span", {}, ": "), clauseEl),
    chip);
  const openAdjust = () => { if (query && query.adjust === "1") adjustSheet({ sid, stepId: s.id, then: query.then || "", from: query.from || "" }); };
  if (locked) {
    const node = h("div", { class: "step-page" }, head,
      h("div", { class: "card locked-card" }, h("b", {}, `Finish ${s.blocked_by_label} first`),
        h("p", { class: "muted" }, "Steps are approved in order. This one opens when every step before it is done."),
        h("a", { class: "btn primary full", href: `#/s/${sid}/step/${s.blocked_by}` }, `Go to ${s.blocked_by_label}`)));
    openAdjust();
    return { title: `${doc.name}: ${s.label}`, node, back: `#/s/${sid}`, tab: "home" };
  }

  const editor = (s.kind === "fields" || s.kind === "pictures") ? sectionEditor(doc, s, readOnly) : null;
  let fieldsFold = null;

  // ---- Approve, with the confirm rule (§7.3) -------------------------------
  // The tap first settles the fields' save — waiting out one in flight,
  // never silently refusing. If the save flagged connected subjects, the
  // button itself becomes the warning and only a second, deliberate tap
  // finishes. A refusal is answered where the tap happened: the missing
  // fields are marked in place and the button's own line counts them.
  const note = h("p", { class: "approve-note", hidden: true });
  const setNote = (text) => { note.hidden = !text; note.textContent = text || ""; };
  let armed = false;
  let approveBtn = null;
  const labelToKey = (entry) => {
    const f = (s.fields || []).find((x) => entry === x.label || entry.startsWith(x.label + ":"));
    return f ? f.key : null;
  };
  const ensureSaved = async () => {
    if (!editor) return true;
    for (let i = 0; i < 60; i++) {
      if (!editor.busy()) {
        if (await editor.save()) return true;
        if (!editor.busy()) return false; // the save failed; its message stands by the fields
      }
      await new Promise((r) => setTimeout(r, 100));
    }
    return !editor.busy();
  };
  const doFinish = async () => {
    approveBtn.disabled = true;
    const r = await post(`/subjects/${sid}/steps/${s.id}`, { action: "finish" });
    if (r.ok) {
      toast(`${s.label} approved`);
      const nxt = r.data.steps.find((x) => x.status !== "done");
      go(nxt ? `#/s/${sid}/step/${nxt.id}` : `#/s/${sid}`);
      return;
    }
    approveBtn.disabled = false;
    const d = r.data || {};
    if (d.reason === "fields" && Array.isArray(d.missing) && editor && editor.markMissing) {
      if (fieldsFold) fieldsFold.open = true;
      editor.markMissing(d.missing.map(labelToKey).filter(Boolean));
      setNote(`${numWord(d.missing.length)} thing${d.missing.length === 1 ? "" : "s"} to fill in first.`);
    } else setNote(d.error || "That did not work.");
  };
  const approve = async () => {
    if (armed) { armed = false; approveBtn.textContent = "Approve this step"; setNote(""); return doFinish(); }
    setNote("");
    if (!(await ensureSaved())) { setNote("Your changes have not saved yet — see the note by the fields."); return; }
    const flagged = editor ? editor.flagged() : [];
    if (flagged.length) {
      armed = true;
      const names = flagged.map((f) => f.name || human(f.id));
      const list = names.length <= 3 ? names.join(", ").replace(/, ([^,]*)$/, " and $1") : `${names.slice(0, 2).join(", ")} and ${names.length - 2} more`;
      approveBtn.textContent = `This also changes ${list} — approve anyway?`;
      return;
    }
    return doFinish();
  };
  if (editor && !readOnly) editor.node.addEventListener("input", () => {
    // The backend's word lags until the save lands; the screen reads In
    // progress from the first change (§7.3), and any edit disarms a
    // pending confirm — the warning was about the words as they stood.
    if (armed && approveBtn) { armed = false; approveBtn.textContent = "Approve this step"; }
    if (!s.job) { chip.textContent = STATUS.in_progress; chip.className = "chip st-in_progress"; clauseEl.textContent = "in progress"; }
  });

  const primary = primaryFor(data, s, next);
  let primarySlot = null;
  if (primary) {
    const isApprove = primary.label === "Approve this step";
    if (isApprove) approveBtn = h("button", { class: "btn primary full", onclick: () => approve() }, primary.label);
    primarySlot = h("div", { class: "st-primary" },
      isApprove ? approveBtn : h("button", { class: "btn primary full", onclick: () => primary.run() }, primary.label),
      isApprove ? note : null);
  }
  const formStep = Boolean(editor) && s.kind !== "pictures";

  const kids = [head, h("div", { class: "st-banners" }, banners(doc, s, refresh))];
  if (primarySlot && !formStep) kids.push(primarySlot);
  if (s.kind === "start") kids.push(h("div", { class: "st-body" }, startPanel(data, s)));
  else if (s.kind === "export") kids.push(h("div", { class: "st-body" }, exportPanel(data, s)));
  else {
    if (s.open_question) kids.push(h("div", { class: "note-box small st-body" }, h("b", {}, "Still to decide: "), s.open_question));
    if (s.kind === "pictures" || data.stills.some((x) => x.step === s.id)) kids.push(h("div", { class: "st-waits" }, picturesPanel(data, s, readOnly)));
    if (editor) {
      if (s.kind === "pictures") {
        const summary = sectionSummary(doc, s);
        fieldsFold = h("details", { class: "card fields-fold", open: fieldsFoldOpen[`${sid}:${s.id}`] ? true : undefined },
          h("summary", {}, `What the game needs — ${summary === "-" ? "nothing filled in yet" : summary}`),
          editor.node);
        fieldsFold.addEventListener("toggle", () => { fieldsFoldOpen[`${sid}:${s.id}`] = fieldsFold.open; });
        kids.push(fieldsFold);
      } else kids.push(h("div", { class: "st-fields" }, editor.node));
    }
    if (primarySlot && formStep) kids.push(primarySlot);
  }
  if (s.preview) kids.push(h("div", { class: "card st-preview" }, h("b", {}, "Picture after this step"), h("img", { class: "big-img", src: fileUrl(s.preview) })));
  if (!readOnly && s.available) {
    const list = actionsList(data, s, primary);
    if (list) kids.push(list);
    if (TUNABLE.some((a) => s.actions.includes(a))) kids.push(autotuneRow(sid, s));
  }
  if (readOnly && s.available) kids.push(h("button", { class: "btn ghost full", onclick: () => reopenStep(sid, s) },
    s.id === "export" ? "Reopen to send again" : "Reopen this step"));
  kids.push(h("details", { class: "card notes-fold" }, h("summary", {}, "Notes on this step"), stepNotes(`${doc.type}/${s.id}`)));

  const node = h("div", { class: "step-page" }, kids);
  openAdjust();
  return { title: `${doc.name}: ${s.label}`, node, back: `#/s/${sid}`, tab: "home" };
}

// The other actions (§7.3 item 5): a plain list of verbs. No mark pills —
// a broken action says so on its own row, because that changes what she
// should do; a blocked action states its blocker once, on its row, and
// nowhere else on the page. Adjust leads the list on a pictures step: it
// is how the step's words and settings change.
function actionsList(data, s, primary) {
  const sid = data.subject.id;
  const key = `${data.subject.type}/${s.id}`;
  const rows = [];
  if (s.kind === "pictures" && (s.actions || []).some((cmd) => { const spec = command(cmd); return spec && spec.prompt; })) {
    rows.push(h("button", { class: "item", onclick: () => adjustSheet({ sid, stepId: s.id }) },
      h("div", { class: "grow" }, h("b", {}, "Adjust how pictures are made"),
        hasOverrides(data, s.id) ? h("small", {}, "Adjusted for this step") : null)));
  }
  for (const cmd of s.actions || []) {
    if (guarded(sid).includes(cmd) || cmd === "export") continue;
    if (primary && primary.label === actionLabel(cmd)) continue;
    const gate = (cmd === "body" || cmd === "mesh") ? data.gates[cmd] : null;
    const broken = markOf("actions", `${key}/${cmd}`).state === "broken" ? h("small", { class: "mark-broken" }, "Broken") : null;
    if (notReady(s, cmd)) {
      rows.push(h("div", { class: "item" }, h("div", { class: "grow" }, h("b", {}, actionLabel(cmd)), h("small", {}, "Not set up yet"), broken)));
    } else if (gate && !gate.ok) {
      rows.push(h("div", { class: "item" }, h("div", { class: "grow" }, h("b", {}, actionLabel(cmd)), h("small", {}, gateText(gate)), broken)));
    } else {
      rows.push(h("a", { class: "item", href: `#/s/${sid}/step/${s.id}/do/${cmd}` }, h("div", { class: "grow" }, h("b", {}, actionLabel(cmd)), broken)));
    }
  }
  if (!rows.length) return null;
  return h("div", { class: "st-actions" }, h("h3", {}, "Other actions"), h("div", { class: "list actions-list" }, rows));
}

const TUNABLE = ["generate", "variant", "icon", "tile"];

// A setting, not an action (§7.3): a labelled switch in a settings row,
// written as its current state — never the primary, never a header.
function autotuneRow(sid, s) {
  const btn = h("button", { class: "btn switch", "aria-pressed": String(!!s.autotune) }, s.autotune ? "On" : "Off");
  btn.onclick = async () => {
    const on = btn.getAttribute("aria-pressed") !== "true";
    const r = await post(`/subjects/${sid}/steps/${s.id}`, { action: "autotune", on });
    if (!r.ok) return showError(r);
    btn.setAttribute("aria-pressed", String(on));
    btn.textContent = on ? "On" : "Off";
    toast(on ? "New pictures will be checked before they reach you" : "New pictures will come straight to you");
  };
  return h("div", { class: "card row between st-settings" },
    h("div", { class: "grow" }, h("b", {}, "Check new pictures before they reach me"),
      h("small", { class: "help" }, " After a job makes pictures here, each new one is checked and retried until it passes. Off: pictures come straight to you.")),
    btn);
}

function sectionEditor(doc, s, readOnly) {
  const sid = doc.id;
  const nameIn = h("input", { type: "text", value: doc.name, disabled: readOnly });
  let lastSaved = JSON.stringify({ d: sectionData(doc, s.id), n: doc.name });
  const err = h("div");
  let saving = false;
  // The subjects the last save flagged as connected to this one's words.
  // The step screen's Approve reads this at the moment of commit, so the
  // side effect is confirmed on the button itself (§7.3), not only in a
  // toast that floats away.
  let lastFlagged = [];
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
    lastFlagged = r.data.flagged || [];
    toast("Saved");
    if (lastFlagged.length) toast(`Connected things might need a look: ${lastFlagged.map((f) => f.name || human(f.id)).join(", ")}`, 4000);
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
    // No "Edit as text" in the loop (§7.3): every field she can change is a
    // labelled control above. (The subject page's facets keep theirs.)
    readOnly ? null : h("p", { class: "small muted" }, "Changes save on their own.")];
  // The step screen decides where the editor stands (in the open on a form
  // step, folded behind "What the game needs" on a pictures step, §7.3);
  // the editor itself is just the fields and their save.
  const node = h("div", {}, ...inner);
  return { node, save, busy: () => saving, flagged: () => lastFlagged, markMissing: ed.markMissing };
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
  const emptyWords = s.needs.includes("clips") ? "No animations on this step yet."
    : s.needs.includes("panels") ? "No panel pictures on this step yet."
    : s.kind !== "pictures" && s.actions.includes("sound") ? "No sounds on this step yet."
    : "No pictures on this step yet.";
  // No gate note here: a blocked action states its blocker once, on its
  // own row in the actions list, and nowhere else on the page (§7.3).
  return h("div", {},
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

