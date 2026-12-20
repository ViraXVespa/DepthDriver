"""The subject LoRA slot (issue #1013, piece C): registration of a
training run's output onto its subject, and the subject tier in
composition.

The trainer itself is piece B's and is stubbed throughout — what
stands proven here is this piece's own half: a run folder's trained
file installed into ComfyUI's models/loras under its recorded name,
the registration written onto the subject record with its provenance
as content-relative citations, and the refusals that name what is
missing before anything is written. The live generation the
denomination names rides the GPU acceptance leg recorded on the issue.
"""
import json
import tempfile
import unittest
from pathlib import Path

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data.lora import register_lora
from tests.helpers import GameCase


def run_folder(game, *, subject=("hero", "hero"), output="hero-lora",
               trigger="hero", stamp="stamp1", trained=True) -> Path:
    """A run folder as piece B writes it, in miniature, standing in the
    game's content beside its dataset: the dataset folder with its
    manifest, and the run folder holding the run record and (unless
    `trained` is False) the output the job would have landed."""
    datasets = game.content / "datasets"
    folder = datasets / "hero"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(
        {"schema": "dd.dataset/1", "dataset": "hero", "trigger": trigger}),
        encoding="utf-8")
    runs = datasets / "hero.runs" / stamp
    runs.mkdir(parents=True, exist_ok=True)
    record = {"schema": "dd.train-run/1", "status": "submitted",
              "subject": ({"type": subject[0], "id": subject[1]} if subject else None),
              "output_name": output,
              "dataset": {"folder": str(folder), "name": "hero",
                          "trigger": trigger, "pictures": 3}}
    (runs / "run.json").write_text(json.dumps(record), encoding="utf-8")
    if trained:
        (runs / f"{output}.safetensors").write_bytes(b"trained-lora-bytes")
    return runs


class Registration(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.tmp = tempfile.TemporaryDirectory()
        self.host = {"comfy": {"root": str(Path(self.tmp.name) / "comfy")}}

    def tearDown(self):
        self.tmp.cleanup()
        super().tearDown()

    def test_round_trip_installs_and_writes_the_entry(self):
        runs = run_folder(self.game)
        report = register_lora(self.store, "hero", "hero", runs, host=self.host)
        installed = Path(self.tmp.name) / "comfy" / "models" / "loras" / "hero-lora.safetensors"
        self.assertEqual(report["installed"], str(installed))
        self.assertEqual(installed.read_bytes(), b"trained-lora-bytes")
        entry = {"name": "hero-lora.safetensors", "strength": 1.0, "trigger": "hero",
                 "dataset": "datasets/hero/manifest.json", "run": "datasets/hero.runs/stamp1"}
        self.assertEqual(report["entry"], entry)
        self.assertEqual(self.store.load("hero")["lora"], entry)

    def test_reregistration_replaces_the_file_and_the_entry(self):
        runs = run_folder(self.game)
        register_lora(self.store, "hero", "hero", runs, host=self.host)
        (runs / "hero-lora.safetensors").write_bytes(b"newer-bytes")
        report = register_lora(self.store, "hero", "hero", runs,
                               strength=0.6, host=self.host)
        self.assertEqual(Path(report["installed"]).read_bytes(), b"newer-bytes")
        self.assertEqual(self.store.load("hero")["lora"]["strength"], 0.6)

    def test_a_run_that_has_produced_nothing_refuses(self):
        runs = run_folder(self.game, trained=False)
        with self.assertRaisesRegex(ValueError, "has produced no hero-lora.safetensors"):
            register_lora(self.store, "hero", "hero", runs, host=self.host)
        self.assertNotIn("lora", self.store.load("hero"))

    def test_another_subjects_run_refuses(self):
        runs = run_folder(self.game, subject=("coin", "gold"), output="gold-lora")
        with self.assertRaisesRegex(ValueError, "register it onto its own subject"):
            register_lora(self.store, "hero", "hero", runs, host=self.host)

    def test_a_folder_that_is_no_run_refuses(self):
        with self.assertRaisesRegex(ValueError, "holds no run.json"):
            register_lora(self.store, "hero", "hero", self.root, host=self.host)

    def test_a_host_naming_no_comfy_refuses(self):
        runs = run_folder(self.game)
        with self.assertRaisesRegex(ValueError, "names no ComfyUI models folder"):
            register_lora(self.store, "hero", "hero", runs, host={"comfy": {}})

    def test_a_run_outside_the_content_refuses_its_citation(self):
        outside = Path(self.tmp.name) / "runs-outside"
        outside.mkdir()
        (outside / "run.json").write_text(json.dumps(
            {"schema": "dd.train-run/1", "subject": {"type": "hero", "id": "hero"},
             "output_name": "hero-lora",
             "dataset": {"folder": str(self.game.content / "datasets" / "hero"),
                         "trigger": "hero"}}), encoding="utf-8")
        (outside / "hero-lora.safetensors").write_bytes(b"x")
        (self.game.content / "datasets" / "hero").mkdir(parents=True, exist_ok=True)
        (self.game.content / "datasets" / "hero" / "manifest.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "content-relative citations"):
            register_lora(self.store, "hero", "hero", outside, host=self.host)

    def test_a_bad_strength_refuses_before_any_write(self):
        runs = run_folder(self.game)
        with self.assertRaisesRegex(ValueError, "strength from 0 to 1"):
            register_lora(self.store, "hero", "hero", runs, strength=1.5, host=self.host)
        self.assertNotIn("lora", self.store.load("hero"))


if __name__ == "__main__":
    unittest.main()
