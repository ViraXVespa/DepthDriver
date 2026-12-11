// The review node (issues #582, #650, #698; reshaped by #852 and by
// the corrected spec on #890, C1/C5/C6): ONE unified, self-contained
// bordered surface — the cases that need a person's eyes, worked one
// at a time or in like groups — standing between the top area and
// the results area, and hidden entirely when nothing needs review.
// Its banner, working area and queue browser are sections of the one
// surface (point 1: no nested card borders; the position line lives
// inside the banner). The solo/group toggle and the global picture
// toggles live in the top area now (C6), not on the banner. The
// working item carries the corrected anatomy (C5): its heading, an
// expandable Input Prompt Area, the Results area, and an expandable
// actions area. It carries no fixture caption (point 2), an empty
// ask reads as one plain line (point 3), and the note / flag /
// known-issue controls are contingent on the reader's acts
// (point 4) — inside the expandable actions area. The flag is
// the one exception (issue #1048): the same family's ruling
// "flag is one tap" puts a Flag button on the face as well —
// the working item's heading row, and each picture in the
// grouped grid — wired to the same ui.flagCase the fold's
// copy calls.

import { useState } from "react";
import { CATEGORIES, categoryOf } from "./categories";
import { inputView, outputView } from "./media";
import {
  ActionsArea, KnownBlock, NotesBlock, PromptArea, RecordKids, ResultsArea, RowHead,
  StandingAsk, StateBadge,
  sharedAskOf, sharedInputsOf,
} from "./record";
import type { SmokeRow } from "./types";
import { faceQualifier, useSmokeUi } from "./ui";

export type ReviewKind = "one" | "groups";
export type GroupBy = "method" | "model";

export interface ReviewGroup {
  key: string;
  label: string;
  rows: SmokeRow[];
}

export interface ReviewControls {
  kind: ReviewKind;
  by: GroupBy;
  groupOpen: string | null;
  onCurrent: (id: string) => void;
  onGroupOpen: (key: string, open: boolean) => void;
}

// Cases that test the same thing the same way, worked together: by
// method (the setup kind's plain word) or by model.
export function groupQueue(
  queue: SmokeRow[],
  by: GroupBy,
  methodOf: (row: SmokeRow) => string,
  modelOf: (row: SmokeRow) => string,
): ReviewGroup[] {
  const groups = new Map<string, ReviewGroup>();
  for (const row of queue) {
    const label = by === "method" ? methodOf(row) : modelOf(row);
    const key = `${by}:${label}`;
    if (!groups.has(key)) groups.set(key, { key, label, rows: [] });
    groups.get(key)!.rows.push(row);
  }
  return [...groups.values()];
}

// ---- one at a time ------------------------------------------------------------------
function ReviewOne({
  row, onNoteSaved,
}: {
  row: SmokeRow;
  onNoteSaved: (row: SmokeRow, saved: { text: string; flagged: boolean }) => void;
}) {
  const ui = useSmokeUi();
  return (
    <div className="smoke-review-item">
      <RowHead row={row} reviewing />
      <PromptArea row={row} />
      <ResultsArea row={row} />
      <ActionsArea>
        <div className="row smoke-review-acts">
          <button type="button" className="btn" onClick={() => { void ui.skipCase(row); }}>
            Skip for now
          </button>
          <button type="button" className="btn primary" onClick={() => { void ui.reviewCase(row); }}>
            Mark reviewed
          </button>
          <button type="button" className="btn" onClick={() => { void ui.flagCase(row); }}>
            Flag for a look
          </button>
        </div>
        <NotesBlock row={row} variant="judge" onNoteSaved={onNoteSaved} />
        <KnownBlock row={row} variant="judge" />
      </ActionsArea>
      <details className="details smoke-review-record">
        <summary>The full record</summary>
        <RecordKids row={row} surface />
      </details>
    </div>
  );
}

// ---- groups ---------------------------------------------------------------------------
function GroupActs({ group }: { group: ReviewGroup }) {
  const ui = useSmokeUi();
  const [noteText, setNoteText] = useState("");
  const [noteFlag, setNoteFlag] = useState(false);
  const [knownNum, setKnownNum] = useState("");
  const [knownTitle, setKnownTitle] = useState("");
  const rows = group.rows;
  const attach = () => {
    const number = parseInt(knownNum.trim().replace(/^#/, ""), 10);
    if (!Number.isInteger(number) || number <= 0) {
      ui.toast("Give the issue's number.", "attention");
      return;
    }
    void (async () => {
      for (const row of rows) await ui.attachKnown(row, number, knownTitle.trim());
      setKnownNum(""); setKnownTitle("");
    })();
  };
  return (
    <div className="smoke-review-group-actions">
      <div className="btn-row">
        <button type="button" className="btn" onClick={() => { void ui.skipGroup(rows); }}>
          Skip the group
        </button>
        <button type="button" className="btn primary" onClick={() => { void ui.reviewGroup(rows); }}>
          Mark all reviewed
        </button>
      </div>
      <label className="field">
        <span>Note for the whole group</span>
        <textarea className="note-input"
          placeholder="Applies to every case in this group — with words, it is also your review of all of them."
          value={noteText} onChange={(ev) => setNoteText(ev.target.value)} />
      </label>
      <label className="check">
        <input type="checkbox" checked={noteFlag} onChange={(ev) => setNoteFlag(ev.target.checked)} />
        <span>Flag them all for a look</span>
      </label>
      <button type="button" className="btn small-btn"
        onClick={() => { void (async () => {
          const ok = await ui.noteGroup(rows, noteText.trim(), noteFlag, group.label);
          if (ok) { setNoteText(""); setNoteFlag(false); }
        })(); }}>
        Save the group note
      </button>
      <div className="smoke-review-group-known">
        <p className="small"><b>Known issue for the whole group</b></p>
        <div className="smoke-known-form">
          <input type="text" inputMode="numeric" placeholder="Issue number, e.g. 812"
            value={knownNum} onChange={(ev) => setKnownNum(ev.target.value)} />
          <input type="text" placeholder="Title (optional)"
            value={knownTitle} onChange={(ev) => setKnownTitle(ev.target.value)} />
          <button type="button" className="btn small-btn primary" onClick={attach}>
            Attach to all
          </button>
        </div>
      </div>
    </div>
  );
}

function ReviewGroupSection({
  group, open, onToggle,
}: {
  group: ReviewGroup;
  open: boolean;
  onToggle: (open: boolean) => void;
}) {
  const ui = useSmokeUi();
  const rows = group.rows;
  const sharedAsk = sharedAskOf(rows);
  const shared = sharedInputsOf(rows);
  return (
    // The toggle reports carry the group's own key (issue #994):
    // a closing group is identified, so the surface can tell the
    // closing that belongs to the tap's own switch (the previous
    // group shutting as the tapped one opens) from a closing of
    // the group that stands open. The first form of this wiring
    // reported a bare null on any close, and the previous group's
    // closing null undid the selection the tap had just made.
    <details className="details smoke-review-group" open={open}
      onToggle={(ev) => onToggle((ev.target as HTMLDetailsElement).open)}>
      <summary>
        {`${group.label} — ${rows.length} ${rows.length === 1 ? "case" : "cases"}`}
        {sharedAsk ? ` · asked: “${sharedAsk.prompt.length > 60 ? `${sharedAsk.prompt.slice(0, 60)}…` : sharedAsk.prompt}”` : ""}
      </summary>
      {open ? (
        <>
          {sharedAsk || shared.inputs ? (
            <details className="details smoke-prompt-area">
              <summary>Input prompt</summary>
              {sharedAsk ? (
                <StandingAsk title="What was asked of all of them" ask={sharedAsk} />
              ) : (
                <p className="small muted">These cases were not all asked the same thing — each case below carries its own ask.</p>
              )}
              {shared.inputs ? (
                <div className="smoke-media">
                  <p className="smoke-media-head">What they were given</p>
                  {inputView(shared.inputs)}
                </div>
              ) : shared.fedCount ? (
                <p className="small muted">They were not all fed the same thing — each case below shows what it was given.</p>
              ) : null}
            </details>
          ) : (
            <p className="small muted">These cases were not all asked the same thing — each case below carries its own ask.</p>
          )}
          <div className="smoke-review-grid">
            {rows.map((row) => (
              <div className="smoke-review-shot" key={row.id}>
                {outputView(row.entry!)}
                <p className="smoke-review-shot-name">{row.label}</p>
                <StateBadge row={row} />
                {faceQualifier(row) ? <> <span className="smoke-face-qual">{faceQualifier(row)}</span></> : null}
                {/* The flag on the grouped face (issue #1048):
                    the grid is what group mode shows, so the
                    one-tap flag stands under each picture — the
                    same ui.flagCase the one-at-a-time face and
                    the actions fold call. */}
                <div>
                  <button type="button" className="btn small-btn smoke-review-shot-flag"
                    onClick={() => { void ui.flagCase(row); }}>
                    Flag for a look
                  </button>
                </div>
              </div>
            ))}
          </div>
          <ActionsArea>
            <GroupActs group={group} />
          </ActionsArea>
          <div>
            {rows.map((row) => (
              <div className="smoke-group-member" key={row.id}>
                <RowHead row={row} reviewing />
                <details className="details">
                  <summary>Full record and notes</summary>
                  <RecordKids row={row} />
                </details>
              </div>
            ))}
          </div>
        </>
      ) : null}
    </details>
  );
}

// ---- the queue browser (the node's last section) ---------------------------------------
function ReviewBrowser({
  queue, currentId, onJump,
}: {
  queue: SmokeRow[];
  currentId: string | null;
  onJump: (id: string) => void;
}) {
  const [openCats, setOpenCats] = useState<Set<string>>(new Set());
  const toggle = (key: string) =>
    setOpenCats((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key); else next.add(key);
      return next;
    });
  return (
    <details className="details smoke-review-browser">
      <summary>Queue browser — jump to a case</summary>
      <div className="smoke-review-jumps">
        {CATEGORIES.map((cat) => {
          const members = queue.filter((r) => categoryOf(r) === cat.key);
          if (!members.length) return null;
          const open = openCats.has(cat.key);
          return (
            <div key={cat.key}>
              <button type="button" className="smoke-review-browser-group" onClick={() => toggle(cat.key)}>
                <span className="grow">{cat.word} — {members.length}</span>
                <span className="muted">{open ? "▾" : "▸"}</span>
              </button>
              {open ? members.map((row) => (
                <button type="button" key={row.id}
                  className={`smoke-review-jump${row.id === currentId ? " on" : ""}`}
                  onClick={() => onJump(row.id)}>
                  <span className="grow"><b>{row.label}</b> <StateBadge row={row} /></span>
                  {faceQualifier(row) ? <span className="smoke-face-qual">{faceQualifier(row)}</span> : null}
                </button>
              )) : null}
            </div>
          );
        })}
      </div>
    </details>
  );
}

// ---- the node itself ---------------------------------------------------------------------
export function ReviewNode({
  queue, current, currentIndex, groups, controls, onNoteSaved,
}: {
  queue: SmokeRow[];
  current: SmokeRow | null;
  currentIndex: number;
  groups: ReviewGroup[];
  controls: ReviewControls;
  onNoteSaved: (row: SmokeRow, saved: { text: string; flagged: boolean }) => void;
}) {
  if (!queue.length) return null;
  const openGroup = groups.find((g) => g.key === controls.groupOpen) || groups[0] || null;
  return (
    <section className="smoke-review-node" aria-label="Review queue">
      <div className="smoke-review-head">
        <h3 style={{ margin: 0 }}>
          Reviewing · {queue.length} to go
        </h3>
        {controls.kind === "one" && current ? (
          // Point 1: the position line lives inside the banner section.
          <p className="small muted smoke-review-progress">
            Case {currentIndex + 1} of {queue.length} — {current.label}
          </p>
        ) : null}
      </div>
      <div className="smoke-review-working">
        {controls.kind === "one" ? (
          current ? (
            <ReviewOne key={current.id} row={current}
              onNoteSaved={onNoteSaved} />
          ) : null
        ) : (
          groups.map((group) => (
            <ReviewGroupSection key={group.key} group={group}
              open={openGroup?.key === group.key}
              onToggle={(open) => controls.onGroupOpen(group.key, open)}
              />
          ))
        )}
      </div>
      {controls.kind === "one" ? (
        <ReviewBrowser queue={queue} currentId={current?.id ?? null} onJump={controls.onCurrent} />
      ) : null}
    </section>
  );
}
