"""Type-copy drift (#2893): a game's type copies measured against the
shipped starter template — the declarations a copy does not carry,
named; a copy's own declarations never named; `dd check` offering
the drift as a note in the migration-offer form.
"""
from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from depthdriver import yamlio
from depthdriver.cli.main import build_parser
from depthdriver.config.load import load_game
from depthdriver.core.check import run_check
from depthdriver.core.typedrift import type_drift
from tests.helpers import cleanup, fresh_game

TEMPLATE_ALPHA = {
    "schema": "dd.type/1", "id": "alpha", "label": "Alpha",
    "facets": [{"id": "lore", "label": "About",
                "fields": [{"key": "description", "kind": "long"}]}],
    "steps": [
        {"id": "panels", "fields": [
            {"key": "panels", "kind": "table", "columns": [
                {"key": "id", "kind": "text"},
                {"key": "same_as", "kind": "text"}]},
            {"use": "sounds"}],
         "actions": ["generate", "film"]},
        {"id": "script", "fields": [
            {"key": "beats", "kind": "table", "columns": [
                {"key": "line", "kind": "text"}]}]},
    ],
}

TEMPLATE_BETA = {
    "schema": "dd.type/1", "id": "beta", "label": "Beta",
    "steps": [{"id": "look", "fields": [{"key": "art", "kind": "image"}]}],
}

# The alpha copy as a store's stands after the template grew: the
# lore facet, the panels table's same_as column and the film action
# are not in it; its own extra field (house_rule) is the project's.
COPY_ALPHA = {
    "schema": "dd.type/1", "id": "alpha", "label": "Alpha",
    "steps": [
        {"id": "panels", "fields": [
            {"key": "panels", "kind": "table", "columns": [
                {"key": "id", "kind": "text"}]},
            {"use": "sounds"},
            {"key": "house_rule", "kind": "text"}],
         "actions": ["generate"]},
        {"id": "script", "fields": [
            {"key": "beats", "kind": "table", "columns": [
                {"key": "line", "kind": "text"}]}]},
    ],
}

OWN_GAMMA = {
    "schema": "dd.type/1", "id": "gamma", "label": "Gamma",
    "steps": [{"id": "only", "fields": [{"key": "x", "kind": "text"}]}],
}

_CONFIG = """\
schema = "dd.config/1"
name = "Driftgame"
depthdriver = ">=0.1"

[paths]
content = "depthdriver"
wip = "depthdriver/wip"
export = "export"

[types]
order = ["alpha", "gamma"]

[storage]
backend = "files"
"""


def _write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yamlio.dumps(doc), encoding="utf-8")


class TypeDriftCase(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile
        self.base = Path(tempfile.mkdtemp(prefix="dd-typedrift-"))
        self.addCleanup(cleanup, self.base)
        self.templates = self.base / "templates"
        _write(self.templates / "alpha.yaml", TEMPLATE_ALPHA)
        _write(self.templates / "beta.yaml", TEMPLATE_BETA)
        self.root = self.base / "game"
        (self.root / "depthdriver" / "types").mkdir(parents=True)
        (self.root / "depthdriver.toml").write_text(_CONFIG, encoding="utf-8")
        _write(self.root / "depthdriver" / "types" / "alpha.yaml", COPY_ALPHA)
        _write(self.root / "depthdriver" / "types" / "gamma.yaml", OWN_GAMMA)
        self.game = load_game(self.root)

    def report(self) -> dict:
        return type_drift(self.game, template_dir=self.templates)

    def row(self, report: dict, type_id: str) -> dict:
        return next(r for r in report["rows"] if r["type"] == type_id)

    def test_drift_names_each_missing_declaration(self) -> None:
        report = self.report()
        self.assertTrue(report["fail"])
        self.assertFalse(report["ok"])
        self.assertEqual(self.row(report, "alpha")["drift"], [
            "the lore facet — not in the copy",
            "the panels step's panels table's same_as column — not in the copy",
            "the panels step's film action — not in the copy",
        ])

    def test_a_copys_own_declarations_are_never_drift(self) -> None:
        report = self.report()
        named = " ".join(w for r in report["rows"] for w in r["drift"])
        self.assertNotIn("house_rule", named)

    def test_absent_template_type_is_not_carried_not_drift(self) -> None:
        report = self.report()
        beta = self.row(report, "beta")
        self.assertFalse(beta["carried"])
        self.assertEqual(beta["drift"], [])

    def test_the_games_own_type_is_named_as_its_own(self) -> None:
        report = self.report()
        gamma = self.row(report, "gamma")
        self.assertTrue(gamma["own"])
        self.assertEqual(gamma["drift"], [])

    def test_a_copy_at_the_templates_form_holds(self) -> None:
        _write(self.root / "depthdriver" / "types" / "alpha.yaml", TEMPLATE_ALPHA)
        _write(self.root / "depthdriver" / "types" / "beta.yaml", TEMPLATE_BETA)
        report = self.report()
        self.assertFalse(report["fail"])
        self.assertTrue(report["ok"])
        self.assertEqual(self.row(report, "alpha")["drift"], [])

    def _run_command(self, *extra: str) -> tuple[int, str]:
        import depthdriver.core.typedrift as typedrift_mod
        real = typedrift_mod.TEMPLATE_TYPES
        self.addCleanup(setattr, typedrift_mod, "TEMPLATE_TYPES", real)
        typedrift_mod.TEMPLATE_TYPES = self.templates
        parser = build_parser()
        args = parser.parse_args(["types-drift", "--game", str(self.root), *extra])
        out = io.StringIO()
        with redirect_stdout(out):
            rc = args.fn(args)
        return rc, out.getvalue()

    def test_the_command_prints_words_and_exits_1(self) -> None:
        rc, text = self._run_command()
        self.assertEqual(rc, 1)
        self.assertIn("alpha: DRIFTED", text)
        self.assertIn("same_as column", text)

    def test_the_command_json_report(self) -> None:
        _rc, text = self._run_command("--json")
        report = json.loads(text)
        self.assertTrue(report["fail"])
        self.assertEqual(report["game"], "Driftgame")


class CheckOfferCase(unittest.TestCase):
    """Over the minigame fixture, whose hero copy a fixture template
    outgrows by one step: the drift stands in check's notes, and no
    problem carries it."""

    def setUp(self) -> None:
        self.root = fresh_game()
        self.addCleanup(cleanup, self.root)
        self.templates = self.root / "fixture-templates"
        hero = yamlio.load(self.root / "depthdriver" / "types" / "hero.yaml")
        grown = dict(hero)
        grown["steps"] = list(hero["steps"]) + [
            {"id": "future", "fields": [{"key": "x", "kind": "text"}]}]
        _write(self.templates / "hero.yaml", grown)

    def test_check_names_the_drift_as_a_note(self) -> None:
        import depthdriver.core.check as check_mod
        real = check_mod.type_drift
        self.addCleanup(setattr, check_mod, "type_drift", real)
        check_mod.type_drift = lambda game: real(game, template_dir=self.templates)
        game = load_game(self.root)
        result = run_check(game, "test")
        notes = [n for n in result["notes"] if n.startswith("type drift:")]
        self.assertEqual(len(notes), 1)
        self.assertIn("types/hero.yaml", notes[0])
        self.assertIn("the future step", notes[0])
        self.assertFalse(any(p.startswith("type drift:") for p in result["problems"]))


TEMPLATE_DELTA = {
    "schema": "dd.type/1", "id": "delta", "label": "Delta",
    "steps": [
        {"id": "animation", "fields": [
            {"key": "clips", "kind": "multi",
             "options": {"list": "enemy_clips"}}]},
        {"id": "items", "fields": [
            {"key": "drops", "kind": "multi",
             "options": ["gold", "health orb", "mana orb"]},
            {"key": "gear", "kind": "table", "columns": [
                {"key": "slot", "kind": "choice",
                 "options": {"list": "slots"}}]}]},
    ],
}

# The delta copy in its game's own forms: the clips enumerated
# inline (with the game's own word in them), the drops carrying the
# game's word for the template's one, the gear slot column inline.
COPY_DELTA = {
    "schema": "dd.type/1", "id": "delta", "label": "Delta",
    "steps": [
        {"id": "animation", "fields": [
            {"key": "clips", "kind": "multi",
             "options": ["idle", "phase_change"]}]},
        {"id": "items", "fields": [
            {"key": "drops", "kind": "multi",
             "options": ["gold", "hp orb", "mana orb"]},
            {"key": "gear", "kind": "table", "columns": [
                {"key": "slot", "kind": "choice",
                 "options": ["weapon", "head"]}]}]},
    ],
}

_GROUND = {"issue": "DepthDriver#2988", "comment": 8129183327}

RECORD_DELTA = {
    "schema": "dd.divergence/1",
    "divergences": [
        {"type": "delta", "step": "animation", "field": "clips",
         "template": {"list": "enemy_clips"},
         "game": ["idle", "phase_change"], "ground": _GROUND},
        {"type": "delta", "step": "items", "field": "drops",
         "option": "health orb", "game": "hp orb", "ground": _GROUND},
        {"type": "delta", "step": "items", "field": "gear", "column": "slot",
         "template": {"list": "slots"},
         "game": ["weapon", "head"], "ground": _GROUND},
    ],
}


class DivergenceRecordCase(unittest.TestCase):
    """The per-game ground (#2993): a divergence record the measure
    reads beside the template — grounded declarations are the game's
    own, named with their citations; an entry that does not stand
    (no consumers read in the citation form, or forms that have
    moved) is refused in the report and exempts nothing."""

    def setUp(self) -> None:
        import tempfile
        self.base = Path(tempfile.mkdtemp(prefix="dd-typedrift-record-"))
        self.addCleanup(cleanup, self.base)
        self.templates = self.base / "templates"
        _write(self.templates / "delta.yaml", TEMPLATE_DELTA)
        self.root = self.base / "game"
        (self.root / "depthdriver" / "types").mkdir(parents=True)
        (self.root / "depthdriver.toml").write_text(_CONFIG, encoding="utf-8")
        _write(self.root / "depthdriver" / "types" / "delta.yaml", COPY_DELTA)
        self.game = load_game(self.root)

    def write_record(self, doc) -> None:
        _write(self.root / "depthdriver" / "types-divergence.yaml", doc)

    def report(self) -> dict:
        return type_drift(self.game, template_dir=self.templates)

    def row(self, report: dict) -> dict:
        return next(r for r in report["rows"] if r["type"] == "delta")

    def test_without_a_record_the_forms_drift_as_always(self) -> None:
        report = self.report()
        self.assertTrue(report["fail"])
        self.assertEqual(self.row(report)["drift"], [
            "the animation step's clips field's list option — not in the copy",
            "the items step's drops field's health orb option — not in the copy",
            "the items step's gear table's slot column's list option — not in the copy",
        ])
        self.assertEqual(report["record_refusals"], [])

    def test_a_standing_record_grounds_the_games_own_forms(self) -> None:
        self.write_record(RECORD_DELTA)
        report = self.report()
        self.assertFalse(report["fail"])
        self.assertTrue(report["ok"])
        row = self.row(report)
        self.assertEqual(row["drift"], [])
        self.assertEqual(len(row["grounded"]), 3)
        named = " ".join(row["grounded"])
        self.assertIn("DepthDriver#2988 comment 8129183327", named)
        self.assertIn("hp orb", named)
        self.assertEqual(report["record_refusals"], [])
        # The contract `dd check` consumes: a grounded row carries no
        # drift, so check's note read names nothing for this copy.
        self.assertFalse(any(row["drift"] for row in report["rows"]))

    def test_an_entry_without_an_earned_read_does_not_stand(self) -> None:
        record = {"schema": "dd.divergence/1", "divergences": [
            {"type": "delta", "step": "animation", "field": "clips",
             "template": {"list": "enemy_clips"},
             "game": ["idle", "phase_change"]}]}
        self.write_record(record)
        report = self.report()
        self.assertTrue(report["fail"])
        self.assertIn("the animation step's clips field's list option — not in the copy",
                      self.row(report)["drift"])
        self.assertEqual(len(report["record_refusals"]), 1)
        self.assertIn("no consumers read", report["record_refusals"][0])

    def test_a_citation_outside_the_standing_form_is_refused(self) -> None:
        record = {"schema": "dd.divergence/1", "divergences": [
            {"type": "delta", "step": "animation", "field": "clips",
             "template": {"list": "enemy_clips"},
             "game": ["idle", "phase_change"],
             "ground": {"issue": "2988", "comment": "8129183327"}}]}
        self.write_record(record)
        report = self.report()
        self.assertTrue(report["fail"])
        self.assertEqual(len(report["record_refusals"]), 1)

    def test_an_entry_whose_game_form_has_moved_is_refused(self) -> None:
        record = {"schema": "dd.divergence/1", "divergences": [
            {"type": "delta", "step": "animation", "field": "clips",
             "template": {"list": "enemy_clips"},
             "game": ["idle"], "ground": _GROUND}]}
        self.write_record(record)
        report = self.report()
        self.assertTrue(report["fail"])
        self.assertIn("the animation step's clips field's list option — not in the copy",
                      self.row(report)["drift"])
        self.assertEqual(len(report["record_refusals"]), 1)
        self.assertIn("does not stand", report["record_refusals"][0])

    def test_an_entry_whose_template_form_has_moved_is_refused(self) -> None:
        record = {"schema": "dd.divergence/1", "divergences": [
            {"type": "delta", "step": "animation", "field": "clips",
             "template": {"list": "other_clips"},
             "game": ["idle", "phase_change"], "ground": _GROUND}]}
        self.write_record(record)
        report = self.report()
        self.assertTrue(report["fail"])
        self.assertEqual(len(report["record_refusals"]), 1)

    def test_an_option_entry_grounds_only_its_word(self) -> None:
        copy = json.loads(json.dumps(COPY_DELTA))
        copy["steps"][1]["fields"][0]["options"] = ["gold", "hp orb"]
        _write(self.root / "depthdriver" / "types" / "delta.yaml", copy)
        record = {"schema": "dd.divergence/1", "divergences": [
            {"type": "delta", "step": "items", "field": "drops",
             "option": "health orb", "game": "hp orb", "ground": _GROUND}]}
        self.write_record(record)
        report = self.report()
        drift = self.row(report)["drift"]
        self.assertIn("the items step's drops field's mana orb option — not in the copy",
                      drift)
        self.assertNotIn("the items step's drops field's health orb option — not in the copy",
                         drift)
        self.assertEqual(len(self.row(report)["grounded"]), 1)

    def test_an_entry_for_a_type_in_neither_ground_is_refused(self) -> None:
        record = {"schema": "dd.divergence/1", "divergences": [
            {"type": "omega", "step": "animation", "field": "clips",
             "template": {"list": "enemy_clips"},
             "game": ["idle"], "ground": _GROUND}]}
        self.write_record(record)
        report = self.report()
        self.assertEqual(len(report["record_refusals"]), 1)
        self.assertIn("omega", report["record_refusals"][0])

    def test_a_record_in_no_standing_form_grounds_nothing(self) -> None:
        self.write_record({"divergences": RECORD_DELTA["divergences"]})
        report = self.report()
        self.assertTrue(report["fail"])
        self.assertEqual(len(report["record_refusals"]), 1)
        self.assertEqual(self.row(report)["grounded"], [])


if __name__ == "__main__":
    unittest.main()
