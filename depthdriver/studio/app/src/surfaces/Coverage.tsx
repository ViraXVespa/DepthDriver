// Coverage — "which of the project's slots are filled?" (rebuild
// design §7.9). The first line is the state, in words — "0 of 2
// slots filled." — and there is no bar: a lone fill echoing its own
// number is prohibited (§3), so the words carry it. Every slot is a
// row: its name, what the project needs it for in the project's words, its
// state in the canonical words, and one primary action whose label
// matches what happens. Search and filters are furniture at scale
// only (rule E6): they appear when the list outgrows a screenful —
// the legacy page's threshold of 8 — and a 2-slot project gets two
// rows, immediately. "What counts as done?" lives behind its
// one-line disclosure; the zero-slot state keeps its explanation,
// because explanation belongs where data is absent.
//
// Routes assumed (see NOTES.md): an empty slot's action goes to the
// creation flow at "/new" with the slot carried as a search param,
// arriving with the slot visibly attached; a filled slot's action
// opens its subject at "/subject/$subjectId". Neither route is
// registered in router.tsx yet, so the actions are plain anchors
// under the app's basepath rather than typed Links — they become
// Links the step those routes land.

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { PinRequired } from "../api";
import {
  fetchCoverage,
  fetchUtilityInfo,
  human,
  type CoverageSlot,
} from "./utility-api";

// Search and filters appear when the list outgrows a screenful —
// the same threshold the legacy page and Verify use (rule E6).
const SEARCH_MIN = 8;

// The wire's slot states, in the canonical words (§3/§4, and the
// legacy states.js entries that entered the table for this page):
// the backend's "stale" is the Out of date state, never a badge of
// its own.
const STATE_WORDS: Record<
  CoverageSlot["state"],
  { word: string; tone: string }
> = {
  empty: { word: "Empty", tone: "text-unknown" },
  in_progress: { word: "In progress", tone: "text-run" },
  sent: { word: "Sent", tone: "text-ok" },
  stale: { word: "Out of date", tone: "text-warn" },
};

function SlotBadge({ slot }: { slot: CoverageSlot }) {
  const s = STATE_WORDS[slot.state];
  return (
    <span
      className={`t-micro flex-none rounded-badge border border-line bg-panel-2 px-2 py-1 ${s.tone}`}
    >
      {s.word}
    </span>
  );
}

function SlotRow({
  slot,
  typeNote,
  typeLabel,
}: {
  slot: CoverageSlot;
  typeNote: string;
  typeLabel: string;
}) {
  const name = human(slot.id);
  const purpose = typeNote || typeLabel || human(slot.type);
  return (
    <div className="flex items-center gap-3 rounded-card border border-line bg-panel px-3 py-2 shadow-card">
      <div className="min-w-0 grow">
        <p className="t-body my-0 font-semibold">{name}</p>
        <p className="t-small my-0 text-ink-2">{purpose}</p>
        {/* In progress: the subject standing in the slot is the row's
            own name — a subject stands in a slot under the slot's id
            (the backend's `subject` flag is that id match), so the
            badge's word and the Open action carry it, with no second
            naming. */}
      </div>
      <SlotBadge slot={slot} />
      {slot.subject ? (
        <a
          href={`/app/subject/${encodeURIComponent(slot.id)}`}
          className="flex min-h-[var(--tap)] flex-none items-center justify-center rounded-ctl border border-line bg-panel-2 px-3 font-semibold text-ink no-underline"
        >
          {`Open ${name}`}
        </a>
      ) : (
        <a
          href={`/app/new?slot=${encodeURIComponent(slot.id)}`}
          className="flex min-h-[var(--tap)] flex-none items-center justify-center rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-3 font-bold text-primary-foreground no-underline"
        >
          {`Start ${name}`}
        </a>
      )}
    </div>
  );
}

export function Coverage() {
  const coverageQuery = useQuery({
    queryKey: ["utility", "coverage"],
    queryFn: fetchCoverage,
    refetchInterval: 30000,
  });
  const infoQuery = useQuery({
    queryKey: ["utility", "info"],
    queryFn: fetchUtilityInfo,
    retry: false,
  });
  const [filterText, setFilterText] = useState("");
  const [filterType, setFilterType] = useState("");

  const data = coverageQuery.data;
  const all = useMemo(() => data?.all ?? [], [data]);
  const typeMeta = infoQuery.data?.type_meta ?? {};
  const types = useMemo(
    () => [...new Set(all.map((s) => s.type))].sort(),
    [all],
  );
  const shown = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    return all.filter(
      (s) =>
        (!filterType || s.type === filterType) &&
        (!q ||
          s.id.toLowerCase().includes(q) ||
          human(s.type).toLowerCase().includes(q)),
    );
  }, [all, filterText, filterType]);

  if (coverageQuery.isPending) {
    return <p className="t-body text-ink-2">Reading the project's slots…</p>;
  }
  if (coverageQuery.isError) {
    if (coverageQuery.error instanceof PinRequired) throw coverageQuery.error;
    return (
      <p className="t-body text-fail">
        The slots could not be read. Try again in a moment.
      </p>
    );
  }
  if (!data) return null;

  if (all.length === 0) {
    // The zero-slot state keeps its explanation: slots are defined
    // by the project, and until it names any there is nothing to track.
    return (
      <p className="t-body text-ink-2">
        A slot is something the project uses — a character, a place, a sound —
        that the studio can make and send back. This project has not named any
        slots yet: the project names them in its settings file on the PC
        (depthdriver.toml, the coverage list). Until it does, there is
        nothing for Coverage to track — everything you make from Home works
        as usual.
      </p>
    );
  }

  const filled = all.filter((s) => s.state === "sent").length;
  const earnsFurniture = all.length > SEARCH_MIN;

  return (
    <div className="flex flex-col gap-3">
      <p className="t-display my-0">{`${filled} of ${all.length} slots filled.`}</p>

      <details className="rounded-card border border-line bg-panel px-3 shadow-card">
        <summary className="flex min-h-[var(--tap)] cursor-pointer items-center font-semibold">
          What counts as done?
        </summary>
        <p className="t-small pb-3 text-ink-2">
          A slot is filled when something made here for it has been sent to
          the project. A subject standing in a slot reads In progress until it
          is sent; a slot with no subject yet reads Empty. A slot whose
          subject changed after it was sent reads Out of date, and counts as
          unfilled until it is sent again.
        </p>
      </details>

      {earnsFurniture && (
        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <label className="flex grow items-center gap-2">
              <span className="t-small font-semibold">Find a slot</span>
              <input
                type="text"
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                className="min-h-[var(--tap)] grow rounded-ctl border border-line bg-panel px-3 text-ink"
              />
            </label>
            <span className="t-small flex-none text-ink-2">
              {`${shown.length} of ${all.length}`}
            </span>
            <button
              type="button"
              disabled={!filterText}
              onClick={() => setFilterText("")}
              className="min-h-[var(--tap)] flex-none cursor-pointer rounded-ctl border border-line bg-panel-2 px-3 font-semibold text-ink disabled:opacity-50"
            >
              Clear
            </button>
          </div>
          {types.length > 1 && (
            <div className="flex flex-wrap gap-2">
              {["", ...types].map((t) => (
                <button
                  key={t || "all"}
                  type="button"
                  aria-pressed={filterType === t}
                  onClick={() => setFilterType(t)}
                  className={`min-h-[var(--tap)] cursor-pointer rounded-ctl border px-3 font-semibold ${
                    filterType === t
                      ? "border-transparent bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] text-primary-foreground"
                      : "border-line bg-panel-2 text-ink"
                  }`}
                >
                  {t
                    ? `${typeMeta[t]?.label || human(t)} (${all.filter((s) => s.type === t).length})`
                    : `All (${all.length})`}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {shown.length ? (
        <div className="flex flex-col gap-2 md:grid md:grid-cols-2 md:gap-3">
          {shown.map((s) => (
            <SlotRow
              key={`${s.type}:${s.id}`}
              slot={s}
              typeNote={typeMeta[s.type]?.note ?? ""}
              typeLabel={typeMeta[s.type]?.label ?? ""}
            />
          ))}
        </div>
      ) : (
        <p className="t-body text-ink-2">No slots match that search.</p>
      )}
    </div>
  );
}
