"""Split out of smoke/cases.py (issue #961): the pose and pose-frame workflow purposes."""
from __future__ import annotations

_WORKFLOW_PURPOSE_D = {
    "sdpose": ("This case proves the sdpose workflow reads a picture as an "
               "OpenPose map. It takes in the silhouette; the result is right "
               "when the map is a colored skeleton on black, and wrong when "
               "the map is blank, a photograph, or missing the limbs."),
    "pose-draw": ("This case proves the pose-draw workflow draws an OpenPose "
                  "frame as a map. It takes the saved walk frame; the result "
                  "is right when the map is a colored skeleton on black, and "
                  "wrong when the map is blank or the limbs are missing."),
    "sd15-pose-frames": ("This case proves the sd15-pose-frames workflow draws "
                         "one frame from a reference picture and a pose map. "
                         "The result is right when a picture comes back at "
                         "the asked size, and wrong when the run saves nothing "
                         "or the picture is blank."),
}
