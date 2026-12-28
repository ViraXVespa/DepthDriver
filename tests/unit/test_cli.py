import argparse
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from depthdriver.cli import main as cli_main
from depthdriver.cli.main import build_parser, main
from depthdriver.config.load import load_game
from tests.helpers import MINIGAME


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class StudioExtra(unittest.TestCase):
    """Issue #1782: the studio's server packages are the [studio] extra.
    Without them `dd studio` refuses in plain words naming the install —
    never an import traceback — while --status (a pure read) and every
    other command keep working."""

    def _args(self, **over):
        base = {"status": False, "game": None, "simulate": False,
                "host": None, "port": None, "pin": None}
        base.update(over)
        return SimpleNamespace(**base)

    def test_a_missing_extra_refuses_plainly_and_names_the_install(self):
        err = io.StringIO()
        with mock.patch.object(cli_main, "_missing_studio_packages",
                               return_value=["fastapi", "uvicorn"]), \
                redirect_stderr(err):
            code = cli_main.cmd_studio(self._args())
        self.assertEqual(code, 1)
        self.assertIn('pip install "depthdriver[studio]"', err.getvalue())
        self.assertIn("fastapi", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_with_the_extra_present_the_studio_flow_runs_on(self):
        # The extra check passes, so the next refusal in line — the
        # game's own problems — is the answer, not the install message.
        game = SimpleNamespace(problems=["a planted problem"], name="G")
        err = io.StringIO()
        with mock.patch.object(cli_main, "_missing_studio_packages",
                               return_value=[]), \
                mock.patch.object(cli_main, "_game",
                                  return_value=(game, "test")), \
                redirect_stderr(err):
            code = cli_main.cmd_studio(self._args())
        self.assertEqual(code, 1)
        self.assertIn("a planted problem", err.getvalue())
        self.assertNotIn("depthdriver[studio]", err.getvalue())

    def test_status_needs_no_server_packages(self):
        with mock.patch.object(cli_main, "_missing_studio_packages",
                               return_value=["fastapi", "uvicorn",
                                               "websockets"]), \
                mock.patch.object(cli_main, "_studio_status",
                                  return_value=7) as status:
            code = cli_main.cmd_studio(self._args(status=True))
        self.assertEqual(code, 7)
        status.assert_called_once()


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

    def test_glyphs_render_unknown_set_is_a_one_line_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run("glyphs", "--game", str(MINIGAME), "render", "nosuch", "--out", tmp)
        self.assertEqual(code, 1)
        self.assertIn("dd glyphs: no glyph set called 'nosuch'", out)
        self.assertNotIn("Traceback", out)

    def test_glyphs_add_unknown_set_is_a_one_line_refusal(self):
        code, out = run("glyphs", "--game", str(MINIGAME), "add", "nosuch")
        self.assertEqual(code, 1)
        self.assertIn("dd glyphs: no glyph set called 'nosuch'", out)
        self.assertNotIn("Traceback", out)

    def test_glyphs_add_without_a_ui_type_is_a_one_line_refusal(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"DD_HOST_FILE": str(Path(tmp) / "host.toml")}):
            game = Path(tmp) / "mygame"
            code, out = run("init", str(game), "--name", "My Game", "--types", "character")
            self.assertEqual(code, 0, out)
            code, out = run("glyphs", "--game", str(game), "add", "xbox")
        self.assertEqual(code, 1)
        self.assertIn("dd glyphs: this game has no 'ui' type", out)
        self.assertNotIn("Traceback", out)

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

    def test_init_then_check(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"DD_HOST_FILE": str(Path(tmp) / "host.toml")}):
            game = Path(tmp) / "mygame"
            code, out = run("init", str(game), "--name", "My Game")
            self.assertEqual(code, 0, out)
            self.assertTrue((Path(tmp) / "host.toml").is_file())
            self.assertEqual(load_game(game).name, "My Game")
            self.assertEqual(run("check", "--game", str(game))[0], 0)
            self.assertEqual(run("init", str(game))[0], 1)  # never overwrites

    def test_init_writes_the_projects_fixed_id(self):
        # Issue #1959: setup writes the project's fixed identity once,
        # beside the display name. Records are stamped with the id, so a
        # rename never moves them; two projects that share a display
        # name still get different ids.
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "g"
            code, out = run("init", str(game), "--name", "My Game", "--no-host")
            self.assertEqual(code, 0, out)
            pid = load_game(game).project_id
            self.assertTrue(pid.startswith("my-game-"), pid)
            self.assertNotEqual(pid, "My Game")
            self.assertEqual(run("check", "--game", str(game))[0], 0)
            game2 = Path(tmp) / "g2"
            code, out = run("init", str(game2), "--name", "My Game", "--no-host")
            self.assertEqual(code, 0, out)
            self.assertNotEqual(load_game(game2).project_id, pid)
            cfg = game / "depthdriver.toml"
            cfg.write_text(cfg.read_text(encoding="utf-8").replace(
                'name = "My Game"', 'name = "Renamed"'), encoding="utf-8")
            renamed = load_game(game)
            self.assertEqual(renamed.name, "Renamed")
            self.assertEqual(renamed.project_id, pid)

    def test_init_escapes_the_name_for_toml(self):
        # Issue #1869: a name with a quote, a backslash or a newline is
        # substituted already quoted, so the written config parses and
        # the game loads under the name its owner gave it.
        for name in ('A "quoted" \\ game', "two\nlines"):
            with tempfile.TemporaryDirectory() as tmp:
                game = Path(tmp) / "g"
                code, out = run("init", str(game), "--name", name, "--no-host")
                self.assertEqual(code, 0, out)
                self.assertEqual(load_game(game).name, name)
                self.assertEqual(run("check", "--game", str(game))[0], 0)

    def test_run_refuses_an_unknown_type(self):
        # Issue #1871: a typo'd --type is refused before any plan is
        # built, in plain words, with the known types named.
        code, out = run("run", "still", "--game", str(MINIGAME),
                        "--type", "nosuch", "--step", "art", "--dry-run")
        self.assertEqual(code, 1)
        self.assertIn("no type called 'nosuch'", out)
        self.assertIn("coin", out)

    def test_run_refuses_an_unknown_step(self):
        # Issue #1871: a typo'd --step is refused the same way, against
        # the type's own plan.
        code, out = run("run", "still", "--game", str(MINIGAME),
                        "--type", "coin", "--step", "nosuch", "--dry-run")
        self.assertEqual(code, 1)
        self.assertIn("coin has no step called 'nosuch'", out)
        self.assertIn("art", out)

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

    def test_init_force_adds_a_starter_role_the_game_predates(self):
        """Issue #950: a game initialised before the ref-fill role landed
        had no update path — its checks.yaml already existed, so adding
        missing starter files never brought the role, and the fill
        pipeline refused until the role was added by hand. --force now
        adds the starter roles the game lacks (with the fix-library
        entries they name), leaves everything the game already has
        exactly as it was, and is a no-op once the game is current."""
        from depthdriver import yamlio
        from depthdriver.drivers import ref_fill

        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "g"
            self.assertEqual(run("init", str(game), "--no-host")[0], 0)
            checks = game / "depthdriver" / "style" / "checks.yaml"
            text = checks.read_text(encoding="utf-8")
            # The pre-role game: the starter's file as it was before the
            # role landed (the role is the file's last block), with one
            # fix entry the role names also gone.
            pre = text[: text.index("\n  ref-fill:")] + "\n"
            pre = pre.replace(
                "  facing:\n    add: The subject faces the way this view asks for.\n"
                "    negative: facing the wrong way, facing away, back turned\n", "")
            self.assertNotIn("  ref-fill:", pre)
            checks.write_text(pre, encoding="utf-8")
            before = yamlio.load(checks)
            with self.assertRaisesRegex(ValueError, "dd init --force"):
                ref_fill.require_role(load_game(game))
            code, out = run("init", str(game), "--force", "--no-host")
            self.assertEqual(code, 0, out)
            self.assertIn("ref-fill", out)
            after = yamlio.load(checks)
            # Nothing the game already had was disturbed.
            for name, role in before["roles"].items():
                self.assertEqual(after["roles"][name], role)
            for fid, entry in before["fix_library"].items():
                self.assertEqual(after["fix_library"][fid], entry)
            # And the result is a fresh game's checks, whole.
            fresh = Path(tmp) / "g2"
            self.assertEqual(run("init", str(fresh), "--no-host")[0], 0)
            fresh_doc = yamlio.load(fresh / "depthdriver" / "style" / "checks.yaml")
            self.assertEqual(after["roles"], fresh_doc["roles"])
            self.assertEqual(after["fix_library"], fresh_doc["fix_library"])
            spec = ref_fill.require_role(load_game(game))
            self.assertEqual([c["id"] for c in spec["checks"]],
                             ["one_thing", "facing", "no_text", "no_border"])
            # Once current, --force changes nothing and says nothing.
            settled = checks.read_bytes()
            code, out = run("init", str(game), "--force", "--no-host")
            self.assertEqual(code, 0, out)
            self.assertEqual(checks.read_bytes(), settled)
            self.assertNotIn("checklist role", out)

    def test_init_some_types(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "g"
            code, out = run("init", str(game), "--types", "enemy", "item", "--no-host")
            self.assertEqual(code, 0, out)
            self.assertEqual(load_game(game).type_ids(), ["enemy", "item"])

    def test_init_generates_starter_scenarios_from_the_configuration(self):
        # Issue #1935: setup generates one starter scenario per type the
        # game is set up to make, in the game's own tier, and the fresh
        # game still checks clean with them standing.
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "g"
            code, out = run("init", str(game), "--name", "T", "--no-host")
            self.assertEqual(code, 0, out)
            self.assertIn("Starter scenarios: wrote", out)
            self.assertIn("any style pack", out)  # the default, named
            folder = game / "depthdriver" / "scenarios"
            written = {p.stem for p in folder.glob("*.yaml")}
            self.assertEqual(written, {f"starter-{t}" for t in load_game(game).type_ids()})
            code, out = run("check", "--game", str(game))
            self.assertEqual(code, 0, out)
            code, out = run("scenarios", "find", "new character", "--game", str(game))
            self.assertEqual(code, 0, out)
            self.assertIn("starter-character", out)

    def test_init_some_types_generates_only_their_starters(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "g"
            code, out = run("init", str(game), "--types", "enemy", "item", "--no-host")
            self.assertEqual(code, 0, out)
            folder = game / "depthdriver" / "scenarios"
            self.assertEqual({p.stem for p in folder.glob("*.yaml")},
                             {"starter-enemy", "starter-item"})

    def test_init_never_overwrites_a_standing_starter_scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "g"
            self.assertEqual(run("init", str(game), "--no-host")[0], 0)
            path = game / "depthdriver" / "scenarios" / "starter-item.yaml"
            path.write_text(path.read_text(encoding="utf-8") + "# my own edit\n",
                            encoding="utf-8")
            settled = path.read_bytes()
            code, out = run("init", str(game), "--force", "--no-host")
            self.assertEqual(code, 0, out)
            self.assertIn("nothing was overwritten", out)
            self.assertEqual(path.read_bytes(), settled)

    def test_init_a_single_type_still_passes_check(self):
        # Issue #1776: a subset init trims the starter relations and
        # streams to the picked types, so the smaller game starts green
        # instead of failing its first check on types it never chose.
        for type_id in ("item", "character", "biome", "lore", "story-scene"):
            with self.subTest(type=type_id), tempfile.TemporaryDirectory() as tmp:
                game = Path(tmp) / "g"
                code, out = run("init", str(game), "--name", "T", "--types", type_id, "--no-host")
                self.assertEqual(code, 0, out)
                code, out = run("check", "--game", str(game))
                self.assertEqual(code, 0, out)

    def test_init_subset_trims_relations_and_streams(self):
        # Issue #1776: kept relations name only picked types (trimmed,
        # not dropped, when both sides survive), and streams keep only
        # the picked types' homes.
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "g"
            code, out = run("init", str(game), "--types", "character", "npc", "--no-host")
            self.assertEqual(code, 0, out)
            relations = (game / "depthdriver" / "relations.yaml").read_text(encoding="utf-8")
            self.assertIn("- id: counterpart", relations)
            self.assertIn("from: [character, npc]", relations)
            self.assertNotIn("lore", relations)
            streams = (game / "depthdriver" / "streams.yaml").read_text(encoding="utf-8")
            self.assertIn("character: [facets.lore]", streams)
            self.assertNotIn("boss:", streams)

    def test_init_writes_no_vram_default(self):
        # Issue #1849: a new host file carries no assumed vram_gb; the
        # figure is `dd setup`'s to write from its GPU poll.
        with tempfile.TemporaryDirectory() as tmp:
            host = Path(tmp) / "host.toml"
            with mock.patch.dict("os.environ", {"DD_HOST_FILE": str(host)}):
                code, out = run("init", str(Path(tmp) / "g"), "--name", "T")
            self.assertEqual(code, 0, out)
            self.assertNotIn("vram_gb", host.read_text(encoding="utf-8"))

    def test_doctor_without_a_gpu_keeps_the_shared_fit_words(self):
        # Issue #1849: with no card detected the profile is the
        # machine's declared stand-in, and the fit lines keep the
        # shared FIT_WORDS the studio picker also speaks — the
        # detected-card judgement only bites when a card was detected.
        env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
        with mock.patch.dict("os.environ", env), mock.patch("shutil.which", return_value=None):
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("this PC", out)
        self.assertNotIn("the 16gb profile", out)

    def test_doctor_flags_a_profile_bigger_than_the_detected_card(self):
        # Issue #1849: when nvidia-smi answers, its figure is compared:
        # a 16 GB profile on an 8 GB card is a thing to fix, and the fit
        # lines stop promising the card what it does not have.
        env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
        fake = mock.Mock(stdout="Fake Card, 8192 MiB")
        with mock.patch.dict("os.environ", env), \
                mock.patch("shutil.which", return_value="/fake/nvidia-smi"), \
                mock.patch("subprocess.run", return_value=fake):
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("profile 16gb is sized for 16 GB, but the detected card has 8 GB", out)
        self.assertNotEqual(code, 0)

    def test_doctor_detects_an_amd_card_through_rocm_smi(self):
        # Issue #1950: the doctor's GPU read is the shared vendor-neutral
        # poll. An AMD card answers through rocm-smi, is named on the
        # GPU line, and its size is the detected figure the fit checks
        # compare against (24 GB here, so the 16 GB profile stands).
        env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
        rocm = ("GPU[0] : Card Series: Radeon RX 7900 XTX\n"
                "GPU[0] : VRAM Total Memory (B): 25753026560\n")
        fake = mock.Mock(stdout=rocm)
        with mock.patch.dict("os.environ", env), \
                mock.patch("shutil.which", return_value="/fake/rocm-smi"), \
                mock.patch("subprocess.run", return_value=fake):
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("GPU: Radeon RX 7900 XTX, 24560 MiB", out)
        self.assertIn("profile 16gb was measured on: NVIDIA GeForce RTX 3080 Laptop GPU", out)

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
        from depthdriver.setup.doctor import doctor_machine
        env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
        out = io.StringIO()
        with mock.patch.dict("os.environ", env):
            with redirect_stdout(out):
                code = doctor_machine()
        text = out.getvalue()
        self.assertIn("This machine", text)
        self.assertNotIn("This project", text)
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

    def test_doctor_names_the_physical_host_file(self):
        # The physical file, not the path string (issue #2738): two
        # strata can stand behind one string on a packaged-Python
        # host, so the line carries the file's own facts — its
        # resolved path, size and changed time — and the interpreter
        # that read it.
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {
            "DD_HOST_FILE": str(Path(tmp) / "host.toml"), "DD_COMFY_URL": "http://127.0.0.1:9",
        }):
            path = Path(tmp) / "host.toml"
            path.write_text('[me]\nname = "Vira"\n')
            size = path.stat().st_size
            resolved = str(path.resolve())
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn(resolved, out)
        self.assertIn(f"{size} bytes, changed", out)
        self.assertIn("read by", out)

    def test_doctor_mentions_a_set_name(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {
            "DD_HOST_FILE": str(Path(tmp) / "host.toml"), "DD_COMFY_URL": "http://127.0.0.1:9",
        }):
            (Path(tmp) / "host.toml").write_text('[me]\nname = "Vira"\n')
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("signed as Vira", out)
        self.assertNotIn("your name is not set", out)

    def test_doctor_judges_a_model_file_in_its_recorded_folder(self):
        # Issue #1745: a file whose download entry names a folder counts
        # as present only in that folder. The SD 3.5 checkpoint sitting
        # in diffusion_models/ is one CheckpointLoaderSimple never reads,
        # so doctor must call it missing; an encoder in text_encoders/
        # is present.
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {
            "DD_HOST_FILE": str(Path(tmp) / "host.toml"), "DD_COMFY_URL": "http://127.0.0.1:9",
        }):
            models = Path(tmp) / "comfy" / "models"
            (models / "diffusion_models").mkdir(parents=True)
            (models / "text_encoders").mkdir(parents=True)
            (models / "diffusion_models" / "sd3.5_medium.safetensors").write_bytes(b"x")
            (models / "text_encoders" / "clip_l.safetensors").write_bytes(b"x")
            (Path(tmp) / "host.toml").write_text(
                f'[comfy]\nroot = "{Path(tmp) / "comfy"}"\n')
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("FIX model file sd3.5_medium.safetensors", out)
        self.assertIn("ok  model file clip_l.safetensors", out)

    def test_doctor_reads_the_active_packs_declared_setup(self):
        # Issue #1820: the doctor checks the active pack's declared
        # setup — the workflow standing, its model files' state, and
        # the pack's LoRAs present in the models folder's loras. A
        # missing pack LoRA is a fix line, not a note.
        from depthdriver.config.load import set_style_pack
        from tests.helpers import fresh_game

        root = fresh_game()
        folder = root / "depthdriver" / "styles" / "setup-pack"
        folder.mkdir(parents=True)
        (folder / "style.yaml").write_text(
            "schema: dd.style/1\nid: setup-pack\nlabel: Setup pack\n"
            "setup:\n  still:\n    workflow: qwen-int8\n"
            "    loras:\n      - {name: pack-a.safetensors, strength: 0.6}\n",
            encoding="utf-8")
        set_style_pack(root, "setup-pack")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {
            "DD_HOST_FILE": str(Path(tmp) / "host.toml"), "DD_COMFY_URL": "http://127.0.0.1:9",
        }):
            models = Path(tmp) / "comfy" / "models"
            (models / "loras").mkdir(parents=True)
            (Path(tmp) / "host.toml").write_text(
                f'[comfy]\nroot = "{Path(tmp) / "comfy"}"\n')
            _code, out = run("doctor", "--game", str(root))
            self.assertIn("its declared local setup", out)
            lora_line = next(line for line in out.splitlines() if "LoRA pack-a" in line)
            self.assertIn("FIX", lora_line)
            (models / "loras" / "pack-a.safetensors").write_bytes(b"x")
            _code, out = run("doctor", "--game", str(root))
            lora_line = next(line for line in out.splitlines() if "LoRA pack-a" in line)
            self.assertNotIn("FIX", lora_line)

    def test_doctor_reads_rig_readiness_as_one_answer(self):
        """The rig step's readiness is one line: Blender found means the
        built-in step can run (it needs no [rig] entries); the external
        auto-riggers' probe verdict rides along. On a host-less config
        the probe is blocked, and the line is a note — the exit code is
        carried by the lines that were already fixes, not this one."""
        env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
        with mock.patch.dict("os.environ", env), \
                mock.patch("depthdriver.setup.doctor._blender", return_value="/opt/blender/blender"):
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("rig step: the built-in rig step (Rig the 3D body) can run", out)
        self.assertIn("external auto-riggers: blocked", out)
        self.assertIn("is not set in the host file", out)
        with mock.patch.dict("os.environ", env), \
                mock.patch("depthdriver.setup.doctor._blender", return_value=None):
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("rig step: the built-in rig step (Rig the 3D body) cannot run"
                      " — it needs Blender", out)
        self.assertIn("external auto-riggers: blocked", out)

    def test_doctor_on_an_agent_route_game_reads_its_own_route(self):
        # Issue #2392: a game declaring the agent generation route is
        # judged on that route. The ComfyUI server's silence is a note
        # (the route never calls it), the node-pack check is not made,
        # and the game half prints the route's own verdict — the
        # declared tool and capabilities, read by the run path's own
        # resolver. Nothing else is a fix, so the doctor reads OK.
        from tests.helpers import cleanup, fresh_game
        game = fresh_game()
        try:
            with open(game / "depthdriver.toml", "a", encoding="utf-8") as fh:
                fh.write('\n[generation]\nbackend = "agent"\n'
                         '[generation.agent]\ntool = "test-tools"\n'
                         'capabilities = ["text-to-image", "image-edit"]\n')
            with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {
                "DD_HOST_FILE": str(Path(tmp) / "host.toml"), "DD_COMFY_URL": "http://127.0.0.1:9",
            }):
                (Path(tmp) / "host.toml").write_text('[me]\nname = "Vira"\n')
                with mock.patch("depthdriver.setup.doctor._blender", return_value="/opt/blender/blender"), \
                        mock.patch("depthdriver.setup.core.poll_gpu", return_value=None):
                    code, out = run("doctor", "--game", str(game))
        finally:
            cleanup(game)
        self.assertIn("generation route: the agent route, tool test-tools"
                      " — declares text-to-image, image-edit", out)
        self.assertIn("ComfyUI at http://127.0.0.1:9 is not answering"
                      " — this project's generation route does not use it", out)
        self.assertNotIn("FIX ComfyUI", out)
        self.assertIn("node packs: not checked — this project's generation route"
                      " does not use ComfyUI's node packs", out)
        self.assertEqual(code, 0, out)

    def test_doctor_on_an_agent_route_game_does_not_judge_model_files(self):
        # Issue #2392: the model-file verdicts are the local route's
        # readiness. On an agent-route game they collapse to one note,
        # however many files are absent — where the same host file on
        # a local-route game draws a fix per missing file (the standing
        # read in test_doctor_judges_a_model_file_in_its_recorded_folder).
        from tests.helpers import cleanup, fresh_game
        game = fresh_game()
        try:
            with open(game / "depthdriver.toml", "a", encoding="utf-8") as fh:
                fh.write('\n[generation]\nbackend = "agent"\n'
                         '[generation.agent]\ntool = "test-tools"\n'
                         'capabilities = ["text-to-image"]\n')
            with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {
                "DD_HOST_FILE": str(Path(tmp) / "host.toml"), "DD_COMFY_URL": "http://127.0.0.1:9",
            }):
                (Path(tmp) / "comfy" / "models").mkdir(parents=True)
                (Path(tmp) / "host.toml").write_text(
                    f'[comfy]\nroot = "{Path(tmp) / "comfy"}"\n')
                code, out = run("doctor", "--game", str(game))
        finally:
            cleanup(game)
        self.assertIn("its files are not judged: this project's generation route"
                      " does not use the local route's models", out)
        self.assertNotIn(" model file ", out)

    def test_doctor_names_a_refused_generation_declaration(self):
        # Issue #2392: a declaration the run path's resolver refuses —
        # a capability word outside the closed vocabulary — is a fix
        # in the resolver's own words, and the local route's verdicts
        # stay scoped off: the game declared another route, badly.
        from tests.helpers import cleanup, fresh_game
        game = fresh_game()
        try:
            with open(game / "depthdriver.toml", "a", encoding="utf-8") as fh:
                fh.write('\n[generation]\nbackend = "agent"\n'
                         '[generation.agent]\ntool = "test-tools"\n'
                         'capabilities = ["text-to-image", "fly-to-the-moon"]\n')
            env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
            with mock.patch.dict("os.environ", env):
                code, out = run("doctor", "--game", str(game))
        finally:
            cleanup(game)
        self.assertIn("FIX generation route: the game's [generation] declaration"
                      " names fly-to-the-moon, which is not in the capability"
                      " vocabulary", out)
        self.assertNotIn("FIX ComfyUI", out)
        self.assertEqual(code, 1)

    def test_doctor_on_a_local_route_game_keeps_the_comfyui_fix(self):
        # Issue #2392: what does not change. A game with no
        # [generation] declaration runs on the local route, and the
        # machine half's ComfyUI verdict stands as the fix it has
        # always been, in its standing words; no route line is
        # printed for it.
        env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
        with mock.patch.dict("os.environ", env):
            code, out = run("doctor", "--game", str(MINIGAME))
        self.assertIn("FIX ComfyUI at http://127.0.0.1:9 is not answering"
                      " (start ComfyUI for real runs; practice mode does not"
                      " need it)", out)
        self.assertNotIn("generation route:", out)
        self.assertEqual(code, 1)

    def test_project_flag_and_its_game_alias_parse_to_the_same_place(self):
        # Issue #1785, piece 1: --project is the stated form of the
        # project flag on every command; --game keeps working as its
        # alias, both landing on the same destination.
        parser = build_parser()
        for argv in (["check", "--project", "/somewhere"],
                     ["check", "--game", "/somewhere"],
                     ["doctor", "--project", "/somewhere"],
                     ["data", "find", "--project", "/somewhere"]):
            args = parser.parse_args(argv)
            self.assertEqual(args.game, "/somewhere", argv)

    def test_doctor_on_a_stills_only_agent_game_reads_blender_as_a_note(self):
        # Issue #2504: the sighting's project — the agent route with a
        # stills capability list, [uses] undeclared, no subject holding
        # a 3D body. The resolver's defaults ask Blender for rigging;
        # the project itself never does, so its absence is a note in
        # the form issue #2392's cure established for ComfyUI, and the
        # doctor closes with nothing to fix.
        from tests.helpers import cleanup, fresh_game
        game = fresh_game()
        try:
            with open(game / "depthdriver.toml", "a", encoding="utf-8") as fh:
                fh.write('\n[generation]\nbackend = "agent"\n'
                         '[generation.agent]\ntool = "test-tools"\n'
                         'capabilities = ["text-to-image", "image-edit",'
                         ' "multi-reference"]\n')
            with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {
                "DD_HOST_FILE": str(Path(tmp) / "host.toml"), "DD_COMFY_URL": "http://127.0.0.1:9",
            }):
                (Path(tmp) / "host.toml").write_text('[me]\nname = "Vira"\n')
                with mock.patch("depthdriver.setup.doctor._blender", return_value=None), \
                        mock.patch("depthdriver.setup.core.poll_gpu", return_value=None):
                    code, out = run("doctor", "--game", str(game))
        finally:
            cleanup(game)
        self.assertIn("Blender: not found — this project runs on the agent route,"
                      " declares no 3D bodies", out)
        self.assertNotIn("FIX Blender", out)
        self.assertEqual(code, 0, out)

    def test_doctor_keeps_the_blender_fix_for_declared_3d_bodies(self):
        # Issue #2504: what does not change. A project whose own
        # [uses] declare 3D bodies calls for Blender in its own words;
        # the FIX stands in its standing words.
        from tests.helpers import cleanup, fresh_game
        game = fresh_game()
        try:
            with open(game / "depthdriver.toml", "a", encoding="utf-8") as fh:
                fh.write('\n[uses]\nbodies = "3d"\n')
            env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
            with mock.patch.dict("os.environ", env), \
                    mock.patch("depthdriver.setup.doctor._blender", return_value=None):
                code, out = run("doctor", "--game", str(game))
        finally:
            cleanup(game)
        self.assertIn("FIX Blender: not found (needed from M5: rigging and animation)", out)
        self.assertEqual(code, 1)

    def test_doctor_keeps_the_blender_fix_when_a_subject_holds_a_body(self):
        # Issue #2504: [uses] stand undeclared, but a subject in the
        # store already holds a 3D body — work the project has called
        # for — so the FIX stands whatever the defaults say.
        from depthdriver.core import pictures
        from depthdriver.core.store import Layout, Store
        from tests.helpers import cleanup, fresh_game
        game = fresh_game()
        try:
            loaded = load_game(game)
            store = Store(loaded, Layout.real(loaded))
            store.create("hero", "Hero", "hero")
            doc = store.load("hero")
            pictures.add_picture(doc, {"file": "wip/hero.glb", "state": "approved"})
            store.save(doc, propagate=False)
            env = {"DD_HOST_FILE": "/nonexistent/none.toml", "DD_COMFY_URL": "http://127.0.0.1:9"}
            with mock.patch.dict("os.environ", env), \
                    mock.patch("depthdriver.setup.doctor._blender", return_value=None):
                code, out = run("doctor", "--game", str(game))
        finally:
            cleanup(game)
        self.assertIn("FIX Blender: not found (needed from M5: rigging and animation)", out)
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
