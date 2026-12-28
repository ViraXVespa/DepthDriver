"""What a check did NOT prove: the `notProven` list every check result carries.

Adapted from the QA envelope in agent-sprite-forge (MIT License, Copyright
(c) 2026 0x0funky, https://github.com/0x0funky/agent-sprite-forge): every
tool there emits its QA result with an explicit `notProven` list, under the
rule that numeric QA is not visual approval. DepthDriver's checkers follow
the same rule in DepthDriver's shape: a result — from `dd check`, a picture
review, a tile checker, or the studio's Verify list — states plainly what
passing it did not establish, so nobody reads a green check as more than
it is.

Each checker declares its own list in plain words. A checker that declares
nothing still gets `GENERIC`: an honest entry rather than an empty silence,
because a result with no `notProven` at all would read as if the check had
proved everything.
"""
from __future__ import annotations

# The entry a check with no declared list still carries.
GENERIC = ("Whether the result actually looks right. A passing check is not visual approval — "
           "a person still has to look at the result and judge it.")

# `dd check` (core/check.py run_check): config, catalogs and records validate.
CHECK_NOT_PROVEN = [
    "Whether any workflow or action actually runs — this check reads files, it runs nothing.",
    "Whether a picture looks right, reads well at game size, or matches the pictures around it.",
    "Whether the models a workflow needs are on this machine or fit its graphics card.",
    "Whether the project's required assets stand created, or filled — this check reads the records that exist. It does not hold the project's asset plan (issue #1817): an asset nobody created leaves no record to read, and an empty subject is not told apart from a placeholder still waiting for its asset.",
    "Whether an asset's licence stands recorded — no subject or picture record carries a licence (issue #1817); the credits page names the licences of the repos DepthDriver learned from, not of a project's own assets.",
]

# A picture review against a checklist role (drivers/review.py review_image):
# the listed traits were judged, nothing beyond them was. Re-read against
# review.py's wording at the 2026-12-18 rename (issue #2403) and it stands:
# the rename changed how the caller is said to give the facing direction,
# not what the review judges or leaves unproven.
REVIEW_NOT_PROVEN = [
    "Whether the picture reads well at the size it will be used at in the game.",
    "Whether the picture faces the way the game needs, beyond what the checklist itself asks.",
    "Whether the picture matches its neighbours — the other views, frames and subjects around it.",
    "Whether the style matches beyond the traits the checklist lists.",
    "Which of several passing takes is the best — the review passes or fails one picture at a time; it does not rank the takes that pass against each other.",
    "Whether mirroring a facing is safe for the subject's handedness — nothing checks the asymmetric details a mirror would swap (a scar, a held item, a hair parting) before one facing is mirrored from another.",
    "Whether the pixel-level facts are right at small sizes — the eyes drawn as whole pixels, the outline closed around the figure. Those are code checks' business, not a picture review's, and no code check judges them yet (issue #1810).",
    "Whether a scene plate kept the layout it was painted from — its landmark standing where the layout put it, its path readable across it. No measure compares a plate against its layout guide; a scene role's checks judge the plate as presented, and agreement with the layout is not among the things they prove (issue #1813).",
    "Whether one clip agrees with the next, or says what the scene's direction intended — the review judges one picture at a time; on the local route no check compares a clip against its neighbours for continuity, and none judges the shot against the scene's shot intent. The directing envelope carries the anchors such a check would read — the last frame is the next panel's picture, the treatments and locks carry across — but carrying them is not checking them (issue #1815).",
]

# The auto-tune loop (drivers/tune.py run_tune): the report records the
# turns and the verdict the checklist gave; the loop's own shape — one
# still at a time, edit turns only — bounds what a finished tune proves.
TUNE_NOT_PROVEN = [
    "Whether a failed frame should have been redrawn against its guide instead of edited — the loop's only turn edits the newest still with a fix sentence; it has no redraw-against-the-guide turn.",
    "Whether an edit holds against the frames around the frame it changed — the loop edits one still at a time and never sees the sequence that frame sits in.",
    "Whether a dressed layer stayed on the body it dresses — no check measures layer pixels outside the body area or body pixels leaking into the layer; a dressing edit is judged by the still review alone.",
    "Whether an edit stayed inside the region it was aimed at — the loop judges the still an edit returns, and nothing compares the before and after outside the edit's region. The region-patch verify counts exactly that for patch edits, but no check runs it over this loop's edits (issue #1813).",
]

# The studio Verify list (studio/backend.py Backend.verify): a Working mark is
# a person's one run, not a proof the thing always works.
VERIFY_NOT_PROVEN = [
    "That a workflow or action works every time — a Working mark records that it worked when someone ran it and looked.",
    "That the pictures it makes look right at game size, face the right way, or match their neighbours.",
    "That a Broken mark names the cause — it records what someone saw, not why it happened.",
]

# The exhaustive seam proof (imaging/seamproof.py prove_tiles / prove_sheet).
SEAM_PROOF_NOT_PROVEN = [
    "Whether the tiles look good, or their colours and shading match the rest of the game.",
    "Whether a layout made from these tiles is interesting or plays well — the proof covers how tiles join, not where they are placed.",
    "Whether a feathered set tiles — the proof is exact, so it covers hard-edged sets only.",
]

# The verify-against-guide check (imaging/guidecheck.py check_guide).
GUIDE_CHECK_NOT_PROVEN = [
    "Whether the drawing's details are right — face, costume, held item as drawn — beyond where its silhouette and box sit against the guide's.",
    "Whether the held item is the right item, or reads correctly — the check sees the silhouette it makes, not what it is.",
    "Whether the drawing matches the style, palette or neighbouring frames and facings.",
    "Whether the guide itself was the right pose — the check measures agreement with the guide it was given, not whether that guide was correct.",
]

# The deterministic animation QA checks (imaging/animqa.py check_animation):
# frame-to-frame motion and consistency measurements over a clip or strip.
ANIM_QA_NOT_PROVEN = [
    "Whether the animation looks good, or its timing and easing feel right — the checks measure frame-to-frame agreement, never the motion's quality.",
    "Whether a planted foot's steady ground speed is the right speed for the body's travel — the foot-slide check catches jumps and teleports of the contact patch; a strip carries no intended ground speed to compare a steady slide against.",
    "Whether a detached blob the island check counts is a mistake — a thrown item, a projectile or a companion is legitimately separate from the body; the check counts and sizes islands, a person judges them.",
    "Whether the subject is the right subject, drawn well — the drift checks measure agreement with the clip's own reference frame, so a clip that is wrong the same way in every frame passes them.",
    "Whether the art reads at game size beyond contrast and silhouette survival — the readability check measures those two at the downscaled size, not whether a player can tell what the sprite is.",
    "Whether the clip performs the action that was asked for — the checks measure frame-to-frame agreement, never what action the motion performs.",
    "Whether a dressed layer still matches the item picture it was dressed from — the drift checks compare frames with the clip's own reference frame, not with a picture outside the clip.",
]

# The staged-frame measures (imaging/stageqa.py check_stage): staging
# claims about composited frames — soles, stations, height shares, and a
# tracked object's path shape.
STAGE_QA_NOT_PROVEN = [
    "Whether the staging looks right — the measures read soles, stations, height shares and a path's shape off the silhouette and the named colour class; they do not judge the pose, the drawing or the composition.",
    "Whether the floor line the frames share is the floor the scene intends — the check measures the soles' agreement with each other (or with a declared line), not whether that line is the right one for the set.",
    "Whether the colour class tracked is the object it names in every frame — another object wearing the same colours inside the search region is counted as the tracked one.",
    "Whether the object stayed on its measured path between the sampled frames — the read stands on the sampled frames only; what the object did between samples is unmeasured.",
]

# The key registration and proportion-stability check (imaging/keyreg.py):
# pose keys measured and warped onto one master skeleton.
KEYREG_NOT_PROVEN = [
    "Whether the master's own proportions are right — every key is measured and normalised against the master, so a wrong master makes uniformly wrong keys that pass every spread.",
    "Whether a registered key is the right drawing — registration forces each key's landmarks onto the master's rows; a key drawn in the wrong pose, or as the wrong character, keeps its drawing at the master's proportions.",
    "Where the shoulder and hip lines sit inside a silhouette whose width profile has no feature to read them from (a robe, a dress, a torso merged with the legs) and no feature colours were supplied to read them by — those two landmarks are placed at fallback shares of the figure's height, and the table says so (their provenance reads 'fallback'), while the crown and sole are always read exactly.",
    "Whether the keys' horizontal proportions agree — registration scales every key's width by its own height ratio and aligns the sole centres; it does not measure or correct a key drawn too wide or too narrow for its height.",
]

# The face-hold check (imaging/facereg.py check_faces): whether a pose
# key set's faces agree with the master key's face, and whether any of
# them is the master's face copied rather than drawn.
FACEREG_NOT_PROVEN = [
    "Whether the master's own face is the right face — every key is measured against the master, so a wrong master makes uniformly wrong faces that pass every comparison.",
    "Whether a face that passes is well drawn — the check measures agreement between the keys' faces (feature layout, palette, the normalised thumbnail), never the drawing's quality or appeal.",
    "Whether a turned head carries the same face — a profile or back view has no face layout to read, so the check names it unreadable instead of judging it; a pose set that turns the head needs a person's eyes for those keys.",
    "Whether an expression change is a failure — the check reads a pose set, whose faces share one expression by design; a set that deliberately varies expression (a laugh against a neutral master) moves its features legitimately and will be named as drift.",
]

# The key-set generation loop (drivers/keyset.py generate_keyset): pose
# keys generated as one set against a master skeleton, every drawing
# measured inside the loop, the finished set gated by the proportion
# check.
KEYSET_NOT_PROVEN = [
    "Whether the master skeleton itself is right — every guide is conditioned on it and every drawing is measured against it, so a wrong master makes a uniformly wrong set that passes every gate in the loop.",
    "Whether a kept drawing is the right drawing beyond the two measurements — the guide check scores silhouette agreement with the conditioned guide and the landmark gate reads four rows of the silhouette; identity, drawn detail and style inside those numbers are the vision review's and the person's to judge.",
    "Whether the model actually drew over the conditioned guide's geometry in the places neither check reads — the gates measure the drawing's outline against the guide and its landmarks against the master, not every interior shape.",
    "Whether the keys' horizontal proportions agree — the landmark gate reads vertical shares only; a key drawn too wide or too narrow for its height is not measured here (the same limit the proportion check states).",
    "Whether the conditioning the attempt-feedback ladder reaches for — a raised conditioning strength, the guide's silhouette form — makes the generator follow a guide it was ignoring: the loop records what it changed per attempt and the read that caused it, but only a live run's guide-overlap numbers can say the change worked.",
]

# The key-set composition entry (drivers/keyset.py compose_keyset,
# issue #1698): the same loop entered below the conditioning step, a
# prior pass's drawing fed to generation unwarped. Its list restates
# the shared items in the composition's own terms and adds the one
# question only a composition raises — whether the drawing it builds
# on deserved to be built on.
KEYSET_COMPOSE_NOT_PROVEN = [
    "Whether the master skeleton itself is right — every drawing is measured against it, so a wrong master makes a uniformly wrong set that passes every gate in the loop.",
    "Whether the prior pass's drawing deserved to be built on — the loop measures each new drawing against the prior drawing it was fed and against the master, but whether the prior drawing was itself true to the pose's original guide is the caller's read, taken outside the loop; a composition that faithfully refines a wrong drawing passes every gate here.",
    "Whether a kept drawing is the right drawing beyond the two measurements — the guide check scores silhouette agreement with the prior drawing and the landmark gate reads four rows of the silhouette; identity, drawn detail and style inside those numbers are the vision review's and the person's to judge.",
    "Whether the model actually drew over the prior drawing's geometry in the places neither check reads — the gates measure the drawing's outline against the prior drawing and its landmarks against the master, not every interior shape.",
    "Whether the keys' horizontal proportions agree — the landmark gate reads vertical shares only; a key drawn too wide or too narrow for its height is not measured here (the same limit the proportion check states).",
    "Whether the conditioning the attempt-feedback ladder reaches for — a raised conditioning strength, the prior drawing's silhouette form — makes the generator follow a prior drawing it was ignoring: the loop records what it changed per attempt and the read that caused it, but only a live run's guide-overlap numbers can say the change worked.",
]

# The prop-set gate (imaging/propset.py): the pieces of one tracked
# object measured against the set's declared spec — silhouettes apart,
# colours as declared, stations as declared, whole and split.
PROPSET_NOT_PROVEN = [
    "Whether a viewer can actually track the pieces in motion — the gate measures the stills' silhouettes, colours and stations against the declared spec; tracking is a judgement a person makes on the assembled, moving object.",
    "Whether the declared spec is the right design — the gate holds the sprites to the spec it is given, so a spec that declares the wrong colours or stations passes sprites that match it.",
    "Whether a piece is drawn well, or in the set's style beyond its measured colour and silhouette — a crude drawing in the declared colour with a distinct outline passes.",
    "Which pixels of an assembled picture belong to which piece beyond the colour segmentation — pieces that share a declared colour, or touch in a third colour (an outline, a shadow), are segmented by nearest declared colour, and the boundary that assigns is an approximation.",
]

# The pose-variant check and loop (imaging/posevar.py): a generated pose
# variant gated against its master key on proportions and prop scale.
POSEVAR_NOT_PROVEN = [
    "Whether the variant's pose is the pose that was asked for, or reads well — the gates measure the figure's proportions and the prop's size against the master, never what the pose says.",
    "Whether the prop is the right prop, drawn well — it is found by its colours, so a different object in the prop's colours at the prop's size passes, and the right prop redrawn off its colours is reported as lost.",
    "Whether a prop whose head touches another object of the same colours (a hammer head resting on a steel anvil) was measured alone — the two read as one component, so the head's box overstates it and the variant fails loudly rather than passing wrong.",
    "Whether the master's own prop and proportions are right — every variant is measured against the master, so a wrong master makes uniformly wrong variants that pass every gate.",
    "Whether a proportion failure is the figure's or the prop's bulk — the landmark rows come from the silhouette's width profile (the key registration reader), so a bulky prop inside the torso band can move a shoulder or hip read; the failure is real either way, but its cause is the reader's, and a feature-aware landmark reader is a separate issue (#1105).",
    "Whether identity holds beyond proportions — the face and costume are the edit route's to carry; no gate here reads them.",
]

# The colour gate and correction (imaging/colourgate.py): a generated
# sprite's locked colours measured against canon, and moved by their
# measured delta.
COLOURGATE_NOT_PROVEN = [
    "Whether the canon colour itself is right — the gate measures the sprite against the canon it is given; a wrong canon makes a faithfully corrected sprite wrong in canon's image.",
    "Whether the selected pixels are the feature the assignment names — the selection is a colour window, so another feature wearing the same window is measured and corrected with it, and the named feature redrawn outside the window is reported absent.",
    "Whether a colour that lands inside its band reads as the locked colour on the staged frame, beside the sprite's other colours and the scene's light — the gate measures the sprite's own pixels, in isolation, at the size it is given.",
    "Whether the median is the colour a person sees — a selection split between two clusters (a feature and its shading, or two features in one window) medians between them; the share and the pixel count are published so a split selection can be spotted, but the gate does not split it.",
]

# The marker gate (imaging/markergate.py): a generated subject sprite
# checked against its subject's locked markers at its staged size.
MARKERGATE_NOT_PROVEN = [
    "Whether a marker that measures present actually reads as that feature to a person — the gate measures colour shares, colour masses and banding at the staged size; a red mass of the right size in the right region is evidence for an orb, not the experience of seeing one.",
    "Whether the marker list itself is the right list — the gate checks the markers it is given, in the order it is given them; a feature nobody declared is a feature nobody checked.",
    "Whether the sprite is the right subject overall — proportions, pose, and identity beyond the declared markers are other checks' business (the proportion check, anim-qa).",
    "How the sprite reads in motion or composited into a scene — the gate judges the still at its staged size, not the staged frame in the film.",
]

# The style gate (imaging/stylegate.py): a generated picture checked
# against a locked style profile — grid, palette cap, locked palette.
STYLEGATE_NOT_PROVEN = [
    "Whether the picture looks right, or is the right subject drawn well — the gate measures agreement with the locked profile (colour count, grid survival, palette distance), never the drawing's quality.",
    "Whether the profile itself is the right style — every picture is measured against the profile it is given, so a wrong profile makes uniformly wrong art that passes every measure.",
    "Whether a picture measured after a lossy step (a video codec, a re-encode, a resize through a smoothing filter) drifted at generation — the measures read the picture they are handed, so codec damage and smoothing read as drift; the gate belongs on the generation as the route delivered it.",
    "Whether the detail the grid discards was detail that mattered — the detail-loss share counts pixels the locked grid cannot hold, not what those pixels meant.",
    "Whether a picture that sits on the locked palette is drawn in the locked style's hand — palette distance is to the nearest locked colour; line, shading and form beyond the colour and grid measures are not read.",
    "Whether the measures a result names as unmeasured would have passed — a profile carrying no palette takes no palette measure, and a picture already at the locked grid's resolution gives the detail-loss measure nothing to read; the result names those measures rather than passing them in silence.",
]

# Sprite anchors (imaging/anchors.py): the named points a generated
# sprite carries for staging, read from the picture itself.
ANCHORS_NOT_PROVEN = [
    "Whether a grip or contact point is where a hand or a prop truly acts — the points are the centroids of the named colours' largest masses outside the torso's span; they locate where those colours mass in this picture, not a joint, a grip, or a striking face the picture was checked for.",
    "Whether the same anchor exists in another key, or sits in the same place there — each sprite's anchors are read from that sprite alone; agreement across a set is the proportion check's and anim-qa's business, not this read's.",
    "Whether the colours the caller named are the figure's hand and prop colours — the read trusts the caller's naming; a wrong colour yields a confidently placed point on the wrong feature, which is why every point carries the colour and the mass it was measured from.",
]

# Figure keying (imaging/figurekey.py): a figure keyed off a ground by
# its own declared palette, set dressing painted out under a keep list,
# and the completeness read every extraction carries.
FIGURE_KEY_NOT_PROVEN = [
    "Whether the protected set is the figure's true palette — protection is the caller's declaration; a colour the figure wears that nobody declared can still be keyed away where it sits inside the ground's distance.",
    "Whether the extracted silhouette is the right drawing — the completeness read measures coverage of the declared colours, the extraction's extent against theirs, landmark plausibility, and the protected-colour share of the kept mass (how much of that colour touches the frame border); it does not judge pose, identity or drawing quality, and a border-connected share does not itself fail the key.",
    "Whether a kept component is truly held — paint-out's keep list and tabletop rule are colour and geometry declarations; a piece of set dressing that matches them is kept as if it were held.",
]

# Generation accounting (smoke/genacct.py): the recorded attempt history
# read back as success rates — what the numbers do not establish.
GENACCT_NOT_PROVEN = [
    "Whether a passing attempt was any good — a pass is the gates' verdict on what they measure; a key can pass every gate and still be the wrong drawing, which is why picks stay a person's act and are recorded as picks, not as passes.",
    "Whether the recorded history is all the generation there was — attempts are recorded by the loops that run them (the pose-variant loop today); a generation no recording loop ran leaves no attempt, so a rate is the rate of the recorded generation, and the unjudged count is part of the report, not a rounding error.",
    "Whether two routes' rates are comparable — a rate is over the asks that route was given, with the gates those asks carried; a route asked for harder poses against stricter gates posts a lower rate for reasons that are not the model's reliability.",
    "Whether a failure class names the cause — the classes are the gates' vocabularies (which gate failed, on what measure); defect relocation, where fixing one feature moves the failure to its neighbour, shows in the record as the next attempt's different class, not as a diagnosis.",
]

# The strip grid check (imaging/stripgrid.py check_strip_grid): whether a
# frames strip's drawn figures sit on the even grid it will be sliced by.
STRIP_GRID_NOT_PROVEN = [
    "Whether the figures are the right subject, drawn well — the check measures where the drawn content sits against the grid, never what it depicts.",
    "Whether a figure's pose or baseline is right — vertical placement is the align step's business; this check measures the horizontal grid only.",
    "Whether a mass of content the segmentation reads as one group is exactly one figure — two touching figures read as one group, and one figure split by a pale gap can read as two.",
    "Whether an opaque strip on a busy ground was measured fairly — its content is read against the strip's own border colour, so a ground that varies from that colour can hide content or invent it.",
]

# A WFC layout join check (imaging/wfc.py check_layout).
LAYOUT_NOT_PROVEN = [
    "Whether the tiles' own edge pixels are right — this check compares peering signatures, not pixels (the seam proof checks the pixels).",
    "Whether the layout looks good, reads clearly, or plays well.",
]


def not_proven(declared: list[str] | tuple[str, ...] | None = None) -> list[str]:
    """One checker's `notProven` list: its declared entries, cleaned and
    de-duplicated, or the generic entry when it declares none."""
    out: list[str] = []
    for entry in declared or []:
        text = " ".join(str(entry).split())
        if text and text not in out:
            out.append(text)
    return out or [GENERIC]


def attach(result: dict, declared: list[str] | tuple[str, ...] | None = None) -> dict:
    """The same result with its `notProven` list set. A list the result
    already carries wins over the declared one, so a checker that computed
    its own entries keeps them."""
    if not result.get("notProven"):
        result["notProven"] = not_proven(declared)
    return result
