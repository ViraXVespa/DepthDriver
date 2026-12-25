"""The driver identity: which run path a case's run travels, and which
version of that path.

A case's fingerprint covers what the case is made of — its workflow,
its definition, its fixtures — and, since issue #717, the judge that
reads its result. It did not cover the other half of the run: the code
that turns the saved workflow into the graph ComfyUI actually
receives. A pass said "this setup was proved", but an edit to
`drivers/run.py` (plan/fill/run), `comfy/workflows.py` (`to_api`, the
DD:* fill, `splice`) or `comfy/client.py` (upload, queue, wait,
outputs) left every old pass reading fresh — issue #1754's audit
appended an unused function to all three files and recomputed all
122 fingerprints: none moved. A regression in the fill is exactly
the "everything was planned but nothing was wired" failure the cases
exist to catch, and no case re-ran for it; only a hand `--force` did.

So the fingerprint's driver part is an identity, on the judge part's
shape: the case's driver kind, and a hash of the code the run
travels. The code hash is a source closure, the judge identity's own
mechanism (judgeid's walker, shared): starting from
`drivers.run.plan`, `drivers.run.run` and the local route's
execution leg (`drivers.backends.ComfyBackend.execute`, a root
since the substitution seam moved the execution behind the backend
contract, issue #1808), it follows every
DepthDriver function and module constant the run path reaches — the
workflow pick, the prompt composition, the fill and its read-back
proof, the client's queue and wait. A review-kind run travels one
more leg — the review driver's `comfy_asker`, which builds the ask
its workflow runs under — so the review kind's roots add it, and an
edit there stales exactly the review cases.

Issue #1754 also hashed the three run-path modules whole beside the
closure, against an edit no walk reaches: a function appended to a
run-path file but called by nothing is reached by no walk, yet the
file the run loads is not the file the pass was proved under. Issue
#2132's determination retired that component. The measured ground:
a 23-line change to `comfy.workflows.splice` (issue #1928) moved 95
of 122 fingerprints — every one of them through the whole-file
hash, because splice stands in no kind's closure. Splice is
exercised by exactly one route, the studio's chain compile, which
no smoke case travels: workflow cases run through `drivers.run`,
and action cases run their step jobs one by one. The Author's
no-drain ruling prices that churn — a moved fingerprint alone never
re-owes a documented failure — and whole-file hashing manufactures
moved fingerprints at file scale for line-scale changes in material
most cases never exercise. So the driver part's grain is the
per-action closure (issue #2132, recorded on its face): a case's
fingerprint covers the driver material its own action exercises,
derived from the case's own declaration — its driver path, keyed by
its kind — not from file membership. An edit to code the path
reaches stales exactly the cases whose closures include it; an edit
to material no case's path reaches (splice, `api_to_ui`,
`graph_problems`) stales none. The #1754 trade is taken knowingly:
an unreached append changes no code any run executes, and the
audit's underlying concern — a run-path regression leaving proved
passes standing — remains covered for every function the path
actually calls, the set a regression can act through.

Issue #2601 takes the grain one step finer. The per-kind closure
still mixes legs a given case's run cannot exercise: the voiceless
floor and the subject-LoRA tier inside `plan` are gated on
subject-record content no case-built subject carries; the panels
composition is gated on a named panel exactly one case names; the
request's panel identity is consumed only on the agent route no
case travels. Moves 104, 105 and 107 each landed one such leg and
owed re-runs for all 95 tracked cases; move 109's panels words owed
the same 95 for the one case that speaks them. So the driver part
is a set of leg hashes: the path's gated subtrees stand as units of
their own (the record read, the floor and the LoRA tier extracted
in drivers/run.py and data/lora.py; the panel identity in
drivers/backends.py), each leg is hashed from its own closure, and
the core is walked with the leg roots cut out, so a leg's code
stands in no core identity. A case's part carries the legs its run
exercises (`exercised_legs`), derived from its own declaration the
way its kind already is. A leg no case exercises stands in no
fingerprint: its next change owes zero re-runs, and its move
record can say so in those words.

The op and command cases carry no driver part: their runs travel
no ComfyUI path (the ops execute in-process; the command case runs
the dataset exporter, whose own file its payload already hashes).

The kind keys the part the way the judge kind keys the judge part.
Workflow cases key on their workflow's kind; action cases on their
action's workflow kind — including the actions that declare none:
the studio walk that brings a subject to an action's step, and the
setups an action declares, run generation through the same path, so
a run-path regression falsifies their passes the same way. The
sources are hashed, never executed, so derivation stays a pure
read, the same posture as the rest of case derivation.
"""
from __future__ import annotations

from depthdriver.smoke.judgeid import _Closure, _hash

# The driver identity's legs (issue #2601): the run path's named
# subtrees, each with its own closure, so a case's part carries a
# hash per leg its run exercises and no others. The core is every
# kind's shared path; the rest are gated — on a kind, on a step's
# declaration, on record content, on a route — and the gates are
# what `exercised_legs` reads.
LEGS = ("core", "review", "panels", "subject-record", "agent-request")


def _leg_roots(leg: str) -> list:
    """One leg's entry points. The core's are the driver's plan and
    run — plus the local route's execution leg,
    `ComfyBackend.execute`, which the run delegates to since the
    substitution seam (issue #1808): the walker records a reached
    class whole but does not follow its methods' references, so the
    execute function stands as a root, keeping the client's queue
    and wait, the telemetry wrap and the host read inside the
    closure. The review leg's root is the review driver's asker, the
    one leg of the path that kind alone travels (a workflow review
    case is asked through it; an action whose kind is review is
    judged from its reading). The panels leg is rooted at the
    composition a panels step's run speaks — the panel words and
    the cast lend plan feeds from. The subject-record leg is the
    record read and its two consumers in drivers/run.py. The
    agent-request leg is the request's panel identity."""
    from depthdriver.drivers import backends as backends_driver
    from depthdriver.drivers import run as run_driver

    if leg == "core":
        return [run_driver.plan, run_driver.run,
                backends_driver.ComfyBackend.execute]
    if leg == "review":
        from depthdriver.drivers.review import comfy_asker

        return [comfy_asker]
    if leg == "panels":
        from depthdriver.style import panels as panel_comp

        return [panel_comp.panel_words, panel_comp.cast_lend]
    if leg == "subject-record":
        return [run_driver._subject_record, run_driver._voiceless_floor,
                run_driver._subject_tier]
    if leg == "agent-request":
        return [backends_driver.panel_identity]
    raise KeyError(leg)


def _key(fn) -> tuple[str, str]:
    return (fn.__module__, fn.__qualname__)


# One closure per leg for the whole process: the legs' subtrees
# overlap (legs walk shared helpers), and the units are facts about
# the checkout, which does not change under a running process. Each
# leg's walk is blocked on every other leg's roots, so a leg's
# gated subtree stands in its own identity alone: the core holds
# none of the legs' code, and no leg re-imports another's — the
# review asker, for one, plans its ask through `plan` with no
# store, no subject and no panel, so its walk stops at the core's
# roots and at the gated legs plan carries, and the ask's identity
# is the asker's own subtree. Shared helpers a leg reaches stand in
# that leg: they are code its runs travel.
_LEG_CLOSURES: dict[str, _Closure] = {}
_SOURCES_CACHE: dict[str, dict[str, str]] = {}


def _leg_closure(leg: str) -> _Closure:
    if leg not in _LEG_CLOSURES:
        blocked = frozenset(_key(root) for other in LEGS if other != leg
                            for root in _leg_roots(other))
        _LEG_CLOSURES[leg] = _Closure(blocked=blocked)
    return _LEG_CLOSURES[leg]


def _closure(closure: _Closure, roots: list) -> dict[str, str]:
    keys: set[str] = set()
    for root in roots:
        keys |= closure.add_function(root)
    return {key: closure.units[key] for key in sorted(keys)}


def leg_sources(leg: str) -> dict[str, str]:
    """The source units one leg's identity is made of, by dotted
    name — kept readable so a test (or a person) can see exactly
    which code a leg covers."""
    if leg not in _SOURCES_CACHE:
        _SOURCES_CACHE[leg] = _closure(_leg_closure(leg), _leg_roots(leg))
    return _SOURCES_CACHE[leg]


def _step_needs_panels(type_id: str, step: str) -> bool:
    """Whether a type's step declares `needs: panels` — read from
    the template type file, the same file the case's `type_file`
    part hashes and the same declaration plan's panels refusal
    reads through the game's copy of the file; the server
    derivation reads the file the same way (cases.py)."""
    from depthdriver import PKG_DIR, yamlio

    type_file = (PKG_DIR / "templates" / "project" / "depthdriver"
                 / "types" / f"{type_id}.yaml")
    if not type_file.is_file():
        return False
    steps = (yamlio.load(type_file) or {}).get("steps") or []
    for spec in steps:
        if isinstance(spec, dict) and spec.get("id") == step:
            return "panels" in (spec.get("needs") or [])
    return False


def exercised_legs(*, case_kind: str, driver_kind: str | None,
                   type_id: str | None = None,
                   step: str | None = None) -> tuple[str, ...]:
    """The legs one case's run exercises, derived from the case's
    own declaration — the carrier rule for each leg:

    - `core`: every case with a driver part; the shared run path.
    - `review`: the review driver kind's cases — the asker is that
      kind's leg of the path, as it has been since #1754.
    - `panels`: action cases whose step declares `needs: panels` —
      plan speaks the panels composition only for a named panel,
      and only a panels step's run names one. A workflow case is
      planned with no panel and never carries it.
    - `subject-record`: no case. The floor and the LoRA tier read
      subject-record content — a lore description, a `lora` entry —
      and no case's declaration or construction presents either:
      the catalog declares neither, and the runner builds its
      subjects with empty facet values and never registers a LoRA.
    - `agent-request`: no case. The request's panel identity is
      consumed only on the agent route, and no case names a
      backend: the runner's runs travel the local route.

    The last two are derivations, not exceptions: a construction
    that learns to present record content, or to name a route,
    joins this derivation in the same act — and the carrier sets
    are pinned in the tests, so a change in what cases exercise
    trips a read instead of silently under-staling."""
    legs = ["core"]
    if driver_kind == "review":
        legs.append("review")
    if (case_kind == "action" and type_id and step
            and _step_needs_panels(type_id, step)):
        legs.append("panels")
    return tuple(legs)


def part(kind: str | None, *, case_kind: str = "workflow",
         type_id: str | None = None, step: str | None = None) -> dict:
    """The driver component of a case's fingerprint: the case's
    driver kind, and one hash per leg of the run path its run
    exercises (see `exercised_legs`) — so a change to a leg stales
    exactly the cases whose runs exercise it through the ordinary
    machinery, the way a judge change does, and a change to a leg
    no case exercises stales none of them (issue #2601)."""
    legs = exercised_legs(case_kind=case_kind, driver_kind=kind,
                          type_id=type_id, step=step)
    return {"kind": kind,
            "legs": {leg: _hash({"kind": kind, "leg": leg,
                                 "units": leg_sources(leg)})
                     for leg in legs}}
