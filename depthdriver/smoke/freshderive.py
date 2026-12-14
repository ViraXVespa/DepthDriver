"""Deriving the smoke cases with the checkout's current code, from
a process whose own code is older (issue #1978).

A long-lived process — the studio — derives the smoke cases with
the modules it imported when it started. When the checkout under
it moves (a deploy fast-forwards it), its derivation keeps the
superseded judges' identities, so verdicts those judges gave read
as current in every figure the process computes. The process
cannot reload itself, but it can ask the checkout what its cases
are now: this module is that ask. Run as a module
(`python -m depthdriver.smoke.freshderive`) in a fresh interpreter
whose import path is the checkout, it derives the cases with the
checkout's code as it stands and prints them as JSON; the caller
rebuilds the Case records from that JSON and computes with them.

The record a case crosses the process boundary as is the Case
dataclass's own fields, in JSON shapes. The fingerprint is
computed on the far side, by the far side's code — that is the
point — and travels as a string, so what the caller compares
ledger entries against is exactly what the checkout's current
code derives. Tuples nested inside the run record and the
fingerprint parts keep their JSON shape (lists), the shape the
ledger itself stores those records in; the two tuple fields of
the dataclass itself are restored as tuples on the way back.

A fresh derivation that cannot be read — the checkout mid-move,
its code broken, the interpreter failing — raises
FreshDerivationError. The caller decides what an unreadable fresh
derivation means for its surface; here it is only named.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from depthdriver import REPO_DIR
from depthdriver.smoke.casecore import Case


class FreshDerivationError(Exception):
    """The fresh derivation could not be read: the subprocess
    failed, timed out, or printed something that is not the case
    list. The message names which."""


def case_to_dict(case: Case) -> dict:
    """One case as the JSON-ready record it crosses processes as:
    the dataclass's fields, tuples as lists (JSON's only sequence),
    everything else as it stands — the run record and the
    fingerprint parts are already JSON-shaped by construction."""
    return asdict(case)


def case_from_dict(doc: dict) -> Case:
    """Rebuild a Case from its record. The dataclass's two tuple
    fields are restored to tuples; the run record and the parts
    keep the JSON shape they crossed in."""
    out = dict(doc)
    out["workflows"] = tuple(out.get("workflows") or ())
    out["models"] = tuple(out.get("models") or ())
    return Case(**out)


def dump_cases() -> str:
    """Derive this process's cases and render them as the JSON the
    module prints. This process's code is the point: run under the
    checkout's import path, the derivation is the checkout's."""
    from depthdriver.smoke.cases import derive_cases

    return json.dumps([case_to_dict(c) for c in derive_cases()],
                      default=str)


def load_cases(text: str) -> list[Case]:
    """Rebuild the cases from a fresh derivation's printed JSON.
    Anything that is not a list of case records is refused in
    plain words — a half-written or foreign output is not a
    derivation."""
    try:
        doc = json.loads(text)
    except ValueError as exc:
        raise FreshDerivationError(
            f"the fresh derivation printed no readable case list: {exc}"
        ) from None
    if not isinstance(doc, list) or not all(isinstance(d, dict) for d in doc):
        raise FreshDerivationError(
            "the fresh derivation printed something that is not a case list")
    try:
        return [case_from_dict(d) for d in doc]
    except (TypeError, ValueError) as exc:
        raise FreshDerivationError(
            f"the fresh derivation's cases do not rebuild: {exc}") from None


def derive_fresh(root: Path | None = None, *, timeout: float = 240.0) -> list[Case]:
    """The cases the checkout's current code derives, read in a
    fresh interpreter. `root` is the checkout (the tests name one);
    production leaves it None and the checkout is the one this
    code lives in — the only tree a fresh derivation can mean.
    The interpreter is this process's own, with the checkout first
    on its import path and as its working directory, so the
    `depthdriver` it imports and the files it reads are the
    checkout's as they now stand, not the caller's loaded copies."""
    root = Path(root) if root is not None else REPO_DIR
    env = dict(os.environ)
    path = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(root) if not path else f"{root}{os.pathsep}{path}"
    try:
        done = subprocess.run(
            [sys.executable, "-m", "depthdriver.smoke.freshderive"],
            cwd=root, env=env, capture_output=True, text=True,
            timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise FreshDerivationError(
            f"the fresh derivation could not be run: {exc}") from None
    if done.returncode != 0:
        tail = (done.stderr or "").strip().splitlines()
        raise FreshDerivationError(
            "the fresh derivation failed"
            + (f": {tail[-1]}" if tail else " with no word why"))
    return load_cases(done.stdout)


def main() -> None:
    """The module as the fresh interpreter runs it: derive, print.
    A derivation failure exits nonzero with the refusal on stderr,
    so the caller names a failed read, never a silent empty list."""
    try:
        sys.stdout.write(dump_cases())
    except Exception as exc:  # the refusal is the output, in words
        print(f"fresh derivation refused: {exc}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
