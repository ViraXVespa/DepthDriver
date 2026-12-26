// Home — "what needs me, and what am I making?" (rebuild design
// §7.1; issues #2319, #2477). The layout is §7.1's, in its order,
// always: the attention list headed by its own total; Your work —
// every in-progress subject, waiting or not; and one row to the
// type catalogue, which is its own screen (creation is a
// destination, not a third of Home). Desktop draws two columns —
// attention plus the continue hero on the left, Your work as a card
// grid on the right — with the same order of importance and the
// same words.
//
// The facts are the legacy home page's (web/js/views_home.js),
// re-expressed against the same backend: the attention list is
// computed from each waiting subject's own page payload — one entry
// per step whose pictures are waiting, plus one per subject for its
// loose pictures — ordered by wait, oldest first, a wait starting
// at the earliest waiting picture's time. The Home tab's count
// badge is this list's length, from this computation, nowhere else.
//
// Subject, step and picture screens are not part of this step of
// the rebuild, so rows that lead into them point at the current
// studio's addresses for the same pages (the destinations.ts
// convention for a destination that has not landed in the app yet);
// they become in-app routes the step those surfaces land.

import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQueries, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { ApiFailure } from "../api";
import { useToast } from "../shell/toast";
import {
  createSubject, fetchStudioInfo, fetchSubjectShow, fetchSubjects, fileUrl,
  typeLabel, whenWords,
  type StillRow, type StudioInfoFull, type SubjectRow, type SubjectShow,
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
const picHref = (id: string, step: string, path: string) =>
  `/app/picture?subject=${encodeURIComponent(id)}&step=${encodeURIComponent(step)}&path=${encodeURIComponent(path)}`;

// ---- the attention list ---------------------------------------------------------

interface AttentionEntry {
  key: string;
  subjectId: string;
  name: string;
  /** The step's label, or null for the subject's loose pictures. */
  label: string | null;
  count: number;
  /** When the wait began: the earliest waiting picture's mtime. */
  at: number;
  href: string;
  thumb?: StillRow;
}

/** Everything waiting on the owner, across subjects — Home's one
 * accounting of what needs her (§7.1). An entry is one decision: a
 * step whose pictures are waiting for an OK (a step counts whether
 * or not it is unlocked yet — the pictures are waiting either way),
 * or a subject's loose pictures that still need filing on a step.
 * Stills arrive newest first, so a wait starts at the last matching
 * still's time. Mirrors the legacy attentionEntries(). */
export function attentionEntries(
  subjects: SubjectRow[],
  docs: ReadonlyMap<string, SubjectShow>,
): AttentionEntry[] {
  const entries: AttentionEntry[] = [];
  for (const s of subjects) {
    if (!s.pending) continue;
    const data = docs.get(s.id);
    if (!data) continue;
    const { subject: doc, steps, stills } = data;
    for (const st of steps) {
      if (st.status !== "needs_ok" || !st.pending) continue;
      const mine = stills.filter((x) => x.step === st.id && x.state === "pending");
      const first = mine[0];
      entries.push({
        key: `${doc.id}:${st.id}`,
        subjectId: doc.id,
        name: doc.name,
        label: st.label,
        count: st.pending,
        at: mine.length ? (mine[mine.length - 1]?.mtime ?? 0) : 0,
        href: first ? picHref(doc.id, st.id, first.path) : stepHref(doc.id, st.id),
        ...(first ? { thumb: first } : {}),
      });
    }
    const loose = stills.filter((x) => !x.step && x.state === "pending");
    if (loose.length) {
      const first = loose[0];
      entries.push({
        key: `${doc.id}:loose`,
        subjectId: doc.id,
        name: doc.name,
        label: null,
        count: loose.length,
        at: loose[loose.length - 1]?.mtime ?? 0,
        href: subjectHref(doc.id),
        ...(first ? { thumb: first } : {}),
      });
    }
  }
  entries.sort((a, b) => a.at - b.at);
  return entries;
}

function AttentionRow({ entry }: { entry: AttentionEntry }) {
  const thumb = entry.thumb;
  return (
    <a href={entry.href} className={ROW}>
      {thumb ? (
        thumb.kind === "mesh" ? (
          <span className="flex h-11 w-11 flex-none items-center justify-center rounded-ctl bg-panel-2 t-small text-ink-2">
            3D
          </span>
        ) : (
          <img
            src={fileUrl(thumb.path, thumb.mtime)}
            alt=""
            loading="lazy"
            className="h-11 w-11 flex-none rounded-ctl object-cover"
          />
        )
      ) : null}
      <span className="min-w-0 grow">
        <span className="t-body block font-semibold">{entry.name}</span>
        <span className="t-small block text-ink-2">
          {entry.label
            ? `${entry.label} — ${entry.count} picture${entry.count === 1 ? "" : "s"} waiting`
            : `${entry.count} picture${entry.count === 1 ? "" : "s"} to file`}
        </span>
      </span>
    </a>
  );
}

// ---- Your work --------------------------------------------------------------------

/** Where a subject stands, in words (§7.1): the current step's
 * label, then what is true of it — waiting, out of date, needs a
 * look, running — or that it is ready to run. The standing words
 * are canonical (§4). Mirrors the legacy workCard(). */
function standingOf(subject: SubjectRow, data: SubjectShow | undefined): string {
  const steps = data?.steps ?? [];
  if (!steps.length) return typeLabel(undefined, subject.type);
  const current = steps.find((x) => x.status !== "done" && x.status !== "bypassed");
  if (!current) return "Done";
  if (current.pending) return `${current.label} — ${current.pending} waiting`;
  if (subject.hard) return `${current.label} — out of date`;
  if (subject.soft) return `${current.label} — needs a look`;
  if (current.job) return `${current.label} — running`;
  return `${current.label} — ready to run`;
}

/** A subject's face: its latest approved picture, else the latest
 * one waiting, else the latest picture of any state (the legacy
 * faceOf(); stills arrive newest first). */
function faceOf(data: SubjectShow | undefined): StillRow | null {
  const imgs = (data?.stills ?? []).filter((x) => x.kind === "still" || x.kind === "clip");
  return imgs.find((x) => x.state === "approved") ?? imgs.find((x) => x.state === "pending") ?? imgs[0] ?? null;
}

function WorkCard({
  subject, data, info,
}: {
  subject: SubjectRow;
  data: SubjectShow | undefined;
  info: StudioInfoFull | undefined;
}) {
  const face = faceOf(data);
  const steps = data?.steps ?? [];
  const done = steps.filter((x) => x.status === "done").length;
  return (
    <a
      href={subjectHref(subject.id)}
      className="flex flex-col gap-2 rounded-card border border-line bg-panel p-3 text-ink no-underline shadow-card"
    >
      {face ? (
        <img
          src={fileUrl(face.path, face.mtime)}
          alt=""
          loading="lazy"
          className="h-24 w-full rounded-ctl object-cover"
        />
      ) : (
        <span className="flex h-24 w-full items-center justify-center rounded-ctl bg-panel-2 t-small text-ink-2">
          No picture yet
        </span>
      )}
      <span className="t-title">{subject.name}</span>
      <span className="t-small text-ink-2">
        {typeLabel(info, subject.type)} · {whenWords(subject.updated)}
      </span>
      <span className="t-body">{standingOf(subject, data)}</span>
      {steps.length ? (
        <span className="t-small text-ink-2">{done} of {steps.length} steps</span>
      ) : null}
      {subject.hard ? (
        <span className="t-small font-semibold text-fail">Needs a redo</span>
      ) : subject.soft ? (
        <span className="t-small font-semibold text-warn">Might need a look</span>
      ) : null}
      {subject.pending ? (
        <span className="t-small font-semibold text-warn">{subject.pending} to OK</span>
      ) : null}
    </a>
  );
}

// ---- Home ---------------------------------------------------------------------------

export function Home() {
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchStudioInfo, retry: false });
  const subjectsQuery = useQuery({ queryKey: ["subjects"], queryFn: fetchSubjects });
  const subjects = subjectsQuery.data ?? [];
  const info = infoQuery.data;

  const byRecent = useMemo(
    () => [...subjects].sort((a, b) => String(b.updated).localeCompare(String(a.updated))),
    [subjects],
  );

  // Each subject's own page payload: the attention list and the
  // work cards are both computed from it, as the legacy page's were.
  const docQueries = useQueries({
    queries: byRecent.map((s) => ({
      queryKey: ["subject", s.id],
      queryFn: () => fetchSubjectShow(s.id),
      retry: false,
    })),
  });
  const docs = useMemo(() => {
    const map = new Map<string, SubjectShow>();
    byRecent.forEach((s, i) => {
      const data = docQueries[i]?.data;
      if (data) map.set(s.id, data);
    });
    return map;
  }, [byRecent, docQueries]);

  const entries = useMemo(() => attentionEntries(subjects, docs), [subjects, docs]);

  // Desktop's continue hero (§7.1): the most recently worked
  // subject, its current step expanded at the head of the left
  // column. Phone does not draw it — there the subject's own card
  // is the way in.
  const heroSubject = byRecent.find((s) => {
    const steps = docs.get(s.id)?.steps ?? [];
    return steps.some((x) => x.status !== "done" && x.status !== "bypassed");
  });
  const heroData = heroSubject ? docs.get(heroSubject.id) : undefined;
  const heroStep = heroData?.steps.find((x) => x.status !== "done" && x.status !== "bypassed");
  const heroDone = heroData?.steps.filter((x) => x.status === "done").length ?? 0;

  if (subjectsQuery.isError) {
    return (
      <div className={CARD}>
        <p className="t-title">Your work would not load.</p>
        <p className="mt-2 text-ink-2">
          The studio did not answer with your subjects. Nothing is lost — try again.
        </p>
        <button
          type="button"
          className={`${SECONDARY} mt-4`}
          onClick={() => void subjectsQuery.refetch()}
        >
          Try again
        </button>
      </div>
    );
  }

  const loading = subjectsQuery.isLoading;

  return (
    <div className="flex flex-col gap-6 lg:grid lg:grid-cols-2 lg:items-start">
      <div className="flex min-w-0 flex-col gap-6">
        {loading ? (
          <p className="text-ink-2">Loading your work…</p>
        ) : entries.length ? (
          <section className={CARD} aria-label="Things that need you">
            <h2 className="t-display">
              {entries.length === 1 ? "1 thing needs you" : `${entries.length} things need you`}
            </h2>
            <div className="mt-3 flex flex-col">
              {entries.map((e) => (
                <AttentionRow key={e.key} entry={e} />
              ))}
            </div>
          </section>
        ) : (
          <p className="t-body text-ink-2">Nothing waiting.</p>
        )}

        {!loading && subjects.length === 0 ? (
          <section className={CARD} aria-label="Welcome">
            <h2 className="t-title">Nothing here yet</h2>
            <p className="mt-2 text-ink-2">
              Welcome to the studio. Everything here starts as one of the kinds of
              thing your project is made of — pick one, give it a name, and the studio
              walks you through making it, step by step.
            </p>
            <Link to="/new" className={`${PRIMARY} mt-4 w-full`}>
              Start something new
            </Link>
          </section>
        ) : null}

        {heroSubject && heroData && heroStep ? (
          <section className={`${CARD} hidden lg:block`} aria-label="Continue">
            <p className="t-micro text-ink-2">Continue</p>
            <h2 className="t-title mt-1">{heroSubject.name}</h2>
            <p className="mt-2 t-body">{standingOf(heroSubject, heroData)}</p>
            <p className="mt-1 t-small text-ink-2">
              {heroDone} of {heroData.steps.length} steps
            </p>
            <a href={stepHref(heroSubject.id, heroStep.id)} className={`${PRIMARY} mt-4`}>
              Open {heroStep.label}
            </a>
          </section>
        ) : null}
      </div>

      <div className="flex min-w-0 flex-col gap-4">
        {byRecent.length ? (
          <section aria-label="Your work">
            <h2 className="t-title">Your work</h2>
            <div className="mt-3 grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
              {byRecent.map((s) => (
                <WorkCard key={s.id} subject={s} data={docs.get(s.id)} info={info} />
              ))}
            </div>
          </section>
        ) : null}

        <Link to="/new" className={ROW}>
          <span className="min-w-0 grow rounded-card border border-line bg-panel px-3 py-2 shadow-card">
            <span className="t-body block font-semibold">Start something new</span>
            <span className="t-small block text-ink-2">
              {info ? `${info.types.length} kinds of thing — pick one to begin` : "Pick a kind of thing to begin"}
            </span>
          </span>
        </Link>
      </div>
    </div>
  );
}

// ---- the type catalogue (§7.1: creation is its own screen) ---------------------------

export function NewCatalogue() {
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchStudioInfo, retry: false });
  const subjectsQuery = useQuery({ queryKey: ["subjects"], queryFn: fetchSubjects });
  const info = infoQuery.data;
  const subjects = subjectsQuery.data ?? [];
  const types = info?.types ?? [];

  const byRecent = useMemo(
    () => [...subjects].sort((a, b) => String(b.updated).localeCompare(String(a.updated))),
    [subjects],
  );
  const newestOfType = useMemo(
    () => types.map((t) => byRecent.find((s) => s.type === t)).filter((s) => s !== undefined),
    [types, byRecent],
  );
  const docQueries = useQueries({
    queries: newestOfType.map((s) => ({
      queryKey: ["subject", s.id],
      queryFn: () => fetchSubjectShow(s.id),
      retry: false,
    })),
  });
  const docs = useMemo(() => {
    const map = new Map<string, SubjectShow>();
    newestOfType.forEach((s, i) => {
      const data = docQueries[i]?.data;
      if (data) map.set(s.id, data);
    });
    return map;
  }, [newestOfType, docQueries]);

  if (infoQuery.isError || subjectsQuery.isError) {
    return (
      <div className={CARD}>
        <p className="t-title">The catalogue would not load.</p>
        <p className="mt-2 text-ink-2">The studio did not answer. Nothing is lost — try again.</p>
        <button
          type="button"
          className={`${SECONDARY} mt-4`}
          onClick={() => {
            void infoQuery.refetch();
            void subjectsQuery.refetch();
          }}
        >
          Try again
        </button>
      </div>
    );
  }
  if (!info) return <p className="text-ink-2">Loading…</p>;

  const firstType = types[0];

  return (
    <div className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
      {types.map((t) => {
        const top = newestOfType.find((s) => s.type === t);
        const face = top ? faceOf(docs.get(top.id)) : null;
        const count = subjects.filter((s) => s.type === t).length;
        const meta = info.type_meta[t];
        return (
          <Link
            key={t}
            to="/new/$type"
            params={{ type: t }}
            className="flex min-h-[var(--tap)] flex-col gap-2 rounded-card border border-line bg-panel p-3 text-ink no-underline shadow-card"
          >
            {face ? (
              <img
                src={fileUrl(face.path, face.mtime)}
                alt=""
                loading="lazy"
                className="h-20 w-full rounded-ctl object-cover"
              />
            ) : null}
            <span className="t-title">{typeLabel(info, t)}</span>
            {meta?.note ? <span className="t-small text-ink-2">{meta.note}</span> : null}
            <span className="t-small text-ink-2">{count} so far</span>
          </Link>
        );
      })}
      <a
        href="/app/scenarios"
        className="flex min-h-[var(--tap)] flex-col gap-2 rounded-card border border-line bg-panel p-3 text-ink no-underline shadow-card"
      >
        <span className="t-title">Start from a scenario</span>
        <span className="t-small text-ink-2">A tested route that makes several things together</span>
      </a>
      {firstType ? (
        <Link
          to="/new/$type"
          params={{ type: firstType }}
          search={{ ref: 1 }}
          className="flex min-h-[var(--tap)] flex-col gap-2 rounded-card border border-line bg-panel p-3 text-ink no-underline shadow-card"
        >
          <span className="t-title">Start from a reference</span>
          <span className="t-small text-ink-2">Begin from a picture you already have</span>
        </Link>
      ) : null}
    </div>
  );
}

// ---- new subject (the catalogue's type door) -------------------------------------------

const slug = (s: string): string =>
  s.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64);

export function NewSubject({ type }: { type: string }) {
  const { show } = useToast();
  const navigate = useNavigate();
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchStudioInfo, retry: false });
  const subjectsQuery = useQuery({ queryKey: ["subjects"], queryFn: fetchSubjects });
  const info = infoQuery.data;
  const subjects = subjectsQuery.data ?? [];

  const [name, setName] = useState("");
  const [savedAs, setSavedAs] = useState("");
  const [template, setTemplate] = useState("");
  const [error, setError] = useState<string | null>(null);

  const same = subjects.filter((s) => s.type === type);
  const taken = new Set(
    (info?.reserved ?? []).map((r) => (typeof r === "string" ? r : r.id || "")),
  );
  const reservedHit = [savedAs, name].some((v) => v.trim() && taken.has(slug(v)));

  const create = useMutation({
    mutationFn: () =>
      createSubject({
        type,
        name: name.trim(),
        id: savedAs.trim() || null,
        template: template || null,
      }),
    onSuccess: (data) => {
      show(`Created ${data.subject.name}`);
      // The new subject's first step is a subject-surface page; until
      // that surface lands in the app, the current studio serves it.
      window.location.href = `/app/subject/${data.subject.id}/step/start`;
    },
    onError: (err) => {
      setError(err instanceof ApiFailure ? err.message : "That did not work. Try again.");
    },
  });

  if (info && !info.types.includes(type)) {
    return (
      <div className={CARD}>
        <p className="t-title">That kind of thing does not exist here.</p>
        <Link to="/new" className={`${SECONDARY} mt-4`}>
          Back to the catalogue
        </Link>
      </div>
    );
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError("Give it a name first.");
      return;
    }
    if (reservedHit) {
      setError("That one is the live model. Pick a new name.");
      return;
    }
    setError(null);
    create.mutate();
  };

  const field =
    "min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-3 text-ink";

  return (
    <form onSubmit={submit} className={`${CARD} flex flex-col gap-4`}>
      <p className="t-small text-ink-2">
        Or{" "}
        <a href="/app/scenarios">start from a scenario</a> — a tested route that makes
        this and what it connects to.
      </p>
      {reservedHit ? (
        <p className="t-small rounded-ctl bg-warn/15 px-3 py-2 text-warn">
          That one is the live model. Pick a new name.
        </p>
      ) : null}
      <label className="flex flex-col gap-2">
        <span className="t-small text-ink-2">Name</span>
        <input
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Name (required)"
          autoComplete="off"
          autoFocus
          className={field}
        />
      </label>
      <label className="flex flex-col gap-2">
        <span className="t-small text-ink-2">Start from</span>
        <select value={template} onChange={(e) => setTemplate(e.target.value)} className={field}>
          <option value="">Brand new</option>
          {same.map((s) => (
            <option key={s.id} value={s.id}>
              A copy of {s.name}
            </option>
          ))}
        </select>
      </label>
      <details>
        <summary className="flex min-h-[var(--tap)] cursor-pointer items-center t-small text-ink-2">
          Details
        </summary>
        <label className="mt-2 flex flex-col gap-2">
          <span className="t-small text-ink-2">Saved as (optional)</span>
          <input
            type="text"
            value={savedAs}
            onChange={(e) => setSavedAs(e.target.value)}
            placeholder="id"
            autoComplete="off"
            autoCapitalize="off"
            className={field}
          />
          <span className="t-small text-ink-2">
            Saved as: {savedAs.trim() || slug(name) || "-"}
          </span>
        </label>
      </details>
      {error ? (
        <p role="alert" className="t-small rounded-ctl bg-fail/15 px-3 py-2 text-fail">
          {error}
        </p>
      ) : null}
      <button type="submit" disabled={create.isPending} className={`${PRIMARY} w-full`}>
        Create
      </button>
      <button
        type="button"
        className={`${SECONDARY} w-full`}
        onClick={() => void navigate({ to: "/new" })}
      >
        Back to the catalogue
      </button>
    </form>
  );
}
