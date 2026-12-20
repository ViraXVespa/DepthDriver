"""The subject LoRA slot (issue #1013, piece C): registration of a
training run's output onto its subject, and the subject tier in
composition.

The trainer itself is piece B's and is stubbed throughout — what
stands proven here is this piece's own half: a run folder's trained
file installed into ComfyUI's models/loras under its recorded name,
the registration written onto the subject record with its provenance
as content-relative citations, the refusals that name what is missing
before anything is written, and the composed LoRA list the subject's
entry heads — the only position a workflow that takes DD:lora ever
sees. The live generation the denomination names rides the GPU
acceptance leg recorded on the issue.
"""
import io
import json
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout
from pathlib import Path

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data.lora import (head_subject_lora, loras_dir, register_lora,
                                   subject_entry)
from depthdriver.drivers import run as R
from depthdriver.style.compose import compose
from tests.helpers import GameCase, LoadedGameCase


def run_cli(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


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

    def test_the_models_folder_the_host_names_wins(self):
        runs = run_folder(self.game)
        models = Path(self.tmp.name) / "elsewhere-models"
        report = register_lora(self.store, "hero", "hero", runs,
                               host={"comfy": {"models": str(models)}})
        self.assertEqual(report["installed"], str(models / "loras" / "hero-lora.safetensors"))
        self.assertEqual(loras_dir({"comfy": {"root": "/x"}}), Path("/x/models/loras"))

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


class Composition(LoadedGameCase):
    ENTRY = {"name": "hero-lora.safetensors", "strength": 0.9, "trigger": "hero",
             "dataset": "datasets/hero/manifest.json", "run": "datasets/hero.runs/stamp1"}

    def test_the_subject_entry_heads_the_composed_list(self):
        composed = self.game.style_for("hero")["loras"]
        loras = head_subject_lora(composed, self.ENTRY)
        self.assertEqual(loras[0], {"name": "hero-lora.safetensors", "strength": 0.9})
        self.assertEqual(loras[1:], composed)

    def test_no_subject_entry_leaves_the_list_exactly_as_composed(self):
        composed = self.game.style_for("hero")["loras"]
        self.assertEqual(composed,
                         [{"name": "tiny-test-style.safetensors", "strength": 0.7}])
        self.assertEqual(head_subject_lora(composed, None), composed)

    def test_the_subject_entry_wins_a_repeated_name(self):
        entry = dict(self.ENTRY, name="tiny-test-style.safetensors", strength=0.5)
        loras = head_subject_lora(self.game.style_for("hero")["loras"], entry)
        self.assertEqual(loras, [{"name": "tiny-test-style.safetensors", "strength": 0.5}])

    def test_compose_reads_the_lock_alone(self):
        """Composition carries no subject tier (issue #2601): the run
        path heads the composed list itself (`_subject_tier`, proven
        by PlanUsesTheSubjectsLora below), so compose's list is the
        lock's tiers alone — the list the heading is applied to."""
        composed = compose(self.game, "coin", "art")
        self.assertEqual(composed["loras"], self.game.style_for("coin")["loras"])

    def test_subject_entry_reads_the_records_entry(self):
        self.assertEqual(subject_entry({"lora": self.ENTRY}), self.ENTRY)
        self.assertIsNone(subject_entry({"facets": {}}))
        self.assertIsNone(subject_entry({"lora": "not-an-entry"}))
        self.assertIsNone(subject_entry(None))


class PlanUsesTheSubjectsLora(LoadedGameCase):
    def setUp(self):
        super().setUp()
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("coin", "Gold", "gold")

    def test_a_registered_subjects_run_sends_its_own_lora(self):
        doc = self.store.load("gold")
        doc["lora"] = {"name": "gold-lora.safetensors", "strength": 0.8,
                       "trigger": "gold", "dataset": "datasets/gold/manifest.json",
                       "run": "datasets/gold.runs/stamp1"}
        self.store.save(doc)
        p = R.plan(self.game, "edit", type_id="coin", step="art",
                   images=[Path("a.png")], seed=1, workflow="krea2-turbo-edit",
                   subject="gold", store=self.store)
        self.assertEqual(p.used["lora"], "gold-lora.safetensors")
        self.assertEqual(p.used["lora_strength"], 0.8)
        self.assertEqual(p.composed["loras"][0],
                         {"name": "gold-lora.safetensors", "strength": 0.8})

    def test_a_subject_with_none_sends_the_locks_first(self):
        p = R.plan(self.game, "edit", type_id="coin", step="art",
                   images=[Path("a.png")], seed=1, workflow="krea2-turbo-edit",
                   subject="gold", store=self.store)
        self.assertEqual(p.used["lora"], "tiny-test-style.safetensors")


class Cli(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()
        super().tearDown()

    def test_register_lora_command(self):
        runs = run_folder(self.game)
        comfy = Path(self.tmp.name) / "comfy"
        host_file = Path(self.tmp.name) / "host.toml"
        host_file.write_text(f'[comfy]\nroot = "{comfy.as_posix()}"\n', encoding="utf-8")
        with unittest.mock.patch.dict("os.environ", {"DD_HOST_FILE": str(host_file)}):
            code, out = run_cli("data", "register-lora", "hero/hero", "--run", str(runs),
                                "--game", str(self.root), "--json")
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertEqual(report["entry"]["name"], "hero-lora.safetensors")
        installed = comfy / "models" / "loras" / "hero-lora.safetensors"
        self.assertEqual(report["installed"], str(installed))
        self.assertEqual(installed.read_bytes(), b"trained-lora-bytes")
        self.assertEqual(self.store.load("hero")["lora"], report["entry"])

    def test_register_lora_refusal_is_plain(self):
        code, out = run_cli("data", "register-lora", "hero/hero", "--run", str(self.root),
                            "--game", str(self.root))
        self.assertEqual(code, 1, out)
        self.assertIn("holds no run.json", out)


if __name__ == "__main__":
    unittest.main()
