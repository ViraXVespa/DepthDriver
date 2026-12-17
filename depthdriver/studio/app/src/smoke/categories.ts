// The Smoke surface's one population, bucketed once — the port of
// the old page's smoke_categories.js, semantics unchanged, so every
// number this surface shows (the header's verdict line, the combined
// bar's segments, the category toggles, the review queue's pools and
// the View that follows this set) is counted from the same rows
// through the one bucketing defined here, and the numbers reconcile
// by construction (design §7.11, §13 rule 3). One amendment rides on
// the port, ruled on issue #849 and in force on this surface from
// its first day: a person's outstanding note on a passed case is her
// fail verdict — see personFailNote below. A second amendment,
// issue #2005: the port no longer derives that verdict (or her
// flag) from the notes itself — both surfaces read the coverage
// layer's one accounting off the row, after the port's hand-mirrored
// copy let the two surfaces' Known-issues pools split.

import type { SmokeNote, SmokeRow } from "./types";

// The states a case is owed a run in — the smoke CLI's own default
// selection (OWED in depthdriver/smoke/cli.py), which is the set the
// watcher works through: never run, stale, failed, interrupted, or a
// run that recorded no prompt. A skipped case is in none of them: it
// was set aside on purpose, with its reason on its row, and is not in
// line for anything.
export const OWED_STATES = ["never", "stale", "fail", "interrupted", "no-prompt"];

export function reviewNeedsLook(row: SmokeRow): boolean {
  const e = row.entry;
  return !!(
    row.entry_current &&
    e &&
    e.review &&
    (e.review.outcome === "fail" || e.review.outcome === "unparseable")
  );
}

// The note authors that are not a person: the VL review's follow-up
// flag and the mesh corroboration's backed claim. The names are the
// backend's — smoke/review.py owns them (its AUTHOR and
// CORROBORATION_AUTHOR) — and the smoke payload carries them
// (payload.machine_authors, read from review.py where the payload
// is built, issue #1861), so this surface reads them from the
// payload it already fetches and no frontend source transcribes
// them (issue #2300): a rename in review.py alone changes what the
// pages treat as a machine author. Any other note in the store was
// left by a person at the page — that is the store's whole
// population of authors. The disposition read below and the record's
// corroboration marks read these names; whose note counts as a
// person's verdict or flag is not judged here at all — the coverage
// layer's accounting judges it, once, where the payload is built
// (see personFailNote below).
//
// Until a payload carrying the names has been read — and on a
// payload from before the field — no name stands here: the reads
// below simply never match a machine author, so nothing is
// classified as a machine's on an invented name, and the standings
// the coverage layer's accounting carries on the rows are
// untouched.
export interface MachineAuthors {
  vl_flag: string;
  corroboration: string;
}

let machineAuthors: MachineAuthors | null = null;

export function setMachineAuthors(names: MachineAuthors | null | undefined): void {
  machineAuthors =
    names && typeof names.vl_flag === "string" && typeof names.corroboration === "string"
      ? { vl_flag: names.vl_flag, corroboration: names.corroboration }
      : null;
}

export const vlFlagAuthor = (): string | null => machineAuthors?.vl_flag ?? null;
export const corroborationAuthor = (): string | null =>
  machineAuthors?.corroboration ?? null;
export const isMachineAuthor = (by: string | null | undefined): boolean =>
  !!by &&
  machineAuthors !== null &&
  (by === machineAuthors.vl_flag || by === machineAuthors.corroboration);

// A person's verdict on a passed run (issue #849): an outstanding
// (never-resolved) note a person left on a case whose current run
// the checkers passed IS her verdict on that run — the case stands
// as failed on her word, in the Reviewed pool (the note is the
// review record), and the coverage figure counts it with the person
// as its source. The rule is read-time: notes written before it
// existed take effect the moment the payload reads them, and the
// deliberate close-out remains the escape — resolving the note
// restores the case's machine standing.
//
// The verdict is the backend's one accounting (coverage.person_fail),
// read off the row (row.person_fail) — this surface does not soften
// it (issue #918) and no longer re-derives it from the notes: the
// port's hand-mirrored derivation is what let this surface's pools
// split from the old page's (issue #2005), so both surfaces now
// read the one derivation the payload carries. What the accounting
// judges: the verdict is the words — a note with no words is not a
// verdict — a wordless flag says "needs another look" (issue #693),
// and it is the flag, counted on the row, that queues the case in
// categoryOf below. And the verdict is a verdict on one run: the
// note must snapshot the run that now stands (its time and
// fingerprint against the entry's), so a note written on a
// superseded run does not fail the fresh one — it rides forward
// only as what it also is, a flag if it was flagged, asking for a
// look at the new evidence. (A stale case is decided before any of
// this is read — see categoryOf.)
export function personFailNote(row: SmokeRow): SmokeNote | null {
  return row.person_fail ?? null;
}

// ---- person flags (issue #1691) ------------------------------------------------
// A person's unresolved flag parks its case: the flag is her word
// that the case has had her look and waits on the disposition the
// burn-down owes it, so the queue stands it down into the Flagged
// pool until the flag is dispositioned — resolving the flag is
// what returns the case, and un-flagging or removing it lifts the
// park the same way. Like her verdict above, the flag is the
// coverage layer's one accounting (coverage.person_flag), read off
// the row (row.person_flag) — one derivation for both surfaces
// (issue #2005). What the accounting judges: a person-flag is an
// outstanding flagged note (flagged, never resolved) whose author
// is a person: not the VL review's and not the mesh corroboration's
// (the machines' flags are the review follow-up's own work list and
// keep queueing), and — stricter than the verdict's author test —
// not an unattributed flag, which names nobody whose look the
// queue would be repeating. Unlike her verdict, a flag is not
// about one run — flags are keyed to the case and ride forward over
// its runs (issue #646) — so the park stands on every run the case
// makes until the flag is dispositioned.
export function personFlagNote(row: SmokeRow): SmokeNote | null {
  return row.person_flag ?? null;
}

// The one bucketing. A row lands in exactly one category, in this
// order: a failure is a failure even when it is also flagged; then
// out of date — staleness is decided before any flag is read,
// because a stale case's evidence is superseded: whatever its last
// run did, it is owed a run, not a review, and its flags ride
// forward on its records to the fresh run (issue #646); then a
// person's fail verdict on a passed run (#849); then a flag (a
// person's outstanding flagged note, or the VL review's on the
// current run) or a run the checkers could not judge needs a look
// before it can count as passed; then passed; the declared states
// (skipped, can't run) stand as themselves; everything left has not
// run yet in any way that counts.
export type CategoryKey =
  | "passed"
  | "failed"
  | "look"
  | "stale"
  | "notrun"
  | "skipped"
  | "cantrun";

export function categoryOf(row: SmokeRow): CategoryKey {
  if (row.state === "fail") return "failed";
  if (row.state === "stale") return "stale";
  if (personFailNote(row)) return "failed";
  if ((row.flagged || 0) > 0 || reviewNeedsLook(row) || row.state === "unjudged")
    return "look";
  if (row.state === "pass" || row.state === "workflow-only") return "passed";
  if (row.state === "skipped") return "skipped";
  if (row.state === "missing" || row.state === "not-wired") return "cantrun";
  return "notrun";
}

// The categories, in the order the header shows them: the word is
// the reader state (the studio's one state table), the tone is its
// meaning (the chip's dot wears it, and the bar's segment where the
// category has one), and `seg` is the bar segment's class. "Not run
// yet" wears the run tone on its chip, but in the bar it has no
// segment: it is the uncompleted remainder, the empty track (design
// §3, issue #1039) — its `seg` names the class it would wear and is
// not rendered.
export const CATEGORIES: { key: CategoryKey; word: string; tone: string; seg: string }[] = [
  { key: "passed", word: "Passed", tone: "ok", seg: "seg-ok" },
  { key: "failed", word: "Failed", tone: "fail", seg: "seg-fail" },
  { key: "look", word: "Needs a look", tone: "warn", seg: "seg-warn" },
  { key: "stale", word: "Out of date", tone: "warn", seg: "seg-stale" },
  { key: "notrun", word: "Not run yet", tone: "run", seg: "seg-run" },
  { key: "skipped", word: "Skipped", tone: "unknown", seg: "seg-skip" },
  { key: "cantrun", word: "Can't run", tone: "unknown", seg: "seg-cant" },
];

// The categories with a current result — what the Completed action
// selects. A stale case has a result (an old one); a not-run, skipped
// or can't-run case has none that counts.
export const COMPLETED_CATEGORIES: CategoryKey[] = ["passed", "failed", "look", "stale"];

// ---- the review queue's two questions (issue #561) ---------------------------
// A category says what a case IS; the queue asks what it still needs.
// A case in the failed or needs-a-look categories still needs eyes
// unless one of six records says otherwise, all carried on the row
// from the payload: a person's review of the current run (it has had
// eyes — it belongs to the Reviewed pool), the coverage layer's
// proof boundary (row.proof_failed: the failure is machine-proven and
// never needed eyes — it stands in the Reviewed pool on that proof),
// a person's fail verdict on a passed run (#849: the note is the
// review record), a known-issue park (issue #622: its problem is
// understood and filed — it stands in the Known issues pool while
// the attached issue tracks the fix), a person's unresolved flag
// (issue #1691: she has already given the case her look and it
// waits on the disposition the burn-down owes it — it stands in
// the Flagged pool, out of the queue, until the flag is
// dispositioned), or a disposition (issue #695:
// the current run's objection was already answered with a verdict on
// record — it stands in the Dispositioned pool until its re-run
// lands). The counts and the verdict line read these same predicates,
// so the header's numbers and the bands' contents can never disagree.
// A stale case stands in none of the pools, whatever its records say
// (issue #646): the bucketing puts it in Out of date before any flag
// or record is read, so it is in neither the failed nor the
// needs-a-look category the pools split. Its review, skip and park
// records are snapshots of the superseded run and stop speaking when
// the fresh run lands (the notes layer's rule); its outstanding
// flags, keyed to the case, count again then.

const EYES_CATEGORIES: CategoryKey[] = ["failed", "look"];
export const needsEyes = (row: SmokeRow): boolean =>
  EYES_CATEGORIES.includes(categoryOf(row)) &&
  !row.review &&
  !row.proof_failed &&
  !personFailNote(row) &&
  !isParked(row) &&
  !isDispositioned(row) &&
  !personFlagNote(row);
export const inReviewed = (row: SmokeRow): boolean =>
  EYES_CATEGORIES.includes(categoryOf(row)) &&
  (!!row.review || !!row.proof_failed || !!personFailNote(row));

// ---- known issues (issue #622) ------------------------------------------------
// A case's known-issue record rides on the row (row.known): the
// GitHub issues attached to its current run, and the park — the stamp
// that takes it out of the active queue while an attached issue
// tracks its fix. The payload also reads each attached issue's state
// where the page data is built, and a parked case with an attached
// issue read as closed is RESURFACED: the park no longer holds, and
// the case is back in the queue for a fresh look at the fix. Parking
// is a queue state, not a category — the partition above is untouched
// (a parked case still counts in its category, Failed included); the
// queue's split of the failed/look categories gains its third pool
// here (and its fourth at person flags, below, and its fifth at
// dispositions): eyes + reviewed + known + flagged + dispositioned
// = failed + look.
export const knownResurfaced = (row: SmokeRow): boolean =>
  !!(row.known && row.known.parked && row.known.resurfaced);
export const isParked = (row: SmokeRow): boolean =>
  !!(row.known && row.known.parked) && !knownResurfaced(row);
export const inKnown = (row: SmokeRow): boolean =>
  EYES_CATEGORIES.includes(categoryOf(row)) &&
  isParked(row) &&
  !row.review &&
  !row.proof_failed &&
  !personFailNote(row) &&
  !personFlagNote(row);

// ---- the Flagged pool (issue #1691) --------------------------------------------
// The queue's split of the failed/look categories gains its fourth
// pool here: a case standing on a person's unresolved flag. The
// flag outranks the known-issue park beside it (inKnown above
// stands down for it) — her standing word on the case is the
// reason it rests, whichever fix is also tracked — and it stands
// below the Reviewed pool's facts: a case that has had eyes, a
// proven failure, or her worded verdict on this run rests there
// instead, as it always has. A dispositioned case carries no
// outstanding flag by construction (the disposition read requires
// the queue's flags resolved), so the two pools never contend.
export const inFlagged = (row: SmokeRow): boolean =>
  EYES_CATEGORIES.includes(categoryOf(row)) &&
  !!personFlagNote(row) &&
  !row.review &&
  !row.proof_failed &&
  !personFailNote(row);

// ---- dispositions (issue #695) ------------------------------------------------
// A case whose current run is already dispositioned does not keep
// asking for eyes. The signal is deliberately narrow, because the
// store carries no machine-readable disposition kind: the current
// run is dispositioned when the VL review's flag note for THIS run —
// the note the review step adds, authored "VL review", snapshotting
// the run it judged, matched by run time and fingerprint — carries a
// resolution, and the entry's standing review is not newer than that
// resolution (a forced re-review after the resolve is a fresh
// objection, not a dispositioned one). Two guards keep the stand-down
// honest: a flagged note still outstanding — anyone's, a person's own
// open question above all — keeps the case in the queue whatever was
// resolved beside it; and the disposition is a snapshot of its run
// like every queue record, so a fresh run carries none and queues on
// its own merits.
export function dispositionOf(row: SmokeRow): { at: string; by: string | null; text: string } | null {
  const e = row.entry;
  if (!e || !row.entry_current) return null;
  for (const n of row.notes || []) {
    if (n.by !== vlFlagAuthor() || !n.flagged || !n.resolution || typeof n.resolution !== "object")
      continue;
    const run = n.run || ({} as SmokeNote["run"]);
    if (!run || run.at !== e.at || run.fingerprint !== e.fingerprint) continue;
    const review = e.review || {};
    if (review.at && n.resolution.at && review.at > n.resolution.at) continue;
    return n.resolution;
  }
  return null;
}

export const isDispositioned = (row: SmokeRow): boolean =>
  !!dispositionOf(row) && !((row.flagged || 0) > 0);
export const inDispositioned = (row: SmokeRow): boolean =>
  EYES_CATEGORIES.includes(categoryOf(row)) &&
  isDispositioned(row) &&
  !isParked(row) &&
  !row.review &&
  !row.proof_failed &&
  !personFailNote(row);

// The review queue's working order (issues #561, #582): the cases
// that need eyes, unskipped first in the order the payload carries
// them, then the skipped ones in the order they were skipped — a
// skip sends a case to the back of the queue, and the last skipped
// sits last. The review mode works this order, the browser lists it,
// and the groupings are formed over it, so there is one queue order
// anywhere on the surface.
export function reviewQueue(rows: SmokeRow[]): SmokeRow[] {
  const eyes = rows.filter(needsEyes);
  return [
    ...eyes.filter((r) => !r.skip),
    ...eyes
      .filter((r) => r.skip)
      .sort((a, b) => String(a.skip?.at).localeCompare(String(b.skip?.at))),
  ];
}

// The header's counts, from the one bucketing: one count per category
// (they sum to `total`), the queue's split of the failed/look
// categories (eyes + reviewed + known + flagged + dispositioned =
// failed + look), the watcher's owed count, and the Queued figure
// (issue #604): the still-to-run subset of the partition — Not run
// yet + Out of date — counted from the same bucketing, so it can
// never disagree with the category counts it is drawn from, and a
// failed case is never in it.
export interface SmokeCounts {
  total: number;
  eyes: number;
  reviewed: number;
  known: number;
  flagged: number;
  dispositioned: number;
  owed: number;
  queued: number;
  passed: number;
  failed: number;
  look: number;
  stale: number;
  notrun: number;
  skipped: number;
  cantrun: number;
}

export function smokeCounts(rows: SmokeRow[]): SmokeCounts {
  const c: SmokeCounts = {
    total: rows.length,
    eyes: 0,
    reviewed: 0,
    known: 0,
    flagged: 0,
    dispositioned: 0,
    owed: 0,
    queued: 0,
    passed: 0,
    failed: 0,
    look: 0,
    stale: 0,
    notrun: 0,
    skipped: 0,
    cantrun: 0,
  };
  for (const r of rows) {
    const cat = categoryOf(r);
    c[cat] += 1;
    if (cat === "notrun" || cat === "stale") c.queued += 1;
    if (needsEyes(r)) c.eyes += 1;
    if (inReviewed(r)) c.reviewed += 1;
    if (inKnown(r)) c.known += 1;
    if (inFlagged(r)) c.flagged += 1;
    if (inDispositioned(r)) c.dispositioned += 1;
    if (OWED_STATES.includes(r.state)) c.owed += 1;
  }
  return c;
}
