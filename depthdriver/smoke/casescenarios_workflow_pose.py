"""The pose and pose-frame workflow scenarios, split off the workflow scenario table at the file cap."""
from __future__ import annotations

_WORKFLOW_SCENARIO_POSE = {
    "sdpose": ("A pose-map test: the setup was given the attached silhouette. "
               "A successful result is an OpenPose skeleton on black."),
    "pose-draw": ("A pose-map test: the setup was given the saved walk frame. "
                  "A successful result is an OpenPose skeleton on black."),
    "sd15-pose-frames": ("A frames test: the setup was given a reference picture "
                         "and a pose map. A successful result is one picture "
                         "at the asked size."),
}
