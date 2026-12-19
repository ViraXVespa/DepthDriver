import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ageWords, comfyWords, comfyWorking, fetchComfy, fetchJobs, get, watcherStalled, type JobRow } from "../api";
import { setMachineAuthors, smokeCounts } from "../smoke/categories";
import { allRows, type SmokePayload } from "../smoke/types";
import { watcherLine } from "../smoke/watcher";

// The header — a fixed inventory, composed once (design §5.2), left to
// right: menu button; back (drill-downs only); the title block
// (eyebrow over title, the title guaranteed its width); the activity
// cluster in priority order — jobs indicator, server ticker, bug
// button. When space runs out the elements shed in the design's
// order: ticker words, then the jobs percent, then the eyebrow. The
// menu button, the bug button and the title never shed.
//
// One bounded exception to that order (issue #1039): when the ticker
// carries the stall warning ("Watch looks stuck" — the one
// safety-relevant ticker state, and its longest phrase), the title
// eyebrow and the title block's width guarantee shed BEFORE the
// ticker words. Under the standing order the warning truncated to
// "Watch looks st…" at phone width, illegible in exactly the state
// it exists for. The title itself still never sheds; only the
// eyebrow above it and the block's min-width go, and only while the
// warning stands.
//
// The exception extends to the working states (issue #1042): the
// running/reviewing words are the longest the ticker ever carries
// ("Running · Make the four body pictures (studio action, boss /
// model)" measures ~400px against the span's ~100px), and under the
// standing order they truncated to a fraction of themselves in
// exactly the state the ticker exists to name — what is running
// now. The shed is the same bounded shape: eyebrow and min-width
// only, only while work is being named. The ticker's projection
// also carries a short label (the case's name without its
// "(studio action…)" suffix — api.py's _ticker_watcher), which the
// words use; the popover keeps the full label, where there is room
// for it.
//
// The shed's floor is the title's own width (issue #1058): with the
// floor at zero, the flex contest went to the ticker's min-content
// and the h1's ellipsis cut the page's name itself ("S…", or off
// the header entirely at the full label) — the guarantee above,
// broken in exactly the states the exception covers. The block now
// sheds its 40% guarantee to the title's max-content and no
// further; the ticker, which has its own ellipsis and short label,
// absorbs what is left.

export interface HeaderInfo {
  title: string;
  eyebrow: string;
  back?: { label: string; onBack: () => void } | undefined;
}

function Ticker({ simulated }: { simulated: boolean }) {
  const [open, setOpen] = useState(false);
  const [lastGoodAt, setLastGoodAt] = useState<number | null>(null);
  const query = useQuery({
    queryKey: ["comfy"],
    queryFn: fetchComfy,
    refetchInterval: 5000,
    retry: false,
    enabled: !simulated,
  });

  useEffect(() => {
    if (query.data && query.dataUpdatedAt) setLastGoodAt(query.dataUpdatedAt);
  }, [query.data, query.dataUpdatedAt]);

  // The Smoke watcher's relay (issue #1066): the watcher line
  // left the Smoke page's banner for this indicator. The ticker's
  // words already name Smoke as the current job when the watcher
  // is the one working (api.ts's comfyWords); the popout carries
  // the line itself — the owed count and its decomposition, the
  // heartbeat, the blocked and no-watcher sentences with their
  // remedies — computed by the one shared computation
  // (smoke/watcher.ts) from the Smoke payload, the same rows and
  // counts the surface reads. The payload is fetched while the
  // popout stands open (the Smoke surface's own query keeps the
  // same cache entry warm while that surface is mounted); with
  // no payload read yet, the popout's Smoke watch row below
  // stands on the ticker projection alone, as it did before the
  // line moved here.
  const smokeQuery = useQuery({
    queryKey: ["smoke"],
    queryFn: () => get<SmokePayload>("/smoke"),
    enabled: open && !simulated,
    staleTime: 10_000,
    retry: false,
  });
  const watch = useMemo(() => {
    const payload = smokeQuery.data;
    if (!payload || payload.simulated) return null;
    // The counts below read the machine authors' names from where
    // the payload lands them (issue #2300), the same read the
    // Smoke surface makes of its own fetch.
    setMachineAuthors(payload.machine_authors);
    const rows = allRows(payload);
    return watcherLine(payload, rows, smokeCounts(rows));
  }, [smokeQuery.data]);

  // In practice mode the ticker is absent — the banner owns that fact.
  if (simulated) return null;

  const now = Date.now();
  const c = query.data;
  const failed = query.isError || !c;
  const working = !failed && comfyWorking(c);
  // A watch waiting past the Smoke page's own warning threshold is
  // not idle-green (issue #1036): the ticker's subject there is the
  // watch, and its words name it in the Smoke surface's own phrase.
  // Work in progress and a down server still outrank it — both are
  // named first, as the words' order already rules.
  const stalled = !failed && !working && c.state !== "down" && watcherStalled(c, now);
  // A failed read's words carry the last good read's age (issue
  // #1903, §5.2: "Server unknown" with the age — never silence,
  // never stale words worn as fresh). With no good read yet there
  // is no age to carry and the bare words stand.
  const words = failed
    ? lastGoodAt
      ? `Server unknown · ${ageWords(lastGoodAt, now)}`
      : "Server unknown"
    : stalled
      ? "Watch looks stuck"
      : comfyWords(c);
  const state = failed
    ? "unknown"
    : working
      ? "working"
      : c.state === "down"
        ? "down"
        : stalled
          ? "stalled"
          : "idle";
  const dot =
    state === "idle"
      ? "bg-ok"
      : state === "working"
        ? "bg-run dd-live-pulse"
        : state === "down"
          ? "bg-fail"
          : state === "stalled"
            ? "bg-warn"
            : "bg-unknown";

  return (
    <span className="relative min-w-0 flex-[0_1_auto]">
      <button
        type="button"
        aria-haspopup="true"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="grid min-w-0 cursor-pointer grid-cols-[auto_minmax(0,1fr)] items-center gap-1.5 border-0 bg-transparent px-0.5 py-1 text-left text-[12.5px] whitespace-nowrap text-ink-2"
      >
        <span className={`h-2 w-2 flex-none rounded-full ${dot}`} aria-hidden="true" />
        <span className="min-w-0 overflow-hidden text-ellipsis">{words}</span>
      </button>
      {open && (
        <>
          <span
            className="fixed inset-0 z-30"
            aria-hidden="true"
            onClick={() => setOpen(false)}
          />
          <span className="absolute top-[calc(var(--header-h)-6px)] right-0 z-40 block w-[min(320px,calc(100vw-20px))] rounded-card border border-line bg-panel p-3 shadow-raised">
            {failed ? (
              <>
                <Row k="Server" v="Unknown" />
                <span className="t-small mt-1 block text-ink-2">
                  The server's state could not be read just now.
                </span>
              </>
            ) : (
              <>
                {c.doing && (
                  <Row
                    k="Doing now"
                    v={
                      c.doing_since
                        ? `${c.doing} · started ${ageWords(c.doing_since * 1000, now)}`
                        : c.doing
                    }
                  />
                )}
                {watch ? (
                  <span className="smoke-watch-relay block py-0.5">
                    <span className="text-ink-2">Smoke watch</span>
                    <span
                      className={`mt-0.5 flex items-start gap-1.5 ${watch.warn ? "text-fail" : ""}`}
                    >
                      {watch.alive ? (
                        <span className="smoke-watcher-dot mt-1" aria-hidden="true" />
                      ) : null}
                      <span className="smoke-watch-line">{watch.text}</span>
                    </span>
                  </span>
                ) : c.watcher ? (
                  <Row
                    k="Smoke watch"
                    v={
                      c.watcher.kind === "reviewing"
                        ? `Judging ${c.watcher.label ?? "a case"}`
                        : c.watcher.kind === "running"
                          ? `Running ${c.watcher.label ?? "a case"}`
                          : c.watcher.kind === "waiting"
                            ? c.watcher.since
                              ? `Waiting between cases · began ${ageWords(Date.parse(c.watcher.since), now)}`
                              : "Waiting between cases"
                            : "Running — its activity is not recorded"
                    }
                  />
                ) : null}
                {!c.doing && c.state === "working" && (
                  <span className="t-small mb-1 block text-ink-2">
                    The server is running a prompt this studio didn't start — the smoke
                    watcher, or ComfyUI used directly.
                  </span>
                )}
                <Row
                  k="Waiting"
                  v={`${c.waiting || 0} prompt${c.waiting === 1 ? "" : "s"} in the server's queue`}
                />
              </>
            )}
            {lastGoodAt && (
              <Row
                k="Last read"
                v={now - lastGoodAt < 45000 ? "Just now" : ageWords(lastGoodAt, now)}
              />
            )}
          </span>
        </>
      )}
    </span>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <span className="flex items-baseline justify-between gap-3 py-0.5">
      <span className="text-ink-2">{k}</span>
      <b className="text-right">{v}</b>
    </span>
  );
}

const ACTIVE = new Set(["queued", "running"]);
// The finished states that wait for the user's verdict — the API
// layer's ASK_STATUSES (studio/api.py), the tree's standing answer
// to which end states carry a result worth asking about; cancelled
// and lost never wait (issue #1903).
const VERDICT_WAITING = new Set(["done", "failed", "error"]);

function JobsIndicator() {
  const query = useQuery({
    queryKey: ["jobs"],
    queryFn: fetchJobs,
    refetchInterval: 3000,
    retry: false,
  });

  const pill =
    "inline-flex min-h-[var(--tap)] cursor-pointer items-center gap-2 rounded-full bg-panel-2 px-3 text-[13px] font-bold text-ink no-underline";

  // A failed read has an explicit unknown form (issue #1903,
  // §5.2/§9 D6): never silence — a failed read rendering as
  // nothing is exactly what "no jobs" looks like — and never
  // stale rows worn as fresh, the ticker's own stance.
  if (query.isError) {
    return (
      <Link className={pill} to="/jobs" title="The jobs read failed — tap to open Jobs">
        <span className="h-[9px] w-[9px] flex-none rounded-full bg-unknown" aria-hidden="true" />
        <span>Jobs unknown</span>
      </Link>
    );
  }

  const rows: JobRow[] = query.data ?? [];
  const active = rows.filter((j) => ACTIVE.has(j.status));

  if (active.length) {
    const one = active.length === 1 ? active[0] : undefined;
    return (
      <Link
        className={pill}
        to="/jobs"
        title={one ? one.cmd : `${active.length} jobs running`}
      >
        <span
          className="dd-live-spin h-4 w-4 flex-none rounded-full border-2 border-run border-r-transparent"
          aria-hidden="true"
        />
        <span className="max-[480px]:hidden">
          {one ? `${Math.round(one.pct)}%` : `${active.length} running`}
        </span>
        <span className="min-[481px]:hidden">{active.length}</span>
      </Link>
    );
  }

  // Finished, waiting for her verdict, and not yet looked at —
  // derived from the server's job records (each job's seen stamp,
  // laid by the Jobs surface when it renders the job, issue
  // #1903): persistent until she looks, across reloads and tabs,
  // counting jobs that finished while no tab was open. A seen
  // stamp counts only at or after the finish.
  const unseen = rows.filter(
    (j) =>
      VERDICT_WAITING.has(j.status) &&
      !(j.seen != null && j.finished != null && j.seen >= j.finished),
  );
  if (unseen.length) {
    return (
      <Link
        className={pill}
        to="/jobs"
        title={`${unseen.length} job${unseen.length === 1 ? "" : "s"} finished — waiting for your verdict`}
      >
        <span className="h-[9px] w-[9px] flex-none rounded-full bg-warn" aria-hidden="true" />
        <span>{unseen.length}</span>
      </Link>
    );
  }
  return null;
}

export function Header({
  info,
  simulated,
  onMenu,
}: {
  info: HeaderInfo;
  simulated: boolean;
  onMenu: () => void;
}) {
  // The shed reads, shared with the Ticker below through the query
  // cache (same key, one fetch): the exception above keys off the
  // states whose words the standing order would truncate — the
  // stall warning exactly as the Ticker words it ("Watch looks
  // stuck": a waiting watch aged past the Smoke page's warning
  // threshold, with no work in progress and the server not down),
  // and the working states (issue #1042), whose running/reviewing
  // words are the longest the ticker carries.
  const comfy = useQuery({
    queryKey: ["comfy"],
    queryFn: fetchComfy,
    refetchInterval: 5000,
    retry: false,
    enabled: !simulated,
  });
  const c = comfy.data;
  const stalled =
    !simulated &&
    !!c &&
    !comfyWorking(c) &&
    c.state !== "down" &&
    watcherStalled(c, Date.now());
  const working = !simulated && !!c && comfyWorking(c);
  const shed = stalled || working;
  return (
    <header className="flex h-[var(--header-h)] items-center gap-2 border-b border-line bg-bg px-3 max-[480px]:gap-1.5 max-[480px]:px-2">
      <button
        type="button"
        aria-label="Menu"
        aria-haspopup="true"
        onClick={onMenu}
        className="h-[var(--tap)] w-[var(--tap)] flex-none cursor-pointer rounded-ctl border-0 bg-panel text-[26px] leading-none"
      >
        &#9776;
      </button>
      {info.back && (
        <button
          type="button"
          aria-label={`Back to ${info.back.label}`}
          onClick={info.back.onBack}
          className="h-[var(--tap)] w-[var(--tap)] flex-none cursor-pointer rounded-ctl border-0 bg-panel text-[26px] leading-none"
        >
          &#8249;
        </button>
      )}
      <div
        className={`flex ${shed ? "min-w-max" : "min-w-[40%]"} flex-1 flex-col justify-center gap-px overflow-hidden`}
      >
        {!shed && (
          <div className="t-micro overflow-hidden whitespace-nowrap text-ellipsis text-ink-2 max-[380px]:hidden">
            {info.eyebrow}
          </div>
        )}
        <h1 className="t-title m-0 overflow-hidden whitespace-nowrap text-ellipsis">
          {info.title}
        </h1>
      </div>
      <div className="flex flex-[0_1_auto] items-center gap-2 max-[480px]:gap-1.5">
        <JobsIndicator />
        <Ticker simulated={simulated} />
        <Link
          to="/feedback"
          aria-label="Tell us what's wrong"
          title="Tell us what's wrong"
          className="flex h-[var(--tap)] w-[var(--tap)] flex-none items-center justify-center rounded-ctl bg-panel text-[17px] leading-none no-underline"
        >
          &#128027;
        </Link>
      </div>
    </header>
  );
}
