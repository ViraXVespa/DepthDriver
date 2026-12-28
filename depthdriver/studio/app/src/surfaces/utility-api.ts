// Typed fetchers for the studio's utility band — Coverage,
// Benchmarks, Hardware, Feedback (DD issue 763) — against the same backend
// the legacy pages used. This module sits beside the repo's api.ts
// (which it imports for get/post and the PinRequired contract) and
// does not edit it. Every shape below is typed from the handler code
// named in NOTES.md; fields the handlers can omit or null are typed
// that way, and nothing here invents a field the wire does not carry.

import { get, post, type StudioInfo } from "../api";
import { recordPost } from "../shell/me";

// ---- shared small words -------------------------------------------------

/** The legacy pages' name for an id (web/js/subject_ui.js `human`):
 * dashes and underscores become spaces, the first letter rises. A
 * type's own label, when the project gave one, wins over this — callers
 * check type_meta first. */
export function human(id: string): string {
  const spaced = id.replace(/[-_]+/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
] as const;

/** "7 Dec 2026" from an ISO stamp; an unreadable stamp falls back to
 * its date part rather than disappearing. */
export function dayWords(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return `${d.getDate()} ${MONTHS[d.getMonth()] ?? ""} ${d.getFullYear()}`;
}

/** The /info payload's type table (studio/info.py): the project's own
 * label and note for a subject type — Coverage's "what the project needs
 * it for, in the project's words" comes from here. api.ts's StudioInfo
 * types only the two fields the shell reads, so the band reads the
 * wider shape through this fetcher instead of widening api.ts. */
export interface TypeMeta {
  label: string;
  note: string;
  flag_linked?: unknown;
}

export interface UtilityInfo extends StudioInfo {
  types?: string[];
  type_meta?: Record<string, TypeMeta>;
}

export const fetchUtilityInfo = () => get<UtilityInfo>("/info");

// ---- Coverage (GET /coverage) --------------------------------------------

/** One slot, as CoverageMixin.coverage's view() returns it
 * (studio/coverage.py): the project's slot row (config/load.py
 * coverage_slots: id, type, source) plus the store's exported/stale
 * flags (core/store.py coverage), the subject flag and the rendered
 * state. `state` is the wire word; the surface maps it to the
 * canonical §3/§4 words (stale → Out of date). */
export interface CoverageSlot {
  id: string;
  type: string;
  source: string;
  exported: boolean;
  stale: boolean;
  subject: boolean;
  state: "empty" | "in_progress" | "sent" | "stale";
}

export interface CoveragePayload {
  /** Total slot count (the store's count, not a list length). */
  slots: number;
  /** Slots not yet sent. */
  open: number;
  simulated: boolean;
  missing: CoverageSlot[];
  all: CoverageSlot[];
}

export const fetchCoverage = () => get<CoveragePayload>("/coverage");

// ---- Benchmarks (GET /bench, POST /bench/run, POST /bench/cancel) ---------

/** The bench task names, in the suite's own order (bench/suite.py
 * TASKS). The Run sheet's toggles offer exactly these. */
export const BENCH_TASKS = ["make", "style", "tune"] as const;
export type BenchTask = (typeof BENCH_TASKS)[number];

export const BENCH_TASK_WORDS: Record<BenchTask, string> = {
  make: "Make",
  style: "Style lock",
  tune: "Tune to approval",
};

/** One task's headline scores (bench/measure.py score_runs /
 * score_tune): fractions are 0..1 shares, times are seconds, memory
 * is MiB — the surface states the unit on every row. Fields a task
 * does not produce stay absent or null (tune has turns/status, style
 * adds adherence, make/style add consistency when it could be
 * measured). */
export interface BenchTaskScores {
  runs?: number;
  judged?: number;
  passed?: number;
  accuracy?: number | null;
  median_seconds?: number | null;
  peak_vram_mib?: number | null;
  adherence?: number | null;
  consistency?: {
    off_palette_worst: number | null;
    accent_retention?: number | null;
  } | null;
  /** Tune task only. */
  status?: string | null;
  turns?: number | null;
  limit?: number | null;
}

export interface BenchFit {
  id: string | null;
  label: string;
  vram_gb: number | null;
}

/** One comparison-table row (bench/report.py rows()): one measured
 * setup, its per-task scores, and its mark candidate — "Working" or
 * "Broken" when every judged make run agreed, else null. */
export interface BenchRow {
  id: string;
  label: string;
  kind: string | null;
  tasks: Partial<Record<BenchTask, BenchTaskScores>>;
  catalog_mib: number | null;
  catalog_est_mib: number | null;
  fit: BenchFit | null;
  candidate: "Working" | "Broken" | null;
}

export interface BenchArtifact {
  name: string;
  path: string;
  /** Added by BenchmarksMixin.bench(): whether the kept file stands. */
  exists: boolean;
  /** Added by BenchmarksMixin.bench(): the /bench-file URL, or null. */
  url: string | null;
}

export interface BenchRunRecord {
  seed: number | null;
  verdict: string;
  seconds: number | null;
  vram_mib: number | null;
  artifacts: BenchArtifact[];
}

export interface BenchTaskEntry {
  runs: BenchRunRecord[];
  scores: BenchTaskScores;
}

/** The latest finished batch (bench/runner.py run_batch, as
 * BenchmarksMixin.bench() re-shapes its setups with artifact
 * exists/url). `machine` is the host's hostname on the wire; the
 * surface does not print it (no machine text in the user's path) —
 * provenance says "this PC". */
export interface BenchBatch {
  id: string;
  at: string;
  by?: string | null;
  machine?: string;
  profile?: string | null;
  seeds: number[];
  setups: Record<string, Partial<Record<BenchTask, BenchTaskEntry>>>;
}

/** One setup a new batch can pick (BenchmarksMixin.bench(), from
 * bench/suite.py derive_setups): `excluded` is the plain-words reason
 * a setup cannot be benchmarked, or null; `pick` is the smart
 * default's per-kind pick; `mark` is the status store's word
 * ("untested" until a person marks it working or broken). */
export interface BenchSetup {
  id: string;
  label: string;
  kind: string;
  tasks: BenchTask[];
  excluded: string | null;
  pick: boolean;
  mark: string;
}

export interface BenchRunState {
  running: boolean;
  lines: string[];
  error: string | null;
  batch: string | null;
}

export interface BenchPayload {
  batch: BenchBatch | null;
  rows: BenchRow[];
  setups: BenchSetup[];
  run: BenchRunState;
  simulated: boolean;
}

export const fetchBench = () => get<BenchPayload>("/bench");

export interface BenchRunBody {
  setups: string[];
  tasks: BenchTask[];
}

export const runBench = (body: BenchRunBody) =>
  post<{ started: boolean }>("/bench/run", body);

export const cancelBench = () => post<{ cancelling: boolean }>("/bench/cancel", {});

// ---- Hardware (GET /hardware, POST /hardware/*) ---------------------------

/** How one setup fits a profile (depthdriver/hwprofiles fit()): the state
 * word is the wire's; the surface renders §3's fit words from the
 * state and never renders a claim when peak_mib is null. */
export interface HwFit {
  state: "fits" | "tight" | "heavy" | "too_big" | "unknown" | string;
  words: string;
  peak_mib: number | null;
  source: "measured" | "estimate" | null;
  why: string;
}

export interface HwProfilePick {
  kind: string;
  workflow: string;
  label: string;
  fit: HwFit | null;
  why: string;
}

export interface HwProfile {
  id: string;
  label: string;
  status: string;
  /** True when the profile's status is "reference" (measured). */
  tested: boolean;
  measured_on: string[];
  vram_gb: number | null;
  ram_gb: number | null;
  about: string;
  origin: string;
  active: boolean;
  picks: HwProfilePick[];
  left_out: { kind: string; why: string }[];
  offload: {
    text_encoder?: string;
    free_between_families?: boolean;
    lowvram?: boolean;
  };
}

/** This PC's card, as setup/core.py poll_gpu returns it (via
 * setup/gpu.py): null on the payload when no supported card answers.
 * `others` names any further cards that answered and were not
 * profiled for. */
export interface HwMachine {
  name?: string;
  vram_gb: number;
  vram_mib?: number;
  vendor?: string;
  unified?: boolean;
  others?: string[];
}

/** The ±2 GB assessment (setup/core.py assess), in data: the tested
 * profile that covers this card, untested profiles near it, the
 * highest shipped profile, and whether the card is below them all. */
export interface HwAssessment {
  auto: string | null;
  near_untested: string[];
  highest: string | null;
  below_all: boolean;
  near_gb: number;
}

export interface HwModelFile {
  file: string;
  state: "ready" | "missing" | "wrong-size" | "unknown" | string;
  gated: boolean;
  license: string | null;
  page: string | null;
  has_source: boolean;
}

export interface HwLicense {
  name: string;
  page: string;
}

export interface HwSetup {
  id: string;
  label: string;
  kind: string;
  fit: HwFit | null;
  files: HwModelFile[];
  licenses: HwLicense[];
  gated: boolean;
}

export interface HwFormKind {
  kind: string;
  setups: { id: string; label: string }[];
}

export interface HwDownloadState {
  running: boolean;
  lines: string[];
  error: string | null;
  done: string[];
  failed: string[];
}

/** The hardware payload. GET /hardware wraps it in {hardware: …}
 * (studio/api.py); the POSTs return the same wrapper, some with an
 * extra word (created). models_dir is a raw path on the wire — typed
 * here for completeness, never printed by the surface. */
export interface HardwarePayload {
  simulated: boolean;
  machine: HwMachine | null;
  assessment: HwAssessment | null;
  active: string;
  profiles: HwProfile[];
  kinds: HwFormKind[];
  setups: HwSetup[];
  models_dir: string | null;
  download: HwDownloadState;
}

export const fetchHardware = async (): Promise<HardwarePayload> =>
  (await get<{ hardware: HardwarePayload }>("/hardware")).hardware;

export interface HwProfilePickBody {
  kind: string;
  workflow: string;
  why: string;
}

export interface HwCreateProfileBody {
  id: string;
  label: string;
  vram_gb: number;
  ram_gb: number;
  about?: string;
  picks: HwProfilePickBody[];
  offload: {
    text_encoder: "cpu" | "gpu";
    free_between_families: boolean;
    lowvram: boolean;
  };
}

export const createHwProfile = (body: HwCreateProfileBody) =>
  post<{ hardware: HardwarePayload; created: string }>("/hardware/profiles", body);

export const setActiveHwProfile = (profile: string) =>
  post<{ hardware: HardwarePayload }>("/hardware/active", { profile });

export interface HwDownloadBody {
  setups: string[];
  /** License pages the person confirmed they accepted themselves. */
  accepted: string[];
}

export const downloadHwModels = (body: HwDownloadBody) =>
  post<{ hardware: HardwarePayload }>("/hardware/download", body);

// ---- Feedback (GET /feedback, POST /feedback, POST /feedback/{id}/seen) ---

export const FEEDBACK_KINDS = {
  gap: { label: "Gap", about: "something is missing or not set up" },
  bug: { label: "Bug", about: "something went wrong" },
  feedback: { label: "Feedback", about: "an idea or a wording fix" },
  "checker-miss": {
    label: "Checker miss",
    about: "the checker passed something a person fails",
  },
} as const;

export type FeedbackKind = keyof typeof FEEDBACK_KINDS;

/** The kinds the report sheet offers. Checker miss is not one of
 * them: it has its own sheet on a picture (the trait picker), which
 * files a stronger report than this sheet's words could. The list
 * below still labels old checker-miss reports. */
export const SHEET_KINDS = ["gap", "bug", "feedback"] as const;
export type SheetKind = (typeof SHEET_KINDS)[number];

/** Where a report was filed from (studio/feedback.py file_feedback:
 * only these keys survive the filter, and only non-empty ones). */
export interface FeedbackLocation {
  route?: string;
  view?: string;
  subject_id?: string;
  subject_type?: string;
  step_id?: string;
  action?: string;
  job_id?: string;
  image?: string;
}

/** One filed report (the dd.feedback/1 record file_feedback writes).
 * trait_label is attached by feedback_list() for checker-miss
 * reports whose trait is a checklist id. */
export interface FeedbackReport {
  schema: string;
  id: string;
  kind: FeedbackKind | string;
  words: string;
  trait: string | null;
  trait_label?: string;
  checker_said: string | null;
  layer: string | null;
  fix: string | null;
  reverified: boolean | null;
  where: string;
  location: FeedbackLocation;
  simulated: boolean;
  game: string;
  by: string | null;
  at: string;
  state: "new" | "seen" | string;
  seen_by: string | null;
  seen_at: string | null;
}

export interface CheckerMissCount {
  trait: string;
  label?: string;
  count: number;
}

export interface FeedbackPayload {
  reports: FeedbackReport[];
  new: number;
  checker_misses: CheckerMissCount[];
}

export const fetchFeedback = () => get<FeedbackPayload>("/feedback");

export interface FileFeedbackBody {
  kind: SheetKind;
  words: string;
  location: FeedbackLocation;
}

export const fileFeedback = (body: FileFeedbackBody) =>
  recordPost<{ report: FeedbackReport }, FileFeedbackBody>("/feedback", body);

export const markFeedbackSeen = (id: string) =>
  recordPost<{ report: FeedbackReport }, Record<string, never>>(`/feedback/${id}/seen`, {});
