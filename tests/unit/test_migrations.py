"""The migration registry (#1948): the version ladder, the refusals,
and the all-or-nothing run.

The registry ships empty (pre-release renames remove old names
outright, per the 2026-12-13 ruling), so these tests register fixture
steps — a type rename chain, a marks step, a config key rename — and
patch the current versions the shipped schemas pin, to stand where a
post-release rename's landing change will stand: the schema const
bumped and the step registered in the same change.
"""
from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from depthdriver import yamlio
from depthdriver.cli.main import build_parser
from depthdriver.config.load import load_game
from depthdriver.core import migrations
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from tests.helpers import MINIGAME, cleanup, fresh_game, template_game


def _type_1_to_2(doc: dict) -> dict:
    # A rename step is a no-op on a document that never used the old
    # key — the same tolerance rename_config_key keeps.
    if "note" in doc:
        doc["summary"] = doc.pop("note")
    return doc


def _type_2_to_3(doc: dict) -> dict:
    if "summary" in doc:
        doc["blurb"] = doc.pop("summary")
    return doc


def _lists_1_to_2(doc: dict) -> dict:
    doc["renamed"] = True
    return doc


def _status_1_to_2(doc: dict) -> dict:
    doc.setdefault("kinds", {})["upgraded"] = {"state": "working"}
    return doc


class RegistryCase(unittest.TestCase):
    def setUp(self) -> None:
        self._steps = dict(migrations._STEPS)
        migrations._STEPS.clear()
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        migrations._STEPS.clear()
        migrations._STEPS.update(self._steps)

    def current(self, **overrides: int):
        real = migrations.current_version
        return mock.patch.object(migrations, "current_version",
                                 lambda kind: overrides.get(kind, real(kind)))

    def game(self, root: Path):
        return load_game(root)

    def old_type_game(self) -> Path:
        """A plain minigame: every type document is at dd.type/1, the
        shape the fixture rename chain carries forward."""
        root = fresh_game(MINIGAME)
        self.addCleanup(cleanup, root)
        return root


class TestLadder(RegistryCase):
    def test_shipped_state_has_nothing_pending(self):
        root = fresh_game(MINIGAME)
        self.addCleanup(cleanup, root)
        game = self.game(root)
        store = Store(game, Layout.real(game))
        pending, refusals, warnings = migrations.pending_upgrades(game, store)
        self.assertEqual((pending, refusals, warnings), ([], [], []))

    def test_dry_run_lists_the_chain_and_writes_nothing(self):
        root = self.old_type_game()
        path = root / "depthdriver" / "types" / "coin.yaml"
        before = path.read_bytes()
        migrations.register_step("type", 1, "rename the note key to summary", _type_1_to_2)
        migrations.register_step("type", 2, "rename the summary key to blurb", _type_2_to_3)
        with self.current(type=3):
            report = migrations.apply_upgrades(self.game(root), dry_run=True)
        self.assertEqual(report.refused, [])
        self.assertEqual(report.applied, [])
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((root / "migration-backups").exists())
        lines = [ln for ln in report.lines if "coin.yaml" in ln]
        self.assertEqual(len(lines), 1)
        self.assertIn("dd.type/1 → dd.type/3", lines[0])
        self.assertIn("dd.type/1 → dd.type/2: rename the note key to summary", lines[0])
        self.assertIn("dd.type/2 → dd.type/3: rename the summary key to blurb", lines[0])

    def test_apply_upgrades_backs_up_and_stamps(self):
        root = self.old_type_game()
        path = root / "depthdriver" / "types" / "coin.yaml"
        before = path.read_bytes()
        migrations.register_step("type", 1, "rename the note key to summary", _type_1_to_2)
        migrations.register_step("type", 2, "rename the summary key to blurb", _type_2_to_3)
        with self.current(type=3):
            report = migrations.apply_upgrades(self.game(root))
        self.assertEqual(report.refused, [])
        # Every type document in the game is at dd.type/1, so the run
        # carries all four; the tolerant steps change only coin's body.
        self.assertEqual(sorted(report.applied),
                         [f"depthdriver/types/{t}.yaml"
                          for t in ("coin", "hero", "lore", "slime")])
        doc = yamlio.load(path)
        self.assertEqual(doc["schema"], "dd.type/3")
        self.assertEqual(doc["blurb"], "Art and value")
        self.assertNotIn("note", doc)
        self.assertNotIn("summary", doc)
        backups = list((root / "migration-backups").glob("*/depthdriver/types/coin.yaml"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), before)
        # A second run finds nothing waiting.
        with self.current(type=3):
            again = migrations.apply_upgrades(self.game(root))
        self.assertEqual(again.applied, [])

    def test_skip_ahead_document_takes_only_the_remaining_steps(self):
        root = self.old_type_game()
        path = root / "depthdriver" / "types" / "coin.yaml"
        text = path.read_text(encoding="utf-8").replace("dd.type/1", "dd.type/2")
        # The v2 shape: the first rename has already happened by hand.
        path.write_text(text.replace("note: Art and value", "summary: Art and value"),
                        encoding="utf-8")
        migrations.register_step("type", 1, "rename the note key to summary", _type_1_to_2)
        migrations.register_step("type", 2, "rename the summary key to blurb", _type_2_to_3)
        with self.current(type=3):
            report = migrations.apply_upgrades(self.game(root))
        self.assertEqual(report.refused, [])
        doc = yamlio.load(path)
        self.assertEqual(doc["schema"], "dd.type/3")
        self.assertEqual(doc["blurb"], "Art and value")


class TestRefusals(RegistryCase):
    def test_too_new_document_refuses_the_whole_run(self):
        root = self.old_type_game()
        coin = root / "depthdriver" / "types" / "coin.yaml"
        hero = root / "depthdriver" / "types" / "hero.yaml"
        hero.write_text(hero.read_text(encoding="utf-8").replace("dd.type/1", "dd.type/99"),
                        encoding="utf-8")
        before = {p: p.read_bytes() for p in (coin, hero)}
        migrations.register_step("type", 1, "rename the note key to summary", _type_1_to_2)
        with self.current(type=2):
            report = migrations.apply_upgrades(self.game(root))
        self.assertTrue(report.refused)
        self.assertIn("newer than this DepthDriver knows", report.refused[0])
        self.assertIn("dd.type/99", report.refused[0])
        self.assertEqual(report.applied, [])
        for p, b in before.items():
            self.assertEqual(p.read_bytes(), b)
        self.assertFalse((root / "migration-backups").exists())

    def test_missing_link_refuses_and_names_the_gap(self):
        root = self.old_type_game()
        migrations.register_step("type", 1, "rename the note key to summary", _type_1_to_2)
        with self.current(type=3):
            report = migrations.apply_upgrades(self.game(root))
        self.assertTrue(report.refused)
        self.assertIn("no upgrade path", report.refused[0])
        self.assertIn("dd.type/2", report.refused[0])

    def test_a_stopped_step_leaves_every_document_untouched(self):
        root = self.old_type_game()
        coin = root / "depthdriver" / "types" / "coin.yaml"
        lists = root / "depthdriver" / "lists.yaml"

        def boom(doc: dict) -> dict:
            raise ValueError("the summary shape is not recognised")

        migrations.register_step("type", 1, "rename the note key to summary", _type_1_to_2)
        migrations.register_step("type", 2, "rename the summary key to blurb", boom)
        migrations.register_step("lists", 1, "mark the lists renamed", _lists_1_to_2)
        before = {p: p.read_bytes() for p in (coin, lists)}
        with self.current(type=3, lists=2):
            report = migrations.apply_upgrades(self.game(root))
        self.assertTrue(report.refused)
        self.assertIn("the upgrade stopped at dd.type/2 → dd.type/3", report.refused[0])
        self.assertIn("rename the summary key to blurb", report.refused[0])
        for p, b in before.items():
            self.assertEqual(p.read_bytes(), b)
        self.assertFalse((root / "migration-backups").exists())

    def test_duplicate_registration_raises(self):
        migrations.register_step("type", 1, "one", _type_1_to_2)
        with self.assertRaises(ValueError):
            migrations.register_step("type", 1, "two", _type_1_to_2)


class TestStatusBothBackends(RegistryCase):
    def test_marks_document_upgrades_on_both_backends(self):
        migrations.register_step("status", 1, "add the upgraded kind mark",
                                 _status_1_to_2)
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                root = template_game(f"Mig{backend}", backend=backend)
                self.addCleanup(cleanup, root)
                game = self.game(root)
                store = Store(game, Layout.real(game))
                store.save_marks({"schema": "dd.status/1", "workflows": {}, "actions": {},
                                  "steps": {}, "kinds": {}, "instances": {}})
                with self.current(status=2):
                    report = migrations.apply_upgrades(game, store)
                self.assertEqual(report.refused, [])
                self.assertIn("the marks document", report.applied)
                marks = store.load_marks()
                self.assertEqual(marks["schema"], "dd.status/2")
                self.assertEqual(marks["kinds"]["upgraded"], {"state": "working"})
                backups = list((root / "migration-backups").glob("*/store/status.json"))
                self.assertEqual(len(backups), 1)

    def test_enumeration_never_moves_legacy_marks_in(self):
        # A sqlite store whose marks still live in the pre-unification
        # status.json beside the store: reading through the registry —
        # pending or dry-run — must change nothing. Store.load_marks
        # performs that move as a side effect; the registry reads the
        # backend instead, so the mover still owns (and reports) it.
        import json

        root = template_game("MigLegacy", backend="sqlite")
        self.addCleanup(cleanup, root)
        game = self.game(root)
        store = Store(game, Layout.real(game))
        legacy_doc = {"schema": "dd.status/1",
                      "workflows": {"qwen": {"state": "working"}},
                      "actions": {}, "steps": {}, "kinds": {}, "instances": {}}
        legacy = root / "depthdriver" / "status.json"
        legacy.write_text(json.dumps(legacy_doc), encoding="utf-8")
        self.assertIsNone(store.backend.read_marks())
        pending, refused, _warnings = migrations.pending_upgrades(game, store)
        self.assertEqual(refused, [])
        self.assertNotIn("the marks document", [p.label for p in pending])
        report = migrations.apply_upgrades(game, store, dry_run=True)
        self.assertEqual(report.refused, [])
        self.assertIsNone(store.backend.read_marks(),
                          "the enumeration moved the legacy marks in")
        self.assertEqual(json.loads(legacy.read_text(encoding="utf-8")), legacy_doc)
        moved = store.migrate_marks()
        self.assertTrue(moved, "the mover no longer owns the move")
        self.assertIsNotNone(store.backend.read_marks())


class TestConfigStep(RegistryCase):
    def test_config_rename_is_surgical(self):
        root = fresh_game(MINIGAME)
        self.addCleanup(cleanup, root)
        path = root / "depthdriver.toml"
        before = path.read_text(encoding="utf-8")

        def rename_target(text: str) -> str:
            return migrations.rename_config_key(text, "export", "target", "engine")

        migrations.register_step("config", 1, "rename the export target key to engine",
                                 rename_target)
        with self.current(config=2):
            report = migrations.apply_upgrades(self.game(root))
        self.assertEqual(report.refused, [])
        after = path.read_text(encoding="utf-8")
        self.assertIn('schema = "dd.config/2"', after)
        self.assertIn('engine = "godot"', after)
        self.assertNotIn('target = "godot"', after)
        # The game's own comments and order survive: only the stamp and
        # the renamed line differ.
        self.assertIn("# A tiny fake game for DepthDriver's tests.", after)
        changed = [a for a, b in zip(before.splitlines(), after.splitlines()) if a != b]
        self.assertEqual(len(changed), 2)
        backups = list((root / "migration-backups").glob("*/depthdriver.toml"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), before)


class TestCheckOffers(RegistryCase):
    def test_check_offers_and_never_applies(self):
        root = self.old_type_game()
        path = root / "depthdriver" / "types" / "coin.yaml"
        before = path.read_bytes()
        migrations.register_step("type", 1, "rename the note key to summary", _type_1_to_2)
        migrations.register_step("type", 2, "rename the summary key to blurb", _type_2_to_3)
        with self.current(type=3):
            result = run_check(self.game(root), "test")
        notes = [e["text"] for e in result["entries"] if e["kind"] == "note"]
        offers = [n for n in notes if "schema upgrade waiting" in n]
        self.assertEqual(len(offers), 4)  # one per type document in the game
        coin_offer = [n for n in offers if "types/coin.yaml" in n]
        self.assertEqual(len(coin_offer), 1)
        self.assertIn("dd migrate upgrades it to dd.type/3", coin_offer[0])
        self.assertEqual(path.read_bytes(), before)


class TestEncodings(RegistryCase):
    """Issue #1855: the migration scan reads the game config itself, so
    the encoding tolerance stands there too — a byte-order mark is the
    same file, and another encoding is a warning, not a traceback."""

    def test_a_bom_config_is_scanned(self):
        root = self.old_type_game()
        cfg = root / "depthdriver.toml"
        cfg.write_bytes(b"\xef\xbb\xbf" + cfg.read_bytes())
        docs, warnings = migrations.documents(self.game(root))
        self.assertEqual(warnings, [])
        self.assertIn("config", [d.kind for d in docs])

    def test_a_utf16_config_warns_instead_of_raising(self):
        root = self.old_type_game()
        cfg = root / "depthdriver.toml"
        cfg.write_bytes(b"\xff\xfe" + cfg.read_bytes().decode("utf-8").encode("utf-16-le"))
        docs, warnings = migrations.documents(self.game(root))
        self.assertNotIn("config", [d.kind for d in docs])
        self.assertTrue(any("depthdriver.toml" in w for w in warnings), warnings)


class TestCli(RegistryCase):
    def _run(self, argv: list[str]) -> tuple[int, str]:
        args = build_parser().parse_args(argv)
        out = io.StringIO()
        with redirect_stdout(out):
            rc = args.fn(args)
        return rc, out.getvalue()

    def test_cli_dry_run_then_apply(self):
        root = self.old_type_game()
        path = root / "depthdriver" / "types" / "coin.yaml"
        before = path.read_bytes()
        migrations.register_step("type", 1, "rename the note key to summary", _type_1_to_2)
        migrations.register_step("type", 2, "rename the summary key to blurb", _type_2_to_3)
        with self.current(type=3):
            rc, out = self._run(["migrate", "--dry-run", "--game", str(root)])
            self.assertEqual(rc, 0)
            self.assertIn("would upgrade", out)
            self.assertEqual(path.read_bytes(), before)
            rc, out = self._run(["migrate", "--game", str(root)])
        self.assertEqual(rc, 0)
        self.assertIn("upgraded", out)
        self.assertEqual(yamlio.load(path)["schema"], "dd.type/3")


class TestRegistryFacts(unittest.TestCase):
    def test_current_version_comes_from_the_shipped_schema(self):
        self.assertEqual(migrations.current_version("type"), 1)
        self.assertEqual(migrations.current_version("config"), 1)
        self.assertEqual(migrations.current_version("status"), 1)
        self.assertIsNone(migrations.current_version("no-such-kind"))

    def test_parse_schema_id(self):
        self.assertEqual(migrations.parse_schema_id("dd.type/12"), ("type", 12))
        self.assertIsNone(migrations.parse_schema_id("type/1"))
        self.assertIsNone(migrations.parse_schema_id(3))
        self.assertIsNone(migrations.parse_schema_id(None))


if __name__ == "__main__":
    unittest.main()
