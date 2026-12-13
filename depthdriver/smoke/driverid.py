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
shape: the case's driver kind, a hash of the code the run travels,
and the run-path files hashed whole. The code hash is a source
closure, the judge identity's own mechanism (judgeid's walker,
shared): starting from `drivers.run.plan` and `drivers.run.run`, it
follows every DepthDriver function and module constant the run path
reaches — the workflow pick, the prompt composition, the fill and
its read-back proof, the client's queue and wait. A review-kind run
travels one more leg — the review driver's `comfy_asker`, which
builds the ask its workflow runs under — so the review kind's roots
add it, and an edit there stales exactly the review cases.

The closure alone cannot see everything the audit proved must
stale a case: a function appended to a run-path file but called by
nothing is reached by no walk, yet the file the run loads is not
the file the pass was proved under. So the three run-path modules
are also hashed whole, the dataset part's whole-file idiom
(commandcase.py): any edit to `drivers/run.py`,
`comfy/workflows.py` or `comfy/client.py` — reached or not —
stales every case whose run travels the ComfyUI path. The op and
command cases carry no driver part: their runs travel no ComfyUI
path (the ops execute in-process; the command case runs the dataset
exporter, whose own file its payload already hashes).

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

import importlib
from pathlib import Path

from depthdriver.smoke.casecore import _file_hash
from depthdriver.smoke.judgeid import _Closure, _hash

# The run path's three modules, hashed whole beside the closure: an
# edit no walk reaches (a function appended and not yet called — the
# audit's own experiment) still changes the file a run loads, so it
# still stales the cases that run through it.
_RUN_FILES = ("depthdriver.drivers.run", "depthdriver.comfy.workflows",
              "depthdriver.comfy.client")

# One closure for the whole process: the kinds' subtrees overlap
# heavily (every kind walks plan/run), and the units are facts about
# the checkout, which does not change under a running process.
_CLOSURE = _Closure()


def _roots(kind: str | None) -> list:
    """The run path's entry points for one driver kind: the driver's
    plan and run, for every kind — plus, for the review kind, the
    review driver's asker, the one leg of the path that kind alone
    travels (a workflow review case is asked through it; an action
    whose kind is review is judged from its reading)."""
    from depthdriver.drivers import run as run_driver

    roots = [run_driver.plan, run_driver.run]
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


def _file_parts() -> dict[str, str]:
    """The run-path modules' whole-file hashes, by dotted name: the
    dataset part's idiom — the hash is of the file's bytes, a fact
    about the checkout, never a machine path."""
    parts = {}
    for name in _RUN_FILES:
        module = importlib.import_module(name)
        parts[name] = _file_hash(Path(module.__file__))
    return parts


_FILES_CACHE: dict[str, str] | None = None


def _files() -> dict[str, str]:
    global _FILES_CACHE
    if _FILES_CACHE is None:
        _FILES_CACHE = _file_parts()
    return _FILES_CACHE


def part(kind: str | None) -> dict:
    """The driver component of a case's fingerprint: the case's
    driver kind, the identity of the code its run travels (the
    source closure of the run path for that kind), and the run-path
    files hashed whole — so a change to any of them stales the case
    through the ordinary machinery, the way a judge change does."""
    return {"kind": kind,
            "code": _hash({"kind": kind, "units": driver_sources(kind)}),
            "files": dict(_files())}
