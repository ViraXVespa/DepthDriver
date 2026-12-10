// The review node (issues #582, #650, #698; reshaped by #852): ONE
// bordered surface standing on the View — the cases that need a
// person's eyes, worked one at a time or in like groups. Its banner,
// working area and queue browser are sections of the one surface
// (point 1: no nested card borders; the position line lives inside
// the banner). The working item carries no fixture caption (point
// 2), an empty ask reads as one plain line (point 3), and the note /
// flag / known-issue controls are contingent on the reader's acts
// (point 4) — the acts row and the contingent blocks below it.

import { useState } from "react";
import { CATEGORIES, categoryOf } from "./categories";
import { inputView, outputView } from "./media";
import {
  ItemPair, KnownBlock, NotesBlock, RecordKids, RowHead, StandingAsk, StateBadge,
  methodLine, reviewAskOf, sharedAskOf, sharedInputsOf,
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
  onKind: (kind: ReviewKind) => void;
  onBy: (by: GroupBy) => void;
  onCurrent: (id: string) => void;
  onGroupOpen: (key: string | null) => void;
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
  const e = row.entry;
  const ask = reviewAskOf(row);
  return (
    <div className="smoke-review-item">
      <RowHead row={row} reviewing />
      {e && (e.problems || []).length ? (
        <div>
          <p className="small"><b>What went wrong:</b></p>
          <ul className="small">{(e.problems || []).map((p, i) => <li key={i}>{p}</li>)}</ul>
        </div>
      ) : null}
      {e?.request ? (
        ask ? (
          <StandingAsk title="What was asked" ask={ask} />
        ) : (
          // #852 point 3: an empty ask is one plain line, no heading.
          <p className="small">No text prompt sent.</p>
        )
      ) : ask ? (
        <StandingAsk title="What this case asks for" ask={ask} />
      ) : null}
      {e ? <ItemPair row={row} /> : null}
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
  const rows = group.rows;
  const sharedAsk = sharedAskOf(rows);
  const shared = sharedInputsOf(rows);
  return (
    <details className="details smoke-review-group" open={open}
      onToggle={(ev) => onToggle((ev.target as HTMLDetailsElement).open)}>
      <summary>
        {`${group.label} — ${rows.length} ${rows.length === 1 ? "case" : "cases"}`}
        {sharedAsk ? ` · asked: “${sharedAsk.prompt.length > 60 ? `${sharedAsk.prompt.slice(0, 60)}…` : sharedAsk.prompt}”` : ""}
      </summary>
      {open ? (
        <>
          {sharedAsk ? (
            <>
              <StandingAsk title="What was asked of all of them" ask={sharedAsk} />
              {rows[0]?.ask ? <p className="small muted">{methodLine(rows[0].ask)}</p> : null}
            </>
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
          <div className="smoke-review-grid">
            {rows.map((row) => (
              <div className="smoke-review-shot" key={row.id}>
                {outputView(row.entry!)}
                <p className="smoke-review-shot-name">{row.label}</p>
                <StateBadge row={row} />
                {faceQualifier(row) ? <> <span className="smoke-face-qual">{faceQualifier(row)}</span></> : null}
              </div>
            ))}
          </div>
          <GroupActs group={group} />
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
  const ui = useSmokeUi();
  const itemView = ui.itemView;
  const setItemView = ui.setItemView;
  if (!queue.length) return null;
  const openGroup = groups.find((g) => g.key === controls.groupOpen) || groups[0] || null;
  return (
    <section className="smoke-review-node" aria-label="Review queue">
      <div className="smoke-review-head">
        <h3 style={{ margin: 0 }}>
          Review — {queue.length} {queue.length === 1 ? "case" : "cases"} waiting for your eyes
        </h3>
        {controls.kind === "one" && current ? (
          // Point 1: the position line lives inside the banner section.
          <p className="small muted smoke-review-progress">
            Case {currentIndex + 1} of {queue.length} — {current.label}
          </p>
        ) : null}
        <div className="row smoke-review-modes">
          <div className="chips-pick" role="group" aria-label="How to work the queue">
            <button type="button" className={`chip${controls.kind === "one" ? " on" : ""}`}
              onClick={() => controls.onKind("one")}>One at a time</button>
            <button type="button" className={`chip${controls.kind === "groups" ? " on" : ""}`}
              onClick={() => controls.onKind("groups")}>In groups</button>
          </div>
          {controls.kind === "groups" ? (
            <div className="chips-pick" role="group" aria-label="Group the queue by">
              <button type="button" className={`chip${controls.by === "method" ? " on" : ""}`}
                onClick={() => controls.onBy("method")}>By method</button>
              <button type="button" className={`chip${controls.by === "model" ? " on" : ""}`}
                onClick={() => controls.onBy("model")}>By model</button>
            </div>
          ) : null}
        </div>
        <div className="row smoke-item-controls">
          <span className="small muted">Pictures:</span>
          <div className="chips-pick" role="group" aria-label="Picture layout">
            <button type="button" className={`chip${itemView.layout === "side" ? " on" : ""}`}
              onClick={() => setItemView({ ...itemView, layout: "side" })}>Side by side</button>
            <button type="button" className={`chip${itemView.layout === "stack" ? " on" : ""}`}
              onClick={() => setItemView({ ...itemView, layout: "stack" })}>Top and bottom</button>
          </div>
          <div className="chips-pick">
            <button type="button" className={`chip${itemView.refs ? " on" : ""}`}
              onClick={() => setItemView({ ...itemView, refs: !itemView.refs })}>
              Reference pictures {itemView.refs ? "on" : "off"}
            </button>
            <button type="button" className={`chip${itemView.equalSize ? " on" : ""}`}
              onClick={() => setItemView({ ...itemView, equalSize: !itemView.equalSize })}>
              Same size {itemView.equalSize ? "on" : "off"}
            </button>
          </div>
        </div>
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
              onToggle={(open) => controls.onGroupOpen(open ? group.key : null)}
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
