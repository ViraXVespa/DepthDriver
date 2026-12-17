// A case's face and its full record — one representation of a case
// anywhere on the surface (a View row, a comparison cell, the review
// node's standing item, a pool band): the face (name, the one current
// state badge, at most one qualifier, the last-run line and the
// one-tap acts), and the record behind its fold (what it was given,
// what it made, what was asked, the VL review, the failing run, the
// bookkeeping fold, the notes, the known-issue block). Ported from
// the old page's views_smoke.js record sections, with the #852
// rulings in force: no fixture caption names a picture (the given
// pictures stand unlabelled, media.tsx), and on the review surface
// the note and known-issue forms are contingent on the reader's acts
// (the judge variants below), not standing open.

import { useRef, useState, type ReactNode } from "react";
import {
  categoryOf,
  dispositionOf,
  inDispositioned,
  inFlagged,
  inKnown,
  isDispositioned,
  knownResurfaced,
  needsEyes,
  personFailNote,
  personFlagNote,
  corroborationAuthor,
} from "./categories";
import { artifactView, inputView, itemPair, judgeKindOf, madeHead, outputView } from "./media";
import type { ArtifactRef, SmokeEntry, SmokeNote, SmokeRow, Suspicion } from "./types";
import { Badge, duration, faceQualifier, faceQualifierNote, human, useSmokeUi, when } from "./ui";

// What a state means, where it is not obvious from the word itself.
export const STATE_NOTES: Record<string, string> = {
  stale: "What this case tests changed since its last run — the workflow, its catalog entry, or the case definition. Run the smoke checks again to refresh it.",
  never: "Not run yet on this PC.",
  missing: "No saved workflow yet, so there is no case to run.",
  "workflow-only": "The workflows behind this action pass; the action's own wiring has no case of its own.",
  uncovered: "No case of its own, and the workflows behind it are not all passing.",
  "not-wired": "Not set up yet, so there is nothing to run.",
  interrupted: "The last run was interrupted (the card was needed for other work). It counts as still owed, not as a failure.",
  "no-prompt": "This run is on record, but what was asked — the prompt — was not recorded for it. The case is queued for a redo, behind everything that has not been tested yet; the redo records the prompt and clears this.",
};

// States whose note is part of the record rather than the face.
const RECORD_NOTE_STATES = ["stale", "interrupted", "no-prompt", "workflow-only", "uncovered"];

// Measurement keys arrive from the checkers; the page speaks plainly.
const MEASURE_WORDS: Record<string, string> = {
  width: "Width", height: "Height", saturation: "Saturation", brightness_std: "Brightness spread",
  brightness_mean: "Mean brightness",
  seam_ratio_x: "Seam step, across", seam_ratio_y: "Seam step, down", seam_worst: "Worst seam step",
  seam_wrap_step_x: "Wrap step, across", seam_wrap_step_y: "Wrap step, down", seam_verdict: "Seam check",
  guide_iou: "Guide overlap", guide_box_iou: "Guide box overlap", guide_centroid_shift: "Guide shift",
  verts: "Vertices", faces: "Faces", one_body_ok: "One body", one_body_share: "Largest piece share",
  pieces: "Pieces", reply_chars: "Answer length", bytes: "Size in bytes", tiles: "Tiles", columns: "Columns",
};

export function measureWord(key: string): string {
  const word = MEASURE_WORDS[key];
  if (word) return word;
  const k = key.startsWith("action_seam_") ? "Action seam " + key.slice("action_seam_".length) : key;
  return human(k);
}

export function measureValue(v: unknown): string {
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : String(Math.round(v * 1000) / 1000);
  return String(v);
}

// A case's verdict edge wears its category's meaning, muted where the
// category is a resting one.
const EDGE_TONES: Record<string, string> = {
  passed: "ok", failed: "fail", look: "warn", stale: "warn",
  notrun: "unknown", skipped: "unknown", cantrun: "unknown",
};
export const edgeTone = (row: SmokeRow): string => EDGE_TONES[categoryOf(row)] ?? "unknown";

// The face's one badge (issue #661): the case's CURRENT state — the
// reader word for its category in the one bucketing — and nothing
// else. The history lives in the record.
const CATEGORY_BADGE: Record<string, string> = {
  passed: "passed", failed: "fail", look: "needs_look",
  stale: "out_of_date", notrun: "not_run", skipped: "skipped", cantrun: "cant_run",
};

export function StateBadge({ row }: { row: SmokeRow }) {
  return <Badge state={CATEGORY_BADGE[categoryOf(row)] ?? "not_run"} />;
}

// ---- the ask ------------------------------------------------------------------
// The run's own recorded prompt is the standard for its run; the
// definition's ask stands in only where the run recorded none.
export function reviewAskOf(row: SmokeRow): { prompt: string; negative: string | null } | null {
  const req = row.entry?.request;
  if (req && req.prompt) return { prompt: req.prompt, negative: req.negative || null };
  const a = row.ask;
  if (a && a.prompt) return { prompt: a.prompt, negative: a.negative || null };
  return null;
}

export function StandingAsk({ title, ask }: { title: string; ask: { prompt: string; negative: string | null } }) {
  return (
    <div className="smoke-ask-stand">
      <p className="small smoke-ask-head">{title}</p>
      <p className="small smoke-prompt">{ask.prompt}</p>
      {ask.negative ? <p className="small muted">Not this: {ask.negative}</p> : null}
    </div>
  );
}

// The ask a whole group shares, when it shares one.
export function sharedAskOf(rows: SmokeRow[]): { prompt: string; negative: string | null } | null {
  const asks = rows.map(reviewAskOf);
  if (!asks.length || asks.some((a) => !a)) return null;
  const first = asks[0]!;
  return asks.every((a) => a!.prompt === first.prompt && a!.negative === first.negative) ? first : null;
}

// Cases whose definitions ask the same thing the same way group for
// comparison (the View's comparison groups): the key is the ask
// itself — same prompt, same input pictures, same mask/mesh fixtures.
export function askKey(row: SmokeRow): string | null {
  const a = row.ask;
  if (!a) return null;
  return JSON.stringify([a.prompt || null, a.negative || null, a.pictures || [], a.mask || null, a.mesh || null]);
}

// What a group was fed is shown, never captioned: the given
// pictures stand in the group itself, and a member whose inputs
// differ says so in its own record. (The fixture-naming line —
// "Fed the test card…" — was #852 point 2: superfluous where the
// picture stands right there. It renders nowhere on this surface.)

// The inputs a set of rows shares, when they share any: every member
// that has run as its test now stands must have been fed, and all of
// them the same media — one member's copies then stand for all.
export function sharedInputsOf(rows: SmokeRow[]): { inputs: ArtifactRef[] | null; fedCount: number } {
  const ran = rows.filter((r) => r.entry_current && r.entry);
  const fed = ran.filter((r) => (r.entry!.inputs || []).length);
  const first = fed[0];
  const sameInputs = (a: ArtifactRef[], b: ArtifactRef[]) =>
    a.length === b.length && a.every((ref, i) => ref.role === b[i]?.role && ref.name === b[i]?.name);
  const shared =
    !!first && fed.length === ran.length &&
    fed.every((r) => sameInputs(r.entry!.inputs || [], first.entry!.inputs || []));
  return { inputs: shared && first ? first.entry!.inputs || [] : null, fedCount: fed.length };
}

// ---- the VL review and mesh corroboration --------------------------------------
const REVIEW_QUESTIONS = [
  "Did the test successfully perform the requested work?",
  "Does the result look correct — does it show what the scenario and the prompt asked for?",
  "Is the image clear of generation artifacts — distorted or melted shapes, extra or missing parts, garbled text, or visible seams?",
];
const REVIEW_KEYS = ["performed", "looks_correct", "clear"] as const;

function measurementWords(measurements?: Record<string, unknown>): string {
  return Object.entries(measurements || {})
    .map(([k, v]) => `${k} ${typeof v === "number" ? Math.round(v * 1000) / 1000 : v}`)
    .join(", ");
}

function suspicionLine(s: Suspicion): string {
  const claim = s.source === "structural"
    ? `Structural check — ${s.class || "structural break"}${s.part ? ` (${s.part})` : ""}`
    : (s.text || "").trim()
      ? `The reviewer said: ${(s.text || "").trim()}`
      : "The review answered No but named no defect a check can settle";
  let words: string;
  if (s.outcome === "corroborated") words = `${claim} — ${s.reason || "the measurement backs it"}`;
  else if (s.outcome === "refuted") words = `${claim} — checked: ${s.reason || "the mesh measures whole"}`;
  else words = `${claim} — not settled by any check${s.reason ? `: ${s.reason}` : ""}`;
  const measured = measurementWords(s.measurements);
  return measured ? `${words} [${measured}]` : words;
}

function CorroborationKids({ corr }: { corr: NonNullable<NonNullable<SmokeEntry["review"]>["corroboration"]> }) {
  const kids: ReactNode[] = [];
  const suspicions = corr.suspicions || [];
  const backed = suspicions.filter((s) => s.outcome === "corroborated");
  const unbacked = suspicions.filter((s) => s.outcome !== "corroborated");
  if (corr.state === "not_run")
    kids.push(
      <p className="small" key="notrun">
        {`Mesh corroboration could not run — ${(corr.problems || []).join("; ") || "the mesh could not be measured"}. ` +
          "Nothing in this review was checked against the mesh, so its suspicions stand unverified."}
      </p>,
    );
  if (backed.length) {
    kids.push(<p className="small" key="backed-h"><b>Checked against the mesh — backed by measurement:</b></p>);
    kids.push(<ul className="small" key="backed">{backed.map((s, i) => <li key={i}>{suspicionLine(s)}</li>)}</ul>);
  }
  if (unbacked.length) {
    kids.push(
      <p className="small" key="unbacked-h">
        <b>{corr.state === "unverified"
          ? "Unverified suspicions — the reviewer raised these; the geometry checks do not back them:"
          : "Raised, but not backed:"}</b>
      </p>,
    );
    kids.push(<ul className="small" key="unbacked">{unbacked.map((s, i) => <li key={i}>{suspicionLine(s)}</li>)}</ul>);
  }
  if (corr.state === "clean")
    kids.push(
      <p className="small muted" key="clean">
        Mesh corroboration: the structural check raised nothing on this mesh, and no claim stood to settle.
      </p>,
    );
  return <>{kids}</>;
}

// The packet fold, inside the review fold: what the reviewer was
// actually sent — the picture (the composed sheet, or the single
// panel) and the exact prompt text — so the person judging the
// judgement can eyeball the review in the same shape the model
// received it (#1693). A review recorded before packet keeping has
// no packet to show, and says so instead of going quiet.
function PacketBlock({ r }: { r: NonNullable<SmokeEntry["review"]> }) {
  if (!r.packet_prompt && !r.packet_sheet) {
    return (
      <p className="small muted">
        This review was recorded before reviews kept their packet, so what the reviewer was sent —
        the picture and the exact words — was not kept.
      </p>
    );
  }
  return (
    <details className="details">
      <summary>What the reviewer was sent</summary>
      {r.packet_sheet ? artifactView(r.packet_sheet) : null}
      {r.packet_prompt ? (
        <pre className="small" style={{ whiteSpace: "pre-wrap" }}>{r.packet_prompt}</pre>
      ) : null}
    </details>
  );
}

// The review fold: a model's second opinion on a result — its three
// answers, its explanation, and (for a mesh review) the corroboration
// block that settles its suspicions.
export function ReviewBlock({ entry }: { entry: SmokeEntry }) {
  const r = entry.review;
  if (!r) return null;
  const corr = r.corroboration || null;
  const title = corr && corr.flag_written ? "Mesh corroboration — flagged, backed by measurement"
    : corr && corr.state === "flagged" ? "Mesh review — a claim was checked and backed"
    : corr && corr.state === "unverified" ? "VL review — suspicions the checks do not back"
    : corr && corr.state === "not_run" ? "VL review — its suspicions could not be checked"
    : r.outcome === "fail" ? "VL review — flagged for a recheck"
    : r.outcome === "unparseable" ? "VL review — couldn't judge this result"
    : "VL review — passed";
  const meta: string[] = [];
  if (r.workflow) meta.push(`reviewed by ${r.workflow}`);
  if (r.model) meta.push(r.model);
  if (r.at) meta.push(when(r.at));
  return (
    <details className="details">
      <summary>{title}</summary>
      {r.fingerprint && entry.fingerprint && r.fingerprint !== entry.fingerprint ? (
        <p className="small muted">
          This review judged an earlier run of this case; the run above has not been reviewed yet.
        </p>
      ) : null}
      {r.answers ? (
        <ul className="small">
          {REVIEW_QUESTIONS.map((q, i) => (
            <li key={i}>{q} <b>{r.answers![REVIEW_KEYS[i]!] ? "Yes" : "No"}</b></li>
          ))}
        </ul>
      ) : r.outcome === "fail" ? (
        <p className="small">
          The review model answered No overall; its reply did not split the answer question by question. What it said is below.
        </p>
      ) : (
        <p className="small">
          The review model's reply held no three Yes/No answers, so no verdict could be read from it. What it said is below.
        </p>
      )}
      {r.explanation ? <p className="small">{r.explanation}</p> : null}
      <PacketBlock r={r} />
      {corr ? <CorroborationKids corr={corr} /> : null}
      {meta.length ? <p className="small muted">{meta.join(" · ")}</p> : null}
    </details>
  );
}

// ---- notes ----------------------------------------------------------------------
// A note snapshots the run it was written on; an old note is marked
// as the old run's. Resolving a note is the deliberate close-out of
// the flag it raised (or the fail verdict a note on a passed case
// carries, issue #849): it restores the case's standing without
// deleting anything. #693: on the judging surface a note WITH WORDS
// is the review itself; a flag-only save is not a verdict.
function flagWords(note: SmokeNote): string {
  return note.by === corroborationAuthor()
    ? "Mesh corroboration — a defect claim checked against the mesh and backed by measurement"
    : "Flagged for a look";
}

function noteLine(
  note: SmokeNote,
  row: SmokeRow,
  acts?: { onResolve: (n: SmokeNote) => void; onEdit: (n: SmokeNote) => void },
): ReactNode {
  const ui = useSmokeUi();
  const meta: string[] = [];
  if (note.by) meta.push(note.by);
  if (note.at) meta.push(when(note.at));
  if (note.run?.fingerprint && row.entry && note.run.fingerprint !== row.entry.fingerprint)
    meta.push("written on an earlier run");
  // The line is block text, not a flex row: at phone width the old
  // one-line layout (badge, words, meta, three buttons in a row)
  // squeezed the words themselves to a word per line — the words are
  // the note, so they take the line and the acts stand under them.
  return (
    <>
      <div>
        {note.flagged && !note.resolution ? (
          <><span className="badge tone-fail">{flagWords(note)}</span>{" "}</>
        ) : null}
        <span>{note.text || (note.flagged ? "" : "(no words)")}</span>
        {meta.length ? <> <span className="small muted">{meta.join(" · ")}</span></> : null}
      </div>
      {note.resolution ? (
        <p className="note-resolution small" style={{ margin: "4px 0 0" }}>
          Closed out by {note.resolution.by || "a reader"}
          {note.resolution.at ? `, ${when(note.resolution.at)}` : ""} — {note.resolution.text || "no reason given"}
        </p>
      ) : null}
      {acts ? (
        <div className="row" style={{ marginTop: 4 }}>
          {!note.resolution ? (
            <button type="button" className="btn small-btn ghost"
              onClick={() => acts.onResolve(note)}>
              Mark done
            </button>
          ) : null}
          <button type="button" className="btn small-btn ghost" onClick={() => acts.onEdit(note)}>
            {note.resolution ? "Reopen" : "Edit"}
          </button>
          <button type="button" className="btn small-btn ghost"
            onClick={() => { void ui.deleteNote(row, note); }}>
            Remove
          </button>
        </div>
      ) : null}
    </>
  );
}

export function NotesBlock({
  row, variant = "record", onNoteSaved,
}: {
  row: SmokeRow;
  variant?: "record" | "judge";
  onNoteSaved?: (row: SmokeRow, saved: { text: string; flagged: boolean }) => void;
}) {
  const ui = useSmokeUi();
  const [formOpen, setFormOpen] = useState(false);
  const [text, setText] = useState("");
  const [flagged, setFlagged] = useState(false);
  const [editing, setEditing] = useState<SmokeNote | null>(null);
  const [editText, setEditText] = useState("");
  const [resolving, setResolving] = useState<SmokeNote | null>(null);
  const [resolution, setResolution] = useState("");
  const notes = row.notes || [];
  // The block stands wherever there is anything to read or anything
  // to write on: notes already written, a case standing in the
  // queue — or a result standing at all. A plain passed case with
  // no notes and no queue standing still offers the writing
  // controls, because #849's flow starts there: her first worded
  // note on a passed result is her fail verdict, and it cannot be
  // left if the form is nowhere on the surface (issue #917; the
  // legacy page offered the note form on every row with a result,
  // and #890's C4 gives results-area items the same review surface
  // as the review node). Only a case with no run yet — nothing
  // written, nothing queued, no result to write on — has no block.
  if (!notes.length && !needsEyes(row) && !row.entry) return null;
  const passed = row.state === "pass" || row.state === "workflow-only";

  const beginEdit = (note: SmokeNote) => {
    setResolving(null);
    setEditing(note);
    setEditText(note.text || "");
  };
  const beginResolve = (note: SmokeNote) => {
    setEditing(null);
    setResolving(note);
    setResolution("");
  };
  const saveNew = async () => {
    const saved = await ui.saveNote(row, text.trim(), passed ? false : flagged);
    if (!saved) return;
    const words = text.trim();
    setText(""); setFlagged(false); setFormOpen(false);
    if (variant === "judge") onNoteSaved?.(row, { text: words, flagged: passed ? false : flagged });
  };

  const noteForm = (mode: "new" | "edit") => {
    const isEdit = mode === "edit";
    const value = isEdit ? editText : text;
    const setValue = isEdit ? setEditText : setText;
    return (
      <div>
        <label className="field">
          <span>{isEdit ? "Edit the note" : "Add a note"}</span>
          <textarea className="note-input" placeholder="What did you see? Leave it empty to only flag."
            value={value} onChange={(ev) => setValue(ev.target.value)} />
        </label>
        {!isEdit && (passed ? (
          <p className="small muted">
            The checks passed this, but it is wrong — your note here fails it on your word, and it
            stands in the Failed band until the note is closed out.
          </p>
        ) : (
          <label className="check">
            <input type="checkbox" checked={flagged} onChange={(ev) => setFlagged(ev.target.checked)} />
            <span>Flag it for a look<span className="help"> — the case joins the review queue.</span></span>
          </label>
        ))}
        <div className="row">
          <button type="button" className="btn small-btn primary"
            onClick={() => { void (isEdit ? (async () => {
              await ui.editNote(row, editing!, value.trim());
              setEditing(null);
            })() : saveNew()); }}>
            {isEdit ? "Save the edit" : "Save the note"}
          </button>
          <button type="button" className="btn small-btn ghost"
            onClick={() => { if (isEdit) setEditing(null); else { setFormOpen(false); setText(""); setFlagged(false); } }}>
            Cancel
          </button>
        </div>
      </div>
    );
  };

  const resolveForm = resolving ? (
    <div>
      <label className="field">
        <span>Close out this note</span>
        <textarea className="note-input" placeholder="Why is this done — what changed, or why is it fine as it stands?"
          value={resolution} onChange={(ev) => setResolution(ev.target.value)} />
      </label>
      <div className="row">
        <button type="button" className="btn small-btn primary"
          onClick={() => { void (async () => {
            await ui.resolveNote(row, resolving, resolution.trim());
            setResolving(null);
          })(); }}>
          Close it out
        </button>
        <button type="button" className="btn small-btn ghost" onClick={() => setResolving(null)}>Cancel</button>
      </div>
      <p className="small muted">
        Closing out a flag or a fail note clears it from the queue and restores the case's standing;
        the note itself stays in the record.
      </p>
    </div>
  ) : null;

  const editorFor = (note: SmokeNote): ReactNode => {
    if (resolving && resolving.id === note.id) return resolveForm;
    if (editing && editing.id === note.id) return noteForm("edit");
    return null;
  };

  if (variant === "judge") {
    // On the judging surface (issue #852 point 4): what was written
    // before folds away as history, and the writing controls open on
    // the reader's act — nothing stands open by default.
    return (
      <div className="smoke-notes">
        {notes.length ? (
          <details className="details smoke-notes-history">
            <summary>{notes.length === 1 ? "1 earlier note" : `${notes.length} earlier notes`}</summary>
            <ul className="notes">
              {notes.map((n) => (
                <li key={n.id} className={[n.resolution ? "resolved" : "", n.by === corroborationAuthor() ? "corroborated" : ""].filter(Boolean).join(" ") || undefined}>
                  <div className="grow">
                    {noteLine(n, row, { onResolve: beginResolve, onEdit: beginEdit })}
                    {editorFor(n)}
                  </div>
                </li>
              ))}
            </ul>
          </details>
        ) : null}
        {formOpen ? noteForm("new") : (
          <button type="button" className="btn small-btn" onClick={() => setFormOpen(true)}>Add a note</button>
        )}
      </div>
    );
  }
  return (
    <div className="smoke-notes">
      <h4 className="smoke-media-head">Notes</h4>
      {notes.length ? (
        <ul className="notes">
          {notes.map((n) => (
            <li key={n.id} className={[n.resolution ? "resolved" : "", n.by === corroborationAuthor() ? "corroborated" : ""].filter(Boolean).join(" ") || undefined}>
              <div className="grow">
                {noteLine(n, row, { onResolve: beginResolve, onEdit: beginEdit })}
                {editorFor(n)}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {noteForm("new")}
    </div>
  );
}

// ---- known issues ------------------------------------------------------------------
// A case can be attached to a GitHub issue: the reader's word that
// this failure is already known and being handled. A parked known
// issue leaves the bands until its issue closes; then the case
// resurfaces.
export function KnownBlock({ row, variant = "record" }: { row: SmokeRow; variant?: "record" | "judge" }) {
  const ui = useSmokeUi();
  const [formOpen, setFormOpen] = useState(variant === "record");
  const [num, setNum] = useState("");
  const [title, setTitle] = useState("");
  const numRef = useRef<HTMLInputElement>(null);
  const k = row.known;
  // Same standing rule as the notes block (issue #917): a first
  // attach must be possible on any case with a result standing,
  // not only on one already queued or already attached.
  if (!k && !needsEyes(row) && !row.entry) return null;
  const issues = k?.issues || [];
  const attach = () => {
    const number = parseInt(num.trim().replace(/^#/, ""), 10);
    if (!Number.isInteger(number) || number <= 0) {
      ui.toast("Give the issue's number.", "attention");
      numRef.current?.focus();
      return;
    }
    void (async () => {
      await ui.attachKnown(row, number, title.trim());
      setNum(""); setTitle(""); if (variant === "judge") setFormOpen(false);
    })();
  };
  return (
    <div className="smoke-known">
      <h4 className="smoke-media-head">Known issue</h4>
      {issues.length ? (
        <div className="list">
          {issues.map((issue) => (
            <div className="row smoke-known-issue" key={issue.number}>
              <span className="grow">
                <span>#{issue.number} {issue.title || ""}</span>
                <span className="small muted">
                  {issue.state === "closed"
                    ? ` — closed${k?.resurfaced ? ", and this case has come back to be looked at again" : ""}`
                    : issue.state === "open"
                      ? " — open"
                      : ""}
                  {k?.parked ? " · parked — out of the bands until the issue closes" : ""}
                </span>
              </span>
              <button type="button" className="btn small-btn ghost"
                onClick={() => { void ui.detachKnown(row, issue.number); }}>
                Detach
              </button>
            </div>
          ))}
        </div>
      ) : (
        <p className="small muted">
          No known issue attached. If this failure is already tracked, attach its GitHub issue and
          the case can be parked out of the bands until the issue closes.
        </p>
      )}
      {k ? (
        <div className="row" style={{ marginTop: 8 }}>
          {k.parked ? (
            <button type="button" className="btn small-btn" onClick={() => { void ui.unparkKnown(row); }}>
              Bring it back into the bands
            </button>
          ) : (
            <button type="button" className="btn small-btn" onClick={() => { void ui.parkKnown(row); }}>
              Park it out of the bands
            </button>
          )}
        </div>
      ) : null}
      {formOpen ? (
        <div className="smoke-known-form">
          <input type="text" inputMode="numeric" placeholder="Issue number, e.g. 812" ref={numRef}
            value={num} onChange={(ev) => setNum(ev.target.value)} />
          <input type="text" placeholder="Title (optional — the issue's own title is used when blank)"
            value={title} onChange={(ev) => setTitle(ev.target.value)} />
          <button type="button" className="btn small-btn primary" onClick={attach}>Attach</button>
          {variant === "judge" ? (
            <button type="button" className="btn small-btn ghost" onClick={() => setFormOpen(false)}>Cancel</button>
          ) : null}
        </div>
      ) : (
        <div className="row" style={{ marginTop: 8 }}>
          <button type="button" className="btn small-btn" onClick={() => setFormOpen(true)}>Attach a known issue</button>
        </div>
      )}
    </div>
  );
}

// ---- the corrected item anatomy (issue #890, C5) -----------------------------------
// An item — a test, or a group — is, top to bottom: its heading
// (RowHead, or a group's summary), an Expandable Input Prompt Area,
// the Results area, and an Expandable actions area. These three
// sections are the same in the review node's working item and in
// the results area's rows and cells (C4: the main area gets the
// same review surface), so they are built once, here.

// The Input Prompt Area: the ask the run is judged against (#691),
// behind its own expansion — it no longer stands open over the
// results. An empty ask is one plain line with no area at all
// (#852 point 3) — except a promptless-declared case (#2146): its
// action takes no text prompt by its declared shape, so its
// charge — its purpose — stands in the prompt's place behind the
// same expansion, denominated as the action's own shape. The bare
// line read as the case asking nothing, which was the Author's
// flag on preview-run ("This doesn't ask it to do anything.").
export function PromptArea({ row }: { row: SmokeRow }) {
  const ask = reviewAskOf(row);
  if (ask)
    return (
      <details className="details smoke-prompt-area">
        <summary>Input prompt</summary>
        <StandingAsk title="What was asked" ask={ask} />
      </details>
    );
  if (row.promptless && row.purpose)
    return (
      <details className="details smoke-prompt-area">
        <summary>Charge — this action takes no prompt</summary>
        <StandingAsk title="What it was asked to prove" ask={{ prompt: row.purpose, negative: null }} />
      </details>
    );
  // No prompt, and no purpose that could stand as the charge,
  // where a case exists to declare one: that absence is the
  // case's defect, named — never a silently blank area.
  if (row.case && !row.purpose)
    return (
      <p className="small smoke-prompt-empty">
        No text prompt sent, and the case declares no purpose — nothing states what this run was
        asked to do. That absence is a defect in the case.
      </p>
    );
  return <p className="small smoke-prompt-empty">No text prompt sent.</p>;
}

// The Results area: what the run made — the given/made pair (the
// given side governed by the one global reference toggle, #698),
// the run's problems, and the failing run's kept evidence. Results
// are never hidden. In a comparison group the shared given stands
// at the group level, so a cell's results are its made side alone.
// `note` and `compact` are the round-5 landing treatments (issue
// #1042): note=false suppresses the superseded-shape line where a
// group head or the browse face already states it; compact marks
// the landing screen's first case, whose face is tightened so one
// complete case fits the first screen. `caption` is the round-6
// treatment (issue #1048): a comparison cell's case name standing
// directly under its made picture — a cell named itself only
// above its picture, so at any scroll rest that parked the head
// under the sticky top area the picture stood anonymous beside a
// labelled neighbour, inviting a false given/made reading. The
// caption stands only where the pair does not already name the
// picture (issue #1050): the pair's own "Made — {label}" head
// stands above the picture whenever the record pair renders it —
// always on RecordPair's superseded branch, and on the current
// branch while the reference pictures stand (media.tsx's
// itemPair) — and there the caption beneath repeated the head's
// words around one picture. Where the head does not stand —
// references off, or a shared given at the group level (madeOnly
// renders no head at all) — the caption is the picture's only
// name and stands.
export function ResultsArea({
  row, madeOnly = false, note = true, compact = false, caption,
}: {
  row: SmokeRow;
  madeOnly?: boolean;
  note?: boolean;
  compact?: boolean;
  caption?: string;
}) {
  const ui = useSmokeUi();
  const e = row.entry;
  const pairHeadStands = !madeOnly && !!e && (supersededNote(row) || ui.itemView.refs);
  return (
    <div className={`smoke-results-area${compact ? " smoke-results-compact" : ""}`}>
      {e && (e.problems || []).length ? (
        <div>
          <p className="small"><b>What went wrong:</b></p>
          <ul className="small">{(e.problems || []).map((p, i) => <li key={i}>{p}</li>)}</ul>
        </div>
      ) : null}
      {e ? (
        madeOnly ? (
          <div className="smoke-media">{outputView(e)}</div>
        ) : (
          <RecordPair row={row} note={note} />
        )
      ) : (
        <p className="small muted">Nothing made yet — this case has not run.</p>
      )}
      {caption && e && !pairHeadStands ? <p className="smoke-caption">{caption}</p> : null}
      {e && ((e.fail_artifacts || []).length || (e.fail_inputs || []).length) ? (
        <FailPair row={row} />
      ) : null}
    </div>
  );
}

// The Expandable actions area: the item's acts and its contingent
// blocks (notes, known issue, the full record) live behind this one
// expansion — none of them stands open on the item's face (#852
// point 4). One exception, by the same family's other ruling
// (issue #1048): on the reviewing face the flag also stands
// outside this fold, because "flag is one tap" governs the flag's
// distance as point 4 governs the area's existence.
export function ActionsArea({ children }: { children: ReactNode }) {
  return (
    <details className="details smoke-actions-area">
      <summary>Actions</summary>
      {children}
    </details>
  );
}

// The whole anatomy below an item's heading, for the results area's
// rows and comparison cells: the same sections the review node's
// working item carries (C4). The actions area stands only when the
// item has anything to act on or to read.
export function ItemAnatomy({
  row, groupShared = false, note = true, compact = false, caption,
}: {
  row: SmokeRow;
  groupShared?: boolean;
  note?: boolean;
  compact?: boolean;
  caption?: string;
}) {
  const hasActions = !!(row.entry || (row.notes || []).length || row.known || needsEyes(row));
  return (
    <>
      {/* The landing-first case in a comparison group drops its own
          prompt fold (issue #1042): the group's prompt fold stands
          directly above it carrying the same ask, and the cell's
          copy cost the first screen its one complete case. */}
      {compact ? null : <PromptArea row={row} />}
      <ResultsArea row={row} madeOnly={groupShared} note={note} compact={compact} caption={caption} />
      {hasActions ? (
        <ActionsArea>
          <NotesBlock row={row} variant="judge" />
          <KnownBlock row={row} variant="judge" />
          <RecordFold row={row} />
        </ActionsArea>
      ) : null}
    </>
  );
}

// ---- the record's folds and pair ---------------------------------------------------
// The given/made pair as one component, so media.tsx's hook-using
// itemPair is always called unconditionally from a component body.
export function ItemPair({ row }: { row: SmokeRow }) {
  return <>{itemPair(row)}</>;
}

// The record's given/made section: a run made under a different shape
// of the test does not stand as this test's given pictures — the
// superseded note stands instead, with what it made. The note is one
// line, in the surface's state-note idiom (issue #1039): the old
// 27-word paragraph stood in place of the given pictures on two dozen
// faces at once and read as a rendering bug; the fuller account of the
// change lives on the same record, in the stale state note and the
// stale-verdict line. And the Made head carries the case's label — a
// picture scrolled under the sticky top area has neither its pair nor
// its heading on screen, so the head itself names whose it is.
// The superseded-shape line (issue #1042): one sentence, stated
// once per shared cause — at a comparison group's head when every
// member is superseded, on a standalone case's face, and nowhere
// else. The record fold and the pools suppress their copies
// (RecordPair's note prop), so a reader meets the sentence once,
// not once per rendering of the same case.
export const SUPERSEDED_NOTE =
  "Made under a different shape of this test — the inputs it kept aren't shown as this test's.";

export function supersededNote(row: SmokeRow): boolean {
  return !!row.entry && !row.entry_current && (row.entry.inputs || []).length > 0;
}

function RecordPair({ row, note = true }: { row: SmokeRow; note?: boolean }) {
  const e = row.entry!;
  if (supersededNote(row)) {
    return (
      <>
        {note ? <p className="small muted">{SUPERSEDED_NOTE}</p> : null}
        <div className="smoke-media">
          <p className="smoke-media-head">{madeHead(row)}</p>
          {outputView(e)}
        </div>
      </>
    );
  }
  return (
    <>
      {row.expects_inputs && e.inputs === undefined ? (
        <p className="small muted">
          The reference media wasn't recorded for this run — only runs since inputs started being
          kept carry it.
        </p>
      ) : null}
      <ItemPair row={row} />
    </>
  );
}

function FailPair({ row }: { row: SmokeRow }) {
  const ui = useSmokeUi();
  const e = row.entry!;
  const given = ui.itemView.refs && row.entry_current ? e.fail_inputs || [] : [];
  const made = e.fail_artifacts || [];
  const pairCls = "smoke-pair" + (given.length && made.length ? (ui.itemView.layout === "side" ? " side" : " stack") : "")
    + (given.length && made.length && ui.itemView.equalSize ? " eq" : "");
  return (
    <div className={pairCls}>
      {given.length ? (
        <div className="smoke-media">
          <p className="smoke-media-head">What it was given (the failing run)</p>
          {inputView(given)}
        </div>
      ) : null}
      {made.length ? (
        <div className="smoke-media">
          <p className="smoke-media-head">Kept from the failing run ({when(e.fail_at)})</p>
          <div>{made.map((ref) => artifactView(ref, judgeKindOf(e)))}</div>
        </div>
      ) : null}
    </div>
  );
}

// What the run was actually asked to do, in the model's own words —
// the exact request, folded away on the record.
export function RequestBlock({ row }: { row: SmokeRow }) {
  const req = row.entry?.request;
  if (!req) return null;
  const kids: ReactNode[] = [];
  const detail: string[] = [];
  if (req.workflow) detail.push(`Workflow: ${req.workflow}`);
  if (req.seed !== null && req.seed !== undefined) detail.push(`Seed ${req.seed}`);
  if (req.size) detail.push(`${req.size[0]}×${req.size[1]}`);
  if (req.models && req.models.length) detail.push(req.models.join(", "));
  if (detail.length) kids.push(<p className="small" key="d">{detail.join(" · ")}</p>);
  if (req.prompt)
    kids.push(
      <div className="smoke-ask" key="p">
        <p className="small smoke-ask-head">Prompt</p>
        <p className="small smoke-prompt">{req.prompt}</p>
      </div>,
    );
  if (req.negative)
    kids.push(
      <div className="smoke-ask" key="n">
        <p className="small smoke-ask-head">Not this</p>
        <p className="small smoke-prompt">{req.negative}</p>
      </div>,
    );
  if (!kids.length) return null;
  return (
    <details className="details smoke-setup-request">
      <summary>What was asked — the exact request</summary>
      {kids}
    </details>
  );
}

function runLine(e: SmokeEntry): string {
  const bits: string[] = [];
  if (e.at) bits.push(when(e.at));
  if (e.seconds) bits.push(duration(e.seconds));
  // Truthy on purpose: a missing reading and a recorded 0 both stay
  // off the line. The words match the old page (issue #916).
  if (e.vram_mib) bits.push(`peak card memory ${Number(e.vram_mib).toLocaleString()} MB`);
  if (e.request?.workflow) bits.push(e.request.workflow);
  if (e.request?.models && e.request.models.length) bits.push(e.request.models.join(", "));
  if (e.machine) bits.push(`ran on ${e.machine}`);
  return bits.join(" · ");
}

// Everything about the run that is bookkeeping — how long it took,
// what the checkers measured, which run and which code — folds away
// into one "Run details" fold (issue #698).
function RunDetailsFold({ row }: { row: SmokeRow }) {
  const e = row.entry!;
  const kids: ReactNode[] = [];
  const line = runLine(e);
  if (line) kids.push(<p className="small muted" key="run">{line}</p>);
  const measures = Object.entries(e.measurements || {});
  if (measures.length) {
    kids.push(
      <div className="smoke-measures" key="m">
        {measures.map(([k, v]) => (
          <span className="smoke-measure" key={k}>
            <span className="muted">{measureWord(k)}</span>
            <span>{measureValue(v)}</span>
          </span>
        ))}
      </div>,
    );
  }
  if (e.artifacts && e.artifacts.length) {
    kids.push(
      <div className="smoke-artifacts small" key="a">
        <p className="smoke-media-head">Files kept</p>
        {e.artifacts.map((ref) => artifactView(ref, judgeKindOf(e)))}
      </div>,
    );
  }
  kids.push(
    <p className="small muted" key="ids">
      {`Case ${row.case || row.id}`}
      {e.fingerprint ? ` · run ${e.fingerprint}` : ""}
    </p>,
  );
  return (
    <details className="details smoke-run-details">
      <summary>Run details</summary>
      {kids}
    </details>
  );
}

// The record's insides, shared by the standing row (its own fold),
// the comparison cell, and the review node's full-record fold.
// surface=true leaves the pair, the notes and the known block out —
// on the judging surface those stand in the working area themselves.
export function RecordKids({
  row, surface = false, inGroup = false, groupShared = false,
}: {
  row: SmokeRow;
  surface?: boolean;
  inGroup?: boolean;
  groupShared?: boolean;
}) {
  const ui = useSmokeUi();
  const e = row.entry;
  const kids: ReactNode[] = [];
  if (RECORD_NOTE_STATES.includes(row.state) && STATE_NOTES[row.state])
    kids.push(<p className="small" key="state-note">{STATE_NOTES[row.state]}</p>);
  if (row.proof_failed)
    kids.push(
      <p className="small" key="proof">
        {`The smoke proof for this case failed on ${((e && e.problems) || []).join("; ") || "its own evidence"}.`}
      </p>,
    );
  if (row.review)
    kids.push(
      <p className="small" key="reviewed">
        {`Reviewed by a person${row.review.by ? ` (${row.review.by})` : ""} ${when(row.review.at)} — it leaves the queue.`}
      </p>,
    );
  const disp = dispositionOf(row);
  if (e && disp)
    kids.push(
      <p className="small" key="disp">
        {`Dispositioned: the objection to this run was answered${disp.by ? ` by ${disp.by}` : ""} ` +
          `${when(disp.at)} — ${disp.text || "no reason recorded"}.`}
      </p>,
    );
  if (!surface) kids.push(<KnownBlock key="known" row={row} />);
  const personFail = personFailNote(row);
  if (personFail)
    kids.push(
      <p className="small" key="person-fail">
        {`Failed on a person's word: ${personFail.by || "a reader"} wrote “${personFail.text}” ` +
          "on a case the checks had passed. The note below carries the fail — close it out there " +
          "and the case's standing comes back."}
      </p>,
    );
  // The person's flag (issue #1691): the flag that parks this case
  // out of the active review queue, said once, here — who flagged
  // it, when, and her words where the flag carries them — so the
  // stand-down is never a silent disappearance wherever the record
  // opens. The line stands only while the flag is the reason the
  // case rests: the same predicate the Flagged pool stands on.
  const personFlag = inFlagged(row) ? personFlagNote(row) : null;
  if (personFlag)
    kids.push(
      <p className="small" key="person-flag">
        {`Flagged by ${personFlag.by} ${when(personFlag.at)} — parked out of the review queue ` +
          "until the flag is dispositioned." +
          (personFlag.text ? ` Her flag: “${personFlag.text}”` : "")}
      </p>,
    );
  if (row.state === "stale" && e && e.verdict)
    kids.push(
      <p className="small" key="stale-verdict">
        {`The last run ${e.verdict === "pass" ? "passed" : "failed"} — ${when(e.at)}. ` +
          "It no longer counts: what this case tests has changed since."}
      </p>,
    );
  if (e && (e.problems || []).length) {
    kids.push(
      <div key="problems">
        <p className="small"><b>What went wrong:</b></p>
        <ul className="small">{(e.problems || []).map((p, i) => <li key={i}>{p}</li>)}</ul>
      </div>,
    );
  }
  if (e && !surface) {
    if (inGroup) {
      const given = ui.itemView.refs && row.entry_current ? e.inputs || [] : [];
      if (ui.itemView.refs && !groupShared && given.length) {
        kids.push(
          <div className="smoke-media" key="given">
            <p className="smoke-media-head">Given</p>
            {inputView(given)}
          </div>,
        );
      }
      if ((e.artifacts || []).length) {
        kids.push(
          <div className="smoke-media" key="made">
            <p className="smoke-media-head">{madeHead(row)}</p>
            <div>{(e.artifacts || []).map((ref) => artifactView(ref, judgeKindOf(e)))}</div>
          </div>,
        );
      }
    } else {
      // The fold does not repeat the superseded-shape line its own
      // face already stated (issue #1042): the pair stands, the
      // sentence does not render twice for one case.
      kids.push(<RecordPair key="pair" row={row} note={false} />);
    }
  }
  if (e) kids.push(<RequestBlock key="request" row={row} />);
  if (e && e.review) kids.push(<ReviewBlock key="review" entry={e} />);
  if (e && ((e.fail_artifacts || []).length || (e.fail_inputs || []).length)) {
    kids.push(<FailPair key="fail-pair" row={row} />);
    if (e.fail_request)
      kids.push(
        <p className="small" key="fail-request">
          {`The failing run asked: ${e.fail_request.prompt || "(no prompt recorded)"}` +
            (e.fail_request.seed !== null && e.fail_request.seed !== undefined
              ? ` · seed ${e.fail_request.seed}` : "")}
        </p>,
      );
  }
  if (e) kids.push(<RunDetailsFold key="run" row={row} />);
  if (!surface) kids.push(<NotesBlock key="notes" row={row} />);
  return <>{kids}</>;
}

export function RecordFold({ row }: { row: SmokeRow }) {
  if (!row.entry && !(row.notes || []).length && !row.known) return null;
  return (
    <details className="details">
      <summary>Full record and notes</summary>
      <RecordKids row={row} />
    </details>
  );
}

// ---- the face ---------------------------------------------------------------------
export function RowHead({
  row, reviewing = false, compact = false,
}: {
  row: SmokeRow;
  reviewing?: boolean;
  compact?: boolean;
}) {
  const ui = useSmokeUi();
  const e = row.entry;
  const qual = faceQualifier(row);
  const meta: string[] = [];
  // The running marker (issue #1042): the watcher line names the
  // case the watcher is on; the same resolution marks its row here,
  // so the named case is findable in the browse. The marker words
  // follow the activity's own kind — worded as the watcher line
  // words it (issue #1052): the machine's review pass is "judging",
  // never "reviewing", which is the person's queue's word.
  const running = !!ui.runningCaseId && (row.case || row.id) === ui.runningCaseId;
  const runningWords = ui.runningCaseKind === "reviewing" ? "Judging now" : "Running now";
  // On the review surface (reviewing) the age/duration meta does NOT
  // stand on the item's face: time and benchmark info are never
  // displayed by default at the top of the item (#583, carried in
  // #890's corrected spec). The same line lives in the item's full
  // record instead — RunDetailsFold's run line carries the age and
  // the duration. The results area's rows keep their small print:
  // that is a separate, settled surface.
  if (!reviewing && !compact) {
    if (e && e.at) meta.push(when(e.at));
    if (e && e.seconds) meta.push(duration(e.seconds));
  }
  const reviewAct = needsEyes(row) && !reviewing && ui.reviewingCaseId !== row.id ? (
    <button type="button" className="btn small-btn" onClick={() => ui.openInReview(row)}>Review</button>
  ) : null;
  // The flag stands on the reviewing face (issue #1048): the
  // standing ruling is "flag is one tap" (#852), and from the face
  // the actions fold's copy was scroll + open + tap. This button
  // and the fold's are one act with two entrances — both call
  // ui.flagCase, the surface's one flag path; skip, mark-reviewed,
  // the note and the known-issue form stay in the fold (C5).
  const flagAct = reviewing ? (
    <button type="button" className="btn small-btn" onClick={() => { void ui.flagCase(row); }}>
      Flag for a look
    </button>
  ) : null;
  return (
    <>
      <div className="row between">
        <span>
          <b>{row.label}</b> <StateBadge row={row} />
          {running ? <> <span className="smoke-running-now">{runningWords}</span></> : null}
          {qual ? <> <span className="smoke-face-qual">{qual}</span></> : null}
        </span>
        {reviewAct}
        {flagAct}
      </div>
      {meta.length ? <p className="small muted smoke-face-meta">{meta.join(" · ")}</p> : null}
      {row.purpose ? (
        reviewing ? (
          // On the reviewing face the purpose clamps (issue
          // #1048): unclamped it ran sixteen lines — over a
          // third of the working item — before any picture
          // stood. It takes the qualifier note's clamp idiom
          // (#1042): the summary IS the purpose, clamped to two
          // lines; opening the fold unclamps it, the words
          // unchanged, one tap away. The browse faces keep the
          // full paragraph — their economy is a different,
          // settled surface.
          <details className="smoke-qual-details smoke-purpose">
            <summary className="small smoke-qual-clamp">{row.purpose}</summary>
          </details>
        ) : (
          <p className="small smoke-purpose">{row.purpose}</p>
        )
      ) : null}
    </>
  );
}

export function FaceNote({ row }: { row: SmokeRow }) {
  if (RECORD_NOTE_STATES.includes(row.state)) return null;
  const text = STATE_NOTES[row.state];
  return text ? <p className="small">{text}</p> : null;
}

// The qualifier's own note, in the FaceNote idiom (issue #1036):
// where a qualifier's words alone misdescribe what happened — the
// couldn't-judge review above all — the face carries what it means
// and what happens next, instead of leaving the explanation two
// folds deep in the record.
export function QualifierNote({ row, compact = false }: { row: SmokeRow; compact?: boolean }) {
  const text = faceQualifierNote(row);
  if (!text) return null;
  if (!compact) return <p className="small">{text}</p>;
  // The landing-first case's note clamps to two lines behind its
  // own expansion (issue #1042): the full note is seven lines at
  // cell width and alone pushed the first case's results below
  // the first screen. The summary IS the note, clamped; opening
  // the fold unclamps it — the words are unchanged, one tap away.
  return (
    <details className="smoke-qual-details">
      <summary className="small smoke-qual-clamp">{text}</summary>
    </details>
  );
}

// A case as it stands in the results area: its heading, its note,
// and the corrected anatomy (C5) — the prompt behind its expansion,
// the results standing, the actions behind theirs. The record
// furniture no longer leads the item (the spec-vs-build document's
// V5/A1 contradiction): the made thing is what stands here.
export function CaseRow({ row, note = true }: { row: SmokeRow; note?: boolean }) {
  return (
    <div className={`smoke-row edge-${edgeTone(row)}`}>
      <RowHead row={row} />
      <FaceNote row={row} />
      <QualifierNote row={row} />
      <ItemAnatomy row={row} note={note} />
    </div>
  );
}

// A case inside a comparison group: the same anatomy, with the
// group's shared given standing at the group level (its results
// here are its made side alone).
export function CompareCell({
  row, groupShared, note = true, compact = false,
}: {
  row: SmokeRow;
  groupShared: boolean;
  note?: boolean;
  compact?: boolean;
}) {
  return (
    <div className={`compare-cell${compact ? " landing-first" : ""}`}>
      <RowHead row={row} compact={compact} />
      <FaceNote row={row} />
      <QualifierNote row={row} compact={compact} />
      {/* The caption (issue #1048): the case's name — the same
          words as this cell's heading — standing under its made
          picture, so the picture names its case inside its own
          cell at any scroll rest. It stands only where the
          pair's own Made head does not already name the picture
          (issue #1050; ResultsArea holds the condition). */}
      <ItemAnatomy row={row} groupShared={groupShared} note={note} compact={compact} caption={row.label} />
    </div>
  );
}

// ---- methods and models (the registry's words) --------------------------------------
// A case's method is the kind of its setup, named plainly; its model
// is the model its run names. Both groupings (the review node's
// groups, the View's method folds) read the same words. A workflow
// row carries its kind itself and its id IS its setup's id; an
// action row reaches its setup through the registry's actions.
export interface RegistryShape {
  setups?: Record<string, { label?: string; kind?: string }>;
  actions?: Record<string, { label?: string; setup?: string }>;
}

export const KIND_WORD: Record<string, string> = {
  still: "Pictures", edit: "Changing pictures", "multi-ref-still": "Pictures from several references",
  review: "Checking pictures", mesh: "3D models", refine: "Refining 3D", inpaint: "Masked fixes",
  denoise: "Cleaning pictures", tile: "Tiles", "wang-tile": "Tile edges", frames: "Flat frames",
  video: "Video", audio: "Sound", segment: "Cutting out",
};
export const KIND_ORDER = [
  "still", "edit", "multi-ref-still", "inpaint", "denoise", "review", "mesh", "refine",
  "tile", "wang-tile", "frames", "audio", "video", "segment",
];

export function setupOf(row: SmokeRow, registry?: RegistryShape | null): string | null {
  if (row.kind) return row.id;
  return registry?.actions?.[row.id]?.setup || null;
}

export function kindOf(row: SmokeRow, registry?: RegistryShape | null): string | null {
  if (row.kind) return row.kind;
  const id = setupOf(row, registry);
  return (id ? registry?.setups?.[id]?.kind : undefined) || null;
}

export function methodOf(row: SmokeRow, registry?: RegistryShape | null): string {
  const kind = kindOf(row, registry);
  return kind ? KIND_WORD[kind] || kind : "Other checks";
}

export const modelOf = (row: SmokeRow): string =>
  row.entry?.request?.models?.[0] || row.entry?.review?.model || "No model recorded";
