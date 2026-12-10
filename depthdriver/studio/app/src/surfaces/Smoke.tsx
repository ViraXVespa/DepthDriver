// The Smoke surface (issues #764, #890): the studio's smoke page in
// the Ember Forge app — the same payload and the one category
// accounting as the old page (smoke/categories.ts is the port; no
// second accounting is kept here), composed to the Ember Forge
// design (studio-rebuild §7.11) and recomposed under #890 after the
// first build read as the old surface in the new shell: an unboxed
// masthead (verdict, the one combined bar, its legend chips, the
// watcher line — the design's four header things and nothing else),
// then ONE workbench surface whose first and primary section is the
// View (issue #853: every case and what it made, present whether or
// not anything is owed), with the review desk (issue #852's singular
// node, drawn from the View) and the pools as sections of that same
// workbench — no stack of cards anywhere on the page.
//
// This component owns the surface's state and verbs (the SmokeUi
// contract the records, node and View consume): the category
// selection, the item-view settings (persisted under the same key
// the old page used), the review position, and the cache
// applications for every act — the server's returned records applied
// to the cached payload, so the surface moves on its own acts
// without waiting for a refetch, and the live feed's invalidations
// reconcile it with the watcher's work.

import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchInfo, get, post, PinRequired } from "../api";
import { useToast } from "../shell/toast";
import "../smoke/smoke.css";
import {
  CATEGORIES, COMPLETED_CATEGORIES, reviewQueue, smokeCounts,
} from "../smoke/categories";
import { methodOf, modelOf, type RegistryShape } from "../smoke/record";
import {
  ReviewNode, groupQueue, type GroupBy, type ReviewKind,
} from "../smoke/review";
import { SmokePools, SmokeView } from "../smoke/view";
import {
  allRows, type KnownRecord, type QueueRecord, type SmokeNote, type SmokePayload, type SmokeRow,
} from "../smoke/types";
import {
  SmokeUiContext, when, type ItemViewSettings, type SmokeUi,
} from "../smoke/ui";

const ITEM_VIEW_KEY = "dd.studio.smoke.itemView";
const caseId = (row: SmokeRow): string => row.case || row.id;

function loadItemView(): ItemViewSettings {
  const base: ItemViewSettings = { layout: "side", refs: true, equalSize: true };
  try {
    const raw = localStorage.getItem(ITEM_VIEW_KEY);
    if (raw) return { ...base, ...(JSON.parse(raw) as Partial<ItemViewSettings>) };
  } catch {
    /* a fresh browser keeps the defaults */
  }
  return base;
}

export function Smoke() {
  const queryClient = useQueryClient();
  const { show } = useToast();
  const smokeQuery = useQuery({
    queryKey: ["smoke"],
    queryFn: () => get<SmokePayload>("/smoke"),
    refetchInterval: 30000,
  });
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchInfo, retry: false });
  const data = smokeQuery.data;
  const registry = (infoQuery.data as unknown as { registry?: RegistryShape } | undefined)
    ?.registry ?? null;

  const [selection, setSelection] = useState<Set<string> | null>(null);
  const [itemView, setItemViewState] = useState<ItemViewSettings>(loadItemView);
  const [reviewKind, setReviewKind] = useState<ReviewKind>("one");
  const [groupBy, setGroupBy] = useState<GroupBy>("method");
  const [currentId, setCurrentId] = useState<string | null>(null);
  const [groupOpen, setGroupOpen] = useState<string | null>(null);
  const queueOrderRef = useRef<string[]>([]);
  const groupOrderRef = useRef<string[]>([]);

  // The live feed: the watcher finishing a case changes the payload;
  // any live message reconciles the surface (the 30-second refetch
  // above is the floor when the socket cannot open).
  useEffect(() => {
    let ws: WebSocket | null = null;
    try {
      const proto = location.protocol === "https:" ? "wss:" : "ws:";
      ws = new WebSocket(`${proto}//${location.host}/api/studio/live`);
      ws.onmessage = () => {
        void queryClient.invalidateQueries({ queryKey: ["smoke"] });
      };
    } catch {
      /* the refetch interval carries it */
    }
    return () => ws?.close();
  }, [queryClient]);

  const rows = useMemo(() => (data ? allRows(data) : []), [data]);
  const counts = useMemo(() => smokeCounts(rows), [rows]);
  const queue = useMemo(() => reviewQueue(rows), [rows]);
  const methodFn = useMemo(() => (row: SmokeRow) => methodOf(row, registry), [registry]);
  const groups = useMemo(
    () => groupQueue(queue, groupBy, methodFn, modelOf),
    [queue, groupBy, methodFn],
  );
  const current = reviewKind === "one"
    ? queue.find((r) => r.id === currentId) ?? queue[0] ?? null
    : null;
  const currentIndex = current ? queue.findIndex((r) => r.id === current.id) : -1;

  const queueKey = queue.map((r) => r.id).join("|");
  useEffect(() => {
    queueOrderRef.current = queue.map((r) => r.id);
  }, [queueKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const groupKey = groups.map((g) => g.key).join("|");
  useEffect(() => {
    groupOrderRef.current = groups.map((g) => g.key);
  }, [groupKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- cache applications ------------------------------------------------------
  const patchRow = (key: string, patch: (row: SmokeRow) => SmokeRow) => {
    queryClient.setQueryData<SmokePayload>(["smoke"], (old) => {
      if (!old) return old;
      const mapRows = (rs: SmokeRow[]) =>
        rs.map((r) => (caseId(r) === key ? patch(r) : r));
      return {
        ...old,
        workflows: mapRows(old.workflows),
        actions: mapRows(old.actions),
        territory: mapRows(old.territory || []),
        ops: mapRows(old.ops || []),
      };
    });
  };
  const applyNotes = (row: SmokeRow, notes: SmokeNote[]) =>
    patchRow(caseId(row), (r) => ({
      ...r,
      notes,
      flagged: notes.filter((n) => n.flagged && !n.resolution).length,
    }));
  const applyReview = (row: SmokeRow, review: QueueRecord) =>
    patchRow(caseId(row), (r) => ({ ...r, review, skip: null }));
  const applySkip = (row: SmokeRow, skip: QueueRecord) =>
    patchRow(caseId(row), (r) => ({ ...r, skip }));
  const applyKnown = (row: SmokeRow, known: KnownRecord) =>
    patchRow(caseId(row), (r) => {
      // The stored record comes back without its issues' live states;
      // keep the states the payload read in, and recompute the
      // resurface from them (the payload's own rule).
      const states = new Map((r.known?.issues || []).map((i) => [i.number, i.state]));
      const issues = (known.issues || []).map((i) => ({
        ...i,
        state: i.state ?? states.get(i.number) ?? null,
      }));
      return {
        ...r,
        known: {
          ...known,
          issues,
          resurfaced: !!(known.parked && issues.some((i) => i.state === "closed")),
        },
      };
    });

  const fail = (e: unknown) =>
    show(e instanceof Error ? e.message : "That didn't go through.", "failed");
  const toast = (message: string, voice?: "done" | "attention" | "failed") =>
    show(message, voice);

  // ---- advancing ------------------------------------------------------------------
  const advanceLocal = (acted: SmokeRow) => {
    const now = queryClient.getQueryData<SmokePayload>(["smoke"]);
    const idsNow = new Set(now ? reviewQueue(allRows(now)).map((r) => r.id) : []);
    const order = queueOrderRef.current;
    const at = order.indexOf(acted.id);
    const next = order.slice(at + 1).find((id) => idsNow.has(id));
    setCurrentId(next ?? null);
  };
  const advanceGroup = (actedKey: string | null) => {
    const now = queryClient.getQueryData<SmokePayload>(["smoke"]);
    const keysNow = new Set(
      now
        ? groupQueue(reviewQueue(allRows(now)), groupBy, methodFn, modelOf).map((g) => g.key)
        : [],
    );
    const order = groupOrderRef.current;
    const at = actedKey ? order.indexOf(actedKey) : -1;
    const next = order.slice(at + 1).find((k) => keysNow.has(k));
    setGroupOpen(next ?? null);
  };
  const openGroupKey = () =>
    groups.find((g) => g.key === groupOpen)?.key ?? groups[0]?.key ?? null;

  // ---- the verbs ---------------------------------------------------------------------
  const saveNote: SmokeUi["saveNote"] = async (row, text, flagged, opts) => {
    try {
      const words = opts?.groupLabel && text ? `In the ${opts.groupLabel} group — ${text}` : text;
      const res = await post<{ note: SmokeNote; notes: SmokeNote[] }>("/smoke/notes", {
        case: caseId(row),
        text: words,
        flagged,
      });
      applyNotes(row, res.notes);
      return res;
    } catch (e) {
      fail(e);
      return null;
    }
  };
  const editNote: SmokeUi["editNote"] = async (row, note, text) => {
    try {
      const res = await post<{ notes: SmokeNote[] }>(`/smoke/notes/${note.id}/edit`, {
        case: caseId(row),
        text,
      });
      applyNotes(row, res.notes);
    } catch (e) {
      fail(e);
    }
  };
  const resolveNote: SmokeUi["resolveNote"] = async (row, note, resolution) => {
    try {
      const res = await post<{ notes: SmokeNote[] }>(`/smoke/notes/${note.id}/resolve`, {
        case: caseId(row),
        resolution,
      });
      applyNotes(row, res.notes);
      show("Note closed out.", "done");
    } catch (e) {
      fail(e);
    }
  };
  const deleteNote: SmokeUi["deleteNote"] = async (row, note) => {
    try {
      const res = await post<{ notes: SmokeNote[] }>(`/smoke/notes/${note.id}/delete`, {
        case: caseId(row),
      });
      applyNotes(row, res.notes);
    } catch (e) {
      fail(e);
    }
  };
  const flagCase: SmokeUi["flagCase"] = async (row) => {
    const saved = await saveNote(row, "", true);
    if (saved) show("Flagged for a look.", "done");
  };
  const skipCase: SmokeUi["skipCase"] = async (row) => {
    try {
      const res = await post<{ skip: QueueRecord }>("/smoke/skip", { case: caseId(row) });
      applySkip(row, res.skip);
      advanceLocal(row);
      show("Skipped — it comes back at the end of the queue.", "done");
    } catch (e) {
      fail(e);
    }
  };
  const reviewCase: SmokeUi["reviewCase"] = async (row) => {
    try {
      const res = await post<{ review: QueueRecord }>("/smoke/review", { case: caseId(row) });
      applyReview(row, res.review);
      advanceLocal(row);
      show("Reviewed.", "done");
    } catch (e) {
      fail(e);
    }
  };
  const skipGroup: SmokeUi["skipGroup"] = async (members) => {
    const actedKey = openGroupKey();
    try {
      for (const row of members) {
        const res = await post<{ skip: QueueRecord }>("/smoke/skip", { case: caseId(row) });
        applySkip(row, res.skip);
      }
      advanceGroup(actedKey);
      show(`Skipped ${members.length} ${members.length === 1 ? "case" : "cases"} — they come back at the end of the queue.`, "done");
    } catch (e) {
      fail(e);
    }
  };
  const reviewGroup: SmokeUi["reviewGroup"] = async (members) => {
    const actedKey = openGroupKey();
    try {
      for (const row of members) {
        const res = await post<{ review: QueueRecord }>("/smoke/review", { case: caseId(row) });
        applyReview(row, res.review);
      }
      advanceGroup(actedKey);
      show(`Reviewed ${members.length} ${members.length === 1 ? "case" : "cases"}.`, "done");
    } catch (e) {
      fail(e);
    }
  };
  const noteGroup: SmokeUi["noteGroup"] = async (members, text, flagged, groupLabel) => {
    const actedKey = openGroupKey();
    for (const row of members) {
      const saved = await saveNote(row, text, flagged, { groupLabel });
      if (!saved) return false;
    }
    if (text) {
      // #693's group rule: a group note with words is the review of
      // every member it was saved on.
      try {
        for (const row of members) {
          const res = await post<{ review: QueueRecord }>("/smoke/review", { case: caseId(row) });
          applyReview(row, res.review);
        }
      } catch (e) {
        fail(e);
        return false;
      }
      advanceGroup(actedKey);
      show(`Noted and reviewed ${members.length} ${members.length === 1 ? "case" : "cases"}.`, "done");
    } else {
      show(`Noted ${members.length} ${members.length === 1 ? "case" : "cases"}.`, "done");
    }
    return true;
  };
  const attachKnown: SmokeUi["attachKnown"] = async (row, number, title) => {
    try {
      const res = await post<{ known: KnownRecord }>("/smoke/known/attach", {
        case: caseId(row),
        number,
        ...(title ? { title } : {}),
      });
      applyKnown(row, res.known);
      show(`Attached #${number}.`, "done");
    } catch (e) {
      fail(e);
    }
  };
  const detachKnown: SmokeUi["detachKnown"] = async (row, number) => {
    try {
      const res = await post<{ known: KnownRecord }>("/smoke/known/detach", {
        case: caseId(row),
        number,
      });
      applyKnown(row, res.known);
      show("Detached.", "done");
    } catch (e) {
      fail(e);
    }
  };
  const parkKnown: SmokeUi["parkKnown"] = async (row) => {
    try {
      const res = await post<{ known: KnownRecord }>("/smoke/known/park", { case: caseId(row) });
      applyKnown(row, res.known);
      show("Parked out of the bands.", "done");
    } catch (e) {
      fail(e);
    }
  };
  const unparkKnown: SmokeUi["unparkKnown"] = async (row) => {
    try {
      const res = await post<{ known: KnownRecord }>("/smoke/known/unpark", { case: caseId(row) });
      applyKnown(row, res.known);
      show("Back in the bands.", "done");
    } catch (e) {
      fail(e);
    }
  };
  const openInReview = (row: SmokeRow) => {
    setSelection(null);
    setReviewKind("one");
    setCurrentId(row.id);
    requestAnimationFrame(() =>
      document
        .querySelector(".smoke-review-node")
        ?.scrollIntoView({ behavior: "smooth", block: "start" }),
    );
  };
  // #693: on the judging surface a note WITH WORDS is the review
  // itself; a flag-only save is not a verdict and the case stays.
  const handleJudgedNote = async (row: SmokeRow, saved: { text: string; flagged: boolean }) => {
    if (saved.text) {
      try {
        const res = await post<{ review: QueueRecord }>("/smoke/review", { case: caseId(row) });
        applyReview(row, res.review);
        advanceLocal(row);
        show("Noted — that's your review.", "done");
      } catch (e) {
        fail(e);
      }
    } else if (saved.flagged) {
      show("Flagged — it stays in the queue.", "attention");
    } else {
      show("Note saved.", "done");
    }
  };

  const setItemView = (patch: Partial<ItemViewSettings>) =>
    setItemViewState((prev) => {
      const next = { ...prev, ...patch };
      try {
        localStorage.setItem(ITEM_VIEW_KEY, JSON.stringify(next));
      } catch {
        /* private mode: the settings live for the session */
      }
      return next;
    });

  const ui: SmokeUi = {
    itemView,
    setItemView,
    toast,
    saveNote,
    editNote,
    resolveNote,
    deleteNote,
    flagCase,
    skipCase,
    reviewCase,
    skipGroup,
    reviewGroup,
    noteGroup,
    attachKnown,
    detachKnown,
    parkKnown,
    unparkKnown,
    openInReview,
    reviewingCaseId: reviewKind === "one" ? current?.id ?? null : null,
  };

  // ---- the selection ------------------------------------------------------------------
  const toggleCategory = (key: string) =>
    setSelection((prev) => {
      const next = new Set(prev ?? []);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next.size ? next : null;
    });
  const selectCategories = (keys: string[]) =>
    setSelection((prev) => {
      const next = new Set(keys);
      if (prev && prev.size === next.size && [...next].every((k) => prev.has(k))) return null;
      return next;
    });
  const scrollToView = () =>
    document.getElementById("smoke-view")?.scrollIntoView({ behavior: "smooth" });
  const scrollToNode = () =>
    document
      .querySelector(".smoke-review-node")
      ?.scrollIntoView({ behavior: "smooth", block: "start" });

  if (smokeQuery.isPending || (smokeQuery.error instanceof PinRequired && !data)) {
    return (
      <div className="smoke-surface">
        <p className="muted">Loading the smoke page…</p>
      </div>
    );
  }
  if (!data) {
    return (
      <div className="smoke-surface">
        <p>The smoke page could not be read.</p>
        <button type="button" className="btn" onClick={() => void smokeQuery.refetch()}>
          Try again
        </button>
      </div>
    );
  }

  // ---- the header ---------------------------------------------------------------------
  // The masthead's words, kept from the old page sentence for sentence: the status
  // (the owed count keeps its own words — "owed a run" — everywhere),
  // the verdict line (every clause a count from the one partition;
  // its passing clause is the door to the passed cases, #655), the
  // code line (#833: the figures' checkout, 12 characters), the
  // heartbeat (the watcher's state and, when its lock records it,
  // its code), the stale-model line and the reviewer readout (#800).
  const STUCK_MS = 6 * 3600 * 1000;
  const activity = data.watcher?.activity ?? null;
  const actRow = activity?.case ? rows.find((r) => r.case === activity.case) : undefined;
  const actName = actRow?.label || activity?.label || activity?.case || "a case";
  const owedWords = `${counts.owed} owed a run`;
  const status: { key: string; sentence: string; stuck?: string; noWatcher?: boolean } =
    !counts.owed
      ? { key: "complete", sentence: "Nothing is waiting to run — every case has a current result." }
      : activity && (activity.kind === "running" || activity.kind === "reviewing")
        ? activity.since && Date.now() - Date.parse(activity.since) > STUCK_MS
          ? {
              key: "blocked",
              stuck: actName,
              sentence: `The watcher has been ${activity.kind} ${actName} since ${when(activity.since)} — it looks stuck.`,
            }
          : {
              key: "running",
              sentence: `The watcher is ${activity.kind} ${actName} now · ${owedWords}.`,
            }
        : data.watcher
          ? { key: "waiting", sentence: `The watcher is waiting for a quiet moment · ${owedWords}.` }
          : data.simulated
            ? { key: "waiting", sentence: `${owedWords}.` }
            : { key: "blocked", noWatcher: true, sentence: `${owedWords}, but no smoke watcher is running on this PC.` };
  const STATUS_WORDS: Record<string, string> = {
    waiting: "Waiting", running: "Running", complete: "Complete", blocked: "Blocked",
  };
  const practice = data.simulated ? " Practice — nothing here ran on a PC." : "";
  const still = counts.notrun + counts.stale;
  const allClear = !counts.eyes && !counts.failed && !still && !counts.cantrun;
  const verdictParts: string[] = [];
  if (!allClear) {
    verdictParts.push(`${counts.passed} of ${counts.total} passing`);
    if (counts.eyes) verdictParts.push(`${counts.eyes} need your eyes`);
    if (counts.reviewed) verdictParts.push(`${counts.reviewed} reviewed`);
    if (counts.known) verdictParts.push(`${counts.known} known issue${counts.known === 1 ? "" : "s"}`);
    if (counts.dispositioned) verdictParts.push(`${counts.dispositioned} dispositioned`);
    if (still) verdictParts.push(`${still} still to run`);
    if (counts.skipped) verdictParts.push(`${counts.skipped} skipped`);
    if (counts.cantrun) verdictParts.push(`${counts.cantrun} can't run`);
  }
  const verdictPrefix = allClear ? "All clear — " : "Not proven yet — ";
  const verdictClause = allClear
    ? `${counts.passed} of ${counts.total} cases passing`
    : verdictParts[0]!;
  const verdictRest = allClear
    ? `${counts.skipped ? ` ${counts.skipped} skipped.` : ""}${practice}`
    : `${verdictParts.length > 1 ? ` · ${verdictParts.slice(1).join(" · ")}` : ""}.${practice}`;
  const lastRunAt = rows.reduce<string | null>(
    (last, r) => (r.entry?.at && (last === null || r.entry.at > last) ? r.entry.at : last),
    null,
  );
  const longAgo = !lastRunAt || Date.now() - Date.parse(lastRunAt) > STUCK_MS;
  let heartbeat: { text: string; warn: boolean } | null = null;
  if (!data.simulated) {
    let text: string;
    let warn = false;
    if (activity && (activity.kind === "running" || activity.kind === "reviewing")) {
      const verb = activity.kind === "running" ? "running" : "reviewing";
      const stuck = !!activity.since && Date.now() - Date.parse(activity.since) > STUCK_MS;
      text = stuck
        ? `Watcher: ${verb} ${actName} — started ${when(activity.since)} · ${counts.owed} owed a run.`
        : `Watcher: ${verb} ${actName} now · ${counts.owed} owed a run.`;
      warn = stuck && counts.owed > 0;
    } else if (activity && activity.kind === "waiting") {
      text = lastRunAt
        ? `Watcher: waiting for a quiet moment · last case ran ${when(lastRunAt)} · ${counts.owed} owed a run.`
        : `Watcher: waiting for a quiet moment · no case has run yet · ${counts.owed} owed a run.`;
      warn = counts.owed > 0 && longAgo;
    } else {
      text = lastRunAt
        ? `Watcher: last case ran ${when(lastRunAt)} · ${counts.owed} owed a run.`
        : `Watcher: no case has run yet · ${counts.owed} owed a run.`;
      warn = counts.owed > 0 && longAgo;
    }
    if (data.watcher?.code) text += ` Its code is from checkout ${data.watcher.code.slice(0, 12)}.`;
    heartbeat = { text, warn };
  }
  const staleModels = data.models.filter((m) => m.state === "stale").length;
  const reviewerRows = data.reviewers.filter((r) => r.reviews > 0);
  const total = counts.total;
  const segWidth = (n: number) => (total ? `${(n / total) * 100}%` : "0%");

  return (
    <div className="smoke-surface">
      <SmokeUiContext.Provider value={ui}>
        <header className="smoke-masthead">
          <p className="smoke-eyebrow">Smoke — proof on this PC</p>
          <p className="smoke-verdict">
            {verdictPrefix}
            {counts.passed > 0 ? (
              <button
                type="button"
                className="smoke-verdict-link"
                title="Look at the cases that passed"
                onClick={() => {
                  selectCategories(["passed"]);
                  scrollToView();
                }}
              >
                {verdictClause}
              </button>
            ) : (
              verdictClause
            )}
            {verdictRest}
          </p>
          <div className="aggbar" role="img" aria-label="How the cases stand, in one bar">
            {CATEGORIES.map((cat) => (
              <div
                key={cat.key}
                className={cat.seg}
                style={{ width: segWidth(counts[cat.key]) }}
              />
            ))}
          </div>
          <div className="smoke-filters">
            <div className="chips-pick">
              {CATEGORIES.map((cat) => (
                <button
                  type="button"
                  key={cat.key}
                  className={`chip${selection?.has(cat.key) ? " on" : ""}`}
                  onClick={() => toggleCategory(cat.key)}
                >
                  <span className={`fdot tone-${cat.tone}`} />
                  {cat.word} · {counts[cat.key]}
                </button>
              ))}
              <span className="chip smoke-queued">
                <span className="fdot tone-run" />
                Queued · {counts.queued}
              </span>
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <button
                type="button"
                className="btn small-btn"
                onClick={() => selectCategories(COMPLETED_CATEGORIES)}
              >
                Completed
              </button>
              <button
                type="button"
                className="btn small-btn ghost"
                onClick={() => setSelection(null)}
              >
                Everything
              </button>
              {counts.eyes > 0 ? (
                <button type="button" className="btn small-btn" onClick={scrollToNode}>
                  Review queue ({counts.eyes})
                </button>
              ) : null}
            </div>
          </div>
          <div className="smoke-status" data-status={status.key}>
            <span className="smoke-live-dot" aria-hidden="true" />
            <span className="smoke-status-word">{STATUS_WORDS[status.key]}</span>
            <span className="smoke-status-line">
              {status.sentence}
              {activity && (activity.kind === "running" || activity.kind === "reviewing") && data.watcher?.code
                ? ` Its code is from checkout ${data.watcher.code.slice(0, 12)}.`
                : ""}
            </span>
          </div>
          {heartbeat && !(activity && (activity.kind === "running" || activity.kind === "reviewing")) ? (
            <p
              className={`small smoke-heartbeat ${heartbeat.warn ? "warn" : "muted"}`}
              style={{ margin: "6px 0 0" }}
            >
              {heartbeat.text}
            </p>
          ) : null}
          {!data.simulated ? (
            <p className="small muted smoke-code">
              {data.code.checkout
                ? `Figures computed with code from checkout ${data.code.checkout.slice(0, 12)}.`
                : "Figures computed with code that did not come from a readable git checkout, so no checkout is named for them."}
            </p>
          ) : null}
          {staleModels ? (
            <p className="small muted smoke-models-line" style={{ margin: "4px 0 0" }}>
              {staleModels} model file{staleModels === 1 ? "" : "s"} changed — their cases read
              Out of date. <a href="/#/build?show=setups">Model setups</a>
            </p>
          ) : null}
          {reviewerRows.length ? (
            <div style={{ marginTop: 4 }}>
              {reviewerRows.map((r, i) => (
                <p className="small muted smoke-reviewers-line" key={i}>
                  {r.structural ? "Structural check" : `Reviewer ${r.model || ""}`}: {r.raised}{" "}
                  suspicion{r.raised === 1 ? "" : "s"} raised over {r.reviews} mesh review
                  {r.reviews === 1 ? "" : "s"} — {r.corroborated} backed by measurement ·{" "}
                  {r.refuted} refuted · {r.indeterminate} not settled.
                </p>
              ))}
            </div>
          ) : null}
        </header>

        {status.key === "blocked" ? (
          <div className="smoke-blocked edge-fail">
            <p className="small" style={{ margin: 0 }}>
              <b>Blocked. </b>
              {status.noWatcher
                ? "Nothing will run until the watcher starts. On the PC, start it with: dd smoke --watch"
                : `The watcher looks stuck on ${status.stuck}. Check on the PC — if that run has died, restarting the watcher (dd smoke --watch) clears it.`}
            </p>
          </div>
        ) : null}

        <div className="smoke-workbench">
          <div className="smoke-workbench-bar">
            <span className="smoke-eyebrow">The View — every case, what it made</span>
            {queue.length ? (
              <button type="button" className="btn small-btn" onClick={scrollToNode}>
                Reviewing · {counts.eyes} to go
              </button>
            ) : null}
          </div>

          <SmokeView
            data={data}
            selection={selection}
            onClearSelection={() => setSelection(null)}
            queueCount={counts.eyes}
            onJumpToReview={scrollToNode}
            registry={registry}
          />

          {queue.length ? (
            <div className="smoke-review-wrap">
              <div className="row between smoke-review-wrap-head">
                <span className="smoke-eyebrow">Reviewing — the queue, drawn from the View</span>
                <button type="button" className="btn small-btn ghost" onClick={scrollToView}>
                  Back to the View
                </button>
              </div>
              <ReviewNode
                queue={queue}
                current={current}
                currentIndex={currentIndex}
                groups={groups}
                controls={{
                  kind: reviewKind,
                  by: groupBy,
                  groupOpen: openGroupKey(),
                  onKind: setReviewKind,
                  onBy: setGroupBy,
                  onCurrent: setCurrentId,
                  onGroupOpen: setGroupOpen,
                }}
                onNoteSaved={(row, saved) => void handleJudgedNote(row, saved)}
              />
            </div>
          ) : null}

          <SmokePools data={data} />
        </div>
      </SmokeUiContext.Provider>
    </div>
  );
}
