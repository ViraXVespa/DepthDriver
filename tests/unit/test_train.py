"""The training runner (issue #1013, piece B): a prepared run's record,
routing and job script, and the submission that carries it.

The trainer itself is stubbed throughout — the GPU run is recorded
separately on the issue — so what stands proven here is the runner's own
half: the run folder it writes beside a dataset, the record that makes
the run reproducible, and the refusals that name what is missing before
anything is written or submitted.
"""
import json
import struct
import tempfile
import tomllib
import unittest
from pathlib import Path

from depthdriver.data.dataset import KOHYA_CONFIG, kohya_config_text
from depthdriver.data.train import musubi_dataset_config_text, prepare_run


def dataset_folder(root: Path, *, kohya: bool = True, pictures: int = 3) -> Path:
    """A dataset folder as piece A writes it, in miniature: a manifest
    carrying the kohya record and the config standing beside it."""
    folder = root / "hero"
    folder.mkdir(parents=True)
    doc = {"schema": "dd.dataset/1", "dataset": "hero", "game": "minigame",
           "source": "refs", "trigger": "hero", "resolution": 1024,
           "entries": [{"file": f"p{i}.png"} for i in range(pictures)],
           "excluded": [], "quiet": []}
    if kohya:
        doc["kohya"] = {"file": KOHYA_CONFIG, "repeats": 100,
                        "instances": 100 * pictures, "resolution": 1024,
                        "trigger": "hero"}
        (folder / KOHYA_CONFIG).write_text("[general]\n", encoding="utf-8")
    (folder / "manifest.json").write_text(json.dumps(doc), encoding="utf-8")
    return folder


class PreparedRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = dataset_folder(self.root)
        self.host = {"train": {"sd_scripts": "trainers/sd-scripts", "sdxl_base": "models/sdxl.safetensors",
                               "musubi": "trainers/musubi", "flux2_dit": "models/dit.safetensors",
                               "flux2_vae": "models/ae.safetensors",
                               "flux2_text_encoder": "models/qwen3"}}

    def tearDown(self):
        self.tmp.cleanup()

    def _prepare(self, **kw):
        kw.setdefault("arch", "sdxl")
        kw.setdefault("submit", False)
        kw.setdefault("host", self.host)
        kw.setdefault("stamp", "stamp1")
        return prepare_run(dataset=self.folder, **kw)

    def test_run_folder_and_record(self):
        run_folder, record = self._prepare()
        self.assertEqual(run_folder, self.root / "hero.runs" / "stamp1")
        for name in ("run.json", "args.json", "train.ps1", KOHYA_CONFIG):
            self.assertTrue((run_folder / name).is_file(), name)
        self.assertEqual(record["status"], "prepared")
        self.assertIsNone(record["job"])
        self.assertEqual(record["architecture"], "sdxl")
        self.assertEqual(record["trainer"]["repo"], "sd-scripts")
        self.assertEqual(record["entry"], "sdxl_train_network.py")
        self.assertEqual(record["output_name"], "hero-lora")
        self.assertEqual(record["training"]["network_dim"], 32)
        self.assertEqual(record["training"]["network_alpha"], 16)
        self.assertEqual(record["training"]["epochs"], 10)
        self.assertEqual(record["dataset"]["pictures"], 3)
        self.assertEqual(record["dataset"]["trigger"], "hero")
        self.assertEqual(record["dataset"]["repeats"], 100)
        on_disk = json.loads((run_folder / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk, record)
        (step,) = json.loads((run_folder / "args.json").read_text(encoding="utf-8"))["steps"]
        self.assertEqual(step["script"], "sdxl_train_network.py")
        self.assertIn("--network_module", step["args"])
        self.assertIn("networks.lora", step["args"])
        self.assertIn("models/sdxl.safetensors", step["args"])
        script = (run_folder / "train.ps1").read_text(encoding="utf-8")
        self.assertIn("sdxl_train_network.py", script)
        self.assertIn("train.log", script)
        self.assertIn("hero-lora", script)
        # The checkout path stands as a quoted string in the assignment —
        # bare, it is not a string to PowerShell at all.
        self.assertIn("$trainer = 'trainers/sd-scripts'", script)

    def test_overrides_stand_in_the_record(self):
        _folder, record = self._prepare(network_dim=8, epochs=3, seed=7)
        self.assertEqual(record["training"]["network_dim"], 8)
        self.assertEqual(record["training"]["epochs"], 3)
        self.assertEqual(record["training"]["seed"], 7)

    def test_submission_records_the_job(self):
        calls = []

        def stub(script, title):
            calls.append((script, title))
            return "20261218-000000-train-hero-lora-abcd"

        run_folder, record = self._prepare(submit=True, submitter=stub)
        self.assertEqual(record["status"], "submitted")
        self.assertEqual(record["job"], "20261218-000000-train-hero-lora-abcd")
        (script, title), = calls
        self.assertEqual(script, run_folder / "train.ps1")
        self.assertIn("hero-lora", title)
        on_disk = json.loads((run_folder / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["job"], record["job"])

    def test_pinned_commit_stands_in_the_script(self):
        run_folder, _record = self._prepare(trainer_commit="abc123")
        script = (run_folder / "train.ps1").read_text(encoding="utf-8")
        self.assertIn("rev-parse HEAD", script)
        self.assertIn("$expectedCommit = 'abc123'", script)
        run_folder2, _ = self._prepare(stamp="stamp2")
        script2 = (run_folder2 / "train.ps1").read_text(encoding="utf-8")
        self.assertNotIn("expectedCommit", script2)

    def test_refusals_are_plain(self):
        bare = dataset_folder(self.root / "bare", kohya=False)
        with self.assertRaisesRegex(ValueError, "carries no kohya config record"):
            prepare_run(dataset=bare, arch="sdxl", submit=False, host=self.host)
        with self.assertRaisesRegex(ValueError, "holds no manifest.json"):
            prepare_run(dataset=self.root / "nope", arch="sdxl",
                        submit=False, host=self.host)
        with self.assertRaisesRegex(ValueError, "exactly one"):
            prepare_run(dataset=self.folder, subject=("hero", "hero"),
                        arch="sdxl", submit=False, host=self.host)
        with self.assertRaisesRegex(ValueError, "names the dataset build's repeats"):
            prepare_run(dataset=self.folder, arch="sdxl", repeats=2,
                        submit=False, host=self.host)
        with self.assertRaisesRegex(ValueError, "names no route"):
            prepare_run(dataset=self.folder, arch="sd15", submit=False, host=self.host)
        with self.assertRaisesRegex(ValueError, "no path is named for it"):
            prepare_run(dataset=self.folder, arch="sdxl", submit=False, host={"train": {}})


class JobScriptUtf8Environment(unittest.TestCase):
    """The generated script's UTF-8 environment (issue #2684): the
    trainer's Python children inherit PYTHONUTF8 and PYTHONIOENCODING
    from the script's own preamble, on every route the generator
    emits — the sd-scripts routes (sdxl, flux1) and the musubi route
    (flux2-klein) share the one job_script_text, so the one preamble
    is every route's. Run 9 of the #1013 leg is the specimen: the
    trainer cleared every weight load and died inside an accelerate
    status print carrying Japanese text, on a host whose Python took
    the console code page (cp1252) as its stdout encoding — the
    print raised UnicodeEncodeError and the run died at a status
    line, not a model boundary."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = dataset_folder(self.root)
        self.host = {"train": {"sd_scripts": "trainers/sd-scripts",
                               "sdxl_base": "models/sdxl.safetensors",
                               "flux1_base": "models/flux1.safetensors",
                               "flux1_clip_l": "models/clip_l.safetensors",
                               "flux1_t5xxl": "models/t5xxl.safetensors",
                               "flux1_ae": "models/ae.safetensors",
                               "musubi": "trainers/musubi",
                               "flux2_dit": "models/dit.safetensors",
                               "flux2_vae": "models/ae.safetensors",
                               "flux2_text_encoder": "models/qwen3"}}

    def tearDown(self):
        self.tmp.cleanup()

    def _script(self, arch, stamp):
        run_folder, _record = prepare_run(dataset=self.folder, arch=arch,
                                          submit=False, host=self.host,
                                          stamp=stamp)
        return (run_folder / "train.ps1").read_text(encoding="utf-8")

    def test_every_route_carries_the_utf8_environment(self):
        for arch in ("sdxl", "flux1", "flux2-klein"):
            script = self._script(arch, f"utf8-{arch}")
            self.assertEqual(script.count("$env:PYTHONUTF8 = '1'"), 1, arch)
            self.assertEqual(
                script.count("$env:PYTHONIOENCODING = 'utf-8'"), 1, arch)

    def test_the_environment_stands_before_any_step_runs(self):
        script = self._script("flux2-klein", "utf8-order")
        # The preamble sets the environment ahead of the trainer
        # resolution and the first step's banner — a child launched
        # before the assignments would still speak the code page.
        self.assertLess(script.index("$env:PYTHONUTF8"),
                        script.index("$trainer ="))
        self.assertLess(script.index("$env:PYTHONIOENCODING"),
                        script.index("== step:"))


# musubi-tuner's accepted dataset-config keys, transcribed from the
# installed clone at the pin DD #1013's acceptance leg recorded
# (f8a1b03794a49239a3539015075f5123d6c07d66):
# src/musubi_tuner/dataset/config_utils.py, ConfigSanitizer — the
# [general] section validates against DATASET_ASCENDABLE_SCHEMA alone,
# and each [[datasets]] block against that schema merged with
# IMAGE_DATASET_DISTINCT_SCHEMA. The translation's output is judged
# against these sets (issue #2668).
MUSUBI_GENERAL_KEYS = {"caption_extension", "batch_size", "num_repeats",
                       "resolution", "enable_bucket", "bucket_no_upscale"}
MUSUBI_DATASET_KEYS = MUSUBI_GENERAL_KEYS | {
    "image_directory", "image_jsonl_file", "cache_directory",
    "control_directory", "multiple_target", "fp_latent_window_size",
    "fp_1f_clean_indices", "fp_1f_target_index", "fp_1f_no_post",
    "no_resize_control", "control_resolution"}
MUSUBI_REFUSED_KEYS = {"shuffle_caption", "keep_tokens", "min_bucket_reso",
                       "max_bucket_reso", "bucket_reso_steps", "subsets",
                       "image_dir", "class_tokens"}


class MusubiDatasetConfig(unittest.TestCase):
    """The flux2-klein run's config in musubi's dialect (issue #2668):
    the leg's own specimen shape, judged against the trainer's schema
    key sets, and the sd-scripts routes' copies untouched."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = dataset_folder(self.root)
        # The shared config as piece A writes it, in the leg's specimen
        # shape: the ikael dataset — this folder, 1024, its trigger, 6.
        self.shared = kohya_config_text(self.folder, resolution=1024,
                                        trigger="ikael", repeats=6)
        (self.folder / KOHYA_CONFIG).write_text(self.shared, encoding="utf-8")
        self.host = {"train": {"sd_scripts": "trainers/sd-scripts",
                               "sdxl_base": "models/sdxl.safetensors",
                               "flux1_base": "models/flux1.safetensors",
                               "flux1_clip_l": "models/clip_l.safetensors",
                               "flux1_t5xxl": "models/t5xxl.safetensors",
                               "flux1_ae": "models/ae.safetensors",
                               "musubi": "trainers/musubi",
                               "flux2_dit": "models/dit.safetensors",
                               "flux2_vae": "models/ae.safetensors",
                               "flux2_text_encoder": "models/qwen3"}}

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_leg_specimen_validates_against_the_schema_keys(self):
        doc = tomllib.loads(musubi_dataset_config_text(self.shared))
        self.assertLessEqual(set(doc["general"]), MUSUBI_GENERAL_KEYS)
        self.assertEqual(doc["general"], {"caption_extension": ".txt"})
        (dataset,) = doc["datasets"]
        self.assertLessEqual(set(dataset), MUSUBI_DATASET_KEYS)
        self.assertEqual(dataset["image_directory"], str(self.folder))
        self.assertEqual(dataset["num_repeats"], 6)
        self.assertEqual(dataset["resolution"], 1024)
        self.assertTrue(dataset["enable_bucket"])
        self.assertTrue(dataset["bucket_no_upscale"])
        carried = set(doc["general"]) | set(dataset)
        self.assertFalse(carried & MUSUBI_REFUSED_KEYS)

    def test_a_flux2_run_carries_the_translation(self):
        run_folder, record = prepare_run(
            dataset=self.folder, arch="flux2-klein", submit=False,
            host=self.host, stamp="stamp1")
        self.assertEqual(record["trainer"]["repo"], "musubi-tuner")
        carried = (run_folder / KOHYA_CONFIG).read_text(encoding="utf-8")
        self.assertEqual(carried, musubi_dataset_config_text(self.shared))
        self.assertNotEqual(carried, self.shared)

    def test_a_flux2_run_carries_the_cured_fp8_flags(self):
        run_folder, _record = prepare_run(
            dataset=self.folder, arch="flux2-klein", submit=False,
            host=self.host, stamp="stamp-flags")
        steps = json.loads((run_folder / "args.json").read_text(encoding="utf-8"))["steps"]
        by_name = {step["name"]: step for step in steps}
        train_args = by_name["train"]["args"]
        # The route's DiT is the publisher's plain bf16 file: the docs'
        # fp8 form is the pair — --fp8_base with --fp8_scaled, musubi's
        # own quantization of the plain weights. The scaled switch is
        # refused only against an already-fp8 checkpoint (the leg's
        # run 7, against the ComfyUI fp8 distribution then standing at
        # the pointer); run 8's diagnosis named the plain file as the
        # route's demand, and the pair stands against it (issue #1013).
        self.assertIn("--fp8_base", train_args)
        self.assertIn("--fp8_scaled", train_args)
        self.assertIn("--fp8_text_encoder", train_args)
        self.assertIn("--fp8_text_encoder",
                      by_name["cache-text-encoder-outputs"]["args"])

    def test_the_sd_scripts_runs_carry_the_config_verbatim(self):
        for arch in ("sdxl", "flux1"):
            run_folder, _record = prepare_run(
                dataset=self.folder, arch=arch, submit=False,
                host=self.host, stamp=f"stamp-{arch}")
            carried = (run_folder / KOHYA_CONFIG).read_text(encoding="utf-8")
            self.assertEqual(carried, self.shared, arch)
            doc = tomllib.loads(carried)
            self.assertEqual(doc["general"]["shuffle_caption"], True)
            self.assertEqual(doc["general"]["keep_tokens"], 1)
            self.assertIn("subsets", doc["datasets"][0])

    def test_an_unknown_key_refuses_in_plain_words(self):
        drifted = self.shared.replace('caption_extension = ".txt"',
                                      'caption_extension = ".txt"\n'
                                      'caption_dropout_rate = 0.1')
        with self.assertRaisesRegex(ValueError, "does not know"):
            musubi_dataset_config_text(drifted)


def weight_file(root: Path, name: str, tensors: dict[str, str]) -> Path:
    """A weight file in miniature: a real safetensors header naming
    one tensor per given dtype, over a body of zeroes — the header is
    all the runner's identity read opens."""
    header = {t: {"dtype": dt, "shape": [1], "data_offsets": [0, 2]}
              for t, dt in tensors.items()}
    raw = json.dumps(header).encode("utf-8")
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<Q", len(raw)) + raw + b"\0" * 16)
    return path


class WeightIdentities(unittest.TestCase):
    """The [train] pointers' read-time assertions (issue #2738): each
    resolved weight standing on the preparing machine is read from its
    own header before a run folder is written, its identity stands in
    the run record, and the flux2-klein route refuses a weight already
    standing in the fp8 form its own flags quantize the plain weight
    into. Run 11 of the #1013 leg is the specimen — a stale host-file
    stratum's fp8 DiT and fp8-mixed encoder, priced at one failed
    acceptance run."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = dataset_folder(self.root)
        models = self.root / "models"
        self.dit = weight_file(models, "dit.safetensors", {"w": "BF16"})
        self.vae = weight_file(models, "flux2-vae.safetensors", {"w": "BF16"})
        self.enc = weight_file(models, "qwen3.safetensors", {"w": "BF16"})
        self.host = {"train": {"musubi": "trainers/musubi",
                               "flux2_dit": str(self.dit),
                               "flux2_vae": str(self.vae),
                               "flux2_text_encoder": str(self.enc),
                               "sd_scripts": "trainers/sd-scripts",
                               "sdxl_base": str(self.dit)}}

    def tearDown(self):
        self.tmp.cleanup()

    def _flux2(self, **kw):
        kw.setdefault("arch", "flux2-klein")
        kw.setdefault("submit", False)
        kw.setdefault("host", self.host)
        kw.setdefault("stamp", "w1")
        return prepare_run(dataset=self.folder, **kw)

    def test_identities_stand_in_the_record(self):
        _run, record = self._flux2()
        self.assertEqual(record["weights"]["dit"]["dtypes"], ["BF16"])
        self.assertEqual(record["weights"]["dit"]["tensors"], 1)
        self.assertEqual(record["weights"]["dit"]["size"],
                         self.dit.stat().st_size)
        self.assertEqual(record["weights"]["vae"]["dtypes"], ["BF16"])
        self.assertEqual(record["weights"]["text_encoder"]["dtypes"], ["BF16"])

    def test_an_fp8_dit_refuses_at_prepare(self):
        weight_file(self.root / "models", "dit.safetensors", {"w": "F8_E4M3"})
        with self.assertRaisesRegex(ValueError, "in fp8 form"):
            self._flux2(stamp="w2")

    def test_an_fp8_mixed_encoder_refuses_at_prepare(self):
        weight_file(self.root / "models", "qwen3.safetensors",
                    {"a": "BF16", "b": "F8_E4M3"})
        with self.assertRaisesRegex(ValueError, "text_encoder.*in fp8 form"):
            self._flux2(stamp="w3")

    def test_a_header_that_does_not_read_refuses_with_its_name(self):
        self.dit.write_bytes(b"junk junk junk")
        with self.assertRaisesRegex(ValueError, "does not read as one"):
            self._flux2(stamp="w4")

    def test_a_weight_that_does_not_stand_records_unread(self):
        host = {"train": {"sd_scripts": "trainers/sd-scripts",
                          "sdxl_base": "models/elsewhere.safetensors"}}
        _run, record = prepare_run(dataset=self.folder, arch="sdxl",
                                    submit=False, host=host, stamp="w5")
        self.assertIsNone(record["weights"]["base"])

    def test_an_fp8_weight_off_the_flux2_route_stands(self):
        # The sd-scripts routes state no form of their own for the
        # base — an fp8 checkpoint there is a run's own choice, read
        # and recorded, not refused.
        base = weight_file(self.root / "models", "sdxl-fp8.safetensors",
                           {"w": "F8_E4M3"})
        host = {"train": {"sd_scripts": "trainers/sd-scripts",
                          "sdxl_base": str(base)}}
        _run, record = prepare_run(dataset=self.folder, arch="sdxl",
                                    submit=False, host=host, stamp="w6")
        self.assertEqual(record["weights"]["base"]["dtypes"], ["F8_E4M3"])


class JobScriptCapture(unittest.TestCase):
    """The generated script's capture form (issue #2673): each step
    runs in its own pipeline to train.log, under a step-scoped
    $ErrorActionPreference of 'Continue', and the pipeline runs to
    completion before the step's exit check throws. The specimen's
    loss was the old form — every step inside one piped block under
    'Stop', the throw inside it: under 'Stop' the first error-stream
    line ends a pipeline as a terminating error, so a failing
    step's traceback never flowed at all, and the throw tore down
    what had. The run's train.log held the first banner and nothing
    else, and no record anywhere held the error."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = dataset_folder(self.root)
        self.host = {"train": {"sd_scripts": "trainers/sd-scripts",
                               "sdxl_base": "models/sdxl.safetensors",
                               "musubi": "trainers/musubi",
                               "flux2_dit": "models/dit.safetensors",
                               "flux2_vae": "models/ae.safetensors",
                               "flux2_text_encoder": "models/qwen3"}}

    def tearDown(self):
        self.tmp.cleanup()

    def _script(self, arch, stamp):
        run_folder, _record = prepare_run(dataset=self.folder, arch=arch,
                                          submit=False, host=self.host,
                                          stamp=stamp)
        return (run_folder / "train.ps1").read_text(encoding="utf-8")

    def test_each_step_pipes_to_train_log_on_its_own(self):
        script = self._script("flux2-klein", "cap1")
        # The log stands named once, as a quoted string.
        self.assertIn("$trainLog = '", script)
        self.assertIn("train.log'", script)
        # Three steps: a banner pipeline and an invocation pipeline
        # each, every one appending to train.log on its own.
        self.assertEqual(
            script.count("Tee-Object -FilePath $trainLog -Append"), 6)
        # Each step's invocation runs in its own scope under
        # 'Continue', its streams merged inside that scope, the one
        # pipeline feeding Tee outside it — while the script's own
        # discipline stays 'Stop', set once at the head.
        self.assertEqual(
            script.count("& { $ErrorActionPreference = 'Continue'; & "), 3)
        self.assertEqual(
            script.count("2>&1 } | ForEach-Object { \"$_\" } "
                         "| Tee-Object -FilePath $trainLog -Append"), 3)
        self.assertEqual(script.count("$ErrorActionPreference = 'Stop'"), 1)
        # The old form's signature is gone: no single closing brace
        # feeding one Tee the whole block's output at a literal path.
        self.assertNotIn("} 2>&1 | Tee-Object -FilePath train.log", script)

    def test_a_single_step_route_pipes_twice(self):
        script = self._script("sdxl", "cap2")
        self.assertEqual(
            script.count("Tee-Object -FilePath $trainLog -Append"), 2)

    def test_the_throw_stands_after_its_steps_pipeline(self):
        script = self._script("flux2-klein", "cap3")
        lines = script.splitlines()
        for name in ("cache-latents", "cache-text-encoder-outputs", "train"):
            throw_at = next(i for i, line in enumerate(lines)
                            if f"the {name} step failed" in line)
            # The exit check is its own statement — it carries no
            # pipeline of its own and stands downstream of the
            # step's completed pipeline, never inside one.
            self.assertNotIn("|", lines[throw_at])
            pipe_at = max(i for i, line in enumerate(lines[:throw_at])
                          if "Tee-Object -FilePath $trainLog -Append" in line)
            self.assertLess(pipe_at, throw_at)


if __name__ == "__main__":
    unittest.main()
