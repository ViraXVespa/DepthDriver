// The plan for a catalog form: which control each declared field gets, with its
// label, options, starting value and group (main or Details). Pure data — no DOM,
// no imports — so tests can drive it directly and form.js only has to render it.
// A field the catalog declares gets a control here; a new action added to the
// catalog gets a working form with no new studio code.
//
// Field hints the plan reads (all declared in the catalog, all generic):
//   ask:         the question shown instead of the label
//   widget:      "textarea" asks a text field over a few lines
//   placeholder: a text field's empty hint
//   advanced:    the field sits under Details instead of on the main form
//   fill:        "recipe" — the step's recipe fills it, so the form does not ask
// A string default may carry {wip}, {subject} and {stamp} placeholders, which the
// plan fills in (a generated output path, say).
export function expandTemplate(tpl, ctx = {}) {
  return String(tpl ?? "").split("{wip}").join(ctx.wip || "").split("{subject}").join(ctx.subject || "").split("{stamp}").join(ctx.stamp || "");
}

const start = (f, ctx) => (ctx.prefill || {})[f.name] ?? f.default ?? "";

function planField(f, ctx) {
  const word = ctx.word || ((s) => String(s));
  const base = { name: f.name, kind: f.kind, required: !!f.required, help: f.help || "" };
  if (f.fill) return { ...base, control: "none", group: "hidden", value: undefined };
  const label = f.ask || f.label || word(f.name);
  const optSuffix = (text) => (f.required || /optional/i.test(text) ? text : `${text} (optional)`);
  let p;
  if (f.kind === "still" || f.kind === "glb") {
    const pool = f.kind === "glb" ? "mesh" : "still";
    p = { ...base, control: "picture", pool, label: optSuffix(label),
      value: ctx.from && ctx.from.kind === pool && f.required ? ctx.from.path : "" };
  } else if (f.kind === "role") {
    const roles = ctx.roles || [];
    p = { ...base, control: "role", label, options: roles.map((r) => ({ value: r, label: word(r) })),
      value: roles.find((r) => ctx.fromView && r.endsWith(`-${ctx.fromView}`)) || "" };
  } else if (f.kind === "int" || f.kind === "number") {
    p = { ...base, control: "number", label, value: start(f, ctx),
      min: f.min, max: f.max, step: f.step };
  } else if (f.kind === "long") {
    p = { ...base, control: "longtext", label, value: start(f, ctx), placeholder: f.placeholder || "", rows: f.rows || 3 };
  } else if (f.kind === "text") {
    p = { ...base, control: f.widget === "textarea" ? "longtext" : "text", label: optSuffix(label),
      value: start(f, ctx), placeholder: f.placeholder || "" };
  } else if (f.kind === "choice") {
    const options = (f.options || []).map((o) => ({ value: String(o), label: (f.labels || {})[o] || word(o) }));
    const candidate = String(start(f, ctx));
    p = { ...base, control: "choice", label, options, value: options.some((o) => o.value === candidate) ? candidate : "" };
  } else if (f.kind === "clip") {
    p = { ...base, control: "choice", label, emptyNote: "List the clips on this step first.",
      options: (ctx.clips || []).map((c) => ({ value: c, label: word(c) })), value: ctx.firstMissingClip || "" };
  } else if (f.kind === "panel") {
    // A panel field is asked only on a step that holds panels (ctx.panels,
    // from the step's panels table); anywhere else the field is not asked at
    // all — most steps have no panels, and an empty picker would be noise.
    const panels = ctx.panels || [];
    if (!panels.length) return { ...base, control: "none", group: "hidden", value: undefined };
    p = { ...base, control: "choice", label,
      options: panels.map((x) => ({ value: x.value, label: x.label || word(x.value) })),
      value: panels.some((x) => x.value === ctx.firstMissingPanel) ? ctx.firstMissingPanel : "" };
  } else if (f.kind === "layer") {
    // A character-slot panel's layer pick, asked only where the panel field
    // is asked (a step that holds panels, ctx.panels); anywhere else the
    // field is not asked at all. The options are the convention's three
    // layers; an empty pick lets the backend default (a generate makes the
    // behind layer, a variant keeps its picture's layer).
    const panels = ctx.panels || [];
    if (!panels.length) return { ...base, control: "none", group: "hidden", value: undefined };
    p = { ...base, control: "choice", label,
      options: [{ value: "behind", label: "Behind the character" },
        { value: "front", label: "In front of the character" },
        { value: "mask", label: "The slot mask" }],
      value: "" };
  } else if (f.kind === "view") {
    // A step's declared views (a building's linked exterior/interior set):
    // the picker exists only where the step declares views — anywhere else
    // the field is not asked at all, so a universal action stays clean.
    const views = (ctx.views || []).filter((v) => v && String(v.id || "").trim());
    if (!views.length) return { ...base, control: "none", group: "hidden", value: undefined };
    p = { ...base, control: "choice", label,
      options: views.map((v) => ({ value: String(v.id), label: v.role ? `${word(v.id)} (${word(v.role)})` : word(v.id) })),
      value: views.some((v) => String(v.id) === String(ctx.firstMissingView || "")) ? String(ctx.firstMissingView) : "" };
  } else if (f.kind === "sheet") {
    // An outside file the run brings in (a sprite sheet or a single picture):
    // the control uploads it to the subject's ingest folder and can show the
    // slicing before the run commits it. Its value is the stored file's path.
    p = { ...base, control: "sheet", label: optSuffix(label), value: "" };
  } else if (f.kind === "path" || f.kind === "str") {
    p = { ...base, control: "text", label: f.label + (f.required ? " (needed)" : ""),
      value: expandTemplate(start(f, ctx), ctx), placeholder: "" };
  } else if (f.kind === "bool") {
    p = { ...base, control: "toggle", label, value: !!start(f, ctx) };
  } else {
    // A kind the form does not know (a step-data kind like areas or review):
    // no control, and the value is left out of the run's arguments, as before.
    return { ...base, control: "none", group: "hidden", value: undefined };
  }
  p.group = f.advanced ? "advanced" : "main";
  return p;
}

export function planForm(fields, ctx = {}) {
  return (fields || []).map((f) => planField(f, ctx));
}

// The plain-words answer when a run is missing something the catalog requires,
// or null when nothing required is missing. Fields the recipe fills never count.
export function missingMessage(fields, args) {
  const missing = (fields || []).filter((f) => f.required && !f.fill && !args[f.name]);
  if (!missing.length) return null;
  if (missing.some((f) => ["still", "glb", "choice", "clip", "view", "sheet"].includes(f.kind))) return "Pick one first.";
  if (missing.some((f) => f.kind === "role")) return "Pick what to check it against.";
  if (missing.some((f) => f.kind === "text")) return `Fill in ${missing.filter((f) => f.kind === "text").map((f) => f.label.toLowerCase()).join(" and ")}.`;
  return "Something is missing. Open Details.";
}
