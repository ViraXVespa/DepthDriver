// Typed fetchers and payload shapes for the making loop (DD #761):
// the subject page, the step workbench, the run form and the Adjust
// sheet. Shapes are typed from the backend handlers that serve them
// (see NOTES.md for the file:line evidence for every shape). This
// module does not touch the repo's api.ts: it builds on its get/post
// and its PinRequired / ApiFailure, the way surfaces/Smoke.tsx does.
//
// Placement: this file and its siblings are written to sit in
// app/src/surfaces/ beside Smoke.tsx, so "../api" and
// "../shell/toast" resolve exactly as they do there.

import { get, post, ApiFailure } from "../api";
import { recordPost } from "../shell/me";
import type { JobRow } from "../api";

export { ApiFailure };
export type { JobRow };

// ---------------------------------------------------------------------------
// Plain-words helpers (the old tree's subject_ui.js / ui.js, re-expressed)
// ---------------------------------------------------------------------------

/** A file the studio serves, in the file route's form (old api.js fileUrl). */
export function fileUrl(path: string, bust?: number): string {
  return `/api/studio/file?path=${encodeURIComponent(path)}${bust ? `&t=${Math.round(bust)}` : ""}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Relative time in words (the old ui.js `when`). */
export function when(ts: string | number | null | undefined): string {
  if (!ts) return "";
  const d = typeof ts === "number" ? new Date(ts * 1000) : new Date(ts);
  if (Number.isNaN(d.getTime())) return "";
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}

/** Plain words for a machine key: dashes/underscores become spaces, first letter up. */
export function human(name: string | null | undefined): string {
  return String(name ?? "").replace(/[-_]+/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

export const NUM_WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];
export const numWord = (n: number): string => NUM_WORDS[n] ?? String(n);

/** Read a File as the base64 payload the upload endpoints take (no data: prefix). */
export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",")[1] ?? "");
    r.onerror = () => reject(r.error ?? new Error("That file could not be read."));
    r.readAsDataURL(file);
  });
}

// ---------------------------------------------------------------------------
// Canonical state words (design §§3–4; the old states.js table)
// ---------------------------------------------------------------------------

export type Tone = "ok" | "warn" | "fail" | "run" | "unknown";

export const STEP_WORD: Record<string, { word: string; tone: Tone }> = {
  done: { word: "Done", tone: "ok" },
  needs_ok: { word: "Needs your OK", tone: "warn" },
  in_progress: { word: "In progress", tone: "run" },
  not_started: { word: "Not started", tone: "unknown" },
  bypassed: { word: "Switched off", tone: "unknown" },
};

export const PICTURE_WORD: Record<string, { word: string; tone: Tone }> = {
  pending: { word: "Needs your OK", tone: "warn" },
  approved: { word: "Approved", tone: "ok" },
  rejected: { word: "Rejected", tone: "fail" },
  hidden: { word: "Hidden", tone: "unknown" },
};

export const VIEW_WORD: Record<string, string> = { front: "Front", side: "Side", back: "Back", other: "Other" };
export const MAP_WORD: Record<string, string> = {
  height: "Height map", roughness: "Roughness map", emissive: "Emissive map", lit: "Lit preview",
};

/** What a picture is, in a word or two (the old picKindWord). */
export function picKindWord(p: Still): string {
  if (p.kind === "mesh") return "3D model";
  if (p.kind === "sound") return "Sound";
  if (p.kind === "video") return "Video";
  if (p.clip) return human(p.clip);
  if (p.panel) return p.layer ? `${p.panel} · ${p.layer}` : p.panel;
  if (p.view_for) return human(p.view_for);
  if (p.map) return MAP_WORD[p.map] ?? p.map;
  if (p.view) return VIEW_WORD[p.view] ?? p.view;
  if (p.kind === "clip") return "Animation";
  return "Picture";
}

/** The badge classes for a tone: tint form, the meaning's colour, Micro step. */
export function toneBadge(tone: Tone): string {
  const map: Record<Tone, string> = {
    ok: "bg-ok/15 text-ok",
    warn: "bg-warn/15 text-warn",
    fail: "bg-fail/15 text-fail",
    run: "bg-run/15 text-run",
    unknown: "bg-unknown/15 text-unknown",
  };
  return `t-micro inline-flex min-h-6 items-center rounded-badge px-2 ${map[tone]}`;
}

// ---------------------------------------------------------------------------
// Payload shapes — GET /subjects/{id} (subjects.py SubjectsMixin.show)
// ---------------------------------------------------------------------------

export interface FieldSpec {
  key: string;
  label: string;
  kind: string; // text|long|number|bool|choice|multi|list|group|table|image|color|subject|…
  required?: boolean;
  help?: string;
  options?: string[];
  labels?: Record<string, string>;
  fields?: FieldSpec[];
  columns?: FieldSpec[];
  of?: string[];
  min?: number;
  max?: number;
  step?: number;
  default?: unknown;
  file_base?: string;
}

export interface StepRow {
  id: string;
  label: string;
  kind: "start" | "fields" | "pictures" | "export" | string;
  actions: string[];
  needs: string[];
  group?: string | null;
  stage: string;
  stage_label: string;
  bypassed: boolean;
  source: string;
  fields: FieldSpec[];
  params?: Record<string, unknown>;
  link?: string | null;
  open_question?: string | null;
  status: "done" | "needs_ok" | "in_progress" | "not_started" | "bypassed" | string;
  available: boolean;
  blocked_by: string | null;
  blocked_by_label: string | null;
  pictures: number;
  pending: number;
  approved: number;
  media_word: string;
  job: string | null;
  can_finish: boolean;
  finish_blocker: string | null;
  finish_missing: string[];
  finish_message: string | null;
  not_ready: string[];
  stale: boolean;
  stale_because: string | null;
  autotune: boolean;
  done_at: string | null;
  done_by: string | null;
  preview?: string | null;
}

export interface Still {
  path: string;
  state: "pending" | "approved" | "rejected" | "hidden" | string;
  kind: "still" | "mesh" | "sound" | "video" | "clip" | string;
  step: string | null;
  view?: string | null;
  view_for?: string | null;
  clip?: string | null;
  panel?: string | null;
  layer?: string | null;
  map?: string | null;
  mtime?: number;
  cmd?: string | null;
  seed?: number | null;
  settings?: Record<string, unknown> | null;
  prompt?: string | null;
  negative?: string | null;
  words?: string | null;
  args?: Record<string, unknown> | null;
  job?: string | null;
  simulated?: boolean;
}

export interface ReviewCheck { id?: string; label?: string; text?: string; pass?: boolean; ok?: boolean; result?: string; reason?: string }
export interface Review {
  image: string;
  checks: ReviewCheck[];
  clauses?: Record<string, { text?: string }>;
  notProven?: string[];
}

export interface Gate { ok: boolean; needed?: string[]; missing: string[] }
export interface Gates { body: Gate; mesh: Gate; export: Gate }

export interface SubjectDoc {
  id: string;
  name: string;
  type: string;
  sections: Record<string, { data: Record<string, unknown> }>;
  facets?: Record<string, unknown>;
  prompts?: { detail?: string; negative?: string };
  dirty: { hard: string[]; soft: { source: string; reason: string }[] };
  exported_at?: string | null;
  scenario?: string | null;
  studio?: { reference?: ReferenceRecord | null };
}

export interface ReferenceRecord {
  kind: string;
  path?: string;
  url?: string;
  at?: string;
  ingest?: {
    description?: string;
    base?: string[];
    traits?: string[];
    image?: string;
  } | null;
}

export interface LinkRow {
  rel: string;
  id: string;
  name: string | null;
  type: string | null;
  missing: boolean;
  direction: string;
  about?: { id: string; name?: string | null; type?: string | null } | null;
  phase?: { seq: number; scope?: string } | null;
  from_kind?: boolean;
  to_kind?: boolean;
  participation?: string | null;
  note?: string;
  [key: string]: unknown;
}

export interface PairRecord {
  claim: string;
  direction: string;
  from: { id: string; name?: string | null; type?: string | null };
  with: { id: string; name?: string | null; type?: string | null };
  about_rel?: string;
  scope?: string;
  note?: string;
  source?: string;
}

export interface SubjectOfRow {
  rel: string;
  from: { id: string; name?: string | null; type?: string | null };
  to: { id: string; name?: string | null; type?: string | null };
}

export interface RelationProp { kind?: string; values?: string[]; many?: boolean; required?: boolean }
export interface Relation {
  id: string;
  inverse?: string;
  from?: string[];
  to?: string[];
  props?: Record<string, RelationProp | string>;
}

export interface Facet {
  id: string;
  label: string;
  kind: string; // "object" | "list" | …
  fields: FieldSpec[];
}

export interface ChainKind { id: string; label: string; takes: unknown; gives: unknown; actions: string[] }
export interface ChainInfo {
  edits: ChainEdit[];
  base: { id: string; label: string }[];
  kinds: ChainKind[];
  marked: string[];
  preview: boolean;
}
export interface ChainEdit {
  op: string;
  step: string;
  kind?: string;
  to?: string | null;
  with?: string;
  label?: string;
  params?: Record<string, unknown>;
}

export interface OverrideEntry {
  prompt?: string;
  negative?: string;
  settings?: Record<string, number>;
  at?: string;
}
export type Overrides = Record<string, OverrideEntry>;

// --- the references pool (references.py refs_payload; data layer ref tree) ---

export interface RefEntry {
  path: string;
  name: string;
  file: string | null;
  exists: boolean;
  source?: string;
  family?: string | null;
  slot?: string | null;
}
export interface RefFill {
  path: string;
  name: string;
  file: string | null;
  exists?: boolean;
  simulated?: boolean;
  tune?: boolean;
}
export interface RefSlot {
  id: string;
  label: string;
  state: "filled" | "awaiting" | "gap" | "proposed" | string;
  entries: RefEntry[];
  fills?: RefFill[];
  attempt?: { state: string; reason?: string; checks?: { failed?: string[] } } | null;
}
export interface RefFamily { id: string; label: string; about?: string; slots: RefSlot[] }
export interface RefSituation { rule: unknown; words: string; fed?: string[]; empty?: string[]; missing?: string[] }
export interface RefsPayload {
  families: RefFamily[];
  loose: RefEntry[];
  pool: RefEntry[];
  sample?: string | null;
  counts: { pool: number; gaps: number; awaiting?: number };
  addable: { path: string; name: string }[];
  situations: {
    subject: RefSituation[];
    type: RefSituation[];
    steps: { id: string; label?: string }[];
    kinds: { id: string; label?: string; words?: string }[];
    workflows: { id: string; label?: string }[];
  };
  fills: {
    fills: RefFill[];
    targets: { family: string; slot: string }[];
    auto_accept: string[];
    warnings: string[];
    run: { running?: boolean; lines?: string[]; error?: string;
      report?: { proposed?: unknown[]; auto_accepted?: unknown[]; failed?: unknown[]; unjudged?: unknown[] } };
  };
  facet_note?: { primary?: string; pool?: string } | null;
  families_editor?: unknown;
}

export interface SubjectPayload {
  subject: SubjectDoc;
  links: LinkRow[];
  pair_records: PairRecord[];
  subject_of: SubjectOfRow[];
  stills: Still[];
  reviews: Review[];
  gates: Gates;
  steps: StepRow[];
  facets: Facet[];
  relations: Relation[];
  chain_info: ChainInfo;
  scenario_label: string;
  refs: RefsPayload;
  source_file: string | null;
  overrides: Overrides;
}

// ---------------------------------------------------------------------------
// Payload shapes — GET /info (info.py InfoMixin.info), /prompts, /status
// ---------------------------------------------------------------------------

export interface ActionField {
  name: string;
  kind: string; // int|number|text|long|choice|bool|still|glb|role|clip|panel|layer|view|sheet|path|str|…
  label: string;
  ask?: string;
  help?: string;
  required?: boolean;
  default?: unknown;
  options?: string[] | null;
  labels?: Record<string, string>;
  advanced?: boolean;
  fill?: string;
  widget?: string;
  placeholder?: string;
  min?: number;
  max?: number;
  step?: number;
}

export interface CommandSpec {
  id: string;
  label: string;
  about?: string;
  makes?: string;
  takes?: string | string[];
  gpu?: boolean;
  subject?: string;
  prompt?: boolean;
  recipe?: boolean;
  workflow_kind?: string | null;
  wired?: boolean;
  prefill_from?: string;
  fields: ActionField[];
}

export interface AdjustField {
  name: string;
  kind: "number" | "text" | string;
  label: string;
  help?: string;
  rows?: number;
  placeholder?: string;
  min?: number;
  max?: number;
  step?: number;
  float?: boolean;
  in?: "settings";
}

export interface RegistrySetup { label: string; models?: string; kind?: string }
export interface StudioInfoFull {
  simulated: boolean;
  game: string;
  types: string[];
  type_meta: Record<string, { label: string; note?: string }>;
  commands: Record<string, CommandSpec>;
  action_labels: Record<string, string>;
  adjust_fields: AdjustField[];
  registry: {
    setups: Record<string, RegistrySetup>;
    actions: Record<string, { label: string; setup?: string | null }>;
  };
  protect: Record<string, string[]>;
  roles: string[];
  role_about: Record<string, string>;
  wip_root: string;
}

export interface PromptsPayload {
  types: Record<string, string>;
  negatives: Record<string, string>;
  loras: Record<string, { name: string; strength: number | string }[]>;
}

export interface MarkNote { text: string; by?: string; at?: string }
export interface Mark { state?: string; notes?: MarkNote[] }
export type Marks = Record<string, Record<string, Mark>>;

// ---------------------------------------------------------------------------
// Payload shapes — run plan, recipes, jobs
// ---------------------------------------------------------------------------

export interface RunRef {
  path: string;
  name: string;
  file: string | null;
  exists?: boolean;
  chose?: string; // "pick" | "association" | "rule" | "style" | default
  via?: string;
  family?: string;
  slot?: string;
}
export interface RunRefs {
  fed: RunRef[];
  dropped: RunRef[];
  pool: RunRef[];
  slots: number;
  error?: string | null;
}
export interface RunPlan {
  setup: string;
  model: string;
  workflow: string;
  width: number | null;
  height: number | null;
  refs: RunRefs;
}

export interface Recipe {
  type: string;
  step: string;
  type_label: string;
  step_label: string;
  actions: { id: string; label: string }[];
  exists: boolean;
  simulated: boolean;
  text?: string;
  prompt?: string;
  negative?: string;
  role?: string | null;
  model?: string | null;
  ops?: number;
  views?: string[];
  prepare?: number;
  sheet?: boolean;
}

export interface StartedJob extends JobRow {
  ask?: boolean;
  soft_note?: string;
}

// ---------------------------------------------------------------------------
// Fetchers
// ---------------------------------------------------------------------------

export const fetchSubject = (id: string) => get<SubjectPayload>(`/subjects/${encodeURIComponent(id)}`);
export const fetchInfoFull = () => get<StudioInfoFull>("/info");
export const fetchPrompts = () => get<PromptsPayload>("/prompts");
export const fetchMarks = async (): Promise<Marks> =>
  (await get<{ marks: Marks }>("/status")).marks;
export const fetchSubjectsList = async (): Promise<{ id: string; name: string; type: string }[]> =>
  (await get<{ subjects: { id: string; name: string; type: string }[] }>("/subjects")).subjects;
export const fetchTags = async (type: string, id: string): Promise<{ tag: string; name?: string }[]> =>
  (await get<{ tags: { tag: string; name?: string }[] }>(`/data/${type}/${id}/tags`)).tags;

/** POST /subjects/{id}/steps/{step} — {action:"finish"|"reopen"|"autotune", on?}. */
export const setStep = (sid: string, step: string, body: { action: string; on?: boolean }) =>
  post<{ steps: StepRow[] }>(`/subjects/${sid}/steps/${step}`, body);

/** POST /subjects/{id}/sections/{s} — {data, name?}; answers the saved doc + who it flagged. */
export const saveSection = (sid: string, section: string, body: { data: Record<string, unknown>; name?: string }) =>
  post<{ subject: SubjectDoc; flagged: { id: string; name?: string }[] }>(`/subjects/${sid}/sections/${section}`, body);

/** POST /subjects/{id}/overrides — {step, prompt?, negative?, settings?} or {step, reset:true}. */
export const setOverrides = (sid: string, body: Record<string, unknown>) =>
  post<{ overrides: Overrides }>(`/subjects/${sid}/overrides`, body);

/** POST /subjects/{id}/chain — {edits} (the steps editor's whole list). */
export const setChain = (sid: string, edits: ChainEdit[]) =>
  post<SubjectPayload>(`/subjects/${sid}/chain`, { edits });

/** POST /subjects/{id}/compile — splice the chain into one workflow. */
export const compileChain = (sid: string) =>
  post<{ file: string; steps: { step: string; label: string }[]; ops: { step: string; label: string }[];
    missing: { step: string; label: string; setup?: string }[]; simulated: boolean }>(
    `/subjects/${sid}/compile`, {});

/** POST /subjects/{id}/preview — {on} per-step chain previews. */
export const setPreview = (sid: string, on: boolean) =>
  post<SubjectPayload>(`/subjects/${sid}/preview`, { on });

/** POST /subjects/{id}/reference — {kind:"upload",filename,data} | {kind:"url"|"post",value}. */
export const setReference = (sid: string, body: Record<string, unknown>) =>
  post<{ reference: ReferenceRecord }>(`/subjects/${sid}/reference`, body);

/** POST /subjects/{id}/links — the simple connect {rel, to}. */
export const linkSubject = (sid: string, body: { rel: string; to: string }) =>
  post<{ subject: SubjectDoc }>(`/subjects/${sid}/links`, body);

/** POST /data/{type}/{id}/links — the typed connect, with props/about/phase/kind fields. */
export const linkTyped = (type: string, sid: string, body: Record<string, unknown>) =>
  recordPost<{ subject: SubjectDoc }, Record<string, unknown>>(`/data/${type}/${sid}/links`, body);

/** POST /data/{type}/{id} — one facet value {path, value}. */
export const setFacetValue = (type: string, sid: string, path: string, value: unknown) =>
  recordPost<{ subject: SubjectDoc; flagged: { id: string; name?: string }[] }, Record<string, unknown>>(
    `/data/${type}/${sid}`, { path, value });

/** POST /subjects/{id}/clear — dismiss a redo / look flag {kind, reason} or all soft {kind:"soft", all:true}. */
export const clearFlag = (sid: string, body: { kind: "hard" | "soft"; reason?: string; all?: boolean }) =>
  post<{ subject: SubjectDoc }>(`/subjects/${sid}/clear`, body);

/** POST /subjects/{id}/stills — {path, state, view?, step?}. */
export const setStillState = (sid: string, body: { path: string; state: string; view?: string; step?: string }) =>
  post<Record<string, unknown>>(`/subjects/${sid}/stills`, body);

/** GET /subjects/{id}/run-plan?step&cmd&pick&drop&working — the pre-flight read (§7.4). */
export const fetchRunPlan = (sid: string, step: string, cmd: string,
  pick: string[] = [], drop: string[] = [], working = 0) => {
  const q = new URLSearchParams({ step, cmd, working: String(working) });
  if (pick.length) q.set("pick", pick.join(","));
  if (drop.length) q.set("drop", drop.join(","));
  return get<{ plan: RunPlan | null }>(`/subjects/${sid}/run-plan?${q.toString()}`);
};

/** GET+POST /recipes/{type}/{step}. */
export const fetchRecipe = async (type: string, step: string): Promise<Recipe> =>
  (await get<{ recipe: Recipe }>(`/recipes/${type}/${step}`)).recipe;
export const saveRecipe = (type: string, step: string, text: string) =>
  post<{ recipe: Recipe; text: string }>(`/recipes/${type}/${step}`, { text });

/** POST /jobs — start a run, exactly as the old jobs.start did. A 409
 * carrying `soft` means something earlier changed: the caller confirms
 * and retries with ackSoft. Other failures throw ApiFailure. */
export async function startJob(
  cmd: string,
  subject: string | null,
  args: Record<string, unknown>,
  opts: { step?: string; ackSoft?: boolean } = {},
): Promise<StartedJob> {
  return post<StartedJob>("/jobs", { cmd, subject, step: opts.step, args, ack_soft: !!opts.ackSoft });
}

/** Whether a failed start was the soft-flag 409 (its message is the backend's own words). */
export function isSoftBlock(e: unknown): boolean {
  return e instanceof ApiFailure && e.status === 409
    && e.message.includes("Something earlier changed");
}

// --- references pool verbs (all answer the whole subject payload) ---

const refPost = (sid: string, tail: string, body: Record<string, unknown>) =>
  post<SubjectPayload>(`/subjects/${sid}/refs/${tail}`, body);
export const refsUpload = (sid: string, body: Record<string, unknown>) => refPost(sid, "upload", body);
export const refsKept = (sid: string, body: Record<string, unknown>) => refPost(sid, "kept", body);
export const refsPlace = (sid: string, body: Record<string, unknown>) => refPost(sid, "place", body);
export const refsRemove = (sid: string, body: Record<string, unknown>) => refPost(sid, "remove", body);
export const refsSeed = (sid: string, body: Record<string, unknown>) => refPost(sid, "seed", body);
export const refsLift = (sid: string) =>
  post<{ report: { note?: string; sample?: string; lifted?: { path: string; as?: string; from: string }[];
    already?: { path: string; from: string }[]; skipped?: { name: string; why: string }[] } }>(
    `/subjects/${sid}/refs/lift`, {});
export const refsSaveRules = (sid: string, rules: unknown[]) => refPost(sid, "rules", { rules });
export const refsPreviewRule = (sid: string, rule: unknown) =>
  post<{ words?: string; lines?: string[]; error?: string }>(`/subjects/${sid}/refs/rules/preview`, { rule });
export const refsFillStatus = (sid: string) =>
  get<RefsPayload["fills"]>(`/subjects/${sid}/refs/fill`);
export const refsFillStart = (sid: string, only?: string[]) =>
  post<Record<string, unknown>>(`/subjects/${sid}/refs/fill`, only ? { only } : {});
export const refsFillCancel = (sid: string) => post<Record<string, unknown>>(`/subjects/${sid}/refs/fill/cancel`, {});
export const refsFillApprove = (sid: string, name: string) => refPost(sid, "fill/approve", { name });
export const refsFillReject = (sid: string, name: string, reason: string) => refPost(sid, "fill/reject", { name, reason });
export const saveRefFamily = (body: Record<string, unknown>) => post<Record<string, unknown>>("/refs/families", body);
export const removeRefFamily = (family: string) => post<Record<string, unknown>>("/refs/families/remove", { family });

// --- ingest (the run form's sheet control) ---

export const ingestSource = (sid: string, body: { filename: string; data: string }) =>
  post<{ source: string; name: string; width: number; height: number }>(`/subjects/${sid}/ingest-source`, body);
export const ingestPreview = (sid: string, body: { source: string; cols: number; rows: number }) =>
  post<{ frames: string[]; cell: [number, number]; skipped: number }>(`/subjects/${sid}/ingest-preview`, body);

// --- marks / step notes (GET+POST /status, POST /status/notes/delete) ---

export const setMark = (body: Record<string, unknown>) =>
  recordPost<{ marks: Marks }, Record<string, unknown>>("/status", body);
export const deleteMarkNote = (scope: string, key: string, index: number) =>
  post<{ marks: Marks }>("/status/notes/delete", { scope, key, index });

// ---------------------------------------------------------------------------
// Shared derivations
// ---------------------------------------------------------------------------

export const sectionData = (doc: SubjectDoc, id: string): Record<string, unknown> =>
  (doc.sections[id] ?? {}).data ?? {};

/** The subject's face: latest approved picture, else latest waiting, else latest of any state. */
export function faceOf(data: SubjectPayload): Still | null {
  const imgs = data.stills.filter((x) => x.kind === "still" || x.kind === "clip");
  return imgs.find((x) => x.state === "approved") ?? imgs.find((x) => x.state === "pending") ?? imgs[0] ?? null;
}

/** A step's state word: a stale step reads Out of date whatever its status underneath. */
export function stepBadge(step: StepRow): { word: string; tone: Tone } {
  if (step.job) return { word: "Running", tone: "run" };
  if (step.stale) return { word: "Out of date", tone: "warn" };
  return STEP_WORD[step.status] ?? { word: "Unknown", tone: "unknown" };
}

export type PrimaryKind = "approve" | "review" | "run" | "direct" | "continue" | "job";
export interface Primary {
  kind: PrimaryKind;
  label: string;
  cmd?: string;
  jobId?: string;
}

/** The one primary action for a step (the old primaryFor, re-expressed):
 * what the step most likely wants next, in the slot's own words. */
export function primaryFor(
  data: SubjectPayload,
  step: StepRow,
  next: StepRow | undefined,
  info: StudioInfoFull | null,
): Primary | null {
  if (!step.available && step.status !== "done") return null;
  const label = (cmd: string) => info?.action_labels[cmd] ?? human(cmd);
  const guarded = info?.protect[data.subject.id] ?? [];
  const has = (cmd: string) => step.actions.includes(cmd) && !guarded.includes(cmd);
  if (step.status === "done") {
    return next ? { kind: "continue", label: `Continue to ${next.label}` } : null;
  }
  if (step.job) return { kind: "job", label: "See progress", jobId: step.job };
  const mine = data.stills.filter((s) => s.step === step.id);
  const pending = mine.filter((s) => s.state === "pending");
  if (step.kind !== "pictures" && pending.length) {
    const word = pending.every((s) => s.kind === "sound") ? "sounds" : "pictures";
    return { kind: "review", label: `Review ${word}` };
  }
  if (step.kind === "pictures") {
    if (pending.length) return { kind: "review", label: "Review pictures" };
    const approvedMesh = mine.some((s) => s.kind === "mesh" && s.state === "approved");
    if (has("body") && data.gates.body.ok && !approvedMesh) {
      return { kind: "run", label: label("body"), cmd: "body" };
    }
    if (step.can_finish) return { kind: "approve", label: "Approve this step" };
    if (step.needs.includes("clips")) {
      return has("animate") ? { kind: "run", label: label("animate"), cmd: "animate" } : null;
    }
    if (has("smooth") && step.needs.includes("mesh") && !step.not_ready.includes("smooth")) {
      return { kind: "direct", label: mine.length ? "Make new body pictures" : label("smooth"), cmd: "smooth" };
    }
    const maker = ["generate", "variant", "tile", "icon", "overlay"].find(has);
    if (maker) return { kind: "run", label: label(maker), cmd: maker };
    return step.finish_blocker === "fields" || step.finish_blocker === "empty"
      ? { kind: "approve", label: "Approve this step" }
      : null;
  }
  if (step.kind === "export") return null; // the export panel owns its button
  return { kind: "approve", label: "Approve this step" };
}

/** The gate words for a body/mesh action whose gate is not met (the old gateText). */
export function gateText(gate: Gate | undefined): string | null {
  if (!gate || gate.ok) return null;
  if (gate.missing.includes("mesh")) return "Needs an approved 3D model first.";
  return `Needs an approved ${gate.missing.map((m) => (VIEW_WORD[m] ?? m).toLowerCase()).join(" and ")} picture first.`;
}

/** The step's standard words: the type's words plus this subject's own detail. */
export function standardWords(doc: SubjectDoc, prompts: PromptsPayload | null): { prompt: string; negative: string } {
  const p = prompts ?? { types: {}, negatives: {}, loras: {} };
  return {
    prompt: [p.types[doc.type], doc.prompts?.detail].filter(Boolean).join(" "),
    negative: doc.prompts?.negative || p.negatives[doc.type] || "",
  };
}

/** Words chosen for one run only (§7.4): when Adjust's scope is "For
 * this run only", the words wait here instead of being saved to the
 * step; the run form shows them as the run's words and starting the
 * run sends them as the job's own prompt/negative. Spent with the run.
 * (The old tree kept the same stash as a module Map in views_picture.js.) */
const runWords = new Map<string, { prompt?: string; negative?: string }>();
const runWordsKey = (sid: string, stepId: string) => `${sid}|${stepId}`;
export const getRunWords = (sid: string, stepId: string) => runWords.get(runWordsKey(sid, stepId));
export const setRunWords = (sid: string, stepId: string, words: { prompt?: string; negative?: string } | null) => {
  if (words && (words.prompt || words.negative)) runWords.set(runWordsKey(sid, stepId), words);
  else runWords.delete(runWordsKey(sid, stepId));
};

/** Whether a step's saved Adjust values change anything for its runs. */
export function hasOverrides(data: SubjectPayload, stepId: string): boolean {
  const ov = data.overrides[stepId] ?? {};
  return Boolean(ov.prompt || ov.negative || Object.keys(ov.settings ?? {}).length);
}
