// Feedback — the report sheet (rebuild design §7.14), kept in
// substance: location prefilled ("Where you were: …"), a plain
// statement of where reports go, kind selection as chips (§6 — never
// the primary button's dress), and one primary action. A report is a
// file in the project, never a message anywhere: nothing leaves the PC,
// and practice reports stay in practice mode.
//
// Below the sheet, the person's own filed reports (GET /feedback),
// newest first, with their seen state. Reports are read on Verify
// (§7.12) — the one place they're counted — so this list is worded as
// what it is: your reports, and whether they have been seen. Marking
// one seen is the list's own act, kept from the legacy page.
//
// Location: the header's bug button brings the person here from
// anywhere; the sheet's prefill names where she was, the way the
// legacy sheet derived it from the address — the shell remembers
// the route she came from (shell/feedback-from.ts) and the surface
// passes that route through the same mapping, subject and step
// included — and the backend stores its own plain-words line on
// the record besides, so a report still reads right if its subject
// is renamed later.

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouterState } from "@tanstack/react-router";
import { ApiFailure, PinRequired, fetchInfo } from "../api";
import { readFeedbackFrom } from "../shell/feedback-from";
import { useToast } from "../shell/toast";
import { fetchSubject } from "./make-api";
import {
  FEEDBACK_KINDS,
  SHEET_KINDS,
  dayWords,
  fetchFeedback,
  fileFeedback,
  markFeedbackSeen,
  type FeedbackReport,
  type SheetKind,
} from "./utility-api";

// The route in plain words (studio/feedback.py _feedback_where's
// map, the same one the legacy sheet used).
const ROUTE_WORDS: Record<string, string> = {
  "/": "Home",
  "/coverage": "Coverage",
  "/build": "Build",
  "/verify": "Verify",
  "/jobs": "Jobs",
  "/feedback": "Feedback",
  "/smoke": "Smoke",
  "/bench": "Benchmarks",
  "/hardware": "Hardware",
};

const UNLISTED = "not listed";
const WORDS_MAX = 2000;

function ReportCard({
  report,
  onSeen,
}: {
  report: FeedbackReport;
  onSeen: (r: FeedbackReport) => void;
}) {
  const seen = report.state === "seen";
  const kindMeta =
    FEEDBACK_KINDS[report.kind as keyof typeof FEEDBACK_KINDS];
  return (
    <article className="rounded-card border border-line bg-panel p-3 shadow-card">
      <div className="flex items-center justify-between gap-2">
        <p className="t-body my-0 font-semibold">
          {kindMeta ? kindMeta.label : report.kind}
        </p>
        {/* New / Seen are the report's own read state, not §4 state
            vocabulary — plain labels, never state badges. */}
        <span
          className={`t-micro rounded-badge bg-panel-2 px-2 py-1 ${seen ? "text-ink-2" : "text-warn"}`}
        >
          {seen ? "Seen" : "New"}
        </span>
      </div>
      <p className="t-small text-ink-2">
        {`${report.where || "the studio"} · ${dayWords(report.at)} · ${report.by || "no name"}`}
      </p>
      {report.kind === "checker-miss" && report.trait && (
        <p className="t-small my-0">
          {report.trait === UNLISTED
            ? "A problem the checklist does not list"
            : `Trait: ${report.trait_label || report.trait}`}
        </p>
      )}
      {report.kind === "checker-miss" && report.checker_said && (
        <p className="t-small text-ink-2">
          {`Checker said: ${report.checker_said}`}
        </p>
      )}
      <p className="t-body">{report.words}</p>
      {report.kind === "checker-miss" && report.layer && (
        <p className="t-small my-0">{`Fix belongs in: ${report.layer}`}</p>
      )}
      {report.kind === "checker-miss" && report.fix && (
        <p className="t-small my-0">{`Fix: ${report.fix}`}</p>
      )}
      {report.kind === "checker-miss" && report.reverified != null && (
        <p className="t-small my-0 text-ink-2">
          {report.reverified
            ? "Checked again after the fix: yes"
            : "Checked again after the fix: not yet"}
        </p>
      )}
      {seen ? (
        <p className="t-small my-0 text-ink-2">
          {`Seen by ${report.seen_by || "someone"}${report.seen_at ? ` · ${dayWords(report.seen_at)}` : ""}`}
        </p>
      ) : (
        <button
          type="button"
          onClick={() => onSeen(report)}
          className="min-h-[var(--tap)] w-full cursor-pointer rounded-ctl border border-line bg-panel-2 px-3 font-semibold text-ink"
        >
          Mark seen
        </button>
      )}
    </article>
  );
}

export function Feedback() {
  const queryClient = useQueryClient();
  const { show } = useToast();
  const pathname = useRouterState({
    select: (s) => s.location.pathname,
  });
  // Where she was, carried by the shell (shell/feedback-from.ts):
  // read once, on arrival — moving around this surface afterwards
  // must not rewrite the place the report is about.
  const [from] = useState(readFeedbackFrom);
  const fromSubjectQuery = useQuery({
    queryKey: ["subject", from?.subjectId],
    queryFn: () => fetchSubject(from?.subjectId ?? ""),
    enabled: !!from?.subjectId,
    retry: false,
  });
  const fromSubject = fromSubjectQuery.data;
  const where = from?.subjectId
    ? fromSubject
      ? [
          fromSubject.subject.name,
          from.stepId
            ? fromSubject.steps.find((x) => x.id === from.stepId)?.label
            : null,
        ]
          .filter(Boolean)
          .join(" › ")
      : "the studio"
    : (ROUTE_WORDS[from?.pathname ?? pathname] ?? "the studio");

  const feedbackQuery = useQuery({
    queryKey: ["utility", "feedback"],
    queryFn: fetchFeedback,
  });
  const infoQuery = useQuery({
    queryKey: ["info"],
    queryFn: fetchInfo,
    retry: false,
  });

  const [kind, setKind] = useState<SheetKind>("gap");
  const [words, setWords] = useState("");
  const [sending, setSending] = useState(false);
  const [saved, setSaved] = useState(false);

  if (feedbackQuery.isPending) {
    return <p className="t-body text-ink-2">Reading your reports…</p>;
  }
  if (feedbackQuery.isError) {
    if (feedbackQuery.error instanceof PinRequired) throw feedbackQuery.error;
    return (
      <p className="t-body text-fail">
        Your reports could not be read. Try again in a moment.
      </p>
    );
  }
  const data = feedbackQuery.data;
  if (!data) return null;

  const send = async () => {
    const text = words.trim();
    if (!text) {
      show("Write what is wrong first.", "attention");
      return;
    }
    setSending(true);
    try {
      await fileFeedback({
        kind,
        words: text,
        location: from?.subjectId
          ? {
              route: `/s/${from.subjectId}${from.stepId ? `/step/${from.stepId}` : ""}`,
              subject_id: from.subjectId,
              ...(from.stepId ? { step_id: from.stepId } : {}),
            }
          : { route: from?.pathname ?? pathname },
      });
      show("Thanks — saved in the project", "done");
      setWords("");
      setSaved(true);
      await queryClient.invalidateQueries({
        queryKey: ["utility", "feedback"],
      });
    } catch (err) {
      show(
        err instanceof ApiFailure || err instanceof Error
          ? err.message
          : "The report was not saved.",
        "failed",
      );
    } finally {
      setSending(false);
    }
  };

  const seen = async (r: FeedbackReport) => {
    try {
      await markFeedbackSeen(r.id);
      show("Marked seen", "done");
      await queryClient.invalidateQueries({
        queryKey: ["utility", "feedback"],
      });
    } catch (err) {
      show(
        err instanceof Error ? err.message : "That report was not marked.",
        "failed",
      );
    }
  };

  const misses = data.checker_misses ?? [];
  const missTotal = misses.reduce((n, m) => n + m.count, 0);

  return (
    <div className="flex flex-col gap-3">
      {/* The report sheet, standing as the page's first section: its
          anatomy is the sheet's (title, context line, body, one
          primary action). */}
      <section className="rounded-card border border-line bg-panel p-4 shadow-card">
        <p className="t-title my-0">Tell us what's wrong</p>
        <p className="t-small mt-1 text-ink-2">{`Where you were: ${where}`}</p>
        <p className="t-small text-ink-2">
          {infoQuery.data?.simulated
            ? "Practice mode — this stays in practice, it never reaches the real list."
            : "This stays in the project. Nothing is sent anywhere."}
        </p>

        <div className="mt-2 flex flex-col gap-2">
          {SHEET_KINDS.map((id) => {
            const k = FEEDBACK_KINDS[id];
            const on = kind === id;
            return (
              <button
                key={id}
                type="button"
                aria-pressed={on}
                onClick={() => setKind(id)}
                className={`min-h-[var(--tap)] cursor-pointer rounded-ctl border px-3 text-left ${
                  on
                    ? "border-transparent bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] font-bold text-primary-foreground"
                    : "border-line bg-panel-2 text-ink"
                }`}
              >
                <b>{k.label}</b>
                {` — ${k.about}`}
              </button>
            );
          })}
        </div>

        <label className="mt-3 flex flex-col gap-1">
          <span className="t-small font-semibold">What happened?</span>
          <textarea
            rows={4}
            maxLength={WORDS_MAX}
            value={words}
            onChange={(e) => {
              setWords(e.target.value);
              setSaved(false);
            }}
            placeholder="What is missing, wrong, or could be better?"
            className="rounded-ctl border border-line bg-panel px-3 py-2 text-ink"
          />
        </label>

        <button
          type="button"
          disabled={sending}
          onClick={() => void send()}
          className="mt-3 min-h-[var(--tap)] w-full cursor-pointer rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-primary-foreground disabled:opacity-50"
        >
          Send the report
        </button>
        {saved && (
          <p className="t-small mb-0 text-ink-2">
            It is in the project, with where you were, so whoever builds next
            can find it. It stands in your reports below.
          </p>
        )}
      </section>

      <section className="rounded-card border border-line bg-panel p-3 shadow-card">
        <p className="t-body my-0 text-ink-2">
          {data.reports.length
            ? `${data.reports.length} report${data.reports.length === 1 ? "" : "s"} you have filed, newest first. These stay in the project — nothing here is sent anywhere. Reports are read on Verify, where they are counted.`
            : "No reports yet. When something is missing or wrong, tell us from any screen and it lands here."}
        </p>
      </section>

      {misses.length > 0 && (
        <details className="rounded-card border border-line bg-panel px-3 shadow-card">
          <summary className="t-body flex min-h-[var(--tap)] cursor-pointer items-center font-semibold">
            {`Checker misses by trait — ${missTotal} miss${missTotal === 1 ? "" : "es"}`}
          </summary>
          <div className="pb-3">
            <p className="t-small text-ink-2">
              How often the checker was wrong, per trait. Flagging a miss
              never changes a mark.
            </p>
            <ul className="t-small my-0">
              {misses.map((m) => (
                <li key={m.trait}>
                  <b>
                    {m.trait === UNLISTED
                      ? "Not listed in the checklist"
                      : m.label || m.trait}
                  </b>
                  {` — missed ${m.count} time${m.count === 1 ? "" : "s"}`}
                </li>
              ))}
            </ul>
          </div>
        </details>
      )}

      {data.reports.length > 0 && (
        <div className="flex flex-col gap-3">
          {data.reports.map((r) => (
            <ReportCard key={r.id} report={r} onSeen={(rep) => void seen(rep)} />
          ))}
        </div>
      )}
    </div>
  );
}
