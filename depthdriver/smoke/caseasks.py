"""Split out of smoke/cases.py (issue #961): the ask and judge maps — which prompt each workflow kind and workflow is asked with, how long it runs, and which judge reads its result."""
from __future__ import annotations

from depthdriver.smoke.caseprompts import (CARD_SIZED_EDITS, EDIT_PROMPT,
                                           INPAINT_PROMPT,
                                           KREA_REF_PROMPT, REPAINT_EDITS,
                                           REPAINT_NEGATIVE, REPAINT_PROMPT,
                                           STILL_NEGATIVE, STILL_PROMPT,
                                           TILE_PROMPT, WANG_PROMPT)
from depthdriver.smoke.caseprompts_media import (AUDIO_PROMPT,
                                                 FRAMES_STRIP_PROMPT,
                                                 GUIDE_REDRAW_PROMPT,
                                                 MUSIC_PROMPT,
                                                 MULTI_REF_PROMPT,
                                                 SD_REFERENCE_NEGATIVE,
                                                 SD_REFERENCE_PROMPT,
                                                 SD_REFERENCE_STILLS,
                                                 VIDEO_PROMPT,
                                                 ZIMAGE_CONTROL_PROMPT)

# The judge each workflow kind gets, and the run driver kind that fills it.
_KIND_JUDGE = {"still": "picture", "multi-ref-still": "picture", "edit": "picture",
               "inpaint": "inpaint", "denoise": "denoise", "tile": "tile",
               "wang-tile": "wangmask", "frames": "guide", "mesh": "mesh",
               "refine": "mesh", "review": "review", "audio": "audio", "video": "video",
               "segment": "mask", "depth": "depth", "pose": "pose"}
FRAMES_COUNT = 4

# The segment case receives the silhouette fixture (one solid figure on a
# flat ground) and asks for the one part every such figure has and the figure
# drawing names plainly: its head. A referring expression is the whole ask —
# the runner keeps every other word out of this kind.
SEGMENT_PROMPT = "the head"

# Driver kind -> (prompt, negative). Kinds absent here have no prompt to
# give: review asks REVIEW_ASK; mesh, refine and denoise take no text
# prompt at all (their saved workflows have no prompt input).
_KIND_ASK = {"still": (STILL_PROMPT, STILL_NEGATIVE),
             "multi-ref-still": (MULTI_REF_PROMPT, None),
             "edit": (EDIT_PROMPT, None),
             "inpaint": (INPAINT_PROMPT, None),
             "wang-tile": (WANG_PROMPT, None),
             "tile": (TILE_PROMPT, None),
             "audio": (AUDIO_PROMPT, None),
             "video": (VIDEO_PROMPT, None),
             "segment": (SEGMENT_PROMPT, None)}

# Per-workflow asks, where two workflows of one kind need different words:
# both frames workflows condition on the guide, but one redraws it as a
# single drawing and the other draws a strip of frames from it. The
# repaint edits describe their target instead of instructing (above).
# guide-redraw-img2img carries guide-redraw's ask outright: the two
# cases prove the same redraw (the img2img one starts from the guide
# itself), and a frames workflow with no entry here derives prompt=None
# — the run plan then fills the scratch game's default item recipe, a
# placeholder that describes a different picture entirely (issue #1765).
_WORKFLOW_ASK = {"guide-redraw": GUIDE_REDRAW_PROMPT,
                 "birefnet-v2": None,
                 "guide-redraw-img2img": GUIDE_REDRAW_PROMPT,
                 "ace-step-1.5-turbo": MUSIC_PROMPT,
                 "frames-2d": FRAMES_STRIP_PROMPT,
                 "krea2-turbo-edit": KREA_REF_PROMPT,
                 "zimage-turbo": ZIMAGE_CONTROL_PROMPT,
                 "sdxl": SD_REFERENCE_PROMPT,
                 "sd15": SD_REFERENCE_PROMPT,
                 "sd15-pose-frames": SD_REFERENCE_PROMPT,
                 "sdxl-turbo": SD_REFERENCE_PROMPT,
                 **{wid: REPAINT_PROMPT for wid in REPAINT_EDITS}}

# Per-workflow lengths, where a kind's usual length does not fit what the
# workflow makes: the audio kind's 2 s is a sound effect's length, and
# ACE-Step's floor is 10 s — a 2 s run would test nothing musical. 30 s
# is a real piece, and still quick at the turbo settings.
_WORKFLOW_SECONDS = {"ace-step-1.5-turbo": 30.0}

# Per-workflow judges, where a kind's usual judge does not fit what the
# workflow makes: frames-2d's product is a strip of frames, and its
# promise is the same figure at the same size and in the same position
# in every frame — the frames judge checks the strip as a strip, then
# reads each frame against the guide the run was conditioned on, with
# the guide checker's bars. Neither neighbour can make that read: a
# single figure's silhouette check (the kind's guide judge, which
# guide-redraw keeps for its one drawing) is a bar no correct strip
# can clear, and the anim judge's contract lets a good strip move its
# figure between frames on purpose, so its checks pass a strip whose
# frames depart from the guide (issue #1767). A
# repaint's product is the card repainted, so the card judge checks its
# regions against the card's own colours. An instruction edit's product
# is the same card with one named change, so the card judge checks it
# too, against the changed card the ask describes (issue #1068: these
# cases were judged as plain pictures, so the card returned untouched
# passed and the claimed axis was judged by no layer). Krea's edit is a
# reference generation, so the figure judge checks its output's figure
# against the reference it was given. The control and multi-reference
# stills below make the same kind of claim about a picture they were
# fed — zimage's composition control holds the generation to its
# control picture, and the Klein/Krea stills promise a figure keeping
# the guide's outline and pose — so the guide judge checks their
# outputs against the guide, the same figure both controls draw;
# judged as plain pictures, a generation that ignored its control
# passed (issue #1767).
_WORKFLOW_JUDGE = {"frames-2d": "frames",
                   "sd15-pose-frames": "picture",
                   "birefnet-v2": "matte",
                   **{wid: "card" for wid in REPAINT_EDITS},
                   **{wid: "card" for wid in CARD_SIZED_EDITS},
                   "krea2-turbo-edit": "figure",
                   "zimage-turbo": "guide",
                   "klein-base-4b": "guide",
                   "krea2-turbo": "guide",
                   # The SD reference stills declare the card's four
                   # shapes in their colours, and the declared-contents
                   # judge holds the result to them (issue #2958).
                   **{wid: "contents" for wid in SD_REFERENCE_STILLS}}


def _card_fixture(w: dict) -> str:
    """The test card drawn at the size a repaint works at: an img2img
    repaint comes back at the size it was fed, and a model fed far under
    its native pool mangles the card before the repaint question is even
    asked (SDXL's pool is 1024; the 256 card is a sixteenth of it). The
    model's native pool decides, capped at 1024; a workflow with no
    recorded pool gets the 512 card."""
    native = w.get("native_px")
    side = min(int(native), 1024) if native else 512
    if side >= 1024:
        return "card1024"
    if side >= 512:
        return "card512"
    return "card"
# The judge each action is read by, by action name — the
# workflow kinds' map is _KIND_JUDGE above. (Lifted out of
# _action_case, where it stood as an inline literal.)
_ACTION_JUDGE = {"tile": "tile", "wang": "wang", "body": "mesh", "smooth": "mesh",
             "cutout": "cutout", "overlay": "overlay",
             "pixel": "pixel", "frame": "frame", "majority-vote": "majority",
             "palette-snap": "palette", "unfake": "unfake", "lone-cleanup": "lone",
             "outline": "outline", "shade-steps": "shades", "normal-map": "normal",
             "material-maps": "material",
             "proportion": "check", "correct": "correct", "preview": "preview",
             "variant": "contents",
             # The report actions: their results are reports, not files —
             # the mesh checker's reading, the rig action's report, the
             # tune loop's and the checklist check's own verdicts, the
             # reference description, the exported document. Each gets
             # the judge that reads its report (see verdicts.py).
             "mesh": "mesh-check", "rig": "report", "tune": "tune",
             "review": "reviewed", "reference": "describe", "export": "export",
             # Edit's kept product is the refined model copy; guide-redraw
             # is judged against the guide it was fed, like its workflow.
             "edit": "mesh", "guide-redraw": "guide",
             # Flatanim's kept product is the packed down-sheet: the
             # sheet judge reads it against the strip spec the handler
             # records, not as a plain picture (issue #460).
             "flatanim": "downsheet",
             # The sheet action's kept product is the packed sheet
             # itself, one per approved clip: the same sheet judge
             # reads each against the per-clip spec the handler
             # records, under its own judge kind — "downsheet" names
             # flatanim's strip, and the two actions' cases stay
             # distinct in every judge-keyed surface (issue #1074).
             "sheet": "sheet",
             "sound": "audio",
             # Preview-run's kept product is the film itself — an MP4
             # registered on the subject — so the video judge reads
             # it: existence on the machine side, the sampled frames
             # to the VL review. The default picture judge cannot
             # decode a film at all, so a successful filming would
             # have verdicted fail (issue #1988).
             "preview-run": "video",
             # Film's kept product is the panel's clip itself — an MP4
             # registered against its panel — so the video judge reads
             # it too, for the same reason (issue #2542).
             "film": "video"}
