"""Split out of smoke/cases.py (issue #961): entries 'action:generate@customization/piece' to 'action:body@npc/body' of the _TERRITORY_SCENARIO table (split by entries for the file cap; the aggregator in casescenarios_territory.py merges the parts)."""
from __future__ import annotations

from depthdriver.smoke.casescenarios import _CLAY_VIEWS_NOTE

_TERRITORY_SCENARIO_A = {
    "action:generate@customization/piece": (
        "A studio generation test on the customization type's piece step: the "
        "generate action was asked, through the piece recipe, for a spread of "
        "four variants of the piece the step's notes describe — a straight "
        "nose, medium bridge, drawn to sit on the face's front view — and the "
        "best variant is picked and approved. A successful result is a spread "
        "in which at least one variant clearly draws that piece as described, "
        "and the picked variant is that drawing — not a blank field or an "
        "unrelated picture carried through the pick."),
    "action:generate@building/views": (
        "A building-views test: the setup first made the building's outside "
        "view — a timber gatehouse with a steep shingled roof and a stone "
        "step, seen straight on from the lane — and approved its picture. The "
        "judged run made the hall from that approved picture, through the "
        "views table's declared link, so the case proves the link, not two "
        "separate pictures. A successful result is the hall the outside view "
        "promises: the same gatehouse's inside — timber walls, a long bench, "
        "a lantern on a hook by the door — recognisably the interior of the "
        "building the setup drew, not a different building's room."),
    "action:generate@story-scene/panels": (
        "A story-scene panels test: the setup made the plain establishing "
        "panel — a stone gatehouse at dawn, the road empty, mist on the "
        "fields — and the judged run made the threshold panel's behind layer: "
        "the gatehouse doorway from inside, lamplight spilling out onto the "
        "step. The behind layer is the scene art the game places the "
        "character into, and the panel declares the character's slot. A "
        "successful result is that behind layer as described, with the "
        "slot's place in the frame left clear — no figure drawn into the "
        "slot, and nothing in the scene the panel does not name."),
    "action:generate@decoration/art": (
        "A studio generation test on the decoration type's art step: the "
        "generate action was asked, through the decoration type's own "
        "recipe, for the picture the prompt below describes — a wooden "
        "barrel bound with two iron hoops. A successful result is one clear "
        "picture of exactly that object, on a plain background, with "
        "nothing extra in the picture."),
    "action:generate@projectile/art": (
        "A studio generation test on the projectile type's art step: the "
        "generate action was asked, through the projectile type's own "
        "recipe, for the picture the prompt below describes — a glowing "
        "blue energy bolt with a bright core and a short sparkling trail. A "
        "successful result is one clear picture of exactly that object, on "
        "a plain background, with nothing extra in the picture."),
    "action:generate@resource/art": (
        "A studio generation test on the resource type's art step: the "
        "generate action was asked, through the resource type's own "
        "recipe, for the picture the prompt below describes — a rocky "
        "outcrop veined with copper ore. A successful result is one clear "
        "picture of exactly that object, on a plain background, with "
        "nothing extra in the picture."),
    "action:generate@ui/art": (
        "A studio generation test on the ui type's art step: the generate "
        "action was asked, through the ui type's own recipe, for the "
        "picture the prompt below describes — a rectangular wooden panel "
        "with carved corners and a small brass name plate. A successful "
        "result is one clear picture of exactly that object, on a plain "
        "background, with nothing extra in the picture."),
    "action:generate@biome/art": (
        "A studio generation test on the biome type's art step: the "
        "generate action was asked, through the biome type's own recipe, "
        "for one seamless texture — the cracked earth the case pins the "
        "step's tiles table to; the step carries no Look naming an object. "
        "A successful result is that material filling the whole picture, "
        "edge to edge, even and clean — no object, no border, and no "
        "visible seam, streak or defect. A picture of a named object on a "
        "plain background is the wrong result here, however well drawn."),
    "action:rig@character/animation": (
        "A rig test in the rig action's pipeline home, the character type's "
        "animation step: the walk there built the subject's body the way a "
        "person does — a still generated and approved as the front view, "
        "the body built and its mesh approved — and the rig action rigged "
        "that kept body into the posed blend the animate action renders "
        "from. The result is the rig's report. A successful result is a "
        "report of a real rigging: the walk skeleton fitted to the body and "
        "skinned, by whichever weights the report names, the mesh proven "
        "to follow the bones, and the build's measurements recorded beside "
        "the machine probe — not the bare probe the action's own case "
        "settles for."),
    "action:edit@character/model": (
        "A studio mesh-edit test on the character type's model step: the "
        "edit action drew the change the prompt below names on the "
        "subject's whole-body picture, then refined a copy of its "
        "three-dimensional body with the direct3d refiner — the refiner "
        "this case names, not the default — to match. The attached results "
        "are that refined body drawn in plain grey clay from the front "
        "three-quarter and from five sides — front, left, right, back and above "
        "— with no colour or texture, because what is being judged is the "
        "body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body, the same figure "
        "the picture showed, carrying the change the prompt names — what "
        "the change adds is meant to be there, not an extra part — with "
        "everything the change does not name unchanged, complete, with no "
        "missing parts, no extra bodies, and no collapsed or melted "
        "geometry."),
    "action:body@npc/body": (
        "A studio body-building test on the npc type's body step: the body "
        "action built a three-dimensional body for an npc subject from its "
        "approved picture, the attached reference. The attached results are "
        "that body drawn in plain grey clay from the front three-quarter "
        "and from five sides — front, left, right, back and above — with no colour "
        "or texture, because what is being judged is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body matching the "
        "reference subject's form and proportions, complete, with no "
        "missing parts, no extra bodies, and no collapsed or melted "
        "geometry — carried by the npc type's own recipe and step wiring, "
        "which is what this case exists to prove."),
}
