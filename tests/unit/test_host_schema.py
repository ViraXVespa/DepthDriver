import tempfile
import unittest
from pathlib import Path

from depthdriver.config.host import DEFAULTS, host_path, load_host, who, write_template
from depthdriver.config.schema import validate


class Host(unittest.TestCase):
    def test_default_location(self):
        self.assertEqual(host_path({"XDG_CONFIG_HOME": "/x"}), Path("/x/depthdriver/host.toml"))
        self.assertEqual(host_path({"DD_HOST_FILE": "/y/h.toml"}), Path("/y/h.toml"))

    def test_missing_file_uses_defaults(self):
        h = load_host({"DD_HOST_FILE": "/nope/host.toml"})
        self.assertFalse(h["_exists"])
        self.assertEqual(h["studio"]["port"], DEFAULTS["studio"]["port"])
        self.assertEqual(h["studio"]["host"], "0.0.0.0")

    def test_file_then_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_template(Path(tmp) / "host.toml")
            text = path.read_text().replace('pin = ""', 'pin = "1234"')
            path.write_text(text)
            h = load_host({"DD_HOST_FILE": str(path), "DD_STUDIO_PORT": "9000"})
            self.assertTrue(h["_exists"])
            self.assertEqual(h["studio"]["pin"], "1234")
            self.assertEqual(h["studio"]["port"], 9000)
            clean = {k: v for k, v in h.items() if not k.startswith("_")}
            self.assertEqual(validate(clean, "host"), [])

    def test_who_from_file_and_env(self):
        self.assertIsNone(who(load_host({"DD_HOST_FILE": "/nope/host.toml"})))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "host.toml"
            path.write_text('[me]\nname = "  Vira  "\n')
            self.assertEqual(who(load_host({"DD_HOST_FILE": str(path)})), "Vira")
            self.assertEqual(who(load_host({"DD_HOST_FILE": str(path), "DD_ME_NAME": "Pat"})), "Pat")
            self.assertIsNone(who(load_host({"DD_HOST_FILE": str(path), "DD_ME_NAME": "  "})))  # env empty keeps the file? no, ENV skips empty
            # empty env is ignored, file name stays
            self.assertEqual(who(load_host({"DD_HOST_FILE": str(path), "DD_ME_NAME": ""})), "Vira")


class Schema(unittest.TestCase):
    def test_reports_paths(self):
        bad = validate({"schema": "dd.type/1", "id": "x", "label": 3, "steps": []}, "type", "t.yaml")
        self.assertTrue(any("label" in b for b in bad), bad)

    def test_const_and_required(self):
        self.assertTrue(validate({"schema": "nope"}, "recipe"))
        self.assertEqual(validate({"schema": "dd.recipe/1", "prompt": "x"}, "recipe"), [])


if __name__ == "__main__":
    unittest.main()
