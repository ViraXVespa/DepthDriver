// The Smoke surface (issue #764): the studio's smoke page in the
// Ember Forge app — the same payload and the one category accounting
// as the old page (smoke/categories.ts is the port; no second
// accounting is kept here), composed View-first (issue #853): the
// header's standing counts, the review node standing on the View
// when cases need eyes (issue #852's one bordered surface), the
// pools beside it, and the View itself — every case and what it
// made, present whether or not anything is owed.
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
  CATEGORIES, COMPLETED_CATEGORIES, categoryOf, personFailNote, reviewQueue, smokeCounts,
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
  const [fieldsOpen, setFieldsOpen] = useState(false);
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
      show(`Skipped ${members.length} cases — they come back at the end of the queue.`, "done");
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
      show(`Reviewed ${members.length} cases.`, "done");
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
      show(`Noted and reviewed ${members.length} cases.`, "done");
    } else {
      show(`Noted ${members.length} cases.`, "done");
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
  const watcher = data.watcher;
  const activity = watcher?.activity ?? null;
  const statusWord = !watcher
    ? "Waiting"
    : activity?.kind === "running" || activity?.kind === "reviewing"
      ? "Running"
      : activity?.kind === "blocked"
        ? "Blocked"
        : "Waiting";
  const statusAttr = statusWord.toLowerCase();
  const statusLine = !watcher
    ? "The smoke watcher is not running on this PC."
    : activity?.kind === "running"
      ? `Working on ${activity.label || activity.case || "a case"}`
      : activity?.kind === "reviewing"
        ? `Reviewing ${activity.label || activity.case || "a case"}`
        : counts.owed > 0
          ? `${counts.owed} ${counts.owed === 1 ? "case" : "cases"} still owed a run`
          : "Nothing owed";
  const personFails = rows.filter((r) => personFailNote(r)).length;
  const total = counts.total;
  const segWidth = (n: number) => (total ? `${(n / total) * 100}%` : "0%");

  return (
    <div className="smoke-surface">
      <SmokeUiContext.Provider value={ui}>
        <div className="smoke-card">
          <div className="smoke-status" data-status={statusAttr}>
            <span className="smoke-status-word">{statusWord}</span>
            <span className="smoke-status-line">{statusLine}</span>
          </div>
          <p className="smoke-verdict">
            {counts.passed > 0 ? (
              <button
                type="button"
                className="smoke-verdict-link"
                onClick={() => {
                  selectCategories(["passed"]);
                  scrollToView();
                }}
              >
                {counts.passed} of {total} passed
              </button>
            ) : (
              <span>{counts.passed} of {total} passed</span>
            )}
            {counts.failed > 0 ? (
              <span>
                {" "}· {counts.failed} failed
                {personFails ? ` (${personFails} on a person's word)` : ""}
              </span>
            ) : null}
            {counts.look > 0 ? <span> · {counts.look} need a look</span> : null}
            {counts.eyes > 0 ? (
              <span> · {counts.eyes} waiting for your eyes</span>
            ) : null}
            {data.vl_flagged > 0 ? (
              <span> · the VL review flagged {data.vl_flagged}</span>
            ) : null}
            {data.flagged > 0 ? <span> · {data.flagged} flagged</span> : null}
          </p>
          {data.code.checkout ? (
            <p className="small muted smoke-code">Code: checkout {data.code.checkout}</p>
          ) : data.simulated ? (
            <p className="small muted smoke-code">Practice mode — no checkout stamp.</p>
          ) : null}
          <button
            type="button"
            className="smoke-bar"
            aria-expanded={fieldsOpen}
            onClick={() => setFieldsOpen((open) => !open)}
          >
            <span className="aggbar" aria-hidden="true">
              {CATEGORIES.map((cat) => (
                <div
                  key={cat.key}
                  className={cat.seg}
                  style={{ width: segWidth(counts[cat.key]) }}
                />
              ))}
            </span>
            <span className="smoke-bar-chev">{fieldsOpen ? "▾" : "▸"}</span>
          </button>
          {fieldsOpen ? (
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
          ) : null}
          {watcher ? (
            <p
              className={`small muted smoke-heartbeat${
                watcher.code && data.code.checkout && watcher.code !== data.code.checkout
                  ? " warn"
                  : ""
              }`}
              style={{ margin: "8px 0 0" }}
            >
              {watcher.code && data.code.checkout && watcher.code !== data.code.checkout
                ? "The watcher is running older code than this page — its verdicts may lag the current checks."
                : `Watcher up since ${when(watcher.started)}.`}
            </p>
          ) : null}
          {data.models.length ? (
            <p className="small muted smoke-models-line" style={{ margin: "4px 0 0" }}>
              Model files on this PC: {data.models.map((m) => m.file).join(", ")}
            </p>
          ) : null}
          {data.reviewers.length ? (
            <div style={{ marginTop: 4 }}>
              {data.reviewers.map((r, i) => (
                <p className="small muted smoke-reviewers-line" key={i}>
                  {r.structural ? "Structural check" : r.model || "Reviewer"}: {r.reviews} reviews
                  — {r.corroborated} backed, {r.refuted} refuted, {r.indeterminate} unsettled
                </p>
              ))}
            </div>
          ) : null}
        </div>

        <div className={`smoke-body${queue.length ? " has-node" : ""}`}>
          {queue.length ? (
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
          ) : null}
          <SmokePools data={data} />
        </div>

        <SmokeView
          data={data}
          selection={selection}
          onClearSelection={() => setSelection(null)}
          queueCount={counts.eyes}
          onJumpToReview={scrollToNode}
          registry={registry}
        />
      </SmokeUiContext.Provider>
    </div>
  );
}
