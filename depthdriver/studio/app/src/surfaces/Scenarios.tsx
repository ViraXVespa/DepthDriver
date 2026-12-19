// Start from a scenario (the legacy home's second door, scenarios.md
// §5.8, carried into the app with the cutover, issue #2477): one text
// field, up to three route cards rendered from the shared resolve
// report, and Apply behind a preview sheet. A scenario is a tested
// route: the types, bricks and setups that reach an outcome together.
// Nothing is made until a step runs.

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { get, post } from "../api";
import { useToast } from "../shell/toast";

interface WordsRow {
  words: string;
}

interface ScenarioRow {
  id: string;
  label?: string;
  asks?: string[];
}

interface RouteReport {
  scenario?: ScenarioRow;
  label?: string;
  makes_words?: string;
  have?: WordsRow[];
  would_add?: WordsRow[];
  conflicts?: WordsRow[];
  not_available?: WordsRow[];
  kinds?: WordsRow[];
  styles?: string;
  fits?: string;
  route_label?: string;
  notes?: { text?: string }[];
}

interface ScenariosPayload {
  scenarios?: ScenarioRow[];
  broken?: { problem: string }[];
}

interface PreviewPayload {
  files: WordsRow[];
  conflicts?: WordsRow[];
  not_available?: WordsRow[];
}

const cardCls =
  "rounded-card border border-line bg-[linear-gradient(180deg,var(--panel-top),var(--panel))] p-3 shadow-card";
const inputCls =
  "min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-3 text-ink";
const primaryCls =
  "flex min-h-[var(--tap)] w-full items-center justify-center rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-3 font-bold text-primary-foreground";
const secondaryCls =
  "flex min-h-[var(--tap)] w-full items-center justify-center rounded-ctl border border-line bg-panel-2 px-3 font-semibold text-ink";

function Bucket({ title, rows }: { title: string; rows?: WordsRow[] }) {
  if (!rows || !rows.length) return null;
  return (
    <div className="mt-2">
      <p className="t-small font-bold">{title}</p>
      {rows.map((r, i) => (
        <p key={i} className="t-small text-ink-2">
          {r.words}
        </p>
      ))}
    </div>
  );
}

function RouteCard({ report, onApplied }: { report: RouteReport; onApplied: () => void }) {
  const toast = useToast();
  const sc: ScenarioRow = report.scenario ?? { id: "" };
  const [name, setName] = useState("");
  const [preview, setPreview] = useState<PreviewPayload | null>(null);
  const [busy, setBusy] = useState(false);

  const askPreview = async () => {
    if (!name.trim()) {
      toast.show("Give it a name first.", "attention");
      return;
    }
    setBusy(true);
    try {
      const d = await post<PreviewPayload>(`/scenarios/${sc.id}/preview`, { name: name.trim() });
      setPreview(d);
    } catch (e) {
      toast.show(e instanceof Error ? e.message : "The preview did not answer.", "failed");
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    setBusy(true);
    try {
      const res = await post<{ created?: { id: string; name: string }[] }>(
        `/scenarios/${sc.id}/apply`,
        { name: name.trim() },
      );
      const first = res.created?.[0];
      toast.show(first ? `Made ${first.name}` : "Route applied");
      if (first) {
        window.location.href = `/app/subject/${first.id}`;
      } else {
        setPreview(null);
        onApplied();
      }
    } catch (e) {
      setPreview(null);
      toast.show(e instanceof Error ? e.message : "The route did not apply.", "failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={`${cardCls} mt-3`}>
      <p className="t-body font-bold">{report.label || sc.label || sc.id}</p>
      {report.makes_words && <p className="t-small mt-1">{report.makes_words}</p>}
      <Bucket title="You have this" rows={report.have} />
      <Bucket title="Would add" rows={report.would_add} />
      <Bucket title="Different version" rows={report.conflicts} />
      <Bucket title="Not available" rows={report.not_available} />
      {(report.kinds ?? []).map((k, i) => (
        <p key={i} className="t-small mt-1 text-ink-2">
          {k.words}
        </p>
      ))}
      {report.styles && <p className="t-small mt-1 text-ink-2">{report.styles}</p>}
      {report.fits && <p className="t-small mt-1 text-ink-2">{report.fits}</p>}
      {report.route_label && (
        <p className="t-small mt-1">
          <b>{report.route_label}</b>
        </p>
      )}
      {!!report.notes?.length && (
        <div className="mt-2">
          <p className="t-small font-bold">Anecdotal</p>
          {report.notes.map((n, i) => (
            <p key={i} className="t-small text-ink-2">
              {n.text ?? ""}
            </p>
          ))}
        </div>
      )}
      <label className="mt-3 block">
        <span className="t-small font-semibold">Name</span>
        <input
          className={`${inputCls} mt-1`}
          type="text"
          placeholder="Name for the first one"
          autoComplete="off"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </label>
      <button type="button" className={`${primaryCls} mt-3`} disabled={busy} onClick={askPreview}>
        Use this
      </button>
      {preview && (
        <div className="mt-3 rounded-ctl border border-line bg-panel-2 p-3" role="dialog" aria-label="Use this route?">
          <p className="t-title">Use this route?</p>
          <p className="t-small mt-1">
            {preview.files.length ? "This will add or change:" : "Nothing to add — everything it needs is here."}
          </p>
          {preview.files.map((f, i) => (
            <p key={i} className="t-small text-ink-2">
              {f.words}
            </p>
          ))}
          <Bucket title="Different version" rows={preview.conflicts} />
          {!!preview.not_available?.length && (
            <div className="mt-2">
              <p className="t-small font-bold">Not available</p>
              {preview.not_available.map((c, i) => (
                <p key={i} className="t-small text-ink-2">
                  {c.words} — its steps arrive on the Build list as not set up yet.
                </p>
              ))}
            </div>
          )}
          <button type="button" className={`${primaryCls} mt-3`} disabled={busy} onClick={apply}>
            Use this
          </button>
          <button type="button" className={`${secondaryCls} mt-2`} onClick={() => setPreview(null)}>
            Not yet
          </button>
        </div>
      )}
    </div>
  );
}

export function Scenarios() {
  const toast = useToast();
  const [words, setWords] = useState("");
  const [matches, setMatches] = useState<RouteReport[] | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const all = useQuery({
    queryKey: ["scenarios"],
    queryFn: () => get<ScenariosPayload>("/scenarios"),
  });

  const search = async (q: string) => {
    if (!q.trim()) {
      setMatches(null);
      return;
    }
    try {
      const res = await get<{ matches?: RouteReport[] }>(
        `/scenarios/find?q=${encodeURIComponent(q.trim())}`,
      );
      setMatches(res.matches ?? []);
    } catch (e) {
      toast.show(e instanceof Error ? e.message : "The search did not answer.", "failed");
    }
  };

  useEffect(() => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void search(words), 250);
    return () => window.clearTimeout(timer.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [words]);

  const scenarios = all.data?.scenarios ?? [];
  const broken = all.data?.broken ?? [];

  return (
    <div>
      <p className="t-small text-ink-2">
        A scenario is a tested route: the types, bricks and setups that reach an outcome together.
        Nothing is made until a step runs.
      </p>
      <label className="mt-3 block">
        <span className="t-small font-semibold">What do you want to make?</span>
        <input
          className={`${inputCls} mt-1`}
          type="text"
          placeholder="What do you want to make?"
          autoComplete="off"
          value={words}
          onChange={(e) => setWords(e.target.value)}
        />
      </label>
      {matches !== null &&
        (matches.length ? (
          matches.map((r, i) => (
            <RouteCard key={r.scenario?.id ?? i} report={r} onApplied={() => void search(words)} />
          ))
        ) : (
          <p className="t-body mt-3 text-ink-2">
            No route matches those words yet. Try other words, or start from a type instead.
          </p>
        ))}
      {!!scenarios.length && (
        <div className="mt-4">
          <p className="t-title">All routes</p>
          <div className="mt-2 flex flex-col gap-2">
            {scenarios.map((s) => (
              <button
                key={s.id}
                type="button"
                className="flex min-h-[var(--tap)] items-center rounded-ctl border border-line bg-panel px-3 text-left"
                onClick={() => setWords(s.asks?.[0] || s.label || "")}
              >
                <span>
                  <b>{s.label}</b>
                  <span className="t-small block text-ink-2">Tap to see the route</span>
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
      {!!broken.length && (
        <div className="mt-4">
          <p className="t-small text-ink-2">Scenarios that will not load:</p>
          {broken.map((b, i) => (
            <p key={i} className="t-small text-ink-2">
              {b.problem}
            </p>
          ))}
        </div>
      )}
      <p className="t-small mt-4 text-ink-2">
        You can also build a route from any parts yourself: pick a type and add steps freely. A
        route put together that way is labelled "Built from parts, untested together".
      </p>
    </div>
  );
}
