// The watcher line's computation (issues #1042, #1052, #1039),
// moved out of the Smoke surface (issue #1066): the line itself
// leaves the Smoke page's banner and is relayed by the shell's
// page-top status indicator (the header ticker's popout), so the
// words are computed here, once, from the payload the surface
// already reads — the same rows, the same counts, the same
// sentences the banner carried. No second accounting: the owed
// figure and its decomposition are counted from the surface's
// one bucketing (smoke/categories.ts), exactly as the banner
// counted them.
//
// The line is ONE line: the blocked sentence when the watcher
// looks stuck or absent (it carries the remedy's words),
// otherwise the heartbeat's words, otherwise the status
// sentence. `warn` is the line's warning state (the blocked
// forms, or a heartbeat whose own rule warns); `alive` is the
// watcher-alive dot's gate — a living watcher's heartbeat
// stands behind the line and the line is not carrying a
// warning (issue #1036).

import type { SmokeCounts } from "./categories";
import type { SmokePayload, SmokeRow } from "./types";
import { when } from "./ui";

const STUCK_MS = 6 * 3600 * 1000;

// How many of the next owed cases the line names before it says how
// many follow. The order is the watcher's; the line stays readable
// when a whole catalogue is still owed.
const NEXT_SHOWN = 5;

const OUTCOME_WORDS: Record<string, string> = {
  pass: "passed",
  fail: "failed",
  unjudged: "ran with no verdict",
  interrupted: "was interrupted",
  blocked: "was blocked",
  skipped: "was skipped",
};

function joinNames(names: string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")}, and ${names[names.length - 1]}`;
}

// The next cases the watcher will run, in its order (issue #861).
// The case it is on right now is already named on the line, so it
// is not listed again as next.
function nextOwedClause(data: SmokePayload, skipCase: string | null): string {
  const items = (data.owed_next ?? []).filter((item) => item.case !== skipCase);
  if (!items.length) return "";
  const shown = items.slice(0, NEXT_SHOWN).map((item) => item.label || item.case);
  const more = items.length - shown.length;
  const names = more ? [...shown, `${more} more`] : shown;
  return ` Next owed: ${joinNames(names)}.`;
}

// The last case that finished, named with its outcome. The rows
// already carry the run and its verdict; the newest `at` is the
// one the line used to report as a time only.
function lastCompletedClause(rows: SmokeRow[]): string {
  const last = rows.reduce<SmokeRow | null>(
    (best, row) => (row.entry?.at && (best === null || row.entry.at > (best.entry?.at ?? ""))
      ? row
      : best),
    null,
  );
  const verdict = last?.entry?.verdict;
  if (!last?.entry || !verdict) return "";
  const outcome = OUTCOME_WORDS[verdict] ?? verdict;
  const name = last.label || last.case || "a case";
  return ` Last completed: ${name}, ${outcome}, ${when(last.entry.at)}.`;
}

export interface WatcherLine {
  text: string;
  warn: boolean;
  alive: boolean;
}

export function watcherLine(
  data: SmokePayload,
  rows: SmokeRow[],
  counts: SmokeCounts,
): WatcherLine {
  const activity = data.watcher?.activity ?? null;
  const actRow = activity?.case ? rows.find((r) => r.case === activity.case) : undefined;
  const actName = actRow?.label || activity?.label || activity?.case || "a case";
  // The watcher's activity kind is worded for display (issue
  // #1052): the payload kind stays "reviewing", but the word the
  // line prints for the machine's review pass is "judging" —
  // "Reviewing · N to go" is the person's own queue banner (issue
  // #698, ruled), and one verb was carrying two actors on one
  // screen. Every display of the kind — this line, the header
  // ticker, the row markers — maps through the same word.
  const actVerb = activity?.kind === "reviewing" ? "judging" : activity?.kind;
  // The owed figure and the verdict line's "still to run" count
  // two different sets (issue #1042): owed is the watcher's
  // working set (the OWED_STATES rows), still-to-run is the
  // category partition's not-run + out-of-date. The difference is
  // exactly the cases that failed and will be run again — owed
  // minus still-to-run, counted from the same bucketing, never
  // the failed category (a person's fail verdict on a passed run
  // is in the category but owed nothing). The clause states the
  // difference on the line itself, in every form the line takes.
  // Each part of the decomposition stands exactly while its own
  // count is non-zero (issue #1052): every owed row lands in one
  // part or the other, so while anything is owed at least one
  // part stands; at zero owed the plain form stands alone.
  const stillToRun = counts.notrun + counts.stale;
  const rerunCount = counts.owed - stillToRun;
  const owedParts = [
    stillToRun ? `the ${stillToRun} out of date or not run yet` : null,
    rerunCount ? `${rerunCount} that failed and will be run again` : null,
  ].filter((p): p is string => p !== null);
  const owedWords = owedParts.length
    ? `${counts.owed} owed a run — ${owedParts.join(", and ")}`
    : `${counts.owed} owed a run`;
  // The running case's plain-words purpose rides the line (issue
  // #1042): the case's name alone can be catalogue jargon, and
  // the row that explains it may sit in a closed fold screens
  // away. The purpose is the payload row's own words — the
  // catalog action's about, carried by coverage — and it stands
  // as its own sentence after the owed words, only while the
  // watcher is on the case.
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
  const lastRunAt = rows.reduce<string | null>(
    (last, r) => (r.entry?.at && (last === null || r.entry.at > last) ? r.entry.at : last),
    null,
  );
  const longAgo = !lastRunAt || Date.now() - Date.parse(lastRunAt) > STUCK_MS;
  // Next owed, in the watcher's order, and the last completed case
  // with its outcome (issue #861). Both ride every real-mode form
  // of the line. The case running now is already named, so the
  // next list starts after it.
  const onACase = !!(activity && (activity.kind === "running" || activity.kind === "reviewing"));
  const nextClause = nextOwedClause(data, onACase ? activity?.case ?? null : null);
  const doneClause = lastCompletedClause(rows);
  const settled = `${nextClause}${doneClause || " No case has run yet."}`;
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
      text += `${nextClause}${doneClause}`;
      warn = stuck && counts.owed > 0;
    } else if (activity && activity.kind === "waiting") {
      // The wait names its cause when the record carries one
      // (issue #1039): the watch's own plain words for its
      // blocker, so a wait of hours says what kept resetting the
      // gate instead of only naming the posture. A record without
      // a reason (an older watch, or the gate counting down)
      // names no blocker.
      const cause = activity.reason ? ` · ${activity.reason}` : "";
      text = `Watcher: waiting for a quiet moment${cause} · ${owedWords}.${settled}`;
      warn = counts.owed > 0 && longAgo;
    } else {
      text = `Watcher: ${owedWords}.${settled}`;
      warn = counts.owed > 0 && longAgo;
    }
    // No checkout named on the line (C2: the code line is out of
    // Status) — the watcher's code stays in the record's
    // watcher-lock details, where bookkeeping lives.
    heartbeat = { text, warn };
  }
  const text = status.key === "blocked"
    ? status.noWatcher
      ? `${status.sentence} Start it with: dd smoke --watch${nextClause}${doneClause}`
      : `${status.sentence}${nextClause}${doneClause}`
    : heartbeat?.text ?? status.sentence;
  const warn = status.key === "blocked" || !!heartbeat?.warn;
  return { text, warn, alive: !!heartbeat && !warn };
}
