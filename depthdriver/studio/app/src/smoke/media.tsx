// What a run was given and what it made — the artifact views, the
// given/made pair with its item-view settings, and the ask, carried
// over from the old Smoke page (views_smoke.js) with the #852
// rulings applied: no caption line names the fixture a picture came
// from (her point 2), and an ask with no text prompt is one plain
// line, "No text prompt sent.", standing alone with no heading
// (point 3).

import { useEffect, useRef, useState, type ReactNode } from "react";
import { present, viewer } from "./glb";
import type { ArtifactRef, SmokeAsk, SmokeEntry, SmokeRow } from "./types";
import { useSmokeUi } from "./ui";

// The artifacts a run kept, in the order the entry carries them
// (artifacts.file_set's canonical order: primary output first).
export function artifactsOf(entry: SmokeEntry | null | undefined): ArtifactRef[] {
  return entry && entry.artifacts ? entry.artifacts : [];
}

// The near-black line (issue #1055): a picture whose measured mean
// brightness sits under this line says so on its own block, in plain
// words under the picture. Cold, a genuinely dark picture and a
// broken one are indistinguishable standing black on a face; the
// words are what separate "dark and drawn" from "dark and broken"
// without opening the record. The line is the smoke verdicts' own
// NEAR_BLACK_BRIGHTNESS_MEAN (depthdriver/smoke/verdicts.py), drawn
// on round 9's measured evidence — the dark reference at a mean
// brightness of 10.6, the bright outputs at 110.1 and 113.9 —
// mirrored here because the rendering decision is the page's. The
// words state the measured fact only: darkness is not a defect, and
// no badge or qualifier moves for it (the face's form is #661's;
// the label rides the picture, in the caption position). The verb
// is "measures" (round 10): the label can only stand on a picture
// that decoded and was measured — a broken picture carries no
// number and no label — and the word carries that certification,
// where "is" stated a bare property a stranger could read as the
// display's failure. It is true of a given and a made alike.
//
// Round 11 (issue #1060) keys the note's register to the kind of
// judge that read the run: the verification's census found every
// measured OUTPUT under the line was a kind whose success shape
// is mostly dark — a mask, a material map, an outline, a frame, a
// normal map — and no picture-judged output stood there. A bare
// measured fact standing alone in the caption position reads as
// the picture's one salient property, and on those kinds the
// property a stranger takes from it is failure. So on an output
// of a dark-by-form kind the note names the kind's form beside
// the measurement — a fact about the kind, true whether this
// instance passed or failed. The note never grades the instance:
// an empty mask is the same kind wearing a failure its own judge
// names in words, and the case's badge carries the verdict.
// Picture-judged outputs and every given picture keep the bare
// sentence, where it does its round-9 work.
export const NEAR_BLACK_BRIGHTNESS_MEAN = 48;

// The judge kind a run's entry records — the identity part its
// fingerprint carries (judgeid.part: {"kind", ...}), riding the
// payload on every entry.
export function judgeKindOf(entry: SmokeEntry | null | undefined): string | undefined {
  return entry?.parts?.judge?.kind || undefined;
}

// The dark-by-form kinds and the form each one's note names —
// the census set of round 11's verification. Kinds outside the
// set carry no form words: their darkness is not their shape.
const DARK_FORM_WORDS: Record<string, string> = {
  mask: "A mask is black wherever it found nothing.",
  material:
    "A material map is data about a surface — its shades are values, not a picture of it.",
  outline: "An outline is a few lines on an empty ground — the ground is most of the picture.",
  frame:
    "A framed picture stands centred on its canvas — the empty canvas around it is most of the picture.",
  normal:
    "A normal map's colours name the directions a surface faces — dark there is a direction, not a shadow.",
};

export function nearBlackNote(ref: ArtifactRef, judgeKind?: string): ReactNode {
  if (
    ref.kind !== "image" ||
    typeof ref.brightness_mean !== "number" ||
    ref.brightness_mean >= NEAR_BLACK_BRIGHTNESS_MEAN
  )
    return null;
  const form = judgeKind ? DARK_FORM_WORDS[judgeKind] : undefined;
  return (
    <p className="smoke-dark-note">
      This picture measures near-black.{form ? ` ${form}` : ""}
    </p>
  );
}

// One artifact's view, by kind: a picture stands as the picture; a
// mesh stands as the shared stage's stand-in (see MeshStage) with
// its measurements reported off the artwork; a sound is a player; a
// video a player with a poster frame where the run kept one; a text
// file is a download link — its content is never loaded by the page;
// anything else is a named download. A file that is not there
// anymore says so in words — never a broken image. The judge kind
// is passed only by the paths that render a run's OUTPUTS, so the
// near-black note's kind register can never land on a given
// picture: inputs render through inputView, which passes none.
export function artifactView(ref: ArtifactRef, judgeKind?: string): ReactNode {
  if (!ref.exists) {
    return (
      <p className="smoke-shot-name text-[13px] text-ink-2">
        {ref.name} — no longer on disk.
      </p>
    );
  }
  if (ref.kind === "image") {
    return (
      <>
        <a href={ref.url} target="_blank" rel="noreferrer">
          <img className="smoke-img" src={ref.url} alt={ref.name} loading="lazy" />
        </a>
        {nearBlackNote(ref, judgeKind)}
      </>
    );
  }
  if (ref.kind === "mesh") return <MeshFold ref_={ref} />;
  if (ref.kind === "sound") return <audio className="w-full" controls src={ref.url} />;
  if (ref.kind === "video") {
    return (
      <video className="smoke-video" controls preload="metadata" src={ref.url} playsInline />
    );
  }
  return (
    <p className="smoke-shot-name text-[13px]">
      <a href={ref.url} download>
        {ref.name}
      </a>
    </p>
  );
}

// A mesh's fold: opening it claims the shared stage for this mesh
// (MeshStage.present) — standing in the queue loads no 3D payload,
// and the viewer shows the model and nothing else; the measurements
// the stage reports land in the run's Details. The summary names
// the stage's gesture (round 10): the viewer turns by dragging,
// and a closed fold is all a reader in the queue sees — the words
// are the only place the capability can be discovered.
function MeshFold({ ref_ }: { ref_: ArtifactRef }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open || !hostRef.current) return;
    const elm = viewer(ref_.preview_url || ref_.url || "", (stats) => {
      const host = hostRef.current;
      if (host) host.dataset.stats = stats;
    });
    hostRef.current.replaceChildren(elm);
    present(elm);
  }, [open, ref_.preview_url, ref_.url]);
  return (
    <details
      className="smoke-mesh"
      onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}
    >
      <summary>Look at the mesh — drag to turn it</summary>
      <div ref={hostRef} />
      <p className="text-[13px]">
        <a href={ref_.url} download>
          Download the model file
        </a>
      </p>
    </details>
  );
}

// The Made head's words: the case's label, and — on a mask-judged
// case — the ask's name after it (issue #1060): "Made — Find a
// named part (SAM 3): the head". The named part is a field
// (row.ask.prompt), and the mask is the one judge whose own
// notProven states the placement is judged by the cutout built on
// the mask, "or by eye" — the face that asks a person to judge
// the mask does not withhold the one fact that makes the disc
// readable. The scoping is the judge kind, never the prompt's
// length: the other asks are descriptions or instructions, and
// their heads stand as they are. The Input prompt fold keeps the
// full ask either way; a mask case whose ask names nothing keeps
// the plain head.
export function madeHead(row: SmokeRow): string {
  const ask = row.ask?.prompt;
  if (ask && judgeKindOf(row.entry) === "mask") return `Made — ${row.label}: ${ask}`;
  return `Made — ${row.label}`;
}

// The inputs a run was given, as pictures standing unlabelled — the
// pictures are the record (issue #852, point 2: no line names the
// fixture a picture came from). The empty state is one plain line.
export function inputView(refs: ArtifactRef[]): ReactNode {
  if (!refs.length) return <p className="text-[13px] text-ink-2">No input pictures.</p>;
  return (
    <div className="smoke-input-row">
      {refs.map((ref, i) => (
        <div className="smoke-input" key={i}>
          {artifactView(ref)}
        </div>
      ))}
    </div>
  );
}

// The made side of a pair: the run's kept outputs, standing as
// themselves. A run that kept nothing says so in words.
export function outputView(entry: SmokeEntry): ReactNode {
  const refs = artifactsOf(entry);
  if (!refs.length) return <p className="text-[13px] text-ink-2">No outputs kept.</p>;
  const judgeKind = judgeKindOf(entry);
  return (
    <>
      {refs.map((ref, i) => (
        <div key={i}>{artifactView(ref, judgeKind)}</div>
      ))}
    </>
  );
}

// What the run was asked for, standing in the item (issue #698):
// the given and the made as one pair. The pair's settings — layout,
// reference pictures on or off, same size — live on the surface's
// item-view state and persist across items (the settings' home is
// the review banner, #698); this is the pair they shape. The
// settings carry across surfaces: the same localStorage key the old
// page used, so a person's choice survives the move to this surface.
// When the reference pictures are off, the made side stands alone.
export function itemPair(row: SmokeRow): ReactNode {
  const ui = useSmokeUi();
  const entry = row.entry;
  if (!entry) return null;
  // The given side stands on what the run was actually fed — the
  // entry's kept inputs — never on what the case's definition
  // expected (issue #919): a run whose setup auto-attached a
  // reference the definition declares nothing about still shows
  // it. The definition's expectation governs only the
  // missing-record wording (record.tsx), not this showing.
  const given = (entry.inputs || []).filter((r) => r.kind === "image");
  const settings = ui.itemView;
  const pairCls =
    "smoke-pair" +
    (given.length && settings.refs ? " " + settings.layout : "") +
    (settings.equalSize ? " eq" : "");
  return (
    <div className={pairCls}>
      {given.length && settings.refs ? (
        <div className="smoke-media">
          <p className="smoke-media-head">Given</p>
          {inputView(entry.inputs || [])}
        </div>
      ) : null}
      <div className="smoke-media">
        {settings.refs ? <p className="smoke-media-head">{madeHead(row)}</p> : null}
        {outputView(entry)}
      </div>
    </div>
  );
}

// The ask, in words: what the case asked the run to do, standing
// wherever the case's evidence stands. A run asked nothing in text
// is ONE plain line — "No text prompt sent." — with no heading over
// it (issue #852, point 3): the old page's "What it was asked"
// section, standing open over an empty ask, is exactly what she
// called out. Given pictures, a mask or a mesh are named as the
// files they are.
export function askBlock(ask: SmokeAsk | null | undefined): ReactNode {
  const a = ask || {};
  if (!a.prompt) return <p className="text-[13.5px]">No text prompt sent.</p>;
  return (
    <div>
      <p className="smoke-prompt whitespace-pre-wrap">{a.prompt}</p>
      {a.negative ? (
        <p className="text-[13px] text-ink-2">
          <span className="font-semibold text-ink">Avoid:</span> {a.negative}
        </p>
      ) : null}
      {(a.pictures || []).length ? (
        <p className="text-[13px] text-ink-2">
          Given pictures: {(a.pictures || []).join(", ")}
        </p>
      ) : null}
      {a.mask ? <p className="text-[13px] text-ink-2">Mask: {a.mask}</p> : null}
      {a.mesh ? <p className="text-[13px] text-ink-2">Mesh: {a.mesh}</p> : null}
    </div>
  );
}
