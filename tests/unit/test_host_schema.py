import json
import struct
import tempfile
import unittest
from pathlib import Path

from depthdriver.config.host import (DEFAULTS, host_path, load_host, output_dir,
                                     physical_file, update_host, weight_identity, who,
                                     write_template)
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
            for bad in ("abc", "8189.5"):
                with self.assertRaises(ValueError) as cm:
                    load_host({"DD_HOST_FILE": str(path), "DD_STUDIO_PORT": bad})
                self.assertIn("DD_STUDIO_PORT", str(cm.exception))
                self.assertIn(bad, str(cm.exception))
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

    def test_bom_prefixed_file_still_reads(self):
        # #579: an outside editor (PowerShell's Set-Content, Notepad) leaves
        # a UTF-8 byte-order mark at the head of the host file. tomllib
        # rejects it outright — "Invalid statement (at line 1, column 1)" —
        # and every read of the file failed with it, including the studio
        # reading the name while saving a note. The file is the user's own;
        # the reader tolerates the mark.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "host.toml"
            path.write_bytes(b'\xef\xbb\xbf[me]\nname = "Vira"\n')
            h = load_host({"DD_HOST_FILE": str(path)})
            self.assertEqual(h["me"]["name"], "Vira")
            self.assertEqual(who(h), "Vira")

    def test_update_host_heals_a_bom(self):
        # The writer reads through the mark and writes without one, so the
        # next update repairs the file instead of carrying the BOM forward.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "host.toml"
            path.write_bytes(b'\xef\xbb\xbf[me]\nname = ""\n')
            update_host(path, {("me", "name"): "Vira"})
            self.assertFalse(path.read_bytes().startswith(b"\xef\xbb\xbf"))
            self.assertEqual(who(load_host({"DD_HOST_FILE": str(path)})), "Vira")

    def test_a_syntax_error_is_a_problem_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "host.toml"
            path.write_text("[\n")
            h = load_host({"DD_HOST_FILE": str(path)})
            self.assertTrue(any("could not be read" in p for p in h["_problems"]))
            self.assertEqual(h["studio"]["port"], DEFAULTS["studio"]["port"])
            self.assertIsNone(who(h))

    def test_a_root_value_that_is_not_a_table_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "host.toml"
            path.write_text('gpu = 5\n[me]\nname = "Vira"\n')
            h = load_host({"DD_HOST_FILE": str(path)})
            self.assertTrue(any("gpu" in p and "not a table" in p for p in h["_problems"]))
            self.assertEqual(h["gpu"], DEFAULTS["gpu"])
            # No vram_gb default (issue #1849): the figure is written by
            # `dd setup` from its GPU poll, never assumed.
            self.assertNotIn("vram_gb", h["gpu"])
            self.assertEqual(h["me"]["name"], "Vira")

    def test_update_host_keeps_a_header_comment_and_a_one_space_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "host.toml"
            path.write_text(
                '[comfy]\nurl = "http://127.0.0.1:8188"\n'
                '[studio]  # mine\n'
                'port = 8189 # LAN only\n',
                encoding="utf-8")
            update_host(path, {("studio", "port"): 9000})
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count("[studio]"), 1)
            self.assertIn("[studio]  # mine", text)
            self.assertIn("port = 9000 # LAN only", text)
            self.assertIn('url = "http://127.0.0.1:8188"', text)
            h = load_host({"DD_HOST_FILE": str(path)})
            self.assertEqual(h["studio"]["port"], 9000)
            self.assertEqual(h["_problems"], [])

    def test_update_host_keeps_a_hash_inside_a_quoted_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "host.toml"
            path.write_text('[me]\nname = "a # b"  # note\n', encoding="utf-8")
            update_host(path, {("me", "name"): "Vira"})
            text = path.read_text(encoding="utf-8")
            self.assertIn('name = "Vira"  # note', text)
            self.assertEqual(who(load_host({"DD_HOST_FILE": str(path)})), "Vira")


class Schema(unittest.TestCase):
    def test_reports_paths(self):
        bad = validate({"schema": "dd.type/1", "id": "x", "label": 3, "steps": []}, "type", "t.yaml")
        self.assertTrue(any("label" in b for b in bad), bad)

    def test_const_and_required(self):
        self.assertTrue(validate({"schema": "nope"}, "recipe"))
        self.assertEqual(validate({"schema": "dd.recipe/1", "prompt": "x"}, "recipe"), [])

    def test_anyof_failure_names_the_closest_shapes_problems(self):
        # Issue #1419: the branch errors were computed and thrown away, so a
        # malformed condition reported only "does not match any allowed shape".
        bad = validate(
            {"schema": "dd.progression/1",
             "conditions": [{"id": "c1", "all": [{"all": "notalist", "bogus": 1}]}]},
            "progression", "p.yaml")
        self.assertTrue(any("does not match any allowed shape" in b for b in bad), bad)
        self.assertTrue(any("should be array" in b for b in bad), bad)
        self.assertTrue(any("unknown key bogus" in b for b in bad), bad)



class SingleSource(unittest.TestCase):
    """Finding 12: the host defaults are written once (DEFAULTS). The
    template is generated from them, the docs example is pinned to them,
    and the consumers' fallbacks are them — any copy that drifts fails."""

    def test_template_parses_back_to_the_defaults(self):
        import tomllib

        from depthdriver.config.host import TEMPLATE

        self.assertEqual(tomllib.loads(TEMPLATE), DEFAULTS)

    def test_config_docs_example_matches_the_defaults(self):
        import tomllib

        from depthdriver import REPO_DIR

        text = (REPO_DIR / "docs" / "CONFIG.md").read_text(encoding="utf-8")
        block = text.split("## Host file", 1)[1].split("```toml", 1)[1].split("```", 1)[0]
        self.assertEqual(tomllib.loads(block), DEFAULTS)

    def test_consumer_fallbacks_are_the_defaults(self):
        from depthdriver.comfy.client import DEFAULT_OLLAMA, DEFAULT_URL

        self.assertEqual(DEFAULT_URL, DEFAULTS["comfy"]["url"])
        # Ollama's address is the client's own default, not a host setting:
        # the arbitration speaks to a machine's Ollama at the standard local
        # address, and the host file carries no [ollama] section (issue #3139).
        self.assertEqual(DEFAULT_OLLAMA, "http://127.0.0.1:11434")
        self.assertNotIn("ollama", DEFAULTS)

    def test_schema_pins_the_defaults_and_refuses_a_bad_host(self):
        # The schema is the one mirror of DEFAULTS that doctor checks.
        # A string where a bool belongs, a misspelled key, a wrong-typed
        # repo, and an unknown section are all named (issue #1271).
        self.assertEqual(validate(DEFAULTS, "host", "host file"), [])
        problems = validate({"telemetry": {"enabled": "yes"}}, "host", "host file")
        self.assertTrue(any("enabled" in p and "boolean" in p for p in problems), problems)
        problems = validate({"studio": {"prot": 1234}}, "host", "host file")
        self.assertTrue(any("unknown key prot" in p for p in problems), problems)
        problems = validate({"github": {"repo": 12}}, "host", "host file")
        self.assertTrue(any("repo" in p and "string" in p for p in problems), problems)
        problems = validate({"rigging": {}}, "host", "host file")
        self.assertTrue(any("unknown key rigging" in p for p in problems), problems)

    def test_physical_file_names_the_file_behind_the_path(self):
        # The physical file, not the path string (issue #2738): on a
        # packaged-Python host two strata stand behind the one string,
        # differing in size and changed time — the read carries both,
        # so a surface naming it shows which file was read.
        with tempfile.TemporaryDirectory() as tmp:
            path = write_template(Path(tmp) / "host.toml")
            phys = physical_file({"DD_HOST_FILE": str(path)})
            self.assertTrue(phys["exists"])
            self.assertEqual(phys["via"], "DD_HOST_FILE")
            self.assertEqual(phys["resolved"], str(path.resolve()))
            self.assertEqual(phys["size"], path.stat().st_size)
            self.assertIsNotNone(phys["changed"])
            missing = physical_file({"DD_HOST_FILE": str(Path(tmp) / "nope.toml")})
            self.assertFalse(missing["exists"])
            self.assertIsNone(missing["size"])
            self.assertIsNone(missing["changed"])

    def test_output_dir_prefers_the_named_output_folder(self):
        host = {"comfy": {"root": "/srv/comfy", "output": "/srv/shared/output"}}
        self.assertEqual(output_dir(host), Path("/srv/shared/output"))

    def test_output_dir_falls_back_to_the_root(self):
        self.assertEqual(output_dir({"comfy": {"root": "/srv/comfy"}}),
                         Path("/srv/comfy") / "output")

    def test_output_dir_stands_beside_an_explicit_models_folder(self):
        # Comfy Desktop's shape: the server is launched at the shared
        # folder's models/ and output/ together, while root names the
        # install folder — its own output/ is a fossil nothing writes
        # to, so the models sibling is the folder the run clears.
        host = {"comfy": {"root": "/srv/ComfyUI-Installs/ComfyUI",
                          "models": "/srv/ComfyUI-Shared/models"}}
        self.assertEqual(output_dir(host), Path("/srv/ComfyUI-Shared") / "output")

    def test_output_dir_names_nothing_when_the_host_file_does_not(self):
        self.assertIsNone(output_dir({"comfy": {}}))
        self.assertIsNone(output_dir({}))

    def test_weight_identity_reads_the_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "w.safetensors"
            header = {"a": {"dtype": "BF16", "shape": [1], "data_offsets": [0, 2]},
                      "b": {"dtype": "F32", "shape": [1], "data_offsets": [2, 6]},
                      "__metadata__": {"format": "pt"}}
            raw = json.dumps(header).encode("utf-8")
            path.write_bytes(struct.pack("<Q", len(raw)) + raw + b"\0" * 6)
            ident = weight_identity(path)
            self.assertEqual(ident["size"], path.stat().st_size)
            self.assertEqual(ident["tensors"], 2)
            self.assertEqual(ident["dtypes"], ["BF16", "F32"])
            plain = Path(tmp) / "w.ckpt"
            plain.write_bytes(b"12345")
            self.assertEqual(weight_identity(plain), {"size": 5})
            self.assertIsNone(weight_identity(Path(tmp) / "gone.safetensors"))

    def test_weight_identity_refuses_a_header_that_does_not_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "w.safetensors"
            path.write_bytes(b"not a safetensors file at all")
            with self.assertRaisesRegex(ValueError, "does not read as one"):
                weight_identity(path)

    def test_no_other_module_restates_the_service_addresses(self):
        from depthdriver import PKG_DIR
        from depthdriver.config import host as host_mod

        own = Path(host_mod.__file__).resolve()
        offenders = []
        for path in sorted(PKG_DIR.rglob("*.py")):
            if path.resolve() == own:
                continue
            text = path.read_text(encoding="utf-8")
            # The host file's own service addresses. Ollama's address is
            # not among them: since the [ollama] section retired (issue
            # #3139) it is the ComfyUI client's own default, and the
            # client is its one source — no host address stands there
            # for this guard to keep single.
            for url in ("http://127.0.0.1:8188",):
                if url in text:
                    offenders.append(f"{path.relative_to(PKG_DIR)} restates {url}")
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
