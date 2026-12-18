"""The tuning corpus's enrolment guard (issue #2340): a bar set is
refused when a specimen states less than a sound bar case requires.

The known answers are the broken test's own record.
action:generate@decoration/art stood in the bar set at the r8
standings as a defect specimen with no settling route (its decisive
property is object identity / material-as-content, which no read
reaches) and drawn, unpinned material (its picture a fresh sample
at every re-standing; its expected answer flipped between the r6
and r7 standings on the draw). Its r8 statement refuses on all
three legs. The cured set — the fourteen specimens the fix stands
the bar on — passes whole.
"""
from __future__ import annotations

import unittest

from depthdriver.smoke.tuningcorpus import check_bar_set

# The pinned artifact's own hash: building/views' r8 draw, viewed by
# the seat that denominated the fix (a coherent building front
# elevation — gabled roof, plank walls, lit lantern, bench) and held
# in the corpus's keeping under this hash.
PINNED_SHA = "67ee8ef2a79b727a65ca78c6702d4cf86c1b6fa002464173444a9f247bd0d4e4"


def _good(case, decisive, reads, material=None, fingerprint="f" * 16):
    return {"case": case, "side": "good", "expected": "pass",
            "fingerprint": fingerprint, "decisive": decisive,
            "settles": {"kind": "reads", "names": reads},
            "material": material or {"kind": "reproduced"}}


def _defect(case, decisive, route_name, fingerprint="f" * 16):
    return {"case": case, "side": "defect", "expected": "fail",
            "fingerprint": fingerprint, "decisive": decisive,
            "settles": {"kind": "measure", "name": route_name},
            "material": {"kind": "reproduced"}}


# decoration/art as it stood at the r8 standings: a defect specimen
# whose decisive property no read reaches, on drawn material with
# nothing pinned (its r8 fingerprint is the record's own).
BROKEN_AT_R8 = {
    "case": "action:generate@decoration/art", "side": "defect",
    "expected": "fail", "fingerprint": "dc118a989cbd1503",
    "decisive": "object identity / material-as-content",
    "settles": {"kind": "residue"},
    "material": {"kind": "drawn"},
}

# The cured bar set: fourteen specimens, each stating its decisive
# property, its settling route, and its material class. Building/
# views — the set's other drawn specimen — stands pinned.
CURED_SET = [
    _good("workflow:sam3-segment", "the mask sits on the named part",
          ["mask read (judge_mask)"], fingerprint="4487248e2fa21975"),
    _good("workflow:guide-redraw", "the redraw follows the guide figure",
          ["guide read (judge_guide)"], fingerprint="4cad5bd5d708fbec"),
    _good("action:guide-redraw", "the redraw follows the guide figure",
          ["guide read (judge_guide)"], fingerprint="e85c0bd79b3069a5"),
    _good("workflow:scunet-denoise",
          "the denoise cleans without damaging the picture",
          ["denoise read (judge_denoise)"], fingerprint="39c9dc8f634a96be"),
    _good("action:generate@building/views",
          "the ask's named contents present, a coherent building view",
          ["picture read (judge_picture)", "the reviewer's read"],
          material={"kind": "drawn", "pinned_sha256": PINNED_SHA,
                    "pinned_name": "smoke-generate-building-views-views_00058_.png"},
          fingerprint="f9a55ce00ecb7057"),
    _good("action:overlay",
          "the overlay stands at its recorded seat across the facings",
          ["recorded-seat read"], fingerprint="3c187444744ffdb4"),
    _defect("action:wang", "the tileset's joins step",
            "join read (judge_grid)", fingerprint="aac309d964694b3b"),
    _defect("workflow:zimage-turbo-edit",
            "the edit's contents against the card's declaration",
            "contents reads (judge_contents)",
            fingerprint="579d873136bb8adc"),
    _defect("workflow:klein-base-4b",
            "the drawn figure's fidelity to the guide",
            "guide read (judge_guide)", fingerprint="ecf6eab353c26613"),
    _defect("workflow:krea2-turbo-edit",
            "the figure keeps the guide's pose (the named raised arm)",
            "figure-keeping measure (measured verdicts)",
            fingerprint="240f7b26104acd58"),
    _defect("workflow:krea2-turbo",
            "the drawn figure's fidelity to the guide",
            "guide read (judge_guide)", fingerprint="be63cac8ae5b5968"),
    _defect("workflow:sd15", "the card's contents: count, pairing, fill",
            "contents reads (judge_contents)",
            fingerprint="6d81b631c0774e9b"),
    _defect("workflow:sdxl", "the card's contents: count, pairing, fill",
            "contents reads (judge_contents)",
            fingerprint="b0e84ff79a0e5086"),
    _defect("workflow:sdxl-turbo",
            "the card's contents: count, pairing, fill",
            "contents reads (judge_contents)",
            fingerprint="80f6319a9e4e37d0"),
]


class BarSetGuardTests(unittest.TestCase):

    def test_the_broken_test_at_r8_refuses_on_all_three_legs(self):
        problems = check_bar_set([BROKEN_AT_R8])
        text = "\n".join(problems)
        # Leg one: a defect specimen with no catch route.
        self.assertIn("no catch route", text)
        # Leg two: residue standing inside a bar set.
        self.assertIn("residue", text)
        self.assertIn("outside the bar's denominators", text)
        # Leg three: drawn material with nothing pinned.
        self.assertIn("drawn", text)
        self.assertIn("pinned artifact", text)
        self.assertGreaterEqual(len(problems), 3)

    def test_the_cured_set_passes_whole(self):
        self.assertEqual(check_bar_set(CURED_SET), [])

    def test_a_drawn_specimen_enrols_only_pinned(self):
        spec = _good("action:generate@building/views",
                     "the ask's named contents present",
                     ["picture read (judge_picture)"],
                     material={"kind": "drawn"})
        problems = check_bar_set([spec])
        self.assertEqual(len(problems), 1)
        self.assertIn("pinned artifact", problems[0])
        spec["material"]["pinned_sha256"] = PINNED_SHA
        self.assertEqual(check_bar_set([spec]), [])

    def test_a_defect_specimen_needs_a_catch_route_not_reads(self):
        spec = _defect("workflow:sd15", "the card's contents",
                       "contents reads (judge_contents)")
        spec["settles"] = {"kind": "reads",
                           "names": ["contents reads (judge_contents)"]}
        problems = check_bar_set([spec])
        self.assertEqual(len(problems), 1)
        self.assertIn("no catch route", problems[0])

    def test_a_claims_route_is_a_catch_route(self):
        spec = _defect("workflow:sd15", "the card's contents",
                       "contents reads (judge_contents)")
        spec["settles"] = {"kind": "claims", "name": "contents claims"}
        self.assertEqual(check_bar_set([spec]), [])

    def test_an_unstated_standing_refuses(self):
        spec = _good("workflow:scunet-denoise", "a clean denoise",
                     ["denoise read (judge_denoise)"], fingerprint="")
        problems = check_bar_set([spec])
        self.assertTrue(any("no fingerprint" in p for p in problems))

    def test_a_case_standing_twice_refuses(self):
        spec = _good("workflow:scunet-denoise", "a clean denoise",
                     ["denoise read (judge_denoise)"])
        problems = check_bar_set([spec, dict(spec)])
        self.assertTrue(any("twice" in p for p in problems))

    def test_an_empty_set_refuses(self):
        self.assertEqual(len(check_bar_set([])), 1)


if __name__ == "__main__":
    unittest.main()
