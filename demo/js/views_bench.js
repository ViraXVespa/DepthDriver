// Benchmarks: model setups measured against each other — the smoke cases repeated with
// fixed seeds and scored (accuracy, speed, VRAM peak, style-lock adherence, consistency,
// tune turns to approval for editors). Every result picture is kept, so two setups'
// attempts at the same task can be looked at side by side. Batches run on this PC from
// here or from `dd bench`; this page is where their results live.
import { get, post } from "./api.js";
import * as live from "./live.js";
import { errorBox, h, toast } from "./ui.js";

const TASK_WORDS = { make: "Make", style: "Style lock", tune: "Tune to approval" };

function pct(v) { return v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`; }
function num(v, unit = "") { return v === null || v === undefined ? "—" : `${Number(v).toLocaleString()}${unit}`; }

function scoreLine(row) {
  const make = row.tasks.make || {};
  const bits = [`accuracy ${pct(make.accuracy)}`, `median ${num(make.median_seconds, " s")}`,
                `peak ${num(make.peak_vram_mib, " MiB")}`];
  const cons = (make.consistency || {}).off_palette_worst;
  if (cons !== null && cons !== undefined) bits.push(`consistency (worst off-palette) ${pct(cons)}`);
  const style = row.tasks.style || {};
  if (style.accuracy !== undefined) bits.push(`style accuracy ${pct(style.accuracy)} · adherence ${pct(style.adherence)}`);
  const tune = row.tasks.tune || {};
  if (tune.status !== undefined) {
    bits.push(tune.turns !== null && tune.turns !== undefined
      ? `tune: ${tune.turns} turn(s) to approval`
      : `tune: no approval (${tune.status})`);
  }
  return bits.join(" · ");
}

function fitLine(row) {
  const cat = row.catalog_mib !== null && row.catalog_mib !== undefined
    ? `catalog ${num(row.catalog_mib, " MiB")}`
    : row.catalog_est_mib ? `catalog estimate ${num(row.catalog_est_mib, " MiB")}` : "catalog: no number yet";
  const fit = row.fit;
  const fitWords = !fit ? "no measured peak to fit"
    : fit.id ? `fits the ${fit.label} profile` : "no shipped profile fits its measured peak";
  const cand = row.candidate ? ` Mark candidate: ${row.candidate}.` : "";
  return `${cat}; ${fitWords}.${cand}`;
}

function pictureStrip(batch, setupId, task, entry) {
  const cells = [];
  for (const run of entry.runs || []) {
    for (const art of run.artifacts || []) {
      if (!/\.(png|jpe?g|webp)$/i.test(art.name)) continue;
      const caption = `${TASK_WORDS[task] || task} · seed ${run.seed ?? "—"} · ${run.verdict}`;
      cells.push(h("figure", { class: "compare-cell" },
        art.exists
          ? h("img", { src: art.url, alt: caption, loading: "lazy" })
          : h("p", { class: "muted" }, "This picture was removed from the kept store."),
        h("figcaption", { class: "muted" }, caption)));
    }
  }
  if (!cells.length) return null;
  return h("div", {}, h("h4", {}, `${TASK_WORDS[task] || task} — every result, side by side`),
           h("div", { class: "compare-grid" }, ...cells));
}

function batchView(data) {
  const kids = [];
  const batch = data.batch;
  if (!batch) {
    kids.push(h("p", { class: "muted" },
      "No benchmark batch has been run on this PC yet. Pick setups below and run one, or run `dd bench` in a terminal."));
    return kids;
  }
  kids.push(h("p", { class: "muted" },
    `Batch ${batch.id} — ${String(batch.at || "").slice(0, 10)} on ${batch.machine || "this PC"}`
    + ` (profile ${batch.profile || "unknown"}, seeds ${(batch.seeds || []).join(", ")}).`
    + (data.simulated ? " This is a made-up practice batch: the scores demonstrate the page, and no pictures were kept." : "")));
  const rowsById = Object.fromEntries((data.rows || []).map((r) => [r.id, r]));
  for (const [setupId, tasks] of Object.entries(batch.setups || {})) {
    const row = rowsById[setupId] || { tasks: {}, catalog_mib: null, fit: null, candidate: null };
    const card = [h("h3", {}, row.label || setupId), h("p", {}, scoreLine(row)), h("p", { class: "muted" }, fitLine(row))];
    for (const [task, entry] of Object.entries(tasks || {})) {
      const strip = pictureStrip(batch, setupId, task, entry);
      if (strip) card.push(strip);
    }
    kids.push(h("section", { class: "card" }, ...card));
  }
  return kids;
}

function runForm(data, draw) {
  const run = data.run || {};
  if (run.running) {
    return h("section", { class: "card" },
      h("h3", {}, "A batch is running"),
      h("pre", { class: "log" }, (run.lines || []).join("\n") || "Starting…"),
      h("button", { class: "btn", onclick: async () => { await post("/bench/cancel", {}); toast("Cancelling — the run in flight stops and nothing is recorded."); draw(); } },
        "Cancel the batch"));
  }
  const checks = [];
  const boxes = [];
  for (const s of data.setups || []) {
    if (s.excluded) {
      boxes.push(h("p", { class: "muted" }, `${s.label} — not benchmarked: ${s.excluded}`));
      continue;
    }
    const box = h("input", { type: "checkbox", checked: true, value: s.id });
    checks.push(box);
    boxes.push(h("label", { class: "check" }, box, ` ${s.label} (${s.tasks.map((t) => TASK_WORDS[t] || t).join(", ")})`));
  }
  const taskBoxes = [];
  const taskChecks = [];
  for (const t of ["make", "style", "tune"]) {
    const box = h("input", { type: "checkbox", checked: true, value: t });
    taskChecks.push(box);
    taskBoxes.push(h("label", { class: "check" }, box, ` ${TASK_WORDS[t]}`));
  }
  const start = async () => {
    const setups = checks.filter((b) => b.checked).map((b) => b.value);
    const tasks = taskChecks.filter((b) => b.checked).map((b) => b.value);
    if (!setups.length) { toast("Pick at least one setup."); return; }
    if (!tasks.length) { toast("Pick at least one task."); return; }
    const res = await post("/bench/run", { setups, tasks });
    if (!res.ok) { toast((res.data && res.data.error) || "The batch did not start."); return; }
    toast("Benchmark batch started — this page follows it.");
    draw();
  };
  // The button and the running count sit above the checklist: choosing three
  // setups out of forty used to mean scrolling the whole list to act, with
  // no count of what was ticked (audit F11).
  const chosen = h("span", { class: "small" }, "");
  const recount = () => { chosen.textContent = `${checks.filter((b) => b.checked).length} of ${checks.length} setups chosen`; };
  for (const b of checks) b.addEventListener("change", recount);
  recount();
  return h("section", { class: "card" },
    h("h3", {}, "Run a batch"),
    ...(run.error ? [h("p", { class: "muted" }, `The last batch stopped: ${run.error}`)] : []),
    h("div", {}, ...taskBoxes),
    h("div", { class: "row between", style: { margin: "10px 0" } }, chosen,
      h("button", { class: "btn", onclick: start }, "Run the batch")),
    h("div", {}, ...boxes));
}

function benchPage(data, draw) {
  return h("div", {},
    h("p", { class: "muted" },
      "Model setups, measured against each other: the smoke cases repeated with fixed seeds and scored. "
      + "A benchmark proves performance, not rigging — the Smoke page is the rigging record."),
    ...batchView(data),
    runForm(data, draw));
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
