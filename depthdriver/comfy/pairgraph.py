"""The pair guard's graph reading: the model files an API-form graph
loads and the sampling recipe it carries, read off the graph itself.
pairs.py compares still/edit twins by these readings; this half only
reads. Moved verbatim out of pairs.py under the file-cap cutback
(DD #2023)."""
from __future__ import annotations

from collections import Counter

MODEL_FILE_SUFFIXES = (".safetensors", ".ckpt", ".pt", ".pth", ".gguf")

# The sampling recipe: the settings that make a run the run it is, read off the
# nodes that carry them. Links, seeds and denoise are not recipe (see docstring).
RECIPE_SETTINGS: dict[str, tuple[str, ...]] = {
    "KSampler": ("steps", "cfg", "sampler_name", "scheduler"),
    "KSamplerSelect": ("sampler_name",),
    "BasicScheduler": ("scheduler", "steps"),
    "Flux2Scheduler": ("steps",),
    "CFGGuider": ("cfg",),
}


def _model_files(api: dict) -> Counter:
    """The model files a graph loads, counted, by loader-node file name."""
    out: Counter = Counter()
    for node in api.values():
        for value in (node.get("inputs") or {}).values():
            if isinstance(value, str) and value.endswith(MODEL_FILE_SUFFIXES):
                out[value] += 1
    return out


def _recipe(api: dict) -> Counter:
    """The graph's sampling recipe, counted: (node class, its recipe settings)."""
    out: Counter = Counter()
    for node in api.values():
        settings = RECIPE_SETTINGS.get(node.get("class_type") or "")
        if settings is None:
            continue
        inputs = node.get("inputs") or {}
        entry = tuple((name, inputs.get(name)) for name in settings
                      if isinstance(inputs.get(name), (str, int, float, bool)))
        out[(node["class_type"], entry)] += 1
    return out


def _recipe_text(entry: tuple) -> str:
    cls, settings = entry
    return f"{cls} ({', '.join(f'{k}={v!r}' for k, v in settings)})"
