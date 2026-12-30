#!/usr/bin/env python3
"""The GPU channel feeder (issue #2025): staged productive work
dispatches itself into the laptop queue.

Desks stage buildable needs:gpu work in the queue's feeder registry
(queue\\feeder\\staged.json, written by laptop-queue.py's stage
command) instead of hand-submitting it. This closes the starvation
shape of 2026-12-13->14 — #797 and #802 unfed for 36h17m while the
resident watcher saturated the card with background verification.
The feeder runs on the laptop as the Muse\\GpuFeeder cadence task
(substrate family; protocol/laptop-queue.md has the story).
Every cycle, when the GPU lane stands idle — nothing running,
nothing pending — it dispatches the plan-ordered next GPU-class
staged entry into pending\\ as a job file in the runner's own
shape; the runner picks it up on its poll and the watcher yields
to it by design. It executes the staging order, never decides it;
at most one dispatch per lane per cycle, never jumping a lane's
FIFO, never touching the watcher. Malformed entries are skipped
and named in gpu-feeder.log, never dropped.

Job classes (issue #2353): an entry carries the client's stamp
(class_effective / class_reason, computed once at stage time; the
declared class / touches / cpus ride beside it). CPU-class entries
dispatch into pending-cpu\\ for the CPU-lane runner when that lane
has admission room — its job count under cpu_lane_cap and its core
budget (queue\\settings.json's cpu_lane_cores, an undeclared job
counting the whole budget) not exceeded — independently of the GPU
lane's state: alongside is the point. An entry with no stamp is
GPU-class (the commissioned default for everything unstamped).
The feeder reads the stamp; it never re-derives it.

Release conditions (issue #2394): an entry may carry ONE release
condition — after_entry (a registry entry) or after_job (a queue
job) — met when the named predecessor's job stands in done\\ with
result "succeeded", read from the queue's own records. A cycle
evaluates conditions before lane candidacy: an entry whose
condition is unmet is HELD — not a candidate, and not blocking
(the order governs among releasable entries; in-programme order
is carried by the conditions themselves). A hold is named in the
cycle's state with the condition's current state, every cycle,
so a held entry is a visible wait, never a silent one.

The queue's default motion is forward (issue #3173; the Author,
2026-12-30: "Shouldn't that queue work on a 'work is not
happening, start the next job' principal?" — principal as
transmitted, read principle): when work is not happening, the
queue starts the next job. A lane idle over an unstarted queued
job is a defect state, in one of two cures: the cycle starts the
job, or the hold that prevents it announces itself to the job's
owner — the ground named, the owner charged — in the cycle that
finds it standing. Silence is not a third state. Holds stand in
the taxonomy's three forms. A sequencing hold (the
predecessor's course still standing) the cycle evaluates and
releases itself, when the predecessor's job succeeds. A safety
hold (the predecessor ended failed / refused / skipped; a route
standing broken; an entry carrying no route) keeps gating: the
cycle announces it in the state's announcements, entry by entry
with its owner, and release past a failure remains an agent act
(unstage, re-stage) — the feeder never guesses past a failure. A
relic (the condition's ground no longer stands — the
predecessor entry withdrawn, the named job's record gone) the
cycle dissolves, recording the dissolution on the entry's
record, and the entry is judged on its remaining standings. One
form stands outside the three: a predecessor dispatched without
a job id — the record's defect — is announced every cycle and
never released. #2394/#2864's release-is-an-agent-act semantics
stands superseded where it conflicts. The principle's design
home is the generic resource queue system's record (GameRight,
design/signal-resource-monitor.md — GR #1716 Question 1's
settlement); this file carries the live generation's form. The
design declaration stands on issue #431.

Staging pickup (issue #2638, harvest-keyed by issue #2656):
the pickup's question is the harvest state, never the stager's
memory. The runner leaves every job's staging standing at its
terminal state -- kept under a declared keep (staging_keep, a
named reason: the stage-time declaration that a harvest is
coming, carried on the job file and recorded in the result),
or kept-unharvested with no declaration standing -- unless a
harvest record already released it. Survival is the default;
this feeder's cycle is the release act. The harvesting act
records its outcome in feeder\\harvested\\<job-id>.json (the
queue client's harvested verb): landed, or released (a desk's
explicit release of staging that carries no harvest), removes
the derived set -- under the same derivation and guards the
runners apply -- on a cycle; failed keeps the staging, named
as a hold. The subjects are feeder-dispatched jobs (their
pickup settles on the registry entry) and direct-submit jobs
alike (theirs settles in the harvest record): any done job
whose result left its staging standing. No record yet names
the wait in the cycle's state under staging_awaiting_harvest
-- entries and direct jobs, with the paths standing and the
keep's reason where one was declared -- and holds stand under
staging_holds in the same read, so no standing home is
silent.

Route standing (issue #2394, as amended by the Author 2026-12-17:
"Shouldn't it flag that route as broken and move on to the next
queued job that uses different routes?"): failure is route-scoped,
not channel-blocking. Each entry declares its route — the
driver / workflow identity it runs, declared by the staging desk
and read here exactly as declared, never guessed — and the
declaration is a requirement for a promotable entry, like a
complete payload: the client refuses a stage without one, and the
feeder holds a route-less entry, named. When a feeder job lands
failed / refused, its route stands broken: the feeder writes the
outcome onto the registry entry itself, names the broken route in
its standing state and its log, and holds every entry on that
route — while promoting the next promotable entry whose route
differs. A route stands broken until it is deliberately
re-entered: a job on it lands succeeded (the latest event
decides), or a new entry on it is staged after the failure (the
re-stage is the desk's recorded statement that the route was
addressed; the stage checks are where its evidence stands). The
broken route's diagnosis proceeds off the channel; moving on
never re-runs the broken route.

Chain precedence (GameRight issue #1326, DepthDriver issue
#2522): the GPU pipeline's critical path — the chain its owner
declares, phase by phase — holds a claim on the resources its
entries declare, ahead of the spill and inspect tenants that fill
the lanes around it. The claim's declaration is a queue-side
record, feeder\\chain-routes.json, written by the chain's owner
through the queue client's declaration form (laptop-queue.py
declare-route, or stage --chain, which writes the declaration in
the staging act itself): each standing declaration names a route,
its stall window in minutes, and its programme issue. The feeder
reads the record every cycle, as data; no route string is baked
in here, so a phase turn is a new declaration, not a code change.

The claim binds at dispatch, in three parts. (1) Candidacy: a
staged entry on a declared chain route is its lane's candidate
ahead of every non-chain entry, whatever the priority bands say;
chain entries among themselves keep plan order. (2) Reservation:
every releasable chain entry — one that has passed shape, its
release condition, and route standing — reserves what it
declares (a CPU entry its cores, and a slot of the lane's cap;
a GPU entry the card). A non-chain CPU entry dispatches only
into the capacity the standing reservations leave; a non-chain
entry never dispatches across a reservation. A chain entry that
is itself held — an unmet release condition, a broken route —
reserves nothing: its wait is its own programme's or its desk's
deliberate act, and reserving behind it could starve the very
predecessor it waits on. (3) Publication: the cycle's state
names the standing reservations, so the CPU lane's runner —
which admits directly submitted jobs this feeder never sees —
honors the same reservation from the fresh state.

Nothing here preempts: work already running when a chain entry
stages runs to its end. The chain takes the next freed capacity
because new non-chain admissions stop consuming it — which is
where every recorded stall of this class formed (the chain's
harvest held on the CPU lane's core budget behind spill and
inspect tenants admitted after it staged, 2026-12-19).

The declaration gap is named, not inferred: a staged entry whose
issue is a declaration's programme issue but whose route is not
among the routes declared for that issue stands outside the
claim, and the state names it — a phase staged under an
undeclared route is a visible defect in the cycle's own record,
not a silent miss a person has to remember to look for.

The feeder resolves its queue root locally (issue #2589): the
root is the GPU host's filesystem, and this process is the
laptop-resident half of the queue family — the queue client
(laptop-queue.py), the heavy queue and the smoke signal reach
the same root only over SSH, as remote path text, and never
resolve it locally. A Windows-shaped root on a non-Windows host
resolves as a local relative path, and a cycle run there reads
and rewrites a phantom queue beside the caller, silently: the
2026-12-14 feeder staging record for #797 went into exactly
that void. The cycle therefore refuses that shape before its
first filesystem act — refusal, not redirection: the feeder is
a stateful cycle over the registry, and an SSH rendering of its
filesystem surface would be a second tool, not a guard.

The board list (issue #2864): the registry this feeder reads is
written by a staging act, so an empty registry stood silent
about what should stand in it — the lane's next tenant existed
only when a seat derived it, prepared it and staged it, and the
gap between runs was seat-latency. The queue now holds the
drain path's GPU end as a standing ready list beside the
registry: feeder\\board-list.json, derived from the board's own
state (the open needs:gpu cards, their native blockers, the
registry's standing entries) by tools/gpu_board_list.py on the
VM side of the family — the board is readable there, and this
process is stdlib-only and host-bound — refreshed on a standing
cadence, never by a seat's errand. Each card on the list
carries one standing with its ground: ready (a staged entry
stands, no open blocker), blocked (an open native blocker,
named), or not-ready (no staged entry stands; the ground —
preparation in course, no preparation seated, waiting-external
— stated, its preparation ordinary card work). This feeder
reads the list every cycle under the chain-routes discipline:
a record that does not stand is no list and today's behaviour
stands whole; a record that stands but cannot be read, or has
gone stale past its cadence bound, honors nothing and names
itself in the state. A fresh list imposes exactly one hold: an
entry whose card stands blocked — or not-ready against the
very entry standing for it — is held, named in the state under
board_holds with the card's ground, and never blocks the
entries behind it. Readiness itself remains the registry's own
fact: the list never dispatches anything, and an entry for a
card the list does not carry dispatches exactly as before.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import string
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_QUEUE_ROOT = r"C:\Users\Vira\Muse\queue"  # release-check: allow (the laptop queue's fixed home)
CHECKOUT_MODES = ("as-is", "main", "branch")

# The job-class surface (issue #2353): the same closed vocabularies
# the client validates at stage time. The feeder is the second
# line — an entry carrying an unknown value is malformed here and
# named, never dispatched on a guess.
CLASS_VALUES = ("cpu", "gpu")
TOUCH_VOCABULARY = ("gpu", "checkout", "studio", "scratch")

# The CPU lane's declared defaults, when queue\settings.json
# does not stand or does not carry sane values: half the host's
# logical processors (i9-11980HK, 8 physical / 16 logical) and a
# two-job spawn guard. The settings file is the declaration of
# record; these are its fallback, not a second source.
LANE_DEFAULTS = {"cpu_lane_cores": 8, "cpu_lane_cap": 2}


def windows_shaped(path) -> bool:
    """True when a path is written in the Windows form — a
    drive-letter path (C:\\...) or a UNC path (\\\\host\\...) —
    whatever host this process runs on."""
    text = str(path)
    return bool(re.match(r"^[A-Za-z]:[\\/]", text)) \
        or text.startswith("\\\\")


def wrong_host_refusal(queue_root, host_os=None):
    """Why this process must not run against queue_root, or None
    when it may (issue #2589). The feeder resolves its root as a
    local path and the root's standing home is the GPU host's
    filesystem: a Windows-shaped root on a non-Windows host would
    resolve as a local relative path beside the caller, and the
    cycle would read — and rewrite — a phantom queue there,
    silently. A --dry-run stands under the same refusal: it would
    read the phantom tree and report its state as the queue's."""
    if host_os is None:
        host_os = os.name
    if host_os == "nt" or not windows_shaped(queue_root):
        return None
    return (f"queue root {queue_root} is a Windows path and this "
            f"host is not Windows (os.name={host_os!r}): the feeder "
            f"resolves its root locally, so this run would read and "
            f"rewrite a phantom queue in the caller's working "
            f"directory, silently. The queue lives on the GPU host "
            f"(vincentv-laptop), where the GpuFeeder cadence task "
            f"runs this feeder; run it there, or pass --queue-root "
            f"naming a queue tree on this host.")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "job"


def new_job_id(title: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    rand = "".join(random.choices(string.ascii_lowercase + string.digits, k=4))
    return f"{stamp}-{slugify(title)}-{rand}"


PAYLOAD = {"command": ("command", str), "dd": ("args", list),
           "script": ("script", str)}

_SUBCOMMANDS_UNSET = object()


def dd_subcommands():
    """The dd CLI's subcommand names, derived live from its parser —
    never a copied list, so a renamed or added subcommand is judged
    by the CLI that would run it. None when the set could not be
    read: an unreadable set refuses dd entries, never passes them
    silently."""
    try:
        from depthdriver.cli.main import build_parser

        parser = build_parser()
    except Exception:
        return None
    for action in parser._actions:
        choices = getattr(action, "choices", None)
        if choices:
            return set(choices)
    return None


def entry_problem(entry) -> str | None:
    """Why this staged entry can never dispatch, or None if it can."""
    if not isinstance(entry, dict):
        return "entry is not an object"
    for field in ("id", "title", "staged_at"):
        if not isinstance(entry.get(field), str) or not entry[field]:
            return f"missing {field}"
    if not isinstance(entry.get("priority"), int):
        return "priority is not an int"
    kind = entry.get("kind")
    if kind not in PAYLOAD:
        return f"bad kind {kind!r}"
    field, kind_type = PAYLOAD[kind]
    if not isinstance(entry.get(field), kind_type):
        return f"{kind} entry carries no {field}"
    if kind == "command" and not entry["command"].strip():
        return "command entry carries blank command text"
    if kind == "dd":
        if not entry["args"]:
            return "dd entry carries no args"
        if not all(isinstance(arg, str) for arg in entry["args"]):
            return "dd entry args are not all strings"
    co = entry.get("checkout")
    if co is not None and (not isinstance(co, dict)
                           or co.get("mode") not in CHECKOUT_MODES):
        return "bad checkout"
    declared = entry.get("class")
    if declared is not None and declared not in CLASS_VALUES:
        return f"unknown class {declared!r}"
    touches = entry.get("touches")
    if touches is not None:
        if not isinstance(touches, list):
            return "touches is not a list"
        for touch in touches:
            if touch not in TOUCH_VOCABULARY:
                return f"unknown touch {touch!r}"
    cpus = entry.get("cpus")
    if cpus is not None and (not isinstance(cpus, int)
                             or isinstance(cpus, bool) or cpus < 1):
        return f"cpus is not a positive int: {cpus!r}"
    stamp = entry.get("class_effective")
    if stamp is not None and stamp not in CLASS_VALUES:
        return f"unknown class_effective {stamp!r}"
    prep = entry.get("prep_check")
    if prep is not None and (not isinstance(prep, str) or not prep.strip()):
        return "prep_check is not a command string"
    route = entry.get("route")
    if route is not None and (not isinstance(route, str)
                              or not route.strip()):
        return "route is not a non-blank string"
    after_entry = entry.get("after_entry")
    after_job = entry.get("after_job")
    if after_entry is not None and after_job is not None:
        return ("carries both after_entry and after_job — one "
                "release condition only")
    for field, value in (("after_entry", after_entry),
                         ("after_job", after_job)):
        if value is not None and (not isinstance(value, str)
                                  or not value.strip()):
            return f"{field} is not a non-blank id string"
    if after_entry is not None and after_entry == entry.get("id"):
        return "after_entry names the entry itself"
    return None


def _instant(text):
    """An ISO timestamp as an aware datetime, or None when it does
    not parse. A naive value is read as UTC. Timestamps in this
    system are stamped by different machines in different offsets
    — a staged_at by the staging desk's clock, a result's
    finished_at by the laptop's runner — so route standing
    compares instants, never strings: two strings in different
    offsets do not order the way their instants do."""
    if not isinstance(text, str) or not text:
        return None
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def _at_or_after(a, b):
    """True when instant a is at or after instant b — parsed
    instants when both parse, the raw strings otherwise (a
    fallback for shapes fromisoformat cannot read, never a
    crash in a cycle)."""
    ia, ib = _instant(a), _instant(b)
    if ia is not None and ib is not None:
        return ia >= ib
    return str(a or "") >= str(b or "")


def _strictly_after(a, b):
    ia, ib = _instant(a), _instant(b)
    if ia is not None and ib is not None:
        return ia > ib
    return str(a or "") > str(b or "")


def condition_of(entry):
    """The entry's release condition as (kind, ref) — ("entry",
    an entry id) or ("job", a job id) — or None when it carries
    none. The shape check above has judged the shape; this
    only reads it."""
    if entry.get("after_entry") is not None:
        return "entry", entry["after_entry"]
    if entry.get("after_job") is not None:
        return "job", entry["after_job"]
    return None


def condition_state(entry, entries_by_id, job_result, job_standing):
    """A release condition's state as (met, text, kind), read from
    the queue's own records (issue #2394; the taxonomy, issue
    #3173). job_result(job_id) is the job's done result dict or
    None; job_standing(job_id) is the folder the job's file
    stands in, or None. `kind` names an unmet condition's hold
    form: "sequencing" — the predecessor's course still stands,
    and the cycle releases the entry in its own act when the
    predecessor's job succeeds; "safety" — the predecessor's
    failure genuinely bars the entry: it can never meet, the
    cycle announces the hold to the entry's owner, and release
    past the failure is an agent act; "relic" — the condition's
    ground no longer stands (the predecessor entry withdrawn,
    the named job's record gone, the reference naming nothing in
    the registry): the cycle dissolves the condition and records
    the dissolution on the entry's record; "gap" — the
    predecessor stands dispatched without a job id, so its
    course can be neither proved nor cleared: announced, never
    released, never silent. A met condition carries "met"."""
    cond = condition_of(entry)
    if cond is None:
        return True, "no release condition", "met"
    kind, ref = cond
    if kind == "entry":
        pred = entries_by_id.get(ref)
        if pred is None:
            return False, (f"predecessor entry {ref} not in the "
                           f"registry — a relic: the cycle "
                           f"dissolves the condition"), "relic"
        status = pred.get("status", "staged")
        if status == "withdrawn":
            return False, (f"predecessor entry {ref} withdrawn "
                           f"— a relic: the cycle dissolves the "
                           f"condition"), "relic"
        if status == "skipped":
            return False, (f"predecessor entry {ref} skipped "
                           f"({pred.get('skip_reason', 'no reason recorded')})"
                           f" — held; a safety hold: the cycle "
                           f"announces it, and release past it is "
                           f"an agent act"), "safety"
        if status != "dispatched":
            return False, (f"predecessor entry {ref} not yet "
                           f"dispatched"), "sequencing"
        job_id = pred.get("dispatched_job_id")
        if not job_id:
            return False, (f"predecessor entry {ref} dispatched "
                           f"without a job id — the record's "
                           f"defect: the cycle announces the hold "
                           f"and never releases it"), "gap"
    else:
        job_id = ref
    result = job_result(job_id)
    if result is not None:
        status = result.get("status")
        if status == "succeeded":
            return True, f"job {job_id} succeeded", "met"
        return False, (f"job {job_id} {status} — held; a safety "
                       f"hold: the cycle announces it, and "
                       f"release past the failure is an agent "
                       f"act"), "safety"
    standing = job_standing(job_id)
    if standing:
        return False, (f"job {job_id} standing in the queue "
                       f"({standing})"), "sequencing"
    return False, (f"job {job_id} not found in the queue's "
                   f"records — a relic: the cycle dissolves the "
                   f"condition"), "relic"


# The chain declaration's default stall window, in minutes, when a
# declaration does not carry its own: the window DepthDriver HQ
# named on GameRight #1326 from the stall record (every
# recorded stall ran at least ~30 minutes before a person found
# it; ten minutes is inside every discovery time by 3x and longer
# than an ordinary feeder cycle's promotion).
CHAIN_WINDOW_DEFAULT_MINUTES = 10


def chain_declarations(record):
    """The chain-route declarations a chain-routes record carries,
    as ({route: declaration}, problems): each declaration
    normalised to {route, declared_by, declared_at,
    window_minutes, issue}. A malformed declaration is named in
    problems and never honored — precedence keyed on a guess is
    the class this record exists to retire. A record that is not
    an object with a routes object is one problem, whole."""
    if not isinstance(record, dict) \
            or not isinstance(record.get("routes"), dict):
        return {}, ["chain-routes record carries no routes object"]
    declarations, problems = {}, []
    for route, decl in sorted(record["routes"].items()):
        if not isinstance(route, str) or not route.strip() \
                or not isinstance(decl, dict):
            problems.append(f"chain declaration {route!r} is not an "
                            f"object under a route name")
            continue
        window = decl.get("window_minutes",
                          CHAIN_WINDOW_DEFAULT_MINUTES)
        if not isinstance(window, (int, float)) \
                or isinstance(window, bool) or window <= 0:
            problems.append(f"chain declaration {route}: "
                            f"window_minutes {window!r} is not a "
                            f"positive number")
            continue
        declarations[route] = {
            "route": route,
            "declared_by": decl.get("declared_by"),
            "declared_at": decl.get("declared_at"),
            "window_minutes": window,
            "issue": decl.get("issue"),
        }
    return declarations, problems


def order_key(entry):
    return (-entry["priority"], entry["staged_at"], entry["id"])


# The board list's freshness bound, in minutes (issue #2864): the
# derivation's standing cadence is five minutes, so a list older
# than four missed derivations is stale — it honors nothing and
# names itself in the state, rather than holding or passing a
# card on board state nobody has refreshed.
BOARD_LIST_STALE_MINUTES = 20

_ISSUE_NUMBER_RE = re.compile(r"#(\d+)\s*$")


def entry_issue_number(entry):
    """The issue number a staged entry names, or None. Entries
    carry the issue as the staging desk wrote it — "DepthDriver#2864",
    "#2864" or a bare "2864" all stand in the registry's history;
    the number is the join key, read the same way everywhere."""
    raw = entry.get("issue") if isinstance(entry, dict) else None
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if not isinstance(raw, str):
        return None
    match = _ISSUE_NUMBER_RE.search(raw.strip())
    if match:
        return int(match.group(1))
    text = raw.strip()
    return int(text) if text.isdigit() else None


def board_list_cards(record):
    """The board list a board-list record carries, as
    ({number: card}, problems): each card normalised to {issue,
    number, standing, ground, blockers, entry}. A malformed card
    is named in problems and never honored — a hold keyed on a
    guess is the class this record exists to retire. A record
    that is not an object with a cards list is one problem,
    whole."""
    if not isinstance(record, dict) \
            or not isinstance(record.get("cards"), list):
        return {}, ["board-list record carries no cards list"]
    cards, problems = {}, []
    for card in record["cards"]:
        if not isinstance(card, dict) \
                or not isinstance(card.get("number"), int) \
                or isinstance(card.get("number"), bool) \
                or card.get("standing") not in (
                    "ready", "blocked", "not-ready") \
                or not isinstance(card.get("ground"), str) \
                or not card.get("ground"):
            problems.append(f"board-list card {card!r} is not a "
                            f"card under a number with a standing "
                            f"and a ground")
            continue
        blockers = card.get("blockers") or []
        if not isinstance(blockers, list) or not all(
                isinstance(b, int) and not isinstance(b, bool)
                for b in blockers):
            problems.append(f"board-list card "
                            f"#{card['number']}: blockers "
                            f"{blockers!r} are not issue numbers")
            continue
        cards[card["number"]] = {
            "issue": card.get("issue")
                     or f"DepthDriver#{card['number']}",
            "number": card["number"],
            "standing": card["standing"],
            "ground": card["ground"],
            "blockers": blockers,
            "entry": card.get("entry"),
        }
    return cards, problems


def board_hold_for(entry, board_list):
    """Why the board list holds this entry, or None. The list
    imposes exactly one hold: the entry's card stands blocked
    (an open native blocker, named on the card), or the card
    stands not-ready against this very entry (its ground —
    waiting-external — outranks the staging). Any other standing,
    and any card the list does not carry, holds nothing."""
    if not board_list:
        return None
    number = entry_issue_number(entry)
    if number is None:
        return None
    card = board_list.get(number)
    if card is None:
        return None
    if card["standing"] == "blocked":
        named = ", ".join(f"DepthDriver#{b}"
                          for b in card["blockers"]) or "an open blocker"
        return (f"{card['issue']} blocked by {named} "
                f"— held by the board list")
    if card["standing"] == "not-ready" \
            and card.get("entry") == entry.get("id"):
        return f"{card['issue']}: {card['ground']}"
    return None


def effective_class(entry) -> str:
    """The entry's lane, from the client's stamp. An entry with no
    stamp — staged before the stamp existed, or hand-written — is
    GPU-class: the commissioned default, read here, never derived."""
    return entry.get("class_effective") or "gpu"


def effective_cpus(job, lane_cores: int) -> int:
    """The core accounting for one job/entry: its declared cpus, or
    the whole lane budget when it declares none (the decided absent
    rule — an undeclared job runs lane-exclusive on cores)."""
    cpus = job.get("cpus")
    if isinstance(cpus, int) and not isinstance(cpus, bool) and cpus >= 1:
        return cpus
    return lane_cores


def plan_cycle(entries, gpu_pending, gpu_running, cpu_jobs, lane,
               script_exists, subcommands=_SUBCOMMANDS_UNSET,
               conditions=None, broken_routes=None, chain_routes=None,
               board_list=None):
    """One cycle's decision, pure: {skips, dispatches, why,
    condition_holds, route_holds}. dispatches is a list of
    (entry, lane_name) — at most one per lane. cpu_jobs is the
    CPU lane's standing job files (pending-cpu + running-cpu) as
    dicts; lane is {cores, cap} for that lane. Malformed entries
    are named for skipping whether or not either lane can take
    work; a lane dispatches its plan-ordered head only when that
    lane has room — the GPU lane on idleness, as always, the CPU
    lane on admission room (count under cap, core budget not
    exceeded by the standing jobs plus the candidate). A dd entry
    is judged against the CLI's subcommand set: `subcommands`
    injects that set (a set of names, or None when it could not
    be read); left unset, the set is derived lazily from the
    CLI's own parser the first time a dd entry needs it.
    `conditions` injects the release conditions' evaluated
    states, {entry_id: (met, text, kind)} as condition_state
    returns them; an entry carrying a condition whose state is
    unmet is held — named in condition_holds, not a candidate,
    and never blocking the entries behind it — except a relic
    (issue #3173): its ground no longer stands, so the plan
    names it in dissolutions and judges the entry on its
    remaining standings; the caller records the dissolution on
    the entry's record. The plan also composes the cycle's
    announcements (issue #3173): every safety or gap condition
    hold and every route hold, entry by entry with its owner —
    the holds whose only cure is an announcement, carried in
    the cycle's state in the cycle that finds them standing.
    `broken_routes`
    injects the routes standing broken, {route: {job, status,
    ...}} as run_cycle computes them; an entry on a broken route,
    or carrying no route declaration at all, is held the same
    way — named in route_holds, never a candidate, never
    blocking. The holds compose in order: shape, condition,
    route — an entry is named by its first unmet requirement.
    `chain_routes` injects the chain declarations standing,
    {route: declaration} as chain_declarations returns them
    (GameRight #1326): an entry on a declared route is a chain
    entry — its lane's candidate ahead of every non-chain entry,
    and, while it stands releasable, a reservation the plan
    accounts against non-chain dispatches (its cores and a cap
    slot in the CPU lane, the card in the GPU lane). The plan
    returns the reservations it accounted, as chain_reservations,
    for the cycle's state to publish. `board_list` injects the
    board list's cards, {number: card} as board_list_cards
    returns them (issue #2864) — already judged fresh by the
    caller; an entry the list holds (board_hold_for) is named
    in board_holds, not a candidate, and never blocking, the
    same hold discipline as conditions and routes. The holds
    compose in order: shape, condition, route, board."""
    chain_routes = chain_routes or {}
    standing = [e for e in entries if isinstance(e, dict)
                and e.get("status", "staged") == "staged"]
    skips, candidates, condition_holds, route_holds = [], {}, [], []
    board_holds = []
    dissolutions = []
    chain_candidates, plain_candidates, reservations = {}, {}, []
    for entry in sorted(standing, key=order_key):
        problem = entry_problem(entry)
        if problem is None and entry["kind"] == "script" \
                and not script_exists(entry["script"]):
            problem = f"script file not on the laptop: {entry['script']}"
        if problem is None and entry["kind"] == "dd":
            if subcommands is _SUBCOMMANDS_UNSET:
                subcommands = dd_subcommands()
            if subcommands is None:
                problem = "dd subcommand set could not be read"
            elif entry["args"][0] not in subcommands:
                problem = (f"dd entry names no real dd subcommand: "
                           f"{entry['args'][0]!r}")
        if problem is not None:
            skips.append((entry, problem))
            continue
        if condition_of(entry) is not None:
            met, text, kind = (conditions or {}).get(
                entry["id"], (False, "release condition not evaluated",
                              "gap"))
            if not met:
                if kind == "relic":
                    # The condition's ground no longer stands:
                    # the cycle dissolves it (the caller records
                    # the dissolution on the entry's record) and
                    # the entry is judged on what remains.
                    dissolutions.append((entry, text))
                else:
                    condition_holds.append((entry, text, kind))
                    continue
        route = entry.get("route")
        if not (isinstance(route, str) and route.strip()):
            route_holds.append((entry, None,
                                "route not declared — held; "
                                "re-stage naming the route"))
            continue
        broken = (broken_routes or {}).get(route)
        if broken is not None:
            route_holds.append((entry, route,
                                f"route {route} broken (job "
                                f"{broken['job']} {broken['status']}) "
                                f"— held until the route is re-entered"))
            continue
        board_hold = board_hold_for(entry, board_list)
        if board_hold is not None:
            board_holds.append((entry, board_hold))
            continue
        # Releasable: the entry has passed shape, condition,
        # route standing and the board list. A releasable entry on a declared chain
        # route is a chain entry — its lane's chain candidate
        # (plan order among chain entries) and a standing
        # reservation, whatever else the cycle decides.
        entry_class = effective_class(entry)
        if route in chain_routes:
            chain_candidates.setdefault(entry_class, entry)
            reservations.append({
                "entry": entry["id"], "route": route,
                "class": entry_class,
                "cpus": (effective_cpus(entry, lane["cores"])
                         if entry_class == "cpu" else None),
                "since": entry.get("staged_at")})
        else:
            candidates.setdefault(entry_class, entry)
            plain_candidates.setdefault(entry_class, entry)
    # The chain candidate heads its lane, ahead of every
    # non-chain entry, whatever the priority bands say.
    for entry_class, chain_entry in chain_candidates.items():
        candidates[entry_class] = chain_entry
    dispatches, holds = [], []
    gpu = candidates.get("gpu")
    if gpu is not None:
        if gpu_running:
            holds.append(f"channel holds running job {gpu_running[0]}")
        elif gpu_pending:
            holds.append(f"queue holds pending job {gpu_pending[0]}")
        else:
            dispatches.append((gpu, "gpu"))
    cpu = candidates.get("cpu")
    if cpu is not None:
        used = sum(effective_cpus(j, lane["cores"]) for j in cpu_jobs)
        cpu_reservations = [r for r in reservations
                            if r["class"] == "cpu"]
        chain_cpu = chain_candidates.get("cpu")

        def cpu_dispatch(candidate, reserved_cores, reserved_slots):
            """Judge one CPU candidate against the lane, with the
            given reservation counted as standing. Returns True
            when the candidate dispatches; otherwise appends the
            hold that bound it, naming the reservation when the
            reservation is the binding constraint."""
            if len(cpu_jobs) + reserved_slots >= lane["cap"]:
                if reserved_slots:
                    holds.append(
                        f"cpu lane at cap {lane['cap']} "
                        f"({len(cpu_jobs)} job(s) standing + "
                        f"{reserved_slots} chain reservation(s) held)")
                else:
                    holds.append(f"cpu lane at cap {lane['cap']} "
                                 f"({len(cpu_jobs)} job(s) standing)")
                return False
            if used + reserved_cores \
                    + effective_cpus(candidate, lane["cores"]) \
                    > lane["cores"]:
                if reserved_cores and used \
                        + effective_cpus(candidate, lane["cores"]) \
                        <= lane["cores"]:
                    named = "; ".join(
                        f"route {r['route']}: {r['cpus']} core(s) "
                        f"for entry {r['entry']}"
                        for r in cpu_reservations)
                    holds.append(
                        f"cpu lane chain reservation ({named}) — "
                        f"this entry waits outside the reserved "
                        f"cores")
                else:
                    holds.append(
                        f"cpu lane core budget (used {used} + this "
                        f"entry's "
                        f"{effective_cpus(candidate, lane['cores'])} "
                        f"> {lane['cores']})")
                return False
            dispatches.append((candidate, "cpu"))
            return True

        if chain_cpu is not None and cpu is chain_cpu:
            # The chain's own dispatch judges against the lane as
            # it stands — its reservation is itself, and chain
            # entries among themselves take plan order across
            # cycles, one dispatch per lane per cycle as always.
            if not cpu_dispatch(cpu, 0, 0):
                # Held: the lane's non-chain head may still fill
                # the capacity the chain's reservations leave —
                # around the chain, never across it.
                plain_cpu = plain_candidates.get("cpu")
                if plain_cpu is not None:
                    cpu_dispatch(
                        plain_cpu,
                        sum(r["cpus"] for r in cpu_reservations),
                        len(cpu_reservations))
        else:
            # No chain CPU candidate stands (reservations of this
            # class are therefore empty): the standing accounting.
            cpu_dispatch(cpu, 0, 0)
    hold_texts = [f"held: {e['id']} waits on {text}"
                  for e, text, _kind in condition_holds]
    hold_texts += [f"route-held: {e['id']} — {text}"
                   for e, _route, text in route_holds]
    hold_texts += [f"board-held: {e['id']} — {text}"
                   for e, text in board_holds]
    # The announcements (issue #3173): the holds whose only cure
    # is an announcement — safety and gap condition holds, and
    # route holds (a broken route, a route-less entry) — each
    # with the ground named and the entry's owner charged.
    # Sequencing holds and board holds stand named in their own
    # state sections, their grounds already stated; they are not
    # re-announced here.
    announcements = [
        {"entry": e["id"], "owner": e.get("issue"), "hold": kind,
         "ground": text}
        for e, text, kind in condition_holds
        if kind in ("safety", "gap")]
    announcements += [
        {"entry": e["id"], "owner": e.get("issue"),
         "hold": "safety", "ground": text}
        for e, _route, text in route_holds]
    if dispatches:
        why = "dispatched"
    elif not standing:
        why = "no staged work standing"
    elif not candidates and not condition_holds and not route_holds \
            and not board_holds:
        why = "every staged entry is malformed (named above)"
    else:
        why = "; ".join(holds + hold_texts)
    return {"skips": skips, "dispatches": dispatches, "why": why,
            "holds": holds, "condition_holds": condition_holds,
            "route_holds": route_holds, "board_holds": board_holds,
            "hold_texts": hold_texts,
            "announcements": announcements,
            "dissolutions": dissolutions,
            "chain_reservations": reservations}


# --- staging pickup (issue #2638) -----------------------------------
# The exclusion data the queue runners carry (run-laptop-queue.ps1's
# $StagingExclusions), mirrored: the two copies are named as mirrors
# in both homes, and the 2026-12-20 sweep's list is their source.
STAGING_EXCLUSIONS = frozenset({
    "queue", "signal", "spill", "studio-DepthDriver",
    "demo-DepthDriver", "demo-game", "demo-game.live",
    "pyannote-venv", "whisper-venv", "embed-venv",
    "task-backups", "ecapa-model",
})
STAGING_SUFFIXES = ("", "-dd", "-out", "-payload")


def staging_candidates(job, staging_root):
    """The staging set a job's own declarations derive: the stem
    its job file declares -- its workdir, or its route under the
    staging root -- plus the sibling convention (<stem>,
    <stem>-dd, <stem>-out, <stem>-payload). The runners'
    derivation (run-laptop-queue.ps1), in this pathway's copy."""
    stem = job.get("workdir")
    if not isinstance(stem, str) or not stem.strip():
        route = job.get("route")
        if isinstance(route, str) and route:
            stem = str(Path(staging_root) / route)
        else:
            return []
    stem = stem.rstrip("\\/")
    return [stem + suffix for suffix in STAGING_SUFFIXES]


def staging_refusal(path, staging_root):
    """Why a staging candidate must not be removed, or None: a
    direct child of the staging root only, never a standing name
    (the sweep's exclusion list), never a symlink (the reparse
    point's analogue; its target is never chased), never a file."""
    p = Path(path)
    if p.parent != Path(staging_root):
        return f"not a direct child of {staging_root}"
    leaf = p.name
    if leaf in STAGING_EXCLUSIONS or \
            leaf.startswith("edge-capture-profile"):
        return f"'{leaf}' is a standing name (the sweep's exclusion list)"
    if p.is_symlink():
        return "a symlink; its target is never chased"
    if not p.is_dir():
        return "not a directory (the convention is directories)"
    return None


def build_job(entry, job_id, when):
    """The job file for an entry, in the runner's own shape (the
    fields laptop-queue.py's submit writes)."""
    job = {
        "id": job_id, "title": entry["title"],
        "submitted_by": "gpu-feeder", "created_at": when,
        "priority": entry["priority"],
        "timeout_minutes": entry.get("timeout_minutes", 240),
        "checkout": entry.get("checkout") or {"mode": "as-is"},
        "kind": entry["kind"], "feeder_entry": entry["id"],
        "staged_by": entry.get("submitted_by", "unknown"),
    }
    if entry.get("issue"):
        job["issue"] = entry["issue"]
    # The class declaration rides from entry to job file unchanged
    # (issue #2353): the declared fields and the client's stamp, so
    # the job the runner admits is the job the staging desk declared.
    for field in ("class", "touches", "cpus", "class_effective",
                  "class_reason"):
        if entry.get(field) is not None:
            job[field] = entry[field]
    if entry.get("prep_check"):
        # The entry's declared prep check (issue #2334): the stage
        # route already ran it, before the entry registered; the
        # job file carries the declaration so the run's record
        # names the check its staging stood on. The feeder does
        # not re-run it — stage time is where it runs.
        job["prep_check"] = entry["prep_check"]
    for field in ("after_entry", "after_job"):
        if entry.get(field) is not None:
            # The release condition (issue #2394) rides onto the
            # job file for the same reason: the run's record names
            # the condition its dispatch stood on. The feeder has
            # already judged it met — this is provenance, not a
            # second evaluation.
            job[field] = entry[field]
    if entry.get("route"):
        # The route declaration (issue #2394, as amended) rides
        # too: the job's outcome is judged against the route it
        # ran, and the flag a failure raises names this string.
        job["route"] = entry["route"]
    if isinstance(entry.get("staging_keep"), str) and \
            entry["staging_keep"].strip():
        # The staging keep (issue #2638) rides too: the runner
        # reads it at the job's terminal state, records the keep
        # in the result file, and leaves the staging standing
        # for this feeder's harvest-confirmed pickup.
        job["staging_keep"] = entry["staging_keep"]
    if entry["kind"] == "command":
        job["command"] = entry["command"]
    elif entry["kind"] == "dd":
        job["args"] = entry["args"]
    else:
        job["script"] = entry["script"]
        job["args"] = entry.get("args") or []
    return job


def read_json(path):
    """(object, error): a failed read is an error, never an empty
    state — no inventing a registry that could not be read."""
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")), None
    except (OSError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def write_json_atomic(path, obj):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def job_ids(folder):
    if not folder.is_dir():
        return []
    return sorted(p.name[:-5] for p in folder.glob("*.json"))


def job_files(folder):
    """The job files standing in a folder, parsed. An unparseable
    file stands as an empty dict: it still occupies its lane (the
    CPU lane accounts it at the whole core budget), and no cycle
    invents contents for it."""
    out = []
    if not folder.is_dir():
        return out
    for p in sorted(folder.glob("*.json")):
        data, err = read_json(p)
        out.append(data if err is None and isinstance(data, dict) else {})
    return out


def lane_settings(queue_root):
    """The CPU lane's caps for this cycle: (lane, source) — lane is
    {cores, cap}; source names where the values came from,
    queue\\settings.json or the declared defaults. A settings
    file that cannot be read, or carries an insane value for a
    field, leaves that field at its default — the feeder reports
    the source it used in its state, never a silent mix."""
    lane = {"cores": LANE_DEFAULTS["cpu_lane_cores"],
            "cap": LANE_DEFAULTS["cpu_lane_cap"]}
    data, err = read_json(queue_root / "settings.json")
    if err is not None or not isinstance(data, dict):
        return lane, "declared defaults (no readable settings.json)"
    for field, key in (("cpu_lane_cores", "cores"), ("cpu_lane_cap", "cap")):
        value = data.get(field)
        if isinstance(value, int) and not isinstance(value, bool) \
                and value >= 1:
            lane[key] = value
    return lane, "settings.json"


def run_cycle(queue_root, dry_run=False, script_exists=None,
              subcommands=_SUBCOMMANDS_UNSET):
    """One feeder cycle over a queue root; returns the state dict
    it wrote (or would write, under dry_run)."""
    refusal = wrong_host_refusal(queue_root)
    if refusal is not None:
        # Before the first filesystem act (issue #2589): the
        # feeder-directory mkdir below is itself a phantom write
        # on the wrong host.
        raise SystemExit(f"gpu-feeder: refused: {refusal}")
    if script_exists is None:
        script_exists = lambda p: Path(p).is_file()  # noqa: E731
    feeder_dir = queue_root / "feeder"
    feeder_dir.mkdir(parents=True, exist_ok=True)
    registry_path = feeder_dir / "staged.json"
    state_path = feeder_dir / "gpu-feeder-state.json"
    state = {"checked_at": now_iso()}

    def finish():
        if not dry_run:
            write_json_atomic(state_path, state)
        return state

    entries = []
    if registry_path.exists():
        registry, err = read_json(registry_path)
        got = registry.get("entries") if isinstance(registry, dict) else None
        if err is not None or not isinstance(got, list):
            state.update({"last_action": "registry unreadable; cycle no-op",
                          "registry_error": err or "entries missing/not a list"})
            return finish()
        entries = got

    # Chain declarations (GameRight #1326): the queue-side record
    # the chain's owner writes through the client's declaration
    # form. A record that does not stand is no declarations — the
    # claim simply stands undeclared. A record that stands but
    # cannot be read, or carries malformed declarations, honors
    # nothing and names itself in the state: precedence keyed on
    # an unread record would be a guess wearing the claim's name.
    chain_routes, chain_problems = {}, []
    chain_path = feeder_dir / "chain-routes.json"
    if chain_path.exists():
        record, err = read_json(chain_path)
        if err is not None:
            chain_problems = [f"chain-routes record unreadable: {err}"]
        else:
            chain_routes, chain_problems = chain_declarations(record)

    # The board list (issue #2864), under the same discipline: a
    # record that does not stand is no list; a record that stands
    # but cannot be read honors nothing and names itself; a list
    # past its freshness bound honors nothing and names itself
    # stale. Only a fresh, readable list's cards reach the plan.
    board_cards, board_problems = None, []
    board_info = {"standing": "no board list record stands"}
    board_path = feeder_dir / "board-list.json"
    if board_path.exists():
        record, err = read_json(board_path)
        if err is not None:
            board_problems = [f"board-list record unreadable: {err}"]
            board_info = {"standing": "unreadable — honors nothing",
                          "problems": board_problems}
        elif not isinstance(record, dict):
            board_problems = ["board-list record is not an object"]
            board_info = {"standing": "unreadable — honors nothing",
                          "problems": board_problems}
        else:
            cards, problems = board_list_cards(record)
            board_problems = problems
            derived_at = record.get("derived_at")
            derived = _instant(derived_at)
            age_minutes = None
            if derived is not None:
                age_minutes = round(
                    (datetime.now(timezone.utc) - derived)
                    .total_seconds() / 60, 1)
            if derived is None:
                board_info = {
                    "standing": "no derived-at stamp — honors nothing",
                    "derived_at": derived_at, "problems": problems}
            elif age_minutes > BOARD_LIST_STALE_MINUTES:
                board_info = {
                    "standing": (f"stale — derived {age_minutes} min "
                                 f"ago, past the "
                                 f"{BOARD_LIST_STALE_MINUTES} min "
                                 f"bound; honors nothing"),
                    "derived_at": derived_at,
                    "age_minutes": age_minutes, "problems": problems}
            else:
                board_cards = cards
                board_info = {
                    "standing": "fresh",
                    "derived_at": derived_at,
                    "age_minutes": age_minutes, "problems": problems,
                    "cards": [cards[n] for n in sorted(cards)]}

    pending = job_ids(queue_root / "pending")
    running = job_ids(queue_root / "running")
    cpu_pending = job_ids(queue_root / "pending-cpu")
    cpu_running = job_ids(queue_root / "running-cpu")
    cpu_jobs = job_files(queue_root / "pending-cpu") \
        + job_files(queue_root / "running-cpu")
    lane, lane_source = lane_settings(queue_root)

    # Release conditions (issue #2394), evaluated from the queue's
    # own records before the plan: a predecessor's verdict is its
    # done result; a job with no result yet stands in one of the
    # lane folders. One evaluation, made here; the plan only reads
    # the states, like the class stamp.
    entries_by_id = {e["id"]: e for e in entries
                     if isinstance(e, dict) and isinstance(e.get("id"), str)}

    def job_result(job_id):
        data, err = read_json(queue_root / "done" / f"{job_id}.result.json")
        return data if err is None and isinstance(data, dict) else None

    def job_standing(job_id):
        for folder in ("running", "pending", "running-cpu", "pending-cpu"):
            if (queue_root / folder / f"{job_id}.json").is_file():
                return folder
        return None

    conditions = {}
    for e in entries:
        if not isinstance(e, dict) \
                or e.get("status", "staged") != "staged" \
                or not isinstance(e.get("id"), str):
            continue
        cond = condition_of(e)
        # A malformed condition shape is the plan's skip to name,
        # not this read's to judge: evaluate only well-formed
        # references (exactly one, a non-blank string).
        present = [e.get(f) for f in ("after_entry", "after_job")
                   if e.get(f) is not None]
        if cond is None or len(present) != 1 \
                or not isinstance(cond[1], str) or not cond[1].strip():
            continue
        conditions[e["id"]] = condition_state(
            e, entries_by_id, job_result, job_standing)

    # Route standing (issue #2394, as amended), read from the
    # queue's own records: a done result joined to its job file,
    # which carries the route its entry declared. The latest
    # terminal event per route decides whether the route stands
    # broken; an entry staged on the route after a failure
    # re-enters it — the re-stage is the desk's recorded
    # statement that the route was addressed. (Timestamps compare
    # as instants, not strings — _instant: a staged_at is stamped
    # by the staging machine, a finished_at by this host's runner,
    # and their offsets differ.) Outcomes are
    # written onto the registry entries themselves below, the
    # first cycle that observes them, so the queue's own record
    # carries the flag.
    route_events = {}
    outcome_records = {}
    done_dir = queue_root / "done"
    if done_dir.is_dir():
        for result_path in sorted(done_dir.glob("*.result.json")):
            result, err = read_json(result_path)
            if err is not None or not isinstance(result, dict):
                continue
            job_id, status = result.get("id"), result.get("status")
            if not isinstance(job_id, str) or status not in (
                    "succeeded", "failed", "refused"):
                continue
            job, jerr = read_json(done_dir / f"{job_id}.job.json")
            if jerr is not None or not isinstance(job, dict):
                continue
            feeder_entry = job.get("feeder_entry")
            if not isinstance(feeder_entry, str):
                continue
            outcome_records.setdefault(feeder_entry, {
                "job": job_id, "status": status,
                "route_broken": status in ("failed", "refused")
                                and bool(job.get("route")),
                "flagged_at": now_iso()})
            route = job.get("route")
            if not isinstance(route, str) or not route:
                continue
            finished = str(result.get("finished_at") or "")
            current = route_events.get(route)
            if current is None or _at_or_after(finished, current["at"]):
                route_events[route] = {"at": finished, "status": status,
                                       "job": job_id,
                                       "entry": feeder_entry}
    staged_at_by_route = {}
    for e in entries:
        if isinstance(e, dict) and isinstance(e.get("route"), str) \
                and e["route"]:
            sa = str(e.get("staged_at") or "")
            if _at_or_after(sa, staged_at_by_route.get(e["route"], "")):
                staged_at_by_route[e["route"]] = sa
    broken_routes = {}
    for route, event in route_events.items():
        if event["status"] in ("failed", "refused") \
                and not _strictly_after(
                    staged_at_by_route.get(route, ""), event["at"]):
            broken_routes[route] = event

    plan = plan_cycle(entries, pending, running, cpu_jobs, lane,
                      script_exists, subcommands=subcommands,
                      conditions=conditions, broken_routes=broken_routes,
                      chain_routes=chain_routes, board_list=board_cards)

    # The declaration gap (GameRight #1326): a staged entry whose
    # issue is a declaration's programme issue, standing on a route
    # not declared for that issue, stands outside the claim. Named
    # every cycle it stands, in the state — the visible defect,
    # named by the machinery rather than remembered by a person.
    declared_by_issue = {}
    for decl in chain_routes.values():
        if isinstance(decl.get("issue"), str) and decl["issue"]:
            declared_by_issue.setdefault(decl["issue"], set()).add(
                decl["route"])
    chain_gaps = []
    for e in entries:
        if not isinstance(e, dict) \
                or e.get("status", "staged") != "staged":
            continue
        issue = e.get("issue")
        if issue in declared_by_issue \
                and e.get("route") not in declared_by_issue[issue]:
            chain_gaps.append({
                "entry": e.get("id"), "route": e.get("route"),
                "issue": issue,
                "declared_routes": sorted(declared_by_issue[issue])})
    mutations, log_lines = {}, []
    for entry_id, record in outcome_records.items():
        target = entries_by_id.get(entry_id)
        if target is not None and "outcome" not in target:
            mutations.setdefault(entry_id, {}).update(
                {"outcome": record})
            if record["route_broken"]:
                log_lines.append(
                    f"{now_iso()} route broken: {target.get('route')} "
                    f"(entry {entry_id}, job {record['job']} "
                    f"{record['status']})")
    # Relic dissolutions (issue #3173): the cycle dissolves a
    # condition whose ground no longer stands and records the
    # dissolution on the entry's record — the condition fields
    # nulled, the dissolution standing beside them. Merged, not
    # assigned: an entry dissolved and dispatched in the same
    # cycle carries both records.
    dissolutions = []
    for entry, text in plan["dissolutions"]:
        cond = condition_of(entry)
        label = (f"entry {cond[1]}" if cond[0] == "entry"
                 else f"job {cond[1]}")
        record = {"condition": label, "ground": text,
                  "at": now_iso()}
        mutations.setdefault(entry["id"], {}).update({
            "after_entry": None, "after_job": None,
            "condition_dissolved": record})
        dissolutions.append({"entry": entry["id"], **record})
        log_lines.append(f"{now_iso()} dissolve {entry['id']} "
                         f"({entry.get('title', '?')}): {text}")
    for entry, reason in plan["skips"]:
        mutations.setdefault(entry["id"], {}).update(
            {"status": "skipped", "skip_reason": reason,
             "skipped_at": now_iso()})
        log_lines.append(f"{now_iso()} skip {entry['id']} "
                         f"({entry.get('title', '?')}): {reason}")

    dispatched = []
    for entry, lane_name in plan["dispatches"]:
        job = build_job(entry, new_job_id(entry["title"]), now_iso())
        dispatched.append({"entry": entry["id"], "job": job["id"],
                           "at": job["created_at"], "lane": lane_name})
        mutations.setdefault(entry["id"], {}).update(
            {"status": "dispatched",
             "dispatched_job_id": job["id"],
             "dispatched_at": job["created_at"]})
        log_lines.append(f"{now_iso()} dispatch {entry['id']} "
                         f"({entry['title']}) as job {job['id']} "
                         f"({lane_name} lane)")
        if not dry_run:
            folder = "pending-cpu" if lane_name == "cpu" else "pending"
            (queue_root / folder).mkdir(parents=True, exist_ok=True)
            stage = queue_root / f"{job['id']}.tmp"
            stage.write_text(json.dumps(job, indent=2) + "\n", encoding="utf-8")
            os.replace(stage, queue_root / folder / f"{job['id']}.json")

    # --- staging pickup (issues #2638, #2656) --------------------
    # The pickup's question is the harvest state, for every job
    # whose staging the runner left standing (DD #2656): the
    # runner now leaves a job's staging standing at its terminal
    # state unless a harvest record already released it, recording
    # kept (a declared keep: a harvest is coming, under the named
    # reason) or kept-unharvested in the result. This section is
    # the release act for everything standing. Its subjects are
    # feeder-dispatched jobs (settled on their registry entry, as
    # #2638 built) and direct-submit jobs alike (settled in their
    # harvest record, which gains a pickup section): any done job
    # whose result staging action is kept or kept-unharvested.
    # The harvest record (feeder/harvested/<job-id>.json, written
    # by the queue client's harvested verb) decides: landed or
    # released removes the derived set (staging_candidates /
    # staging_refusal above) under the mirrored guards and the
    # removal is recorded; failed keeps the staging, named as a
    # hold; no record yet names the wait in the cycle's state. A
    # removal that fails is recorded and retried on a later cycle
    # while the releasing record stands. A dry run computes and
    # reports, removing and recording nothing.
    staging_root = queue_root.parent
    harvested_dir = feeder_dir / "harvested"
    awaiting_harvest = []
    direct_holds = []

    def settle_pickup(entry_id, job_id, job_file, settled):
        """One standing staging set against its harvest record.
        entry_id is the registry entry for a feeder-dispatched
        job, or None for a direct-submit job (whose pickup
        settles in its harvest record). `settled` is the pickup
        record already standing for the job, or None."""
        if isinstance(settled, dict) and settled.get("action") in \
                ("removed", "kept-harvest-failed"):
            if entry_id is None and \
                    settled.get("action") == "kept-harvest-failed":
                # A direct job's hold stands in its harvest
                # record, where the state's entry-derived hold
                # list cannot see it; name it here. (An entry's
                # hold is named from the entry itself below.)
                direct_holds.append({
                    "entry": None, "job": job_id,
                    "action": "kept-harvest-failed",
                    "reason": settled.get("reason")})
            return  # settled already; the record stands
        harvest, _err = read_json(harvested_dir / f"{job_id}.json")
        if not isinstance(harvest, dict) or \
                harvest.get("outcome") not in \
                ("landed", "released", "failed"):
            awaiting_harvest.append({
                "entry": entry_id, "job": job_id,
                "keep": job_file.get("staging_keep"),
                "staging": [p for p in staging_candidates(
                    job_file, staging_root) if Path(p).exists()],
            })
            return

        def record_pickup(pickup):
            if dry_run:
                return
            if entry_id is not None:
                mutations.setdefault(entry_id, {})[
                    "staging_pickup"] = pickup
            else:
                settled_record = dict(harvest)
                settled_record["pickup"] = pickup
                write_json_atomic(
                    harvested_dir / f"{job_id}.json", settled_record)

        label = (f"entry {entry_id}" if entry_id is not None
                 else f"direct job {job_id}")
        if harvest["outcome"] == "failed":
            note = harvest.get("note") or "the harvest failed"
            reason = (f"the harvest failed ({note}); the "
                      "staging stands until a desk resolves it")
            record_pickup({
                "action": "kept-harvest-failed", "job": job_id,
                "reason": reason,
                "at": now_iso(),
            })
            if entry_id is None:
                direct_holds.append({
                    "entry": None, "job": job_id,
                    "action": "kept-harvest-failed",
                    "reason": reason})
            log_lines.append(
                f"{now_iso()} staging hold: {label} job "
                f"{job_id} kept its staging; the harvest failed "
                f"({note})")
            return
        removed, refused, errors = [], [], []
        for path in staging_candidates(job_file, staging_root):
            if not Path(path).exists():
                continue
            reason = staging_refusal(path, staging_root)
            if reason:
                refused.append(f"{path} ({reason})")
                continue
            if dry_run:
                removed.append(path)
                continue
            try:
                shutil.rmtree(path)
            except OSError as exc:
                errors.append(f"{path} ({exc})")
                continue
            if Path(path).exists():
                errors.append(f"{path} (still standing after removal)")
            else:
                removed.append(path)
        if dry_run:
            return
        if errors:
            record_pickup({
                "action": "removal-failed", "job": job_id,
                "removed": removed, "refused": refused,
                "errors": errors, "at": now_iso(),
            })
            if entry_id is None:
                direct_holds.append({
                    "entry": None, "job": job_id,
                    "action": "removal-failed",
                    "reason": f"the pickup's removal failed "
                              f"({'; '.join(errors)}); the "
                              "staging stands until a desk "
                              "resolves it"})
            log_lines.append(
                f"{now_iso()} staging pickup incomplete: {label} "
                f"job {job_id}: {errors}")
        else:
            record_pickup({
                "action": "removed" if removed or not refused
                          else "refused",
                "job": job_id, "removed": removed,
                "refused": refused,
                "harvest": {"outcome": harvest["outcome"],
                            "by": harvest.get("by"),
                            "at": harvest.get("at")},
                "at": now_iso(),
            })
            log_lines.append(
                f"{now_iso()} staging pickup: {label} "
                f"job {job_id} harvest {harvest['outcome']}; "
                f"removed {len(removed)} staging director"
                f"{'y' if len(removed) == 1 else 'ies'}"
                + (f"; refused {len(refused)}" if refused else ""))

    # Feeder-dispatched subjects, from the outcome records.
    for entry_id in sorted(outcome_records):
        record = outcome_records[entry_id]
        ent = entries_by_id.get(entry_id)
        job_id = record.get("job")
        if ent is None or not job_id:
            continue
        job_file, _err = read_json(
            queue_root / "done" / f"{job_id}.job.json")
        if not isinstance(job_file, dict):
            continue
        result = job_result(job_id) or {}
        staging_field = result.get("staging")
        if isinstance(staging_field, dict) and \
                staging_field.get("action") not in \
                (None, "kept", "kept-unharvested"):
            continue  # the runner already picked the staging up
        settled = ent.get("staging_pickup")
        settle_pickup(entry_id, job_id, job_file,
                      settled if isinstance(settled, dict) else None)

    # Direct-submit subjects: done jobs carrying no feeder entry
    # whose runner record left the staging standing. Their
    # pickup settles in their harvest record.
    done_dir = queue_root / "done"
    if done_dir.is_dir():
        for result_path in sorted(done_dir.glob("*.result.json")):
            result, err = read_json(result_path)
            if err is not None or not isinstance(result, dict):
                continue
            staging_field = result.get("staging")
            if not isinstance(staging_field, dict) or \
                    staging_field.get("action") not in \
                    ("kept", "kept-unharvested"):
                continue
            job_id = result.get("id")
            if not isinstance(job_id, str):
                continue
            job_file, _err = read_json(
                done_dir / f"{job_id}.job.json")
            if not isinstance(job_file, dict):
                continue
            if isinstance(job_file.get("feeder_entry"), str):
                continue  # a feeder subject, settled above
            harvest, _err = read_json(
                harvested_dir / f"{job_id}.json")
            settled = None
            if isinstance(harvest, dict) and \
                    isinstance(harvest.get("pickup"), dict):
                settled = harvest["pickup"]
            settle_pickup(None, job_id, job_file, settled)

    if mutations:
        # Merged onto a fresh read: entries staged mid-cycle survive.
        base = entries
        if not dry_run:
            fresh, err = read_json(registry_path)
            got = fresh.get("entries") if err is None \
                and isinstance(fresh, dict) else None
            base = got if isinstance(got, list) else entries
        by_id = {e.get("id"): e for e in base if isinstance(e, dict)}
        for entry_id, fields in mutations.items():
            if entry_id in by_id:
                by_id[entry_id].update(fields)
        entries = base
        if not dry_run:
            write_json_atomic(registry_path, {"entries": entries})

    if log_lines and not dry_run:
        with open(feeder_dir / "gpu-feeder.log", "a", encoding="utf-8") as f:
            f.write("\n".join(log_lines) + "\n")

    standing = [e["id"] for e in entries if isinstance(e, dict)
                and e.get("status", "staged") == "staged"]
    if dispatched:
        parts = []
        for d in dispatched:
            part = f"dispatched {d['entry']} as job {d['job']}"
            if d["lane"] == "cpu":
                part += " (cpu lane)"
            parts.append(part)
        action = "; ".join(parts)
        if plan["holds"]:
            # The other lane's head is held, and the state says why:
            # a dispatch in one lane never silences the other's hold.
            action += "; hold: " + "; ".join(plan["holds"])
        if plan["hold_texts"]:
            # A condition-held entry is a named wait in the same
            # read, dispatch or no dispatch (issue #2394).
            action += "; " + "; ".join(plan["hold_texts"])
    else:
        action = f"hold: {plan['why']}"
    state.update({
        "staged": standing, "staged_count": len(standing),
        "channel": {"running": running, "pending": pending},
        "cpu_lane": {"running": cpu_running, "pending": cpu_pending,
                     "cores": lane["cores"], "cap": lane["cap"],
                     "settings_source": lane_source},
        "condition_holds": [
            {"entry": e["id"],
             "after": (f"entry {e['after_entry']}"
                       if e.get("after_entry") is not None
                       else f"job {e['after_job']}"),
             "state": text, "kind": kind,
             "dead": kind in ("safety", "gap")}
            for e, text, kind in plan["condition_holds"]],
        "announcements": plan["announcements"],
        "dissolutions": dissolutions,
        "route_holds": [
            {"entry": e["id"], "route": route, "state": text}
            for e, route, text in plan["route_holds"]],
        "broken_routes": [
            {"route": route, "job": event["job"],
             "entry": event["entry"], "status": event["status"],
             "at": event["at"]}
            for route, event in sorted(broken_routes.items())],
        "chain_routes": [chain_routes[r] for r in sorted(chain_routes)],
        "chain_routes_problems": chain_problems,
        "board_list": board_info,
        "board_holds": [
            {"entry": e["id"],
             "issue": (board_cards or {}).get(
                 entry_issue_number(e), {}).get("issue"),
             "state": text}
            for e, text in plan["board_holds"]],
        "chain_reservations": plan["chain_reservations"],
        "chain_declaration_gaps": chain_gaps,
        "staging_awaiting_harvest": awaiting_harvest,
        "staging_holds": [
            {"entry": e.get("id"),
             "job": (e.get("staging_pickup") or {}).get("job"),
             "action": (e.get("staging_pickup") or {}).get("action"),
             "reason": (e.get("staging_pickup") or {}).get("reason")}
            for e in entries
            if isinstance(e.get("staging_pickup"), dict)
            and e["staging_pickup"].get("action") in
            ("kept-harvest-failed", "removal-failed")
        ] + direct_holds,
        "last_dispatch": dispatched[0] if dispatched else None,
        "last_dispatches": dispatched, "last_action": action,
    })
    return finish()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--queue-root", default=DEFAULT_QUEUE_ROOT)
    ap.add_argument("--dry-run", action="store_true",
                    help="compute and print the cycle; write nothing")
    args = ap.parse_args()
    state = run_cycle(Path(args.queue_root), dry_run=args.dry_run)
    print(state["last_action"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
