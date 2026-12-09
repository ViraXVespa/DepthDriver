// Job tracking. Jobs run on the PC; the page watches them — pushed over the
// live websocket when the serving shell offers one (slice 3, #755), polled
// otherwise and whenever the socket is down. Started job ids are kept in localStorage,
// and the server registry lists every job, so a reload or a new tab picks running jobs up again.
import { get, post } from "./api.js";
import { tick as liveTick } from "./live.js";
import { choose, h, showError, toast } from "./ui.js";
import { jobStateKey, stateWord } from "./states.js";
import { app } from "./state.js";

const label = (cmd) => ((app.info && app.info.action_labels) || {})[cmd] || cmd;
import * as notify from "./notify.js";

const KEY = "dd-studio-jobs";
const ACTIVE = new Set(["queued", "running"]);
const jobs = new Map();   // id -> job view (events merged)
const polling = new Set();
const listeners = new Set();

export const isActive = (job) => job && ACTIVE.has(job.status);
export const all = () => [...jobs.values()].sort((a, b) => b.created - a.created);
export const active = () => all().filter(isActive);
export const byId = (id) => jobs.get(id);

function tracked() { try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch (e) { return []; } }
function track(id) {
  const ids = tracked().filter((x) => x !== id);
  ids.unshift(id);
  try { localStorage.setItem(KEY, JSON.stringify(ids.slice(0, 50))); } catch (e) { /* private mode */ }
}

// Started from this phone or tab (only these get the "Did that work?" sheet).
export const mine = (id) => tracked().includes(id);

export function subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); }
function emit(job, finished) { for (const fn of listeners) fn(job, finished); }

function merge(view) {
  const old = jobs.get(view.id);
  const events = old && old.events ? old.events.slice() : [];
  for (const e of view.events || []) if (!events.length || e.seq > events[events.length - 1].seq) events.push(e);
  const job = { ...(old || {}), ...view, events };
  jobs.set(job.id, job);
  return job;
}

// One list row absorbed, from a poll read or a push message alike: the
// merge, the finished transition, and the per-job watch (poll loop, or
// the socket while it is live) are the same either way.
function absorbRow(row) {
  const old = jobs.get(row.id);
  const job = merge({ ...row, events: [] });
  if (old && isActive(old) && !isActive(job)) finished(job);
  if (isActive(job)) maybePoll(job.id);
  return job;
}

// One job view absorbed, likewise: poll answers and pushed views merge
// identically — a pushed view is the polling view, sliced by `since`.
function absorbView(view) {
  const old = jobs.get(view.id);
  const job = merge(view);
  emit(job, false);
  if (old && isActive(old) && !isActive(job)) finished(job);
  return job;
}

export async function refresh() {
  const res = await get("/jobs");
  if (!res.ok) return;
  for (const row of res.data.jobs || []) absorbRow(row);
  for (const id of tracked()) if (!jobs.has(id)) await load(id);
  emit(null, false);
}

export async function load(id) {
  const old = jobs.get(id);
  const res = await get(`/jobs/${id}?since=${old && old.events && old.events.length ? old.events[old.events.length - 1].seq : 0}`);
  if (!res.ok) return null;
  const job = merge(res.data);
  if (isActive(job)) maybePoll(id);
  return job;
}

function finished(job) {
  // The toast's words are the canonical state words (design §5.3), and a
  // job that did not pass speaks in the Failed voice: it stays until it
  // is dismissed or the screen changes.
  const failed = ["failed", "error", "lost"].includes(job.status);
  toast(`${label(job.cmd)}: ${stateWord(jobStateKey(job.status))}`, 3500, failed ? "failed" : "done");
  notify.jobFinished(job, `/#/job/${job.id}`);
  emit(job, true);
}

function maybePoll(id) { if (!pushLive) poll(id); }

async function poll(id) {
  if (polling.has(id) || pushLive) return;
  polling.add(id);
  try {
    for (;;) {
      const before = jobs.get(id);
      const since = before && before.events && before.events.length ? before.events[before.events.length - 1].seq : 0;
      const res = await get(`/jobs/${id}?since=${since}`);
      if (res.ok) {
        const job = absorbView(res.data);
        if (!isActive(job)) break;
      } else if (res.status === 404) break;
      await new Promise((r) => setTimeout(r, document.hidden ? 2500 : 900));
      if (pushLive) break;   // the socket took over while this loop slept
    }
  } finally { polling.delete(id); }
}

// Start an action. Handles the potentially-dirty prompt, a busy model slot and missing wiring.
export async function start(cmd, subject, args, opts = {}) {
  const send = (ack) => post("/jobs", { cmd, subject, step: opts.step, args, ack_soft: ack });
  let res = await send(!!opts.ackSoft);
  if (res.status === 409 && res.data.gate === "steps" && subject) {
    const goTo = await choose("Not yet", res.data.error, [{ label: "Go there", value: true, cls: "primary" }]);
    if (goTo) location.hash = `#/s/${subject}/step/${res.data.blocked_by}`;
    return null;
  }
  if (res.status === 409 && res.data.gate === "approvals") {
    await choose("Needs your OK first", res.data.error, [{ label: "OK", value: true, cls: "primary" }]);
    return null;
  }
  if (res.status === 409 && res.data.soft) {
    const list = h("ul", {}, res.data.soft.map((f) => h("li", {}, `${f.source.replace(/[-_]+/g, " ")} changed`)));
    const ok = await choose("Might need a look", h("div", {}, h("p", { class: "muted" }, "Something this depends on changed since it was last made. Doing this clears the note."), list),
      [{ label: "Do it anyway", value: true, cls: "primary" }]);
    if (!ok) return null;
    res = await send(true);
  }
  if (!res.ok) { showError(res); return null; }
  if (res.data.soft_note) toast("Cleared the might-need-a-look note.", 3500);
  track(res.data.id);
  const job = merge({ ...res.data, events: [] });
  emit(job, false);
  maybePoll(job.id);
  return job;
}

// ---- live push (slice 3, #755) ---------------------------------------------
// The FastAPI shell offers a websocket at /api/studio/live: a snapshot on
// connect, then only what changed — the jobs list, per-job views sliced by
// `since` exactly as the poll loop slices them, and the smoke watcher's
// state. While the socket is live the poll loops stand down (maybePoll);
// the moment it drops they resume and a reconnect is tried on a slow beat.
// The socket is only attempted where info's live_push offers it — the
// stdlib shell and the static demo never offer it, and there polling is
// simply the way of things, unchanged. A watcher push carries no page data of
// its own: it nudges the open page's own refresh (live.js), which re-reads
// the page's payload — the Smoke page's watcher line included — exactly
// as its slow beat would, just now instead of in a few seconds.

let socket = null;
let pushLive = false;
let reconnectTimer = null;
let lastWatcher = undefined;

export const pushActive = () => pushLive;

function applyWatcher(watcher) {
  const key = JSON.stringify(watcher ?? null);
  if (key === lastWatcher) return;
  lastWatcher = key;
  liveTick(true);
}

export function connectPush() {
  if (socket || typeof WebSocket === "undefined") return;
  // Only where the shell offers the channel: info's live_push is the
  // FastAPI shell's word for it. Asking a shell that has none (the stdlib
  // rollback, the static demo) would fail the handshake noisily in the
  // console on every page — and there polling is the way of things anyway.
  if (!app.info || !app.info.live_push) return;
  let url;
  try {
    url = new URL("/api/studio/live", location.href);
  } catch (e) { return; }
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  socket = new WebSocket(url.href);
  socket.onopen = () => { pushLive = true; };
  socket.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch (e) { return; }
    if (msg.type === "snapshot") {
      for (const row of msg.jobs || []) absorbRow(row);
      lastWatcher = JSON.stringify(msg.watcher ?? null);
      emit(null, false);
    } else if (msg.type === "jobs") {
      for (const row of msg.jobs || []) absorbRow(row);
      emit(null, false);
    } else if (msg.type === "job") {
      absorbView(msg.job);
    } else if (msg.type === "watcher") {
      applyWatcher(msg.watcher);
    }
  };
  socket.onclose = () => {
    pushLive = false;
    socket = null;
    for (const job of active()) poll(job.id);
    if (!reconnectTimer) {
      reconnectTimer = setTimeout(() => { reconnectTimer = null; connectPush(); }, 5000);
    }
  };
  socket.onerror = () => { try { socket.close(); } catch (e) { /* already gone */ } };
}

export async function cancel(id) {
  const res = await post(`/jobs/${id}/cancel`);
  if (!res.ok) { showError(res); return false; }
  merge({ ...res.data, events: [] });
  toast("Cancel requested");
  return true;
}
