// The plan for a catalog form: which control each declared field
// gets, with its label, options, starting value and group (main or
// Details). Pure data — no DOM, no React — so tests can drive it
// directly and RunForm only has to render it. (The old
// web/js/form_plan.js, re-expressed in the app with the cutover,
// issue #2477.) A field the catalog declares gets a control here; a
// new action added to the catalog gets a working form with no new
// studio code.
//
// Field hints the plan reads (all declared in the catalog, all
// generic): ask / widget / placeholder / advanced / fill — see the
// catalog's DD input declarations. A string default may carry {wip},
// {subject} and {stamp} placeholders, which the plan fills in.

import type { ActionField, Still } from "./make-api";

/** An internal name in the person's words (the old ui.js word():
 * dashes and underscores become spaces, the first letter rises).
 * Kept here, beside the plan that labels with it, so this module
 * stays pure data — no imports but types — and tests can drive it
 * directly. make-api's human is the same words for the surfaces. */
export function human(name: string | null | undefined): string {
  return String(name ?? "").replace(/[-_]+/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}


// ---------------------------------------------------------------------------
// The form plan (the old form_plan.js, re-expressed as data)
// ---------------------------------------------------------------------------

export type Control = "none" | "picture" | "sheet" | "role" | "number" | "choice" | "toggle" | "text" | "longtext";

export interface PlanItem {
  name: string;
  kind: string;
  control: Control;
  label: string;
  required: boolean;
  help: string;
  group: "main" | "advanced" | "hidden";
  value: unknown;
  options: { value: string; label: string }[];
  pool?: "still" | "mesh";
  emptyNote?: string;
  min?: number;
  max?: number;
  step?: number;
  placeholder?: string;
}

export interface PlanCtx {
  prefill: Record<string, unknown>;
  from: Still | null;
  /** The source picture's view, named apart from the picture (the
   * old plan's ctx.fromView): the role a run checks against is the
   * one that ends with this view. RunForm's Still carries its view,
   * and the plan reads it from either place. */
  fromView?: string;
  roles: string[];
  clips: string[];
  firstMissingClip: string;
  panels: { value: string; label: string }[];
  firstMissingPanel: string;
  views: { id: string; role?: string }[];
  firstMissingView: string;
  wip: string;
  subject: string;
  stamp: string;
}

export const expandTemplate = (tpl: unknown, ctx: PlanCtx): string =>
  String(tpl ?? "").split("{wip}").join(ctx.wip).split("{subject}").join(ctx.subject).split("{stamp}").join(ctx.stamp);

function planField(f: ActionField, ctx: PlanCtx): PlanItem {
  const start = (ctx.prefill[f.name] ?? f.default ?? "") as unknown;
  const base: PlanItem = {
    name: f.name, kind: f.kind, control: "none", label: f.ask ?? f.label ?? human(f.name),
    required: !!f.required, help: f.help ?? "", group: "hidden", value: undefined, options: [],
  };
  if (f.fill) return base;
  const optSuffix = (text: string) => (f.required || /optional/i.test(text) ? text : `${text} (optional)`);
  let p: PlanItem;
  if (f.kind === "still" || f.kind === "glb") {
    const pool = f.kind === "glb" ? "mesh" : "still";
    p = { ...base, control: "picture", pool, label: optSuffix(base.label),
      value: ctx.from && (ctx.from.kind === "mesh" ? "mesh" : "still") === pool && f.required ? ctx.from.path : "" };
  } else if (f.kind === "role") {
    p = { ...base, control: "role", options: ctx.roles.map((r) => ({ value: r, label: human(r) })),
      value: ctx.roles.find((r) => (ctx.fromView ?? ctx.from?.view) && r.endsWith(`-${ctx.fromView ?? ctx.from?.view}`)) ?? "" };
  } else if (f.kind === "int" || f.kind === "number") {
    p = { ...base, control: "number", value: start, min: f.min, max: f.max, step: f.step };
  } else if (f.kind === "long") {
    p = { ...base, control: "longtext", value: start, placeholder: f.placeholder ?? "" };
  } else if (f.kind === "text") {
    p = { ...base, control: f.widget === "textarea" ? "longtext" : "text", label: optSuffix(base.label),
      value: start, placeholder: f.placeholder ?? "" };
  } else if (f.kind === "choice") {
    const options = (f.options ?? []).map((o) => ({ value: String(o), label: (f.labels ?? {})[o] ?? human(String(o)) }));
    const candidate = String(start);
    p = { ...base, control: "choice", options, value: options.some((o) => o.value === candidate) ? candidate : "" };
  } else if (f.kind === "clip") {
    p = { ...base, control: "choice", label: base.label, emptyNote: "List the clips on this step first.",
      options: ctx.clips.map((c) => ({ value: c, label: human(c) })), value: ctx.firstMissingClip };
  } else if (f.kind === "panel") {
    if (!ctx.panels.length) return base;
    p = { ...base, control: "choice", options: ctx.panels, value: ctx.firstMissingPanel };
  } else if (f.kind === "layer") {
    if (!ctx.panels.length) return base;
    p = { ...base, control: "choice", options: [
      { value: "behind", label: "Behind the character" },
      { value: "front", label: "In front of the character" },
      { value: "mask", label: "The slot mask" }], value: "" };
  } else if (f.kind === "view") {
    if (!ctx.views.length) return base;
    p = { ...base, control: "choice",
      options: ctx.views.map((v) => ({ value: String(v.id), label: v.role ? `${human(String(v.id))} (${human(v.role)})` : human(String(v.id)) })),
      value: ctx.views.some((v) => String(v.id) === ctx.firstMissingView) ? ctx.firstMissingView : "" };
  } else if (f.kind === "sheet") {
    p = { ...base, control: "sheet", label: optSuffix(base.label), value: "" };
  } else if (f.kind === "path" || f.kind === "str") {
    p = { ...base, control: "text", label: `${f.label}${f.required ? " (needed)" : ""}`, value: expandTemplate(start, ctx) };
  } else if (f.kind === "bool") {
    p = { ...base, control: "toggle", value: !!start };
  } else {
    return base; // a kind the form does not know: no control, left out of the args
  }
  p.group = f.advanced ? "advanced" : "main";
  return p;
}

export function planForm(fields: ActionField[], ctx: Partial<PlanCtx> = {}): PlanItem[] {
  // The old plan tolerated a partial context (a caller with nothing
  // to prefill and no source picture plans the same form, emptier);
  // the defaults are the empty forms of every part.
  const full: PlanCtx = {
    prefill: {}, from: null, roles: [], clips: [], firstMissingClip: "",
    panels: [], firstMissingPanel: "", views: [], firstMissingView: "",
    wip: "", subject: "", stamp: "", ...ctx,
  };
  return (fields ?? []).map((f) => planField(f, full));
}

/** The plain-words answer when a run is missing something required (the old missingMessage). */
export function missingMessage(fields: ActionField[], args: Record<string, unknown>): string | null {
  const missing = (fields ?? []).filter((f) => f.required && !f.fill && !args[f.name]);
  if (!missing.length) return null;
  if (missing.some((f) => ["still", "glb", "choice", "clip", "view", "sheet"].includes(f.kind))) return "Pick one first.";
  if (missing.some((f) => f.kind === "role")) return "Pick what to check it against.";
  if (missing.some((f) => f.kind === "text")) {
    return `Fill in ${missing.filter((f) => f.kind === "text").map((f) => f.label.toLowerCase()).join(" and ")}.`;
  }
  return "Something is missing. Open More settings.";
}

