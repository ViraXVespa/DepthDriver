// Benchmarks — "which setup should I pick, measured how?" (rebuild
// design §7.10). The page opens with the latest batch as a comparison
// table (§6): one row per measured setup, columns for the few numbers
// that decide picks — speed, peak memory, accuracy / adherence — the
// current pick marked, sortable by the deciding columns. A result
// that cannot be placed beside its rivals is not yet information, so
// prose metric strings do not exist here, and neither do fit verdicts
// (fit lives on Model setups, §7.8, where the profiles are
// introduced). Every number carries its unit on its row's column.
//
// Provenance is one quiet line under the table, expandable for the
// rest; practice mode's statement sits in that line's position, once.
// Run is a sheet, not half the page: task toggles, then setup
// selection starting from the smart default (the picked setup per
// kind plus any named challenger — a setup the latest batch named a
// mark candidate), with one-tap sets. The exhaustive batch is one tap
// away ("All"), never the starting state. Exclusions are one folded
// line inside the sheet, in plain words, out of the checklist.
//
// The batch's kept pictures (the legacy page's comparison grids) are
// not re-expressed here — §7.10's surface for this band is the table;
// the artifact data is typed in utility-api.ts for the surface that
// takes the grids up. See NOTES.md.

import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiFailure, PinRequired } from "../api";
import { useToast } from "../shell/toast";
import {
  BENCH_TASKS,
  BENCH_TASK_WORDS,
  cancelBench,
  dayWords,
  fetchBench,
  runBench,
  type BenchPayload,
  type BenchRow,
  type BenchTask,
} from "./utility-api";

// ---- the comparison table -------------------------------------------------

type SortKey = "label" | "speed" | "peak" | "accuracy" | "adherence"
  | "consistency" | "style_accuracy";

interface Column {
  key: SortKey;
  word: string;
  /** Second-rank columns join at desktop width (§7.10). */
  rank2?: boolean;
  value: (r: BenchRow) => string | number | null | undefined;
  render: (r: BenchRow) => string;
}

function pct(v: number | null | undefined): string {
  return v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`;
}

function num(v: number | null | undefined, unit: string): string {
  return v === null || v === undefined ? "—" : `${v.toLocaleString()}${unit}`;
}

const COLUMNS: Column[] = [
  {
    key: "label", word: "Setup",
    value: (r) => r.label || r.id,
    render: (r) => r.label || r.id,
  },
  {
    key: "speed", word: "Speed",
    value: (r) => r.tasks.make?.median_seconds,
    render: (r) => num(r.tasks.make?.median_seconds, " s"),
  },
  {
    key: "peak", word: "Peak memory",
    value: (r) => r.tasks.make?.peak_vram_mib,
    render: (r) => num(r.tasks.make?.peak_vram_mib, " MiB"),
  },
  {
    key: "accuracy", word: "Accuracy",
    value: (r) => r.tasks.make?.accuracy,
    render: (r) => pct(r.tasks.make?.accuracy),
  },
  {
    key: "adherence", word: "Adherence",
    value: (r) => r.tasks.style?.adherence,
    render: (r) => pct(r.tasks.style?.adherence),
  },
  {
    key: "consistency", word: "Consistency", rank2: true,
    value: (r) => r.tasks.make?.consistency?.off_palette_worst,
    render: (r) => {
      const v = r.tasks.make?.consistency?.off_palette_worst;
      return v === null || v === undefined ? "—" : `worst off-palette ${pct(v)}`;
    },
  },
  {
    key: "style_accuracy", word: "Style accuracy", rank2: true,
    value: (r) => r.tasks.style?.accuracy,
    render: (r) => pct(r.tasks.style?.accuracy),
  },
];

function BenchTable({
  data,
  sortKey,
  sortDir,
  onSort,
}: {
  data: BenchPayload;
  sortKey: SortKey;
  sortDir: 1 | -1;
  onSort: (key: SortKey) => void;
}) {
  const picks = useMemo(
    () => new Set(data.setups.filter((s) => s.pick).map((s) => s.id)),
    [data.setups],
  );
  const rows = useMemo(() => {
    const col = COLUMNS.find((c) => c.key === sortKey) ?? COLUMNS[0]!;
    return [...data.rows].sort((a, b) => {
      const va = col.value(a);
      const vb = col.value(b);
      if (va === null || va === undefined) return 1;
      if (vb === null || vb === undefined) return -1;
      const d = typeof va === "string"
        ? va.localeCompare(String(vb))
        : va - Number(vb);
      return d * sortDir;
    });
  }, [data.rows, sortKey, sortDir]);

  return (
    <div className="overflow-x-auto rounded-card border border-line bg-panel shadow-card">
      <table className="w-full border-collapse">
        <thead>
          <tr>
            {COLUMNS.map((c) => (
              <th
                key={c.key}
                className={`border-b border-line text-left ${c.rank2 ? "hidden md:table-cell" : ""}`}
              >
                <button
                  type="button"
                  onClick={() => onSort(c.key)}
                  className={`t-micro flex min-h-[var(--tap)] w-full cursor-pointer items-center gap-1 border-0 bg-transparent px-3 text-left ${
                    sortKey === c.key ? "text-brand" : "text-ink-2"
                  }`}
                >
                  {c.word}
                  {sortKey === c.key ? (sortDir > 0 ? "↑" : "↓") : ""}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const pick = picks.has(r.id);
            return (
              <tr key={r.id} className={pick ? "bg-panel-2" : undefined}>
                {COLUMNS.map((c, i) => (
                  <td
                    key={c.key}
                    className={`t-body border-b border-line px-3 py-2 ${c.rank2 ? "hidden md:table-cell" : ""}`}
                  >
                    {i === 0 ? (
                      <span>
                        <span className="font-semibold">{c.render(r)}</span>
                        {pick && (
                          <span className="t-micro ml-2 rounded-badge bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-2 py-1 text-primary-foreground">
                            The pick
                          </span>
                        )}
                        {r.candidate && (
                          <span className="t-small block text-ink-2">
                            {`Named a ${r.candidate} candidate`}
                          </span>
                        )}
                      </span>
                    ) : (
                      c.render(r)
                    )}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="t-small my-0 px-3 py-2 text-ink-2">
        Speed is the median seconds per picture over the batch's fixed
        seeds; peak memory is the most video memory any run used;
        accuracy and adherence are shares of what was judged.
      </p>
    </div>
  );
}

function Provenance({ data }: { data: BenchPayload }) {
  // Practice mode's statement sits in the provenance line's position,
  // once (§7.10) — it replaces the line, it does not join it.
  if (data.simulated) {
    return (
      <p className="t-small my-0 text-ink-2">
        Practice — this batch is made up to show the page; nothing here ran
        on a PC.
      </p>
    );
  }
  const batch = data.batch;
  if (!batch) return null;
  return (
    <details className="px-1">
      <summary className="t-small flex min-h-[var(--tap)] cursor-pointer items-center text-ink-2">
        {`Batch of ${dayWords(batch.at)} · this PC · seeds fixed`}
      </summary>
      <div className="flex flex-col gap-2 pb-2">
        <p className="t-small my-0">
          A benchmark proves performance, not rigging — the Smoke page is
          the rigging record.
        </p>
        <p className="t-small my-0 text-ink-2">
          {`Ran on this PC · profile ${batch.profile || "unknown"} · seeds ${(batch.seeds ?? []).join(", ")}.`}
        </p>
      </div>
    </details>
  );
}

// ---- the Run sheet ----------------------------------------------------------

function smartDefault(data: BenchPayload): Set<string> {
  const candidates = new Set(
    data.rows.filter((r) => r.candidate).map((r) => r.id),
  );
  return new Set(
    data.setups
      .filter((s) => !s.excluded && (s.pick || candidates.has(s.id)))
      .map((s) => s.id),
  );
}

function RunSheet({
  data,
  onClose,
  onStarted,
}: {
  data: BenchPayload;
  onClose: () => void;
  onStarted: () => void;
}) {
  const { show } = useToast();
  const runnable = useMemo(
    () => data.setups.filter((s) => !s.excluded),
    [data.setups],
  );
  const excluded = useMemo(
    () => data.setups.filter((s) => s.excluded),
    [data.setups],
  );
  const [chosen, setChosen] = useState<Set<string>>(() => smartDefault(data));
  const [tasks, setTasks] = useState<Set<BenchTask>>(
    () => new Set(BENCH_TASKS),
  );
  const [starting, setStarting] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const toggleSetup = (id: string, on: boolean) => {
    setChosen((prev) => {
      const next = new Set(prev);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  };
  const toggleTask = (t: BenchTask, on: boolean) => {
    setTasks((prev) => {
      const next = new Set(prev);
      if (on) next.add(t);
      else next.delete(t);
      return next;
    });
  };
  const applySet = (
    pickFn: (s: BenchPayload["setups"][number]) => boolean,
    words: string,
  ) => {
    setChosen(new Set(runnable.filter(pickFn).map((s) => s.id)));
    show(words, "done");
  };

  const start = async () => {
    const setups = [...chosen];
    const chosenTasks = BENCH_TASKS.filter((t) => tasks.has(t));
    if (!setups.length) {
      show("Pick at least one setup.", "attention");
      return;
    }
    if (!chosenTasks.length) {
      show("Pick at least one task.", "attention");
      return;
    }
    setStarting(true);
    try {
      await runBench({ setups, tasks: chosenTasks });
      show("Benchmark batch started — this page follows it.", "done");
      onStarted();
      onClose();
    } catch (err) {
      show(
        err instanceof ApiFailure || err instanceof Error
          ? err.message
          : "The batch did not start.",
        "failed",
      );
      setStarting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 sm:items-center"
      onClick={onClose}
      role="presentation"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Run a batch"
        className="max-h-[90vh] w-full max-w-[560px] overflow-y-auto rounded-sheet bg-panel p-4 shadow-sheet"
        onClick={(e) => e.stopPropagation()}
      >
        <p className="t-title my-0">Run a batch</p>
        <p className="t-small mt-1 text-ink-2">
          The selection starts from the pick for each kind, plus any setup
          the last batch named a candidate. Widen it only on purpose.
        </p>

        <div className="mt-3 flex flex-col gap-1">
          {BENCH_TASKS.map((t) => (
            <label
              key={t}
              className="flex min-h-[var(--tap)] cursor-pointer items-center gap-2"
            >
              <input
                type="checkbox"
                checked={tasks.has(t)}
                onChange={(e) => toggleTask(t, e.target.checked)}
              />
              <span>{BENCH_TASK_WORDS[t]}</span>
            </label>
          ))}
        </div>

        <div className="mt-2 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => applySet((s) => s.pick, "Picks only.")}
            className="min-h-[var(--tap)] cursor-pointer rounded-ctl border border-line bg-panel-2 px-3 font-semibold text-ink"
          >
            Picks only
          </button>
          <button
            type="button"
            onClick={() =>
              applySet(
                (s) => !s.mark || s.mark === "untested",
                "Unmarked setups.",
              )
            }
            className="min-h-[var(--tap)] cursor-pointer rounded-ctl border border-line bg-panel-2 px-3 font-semibold text-ink"
          >
            Unmarked
          </button>
          <button
            type="button"
            onClick={() => applySet(() => true, "Every setup that can be benchmarked.")}
            className="min-h-[var(--tap)] cursor-pointer rounded-ctl border border-line bg-panel-2 px-3 font-semibold text-ink"
          >
            All
          </button>
        </div>

        <div className="mt-2 flex flex-col gap-1">
          {runnable.map((s) => (
            <label
              key={s.id}
              className="flex min-h-[var(--tap)] cursor-pointer items-center gap-2"
            >
              <input
                type="checkbox"
                checked={chosen.has(s.id)}
                onChange={(e) => toggleSetup(s.id, e.target.checked)}
              />
              <span>
                {s.label}
                {s.pick && (
                  <span className="t-micro ml-2 rounded-badge bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-2 py-1 text-primary-foreground">
                    The pick
                  </span>
                )}
                <span className="t-small text-ink-2">
                  {` · ${s.kind}${s.mark && s.mark !== "untested" ? ` · marked ${s.mark}` : ""}`}
                </span>
              </span>
            </label>
          ))}
        </div>

        {excluded.length > 0 && (
          <details className="mt-2">
            <summary className="t-small flex min-h-[var(--tap)] cursor-pointer items-center text-ink-2">
              {`${excluded.length} setup${excluded.length === 1 ? "" : "s"} can't be benchmarked`}
            </summary>
            <div className="flex flex-col gap-1 pb-2">
              {excluded.map((s) => (
                <p key={s.id} className="t-small my-0 text-ink-2">
                  {`${s.label} — ${s.excluded}`}
                </p>
              ))}
            </div>
          </details>
        )}

        <div className="mt-3 flex items-center justify-between gap-3">
          <span className="t-small text-ink-2">
            {`${chosen.size} of ${runnable.length} setups chosen`}
          </span>
          <button
            type="button"
            disabled={starting}
            onClick={() => void start()}
            className="min-h-[var(--tap)] cursor-pointer rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-primary-foreground disabled:opacity-50"
          >
            Run the batch
          </button>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="mt-2 min-h-[var(--tap)] w-full cursor-pointer rounded-ctl border-0 bg-transparent font-semibold text-ink"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}

// ---- the page -----------------------------------------------------------------

export function Benchmarks() {
  const queryClient = useQueryClient();
  const { show } = useToast();
  const [sortKey, setSortKey] = useState<SortKey>("label");
  const [sortDir, setSortDir] = useState<1 | -1>(1);
  const [sheetOpen, setSheetOpen] = useState(false);

  const benchQuery = useQuery({
    queryKey: ["utility", "bench"],
    queryFn: fetchBench,
    refetchInterval: (query) =>
      query.state.data?.run.running ? 5000 : 30000,
  });
  const data = benchQuery.data;

  const onSort = (key: SortKey) => {
    if (sortKey === key) setSortDir((d) => (d > 0 ? -1 : 1));
    else {
      setSortKey(key);
      setSortDir(1);
    }
  };

  if (benchQuery.isPending) {
    return <p className="t-body text-ink-2">Reading the latest batch…</p>;
  }
  if (benchQuery.isError) {
    if (benchQuery.error instanceof PinRequired) throw benchQuery.error;
    return (
      <p className="t-body text-fail">
        The benchmarks could not be read. Try again in a moment.
      </p>
    );
  }
  if (!data) return null;

  const run = data.run;
  const cancel = async () => {
    try {
      await cancelBench();
      show(
        "Cancelling — the run in flight stops and nothing is recorded.",
        "attention",
      );
      await queryClient.invalidateQueries({ queryKey: ["utility", "bench"] });
    } catch (err) {
      show(
        err instanceof Error ? err.message : "The batch did not cancel.",
        "failed",
      );
    }
  };

  return (
    <div className="flex flex-col gap-3">
      {data.batch ? (
        <>
          <BenchTable
            data={data}
            sortKey={sortKey}
            sortDir={sortDir}
            onSort={onSort}
          />
          <Provenance data={data} />
        </>
      ) : data.simulated ? (
        <Provenance data={data} />
      ) : (
        <p className="t-body my-0 text-ink-2">
          No benchmark batch has been run on this PC yet. Run one and its
          results stand here as a table.
        </p>
      )}

      {run.running ? (
        <section className="rounded-card border border-line bg-panel p-3 shadow-card">
          <p className="t-title my-0">A batch is running</p>
          <p className="t-small text-ink-2">
            {run.lines.length
              ? `${run.lines.length} progress line${run.lines.length === 1 ? "" : "s"} so far — this page updates as it runs.`
              : "Starting…"}
          </p>
          <button
            type="button"
            onClick={() => void cancel()}
            className="min-h-[var(--tap)] cursor-pointer rounded-ctl border border-line bg-panel-2 px-3 font-semibold text-ink"
          >
            Cancel the batch
          </button>
        </section>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => setSheetOpen(true)}
            className="min-h-[var(--tap)] cursor-pointer rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-primary-foreground"
          >
            Run a batch
          </button>
          {run.error && (
            <span className="t-small text-ink-2">
              {`The last batch stopped: ${run.error}`}
            </span>
          )}
        </div>
      )}

      {sheetOpen && (
        <RunSheet
          data={data}
          onClose={() => setSheetOpen(false)}
          onStarted={() => {
            void queryClient.invalidateQueries({
              queryKey: ["utility", "bench"],
            });
          }}
        />
      )}
    </div>
  );
}
