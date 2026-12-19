// Hardware — "what can this PC run, and what should it run?" The
// legacy hardware view's substance, reworded to the rebuild design:
// this PC and the honest offer the ±2 GB rule makes it, every profile
// with its picks and how they fit (the active one marked, and
// settable), the form that builds a new profile, and every model
// setup with its files — which are here, which are missing, and
// which need a license accepted first.
//
// Plain words throughout: no raw paths stand in the user's path (the
// payload's models_dir is never printed — the page says where model
// files live in words), fit renders from §3's fit table (a property,
// in words with its consequence; no measured size behind a claim, no
// claim), and a license is always the person's own act — a gated
// download names each license and waits for a per-license "I accepted
// it myself" before anything starts, and the server refuses the
// same way, so the gate holds even if this page is bypassed.

import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiFailure, PinRequired } from "../api";
import { useToast } from "../shell/toast";
import {
  createHwProfile,
  downloadHwModels,
  fetchHardware,
  setActiveHwProfile,
  type HardwarePayload,
  type HwFit,
  type HwProfile,
  type HwSetup,
} from "./utility-api";

// The kind words, one per workflow kind (the catalog's KIND_WORDS, as
// the legacy pages shared them).
const KIND_WORD: Record<string, string> = {
  still: "Pictures",
  edit: "Changing pictures",
  "multi-ref-still": "Pictures from several references",
  review: "Checking pictures",
  mesh: "3D models",
  refine: "Refining 3D",
  inpaint: "Masked fixes",
  denoise: "Cleaning pictures",
  tile: "Tiles",
  "wang-tile": "Tile edges",
  frames: "Flat frames",
  video: "Video",
  audio: "Sound",
  segment: "Cutting out",
};

const kindWord = (kind: string): string => KIND_WORD[kind] ?? kind;

function gb(v: number | null | undefined): string {
  return v === null || v === undefined
    ? "—"
    : `${Math.round(v * 10) / 10} GB`;
}

/** Fit, in §3's words: a property, not a state. Fits is the norm
 * (neutral ink); Tight carries its consequence in the warning
 * colour; Doesn't fit is the failure colour. A fit with no measured
 * or estimated size behind it renders nothing — the legacy pages'
 * rule, kept. */
function FitWords({ fit }: { fit: HwFit | null }) {
  if (!fit || fit.peak_mib === null || fit.peak_mib === undefined) return null;
  const est = fit.source === "estimate" ? " (estimate)" : "";
  if (fit.state === "fits")
    return <span>{`Fits${est}`}</span>;
  if (fit.state === "tight")
    return (
      <span className="text-warn">
        {`Tight — runs, some work moves to the CPU${est}`}
      </span>
    );
  if (fit.state === "too_big")
    return <span className="text-fail">{`Doesn't fit${est}`}</span>;
  if (fit.state === "heavy")
    return (
      <span className="text-warn">{`Heavy — slow on this PC${est}`}</span>
    );
  return null;
}

const sheetBtn =
  "min-h-[var(--tap)] cursor-pointer rounded-ctl border border-line bg-panel-2 px-3 font-semibold text-ink";
const primaryBtn =
  "min-h-[var(--tap)] cursor-pointer rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-primary-foreground disabled:opacity-50";

// ---- this PC ------------------------------------------------------------------

function MachineCard({ data }: { data: HardwarePayload }) {
  const m = data.machine;
  const a = data.assessment;
  const byId = useMemo(
    () => new Map(data.profiles.map((p) => [p.id, p])),
    [data.profiles],
  );
  const active = data.profiles.find((p) => p.id === data.active);
  return (
    <section className="rounded-card border border-line bg-panel p-3 shadow-card">
      <p className="t-title my-0">This PC</p>
      {data.simulated && (
        <p className="t-small text-ink-2">
          Practice — this card is made up to show the page; nothing here is
          read from a real PC.
        </p>
      )}
      {!m ? (
        <p className="t-body">
          No graphics card answered on this PC, so the studio can't read
          its hardware. The profiles and model setups below still stand.
        </p>
      ) : (
        <>
          <p className="t-body">
            <b>{m.name || "Graphics card"}</b>
            {` — ${gb(m.vram_gb)} of video memory.`}
          </p>
          {a?.auto ? (
            <p className="t-body my-0">
              {`A tested profile covers this card: ${byId.get(a.auto)?.label ?? "the tested profile"}.`}
            </p>
          ) : a?.below_all ? (
            <p className="t-body my-0">
              Your card is smaller than every profile DepthDriver ships, so
              no shipped profile is an honest fit. The route for a card
              like yours is a new hardware profile — build one below,
              around the models your card can hold.
            </p>
          ) : a && a.near_untested.length > 0 ? (
            <p className="t-body my-0">
              {`No tested profile covers a card within ${a.near_gb} GB of yours. Untested profiles near your card: ${a.near_untested.map((id) => byId.get(id)?.label ?? id).join("; ")}. Using one is a real offer — and running `}
              <b>Benchmarks</b>
              {" on it is how it gets tested."}
            </p>
          ) : null}
          {m.others && m.others.length > 0 && (
            <p className="t-small my-0 text-ink-2">
              {`Other cards answered too (${m.others.join(", ")}); profiles are read for the largest.`}
            </p>
          )}
        </>
      )}
      <p className="t-small text-ink-2">
        {active
          ? `In use now: ${active.label}.`
          : "No profile is in use yet."}
      </p>
      <p className="t-small my-0 text-ink-2">
        {data.models_dir
          ? "Model files live in ComfyUI's models folder on this PC."
          : "ComfyUI's models folder isn't set up yet, so downloads can't start."}
      </p>
    </section>
  );
}

// ---- profiles -------------------------------------------------------------------

function ProfileCard({
  profile,
  onUse,
}: {
  profile: HwProfile;
  onUse: (p: HwProfile) => void;
}) {
  const off = profile.offload || {};
  const offWords = [
    off.text_encoder
      ? `text encoder on the ${off.text_encoder === "gpu" ? "card" : "CPU"}`
      : null,
    off.lowvram ? "low-VRAM mode" : null,
    off.free_between_families ? "one model family at a time" : null,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <section className="rounded-card border border-line bg-panel p-3 shadow-card">
      <div className="flex items-center justify-between gap-2">
        <p className="t-title my-0">{profile.label}</p>
        <span className="flex flex-none flex-wrap gap-2">
          <span className="t-micro rounded-badge bg-panel-2 px-2 py-1 text-ink-2">
            {profile.tested ? "Tested" : "Untested"}
          </span>
          {profile.active && (
            <span className="t-micro rounded-badge bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-2 py-1 text-primary-foreground">
              In use
            </span>
          )}
          {profile.origin === "studio" && (
            <span className="t-micro rounded-badge bg-panel-2 px-2 py-1 text-ink-2">
              Made here
            </span>
          )}
        </span>
      </div>
      <p className="t-small text-ink-2">
        {`${gb(profile.vram_gb)} card · ${profile.ram_gb ?? "—"} GB RAM`}
      </p>
      {profile.about && <p className="t-body my-0">{profile.about}</p>}
      <div className="mt-2 flex flex-col gap-2">
        {profile.picks.map((row) => (
          <div key={row.kind} className="flex gap-3">
            <span className="t-small w-32 flex-none font-semibold">
              {kindWord(row.kind)}
            </span>
            <span className="grow">
              {row.label}
              <span className="t-small text-ink-2">
                {" · "}
                <FitWords fit={row.fit} />
              </span>
              {row.why && (
                <span className="t-small block text-ink-2">{row.why}</span>
              )}
            </span>
          </div>
        ))}
        {profile.left_out.map((row) => (
          <div key={row.kind} className="flex gap-3">
            <span className="t-small w-32 flex-none font-semibold">
              {kindWord(row.kind)}
            </span>
            <span className="t-small grow text-ink-2">
              {`Left out — ${row.why}`}
            </span>
          </div>
        ))}
      </div>
      {offWords && <p className="t-small text-ink-2">{offWords}</p>}
      {!profile.active && (
        <button
          type="button"
          onClick={() => onUse(profile)}
          className={sheetBtn}
        >
          Use this profile
        </button>
      )}
    </section>
  );
}

// ---- the new-profile sheet -------------------------------------------------------

interface PickDraft {
  workflow: string;
  why: string;
}

function ProfileSheet({
  data,
  onClose,
  onSaved,
}: {
  data: HardwarePayload;
  onClose: () => void;
  onSaved: (hw: HardwarePayload) => void;
}) {
  const { show } = useToast();
  const [label, setLabel] = useState("");
  const [pid, setPid] = useState("");
  const [vram, setVram] = useState(
    data.machine ? String(Math.floor(data.machine.vram_gb)) : "",
  );
  const [ram, setRam] = useState("");
  const [about, setAbout] = useState("");
  const [picks, setPicks] = useState<Record<string, PickDraft>>({});
  const [encoder, setEncoder] = useState<"cpu" | "gpu">("cpu");
  const [lowvram, setLowvram] = useState(false);
  const [freeFam, setFreeFam] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const setPick = (kind: string, patch: Partial<PickDraft>) =>
    setPicks((prev) => ({
      ...prev,
      [kind]: { workflow: "", why: "", ...prev[kind], ...patch },
    }));

  const save = async () => {
    setSaving(true);
    try {
      const res = await createHwProfile({
        id: pid.trim(),
        label: label.trim(),
        vram_gb: Number(vram),
        ram_gb: Number(ram),
        about: about.trim() || undefined,
        picks: data.kinds.map((k) => ({
          kind: k.kind,
          workflow: picks[k.kind]?.workflow ?? "",
          why: (picks[k.kind]?.why ?? "").trim(),
        })),
        offload: {
          text_encoder: encoder,
          lowvram,
          free_between_families: freeFam,
        },
      });
      show("Your profile is saved — it's in the list, ready to use.", "done");
      onSaved(res.hardware);
      onClose();
    } catch (err) {
      // The handler's check reasons (ApiError `problems`) ride beside
      // the message on the wire, but api.ts's request() surfaces only
      // the message — see NOTES.md. The message alone stands here.
      show(
        err instanceof ApiFailure || err instanceof Error
          ? err.message
          : "That profile was not saved.",
        "failed",
      );
      setSaving(false);
    }
  };

  const field =
    "min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel px-3 text-ink";
  return (
    <div
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 sm:items-center"
      onClick={onClose}
      role="presentation"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Build a hardware profile"
        className="max-h-[90vh] w-full max-w-[560px] overflow-y-auto rounded-sheet bg-panel p-4 shadow-sheet"
        onClick={(e) => e.stopPropagation()}
      >
        <p className="t-title my-0">Build a hardware profile</p>
        <p className="t-small mt-1 text-ink-2">
          A profile says what one size of card runs: the setup for each
          kind of work, and a line on why. A profile you build is untested
          until someone's runs on that size of card measure it — that's
          honest, and it's how the shipped community profiles started.
        </p>
        <div className="mt-3 flex flex-col gap-3">
          <label className="flex flex-col gap-1">
            <span className="t-small font-semibold">Name it</span>
            <input
              type="text"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="6 GB GPU (mine)"
              autoComplete="off"
              className={field}
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="t-small font-semibold">
              Short id (letters, numbers, dashes)
            </span>
            <input
              type="text"
              value={pid}
              onChange={(e) => setPid(e.target.value)}
              placeholder="6gb"
              autoComplete="off"
              className={field}
            />
          </label>
          <div className="flex gap-3">
            <label className="flex grow flex-col gap-1">
              <span className="t-small font-semibold">Card size (GB)</span>
              <input
                type="number"
                min={4}
                max={192}
                step={1}
                value={vram}
                onChange={(e) => setVram(e.target.value)}
                placeholder="6"
                className={field}
              />
            </label>
            <label className="flex grow flex-col gap-1">
              <span className="t-small font-semibold">RAM (GB)</span>
              <input
                type="number"
                min={8}
                step={1}
                value={ram}
                onChange={(e) => setRam(e.target.value)}
                placeholder="32"
                className={field}
              />
            </label>
          </div>
          <label className="flex flex-col gap-1">
            <span className="t-small font-semibold">About</span>
            <input
              type="text"
              value={about}
              onChange={(e) => setAbout(e.target.value)}
              placeholder="What this profile is for, in one line"
              autoComplete="off"
              className={field}
            />
          </label>
        </div>

        <p className="t-title mt-4">The picks</p>
        <p className="t-small text-ink-2">
          Every pick needs its why line. Leaving a kind out is a real
          answer — say why in its line and the profile records it.
        </p>
        <div className="flex flex-col gap-3">
          {data.kinds.map((k) => (
            <div key={k.kind} className="flex flex-col gap-1">
              <span className="t-small font-semibold">{kindWord(k.kind)}</span>
              <select
                value={picks[k.kind]?.workflow ?? ""}
                onChange={(e) => setPick(k.kind, { workflow: e.target.value })}
                className={field}
              >
                <option value="">Leave out</option>
                {k.setups.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}
                  </option>
                ))}
              </select>
              <input
                type="text"
                value={picks[k.kind]?.why ?? ""}
                onChange={(e) => setPick(k.kind, { why: e.target.value })}
                placeholder="Why this pick — or why it's left out"
                autoComplete="off"
                className={field}
              />
            </div>
          ))}
        </div>

        <p className="t-title mt-4">How models share the card</p>
        <div className="flex flex-col gap-2">
          <label className="flex flex-col gap-1">
            <span className="t-small font-semibold">Text encoder</span>
            <select
              value={encoder}
              onChange={(e) => setEncoder(e.target.value as "cpu" | "gpu")}
              className={field}
            >
              <option value="cpu">On the CPU</option>
              <option value="gpu">On the card</option>
            </select>
          </label>
          <label className="flex min-h-[var(--tap)] cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              checked={lowvram}
              onChange={(e) => setLowvram(e.target.checked)}
            />
            <span>Low-VRAM mode (for cards the picks only just fit)</span>
          </label>
          <label className="flex min-h-[var(--tap)] cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              checked={freeFam}
              onChange={(e) => setFreeFam(e.target.checked)}
            />
            <span>One model family at a time</span>
          </label>
        </div>

        <button
          type="button"
          disabled={saving}
          onClick={() => void save()}
          className={`${primaryBtn} mt-4 w-full`}
        >
          Save this profile
        </button>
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

// ---- setups and downloads ---------------------------------------------------------

function fileWords(s: HwSetup): string {
  const ready = s.files.filter((f) => f.state === "ready").length;
  if (ready === s.files.length) return "All its files are here";
  if (s.files.some((f) => f.state === "unknown"))
    return "File states not read on this PC";
  return `${ready} of ${s.files.length} files here`;
}

function fileStateWord(state: string): string {
  if (state === "ready") return "here";
  if (state === "missing") return "missing";
  if (state === "wrong-size")
    return "here, but not the recorded size — left alone";
  return "not checked";
}

function SetupRow({
  setup,
  chosen,
  onToggle,
}: {
  setup: HwSetup;
  chosen: boolean;
  onToggle: (id: string, on: boolean) => void;
}) {
  const missing = setup.files.some(
    (f) => f.state === "missing" || f.state === "wrong-size",
  );
  return (
    <div className="border-b border-line py-2 last:border-b-0">
      <label className="flex min-h-[var(--tap)] cursor-pointer items-center gap-2">
        <input
          type="checkbox"
          checked={chosen}
          disabled={!missing}
          onChange={(e) => onToggle(setup.id, e.target.checked)}
        />
        <span>
          {setup.label}
          <span className="t-small text-ink-2">
            {` · ${kindWord(setup.kind)} · `}
            <FitWords fit={setup.fit} />
            {` · ${fileWords(setup)}`}
          </span>
        </span>
      </label>
      {setup.gated && (
        <p className="t-small my-1">
          <span className="t-micro rounded-badge bg-panel-2 px-2 py-1 text-ink-2">
            License check needed
          </span>{" "}
          {setup.licenses.map((l, i) => (
            <span key={l.page || l.name}>
              {i ? ", " : null}
              <a href={l.page} target="_blank" rel="noopener noreferrer">
                {l.name}
              </a>
            </span>
          ))}
          {" — accept it yourself before this setup can download."}
        </p>
      )}
      <details>
        <summary className="t-small flex min-h-[var(--tap)] cursor-pointer items-center text-ink-2">
          {`Its files — ${fileWords(setup).toLowerCase()}`}
        </summary>
        <div className="flex flex-col gap-1 pb-2">
          {setup.files.map((f) => (
            <p key={f.file} className="t-small my-0">
              <span className={f.state === "ready" ? "" : "text-ink-2"}>
                {`${f.file} — ${fileStateWord(f.state)}`}
              </span>
              {f.gated && (
                <span className="t-micro ml-2 rounded-badge bg-panel-2 px-2 py-1 text-ink-2">
                  {`License: ${f.license || "check needed"}`}
                </span>
              )}
              {!f.has_source && f.state === "missing" && (
                <span className="text-ink-2">
                  {" · no download source recorded — get it by hand (the Models page of the docs)"}
                </span>
              )}
            </p>
          ))}
        </div>
      </details>
    </div>
  );
}

function LicenseSheet({
  setups,
  onClose,
  onConfirm,
}: {
  setups: HwSetup[];
  onClose: () => void;
  onConfirm: (acceptedPages: string[]) => void;
}) {
  const licenses = useMemo(() => {
    const map = new Map<string, { name: string; page: string }>();
    for (const s of setups)
      for (const l of s.licenses) if (l.page) map.set(l.page, l);
    return [...map.values()];
  }, [setups]);
  const [accepted, setAccepted] = useState<Set<string>>(new Set());
  const allAccepted =
    licenses.length > 0 && licenses.every((l) => accepted.has(l.page));

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 sm:items-center"
      onClick={onClose}
      role="presentation"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="License check first"
        className="max-h-[90vh] w-full max-w-[560px] overflow-y-auto rounded-sheet bg-panel p-4 shadow-sheet"
        onClick={(e) => e.stopPropagation()}
      >
        <p className="t-title my-0">License check first</p>
        <p className="t-small mt-1 text-ink-2">
          Some of these setups' files are license-gated. Nothing downloads
          until every license below is accepted — by you, on its own page.
        </p>
        <div className="mt-3 flex flex-col gap-3">
          {licenses.map((l) => (
            <div key={l.page}>
              <p className="t-body my-0 font-semibold">{l.name}</p>
              <p className="t-small text-ink-2">
                Read it and accept it yourself, on its own page —
                DepthDriver never accepts a license for you:{" "}
                <a href={l.page} target="_blank" rel="noopener noreferrer">
                  Open the license page
                </a>
              </p>
              <label className="flex min-h-[var(--tap)] cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={accepted.has(l.page)}
                  onChange={(e) =>
                    setAccepted((prev) => {
                      const next = new Set(prev);
                      if (e.target.checked) next.add(l.page);
                      else next.delete(l.page);
                      return next;
                    })
                  }
                />
                <span>I accepted this license myself</span>
              </label>
            </div>
          ))}
        </div>
        <button
          type="button"
          disabled={!allAccepted}
          onClick={() => onConfirm(licenses.map((l) => l.page))}
          className={`${primaryBtn} mt-3 w-full`}
        >
          Download
        </button>
        <button
          type="button"
          onClick={onClose}
          className="mt-2 min-h-[var(--tap)] w-full cursor-pointer rounded-ctl border-0 bg-transparent font-semibold text-ink"
        >
          Not yet
        </button>
      </div>
    </div>
  );
}

// ---- the page -----------------------------------------------------------------------

export function Hardware() {
  const queryClient = useQueryClient();
  const { show } = useToast();
  const [profileSheetOpen, setProfileSheetOpen] = useState(false);
  const [licenseFor, setLicenseFor] = useState<HwSetup[] | null>(null);
  // The chosen-for-download set survives redraws, the way the legacy
  // page kept it outside the DOM; it is seeded once, from the active
  // profile's picks whose files are missing.
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [seeded, setSeeded] = useState(false);

  const hwQuery = useQuery({
    queryKey: ["utility", "hardware"],
    queryFn: fetchHardware,
    refetchInterval: (query) =>
      query.state.data?.download.running ? 5000 : false,
  });
  const data = hwQuery.data;

  useEffect(() => {
    if (!data || seeded) return;
    setSeeded(true);
    const picks = new Set<string>();
    for (const p of data.profiles)
      if (p.active) for (const row of p.picks) picks.add(row.workflow);
    setChosen(
      new Set(
        data.setups
          .filter(
            (s) =>
              picks.has(s.id) &&
              s.files.some((f) => f.state === "missing"),
          )
          .map((s) => s.id),
      ),
    );
  }, [data, seeded]);

  if (hwQuery.isPending) {
    return <p className="t-body text-ink-2">Reading this PC…</p>;
  }
  if (hwQuery.isError) {
    if (hwQuery.error instanceof PinRequired) throw hwQuery.error;
    return (
      <p className="t-body text-fail">
        This PC's hardware could not be read. Try again in a moment.
      </p>
    );
  }
  if (!data) return null;

  const applyHardware = (hw: HardwarePayload) =>
    queryClient.setQueryData(["utility", "hardware"], hw);

  const useProfile = async (p: HwProfile) => {
    try {
      const res = await setActiveHwProfile(p.id);
      applyHardware(res.hardware);
      show(`${p.label} is the profile in use now.`, "done");
    } catch (err) {
      show(
        err instanceof Error ? err.message : "That profile was not taken up.",
        "failed",
      );
    }
  };

  const startDownload = async (setups: HwSetup[], accepted: string[]) => {
    try {
      const res = await downloadHwModels({
        setups: setups.map((s) => s.id),
        accepted,
      });
      applyHardware(res.hardware);
      show("Download started — this page follows it.", "done");
    } catch (err) {
      show(
        err instanceof Error ? err.message : "The download did not start.",
        "failed",
      );
    }
  };

  const toggleChosen = (id: string, on: boolean) =>
    setChosen((prev) => {
      const next = new Set(prev);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });

  const dl = data.download;
  const pickedSetups = data.setups.filter((s) => chosen.has(s.id));

  return (
    <div className="flex flex-col gap-3">
      <MachineCard data={data} />

      <section className="rounded-card border border-line bg-panel p-3 shadow-card">
        <div className="flex items-center justify-between gap-2">
          <p className="t-title my-0">Hardware profiles</p>
          <button
            type="button"
            onClick={() => setProfileSheetOpen(true)}
            className={sheetBtn}
          >
            Build a new profile
          </button>
        </div>
        <p className="t-small my-0 text-ink-2">
          What each size of machine runs. Tested means measured on that
          size of card; untested is a recommendation waiting for someone's
          runs.
        </p>
      </section>
      {data.profiles.map((p) => (
        <ProfileCard key={p.id} profile={p} onUse={(pr) => void useProfile(pr)} />
      ))}

      <section className="rounded-card border border-line bg-panel p-3 shadow-card">
        <p className="t-title my-0">Model setups for this PC</p>
        <p className="t-small text-ink-2">
          Every setup, the files it needs, and whether they're here. Fit is
          read against the profile in use.
        </p>
        {data.setups.map((s) => (
          <SetupRow
            key={s.id}
            setup={s}
            chosen={chosen.has(s.id)}
            onToggle={toggleChosen}
          />
        ))}
        {dl.running ? (
          <div className="mt-3">
            <p className="t-title my-0">Downloading</p>
            <p className="t-small text-ink-2">
              {dl.done.length || dl.failed.length
                ? `${dl.done.length} file${dl.done.length === 1 ? "" : "s"} downloaded so far${dl.failed.length ? ` · ${dl.failed.length} could not be fetched` : ""} — this page updates as it runs.`
                : "Starting…"}
            </p>
          </div>
        ) : (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => {
                if (!pickedSetups.length) {
                  show("Tick at least one setup to download.", "attention");
                  return;
                }
                if (pickedSetups.some((s) => s.gated))
                  setLicenseFor(pickedSetups);
                else void startDownload(pickedSetups, []);
              }}
              className={primaryBtn}
            >
              {pickedSetups.length
                ? `Download ${pickedSetups.length} setup${pickedSetups.length === 1 ? "" : "s"}`
                : "Download"}
            </button>
            {dl.error && (
              <span className="t-small text-ink-2">
                {`The last download stopped: ${dl.error}`}
              </span>
            )}
            {dl.done.length > 0 && (
              <span className="t-small text-ink-2">
                {`${dl.done.length} file${dl.done.length === 1 ? "" : "s"} downloaded last run.`}
              </span>
            )}
            {dl.failed.length > 0 && (
              <span className="t-small text-ink-2">
                {`${dl.failed.length} file${dl.failed.length === 1 ? "" : "s"} could not be fetched last run: ${dl.failed.join(", ")}.`}
              </span>
            )}
          </div>
        )}
      </section>

      {profileSheetOpen && (
        <ProfileSheet
          data={data}
          onClose={() => setProfileSheetOpen(false)}
          onSaved={applyHardware}
        />
      )}
      {licenseFor && (
        <LicenseSheet
          setups={licenseFor}
          onClose={() => setLicenseFor(null)}
          onConfirm={(accepted) => {
            const setups = licenseFor;
            setLicenseFor(null);
            void startDownload(setups, accepted);
          }}
        />
      )}
    </div>
  );
}
