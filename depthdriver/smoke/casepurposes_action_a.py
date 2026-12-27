"""Split out of smoke/cases.py (issue #961): entries 'generate' to 'lone-cleanup' of the _ACTION_PURPOSE table (split by entries for the file cap; the aggregator in casepurposes_action.py merges the parts)."""
from __future__ import annotations



_ACTION_PURPOSE_A = {
    "generate": ("This case proves the generate action, driven through a "
                 "subject's recipe, produces the picture the step's description "
                 "asks for: the item's red glass potion bottle with a round body "
                 "and a cork stopper, named in the subject's Look so the "
                 "composed prompt a run records names a concrete thing. It is "
                 "wrong when the picture is a different object, or the recipe "
                 "path fails to compose the ask at all."),
    "icon": ("This case proves the icon action makes the subject's inventory "
             "icon: the red glass potion bottle, centred and readable at small "
             "size. It is wrong when the icon is unreadable at the size it "
             "will be used at, or shows a different object."),
    "variant": ("This case proves the variant action makes exactly the named "
                "change on an approved picture: the test card's blue circle "
                "becomes yellow, made exactly by the SD repaint's colour "
                "mechanism, and nothing else on the card changes. It is wrong "
                "when any other region of the card moves or changes colour."),
    "tile": ("This case proves the tile action generates a step's materials "
             "and makes them seamless: the short green grass floor and the grey "
             "flagstone path, each declared seamless. It is wrong when a seam "
             "shows in either material, or a material is not what its tile "
             "names."),
    "wang": ("This case proves the wang action builds a corner tileset "
             "joining two materials — the short green grass and the grey flagstone "
             "the setup's tile runs made and approved first. It is wrong "
             "when the transitions where the materials meet blur, mix the "
             "patches up, or break a tile."),
    "body": ("This case proves the body action builds a three-dimensional "
             "body from an approved front picture, on the character type, "
             "under the proportion gates the case itself declares. It is "
             "wrong when the build falls outside the declared bands, or the "
             "mesh keep rules drop or double the body."),
    "sound": ("This case proves the sound action makes the named cue through "
              "a subject's recipe: a short wooden door creak, then a soft "
              "thud, for the heavy wooden door in the subject's Look. The "
              "audio judge is existence and size by design, so the case "
              "proves the cue comes back as a real sound file of a plausible "
              "length — it is wrong when nothing, or a stub, comes back."),
    "preview": ("This case proves the preview action pairs a subject's two "
                "newest approved pictures into the one before-and-after sheet: "
                "the older captioned Before on the left, the newer captioned "
                "After on the right. It is wrong when the sheet is not exactly "
                "that pair under their captions."),
    "smooth": ("This case proves the smooth action takes a subject's "
               "existing three-dimensional body and returns the same body "
               "cleaner: its view pictures tuned against the proportion "
               "gates the case declares, its form and proportions kept "
               "inside those bands. It is wrong when the smoothed body "
               "drifts out of band, or smoothing melts, pinches or "
               "collapses part of it away."),
    "turnaround": ("This case proves the turnaround action makes the four "
                   "body pictures in one sheet run — the body recipe's "
                   "sheet composition — and registers each cut view as the "
                   "subject's picture for that view. It is wrong when a "
                   "view is missing, doubled, cut off, or not the same "
                   "figure as the other three."),
    "flatanim": ("This case proves the flatanim action makes a strip of "
                 "frames of the named effect — a burst of glowing blue "
                 "sparks, from the subject's approved picture of it — "
                 "consistent from frame to frame. It is wrong when the "
                 "frames disagree with each other, or the strip animates a "
                 "different effect."),
    "film": ("This case proves the film action makes the clip of a "
             "story-scene panel whose row asks for one, starting from "
             "the panel's approved picture, and registers the clip "
             "against its panel for review. It is wrong when the clip "
             "is missing, is not the panel's scene in motion, or stands "
             "against a panel that did not ask for one."),
    "composite": ("This case proves the composite action makes a "
                  "story-scene panel's picture from the art that "
                  "already stands — the environment's approved "
                  "picture as the base, each placed subject's art "
                  "keyed, scaled by the placement's height and the "
                  "environment's perspective derivation, and laid at "
                  "its anchor — and registers it against its panel "
                  "for review. It is wrong when the picture is "
                  "missing, when a placed subject is absent or stands "
                  "at the wrong size or place, or when the picture "
                  "shows art the panel does not declare."),
    "cutout": ("This case proves the cutout action cuts a character's "
               "approved picture into the named parts — back arm, torso, "
               "head, front arm — as full-canvas layers, completing what "
               "other parts hid, with the parts data a 2D skeleton needs. "
               "It is wrong when a named part is missing or incomplete, or "
               "the stacked layers do not make the whole character again."),
    "i2v": ("This case proves the i2v action prepares a video seed from the "
            "body step's approved front still — the picture and description "
            "for the walk clip — without changing the subject. It is wrong "
            "when the seed's subject or pose differs from the approved "
            "still it was prepared from."),
    "pixel": ("This case proves the pixel operation shrinks a picture to "
              "game size and keeps its colours clean: it feeds the "
              "silhouette fixture and is judged on the operation's own "
              "effect. It is wrong when the shrunk picture blends colours "
              "the source does not have, or loses the figure."),
    "frame": ("This case proves the frame operation centres a picture and "
              "trims its empty edges, writing the named output: it feeds "
              "the guide fixture. It is wrong when the figure is off-centre "
              "in the result, or the trim cuts into the figure or leaves "
              "the empty edges on."),
    "majority-vote": ("This case proves majority-vote downscales flat art "
                      "with no blended colours: each output cell takes the "
                      "majority colour of its supersampled source block. It "
                      "feeds the blocks fixture, and the speckle the judge "
                      "expects is derived from that fixture — it is wrong "
                      "when a cell takes a colour its block does not "
                      "majority-hold."),
    "palette-snap": ("This case proves palette-snap repaints a picture "
                     "using only the style-lock palette the case sets: it "
                     "feeds the test card against a seven-colour lock. It "
                     "is wrong when the result carries a colour outside the "
                     "lock, or the card's shapes are lost in the repaint."),
    "unfake": ("This case proves unfake recovers fake pixel art's true "
               "native grid — one real pixel per cell — from the fake "
               "fixture the case feeds. It is wrong when the rebuilt "
               "picture's grid is not the fixture's true grid, or cells "
               "blend across it."),
    "lone-cleanup": ("This case proves lone-cleanup repaints exactly the "
                     "lone pixels and spares the high-contrast detail: it "
                     "feeds the speckled fixture, whose planted strays and "
                     "spared pixels the judge counts by name. It is wrong "
                     "when a planted stray survives, or a spared detail "
                     "pixel is repainted."),
}
