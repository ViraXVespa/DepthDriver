import { useCallback, useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, Outlet, useMatches, useRouter, useRouterState } from "@tanstack/react-router";
import { errorWords, fetchInfo, PinRequired } from "../api";
import { Header, type HeaderInfo } from "./Header";
import { rememberFeedbackFrom } from "./feedback-from";
import { Menu } from "./Menu";
import { NameSheet } from "./NameSheet";
import { seedMe } from "./me";
import { PinGate } from "./PinGate";
import { ToastHost } from "./toast";
import { PRIMARY, REST } from "./destinations";

// The app frame, composed once (design §5; SPA design §4 step 0): the
// practice banner, the header, the menu, the phone tab bar and the
// desktop rail — with zero surfaces behind it beyond the placeholder
// home. Surfaces land one at a time inside this frame; the frame does
// not change shape under them.
//
// Boot mirrors the old studio's: ask /info first. A 401 carrying
// pin_required means the gate owns the screen (no chrome at all); a
// failed read is a plain-words error screen, never silence.

function Bare({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto flex min-h-[100vh] max-w-[560px] items-center justify-center p-3">
      {children}
    </main>
  );
}

function TabIcon({ k }: { k: string }) {
  const common = {
    width: 20,
    height: 20,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": true,
  } as const;
  if (k === "home")
    return (
      <svg {...common}>
        <path d="M3 11.5 12 3l9 8.5" />
        <path d="M5.5 9.8V21h13V9.8" />
      </svg>
    );
  if (k === "build")
    return (
      <svg {...common} fill="currentColor" stroke="none">
        <g transform="rotate(45 12 12)">
          <rect x="10.6" y="8" width="2.8" height="13" rx="1.2" />
          <rect x="6.5" y="2.5" width="11" height="5" rx="1.5" />
        </g>
      </svg>
    );
  return (
    <svg {...common}>
      <path d="M8 21c-2.2-3.2 2.2-4.3 0-7.5S5.8 9.3 8 6" />
      <path d="M13 21c-2.2-3.2 2.2-4.3 0-7.5s-2.2-4.2 0-7.5" />
      <path d="M18 21c-2.2-3.2 2.2-4.3 0-7.5s-2.2-4.2 0-7.5" />
    </svg>
  );
}

export function AppShell() {
  const [menuOpen, setMenuOpen] = useState(false);
  const closeMenu = useCallback(() => setMenuOpen(false), []);
  const router = useRouter();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const search = useRouterState({ select: (s) => s.location.search }) as Record<string, string | undefined>;
  const matches = useMatches();
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchInfo, retry: false });

  // The reader's name rides /info; the name ask (shell/me.ts) keeps
  // its session state seeded from it, so the first record of a
  // session knows whether a name stands before it asks (issue #577).
  useEffect(() => {
    if (infoQuery.data) seedMe(infoQuery.data.me ?? null);
  }, [infoQuery.data]);

  // The place a feedback report is filed from rides with the reader
  // (shell/feedback-from.ts): every route that is not the report
  // surface itself is remembered as she moves, so arriving at the
  // surface keeps where she was.
  useEffect(() => {
    if (pathname === "/feedback") return;
    const params = (matches[matches.length - 1]?.params ?? {}) as Record<string, string | undefined>;
    // The picture screen is one route for every picture: its subject
    // and step ride the search, not the route params, so the carry
    // reads them from there — without them the report surface can
    // only name "the studio" for a report filed from a picture.
    const onPicture = pathname === "/picture";
    rememberFeedbackFrom({
      pathname,
      subjectId: params.subjectId ?? (onPicture ? search.subject ?? null : null),
      stepId: params.stepId ?? (onPicture ? search.step ?? null : null),
    });
  }, [pathname, matches, search]);

  if (infoQuery.error instanceof PinRequired) return <PinGate />;
  if (infoQuery.isPending) {
    return (
      <Bare>
        <p className="text-ink-2">Loading…</p>
      </Bare>
    );
  }
  if (infoQuery.isError || !infoQuery.data) {
    return (
      <Bare>
        <div className="rounded-card border border-line bg-[linear-gradient(180deg,var(--panel-top),var(--panel))] p-3 shadow-card">
          <h2 className="t-display my-2 mb-3">The studio could not be read</h2>
          <p className="text-ink-2">{errorWords(infoQuery.error)}</p>
          <button
            type="button"
            onClick={() => void infoQuery.refetch()}
            className="mt-3 min-h-[var(--tap)] cursor-pointer rounded-ctl border-0 bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-primary-foreground"
          >
            Try again
          </button>
        </div>
      </Bare>
    );
  }

  const info = infoQuery.data;
  // Use gating (issue #1780): a destination a switched-off project use
  // owns is absent from the map — the rail, the tab bar and the menu
  // all read the same filtered lists.
  const hiddenDestinations = new Set(info.hidden_destinations ?? []);
  const primary = PRIMARY.filter((d) => !hiddenDestinations.has(d.key));
  const rest = REST.filter((d) => !hiddenDestinations.has(d.key));
  const deepest = [...matches].reverse().find((m) => m.staticData?.title);
  const header: HeaderInfo = {
    title: deepest?.staticData?.title ?? "DepthDriver",
    eyebrow: deepest?.staticData?.eyebrow ?? info.game,
    back: deepest?.staticData?.backTo
      ? {
          label: deepest.staticData.backLabel ?? "Back",
          onBack: () => void router.navigate({ to: deepest.staticData?.backTo }),
        }
      : undefined,
  };
  const here = (appPath?: string) => appPath !== undefined && pathname === appPath;

  return (
    <ToastHost practice={info.simulated}>
      {/* The desktop rail (design §5.1/§8): brand, the primary loop,
          and the rest of the map at its foot. */}
      <nav
        aria-label="Sections"
        className="fixed top-0 bottom-0 left-0 z-[25] hidden w-[var(--rail-w)] flex-col gap-1 border-r border-line bg-bg p-[16px_12px] min-[1000px]:flex"
      >
        <div className="flex items-center gap-3 px-3 pt-1 pb-4 text-[17px] font-extrabold tracking-[-0.01em]">
          <span
            className="h-3.5 w-3.5 rounded bg-brand shadow-[0_0_10px_color-mix(in_srgb,var(--brand)_50%,transparent)]"
            aria-hidden="true"
          />
          DepthDriver
        </div>
        {primary.map((d) => (
          <Link
            key={d.key}
            to={d.appPath}
            className={`relative flex min-h-[var(--tap)] items-center rounded-ctl px-3 font-semibold no-underline ${
              here(d.appPath)
                ? "bg-panel text-brand shadow-[inset_3px_0_0_var(--brand)]"
                : "text-ink-2"
            }`}
            aria-current={here(d.appPath) ? "page" : undefined}
          >
            {d.word}
          </Link>
        ))}
        <div className="mt-auto flex flex-col gap-1 border-t border-line pt-3">
          {rest.map((d) => (
            <Link
              key={d.key}
              to={d.appPath}
              className={`flex min-h-[var(--tap)] items-center rounded-ctl px-3 font-medium no-underline ${
                here(d.appPath) ? "bg-panel text-brand" : "text-ink-2"
              }`}
              aria-current={here(d.appPath) ? "page" : undefined}
            >
              {d.word}
            </Link>
          ))}
        </div>
      </nav>

      {/* The banner slot exists only in practice mode, so its
          height token must follow the banner's existence: sticky
          offsets below (the Smoke top area, the review node's
          scroll margins) reserve var(--banner-h), and in a real
          studio that reservation is empty space the strip floats
          below — a see-through gap under the header (issue #1036).
          In practice the token keeps its theme value and the
          banner fills the slot exactly. */}
      <div
        className="min-[1000px]:pl-[var(--rail-w)]"
        style={info.simulated ? undefined : ({ "--banner-h": "0px" } as CSSProperties)}
      >
        <div className="sticky top-0 z-30">
          {info.simulated && (
            <div
              className="flex h-[var(--banner-h)] items-center justify-center gap-2 border-b border-[color-mix(in_srgb,var(--warn)_55%,transparent)] bg-[color-mix(in_srgb,var(--warn)_16%,var(--bg))] px-3 text-center text-[13px] font-semibold tracking-[0.02em]"
              role="note"
            >
              <span className="h-2 w-2 flex-none rounded-full bg-warn" aria-hidden="true" />
              Practice mode — nothing here is real.
            </div>
          )}
          <Header info={header} simulated={info.simulated} onMenu={() => setMenuOpen(true)} />
        </div>

        {menuOpen && (
          <Menu practice={info.simulated} hidden={hiddenDestinations} onClose={closeMenu} />
        )}

        <NameSheet />

        <main
          className="mx-auto max-w-[1180px] p-3 pb-[calc(var(--tabbar-h)+env(safe-area-inset-bottom)+12px)] min-[1000px]:p-6 min-[1000px]:pb-6"
        >
          <div
            key={pathname}
            style={{ animation: "dd-view-in var(--dur-2) var(--ease-out)" }}
          >
            <Outlet />
          </div>
        </main>

        {/* The phone tab bar: exactly the daily loop (design §5.1). */}
        <nav
          aria-label="Sections"
          className="fixed right-0 bottom-0 left-0 z-20 grid grid-cols-3 border-t border-line bg-bg pb-[env(safe-area-inset-bottom)] min-[1000px]:hidden"
          style={{ gridTemplateColumns: `repeat(${primary.length}, minmax(0, 1fr))` }}
        >
          {primary.map((d) => {
            const on = here(d.appPath);
            const cls = `relative flex h-[var(--tabbar-h)] flex-col items-center justify-center gap-1 font-semibold no-underline ${
              on ? "text-brand shadow-[inset_0_3px_0_var(--brand)]" : "text-ink-2"
            }`;
            const body = (
              <>
                <TabIcon k={d.key} />
                <span className="text-[13px]">{d.word}</span>
              </>
            );
            return (
              <Link
                key={d.key}
                to={d.appPath}
                className={cls}
                aria-current={on ? "page" : undefined}
              >
                {body}
              </Link>
            );
          })}
        </nav>
      </div>
    </ToastHost>
  );
}
