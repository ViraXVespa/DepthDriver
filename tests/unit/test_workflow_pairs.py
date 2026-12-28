"""The still/edit pair guard (issue #934): the catalog's twins are derived, the committed
pairs agree on their backbone, a planted divergence is named, and the exemption table is
held honest both ways."""
import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.comfy import pairs as P
from depthdriver import shipcatalog as catalog

WF = REPO / "workflows"

PAIR_IDS = [("flux3-klein", "flux3-klein-edit"), ("klein-base-4b", "klein-base-4b-edit"),
            ("krea2-turbo", "krea2-turbo-edit"), ("qwen-bf16", "qwen-bf16-edit"),
            ("qwen-int8", "qwen-int8-edit"), ("sd15", "sd15-edit"), ("sd3", "sd3-edit"),
            ("sdxl", "sdxl-edit"), ("ssd-1b", "ssd-1b-edit"), ("zimage-turbo", "zimage-turbo-edit")]


def _ui(nodes):
    return {"id": "synthetic", "revision": 0, "last_node_id": 99, "last_link_id": 99,
            "nodes": nodes, "links": [], "groups": [], "config": {}, "extra": {},
            "version": 0.4}


def _node(nid, kind, title, widgets, values):
    return {"id": nid, "type": kind, "title": title, "inputs": [], "outputs": [],
            "properties": {"dd_widgets": list(widgets)}, "widgets_values": list(values)}


def _pair_ui(prefix, unet_name, steps):
    return _ui([
        _node(1, "UNETLoader", "", ["unet_name", "weight_dtype"],
              [unet_name, "default"]),
        _node(2, "KSampler", "", ["seed", "steps", "cfg", "sampler_name", "scheduler",
                                  "denoise"],
              [1, steps, 7.0, "euler", "normal", 1.0]),
        _node(3, "SaveImage", "DD:save", ["filename_prefix"], [prefix]),
    ])


def _pair_tree(tmp, still_ui, edit_ui):
    base = Path(tmp)
    (base / "still").mkdir()
    (base / "edit").mkdir()
    (base / "still" / "tiny.json").write_text(json.dumps(still_ui), encoding="utf-8")
    (base / "edit" / "tiny-edit.json").write_text(json.dumps(edit_ui), encoding="utf-8")
    rows = [{"id": "tiny", "kind": "still", "file": "still/tiny.json"},
            {"id": "tiny-edit", "kind": "edit", "file": "edit/tiny-edit.json"}]
    return rows, base


class PairDerivation(unittest.TestCase):
    def test_the_catalog_pairs_are_the_nine_twins(self):
        pairs, problems = P.workflow_pairs(catalog.workflows())
        self.assertEqual(problems, [])
        self.assertEqual(sorted((s["id"], e["id"]) for s, e in pairs), PAIR_IDS)

    def test_an_unpaired_edit_is_named(self):
        rows = [{"id": "solo-edit", "kind": "edit", "file": "edit/solo-edit.json"}]
        pairs, problems = P.workflow_pairs(rows)
        self.assertEqual(pairs, [])
        self.assertEqual(len(problems), 1)
        self.assertIn("solo-edit", problems[0])
        self.assertIn("no still twin", problems[0])


class CommittedPairs(unittest.TestCase):
    def test_committed_pairs_agree(self):
        self.assertEqual(P.workflow_pair_problems(), [])

    def test_the_krea_lora_exemption_is_load_bearing(self):
        problems = P.workflow_pair_problems(exemptions={})
        self.assertTrue(any("krea2-turbo" in p and "krea2_style_reference.safetensors" in p
                            for p in problems), problems)

    def test_the_zimage_checkpoint_exemptions_are_load_bearing(self):
        problems = P.workflow_pair_problems(exemptions={})
        self.assertTrue(any("zimage-turbo" in p and "z_image_turbo_int8_convrot.safetensors" in p
                            for p in problems), problems)
        self.assertTrue(any("zimage-turbo" in p
                            and "qwen_image_edit_2511_int8_convrot.safetensors" in p
                            for p in problems), problems)

    def test_the_zimage_recipe_exemption_is_load_bearing(self):
        problems = P.workflow_pair_problems(recipe_exemptions={})
        self.assertTrue(any("zimage-turbo" in p and "the sampling recipe differs" in p
                            for p in problems), problems)


class PlantedDivergence(unittest.TestCase):
    def test_a_planted_recipe_divergence_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, base = _pair_tree(tmp, _pair_ui("dd/tiny", "tiny.safetensors", 20),
                                    _pair_ui("dd/tiny-edit", "tiny.safetensors", 99))
            problems = P.workflow_pair_problems(rows, base, exemptions={}, recipe_exemptions={})
        self.assertTrue(any("tiny" in p and "steps=99" in p for p in problems), problems)

    def test_a_planted_recipe_divergence_with_an_exemption_is_quiet(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, base = _pair_tree(tmp, _pair_ui("dd/tiny", "tiny.safetensors", 20),
                                    _pair_ui("dd/tiny-edit", "tiny.safetensors", 99))
            problems = P.workflow_pair_problems(rows, base, exemptions={},
                                                recipe_exemptions={"tiny": "a recorded reason"})
        self.assertEqual(problems, [])

    def test_a_planted_model_file_divergence_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, base = _pair_tree(tmp, _pair_ui("dd/tiny", "tiny.safetensors", 20),
                                    _pair_ui("dd/tiny-edit", "other.safetensors", 20))
            problems = P.workflow_pair_problems(rows, base, exemptions={}, recipe_exemptions={})
        self.assertTrue(any("tiny" in p and "other.safetensors" in p
                            for p in problems), problems)

    def test_a_copied_save_prefix_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, base = _pair_tree(tmp, _pair_ui("dd/tiny", "tiny.safetensors", 20),
                                    _pair_ui("dd/tiny", "tiny.safetensors", 20))
            problems = P.workflow_pair_problems(rows, base, exemptions={}, recipe_exemptions={})
        self.assertTrue(any("tiny-edit" in p and "SaveImage" in p for p in problems),
                        problems)

    def test_an_agreeing_pair_is_quiet(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, base = _pair_tree(tmp, _pair_ui("dd/tiny", "tiny.safetensors", 20),
                                    _pair_ui("dd/tiny-edit", "tiny.safetensors", 20))
            self.assertEqual(P.workflow_pair_problems(rows, base, exemptions={}, recipe_exemptions={}), [])


class ExemptionHonesty(unittest.TestCase):
    def test_a_stale_exemption_is_named(self):
        exemptions = {("sd15", "v1-5-pruned-emaonly.safetensors"): "a recorded reason"}
        problems = P.workflow_pair_problems(exemptions=exemptions)
        self.assertTrue(any("sd15" in p and "stale" in p for p in problems), problems)

    def test_an_exemption_for_no_pair_is_named(self):
        exemptions = {("nope", "x.safetensors"): "a recorded reason"}
        problems = P.workflow_pair_problems(exemptions=exemptions)
        self.assertTrue(any("nope" in p and "no measured still/edit pair" in p
                            for p in problems), problems)

    def test_a_reasonless_exemption_is_named(self):
        exemptions = {("krea2-turbo", "krea2_style_reference.safetensors"): "  "}
        problems = P.workflow_pair_problems(exemptions=exemptions)
        self.assertTrue(any("carries no reason" in p for p in problems), problems)
        self.assertFalse(any("krea2_style_reference" in p and "loads model file" in p
                             for p in problems), problems)

    def test_a_stale_recipe_exemption_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, base = _pair_tree(tmp, _pair_ui("dd/tiny", "tiny.safetensors", 20),
                                    _pair_ui("dd/tiny-edit", "tiny.safetensors", 20))
            problems = P.workflow_pair_problems(rows, base, exemptions={},
                                                recipe_exemptions={"tiny": "a recorded reason"})
        self.assertTrue(any("recipe exemption for workflow tiny is stale" in p
                            for p in problems), problems)

    def test_a_recipe_exemption_for_no_pair_is_named(self):
        problems = P.workflow_pair_problems(recipe_exemptions={"nope": "a recorded reason"})
        self.assertTrue(any("nope" in p and "no measured still/edit pair" in p
                            for p in problems), problems)

    def test_a_reasonless_recipe_exemption_is_named(self):
        problems = P.workflow_pair_problems(recipe_exemptions={"zimage-turbo": "  "})
        self.assertTrue(any("recipe exemption for workflow zimage-turbo" in p
                            and "carries no reason" in p for p in problems), problems)
        self.assertFalse(any("zimage-turbo" in p and "the sampling recipe differs" in p
                             for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
