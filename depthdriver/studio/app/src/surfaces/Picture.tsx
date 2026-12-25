// The picture screen — the judging queue (design §7.5, DD #762).
//
// Route: "/picture", search params { subject, step, job } — the
// params name the queue's source: a subject (optionally one step of
// it), or one job's pictures. The screen is a queue, not a gallery:
// it opens at the first waiting picture, the picture stands large
// and immediate with its identity on it, its provenance reads in
// plain words on one line (deeper detail expands from that line,
// rendered as words — never a path, never a raw record), and one
// thumb row — Approve / Reject / Regenerate — moves the queue to
// the next picture. The side is the pipeline's claim, stated on the
// picture; correction lives behind "Wrong side?". Nothing floats
// over a picture. When the queue empties it says "Done", once.
//
// The substance is the legacy picture screen's (web/js/
// views_picture.js) re-expressed against the same backend: the
// verdict post (POST /subjects/{id}/stills), the side-correction
// post riding the verdict, the recorded-args regenerate, and "The
// checker missed this" filing its checker-miss report. The session's
// queue — its order and the verdicts given on the way — survives
// re-renders the way the legacy queue map did; a reload simply
// re-reads what still waits.

import { useMemo, useRef, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearch } from "@tanstack/react-router";
import { ageWords, PinRequired } from "../api";
import { useToast } from "../shell/toast";
import {
  fetchJob, fetchJudgeInfo, fetchSubject, fileFeedback, fileUrl, postStillState, startJob,
  type CheckRow, type JudgeInfo, type StillRow, type StillView, type SubjectPayload,
} from "./judge-api";

// ---------------------------------------------------------------------------
// Plain words

const VIEW_WORD: Record<string, string> = { front: "Front", side: "Side", back: "Back", other: "Other" };
const MAP_WORD: Record<string, string> = {
  height: "Height map", roughness: "Roughness map", emissive: "Emissive map", lit: "Lit preview",
};
const VIEW_ORDER: StillView[] = ["front", "side", "back", "other"];

/** A stored id as plain words (the legacy `human`): the type label
 * when the project names one, else the id with its separators spaced. */
function human(info: JudgeInfo | undefined, s: string): string {
  return info?.type_meta[s]?.label ?? s.replace(/[-_]+/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

/** What a picture is, in one word or two (the legacy picKindWord). */
function picKindWord(pic: StillRow, info: JudgeInfo | undefined): string {
  if (pic.kind === "mesh") return "3D model";
  if (pic.kind === "sound") return "Sound";
  if (pic.kind === "video") return "Video";
  if (pic.clip) return human(info, pic.clip);
  if (pic.panel) return pic.layer ? `${pic.panel} · ${pic.layer}` : pic.panel;
  if (pic.view_for) return human(info, pic.view_for);
  if (pic.map) return MAP_WORD[pic.map] ?? pic.map;
  if (pic.view) return VIEW_WORD[pic.view] ?? pic.view;
  if (pic.kind === "clip") return "Animation";
  return "Picture";
}

/** "just now" inside the first stretch, then the shell's age words.
 * mtime rides the payload as float seconds. */
function madeWords(mtimeSeconds: number, nowMs: number): string {
  const atMs = mtimeSeconds * 1000;
  if (nowMs - atMs < 90_000) return "just now";
  return ageWords(atMs, nowMs);
}

function checkFailed(c: CheckRow): boolean {
  return c.pass === false || c.ok === false || c.result === "fail";
}

/** A check's trait in plain words (the legacy checkTrait): the
 * project's clause text for a prompt-clause check, else its label. */
function checkTrait(c: CheckRow, clauses: Record<string, { text?: string }>): { value: string; label: string } {
  const id = c.id || c.check || "";
  const clause = clauses[id];
  return { value: clause ? (clause.text ?? id) : id, label: c.label || (clause ? (clause.text ?? id) : (c.text || id || "a check")) };
}

// ---------------------------------------------------------------------------
// Small pieces

const btnBase =
  "flex min-h-[var(--tap)] cursor-pointer items-center justify-center rounded-ctl px-4 font-semibold disabled:cursor-default disabled:opacity-50";

function Sheet({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center sm:items-center" role="dialog" aria-modal="true" aria-label={title}>
      <button type="button" aria-label="Close" className="absolute inset-0 cursor-pointer border-0 bg-black/60" onClick={onClose} />
      <div className="relative max-h-[88vh] w-full max-w-[520px] overflow-y-auto rounded-sheet bg-panel p-4 shadow-sheet">
        <p className="t-title my-1">{title}</p>
        {children}
      </div>
    </div>
  );
}

/** The provenance line (§7.5): who made it, with which model, with
 * which words, when — one line on the surface, segments a picture
 * cannot support left out. No state of it renders a path or a raw
 * record. */
function provenanceLine(pic: StillRow, data: SubjectPayload, info: JudgeInfo | undefined): string {
  const parts: string[] = [pic.cmd ? `Made by ${info?.action_labels[pic.cmd] ?? pic.cmd}` : "Brought in"];
  if (pic.cmd && info) {
    const setupId = info.registry.actions[pic.cmd]?.setup;
    const models = setupId ? info.registry.setups[setupId]?.models : undefined;
    if (models) parts.push(models);
  }
  const spec = pic.cmd ? info?.commands[pic.cmd] : undefined;
  if (spec?.prompt) {
    const ov = (data.overrides || {})[pic.step ?? ""] || {};
    parts.push(
      pic.words === "run"
        ? "words: adjusted for this run"
        : ov.prompt || ov.negative
          ? "words: adjusted for this step"
          : "words: the step's standard words",
    );
  }
  parts.push(`made ${madeWords(pic.mtime, Date.now())}`);
  return parts.join(" · ");
}

// ---------------------------------------------------------------------------
// The checker-miss sheet ("The checker missed this")

const NOT_LISTED = "not listed";

function CheckerMissSheet({
  sid, stepId, pic, checks, clauses, onClose,
}: {
  sid: string;
  stepId: string;
  pic: StillRow;
  checks: CheckRow[];
  clauses: Record<string, { text?: string }>;
  onClose: () => void;
}) {
  const { show } = useToast();
  const [trait, setTrait] = useState("");
  const [said, setSaid] = useState("");
  const [words, setWords] = useState("");
  const [layer, setLayer] = useState("");
  const [fix, setFix] = useState("");
  const [reverified, setReverified] = useState(false);
  const [saved, setSaved] = useState(false);

  const traits = useMemo(() => {
    const seen = new Set<string>();
    const out: { value: string; label: string; said: string }[] = [];
    for (const c of checks) {
      const t = checkTrait(c, clauses);
      if (!t.value || seen.has(t.value)) continue;
      seen.add(t.value);
      const passed = !checkFailed(c);
      const reason = c.reason || c.note || c.why || "";
      out.push({ value: t.value, label: t.label, said: `${passed ? "passed" : "failed"}${reason ? `: ${reason}` : ""}` });
    }
    return out;
  }, [checks, clauses]);

  const send = useMutation({
    mutationFn: () =>
      fileFeedback({
        kind: "checker-miss",
        trait,
        checker_said: said || undefined,
        layer: layer.trim() || undefined,
        fix: fix.trim() || undefined,
        reverified: reverified ? true : undefined,
        words: words.trim(),
        location: { route: `/s/${sid}/step/${stepId}`, subject_id: sid, step_id: stepId, image: pic.path },
      }),
    onSuccess: () => {
      setSaved(true);
      show("Thanks — the miss is counted", "done");
    },
    onError: (e) => show(e instanceof Error ? e.message : "That didn't go through.", "failed"),
  });

  if (saved) {
    return (
      <Sheet title="Miss flagged" onClose={onClose}>
        <p className="text-ink-2">
          It is in the project under Feedback, counted with the other misses for that trait. It changes no mark.
        </p>
        <div className="mt-3 flex flex-col gap-2">
          <Link to="/feedback" className={`${btnBase} bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] text-primary-foreground no-underline`} onClick={onClose}>
            See your reports
          </Link>
          <button type="button" className={`${btnBase} border border-line bg-panel-2 text-ink`} onClick={onClose}>
            Close
          </button>
        </div>
      </Sheet>
    );
  }

  return (
    <Sheet title="The checker missed this" onClose={onClose}>
      <p className="t-small text-ink-2">Which trait did the checker get wrong?</p>
      <div className="mt-2 flex flex-col gap-2">
        {traits.map((t) => (
          <button
            key={t.value}
            type="button"
            aria-pressed={trait === t.value}
            className={`${btnBase} justify-start text-left ${trait === t.value ? "bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] text-primary-foreground" : "border border-line bg-panel-2 text-ink"}`}
            onClick={() => { setTrait(t.value); setSaid(t.said); }}
          >
            <span><b>{t.label}</b>{` — checker ${t.said}`}</span>
          </button>
        ))}
        <button
          type="button"
          aria-pressed={trait === NOT_LISTED}
          className={`${btnBase} justify-start text-left ${trait === NOT_LISTED ? "bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] text-primary-foreground" : "border border-line bg-panel-2 text-ink"}`}
          onClick={() => { setTrait(NOT_LISTED); setSaid(""); }}
        >
          <span><b>A problem the checklist does not list</b> — the trait that matters is not on the checklist</span>
        </button>
      </div>
      <label className="mt-3 block">
        <span className="t-small text-ink-2">What did the checker get wrong?</span>
        <textarea
          className="mt-1 w-full rounded-ctl border border-line bg-panel-2 p-2 text-ink"
          rows={4}
          maxLength={2000}
          value={words}
          onChange={(e) => setWords(e.target.value)}
          placeholder="What did the checker get wrong?"
        />
      </label>
      <label className="mt-2 block">
        <span className="t-small text-ink-2">Where does the fix belong? (optional)</span>
        <input
          className="mt-1 min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-2 text-ink"
          maxLength={200}
          value={layer}
          onChange={(e) => setLayer(e.target.value)}
          placeholder="For example: the picture itself, the checklist, the prompt"
        />
      </label>
      <label className="mt-2 block">
        <span className="t-small text-ink-2">What fixes it? (optional)</span>
        <input
          className="mt-1 min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-2 text-ink"
          maxLength={500}
          value={fix}
          onChange={(e) => setFix(e.target.value)}
          placeholder="What fixes it, if you know"
        />
      </label>
      <label className="mt-2 flex min-h-[var(--tap)] items-center gap-2">
        <input type="checkbox" checked={reverified} onChange={(e) => setReverified(e.target.checked)} />
        <span>Checked again after the fix</span>
      </label>
      <div className="mt-3 flex flex-col gap-2">
        <button
          type="button"
          className={`${btnBase} bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] text-primary-foreground`}
          disabled={send.isPending}
          onClick={() => {
            if (!trait) { show("Pick the trait the checker got wrong first.", "attention"); return; }
            if (!words.trim()) { show("Write what is wrong first.", "attention"); return; }
            send.mutate();
          }}
        >
          Flag the miss
        </button>
        <button type="button" className={`${btnBase} border-0 bg-transparent text-ink-2`} onClick={onClose}>
          Not now
        </button>
      </div>
    </Sheet>
  );
}

// ---------------------------------------------------------------------------
// The screen

interface PictureSearch {
  subject?: string;
  step?: string;
  job?: string;
}

export function Picture() {
  const search = useSearch({ strict: false }) as PictureSearch;
  const sid = search.subject ?? "";
  const stepId = search.step ?? "";
  const jobId = search.job ?? "";
  const { show } = useToast();
  const queryClient = useQueryClient();

  const subjectQuery = useQuery({
    queryKey: ["judge-subject", sid],
    queryFn: () => fetchSubject(sid),
    enabled: !!sid,
  });
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchJudgeInfo, retry: false });
  const jobQuery = useQuery({
    queryKey: ["judge-job", jobId],
    queryFn: () => fetchJob(jobId),
    enabled: !!jobId && !sid,
  });
  const data = subjectQuery.data;
  const info = infoQuery.data;
  // A job-sourced queue judges on the job's own subject when the
  // params did not name one (the job record carries it).
  const effectiveSid = sid || jobQuery.data?.subject || "";

  // The queue, held for the session (the legacy queue map): its list
  // is the waiting pictures in the order the source first listed
  // them, and the verdicts given on the way ride alongside — a
  // refetch (a job finishing elsewhere) never re-orders a queue the
  // user is standing in.
  const queueRef = useRef<{ key: string; list: string[] } | null>(null);
  const [verdicts, setVerdicts] = useState<Map<string, "approved" | "rejected">>(new Map());
  const [selected, setSelected] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [viewChoice, setViewChoice] = useState<StillView | "">("");
  const [wrongSideOpen, setWrongSideOpen] = useState(false);
  const [sheet, setSheet] = useState<"regen" | "miss" | null>(null);

  const jobPictures = jobQuery.data?.pictures;
  const sourceKey = `${sid}|${stepId}|${jobId}`;
  const waiting = useMemo(() => {
    if (jobPictures) return jobPictures.filter((p) => p.state === "pending").map((p) => p.path);
    if (!data) return null;
    return data.stills
      .filter((s) => (stepId ? s.step === stepId : !s.step) && s.state === "pending")
      .map((s) => s.path);
  }, [data, jobPictures, stepId]);

  if (waiting && (queueRef.current === null || queueRef.current.key !== sourceKey)) {
    queueRef.current = { key: sourceKey, list: waiting };
  }
  const queueList = queueRef.current?.key === sourceKey ? queueRef.current.list : [];

  const picByPath = useMemo(() => {
    const map = new Map<string, StillRow>();
    for (const s of data?.stills ?? []) map.set(s.path, s);
    for (const p of jobPictures ?? []) {
      if (!map.has(p.path)) {
        map.set(p.path, { path: p.path, kind: "still", state: p.state, mtime: p.mtime });
      }
    }
    return map;
  }, [data, jobPictures]);

  const currentPath =
    selected && queueList.includes(selected)
      ? selected
      : (queueList.find((p) => !verdicts.has(p)) ?? null);
  const pic = currentPath ? (picByPath.get(currentPath) ?? null) : null;
  const pos = currentPath ? queueList.indexOf(currentPath) + 1 : 0;
  const after = currentPath
    ? queueList.filter((p) => p !== currentPath && !verdicts.has(p)).length
    : 0;

  const step = data?.steps.find((x) => x.id === stepId) ?? null;
  const stepOpen = step ? step.available && step.status !== "done" : true;
  const backHref = stepId ? `/app/subject/${sid}/step/${stepId}` : `/app/subject/${sid}`;

  // Which side a picture shows matters only where front and side
  // pictures feed a 3D model (that step and the ones before it) —
  // the legacy rule, from the subject's own steps.
  const meshAt = data ? data.steps.findIndex((x) => x.actions.some((a) => ["body", "smooth", "mesh"].includes(a))) : -1;
  const asksView =
    !!pic && pic.kind === "still" && meshAt >= 0 &&
    (!step || (data?.steps.indexOf(step) ?? 0) <= meshAt);
  const claimedView = pic?.view ?? null;
  const view = viewChoice || claimedView || "";

  const reviews = useMemo(
    () => (data && pic ? data.reviews.filter((r) => r.image === pic.path) : []),
    [data, pic],
  );
  const jobChecks = useMemo(() => {
    if (!pic) return null;
    const jp = (jobPictures ?? []).find((p) => p.path === pic.path);
    return jp ? { checks: jp.checks, clauses: jp.clauses, notProven: jp.notProven } : null;
  }, [jobPictures, pic]);

  const fail = (e: unknown) =>
    show(e instanceof Error ? e.message : "That didn't go through.", "failed");

  const verdict = useMutation({
    mutationFn: (body: { path: string; state: "approved" | "rejected" | "pending" | "hidden"; view?: StillView }) =>
      postStillState(effectiveSid, body),
    onError: fail,
  });

  const giveVerdict = (state: "approved" | "rejected") => {
    if (!pic || !currentPath) return;
    if (state === "approved" && asksView && !view) {
      show("First say which side this picture shows.", "attention");
      return;
    }
    const path = currentPath;
    verdict.mutate(
      { path, state, ...(asksView && view ? { view } : {}) },
      {
        onSuccess: () => {
          show(state === "approved" ? "Approved" : "Rejected", "done");
          const next = new Map(verdicts);
          next.set(path, state);
          setVerdicts(next);
          setViewChoice("");
          setWrongSideOpen(false);
          setSelected(null);
          if (!queueList.some((p) => p !== path && !next.has(p))) setDone(true);
          void queryClient.invalidateQueries({ queryKey: ["judge-subject", sid] });
        },
      },
    );
  };

  const undoVerdict = () => {
    if (!pic || !currentPath) return;
    const path = currentPath;
    verdict.mutate(
      { path, state: "pending" },
      {
        onSuccess: () => {
          show("Undone", "done");
          const next = new Map(verdicts);
          next.delete(path);
          setVerdicts(next);
          setDone(false);
          void queryClient.invalidateQueries({ queryKey: ["judge-subject", sid] });
        },
      },
    );
  };

  const hidePicture = () => {
    if (!currentPath) return;
    const path = currentPath;
    verdict.mutate(
      { path, state: "hidden" },
      {
        onSuccess: () => {
          show("Hidden", "done");
          void queryClient.invalidateQueries({ queryKey: ["judge-subject", sid] });
        },
      },
    );
  };

  const regen = useMutation({
    mutationFn: (p: StillRow) => startJob(p.cmd as string, effectiveSid, stepId, (p.args ?? {}) as Record<string, unknown>),
    onSuccess: () => show("Running — the new picture joins the queue when it lands.", "done"),
    onError: fail,
  });

  const regenerateCmd = (): string => {
    if (!pic) return "tune";
    if (pic.cmd && info?.commands[pic.cmd]) return pic.cmd;
    if (pic.kind === "mesh") return "body";
    return ["generate", "variant", "tile", "tune"].find((c) => step?.actions.includes(c)) ?? "tune";
  };

  // ---- standing states ---------------------------------------------------------

  if (!sid && !jobId) {
    return (
      <div className="rounded-card border border-line bg-panel p-4 shadow-card">
        <p className="t-display my-1">Nothing to judge here.</p>
        <p className="text-ink-2">Open a picture from a subject or a job, and its queue starts here.</p>
        <Link to="/" className={`${btnBase} mt-3 bg-panel-2 text-ink no-underline`}>Back to Home</Link>
      </div>
    );
  }
  if ((subjectQuery.isPending && !!sid) || (jobQuery.isPending && !!jobId && !sid)) {
    return <p className="p-2 text-ink-2">Loading the pictures…</p>;
  }
  if (!data && !jobPictures) {
    if (subjectQuery.error instanceof PinRequired || jobQuery.error instanceof PinRequired) {
      return <p className="p-2 text-ink-2">Loading the pictures…</p>;
    }
    return (
      <div className="rounded-card border border-line bg-panel p-4 shadow-card">
        <p className="t-title my-1">That picture is not here any more.</p>
        <p className="text-ink-2">
          {(subjectQuery.error ?? jobQuery.error) instanceof Error
            ? ((subjectQuery.error ?? jobQuery.error) as Error).message
            : "The studio could not be read."}
        </p>
        <button type="button" className={`${btnBase} mt-3 bg-panel-2 text-ink`} onClick={() => void (sid ? subjectQuery.refetch() : jobQuery.refetch())}>
          Try again
        </button>
      </div>
    );
  }

  // ---- the Done state: said once, when the queue empties -----------------------

  if (done || (!pic && queueList.length > 0) || (waiting !== null && waiting.length === 0)) {
    return (
      <div className="rounded-card border border-line bg-panel p-4 text-center shadow-card">
        <p className="t-display my-2">Done</p>
        <p className="text-ink-2">
          {step
            ? `All the ${step.media_word || "pictures"} on ${step.label} have your verdict.`
            : "Nothing left waiting for your OK."}
        </p>
        <a href={backHref} className={`${btnBase} mt-3 bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] text-primary-foreground no-underline`}>
          Back to {step ? step.label : (data?.subject.name ?? "the subject")}
        </a>
      </div>
    );
  }
  if (!pic || !currentPath) return <p className="p-2 text-ink-2">Loading the pictures…</p>;

  // ---- the current picture -------------------------------------------------------

  const ref = data?.subject.studio?.reference;
  const refImg = ref?.ingest?.image || ref?.path || undefined;
  const myReviews = reviews.length
    ? reviews
    : jobChecks
      ? [{ path: "", image: pic.path, checks: jobChecks.checks, clauses: jobChecks.clauses, notProven: jobChecks.notProven }]
      : [];
  const allChecks = myReviews.flatMap((r) => r.checks || []);
  const failedChecks = allChecks.filter(checkFailed);
  const sessionVerdict = verdicts.get(currentPath);
  const provParts = data ? provenanceLine(pic, data, info) : `Made ${madeWords(pic.mtime, Date.now())}`;
  const adjustLabels = new Map((info?.adjust_fields ?? []).map((f) => [f.name, f.label]));

  const media =
    pic.kind === "sound" ? (
      <audio controls src={fileUrl(pic.path, pic.mtime)} className="w-full" />
    ) : pic.kind === "video" ? (
      <video controls src={fileUrl(pic.path, pic.mtime)} className="w-full rounded-card" />
    ) : pic.kind === "mesh" ? (
      <div className="rounded-card border border-line bg-panel-2 p-4 text-center">
        <p className="t-title my-1">3D model</p>
        <p className="t-small text-ink-2">The new studio has no 3D viewer yet — this model opens in the current studio.</p>
        <a href={backHref} className={`${btnBase} mt-2 bg-panel text-ink no-underline`}>Open it there</a>
      </div>
    ) : (
      <img src={fileUrl(pic.path, pic.mtime)} alt={pic.kind === "clip" ? "animation" : "picture"} className="w-full rounded-card" />
    );

  const viewSeg = (
    <div className="flex flex-wrap gap-2" role="group" aria-label="Which side this picture shows">
      {VIEW_ORDER.map((v) => (
        <button
          key={v}
          type="button"
          aria-pressed={view === v}
          disabled={!stepOpen}
          className={`${btnBase} flex-1 ${view === v ? "bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] text-primary-foreground" : "border border-line bg-panel-2 text-ink"}`}
          onClick={() => setViewChoice(v)}
        >
          {VIEW_WORD[v]}
        </button>
      ))}
    </div>
  );

  return (
    <div className="flex flex-col gap-3 lg:flex-row">
      <div className="min-w-0 flex-1">
        {/* Identity on the picture: what it is, and when it was made. */}
        <div className="flex items-start justify-between gap-2">
          <p className="t-title my-1">
            {picKindWord(pic, info)} — made {madeWords(pic.mtime, Date.now())}
          </p>
          <span className="t-micro flex-none rounded-badge bg-panel-2 px-2 py-1 text-warn">
            {sessionVerdict ? (sessionVerdict === "approved" ? "Approved" : "Rejected") : "Needs your OK"}
          </span>
        </div>
        {queueList.length > 0 && (
          <p className="t-small my-0 text-ink-2">
            {pos} of {queueList.length}
            {after ? ` · ${after} more after this` : " · the last one"}
          </p>
        )}

        <div className="my-2">{media}</div>

        {/* The judging core: one thumb row under the picture. */}
        {stepId && stepOpen && !sessionVerdict && (
          <>
            <div className="flex gap-2">
              <button type="button" className={`${btnBase} flex-1 bg-ok text-bg`} disabled={verdict.isPending} onClick={() => giveVerdict("approved")}>
                Approve
              </button>
              <button type="button" className={`${btnBase} flex-1 bg-fail text-bg`} disabled={verdict.isPending} onClick={() => giveVerdict("rejected")}>
                Reject
              </button>
              <button type="button" className={`${btnBase} flex-1 bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] text-primary-foreground`} onClick={() => setSheet("regen")}>
                Regenerate
              </button>
            </div>
            {pic.kind === "still" && (
              <button type="button" className={`${btnBase} mt-2 w-full border-0 bg-transparent text-ink-2`} onClick={() => setSheet("miss")}>
                The checker missed this
              </button>
            )}
          </>
        )}
        {sessionVerdict === "rejected" && (
          <button type="button" className={`${btnBase} w-full bg-panel-2 text-ink`} disabled={verdict.isPending} onClick={hidePicture}>
            Hide it
          </button>
        )}
        {sessionVerdict && (
          <button type="button" className={`${btnBase} mt-2 w-full border-0 bg-transparent text-ink-2`} disabled={verdict.isPending} onClick={undoVerdict}>
            Undo
          </button>
        )}
        {stepId && step && !stepOpen && (
          <div className="rounded-card border border-line bg-panel-2 p-3">
            <p className="t-small my-0">
              {step.status === "done"
                ? "This step is approved. Reopen it to change its pictures."
                : `Finish ${step.blocked_by_label ?? "the step before this"} first.`}
            </p>
          </div>
        )}

        {/* Provenance: one line on the surface; the deeper detail
            expands from it, rendered as words. */}
        {data ? (
          <details className="mt-2">
            <summary className="t-small flex min-h-[var(--tap)] cursor-pointer items-center text-ink-2">{provParts}</summary>
            <div className="flex flex-col gap-1 pb-1">
              {pic.prompt && (
                <>
                  <p className="t-small my-0 text-ink-2">The words it was made with</p>
                  <p className="t-small my-0">{pic.prompt}</p>
                </>
              )}
              {pic.negative && (
                <>
                  <p className="t-small my-0 text-ink-2">And what to avoid</p>
                  <p className="t-small my-0">{pic.negative}</p>
                </>
              )}
              {pic.ingested && (
                <p className="t-small my-0">
                  {pic.ingested.frame != null && pic.ingested.grid
                    ? `Brought in from a sheet of pictures (frame ${pic.ingested.frame + 1} of the ${pic.ingested.grid[0]}×${pic.ingested.grid[1]} grid).`
                    : "Brought in from a picture made elsewhere."}
                </p>
              )}
              {pic.seed != null && (
                <p className="t-small my-0"><b>Variation number: </b>{pic.seed}</p>
              )}
              {pic.settings && Object.keys(pic.settings).length > 0 && (
                <>
                  <p className="t-small my-0 text-ink-2">Settings used</p>
                  <ul className="t-small my-0 pl-4">
                    {Object.entries(pic.settings).map(([k, v]) => (
                      <li key={k}><b>{adjustLabels.get(k) ?? human(info, k)}: </b>{String(v)}</li>
                    ))}
                  </ul>
                </>
              )}
              {pic.job && (
                <p className="t-small my-0">
                  <Link to="/jobs" className="text-brand">See the run that made it</Link>
                </p>
              )}
            </div>
          </details>
        ) : (
          <p className="t-small mt-2 text-ink-2">{provParts}</p>
        )}

        {/* The side is the pipeline's claim; correction hides behind
            "Wrong side?" — absent from the judgement path. Only a
            picture with no side claimed, on a step that needs one,
            is asked outright. */}
        {asksView &&
          (claimedView ? (
            <div className="mt-1">
              <button type="button" className={`${btnBase} border-0 bg-transparent px-2 text-ink-2`} onClick={() => setWrongSideOpen((v) => !v)}>
                Wrong side?
              </button>
              {wrongSideOpen && viewSeg}
            </div>
          ) : (
            <div className="mt-1">
              <p className="t-small text-ink-2">Which side does it show?</p>
              {viewSeg}
            </div>
          ))}

        {refImg && pic.kind === "still" && (
          <details className="mt-2 rounded-card border border-line bg-panel p-3 shadow-card">
            <summary className="flex min-h-[var(--tap)] cursor-pointer items-center font-semibold">Compare with the reference</summary>
            <div className="grid grid-cols-2 gap-2">
              <img src={fileUrl(pic.path, pic.mtime)} alt="This picture" className="w-full rounded-ctl" />
              <img src={fileUrl(refImg)} alt="The reference" className="w-full rounded-ctl" />
            </div>
          </details>
        )}
      </div>

      {/* The queue rail: on the phone it stands under the picture;
          on desktop it is the filmstrip down the right edge. */}
      <div className="flex w-full flex-col gap-3 lg:w-[280px] lg:flex-none">
        {queueList.length > 0 && (
          <div className="rounded-card border border-line bg-panel p-3 shadow-card">
            <p className="t-title my-1">Waiting for your OK</p>
            <div className="flex flex-col gap-1">
              {queueList.map((p) => {
                const q = picByPath.get(p);
                const v = verdicts.get(p);
                return (
                  <button
                    key={p}
                    type="button"
                    aria-current={p === currentPath}
                    className={`flex min-h-[var(--tap)] cursor-pointer items-center gap-2 rounded-ctl border px-2 text-left ${p === currentPath ? "border-brand bg-panel-2" : "border-transparent bg-transparent"}`}
                    onClick={() => { setSelected(p); setViewChoice(""); setWrongSideOpen(false); setDone(false); }}
                  >
                    {q && q.kind !== "mesh" && q.kind !== "sound" ? (
                      <img src={fileUrl(p, q.mtime)} alt="" loading="lazy" className="h-10 w-10 flex-none rounded-ctl object-cover" />
                    ) : (
                      <span className="flex h-10 w-10 flex-none items-center justify-center rounded-ctl bg-panel-2 t-small">{q?.kind === "mesh" ? "3D" : "♪"}</span>
                    )}
                    <span className="min-w-0 flex-1">{q ? picKindWord(q, info) : "Picture"}</span>
                    {v && <span className="t-small flex-none text-ink-2">{v === "approved" ? "Approved" : "Rejected"}</span>}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* The checker's verdict rides beside the picture, part of
            the decision — not at the bottom of the scroll. */}
        {myReviews.length > 0 && (
          <div className="rounded-card border border-line bg-panel p-3 shadow-card">
            <p className="t-title my-1">Check results</p>
            {myReviews.map((r, i) => {
              const failed = (r.checks || []).filter(checkFailed);
              return (
                <div key={i}>
                  <p className="t-small my-1">
                    <b>
                      {failed.length
                        ? `${failed.length} of ${r.checks.length} checks did not pass`
                        : `All ${r.checks.length} checks passed`}
                    </b>
                  </p>
                  {failed.length > 0 && (
                    <ul className="t-small my-1 pl-4">
                      {failed.map((c, j) => (
                        <li key={j}>
                          <b>{checkTrait(c, r.clauses || {}).label}</b>
                          {c.reason || c.note || c.why ? ` — ${c.reason || c.note || c.why}` : ""}
                        </li>
                      ))}
                    </ul>
                  )}
                  {(r.notProven || []).length > 0 && (
                    <details>
                      <summary className="t-small flex min-h-[var(--tap)] cursor-pointer items-center text-ink-2">What this does not prove</summary>
                      <ul className="t-small my-0 pl-4">
                        {r.notProven.map((t) => <li key={t}>{t}</li>)}
                      </ul>
                    </details>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Regenerate's choice (the legacy chooser): same settings, or
          adjust first — adjusting lives on the step's own surfaces
          (the Adjust panel is §7.6), so that road leaves for the
          step page in the current studio until the panel lands. */}
      {sheet === "regen" && pic && (
        <Sheet title="Regenerate" onClose={() => setSheet(null)}>
          <p className="text-ink-2">Make a new version with the same settings, or adjust them first.</p>
          <div className="mt-3 flex flex-col gap-2">
            <button
              type="button"
              className={`${btnBase} bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] text-primary-foreground`}
              disabled={regen.isPending}
              onClick={() => {
                setSheet(null);
                if (pic.cmd && pic.args) {
                  regen.mutate(pic);
                } else {
                  window.location.href = `/app/subject/${sid}/step/${stepId}`;
                }
              }}
            >
              Same settings
            </button>
            <a
              href={`/app/subject/${sid}/step/${stepId}`}
              className={`${btnBase} border border-line bg-panel-2 text-ink no-underline`}
            >
              Adjust first
            </a>
            <button type="button" className={`${btnBase} border-0 bg-transparent text-ink-2`} onClick={() => setSheet(null)}>
              Not now
            </button>
          </div>
        </Sheet>
      )}

      {sheet === "miss" && pic && (
        <CheckerMissSheet
          sid={sid}
          stepId={stepId}
          pic={pic}
          checks={allChecks}
          clauses={Object.assign({}, ...myReviews.map((r) => r.clauses || {}))}
          onClose={() => setSheet(null)}
        />
      )}
    </div>
  );
}
