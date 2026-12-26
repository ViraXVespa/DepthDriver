"""The init walkthrough tree (issue #1783) and the scaffold-vs-schema
agreement check (issue #2491): every distinct path the tree can take
scaffolds a store the loader accepts with no problems."""
import itertools
import tempfile
import tomllib
import unittest
from pathlib import Path

from depthdriver.cli import init_walk
from depthdriver.cli.main import build_parser
from depthdriver.config.load import load_game
from depthdriver.config.uses import config_problems, effective_uses


class ResolveTests(unittest.TestCase):
    def test_defaults_resolve_the_whole_tree(self):
        r = init_walk.resolve({})
        self.assertEqual(r.answers["work"], "game")
        self.assertEqual(r.answers["media"], "local")
        self.assertEqual(r.answers["delivery"], "godot")
        self.assertTrue(all(h == "defaulted" for h in r.how.values()
                            if h != "pre-answered"))

    def test_art_pre_answers(self):
        r = init_walk.resolve({"work": "art"})
        self.assertIs(r.answers["scenes"], False)
        self.assertIs(r.answers["world"], False)
        self.assertIs(r.answers["gameplay"], False)
        self.assertEqual(r.answers["delivery"], "files")
        self.assertEqual(r.how["scenes"], "pre-answered")

    def test_scenes_pre_answers_gameplay_only(self):
        r = init_walk.resolve({"work": "scenes"})
        self.assertIs(r.answers["gameplay"], False)
        self.assertIs(r.answers["scenes"], True)

    def test_agent_can_asked_only_for_agent_media(self):
        r = init_walk.resolve({"media": "local"})
        self.assertEqual(r.answers["agent_can"], ())
        self.assertEqual(r.how["agent_can"], "pre-answered")
        r = init_walk.resolve({"media": "agent",
                               "agent_can": "review, audio"})
        self.assertEqual(r.answers["agent_can"], ("review", "audio"))

    def test_voice_follows_sound(self):
        r = init_walk.resolve({"sound": False})
        self.assertIs(r.answers["voice"], False)
        self.assertEqual(r.how["voice"], "pre-answered")

    def test_given_answer_beats_pre_answer(self):
        r = init_walk.resolve({"work": "art", "scenes": True})
        self.assertIs(r.answers["scenes"], True)
        self.assertEqual(r.how["scenes"], "given")

    def test_refusals(self):
        with self.assertRaises(init_walk.WalkError):
            init_walk.resolve({"nope": 1})
        with self.assertRaises(init_walk.WalkError):
            init_walk.resolve({"work": "everything"})
        with self.assertRaises(init_walk.WalkError):
            init_walk.resolve({"review": "maybe"})
        with self.assertRaises(init_walk.WalkError):
            init_walk.resolve({"animation": "cutout, teleport"})


class PatchTests(unittest.TestCase):
    def test_all_default_writes_no_uses(self):
        r = init_walk.resolve({})
        self.assertEqual(init_walk.uses_patch(r.answers), {})

    def test_patch_carries_only_differences(self):
        r = init_walk.resolve({"media": "agent", "review": False,
                               "bodies": "2d", "animation": "frames"})
        patch = init_walk.uses_patch(r.answers)
        self.assertEqual(patch["media"], "agent")
        self.assertIs(patch["review"], False)
        self.assertEqual(patch["bodies"], "2d")
        self.assertEqual(patch["animation"], ["frames"])
        self.assertNotIn("video", patch)

    def test_block_parses_and_resolves(self):
        r = init_walk.resolve({"media": "mixed", "agent_can": "review",
                               "sound": False, "work": "art"})
        text = "[x]\na = 1\n" + init_walk.uses_block(
            init_walk.uses_patch(r.answers))
        parsed = tomllib.loads(text)
        self.assertEqual(parsed["uses"]["media"], "mixed")
        self.assertEqual(parsed["uses"]["agent"]["can"], ["review"])
        self.assertEqual(config_problems(parsed), [])


class InteractiveTests(unittest.TestCase):
    def test_scripted_walk(self):
        replies = {"work": "art", "media": "local", "bodies": "3d"}

        def ask(q, default):
            return replies.get(q.id, "")

        r = init_walk.walk_interactive(ask)
        self.assertEqual(r.answers["work"], "art")
        self.assertIs(r.answers["scenes"], False)
        self.assertEqual(r.how["media"], "given")
        self.assertEqual(r.how["review"], "defaulted")


def _run_init(dest: Path, answers: dict) -> int:
    import contextlib
    import io
    answers_file = dest.parent / (dest.name + "-answers.toml")
    lines = []
    for key, value in answers.items():
        if isinstance(value, bool):
            lines.append(f"{key} = {'true' if value else 'false'}")
        elif isinstance(value, (list, tuple)):
            lines.append(f"{key} = [{', '.join(repr(v) for v in value)}]")
        else:
            lines.append(f"{key} = {value!r}")
    answers_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(
        ["init", str(dest), "--answers", str(answers_file)])
    with contextlib.redirect_stdout(io.StringIO()):
        return args.fn(args)


class StylePackScaffoldTests(unittest.TestCase):
    """Issue #1816: the walk's style-pack answer — a bare id picks the
    pack in the scaffold's [style]; `new:<id>` creates the pack in the
    project's own styles in the same act."""

    def test_a_bare_id_picks_the_pack_and_new_creates_one(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "picked"
            self.assertEqual(_run_init(dest, {"style_pack": "pixel-art"}), 0)
            self.assertIn('pack = "pixel-art"',
                          (dest / "depthdriver.toml").read_text(encoding="utf-8"))
            made = Path(td) / "made"
            self.assertEqual(_run_init(made, {"style_pack": "new:my-look"}), 0)
            self.assertTrue((made / "depthdriver" / "styles" / "my-look" / "style.yaml").is_file())
            self.assertIn('pack = "my-look"',
                          (made / "depthdriver.toml").read_text(encoding="utf-8"))
            self.assertEqual(load_game(made).problems, [])


class ScaffoldAgreementTests(unittest.TestCase):
    """#2491's check: for every distinct path, the scaffold the tree
    produces loads with no problems and its [uses] fits the schema."""

    def test_every_distinct_path_agrees(self):
        # The cross product of the questions the asked-when rules turn
        # on, with the animation forms rotating through the set: every
        # rule fires both ways and every value domain is scaffolded.
        animations = (list(init_walk.ANIMATION_VALUES), ["frames"], [])
        combos = []
        for i, (work, media, bodies, sound) in enumerate(itertools.product(
                ("game", "scenes", "art"), ("local", "agent", "mixed"),
                ("2d", "3d", "both"), (True, False))):
            combos.append({"work": work, "media": media, "bodies": bodies,
                           "sound": sound,
                           "animation": animations[i % len(animations)],
                           "host": False, "name": "sweep"})
        self.assertEqual(len(combos), 54)
        for given in combos:
            with self.subTest(given=given), \
                    tempfile.TemporaryDirectory() as td:
                dest = Path(td) / "store"
                rc = _run_init(dest, given)
                self.assertEqual(rc, 0, f"scaffold refused: {given}")
                game = load_game(dest)
                self.assertEqual(game.problems, [], f"{given}: {game.problems}")
                self.assertEqual(config_problems(game.config), [])
                uses = effective_uses(game)
                if given["media"] != "local":
                    self.assertEqual(uses.media, given["media"])
                if not given["sound"]:
                    self.assertIs(uses.sound, False)
                    self.assertIs(uses.voice, False)

    def test_delivery_forms(self):
        for work, delivery, targets in (
                ("game", "godot", ["godot"]),
                ("game", "files", ["plain-files"]),
                ("game", "both", ["godot", "plain-files"]),
                ("art", None, ["plain-files"])):
            with self.subTest(work=work, delivery=delivery), \
                    tempfile.TemporaryDirectory() as td:
                dest = Path(td) / "store"
                given = {"work": work, "host": False, "name": "sweep"}
                if delivery:
                    given["delivery"] = delivery
                self.assertEqual(_run_init(dest, given), 0)
                game = load_game(dest)
                self.assertEqual(game.delivery, targets)

    def test_ask_writes_nothing(self):
        parser = build_parser()
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "store"
            args = parser.parse_args(
                ["init", str(dest), "--set", "work=art", "--ask"])
            self.assertEqual(args.fn(args), 0)
            self.assertFalse(dest.exists())

    def test_refusal_writes_nothing(self):
        parser = build_parser()
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "store"
            args = parser.parse_args(
                ["init", str(dest), "--set", "work=everything"])
            self.assertEqual(args.fn(args), 2)
            self.assertFalse((dest / "depthdriver.toml").exists())


if __name__ == "__main__":
    unittest.main()
