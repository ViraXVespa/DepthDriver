// Home + Jobs API additions (DD #2319, #759; cutover #2477).
//
// Typed fetchers and payload shapes for the Home and Jobs surfaces,
// kept beside the surfaces for the integrator to merge into
// src/api.ts. Every shape here is typed from the backend handlers
// that produce it — the evidence for each field is in NOTES.md
// (same folder). Nothing here redefines what api.ts already has:
// `get` / `post`, `PinRequired`, `fetchInfo`, `fetchJobs` and the
// list-level `JobRow` are imported, not repeated. Where api.ts's
// types are narrower than the wire (its `JobRow` is the header
// indicator's subset; its `StudioInfo` names two fields of a much
// larger payload), the full shapes live here under their own names.

import { get, post } from "../api";
import { recordPost } from "../shell/me";

// ---- shared words -------------------------------------------------------------

/** A file the studio serves, addressed the way the old pages address
 * it (web/js/api.js's fileUrl): the file route plus an optional
 * cache-busting stamp from the file's mtime. */
export const fileUrl = (path: string, bust?: number): string =>
  `/api/studio/file?path=${encodeURIComponent(path)}${bust ? `&t=${Math.round(bust)}` : ""}`;

/** Plain words for a machine key: dashes and underscores become
 * spaces and the first letter is capitalised — the fallback wording
 * wherever a catalogue word is missing (the old tree's `human`,
 * web/js/subject_ui.js). */
export function humanKey(key: string): string {
  const spaced = String(key || "").replace(/[-_]+/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

/** Relative time in words, spelled out past a day — never a locale's
 * all-numeric form (the old tree's `when`, web/js/ui.js; the Smoke
 * surface's copy is smoke/ui.tsx's `when`). Accepts the wire's two
 * clocks: epoch seconds (job times) and ISO strings (subject
 * `updated`). */
export function whenWords(ts: string | number | null | undefined): string {
  if (!ts) return "";
  const d = typeof ts === "number" ? new Date(ts * 1000) : new Date(ts);
  if (Number.isNaN(d.getTime())) return "";
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}

// ---- /info (the parts Home and Jobs read) --------------------------------------

export interface TypeMeta {
  label: string;
  note: string;
  flag_linked: boolean;
}

export interface RegistrySetup {
  label: string;
}

/** GET /info as Home and Jobs read it: the type catalogue with its
 * labels and notes, the action labels (a job's name in the action's
 * own words), the reserved ids the new-subject form must refuse, and
 * the model-setup registry the "Did that work?" card names its setup
 * from. api.ts's StudioInfo carries only `simulated` and `game` of
 * this payload; the rest is backend.py's InfoMixin.info(). */
export interface StudioInfoFull {
  simulated: boolean;
  game: string;
  types: string[];
  type_meta: Record<string, TypeMeta>;
  action_labels: Record<string, string>;
  /** The command catalog, keyed by command: the job screen reads
   * only whether a command still exists (its Run-again gate). */
  commands: Record<string, unknown>;
  reserved: Array<string | { id?: string }>;
  live_push?: boolean;
  registry?: { setups: Record<string, RegistrySetup> };
}

export const fetchStudioInfo = () => get<StudioInfoFull>("/info");

/** A type's display label: the project's own word for the type, falling
 * back to the key spelled out (the old tree's `human` for types). */
export const typeLabel = (info: StudioInfoFull | undefined, type: string): string =>
  info?.type_meta[type]?.label || humanKey(type);

/** An action's display label: the action's own words from /info,
 * falling back to the command key spelled out. */
export const actionLabel = (info: StudioInfoFull | undefined, cmd: string): string =>
  info?.action_labels[cmd] || humanKey(cmd);

// ---- subjects ------------------------------------------------------------------

/** One row of GET /subjects: the store's index row (id, type, name,
 * updated, tags) widened by the backend with the subject's flag
 * counts, its export stamp and its waiting-picture count. A subject
 * whose record will not load carries `broken` instead. */
export interface SubjectRow {
  id: string;
  type: string;
  name: string;
  /** ISO time the record last changed. */
  updated: string;
  tags?: string[];
  /** How many of the subject's own earlier things changed and were
   * not redone ("Needs a redo" when > 0). */
  hard: number;
  /** How many linked things changed ("Might need a look" when > 0). */
  soft: number;
  exported_at?: string | null;
  /** Pictures waiting for the owner's verdict, across all steps. */
  pending: number;
  broken?: boolean;
}

export const fetchSubjects = async (): Promise<SubjectRow[]> =>
  (await get<{ subjects: SubjectRow[] }>("/subjects")).subjects;

/** One picture on a subject's page (GET /subjects/{id}'s `stills`):
 * the registry entry's own fields ride along unlisted; these are the
 * ones Home and the job screen read. `state` is the judgement state —
 * pending until the owner approves, rejects or hides the picture. */
export interface StillRow {
  path: string;
  /** still | mesh | sound | video | clip */
  kind: string;
  /** pending | approved | rejected | hidden */
  state: string;
  /** The step this picture belongs to, or null when it is not filed
   * on a step yet (the subject's loose pictures). */
  step?: string | null;
  mtime: number;
  size?: number;
  view?: string | null;
  simulated?: boolean;
}

/** One step on a subject's page (GET /subjects/{id}'s `steps`): the
 * type's plan row widened with the step's live standing. `status` is
 * not_started | in_progress | needs_ok | done | bypassed; `pending`
 * counts the step's pictures waiting for a verdict; `job` is the id
 * of the job running on the step right now, when one is. */
export interface StepRow {
  id: string;
  label: string;
  kind: string;
  status: string;
  pending: number;
  pictures: number;
  approved: number;
  available: boolean;
  blocked_by_label?: string | null;
  job?: string | null;
}

/** The subject record as POST /subjects answers it and as
 * GET /subjects/{id} carries it under `subject` — Home reads only
 * its identity fields; the rest of the record is the subject
 * surface's business. */
export interface SubjectDoc {
  id: string;
  type: string;
  name: string;
}

/** GET /subjects/{id}: the subject's full page payload. Home reads
 * `subject`, `steps` and `stills` (the attention list and the work
 * cards are computed from exactly these, as the old home page
 * computed them); the job screen reads nothing here — its pictures
 * ride the job payload itself. */
export interface SubjectShow {
  subject: SubjectDoc;
  steps: StepRow[];
  stills: StillRow[];
}

export const fetchSubjectShow = (id: string) => get<SubjectShow>(`/subjects/${id}`);

/** POST /subjects — create a subject of a type, blank or copied from
 * a template subject of the same type (the legacy new-subject form's
 * body, web/js/views_home.js). Answers the created record. */
export interface CreateSubjectBody {
  type: string;
  name: string;
  id?: string | null;
  template?: string | null;
}

export const createSubject = (body: CreateSubjectBody) =>
  post<{ subject: SubjectDoc }>("/subjects", body);

/** POST /subjects/{id}/stills — a picture's judgement: the endpoint
 * the legacy picture screen judges through, and so the one the job
 * screen's approve / reject buttons use. `view` rides only when the
 * caller is correcting which side a picture shows; the job screen
 * never sends it. */
export interface SetStillBody {
  path: string;
  state: "approved" | "rejected" | "pending" | "hidden";
  view?: string;
  step?: string;
}

export const setStillState = (subjectId: string, body: SetStillBody) =>
  post<SubjectShow>(`/subjects/${subjectId}/stills`, body);

// ---- jobs ------------------------------------------------------------------------

/** Every status a job can be in (core/jobs.py's STATUSES). */
export type JobStatus =
  | "queued" | "running" | "done" | "failed" | "error" | "cancelled" | "lost";

/** One event in a job's record: a log line or a stage change, in
 * sequence order. `since` slicing on GET /jobs/{id} returns only the
 * events past the sequence number the reader already holds. */
export interface JobEvent {
  seq: number;
  t: number;
  /** log | stage | … */
  kind: string;
  msg: string;
  pct: number;
}

/** What "Did that work?" marks: the action and the workflow (model
 * setup) the run used, when the run has either. */
export interface JobAskAbout {
  action?: string;
  workflow?: string;
}

/** The owner's answer to "Did that work?", once given. */
export interface JobAnswer {
  state: "working" | "broken" | "skip";
  at: string;
  note?: string;
}

/** One entry in a finished job's `result.added`: a file the run made. */
export interface JobAddedFile {
  path: string;
}

/** One check inside a job result or a picture review: the check's
 * own words ride under whichever of these fields the checker wrote;
 * a check counts as failed when `pass` or `ok` is exactly false. */
export interface JobCheck {
  id?: string;
  label?: string;
  text?: string;
  note?: string;
  why?: string;
  check?: string;
  pass?: boolean;
  ok?: boolean;
}

/** A finished job's result, as the job bodies return it. Only the
 * fields the job screen reads are typed; a body may add more. */
export interface JobResult {
  added?: JobAddedFile[];
  checks?: JobCheck[];
  /** The adjusted settings the run used, when it used any. */
  adjusted?: unknown;
}

/** One of a finished job's pictures, with its judgement state and the
 * check review for it when one exists (backend's job_pictures). Only
 * finished jobs carry `pictures`; a running job's view has none. */
export interface JobPicture {
  path: string;
  mtime: number;
  /** pending | approved | rejected | hidden */
  state: string;
  checks: JobCheck[];
  notProven: string[];
  clauses: Record<string, { text?: string }>;
}

/** A job as the list and the detail view read it: core/jobs.py's
 * row()/view() shape, plus the API layer's `ask` (whether "Did that
 * work?" should be offered) and, on the detail view of a finished
 * job, `pictures`. This widens api.ts's JobRow, which names only
 * the header indicator's fields. */
export interface JobFull {
  id: string;
  cmd: string;
  subject: string | null;
  step: string | null;
  args: Record<string, unknown>;
  status: JobStatus;
  stage: string;
  pct: number;
  simulated: boolean;
  gpu: boolean;
  ask_about: JobAskAbout;
  answer: JobAnswer | null;
  ask: boolean;
  /** Epoch seconds. */
  created: number;
  finished: number | null;
  /** Epoch seconds when the page last looked at this job, or
   * null (issue #1903). */
  seen: number | null;
  result: JobResult | null;
  error: string | null;
  /** Detail view only (empty on list rows). */
  events?: JobEvent[];
  last_seq?: number;
  /** Detail view only, finished jobs only. */
  pictures?: JobPicture[];
}

export const isJobActive = (job: Pick<JobFull, "status">): boolean =>
  job.status === "queued" || job.status === "running";

/** The finished states that wait for the user's verdict — the API
 * layer's ASK_STATUSES (studio/api.py), the tree's standing answer
 * to which end states carry a result worth asking about. Cancelled
 * is her own act and lost is the studio's failure to keep the run;
 * neither waits (issue #1903). */
export const VERDICT_WAITING: ReadonlySet<JobStatus> = new Set(["done", "failed", "error"]);

/** Finished, waiting for a verdict, and not yet looked at — the
 * header dot's population (issue #1903). A seen stamp counts only
 * at or after the finish: she may have opened the job while it
 * still ran, before there was an outcome to see. */
export const isUnseenFinished = (
  job: Pick<JobFull, "status" | "seen" | "finished">,
): boolean =>
  VERDICT_WAITING.has(job.status) &&
  !(job.seen != null && job.finished != null && job.seen >= job.finished);

/** GET /jobs — every job the registry holds, newest first (the old
 * jobs.js `all()` order; the wire order is not relied on). */
export const fetchJobsFull = async (): Promise<JobFull[]> => {
  const rows = (await get<{ jobs: JobFull[] }>("/jobs")).jobs;
  return [...rows].sort((a, b) => b.created - a.created);
};

/** GET /jobs/{id} — the full view, its events sliced past `since`
 * (the sequence number of the last event already held; 0 reads
 * from the start). */
export const fetchJob = (id: string, since = 0) =>
  get<JobFull>(`/jobs/${id}?since=${since}`);

/** POST /jobs — start an action (the legacy Run-again call). */
export interface StartJobBody {
  cmd: string;
  subject: string | null;
  step?: string | null;
  args: Record<string, unknown>;
  ack_soft?: boolean;
}

export const startJob = (body: StartJobBody) => post<JobFull>("/jobs", body);

/** POST /jobs/{id}/cancel — a request, not a kill: the run stops at
 * its next stage boundary. Answers the job's row as it now stands. */
export const cancelJob = (id: string) => post<JobFull>(`/jobs/${id}/cancel`, {});

/** POST /jobs/{id}/worked — the "Did that work?" answer. `marks`
 * narrows what the answer marks: ["action"] marks only the action,
 * leaving the model setup unmarked (the card's "Mark the model too"
 * box, unticked). Answers the job's row as it now stands. */
export interface WorkedBody {
  state: "working" | "broken" | "skip";
  note?: string | null;
  marks?: Array<"action" | "workflow">;
}

export const answerWorked = (id: string, body: WorkedBody) =>
  recordPost<JobFull, WorkedBody>(`/jobs/${id}/worked`, body);

/** POST /jobs/{id}/seen — she looked at this job: the Jobs list
 * rendered it, or its own screen opened (issue #1903). Answers
 * the job's row as it now stands. */
export const markJobSeen = (id: string) => post<JobFull>(`/jobs/${id}/seen`, {});

// ---- the live websocket -----------------------------------------------------------

/** Messages on /api/studio/live (fastapi_server.py's _LiveFeed):
 * one snapshot on connect, then only what changed — the jobs list,
 * one job's view sliced by `since`, or the smoke watcher's state.
 * Home and Jobs read the job messages and ignore the watcher's (the
 * Smoke surface and the header own that one). `watcher` is the
 * backend's watcher record, whose shape is the Smoke payload's; it
 * is typed loosely here because neither of these surfaces reads
 * inside it. */
export type LiveMessage =
  | { type: "snapshot"; jobs: JobFull[]; watcher: unknown }
  | { type: "jobs"; jobs: JobFull[] }
  | { type: "job"; job: JobFull }
  | { type: "watcher"; watcher: unknown };

/** Open the live channel. Returns null where WebSocket itself is
 * unavailable; a refused or dropped socket is the caller's to
 * retry — these surfaces treat the channel as an accelerator over
 * their TanStack Query reads, never as the only source. */
export function openLiveSocket(onMessage: (msg: LiveMessage) => void): WebSocket | null {
  try {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/api/studio/live`);
    ws.onmessage = (ev: MessageEvent<string>) => {
      try {
        onMessage(JSON.parse(ev.data) as LiveMessage);
      } catch {
        /* a garbled frame carries nothing to reconcile */
      }
    };
    return ws;
  } catch {
    return null;
  }
}

// ---- canonical job state words (§§3–4) ----------------------------------------------

/** A job status resolved to the design's one state table: the
 * canonical word and its meaning. A job that ran and failed its
 * checks is "Did not pass" (§3) — not the case word "Failed"; an
 * error or a lost run is "Stopped"; a user-stopped run is
 * "Cancelled", which is not a failure. (The old tree's jobStateKey
 * in web/js/states.js, carried across.) */
export const JOB_STATE: Record<JobStatus, { word: string; tone: "ok" | "warn" | "fail" | "run" | "unknown" }> = {
  queued: { word: "Queued", tone: "run" },
  running: { word: "Running", tone: "run" },
  done: { word: "Done", tone: "ok" },
  failed: { word: "Did not pass", tone: "fail" },
  error: { word: "Stopped", tone: "fail" },
  lost: { word: "Stopped", tone: "fail" },
  cancelled: { word: "Cancelled", tone: "unknown" },
};

/** Tailwind classes for a state badge in the meaning's tint (§6:
 * a badge is a display, never tappable, always the canonical word
 * in its §3 colour, Micro step). Queued adds its §3 form: the run
 * colour at 60% with a dashed edge. */
export function badgeClasses(tone: "ok" | "warn" | "fail" | "run" | "unknown", queued = false): string {
  const base = "t-micro inline-block flex-none rounded-badge px-2 py-1 whitespace-nowrap";
  switch (tone) {
    case "ok":
      return `${base} bg-ok/15 text-ok`;
    case "warn":
      return `${base} bg-warn/15 text-warn`;
    case "fail":
      return `${base} bg-fail/15 text-fail`;
    case "run":
      return queued
        ? `${base} border border-dashed border-run/60 bg-run/10 text-run`
        : `${base} bg-run/15 text-run`;
    case "unknown":
      return `${base} bg-unknown/15 text-unknown`;
  }
}
