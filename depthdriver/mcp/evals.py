"""Trigger evals for the MCP tool descriptions (docs/design/mcp-server.md).

Adapted from the eval format in awesome-gamedev-agent-skills (Apache-2.0,
the same licence as DepthDriver; thank-you-repos audit 2026-12-06 §2):
an agent picks a tool from its DESCRIPTION alone, so this module keeps a
typed eval set — `should` (clearly belongs to one tool), `near-miss`
(shares keywords but belongs to a neighbour), `combo` (needs two tools),
`none` (no tool fits) — in trigger_evals.yaml and scores description-only
selection against it.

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
    """The meaningful stemmed words of a text, in order."""
    return [_stem(w) for w in _WORD.findall(text.lower()) if w not in _STOP]


def load_evals(path: Path = EVALS_PATH) -> list[dict]:
    """The eval prompts: each {prompt, type, expect: [tool, ...]}."""
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return list(doc.get("prompts") or [])


def tool_descriptions() -> list[dict]:
    """Every MCP tool's {name, description}, from the server's own lists.

    Built from the same tool definitions `tools/list` serves, without
    needing a game: the handlers are never called here.
    """
    from depthdriver.imaging.cli import TOOLS as IMG_TOOLS
    from depthdriver.mcp.server import (_build_tools, _catalog_tools,
                                        _check_tools, _data_tools,
                                        _feedback_tools, _job_tools,
                                        _server_tools, _status_tools)
    out = [{"name": t.name, "description": t.description}
           for group in (_data_tools(), _catalog_tools(), _build_tools(),
                         _check_tools(), _job_tools(), _status_tools(),
                         _feedback_tools(), _server_tools())
           for t in group]
    out += [{"name": f"img_{name}", "description": help_}
            for _group, name, help_, _setup, _run in IMG_TOOLS]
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
        return score

    def rank(self, prompt: str) -> list[tuple[str, float]]:
        """All tools, best first (ties broken by name, so runs are stable)."""
        scored = [(t["name"], self.score(prompt, t["name"])) for t in self.tools]
        return sorted(scored, key=lambda row: (-row[1], row[0]))


def evaluate(tools: list[dict], prompts: list[dict]) -> dict:
    """Score every prompt: per-type accuracy plus every miss, in full.

    should / near-miss pass when the expected tool ranks first; combo
    passes when the two expected tools are the top two (in any order);
    none passes when the best score stays below NONE_THRESHOLD.
    """
    scorer = Scorer(tools)
    by_type: dict[str, dict] = {}
    misses: list[dict] = []
    for row in prompts:
        kind = row["type"]
        expect = list(row.get("expect") or [])
        ranked = scorer.rank(row["prompt"])
        top = [name for name, _score in ranked[:max(len(expect), 1)]]
        if kind == "none":
            ok = ranked[0][1] < NONE_THRESHOLD
            got = top if ranked[0][1] >= NONE_THRESHOLD else []
        elif kind == "combo":
            ok = set(top[:2]) == set(expect)
            got = top[:2]
        else:
            ok = bool(expect) and top[0] == expect[0]
            got = top[:1]
        bucket = by_type.setdefault(kind, {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += int(ok)
        if not ok:
            misses.append({"prompt": row["prompt"], "type": kind,
                           "expect": expect, "got": got,
                           "top": [(n, round(s, 2)) for n, s in ranked[:3]]})
    for bucket in by_type.values():
        bucket["accuracy"] = bucket["passed"] / bucket["total"] if bucket["total"] else 1.0
    covered = {name for row in prompts if row["type"] == "should"
               for name in (row.get("expect") or [])}
    return {"by_type": by_type, "misses": misses,
            "tools": len(tools), "prompts": len(prompts),
            "should_coverage": sorted(covered),
            "uncovered": sorted(t["name"] for t in tools if t["name"] not in covered)}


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
