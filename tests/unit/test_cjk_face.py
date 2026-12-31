"""The typesetter's CJK face as an optional download (issue
#3197): the pinned record, the download home in the host-file
idiom, the standing read, and the fetch act's discipline —
a download that does not match the pin is not kept, and a
file standing at the home that is not the pinned face is
never silently overwritten. The fetch tests run against a
stub opener and a test payload with its own pin; the real
face's verified standing is read where this machine has
taken the download, through the product's own override.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import URLError

from depthdriver.style import cjk_face
from depthdriver.style import cli as style_cli

_MACHINE_ENV = {k: v for k, v in os.environ.items()
                if k not in ("DD_HOST_FILE", "DD_CJK_FACE_FILE")}
_MACHINE_FACE = cjk_face.face_path(_MACHINE_ENV)


class _Resp:
    def __init__(self, data: bytes):
        self._buf = io.BytesIO(data)

    def __enter__(self):
        return self._buf

    def __exit__(self, *exc):
        return False


def _opener_for(mapping: dict):
    def opener(req, timeout=None):
        return _Resp(mapping[req.full_url])
    return opener


class TheHome(unittest.TestCase):
    def test_the_override_names_the_file(self):
        env = {"DD_CJK_FACE_FILE": "/somewhere/face.otf"}
        self.assertEqual(cjk_face.face_path(env),
                         Path("/somewhere/face.otf"))

    def test_the_default_home_stands_beside_the_host_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"DD_HOST_FILE": str(Path(tmp) / "host.toml")}
            self.assertEqual(
                cjk_face.face_path(env),
                Path(tmp) / "fonts" / cjk_face.FACE_FILE)


class TheStanding(unittest.TestCase):
    def test_an_absent_face_stands_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"DD_CJK_FACE_FILE": str(Path(tmp) / "face.otf")}
            standing = cjk_face.face_standing(env)
            self.assertFalse(standing["stands"])
            self.assertFalse(standing["verified"])

    def test_a_wrong_file_stands_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "face.otf"
            dest.write_bytes(b"not the pinned face")
            env = {"DD_CJK_FACE_FILE": str(dest)}
            standing = cjk_face.face_standing(env)
            self.assertTrue(standing["stands"])
            self.assertFalse(standing["verified"])

    @unittest.skipUnless(
        _MACHINE_FACE.is_file(),
        "the CJK face stands downloaded on this machine "
        "(dd style fetch-face)")
    def test_the_downloaded_face_stands_verified(self):
        env = {"DD_CJK_FACE_FILE": str(_MACHINE_FACE)}
        standing = cjk_face.face_standing(env)
        self.assertTrue(standing["stands"])
        self.assertTrue(standing["verified"])


class TheFetch(unittest.TestCase):
    PAYLOAD = b"a small stand-in for the face's bytes"
    LICENCE = b"the licence text"

    def _pin(self):
        return {"url": "https://example.invalid/face.otf",
                "size": len(self.PAYLOAD),
                "sha256": hashlib.sha256(self.PAYLOAD).hexdigest(),
                "licence_url": "https://example.invalid/LICENSE"}

    def _opener(self):
        return _opener_for(
            {"https://example.invalid/face.otf": self.PAYLOAD,
             "https://example.invalid/LICENSE": self.LICENCE})

    def test_the_fetch_places_the_verified_face_and_its_licence(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "fonts" / "face.otf"
            env = {"DD_CJK_FACE_FILE": str(dest)}
            said = []
            out = cjk_face.fetch_face(env=env, opener=self._opener(),
                                      say=said.append, **self._pin())
            self.assertEqual(out, dest)
            self.assertEqual(dest.read_bytes(), self.PAYLOAD)
            self.assertEqual(
                (dest.parent / cjk_face.LICENCE_FILE).read_bytes(),
                self.LICENCE)
            self.assertFalse(
                dest.with_name(dest.name + ".part").exists())

    def test_a_download_off_the_pin_is_not_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "face.otf"
            env = {"DD_CJK_FACE_FILE": str(dest)}
            pin = self._pin()
            pin["sha256"] = "0" * 64
            with self.assertRaises(URLError):
                cjk_face.fetch_face(env=env, opener=self._opener(),
                                    say=lambda line: None, **pin)
            self.assertFalse(dest.exists())
            self.assertFalse(
                dest.with_name(dest.name + ".part").exists())

    def test_a_standing_wrong_file_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "face.otf"
            dest.write_bytes(b"some other file")
            env = {"DD_CJK_FACE_FILE": str(dest)}
            with self.assertRaises(URLError):
                cjk_face.fetch_face(env=env, opener=self._opener(),
                                    say=lambda line: None)
            self.assertEqual(dest.read_bytes(), b"some other file")


class TheCommandSurface(unittest.TestCase):
    def test_fetch_face_parses_to_its_act(self):
        parser = argparse.ArgumentParser()
        style_cli.add_parser(parser.add_subparsers(required=True))
        args = parser.parse_args(["style", "fetch-face"])
        self.assertIs(args.fn, style_cli._cmd_fetch_face)


if __name__ == "__main__":
    unittest.main()
