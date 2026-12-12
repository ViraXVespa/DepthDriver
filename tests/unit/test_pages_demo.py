"""The GitHub Pages demo build: structure, snapshot, shim, and determinism.

Builds the demo into a temp dir with tools/build_pages_demo.py and checks what
lands there: the studio's static files, the demo shim answering the API, the
snapshot of the minigame fixture, the patched fileUrl (pictures load as plain
static files, since <img> srcs are not fetch calls the shim could answer), and
that two builds are byte-identical (no timestamps, ids, or mtimes leak in) —
including a build on a named host, whose builder name must not leak in either.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BUILD = REPO / "tools" / "build_pages_demo.py"
SHIM = REPO / "tools" / "pages_demo" / "demo-api.js"
GAME = REPO / "tests" / "fixtures" / "minigame"

_spec = importlib.util.spec_from_file_location("build_pages_demo", BUILD)
builder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(builder)


class PagesDemoTest(unittest.TestCase):
    # The demo build is a subprocess run of some seconds, and every test in
    # this class only reads the built tree (the two build-comparison tests
    # build their own extra copies), so it is built once per class instead
    # of once per test (F-006).
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="pages-demo-")
        cls.out = Path(cls.tmp.name) / "demo"
        cls.build(cls.out)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    @staticmethod
    def build(out: Path, env: dict | None = None) -> None:
        subprocess.run(
            [sys.executable, str(BUILD), "--out", str(out), "--game", str(GAME)],
            cwd=REPO, check=True, capture_output=True, text=True, env=env,
        )

    def host_env(self, name: str | None) -> dict:
        """The build env with the host file pinned: a [me] name when `name`
        is given, an empty host file when it is not — never the ambient
        machine's host file or DD_ME_NAME, which is what CI runs under."""
        host = Path(self.tmp.name) / ("host-named.toml" if name else "host-empty.toml")
        host.write_text(f'[me]\nname = "{name}"\n' if name else "", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "DD_ME_NAME"}
        env["DD_HOST_FILE"] = str(host)
        return env

    def test_output_structure(self) -> None:
        self.assertTrue((self.out / "index.html").is_file())
        self.assertTrue((self.out / "studio.css").is_file())
        self.assertTrue((self.out / "js" / "app.js").is_file())
        self.assertTrue((self.out / "js" / "demo-api.js").is_file())
        self.assertTrue((self.out / "demo-data.json").is_file())
        self.assertTrue((self.out / "files").is_dir())
        self.assertTrue(any((self.out / "files").iterdir()), "no demo files copied")
        index = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="js/demo-api.js"', index, "shim not injected into index.html")
        shim = (self.out / "js" / "demo-api.js").read_text(encoding="utf-8")
        self.assertEqual(shim, SHIM.read_text(encoding="utf-8"), "shim differs from the source")

    def test_snapshot(self) -> None:
        data = json.loads((self.out / "demo-data.json").read_text(encoding="utf-8"))
        self.assertTrue(data["info"]["simulated"], "snapshot is not a practice-mode snapshot")
        self.assertEqual(
            {s["id"] for s in data["subjects"]},
            {"sim-hero", "sim-slime", "sim-coin", "sim-lore"},
        )
        hero = data["shows"]["sim-hero"]
        self.assertEqual(hero["subject"]["name"], "Sim Hero")
        self.assertTrue(hero["stills"], "hero has no picture in the snapshot")
        self.assertTrue(data["feedback"], "no feedback reports in the snapshot")
        self.assertGreater(data["verify"]["total"], 0, "verify is empty in the snapshot")
        self.assertGreater(data["smoke"]["total"], 0, "smoke is empty in the snapshot")
        self.assertEqual(data["smoke"]["covered"], 0, "practice snapshot claims a real smoke run")

    def test_file_url_patched(self) -> None:
        api_js = (self.out / "js" / "api.js").read_text(encoding="utf-8")
        self.assertIn("demo build: static files, no server", api_js)
        self.assertNotIn("/api/studio/file?path=", api_js)

    def test_named_host_builds_the_same_snapshot(self) -> None:
        # A local rebuild on a machine whose host file names its builder must
        # produce the identical snapshot to a nameless build: the name is
        # written onto records as `updated_by` (and could ride `by`,
        # `seen_by`, `me`), and the demo scrubber — not worker vigilance —
        # is the guard that keeps it out of the committed demo (#670).
        name = "Named Host Person"
        nameless = Path(self.tmp.name) / "demo-nameless"
        named = Path(self.tmp.name) / "demo-named"
        self.build(nameless, env=self.host_env(None))
        self.build(named, env=self.host_env(name))
        named_bytes = (named / "demo-data.json").read_bytes()
        self.assertEqual(
            (nameless / "demo-data.json").read_bytes(), named_bytes,
            "a named host's snapshot differs from a nameless one",
        )
        self.assertNotIn(name.encode(), named_bytes, "the builder's name leaked into the snapshot")
        mine = sorted(p.name for p in (nameless / "files").iterdir())
        theirs = sorted(p.name for p in (named / "files").iterdir())
        self.assertEqual(mine, theirs, "demo files differ between nameless and named builds")
        for fname in mine:
            self.assertEqual(
                (nameless / "files" / fname).read_bytes(),
                (named / "files" / fname).read_bytes(),
                f"files/{fname} differs between nameless and named builds",
            )

    def test_two_builds_identical(self) -> None:
        other = Path(self.tmp.name) / "demo2"
        self.build(other)
        for name in ("demo-data.json",):
            self.assertEqual(
                (self.out / name).read_bytes(), (other / name).read_bytes(),
                f"{name} differs between builds",
            )
        mine = sorted(p.name for p in (self.out / "files").iterdir())
        theirs = sorted(p.name for p in (other / "files").iterdir())
        self.assertEqual(mine, theirs, "demo files differ between builds")
        for name in mine:
            self.assertEqual(
                (self.out / "files" / name).read_bytes(),
                (other / "files" / name).read_bytes(),
                f"files/{name} differs between builds",
            )


class DemoFilesTest(unittest.TestCase):
    """The snapshot's picture copy: one output name per source picture.

    Two different pictures that share a file name must not silently become
    one in the published demo (issue #1403) — the basename collapse this
    class pins against."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="demo-files-")
        root = Path(self.tmp.name)
        self.game = root / "game"
        self.files = root / "out" / "files"
        self.files.mkdir(parents=True)
        self.sink = builder.DemoFiles(self.game, self.files)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def plant(self, rel: str, data: bytes) -> None:
        path = self.game / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def test_same_basename_distinct_sources_get_distinct_names(self) -> None:
        self.plant("hero/pic.png", b"hero picture")
        self.plant("slime/pic.png", b"slime picture")
        first = self.sink.put("hero/pic.png")
        second = self.sink.put("slime/pic.png")
        self.assertEqual(first, "files/pic.png")
        self.assertEqual(second, "files/pic-2.png")
        self.assertEqual((self.files / "pic.png").read_bytes(), b"hero picture")
        self.assertEqual((self.files / "pic-2.png").read_bytes(), b"slime picture")

    def test_same_source_twice_keeps_one_name(self) -> None:
        self.plant("hero/pic.png", b"hero picture")
        self.assertEqual(self.sink.put("hero/pic.png"), "files/pic.png")
        self.assertEqual(self.sink.put("hero/pic.png"), "files/pic.png")
        self.assertEqual([p.name for p in self.files.iterdir()], ["pic.png"])

    def test_numbered_name_never_clobbers_a_real_file_of_that_name(self) -> None:
        self.plant("hero/pic.png", b"hero picture")
        self.plant("props/pic-2.png", b"the real pic-2")
        self.plant("slime/pic.png", b"slime picture")
        self.assertEqual(self.sink.put("hero/pic.png"), "files/pic.png")
        self.assertEqual(self.sink.put("props/pic-2.png"), "files/pic-2.png")
        self.assertEqual(self.sink.put("slime/pic.png"), "files/pic-3.png")
        self.assertEqual((self.files / "pic-2.png").read_bytes(), b"the real pic-2")
        self.assertEqual((self.files / "pic-3.png").read_bytes(), b"slime picture")

    def test_missing_source_is_none_and_copies_nothing(self) -> None:
        self.assertIsNone(self.sink.put("hero/absent.png"))
        self.assertEqual(list(self.files.iterdir()), [])

    def test_a_pool_name_already_taken_by_a_snapshot_is_refused(self) -> None:
        self.plant("hero/body.glb", b"the real body")
        self.assertEqual(self.sink.put("hero/body.glb"), "files/body.glb")
        with self.assertRaises(RuntimeError) as cm:
            self.sink.reserve("body.glb")
        self.assertIn("body.glb", str(cm.exception))
        self.assertEqual((self.files / "body.glb").read_bytes(), b"the real body")

    def test_reserve_claims_a_free_name(self) -> None:
        dest = self.sink.reserve("sound.wav")
        self.assertEqual(dest, self.files / "sound.wav")
        self.plant("hero/sound.wav", b"real wav")
        self.assertEqual(self.sink.put("hero/sound.wav"), "files/sound-2.wav")
        self.assertFalse(dest.exists(), "reserving a name does not write the file")


class ScrubCoverage(unittest.TestCase):
    """The scrubber's coverage is the key list plus the builder's name itself.

    A snapshot field added after the key list was written must not be able
    to carry the builder's name out as its whole value (issue #979). The
    named-host build test covers whatever the current snapshot emits; this
    class covers a field the build does not emit yet."""

    NAME = "Named Host Person"

    def test_a_new_key_cannot_carry_the_builder_name(self) -> None:
        raw = {
            "by": self.NAME,
            "seen_by": self.NAME,
            "me": self.NAME,
            "updated_by": self.NAME,
            "at": "2026-12-12T01:02",
            "mtime": 123,
            "note": "a sword",
            "operator": self.NAME,
            "nested": {"author": self.NAME, "title": "Sim Hero",
                       "hosts": [self.NAME, "Sim Slime"]},
            "prose": f"drawn for {self.NAME} yesterday",
        }
        out = builder.scrub(raw, self.NAME)
        self.assertIsNone(out["by"])
        self.assertIsNone(out["seen_by"])
        self.assertIsNone(out["me"])
        self.assertNotIn("updated_by", out)
        self.assertEqual(out["at"], builder.FIXED_TIME)
        self.assertEqual(out["mtime"], 0)
        self.assertEqual(out["note"], "a sword")
        self.assertIsNone(out["operator"])
        self.assertIsNone(out["nested"]["author"])
        self.assertEqual(out["nested"]["title"], "Sim Hero")
        self.assertEqual(out["nested"]["hosts"], [None, "Sim Slime"])
        self.assertIn(self.NAME, out["prose"])
        planted = json.dumps(out)
        # The prose mention is the only surviving copy. Drop it and the
        # name is gone from every other field, including ones not listed
        # as identity keys.
        self.assertNotIn(self.NAME, planted.replace(out["prose"], ""))

    def test_key_rules_still_apply_when_no_builder_is_named(self) -> None:
        raw = {"operator": self.NAME, "by": self.NAME, "updated_by": "x",
               "at": "2026-12-12T01:02"}
        out = builder.scrub(raw, "")
        self.assertEqual(out["operator"], self.NAME)
        self.assertIsNone(out["by"])
        self.assertNotIn("updated_by", out)
        self.assertEqual(out["at"], builder.FIXED_TIME)

    def test_the_default_reads_the_host_file(self) -> None:
        host = Path(tempfile.mkdtemp(prefix="scrub-host-")) / "host.toml"
        host.write_text(f'[me]\nname = "{self.NAME}"\n', encoding="utf-8")
        previous = os.environ.get("DD_HOST_FILE")
        me = os.environ.pop("DD_ME_NAME", None)
        os.environ["DD_HOST_FILE"] = str(host)
        try:
            out = builder.scrub({"operator": self.NAME, "title": "Sim Hero"})
        finally:
            if previous is None:
                os.environ.pop("DD_HOST_FILE", None)
            else:
                os.environ["DD_HOST_FILE"] = previous
            if me is not None:
                os.environ["DD_ME_NAME"] = me
            host.unlink(missing_ok=True)
            host.parent.rmdir()
        self.assertIsNone(out["operator"])
        self.assertEqual(out["title"], "Sim Hero")


if __name__ == "__main__":
    unittest.main()
