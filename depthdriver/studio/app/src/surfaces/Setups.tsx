// The Model setups surface (issue #763, setups half; rebuild design
// §7.8): "what runs each kind of work, and is it safe here?" The PC
// in one line, then one collapsed row per kind — kind, the picked
// setup's short name, its fit word — whose candidates are a radio
// list: name, fit with its consequence, and only the state that
// differs from the norm. The picked candidate is the checked radio;
// there is no separate "Picked:" line restating it. Background-
// uniform states are stated once, at the top, never chipped onto
// twenty rows. "Size not measured" is a Measure button (a one-setup
// benchmark batch, where measuring lives) or it is not shown — never
// a dead label. Style pack and LoRAs are kinds in the same list
// shape: a current pick, alternatives that look tappable because
// they are.

import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { PinRequired } from "../api";
import { useToast } from "../shell/toast";
import {
  KIND_ORDER, fetchBenchSetups, fetchInfoFull, fetchMarks, fitClaim, fitShort,
  fitToneClass, kindWord, setModelPick, setPack, setStyleLoras,
  startMeasure, type InfoPayload, type LoraEntry, type Registry,
  type SetupInfo,
} from "./build-api";

const SMOKE_PATH = "/smoke";

// A setup's smoke state in the canonical words, where the surface
// shows one at all (only when the setups' smoke states differ —
// §7.8.4; a uniform state is stated once at the top instead). The
// words are the Smoke surface's own (smoke/categories.ts): a state
// left out of this map would print its raw id on the page.
const SMOKE_WORD: Record<string, string> = {
  pass: "Passed",
  "workflow-only": "Passed",
  fail: "Failed",
  unjudged: "Needs a look",
  stale: "Out of date",
  never: "Not run yet",
  missing: "Can't run",
  "not-wired": "Can't run",
  skipped: "Skipped",
};
const smokeWord = (state: string): string => SMOKE_WORD[state] ?? state;

interface Ctx {
  registry: Registry;
  bench: Map<string, boolean>;
  smokeMixed: boolean;
  onRegistry: (registry: Registry) => void;
  redraw: () => void;
}

// ---- the PC in one line (§7.8.1) -----------------------------------------------------
// The profile's size, then the picks' fit summary — counted from the
// payload's own fit records. Fit detail lives on the rows it
// describes, not here.
function PcLine({ info }: { info: InfoPayload }) {
  const p = info.profile;
  const reg = info.registry;
  const head = p.vram_gb ? `This PC: ${p.vram_gb} GB` : `This PC: ${p.label || "no profile"}`;
  if (!p.vram_gb) return <p className="t-display">{head}</p>;
  let dont = 0;
  let tight = 0;
  let heavy = 0;
  let unmeasured = 0;
  let measured = 0;
  for (const pick of Object.values(reg.picks || {})) {
    const st = pick.id ? reg.setups[pick.id] : null;
    if (!st) continue;
    if (!st.fit || st.fit.peak_mib === null || st.fit.peak_mib === undefined) {
      unmeasured++;
      continue;
    }
    measured++;
    if (st.fit.state === "too_big") dont++;
    else if (st.fit.state === "tight") tight++;
    else if (st.fit.state === "heavy") heavy++;
  }
  const parts: string[] = [];
  if (dont) parts.push(`${dont} pick${dont === 1 ? " doesn't" : "s don't"} fit`);
  if (tight) parts.push(`${tight} tight`);
  if (heavy) parts.push(`${heavy} heavy — slow`);
  if (unmeasured)
    parts.push(
      measured
        ? `${unmeasured} pick${unmeasured === 1 ? "" : "s"} not measured yet`
        : "no pick measured yet",
    );
  if (!parts.length) parts.push("all picks fit");
  return <p className="t-display">{`${head} — ${parts.join(", ")}.`}</p>;
}

// ---- the Measure act (§7.8.5) -----------------------------------------------------------
function MeasureButton({ id, label, redraw }: { id: string; label: string; redraw: () => void }) {
  const { show } = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <button
      type="button"
      disabled={busy}
      className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl border border-line bg-panel-2 px-3 font-semibold disabled:opacity-50"
      onClick={async (ev) => {
        ev.preventDefault();
        setBusy(true);
        try {
          await startMeasure(id);
          show(`Measuring ${label} — the size lands on Benchmarks.`, "done");
          redraw();
        } catch (e) {
          show(e instanceof Error ? e.message : "That didn't go through.", "failed");
          setBusy(false);
        }
      }}
    >
      Measure
    </button>
  );
}

// ---- one candidate in a kind's radio list (§7.8.3) ---------------------------------------
function CandidateRow({ kind, id, st, ctx, pickId, pickBy }: {
  kind: string;
  id: string;
  st: SetupInfo;
  ctx: Ctx;
  pickId: string | null;
  pickBy: string | null;
}) {
  const { show } = useToast();
  const [busy, setBusy] = useState(false);
  const isPick = pickId === id;
  const differs: string[] = [];
  if (st.file_state === "missing") differs.push("Not saved yet");
  const suggested = (ctx.registry.pack?.suggests as Record<string, string[]> | undefined)?.[kind] ?? [];
  if (suggested.includes(id)) differs.push(`Suggested by ${ctx.registry.pack?.label}`);
  if (isPick && pickBy === "game") differs.push("The project's pick");
  if (st.lora) differs.push("Takes a LoRA");
  const claim = fitClaim(st.fit);

  const choose = async () => {
    setBusy(true);
    try {
      const res = await setModelPick(kind, id);
      ctx.onRegistry(res.registry);
      show(`Picked ${st.label} for ${kindWord(kind).toLowerCase()}.`, "done");
    } catch (e) {
      show(e instanceof Error ? e.message : "That didn't go through.", "failed");
      ctx.redraw();
    } finally {
      setBusy(false);
    }
  };

  return (
    <label className="flex min-h-[var(--tap)] cursor-pointer items-start gap-3 rounded-ctl px-2 py-2">
      <input
        type="radio"
        name={`pick-${kind}`}
        value={id}
        checked={isPick}
        disabled={busy}
        onChange={() => void choose()}
        className="mt-1 h-5 w-5 flex-none accent-[var(--brand)]"
      />
      <span className="min-w-0 flex-1">
        <span className="t-body block font-semibold">{st.label}</span>
        <span className="mt-1 flex flex-wrap items-center gap-3">
          {claim ? (
            <span className={`t-small ${fitToneClass(claim.tone)}`}>{claim.word}</span>
          ) : ctx.bench.get(id) ? (
            <MeasureButton id={id} label={st.label} redraw={ctx.redraw} />
          ) : null}
          {ctx.smokeMixed && st.smoke ? (
            <span
              className={`t-micro rounded-badge px-2 py-1 ${
                st.smoke.state === "fail"
                  ? "bg-fail/15 text-fail"
                  : st.smoke.state === "pass"
                    ? "bg-ok/15 text-ok"
                    : "bg-panel-2 text-unknown"
              }`}
            >
              {smokeWord(st.smoke.state)}
            </span>
          ) : null}
        </span>
        {differs.length ? <span className="t-small mt-1 block text-ink-2">{differs.join(" · ")}</span> : null}
      </span>
    </label>
  );
}

// ---- one kind, collapsed (§7.8.3) -----------------------------------------------------------
function KindFold({ kind, rows, ctx, open, onToggle }: {
  kind: string;
  rows: [string, SetupInfo][];
  ctx: Ctx;
  open: boolean;
  onToggle: () => void;
}) {
  const { show } = useToast();
  const [clearing, setClearing] = useState(false);
  const reg = ctx.registry;
  const pick = reg.picks[kind] ?? null;
  const picked = pick?.id ? reg.setups[pick.id] : null;
  const short = fitShort(picked ? picked.fit : null);
  return (
    <div className="rounded-card border border-line bg-panel shadow-card" data-kind={kind}>
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex min-h-[var(--tap)] w-full items-center gap-3 px-3 py-2 text-left"
      >
        <span className="min-w-0 flex-1">
          <span className="t-body font-semibold">{kindWord(kind)}</span>
          <span className="t-body text-ink-2"> — {picked ? picked.label : "Nothing picked"}</span>
        </span>
        {short ? <span className={`t-small ${fitToneClass(short.tone)}`}>{short.word}</span> : null}
        <span aria-hidden="true" className="text-ink-2">{open ? "▾" : "▸"}</span>
      </button>
      {open ? (
        <div className="flex flex-col gap-1 px-1 pb-2">
          {rows.map(([id, st]) => (
            <CandidateRow
              key={id}
              kind={kind}
              id={id}
              st={st}
              ctx={ctx}
              pickId={pick?.id ?? null}
              pickBy={pick?.by ?? null}
            />
          ))}
          {pick?.by === "game" ? (
            <button
              type="button"
              disabled={clearing}
              className="mt-2 flex min-h-[var(--tap)] items-center justify-center rounded-ctl border border-line bg-transparent px-3 font-semibold disabled:opacity-50"
              onClick={async () => {
                setClearing(true);
                try {
                  const res = await setModelPick(kind, "");
                  ctx.onRegistry(res.registry);
                  show(`Cleared the project's pick for ${kindWord(kind).toLowerCase()}.`, "done");
                } catch (e) {
                  show(e instanceof Error ? e.message : "That didn't go through.", "failed");
                } finally {
                  setClearing(false);
                }
              }}
            >
              Use this PC's pick instead
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

// ---- the style pack as a kind (§7.8.6) ---------------------------------------------------------
function PackFold({ ctx, open, onToggle }: { ctx: Ctx; open: boolean; onToggle: () => void }) {
  const { show } = useToast();
  const reg = ctx.registry;
  const found = reg.packs || { packs: [], broken: [] };
  const active = reg.pack || null;

  const radio = (value: string, label: string, small: string | null, checked: boolean) => (
    <label key={value || "none"} className="flex min-h-[var(--tap)] cursor-pointer items-start gap-3 rounded-ctl px-2 py-2">
      <input
        type="radio"
        name="pick-style-pack"
        value={value}
        checked={checked}
        className="mt-1 h-5 w-5 flex-none accent-[var(--brand)]"
        onChange={async () => {
          try {
            const res = await setPack(value || null);
            ctx.onRegistry(res.registry);
            show(value ? `Style pack ${label}.` : "Style pack cleared.", "done");
          } catch (e) {
            show(e instanceof Error ? e.message : "That didn't go through.", "failed");
            ctx.redraw();
          }
        }}
      />
      <span className="min-w-0 flex-1">
        <span className="t-body block font-semibold">{label}</span>
        {small ? <span className="t-small block text-ink-2">{small}</span> : null}
      </span>
    </label>
  );

  const human = (s: string) => s.charAt(0).toUpperCase() + s.slice(1).replace(/-/g, " ");
  const chain = active
    ? Object.entries(active.chain || {})
        .map(([stage, steps]) => `${human(stage)}: ${steps.map((s) => human(s.step)).join(", ")}`)
        .join(" · ")
    : "";
  const suggests = active
    ? Object.entries(active.suggests || {})
        .map(([kind, wids]) => `${kindWord(kind)}: ${wids.map((w) => reg.setups[w]?.label || w).join(", ")}`)
        .join(" · ")
    : "";

  return (
    <div className="rounded-card border border-line bg-panel shadow-card" data-kind="style-pack">
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex min-h-[var(--tap)] w-full items-center gap-3 px-3 py-2 text-left"
      >
        <span className="min-w-0 flex-1">
          <span className="t-body font-semibold">Style pack</span>
          <span className="t-body text-ink-2"> — {active ? String(active.label) : "No pack"}</span>
        </span>
        <span aria-hidden="true" className="text-ink-2">{open ? "▾" : "▸"}</span>
      </button>
      {open ? (
        <div className="flex flex-col gap-1 px-1 pb-2">
          {radio("", "No pack", "The style lock stands on its own, and previews are smooth.", !active)}
          {found.packs.map((p) =>
            radio(`${p.id}@${p.version}`, p.label, `${p.id} ${p.version}`, !!active && active.id === p.id && active.version === p.version),
          )}
          {active ? (
            <div className="px-2 pt-2">
              {active.about ? <p className="t-small">{String(active.about)}</p> : null}
              <p className="t-small mt-1 text-ink-2">
                {[
                  `Preview: ${active.preview === "crisp" ? "crisp (pixels stay sharp)" : "smooth"}`,
                  active.sizes && (active.sizes.canvas_px || active.sizes.source_px)
                    ? `Canvas ${active.sizes.canvas_px || "—"}, source ${active.sizes.source_px || "—"}`
                    : null,
                  chain ? `Default chain — ${chain}` : null,
                  suggests ? `Suggests — ${suggests}` : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            </div>
          ) : null}
          {found.broken.length ? (
            <div className="px-2 pt-2">
              <p className="t-small text-ink-2">Packs that will not load:</p>
              {found.broken.map((bk, i) => (
                <p key={i} className="t-small text-ink-2">{bk.problem}</p>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

// ---- the style lock's LoRAs as a kind (§7.8.6) ---------------------------------------------------
function LoraFold({ ctx, open, onToggle, simulated }: {
  ctx: Ctx;
  open: boolean;
  onToggle: () => void;
  simulated: boolean;
}) {
  const { show } = useToast();
  const reg = ctx.registry;
  const loras: LoraEntry[] = reg.loras || [];
  const takes = Object.values(reg.setups).filter((st) => st.lora);
  const [name, setName] = useState("");
  const [strength, setStrength] = useState("");
  const [busy, setBusy] = useState(false);

  const save = async (next: LoraEntry[], what: string): Promise<boolean> => {
    setBusy(true);
    try {
      const res = await setStyleLoras(next);
      ctx.onRegistry(res.registry);
      show(what, "done");
      return true;
    } catch (e) {
      show(e instanceof Error ? e.message : "That didn't go through.", "failed");
      return false;
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-card border border-line bg-panel shadow-card" data-kind="loras">
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex min-h-[var(--tap)] w-full items-center gap-3 px-3 py-2 text-left"
      >
        <span className="min-w-0 flex-1">
          <span className="t-body font-semibold">Style lock LoRAs</span>
          <span className="t-body text-ink-2">
            {" "}— {loras.length ? loras.map((l) => l.name).join(", ") : "None"}
          </span>
        </span>
        <span aria-hidden="true" className="text-ink-2">{open ? "▾" : "▸"}</span>
      </button>
      {open ? (
        <div className="flex flex-col gap-3 px-3 pb-3">
          <p className="t-small text-ink-2">
            LoRA files the style lock names, so runs that take one use them.{" "}
            {simulated
              ? "Practice changes stay in practice mode; the project's real lock only changes in real mode."
              : "Saved in the project's settings; the Build page and runs use them."}
          </p>
          {loras.length ? (
            <div className="flex flex-col gap-2">
              {loras.map((l, i) => (
                <div key={`${l.name}-${i}`} className="flex min-h-[var(--tap)] items-center justify-between gap-3">
                  <span className="min-w-0">
                    <span className="t-body block font-semibold">{l.name}</span>
                    <span className="t-small block text-ink-2">at {l.strength}</span>
                  </span>
                  <button
                    type="button"
                    disabled={busy}
                    className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl border border-line bg-panel-2 px-3 font-semibold disabled:opacity-50"
                    onClick={() => void save(loras.filter((_, j) => j !== i), `Removed ${l.name} from the style lock.`)}
                  >
                    Remove
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <p className="t-small text-ink-2">No LoRAs in the style lock.</p>
          )}
          <div className="flex flex-wrap items-end gap-2">
            <label className="flex min-w-40 flex-1 flex-col gap-1">
              <span className="t-micro text-ink-2">LoRA file name</span>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. my-style.safetensors"
                className="min-h-[var(--tap)] rounded-ctl border border-line bg-panel-2 px-3 text-ink"
              />
            </label>
            <label className="flex w-32 flex-col gap-1">
              <span className="t-micro text-ink-2">Strength (0–1)</span>
              <input
                type="number"
                step="0.05"
                min="0"
                max="1"
                value={strength}
                onChange={(e) => setStrength(e.target.value)}
                className="min-h-[var(--tap)] rounded-ctl border border-line bg-panel-2 px-3 text-ink"
              />
            </label>
            <button
              type="button"
              disabled={busy || !name.trim()}
              className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-primary-foreground disabled:opacity-50"
              onClick={async () => {
                const next = [
                  ...loras,
                  { name: name.trim(), strength: strength === "" ? 1 : Number(strength) },
                ];
                if (await save(next, `Added ${name.trim()} to the style lock.`)) {
                  setName("");
                  setStrength("");
                }
              }}
            >
              Add
            </button>
          </div>
          <p className="t-small text-ink-2">
            {takes.length
              ? `Takes a LoRA: ${takes.map((st) => st.label).join(", ")}. The rest use the lock's words only.`
              : "No model setup here takes a LoRA yet."}
          </p>
        </div>
      ) : null}
    </div>
  );
}

// ---- the page ---------------------------------------------------------------------------------------

export function Setups() {
  const queryClient = useQueryClient();
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchInfoFull, retry: false, refetchInterval: 30000 });
  const benchQuery = useQuery({ queryKey: ["bench-setups"], queryFn: fetchBenchSetups, retry: false });
  const marksQuery = useQuery({ queryKey: ["marks"], queryFn: fetchMarks, retry: false });
  const info = infoQuery.data;
  const [openKind, setOpenKind] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  const onRegistry = (registry: Registry) =>
    queryClient.setQueryData<InfoPayload>(["info"], (old) => (old ? { ...old, registry } : old));
  const redraw = () => void queryClient.invalidateQueries({ queryKey: ["info"] });

  const kinds = useMemo(() => {
    if (!info) return [] as string[];
    const setups = Object.values(info.registry.setups);
    return KIND_ORDER.filter((k) => setups.some((st) => st.kind === k));
  }, [info]);

  if (infoQuery.isPending || (infoQuery.error instanceof PinRequired && !info)) {
    return <p className="t-body text-ink-2">Loading model setups…</p>;
  }
  if (!info) {
    return (
      <div className="flex flex-col gap-3">
        <p className="t-body">Model setups could not be read.</p>
        <button
          type="button"
          className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl border border-line bg-panel-2 px-4 font-semibold"
          onClick={() => void infoQuery.refetch()}
        >
          Try again
        </button>
      </div>
    );
  }

  const reg = info.registry;
  // Background-uniform states are stated once, at the top (§7.8.4):
  // the marks (nothing marked yet — marks live on Verify) and the
  // smoke states, when every setup shares one.
  // Until the marks read lands, the line stays silent rather than
  // stating a uniform state it has not read yet.
  const anyMark = marksQuery.data
    ? Object.values(marksQuery.data.workflows ?? {}).some(
        (m) => m && (m.state === "working" || m.state === "broken"),
      )
    : true;
  const smokeStates = new Set(
    Object.values(reg.setups).map((st) => st.smoke && st.smoke.state).filter(Boolean) as string[],
  );
  const uniformSmoke = smokeStates.size === 1 ? [...smokeStates][0] : null;
  const ctx: Ctx = {
    registry: reg,
    bench: benchQuery.data ?? new Map<string, boolean>(),
    smokeMixed: !uniformSmoke && smokeStates.size > 1,
    onRegistry,
    redraw,
  };

  const kindRows = kinds.map((kind) => {
    const rows = Object.entries(reg.setups).filter(([, st]) => st.kind === kind) as [string, SetupInfo][];
    // The picked setup leads its kind's list; the rest follow in
    // catalog order. A project or profile pick may name a setup whose
    // own kind is another one — the pick belongs in the list
    // regardless, or the fold would name a pick its own candidates
    // do not contain.
    const pick = reg.picks[kind];
    const pickedSetup = pick?.id ? reg.setups[pick.id] : undefined;
    if (pick?.id && pickedSetup && !rows.some(([id]) => id === pick.id)) {
      rows.unshift([pick.id, pickedSetup]);
    }
    rows.sort((a, b) => (a[0] === pick?.id ? -1 : 0) - (b[0] === pick?.id ? -1 : 0));
    return { kind, rows };
  });

  // Search + the kind index appear together, at the threshold the
  // legacy page used: more kinds than a screenful makes the list a
  // directory, not a scroll (§7.8.2, §10 rule E6's threshold as the
  // old page applied it — over 8 kinds).
  const showTools = kinds.length > 8;
  const q = query.trim().toLowerCase();
  const matches = (kind: string, rows: [string, SetupInfo][]) =>
    !q || [kindWord(kind), ...rows.map(([, st]) => st.label)].some((w) => w.toLowerCase().includes(q));
  const packMatches = !q || "style pack".includes(q);
  const loraMatches = !q || "style lock loras".includes(q);

  const jumpTo = (kind: string) => {
    setQuery("");
    setOpenKind(kind);
    requestAnimationFrame(() =>
      document.querySelector(`[data-kind="${kind}"]`)?.scrollIntoView({ block: "start" }),
    );
  };

  return (
    <div>
      <PcLine info={info} />
      {!anyMark ? (
        <p className="t-small mt-3 text-ink-2">Nothing here is marked yet; marks live on Verify.</p>
      ) : null}
      {uniformSmoke ? (
        <p className="t-small mt-3 text-ink-2">
          Smoke: every setup is {smokeWord(uniformSmoke)} — the record lives on{" "}
          <Link to={SMOKE_PATH} className="text-brand">Smoke</Link>.
        </p>
      ) : null}

      {showTools ? (
        <div className="mt-4 flex flex-col gap-3">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search kinds and setups"
            aria-label="Search kinds and setups"
            className="min-h-[var(--tap)] rounded-ctl border border-line bg-panel-2 px-3 text-ink"
          />
          <div className="flex flex-wrap gap-2">
            {kinds.map((kind) => (
              <button
                key={kind}
                type="button"
                onClick={() => jumpTo(kind)}
                className="flex min-h-[var(--tap)] items-center rounded-ctl border border-line bg-panel-2 px-3 font-semibold"
              >
                {kindWord(kind)}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      <div className="mt-4 grid gap-3 md:grid-cols-2">
        {kindRows
          .filter(({ kind, rows }) => matches(kind, rows))
          .map(({ kind, rows }) => (
            <KindFold
              key={kind}
              kind={kind}
              rows={rows}
              ctx={ctx}
              open={openKind === kind}
              onToggle={() => setOpenKind((cur) => (cur === kind ? null : kind))}
            />
          ))}
        {packMatches ? (
          <PackFold ctx={ctx} open={openKind === "style-pack"} onToggle={() => setOpenKind((cur) => (cur === "style-pack" ? null : "style-pack"))} />
        ) : null}
        {loraMatches ? (
          <LoraFold ctx={ctx} simulated={info.simulated} open={openKind === "loras"} onToggle={() => setOpenKind((cur) => (cur === "loras" ? null : "loras"))} />
        ) : null}
      </div>
    </div>
  );
}
