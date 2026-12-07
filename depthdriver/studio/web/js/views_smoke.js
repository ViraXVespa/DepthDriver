// Smoke: this PC's live generation checks — real workflows and studio actions run against
// ComfyUI one at a time and judged by the studio's own checkers. The runs happen on the PC
// (dd smoke, or the background watcher when the card is idle); this page is where the results
// live: coverage at a glance, every case's last run, and the kept outputs each verdict was
// based on, so anything can be eyeballed from here instead of trusting the numbers.
import { get } from "./api.js";
import { app } from "./state.js";
import { errorBox, h, when } from "./ui.js";
import { viewer } from "./glb.js";

const STATE_WORDS = {
  pass: "Passed", fail: "Failed", unjudged: "Ran, unjudged", stale: "Stale",
  never: "Never run", skipped: "Skipped", missing: "No workflow saved",
  interrupted: "Interrupted", "workflow-only": "Workflows pass",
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

// ---- one case -------------------------------------------------------------------------

function caseRow(row, skipReasons) {
  const e = row.entry;
  const kids = [
    h("div", { class: "row between" }, h("b", {}, row.label),
      h("span", { class: "badge " + row.state }, stateWord(row.state))),
  ];
  if (row.state === "skipped" && row.case && skipReasons[row.case])
    kids.push(h("p", { class: "small muted" }, skipReasons[row.case]));
  else if (STATE_NOTES[row.state])
    kids.push(h("p", { class: "small muted" }, STATE_NOTES[row.state]));
  if (e) {
    const meta = [`Last run ${when(e.at)}`];
    if (e.by) meta.push(`by ${e.by}`);
    if (e.machine) meta.push(`on ${e.machine}`);
    if (e.seconds !== null && e.seconds !== undefined) meta.push(`took ${duration(e.seconds)}`);
    if (e.vram_mib) meta.push(`peak card memory ${Number(e.vram_mib).toLocaleString()} MB`);
    kids.push(h("p", { class: "small muted" }, meta.join(" · ")));
    if (row.state === "stale" && e.verdict)
      kids.push(h("p", { class: "small" }, `That run ${e.verdict === "pass" ? "passed" : e.verdict === "fail" ? "failed" : "ran unjudged"}.`));
    if ((e.problems || []).length)
      kids.push(h("ul", { class: "small" }, e.problems.map((p) => h("li", {}, p))));
    const measures = Object.entries(e.measurements || {}).filter(([, v]) => v !== null && typeof v !== "object");
    if (measures.length)
      kids.push(h("div", { class: "smoke-measures" },
        measures.map(([k, v]) => h("div", { class: "smoke-measure" },
          h("span", { class: "muted" }, measureWord(k)), h("b", {}, measureValue(v))))));
    kids.push(artifactBlock("What it made", e.artifacts));
    if ((e.fail_artifacts || []).length && e.fail_at && e.fail_at !== e.at)
      kids.push(artifactBlock(`Kept from the failing run (${when(e.fail_at)})`, e.fail_artifacts));
    if ((e.notProven || []).length)
      kids.push(h("details", { class: "details" }, h("summary", {}, "What this run does not prove"),
        h("ul", { class: "small" }, e.notProven.map((t) => h("li", {}, t)))));
  }
  return h("div", { class: "card smoke-row", "data-case": row.case || "" }, kids);
}

function group(title, rows, skipReasons, open) {
  return h("details", { class: "card verify-group", open: open || undefined },
    h("summary", {}, `${title} · ${rows.length}`),
    h("div", { class: "list" }, rows.map((r) => caseRow(r, skipReasons))));
}

export async function smoke() {
  const res = await get("/smoke");
  if (!res.ok) return { title: "Smoke", node: errorBox(res.data), tab: "smoke", back: "#/" };
  const d = res.data;
  const pct = d.total ? Math.round((100 * d.covered) / d.total) : 100;
  const chipFor = (state, word) => (d.counts[state]
    ? h("span", { class: "chip" }, `${d.counts[state]} ${word}`) : null);
  const node = h("div", {},
    h("div", { class: "card" },
      h("div", { class: "row between" }, h("b", {}, `${d.covered} of ${d.total} covered by a passing run`),
        d.simulated ? h("span", { class: "chip sim" }, "Practice") : null),
      h("div", { class: "bar", style: { marginTop: "8px" } }, h("div", { style: { width: `${pct}%` } })),
      h("p", { class: "small muted" },
        "Smoke runs are real generations on this PC, one workflow or action at a time, judged by the studio's own checkers. " +
        "They run from the PC with dd smoke, or in the background when the card is idle. " +
        "Each run keeps what it made, below, so a verdict can be checked by eye."),
      h("div", { class: "count-pills" },
        chipFor("fail", "failed"), chipFor("stale", "stale"), chipFor("never", "never run"),
        chipFor("unjudged", "ran, unjudged"), chipFor("interrupted", "interrupted"),
        chipFor("skipped", "skipped"), chipFor("missing", "no workflow saved"))),
    group("Workflows", d.workflows, d.skip_reasons || {}, true),
    group("Actions", d.actions, d.skip_reasons || {}, false),
    h("details", { class: "card verify-group" },
      h("summary", {}, `Model files · ${d.models.length}`),
      h("div", { class: "list" }, d.models.map((m) => h("div", { class: "card smoke-row" },
        h("div", { class: "row between" }, h("b", {}, m.file),
          h("span", { class: "badge " + m.state }, stateWord(m.state))),
        h("p", { class: "small muted" }, `Loaded by ${m.workflows.map(workflowLabel).join(", ")}`))))));
  return { title: "Smoke", node, tab: "smoke", back: "#/" };
}
