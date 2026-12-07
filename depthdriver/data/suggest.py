"""Tag suggestions (spec item `tag-picking`, decided question 42): a local model
proposes tags for a subject from its recorded words, and a person accepts the
ones they want. Suggestions are never written anywhere by this module — the
answers are a list to pick from. Accepting goes through the ordinary data
layer (`set_field` on the `tags` facet), so accepted tags are normal subject
tags and join the tag pool like hand-written ones.

One shape serves every surface: `suggest_tags(store, type, id, ask)` builds
the subject's context (its name, its description and lore words, the names and
tags of the subjects it links to, and the tags it already has), hands it to
`ask` — a callable that returns candidate words — and cleans the answer
(trimmed, one of each, nothing the subject already has, at most MAX_TAGS).
The studio's real backend passes `ollama_ask` (the machine's local model, via
the host file's [ollama] url); practice mode passes `fake_ask`, which is
deterministic and runs no model at all.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Callable

from depthdriver.config.host import DEFAULTS
from depthdriver.core.store import Store
from depthdriver.data import get, graph

MAX_TAGS = 8
_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)?")
# Words that carry no tag meaning on their own; the fake suggester skips them,
# and they are listed here so the demo shim can mirror the fake exactly.
STOPWORDS = frozenset({
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "is", "it", "its",
    "with", "without", "from", "by", "at", "as", "was", "were", "are", "be",
    "has", "have", "had", "this", "that", "these", "those", "one", "all",
})

Ask = Callable[[dict], list]


def _facet_text(doc: dict) -> str:
    """A subject's own words: every text field of its non-table facets, in facet order."""
    parts: list[str] = []
    for fid, val in (doc.get("facets") or {}).items():
        if fid == "tags":
            continue
        if isinstance(val, str):
            parts.append(val)
        elif isinstance(val, dict):
            parts.extend(v for v in val.values() if isinstance(v, str))
        elif isinstance(val, list):
            parts.extend(v for v in val if isinstance(v, str))
    return "\n".join(parts)


def tag_context(store: Store, type_id: str, subject_id: str) -> dict:
    """What a suggester may read about one subject: its name and type, its own
    words, the tags it already has, and the names and tags of its neighbours."""
    doc = get(store, type_id, subject_id)
    linked = []
    for n in graph(store, type_id, subject_id)["neighbours"]:
        other = store.load(n["id"])
        linked.append({"name": n.get("name") or n["id"],
                       "tags": [t for t in (other.get("facets") or {}).get("tags") or [] if isinstance(t, str)]})
    return {"type": type_id, "id": subject_id, "name": doc["name"],
            "text": _facet_text(doc),
            "tags": [t for t in (doc.get("facets") or {}).get("tags") or [] if isinstance(t, str)],
            "linked": linked}


def clean_tags(candidates: list, existing: list[str]) -> list[str]:
    """An answer, tidied: trimmed words, one of each, nothing already a tag, capped."""
    out: list[str] = []
    seen = {t.strip().lower() for t in existing}
    for cand in candidates or []:
        if not isinstance(cand, str):
            continue
        tag = " ".join(cand.strip().strip("-•*").split())
        if not tag or len(tag) > 40 or tag.lower() in seen:
            continue
        seen.add(tag.lower())
        out.append(tag)
        if len(out) >= MAX_TAGS:
            break
    return out


def suggest_tags(store: Store, type_id: str, subject_id: str, ask: Ask) -> dict:
    """Tags a model proposes for one subject, to accept or ignore. Writes nothing."""
    ctx = tag_context(store, type_id, subject_id)
    return {"suggestions": clean_tags(list(ask(ctx)), ctx["tags"]), "tags": ctx["tags"]}


def fake_ask(ctx: dict) -> list[str]:
    """The practice suggester: deterministic, no model. It offers the subject's
    own notable words in the order they are written — its name first, then its
    description and lore, then its neighbours' names — so a practice game shows
    the same suggestions every time."""
    words: list[str] = []
    seen: set[str] = set()

    def take(text: str) -> None:
        for word in _WORD.findall((text or "").lower()):
            word = word.strip()
            if len(word) < 3 or word in STOPWORDS or word in seen:
                continue
            seen.add(word)
            words.append(word)

    take(ctx["name"])
    take(ctx["text"])
    for link in ctx["linked"]:
        take(link["name"])
        for tag in link["tags"]:
            take(tag)
    return words[:MAX_TAGS]


def _prompt(ctx: dict) -> str:
    lines = [
        "You pick short tags for one thing in a game, so its art can be found and described.",
        f"Name: {ctx['name']} (a {ctx['type']})",
    ]
    if ctx["text"].strip():
        lines.append(f"What is written about it:\n{ctx['text'].strip()[:2000]}")
    for link in ctx["linked"]:
        extra = f" (tags: {', '.join(link['tags'])})" if link["tags"] else ""
        lines.append(f"Linked to: {link['name']}{extra}")
    if ctx["tags"]:
        lines.append(f"It already has these tags, do not repeat them: {', '.join(ctx['tags'])}")
    lines.append("Answer with at most 8 short tags, one per line, and nothing else. "
                 "Each tag is one to three plain words, lower case.")
    return "\n".join(lines)


def ollama_ask(host: dict) -> Ask:
    """An `ask` backed by the machine's local model (Ollama, from the host file).

    The model is [ollama] model in the host file when set, else the first model
    Ollama has installed. When Ollama is not running or has no model, the ask
    refuses in plain words — suggestions are the default route (question 42),
    but there is nothing to suggest with until a local model is there.
    """
    base = str((host.get("ollama") or {}).get("url") or DEFAULTS["ollama"]["url"]).rstrip("/")
    wanted = str((host.get("ollama") or {}).get("model") or "").strip()

    def call(path: str, payload: dict | None = None, timeout: float = 120) -> dict:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(base + path, data=data,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read() or b"{}")

    def ask(ctx: dict) -> list[str]:
        try:
            listed = call("/api/tags", timeout=8)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise ValueError("no local model answered — start Ollama on this machine, "
                             "or write the tags by hand") from None
        models = [str(m.get("name") or "") for m in listed.get("models") or [] if isinstance(m, dict)]
        models = [m for m in models if m]
        model = wanted if wanted in models else (models[0] if models else "")
        if not model:
            raise ValueError("Ollama is running but has no model yet — pull a model "
                             "(for example `ollama pull llama3.2`), or write the tags by hand")
        try:
            out = call("/api/generate", {"model": model, "prompt": _prompt(ctx), "stream": False})
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise ValueError("the local model did not answer — try again, "
                             "or write the tags by hand") from None
        text = str(out.get("response") or "")
        return [ln.strip() for ln in re.split(r"[\n,]", text) if ln.strip()]

    return ask
