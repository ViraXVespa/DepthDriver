"""Smoke coverage: the catalogs plus the ledger, read as one answer to
'what is proven to run, what is stale, and what has never been run'.

States, per component:
  pass     a fresh passing run is in the ledger
  fail     the freshest run failed
  unjudged the freshest run finished but no automatic check judges it
  stale    a run exists, but what it tested has changed since (fingerprint)
  never    a case exists and has never run
  interrupted  the freshest run was stopped on purpose (the watch yielded
           to other work); nothing was proven, and the case is owed again
  timeout  the freshest run's job passed its time limit and the runner
           cancelled it at the deadline; nothing was proven, and the
           case is owed again
  no-prompt a fresh run exists, but it recorded no request — the prompt
           that was sent is not on record (every run from before prompt
           recording landed reads this way). The rigging may have passed;
           the case is still owed a redo, at the back of the queue, so the
           result can be judged against what was asked
  skipped  declared untested in smoke.yaml, with its reason
  missing  no saved workflow file, so no case exists yet
Actions also report `workflow-only`: no action case of their own, but every
saved workflow of the action's kind carries a fresh pass — the model rigging
is proven, the action's own wiring is not, and the report keeps those apart.
An action may also carry territory cases (the same action on another type
or step, `action:<name>@<type>/<step>`): those are reported as their own
rows, with their own states and entries, and never move the headline
counts, which count workflows and actions as they always have.
Op cases (a programmatic op on planted material — a grid or a picture,
`op:<op-id>` / `op:<op-id>@<brick>`) are reported the same way — their own rows in their
own section, with their own states and entries, and their own covered
count in the text report; the headline counts stay workflows and actions.
Command cases (a data command on the scratch game, `command:<command>`)
are reported the same way again — their own section and covered count,
never a move of the headline.

The accounting vocabulary (issue #811): one name per state, the same name
on every surface — this read, the watcher's log, the studio Smoke page —
so two true numbers never again answer different questions under one
word (the 2026-12-09 read where coverage said "0 stale" while the watch
said "11 cases still owed"). A case's run state is one of the STATES
below. The cases that still need a run are **awaiting a run** (never
run, out of date, interrupted, timed out, or owed a prompt-recording redo); the
parts are always named beside the group, so the count stays checkable.
A case whose current run failed its checks carries a **failed verdict**:
the verdict stands and the case awaits nothing — the watcher re-running
it once a session is the watcher's work list, not the case's state. A
failed verdict has two possible sources, and the failed figure always
names which: a **machine fail** (the checkers' verdict, the state
above) and a **person fail** (issue #849) — a person's outstanding
note on a passed run, standing as her fail verdict on that run in the
Failed band, the Reviewed pool, and the failed count, with the person
as its source. A person fail rides the verdict layer beside the run
state, the way the review standings do: the run state stays pass (the
machine's record is not rewritten), so the run-state parts still sum
to the case total and the failed figure names its two sources. A
current judged run that takes a review carries one review standing
(see review_state): **judged**, **awaiting judgement**, **failed to
judge**, or **review could not run**. Every figure on every surface is
built from these definitions and names its parts, so the parts visibly
sum to the total they are counted from.
The report also carries `code`: the checkout stamp of the code that
computed it (issue #833), so every surface showing the figures — this
text report, the studio Smoke page, the MCP read — can name the code
behind them beside the figures themselves.
It also carries `thin_judges` (issue #1081): every judge identity
judgeid knows that fewer than two cases exercise. A skipped case does
not exercise its judge. One case, or none, is a visible line, so a
judge that stops being run cannot stay silent.
"""
from __future__ import annotations

from depthdriver import shipcatalog as catalog

from . import cases as cases_mod
from . import ledger as ledger_mod
from . import notes as notes_mod
from . import review as review_mod
from . import verdicts as verdicts_mod

# A fresh verdict is one the judges themselves gave (see smoke/verdicts.py).
FRESH = verdicts_mod.JUDGED

# Every state a coverage row can carry: the recorded verdicts that pass
# through (pass / fail / unjudged / interrupted / timeout), the derived ones (stale,
# never, no-prompt, missing, workflow-only, uncovered, not-wired) and the
# declared skip. The studio Smoke page's word maps are pinned to this list
# by a guard test, so a state added here is the only edit a new one needs.
STATES = ("pass", "fail", "unjudged", "interrupted", "timeout", "stale", "never", "no-prompt",
          "skipped", "missing", "workflow-only", "uncovered", "not-wired")

# The run states that still need a run — the group every surface names
# "awaiting a run" (issue #811). A failed verdict is deliberately NOT in
# this group: the verdict stands, and the watcher's once-a-session
# re-run of a failure is the watcher's work list, not the case's state.
AWAITING_RUN = ("never", "stale", "interrupted", "timeout", "no-prompt")

# The name of each awaiting-a-run part, as the accounting lines spend it.
_AWAITING_WORDS = {"never": "never run", "stale": "out of date",
                   "interrupted": "interrupted", "timeout": "timed out",
                   "no-prompt": "prompt not recorded"}

# The review standings a current judged run can carry (see review_state).
REVIEW_STATES = ("judged", "awaiting", "failed-to-judge", "could-not-run")


def _ask_of(case) -> dict | None:
    """The ask a workflow case runs with, read from its definition: the
    prompt it sends, the fixture pictures it is fed, and the mask/mesh
    fixtures that go in with them. Two cases in a kind whose asks are
    equal were asked the same thing the same way and differ only in the
    model that runs them — the Smoke page groups those for comparison.
    The definition is the source (not a run's recorded request): it is
    the ask every member will be run with, it exists for cases that have
    never run, and a stale entry's recorded request may name an older
    ask. Action cases carry no ask here — theirs is composed by the
    action at run time and recorded on the entry — and neither does a
    workflow with no case."""
    if case is None or case.kind != "workflow":
        return None
    run = case.run
    return {"prompt": run.get("prompt"), "negative": run.get("negative"),
            "pictures": list(run.get("pictures") or []),
            "mask": run.get("mask"), "mesh": run.get("mesh")}


def _entry_current(case, entry) -> bool:
    """Whether a ledger entry was recorded under the case definition the
    reader is looking at now — its fingerprint is the current case's. An
    entry recorded under a different shape of the case (the definition
    changed since that run, wherever the run was made) is history about
    that other shape: its verdict already reads stale, and the media it
    kept must not be presented as what the case, as it now stands, was
    fed — in a comparison group above all, where one member's kept inputs
    would otherwise be shown as what every member was given."""
    return bool(case is not None and entry is not None
                and entry.get("fingerprint") == case.fingerprint)


def proof_failed(row: dict) -> bool:
    """Whether a row's failure is proven — the boundary the review
    queue's bypass stands on (issue #561). A state of `fail` means the
    freshest run, recorded under the case's current fingerprint, ended
    with the ledger's verdict `fail`: a verdict the judges themselves
    gave (verdicts.JUDGED — the checkers measured the output and found
    it wanting) or a run the runner recorded as crashed, with the
    exception standing in its problems. Either way the failure is a
    machine-recorded fact with its evidence on the entry, and nothing
    about it waits on a person's judgement — so it never queues for
    eyes; it lands in the Reviewed pool marked failed on the proof.
    What is NOT proof: a VL review's No (a model's opinion — the state
    stays `pass` and the review asks a person to look), a run the
    checkers could not judge (`unjudged`), and a person's flag. Those
    all take a person's judgement, and they queue."""
    return row.get("state") == "fail"


def person_fail(row: dict) -> dict | None:
    """The person's note standing as the fail verdict on a passed case
    (issue #849) — the note itself, or None. A person who looked at a
    result the checkers passed and wrote down what is wrong with it
    has given their verdict on that run: the case stands failed on
    their words — in the Failed band, the Reviewed pool, and this
    report's failed figure, which names the person as the source —
    while the run state stays `pass`, because the machine's record is
    not rewritten by a person's judgement (the two never share a
    store; the verdict rides beside the state, the way the review
    standings do).

    The verdict is the words: an unresolved note a person wrote (any
    words at all, flagged or not — the notes she had already written
    before this rule existed were plain comments, and they count the
    same) on the run that now stands passed. A wordless flag is not
    a verdict — flagging says "needs another look" (issue #693) — and
    neither is a machine's note: the VL review's and the mesh
    corroboration's notes are opinions and measurements, not a
    person's judgement, and they keep their own standings. Resolving
    the note is the deliberate close-out: the verdict lifts and the
    case's machine standing is all that remains. And the verdict is
    a verdict on one run, like every verdict record in the store: a
    note speaks only for the run it snapshots (the identity the
    disposition read uses — the run's time and fingerprint against
    the entry's), so a fresh run is judged on its own merits; the
    note rides forward only as what it also is — a flag, if it was
    flagged — asking for a look at the new evidence."""
    if row.get("state") not in ("pass", "workflow-only"):
        return None
    entry = row.get("entry") or {}
    for note in row.get("notes") or []:
        if note.get("by") in (review_mod.AUTHOR, review_mod.CORROBORATION_AUTHOR):
            continue
        if notes_mod.is_resolved(note):
            continue
        if not str(note.get("text") or "").strip():
            continue
        run = note.get("run") or {}
        if run.get("at") != entry.get("at") or run.get("fingerprint") != entry.get("fingerprint"):
            continue
        return note
    return None


def person_flag(row: dict) -> dict | None:
    """The person's flag standing on a case (issue #1691) — the note
    itself, or None. A flag a person left — "this needs a look" —
    is her word that the case has had her look and is waiting on
    someone else's: the disposition the burn-down owes it. Until
    that disposition lands, the case is parked out of the active
    review queue in the Flagged pool, so the queue stops presenting
    it back to the person who flagged it, asking for a look she
    already gave. The park is the flag itself — no record beside
    it: it stands while the flag stands and lifts the moment the
    flag is dispositioned (resolved), un-flagged, or removed.

    A person-flag is an outstanding flagged note (the notes
    layer's is_outstanding: flagged, never resolved) whose author
    is a person: not the VL review's flag and not the mesh
    corroboration's — the machines' flags are the review
    follow-up's own work list and keep queueing as they always
    have — and not an unattributed flag, which names nobody whose
    look the queue would be repeating. Unlike a person's verdict
    (person_fail), a flag is not about one run: flags are keyed to
    the case and ride forward over its runs (issue #646), so the
    park does not read the note's run snapshot — it stands on
    every run the case makes until the flag is dispositioned."""
    for note in row.get("notes") or []:
        if not notes_mod.is_outstanding(note):
            continue
        by = note.get("by")
        if not by or by in (review_mod.AUTHOR, review_mod.CORROBORATION_AUTHOR):
            continue
        return note
    return None


def case_state(case, doc: dict) -> str:
    if case.skip:
        return "skipped"
    entry = (doc.get("cases") or {}).get(case.id)
    if entry is None:
        return "never"
    if entry.get("fingerprint") != case.fingerprint:
        return "stale"
    verdict = str(entry.get("verdict") or "never")
    # A fresh run that recorded no request is owed a redo — unless a
    # stronger state already owes it one (a failure or an interruption is
    # re-run for its own reason, and that re-run records the request too).
    # "Recorded" means a request record exists; some runs (a mesh build, a
    # seamless Wang) send no text prompt and record that honestly instead.
    if verdict not in ("fail", "interrupted", "timeout") and not isinstance(entry.get("request"), dict):
        return "no-prompt"
    return verdict


def review_state(case, doc: dict) -> str | None:
    """The review standing of a case's current run, in the accounting
    vocabulary (issue #811) — one of REVIEW_STATES, or None when no
    review applies: no current judged run (nothing ran, the run is
    out of date, or it recorded no prompt and is owed its generation
    redo first — the redo is what gets reviewed), a judge that takes
    no VL review, or a declared skip. Otherwise:

      judged           a review of the current run came back with a
                       verdict (pass or fail)
      failed-to-judge  the review ran and no verdict could be read
                       from it, under the current review contract
      awaiting         owed a review and never attempted — or returned
                       to owed because its failed-to-judge review
                       predates the current contract (issue #812)
      could-not-run    owed, and the last attempt errored before any
                       review happened; the entry's review-error
                       trace is the record

    The owed question itself is review.review_owed's to answer; this
    function names what that predicate already decides, so the
    watcher's work list and this read can never drift apart."""
    if case is None or case.skip or case.judge not in review_mod.REVIEWABLE_JUDGES:
        return None
    entry = (doc.get("cases") or {}).get(case.id)
    if entry is None or entry.get("fingerprint") != case.fingerprint:
        return None
    if entry.get("verdict") not in verdicts_mod.JUDGED:
        return None
    if not isinstance(entry.get("request"), dict):
        return None
    if not any(ref.get("kind") == review_mod.kept_kind(case)
               for ref in entry.get("artifacts") or []):
        return None
    review = entry.get("review")
    if isinstance(review, dict) and review.get("fingerprint") == entry.get("fingerprint"):
        if review.get("outcome") != "unparseable":
            return "judged"
        if (review.get("contract") or 0) >= review_mod.CONTRACT_VERSION:
            return "failed-to-judge"
        # Failed to judge under an older contract: the failure was the
        # review path's, and the case is owed again (issue #812).
        return "awaiting"
    if review_mod.review_owed(case, doc):
        error = entry.get("review_error")
        if isinstance(error, dict) and error.get("fingerprint") == entry.get("fingerprint"):
            return "could-not-run"
        return "awaiting"
    return None


def coverage(doc: dict | None = None, notes_doc: dict | None = None,
             cases: list | None = None, stamp=None) -> dict:
    """Coverage from a ledger document. When a notes document is given (see
    smoke/notes.py — the person's comments and flags, a separate store),
    each row also carries its case's notes and how many of them are
    flagged and still outstanding (a resolved flag is history, not a look
    still owed), and the report carries the outstanding flagged total and
    the resolved total: human judgment riding alongside the machine
    record, never inside it. Each row also carries the review queue's
    facts from the same store (issue #561): `review` — the person's
    review of the current run, when one was recorded; `skip` — the
    queue skip recorded for the current run, when one was; `known` —
    the known-issue record for the current run, when one was made
    (issue #622: the attached GitHub issues and the park that takes
    the case out of the active queue while they track its fix); and
    `proof_failed` — the coverage layer's own boundary (see
    proof_failed()): the row's failure is machine-proven and needs no
    eyes; and `person_fail` — the person's note standing as the fail
    verdict on a passed case (see person_fail()), when one stands;
    and `person_flag` — the person's flag standing on the case (see
    person_flag()), when one stands: the flag that parks the case
    out of the active review queue until it is dispositioned.
    Each row also carries `review_state` — the review standing
    of its current run in the accounting vocabulary (issue #811) —
    and the report carries the `reviews` counts those standings sum
    to over the headline rows. Every row also carries its case's
    `purpose` — what the case proves, in plain words (issue #869;
    every case declares one since issue #1076) — so every surface
    that shows a result can state the intent it is judged against.
    An action with no case of its own falls back to its catalog
    `about`, the only plain-words statement it has. Action and
    territory rows also carry `promptless` — whether the action's
    declared shape takes no text prompt (its catalog declaration
    carries `prompt: false`, issue #2146) — so a surface showing
    the case's ask can present the purpose as the case's charge in
    the prompt's place, stated as the action's own shape,
    instead of an empty prompt."""
    doc = doc if doc is not None else ledger_mod.load()
    notes_doc = notes_doc if notes_doc is not None else {}
    # The code these figures are computed with (issue #833): the
    # checkout stamp of the running code, read through watch.py's
    # probe (imported here, not at module level — watch.py imports
    # this module). `stamp` is the tests' seam, a callable like the
    # watch's own; production leaves it None and the probe reads git.
    # The stamp rides on the report so every surface that shows the
    # figures can name the code behind them: two surfaces on
    # different code once presented as one contradiction with no
    # visible cause, because neither said what code it ran. A report
    # whose code did not come from a readable checkout carries None —
    # named as unreadable by the surfaces, never left silent.
    if stamp is None:
        from . import watch as watch_mod
        code = watch_mod.checkout_head()
    else:
        code = stamp()
    # The case definitions may be handed in by a caller that derives
    # them once for several reads (the studio backend, issue #647):
    # deriving is the expensive part of this report — it re-reads the
    # declarations and re-hashes every workflow file — while the
    # ledger and notes above are re-read on every call regardless, so
    # a handed-in derivation never makes the report staler than the
    # definitions themselves are.
    all_cases = cases if cases is not None else cases_mod.derive_cases()
    by_workflow = {c.workflows[0]: c for c in all_cases if c.kind == "workflow"}
    workflows = []
    for w in catalog.workflows():
        case = by_workflow.get(w["id"])
        if case is None:
            state = "missing"
        else:
            state = case_state(case, doc)
        entry = (doc.get("cases") or {}).get(case.id) if case else None
        workflows.append({"id": w["id"], "label": w["label"], "kind": w["kind"], "state": state,
                          "case": case.id if case else None, "ask": _ask_of(case),
                          "purpose": (case.purpose or None) if case else None,
                          "proof": cases_mod.proof_division(case) if case else None,
                          "entry": entry, "entry_current": _entry_current(case, entry)})
    actions = []
    # An action's own case is the one with the plain id; any further case
    # for the same action is a territory case and is reported as its own
    # row (below), never as the action's row — the action row keeps the
    # meaning it has always had.
    own: dict[str, object] = {}
    territory_cases = []
    for c in all_cases:
        if c.kind != "action":
            continue
        if c.id == f"action:{c.run['action']}":
            own[c.run["action"]] = c
        else:
            territory_cases.append(c)
    for aid, spec in sorted(catalog.actions().items()):
        case = own.get(aid)
        if case is not None:
            state = case_state(case, doc)
        elif not spec.get("wired"):
            state = "not-wired"
        else:
            kind = spec.get("workflow_kind")
            peers = [r for r in workflows if kind and r["kind"] == kind and r["state"] != "missing"]
            state = "workflow-only" if peers and all(r["state"] == "pass" for r in peers) else "uncovered"
        entry = (doc.get("cases") or {}).get(case.id) if case else None
        actions.append({"id": aid, "label": spec.get("label", aid), "state": state,
                        "case": case.id if case else None, "ask": None,
                        "promptless": spec.get("prompt") is False,
                        "purpose": (case.purpose or None) if case
                                   else spec.get("about") or None,
                        "proof": cases_mod.proof_division(case) if case else None,
                        "entry": entry, "entry_current": _entry_current(case, entry)})
    territory = []
    for case in territory_cases:
        entry = (doc.get("cases") or {}).get(case.id)
        territory.append({"id": case.id, "label": case.label,
                          "action": case.run["action"], "type": case.run["type"],
                          "step": case.run["step"], "state": case_state(case, doc),
                          "case": case.id, "ask": None,
                          "promptless": (catalog.actions().get(case.run["action"])
                                         or {}).get("prompt") is False,
                          "purpose": case.purpose or None,
                          "proof": cases_mod.proof_division(case),
                          "entry": entry, "entry_current": _entry_current(case, entry)})
    ops = []
    for case in (c for c in all_cases if c.kind == "op"):
        entry = (doc.get("cases") or {}).get(case.id)
        ops.append({"id": case.id, "label": case.label, "op": case.run["op"],
                    "brick": case.run["brick"], "state": case_state(case, doc),
                    "case": case.id, "ask": None, "purpose": case.purpose or None,
                    "proof": cases_mod.proof_division(case),
                    "entry": entry, "entry_current": _entry_current(case, entry)})
    commands = []
    for case in (c for c in all_cases if c.kind == "command"):
        entry = (doc.get("cases") or {}).get(case.id)
        commands.append({"id": case.id, "label": case.label,
                         "command": case.run["command"], "state": case_state(case, doc),
                         "case": case.id, "ask": None, "purpose": case.purpose or None,
                         "proof": cases_mod.proof_division(case),
                         "entry": entry, "entry_current": _entry_current(case, entry)})
    models: dict[str, dict] = {}
    for row in workflows:
        w = catalog.workflow(row["id"]) or {}
        for f in (w.get("models") or {}).get("files") or []:
            slot = models.setdefault(f, {"file": f, "workflows": [], "state": "never"})
            slot["workflows"].append(row["id"])
    for slot in models.values():
        # A model file is exercised when any workflow that loads it runs: one
        # fresh pass covers the file; a fresh failure anywhere it loads fails it.
        states = [r["state"] for r in workflows if r["id"] in slot["workflows"]]
        for want in ("fail", "no-prompt", "pass", "unjudged", "stale", "interrupted", "timeout", "never", "skipped"):
            if any(s == want for s in states):
                slot["state"] = want
                break
    # The headline counts are over workflows and actions — the units they
    # have always counted. Territory cases are extra proof for an action
    # already counted, and op and command cases are their own sections,
    # so they carry notes and flags like any row but never move the counts.
    counts: dict[str, int] = {}
    for row in workflows + actions:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    by_id = {c.id: c for c in all_cases}
    for row in workflows + actions + territory + ops + commands:
        row_notes = notes_mod.for_case(notes_doc, row["case"]) if row.get("case") else []
        row["notes"] = row_notes
        row["flagged"] = sum(1 for n in row_notes if notes_mod.is_outstanding(n))
        # The row's own split of that count (issue #1058): how many of
        # the outstanding flags are the review follow-up's — the same
        # authors the headline vl_flagged total counts below — so the
        # face's qualifier can name the author when a case's flags are
        # all the machine's, instead of one word for two situations.
        row["vl_flagged"] = sum(1 for n in row_notes
                                if notes_mod.is_outstanding(n)
                                and n.get("by") in (review_mod.AUTHOR,
                                                    review_mod.CORROBORATION_AUTHOR))
        # The review standing of the row's current run, in the
        # accounting vocabulary (issue #811) — the same name on the
        # studio Smoke page and in the watcher's log.
        row["review_state"] = (review_state(by_id.get(row["case"]), doc)
                               if row.get("case") else None)
        # The review queue's facts (issue #561): a review or a skip
        # counts only while it still speaks about the run on record —
        # a later run is a new result and queues for eyes afresh.
        row["review"] = (notes_mod.review_of(notes_doc, row["case"], row.get("entry"))
                         if row.get("case") else None)
        row["skip"] = (notes_mod.skip_of(notes_doc, row["case"], row.get("entry"))
                       if row.get("case") else None)
        row["known"] = (notes_mod.known_of(notes_doc, row["case"], row.get("entry"))
                        if row.get("case") else None)
        row["proof_failed"] = proof_failed(row)
        row["person_fail"] = person_fail(row)
        row["person_flag"] = person_flag(row)
    # The outstanding flagged total splits by who flagged: a person's
    # flags and the VL review follow-up's are triaged the same way, but
    # they are not the same signal, and the counts say so. A resolved VL
    # flag is history, like anyone's — it leaves this count too.
    vl_flagged = sum(1 for case_notes in (notes_doc.get("cases") or {}).values()
                     for note in case_notes
                     if notes_mod.is_outstanding(note)
                     and note.get("by") in (review_mod.AUTHOR, review_mod.CORROBORATION_AUTHOR))
    # The review accounting, over the same headline rows the run counts
    # cover: how many current runs a review applies to, and how they
    # split across the standings — the four parts sum to the total, so
    # the read reconciles with the watcher's review work and the Smoke
    # page's review figures (issue #811).
    reviews = {"total": 0, "judged": 0, "awaiting": 0,
               "failed-to-judge": 0, "could-not-run": 0}
    for row in workflows + actions:
        if row["review_state"]:
            reviews["total"] += 1
            reviews[row["review_state"]] += 1
    return {"workflows": workflows, "actions": actions, "territory": territory,
            "ops": ops, "commands": commands, "code": {"checkout": code},
            "models": [models[k] for k in sorted(models)], "counts": counts,
            "reviews": reviews,
            "flagged": notes_mod.flagged_count(notes_doc),
            "vl_flagged": vl_flagged,
            "resolved": notes_mod.resolved_count(notes_doc),
            # The headline person-fail count, over the same population
            # the counts headline (workflows and actions): how many
            # passed cases stand failed on a person's note (issue
            # #849). Territory, op and command rows carry their own
            # person_fail on the row, like their notes, but never move
            # this figure.
            "person_failed": sum(1 for r in workflows + actions if r["person_fail"]),
            # The headline person-flag count, over the same
            # population: how many cases stand parked out of the
            # active review queue on a person's unresolved flag
            # (issue #1691). Territory, op and command rows carry
            # their own person_flag on the row, like their notes,
            # but never move this figure.
            "person_flagged": sum(1 for r in workflows + actions if r["person_flag"]),
            "cases": {c.id: case_state(c, doc) for c in all_cases},
            "thin_judges": thin_judges(all_cases)}


def reviewer_reliability(doc: dict) -> list[dict]:
    """The reviewer reliability readout (#791 slice 3, #800): the
    corroboration blocks the mesh reviews leave on the ledger's
    entries, aggregated per suspicion source. A VL reviewer's
    suspicions count under the model that raised them (the review's
    model, its workflow as fallback); the structural source's count
    under their own row — no model raised them, and a silent
    reviewer's row is never padded by the structural check's catches.
    Each row: how many mesh reviews the source spoke in, how many
    suspicions it raised, and how they settled — corroborated,
    refuted, indeterminate, and (since issue #2340's iteration 4)
    direction_contradiction, the settle leg's own bucket for a
    claim its measure contradicted in direction. This is the production form of the #718
    lesson: reviewer quality as numbers that accumulate on the real
    record, not evaluation-day impressions — a reviewer that
    manufactures charges reads as a refuted count as large as its
    raised count. Only reviews carrying a corroboration block speak
    here (mesh reviews since slice 2); every other review is silent
    in this readout, as it is in the record."""
    rows: dict[str, dict] = {}
    structural: dict | None = None

    def vl_row(model: str) -> dict:
        return rows.setdefault(model, {"model": model, "structural": False, "reviews": 0,
                                       "raised": 0, "corroborated": 0, "refuted": 0,
                                       "indeterminate": 0, "direction_contradiction": 0})

    for entry in (doc.get("cases") or {}).values():
        review = (entry or {}).get("review") or {}
        block = review.get("corroboration")
        if not isinstance(block, dict):
            continue
        mine = vl_row(str(review.get("model") or review.get("workflow") or "unknown reviewer"))
        mine["reviews"] += 1
        spoke_structural = False
        for suspicion in block.get("suspicions") or []:
            if suspicion.get("source") == "structural":
                if structural is None:
                    structural = {"model": None, "structural": True, "reviews": 0,
                                  "raised": 0, "corroborated": 0, "refuted": 0,
                                  "indeterminate": 0, "direction_contradiction": 0}
                target = structural
                spoke_structural = True
            else:
                target = mine
            target["raised"] += 1
            outcome = suspicion.get("outcome")
            if outcome in ("corroborated", "refuted", "indeterminate",
                           "direction_contradiction"):
                target[outcome] += 1
        if spoke_structural:
            structural["reviews"] += 1
    out = [rows[model] for model in sorted(rows)]
    if structural is not None:
        out.append(structural)
    return out


_STATE_WORDS = {"pass": "covered", "fail": "FAILED", "unjudged": "ran, unjudged", "stale": "stale",
                "never": "never run", "interrupted": "interrupted — owed again",
                "timeout": "timed out — owed again",
                "no-prompt": "prompt not recorded — redo queued",
                "skipped": "skipped (declared)", "missing": "no workflow saved",
                "workflow-only": "workflows covered, action wiring untested", "uncovered": "uncovered",
                "not-wired": "not set up yet"}


def _line(row: dict, doc_cases: dict) -> str:
    state = row["state"]
    extra = ""
    entry = row.get("entry")
    if state == "skipped":
        case = doc_cases.get(row.get("case") or "")
        extra = f" — {case}" if case else ""
    elif entry:
        extra = f" — last run {entry.get('at', '?')[:10]}, {entry.get('verdict')}"
    if row.get("person_fail"):
        note = row["person_fail"]
        words = str(note.get("text") or "")
        if len(words) > 120:
            words = words[:117] + "..."
        extra += f" — person fail (by {note.get('by') or 'no name'}): {words}"
    elif row.get("flagged"):
        extra += f" — flagged for a look ({row['flagged']} note{'s' if row['flagged'] != 1 else ''})"
    elif row.get("notes"):
        extra += f" — {len(row['notes'])} note{'s' if len(row['notes']) != 1 else ''}"
    return f"  [{_STATE_WORDS.get(state, state)}] {row['id']} — {row['label']}{extra}"


def _accounting_parts(counts: dict) -> list[str]:
    """The accounting line's parts, in vocabulary order (issue #811):
    every state present in the counts, named — so the parts visibly sum
    to the total they are counted from. The awaiting-a-run group always
    names its parts (never run / out of date / interrupted / timed out / prompt not
    recorded): the group is the shared word, the parts are the proof it
    is one number, not several questions under one word."""
    parts = []
    if counts.get("pass"):
        parts.append(f"{counts['pass']} covered")
    awaiting = {state: counts.get(state, 0) for state in AWAITING_RUN}
    owed = sum(awaiting.values())
    if owed:
        kinds = ", ".join(f"{awaiting[state]} {_AWAITING_WORDS[state]}"
                          for state in AWAITING_RUN if awaiting[state])
        parts.append(f"{owed} awaiting a run ({kinds})")
    if counts.get("fail"):
        n = counts["fail"]
        parts.append(f"{n} failed verdict{'s' if n != 1 else ''}")
    if counts.get("unjudged"):
        parts.append(f"{counts['unjudged']} unjudged by the checkers")
    if counts.get("skipped"):
        parts.append(f"{counts['skipped']} declared skipped")
    if counts.get("missing"):
        parts.append(f"{counts['missing']} with no case yet")
    if counts.get("workflow-only"):
        parts.append(f"{counts['workflow-only']} proven only through their workflows")
    if counts.get("uncovered"):
        parts.append(f"{counts['uncovered']} uncovered")
    if counts.get("not-wired"):
        parts.append(f"{counts['not-wired']} not set up")
    return parts


def thin_judges(cases: list) -> list[dict]:
    """Judge identities exercised by fewer than two cases (issue #1081).

    The identity is judgeid's: one hash of the verdict code, grouped
    when two judge keys share it. A case exercises its judge only when
    it is not skipped — a declared skip does not run the judge. Each
    row is `judges` (the keys), `cases` (how many exercise that
    identity) and `identity` (the hash). Rows are those under two
    cases, in judge-key order.
    """
    from . import judgeid

    exercised: dict[str, int] = {}
    for case in cases:
        if case.skip:
            continue
        exercised[case.judge] = exercised.get(case.judge, 0) + 1
    by_identity: dict[str, dict] = {}
    order: list[str] = []
    for key in judgeid.known_judges():
        identity = judgeid.machine_identity(key)
        row = by_identity.get(identity)
        if row is None:
            row = {"identity": identity, "judges": [], "cases": 0}
            by_identity[identity] = row
            order.append(identity)
        row["judges"].append(key)
        row["cases"] += exercised.get(key, 0)
    return [by_identity[identity] for identity in order if by_identity[identity]["cases"] < 2]


def render_text(cov: dict, skip_reasons: dict[str, str] | None = None) -> str:
    skip_reasons = skip_reasons or {}
    # The figures name the code they were computed with, directly
    # under the header (issue #833): a reader comparing this report
    # against another surface can see at a glance whether the two
    # were computed by the same code at all.
    code = (cov.get("code") or {}).get("checkout")
    if code:
        code_line = f"Figures computed with code from checkout {code[:12]}."
    else:
        code_line = ("Figures computed with code that did not come from a "
                     "readable git checkout, so no checkout is named for them.")
    lines = ["Smoke coverage (real runs against this machine's ComfyUI):",
             code_line, "", "Workflows:"]
    lines += [_line(r, skip_reasons) for r in cov["workflows"]]
    lines += ["", "Actions:"]
    lines += [_line(r, skip_reasons) for r in cov["actions"]]
    if cov.get("territory"):
        lines += ["", "Territory cases (an action on another type or step):"]
        lines += [_line(r, skip_reasons) for r in cov["territory"]]
    if cov.get("ops"):
        lines += ["", "Op cases (a programmatic op on planted material):"]
        lines += [_line(r, skip_reasons) for r in cov["ops"]]
    if cov.get("commands"):
        lines += ["", "Command cases (a data command on the scratch game):"]
        lines += [_line(r, skip_reasons) for r in cov["commands"]]
    lines += ["", "Models:"]
    for m in cov["models"]:
        lines.append(f"  [{_STATE_WORDS.get(m['state'], m['state'])}] {m['file']} (in {', '.join(m['workflows'])})")
    counts = cov["counts"]
    total = len(cov["workflows"]) + len(cov["actions"])
    parts = _accounting_parts(counts)
    lines += ["", f"Covered: {counts.get('pass', 0)} of {total} workflows and actions"
                  + (f" — {'; '.join(parts)}." if parts else ".")]
    # The failed figure names its sources (issue #849): the state
    # parts above count the checkers' verdicts; a person fail is a
    # passed result standing failed on a person's note, so it is
    # named here with the person as its source, and the failed
    # figure a reader adds up is the two together. The state parts
    # still sum to the total: a person fail's state stays pass.
    person_failed = cov.get("person_failed", 0)
    if person_failed:
        machine_failed = counts.get("fail", 0)
        lines.append(f"Failed in all: {machine_failed + person_failed} "
                     f"({machine_failed} machine, {person_failed} person) — "
                     "the person fails are passed results standing failed "
                     "on a person's note (the rows above name them).")
    reviews = cov.get("reviews") or {}
    if reviews.get("total"):
        lines.append(f"Reviews: of the {reviews['total']} current runs a review applies to, "
                     f"{reviews['judged']} judged, {reviews['awaiting']} awaiting judgement, "
                     f"{reviews['failed-to-judge']} failed to judge, "
                     f"{reviews['could-not-run']} could not run.")
    if cov.get("ops"):
        op_states: dict[str, int] = {}
        for r in cov["ops"]:
            op_states[r["state"]] = op_states.get(r["state"], 0) + 1
        op_parts = _accounting_parts(op_states)
        lines.append(f"Op cases covered: {op_states.get('pass', 0)} of {len(cov['ops'])}"
                     + (f" — {'; '.join(op_parts)}." if op_parts else "."))
    if cov.get("commands"):
        command_states: dict[str, int] = {}
        for r in cov["commands"]:
            command_states[r["state"]] = command_states.get(r["state"], 0) + 1
        command_parts = _accounting_parts(command_states)
        lines.append(f"Command cases covered: {command_states.get('pass', 0)} of "
                     f"{len(cov['commands'])}"
                     + (f" — {'; '.join(command_parts)}." if command_parts else "."))
    person_flagged = cov.get("flagged", 0) - cov.get("vl_flagged", 0)
    if person_flagged:
        lines.append(f"Flagged for a look by a person: {person_flagged} note{'s' if person_flagged != 1 else ''} "
                     "(see the flagged rows above; the notes themselves are in the studio Smoke page).")
    if cov.get("vl_flagged"):
        lines.append(f"Flagged by the VL review: {cov['vl_flagged']} note{'s' if cov['vl_flagged'] != 1 else ''} "
                     "(a reviewing model answered No on those results; the answers and explanations "
                     "are in the flagged rows' notes, in the studio Smoke page).")
    if cov.get("resolved"):
        lines.append(f"Addressed and marked done: {cov['resolved']} note{'s' if cov['resolved'] != 1 else ''} "
                     "(their resolutions are on their entries, in the studio Smoke page).")
    if "thin_judges" in cov:
        lines += ["", "Judge identities exercised by fewer than two cases:"]
        thin = cov["thin_judges"]
        if not thin:
            lines.append("  none")
        for row in thin:
            n = row["cases"]
            word = "case" if n == 1 else "cases"
            names = ", ".join(row["judges"])
            lines.append(f"  {names} — exercised by {n} {word} ({row['identity']})")
    return "\n".join(lines)
