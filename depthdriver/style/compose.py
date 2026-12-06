"""Compose what a workflow is filled with: style lock + type style + step recipe + subject fields + adjust text.

Order (docs/CONFIG.md): ``[style].prompt``, then ``[style.types.<type>]`` (extended or replaced), then the
recipe prompt, then the subject's own words, then the adjust-panel text. Negatives combine the same way.
Workflow prompt nodes are saved empty, so this is the only place prompt text comes from.
"""
from __future__ import annotations

from pathlib import Path

PICTURE_KINDS = ("edit", "multi-ref-still", "inpaint", "wang-tile", "frames", "video")


def _join(*parts: object) -> str:
    out: list[str] = []
    for part in parts:
        text = " ".join(str(part or "").split())
        if text and text not in out:
            out.append(text)
    return " ".join(out)


def subject_words(fields: dict | None, keys: list[str] | None = None) -> str:
    """The subject's own words for the prompt: the named long-text fields, in order (default: every non-empty string)."""
    fields = fields or {}
    keys = keys if keys is not None else [k for k, v in fields.items() if isinstance(v, str)]
    return _join(*(fields.get(k) for k in keys if isinstance(fields.get(k), str)))


def compose(game, type_id: str, step: str, *, kind: str = "still", fields: dict | None = None,
            field_keys: list[str] | None = None, adjust: str = "", prompt: str | None = None,
            negative: str | None = None, use_refs: bool | None = None) -> dict:
    """{prompt, negative, refs, palette, model, role, loras} for one run.

    `prompt` / `negative` replace the recipe text (the adjust panel's "write my own"), never the style lock.
    Reference pictures from the style lock attach only to kinds listed in ``[style].apply_refs_to`` unless
    `use_refs` says otherwise (More settings). `loras` is the style lock's LoRA list, in order: the first
    one reaches a workflow that takes DD:lora, the rest are dropped, never faked."""
    style = game.style_for(type_id)
    recipe = game.recipe(type_id, step) or {}
    body = prompt if prompt is not None else recipe.get("prompt")
    avoid = negative if negative is not None else recipe.get("negative")
    refs_on = (kind in (style.get("apply_refs_to") or [])) if use_refs is None else use_refs
    refs = [str((game.content / r).resolve()) if not Path(r).is_absolute() else r for r in style.get("refs") or []] if refs_on else []
    return {
        "prompt": _join(style.get("prompt"), body, subject_words(fields, field_keys), adjust),
        "negative": _join(style.get("negative"), avoid),
        "refs": refs,
        "palette": style.get("palette") or "",
        "model": recipe.get("model"),
        "role": recipe.get("role"),
        "loras": style.get("loras") or [],
    }
