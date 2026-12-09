// Hardware: "what can this PC run, and what should it run?" (issue #539,
// Vira's point 4). The page opens with this PC and the honest offer the
// ±2 GB rule makes it — a tested profile, untested ones near it, or no
// shipped profile at all, in which case building one is the page's main
// errand. Below: every profile with its picks and how they fit, the form
// that builds a new one, and every model setup with its files — which
// are here, which are missing, and which need a license accepted first.
// A license is always the person's own act: a gated setup is flagged
// wherever it appears, and the download sheet names each license and
// its page and waits for a per-license "I accepted it myself" before
// any download can start — the server refuses the same way, so the
// gate holds even if this page is bypassed.
import { get, post } from "./api.js";
import * as live from "./live.js";
import { closeSheet, errorBox, h, openSheet, toast } from "./ui.js";
import { KIND_WORD } from "./views_build.js";

const kindWord = (kind) => KIND_WORD[kind] || kind;
const gb = (v) => (v === null || v === undefined ? "—" : `${Math.round(v * 10) / 10} GB`);

// The chosen-for-download set survives the live redraw, the way Bench's
// sort order does: it lives outside the page, not in the DOM.
const chosen = new Set();
let chosenSeeded = false;

function fitLine(fit) {
  if (!fit || fit.peak_mib === null || fit.peak_mib === undefined) return "Size not measured yet";
  return fit.words;
}

// ---- this PC ----------------------------------------------------------------

function machineCard(data) {
  const kids = [h("h3", {}, "This PC")];
  const m = data.machine;
  if (data.simulated) {
    kids.push(h("p", { class: "small muted" },
      "Practice — this card is made up to show the page; nothing here is read from a real PC."));
  }
  if (!m) {
    kids.push(h("p", {}, "No NVIDIA card answered on this PC, so the studio can't poll its hardware. ",
      "The profiles and model setups below still stand."));
  } else {
    kids.push(h("p", {}, h("b", {}, m.name || "Graphics card"), ` — ${gb(m.vram_gb)} of video memory.`));
    const a = data.assessment || {};
    const byId = Object.fromEntries((data.profiles || []).map((p) => [p.id, p]));
    if (a.auto) {
      kids.push(h("p", {}, `A tested profile covers this card: ${byId[a.auto] ? byId[a.auto].label : a.auto}.`));
    } else if (a.below_all) {
      kids.push(h("p", {}, "Your card is smaller than every profile DepthDriver ships, so no shipped ",
        "profile is an honest fit. The route for a card like yours is a new hardware profile — ",
        "build one below, around the models your card can hold."));
    } else if ((a.near_untested || []).length) {
      const names = a.near_untested.map((id) => byId[id] ? byId[id].label : id).join("; ");
      kids.push(h("p", {}, `No tested profile covers a card within ${a.near_gb} GB of yours. `,
        `Untested profiles near your card: ${names}. Using one is a real offer — and running `,
        h("b", {}, "Benchmarks"), " on it is how it gets tested."));
    }
  }
  const active = (data.profiles || []).find((p) => p.id === data.active);
  kids.push(h("p", { class: "small muted" }, active
    ? `In use now: ${active.label} (${active.id}).`
    : `In use now: ${data.active || "—"}.`));
  kids.push(h("p", { class: "small muted" }, data.models_dir
    ? `Model files live in ${data.models_dir}.`
    : "ComfyUI's models folder isn't set in the host file yet, so downloads can't start."));
  return h("section", { class: "card" }, ...kids);
}

// ---- profiles -----------------------------------------------------------------

function profileCard(p, draw) {
  const chips = [
    h("span", { class: "chip" + (p.tested ? " st-done" : " soft") }, p.tested ? "Tested" : "Untested"),
    p.active ? h("span", { class: "chip link" }, "In use") : null,
    p.origin === "studio" ? h("span", { class: "chip" }, "Made here") : null,
  ];
  const picks = (p.picks || []).map((row) =>
    h("div", { class: "hw-pick" },
      h("span", { class: "hw-kind" }, kindWord(row.kind)),
      h("span", { class: "grow" }, row.label,
        h("span", { class: "small muted" }, ` · ${fitLine(row.fit)}`),
        row.why ? h("div", { class: "small muted" }, row.why) : null)));
  const leftOut = (p.left_out || []).map((row) =>
    h("div", { class: "hw-pick" },
      h("span", { class: "hw-kind" }, kindWord(row.kind)),
      h("span", { class: "grow small muted" }, `Left out — ${row.why}`)));
  const off = p.offload || {};
  const offWords = [
    off.text_encoder ? `text encoder on the ${off.text_encoder === "gpu" ? "card" : "CPU"}` : null,
    off.lowvram ? "low-VRAM mode" : null,
    off.free_between_families ? "one model family at a time" : null,
  ].filter(Boolean).join(" · ");
  return h("section", { class: "card" },
    h("div", { class: "row between" }, h("h3", {}, p.label), h("span", { class: "row" }, ...chips)),
    h("p", { class: "small muted" }, `${gb(p.vram_gb)} card · ${p.ram_gb || "—"} GB RAM`),
    p.about ? h("p", {}, p.about) : null,
    ...picks, ...leftOut,
    offWords ? h("p", { class: "small muted" }, offWords) : null,
    p.active ? null : h("button", { class: "btn", onclick: async () => {
        const res = await post("/hardware/active", { profile: p.id });
        if (!res.ok) { toast((res.data && res.data.error) || "That profile was not taken up.", 4200, "failed"); return; }
        toast(`${p.label} is the profile in use now.`);
        draw();
      } }, "Use this profile"));
}

// ---- the new-profile form -------------------------------------------------------

function profileSheet(data, draw) {
  const err = h("div");
  const label = h("input", { type: "text", placeholder: "6 GB GPU (mine)", autocomplete: "off" });
  const pid = h("input", { type: "text", placeholder: "6gb", autocomplete: "off" });
  const vram = h("input", { type: "number", min: 4, max: 192, step: 1, placeholder: "6" });
  const ram = h("input", { type: "number", min: 8, step: 1, placeholder: "32" });
  if (data.machine) vram.value = Math.floor(data.machine.vram_gb);
  const about = h("input", { type: "text", placeholder: "What this profile is for, in one line", autocomplete: "off" });
  const rows = (data.kinds || []).map((k) => {
    const sel = h("select", {},
      h("option", { value: "" }, "Leave out"),
      k.setups.map((s) => h("option", { value: s.id }, s.label)));
    const why = h("input", { type: "text", placeholder: "Why this pick — or why it's left out", autocomplete: "off" });
    return { kind: k.kind, sel, why,
             node: h("div", { class: "hw-form-kind" },
               h("span", { class: "hw-kind" }, kindWord(k.kind)), sel, why) };
  });
  const encoder = h("select", {}, h("option", { value: "cpu" }, "On the CPU"),
    h("option", { value: "gpu" }, "On the card"));
  const lowvram = h("input", { type: "checkbox" });
  const freeFam = h("input", { type: "checkbox", checked: true });
  const save = async () => {
    const picks = rows.map((r) => ({ kind: r.kind, workflow: r.sel.value, why: r.why.value.trim() }));
    const res = await post("/hardware/profiles", {
      id: pid.value.trim(), label: label.value.trim(),
      vram_gb: Number(vram.value), ram_gb: Number(ram.value), about: about.value.trim(),
      picks, offload: { text_encoder: encoder.value, lowvram: lowvram.checked,
                        free_between_families: freeFam.checked } });
    if (!res.ok) {
      const probs = (res.data && res.data.problems) || [];
      err.replaceChildren(errorBox(res.data),
        probs.length ? h("ul", { class: "small" }, probs.map((p) => h("li", {}, p))) : null);
      return;
    }
    closeSheet();
    toast("Your profile is saved — it's in the list, ready to use.");
    draw();
  };
  openSheet(
    h("h2", {}, "Build a hardware profile"),
    h("p", { class: "small muted" }, "A profile says what one size of card runs: the setup for each kind of work, ",
      "and a line on why. A profile you build is untested until someone's runs on that size of card measure it — ",
      "that's honest, and it's how the shipped community profiles started."),
    h("label", { class: "field" }, h("span", {}, "Name it"), label),
    h("label", { class: "field" }, h("span", {}, "Short id (letters, numbers, dashes)"), pid),
    h("div", { class: "row" },
      h("label", { class: "field grow" }, h("span", {}, "Card size (GB)"), vram),
      h("label", { class: "field grow" }, h("span", {}, "RAM (GB)"), ram)),
    h("label", { class: "field" }, h("span", {}, "About"), about),
    h("h3", {}, "The picks"),
    h("p", { class: "small muted" }, "Every pick needs its why line. Leaving a kind out is a real answer — ",
      "say why in its line and the profile records it."),
    rows.map((r) => r.node),
    h("h3", {}, "How models share the card"),
    h("label", { class: "field" }, h("span", {}, "Text encoder"), encoder),
    h("label", { class: "check" }, lowvram, " Low-VRAM mode (for cards the picks only just fit)"),
    h("label", { class: "check" }, freeFam, " One model family at a time"),
    err,
    h("button", { class: "btn primary full", onclick: save }, "Save this profile"),
    h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Cancel"));
}

// ---- setups and downloads ---------------------------------------------------------

function fileWords(s) {
  const ready = s.files.filter((f) => f.state === "ready").length;
  if (ready === s.files.length) return "All its files are here";
  if (s.files.some((f) => f.state === "unknown")) return "File states not read on this PC";
  return `${ready} of ${s.files.length} files here`;
}

function setupRow(s, draw) {
  const missing = s.files.some((f) => f.state === "missing" || f.state === "wrong-size");
  const box = h("input", { type: "checkbox", checked: chosen.has(s.id), disabled: !missing });
  box.addEventListener("change", () => { if (box.checked) chosen.add(s.id); else chosen.delete(s.id); draw(); });
  const fileLines = s.files.map((f) =>
    h("div", { class: "small" },
      h("span", { class: f.state === "ready" ? "" : "muted" },
        `${f.file} — ${f.state === "ready" ? "here" : f.state === "missing" ? "missing"
          : f.state === "wrong-size" ? "here, but not the recorded size — left alone" : "not checked"}`),
      f.gated ? h("span", { class: "chip soft" }, `License: ${f.license || "check needed"}`) : null,
      !f.has_source && f.state === "missing"
        ? h("span", { class: "small muted" }, " · no download source recorded — get it by hand (Models page of the docs)") : null));
  return h("div", { class: "hw-setup" },
    h("label", { class: "check" }, box,
      h("span", {}, ` ${s.label}`,
        h("span", { class: "small muted" }, ` · ${kindWord(s.kind)} · ${fitLine(s.fit)} · ${fileWords(s)}`))),
    s.gated ? h("p", { class: "small" },
      h("span", { class: "chip soft" }, "License check needed"),
      " ", s.licenses.map((l, i) => [
        i ? ", " : null,
        h("a", { href: l.page, target: "_blank", rel: "noopener" }, l.name)]) ,
      " — accept it yourself before this setup can download.") : null,
    h("details", { class: "details" }, h("summary", {}, "Its files"), ...fileLines));
}

function licenseSheet(data, setups, draw) {
  const licenses = new Map();
  for (const s of setups) for (const l of s.licenses || []) licenses.set(l.page, l);
  const boxes = new Map();
  const confirm = h("button", { class: "btn primary full" }, "Download");
  const sync = () => { confirm.disabled = ![...boxes.values()].every((b) => b.checked); };
  const rows = [...licenses.values()].map((l) => {
    const box = h("input", { type: "checkbox" });
    boxes.set(l.page, box);
    box.addEventListener("change", sync);
    return h("div", { class: "hw-license" },
      h("p", {}, h("b", {}, l.name)),
      h("p", { class: "small" }, "Read it and accept it yourself, on its own page — ",
        "DepthDriver never accepts a license for you: ",
        h("a", { href: l.page, target: "_blank", rel: "noopener" }, l.page)),
      h("label", { class: "check" }, box, " I accepted this license myself"));
  });
  confirm.onclick = async () => {
    closeSheet();
    await startDownload(data, setups, [...licenses.keys()], draw);
  };
  sync();
  openSheet(
    h("h2", {}, "License check first"),
    h("p", { class: "small muted" }, "Some of these setups' files are license-gated. Nothing downloads ",
      "until every license below is accepted — by you, on its own page."),
    ...rows, confirm,
    h("button", { class: "btn ghost full", style: { marginTop: "8px" }, onclick: closeSheet }, "Not yet"));
}

async function startDownload(data, setups, accepted, draw) {
  const res = await post("/hardware/download", { setups: setups.map((s) => s.id), accepted });
  if (!res.ok) { toast((res.data && res.data.error) || "The download did not start.", 5000, "failed"); return; }
  toast("Download started — this page follows it.");
  draw();
}

function setupsCard(data, draw) {
  if (!chosenSeeded) {
    chosenSeeded = true;
    const picks = new Set();
    for (const p of data.profiles || []) if (p.active) for (const row of p.picks || []) picks.add(row.workflow);
    for (const s of data.setups || [])
      if (picks.has(s.id) && s.files.some((f) => f.state === "missing")) chosen.add(s.id);
  }
  const dl = data.download || {};
  const kids = [h("h3", {}, "Model setups for this PC"),
    h("p", { class: "small muted" }, "Every setup, the files it needs, and whether they're here. ",
      "Fit is read against the profile in use.")];
  kids.push(...(data.setups || []).map((s) => setupRow(s, draw)));
  if (dl.running) {
    kids.push(h("h4", {}, "Downloading"),
      h("pre", { class: "log" }, (dl.lines || []).join("\n") || "Starting…"));
  } else {
    const picked = (data.setups || []).filter((s) => chosen.has(s.id));
    kids.push(h("div", { class: "row", style: { marginTop: "10px" } },
      h("button", { class: "btn primary", onclick: () => {
          if (!picked.length) { toast("Tick at least one setup to download."); return; }
          if (picked.some((s) => s.gated)) licenseSheet(data, picked, draw);
          else startDownload(data, picked, [], draw);
        } }, picked.length ? `Download ${picked.length} setup${picked.length === 1 ? "" : "s"}` : "Download"),
      dl.error ? h("span", { class: "small muted" }, `The last download stopped: ${dl.error}`) : null,
      (dl.done || []).length ? h("span", { class: "small muted" }, `${dl.done.length} file${dl.done.length === 1 ? "" : "s"} downloaded last run.`) : null));
  }
  return h("section", { class: "card" }, ...kids);
}

// ---- the page ---------------------------------------------------------------------

function hardwarePage(data, draw) {
  return h("div", {},
    machineCard(data),
    h("section", { class: "card" },
      h("div", { class: "row between" }, h("h3", {}, "Hardware profiles"),
        h("button", { class: "btn", onclick: () => profileSheet(data, draw) }, "Build a new profile")),
      h("p", { class: "small muted" }, "What each size of machine runs. Tested means measured on that ",
        "size of card; untested is a recommendation waiting for someone's runs.")),
    ...(data.profiles || []).map((p) => profileCard(p, draw)),
    setupsCard(data, draw));
}

export async function hardware() {
  const holder = h("div");
  const draw = async () => {
    const res = await get("/hardware");
    if (!res.ok) { holder.replaceChildren(errorBox(res.data)); return; }
    holder.replaceChildren(hardwarePage(res.data.hardware, draw));
  };
  let wasRunning = false;
  const liveRefresh = async () => {
    const res = await get("/hardware");
    if (!res.ok) return;
    const running = !!((res.data.hardware.download || {}).running);
    if (!running && !wasRunning) return;  // only a download moves this page — and its finishing redraw counts
    wasRunning = running;
    await live.preserve(holder, async () => holder.replaceChildren(hardwarePage(res.data.hardware, draw)));
  };
  await draw();
  return { title: "Hardware", node: holder, tab: "hardware", back: "#/", refresh: liveRefresh, refreshSeconds: 5 };
}
