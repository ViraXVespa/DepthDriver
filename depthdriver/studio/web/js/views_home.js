// Home picker, type lists, new subject, coverage.
import { fileUrl, get, post } from "./api.js";
import * as live from "./live.js";
import { app, go, loadInfo, loadSubjects } from "./state.js";
import { closeSheet, errorBox, h, holdable, openSheet, toast, when } from "./ui.js";
import { loadMarks, markChipButton, markRow, stepNotes } from "./marks.js";
import { faceOf, firstOpenStep, human, openEditSheet } from "./subject_ui.js";
import { currentStepCard } from "./views_subject.js";
import { badge, stateWord } from "./states.js";

const typeNote = (t) => ((app.info.type_meta || {})[t] || {}).note || "";

// A hold on a subject row or card offers Edit for the first step still open.
function holdEdit(s) {
  return async () => {
    const target = await firstOpenStep(s.id);
    openEditSheet(s.name, target.label ? `${human(s.type)} - ${target.label}` : human(s.type), target.href);
  };
}

function subjectRow(s, face) {
  const row = h("a", { class: "item", href: `#/s/${s.id}` },
    face ? h("img", { class: "row-face", src: fileUrl(face.path, face.mtime), alt: "", loading: "lazy" }) : null,
    h("div", { class: "grow" }, h("b", {}, s.name), h("small", {}, `${human(s.type)} - ${when(s.updated)}`)),
    s.hard ? h("span", { class: "chip hard" }, "Needs a redo") : s.soft ? h("span", { class: "chip soft" }, "Might need a look") : null,
    s.pending ? badge("needs_ok", `${s.pending} to OK`) : null);
  // A long press offers Edit to the first step still open; a normal tap still opens the subject.
  return holdable(row, holdEdit(s));
}

// Everything waiting on you, across subjects — Home's one accounting of
// what needs the user (rebuild design §7.1). An entry is one decision: a
// step whose pictures are waiting for an OK, or a subject's loose pictures
// that still need filing on a step. A step counts whether or not it is
// unlocked yet: the pictures are waiting either way, and the list does not
// lie by silence. Entries are ordered by wait, oldest first — a wait starts
// at the earliest waiting picture's time (stills arrive newest first).
// The Home tab's count badge is this list's length, read through
// attentionCount() below: one computation, one number, nowhere else (§7.1;
// failings A4/B3 — the badge used to sum waiting pictures while the list
// showed a different, smaller set of rows).
let attCache = { at: 0, count: null, flying: null };

export async function attentionEntries() {
  if (!app.subjects) await loadSubjects();
  const waiting = (app.subjects || []).filter((s) => s.pending);
  const shows = await Promise.all(waiting.slice(0, 12).map((s) => get(`/subjects/${s.id}`)));
  const entries = [];
  for (const r of shows) {
    if (!r.ok) continue;
    const doc = r.data.subject;
    const stills = r.data.stills || [];
    for (const st of r.data.steps) {
      if (st.status !== "needs_ok" || !st.pending) continue;
      const mine = stills.filter((x) => x.step === st.id && x.state === "pending");
      const first = mine[0];
      entries.push({ sid: doc.id, name: doc.name, label: st.label, count: st.pending,
        at: mine.length ? mine[mine.length - 1].mtime : null, first,
        href: first ? `#/s/${doc.id}/step/${st.id}/pic?path=${encodeURIComponent(first.path)}` : `#/s/${doc.id}/step/${st.id}`,
        stepHref: `#/s/${doc.id}/step/${st.id}` });
    }
    const loose = stills.filter((x) => !x.step && x.state === "pending");
    if (loose.length) entries.push({ sid: doc.id, name: doc.name, label: null, count: loose.length,
      at: loose[loose.length - 1].mtime, first: loose[0], href: `#/s/${doc.id}`, stepHref: `#/s/${doc.id}` });
  }
  const waitStart = (e) => (typeof e.at === "number" ? e.at : Date.parse(e.at) || 0);
  entries.sort((a, b) => waitStart(a) - waitStart(b));
  attCache = { at: Date.now(), count: entries.length, flying: null };
  return entries;
}

// The Home tab badge's number: the attention list's length, from the same
// computation Home renders. Briefly cached — the chrome re-reads on its
// own beat, and Home's draws refresh the cache with the exact list on
// screen, so the badge is the list's sum by construction.
export function attentionCount() {
  if (attCache.count !== null && Date.now() - attCache.at < 10000) return Promise.resolve(attCache.count);
  if (!attCache.flying) {
    attCache.flying = attentionEntries().then((entries) => entries.length)
      .catch(() => attCache.count || 0);
  }
  return attCache.flying;
}

function attentionRow(e) {
  const row = h("a", { class: "item attn-row", href: e.href },
    e.first ? e.first.kind === "mesh" ? h("div", { class: "glbmark step-thumb" }, "3D")
      : h("img", { class: "step-thumb", src: fileUrl(e.first.path, e.first.mtime), alt: "", loading: "lazy" }) : null,
    h("div", { class: "grow" }, h("b", {}, e.name),
      h("small", {}, e.label ? `${e.label} — ${e.count} picture${e.count === 1 ? "" : "s"} waiting`
                             : `${e.count} picture${e.count === 1 ? "" : "s"} to file`)));
  return holdable(row, () => openEditSheet(e.name, e.label || "Pictures not on a step yet", e.stepHref));
}

// Subject pages for a list of subjects, keyed by id — Home shows each subject's
// face and step progress, which live on the subject's own page payload.
async function docsFor(list) {
  const map = new Map();
  await Promise.all(list.map(async (s) => {
    const r = await get(`/subjects/${s.id}`);
    if (r.ok) map.set(s.id, r.data);
  }));
  return map;
}

// A Your-work card (§7.1): name, type, where the subject stands in words,
// and its progress as one quiet fraction. A subject never leaves this list
// because it needs attention — the attention list above is a view of the
// same facts, not a move. The standing words are canonical (§4): the
// current step's label, then what is true of it — waiting, out of date,
// needs a look, running — or that it is ready to run.
function workCard(s, data) {
  const face = data ? faceOf(data) : null;
  const steps = data ? data.steps || [] : [];
  const done = steps.filter((x) => x.status === "done").length;
  const current = steps.find((x) => x.status !== "done" && x.status !== "bypassed");
  let standing;
  if (!steps.length) standing = human(s.type);
  else if (!current) standing = "Done";
  else if (current.pending) standing = `${current.label} — ${current.pending} waiting`;
  else if (s.hard) standing = `${current.label} — out of date`;
  else if (s.soft) standing = `${current.label} — needs a look`;
  else if (current.job) standing = `${current.label} — running`;
  else standing = `${current.label} — ready to run`;
  const card = h("a", { class: "subject-card", href: `#/s/${s.id}` },
    face ? h("img", { class: "face", src: fileUrl(face.path, face.mtime), alt: "", loading: "lazy" })
      : h("div", { class: "face-none" }, "No picture yet"),
    h("b", {}, s.name),
    h("span", { class: "meta" }, `${human(s.type)} - ${when(s.updated)}`),
    h("span", { class: "stand" }, standing),
    steps.length && current ? h("span", { class: "meta" }, `${done} of ${steps.length} steps`) : null);
  // Work cards take the same hold as the list rows: hold to jump to editing.
  return holdable(card, holdEdit(s));
}

// Home's content, built from fresh data; null when the subjects will not load.
// The layout is §7.1's, in its order, always: the attention list headed by
// its own total; Your work — every subject, waiting or not, most recent
// first; and one row to the type catalogue. Creation is a destination, not
// a third of Home, and Coverage's count lives on Coverage (§7.9), not here.
async function homeContent() {
  const subs = await loadSubjects();
  if (!subs.ok) return null;
  const list = app.subjects;
  const entries = await attentionEntries();
  const byRecent = [...list].sort((a, b) => String(b.updated).localeCompare(String(a.updated)));
  const docs = await docsFor(byRecent);
  // Desktop's continue hero (§7.1): the most recently worked subject, its
  // current step expanded as on the subject page (§7.2). Phone does not
  // draw it — there the subject's own card is the way in (§8: same facts,
  // drawn for the form factor).
  let hero = null;
  const heroDoc = byRecent.map((s) => docs.get(s.id))
    .find((d) => d && d.steps.some((x) => x.status !== "done" && x.status !== "bypassed"));
  if (heroDoc) {
    const idx = heroDoc.steps.findIndex((x) => x.status !== "done" && x.status !== "bypassed");
    hero = h("div", { class: "home-hero" }, currentStepCard(heroDoc, heroDoc.steps[idx], heroDoc.steps[idx + 1], heroDoc.subject.name));
  }
  const node = h("div", { class: "home-cols" },
    h("div", { class: "home-main" },
      entries.length
        ? h("div", { class: "card queue-card" },
            h("div", { class: "t-display attn-head" }, entries.length === 1 ? "1 thing needs you" : `${entries.length} things need you`),
            h("div", { class: "list" }, entries.map(attentionRow)))
        : h("p", { class: "muted" }, "Nothing waiting."),
      !list.length
        ? h("div", { class: "card welcome-card" },
            h("h2", {}, "Nothing here yet"),
            h("p", { class: "muted" }, "Welcome to the studio. Everything here starts as one of the kinds of thing your game is made of — pick one, give it a name, and the studio walks you through making it, step by step."),
            h("a", { class: "btn primary full", href: "#/start" }, "Start something new"))
        : null,
      hero),
    h("div", { class: "home-side" },
      byRecent.length ? [h("h2", {}, "Your work"),
        h("div", { class: "gallery" }, byRecent.map((s) => workCard(s, docs.get(s.id))))] : null,
      // The start row is Home's standard furniture (§7.1): it stands in
      // every state, empty game included — the welcome card's button is
      // the primary action there, and this row is the same door, stated
      // the same way as everywhere else.
      h("a", { class: "item start-row", href: "#/start" },
        h("div", { class: "grow" }, h("b", {}, "Start something new"),
          h("small", {}, `${app.info.types.length} kinds of thing — pick one to begin`)))));
  return node;
}

// The type catalogue (§7.1): creation is its own screen — every type with
// its count, the scenario door, and starting from a reference. Home's one
// row leads here; a type leads to its list, where new subjects are made.
export async function catalogue() {
  await loadSubjects();
  const list = app.subjects || [];
  const count = (t) => list.filter((s) => s.type === t).length;
  const byRecent = [...list].sort((a, b) => String(b.updated).localeCompare(String(a.updated)));
  const newestOfType = app.info.types.map((t) => byRecent.find((s) => s.type === t)).filter(Boolean);
  const docs = await docsFor(newestOfType);
  const tile = (t) => {
    const top = newestOfType.find((s) => s.type === t);
    const face = top && docs.get(top.id) ? faceOf(docs.get(top.id)) : null;
    return h("a", { class: "tile", href: `#/type/${t}` },
      face ? h("img", { class: "tile-art", src: fileUrl(face.path, face.mtime), alt: "", loading: "lazy" }) : null,
      h("b", {}, human(t)), h("span", { class: "meta" }, typeNote(t)), h("span", { class: "meta" }, `${count(t)} so far`));
  };
  const node = h("div", {},
    h("div", { class: "grid" }, [...app.info.types.map(tile),
      h("a", { class: "tile", href: "#/scenarios" }, h("b", {}, "Start from a scenario"),
        h("span", { class: "meta" }, "A tested route that makes several things together")),
      h("a", { class: "tile", href: `#/new/${app.info.types[0] || "character"}?ref=1` }, h("b", {}, "Start from a reference"),
        h("span", { class: "meta" }, "Begin from a picture you already have"))]));
  return { title: "Start something new", node, tab: "home", back: "#/" };
}

export async function home() {
  const holder = h("div");
  const draw = async () => {
    const node = await homeContent();
    if (!node) return false;
    const y = window.scrollY;
    holder.replaceChildren(node);
    if (Math.abs(window.scrollY - y) > 1) window.scrollTo(0, y);
    return true;
  };
  if (!await draw()) {
    const res = await loadSubjects();
    return { title: app.info.game || "DepthDriver", node: errorBox(res.data), tab: "home" };
  }
  // The live beat: subjects change under the page (jobs finish, pictures
  // get OK'd in another window), so Home re-reads on a slow beat — its
  // fetch fans out per subject, so it beats slower than the console
  // pages. A failed read keeps the page as it is; the scroll stays put.
  return { title: app.info.game || "DepthDriver", node: holder, tab: "home", refresh: draw, refreshSeconds: 10 };
}

export async function typeList({ params }) {
  const type = params[0];
  if (!app.info.types.includes(type)) return { title: "Not found", node: errorBox({ error: "That type does not exist." }) };
  await loadSubjects();
  const rows = app.subjects.filter((s) => s.type === type);
  const docs = await docsFor(rows.slice(0, 30));
  const node = h("div", {},
    h("div", { class: "btn-row" },
      h("a", { class: "btn primary", href: `#/new/${type}` }, `New ${human(type).toLowerCase()}`),
      h("a", { class: "btn", href: `#/new/${type}?ref=1` }, "From a reference")),
    ((app.info.type_meta || {})[type] || {}).flag_linked
      ? h("p", { class: "small muted" }, "Subjects of this kind flag what they link to when their words change.") : null,
    type === "lore" ? uploadCard() : null,
    rows.length ? h("div", { class: "list" }, rows.map((s) => subjectRow(s, docs.get(s.id) ? faceOf(docs.get(s.id)) : null))) : h("p", { class: "muted" }, "None yet."));
  return { title: human(type), node, tab: "home", back: "#/" };
}

// A markdown file becomes a lore subject: its text is the lore, the name comes from the file's first heading or its file name.
function uploadCard() {
  const file = h("input", { type: "file", accept: ".md,.markdown" });
  const name = h("input", { type: "text", placeholder: "Name (optional — the file's first heading if left blank)", autocomplete: "off" });
  const err = h("div");
  const upload = async () => {
    const f = file.files[0];
    if (!f) return toast("Pick a markdown file");
    const b64 = await new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = bad; r.readAsDataURL(f); });
    const res = await post("/data/lore/upload", { filename: f.name, data: b64, name: name.value.trim() || null });
    if (!res.ok) return err.replaceChildren(errorBox(res.data));
    toast(`Uploaded ${res.data.subject.name}`);
    go(`#/s/${res.data.subject.id}`);
  };
  return h("details", { class: "card", open: true }, h("summary", {}, "Upload a markdown file"),
    h("p", { class: "small muted" }, "The file's text is kept as the lore, and the original file is kept with the subject."),
    h("label", { class: "field" }, h("span", {}, "File"), file),
    h("label", { class: "field" }, h("span", {}, "Name"), name),
    err, h("button", { class: "btn full", onclick: upload }, "Upload"));
}

const slug = (s) => s.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64);

export async function newSubject({ params, query }) {
  const type = params[0];
  await loadSubjects();
  const same = app.subjects.filter((s) => s.type === type);
  // A reserved id (depthdriver.toml [[reserve]]) is never a default; a coverage tap on it starts a blank form.
  const taken = (app.info.reserved || []).map((r) => r.id || r);
  const reserved = [query.id, query.name].some((v) => v && taken.includes(slug(v)));
  if (reserved) { delete query.id; delete query.name; }
  const name = h("input", { type: "text", placeholder: "Name (required)", autocomplete: "off", value: query.name || "" });
  const id = h("input", { type: "text", placeholder: "id", autocomplete: "off", autocapitalize: "off", value: query.id || "" });
  const idHint = h("span", { class: "small muted" });
  const template = h("select", {}, h("option", { value: "" }, "Brand new"), same.map((s) => h("option", { value: s.id }, `A copy of ${s.name}`)));
  const err = h("div");
  const sync = () => { idHint.textContent = `Saved as: ${id.value.trim() || slug(name.value) || "-"}`; };
  name.addEventListener("input", sync); id.addEventListener("input", sync); sync();
  const submit = h("button", { class: "btn primary full", type: "submit" }, "Create");
  const form = h("form", { class: "card", onsubmit: async (e) => {
    e.preventDefault();
    if (!name.value.trim()) { err.replaceChildren(errorBox({ error: "Give it a name first." })); name.focus(); return; }
    submit.disabled = true;
    const res = await post("/subjects", { type, name: name.value.trim(), id: id.value.trim() || null, template: template.value || null });
    submit.disabled = false;
    if (!res.ok) { err.replaceChildren(errorBox(res.data)); return; }
    const sid = res.data.subject.id;
    toast(`Created ${res.data.subject.name}`);
    go(`#/s/${sid}/step/start`);
  } },
  h("p", { class: "small muted" }, "Or ", h("a", { href: "#/scenarios" }, "start from a scenario"), " — a tested route that makes this and what it connects to."),
  reserved ? h("p", { class: "note-box small" }, "That one is the live model. Pick a new name.") : null,
  h("label", { class: "field" }, h("span", {}, "Name"), name),
  h("label", { class: "field" }, h("span", {}, "Start from"), template),
  h("details", { class: "card details" }, h("summary", {}, "Details"), h("label", { class: "field" }, h("span", {}, "Saved as (optional)"), id, idHint)),
  err, submit);
  setTimeout(() => name.focus(), 50);
  return { title: `New ${human(type).toLowerCase()}`, node: form, tab: "home", back: `#/type/${type}` };
}


// Start from a scenario: the second door of the new-subject flow (scenarios.md §5.8).
// One text field, up to three route cards rendered from the shared resolve report,
// and Apply behind a preview sheet. Routes live here only for v1 (OQ2).
function routeCard(report, refresh) {
  const sc = report.scenario || {};
  const name = h("input", { type: "text", placeholder: "Name for the first one", autocomplete: "off" });
  const err = h("div");
  const bucket = (title, rows) => rows && rows.length
    ? h("div", {}, h("p", { class: "small" }, h("b", {}, title)), rows.map((r) => h("p", { class: "small muted" }, r.words))) : null;
  const apply = async () => {
    if (!name.value.trim()) { err.replaceChildren(errorBox({ error: "Give it a name first." })); name.focus(); return; }
    const prev = await post(`/scenarios/${sc.id}/preview`, { name: name.value.trim() });
    if (!prev.ok) { err.replaceChildren(errorBox(prev.data)); return; }
    const d = prev.data;
    openSheet(
      h("h2", {}, "Use this route?"),
      h("p", { class: "small" }, d.files.length ? "This will add or change:" : "Nothing to add — everything it needs is here."),
      d.files.map((f) => h("p", { class: "small muted" }, f.words)),
      d.conflicts && d.conflicts.length ? h("div", {}, h("p", { class: "small" }, h("b", {}, "Different version")),
        d.conflicts.map((c) => h("p", { class: "small muted" }, c.words))) : null,
      d.not_available && d.not_available.length ? h("div", {}, h("p", { class: "small" }, h("b", {}, "Not available")),
        d.not_available.map((c) => h("p", { class: "small muted" }, `${c.words} — its steps arrive on the Build list as not set up yet.`))) : null,
      h("button", { class: "btn primary full", onclick: async (ev) => {
        ev.currentTarget.disabled = true;
        const res = await post(`/scenarios/${sc.id}/apply`, { name: name.value.trim() });
        if (!res.ok) { closeSheet(); err.replaceChildren(errorBox(res.data)); return; }
        closeSheet();
        const first = (res.data.created || [])[0];
        toast(first ? `Made ${first.name}` : "Route applied");
        if (first) go(`#/s/${first.id}`); else refresh();
      } }, "Use this"),
      h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Not yet"));
  };
  return h("div", { class: "card" },
    h("b", {}, report.label || sc.label || sc.id),
    h("p", { class: "small" }, report.makes_words || ""),
    bucket("You have this", report.have),
    bucket("Would add", report.would_add),
    bucket("Different version", report.conflicts),
    bucket("Not available", report.not_available),
    (report.kinds || []).map((k) => h("p", { class: "small muted" }, k.words)),
    report.styles ? h("p", { class: "small muted" }, report.styles) : null,
    report.fits ? h("p", { class: "small muted" }, report.fits) : null,
    report.route_label ? h("p", { class: "small" }, h("b", {}, report.route_label)) : null,
    (report.notes || []).length ? h("div", {}, h("p", { class: "small" }, h("b", {}, "Anecdotal")),
      report.notes.map((n) => h("p", { class: "small muted" }, n.text || ""))) : null,
    h("label", { class: "field" }, h("span", {}, "Name"), name),
    err,
    h("button", { class: "btn primary full", onclick: apply }, "Use this"));
}

export async function scenarioDoor() {
  const found = await get("/scenarios");
  const holder = h("div");
  const words = h("input", { type: "text", placeholder: "What do you want to make?", autocomplete: "off" });
  const err = h("div");
  const draw = (matches) => {
    holder.replaceChildren(...(matches.length
      ? matches.map((r) => routeCard(r, () => search()))
      : [h("p", { class: "muted" }, "No route matches those words yet. Try other words, or start from a type instead.")]));
  };
  const search = async () => {
    const q = words.value.trim();
    if (!q) { holder.replaceChildren(); return; }
    const res = await get(`/scenarios/find?q=${encodeURIComponent(q)}`);
    if (!res.ok) { err.replaceChildren(errorBox(res.data)); return; }
    err.replaceChildren();
    draw(res.data.matches || []);
  };
  words.addEventListener("input", () => { clearTimeout(words._t); words._t = setTimeout(search, 250); });
  const broken = found.ok && found.data.broken && found.data.broken.length
    ? h("div", {}, h("p", { class: "small muted" }, "Scenarios that will not load:"),
        found.data.broken.map((b) => h("p", { class: "small muted" }, `${b.path}: ${b.problem}`))) : null;
  const all = found.ok && found.data.scenarios && found.data.scenarios.length
    ? h("div", {}, h("h3", {}, "All routes"), h("div", { class: "list" }, found.data.scenarios.map((s) =>
        h("button", { class: "item block", onclick: async () => {
          words.value = (s.asks || [])[0] || s.label; await search(); } },
          h("div", { class: "grow" }, h("b", {}, s.label), h("small", {}, "Tap to see the route")))))) : null;
  const node = h("div", {},
    h("p", { class: "small muted" }, "A scenario is a tested route: the types, bricks and setups that reach an outcome together. Nothing is made until a step runs."),
    h("label", { class: "field" }, h("span", {}, "What do you want to make?"), words),
    err, holder, all, broken,
    h("p", { class: "small muted" }, "You can also build a route from any parts yourself: pick a type and add steps freely. A route put together that way is labelled \"Built from parts, untested together\"."));
  setTimeout(() => words.focus(), 50);
  return { title: "Start from a scenario", node, tab: "home", back: "#/" };
}

// The Build list: what to build or fix next. The same rows as the game's BUILD.md, which the PC rewrites on every change.
const SETUP_KIND = { still: "Pictures", edit: "Changing pictures", "multi-ref-still": "Pictures from several references", review: "Checking pictures",
  mesh: "3D models", refine: "Refining 3D", inpaint: "Masked fixes", tile: "Tiles", "wang-tile": "Tile edges", frames: "Flat frames", video: "Video", audio: "Sound" };

// How a model setup fits this PC's hardware profile (profiles/<id>.toml), in words.
const fitWords = (id) => ((app.info.registry.setups[id] || {}).fit || {}).words || "";

// A setup's smoke state, read by the backend from the smoke ledger — the
// ledger is the only record of what was tested; the picker just shows it
// next to the setup it belongs to. A setup with no case says so plainly.

const SMOKE_KEYS = ["pass", "fail", "unjudged", "stale", "never", "skipped", "missing", "interrupted"];
function smokeBadge(st) {
  const s = st.smoke;
  if (!s || !SMOKE_KEYS.includes(s.state)) return null;
  const ago = s.at && (s.state === "pass" || s.state === "fail") ? ` · ${when(s.at)}` : "";
  return badge(s.state, stateWord(s.state) + ago);
}

// Rows speak plainly: the first clause only. The full catalog text rides along
// as the mark sheet's About, so nothing is lost — it just stops shouting on
// the row itself, where a choice is being presented.
const firstClause = (t) => String(t || "").split(/ \(|\. /)[0].trim();

function profileCard() {
  const p = app.info.profile || {};
  const words = p.status === "reference" ? "baseline, measured" : p.status === "community" ? "community setup, untested" : "not found";
  return h("div", { class: "card profile-card" },
    h("div", { class: "row between" }, h("b", {}, `This PC: ${p.label || "no profile"}`), h("span", { class: `chip fit-${p.status === "reference" ? "fits" : "tight"}` }, words)),
    p.about ? h("p", { class: "small muted" }, p.about) : null,
    h("p", { class: "small muted" }, "Each model setup below says whether it fits this PC. The game's own model picks come first, then this PC's."));
}

// The model picker: one setup per workflow kind. Picking one writes the game's [models] pick
// (a practice pick in practice mode); a setup that does not fit this PC can still be picked.
const PICKER_KINDS = ["still", "edit", "multi-ref-still", "inpaint", "denoise", "review", "mesh", "refine", "tile", "wang-tile", "frames", "audio", "video"];
const PICK_BY = { game: "the game's pick", profile: "this PC's pick", catalog: "first of its kind" };

function modelPicker(onChange) {
  const reg = app.info.registry;
  const pack = reg.pack || null;
  const kinds = PICKER_KINDS.filter((k) => Object.values(reg.setups).some((st) => st.kind === k));
  return h("div", {},
    h("h3", {}, "Model picker"),
    h("p", { class: "small muted" }, "Choose which model setup each kind of work uses. " +
      (app.info.simulated ? "Practice picks stay in practice mode; the game's real picks only change in real mode." :
        "A pick is saved in the game's depthdriver.toml and the Build page and dd run use it.")),
    h("div", { class: "picker-grid" }, kinds.map((kind) => {
      const rows = Object.entries(reg.setups).filter(([, st]) => st.kind === kind);
      const pick = (reg.picks || {})[kind] || {};
      const picked = pick.id ? reg.setups[pick.id] : null;
      const tooBig = picked && (picked.fit || {}).state === "too_big";
      const rowFor = ([id, st]) => {
        const isPicked = pick.id === id;
        const suggested = !!((pack && pack.suggests && pack.suggests[kind]) || []).includes(id);
        return h("div", { class: "item", "data-workflow": id },
          h("div", { class: "grow" }, h("b", {}, st.label),
            // Saved is the usual state, so the row only speaks when a setup
            // is NOT saved yet; the fit words are the part that differs.
            h("small", {}, [(st.fit || {}).words, st.file_state === "missing" ? "not saved yet" : null].filter(Boolean).join(" - ")),
            h("div", { class: "row", style: { marginTop: "6px" } },
              markChipButton({ scope: "workflows", key: id, title: st.label, about: st.models || "", onChange }),
              smokeBadge(st),
              suggested ? h("span", { class: "small muted" }, `Suggested by ${pack.label}`) : null)),
          isPicked ? h("span", { class: "chip fit-fits" }, "Picked")
            : h("button", { class: "btn", onclick: async (ev) => {
              ev.currentTarget.disabled = true;
              const res = await post("/models", { kind, workflow: id });
              if (!res.ok) { toast((res.data && res.data.error) || "Could not pick that setup."); ev.currentTarget.disabled = false; return; }
              app.info.registry = res.data.registry;
              toast(`Picked ${st.label} for ${(SETUP_KIND[kind] || kind).toLowerCase()}`);
              await loadInfo();
              onChange();
            } }, "Pick"));
      };
      // The picked row stays on show; the rest fold behind one line, so a
      // kind with nine setups reads as its pick plus a count (audit F7).
      // With nothing picked, choosing is the task, so every row stays out —
      // and a pick can also live in another kind's section (a multi-ref
      // setup picked for plain pictures), in which case this kind's rows
      // are all unpicked and likewise stay out.
      const pickRow = rows.find(([id]) => id === pick.id);
      const others = pickRow ? rows.filter(([id]) => id !== pick.id) : [];
      return h("section", { class: "card", "data-kind": kind },
        h("div", { class: "row between" }, h("b", {}, SETUP_KIND[kind] || human(kind)),
          picked ? h("span", { class: "small" }, `Picked: ${picked.label} (${PICK_BY[pick.by] || pick.by || ""})`) : null),
        picked ? h("p", { class: "small" }, (picked.fit || {}).words || "") : null,
        tooBig ? h("p", { class: "small" }, "Too big for this PC. The game still uses this pick — it may run out of memory.") : null,
        h("div", { class: "list" }, pickRow ? [rowFor(pickRow)] : rows.map(rowFor)),
        others.length ? h("details", { class: "more-setups" },
          h("summary", {}, `${others.length} more setup${others.length === 1 ? "" : "s"}`),
          h("div", { class: "list" }, others.map(rowFor))) : null,
        pick.by === "game" ? h("button", { class: "btn ghost full", onclick: async (ev) => {
          ev.currentTarget.disabled = true;
          const res = await post("/models", { kind, workflow: "" });
          if (!res.ok) { toast((res.data && res.data.error) || "Could not clear that pick."); ev.currentTarget.disabled = false; return; }
          app.info.registry = res.data.registry;
          toast(`Cleared the game's pick for ${(SETUP_KIND[kind] || kind).toLowerCase()}`);
          await loadInfo();
          onChange();
        } }, "Use this PC's pick instead") : null);
    })));
}

// The style lock's LoRAs, next to the model picker: pick and configure the LoRA files a game
// uses. The lock only names them — the files themselves stay on the person's PC. Saving one
// writes the game's [style] loras (a practice pick in practice mode). A LoRA only reaches a
// run whose model setup takes one.
function packCard(onChange) {
  const reg = app.info.registry;
  const found = reg.packs || { packs: [], broken: [] };
  const active = reg.pack || null;
  const err = h("div");
  const select = h("select", { onchange: async (ev) => {
    const ref = ev.currentTarget.value || null;
    const res = await post("/style/pack", { pack: ref });
    if (!res.ok) { err.replaceChildren(errorBox(res.data)); ev.currentTarget.value = active ? `${active.id}@${active.version}` : ""; return; }
    app.info.registry = res.data.registry;
    toast(ref ? `Style pack ${ref}` : "Style pack cleared");
    await loadInfo();
    onChange();
  } },
    h("option", { value: "" }, "No pack"),
    found.packs.map((p) => h("option", { value: `${p.id}@${p.version}` }, `${p.label} (${p.id} ${p.version})`)));
  select.value = active ? `${active.id}@${active.version}` : "";
  const chain = active ? Object.entries(active.chain || {}).map(([stage, steps]) =>
    `${human(stage)}: ${steps.map((s) => human(s.step)).join(", ")}`).join(" · ") : "";
  const suggests = active ? Object.entries(active.suggests || {}).map(([kind, wids]) =>
    `${SETUP_KIND[kind] || human(kind)}: ${wids.map((w) => (reg.setups[w] || {}).label || w).join(", ")}`).join(" · ") : "";
  return h("div", { class: "card" },
    h("b", {}, "Style pack"),
    h("p", { class: "small muted" }, "A preset the style lock builds on: words, a default chain, sizes, how previews are drawn. " +
      (app.info.simulated ? "Practice changes stay in practice mode; the game's real pack only changes in real mode."
        : "Saved in the game's depthdriver.toml as [style] pack.")),
    h("div", { class: "row" }, select),
    active ? h("div", {},
      h("p", { class: "small" }, active.about || ""),
      h("p", { class: "small muted" }, [
        `Preview: ${active.preview === "crisp" ? "crisp (pixels stay sharp)" : "smooth"}`,
        active.sizes && (active.sizes.canvas_px || active.sizes.source_px)
          ? `Canvas ${active.sizes.canvas_px || "—"}, source ${active.sizes.source_px || "—"}` : null,
        chain ? `Default chain — ${chain}` : null,
        suggests ? `Suggests — ${suggests}` : null].filter(Boolean).join(" · ")))
      : h("p", { class: "small muted" }, "No pack: the style lock stands on its own, and previews are smooth."),
    found.broken.length ? h("div", {},
      h("p", { class: "small muted" }, "Packs that will not load:"),
      found.broken.map((b) => h("p", { class: "small muted" }, `${b.path}: ${b.problem}`))) : null,
    err);
}

function loraLockCard(onChange) {
  const reg = app.info.registry;
  const loras = reg.loras || [];
  const takes = Object.values(reg.setups).filter((st) => st.lora);
  const name = h("input", { type: "text", placeholder: "LoRA file name, e.g. my-style.safetensors" });
  const strength = h("input", { type: "number", step: "0.05", min: "0", max: "1", placeholder: "Strength (0-1)" });
  const err = h("div");
  const save = async (next, what) => {
    const res = await post("/style/loras", { loras: next });
    if (!res.ok) { err.replaceChildren(errorBox(res.data)); return false; }
    app.info.registry = res.data.registry;
    toast(what);
    await loadInfo();
    onChange();
    return true;
  };
  return h("div", { class: "card" },
    h("b", {}, "Style lock LoRAs"),
    h("p", { class: "small muted" }, "LoRA files the style lock names, so runs that take one use them. " +
      (app.info.simulated ? "Practice changes stay in practice mode; the game's real lock only changes in real mode."
        : "Saved in the game's depthdriver.toml; the Build page and dd run use them.")),
    loras.length
      ? h("div", { class: "list" }, loras.map((l, i) => h("div", { class: "item" },
        h("div", { class: "grow" }, h("b", {}, l.name), h("small", {}, `at ${l.strength}`)),
        h("button", { class: "btn", onclick: async (ev) => {
          ev.currentTarget.disabled = true;
          await save(loras.filter((_, j) => j !== i), `Removed ${l.name} from the style lock`);
        } }, "Remove"))))
      : h("p", { class: "small muted" }, "No LoRAs in the style lock."),
    h("div", { class: "row" }, name, strength,
      h("button", { class: "btn primary", onclick: async (ev) => {
        ev.currentTarget.disabled = true;
        const next = [...loras, { name: name.value.trim(), strength: strength.value === "" ? 1 : Number(strength.value) }];
        if (await save(next, `Added ${name.value.trim()} to the style lock`)) { name.value = ""; strength.value = ""; }
        else ev.currentTarget.disabled = false;
      } }, "Add")),
    err,
    h("p", { class: "small muted" }, takes.length
      ? `Takes a LoRA: ${takes.map((st) => st.label).join(", ")}. The rest use the lock's words only.`
      : "No model setup here takes a LoRA yet."));
}

function buildRow(r, onChange) {
  if (r.kind === "workflow" || r.kind === "action") {
    const sub = r.kind === "workflow" ? [fitWords(r.key), r.picked ? "this game uses it" : null, r.port ? "comes later" : null].filter(Boolean).join(" - ") : "An action on a step";
    const about = [r.label, r.models].filter(Boolean).join(" — ");
    const row = markRow({ scope: r.scope, key: r.key, title: firstClause(r.label), sub, about, onChange });
    if (!r.notes || !r.notes.length) return row;
    return h("div", { class: "build-row" }, row, h("ul", { class: "notes small" }, r.notes.slice(-3).map((n) => h("li", {}, n.text, h("small", { class: "muted" }, n.at ? ` - ${when(n.at)}` : "")))));
  }
  if (r.kind === "step") {
    return h("button", { class: "item block", onclick: () => openSheet(h("h2", {}, r.label), stepNotes(r.key, () => { closeSheet(); onChange(); }),
      h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Close")) },
    h("div", { class: "grow" }, h("b", {}, r.label), h("ul", { class: "notes small" }, r.notes.map((n) => h("li", {}, n.text)))));
  }
  if (r.kind === "unwired") {
    return h("details", { class: "item block" }, h("summary", {}, h("b", {}, r.label), h("small", { class: "muted" }, ` - ${r.where.length} step${r.where.length === 1 ? "" : "s"}${r.port ? ", comes later" : ""}`)),
      h("p", { class: "small" }, r.where.join(", ")));
  }
  if (r.kind === "item") {
    // An open spec item: the row carries its title and first sentence only —
    // the spec's own prose is internal, and the rest waits in the fold.
    const full = r.text || "";
    const cut = full.indexOf(". ");
    const lead = cut > 0 ? full.slice(0, cut + 1) : full;
    return h("div", { class: "item block" }, h("div", { class: "grow" }, h("b", {}, human(r.label)),
      full ? h("small", {}, lead) : null,
      full && lead !== full ? h("details", { class: "details" }, h("summary", {}, "Details"), h("p", { class: "small" }, full)) : null,
      r.port ? h("small", { class: "muted" }, "Comes later") : null));
  }
  return h("div", { class: "item block" }, h("div", { class: "grow" }, h("b", {}, human(r.label)), r.text ? h("small", {}, r.text) : null, r.port ? h("small", { class: "muted" }, "Comes later") : null));
}

// One section's rows under their hardware subgroups — the same split as BUILD.md
// and the roadmap ("No hardware needed" first, then "Needs a GPU / ComfyUI").
// The subgroup headings only render when a section actually mixes both kinds:
// in a one-kind section the heading would just repeat over every group.
// Older data without groups falls back to one untitled list.
function buildGroups(sec, onChange) {
  const groups = sec.groups && sec.groups.length ? sec.groups : [{ title: null, rows: sec.rows }];
  const split = groups.length > 1;
  return h("div", {}, groups.map((g) => h("div", { class: "build-group", "data-needs": g.needs || "" },
    split && g.title ? h("h4", {}, `${g.title} (${g.rows.length})`) : null,
    h("div", { class: "list" }, g.rows.map((r) => buildRow(r, onChange))))));
}

async function buildList(onChange) {
  const res = await get("/build");
  if (!res.ok) return errorBox(res.data);
  await loadMarks();
  const b = res.data, c = b.counts;
  const secs = b.sections;
  return h("div", {},
    h("div", { class: "card" },
      h("div", { class: "row between" }, h("b", {}, "Build list"), app.info.simulated ? h("span", { class: "chip sim" }, "Practice") : null),
      h("div", { class: "count-pills" },
        h("span", { class: "chip mark-broken" }, `Broken ${c.broken}`),
        h("span", { class: "chip mark-untested" }, `Not marked ${c.unmarked}`),
        h("span", { class: "chip mark-working" }, `Working ${c.working}`),
        h("span", { class: "chip locked" }, `Not built ${c.missing + c.unwired}`)),
      h("p", { class: "small muted" }, "Broken first, then what is not built yet. Tap a row to mark it or add a note. " +
        (app.info.simulated ? "Practice marks stay in practice mode; the game's real list only changes in real mode." : "The game's Build list file updates on every change."))),
    secs.map((sec) => sec.id === "unmarked" && sec.rows.length
      // The not-marked queue is worked on Verify, with the same marks — this section
      // only counts it and points there, so the two pages never offer two rituals.
      ? h("section", { class: "build-sec", "data-sec": sec.id },
          h("h3", {}, `${sec.title} (${sec.rows.length})`),
          h("div", { class: "card" },
            h("p", { class: "small" }, `${sec.rows.length} model setup${sec.rows.length === 1 ? "" : "s"} ha${sec.rows.length === 1 ? "s" : "ve"} no mark yet.`),
            h("p", { class: "small muted" }, "Work them on the Verify page: run each one, look at the result, then say if it worked. A mark there counts here too."),
            h("a", { class: "btn full", href: "#/verify" }, "Go to Verify")))
      : h("section", { class: "build-sec", "data-sec": sec.id },
          h("h3", {}, `${sec.title} (${sec.rows.length})`),
          sec.rows.length ? [h("p", { class: "small muted about" }, sec.about.replace(/ \([^)]*\)/g, "")),
            sec.rows.length > 8 && sec.id !== "broken" ? h("details", { class: "card" }, h("summary", {}, `Show all ${sec.rows.length}`), buildGroups(sec, onChange))
              : buildGroups(sec, onChange)]
            : h("p", { class: "small muted" }, "Nothing here."))));
}

// The Build page's other half: this PC's profile and every global choice — the model
// picker, the style pack, the style lock's LoRAs. It used to sit at the bottom of the
// Build list, under the Coverage heading; it is its own view here.
function setupsList(onChange) {
  return h("div", {},
    profileCard(),
    modelPicker(onChange),
    packCard(onChange),
    loraLockCard(onChange));
}

export async function buildPage({ query }) {
  const show = query.show === "setups" ? "setups" : "list";
  const seg = h("div", { class: "seg" }, [["list", "Build list"], ["setups", "Model setups"]].map(([v, l]) =>
    h("button", { class: v === show ? "on" : "", onclick: () => go(v === "setups" ? "#/build?show=setups" : "#/build") }, l)));
  const holder = h("div");
  const draw = async () => {
    const y = window.scrollY;
    holder.replaceChildren(show === "setups" ? setupsList(draw) : await buildList(draw));
    window.scrollTo(0, y);
  };
  // The live beat: marks land from Verify and other windows, and a setup's
  // smoke badge moves when the watcher records a run — so the page
  // re-reads the registry and the list while it sits open. A failed read
  // keeps the page as it is; the redraw keeps folds and scroll.
  const liveRefresh = async () => {
    if (show !== "setups") { const probe = await get("/build"); if (!probe.ok) return; }
    await loadInfo();
    await live.preserve(holder, draw);
  };
  await draw();
  return { title: "Build", node: h("div", {}, seg, h("div", { style: { height: "8px" } }), holder), tab: "build", refresh: liveRefresh, refreshSeconds: 5 };
}

export async function coverage({ query }) {
  // The Build list has its own page now (the Build tab); old links land there.
  if (query.show === "build") {
    go("#/build");
    return { title: "Build", node: h("p", { class: "muted pad" }, "Taking you to the Build page…"), tab: "build" };
  }
  const res = await get("/coverage");
  if (!res.ok) return { title: "Coverage", node: errorBox(res.data), tab: "coverage" };
  let cov = res.data;
  let types = [...new Set(cov.missing.map((s) => s.type))].sort();
  let filter = query.type || "", text = "";
  const head = h("div");
  const listEl = h("div", { class: "list" });
  const search = h("input", { type: "text", placeholder: "Search", oninput: () => { text = search.value.trim().toLowerCase(); draw(); } });
  const chips = h("div", { class: "row" });
  function drawHead() {
    const done = cov.slots - cov.open;
    head.replaceChildren(h("div", { class: "card" },
      h("div", { class: "row between" }, h("b", {}, cov.slots ? `${done} of ${cov.slots} game slots done` : "No game slots yet"), cov.simulated ? h("span", { class: "chip sim" }, "Practice") : null),
      cov.slots ? h("div", { class: "bar", style: { marginTop: "8px" } }, h("div", { style: { width: `${(100 * done) / cov.slots}%` } })) : null,
      h("p", { class: "small muted" }, cov.slots
        ? "A slot is something the game uses today. It is done when one made here is sent to the game. Tap one to open or start it."
        : "A slot is something the game uses — a character, a place, a sound — that the studio can make and send back. This game has not named any slots yet: the game names them in its settings file on the PC (depthdriver.toml, the coverage list). Until it does, there is nothing for Coverage to track — everything you make from Home works as usual.")));
  }
  function drawChips() {
    chips.replaceChildren(...["", ...types].map((t) => h("button", { class: "chip" + (t === filter ? " link" : ""), onclick: () => { filter = t; drawChips(); draw(); } },
      t ? `${human(t)} (${cov.missing.filter((s) => s.type === t).length})` : `All (${cov.missing.length})`)));
  }
  function draw() {
    const rows = cov.missing.filter((s) => (!filter || s.type === filter) && (!text || s.id.includes(text)));
    listEl.replaceChildren(...[...rows.slice(0, 300).map((s) => h("a", {
      class: "item", href: s.subject ? `#/s/${s.id}` : `#/new/${s.type}?name=${encodeURIComponent(s.id)}&id=${encodeURIComponent(s.id)}`,
    }, h("div", { class: "grow" }, h("b", {}, human(s.id)), h("small", {}, human(s.type))),
      s.subject ? badge("in_progress") : h("span", { class: "badge" }, "Start"))),
    rows.length > 300 ? h("p", { class: "muted" }, `${rows.length - 300} more; search to narrow.`) : null].filter(Boolean));
  }
  // The live beat: slots fill in as subjects are sent to the game, so the
  // counts and the list re-read while the page sits open. Only the counts
  // card, the chips and the list are redrawn — the search box and the
  // filter the person set are never rebuilt, so nothing they typed moves.
  const refresh = async () => {
    const next = await get("/coverage");
    if (!next.ok) return;
    cov = next.data;
    types = [...new Set(cov.missing.map((s) => s.type))].sort();
    if (filter && !types.includes(filter)) filter = "";
    drawHead(); drawChips(); draw();
  };
  drawHead(); drawChips(); draw();
  const node = h("div", {}, head, search, chips, h("div", { style: { height: "8px" } }), listEl);
  return { title: "Coverage", node, tab: "coverage", refresh, refreshSeconds: 5 };
}
