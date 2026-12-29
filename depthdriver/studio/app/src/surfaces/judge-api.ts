// Typed fetchers for the judging loop (design §7.5, §7.12): the
// picture screen's subject read and verdict posts, and the Verify
// surface's marks list, marking posts and reports line. Everything
// here rides the app's own get/post (../api — PinRequired and
// ApiFailure included); the shapes are typed from the backend
// handlers themselves (studio/stills.py, subjects.py, marks.py,
// feedback.py, api.py), and NOTES.md in this group carries the
// file:line evidence for each one. This module does not touch the
// repo's api.ts: it only adds the judging loop's payload types on
// top of it.
import { get, post } from "../api";
import { recordPost } from "../shell/me";

// ---------------------------------------------------------------------------
// Files

/** The file route's address for one stored picture (the pattern the
 * task names: "/api/studio/file?path=" + encodeURIComponent). The
 * legacy tree appended the picture's mtime as a cache-buster so a
 * re-made picture at the same path shows fresh; mtime is the
 * backend's float seconds, rounded the way the legacy fileUrl did. */
export function fileUrl(path: string, mtimeSeconds?: number): string {
  const base = "/api/studio/file?path=" + encodeURIComponent(path);
  return mtimeSeconds ? `${base}&t=${Math.round(mtimeSeconds)}` : base;
}

// ---------------------------------------------------------------------------
// The subject payload (GET /subjects/{id}) — the picture queue's source

export type StillState = "pending" | "approved" | "rejected" | "hidden";
export type StillKind = "still" | "mesh" | "sound" | "video" | "clip";
export type StillView = "front" | "side" | "back" | "other";

/** One picture row, as stills() presents it (studio/stills.py): the
 * registry entry's own fields spread in, with path/kind/mtime/size/
 * state/view/step normalised on top. Fields the registry may not
 * carry for a given picture stay optional — the screen leaves out
 * whatever a picture cannot support, it never invents it. */
export interface StillRow {
  path: string;
  kind: StillKind;
  state: StillState;
  /** Float seconds since the epoch (the file's mtime). */
  mtime: number;
  size?: number;
  view?: StillView | null;
  view_set?: boolean;
  step?: string | null;
  cmd?: string | null;
  job?: string | null;
  args?: Record<string, unknown> | null;
  prompt?: string | null;
  negative?: string | null;
  seed?: number | null;
  settings?: Record<string, unknown> | null;
  /** "run" when the picture was made with words chosen for that run. */
  words?: string | null;
  clip?: string | null;
  panel?: string | null;
  layer?: string | null;
  view_for?: string | null;
  map?: string | null;
  ingested?: { frame?: number | null; grid?: [number, number] } | null;
  kept?: string | null;
  kept_from?: string | null;
  simulated?: boolean;
}

/** One step row, as step_states() presents it (studio/steps.py over
 * depthdriver/flow's states()): the plan row plus its standing. */
export interface StepRow {
  id: string;
  label: string;
  kind: string; // "pictures" | "fields" | "start" | "export" | ...
  actions: string[];
  status: "not_started" | "in_progress" | "needs_ok" | "done" | "bypassed";
  available: boolean;
  blocked_by?: string | null;
  blocked_by_label?: string | null;
  media_word?: string;
  can_finish?: boolean;
  not_ready?: string[];
  bypassed?: boolean;
}

export interface SubjectDoc {
  id: string;
  name: string;
  type: string;
  prompts?: { detail?: string; negative?: string } | null;
  studio?: {
    reference?: { path?: string; ingest?: { image?: string } | null } | null;
  } | null;
}

/** One check on one picture review: the checklist row as the review
 * file carries it, with the backend's plain-words label attached
 * when the project's checklist names one. */
export interface CheckRow {
  id?: string;
  check?: string;
  label?: string;
  text?: string;
  pass?: boolean;
  ok?: boolean;
  result?: string;
  reason?: string;
  note?: string;
  why?: string;
}

/** One picture's check review (studio/stills.py reviews()). */
export interface ReviewRow {
  path: string;
  image?: string | null;
  verdict?: string | null;
  role?: string;
  checks: CheckRow[];
  clauses: Record<string, { text?: string }>;
  notProven: string[];
  simulated?: boolean;
}

export interface SubjectPayload {
  subject: SubjectDoc;
  stills: StillRow[];
  steps: StepRow[];
  reviews: ReviewRow[];
  overrides: Record<string, { prompt?: string; negative?: string; settings?: Record<string, unknown> }>;
}

export const fetchSubject = (sid: string) =>
  get<SubjectPayload>(`/subjects/${encodeURIComponent(sid)}`);

// ---------------------------------------------------------------------------
// The info payload's judging-loop slice (GET /info)

export interface CommandSpec {
  label?: string;
  /** Truthy when the action takes words (a prompt) — the legacy
   * picture screen's provenance gate. */
  prompt?: boolean;
  makes?: string;
  wired?: boolean;
}

export interface AdjustField {
  name: string;
  label: string;
  in?: string;
}

export interface SetupInfo {
  label: string;
  /** The setup's models, in plain words ("Flux 2 Klein"). */
  models: string;
  kind: string;
}

export interface JudgeInfo {
  simulated: boolean;
  game: string;
  me?: string | null;
  action_labels: Record<string, string>;
  commands: Record<string, CommandSpec>;
  adjust_fields: AdjustField[];
  type_meta: Record<string, { label: string }>;
  /** Plan rows per subject type — the Verify kinds link walks these. */
  steps: Record<string, { id: string; actions: string[] }[]>;
  registry: {
    setups: Record<string, SetupInfo>;
    actions: Record<string, { label: string; setup?: string | null }>;
  };
}

export const fetchJudgeInfo = () => get<JudgeInfo>("/info");

/** The subject list (GET /subjects): the Verify run-links find the
 * first subject of a type from these rows. */
export interface SubjectListRow {
  id: string;
  name: string;
  type: string;
}

export const fetchSubjects = async (): Promise<SubjectListRow[]> =>
  (await get<{ subjects: SubjectListRow[] }>("/subjects")).subjects;

// ---------------------------------------------------------------------------
// Verdicts and runs (the picture screen's posts)

/** POST /subjects/{id}/stills — the judging post (and, with a `step`
 * field, the place-on-a-step post). States are the registry's four:
 * approved, rejected, pending (undo), hidden. */
export interface StillStateBody {
  path: string;
  state: StillState;
  view?: StillView;
  step?: string;
}

export interface StillStateResult {
  path: string;
  state: StillState;
  view: string | null;
  kept: string | null;
  state_by?: string | null;
}

export const postStillState = (sid: string, body: StillStateBody) =>
  post<StillStateResult>(`/subjects/${encodeURIComponent(sid)}/stills`, body);

/** POST /jobs — start one run (Regenerate's "Same settings"). The
 * answer is the started job's row. A 409 carries the backend's gate
 * words in ApiFailure's message; the legacy tree's confirm dialogs
 * on those gates are not re-expressed here (see NOTES.md). */
export interface StartedJob {
  id: string;
  cmd: string;
  status: string;
}

export const startJob = (cmd: string, subject: string, step: string, args: Record<string, unknown>) =>
  post<StartedJob>("/jobs", { cmd, subject, step, args });

/** One picture on a finished job's record (GET /jobs/{id} carries
 * `pictures` once the job is no longer active — studio/api.py's
 * job() over stills.py's job_pictures()). */
export interface JobPicture {
  path: string;
  mtime: number;
  state: StillState;
  checks: CheckRow[];
  clauses: Record<string, { text?: string }>;
  notProven: string[];
}

export interface JobView {
  id: string;
  subject?: string | null;
  step?: string | null;
  status: string;
  pictures?: JobPicture[];
}

export const fetchJob = (jid: string) => get<JobView>(`/jobs/${encodeURIComponent(jid)}`);

// ---------------------------------------------------------------------------
// Verify (GET /verify, POST /status, the feedback family)

export type VerifyScope = "workflows" | "actions" | "kinds";

/** One pending check row (studio/marks.py verify()): pending and
 * missing rows share the shape; plan rows carry no scope/key. */
export interface VerifyRow {
  scope: VerifyScope;
  key: string;
  kind: "workflow" | "action" | "kind";
  title: string;
  group: string;
  about: string;
  how: string;
  /** The row's one special thing, or "" when there is none. */
  note?: string;
  specs?: string;
}

export interface PlanRow {
  key: string;
  title: string;
  about: string;
  how: string;
}

export interface VerifyPayload {
  checked: number;
  total: number;
  pending: VerifyRow[];
  missing: VerifyRow[];
  plan: PlanRow[];
  groups: Record<string, { marked: number; total: number }>;
  notProven: string[];
  new_reports: number;
}

export const fetchVerify = () => get<VerifyPayload>("/verify");

/** The marks store (GET /status): scope -> key -> the mark row. */
export interface MarkNote {
  text: string;
  by?: string | null;
  at?: string | null;
}

export interface MarkRow {
  state?: "working" | "broken" | null;
  notes?: MarkNote[];
}

export type MarksMap = Record<string, Record<string, MarkRow>>;

export const fetchMarks = async (): Promise<MarksMap> =>
  (await get<{ marks: MarksMap }>("/status")).marks;

/** POST /status — set one mark. `state` omitted/null with a note
 * saves the note only; state "untested" is not a wire value (the
 * backend reads a missing state as clearing — see marks.py
 * set_mark: body.state or None). The answer carries the whole
 * marks map as it now stands. */
export interface SetMarkBody {
  scope: VerifyScope;
  key: string;
  state?: "working" | "broken";
  note?: string | null;
  by?: string;
}

export interface SetMarkResult {
  scope: string;
  key: string;
  row: MarkRow;
  marks: MarksMap;
}

export const postMark = (body: SetMarkBody) => recordPost<SetMarkResult, SetMarkBody>("/status", body);

// ---------------------------------------------------------------------------
// Feedback (the reports line, the checker-miss sheet, marking seen)

export type FeedbackKind = "gap" | "bug" | "feedback" | "checker-miss";

export interface FeedbackLocation {
  route?: string;
  subject_id?: string;
  subject_type?: string;
  step_id?: string;
  action?: string;
  job_id?: string;
  image?: string;
}

export interface FileFeedbackBody {
  kind: FeedbackKind;
  words: string;
  location: FeedbackLocation;
  trait?: string;
  checker_said?: string;
  layer?: string;
  fix?: string;
  reverified?: boolean;
  by?: string;
}

export interface FeedbackReport {
  id: string;
  kind: FeedbackKind;
  words: string;
  where?: string;
  at?: string;
  by?: string | null;
  state: "new" | "seen";
  trait?: string | null;
  trait_label?: string;
  checker_said?: string | null;
  layer?: string | null;
  fix?: string | null;
  reverified?: boolean | null;
  seen_by?: string | null;
  seen_at?: string | null;
}

export interface FeedbackPayload {
  reports: FeedbackReport[];
  new: number;
  checker_misses: { trait: string; label?: string; count: number }[];
}

export const fetchFeedback = () => get<FeedbackPayload>("/feedback");

export const fileFeedback = (body: FileFeedbackBody) =>
  recordPost<{ report: FeedbackReport }, FileFeedbackBody>("/feedback", body);

/** POST /feedback/{id}/seen — Verify's reports line does not call
 * this (reading reports is the Feedback surface's act); it is typed
 * here because the checker-miss flow's reports share the family. */
export const feedbackSeen = (id: string) =>
  recordPost<{ report: FeedbackReport }, Record<string, never>>(
    `/feedback/${encodeURIComponent(id)}/seen`, {});
