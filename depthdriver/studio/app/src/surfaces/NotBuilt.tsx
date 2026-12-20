import { Link } from "@tanstack/react-router";

// An address inside the app that no landed surface owns yet. The
// serving shell's fallback hands every unknown /app address to the
// app; the app answers in plain words and points at where the work
// actually lives today.
export function NotBuilt() {
  return (
    <div className="rounded-card border border-line bg-[linear-gradient(180deg,var(--panel-top),var(--panel))] p-3 shadow-card">
      <p className="t-display my-1.5 mb-3">That part of the new studio isn't built yet.</p>
      <p className="text-ink-2">
        The new studio lands one surface at a time. This one is still served by the
        current studio.
      </p>
      <div className="mt-3 grid grid-cols-[repeat(auto-fit,minmax(96px,1fr))] gap-2">
        <Link
          to="/"
          className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] font-bold text-primary-foreground no-underline"
        >
          Back to Home
        </Link>
        <a
          href="/"
          className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl border border-line bg-panel-2 font-semibold text-ink no-underline"
        >
          Open the current studio
        </a>
      </div>
    </div>
  );
}
