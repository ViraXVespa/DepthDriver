"""Split out of smoke/cases.py (issue #961): the case record itself — the `Case` dataclass, the declarations reader, the fingerprint hashing and the fixture material the builders share."""
from __future__ import annotations

import hashlib
import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from depthdriver import PKG_DIR, shared, yamlio
from depthdriver import shipcatalog as catalog
from depthdriver.smoke import fixtures

DECL_FILE = PKG_DIR / "catalog" / "smoke.yaml"
SEED = 4242


@dataclass
class Case:
    id: str                      # workflow:<id>, action:<name>, a territory
                                 # case's action:<name>@<type>/<step>, an
                                 # op case's op:<op-id>[@<brick>], or a
                                 # command case's command:<command>
    kind: str                    # "workflow" | "action" | "op" | "command"
    label: str
    workflows: tuple[str, ...]   # catalog workflow ids the case exercises
    models: tuple[str, ...]      # weight files the case loads
    judge: str                   # a judge key judgeid knows ("video" = existence only, unjudged)
    color: bool = True           # colour expected in the output (the saturation floor applies)
    skip: str | None = None      # declared untested, with the reason coverage shows
    run: dict = field(default_factory=dict)
    base: str | None = None      # the base model/checkpoint among `models`, when one is known
                                 # (the catalog lists it first); the scheduler groups on it
    fingerprint: str = ""
    parts: dict = field(default_factory=dict)  # the fingerprint's payload, by part name:
                                 # what the fingerprint is made of, kept so a run can record
                                 # it and `dd smoke --why` can name the part that changed
    scenario: str = ""           # what the case tests, in plain words, for the VL review
                                 # (see the scenario tables above); fingerprinted for
                                 # the cases the review reads (issue #935)
    purpose: str = ""            # what the case proves, in plain words, for the person
                                 # reviewing its result (see the purpose table above);
                                 # never fingerprinted — no judge reads it


def declarations() -> dict:
    if not DECL_FILE.is_file():
        return {"workflows": {}, "actions": [], "ops": [], "commands": []}
    doc = yamlio.load(DECL_FILE) or {}
    if not isinstance(doc, dict):
        raise ValueError(f"{DECL_FILE.name}: the smoke declarations must be a mapping")
    return {"workflows": dict(doc.get("workflows") or {}),
            "actions": list(doc.get("actions") or []),
            "ops": list(doc.get("ops") or []),
            "commands": list(doc.get("commands") or [])}


def _hash(payload: object) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def _file_hash(path: Path | None) -> str:
    if path is None or not path.is_file():
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _fixture_content_hash(path: Path | None) -> str:
    """The hash of one rendered fixture's *content*, in the form the
    fingerprint needs: the same on every platform that renders the
    same fixture. A written file's bytes are not that form (issue
    #2131, proven both ways there): a PNG's deflate stream differs
    between the zlib builds the platforms' Pillow wheels carry, though
    the decoded pixels are byte-identical, and a text file written in
    text mode picks up the writing platform's newline. So a picture
    hashes as its decoded pixels with mode and size (the pixel/content
    identity of issue #2111), a text fixture as its text with newlines
    normalized to LF, and any other fixture — the GLB meshes, whose
    bytes the repo's own writer assembles from little-endian arrays
    with no platform encoder or text-mode write in between — as its
    bytes, which there are the content."""
    if path is None or not path.is_file():
        return "missing"
    suffix = path.suffix.lower()
    if suffix == ".png":
        from PIL import Image

        with Image.open(path) as im:
            im.load()
            digest = hashlib.sha256()
            digest.update(
                f"image {im.mode} {im.size[0]}x{im.size[1]}\n".encode("utf-8"))
            digest.update(im.tobytes())
            return digest.hexdigest()[:16]
    if suffix == ".json":
        text = path.read_bytes().decode("utf-8")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        return hashlib.sha256(("text\n" + text).encode("utf-8")).hexdigest()[:16]
    return _file_hash(path)


class _FixtureMaterial:
    """The drawn fixture material the cases feed, rendered on first ask
    and hashed. A fixture's *name* was always part of a case's definition,
    but its drawn content was not — redraw the test card and every case
    feeding it kept a fresh pass on a picture it never saw (issue #346).
    The drawings are deterministic (fixtures.py), so the hash is a fact
    about the drawing, not about the moment it was rendered: the same
    fixture renders to the same *content* in any process, on any
    platform — while the bytes of the file it was written to are a
    fact about the writing platform's encoder and newline, not about
    the drawing (issue #2131), so the hash is taken over the content
    (see _fixture_content_hash). Rendering is per fixture and on
    demand — a case that feeds nothing renders nothing, and one
    derivation renders each fixture it needs at most once."""

    def __init__(self) -> None:
        self._folder: tempfile.TemporaryDirectory | None = None
        self._hashes: dict[str, str] = {}

    def hash(self, name: str) -> str:
        if name not in self._hashes:
            if self._folder is None:
                self._folder = tempfile.TemporaryDirectory()
            path = fixtures.write_fixture(name, Path(self._folder.name))
            self._hashes[name] = _fixture_content_hash(path)
        return self._hashes[name]

    def hashes(self, names) -> dict[str, str]:
        return {name: self.hash(name) for name in dict.fromkeys(names)}

    def close(self) -> None:
        if self._folder is not None:
            self._folder.cleanup()
            self._folder = None


def _fixture_hashes(material: _FixtureMaterial | None, names) -> dict[str, str]:
    """The fixture-material component of one case's fingerprint: the
    hashes of the fixtures it feeds, by name. A derivation passes one
    shared material; a case built on its own renders just its own."""
    if material is not None:
        return material.hashes(names)
    fresh = _FixtureMaterial()
    try:
        return fresh.hashes(names)
    finally:
        fresh.close()
