# The studio app (SPA)

The studio's new front end (issue #714), landing surface by surface
behind the FastAPI shell while the old pages in `../web/` keep serving
theirs. Step 0 (#757) is the shell: the app frame, the router, the
Ember Forge theme, a placeholder home.

## The rules that keep this working

- **Node runs on the build machine (the VM) only — never on the
  laptop.** The laptop's deploy pull carries the finished bundle like
  any other file; nothing in the deploy chain changes.
- **The finished `dist/` is committed beside the source.** Build with
  `python tools/build_app.py` from the repo root (it runs
  `npm ci` when needed, then `npm run build`: type-check + Vite) and
  commit `dist/` with your source change, in the same PR. Committed
  stays the decision (issue #1209): the laptop deploy pull and the
  wheel both carry the bundle, and the laptop never runs Node, so
  there is no build step at deploy time to fall back on.
- **Never edit `dist/` by hand — and never merge it as text.** The
  PR checks rebuild from source and fail when the committed bundle
  differs (`tools/build_app.py --check`). The build is
  byte-deterministic — if the check fails, the bundle is stale;
  rebuild and commit. `dist/` is a generated file under the repo's
  merge-driver regime (`.gitattributes`, like the Pages demo): a
  merge that touches it stops instead of text-merging two bundles,
  and `python tools/resolve_generated.py` finishes the merge by
  rebuilding the bundle from the merged sources. Parallel SPA PRs
  therefore no longer collide on the bundle itself — only a real
  source conflict needs a person's hand.
- **One component system:** Tailwind v4 themed by the Ember Forge
  tokens in `src/theme.css` (hex values live only there), with
  shadcn/ui components copied into `src/` as surfaces need them —
  never a second theming system alongside.
- **The old tree is untouched** until a surface's replacement lands;
  the shell serves both, and `src/shell/destinations.ts` is the map
  of which destination lives where.

## Layout

- `src/theme.css` — the Ember Forge token table + the Tailwind v4
  theme mapping (shadcn's semantic variables pointed at the tokens).
- `src/shell/` — the app frame, composed once: header (jobs
  indicator, server ticker, bug button), menu, tab bar / rail,
  practice banner, PIN gate, toasts.
- `src/surfaces/` — one file per landed surface, in the design's
  landing order (Home is step 1).
- `src/router.tsx` — the route tree; a route names its header title
  (and parent, for drill-downs) as static data where it is declared.
- `src/api.ts` — the studio API contract, read through TanStack
  Query; a 401 carrying `pin_required` throws `PinRequired`, and the
  shell answers with the gate.
