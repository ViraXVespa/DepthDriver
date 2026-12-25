import { useEffect, useRef } from "react";
import { Link, useRouterState } from "@tanstack/react-router";
import { ALL, type Destination } from "./destinations";

// The menu (design §5.1): the complete map, one tap from any screen —
// the three primaries first, carrying the same current-place marking
// as the bar, then every other destination with a one-line plain
// description for the non-obvious ones. Escape, the backdrop, a
// selection, and navigation all close it. Destinations the SPA has
// not landed yet open in the current studio, which still serves them.
export function Menu({
  practice,
  hidden,
  onClose,
}: {
  practice: boolean;
  /** Destinations a switched-off project use owns (issue #1780):
   * absent from the map, like everywhere else in the shell. */
  hidden?: ReadonlySet<string>;
  onClose: () => void;
}) {
  const pathname = useRouterState({ select: (s) => s.location.pathname });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Navigation closes the menu (a change of screen, not the mount).
  const firstPath = useRef(pathname);
  useEffect(() => {
    if (pathname !== firstPath.current) onClose();
  }, [pathname, onClose]);

  const row = (d: Destination) => {
    const here = d.appPath !== undefined && pathname === d.appPath;
    const cls = `relative flex min-h-[48px] flex-col justify-center gap-1 rounded-ctl px-3 py-2 no-underline ${
      here ? "bg-panel-2 text-brand" : "text-ink"
    }`;
    const marker = here && (
      <span
        className="absolute top-1/2 left-0 h-6 w-[3px] -translate-y-1/2 rounded bg-brand"
        aria-hidden="true"
      />
    );
    const body = (
      <>
        {marker}
        <span className="font-semibold">{d.word}</span>
        {d.desc && <span className="t-small text-ink-2">{d.desc}</span>}
      </>
    );
    return (
      <Link key={d.key} to={d.appPath} className={cls} aria-current={here ? "page" : undefined}>
        {body}
      </Link>
    );
  };

  return (
    <>
      <div
        className="fixed inset-0 z-[34] bg-black/45"
        aria-hidden="true"
        onClick={onClose}
      />
      <nav
        aria-label="All sections"
        className="fixed left-2 z-[35] flex max-w-[calc(100vw-16px)] min-w-[248px] flex-col gap-1 rounded-card border border-line bg-panel p-2 shadow-raised"
        style={{
          top: `calc(var(--header-h) + ${practice ? "var(--banner-h) + " : ""}8px)`,
          animation: "dd-view-in var(--dur-2) var(--ease-out)",
        }}
      >
        {ALL.filter((d) => !hidden?.has(d.key)).map(row)}
      </nav>
    </>
  );
}
