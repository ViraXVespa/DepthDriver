"""The host stack a run record carries (issue #2828): the declared
packs' standing revisions read beside the registry's pins, the
divergences named on the record, and the assembly's honesty — a
member no source states records None, and an unread installed
state records None whole, never an empty set dressed as a read.
The GPU driver read (setup/gpu.py) stands under the same rule:
the vendor tool states it, or nothing does.
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from depthdriver.setup import gpu as gpu_mod
from depthdriver.smoke import hoststack


def _registry():
    return {
        "PackA": {"pack": "PackA", "repo": "https://example.invalid/PackA",
                  "license": "MIT", "rev": "aaa111", "path": None,
                  "platform": None, "note": None, "workflows": ["wf-a"]},
        "PackB": {"pack": "PackB", "repo": "https://example.invalid/PackB",
                  "license": "MIT", "rev": "bbb222", "path": None,
                  "platform": None, "note": None, "workflows": ["wf-b"]},
    }


def _runner(tops):
    """A git runner whose --show-toplevel answers from
    {folder: top}; every other command fails."""

    def run(cmd):
        if cmd[1:2] == ["-C"] and "--show-toplevel" in cmd:
            top = tops.get(cmd[2])
            return (0, top) if top else (1, "")
        return (1, "")

    return run


def _host(tmp):
    return {"comfy": {"root": str(Path(tmp) / "comfy")}}


class PackRevisions(unittest.TestCase):

    def test_not_read_without_a_root(self):
        revs, divergences = hoststack.pack_revisions(
            {"comfy": {}}, registry=_registry())
        self.assertIsNone(revs)
        self.assertEqual(divergences, [])

    def test_standing_revisions_and_a_named_divergence(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "comfy" / "custom_nodes"
            installed = {
                "PackA": {"rev": "aaa111",
                          "remote": "https://example.invalid/PackA"},
                "RenamedB": {"rev": "ccc333",
                             "remote": "https://example.invalid/PackB.git"},
            }
            tops = {str(custom / "PackA"): str(custom / "PackA"),
                    str(custom / "RenamedB"): str(custom / "RenamedB")}
            revs, divergences = hoststack.pack_revisions(
                _host(tmp), runner=_runner(tops),
                installed_fn=lambda c, r: installed, registry=_registry())
        # PackB stands under a folder of another name and is found
        # by its repo's remote; its divergence from the pin is named.
        self.assertEqual(revs, {"PackA": "aaa111", "PackB": "ccc333"})
        self.assertEqual(divergences, [{"pack": "PackB", "declared": "bbb222",
                                        "standing": "ccc333"}])

    def test_a_folder_inside_another_repo_reads_no_rev(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "comfy" / "custom_nodes"
            installed = {"PackA": {"rev": "ddd444", "remote": None}}
            # The folder's HEAD belongs to the install repo standing
            # above it: not the pack's own checkout, so no rev stands.
            tops = {str(custom / "PackA"): str(custom.parent)}
            revs, divergences = hoststack.pack_revisions(
                _host(tmp), runner=_runner(tops),
                installed_fn=lambda c, r: installed, registry=_registry())
        self.assertEqual(revs, {"PackA": None, "PackB": None})
        self.assertEqual(divergences, [])

    def test_an_uninstalled_pack_records_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            revs, divergences = hoststack.pack_revisions(
                _host(tmp), runner=_runner({}),
                installed_fn=lambda c, r: {}, registry=_registry())
        self.assertEqual(revs, {"PackA": None, "PackB": None})
        self.assertEqual(divergences, [])


class HostStack(unittest.TestCase):

    def test_the_assembly(self):
        class Client:
            def server_version(self):
                return "0.49.1"

            def torch_version(self):
                return "2.12.1+cu130"

            def node_packs(self):
                return ["nodes"]

        stack = hoststack.host_stack(Client(), {"comfy": {}},
                                     driver_fn=lambda: "621.40")
        self.assertEqual(stack, {"comfyui": "0.49.1",
                                 "torch": "2.12.1+cu130",
                                 "driver": "621.40", "packs": ["nodes"],
                                 "pack_revs": None, "pack_divergences": []})

    def test_a_client_without_a_torch_read_records_none(self):
        class Client:
            def server_version(self):
                return "0.49.1"

            def node_packs(self):
                return None

        stack = hoststack.host_stack(Client(), {"comfy": {}},
                                     driver_fn=lambda: None)
        self.assertIsNone(stack["torch"])
        self.assertIsNone(stack["driver"])


class DriverVersion(unittest.TestCase):

    def test_nvidia_states_the_driver(self):
        class Done:
            stdout = "  621.40\n"

        with mock.patch("shutil.which", return_value="/usr/bin/nvidia-smi"):
            self.assertEqual(
                gpu_mod.driver_version(runner=lambda cmd, **kw: Done()),
                "621.40")

    def test_no_vendor_tool_states_nothing(self):
        with mock.patch("shutil.which", return_value=None):
            self.assertIsNone(
                gpu_mod.driver_version(runner=lambda cmd, **kw: None))


if __name__ == "__main__":
    unittest.main()
