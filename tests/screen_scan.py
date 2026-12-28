"""The screen scan both end-to-end suites use (issue #977).

One pattern for leaked file names and internals, one set of action
ids that are also ordinary words, and one way of reading the visible
text. Each suite still decides how a hit is reported.
"""
from __future__ import annotations

import re

from depthdriver import shipcatalog as catalog
from depthdriver.core import chain

# Words that mean a screen leaked internals. Hidden "Details" panels
# are left out on purpose, by visible_text.
TECH = re.compile(
    r"\.png\b|\.glb\b|\.json\b|\bwip/|\bhard\b|\bsoft\b|\bnot_wired\b|"
    r"\bundefined\b|\bnull\b|\[object|[{}]"
)

# Action and step-kind ids are internal names: on a screen they must
# always arrive as their plain-words labels (the audit #3 Verify leak
# — "A step kind, used by: animate" — is the class this catches). Ids
# that are also ordinary words in the studio's own copy (a step called
# Body, "Edit as text", "previews are smooth") cannot be told from the
# words themselves, so they stay out; a leaked list still trips on the
# ids around them. "wang" is one too, by way of a proper name: the
# catalog's own field label "Wang tilesets" (named for Hao Wang)
# reaches a button as "Add to wang tilesets". And "proportion": the
# starter template's own field help says "Width ratios the proportion
# check allows" — the ordinary noun, not the action id. And "sheet":
# the overlay action's own inputs text says "one captured sheet per
# piece" — the ordinary noun for a frame strip, on screen since
# overlay was wired in the M7 batch. And "rig": the cutout action's
# own label is "Cut into a 2D rig" — the ordinary noun for the thing
# it makes, on screen since cutout was wired in the M7 batch. And
# "outline": the outline action's own label is "Add a derived
# outline" — the ordinary noun again; the strengthened scan (#529)
# reads block boundaries the old glued scan could not, and this label
# is one of the words that surfaced. And "turnaround": the turnaround
# action's own label is "Make the turnaround sheet" — the ordinary
# noun for the thing it makes, on screen since the action was wired
# (issue #924).
PLAIN_ID_WORDS = frozenset({
    "body", "edit", "export", "frame", "generate", "icon", "mesh", "outline",
    "pixel", "preview", "proportion", "reference", "review", "rig", "sheet",
    "smooth", "sound", "tile", "tune", "turnaround", "variant", "wang",
})
_ID_WORDS = sorted((set(catalog.actions()) | set(chain.kinds())) - PLAIN_ID_WORDS)
TECH_IDS = re.compile(r"\b(" + "|".join(re.escape(w) for w in _ID_WORDS) + r")\b")


def visible_text(page) -> str:
    """The text a person can read on the studio page.

    The pruned clone is attached off-screen before its innerText is
    read: a detached clone has no layout, so its innerText glues
    block neighbours together and boundary-bounded words slip past
    the scan (issue #529). Hidden Details panels are left out.
    """
    return page.evaluate("""() => { const src = document.querySelector('#view');
        const v = src.cloneNode(true);
        v.querySelectorAll('details.details, details.card.details').forEach(d => d.remove());
        v.style.cssText = 'position:absolute; left:-99999px; top:0; opacity:0; pointer-events:none; width:' + src.clientWidth + 'px;';
        document.body.appendChild(v);
        const t = v.innerText;
        v.remove();
        const s = document.querySelector('#sheet'); return [t, s.hidden ? '' : s.innerText, document.querySelector('#title').innerText].join('\\n'); }""")
