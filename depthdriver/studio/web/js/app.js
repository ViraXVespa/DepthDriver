// DepthDriver studio: hash router, header, tabs, job badge. Screens live in views_*.js.
import * as jobs from "./jobs.js";
import * as live from "./live.js";
import * as notify from "./notify.js";
import { get, post } from "./api.js";
import { app, loadInfo } from "./state.js";
import { closeSheet, errorBox, h } from "./ui.js";
import { buildPage, coverage, home, newSubject, scenarioDoor, typeList } from "./views_home.js";
import { verify } from "./views_verify.js";
import { smoke } from "./views_smoke.js";
import { bench } from "./views_bench.js";
import { feedback, feedbackSheet } from "./views_feedback.js";
import { step, subject } from "./views_subject.js";
import { action, adjust, picture } from "./views_picture.js";
import { jobView, jobsView } from "./views_media.js";
import { actionLabel } from "./subject_ui.js";
import { askSheet } from "./marks.js";

const toSubject = ({ params }) => { location.replace(`#/s/${params[0]}`); return { title: "" }; };
const toHome = () => { location.replace("#/"); return { title: "" }; };

const ROUTES = [
  [/^\/$/, home],
  [/^\/type\/([\w-]+)$/, typeList],
  [/^\/new\/([\w-]+)$/, newSubject],
  [/^\/scenarios$/, scenarioDoor],
  [/^\/s\/([\w-]+)$/, subject],
  [/^\/s\/([\w-]+)\/pic$/, ({ params, query }) => picture({ params: [params[0], null], query })],
  [/^\/s\/([\w-]+)\/step\/([\w-]+)$/, step],
  [/^\/s\/([\w-]+)\/step\/([\w-]+)\/pic$/, picture],
  [/^\/s\/([\w-]+)\/step\/([\w-]+)\/adjust$/, adjust],
  [/^\/s\/([\w-]+)\/step\/([\w-]+)\/do\/([\w-]+)$/, action],
  [/^\/s\/([\w-]+)\/(?:sec\/[\w-]+|prompts|ref|export|review|gen\/[\w-]+)$/, toSubject],
  [/^\/(?:still|preview)\/([\w-]+)$/, toSubject],
  [/^\/preview$/, toHome],
  [/^\/coverage$/, coverage],
  [/^\/build$/, buildPage],
  [/^\/verify$/, verify],
  [/^\/smoke$/, smoke],
  [/^\/bench$/, bench],
  [/^\/feedback$/, feedback],
  [/^\/jobs$/, jobsView],
  [/^\/job\/([a-f0-9]+)$/, jobView],
];

const view = document.getElementById("view");
const title = document.getElementById("title");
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
  // Two registers: setup screens (Build, Coverage, Verify, Smoke) wear the calm
  // console tint; everything else is a making screen.
  view.dataset.register = ["build", "coverage", "verify", "smoke", "bench"].includes(out.tab) ? "console" : "making";
  view.replaceChildren(out.node);
  // A screen that returns a refresh keeps its own data up to date while it
  // is open (live.js); the registration goes away with the next navigation.
  if (out.refresh) live.watch(out.refresh, out.refreshSeconds);
  view.classList.remove("enter"); void view.offsetWidth; view.classList.add("enter");
  backTarget = out.back || "#/";
  back.hidden = path === "/";
  for (const a of document.querySelectorAll(".tabs a, .rail a")) a.classList.toggle("on", a.dataset.tab === (out.tab || ""));
  markMenu(path, query);
  window.scrollTo(0, 0);
}

back.onclick = () => { location.hash = backTarget; };

// The hamburger menu: the sections that are not in the bottom bar (the
// bar keeps the primary loop — Home, Build, Smoke). It closes on a tap
// away, on Escape, on choosing a destination, and on any navigation;
// render() marks the row for the page being shown.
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
function markMenu(path, query) {
  const key = path === "/verify" ? "verify"
    : path === "/coverage" ? "coverage"
    : path === "/bench" ? "bench"
    : path === "/feedback" ? "feedback"
    : path === "/jobs" || path.startsWith("/job/") ? "jobs"
    : path === "/build" && query.show === "setups" ? "setups"
    : "";
  for (const a of menuEl.querySelectorAll("a")) a.classList.toggle("on", a.dataset.menu === key);
}

// The header's ComfyUI ticker: what the generation server is up to, read
// from the backend on a slow beat (the backend caches its own read of the
// server's queue, so the beat is cheap). The words only change when the
// state changes, so the header never jitters; a failed read keeps the
// last words and the next beat tries again, so nothing stale sits there
// pretending — the state flips to "not connected" as soon as a read
// actually lands and says so.
const comfyEl = document.getElementById("comfy-ticker");
const comfyText = document.getElementById("comfy-text");
let comfyShown = "";
function comfyWords(c) {
  if (c.state === "practice") return "Practice mode";
  if (c.state === "down") return "ComfyUI not connected";
  const waiting = c.waiting ? ` · ${c.waiting} waiting` : "";
  if (c.doing) return c.doing + waiting;
  return (c.state === "working" ? "ComfyUI working" : "ComfyUI idle") + waiting;
}
async function comfyTick() {
  if (document.hidden) return;
  const res = await get("/comfy");
  if (!res.ok || !res.data.comfy) return;
  const c = res.data.comfy;
  const words = comfyWords(c);
  if (words !== comfyShown) { comfyShown = words; comfyText.textContent = words; }
  comfyEl.dataset.state = c.state;
  comfyEl.title = c.state === "practice" ? "Practice mode: made-up results; nothing reaches the real server"
    : c.state === "down" ? "ComfyUI is not answering on the PC that runs it"
    : `The generation server: ${words.charAt(0).toLowerCase()}${words.slice(1)}`;
  comfyEl.hidden = false;
}

// After a run this phone started: "Did that work?" (the job page shows the same question in place).
const asked = new Set();
async function maybeAsk(job) {
  if (!job.ask || asked.has(job.id) || !jobs.mine(job.id) || location.hash === `#/job/${job.id}`) return;
  if (!document.getElementById("sheet").hidden) return;
  asked.add(job.id);
  const where = job.step ? (((app.info.steps[(app.subjects || []).find((s) => s.id === job.subject)?.type] || []).find((x) => x.id === job.step) || {}).label || "") : "";
  const answered = await askSheet(job, `${actionLabel(job.cmd)}${where ? " on " + where : ""} finished.`);
  if (answered && location.hash.startsWith("#/s/")) render();
}

function badges() {
  const act = jobs.active();
  const pill = document.getElementById("jobs-pill");
  pill.hidden = !act.length;
  pill.className = "pill spin";
  pill.textContent = act.length === 1 ? `${actionLabel(act[0].cmd).split(" ").slice(0, 3).join(" ")} ${Math.round(act[0].pct)}%` : `${act.length} running`;
  pill.onclick = () => { location.hash = act.length === 1 ? `#/job/${act[0].id}` : "#/jobs"; };
  const tp = document.getElementById("tab-pending");
  const pending = (app.subjects || []).reduce((n, s) => n + (s.pending || 0), 0);
  tp.hidden = !pending; tp.textContent = pending;
  const rp = document.getElementById("rail-pending");
  if (rp) { rp.hidden = !pending; rp.textContent = pending; }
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
  if (!res.ok) { view.replaceChildren(errorBox(res.data, h("details", { class: "small" }, h("summary", {}, "Details"), h("p", { class: "mono" }, "dd studio")))); return; }
  document.getElementById("sim-banner").hidden = !app.info.simulated;
  document.body.classList.toggle("has-sim", !!app.info.simulated);
  await notify.setup();
  jobs.subscribe(async (job, finished) => {
    badges();
    if (!finished || !job) return;
    if (job.subject && location.hash.startsWith(`#/s/${job.subject}`) && !location.hash.includes("/do/") && !location.hash.includes("/adjust")) await render();
    maybeAsk(job);
  });
  window.addEventListener("hashchange", render);
  await render();
  await jobs.refresh();
  badges();
  setInterval(badges, 3000);
  comfyTick();
  setInterval(comfyTick, 5000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) comfyTick(); });
  live.start();
}

boot();
