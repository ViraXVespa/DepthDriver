// The subject page (design §7.2): "where does this stand, and what's
// next?" A pipeline, drawn once, always the same shape: the header
// line (name, type, standing in one line — the header itself carries
// the name; this line says where it stands), the current step
// expanded in place at the top (its waiting pictures, its primary
// action — the current step IS the top of the page; there is no
// separate Continue button), the full step list in stage groups
// (Idea / Shape / Make / Finish), one line each — name, state word,
// and the step's own thumbnail, the picture the chain currently holds
// for it — done steps collapsed to that line, a locked step saying
// what unlocks it only when its own screen is opened, and at the very
// bottom the small labelled doors: About · Art · Links · the record,
// folded, below the work, never between the user and it. The steps
// editor and the step-previews switch live under their own fold with
// the step list they change.

import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useToast } from "../shell/toast";
import { TypedField } from "./StepWorkbench";
import {
  compileChain, faceOf, fetchInfoFull, fetchSubject, fetchSubjectsList, fileToBase64, fileUrl, human,
  linkSubject, linkTyped, picKindWord, primaryFor, refsFillApprove, refsFillCancel, refsFillReject, refsFillStart, refsFillStatus, refsKept,
  refsLift, refsPlace, refsPreviewRule, refsRemove, refsSaveRules, refsSeed, refsUpload, removeRefFamily,
  saveRefFamily, setChain, setFacetValue, setPreview, setStep, stepBadge, toneBadge, when,
  PICTURE_WORD, type ChainEdit, type LinkRow, type RefEntry, type RefFill, type Relation,
  type StepRow, type SubjectPayload,
} from "./make-api";

export interface SubjectProps { subjectId: string }

const primaryCls = "flex min-h-[var(--tap)] w-full items-center justify-center rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-[var(--primary-foreground)] no-underline";
const secondaryCls = "flex min-h-[var(--tap)] w-full items-center rounded-ctl border border-line bg-panel-2 px-3 text-left text-ink no-underline";
const smallBtnCls = "min-h-[var(--tap)] min-w-[var(--tap)] rounded-ctl border border-line bg-panel-2 px-3 text-ink";
const inputCls = "min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-3 py-2 text-ink";

const stepHref = (sid: string, stepId: string) => `/app/subject/${encodeURIComponent(sid)}/step/${encodeURIComponent(stepId)}`;
const picHref = (sid: string, stepId: string, path: string) =>
  `/app/picture?subject=${encodeURIComponent(sid)}&step=${encodeURIComponent(stepId)}&path=${encodeURIComponent(path)}`;

function Door({ id, summary, children }: { id: string; summary: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-card border border-line bg-panel shadow-card" data-door={id}>
      <button type="button" aria-expanded={open} onClick={() => setOpen((v) => !v)}
        className="t-body flex min-h-[var(--tap)] w-full items-center justify-between px-3 py-2 text-left font-semibold">
        <span>{summary}</span><span aria-hidden="true">{open ? "▾" : "▸"}</span>
      </button>
      {open ? <div className="space-y-3 px-3 pb-3">{children}</div> : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// The current step, expanded in place at the top
// ---------------------------------------------------------------------------

function CurrentStepCard({ data, step, next }: { data: SubjectPayload; step: StepRow; next?: StepRow }) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchInfoFull, retry: false });
  const sid = data.subject.id;
  const waiting = data.stills.filter((x) => x.step === step.id && x.state === "pending");

  if (!step.available && step.status !== "done") {
    return (
      <div className="rounded-card border border-line bg-panel p-3 shadow-card">
        <p className="t-micro text-ink-2">Current step</p>
        <p className="t-title mt-1">{step.label}</p>
        <p className="t-body mt-2 text-ink-2">{`Finish ${step.blocked_by_label} first — steps are approved in order.`}</p>
        {step.blocked_by ? (
          <a className={`${primaryCls} mt-3`} href={stepHref(sid, step.blocked_by)}>{`Go to ${step.blocked_by_label}`}</a>
        ) : null}
      </div>
    );
  }
  const primary = primaryFor(data, step, next, infoQuery.data ?? null);
  const approveDirect = async () => {
    try {
      await setStep(sid, step.id, { action: "finish" });
      show(`${step.label} approved.`, "done");
      void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
    } catch (e) {
      show(e instanceof Error ? e.message : "That didn't go through.", "failed");
    }
  };
  return (
    <div className="rounded-card border border-line bg-panel p-3 shadow-card">
      <p className="t-micro text-ink-2">Current step</p>
      <p className="t-title mt-1">{step.label}</p>
      {waiting.length ? (
        <div className="mt-3 grid grid-cols-3 gap-2">
          {waiting.map((x) => (
            <a key={x.path} href={picHref(sid, step.id, x.path)} className="relative block overflow-hidden rounded-ctl border border-line">
              {x.kind === "still" || x.kind === "clip"
                ? <img src={fileUrl(x.path, x.mtime)} alt="" loading="lazy" className="block aspect-square w-full object-cover" />
                : <span className="t-small flex aspect-square items-center justify-center bg-panel-2">{x.kind === "mesh" ? "3D" : x.kind === "sound" ? "Sound" : "Video"}</span>}
              <span className="t-small absolute bottom-1 left-1 rounded-badge bg-panel px-1">{picKindWord(x)}</span>
            </a>
          ))}
        </div>
      ) : null}
      {primary ? (
        primary.kind === "approve" && step.can_finish ? (
          <button type="button" className={`${primaryCls} mt-3`} onClick={() => void approveDirect()}>{primary.label}</button>
        ) : primary.kind === "approve" ? (
          // Approving needs the step's own screen — its form, its
          // blockers stated in place (§7.3). From here the honest act
          // is opening it.
          <a className={`${primaryCls} mt-3`} href={stepHref(sid, step.id)}>{`Open ${step.label}`}</a>
        ) : primary.kind === "review" && waiting[0] ? (
          <a className={`${primaryCls} mt-3`} href={picHref(sid, step.id, waiting[0].path)}>{primary.label}</a>
        ) : primary.kind === "job" ? (
          <a className={`${primaryCls} mt-3`} href="/app/jobs">{primary.label}</a>
        ) : primary.kind === "continue" && next ? (
          <a className={`${primaryCls} mt-3`} href={stepHref(sid, next.id)}>{primary.label}</a>
        ) : (
          <a className={`${primaryCls} mt-3`} href={stepHref(sid, step.id)}>{primary.label}</a>
        )
      ) : null}
      {!(primary?.kind === "approve" && !step.can_finish) ? (
        <a href={stepHref(sid, step.id)} className="mt-2 flex min-h-[var(--tap)] items-center rounded-ctl px-3 no-underline">
          <span className="flex-1">
            <span className="t-body block font-semibold">{`Open ${step.label}`}</span>
            <span className="t-small block text-ink-2">The step's own screen — its fields and its other actions</span>
          </span>
        </a>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// The step list, in stage groups
// ---------------------------------------------------------------------------

function StepRowLine({ sid, step, index }: { sid: string; step: StepRow; index: number }) {
  const locked = !step.available && step.status !== "done" && step.status !== "bypassed";
  const badge = stepBadge(step);
  return (
    <a href={stepHref(sid, step.id)}
      className="flex min-h-[var(--tap)] items-center gap-3 rounded-ctl px-2 py-1 no-underline">
      {step.preview ? (
        <img src={fileUrl(step.preview)} alt="" loading="lazy" className="h-11 w-11 flex-none rounded-ctl object-cover" />
      ) : (
        <span className={`t-body flex h-11 w-11 flex-none items-center justify-center rounded-ctl bg-panel-2 ${locked ? "text-ink-3" : "text-ink"}`}>
          {step.status === "done" ? "✓" : String(index + 1)}
        </span>
      )}
      <span className="min-w-0 flex-1">
        <span className="t-body block font-semibold">{step.label}</span>
        <span className="t-small block text-ink-2">
          {step.status === "bypassed" ? "Switched off on this subject"
            : step.pending ? `${step.pending} picture${step.pending === 1 ? "" : "s"} waiting` : ""}
        </span>
      </span>
      <span className={toneBadge(badge.tone)}>{badge.word}</span>
    </a>
  );
}

// ---------------------------------------------------------------------------
// About — the facets (About / Lines in the old tree), edited in place
// ---------------------------------------------------------------------------

function FacetBlock({ data, facetId }: { data: SubjectPayload; facetId: string }) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  const doc = data.subject;
  const spec = data.facets.find((f) => f.id === facetId);
  const subjectsQuery = useQuery({ queryKey: ["subjects"], queryFn: fetchSubjectsList, retry: false });
  const [values, setValues] = useState<Record<string, unknown> | null>(null);
  const [lines, setLines] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!spec) return null;
  const current = (doc.facets ?? {})[spec.id];

  if (spec.kind === "list") {
    const text = lines ?? (Array.isArray(current) ? (current as string[]) : []).join("\n");
    const save = async () => {
      try {
        const res = await setFacetValue(doc.type, doc.id, spec.id, text.split("\n").map((s) => s.trim()).filter(Boolean));
        show("Saved.", "done");
        if (res.flagged.length) {
          show(`Connected things might need a look: ${res.flagged.map((f) => f.name ?? human(f.id)).join(", ")}`, "attention");
        }
        void queryClient.invalidateQueries({ queryKey: ["subject", doc.id] });
      } catch (e) {
        setError(e instanceof Error ? e.message : "That didn't go through.");
      }
    };
    return (
      <div className="rounded-ctl bg-panel-2 p-3">
        <p className="t-body font-semibold">{spec.label}</p>
        <p className="t-small mt-1 text-ink-2">One tag per line. Short words that describe this subject; they are saved with it and go out with the project's data.</p>
        <textarea className={`${inputCls} mt-2`} rows={3} placeholder="One per line" value={text}
          onChange={(e) => setLines(e.target.value)} />
        {error ? <p className="t-small mt-2 text-fail">{error}</p> : null}
        <button type="button" className={`${secondaryCls} mt-2 justify-center`} onClick={() => void save()}>{`Save ${spec.label.toLowerCase()}`}</button>
      </div>
    );
  }
  const obj = values ?? ((current && typeof current === "object" ? current : {}) as Record<string, unknown>);
  const saveField = async (key: string, value: unknown) => {
    try {
      const res = await setFacetValue(doc.type, doc.id, `${spec.id}.${key}`, value);
      show("Saved.", "done");
      if (res.flagged.length) {
        show(`Connected things might need a look: ${res.flagged.map((f) => f.name ?? human(f.id)).join(", ")}`, "attention");
      }
      void queryClient.invalidateQueries({ queryKey: ["subject", doc.id] });
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't go through.");
    }
  };
  return (
    <div className="rounded-ctl bg-panel-2 p-3">
      <p className="t-body font-semibold">{spec.label}</p>
      <div className="mt-3 space-y-4">
        {spec.fields.map((f) => (
          <TypedField key={f.key} field={f} value={obj[f.key]} readOnly={false}
            subjects={subjectsQuery.data ?? []}
            onChange={(v) => { setValues({ ...obj, [f.key]: v }); void saveField(f.key, v); }} />
        ))}
      </div>
      {spec.id === "lore" && data.source_file ? (
        <p className="t-small mt-2 text-ink-2">
          <a href={fileUrl(data.source_file)}>Original file</a>
        </p>
      ) : null}
      {error ? <p className="t-small mt-2 text-fail">{error}</p> : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Links — standing links, checked pairs, "subject of", and connecting
// ---------------------------------------------------------------------------

const PAIR_CLAIM_WORD: Record<string, string> = {
  absent: "Absent — checked", unattested: "Unattested", distinct: "Distinct", "co-present": "Co-present only",
};

function propDecl(declared: unknown): { kind: string; values: string[]; many: boolean; required: boolean } {
  if (declared && typeof declared === "object") {
    const d = declared as { kind?: string; values?: string[]; many?: boolean; required?: boolean };
    return { kind: d.kind ?? "", values: d.values ?? [], many: !!d.many, required: !!d.required };
  }
  return { kind: String(declared ?? ""), values: [], many: false, required: false };
}

function TypedLinkForm({ data }: { data: SubjectPayload }) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  const doc = data.subject;
  const rels = data.relations;
  const subjectsQuery = useQuery({ queryKey: ["subjects"], queryFn: fetchSubjectsList, retry: false });
  const all = subjectsQuery.data ?? [];
  const [relId, setRelId] = useState(rels[0]?.id ?? "");
  const [to, setTo] = useState("");
  const [about, setAbout] = useState("");
  const [props, setProps] = useState<Record<string, unknown>>({});
  const [phaseSeq, setPhaseSeq] = useState("");
  const [phaseScope, setPhaseScope] = useState("");
  const [fromKind, setFromKind] = useState(false);
  const [toKind, setToKind] = useState(false);
  const [partial, setPartial] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rel = rels.find((r) => r.id === relId) ?? rels[0];
  if (!rel) return null;
  const pool = all.filter((s) => s.id !== doc.id && (rel.to ?? []).includes(s.type));
  const aboutPool = all.filter((s) => s.id !== doc.id && `${s.type}/${s.id}` !== to);
  const propEntries = Object.entries(rel.props ?? {});

  const add = async () => {
    if (!to) { show("Pick one to link to.", "attention"); return; }
    const cleanProps: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(props)) if (v !== undefined) cleanProps[k] = v;
    const body: Record<string, unknown> = { rel: rel.id, target: to, props: cleanProps };
    if (about) body.about = about;
    if (phaseSeq) {
      const phase: { seq: number; scope?: string } = { seq: Number(phaseSeq) };
      if (phaseScope.trim()) phase.scope = phaseScope.trim();
      body.phase = phase;
    }
    if (fromKind) body.from_kind = true;
    if (toKind) body.to_kind = true;
    if (partial) body.participation = "partial";
    try {
      await linkTyped(doc.type, doc.id, body);
      show("Connected.", "done");
      void queryClient.invalidateQueries({ queryKey: ["subject", doc.id] });
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't go through.");
    }
  };
  return (
    <div className="rounded-ctl bg-panel-2 p-3">
      <p className="t-body font-semibold">Link to something</p>
      <div className="mt-3 space-y-4">
        <label className="block">
          <span className="t-body block">How</span>
          <select className={`${inputCls} mt-2`} value={rel.id} onChange={(e) => { setRelId(e.target.value); setProps({}); }}>
            {rels.map((r) => <option key={r.id} value={r.id}>{human(r.id)}</option>)}
          </select>
        </label>
        <label className="block">
          <span className="t-body block">What</span>
          <select className={`${inputCls} mt-2`} value={to} onChange={(e) => setTo(e.target.value)}>
            <option value="">{pool.length ? "Pick one" : "None made yet"}</option>
            {pool.map((s) => <option key={s.id} value={`${s.type}/${s.id}`}>{`${s.name} (${human(s.type).toLowerCase()})`}</option>)}
          </select>
        </label>
        <label className="block">
          <span className="t-body block">About (optional)</span>
          <select className={`${inputCls} mt-2`} value={about} onChange={(e) => setAbout(e.target.value)}>
            <option value="">Not about anyone</option>
            {aboutPool.map((s) => <option key={s.id} value={`${s.type}/${s.id}`}>{`${s.name} (${human(s.type).toLowerCase()})`}</option>)}
          </select>
        </label>
        {propEntries.map(([key, declared]) => {
          const decl = propDecl(declared);
          const label = human(key) + (decl.required ? "" : " (optional)");
          if (decl.kind === "choice") {
            const on = new Set(Array.isArray(props[key]) ? (props[key] as string[]) : props[key] ? [props[key] as string] : []);
            return (
              <div key={key}>
                <span className="t-body block">{label}</span>
                <div className="mt-2 flex flex-wrap gap-2">
                  {decl.values.map((v) => (
                    <button key={v} type="button" aria-pressed={on.has(v)}
                      className={`min-h-[var(--tap)] rounded-ctl border px-3 ${on.has(v) ? "border-brand bg-brand font-semibold text-[var(--primary-foreground)]" : "border-line bg-panel text-ink"}`}
                      onClick={() => {
                        const next = new Set(on);
                        if (next.has(v)) next.delete(v);
                        else { if (!decl.many) next.clear(); next.add(v); }
                        const ordered = decl.values.filter((x) => next.has(x));
                        setProps((p) => ({ ...p, [key]: !ordered.length ? undefined : decl.many ? ordered : ordered[0] }));
                      }}>
                      {v}
                    </button>
                  ))}
                </div>
              </div>
            );
          }
          if (decl.kind === "bool") {
            return (
              <label key={key} className="flex min-h-[var(--tap)] items-center gap-3">
                <input type="checkbox" checked={!!props[key]} onChange={(e) => setProps((p) => ({ ...p, [key]: e.target.checked }))} />
                <span className="t-body">{label}</span>
              </label>
            );
          }
          return (
            <label key={key} className="block">
              <span className="t-body block">{label}</span>
              <input type={decl.kind === "number" ? "number" : "text"} className={`${inputCls} mt-2`}
                onChange={(e) => setProps((p) => ({
                  ...p,
                  [key]: decl.kind === "number" ? (e.target.value === "" ? undefined : Number(e.target.value))
                    : (e.target.value.trim() === "" ? undefined : e.target.value.trim()),
                }))} />
            </label>
          );
        })}
        <label className="block">
          <span className="t-body block">Phase (optional)</span>
          <input type="number" min={1} step={1} className={`${inputCls} mt-2`} value={phaseSeq} onChange={(e) => setPhaseSeq(e.target.value)} />
        </label>
        <label className="block">
          <span className="t-body block">Phase span (optional)</span>
          <input type="text" className={`${inputCls} mt-2`} value={phaseScope} onChange={(e) => setPhaseScope(e.target.value)} />
        </label>
        <label className="flex min-h-[var(--tap)] items-center gap-3">
          <input type="checkbox" checked={fromKind} onChange={(e) => setFromKind(e.target.checked)} />
          <span className="t-body">This subject's end names a kind (optional)</span>
        </label>
        <label className="flex min-h-[var(--tap)] items-center gap-3">
          <input type="checkbox" checked={toKind} onChange={(e) => setToKind(e.target.checked)} />
          <span className="t-body">The other end names a kind (optional)</span>
        </label>
        <label className="flex min-h-[var(--tap)] items-center gap-3">
          <input type="checkbox" checked={partial} onChange={(e) => setPartial(e.target.checked)} />
          <span className="t-body">The claim is only part of the whole (optional)</span>
        </label>
      </div>
      {error ? <p className="t-small mt-2 text-fail">{error}</p> : null}
      <button type="button" className={`${primaryCls} mt-3`} onClick={() => void add()}>Connect</button>
    </div>
  );
}

function SimpleLinkForm({ data }: { data: SubjectPayload }) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  const doc = data.subject;
  const subjectsQuery = useQuery({ queryKey: ["subjects"], queryFn: fetchSubjectsList, retry: false });
  const [to, setTo] = useState("");
  const [rel, setRel] = useState("");
  const add = async () => {
    if (!to || !rel.trim()) { show("Pick one and say how they connect.", "attention"); return; }
    try {
      await linkSubject(doc.id, { rel: rel.trim(), to });
      show("Connected.", "done");
      void queryClient.invalidateQueries({ queryKey: ["subject", doc.id] });
    } catch (e) {
      show(e instanceof Error ? e.message : "That didn't go through.", "failed");
    }
  };
  return (
    <div className="rounded-ctl bg-panel-2 p-3">
      <p className="t-body font-semibold">Connect to something</p>
      <label className="mt-3 block">
        <span className="t-body block">What</span>
        <select className={`${inputCls} mt-2`} value={to} onChange={(e) => setTo(e.target.value)}>
          <option value="">Pick one</option>
          {(subjectsQuery.data ?? []).filter((s) => s.id !== doc.id).map((s) => (
            <option key={s.id} value={s.id}>{`${s.name} (${human(s.type).toLowerCase()})`}</option>
          ))}
        </select>
      </label>
      <label className="mt-3 block">
        <span className="t-body block">How</span>
        <input type="text" className={`${inputCls} mt-2`} placeholder="How they connect, e.g. wears, drops, talks to"
          value={rel} onChange={(e) => setRel(e.target.value)} />
      </label>
      <button type="button" className={`${primaryCls} mt-3`} onClick={() => void add()}>Connect</button>
    </div>
  );
}

function LinkChip({ link, rels }: { link: LinkRow; rels: Relation[] }) {
  const neighbourKind = link.direction === "out" ? link.to_kind : link.from_kind;
  const ownKind = link.direction === "out" ? link.from_kind : link.to_kind;
  const name = link.name ?? human(link.id);
  const rel = rels.find((r) => r.id === link.rel || r.inverse === link.rel);
  const declared = rel?.props ?? {};
  const chips: string[] = [];
  for (const [key, raw] of Object.entries(declared)) {
    const val = link[key];
    if (val === "" || val === null || val === undefined) continue;
    const decl = propDecl(raw);
    if (decl.kind === "choice") {
      const values = Array.isArray(val) ? (val as string[]) : [String(val)];
      const sorted = [...values].sort((a, b) => {
        const ia = decl.values.indexOf(a); const ib = decl.values.indexOf(b);
        return (ia < 0 ? decl.values.length : ia) - (ib < 0 ? decl.values.length : ib);
      });
      for (const v of sorted) chips.push(`${human(key)}: ${v}`);
    } else if (key === "register") {
      chips.push(String(val));
    }
  }
  if ("stance" in link && !chips.some((c) => c.startsWith("Stance"))) {
    const val = link.stance;
    for (const v of Array.isArray(val) ? val : [val]) if (v) chips.push(`Stance: ${String(v)}`);
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      {ownKind ? <span className="t-small text-ink-2">This subject's kind</span> : null}
      {link.participation ? <span className={toneBadge("warn")}>in part</span> : null}
      {neighbourKind ? <span className={toneBadge("unknown")}>kind</span> : null}
      {link.missing ? (
        <span className="t-body font-semibold text-fail">{`${human(link.rel)}: ${neighbourKind ? `${name}'s kind` : name}`}</span>
      ) : (
        <a href={`/app/subject/${encodeURIComponent(link.id)}`} className="t-body font-semibold">
          {`${human(link.rel)}: ${neighbourKind ? `${name}'s kind` : name}`}
        </a>
      )}
      {chips.map((c) => <span key={c} className={toneBadge("unknown")}>{c}</span>)}
      {link.about ? (
        <a href={`/app/subject/${encodeURIComponent(link.about.id)}`} className="t-small">{`about: ${link.about.name ?? human(link.about.id)}`}</a>
      ) : null}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Art — the references pool against its plan
// ---------------------------------------------------------------------------

const REF_SOURCE_WORD: Record<string, string> = {
  provided: "Provided by you", generated: "Made by DepthDriver", kept: "One of its own pictures", external: "Made outside DepthDriver",
};
const refName = (entry: { name?: string }) => human(String(entry.name ?? "picture").replace(/\.[a-z0-9]+$/i, ""));

function useRefPost(sid: string) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  return async (run: () => Promise<unknown>, okWord?: string) => {
    try {
      await run();
      if (okWord) show(okWord, "done");
      void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
    } catch (e) {
      show(e instanceof Error ? e.message : "That didn't go through.", "failed");
    }
  };
}

function RefEntryRow({ data, entry }: { data: SubjectPayload; entry: RefEntry }) {
  const sid = data.subject.id;
  const post = useRefPost(sid);
  const [placing, setPlacing] = useState(false);
  const isSample = data.refs.sample === entry.path;
  return (
    <div className="rounded-ctl bg-panel-2 p-2">
      <div className="flex min-h-[var(--tap)] items-center gap-3">
        {entry.file
          ? <img src={fileUrl(entry.file)} alt="" loading="lazy" className="h-12 w-12 flex-none rounded-ctl object-cover" />
          : <span className="t-small flex h-12 w-12 flex-none items-center justify-center rounded-ctl bg-panel text-ink-2">Gone</span>}
        <div className="min-w-0 flex-1">
          <p className="t-body font-semibold">{refName(entry)}</p>
          <p className="t-small text-ink-2">
            {entry.exists ? REF_SOURCE_WORD[entry.source ?? ""] ?? "Provided by you" : "The file is not there — take it out, or put it back"}
          </p>
          {isSample ? <span className={toneBadge("unknown")}>Sample source</span> : null}
        </div>
        <button type="button" className={smallBtnCls} onClick={() => setPlacing((v) => !v)}>{entry.family ? "Move" : "Place"}</button>
        {!isSample ? (
          <button type="button" className={smallBtnCls}
            onClick={() => void post(() => refsSeed(sid, { name: entry.path }), "Sample source set.")}>Make sample</button>
        ) : null}
        <button type="button" className={smallBtnCls}
          onClick={() => void post(() => refsRemove(sid, { name: entry.path }), "Taken out of the pool.")}>Take out</button>
      </div>
      {placing ? (
        <div className="mt-2 space-y-2">
          {data.refs.families.map((fam) => fam.slots.map((slot) => {
            const here = entry.family === fam.id && entry.slot === slot.id;
            return (
              <button key={`${fam.id}/${slot.id}`} type="button" className={`${secondaryCls} ${here ? "border-brand" : ""}`}
                onClick={() => void post(() => refsPlace(sid, { name: entry.path, family: fam.id, slot: slot.id }), `Now in ${fam.label} — ${slot.label}.`)}>
                {`${fam.label} — ${slot.label}${here ? " (where it is)" : ""}`}
              </button>
            );
          }))}
          <button type="button" className={`${secondaryCls} ${!entry.family ? "border-brand" : ""}`}
            onClick={() => void post(() => refsPlace(sid, { name: entry.path }), "Back in the loose pool.")}>
            Loose pool — placed nowhere
          </button>
        </div>
      ) : null}
    </div>
  );
}

function RefFillRow({ data, fill, label }: { data: SubjectPayload; fill: RefFill; label: string }) {
  const sid = data.subject.id;
  const post = useRefPost(sid);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="rounded-ctl bg-panel-2 p-2">
      <div className="flex min-h-[var(--tap)] items-center gap-3">
        {fill.file
          ? <img src={fileUrl(fill.file)} alt="" loading="lazy" className="h-12 w-12 flex-none rounded-ctl object-cover" />
          : <span className="t-small flex h-12 w-12 flex-none items-center justify-center rounded-ctl bg-panel text-ink-2">Gone</span>}
        <div className="min-w-0 flex-1">
          <p className="t-body font-semibold">{refName(fill)}</p>
          <p className="t-small text-ink-2">
            {fill.exists === false ? "The file is not there — turn it back, or put it back"
              : `Made by DepthDriver${fill.simulated ? " (practice)" : ""} — passed the checks${fill.tune ? ", after a repair" : ""}, and waits for your word`}
          </p>
        </div>
        <button type="button" className={smallBtnCls}
          onClick={() => void post(() => refsFillApprove(sid, fill.path), "In the pool.")}>Approve</button>
        <button type="button" className={smallBtnCls} onClick={() => setRejecting((v) => !v)}>Turn back</button>
      </div>
      {rejecting ? (
        <div className="mt-2">
          <p className="t-small text-ink-2">{`Turn back the ${label} fill? The picture stays in the subject's folder as the record of the try — it never joins the pool.`}</p>
          <textarea className={`${inputCls} mt-2`} rows={3} placeholder="Why is it wrong? Your words are kept on the slot"
            value={reason} onChange={(e) => setReason(e.target.value)} />
          {error ? <p className="t-small mt-1 text-fail">{error}</p> : null}
          <button type="button" className={`${secondaryCls} mt-2 justify-center`}
            onClick={() => {
              if (!reason.trim()) { setError("Say why — the reason is kept on the slot, so the next try can do better."); return; }
              void post(() => refsFillReject(sid, fill.path, reason.trim()), "Turned back.");
            }}>
            Turn it back
          </button>
        </div>
      ) : null}
    </div>
  );
}

function fillAttemptWords(attempt: RefEntry extends never ? never : { state: string; reason?: string; checks?: { failed?: string[] } } | null | undefined): string | null {
  if (!attempt) return null;
  if (attempt.state === "rejected") return `Last try: you turned it back — ${attempt.reason || "no reason recorded"}. Name the slot to try again.`;
  if (attempt.state === "failed") return `Last try: the checks failed it (${((attempt.checks ?? {}).failed ?? []).join(", ") || "the checks"}), so nothing was proposed.`;
  if (attempt.state === "unjudged") return "Last try: the checks could not be read, so nothing was proposed.";
  return null;
}

function AddRefControl({ data, target }: { data: SubjectPayload; target?: { family: string; slot: string; label: string } }) {
  const sid = data.subject.id;
  const post = useRefPost(sid);
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  if (!open) {
    return (
      <button type="button" className={secondaryCls} onClick={() => setOpen(true)}>
        {target ? `Add a picture — ${target.label}` : "Add a picture"}
      </button>
    );
  }
  const upload = async () => {
    if (!file) return;
    const data64 = await fileToBase64(file);
    const body: Record<string, unknown> = { filename: file.name, data: data64 };
    if (target) { body.family = target.family; body.slot = target.slot; }
    await post(() => refsUpload(sid, body), "Added to the pool.");
    setOpen(false);
  };
  return (
    <div className="rounded-ctl bg-panel-2 p-3">
      <p className="t-body font-semibold">{target ? `Add a picture — ${target.label}` : "Add a picture"}</p>
      <p className="t-small mt-1 text-ink-2">
        {target ? "It lands in this slot. The picture is copied into the subject's own folder, so it stays with the project."
          : "It lands in the loose pool — place it afterwards to say what it is for. The picture is copied into the subject's own folder, so it stays with the project."}
      </p>
      <input type="file" accept="image/png,image/jpeg,image/webp" className={`${inputCls} mt-2`}
        onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <button type="button" className={`${primaryCls} mt-2`} onClick={() => void upload()}>Add it</button>
      {(data.refs.addable ?? []).length ? (
        <>
          <p className="t-body mt-3 font-semibold">Or one this subject already has</p>
          <div className="mt-2 space-y-2">
            {data.refs.addable.map((a) => (
              <button key={a.path} type="button" className={secondaryCls}
                onClick={() => {
                  const body: Record<string, unknown> = { path: a.path };
                  if (target) { body.family = target.family; body.slot = target.slot; }
                  void post(() => refsKept(sid, body), "Added to the pool.");
                  setOpen(false);
                }}>
                {human(a.name.replace(/\.[a-z0-9]+$/i, ""))}
              </button>
            ))}
          </div>
        </>
      ) : null}
      <button type="button" className={`${secondaryCls} mt-2 justify-center`} onClick={() => setOpen(false)}>Not now</button>
    </div>
  );
}

function SituationsBlock({ data }: { data: SubjectPayload }) {
  const sid = data.subject.id;
  const post = useRefPost(sid);
  const sit = data.refs.situations;
  const own = sit.subject ?? [];
  const [step, setStep] = useState("");
  const [kind, setKind] = useState("");
  const [workflow, setWorkflow] = useState("");
  const [use, setUse] = useState<string[]>([]);
  const [preview, setPreview] = useState<string>("Say when the rule is for and what it should feed — its effect reads here, in words, before you save it.");

  const shown = (s: { words: string; fed?: string[]; empty?: string[]; missing?: string[] }, onRemove?: () => void) => (
    <div className="rounded-ctl bg-panel-2 p-3">
      <p className="t-body">{s.words}</p>
      {(s.fed ?? []).length
        ? <p className="t-small mt-1 text-ink-2">{`Would feed: ${(s.fed ?? []).join(", ")}.`}</p>
        : <p className="t-small mt-1 text-ink-2">Would feed nothing yet — the families it names hold no pictures.</p>}
      {(s.empty ?? []).map((name) => <p key={name} className="t-small text-ink-2">{`${human(name)} holds no picture yet.`}</p>)}
      {(s.missing ?? []).map((path) => <p key={path} className="t-small text-ink-2">{`${path.split("/").pop()} names a file that is not there, so it would be skipped.`}</p>)}
      {onRemove ? (
        <button type="button" className={`${smallBtnCls} mt-2`} onClick={onRemove}>Take away</button>
      ) : null}
    </div>
  );

  const updatePreview = async (nextUse: string[], nextWhen: { step: string; kind: string; workflow: string }) => {
    const when: Record<string, string> = {};
    if (nextWhen.step) when.step = nextWhen.step;
    if (nextWhen.kind) when.kind = nextWhen.kind;
    if (nextWhen.workflow) when.workflow = nextWhen.workflow;
    if (!Object.keys(when).length || !nextUse.length) {
      setPreview("Say when the rule is for and what it should feed — its effect reads here, in words, before you save it.");
      return;
    }
    try {
      const res = await refsPreviewRule(sid, { when, use: nextUse });
      if (res.error) setPreview(res.error);
      else setPreview([res.words ?? "", ...(res.lines ?? [])].filter(Boolean).join(" "));
    } catch {
      /* the preview is a courtesy; saving still speaks for itself */
    }
  };

  return (
    <div className="space-y-3">
      <p className="t-body font-semibold">Situations</p>
      <p className="t-small text-ink-2">
        Rules that choose this subject's references for you. When a run matches, it is fed the families the rule names, in order — after anything picked for that run, before the identity that goes in by default. Set them up once; the common runs then go hands-off.
      </p>
      {own.map((s, i) => (
        <div key={i}>{shown(s, () => void post(
          () => refsSaveRules(sid, own.filter((_, j) => j !== i).map((x) => x.rule)), "Situation taken away."))}</div>
      ))}
      {!own.length ? <p className="t-small text-ink-2">None of its own yet — write the first one below.</p> : null}
      {(sit.type ?? []).length ? (
        <>
          <p className="t-body font-semibold">{`From the ${human(data.subject.type)} type`}</p>
          <p className="t-small text-ink-2">Every subject of this type follows these. They are the type's own — they change in the type's declaration, not here.</p>
          {(sit.type ?? []).map((s, i) => <div key={i}>{shown(s)}</div>)}
        </>
      ) : null}
      <p className="t-body font-semibold">Write a Situation</p>
      {([
        ["The step it is for", sit.steps ?? [], step, setStep, "Any step"],
        ["The kind of run it is for", sit.kinds ?? [], kind, setKind, "Any kind of run"],
        ["The workflow it is for", sit.workflows ?? [], workflow, setWorkflow, "Any workflow"],
      ] as const).map(([label, choices, val, set, anyWord]) => (
        <label key={label} className="block">
          <span className="t-small text-ink-2">{label}</span>
          <select className={`${inputCls} mt-1`} value={val}
            onChange={(e) => {
              set(e.target.value);
              void updatePreview(use, { step, kind, workflow, [label === "The step it is for" ? "step" : label === "The kind of run it is for" ? "kind" : "workflow"]: e.target.value });
            }}>
            <option value="">{anyWord}</option>
            {choices.map((c) => <option key={c.id} value={c.id}>{c.label ?? ("words" in c ? c.words : undefined) ?? human(c.id)}</option>)}
          </select>
        </label>
      ))}
      <p className="t-small text-ink-2">What it feeds, in order</p>
      <div className="flex flex-wrap gap-2">
        {use.length ? use.map((name, i) => (
          <span key={`${name}-${i}`} className="inline-flex items-center gap-1">
            <span className={toneBadge("unknown")}>{human(name.replace("/", " — "))}</span>
            <button type="button" aria-label="Take away" className="min-h-[var(--tap)] rounded-ctl px-2"
              onClick={() => {
                const nextUse = use.filter((_, j) => j !== i);
                setUse(nextUse);
                void updatePreview(nextUse, { step, kind, workflow });
              }}>×</button>
          </span>
        )) : <span className="t-small text-ink-2">Nothing chosen yet — add families or slots below, in the order they should be fed.</span>}
      </div>
      {data.refs.families.map((fam) => (
        <div key={fam.id} className="space-y-2">
          <div className="flex min-h-[var(--tap)] items-center gap-3">
            <div className="min-w-0 flex-1">
              <p className="t-body font-semibold">{fam.label}</p>
              <p className="t-small text-ink-2">The whole family, in the plan's order</p>
            </div>
            <button type="button" className={smallBtnCls}
              onClick={() => { const n = [...use, fam.id]; setUse(n); void updatePreview(n, { step, kind, workflow }); }}>Add</button>
          </div>
          {fam.slots.map((slot) => (
            <div key={slot.id} className="flex min-h-[var(--tap)] items-center gap-3 pl-3">
              <p className="t-body min-w-0 flex-1">{`${fam.label} — ${slot.label}`}</p>
              <button type="button" className={smallBtnCls}
                onClick={() => { const n = [...use, `${fam.id}/${slot.id}`]; setUse(n); void updatePreview(n, { step, kind, workflow }); }}>Add</button>
            </div>
          ))}
        </div>
      ))}
      <p className="t-small rounded-ctl bg-panel-2 p-3">{preview}</p>
      <button type="button" className={primaryCls}
        onClick={() => {
          const when: Record<string, string> = {};
          if (step) when.step = step;
          if (kind) when.kind = kind;
          if (workflow) when.workflow = workflow;
          void post(() => refsSaveRules(sid, [...own.map((s) => s.rule), { when, use: [...use] }]), "Situation saved.");
          setStep(""); setKind(""); setWorkflow(""); setUse([]);
        }}>
        Save this Situation
      </button>
    </div>
  );
}

function RefsDoor({ data }: { data: SubjectPayload }) {
  const sid = data.subject.id;
  const post = useRefPost(sid);
  const queryClient = useQueryClient();
  const refs = data.refs;
  // The fill run's live discipline (the old page's pollFillRun): while
  // a fill run runs, poll the fill endpoint itself — never the whole
  // subject — and when the run settles, refresh the subject, so the
  // settled fills and the report land together; the run's lines below
  // paint from the polled record throughout.
  const fillQuery = useQuery({
    queryKey: ["subject-fills", sid],
    queryFn: () => refsFillStatus(sid),
    refetchInterval: (q) => (q.state.data?.run?.running ? 1500 : false),
  });
  const wasRunning = useRef(false);
  useEffect(() => {
    const running = !!fillQuery.data?.run?.running;
    if (wasRunning.current && !running) {
      void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
    }
    wasRunning.current = running;
  }, [fillQuery.data, queryClient, sid]);
  const fillsData = fillQuery.data ?? refs.fills ?? { fills: [], targets: [], auto_accept: [], warnings: [], run: {} };
  const targetKeys = new Set((fillsData.targets ?? []).map((t) => `${t.family}/${t.slot}`));
  const runBusy = !!fillsData.run?.running;
  const sampleEntry = (refs.pool ?? []).find((e) => e.path === refs.sample);
  return (
    <div className="space-y-3">
      <p className="t-small text-ink-2">
        The pictures that keep this subject looking like itself when new work is made from them. The plan below is worked out from the kind of subject this is — fill the gaps first; the rest is there when it is wanted.
      </p>
      {sampleEntry ? (
        <p className="t-body"><span className="font-semibold">Sample source: </span>{`${refName(sampleEntry)} — new fills will be made from it.`}</p>
      ) : null}
      {refs.families.map((fam) => (
        <div key={fam.id} className="space-y-2">
          <p className="t-body font-semibold">{fam.label}</p>
          {fam.about ? <p className="t-small text-ink-2">{fam.about}</p> : null}
          {fam.slots.map((slot) => {
            const attemptWords = fillAttemptWords(slot.attempt);
            return (
              <div key={slot.id} className="space-y-2">
                {slot.state === "filled" ? (
                  <>
                    <p className="t-small font-semibold">{slot.label}</p>
                    {slot.entries.map((e) => <RefEntryRow key={e.path} data={data} entry={e} />)}
                  </>
                ) : slot.state === "awaiting" ? (
                  <>
                    <p className="t-small"><span className="font-semibold">{slot.label}</span>
                      <span className="text-ink-2"> — a fill waits for your word</span></p>
                    {(slot.fills ?? []).map((f) => {
                      const full = (fillsData.fills ?? []).find((x) => x.path === f.path) ?? f;
                      return <RefFillRow key={f.path} data={data} fill={full} label={`${fam.label} — ${slot.label}`} />;
                    })}
                  </>
                ) : (
                  <div className="flex min-h-[var(--tap)] items-center gap-3 rounded-ctl bg-panel-2 p-2">
                    <div className="min-w-0 flex-1">
                      <p className="t-body font-semibold">{slot.label}</p>
                      <p className="t-small text-ink-2">
                        {slot.state === "gap"
                          ? targetKeys.has(`${fam.id}/${slot.id}`)
                            ? "Gap — worth filling: DepthDriver can make this one from the sample source"
                            : "Gap — nothing here yet, and the plan wants one"
                          : "Proposed — the plan offers this slot; nothing is owed"}
                      </p>
                    </div>
                    {targetKeys.has(`${fam.id}/${slot.id}`) && !runBusy ? (
                      <button type="button" className={smallBtnCls}
                        onClick={() => void post(() => refsFillStart(sid, [`${fam.id}/${slot.id}`]), "Growing the tree — fills land on their slots for your word.")}>
                        Make a fill
                      </button>
                    ) : null}
                  </div>
                )}
                {attemptWords && slot.state !== "filled" ? <p className="t-small text-ink-2">{attemptWords}</p> : null}
                {slot.state !== "filled" && slot.state !== "awaiting" ? (
                  <AddRefControl data={data} target={{ family: fam.id, slot: slot.id, label: `${fam.label} — ${slot.label}` }} />
                ) : null}
              </div>
            );
          })}
        </div>
      ))}
      {(refs.loose ?? []).length ? (
        <div className="space-y-2">
          <p className="t-body font-semibold">In the pool, placed nowhere</p>
          <p className="t-small text-ink-2">Place a picture to say what it is for, or leave it loose — the pool holds it either way.</p>
          {refs.loose.map((e) => <RefEntryRow key={e.path} data={data} entry={e} />)}
        </div>
      ) : null}
      <AddRefControl data={data} />
      {/* gap fills: the run and its report */}
      {runBusy ? (
        <div className="space-y-2">
          <p className="t-body font-semibold">Growing the tree</p>
          <p className="t-small whitespace-pre-line rounded-ctl bg-panel-2 p-3">{(fillsData.run.lines ?? []).join("\n") || "Starting…"}</p>
          <button type="button" className={secondaryCls}
            onClick={() => void post(() => refsFillCancel(sid), "Cancelling — the fill in flight stops; the ones already settled stand.")}>
            Cancel the fill run
          </button>
        </div>
      ) : (
        <div className="space-y-2">
          {fillsData.run?.error ? <p className="t-small text-ink-2">{`The last fill run stopped: ${fillsData.run.error}`}</p> : null}
          {fillsData.run?.report ? (() => {
            const rep = fillsData.run.report;
            const bits: string[] = [];
            if (rep.proposed?.length) bits.push(`${rep.proposed.length} waiting for your word`);
            if (rep.auto_accepted?.length) bits.push(`${rep.auto_accepted.length} straight into the pool`);
            if (rep.failed?.length) bits.push(`${rep.failed.length} turned back by the checks`);
            if (rep.unjudged?.length) bits.push(`${rep.unjudged.length} the checks could not read`);
            return bits.length ? <p className="t-small text-ink-2">{`The last fill run: ${bits.join(", ")}.`}</p> : null;
          })() : null}
          {(fillsData.targets ?? []).length ? (
            <>
              <button type="button" className={secondaryCls}
                onClick={() => void post(() => refsFillStart(sid), "Growing the tree — fills land on their slots for your word.")}>
                {`Make fills for the ${fillsData.targets.length} gap${fillsData.targets.length === 1 ? "" : "s"} worth filling`}
              </button>
              <p className="t-small text-ink-2">
                {refs.sample
                  ? "Each fill is made from the sample source, judged by the checks, and lands on its slot for your word — nothing joins the pool unapproved."
                  : "Seed a sample source first — every fill is made from it, so a fill is a picture of this subject."}
              </p>
            </>
          ) : null}
          {(fillsData.auto_accept ?? []).length ? (
            <p className="t-small text-ink-2">{`Fills in ${fillsData.auto_accept.join(", ")} are approved into the pool on their own in this project. Identity always waits for your word.`}</p>
          ) : null}
          {(fillsData.warnings ?? []).map((w) => <p key={w} className="t-small text-ink-2">{w}</p>)}
        </div>
      )}
      <SituationsBlock data={data} />
      {refs.facet_note ? (
        <div className="space-y-2">
          <p className="t-body font-semibold">Hand-written references note</p>
          <p className="t-small text-ink-2">
            This subject still carries the note its references were first written in, before the pool existed. Lifting it makes the pictures it names into real pool entries: the primary picture becomes the identity front and the sample source, and the pool's pictures join the loose pool. The note itself stays as written.
          </p>
          {refs.facet_note.primary ? <p className="t-small"><span className="font-semibold">Primary: </span>{refs.facet_note.primary}</p> : null}
          {refs.facet_note.pool ? <p className="t-small"><span className="font-semibold">Pool: </span>{refs.facet_note.pool}</p> : null}
          <LiftButton data={data} />
        </div>
      ) : null}
      <FamiliesBlock data={data} />
    </div>
  );
}

function LiftButton({ data }: { data: SubjectPayload }) {
  const sid = data.subject.id;
  const { show } = useToast();
  const queryClient = useQueryClient();
  const [report, setReport] = useState<string[] | null>(null);
  return (
    <div>
      <button type="button" className={secondaryCls}
        onClick={() => {
          void (async () => {
            try {
              const res = await refsLift(sid);
              const rep = res.report ?? {};
              const lines: string[] = [];
              if (rep.note) lines.push(rep.note);
              if (rep.sample) lines.push(`Sample source: ${rep.sample}`);
              for (const row of rep.lifted ?? []) lines.push(`Lifted ${row.path}${row.as ? ` as ${row.as}` : ""} (from ${row.from}).`);
              for (const row of rep.already ?? []) lines.push(`Already there: ${row.path} (from ${row.from}).`);
              for (const row of rep.skipped ?? []) lines.push(`Skipped ${row.name}: ${row.why}.`);
              setReport(lines.length ? lines : ["Nothing to lift."]);
            } catch (e) {
              show(e instanceof Error ? e.message : "That didn't go through.", "failed");
            }
          })();
        }}>
        Lift these into the pool
      </button>
      {report ? (
        <div className="mt-2 space-y-1">
          {report.map((l, i) => <p key={i} className="t-small">{l}</p>)}
          <button type="button" className={`${primaryCls} mt-2`}
            onClick={() => void queryClient.invalidateQueries({ queryKey: ["subject", sid] })}>Done</button>
        </div>
      ) : null}
    </div>
  );
}

interface FamilyDraft {
  id: string; label: string; about: string; typesMode: "all" | "list"; types: string[];
  slots: { id: string; label: string; core: boolean; words: string }[];
}
const blankFamily = (): FamilyDraft => ({
  id: "", label: "", about: "", typesMode: "all", types: [], slots: [{ id: "", label: "", core: false, words: "" }],
});
const FAMILY_ORIGIN_WORD: Record<string, string> = {
  shipped: "Ships with DepthDriver", game: "Declared by this project", "game-replaces": "This project replaces the shipped family",
};
interface EditorFamily {
  id: string; label?: string; about?: string; origin?: string;
  types: "all" | string[]; slots: { id: string; label?: string; core?: boolean; words?: string }[];
}

function FamiliesBlock({ data }: { data: SubjectPayload }) {
  const sid = data.subject.id;
  const post = useRefPost(sid);
  const editor = (data.refs.families_editor ?? { families: [], types: [] }) as {
    families: EditorFamily[]; types: { id: string; label?: string }[];
  };
  const [draft, setDraft] = useState<FamilyDraft>(blankFamily());
  return (
    <div className="space-y-3">
      <p className="t-body font-semibold">Families</p>
      <p className="t-small text-ink-2">
        The families are the plan every subject's pool is worked against. The shipped set is a starting set: declare a family here to add your own, or declare one with a shipped family's name to replace it whole for this project. The shipped catalog itself never changes.
      </p>
      {editor.families.map((fam) => (
        <div key={fam.id} className="flex min-h-[var(--tap)] items-center gap-3 rounded-ctl bg-panel-2 p-2">
          <div className="min-w-0 flex-1">
            <p className="t-body font-semibold">{`${fam.label || fam.id} (${human(fam.id).toLowerCase()})`}</p>
            <p className="t-small text-ink-2">
              {`${FAMILY_ORIGIN_WORD[fam.origin ?? ""] ?? fam.origin ?? ""} — plans for ${fam.types === "all" ? "every type" : (fam.types ?? []).join(", ")}`}
            </p>
            {fam.about ? <p className="t-small text-ink-2">{fam.about}</p> : null}
            <p className="t-small text-ink-2">{(fam.slots ?? []).map((s) => `${s.label || s.id}${s.core ? " (core)" : ""}`).join(", ")}</p>
          </div>
          <button type="button" className={smallBtnCls}
            onClick={() => setDraft({
              id: fam.id, label: fam.label ?? "", about: fam.about ?? "",
              typesMode: fam.types === "all" ? "all" : "list",
              types: fam.types === "all" ? [] : [...fam.types],
              slots: (fam.slots ?? []).map((s) => ({ id: s.id, label: s.label ?? "", core: !!s.core, words: s.words ?? "" })),
            })}>
            {fam.origin === "shipped" ? "Replace for this project" : "Edit"}
          </button>
          {fam.origin !== "shipped" ? (
            <button type="button" className={smallBtnCls}
              onClick={() => void post(() => removeRefFamily(fam.id), "Family taken out.")}>Take out</button>
          ) : null}
        </div>
      ))}
      <p className="t-body font-semibold">
        {draft.id && editor.families.some((f) => f.id === draft.id) ? `Declare ${draft.id}` : "Declare a family"}
      </p>
      <label className="block">
        <span className="t-body block">Family id</span>
        <input type="text" className={`${inputCls} mt-2`} placeholder="Family name in the data, e.g. moods"
          value={draft.id} onChange={(e) => setDraft((d) => ({ ...d, id: e.target.value.trim() }))} />
      </label>
      <label className="block">
        <span className="t-body block">Label</span>
        <input type="text" className={`${inputCls} mt-2`} placeholder="What it is called, e.g. Moods"
          value={draft.label} onChange={(e) => setDraft((d) => ({ ...d, label: e.target.value }))} />
      </label>
      <label className="block">
        <span className="t-body block">About (optional)</span>
        <textarea className={`${inputCls} mt-2`} rows={2} placeholder="What this family is for (optional)"
          value={draft.about} onChange={(e) => setDraft((d) => ({ ...d, about: e.target.value }))} />
      </label>
      <label className="block">
        <span className="t-body block">Plans for</span>
        <select className={`${inputCls} mt-2`} value={draft.typesMode}
          onChange={(e) => setDraft((d) => ({ ...d, typesMode: e.target.value as "all" | "list" }))}>
          <option value="all">Every type</option>
          <option value="list">Only the types I pick</option>
        </select>
      </label>
      {draft.typesMode === "list" ? editor.types.map((t) => (
        <label key={t.id} className="flex min-h-[var(--tap)] items-center gap-3">
          <input type="checkbox" checked={draft.types.includes(t.id)}
            onChange={(e) => setDraft((d) => ({
              ...d,
              types: e.target.checked ? [...new Set([...d.types, t.id])] : d.types.filter((x) => x !== t.id),
            }))} />
          <span className="t-body">{t.label ?? t.id}</span>
        </label>
      )) : null}
      <p className="t-body font-semibold">Slots</p>
      {draft.slots.map((slot, i) => (
        <div key={i} className="space-y-3 rounded-ctl bg-panel-2 p-3">
          <label className="block">
            <span className="t-body block">Slot id</span>
            <input type="text" className={`${inputCls} mt-2`} placeholder="Slot id, e.g. grin" value={slot.id}
              onChange={(e) => setDraft((d) => ({ ...d, slots: d.slots.map((s, j) => j === i ? { ...s, id: e.target.value.trim() } : s) }))} />
          </label>
          <label className="block">
            <span className="t-body block">Label</span>
            <input type="text" className={`${inputCls} mt-2`} placeholder="Label, e.g. Grin" value={slot.label}
              onChange={(e) => setDraft((d) => ({ ...d, slots: d.slots.map((s, j) => j === i ? { ...s, label: e.target.value } : s) }))} />
          </label>
          <label className="block">
            <span className="t-body block">Words (optional)</span>
            <input type="text" className={`${inputCls} mt-2`} placeholder="Words a fill run would need (optional)" value={slot.words}
              onChange={(e) => setDraft((d) => ({ ...d, slots: d.slots.map((s, j) => j === i ? { ...s, words: e.target.value } : s) }))} />
          </label>
          <label className="flex min-h-[var(--tap)] items-center gap-3">
            <input type="checkbox" checked={slot.core}
              onChange={(e) => setDraft((d) => ({ ...d, slots: d.slots.map((s, j) => j === i ? { ...s, core: e.target.checked } : s) }))} />
            <span className="t-body">Core — the plan wants one</span>
          </label>
          <button type="button" className="min-h-[var(--tap)] rounded-ctl px-3 text-fail"
            onClick={() => setDraft((d) => ({ ...d, slots: d.slots.filter((_, j) => j !== i) }))}>Take out this slot</button>
        </div>
      ))}
      <button type="button" className={secondaryCls}
        onClick={() => setDraft((d) => ({ ...d, slots: [...d.slots, { id: "", label: "", core: false, words: "" }] }))}>
        Add a slot
      </button>
      <button type="button" className={primaryCls}
        onClick={() => {
          const family: Record<string, unknown> = {
            id: draft.id.trim(), label: draft.label.trim(),
            types: draft.typesMode === "all" ? "all" : [...draft.types],
            slots: draft.slots.filter((s) => s.id.trim() || s.label.trim()).map((s) => {
              const row: Record<string, unknown> = { id: s.id.trim(), label: s.label.trim() };
              if (s.core) row.core = true;
              if (s.words.trim()) row.words = s.words.trim();
              return row;
            }),
          };
          if (draft.about.trim()) family.about = draft.about.trim();
          void post(() => saveRefFamily({ family }), "Family declared.");
          setDraft(blankFamily());
        }}>
        Save this family
      </button>
      <button type="button" className={`${secondaryCls} justify-center`} onClick={() => setDraft(blankFamily())}>Start over</button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Change the steps — the subject's own chain editor + previews + compile
// ---------------------------------------------------------------------------

function StepsEditor({ data }: { data: SubjectPayload }) {
  const sid = data.subject.id;
  const { show } = useToast();
  const queryClient = useQueryClient();
  const info = data.chain_info;
  const marked = new Set(info.marked ?? []);
  const working = data.steps.filter((s) => !["start", "export"].includes(s.id));
  const byId = Object.fromEntries(data.steps.map((s) => [s.id, s]));
  const [error, setError] = useState<string | null>(null);
  const [compiled, setCompiled] = useState<string | null>(null);
  const [kindSel, setKindSel] = useState("");
  const [posSel, setPosSel] = useState("");
  const [nameIn, setNameIn] = useState("");
  const [autoName, setAutoName] = useState("");

  const save = async (next: ChainEdit[]) => {
    try {
      await setChain(sid, next);
      show("Steps saved.", "done");
      void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't go through.");
    }
  };
  const edits = (): ChainEdit[] => JSON.parse(JSON.stringify(info.edits ?? [])) as ChainEdit[];
  const without = (list: ChainEdit[], pred: (e: ChainEdit) => boolean) => list.filter((e) => !pred(e));
  const act = (fn: (l: ChainEdit[]) => ChainEdit[]) => () => void save(fn(edits()));

  const current = new Set(working.map((s) => s.id));
  const removed = (info.base ?? []).filter((b) => !["start", "export"].includes(b.id) && !current.has(b.id));
  const taken = new Set([...current, ...(info.base ?? []).map((b) => b.id)]);

  return (
    <div className="space-y-3">
      <p className="t-small text-ink-2">
        Your own version of this subject's steps. A step with a mark on it needs your OK before the next step; a step without one flows through.
      </p>
      <label className="flex min-h-[var(--tap)] items-center gap-3 rounded-ctl bg-panel-2 p-3">
        <input type="checkbox" checked={!!info.preview}
          onChange={(e) => {
            void (async () => {
              try {
                await setPreview(sid, e.target.checked);
                void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
              } catch (err) {
                show(err instanceof Error ? err.message : "That didn't go through.", "failed");
              }
            })();
          }} />
        <span>
          <span className="t-body block font-semibold">Step previews</span>
          <span className="t-small block text-ink-2">Shows the picture the chain holds after each step, like a test run. Nothing new is made.</span>
        </span>
      </label>
      {working.map((s, i) => (
        <div key={s.id} className="space-y-2 rounded-ctl bg-panel-2 p-3">
          <div className="flex min-h-[var(--tap)] items-center gap-2">
            <p className="t-body min-w-0 flex-1 font-semibold">{s.label}</p>
            <span className={toneBadge(marked.has(s.id) ? "warn" : "unknown")}>{marked.has(s.id) ? "Needs your OK" : "Flows through"}</span>
          </div>
          <p className="t-small text-ink-2">
            {[s.source === "pack" ? "From the style pack" : s.source === "added" ? "Added on this subject" : null,
              s.bypassed ? "Switched off" : null].filter(Boolean).join(" — ") || s.stage_label || ""}
          </p>
          <div className="flex gap-2">
            {i > 0 ? (
              <button type="button" aria-label="Move up" className={smallBtnCls}
                onClick={act((l) => [...l, { op: "move", step: s.id, to: working[i - 1]?.id }])}>↑</button>
            ) : null}
            {i < working.length - 1 ? (
              <button type="button" aria-label="Move down" className={smallBtnCls}
                onClick={act((l) => [...l, { op: "move", step: s.id, to: i + 2 < working.length ? working[i + 2]?.id : null }])}>↓</button>
            ) : null}
          </div>
          {s.link ? (
            <>
              <p className="t-small">{`Takes its settings from ${byId[s.link]?.label ?? human(s.link)}.`}</p>
              <button type="button" className={secondaryCls}
                onClick={act((l) => [...l, { op: "unlink", step: s.id }])}>Use its own settings</button>
            </>
          ) : (
            <LinkSettings step={s} working={working} save={save} edits={edits} />
          )}
          <button type="button" className={secondaryCls}
            onClick={act((l) => s.bypassed
              ? without(l, (e) => e.op === "bypass" && e.step === s.id)
              : [...l, { op: "bypass", step: s.id }])}>
            {s.bypassed ? "Switch on" : "Switch off"}
          </button>
          <button type="button" className={secondaryCls}
            onClick={act((l) => s.source === "added"
              ? without(l, (e) => e.step === s.id || e.with === s.id)
              : [...without(l, (e) => e.op === "bypass" && e.step === s.id), { op: "remove", step: s.id }])}>
            Take out
          </button>
          {!s.link && Object.keys(s.params ?? {}).length ? (
            <StepParams data={data} step={s} save={save} edits={edits} without={without} />
          ) : !s.link ? (
            <StepParams data={data} step={s} save={save} edits={edits} without={without} folded />
          ) : null}
        </div>
      ))}
      {removed.length ? (
        <>
          <p className="t-body font-semibold">Taken out</p>
          {removed.map((b) => (
            <div key={b.id} className="flex min-h-[var(--tap)] items-center gap-3">
              <span className="t-body min-w-0 flex-1">{b.label}</span>
              <button type="button" className={smallBtnCls}
                onClick={act((l) => without(l, (e) => e.op === "remove" && e.step === b.id))}>Put back</button>
            </div>
          ))}
        </>
      ) : null}
      <p className="t-body font-semibold">Add a step</p>
      <label className="block">
        <span className="t-body block">Kind</span>
        <select className={`${inputCls} mt-2`} value={kindSel}
          onChange={(e) => {
            setKindSel(e.target.value);
            const kind = (info.kinds ?? []).find((k) => k.id === e.target.value);
            if (kind && (!nameIn.trim() || nameIn === autoName)) { setNameIn(kind.label); setAutoName(kind.label); }
          }}>
          <option value="">Pick a kind</option>
          {(info.kinds ?? []).map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
        </select>
      </label>
      <label className="block">
        <span className="t-body block">Name</span>
        <input type="text" className={`${inputCls} mt-2`} value={nameIn} onChange={(e) => setNameIn(e.target.value)} />
        <span className="t-small mt-1 block text-ink-2">A short name for this step in the list. It starts as the kind's name — change it if this step needs its own.</span>
      </label>
      <label className="block">
        <span className="t-body block">Where</span>
        <select className={`${inputCls} mt-2`} value={posSel} onChange={(e) => setPosSel(e.target.value)}>
          <option value="">At the end</option>
          {working.map((s) => <option key={s.id} value={s.id}>{`Before ${s.label}`}</option>)}
        </select>
      </label>
      <button type="button" className={secondaryCls}
        onClick={() => {
          if (!kindSel) { show("Pick a kind first.", "attention"); return; }
          const words = nameIn.trim();
          if (!words) { show("Give the step a name.", "attention"); return; }
          const base = words.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "step";
          let n = 2; let id = base;
          while (taken.has(id)) { id = `${base}-${n}`; n += 1; }
          void save([...edits(), { op: "insert", step: id, kind: kindSel, to: posSel || null, label: words }]);
        }}>
        Add the step
      </button>
      <p className="t-body font-semibold">One workflow</p>
      <p className="t-small text-ink-2">
        Put the steps that run as workflows together into one workflow for this subject. The steps stay separate too, and run one by one as usual.
      </p>
      <button type="button" className={secondaryCls}
        onClick={() => {
          void (async () => {
            try {
              const r = await compileChain(sid);
              const words: string[] = [];
              if (r.steps.length) words.push(`Put together: ${r.steps.map((s) => s.label).join(", ")}.`);
              if (r.ops.length) words.push(`Staying as their own steps: ${r.ops.map((s) => s.label).join(", ")}.`);
              if (r.missing.length) words.push(`Not saved yet, so left out: ${r.missing.map((s) => s.label).join(", ")}.`);
              setCompiled(words.join(" "));
            } catch (e) {
              setError(e instanceof Error ? e.message : "That didn't go through.");
            }
          })();
        }}>
        Put the steps together
      </button>
      {compiled ? <p className="t-small">{compiled}</p> : null}
      {error ? <p className="t-small text-fail">{error}</p> : null}
      {(info.edits ?? []).length ? (
        <button type="button" className={`${secondaryCls} justify-center`} onClick={() => void save([])}>
          Start over with the usual steps
        </button>
      ) : null}
    </div>
  );
}

function LinkSettings({ step, working, save, edits }: {
  step: StepRow; working: StepRow[];
  save: (next: ChainEdit[]) => Promise<void>;
  edits: () => ChainEdit[];
}) {
  const [target, setTarget] = useState("");
  return (
    <>
      <label className="block">
        <span className="t-body block">Settings come from</span>
        <select className={`${inputCls} mt-2`} value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="">Take settings from a step</option>
          {working.filter((x) => x.id !== step.id && !x.link).map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
        </select>
      </label>
      <button type="button" className={secondaryCls}
        onClick={() => {
          if (target) void save([...edits(), { op: "link", step: step.id, with: target }]);
        }}>
        Link settings
      </button>
    </>
  );
}

function StepParams({ data, step, save, edits, without, folded = false }: {
  data: SubjectPayload; step: StepRow;
  save: (next: ChainEdit[]) => Promise<void>;
  edits: () => ChainEdit[];
  without: (l: ChainEdit[], p: (e: ChainEdit) => boolean) => ChainEdit[];
  folded?: boolean;
}) {
  const [params, setParams] = useState<Record<string, unknown>>(step.params ?? {});
  const body = (
    <>
      <div className="space-y-3">
        {Object.entries(params).map(([k, v]) => (
          <label key={k} className="block">
            <span className="t-body block">{human(k)}</span>
            {typeof v === "boolean" ? (
              <input type="checkbox" checked={v} onChange={(e) => setParams((p) => ({ ...p, [k]: e.target.checked }))} />
            ) : typeof v === "number" ? (
              <input type="number" className={`${inputCls} mt-2`} value={v}
                onChange={(e) => setParams((p) => ({ ...p, [k]: Number(e.target.value) }))} />
            ) : Array.isArray(v) ? (
              <input type="text" className={`${inputCls} mt-2`} value={(v as unknown[]).join(", ")}
                onChange={(e) => setParams((p) => ({ ...p, [k]: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) }))} />
            ) : (
              <input type="text" className={`${inputCls} mt-2`} value={String(v ?? "")}
                onChange={(e) => setParams((p) => ({ ...p, [k]: e.target.value }))} />
            )}
          </label>
        ))}
        {!Object.keys(params).length ? <p className="t-small text-ink-2">No settings yet.</p> : null}
      </div>
      <button type="button" className={`${secondaryCls} mt-2`}
        onClick={() => void save([...without(edits(), (e) => e.op === "params" && e.step === step.id),
          { op: "params", step: step.id, params }])}>
        Save settings
      </button>
      <span className="hidden">{data.subject.id}</span>
    </>
  );
  return folded ? <Door id={`params-${step.id}`} summary="Settings: none — Add">{body}</Door> : body;
}

// ---------------------------------------------------------------------------
// The page
// ---------------------------------------------------------------------------

export function Subject({ subjectId: sid }: SubjectProps) {
  const subjectQuery = useQuery({ queryKey: ["subject", sid], queryFn: () => fetchSubject(sid) });
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchInfoFull, retry: false });
  const data = subjectQuery.data;

  const groups = useMemo(() => {
    if (!data) return [];
    const out: { stage: string; label: string; rows: [StepRow, number][] }[] = [];
    data.steps.forEach((s, i) => {
      const last = out[out.length - 1];
      if (last && last.stage === s.stage) last.rows.push([s, i]);
      else out.push({ stage: s.stage, label: s.stage_label || s.stage, rows: [[s, i]] });
    });
    return out;
  }, [data]);

  if (subjectQuery.isPending) return <p className="t-body p-3 text-ink-2">Loading…</p>;
  if (!data) {
    return (
      <div className="p-3">
        <p className="t-body">This subject could not be read.</p>
        <button type="button" className={`${secondaryCls} mt-3 justify-center`} onClick={() => void subjectQuery.refetch()}>Try again</button>
      </div>
    );
  }
  const doc = data.subject;
  const steps = data.steps;
  const done = steps.filter((s) => s.status === "done").length;
  const currentIdx = steps.findIndex((s) => s.status !== "done" && s.status !== "bypassed");
  const current = currentIdx >= 0 ? steps[currentIdx] : undefined;
  const clause = !current ? null
    : current.pending ? `${current.pending} picture${current.pending === 1 ? "" : "s"} waiting`
      : current.job ? "running" : "ready to run";
  const standing = current
    ? `Step ${currentIdx + 1} of ${steps.length} — ${current.label}, ${clause}`
    : done === steps.length ? `All ${steps.length} steps done` : `${done} of ${steps.length} steps done`;
  const face = faceOf(data);
  const typeLabel = infoQuery.data?.type_meta[doc.type]?.label ?? human(doc.type);
  const unsorted = data.stills.filter((s) => !s.step);

  const allFacets = data.facets ?? [];
  const lineFacets = allFacets.filter((f) => (f.fields ?? []).some((x) => x.kind === "table"));
  const aboutFacets = allFacets.filter((f) => !lineFacets.includes(f));

  // Links, with each phased pair as one grouped row at its first phase's place.
  const linkGroups = new Map<string, LinkRow[]>();
  for (const l of data.links) if (l.phase) {
    const arr = linkGroups.get(l.id) ?? [];
    arr.push(l);
    linkGroups.set(l.id, arr);
  }
  const seenPhased = new Set<string>();
  const linkRows: React.ReactNode[] = [];
  for (const l of data.links) {
    if (!l.phase) { linkRows.push(<span key={`${l.rel}-${l.id}`}><LinkChip link={l} rels={data.relations} /></span>); continue; }
    if (seenPhased.has(l.id)) continue;
    seenPhased.add(l.id);
    const group = [...(linkGroups.get(l.id) ?? [])].sort((a, b) => (a.phase?.seq ?? 0) - (b.phase?.seq ?? 0));
    const nowLink = group[group.length - 1];
    if (!nowLink) continue;
    linkRows.push(
      <span key={`phase-${l.id}`} className="inline-flex flex-wrap items-center gap-2">
        <LinkChip link={nowLink} rels={data.relations} />
        <span className="t-small text-ink-2">{`now${nowLink.phase?.scope ? ` · ${nowLink.phase.scope}` : ""}`}</span>
        {group.length > 1 ? (
          <span className="t-small text-ink-2">{`${group.length} phases: ${group.map((g) => `phase ${g.phase?.seq} — ${human(g.rel)}${g.phase?.scope ? ` (${g.phase.scope})` : ""}`).join("; ")}`}</span>
        ) : null}
      </span>,
    );
  }

  const refsCount = data.refs.counts ?? { pool: 0, gaps: 0 };
  const refsSummary = refsCount.pool
    ? `Art — ${refsCount.pool} in the pool${refsCount.gaps ? `, ${refsCount.gaps} gap${refsCount.gaps === 1 ? "" : "s"}` : ""}${refsCount.awaiting ? `, ${refsCount.awaiting} fill${refsCount.awaiting === 1 ? "" : "s"} waiting` : ""}`
    : "Art — none yet";

  return (
    <div className="space-y-3 p-3">
      {/* 1 — the header line: name, type, standing in one line */}
      <div className="flex items-center gap-3 rounded-card border border-line bg-panel p-3 shadow-card">
        {face ? <img src={fileUrl(face.path, face.mtime)} alt="" className="h-12 w-12 flex-none rounded-ctl object-cover" /> : null}
        <div className="min-w-0 flex-1">
          <p className="t-small text-ink-2">{typeLabel}</p>
          <p className="t-title">{standing}</p>
        </div>
      </div>

      {/* banners */}
      {doc.dirty.hard.map((reason) => (
        <p key={`hard-${reason}`} className="t-body rounded-ctl border border-warn bg-panel-2 p-3">
          {`Needs a redo because ${human(reason).toLowerCase()} changed.`}
        </p>
      ))}
      {doc.dirty.soft.map((f) => (
        <p key={`soft-${f.source}-${f.reason}`} className="t-body rounded-ctl border border-warn bg-panel-2 p-3">
          {`Might need a look because ${human(f.source)} changed.`}
        </p>
      ))}

      {/* 2 — the current step, expanded in place at the top */}
      {current ? <CurrentStepCard data={data} step={current} next={steps[currentIdx + 1]} />
        : done === steps.length ? <p className="t-body text-ok">Every step is done.</p> : null}

      {/* 3 — the full step list in stage groups */}
      <div>
        <p className="t-title">Steps</p>
        <div className="mt-2 space-y-4">
          {groups.map((g) => (
            <div key={g.stage}>
              <p className="t-micro text-ink-2">{g.label}</p>
              <div className="mt-1 divide-y divide-line rounded-card border border-line bg-panel shadow-card">
                {g.rows.map(([s, i]) => <StepRowLine key={s.id} sid={sid} step={s} index={i} />)}
              </div>
            </div>
          ))}
        </div>
      </div>

      {unsorted.length ? (
        <div>
          <p className="t-title">Pictures not on a step yet</p>
          <p className="t-small mt-1 text-ink-2">Open one to put it on a step.</p>
          <div className="mt-2 grid grid-cols-3 gap-2">
            {unsorted.map((s) => (
              <a key={s.path} href={`/app/picture?subject=${encodeURIComponent(sid)}&path=${encodeURIComponent(s.path)}`}
                className="relative block overflow-hidden rounded-ctl border border-line">
                {s.kind === "still" || s.kind === "clip"
                  ? <img src={fileUrl(s.path, s.mtime)} alt="" loading="lazy" className="block aspect-square w-full object-cover" />
                  : <span className="t-small flex aspect-square items-center justify-center bg-panel-2">{s.kind === "mesh" ? "3D" : s.kind === "sound" ? "Sound" : "Video"}</span>}
                <span className="absolute left-1 top-1"><span className={toneBadge((PICTURE_WORD[s.state] ?? { tone: "unknown" }).tone)}>{(PICTURE_WORD[s.state] ?? { word: "Unknown" }).word}</span></span>
              </a>
            ))}
          </div>
        </div>
      ) : null}

      <Door id="steps-editor" summary="Change the steps">
        <StepsEditor data={data} />
      </Door>

      {/* 4 — the bottom doors */}
      {aboutFacets.length ? (
        <Door id="about" summary={`About — ${aboutFacets.map((f) => f.label).join(", ")}`}>
          {aboutFacets.map((spec) => <FacetBlock key={spec.id} data={data} facetId={spec.id} />)}
        </Door>
      ) : null}
      {lineFacets.length ? (
        <Door id="lines" summary={`Lines — ${lineFacets.map((f) => f.label).join(", ")}`}>
          {lineFacets.map((spec) => <FacetBlock key={spec.id} data={data} facetId={spec.id} />)}
        </Door>
      ) : null}
      <Door id="refs" summary={refsSummary}>
        <RefsDoor data={data} />
      </Door>
      <Door id="links" summary={data.links.length ? `Links — ${linkRows.length} connected` : "Links — nothing connected yet"}>
        {data.links.length ? (
          <div className="flex flex-wrap gap-3">{linkRows}</div>
        ) : <p className="t-body text-ink-2">Nothing yet.</p>}
        {(data.relations ?? []).length ? <TypedLinkForm data={data} /> : <SimpleLinkForm data={data} />}
      </Door>
      {data.pair_records?.length ? (
        <Door id="pairs" summary="Checked pairs — no link">
          <div className="space-y-2">
            {data.pair_records.map((r, i) => {
              const other = r.direction === "in" ? r.from : r.with;
              const otherName = other.name ?? human(other.id);
              return (
                <div key={i} className="flex items-start gap-3">
                  <span className={toneBadge("unknown")}>{PAIR_CLAIM_WORD[r.claim] ?? r.claim}</span>
                  <div className="min-w-0 flex-1">
                    <p className="t-body">
                      {r.claim === "distinct" ? <>Not the same being as </>
                        : r.claim === "unattested" ? <>{`${human(r.about_rel ?? "a relation")} checked for with `}</>
                          : r.claim === "co-present" ? <>Appears with </>
                            : <>No relation with </>}
                      {other.type
                        ? <a href={`/app/subject/${encodeURIComponent(other.id)}`}>{otherName}</a>
                        : <span>{otherName}</span>}
                      {r.claim === "distinct" && r.about_rel ? ` (${human(r.about_rel)})` : ""}
                      {r.claim === "unattested" ? " — not there" : ""}
                    </p>
                    {r.scope ? <p className="t-small text-ink-2">{r.claim === "co-present" ? `in: ${r.scope}` : `searched: ${r.scope}`}</p> : null}
                    {r.direction === "in" || r.note || r.source ? (
                      <p className="t-small text-ink-2">
                        {[r.direction === "in" ? `Checked by: ${otherName}` : null,
                          r.note ? `Note: ${r.note}` : null,
                          r.source ? `Source: ${r.source}` : null].filter(Boolean).join(" · ")}
                      </p>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
        </Door>
      ) : null}
      {data.subject_of?.length ? (
        <Door id="subjectof" summary="Subject of — talked about, not linked">
          <div className="space-y-2">
            {data.subject_of.map((r, i) => (
              <div key={i} className="flex items-start gap-3">
                <span className={toneBadge("unknown")}>{human(r.rel)}</span>
                <p className="t-body min-w-0 flex-1">
                  {r.from.type ? <a href={`/app/subject/${encodeURIComponent(r.from.id)}`}>{r.from.name ?? human(r.from.id)}</a> : <span>{r.from.name ?? human(r.from.id)}</span>}
                  {" → "}
                  {r.to.type ? <a href={`/app/subject/${encodeURIComponent(r.to.id)}`}>{r.to.name ?? human(r.to.id)}</a> : <span>{r.to.name ?? human(r.to.id)}</span>}
                </p>
              </div>
            ))}
          </div>
        </Door>
      ) : null}
      <Door id="record" summary="The record">
        <div className="t-small space-y-1">
          <p>{`Type: ${typeLabel}`}</p>
          {doc.scenario ? <p>{`From scenario: ${data.scenario_label || human(doc.scenario.split("@")[0])}`}</p> : null}
          <p>{`Sent to the project: ${doc.exported_at ? when(doc.exported_at) : "never"}`}</p>
          <p>{`Redo flags: ${doc.dirty.hard.length ? doc.dirty.hard.map((r) => human(r)).join(", ") : "none"}`}</p>
          <p>{`Look flags: ${doc.dirty.soft.length ? doc.dirty.soft.map((f) => human(f.source)).join(", ") : "none"}`}</p>
          <p>{`Pictures: ${data.stills.length} · Steps done: ${done} of ${steps.length}`}</p>
        </div>
      </Door>
    </div>
  );
}
