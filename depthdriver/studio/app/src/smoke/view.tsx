// The results area (issue #853; corrected spec on #890, C1/C3/C4):
// the surface's standing catalogue — every case and what it made,
// whether or not anything is owed, where the smoke results are
// actually viewed. It is never labelled "View" (C1). The top area's
// category selection filters it; its cases group by method or by
// model behind the one toggle (C3), and its items carry the same
// review surface as the review node (C4). The pools — the bands'
// resting places (reviewed, known, flagged, dispositioned, out of
// date), folded away — close the page below it.

import { useState } from "react";
import {
  CATEGORIES, categoryOf, inDispositioned, inFlagged, inKnown, inReviewed, knownResurfaced, smokeCounts,
} from "./categories";
import { inputView } from "./media";
import {
  CaseRow, CompareCell, KIND_ORDER, KIND_WORD, SUPERSEDED_NOTE, StandingAsk, askKey, kindOf,
  modelOf, reviewAskOf, sharedInputsOf, supersededNote, type RegistryShape,
} from "./record";
import type { GroupBy } from "./review";
import { allRows, type SmokePayload, type SmokeRow } from "./types";
import { useSmokeUi } from "./ui";

// ---- comparison groups -------------------------------------------------------------
// Cases in one method whose definitions ask the same thing the same
// way stand side by side: the shared ask and given pictures once,
// then every case's own result in a grid.
function CompareGroup({
  rows, firstCell = false,
}: {
  rows: SmokeRow[];
  firstCell?: boolean;
}) {
  const ui = useSmokeUi();
  const ask = rows[0] ? reviewAskOf(rows[0]) : null;
  const shared = sharedInputsOf(rows);
  // When every member's run was made under a different shape of
  // the test, the cause is the group's, not each cell's (issue
  // #1042): the superseded line stands once here, and the cells
  // suppress their copies.
  const allSuperseded = rows.length > 0 && rows.every(supersededNote);
  const runningMember = !!ui.runningCaseId
    && rows.some((r) => (r.case || r.id) === ui.runningCaseId);
  const runningWords = ui.runningCaseKind === "reviewing" ? "Judging now" : "Running now";
  return (
    <details className="details smoke-group" open>
      <summary>
        {rows.length} cases asked the same thing
        {runningMember ? <> · <span className="smoke-running-now">{runningWords}</span></> : null}
      </summary>
      {allSuperseded ? <p className="small muted smoke-group-note">{SUPERSEDED_NOTE}</p> : null}
      {ask || shared.inputs || shared.fedCount ? (
        <details className="details smoke-prompt-area">
          <summary>Input prompt</summary>
          {ask ? <StandingAsk title="What was asked" ask={ask} /> : null}
          {shared.inputs ? (
            <div className="smoke-media">
              <p className="smoke-media-head">What they were given</p>
              {inputView(shared.inputs)}
            </div>
          ) : shared.fedCount ? (
            <p className="small muted">They were not all fed the same thing — each case shows what it was given.</p>
          ) : null}
        </details>
      ) : null}
      <div className="compare-grid">
        {rows.map((row, i) => (
          <CompareCell
            key={row.id}
            row={row}
            groupShared={!!shared.inputs}
            note={!allSuperseded}
            compact={firstCell && i === 0}
          />
        ))}
      </div>
    </details>
  );
}

// ---- the View ------------------------------------------------------------------------
export function SmokeView({
  data, selection, onClearSelection, queueCount, onJumpToReview, registry, groupBy, onGroupBy,
}: {
  data: SmokePayload;
  selection: Set<string> | null;
  onClearSelection: () => void;
  queueCount: number;
  onJumpToReview: () => void;
  registry?: RegistryShape | null;
  groupBy: GroupBy;
  onGroupBy: (by: GroupBy) => void;
}) {
  const [find, setFind] = useState("");
  const [foldOverrides, setFoldOverrides] = useState<Record<string, boolean>>({});
  const ui = useSmokeUi();
  const rows = allRows(data);
  // The head line's provenance (issue #1036): the partition in
  // words, counted from the same one bucketing the chips and the
  // bar read, so a reader can reconcile the header's numbers
  // without leaving the page — and the checkout whose code counted
  // them, named here in the catalogue's bookkeeping, NOT in Status
  // (C2 evicted the checkout line from there by name). A report
  // whose code did not come from a readable checkout carries no
  // stamp, and the line then does not stand.
  const counts = smokeCounts(rows);
  const partition = CATEGORIES.filter((c) => counts[c.key] > 0)
    .map((c) => `${counts[c.key]} ${c.word.toLowerCase()}`)
    .join(", ");
  const checkout = data.code?.checkout ? data.code.checkout.slice(0, 7) : null;
  const selected = selection ? rows.filter((r) => selection.has(categoryOf(r))) : rows;
  const words = find.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const shown = words.length
    ? selected.filter((r) =>
        words.every((w) => `${r.label} ${r.entry?.request?.workflow || ""}`.toLowerCase().includes(w)))
    : selected;

  // The grouping folds (C3): by method (the kind order, the
  // unkinded last) or by model (first-appearance order) — the one
  // toggle, the same state the review node's groups read.
  const byGroup = new Map<string, SmokeRow[]>();
  const groupLabel = new Map<string, string>();
  for (const row of shown) {
    const key = groupBy === "method" ? kindOf(row, registry) ?? "__other" : modelOf(row);
    const label = groupBy === "method"
      ? (key === "__other" ? "Other checks" : KIND_WORD[key] || key)
      : key;
    if (!byGroup.has(key)) byGroup.set(key, []);
    byGroup.get(key)!.push(row);
    groupLabel.set(key, label);
  }
  const groupKeys = groupBy === "method"
    ? [...KIND_ORDER.filter((k) => byGroup.has(k)),
      ...[...byGroup.keys()].filter((k) => k !== "__other" && !KIND_ORDER.includes(k)),
      ...(byGroup.has("__other") ? ["__other"] : [])]
    : [...byGroup.keys()];

  const selectionWords = selection
    ? [...selection].map((key) => CATEGORIES.find((c) => c.key === key)?.word || key).join(", ")
    : null;
  const openDefault = (index: number) =>
    (selection !== null && selection.size === 1) || words.length > 0 || index === 0;

  return (
    <div className="smoke-view" id="smoke-view">
      <div className="smoke-browse-head">
        <div className="row between">
          <h3 style={{ margin: 0 }}>
            {selection ? selectionWords : "Every case"}
          </h3>
          <div className="chips-pick" role="group" aria-label="Group the results by">
            <button type="button" className={`chip${groupBy === "method" ? " on" : ""}`}
              onClick={() => onGroupBy("method")}>By method</button>
            <button type="button" className={`chip${groupBy === "model" ? " on" : ""}`}
              onClick={() => onGroupBy("model")}>By model</button>
          </div>
        </div>
        <p className="small muted">
          {shown.length === rows.length
            ? `${rows.length} ${rows.length === 1 ? "case" : "cases"} — ${partition}.`
            : `${shown.length} of ${rows.length} cases shown.`}
          {` Grouped by ${groupBy === "method"
            ? "method — the kind of each case's setup"
            : "model — the model each case's run names"}. What each one was given and what it made.`}
          {counts.look && counts.stale
            ? " In the bar above, solid orange is needs a look; woven orange is out of date."
            : ""}
          {/* The counts' currency (issue #1060): they are counted
              from the ledger each time the page updates — a poll,
              not a stream — and they move as cases finish. Nothing
              else on the face said so, and a reader comparing two
              views met two different sets of numbers with no word
              for why. The clause names the cadence's nature rather
              than claiming instantaneity. */}
          {" The counts are counted from the ledger as this page updates, so they change as cases finish."}
          {checkout
            ? ` Counted by code at checkout ${checkout} — the exact version that counted these.`
            : ""}
          {/* The figures' freshness (issue #1978): the stamp above
              names the code that counted these, kept truthful by
              the freshness clock — a checkout that moved past the
              studio's loaded code is re-derived fresh, so the
              stamp is that checkout's; and while a watch stands,
              the stamp is the watch's code, the code the results
              were recorded under (issue #2322). When the fresh read
              cannot be made, the lag stands here in plain words
              instead: these are the older code's figures, and
              verdicts a changed judge would mark out of date may
              still show as current until the studio restarts. */}
          {data.code_lag?.watcher_code
            ? ` The watch runs code ${data.code_lag.watcher_code.slice(0, 7)}, and a fresh read of its code could not be made, so these figures are the studio's older code's and some may be out of date. Restart the studio to serve the watch's code.`
            : data.code_lag
              ? ` The checkout has since moved to ${data.code_lag.checkout?.slice(0, 7)}, and a fresh read of its code could not be made, so some of these figures may be out of date. Restart the studio to serve the new code.`
              : ""}
          {/* The serving process standing behind the watch's code
              (issue #2322): the ledger is the watch's record, made
              under the watch's code, and the two keep separate
              checkouts — a studio serving older code than the watch
              says so here, instead of its figures and the watch's
              presenting as one unexplained contradiction. When the
              figures could be derived with the watch's code (no lag
              against it stands), the clause says that too: the
              counts are the watch's code's even though the studio
              itself is behind. */}
          {data.code_behind_watcher && !data.code_lag?.watcher_code
            ? ` The studio itself serves code from checkout ${data.code_behind_watcher.serving.slice(0, 7)}, behind the watch's ${data.code_behind_watcher.watcher_code.slice(0, 7)} — these figures are counted with the watch's code, the code the results were recorded under.`
            : ""}
        </p>
        {selection ? (
          <p style={{ margin: "6px 0 0" }}>
            <button type="button" className="btn small-btn ghost" onClick={onClearSelection}>
              Show everything
            </button>
          </p>
        ) : null}
        <div className="smoke-find">
          <label className="field">
            <input type="text" placeholder="Name or workflow words" aria-label="Find a case"
              value={find} onChange={(ev) => setFind(ev.target.value)} />
          </label>
          {words.length ? (
            <span className="small muted smoke-find-count">
              {shown.length} {shown.length === 1 ? "match" : "matches"}
            </span>
          ) : null}
        </div>
      </div>
      {shown.length === 0 ? (
        <p className="muted" style={{ marginTop: 12 }}>
          {rows.length === 0
            ? "No cases on this page yet."
            : "No case matches — loosen the find words or show everything."}
        </p>
      ) : (
        groupKeys.map((groupKey, index) => {
          const members = byGroup.get(groupKey)!;
          const groups = new Map<string, SmokeRow[]>();
          for (const row of members) {
            const key = askKey(row);
            if (key) {
              if (!groups.has(key)) groups.set(key, []);
              groups.get(key)!.push(row);
            }
          }
          const compareGroups = groupBy === "method"
            ? [...groups.values()].filter((g) => g.length > 1)
            : [];
          // The partition is keyed on the rows themselves, never on
          // their ids: an id names a setup or an action, and the two
          // namespaces collide — a workflow case and an action case
          // can share one id (the two "guide-redraw" cases do, issue
          // #1937), and keying on the id silently dropped the
          // ungrouped namesake from the page, leaving the partition
          // one case short of the case set.
          const grouped = new Set(compareGroups.flatMap((g) => g));
          const rest = members.filter((r) => !grouped.has(r));
          const foldKey = `${groupBy}:${groupKey}`;
          const open = foldOverrides[foldKey] ?? openDefault(index);
          const runningMember = !!ui.runningCaseId
            && members.some((r) => (r.case || r.id) === ui.runningCaseId);
          const runningWords = ui.runningCaseKind === "reviewing" ? "Judging now" : "Running now";
          return (
            <details className="details smoke-cat" key={foldKey} open={open}
              onToggle={(ev) => setFoldOverrides((prev) => ({
                ...prev, [foldKey]: (ev.target as HTMLDetailsElement).open,
              }))}>
              <summary>
                {`${groupLabel.get(groupKey)} — ${members.length} of the ${rows.length} ${rows.length === 1 ? "case" : "cases"}`}
                {runningMember ? <> · <span className="smoke-running-now">{runningWords}</span></> : null}
              </summary>
              <div className="list">
                {compareGroups.map((group, gi) => (
                  <CompareGroup
                    key={group.map((r) => r.id).join("|")}
                    rows={group}
                    firstCell={index === 0 && gi === 0}
                  />
                ))}
                {rest.map((row) => <CaseRow key={row.id} row={row} />)}
              </div>
            </details>
          );
        })
      )}
    </div>
  );
}

// ---- the pools -------------------------------------------------------------------------
interface Band {
  key: string;
  label: string;
  rows: SmokeRow[];
}

export function SmokePools({ data }: { data: SmokePayload }) {
  const rows = allRows(data);
  const bands: Band[] = [
    { key: "reviewed", label: "Reviewed", rows: rows.filter(inReviewed) },
    { key: "known", label: "Known issues", rows: rows.filter((r) => inKnown(r) || knownResurfaced(r)) },
    { key: "flagged", label: "Flagged", rows: rows.filter(inFlagged) },
    { key: "dispositioned", label: "Dispositioned", rows: rows.filter(inDispositioned) },
    { key: "stale", label: "Out of date", rows: rows.filter((r) => categoryOf(r) === "stale") },
  ].filter((b) => b.rows.length);
  if (!bands.length) return null;
  return (
    <div className="smoke-pools">
      <p className="smoke-eyebrow">Pools — where cases rest</p>
      {bands.map((band) => (
        <details className="details smoke-band" key={band.key}>
          <summary>{band.label} — {band.rows.length}</summary>
          <div className="list">
            {band.rows.map((row) => <CaseRow key={row.id} row={row} note={false} />)}
          </div>
        </details>
      ))}
    </div>
  );
}
