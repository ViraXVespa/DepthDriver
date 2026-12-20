import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiFailure, PinRequired, login } from "../api";

// The PIN gate renders no chrome at all (design §5.2): no header, no
// menu, no ticker, no bug button. A gate screen's only job is to be a
// gate. The words are the old gate's words.
export function PinGate() {
  const queryClient = useQueryClient();
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await login(pin);
      // The login set the cookie; re-reading /info now passes the gate.
      await queryClient.invalidateQueries({ queryKey: ["info"] });
    } catch (err) {
      // A refused login answers 401 with pin_required set, which the API
      // layer reads as PinRequired; at the gate it means the PIN was
      // wrong, and the words are the server's own for exactly that.
      setError(err instanceof ApiFailure ? err.message
        : err instanceof PinRequired ? "That PIN is not right."
        : "The studio could not be reached.");
      setBusy(false);
    }
  };

  return (
    <main className="mx-auto max-w-[560px] p-3 min-[1000px]:p-6">
      <form
        onSubmit={submit}
        className="rounded-card border border-line bg-[linear-gradient(180deg,var(--panel-top),var(--panel))] p-3 shadow-card"
      >
        <h2 className="t-display my-2 mb-3">Enter the studio PIN</h2>
        <p className="text-ink-2">
          This studio asks for a PIN. It is in the host file on the PC that runs it.
        </p>
        <label className="mt-3 block">
          <span className="t-small mb-1 block text-ink-2">PIN</span>
          <input
            type="password"
            inputMode="numeric"
            autoComplete="current-password"
            placeholder="PIN"
            value={pin}
            onChange={(e) => setPin(e.target.value)}
            autoFocus
            className="min-h-[var(--tap)] w-full rounded-ctl border border-line bg-panel-2 px-3 text-ink"
          />
        </label>
        {error && (
          <div className="mt-2 rounded-ctl border border-fail bg-fail-deep px-3 py-3">
            {error}
          </div>
        )}
        <button
          type="submit"
          disabled={busy}
          className="mt-3 min-h-[var(--tap)] w-full cursor-pointer rounded-ctl border-0 bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] font-bold text-primary-foreground shadow-[0_2px_14px_color-mix(in_srgb,var(--brand)_30%,transparent)] disabled:opacity-45"
        >
          Open the studio
        </button>
      </form>
    </main>
  );
}
