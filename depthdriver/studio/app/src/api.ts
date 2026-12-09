// The studio API, read through the same contract the old pages use:
// JSON in and out under /api/studio/*, and a 401 carrying pin_required
// means the PIN gate owns the screen (the old tree's "dd-pin" event,
// here a thrown PinRequired the shell catches at its root). Data that
// is not live is fetched through TanStack Query (SPA design §2.5);
// nothing in the app polls on its own timers outside the chrome's
// documented reads, and no component opens its own socket — the live
// store lands with the Jobs step.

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

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/studio${path}`, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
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
}

export interface ComfyStatus {
  state: string; // "idle" | "working" | "down" | ... (the backend's word)
  doing?: string | null;
  doing_since?: number | null;
  waiting?: number;
}

export interface JobRow {
  id: string;
  cmd: string;
  status: string; // queued | running | done | failed | ... (core/jobs STATUSES)
  pct: number;
  created: number;
  finished?: number | null;
}

export const fetchInfo = () => get<StudioInfo>("/info");
export const fetchComfy = async (): Promise<ComfyStatus> =>
  (await get<{ comfy: ComfyStatus }>("/comfy")).comfy;
export const fetchJobs = async (): Promise<JobRow[]> =>
  (await get<{ jobs: JobRow[] }>("/jobs")).jobs;
export const login = (pin: string) => post<{ ok: boolean }>("/login", { pin });

/** The ticker's words (design §5.2): one form per state, the words are
 * the ticker — the dot only colours them. Mirrors the old tree's
 * comfyWords, including "Working" naming the studio's own running job
 * whenever the read carries it. */
export function comfyWords(c: ComfyStatus): string {
  if (c.state === "down") return "Not connected";
  if (c.doing) return `Working · ${c.doing}`;
  if (c.state === "working") return "Working";
  if (c.waiting) return `${c.waiting} waiting`;
  return "Idle";
}

export function ageWords(atMs: number, nowMs: number): string {
  const mins = Math.max(1, Math.round((nowMs - atMs) / 60000));
  return mins < 60 ? `${mins} min ago` : `${Math.round(mins / 60)} h ago`;
}
