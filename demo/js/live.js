// Live page data. While a page is open, what it shows stays up to date on
// its own: the smoke watcher writes results from another process, marks and
// picks land from other windows, jobs finish — and the open page picks the
// changes up without anyone refreshing by hand.
//
// The mechanism is the one the studio already uses for job progress
// (jobs.js): plain polling. Each page that wants it returns a `refresh`
// from its view (app.js registers it here); on a slow beat the refresh
// re-fetches the page's own data and redraws, and `preserve` carries the
// reader's place across the redraw — open folds and the scroll stay put.
//
// A tick is skipped whenever updating could disturb the person: the tab
// is hidden, a sheet is open, the person touched the page in the last
// few seconds (tapped, typed, changed a field — the page counts as busy
// until it has been still a little while), any words on the page are
// half-typed (a field's text differs from what it started as, a flag box
// ticked but not saved), or a kept output is playing or being looked at
// in 3D. Skipping is always safe — the next tick is a few seconds
// away — and nothing is ever redrawn over unsaved words.

let current = null;   // {fn, every, last} for the page on screen
let inflight = false;
let started = false;
let lastTouch = 0;    // the last tap, keystroke or field change in the view

const IDLE_MS = 2500;

// A view opts in: refresh re-fetches and redraws the page's data;
// `seconds` is how often it wants that (default 5).
export function watch(fn, seconds) {
  current = { fn, every: (seconds || 5) * 1000, last: 0 };
}

// The route changed: the old page's refresh goes with it.
export function clear() { current = null; }

function sheetOpen() {
  const s = document.getElementById("sheet");
  return !!(s && !s.hidden);
}

// True while redrawing could disturb the person (see the header note).
function busy(root) {
  if (Date.now() - lastTouch < IDLE_MS) return true;
  for (const f of root.querySelectorAll("textarea, input")) {
    if (f.type === "checkbox" || f.type === "radio") { if (f.checked !== f.defaultChecked) return true; }
    else if (f.tagName === "TEXTAREA" || ["", "text", "number", "search"].includes(f.type)) {
      if (f.value !== f.defaultValue) return true;
    }
  }
  for (const m of root.querySelectorAll("audio, video")) if (!m.paused && !m.ended) return true;
  for (const d of root.querySelectorAll("details")) if (d.open && d.querySelector("canvas")) return true;
  return false;
}

export async function tick(force = false) {
  if (!current || inflight || document.hidden) return;
  const now = Date.now();
  if (!force && now - current.last < current.every) return;
  const view = document.getElementById("view");
  if (!view || sheetOpen() || busy(view)) return;
  const reg = current;
  reg.last = now;
  inflight = true;
  try { await reg.fn(); } catch (e) { console.error(e); }
  finally { inflight = false; }
  // The refresh may itself have been the thing that changed the page
  // (a route change clears the registration); never mind either way.
  if (current === reg) reg.last = Date.now();
}

export function start() {
  if (started) return;
  started = true;
  setInterval(() => tick(), 1000);
  // Coming back to the tab shows the data as it is now, not as it was.
  document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(true); });
  // Any touch in the view — a tap, a keystroke, a field change — marks
  // the page busy for a little while (see busy()).
  const note = (e) => { if (e.target.closest && e.target.closest("#view")) lastTouch = Date.now(); };
  for (const ev of ["pointerdown", "focusin", "input", "change"]) document.addEventListener(ev, note);
}

// ---- carrying the reader's place across a redraw --------------------------

// The stable name of the region an element lives in: the named group,
// case, row or section around it (an element can name its own region).
function scopeOf(el) {
  const s = el.closest("[data-group], [data-case], [data-key], [data-sec], [data-kind]");
  if (!s) return "";
  return s.dataset.group ?? s.dataset.case ?? s.dataset.key ?? s.dataset.sec ?? s.dataset.kind ?? "";
}

// A fold is known by where it lives (the case or row around it) and what
// its heading says; twins under the same heading count off in order.
function foldKey(el, counts) {
  const sum = el.querySelector(":scope > summary");
  const label = sum ? sum.textContent.trim() : "";
  const base = `${scopeOf(el)}|${label}`;
  const n = counts.get(base) || 0;
  counts.set(base, n + 1);
  return `${base}|${n}`;
}

function snapshotFolds(root) {
  const state = new Map();
  const counts = new Map();
  for (const d of root.querySelectorAll("details")) state.set(foldKey(d, counts), d.open);
  return state;
}

function restoreFolds(root, state) {
  const counts = new Map();
  for (const d of root.querySelectorAll("details")) {
    const k = foldKey(d, counts);
    if (state.has(k)) d.open = state.get(k);
  }
}

// Focus is part of the reader's place too: a redraw destroys the element
// that had it and the browser drops focus to the page body — the control
// the person was using must be the one focused afterwards, in its new
// copy. A control is known by its region, kind, class and label; twins
// count off in order.
const FOCUSABLE = "textarea, input, select, button, a[href], summary";

function focusKeyOf(el) {
  const label = (el.tagName === "BUTTON" || el.tagName === "A" || el.tagName === "SUMMARY")
    ? el.textContent.trim().slice(0, 40)
    : (el.getAttribute("placeholder") || "");
  return `${scopeOf(el)}|${el.tagName}|${el.className}|${label}`;
}

function snapshotFocus(root) {
  const ae = document.activeElement;
  if (!ae || !root.contains(ae) || !ae.matches(FOCUSABLE)) return null;
  const key = focusKeyOf(ae);
  const twins = [...root.querySelectorAll(FOCUSABLE)].filter((el) => focusKeyOf(el) === key);
  return { key, index: Math.max(0, twins.indexOf(ae)) };
}

function restoreFocus(root, snap) {
  if (!snap) return;
  const twins = [...root.querySelectorAll(FOCUSABLE)].filter((el) => focusKeyOf(el) === snap.key);
  const el = twins[Math.min(snap.index, twins.length - 1)];
  if (el && document.activeElement !== el) el.focus({ preventScroll: true });
}

// Run fn() (which redraws root's contents) with the reader's place kept:
// folds that were open stay open, folds that were shut stay shut, focus
// lands back on the same control, and the scroll does not move.
export async function preserve(root, fn) {
  const folds = snapshotFolds(root);
  const focus = snapshotFocus(root);
  const y = window.scrollY;
  await fn();
  restoreFolds(root, folds);
  restoreFocus(root, focus);
  if (Math.abs(window.scrollY - y) > 1) window.scrollTo(0, y);
}
