// Home, the placeholder (SPA design §4, step 0): the shell proves the
// whole chain — build, bundle, deploy, serving, fallback routing, PIN
// behaviour — on the lowest-risk content there is. Home itself is
// step 1, the first real surface; until it lands, the day's work is in
// the current studio, one tap away, unchanged.
import { Link } from "@tanstack/react-router";

export function Home() {
  return (
    <div className="rounded-card border border-line bg-[linear-gradient(180deg,var(--panel-top),var(--panel))] p-3 shadow-card">
      <p className="t-display my-1.5 mb-3">Home is still being built here.</p>
      <p className="text-ink-2">
        This is the new studio's frame — the header, the menu, the bar — with its first
        screen on the way. Everything you use day to day is in the current studio,
        exactly as it was.
      </p>
      <div className="mt-3 grid grid-cols-[repeat(auto-fit,minmax(96px,1fr))] gap-2">
        <a
          href="/#/build"
          className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] font-bold text-[#241a00] no-underline"
        >
          Open Build
        </a>
        <Link
          to="/smoke"
          className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl border border-line bg-panel-2 font-semibold text-ink no-underline"
        >
          Open Smoke
        </Link>
      </div>
    </div>
  );
}
