// Live page data. While a page is open, what it shows stays up to date on
// its own: the smoke watcher writes results from another process, marks and
// picks land from other windows, jobs finish — and the open page picks the
// changes up without anyone refreshing by hand.
//
// The mechanism is the one the studio already uses for job progress
// (jobs.js): plain polling. Each page that wants it returns a `refresh`
// from its view (app.js registers it here); on a slow beat the refresh
// re-fetches the page's own data and redraws, and `preserve` carries the
// reader's place across the redraw — open folds, the scroll, focus, and
// any half-typed words stay put.
//
// A tick is skipped whenever updating could disturb the person: the tab
// is hidden, a sheet is open, the person touched the page in the last
// few seconds (tapped, typed, changed a field — the page counts as busy
// until it has been still a little while), or a kept output is playing
// or being looked at in 3D. Half-typed words are NOT a reason to skip:
// preserve() snapshots every field the person has changed and writes it
// back into the redrawn page, in the same field, with the caret where
// it was — the update lands and the writing carries on through it.
// Skipping is always safe anyway — the next tick is a few seconds away.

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
// Half-typed words are not checked here on purpose: preserve() carries
// them across a redraw, so they never hold an update back.
function busy(root) {
  if (Date.now() - lastTouch < IDLE_MS) return true;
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

// ---- carrying half-typed words across a redraw ----------------------------
// A redraw rebuilds every element, so a field the person has changed —
// words typed but not saved, a box ticked but not sent — would come back
// holding the page's fresh value and eat what they wrote. Instead, every
// changed field is snapshotted before the redraw and written back into
// its new copy after it: the same field (known the way a focusable
// control is known — its region and its shape — or by the name its view
// gave it in data-field, which wins), the same words, the same caret,
// and focus staying in it if it had focus. A field the person has not
// touched is never written back: the redraw's fresh value is the right
// one for it. If the redraw removed the field altogether (the entry it
// belonged to is gone), there is nothing to write back into — that is
// the only way a draft can be lost, and the entry it was about went
// with it.

const FIELDS = "textarea, input";

function fieldKeyOf(el) {
  const named = el.getAttribute("data-field");
  const shape = named || `${el.tagName}|${el.className}|${el.getAttribute("placeholder") || el.getAttribute("name") || ""}`;
  return `${scopeOf(el)}|${shape}`;
}

// Changed means: words that differ from what the field started with, or
// a tick that differs from the tick it started with. (A field the view
// filled in itself — an editor opened on existing words — counts as
// changed: those words are the person's to lose, so they are carried.)
function fieldChanged(el) {
  if (el.type === "checkbox" || el.type === "radio") return el.checked !== el.defaultChecked;
  if (el.tagName === "TEXTAREA" || ["", "text", "number", "search"].includes(el.type)) {
    return el.value !== el.defaultValue;
  }
  return false;
}

function snapshotFields(root) {
  const snaps = [];
  const counts = new Map();
  for (const el of root.querySelectorAll(FIELDS)) {
    const key = fieldKeyOf(el);
    const index = counts.get(key) || 0;
    counts.set(key, index + 1);
    if (!fieldChanged(el)) continue;
    const snap = { key, index, active: document.activeElement === el, top: el.scrollTop || 0 };
    if (el.type === "checkbox" || el.type === "radio") snap.checked = el.checked;
    else {
      snap.value = el.value;
      try { snap.caret = [el.selectionStart, el.selectionEnd]; } catch (e) { snap.caret = null; }
    }
    snaps.push(snap);
  }
  return snaps;
}

function restoreFields(root, snaps) {
  if (!snaps.length) return;
  const byKey = new Map();
  for (const el of root.querySelectorAll(FIELDS)) {
    const key = fieldKeyOf(el);
    if (!byKey.has(key)) byKey.set(key, []);
    byKey.get(key).push(el);
  }
  for (const snap of snaps) {
    const twins = byKey.get(snap.key) || [];
    const el = twins[Math.min(snap.index, twins.length - 1)];
    if (!el) continue;
    if ("checked" in snap) { if (el.checked !== snap.checked) el.checked = snap.checked; }
    else if (el.value !== snap.value) el.value = snap.value;
    if (snap.top) el.scrollTop = snap.top;
    if (snap.active) {
      if (document.activeElement !== el) el.focus({ preventScroll: true });
      if (snap.caret && el.setSelectionRange) {
        try { el.setSelectionRange(snap.caret[0], snap.caret[1]); } catch (e) { /* some fields keep no caret */ }
      }
    }
  }
}

// Run fn() (which redraws root's contents) with the reader's place kept:
// folds that were open stay open, folds that were shut stay shut, focus
// lands back on the same control, half-typed words land back in the
// field they were typed in, and the scroll does not move.
export async function preserve(root, fn) {
  const folds = snapshotFolds(root);
  const focus = snapshotFocus(root);
  const fields = snapshotFields(root);
  const y = window.scrollY;
  await fn();
  restoreFolds(root, folds);
  restoreFields(root, fields);
  restoreFocus(root, focus);
  if (Math.abs(window.scrollY - y) > 1) window.scrollTo(0, y);
}
