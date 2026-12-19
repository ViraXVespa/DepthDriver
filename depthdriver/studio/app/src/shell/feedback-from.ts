// Where a feedback report is filed from. The report surface stands
// on its own route (surfaces/Feedback.tsx), so the place she was is
// carried to it by the shell: AppShell remembers the last route that
// was not the report surface itself, params included, and the
// surface reads it back on arrival. The legacy sheet opened over
// the page and read the page itself; the app's surface is a place
// of its own, so the route is passed through — the pass-through the
// surface's own header names.

export interface FeedbackFrom {
  pathname: string;
  subjectId: string | null;
  stepId: string | null;
}

const KEY = "dd.feedbackFrom";

export function rememberFeedbackFrom(from: FeedbackFrom): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(from));
  } catch {
    // No storage (a privacy mode, say): the surface falls back to
    // its own route, as it did before the carry.
  }
}

export function readFeedbackFrom(): FeedbackFrom | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as FeedbackFrom;
    return typeof parsed?.pathname === "string" ? parsed : null;
  } catch {
    return null;
  }
}
