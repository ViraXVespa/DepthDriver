"""What a picture-operation case's judge holds its output to.

The deterministic expectations, derived from the fixtures the cases
feed: part of each case's definition, so a fixture change re-proves
the case. Split out of cases.py along the seam (the file-cap ratchet,
issue #913); cases.py derives each action case's `expect` here.
"""
from __future__ import annotations

from depthdriver.smoke import fixtures


def _hex(rgb) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


# The shade-steps case's expected lighter steps, recomputed from the
# fixture by the step rule the operation documents (flatfinish's
# shade_steps): a colour's lighter step is the nearest in-picture
# colour to the colour lightened toward white by the reference step
# — at the case's amount, 0.30 of the way — among colours clearly
# lighter (luma up by more than 8, on the 0.30/0.59/0.11 weights) and
# no farther than 70 away; a colour with no such neighbour steps to
# itself. The case recomputes the rule with its own code — never read
# off the run's reported table, and not imported from the operation:
# if the operation's code drifts from its documented rule, this case
# fails, which is the point (issue #1073).
#
# On this ramp the documented rule steps the two darkest tones to
# the third — their lightened targets land nearer the third tone
# than the second — so six tones in make four distinct tones out,
# the distribution VL-miss ledger entry 31 recorded when a model
# produced it. Whether the rule itself should step to the next
# colour instead is a question about the operation, filed as issue
# #1644; this case holds the operation to the rule it documents,
# and this derivation changes if that rule does.
def _luma(rgb) -> float:
    return 0.30 * rgb[0] + 0.59 * rgb[1] + 0.11 * rgb[2]


def _lighter_step(tone, tones):
    target = tuple(c + (255 - c) * 0.30 for c in tone)
    best, best_dist = None, None
    for cand in tones:
        if _luma(cand) <= _luma(tone) + 8:
            continue
        dist = sum((a - b) ** 2 for a, b in zip(cand, target))
        if best_dist is None or dist < best_dist:
            best, best_dist = cand, dist
    if best is None or best_dist > 70 ** 2:
        return tone
    return best


TONES_STEPS = {_hex(tone): _hex(_lighter_step(tone, fixtures.TONES))
               for tone in fixtures.TONES}

# The outline case's expected facts, read off the guide fixture: its
# figure is one near-neutral gray-blue, so the derived outline colour
# (the derivation's cool near-black for a picture with no saturated
# colour) is #141A2B, and the ring the silhouette's geometry makes —
# the clear pixels 4-adjacent to the figure — is 1596 pixels. The
# judge holds the run to these, derived from the fixture — never to
# the run's own reported colour and count (issue #1073).
GUIDE_OUTLINE_HEX = "#141A2B"
GUIDE_OUTLINE_PIXELS = 1596


def action_expect(action: str) -> dict:
    """What a picture-operation case's judge holds its output to, derived
    from the fixtures the case feeds — part of the case's definition, so
    a fixture change re-proves the case (the review case's precedent)."""
    if action == "majority-vote":
        return {"speckle": list(fixtures.BLOCKS_SPECKLE)}
    if action == "unfake":
        return {"grid": list(fixtures.FAKE_GRID)}
    if action == "lone-cleanup":
        return {"cleaned": len(fixtures.SPECKLED_CLEANED),
                "planted": [list(p) for p in fixtures.SPECKLED_CLEANED],
                "spared": list(fixtures.SPECKLED_SPARED)}
    if action == "outline":
        # The guide fixture's own facts: the colour the derivation owes
        # its figure and the ring its silhouette's geometry makes. The
        # judge holds the output to these — a run that derives a
        # different colour or ring and reports it honestly no longer
        # passes on its own report (issue #1073).
        return {"outline": GUIDE_OUTLINE_HEX,
                "pixels": GUIDE_OUTLINE_PIXELS}
    if action == "shade-steps":
        # The tones ramp's step table, recomputed from the fixture by
        # the operation's documented step rule (TONES_STEPS above).
        # The judge repaints the input by this table and compares, so
        # a repaint that departs from the declared steps fails however
        # honestly the run reports its own table (issue #1073).
        return {"steps": dict(TONES_STEPS)}
    if action == "correct":
        # The starter checks' fix for the seeded review's missed check
        # (catalog/checks.yaml, role `isolated`): the prompt gains the
        # magenta sentence, the negative gains the scenery words.
        return {"gain": "flat magenta background", "negative_gain": "scenery"}
    if action == "variant":
        # The card's own colours with the one change the case's ask
        # names: the blue circle, yellow — the change the card judge
        # holds the output to by name (its `changed` region).
        return {"regions": {**fixtures.CARD_REGION_COLOURS, "circle": "yellow"},
                "changed": "circle"}
    if action == "overlay":
        # The seats the case holds the overlay's four facings to,
        # declared here — never read off the placement records the run
        # itself wrote (issue #1073). The case runs the default body
        # and declares no offsets rows, so every facing takes the
        # fit's documented seat (imaging/crop.py's fit, anchor
        # "bottom"): the subject's silhouette box centred on the
        # canvas horizontally, its bottom resting on the canvas's
        # bottom edge. Declared as shares of the canvas: the box
        # centre's x at the middle, the box's bottom at the canvas's
        # foot (issue #2955).
        seat = {"centre_x": 0.5, "bottom": 1.0}
        return {"seats": {facing: dict(seat) for facing in
                          ("down", "left", "up", "right")}}
    return {}


