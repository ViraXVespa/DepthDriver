// Your name — the one written on the marks, notes and reports you leave.
// It lives in the PC's host file ([me] name), shared with the CLI and the
// MCP server; /info carries it as `me`. When it is empty, the first action
// in a session that would record something asks for it in a sheet, instead
// of the record silently carrying no name (issue #577). Saving writes it
// through POST /me (the host file's shared writer); "Not now" goes ahead
// unnamed — the record then says "no name" where the byline goes — and the
// studio does not ask again this session.
import { post } from "./api.js";
import { app } from "./state.js";
import { closeSheet, h, openSheet, showError } from "./ui.js";

let asked = false; // this session: the sheet has been shown (saved or dismissed)

export function myName() {
  return (app.info && app.info.me) || null;
}

// Attach the name to a request body that records who did it.
export function sign(body) {
  const me = myName();
  return me ? { ...body, by: me } : body;
}

// Resolves true when a name is on record, false when the person went ahead
// without one. Never blocks the action it guards: it resolves either way.
export function ensureName() {
  if (myName() || asked) return Promise.resolve(!!myName());
  asked = true;
  return new Promise((resolve) => {
    const done = (v) => { closeSheet(); resolve(v); };
    const input = h("input", { type: "text", class: "note-input", maxlength: "60", placeholder: "Your name", autocomplete: "name" });
    const save = async (ev) => {
      const name = input.value.trim();
      if (!name) { input.focus(); return; }
      if (ev && ev.currentTarget) ev.currentTarget.disabled = true;
      const res = await post("/me", { name });
      if (!res.ok) { showError(res); if (ev && ev.currentTarget) ev.currentTarget.disabled = false; return; }
      if (app.info) app.info.me = res.data.me;
      done(true);
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); save(null); } });
    openSheet(
      h("h2", {}, "What name goes on this?"),
      h("p", { class: "muted" }, "Marks, notes and reports you leave carry your name, so whoever reads them later knows who said it. No name is set yet, so this would be saved with no name on it."),
      h("label", { class: "field" }, h("span", {}, "Your name"), input),
      h("button", { class: "btn primary full", onclick: save }, "Save my name"),
      h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: () => done(false) }, "Not now — save it with no name"));
    // The backdrop dismisses like "Not now": the action goes ahead unnamed.
    document.getElementById("sheet-back").onclick = () => done(false);
    input.focus();
  });
}
