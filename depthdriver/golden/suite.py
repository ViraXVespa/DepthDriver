"""The golden suite: the fixed flows, their capture recipe, and the shape
a run of each is recorded and checked by.

A golden flow is a load-bearing studio loop, run end to end the way a
person runs it — the same in-process API calls, the same scratch-game
discipline as the smoke action cases — once live on the reference PC
(real backend, real ComfyUI) and any time in practice mode (the
SimBackend). What is recorded and compared is the run's SHAPE: the
request that was made, the job result's contract (its keys and its ok),
the outputs it registered (kind, format, and where the flow itself
fixes them, size and length), and the timing band the live run fell in.
Generated pictures are never byte-compared, and a size the flow does
not itself fix (a still's pixels come from the setup that served it; a
film's frame from the game it was shot in) is recorded as a fact for
the reader, not held against the practice replay.

Two flows, deliberately few — a golden set is curated, not a lake:

- `generate`: make one still of the canonical object through the
  studio's generate action (an item subject's art step, the smoke
  action case's own words).
- `preview`: film that still in the game through the preview-run
  action — the make-then-preview loop preview-v2 shipped for, whose
  live proof was owed for weeks (issue #354).

The capture recipe (the scratch game's Godot window, the driver's
frame count) is part of the suite: change it and the fingerprint
changes, and the check asks for a fresh capture instead of comparing
against a stale story.
"""
from __future__ import annotations

import hashlib
import json

# The generate flow's words: the smoke action case's Look for the same
# action (depthdriver/catalog/smoke.yaml), so the golden ask and the
# smoke ask name the same concrete object.
LOOK = "A single red glass potion bottle with a round body and a cork stopper."

SUBJECT_TYPE = "item"
SUBJECT_STEP = "art"
GENERATE_ARGS = {"count": 1}
# The preview actions ride on the export step — the step every type
# carries them on (the preview smoke case runs there too).
PREVIEW_STEP = "export"

# The capture game's Godot window: fixed by the recipe, so a film's
# frame size is a fact of the recipe, and the movie writer's output is
# the same on every capture machine.
WINDOW = (1152, 648)

# The minimal Godot project the capture game lives in: DepthDriver's
# side comes from the starter template; the project file is what makes
# the folder a game Godot can run (the preview driver delivers the
# testbed into its copy itself). The window size above is written here.
PROJECT_GODOT = """; Engine configuration file.
; It's best edited using the editor UI and not directly.

config_version=5

[application]

config/name="Golden Capture"
config/features=PackedStringArray("4.4", "GL Compatibility")

[display]

window/size/viewport_width={w}
window/size/viewport_height={h}

[rendering]

renderer/rendering_method="gl_compatibility"
"""

FLOWS = ("generate", "preview")

_FLOW_WORDS = {
    "generate": "make one still through the studio's generate action",
    "preview": "film that still in a copy of the game through the preview-run action",
}


def describe(flow: str) -> str:
    return f"{flow} — {_FLOW_WORDS[flow]}"


def fingerprint() -> str:
    """What the suite's flows and capture recipe are: the flows' fixed
    inputs and the recipe's fixed facts. A golden captured under a
    different fingerprint is a different story — the check refuses to
    compare against it and asks for a fresh capture."""
    from depthdriver.drivers import preview_run as preview_driver

    payload = {
        "flows": {
            "generate": {"action": "generate", "type": SUBJECT_TYPE, "step": SUBJECT_STEP,
                         "args": GENERATE_ARGS, "look": LOOK},
            "preview": {"action": "preview-run", "type": SUBJECT_TYPE, "step": PREVIEW_STEP,
                        "frames": preview_driver.FRAMES, "fps": preview_driver.FPS},
        },
        "recipe": {"window": list(WINDOW)},
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# ---- timing bands -----------------------------------------------------------------

# Wide on purpose: a band says how long a flow takes in human terms, so
# a faster or slower machine never moves a run across a boundary by
# accident. Bands are recorded from live captures and compared when a
# fresh capture is diffed against the archive — never against a
# practice replay, whose clock is theatrical.
BANDS: tuple[tuple[float, str], ...] = (
    (10, "under 10 seconds"),
    (60, "10 seconds to a minute"),
    (300, "1 to 5 minutes"),
    (1200, "5 to 20 minutes"),
    (float("inf"), "20 minutes or more"),
)


def band_for(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    for limit, label in BANDS:
        if seconds < limit:
            return label
    return BANDS[-1][1]


# ---- the comparison -----------------------------------------------------------------

# Result keys a practice result carries that are not part of the
# contract: the mode's own marker. Everything else must match exactly —
# a key the live result has and practice lacks (or the other way) is
# the drift this suite exists to catch.
MODE_KEYS = {"simulated"}


def _diff_request(flow: str, golden: dict, replay: dict, problems: list[str]) -> None:
    for key in sorted(set(golden) | set(replay)):
        if golden.get(key) != replay.get(key):
            problems.append(
                f"{flow}: the request's {key} differs — the golden run had "
                f"{golden.get(key)!r}, the practice run has {replay.get(key)!r}")


def compare_shape(flow: str, golden: dict, replay: dict) -> list[str]:
    """The drift between a golden shape and a fresh practice shape, in
    plain words; an empty list is a match. Compared: the fingerprint
    (a mismatch is reported by the caller as a stale capture, not
    here), the request, the result contract (ok + keys), and the
    outputs' kinds, formats, counts — and a film's length, which the
    preview driver itself fixes. A golden film whose length was never
    recorded (the capture could not probe it) is named as such: the
    comparison it disables is not skipped in silence. Recorded-not-compared: output pixel
    sizes (the setup's or the game's, not the flow's), the timing
    band (a practice run's clock is theatrical), and the used
    entries' keys — a run's diary, whose live form carries the
    composed prompt and workflow that practice mode never composes,
    so the archive keeps them as a fact for the reader instead."""
    problems: list[str] = []
    _diff_request(flow, golden.get("request") or {}, replay.get("request") or {}, problems)
    g_res, r_res = golden.get("result") or {}, replay.get("result") or {}
    if g_res.get("ok") != r_res.get("ok"):
        problems.append(f"{flow}: the live run's result was ok={g_res.get('ok')}, "
                        f"the practice run's is ok={r_res.get('ok')}")
    g_keys = sorted(k for k in g_res.get("keys") or [] if k not in MODE_KEYS)
    r_keys = sorted(k for k in r_res.get("keys") or [] if k not in MODE_KEYS)
    if g_keys != r_keys:
        missing = [k for k in g_keys if k not in r_keys]
        extra = [k for k in r_keys if k not in g_keys]
        if missing:
            problems.append(f"{flow}: the practice result is missing keys the live result "
                            f"has: {', '.join(missing)}")
        if extra:
            problems.append(f"{flow}: the practice result has keys the live result "
                            f"does not: {', '.join(extra)}")
    g_out, r_out = golden.get("outputs") or [], replay.get("outputs") or []
    if len(g_out) != len(r_out):
        problems.append(f"{flow}: the live run registered {len(g_out)} output(s), "
                        f"the practice run registered {len(r_out)}")
    for i, (g, r) in enumerate(zip(g_out, r_out)):
        label = f"{flow} output {i + 1}"
        if g.get("kind") != r.get("kind"):
            problems.append(f"{label}: kind differs — live {g.get('kind')!r}, "
                            f"practice {r.get('kind')!r}")
        if g.get("format") != r.get("format"):
            problems.append(f"{label}: format differs — live {g.get('format')!r}, "
                            f"practice {r.get('format')!r}")
        if g.get("seconds") is not None and r.get("seconds") is not None \
                and abs(float(g["seconds"]) - float(r["seconds"])) > 0.55:
            problems.append(f"{label}: length differs — the live film is "
                            f"{g['seconds']}s, the practice film is {r['seconds']}s")
        elif g.get("seconds") is not None and r.get("seconds") is None:
            problems.append(f"{label}: the live run recorded a length "
                            f"({g['seconds']}s); the practice run records none")
        elif g.get("kind") == "clip" and g.get("seconds") is None:
            problems.append(f"{label}: the live film's length was never "
                            f"recorded (the capture could not probe it), so "
                            f"film lengths cannot be compared — capture a "
                            f"fresh golden run")
    return problems
