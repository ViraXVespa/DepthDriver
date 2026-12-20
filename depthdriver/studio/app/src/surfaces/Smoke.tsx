// The Smoke surface (issues #764, #890): the studio's smoke page in
// the Ember Forge app — the same payload and the one category
// accounting as the old page (smoke/categories.ts is the port; no
// second accounting is kept here), recomposed to the corrected spec
// Vira ruled on #890 (2026-12-10, comment 7579076416; the
// spec-vs-build document's §6, C1–C7): the page is, top to bottom,
// the header — since issue #1066 (Vira's specification) a single
// modular line: the status toggle button and its verdict flyout,
// the one combined progress bar with per-segment tooltips, and the
// Filters / Settings toggles sharing one flyout panel, sticky on
// scroll, with the watcher line relayed by the shell's page-top
// status indicator instead of standing here — then the Review Node
// (one unified, self-contained item, hidden when there is nothing
// to review), then the results area where the smoke results are
// actually viewed (never labelled "View"), with the pools below
// it. No stack of cards anywhere on the page.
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
import { errorWords, fetchInfo, get, post as apiPost, PinRequired } from "../api";
import { ensureName } from "../shell/me";
import { useToast } from "../shell/toast";
import "../smoke/smoke.css";
import {
  CATEGORIES, isMachineAuthor, reviewQueue, setMachineAuthors, smokeCounts, type CategoryKey,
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
  SmokeUiContext, type ItemViewSettings, type SmokeUi,
} from "../smoke/ui";
import { watcherLine } from "../smoke/watcher";

const ITEM_VIEW_KEY = "dd.studio.smoke.itemView";

// Every post this surface makes leaves a record in the person's name
// (a note, a verdict, a skip, a known-issue link), so the name ask
// guards them all, in the legacy page's shape: the session's first
// record asks before it posts, and the backend's own read of the
// host file stamps the byline the answer set (issue #577; shell/me.ts).
const post = async <T,>(path: string, body: unknown): Promise<T> => {
  await ensureName();
  return apiPost<T>(path, body);
};

// The bar's colour key, one clause per segment (issues #1048,
// #1050, #1052 — the key the verdict line used to carry in its
// own words): the words a segment's tooltip answers with, in
// the key sentence's own phrasing. Not run yet wears no segment
// — it is the bar's empty track (issue #1039) — and its clause
// is its category's own name. Every clause is keyed by the
// category it names, and a segment stands (and answers) exactly
// while its count stands.
const BAR_TIPS: Record<CategoryKey, string> = {
  passed: "green is passed",
  failed: "red is failed",
  look: "solid orange is needs a look",
  stale: "woven orange is out of date",
  notrun: "not run yet",
  skipped: "grey is skipped",
  cantrun: "pale grey is can't run",
};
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
  // The machine note authors' names ride the payload (issue
  // #2300): the bucketing and the record read them from where this
  // fetch lands them, so a rename on the backend alone changes
  // what the surface treats as a machine author. Set on every
  // render the payload stands behind — the read is idempotent,
  // and a payload without the names clears them.
  setMachineAuthors(data?.machine_authors);
  const registry = (infoQuery.data as unknown as { registry?: RegistryShape } | undefined)
    ?.registry ?? null;

  const [selection, setSelection] = useState<Set<string> | null>(null);
  const [itemView, setItemViewState] = useState<ItemViewSettings>(loadItemView);
  const [reviewKind, setReviewKind] = useState<ReviewKind>("one");
  const [groupBy, setGroupBy] = useState<GroupBy>("method");
  // The header's moving parts (issue #1066): the single-line
  // header Vira specified — a status toggle button, the one
  // combined bar, and the Filters / Settings toggles — has no
  // collapsed/expanded area state of the old kind: the line IS
  // the resting state, at every width and every scroll position.
  // What opens is a flyout or a panel, by hand: the status
  // button's flyout (the "Not proven yet" info), and the one
  // flyout panel the Filters and Settings toggles share — one
  // open at a time, opening one closing the other, as she ruled.
  // Scrolling never moves any of it: there is no taller state
  // for a scroll to fold away, and a hand-opened panel is never
  // taken away mid-work (the #1027 latch's lesson, kept).
  const [statusOpen, setStatusOpen] = useState(false);
  const [panel, setPanel] = useState<"filters" | "settings" | null>(null);
  // The bar's tooltip: the segment under the pointer (or in
  // focus) names itself; a tap pins it, so the words stand on a
  // touch screen too, and tapping the segment again lets go.
  const [barTip, setBarTip] = useState<string | null>(null);
  const barTipPinned = useRef(false);
  // The strip's measured height, published for the scroll
  // margins (issue #1050): the sticky top area's height is
  // state-dependent — the watcher line's form and the verdict's
  // wrap have moved it by tens of pixels between rounds — so a
  // constant margin goes stale as the strip grows (the +188px
  // calibration of #1042 measured a strip that no longer
  // stands). The header reports its own height to the surface
  // as --smoke-strip-h, and smoke.css's scroll-margins read it:
  // a jump the page itself makes lands its target below the
  // strip as the strip stands when the jump is issued —
  // the resting line, the status flyout open, or the filters /
  // settings panel open (issue #1066), the margin and the
  // strip are the same measurement.
  const stripObserver = useRef<ResizeObserver | null>(null);
  const topAreaRef = (el: HTMLElement | null) => {
    stripObserver.current?.disconnect();
    stripObserver.current = null;
    if (!el || typeof ResizeObserver === "undefined") return;
    const surface = el.parentElement;
    const publish = () => {
      surface?.style.setProperty(
        "--smoke-strip-h", `${Math.round(el.getBoundingClientRect().height)}px`);
    };
    publish();
    const observer = new ResizeObserver(publish);
    observer.observe(el);
    stripObserver.current = observer;
  };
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
  // A note write's answer carries the case's notes as they now stand
  // and the coverage layer's accounting for the row — its person
  // verdict and flag (issue #2005) — recomputed by the server from
  // the store the write landed in: the held row takes all of it, so
  // the re-render shows exactly what a refetch would, in the same
  // beat. An answer without the accounting (an older server) leaves
  // the held fields standing until the next full read.
  const applyNotes = (
    row: SmokeRow,
    answer: {
      notes: SmokeNote[];
      person_fail?: SmokeNote | null;
      person_flag?: SmokeNote | null;
    },
  ) =>
    patchRow(caseId(row), (r) => ({
      ...r,
      notes: answer.notes,
      ...(answer.person_fail !== undefined ? { person_fail: answer.person_fail } : {}),
      ...(answer.person_flag !== undefined ? { person_flag: answer.person_flag } : {}),
      flagged: answer.notes.filter((n) => n.flagged && !n.resolution).length,
      vl_flagged: answer.notes.filter(
        (n) => n.flagged && !n.resolution && isMachineAuthor(n.by),
      ).length,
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

  const fail = (e: unknown) => show(errorWords(e), "failed");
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
  const advanceGroup = (actedKey: string | null, orderAtStart: string[]) => {
    const now = queryClient.getQueryData<SmokePayload>(["smoke"]);
    const keysNow = new Set(
      now
        ? groupQueue(reviewQueue(allRows(now)), groupBy, methodFn, modelOf).map((g) => g.key)
        : [],
    );
    // The order is the one the verb started from, captured by the
    // caller before its first act: the acts themselves re-order
    // the groups as they land (a skipped group sinks member by
    // member), and the ref that tracks the standing order follows
    // those mid-act orders — reading it here would advance from
    // a half-acted order and present the wrong group.
    const order = orderAtStart.length ? orderAtStart : groupOrderRef.current;
    const at = actedKey ? order.indexOf(actedKey) : -1;
    const next = order.slice(at + 1).find((k) => keysNow.has(k));
    setGroupOpen(next ?? null);
    presentOpenGroup();
  };
  // Presenting the next group is the surface's own act: after an
  // advance the newly open group is scrolled into view under the
  // strip (the group's scroll-margin, issue #1042's treatment),
  // rather than left wherever the browser's scroll anchoring
  // settles the re-render — an emergent rest that drifted past
  // the advance check's tolerance as the surface's dress grew
  // (PR #2583: the skip's presentation held only by geometry
  // restoration, and the flag-park wrap read the head group
  // 212px above the viewport).
  const presentOpenGroup = () => {
    requestAnimationFrame(() =>
      document
        .querySelector("details.smoke-review-group[open]")
        ?.scrollIntoView({ behavior: "smooth", block: "start" }),
    );
  };
  const openGroupKey = () =>
    groups.find((g) => g.key === groupOpen)?.key ?? groups[0]?.key ?? null;

  // ---- the verbs ---------------------------------------------------------------------
  const saveNote: SmokeUi["saveNote"] = async (row, text, flagged, opts) => {
    try {
      const words = opts?.groupLabel && text ? `In the ${opts.groupLabel} group — ${text}` : text;
      const res = await post<{
        note: SmokeNote;
        notes: SmokeNote[];
        person_fail: SmokeNote | null;
        person_flag: SmokeNote | null;
      }>("/smoke/notes", {
        case: caseId(row),
        text: words,
        flagged,
      });
      applyNotes(row, res);
      return res;
    } catch (e) {
      fail(e);
      return null;
    }
  };
  const editNote: SmokeUi["editNote"] = async (row, note, text) => {
    try {
      const res = await post<{
        notes: SmokeNote[];
        person_fail: SmokeNote | null;
        person_flag: SmokeNote | null;
      }>(`/smoke/notes/${note.id}/edit`, {
        case: caseId(row),
        text,
      });
      applyNotes(row, res);
    } catch (e) {
      fail(e);
    }
  };
  const resolveNote: SmokeUi["resolveNote"] = async (row, note, resolution) => {
    try {
      const res = await post<{
        notes: SmokeNote[];
        person_fail: SmokeNote | null;
        person_flag: SmokeNote | null;
      }>(`/smoke/notes/${note.id}/resolve`, {
        case: caseId(row),
        resolution,
      });
      applyNotes(row, res);
      show("Note closed out.", "done");
    } catch (e) {
      fail(e);
    }
  };
  const deleteNote: SmokeUi["deleteNote"] = async (row, note) => {
    try {
      const res = await post<{
        notes: SmokeNote[];
        person_fail: SmokeNote | null;
        person_flag: SmokeNote | null;
      }>(`/smoke/notes/${note.id}/delete`, {
        case: caseId(row),
      });
      applyNotes(row, res);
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
    const orderAtStart = groupOrderRef.current;
    try {
      for (const row of members) {
        const res = await post<{ skip: QueueRecord }>("/smoke/skip", { case: caseId(row) });
        applySkip(row, res.skip);
      }
      advanceGroup(actedKey, orderAtStart);
      show(`Skipped ${members.length} ${members.length === 1 ? "case" : "cases"} — they come back at the end of the queue.`, "done");
    } catch (e) {
      fail(e);
    }
  };
  const reviewGroup: SmokeUi["reviewGroup"] = async (members) => {
    const actedKey = openGroupKey();
    const orderAtStart = groupOrderRef.current;
    try {
      for (const row of members) {
        const res = await post<{ review: QueueRecord }>("/smoke/review", { case: caseId(row) });
        applyReview(row, res.review);
      }
      advanceGroup(actedKey, orderAtStart);
      show(`Reviewed ${members.length} ${members.length === 1 ? "case" : "cases"}.`, "done");
    } catch (e) {
      fail(e);
    }
  };
  const noteGroup: SmokeUi["noteGroup"] = async (members, text, flagged, groupLabel) => {
    const actedKey = openGroupKey();
    const orderAtStart = groupOrderRef.current;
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
      advanceGroup(actedKey, orderAtStart);
      show(`Noted and reviewed ${members.length} ${members.length === 1 ? "case" : "cases"}.`, "done");
    } else {
      // A flag-only save parks the group out of the queue (issue
      // #1691) and the stand wraps to the head group: the same
      // presentation act as an advance.
      if (flagged) presentOpenGroup();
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
    runningCaseId:
      data?.watcher?.activity &&
      (data.watcher.activity.kind === "running" || data.watcher.activity.kind === "reviewing")
        ? data.watcher.activity.case ?? null
        : null,
    runningCaseKind:
      data?.watcher?.activity &&
      (data.watcher.activity.kind === "running" || data.watcher.activity.kind === "reviewing")
        ? data.watcher.activity.kind
        : null,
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

  // ---- the header -------------------------------------------------------------------
  // The single-line modular header (issue #1066, Vira's
  // specification, replacing the C2/C6 banner): one line — the
  // status toggle button (an icon at rest since issue #1623 —
  // the status dot computed below; its flyout carries the
  // verdict line), the one combined bar (its segments
  // answer with the colour key), and the Filters / Settings
  // toggles sharing one flyout panel (the filter chips; the view
  // controls). The verdict line wears the design's own forms
  // (§7.11): "All clear — N of N cases passing." or "Not proven
  // yet — N of N passing · N need your eyes · N still to run.";
  // every other count lives on the chips and in the pools,
  // nowhere else. The watcher line stands nowhere in this
  // header: the shell's page-top status indicator relays it
  // (smoke/watcher.ts is its one computation).
  // The watcher line's words are computed in smoke/watcher.ts
  // (issue #1066): the line has left this banner for the shell's
  // page-top status indicator, and the module is the one place
  // its sentences are built — from these same rows and counts.
  const watch = watcherLine(data, rows, counts);
  const practice = data.simulated ? " Practice — nothing here ran on a PC." : "";
  const still = counts.notrun + counts.stale;
  const allClear = !counts.eyes && !counts.failed && !still && !counts.cantrun;
  const verdictPrefix = allClear ? "All clear — " : "Not proven yet — ";
  const verdictClause = allClear
    ? `${counts.passed} of ${counts.total} cases passing`
    : `${counts.passed} of ${counts.total} passing`;
  // The bar's colour key (issues #1048, #1050, #1052) rode this
  // line's own words while the bar stood in the banner: every
  // segment that stands named in one sentence, each clause
  // standing while its segment stands. The key now lives on the
  // bar itself (issue #1066): hovering or tapping a segment
  // answers with its own clause (BAR_TIPS below), so the verdict
  // line carries only its §7.11 clauses.
  // The still-to-run clause names its frame (issue #1050): the
  // figure is the owed set's not-run + out-of-date part, and the
  // clause says so — "22 still to run of the 32 owed" — instead of
  // standing as a second headline number a reader must reconcile
  // against the watcher line's list by reverse-engineering it. The
  // clause replaces the old segment in place; no line is added.
  const verdictRest = allClear
    ? `${counts.eyes ? ` · ${counts.eyes} need your eyes` : ""}.${practice}`
    : `${counts.eyes ? ` · ${counts.eyes} need your eyes` : ""}${still ? ` · ${still} still to run of the ${counts.owed} owed` : ""}.${practice}`;
  // The status toggle's face (issue #1623): the button carried
  // the passing count in words, and Vira's ruling on the landed
  // header was that it was still too big — use icons. The button
  // is icon scale now: one dot in the bar's own colour key, the
  // tones the segments beside it and the chips below already
  // teach (a dot names a state). The dot stands for the loudest
  // fact the verdict line would name, in the line's own order of
  // concern: red while a failure stands, orange while eyes are
  // owed or a result stands out of date, the running blue while
  // cases are still to run, pale grey when the only remainder is
  // cases that can't run, and green exactly in the verdict's own
  // all-clear state — the ladder's fall-through is allClear
  // itself, so the dot and the flyout's first words can never
  // disagree. The words are unchanged one tap away: the flyout
  // carries them, and the button's aria-label speaks the same
  // line the flyout prints.
  const statusTone =
    counts.failed > 0
      ? "fail"
      : counts.eyes > 0 || counts.stale > 0
        ? "warn"
        : counts.notrun > 0
          ? "run"
          : counts.cantrun > 0
            ? "unknown"
            : "ok";
  const total = counts.total;
  const segWidth = (n: number) => (total ? `${(n / total) * 100}%` : "0%");

  return (
    <div className="smoke-surface">
      <SmokeUiContext.Provider value={ui}>
        <header ref={topAreaRef} className="smoke-toparea">
          {/* The single-line modular header (issue #1066, Vira's
              specification): far left, the dynamic status toggle
              button — it relays the status in its resting state
              as an icon (the status dot, issue #1623; the words
              stand in its aria-label) and transforms into the
              flyout carrying the "Not proven yet" info when
              tapped, closing back into the button when tapped
              again;
              middle, the one combined progress bar, whose segments
              answer a hover or a tap with a tooltip naming what
              their colour means; far right, the Filters and
              Settings toggles — dependent, one open at a time,
              both expanding into the same flyout panel below.
              The watcher line stands nowhere here: it is relayed
              by the shell's page-top status indicator (the header
              ticker), from the same computation (smoke/watcher.ts).
              In practice mode there is no indicator to relay it —
              the ticker is absent by the shell's design — so the
              owed sentence rides the status flyout there, the one
              form of the line practice ever carried. */}
          <div className="smoke-header-line">
            <button
              type="button"
              className={`btn small-btn smoke-status-btn${statusOpen ? " on" : ""}`}
              aria-expanded={statusOpen}
              aria-label={`${verdictPrefix}${verdictClause}${verdictRest}`}
              title="How the cases stand"
              onClick={() => setStatusOpen((v) => !v)}
            >
              <span className={`smoke-status-dot tone-${statusTone}`} aria-hidden="true" />
            </button>
            <div className="smoke-header-mid">
              <div className="aggbar" role="group" aria-label="How the cases stand, in one bar">
                {/* The aggregate bar pattern (design §3): coloured
                    segments for the states with a result — passed,
                    failed, needs a look, out of date — and the
                    uncompleted remainder as the empty track. Not run
                    yet is that remainder (issue #1039): it renders
                    no segment of its own colour, so the track
                    itself is its share — here a transparent segment
                    occupying the share, so the track can answer a
                    hover or tap like every other part. Skipped and
                    can't-run keep their segments; they were not in
                    the charge. Each segment is a button whose
                    tooltip (and aria-label) is its colour-key
                    clause with its count (BAR_TIPS): the key the
                    verdict line used to carry in words, moved onto
                    the bar by issue #1066. A segment stands exactly
                    while its count stands — the key's own rule. */}
                {CATEGORIES.filter((cat) => counts[cat.key] > 0).map((cat) => {
                  const tip = `${BAR_TIPS[cat.key].charAt(0).toUpperCase()}${BAR_TIPS[cat.key].slice(1)} · ${counts[cat.key]}`;
                  return (
                    <button
                      type="button"
                      key={cat.key}
                      className={cat.key === "notrun" ? "seg-track" : cat.seg}
                      style={{ width: segWidth(counts[cat.key]) }}
                      aria-label={tip}
                      onMouseEnter={() => setBarTip(tip)}
                      onMouseLeave={() => { if (!barTipPinned.current) setBarTip(null); }}
                      onFocus={() => setBarTip(tip)}
                      onBlur={() => { if (!barTipPinned.current) setBarTip(null); }}
                      onClick={() => {
                        if (barTipPinned.current && barTip === tip) {
                          barTipPinned.current = false;
                          setBarTip(null);
                        } else {
                          barTipPinned.current = true;
                          setBarTip(tip);
                        }
                      }}
                    />
                  );
                })}
              </div>
              {barTip ? (
                <div className="smoke-bar-tip" role="status">{barTip}</div>
              ) : null}
            </div>
            <div className="smoke-header-toggles">
              <button
                type="button"
                className={`btn small-btn ghost${panel === "filters" ? " on" : ""}`}
                aria-expanded={panel === "filters"}
                onClick={() => setPanel((cur) => (cur === "filters" ? null : "filters"))}
              >
                Filters
              </button>
              <button
                type="button"
                className={`btn small-btn ghost${panel === "settings" ? " on" : ""}`}
                aria-expanded={panel === "settings"}
                onClick={() => setPanel((cur) => (cur === "settings" ? null : "settings"))}
              >
                Settings
              </button>
            </div>
          </div>
          {statusOpen ? (
            <div className="smoke-status-flyout">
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
              {data.simulated ? (
                <p className="smoke-watcher-line">{watch.text}</p>
              ) : null}
            </div>
          ) : null}
          {panel ? (
            <div className="smoke-flyout-panel">
              {panel === "filters" ? (
        <div className="smoke-filters">
          <div className="chips-pick">
            {/* A chip stands only while its category holds a
                case (issue #1048): the results head's partition
                line already applied the count > 0 rule, and the
                drawer applied the opposite one, so an empty
                category took a full filter button that filtered
                to nothing. One rule, both places — the chip
                returns the moment a case enters its category. */}
            {CATEGORIES.filter((cat) => counts[cat.key] > 0).map((cat) => (
              <button
                type="button"
                key={cat.key}
                className={`chip${selection?.has(cat.key) ? " on" : ""}`}
                aria-pressed={!!selection?.has(cat.key)}
                onClick={() => toggleCategory(cat.key)}
              >
                <span className={`fdot tone-${cat.tone}`} />
                {cat.word} · {counts[cat.key]}
              </button>
            ))}
            {/* No Queued figure stands here (issue #1048; it
                stood as a span, not a filter, #604): its set —
                the still-to-run cases — is stated on the watcher
                line, and a pill a reader could add to the chips
                double-counted it against the partition the chips
                themselves sum to. The chips a reader can add are
                now exactly the partition. */}
          </div>
        </div>
              ) : (
        <div className="smoke-view-controls">
          {queue.length ? (
            <div className="row smoke-top-controls">
              <span className="small muted">Review:</span>
              <div className="chips-pick" role="group" aria-label="How to work the queue">
                <button type="button" className={`chip${reviewKind === "one" ? " on" : ""}`}
                  onClick={() => setReviewKind("one")}>One at a time</button>
                <button type="button" className={`chip${reviewKind === "groups" ? " on" : ""}`}
                  onClick={() => setReviewKind("groups")}>In groups</button>
              </div>
            </div>
          ) : null}
          <div className="row smoke-top-controls">
            <span className="small muted">Pictures:</span>
            <div className="chips-pick" role="group" aria-label="Picture layout">
              <button type="button" className={`chip${itemView.layout === "side" ? " on" : ""}`}
                onClick={() => setItemView({ layout: "side" })}>Side by side</button>
              <button type="button" className={`chip${itemView.layout === "stack" ? " on" : ""}`}
                onClick={() => setItemView({ layout: "stack" })}>Top and bottom</button>
            </div>
            <div className="chips-pick">
              {/* The two boolean toggles do not print their
                  state in their labels (issue #1048): the word
                  and the light said the same thing on the same
                  pill. But the light alone did not teach itself
                  (issue #1050): a lone boolean chip has no
                  counterpart on screen to read its lit costume
                  against, and the costume is shared with the
                  selected filters and the shell's own current-
                  place colour. The on state therefore carries a
                  marker that is present or absent, never a word:
                  a filled dot in the chip's own colour — the
                  category chips on this same screen already
                  teach that a dot names a state. */}
              <button type="button" className={`chip${itemView.refs ? " on" : ""}`}
                aria-pressed={itemView.refs}
                onClick={() => setItemView({ refs: !itemView.refs })}>
                {itemView.refs ? <span className="smoke-chip-dot" aria-hidden="true" /> : null}
                Reference pictures
              </button>
              <button type="button" className={`chip${itemView.equalSize ? " on" : ""}`}
                aria-pressed={itemView.equalSize}
                onClick={() => setItemView({ equalSize: !itemView.equalSize })}>
                {itemView.equalSize ? <span className="smoke-chip-dot" aria-hidden="true" /> : null}
                {/* The dress's name (issue #1052): the toggle was
                    "Same size" (#902's word for the shared frame),
                    but on the judging face the dress has stood
                    each picture whole at its own shape since
                    rounds 6–7 — nothing there is the same size,
                    and the label said it was. "Shared frame" names
                    the treatment the toggle selects on both faces:
                    exact on the browse (one shared frame), on the
                    judging face the pair's shared arrangement
                    rather than a shared box. No two-word label is
                    exact on both faces; the old one was false on
                    the face where verdicts are made. */}
                Shared frame
              </button>
            </div>
          </div>
        </div>
              )}
            </div>
          ) : null}
        </header>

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
              onCurrent: setCurrentId,
              // Toggle reports carry the group's own key (issue
              // #994). An opening selects its group. A closing is
              // answered only when the closing group is the one
              // that stands open: then the stand moves to the
              // first other group (one group open at a time). A
              // closing from any other group — the previous group
              // shutting as the tapped one opens — is the switch's
              // own echo and changes nothing; the first form of
              // this handler took every close as "no selection"
              // and the echo undid each switch as it was made.
              onGroupOpen: (key, open) => {
                if (open) {
                  setGroupOpen(key);
                } else if (key === openGroupKey()) {
                  setGroupOpen(groups.find((g) => g.key !== key)?.key ?? null);
                }
              },
            }}
            onNoteSaved={(row, saved) => void handleJudgedNote(row, saved)}
          />
        ) : null}

        <SmokeView
          data={data}
          selection={selection}
          onClearSelection={() => setSelection(null)}
          queueCount={counts.eyes}
          onJumpToReview={scrollToNode}
          registry={registry}
          groupBy={groupBy}
          onGroupBy={setGroupBy}
        />

        <SmokePools data={data} />
      </SmokeUiContext.Provider>
    </div>
  );
}
