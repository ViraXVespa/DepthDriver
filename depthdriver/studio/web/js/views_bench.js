// Benchmarks: "which setup should I pick, measured how?" (rebuild
// design §7.10). The page opens with the latest batch as a comparison
// table — one row per measured setup, the deciding numbers as columns
// with their units, the current pick marked, sortable by the columns
// picks turn on. A result that cannot be placed beside its rivals is
// not yet information, so prose metric strings do not exist here, and
// neither do fit verdicts (fit lives on Model setups, §7.8, where the
// profiles are introduced). Provenance is one quiet line under the
// table; what a benchmark proves lives behind it, never in front of
// the data. Run is a sheet, not half the page: its selection starts
// from the smart default — the pick per kind plus any named challenger
// (a setup the latest batch named a mark candidate) — never from
// everything (failings C9).
import { get, post } from "./api.js";
import * as live from "./live.js";
import { closeSheet, errorBox, h, openSheet, toast } from "./ui.js";
import { badge } from "./states.js";

const TASK_WORDS = { make: "Make", style: "Style lock", tune: "Tune to approval" };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function pct(v) { return v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`; }
function num(v, unit = "") { return v === null || v === undefined ? "—" : `${Number(v).toLocaleString()}${unit}`; }
function dayOf(iso) {
  const d = new Date(iso || "");
  return isNaN(d) ? String(iso || "").slice(0, 10) : `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}

// ---- the comparison table -------------------------------------------------
// Sort state lives outside the redraw, like Verify's filter: the live
// beat rebuilds the table, never the reader's chosen order.
let sortKey = "label", sortDir = 1;

const COLUMNS = [
  { key: "label", word: "Setup", value: (r) => r.label || r.id, render: (r) => r.label || r.id },
  { key: "speed", word: "Speed", value: (r) => (r.tasks.make || {}).median_seconds,
    render: (r) => num((r.tasks.make || {}).median_seconds, " s") },
  { key: "peak", word: "Peak memory", value: (r) => (r.tasks.make || {}).peak_vram_mib,
    render: (r) => num((r.tasks.make || {}).peak_vram_mib, " MiB") },
  { key: "accuracy", word: "Accuracy", value: (r) => (r.tasks.make || {}).accuracy,
    render: (r) => pct((r.tasks.make || {}).accuracy) },
  { key: "adherence", word: "Adherence", value: (r) => (r.tasks.style || {}).adherence,
    render: (r) => pct((r.tasks.style || {}).adherence) },
  // Second-rank columns join at desktop width (§7.10): the table takes
  // the full width and gains them; the facts exist at phone width in
  // no second representation — they are simply not columns there.
  { key: "consistency", word: "Consistency", rank2: true,
    value: (r) => ((r.tasks.make || {}).consistency || {}).off_palette_worst,
    render: (r) => { const v = ((r.tasks.make || {}).consistency || {}).off_palette_worst;
                     return v === null || v === undefined ? "—" : `worst off-palette ${pct(v)}`; } },
  { key: "style_accuracy", word: "Style accuracy", rank2: true,
    value: (r) => (r.tasks.style || {}).accuracy, render: (r) => pct((r.tasks.style || {}).accuracy) },
];

function sortedRows(rows, picks) {
  const col = COLUMNS.find((c) => c.key === sortKey) || COLUMNS[0];
  return [...rows].sort((a, b) => {
    const va = col.value(a), vb = col.value(b);
    if (va === null || va === undefined) return 1;
    if (vb === null || vb === undefined) return -1;
    const d = typeof va === "string" ? String(va).localeCompare(String(vb)) : va - vb;
    return d * sortDir;
  }).map((r) => ({ row: r, pick: !!picks[r.id] }));
}

function benchTable(data, draw) {
  const picks = Object.fromEntries((data.setups || []).filter((s) => s.pick).map((s) => [s.id, true]));
  const head = h("tr", {}, COLUMNS.map((c) => h("th", { class: c.rank2 ? "rank2" : "" },
    h("button", { class: "th-sort" + (sortKey === c.key ? " on" : ""),
      onclick: () => { if (sortKey === c.key) sortDir *= -1; else { sortKey = c.key; sortDir = 1; } draw(); } },
      c.word, sortKey === c.key ? (sortDir > 0 ? " ↑" : " ↓") : ""))));
  const body = sortedRows(data.rows || [], picks).map(({ row, pick }) =>
    h("tr", { class: pick ? "pick-row" : "" },
      COLUMNS.map((c, i) => h("td", { class: c.rank2 ? "rank2" : "" },
        i === 0
          ? h("span", {}, h("b", {}, c.render(row)), pick ? h("span", { class: "pick-tag" }, "The pick") : null,
              row.candidate ? h("span", { class: "small muted" }, ` · named a ${row.candidate} candidate`) : null)
          : c.render(row)))));
  return h("div", { class: "bench-table-wrap" },
    h("table", { class: "bench-table" }, h("thead", {}, head), h("tbody", {}, ...body)));
}

function provenance(data) {
  const batch = data.batch;
  if (data.simulated) {
    return h("p", { class: "small muted prov-line" },
      "Practice — this batch is made up to show the page; nothing here ran on a PC.");
  }
  if (!batch) return null;
  return h("details", { class: "prov" },
    h("summary", {}, `Batch of ${dayOf(batch.at)} · this PC · seeds fixed`),
    h("div", { class: "prov-body" },
      h("p", { class: "small" }, "A benchmark proves performance, not rigging — the Smoke page is the rigging record."),
      h("p", { class: "small muted" },
        `Batch ${batch.id} · ran on ${batch.machine || "this PC"} · profile ${batch.profile || "unknown"} · seeds ${(batch.seeds || []).join(", ")}.`)));
}

// ---- the kept pictures, as comparison grids -------------------------------
// Every result picture is kept, so two setups' attempts at the same
// task can be looked at side by side: one card per task (the shared
// ask), one cell per attempt (the member itself, §6).
function pictureGrids(data) {
  const batch = data.batch;
  if (!batch) return [];
  const labels = Object.fromEntries((data.rows || []).map((r) => [r.id, r.label || r.id]));
  const out = [];
  for (const task of ["make", "style", "tune"]) {
    const cells = [];
    for (const [setupId, tasks] of Object.entries(batch.setups || {})) {
      const entry = (tasks || {})[task];
      if (!entry) continue;
      for (const run of entry.runs || []) {
        for (const art of run.artifacts || []) {
          if (!/\.(png|jpe?g|webp)$/i.test(art.name)) continue;
          const facts = `seed ${run.seed ?? "—"} · ${num(run.seconds, " s")}`;
          cells.push(h("figure", { class: "compare-cell" + (run.verdict === "fail" ? " edge-fail" : run.verdict === "pass" ? " edge-ok" : "") },
            art.exists
              ? h("img", { class: "smoke-img", src: art.url, alt: `${labels[setupId] || setupId} — ${TASK_WORDS[task] || task}`, loading: "lazy" })
              : h("p", { class: "muted" }, "This picture was removed from the kept store."),
            h("figcaption", {}, h("b", {}, labels[setupId] || setupId), " ",
              badge(run.verdict === "pass" ? "passed" : run.verdict === "fail" ? "failed" : "unknown"),
              h("div", { class: "small muted" }, facts))));
        }
      }
    }
    if (cells.length) out.push(h("section", { class: "card" },
      h("h3", {}, `${TASK_WORDS[task] || task} — every result, side by side`),
      h("div", { class: "compare-grid" }, ...cells)));
  }
  return out;
}

// ---- the Run sheet ----------------------------------------------------------
function smartDefault(data) {
  const candidates = new Set((data.rows || []).filter((r) => r.candidate).map((r) => r.id));
  return new Set((data.setups || []).filter((s) => !s.excluded && (s.pick || candidates.has(s.id))).map((s) => s.id));
}

function runSheet(data, draw) {
  const runnable = (data.setups || []).filter((s) => !s.excluded);
  const excluded = (data.setups || []).filter((s) => s.excluded);
  const chosen = smartDefault(data);
  const boxes = new Map();
  const chosenLine = h("span", { class: "small" }, "");
  const recount = () => { chosenLine.textContent = `${chosen.size} of ${runnable.length} setups chosen`; };
  const setupRows = runnable.map((s) => {
    const box = h("input", { type: "checkbox", checked: chosen.has(s.id), value: s.id });
    boxes.set(s.id, box);
    box.addEventListener("change", () => { if (box.checked) chosen.add(s.id); else chosen.delete(s.id); recount(); });
    return h("label", { class: "check" }, box,
      h("span", {}, ` ${s.label}`, s.pick ? h("span", { class: "pick-tag" }, "The pick") : null,
        h("span", { class: "small muted" }, ` · ${s.kind}${s.mark && s.mark !== "untested" ? ` · marked ${s.mark}` : ""}`)));
  });
  const setAll = (pickFn, words) => () => {
    chosen.clear();
    for (const s of runnable) if (pickFn(s)) chosen.add(s.id);
    for (const [id, box] of boxes) box.checked = chosen.has(id);
    recount();
    toast(words);
  };
  const taskBoxes = [];
  const taskChecks = [];
  for (const t of ["make", "style", "tune"]) {
    const box = h("input", { type: "checkbox", checked: true, value: t });
    taskChecks.push(box);
    taskBoxes.push(h("label", { class: "check" }, box, ` ${TASK_WORDS[t]}`));
  }
  const start = async () => {
    const setups = [...chosen];
    const tasks = taskChecks.filter((b) => b.checked).map((b) => b.value);
    if (!setups.length) { toast("Pick at least one setup."); return; }
    if (!tasks.length) { toast("Pick at least one task."); return; }
    const res = await post("/bench/run", { setups, tasks });
    if (!res.ok) { toast((res.data && res.data.error) || "The batch did not start.", 4200, "failed"); return; }
    closeSheet();
    toast("Benchmark batch started — this page follows it.");
    draw();
  };
  recount();
  openSheet(
    h("h2", {}, "Run a batch"),
    h("p", { class: "small muted" }, "The selection starts from the pick for each kind, plus any setup the last batch named a candidate. Widen it only on purpose."),
    h("div", {}, ...taskBoxes),
    h("div", { class: "row", style: { margin: "10px 0" } },
      h("button", { class: "chip", onclick: setAll((s) => s.pick, "Picks only.") }, "Picks only"),
      h("button", { class: "chip", onclick: setAll((s) => !s.mark || s.mark === "untested", "Unmarked setups.") }, "Unmarked"),
      h("button", { class: "chip", onclick: setAll(() => true, "Every setup that can be benchmarked.") }, "All")),
    h("div", {}, ...setupRows),
    excluded.length
      ? h("details", { class: "details" }, h("summary", {}, `${excluded.length} setup${excluded.length === 1 ? "" : "s"} can't be benchmarked`),
          excluded.map((s) => h("p", { class: "small muted" }, `${s.label} — ${s.excluded}`)))
      : null,
    h("div", { class: "row between", style: { marginTop: "10px" } }, chosenLine,
      h("button", { class: "btn primary", onclick: start }, "Run the batch")),
    h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Cancel"));
}

function benchPage(data, draw) {
  const run = data.run || {};
  const kids = [];
  if (data.batch) {
    kids.push(benchTable(data, draw), provenance(data));
  } else if (data.simulated) {
    kids.push(provenance(data));
  } else {
    kids.push(h("p", { class: "muted" },
      "No benchmark batch has been run on this PC yet. Run one and its results stand here as a table, or run `dd bench` in a terminal."));
  }
  if (run.running) {
    kids.push(h("section", { class: "card" },
      h("h3", {}, "A batch is running"),
      h("pre", { class: "log" }, (run.lines || []).join("\n") || "Starting…"),
      h("button", { class: "btn", onclick: async () => { await post("/bench/cancel", {}); toast("Cancelling — the run in flight stops and nothing is recorded."); draw(); } },
        "Cancel the batch")));
  } else {
    kids.push(h("div", { class: "row", style: { margin: "12px 0" } },
      h("button", { class: "btn primary", onclick: () => runSheet(data, draw) }, "Run a batch"),
      run.error ? h("span", { class: "small muted" }, `The last batch stopped: ${run.error}`) : null));
  }
  kids.push(...pictureGrids(data));
  return h("div", {}, ...kids);
}

export async function bench() {
  const holder = h("div");
  const draw = async () => {
    const res = await get("/bench");
    if (!res.ok) { holder.replaceChildren(errorBox(res.data)); return; }
    holder.replaceChildren(benchPage(res.data, draw));
  };
  const liveRefresh = async () => {
    const res = await get("/bench");
    if (!res.ok) return;
    await live.preserve(holder, async () => holder.replaceChildren(benchPage(res.data, draw)));
  };
  await draw();
  return { title: "Benchmarks", node: holder, tab: "bench", back: "#/", refresh: liveRefresh, refreshSeconds: 5 };
}
