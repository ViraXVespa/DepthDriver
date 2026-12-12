import argparse
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from depthdriver.cli.main import build_parser, main
from depthdriver.config.load import load_game
from tests.helpers import MINIGAME


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class Cli(unittest.TestCase):
    def test_telemetry_help_names_the_test_action(self):
        sub = next(a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction))
        action = next(a for a in sub._choices_actions if a.dest == "telemetry")
        self.assertIn("test", action.help)

    def test_a_malformed_size_is_refused_without_a_traceback(self):
        for bad in ("abc", "x768", "512xabc"):
            with self.assertRaises(SystemExit) as cm:
                main(["run", "still", "--game", str(MINIGAME), "--step", "art",
                      "--type", "coin", "--size", bad])
            self.assertIn("--size", str(cm.exception))
            self.assertIn(bad, str(cm.exception))
            self.assertNotIn("Traceback", str(cm.exception))

    def test_version(self):
        code, out = run("version")
        self.assertEqual(code, 0)
        self.assertIn("DepthDriver", out)

    def test_version_is_the_project_files(self):
        """The version has one source: pyproject.toml, read through the
        package metadata. __init__ carries no second copy to drift."""
        import tomllib

        from depthdriver import REPO_DIR, __version__

        with open(REPO_DIR / "pyproject.toml", "rb") as fh:
            self.assertEqual(__version__, tomllib.load(fh)["project"]["version"])

    def test_check_minigame(self):
        code, out = run("check", "--game", str(MINIGAME))
        self.assertEqual(code, 0, out)
        self.assertIn("OK", out)

    def test_init_then_check(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"DD_HOST_FILE": str(Path(tmp) / "host.toml")}):
            game = Path(tmp) / "mygame"
            code, out = run("init", str(game), "--name", "My Game")
            self.assertEqual(code, 0, out)
            self.assertTrue((Path(tmp) / "host.toml").is_file())
            self.assertEqual(load_game(game).name, "My Game")
            self.assertEqual(run("check", "--game", str(game))[0], 0)
            self.assertEqual(run("init", str(game))[0], 1)  # never overwrites

    def test_init_leaves_models_to_the_profile(self):
        # Q37 (rec b): a new game pins no model picks; the hardware profile decides.
        # The [models] section is written commented out, so its shape is visible.
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "g"
            code, out = run("init", str(game), "--no-host")
            self.assertEqual(code, 0, out)
            text = (game / "depthdriver.toml").read_text(encoding="utf-8")
            self.assertIn("# [models]\n# still = \"klein-base-4b\"\n", text)
            self.assertEqual(load_game(game).models, {})

    def test_init_some_types(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "g"
            code, out = run("init", str(game), "--types", "enemy", "item", "--no-host")
            self.assertEqual(code, 0, out)
            self.assertEqual(load_game(game).type_ids(), ["enemy", "item"])

    def test_init_includes_the_settled_types(self):
        # The game's settled 15 types ship in the starter set (issue #247):
        # a fresh init carries every one of them, and --types can pick
        # exactly those 15.
        settled = ["character", "customization", "npc", "enemy", "sub-boss", "boss",
                   "equipment", "item", "projectile", "decoration", "resource", "ui",
                   "biome", "building", "vfx"]
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "g"
            code, out = run("init", str(game), "--no-host")
            self.assertEqual(code, 0, out)
            ids = load_game(game).type_ids()
            for type_id in settled:
                self.assertIn(type_id, ids)
            game2 = Path(tmp) / "g2"
            code, out = run("init", str(game2), "--types", *settled, "--no-host")
            self.assertEqual(code, 0, out)
            self.assertEqual(load_game(game2).type_ids(), settled)

    def test_doctor_runs_nothing_and_reports(self):
        env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
        with mock.patch.dict("os.environ", env):
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("host file", out)
        self.assertIn("ComfyUI", out)
        self.assertIn("Minigame", out)
        self.assertIn("[me] name", out)
        self.assertEqual(code, 1)  # no host file, no ComfyUI

    def test_doctor_machine_half_needs_no_game(self):
        # The machine half stands alone: setup's finishing check calls
        # it on a fresh machine, before any game exists (issue #1361).
        # Machine lines only, no game section, and its fixes carry the
        # exit code.
        from depthdriver.cli.main import doctor_machine
        env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
        out = io.StringIO()
        with mock.patch.dict("os.environ", env):
            with redirect_stdout(out):
                code = doctor_machine()
        text = out.getvalue()
        self.assertIn("This machine", text)
        self.assertNotIn("This game", text)
        self.assertEqual(code, 1)  # no host file, no ComfyUI

    def test_doctor_names_a_host_file_that_cannot_be_read(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {
            "DD_HOST_FILE": str(Path(tmp) / "host.toml"),
            "DD_COMFY_URL": "http://127.0.0.1:9",
        }):
            (Path(tmp) / "host.toml").write_text("[\n")
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("could not be read", out)
        self.assertEqual(code, 1)

    def test_doctor_mentions_a_set_name(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {
            "DD_HOST_FILE": str(Path(tmp) / "host.toml"), "DD_COMFY_URL": "http://127.0.0.1:9",
        }):
            (Path(tmp) / "host.toml").write_text('[me]\nname = "Vira"\n')
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("signed as Vira", out)
        self.assertNotIn("your name is not set", out)

    def test_doctor_reads_rig_readiness_as_one_answer(self):
        """The rig step's readiness is one line: Blender found means the
        built-in step can run (it needs no [rig] entries); the external
        auto-riggers' probe verdict rides along. On a host-less config
        the probe is blocked, and the line is a note — the exit code is
        carried by the lines that were already fixes, not this one."""
        env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
        with mock.patch.dict("os.environ", env), \
                mock.patch("depthdriver.cli.main._blender", return_value="/opt/blender/blender"):
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("rig step: the built-in rig step (Rig the 3D body) can run", out)
        self.assertIn("external auto-riggers: blocked", out)
        self.assertIn("is not set in the host file", out)
        with mock.patch.dict("os.environ", env), \
                mock.patch("depthdriver.cli.main._blender", return_value=None):
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("rig step: the built-in rig step (Rig the 3D body) cannot run"
                      " — it needs Blender", out)
        self.assertIn("external auto-riggers: blocked", out)


if __name__ == "__main__":
    unittest.main()
