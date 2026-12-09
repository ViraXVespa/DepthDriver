// Home picker, type lists, new subject, coverage.
import { fileUrl, get, post } from "./api.js";
import * as live from "./live.js";
import { app, go, loadSubjects } from "./state.js";
import { closeSheet, errorBox, h, holdable, openSheet, toast, when } from "./ui.js";
import { faceOf, firstOpenStep, human, openEditSheet } from "./subject_ui.js";
import { currentStepCard } from "./views_subject.js";
import { badge } from "./states.js";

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
