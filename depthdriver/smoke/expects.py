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


# The shade-steps case's expected lighter steps, as fixture facts: each
# tone steps up to the next tone on the ramp, and the lightest — with
# no in-picture colour above it — steps to itself. Six tones in, six
# distinct tones out: a repaint that merges two bands into one colour
# has not made the steps this fixture names, however honestly it
# reports the merger (issue #1073; VL-miss ledger entry 31).
TONES_STEPS = {_hex(fixtures.TONES[i]): _hex(fixtures.TONES[min(i + 1, len(fixtures.TONES) - 1)])
               for i in range(len(fixtures.TONES))}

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
        # The tones ramp's step table: each tone up to the next, the
        # lightest to itself — six distinct tones out for six in. The
        # judge repaints the input by this table and compares, so a
        # repaint that merges two bands fails however honestly the run
        # reports the merger (issue #1073, VL-miss ledger entry 31).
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
    return {}


