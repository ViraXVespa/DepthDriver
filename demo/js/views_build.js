// Build and Model setups (rebuild design §§7.7–7.8, slice 6).
//
// Build answers "what needs doing?": the first element is the readiness
// line — the page's verdict, and the only place its counts live (C3).
// Below it, one list, worst first; a group exists only when it has rows,
// and its heading never repeats a count. Every row goes to the work
// itself: a broken or noted thing opens its mark sheet, an unmarked
// setup is listed by name and links to Verify (the one place marks are
// made — the list shows the plan, it does not grow a second ritual, C8),
// a missing workflow wears plain text because its work is not in the
// studio, and a missing action or recipe expands in place with the
// deepest doors the studio has (open the step; open the recipe — the
// recipe sheet is the viewer + editor, §7.7.4 completed by #497).
//
// Model setups answers "what runs each kind of work, and is it safe
// here?": the PC in one line, then one collapsed row per kind — kind,
// pick, fit word — whose candidates are a radio list. Fit is a property
// rendered in §3's words with its consequence; a fit claim with no size
// behind it is never rendered — an unmeasured setup gets a Measure
// action (a one-setup benchmark batch, where measuring lives) or
// silence, never a dead label. States that are the same for every setup
// (marks, smoke) are stated once at the top, never chipped per row (C1).
import { get, post } from "./api.js";
import * as live from "./live.js";
import { app, go, loadInfo, loadSubjects } from "./state.js";
import { closeSheet, errorBox, h, openSheet, showError, toast, when } from "./ui.js";
import { loadMarks, markRow, stepNotes } from "./marks.js";
import { human } from "./subject_ui.js";
import { badge, stateWord } from "./states.js";

// The kind words, one per workflow kind (the catalog's KIND_WORDS, with
// segment's word the studio has always used for the cutout kind).
export const KIND_WORD = { still: "Pictures", edit: "Changing pictures", "multi-ref-still": "Pictures from several references",
  review: "Checking pictures", mesh: "3D models", refine: "Refining 3D", inpaint: "Masked fixes", denoise: "Cleaning pictures",
  tile: "Tiles", "wang-tile": "Tile edges", frames: "Flat frames", video: "Video", audio: "Sound", segment: "Cutting out" };
const KIND_ORDER = ["still", "edit", "multi-ref-still", "inpaint", "denoise", "review", "mesh", "refine",
  "tile", "wang-tile", "frames", "audio", "video", "segment"];
const kindWord = (kind) => KIND_WORD[kind] || human(kind);

// Fit, in §3's words: a property, not a state. Fits is the norm (neutral
// ink); Tight carries its consequence in --warn; Doesn't fit is --fail.
// No size behind the claim (peak never measured or estimated) renders
// nothing at all — the caller decides between a Measure action and
// silence. An estimated size says so, the way the catalog always has.
function fitClaim(fit) {
  if (!fit || fit.peak_mib === null || fit.peak_mib === undefined) return null;
  const est = fit.source === "estimate" ? " (estimate)" : "";
  if (fit.state === "fits") return { word: "Fits" + est, tone: null };
  if (fit.state === "tight") return { word: "Tight — runs, some work moves to the CPU" + est, tone: "warn" };
  if (fit.state === "too_big") return { word: "Doesn't fit" + est, tone: "fail" };
  if (fit.state === "heavy") return { word: "Heavy — slow on this PC" + est, tone: "warn" };
  return null;
}
const fitSpan = (fit) => {
  const c = fitClaim(fit);
  return c ? h("span", { class: "fit" + (c.tone ? ` fit-${c.tone}` : "") }, c.word) : null;
};
// The short fit word for a summary line: the claim's first word only
// ("Fits", "Tight", "Doesn't fit") — the consequence lives in the list
// the summary opens.
const fitShort = (fit) => {
  const c = fitClaim(fit);
  return c ? { word: c.word.split(" — ")[0], tone: c.tone } : null;
};

// Rows speak plainly: the first clause only. The full catalog text rides
// along as the mark sheet's About, so nothing is lost — it just stops
// shouting on the row itself, where a choice is being presented.
const firstClause = (t) => String(t || "").split(/ \(|\. /)[0].trim();

const setupFitWords = (id) => {
  const c = fitClaim(((app.info.registry.setups[id] || {}).fit));
  return c ? c.word : "";
};

// ---- Build -----------------------------------------------------------------

// The readiness line (§7.7.1): the setups population on one denominator,
// then what needs doing in worst-first order, zero broken said as words.
// Its words are the groups' words (§7.7.5) — and no group heading below
// ever repeats one of these numbers (C3).
function readinessLine(b, recipeCount) {
  const c = b.counts;
  const total = c.working + c.broken + c.unmarked + c.missing;
  const parts = [`${c.working} of ${total} setups marked working`];
  if (c.broken) parts.push(`${c.broken} broken`);
  if (c.unmarked) parts.push(`${c.unmarked} not marked yet`);
  if (c.missing) parts.push(`${c.missing} workflow${c.missing === 1 ? "" : "s"} missing`);
  if (recipeCount) parts.push(`${recipeCount} action${recipeCount === 1 ? "" : "s"} missing recipes`);
  if (c.unwired) parts.push(`${c.unwired} action${c.unwired === 1 ? "" : "s"} not set up`);
  if (!c.broken) parts.push("nothing broken");
  return h("div", { class: "t-display verdict-line" }, parts.join(" · ") + ".",
    app.info.simulated ? badge("practice") : null);
}

// A subject of this type, when one exists, so "open the step" can land on
// the step itself; otherwise the type's own page, where subjects start.
function stepDoor(typeId, stepId) {
  const s = (app.subjects || []).find((x) => x.type === typeId);
  if (s) return { href: `#/s/${s.id}/step/${stepId}`, label: "Open the step" };
  const label = ((app.info.registry.types[typeId] || {}).label) || human(typeId);
  return { href: `#/type/${typeId}`, label: `Go to ${label}` };
}

// Fallback for snapshots older than the payload fix (#508): resolve a
// "Type > Step" label (the build list's where-words) back to the type
// and step ids the registry knows. Current payloads carry the ids
// themselves (where_ids), and the page prefers them.
function resolveWhere(where) {
  const reg = app.info.registry;
  for (const [t, doc] of Object.entries(reg.types || {})) {
    for (const st of doc.steps || []) {
      if (`${doc.label} > ${st.label}` === where) return { t, step: st.id };
    }
  }
  return null;
}

// A broken or noted row for a thing with a mark: the row opens its mark
// sheet (the work surface for a mark), and a broken thing's notes — the
// reason it is on this page — sit under the row where they are read.
function markedRow(r, onChange) {
  const sub = r.kind === "workflow"
    ? [setupFitWords(r.key), r.picked ? "this game uses it" : null, r.port ? "comes later" : null].filter(Boolean).join(" - ")
    : r.kind === "action" ? "An action on a step" : null;
  const about = [r.label, r.models].filter(Boolean).join(" — ");
  const row = markRow({ scope: r.scope, key: r.key, title: firstClause(r.label), sub, about, onChange });
  if (!r.notes || !r.notes.length) return row;
  return h("div", { class: "build-row" }, row,
    h("ul", { class: "notes small" }, r.notes.slice(-3).map((n) =>
      h("li", {}, n.text, h("small", { class: "muted" }, n.at ? ` - ${when(n.at)}` : "")))));
}

function buildRow(r, onChange) {
  if (r.kind === "workflow" || r.kind === "action" || r.kind === "kind" || r.kind === "instance") {
    return markedRow(r, onChange);
  }
  if (r.kind === "step") {
    return h("button", { class: "item block", onclick: () => openSheet(h("h2", {}, r.label), stepNotes(r.key, () => { closeSheet(); onChange(); }),
      h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Close")) },
    h("div", { class: "grow" }, h("b", {}, r.label), h("ul", { class: "notes small" }, r.notes.map((n) => h("li", {}, n.text)))));
  }
  if (r.kind === "item") {
    // An open spec item: title and first sentence on the row — the spec's
    // prose is internal, and the rest waits in a fold whose summary says
    // what opening it gives.
    const full = r.text || "";
    const cut = full.indexOf(". ");
    const lead = cut > 0 ? full.slice(0, cut + 1) : full;
    return h("div", { class: "plain-row" }, h("b", {}, r.label),
      full ? h("small", {}, lead) : null,
      full && lead !== full ? h("details", { class: "details" }, h("summary", {}, "The rest of the ask"), h("p", { class: "small" }, full)) : null,
      r.port ? h("small", { class: "muted" }, "Comes later") : null);
  }
  // Seams and open questions: the game's own work, stated plainly — no
  // studio destination exists for them, so the row wears plain text.
  return h("div", { class: "plain-row" }, h("b", {}, r.label), r.text ? h("small", {}, r.text) : null,
    r.port ? h("small", { class: "muted" }, "Comes later") : null);
}

// A missing action, expanded in place (§7.7.4): what the action is,
// which steps offer it, when it arrives, and the deepest door — the step
// itself, on a subject of the type when one exists.
function unwiredFold(r) {
  const reg = app.info.registry;
  const spec = (reg.actions || {})[r.key] || {};
  const setup = spec.setup ? (reg.setups[spec.setup] || {}).label : null;
  return h("details", { class: "item block fold-row", "data-key": r.key },
    h("summary", {}, h("span", { class: "grow" }, h("b", {}, r.label),
      h("small", {}, `${r.where.length} step${r.where.length === 1 ? "" : "s"}${r.port ? " · comes later" : ""}`))),
    h("div", { class: "fold-body" },
      h("p", { class: "small" }, spec.inputs ? `It takes: ${spec.inputs}.` : null,
        setup ? ` When it is set up, it runs on ${setup}.` : null),
      h("p", { class: "small muted" }, r.port ? `It arrives in ${r.port}.` : "It is not scheduled yet."),
      h("div", { class: "list" }, r.where.map((where, i) => {
        const ids = (r.where_ids || [])[i];
        const hit = ids ? { t: ids[0], step: ids[1] } : resolveWhere(where);
        const door = hit ? stepDoor(hit.t, hit.step) : null;
        return h("div", { class: "row between" }, h("span", { class: "small" }, where),
          door ? h("a", { class: "btn small-btn", href: door.href }, door.label) : null);
      }))));
}

// ---- the recipe sheet: viewer + editor (§7.7.4's "open the recipe") --------
//
// One sheet, summoned from the Build page's recipe door. The top half is
// the viewer: the recipe's contents in plain words — the words it fills
// the run form with, the avoid-list, its own model pick, and the parts
// the sheet does not edit (ops, matched views, review views, the sheet
// block) named as counts, never hidden. Below it, the editor: the recipe
// file itself as YAML, saved through the backend's recipe loading — a
// save the loader would refuse comes back with the reasons in words and
// nothing is written. A step with no recipe yet gets the same sheet: the
// viewer says so, and the editor starts from a starter recipe, so saving
// creates the file the Build row is missing.
function recipeStarter(r) {
  const labels = (r.actions || []).map((a) => a.label).join(", ");
  return "# The default recipe for this step. The style lock goes in front of the words.\n" +
    "schema: dd.recipe/1\n" +
    "role: isolated\n" +
    "prompt: \"\"\n" +
    "negative: \"\"\n" +
    "model: null\n" +
    (labels ? `# This step's actions: ${labels}. The words above are what they run with.\n` : "");
}

export async function recipeSheet(typeId, stepId, onSaved) {
  openSheet(h("h2", {}, "Recipe"), h("p", { class: "muted" }, "Loading…"));
  const res = await get(`/recipes/${typeId}/${stepId}`);
  if (!res.ok) { showError(res); closeSheet(); return; }
  const draw = (r, text) => {
    const facts = [];
    if (r.exists) {
      if (r.role) facts.push(`Made as: ${r.role}`);
      facts.push(r.model ? `Its own model: ${r.model}` : "Model: the step's usual setup");
      if (r.ops) facts.push(`${r.ops} picture step${r.ops === 1 ? "" : "s"} run on what it makes`);
      if (r.views && r.views.length) facts.push(`Matched views: ${r.views.join(", ")}`);
      if (r.prepare) facts.push(`${r.prepare} review view${r.prepare === 1 ? "" : "s"} prepared before a check`);
      if (r.sheet) facts.push("Makes a turnaround sheet");
    }
    const box = h("textarea", { class: "json", rows: "14", spellcheck: "false" }, text);
    const errLine = h("p", { class: "small recipe-error", hidden: true });
    const saveBtn = h("button", { class: "btn primary full" }, r.exists ? "Save the recipe" : "Create the recipe");
    saveBtn.onclick = async () => {
      saveBtn.disabled = true;
      errLine.hidden = true;
      const out = await post(`/recipes/${typeId}/${stepId}`, { text: box.value });
      if (!out.ok) {
        errLine.textContent = (out.data && out.data.error) || "That did not work.";
        errLine.hidden = false;
        saveBtn.disabled = false;
        return;
      }
      toast(r.exists ? "Recipe saved" : "Recipe created");
      draw(out.data.recipe, out.data.text);
      if (onSaved) onSaved();
    };
    openSheet(
      h("h2", {}, `${r.step_label} — the recipe`),
      h("p", { class: "small muted" }, `${r.type_label} > ${r.step_label}`),
      r.simulated ? h("p", { class: "small muted" }, "Practice mode — saves stay in practice; the game's real recipe files are not touched.") : null,
      r.exists
        ? h("div", {},
            h("label", { class: "field" }, h("span", {}, "The words it fills the run form with"), h("p", { class: "recipe-words" }, r.prompt || "No words yet.")),
            r.negative ? h("label", { class: "field" }, h("span", {}, "Words to avoid"), h("p", { class: "recipe-words" }, r.negative)) : null,
            facts.length ? h("p", { class: "small muted" }, facts.join(" · ") + ".") : null)
        : h("p", { class: "small" }, "This step has no recipe yet. " +
            (r.actions && r.actions.length
              ? `Its actions (${r.actions.map((a) => a.label).join(", ")}) run with the words a recipe gives them. Saving the recipe below creates it.`
              : "Saving the recipe below creates it.")),
      h("label", { class: "field" }, h("span", {}, "The recipe file (YAML)"), box),
      h("p", { class: "small muted mono" }, `Recipe file: ${r.path}`),
      errLine,
      saveBtn,
      h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Close"));
  };
  const r = res.data.recipe;
  draw(r, r.exists ? r.text : recipeStarter(r));
}

// A missing recipe, expanded in place (§7.7.4): what the action is, the
// step that offers it, what its default recipe means, and the deepest
// door — open the step.
function recipeFold(r, onChange) {
  const reg = app.info.registry;
  // The row carries the ids and the recipe path itself (#508); the label
  // scan below is only a fallback for snapshots older than that fix.
  let found = null;
  if (r.type && r.step) {
    found = { t: r.type, step: r.step, spec: (reg.actions || {})[r.action] || {}, path: r.recipe };
  } else {
    for (const [t, doc] of Object.entries(reg.types || {})) {
      for (const st of doc.steps || []) {
        const where = `${doc.label} > ${st.label}`;
        for (const a of st.actions || []) {
          if (!a.recipe || (reg.recipes_ready || []).includes(a.recipe)) continue;
          const spec = (reg.actions || {})[a.id] || {};
          if (`${spec.label} on ${where}` === r.label) found = { t, step: st.id, spec, path: `depthdriver/recipes/${t}/${st.id}.yaml` };
        }
      }
    }
  }
  const door = found ? stepDoor(found.t, found.step) : null;
  return h("details", { class: "item block fold-row" },
    h("summary", {}, h("span", { class: "grow" }, h("b", {}, r.label), h("small", {}, "Needs its default recipe."))),
    h("div", { class: "fold-body" },
      found && found.spec.inputs ? h("p", { class: "small" }, `It takes: ${found.spec.inputs}.`) : null,
      h("p", { class: "small" }, "A recipe is the step's saved set of defaults: it fills the run form, " +
        "so the step can run without anyone choosing each field. This step has none yet."),
      found ? h("p", { class: "small muted mono" }, `Recipe file: ${found.path}`) : null,
      h("div", { class: "row" },
        found ? h("button", { class: "btn", onclick: () => recipeSheet(found.t, found.step, onChange) }, "Open the recipe") : null,
        door ? h("a", { class: "btn", href: door.href }, door.label) : null)));
}

// One section's rows under their hardware subgroups — the same split as
// BUILD.md ("No hardware needed" first, then "Needs a GPU / ComfyUI").
// The subgroup headings only render when a section actually mixes both
// kinds, and they never carry a count (C3).
function buildGroups(sec, onChange) {
  const groups = sec.groups && sec.groups.length ? sec.groups : [{ title: null, rows: sec.rows }];
  const split = groups.length > 1;
  return h("div", {}, groups.map((g) => h("div", { class: "build-group", "data-needs": g.needs || "" },
    split && g.title ? h("h4", {}, g.title) : null,
    h("div", { class: "list" }, g.rows.map((r) => buildRow(r, onChange))))));
}

function buildGroup(id, title, body) {
  return h("section", { class: "build-sec", "data-sec": id }, h("h3", {}, title), body);
}

async function buildList(onChange) {
  const res = await get("/build");
  if (!res.ok) return errorBox(res.data);
  await loadMarks();
  if (!app.subjects) await loadSubjects();
  const b = res.data;
  const secs = Object.fromEntries(b.sections.map((s) => [s.id, s]));
  const sec = (id) => secs[id] || { rows: [] };
  const unwiredRows = sec("unwired").rows;
  const recipes = unwiredRows.filter((r) => r.kind === "recipe");
  const missingActions = unwiredRows.filter((r) => r.kind === "unwired");
  const groups = [];
  const add = (id, title, rows, render) => { if (rows.length) groups.push(buildGroup(id, title, render(rows))); };
  add("broken", "Broken", sec("broken").rows, (rows) => buildGroups({ ...sec("broken"), rows }, onChange));
  add("recipes", "Missing recipes", recipes, (rows) => h("div", { class: "list" }, rows.map((r) => recipeFold(r, onChange))));
  add("unmarked", "Not marked yet", sec("unmarked").rows, (rows) => unmarkedGroups({ ...sec("unmarked"), rows }));
  add("unwired", "Missing actions", missingActions, (rows) => h("div", { class: "list" }, rows.map(unwiredFold)));
  add("missing", "Missing workflows", sec("missing").rows, (rows) => buildGroups({ ...sec("missing"), rows }, onChange));
  add("seams", "Game seams", sec("seams").rows, (rows) => buildGroups({ ...sec("seams"), rows }, onChange));
  add("decide", "Still to decide", sec("decide").rows, (rows) => buildGroups({ ...sec("decide"), rows }, onChange));
  add("spec", "Open spec items", sec("spec").rows, (rows) => buildGroups({ ...sec("spec"), rows }, onChange));
  add("notes", "Notes", sec("notes").rows, (rows) => buildGroups({ ...sec("notes"), rows }, onChange));
  return h("div", { class: "build-page" },
    readinessLine(b, recipes.length),
    groups.length ? groups : h("p", { class: "t-title" }, "Nothing outstanding."));
}

// Unmarked setups are listed here by name (§7.7.2 — the plan is shown,
// not handed off); the row itself is the door to where the marking work
// happens, and its sub-line says marking happens there. buildRow can't
// render these (its workflow branch is the mark row), so the unmarked
// group renders its own rows.
function unmarkedGroups(sec) {
  const groups = sec.groups && sec.groups.length ? sec.groups : [{ title: null, rows: sec.rows }];
  const split = groups.length > 1;
  return h("div", {}, groups.map((g) => h("div", { class: "build-group", "data-needs": g.needs || "" },
    split && g.title ? h("h4", {}, g.title) : null,
    h("div", { class: "list" }, g.rows.map((r) => {
      const kw = kindWord((app.info.registry.setups[r.key] || {}).kind);
      return h("a", { class: "item brow", href: "#/verify" },
        h("span", { class: "grow" }, h("b", {}, firstClause(r.label)),
          h("small", {}, h("span", { class: "b-kind-inline" }, kw), r.picked ? " · this game uses it" : "")),
        h("span", { class: "b-kind" }, kw),
        h("span", { class: "small muted" }, "Mark it on Verify"));
    })))));
}

// ---- Model setups ------------------------------------------------------------

// Which setups a benchmark batch can measure (a saved file and a
// picture-judged smoke case — the bench suite's own rule, read from its
// payload). Anything else gets silence where its size would go (§7.8.5).
let benchableCache = null;
async function benchable() {
  if (benchableCache) return benchableCache;
  const res = await get("/bench");
  const map = new Map();
  if (res.ok) for (const s of res.data.setups || []) map.set(s.id, !s.excluded);
  benchableCache = map;
  return map;
}

function measureButton(id, label, redraw) {
  return h("button", { class: "btn small-btn", onclick: async (ev) => {
    ev.preventDefault();
    ev.currentTarget.disabled = true;
    const res = await post("/bench/run", { setups: [id], tasks: ["make"] });
    if (!res.ok) { showError(res); ev.currentTarget.disabled = false; return; }
    benchableCache = null;
    toast(`Measuring ${label} — the size lands on Benchmarks.`);
    redraw();
  } }, "Measure");
}

// One candidate in a kind's radio list: its name, its fit with the
// consequence, and only the state that differs from the norm (§7.8.3).
function candidateRow(kind, id, st, ctx) {
  const isPick = ctx.pick.id === id;
  const radio = h("input", { type: "radio", name: `pick-${kind}`, value: id });
  radio.checked = isPick;
  radio.addEventListener("change", async () => {
    if (!radio.checked) return;
    for (const el of document.querySelectorAll(`input[name="pick-${kind}"]`)) el.disabled = true;
    const res = await post("/models", { kind, workflow: id });
    if (!res.ok) { showError(res); ctx.redraw(kind); return; }
    app.info.registry = res.data.registry;
    toast(`Picked ${st.label} for ${kindWord(kind).toLowerCase()}`);
    await loadInfo();
    ctx.redraw(kind);
  });
  const differs = [];
  if (st.file_state === "missing") differs.push("Not saved yet");
  if (ctx.pack && ((ctx.pack.suggests || {})[kind] || []).includes(id)) differs.push(`Suggested by ${ctx.pack.label}`);
  if (isPick && ctx.pick.by === "game") differs.push("The game's pick");
  if (st.lora) differs.push("Takes a LoRA");
  const claim = fitClaim(st.fit);
  return h("label", { class: "cand", "data-workflow": id },
    radio,
    h("span", { class: "grow" }, h("b", {}, st.label),
      h("span", { class: "cand-line" },
        claim ? fitSpan(st.fit) : (ctx.bench.get(id) ? measureButton(id, st.label, () => ctx.redraw(kind)) : null),
        ctx.smokeMixed && st.smoke ? smokeBadge(st) : null),
      differs.length ? h("small", { class: "muted" }, differs.join(" · ")) : null));
}

// A setup's smoke state, read from the smoke ledger — the ledger is the
// only record of what was tested; the page just shows it next to the
// setup it belongs to.
function smokeBadge(st) {
  const s = st.smoke;
  if (!s) return null;
  const ago = s.at && (s.state === "pass" || s.state === "fail") ? ` · ${when(s.at)}` : "";
  return badge(s.state, stateWord(s.state) + ago);
}

// One kind, collapsed (§7.8.3): kind — the pick's short name — its fit
// word. The summary always carries the facts that decide whether to
// open it (§6, the fold rule).
function kindFold(kind, rows, ctx) {
  const reg = app.info.registry;
  const pick = (reg.picks || {})[kind] || {};
  const picked = pick.id ? reg.setups[pick.id] : null;
  const short = fitShort(picked ? picked.fit : null);
  return h("details", { class: "kind-row", "data-kind": kind },
    h("summary", {},
      h("span", { class: "grow" }, h("b", {}, kindWord(kind)),
        h("span", { class: "kind-pick" }, picked ? picked.label : "Nothing picked")),
      short ? h("span", { class: "fit" + (short.tone ? ` fit-${short.tone}` : "") }, short.word) : null,
      h("span", { class: "kind-tops" }, rows.slice(0, 3).map(([id, st]) => st.label).join(" · "))),
    h("div", { class: "fold-body" },
      rows.map(([id, st]) => candidateRow(kind, id, st, { ...ctx, pick })),
      pick.by === "game" ? h("button", { class: "btn ghost full", onclick: async (ev) => {
        ev.currentTarget.disabled = true;
        const res = await post("/models", { kind, workflow: "" });
        if (!res.ok) { showError(res); ev.currentTarget.disabled = false; return; }
        app.info.registry = res.data.registry;
        toast(`Cleared the game's pick for ${kindWord(kind).toLowerCase()}`);
        await loadInfo();
        ctx.redraw(kind);
      } }, "Use this PC's pick instead") : null));
}

// The style pack as a kind in the same list shape (§7.8.6): a current
// pick, and alternatives that are tappable because they are.
function packFold(ctx) {
  const reg = app.info.registry;
  const found = reg.packs || { packs: [], broken: [] };
  const active = reg.pack || null;
  const radio = (value, label, small, checked) => {
    const el = h("input", { type: "radio", name: "pick-style-pack", value });
    el.checked = checked;
    el.addEventListener("change", async () => {
      if (!el.checked) return;
      const res = await post("/style/pack", { pack: value || null });
      if (!res.ok) { showError(res); ctx.redraw("style-pack"); return; }
      app.info.registry = res.data.registry;
      toast(value ? `Style pack ${label}` : "Style pack cleared");
      await loadInfo();
      ctx.redraw("style-pack");
    });
    return h("label", { class: "cand" }, el,
      h("span", { class: "grow" }, h("b", {}, label), small ? h("small", { class: "muted" }, small) : null));
  };
  const chain = active ? Object.entries(active.chain || {}).map(([stage, steps]) =>
    `${human(stage)}: ${steps.map((s) => human(s.step)).join(", ")}`).join(" · ") : "";
  const suggests = active ? Object.entries(active.suggests || {}).map(([kind, wids]) =>
    `${kindWord(kind)}: ${wids.map((w) => (reg.setups[w] || {}).label || w).join(", ")}`).join(" · ") : "";
  return h("details", { class: "kind-row", "data-kind": "style-pack" },
    h("summary", {},
      h("span", { class: "grow" }, h("b", {}, "Style pack"),
        h("span", { class: "kind-pick" }, active ? active.label : "No pack"))),
    h("div", { class: "fold-body" },
      radio("", "No pack", "The style lock stands on its own, and previews are smooth.", !active),
      found.packs.map((p) => radio(`${p.id}@${p.version}`, p.label, `${p.id} ${p.version}`, !!active && active.id === p.id && active.version === p.version)),
      active ? h("div", { class: "pack-facts" },
        active.about ? h("p", { class: "small" }, active.about) : null,
        h("p", { class: "small muted" }, [
          `Preview: ${active.preview === "crisp" ? "crisp (pixels stay sharp)" : "smooth"}`,
          active.sizes && (active.sizes.canvas_px || active.sizes.source_px)
            ? `Canvas ${active.sizes.canvas_px || "—"}, source ${active.sizes.source_px || "—"}` : null,
          chain ? `Default chain — ${chain}` : null,
          suggests ? `Suggests — ${suggests}` : null].filter(Boolean).join(" · "))) : null,
      found.broken.length ? h("div", {},
        h("p", { class: "small muted" }, "Packs that will not load:"),
        found.broken.map((bk) => h("p", { class: "small muted" }, `${String(bk.path || "").split("/").pop()}: ${bk.problem}`))) : null));
}

// The style lock's LoRAs as a kind in the same list shape (§7.8.6): the
// lock names the files; saving writes the game's [style] loras (a
// practice pick in practice mode). A LoRA only reaches a run whose
// model setup takes one.
function loraFold(ctx) {
  const reg = app.info.registry;
  const loras = reg.loras || [];
  const takes = Object.values(reg.setups).filter((st) => st.lora);
  const name = h("input", { type: "text", "data-field": "lora-name", placeholder: "LoRA file name, e.g. my-style.safetensors" });
  const strength = h("input", { type: "number", "data-field": "lora-strength", step: "0.05", min: "0", max: "1", placeholder: "Strength (0-1)" });
  const save = async (next, what) => {
    const res = await post("/style/loras", { loras: next });
    if (!res.ok) { showError(res); return false; }
    app.info.registry = res.data.registry;
    toast(what);
    await loadInfo();
    ctx.redraw("loras");
    return true;
  };
  return h("details", { class: "kind-row", "data-kind": "loras" },
    h("summary", {},
      h("span", { class: "grow" }, h("b", {}, "Style lock LoRAs"),
        h("span", { class: "kind-pick" }, loras.length ? loras.map((l) => l.name).join(", ") : "None"))),
    h("div", { class: "fold-body" },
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
          if (!await save(next, `Added ${name.value.trim()} to the style lock`)) ev.currentTarget.disabled = false;
        } }, "Add")),
      h("p", { class: "small muted" }, takes.length
        ? `Takes a LoRA: ${takes.map((st) => st.label).join(", ")}. The rest use the lock's words only.`
        : "No model setup here takes a LoRA yet.")));
}

// The PC in one line (§7.8.1): the profile's size, then the picks' fit
// summary — fit detail lives on the rows, not here.
function pcLine() {
  const p = app.info.profile || {};
  const reg = app.info.registry;
  const head = p.vram_gb ? `This PC: ${p.vram_gb} GB` : `This PC: ${p.label || "no profile"}`;
  if (!p.vram_gb) return h("div", { class: "t-display verdict-line" }, head);
  let dont = 0, tight = 0, heavy = 0, unmeasured = 0, measured = 0;
  for (const pick of Object.values(reg.picks || {})) {
    const st = pick.id ? reg.setups[pick.id] : null;
    if (!st) continue;
    if (!st.fit || st.fit.peak_mib === null || st.fit.peak_mib === undefined) { unmeasured++; continue; }
    measured++;
    if (st.fit.state === "too_big") dont++;
    else if (st.fit.state === "tight") tight++;
    else if (st.fit.state === "heavy") heavy++;
  }
  const parts = [];
  if (dont) parts.push(`${dont} pick${dont === 1 ? " doesn't" : "s don't"} fit`);
  if (tight) parts.push(`${tight} tight`);
  if (heavy) parts.push(`${heavy} heavy — slow`);
  if (unmeasured) parts.push(measured ? `${unmeasured} pick${unmeasured === 1 ? "" : "s"} not measured yet` : "no pick measured yet");
  if (!parts.length) parts.push("all picks fit");
  return h("div", { class: "t-display verdict-line" }, `${head} — ${parts.join(", ")}.`);
}

async function setupsList(redraw) {
  await loadMarks();
  const bench = await benchable();
  const reg = app.info.registry;
  const ctx = { redraw, bench, pack: reg.pack || null, smokeMixed: false };
  // Background-uniform states are stated once, at the top (§7.8.4): the
  // marks (nothing marked yet — marks live on Verify) and the smoke
  // states, when every setup shares one.
  const anyMark = Object.values((app.marks || {}).workflows || {}).some((m) => m && (m.state === "working" || m.state === "broken"));
  const smokeStates = new Set(Object.values(reg.setups).map((st) => st.smoke && st.smoke.state).filter(Boolean));
  const uniformSmoke = smokeStates.size === 1 ? [...smokeStates][0] : null;
  ctx.smokeMixed = !uniformSmoke && smokeStates.size > 1;
  const kinds = KIND_ORDER.filter((k) => Object.values(reg.setups).some((st) => st.kind === k));
  const kindRows = kinds.map((kind) => {
    const rows = Object.entries(reg.setups).filter(([, st]) => st.kind === kind);
    // The picked setup leads its kind's list; the rest follow in
    // catalog order (the registry's own order). A game or profile pick
    // may name a workflow whose own kind is another one (the pick is
    // the game's choice for this work, not a kind match) — the pick
    // belongs in the list regardless, or the fold would name a pick
    // its own candidates do not contain.
    const pick = (reg.picks || {})[kind] || {};
    if (pick.id && reg.setups[pick.id] && !rows.some(([id]) => id === pick.id)) {
      rows.unshift([pick.id, reg.setups[pick.id]]);
    }
    rows.sort((a, b2) => (a[0] === pick.id ? -1 : 0) - (b2[0] === pick.id ? -1 : 0));
    return kindFold(kind, rows, ctx);
  });
  const packRow = packFold(ctx);
  const loraRow = loraFold(ctx);
  const searchable = [...kindRows, packRow, loraRow];
  // Search and the kind index appear together, at the E6 threshold: more
  // kinds than a screenful makes the list a directory, not a scroll.
  let tools = null;
  if (kinds.length > 8) {
    const search = h("input", { type: "text", "data-field": "setups-search", placeholder: "Search kinds and setups", class: "setups-search" });
    const apply = () => {
      const q = search.value.trim().toLowerCase();
      for (const el of searchable) {
        const kind = el.dataset.kind;
        if (!q) { el.hidden = false; continue; }
        if (kind === "style-pack" || kind === "loras") {
          el.hidden = !(kind === "style-pack" ? "style pack" : "style lock loras").includes(q)
            && !el.textContent.toLowerCase().includes(q);
          continue;
        }
        const words = [kindWord(kind), ...Object.entries(reg.setups).filter(([, st]) => st.kind === kind).map(([, st]) => st.label)];
        el.hidden = !words.some((w) => w.toLowerCase().includes(q));
      }
    };
    search.addEventListener("input", apply);
    tools = h("div", { class: "setups-tools" }, search,
      h("div", { class: "index-chips" }, kinds.map((kind) =>
        h("button", { class: "chip", onclick: () => {
          const el = kindRows[kinds.indexOf(kind)];
          el.hidden = false;
          el.scrollIntoView({ block: "start" });
        } }, kindWord(kind)))));
    // A redraw (the live beat, a pick) rebuilds the list; the search the
    // person typed is carried by live.preserve and re-applied here.
    setTimeout(apply, 0);
  }
  return h("div", { class: "setups-page" },
    pcLine(),
    anyMark ? null : h("p", { class: "small muted top-note" }, "Nothing here is marked yet; marks live on ", h("a", { href: "#/verify" }, "Verify"), "."),
    uniformSmoke ? h("p", { class: "small muted top-note" }, `Smoke: every setup is ${stateWord(uniformSmoke)} — the record lives on `, h("a", { href: "#/smoke" }, "Smoke"), ".") : null,
    tools,
    h("div", { class: "kind-grid" }, searchable));
}

export async function buildPage({ query }) {
  const show = query.show === "setups" ? "setups" : "list";
  const holder = h("div");
  const draw = async (forceOpen) => {
    await live.preserve(holder, async () => {
      holder.replaceChildren(show === "setups" ? await setupsList(draw) : await buildList(draw));
    });
    if (forceOpen) {
      const d = holder.querySelector(`details[data-kind="${forceOpen}"]`);
      if (d) d.open = true;
    }
  };
  // The live beat: marks land from Verify and other windows, picks land
  // from other windows, and a setup's smoke badge moves when the watcher
  // records a run — so the page re-reads while it sits open. A failed
  // read keeps the page as it is; the redraw keeps folds and scroll.
  const liveRefresh = async () => {
    if (show !== "setups") { const probe = await get("/build"); if (!probe.ok) return; }
    await loadInfo();
    await draw();
  };
  await draw();
  return { title: show === "setups" ? "Model setups" : "Build", node: holder,
    tab: "build", refresh: liveRefresh, refreshSeconds: 5 };
}
