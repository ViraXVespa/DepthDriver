// Jobs — "what is the machine doing for me?" (rebuild design
// §7.13; issues #759, #2477). A menu destination. Job rows carry
// the canonical badge (§§3–4) and what is running in the action's
// own words, with stage words while running; identity is never
// compressed away — two jobs are two rows with two names.
//
// Live push, never polling: both the list and the job screen open
// the /api/studio/live websocket (the channel fastapi_server.py's
// _LiveFeed serves and the legacy jobs.js consumed) and let its
// messages invalidate the TanStack Query reads — a "jobs" message
// reconciles the list, a "job" message reconciles that job's view.
// A dropped socket is retried on a slow beat; there are no polling
// timers anywhere in this surface.
//
// The job screen hands its pictures over to judgement (§7.13):
// each picture stands with its state and the buttons that judge it
// through the picture screen's own endpoint (POST
// /subjects/{id}/stills), and when none are left unjudged the
// handover says "Done" — once. "Did that work?" is asked once,
// here, after the last picture of the run is judged (at once for a
// run that made no pictures); its answers feed the same mark the
// Build list reads. Actions are ordered by likely intent: back to
// the work (primary), Run again (secondary), Cancel (danger-quiet —
// quiet until armed).

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { ApiFailure } from "../api";
import { useToast } from "../shell/toast";
import {
  JOB_STATE, actionLabel, answerWorked, badgeClasses, cancelJob, fetchJob,
  fetchJobsFull, fetchStudioInfo, fetchSubjects, fileUrl, humanKey, isJobActive,
  isUnseenFinished, markJobSeen, openLiveSocket, setStillState, startJob, whenWords,
  type JobCheck, type JobFull, type JobPicture, type JobStatus,
} from "./home-jobs-api";

const CARD = "rounded-card border border-line bg-panel p-4 shadow-card";
const PRIMARY =
  "flex min-h-[var(--tap)] cursor-pointer items-center justify-center rounded-ctl " +
  "bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-primary-foreground no-underline";
const SECONDARY =
  "flex min-h-[var(--tap)] cursor-pointer items-center justify-center rounded-ctl " +
  "border border-line bg-panel-2 px-4 font-semibold text-ink no-underline";
const ROW =
  "flex min-h-[var(--tap)] items-center gap-3 rounded-ctl px-2 py-2 text-ink no-underline hover:bg-panel-2";

// The current studio's addresses for pages this step does not own.
const subjectHref = (id: string) => `/app/subject/${id}`;
const stepHref = (id: string, step: string) => `/app/subject/${id}/step/${step}`;
const picHref = (id: string, step: string | null, path: string) =>
  step
    ? `/app/picture?subject=${encodeURIComponent(id)}&step=${encodeURIComponent(step)}&path=${encodeURIComponent(path)}`
    : `/app/picture?subject=${encodeURIComponent(id)}&path=${encodeURIComponent(path)}`;

/** The live channel, shared by the list and the job screen: any
 * job message invalidates the reads it touches, so the surfaces
 * reconcile from the same payloads the polling reads return. */
function useLiveJobs() {
  const queryClient = useQueryClient();
  useEffect(() => {
    let closed = false;
    let ws: WebSocket | null = null;
    let retry: number | undefined;
    const connect = () => {
      if (closed) return;
      ws = openLiveSocket((msg) => {
        if (msg.type === "snapshot" || msg.type === "jobs") {
          void queryClient.invalidateQueries({ queryKey: ["jobs"] });
        } else if (msg.type === "job") {
          void queryClient.invalidateQueries({ queryKey: ["jobs"] });
          void queryClient.invalidateQueries({ queryKey: ["job", msg.job.id] });
        }
      });
      if (ws) {
        ws.onclose = () => {
          if (!closed) retry = window.setTimeout(connect, 5000);
        };
      }
    };
    connect();
    return () => {
      closed = true;
      window.clearTimeout(retry);
      ws?.close();
    };
  }, [queryClient]);
}

function JobBadge({ status }: { status: JobStatus }) {
  const s = JOB_STATE[status] ?? { word: "Unknown", tone: "unknown" as const };
  return <span className={badgeClasses(s.tone, status === "queued")}>{s.word}</span>;
}

/** A picture's judgement state, in the canonical words (§4):
 * pending is "Needs your OK"; hidden is the picture screen's own
 * word for a picture the owner put away. */
function PictureBadge({ state }: { state: string }) {
  if (state === "approved") return <span className={badgeClasses("ok")}>Approved</span>;
  if (state === "rejected") return <span className={badgeClasses("fail")}>Rejected</span>;
  if (state === "hidden") return <span className={badgeClasses("unknown")}>Hidden</span>;
  return <span className={badgeClasses("warn")}>Needs your OK</span>;
}

function useSubjectNames() {
  const subjectsQuery = useQuery({ queryKey: ["subjects"], queryFn: fetchSubjects, retry: false });
  const subjects = subjectsQuery.data ?? [];
  return (id: string | null): string | null =>
    id ? (subjects.find((s) => s.id === id)?.name ?? humanKey(id)) : null;
}

// ---- the list ---------------------------------------------------------------------

function JobRowItem({ job, subjectName }: { job: JobFull; subjectName: string | null }) {
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchStudioInfo, retry: false });
  const active = isJobActive(job);
  const line = [
    subjectName,
    whenWords(job.created),
    active && job.stage ? job.stage : null,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <Link to="/jobs/$jobId" params={{ jobId: job.id }} className={ROW}>
      <span className="min-w-0 grow">
        <span className="t-body block font-semibold">{actionLabel(infoQuery.data, job.cmd)}</span>
        {line ? <span className="t-small block text-ink-2">{line}</span> : null}
      </span>
      {active ? <span className="t-small flex-none">{Math.round(job.pct)}%</span> : null}
      <JobBadge status={job.status} />
    </Link>
  );
}

export function Jobs() {
  useLiveJobs();
  const queryClient = useQueryClient();
  const subjectNameOf = useSubjectNames();
  const jobsQuery = useQuery({ queryKey: ["jobs"], queryFn: fetchJobsFull });
  const jobs = jobsQuery.data ?? [];

  // Looking is the acknowledgement (issue #1903): the list renders
  // every finished job's outcome badge, so the finished jobs it
  // renders are marked seen on the server's records — the header's
  // dot derives from those stamps and survives reloads, instead
  // of living in one tab's memory. A failed mark is unremembered
  // here, so a later render tries again.
  const markedRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    for (const j of jobs) {
      if (!isUnseenFinished(j) || markedRef.current.has(j.id)) continue;
      markedRef.current.add(j.id);
      markJobSeen(j.id)
        .then(() => void queryClient.invalidateQueries({ queryKey: ["jobs"] }))
        .catch(() => markedRef.current.delete(j.id));
    }
  }, [jobs, queryClient]);

  if (jobsQuery.isError) {
    return (
      <div className={CARD}>
        <p className="t-title">Jobs would not load.</p>
        <p className="mt-2 text-ink-2">
          The studio did not answer with the work it is doing. Nothing is lost — try again.
        </p>
        <button type="button" className={`${SECONDARY} mt-4`} onClick={() => void jobsQuery.refetch()}>
          Try again
        </button>
      </div>
    );
  }

  return (
    <div className="flex flex-col">
      {jobsQuery.isLoading ? (
        <p className="text-ink-2">Loading…</p>
      ) : jobs.length ? (
        jobs.map((j) => <JobRowItem key={j.id} job={j} subjectName={subjectNameOf(j.subject)} />)
      ) : (
        <p className="t-body text-ink-2">Nothing has run yet.</p>
      )}
    </div>
  );
}

// ---- the job screen -----------------------------------------------------------------

const kindOf = (path: string): "mesh" | "sound" | "video" | "still" =>
  /\.glb$/i.test(path)
    ? "mesh"
    : /\.(wav|flac|ogg|mp3)$/i.test(path)
      ? "sound"
      : /\.(mp4|webm|mov)$/i.test(path)
        ? "video"
        : "still";

/** A check's words: the label the backend attached from the project's
 * own checklist, else the picture's clause text for it, else its
 * own note text — a raw check id never reaches the screen. */
function checkWords(c: JobCheck, clauses: Record<string, { text?: string }>): string {
  return (
    c.label ||
    (c.id ? clauses[c.id]?.text : undefined) ||
    c.text ||
    c.note ||
    c.why ||
    c.check ||
    humanKey(c.id || "a check")
  );
}

function PictureCard({
  pic, subjectId, step, onJudge, busy,
}: {
  pic: JobPicture;
  subjectId: string | null;
  step: string | null;
  onJudge: (path: string, state: "approved" | "rejected" | "pending") => void;
  busy: boolean;
}) {
  return (
    <div className="flex flex-col gap-2 rounded-ctl border border-line bg-panel-2 p-2">
      {subjectId ? (
        <a href={picHref(subjectId, step, pic.path)} className="block">
          <img
            src={fileUrl(pic.path, pic.mtime)}
            alt="Picture from this run"
            loading="lazy"
            className="h-28 w-full rounded-ctl object-cover"
          />
        </a>
      ) : (
        <img
          src={fileUrl(pic.path, pic.mtime)}
          alt="Picture from this run"
          loading="lazy"
          className="h-28 w-full rounded-ctl object-cover"
        />
      )}
      <div className="flex items-center justify-between gap-2">
        <span className="t-small text-ink-2">{whenWords(pic.mtime)}</span>
        <PictureBadge state={pic.state} />
      </div>
      {pic.checks.length ? (
        <ul className="flex flex-col gap-1">
          {pic.checks.map((c, i) => {
            const failed = c.pass === false || c.ok === false;
            const passed = c.pass === true || c.ok === true;
            return (
              <li key={i} className="t-small flex items-baseline justify-between gap-2">
                <span>{checkWords(c, pic.clauses)}</span>
                {failed ? (
                  <span className="font-semibold text-fail">Failed</span>
                ) : passed ? (
                  <span className="font-semibold text-ok">Passed</span>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
      {pic.notProven.length ? (
        <p className="t-small text-ink-2">Not proven: {pic.notProven.join(", ")}</p>
      ) : null}
      {subjectId && pic.state === "pending" ? (
        <div className="flex gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => onJudge(pic.path, "approved")}
            className="flex min-h-[var(--tap)] flex-1 cursor-pointer items-center justify-center rounded-ctl bg-ok/15 px-3 font-semibold text-ok disabled:opacity-50"
          >
            Approve
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => onJudge(pic.path, "rejected")}
            className="flex min-h-[var(--tap)] flex-1 cursor-pointer items-center justify-center rounded-ctl bg-fail/15 px-3 font-semibold text-fail disabled:opacity-50"
          >
            Reject
          </button>
        </div>
      ) : null}
      {subjectId && (pic.state === "approved" || pic.state === "rejected") ? (
        <button
          type="button"
          disabled={busy}
          onClick={() => onJudge(pic.path, "pending")}
          className="flex min-h-[var(--tap)] cursor-pointer items-center justify-center rounded-ctl px-3 font-semibold text-ink-2 disabled:opacity-50"
        >
          Undo
        </button>
      ) : null}
    </div>
  );
}

export function JobDetail({ jobId }: { jobId: string }) {
  useLiveJobs();
  const { show } = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const subjectNameOf = useSubjectNames();
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchStudioInfo, retry: false });
  const info = infoQuery.data;
  const jobQuery = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => fetchJob(jobId),
    retry: false,
  });
  const job = jobQuery.data;

  const [armed, setArmed] = useState(false);
  const armTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(armTimer.current), []);
  const [note, setNote] = useState("");
  const [markModel, setMarkModel] = useState(true);

  const refreshJob = async () => {
    await queryClient.invalidateQueries({ queryKey: ["job", jobId] });
    await queryClient.invalidateQueries({ queryKey: ["jobs"] });
  };

  // Opening a finished job's screen is looking at it (issue
  // #1903): mark it seen on the server's record, as the list does
  // for the jobs it renders.
  const markedRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    if (!job || !isUnseenFinished(job) || markedRef.current.has(job.id)) return;
    markedRef.current.add(job.id);
    markJobSeen(job.id)
      .then(() => void refreshJob())
      .catch(() => markedRef.current.delete(job.id));
  }, [job]);

  const judge = useMutation({
    mutationFn: (v: { path: string; state: "approved" | "rejected" | "pending" }) => {
      if (!job?.subject) throw new Error("this run has no subject to judge its pictures on");
      return setStillState(job.subject, { path: v.path, state: v.state });
    },
    onSuccess: (_data, v) => {
      show(
        v.state === "approved" ? "Approved" : v.state === "rejected" ? "Rejected" : "Undone",
      );
      void refreshJob();
    },
    onError: (err) => {
      show(err instanceof ApiFailure ? err.message : "That did not work. Try again.", "failed");
    },
  });

  const worked = useMutation({
    mutationFn: (state: "working" | "broken") => {
      if (!job) throw new Error("the job is not loaded");
      const setup = job.ask_about.workflow ? info?.registry?.setups[job.ask_about.workflow] : undefined;
      return answerWorked(job.id, {
        state,
        note: note.trim() || null,
        ...(setup && !markModel ? { marks: ["action"] as Array<"action" | "workflow"> } : {}),
      });
    },
    onSuccess: (_data, state) => {
      show(
        state === "working"
          ? "Marked working"
          : "Marked broken. It is at the top of the Build list.",
        state === "working" ? "done" : "attention",
      );
      void refreshJob();
    },
    onError: (err) => {
      show(err instanceof ApiFailure ? err.message : "That did not work. Try again.", "failed");
    },
  });

  const answer = (state: "working" | "broken") => {
    if (state === "broken" && !note.trim()) {
      show("Say what went wrong first.", "attention");
      return;
    }
    worked.mutate(state);
  };

  const cancel = useMutation({
    mutationFn: () => cancelJob(jobId),
    onSuccess: () => {
      setArmed(false);
      show("Cancel requested");
      void refreshJob();
    },
    onError: (err) => {
      show(err instanceof ApiFailure ? err.message : "That did not work. Try again.", "failed");
    },
  });

  const armOrCancel = () => {
    if (!armed) {
      setArmed(true);
      armTimer.current = window.setTimeout(() => setArmed(false), 3000);
      return;
    }
    window.clearTimeout(armTimer.current);
    cancel.mutate();
  };

  const runAgain = useMutation({
    mutationFn: () => {
      if (!job) throw new Error("the job is not loaded");
      return startJob({
        cmd: job.cmd,
        subject: job.subject,
        step: job.step,
        args: job.args || {},
      });
    },
    onSuccess: (created) => {
      void navigate({ to: "/jobs/$jobId", params: { jobId: created.id } });
    },
    onError: (err) => {
      show(err instanceof ApiFailure ? err.message : "That did not work. Try again.", "failed");
    },
  });

  if (jobQuery.isLoading) return <p className="text-ink-2">Loading…</p>;
  if (jobQuery.isError || !job) {
    return (
      <div className={CARD}>
        <p className="t-title">This work is no longer listed.</p>
        <Link to="/jobs" className={`${SECONDARY} mt-4`}>
          Back to Jobs
        </Link>
      </div>
    );
  }

  const active = isJobActive(job);
  const subjectName = subjectNameOf(job.subject);
  const result = job.result;
  const added = (result?.added ?? []).map((a) => ({ ...a, kind: kindOf(a.path) }));
  const sounds = added.filter((a) => a.kind === "sound");
  const videos = added.filter((a) => a.kind === "video");
  const meshes = added.filter((a) => a.kind === "mesh");
  const failedChecks = (result?.checks ?? []).filter((c) => c.pass === false || c.ok === false);
  const pics = job.pictures ?? [];
  const unjudged = pics.filter((p) => p.state === "pending").length;
  const setup = job.ask_about.workflow ? info?.registry?.setups[job.ask_about.workflow] : undefined;
  const logLines = (job.events ?? [])
    .filter((e) => e.kind === "log" || e.kind === "stage")
    .map((e) => (e.kind === "stage" ? `== ${e.msg}` : e.msg))
    .join("\n");
  const canRunAgain =
    !active && job.subject && job.step && job.cmd !== "export" &&
    !!info && job.cmd in info.commands;

  return (
    <div className="flex flex-col gap-4">
      <section className={CARD}>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="t-title">{actionLabel(info, job.cmd)}</h2>
            <p className="mt-1 t-small text-ink-2">
              {[subjectName, whenWords(job.created)].filter(Boolean).join(" · ")}
            </p>
          </div>
          <JobBadge status={job.status} />
        </div>
        {active ? (
          <div className="mt-3">
            <p className="t-body">{job.stage || "Waiting"}</p>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-line">
              <div
                className="h-full bg-run transition-[width] duration-[var(--dur-bar)]"
                style={{ width: `${Math.max(0, Math.min(100, job.pct))}%` }}
              />
            </div>
            <p className="mt-1 t-small text-ink-2">{Math.round(job.pct)}%</p>
          </div>
        ) : null}
        {job.error ? (
          <p role="alert" className="mt-3 t-small rounded-ctl bg-fail/15 px-3 py-2 text-fail">
            {job.error}
          </p>
        ) : null}
      </section>

      {!active && result ? (
        <section className={CARD}>
          <h3 className="t-title">{job.status === "done" ? "Finished" : "It did not pass"}</h3>
          {result.adjusted ? (
            <p className="mt-2 t-small text-ink-2">Used your adjusted settings.</p>
          ) : null}
          {failedChecks.length ? (
            <ul className="mt-2 flex list-disc flex-col gap-1 pl-5">
              {failedChecks.map((c, i) => (
                <li key={i} className="t-small">{checkWords(c, {})}</li>
              ))}
            </ul>
          ) : null}
          {pics.length && job.subject ? (
            <p className="mt-2 t-body">
              {unjudged
                ? `${unjudged} of ${pics.length} picture${pics.length === 1 ? "" : "s"} waiting for your verdict.`
                : "Done — every picture from this run has your verdict."}
            </p>
          ) : null}
          {pics.length || meshes.length ? (
            <div className="mt-3 grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
              {pics.map((p) => (
                <PictureCard
                  key={p.path}
                  pic={p}
                  subjectId={job.subject}
                  step={job.step}
                  busy={judge.isPending}
                  onJudge={(path, state) => judge.mutate({ path, state })}
                />
              ))}
              {meshes.map((a) => (
                <div
                  key={a.path}
                  className="flex flex-col gap-2 rounded-ctl border border-line bg-panel-2 p-2"
                >
                  <span className="flex h-28 w-full items-center justify-center rounded-ctl bg-panel t-title text-ink-2">
                    3D
                  </span>
                  <span className="t-small text-ink-2">A model this run made</span>
                  {job.subject ? (
                    <a href={picHref(job.subject, job.step, a.path)} className={SECONDARY}>
                      Open to judge it
                    </a>
                  ) : null}
                </div>
              ))}
            </div>
          ) : null}
          {sounds.map((a) => (
            <div key={a.path} className="mt-3">
              <audio controls src={fileUrl(a.path)} className="w-full" />
              {job.subject ? (
                <a href={picHref(job.subject, job.step, a.path)} className={`${SECONDARY} mt-2 w-full`}>
                  Open to approve or reject
                </a>
              ) : null}
            </div>
          ))}
          {videos.map((a) => (
            <div key={a.path} className="mt-3">
              <video controls src={fileUrl(a.path)} className="w-full" />
              {job.subject ? (
                <a href={picHref(job.subject, job.step, a.path)} className={`${SECONDARY} mt-2 w-full`}>
                  Open the film
                </a>
              ) : null}
            </div>
          ))}
        </section>
      ) : null}

      {!active && job.ask && !unjudged ? (
        <section className={CARD}>
          <h3 className="t-title">Did that work?</h3>
          <p className="mt-2 t-small text-ink-2">
            Your answer goes on the Build list, so whoever sets things up knows what to fix first.
          </p>
          {setup ? (
            <p className="mt-2 t-small">
              It used: <b>{setup.label}</b>
            </p>
          ) : null}
          {setup ? (
            <label className="mt-3 flex min-h-[var(--tap)] cursor-pointer items-center gap-3">
              <input
                type="checkbox"
                checked={markModel}
                onChange={(e) => setMarkModel(e.target.checked)}
                className="h-5 w-5 flex-none"
              />
              <span>
                <b>Mark the model too</b>
                <span className="t-small block text-ink-2">
                  On: your answer marks this step's action and the model setup it used.
                  Off: only the action is marked.
                </span>
              </span>
            </label>
          ) : null}
          <label className="mt-3 flex flex-col gap-2">
            <span className="t-small text-ink-2">Notes</span>
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={3}
              placeholder="What happened? (optional)"
              className="w-full rounded-ctl border border-line bg-panel-2 px-3 py-2 text-ink"
            />
          </label>
          <div className="mt-3 flex gap-2">
            <button
              type="button"
              disabled={worked.isPending}
              onClick={() => answer("working")}
              className="flex min-h-[var(--tap)] flex-1 cursor-pointer items-center justify-center rounded-ctl bg-ok/15 px-4 font-semibold text-ok disabled:opacity-50"
            >
              It worked
            </button>
            <button
              type="button"
              disabled={worked.isPending}
              onClick={() => answer("broken")}
              className="flex min-h-[var(--tap)] flex-1 cursor-pointer items-center justify-center rounded-ctl bg-fail/15 px-4 font-semibold text-fail disabled:opacity-50"
            >
              It's broken
            </button>
          </div>
        </section>
      ) : null}

      {job.answer && job.answer.state !== "skip" ? (
        <section className={CARD}>
          <div className="flex items-center justify-between gap-3">
            <h3 className="t-title">You said</h3>
            <span className={badgeClasses(job.answer.state === "working" ? "ok" : "fail")}>
              {job.answer.state === "working" ? "Working" : "Broken"}
            </span>
          </div>
          {job.answer.note ? <p className="mt-2 t-small">{job.answer.note}</p> : null}
        </section>
      ) : null}

      <div className="flex flex-col gap-2">
        {job.subject && job.step ? (
          <a href={stepHref(job.subject, job.step)} className={`${PRIMARY} w-full`}>
            Back to the step
          </a>
        ) : job.subject ? (
          <a href={subjectHref(job.subject)} className={`${PRIMARY} w-full`}>
            Back to the subject
          </a>
        ) : (
          <Link to="/jobs" className={`${PRIMARY} w-full`}>
            Back to Jobs
          </Link>
        )}
        {canRunAgain ? (
          <button
            type="button"
            disabled={runAgain.isPending}
            onClick={() => runAgain.mutate()}
            className={`${SECONDARY} w-full disabled:opacity-50`}
          >
            Run again
          </button>
        ) : null}
        {active ? (
          <button
            type="button"
            disabled={cancel.isPending}
            onClick={armOrCancel}
            className={
              armed
                ? "flex min-h-[var(--tap)] w-full cursor-pointer items-center justify-center rounded-ctl bg-fail px-4 font-semibold text-primary-foreground disabled:opacity-50"
                : "flex min-h-[var(--tap)] w-full cursor-pointer items-center justify-center rounded-ctl px-4 font-semibold text-fail disabled:opacity-50"
            }
          >
            {armed ? "Tap again to cancel" : "Cancel"}
          </button>
        ) : null}
      </div>

      <details className={CARD}>
        <summary className="flex min-h-[var(--tap)] cursor-pointer items-center t-body font-semibold">
          Details — {(job.events ?? []).length} log lines
        </summary>
        {logLines ? (
          <pre className="t-small mt-2 overflow-x-auto whitespace-pre-wrap text-ink-2">{logLines}</pre>
        ) : (
          <p className="t-small mt-2 text-ink-2">Nothing in the log yet.</p>
        )}
      </details>

      <p className="t-small text-ink-2">
        This runs on the PC. You can leave or reload; it keeps going.
      </p>
    </div>
  );
}
