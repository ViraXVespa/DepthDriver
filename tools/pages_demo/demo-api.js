// Demo API for the GitHub Pages demo of the DepthDriver studio.
//
// The real studio talks to a Python server under /api/studio/. This shim answers
// the same calls from demo data in the browser, so the demo runs on static
// hosting with no server. It only exists in the built demo (tools/build_pages_demo.py
// copies it in); the real studio never loads it.
//
// State starts as a copy of demo-data.json and lives only for the page visit:
// jobs run, marks land, feedback is filed — reload and the demo starts over.
// File URLs are plain static paths (the build rewrites fileUrl in the copied
// api.js), so pictures, meshes and sound load as ordinary files.
(function () {
  "use strict";

  var realFetch = window.fetch.bind(window);
  var API = "/api/studio";
  var FIXED_AT = "2026-12-06T00:00";
  var STAGE_DELAY = 900; // ms per stage, like DD_SIM_DELAY in practice mode
  var SCOPES = ["workflows", "actions", "steps", "kinds", "instances"];
  var STATES = ["working", "broken", "untested"];
  var FEEDBACK_KINDS = ["gap", "bug", "feedback", "checker-miss"];

  var S = null; // demo snapshot (demo-data.json), mutated in place
  var ready = null;
  var jobs = new Map(); // id -> job view (in-memory registry, like the server's)
  var timers = new Map(); // id -> [timeout ids], so cancel stops the run
  var poolCursor = 0;

  // ---- small helpers -------------------------------------------------------
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function json(data, status) {
    return new Response(JSON.stringify(data), {
      status: status || 200, headers: { "Content-Type": "application/json" },
    });
  }
  function err(message, status, extra) {
    var body = { error: message };
    if (extra) for (var k in extra) body[k] = extra[k];
    return json(body, status || 400);
  }

  // The backend's step gate (Backend.require_open): a write to a step
  // that is switched off, not yet open, or already approved is refused
  // with a 409 whose body carries the gate's shape. The row must be
  // freshly recomputed. Returns the refusal, or null when the step is
  // open for changes.
  function gateError(show, row) {
    if (row.bypassed) {
      return err(row.label + " is switched off on this subject.", 409,
                 { gate: "bypassed", step: row.id });
    }
    if (!row.available) {
      return err("Finish " + (row.blocked_by_label || "the earlier steps") + " first.", 409,
                 { gate: "steps", step: row.id, blocked_by: row.blocked_by });
    }
    if (row.status === "done") {
      return err(row.label + " is approved. Reopen it to change it.", 409,
                 { gate: "locked", step: row.id });
    }
    return null;
  }
  function hexId(n) {
    var b = new Uint8Array(n);
    crypto.getRandomValues(b);
    return Array.from(b, function (x) { return x.toString(16).padStart(2, "0"); }).join("");
  }
  function slug(text) {
    return String(text || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "demo";
  }
  function showOf(sid) { return S.shows[sid] || null; }
  function docOf(sid) { var s = showOf(sid); return s ? s.subject : null; }
  function markState(scope, key) {
    var row = ((S.marks || {})[scope] || {})[key] || {};
    return row.state || "untested";
  }

  // ---- load ----------------------------------------------------------------
  function load() {
    if (!ready) {
      ready = realFetch("demo-data.json").then(function (r) {
        if (!r.ok) throw new Error("demo data did not load (" + r.status + ")");
        return r.json();
      }).then(function (d) { S = d; return S; });
    }
    return ready;
  }

  // ---- fetch wrapper: only /api/studio goes to the demo; the rest is real --
  window.fetch = function (url, opts) {
    var u;
    try { u = new URL(url, location.href); } catch (e) { return realFetch(url, opts); }
    if (u.pathname.indexOf(API) === -1) return realFetch(url, opts);
    var method = (opts && opts.method) || "GET";
    var body = {};
    if (opts && opts.body) { try { body = JSON.parse(opts.body); } catch (e) { body = {}; } }
    return load().then(function () { return route(method, u, body); });
  };

  // ---- routing -------------------------------------------------------------
  function route(method, u, body) {
    var path = u.pathname.slice(u.pathname.indexOf(API) + API.length) || "/";
    var q = u.searchParams;
    var m;
    if (method === "GET" && path === "/info") return json(Object.assign({}, S.info, { busy: null }));
    if (method === "GET" && path === "/subjects") return json({ subjects: listRows() });
    if (method === "POST" && path === "/subjects") return createSubject(body);
    if (method === "GET" && (m = path.match(/^\/subjects\/([\w-]+)$/))) return showSubject(m[1]);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/steps\/([\w.-]+)$/))) return setStep(m[1], m[2], body);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/overrides$/))) return setOverrides(m[1], body);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/sections\/([\w.-]+)$/))) return saveSection(m[1], m[2], body);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/chain$/))) return setChain(m[1], body);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/preview$/))) return setPreview(m[1], body);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/compile$/))) return compileChain(m[1]);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/links$/))) return addSubjectLink(m[1], body);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/mark$/))) return markSubject(m[1], body);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/clear$/))) return clearFlag(m[1], body);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/reference$/))) return setReference(m[1], body);
    if (method === "POST" && (m = path.match(/^\/subjects\/([\w-]+)\/stills$/))) return setStillState(m[1], body);
    if (method === "POST" && path === "/data/lore/upload") return uploadLore(body);
    if (method === "POST" && (m = path.match(/^\/data\/([\w-]+)\/([\w-]+)\/links$/))) return addDataLink(m[1], m[2], body);
    if (method === "POST" && (m = path.match(/^\/data\/([\w-]+)\/([\w-]+)$/))) return setDataField(m[1], m[2], body);
    if (method === "GET" && (m = path.match(/^\/data\/([\w-]+)\/([\w-]+)\/tags$/))) return json(S.tags[m[1] + "/" + m[2]] || { tags: [] });
    if (method === "GET" && (m = path.match(/^\/data\/([\w-]+)\/([\w-]+)\/tag-suggestions$/))) return json(tagSuggestions(m[1], m[2]));
    if (method === "GET" && path === "/prompts") return json(S.prompts);
    if (method === "GET" && path === "/coverage") return json(S.coverage);
    if (method === "GET" && path === "/build") return json(buildList());
    if (method === "GET" && (m = path.match(/^\/recipes\/([\w-]+)\/([\w.-]+)$/))) return recipeView(m[1], m[2]);
    if (method === "POST" && (m = path.match(/^\/recipes\/([\w-]+)\/([\w.-]+)$/))) return recipeSave(m[1], m[2], body);
    if (method === "GET" && path === "/verify") return json(verifyList());
    if (method === "GET" && path === "/smoke") return json(S.smoke);
    if (method === "GET" && path === "/status") return json({ marks: S.marks, build_file: S.status_build_file });
    if (method === "POST" && path === "/status") return setMark(body);
    if (method === "POST" && path === "/status/notes/delete") return deleteNote(body);
    if (method === "POST" && path === "/models") return setModel(body);
    if (method === "POST" && path === "/style/loras") return setStyleLoras(body);
    if (method === "POST" && path === "/style/pack") return setPack(body);
    if (method === "GET" && path === "/scenarios") return json(S.scenarios ? { scenarios: S.scenarios.scenarios, broken: S.scenarios.broken } : { scenarios: [], broken: [] });
    if (method === "GET" && path === "/scenarios/find") return findScenarios(q.get("q") || "");
    if (method === "GET" && (m = path.match(/^\/scenarios\/([\w-]+)$/))) return scenarioReport(m[1]);
    if (method === "POST" && (m = path.match(/^\/scenarios\/([\w-]+)\/preview$/))) return scenarioPreview(m[1], body);
    if (method === "POST" && (m = path.match(/^\/scenarios\/([\w-]+)\/apply$/))) return applyScenario(m[1], body);
    if (method === "GET" && path === "/bench") return json(benchDoc());
    if (method === "POST" && path === "/bench/run") return benchRun(body);
    if (method === "POST" && path === "/bench/cancel") return json({ cancelling: false });
    if (method === "GET" && path === "/hardware") return json({ hardware: hardwareDoc() });
    if (method === "POST" && path === "/hardware/profiles") return hardwareCreate(body);
    if (method === "POST" && path === "/hardware/active") return hardwareActive(body);
    if (method === "POST" && path === "/hardware/download") return err("Practice mode can't download models — a download needs a real ComfyUI models folder. The file states above are made up to show the page.", 409);
    if (method === "GET" && path === "/comfy") return json(S.comfy || { comfy: { state: "practice" } });
    if (method === "GET" && path === "/feedback") return json(feedbackList());
    if (method === "POST" && path === "/feedback") return fileFeedback(body);
    if (method === "POST" && (m = path.match(/^\/feedback\/([0-9a-f]{8})\/seen$/))) return feedbackSeen(m[1], body);
    if (method === "GET" && path === "/jobs") return json({ jobs: Array.from(jobs.values(), jobRow) });
    if (method === "POST" && path === "/jobs") return startJob(body);
    if (method === "GET" && (m = path.match(/^\/jobs\/([a-f0-9]+)$/))) return jobView(m[1], parseInt(q.get("since") || "0", 10) || 0);
    if (method === "POST" && (m = path.match(/^\/jobs\/([a-f0-9]+)\/cancel$/))) return cancelJob(m[1]);
    if (method === "POST" && (m = path.match(/^\/jobs\/([a-f0-9]+)\/worked$/))) return workedJob(m[1], body);
    if (method === "POST" && path === "/login") return json({ ok: true });
    if (method === "GET" && path === "/file") return serveFile(q.get("path") || "");
    return err("no route " + method + " " + u.pathname, 404);
  }

  // ---- benchmarks ----------------------------------------------------------
  // The snapshot carries the real backend's empty bench payload (no batch
  // has been run on this PC). Running a batch here fabricates a practice
  // batch in the same shape, marked simulated like everything else in
  // the demo — the page's own line says the scores are made up.
  function benchDoc() {
    var b = S.bench || { batch: null, rows: [], setups: [], run: { running: false, lines: [], error: null, batch: null }, simulated: true };
    return Object.assign({}, b, { simulated: true });
  }
  function benchRun(body) {
    var doc = benchDoc();
    var picked = (body.setups && body.setups.length ? body.setups : doc.setups.map(function (x) { return x.id; })).slice(0, 3);
    var rows = [], setups = {};
    picked.forEach(function (id, i) {
      var setup = doc.setups.filter(function (x) { return x.id === id; })[0] || { id: id, label: id };
      var make = { accuracy: 0.92 - i * 0.07, median_seconds: 14 + i * 5, peak_vram_mib: 6300 + i * 900,
                   consistency: { off_palette_worst: 0.04 + i * 0.03 } };
      rows.push({ id: id, label: setup.label, tasks: { make: make }, catalog_mib: 5900 + i * 800,
                  catalog_est_mib: null, fit: { id: "16gb", label: "16 GB" }, candidate: null });
      setups[id] = { make: { runs: [], scores: {} } };
    });
    S.bench = Object.assign({}, doc, {
      batch: { id: "practice-batch", at: "2026-12-07T12:00:00", machine: "this PC", profile: "16 GB",
               seeds: [11, 12], setups: setups },
      rows: rows,
      run: { running: false, lines: [], error: null, batch: "practice-batch" },
    });
    return json({ started: true });
  }

  // ---- hardware ------------------------------------------------------------
  // The snapshot carries the practice backend's payload (a made-up 5 GB
  // card below every shipped profile). Making a profile or taking one up
  // updates the snapshot copy only, like the bench run fabricates a
  // batch; downloads refuse, the way practice mode refuses.
  function hardwareDoc() {
    if (!S.hardware) S.hardware = { simulated: true, machine: null, assessment: null, active: "",
      profiles: [], kinds: [], setups: [], models_dir: null,
      download: { running: false, lines: [], error: null, done: [], failed: [] } };
    return S.hardware;
  }
  function hardwareCreate(body) {
    var doc = hardwareDoc();
    var labels = {};
    (doc.kinds || []).forEach(function (k) { k.setups.forEach(function (s) { labels[s.id] = s.label; }); });
    var picks = [], left = [];
    (body.picks || []).forEach(function (r) {
      if (r.workflow) picks.push({ kind: r.kind, workflow: r.workflow, label: labels[r.workflow] || r.workflow,
                                   fit: null, why: r.why || "" });
      else if (r.why) left.push({ kind: r.kind, why: r.why });
    });
    doc.profiles.push({ id: body.id, label: body.label, status: "community", tested: false,
      vram_gb: body.vram_gb, ram_gb: body.ram_gb, about: body.about || "", origin: "studio",
      active: false, picks: picks, left_out: left, offload: body.offload || {} });
    return json({ hardware: doc, created: body.id });
  }
  function hardwareActive(body) {
    var doc = hardwareDoc();
    doc.active = body.profile;
    doc.profiles.forEach(function (p) { p.active = p.id === body.profile; });
    return json({ hardware: doc });
  }

  // ---- subjects ------------------------------------------------------------
  function listRows() {
    return Object.keys(S.shows).map(function (sid) {
      var show = S.shows[sid];
      var doc = show.subject;
      var row = (S.subjects.filter(function (r) { return r.id === sid; })[0]) || { id: sid, type: doc.type, name: doc.name };
      return Object.assign({}, row, {
        id: doc.id, type: doc.type, name: doc.name,
        hard: ((doc.dirty || {}).hard || []).length,
        soft: ((doc.dirty || {}).soft || []).length,
        exported_at: doc.exported_at || null,
        pending: (show.stills || []).filter(function (s) { return s.state === "pending"; }).length,
      });
    });
  }

  function showSubject(sid) {
    var show = showOf(sid);
    if (!show) return err("no subject " + sid, 404);
    recomputeSteps(show);
    return json(show);
  }

  function freshSteps(templateSteps) {
    return (templateSteps || []).map(function (s) {
      var row = clone(s);
      row.status = "open";
      delete row.job;
      return row;
    });
  }

  function createSubject(body) {
    var type = String(body.type || "");
    var name = String(body.name || "").trim();
    if (!S.info.types.includes(type)) return err("unknown type '" + type + "'", 400);
    if (!name) return err("name is required", 400);
    var id = String(body.id || "").trim() || slug(name);
    if ((S.info.reserved || []).indexOf(id) !== -1) {
      return err(id + " is reserved in this game. Pick another name.", 400);
    }
    if (S.shows[id]) return err("subject " + id + " already exists", 400);
    var made = spawnSubject(type, name, id);
    if (!made) return err("no type " + type, 400);
    return json({ subject: made });
  }

  // Clone a same-type subject as a fresh one (the demo's stand-in for the
  // server's store.create). Returns the new record, or null when the demo
  // has no subject of that type to copy the shape from.
  function spawnSubject(type, name, id) {
    var template = null;
    Object.keys(S.shows).forEach(function (sid) {
      if (!template && S.shows[sid].subject.type === type) template = S.shows[sid];
    });
    if (!template) return null;
    var show = clone(template);
    var doc = show.subject;
    doc.id = id;
    doc.type = type;
    doc.name = name;
    // A fresh record, shaped the way the store's blank record is: the
    // facet skeleton (a list facet starts empty, the rest as empty
    // objects), empty sections, an empty reference pool, and no studio
    // block until something needs one.
    doc.template_of = null;
    // The store stamps a revision on every save; a created record has
    // been saved once, so it stands at revision 1.
    doc.rev = 1;
    doc.project = (S.info.game || {}).name || doc.project;
    doc.prompts = { detail: "", steps: {} };
    doc.pair_records = [];
    doc.refs = { design_changes: [], fills: [], pool: [], ref_rules: [], sample: null, slots: [] };
    doc.review = {};
    doc.facets = {};
    Object.keys(template.subject.facets || {}).forEach(function (k) {
      doc.facets[k] = Array.isArray(template.subject.facets[k]) ? [] : {};
    });
    doc.sections = {};
    Object.keys(template.subject.sections || {}).forEach(function (k) {
      doc.sections[k] = { data: {} };
    });
    doc.links = [];
    doc.pictures = {};
    doc.dirty = { hard: [], soft: [] };
    doc.exported_at = null;
    doc.updated = FIXED_AT;
    delete doc.studio;
    delete doc.scenario;
    show.links = [];
    show.stills = [];
    show.reviews = [];
    show.steps = freshSteps(template.steps);
    show.overrides = {};
    show.source_file = null;
    delete doc.chain;
    delete show.scenario_label;
    if (show.chain_info) show.chain_info = Object.assign({}, show.chain_info, { edits: [], preview: false });
    S.shows[id] = show;
    S.subjects.push({ id: id, type: type, name: name });
    return doc;
  }

  // ---- scenarios (display-level mirror of the real routes) ---------------
  function scenarioReport(id) {
    var rep = S.scenarios && S.scenarios.reports && S.scenarios.reports[id];
    if (!rep) return err("no scenario " + id, 404);
    return json(rep);
  }

  function scenarioSummary(id) {
    var sums = (S.scenarios && S.scenarios.scenarios) || [];
    for (var i = 0; i < sums.length; i++) if (sums[i].id === id) return sums[i];
    return null;
  }

  function wordSet(text) {
    var out = {};
    (String(text || "").toLowerCase().match(/[a-z0-9]+/g) || []).forEach(function (w) { out[w] = true; });
    return out;
  }

  // The backend's find (catalog/scenarios.py find_scenarios): matched
  // asks first, then a label match, then measured fit for this profile,
  // then id order — and each match is the resolve report with the
  // scenario projected to its summary, not the full document the
  // snapshot stores.
  function findScenarios(query) {
    var ql = String(query || "").toLowerCase();
    var qWords = wordSet(query);
    var profileId = S.info.profile && S.info.profile.id;
    var scored = [];
    Object.keys((S.scenarios && S.scenarios.reports) || {}).forEach(function (id) {
      var rep = S.scenarios.reports[id];
      var sc = rep.scenario || {};
      var phrase = (sc.asks || []).filter(function (a) {
        return typeof a === "string" && a.trim() && ql.indexOf(a.trim().toLowerCase()) !== -1;
      }).length;
      var labelWords = wordSet(sc.label || "");
      var labelCount = Object.keys(labelWords).length;
      var shared = Object.keys(labelWords).filter(function (w) { return qWords[w]; }).length;
      var labelHit = shared && shared >= Math.min(2, labelCount) ? 1 : 0;
      if (!phrase && !labelHit) return;
      var fitsHit = profileId && (sc.fits || []).indexOf(profileId) !== -1 ? 1 : 0;
      scored.push({ phrase: phrase, label: labelHit, fits: fitsHit, id: id, rep: rep });
    });
    scored.sort(function (a, b) {
      return b.phrase - a.phrase || b.label - a.label || b.fits - a.fits ||
        (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
    });
    var matches = scored.slice(0, 3).map(function (s) {
      var rep = clone(s.rep);
      var sum = scenarioSummary(s.id);
      if (sum) rep.scenario = sum;
      return rep;
    });
    return json({ matches: matches });
  }

  function typeLabel(type) {
    return ((S.info.type_meta || {})[type] || {}).label || type;
  }

  // The backend's preview (plan_apply): brick files first, then one
  // entry per outline whose type this game has — a skipped outline does
  // not take the bare name.
  function scenarioPlan(id, body) {
    var rep = S.scenarios && S.scenarios.reports && S.scenarios.reports[id];
    if (!rep) return null;
    var name = String((body || {}).name || "").trim();
    var keepMine = !!(body || {}).keep_mine;
    var files = [];
    (rep.would_add || []).forEach(function (f) {
      if (f.kind !== "brick") return;
      files.push({ path: "depthdriver/bricks/" + f.id + "/brick.yaml", words: "Add the " + f.words });
    });
    var subjects = [];
    var made = false;
    (rep.makes || []).forEach(function (o) {
      var type = String(o.type || "");
      if ((S.info.types || []).indexOf(type) === -1) return;
      var label = typeLabel(type);
      var sname = made ? name + " " + label.toLowerCase() : name;
      made = true;
      subjects.push({ as: o.as, type: o.type, name: sname, many: !!o.many, link: o.link || null });
      files.push({ path: "subjects/" + type + "/<new>.json",
        words: "New " + label.toLowerCase() + ": " + sname });
    });
    var sum = scenarioSummary(id);
    return { scenario: sum || rep.scenario, files: files, subjects: subjects,
      // The backend names a link its relations refuse in links_not_made
      // (issue #1917); the snapshot carries no relations table to judge
      // a refusal from, and the demo scenario's link fits, so the row
      // set is empty here.
      links_not_made: [],
      conflicts: rep.conflicts || [], not_available: rep.not_available || [],
      route_label: (((rep.conflicts || []).length && keepMine) || rep.route_label)
        ? "Built from parts, untested together" : "",
      provenance: id + "@" + ((sum || rep.scenario || {}).version) };
  }

  function scenarioPreview(id, body) {
    if (!String((body || {}).name || "").trim()) return err("Give the new subject a name first.", 400);
    var plan = scenarioPlan(id, body);
    if (!plan) return err("no scenario " + id, 404);
    return json(plan);
  }

  function applyScenario(id, body) {
    var name = String((body || {}).name || "").trim();
    if (!name) return err("Give the new subject a name first.", 400);
    var plan = scenarioPlan(id, body);
    if (!plan) return err("no scenario " + id, 404);
    var rep = S.scenarios.reports[id];
    var created = [];
    var skipped = [];
    var byAs = {};
    (rep.makes || []).forEach(function (o) {
      var type = String(o.type || "");
      var label = typeLabel(type);
      // The first subject actually created keeps the bare name; a
      // skipped outline does not take it (the backend's rule).
      var sname = Object.keys(byAs).length ? name + " " + label.toLowerCase() : name;
      if ((S.info.types || []).indexOf(type) === -1) {
        skipped.push({ as: o.as, type: type,
          reason: "the " + label + " type is not in this game yet — it is on the Build list as not set up yet" });
        return;
      }
      var sid = slug(sname);
      var n = 2;
      while (S.shows[sid]) { sid = slug(sname) + "-" + (n++); }
      var doc = spawnSubject(type, sname, sid);
      if (!doc) return;
      doc.scenario = plan.provenance;
      var madeShow = showOf(doc.id);
      if (madeShow) madeShow.scenario_label = (plan.scenario && plan.scenario.label) || "";
      byAs[o.as] = doc;
      created.push({ id: doc.id, type: type, name: doc.name, scenario: plan.provenance });
    });
    (rep.makes || []).forEach(function (o) {
      if (!o.link || !byAs[o.as] || !byAs[o.link.to]) return;
      var mine = byAs[o.as], other = byAs[o.link.to];
      var link = { rel: o.link.rel, id: other.id, type: other.type, name: other.name };
      mine.links = mine.links || [];
      mine.links.push({ rel: o.link.rel, id: other.id });
      var show = showOf(mine.id);
      if (show) { show.links.push(Object.assign({}, link, { missing: false })); showInverse(showOf(other.id), o.link.rel, show); }
    });
    return json(Object.assign({}, plan, { created: created, skipped: skipped, copied: [],
      files_written: created.map(function (c) { return "subjects/" + c.type + "/" + c.id + ".json"; }) }));
  }

  // ---- step states ---------------------------------------------------------
  // Mirrors depthdriver/core/flow.py states()/_blocker()/missing_fields() and
  // depthdriver/studio/backend.py finish_message(): a step is open when every
  // earlier step is approved (steps in a group open together), and it can be
  // approved only when nothing blocks it. Recomputed after anything that can
  // change a step: finishing/reopening, saving a section, a reference, a
  // facet, a picture's state, a job finishing. The snapshot's rows already
  // carry the plan (fields/kind/needs/group); only the computed columns move.
  function isEmpty(v) {
    return v === undefined || v === null || v === "" ||
      (Array.isArray(v) && !v.length) ||
      (typeof v === "object" && v && !Object.keys(v).length);
  }
  function hasFacetText(facets) {
    var found = false;
    Object.keys(facets || {}).forEach(function (k) {
      var v = facets[k];
      if (Array.isArray(v)) found = found || v.some(function (x) { return typeof x === "string" && x.trim(); });
      else if (v && typeof v === "object") found = found || Object.keys(v).some(function (x) { return typeof v[x] === "string" && v[x].trim(); });
      else if (typeof v === "string" && v.trim()) found = true;
    });
    return found;
  }
  function missingFields(fields, data) {
    var out = [];
    (fields || []).forEach(function (fd) {
      if (fd.required && isEmpty((data || {})[fd.key])) out.push(fd.label);
      var have = (data || {})[fd.key] || [];
      (fd.must || []).forEach(function (m) {
        if (Array.isArray(have) && have.length && have.indexOf(m) === -1) out.push(fd.label + ": " + m);
      });
    });
    return out;
  }
  function wantedClips(row, data) {
    if (!(row.fields || []).some(function (fd) { return fd.key === "clips"; })) return [];
    return ((data || {}).clips || []).map(String);
  }
  function wantedPanels(row, data) {
    if (!(row.fields || []).some(function (fd) { return fd.key === "panels"; })) return [];
    var out = [];
    ((data || {}).panels || []).forEach(function (r) {
      var pid = r && typeof r === "object" ? r.id : null;
      if (pid && out.indexOf(String(pid)) === -1) out.push(String(pid));
    });
    return out;
  }
  function slotPanels(row, data) {
    if (!(row.fields || []).some(function (fd) { return fd.key === "panels"; })) return [];
    return ((data || {}).panels || []).filter(function (r) {
      return r && typeof r === "object" && String(r.id || "").trim() &&
        String(r.player || "absent") === "slot";
    });
  }
  function placedNum(v) {
    if (typeof v === "boolean") return false;
    if (typeof v === "number") return true;
    if (typeof v === "string") return v.trim() !== "" && !isNaN(Number(v));
    return false;
  }
  function wantedViews(row, data) {
    if (!(row.fields || []).some(function (fd) { return fd.key === "views"; })) return [];
    var out = [];
    ((data || {}).views || []).forEach(function (v) {
      if (v && typeof v === "object" && String(v.id || "").trim()) out.push(String(v.id).trim());
    });
    return out;
  }
  function stepBlocker(row, mine, data, facets) {
    if (row.kind === "start" || row.kind === "export") return { blocker: null, missing: [] };
    var live = mine.filter(function (s) { return s.state !== "hidden"; });
    if (live.some(function (s) { return s.state === "pending"; })) return { blocker: "pending", missing: [] };
    if (live.some(function (s) { return s.state === "rejected"; })) return { blocker: "rejected", missing: [] };
    var gaps = missingFields(row.fields, data);
    if (gaps.length) return { blocker: "fields", missing: gaps };
    if ((row.fields || []).length && !Object.keys(data || {}).some(function (k) { return !isEmpty(data[k]); }) && !hasFacetText(facets)) return { blocker: "empty", missing: [] };
    var approved = live.filter(function (s) { return s.state === "approved"; });
    if ((row.needs || []).indexOf("pictures") !== -1 && !approved.some(function (s) { return s.kind === "still"; })) return { blocker: "no_approved", missing: [] };
    if ((row.needs || []).indexOf("mesh") !== -1 && !approved.some(function (s) { return s.kind === "mesh"; })) return { blocker: "no_mesh", missing: [] };
    if ((row.needs || []).indexOf("clips") !== -1) {
      var have = {};
      approved.forEach(function (s) { if (s.kind === "clip") have[s.clip] = true; });
      var lack = wantedClips(row, data).filter(function (c) { return !have[c]; });
      if (lack.length) return { blocker: "no_clips", missing: lack };
    }
    if ((row.needs || []).indexOf("panels") !== -1) {
      var slots = slotPanels(row, data);
      var unplaced = slots.filter(function (r) { return !(placedNum(r.slot_x) && placedNum(r.slot_y)); })
        .map(function (r) { return String(r.id).trim(); });
      if (unplaced.length) return { blocker: "no_slot_place", missing: unplaced };
      var layered = {};
      approved.forEach(function (s) { if (s.kind === "still") layered[s.panel + "|" + s.layer] = true; });
      var short = slots.filter(function (r) {
        var pid = String(r.id).trim();
        return ["behind", "mask"].some(function (layer) { return !layered[pid + "|" + layer]; });
      }).map(function (r) { return String(r.id).trim(); });
      if (short.length) return { blocker: "no_slot_layers", missing: short };
      var haveP = {};
      approved.forEach(function (s) { if (s.kind === "still") haveP[s.panel] = true; });
      var lackP = wantedPanels(row, data).filter(function (p) { return !haveP[p]; });
      if (lackP.length) return { blocker: "no_panels", missing: lackP };
    }
    if ((row.needs || []).indexOf("views") !== -1) {
      var haveV = {};
      approved.forEach(function (s) { if (s.kind === "still") haveV[s.view_for] = true; });
      var lackV = wantedViews(row, data).filter(function (v) { return !haveV[v]; });
      if (lackV.length) return { blocker: "no_views", missing: lackV };
    }
    return { blocker: null, missing: [] };
  }
  function finishMessage(row) {
    var lack = (row.finish_missing || []).join(", ");
    var word = row.media_word || "pictures";
    var map = {
      pending: "Some " + word + " on " + row.label + " still need your OK.",
      rejected: "Regenerate or hide the rejected " + word + " first.",
      fields: "Fill in: " + lack + ".",
      empty: "Fill something in first.",
      no_approved: "Approve at least one picture first.",
      no_mesh: "Approve the 3D model first.",
      no_clips: "Approve an animation for: " + lack + ".",
      no_panels: "Approve a picture for: " + lack + ".",
      no_slot_place: "Fill in the slot placement (slot x and slot y) for: " + lack + ".",
      no_slot_layers: "Approve the behind picture and the mask for the slot panel: " + lack + ".",
      no_views: "Approve a picture for the view(s): " + lack + "."
    };
    return map[row.finish_blocker || ""] || "Not ready yet.";
  }
  function stepLabel(show, sid) {
    var row = (show.steps || []).filter(function (s) { return s.id === sid; })[0];
    return row ? row.label : sid;
  }
  function recomputeSteps(show) {
    var doc = show.subject;
    var ui = doc.studio || {};
    var marks = ui.steps || {};
    var blockedBy = null;
    var groupGate = {};
    (show.steps || []).forEach(function (row, i) {
      var mark = marks[row.id] || {};
      var doneAt = mark.done_at || "";
      var mine = (show.stills || []).filter(function (s) { return s.step === row.id; });
      var live = mine.filter(function (s) { return s.state !== "hidden"; });
      var pending = live.filter(function (s) { return s.state === "pending"; });
      var approved = live.filter(function (s) { return s.state === "approved"; });
      var data = (row.kind === "start" || row.kind === "export") ? null :
        (((doc.sections || {})[row.id] || {}).data || {});
      var busy = null;
      jobs.forEach(function (j) {
        if (j.subject === doc.id && j.step === row.id && (j.status === "queued" || j.status === "running")) busy = j.id;
      });
      var started = !!live.length || (data && Object.keys(data).length > 0) ||
        !!busy || (row.id === "start" && !!ui.reference);
      var gate = row.group ? (groupGate[row.group] !== undefined ? groupGate[row.group] : (groupGate[row.group] = blockedBy)) : blockedBy;
      var b = (doneAt || row.bypassed) ? { blocker: null, missing: [] } : stepBlocker(row, mine, data || {}, doc.facets);
      row.status = row.bypassed ? "bypassed" : doneAt ? "done" : busy ? "in_progress" : pending.length ? "needs_ok" : started ? "in_progress" : "not_started";
      row.done_at = doneAt || null;
      row.available = gate === null && !row.bypassed;
      row.blocked_by = gate;
      row.blocked_by_label = gate ? stepLabel(show, gate) : null;
      row.pictures = live.length;
      row.pending = pending.length;
      row.approved = approved.length;
      row.job = busy;
      row.can_finish = gate === null && !doneAt && !row.bypassed && !b.blocker && row.id !== "export";
      row.finish_blocker = b.blocker;
      row.finish_missing = b.missing;
      row.media_word = live.length && live.every(function (s) { return s.kind === "sound"; }) ? "sounds" : "pictures";
      row.finish_message = b.blocker ? finishMessage(row) : null;
      // The demo always runs in practice mode, where the backend's
      // availability check passes for every action.
      row.not_ready = [];
      row.stale = false;
      row.stale_because = null;
      row.autotune = !!mark.autotune;
      var lastInGroup = row.group && (i + 1 >= (show.steps || []).length || (show.steps || [])[i + 1].group !== row.group);
      if (row.group) {
        if (lastInGroup && blockedBy === null) {
          (show.steps || []).forEach(function (s) {
            if (s.group === row.group && !(marks[s.id] || {}).done_at && !s.bypassed && blockedBy === null) blockedBy = s.id;
          });
        }
      } else if (!doneAt && !row.bypassed && blockedBy === null) {
        blockedBy = row.id;
      }
    });
    // A finished step goes stale when an earlier step (outside its own
    // group) is unfinished or was finished after it.
    (show.steps || []).forEach(function (row, i) {
      if (row.status !== "done") return;
      var prevs = (show.steps || []).slice(0, i);
      for (var j = 0; j < prevs.length; j++) {
        var prev = prevs[j];
        if (prev.status === "bypassed") continue;
        if (row.group && prev.group === row.group) continue;
        if (prev.status !== "done" || (prev.done_at || "") > (row.done_at || "")) {
          row.stale = true;
          row.stale_because = prev.label;
          break;
        }
      }
    });
    // S9 previews, as the backend derives them: the picture the chain holds
    // after each step, carried forward past steps that made none.
    if ((doc.studio || {}).preview) {
      var byStep = {};
      (show.stills || []).forEach(function (s) {
        if (s.state !== "hidden" && (s.kind || "still") === "still" && s.path) (byStep[s.step] = byStep[s.step] || []).push(s);
      });
      var current = null;
      (show.steps || []).forEach(function (row) {
        var mine = byStep[row.id] || [];
        if (mine.length) current = mine[mine.length - 1].path;
        row.preview = current;
      });
    } else {
      (show.steps || []).forEach(function (row) { delete row.preview; });
    }
  }

  function setStep(sid, step, body) {
    var show = showOf(sid);
    if (!show) return err("no subject " + sid, 404);
    var row = (show.steps || []).filter(function (s) { return s.id === step; })[0];
    if (!row) return err("no step " + step + " on a " + show.subject.type, 404);
    var action = body.action;
    var ui = show.subject.studio || (show.subject.studio = {});
    var marks = ui.steps || (ui.steps = {});
    var mark = marks[step] || (marks[step] = {});
    if (action === "finish") {
      if (step === "export") return err("Send to the game finishes this step.", 400);
      recomputeSteps(show);
      var gate = gateError(show, row);
      if (gate) return gate;
      if (row.finish_blocker) return err(finishMessage(row), 409,
        { gate: "finish", reason: row.finish_blocker, missing: row.finish_missing, step: step });
      row.status = "done";
      mark.done_at = FIXED_AT;
      delete mark.reopened_at;
    } else if (action === "reopen") {
      recomputeSteps(show);
      if (row.status !== "done") return err(row.label + " is not approved.", 400);
      if (!row.available) return err("Finish " + (row.blocked_by_label || "the earlier steps") + " first.", 409,
        { gate: "steps", step: step, blocked_by: row.blocked_by });
      row.status = "open";
      delete mark.done_at;
      mark.reopened_at = FIXED_AT;
    } else if (action === "autotune") {
      mark.autotune = !!body.on;
    } else {
      return err("action is finish, reopen or autotune", 400);
    }
    recomputeSteps(show);
    return json({ steps: show.steps });
  }

  function setOverrides(sid, body) {
    var show = showOf(sid);
    if (!show) return err("no subject " + sid, 404);
    var step = String(body.step || "");
    var row = (show.steps || []).filter(function (s) { return s.id === step; })[0];
    if (!row) return err("no step " + step + " on a " + show.subject.type, 404);
    var promptCmds = {};
    Object.keys(S.info.commands || {}).forEach(function (id) {
      if (S.info.commands[id].prompt) promptCmds[id] = true;
    });
    if (!(row.actions || []).some(function (a) { return promptCmds[a]; })) {
      return err(row.label + " has no prompt settings.", 400);
    }
    recomputeSteps(show);
    var gate = gateError(show, row);
    if (gate) return gate;
    var overrides = show.overrides || (show.overrides = {});
    if (body.reset) {
      delete overrides[step];
    } else {
      var entry = {};
      if (typeof body.prompt === "string" && body.prompt.trim()) entry.prompt = body.prompt.trim();
      if (typeof body.negative === "string" && body.negative.trim()) entry.negative = body.negative.trim();
      var settings = body.settings || {};
      if (typeof settings !== "object" || Array.isArray(settings)) return err("settings must be an object", 400);
      var floatKeys = {};
      (S.info.adjust_fields || []).forEach(function (f) { if (f.float) floatKeys[f.name] = true; });
      var clean = {};
      var badKey = null;
      (S.info.setting_keys || []).forEach(function (k) {
        var v = settings[k];
        if (v === undefined || v === null || v === "") return;
        var n = Number(v);
        if (typeof v === "boolean" || isNaN(n)) { badKey = badKey || k; return; }
        clean[k] = floatKeys[k] ? n : Math.trunc(n);
      });
      if (badKey) return err(badKey + " must be a number", 400);
      if (Object.keys(clean).length) entry.settings = clean;
      if (Object.keys(entry).length) { entry.at = FIXED_AT; overrides[step] = entry; }
      else delete overrides[step];
    }
    return json({ overrides: overrides });
  }

  // ---- chain edits, previews, compile ---------------------------------------
  // A small mirror of depthdriver/core/chain.py apply_edits + flow.py plan():
  // the snapshot carries each type's plan rows (S.info.steps) and the subject's
  // chain_info (base instances, kinds), so the editor's changes rebuild the
  // step list here the same way the backend rebuilds it there.
  var STAGE_LABELS = { idea: "Idea", shape: "Shape", extras: "Extras", make: "Make", finish: "Finish" };
  var STAGE_IDS = Object.keys(STAGE_LABELS);

  function applyEditsDemo(show, edits) {
    var base = (show.chain_info && show.chain_info.base) || [];
    var kinds = {};
    ((show.chain_info && show.chain_info.kinds) || []).forEach(function (k) { kinds[k.id] = k; });
    var work = base.map(function (i) {
      return { inst: clone(i), bypassed: false, own: clone(i.params || {}), link: null };
    });
    var gone = {};
    var problems = [];
    function find(id) { return work.filter(function (w) { return w.inst.id === id; })[0] || null; }
    (edits || []).forEach(function (edit, i) {
      var where = "chain edit " + (i + 1);
      if (!edit || typeof edit !== "object" || Array.isArray(edit)) { problems.push(where + " is not a change"); return; }
      var op = edit.op, sid = edit.step;
      if (["bypass", "remove", "move", "insert", "params", "link", "unlink"].indexOf(op) === -1) {
        problems.push(where + ": '" + op + "' is not a change I know (bypass, remove, move, insert, params, link, unlink)");
        return;
      }
      if (op === "insert") {
        if (sid === "start" || sid === "export") { problems.push(where + ": " + sid + " is always there and cannot be changed"); return; }
        if (typeof sid !== "string" || !/^[a-z0-9][a-z0-9_-]*$/.test(sid)) {
          problems.push(where + ": '" + sid + "' is not a step name I can use (lowercase letters, numbers, - and _)"); return;
        }
        if (find(sid)) { problems.push(where + ": there is already a step '" + sid + "' on this subject"); return; }
        var info = kinds[edit.kind];
        if (!info) { problems.push(where + ": '" + edit.kind + "' is not a step kind I know"); return; }
        var to = edit.to === undefined ? null : edit.to;
        if (to === "start") { problems.push(where + ": steps sit after Start"); return; }
        var target = to !== null ? find(to) : null;
        if (to !== null && !target) { problems.push(where + ": there is no step '" + to + "' to put " + sid + " before"); return; }
        if (edit.stage !== undefined && edit.stage !== null && STAGE_IDS.indexOf(edit.stage) === -1) {
          problems.push(where + ": '" + edit.stage + "' is not a stage (idea, shape, extras, make, finish)"); return;
        }
        var anchor = target || find("export");
        var inst = { id: sid, label: String(edit.label || info.label), stage: edit.stage || anchor.inst.stage, source: "added",
          kind: edit.kind, actions: (info.actions || []).slice(), takes: (info.takes || []).slice(),
          gives: info.gives ? [info.gives] : [], params: {}, brick: null, as: null };
        work.splice(work.indexOf(anchor), 0, { inst: inst, bypassed: false, own: clone(edit.params || {}), link: null });
        delete gone[sid];
        return;
      }
      if (sid === "start" || sid === "export") { problems.push(where + ": " + sid + " is always there and cannot be changed"); return; }
      var w = find(sid);
      if (!w) {
        problems.push(gone[sid] ? where + ": " + sid + " was already taken out"
          : where + ": there is no step '" + sid + "' on a " + show.subject.type);
        return;
      }
      if (op === "bypass") {
        if (w.bypassed) problems.push(where + ": " + sid + " is already switched off");
        else w.bypassed = true;
      } else if (op === "remove") {
        work.splice(work.indexOf(w), 1); gone[sid] = true;
      } else if (op === "move") {
        var mto = edit.to === undefined ? null : edit.to;
        if (mto === "start") problems.push(where + ": steps sit after Start");
        else if (mto !== null && !find(mto)) problems.push(where + ": there is no step '" + mto + "' to move " + sid + " before");
        else if (mto === sid) problems.push(where + ": " + sid + " cannot move before itself");
        else {
          work.splice(work.indexOf(w), 1);
          var at = mto === null ? find("export") : find(mto);
          work.splice(work.indexOf(at), 0, w);
        }
      } else if (op === "params") {
        if (w.link) problems.push(where + ": " + sid + " takes its settings from " + w.link + " — change them there, or unlink " + sid + " first");
        else if (!edit.params || typeof edit.params !== "object" || Array.isArray(edit.params)) problems.push(where + ": settings for " + sid + " must be plain values");
        else w.own = clone(edit.params);
      } else if (op === "link") {
        var other = edit.with;
        if (other === sid) problems.push(where + ": " + sid + " cannot take its settings from itself");
        else if (w.link) problems.push(where + ": " + sid + " already takes its settings from " + w.link + " — unlink it first");
        else {
          var o = find(other);
          if (!o) problems.push(where + ": there is no step '" + other + "' for " + sid + " to take its settings from");
          else if (o.link) problems.push(where + ": " + other + " takes its own settings from " + o.link + " — link " + sid + " to " + o.link + " instead");
          else w.link = other;
        }
      } else if (op === "unlink") {
        if (!w.link) problems.push(where + ": " + sid + " does not take its settings from another step");
        else { w.own = clone(find(w.link).own); w.link = null; }
      }
    });
    return { work: work, problems: problems };
  }

  function planRowDemo(show, work, w) {
    var inst = w.inst;
    var t = ((S.info.steps || {})[show.subject.type] || []).filter(function (r) { return r.id === inst.id; })[0];
    var row;
    if (t) {
      row = clone(t);
    } else {
      var makes = (inst.gives || []).some(function (g) { return ["picture", "mesh", "clip"].indexOf(g) !== -1; });
      row = { id: inst.id, label: inst.label, actions: inst.actions || [], needs: [], group: null,
        open_question: null, fields: [],
        kind: inst.id === "start" ? "start" : inst.id === "export" ? "export" : makes ? "pictures" : "fields" };
    }
    row.label = inst.label;
    row.stage = inst.stage;
    row.stage_label = STAGE_LABELS[inst.stage] || inst.stage;
    row.bypassed = w.bypassed;
    row.source = inst.source;
    row.step_kind = inst.kind || null;
    row.brick = inst.brick || null;
    row.as = inst.as || null;
    row.link = w.link;
    var src = w.link ? work.filter(function (x) { return x.inst.id === w.link; })[0] : null;
    row.params = clone(src ? src.own : w.own);
    return row;
  }

  function rebuildSteps(show, edits) {
    var res = applyEditsDemo(show, edits || []);
    if (res.problems.length) return res.problems[0];
    show.steps = res.work.map(function (w) { return planRowDemo(show, res.work, w); });
    recomputeSteps(show);
    return null;
  }

  function setChain(sid, body) {
    var show = showOf(sid);
    if (!show) return err("no subject " + sid, 404);
    var edits = body.edits;
    if (edits === null || edits === undefined || (Array.isArray(edits) && !edits.length)) {
      delete show.subject.chain;
      if (show.chain_info) show.chain_info.edits = [];
      rebuildSteps(show, []);
      return json(show);
    }
    if (!Array.isArray(edits)) return err("chain edits must be a list of changes", 400);
    var problem = rebuildSteps(show, edits);
    if (problem) return err(problem, 400);
    show.subject.chain = { edits: clone(edits) };
    if (show.chain_info) show.chain_info.edits = clone(edits);
    return json(show);
  }

  function setPreview(sid, body) {
    var show = showOf(sid);
    if (!show) return err("no subject " + sid, 404);
    var doc = show.subject;
    doc.studio = doc.studio || {};
    if (body.on) doc.studio.preview = true;
    else delete doc.studio.preview;
    if (show.chain_info) show.chain_info.preview = !!body.on;
    recomputeSteps(show);
    return json(show);
  }

  function compileChain(sid) {
    var show = showOf(sid);
    if (!show) return err("no subject " + sid, 404);
    var steps = [], ops = [], missing = [];
    (show.steps || []).forEach(function (row) {
      if (row.id === "start" || row.id === "export" || row.bypassed) return;
      var kind = null;
      (row.actions || []).forEach(function (a) {
        if (kind === null) {
          var c = (S.info.commands || {})[a] || {};
          if (c.workflow_kind) kind = c.workflow_kind;
        }
      });
      if (!kind) {
        if ((row.actions || []).length) ops.push({ step: row.id, label: row.label });
        return;
      }
      var pick = ((S.info.registry || {}).picks || {})[kind];
      var setup = pick && ((S.info.registry || {}).setups || {})[pick.id];
      if (!setup || setup.status === "missing") missing.push({ step: row.id, label: row.label, setup: setup ? setup.label : kind });
      else steps.push({ step: row.id, label: row.label, setup: setup.label });
    });
    if (!steps.length) {
      return err("Nothing to put together yet: no step of this chain has a saved workflow. The steps still run one by one.", 400);
    }
    return json({ file: "wip/compiled/" + sid + ".json", steps: steps, ops: ops, missing: missing, simulated: true });
  }

  function saveSection(sid, sec, body) {
    var doc = docOf(sid);
    if (!doc) return err("no subject " + sid, 404);
    if (!doc.sections || !doc.sections[sec]) return err("no section " + sec, 404);
    var show = showOf(sid);
    recomputeSteps(show);
    var row = (show.steps || []).filter(function (s) { return s.id === sec; })[0];
    if (!row) return err("no step " + sec + " on a " + doc.type, 404);
    var gate = gateError(show, row);
    if (gate) return gate;
    if (body.data === undefined || body.data === null || typeof body.data !== "object") return err("data must be an object", 400);
    doc.sections[sec].data = body.data;
    if (sec === "details" && body.name !== undefined && body.name !== null) {
      if (!String(body.name).trim()) return err("name is required", 400);
      doc.name = String(body.name).trim();
    }
    recomputeSteps(showOf(sid));
    return json({ subject: doc, flagged: [] });
  }

  // The real subject page computes links in when reading (a link is stored
  // once); the snapshot holds each subject's page separately, so a link added
  // here is also shown on the other subject's page, under the inverse name.
  function showInverse(targetShow, rel, fromShow) {
    if (!targetShow) return;
    targetShow.links.push({ rel: rel, id: fromShow.subject.id, type: fromShow.subject.type, name: fromShow.subject.name, missing: false });
  }

  function addSubjectLink(sid, body) {
    var show = showOf(sid);
    if (!show) return err("no subject " + sid, 404);
    var to = String(body.to || "");
    var target = S.shows[to];
    if (!target) return err("no subject " + to, 400);
    var link = { rel: String(body.rel || ""), id: to, type: target.subject.type, name: target.subject.name };
    show.subject.links.push(link);
    show.links.push(Object.assign({}, link, { missing: false }));
    showInverse(target, link.rel, show);
    return json({ subject: show.subject });
  }

  function markSubject(sid, body) {
    var doc = docOf(sid);
    if (!doc) return err("no subject " + sid, 404);
    var reason = String(body.reason || "").trim();
    if (!reason) return err("reason is required", 400);
    doc.dirty = doc.dirty || { hard: [], soft: [] };
    // The store's hard flags are plain reason strings, deduplicated.
    if (doc.dirty.hard.indexOf(reason) === -1) doc.dirty.hard.push(reason);
    return json({ subject: doc });
  }

  function clearFlag(sid, body) {
    var doc = docOf(sid);
    if (!doc) return err("no subject " + sid, 404);
    if (body.kind !== "hard" && body.kind !== "soft") return err("kind is hard or soft", 400);
    var reason = String(body.reason || "");
    doc.dirty = doc.dirty || { hard: [], soft: [] };
    if (body.kind === "hard") {
      // An empty reason clears nothing on the hard side.
      if (reason) doc.dirty.hard = doc.dirty.hard.filter(function (r) { return r !== reason; });
    } else if (body.all || !reason) {
      doc.dirty.soft = [];
    } else {
      doc.dirty.soft = (doc.dirty.soft || []).filter(function (f) { return f.reason !== reason; });
    }
    return json({ subject: doc });
  }

  function setReference(sid, body) {
    var doc = docOf(sid);
    if (!doc) return err("no subject " + sid, 404);
    var kind = body.kind;
    var ref = { kind: kind, at: FIXED_AT };
    if (kind === "upload") {
      var name = String(body.filename || "reference.png").replace(/[^A-Za-z0-9._-]+/g, "-")
        .replace(/^[-.]+|[-.]+$/g, "") || "reference.png";
      if (!/\.(png|jpe?g|webp)$/i.test(name)) return err("upload a png, jpg or webp", 400);
      var data = String(body.data || "");
      if (!/^[A-Za-z0-9+/]*={0,2}$/.test(data.replace(/\s/g, ""))) return err("upload data is not base64", 400);
      var rawLen = 0;
      try { rawLen = window.atob(data).length; } catch (e) { return err("upload data is not base64", 400); }
      if (!rawLen || rawLen > 25 * 1024 * 1024) return err("upload is empty or over 25 MB", 400);
      ref.path = "wip/ref/" + sid + "/" + name;
    } else if (kind === "url" || kind === "post") {
      var value = String(body.value || "").trim();
      var u = null;
      try { u = new URL(value); } catch (e) { /* not a link at all */ }
      if (!u || (u.protocol !== "http:" && u.protocol !== "https:") || !u.host) {
        return err("enter a full http(s) link", 400);
      }
      if (kind === "post" && (["x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"]
          .indexOf(u.hostname.toLowerCase()) === -1 || u.pathname.indexOf("/status/") === -1)) {
        return err("a post link looks like https://x.com/NAME/status/ID", 400);
      }
      ref.url = value;
    } else {
      return err("kind is upload, url or post", 400);
    }
    doc.studio = doc.studio || {};
    doc.studio.reference = ref;
    recomputeSteps(showOf(sid));
    return json({ reference: ref });
  }

  function setStillState(sid, body) {
    var show = showOf(sid);
    if (!show) return err("no subject " + sid, 404);
    var rel = String(body.path || "");
    var state = body.state;
    if (["approved", "rejected", "pending", "hidden"].indexOf(state) === -1) {
      return err("state is approved, rejected, pending or hidden", 400);
    }
    var still = (show.stills || []).filter(function (s) { return s.path === rel; })[0];
    if (!still) return err("no such still on this subject", 404);
    recomputeSteps(show);
    var stepRow = function (id) {
      return (show.steps || []).filter(function (s) { return s.id === id; })[0];
    };
    if (body.step) {
      var target = stepRow(body.step);
      if (!target) return err("no step " + body.step + " on a " + show.subject.type, 404);
      var holds = target.kind === "pictures" ||
        (still.kind === "sound" && (target.actions || []).indexOf("sound") !== -1);
      if (!holds) {
        return err(target.label + " does not hold " + (still.kind === "sound" ? "sounds" : "pictures") + ".", 400);
      }
      var gateT = gateError(show, target);
      if (gateT) return gateT;
    }
    if (still.step) {
      var current = stepRow(still.step);
      if (!current) return err("no step " + still.step + " on a " + show.subject.type, 404);
      var gateC = gateError(show, current);
      if (gateC) return gateC;
    }
    var hasView = body.view !== undefined && body.view !== null && body.view !== "";
    var view = hasView ? normalizeView(body.view) : null;
    if (hasView && !view) return err("view is front, side, back or other", 400);
    var doc = show.subject;
    var key = still.kept_from || rel;
    // The registry is the record's own `pictures` block (#1951): the
    // entry holding this file, created on the spot when judging a file
    // the scan only ever listed — the way the backend registers it.
    var pics = doc.pictures || (doc.pictures = {});
    var entry = null;
    Object.keys(pics).forEach(function (id) {
      var e = pics[id];
      if (e && (e.file === key || e.kept === key)) entry = e;
    });
    if (!entry) {
      entry = { id: "demo-" + key, subject: sid, file: key, at: FIXED_AT };
      pics[entry.id] = entry;
    }
    var old = entry;
    entry.state = state;
    entry.state_at = FIXED_AT;
    if (view || old.view) entry.view = view || old.view;
    if (body.step || old.step) entry.step = body.step || old.step;
    if (state === "approved") {
      // The backend copies the file beside the subject's record; the
      // demo names the place it would land.
      entry.kept = old.kept || ("subjects/" + doc.type + "/" + sid + "/" + key.split("/").pop());
    } else if (old.kept) {
      entry.kept = null;
    }
    still.state = state;
    if (entry.view) still.view = entry.view;
    if (entry.step) still.step = entry.step;
    recomputeSteps(show);
    return json({ path: rel, state: state, view: entry.view || inferView(rel), kept: entry.kept || null });
  }

  var TOKEN_VIEWS = { front: "front", side: "side", left: "side", right: "side", back: "back" };
  function normalizeView(value) {
    var v = String(value).toLowerCase().trim();
    return TOKEN_VIEWS[v] || (["front", "side", "back", "other"].indexOf(v) !== -1 ? v : null);
  }
  function inferView(path) {
    var stem = String(path || "").split("/").pop().replace(/\.[^.]*$/, "").toLowerCase().replace(/_/g, "-");
    var found = {};
    stem.split(/-+/).forEach(function (tok) { if (TOKEN_VIEWS[tok]) found[TOKEN_VIEWS[tok]] = true; });
    var keys = Object.keys(found);
    return keys.length === 1 ? keys[0] : null;
  }

  // ---- game data -----------------------------------------------------------
  // Tag suggestions mirror the practice fake in depthdriver/data/suggest.py
  // exactly (same stopwords, same order), so the demo shows what practice mode shows.
  var TAG_STOPWORDS = { the: 1, a: 1, an: 1, and: 1, or: 1, of: 1, to: 1, in: 1, on: 1, is: 1, it: 1, its: 1, with: 1, without: 1, from: 1, by: 1, at: 1, as: 1, was: 1, were: 1, are: 1, be: 1, has: 1, have: 1, had: 1, this: 1, that: 1, these: 1, those: 1, one: 1, all: 1 };
  function tagSuggestions(type, sid) {
    var doc = docOf(sid);
    if (!doc || doc.type !== type) return { suggestions: [], tags: [] };
    var existing = (doc.facets && doc.facets.tags) || [];
    var seen = {}, words = [];
    existing.forEach(function (t) { seen[String(t).toLowerCase()] = 1; });
    function take(text) {
      String(text || "").toLowerCase().match(/[a-z0-9]+(?:-[a-z0-9]+)?/g)?.forEach(function (w) {
        if (w.length < 3 || TAG_STOPWORDS[w] || seen[w]) return;
        seen[w] = 1; words.push(w);
      });
    }
    function facetText(d) {
      var parts = [];
      Object.keys(d.facets || {}).forEach(function (k) {
        if (k === "tags") return;
        var v = d.facets[k];
        if (typeof v === "string") parts.push(v);
        else if (Array.isArray(v)) v.forEach(function (x) { if (typeof x === "string") parts.push(x); });
        else if (v && typeof v === "object") Object.keys(v).forEach(function (kk) { if (typeof v[kk] === "string") parts.push(v[kk]); });
      });
      return parts.join("\n");
    }
    take(doc.name);
    take(facetText(doc));
    (doc.links || []).forEach(function (l) {
      var other = docOf(l.id);
      if (!other) return;
      take(other.name);
      ((other.facets && other.facets.tags) || []).forEach(take);
    });
    // Neighbours linked in are in the snapshot's graph rows, not this doc's links.
    Object.keys(S.shows || {}).forEach(function (oid) {
      var other = docOf(oid);
      if (!other || oid === sid) return;
      if ((other.links || []).some(function (l) { return l.id === sid; })) {
        take(other.name);
        ((other.facets && other.facets.tags) || []).forEach(take);
      }
    });
    var fresh = words.filter(function (w) { return existing.indexOf(w) < 0; }).slice(0, 8);
    return { suggestions: fresh, tags: existing };
  }

  function setDataField(type, sid, body) {
    var doc = docOf(sid);
    if (!doc || doc.type !== type) return err("no subject " + sid, 404);
    var path = String(body.path || "");
    if (!path) return err("path is required", 400);
    doc.facets = doc.facets || {};
    var parts = path.split(".");
    var target = doc.facets;
    for (var i = 0; i < parts.length - 1; i++) {
      target = target[parts[i]] || (target[parts[i]] = {});
    }
    var key = parts[parts.length - 1];
    var old = target[key];
    target[key] = body.value;
    // A description or lore change on a type that opted in (flag_linked in
    // the type file, carried in type_meta) flags the subjects linked to
    // this one, in either direction — the demo mirror of the data layer.
    var flagged = [];
    var meta = (S.info.type_meta || {})[type] || {};
    if (meta.flag_linked && (key === "description" || key === "lore") && JSON.stringify(old) !== JSON.stringify(body.value)) {
      var linked = {};
      (doc.links || []).forEach(function (l) { linked[l.id] = true; });
      Object.keys(S.shows).forEach(function (oid) {
        var other = docOf(oid);
        if (other && oid !== sid && (other.links || []).some(function (l) { return l.id === sid; })) linked[oid] = true;
      });
      Object.keys(linked).sort().forEach(function (oid) {
        var other = docOf(oid);
        if (!other) return;
        other.dirty = other.dirty || { hard: [], soft: [] };
        other.dirty.soft = other.dirty.soft || [];
        var reason = "linked " + sid + " changed";
        var soft = other.dirty.soft.filter(function (f) { return f.source === sid; });
        if (!soft.length) {
          var flag = { reason: reason, source: sid, at: FIXED_AT };
          other.dirty.soft.push(flag);
          soft = [flag];
        }
        flagged.push({ id: oid, type: other.type, name: other.name, soft: soft });
      });
    }
    recomputeSteps(showOf(sid));
    return json({ subject: doc, flagged: flagged });
  }

  function addDataLink(type, sid, body) {
    var show = showOf(sid);
    if (!show || show.subject.type !== type) return err("no subject " + sid, 404);
    var rel = String(body.rel || "");
    var target = String(body.target || "");
    var bits = target.split("/");
    var other = S.shows[bits[1]];
    if (!rel || !other) return err("pick a relation and a subject to link to", 400);
    var link = { rel: rel, id: bits[1], type: bits[0], name: other.subject.name, props: body.props || {} };
    show.subject.links.push(link);
    show.links.push(Object.assign({}, link, { missing: false }));
    var relRow = (show.relations || []).filter(function (r) { return r.id === rel; })[0];
    showInverse(other, (relRow && relRow.inverse) || rel, show);
    return json({ subject: show.subject });
  }

  function uploadLore(body) {
    var filename = String(body.filename || "");
    if (!/\.md$/i.test(filename)) return err("upload a markdown file (.md)", 400);
    var text = "";
    try { text = decodeURIComponent(escape(window.atob(String(body.data || "")))); } catch (e) { return err("upload data is not base64", 400); }
    if (!text || text.length > 1024 * 1024) return err("upload is empty or over 1 MB", 400);
    var name = (String(body.name || "").trim()) || filename.replace(/\.md$/i, "");
    var template = S.shows["sim-lore"];
    if (!template) return err("no lore type in this demo", 400);
    var show = clone(template);
    var id = slug(name);
    var n = 2;
    while (S.shows[id]) { id = slug(name) + "-" + (n++); }
    var doc = show.subject;
    doc.id = id;
    doc.name = name;
    doc.facets = { lore: text, tags: [] };
    doc.links = [];
    doc.dirty = { hard: [], soft: [] };
    doc.exported_at = null;
    doc.studio = { schema: "dd.studio/1", history: [], steps: {}, overrides: {} };
    doc.pictures = {};
    show.links = [];
    show.stills = [];
    show.reviews = [];
    show.steps = freshSteps(template.steps);
    show.overrides = {};
    show.source_file = null;
    delete doc.chain;
    delete show.scenario_label;
    if (show.chain_info) show.chain_info = Object.assign({}, show.chain_info, { edits: [], preview: false });
    S.shows[id] = show;
    S.subjects.push({ id: id, type: "lore", name: name });
    return json({ subject: doc });
  }

  function serveFile(path) {
    if (!path || path.indexOf("files/") !== 0) return err("no file " + path, 404);
    return realFetch(path);
  }

  // ---- marks, build list, verify -------------------------------------------
  function setMark(body) {
    var scope = String(body.scope || "");
    var key = String(body.key || "");
    var state = body.state || null;
    if (SCOPES.indexOf(scope) === -1) return err("scope is workflows, actions, steps, kinds or instances", 400);
    if (!key) return err("key is required", 400);
    if (state !== null && STATES.indexOf(state) === -1) return err("state is working, broken or untested", 400);
    if (scope === "steps" && state !== null && state !== "untested") return err("steps take notes only", 400);
    var note = String(body.note || "").trim();
    if (state === null && !note) return err("give a state or a note", 400);
    var rows = S.marks[scope] || (S.marks[scope] = {});
    var row = clone(rows[key] || {});
    if (state === "untested") {
      delete row.state; delete row.at; delete row.by;
    } else if (state) {
      row.state = state;
      row.at = FIXED_AT;
      // A re-mark with no name is not the previous author's claim: the
      // backend drops the by-line, and the demo's host is unnamed.
      delete row.by;
    }
    if (note) {
      row.notes = (row.notes || []).concat([{ at: FIXED_AT, text: note }]);
    }
    rows[key] = row;
    return json({ scope: scope, key: key, row: row, marks: S.marks });
  }

  function deleteNote(body) {
    var scope = String(body.scope || "");
    var key = String(body.key || "");
    if (SCOPES.indexOf(scope) === -1) return err("scope is workflows, actions, steps, kinds or instances", 400);
    var rows = S.marks[scope] || {};
    var row = clone(rows[key] || {});
    var notes = row.notes || [];
    var index = parseInt(body.index, 10);
    if (isNaN(index) || index < 0 || index >= notes.length) return err("no such note", 400);
    notes.splice(index, 1);
    row.notes = notes;
    rows[key] = row;
    return json({ scope: scope, key: key, row: row, marks: S.marks });
  }

  // The Build list, re-bucketed from the snapshot rows by the current marks:
  // a row moves when its mark changes, so marking something Working or Broken
  // moves it on the page, like the real studio. The unwired, bricks, seams,
  // decide and spec sections never depend on marks, so they stay as
  // snapshotted.
  function buildList() {
    var snap = S.build;
    var counts = { working: 0, broken: 0, unmarked: 0, missing: 0, unwired: 0 };
    var broken = [];
    var untested = [];
    var missing = [];
    var notes = [];
    var seen = {};
    function stateOf(row) { return markState(row.scope, row.key); }
    function noteRow(row, mark) {
      return Object.assign({}, row, { state: mark.state || "untested", notes: mark.notes || [] });
    }
    // Workflow rows: the snapshot's unmarked + missing sections hold them all.
    ["unmarked", "missing"].forEach(function (secId) {
      (snap.sections.filter(function (s) { return s.id === secId; })[0] || { rows: [] }).rows.forEach(function (row) {
        var state = stateOf(row);
        var setup = (S.info.registry.setups || {})[row.key] || {};
        if (state === "broken") { broken.push(Object.assign({}, row, { state: "broken", notes: noteRow(row, (S.marks.workflows || {})[row.key] || {}).notes })); }
        else if (state === "working") { counts.working++; }
        else if (setup.status === "missing") { missing.push(row); }
        else { untested.push(row); }
        seen[row.scope + "/" + row.key] = true;
      });
    });
    // Broken rows the snapshot already holds (actions, kinds, instances).
    (snap.sections.filter(function (s) { return s.id === "broken"; })[0] || { rows: [] }).rows.forEach(function (row) {
      if (stateOf(row) === "broken") { broken.push(row); seen[row.scope + "/" + row.key] = true; }
    });
    // Any mark the demo made that the snapshot has no row for.
    SCOPES.forEach(function (scope) {
      Object.keys(S.marks[scope] || {}).forEach(function (key) {
        var mark = S.marks[scope][key];
        var id = scope + "/" + key;
        if (seen[id]) return;
        if (mark.state === "working") { counts.working++; return; }
        if (mark.state === "broken") {
          broken.push({ kind: scope === "workflows" ? "workflow" : scope === "actions" ? "action" : "kind",
            label: key, scope: scope, key: key, state: "broken", notes: mark.notes || [] });
          seen[id] = true;
        }
      });
    });
    // Notes on rows that are not Broken.
    SCOPES.forEach(function (scope) {
      Object.keys(S.marks[scope] || {}).forEach(function (key) {
        var mark = S.marks[scope][key];
        if (!mark.notes || !mark.notes.length || mark.state === "broken") return;
        var snapRow = null;
        snap.sections.forEach(function (sec) {
          (sec.rows || []).forEach(function (r) { if (r.scope === scope && r.key === key) snapRow = r; });
        });
        notes.push(noteRow(snapRow || { kind: scope, label: key, scope: scope, key: key }, mark));
      });
    });
    counts.broken = broken.length;
    counts.unmarked = untested.length;
    counts.missing = missing.length;
    counts.unwired = ((snap.counts || {}).unwired) || 0;
    counts.bricks = ((snap.counts || {}).bricks) || 0;
    // The hardware subgroups, recomputed for the re-bucketed sections (the
    // snapshot's other sections keep the groups they were built with).
    var NEEDS_TITLES = { none: "No hardware needed", gpu: "Needs a GPU / ComfyUI" };
    function groupsOf(rows) {
      return ["none", "gpu"].filter(function (n) {
        return rows.some(function (r) { return (r.needs === "gpu" ? "gpu" : "none") === n; });
      }).map(function (n) {
        return { needs: n, title: NEEDS_TITLES[n], rows: rows.filter(function (r) { return (r.needs === "gpu" ? "gpu" : "none") === n; }) };
      });
    }
    var sections = snap.sections.map(function (sec) {
      if (sec.id === "broken") return Object.assign({}, sec, { rows: broken, groups: groupsOf(broken) });
      if (sec.id === "unmarked") return Object.assign({}, sec, { rows: untested, groups: groupsOf(untested) });
      if (sec.id === "missing") return Object.assign({}, sec, { rows: missing, groups: groupsOf(missing) });
      if (sec.id === "notes") return Object.assign({}, sec, { rows: notes, groups: groupsOf(notes) });
      return sec;
    });
    return { path: snap.path, markdown: snap.markdown, current: true, marks: S.marks, counts: counts, sections: sections };
  }

  // Recipes (display-level mirror of the real routes): the snapshot holds
  // every type/step's recipe read; a save keeps the demo's copy, drops the
  // created recipe's row from the Build snapshot, and refuses the two
  // faults a mirror can see in words — the real save path (the backend's
  // recipe loading, with the full schema and ops checks) is what the unit
  // tests and the studio e2e exercise.
  function recipeView(type, step) {
    var r = (S.recipes || {})[type + "/" + step];
    if (!r) return err("This game has no step " + type + "/" + step + ".", 404);
    return json({ recipe: r });
  }

  function recipeSave(type, step, body) {
    var key = type + "/" + step;
    var r = (S.recipes || {})[key];
    if (!r) return err("This game has no step " + type + "/" + step + ".", 404);
    var text = (body && body.text) || "";
    if (!text.trim()) return err("The recipe is empty — there is nothing to save.", 400);
    var problems = [];
    if (!/^schema:\s*dd\.recipe\/1\s*$/m.test(text)) problems.push("recipes/" + key + ".yaml: schema should be \"dd.recipe/1\"");
    var pm = text.match(/^prompt:\s*(.+)$/m);
    if (!pm || !pm[1].trim() || pm[1].trim() === '""') problems.push("recipes/" + key + ".yaml: prompt is required");
    if (problems.length) return err("This recipe cannot be saved:\n" + problems.map(function (p) { return "- " + p; }).join("\n"), 400);
    var nm = text.match(/^negative:\s*(.+)$/m);
    var unq = function (v) { v = (v || "").trim(); return (v.startsWith('"') && v.endsWith('"')) ? v.slice(1, -1) : v; };
    var was = r.exists;
    r.exists = true;
    r.text = text;
    r.prompt = unq(pm[1]);
    r.negative = nm ? unq(nm[1]) : "";
    if (!was) {
      (S.build.sections || []).forEach(function (sec) {
        sec.rows = (sec.rows || []).filter(function (row) { return !(row.kind === "recipe" && row.type === type && row.step === step); });
        (sec.groups || []).forEach(function (g) {
          g.rows = (g.rows || []).filter(function (row) { return !(row.kind === "recipe" && row.type === type && row.step === step); });
        });
      });
    }
    return json({ recipe: r, build: buildList(), text: text });
  }

  // Verify, recomputed from the snapshot's pending rows by the current marks:
  // a row leaves the list once it is marked Working or Broken.
  function verifyList() {
    var snap = S.verify;
    var pending = (snap.pending || []).filter(function (row) {
      return markState(row.scope, row.key) !== "working" && markState(row.scope, row.key) !== "broken";
    });
    var checked = snap.total - pending.length;
    // Group progress rides the same recomputation: a group's total is the
    // snapshot's, and its marked count is what is no longer pending in it.
    var groups = {};
    Object.keys(snap.groups || {}).forEach(function (name) {
      groups[name] = { marked: snap.groups[name].marked, total: snap.groups[name].total };
    });
    var pendingByGroup = {};
    pending.forEach(function (row) { pendingByGroup[row.group] = (pendingByGroup[row.group] || 0) + 1; });
    Object.keys(groups).forEach(function (name) {
      groups[name].marked = groups[name].total - (pendingByGroup[name] || 0);
    });
    return { checked: checked, pending: pending, total: snap.total, plan: snap.plan || [],
      groups: groups,
      notProven: snap.notProven || [],
      new_reports: (S.feedback.reports || []).filter(function (r) { return r.state === "new"; }).length };
  }

  // ---- models and style lock ------------------------------------------------
  function setModel(body) {
    var kind = String(body.kind || "");
    var wid = String(body.workflow || "") || null;
    var kinds = Object.keys((S.info.registry.setups || {})).map(function (id) { return S.info.registry.setups[id].kind; });
    if (kinds.indexOf(kind) === -1 && Object.keys(S.info.registry.picks || {}).indexOf(kind) === -1) {
      return err("unknown model kind " + JSON.stringify(kind), 400);
    }
    if (wid !== null) {
      var setup = (S.info.registry.setups || {})[wid];
      if (!setup) return err("no model setup " + JSON.stringify(wid), 400);
      if (setup.kind !== kind) return err(setup.label + " makes " + setup.kind + ", not " + kind, 400);
      S.info.registry.picks[kind] = { id: wid, by: "demo" };
    } else {
      delete S.info.registry.picks[kind];
    }
    return json({ registry: S.info.registry });
  }

  function setStyleLoras(body) {
    var loras = body.loras;
    if (!Array.isArray(loras)) return err("loras must be a list", 400);
    for (var i = 0; i < loras.length; i++) {
      var l = loras[i] || {};
      if (typeof l.name !== "string" || !l.name.trim()) return err("each LoRA needs a file name", 400);
      if (typeof l.strength !== "number" || l.strength < 0 || l.strength > 1) {
        return err("strength is 0 to 1", 400);
      }
      loras[i] = { name: l.name.trim(), strength: l.strength };
    }
    S.info.registry.loras = loras;
    return json({ registry: S.info.registry });
  }

  function setPack(body) {
    var ref = body.pack || null;
    if (!ref) {
      S.info.registry.pack = null;
      return json({ registry: S.info.registry });
    }
    var found = (S.info.registry.packs.packs || []).filter(function (p) { return p.id + "@" + p.version === ref; });
    if (!found.length) return err("no pack " + JSON.stringify(ref) + " — see the packs DepthDriver can list", 400);
    S.info.registry.pack = found[0];
    return json({ registry: S.info.registry });
  }

  // ---- feedback --------------------------------------------------------------
  function feedbackList() {
    var reports = (S.feedback.reports || []).slice().sort(function (a, b) {
      return String(b.at || "").localeCompare(String(a.at || "")) || String(b.id).localeCompare(String(a.id));
    });
    var misses = {};
    reports.forEach(function (r) {
      if (r.kind !== "checker-miss") return;
      var trait = (r.trait || "not listed").trim() || "not listed";
      misses[trait] = (misses[trait] || 0) + 1;
    });
    return { reports: reports,
      new: reports.filter(function (r) { return r.state === "new"; }).length,
      checker_misses: Object.keys(misses).sort(function (a, b) { return misses[b] - misses[a] || (a < b ? -1 : 1); })
        .map(function (t) { return { trait: t, count: misses[t] }; }) };
  }

  function feedbackWhere(loc) {
    var parts = [];
    if (loc.subject_id) {
      var doc = docOf(loc.subject_id);
      if (doc) {
        parts.push(doc.name || loc.subject_id);
        if (loc.step_id) {
          var steps = (S.info.steps || {})[doc.type] || [];
          var step = steps.filter(function (s) { return s.id === loc.step_id; })[0];
          if (step) parts.push(step.label);
        }
      }
    }
    if (loc.action) parts.push(((S.info.action_labels || {})[loc.action]) || loc.action);
    if (parts.length) return parts.join(" › ");
    return { "": "Home", "/": "Home", "/coverage": "Coverage", "/build": "Build", "/verify": "Verify", "/smoke": "Smoke", "/jobs": "Jobs", "/feedback": "Feedback" }[loc.route || ""] || "the studio";
  }

  function fileFeedback(body) {
    var kind = String(body.kind || "");
    if (FEEDBACK_KINDS.indexOf(kind) === -1) return err("pick Gap, Bug, Feedback or Checker miss", 400);
    var words = String(body.words || "").trim();
    if (!words) return err("write what is wrong first", 400);
    if (words.length > 2000) return err("keep it under 2000 characters", 400);
    var trait = String(body.trait || "").trim();
    var checkerSaid = String(body.checker_said || "").trim();
    if (kind === "checker-miss") {
      if (!trait) return err("say which trait the checker got wrong first", 400);
      if (trait.length > 200) return err("keep the trait under 200 characters", 400);
      if (checkerSaid.length > 500) return err("keep what the checker said under 500 characters", 400);
    } else {
      trait = "";
      checkerSaid = "";
    }
    var location = body.location || {};
    if (typeof location !== "object") return err("location must be an object", 400);
    var loc = {};
    ["route", "view", "subject_id", "subject_type", "step_id", "action", "job_id", "image"].forEach(function (k) {
      if (location[k] !== undefined && location[k] !== null && String(location[k]).trim()) loc[k] = String(location[k]).trim();
    });
    if (loc.subject_id && !docOf(loc.subject_id)) return err("no subject " + loc.subject_id, 400);
    var record = { schema: "dd.feedback/1", id: hexId(4), kind: kind, words: words,
      trait: trait || null, checker_said: checkerSaid || null,
      where: feedbackWhere(loc), location: loc,
      simulated: true, game: S.info.game,
      by: null, at: FIXED_AT, state: "new", seen_by: null, seen_at: null };
    S.feedback.reports = [record].concat(S.feedback.reports || []);
    return json({ report: record });
  }

  function feedbackSeen(rid) {
    var report = (S.feedback.reports || []).filter(function (r) { return r.id === rid; })[0];
    if (!report) return err("no such report", 404);
    if (report.state !== "seen") {
      report.state = "seen";
      report.seen_by = null;
      report.seen_at = FIXED_AT;
    }
    return json({ report: report });
  }

  // ---- jobs ------------------------------------------------------------------
  function jobRow(job) {
    var v = clone(job);
    delete v.events;
    return v;
  }

  function jobViewData(job, since) {
    var v = clone(job);
    v.events = (job.events || []).filter(function (e) { return e.seq > since; });
    v.last_seq = job.events.length;
    v.ask = computeAsk(job);
    if (job.status !== "queued" && job.status !== "running") v.pictures = jobPictures(job);
    return v;
  }

  function computeAsk(job) {
    if (["done", "failed", "error"].indexOf(job.status) === -1) return false;
    if (job.answer) return false;
    var about = job.ask_about || {};
    var keys = [];
    if (about.action) keys.push(["actions", about.action]);
    if (about.workflow) keys.push(["workflows", about.workflow]);
    if (!keys.length) return false;
    return keys.some(function (pair) { return markState(pair[0], pair[1]) !== "working"; });
  }

  function reviewForImage(sid, path) {
    var show = showOf(sid);
    if (!show) return null;
    return (show.reviews || []).filter(function (r) { return r.image === path; })[0] || null;
  }

  function jobPictures(job) {
    var paths = [];
    ((job.result || {}).added || []).forEach(function (row) {
      var p = row && row.path;
      if (p && /\.(png|jpg|jpeg|webp)$/i.test(p) && paths.indexOf(p) === -1) paths.push(p);
    });
    var acted = job.args && job.args.image;
    if (acted && /\.(png|jpg|jpeg|webp)$/i.test(String(acted)) && paths.indexOf(String(acted)) === -1) paths.push(String(acted));
    return paths.map(function (p) {
      var review = job.subject ? reviewForImage(job.subject, p) : null;
      var show = job.subject ? showOf(job.subject) : null;
      var still = show && (show.stills || []).filter(function (s) { return s.path === p; })[0];
      // The picture's judgement state rides along, as the real backend's
      // job_pictures carries it (#518): the job screen counts what is
      // left to judge from this.
      return { path: p, mtime: 0, state: (still && still.state) || "pending",
               checks: (review && review.checks) || [], clauses: (review && review.clauses) || {} };
    });
  }

  function poolStills(sid, n) {
    var pool = (S.files.stills || []).filter(function (p) { return p.subject === sid; });
    if (!pool.length) pool = S.files.stills || [];
    var out = [];
    for (var i = 0; i < n; i++) out.push(pool[(poolCursor + i) % pool.length]);
    poolCursor += n;
    return out;
  }

  function addStill(sid, entry, job, extra) {
    var show = showOf(sid);
    if (!show) return null;
    var row = { path: entry.path, cmd: job.cmd, job: job.id, args: job.args, at: FIXED_AT,
      simulated: true, step: job.step || null, seed: entry.seed, settings: {},
      kind: "still", mtime: 0, size: entry.size || 0, state: "pending", kept: null,
      view: entry.view || "front", view_set: false };
    if (extra) Object.assign(row, extra);
    if (!show.stills.some(function (s) { return s.path === row.path; })) show.stills.push(row);
    return row;
  }

  function addMesh(sid, job) {
    var show = showOf(sid);
    if (!show) return null;
    var row = { path: S.files.glb, cmd: job.cmd, job: job.id, args: job.args, at: FIXED_AT,
      simulated: true, step: job.step || null, kind: "mesh", mtime: 0, size: 0,
      state: "pending", kept: null, view: "front", view_set: false };
    if (!show.stills.some(function (s) { return s.path === row.path; })) show.stills.push(row);
    return row;
  }

  // What a finished job returns, and what it leaves on the subject — the same
  // shapes as the practice-mode backend, with the demo picture pool standing
  // in for generated files.
  function jobResult(job) {
    var sid = job.subject;
    var cmd = job.cmd;
    var show = sid ? showOf(sid) : null;
    function stills(n) {
      return poolStills(sid, n).map(function (entry) { return addStill(sid, entry, job); });
    }
    function usedOf(added) {
      return added.map(function (row) { return { path: row.path, seed: row.seed, settings: row.settings || {} }; });
    }
    switch (cmd) {
      case "generate": {
        var made = stills(2);
        return { ok: true, added: made, used: usedOf(made), tuned: false, simulated: true };
      }
      case "tune": {
        var tuned = stills(2);
        var review = show && show.reviews[0];
        return { ok: true, verdict: "pass", turns: 2, review: review ? review.path : null,
          seed: tuned.length ? tuned[0].seed : 0, used: usedOf(tuned), added: tuned, simulated: true };
      }
      case "variant":
      case "icon":
      case "tile":
      case "pixel":
      case "frame": {
        var one = stills(1);
        return { ok: true, added: one, used: usedOf(one), simulated: true };
      }
      case "overlay": {
        var four = stills(4);
        return { ok: true, added: four, simulated: true };
      }
      case "keyframes": {
        var keys = stills(3).map(function (row, i) { row.clip = job.args.clip; return row; });
        return { ok: true, clip: job.args.clip, added: keys, simulated: true };
      }
      case "animate":
      case "flatanim": {
        var clip = stills(1).map(function (row) { row.clip = job.args.clip || "play"; row.kind = "clip"; return row; });
        return { ok: true, clip: job.args.clip || "play", added: clip, simulated: true };
      }
      case "smooth":
      case "body": {
        var mesh = addMesh(sid, job);
        var views = stills(1);
        return { ok: true, glb: S.files.glb, verts: 3024, added: [mesh].concat(views), simulated: true };
      }
      case "edit": {
        var edited = stills(1);
        var glb = addMesh(sid, job);
        return { ok: true, still: edited[0].path, glb: S.files.glb, text: job.args.text || null,
          added: edited.concat([glb]), simulated: true };
      }
      case "review": {
        var rev = show && show.reviews[0];
        return { ok: true, verdict: "pass", failed: [], review: rev ? rev.path : null, simulated: true };
      }
      case "correct": {
        var failed = [];
        if (job.args.from && show) {
          var rev2 = (show.reviews || []).filter(function (r) { return r.path === job.args.from; })[0];
          if (rev2) failed = (rev2.checks || []).filter(function (c) { return c.pass === false || c.ok === false; }).map(function (c) { return c.id || c.check || ""; }).filter(Boolean);
        }
        return { ok: true, action: failed.length ? "prompt" : "pass", failed: failed,
          out: "wip/gen/demo-correct.json", simulated: true };
      }
      case "proportion":
        return { ok: true, target: job.args.image || job.args.glb || null,
          measures: { height: 1.8, head: 0.24, shoulders: 0.42 }, simulated: true };
      case "mesh":
        return { ok: true, glb: job.args.glb || null, verts: 3024, bands: { ok: true }, simulated: true };
      case "rig":
      case "i2v":
        return { ok: true, simulated: true, summary: "not-run" };
      case "sound": {
        var wav = { path: S.files.wav, cmd: job.cmd, job: job.id, args: job.args, at: FIXED_AT,
          simulated: true, step: job.step || null, kind: "sound", mtime: 0, size: 0,
          state: "pending", kept: null, view: "front", view_set: false };
        if (show && !show.stills.some(function (s) { return s.path === wav.path; })) show.stills.push(wav);
        return { ok: true, cue: job.args.cue, placeholder: true, added: [wav], simulated: true };
      }
      case "wang":
        return { ok: true, kind: job.args.kind || "wang-corner-16",
          tiles: 16, columns: 4, size: job.args.size || 128, layout: job.args.layout || "sheet",
          added: [{ path: S.files.wang_sheet, cmd: job.cmd, job: job.id, args: job.args, at: FIXED_AT,
            simulated: true, step: job.step || null, kind: "still", mtime: 0, size: 0,
            state: "pending", kept: null, view: "front", view_set: false },
            { path: S.files.wang_preview, cmd: job.cmd, job: job.id, args: job.args, at: FIXED_AT,
            simulated: true, step: job.step || null, kind: "still", mtime: 0, size: 0,
            state: "pending", kept: null, view: "front", view_set: false }], simulated: true };
      case "sheet":
        return { ok: true, frames: {}, simulated: true };
      case "reference": {
        var refStill = stills(1);
        if (show) {
          var ref = (show.subject.studio || {}).reference || {};
          ref.ingest = { image: refStill[0].path,
            description: "(simulated) One figure, full body, three-quarter view, long dark hair, light armor.",
            base: ["(simulated) slightly longer legs than the base body", "(simulated) narrower shoulders"],
            traits: ["hair: long, dark", "eyes: green", "outfit: light armor, belt pouches"], simulated: true };
        }
        return { ok: true, image: refStill[0].path, description: ref.ingest.description,
          base: ref.ingest.base, traits: ref.ingest.traits, added: refStill, simulated: true };
      }
      case "preview": {
        var prev = stills(1);
        return { ok: true, added: prev, simulated: true };
      }
      case "export": {
        if (show) {
          var steps = show.steps || [];
          var exp = steps.filter(function (s) { return s.id === "export"; })[0];
          if (exp) exp.status = "done";
          show.subject.exported_at = FIXED_AT;
        }
        return { ok: true, export: "export/demo.json", areas: ["hero"], exported_at: FIXED_AT,
          bypassed: [], simulated: true };
      }
      default:
        return { ok: true, simulated: true };
    }
  }

  function stagesFor(cmd) {
    switch (cmd) {
      case "generate": return [["Picture 1 of 2", 10], ["Picture 2 of 2", 55]];
      case "tune": return [["Turn 1 of 2: making a picture", 5], ["Turn 1 of 2: checking it", 35],
        ["Turn 2 of 2: making a picture", 55], ["Turn 2 of 2: checking it", 85]];
      case "review": return [["Freeing the GPU", 10], ["Loading the vision model", 25],
        ["Checks 1-4 of 8", 50], ["Unloading the vision model", 95]];
      case "correct": return [["Reading the review", 20], ["Restating the misses as prompt changes", 60]];
      case "smooth": return [["T-pose front: make and tune", 5], ["T-pose left: make and tune", 23],
        ["T-pose back: make and tune", 41], ["T-pose right: make and tune", 59], ["3D body from the front", 80]];
      case "body": return [["Loading the shape", 15], ["One run from front, left, back and right", 45],
        ["Surface", 75], ["Shape and proportion checks", 90]];
      case "edit": return [["Drawing the change on a whole-body picture", 20], ["Checking the picture", 45],
        ["Detail pass 512", 55], ["Detail pass 1024", 67], ["Detail pass 1536", 79]];
      case "wang": return [["wang-corner-16: a to b, every tile", 30], ["Preview on a random map", 70]];
      case "export": return [["Collecting sections", 20], ["Writing the game contract", 60]];
      case "preview": return [["Copy of the game, pack, launch, capture", 50]];
      default: return [["Working", 50]];
    }
  }

  function emit(job, kind, msg, pct) {
    if (pct !== undefined && pct !== null) job.pct = Math.max(0, Math.min(100, pct));
    if (kind === "stage") job.stage = msg;
    job.events.push({ seq: job.events.length + 1, t: Math.round(Date.now() / 1000 * 1000) / 1000,
      kind: kind, msg: msg, pct: Math.round(job.pct * 10) / 10 });
  }

  function startJob(body) {
    var cmd = String(body.cmd || "");
    var argsIn = body.args || {};
    if (typeof argsIn !== "object" || Array.isArray(argsIn)) return err("args must be an object", 400);
    var spec = (S.info.commands || {})[cmd];
    if (!spec) return err("unknown command " + cmd, 400);
    var sid = body.subject || null;
    var show = sid ? showOf(sid) : null;
    if (sid && !show) return err("no subject " + sid, 404);
    var step = body.step || null;
    if (sid) {
      // The backend's step check (Backend.check_step_job): the step
      // gate first, then whether the step runs this action at all.
      if (!step && cmd === "export") step = "export";
      if (!step) return err("step is required", 400);
      var row = (show.steps || []).filter(function (s) { return s.id === step; })[0];
      if (!row) return err("no step " + step + " on a " + show.subject.type, 404);
      recomputeSteps(show);
      var gate = gateError(show, row);
      if (gate) return gate;
      if ((row.actions || []).indexOf(cmd) === -1) {
        return err(cmd + " is not an action on " + row.label, 400);
      }
      // The dirty-soft gate: making more on a flagged subject needs the
      // caller's acknowledgement first.
      var SOFT_CMDS = { review: 1, correct: 1, tune: 1, frame: 1, smooth: 1, body: 1, edit: 1 };
      var soft = (show.subject.dirty || {}).soft || [];
      if (SOFT_CMDS[cmd] && soft.length) {
        if (!body.ack_soft) {
          return err("Something earlier changed. Check these pictures still fit before making more.",
                     409, { soft: clone(soft) });
        }
        show.subject.dirty.soft = [];
      }
    }
    if (spec.gpu) {
      var busyJob = null;
      jobs.forEach(function (j) {
        if (j.gpu && (j.status === "queued" || j.status === "running")) busyJob = j;
      });
      if (busyJob) {
        return err(((S.info.action_labels || {})[busyJob.cmd] || busyJob.cmd) +
          " is running. One model job runs at a time; try again when it finishes.",
          409, { busy: jobRow(busyJob) });
      }
    }
    var job = { id: hexId(6), cmd: cmd, subject: sid, args: body.args || {}, status: "queued",
      stage: "", pct: 0, simulated: true, gpu: !!spec.gpu, step: step || null,
      ask_about: {}, answer: null, created: Date.now() / 1000, finished: null,
      result: null, error: null, events: [] };
    if (sid && step) job.ask_about.action = show.subject.type + "/" + step + "/" + cmd;
    var setups = S.info.registry.setups || {};
    Object.keys(setups).forEach(function (wid) {
      if (!job.ask_about.workflow && setups[wid].kind === spec.workflow_kind) job.ask_about.workflow = wid;
    });
    jobs.set(job.id, job);
    timers.set(job.id, []);
    job.status = "running";
    emit(job, "stage", "Starting", 0);
    var stages = stagesFor(cmd);
    var i = 0;
    (function next() {
      if (job.status !== "running") return;
      if (i < stages.length) {
        var s = stages[i++];
        emit(job, "stage", s[0], s[1]);
        emit(job, "log", "[simulated] " + s[0]);
        timers.get(job.id).push(setTimeout(next, STAGE_DELAY));
      } else {
        var result = jobResult(job);
        if (show) recomputeSteps(show);
        job.result = result;
        job.status = result && result.ok === false ? "failed" : "done";
        job.finished = Date.now() / 1000;
        emit(job, "stage", job.status === "done" ? "Done" : "Finished with a fail", 100);
      }
    })();
    return json(jobRow(job));
  }

  function jobView(id, since) {
    var job = jobs.get(id);
    if (!job) return err("no such job", 404);
    return json(jobViewData(job, since));
  }

  function cancelJob(id) {
    var job = jobs.get(id);
    if (!job) return err("no such job", 404);
    if (job.status === "queued" || job.status === "running") {
      (timers.get(id) || []).forEach(clearTimeout);
      timers.set(id, []);
      job.status = "cancelled";
      job.finished = Date.now() / 1000;
      emit(job, "stage", "Cancelled");
    }
    return json(jobViewData(job, 0));
  }

  function workedJob(id, body) {
    var job = jobs.get(id);
    if (!job) return err("no such job", 404);
    if (["done", "failed", "error"].indexOf(job.status) === -1) {
      return err("Ask again when the job has finished.", 409);
    }
    var state = body.state;
    if (["working", "broken", "skip"].indexOf(state) === -1) {
      return err("state is working, broken or skip", 400);
    }
    var note = String(body.note || "").trim();
    var about = job.ask_about || {};
    var which = body.marks || ["action", "workflow"];
    if (state !== "skip") {
      [["action", "actions"], ["workflow", "workflows"]].forEach(function (pair) {
        if (which.indexOf(pair[0]) !== -1 && about[pair[0]]) {
          var rows = S.marks[pair[1]] || (S.marks[pair[1]] = {});
          var row = clone(rows[about[pair[0]]] || {});
          row.state = state;
          row.at = FIXED_AT;
          delete row.by;
          if (note) row.notes = (row.notes || []).concat([{ at: FIXED_AT, text: note }]);
          rows[about[pair[0]]] = row;
        }
      });
    }
    job.answer = { state: state, at: FIXED_AT };
    if (note) job.answer.note = note;
    return json(jobViewData(job, 0));
  }
})();
