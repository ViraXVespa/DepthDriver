// The Smoke page's one population, bucketed once — shared machinery.
//
// Every number the Smoke surfaces show — the header's verdict line,
// the combined bar's segments, the category toggles, the review
// queue's bands, and the browse view that follows this set (issues
// #582/#584) — is counted from the same rows through the one
// bucketing defined here, so the numbers reconcile by construction
// (design §7.11, §13 rule 3). A row lands in exactly one category, in
// this order: a failure is a failure even when it is also flagged;
// then out of date — staleness is decided before any flag is read,
// because a stale case's evidence is superseded: whatever its last
// run did, it is owed a run, not a review, and its flags ride
// forward on its records to the fresh run (issue #646); then, on a
// case the checks passed, a person's worded note is her verdict on
// that run and the case stands failed on it (personFailOf below,
// issue #849); then a flag (a person's outstanding flagged note, or
// the VL review's on the current run) or a run the checkers could
// not judge needs a look before it can count as passed; then passed;
// the declared states (skipped, can't run) stand as themselves;
// everything left has not run yet in any way that counts.
//
// The categories ARE the page's accounting (issue #581): their counts
// partition the case set — they sum to the total, with no overlaps
// and no remainder hiding in a second definition. The older Completed
// (has a current run) and Queued chips overlapped the buckets — a
// failed case counted in both — so they are not categories:
// Completed and Everything survive only as select/deselect actions
// over these categories (see below). Queued survives differently
// (issue #604 — Vira's ruling: "there should still be a Queued… It
// should just actually show things that are waiting to be run"): as
// a cross-cutting figure counted FROM the partition — the cases in
// Not run yet + Out of date, the still-to-run subset — never as an
// eighth bucket, so it adds nothing to the total and absorbs nothing
// from Failed. It is not the watcher's owed set either: the watcher
// also re-runs failed, interrupted and no-prompt cases (OWED_STATES
// below), and that wider work list stays the watcher's own count, in
// the heartbeat and the one-glance status, worded as what is owed.

// The states a case is owed a run in — the smoke CLI's own default
// selection (OWED in depthdriver/smoke/cli.py), which is the set the
// watcher works through: never run, stale, failed, interrupted, or a
// run that recorded no prompt. A skipped case is in none of them: it
// was set aside on purpose, with its reason on its row, and is not in
// line for anything.
export const OWED_STATES = ["never", "stale", "fail", "interrupted", "no-prompt"];

export function reviewNeedsLook(row) {
  const e = row.entry;
  return !!(row.entry_current && e && e.review
    && (e.review.outcome === "fail" || e.review.outcome === "unparseable"));
}

// The one bucketing. Its keys are the category keys below. The
// stale test stands above the flag test on purpose (issue #646): a
// stale row's entry was recorded under a shape of the case that no
// longer stands, so nothing about that run — not its failure, not
// its flags — is a judgement still owed. (A fresh failure is never
// misread as stale: the coverage layer only calls a run stale when
// its fingerprint is not the case's current one, and a `fail` state
// is by construction a current run's verdict.) The flags themselves
// are not lost: they live on the case's notes, keyed to the case,
// and when the fresh run lands they count again — against evidence
// that is actually current.
// ---- person fails (issue #849) ------------------------------------------------
// A person's worded note on a case the checks passed is her verdict
// on that run: the case stands failed on her words — in the Failed
// band, the Reviewed pool, and the failed count — while its run
// state stays pass, because the machine's record is not rewritten
// by a person's judgement. The verdict is read from the row, where
// the coverage layer's one accounting (coverage.person_fail) put it
// when the payload was built: this surface does not re-derive it
// from the notes, and neither does the SPA — the two surfaces read
// the one derivation, so their pools cannot split on it (issue
// #2005; the SPA's hand-mirrored copy is what let them). What the
// accounting judges: the verdict is the words — any unresolved note
// a person wrote, flagged or not (the notes she had already written
// as plain comments count the same), on the run that now stands
// passed. A wordless flag is not a verdict — flagging says "needs
// another look" (issue #693) — and neither is a machine's note: the
// VL review's and the mesh corroboration's notes keep their own
// standings. Resolving the note is the deliberate close-out: the
// verdict lifts and the machine standing is all that remains. And
// the verdict speaks for the run the note was written on: a fresh
// run is judged on its own merits, and the note rides forward only
// as a flag, if it was flagged.
export function personFailOf(row) {
  return row.person_fail || null;
}

// ---- person flags (issue #1691) ------------------------------------------------
// A person's unresolved flag parks its case: the flag is her word
// that the case has had her look and waits on the disposition the
// burn-down owes it, so the queue stands it down into the Flagged
// pool until the flag is dispositioned — resolving the flag is what
// returns the case, and un-flagging or removing it lifts the park
// the same way. Like her verdict above, the flag is read from the
// row, where the coverage layer's one accounting (coverage.
// person_flag) put it when the payload was built — one derivation
// for both surfaces (issue #2005). What the accounting judges: a
// person-flag is an outstanding flagged note (flagged, never
// resolved) whose author is a person: not the VL review's and not
// the mesh corroboration's (the machines' flags are the review
// follow-up's own work list and keep queueing), and not an
// unattributed flag, which names nobody whose look the queue would
// be repeating. Unlike her verdict, a flag is not about one run —
// flags are keyed to the case and ride forward over its runs
// (issue #646) — so the park stands on every run the case makes
// until the flag is dispositioned.
export function personFlagOf(row) {
  return row.person_flag || null;
}

export function categoryOf(row) {
  if (row.state === "fail") return "failed";
  if (row.state === "stale") return "stale";
  if (personFailOf(row)) return "failed";
  if ((row.flagged || 0) > 0 || reviewNeedsLook(row) || row.state === "unjudged") return "look";
  if (row.state === "pass" || row.state === "workflow-only") return "passed";
  if (row.state === "skipped") return "skipped";
  if (row.state === "missing" || row.state === "not-wired") return "cantrun";
  return "notrun";
}

// The categories, in the order the header shows them: the word is the
// reader state (states.js), the tone is its meaning (the chip's dot
// and the bar's segment wear it), and `seg` is the bar segment's
// class. "Not run yet" wears the run tone — it is the queued share of
// the bar, the cases still waiting for the watcher.
export const CATEGORIES = [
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
export const COMPLETED_CATEGORIES = ["passed", "failed", "look", "stale"];

// ---- the review queue's two questions (issue #561) ---------------------------
// A category says what a case IS; the queue asks what it still needs.
// A case in the failed or needs-a-look categories still needs eyes
// unless one of six records says otherwise, all carried on the row
// from the payload: a person's review of the current run (it has had
// eyes — it belongs to the Reviewed pool), the coverage layer's
// proof boundary (row.proof_failed: the failure is machine-proven and
// never needed eyes — it stands in the Reviewed pool on that proof),
// a person's worded note on a passed run (issue #849: the note is
// her verdict — the case stands in the Reviewed pool as a person
// fail, and her verdict outranks a park or a disposition beside it),
// a known-issue park (issue #622: its problem is understood and
// filed — it stands in the Known issues pool while the attached
// issue tracks the fix), a person's unresolved flag (issue #1691:
// she has already given the case her look and it waits on the
// disposition the burn-down owes it — it stands in the Flagged
// pool, out of the queue, until the flag is dispositioned), or a
// disposition (issue #695: the current run's objection was already
// answered with a verdict on record — it stands in the
// Dispositioned pool until its re-run lands). The
// counts and the verdict line read these same predicates, so the
// header's numbers and the bands' contents can never disagree. A
// stale case stands in none of the pools, whatever its records say
// (issue #646): the bucketing puts it in Out of date before any flag
// or record is read, so it is in neither the failed nor the
// needs-a-look category the pools split — the eyes + reviewed +
// known + dispositioned reconciliation is untouched, and the case
// waits in the Out of date band for the run it is owed. Its review,
// skip and park records are snapshots of the superseded run and
// stop speaking when the fresh run lands (the notes layer's rule);
// its outstanding flags, keyed to the case, count again then.

const EYES_CATEGORIES = ["failed", "look"];
export const needsEyes = (row) => EYES_CATEGORIES.includes(categoryOf(row)) && !row.review && !row.proof_failed && !isParked(row) && !isDispositioned(row) && !personFailOf(row) && !personFlagOf(row);
export const inReviewed = (row) => EYES_CATEGORIES.includes(categoryOf(row)) && (!!row.review || !!row.proof_failed || !!personFailOf(row));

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
export const knownResurfaced = (row) => !!(row.known && row.known.parked && row.known.resurfaced);
export const isParked = (row) => !!(row.known && row.known.parked) && !knownResurfaced(row);
export const inKnown = (row) => EYES_CATEGORIES.includes(categoryOf(row)) && isParked(row) && !row.review && !row.proof_failed && !personFailOf(row) && !personFlagOf(row);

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
export const inFlagged = (row) => EYES_CATEGORIES.includes(categoryOf(row)) && !!personFlagOf(row) && !row.review && !row.proof_failed && !personFailOf(row);

// ---- dispositions (issue #695) ------------------------------------------------
// A case whose current run is already dispositioned does not keep
// asking for eyes. The burn-down and judging passes work the queue's
// objections to verdicts — a fault filed with its fix in flight, a
// fail judged on its take, a measurement overturning the flag — and
// record each verdict the store's own way: as the resolution on the
// flag the VL review raised against that run. The queue never read
// resolutions, so a dispositioned run went on standing in the queue
// on the strength of the review outcome on its entry, demanding
// fresh eyes on a run whose replacement was already scheduled.
//
// The signal is deliberately narrow, because the store carries no
// machine-readable disposition kind: a resolution is a free-text
// account ({at, by, text} — recording one at all requires the
// account of what addressed the flag, so a resolved flag IS a
// dispositioned flag, and the burn-down's category words live in
// the account's prose, not in any field a predicate could read
// without guessing). The current run is dispositioned when the VL
// review's flag note for THIS run — the note the review step adds,
// authored "VL review", snapshotting the run it judged, matched by
// run time and fingerprint, the identity flag_review itself uses —
// carries a resolution, and the entry's standing review is not
// newer than that resolution (a forced re-review after the resolve
// is a fresh objection, not a dispositioned one). Two guards keep
// the stand-down honest: a flagged note still outstanding — anyone's,
// a person's own open question above all — keeps the case in the
// queue whatever was resolved beside it; and the disposition is a
// snapshot of its run like every queue record, so a fresh run
// carries none and queues on its own merits. What has no signal is
// left standing: an unjudged-by-design case whose review passed
// raised no flag, so nothing in the store can stand it down — it
// waits for a person's review, as it always has.
// The note authors that are not a person: the VL review's follow-up
// flag and the mesh corroboration's backed claim. The names are the
// backend's — smoke/review.py owns them (its AUTHOR and
// CORROBORATION_AUTHOR) — and the smoke payload carries them
// (payload.machine_authors, read from review.py where the payload
// is built, issue #1861), so the page reads them from the payload
// it already fetches and no frontend source transcribes them (issue
// #2300): a rename in review.py alone changes what the page treats
// as a machine author. Until a payload carrying the names has been
// read — and on a payload from before the field — no name stands
// here: the disposition read below simply never matches a machine
// author, so nothing is classified as a machine's on an invented
// name, and the standings the coverage layer's accounting carries
// on the rows are untouched.
let machineAuthors = null;

export function setMachineAuthors(names) {
  machineAuthors =
    names && typeof names.vl_flag === "string" && typeof names.corroboration === "string"
      ? { vl_flag: names.vl_flag, corroboration: names.corroboration }
      : null;
}

export const vlFlagAuthor = () => (machineAuthors ? machineAuthors.vl_flag : null);
export const corroborationAuthor = () =>
  (machineAuthors ? machineAuthors.corroboration : null);

export function dispositionOf(row) {
  const e = row.entry;
  if (!e || !row.entry_current) return null;
  for (const n of row.notes || []) {
    if (n.by !== vlFlagAuthor() || !n.flagged
      || !n.resolution || typeof n.resolution !== "object") continue;
    const run = n.run || {};
    if (run.at !== e.at || run.fingerprint !== e.fingerprint) continue;
    const review = e.review || {};
    if (review.at && n.resolution.at && review.at > n.resolution.at) continue;
    return n.resolution;
  }
  return null;
}

export const isDispositioned = (row) => !!dispositionOf(row) && !((row.flagged || 0) > 0);
export const inDispositioned = (row) => EYES_CATEGORIES.includes(categoryOf(row)) && isDispositioned(row) && !isParked(row) && !row.review && !row.proof_failed && !personFailOf(row);

// The review queue's working order (issues #561, #582): the cases
// that need eyes, unskipped first in the order the payload carries
// them, then the skipped ones in the order they were skipped — a
// skip sends a case to the back of the queue, and the last skipped
// sits last. The review mode works this order, the browser lists it,
// and the groupings are formed over it, so there is one queue order
// anywhere on the page.
export function reviewQueue(rows) {
  const eyes = rows.filter(needsEyes);
  return [...eyes.filter((r) => !r.skip),
    ...eyes.filter((r) => r.skip)
      .sort((a, b) => String(a.skip.at).localeCompare(String(b.skip.at)))];
}

// The header's counts, from the one bucketing: one count per category
// (they sum to `total`), the queue's split of the failed/look
// categories (eyes + reviewed + known + flagged + dispositioned =
// failed + look), the watcher's owed count, and the Queued figure
// (issue #604): the still-to-run subset of the partition — Not run
// yet + Out of date — counted from the same bucketing, so it can
// never disagree with the category counts it is drawn from, and a
// failed case is never in it.
export function smokeCounts(rows) {
  const c = { total: rows.length, eyes: 0, reviewed: 0, known: 0, flagged: 0, dispositioned: 0, owed: 0, queued: 0 };
  for (const cat of CATEGORIES) c[cat.key] = 0;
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

// ---- the category selection ---------------------------------------------------
// Which categories are on show, as the page's filter state: null is
// the landing (the review queue — no category selection in force).
// Tapping a category enters the browse arrangement with that category
// alone; further taps toggle categories in and out; emptying the set
// returns to the landing. The Completed and Everything actions select
// their sets outright — tapping one again, while its set stands,
// deselects back to the landing. The selection lives here, not in a
// view, so the review view and the browse view that follow (issues
// #582/#584) read the same selection the header set.

let selection = null;

export const getSelection = () => selection;

export function toggleCategory(key) {
  if (!selection) selection = new Set([key]);
  else if (selection.has(key)) {
    selection.delete(key);
    if (!selection.size) selection = null;
  } else selection.add(key);
}

export function selectCategories(keys) {
  const next = new Set(keys);
  if (selection && next.size === selection.size
    && [...next].every((k) => selection.has(k))) selection = null;
  else selection = next;
}

export function clearSelection() {
  selection = null;
}

export const selectionMatches = (row) => !!selection && selection.has(categoryOf(row));
