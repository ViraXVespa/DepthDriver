"""The story-scene lock schedule: a scene's style locks as
schedulable objects (issue #2554, design/story-scenes.md).

A style lock is the standing look a scene renders under — a named
object in the style system, held by the composition as the step's
lock. What a scene could not do before this build is *schedule*
locks: name, per layer, a home lock and alternates, and switch
between them at authored sync points. The schedule is rows of the
panels step's locks table: each row names a layer, a lock, and the
panel the lock takes effect from — a row naming no panel is the
layer's home lock, standing from the scene's start. A switch holds
whole-scene for its layer until the next switch on that layer:
never a per-panel drift, and the same alternate recurs identically
for the same cue because the schedule names the same standing lock,
never a re-description of it.

Locks are per-layer, not per-panel (the Author's layer model,
re-scoped on the card's record 2026-12-19): locks are spatial
before they are temporal — a scene's layers can stand under
different locks in the same frame at once, and a switch lands per
layer at its own authored sync points. The layer vocabulary is the
model's, the same list the treatments read (style/treatments.py):
the frame composite, or the environment, subject or detail layer.

A lock switch is a different object from a treatment (issue
#2550): a treatment is what the film *does* to the standing look
over its span, after which the standing look resumes; a switch
changes the standing look itself, and it holds until the next
switch. Nothing here applies a lock — the schedule resolves what
stands where, and the compiled film plan carries each segment's
standing locks as data, the way it carries a post treatment: the
lock named as data, the generation honouring it. The composition's
own lock (the step's, read by style/compose.py) is untouched by
the schedule; the schedule is the scene's direction over it.

The vocabulary is one table read three ways, the camera pattern
(issue #2539): LOCK_LAYERS below is the layers, the type's choice
options are its keys, and `dd check` judges a scene's lock rows
against it (data/__init__.py).
"""
from __future__ import annotations

# The layers a lock schedule can name (the Author's layer model):
# the frame composite — the whole picture the layers make
# together — or one of the layers a picture is composed from.
LOCK_LAYERS = ("frame", "environment", "subject", "detail")


def lock_rows(fields: dict | None) -> list[dict]:
    """The locks table's rows, in row order."""
    return [r for r in (fields or {}).get("locks") or [] if isinstance(r, dict)]


def panel_locks(fields: dict | None, panel: str) -> dict[str, str]:
    """The locks standing on one panel, by layer (issue #2554):
    for each layer the schedule names, the lock in effect at this
    panel — the switch whose panel stands latest at or before this
    one in the panels table's order, or the layer's home lock (the
    row naming no panel) where no switch has landed yet. A layer
    the schedule never names is absent: the composition's standing
    lock stands there, unnamed by the scene. A row naming no lock
    declares nothing and resolves nowhere; a switch naming a panel
    the scene does not declare lands nowhere — `dd check` reports
    both on the scene."""
    from depthdriver.style.panels import panel_rows

    order = [str(r.get("id") or "") for r in panel_rows(fields)]
    if panel not in order:
        return {}
    upto = order.index(panel)
    homes: dict[str, str] = {}
    switches: dict[str, tuple[int, str]] = {}
    for row in lock_rows(fields):
        lock = str(row.get("lock") or "").strip()
        if not lock:
            continue
        layer = str(row.get("layer") or "frame").strip()
        if layer not in LOCK_LAYERS:
            continue
        at = str(row.get("at") or "").strip()
        if not at:
            homes.setdefault(layer, lock)
            continue
        if at not in order:
            continue
        place = order.index(at)
        if place > upto:
            continue
        if layer not in switches or place >= switches[layer][0]:
            switches[layer] = (place, lock)
    out: dict[str, str] = {}
    for layer in LOCK_LAYERS:
        if layer in switches:
            out[layer] = switches[layer][1]
        elif layer in homes:
            out[layer] = homes[layer]
    return out
