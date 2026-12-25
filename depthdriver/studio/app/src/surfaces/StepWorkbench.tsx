// The step workbench (design §7.3): one template per kind of step —
// form, gate, generation — on one skeleton, always in this order: the
// standing line, the primary slot, What waits, the step's fields, the
// other actions as a plain verb list, notes folded last. A section
// empty for the step's kind does not exist. Form steps put their
// Approve after the fields; every other step's primary stands in the
// slot. The confirm rule: a side-effecting approve turns the button
// into the warning itself for one deliberate second tap. A refusal
// marks each missing field in place, scrolls to the first, and the
// button's own line says what is missing. No "edit as text", no raw
// records, no machine text. Generation actions open the run form
// (§7.4) as a sheet over this page.

import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useToast } from "../shell/toast";
import { Adjust } from "./Adjust";
import { RunForm } from "./RunForm";
import {
  ApiFailure, clearFlag, fetchInfoFull, fetchMarks, fetchRecipe, fetchSubject, fetchSubjectsList,
  fileToBase64, fileUrl, gateText, hasOverrides, human, numWord, picKindWord, primaryFor, saveSection,
  sectionData, setMark, setReference, setStep, startJob, stepBadge, toneBadge, when,
  PICTURE_WORD, type FieldSpec, type Primary, type StepRow, type Still, type SubjectPayload, deleteMarkNote,
} from "./make-api";

export interface StepWorkbenchProps {
  subjectId: string;
  stepId: string;
}

const inputCls = "min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-3 py-2 text-ink";
const primaryCls = "min-h-[var(--tap)] w-full rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-[var(--primary-foreground)] disabled:opacity-50";
const secondaryCls = "flex min-h-[var(--tap)] w-full items-center rounded-ctl border border-line bg-panel-2 px-3 text-left text-ink no-underline";

function Badge({ word, tone }: { word: string; tone: "ok" | "warn" | "fail" | "run" | "unknown" }) {
  return <span className={toneBadge(tone)}>{word}</span>;
}

function Fold({ summary, children, defaultOpen = false }: {
  summary: string; children: React.ReactNode; defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="rounded-card border border-line bg-panel shadow-card">
      <button type="button" aria-expanded={open} onClick={() => setOpen((v) => !v)}
        className="t-body flex min-h-[var(--tap)] w-full items-center justify-between px-3 py-2 text-left font-semibold">
        <span>{summary}</span><span aria-hidden="true">{open ? "▾" : "▸"}</span>
      </button>
      {open ? <div className="px-3 pb-3">{children}</div> : null}
    </div>
  );
}

function Thumb({ still, href }: { still: Still; href: string }) {
  const word = PICTURE_WORD[still.state] ?? { word: "Unknown", tone: "unknown" as const };
  return (
    <a href={href} className="relative block overflow-hidden rounded-ctl border border-line no-underline">
      {still.kind === "mesh" ? <span className="t-small flex aspect-square items-center justify-center bg-panel-2">3D</span>
        : still.kind === "sound" ? <span className="t-small flex aspect-square items-center justify-center bg-panel-2">Sound</span>
          : still.kind === "video" ? <span className="t-small flex aspect-square items-center justify-center bg-panel-2">Video</span>
            : <img src={fileUrl(still.path, still.mtime)} alt="" loading="lazy" className="block aspect-square w-full object-cover" />}
      <span className="absolute left-1 top-1"><Badge word={word.word} tone={word.tone} /></span>
      <span className="t-small absolute bottom-1 left-1 rounded-badge bg-panel px-1 text-ink">{picKindWord(still)}</span>
    </a>
  );
}

const picHref = (sid: string, stepId: string, path: string) =>
  `/app/picture?subject=${encodeURIComponent(sid)}&step=${encodeURIComponent(stepId)}&path=${encodeURIComponent(path)}`;
const stepHref = (sid: string, stepId: string) => `/app/subject/${encodeURIComponent(sid)}/step/${encodeURIComponent(stepId)}`;

// ---------------------------------------------------------------------------
// The step's fields — every field she can change as a labelled control
// (the old fields.js schemaEditor, re-expressed; no edit-as-text)
// ---------------------------------------------------------------------------

function blankFor(f: FieldSpec): unknown {
  if (f.default !== undefined && f.default !== null) return JSON.parse(JSON.stringify(f.default)) as unknown;
  if (f.kind === "multi" || f.kind === "list" || f.kind === "table") return [];
  if (f.kind === "group") return {};
  if (f.kind === "bool") return false;
  return "";
}

export function TypedField({ field, value, readOnly, subjects, onChange }: {
  field: FieldSpec;
  value: unknown;
  readOnly: boolean;
  subjects: { id: string; name: string; type: string }[];
  onChange: (v: unknown) => void;
}) {
  const f = field;
  const v = value === undefined ? blankFor(f) : value;
  const word = (o: string) => (f.labels ?? {})[o] ?? human(o);
  const label = <span className="t-body block">{f.label}{f.required ? "" : " (optional)"}</span>;
  const help = f.help ? <span className="t-small mt-1 block text-ink-2">{f.help}</span> : null;

  if (f.kind === "bool") {
    return (
      <label className="flex min-h-[var(--tap)] items-center gap-3">
        <input type="checkbox" checked={!!v} disabled={readOnly} onChange={(e) => onChange(e.target.checked)} />
        <span className="t-body">{f.label}</span>
        {f.help ? <span className="t-small text-ink-2">{` ${f.help}`}</span> : null}
      </label>
    );
  }
  if (f.kind === "number") {
    return (
      <div>
        {label}
        <input type="number" inputMode="decimal" step={f.step ?? "any"} min={f.min} max={f.max} disabled={readOnly}
          className={`${inputCls} mt-2`} value={v === "" || v === null ? "" : String(v)}
          onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />
        {f.min !== undefined && f.max !== undefined
          ? <span className="t-small mt-1 block text-ink-2">{`From ${f.min} to ${f.max}`}</span> : help}
      </div>
    );
  }
  if (f.kind === "choice") {
    return (
      <div>
        {label}
        <select className={`${inputCls} mt-2`} disabled={readOnly} value={typeof v === "string" ? v : ""}
          onChange={(e) => onChange(e.target.value)}>
          <option value="">Pick one</option>
          {(f.options ?? []).map((o) => <option key={o} value={o}>{word(o)}</option>)}
        </select>
        {help}
      </div>
    );
  }
  if (f.kind === "subject") {
    const pool = subjects.filter((s) => (f.of ?? []).includes(s.type));
    const current = typeof v === "string" ? v : "";
    return (
      <div>
        {label}
        <select className={`${inputCls} mt-2`} disabled={readOnly} value={current} onChange={(e) => onChange(e.target.value)}>
          <option value="">{pool.length ? "None" : "None made yet"}</option>
          {pool.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          {current && !pool.some((s) => s.id === current) ? <option value={current}>{human(current)}</option> : null}
        </select>
        {help}
      </div>
    );
  }
  if (f.kind === "multi") {
    const on = new Set(Array.isArray(v) ? (v as string[]) : []);
    return (
      <div>
        {label}
        <div className="mt-2 flex flex-wrap gap-2">
          {(f.options ?? []).map((o) => (
            <button key={o} type="button" disabled={readOnly} aria-pressed={on.has(o)}
              className={`min-h-[var(--tap)] rounded-ctl border px-3 ${on.has(o) ? "border-brand bg-brand font-semibold text-[var(--primary-foreground)]" : "border-line bg-panel-2 text-ink"}`}
              onClick={() => {
                const next = new Set(on);
                if (next.has(o)) next.delete(o); else next.add(o);
                onChange((f.options ?? []).filter((x) => next.has(x)).concat([...next].filter((x) => !(f.options ?? []).includes(x))));
              }}>
              {word(o)}
            </button>
          ))}
        </div>
        {help}
      </div>
    );
  }
  if (f.kind === "list") {
    return (
      <div>
        {label}
        <textarea className={`${inputCls} mt-2`} rows={3} placeholder="One per line" disabled={readOnly}
          value={(Array.isArray(v) ? v : []).join("\n")}
          onChange={(e) => onChange(e.target.value.split("\n").map((s) => s.trim()).filter(Boolean))} />
        {help}
      </div>
    );
  }
  if (f.kind === "group") {
    const obj = (v && typeof v === "object" ? v : {}) as Record<string, unknown>;
    return (
      <fieldset className="rounded-card border border-line p-3">
        <legend className="t-body px-1 font-semibold">{f.label}</legend>
        {help}
        <div className="space-y-4">
          {(f.fields ?? []).map((c) => (
            <TypedField key={c.key} field={c} value={obj[c.key]} readOnly={readOnly} subjects={subjects}
              onChange={(nv) => onChange({ ...obj, [c.key]: nv })} />
          ))}
        </div>
      </fieldset>
    );
  }
  if (f.kind === "table") {
    const rows = Array.isArray(v) ? (v as Record<string, unknown>[]) : [];
    return (
      <fieldset className="rounded-card border border-line p-3">
        <legend className="t-body px-1 font-semibold">{f.label}{f.required ? "" : " (optional)"}</legend>
        {help}
        <div className="space-y-3">
          {rows.map((row, i) => (
            <div key={i} className="space-y-4 rounded-ctl bg-panel-2 p-3">
              {(f.columns ?? []).map((c) => (
                <TypedField key={c.key} field={{ ...c, required: true }} value={row[c.key]} readOnly={readOnly}
                  subjects={subjects} onChange={(nv) => {
                    const next = rows.slice();
                    next[i] = { ...row, [c.key]: nv };
                    onChange(next);
                  }} />
              ))}
              {!readOnly ? (
                <button type="button" className="min-h-[var(--tap)] rounded-ctl px-3 text-fail"
                  onClick={() => onChange(rows.filter((_, j) => j !== i))}>Remove</button>
              ) : null}
            </div>
          ))}
        </div>
        {!readOnly ? (
          <button type="button" className={`${secondaryCls} mt-3 justify-center`}
            onClick={() => onChange([...rows, {}])}>{`Add to ${f.label.toLowerCase()}`}</button>
        ) : null}
      </fieldset>
    );
  }
  if (f.kind === "image") {
    const text = typeof v === "string" ? v : "";
    return (
      <div>
        {label}
        <div className="mt-2 flex items-start gap-2">
          <input type="text" className={inputCls} disabled={readOnly} value={text} onChange={(e) => onChange(e.target.value.trim())} />
          {f.file_base !== undefined && text
            ? <img src={fileUrl(`${f.file_base ? `${f.file_base}/` : ""}${text}`)} alt="" loading="lazy" className="h-12 w-12 flex-none rounded-ctl object-cover" />
            : null}
        </div>
        {help}
      </div>
    );
  }
  if (f.kind === "color") {
    const text = typeof v === "string" ? v : "";
    const hex = /^#[0-9a-f]{6}$/i.test(text) ? text : "#808080";
    return (
      <div>
        {label}
        <div className="mt-2 flex min-h-[var(--tap)] items-center gap-3">
          <input type="color" value={hex} disabled={readOnly} onChange={(e) => onChange(e.target.value)} />
          <label className="flex min-h-[var(--tap)] items-center gap-2">
            <input type="checkbox" checked={!!text} disabled={readOnly}
              onChange={(e) => onChange(e.target.checked ? hex : "")} />
            <span className="t-body">Use this colour</span>
          </label>
        </div>
        {help}
      </div>
    );
  }
  return (
    <div>
      {label}
      {f.kind === "long" ? (
        <textarea className={`${inputCls} mt-2`} rows={3} disabled={readOnly}
          value={typeof v === "string" ? v : ""} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <input type="text" className={`${inputCls} mt-2`} disabled={readOnly}
          value={typeof v === "string" ? v : ""} onChange={(e) => onChange(e.target.value)} />
      )}
      {help}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Start and Send panels (the old startPanel / exportPanel)
// ---------------------------------------------------------------------------

function StartPanel({ data, step }: { data: SubjectPayload; step: StepRow }) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  const doc = data.subject;
  const sid = doc.id;
  const ref = doc.studio?.reference ?? null;
  const ing = ref?.ingest ?? null;
  const [mode, setMode] = useState<"upload" | "url" | "post">("upload");
  const [link, setLink] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reading, setReading] = useState(false);

  if (step.status === "done") {
    return (
      <div className="rounded-card border border-line bg-panel p-3 shadow-card">
        <p className="t-body">{ref ? "Started from a reference picture." : "Started without a reference picture."}</p>
        {ref?.path ? <img src={fileUrl(ref.path)} alt="" className="mt-3 w-full rounded-ctl" /> : null}
      </div>
    );
  }
  const store = async () => {
    try {
      if (mode === "upload") {
        if (!file) { show("Pick a picture.", "attention"); return; }
        const data64 = await fileToBase64(file);
        await setReference(sid, { kind: "upload", filename: file.name, data: data64 });
      } else {
        await setReference(sid, { kind: mode, value: link.trim() });
      }
      show("Reference saved.", "done");
      void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't go through.");
    }
  };
  const read = async () => {
    setReading(true);
    try {
      await startJob("reference", sid, {}, { step: "start" });
      show("Reading the reference picture.", "done");
    } catch (e) {
      show(e instanceof Error ? e.message : "That didn't go through.", "failed");
    } finally {
      setReading(false);
    }
  };
  return (
    <div className="space-y-3">
      {ref ? (
        <div className="rounded-card border border-line bg-panel p-3 shadow-card">
          <p className="t-body font-semibold">Reference picture</p>
          {ref.path ? <img src={fileUrl(ref.path)} alt="" className="mt-3 w-full rounded-ctl" />
            : <p className="t-body mt-2 text-ink-2">Saved as a link.</p>}
          <button type="button" disabled={reading} className={`${secondaryCls} mt-3 justify-center`} onClick={() => void read()}>
            {ing ? "Read it again" : "Read the reference picture"}
          </button>
        </div>
      ) : null}
      {ing ? (
        <div className="rounded-card border border-line bg-panel p-3 shadow-card">
          <p className="t-body font-semibold">What it shows</p>
          {ing.description ? <p className="t-body mt-2">{ing.description}</p> : null}
          {ing.base?.length ? (
            <>
              <p className="t-body mt-3 font-semibold">Body</p>
              <ul className="t-body mt-1 list-disc pl-5">{ing.base.map((m) => <li key={m}>{m}</li>)}</ul>
            </>
          ) : null}
          {ing.traits?.length ? (
            <>
              <p className="t-body mt-3 font-semibold">Look</p>
              <ul className="t-body mt-1 list-disc pl-5">{ing.traits.map((m) => <li key={m}>{m}</li>)}</ul>
            </>
          ) : null}
        </div>
      ) : null}
      <Fold summary={ref ? "Use a different reference" : "Add a reference picture (optional)"} defaultOpen={!ref}>
        <div className="flex gap-2" role="group" aria-label="Where the reference comes from">
          {([["upload", "From this phone"], ["url", "Picture link"], ["post", "X post"]] as const).map(([m, l]) => (
            <button key={m} type="button" aria-pressed={mode === m}
              className={`min-h-[var(--tap)] flex-1 rounded-ctl border px-2 ${mode === m ? "border-brand bg-brand font-semibold text-[var(--primary-foreground)]" : "border-line bg-panel-2 text-ink"}`}
              onClick={() => setMode(m)}>
              {l}
            </button>
          ))}
        </div>
        <div className="mt-3">
          {mode === "upload" ? (
            <input type="file" accept="image/png,image/jpeg,image/webp" className={inputCls}
              onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          ) : (
            <input type="url" className={inputCls} placeholder={mode === "post" ? "https://x.com/NAME/status/ID" : "https://.../picture.png"}
              value={link} onChange={(e) => setLink(e.target.value)} />
          )}
        </div>
        {error ? <p className="t-small mt-2 text-fail">{error}</p> : null}
        <button type="button" className={`${secondaryCls} mt-3 justify-center`} onClick={() => void store()}>Save the reference</button>
      </Fold>
      <p className="t-small text-ink-2">No reference? Approve this step to start from the steps that follow.</p>
    </div>
  );
}

function ExportPanel({ data, step, simulated }: { data: SubjectPayload; step: StepRow; simulated: boolean }) {
  const { show } = useToast();
  const doc = data.subject;
  const sid = doc.id;
  const [bypass, setBypass] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (step.status === "done") {
    const face = data.stills.find((x) => x.state === "approved") ?? data.stills[0];
    return (
      <div className="rounded-card border border-line bg-panel p-3 shadow-card">
        <p className="t-title">In the project</p>
        {face ? <img src={fileUrl(face.path, face.mtime)} alt="" className="mt-3 w-full rounded-ctl" /> : null}
        <p className="t-body mt-3 text-ok">{`Sent to the project ${when(doc.exported_at ?? step.done_at)}.`}</p>
      </div>
    );
  }
  const sections = data.steps.filter((x) => !["start", "export"].includes(x.id));
  const hard = doc.dirty.hard;
  const send = async () => {
    if (hard.length && !bypass) {
      setError("Something needs a redo. Redo it, or tick “Send anyway”.");
      return;
    }
    setBusy(true);
    try {
      await startJob("export", sid, { areas: sections.map((x) => x.id), bypass }, { step: "export" });
      show("Sending to the project.", "done");
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't go through.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-3">
      <div className="rounded-card border border-line bg-panel p-3 shadow-card">
        <p className="t-body font-semibold">What goes to the project</p>
        <ul className="t-body mt-2 list-disc pl-5">{sections.map((x) => <li key={x.id}>{x.label}</li>)}</ul>
      </div>
      {hard.length ? (
        <label className="flex min-h-[var(--tap)] items-center gap-3 rounded-card border border-line bg-panel p-3">
          <input type="checkbox" checked={bypass} onChange={(e) => setBypass(e.target.checked)} />
          <span className="t-body">Send anyway, even though something needs a redo</span>
        </label>
      ) : null}
      {error ? <p className="t-small text-fail" role="alert">{error}</p> : null}
      <button type="button" disabled={busy} className={primaryCls} onClick={() => void send()}>Send to the project</button>
      <p className="t-small text-ink-2">{simulated ? "Practice mode: the project files do not change." : "This updates the project's copy of this subject."}</p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// The workbench
// ---------------------------------------------------------------------------

function standingClause(data: SubjectPayload, s: StepRow, next: StepRow | undefined): string {
  if (s.job) return "work is running on this step";
  if (s.status === "done") {
    return `approved ${when(s.done_at)} by ${s.done_by ?? "an unknown approver"}${next ? `; ${next.label} can start` : ""}`;
  }
  const mine = data.stills.filter((x) => x.step === s.id);
  const pending = mine.filter((x) => x.state === "pending").length;
  const approved = mine.filter((x) => x.state === "approved").length;
  const word = s.media_word || "pictures";
  if (pending) return `${pending} ${word} waiting for your OK${approved ? `, ${approved} approved` : ""}`;
  if (s.can_finish) return approved ? `${approved} ${word} approved; ready to approve` : "ready to approve";
  if (s.finish_message) return s.finish_message.charAt(0).toLowerCase() + s.finish_message.slice(1);
  if (approved) return `${approved} ${word} approved`;
  return s.status === "in_progress" || s.status === "needs_ok" ? "in progress" : "not started yet";
}

const TUNABLE = ["generate", "variant", "icon", "tile"];

export function StepWorkbench({ subjectId: sid, stepId }: StepWorkbenchProps) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  const subjectQuery = useQuery({ queryKey: ["subject", sid], queryFn: () => fetchSubject(sid) });
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchInfoFull, retry: false });
  const marksQuery = useQuery({ queryKey: ["marks"], queryFn: fetchMarks, retry: false });
  const subjectsQuery = useQuery({ queryKey: ["subjects"], queryFn: fetchSubjectsList, retry: false });
  const data = subjectQuery.data;
  const info = infoQuery.data ?? null;

  const idx = data?.steps.findIndex((s) => s.id === stepId) ?? -1;
  const step = idx >= 0 ? data?.steps[idx] : undefined;
  const next = idx >= 0 ? data?.steps[idx + 1] : undefined;
  const readOnly = step?.status === "done";
  const hasEditor = !!step && (step.kind === "fields" || step.kind === "pictures");

  // --- the fields editor's state (controlled; saves as she types) ---
  const [values, setValues] = useState<Record<string, unknown> | null>(null);
  const [nameValue, setNameValue] = useState<string | null>(null);
  const [flagged, setFlagged] = useState<{ id: string; name?: string }[]>([]);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [missingKeys, setMissingKeys] = useState<string[]>([]);
  const savingRef = useRef(false);
  const lastSavedRef = useRef("");
  const saveTimer = useRef<number | undefined>(undefined);

  useEffect(() => {
    if (!data || !step || values !== null) return;
    const initial = sectionData(data.subject, step.id);
    setValues(initial);
    setNameValue(data.subject.name);
    lastSavedRef.current = JSON.stringify({ d: initial, n: data.subject.name });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, step]);

  const saveNow = async (nextValues?: Record<string, unknown>, nextName?: string): Promise<boolean> => {
    if (!data || !step || readOnly) return true;
    const d = nextValues ?? values ?? {};
    const body: { data: Record<string, unknown>; name?: string } = { data: d };
    if (step.id === "details") {
      const n = (nextName ?? nameValue ?? "").trim();
      if (!n) { setSaveError("Give it a name first."); return false; }
      body.name = n;
    }
    const snap = JSON.stringify({ d, n: body.name ?? data.subject.name });
    if (snap === lastSavedRef.current) return true;
    if (savingRef.current) return false;
    savingRef.current = true;
    try {
      const res = await saveSection(sid, step.id, body);
      lastSavedRef.current = snap;
      setFlagged(res.flagged ?? []);
      setSaveError(null);
      show("Saved.", "done");
      if (res.flagged?.length) {
        show(`Connected things might need a look: ${res.flagged.map((f) => f.name ?? human(f.id)).join(", ")}`, "attention");
      }
      void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
      return true;
    } catch (e) {
      setSaveError(e instanceof Error ? e.message : "That didn't go through.");
      return false;
    } finally {
      savingRef.current = false;
    }
  };

  const onFieldChange = (key: string, v: unknown) => {
    if (!values) return;
    const nextValues = { ...values, [key]: v };
    setValues(nextValues);
    setMissingKeys((prev) => prev.filter((k) => k !== key));
    setArmed(false);
    setApproveNote(null);
    window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => void saveNow(nextValues), 600);
  };

  // --- approve, with the confirm rule ---
  const [armed, setArmed] = useState(false);
  const [approveNote, setApproveNote] = useState<string | null>(null);
  const [approving, setApproving] = useState(false);

  const doFinish = async () => {
    if (!step) return;
    setApproving(true);
    try {
      const res = await setStep(sid, step.id, { action: "finish" });
      show(`${step.label} approved.`, "done");
      const nxt = res.steps.find((x) => x.status !== "done");
      window.location.assign(nxt ? stepHref(sid, nxt.id) : `/app/subject/${encodeURIComponent(sid)}`);
    } catch (e) {
      setApproving(false);
      if (e instanceof ApiFailure && step.finish_blocker === "fields") {
        const keys = (step.fields ?? [])
          .filter((f) => (step.finish_missing ?? []).some((m) => m === f.label || m.startsWith(`${f.label}:`)))
          .map((f) => f.key);
        if (keys.length) {
          setMissingKeys(keys);
          setApproveNote(`${numWord(keys.length)} thing${keys.length === 1 ? "" : "s"} to fill in first.`);
          requestAnimationFrame(() => {
            document.querySelector("[data-missing='true']")?.scrollIntoView({ block: "center", behavior: "smooth" });
          });
          return;
        }
      }
      setApproveNote(e instanceof Error ? e.message : "That did not work.");
    }
  };

  const approve = async () => {
    if (armed) {
      setArmed(false);
      setApproveNote(null);
      await doFinish();
      return;
    }
    setApproveNote(null);
    // Settle the fields' save first — waiting out one in flight.
    for (let i = 0; i < 60 && savingRef.current; i++) {
      await new Promise((r) => setTimeout(r, 100));
    }
    if (!(await saveNow())) {
      setApproveNote("Your changes have not saved yet — see the note by the fields.");
      return;
    }
    if (flagged.length) {
      setArmed(true);
      const names = flagged.map((f) => f.name ?? human(f.id));
      const list = names.length <= 3
        ? names.join(", ").replace(/, ([^,]*)$/, " and $1")
        : `${names.slice(0, 2).join(", ")} and ${names.length - 2} more`;
      setApproveNote(null);
      setArmedLabel(`This also changes ${list} — approve anyway?`);
      return;
    }
    await doFinish();
  };
  const [armedLabel, setArmedLabel] = useState<string | null>(null);

  // --- sheets and misc state ---
  const [runCmd, setRunCmd] = useState<{ cmd: string; fromPath?: string } | null>(null);
  const [adjustOpen, setAdjustOpen] = useState(false);
  const [reopenArmed, setReopenArmed] = useState(false);
  const [noteText, setNoteText] = useState("");
  const recipeQuery = useQuery({
    queryKey: ["recipe", data?.subject.type, stepId],
    queryFn: () => fetchRecipe(data?.subject.type ?? "", stepId),
    enabled: !!data && !!step && step.actions.some((a) => info?.commands[a]?.recipe),
  });

  const primary: Primary | null = useMemo(
    () => (data && step ? primaryFor(data, step, next, info) : null),
    [data, step, next, info],
  );

  if (subjectQuery.isPending) return <p className="t-body p-3 text-ink-2">Loading…</p>;
  if (!data || !step) {
    return (
      <div className="p-3">
        <p className="t-body">This step is not part of this subject.</p>
        <a className={`${secondaryCls} mt-3 justify-center`} href={`/app/subject/${encodeURIComponent(sid)}`}>Back to the subject</a>
      </div>
    );
  }
  const doc = data.subject;
  const badge = stepBadge(step);
  const formStep = hasEditor && step.kind !== "pictures";
  const mine = data.stills.filter((x) => x.step === step.id);
  const waiting = mine.filter((x) => x.state === "pending");
  const byState = (state: string) => mine.filter((x) => x.state === state);

  const renderPrimary = () => {
    if (!primary) return null;
    if (primary.kind === "approve") {
      return (
        <div>
          <button type="button" disabled={approving} className={primaryCls} onClick={() => void approve()}>
            {armed ? armedLabel ?? primary.label : primary.label}
          </button>
          {approveNote ? <p className="t-small mt-2 text-warn" role="alert">{approveNote}</p> : null}
        </div>
      );
    }
    if (primary.kind === "continue") {
      return <a className={`${primaryCls} flex items-center justify-center no-underline`} href={stepHref(sid, next?.id ?? "")}>{primary.label}</a>;
    }
    if (primary.kind === "job") {
      return <a className={`${primaryCls} flex items-center justify-center no-underline`} href="/app/jobs">{primary.label}</a>;
    }
    if (primary.kind === "review") {
      const first = waiting[0];
      return first ? (
        <a className={`${primaryCls} flex items-center justify-center no-underline`} href={picHref(sid, step.id, first.path)}>{primary.label}</a>
      ) : null;
    }
    // "run" and "direct" both open the pre-flight card (§7.4).
    return (
      <button type="button" className={primaryCls} onClick={() => primary.cmd && setRunCmd({ cmd: primary.cmd })}>
        {primary.label}
      </button>
    );
  };

  const fieldsBlock = hasEditor && values ? (
    <div className="space-y-4">
      {step.id === "details" ? (
        <div>
          <span className="t-body block">Name</span>
          <input type="text" className={`${inputCls} mt-2`} disabled={readOnly} value={nameValue ?? ""}
            onChange={(e) => {
              setNameValue(e.target.value);
              window.clearTimeout(saveTimer.current);
              saveTimer.current = window.setTimeout(() => void saveNow(undefined, e.target.value), 600);
            }} />
        </div>
      ) : null}
      {(step.fields ?? []).map((f) => (
        <div key={f.key} data-missing={missingKeys.includes(f.key) ? "true" : undefined}
          className={missingKeys.includes(f.key) ? "rounded-ctl border border-warn p-2" : undefined}>
          <TypedField field={f} value={values[f.key]} readOnly={!!readOnly}
            subjects={subjectsQuery.data ?? []} onChange={(v) => onFieldChange(f.key, v)} />
          {missingKeys.includes(f.key) ? <p className="t-small mt-1 text-warn">Fill this in first.</p> : null}
        </div>
      ))}
      {saveError ? <p className="t-small text-fail">{saveError}</p> : null}
      {!readOnly ? <p className="t-small text-ink-2">Changes save on their own.</p> : null}
    </div>
  ) : null;

  const sectionSummary = (() => {
    const filled = Object.values(sectionData(doc, step.id))
      .filter((v) => v !== "" && v !== null && v !== undefined && !(Array.isArray(v) && !v.length)).length;
    return filled ? `${filled} field${filled === 1 ? "" : "s"} filled in` : "nothing filled in yet";
  })();

  // The project's measurements: the step data's own measures table, when it has one.
  const measures = (() => {
    const m = sectionData(doc, step.id).measures;
    return Array.isArray(m) ? (m as Record<string, unknown>[]) : [];
  })();

  const checks = data.reviews.filter((r) => mine.some((m) => m.path === r.image || (r.image && m.path.endsWith(r.image))));

  // --- the other actions (§7.3 item 5) ---
  const guardedCmds = info?.protect[sid] ?? [];
  const actionRows: React.ReactNode[] = [];
  if (step.kind === "pictures" && step.actions.some((c) => info?.commands[c]?.prompt)) {
    actionRows.push(
      <button key="adjust" type="button" className={secondaryCls} onClick={() => setAdjustOpen(true)}>
        <span className="flex-1">
          <span className="t-body block font-semibold">Adjust how pictures are made</span>
          {hasOverrides(data, step.id) ? <span className="t-small block text-ink-2">Adjusted for this step</span> : null}
        </span>
      </button>,
    );
  }
  for (const cmd of step.actions) {
    if (guardedCmds.includes(cmd) || cmd === "export") continue;
    if (primary && primary.kind !== "approve" && primary.cmd === cmd) continue;
    const label = info?.action_labels[cmd] ?? human(cmd);
    const gate = cmd === "body" || cmd === "mesh" ? data.gates[cmd] : undefined;
    const broken = marksQuery.data?.actions?.[`${doc.type}/${step.id}/${cmd}`]?.state === "broken";
    const tail = broken ? <span className="t-small block text-fail">Broken</span> : null;
    if (step.not_ready.includes(cmd)) {
      actionRows.push(
        <div key={cmd} className={secondaryCls}>
          <span className="flex-1"><span className="t-body block font-semibold">{label}</span>
            <span className="t-small block text-ink-2">Not set up yet</span>{tail}</span>
        </div>,
      );
    } else if (gate && !gate.ok) {
      actionRows.push(
        <div key={cmd} className={secondaryCls}>
          <span className="flex-1"><span className="t-body block font-semibold">{label}</span>
            <span className="t-small block text-ink-2">{gateText(gate)}</span>{tail}</span>
        </div>,
      );
    } else {
      actionRows.push(
        <button key={cmd} type="button" className={secondaryCls} onClick={() => setRunCmd({ cmd })}>
          <span className="flex-1"><span className="t-body block font-semibold">{label}</span>{tail}</span>
        </button>,
      );
    }
  }

  const notesKey = `${doc.type}/${step.id}`;
  const notes = marksQuery.data?.steps?.[notesKey]?.notes ?? [];

  // --- locked ---
  if (!step.available && step.status !== "done") {
    return (
      <div className="space-y-3 p-3">
        <div className="flex items-start justify-between gap-3">
          <p className="t-body"><span className="font-semibold">{`Step ${idx + 1} of ${data.steps.length} — ${step.label}`}</span>{`: ${standingClause(data, step, next)}`}</p>
          <Badge word={badge.word} tone={badge.tone} />
        </div>
        <div className="rounded-card border border-line bg-panel p-3 shadow-card">
          <p className="t-body font-semibold">{`Finish ${step.blocked_by_label} first`}</p>
          <p className="t-body mt-2 text-ink-2">Steps are approved in order. This one opens when every step before it is done.</p>
          {step.blocked_by ? (
            <a className={`${primaryCls} mt-3 flex items-center justify-center no-underline`} href={stepHref(sid, step.blocked_by)}>
              {`Go to ${step.blocked_by_label}`}
            </a>
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3 p-3">
      {/* 1 — the standing line */}
      <div className="flex items-start justify-between gap-3">
        <p className="t-body">
          <span className="font-semibold">{`Step ${idx + 1} of ${data.steps.length} — ${step.label}`}</span>
          {`: ${standingClause(data, step, next)}`}
        </p>
        <Badge word={step.job ? "Running" : badge.word} tone={step.job ? "run" : badge.tone} />
      </div>

      {/* banners: redo / might-need-a-look, dismissible where the tap happened */}
      {doc.dirty.hard.map((reason) => (
        <Banner key={`hard-${reason}`} kind="hard" reason={reason}
          text={`Needs a redo because ${human(reason).toLowerCase()} changed.`} sid={sid} />
      ))}
      {doc.dirty.soft.map((f) => (
        <Banner key={`soft-${f.source}-${f.reason}`} kind="soft" reason={f.reason}
          text={`Might need a look because ${human(f.source)} changed.`} sid={sid} />
      ))}
      {step.stale ? (
        <p className="t-body rounded-ctl border border-warn bg-panel-2 p-3">
          {`Might need a look because ${step.stale_because} changed after this was approved.`}
        </p>
      ) : null}

      {/* 2 — the primary slot (form steps hold theirs until after the fields) */}
      {!formStep && step.kind !== "export" ? renderPrimary() : null}

      {/* start / export panels carry their own work */}
      {step.kind === "start" ? <StartPanel data={data} step={step} /> : null}
      {step.kind === "export" ? <ExportPanel data={data} step={step} simulated={!!info?.simulated} /> : null}

      {step.open_question ? (
        <p className="t-body rounded-ctl border border-line bg-panel-2 p-3">
          <span className="font-semibold">Still to decide: </span>{step.open_question}
        </p>
      ) : null}

      {/* 3 — what waits */}
      {step.kind !== "start" && step.kind !== "export" && waiting.length ? (
        <div>
          <p className="t-title">{`Waiting for your OK (${waiting.length})`}</p>
          <div className="mt-2 grid grid-cols-3 gap-2">
            {waiting.map((x) => x.kind === "sound" ? (
              <div key={x.path} className="rounded-ctl border border-line p-2">
                <audio controls src={fileUrl(x.path, x.mtime)} className="w-full" />
                <a className="t-small mt-1 block" href={picHref(sid, step.id, x.path)}>Open to review</a>
              </div>
            ) : <Thumb key={x.path} still={x} href={picHref(sid, step.id, x.path)} />)}
          </div>
        </div>
      ) : null}
      {step.kind !== "start" && step.kind !== "export" && !mine.length ? (
        <p className="t-body text-ink-2">
          {step.needs.includes("clips") ? "No animations on this step yet."
            : step.needs.includes("panels") ? "No panel pictures on this step yet."
              : step.kind !== "pictures" && step.actions.includes("sound") ? "No sounds on this step yet."
                : "No pictures on this step yet."}
        </p>
      ) : null}

      {/* 4 — the step's fields */}
      {hasEditor ? (
        step.kind === "pictures" ? (
          <Fold summary={`What the project needs — ${sectionSummary}`}>{fieldsBlock}</Fold>
        ) : (
          <div>{fieldsBlock}</div>
        )
      ) : null}
      {formStep ? renderPrimary() : null}

      {/* the rest of the step's pictures, by state */}
      {step.kind === "pictures" && (byState("approved").length || byState("rejected").length || byState("hidden").length) ? (
        <div className="space-y-3">
          {byState("approved").length ? (
            <div>
              <p className="t-title">{`Approved (${byState("approved").length})`}</p>
              <div className="mt-2 grid grid-cols-3 gap-2">
                {byState("approved").map((x) => <Thumb key={x.path} still={x} href={picHref(sid, step.id, x.path)} />)}
              </div>
            </div>
          ) : null}
          {byState("rejected").length ? (
            <div>
              <p className="t-title">{`Rejected (${byState("rejected").length})`}</p>
              <div className="mt-2 grid grid-cols-3 gap-2">
                {byState("rejected").map((x) => <Thumb key={x.path} still={x} href={picHref(sid, step.id, x.path)} />)}
              </div>
            </div>
          ) : null}
          {byState("hidden").length ? (
            <Fold summary={`Hidden (${byState("hidden").length})`}>
              <div className="grid grid-cols-3 gap-2">
                {byState("hidden").map((x) => <Thumb key={x.path} still={x} href={picHref(sid, step.id, x.path)} />)}
              </div>
            </Fold>
          ) : null}
        </div>
      ) : null}

      {checks.length ? (
        <Fold summary={`Check results (${checks.length})`}>
          <div className="space-y-3">
            {checks.map((r, i) => {
              const failed = r.checks.filter((c) => c.pass === false || c.ok === false || c.result === "fail");
              return (
                <div key={i}>
                  <p className="t-body font-semibold">
                    {failed.length ? `${failed.length} of ${r.checks.length} checks did not pass` : `All ${r.checks.length} checks passed`}
                  </p>
                  {failed.length ? (
                    <ul className="t-small mt-1 list-disc pl-5">
                      {failed.map((c, j) => (
                        <li key={j}>{`${c.label ?? (r.clauses?.[c.id ?? ""]?.text) ?? c.text ?? human(c.id ?? "a check")}${c.reason ? ` — ${c.reason}` : ""}`}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              );
            })}
          </div>
        </Fold>
      ) : null}

      {step.preview ? (
        <div className="rounded-card border border-line bg-panel p-3 shadow-card">
          <p className="t-body font-semibold">Picture after this step</p>
          <img src={fileUrl(step.preview)} alt="" className="mt-3 w-full rounded-ctl" />
        </div>
      ) : null}

      {/* the project's measurements — a folded reference card; its
          openness is the reader's alone and never flips as a side effect */}
      {measures.length ? (
        <Fold summary="The project's measurements for bodies">
          <div className="space-y-2">
            {measures.map((m, i) => (
              <p key={i} className="t-small">
                {Object.entries(m).map(([k, v]) => `${human(k)}: ${String(v)}`).join(" · ")}
              </p>
            ))}
          </div>
        </Fold>
      ) : null}

      {/* the step's recipe, in plain words (its text is edited on Build) */}
      {recipeQuery.data ? (
        <Fold summary={`The step's recipe — ${recipeQuery.data.exists ? "saved" : "not saved yet"}`}>
          {recipeQuery.data.exists ? (
            <div className="t-small space-y-1">
              {recipeQuery.data.prompt ? <p>{`Words: ${recipeQuery.data.prompt}`}</p> : null}
              {recipeQuery.data.negative ? <p>{`Avoid: ${recipeQuery.data.negative}`}</p> : null}
              {recipeQuery.data.model ? <p>{`Model pick: ${recipeQuery.data.model}`}</p> : null}
              <p>{`${recipeQuery.data.ops ?? 0} finishing steps · ${recipeQuery.data.prepare ?? 0} preparations`}</p>
            </div>
          ) : (
            <p className="t-small text-ink-2">
              {`No recipe saved yet. The step's actions would fill one with: ${recipeQuery.data.actions.map((a) => a.label).join(", ") || "nothing yet"}.`}
            </p>
          )}
        </Fold>
      ) : null}

      {/* 5 — the other actions */}
      {!readOnly && step.available && actionRows.length ? (
        <div>
          <p className="t-title">Other actions</p>
          <div className="mt-2 space-y-2">{actionRows}</div>
        </div>
      ) : null}

      {/* automation: a labelled switch, written as its current state */}
      {!readOnly && step.available && TUNABLE.some((a) => step.actions.includes(a)) ? (
        <AutotuneRow sid={sid} step={step} />
      ) : null}

      {readOnly && step.available ? (
        <button type="button" className={secondaryCls}
          onClick={() => {
            if (!reopenArmed) { setReopenArmed(true); return; }
            void (async () => {
              try {
                await setStep(sid, step.id, { action: "reopen" });
                show(`${step.label} reopened.`, "done");
                void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
              } catch (e) {
                show(e instanceof Error ? e.message : "That didn't go through.", "failed");
              }
              setReopenArmed(false);
            })();
          }}>
          {reopenArmed
            ? "Steps after it stay approved and show a note to look at them again — reopen anyway?"
            : step.id === "export" ? "Reopen to send again" : "Reopen this step"}
        </button>
      ) : null}

      {/* 6 — notes, folded */}
      <Fold summary="Notes on this step">
        {notes.length ? (
          <ul className="space-y-2">
            {notes.map((n, i) => (
              <li key={i} className="flex items-start gap-2">
                <span className="t-body min-w-0 flex-1">
                  {n.text}
                  <span className="t-small block text-ink-2">{` — ${n.by ?? "no name"}${n.at ? ` — ${when(n.at)}` : ""}`}</span>
                </span>
                <button type="button" className="min-h-[var(--tap)] rounded-ctl px-2 text-fail"
                  onClick={() => {
                    void (async () => {
                      await deleteMarkNote("steps", notesKey, i);
                      void queryClient.invalidateQueries({ queryKey: ["marks"] });
                    })();
                  }}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
        ) : <p className="t-small text-ink-2">No notes yet.</p>}
        <label className="mt-3 block">
          <span className="t-body block">Add a note</span>
          <textarea className={`${inputCls} mt-2`} rows={3} placeholder="A note about this step, for whoever builds it next"
            value={noteText} onChange={(e) => setNoteText(e.target.value)} />
        </label>
        <button type="button" className={`${secondaryCls} mt-2 justify-center`}
          onClick={() => {
            if (!noteText.trim()) { show("Write the note first.", "attention"); return; }
            void (async () => {
              await setMark({ scope: "steps", key: notesKey, note: noteText.trim() });
              setNoteText("");
              show("Note saved.", "done");
              void queryClient.invalidateQueries({ queryKey: ["marks"] });
            })();
          }}>
          Save the note
        </button>
      </Fold>

      {runCmd ? (
        <RunForm subjectId={sid} stepId={step.id} cmd={runCmd.cmd} fromPath={runCmd.fromPath}
          onClose={() => setRunCmd(null)} />
      ) : null}
      {adjustOpen ? <Adjust subjectId={sid} stepId={step.id} onClose={() => setAdjustOpen(false)} /> : null}
    </div>
  );
}

function Banner({ sid, kind, reason, text }: { sid: string; kind: "hard" | "soft"; reason: string; text: string }) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  const [armed, setArmed] = useState(false);
  return (
    <div className="flex min-h-[var(--tap)] items-center gap-2 rounded-ctl border border-warn bg-panel-2 px-3 py-2">
      <p className="t-body min-w-0 flex-1">{text}</p>
      <button type="button" className="min-h-[var(--tap)] rounded-ctl px-2 text-brand"
        onClick={() => {
          if (!armed) { setArmed(true); return; }
          void (async () => {
            try {
              await clearFlag(sid, { kind, reason });
              show("Dismissed.", "done");
              void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
            } catch (e) {
              show(e instanceof Error ? e.message : "That didn't go through.", "failed");
            }
          })();
        }}>
        {armed ? "Dismiss anyway?" : "Dismiss"}
      </button>
    </div>
  );
}

function AutotuneRow({ sid, step }: { sid: string; step: StepRow }) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  const [on, setOn] = useState(!!step.autotune);
  return (
    <div className="flex min-h-[var(--tap)] items-center gap-3 rounded-card border border-line bg-panel p-3 shadow-card">
      <div className="min-w-0 flex-1">
        <p className="t-body font-semibold">Check new pictures before they reach me</p>
        <p className="t-small text-ink-2">
          After a job makes pictures here, each new one is checked and retried until it passes. Off: pictures come straight to you.
        </p>
      </div>
      <button type="button" aria-pressed={on}
        className={`min-h-[var(--tap)] rounded-ctl border px-4 ${on ? "border-brand bg-brand font-semibold text-[var(--primary-foreground)]" : "border-line bg-panel-2 text-ink"}`}
        onClick={() => {
          void (async () => {
            const nextOn = !on;
            try {
              await setStep(sid, step.id, { action: "autotune", on: nextOn });
              setOn(nextOn);
              show(nextOn ? "New pictures will be checked before they reach you." : "New pictures will come straight to you.", "done");
              void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
            } catch (e) {
              show(e instanceof Error ? e.message : "That didn't go through.", "failed");
            }
          })();
        }}>
        {on ? "On" : "Off"}
      </button>
    </div>
  );
}
