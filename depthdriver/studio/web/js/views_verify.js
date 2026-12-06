// Verify: one place to run through every pending check. The list is the game's Untested marks —
// saved workflows and step actions nobody has marked Working or Broken yet — plus the repo plan
// items waiting for someone with the hardware. Confirming writes through POST /status, so the
// Build list updates and the check leaves this list.
import { get, post } from "./api.js";
import { app } from "./state.js";
import { errorBox, h, toast } from "./ui.js";
import { loadMarks, markSheet } from "./marks.js";
import { feedbackSheet } from "./views_feedback.js";

function verifyRow(row, onChange) {
  const confirm = async (ev) => {
    ev.currentTarget.disabled = true;
    const res = await post("/status", { scope: row.scope, key: row.key, state: "working" });
    if (!res.ok) { toast((res.data && res.data.error) || "Could not mark that."); ev.currentTarget.disabled = false; return; }
    await loadMarks();
    toast("Marked working");
    onChange();
  };
  return h("div", { class: "card verify-row", "data-key": row.key },
    h("div", { class: "grow" }, h("b", {}, row.title),
      row.about ? h("p", { class: "small" }, row.about) : null,
      h("p", { class: "small muted" }, row.how)),
    h("div", { class: "btn-row" },
      h("button", { class: "btn good", onclick: confirm }, "It works"),
      h("button", { class: "btn bad", onclick: () => markSheet({ scope: row.scope, key: row.key, title: row.title, about: row.how, onChange }) }, "It's broken")));
}

function verifyList(data, onChange) {
  const left = data.pending.length;
  const done = data.total ? Math.round((100 * data.checked) / data.total) : 100;
  return h("div", {},
    h("div", { class: "card" },
      h("div", { class: "row between" }, h("b", {}, `${data.checked} of ${data.total} checked`),
        app.info.simulated ? h("span", { class: "chip sim" }, "Practice") : null),
      h("div", { class: "bar", style: { marginTop: "8px" } }, h("div", { style: { width: `${done}%` } })),
      h("p", { class: "small muted" },
        left === 0 ? "Nothing left to check. Every workflow and action on this game's steps has a mark."
          : `${left} still to check. Work down the list: run each one, look at the result, then say if it worked. ` +
            (app.info.simulated ? "Practice marks stay in practice mode; the game's real list only changes in real mode."
              : "Marks land in the game's real Build list."))),
    left === 0
      ? h("div", { class: "card" }, h("p", {}, "All checked. Nice work."),
          h("a", { class: "btn full", href: "#/coverage?show=build" }, "See the Build list"))
      : h("div", { class: "list" }, data.pending.map((row) => verifyRow(row, onChange))),
    (data.plan || []).length ? [
      h("h3", {}, "From the plan"),
      h("p", { class: "small muted" }, "These wait for someone with the hardware. Confirming one means updating the plan in the repo — there is no button here yet."),
      h("div", { class: "list" }, data.plan.map((row) => h("div", { class: "card verify-row", "data-key": row.key },
        h("div", { class: "grow" }, h("b", {}, row.title),
          h("p", { class: "small" }, row.about),
          h("p", { class: "small muted" }, row.how))))),
    ] : null,
    h("div", { class: "card" },
      h("div", { class: "row between" }, h("b", {}, "Reports"),
        data.new_reports
          ? h("a", { class: "btn small-btn", href: "#/feedback" }, `${data.new_reports} new report${data.new_reports === 1 ? "" : "s"}`)
          : h("a", { class: "btn small-btn", href: "#/feedback" }, "See past reports")),
      h("p", { class: "small muted" }, "Something missing or wrong, or an idea for the studio? Say so from here — it is saved in the game, with where you were."),
      h("button", { class: "btn full", onclick: () => feedbackSheet() }, "Report a gap")));
}

export async function verify() {
  const holder = h("div");
  const draw = async () => {
    const res = await get("/verify");
    if (!res.ok) { holder.replaceChildren(errorBox(res.data)); return; }
    holder.replaceChildren(verifyList(res.data, draw));
  };
  await draw();
  return { title: "Verify", node: holder, tab: "verify", back: "#/" };
}
