// Adjust — the words-and-settings panel (design §7.6): a sheet, not a
// screen, summoned wherever words matter (the step workbench, the
// pre-flight card, a picture's provenance line). One scope line at its
// head; it saves as she types (POST /subjects/{id}/overrides, the old
// Adjust's verb) with the standing line "Saved," and the what-changed
// summary as the receipt; "Reset to standard" plainly secondary. No
// Save button. Groups in her vocabulary: The words · How much it may
// vary · The picture. When a run waits on the panel (thenCmd), the
// words carry the §7.4 scope choice at the moment of change: "For this
// run only / For this step from now on" — run-only words are stashed
// (make-api's run words), never written to the step.

import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useToast } from "../shell/toast";
import {
  fetchInfoFull, fetchPrompts, fetchSubject, fetchTags,
  getRunWords, human, setOverrides, setRunWords, standardWords,
  type AdjustField,
} from "./make-api";

export interface AdjustProps {
  subjectId: string;
  stepId: string;
  /** The run waiting on this panel, when opened from a pre-flight card. */
  thenCmd?: string;
  /** The picture being regenerated, when opened from one (its seed is offered). */
  fromPath?: string;
  onClose: () => void;
  /** Called after Done/Continue, once any run-only words are stashed. */
  onDone?: () => void;
}

type Scope = "run" | "step";

const GROUPS: { id: string; label: string }[] = [
  { id: "words", label: "The words" },
  { id: "vary", label: "How much it may vary" },
  { id: "picture", label: "The picture" },
];
const groupOf = (f: AdjustField): string =>
  f.name === "prompt" || f.name === "negative" ? "words"
    : f.name === "seed" || f.name === "strength" ? "vary" : "picture";

const inputCls = "min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-3 py-2 text-ink";

export function Adjust({ subjectId: sid, stepId, thenCmd, fromPath, onClose, onDone }: AdjustProps) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  const subjectQuery = useQuery({ queryKey: ["subject", sid], queryFn: () => fetchSubject(sid) });
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchInfoFull, retry: false });
  const promptsQuery = useQuery({ queryKey: ["prompts"], queryFn: fetchPrompts, retry: false });
  const data = subjectQuery.data;
  const doc = data?.subject;
  const tagsQuery = useQuery({
    queryKey: ["tags", doc?.type, sid],
    queryFn: () => fetchTags(doc?.type ?? "", sid),
    enabled: !!doc,
  });

  const step = data?.steps.find((s) => s.id === stepId);
  const fields = useMemo(() => infoQuery.data?.adjust_fields ?? [], [infoQuery.data]);
  const std = useMemo(
    () => (doc ? standardWords(doc, promptsQuery.data ?? null) : { prompt: "", negative: "" }),
    [doc, promptsQuery.data],
  );
  const mine = data?.overrides[stepId] ?? {};
  const stashed = thenCmd ? getRunWords(sid, stepId) : undefined;

  // Local field values: text fields start from the run stash, else the
  // step's saved words, else the standard words; numbers from the
  // step's saved settings ("" = automatic).
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [numbers, setNumbers] = useState<Record<string, string>>({});
  const [scope, setScope] = useState<Scope>(stashed ? "run" : "step");
  const [status, setStatus] = useState("Saved");
  const [error, setError] = useState<string | null>(null);
  const [resetArmed, setResetArmed] = useState(false);
  const seeded = useRef(false);
  const dirty = useRef(false);
  const wordsDirty = useRef(false);
  const timer = useRef<number | undefined>(undefined);
  // The debounced save fires long after the change that scheduled
  // it, so it must read the values as they stand when it fires —
  // the change handler's own render still holds the values from
  // before its change, and a save collected from that render drops
  // the last change while reporting "Saved". The latest values ride
  // in a ref the save reads (the legacy panel read its live form).
  const latest = useRef({ texts, numbers });
  useEffect(() => {
    latest.current = { texts, numbers };
  }, [texts, numbers]);

  useEffect(() => {
    if (!data || seeded.current) return;
    seeded.current = true;
    const t: Record<string, string> = {};
    const n: Record<string, string> = {};
    for (const f of fields) {
      if (f.in === "settings") {
        const v = (mine.settings ?? {})[f.name];
        n[f.name] = v === undefined ? "" : String(v);
      } else {
        t[f.name] = stashed?.[f.name as "prompt" | "negative"] ?? mine[f.name as "prompt" | "negative"] ?? std[f.name as "prompt" | "negative"] ?? "";
      }
    }
    setTexts(t);
    setNumbers(n);
    // A picture being regenerated offers its recorded seed here.
    const fromPic = fromPath ? data.stills.find((x) => x.path === fromPath) : null;
    if (fromPic?.seed != null && (mine.settings ?? {}).seed === undefined && fields.some((f) => f.name === "seed")) {
      setNumbers((prev) => ({ ...prev, seed: String(fromPic.seed) }));
      dirty.current = true;
      setStatus("Not saved yet");
      timer.current = window.setTimeout(() => void saveNow(), 600);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, fields]);

  const wordDiff = (t: Record<string, string>): Record<string, string> => {
    const out: Record<string, string> = {};
    for (const f of fields) {
      if (f.in === "settings") continue;
      const v = (t[f.name] ?? "").trim();
      if (v !== (std[f.name as "prompt" | "negative"] ?? "").trim()) out[f.name] = v;
    }
    return out;
  };

  const collect = (t: Record<string, string>, n: Record<string, string>): Record<string, unknown> => {
    const out: Record<string, unknown> = { step: stepId, settings: {} as Record<string, number> };
    const settings = out.settings as Record<string, number>;
    if (thenCmd && scope === "run") {
      // The save replaces the step's entry whole, so the step's saved
      // words ride along exactly as they were (the old panel's rule).
      if (mine.prompt) out.prompt = mine.prompt;
      if (mine.negative) out.negative = mine.negative;
    } else {
      Object.assign(out, wordDiff(t));
    }
    for (const f of fields) {
      if (f.in !== "settings") continue;
      const v = n[f.name] ?? "";
      if (v !== "") settings[f.name] = Number(v);
    }
    return out;
  };

  const saveNow = async (): Promise<boolean> => {
    if (!dirty.current) return true;
    dirty.current = false;
    setStatus("Saving…");
    try {
      await setOverrides(sid, collect(latest.current.texts, latest.current.numbers));
      setError(null);
      setStatus("Saved");
      void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't go through.");
      setStatus("Not saved — see below.");
      return false;
    }
  };

  const changed = (fromWords: boolean) => {
    if (fromWords && thenCmd && scope === "run") {
      wordsDirty.current = true;
      setStatus("Words will apply to this run only.");
      return;
    }
    dirty.current = true;
    setStatus("Not saved yet");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void saveNow(), 600);
  };

  const changeScope = (next: Scope) => {
    if (scope === next) return;
    setScope(next);
    if (next === "step" && wordsDirty.current) {
      wordsDirty.current = false;
      changed(false);
    }
  };

  const finish = async () => {
    window.clearTimeout(timer.current);
    if (thenCmd && scope === "run") {
      const stash: { prompt?: string; negative?: string } = {};
      for (const f of fields) {
        if (f.in === "settings") continue;
        const v = (texts[f.name] ?? "").trim();
        if (v) stash[f.name as "prompt" | "negative"] = v;
      }
      setRunWords(sid, stepId, Object.keys(stash).length ? stash : null);
      if (dirty.current && !(await saveNow())) return;
    } else {
      if (dirty.current && !(await saveNow())) return;
      setRunWords(sid, stepId, null); // the step's words now speak for the run
    }
    onDone?.();
    onClose();
  };

  const reset = async () => {
    if (!resetArmed) { setResetArmed(true); return; }
    try {
      await setOverrides(sid, { step: stepId, reset: true });
      setRunWords(sid, stepId, null);
      show("Back to standard.", "done");
      void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
      onClose();
    } catch (e) {
      show(e instanceof Error ? e.message : "That didn't go through.", "failed");
    }
  };

  // The what-changed summary — the receipt (§7.6).
  const diff = wordDiff(texts);
  const changedRows: [string, string][] = [];
  for (const f of fields) {
    if (f.in === "settings") {
      const v = numbers[f.name] ?? "";
      if (v !== "") changedRows.push([f.label, v]);
    } else if (diff[f.name] !== undefined) {
      changedRows.push([f.name === "prompt" ? "Description" : f.label, f.name === "prompt" ? "changed" : diff[f.name] || "cleared"]);
    }
  }

  const lockLoras = doc ? promptsQuery.data?.loras[doc.type] ?? [] : [];
  const tags = tagsQuery.data ?? [];

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center" role="dialog" aria-modal="true" aria-label="Adjust how pictures are made">
      <button type="button" aria-label="Close" className="absolute inset-0 min-h-[var(--tap)] cursor-pointer border-0 bg-black/60" onClick={() => void finish()} />
      <div className="relative max-h-[92vh] w-full max-w-xl overflow-y-auto rounded-t-sheet bg-panel p-4 shadow-sheet">
        <p className="t-title">Adjust how pictures are made</p>
        {!data ? (
          <p className="t-body mt-3 text-ink-2">{subjectQuery.isPending ? "Loading…" : "This subject could not be read."}</p>
        ) : !step || step.kind !== "pictures" ? (
          <>
            <p className="t-body mt-3 text-ink-2">This step has no pictures to adjust.</p>
            <button type="button" className="mt-4 min-h-[var(--tap)] w-full rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-[var(--primary-foreground)]" onClick={onClose}>Done</button>
          </>
        ) : !(step.available && step.status !== "done") ? (
          <>
            <p className="t-small mt-2 text-ink-2">{`These settings apply to new pictures on ${step.label} for ${doc?.name} only.`}</p>
            <p className="t-body mt-3 rounded-ctl border border-line bg-panel-2 p-3">This step is not open right now.</p>
            <button type="button" className="mt-4 min-h-[var(--tap)] w-full rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-[var(--primary-foreground)]" onClick={onClose}>Done</button>
          </>
        ) : (
          <>
            <p className="t-small mt-2 text-ink-2">{`These settings apply to new pictures on ${step.label} for ${doc?.name} only.`}</p>
            <p className="t-small mt-3 text-ink-2" role="status">{status}</p>
            <div className="mt-2">
              {changedRows.length ? (
                <ul className="t-small space-y-1">
                  {changedRows.map(([a, b]) => (
                    <li key={a}><span className="font-semibold">{a}: </span>{b}</li>
                  ))}
                </ul>
              ) : (
                <p className="t-small text-ink-2">Nothing changed. The standard settings are used.</p>
              )}
            </div>

            {GROUPS.map((group) => {
              const members = fields.filter((f) => groupOf(f) === group.id);
              if (!members.length) return null;
              return (
                <div key={group.id} className="mt-6">
                  <p className="t-micro text-ink-2">{group.label}</p>
                  {group.id === "words" && thenCmd ? (
                    <div className="mt-3">
                      <div className="flex gap-2" role="group" aria-label="Where the words apply">
                        {(["run", "step"] as Scope[]).map((v) => (
                          <button
                            key={v}
                            type="button"
                            aria-pressed={scope === v}
                            onClick={() => changeScope(v)}
                            className={`min-h-[var(--tap)] flex-1 rounded-ctl border px-3 ${scope === v ? "border-brand bg-brand font-semibold text-[var(--primary-foreground)]" : "border-line bg-panel-2 text-ink"}`}
                          >
                            {v === "run" ? "For this run only" : "For this step from now on"}
                          </button>
                        ))}
                      </div>
                      <p className="t-small mt-2 text-ink-2">
                        {scope === "run"
                          ? "These words apply to this run only — the step keeps its saved words."
                          : "These words are saved for this step — this run included."}
                      </p>
                    </div>
                  ) : null}
                  <div className="mt-3 space-y-4">
                    {members.map((f) => (
                      <div key={f.name}>
                        {f.in === "settings" ? (
                          <label className="block">
                            <span className="t-body block">{f.label}</span>
                            <input
                              type="number"
                              className={`${inputCls} mt-2`}
                              step={f.step ?? "any"}
                              min={f.min}
                              max={f.max}
                              placeholder="Automatic"
                              value={numbers[f.name] ?? ""}
                              onChange={(e) => { setNumbers((p) => ({ ...p, [f.name]: e.target.value })); changed(false); }}
                            />
                            {f.help ? <span className="t-small mt-1 block text-ink-2">{f.help}</span> : null}
                          </label>
                        ) : (
                          <label className="block">
                            <span className="t-body block">{f.label}</span>
                            <textarea
                              className={`${inputCls} mt-2`}
                              rows={f.rows ?? 3}
                              placeholder={f.placeholder ?? ""}
                              value={texts[f.name] ?? ""}
                              onChange={(e) => { setTexts((p) => ({ ...p, [f.name]: e.target.value })); changed(true); }}
                            />
                          </label>
                        )}
                        {f.name === "prompt" && tags.length ? (
                          <div className="mt-3">
                            <p className="t-small font-semibold">Tags to use</p>
                            <p className="t-small text-ink-2">From this subject and what it links to. Tap one to add it to the description.</p>
                            <div className="mt-2 flex flex-wrap gap-2">
                              {tags.map((t) => (
                                <button
                                  key={t.tag}
                                  type="button"
                                  className="min-h-[var(--tap)] rounded-ctl border border-line bg-panel-2 px-3 text-ink"
                                  onClick={() => {
                                    const cur = texts.prompt ?? "";
                                    if (cur.includes(t.tag)) return;
                                    setTexts((p) => ({ ...p, prompt: `${cur.trim()} ${t.tag}`.trim() }));
                                    changed(true);
                                  }}
                                >
                                  {t.tag}
                                </button>
                              ))}
                            </div>
                          </div>
                        ) : null}
                      </div>
                    ))}
                  </div>
                  {group.id === "words" ? (
                    <div className="mt-4">
                      <p className="t-micro text-ink-2">Style lock</p>
                      {lockLoras.length ? (
                        <>
                          <p className="t-small mt-2 text-ink-2">These reach a run when the model setup it uses takes a LoRA.</p>
                          <ul className="t-small mt-1 space-y-1">
                            {lockLoras.map((l) => <li key={l.name}>{`${l.name} at ${l.strength}`}</li>)}
                          </ul>
                        </>
                      ) : (
                        <p className="t-small mt-2 text-ink-2">No style lock</p>
                      )}
                    </div>
                  ) : null}
                </div>
              );
            })}

            {error ? <p className="t-small mt-4 text-fail">{error}</p> : null}
            <button
              type="button"
              className="mt-6 min-h-[var(--tap)] w-full rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-[var(--primary-foreground)]"
              onClick={() => void finish()}
            >
              {thenCmd && infoQuery.data?.action_labels[thenCmd] ? `Continue to ${infoQuery.data.action_labels[thenCmd]}` : "Done"}
            </button>
            <button
              type="button"
              className="mt-2 min-h-[var(--tap)] w-full rounded-ctl bg-transparent px-4 text-fail"
              onClick={() => void reset()}
            >
              {resetArmed ? "Your changes for this step are removed — reset anyway?" : "Reset to standard"}
            </button>
          </>
        )}
      </div>
    </div>
  );
}
