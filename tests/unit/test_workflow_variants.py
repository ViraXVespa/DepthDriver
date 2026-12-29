"""Generated API-format workflow variants: determinism, the DD:-inputs-reach-a-node guard, and
generation correctness for representative workflows (tile-seamless' Scale fix included)."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.comfy import variants as V
from depthdriver.comfy import workflows as W
from depthdriver import shipcatalog as catalog

WF = REPO / "workflows"


def _ui(nodes, links):
    return {"id": "synthetic", "revision": 0, "last_node_id": 99, "last_link_id": 99,
            "nodes": nodes, "links": links, "groups": [], "config": {}, "extra": {}, "version": 0.4}


def _node(nid, kind, title, widgets, ins=(), outs=(), dd_inputs=None):
    props = {"dd_widgets": list(widgets)}
    if dd_inputs:
        props["dd_inputs"] = dd_inputs
    return {"id": nid, "type": kind, "title": title,
            "inputs": [{"name": name, "type": "IMAGE", "link": link} for name, link in ins],
            "outputs": [{"name": "IMAGE", "type": "IMAGE", "slot_index": 0, "links": list(links)} for links in outs],
            "properties": props, "widgets_values": []}


class EveryCatalogWorkflow(unittest.TestCase):
    def test_every_declared_input_reaches_a_node(self):
        for w in catalog.workflows():
            if not w.get("file"):
                continue
            ui = W.load(WF / w["file"])
            api = V.build_variant(ui)
            self.assertEqual(V.input_problems(w["id"], ui, api, list(w.get("inputs") or [])), [], w["id"])

    def test_committed_variants_are_current_and_complete(self):
        self.assertEqual(V.workflow_variant_problems(), [])

    def test_variant_is_the_submit_time_conversion_unfilled(self):
        # Node-for-node: the variant holds exactly the non-skipped, non-muted source nodes,
        # each with the class the source node declares.
        for w in catalog.workflows():
            if not w.get("file"):
                continue
            ui = W.load(WF / w["file"])
            api = V.build_variant(ui)
            source = {str(n["id"]): n["type"] for n in ui["nodes"]
                      if n.get("type") not in W.SKIP_TYPES and n.get("mode") not in (2, 4)}
            self.assertEqual({nid: n["class_type"] for nid, n in api.items()}, source, w["id"])
            self.assertTrue(all("_meta" not in n for n in api.values()), w["id"])


class LoaderFolders(unittest.TestCase):
    """Issue #1745: a catalog download entry must record the folder the
    loader that reads the file actually reads — dd setup saves to the
    recorded folder, and the loader looks nowhere else."""

    def test_standing_catalog_records_the_folder_each_loader_reads(self):
        self.assertEqual(V.workflow_loader_problems(), [])

    def test_a_checkpoint_recorded_as_diffusion_models_is_named(self):
        # The filed defect itself: sd3's entry as it stood sent the
        # checkpoint to diffusion_models, which CheckpointLoaderSimple
        # never reads. Both SD 3.5 workflows are named.
        rows = []
        for w in catalog.workflows():
            if w["id"] in ("sd3", "sd3-edit"):
                w = copy.deepcopy(w)
                w["models"]["download"]["sd3.5_medium.safetensors"]["folder"] = \
                    "diffusion_models"
                rows.append(w)
        problems = V.workflow_loader_problems(rows)
        self.assertEqual(len(problems), 2)
        for p in problems:
            self.assertIn("sd3.5_medium.safetensors", p)
            self.assertIn("CheckpointLoaderSimple", p)
            self.assertIn("checkpoints", p)

    def test_a_file_with_no_download_entry_is_not_judged(self):
        rows = []
        for w in catalog.workflows():
            if w["id"] == "sd3":
                w = copy.deepcopy(w)
                del w["models"]["download"]["sd3.5_medium.safetensors"]
                rows.append(w)
        self.assertEqual(V.workflow_loader_problems(rows), [])


class Determinism(unittest.TestCase):
    def test_generate_twice_identical_bytes(self):
        ui = W.load(WF / "still/qwen-int8.json")
        self.assertEqual(V.variant_text(ui), V.variant_text(ui))
        self.assertEqual(V.variant_text(ui).encode(), V.variant_text(ui).encode())

    def test_write_twice_identical_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "still").mkdir()
            (base / "still/qwen-int8.json").write_bytes((WF / "still/qwen-int8.json").read_bytes())
            rows = [{"id": "qwen-int8", "file": "still/qwen-int8.json", "inputs": []}]
            V.write_variants(rows, base)
            first = (base / "api/qwen-int8.json").read_bytes()
            V.write_variants(rows, base)
            self.assertEqual((base / "api/qwen-int8.json").read_bytes(), first)
            self.assertEqual(first.decode(), V.variant_text(W.load(WF / "still/qwen-int8.json")))

    def test_one_unloadable_file_keeps_going_and_keeps_the_old_variant(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "still").mkdir()
            (base / "still/qwen-int8.json").write_bytes((WF / "still/qwen-int8.json").read_bytes())
            (base / "still/broken.json").write_text("{not json", encoding="utf-8")
            api = base / "api"
            api.mkdir()
            (api / "orphan.json").write_text("{}\n", encoding="utf-8")
            (api / "broken.json").write_text('{"kept": true}\n', encoding="utf-8")
            rows = [
                {"id": "qwen-int8", "file": "still/qwen-int8.json", "inputs": []},
                {"id": "broken", "file": "still/broken.json", "inputs": []},
            ]
            with self.assertRaises(ValueError) as caught:
                V.write_variants(rows, base)
            self.assertIn("workflow broken:", str(caught.exception))
            self.assertTrue((api / "qwen-int8.json").is_file())
            self.assertFalse((api / "orphan.json").exists())
            self.assertEqual((api / "broken.json").read_text(encoding="utf-8"), '{"kept": true}\n')

    def test_main_prints_the_load_problem_and_exits_nonzero(self):
        from io import StringIO
        from unittest.mock import patch
        buf = StringIO()
        with patch.object(V, "write_variants", side_effect=ValueError("workflow broken: nope")):
            with patch("sys.stderr", buf):
                code = V.main([])
        self.assertEqual(code, 1)
        self.assertIn("workflow broken: nope", buf.getvalue())


class RepresentativeWorkflows(unittest.TestCase):
    def test_inputs_land_on_the_right_nodes_and_fields(self):
        # qwen-int8: prompt on the text encode, seed on the sampler, save prefix on the save node.
        ui = W.load(WF / "still/qwen-int8.json")
        api = V.build_variant(ui)
        self.assertIn("prompt", W.by_title(W.to_api(ui, {}, keep_unfilled_pictures=True), "DD:prompt")[1]["inputs"])
        sampler = W.by_class(api, "KSampler")[0][1]
        self.assertIn("seed", sampler["inputs"])
        save = W.by_class(api, "SaveImage")[0][1]
        self.assertIn("filename_prefix", save["inputs"])

    def test_tile_scale_is_wired_between_decode_and_save(self):
        # The guard's first catch: DD:width/DD:height reach Scale, and SaveImage must read Scale,
        # not the decode directly (the saved file pointed SaveImage at the decode link).
        ui = W.load(WF / "tile/tile-seamless.json")
        api = V.build_variant(ui)
        scale_id, scale = next((nid, n) for nid, n in api.items() if n["class_type"] == "ImageScale")
        self.assertIn("width", scale["inputs"])
        self.assertIn("height", scale["inputs"])
        save = W.by_class(api, "SaveImage")[0][1]
        self.assertEqual(save["inputs"]["images"], [scale_id, 0])

    def test_zimage_edit_picture_feeds_both_qwen_encoders_and_the_latent(self):
        # Issue #870's protection, in the form issue #2763's adoption gives
        # it: the edit's picture must reach the model as picture. On the
        # adopted Qwen graph the scaled picture feeds both
        # TextEncodeQwenImageEditPlus encoders (image1, with the vae from
        # the VAE loader) and the VAEEncode whose latent the sampler
        # samples — the picture is the conditioning and the latent both,
        # so a wiring that dropped it would fail here the way the Omni
        # graph's ControlNet-only path failed #870's read.
        ui = W.load(WF / "edit/zimage-turbo-edit.json")
        api = V.build_variant(ui)
        load_id = W.by_class(api, "LoadImage")[0][0]
        vae_id = W.by_class(api, "VAELoader")[0][0]
        scale_id, scale = W.by_class(api, "FluxKontextImageScale")[0]
        self.assertEqual(scale["inputs"]["image"], [load_id, 0])
        encoders = W.by_class(api, "TextEncodeQwenImageEditPlus")
        self.assertEqual(len(encoders), 2)
        for _nid, node in encoders:
            self.assertEqual(node["inputs"]["image1"], [scale_id, 0])
            self.assertEqual(node["inputs"]["vae"], [vae_id, 0])
        encode_id, encode = W.by_class(api, "VAEEncode")[0]
        self.assertEqual(encode["inputs"]["pixels"], [scale_id, 0])
        sampler = W.by_class(api, "KSampler")[0][1]
        self.assertEqual(sampler["inputs"]["latent_image"], [encode_id, 0])
        classes = {n["class_type"] for n in api.values()}
        self.assertNotIn("QwenImageDiffsynthControlnet", classes)
        self.assertNotIn("ModelPatchLoader", classes)

    def test_audio_seconds_and_mesh_inputs_land(self):
        ui = W.load(WF / "audio/stable-audio-3.json")
        api = V.build_variant(ui)
        self.assertTrue(any("seconds" in n["inputs"] or "seconds_total" in n["inputs"]
                            for n in api.values()))
        ui = W.load(WF / "refine/direct3d-v3-1536.json")
        api = V.build_variant(ui)
        refine = next(n for n in api.values() if n["class_type"] == "Direct3DV3Refine")
        for field in ("seed", "steps"):  # DD:seed / DD:steps via dd_inputs on the refine node
            self.assertIn(field, refine["inputs"])
        save = W.by_class(api, "SaveGLB")[0][1]
        self.assertIn("filename_prefix", save["inputs"])  # DD:save lands on SaveGLB


class Negative(unittest.TestCase):
    def test_a_declared_input_no_node_takes_fails_naming_workflow_and_input(self):
        ui = _ui([_node(1, "SaveImage", "DD:save", ["filename_prefix"])], [])
        ui["nodes"][0]["widgets_values"] = ["dd/x"]
        api = V.build_variant(ui)
        problems = V.input_problems("synthetic", ui, api, ["DD:save", "DD:prompt"])
        self.assertEqual(len(problems), 1)
        self.assertIn("synthetic", problems[0])
        self.assertIn("DD:prompt", problems[0])
        self.assertIn("does not reach a node", problems[0])

    def test_a_dangling_dd_node_fails_naming_workflow_and_input(self):
        # DD:prompt's node makes a picture nothing reads and it is not an output node: dangling.
        ui = _ui([
            _node(1, "WorkFoo", "DD:prompt", ["text"], outs=([9],)),
            _node(2, "SaveImage", "DD:save", ["filename_prefix"],
                  ins=(("images", None),)),
        ], [])
        # WorkFoo's widget needs a value row to resolve against.
        ui["nodes"][0]["widgets_values"] = [""]
        ui["nodes"][1]["widgets_values"] = ["dd/x"]
        api = V.build_variant(ui)
        problems = V.input_problems("synthetic", ui, api, ["DD:prompt", "DD:save"])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("synthetic", problems[0])
        self.assertIn("DD:prompt", problems[0])
        self.assertIn("dangling", problems[0])

    def test_a_dropped_picture_input_fails(self):
        # Without keep_unfilled_pictures the picture node drops out of the graph entirely:
        # that conversion is exactly what the guard must not certify.
        ui = _ui([
            _node(1, "LoadImage", "DD:image", ["image"], outs=([1],)),
            _node(2, "SaveImage", "DD:save", ["filename_prefix"], ins=(("images", 1),)),
        ], [[1, 1, 0, 2, 0, "IMAGE"]])
        ui["nodes"][0]["widgets_values"] = ["dd-input.png"]
        ui["nodes"][1]["widgets_values"] = ["dd/x"]
        dropped = W.strip_meta(W.to_api(ui, {}))  # the default conversion drops unfilled pictures
        problems = V.input_problems("synthetic", ui, dropped, ["DD:image", "DD:save"])
        self.assertTrue(any("DD:image" in p and "dropped" in p for p in problems), problems)
        kept = V.build_variant(ui)
        self.assertEqual(V.input_problems("synthetic", ui, kept, ["DD:image", "DD:save"]), [])


if __name__ == "__main__":
    unittest.main()
