// The Smoke payload's shapes, as the studio API carries them — the
// same payload the old Smoke page consumes (backend._smoke_payload:
// coverage rows with each entry's kept outputs attached, the notes
// store's records riding on the rows). Nothing here is invented for
// the app: a field exists because the payload carries it, and the
// words for it live in the components that render it.

export interface ArtifactRef {
  name: string;
  kind: string; // image | mesh | sound | video | text | file (artifacts.kind_of)
  slot?: string;
  path?: string;
  /** What the file was to the run, in plain words (kept inputs only). */
  role?: string;
  exists: boolean;
  url?: string;
  /** A mesh's preview-grade copy (#708): the stage judges shape from
   * the light derivative; the true file stays at `url`. */
  preview_url?: string;
  /** A picture's measured mean brightness (mean luma, 0–255 — the
   * smoke verdicts' picture_stats measure), carried by the payload
   * builder for every kept picture it serves, given or made (#1055).
   * Absent when the file is gone or does not decode. */
  brightness_mean?: number;
}

export interface RunSnapshot {
  at: string;
  fingerprint: string;
  verdict: string;
}

export interface NoteResolution {
  at: string;
  by: string | null;
  text: string;
}

export interface SmokeNote {
  id: string;
  at: string;
  by: string | null;
  text: string;
  flagged: boolean;
  run: RunSnapshot | null;
  resolution?: NoteResolution | null;
  edited_at?: string;
}

/** A review or a skip: the queue's per-run human records (#561). */
export interface QueueRecord {
  at: string;
  by: string | null;
  run: RunSnapshot | null;
}

export interface KnownIssue {
  number: number;
  title: string | null;
  at: string;
  by: string | null;
  /** Read in where the payload is built; null where no state could
   * be read — unknown never resurfaces a parked case. */
  state?: string | null;
}

export interface KnownRecord {
  run: RunSnapshot | null;
  issues: KnownIssue[];
  parked: QueueRecord | null;
  resurfaced?: boolean;
}

export interface Suspicion {
  source?: string;
  class?: string;
  part?: string;
  text?: string;
  outcome?: string; // corroborated | refuted | indeterminate
  reason?: string;
  measurements?: Record<string, unknown>;
}

export interface Corroboration {
  state?: string; // flagged | unverified | not_run | clean
  suspicions?: Suspicion[];
  flag_written?: boolean;
  problems?: string[];
}

export interface EntryReview {
  outcome?: string; // pass | fail | unparseable
  answers?: { performed?: boolean; looks_correct?: boolean; clear?: boolean } | null;
  explanation?: string;
  workflow?: string;
  model?: string;
  at?: string;
  fingerprint?: string;
  corroboration?: Corroboration | null;
  /** The packet this review judged, kept on the record (#1693): the
   * exact prompt text of the ask the verdict stands on, and the kept
   * picture that was sent with it — the composed sheet, or the
   * single panel. Absent on reviews recorded before packet keeping. */
  packet_prompt?: string;
  packet_sheet?: ArtifactRef;
}

export interface SmokeRequest {
  prompt?: string;
  negative?: string;
  workflow?: string;
  seed?: number;
  size?: [number, number];
  models?: string[];
  action?: string;
  args?: Record<string, unknown>;
  settings?: Record<string, unknown>;
  setups?: SmokeRequest[];
}

export interface SmokeEntry {
  at: string;
  by?: string | null;
  machine?: string;
  verdict?: string;
  fingerprint?: string;
  seconds?: number | null;
  vram_mib?: number | null;
  measurements?: Record<string, unknown>;
  problems?: string[];
  artifacts?: ArtifactRef[];
  fail_artifacts?: ArtifactRef[];
  fail_at?: string;
  inputs?: ArtifactRef[];
  fail_inputs?: ArtifactRef[];
  request?: SmokeRequest;
  fail_request?: SmokeRequest;
  review?: EntryReview;
  notProven?: string[];
  /** The run's fingerprint parts, as the ledger recorded them
   * (runner.py writes fingerprint_parts(case) onto the entry): the
   * judge part is the judge's identity, whose `kind` names the
   * judge that read the run — the key the near-black note's
   * register keys on (#1060). */
  parts?: { judge?: { kind?: string } };
}

export interface SmokeAsk {
  prompt?: string | null;
  negative?: string | null;
  pictures?: string[];
  mask?: string | null;
  mesh?: string | null;
}

export interface SmokeRow {
  id: string;
  label: string;
  kind?: string;
  action?: string;
  type?: string;
  step?: string;
  op?: string;
  brick?: string;
  state: string;
  case: string | null;
  ask: SmokeAsk | null;
  /** What the case proves, in plain words, where the case declares
   * one (#869) — the intent its result is judged against. */
  purpose?: string | null;
  /** Whether the row's action takes no text prompt by its declared
   * shape (#2146): its charge is its purpose, presented in the
   * prompt's place — never an empty prompt. */
  promptless?: boolean;
  entry: SmokeEntry | null;
  entry_current: boolean;
  expects_inputs: boolean;
  notes: SmokeNote[];
  flagged: number;
  /** Of the row's outstanding flags, how many are the VL review
   * follow-up's (its own flags and its mesh corroboration's) — the
   * split the qualifier names when a case's flags are all the
   * machine's (#1058). */
  vl_flagged: number;
  review: QueueRecord | null;
  skip: QueueRecord | null;
  known: KnownRecord | null;
  proof_failed: boolean;
  /** The person's verdict on a passed case, as the coverage layer's
   * one accounting judged it where the payload was built (#849):
   * the note itself, or null. Both surfaces read this field — neither
   * re-derives the verdict from the notes (issue #2005). */
  person_fail: SmokeNote | null;
  /** The person's flag standing on the case, from the same
   * accounting (#1691): the note itself, or null. */
  person_flag: SmokeNote | null;
}

export interface WatcherActivity {
  kind: string; // running | reviewing | waiting
  case?: string;
  label?: string;
  since?: string;
  // A waiting record's blocker, in the watch's own plain words
  // ("ComfyUI is busy (2 in the queue)" — issue #1039). Absent on
  // records from a watch from before the reason was carried, and
  // while the idle gate is simply counting down.
  reason?: string;
}

export interface WatcherState {
  started?: string;
  activity?: WatcherActivity | null;
  code?: string;
}

export interface ReviewerRow {
  model?: string;
  structural?: boolean;
  reviews: number;
  raised: number;
  corroborated: number;
  refuted: number;
  indeterminate: number;
}

export interface SmokePayload {
  simulated: boolean;
  watcher: WatcherState | null;
  code: { checkout: string | null };
  /** The derivation's lag (issue #1978): present when the figures
   * were computed with code older than the code they should have
   * been computed with — the checkout the studio's tree now stands
   * on (`checkout`), or the watch's code (`watcher_code`, issue
   * #2322) — because the fresh derivation could not be read,
   * naming the code that computed them beside the code it lags.
   * Absent (or null) when the figures are the code they should
   * be. A payload from before the field reads as no lag, the
   * standing case it cannot distinguish. */
  code_lag?: { computed_with: string | null; checkout?: string; watcher_code?: string } | null;
  /** The serving process's own code standing behind the live
   * watch's code (issue #2322): present when the studio serves
   * code older than the code the watch recorded the ledger under,
   * naming both — whether or not the figures themselves were
   * derived with the watch's code. Absent (or null) when the two
   * codes agree or no watch's code stands recorded. A payload
   * from before the field reads as no standing-behind, the case
   * it cannot distinguish. */
  code_behind_watcher?: { serving: string; watcher_code: string } | null;
  counts: Record<string, number>;
  flagged: number;
  vl_flagged: number;
  reviewers: ReviewerRow[];
  covered: number;
  total: number;
  workflows: SmokeRow[];
  actions: SmokeRow[];
  territory: SmokeRow[];
  ops: SmokeRow[];
  models: { file: string; workflows: string[]; state: string }[];
  cases: Record<string, string>;
  skip_reasons: Record<string, string>;
  /** Cases the watcher will run, in the order it will run them
   * (#861). The rows do not carry a case's model footprint, so
   * this order is computed with the watcher's own schedule and
   * carried here. Absent on a payload from before the field. */
  owed_next?: { case: string; label: string }[];
  /** The machine note authors' names (issue #2300): the VL
   * review's follow-up flag author and the mesh corroboration's
   * author, read from smoke/review.py where the payload is built
   * (issue #1861), so the pages classify machine notes by the
   * served names and no frontend source transcribes them. Absent
   * on a payload from before the field. */
  machine_authors?: { vl_flag: string; corroboration: string };
}

export const allRows = (d: SmokePayload): SmokeRow[] => [
  ...d.workflows,
  ...d.actions,
  ...(d.territory || []),
  ...(d.ops || []),
];
