// Typed fetchers for the Build and Model setups surfaces (issues
// #760, #763 setups half), against the same backend contract the old
// pages use. This module sits beside surfaces/Build.tsx and
// surfaces/Setups.tsx in the app tree; it does not touch src/api.ts —
// it builds on its get/post (and therefore its PinRequired) and adds
// only the payload types and reads these two surfaces need.
//
// Where each shape comes from is recorded in NOTES.md (file:line
// evidence in the backend). The short version:
//   GET  /build   -> Backend.build()   (studio/marks.py MarksMixin.build)
//                    = {path, markdown, current, marks} merged with
//                    buildlist.game_rows() = {counts, sections}
//   GET  /info    -> InfoMixin.info()  (studio/info.py): the registry
//                    and the PC profile the setups surface reads live
//                    here — there is no GET /models route; picks are
//                    read from /info and written with POST /models.
//   GET  /subjects -> {subjects}      (api.py route, list_subjects)
//   GET  /bench   -> BenchmarksMixin.bench(): which setups a batch
//                    can measure (the Measure button's gate)
//   GET  /recipes/{type}/{step} -> RecipesMixin.recipe()
//   POST /models        {kind, workflow}        -> {registry}
//   POST /style/pack    {pack: ref | null}      -> {registry, warnings}
//   POST /style/loras   {loras: [{name, strength}]} -> {registry}
//   POST /recipes/{type}/{step} {text}          -> {recipe, build, text}
//   POST /bench/run     {setups: [id], tasks: ["make"]} -> starts a
//                    one-setup measuring batch (the Measure act)

import { get, post } from "../api";

// ---- shared words -------------------------------------------------------------

// The kind words, one per workflow kind (core/catalog.py KIND_WORDS,
// with segment's word the studio has always used for the cutout kind).
// The backend's kind order is hwprofiles KINDS (depthdriver/hwprofiles).
export const KIND_WORD: Record<string, string> = {
  still: "Pictures",
  edit: "Changing pictures",
  "multi-ref-still": "Pictures from several references",
  review: "Checking pictures",
  mesh: "3D models",
  refine: "Refining 3D",
  inpaint: "Masked fixes",
  denoise: "Cleaning pictures",
  tile: "Tiles",
  "wang-tile": "Tile edges",
  frames: "Flat frames",
  video: "Video",
  audio: "Sound",
  segment: "Cutting out",
};

export const KIND_ORDER = [
  "still", "edit", "multi-ref-still", "inpaint", "denoise", "review",
  "mesh", "refine", "tile", "wang-tile", "frames", "audio", "video",
  "segment",
] as const;

export const kindWord = (kind: string): string =>
  KIND_WORD[kind] ?? kind.charAt(0).toUpperCase() + kind.slice(1).replace(/-/g, " ");

// Rows speak plainly: the first clause only. The full catalog text
// rides along where the row opens, so nothing is lost.
export const firstClause = (t: string | null | undefined): string =>
  (String(t || "").split(/ \(|\. /)[0] ?? "").trim();

// ---- fit (design §3: a property, not a state) ---------------------------------

export interface FitInfo {
  state: string; // "fits" | "tight" | "too_big" | "heavy" | "unknown"
  words: string; // the backend's own fit sentence (profiles.FIT_WORDS)
  peak_mib: number | null;
  source: "measured" | "estimate" | null;
  why: string;
}

export interface FitClaim {
  word: string;
  tone: "warn" | "fail" | null;
}

// Fit, in §3's words: Fits is the norm (neutral ink); Tight carries
// its consequence in warn; Doesn't fit is fail. A fit claim with no
// measured size behind it is never rendered — the caller decides
// between a Measure action and silence. An estimated size says so.
export function fitClaim(fit: FitInfo | null | undefined): FitClaim | null {
  if (!fit || fit.peak_mib === null || fit.peak_mib === undefined) return null;
  const est = fit.source === "estimate" ? " (estimate)" : "";
  if (fit.state === "fits") return { word: `Fits${est}`, tone: null };
  if (fit.state === "tight")
    return { word: `Tight — runs, some work moves to the CPU${est}`, tone: "warn" };
  if (fit.state === "too_big") return { word: `Doesn't fit${est}`, tone: "fail" };
  if (fit.state === "heavy")
    return { word: `Heavy — slow on this PC${est}`, tone: "warn" };
  return null;
}

// The short fit word for a summary line: the claim's first word only
// ("Fits", "Tight", "Doesn't fit") — the consequence lives in the
// list the summary opens.
export function fitShort(fit: FitInfo | null | undefined): FitClaim | null {
  const c = fitClaim(fit);
  return c ? { word: c.word.split(" — ")[0] ?? c.word, tone: c.tone } : null;
}

export const fitToneClass = (tone: "warn" | "fail" | null): string =>
  tone === "warn" ? "text-warn" : tone === "fail" ? "text-fail" : "text-ink-2";

// ---- GET /build -----------------------------------------------------------------

export interface MarkNote {
  text: string;
  by?: string | null;
  at?: string | null;
}

export interface BuildRow {
  md: string;
  kind: string; // workflow | action | kind | instance | step | item |
  // recipe | unwired | brick | seam | question
  label: string;
  scope?: string; // workflows | actions | kinds | instances | steps
  key?: string;
  state?: string; // working | broken | untested
  models?: string;
  port?: string | null;
  picked?: boolean;
  needs?: string; // "none" | "gpu"
  notes?: MarkNote[];
  text?: string;
  // recipe rows (kind === "recipe")
  type?: string;
  step?: string;
  action?: string;
  recipe?: string; // the recipe file's path — backend bookkeeping, never rendered
  // missing-action rows (kind === "unwired")
  where?: string[];
  where_ids?: [string, string][];
  // brick rows (kind === "brick")
  missing?: string[];
}

export interface BuildGroup {
  needs: string; // "none" | "gpu"
  title: string;
  rows: BuildRow[];
}

export interface BuildSection {
  id: string; // broken | unmarked | missing | bricks | unwired | seams | decide | notes
  title: string;
  about: string;
  rows: BuildRow[];
  groups: BuildGroup[];
}

export interface BuildCounts {
  working: number;
  broken: number;
  unmarked: number;
  missing: number;
  unwired: number;
  bricks: number;
}

export interface MarksDoc {
  workflows?: Record<string, { state?: string | null; notes?: MarkNote[] }>;
  actions?: Record<string, { state?: string | null; notes?: MarkNote[] }>;
  kinds?: Record<string, { state?: string | null; notes?: MarkNote[] }>;
  instances?: Record<string, { state?: string | null; notes?: MarkNote[] }>;
  steps?: Record<string, { state?: string | null; notes?: MarkNote[] }>;
}

export interface BuildPayload {
  // path and markdown are the generated Build list's own bookkeeping;
  // the surface renders counts/sections and never shows either.
  current: boolean;
  marks: MarksDoc;
  counts: BuildCounts;
  sections: BuildSection[];
}

export const fetchBuild = () => get<BuildPayload>("/build");

// GET /status -> {marks, build_file} (api.py route): the marks doc on
// its own, for the setups surface's once-at-the-top marks line.
export const fetchMarks = async (): Promise<MarksDoc> =>
  (await get<{ marks: MarksDoc }>("/status")).marks;

// ---- GET /info: the registry + this PC ------------------------------------------

export interface SmokeState {
  state: string; // the ledger's word (pass | fail | …)
  at?: string | null;
  verdict?: string | null;
}

export interface SetupInfo {
  label: string;
  models: string;
  kind: string;
  file_state: string; // "ready" | "missing" | … (catalog.workflow_file_state)
  port?: string | null;
  heavy: boolean;
  fit: FitInfo;
  family: string;
  smoke: SmokeState | null;
  lora: boolean;
}

export interface ActionInfo {
  label: string;
  wired: boolean;
  recipe: boolean;
  inputs: string;
  setup: string | null; // a setup id
  port?: string | null;
}

export interface StepInfo {
  id: string;
  label: string;
  actions: { id: string; ok: boolean; seam: string | null; wired: boolean; recipe: string | null }[];
  open?: string | null;
}

export interface TypeInfo {
  label: string;
  steps: StepInfo[];
}

export interface PickInfo {
  id: string;
  by: string; // "game" | "profile" | "catalog"
}

export interface PackSummary {
  id: string;
  version: string;
  label: string;
  about: string;
  source: string;
  preview: string; // "crisp" | "smooth"
  sizes: { canvas_px?: number; source_px?: number };
  chain: Record<string, { step: string }[]>;
  suggests: Record<string, string[]>;
  loras: unknown[];
  refs: unknown[];
  palette: string;
}

export interface ActivePack extends PackSummary {
  // resolve_pack returns the pack file's own keys; the fields the
  // surface reads are the summary's, plus the lock's own extras.
  [key: string]: unknown;
}

export interface LoraEntry {
  name: string;
  strength: number;
}

export interface Registry {
  setups: Record<string, SetupInfo>;
  actions: Record<string, ActionInfo>;
  types: Record<string, TypeInfo>;
  seams: { id: string; want: string }[];
  picks: Record<string, PickInfo>;
  recipes_ready: string[];
  loras: LoraEntry[];
  packs: { packs: PackSummary[]; broken: { path: string; problem: string }[] };
  pack: ActivePack | null;
}

export interface ProfileSummary {
  id: string;
  label: string;
  status: string;
  vram_gb: number | null;
  about?: string;
  offload?: Record<string, unknown>;
  limits?: Record<string, unknown>;
}

export interface InfoPayload {
  simulated: boolean;
  game: string;
  registry: Registry;
  profile: ProfileSummary;
}

export const fetchInfoFull = () => get<InfoPayload>("/info");

// ---- GET /subjects (the step door's lookup) --------------------------------------

export interface SubjectRow {
  id: string;
  type: string;
  name?: string;
  [key: string]: unknown;
}

export const fetchSubjects = async (): Promise<SubjectRow[]> =>
  (await get<{ subjects: SubjectRow[] }>("/subjects")).subjects;

// ---- GET /bench (the Measure gate) -------------------------------------------------

export interface BenchSetupRow {
  id: string;
  label: string;
  kind: string;
  excluded: boolean | string | null;
}

export const fetchBenchSetups = async (): Promise<Map<string, boolean>> => {
  const data = await get<{ setups: BenchSetupRow[] }>("/bench");
  return new Map((data.setups || []).map((s) => [s.id, !s.excluded]));
};

export const startMeasure = (setupId: string) =>
  post<unknown>("/bench/run", { setups: [setupId], tasks: ["make"] });

// ---- recipes -----------------------------------------------------------------------

export interface RecipePayload {
  type: string;
  step: string;
  type_label: string;
  step_label: string;
  // path is the recipe file's address — backend bookkeeping, never rendered.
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

export const fetchRecipe = async (typeId: string, stepId: string): Promise<RecipePayload> =>
  (await get<{ recipe: RecipePayload }>(`/recipes/${typeId}/${stepId}`)).recipe;

export const saveRecipe = (typeId: string, stepId: string, text: string) =>
  post<{ recipe: RecipePayload; text: string }>(`/recipes/${typeId}/${stepId}`, { text });

// ---- the pick writes -----------------------------------------------------------------

export const setModelPick = (kind: string, workflow: string) =>
  post<{ registry: Registry }>("/models", { kind, workflow });

export const setPack = (pack: string | null) =>
  post<{ registry: Registry; warnings: string[] }>("/style/pack", { pack });

export const setStyleLoras = (loras: LoraEntry[]) =>
  post<{ registry: Registry }>("/style/loras", { loras });

// ---- GET /prompts ----------------------------------------------------------------------
// The build page does not use /prompts (the words live on the steps and
// in Adjust); it is typed here only because the brief asked whether the
// surface needs it. Shape: FeedbackMixin.prompts() in studio/feedback.py.

export interface PromptsPayload {
  types: Record<string, string>;
  negatives: Record<string, string>;
  loras: Record<string, LoraEntry[]>;
}

export const fetchPrompts = () => get<PromptsPayload>("/prompts");
