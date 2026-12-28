"""Starter prompts fitted to the model that draws them (issue #3050).

SSD-1B reads a short prompt best, with the subject first. For a model
family named in `catalog/model_prompts.yaml`, composition puts the
subject's words first and swaps each starter text the project left as
shipped for that family's shorter one. Text the project wrote itself
stands as written.
"""
from __future__ import annotations

import tomllib
from functools import lru_cache

from depthdriver import PKG_DIR, yamlio

STARTER = PKG_DIR / "templates" / "project"
CLOSING = "One subject, flat magenta background, even light, no border."


@lru_cache(maxsize=1)
def _families() -> dict:
    return (yamlio.load(PKG_DIR / "catalog" / "model_prompts.yaml") or {}).get("families") or {}


@lru_cache(maxsize=1)
def _starter_style() -> dict:
    return tomllib.loads((STARTER / "depthdriver.toml").read_text(encoding="utf-8")).get("style") or {}


@lru_cache(maxsize=None)
def _starter_recipe(type_id: str, step: str) -> dict:
    path = STARTER / "depthdriver" / "recipes" / type_id / f"{step}.yaml"
    return (yamlio.load(path) or {}) if path.is_file() else {}


def _same(a: object, b: object) -> bool:
    a, b = " ".join(str(a or "").split()), " ".join(str(b or "").split())
    return bool(a) and a == b


def fit(game, family: str | None, type_id: str, step: str, words: dict, recipe: dict,
        *, include_type: bool = True) -> dict | None:
    """{family, style, recipe, swapped} for one run, or None when the family has no entry.

    `style` and `recipe` are the words to compose with; `swapped` names the
    starter texts that were replaced."""
    entry = _families().get(family or "")
    if not entry:
        return None
    swapped: list[str] = []
    style = game.config.get("style") or {}
    over = ((style.get("types") or {}).get(type_id) or {}) if include_type else {}
    starter = _starter_style()
    replaced = over.get("mode") == "replace" and bool(over.get("prompt"))
    parts: list[str] = []
    if not replaced:
        pack = game.pack or {}
        if pack.get("prompt"):
            parts.append(game._template(pack["prompt"], game.export))
        lock = style.get("prompt") or ""
        if _same(lock, starter.get("prompt")):
            lock = "" if pack.get("prompt") else (entry.get("roles") or {}).get(recipe.get("role")) \
                    or entry.get("style") or lock
            swapped.append("style lock")
        parts.append(lock)
    layer = over.get("prompt") or ""
    if not replaced and _same(layer, ((starter.get("types") or {}).get(type_id) or {}).get("prompt")):
        layer = ""
        swapped.append("type style")
    parts.append(layer)
    fitted = " ".join(p.strip() for p in parts if p and p.strip()) if swapped else words.get("prompt") or ""

    body = recipe.get("prompt") or ""
    shipped = _starter_recipe(type_id, step)
    if _same(body, shipped.get("prompt")):
        own = (entry.get("recipes") or {}).get(f"{type_id}/{step}")
        if own:
            body = own
            swapped.append("recipe prompt")
        elif entry.get("background") and CLOSING in body:
            body = f"{entry['background']}, {body.replace(CLOSING, '').strip()}"
            swapped.append("recipe prompt")
    return {"family": family, "style": fitted, "recipe": body, "swapped": swapped}
