// The run form — a pre-flight card (design §7.4): a sheet that states
// the whole commitment before its button. What (count and product in
// one sentence, the count editable in place), With what words (the
// actual words in a quoted block, two lines with the rest behind
// "Show all"; "Change the words" opens Adjust here, with its scope
// choice), With what setup (model · size, from the same run-plan
// record the run will use), the reference pictures the run will be
// fed (the same record, issue #766), the action's own fields from its
// catalog declaration, and the button completing the sentence — the
// card's only primary. Submitting posts the run exactly as the old
// action form did: POST /jobs {cmd, subject, step, args, ack_soft},
// with run-only words as the job's prompt/negative and the per-run
// reference pick as pick_refs/drop_refs.

import { useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useToast } from "../shell/toast";
import { Adjust } from "./Adjust";
import {
  ApiFailure, fetchInfoFull, fetchPrompts, fetchRunPlan, fetchSubject, fileToBase64, fileUrl,
  gateText, getRunWords, human, ingestPreview, ingestSource, isSoftBlock, setRunWords, standardWords,
  startJob, type ActionField, type CommandSpec, type RunRef, type Still, type SubjectPayload,
} from "./make-api";
import { missingMessage, planForm, type PlanItem } from "./form-plan";

export interface RunFormProps {
  subjectId: string;
  stepId: string;
  cmd: string;
  fromPath?: string;
  onClose: () => void;
  onStarted?: (jobId: string) => void;
}
// ---------------------------------------------------------------------------
// Controls — one per plan item; each registers its reader
// ---------------------------------------------------------------------------

const inputCls = "min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-3 py-2 text-ink";

function SheetControl({ item, subjectId, readers }: {
  item: PlanItem; subjectId: string; readers: Map<string, () => unknown>;
}) {
  const [stored, setStored] = useState("");
  const [note, setNote] = useState("");
  const [sheetImg, setSheetImg] = useState<string | null>(null);
  const [frames, setFrames] = useState<string[]>([]);
  readers.set(item.name, () => stored);
  const upload = async (file: File | undefined) => {
    if (!file) return;
    setNote("Uploading…");
    try {
      const data64 = await fileToBase64(file);
      const res = await ingestSource(subjectId, { filename: file.name, data: data64 });
      setStored(res.source);
      setNote(`${res.name}: ${res.width}×${res.height} px. Set the grid, check the slices, then run.`);
      setSheetImg(fileUrl(res.source));
      setFrames([]);
    } catch (e) {
      setNote(e instanceof Error ? e.message : "Upload failed.");
    }
  };
  const preview = async () => {
    if (!stored) return;
    const read = (name: string) => {
      const v = readers.get(name)?.();
      return typeof v === "number" && v > 0 ? v : 1;
    };
    try {
      const res = await ingestPreview(subjectId, { source: stored, cols: read("cols"), rows: read("rows") });
      setNote(`${res.frames.length} frame${res.frames.length === 1 ? "" : "s"} of ${res.cell[0]}×${res.cell[1]} px`
        + (res.skipped ? `; ${res.skipped} empty cell(s) at the end are left out` : "") + ". Running brings exactly these in.");
      setFrames(res.frames);
    } catch (e) {
      setNote(e instanceof Error ? e.message : "Could not slice it that way.");
      setFrames([]);
    }
  };
  return (
    <div>
      <span className="t-body block">{item.label}</span>
      <input type="file" accept="image/png,image/jpeg,image/webp" className={`${inputCls} mt-2`}
        onChange={(e) => void upload(e.target.files?.[0])} />
      {sheetImg ? <img src={sheetImg} alt="the sheet" className="mt-3 w-full rounded-ctl" /> : null}
      {stored ? (
        <button type="button" className="mt-2 min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-3 text-ink" onClick={() => void preview()}>
          Show the slices
        </button>
      ) : null}
      {frames.length ? (
        <div className="mt-3 grid grid-cols-3 gap-2">
          {frames.map((fp) => <img key={fp} src={fileUrl(fp)} alt="frame" className="w-full rounded-ctl" />)}
        </div>
      ) : null}
      {note ? <p className="t-small mt-2 text-ink-2">{note}</p> : null}
    </div>
  );
}

function Control({ item, data, subjectId, readers, roleAbout }: {
  item: PlanItem;
  data: SubjectPayload;
  subjectId: string;
  readers: Map<string, () => unknown>;
  roleAbout: Record<string, string>;
}) {
  const [value, setValue] = useState<unknown>(item.value);
  readers.set(item.name, () => value);
  if (item.control === "picture") {
    const opts = data.stills.filter((x) => x.kind === (item.pool === "mesh" ? "mesh" : "still"));
    const chosen = typeof value === "string" ? value : "";
    return (
      <div>
        <span className="t-body block">{item.label}</span>
        {opts.length ? (
          <div className="mt-2 grid grid-cols-3 gap-2">
            {opts.map((x) => (
              <button
                key={x.path}
                type="button"
                aria-pressed={x.path === chosen}
                className={`min-h-[var(--tap)] overflow-hidden rounded-ctl border p-0 ${x.path === chosen ? "border-brand" : "border-line"}`}
                onClick={() => setValue(x.path === chosen ? "" : x.path)}
              >
                {x.kind === "mesh"
                  ? <span className="t-small flex min-h-[var(--tap)] items-center justify-center">3D</span>
                  : <img src={fileUrl(x.path, x.mtime)} alt="picture" className="block h-full w-full object-cover" loading="lazy" />}
              </button>
            ))}
          </div>
        ) : <p className="t-small mt-2 text-ink-2">Nothing to pick yet.</p>}
      </div>
    );
  }
  if (item.control === "sheet") return <SheetControl item={item} subjectId={subjectId} readers={readers} />;
  if (item.control === "role") {
    const v = typeof value === "string" ? value : "";
    return (
      <label className="block">
        <span className="t-body block">{item.label}</span>
        <select className={`${inputCls} mt-2`} value={v} onChange={(e) => setValue(e.target.value)}>
          <option value="">{item.required ? "Pick one" : "Automatic"}</option>
          {item.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
        {roleAbout[v] ? <span className="t-small mt-1 block text-ink-2">{roleAbout[v]}</span> : null}
      </label>
    );
  }
  if (item.control === "number") {
    return (
      <label className="block">
        <span className="t-body block">{item.label}</span>
        <input type="number" className={`${inputCls} mt-2`} min={item.min} max={item.max} step={item.step}
          value={value === "" || value === undefined || value === null ? "" : String(value)}
          onChange={(e) => setValue(e.target.value ? Number(e.target.value) : null)} />
      </label>
    );
  }
  if (item.control === "choice") {
    if (!item.options.length) {
      return (
        <div>
          <span className="t-body block">{item.label}</span>
          <p className="t-small mt-2 text-ink-2">{item.emptyNote ?? "Nothing to pick yet."}</p>
        </div>
      );
    }
    return (
      <label className="block">
        <span className="t-body block">{item.label}</span>
        <select className={`${inputCls} mt-2`} value={typeof value === "string" ? value : ""}
          onChange={(e) => setValue(e.target.value)}>
          <option value="">Pick one</option>
          {item.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      </label>
    );
  }
  if (item.control === "toggle") {
    return (
      <label className="flex min-h-[var(--tap)] items-center gap-3">
        <input type="checkbox" checked={!!value} onChange={(e) => setValue(e.target.checked)} />
        <span className="t-body">{item.label}</span>
      </label>
    );
  }
  if (item.control === "longtext") {
    return (
      <label className="block">
        <span className="t-body block">{item.label}</span>
        <textarea className={`${inputCls} mt-2`} rows={3} placeholder={item.placeholder ?? ""}
          value={typeof value === "string" ? value : ""} onChange={(e) => setValue(e.target.value)} />
      </label>
    );
  }
  return (
    <label className="block">
      <span className="t-body block">{item.label}</span>
      <input type="text" className={`${inputCls} mt-2`} placeholder={item.placeholder ?? ""}
        value={typeof value === "string" ? value : ""} onChange={(e) => setValue(e.target.value)} />
      {item.help ? <span className="t-small mt-1 block text-ink-2">{item.help}</span> : null}
    </label>
  );
}

// ---------------------------------------------------------------------------
// The card
// ---------------------------------------------------------------------------

const PRODUCT: Record<string, string> = { still: "pictures", sound: "sounds", mesh: "3D models", clip: "animations", sheet: "sheets" };

export function RunForm({ subjectId: sid, stepId, cmd, fromPath, onClose, onStarted }: RunFormProps) {
  const { show } = useToast();
  const queryClient = useQueryClient();
  const subjectQuery = useQuery({ queryKey: ["subject", sid], queryFn: () => fetchSubject(sid) });
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchInfoFull, retry: false });
  const promptsQuery = useQuery({ queryKey: ["prompts"], queryFn: fetchPrompts, retry: false });
  const data = subjectQuery.data;
  const info = infoQuery.data ?? null;
  const spec: CommandSpec | undefined = info?.commands[cmd];
  const step = data?.steps.find((s) => s.id === stepId);
  const doc = data?.subject;

  const [adjustOpen, setAdjustOpen] = useState(false);
  const [wordsOpen, setWordsOpen] = useState(false);
  const [pick, setPick] = useState<string[]>([]);
  const [drop, setDrop] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [softArmed, setSoftArmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [count, setCount] = useState<number | null>(null);
  const readersRef = useRef(new Map<string, () => unknown>());

  const from = data?.stills.find((x) => x.path === fromPath) ?? null;
  const plan = useMemo<PlanItem[]>(() => {
    if (!data || !spec || !step || !doc) return [];
    const stepData = (doc.sections[stepId] ?? {}).data ?? {};
    const clips = (stepData.clips as string[] | undefined) ?? [];
    const panelRows = step.needs.includes("panels")
      ? ((stepData.panels as { id?: unknown; description?: unknown }[] | undefined) ?? []).filter((r) => r && r.id)
      : [];
    const panels = panelRows.map((r) => ({
      value: String(r.id),
      label: `${String(r.id)} — ${String(r.description ?? "").slice(0, 48)}`,
    }));
    const viewRows = ((stepData.views as { id?: unknown; role?: string }[] | undefined) ?? [])
      .filter((v) => v && String(v.id ?? "").trim());
    return planForm(spec.fields, {
      prefill: (spec.prefill_from && (stepData[spec.prefill_from] as Record<string, unknown>[] | undefined)?.[0]) || {},
      from,
      roles: info?.roles ?? [],
      clips,
      firstMissingClip: clips.find((c) => !data.stills.some((x) => x.step === stepId && x.clip === c && x.state === "approved")) ?? "",
      panels,
      firstMissingPanel: (panels.find((p) => !data.stills.some((x) => x.step === stepId && x.panel === p.value && x.state === "approved")) ?? { value: "" }).value,
      views: viewRows.map((v) => ({ id: String(v.id), role: v.role })),
      firstMissingView: String((viewRows.find((v) => v.id && !data.stills.some((x) => x.step === stepId && x.view_for === String(v.id) && x.state === "approved")) ?? { id: "" }).id ?? ""),
      wip: info?.wip_root ?? "",
      subject: sid,
      stamp: Date.now().toString(36),
    });
  }, [data, spec, step, doc, stepId, from, info, sid]);

  const countItem = plan.find((p) => p.name === "count" && p.control !== "none" && p.group !== "advanced");
  const countValue = count ?? (typeof countItem?.value === "number" ? countItem.value : 2);
  const visible = plan.filter((p) => p.control !== "none" && p.group === "main" && p !== countItem);
  const advanced = plan.filter((p) => p.control !== "none" && p.group === "advanced");
  const needsAdvanced = advanced.some((p) => p.required && !p.value);

  // ---- words (§7.4: the actual words the run will use) ----
  const stash = getRunWords(sid, stepId);
  const std = doc ? standardWords(doc, promptsQuery.data ?? null) : { prompt: "", negative: "" };
  const ov = data?.overrides[stepId] ?? {};
  const words = {
    prompt: stash?.prompt ?? ov.prompt ?? std.prompt,
    negative: stash?.negative ?? ov.negative ?? std.negative,
  };
  const wordsLong = (words.prompt || "").length + (words.negative || "").length > 160;
  const wordsSource = stash ? "Your words for this run only."
    : ov.prompt || ov.negative ? "Your adjusted words for this step." : "The step's standard words.";

  // ---- setup + refs (the run-plan record, §7.4 / issue #766) ----
  const refWorking = cmd === "variant" && from ? 1 : 0;
  const planQuery = useQuery({
    queryKey: ["run-plan", sid, stepId, cmd, pick.join(","), drop.join(","), refWorking],
    queryFn: () => fetchRunPlan(sid, stepId, cmd, pick, drop, refWorking),
    enabled: !!data && !!spec,
  });
  const runPlan = planQuery.data?.plan ?? null;
  const setupParts: string[] = [];
  if (runPlan) {
    if (runPlan.model) setupParts.push(runPlan.model);
    if (runPlan.width && runPlan.height) setupParts.push(`${runPlan.width} × ${runPlan.height}`);
  } else if (spec && info) {
    const wid = info.registry.actions[cmd]?.setup;
    const setup = wid ? info.registry.setups[wid] : undefined;
    if (setup && (setup.models || setup.label)) setupParts.push(setup.models || setup.label);
    const ss = ov.settings ?? {};
    if (ss.width && ss.height) setupParts.push(`${ss.width} × ${ss.height}`);
  }

  const gate = cmd === "body" || cmd === "mesh" ? data?.gates[cmd] : undefined;
  const blockedText = gateText(gate);

  const verb = (spec?.label ?? "").split(" ")[0] ?? "";
  const product = PRODUCT[spec?.makes ?? ""] ?? human(spec?.makes ?? "");
  const buttonText = countItem ? `${verb} ${countValue} ${product}.` : `${spec?.label ?? ""}.`;

  const submit = async (ackSoft: boolean) => {
    if (!spec || !data) return;
    const args: Record<string, unknown> = {};
    for (const [k, read] of readersRef.current) {
      const v = read();
      if (v !== "" && v !== null && v !== false && v !== undefined) args[k] = v;
    }
    if (countItem) args.count = countValue;
    const missing = missingMessage(spec.fields, args);
    if (missing) { setError(missing); return; }
    const stashNow = getRunWords(sid, stepId);
    if (stashNow) {
      if (stashNow.prompt) args.prompt = stashNow.prompt;
      if (stashNow.negative) args.negative = stashNow.negative;
    }
    if (pick.length) args.pick_refs = [...pick];
    if (drop.length) args.drop_refs = [...drop];
    setBusy(true);
    setError(null);
    try {
      const job = await startJob(cmd, sid, args, { step: stepId, ackSoft });
      if (stashNow) setRunWords(sid, stepId, null);
      show(`${spec.label}: started.`, "done");
      void queryClient.invalidateQueries({ queryKey: ["subject", sid] });
      onStarted?.(job.id);
      onClose();
    } catch (e) {
      if (isSoftBlock(e) && !ackSoft) {
        setSoftArmed(true);
        setError("Something earlier changed. Check these pictures still fit before making more — or do it anyway.");
      } else {
        setError(e instanceof ApiFailure ? e.message : "That didn't go through.");
      }
    } finally {
      setBusy(false);
    }
  };

  const refChoseWords = (e: RunRef): string => {
    const via = e.via ?? "";
    if (via.startsWith("workflow:")) return "This workflow brings it — its own setup asks for it.";
    if (via.startsWith("brick:")) {
      const [brick, st] = via.slice("brick:".length).split("/");
      return st ? `The ${human(brick)} brick's ${human(st)} step brings it.` : `The ${human(brick)} brick brings it.`;
    }
    if (e.chose === "pick") return "You picked this for this run.";
    if (e.chose === "association") return "The workflow or brick running this brings it.";
    if (e.chose === "rule") return via === "type" ? "A Situation from its type." : "One of its Situations.";
    if (e.chose === "style") return "The style lock.";
    return `${human(e.family ?? "")}${e.slot ? ` · ${human(e.slot)}` : ""} — goes in by default.`;
  };
  const refThumb = (e: RunRef) => e.file
    ? <img src={fileUrl(e.file)} alt="" loading="lazy" className="h-12 w-12 flex-none rounded-ctl object-cover" />
    : <span className="t-small flex h-12 w-12 flex-none items-center justify-center rounded-ctl bg-panel-2 text-ink-2">Gone</span>;

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center" role="dialog" aria-modal="true" aria-label={spec?.label ?? "Run"}>
      <button type="button" aria-label="Close" className="absolute inset-0 min-h-[var(--tap)] cursor-pointer border-0 bg-black/60" onClick={onClose} />
      <div className="relative max-h-[92vh] w-full max-w-xl overflow-y-auto rounded-t-sheet bg-panel p-4 shadow-sheet">
        {!data || !spec || !step ? (
          <p className="t-body text-ink-2">{subjectQuery.isPending || infoQuery.isPending ? "Loading…" : "That run could not be read."}</p>
        ) : (
          <>
            {/* What */}
            {countItem ? (
              <p className="t-body flex flex-wrap items-center gap-2">
                <span>{`${verb} `}</span>
                <input
                  type="number"
                  aria-label="How many"
                  className="min-h-[var(--tap)] w-20 rounded-ctl border border-line bg-panel-2 px-3 py-2 text-ink"
                  value={countValue}
                  onChange={(e) => setCount(e.target.value ? Number(e.target.value) : null)}
                />
                <span>{` ${product} of ${doc?.name}.`}</span>
              </p>
            ) : (
              <p className="t-body">{`${spec.label} for ${doc?.name}.`}</p>
            )}

            {/* With what words */}
            {spec.prompt && step.kind === "pictures" ? (
              <div className="mt-4">
                <p className="t-small text-ink-2">With these words:</p>
                <blockquote className="mt-2 rounded-ctl border border-line bg-panel-2 p-3">
                  <p className={`t-body ${wordsOpen ? "" : "line-clamp-2"}`}>{words.prompt || "—"}</p>
                  {words.negative ? <p className={`t-body mt-2 ${wordsOpen ? "" : "line-clamp-1"}`}>{`Not: ${words.negative}`}</p> : null}
                </blockquote>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <button type="button" className="min-h-[var(--tap)] rounded-ctl border border-line bg-panel-2 px-3 text-ink" onClick={() => setAdjustOpen(true)}>
                    Change the words
                  </button>
                  {wordsLong ? (
                    <button type="button" className="min-h-[var(--tap)] rounded-ctl px-3 text-brand" onClick={() => setWordsOpen((v) => !v)}>
                      {wordsOpen ? "Show less" : "Show all"}
                    </button>
                  ) : null}
                  <span className="t-small text-ink-2">{wordsSource}</span>
                </div>
              </div>
            ) : null}

            {/* With what setup */}
            {setupParts.length ? <p className="t-small mt-4 text-ink-2">{setupParts.join(" · ")}</p> : null}

            {/* Shown which reference pictures */}
            {runPlan?.refs && (runPlan.refs.error || runPlan.refs.fed.length || runPlan.refs.pool.length) ? (
              <div className="mt-4">
                <p className="t-small text-ink-2">Shown these reference pictures:</p>
                {runPlan.refs.error ? (
                  <p className="t-body mt-2 rounded-ctl border border-line bg-panel-2 p-3">{runPlan.refs.error}</p>
                ) : null}
                <div className="mt-2 space-y-2">
                  {runPlan.refs.fed.map((e) => (
                    <div key={e.path} className="flex min-h-[var(--tap)] items-center gap-3">
                      {refThumb(e)}
                      <div className="min-w-0 flex-1">
                        <p className="t-body">{e.name}</p>
                        <p className="t-small text-ink-2">{refChoseWords(e)}</p>
                      </div>
                      <button type="button" className="min-h-[var(--tap)] rounded-ctl px-3 text-brand"
                        onClick={() => {
                          if (e.chose === "pick") setPick((p) => p.filter((x) => x !== e.path));
                          else if (!drop.includes(e.path)) setDrop((d) => [...d, e.path]);
                        }}>
                        Leave out of this run
                      </button>
                    </div>
                  ))}
                  {runPlan.refs.dropped.map((e) => (
                    <div key={e.path} className="flex min-h-[var(--tap)] items-center gap-3">
                      {refThumb(e)}
                      <div className="min-w-0 flex-1">
                        <p className="t-body">{e.name}</p>
                        <p className="t-small text-ink-2">{`Not fed — the run's ${runPlan.refs.slots} picture slot(s) filled first. Leave another ref out to make room.`}</p>
                      </div>
                    </div>
                  ))}
                  {runPlan.refs.pool
                    .filter((e) => ![...runPlan.refs.fed, ...runPlan.refs.dropped].some((x) => x.path === e.path))
                    .map((e) => {
                      const leftOut = drop.includes(e.path);
                      return (
                        <div key={e.path} className="flex min-h-[var(--tap)] items-center gap-3">
                          {refThumb(e)}
                          <div className="min-w-0 flex-1">
                            <p className="t-body">{e.name}</p>
                            <p className="t-small text-ink-2">
                              {leftOut ? "You left this out of this run." : `${human(e.family || "pool")}${e.slot ? ` · ${human(e.slot)}` : ""}`}
                            </p>
                          </div>
                          {!e.exists ? <span className="t-small text-ink-2">Its file is not there.</span>
                            : leftOut ? (
                              <button type="button" className="min-h-[var(--tap)] rounded-ctl px-3 text-brand"
                                onClick={() => setDrop((d) => d.filter((x) => x !== e.path))}>Use it after all</button>
                            ) : (
                              <>
                                <button type="button" className="min-h-[var(--tap)] rounded-ctl px-3 text-brand"
                                  onClick={() => { if (!pick.includes(e.path)) setPick((p) => [...p, e.path]); }}>Use for this run</button>
                                {e.family === "identity" ? (
                                  <button type="button" className="min-h-[var(--tap)] rounded-ctl px-3 text-brand"
                                    onClick={() => setDrop((d) => [...d, e.path])}>Leave out of this run</button>
                                ) : null}
                              </>
                            )}
                        </div>
                      );
                    })}
                </div>
                {!runPlan.refs.error && !runPlan.refs.fed.length && !runPlan.refs.pool.length ? (
                  <p className="t-small mt-2 text-ink-2">None — this run works from its words alone.</p>
                ) : null}
              </div>
            ) : null}

            {/* The action's own fields */}
            {visible.length ? (
              <div className="mt-4 space-y-4">
                {visible.map((item) => (
                  <Control key={item.name} item={item} data={data} subjectId={sid} readers={readersRef.current} roleAbout={info?.role_about ?? {}} />
                ))}
              </div>
            ) : null}
            {advanced.length ? (
              <details className="mt-4 rounded-card border border-line bg-panel p-3" open={needsAdvanced}>
                <summary className="flex min-h-[var(--tap)] cursor-pointer items-center">{`More settings (${advanced.length})`}</summary>
                <div className="space-y-4 pt-2">
                  {advanced.map((item) => (
                    <Control key={item.name} item={item} data={data} subjectId={sid} readers={readersRef.current} roleAbout={info?.role_about ?? {}} />
                  ))}
                </div>
              </details>
            ) : null}

            {blockedText ? (
              <p className="t-body mt-4 rounded-ctl border border-line bg-panel-2 p-3">{blockedText}</p>
            ) : null}
            {error ? <p className="t-small mt-4 text-fail" role="alert">{error}</p> : null}
            <button
              type="button"
              disabled={!!blockedText || busy}
              className="mt-4 min-h-[var(--tap)] w-full rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-[var(--primary-foreground)] disabled:opacity-50"
              onClick={() => void submit(softArmed)}
            >
              {softArmed ? "Do it anyway" : buttonText}
            </button>
            {info?.simulated ? <p className="t-small mt-2 text-ink-2">Practice mode: shows made-up results.</p> : null}
          </>
        )}
      </div>
      {adjustOpen ? (
        <Adjust
          subjectId={sid}
          stepId={stepId}
          thenCmd={cmd}
          fromPath={fromPath}
          onClose={() => setAdjustOpen(false)}
        />
      ) : null}
    </div>
  );
}
