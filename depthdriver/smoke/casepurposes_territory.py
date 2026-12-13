"""Split out of smoke/cases.py (issue #961): what each territory case proves, in plain words — the per-territory purposes (issue #1076)."""
from __future__ import annotations



# The territory cases' purposes, by case id: what the case proves on
# its territory — the type's own recipe, prompt layers and step
# fields running live, which the action's own case on another type
# cannot see.
_TERRITORY_PURPOSE = {
    "action:generate@customization/piece": (
        "This case proves the generate action runs the customization "
        "type's piece step on its own recipe: a spread of four variants "
        "of the piece the step's notes name, with the best picked and "
        "approved the way a person's pick is. The item case cannot see "
        "this flow — the piece step's own field is its notes, and the "
        "spread-and-pick shape is the piece route's own."),
    "action:generate@building/views": (
        "This case proves the building type's linked view set: the hall "
        "is generated from the approved outside view of the same "
        "building, through the views step's declared link — the case "
        "proves the link, not two separate pictures. It is wrong when "
        "the hall is not the outside view's building inside."),
    "action:generate@story-scene/panels": (
        "This case proves the story-scene type's panel flow: the "
        "panels step's table drives two panels, and the judged run "
        "makes the character-slot panel's behind layer with the slot "
        "left empty for the character the game places into it. The "
        "whole type had no case before this one."),
    "action:generate@decoration/art": (
        "This case proves the generate action runs on the decoration "
        "type's own recipe and step fields, its Look naming the barrel "
        "the picture is checked against. A type with no case never "
        "runs its own recipes live; this is the decoration type's."),
    "action:generate@projectile/art": (
        "This case proves the generate action runs on the projectile "
        "type's own recipe and step fields, its Look naming the energy "
        "bolt the picture is checked against. A type with no case "
        "never runs its own recipes live; this is the projectile "
        "type's."),
    "action:generate@resource/art": (
        "This case proves the generate action runs on the resource "
        "type's own recipe and step fields, its Look naming the copper "
        "outcrop the picture is checked against. A type with no case "
        "never runs its own recipes live; this is the resource type's."),
    "action:generate@ui/art": (
        "This case proves the generate action runs on the ui type's "
        "own recipe and step fields, its Look naming the wooden panel "
        "the picture is checked against. A type with no case never "
        "runs its own recipes live; this is the ui type's."),
    "action:generate@biome/art": (
        "This case proves the generate action runs the biome type's "
        "art recipe, which asks for one seamless texture and carries "
        "no Look: the case pins the step's required tiles table to "
        "one named material, cracked earth, the material the run "
        "makes and the material its ask names. It is wrong when "
        "the run returns an object picture instead of the seamless "
        "texture."),
    "action:body@npc/body": (
        "This case proves the body pipeline runs on the npc type: its "
        "own recipe and body step wiring, under the same declared "
        "gates as the character case. A broken npc-specific flow is "
        "exactly what it exists to catch; the character's cases "
        "cannot see it."),
    "action:body@enemy/model": (
        "This case proves the body pipeline runs on the enemy type: "
        "its own recipe and model step wiring, under the same declared "
        "gates as the character case. A broken enemy-specific flow is "
        "exactly what it exists to catch."),
    "action:body@sub-boss/model": (
        "This case proves the body pipeline runs on the sub-boss "
        "type: its own recipe and model step wiring, under the same "
        "declared gates as the character case. A broken "
        "sub-boss-specific flow is exactly what it exists to catch."),
    "action:body@boss/model": (
        "This case proves the body pipeline runs on the boss type: "
        "its own recipe and model step wiring, under the same "
        "declared gates as the character case. A broken boss-specific "
        "flow is exactly what it exists to catch."),
    "action:body@character/model": (
        "This case proves the body action's multi-view axis: four "
        "view pictures wired into the multi-view workflow — a "
        "different saved workflow from the single-front-picture "
        "builds — on the character type's model step, which no case "
        "walked before. It is wrong when the wiring drops a view, or "
        "the build falls outside the declared gates."),
    "action:smooth@npc/body": (
        "This case proves smooth runs on the npc type: its recipe "
        "carries the views block smooth reads, and this case is that "
        "block's recurring run on the npc body step, under the body "
        "cases' gates."),
    "action:smooth@enemy/model": (
        "This case proves smooth runs on the enemy type: its recipe "
        "carries the views block smooth reads, and this case is that "
        "block's recurring run on the enemy model step, under the "
        "body cases' gates."),
    "action:smooth@sub-boss/model": (
        "This case proves smooth runs on the sub-boss type: its "
        "recipe carries the views block smooth reads, and this case "
        "is that block's recurring run on the sub-boss model step, "
        "under the body cases' gates."),
    "action:smooth@boss/model": (
        "This case proves smooth runs on the boss type: its recipe "
        "carries the views block smooth reads, and this case is that "
        "block's recurring run on the boss model step, under the body "
        "cases' gates."),
    "action:rig@character/animation": (
        "This case proves rig in its pipeline home: the character's "
        "animation step, where the walk has built a real kept body, "
        "rigged into the posed blend animate renders from — with the "
        "build's measurements in the report beside the probe's. The "
        "action's own case proves only the report path on a subject "
        "with nothing to rig."),
    "action:edit@character/model": (
        "This case proves edit's refiner axis: the named direct3d "
        "choice routes the kept mesh through the Direct3D workflow "
        "instead of the default refiner, on the character type's "
        "model step — a second walk of that step. It is wrong when "
        "the refine runs through the default refiner, or the refined "
        "body falls outside the gates."),
}
