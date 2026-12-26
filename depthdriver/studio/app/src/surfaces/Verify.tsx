// Verify — "let me clear what only a human can confirm" (design
// §7.12, DD #762).
//
// Route: "/verify". The page is the remaining work: the project's
// unmarked workflows, step actions and step kinds, grouped and
// folded, plus the setups whose workflow file is missing and the
// plan items waiting on hardware — counted in the totals, named
// below the groups, with nothing to run until there is something
// to run. Confirming writes through POST /status, so the Build
// list updates and the check leaves this list.
//
// The header is one line and its bar — "128 of 396 marked" over a
// single proportion — and nothing else on the page restates those
// numbers. Reports are a line, not a card. The honest-limits line
// stands visible, its full list one fold below. Search is a
// first-class control — labelled, clearable, carrying its own
// result count — pinned above the list, outside the redrawn
// region. Rows are deltas: title, the one special thing as the
// row's only prose, a link that runs it, then It works / It's
// broken; the generic instruction is said once, at the top of the
// first group. Marking broken opens the capture sheet, and the
// confirmation says where the mark landed.

import { useMemo, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { PinRequired } from "../api";
import { useToast } from "../shell/toast";
import {
  fetchJudgeInfo, fetchSubjects, fetchVerify, postMark,
  type VerifyPayload, type VerifyRow,
} from "./judge-api";

// The one instruction, said once at the top of the first group —
// never repeated per row.
const INSTRUCTION = "Open a group, run each one, look at the result, then say if it worked.";

// The honest limit of a mark, in the design's words, always visible.
const LIMITS = "A mark means it ran and looked right when someone ran it — it is not approval of the art.";

// Plan rows speak plainly: the first clause only on the row, the
// full text one tap away in the row's own fold.
const firstClause = (t: string): string => (String(t || "").split(/ \(|\. /)[0] ?? "").trim();

// The chain kind an action belongs to, for finding a step that uses
// a kind. Mirrors the backend's one-entry alias the legacy page
// kept; used only to place a link — a miss costs the row its link,
// never a count.
const kindOfAction = (a: string): string => (a === "pixel" ? "pixelate" : a);

const btnBase =
  "flex min-h-[var(--tap)] cursor-pointer items-center justify-center rounded-ctl px-4 font-semibold disabled:cursor-default disabled:opacity-50";

function Sheet({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center sm:items-center" role="dialog" aria-modal="true" aria-label={title}>
      <button type="button" aria-label="Close" className="absolute inset-0 cursor-pointer border-0 bg-black/60" onClick={onClose} />
      <div className="relative max-h-[88vh] w-full max-w-[520px] overflow-y-auto rounded-sheet bg-panel p-4 shadow-sheet">
        <p className="t-title my-1">{title}</p>
        {children}
      </div>
    </div>
  );
}

/** A group's progress summary (§7.12): its name, its own marked
 * share in words, and the same single-proportion fill underneath. */
function GroupSummary({ name, marked, total, fallbackCount }: {
  name: string;
  marked?: number;
  total?: number;
  fallbackCount: number;
}) {
  const pct = total ? Math.round((100 * (marked ?? 0)) / total) : 0;
  return (
    <span className="block flex-1">
      <span className="font-semibold">
        {total !== undefined ? `${name} · ${marked ?? 0} of ${total} marked` : `${name} · ${fallbackCount} to mark`}
      </span>
      {total !== undefined && (
        <span className="mt-1 block h-[6px] overflow-hidden rounded-badge bg-line" aria-hidden="true">
          <span className="block h-full bg-ok" style={{ width: `${pct}%` }} />
        </span>
      )}
    </span>
  );
}

export function Verify() {
  const { show } = useToast();
  const queryClient = useQueryClient();
  // The page keeps up on its own (the family's live beat, as on
  // Build, Coverage and Model setups): a mark landing from elsewhere
  // moves the count on the open page without a refresh by hand.
  const verifyQuery = useQuery({ queryKey: ["verify"], queryFn: fetchVerify, refetchInterval: 30000 });
  const subjectsQuery = useQuery({ queryKey: ["judge-subjects"], queryFn: fetchSubjects });
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchJudgeInfo, retry: false });
  const data: VerifyPayload | undefined = verifyQuery.data;
  const subjects = subjectsQuery.data ?? [];
  const info = infoQuery.data;

  // Search, the open groups, and the broken-capture's target all
  // live outside the redrawn list, so a mark landing never moves
  // what the person typed or folded (the legacy page's rule).
  const [filterText, setFilterText] = useState("");
  const [openGroups, setOpenGroups] = useState<Set<string>>(new Set());
  const [touchedGroups, setTouchedGroups] = useState<Set<string>>(new Set());
  const [brokenRow, setBrokenRow] = useState<VerifyRow | null>(null);
  const [brokenNote, setBrokenNote] = useState("");
  const [landed, setLanded] = useState<string | null>(null);

  const fail = (e: unknown) =>
    show(e instanceof Error ? e.message : "That didn't go through.", "failed");

  const mark = useMutation({
    mutationFn: postMark,
    onError: fail,
  });

  const markWorking = (row: VerifyRow) => {
    mark.mutate(
      { scope: row.scope, key: row.key, state: "working" },
      {
        onSuccess: () => {
          show("Marked working", "done");
          setLanded(null);
          void queryClient.invalidateQueries({ queryKey: ["verify"] });
        },
      },
    );
  };

  const markBroken = () => {
    if (!brokenRow) return;
    if (!brokenNote.trim()) {
      show("Say what went wrong first.", "attention");
      return;
    }
    const row = brokenRow;
    mark.mutate(
      { scope: row.scope, key: row.key, state: "broken", note: brokenNote.trim() },
      {
        onSuccess: () => {
          // The confirmation says where the mark landed (§7.12).
          setLanded("On the Build list as Broken");
          show("Marked broken — on the Build list as Broken", "done");
          setBrokenRow(null);
          setBrokenNote("");
          void queryClient.invalidateQueries({ queryKey: ["verify"] });
        },
      },
    );
  };

  const firstSubjectOfType = (t: string): string | null =>
    subjects.find((x) => x.type === t)?.id ?? null;

  /** A link that takes you to run the thing (§7.12): a workflow
   * opens its setup; an action or a kind opens a step that uses
   * it, on a subject of the step's type. When the project has no such
   * subject yet there is no step to open, and the row honestly
   * carries no link. The destinations are the current studio's —
   * the SPA's subject, step and Build surfaces have not landed. */
  const linkOf = (row: VerifyRow): { href: string; words: string } | null => {
    if (row.scope === "workflows") return { href: "/app/setups", words: "Open the setup" };
    if (row.scope === "actions") {
      const [t, st] = row.key.split("/");
      const sid = t ? firstSubjectOfType(t) : null;
      return sid && st ? { href: `/app/subject/${sid}/step/${st}`, words: "Open a step that uses this" } : null;
    }
    if (row.scope === "kinds" && info) {
      for (const [t, list] of Object.entries(info.steps)) {
        for (const st of list || []) {
          if (!(st.actions || []).some((a) => kindOfAction(a) === row.key)) continue;
          const sid = firstSubjectOfType(t);
          return sid ? { href: `/app/subject/${sid}/step/${st.id}`, words: "Open a step that uses this" } : null;
        }
      }
    }
    return null;
  };

  const groups = useMemo(() => {
    if (!data) return { groups: [] as { name: string; rows: VerifyRow[] }[], shownCount: 0 };
    const q = filterText.trim().toLowerCase();
    const shown = q
      ? data.pending.filter((row) =>
          [row.title, row.about, row.how, row.group].join(" ").toLowerCase().includes(q))
      : data.pending;
    const out: { name: string; rows: VerifyRow[] }[] = [];
    for (const row of shown) {
      const g = out.find((x) => x.name === row.group);
      if (g) g.rows.push(row);
      else out.push({ name: row.group, rows: [row] });
    }
    return { groups: out, shownCount: shown.length };
  }, [data, filterText]);

  if (verifyQuery.isPending) return <p className="p-2 text-ink-2">Loading the list…</p>;
  if (!data) {
    if (verifyQuery.error instanceof PinRequired) return <p className="p-2 text-ink-2">Loading the list…</p>;
    return (
      <div className="rounded-card border border-line bg-panel p-4 shadow-card">
        <p className="t-title my-1">The list could not be read.</p>
        <p className="text-ink-2">
          {verifyQuery.error instanceof Error ? verifyQuery.error.message : "The studio could not be read."}
        </p>
        <button type="button" className={`${btnBase} mt-3 bg-panel-2 text-ink`} onClick={() => void verifyQuery.refetch()}>
          Try again
        </button>
      </div>
    );
  }

  const pct = data.total ? Math.round((100 * data.checked) / data.total) : 0;
  const groupList = groups.groups;
  const isOpen = (name: string, i: number): boolean =>
    touchedGroups.has(name) ? openGroups.has(name) : i === 0;
  const toggleGroup = (name: string, open: boolean) => {
    setTouchedGroups((prev) => new Set(prev).add(name));
    setOpenGroups((prev) => {
      const next = new Set(prev);
      if (open) next.add(name);
      else next.delete(name);
      return next;
    });
  };

  const rowCard = (row: VerifyRow) => {
    const link = linkOf(row);
    return (
      <div key={`${row.scope}/${row.key}`} className="rounded-card border border-line bg-panel p-3 shadow-card">
        <div className="flex flex-wrap items-start gap-2">
          <div className="min-w-0 flex-1">
            <p className="my-0 font-bold">{row.title}</p>
            {row.note ? <p className="t-small my-1">{row.note}</p> : null}
            {link ? (
              <p className="t-small my-1">
                <a href={link.href} className="text-brand">{link.words}</a>
              </p>
            ) : null}
            {(row.about || row.specs) && (
              <details>
                <summary className="t-small flex min-h-[var(--tap)] cursor-pointer items-center text-ink-2">More</summary>
                {row.about ? <p className="t-small my-1">{row.about}</p> : null}
                {row.specs ? <p className="t-small my-1">{row.specs}</p> : null}
              </details>
            )}
          </div>
        </div>
        <div className="mt-1 flex gap-2">
          <button type="button" className={`${btnBase} flex-1 bg-ok text-bg`} disabled={mark.isPending} onClick={() => markWorking(row)}>
            It works
          </button>
          <button
            type="button"
            className={`${btnBase} flex-1 bg-fail text-bg`}
            onClick={() => { setBrokenRow(row); setBrokenNote(""); }}
          >
            It&apos;s broken
          </button>
        </div>
      </div>
    );
  };

  const wordsOnlyRow = (row: { key: string; title: string; about: string }) => {
    const clause = firstClause(row.about);
    return (
      <div key={row.key} className="rounded-card border border-line bg-panel p-3 shadow-card">
        <p className="my-0 font-bold">{row.title}</p>
        {row.about ? <p className="t-small my-1">{clause}</p> : null}
        {row.about && clause !== row.about && (
          <details>
            <summary className="t-small flex min-h-[var(--tap)] cursor-pointer items-center text-ink-2">More</summary>
            <p className="t-small my-1">{row.about}</p>
          </details>
        )}
      </div>
    );
  };

  return (
    <div>
      {/* Search: pinned above the list, outside the redrawn region,
          its result count on the control itself. */}
      <div className="sticky z-10 -mx-1 bg-bg px-1 py-2" style={{ top: "calc(var(--header-h) + var(--banner-h))" }}>
        <div className="flex items-end gap-2">
          <label className="min-w-0 flex-1">
            <span className="t-small text-ink-2">Find in the list</span>
            <input
              type="text"
              className="mt-1 min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-2 text-ink"
              value={filterText}
              onChange={(e) => setFilterText(e.target.value)}
            />
          </label>
          <span className="t-small flex-none pb-3 text-ink-2" role="status">
            {groups.shownCount} of {data.total}
          </span>
          <button
            type="button"
            className={`${btnBase} flex-none bg-panel-2 text-ink`}
            disabled={!filterText}
            onClick={() => setFilterText("")}
          >
            Clear
          </button>
        </div>
      </div>

      {/* The header: one line + its bar, and nothing else on the
          page restates those numbers. */}
      <div className="rounded-card border border-line bg-panel p-3 shadow-card">
        <p className="t-display my-1">{data.checked} of {data.total} marked</p>
        <div className="h-[10px] overflow-hidden rounded-badge bg-line" role="img" aria-label={`${data.checked} of ${data.total} marked`}>
          <div className="h-full bg-ok" style={{ width: `${pct}%` }} />
        </div>
      </div>

      <p className="my-2">
        <Link to="/feedback" className="text-brand">
          {data.new_reports ? `${data.new_reports} new report${data.new_reports === 1 ? "" : "s"} →` : "No new reports →"}
        </Link>
      </p>

      <p className="t-small my-2">{LIMITS}</p>
      {data.notProven.length > 0 && (
        <details className="rounded-card border border-line bg-panel p-3 shadow-card">
          <summary className="flex min-h-[var(--tap)] cursor-pointer items-center font-semibold">What these checks do not prove</summary>
          <ul className="t-small my-1 pl-4">
            {data.notProven.map((t) => <li key={t}>{t}</li>)}
          </ul>
        </details>
      )}

      {landed && (
        <p className="t-small my-2 rounded-ctl border border-line bg-panel-2 px-3 py-2" role="status">
          Marked broken — {landed}.
        </p>
      )}

      <div className="mt-3 flex flex-col gap-3">
        {data.pending.length === 0 ? (
          <div className="rounded-card border border-line bg-panel p-3 shadow-card">
            <p className="my-1">All marked — nothing left to mark.</p>
            <a href="/app/build" className={`${btnBase} mt-2 bg-panel-2 text-ink no-underline`}>See the Build list</a>
          </div>
        ) : groups.shownCount === 0 ? (
          <div className="rounded-card border border-line bg-panel p-3 shadow-card">
            <p className="my-1 text-ink-2">Nothing left to mark matches that search.</p>
          </div>
        ) : (
          <div className="grid items-start gap-3 lg:grid-cols-2">
            {groupList.map((g, i) => {
              const prog = data.groups[g.name];
              return (
                <details
                  key={g.name}
                  className="rounded-card border border-line bg-panel p-3 shadow-card"
                  open={isOpen(g.name, i)}
                  onToggle={(e) => toggleGroup(g.name, (e.currentTarget as HTMLDetailsElement).open)}
                >
                  <summary className="flex min-h-[var(--tap)] cursor-pointer items-center">
                    <GroupSummary name={g.name} marked={prog?.marked} total={prog?.total} fallbackCount={g.rows.length} />
                  </summary>
                  {i === 0 && <p className="t-small my-1 text-ink-2">{INSTRUCTION}</p>}
                  <div className="mt-2 flex flex-col gap-2">{g.rows.map(rowCard)}</div>
                </details>
              );
            })}
          </div>
        )}

        {/* Missing workflow files: counted in the totals, but there
            is nothing to run — words only, no buttons, folded. */}
        {data.missing.length > 0 && (
          <details className="rounded-card border border-line bg-panel p-3 shadow-card">
            <summary className="flex min-h-[var(--tap)] cursor-pointer items-center font-semibold">
              Missing workflow files · {data.missing.length}
            </summary>
            <p className="t-small my-1 text-ink-2">
              These setups are counted in the totals, but there is no saved workflow file to run yet. Save the file
              and the setup becomes a check to run — there is no button here.
            </p>
            <div className="mt-2 flex flex-col gap-2">{data.missing.map(wordsOnlyRow)}</div>
          </details>
        )}

        {/* Waiting on hardware: last, folded, buttonless, plain
            about why. */}
        {data.plan.length > 0 && (
          <details className="rounded-card border border-line bg-panel p-3 shadow-card">
            <summary className="flex min-h-[var(--tap)] cursor-pointer items-center font-semibold">
              Waiting on hardware · {data.plan.length}
            </summary>
            <p className="t-small my-1 text-ink-2">
              Needs the real hardware to run or confirm. Confirm it by updating the plan in the repo — there is
              no button here.
            </p>
            <div className="mt-2 flex flex-col gap-2">{data.plan.map(wordsOnlyRow)}</div>
          </details>
        )}
      </div>

      {/* Marking broken opens the capture sheet: the legacy mark
          sheet's broken half — what went wrong, in the person's own
          words, is required before the mark can land. */}
      {brokenRow && (
        <Sheet title={brokenRow.title} onClose={() => setBrokenRow(null)}>
          {brokenRow.how ? <p className="t-small text-ink-2">{brokenRow.how}</p> : null}
          <p className="t-small my-1">It ran but the result was wrong, or it failed. Say what went wrong.</p>
          <label className="mt-2 block">
            <span className="t-small text-ink-2">Add a note</span>
            <textarea
              className="mt-1 w-full rounded-ctl border border-line bg-panel-2 p-2 text-ink"
              rows={3}
              value={brokenNote}
              onChange={(e) => setBrokenNote(e.target.value)}
              placeholder="What happened?"
              autoFocus
            />
          </label>
          <div className="mt-3 flex flex-col gap-2">
            <button type="button" className={`${btnBase} bg-fail text-bg`} disabled={mark.isPending} onClick={markBroken}>
              It&apos;s broken
            </button>
            <button type="button" className={`${btnBase} border-0 bg-transparent text-ink-2`} onClick={() => setBrokenRow(null)}>
              Close
            </button>
          </div>
        </Sheet>
      )}
    </div>
  );
}
