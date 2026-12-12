"""Split out of smoke/cases.py (issue #961): the solo declarations — the asks that travel alone, without the scratch game's style lock, and the #572-family reasoning that puts them there. Lifted verbatim out of _workflow_case."""
from __future__ import annotations

from depthdriver.smoke.caseprompts_media import SD_REFERENCE_STILLS

def _declare_solo(w: dict, kind: str, run: dict) -> None:
    if kind == "edit":
        # An edit case's ask is a complete instruction about the given
        # picture, so it travels alone (the run driver's solo, the way the
        # review and segment asks do): the scratch game's style lock is a
        # still-life lock — "one clear subject … One object, centered,
        # plain background" — and laid in front of "keep the red square,
        # the yellow triangle, the purple rectangle and the green
        # background exactly as they are" it tells the model to make the
        # one object the instruction exists to preserve four of (issue
        # #572, Vira's flag on the Klein edit case). The still cases keep
        # the lock — one clear subject is their point. Declared here, in
        # the definition, so the changed composition stales the edit
        # cases once and they re-run under it; a negative the case
        # carries (the repaints') still travels with its ask.
        run["solo"] = True
    if kind == "inpaint":
        # The inpaint case's ask is the same class as the edit ask: a
        # complete instruction about the given picture ("Fill the masked
        # centre … Keep the red square, the blue circle, the yellow
        # triangle and the purple rectangle exactly as they are"), so it
        # travels alone too. The #596 solo was keyed to the edit kind
        # only, so this case still composed under the still-life lock —
        # "one clear subject … One object, centered, plain background" in
        # front of an instruction whose whole point is the four shapes
        # already there — with the item recipe's "extra subject" negative
        # negating those protected shapes a second time: the #572
        # pattern, on the inpaint kind (issue #624). Declared here, in
        # the definition, so the changed composition fingerprints the
        # case and it stales once and re-runs under it; the case names no
        # negative of its own, so none travels. Production inpaint runs
        # keep the lock: a run passes solo only when its ask is the whole
        # composition, and a production ask is composed from the recipe,
        # not a complete instruction standing on its own.
        run["solo"] = True
    if kind in ("tile", "wang-tile"):
        # A texture case's ask is a material ask, not an item ask: the
        # tile ask demands a surface "filling the whole frame edge to
        # edge … no objects" and the Wang ask a blend that "fills the
        # whole frame, no objects" — the same still-life lock the edit
        # cases shed above ("one clear subject … One object, centered,
        # plain background") contradicts both word for word, and the
        # item recipe's negative it travels with negates "scenery" in
        # front of a ground texture (issue #623, the smoke prompt
        # audit — the #572 family #596 fixed for edits only). So these
        # asks travel alone too: the prompt stands as written, and with
        # no negative of their own the recipe's does not ride along.
        # Declared here, in the definition, so the changed composition
        # stales the two texture cases once and they re-run under it.
        run["solo"] = True
    if w["id"] == "frames-2d":
        # The frames-2d case's ask is a strip ask, not an item ask: it
        # draws the same subject four times, side by side in one
        # horizontal strip — the arrangement the item recipe's negative
        # negates twice over ("extra subject" against the subject
        # repeated in every frame, "collage" against the multi-panel
        # strip itself), under a lock whose "One object, centered"
        # contradicts a subject deliberately spread across the frame
        # (issue #627, the smoke prompt audit — the #572 family). So
        # this ask travels alone too, and with no negative of its own
        # the recipe's does not ride along. Scoped to this workflow,
        # not the frames kind: guide-redraw shares the kind, and its
        # ask — one standing figure, centred — is what the lock
        # describes, so its composition stands as it is. Declared
        # here, in the definition, so the changed composition stales
        # the frames-2d case once and it re-runs under it. Production
        # frames runs keep the lock: solo is the smoke case's
        # declaration, not the kind's.
        run["solo"] = True
    if kind == "multi-ref-still":
        # A multi-reference case's ask is an arrangement, not an item
        # ask: the standing figure from the first reference with the
        # second reference's four named shapes arranged around it, the
        # figure keeping the third reference's outline and pose —
        # five subjects by design. The still-life lock the still cases
        # keep ("one clear subject … One object, centered, plain
        # background") contradicts it word for word — its "plain
        # background" even stands in front of the ask's own specified
        # magenta ground — and the still negative the kind used to
        # carry negates "extra subject" and "collage" against the very
        # arrangement the positive asks for (issue #625, the smoke
        # prompt audit — the #572 family #596 fixed for edits, #623
        # for the texture kinds). So this ask travels alone too: the
        # prompt stands as written, and the kind carries no negative
        # of its own (see _KIND_ASK above), so the still negative —
        # which stays the still kind's alone — no longer rides along.
        # Declared here, in the definition, so the changed composition
        # stales the two multi-ref cases once and they re-run under it.
        run["solo"] = True
    if w["id"] in SD_REFERENCE_STILLS:
        # A reference-steered still's ask names its picture's whole
        # content — four separate shapes on a green ground, taken from
        # the reference — so the still-life lock contradicts it the
        # same way it contradicted the edit and texture asks above:
        # "one clear subject … One object, centered, plain background"
        # in front of "a red square, a blue circle, a yellow triangle
        # and a purple rectangle" tells the model to centre one object
        # where the ask puts four shapes on a ground that is not the
        # lock's plain one (issue #626, the smoke prompt audit — the
        # #572 family). The ask travels alone, the way the edit asks
        # do; the negative it carries is its own (SD_REFERENCE_NEGATIVE,
        # above), the still's list with the entries that negate a
        # four-shape arrangement removed. The canonical still cases
        # keep the lock — one clear subject is their point. Declared
        # here, in the definition, so the changed composition stales
        # the three cases once and they re-run under it.
        run["solo"] = True
