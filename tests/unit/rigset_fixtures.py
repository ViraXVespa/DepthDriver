"""The rig-set tests' synthetic enrolment family (DD #2708): the
sound enrolment, the entry and document builders and the measured-now
builder the tests in test_rigset validate and re-derive against."""
from tools.rigset import setlib


def _enrolment(**overrides):
    enrolment = {
        "verts": 1000, "faces": 900, "pieces": 1,
        "bones": ["foot.L", "foot.R", "jaw", "shin.L", "shin.R",
                  "thigh.L", "thigh.R", "upper_arm.L", "upper_arm.R"],
        "height": 2.0, "weighted_verts": 1000, "unweighted_verts": 0,
        "per_bone_strongest": {"jaw": 100},
        "regions": {region: {"verts": 200, "unweighted": 0, "mean_total": 1.0,
                             "bone_weight": {}}
                    for region in setlib.REGIONS},
        "travel_max": 0.4, "travel_mean": 0.1, "moved_fraction": 0.9,
        "bone_travel_max": 0.5, "min_z": 0.0, "max_z": 2.0, "foot_min_z": 0.0,
        "head_band_width_share": 0.3,
    }
    enrolment.update(overrides)
    return enrolment


def _entry(entry_id="good-rig-a", **overrides):
    entry = {"id": entry_id, "kind": "good", "knowledge": "manufactured",
             "expected": {"verdict": "clean", "claims": []},
             "ground": "built by the standing rig stage over a clean body; "
                       "measured directly at enrolment",
             "source": {"record": "corpus v2 entry good-a, rigged in this act"},
             "artefact": f"blends/{entry_id}.blend", "sha256": "0" * 64,
             "enrolment": _enrolment()}
    entry.update(overrides)
    return entry


def _doc(*entries):
    return {"schema": setlib.SCHEMA, "set": "rigset-test", "entries": list(entries)}


def _measured(**overrides):
    now = _enrolment()
    now.update(overrides)
    return now
