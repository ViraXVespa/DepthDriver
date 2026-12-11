// Shared words and small pieces for the Smoke surface: the studio's
// one state table (ported from the old tree's states.js — the words
// and tones are the reader language every surface speaks), the
// relative-time and duration wording, and the context that carries
// the surface's mutation handlers and item-view settings down to the
// records, the review node and the View.

import { createContext, useContext } from "react";
import { personFailNote } from "./categories";
import type { SmokeNote, SmokeRow } from "./types";

// The reader states (states.js, in full). A reader state is the
// word a surface shows for a machine fact — a coverage state, a
// workflow's run state, a queue position — and the tone is its
// meaning: ok (a good outcome), warn (attention), fail (a failure),
// run (in progress), unknown (not known or not applicable). The
// category words the header shows are these same entries.
export const STATES: Record<string, { word: string; tone: string }> = {
  passed: { word: "Passed", tone: "ok" },
  workflow_only: { word: "Passed (workflow only)", tone: "ok" },
  never: { word: "Never run", tone: "unknown" },
  interrupted: { word: "Interrupted", tone: "warn" },
  fail: { word: "Failed", tone: "fail" },
  stale: { word: "Out of date", tone: "warn" },
  skipped: { word: "Skipped", tone: "unknown" },
  missing: { word: "Not available", tone: "unknown" },
  not_wired: { word: "Not wired up", tone: "unknown" },
  no_prompt: { word: "No prompt recorded", tone: "warn" },
  unjudged: { word: "Unjudged", tone: "warn" },
  needs_look: { word: "Needs a look", tone: "warn" },
  out_of_date: { word: "Out of date", tone: "warn" },
  not_run: { word: "Not run yet", tone: "run" },
  cant_run: { word: "Can't run", tone: "unknown" },
};

export function Badge({ state }: { state: string }) {
  const s = STATES[state] || { word: state, tone: "unknown" };
  return <span className={"badge tone-" + s.tone}>{s.word}</span>;
}

const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

// Spelled out, never a locale's all-numeric form: "12/6/2026" reads
// as two different days on different sides of the Atlantic (audit
// F13) — the old page's `when`, carried across.
export function when(ts: string | number | null | undefined): string {
  if (!ts) return "";
  const d = typeof ts === "number" ? new Date(ts * 1000) : new Date(ts);
  if (isNaN(d.getTime())) return "";
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return Math.round(s / 60) + " min ago";
  if (s < 86400) return Math.round(s / 3600) + " h ago";
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}

// A run's wall time in the smallest true words: under a minute it is
// seconds, under an hour minutes, and past that hours with the
// minutes that are left (issue #697).
export function duration(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !isFinite(seconds)) return "—";
  const total = Math.round(seconds);
  if (total < 60) return `${total} s`;
  if (total < 3600) return `${Math.floor(total / 60)} min`;
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  return m ? `${h} h ${m} min` : `${h} h`;
}

// Plain words for a machine key: underscores become spaces and the
// first letter is capitalised — the fallback wording wherever a
// catalogue word is missing.
export function human(name: string): string {
  const spaced = String(name).replaceAll("_", " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

// The face a case's category wears on the View's tiles and the
// browser's rows: the state word, plus a qualifier naming the
// record that put the case where it stands — the same precedence the
// old page used (a resurfaced park first, then the mesh
// corroboration's stand, the VL review's, a flag, an unjudged run).
// The person-fail qualifier (#849) rides first among the fail
// reasons: the case is in Failed on a person's note, and the tile
// says so.
export function faceQualifier(row: SmokeRow): string {
  if (personFailNote(row)) return "person fail";
  if (row.known && row.known.parked && row.known.resurfaced) return "known issue closed";
  const e = row.entry;
  if (e && e.review && e.review.corroboration) {
    const cs = e.review.corroboration.state;
    if (cs === "flagged") return "mesh corroboration: mismatch";
    if (cs === "unverified") return "mesh corroboration: unproven";
    if (cs === "not_run") return "mesh corroboration: not run";
  }
  if (e && e.review && e.review.outcome === "fail") return "VL review failed";
  if (e && e.review && e.review.outcome === "unparseable") return "VL review couldn't judge this";
  // A flag's author, when the flags are one author's (issue #1058):
  // every outstanding flag the review follow-up's names the machine
  // ("VL review flagged" — the idiom already names that actor
  // above); a person's flag among them keeps the bare word, whose
  // natural reading is the person's act, and a person's objection
  // must not hide behind the machine's name.
  if ((row.flagged || 0) > 0)
    return (row.vl_flagged || 0) >= (row.flagged || 0) ? "VL review flagged" : "flagged";
  if (row.state === "unjudged") return "unjudged";
  return "";
}

// What the couldn't-judge qualifier means and what happens next,
// for the face (issue #1036): the fold's own explanation — the
// review model's reply held no three Yes/No answers, so no verdict
// could be read from it — and the remedy, which differs by the
// run's currency: a current run stands in Needs a look for a
// person; a superseded one is answered by the re-run the case is
// already owed. Keyed on the qualifier itself, so the note can
// never stand under a different qualifier's words.
export function faceQualifierNote(row: SmokeRow): string {
  if (faceQualifier(row) !== "VL review couldn't judge this") return "";
  return row.entry_current
    ? "The review model's reply held no three Yes/No answers, so no verdict could be read from it — this case needs a person's look."
    : "The review model's reply held no three Yes/No answers, so no verdict could be read from it — the re-run this case is owed will ask again.";
}

// The surface's verbs, provided once at the route and read by every
// record, tile and review item below it.
export interface ItemViewSettings {
  layout: "side" | "stack";
  refs: boolean;
  equalSize: boolean;
}

export interface SmokeUi {
  itemView: ItemViewSettings;
  setItemView(patch: Partial<ItemViewSettings>): void;
  toast(message: string, voice?: "done" | "attention" | "failed"): void;
  /** Post a note; resolves with the server's records when it lands. */
  saveNote(
    row: SmokeRow,
    text: string,
    flagged: boolean,
    opts?: { groupLabel?: string },
  ): Promise<{ note: SmokeNote; notes: SmokeNote[] } | null>;
  editNote(row: SmokeRow, note: SmokeNote, text: string): Promise<void>;
  resolveNote(row: SmokeRow, note: SmokeNote, resolution: string): Promise<void>;
  deleteNote(row: SmokeRow, note: SmokeNote): Promise<void>;
  flagCase(row: SmokeRow): Promise<void>;
  skipCase(row: SmokeRow): Promise<void>;
  reviewCase(row: SmokeRow): Promise<void>;
  /** The group acts: skip or review a whole review group at once. */
  skipGroup(rows: SmokeRow[]): Promise<void>;
  reviewGroup(rows: SmokeRow[]): Promise<void>;
  /**
   * Save one note to every member of a group (the note names the
   * group); with words, the note is also the review of all of them
   * (#693's group rule) and the group advances. Resolves false when
   * the save failed and the form should keep its words.
   */
  noteGroup(rows: SmokeRow[], text: string, flagged: boolean, groupLabel: string): Promise<boolean>;
  attachKnown(row: SmokeRow, number: number, title: string): Promise<void>;
  detachKnown(row: SmokeRow, number: number): Promise<void>;
  parkKnown(row: SmokeRow): Promise<void>;
  unparkKnown(row: SmokeRow): Promise<void>;
  /** Open a case in the review node (from a View tile or the browser). */
  openInReview(row: SmokeRow): void;
  /** Is the review node currently standing on this case? */
  reviewingCaseId: string | null;
  /**
   * The case the watcher is on right now, by case id (issue #1042):
   * its row carries the "Running now" marker and a closed fold
   * holding it names the marker on its header, so the case the
   * watcher line names is findable in the browse. Null when the
   * watcher is not on a case.
   */
  runningCaseId: string | null;
  /** Whether the watcher is running or reviewing that case. */
  runningCaseKind: "running" | "reviewing" | null;
}

export const SmokeUiContext = createContext<SmokeUi | null>(null);

export function useSmokeUi(): SmokeUi {
  const ui = useContext(SmokeUiContext);
  if (!ui) throw new Error("Smoke surface used outside its provider");
  return ui;
}
