#!/usr/bin/env python3
"""Scan commit messages for the strings that must not travel in them.

A commit message is a public surface with one armed reader: the CI
host reads the head commit's message for skip directives — the
bracketed verb/target forms and the checks trailer — and suppresses
every workflow run when one stands there, while the suppressed state
reads green (issue #2133). The directive is an unauthenticated
off-switch that travels in ordinary prose, so this scan refuses it at
the first door, the pre-PR gate, alongside the house-private strings
a commit message must not carry into a public repo's history.

The refused strings are never written literally in this module, its
tests, or any output: each is assembled at runtime from fragments
(the release check's construction for the scrubbed term), and a hit
names its class only — never the string. A future edit that needs
the literal to make a test pass has misunderstood the tool.

The registry is the extension point: a class is a name (the
description a hit prints) plus its fragments. The private-strings
sweep denominated on issue #2133 is the source of future entries —
add them here, as fragments, with the class's name beside them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# The words, in pieces. No assembled form stands in this file.
_VERB = "sk" + "ip"
_SHORT = "c" + "i"
_LONG = "act" + "ions"
_NEG = "n" + "o"
_FIELD = "che" + "cks"
_AFFIRM = "tr" + "ue"
_TERM = "stanky" + "verse"


def _bracketed_forms() -> tuple[str, ...]:
    """The bracketed directives: the verb before or after each
    target, plus the negated form over the short target."""
    bodies = []
    for target in (_SHORT, _LONG):
        bodies.append(_VERB + " " + target)
        bodies.append(target + " " + _VERB)
    bodies.append(_NEG + " " + _SHORT)
    return tuple("[" + body + "]" for body in bodies)


_TRAILER = re.compile(
    r"(?im)^[ \t]*" + re.escape(_VERB + "-" + _FIELD)
    + r"[ \t]*:[ \t]*" + re.escape(_AFFIRM) + r"[ \t]*$")


@dataclass(frozen=True)
class Refusal:
    """One refused class: the name a hit prints, and the fragments
    it matches — substrings assembled at import, and line patterns
    for the forms that only count standing as a trailer line."""

    name: str
    needles: tuple[str, ...] = ()
    line_patterns: tuple[re.Pattern, ...] = ()

    def hits(self, message: str) -> bool:
        low = message.lower()
        if any(needle in low for needle in self.needles):
            return True
        return any(pattern.search(message) for pattern in self.line_patterns)


# The registry's initial contents, denominated on PR #2162's record:
# the CI-skip directive in its bracketed and trailer forms, and the
# house-private name the G-3 scrub removed from this repo's history.
REGISTRY: tuple[Refusal, ...] = (
    Refusal("CI-skip directive, bracketed form", needles=_bracketed_forms()),
    Refusal("CI-skip directive, trailer form", line_patterns=(_TRAILER,)),
    Refusal("house-private name (the scrubbed term)", needles=(_TERM,)),
)


def scan_message(message: str) -> list[str]:
    """The names of the registry classes `message` carries, in
    registry order. The refused strings are never returned, printed
    or logged — a hit names its class only."""
    return [entry.name for entry in REGISTRY if entry.hits(message)]


def redact(text: str) -> str:
    """`text` with every refused span replaced by its class name in
    brackets — the only form in which a carrying text may be quoted:
    a report about a hit (a commit's subject, say) must not become a
    fresh carrier of the string it names."""
    out = text
    for entry in REGISTRY:
        marker = "<refused: " + entry.name + ">"
        for needle in entry.needles:
            out = re.sub(re.escape(needle), marker, out, flags=re.I)
        for pattern in entry.line_patterns:
            out = pattern.sub(marker, out)
    return out
