"""Trigger evals for the MCP tool descriptions (docs/design/mcp-server.md).

Adapted from the eval format in awesome-gamedev-agent-skills (Apache-2.0,
the same licence as DepthDriver; thank-you-repos audit 2026-12-06 §2):
an agent picks a tool from its DESCRIPTION alone, so this module keeps a
typed eval set — `should` (clearly belongs to one tool), `near-miss`
(shares keywords but belongs to a neighbour), `combo` (needs two tools),
`none` (no tool fits) — in trigger_evals.yaml and scores description-only
selection against it.

Since the surface consolidated into root tools with sub-operations
(issue #563), selection is two-stage, and the eval scores it that way:
the prompt first picks a root from the root tools' descriptions (the
family purpose plus the operation index an agent actually reads), then
picks the operation from that root's operation descriptions. A prompt
passes when both stages land on the expected operation's root and the
operation itself.

The scorer here is a transparent term-matching proxy, NOT an LLM judge:
it tokenises each prompt and each tool's name + description, weights terms
by inverse document frequency over the descriptions, boosts name tokens,
and penalises terms a description explicitly disowns in a
"Not for X, use Y" clause (the clause the source repo found most
effective for near-misses). It runs offline in unit tests, so a
description edit that makes two tools collide fails CI instead of a user.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import yaml

EVALS_PATH = Path(__file__).resolve().parent / "trigger_evals.yaml"

# A prompt whose best score stays below this fits no tool (the `none` type).
NONE_THRESHOLD = 4.0

_STOP = {
    "a", "an", "the", "of", "for", "to", "on", "in", "by", "with", "and",
    "or", "as", "at", "from", "into", "is", "it", "its", "this", "that",
    "these", "those", "i", "me", "my", "we", "you", "your",
    "just", "only", "so", "if", "when", "what", "how", "not", "there",
    "which", "who", "show", "tell", "give", "get", "make", "do", "does",
    "can", "please", "like", "given", "using", "use", "used", "am", "be",
    "then",
}

_NOT_FOR = re.compile(r"not for ([^.]+)", re.IGNORECASE)
_WORD = re.compile(r"[a-z0-9]+")


def _stem(word: str) -> str:
    """A light stem: plurals and verb endings fold to one form."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 5 and word.endswith("ing"):
        word = word[:-3]
        return word[:-1] if word[-1] == word[-2] else word
    if len(word) > 4 and word.endswith("ed"):
        word = word[:-2]
        return word[:-1] if word[-1] == word[-2] else word
    if len(word) > 4 and word.endswith("e"):
        return word[:-1]
    if len(word) > 6 and word.endswith("ly"):
        word = word[:-2]
    if len(word) > 6 and word.endswith("less"):
        return word[:-4]
    if len(word) > 4 and word.endswith("es"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def tokens(text: str) -> list[str]:
    """The meaningful stemmed words of a text, in order. One-letter
    fragments (the `s` of a possessive) carry no selection signal and
    are dropped."""
    return [_stem(w) for w in _WORD.findall(text.lower())
            if len(w) > 1 and w not in _STOP]


def load_evals(path: Path = EVALS_PATH) -> list[dict]:
    """The eval prompts: each {prompt, type, expect: [tool, ...]}."""
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return list(doc.get("prompts") or [])


def root_descriptions() -> list[dict]:
    """Every root tool's {name, description}, exactly as `tools/list`
    serves them — the first stage of selection (issue #563).

    Built from the server's own composition, without needing a game:
    the handlers are never called here.
    """
    from depthdriver.mcp.server import _root_tools
    return [{"name": t.name, "description": t.description} for t in _root_tools()]


def op_descriptions() -> list[dict]:
    """Every operation's {root, name, description}, from the server's own
    family lists — the second stage of selection (issue #563). The name
    is the operation's own (the imaging operations under their CLI
    names, as the `img` root serves them)."""
    from depthdriver.mcp.server import _family_ops
    return [{"root": family, "name": tool.name, "description": tool.description}
            for family, _purpose, ops in _family_ops() for tool in ops.values()]


def tool_descriptions() -> list[dict]:
    """Every operation's {name, description} — the flat list the eval set
    was written against, kept for the coverage and shape reads. The
    imaging operations carry their pre-consolidation `img_` names here,
    the names the eval prompts' neighbours still cite."""
    out = [{"name": op["name"], "description": op["description"]}
           for op in op_descriptions() if op["root"] != "img"]
    out += [{"name": f"img_{op['name']}", "description": op["description"]}
            for op in op_descriptions() if op["root"] == "img"]
    return out


class Scorer:
    """Term-matching selection over tool names + descriptions only."""

    def __init__(self, tools: list[dict]) -> None:
        self.tools = tools
        self._idf: dict[str, float] = {}
        self._positive: dict[str, set[str]] = {}
        self._negative: dict[str, set[str]] = {}
        self._names: dict[str, set[str]] = {}
        df: dict[str, int] = {}
        per_tool: dict[str, set[str]] = {}
        for tool in tools:
            name = tool["name"]
            desc = tool["description"]
            neg_text = " ".join(_NOT_FOR.findall(desc))
            pos_text = _NOT_FOR.sub(" ", desc)
            pos = set(tokens(pos_text))
            per_tool[name] = pos
            self._positive[name] = pos
            self._negative[name] = set(tokens(neg_text)) - pos
            self._names[name] = set(tokens(name.replace("_", " ").replace("-", " ")))
            for term in pos | self._names[name] | self._negative[name]:
                df[term] = df.get(term, 0) + 1
        total = max(len(tools), 1)
        self._idf = {t: math.log(1 + total / c) for t, c in df.items()}

    def score(self, prompt: str, name: str) -> float:
        terms = set(tokens(prompt))
        if not terms:
            return 0.0
        idf = self._idf
        # A term counts once, at the higher name weight when it is part of
        # the tool's name, else at the plain description weight.
        score = sum(idf.get(t, 0.0) for t in terms & (self._positive[name] - self._names[name]))
        score += 2.0 * sum(idf.get(t, 0.0) for t in terms & self._names[name])
        score -= 1.0 * sum(idf.get(t, 0.0) for t in terms & self._negative[name])
        # Length-normalised (issue #563): a paragraph-long description
        # must not beat a one-liner on matched-term mass alone — inside a
        # family, and in a root's index, the short entries are as much
        # candidates as the long ones.
        return score / (1.0 + math.log(max(len(self._positive[name] | self._names[name]), 2)))

    def rank(self, prompt: str) -> list[tuple[str, float]]:
        """All tools, best first (ties broken by name, so runs are stable)."""
        scored = [(t["name"], self.score(prompt, t["name"])) for t in self.tools]
        return sorted(scored, key=lambda row: (-row[1], row[0]))


def _expect_key(name: str, op_root: dict[str, str],
                img_ops: set[str]) -> tuple[str, str] | None:
    """An eval prompt's expected name as (root, operation): the imaging
    operations are expected under their pre-consolidation `img_` names,
    every other operation under its own name. A bare name shared by two
    roots (only `find`: the subjects search and the img template match)
    means the hand-registered one — the `img_` spelling is how a prompt
    expects the imaging one."""
    if name.startswith("img_"):
        return ("img", name[4:]) if name[4:] in img_ops else None
    root = op_root.get(name)
    return (root, name) if root is not None else None


def evaluate(roots: list[dict], ops: list[dict], prompts: list[dict]) -> dict:
    """Score every prompt: per-type accuracy plus every miss, in full.

    Selection is two-stage (issue #563): the prompt picks a root from
    the root descriptions, then an operation from that root's operation
    descriptions. Stage one scores the way the index is read: each
    root's purpose and each of its operation index lines are separate
    entries, and a root ranks by its BEST entry — an agent scans the
    index for the line it wants and calls that line's root, so a big
    family's hundred lines must not out-shout a small family's three
    by sheer term mass. should / near-miss pass when the expected
    operation's root ranks first among roots and the operation ranks
    first inside it; combo passes when the expected operations' roots
    are the top roots (in any order) and each operation ranks first
    inside its own root; none passes when the best root score stays
    below NONE_THRESHOLD.
    """
    from depthdriver.mcp.server import _op_gloss

    entries = []
    for root in roots:
        purpose = root["description"].partition(" Operations:")[0]
        entries.append({"name": root["name"], "description": purpose})
    for op in ops:
        entries.append({"name": f"{op['root']}:{op['name']}",
                        "description": f"{op['name']} — {_op_gloss(op['description'])}"})
    entry_scorer = Scorer(entries)
    entry_root = {entry["name"]: entry["name"].split(":")[0] for entry in entries}

    def rank_roots(prompt: str) -> list[tuple[str, float]]:
        best: dict[str, float] = {}
        for name, score in entry_scorer.rank(prompt):
            root = entry_root[name]
            if root not in best:
                best[root] = score
        return sorted(best.items(), key=lambda row: (-row[1], row[0]))
    # Hand-registered roots win a shared bare name (see _expect_key):
    # compose img first so the hand families overwrite it.
    op_root = {op["name"]: op["root"] for op in ops if op["root"] == "img"}
    op_root.update({op["name"]: op["root"] for op in ops if op["root"] != "img"})
    img_ops = {op["name"] for op in ops if op["root"] == "img"}
    by_root: dict[str, list[dict]] = {}
    for op in ops:
        by_root.setdefault(op["root"], []).append(
            {"name": op["name"], "description": op["description"]})
    op_scorers = {root: Scorer(group) for root, group in by_root.items()}

    def pick(prompt: str) -> tuple[list[tuple[str, float]], dict[str, list[str]]]:
        ranked_roots = rank_roots(prompt)
        op_tops = {root: [name for name, _s in op_scorers[root].rank(prompt)]
                   for root, _score in ranked_roots}
        return ranked_roots, op_tops

    by_type: dict[str, dict] = {}
    misses: list[dict] = []
    for row in prompts:
        kind = row["type"]
        expect = list(row.get("expect") or [])
        ranked_roots, op_tops = pick(row["prompt"])
        top_roots = [name for name, _score in ranked_roots]
        if kind == "none":
            ok = ranked_roots[0][1] < NONE_THRESHOLD
            got = [f"{top_roots[0]}/{op_tops[top_roots[0]][0]}"] if not ok else []
        else:
            keys = [_expect_key(name, op_root, img_ops) for name in expect]
            want: dict[str, list[str]] = {}
            for key in keys:
                if key is not None:
                    want.setdefault(key[0], []).append(key[1])
            got = [f"{root}/{op}" for root in top_roots[:len(want)]
                   for op in op_tops[root][:len(want.get(root, [1]))]]
            ok = (len(keys) == len(expect) and all(key is not None for key in keys)
                  and set(top_roots[:len(want)]) == set(want)
                  and all(set(op_tops[root][:len(want_ops)]) == set(want_ops)
                          for root, want_ops in want.items()))
        bucket = by_type.setdefault(kind, {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += int(ok)
        if not ok:
            misses.append({"prompt": row["prompt"], "type": kind,
                           "expect": expect, "got": got,
                           "top": [(n, round(s, 2)) for n, s in ranked_roots[:3]]})
    for bucket in by_type.values():
        bucket["accuracy"] = bucket["passed"] / bucket["total"] if bucket["total"] else 1.0
    covered = {name for row in prompts if row["type"] == "should"
               for name in (row.get("expect") or [])}
    flat = tool_descriptions()
    return {"by_type": by_type, "misses": misses,
            "tools": len(ops), "roots": len(roots), "prompts": len(prompts),
            "should_coverage": sorted(covered),
            "uncovered": sorted(t["name"] for t in flat if t["name"] not in covered)}


def format_report(result: dict) -> str:
    lines = [f"trigger evals: {result['prompts']} prompts over {result['tools']} tools"]
    for kind in ("should", "near-miss", "combo", "none"):
        bucket = result["by_type"].get(kind)
        if bucket:
            lines.append(f"  {kind}: {bucket['passed']}/{bucket['total']}"
                         f" ({bucket['accuracy']:.0%})")
    if result["uncovered"]:
        lines.append(f"  tools with no should prompt: {', '.join(result['uncovered'])}")
    for miss in result["misses"]:
        lines.append(f"  MISS [{miss['type']}] {miss['prompt']!r}"
                     f" expect={miss['expect']} got={miss['got']} top={miss['top']}")
    return "\n".join(lines)
