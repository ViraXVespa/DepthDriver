// The studio's one state table (rebuild design §§3–4): every state the app
// renders resolves through here — its canonical word and its meaning, which
// is the only thing that picks a colour. A component names a state key; it
// never picks a colour and never coins a word. A state not in this table
// does not ship; a new state enters this table first, with its word, its
// meaning, and the decisions it changes (design rule E2).
//
// tone is a meaning, not a colour: ok / warn / fail / run / unknown map to
// the --ok / --warn / --fail / --run / --unknown tokens in studio.css, and
// badges wear the tint form of their meaning. Brand gold is not a tone:
// it is the maker's mark (the primary action, the current place), never a
// state.
import { h } from "./ui.js";

export const STATES = {
  // The canonical vocabulary (design §4).
  waiting: { word: "Waiting", tone: "unknown" },
  running: { word: "Running", tone: "run" },
  // The Smoke page's one-glance status (issue #581): the run as a
  // whole is Complete when nothing is owed a run, and Blocked when
  // work is owed but nothing can move it — no watcher running, or one
  // case holding the watcher past the stuck threshold. The decisions
  // they change: Complete turns the page to its results; Blocked puts
  // the remedy at the top of the page instead of a count.
  complete: { word: "Complete", tone: "ok" },
  blocked: { word: "Blocked", tone: "fail" },
  queued: { word: "Queued", tone: "run" },
  done: { word: "Done", tone: "ok" },
  did_not_pass: { word: "Did not pass", tone: "fail" },
  stopped: { word: "Stopped", tone: "fail" },
  cancelled: { word: "Cancelled", tone: "unknown" },
  needs_ok: { word: "Needs your OK", tone: "warn" },
  needs_look: { word: "Needs a look", tone: "warn" },
  out_of_date: { word: "Out of date", tone: "warn" },
  not_run: { word: "Not run yet", tone: "unknown" },
  couldnt_judge: { word: "Couldn't judge", tone: "unknown" },
  unknown: { word: "Unknown", tone: "unknown" },
  passed: { word: "Passed", tone: "ok" },
  failed: { word: "Failed", tone: "fail" },
  approved: { word: "Approved", tone: "ok" },
  rejected: { word: "Rejected", tone: "fail" },
  practice: { word: "Practice", tone: "warn" },
  not_connected: { word: "Not connected", tone: "fail" },
  // Reader states a list can be in (design §7.11): said on the row's face,
  // with the reason beside them — never bookkeeping dressed as a state.
  skipped: { word: "Skipped", tone: "unknown" },
  // A smoke case a person has given their eyes (design §7.5, issue
  // #561): it has left the needs-eyes queue for the Reviewed pool. The
  // decision it changes: the case stops asking for a look.
  reviewed: { word: "Reviewed", tone: "ok" },
  // A smoke case parked as a known issue (issue #622): its problem is
  // understood and filed on an attached GitHub issue, so it has left
  // the needs-eyes queue for the Known issues pool until the fix lands
  // or it is un-parked. The decision it changes: the case stops asking
  // for a look — for now, and on the record of the issue that owns it.
  known_issue: { word: "Known issue", tone: "unknown" },
  cant_run: { word: "Can't run", tone: "unknown" },
  // In-progress work on a step or subject: under way, not yet a verdict.
  in_progress: { word: "In progress", tone: "run" },
  not_started: { word: "Not started", tone: "unknown" },
  // A Coverage slot's states (design §7.9): the slot is Empty until a
  // subject stands in it (then it is In progress, above), and Sent once
  // one made here has gone to the game. They enter the table here, with
  // their words, before the Coverage page renders them (rule E2).
  empty: { word: "Empty", tone: "unknown" },
  sent: { word: "Sent", tone: "ok" },
};

// Data keys the backend and the saved records use, resolved to the one
// canonical state above. Bookkeeping keys (interrupted, no-prompt,
// workflow-only, uncovered, not-wired) are NOT states (design §4): they
// resolve to the reader state they leave the case in, and their detail
// belongs in a note inside the record, never in the badge word.
const ALIASES = {
  pass: "passed", fail: "failed",
  pending: "needs_ok",
  error: "stopped", lost: "stopped",
  unjudged: "couldnt_judge",
  stale: "out_of_date",
  never: "not_run",
  missing: "cant_run", "not-wired": "cant_run",
  interrupted: "not_run", "no-prompt": "not_run",
  uncovered: "not_run", "workflow-only": "passed",
  flagged: "needs_look",
  skeleton: "unknown",
};

export function stateOf(key) {
  const k = STATES[key] ? key : ALIASES[key];
  return k ? { key: k, ...STATES[k] } : { key: "unknown", ...STATES.unknown };
}

export const stateWord = (key) => stateOf(key).word;
export const stateTone = (key) => stateOf(key).tone;

// A badge: the canonical word in its meaning's tint. Never tappable
// (design §6) — it is a display, so it renders as a span, always.
export function badge(key, word, cls) {
  const s = stateOf(key);
  return h("span", { class: `badge tone-${s.tone}` + (cls ? " " + cls : "") }, word || s.word);
}

// Job statuses are their own small vocabulary on the wire; each one is a
// canonical state here (a job that ran and failed its checks "Did not
// pass" — design §3 — which is not the same word as a case's "Failed").
const JOB_KEYS = {
  queued: "queued", running: "running", done: "done", failed: "did_not_pass",
  error: "stopped", cancelled: "cancelled", lost: "stopped",
};
export const jobStateKey = (status) => JOB_KEYS[status] || "unknown";

// Fit is a property, not a case state (design §3): it renders in words
// with its consequence, coloured only where a decision turns on it.
// A fit claim with no measured size behind it is not rendered at all.
export function fitWords(fit) {
  if (!fit) return null;
  if (fit.level === "fits") return { word: "Fits", tone: null };
  if (fit.level === "tight") return { word: "Tight — runs, some work moves to the CPU", tone: "warn" };
  if (fit.level === "no") return { word: "Doesn't fit", tone: "fail" };
  return null;
}
