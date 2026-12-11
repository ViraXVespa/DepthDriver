// The Smoke surface (issues #764, #890): the studio's smoke page in
// the Ember Forge app — the same payload and the one category
// accounting as the old page (smoke/categories.ts is the port; no
// second accounting is kept here), recomposed to the corrected spec
// Vira ruled on #890 (2026-12-10, comment 7579076416; the
// spec-vs-build document's §6, C1–C7): the page is, top to bottom,
// the top area (Status: the watcher line at the top, the verdict
// line, the one combined progress bar, the filter chips — and, as
// the progress-and-view area, the global toggles and the solo/group
// toggle; fully collapsible/expandable and sticky on scroll), then
// the Review Node (one unified, self-contained item, hidden when
// there is nothing to review), then the results area where the
// smoke results are actually viewed (never labelled "View"), with
// the pools below it. No stack of cards anywhere on the page.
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
  CATEGORIES, reviewQueue, smokeCounts,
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
  // The top area's home state follows the screen (issue #1036):
  // on a desktop-width screen the untouched page starts expanded,
  // as #1027 built it; on a phone-width screen it starts
  // COLLAPSED, so the first cases stand on the first screen instead
  // of below half a screen of Status — the round-3 circuit's
  // charge, reversing #1027's expanded-at-top choice on phone
  // widths only. The width test is the shell's own phone/desktop
  // split (the tab bar stands below 1000px, the rail at it).
  const [topOpen, setTopOpen] = useState<boolean>(
    () => typeof window === "undefined"
      || !window.matchMedia("(max-width: 999px)").matches,
  );
  const topHome = useRef(topOpen);
  // Issue #1027: the scrolled state is the collapsed state — one
  // state with two doors into it. Scrolling into the results
  // collapses the top area to the bar (watcher line, verdict line,
  // the one combined bar), and returning to the top of the page
  // stands it back up TO ITS HOME STATE — expanded on desktop,
  // collapsed on a phone (#1036); "back up" never meant "open" on
  // a screen whose home is shut. The button is the same state
  // worked by hand, and a hand-set state LATCHES: once the person
  // has opened or closed the area themselves, scrolling never
  // moves it again — the scroll-collapse serves the untouched
  // page, and it must never fight a deliberate tap (a hand-opened
  // area that a stray scroll shut again would take the view
  // controls away mid-work).
  const topLatched = useRef<"open" | "shut" | null>(null);
  useEffect(() => {
    const SHRINK_AT = 120; // scrolled into the results
    const TOP_AT = 8; // back at the top of the page
    const onScroll = () => {
      if (topLatched.current !== null) return;
      const y = window.scrollY;
      if (y <= TOP_AT) setTopOpen(topHome.current);
      else if (y > SHRINK_AT) setTopOpen(false);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  const toggleTop = () => {
    topLatched.current = topOpen ? "shut" : "open";
    setTopOpen(!topOpen);
  };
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
  // collapsed, expanded or hand-latched, the margin and the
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
  const applyNotes = (row: SmokeRow, notes: SmokeNote[]) =>
    patchRow(caseId(row), (r) => ({
      ...r,
      notes,
      flagged: notes.filter((n) => n.flagged && !n.resolution).length,
      vl_flagged: notes.filter(
        (n) =>
          n.flagged &&
          !n.resolution &&
          (n.by === "VL review" || n.by === "Mesh corroboration"),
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

  // ---- the top area -------------------------------------------------------------------
  // The corrected spec's Status (C2, as amended by C6): exactly the
  // watcher line (at the top), the verdict line, the one combined
  // bar and the filter chips — no watcher status sentence beside the
  // watcher line, no checkout line, no reviewer readout, no
  // stale-model line, no extra buttons. The verdict line wears the
  // design's own forms (§7.11): "All clear — N of N cases passing."
  // or "Not proven yet — N of N passing · N need your eyes · N
  // still to run."; every other count lives on the chips and in the
  // pools, nowhere else. The watcher line is ONE line: the blocked
  // sentence when the watcher looks stuck or absent (it carries the
  // remedy's words), otherwise the heartbeat's words, otherwise the
  // status sentence.
  const STUCK_MS = 6 * 3600 * 1000;
  const activity = data.watcher?.activity ?? null;
  const actRow = activity?.case ? rows.find((r) => r.case === activity.case) : undefined;
  const actName = actRow?.label || activity?.label || activity?.case || "a case";
  // The watcher's activity kind is worded for display (issue
  // #1052): the payload kind stays "reviewing", but the word the
  // line prints for the machine's review pass is "judging" —
  // "Reviewing · N to go" is the person's own queue banner (issue
  // #698, ruled), and one verb was carrying two actors on one
  // screen. The surface already owns the machine's verb: its work
  // is reported as judging wherever a cell reports it ("VL review
  // couldn't judge this"). Every display of the kind — this
  // surface's sentences, the header ticker, the row markers —
  // maps through the same word.
  const actVerb = activity?.kind === "reviewing" ? "judging" : activity?.kind;
  // The owed figure and the verdict line's "still to run" count two
  // different sets (issue #1042): owed is the watcher's working set
  // (the OWED_STATES rows), still-to-run is the category partition's
  // not-run + out-of-date. The difference is exactly the cases that
  // failed and will be run again — owed minus still-to-run, counted
  // from the same bucketing, never the failed category (a person's
  // fail verdict on a passed run is in the category but owed
  // nothing). The clause states the difference on the line itself,
  // in every form the line takes (the status sentences below and
  // the heartbeat forms all build on this one owedWords).
  // Each part of the decomposition stands exactly while its own
  // count is non-zero (issue #1052): the first form gated the whole
  // clause on the rerun part, so a zero still-to-run printed with
  // equal billing ("the 0 out of date or not run yet, and 12 that
  // failed…") while a zero rerun suppressed the clause entirely
  // and left a standing still-to-run part unnamed. Every owed row
  // lands in one part or the other (still-to-run, or the rerun
  // difference), so while anything is owed at least one part
  // stands; at zero owed the plain form stands alone.
  const stillToRun = counts.notrun + counts.stale;
  const rerunCount = counts.owed - stillToRun;
  const owedParts = [
    stillToRun ? `the ${stillToRun} out of date or not run yet` : null,
    rerunCount ? `${rerunCount} that failed and will be run again` : null,
  ].filter((p): p is string => p !== null);
  const owedWords = owedParts.length
    ? `${counts.owed} owed a run — ${owedParts.join(", and ")}`
    : `${counts.owed} owed a run`;
  // The running case's plain-words purpose rides the watcher line
  // (issue #1042): the case's name alone can be catalogue jargon
  // ("Cut into a 2D rig"), and the row that explains it may sit in a
  // closed fold screens away. The purpose is the payload row's own
  // words — the catalog action's about, carried by coverage — and
  // it stands as its own sentence after the owed words, only while
  // the watcher is on the case.
  const actPurpose = activity && (activity.kind === "running" || activity.kind === "reviewing")
    ? actRow?.purpose
    : null;
  const purposeClause = actPurpose ? ` ${actPurpose}` : "";
  const status: { key: string; sentence: string; stuck?: string; noWatcher?: boolean } =
    !counts.owed
      ? { key: "complete", sentence: "Nothing is waiting to run — every case has a current result." }
      : activity && (activity.kind === "running" || activity.kind === "reviewing")
        ? activity.since && Date.now() - Date.parse(activity.since) > STUCK_MS
          ? {
              key: "blocked",
              stuck: actName,
              sentence: `The watcher has been ${actVerb} ${actName} since ${when(activity.since)} — it looks stuck.${purposeClause}`,
            }
          : {
              key: "running",
              sentence: `The watcher is ${actVerb} ${actName} now · ${owedWords}.${purposeClause}`,
            }
        : data.watcher
          ? { key: "waiting", sentence: `The watcher is waiting for a quiet moment · ${owedWords}.` }
          : data.simulated
            ? { key: "waiting", sentence: `${owedWords}.` }
            : { key: "blocked", noWatcher: true, sentence: `${owedWords}, but no smoke watcher is running on this PC.` };
  const practice = data.simulated ? " Practice — nothing here ran on a PC." : "";
  const still = stillToRun;
  const allClear = !counts.eyes && !counts.failed && !still && !counts.cantrun;
  const verdictPrefix = allClear ? "All clear — " : "Not proven yet — ";
  const verdictClause = allClear
    ? `${counts.passed} of ${counts.total} cases passing`
    : `${counts.passed} of ${counts.total} passing`;
  // The bar's colour key rides the verdict line's own words
  // (issue #1048): the two warn-orange segments — needs a look
  // solid, out of date woven — are told apart by weave alone, and
  // the key's only other home is the results head's partition
  // line, which C1's order puts a full screen below the bar
  // whenever the review node stands. A separate legend line in
  // Status would break C2; the verdict line is C2 furniture and
  // its wording is free — the round-5 owed clause's precedent.
  // The key is completed (issue #1050): green and red stood keyed
  // nowhere on the collapsed screen — the drawer's chips pair
  // each category with its dot, but the chips are not rendered
  // until the drawer opens. The sentence now names every segment
  // that stands, each clause standing while its segment stands —
  // the oranges' own condition, generalised — in the one sentence.
  // The greys complete it (issue #1052): skipped and can't-run
  // render as segments told apart by opacity alone (the same grey
  // at .55 and .3), and round 7's rule stopped one segment short
  // of them — in a state where only skipped stood among the minor
  // segments, no clause named the grey sliver at the bar's end,
  // and had the four named counts all been zero the key sentence
  // would have been empty under a standing segment. The clauses
  // ride in bar order, under the same standing condition; the
  // second grey's clause names the opacity difference the first
  // one's words cannot.
  const barKeyClauses = [
    counts.passed ? "green is passed" : null,
    counts.failed ? "red is failed" : null,
    counts.look ? "solid orange is needs a look" : null,
    counts.stale ? "woven orange is out of date" : null,
    counts.skipped ? "grey is skipped" : null,
    counts.cantrun ? "pale grey is can't run" : null,
  ].filter((c): c is string => c !== null);
  const barKey = barKeyClauses.length
    ? ` In the bar, ${barKeyClauses.join("; ")}.`
    : "";
  // The still-to-run clause names its frame (issue #1050): the
  // figure is the owed set's not-run + out-of-date part, and the
  // clause says so — "22 still to run of the 32 owed" — instead of
  // standing as a second headline number a reader must reconcile
  // against the watcher line's list by reverse-engineering it. The
  // clause replaces the old segment in place; no line is added.
  const verdictRest = allClear
    ? `${counts.eyes ? ` · ${counts.eyes} need your eyes` : ""}.${practice}${barKey}`
    : `${counts.eyes ? ` · ${counts.eyes} need your eyes` : ""}${still ? ` · ${still} still to run of the ${counts.owed} owed` : ""}.${practice}${barKey}`;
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
      const verb = activity.kind === "running" ? "running" : "judging";
      const stuck = !!activity.since && Date.now() - Date.parse(activity.since) > STUCK_MS;
      text = stuck
        ? `Watcher: ${verb} ${actName} — started ${when(activity.since)} · ${owedWords}.${purposeClause}`
        : `Watcher: ${verb} ${actName} now · ${owedWords}.${purposeClause}`;
      warn = stuck && counts.owed > 0;
    } else if (activity && activity.kind === "waiting") {
      // The wait names its cause when the record carries one (issue
      // #1039): the watch's own plain words for its blocker, so a
      // wait of hours says what kept resetting the gate instead of
      // only naming the posture. A record without a reason (an older
      // watch, or the gate counting down) reads exactly as before.
      const cause = activity.reason ? ` · ${activity.reason}` : "";
      text = lastRunAt
        ? `Watcher: waiting for a quiet moment${cause} · last case ran ${when(lastRunAt)} · ${owedWords}.`
        : `Watcher: waiting for a quiet moment${cause} · no case has run yet · ${owedWords}.`;
      warn = counts.owed > 0 && longAgo;
    } else {
      text = lastRunAt
        ? `Watcher: last case ran ${when(lastRunAt)} · ${owedWords}.`
        : `Watcher: no case has run yet · ${owedWords}.`;
      warn = counts.owed > 0 && longAgo;
    }
    // No checkout named on the watcher line (C2: the code line is
    // out of Status) — the watcher's code stays in the record's
    // watcher-lock details, where bookkeeping lives.
    heartbeat = { text, warn };
  }
  const watcherLine = status.key === "blocked"
    ? status.noWatcher
      ? `${status.sentence} Start it with: dd smoke --watch`
      : status.sentence
    : heartbeat?.text ?? status.sentence;
  const watcherWarn = status.key === "blocked" || !!heartbeat?.warn;
  const total = counts.total;
  const segWidth = (n: number) => (total ? `${(n / total) * 100}%` : "0%");

  return (
    <div className="smoke-surface">
      <SmokeUiContext.Provider value={ui}>
        <header ref={topAreaRef} className={`smoke-toparea${topOpen ? "" : " collapsed"}`}>
          <div className="row between smoke-toparea-bar">
            {/* No eyebrow here (issue #1039): the header title 40px
                above already says "Smoke", and the locality claim the
                old "proof on this PC" eyebrow gestured at is carried
                with real provenance by the results head's checkout
                line. The row holds only the button C6 sanctions. */}
            <button
              type="button"
              className="btn small-btn ghost"
              aria-expanded={topOpen}
              onClick={toggleTop}
            >
              {topOpen ? "Collapse" : "Expand"}
            </button>
          </div>
          {/* The bar stands in both states (issue #1027): the
              watcher line, the verdict line and the one combined
              bar are the collapsed area's whole content — the
              fields below them are what the collapse folds away. */}
          <p className={`smoke-watcher-line${watcherWarn ? " warn" : ""}`}>
            {heartbeat && !watcherWarn ? (
              // The watcher-alive dot: the surface's one magenta
              // element, shown only while a living watcher stands
              // behind the line (never on a warning line, never in
              // practice mode, where there is no heartbeat). The
              // gate is watcherWarn itself (issue #1036): the line
              // used to check only the blocked form, so the dot
              // breathed on amber warning lines too — the line
              // saying "alive" and "looks stalled" at once.
              <span className="smoke-watcher-dot" aria-hidden="true" />
            ) : null}
            {watcherLine}
          </p>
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
            {/* The aggregate bar pattern (design §3): coloured
                segments for the states with a result — passed,
                failed, needs a look, out of date — and the
                uncompleted remainder as the empty track. Not run
                yet is that remainder (issue #1039): it renders no
                segment, so the track itself is its share. Skipped
                and can't-run keep their segments; they were not
                in the charge. */}
            {CATEGORIES.filter((cat) => cat.key !== "notrun").map((cat) => (
              <div
                key={cat.key}
                className={cat.seg}
                style={{ width: segWidth(counts[cat.key]) }}
              />
            ))}
          </div>
          {topOpen ? (
            <>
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
            </>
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
