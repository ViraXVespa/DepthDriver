import { useState, useSyncExternalStore } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { StudioInfo } from "../api";
import { dismissNameSheet, meSnapshot, saveName, subscribeMe } from "./me";

// The name sheet (issue #577, restored by #2516): the app's first
// record in a session, with no name on the host file, raises it —
// "What name goes on this?" Saving writes the name through POST /me
// and the guarded record then proceeds signed; "Not now" (or the
// backdrop) goes ahead unnamed and the studio does not ask again this
// session. The legacy studio's sheet (web/js/me.js's ensureName) is
// the shape; the words are its own.

const inputCls =
  "min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-3 py-2 text-ink";
const primaryCls =
  "min-h-[var(--tap)] w-full rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-[var(--primary-foreground)] disabled:opacity-50";
const ghostCls =
  "min-h-[var(--tap)] w-full rounded-ctl border border-line bg-transparent px-4 font-semibold text-ink-2";

export function NameSheet() {
  const me = useSyncExternalStore(subscribeMe, meSnapshot);
  const queryClient = useQueryClient();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!me.sheetOpen) return null;

  const save = async () => {
    const name = text.trim();
    if (!name || busy) return;
    setBusy(true);
    setError("");
    try {
      await saveName(name);
      // The shell's /info read carries the name too; keep its cache
      // in step so a later refetch never reseeds the empty name.
      queryClient.setQueryData<StudioInfo>(["info"], (old) =>
        old ? { ...old, me: name } : old,
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't go through.");
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-40 flex items-end justify-center"
      role="dialog"
      aria-modal="true"
      aria-label="What name goes on this?"
    >
      <button
        type="button"
        aria-label="Not now — save it with no name"
        className="absolute inset-0 min-h-[var(--tap)] cursor-pointer border-0 bg-black/60"
        onClick={() => dismissNameSheet()}
      />
      <div className="relative max-h-[92vh] w-full max-w-xl overflow-y-auto rounded-t-sheet bg-panel p-4 shadow-sheet">
        <h2 className="t-title">What name goes on this?</h2>
        <p className="t-body mt-2 text-ink-2">
          Marks, notes and reports you leave carry your name, so whoever reads
          them later knows who said it. No name is set yet, so this would be
          saved with no name on it.
        </p>
        <label className="mt-3 block">
          <span className="t-body block">Your name</span>
          <input
            type="text"
            className={`${inputCls} mt-2`}
            maxLength={60}
            placeholder="Your name"
            autoComplete="name"
            autoFocus
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void save();
              }
            }}
          />
        </label>
        {error ? (
          <p className="t-small mt-2 text-fail" role="alert">
            {error}
          </p>
        ) : null}
        <button
          type="button"
          className={`${primaryCls} mt-4`}
          disabled={busy || !text.trim()}
          onClick={() => void save()}
        >
          Save my name
        </button>
        <button
          type="button"
          className={`${ghostCls} mt-2`}
          onClick={() => dismissNameSheet()}
        >
          Not now — save it with no name
        </button>
      </div>
    </div>
  );
}
