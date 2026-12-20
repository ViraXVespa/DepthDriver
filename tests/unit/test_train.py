"""The training runner (issue #1013, piece B): a prepared run's record,
routing and job script, and the submission that carries it.

The trainer itself is stubbed throughout — the GPU run is recorded
separately on the issue — so what stands proven here is the runner's own
half: the run folder it writes beside a dataset, the record that makes
the run reproducible, and the refusals that name what is missing before
anything is written or submitted.
"""
import json
import tempfile
import unittest
from pathlib import Path

from depthdriver.data.dataset import KOHYA_CONFIG
from depthdriver.data.train import prepare_run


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


if __name__ == "__main__":
    unittest.main()
