"""The known-verdict rig set's machinery (DD #2708): the manifest
model and its validation, and the verification act's verdict
re-derivation over synthetic measurements — no Blender, no live
artefacts."""
import unittest

from tools.rigset import setlib, verify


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


class ValidateCase(unittest.TestCase):
    def test_a_sound_manifest_validates(self):
        defect = _entry("defect-frozen-a", kind="defect",
                        expected={"verdict": "flagged", "claims": ["frozen"]},
                        source={"base": "good-rig-a", "record": ""})
        self.assertEqual(setlib.validate_manifest(_doc(_entry(), defect)), [])

    def test_good_must_expect_clean(self):
        bad = _entry(expected={"verdict": "flagged", "claims": ["frozen"]})
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("good entry must expect clean" in p for p in problems))

    def test_flagged_names_claims_in_the_vocabulary(self):
        bad = _entry("defect-x", kind="defect",
                     expected={"verdict": "flagged", "claims": ["skating"]})
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("not a rig-set class" in p for p in problems))

    def test_no_ground_no_enrolment(self):
        bad = _entry(ground="  ")
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("no ground stated" in p for p in problems))

    def test_region_claims_name_their_region_and_factor(self):
        bad = _entry("defect-u", kind="defect",
                     expected={"verdict": "flagged", "claims": ["under_weighted_region"]})
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("names no region" in p for p in problems))
        self.assertTrue(any("factor is" in p for p in problems))

    def test_proportion_names_an_enrolled_base(self):
        bad = _entry("defect-p", kind="defect",
                     expected={"verdict": "flagged", "claims": ["proportion"]})
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("names no enrolled base" in p for p in problems))

    def test_motion_shortfall_names_an_enrolled_base(self):
        bad = _entry("defect-m", kind="defect", factor=0.15,
                     expected={"verdict": "flagged", "claims": ["motion_shortfall"]})
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("names no enrolled base" in p for p in problems))

    def test_base_must_be_in_the_set(self):
        orphan = _entry("defect-f", kind="defect",
                        expected={"verdict": "flagged", "claims": ["frozen"]},
                        source={"base": "not-enrolled"})
        problems = setlib.validate_manifest(_doc(orphan))
        self.assertTrue(any("is not in the set" in p for p in problems))


class RederiveCase(unittest.TestCase):
    def test_clean_reads_clean(self):
        self.assertEqual(verify.rederive(_entry(), _measured(), {}), [])

    def test_clean_with_unweighted_verts_fails(self):
        problems = verify.rederive(_entry(), _measured(unweighted_verts=12), {})
        self.assertTrue(any("unweighted vertices" in p for p in problems))

    def test_frozen_reads_frozen(self):
        entry = _entry("defect-frozen-a", kind="defect",
                       expected={"verdict": "flagged", "claims": ["frozen"]},
                       source={"base": "good-rig-a"})
        now = _measured(weighted_verts=0, unweighted_verts=1000, travel_max=0.0)
        self.assertEqual(verify.rederive(entry, now, {}), [])

    def test_frozen_that_moves_fails(self):
        entry = _entry("defect-frozen-a", kind="defect",
                       expected={"verdict": "flagged", "claims": ["frozen"]},
                       source={"base": "good-rig-a"})
        now = _measured(weighted_verts=0, unweighted_verts=1000, travel_max=0.2)
        problems = verify.rederive(entry, now, {})
        self.assertTrue(any("still surface" in p or "still" in p for p in problems))

    def test_unweighted_region_reads(self):
        entry = _entry("defect-u", kind="defect", region="leg_l",
                       expected={"verdict": "flagged", "claims": ["unweighted_region"]},
                       source={"base": "good-rig-a"})
        regions = {r: {"verts": 200, "unweighted": 0, "mean_total": 1.0,
                       "bone_weight": {}} for r in setlib.REGIONS}
        regions["leg_l"] = {"verts": 200, "unweighted": 200, "mean_total": 0.0,
                            "bone_weight": {}}
        self.assertEqual(verify.rederive(entry, _measured(regions=regions), {}), [])
        regions["arm_l"] = {"verts": 200, "unweighted": 100, "mean_total": 0.5,
                            "bone_weight": {}}
        problems = verify.rederive(entry, _measured(regions=regions), {})
        self.assertTrue(any("not the named region's alone" in p for p in problems))

    def test_wrong_region_weights_reads(self):
        entry = _entry("defect-w", kind="defect",
                       expected={"verdict": "flagged", "claims": ["wrong_region_weights"]},
                       source={"base": "good-rig-a"})
        base_regions = {r: {"verts": 200, "unweighted": 0, "mean_total": 1.0,
                            "bone_weight": {}} for r in setlib.REGIONS}
        base_regions["leg_l"]["bone_weight"] = {"thigh.L": 90.0, "shin.L": 60.0,
                                                "thigh.R": 40.0}
        base_regions["leg_r"]["bone_weight"] = {"thigh.R": 90.0, "shin.R": 60.0,
                                                "thigh.L": 40.0}
        measured = {"good-rig-a": _measured(regions=base_regions)}
        regions = {r: {"verts": 200, "unweighted": 0, "mean_total": 1.0,
                       "bone_weight": {}} for r in setlib.REGIONS}
        regions["leg_l"]["bone_weight"] = {"thigh.R": 90.0, "shin.R": 60.0, "thigh.L": 5.0}
        regions["leg_r"]["bone_weight"] = {"thigh.L": 90.0, "shin.L": 60.0, "thigh.R": 5.0}
        self.assertEqual(verify.rederive(entry, _measured(regions=regions), measured), [])
        regions["leg_r"]["bone_weight"] = {"thigh.R": 90.0}
        problems = verify.rederive(entry, _measured(regions=regions), measured)
        self.assertTrue(any("opposite leg" in p for p in problems))

    def test_motion_shortfall_reads_against_its_base(self):
        entry = _entry("defect-m", kind="defect", factor=0.15,
                       expected={"verdict": "flagged", "claims": ["motion_shortfall"]},
                       source={"base": "good-rig-a"})
        measured = {"good-rig-a": _measured(travel_max=0.4)}
        now = _measured(travel_max=0.06)
        self.assertEqual(verify.rederive(entry, now, measured), [])
        now = _measured(travel_max=0.4)
        problems = verify.rederive(entry, now, measured)
        self.assertTrue(any("not the stated factor" in p for p in problems))

    def test_proportion_reads_against_its_base(self):
        entry = _entry("defect-p", kind="defect",
                       expected={"verdict": "flagged", "claims": ["proportion"]},
                       source={"base": "good-rig-a"})
        measured = {"good-rig-a": _measured(head_band_width_share=0.5)}
        self.assertEqual(verify.rederive(
            entry, _measured(head_band_width_share=0.65), measured), [])
        problems = verify.rederive(
            entry, _measured(head_band_width_share=0.52), measured)
        self.assertTrue(any("head band width share" in p for p in problems))

    def test_grounding_float_and_sunk_read(self):
        measured = {"good-rig-a": _measured(min_z=-1.0, max_z=1.0)}
        entry = _entry("defect-g", kind="defect", grounding_form="float",
                       expected={"verdict": "flagged", "claims": ["grounding"]},
                       source={"base": "good-rig-a"})
        self.assertEqual(verify.rederive(
            entry, _measured(min_z=-1.3, max_z=1.0), measured), [])
        problems = verify.rederive(
            entry, _measured(min_z=-1.0, max_z=1.0), measured)
        self.assertTrue(any("nothing hangs below" in p for p in problems))
        problems = verify.rederive(
            entry, _measured(min_z=-1.3, max_z=0.7), measured)
        self.assertTrue(any("the body itself moved" in p for p in problems))
        sunk = _entry("defect-g2", kind="defect", grounding_form="sunk",
                      expected={"verdict": "flagged", "claims": ["grounding"]},
                      source={"base": "good-rig-a"})
        self.assertEqual(verify.rederive(
            sunk, _measured(min_z=-1.2, max_z=0.8), measured), [])
        problems = verify.rederive(
            sunk, _measured(min_z=-1.2, max_z=1.0), measured)
        self.assertTrue(any("did not go down whole" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
