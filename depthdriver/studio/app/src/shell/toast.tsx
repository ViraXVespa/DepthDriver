import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useRouterState } from "@tanstack/react-router";

// Toasts — the design's three voices (§5.3), one at a time (a second
// replaces the first), words always canonical:
//   Done            — ink on panel, --ok edge; times out.
//   Needs attention — --warn edge; times out slowly.
//   Failed          — --fail edge; persists until dismissed or the
//                     screen changes. A failure never looks like a
//                     confirmation and never vanishes on a timer.
export type ToastVoice = "done" | "attention" | "failed";

interface ToastState {
  id: number;
  message: string;
  voice: ToastVoice;
}

const ToastContext = createContext<{ show: (message: string, voice?: ToastVoice) => void }>(
  { show: () => undefined },
);

export const useToast = () => useContext(ToastContext);

const TIMEOUT: Record<Exclude<ToastVoice, "failed">, number> = {
  done: 3500,
  attention: 6000,
};

export function ToastHost({ practice, children }: { practice: boolean; children: ReactNode }) {
  const [toast, setToast] = useState<ToastState | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const pathname = useRouterState({ select: (s) => s.location.pathname });

  const dismiss = useCallback(() => {
    window.clearTimeout(timer.current);
    setToast(null);
  }, []);

  const show = useCallback(
    (message: string, voice: ToastVoice = "done") => {
      window.clearTimeout(timer.current);
      setToast({ id: Date.now(), message, voice });
      if (voice !== "failed") {
        timer.current = window.setTimeout(() => setToast(null), TIMEOUT[voice]);
      }
    },
    [],
  );

  // A failed toast persists until dismissed — or the screen changes.
  useEffect(() => {
    dismiss();
  }, [pathname, dismiss]);

  const edge =
    toast?.voice === "failed"
      ? "border-l-fail"
      : toast?.voice === "attention"
        ? "border-l-warn"
        : "border-l-ok";

  return (
    <ToastContext.Provider value={{ show }}>
      {children}
      {toast && (
        <div
          role="status"
          className={`fixed left-1/2 z-50 flex max-w-[90vw] -translate-x-1/2 items-center gap-2 rounded-ctl border-l-4 bg-panel px-4 py-2.5 text-center text-ink shadow-raised ${edge}`}
          style={{
            top: `calc(var(--header-h) + ${practice ? "var(--banner-h) + " : ""}10px)`,
            animation: "dd-view-in var(--dur-2) var(--ease-out)",
          }}
        >
          <span>{toast.message}</span>
          {toast.voice === "failed" && (
            <button
              type="button"
              aria-label="Dismiss"
              onClick={dismiss}
              className="-my-2.5 -mr-3 ml-0 flex h-[var(--tap)] w-[var(--tap)] flex-none cursor-pointer items-center justify-center border-0 bg-transparent text-lg text-ink"
            >
              ×
            </button>
          )}
        </div>
      )}
    </ToastContext.Provider>
  );
}
