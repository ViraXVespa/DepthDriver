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
per-action closure (issue #2132, denominated on its face): a case's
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

# One closure for the whole process: the kinds' subtrees overlap
# heavily (every kind walks plan/run), and the units are facts about
# the checkout, which does not change under a running process.
_CLOSURE = _Closure()


def _roots(kind: str | None) -> list:
    """The run path's entry points for one driver kind: the driver's
    plan and run, for every kind — plus the local route's execution
    leg, `ComfyBackend.execute`, which the run delegates to since the
    substitution seam (issue #1808): the walker records a reached
    class whole but does not follow its methods' references, so the
    execute function stands as a root the way the review kind's
    asker does, keeping the client's queue and wait, the telemetry
    wrap and the host read inside the closure. Plus, for the review
    kind, the review driver's asker, the one leg of the path that
    kind alone travels (a workflow review case is asked through it;
    an action whose kind is review is judged from its reading)."""
    from depthdriver.drivers import backends as backends_driver
    from depthdriver.drivers import run as run_driver

    roots = [run_driver.plan, run_driver.run,
             backends_driver.ComfyBackend.execute]
    if kind == "review":
        from depthdriver.drivers.review import comfy_asker

        roots.append(comfy_asker)
    return roots


def _closure(roots: list) -> dict[str, str]:
    keys: set[str] = set()
    for root in roots:
        keys |= _CLOSURE.add_function(root)
    return {key: _CLOSURE.units[key] for key in sorted(keys)}


_SOURCES_CACHE: dict[str | None, dict[str, str]] = {}


def driver_sources(kind: str | None) -> dict[str, str]:
    """The source units one driver kind's identity is made of, by
    dotted name — kept readable so a test (or a person) can see
    exactly which code a case's run travels."""
    if kind not in _SOURCES_CACHE:
        _SOURCES_CACHE[kind] = _closure(_roots(kind))
    return _SOURCES_CACHE[kind]


def part(kind: str | None) -> dict:
    """The driver component of a case's fingerprint: the case's
    driver kind, and the identity of the code its run travels (the
    source closure of the run path for that kind) — so a change to
    material the run reaches stales the case through the ordinary
    machinery, the way a judge change does, and a change to material
    no case's path reaches stales none of them (issue #2132)."""
    return {"kind": kind,
            "code": _hash({"kind": kind, "units": driver_sources(kind)})}
