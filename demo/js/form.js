// Rendering a catalog form plan (form_plan.js): one control per declared field.
// The studio has no per-action form code — the action form and the adjust panel
// both render what the catalog declares.
import { fileUrl, post } from "./api.js";
import { app } from "./state.js";
import { h, when } from "./ui.js";
import { human, VIEW_WORD } from "./subject_ui.js";
import { planForm } from "./form_plan.js";

export { planForm };

function control(p, ctx) {
  if (p.control === "picture") {
    const opts = (ctx.pools || {})[p.pool] || [];
    let chosen = p.value || "";
    const grid = h("div", { class: "thumbs pick" });
    const draw = () => grid.replaceChildren(...(opts.length ? opts.map((x) => h("button", { class: "thumb " + (x.path === chosen ? "chosen" : ""), onclick: () => { chosen = chosen === x.path ? "" : x.path; draw(); } },
      x.kind === "mesh" ? h("div", { class: "glbmark" }, "3D") : h("img", { src: fileUrl(x.path, x.mtime), alt: "picture" }),
      x.view ? h("span", { class: "view-tag" }, VIEW_WORD[x.view]) : null,
      x.mtime ? h("span", { class: "view-tag", style: { left: "4px", right: "auto", top: "auto", bottom: "4px" } }, when(x.mtime)) : null)) : [h("p", { class: "muted small" }, "Nothing to pick yet.")]));
    draw();
    return { el: h("div", { class: "field" }, h("span", {}, p.label), grid), read: () => chosen };
  }
  if (p.control === "sheet") {
    // Bringing in outside art: pick the file and it uploads to the subject's
    // ingest folder at once (nothing is registered yet); "Show the slices"
    // previews the grid slicing from the form's own columns/rows, so what
    // will be committed is on screen before the run. The value is the stored
    // file's path, which the ingest run then slices for real.
    let stored = "";
    const file = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp" });
    const note = h("small", { class: "help" });
    const sheetImg = h("img", { class: "big-img", alt: "the sheet" });
    sheetImg.style.display = "none";
    const slices = h("div", { class: "thumbs" });
    const previewBtn = h("button", { class: "btn full" }, "Show the slices");
    previewBtn.style.display = "none";
    file.addEventListener("change", async () => {
      const f = file.files[0];
      if (!f) return;
      note.textContent = "Uploading…";
      const b64 = await new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = bad; r.readAsDataURL(f); });
      const res = await post(`/subjects/${ctx.subject}/ingest-source`, { filename: f.name, data: b64 });
      if (!res.ok) { note.textContent = (res.data && res.data.error) || "Upload failed."; return; }
      stored = res.data.source;
      note.textContent = `${res.data.name}: ${res.data.width}×${res.data.height} px. Set the grid, check the slices, then run.`;
      sheetImg.src = fileUrl(stored);
      sheetImg.style.display = "";
      previewBtn.style.display = "";
      slices.replaceChildren();
    });
    previewBtn.onclick = async () => {
      if (!stored) return;
      const read = ctx.readers || {};
      const res = await post(`/subjects/${ctx.subject}/ingest-preview`, {
        source: stored, cols: read.cols ? read.cols() : 1, rows: read.rows ? read.rows() : 1 });
      if (!res.ok) { note.textContent = (res.data && res.data.error) || "Could not slice it that way."; slices.replaceChildren(); return; }
      note.textContent = `${res.data.frames.length} frame${res.data.frames.length === 1 ? "" : "s"} of ${res.data.cell[0]}×${res.data.cell[1]} px`
        + (res.data.skipped ? `; ${res.data.skipped} empty cell(s) at the end are left out` : "") + ". Running brings exactly these in.";
      slices.replaceChildren(...res.data.frames.map((fp) => h("img", { src: fileUrl(fp), alt: "frame" })));
    };
    return { el: h("div", { class: "field" }, h("span", {}, p.label), file, sheetImg, previewBtn, slices, note), read: () => stored };
  }
  if (p.control === "role") {
    const sel = h("select", {}, h("option", { value: "" }, p.required ? "Pick one" : "Automatic"),
      p.options.map((o) => h("option", { value: o.value }, o.label)));
    sel.value = p.value || "";
    // Each checklist role says what it wants in plain words; show that line
    // under the picker instead of leaving the bare role name to speak for itself.
    const about = h("small", { class: "help" });
    const drawAbout = () => { about.textContent = (app.info.role_about || {})[sel.value] || ""; };
    sel.addEventListener("change", drawAbout);
    drawAbout();
    return { el: h("label", { class: "field" }, h("span", {}, p.label), sel, about), read: () => sel.value };
  }
  if (p.control === "number") {
    const el = h("input", { type: "number", value: p.value === "" || p.value === undefined ? "" : String(p.value) });
    return { el: h("label", { class: "field" }, h("span", {}, p.label), el), read: () => (el.value ? Number(el.value) : null) };
  }
  if (p.control === "choice") {
    if (!p.options.length) return { el: h("label", { class: "field" }, h("span", {}, p.label), h("p", { class: "muted small" }, p.emptyNote || "Nothing to pick yet.")), read: () => "" };
    const sel = h("select", {}, h("option", { value: "" }, "Pick one"), p.options.map((o) => h("option", { value: o.value }, o.label)));
    sel.value = p.value || "";
    return { el: h("label", { class: "field" }, h("span", {}, p.label), sel), read: () => sel.value };
  }
  if (p.control === "toggle") {
    const el = h("input", { type: "checkbox" }); el.checked = !!p.value;
    return { el: h("label", { class: "check" }, el, h("span", {}, p.label)), read: () => el.checked };
  }
  const el = h(p.control === "longtext" ? "textarea" : "input", { type: "text", placeholder: p.placeholder || "", value: p.value ?? "" });
  if (p.control === "longtext") el.value = p.value ?? "";
  return { el: h("label", { class: "field" }, h("span", {}, p.label), el), read: () => el.value.trim() };
}

// A whole action form from the action's catalog fields: {plan, visible, advanced, read}.
// ctx: {prefill, from: {path, kind} | null, fromView, roles, clips, firstMissingClip,
//       panels, firstMissingPanel, views, firstMissingView,
//       pools: {still, mesh}, wip, subject, stamp}
export function buildForm(fields, ctx = {}) {
  const plan = planForm(fields, { ...ctx, word: human });
  const visible = [], advanced = [], read = {};
  ctx = { ...ctx, readers: read };  // controls may read sibling fields (the sheet preview reads the grid)
  for (const p of plan) {
    if (p.control === "none") continue;
    const c = control(p, ctx);
    read[p.name] = c.read;
    (p.group === "advanced" ? advanced : visible).push(c.el);
  }
  return { plan, visible, advanced, read };
}

// One adjust-panel control from a DD input declaration (app.info.adjust_fields):
// a few lines of text, or a number that stays unset until typed. Returns {el, input, get}.
export function adjustControl(f, { value = "", disabled = false, onInput = () => {} } = {}) {
  if (f.kind === "number") {
    const el = h("input", { type: "number", step: f.step ?? "any", min: f.min ?? "", max: f.max ?? "", placeholder: "Automatic", disabled });
    if (value !== "" && value !== undefined && value !== null) el.value = value;
    el.addEventListener("input", onInput);
    return { input: el, get: () => el.value,
      el: h("label", { class: "field" }, h("span", {}, f.label), el, f.help ? h("small", { class: "muted" }, f.help) : null) };
  }
  const el = h("textarea", { rows: f.rows || 3, disabled, placeholder: f.placeholder || "" });
  el.value = value ?? "";
  el.addEventListener("input", onInput);
  return { input: el, get: () => el.value,
    el: h("label", { class: "field" }, h("span", {}, f.label), el) };
}
