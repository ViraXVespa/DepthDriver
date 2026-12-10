// DepthDriver studio: hash router, header, tabs, job badge. Screens live in views_*.js.
import * as jobs from "./jobs.js";
import * as live from "./live.js";
import * as notify from "./notify.js";
import { get, post } from "./api.js";
import { app, loadInfo } from "./state.js";
import { closeSheet, errorBox, h } from "./ui.js";
import { attentionCount, catalogue, home, newSubject, scenarioDoor, typeList } from "./views_home.js";
import { coverage } from "./views_coverage.js";
import { buildPage } from "./views_build.js";
import { verify } from "./views_verify.js";
import { bench } from "./views_bench.js";
import { hardware } from "./views_hardware.js";
import { feedback, feedbackSheet } from "./views_feedback.js";
import { step, subject } from "./views_subject.js";
import { action, picture } from "./views_picture.js";
import { jobView, jobsView } from "./views_jobs.js";
import { actionLabel } from "./subject_ui.js";
import { jobStateKey, stateWord } from "./states.js";

const toSubject = ({ params }) => { location.replace(`#/s/${params[0]}`); return { title: "" }; };
const toHome = () => { location.replace("#/"); return { title: "" }; };

const ROUTES = [
  [/^\/$/, home],
  [/^\/start$/, catalogue],
  [/^\/type\/([\w-]+)$/, typeList],
  [/^\/new\/([\w-]+)$/, newSubject],
  [/^\/scenarios$/, scenarioDoor],
  [/^\/s\/([\w-]+)$/, subject],
  [/^\/s\/([\w-]+)\/pic$/, ({ params, query }) => picture({ params: [params[0], null], query })],
  [/^\/s\/([\w-]+)\/step\/([\w-]+)$/, step],
  [/^\/s\/([\w-]+)\/step\/([\w-]+)\/pic$/, picture],
  // Adjust is a sheet over the step page now (§7.6), not a screen: the old
  // address lands on the step with the sheet summoned, its errand kept.
  [/^\/s\/([\w-]+)\/step\/([\w-]+)\/adjust$/, ({ params, query }) => {
    const qs = new URLSearchParams({ adjust: "1" });
    if (query.then) qs.set("then", query.then);
    if (query.from) qs.set("from", query.from);
    location.replace(`#/s/${params[0]}/step/${params[1]}?${qs}`);
    return { title: "" };
  }],
  [/^\/s\/([\w-]+)\/step\/([\w-]+)\/do\/([\w-]+)$/, action],
  [/^\/s\/([\w-]+)\/(?:sec\/[\w-]+|prompts|ref|export|review|gen\/[\w-]+)$/, toSubject],
  [/^\/(?:still|preview)\/([\w-]+)$/, toSubject],
  [/^\/preview$/, toHome],
  [/^\/coverage$/, coverage],
  [/^\/build$/, buildPage],
  [/^\/verify$/, verify],
  // Smoke lives in the new studio now (#905): the old address redirects
  // to the SPA page instead of rendering the legacy view (#911). The
  // server path form (/smoke) redirects server-side; the hash form is
  // resolved here, the only place it is ever seen.
  [/^\/smoke$/, () => {
    location.replace("/app/smoke");
    return { title: "" };
  }],
  [/^\/bench$/, bench],
  [/^\/hardware$/, hardware],
  [/^\/feedback$/, feedback],
  [/^\/jobs$/, jobsView],
  [/^\/job\/([a-f0-9]+)$/, jobView],
];

const view = document.getElementById("view");
const title = document.getElementById("title");
const eyebrowEl = document.getElementById("eyebrow");
const back = document.getElementById("back");
let backTarget = "#/";
let renderSeq = 0;

async function render() {
  const seq = ++renderSeq;
  live.clear();
  closeSheet();
  closeMenu();
  if (app.beforeLeave) { const f = app.beforeLeave; app.beforeLeave = null; try { await f(); } catch (e) { /* the screen shows its own error */ } }
  if (app.cleanup) { const f = app.cleanup; app.cleanup = null; f(); }
  const raw = location.hash.slice(1) || "/";
  const [path, qs] = raw.split("?");
  const query = Object.fromEntries(new URLSearchParams(qs || ""));
  let out;
  for (const [re, fn] of ROUTES) {
    const m = path.match(re);
    if (m) {
      try { out = await fn({ params: m.slice(1).map(decodeURIComponent), query }); }
      catch (e) { console.error(e); out = { title: "Error", node: errorBox({ error: e.message || String(e) }) }; }
      break;
    }
  }
  if (!out) out = { title: "Not found", node: h("div", {}, errorBox({ error: "That page is not here any more." }), h("a", { class: "btn full", href: "#/" }, "Go home")) };
  if (seq !== renderSeq) return;
  // The header shows the game's name like a product name, not a folder name.
  const t = out.title || "DepthDriver";
  title.textContent = app.info && t === app.info.game ? t.replace(/^\w/, (c) => c.toUpperCase()) : t;
  // The eyebrow is the parent context (design §5.2): the game name on
  // section landings; inside a drill-down the view names its own parent
  // ("Sim Slime › Body") when it has one. On Home the title IS the game
  // name, so the eyebrow stays empty rather than repeating it.
  const gameName = app.info && app.info.game ? app.info.game.replace(/^\w/, (c) => c.toUpperCase()) : "";
  eyebrowEl.textContent = out.eyebrow || (t === gameName ? "" : gameName);
  eyebrowEl.hidden = !eyebrowEl.textContent;
  view.replaceChildren(out.node);
  // A screen that returns a refresh keeps its own data up to date while it
  // is open (live.js); the registration goes away with the next navigation.
  if (out.refresh) live.watch(out.refresh, out.refreshSeconds);
  view.classList.remove("enter"); void view.offsetWidth; view.classList.add("enter");
  backTarget = out.back || "#/";
  // Back exists only inside a section's drill-down (design §5.1): section
  // landings have no back button — the bar and the menu are how you leave.
  const drill = path.startsWith("/s/") || path.startsWith("/type/") || path.startsWith("/new/")
    || path === "/scenarios" || path === "/start" || path.startsWith("/job/");
  back.hidden = !drill;
  if (path === "/jobs") unacked.clear();
  if (path.startsWith("/job/")) unacked.delete(path.slice(5));
  for (const a of document.querySelectorAll(".tabs a, .rail a[data-tab]")) a.classList.toggle("on", a.dataset.tab === (out.tab || ""));
  markMenu(path, query, out.tab);
  window.scrollTo(0, 0);
}

back.onclick = () => { location.hash = backTarget; };

// The hamburger menu: the whole map in one panel (design §5.1) — the
// three primaries first, then every other destination, the current place
// marked. It closes on a tap away, on Escape, on choosing a destination,
// and on any navigation; render() marks the row for the page shown.
const menuEl = document.getElementById("menu");
const menuBack = document.getElementById("menu-back");
const menuBtn = document.getElementById("menu-btn");
function closeMenu() {
  if (menuEl.hidden) return;
  menuEl.hidden = true;
  menuBack.hidden = true;
  menuBtn.setAttribute("aria-expanded", "false");
}
menuBtn.onclick = () => {
  const open = menuEl.hidden;
  menuEl.hidden = !open;
  menuBack.hidden = !open;
  menuBtn.setAttribute("aria-expanded", String(open));
};
menuBack.onclick = closeMenu;
menuEl.addEventListener("click", (e) => { if (e.target.closest("a")) closeMenu(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
// The menu lists every destination and marks the current place — the
// primaries included (design §5.1). A drill-down keeps its section marked:
// a subject, step or picture belongs to Home; a job belongs to Jobs.
function markMenu(path, query, tab) {
  const key = path === "/build" && query.show === "setups" ? "setups"
    : path === "/verify" ? "verify"
    : path === "/coverage" ? "coverage"
    : path === "/bench" ? "bench"
    : path === "/hardware" ? "hardware"
    : path === "/feedback" ? "feedback"
    : path === "/jobs" || path.startsWith("/job/") ? "jobs"
    : tab || (path === "/" ? "home" : "");
  for (const a of document.querySelectorAll("#menu a, .rail a[data-menu]")) a.classList.toggle("on", a.dataset.menu === key);
}

// The header's server ticker: a dot and up to three words saying what the
// generation server is up to (design §5.2), read on a slow beat (the
// backend caches its own read, so the beat is cheap). Every state has an
// explicit form: a failed read renders Unknown with the age of the last
// good read — never silence, never stale words worn as fresh (design §3).
// In practice mode the ticker is absent: the banner owns that fact.
// The ticker is a popout expander (issue #581): tapping it opens the
// detail behind its words — what the server is doing, how much is
// waiting on it, when it was last read — and tapping again, tapping
// elsewhere, navigating, or Escape closes it. The words stay the
// ticker; the popout is the on-demand depth behind them.
const comfyEl = document.getElementById("comfy-ticker");
const comfyText = document.getElementById("comfy-text");
const comfyPop = document.getElementById("comfy-popout");
let comfyShown = "";
let lastGoodRead = 0;
let lastRead = null;
let lastReadAt = 0;
function ageWords(at) {
  const mins = Math.max(1, Math.round((Date.now() - at) / 60000));
  return mins < 60 ? `${mins} min ago` : `${Math.round(mins / 60)} h ago`;
}
function comfyWords(c) {
  // The design's vocabulary (§5.2), one form per state: the words are
  // the ticker — the dot only colours them. "Working" names what the
  // studio's own running job is doing whenever the read carries it
  // (the /comfy route adds it; the queue alone cannot name it).
  if (c.state === "down") return "Not connected";
  if (c.doing) return `Working · ${c.doing}`;
  if (c.state === "working") return "Working";
  if (c.waiting) return `${c.waiting} waiting`;
  return "Idle";
}
// How long ago a job-side timestamp (epoch seconds) sits, in the
// popout's words: "just now" inside the freshness window the Last
// read row uses, the age after that.
function sinceWords(sec) {
  if (!sec) return null;
  const at = sec * 1000;
  return Date.now() - at < 45000 ? "just now" : ageWords(at);
}

function comfyPopoutKids() {
  const rows = [];
  const row = (k, v) => rows.push(h("div", { class: "comfy-row" },
    h("span", { class: "muted" }, k), h("b", {}, v)));
  if (!lastRead) {
    row("Server", "Unknown");
    rows.push(h("p", { class: "small muted" }, "The server's state could not be read just now."));
  } else if (lastRead.state === "down") {
    row("Server", "Not connected");
    rows.push(h("p", { class: "small muted" },
      "The generation server is not answering on the PC that runs it."));
  } else {
    // Facts, not labels (issue #654): the popout used to restate
    // the ticker's own words back at the reader — "Server:
    // Working", "Doing now: Working" — more words, not more
    // information. Every row here is something the ticker's three
    // words cannot say: what the named work is and how long it
    // has been running, what is waiting behind it (on the server,
    // and in this studio's own job queue), and what ran last and
    // how it came out. A line that cannot carry a real fact does
    // not stand: there is no "Doing now" row at idle, and no
    // server row restating the ticker while the server answers.
    const c = lastRead;
    const mine = c.doing
      ? jobs.active().find((j) => actionLabel(j.cmd) === c.doing) : null;
    if (c.doing && !(mine && mine.status === "queued")) {
      const started = sinceWords(mine ? mine.created : c.doing_since);
      row("Doing now", started ? `${c.doing} · started ${started}` : c.doing);
    } else if (!c.doing && c.state === "working") {
      rows.push(h("p", { class: "small muted" },
        "The server is running a prompt this studio didn't start — " +
        "the smoke watcher, or ComfyUI used directly."));
    }
    const queued = jobs.active().filter((j) => j.status === "queued");
    const here = queued.length === 1
      ? ` · ${actionLabel(queued[0].cmd)} waiting to start here`
      : queued.length > 1 ? ` · ${queued.length} jobs waiting to start here` : "";
    row("Waiting", `${c.waiting || 0} prompt${c.waiting === 1 ? "" : "s"} in the server's queue${here}`);
    const last = jobs.all().find((j) => j.finished);
    if (last) {
      const when = sinceWords(last.finished);
      row("Last finished",
        `${actionLabel(last.cmd)} · ${stateWord(jobStateKey(last.status))}${when ? ` · ${when}` : ""}`);
    }
  }
  if (lastReadAt)
    row("Last read", Date.now() - lastReadAt < 45000 ? "Just now" : ageWords(lastReadAt));
  return rows;
}
function closeComfyPopout() {
  if (comfyPop.hidden) return;
  comfyPop.hidden = true;
  comfyEl.setAttribute("aria-expanded", "false");
}
function toggleComfyPopout() {
  if (!comfyPop.hidden) { closeComfyPopout(); return; }
  comfyPop.replaceChildren(...comfyPopoutKids());
  comfyPop.hidden = false;
  comfyEl.setAttribute("aria-expanded", "true");
}
comfyEl.addEventListener("click", (e) => { e.stopPropagation(); toggleComfyPopout(); });
document.addEventListener("click", (e) => {
  if (!comfyPop.hidden && !comfyPop.contains(e.target)) closeComfyPopout();
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeComfyPopout(); });
window.addEventListener("hashchange", closeComfyPopout);
async function comfyTick() {
  if (document.hidden) return;
  if (app.info && app.info.simulated) { comfyEl.hidden = true; closeComfyPopout(); return; }
  const res = await get("/comfy");
  if (!res.ok || !res.data.comfy) {
    const words = lastGoodRead ? `Unknown · ${ageWords(lastGoodRead)}` : "Unknown";
    if (words !== comfyShown) { comfyShown = words; comfyText.textContent = words; }
    comfyEl.dataset.state = "unknown";
    comfyEl.title = "The server's state could not be read just now — tap for detail";
    comfyEl.hidden = false;
    return;
  }
  lastGoodRead = Date.now();
  const c = res.data.comfy;
  if (c.state === "practice") { comfyEl.hidden = true; closeComfyPopout(); return; }
  lastRead = c;
  lastReadAt = Date.now();
  const words = comfyWords(c);
  if (words !== comfyShown) { comfyShown = words; comfyText.textContent = words; }
  comfyEl.dataset.state = c.state === "down" ? "down" : c.doing || c.state === "working" ? "working" : "idle";
  comfyEl.title = c.state === "down" ? "The generation server is not answering on the PC that runs it — tap for detail"
    : `The generation server: ${words.charAt(0).toLowerCase()}${words.slice(1)}${c.doing ? ` (${c.doing})` : ""} — tap for detail`;
  comfyEl.hidden = false;
  if (!comfyPop.hidden) comfyPop.replaceChildren(...comfyPopoutKids());
}

// Jobs that finished and have not been looked at yet. The indicator
// stays, wearing the warn dot, until she looks (design §5.2) — it
// replaces both the old vanishing pill and the red Home-tab count.
const unacked = new Set();
function badges() {
  const act = jobs.active();
  const pill = document.getElementById("jobs-pill");
  if (act.length) {
    pill.hidden = false;
    pill.className = "jobs-ind";
    const ring = h("span", { class: "ring", "aria-hidden": "true" });
    pill.title = act.length === 1 ? actionLabel(act[0].cmd) : `${act.length} jobs running`;
    pill.replaceChildren(ring,
      h("span", { class: "pill-pct" }, act.length === 1 ? `${Math.round(act[0].pct)}%` : `${act.length} running`),
      h("span", { class: "pill-count" }, `${act.length}`));
    pill.onclick = () => { location.hash = act.length === 1 ? `#/job/${act[0].id}` : "#/jobs"; };
  } else if (unacked.size) {
    pill.hidden = false;
    pill.className = "jobs-ind";
    // The design's finished form is the dot with the count — no words;
    // anything wider overflows the header's fixed inventory at 412px.
    pill.title = `${unacked.size} job${unacked.size === 1 ? "" : "s"} finished — tap to see them`;
    pill.replaceChildren(h("span", { class: "warn-dot", "aria-hidden": "true" }),
      h("span", {}, `${unacked.size}`));
    pill.onclick = () => { location.hash = "#/jobs"; };
  } else {
    pill.hidden = true;
  }
  // The Home count is the attention list's length — the same computation
  // Home renders (§7.1), never a second accounting of waiting pictures.
  attentionCount().then((n) => {
    const tp = document.getElementById("tab-pending");
    tp.hidden = !n; tp.textContent = n;
    const rp = document.getElementById("rail-pending");
    if (rp) { rp.hidden = !n; rp.textContent = n; }
  });
}

// The studio PIN (host file [studio].pin). Asked once per phone; the server keeps a cookie.
function pinBox() {
  const input = h("input", { type: "password", inputmode: "numeric", autocomplete: "current-password", placeholder: "PIN" });
  const err = h("div");
  const form = h("form", { class: "card" }, h("h2", {}, "Enter the studio PIN"),
    h("p", { class: "muted" }, "This studio asks for a PIN. It is in the host file on the PC that runs it."),
    h("label", { class: "field" }, h("span", {}, "PIN"), input), err, h("button", { class: "btn primary full", type: "submit" }, "Open the studio"));
  form.onsubmit = async (e) => {
    e.preventDefault();
    const r = await post("/login", { pin: input.value });
    if (r.ok) location.reload(); else err.replaceChildren(errorBox(r.data));
  };
  document.body.classList.add("gated");
  title.textContent = "DepthDriver";
  back.hidden = true;
  view.replaceChildren(form);
  setTimeout(() => input.focus(), 50);
}

let pinShown = false;
window.addEventListener("dd-pin", () => { if (!pinShown) { pinShown = true; pinBox(); } });

async function boot() {
  document.getElementById("feedback-btn").onclick = () => { feedbackSheet(); };
  const res = await loadInfo();
  if (res.status === 401 && res.data.pin_required) return;
  if (!res.ok) {
    comfyTick();
    setInterval(comfyTick, 5000);
    view.replaceChildren(errorBox(res.data, h("details", { class: "small" }, h("summary", {}, "Details"), h("p", { class: "mono" }, "dd studio"))));
    return;
  }
  document.getElementById("sim-banner").hidden = !app.info.simulated;
  document.body.classList.toggle("has-sim", !!app.info.simulated);
  await notify.setup();
  jobs.subscribe(async (job, finished) => {
    if (finished && job) unacked.add(job.id);
    badges();
    if (!finished || !job) return;
    if (job.subject && location.hash.startsWith(`#/s/${job.subject}`) && !location.hash.includes("/do/") && !location.hash.includes("/adjust")) await render();
  });
  window.addEventListener("hashchange", render);
  await render();
  await jobs.refresh();
  jobs.connectPush();
  badges();
  setInterval(badges, 3000);
  comfyTick();
  setInterval(comfyTick, 5000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) comfyTick(); });
  live.start();
}

boot();
