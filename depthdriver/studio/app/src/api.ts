// The studio API, read through the same contract the old pages use:
// JSON in and out under /api/studio/*, and a 401 carrying pin_required
// means the PIN gate owns the screen (the old tree's "dd-pin" event,
// here a thrown PinRequired the shell catches at its root). Data that
// is not live is fetched through TanStack Query (SPA design §2.5);
// nothing in the app polls on its own timers outside the chrome's
// documented reads. The Jobs step owns the jobs socket. Smoke opens
// its own socket to /api/studio/live so a finished run refreshes the
// page without waiting for the refetch (surfaces/Smoke.tsx).

export class PinRequired extends Error {
  constructor() {
    super("the studio PIN is required");
    this.name = "PinRequired";
  }
}

export class ApiFailure extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiFailure";
    this.status = status;
  }
}

/** The studio could not be reached at all — the server stopped,
 * the network dropped, the PC slept. fetch() answers that with
 * the browser's own exception text, which is different in every
 * browser and is never copy; this typed error carries the one
 * designed sentence instead (the PIN gate's standing words for
 * the same fact, issue #1899). */
export class StudioUnreachable extends Error {
  constructor() {
    super("The studio could not be reached.");
    this.name = "StudioUnreachable";
  }
}

/** The words a screen may show for a failed read (issue #1899):
 * an ApiFailure's own message — the studio's designed words for
 * that answer — the unreachable sentence, or, for anything else,
 * the unreachable sentence again. An unknown error's own text
 * never reaches a screen. */
export function errorWords(err: unknown): string {
  if (err instanceof ApiFailure) return err.message;
  if (err instanceof StudioUnreachable) return err.message;
  return "The studio could not be reached.";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/studio${path}`, {
      method,
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new StudioUnreachable();
  }
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (res.status === 401 && (data as { pin_required?: boolean } | null)?.pin_required) {
    throw new PinRequired();
  }
  if (!res.ok) {
    const message =
      (data as { error?: string } | null)?.error ?? `the studio answered ${res.status}`;
    throw new ApiFailure(res.status, message);
  }
  return data as T;
}

export const get = <T>(path: string) => request<T>("GET", path);
export const post = <T>(path: string, body: unknown) => request<T>("POST", path, body);

export interface StudioInfo {
  simulated: boolean;
  game: string;
  /** The reader's own name from the host file's [me] name, or null
   * when none is set — the name ask's read (shell/me.ts, issue #577). */
  me: string | null;
  /** The destinations a switched-off project use owns (issue #1780):
   * the shell leaves them out of its map. Absent on an older serve. */
  hidden_destinations?: string[];
}

export interface ComfyStatus {
  state: string; // "idle" | "working" | "down" | ... (the backend's word)
  doing?: string | null;
  doing_since?: number | null;
  waiting?: number;
  watcher?: WatcherStatus | null;
}

export interface WatcherStatus {
  kind: string; // "running" | "reviewing" | "waiting" | "live" (no activity recorded)
  label?: string | null; // the case the watcher is on, in words
  short_label?: string | null; // the same name without its "(studio action…)" suffix — the ticker's form (issue #1042)
  since?: string | null; // ISO time the named work began (the watch's own record)
  reason?: string | null; // a waiting watch's blocker, in the watch's own plain words (issue #1039)
}

export interface JobRow {
  id: string;
  cmd: string;
  status: string; // queued | running | done | failed | ... (core/jobs STATUSES)
  pct: number;
  created: number;
  finished?: number | null;
  /** When the page last looked at this job, epoch seconds
   * (issue #1903): the header's finished dot counts a finished
   * job until a seen stamp stands at or after its finish. */
  seen?: number | null;
}

export const fetchInfo = () => get<StudioInfo>("/info");
export const fetchComfy = async (): Promise<ComfyStatus> =>
  (await get<{ comfy: ComfyStatus }>("/comfy")).comfy;
export const fetchJobs = async (): Promise<JobRow[]> =>
  (await get<{ jobs: JobRow[] }>("/jobs")).jobs;
export const login = (pin: string) => post<{ ok: boolean }>("/login", { pin });

/** The ticker's words (design §5.2): one form per state, the words are
 * the ticker — the dot only colours them. The words name what the
 * studio is doing, in the order work outranks quiet: the studio's own
 * running job, then the smoke watcher's present work (issue #888 —
 * the watcher reviews off-server, so a queue-only read called the
 * studio idle through every watcher pass), then the server's queue.
 * Work that is verifiably happening is named before the server's
 * down word; the popout still reports the server's own state. */
export function comfyWords(c: ComfyStatus): string {
  if (c.doing) return `Working · ${c.doing}`;
  const w = c.watcher;
  // The watcher's work is worded with the short label (issue
  // #1042): the full label's "(studio action, boss / model)" suffix
  // is the system's own-case/territory distinguisher, and at ticker
  // width it cost the name itself — the words truncated to
  // "Running · Mak…" under the standing shed order. The popover
  // carries the full label, where there is room for it.
  // The watcher's review pass is worded judging, not reviewing
  // (issue #1052): "Reviewing · N to go" is the person's own queue
  // banner on the Smoke page (issue #698, ruled), and the one verb
  // was carrying two actors on one screen. The payload kind stays
  // "reviewing"; only the display word changes — the same word the
  // Smoke surface's watcher line and row markers use.
  // The watcher's forms name the job (issue #1066): the watcher
  // IS the Smoke job, and the indicator a person reads at the top
  // of the page should say so at a glance — "Smoke judging ·
  // <case>", not a bare verb whose owner has to be guessed. The
  // verb itself is unchanged (judging, per issue #1052).
  if (w?.kind === "reviewing") return `Smoke judging · ${w.short_label ?? w.label ?? "a case"}`;
  if (w?.kind === "running") return `Smoke running · ${w.short_label ?? w.label ?? "a case"}`;
  if (w?.kind === "live") return "Smoke watching";
  if (c.state === "down") return "Not connected";
  if (c.state === "working") return "Working";
  if (c.waiting) return `${c.waiting} waiting`;
  return "Idle";
}

/** The watch has been waiting past the Smoke page's own warning
 * threshold — six hours, the STUCK_MS the Smoke surface warns by —
 * with the waiting's start on the wire (issue #1036). The header
 * may not colour that state idle-green: on the Smoke page the same
 * facts stand in the warning colour, and the two readings sit a
 * screen apart. A waiting whose start the record does not carry
 * cannot be aged and does not trip this. */
export const WATCH_STUCK_MS = 6 * 3600 * 1000;

export function watcherStalled(c: ComfyStatus, nowMs: number): boolean {
  const w = c.watcher;
  if (!w || w.kind !== "waiting" || !w.since) return false;
  const since = Date.parse(w.since);
  return !Number.isNaN(since) && nowMs - since > WATCH_STUCK_MS;
}

/** Whether the read names work in progress — the studio's own job,
 * the watcher's, or a prompt running on the server — so the header's
 * dot never colours "idle" over work the words are naming. */
export function comfyWorking(c: ComfyStatus): boolean {
  return Boolean(
    c.doing ||
      c.state === "working" ||
      (c.watcher && c.watcher.kind !== "waiting"),
  );
}

export function ageWords(atMs: number, nowMs: number): string {
  const mins = Math.max(1, Math.round((nowMs - atMs) / 60000));
  return mins < 60 ? `${mins} min ago` : `${Math.round(mins / 60)} h ago`;
}
