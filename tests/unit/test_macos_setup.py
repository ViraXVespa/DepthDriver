"""The macos-6gb profile and its one-step setup (issue #3035)."""
import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from depthdriver.cli.main import main
from depthdriver.config.host import load_host
from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles
from depthdriver.setup import core, gpu, managed

ROOT = Path(__file__).resolve().parents[2]
MAC = {"name": "Apple M5 Pro (Virtual)", "vram_mib": 10240, "vram_gb": 10.0,
       "vendor": "apple", "unified": True, "others": []}


def _profile():
    return profiles.all_profiles()["macos-6gb"]


class Profile(unittest.TestCase):
    def test_every_installed_workflow_downloads_and_fits(self):
        p = _profile()
        rows = core.plan_files(core.profile_workflows(p), None)
        self.assertTrue(rows)
        self.assertEqual([r["file"] for r in rows if not r["source"]], [])
        self.assertEqual([r["file"] for r in rows if r["source"].get("gated")], [])
        for wid in profiles.installs(p):
            w = catalog.workflow(wid)
            f = profiles.fit(p, w)
            self.assertEqual(f["peak_mib"], w["mps_mib"], wid)
            self.assertIn(f["state"], ("fits", "tight"), wid)

    def test_every_kind_is_picked_or_left_out(self):
        p = _profile()
        for kind in {w["kind"] for w in catalog.workflows()}:
            wid, by = profiles.pick(kind, {}, p)
            self.assertEqual(by, "profile", kind)

    def test_the_profile_is_offered_only_to_its_machine(self):
        self.assertEqual(core.assess(10.0, card=MAC)["auto"]["id"], "macos-6gb")
        nvidia = {**MAC, "vendor": "nvidia", "unified": False}
        self.assertIsNone(core.assess(10.0, card=nvidia)["auto"])
        big = {**MAC, "vram_gb": 32.0}
        self.assertIsNone(core.assess(32.0, card=big)["auto"])
        self.assertNotIn("macos-6gb", [p["id"] for p in core.assess(6.0)["near_untested"]])

    def test_shipped_packs_exist(self):
        for name in _profile()["comfy"]["packs"]:
            self.assertTrue((ROOT / "comfy_nodes" / name / "__init__.py").is_file(), name)


class Detection(unittest.TestCase):
    def test_a_headless_apple_machine_is_found(self):
        answers = {"machdep.cpu.brand_string": "Apple M5 Pro (Virtual)\n", "hw.memsize": "10737418240\n"}

        def runner(argv, **_):
            if Path(argv[0]).name == "system_profiler":
                return SimpleNamespace(stdout=json.dumps({"SPDisplaysDataType": []}))
            return SimpleNamespace(stdout=answers.get(argv[-1], ""))
        with mock.patch("shutil.which", side_effect=lambda n: n if n in ("system_profiler", "sysctl") else None):
            card = gpu.poll(runner=runner)
        self.assertEqual((card["vendor"], card["vram_mib"], card["unified"]), ("apple", 10240, True))

    def test_ui_only_nodes_are_not_missing(self):
        w = catalog.workflow("ssd-1b")
        info = {k: {} for k in catalog.core_object_info()}
        self.assertEqual(catalog.missing_node_classes(w, info), [])


class Downloads(unittest.TestCase):
    def test_a_github_release_asset_is_fetched_without_the_hf_token(self):
        src = {"host": "github", "repo": "o/r", "path": "v1/f.pth", "folder": "x", "size": 2}
        seen = []

        def opener(req, timeout=0):
            seen.append(req)
            return io.BytesIO(b"ab")
        with tempfile.TemporaryDirectory() as tmp:
            core.fetch(src, Path(tmp) / "f.pth", opener=opener, token="secret")
        self.assertEqual(seen[0].full_url, "https://github.com/o/r/releases/download/v1/f.pth")
        self.assertIsNone(seen[0].get_header("Authorization"))


class Managed(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_install_builds_once_and_skips_when_ready(self):
        root = self.tmp / "ComfyUI"
        calls = []

        def run(cmd, cwd=None):
            calls.append(cmd)
            if "checkout" in cmd:
                (root / "main.py").write_text("")
            if "venv" in cmd:
                py = managed.python_of(root)
                py.parent.mkdir(parents=True, exist_ok=True)
                py.write_text("")
        managed.install(_profile(), root, say=lambda *_: None, run=run)
        self.assertTrue(any(_profile()["comfy"]["rev"] in c for c in calls))
        calls.clear()
        with mock.patch.object(managed, "_head", return_value=_profile()["comfy"]["rev"]):
            managed.install(_profile(), root, say=lambda *_: None, run=run)
        self.assertEqual(calls, [])

    def test_install_refuses_a_folder_that_is_not_comfyui(self):
        (self.tmp / "notes.txt").write_text("x")
        with self.assertRaises(managed.ManagedError):
            managed.install(_profile(), self.tmp, say=lambda *_: None, run=lambda *a, **k: None)

    def test_launch_carries_the_profiles_settings(self):
        cmd, env = managed.launch(_profile(), self.tmp, "http://127.0.0.1:9000")
        self.assertIn("9000", cmd)
        for arg in _profile()["comfy"]["args"]:
            self.assertIn(arg, cmd)
        for key, value in _profile()["comfy"]["env"].items():
            self.assertEqual(env[key], value)

    def _setup(self, *argv):
        host = self.tmp / "host.toml"
        root = self.tmp / "comfy"
        (root / "models").mkdir(parents=True, exist_ok=True)

        def fetch(source, dest, token=None):
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "wb") as fh:
                fh.truncate(int(source["size"]))
            return dest
        out = io.StringIO()
        old = os.getcwd()
        os.chdir(self.tmp)
        try:
            with mock.patch.dict(os.environ, {"DD_HOST_FILE": str(host), "DD_GAME": ""}), \
                    mock.patch.object(core, "poll_gpu", return_value=MAC), \
                    mock.patch.object(core, "fetch", side_effect=fetch), \
                    mock.patch.object(managed, "install"), \
                    mock.patch.object(managed, "install_packs"), \
                    mock.patch.object(managed, "start") as start, \
                    mock.patch("depthdriver.setup.doctor.doctor_machine", return_value=0), \
                    mock.patch("builtins.input", side_effect=AssertionError("asked")), \
                    redirect_stdout(out):
                code = main(["setup", *argv])
        finally:
            os.chdir(old)
        return code, out.getvalue(), host, root, start

    def test_named_profile_installs_downloads_and_starts(self):
        code, out, host, root, start = self._setup("--profile", "macos-6gb", "--comfy-root", str(self.tmp / "comfy"))
        self.assertEqual(code, 0, out)
        doc = load_host({"DD_HOST_FILE": str(host)})
        self.assertEqual(doc["gpu"]["profile"], "macos-6gb")
        self.assertEqual(Path(doc["comfy"]["root"]), root.resolve())
        self.assertTrue((root / "models" / "checkpoints" / "SSD-1B-A1111.safetensors").is_file())
        start.assert_called_once()

    def test_no_start_leaves_comfyui_stopped(self):
        code, out, _h, _r, start = self._setup("--profile", "macos-6gb", "--comfy-root",
                                               str(self.tmp / "comfy"), "--no-start")
        self.assertEqual(code, 0, out)
        start.assert_not_called()

    def test_an_unknown_profile_is_refused(self):
        code, out, host, _r, _s = self._setup("--profile", "nope")
        self.assertEqual(code, 1)
        self.assertIn("nope", out)
        self.assertFalse(host.exists())


class MetalStart(unittest.TestCase):
    def test_a_missing_metal_device_stops_the_start_before_comfyui(self):
        # ComfyUI treats a missing Metal device as CUDA (issue #3112).
        with mock.patch.object(managed.core, "comfy_up", return_value=False), \
             mock.patch.object(managed, "metal_available", return_value=False), \
             mock.patch.object(managed.subprocess, "Popen") as popen:
            with self.assertRaises(managed.ManagedError) as caught:
                managed.start(_profile(), Path("/no/comfy"), "http://127.0.0.1:8188")
        self.assertIn("Metal is not available", str(caught.exception))
        self.assertIn("CUDA", str(caught.exception))
        popen.assert_not_called()

    def test_a_timeout_in_the_log_is_named_when_metal_stays_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "dd-comfy.log").write_text(
                "MPS command buffer execution failed: Caused GPU Timeout Error\n")
            words = managed.metal_unavailable(root)
        self.assertIn("stopped answering", words)
        self.assertIn("Metal GPU timeout", words)
        self.assertIn("machine restart", words)
        self.assertIn("CUDA", words)

    def test_an_available_metal_device_starts_comfyui(self):
        proc = mock.Mock()
        proc.poll.return_value = None
        with mock.patch.object(managed.core, "comfy_up", side_effect=[False, True]), \
             mock.patch.object(managed, "metal_available", return_value=True), \
             mock.patch.object(managed, "launch", return_value=(["python", "main.py"], {})), \
             mock.patch.object(managed.subprocess, "Popen", return_value=proc) as popen, \
             mock.patch("builtins.open", mock.mock_open()):
            managed.start(_profile(), Path("/no/comfy"), "http://127.0.0.1:8188", say=lambda *_: None)
        popen.assert_called_once()


class MetalFixes(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("dd_mps_test", ROOT / "comfy_nodes" / "dd_mps" / "mps.py")
        self.mps = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mps)

    def test_free_memory_is_held_under_the_cap(self):
        mps_dev = SimpleNamespace(type="mps")
        free = self.mps.capped_free(lambda d, t=False: (100, 100) if t else 100, 60, lambda: 50, lambda: mps_dev)
        self.assertEqual(free(), 10)
        self.assertEqual(free(None, True), (10, 10))
        self.assertEqual(free(SimpleNamespace(type="cpu")), 100)

    def test_bias_is_added_after_the_multiply_on_mps(self):
        seen = []

        def original(x, w, b=None):
            seen.append(b)
            return 1
        linear = self.mps.split_bias(original)
        self.assertEqual(linear(SimpleNamespace(device=SimpleNamespace(type="mps")), 0, 5), 6)
        self.assertEqual(seen, [None])
        linear(SimpleNamespace(device=SimpleNamespace(type="cpu")), 0, 5)
        self.assertEqual(seen[-1], 5)


if __name__ == "__main__":
    unittest.main()
