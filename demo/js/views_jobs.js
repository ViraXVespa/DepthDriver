// Jobs: "what is the machine doing for me?" (rebuild design §7.13).
// A menu destination; the menu's Jobs row stays marked while here, and
// a job's own screen lights no bar item — its eyebrow names its parent
// (the step it came from, or "Jobs").
//
// The job screen hands its pictures into the judging queue (§7.5),
// labelled with how many still wait, and when none are left unjudged
// says "Done" — once. "Did that work?" is asked once, here, after the
// last picture of the run is judged (at once for a run that made no
// pictures): the machinery-feedback question is collected where it
// doesn't compete with the task (failings A, rule 21). Its answers feed
// the same mark the Build list reads. Nothing asks it anywhere else —
// the header's finished-jobs indicator is the signal on other screens.
import { fileUrl } from "./api.js";
import * as jobs from "./jobs.js";
import * as notify from "./notify.js";
import { app, command, go, loadSubjects } from "./state.js";
import { errorBox, h, when } from "./ui.js";
import { answerLine, askCard } from "./marks.js";
import { actionLabel, details, human, subjectName, techRows, thumb } from "./subject_ui.js";
import { badge, jobStateKey } from "./states.js";

function jobRow(j) {
  return h("a", { class: "item", href: `#/job/${j.id}` },
    h("div", { class: "grow" }, h("b", {}, actionLabel(j.cmd)),
      h("small", {}, [j.subject ? subjectName(j.subject) : null, when(j.created),
                      jobs.isActive(j) && j.stage ? j.stage : null].filter(Boolean).join(" · "))),
    jobs.isActive(j) ? h("span", { class: "small" }, `${Math.round(j.pct)}%`) : null,
    badge(jobStateKey(j.status)));
}

export async function jobsView() {
  if (!app.subjects) await loadSubjects();
  await jobs.refresh();
  const s = notify.support();
  const status = h("span", { class: "small muted" },
    s.usable ? (s.permission === "granted" ? "Alerts are on." : "Alerts are off.")
             : "This page cannot show alerts; the tab title flashes when work finishes.");
  const list = h("div", { class: "list" });
  const draw = () => {
    const rows = jobs.all();
    list.replaceChildren(...(rows.length ? rows.map(jobRow) : [h("p", { class: "muted" }, "Nothing has run yet.")]));
  };
  draw();
  app.cleanup = jobs.subscribe(() => draw());
  // The alerts control is one quiet line under the list — it is not
  // the page's subject, so it does not stand in front of the jobs.
  const node = h("div", {}, list,
    h("div", { class: "row", style: { marginTop: "14px" } },
      h("span", { class: "small" }, "Tell me when work finishes —"), status,
      s.usable && s.permission !== "granted"
        ? h("button", { class: "btn small-btn", onclick: async () => { status.textContent = await notify.enable(); } }, "Turn on alerts")
        : null));
  return { title: "Jobs", node };
}

// A sound the job made: playable right here, where the run lands, with
// the way through to its review screen. (A picture thumbnail of an
// audio file would just be a broken image.)
function soundResult(a, sid, step) {
  const where = step ? `#/s/${sid}/step/${step}/pic?path=${encodeURIComponent(a.path)}` : `#/s/${sid}/pic?path=${encodeURIComponent(a.path)}`;
  return h("div", { class: "sound-row" },
    h("audio", { controls: true, src: fileUrl(a.path, a.mtime), style: { width: "100%" } }),
    h("a", { class: "btn full", href: where, style: { marginTop: "6px" } }, "Open to approve or reject"));
}

// A film the job made (a preview run): playable right here, like a
// sound — a thumbnail of a video file would just be a broken image.
function videoResult(a, sid, step) {
  const where = step ? `#/s/${sid}/step/${step}/pic?path=${encodeURIComponent(a.path)}` : `#/s/${sid}/pic?path=${encodeURIComponent(a.path)}`;
  return h("div", { class: "sound-row" },
    h("video", { controls: true, src: fileUrl(a.path, a.mtime), style: { width: "100%" } }),
    h("a", { class: "btn full", href: where, style: { marginTop: "6px" } }, "Open the film"));
}

const kindOf = (p) => /\.glb$/i.test(p) ? "mesh" : /\.(wav|flac|ogg|mp3)$/i.test(p) ? "sound" : /\.(mp4|webm|mov)$/i.test(p) ? "video" : "still";

// The run's results, handed over (§7.13): the pictures stand as
// thumbnails into the judging queue, labelled with the count still
// waiting; when every picture carries a verdict the handover says
// "Done" — once, here, and nowhere else on the screen.
function resultView(j) {
  const r = j.result || {};
  const sid = j.subject;
  const added = (r.added || []).map((a) => ({ ...a, kind: kindOf(a.path), mtime: 0 }));
  const sounds = added.filter((a) => a.kind === "sound");
  const videos = added.filter((a) => a.kind === "video");
  const meshes = added.filter((a) => a.kind === "mesh");
  const failed = (r.checks || []).filter((c) => c.pass === false || c.ok === false);
  // The job's pictures with their judgement states (#518): the stills
  // the payload names are the run's pictures; a mesh the run made joins
  // them as a thumbnail of its own kind.
  const pics = (j.pictures || []).map((p) => ({ ...p, kind: "still" }));
  const unjudged = pics.filter((p) => p.state === "pending").length;
  const thumbs = [...pics, ...meshes.map((a) => ({ ...a, state: "pending" }))];
  return h("div", { class: "card reveal-in" },
    h("b", {}, j.status === "done" ? "Finished" : "It did not pass"),
    r.adjusted ? h("p", { class: "small muted" }, "Used your adjusted settings.") : null,
    failed.length ? h("ul", { class: "small" }, failed.map((c) => h("li", {}, c.note || c.why || c.text || c.check || "a check"))) : null,
    pics.length && sid
      ? h("p", { class: "small" }, unjudged
          ? `${unjudged} of ${pics.length} picture${pics.length === 1 ? "" : "s"} waiting for your verdict — tap one to judge it.`
          : "Done — every picture from this run has your verdict.")
      : null,
    thumbs.length && sid ? h("div", { class: "thumbs reveal" }, thumbs.map((a) => thumb(a, sid, j.step))) : null,
    ...sounds.map((a) => soundResult(a, sid, j.step)),
    ...videos.map((a) => videoResult(a, sid, j.step)));
}

// Cancel is danger-quiet (§7.13): text in the failure colour, no fill,
// until a first tap arms it to a filled confirm.
function cancelButton(j) {
  const btn = h("button", { class: "btn danger-quiet full", style: { marginTop: "8px" } }, "Cancel");
  btn.onclick = () => {
    if (btn.dataset.armed) { jobs.cancel(j.id); return; }
    btn.dataset.armed = "1";
    btn.textContent = "Tap again to cancel";
    setTimeout(() => { if (btn.isConnected) { delete btn.dataset.armed; btn.textContent = "Cancel"; } }, 3000);
  };
  return btn;
}

function parentName(j) {
  if (j.subject && j.step) {
    const type = ((app.subjects || []).find((s) => s.id === j.subject) || {}).type;
    const step = (((app.info || {}).steps || {})[type] || []).find((x) => x.id === j.step);
    return `${subjectName(j.subject)} › ${step ? step.label : human(j.step)}`;
  }
  return "Jobs";
}

export async function jobView({ params }) {
  const id = params[0];
  if (!app.subjects) await loadSubjects();
  // The full view, not a list row: it carries the job's pictures with
  // their judgement states, which the list deliberately stays without.
  let job = await jobs.load(id) || jobs.byId(id);
  if (!job) return { title: "Jobs", node: errorBox({ error: "This work is no longer listed." }), back: "#/jobs", eyebrow: "Jobs" };
  const head = h("div"), bar = h("div"), result = h("div"), actions = h("div"), ask = h("div");
  const log = h("pre", { class: "log" });
  const tech = h("div");
  function draw(j) {
    job = j;
    head.replaceChildren(h("div", { class: "row between" }, h("div", {}, h("b", {}, actionLabel(j.cmd)), h("div", { class: "small muted" }, `${j.subject ? subjectName(j.subject) + " - " : ""}${when(j.created)}`)),
      badge(jobStateKey(j.status))));
    // Spread-and-filter, never a bare null argument: replaceChildren
    // stringifies null into a "null" text node (#528) where h() skips it.
    bar.replaceChildren(...[
      jobs.isActive(j) ? h("p", {}, j.stage || "Waiting") : null,
      h("div", { class: "bar job-bar" + (jobs.isActive(j) ? "" : " done") }, h("div", { style: { width: `${j.pct}%` } }))].filter(Boolean));
    log.textContent = (j.events || []).filter((e) => e.kind === "log" || e.kind === "stage").map((e) => (e.kind === "stage" ? "== " : "") + e.msg).join("\n");
    tech.replaceChildren(techRows([["command", j.cmd], ["job", j.id], ["step", j.step || "-"], ["settings", j.args || {}], j.result ? ["result", j.result] : null]));
    result.replaceChildren(...[j.error ? errorBox({ error: j.error }) : null, !jobs.isActive(j) && j.result ? resultView(j) : null].filter(Boolean));
    // The once-asked question (§7.13): only when the run's last picture
    // has been judged — a run that made no pictures is asked at once.
    const unjudged = (j.pictures || []).some((p) => p.state === "pending");
    ask.replaceChildren(...[!jobs.isActive(j) && j.ask && !unjudged ? askCard(j, { onDone: async () => draw(await jobs.load(id)) }) : null, answerLine(j)].filter(Boolean));
    // Actions ordered by likely intent (§7.13): back to the work
    // first, Run again second, Cancel quiet until armed.
    actions.replaceChildren(...[
      j.subject && j.step ? h("a", { class: "btn primary full", href: `#/s/${j.subject}/step/${j.step}` }, "Back to the step")
        : j.subject ? h("a", { class: "btn primary full", href: `#/s/${j.subject}` }, "Back to the subject")
        : h("a", { class: "btn primary full", href: "#/jobs" }, "Back to Jobs"),
      !jobs.isActive(j) && j.subject && j.step && command(j.cmd) && j.cmd !== "export" ? h("button", { class: "btn full", style: { marginTop: "8px" }, onclick: async () => { const n = await jobs.start(j.cmd, j.subject, j.args || {}, { step: j.step }); if (n) go(`#/job/${n.id}`); } }, "Run again") : null,
      jobs.isActive(j) ? cancelButton(j) : null].filter(Boolean));
  }
  draw(job);
  app.cleanup = jobs.subscribe((j) => { if (j && j.id === id) draw(jobs.byId(id)); });
  if (jobs.isActive(job)) jobs.load(id);
  const node = h("div", {}, h("div", { class: "card" }, head, bar), result, ask, actions,
    details("Details", tech, log),
    h("p", { class: "small muted" }, "This runs on the PC. You can leave or reload; it keeps going."));
  return { title: actionLabel(job.cmd), node, back: job.subject && job.step ? `#/s/${job.subject}/step/${job.step}` : "#/jobs", eyebrow: parentName(job) };
}
