// The results area (issue #853; corrected spec on #890, C1/C3/C4):
// the surface's standing catalogue — every case and what it made,
// whether or not anything is owed, where the smoke results are
// actually viewed. It is never labelled "View" (C1). The top area's
// category selection filters it; its cases group by method or by
// model behind the one toggle (C3), and its items carry the same
// review surface as the review node (C4). The pools — the bands'
// resting places (reviewed, known, dispositioned, out of date),
// folded away — close the page below it.

import { useState } from "react";
import {
  CATEGORIES, categoryOf, inDispositioned, inKnown, inReviewed, knownResurfaced, smokeCounts,
} from "./categories";
import { inputView } from "./media";
import {
  CaseRow, CompareCell, KIND_ORDER, KIND_WORD, StandingAsk, askKey, kindOf, modelOf,
  reviewAskOf, sharedInputsOf, type RegistryShape,
} from "./record";
import type { GroupBy } from "./review";
import { allRows, type SmokePayload, type SmokeRow } from "./types";

// ---- comparison groups -------------------------------------------------------------
// Cases in one method whose definitions ask the same thing the same
// way stand side by side: the shared ask and given pictures once,
// then every case's own result in a grid.
function CompareGroup({
  rows,
}: {
  rows: SmokeRow[];
}) {
  const ask = rows[0] ? reviewAskOf(rows[0]) : null;
  const shared = sharedInputsOf(rows);
  return (
    <details className="details smoke-group" open>
      <summary>{rows.length} cases asked the same thing</summary>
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
        {rows.map((row) => (
          <CompareCell key={row.id} row={row} groupShared={!!shared.inputs} />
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
            ? `${rows.length} ${rows.length === 1 ? "case" : "cases"} — ${partition}. What each one was given and what it made.`
            : `${shown.length} of ${rows.length} cases shown.`}
        </p>
        {checkout ? (
          <p className="small muted">Counted by the studio's code at checkout {checkout}.</p>
        ) : null}
        {selection ? (
          <p style={{ margin: "6px 0 0" }}>
            <button type="button" className="btn small-btn ghost" onClick={onClearSelection}>
              Show everything
            </button>
          </p>
        ) : null}
        <div className="smoke-find">
          <label className="field">
            <span>Find a case</span>
            <input type="text" placeholder="Name or workflow words"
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
          const grouped = new Set(compareGroups.flatMap((g) => g.map((r) => r.id)));
          const rest = members.filter((r) => !grouped.has(r.id));
          const foldKey = `${groupBy}:${groupKey}`;
          const open = foldOverrides[foldKey] ?? openDefault(index);
          return (
            <details className="details smoke-cat" key={foldKey} open={open}
              onToggle={(ev) => setFoldOverrides((prev) => ({
                ...prev, [foldKey]: (ev.target as HTMLDetailsElement).open,
              }))}>
              <summary>
                {`${groupLabel.get(groupKey)} — ${members.length} ${members.length === 1 ? "case" : "cases"}`}
              </summary>
              <div className="list">
                {compareGroups.map((group) => (
                  <CompareGroup key={group.map((r) => r.id).join("|")} rows={group} />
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
            {band.rows.map((row) => <CaseRow key={row.id} row={row} />)}
          </div>
        </details>
      ))}
    </div>
  );
}
