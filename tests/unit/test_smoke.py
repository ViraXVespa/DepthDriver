"""The live smoke system, offline: case derivation from the catalogs, the
verdicts (including the founding failure — a saturation-0 picture must fail),
the ledger, staleness and coverage, the model-aware scheduling, and whole
case runs against a fake ComfyUI in the studio tests' style. No test here
touches a real server; the live runs are Vira's `dd smoke` sweeps."""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

from tests.helpers import TempDirCase

from depthdriver.comfy.client import ComfyCancelled
from depthdriver.smoke import arbitrate as arbitrate_mod
from depthdriver.smoke import artifacts as artifacts_mod
from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import coverage as coverage_mod
from depthdriver.smoke import expects as expects_mod
from depthdriver.smoke import fixtures, judgeid, ledger as ledger_mod
from depthdriver.smoke import media as media_mod
from depthdriver.smoke import notes as notes_mod
from depthdriver.smoke import review as review_mod
from depthdriver.smoke import runner as runner_mod
from depthdriver.smoke import schedule as schedule_mod
from depthdriver.smoke import verdicts
from depthdriver.smoke import watch as watch_mod
from depthdriver.smoke import cli as cli_mod
from depthdriver.smoke.cli import select


def _checker(path: Path, size=(256, 256), a=(220, 30, 30), b=(20, 180, 80)) -> Path:
    """A vivid checkerboard: saturated and non-blank, so it passes the picture
    judge. (It does NOT pass the seam judge — its inside steps are mostly zero,
    which is exactly what the seam score compares the wrap against.)"""
    im = Image.new("RGB", size, a)
    px = im.load()
    cell = max(1, size[0] // 8)
    for y in range(size[1]):
        for x in range(size[0]):
            if (x // cell + y // cell) % 2:
                px[x, y] = b
    im.save(path)
    return path


def _periodic(path: Path, size=(256, 256)) -> Path:
    """A smooth pattern that repeats with period exactly the picture size, so
    it tiles with no seam; vivid everywhere, so it passes every picture judge."""
    import numpy as np

    w, h = size
    x = np.linspace(0, 2 * np.pi, w, endpoint=False)[None, :]
    y = np.linspace(0, 2 * np.pi, h, endpoint=False)[:, None]
    img = np.stack([np.broadcast_to(128 + 110 * np.sin(x), (h, w)),
                    np.broadcast_to(128 + 110 * np.sin(y), (h, w)),
                    128 + 110 * np.cos(x + y)], axis=-1)
    Image.fromarray(img.astype(np.uint8), "RGB").save(path)
    return path


def _figure_strip(path: Path, size, frames: int) -> Path:
    """A drawn animation strip at the asked size: the same standing
    figure in every cell (accent scarf, feet on one ground line), its
    arm swinging between frames and the whole figure lifted a few
    pixels in some — so a strip ask gets a strip the anim judge can
    pass, and a handler's alignment step has something to align."""
    w, h = size
    cell = w // frames
    sx, sy = cell / 256.0, h / 256.0
    im = Image.new("RGB", size, (210, 210, 205))
    d = ImageDraw.Draw(im)
    for i in range(frames):
        ox = i * cell
        lift = (i % 3) * 8            # unit px the whole figure floats by
        dy = (0, 12, 24, 12)[i % 4]   # unit px the arm swings by

        def box(x0, y0, x1, y1):
            return [ox + x0 * sx, (y0 - lift) * sy, ox + x1 * sx, (y1 - lift) * sy]

        d.ellipse(box(108, 12, 148, 52), fill=(200, 160, 120))
        d.rectangle(box(96, 52, 160, 140), fill=(40, 50, 120))
        d.rectangle(box(96, 52, 160, 72), fill=(205, 35, 35))
        d.rectangle(box(160, 60 + dy, 236, 84 + dy), fill=(200, 160, 120))
        d.rectangle(box(100, 140, 120, 212), fill=(60, 60, 60))
        d.rectangle(box(136, 140, 156, 212), fill=(60, 60, 60))
        d.rectangle(box(96, 212, 124, 224), fill=(20, 20, 20))
        d.rectangle(box(132, 212, 160, 224), fill=(20, 20, 20))
    im.save(path)
    return path


def _strip_ask(graph) -> int | None:
    """The frame count a queued graph asks for, when it asks for a
    strip: the frames words the handlers compose ("one horizontal strip
    of N animation frames") name the ask in the graph's prompt text."""
    import re

    m = re.search(r"strip of (\d+) animation frames", json.dumps(graph))
    return int(m.group(1)) if m else None


def _edit_ask(graph) -> bool:
    """Whether a queued graph carries the edit cases' instruction —
    the ask names the change in the graph's prompt text."""
    return "Change the blue circle to a yellow circle" in json.dumps(graph)


def _edited_card(path: Path, *, size: tuple[int, int]) -> None:
    """The card with the edit made — the honest answer to the edit
    ask: the fixture card at the asked size with its circle painted
    the card's own yellow, everything else untouched."""
    fixtures.card(path, size[0])
    im = Image.open(path).convert("RGB")
    sx, sy = size[0] // 256, size[1] // 256
    ImageDraw.Draw(im).ellipse([140 * sx, 30 * sy, 235 * sx, 125 * sy],
                               fill=fixtures.CARD_REGION_RGB["triangle"])
    im.save(path)


def _tone_wav(path: Path) -> Path:
    """A real, decodable sound: half a second of a low sine tone in a WAV,
    so an audio save is a sound file with plausible bytes, not a stub."""
    import math
    import wave

    rate = 22050
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = b"".join(
            int(12000 * math.sin(2 * math.pi * 220 * i / rate)).to_bytes(2, "little", signed=True)
            for i in range(rate // 2))
        w.writeframes(frames)
    return path


def _content_wav(path: Path, seconds: float = 2.0) -> Path:
    """A made sound, not a test tone: a rising sweep whose level
    breathes, with three low thuds across its length — the shape a
    real cue has (events, variation, a spread spectrum), so the audio
    judge reads the fake's save as the content-bearing sound it
    stands in for (a pure tone is precisely the hollow shape that
    judge now fails, issue #923). Deterministic: the same length
    makes the same file."""
    import math
    import wave

    rate = 22050
    frames = bytearray()
    for i in range(max(1, int(rate * seconds))):
        t = i / rate
        frac = t / seconds if seconds else 0.0
        phase = 2 * math.pi * (120 * t + 390 * t * frac)
        level = 0.32 * (0.7 + 0.3 * math.sin(2 * math.pi * 0.7 * t))
        sample = level * math.sin(phase)
        for at in (0.15, 0.5, 0.85):
            dt = t - at * seconds
            if 0.0 <= dt < 0.18:
                sample += 0.45 * math.sin(2 * math.pi * 68 * dt) * (1.0 - dt / 0.18) ** 2
        frames += int(max(-1.0, min(1.0, sample)) * 12000).to_bytes(2, "little", signed=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


class FakeComfy:
    """A ComfyUI that answers at once: uploads pass through, every run saves a
    vivid checkerboard at the size the graph asked for (a real .glb for mesh
    saves, a real WAV for audio saves, a drawn figure strip for a strip ask),
    the queue is always empty and the card always half free."""

    def __init__(self, mesh_path: Path):
        self.queued: list[dict] = []
        self.uploaded: list[str] = []
        self.uploaded_paths: dict[str, Path] = {}
        self.runs = 0
        self._size = (64, 64)
        self._seconds = 2.0
        self._mesh_path = mesh_path

    def upload(self, path):
        self.uploaded.append(Path(path).name)
        self.uploaded_paths[Path(path).name] = Path(path)
        return Path(path).name

    def queue(self, graph):
        self.queued.append(graph)
        for node in graph.values():
            ins = node.get("inputs") or {}
            if isinstance(ins.get("width"), int) and isinstance(ins.get("height"), int):
                self._size = (ins["width"], ins["height"])
                break
        for node in graph.values():
            ins = node.get("inputs") or {}
            for key in ("seconds", "seconds_total", "duration"):
                value = ins.get(key)
                if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
                    self._seconds = max(self._seconds, float(value))
        return f"prompt-{len(self.queued)}"

    def wait(self, prompt_id, timeout=1200, poll=5, cancelled=None):
        return {"prompt_id": prompt_id, "outputs": {}}

    def save_all(self, item, folder, keys=("images",)):
        folder.mkdir(parents=True, exist_ok=True)
        self.runs += 1
        if "3d" in keys:
            path = folder / f"fake-{self.runs}.glb"
            path.write_bytes(self._mesh_path.read_bytes())
            return [path]
        if "audio" in keys:
            return [_content_wav(folder / f"fake-{self.runs}.wav", seconds=self._seconds)]
        path = folder / f"fake-{self.runs}.png"
        if self.queued and _edit_ask(self.queued[-1]):
            # An edit ask gets the edit, made: the card judge reads the
            # output against the changed card, and a checkerboard is
            # not an edit (issue #1068). The output follows the input
            # card's size, as the real editors' does.
            card = next(p for n, p in self.uploaded_paths.items()
                        if n.startswith("card"))
            with Image.open(card) as im:
                _edited_card(path, size=im.size)
            return [path]
        strip = _strip_ask(self.queued[-1]) if self.queued else None
        if strip:
            # A strip ask gets a strip: the periodic texture is a
            # texture in every frame, which the strip judges rightly
            # fail — the fake must draw figures to be judged honestly.
            _figure_strip(path, size=self._size, frames=strip)
        else:
            _periodic(path, size=self._size)
        return [path]

    def queue_depth(self):
        return 0

    def device_vram(self):
        return (16 * 1024 ** 3, 8 * 1024 ** 3)


class DerivationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = cases_mod.derive_cases()
        cls.by_id = {c.id: c for c in cls.cases}

    def test_every_saved_workflow_has_a_case(self):
        from depthdriver import shared
        from depthdriver.core import catalog

        for w in catalog.workflows():
            cid = f"workflow:{w['id']}"
            if w.get("file") and (shared("workflows") / w["file"]).is_file():
                self.assertIn(cid, self.by_id, cid)
            else:
                self.assertNotIn(cid, self.by_id, cid)

    def test_setups_run_on_the_cases_own_step(self):
        """A case's setups run after the runner's walk to the case's own
        step, and the walk finishes every earlier step — so a setup that
        names another step posts its job to an approved (locked) step
        and is refused (409), the self-conflict #464 fixed in i2v: the
        case declares no setup at all, because the walk already leaves
        the approved front still its handler seeds from. Every case's
        setups must name the case's own step. action:cutout carried the
        identical setup and stood as the one known exception while #472
        was open; it is fixed — its setup is gone, there are no
        exceptions left, and derivation itself now refuses an off-step
        setup (cases.py), so the next case written that way fails at
        derivation instead of 200+ seconds into a live run."""
        for case in self.cases:
            if case.kind != "action":
                continue
            for setup in case.run["setup"]:
                self.assertEqual(setup.get("step") or case.run["step"],
                                 case.run["step"], case.id)
        self.assertEqual(self.by_id["action:i2v"].run["setup"], [])
        self.assertEqual(self.by_id["action:cutout"].run["setup"], [])

    def test_declared_size_and_skip(self):
        self.assertEqual(self.by_id["workflow:tile-seamless"].run["size"], (256, 256))
        # The full-size Qwen cases carried a skip until 2026-12-07, when a real
        # measurement put both peaks on the 16 GB card (15,485 / 15,790 MiB);
        # they are ordinary cases in the rotation now.
        self.assertIsNone(self.by_id["workflow:qwen-bf16"].skip)
        self.assertIsNone(self.by_id["workflow:qwen-bf16-edit"].skip)

    def test_picture_cases_carry_concrete_prompts(self):
        """Every workflow case whose workflow takes a prompt carries the
        case layer's concrete ask for its kind — one canonical still across
        models, an instruction tied to the fixture the other kinds receive,
        a sound ask for the audio kind, a motion ask for video, a texture
        ask for the tile, the part's name alone for segment. Kinds whose workflows have no prompt input (mesh,
        refine, denoise) carry none, and the review case keeps its question."""
        expect = {"still": cases_mod.STILL_PROMPT, "multi-ref-still": cases_mod.MULTI_REF_PROMPT,
                  "edit": cases_mod.EDIT_PROMPT, "inpaint": cases_mod.INPAINT_PROMPT,
                  "wang-tile": cases_mod.WANG_PROMPT, "review": cases_mod.REVIEW_ASK,
                  "tile": cases_mod.TILE_PROMPT, "audio": cases_mod.AUDIO_PROMPT,
                  "video": cases_mod.VIDEO_PROMPT, "segment": cases_mod.SEGMENT_PROMPT,
                  "mesh": None, "refine": None, "denoise": None}
        seen = set()
        for case in self.cases:
            if case.kind != "workflow":
                continue
            kind = case.run["driver_kind"]
            seen.add(kind)
            if kind == "frames":
                continue  # the two frames workflows ask differently; see below
            if case.workflows[0] in cases_mod.REPAINT_EDITS:
                continue  # the repaint edits describe the card; see below
            if case.workflows[0] == "krea2-turbo-edit":
                continue  # Krea's edit describes its target picture; see below
            if case.workflows[0] == "zimage-turbo":
                continue  # Z-Image's still describes its control figure; see below
            if case.workflows[0] in ("sdxl", "sd15", "sdxl-turbo"):
                continue  # the SD stills name their reference's shapes; see below
            if case.workflows[0] == "ace-step-1.5-turbo":
                continue  # ACE-Step's case asks for a piece of music; see below
            self.assertEqual(case.run["prompt"], expect[kind], case.id)
        self.assertEqual(seen, set(expect) | {"frames"})  # every kind is exercised by some case
        # The still's negative must not fight its white background.
        still = self.by_id["workflow:qwen-int8"]
        self.assertEqual(still.run["negative"], cases_mod.STILL_NEGATIVE)
        self.assertNotIn("white background", still.run["negative"])
        # The SD reference stills carry their own negative (issue #626):
        # the still's list minus the entries that negate the four shapes
        # their ask names.
        for wid in cases_mod.SD_REFERENCE_STILLS:
            sd = self.by_id[f"workflow:{wid}"]
            self.assertEqual(sd.run["negative"], cases_mod.SD_REFERENCE_NEGATIVE, wid)
            for word in ("extra subject", "crowd", "collage"):
                self.assertNotIn(word, sd.run["negative"], wid)

    def test_multi_ref_case_feeds_all_three_references(self):
        """The multi-ref still's case feeds the references its ask
        needs, in slot order — the silhouette first, the card second,
        the guide third — so a dropped reference visibly changes the result.
        (Before this, the case fed none and the saved graph had no
        reference inputs: the label was the only multi-reference thing
        about it. The third slot was wired from the start and fed from
        the currency pass on: production feeds a picture into every
        slot it has, and the ask enumerates the third reference the
        way it enumerates the first two.)"""
        case = self.by_id["workflow:klein-base-4b"]
        self.assertEqual(case.run["prompt"], cases_mod.MULTI_REF_PROMPT)
        self.assertEqual(case.run["pictures"], ["silhouette", "card", "guide"])
        # Krea's still joined the kind when its graph took the edit
        # file's reference wiring: same ask, same three references.
        case = self.by_id["workflow:krea2-turbo"]
        self.assertEqual(case.run["prompt"], cases_mod.MULTI_REF_PROMPT)
        self.assertEqual(case.run["pictures"], ["silhouette", "card", "guide"])

    def test_multi_ref_cases_state_their_purpose(self):
        """Each multi-reference case carries a purpose (issue #869):
        what it takes in, what it proves, and what would make its
        result wrong — so the person reviewing its result can judge it
        against an intent (Vira's flag: "I'm not sure what this test
        is supposed to accomplish/check"). Each statement names its
        own workflow's model, and neither is the other's text. The
        purpose is reader material, not run material: like the
        scenario, it is no part of the fingerprint, so rewording it
        cannot stale a run."""
        for wid, model in (("klein-base-4b", "Flux 2 Klein"), ("krea2-turbo", "Krea 2 Turbo")):
            case = self.by_id[f"workflow:{wid}"]
            self.assertTrue(case.purpose, wid)
            self.assertIn(model, case.purpose, wid)
            # What it takes in: the three reference pictures.
            self.assertIn("three", case.purpose, wid)
            self.assertIn("reference", case.purpose, wid)
            # What would make it wrong: the picture the words alone
            # could have produced, or a reference slot dropped.
            self.assertIn("words alone", case.purpose, wid)
            self.assertIn("dropped", case.purpose, wid)
            self.assertNotIn("purpose", case.parts, wid)
        self.assertNotEqual(self.by_id["workflow:klein-base-4b"].purpose,
                            self.by_id["workflow:krea2-turbo"].purpose)
        # Every workflow case states its purpose from the table now
        # (issue #1076 completed the pass this test began): no
        # workflow case is left with the field empty.
        for case in self.cases:
            if case.kind == "workflow":
                self.assertIn(case.workflows[0], cases_mod._WORKFLOW_PURPOSE, case.id)
                self.assertTrue(case.purpose, case.id)

    def test_multi_ref_texts_agree_on_the_three_slots(self):
        """The multi-ref cases' texts speak one slot vocabulary
        (issue #1075, the Cutter smoke sweep's S8): the slots are the
        silhouette, the card and the guide, in the order the case
        feeds them, and every text that names the slots uses those
        names — the ask, the kind scenario and each case's purpose.
        The ask names all three references it feeds, and what the
        third contributes (the figure keeping its outline and pose)
        is the same term the scenario's success definition uses. The
        sweep found the texts in three different accounts — the ask
        silent on the third reference, the scenario calling it a
        dark silhouette, the purposes calling it a guide drawing —
        in the two cases rebuilt to catch reference mishandling, so
        the agreement is pinned here, not just performed."""
        ask = cases_mod.MULTI_REF_PROMPT
        for ordinal in ("first reference", "second reference", "third reference"):
            self.assertIn(ordinal, ask)
        self.assertIn("outline and pose", ask)
        for wid in ("klein-base-4b", "krea2-turbo"):
            case = self.by_id[f"workflow:{wid}"]
            # The fed slot order is the vocabulary's order.
            self.assertEqual(case.run["pictures"], ["silhouette", "card", "guide"], wid)
            for text in (case.scenario, case.purpose):
                for name in ("silhouette", "card", "guide"):
                    self.assertIn(name, text, wid)
            # The scenario grades on the term the ask requests.
            self.assertIn("outline and pose", case.scenario, wid)
            self.assertIn("outline and pose", case.purpose, wid)

    def test_advertised_slots_are_fed_by_their_cases(self):
        """The catalogued capabilities the sweep found fed by no case
        (issue #1077, §S10): the SD repaint rows declare a second
        picture slot — IPAdapter steering — and the Flux 3 edit row
        declares three extra reference slots, but their cases fed
        only the card, so every run spliced the advertised chains
        out. The cases now feed them: the SD edits feed the card in
        both slots (the stills steer by the card), the Flux 3 edit
        feeds one distinct fixture per extra slot, and the texts name
        the feeds. Rows declaring no such slot (sd3-edit) and rows
        the issue does not name (klein-base-4b-edit) keep the feeds
        they already had."""
        card = {"sdxl-edit": "card1024", "sd15-edit": "card512"}
        for wid, fixture in card.items():
            case = self.by_id[f"workflow:{wid}"]
            self.assertEqual(case.run["pictures"], [fixture, fixture], wid)
            self.assertIn("IPAdapter", case.scenario, wid)
            self.assertIn("IPAdapter", case.purpose, wid)
        klein = self.by_id["workflow:flux3-klein-edit"]
        self.assertEqual(klein.run["pictures"],
                         ["card1024", "silhouette", "guide", "view_left"])
        for name in ("silhouette", "guide", "profile"):
            self.assertIn(name, klein.scenario)
            self.assertIn(name, klein.purpose)
        sd3 = self.by_id["workflow:sd3-edit"]
        self.assertEqual(sd3.run["pictures"], ["card1024"])
        self.assertNotIn("IPAdapter", sd3.scenario)
        base_edit = self.by_id["workflow:klein-base-4b-edit"]
        self.assertEqual(base_edit.run["pictures"], ["card1024"])

    def test_every_case_states_what_it_proves(self):
        """Every derived case carries a plain-words purpose (issue
        #1076, the Cutter smoke sweep's S9): what the case proves, in
        the register of the two multi-reference cases whose purposes
        began the pass. An action case's purpose is the case's own
        statement, never the catalog's `about` for the action — that
        text describes the feature, and the sweep caught it standing
        in for intent (smooth's describes a pipeline that has never
        run live, while its cases declare proportion gates)."""
        from depthdriver.core import catalog
        for case in self.cases:
            self.assertTrue(case.purpose, case.id)
            if case.kind == "action":
                action = case.run["action"]
                spec = catalog.actions()[action]
                self.assertNotEqual(case.purpose, spec.get("about") or "", case.id)

    def test_territory_cases_carry_their_own_scenarios(self):
        """A territory case carries its territory's own scenario and
        purpose (issue #1076): the action tables are keyed by action
        alone, so before the fix every territory case read its
        action's own-case scenario verbatim — generate's scenario
        asked for the item's potion bottle on territories whose
        subject and Look name other objects, and biome's asked for a
        named object where the territory's recipe asks for a seamless
        texture. A leak of the own-case scenario into a territory
        case fails here, by name."""
        for case in self.cases:
            if case.kind != "action" or "@" not in case.id:
                continue
            own = self.by_id[f"action:{case.run['action']}"]
            self.assertTrue(case.scenario, case.id)
            self.assertEqual(case.scenario,
                             cases_mod._TERRITORY_SCENARIO[case.id], case.id)
            self.assertNotEqual(case.scenario, own.scenario, case.id)
            self.assertEqual(case.purpose,
                             cases_mod._TERRITORY_PURPOSE[case.id], case.id)
            self.assertNotEqual(case.purpose, own.purpose, case.id)
            territory = case.id.split("@", 1)[1].split("/", 1)[0]
            self.assertIn(territory, case.scenario, case.id)

    def test_judged_cases_carry_a_scenario(self):
        """Every case a judge reads carries a written scenario of its
        own (issue #1076): the report-family actions (review,
        reference, export, tune, mesh, rig) and the judged workflow
        cases that lacked one (qwen3-vl-int8, sam3-segment) are named
        here, and the general rule covers the rest — a judged case
        with no scenario falls back to the generic scene description
        in the review pass, which says nothing about what its own
        result must show."""
        reviewable = {"picture", "tile", "wang", "guide", "anim", "card",
                      "mask", "preview", "denoise", "inpaint", "wangmask",
                      "mesh", "video", "audio", "figure"}
        report_family = {"report", "describe", "export", "tune",
                         "mesh-check", "reviewed", "review"}
        for case in self.cases:
            if case.judge in reviewable or case.judge in report_family:
                self.assertTrue(case.scenario, case.id)
        for case_id in ("action:review", "action:reference", "action:export",
                        "action:tune", "action:mesh", "action:rig",
                        "workflow:qwen3-vl-int8", "workflow:sam3-segment"):
            self.assertTrue(self.by_id[case_id].scenario, case_id)
            self.assertNotIn("A generated scene", self.by_id[case_id].scenario,
                             case_id)

    def test_no_case_carries_the_retired_strip_judge(self):
        """The `strip` judge key is retired (issue #387): judge_strip
        survives only as judge_anim's first stage, and no derived case
        may carry the standalone judge — a verdict path nothing
        exercises rots in place, so the retirement is pinned, not just
        performed."""
        self.assertNotIn("strip", {case.judge for case in self.cases})
        self.assertNotIn("strip", judgeid.known_judges())
        self.assertNotIn("strip", review_mod.REVIEWABLE_JUDGES)

    def test_zimage_still_case_feeds_its_control_picture(self):
        """The Z-Image still's reference is a composition control: the
        Fun ControlNet holds the generation to the silhouette's pose
        and placement, so its case feeds the silhouette and its ask
        describes that figure — the still-life ask would fight the
        control image on every axis at once."""
        case = self.by_id["workflow:zimage-turbo"]
        self.assertEqual(case.run["prompt"], cases_mod.ZIMAGE_CONTROL_PROMPT)
        self.assertEqual(case.run["pictures"], ["silhouette"])
        self.assertEqual(case.judge, "picture")

    def test_frames_cases_ask_for_what_they_make(self):
        """Guide-redraw's ask describes the guide figure (the Batch 5
        pattern); frames-2d asks for a strip, runs at strip size, and is
        judged as an animation strip — not as one picture against the guide."""
        redraw = self.by_id["workflow:guide-redraw"]
        self.assertEqual(redraw.run["prompt"], cases_mod.GUIDE_REDRAW_PROMPT)
        self.assertEqual(redraw.judge, "guide")
        strip = self.by_id["workflow:frames-2d"]
        self.assertEqual(strip.run["prompt"], cases_mod.FRAMES_STRIP_PROMPT)
        # The prompt names the figure's colours (issue #611): at strip
        # size the grayscale guide through the ControlNet otherwise
        # holds the output to the guide's palette, and the case has no
        # other source of colour for its saturation floor.
        self.assertIn("bright red tunic and blue trousers", strip.run["prompt"])
        self.assertIn("warm vivid colours", strip.run["prompt"])
        self.assertEqual(strip.judge, "anim")
        self.assertEqual(strip.run["frames"], cases_mod.FRAMES_COUNT)
        self.assertEqual(strip.run["size"], (256 * cases_mod.FRAMES_COUNT, 256))

    def test_ace_step_case_asks_for_music(self):
        """ACE-Step makes music, not sound effects: its case asks for an
        ambient piece in the tags words that model reads, runs a musical
        length (the model's floor is 10 s; the audio kind's 2 s is a
        sound effect's length), and is judged the audio way — a sound
        file came back, its quality unjudged."""
        case = self.by_id["workflow:ace-step-1.5-turbo"]
        self.assertEqual(case.run["prompt"], cases_mod.MUSIC_PROMPT)
        self.assertEqual(case.run["seconds"], 30.0)
        self.assertEqual(case.judge, "audio")

    def test_cases_feed_inputs_that_match_what_they_test(self):
        """Multi-view cases feed four different views; a refine pairs the
        figure picture with a mesh of the same figure; the Wang case feeds
        two different materials; the video case feeds a first frame."""
        for cid in ("workflow:hunyuan-2.0-mv", "workflow:hunyuan-2.0-mv-turbo",
                    "workflow:pixal3d-mv"):
            self.assertEqual(self.by_id[cid].run["pictures"],
                             ["view_front", "view_left", "view_back", "view_right"], cid)
        for cid in ("workflow:hi3d-int8", "workflow:direct3d-v3-1536"):
            self.assertEqual(self.by_id[cid].run["mesh"], "figure_mesh", cid)
            self.assertEqual(self.by_id[cid].run["pictures"], ["silhouette"], cid)
        self.assertEqual(self.by_id["workflow:wang-masked-edit"].run["pictures"],
                         ["grass", "stone"])
        self.assertEqual(self.by_id["workflow:wan2.2-ti2v-5b"].run["pictures"],
                         ["silhouette"])

    def test_repaint_edit_cases_describe_the_card(self):
        """The SD repaint edits cannot follow an instruction — their
        mechanism repaints toward a description — so their cases describe
        the card itself, feed it at the model's working size, and are
        judged on the output's regions against the card's own colours
        (the probe story is in smoke/cases.py: no described change takes
        on the flat card at any strength). A row declaring a second
        picture slot feeds the card there too — its IPAdapter steering
        picture (issue #1077); sd3-edit declares none and feeds one.
        Krea's edit generates from a reference instead, so its case feeds
        a subject picture and describes the target picture. The
        instruction editors keep the instruction, judged on the card
        they edit (issue #1068)."""
        for cid, pic in (("workflow:sdxl-edit", "card1024"),
                         ("workflow:sd3-edit", "card1024"),
                         ("workflow:sd15-edit", "card512")):
            case = self.by_id[cid]
            self.assertEqual(case.run["prompt"], cases_mod.REPAINT_PROMPT, cid)
            self.assertEqual(case.run["negative"], cases_mod.REPAINT_NEGATIVE, cid)
            self.assertEqual(case.judge, "card", cid)
            fed = [pic, pic] if cid != "workflow:sd3-edit" else [pic]
            self.assertEqual(case.run["pictures"], fed, cid)
            self.assertEqual(case.run["expect"]["regions"],
                             dict(fixtures.CARD_REGION_COLOURS), cid)
            self.assertNotIn("changed", case.run["expect"], cid)
        krea = self.by_id["workflow:krea2-turbo-edit"]
        self.assertEqual(krea.run["prompt"], cases_mod.KREA_REF_PROMPT)
        self.assertEqual(krea.run["pictures"], ["silhouette"])
        self.assertEqual(krea.judge, "figure")
        self.assertNotIn("negative", krea.run)
        for cid in ("workflow:qwen-int8-edit", "workflow:qwen-bf16-edit",
                    "workflow:klein-base-4b-edit",
                    "workflow:flux3-klein-edit", "workflow:zimage-turbo-edit"):
            case = self.by_id[cid]
            self.assertEqual(case.run["prompt"], cases_mod.EDIT_PROMPT, cid)
            self.assertEqual(case.judge, "card", cid)
            self.assertEqual(case.run["expect"]["changed"], "circle", cid)
            self.assertEqual(case.run["expect"]["regions"],
                             {**fixtures.CARD_REGION_COLOURS, "circle": "yellow"},
                             cid)
        # The instruction editors all feed the card at the family's
        # working size (1024), so a result can come back the size it
        # was fed (issue #694) — the latent-sized editors (the Klein
        # pair, Z-Image) because they redraw at the run's size, the
        # Qwen editors because their output follows the reference and
        # their encoder works at ~1MP. One working size keeps the
        # family's shared ask shared. The Flux 3 edit additionally
        # feeds its declared extra reference slots (issue #1077).
        for cid in ("workflow:klein-base-4b-edit", "workflow:flux3-klein-edit",
                    "workflow:zimage-turbo-edit", "workflow:qwen-int8-edit",
                    "workflow:qwen-bf16-edit"):
            fed = (["card1024", "silhouette", "guide", "view_left"]
                   if cid == "workflow:flux3-klein-edit" else ["card1024"])
            self.assertEqual(self.by_id[cid].run["pictures"], fed, cid)

    def test_krea_edit_case_demands_and_judges_figure_preservation(self):
        """Issue #871: Krea's reference generation can redraw its
        subject, so a bare "a standing figure wearing a long red cloak"
        is satisfied by any figure in a cloak — the reference itself
        untestable (Vira's flag: the cloak landed, the figure changed,
        and nothing in the prompt asked to preserve it). The ask takes
        the figure FROM the reference and names what must survive the
        redraw, and the review scenario judges that same preservation
        instead of falling back to the edit kind's test-card scenario
        for a case that feeds no card and sends no instruction."""
        case = self.by_id["workflow:krea2-turbo-edit"]
        self.assertTrue(case.run["prompt"].startswith(
            "The standing figure from the reference picture"))
        for words in ("unchanged in pose, proportions and placement",
                      "one arm raised and one arm lowered",
                      "wearing a long red cloak"):
            self.assertIn(words, case.run["prompt"], words)
        self.assertEqual(case.run["pictures"], ["silhouette"])
        for words in ("reference-generation", "same figure",
                      "unchanged in pose, proportions and placement",
                      "one arm raised and the other lowered",
                      "long red cloak"):
            self.assertIn(words, case.scenario, words)
        self.assertNotIn("test card", case.scenario)
        self.assertNotEqual(case.scenario, cases_mod._KIND_SCENARIO["edit"])

    def test_review_case_carries_its_expectation(self):
        """The review judge's expected words ride in the case definition,
        from the card fixture — so a card change re-proves the case."""
        case = self.by_id["workflow:qwen3-vl-int8"]
        self.assertEqual(case.run["expect"]["shapes"], list(fixtures.CARD_SHAPES))
        self.assertEqual(case.run["expect"]["colours"], list(fixtures.CARD_COLOURS))

    def test_mask_cases_carry_their_own_judges(self):
        """The two masked workflow cases and the flatanim case carry the
        judges that can see their claims (issues #458, #459, #460): the
        inpaint case is judged on mask adherence, the Wang case on
        material placement, and the flatanim case on its packed sheet
        against the handler's recorded spec — none of them by the plain
        picture judge. The judge rides in each fingerprint, so swapping
        a case's judge re-proves the case."""
        inpaint = self.by_id["workflow:proportion-fix"]
        self.assertEqual(inpaint.judge, "inpaint")
        self.assertEqual(inpaint.run["pictures"], ["card"])
        self.assertEqual(inpaint.run["mask"], "mask")
        self.assertEqual(inpaint.parts["judge"]["kind"], "inpaint")
        wang = self.by_id["workflow:wang-masked-edit"]
        self.assertEqual(wang.judge, "wangmask")
        self.assertEqual(wang.run["pictures"], ["grass", "stone"])
        self.assertEqual(wang.run["mask"], "mask")
        self.assertEqual(wang.parts["judge"]["kind"], "wangmask")
        flat = self.by_id["action:flatanim"]
        self.assertEqual(flat.judge, "downsheet")
        self.assertEqual(flat.parts["judge"]["kind"], "downsheet")
        self.assertEqual(flat.run["args"]["frames"], cases_mod.FRAMES_COUNT)

    def test_sheet_cases_carry_the_sheet_judge(self):
        """The sheet action's case carries the sheet judge under its
        own judge kind (issue #1074): the judge reads each packed
        sheet against the per-clip spec the handler recorded — the
        frame count, the cell geometry, a whole figure in every
        cell — not as one plain picture, and "sheet" stays distinct
        from flatanim's "downsheet" in every judge-keyed surface.
        Both packed-sheet judges stand in the reviewable set, so
        both cases' judge parts carry the review's identity: the
        sheet case was reviewed under the picture judge and is
        still, and flatanim's scenario is read at last."""
        sheet = self.by_id["action:sheet"]
        self.assertEqual(sheet.judge, "sheet")
        self.assertEqual(sheet.parts["judge"]["kind"], "sheet")
        self.assertIsNotNone(sheet.parts["judge"]["review"])
        flat = self.by_id["action:flatanim"]
        self.assertEqual(flat.judge, "downsheet")
        self.assertIsNotNone(flat.parts["judge"]["review"])

    def test_denoise_case_feeds_the_noised_card(self):
        """The denoise case never feeds the clean card: its input is the
        noised card, its judge is the noise comparison, and the noise
        level rides in the definition so retuning it re-proves the case."""
        case = self.by_id["workflow:scunet-denoise"]
        self.assertEqual(case.judge, "denoise")
        self.assertEqual(case.run["pictures"], ["noised_card"])
        self.assertEqual(case.run["expect"]["noise_sigma"], fixtures.NOISE_SIGMA)

    def test_picture_operation_cases(self):
        """The programmatic picture operations carry cases: each declares
        the fixture input it is fed, the finish family is lent to its
        step (`offer`), and the fixture-derived expectations ride in the
        definition, so a fixture change re-proves its case."""
        judges = {"pixel": "pixel", "frame": "frame", "majority-vote": "majority",
                  "palette-snap": "palette", "unfake": "unfake", "lone-cleanup": "lone",
                  "outline": "outline", "shade-steps": "shades", "normal-map": "normal",
                  "correct": "correct", "proportion": "check"}
        for action, judge in judges.items():
            case = self.by_id[f"action:{action}"]
            self.assertEqual(case.judge, judge, action)
            self.assertTrue(case.run["inputs"], action)
        for action in ("majority-vote", "palette-snap", "unfake", "lone-cleanup",
                       "outline", "shade-steps", "normal-map", "correct"):
            self.assertTrue(self.by_id[f"action:{action}"].run["offer"], action)
        self.assertEqual(self.by_id["action:majority-vote"].run["inputs"], {"image": "blocks"})
        self.assertEqual(self.by_id["action:unfake"].run["expect"]["grid"],
                         list(fixtures.FAKE_GRID))
        lone = self.by_id["action:lone-cleanup"]
        self.assertEqual(lone.run["expect"]["cleaned"], len(fixtures.SPECKLED_CLEANED))
        correct = self.by_id["action:correct"]
        self.assertEqual(correct.run["inputs"]["from"], "review")
        self.assertTrue(correct.run["inputs"]["workflow"].startswith("workflow-file:"))
        self.assertIn("qwen-int8", correct.run["inputs"]["workflow"])
        self.assertTrue(self.by_id["action:palette-snap"].run["palette"])
        measures = self.by_id["action:proportion"].run["data"]["measures"]
        self.assertEqual([m["id"] for m in measures], ["head", "aspect"])

    def test_starter_body_recipe_carries_views(self):
        """The smooth handler reads its per-view prompts from the recipe's
        `views:` block; the starter template's character/body recipe
        carries one (a new game gets a working smooth out of the box),
        and its rows compose without the shared text's front-view words
        contradicting the side and back views."""
        from depthdriver.drivers import views

        with tempfile.TemporaryDirectory() as td:
            game = runner_mod.scratch_game(Path(td))
            recipe = game.recipe("character", "body") or {}
            rows = views.view_rows(recipe)
        self.assertEqual([r["slot"] for r in rows], ["front", "left", "right", "back"])
        by_slot = {r["slot"]: r["prompt"] for r in rows}
        self.assertIn("front view", by_slot["front"])
        self.assertIn("left side view", by_slot["left"])
        self.assertIn("back view", by_slot["back"])
        self.assertNotIn("front view", by_slot["back"])

    def test_picture_actions_name_the_canonical_object(self):
        """The generate/icon subjects' Look names the same bottle as the
        still cases, through the declarations — not the field filler."""
        for action in ("generate", "icon"):
            look = self.by_id[f"action:{action}"].run["data"]["look"]
            self.assertIn("red glass potion bottle", look, action)

    def test_native_pool_size(self):
        self.assertEqual(self.by_id["workflow:sdxl"].run["size"], (1024, 1024))

    def test_klein_cases_run_at_the_native_pool_not_the_saved_latent(self):
        """Issue #616: Klein's catalog row records its 1024 pool, so its
        workflow case is sized from the pool — the saved file's 256x256
        placeholder latent is not a size anyone chose."""
        self.assertEqual(self.by_id["workflow:klein-base-4b"].run["size"], (1024, 1024))

    def test_zimage_and_krea_cases_run_at_the_native_pool_not_the_saved_latent(self):
        """Issue #667: the zimage-turbo and krea2-turbo rows (still and
        edit) record their 1024 pools, so their workflow cases are sized
        from the pool — not the 512 fallback a pool-less row gets, and
        not the 256x256 placeholder latent both saved files carry."""
        for cid in ("workflow:zimage-turbo", "workflow:zimage-turbo-edit",
                    "workflow:krea2-turbo", "workflow:krea2-turbo-edit"):
            self.assertEqual(self.by_id[cid].run["size"], (1024, 1024), cid)

    def test_action_cases_and_their_bases(self):
        for action in ("generate", "icon", "tile", "wang", "body", "smooth",
                       "flatanim", "i2v", "sound"):
            self.assertIn(f"action:{action}", self.by_id, action)
        sound = self.by_id["action:sound"]
        self.assertEqual(sound.workflows, ("stable-audio-3", "ace-step-1.5-turbo"))
        # The sound family spans two base models now: unknown, not guessed.
        self.assertIsNone(sound.base)
        self.assertEqual(sound.judge, "audio")
        tile = self.by_id["action:tile"]
        self.assertEqual(tile.base, "qwen_image_2.1_int8_convrot.safetensors")
        self.assertEqual(tile.workflows, ("tile-seamless",))
        # generate's family spans several base models: unknown, not guessed.
        self.assertIsNone(self.by_id["action:generate"].base)
        self.assertEqual(self.by_id["workflow:klein-base-4b"].base,
                         "flux-2-klein-base-4b-fp8.safetensors")

    def test_variant_action_case(self):
        """The variant case: the card judge, the colour-swap expectation
        with the change named, the SD repaint workflow it steers its run
        to, and a review scenario (its output is a picture)."""
        case = self.by_id["action:variant"]
        self.assertEqual(case.judge, "card")
        self.assertEqual(case.run["model"], "sdxl-edit")
        self.assertTrue(case.run["offer"])
        self.assertEqual(case.run["inputs"], {"image": "card1024"})
        self.assertEqual(case.run["args"]["text"], "Change the blue circle to a yellow circle.")
        self.assertEqual(case.run["expect"]["changed"], "circle")
        self.assertEqual(case.run["expect"]["regions"],
                         {**fixtures.CARD_REGION_COLOURS, "circle": "yellow"})
        self.assertTrue(case.scenario)

    def test_second_wave_territory_cases(self):
        """Gap audit 2's territory and choice-axis cases (issues
        #450–#457): generate on the five starter types no case touched,
        the body action's multi-view axis, and the edit action's
        refiner axis — the last two on the character type's model step,
        which no case walked before."""
        for type_id, named in (("decoration", "barrel"), ("projectile", "energy bolt"),
                               ("resource", "copper ore"), ("ui", "wooden panel")):
            case = self.by_id[f"action:generate@{type_id}/art"]
            self.assertEqual(case.judge, "picture", case.id)
            self.assertEqual((case.run["type"], case.run["step"]), (type_id, "art"), case.id)
            self.assertIn(named, case.run["data"]["look"], case.id)
        biome = self.by_id["action:generate@biome/art"]
        self.assertEqual(biome.judge, "picture")
        self.assertEqual(biome.run["data"]["tiles"], ["floor"])
        body_data = self.by_id["action:body"].run["data"]
        multi = self.by_id["action:body@character/model"]
        self.assertEqual(multi.judge, "mesh")
        self.assertEqual(multi.run["args"], {"mesh": "hunyuan-mv"})
        # The multi-view layouts read their four pictures from the
        # action's view fields, so the case feeds the four drawn views.
        self.assertEqual(multi.run["inputs"],
                         {"front": "view_front", "left": "view_left",
                          "back": "view_back", "right": "view_right"})
        self.assertEqual(multi.run["data"], body_data)
        edit = self.by_id["action:edit@character/model"]
        self.assertEqual(edit.judge, "mesh")
        self.assertEqual(edit.run["args"]["refiner"], "direct3d")
        self.assertEqual([s["run"] for s in edit.run["setup"]], ["generate", "body"])
        self.assertEqual(edit.run["data"], body_data)

    def test_every_workflow_case_plans(self):
        """A dry plan for every derived workflow case against the template
        game: derivation must never produce a case the run driver cannot fill."""
        from depthdriver.drivers import run as run_driver

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            game = runner_mod.scratch_game(base)
            made = fixtures.build(base / "fixtures")
            for case in self.cases:
                if case.kind != "workflow" or case.run["driver_kind"] == "review":
                    continue
                spec = case.run
                plan = run_driver.plan(
                    game, spec["driver_kind"], workflow=spec["workflow"], type_id="item",
                    step="art", seed=cases_mod.SEED,
                    images=[made[n] for n in spec["pictures"]] or None,
                    mask=made[spec["mask"]] if spec["mask"] else None,
                    mesh=made[spec["mesh"]] if spec["mesh"] else None,
                    seconds=spec["seconds"], size=spec["size"], prompt=spec["prompt"])
                self.assertTrue(plan.api, case.id)

    def test_edit_cases_ask_alone_still_cases_keep_the_lock(self):
        """The composition each case's run actually sends (issue #572): an
        edit case's ask is a complete instruction about the given picture,
        so it travels alone — the scratch game's still-life style lock
        ("one clear subject … One object, centered, plain background")
        laid in front of "keep the red square, the yellow triangle, the
        purple rectangle and the green background exactly as they are"
        instructs the model to make the one object the instruction
        exists to preserve four of. The inpaint case's ask is the same
        class of instruction — fill the masked centre, keep the four
        shapes exactly as they are — so it travels alone too (issue
        #624, the same pattern on the inpaint kind). The still cases
        keep the lock in front of their ask: one clear subject is their
        point."""
        from depthdriver.drivers import run as run_driver

        # The declaration itself: every edit case and the inpaint case
        # carry it — it is part of the definition, so those cases'
        # fingerprints moved and they re-run under it. The texture
        # kinds (tile, wang-tile) carry it too, under their own test
        # below (issue #623), and so does the multi-ref-still kind
        # (issue #625), and the frames-2d workflow carries it under
        # its own test below that (issue #627 — scoped to the
        # workflow, not the frames kind, so guide-redraw does not),
        # and so do the SD reference stills, under theirs (issue
        # #626); no other workflow case does.
        for case in self.cases:
            if case.kind != "workflow":
                continue
            if (case.run["driver_kind"] in ("edit", "inpaint", "tile", "wang-tile", "multi-ref-still")
                    or case.id == "workflow:frames-2d"
                    or case.workflows[0] in cases_mod.SD_REFERENCE_STILLS):
                self.assertIs(case.run.get("solo"), True, case.id)
            else:
                self.assertNotIn("solo", case.run, case.id)

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            game = runner_mod.scratch_game(base)
            made = fixtures.build(base / "fixtures")

            def planned(case):
                spec = case.run
                return run_driver.plan(
                    game, spec["driver_kind"], workflow=spec["workflow"], type_id="item",
                    step="art", seed=cases_mod.SEED,
                    images=[made[n] for n in spec["pictures"]] or None,
                    mask=made[spec["mask"]] if spec["mask"] else None,
                    mesh=made[spec["mesh"]] if spec["mesh"] else None,
                    seconds=spec["seconds"], size=spec["size"], prompt=spec["prompt"],
                    negative=spec.get("negative"), solo=bool(spec.get("solo")))

            for case in self.cases:
                if case.kind != "workflow" or case.run["driver_kind"] != "edit":
                    continue
                plan = planned(case)
                # The final prompt is the case's ask, exactly: no style
                # lock in front of it, no one-object instruction anywhere
                # in it, and the ask itself — preservation instruction
                # included — word for word as the case declares it.
                self.assertEqual(plan.composed["prompt"], case.run["prompt"], case.id)
                self.assertNotIn("One object", plan.composed["prompt"], case.id)
                self.assertNotIn("one clear subject", plan.composed["prompt"], case.id)
                # The words also reached the filled workflow unchanged.
                self.assertEqual(plan.sent.get("prompt"), case.run["prompt"], case.id)
            # The flagged case by name: its preservation instruction is
            # the whole prompt, intact and un-contradicted.
            flagged = planned(self.by_id["workflow:klein-base-4b-edit"])
            self.assertEqual(flagged.composed["prompt"], cases_mod.EDIT_PROMPT)
            self.assertIn("Keep the red square, the yellow triangle, the purple "
                          "rectangle and the green background exactly as they are",
                          flagged.composed["prompt"])
            # The inpaint case by name (issue #624): its ask is a
            # complete instruction about the given picture, so it too is
            # the whole prompt, word for word — and no negative travels:
            # the case names none of its own, and the item recipe's
            # "extra subject" no longer negates the four shapes the ask
            # exists to protect.
            proportion = planned(self.by_id["workflow:proportion-fix"])
            self.assertEqual(proportion.composed["prompt"], cases_mod.INPAINT_PROMPT)
            self.assertEqual(proportion.sent.get("prompt"), cases_mod.INPAINT_PROMPT)
            self.assertEqual(proportion.composed["negative"], "")
            self.assertNotIn("One object", proportion.composed["prompt"])
            self.assertNotIn("one clear subject", proportion.composed["prompt"])
            # A repaint edit's own negative is part of its ask and still
            # travels with it, even as the prompt stands alone.
            repaint = planned(self.by_id["workflow:sdxl-edit"])
            self.assertEqual(repaint.composed["prompt"], cases_mod.REPAINT_PROMPT)
            self.assertEqual(repaint.composed["negative"], cases_mod.REPAINT_NEGATIVE)
            # A still case's composition is unchanged: the game's lock
            # and the item extension in front of the canonical still ask.
            still = planned(self.by_id["workflow:qwen-int8"])
            self.assertTrue(still.composed["prompt"].startswith(
                "Game art, one clear subject"), still.composed["prompt"])
            self.assertIn("One object, centered, plain background.",
                          still.composed["prompt"])
            self.assertTrue(still.composed["prompt"].endswith(cases_mod.STILL_PROMPT),
                            still.composed["prompt"])
            self.assertEqual(still.composed["negative"], cases_mod.STILL_NEGATIVE)

    def test_texture_cases_ask_alone_still_cases_keep_the_lock(self):
        """The composition each texture case's run actually sends (issue
        #623, the smoke prompt audit — the #572 family #596 fixed for
        the edit kind only): the tile and Wang workflow cases run as
        type `item`, so the still-life lock ("one clear subject … One
        object, centered, plain background") was stacked in front of
        asks that demand the exact opposite — a texture "filling the
        whole frame edge to edge … no objects", a blend that "fills the
        whole frame, no objects" — and the item recipe's negative
        negated "scenery" in front of a ground texture. A texture ask
        is not an item ask, so it travels alone the way the edit asks
        do; the still (item) cases keep the lock — one clear subject
        is their point."""
        from depthdriver.drivers import run as run_driver

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            game = runner_mod.scratch_game(base)
            made = fixtures.build(base / "fixtures")

            def planned(case):
                spec = case.run
                return run_driver.plan(
                    game, spec["driver_kind"], workflow=spec["workflow"], type_id="item",
                    step="art", seed=cases_mod.SEED,
                    images=[made[n] for n in spec["pictures"]] or None,
                    mask=made[spec["mask"]] if spec["mask"] else None,
                    mesh=made[spec["mesh"]] if spec["mesh"] else None,
                    seconds=spec["seconds"], size=spec["size"], prompt=spec["prompt"],
                    negative=spec.get("negative"), solo=bool(spec.get("solo")))

            for cid, ask in (("workflow:tile-seamless", cases_mod.TILE_PROMPT),
                             ("workflow:wang-masked-edit", cases_mod.WANG_PROMPT)):
                case = self.by_id[cid]
                self.assertIs(case.run.get("solo"), True, cid)
                plan = planned(case)
                # The final prompt is the case's ask, exactly: no style
                # lock in front of it, no one-object instruction anywhere
                # in it, and the words that reached the filled workflow
                # are the ask unchanged.
                self.assertEqual(plan.composed["prompt"], ask, cid)
                self.assertNotIn("One object", plan.composed["prompt"], cid)
                self.assertNotIn("one clear subject", plan.composed["prompt"], cid)
                self.assertEqual(plan.sent.get("prompt"), ask, cid)
                # Neither case carries a negative of its own, so none
                # travels — the item recipe's avoid list, "scenery"
                # included, no longer negates the ground texture the
                # ask asks for.
                self.assertEqual(plan.composed["negative"], "", cid)
                self.assertNotIn("scenery", plan.composed["negative"], cid)
            # An item case's composition is unchanged: the game's lock
            # and the item extension still stand in front of the
            # canonical still ask, with its negative intact.
            still = planned(self.by_id["workflow:qwen-int8"])
            self.assertNotIn("solo", self.by_id["workflow:qwen-int8"].run)
            self.assertTrue(still.composed["prompt"].startswith(
                "Game art, one clear subject"), still.composed["prompt"])
            self.assertIn("One object, centered, plain background.",
                          still.composed["prompt"])
            self.assertTrue(still.composed["prompt"].endswith(cases_mod.STILL_PROMPT),
                            still.composed["prompt"])
            self.assertEqual(still.composed["negative"], cases_mod.STILL_NEGATIVE)

    def test_frames_strip_case_asks_alone_guide_redraw_keeps_the_lock(self):
        """The composition the frames-2d case's run actually sends
        (issue #627, the smoke prompt audit — the #572 family): the
        case runs as type `item`, so the still-life lock ("one clear
        subject … One object, centered, plain background") was stacked
        in front of a strip ask, and the item recipe's negative
        ("extra subject, crowd, collage, …") negated the arrangement
        the ask exists to draw — the same subject drawn four times,
        side by side in one horizontal strip. The strip ask is not an
        item ask, so it travels alone the way the edit and texture
        asks do. The declaration is scoped to the frames-2d workflow,
        not the frames kind: guide-redraw shares the kind, and its
        ask — one standing figure, centred — is what the lock
        describes, so its composition stands."""
        from depthdriver.drivers import run as run_driver

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            game = runner_mod.scratch_game(base)
            made = fixtures.build(base / "fixtures")

            def planned(case):
                spec = case.run
                return run_driver.plan(
                    game, spec["driver_kind"], workflow=spec["workflow"], type_id="item",
                    step="art", seed=cases_mod.SEED,
                    images=[made[n] for n in spec["pictures"]] or None,
                    mask=made[spec["mask"]] if spec["mask"] else None,
                    mesh=made[spec["mesh"]] if spec["mesh"] else None,
                    seconds=spec["seconds"], size=spec["size"], prompt=spec["prompt"],
                    negative=spec.get("negative"), solo=bool(spec.get("solo")))

            strip = self.by_id["workflow:frames-2d"]
            self.assertIs(strip.run.get("solo"), True)
            plan = planned(strip)
            # The final prompt is the strip ask, exactly — the colour
            # words included, word for word as the case declares it:
            # no style lock in front of it, no one-object instruction
            # anywhere in it, and the words that reached the filled
            # workflow are the ask unchanged.
            self.assertEqual(plan.composed["prompt"], cases_mod.FRAMES_STRIP_PROMPT)
            self.assertNotIn("One object", plan.composed["prompt"])
            self.assertNotIn("one clear subject", plan.composed["prompt"])
            self.assertEqual(plan.sent.get("prompt"), cases_mod.FRAMES_STRIP_PROMPT)
            # The case carries no negative of its own, so none
            # travels — the item recipe's avoid list, "extra subject"
            # and "collage" included, no longer negates the strip.
            self.assertEqual(plan.composed["negative"], "")
            self.assertNotIn("collage", plan.composed["negative"])
            # The other frames workflow keeps its composition: the
            # lock and the item extension in front of its single-figure
            # ask, the recipe's negative intact.
            redraw = planned(self.by_id["workflow:guide-redraw"])
            self.assertNotIn("solo", self.by_id["workflow:guide-redraw"].run)
            self.assertTrue(redraw.composed["prompt"].startswith(
                "Game art, one clear subject"), redraw.composed["prompt"])
            self.assertIn("One object, centered, plain background.",
                          redraw.composed["prompt"])
            self.assertTrue(redraw.composed["prompt"].endswith(
                cases_mod.GUIDE_REDRAW_PROMPT), redraw.composed["prompt"])
            self.assertIn("collage", redraw.composed["negative"])

    def test_action_texture_cases_ask_without_the_lock(self):
        """The composition each action texture case's run actually sends
        (issue #628, the smoke prompt audit — the #572 family): the tile,
        Wang and biome generate cases run through steps whose recipes ask
        for one seamless material filling the whole frame, no objects —
        and composition stacked the game style lock in front of them
        ("one clear subject, clean readable silhouette"), a subject the
        ask forbids. The workflow texture pair shed the same lock by
        travelling solo (#623), but an action run's ask lives in its
        step's recipe, not in a case definition, so the recipe declares
        it: `lock: false` on the starter's two material recipes
        (area/art, biome/art), and compose stands those asks without the
        style layer — the recipe's words and the run's adjust words, the
        recipe's own negative, no lock and no type extension in front.
        A generate run on a step whose recipe declares no such thing
        (item/art) keeps the lock: one clear subject is its point."""
        from depthdriver.drivers import run as run_driver

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            game = runner_mod.scratch_game(base)
            made = fixtures.build(base / "fixtures")

            # The declarations themselves, on the files the action cases
            # fingerprint — so the three cases stale once and re-run
            # under the new composition. The item recipe declares none.
            area = game.recipe("area", "art")
            biome = game.recipe("biome", "art")
            self.assertIs(area.get("lock"), False)
            self.assertIs(biome.get("lock"), False)
            self.assertNotIn("lock", game.recipe("item", "art") or {})
            for cid in ("action:tile", "action:wang", "action:generate@biome/art"):
                self.assertIn(cid, self.by_id)

            # action:tile, composed the way its handler composes it: the
            # recipe ask plus the material's name as the adjust words.
            tile = run_driver.plan(game, "tile", type_id="area", step="art",
                                   seed=cases_mod.SEED,
                                   adjust="The material is smoke grass.")
            ask = area["prompt"] + " The material is smoke grass."
            self.assertEqual(tile.composed["prompt"], ask)
            self.assertEqual(tile.sent.get("prompt"), ask)
            self.assertEqual(tile.composed["negative"], area["negative"])
            self.assertNotIn("one clear subject", tile.composed["prompt"])
            self.assertNotIn("One environment view", tile.composed["prompt"])

            # action:wang: the same recipe, the mask words as adjust.
            wang = run_driver.plan(game, "wang-tile", type_id="area", step="art",
                                   seed=cases_mod.SEED,
                                   images=[made["card"], made["card"]],
                                   mask=made["mask"],
                                   adjust="Where the mask is white the material is "
                                          "smoke stone; everywhere else it is "
                                          "smoke grass.")
            ask = (area["prompt"] + " Where the mask is white the material is "
                   "smoke stone; everywhere else it is smoke grass.")
            self.assertEqual(wang.composed["prompt"], ask)
            self.assertEqual(wang.sent.get("prompt"), ask)
            self.assertEqual(wang.composed["negative"], area["negative"])
            self.assertNotIn("one clear subject", wang.composed["prompt"])

            # action:generate@biome/art: the biome recipe's ask stands
            # alone — no lock, no type extension in front of it.
            gen = run_driver.plan(game, "still", type_id="biome", step="art",
                                  seed=cases_mod.SEED)
            self.assertEqual(gen.composed["prompt"], biome["prompt"])
            self.assertEqual(gen.sent.get("prompt"), biome["prompt"])
            self.assertEqual(gen.composed["negative"], biome["negative"])
            self.assertNotIn("one clear subject", gen.composed["prompt"])
            self.assertNotIn("One environment and its materials",
                              gen.composed["prompt"])

            # The control: a generate run on the item step composes as it
            # always has — the lock and the item extension in front of
            # the recipe's ask and the subject's Look.
            item = run_driver.plan(game, "still", type_id="item", step="art",
                                   seed=cases_mod.SEED,
                                   fields={"look": "A single red glass potion "
                                                   "bottle with a round body "
                                                   "and a cork stopper."})
            self.assertTrue(item.composed["prompt"].startswith(
                "Game art, one clear subject"), item.composed["prompt"])
            self.assertIn("One object, centered, plain background.",
                          item.composed["prompt"])
            self.assertTrue(item.composed["prompt"].endswith(
                "A single red glass potion bottle with a round body and "
                "a cork stopper."), item.composed["prompt"])

    def test_tile_setup_asks_differ_only_in_the_material_named(self):
        """The two asks the Wang case's setups send (issue #752): the
        tile action composes one ask per material through the area art
        step's fill recipe, and the pair must differ in the material
        named — and in nothing else that describes a surface. The
        recipe's #683 surface prescription ("covered in fine grain,
        cracks and speckles") named one pale gritty mineral surface
        whatever material the run named, and it dominated the ask:
        the kept setup pictures measured that surface, not the
        materials (grass at saturation 0.019 with no green dominance;
        both materials pale beige at ~0.11 on the second take), so
        the faithful blend of the two had nothing to blend and the
        sheet read flat. The detail demand stays — surface detail
        spread across the whole surface is what makes the model draw
        a texture at all (#683) — but the words name the material's
        own detail, so the material named in the ask is the surface's
        only description. This test pins that shape: the pair differs
        only in the material's name, the shared body carries the
        detail demand and no fixed surface prescription."""
        from depthdriver.drivers import run as run_driver

        with tempfile.TemporaryDirectory() as td:
            game = runner_mod.scratch_game(Path(td))
            asks = {}
            for material in ("smoke grass", "smoke stone"):
                plan = run_driver.plan(game, "tile", type_id="area", step="art",
                                       seed=cases_mod.SEED,
                                       adjust=f"The material is {material}.")
                asks[material] = plan.composed["prompt"]
            grass, stone = asks["smoke grass"], asks["smoke stone"]
            # The pair differs only in the material named.
            self.assertEqual(grass.replace("smoke grass", "<material>"),
                             stone.replace("smoke stone", "<material>"))
            for ask in (grass, stone):
                # The detail demand that makes a texture at all (#683).
                self.assertIn("fine surface detail", ask)
                self.assertIn("natural variation across the whole surface", ask)
                # No fixed surface prescription competing with the name.
                self.assertNotIn("cracks", ask)
                self.assertNotIn("speckles", ask)
                self.assertNotIn("fine grain", ask)

    def test_multi_ref_cases_ask_alone_still_cases_keep_the_lock(self):
        """The composition each multi-reference case's run actually
        sends (issue #625, the smoke prompt audit — the #572 family):
        the multi-ref stills run composed as type `item`, so the
        still-life lock ("one clear subject … One object, centered,
        plain background") was stacked in front of an ask that arranges
        five subjects by design — the standing figure from the first
        reference with the second reference's four named shapes around
        it — and the still negative the kind carried negated "extra
        subject" and "collage" against the arrangement the positive
        asks for (the lock's "plain background" even stood in front of
        the ask's own magenta ground). An arrangement ask is not an
        item ask, so it travels alone the way the edit and texture
        asks do; the still cases keep the lock and their negative —
        one clear subject is their point."""
        from depthdriver.drivers import run as run_driver

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            game = runner_mod.scratch_game(base)
            made = fixtures.build(base / "fixtures")

            def planned(case):
                spec = case.run
                return run_driver.plan(
                    game, spec["driver_kind"], workflow=spec["workflow"], type_id="item",
                    step="art", seed=cases_mod.SEED,
                    images=[made[n] for n in spec["pictures"]] or None,
                    mask=made[spec["mask"]] if spec["mask"] else None,
                    mesh=made[spec["mesh"]] if spec["mesh"] else None,
                    seconds=spec["seconds"], size=spec["size"], prompt=spec["prompt"],
                    negative=spec.get("negative"), solo=bool(spec.get("solo")))

            for cid in ("workflow:klein-base-4b", "workflow:krea2-turbo"):
                case = self.by_id[cid]
                self.assertIs(case.run.get("solo"), True, cid)
                # The kind carries no negative of its own any more:
                # the still negative was the contradiction's other
                # half, and it stays the still kind's alone.
                self.assertNotIn("negative", case.run, cid)
                plan = planned(case)
                # The final prompt is the case's ask, exactly: no style
                # lock in front of it, no one-object instruction
                # anywhere in it, and the words that reached the filled
                # workflow are the ask unchanged.
                self.assertEqual(plan.composed["prompt"], cases_mod.MULTI_REF_PROMPT, cid)
                self.assertNotIn("One object", plan.composed["prompt"], cid)
                self.assertNotIn("one clear subject", plan.composed["prompt"], cid)
                self.assertEqual(plan.sent.get("prompt"), cases_mod.MULTI_REF_PROMPT, cid)
                # No negative travels: "extra subject" and "collage"
                # no longer negate the figure-plus-four-shapes
                # arrangement the ask asks for.
                self.assertEqual(plan.composed["negative"], "", cid)
                self.assertNotIn("extra subject", plan.composed["negative"], cid)
                self.assertNotIn("collage", plan.composed["negative"], cid)
            # An ordinary still case's composition is unchanged: the
            # game's lock and the item extension still stand in front
            # of the canonical still ask, with the still negative
            # intact alongside it.
            still = planned(self.by_id["workflow:qwen-int8"])
            self.assertNotIn("solo", self.by_id["workflow:qwen-int8"].run)
            self.assertTrue(still.composed["prompt"].startswith(
                "Game art, one clear subject"), still.composed["prompt"])
            self.assertIn("One object, centered, plain background.",
                          still.composed["prompt"])
            self.assertTrue(still.composed["prompt"].endswith(cases_mod.STILL_PROMPT),
                            still.composed["prompt"])
            self.assertEqual(still.composed["negative"], cases_mod.STILL_NEGATIVE)

    def test_sd_reference_stills_ask_alone_still_cases_keep_the_lock(self):
        """The composition each SD reference still's run actually sends
        (issue #626, the smoke prompt audit — the #572 family): the
        sdxl, sd15 and sdxl-turbo still cases run as type `item`, so
        the still-life lock ("one clear subject … One object, centered,
        plain background") was stacked in front of an ask that names
        four separate shapes on a green ground, and the still's
        negative negated "extra subject, crowd, collage" in front of
        the four-shape arrangement the ask exists to draw. The ask
        names its picture's whole content, so it travels alone the way
        the edit and texture asks do, carrying its own negative — the
        still's list with the negating entries removed. The canonical
        still cases keep the lock and their negative: one clear subject
        is their point."""
        from depthdriver.drivers import run as run_driver

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            game = runner_mod.scratch_game(base)
            made = fixtures.build(base / "fixtures")

            def planned(case):
                spec = case.run
                return run_driver.plan(
                    game, spec["driver_kind"], workflow=spec["workflow"], type_id="item",
                    step="art", seed=cases_mod.SEED,
                    images=[made[n] for n in spec["pictures"]] or None,
                    mask=made[spec["mask"]] if spec["mask"] else None,
                    mesh=made[spec["mesh"]] if spec["mesh"] else None,
                    seconds=spec["seconds"], size=spec["size"], prompt=spec["prompt"],
                    negative=spec.get("negative"), solo=bool(spec.get("solo")))

            for wid in cases_mod.SD_REFERENCE_STILLS:
                cid = f"workflow:{wid}"
                case = self.by_id[cid]
                self.assertIs(case.run.get("solo"), True, cid)
                self.assertEqual(case.run["negative"],
                                 cases_mod.SD_REFERENCE_NEGATIVE, cid)
                plan = planned(case)
                # The final prompt is the case's ask, exactly: no style
                # lock in front of it, no one-object instruction anywhere
                # in it, and the words that reach the filled workflow are
                # the ask unchanged.
                self.assertEqual(plan.composed["prompt"],
                                 cases_mod.SD_REFERENCE_PROMPT, cid)
                self.assertNotIn("One object", plan.composed["prompt"], cid)
                self.assertNotIn("one clear subject", plan.composed["prompt"], cid)
                self.assertEqual(plan.sent.get("prompt"),
                                 cases_mod.SD_REFERENCE_PROMPT, cid)
                # The negative that travels is the case's own: none of
                # the words that negate a four-shape arrangement ride
                # along. (SDXL Turbo's graph takes no negative, so its
                # sent negative is empty either way — the fight there
                # was positive-side only.)
                self.assertEqual(plan.composed["negative"],
                                 cases_mod.SD_REFERENCE_NEGATIVE, cid)
                for word in ("extra subject", "crowd", "collage"):
                    self.assertNotIn(word, plan.composed["negative"], cid)
                if wid != "sdxl-turbo":
                    self.assertEqual(plan.sent.get("negative"),
                                     cases_mod.SD_REFERENCE_NEGATIVE, cid)
            # An ordinary still's composition is unchanged: the game's
            # lock and the item extension still stand in front of the
            # canonical still ask, with the still's negative intact.
            still = planned(self.by_id["workflow:qwen-int8"])
            self.assertNotIn("solo", self.by_id["workflow:qwen-int8"].run)
            self.assertTrue(still.composed["prompt"].startswith(
                "Game art, one clear subject"), still.composed["prompt"])
            self.assertIn("One object, centered, plain background.",
                          still.composed["prompt"])
            self.assertTrue(still.composed["prompt"].endswith(cases_mod.STILL_PROMPT),
                            still.composed["prompt"])
            self.assertEqual(still.composed["negative"], cases_mod.STILL_NEGATIVE)

    def test_body_and_smooth_cases_declare_sane_bands(self):
        """The two cases judged by the body step's proportion gates declare
        their own ranges, in the form's shape (picked names plus the bands
        group) — the walk's sample fill pins every band to exactly 1, which
        no build can measure, so a case that left its gates to the fill
        would fail every build for a reason that says nothing about the
        build. Both cases declare the same ranges, and every bound pair in
        them has room inside it."""
        from depthdriver.drivers import proportion

        body = self.by_id["action:body"].run["data"]
        smooth = self.by_id["action:smooth"].run["data"]
        self.assertEqual(body, smooth)
        self.assertEqual(body["measures"], ["head", "thigh", "calf"])
        gates = proportion.gates_for(body)
        rows = {(m["id"], m["view"]): m for m in gates["measures"]}
        self.assertEqual((rows[("head", "front")]["min"], rows[("head", "front")]["max"]), (0.5, 1.5))
        self.assertEqual((rows[("head", "side")]["min"], rows[("head", "side")]["max"]), (0.75, 2.2))
        self.assertEqual(rows[("thigh", "front")]["max"], 0.8)
        self.assertEqual(rows[("thigh", "side")]["max"], 1.1)
        self.assertEqual(rows[("calf", "front")]["max"], 0.6)
        self.assertEqual(rows[("calf", "side")]["max"], 0.9)
        for row in gates["measures"]:
            if "min" in row and "max" in row:
                self.assertLess(row["min"], row["max"], row)

    def test_the_body_cases_gates_still_bite(self):
        """The declared gates pass a figure in plain proportions and refuse
        a wrong shape: the strip fixture — every width the same, and no
        side view to measure — fails on its front thigh and calf alone."""
        from depthdriver.drivers import proportion
        from depthdriver.mesh import glb

        def box_figure(path):
            """Boxes in the proportion tests' synthetic-figure proportions
            (head 40, chest 36, thigh 14 on a 320-tall figure), no arm
            raised: a plainly proportioned standing figure."""
            import numpy as np

            boxes = [
                (0.0, 2.75, 0.0, 0.40, 0.58, 0.40),    # head
                (0.0, 2.39, 0.0, 0.16, 0.30, 0.16),    # neck
                (0.0, 1.95, 0.0, 0.36, 0.66, 0.36),    # torso
                (-0.17, 0.95, 0.0, 0.14, 1.50, 0.14),  # leg
                (0.17, 0.95, 0.0, 0.14, 1.50, 0.14),   # leg
            ]
            pts, faces = [], []
            for cx, cy, cz, sx, sy, sz in boxes:
                base = len(pts)
                for dx in (-sx / 2, sx / 2):
                    for dy in (-sy / 2, sy / 2):
                        for dz in (-sz / 2, sz / 2):
                            pts.append((cx + dx, cy + dy, cz + dz))
                for a, b, c in ((0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5),
                                (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6),
                                (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)):
                    faces.append((base + a, base + b, base + c))
            path.parent.mkdir(parents=True, exist_ok=True)
            return glb.write_glb(path, np.array(pts, dtype=np.float32),
                                 np.array(faces, dtype=np.uint64))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            made = fixtures.build(root / "fx")
            gates = proportion.gates_for(self.by_id["action:body"].run["data"])
            self.assertTrue(proportion.check_glb(box_figure(root / "figure.glb"), gates)["ok"])
            strip = proportion.check_glb(made["mesh"], gates)
            self.assertFalse(strip["ok"])
            self.assertIn("thigh_thick", strip["front"]["failed"])
            self.assertIn("calf_thick", strip["front"]["failed"])

    def test_the_sample_fill_widens_a_collapsed_band_pair(self):
        """The walk's fill must not pin a range to a point: a group's bound
        pair that samples to one number (the bands fields carry no
        defaults, so both ends sample to 1) is widened into a real range.
        A lone bound, and a pair whose fields carry real defaults, are
        left exactly as they sampled."""
        bands = {"kind": "group", "fields": [
            {"key": "front_head_min", "kind": "number"},
            {"key": "front_head_max", "kind": "number"},
            {"key": "front_thigh_max", "kind": "number"}]}
        filled = runner_mod._sample(bands)
        self.assertLess(filled["front_head_min"], 1)
        self.assertGreater(filled["front_head_max"], 1)
        self.assertEqual(filled["front_thigh_max"], 1)
        real = {"kind": "group", "fields": [
            {"key": "front_head_min", "kind": "number", "default": 0.75},
            {"key": "front_head_max", "kind": "number", "default": 1.2}]}
        self.assertEqual(runner_mod._sample(real),
                         {"front_head_min": 0.75, "front_head_max": 1.2})


class OpCaseTests(unittest.TestCase):
    """The op cases (gap audit 2, issues #443-#449): the layout bricks and
    the marching-squares step had no case, and case identity could not name
    an op. Each case derives from its smoke.yaml declaration, runs its op
    on a planted grid, and is judged by exact grid equality."""

    OP_IDS = ["op:layout-rules@layout-connect", "op:layout-rules@layout-grow",
              "op:layout-rules@layout-retract", "op:layout-rules@layout-smooth",
              "op:layout-rules@layout-sprinkle", "op:layout-rules@layout-cleanup",
              "op:marching-squares"]

    @classmethod
    def setUpClass(cls):
        cls.cases = {c.id: c for c in cases_mod.derive_cases()}

    def test_op_cases_derive_with_their_ids(self):
        for case_id in self.OP_IDS:
            case = self.cases[case_id]
            self.assertEqual(case.kind, "op")
            self.assertEqual(case.judge, "grid")
            self.assertEqual(case.workflows, ())
            self.assertEqual(case.models, ())
            self.assertIsNone(case.skip)
            self.assertTrue(case.scenario, case_id)

    def test_derivation_is_deterministic(self):
        again = {c.id: c.fingerprint for c in cases_mod.derive_cases()}
        for case_id in self.OP_IDS:
            self.assertEqual(again[case_id], self.cases[case_id].fingerprint)

    def test_a_changed_declaration_changes_the_fingerprint(self):
        decl = {"op": "layout-rules", "brick": "layout-connect", "grid": "connect"}
        base = cases_mod._op_case(decl)
        reseeded = cases_mod._op_case({**decl, "seed": 7})
        self.assertNotEqual(base.fingerprint, reseeded.fingerprint)
        other_grid = cases_mod._op_case({**decl, "grid": "grow"})
        self.assertNotEqual(base.fingerprint, other_grid.fingerprint)

    def test_brick_files_ride_in_the_fingerprint(self):
        """A brick case's payload names its brick's own files by hash — the
        workflow-file analog: editing a brick's rules re-proves its case."""
        for case_id in self.OP_IDS:
            case = self.cases[case_id]
            if case.run["brick"] is None:
                continue
            brick = case.parts["brick"]
            self.assertEqual(brick["id"], case.run["brick"])
            self.assertNotEqual(brick["brick_file"], "missing")
            self.assertNotEqual(brick["rules_file"], "missing")

    def test_each_brick_case_proves_its_brick(self):
        """The planted grid, run through the brick itself at the recorded
        seed, comes back as exactly the expected grid — and changed, so a
        brick that stopped working fails here even before a sweep runs."""
        from depthdriver.imaging import rewrite

        for case_id in self.OP_IDS:
            case = self.cases[case_id]
            if case.run["op"] != "layout-rules":
                continue
            got, report = rewrite.apply_brick(case.run["planted"], case.run["brick"],
                                              seed=case.run["seed"])
            self.assertEqual(got, case.run["expect"], case_id)
            self.assertGreater(report["changed"], 0, case_id)

    def test_cleanup_case_proves_every_stage(self):
        """The composition's named failure is a stage passing through: the
        cleanup report names each stage's changed count, and every one of
        the five bricks must have changed the grid in the chain."""
        from depthdriver.imaging import rewrite

        case = self.cases["op:layout-rules@layout-cleanup"]
        got, report = rewrite.apply_brick(case.run["planted"], "layout-cleanup",
                                          seed=case.run["seed"])
        self.assertEqual(got, case.run["expect"])
        stages = {p["brick"]: p["changed"] for p in report["passes"]}
        self.assertEqual(set(stages), {"layout-connect", "layout-sprinkle", "layout-grow",
                                       "layout-smooth", "layout-retract"})
        for brick, changed in stages.items():
            self.assertGreater(changed, 0, brick)

    def test_marching_case_covers_all_sixteen_neighbourhoods(self):
        from depthdriver.imaging import marching

        case = self.cases["op:marching-squares"]
        self.assertEqual(marching.dress(case.run["planted"]), case.run["expect"])
        flat = [m for row in case.run["expect"] for m in row]
        self.assertEqual(sorted(flat), list(range(16)))

    def test_grid_judge(self):
        expect = [[1, 0], [0, 1]]
        self.assertEqual(verdicts.judge_grid(expect, expect)["verdict"], "pass")
        wrong = verdicts.judge_grid([[1, 1], [0, 1]], expect, planted=[[0, 0], [0, 0]])
        self.assertEqual(wrong["verdict"], "fail")
        self.assertIn("(1, 0) is 1, expected 0", wrong["problems"][0])
        self.assertEqual(wrong["measurements"]["differing"], 1)
        self.assertEqual(verdicts.judge_grid(None, expect)["verdict"], "fail")
        self.assertEqual(verdicts.judge_grid([[1, 0]], expect)["verdict"], "fail")

    def test_grid_judge_reads_the_tileset(self):
        """The marching-squares case's TileSet leg (issue #1077): the
        scenario claims the wang TileSet file is written, so the judge
        reads the very text the runner writes — the honest export
        passes and records its tile count; an export missing a tile
        entry, carrying the wrong tile size, missing a terrain name or
        not a TileSet resource at all fails by name, where the grid's
        word alone once passed all four."""
        from depthdriver.imaging import marching

        case = self.cases["op:marching-squares"]
        text = marching.tileset_for(case.run["expect"], "res://smoke/marching-tileset.png",
                                    32, "first", "second")
        leg = {"text": text, "size": 32, "tiles": 16, "terrains": ("first", "second")}
        got = verdicts.judge_grid(case.run["expect"], case.run["expect"], tileset=leg)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["tileset_tiles"], 16)

        def fails(broken_text: str, needle: str):
            bad = verdicts.judge_grid(case.run["expect"], case.run["expect"],
                                      tileset={**leg, "text": broken_text})
            self.assertEqual(bad["verdict"], "fail", bad)
            self.assertTrue(any(needle in p for p in bad["problems"]), bad["problems"])

        fails(text.replace("3:3/0 = 0\n", ""), "15 tile entries")
        fails(text.replace("Vector2i(32, 32)", "Vector2i(16, 16)"), "tile size")
        fails(text.replace('"second"', '"other"'), "'second' terrain")
        fails("not a tileset at all", "not a TileSet resource")

    def test_marching_case_fails_on_a_broken_tileset_export(self):
        """The negative control through the runner (issue #1077): with
        the TileSet export broken — one tile entry dropped — the
        marching case's verdict fails on the TileSet leg even though
        the dressed grid is exactly right, and the file it kept is the
        broken text the judge read."""
        from unittest import mock

        from depthdriver.imaging import marching

        case = self.cases["op:marching-squares"]
        real = marching.tileset_for

        def broken(grid, path, size, first, second):
            return real(grid, path, size, first, second).replace("3:3/0 = 0\n", "")

        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        base = Path(td.name)
        made = fixtures.build(base / "fx")
        with mock.patch.object(marching, "tileset_for", broken):
            outcome = runner_mod.run_cases([case], client=FakeComfy(made["mesh"]),
                                           ledger_file=base / "smoke.json", wait_s=0,
                                           progress=lambda s: None, scratch_base=base / "run")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        self.assertTrue(any("TileSet" in p for p in row["problems"]), row["problems"])
        kept = [a["name"] for a in row["artifacts"]]
        self.assertIn("tileset.tres", kept)

    def test_op_cases_run_through_the_runner_and_ledger(self):
        """Whole op cases through the runner against the fake: every one
        passes, the ledger entry carries a request (so coverage reads the
        run as judged, not as a prompt-less redo), no VRAM peak is claimed
        for a run that loaded no model, and the marching case's kept
        outputs include the TileSet file."""
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        base = Path(td.name)
        made = fixtures.build(base / "fx")
        fake = FakeComfy(made["mesh"])
        ledger_file = base / "smoke.json"
        outcome = runner_mod.run_cases([self.cases[i] for i in self.OP_IDS],
                                       client=fake, ledger_file=ledger_file, wait_s=0,
                                       progress=lambda s: None, scratch_base=base / "run")
        rows = {r["case"]: r for r in outcome["results"]}
        for case_id in self.OP_IDS:
            self.assertEqual(rows[case_id]["verdict"], "pass", rows[case_id])
            self.assertIsNone(rows[case_id]["vram_mib"])
        doc = ledger_mod.load(ledger_file)
        cov = coverage_mod.coverage(doc)
        states = {r["id"]: r["state"] for r in cov["ops"]}
        self.assertEqual(states, {i: "pass" for i in self.OP_IDS})
        entry = doc["cases"]["op:marching-squares"]
        self.assertEqual(entry["measurements"]["tileset_tiles"], 16)
        kept = [a["name"] for a in entry["artifacts"]]
        self.assertIn("tileset.tres", kept)

    def test_op_cases_are_owed_on_a_fresh_ledger_and_counted_in_coverage(self):
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}})
        self.assertEqual({r["id"] for r in cov["ops"]}, set(self.OP_IDS))
        self.assertTrue(all(r["state"] == "never" for r in cov["ops"]))
        text = coverage_mod.render_text(cov, {})
        self.assertIn("Op cases (a programmatic op on a planted grid):", text)
        self.assertIn("Op cases covered: 0 of 7", text)
        # The headline counts keep their meaning: workflows and actions only.
        self.assertEqual(sum(cov["counts"].values()),
                         len(cov["workflows"]) + len(cov["actions"]))


class CommandCaseTests(unittest.TestCase):
    """export-dataset had no smoke reach at any level (issue #1080). The
    command case plants one approved picture and one rejected picture on
    the scratch game and judges the manifest's accounting. It is not an
    op case and it does not reuse the picture-export judge."""

    CASE_ID = "command:export-dataset"

    @classmethod
    def setUpClass(cls):
        cls.cases = {c.id: c for c in cases_mod.derive_cases()}

    def test_the_command_case_derives(self):
        case = self.cases[self.CASE_ID]
        self.assertEqual(case.kind, "command")
        self.assertEqual(case.judge, "dataset")
        self.assertEqual(case.workflows, ())
        self.assertEqual(case.models, ())
        self.assertIsNone(case.skip)
        self.assertEqual(case.run["command"], "export-dataset")
        self.assertEqual(case.run["expect"]["entries"], 1)
        self.assertEqual(case.run["expect"]["excluded"], 1)
        self.assertEqual(case.run["expect"]["rejected_reason"], "rejected in review")
        self.assertEqual(case.run["expect"]["schema"], "dd.dataset/1")
        self.assertNotEqual(case.parts["dataset"]["file"], "missing")
        self.assertTrue(case.scenario)

    def test_derivation_is_deterministic(self):
        again = {c.id: c.fingerprint for c in cases_mod.derive_cases()}
        self.assertEqual(again[self.CASE_ID], self.cases[self.CASE_ID].fingerprint)

    def test_a_changed_declaration_changes_the_fingerprint(self):
        decl = {"command": "export-dataset", "type": "item", "subject": "keeper",
                "name": "Keeper", "approved": "depthdriver/wip/gen/keeper-front.png",
                "rejected": "depthdriver/wip/gen/keeper-bad.png"}
        base = cases_mod._command_case(decl)
        other = cases_mod._command_case({**decl, "subject": "coin"})
        self.assertNotEqual(base.fingerprint, other.fingerprint)

    def test_an_unsettled_command_is_refused(self):
        with self.assertRaisesRegex(ValueError, "not 'export'"):
            cases_mod._command_case({"command": "export", "type": "item",
                                     "subject": "keeper", "name": "Keeper",
                                     "approved": "a.png", "rejected": "b.png"})

    def test_a_path_outside_the_game_is_refused(self):
        decl = {"command": "export-dataset", "type": "item", "subject": "keeper",
                "name": "Keeper", "approved": "../keeper.png",
                "rejected": "depthdriver/wip/gen/keeper-bad.png"}
        with self.assertRaisesRegex(ValueError, "inside the scratch game"):
            cases_mod._command_case(decl)

    def test_dataset_judge(self):
        expect = {"schema": "dd.dataset/1", "entries": 1, "excluded": 1,
                  "approved": "in.png", "rejected": "out.png",
                  "rejected_reason": "rejected in review", "quiet": []}
        good = {"schema": "dd.dataset/1",
                "entries": [{"path": "in.png", "file": "a.png", "caption_file": "a.txt",
                             "mask": "masks/a.png"}],
                "excluded": [{"path": "out.png", "reason": "rejected in review"}],
                "quiet": []}
        self.assertEqual(verdicts.judge_dataset(good, expect)["verdict"], "pass")
        self.assertEqual(verdicts.judge_dataset(None, expect)["verdict"], "fail")
        self.assertIn("no manifest", verdicts.judge_dataset("nope", expect)["problems"][0])
        missing_reason = {**good, "excluded": [{"path": "out.png", "reason": ""}]}
        refused = verdicts.judge_dataset(missing_reason, expect)
        self.assertEqual(refused["verdict"], "fail")
        self.assertTrue(any("no reason" in p for p in refused["problems"]))
        wrong = verdicts.judge_dataset({**good, "schema": "dd.dataset/0"}, expect)
        self.assertEqual(wrong["verdict"], "fail")
        self.assertIn("schema", wrong["problems"][0])

    def test_the_command_case_runs_through_the_runner(self):
        """The case through the runner against the fake: it passes, the
        ledger keeps the manifest, and no VRAM peak is claimed for a run
        that loaded no model."""
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        base = Path(td.name)
        made = fixtures.build(base / "fx")
        fake = FakeComfy(made["mesh"])
        ledger_file = base / "smoke.json"
        case = self.cases[self.CASE_ID]
        outcome = runner_mod.run_cases([case], client=fake, ledger_file=ledger_file,
                                       wait_s=0, progress=lambda s: None,
                                       scratch_base=base / "run")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertIsNone(row["vram_mib"])
        self.assertEqual(row["measurements"]["entries"], 1)
        self.assertEqual(row["measurements"]["excluded"], 1)
        doc = ledger_mod.load(ledger_file)
        kept = [a["name"] for a in doc["cases"][self.CASE_ID]["artifacts"]]
        self.assertIn("manifest.json", kept)
        cov = coverage_mod.coverage(doc)
        states = {r["id"]: r["state"] for r in cov["commands"]}
        self.assertEqual(states[self.CASE_ID], "pass")

    def test_the_command_case_is_owed_on_a_fresh_ledger(self):
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}})
        self.assertEqual([r["id"] for r in cov["commands"]], [self.CASE_ID])
        self.assertEqual(cov["commands"][0]["state"], "never")
        text = coverage_mod.render_text(cov, {})
        self.assertIn("Command cases (a data command on the scratch game):", text)
        self.assertIn("Command cases covered: 0 of 1", text)
        self.assertIn("Op cases covered: 0 of 7", text)
        self.assertEqual(sum(cov["counts"].values()),
                         len(cov["workflows"]) + len(cov["actions"]))


class VerdictTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)

    def test_vivid_picture_passes(self):
        got = verdicts.judge_picture(_checker(self.dir / "a.png"), expect_size=(256, 256))
        self.assertEqual(got["verdict"], "pass", got)
        self.assertGreater(got["measurements"]["saturation"], verdicts.SATURATION_FLOOR)

    def test_grayscale_picture_fails(self):
        """The founding bug: a fully desaturated output must fail, in words
        that name the colour loss."""
        im = Image.new("RGB", (64, 64), (120, 120, 120))
        for x in range(32):
            for y in range(64):
                im.putpixel((x, y), (200, 200, 200))
        path = self.dir / "gray.png"
        im.save(path)
        got = verdicts.judge_picture(path)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("grayscale" in p for p in got["problems"]), got["problems"])
        self.assertEqual(got["measurements"]["saturation"], 0.0)

    def test_wrong_size_and_blank_fail(self):
        got = verdicts.judge_picture(_checker(self.dir / "a.png", size=(64, 64)), expect_size=(256, 256))
        self.assertEqual(got["verdict"], "fail")
        blank = self.dir / "blank.png"
        Image.new("RGB", (64, 64), (90, 90, 200)).save(blank)
        self.assertEqual(verdicts.judge_picture(blank)["verdict"], "fail")

    def test_mottled_flat_field_fails(self):
        """Issue #467: a model that draws nothing returns the background
        colour with VAE mottling over it — varied enough to clear the
        blank line (the real field's brightness std measured 2.74 against
        the 2.0 floor, and the run passed) while holding no subject at
        all. The flat-colour line is what catches it: almost every pixel
        sits at the one most common colour."""
        import numpy as np

        rng = np.random.default_rng(467)
        arr = np.zeros((256, 256, 3), dtype=np.int64)
        arr[..., 0] = 233
        arr[..., 2] = 184
        arr += rng.normal(0, 7, arr.shape).round().astype(np.int64)
        path = self.dir / "field.png"
        Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB").save(path)
        stats = verdicts.picture_stats(path)
        self.assertGreater(stats["brightness_std"], verdicts.BLANK_STD, stats)
        self.assertLess(stats["elsewhere_share"], verdicts.FLAT_MIN_ELSEWHERE, stats)
        got = verdicts.judge_picture(path)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("flat colour" in p for p in got["problems"]), got["problems"])

    def test_picture_stats_records_mean_brightness(self):
        """Issue #1055: the measures gain the mean brightness (mean luma,
        0–255) beside the spread — the number the Smoke page's near-black
        label reads. A dark drawn picture and a bright field must land on
        opposite sides of the near-black line, and a saturated colour
        reads its luma, not its brightest channel: the magenta field
        below has a value-channel mean of 233 but stands mid-bright to
        an eye, and its recorded mean says so."""
        dark = self.dir / "dark.png"
        im = Image.new("RGB", (64, 64), (8, 8, 10))
        ImageDraw.Draw(im).ellipse([20, 16, 44, 48], fill=(40, 44, 52))
        im.save(dark)
        stats = verdicts.picture_stats(dark)
        self.assertIn("brightness_mean", stats)
        self.assertLess(stats["brightness_mean"], verdicts.NEAR_BLACK_BRIGHTNESS_MEAN, stats)
        self.assertGreater(stats["brightness_mean"], 0, stats)

        magenta = self.dir / "magenta.png"
        Image.new("RGB", (64, 64), (233, 0, 184)).save(magenta)
        stats = verdicts.picture_stats(magenta)
        self.assertAlmostEqual(stats["brightness_mean"], 90.6, delta=1.0, msg=str(stats))
        self.assertGreater(stats["brightness_mean"], verdicts.NEAR_BLACK_BRIGHTNESS_MEAN, stats)

        got = verdicts.judge_picture(dark)
        self.assertIn("brightness_mean", got["measurements"])

    def test_small_subject_on_a_plain_ground_passes(self):
        """The flat-colour line must not eat a real drawing for being
        mostly background: a subject covering a small share of the frame
        on a plain ground is still a picture of something."""
        path = self.dir / "subject.png"
        im = Image.new("RGB", (256, 256), (233, 0, 184))
        ImageDraw.Draw(im).ellipse([108, 88, 148, 168], fill=(189, 24, 24))
        im.save(path)
        got = verdicts.judge_picture(path)
        self.assertEqual(got["verdict"], "pass", got)

    def test_missing_and_undecodable_fail(self):
        self.assertEqual(verdicts.judge_picture(self.dir / "nope.png")["verdict"], "fail")
        bad = self.dir / "bad.png"
        bad.write_text("not a picture")
        self.assertEqual(verdicts.judge_picture(bad)["verdict"], "fail")

    def test_tile_seam_verdicts(self):
        ok = verdicts.judge_tile(_periodic(self.dir / "t.png"))
        self.assertEqual(ok["verdict"], "pass", ok)
        split = Image.new("RGB", (256, 256), (220, 30, 30))
        for x in range(128, 256):
            for y in range(256):
                split.putpixel((x, y), (30, 60, 160))
        path = self.dir / "split.png"
        split.save(path)
        got = verdicts.judge_tile(path)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("seam" in p for p in got["problems"]), got["problems"])

    def test_guide_verdicts(self):
        made = fixtures.build(self.dir / "fx")
        same = self.dir / "same.png"
        Image.open(made["silhouette"]).convert("RGB").save(same)
        self.assertEqual(verdicts.judge_guide(made["guide"], same)["verdict"], "pass")
        self.assertEqual(verdicts.judge_guide(made["guide"], made["card"])["verdict"], "fail")

    def test_guide_colour_waiver(self):
        """A silhouette redraw is near-grayscale by nature: judged with
        colour expected, the guide fixture's own drawing fails the
        saturation floor even though it keeps its guide perfectly; with
        the declared waiver (color=False) the same drawing passes on the
        guide check alone (issue #463)."""
        made = fixtures.build(self.dir / "fx")
        drawing = self.dir / "drawing.png"
        Image.open(made["guide"]).save(drawing)
        got = verdicts.judge_guide(made["guide"], drawing)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("grayscale" in p for p in got["problems"]), got["problems"])
        waived = verdicts.judge_guide(made["guide"], drawing, color=False)
        self.assertEqual(waived["verdict"], "pass", waived)

    def test_material_verdicts(self):
        """The completeness check is about the set, not the order the run
        saved its maps in: the full set passes in any order, and a set
        missing a role still fails. (The regression for issue #461: the
        sorted roles were compared against the unsorted want list, so a
        complete set failed while the problem printed the two lists as
        identical.)"""
        w, h = 24, 16
        alpha = Image.new("L", (w, h), 255)
        ImageDraw.Draw(alpha).rectangle([w // 2, 0, w, h], fill=128)

        def save(name, size, rgb):
            im = Image.new("RGBA", size, rgb + (255,))
            if size == (w, h):
                im.putalpha(alpha)
            path = self.dir / name
            im.save(path)
            return path

        before = save("before.png", (w, h), (200, 120, 60))
        maps = {role: save(f"{role}.png", (w, h), (100, 100, 100))
                for role in ("height", "roughness", "emissive")}
        lit = Image.new("RGBA", (w * 3 + 8, h), (0, 0, 0, 255))
        draw = ImageDraw.Draw(lit)
        for x in range(lit.width):
            v = 20 + (200 * x) // lit.width
            draw.line([(x, 0), (x, h)], fill=(v, v, v, 255))
        lit_path = self.dir / "lit.png"
        lit.save(lit_path)
        maps["lit"] = lit_path
        order = ["height", "roughness", "emissive", "lit"]
        got = verdicts.judge_material(before, [maps[r] for r in order], order)
        self.assertEqual(got["verdict"], "pass", got)
        shuffled = ["lit", "emissive", "height", "roughness"]
        got = verdicts.judge_material(before, [maps[r] for r in shuffled], shuffled)
        self.assertEqual(got["verdict"], "pass", got)
        short = ["height", "roughness", "emissive"]
        got = verdicts.judge_material(before, [maps[r] for r in short], short)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("full set" in p for p in got["problems"]), got["problems"])

    def test_material_preview_legibility_verdicts(self):
        """Issue #1235: the lit preview is the surface the set is approved
        from, so each panel's figure must read above its own ground. The
        renderer's own preview passes with per-panel readings recorded;
        the same preview with the fill and low panels' figures sunk to
        the backdrop fails naming those lights — even though the strip
        as a whole still varies plenty, which is all the old whole-strip
        read ever measured."""
        import numpy as np

        from depthdriver.imaging import material

        w = h = 64
        before_im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(before_im)
        draw.ellipse([12, 8, 52, 56], fill=(140, 90, 60, 255))
        draw.ellipse([20, 15, 38, 38], fill=(180, 130, 85, 255))
        draw.ellipse([38, 33, 50, 52], fill=(90, 60, 40, 255))
        before = self.dir / "before.png"
        before_im.save(before)
        maps = {}
        for role, im in material.material_maps(before_im).items():
            path = self.dir / f"{role}.png"
            im.save(path)
            maps[role] = path
        lit = material.lit_preview(before_im)
        lit_path = self.dir / "lit.png"
        lit.save(lit_path)
        maps["lit"] = lit_path
        order = ["height", "roughness", "emissive", "lit"]
        got = verdicts.judge_material(before, [maps[r] for r in order], order)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertIn("preview_panel_2_figure", got["measurements"])

        arr = np.asarray(lit).astype(np.int64)
        figure = np.asarray(before_im)[..., 3] >= 128
        for i in (1, 2):
            x0 = i * (w + material.PREVIEW_GAP)
            panel = arr[:, x0:x0 + w]
            panel[figure] = material.PREVIEW_BACKDROP
            arr[:, x0:x0 + w] = panel
        dark = self.dir / "lit-dark.png"
        Image.fromarray(arr.astype(np.uint8), "RGB").save(dark)
        maps["lit"] = dark
        got = verdicts.judge_material(before, [maps[r] for r in order], order)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("cool fill" in p and "illegible" in p
                            for p in got["problems"]), got["problems"])
        self.assertTrue(any("low light" in p and "illegible" in p
                            for p in got["problems"]), got["problems"])
        self.assertFalse(any("warm key" in p for p in got["problems"]),
                         got["problems"])

    def test_mesh_verdicts(self):
        made = fixtures.build(self.dir / "fx")
        got = verdicts.judge_mesh(made["mesh"])
        self.assertEqual(got["verdict"], "pass", got)
        self.assertGreater(got["measurements"]["verts"], 0)
        self.assertEqual(verdicts.judge_mesh(self.dir / "nope.glb")["verdict"], "fail")

    def test_mesh_one_body_verdicts(self):
        """The planted-defect pair for the workflow mesh reading: a GLB in
        two disconnected pieces fails judge_mesh with one_body on — the
        largest piece holds half of it, under the one-body line — and a
        one-piece GLB passes. The same fragmented file under the default
        (action-case) reading still passes: there the one-body numbers
        stay measurements, because the body/smooth drivers gate shape."""
        import numpy as np

        from depthdriver.mesh import glb

        tet = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]
        tet_faces = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3)]
        whole = glb.write_glb(self.dir / "whole.glb", np.array(tet), np.array(tet_faces))
        got = verdicts.judge_mesh(whole, one_body=True)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["pieces"], 1)
        # The suite's own mesh fixture is one body, and passes the strict
        # reading the workflow cases now get.
        made = fixtures.build(self.dir / "fx")
        self.assertEqual(verdicts.judge_mesh(made["mesh"], one_body=True)["verdict"], "pass")

        two = [(x + 5.0, y, z) for x, y, z in tet]
        frag = glb.write_glb(self.dir / "frag.glb", np.array(tet + two),
                             np.array(tet_faces + [(a + 4, b + 4, c + 4) for a, b, c in tet_faces]))
        got = verdicts.judge_mesh(frag, one_body=True)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertEqual(got["measurements"]["pieces"], 2)
        self.assertTrue(any("pieces" in p for p in got["problems"]), got["problems"])
        self.assertEqual(verdicts.judge_mesh(frag)["verdict"], "pass")

    def test_mesh_one_body_line_refuses_a_comparable_second_piece(self):
        """The one-body line's planted pair (issue #1077): the mesh
        scenarios promise "no extra bodies", but the old 0.6 line passed
        a second piece holding 38% of the vertices — a body, not the
        "small detached speck" its comment claimed. A two-piece mesh
        whose largest piece holds 62% now fails by name, and one whose
        largest holds 96% — a speck beside the body — still passes.
        The suite's honest mesh outputs read 1.0, so the 0.9 line
        passes them with the full margin the fixtures can show."""
        import numpy as np

        from depthdriver.mesh import glb

        def strip(rungs: int, x0: float):
            pts = []
            for i in range(rungs + 1):
                pts.append((x0, (i + 0.5) / (rungs + 1), 0.0))
                pts.append((x0 + 0.1, (i + 0.5) / (rungs + 1), 0.0))
            faces = []
            for i in range(rungs):
                a, b, c, d = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
                faces.append((a, b, c))
                faces.append((b, d, c))
            return pts, faces

        def two_piece(name: str, big_rungs: int, small_rungs: int):
            pts_a, faces_a = strip(big_rungs, 0.0)
            pts_b, faces_b = strip(small_rungs, 5.0)
            off = len(pts_a)
            return glb.write_glb(
                self.dir / name, np.array(pts_a + pts_b),
                np.array(faces_a + [(a + off, b + off, c + off) for a, b, c in faces_b]))

        # 62 of 100 vertices in the largest piece: the second piece is
        # 38% of the body — over the old line's tolerance, under no
        # honest reading of "no extra bodies".
        comparable = two_piece("comparable.glb", 30, 18)
        got = verdicts.judge_mesh(comparable, one_body=True)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertEqual(got["measurements"]["pieces"], 2)
        self.assertEqual(got["measurements"]["one_body_share"], 0.62)
        self.assertTrue(any("62%" in p and "90%" in p for p in got["problems"]),
                        got["problems"])
        # 96 of 100: a detached speck beside one body passes.
        speck = two_piece("speck.glb", 47, 1)
        got = verdicts.judge_mesh(speck, one_body=True)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["one_body_share"], 0.96)

    # The fed figure's parts, as fixtures.figure_mesh builds them:
    # (centre, size) per box — head, torso, raised arm, lowered arm,
    # two legs.
    _FIGURE_BOXES = [
        ((0.0, 1.78, 0.0), (0.34, 0.34, 0.34)), ((0.0, 1.22, 0.0), (0.44, 0.78, 0.24)),
        ((0.48, 1.52, 0.0), (0.42, 0.12, 0.12)), ((-0.33, 1.28, 0.0), (0.12, 0.48, 0.12)),
        ((-0.11, 0.42, 0.0), (0.15, 0.84, 0.15)), ((0.11, 0.42, 0.0), (0.15, 0.84, 0.15)),
    ]

    def _bridged_boxes(self, name: str):
        """The fixture figure with a joining triangle from the torso
        to every other part, so the boxes read as one piece — the
        shape of a real fed body, which is one surface."""
        import numpy as np

        from depthdriver.mesh import glb

        made = fixtures.build(self.dir / "fx-bridge")
        pts, faces = glb.load(made["figure_mesh"])
        extra = [(8, 8 * part, 9) for part in (0, 2, 3, 4, 5)]
        return glb.write_glb(self.dir / name, pts,
                             np.concatenate([faces, np.array(extra)]))

    def _rounded_figure(self, name: str):
        """The fed figure refined the least a real refine refines it:
        every box part rounded to an ellipsoid of the same centre and
        size, the parts joined into one piece."""
        import math

        import numpy as np

        from depthdriver.mesh import glb

        pts: list = []
        faces: list = []
        for (cx, cy, cz), (sx, sy, sz) in self._FIGURE_BOXES:
            base = len(pts)
            nu, nv = 10, 8
            for i in range(nu + 1):
                th = math.pi * i / nu
                for j in range(nv):
                    ph = 2 * math.pi * j / nv
                    pts.append((cx + sx / 2 * math.sin(th) * math.cos(ph),
                                cy + sy / 2 * math.cos(th),
                                cz + sz / 2 * math.sin(th) * math.sin(ph)))
            for i in range(nu):
                for j in range(nv):
                    a = base + i * nv + j
                    b = base + i * nv + (j + 1) % nv
                    c = base + (i + 1) * nv + j
                    d = base + (i + 1) * nv + (j + 1) % nv
                    faces += [(a, c, b), (b, c, d)]
            if base:
                # One bridge face per part, reaching back to the part
                # before it (its first two vertices) so the parts read
                # as one piece. (The face this replaced named vertices
                # 88 and 89 for every part — for the second part it was
                # degenerate, and the first part stood unjoined: the
                # figure read two pieces at a 0.83 share, which the
                # 0.6 one-body line waved through and the #1077 line
                # refuses.)
                faces.append((base - 88, base, base - 87))
        return glb.write_glb(self.dir / name, np.array(pts), np.array(faces))

    def test_refine_verdicts(self):
        """Issue #1071: a refine's claim is the change, and neither
        layer measured it — the mesh judge read only the output, the
        review never saw the input body — so a refine returning its
        input byte-for-byte passed in full. With the fed body read
        against the return: an untouched return fails as unchanged,
        a one-cell nudge fails under the same line, a different-sized
        body fails on its extents, and the least real refinement of
        the box figure (its parts rounded) passes. Without a fed
        body the mesh reading is exactly what it was."""
        import shutil

        import numpy as np

        from depthdriver.mesh import glb

        made = fixtures.build(self.dir / "fx")
        before = made["figure_mesh"]

        untouched = self.dir / "untouched.glb"
        shutil.copyfile(before, untouched)
        got = verdicts.judge_mesh(untouched, before=before)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("came back unchanged" in p for p in got["problems"]), got["problems"])
        self.assertEqual(got["measurements"]["silhouette_delta"], 0)
        self.assertEqual(got["measurements"]["fed_verts"], 48)
        # The plain mesh reading — every other mesh case's — is
        # untouched by the new leg: the same file passes it.
        self.assertEqual(verdicts.judge_mesh(untouched)["verdict"], "pass")

        pts, faces = glb.load(before)
        nudged = [(x + (0.01 if x > 0 else -0.01 if x < 0 else 0.0), y, z)
                  for x, y, z in pts.tolist()]
        got = verdicts.judge_mesh(
            glb.write_glb(self.dir / "nudged.glb", np.array(nudged), faces), before=before)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("came back unchanged" in p for p in got["problems"]), got["problems"])

        stretched = [(0.15 + (x - 0.15) * 1.6, y, z) for x, y, z in pts.tolist()]
        got = verdicts.judge_mesh(
            glb.write_glb(self.dir / "stretched.glb", np.array(stretched), faces), before=before)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("extent" in p for p in got["problems"]), got["problems"])

        rounded = self._rounded_figure("rounded.glb")
        got = verdicts.judge_mesh(rounded, before=before)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertGreater(got["measurements"]["silhouette_delta"],
                           verdicts.REFINE_MIN_SILHOUETTE_DELTA)

        # The workflow shape of the same proof: one connected fed
        # body, returned untouched — the one-body check passes it,
        # so the change read is the leg that must catch it; and the
        # rounded refinement passes the strict reading whole.
        connected = self._bridged_boxes("connected.glb")
        copy = self.dir / "connected-copy.glb"
        shutil.copyfile(connected, copy)
        got = verdicts.judge_mesh(copy, one_body=True, before=connected)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("came back unchanged" in p for p in got["problems"]), got["problems"])
        self.assertFalse(any("pieces" in p for p in got["problems"]), got["problems"])
        got = verdicts.judge_mesh(rounded, one_body=True, before=connected)
        self.assertEqual(got["verdict"], "pass", got)

    def test_review_and_audio_verdicts(self):
        self.assertEqual(verdicts.judge_review("")["verdict"], "fail")
        self.assertEqual(verdicts.judge_review("a red square on green")["verdict"], "pass")
        small = self.dir / "a.wav"
        small.write_bytes(b"x" * 100)
        self.assertEqual(verdicts.judge_audio(small)["verdict"], "fail")
        big = self.dir / "b.wav"
        big.write_bytes(b"x" * 4096)
        # Bytes that are not audio at all fail as a decode failure now
        # (issue #923): before the judge read content, this file stood
        # as unjudged on its size alone.
        got = verdicts.judge_audio(big)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("does not decode" in p for p in got["problems"]), got["problems"])

    def test_audio_verdicts_fail_the_hollow_shapes_by_name(self):
        """Issue #923: the shapes that stood where a real sound stands
        under the existence-only judge now fail, each named — silence,
        a stub, one unvarying test tone, and a return at under half
        the asked length."""
        import wave as wave_mod

        silent = self.dir / "silent.wav"
        with wave_mod.open(str(silent), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"\x00\x00" * 22050)
        got = verdicts.judge_audio(silent)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("silent" in p for p in got["problems"]), got["problems"])

        tone = verdicts.judge_audio(_tone_wav(self.dir / "tone.wav"))
        self.assertEqual(tone["verdict"], "fail", tone)
        self.assertTrue(any("unvarying tone" in p for p in tone["problems"]), tone["problems"])
        self.assertGreater(tone["measurements"]["line_share"], verdicts.AUDIO_TONE_LINE_SHARE)

        stub = verdicts.judge_audio(_content_wav(self.dir / "stub.wav", seconds=0.1))
        self.assertEqual(stub["verdict"], "fail", stub)
        self.assertTrue(any("stub" in p for p in stub["problems"]), stub["problems"])

        short = verdicts.judge_audio(_content_wav(self.dir / "short.wav", seconds=0.5),
                                     expect_seconds=2.0)
        self.assertEqual(short["verdict"], "fail", short)
        self.assertTrue(any("under half the asked length" in p for p in short["problems"]),
                        short["problems"])

        missing = verdicts.judge_audio(self.dir / "never-saved.wav")
        self.assertEqual(missing["verdict"], "fail", missing)

    def test_audio_verdicts_read_real_shapes_as_unjudged(self):
        """The sounds the content lines were calibrated wide of: a
        made cue (the fake's sweep-and-thuds shape) and the #636
        ace-step artifact's shape — a quiet sustained two-tone pad
        with a silent tail — both stand as unjudged, their
        measurements recorded. A machine check proves a real sound,
        never the asked sound."""
        made = verdicts.judge_audio(_content_wav(self.dir / "cue.wav", seconds=2.0),
                                    expect_seconds=2.0)
        self.assertEqual(made["verdict"], "unjudged", made)
        self.assertAlmostEqual(made["measurements"]["seconds"], 2.0, places=2)
        self.assertGreater(made["measurements"]["sounding_share"], 0.9)
        self.assertGreater(made["measurements"]["peak_db"], verdicts.AUDIO_PEAK_FLOOR_DB)

        import math
        import wave as wave_mod

        import numpy as np

        rate = 22050
        samples = np.zeros(rate * 30)
        for sec in range(25):
            t = np.arange(rate) / rate
            swell = 0.75 + 0.25 * math.sin(2 * math.pi * sec / 4.0)
            tone = (np.sin(2 * np.pi * 110 * (t + sec))
                    + 0.6 * np.sin(2 * np.pi * 165 * (t + sec)))
            amp = 0.42 if sec in (7, 18) else 0.055 * swell
            samples[sec * rate:(sec + 1) * rate] = amp * tone / 1.6
        pad = self.dir / "pad.wav"
        with wave_mod.open(str(pad), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes())
        got = verdicts.judge_audio(pad, expect_seconds=30.0)
        self.assertEqual(got["verdict"], "unjudged", got)
        self.assertLess(got["measurements"]["line_share"], verdicts.AUDIO_TONE_LINE_SHARE)
        self.assertGreater(got["measurements"]["level_spread_db"],
                           verdicts.AUDIO_TONE_LEVEL_SPREAD_DB)

    def test_preview_verdicts(self):
        """The preview judge: the sheet must be exactly the compare montage
        of the pair the run named — a true montage passes, a sheet of the
        wrong shape fails, and a run that named no after picture fails."""
        from depthdriver.imaging import compare

        made = fixtures.build(self.dir / "fx")
        before, after = made["card"], made["silhouette"]
        sheet = self.dir / "sheet.png"
        with Image.open(before) as b, Image.open(after) as a:
            compare.montage([b.convert("RGBA"), a.convert("RGBA")],
                            labels=["Before", "After"]).save(sheet)
        got = verdicts.judge_preview(before, after, sheet)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertIn("cell", got["measurements"])
        # No before named: the blank panel takes the after picture's size,
        # and the sheet of that shape still passes.
        blank = self.dir / "blank-sheet.png"
        with Image.open(after) as a:
            compare.montage([Image.new("RGBA", a.size, (0, 0, 0, 0)), a.convert("RGBA")],
                            labels=["Before", "After"]).save(blank)
        self.assertEqual(verdicts.judge_preview(None, after, blank)["verdict"], "pass")
        # The after picture alone is not the montage of the pair.
        self.assertEqual(verdicts.judge_preview(before, after, after)["verdict"], "fail")
        self.assertEqual(verdicts.judge_preview(before, None, sheet)["verdict"], "fail")
        self.assertEqual(verdicts.judge_preview(before, after, self.dir / "nope.png")["verdict"], "fail")

    def test_review_verdict_checks_the_answer_against_the_card(self):
        """With the card's expectation carried by the case, a reply is
        judged on whether it names what the card shows: the right answer
        passes, a fluent wrong one fails, and a partial one names what it
        missed."""
        expect = {"shapes": list(fixtures.CARD_SHAPES),
                  "colours": list(fixtures.CARD_COLOURS)}
        right = ("It shows a red square, a blue circle, a yellow triangle "
                 "and a purple rectangle on a green background.")
        self.assertEqual(verdicts.judge_review(right, expect=expect)["verdict"], "pass")
        banana = verdicts.judge_review("It shows a banana.", expect=expect)
        self.assertEqual(banana["verdict"], "fail")
        self.assertIn("square", banana["measurements"]["answer_missing"])
        partial = verdicts.judge_review("A red square and a blue circle on green.",
                                        expect=expect)
        self.assertEqual(partial["verdict"], "fail")
        self.assertEqual(sorted(partial["measurements"]["answer_missing"]),
                         ["purple", "rectangle", "triangle", "yellow"])

    def _target_card(self, name: str, size: int = 256) -> Path:
        """The card with the change made: the fixture card with its circle
        painted yellow — the picture a correct repaint comes back as."""
        made = fixtures.build(self.dir / f"fx-{name}")
        im = Image.open(made["card"] if size == 256 else made[f"card{size}"]).convert("RGB")
        s = size // 256
        ImageDraw.Draw(im).ellipse([140 * s, 30 * s, 235 * s, 125 * s], fill=(245, 200, 25))
        path = self.dir / name
        im.save(path)
        return path

    def test_figure_verdicts(self):
        """The figure judge (issue #1068): the reference redrawn with
        its cloak passes; the reference returned untouched fails on
        the missing cloak; the mirrored figure fails on the raised
        arm's side; an empty ground fails for want of a figure."""
        import numpy as np

        made = fixtures.build(self.dir / "fx-figure")
        plain = Image.open(made["silhouette"]).convert("RGB")

        def saved(im, name, cloak=False):
            out = im.copy()
            if cloak:
                # The cloak recolours the figure's own lower body —
                # the silhouette itself does not move.
                arr = np.asarray(out).copy()
                figure = (np.abs(arr.astype(np.int32)
                                 - np.array([255, 0, 255])).max(axis=2) > 60)
                arr[figure & (np.indices(arr.shape[:2])[0] >= 95)] = (200, 30, 30)
                out = Image.fromarray(arr)
            path = self.dir / name
            out.save(path)
            return path

        got = verdicts.judge_figure(saved(plain, "cloaked.png", cloak=True))
        self.assertEqual(got["verdict"], "pass", got)
        got = verdicts.judge_figure(saved(plain, "untouched.png"))
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("cloak" in p for p in got["problems"]), got["problems"])
        flipped = plain.transpose(Image.FLIP_LEFT_RIGHT)
        got = verdicts.judge_figure(saved(flipped, "mirrored.png", cloak=True))
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("raised arm" in p for p in got["problems"]), got["problems"])
        blank = Image.new("RGB", (256, 256), (255, 0, 255))
        got = verdicts.judge_figure(saved(blank, "blank.png"))
        self.assertEqual(got["verdict"], "fail")

    def test_card_verdicts(self):
        """The card judge: the target card passes at either drawn size;
        the unedited card fails naming the circle (the change was not
        made); a picture that kept nothing of the card fails on layout."""
        expect = {"regions": {**fixtures.CARD_REGION_COLOURS, "circle": "yellow"},
                  "changed": "circle"}
        got = verdicts.judge_card(self._target_card("target.png"), expect=expect)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["region_circle"], "yellow")
        got = verdicts.judge_card(self._target_card("target-1024.png", 1024), expect=expect)
        self.assertEqual(got["verdict"], "pass", got)
        made = fixtures.build(self.dir / "fx-raw")
        got = verdicts.judge_card(made["card"], expect=expect)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("circle" in p and "blue" in p for p in got["problems"]),
                        got["problems"])
        got = verdicts.judge_card(_checker(self.dir / "noise.png"), expect=expect)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("square" in p for p in got["problems"]), got["problems"])

    def _repainted_card(self, name: str, box: list, rgb: tuple) -> Path:
        """The fixture card with one shape repainted in an exact colour —
        the picture a drifted edit comes back as."""
        made = fixtures.build(self.dir / f"fx-{name}")
        im = Image.open(made["card"]).convert("RGB")
        ImageDraw.Draw(im).rectangle(box, fill=rgb)
        path = self.dir / name
        im.save(path)
        return path

    def test_card_region_colour_drift_fails(self):
        """Issue #1230: the word read passes a hue that rotates inside
        its band — the ledger's edit cases drifted the card's purple
        (150, 40, 200) to (180, 69, 203) and its red (230, 40, 30) to
        (250, 53, 38), machine-passed. The measured region read fails
        both, naming the region and the two colours."""
        expect = {"regions": dict(fixtures.CARD_REGION_COLOURS)}
        drifted = self._repainted_card("drift-purple.png", [150, 180, 240, 225],
                                       (180, 69, 203))
        got = verdicts.judge_card(drifted, expect=expect)
        self.assertEqual(got["measurements"]["region_rectangle"], "purple")
        self.assertEqual(got["measurements"]["region_rectangle_rgb"], "180, 69, 203")
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("rectangle" in p and "150, 40, 200" in p
                            for p in got["problems"]), got["problems"])
        drifted = self._repainted_card("drift-red.png", [16, 16, 110, 110],
                                       (250, 53, 38))
        got = verdicts.judge_card(drifted, expect=expect)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("square" in p and "drifted" in p
                            for p in got["problems"]), got["problems"])

    def test_card_region_colour_within_tolerance_passes(self):
        """A repaint a few points off the card's colour is still that
        colour: the read's line is the ledger's drifts, not exactness."""
        expect = {"regions": dict(fixtures.CARD_REGION_COLOURS)}
        near = self._repainted_card("near-purple.png", [150, 180, 240, 225],
                                    (158, 47, 193))
        got = verdicts.judge_card(near, expect=expect)
        self.assertEqual(got["verdict"], "pass", got)

    def test_card_changed_region_colour_must_land(self):
        """The changed region is measured against the named colour's
        exact card colour: a yellow 20 points off is the word but not
        the colour the ask named."""
        expect = {"regions": {**fixtures.CARD_REGION_COLOURS, "circle": "yellow"},
                  "changed": "circle"}
        made = fixtures.build(self.dir / "fx-drift-change")
        im = Image.open(made["card"]).convert("RGB")
        ImageDraw.Draw(im).ellipse([140, 30, 235, 125], fill=(225, 190, 40))
        path = self.dir / "drift-change.png"
        im.save(path)
        got = verdicts.judge_card(path, expect=expect)
        self.assertEqual(got["measurements"]["region_circle"], "yellow")
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("circle" in p and "245, 200, 25" in p
                            for p in got["problems"]), got["problems"])

    def _strip(self, name: str, cells: list) -> Path:
        """A horizontal strip from per-cell pictures (the silhouette
        fixture, or a blank/texture stand-in), at the frames-2d run size."""
        im = Image.new("RGB", (256 * len(cells), 256), (210, 210, 205))
        for i, cell in enumerate(cells):
            im.paste(cell, (i * 256, 0))
        path = self.dir / name
        im.save(path)
        return path

    def test_strip_verdicts(self):
        """The strip judge: a strip of figure frames passes; a strip with
        an empty frame or an edge-to-edge frame fails, naming the frame."""
        made = fixtures.build(self.dir / "fx")
        figure = Image.open(made["silhouette"]).convert("RGB")
        good = self._strip("good.png", [figure] * 4)
        got = verdicts.judge_strip(good, frames=4, expect_size=(1024, 256))
        self.assertEqual(got["verdict"], "pass", got)
        blank = Image.new("RGB", (256, 256), (210, 210, 205))
        gappy = self._strip("gappy.png", [figure, blank, figure, figure])
        got = verdicts.judge_strip(gappy, frames=4, expect_size=(1024, 256))
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("frame(s) 2" in p for p in got["problems"]), got["problems"])
        texture = _periodic(self.dir / "cell.png")
        full = self._strip("full.png", [Image.open(texture).convert("RGB")] * 4)
        got = verdicts.judge_strip(full, frames=4, expect_size=(1024, 256))
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("edge to edge" in p for p in got["problems"]), got["problems"])

    def _anim_cell(self, arm_dy=0, foot_dx=0, scarf=(205, 35, 35)):
        """One 256px animation frame: a standing figure with a red scarf
        (its accent), feet on a ground line — the frames-2d shape at the
        case's own cell size."""
        im = Image.new("RGB", (256, 256), (210, 210, 205))
        d = ImageDraw.Draw(im)
        d.ellipse([108, 12, 148, 52], fill=(200, 160, 120))
        d.rectangle([96, 52, 160, 140], fill=(40, 50, 120))
        d.rectangle([96, 52, 160, 72], fill=scarf)
        d.rectangle([160, 60 + arm_dy, 236, 84 + arm_dy], fill=(200, 160, 120))
        d.rectangle([100, 140, 120, 212], fill=(60, 60, 60))
        d.rectangle([136, 140, 156, 212], fill=(60, 60, 60))
        d.rectangle([96 + foot_dx, 212, 124 + foot_dx, 224], fill=(20, 20, 20))
        d.rectangle([132 + foot_dx, 212, 160 + foot_dx, 224], fill=(20, 20, 20))
        return im

    def test_anim_verdicts(self):
        """The anim judge: a clean strip passes with the QA measurements
        recorded; a strip whose later frames lose the accent colour, or
        whose feet are dragged sideways, fails naming the defect."""
        good = self._strip("anim-good.png", [self._anim_cell(arm_dy=dy) for dy in (0, 12, 24, 12)])
        got = verdicts.judge_anim(good, frames=4, expect_size=(1024, 256))
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["anim_accent_colour"], "red")
        self.assertGreater(got["measurements"]["anim_accent_retention"], 0.9)
        self.assertEqual(got["measurements"]["anim_max_contact_drift_px"], 0.0)
        drifted = self._strip("anim-drift.png", [self._anim_cell(arm_dy=0), self._anim_cell(arm_dy=12),
                                                 self._anim_cell(arm_dy=24, scarf=(40, 80, 220)),
                                                 self._anim_cell(arm_dy=12, scarf=(40, 80, 220))])
        got = verdicts.judge_anim(drifted, frames=4, expect_size=(1024, 256))
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("accent colour" in p for p in got["problems"]), got["problems"])
        dragged = self._strip("anim-drag.png", [self._anim_cell(arm_dy=0), self._anim_cell(arm_dy=12),
                                                self._anim_cell(arm_dy=24, foot_dx=28),
                                                self._anim_cell(arm_dy=12, foot_dx=28)])
        got = verdicts.judge_anim(dragged, frames=4, expect_size=(1024, 256))
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("ground contact jumps" in p for p in got["problems"]), got["problems"])

    def test_inpaint_verdicts(self):
        """The inpaint judge: an honest masked edit passes (the disc
        filled with the card's green, everything outside untouched,
        re-encode-level noise outside tolerated); a repaint that leaks
        outside the mask fails naming the leak, the input handed
        straight back fails naming the covered content it kept, and a
        fill in a different green fails naming the field it missed."""
        import numpy as np

        made = fixtures.build(self.dir / "fx-inpaint")
        card, mask = made["card"], made["mask"]
        with Image.open(card) as im:
            base = np.asarray(im.convert("RGB")).copy()
        region = np.asarray(Image.open(mask).convert("RGB"))[..., 0] >= 128
        honest = base.copy()
        honest[region] = (24, 120, 60)
        rng = np.random.default_rng(7)
        noise = rng.integers(-8, 9, size=honest.shape)
        honest = np.where(region[..., None], honest,
                          np.clip(honest.astype(int) + noise, 0, 255)).astype(np.uint8)
        good = self.dir / "inpaint-good.png"
        Image.fromarray(honest, "RGB").save(good)
        got = verdicts.judge_inpaint(card, mask, good, expect_size=(256, 256))
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["outside_changed_share"], 0.0)
        self.assertGreater(got["measurements"]["content_changed_share"], 0.9)
        self.assertGreater(got["measurements"]["field_match_share"], 0.9)
        leaked = base.copy()
        leaked[region] = (24, 120, 60)
        leaked[30:70, 30:70] = (30, 80, 235)   # the red square, outside the mask
        bad = self.dir / "inpaint-leak.png"
        Image.fromarray(leaked, "RGB").save(bad)
        got = verdicts.judge_inpaint(card, mask, bad)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("outside the mask" in p for p in got["problems"]), got["problems"])
        got = verdicts.judge_inpaint(card, mask, card)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("still holds what it covered" in p for p in got["problems"]),
                        got["problems"])
        # Issue #1231: a glowing disc replaces the covered content and
        # stays inside the mask, and still is not the field's green.
        glow = base.copy()
        glow[region] = (0, 198, 79)
        disc = self.dir / "inpaint-glow.png"
        Image.fromarray(glow, "RGB").save(disc)
        got = verdicts.judge_inpaint(card, mask, disc)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("does not match the field" in p for p in got["problems"]),
                        got["problems"])

    def _wang_blend(self, g, s, region, width):
        """A composite of the two Wang materials across the mask's
        edge: the stone's share ramps linearly from 0 to 1 over
        `width` pixels on each side of the edge; width=None pastes it
        in whole — the stencil."""
        import numpy as np

        from depthdriver.imaging._mask import erode
        if width is None:
            return np.where(region[..., None], s, g).astype(np.uint8)
        dist = np.zeros(region.shape, dtype=float)
        cur = region
        for d in range(1, width + 1):
            nxt = erode(cur, 1)
            dist[cur & ~nxt] = d
            cur = nxt
        dist[cur] = width + 1
        cur = ~region
        for d in range(1, width + 1):
            nxt = erode(cur, 1)
            dist[cur & ~nxt] = -d
            cur = nxt
        dist[cur] = -(width + 1)
        alpha = np.clip((dist + width) / (2 * width), 0, 1)
        out = alpha[..., None] * s.astype(float) + (1 - alpha[..., None]) * g.astype(float)
        return out.astype(np.uint8)

    def test_wangmask_verdicts(self):
        """The Wang placement judge: an honest blend passes (the stone
        inside the disc, the grass outside, the join ramped across the
        blend band); the materials swapped fail on both sides, and an
        all-grass output fails inside the mask."""
        import numpy as np

        made = fixtures.build(self.dir / "fx-wang")
        grass, stone, mask = made["grass"], made["stone"], made["mask"]
        region = np.asarray(Image.open(mask).convert("RGB"))[..., 0] >= 128
        g = np.asarray(Image.open(grass).convert("RGB"))
        s = np.asarray(Image.open(stone).convert("RGB"))
        good = self.dir / "wang-good.png"
        Image.fromarray(self._wang_blend(g, s, region, 10), "RGB").save(good)
        got = verdicts.judge_wangmask(grass, stone, mask, good, expect_size=(256, 256))
        self.assertEqual(got["verdict"], "pass", got)
        self.assertGreater(got["measurements"]["inside_grey_share"], 0.9)
        self.assertGreater(got["measurements"]["outside_green_share"], 0.9)
        bad = self.dir / "wang-swapped.png"
        Image.fromarray(np.where(region[..., None], g, s).astype(np.uint8), "RGB").save(bad)
        got = verdicts.judge_wangmask(grass, stone, mask, bad)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("did not land inside the mask" in p for p in got["problems"]),
                        got["problems"])
        self.assertTrue(any("did not hold outside the mask" in p for p in got["problems"]),
                        got["problems"])
        got = verdicts.judge_wangmask(grass, stone, mask, grass)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("did not land inside the mask" in p for p in got["problems"]),
                        got["problems"])
        got = verdicts.judge_wangmask(grass, stone, mask, stone)
        self.assertEqual(got["verdict"], "fail")

    def test_wangmask_blend_verdicts(self):
        """Issue #1232: placement is not transition. A stencil paste —
        the stone set into the grass whole, its character intact —
        passes placement and fails the blend reads: the edge is a
        traceable line and the band carries no intermix. A ramp too
        narrow to intermingle across the band fails the intermix read
        alone; a washed-out inset (flattened, lifted stone, honestly
        ramped) fails the character reads alone; a ramp across most
        of the band passes everything."""
        import numpy as np

        made = fixtures.build(self.dir / "fx-wang-blend")
        grass, stone, mask = made["grass"], made["stone"], made["mask"]
        region = np.asarray(Image.open(mask).convert("RGB"))[..., 0] >= 128
        g = np.asarray(Image.open(grass).convert("RGB"))
        s = np.asarray(Image.open(stone).convert("RGB"))

        stencil = self.dir / "wang-stencil.png"
        Image.fromarray(self._wang_blend(g, s, region, None), "RGB").save(stencil)
        got = verdicts.judge_wangmask(grass, stone, mask, stencil)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("still a line in the output" in p for p in got["problems"]),
                        got["problems"])
        self.assertTrue(any("do not intermingle" in p for p in got["problems"]),
                        got["problems"])
        self.assertFalse(any("character did not survive" in p for p in got["problems"]),
                         got["problems"])
        self.assertGreater(got["measurements"]["edge_step_share"], 0.9)
        self.assertEqual(got["measurements"]["inside_band_green_share"], 0.0)

        narrow = self.dir / "wang-narrow.png"
        Image.fromarray(self._wang_blend(g, s, region, 3), "RGB").save(narrow)
        got = verdicts.judge_wangmask(grass, stone, mask, narrow)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("do not intermingle" in p for p in got["problems"]),
                        got["problems"])
        self.assertFalse(any("still a line in the output" in p for p in got["problems"]),
                         got["problems"])

        flat = 0.4 * (s.astype(float) - s.astype(float).mean(axis=(0, 1))) \
            + s.astype(float).mean(axis=(0, 1)) + 42
        washed = self.dir / "wang-washed.png"
        Image.fromarray(self._wang_blend(g, flat.astype(np.uint8), region, 10),
                        "RGB").save(washed)
        got = verdicts.judge_wangmask(grass, stone, mask, washed)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("character did not survive" in p for p in got["problems"]),
                        got["problems"])
        self.assertTrue(any("colour did not survive" in p for p in got["problems"]),
                        got["problems"])
        self.assertFalse(any("still a line in the output" in p for p in got["problems"]),
                         got["problems"])
        self.assertFalse(any("do not intermingle" in p for p in got["problems"]),
                         got["problems"])
        self.assertLess(got["measurements"]["inside_contrast_ratio"], 0.6)
        self.assertGreater(got["measurements"]["inside_colour_shift"], 0.75)

        mid = self.dir / "wang-mid.png"
        Image.fromarray(self._wang_blend(g, s, region, 6), "RGB").save(mid)
        got = verdicts.judge_wangmask(grass, stone, mask, mid)
        self.assertEqual(got["verdict"], "pass", got)

    def test_sheet_verdicts(self):
        """The sheet judge: a packed sheet that matches the spec the
        handler recorded passes, with the anim judge's measurements
        over its frames; a missing spec, a wrong frame count, a wrong
        cell size and an empty frame each fail, naming the defect."""
        cells = [self._anim_cell(arm_dy=dy) for dy in (0, 12, 24, 12)]
        good = self._strip("sheet-good.png", cells)
        spec = {"count": 4, "columns": 4, "w": 256, "h": 256, "origin": [0, 0]}
        got = verdicts.judge_sheet(good, spec=spec, frames=4)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["sheet_cell"], [256, 256])
        self.assertEqual(got["measurements"]["anim_max_contact_drift_px"], 0.0)
        got = verdicts.judge_sheet(good, spec=None, frames=4)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("no sheet spec" in p for p in got["problems"]), got["problems"])
        got = verdicts.judge_sheet(good, spec={**spec, "count": 3}, frames=4)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("packs 3 frames" in p for p in got["problems"]), got["problems"])
        got = verdicts.judge_sheet(good, spec={**spec, "w": 128}, frames=4)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("its spec packs" in p for p in got["problems"]), got["problems"])
        blank = Image.new("RGB", (256, 256), (210, 210, 205))
        got = verdicts.judge_sheet(
            self._strip("sheet-blank.png", [cells[0], blank, cells[2], cells[3]]),
            spec=spec, frames=4)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("hold no figure" in p for p in got["problems"]), got["problems"])

    def test_fixture_shapes(self):
        """The fixtures carry the shapes the cases rely on: the guide is a
        512x512 picture with a real alpha channel, the four views are four
        different pictures, the figure mesh is a body of the figure (not
        the strip tower), and the two Wang materials differ."""
        made = fixtures.build(self.dir / "fx")
        with Image.open(made["guide"]) as guide:
            self.assertEqual(guide.size, (512, 512))
            self.assertEqual(guide.mode, "RGBA")
            alpha = set(guide.getchannel("A").getdata())
        self.assertIn(0, alpha)      # a transparent ground
        self.assertIn(255, alpha)    # an opaque figure
        views = [made[n].read_bytes() for n in
                 ("view_front", "view_left", "view_back", "view_right")]
        self.assertEqual(len(set(views)), 4)
        from depthdriver.mesh import glb

        pts, faces = glb.load(made["figure_mesh"])
        self.assertGreater(len(pts), 20)  # more than the tower's 20 vertices
        self.assertGreater(len(faces), 18)
        self.assertNotEqual(made["grass"].read_bytes(), made["stone"].read_bytes())

    def test_imgop_fixture_shapes(self):
        """The picture-operation fixtures carry what their cases rely on:
        the noised card measures near its noise level in the flat areas
        (the clean card measures ~0), the blocks hold the speckle colour
        and four quadrant colours, the speckled card holds exactly the
        planted pixels, the tones are six flat bands, the fake is blown
        up off its true grid, and the review names its one missed check."""
        import json

        made = fixtures.build(self.dir / "fx")
        self.assertLess(verdicts._card_ground_noise(made["card"]), 1.0)
        noise = verdicts._card_ground_noise(made["noised_card"])
        self.assertGreater(noise, fixtures.NOISE_SIGMA * 0.6)
        self.assertLess(noise, fixtures.NOISE_SIGMA * 1.5)
        _size, colours, _e = verdicts._colours(made["blocks"])
        self.assertEqual(len(colours), 5)  # four quadrants + the speckle
        self.assertIn(fixtures.BLOCKS_SPECKLE, colours)
        with Image.open(made["speckled"]) as im:
            px = im.convert("RGB").load()
            for x, y in fixtures.SPECKLED_PLANTED:
                self.assertEqual(px[x, y], fixtures.SPECKLED_PLANT_COLOUR)
            tx, ty = fixtures.SPECKLED_STRAY
            self.assertEqual(px[tx, ty], fixtures.SPECKLED_STRAY_COLOUR)
            sx, sy = fixtures.SPECKLED_SPARED
            self.assertEqual(px[sx, sy], fixtures.SPECKLED_SPARED_COLOUR)
        _size, tones, _e = verdicts._colours(made["tones"])
        self.assertEqual(tones, set(fixtures.TONES))
        with Image.open(made["fake"]) as im:
            self.assertNotEqual(im.size, fixtures.FAKE_GRID)
        review = json.loads(made["review"].read_text(encoding="utf-8"))
        self.assertEqual(review["failed"], ["magenta"])
        self.assertEqual(review["role"], "isolated")

    def test_card_rectangle_is_unmistakably_oblong(self):
        """The card's purple shape measures ~2:1 at every drawn size
        (issue #618): at 91x86 it was nearly square and the review
        case's model reasonably named it a square, failing a case whose
        fixture was at fault. The aspect is measured off the rendered
        card, not the draw call, so any redraw that drifts back toward
        square fails here; the card judge's sample point for the
        rectangle must also still land on the purple."""
        import numpy as np

        made = fixtures.build(self.dir / "fx")
        purple = np.array([150, 40, 200])
        for name in ("card", "card512", "card1024"):
            with Image.open(made[name]) as im:
                arr = np.asarray(im.convert("RGB"))
            ys, xs = np.nonzero((arr == purple).all(axis=2))
            self.assertGreater(len(xs), 0, name)
            width = int(xs.max()) - int(xs.min()) + 1
            height = int(ys.max()) - int(ys.min()) + 1
            ratio = width / height
            self.assertGreaterEqual(ratio, 1.8, f"{name}: rectangle is {width}x{height}")
            self.assertLessEqual(ratio, 2.2, f"{name}: rectangle is {width}x{height}")
            fx, fy = fixtures.CARD_REGIONS["rectangle"][0]
            cx, cy = round(fx * (arr.shape[1] - 1)), round(fy * (arr.shape[0] - 1))
            self.assertEqual(tuple(arr[cy, cx]), tuple(purple), name)

    def test_denoise_verdicts(self):
        """Noise halved passes; the noised card judged against itself
        fails — a denoise that changed nothing is a finding."""
        made = fixtures.build(self.dir / "fx")
        quiet = self.dir / "quiet.png"
        with Image.open(made["card"]) as im:
            im.save(quiet)  # the clean card: what a perfect denoise returns
        got = verdicts.judge_denoise(made["noised_card"], quiet)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertLess(got["measurements"]["noise_after"], got["measurements"]["noise_before"])
        same = verdicts.judge_denoise(made["noised_card"], made["noised_card"])
        self.assertEqual(same["verdict"], "fail")

    def test_pixel_and_frame_verdicts(self):
        small = self.dir / "pix.png"
        im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        for x in range(40, 88):
            for y in range(40, 88):
                im.putpixel((x, y), (230, 40, 30, 255))
        im.save(small)
        self.assertEqual(verdicts.judge_pixel(small, expect_size=(128, 128))["verdict"], "pass")
        noisy = self.dir / "noisy.png"
        rng = __import__("random").Random(1)
        nim = Image.new("RGB", (128, 128))
        nim.putdata([(rng.randrange(256), rng.randrange(256), rng.randrange(256))
                     for _ in range(128 * 128)])
        nim.save(noisy)
        self.assertEqual(verdicts.judge_pixel(noisy, expect_size=(128, 128))["verdict"], "fail")
        self.assertEqual(verdicts.judge_frame(small, canvas=(128, 128))["verdict"], "pass")
        off = self.dir / "off.png"
        im2 = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        for x in range(0, 30):
            for y in range(0, 30):
                im2.putpixel((x, y), (230, 40, 30, 255))
        im2.save(off)
        self.assertEqual(verdicts.judge_frame(off, canvas=(128, 128))["verdict"], "fail")

    def test_majority_and_palette_verdicts(self):
        from depthdriver.imaging import flatfinish, palette as pal

        made = fixtures.build(self.dir / "fx")
        down = self.dir / "down.png"
        with Image.open(made["blocks"]) as im:
            flatfinish.majority_downscale(im.convert("RGBA"), 32).save(down)
        got = verdicts.judge_majority(made["blocks"], down, cells=32,
                                      speckle=fixtures.BLOCKS_SPECKLE)
        self.assertEqual(got["verdict"], "pass", got)
        # The input itself still holds the speckle: judged as its own
        # downscale it fails on size and on the speckle surviving.
        self.assertEqual(verdicts.judge_majority(made["blocks"], made["blocks"], cells=32,
                                                 speckle=fixtures.BLOCKS_SPECKLE)["verdict"], "fail")
        case = next(c for c in cases_mod.derive_cases() if c.id == "action:palette-snap")
        snapped = self.dir / "snapped.png"
        with Image.open(made["card"]) as im:
            pal.snap(im.convert("RGBA"), pal.load_palette(case.run["palette"])).save(snapped)
        self.assertEqual(verdicts.judge_palette(made["card"], snapped,
                                                case.run["palette"])["verdict"], "pass")
        self.assertEqual(verdicts.judge_palette(made["card"], made["card"],
                                                case.run["palette"])["verdict"], "fail")

    def test_unfake_and_lone_verdicts(self):
        from depthdriver.imaging import flatfinish, gridfix

        made = fixtures.build(self.dir / "fx")
        with Image.open(made["fake"]) as im:
            out, info = gridfix.recover(im.convert("RGBA"))
        rec = self.dir / "rec.png"
        out.save(rec)
        got = verdicts.judge_unfake(rec, grid=info, expect=fixtures.FAKE_GRID)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(verdicts.judge_unfake(rec, grid={"cols": 16, "rows": 16},
                                               expect=fixtures.FAKE_GRID)["verdict"], "fail")
        with Image.open(made["speckled"]) as im:
            cleaned, n_cleaned = flatfinish.clean_lone_pixels(im.convert("RGB"))
        self.assertEqual(n_cleaned, len(fixtures.SPECKLED_CLEANED))
        clean = self.dir / "clean.png"
        cleaned.save(clean)
        got = verdicts.judge_lone(made["speckled"], clean,
                                  planted=[list(p) for p in fixtures.SPECKLED_CLEANED],
                                  spared=fixtures.SPECKLED_SPARED)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["remaining"], 0)
        # The un-cleaned input fails: its strays are still wearing the
        # planted colour, not their surroundings'.
        self.assertEqual(verdicts.judge_lone(made["speckled"], made["speckled"],
                                             planted=[list(p) for p in fixtures.SPECKLED_CLEANED],
                                             spared=fixtures.SPECKLED_SPARED)["verdict"], "fail")
        # The remainder read (issue #1233): an output whose planted
        # strays are all cleaned but which carries one more stray the
        # case never planted fails on the remainder count alone — the
        # planted checks and the cleaned count cannot see it.
        extra = cleaned.copy()
        extra.load()[20, 200] = (*fixtures.SPECKLED_STRAY_COLOUR, 255)
        extra_path = self.dir / "extra.png"
        extra.save(extra_path)
        got = verdicts.judge_lone(made["speckled"], extra_path,
                                  planted=[list(p) for p in fixtures.SPECKLED_CLEANED],
                                  spared=fixtures.SPECKLED_SPARED)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertEqual(got["measurements"]["remaining"], 1)

    def test_outline_shades_normal_verdicts(self):
        import numpy as np

        from depthdriver.imaging import flatfinish, normal

        made = fixtures.build(self.dir / "fx")
        with Image.open(made["guide"]) as im:
            guide = im.convert("RGBA")
        outlined, facts = flatfinish.apply_outline(guide)
        out = self.dir / "outlined.png"
        outlined.save(out)
        # The judge is held to the case's expectation — the guide
        # fixture's own facts — not the run's reported ones (issue
        # #1073): the honest outline passes on the fixture's colour and
        # ring count, which the run's facts happen to agree with.
        self.assertEqual((facts["outline"], facts["pixels"]),
                         (expects_mod.GUIDE_OUTLINE_HEX, expects_mod.GUIDE_OUTLINE_PIXELS))
        got = verdicts.judge_outline(made["guide"], out,
                                     outline_hex=expects_mod.GUIDE_OUTLINE_HEX,
                                     pixels=expects_mod.GUIDE_OUTLINE_PIXELS)
        self.assertEqual(got["verdict"], "pass", got)
        # A run that derives a different colour and reports it honestly
        # passed the old judge on its own report; it fails now, because
        # the output is not the outline the case expects.
        black, _facts = flatfinish.apply_outline(guide, colour=(0, 0, 0))
        black_out = self.dir / "black-outlined.png"
        black.save(black_out)
        got = verdicts.judge_outline(made["guide"], black_out,
                                     outline_hex=expects_mod.GUIDE_OUTLINE_HEX,
                                     pixels=expects_mod.GUIDE_OUTLINE_PIXELS)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("ring pixels are not the derived colour" in p
                            for p in got["problems"]), got["problems"])
        with Image.open(made["tones"]) as im:
            tones = im.convert("RGBA")
        # The repaint the case expects: every tone moved to the
        # lighter step the case's table declares for it — the table
        # recomputed from the fixture by the operation's documented
        # step rule (expects.TONES_STEPS) — built here from the
        # table, not by the op.
        source = np.asarray(tones)

        def repaint(table, name):
            arr = source.copy()
            for src_hex, dst_hex in table.items():
                src = tuple(int(src_hex[i:i + 2], 16) for i in (1, 3, 5))
                dst = tuple(int(dst_hex[i:i + 2], 16) for i in (1, 3, 5))
                arr[np.all(source[..., :3] == src, axis=-1)] = (*dst, 255)
            path = self.dir / name
            Image.fromarray(arr, "RGBA").save(path)
            return path

        stepped = repaint(expects_mod.TONES_STEPS, "stepped.png")
        got = verdicts.judge_shades(made["tones"], stepped, steps=expects_mod.TONES_STEPS)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(verdicts.judge_shades(made["tones"], made["tones"],
                                               steps=expects_mod.TONES_STEPS)["verdict"], "fail")
        # The op's own repaint passes: it follows the step rule it
        # documents, which on this ramp steps the two darkest tones
        # to the third — six bands in, four distinct tones out, the
        # distribution VL-miss ledger entry 31 recorded when a model
        # produced it. The case holds the op to its documented rule;
        # whether the rule should step to the next tone instead is
        # the operation's own question (issue #1644), not this
        # judge's to legislate.
        flashed = self.dir / "flashed.png"
        flatfinish.shade_picture(tones, which="lighter").save(flashed)
        got = verdicts.judge_shades(made["tones"], flashed, steps=expects_mod.TONES_STEPS)
        self.assertEqual(got["verdict"], "pass", got)
        # A repaint by a table the case does not declare fails,
        # however plausible the table: here each tone stepped to the
        # next tone up the ramp — the derivation the old judge would
        # have taken on the run's word.
        next_tone = {src: (list(expects_mod.TONES_STEPS)[i + 1]
                           if i + 1 < len(expects_mod.TONES_STEPS) else src)
                     for i, src in enumerate(expects_mod.TONES_STEPS)}
        got = verdicts.judge_shades(made["tones"], repaint(next_tone, "next-tone.png"),
                                    steps=expects_mod.TONES_STEPS)
        self.assertEqual(got["verdict"], "fail", got)
        # And a repaint that merges two tones the declared table
        # keeps apart fails by name: the third tone repainted
        # straight to the fifth, skipping its declared step, so the
        # fourth tone's colour is gone from the output.
        merged_table = dict(expects_mod.TONES_STEPS)
        merged_table["#956969"] = "#D1BDBD"
        got = verdicts.judge_shades(made["tones"], repaint(merged_table, "merged.png"),
                                    steps=expects_mod.TONES_STEPS)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("merged" in p and "#B39393" in p for p in got["problems"]),
                        got["problems"])
        mapped = self.dir / "mapped.png"
        normal.normal_map(guide).save(mapped)
        got = verdicts.judge_normal(made["guide"], mapped)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(verdicts.judge_normal(made["guide"], made["guide"])["verdict"], "fail")

    def test_derived_map_flat_census_verdicts(self):
        """Issue #1234: the derived-map judges census the source's flat
        interiors, per map. The unbounded pillow's map of a broad flat
        silhouette passes the old form checks (its flat share is the
        whole clear ground) while mottling the figure's interior, and
        the census fails it by name; the bounded derivation's normal map
        and material set pass with an empty census, and a height map
        from the unbounded rise fails naming its role."""
        from depthdriver.imaging import material, normal

        src = Image.new("RGBA", (384, 384), (0, 0, 0, 0))
        px = src.load()
        for y in range(127, 257):
            for x in range(42, 342):
                px[x, y] = (70, 70, 75, 255)
        before = self.dir / "flat-source.png"
        src.save(before)

        legacy = self.dir / "legacy-normal.png"
        normal.normal_map(src, bevel=None).save(legacy)
        got = verdicts.judge_normal(before, legacy)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("flat areas do not stay flat" in p for p in got["problems"]),
                        got["problems"])
        self.assertGreater(got["measurements"]["flat_interior_deviating_share"], 0.05)

        bounded = self.dir / "bounded-normal.png"
        normal.normal_map(src).save(bounded)
        got = verdicts.judge_normal(before, bounded)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["flat_interior_deviating_share"], 0.0)

        maps = material.material_maps(src)
        kept = []
        for role in ("height", "roughness", "emissive"):
            path = self.dir / f"{role}.png"
            maps[role].save(path)
            kept.append(path)
        lit = self.dir / "lit.png"
        material.lit_preview(src).save(lit)
        kept.append(lit)
        order = ["height", "roughness", "emissive", "lit"]
        got = verdicts.judge_material(before, kept, order)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["height_flat_deviating_share"], 0.0)

        material.height_map(src, bevel=None).save(self.dir / "height.png")
        got = verdicts.judge_material(before, kept, order)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("height map mottles" in p for p in got["problems"]),
                        got["problems"])

    def test_check_and_correct_verdicts(self):
        import json

        from depthdriver.drivers import proportion

        # The check judge measures the picture the case fed itself and
        # holds the report to its own reading (issue #1073): the
        # silhouette fixture against the proportion case's declared
        # gates, with the handler's faithful report, passes — and the
        # measurements on the verdict are the judge's, read off the
        # picture.
        made = fixtures.build(self.dir / "fx-check")
        data = {"measures": [
            {"id": "head", "view": "front", "min": 0.5, "max": 1.2},
            {"id": "aspect", "view": "front", "min": 0.3, "max": 0.9}]}
        mine = proportion.measure_image(made["silhouette"],
                                        proportion.gates_for(data))
        honest = {"ok": True, **{k: mine[k] for k in
                                 ("head_ratio", "thigh_ratio", "calf_ratio", "aspect_ratio")}}
        got = verdicts.judge_check(honest, image=made["silhouette"], data=data)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["head_ratio"], mine["head_ratio"])
        # A report whose ratios are not the picture's fails, however
        # plausible they read — the old judge passed it unconditionally.
        got = verdicts.judge_check({**honest, "head_ratio": 0.99},
                                   image=made["silhouette"], data=data)
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("head_ratio" in p for p in got["problems"]), got["problems"])
        # And a report that omits a measure the picture makes fails:
        # the check must answer for every ratio it exists to read.
        short = {k: v for k, v in honest.items() if k != "head_ratio"}
        got = verdicts.judge_check(short, image=made["silhouette"], data=data)
        self.assertEqual(got["verdict"], "fail", got)
        wf = self.dir / "wf.json"
        doc = {"nodes": [
            {"title": "DD:prompt", "widgets_values": ["A hero. A flat magenta background."]},
            {"title": "DD:negative", "widgets_values": ["scenery, white background"]}]}
        wf.write_text(json.dumps(doc), encoding="utf-8")
        got = verdicts.judge_correct(wf, gain="flat magenta background", negative_gain="scenery")
        self.assertEqual(got["verdict"], "pass", got)
        doc["nodes"][1]["widgets_values"] = ["blurry"]
        wf.write_text(json.dumps(doc), encoding="utf-8")
        self.assertEqual(verdicts.judge_correct(wf, gain="flat magenta background",
                                               negative_gain="scenery")["verdict"], "fail")


class LedgerCoverageTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.file = Path(self.td.name) / "smoke.json"
        self.cases = cases_mod.derive_cases()
        self.case = next(c for c in self.cases if c.id == "workflow:klein-base-4b")

    def _entry(self, case, verdict="pass"):
        return {"at": "2026-12-07T00:00:00-06:00", "machine": "testbox", "profile": "rtx3080-16gb",
                "verdict": verdict, "seconds": 12.5, "vram_mib": 8000,
                "fingerprint": case.fingerprint, "measurements": {}, "problems": [], "notProven": [],
                "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                            "size": [512, 512], "workflow": "klein-base-4b",
                            "models": [], "settings": {}}}

    def test_coverage_rows_carry_the_cases_purpose(self):
        """A workflow row carries its case's purpose beside its ask
        (issue #869), so every surface reading coverage — the Smoke
        page, the MCP read — can state the intent a result is judged
        against. Every case carries a purpose now (issue #1076), so
        every row carries its case's own statement: action rows read
        the action case's purpose — what the case proves — and no
        longer the catalog's `about` for the action, the feature
        description issue #1042's rows carried before the purpose
        pass gave the cases statements of their own."""
        from depthdriver.core import catalog

        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}})
        rows = {r["id"]: r for r in cov["workflows"]}
        self.assertEqual(rows["klein-base-4b"]["purpose"], self.case.purpose)
        krea = next(c for c in self.cases if c.id == "workflow:krea2-turbo")
        self.assertEqual(rows["krea2-turbo"]["purpose"], krea.purpose)
        qwen = next(c for c in self.cases if c.id == "workflow:qwen-int8")
        self.assertEqual(rows["qwen-int8"]["purpose"], qwen.purpose)
        self.assertTrue(rows["qwen-int8"]["purpose"])
        actions = {r["id"]: r for r in cov["actions"]}
        case_by_id = {c.id: c for c in self.cases}
        for aid, spec in catalog.actions().items():
            self.assertEqual(actions[aid]["purpose"],
                             case_by_id[f"action:{aid}"].purpose, aid)
            self.assertNotEqual(actions[aid]["purpose"], spec.get("about"), aid)
        self.assertIn("full-canvas layers", actions["cutout"]["purpose"])
        case_by_id = {c.id: c for c in self.cases}
        for row in cov["territory"] + cov["ops"]:
            self.assertEqual(row["purpose"], case_by_id[row["case"]].purpose or None,
                             row["id"])
            self.assertTrue(row["purpose"], row["id"])
        # The cutout case also carries a review scenario (issue
        # #1042): without one its runs were judged against the
        # generic scenario, which knows nothing of part layers.
        self.assertIn("full-canvas layers", case_by_id["action:cutout"].scenario)
        self.assertNotIn("purpose", case_by_id["action:cutout"].parts)

    def test_a_result_recorded_under_an_old_ask_reads_stale(self):
        """The prompt is part of a case's fingerprint, so a pass recorded
        before the asks changed (its fingerprint no longer matches the
        case's) reads stale — the re-prompted case is owed a re-run — while
        the same entry under the current fingerprint reads as a pass."""
        doc = {"cases": {self.case.id: self._entry(self.case)}}
        self.assertEqual(coverage_mod.case_state(self.case, doc), "pass")
        old = self._entry(self.case)
        old["fingerprint"] = "the-pre-change-ask"
        doc = {"cases": {self.case.id: old}}
        self.assertEqual(coverage_mod.case_state(self.case, doc), "stale")

    def test_a_skip_change_does_not_stale_a_case(self):
        """The skip is scheduling state, not part of what a case tests, so
        it is not part of the fingerprint (issue #339): a pass recorded
        while a skip was still declared — PR #241's Qwen measurement runs
        were exactly this — reads as a pass once the skip is removed, not
        stale. Rewording the skip changes nothing either; a size override,
        which changes what a run does, still moves the fingerprint."""
        from depthdriver.core import catalog
        row = next(w for w in catalog.workflows() if w["id"] == "klein-base-4b")
        skipped = cases_mod._workflow_case(row, {"skip": "too big for the card"})
        reworded = cases_mod._workflow_case(row, {"skip": "an entirely different reason"})
        unskipped = cases_mod._workflow_case(row, {})
        self.assertEqual(skipped.fingerprint, unskipped.fingerprint)
        self.assertEqual(reworded.fingerprint, unskipped.fingerprint)
        self.assertEqual(skipped.skip, "too big for the card")
        self.assertIsNone(unskipped.skip)
        doc = {"cases": {skipped.id: self._entry(skipped)}}
        self.assertEqual(coverage_mod.case_state(unskipped, doc), "pass")
        resized = cases_mod._workflow_case(row, {"size": [256, 256]})
        self.assertNotEqual(resized.fingerprint, unskipped.fingerprint)

    def test_coverage_marks_an_entry_recorded_under_a_different_shape(self):
        """An entry's kept media only stands for the case when the entry
        was recorded under the case's current shape. Coverage marks each
        row entry_current by comparing the entry's fingerprint with the
        case's, so the Smoke page can refuse to present a different
        shape's kept inputs — a run of a redefined case, made anywhere —
        as what the case, or a whole comparison group sharing its ask,
        was fed. The entry itself is never altered or dropped: only its
        currency is marked."""
        fed = self._entry(self.case)
        fed["inputs"] = [{"name": "silhouette.png", "kind": "image", "slot": "inputs",
                          "path": "smoke-artifacts/workflow--klein-base-4b/inputs/silhouette.png",
                          "role": "The picture it started from"}]
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {self.case.id: fed}})
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertTrue(row["entry_current"])
        foreign = {**fed, "fingerprint": "recorded-under-a-different-shape"}
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {self.case.id: foreign}})
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "stale")
        self.assertFalse(row["entry_current"])
        self.assertEqual(row["entry"]["inputs"], fed["inputs"])
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}})
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertFalse(row["entry_current"])
        # The incident's exact shape: a still whose definition feeds no
        # picture, carrying a silhouette input recorded under a shape
        # that did feed one. The row's ask stays words-only and the
        # entry is marked not current, so nothing may present the
        # silhouette as the still's — or its group's — input. (The
        # exemplar is sd3: sdxl itself feeds the card as a reference
        # since the IPAdapter wiring, so it can no longer play a still
        # that feeds no picture.)
        still = next(c for c in self.cases if c.id == "workflow:sd3")
        sfed = self._entry(still)
        sfed["inputs"] = [{"name": "silhouette.png", "kind": "image", "slot": "inputs",
                           "path": "smoke-artifacts/workflow--sd3/inputs/silhouette.png",
                           "role": "The picture it started from"}]
        sfed["fingerprint"] = "a-redefined-shape-from-elsewhere"
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {still.id: sfed}})
        srow = next(r for r in cov["workflows"] if r["id"] == "sd3")
        self.assertEqual(srow["ask"]["pictures"], [])
        self.assertFalse(srow["entry_current"])

    def test_record_and_load_roundtrip(self):
        ledger_mod.record(self.case.id, self._entry(self.case), self.file)
        doc = ledger_mod.load(self.file)
        self.assertEqual(doc["schema"], ledger_mod.SCHEMA)
        self.assertEqual(doc["cases"][self.case.id]["verdict"], "pass")
        json.loads(self.file.read_text(encoding="utf-8"))  # the file on disk is whole JSON

    def test_pre_schema_ledger_still_loads(self):
        """Backward compatibility is the schema's hard requirement: entries
        written before the schema existed — the oldest shape has no prompt
        record and no kept-artifact fields; a newer one carries the prompt
        records and kept outputs — validate and read without error."""
        import json as _json

        oldest = {"at": "2026-12-06T22:14:00-06:00", "by": None, "machine": "laptop",
                  "profile": "16gb", "verdict": "pass", "seconds": 41.2, "vram_mib": 8940,
                  "fingerprint": "pre-schema-1", "measurements": {"saturation": 0.87},
                  "problems": [], "notProven": ["Whether the picture looks right."]}
        recent = {**oldest, "at": "2026-12-07T05:00:00-06:00", "verdict": "fail",
                  "fingerprint": "pre-schema-2", "vram_mib": None,
                  "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                              "size": [512, 512], "workflow": "klein-base-4b",
                              "models": [], "settings": {}},
                  "fail_request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                                   "size": [512, 512], "workflow": "klein-base-4b",
                                   "models": [], "settings": {}},
                  "artifacts": [{"name": "out.png", "kind": "picture", "slot": "latest",
                                 "path": "smoke-artifacts/workflow-klein/latest/out.png"}],
                  "fail_artifacts": [{"name": "out.png", "kind": "picture", "slot": "failing",
                                      "path": "smoke-artifacts/workflow-klein/failing/out.png"}],
                  "fail_at": "2026-12-07T05:00:00-06:00"}
        doc = {"schema": ledger_mod.SCHEMA,
               "cases": {"workflow:klein-base-4b": oldest, "workflow:qwen-int8": recent}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        self.file.write_text(_json.dumps(doc), encoding="utf-8")
        loaded = ledger_mod.load(self.file)
        self.assertEqual(loaded["cases"]["workflow:klein-base-4b"]["verdict"], "pass")
        self.assertEqual(loaded["cases"]["workflow:qwen-int8"]["request"]["prompt"], "a brass compass")

    def test_record_refuses_a_verdict_that_is_not_a_word(self):
        """A typo'd verdict is refused at the write, in plain words, instead
        of surfacing later as a mysterious coverage state."""
        entry = self._entry(self.case, verdict="pas")
        with self.assertRaises(ValueError):
            ledger_mod.record(self.case.id, entry, self.file)
        self.assertFalse(self.file.exists())

    def test_load_refuses_an_entry_that_breaks_the_schema(self):
        import json as _json

        doc = {"schema": ledger_mod.SCHEMA,
               "cases": {self.case.id: {**self._entry(self.case), "verdict": "pas"}}}
        self.file.write_text(_json.dumps(doc), encoding="utf-8")
        with self.assertRaises(ValueError):
            ledger_mod.load(self.file)

    def test_states_never_stale_fresh(self):
        doc = {"schema": ledger_mod.SCHEMA, "cases": {}}
        self.assertEqual(coverage_mod.case_state(self.case, doc), "never")
        doc["cases"][self.case.id] = self._entry(self.case)
        self.assertEqual(coverage_mod.case_state(self.case, doc), "pass")
        doc["cases"][self.case.id] = {**self._entry(self.case), "fingerprint": "changed"}
        self.assertEqual(coverage_mod.case_state(self.case, doc), "stale")
        # No case is skip-declared any more, so declare one on a copy: a
        # skipped case's state is "skipped" whatever the ledger says.
        import dataclasses

        skipped = dataclasses.replace(self.case, skip="declared untested, for this test")
        self.assertEqual(coverage_mod.case_state(skipped, doc), "skipped")

    def test_a_run_without_a_recorded_prompt_is_owed_a_redo(self):
        """Entries from before prompt recording carry no request: they read
        as their own state — not pass, not stale — and the default selection
        takes them (the redo records the prompt and clears the state)."""
        entry = self._entry(self.case)
        del entry["request"]
        doc = {"schema": ledger_mod.SCHEMA, "cases": {self.case.id: entry}}
        self.assertEqual(coverage_mod.case_state(self.case, doc), "no-prompt")
        cov = coverage_mod.coverage(doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "no-prompt")
        self.assertEqual(cov["counts"].get("no-prompt"), 1)
        self.assertIn("prompt not recorded — redo queued", coverage_mod.render_text(cov, {}))
        self.assertIn(self.case, select(self.cases, doc))
        # A failure without a recorded prompt keeps the stronger state: it
        # is re-run for failing, and that re-run records the prompt too.
        failed = {**entry, "verdict": "fail"}
        doc = {"schema": ledger_mod.SCHEMA, "cases": {self.case.id: failed}}
        self.assertEqual(coverage_mod.case_state(self.case, doc), "fail")

    def test_coverage_rows_and_counts(self):
        doc = {"schema": ledger_mod.SCHEMA, "cases": {self.case.id: self._entry(self.case)}}
        cov = coverage_mod.coverage(doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass")

    def test_coverage_names_the_code_it_was_computed_with(self):
        """Issue #833: the report carries the checkout stamp of the code
        that computed it, and the text report names it under the
        header — a reader comparing two surfaces can see at a glance
        whether the two were computed by the same code at all."""
        doc = {"schema": ledger_mod.SCHEMA, "cases": {}}
        cov = coverage_mod.coverage(doc, stamp=lambda: "c" * 40)
        self.assertEqual(cov["code"], {"checkout": "c" * 40})
        text = coverage_mod.render_text(cov, {})
        self.assertIn("Figures computed with code from checkout " + "c" * 12, text)

    def test_coverage_names_an_unreadable_checkout_as_such(self):
        """Code that did not come from a readable checkout carries no
        stamp, and the report says so instead of staying silent."""
        doc = {"schema": ledger_mod.SCHEMA, "cases": {}}
        cov = coverage_mod.coverage(doc, stamp=lambda: None)
        self.assertEqual(cov["code"], {"checkout": None})
        text = coverage_mod.render_text(cov, {})
        self.assertIn("did not come from a readable git checkout", text)

    def test_coverage_names_judge_identities_under_two_cases(self):
        """Issue #1081: the report names a judge identity one case
        exercises, and stays quiet about one many cases exercise.
        A skipped case does not count, and two cases lift the floor."""
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}},
                                    stamp=lambda: None)
        by_name = {name: row for row in cov["thin_judges"] for name in row["judges"]}
        self.assertEqual(by_name["pixel"]["cases"], 1)
        self.assertEqual(len(by_name["pixel"]["identity"]), 16)
        self.assertNotIn("picture", by_name)
        text = coverage_mod.render_text(cov, {})
        self.assertIn("Judge identities exercised by fewer than two cases:", text)
        self.assertIn(f"pixel — exercised by 1 case ({by_name['pixel']['identity']})", text)
        self.assertNotIn("picture — exercised by", text)

        class _Case:
            def __init__(self, judge, skip=None):
                self.judge = judge
                self.skip = skip

        from depthdriver.smoke import judgeid
        doubled = [_Case(key) for key in judgeid.known_judges() for _i in range(2)]
        self.assertEqual(coverage_mod.thin_judges(doubled), [])
        skipped = [_Case("pixel"), _Case("pixel", skip="declared out")]
        names = {name for row in coverage_mod.thin_judges(skipped) for name in row["judges"]}
        self.assertIn("pixel", names)
        self.assertEqual(next(row["cases"] for row in coverage_mod.thin_judges(skipped)
                              if "pixel" in row["judges"]), 1)
        empty = coverage_mod.render_text(
            {"workflows": [], "actions": [], "models": [], "counts": {},
             "code": {"checkout": None}, "thin_judges": []}, {})
        self.assertIn("Judge identities exercised by fewer than two cases:\n  none", empty)

    def test_coverage_with_cases_handed_in_never_derives(self):
        """A caller that already holds the case definitions (the studio
        backend, which derives once for several reads — issue #647) can
        hand them in: the report is built from the handed-in list alone,
        derivation is never called, and a case missing from the list
        reads exactly as a case with no definition reads — missing."""
        doc = {"schema": ledger_mod.SCHEMA, "cases": {self.case.id: self._entry(self.case)}}
        handed = [c for c in self.cases if c.id != "workflow:qwen-int8"]
        with mock.patch.object(cases_mod, "derive_cases",
                               side_effect=AssertionError("derived despite handed-in cases")):
            cov = coverage_mod.coverage(doc, cases=handed)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass")
        withheld = next(r for r in cov["workflows"] if r["id"] == "qwen-int8")
        self.assertEqual(withheld["state"], "missing")
        self.assertNotIn("workflow:qwen-int8", cov["cases"])
        model = next(m for m in cov["models"] if m["file"] == "flux-2-klein-base-4b-fp8.safetensors")
        self.assertEqual(model["state"], "pass")
        self.assertEqual(cov["cases"][self.case.id], "pass")
        text = coverage_mod.render_text(cov, {c.id: c.skip for c in self.cases if c.skip})
        self.assertIn("klein-base-4b", text)
        self.assertIn("Covered:", text)

    def test_coverage_rows_carry_the_case_ask_for_comparison_grouping(self):
        """The Smoke page groups cases that share one ask: coverage reads
        the ask off each workflow case's definition, so every still row
        carries the identical ask, the edit rows carry theirs, a case
        whose ask is unique in its kind differs from its neighbours, and
        action rows (their ask is composed at run time) carry none."""
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}})
        rows = {r["id"]: r for r in cov["workflows"]}
        stills = [r for r in cov["workflows"] if r["kind"] == "still"
                  and r["id"] not in ("zimage-turbo", "sdxl", "sd15", "sdxl-turbo")]
        self.assertGreater(len(stills), 1)
        self.assertTrue(all(r["ask"] == stills[0]["ask"] for r in stills))
        self.assertEqual(stills[0]["ask"]["prompt"], cases_mod.STILL_PROMPT)
        self.assertEqual(stills[0]["ask"]["pictures"], [])
        # Z-Image's still stands alone in its kind: its reference is a
        # composition control, so its ask describes the control figure
        # and its row carries the silhouette it is fed — the page
        # groups it by itself, apart from the text-only stills.
        zimage = rows["zimage-turbo"]["ask"]
        self.assertEqual(zimage["prompt"], cases_mod.ZIMAGE_CONTROL_PROMPT)
        self.assertEqual(zimage["pictures"], ["silhouette"])
        self.assertNotEqual(zimage, stills[0]["ask"])
        # The SD stills stand together apart from the text-only stills:
        # their reference is the test card through IPAdapter, so their
        # shared ask names the card's shapes and their rows carry the
        # card they are fed.
        for wid in ("sdxl", "sd15", "sdxl-turbo"):
            sd = rows[wid]["ask"]
            self.assertEqual(sd["prompt"], cases_mod.SD_REFERENCE_PROMPT)
            self.assertEqual(sd["pictures"], ["card"])
            self.assertNotEqual(sd, stills[0]["ask"])
        self.assertEqual(rows["sdxl"]["ask"], rows["sd15"]["ask"])
        self.assertEqual(rows["sdxl"]["ask"], rows["sdxl-turbo"]["ask"])
        edits = [r for r in cov["workflows"] if r["kind"] == "edit"]
        self.assertGreater(len(edits), 1)
        # The edit kind carries its asks one per mechanism: the
        # instruction editors share theirs, the SD repaints split by
        # steering (the two IPAdapter rows feed the card twice, at
        # their own working sizes; sd3-edit keeps the single feed),
        # and Krea's reference generation stands alone — the page
        # groups by the ask itself, so each mechanism's rows group
        # together.
        instruction = rows["qwen-int8-edit"]["ask"]
        self.assertEqual(instruction["prompt"], cases_mod.EDIT_PROMPT)
        # The card at the family's working size (issue #694): the
        # instruction editors all feed the same 1024 card, so their
        # shared ask stays one ask.
        self.assertEqual(instruction["pictures"], ["card1024"])
        self.assertEqual(rows["klein-base-4b-edit"]["ask"], instruction)
        self.assertEqual(rows["zimage-turbo-edit"]["ask"], instruction)
        repaint = rows["sdxl-edit"]["ask"]
        self.assertEqual(repaint["prompt"], cases_mod.REPAINT_PROMPT)
        # The steered repaints (issue #1077): the card rides in the
        # second picture slot too, so the steered rows' asks carry it
        # twice — SDXL at its working size here, SD 1.5 at its own
        # below — while sd3-edit declares no second slot and keeps
        # the unsteered ask the three once shared.
        self.assertEqual(repaint["pictures"], ["card1024", "card1024"])
        self.assertEqual(rows["sd15-edit"]["ask"]["prompt"], cases_mod.REPAINT_PROMPT)
        self.assertEqual(rows["sd15-edit"]["ask"]["pictures"], ["card512", "card512"])
        unsteered = rows["sd3-edit"]["ask"]
        self.assertEqual(unsteered["prompt"], cases_mod.REPAINT_PROMPT)
        self.assertEqual(unsteered["pictures"], ["card1024"])
        self.assertNotEqual(unsteered, repaint)
        krea = rows["krea2-turbo-edit"]["ask"]
        self.assertEqual(krea["prompt"], cases_mod.KREA_REF_PROMPT)
        self.assertEqual(krea["pictures"], ["silhouette"])
        self.assertNotEqual(stills[0]["ask"], instruction)
        self.assertNotEqual(repaint, instruction)
        self.assertNotEqual(krea, instruction)
        # Unique in its kind: the inpaint ask stands alone.
        inpaint = rows["proportion-fix"]["ask"]
        self.assertEqual(inpaint["mask"], "mask")
        self.assertNotEqual(inpaint, instruction)
        self.assertTrue(all(r["ask"] is None for r in cov["actions"]))

    def test_missing_workflows_have_no_case(self):
        # Every shipped workflow is saved now, so the missing state is exercised with
        # a copied workflows tree that lacks frames-2d's file: no file, no case, and
        # coverage reports the workflow as missing.
        import shutil
        from unittest import mock

        from depthdriver import shared

        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "workflows"
            shutil.copytree(shared("workflows"), tree)
            (tree / "frames" / "frames-2d.json").unlink()
            real = cases_mod.shared
            with mock.patch.object(cases_mod, "shared",
                                   lambda name: tree if name == "workflows" else real(name)):
                cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}})
        row = next(r for r in cov["workflows"] if r["id"] == "frames-2d")
        self.assertEqual(row["state"], "missing")
        self.assertIsNone(row["case"])
        self.assertIsNone(row["ask"])

    def _reviewable_entry(self, case, verdict="pass"):
        """A current judged run that kept the result its judge reads —
        the entry shape a review applies to."""
        entry = self._entry(case, verdict)
        entry["artifacts"] = [{"name": "out.png", "kind": review_mod.kept_kind(case),
                               "slot": "latest",
                               "path": "smoke-artifacts/x/latest/out.png"}]
        return entry

    def test_review_standings_name_every_state(self):
        """Issue #811: the review standing of a current run, in the one
        vocabulary — judged, awaiting judgement, failed to judge, review
        could not run — and None where no review applies. A failed-to-
        judge review under an older contract reads awaiting (the case
        is owed again, issue #812), never failed-to-judge."""
        reviewable = [c for c in self.cases
                      if c.kind == "workflow" and c.judge in review_mod.REVIEWABLE_JUDGES]
        judged, failed_to_judge, returned, fresh, blocked = reviewable[:5]

        def with_review(case, **review):
            entry = self._reviewable_entry(case)
            entry["review"] = {"at": "2026-12-07T01:00:00-06:00",
                               "fingerprint": case.fingerprint, **review}
            return entry

        entries = {
            judged.id: with_review(judged, outcome="pass",
                                   contract=review_mod.CONTRACT_VERSION),
            failed_to_judge.id: with_review(failed_to_judge, outcome="unparseable",
                                            contract=review_mod.CONTRACT_VERSION),
            returned.id: with_review(returned, outcome="unparseable", contract=0),
            fresh.id: self._reviewable_entry(fresh),
            blocked.id: self._reviewable_entry(blocked),
        }
        entries[blocked.id]["review_error"] = {
            "at": "2026-12-07T02:00:00-06:00", "fingerprint": blocked.fingerprint,
            "contract": review_mod.CONTRACT_VERSION,
            "problems": ["RuntimeError: no review workflow"]}
        doc = {"schema": ledger_mod.SCHEMA, "cases": entries}
        self.assertEqual(coverage_mod.review_state(judged, doc), "judged")
        self.assertEqual(coverage_mod.review_state(failed_to_judge, doc), "failed-to-judge")
        self.assertEqual(coverage_mod.review_state(returned, doc), "awaiting")
        self.assertEqual(coverage_mod.review_state(fresh, doc), "awaiting")
        self.assertEqual(coverage_mod.review_state(blocked, doc), "could-not-run")
        # No review applies: nothing kept to judge, an out-of-date run,
        # and a case that never ran.
        bare = reviewable[5]
        doc2 = {"schema": ledger_mod.SCHEMA,
                "cases": {bare.id: self._entry(bare),
                          judged.id: {**self._reviewable_entry(judged),
                                      "fingerprint": "an-older-shape"}}}
        self.assertIsNone(coverage_mod.review_state(bare, doc2))
        self.assertIsNone(coverage_mod.review_state(judged, doc2))
        self.assertIsNone(coverage_mod.review_state(reviewable[6], doc2))
        # The report's review counts are these standings over the
        # headline rows, and the four parts sum to the total.
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["reviews"], {"total": 5, "judged": 1, "awaiting": 2,
                                          "failed-to-judge": 1, "could-not-run": 1})
        rows = {r["case"]: r for r in cov["workflows"] if r.get("case")}
        self.assertEqual(rows[blocked.id]["review_state"], "could-not-run")
        self.assertEqual(rows[judged.id]["review_state"], "judged")

    def test_the_text_accounting_sums_to_the_total(self):
        """Issue #811, the incident's shape: the coverage read's closing
        lines enumerate every state present, so their parts visibly sum
        to the case total — no state rides unnamed inside another word
        (the 2026-12-09 read named 73 of 74). The reviews line's four
        parts likewise sum to the runs a review applies to."""
        import re

        failed = next(c for c in self.cases if c.id == "workflow:qwen-int8")
        stale = next(c for c in self.cases if c.id == "workflow:sd3")
        entries = {self.case.id: self._reviewable_entry(self.case),
                   failed.id: self._entry(failed, "fail"),
                   stale.id: {**self._entry(stale), "fingerprint": "an-older-shape"}}
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": entries})
        text = coverage_mod.render_text(cov)
        covered_line = next(line for line in text.splitlines() if line.startswith("Covered:"))
        total = len(cov["workflows"]) + len(cov["actions"])
        lead = int(re.search(r"Covered: (\d+) of (\d+)", covered_line).group(2))
        self.assertEqual(lead, total)
        # The parts after the dash, breakdown parentheses set aside,
        # sum to the total.
        parts = covered_line.split(" — ", 1)[1].rstrip(".")
        parts = re.sub(r"\([^)]*\)", "", parts)
        self.assertEqual(sum(int(n) for n in re.findall(r"\d+", parts)), total)
        # The awaiting-a-run group names its parts, and they sum to it.
        group = re.search(r"(\d+) awaiting a run \(([^)]*)\)", covered_line)
        self.assertIsNotNone(group, covered_line)
        self.assertEqual(sum(int(n) for n in re.findall(r"\d+", group.group(2))),
                         int(group.group(1)))
        self.assertIn("out of date", group.group(2))
        self.assertIn("never run", group.group(2))
        self.assertIn("1 failed verdict", covered_line)
        # The reviews line: four standings summing to the population.
        reviews_line = next(line for line in text.splitlines() if line.startswith("Reviews:"))
        numbers = [int(n) for n in re.findall(r"\d+", reviews_line)]
        self.assertEqual(numbers[0], cov["reviews"]["total"])
        self.assertEqual(sum(numbers[1:]), numbers[0])
        self.assertIn("awaiting judgement", reviews_line)


class LedgerReviewWriteTests(TempDirCase):
    """The ledger's review writes (issue #941): record_review and
    record_review_error are the ledger's own entry points — the
    review path delegates to them — and both guard on the entry
    still being the run the review judged, by fingerprint."""

    def setUp(self):
        super().setUp()
        self.file = Path(self.td.name) / "smoke.json"
        self.case = next(c for c in cases_mod.derive_cases()
                         if c.id == "workflow:klein-base-4b")
        self.entry = {"at": "2026-12-07T00:00:00-06:00", "machine": "testbox",
                      "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 12.5,
                      "vram_mib": 8000, "fingerprint": self.case.fingerprint,
                      "measurements": {}, "problems": [], "notProven": [],
                      "request": {"prompt": "a brass compass", "negative": None,
                                  "seed": 4242, "size": [512, 512],
                                  "workflow": "klein-base-4b", "models": [],
                                  "settings": {}}}
        ledger_mod.record(self.case.id, self.entry, self.file)

    def _review(self, **over):
        review = {"at": "2026-12-07T01:00:00-06:00",
                  "fingerprint": self.case.fingerprint,
                  "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
                  "outcome": "fail",
                  "answers": {"performed": True, "looks_correct": False,
                              "clear": True},
                  "explanation": "The compass is square, not round."}
        review.update(over)
        return review

    def test_record_review_writes_onto_the_entry(self):
        saved = ledger_mod.record_review(self.case.id, self._review(), self.file)
        self.assertIsNotNone(saved)
        self.assertEqual(saved["review"]["outcome"], "fail")
        doc = ledger_mod.load(self.file)
        self.assertEqual(doc["cases"][self.case.id]["review"]["explanation"],
                         "The compass is square, not round.")

    def test_record_review_supersedes_a_review_error(self):
        error = {"at": "2026-12-07T00:30:00-06:00",
                 "fingerprint": self.case.fingerprint, "contract": 2,
                 "problems": ["the review model did not answer"]}
        self.assertIsNotNone(
            ledger_mod.record_review_error(self.case.id, error, self.file))
        saved = ledger_mod.record_review(self.case.id, self._review(), self.file)
        self.assertNotIn("review_error", saved)
        self.assertEqual(saved["review"]["outcome"], "fail")

    def test_record_review_drops_a_stale_fingerprint(self):
        stale = self._review(fingerprint="a run that is gone")
        self.assertIsNone(ledger_mod.record_review(self.case.id, stale, self.file))
        doc = ledger_mod.load(self.file)
        self.assertNotIn("review", doc["cases"][self.case.id])

    def test_record_review_drops_an_unknown_case(self):
        self.assertIsNone(ledger_mod.record_review(
            "workflow:no-such-case", self._review(), self.file))

    def test_record_review_error_guards_the_same_way(self):
        error = {"at": "2026-12-07T00:30:00-06:00",
                 "fingerprint": "a run that is gone", "contract": 2,
                 "problems": ["the review model did not answer"]}
        self.assertIsNone(
            ledger_mod.record_review_error(self.case.id, error, self.file))
        doc = ledger_mod.load(self.file)
        self.assertNotIn("review_error", doc["cases"][self.case.id])


FINGERPRINT_RECORDS_DIR = Path(__file__).parent / "smoke_fingerprints"

_FINGERPRINT_VALUE = re.compile(r"^[0-9a-f]{16}$")


def _load_fingerprint_records(records_dir):
    """Read the per-move smoke fingerprint records (issue #1239) from
    `records_dir`, in landing order: by seq, ties (two moves recorded
    in concurrent branches against the same base, each taking the
    next seq) ordered by pin — disjoint ties commute, and the chain
    check in _fold_fingerprint_records is the arbiter of the rest.
    The pins these records carry are the ledger's memory, so a
    malformed record is refused in plain words, naming its file —
    never read as a pin. Structural checks only; the chain between
    records is _fold_fingerprint_records'."""
    records = []
    seen_pins = {}
    for path in sorted(Path(records_dir).glob("*.json")):
        try:
            raw = json.loads(path.read_text())
        except (OSError, ValueError) as e:
            raise ValueError(
                f"{path.name}: not a readable JSON fingerprint record ({e})") from e
        if not isinstance(raw, dict):
            raise ValueError(f"{path.name}: a fingerprint record is a JSON object")
        rec = {"file": path.name, **raw}
        seq, pin = rec.get("seq"), rec.get("pin")
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
            raise ValueError(f"{path.name}: a record's seq is a positive integer")
        if not isinstance(pin, str) or not pin.endswith("_FINGERPRINTS"):
            raise ValueError(f"{path.name}: a record's pin names the PRE_* view it feeds")
        if pin in seen_pins:
            raise ValueError(
                f"{path.name}: pin {pin} is already fed by {seen_pins[pin]}")
        seen_pins[pin] = path.name
        for field in ("supersedes", "values"):
            table = rec.get(field)
            if not isinstance(table, dict) or not all(
                    isinstance(k, str) and isinstance(v, str)
                    and _FINGERPRINT_VALUE.match(v) for k, v in table.items()):
                raise ValueError(
                    f"{path.name}: {field} maps case ids to fingerprints "
                    "(16 lower-case hex characters)")
        if rec.get("values_unrecorded"):
            if rec["values"]:
                raise ValueError(
                    f"{path.name}: values_unrecorded is declared but values "
                    "are present — a case whose current fingerprint is not "
                    "baseline-pinned records only what it superseded")
        elif set(rec["values"]) != set(rec["supersedes"]):
            raise ValueError(
                f"{path.name}: a move records new values for exactly the "
                "cases it superseded — the two key sets differ")
        elif any(rec["values"][c] == old for c, old in rec["supersedes"].items()):
            case = next(c for c, old in rec["supersedes"].items()
                        if rec["values"][c] == old)
            raise ValueError(
                f"{path.name}: {case} is recorded with the same fingerprint "
                "before and after the move — a move that changes nothing is "
                "not a move, and the pin would read fresh instead of stale")
        fork = rec.get("forked_from")
        if fork is not None and (not isinstance(fork, int) or fork >= seq):
            raise ValueError(
                f"{path.name}: forked_from names an earlier move's seq")
        records.append(rec)
    records.sort(key=lambda r: (r["seq"], r["pin"]))
    if not records:
        raise ValueError(f"{records_dir}: no fingerprint records found")
    return records


def _fold_fingerprint_records(records):
    """Fold the records in landing order into (baseline, pins): each
    record's values overwrite the running fold, and a record's pin view
    is the dict of values it superseded. The chain is checked as it
    folds — a record whose superseded values are not the values the
    fold held for those cases was written against the wrong base, and
    is refused in plain words naming the file and the case. The one
    exception is a record that declares forked_from: it forked from the
    same base as that earlier move (the #683/#628 pair is the standing
    example), so its superseded values are checked against that move's.
    Records for cases the baseline never tracked (the piece case, the
    frames-2d workflow case) declare values_unrecorded and stand
    outside the fold: their record is the only home their old values
    have, and their current fingerprints are derived live, never
    pinned."""
    fold, pins, by_seq = {}, {}, {}
    for index, rec in enumerate(records):
        sup = rec["supersedes"]
        if index == 0:
            if set(sup) != set(rec["values"]):
                raise ValueError(
                    f"{rec['file']}: the first move's superseded values are "
                    "the whole baseline population — the fold starts there")
        elif not rec.get("values_unrecorded"):
            fork = rec.get("forked_from")
            for case, old in sup.items():
                if fork is not None and case in by_seq[fork]["supersedes"]:
                    held = by_seq[fork]["supersedes"][case]
                    base = f"the fork it declares (move {fork})"
                else:
                    held = fold.get(case)
                    base = "the fold of the moves before it"
                if held != old:
                    raise ValueError(
                        f"{rec['file']}: {case} is recorded as superseding "
                        f"{old}, but {base} held {held} — the record was "
                        "written against the wrong base; re-record it on "
                        "the merged tree")
        fold.update(rec["values"])
        pins[rec["pin"]] = dict(sup)
        by_seq[rec["seq"]] = rec
    return fold, pins


def _fingerprint_pins(records_dir=FINGERPRINT_RECORDS_DIR):
    """(baseline, pins) for TerritoryCaseTests, derived from the record
    set: the baseline is the fold of every move's recorded values, and
    each PRE_* view is its move's superseded values."""
    return _fold_fingerprint_records(_load_fingerprint_records(records_dir))


class TerritoryCaseTests(unittest.TestCase):
    """Territory cases (issue #353): an action may carry further cases on
    other types and steps, with ids of their own —
    `action:<name>@<type>/<step>` — beside the action's own case, whose
    plain id `action:<name>` never changes. The first territory case is
    generate on the customization type's piece step, the case PR #329 had
    to land without: identity was one case per action, and a second
    generate declaration would have shared `action:generate`'s ledger
    entry with a different fingerprint, each reading the other's runs as
    stale.

    The migration discipline is the point: the laptop's ledger holds
    entries under the pre-extension ids and fingerprints, and those
    entries must keep meaning what they mean. The pins below were
    recorded from the derivation at origin/main the moment before the
    extension landed (aefbf52) — if a future change renames a case or
    moves an action case's fingerprint, these tests fail, which is the
    moment to stop and think about the ledger, not to update the pins.

    The pins have moved exactly thirty-seven times since, deliberately, and
    each move is recorded here rather than smoothed over. The first was the
    currency fix (issues #346/#347/#386, PR #389), which grew what an
    action case's fingerprint covers — the fixture material it feeds,
    its action's catalog row, the recipe and type template files it
    runs through, the bytes of workflow files it feeds. Every action
    fingerprint moved; an entry recorded under a pre-currency
    fingerprint reads stale and is owed one re-run under the new shape,
    which is the designed read for a case whose definition changed
    (the old-ask test in LedgerCoverageTests pins the same read on the
    workflow path). The pre-currency values are kept below as
    PRE_CURRENCY_ACTION_FINGERPRINTS so that read is pinned too.

    The second move is one case's: action:i2v (issue #464, PR #471).
    Its declaration lost the setup that generated a still on the body
    step — a setup that could never run, because setups run after the
    walk to the case's own step, and the walk finishes the body step on
    its way, so the setup's job met the studio's step lock (409, "Body
    is approved. Reopen it to change it.") the first time the body
    build succeeded. Only i2v's fingerprint moved; the entry the laptop
    holds under the old one — the 409 fail itself — reads stale and is
    owed the re-run that proves the fix. The old value is kept below
    as PRE_464_ACTION_FINGERPRINTS so that read is pinned too.

    The third move is the same fix on the one other case that carried
    the defect: action:cutout (issue #472). Its declaration lost the
    identical setup — generate a still on the body step, approve it as
    front — which could never run for the same reason: setups run
    after the walk, and the walk finishes the body step on its way to
    the animation step. There the 409 stayed latent rather than
    observed: the case records an earlier walk finding on its way in,
    so its runs never reached the setup; i2v's live failure
    demonstrates the mechanism, and the code path proves the rest. The
    _cutout handler reads the subject's approved still — front first,
    then side, then back, then any still — which the walk already
    leaves behind (its _make_mesh approves the front still before the
    body step can finish), so the setup was redundant as well as
    conflicting. Only cutout's fingerprint moved; the entry the laptop
    holds under the old one reads stale and is owed the re-run that
    proves the fix. The old value is kept below as
    PRE_472_ACTION_FINGERPRINTS so that read is pinned too. With this
    fix, derivation itself refuses an action case whose setup names a
    step other than the case's own, so a fourth move of this kind
    cannot be written.

    The fourth move is one case's, and a change of shape rather than a
    repair: the piece case itself (issue #487). Its single ask — one
    piece, generated once — was proven unfulfillable live (issue #467:
    three of three runs at the still workflows' saved 256x256 returned
    the empty magenta field, the wiring proven sound), and Vira's
    disposition changed how the case runs the piece route instead of
    changing its ask: the piece recipe declares the size the ask draws
    at (1024x1024), and the case declares a spread — four variants in
    one pass, `pick: best` — so every variant is judged, the best is
    kept, and the pick is approved on the subject. Only the piece
    case's fingerprint moved; the entries the laptop holds under the
    old one — the blank-field fails themselves — read stale and are
    owed the re-run that proves the new shape. The old value is kept
    below as PRE_487_ACTION_FINGERPRINTS so that read is pinned too.

    The fifth move is every case's, workflow cases included (issues
    #458/#459/#460): the judge joined the fingerprint. A case judged
    by a different judge is a different test of the same run, and the
    fingerprint had never carried it — so the three cases that gained
    real judges there (the inpaint, the Wang blend, the flatanim
    sheet) would have kept verdicts the picture judge gave. Every
    fingerprint moved, including the cases whose judge did not change:
    the component is part of the payload, so its arrival re-proves
    every case once, the currency fix's trade made again. The old
    values are kept below as PRE_JUDGE_ACTION_FINGERPRINTS so that
    read is pinned too.

    The sixth move is three cases', and it is the fixture that moved,
    not a declaration: the test card's purple rectangle was redrawn
    ~2:1 (issue #618 — at 91x86 it read as a square, and the review
    case's model named it one). Every case whose fingerprint hashes
    the card's drawn bytes goes stale and re-runs, which is the
    designed read; among the action cases those are the three that
    feed card material — variant (card1024), palette-snap (the card)
    and lone-cleanup (the speckled card, drawn from the card).
    Only those three fingerprints moved. The old values are kept
    below as PRE_618_ACTION_FINGERPRINTS so that read is pinned too.

    The seventh move is one case's, recorded on main while the #618
    change was in flight: action:sound (issue #610). The sound action
    gained a declared cue length (a `seconds` field, default 2.0) and
    its handler started carrying it into the audio run, so only
    sound's fingerprint moved; the entry the laptop holds under the
    old one — the ~8-second mostly-silent fail — reads stale and is
    owed the re-run that proves the fix. The old value is kept below
    as PRE_610_ACTION_FINGERPRINTS so that read is pinned too.

    The eighth move is one workflow case's: workflow:frames-2d
    (issue #611). Its strip prompt named no colours, and at the
    1024x256 strip size the grayscale guide fixture through the Fun
    ControlNet at strength 1.0 held the output to the guide's palette
    — the case as designed had no source of colour, so it failed its
    saturation floor (0.0106 against 0.05) while the generation path
    was sound (the coordinator's direct-fill probes on the issue:
    the same size, seed and ControlNet strength with colour words
    measured saturation 0.3034). The prompt now gives the figure a
    look the way a real flatanim subject record has one — a bright
    red tunic and blue trousers, warm vivid colours — so only
    frames-2d's fingerprint moved; the entry the laptop holds under
    the old one — the grayscale fail itself — reads stale and is
    owed the re-run that proves the fix. The old value is kept below
    as PRE_611_WORKFLOW_FINGERPRINTS so that read is pinned too.

    The ninth move is two cases', and it is the recipe that moved,
    not a declaration: action:tile and action:wang (issue #683).
    Both base cases run through the biome art step, whose fill
    recipe asked for "one seamless material" and nothing else — no
    content words reach that ask from the step's data, and Klein
    answered it with flat fields at the correct size. The recipe
    (and its area twin, which no base case runs through) now asks
    for a seamless texture with a named surface, so tile's and
    wang's fingerprints moved; the entries the laptop holds under
    the old ones read stale and are owed the re-runs that prove the
    fix — tile's and wang's own runs ride the same new ask, and the
    generate territory case on the same step already re-proved
    itself live under it. The old values are kept below as
    PRE_683_ACTION_FINGERPRINTS so that read is pinned too.

    The tenth move is three cases', and it is the same recipe files
    that moved again: action:tile, action:wang and the biome
    territory case (issue #628). The starter's two material recipes
    — area/art and biome/art — gained a declaration (`lock: false`)
    on top of the ninth move's rewording: their asks demand a
    material filling the whole frame, no objects, and composition
    had stacked the game style lock's subject demand ("one clear
    subject, clean readable silhouette") in front of them. An
    action case's fingerprint hashes the recipe file of the step it
    runs through, so the two cases on area/art (tile, wang) and the
    one on biome/art (generate@biome/art, a territory case outside
    the baseline table below) moved, and nothing else did. The
    entries the laptop holds under the old fingerprints read stale
    and are owed one re-run under the lock-free composition. The
    old values of the two baseline-pinned cases are kept below as
    PRE_628_ACTION_FINGERPRINTS so that read is pinned too — the
    same values PRE_683 keeps, since both fixes forked from the
    same main and either alone suffices to stale them.

    The eleventh move is five cases', and it is the type template
    that moved, not a declaration: the body family — action:body,
    action:smooth, action:cutout, action:i2v and action:proportion
    (issues #721/#735). The starter's cast types shipped facetless,
    so the character type file — the one these five cases run
    through, and one their fingerprints hash — gained the lore,
    dialog and tags facet blocks a fresh game's characters hold
    their writing in. The npc, boss, enemy and sub-boss files gained
    the same blocks, but no baseline action case runs through them,
    so no other fingerprint moved. The entries the laptop holds
    under the old fingerprints read stale and are owed one re-run
    under the new template. The old values are kept below as
    PRE_721_ACTION_FINGERPRINTS so that read is pinned too.

    The twelfth move is two cases', and it is the recipe text that
    moved again: action:tile and action:wang (issue #752). The fill
    recipes' #683 surface prescription — "covered in fine grain,
    cracks and speckles" — names one pale gritty mineral surface
    whatever material a run names, and it dominated the composed
    tile ask: the two setup asks the Wang case sends differ only in
    the material's name, one trailing word, and the kept setup
    pictures measured the prescription's surface, not the materials
    (grass saturation 0.019 with no green dominance on one take;
    both materials pale beige at ~0.11 on the next), so the blend
    of the two had nothing to blend and the sheet read flat, twice.
    The recipes now name the material's own fine surface detail:
    the detail demand that makes a texture at all stays, and the
    material named in the ask carries the difference between
    materials. An action case's fingerprint hashes its step's
    recipe file, so tile's and wang's moved (and the biome
    territory case's, on the twin recipe — it is not one of the
    baseline-pinned action cases, so it is not kept here). The
    entries the laptop holds under the old fingerprints read stale
    and are owed one re-run under the new ask. The old values are
    kept below as PRE_752_ACTION_FINGERPRINTS so that read is
    pinned too.

    The thirteenth move is the same five cases' as the eleventh,
    and it is the type template that moved again: the starter's
    shape assumptions (issue #724, from the Stankyverse setup
    audit — a portrait crop offering only head/bust for a truck
    subject, a walk clip hard-required of subjects that roll or
    fly, town-RPG npc roles). The character type file these cases
    run through gained `full` as a portrait crop and lost the
    clips field's `must: [walk]`; the boss, enemy and sub-boss
    files lost the same requirement and the npc file gained
    roles, but no baseline action case runs through them, so no
    other baseline fingerprint moved. The entries the laptop
    holds under the old fingerprints read stale and are owed one
    re-run under the new template. The old values are kept below
    as PRE_724_ACTION_FINGERPRINTS so that read is pinned too.

    The fourteenth move is every case's, workflow cases included
    (issue #717): the judge part of the fingerprint became the
    judge's identity — the code behind its verdict, and for reviewed
    cases the review's model and contract — where the fifth move
    had carried only its name. The gap it closes is the fifth move's
    own limit, found by the post-#688 re-run wave: #688 fixed the
    chest yardstick in the proportion measure, and the body cases'
    standing passes, given under the broken ruler, read covered
    forever, because nothing the fingerprint covers had changed.
    Every fingerprint moved, including the cases whose judge's code
    did not: the part's shape changed, so its arrival re-proves
    every case once, the currency fix's trade made a third time.
    The old values are kept below as PRE_717_ACTION_FINGERPRINTS so
    that read is pinned too.

    The fifteenth move is the eleven reviewed action cases', and it
    is the review's identity that moved, under the fourteenth move's
    own rule (issue #877): what the VL review is sent for the
    animation cases changed — the animate case's strips and the
    sheet case's packed sheet are composed at native width under
    naming captions instead of fitted into the contact sheet's
    square cells, and their prompt slot states what produced the
    result instead of the no-prompt stand-in — and the review's
    prompt assembly and sheet composition are units of the identity
    the fourteenth move put in every reviewed case's fingerprint.
    So the eleven action cases the review reads (generate, icon,
    variant, tile, wang, body, sound, preview, smooth, cutout, i2v)
    moved, and the thirteen it never reads — the programmatic
    picture operations, proportion, flatanim — did not: a review
    change stales exactly the reviewed cases. The entries the
    laptop holds under the old fingerprints read stale and are
    owed one re-run and re-review under the review as it now
    stands. The old values are kept below as
    PRE_877_ACTION_FINGERPRINTS so that read is pinned too.

    The sixteenth move is one case's, and it is the strip judge's
    code that moved, under the fourteenth move's own rule:
    action:flatanim (issue #864). The animation QA the strip judge
    runs (imaging/animqa) gained a scene configuration — per-check
    gates on its island and drift checks — because the gate's
    lone-figure premises could never pass a composited scene. The
    defaults are unchanged, so the judge's verdicts on lone figures
    are what they were; but a case's judge part carries the judge's
    code, not only its behaviour, so flatanim's fingerprint moved
    and no other case's did — the strip judge reads no other
    baseline case. The entry the laptop holds under the old one
    reads stale and is owed one re-run under the judge as it now
    stands. The old value is kept below as
    PRE_864_ACTION_FINGERPRINTS so that read is pinned too.

    The seventeenth move is the picture measure's, and it is the
    judge code that moved again, under the fourteenth move's own
    rule (issue #1055): picture_stats — the one measure the
    picture-reading judges' verdict paths reach, the picture judge
    itself and the tile, wang, card, pixel, palette, majority,
    lone, shades, unfake, preview and downsheet judges that
    delegate to it — learned a number it had never taken, the
    mean brightness (mean luma), recorded as brightness_mean so
    a near-black picture can say so on the Smoke page. No
    judge's verdicts change: the new number passes nothing and
    fails nothing. But a case's judge part carries the judge's
    code, not only its behaviour, so the fingerprints of the
    fifteen baseline action cases those judges read moved —
    generate, icon, variant, tile, wang, flatanim, cutout, i2v,
    pixel, majority-vote, palette-snap, unfake, lone-cleanup,
    shade-steps and preview — and with them the workflow and
    territory cases the same judges read, whose fingerprints
    are not pinned here. The entries the laptop holds under
    the old fingerprints read stale and are owed one re-run
    under the judge as it now stands — the re-run whose
    measurements carry the new number. The old values are kept
    below as PRE_1055_ACTION_FINGERPRINTS so that read is
    pinned too.

    The eighteenth move is one case's, and it is the strip
    judge's code that moved again, under the fourteenth move's
    own rule: action:flatanim (issue #1092). The animation QA
    the strip judge runs (imaging/animqa) gained an opt-in
    proportion-stability gate — pose keys of one character are
    measured against a master skeleton, spread as generated
    and residuals after registration — because a production's
    keys changed proportions in motion with no check anywhere
    reading them. The gate is off unless a caller asks, and the
    strip judge does not ask, so its verdicts are what they
    were; but a case's judge part carries the judge's code,
    not only its behaviour, so flatanim's fingerprint moved
    and no other case's did — the strip judge reads no other
    baseline case. The entry the laptop holds under the old
    one reads stale and is owed one re-run under the judge as
    it now stands. The old value is kept below as
    PRE_1092_ACTION_FINGERPRINTS so that read is pinned too.

    The nineteenth move is one case's, and it is the strip
    judge's code that moved again, under the fourteenth move's
    own rule: action:flatanim (issue #1105). The proportion
    gate's landmark reader (imaging/keyreg, which animqa
    calls) learned feature-aware landmarks — a caller may
    supply named feature colours from which landmark lines
    are measured, with per-landmark provenance wherever a
    fixed height share still stands in — because the generic
    reader was wrong in absolute terms on near-uniform column
    silhouettes and a production's own ruler had to stand in
    for it. The gate stays off unless a caller asks, and the
    strip judge does not ask, so its verdicts are what they
    were; but a case's judge part carries the judge's code,
    not only its behaviour, so flatanim's fingerprint moved
    and no other case's did — the strip judge reads no other
    baseline case. The entry the laptop holds under the old
    one reads stale and is owed one re-run under the judge as
    it now stands. The old value is kept below as
    PRE_1105_ACTION_FINGERPRINTS so that read is pinned too.

    The twentieth move is one case's, and it is the strip
    judge's code that moved again, under the fourteenth move's
    own rule: action:flatanim (issue #1134). The proportion
    gate (imaging/keyreg, which animqa calls) learned to
    compare a landmark line only where the whole set read it
    the same measured way: a line any key read as a fallback
    estimate, or the set read by different routes, is now
    reported unmeasured instead of being subtracted from a
    measurement — the phantom deviation that exhausted every
    pose of the key-set loop's first live run. The gate is
    off unless a caller asks, and the strip judge does not
    ask, so its verdicts are what they were; but a case's
    judge part carries the judge's code, not only its
    behaviour, so flatanim's fingerprint moved and no other
    case's did — the strip judge reads no other baseline
    case. The entry the laptop holds under the old one reads
    stale and is owed one re-run under the judge as it now
    stands. The old value is kept below as
    PRE_1134_ACTION_FINGERPRINTS so that read is pinned too.

    The twenty-first move is the eleven reviewed cases', and it
    is the review's identity that moved again, under the
    fourteenth move's own rule (issue #1083): the clip tools
    learned to carry a clip's soundtrack instead of stripping
    it, and the review's media path reads a kept video through
    those tools — the clip probe is a unit of the review's
    identity closure, and the probe now reports every stream's
    duration beside the format's, which is where the clip
    tools' audio accounting reads a soundtrack's length. The
    frames the review samples from a kept video are the frames
    it sampled before, and its verdicts are what they were; but
    a case's judge part carries the code, not only its
    behaviour, so the eleven action cases the review reads
    (generate, icon, variant, tile, wang, body, sound, preview,
    smooth, cutout, i2v) moved, and the thirteen it never reads
    did not — the fifteenth move's set, exactly. The entries
    the laptop holds under the old fingerprints read stale and
    are owed one re-run and re-review under the review as it
    now stands. The old values are kept below as
    PRE_1083_ACTION_FINGERPRINTS so that read is pinned too.

    The twenty-second move is one case's, and it is the strip
    judge's code that moved again: action:flatanim (issue
    #1141). The plate silhouette the strip judge reads through
    (imaging/guidecheck, which the strip verdicts call) learned
    a ring-referenced read for a plate whose corner pixel
    misrepresents its background — the read that collapsed a
    keyed key's face to a single feature — and every face read
    now publishes the basis it was read on. A plate whose corner
    already represents it reads bit-identically, and a border
    with no plate background to reference keeps the corner
    read, so the judge's verdicts are what they were; but a
    case's judge part carries the judge's code, not only its
    behaviour, so flatanim's fingerprint moved and no other
    case's did — the strip judge reads no other baseline case.
    The entry the laptop holds under the old one reads stale
    and is owed one re-run under the judge as it now stands.
    The old value is kept below as
    PRE_1141_ACTION_FINGERPRINTS so that read is pinned too.

    The twenty-third move is one case's, and it is the strip
    judge's code that moved again, under the fourteenth move's
    own rule: action:flatanim (issue #1137). (It was drafted
    as a second twenty-first move beside the #1083 move above
    and renumbered as later moves landed first — #1141's
    twenty-second among them; the moves touched disjoint case
    sets, and are numbered here in the order they landed.)
    The animation judge (imaging/animqa) learned to read the
    figure only — caller-supplied figure masks, or masks
    derived from the figure's protected colours — and to
    refuse a lone-figure verdict on frames whose largest
    silhouette mass is not even half of everything drawn,
    instead of grading the set as if it were the figure. The
    masked mode is off unless a caller asks, and the refusal
    reaches only scene-shaped frames; the strip judge does not
    ask and its frames are lone figures, so its verdicts are
    what they were; but a case's judge part carries the
    judge's code, not only its behaviour, so flatanim's
    fingerprint moved and no other case's did — the strip
    judge reads no other baseline case. The entry the laptop
    holds under the old one reads stale and is owed one re-run
    under the judge as it now stands. The old value is kept
    below as PRE_1137_ACTION_FINGERPRINTS so that read is
    pinned too.

    The twenty-fourth move is one case's, and it is the strip
    judge's code that moved again: action:flatanim (issue
    #1147). The proportion gate inside anim-qa reads through
    imaging/keyreg, whose registration warp learned to start
    its canvas from the picture's own background instead of a
    transparent blank — an opaque key whose figure touches a
    frame edge used to come out of the warp carrying
    transparent margins it never had, be re-measured on the
    alpha basis over the warp's own pasted rectangle, and
    report the same phantom shoulder residual (-373 px)
    whatever the drawing — and whose landmark rows now publish
    the silhouette basis they were read on, the residual gate
    refusing to subtract readings taken on different bases. A
    picture with real transparency warps exactly as it did,
    and an opaque key's registered landmarks are read on the
    basis the key went in on, so the judge's verdicts are what
    they were; but a case's judge part carries the judge's
    code, not only its behaviour, so flatanim's fingerprint
    moved and no other case's did — the strip judge reads no
    other baseline case. The entry the laptop holds under the
    old one reads stale and is owed one re-run under the judge
    as it now stands. The old value is kept below as
    PRE_1147_ACTION_FINGERPRINTS so that read is pinned too.

    The twenty-fifth move is one case's, and it is the strip
    judge's code that moved again: action:flatanim (issue
    #1149). (Drafted as the twenty-fourth beside the #1147
    move above and renumbered when that move landed first;
    the moves are numbered here in the order they landed.)
    The landmark reader the strip judge reads through
    (imaging/keyreg) learned to match a feature's colours as
    colour classes and hue windows beside exact tones — the
    remedy the key-set loop's unmeasured text prescribes,
    which a generated drawing's drifted tones had made
    undeliverable as exact tones. The judge supplies no
    features, so its reads are what they were; but a case's
    judge part carries the judge's code, not only its
    behaviour, so flatanim's fingerprint moved and no other
    case's did — the strip judge reads no other baseline case.
    The entry the laptop holds under the old one reads stale
    and is owed one re-run under the judge as it now stands.
    The old value is kept below as
    PRE_1149_ACTION_FINGERPRINTS so that read is pinned too.

    The twenty-sixth move is the reviewed cases', and it is the
    review's identity that moved: the GLB container reader now
    lives in one function (issue #949). The review closure
    reaches that chunk split, so the review identity every
    reviewed case carries moved with it. The check judge
    reaches the same reader, so action:proportion moved too.
    Entries the laptop recorded under the old fingerprints read
    stale and are owed one re-run. The old values are kept
    below as PRE_949_ACTION_FINGERPRINTS so that read is
    pinned too.

    The twenty-seventh move is two cases', and it is the recipe
    file that arrived: action:cutout and action:i2v (issue
    #1021). Both run on the character type's animation step, and
    that step had no recipe, so the fingerprint hashed the
    missing file. The starter now ships the step's recipe, and
    a recipe being written is part of what the case runs
    through, so both fingerprints moved and no other baseline
    case's did. Entries the laptop recorded under the old ones
    read stale and are owed one re-run under the recipe as it
    now stands. The old values are kept below as
    PRE_1021_ACTION_FINGERPRINTS so that read is pinned too.

    The twenty-eighth move is one case's, and it is the strip
    judge's code that moved again: action:flatanim (issue
    #1194). The landmark reader the strip judge reads through
    (imaging/keyreg) learned to derive a feature definition's
    drift-tolerant window from its declared tones, and to read a
    feature's band edge from a mass rather than a scatter — so a
    definition measured from one picture transfers to generated
    drawings, and a trailing strip of stray pixels no longer
    mints an edge. The judge supplies no features, so its reads
    are what they were; but a case's judge part carries the
    judge's code, not only its behaviour, so flatanim's
    fingerprint moved and no other case's did — the strip judge
    reads no other baseline case. The entry the laptop holds
    under the old one reads stale and is owed one re-run under
    the judge as it now stands. The old value is kept below as
    PRE_1194_ACTION_FINGERPRINTS so that read is pinned too.

    The twenty-ninth move is three cases', and it is the ear-lobe
    read that moved (issue #1301). A lower head that narrows and
    then widens again, while staying under the skull, now counts
    as ears. The mesh judge reaches that function, so action:body
    and action:smooth moved with it, and the check judge reaches
    it too, so action:proportion moved as well. Entries the laptop
    recorded under the old ones read stale and are owed one
    re-run under the measure as it now stands. The old values are
    kept below as PRE_1301_ACTION_FINGERPRINTS so that read is
    pinned too.

    The thirtieth move is the eleven reviewed cases', and it is the
    frame sampler that moved (issue #1375). frames() drops pngs a
    previous run left in the folder before it samples, and the
    review identity reaches that function through video_frames, so
    those eleven moved and action:flatanim did not. Entries the
    laptop recorded under the old ones read stale and are owed one
    re-run under the sampler as it now stands. The old values are
    kept below as PRE_1375_ACTION_FINGERPRINTS so that read is
    pinned too.

    Another move is two cases', and it is the mesh check that moved
    (issue #1372). A height failure that still has triangles no longer
    publishes a piece count and a share it never measured. The mesh
    judge reaches that function, so action:body and action:smooth
    moved and no other baseline case did. Entries the laptop recorded
    under the old ones read stale and are owed one re-run under the
    check as it now stands. The old values are kept below as
    PRE_1372_ACTION_FINGERPRINTS so that read is pinned too.

    Another move is three cases', and it is the proportion measure's
    no-silhouette path that moved (issue #1306). A blank plate
    measured under a forced back view now fails as a back view
    instead of being relabelled front. The proportion measure is
    part of the body, smooth and proportion cases' fingerprints, and
    that code moved, so all three moved and no other baseline case
    did. Entries the laptop recorded under the old ones read stale
    and are owed one re-run under the measure as it now stands. The
    old values are kept below as PRE_1306_ACTION_FINGERPRINTS so
    that read is pinned too.

    Another move is two cases', and it is the mesh check that moved
    again (issue #1371). A mesh with no triangles at all — a point
    cloud, a failed export — no longer passes the one-body check on
    its vertices alone: the check fails it, and the share it used to
    publish for the empty piece measure is left unmeasured. The mesh
    judge reaches that function, so action:body and action:smooth
    moved and no other baseline case did. Entries the laptop recorded
    under the old ones read stale and are owed one re-run under the
    check as it now stands. The old values are kept below as
    PRE_1371_ACTION_FINGERPRINTS so that read is pinned too.

    Another move is two cases', and it is the mesh piece measure
    that moved (issue #1459). largest_share no longer answers an
    empty face array with a vacuous (1.0, 0): it refuses in plain
    words, and a point cloud's share is recorded unmeasured where
    the enrolment publishes it. The mesh judge reaches that
    function, so action:body and action:smooth moved and no other
    baseline case did. Entries the laptop recorded under the old
    ones read stale and are owed one re-run under the measure as
    it now stands. The old values are kept below as
    PRE_1459_ACTION_FINGERPRINTS so that read is pinned too.

    Another move is one case's, and it is the card judge's new
    per-region colour read that moved (issue #1230). judge_card
    now measures each named region's interior colour against the
    card's exact colour within a stated tolerance, beside the
    colour word it always read — a hue could rotate inside its
    band invisibly before, and the ledger's edit cases did. The
    card judge reaches that read, so action:variant moved and no
    other baseline case did. Entries the laptop recorded under
    the old one read stale and are owed one re-run under the
    judge as it now stands. The old value is kept below as
    PRE_1230_ACTION_FINGERPRINTS so that read is pinned too.

    Another move is one case's, and it is the material judge and
    the lit preview that moved (issue #1235). The preview's fill
    and low lights stand far outside the frame, and at the one
    shared intensity they arrived too weak to read — their
    figures sat at the backdrop's own brightness, so a person
    approving a set from the preview approved two of its three
    lights blind. Each light's intensity is now priced for its
    distance, and the material judge reads each panel's
    legibility — its figure against its own ground — instead of
    the strip's variation as a whole. The preview's rendering
    and the material judge are both part of
    action:material-maps' fingerprint, so that case moved and
    no other baseline case did. Entries the laptop recorded
    under the old one read stale and are owed one re-run under
    the preview and judge as they now stand. The old value is
    kept below as PRE_1235_ACTION_FINGERPRINTS so that read is
    pinned too.

    Another move is two cases', and it is the mesh judge's new
    appendage read that moved (issue #1007). The judge now reads
    a mesh's mid-height width against its upper body whether or
    not the asset lists measures — a sheet or train fused to a
    body is one piece with it and passed every gate that ran,
    and a subject listing no measures had no silhouette read of
    any kind standing between it and a keep. The mesh judge
    reaches that read, so action:body and action:smooth moved
    and no other baseline case did. Entries the laptop recorded
    under the old ones read stale and are owed one re-run under
    the judge as it now stands. The old values are kept below
    as PRE_1007_ACTION_FINGERPRINTS so that read is pinned too.

    The pins' home moved (issue #1239). The dicts that used to stand
    below this docstring — the baseline and one PRE_* dict per move —
    were one shared block every judge PR had to edit, so two judge
    PRs in flight at once collided on it and paid a renumbering
    merge round (the three-way reconciliation of the twenty-first
    through twenty-third moves, and the extra rounds of the
    twenty-fourth and twenty-fifth, are this issue's evidence). The
    record now lives in tests/unit/smoke_fingerprints/: one JSON
    file per move, in landing order, each carrying the values the
    move superseded, the values it recorded, and its prose note.
    The attributes below are derived from those records by a fold
    at import, and the fold checks the chain as it goes — a record
    whose superseded values are not the ones the fold held is
    refused in plain words, naming the file and the case.
    Recording a new move is adding one record file; its note
    carries the move's prose in place of a new paragraph here.
    This docstring is the history of the first thirty-seven moves
    and is not extended — and its later paragraphs sit in append
    order, not landing order: the records carry the true order,
    which for the last moves differs (the #1372 re-pin landed
    before the #1375 re-pin it is narrated after, the second of
    two forks the migration found in the block; the records name
    both). Two moves touching different cases now merge without
    either renumbering the other's record; two touching the same
    case still reconcile, on the second one's chain refusal —
    that case's record was written against a base that has moved,
    which is the designed read.
    """

    PIECE_ID = "action:generate@customization/piece"

    # Every case id the pre-extension derivation produced.
    BASELINE_IDS = (
        'action:body', 'action:correct', 'action:cutout',
        'action:flatanim', 'action:frame', 'action:generate',
        'action:i2v', 'action:icon', 'action:lone-cleanup',
        'action:majority-vote', 'action:material-maps', 'action:normal-map',
        'action:outline', 'action:palette-snap', 'action:pixel',
        'action:preview', 'action:proportion', 'action:shade-steps',
        'action:smooth', 'action:sound', 'action:tile',
        'action:unfake', 'action:variant', 'action:wang',
        'workflow:ace-step-1.5-turbo', 'workflow:direct3d-v3-1536', 'workflow:flux3-klein',
        'workflow:flux3-klein-edit', 'workflow:frames-2d', 'workflow:guide-redraw',
        'workflow:hi3d-int8', 'workflow:hunyuan-2.0-mv', 'workflow:hunyuan-2.0-mv-turbo',
        'workflow:hunyuan-2.1', 'workflow:klein-base-4b', 'workflow:klein-base-4b-edit',
        'workflow:krea2-turbo', 'workflow:krea2-turbo-edit', 'workflow:pixal3d-mv',
        'workflow:proportion-fix', 'workflow:qwen-bf16', 'workflow:qwen-bf16-edit',
        'workflow:qwen-int8', 'workflow:qwen-int8-edit', 'workflow:qwen3-vl-int8',
        'workflow:sam3-segment', 'workflow:scunet-denoise', 'workflow:sd15',
        'workflow:sd15-edit', 'workflow:sd3', 'workflow:sd3-edit',
        'workflow:sdxl', 'workflow:sdxl-edit', 'workflow:sdxl-turbo',
        'workflow:stable-audio-3', 'workflow:tile-seamless', 'workflow:wan2.2-ti2v-5b',
        'workflow:wang-masked-edit', 'workflow:zimage-turbo', 'workflow:zimage-turbo-edit',
    )

    # The pins' home (issue #1239): the baseline and every PRE_* view
    # are derived from the per-move records in smoke_fingerprints/ —
    # one JSON file per deliberate move, folded in landing order by
    # _fingerprint_pins() above, which checks the chain as it folds
    # and refuses a record written against the wrong base in plain
    # words, naming the file. Recording a move is adding one record
    # file (the procedure is the records' README); no shared block is
    # edited, so two judge PRs in flight at once no longer collide on
    # the record.
    _BASELINE_DERIVED, _PRE_PINS = _fingerprint_pins()
    BASELINE_ACTION_FINGERPRINTS = _BASELINE_DERIVED
    PRE_CURRENCY_ACTION_FINGERPRINTS = _PRE_PINS["PRE_CURRENCY_ACTION_FINGERPRINTS"]
    PRE_464_ACTION_FINGERPRINTS = _PRE_PINS["PRE_464_ACTION_FINGERPRINTS"]
    PRE_472_ACTION_FINGERPRINTS = _PRE_PINS["PRE_472_ACTION_FINGERPRINTS"]
    PRE_487_ACTION_FINGERPRINTS = _PRE_PINS["PRE_487_ACTION_FINGERPRINTS"]
    PRE_JUDGE_ACTION_FINGERPRINTS = _PRE_PINS["PRE_JUDGE_ACTION_FINGERPRINTS"]
    PRE_618_ACTION_FINGERPRINTS = _PRE_PINS["PRE_618_ACTION_FINGERPRINTS"]
    PRE_610_ACTION_FINGERPRINTS = _PRE_PINS["PRE_610_ACTION_FINGERPRINTS"]
    PRE_611_WORKFLOW_FINGERPRINTS = _PRE_PINS["PRE_611_WORKFLOW_FINGERPRINTS"]
    PRE_683_ACTION_FINGERPRINTS = _PRE_PINS["PRE_683_ACTION_FINGERPRINTS"]
    PRE_628_ACTION_FINGERPRINTS = _PRE_PINS["PRE_628_ACTION_FINGERPRINTS"]
    PRE_721_ACTION_FINGERPRINTS = _PRE_PINS["PRE_721_ACTION_FINGERPRINTS"]
    PRE_752_ACTION_FINGERPRINTS = _PRE_PINS["PRE_752_ACTION_FINGERPRINTS"]
    PRE_724_ACTION_FINGERPRINTS = _PRE_PINS["PRE_724_ACTION_FINGERPRINTS"]
    PRE_717_ACTION_FINGERPRINTS = _PRE_PINS["PRE_717_ACTION_FINGERPRINTS"]
    PRE_877_ACTION_FINGERPRINTS = _PRE_PINS["PRE_877_ACTION_FINGERPRINTS"]
    PRE_864_ACTION_FINGERPRINTS = _PRE_PINS["PRE_864_ACTION_FINGERPRINTS"]
    PRE_1055_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1055_ACTION_FINGERPRINTS"]
    PRE_1092_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1092_ACTION_FINGERPRINTS"]
    PRE_1105_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1105_ACTION_FINGERPRINTS"]
    PRE_1134_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1134_ACTION_FINGERPRINTS"]
    PRE_1083_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1083_ACTION_FINGERPRINTS"]
    PRE_1141_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1141_ACTION_FINGERPRINTS"]
    PRE_1137_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1137_ACTION_FINGERPRINTS"]
    PRE_1147_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1147_ACTION_FINGERPRINTS"]
    PRE_1149_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1149_ACTION_FINGERPRINTS"]
    PRE_949_ACTION_FINGERPRINTS = _PRE_PINS["PRE_949_ACTION_FINGERPRINTS"]
    PRE_1021_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1021_ACTION_FINGERPRINTS"]
    PRE_1194_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1194_ACTION_FINGERPRINTS"]
    PRE_1301_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1301_ACTION_FINGERPRINTS"]
    PRE_1372_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1372_ACTION_FINGERPRINTS"]
    PRE_1375_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1375_ACTION_FINGERPRINTS"]
    PRE_1306_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1306_ACTION_FINGERPRINTS"]
    PRE_1371_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1371_ACTION_FINGERPRINTS"]
    PRE_1459_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1459_ACTION_FINGERPRINTS"]
    PRE_1230_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1230_ACTION_FINGERPRINTS"]
    PRE_1235_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1235_ACTION_FINGERPRINTS"]
    PRE_1007_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1007_ACTION_FINGERPRINTS"]
    PRE_1234_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1234_ACTION_FINGERPRINTS"]
    PRE_1233_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1233_ACTION_FINGERPRINTS"]
    PRE_1229_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1229_ACTION_FINGERPRINTS"]
    PRE_1071_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1071_ACTION_FINGERPRINTS"]
    PRE_1579_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1579_ACTION_FINGERPRINTS"]
    PRE_924_ACTION_FINGERPRINTS = _PRE_PINS["PRE_924_ACTION_FINGERPRINTS"]
    PRE_935_ACTION_FINGERPRINTS = _PRE_PINS["PRE_935_ACTION_FINGERPRINTS"]
    PRE_986_ACTION_FINGERPRINTS = _PRE_PINS["PRE_986_ACTION_FINGERPRINTS"]
    PRE_955_ACTION_FINGERPRINTS = _PRE_PINS["PRE_955_ACTION_FINGERPRINTS"]
    PRE_1073_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1073_ACTION_FINGERPRINTS"]
    PRE_923_ACTION_FINGERPRINTS = _PRE_PINS["PRE_923_ACTION_FINGERPRINTS"]
    PRE_1072_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1072_ACTION_FINGERPRINTS"]
    PRE_1077_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1077_ACTION_FINGERPRINTS"]
    PRE_1077_WORKFLOW_FINGERPRINTS = _PRE_PINS["PRE_1077_WORKFLOW_FINGERPRINTS"]
    PRE_1074_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1074_ACTION_FINGERPRINTS"]
    PRE_1074_SHEET_ACTION_FINGERPRINTS = _PRE_PINS["PRE_1074_SHEET_ACTION_FINGERPRINTS"]

    # The fingerprint action:variant carried until the card judge
    # learned to read each region's colour as a number beside the
    # word (issue #1230). The card judge reaches that read.
    # Entries the laptop recorded under this read stale and are
    # owed one re-run under the judge as it now stands.
    PRE_1230_ACTION_FINGERPRINTS = {
        'action:variant': '6d9a1e1e906770f8',
    }

    # The fingerprint action:material-maps carried until the lit
    # preview's lights were priced for their distance and the
    # material judge learned to read each panel's legibility
    # (issue #1235). The preview's rendering and that judge are
    # both in the case's closure. Entries the laptop recorded
    # under this read stale and are owed one re-run under the
    # preview and judge as they now stand.
    PRE_1235_ACTION_FINGERPRINTS = {
        'action:material-maps': '35c0d2a0203b7b23',
    }

    # The fingerprints action:body and action:smooth carried until
    # the mesh judge learned to read a mesh's mid-height flare
    # whether or not the asset lists measures (issue #1007). The
    # mesh judge reaches that read. Entries the laptop recorded
    # under these read stale and are owed one re-run under the
    # judge as it now stands.
    PRE_1007_ACTION_FINGERPRINTS = {
        'action:body': '16f5dee214fdb195',
        'action:smooth': '0782ea0e616e424f',
    }

    # The fingerprints action:normal-map and action:material-maps
    # carried until their judges learned the flatness census (issue
    # #1234): the deviation of each derived map inside the regions
    # the source holds flat, reported per map. Both judges' code is
    # part of the fingerprint. Entries the laptop recorded under
    # these read stale and are owed one re-run under the judges as
    # they now stand.
    PRE_1234_ACTION_FINGERPRINTS = {
        'action:normal-map': '310b32157c406ca9',
        'action:material-maps': 'df9c889d79430729',
    }

    def setUp(self):
        self.cases = cases_mod.derive_cases()
        self.by_id = {c.id: c for c in self.cases}

    def _entry(self, fingerprint, verdict="pass", with_request=True):
        entry = {"at": "2026-12-07T00:00:00-06:00", "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": verdict, "seconds": 12.5,
                 "vram_mib": 8000, "fingerprint": fingerprint, "measurements": {},
                 "problems": [], "notProven": []}
        if with_request:
            entry["request"] = {"prompt": "a brass compass", "negative": None,
                                "seed": 4242, "size": [512, 512],
                                "workflow": "klein-base-4b", "models": [], "settings": {}}
        return entry

    def test_the_piece_case_derives_with_its_territory_id(self):
        piece = self.by_id[self.PIECE_ID]
        self.assertEqual(piece.kind, "action")
        self.assertEqual(piece.run["action"], "generate")
        self.assertEqual(piece.run["type"], "customization")
        self.assertEqual(piece.run["step"], "piece")
        self.assertEqual(piece.judge, "picture")
        self.assertIn("customization / piece", piece.label)
        # The action's own case is untouched by the second declaration.
        own = self.by_id["action:generate"]
        self.assertEqual(own.run["type"], "item")
        self.assertEqual(own.run["step"], "art")
        # Lookup: the bare name is the action's own case; the territory is
        # reached by its qualified name or its full id.
        self.assertIs(cases_mod.case_by_id(self.cases, "generate"), own)
        self.assertIs(cases_mod.case_by_id(self.cases, "generate@customization/piece"), piece)
        self.assertIs(cases_mod.case_by_id(self.cases, self.PIECE_ID), piece)

    def test_entries_recorded_before_the_949_glb_reader_read_stale(self):
        """The reviewed cases' entries from before the one GLB reader
        (issue #949) read stale: the review's identity includes that
        reader, and the check judge reaches it too."""
        old = self.PRE_949_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1021_animation_recipe_read_stale(self):
        """action:cutout and action:i2v entries from before the
        character animation recipe (issue #1021) read stale: both
        cases hash that recipe file, which was missing."""
        old = self.PRE_1021_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1301_ear_read_read_stale(self):
        """action:body, action:smooth and action:proportion entries
        from before the ear-lobe rebound counted (issue #1301) read
        stale: those judges' proportion measure is part of the
        fingerprint, and that code moved."""
        old = self.PRE_1301_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1375_frame_sampler_read_stale(self):
        """The reviewed cases' entries from before the frame sampler
        dropped leftover pngs (issue #1375) read stale: the review
        identity reaches that sampler through video_frames."""
        old = self.PRE_1375_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1372_mesh_check_read_stale(self):
        """action:body and action:smooth entries from before an
        unmeasured piece count was left absent (issue #1372) read
        stale: the mesh judge's code is part of the fingerprint."""
        old = self.PRE_1372_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1371_mesh_check_read_stale(self):
        """action:body and action:smooth entries from before the
        one-body check refused a triangle-less mesh (issue #1371)
        read stale: the mesh judge's code is part of the
        fingerprint."""
        old = self.PRE_1371_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1306_back_view_read_stale(self):
        """action:body, action:smooth and action:proportion entries
        from before a blank back-view plate stopped failing as front
        (issue #1306) read stale: those cases' fingerprints carry
        the proportion measure, and that code moved."""
        old = self.PRE_1306_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1459_vacuous_share_read_stale(self):
        """action:body and action:smooth entries from before
        largest_share stopped answering an empty face array with a
        vacuous (1.0, 0) (issue #1459) read stale: the mesh judge's
        code is part of the fingerprint, and that code moved."""
        old = self.PRE_1459_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1234_flat_census_read_stale(self):
        """action:normal-map and action:material-maps entries from
        before their judges learned the flatness census (issue
        #1234) read stale: those judges' code is part of the
        fingerprint, and that code moved."""
        old = self.PRE_1234_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1230_region_colour_read_stale(self):
        """action:variant entries from before the card judge learned
        to read each region's colour as a number beside the word
        (issue #1230) read stale: the card judge's code is part of
        the fingerprint, and that code moved."""
        old = self.PRE_1230_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1233_flat_field_read_stale(self):
        """action:lone-cleanup entries from before a lone pixel
        interrupting a flat field counted as a stray, and before
        its judge counted the strays remaining (issue #1233), read
        stale: the case's fixture, expectation and judge code are
        part of the fingerprint, and all three moved."""
        old = self.PRE_1233_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1007_appendage_read_stale(self):
        """action:body and action:smooth entries from before the
        mesh judge learned to read a mesh's mid-height flare
        whether or not the asset lists measures (issue #1007)
        read stale: the mesh judge's code is part of the
        fingerprint, and that code moved."""
        old = self.PRE_1007_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1235_legibility_read_stale(self):
        """action:material-maps entries from before the lit
        preview's lights were priced for their distance and the
        material judge learned each panel's legibility (issue
        #1235) read stale: the preview's rendering and that
        judge's code are part of the fingerprint, and both moved."""
        old = self.PRE_1235_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1229_calibration_read_stale(self):
        """action:flatanim entries from before the landmark reader's
        routes were extracted for calibration and its leg segment
        defined once (issue #1229) read stale: the reader's code is
        part of the fingerprint, and that code moved."""
        old = self.PRE_1229_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_986_clone_dedup_read_stale(self):
        """action:proportion's entries from before the clone
        deduplication (issue #986) read stale: the proportion
        driver's code is part of the case's fingerprint, and the
        dedup folded its ratio-gate filter into one generator."""
        old = self.PRE_986_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_955_perpixel_vectorisation_read_stale(self):
        """action:lone-cleanup's and action:proportion's entries
        from before the per-pixel vectorisation (issue #955) read
        stale: the flatfinish cleanup and the proportion mask code
        are part of these cases' fingerprints, and both were
        vectorised — byte-identical outputs, new code."""
        old = self.PRE_955_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_924_turnaround_wiring_read_stale(self):
        """The five body-family cases' entries from before the
        turnaround sheet was wired to its production caller (issue
        #924) read stale: the starter character type and body
        recipe those cases run through are part of their
        fingerprints, and both gained the turnaround surface."""
        old = self.PRE_924_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_935_scenario_fingerprint_read_stale(self):
        """The eleven reviewed action cases' entries from before the
        scenario joined the fingerprint (issue #935) read stale: the
        words the VL review judges a kept result against are part of
        those cases' fingerprints now, and the entries were recorded
        under fingerprints that carried no scenario at all — a
        reworded scenario would have left them reading fresh under
        judging they were never rendered against."""
        old = self.PRE_935_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1073_self_certifying_judges_read_stale(self):
        """action:outline, action:shade-steps and action:proportion
        entries from before their judges stopped taking the run's word
        for the result (issue #1073) read stale: each judge read its
        expectations off the run's own report, so the runs those
        entries record were never held to the input — the shade-steps
        entry among them could be the six-band ramp that came back as
        four and passed. The judges measure for themselves now, their
        code is part of these cases' fingerprints, and that code
        moved. action:wang's entry reads stale for the mirror reason:
        its judge's identity folded in tile.seam_score, a measurement
        the wang verdict never made, and the root is removed — the
        identity the entry was recorded under names code the verdict
        did not stand on."""
        old = self.PRE_1073_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_923_audio_content_read_stale(self):
        """action:sound entries from before the audio judge learned to
        read the sound itself (issue #923) read stale: the judge read
        existence and bytes only, so the runs those entries record
        were never held to the sound's content — a saved silence or a
        test tone stood where a real sound stands. The judge decodes
        and measures the file now, its code is part of this case's
        fingerprint, and that code moved."""
        old = self.PRE_923_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1074_sheet_wiring_read_stale(self):
        """action:sheet and action:flatanim entries from before the
        sheet judge was wired to the sheet action (issue #1074) read
        stale: the sheet entry was recorded under the picture judge,
        which reads the packed sheet as one picture and was never
        held to the packing — the cell count, the geometry, a whole
        figure in every cell — and the flatanim entry under a judge
        part that carried no review, its scenario unread by any
        judge. The sheet judge reads both cases now and both stand
        in the reviewable set, so their judge parts moved."""
        old = {**self.PRE_1074_ACTION_FINGERPRINTS,
               **self.PRE_1074_SHEET_ACTION_FINGERPRINTS}
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1072_report_reads_stale(self):
        """The four report cases' entries from before their judges
        learned to read the reports they are handed (issue #1072) read
        stale: three of the judges passed every completed report on
        the handler's ok alone, and the export judge let an export of
        nothing pass, so the runs those entries record were never held
        to their own reports' contents. The judges read the reports
        now, their code is part of these cases' fingerprints, and that
        code moved. The cases stand outside the tracked baseline, so
        the move's record is the only home their old values have."""
        old = self.PRE_1072_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1077_one_body_line_read_stale(self):
        """action:body and action:smooth entries from before the mesh
        one-body line was drawn where the scenarios promise (issue
        #1077) read stale: the line stood at 0.6, so a body whose
        second piece held 39% of the vertices passed a scenario that
        promises no extra bodies; the line stands at 0.9 now, the mesh
        judge's code is part of these cases' fingerprints, and that
        code moved."""
        old = self.PRE_1077_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_workflow_entries_recorded_before_the_1077_moves_read_stale(self):
        """The nine workflow entries from before issue #1077 read
        stale: six mesh cases carry the mesh judge whose one-body
        line moved, and the three edit cases (sdxl-edit, sd15-edit,
        flux3-klein-edit) now feed the slots their catalog rows
        declare — the second picture the IPAdapter steering rides,
        the extra reference slots — where their runs once fed only
        the card, so the runs those entries record never exercised
        the advertised chains."""
        old = self.PRE_1077_WORKFLOW_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1071_refine_read_read_stale(self):
        """action:body and action:smooth entries from before the mesh
        judge learned to read a refine's return against the body it
        was fed (issue #1071) read stale: the mesh judge's code is
        part of those cases' fingerprints, and that code moved."""
        old = self.PRE_1071_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_1579_starter_baseline_read_stale(self):
        """Entries for the nineteen action cases from before the
        twelve facetless starter types gained the lore + tags
        baseline (issue #1579) read stale: the starter types are
        part of these cases' identity, and those files moved."""
        old = self.PRE_1579_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_the_flatanim_entry_recorded_before_the_1194_derivation_reads_stale(self):
        """action:flatanim entries from before the landmark reader
        learned to derive a feature's drift window from its tones
        (issue #1194) read stale: the strip judge's code is part of
        the case's fingerprint, and that code moved."""
        old = self.PRE_1194_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_existing_ids_and_action_fingerprints_are_unchanged(self):
        """The migration pin: every pre-extension case still derives,
        under the same id, and every action case carries the fingerprint
        the current derivation gives it — re-pinned only for the
        deliberate moves recorded in the class docstring, so an entry
        recorded under a current fingerprint reads fresh."""
        for case_id in self.BASELINE_IDS:
            self.assertIn(case_id, self.by_id, case_id)
        for case_id, fingerprint in self.BASELINE_ACTION_FINGERPRINTS.items():
            self.assertEqual(self.by_id[case_id].fingerprint, fingerprint, case_id)
        # And the extension added exactly one case at its landing; the
        # #391 wave (CaselessWaveTests) later added its own on top, under
        # the same discipline — the baseline above is the part that must
        # never move.
        self.assertIn(self.PIECE_ID, set(self.by_id) - set(self.BASELINE_IDS))

    def test_a_real_shaped_ledger_reads_the_same_states(self):
        """Entries recorded under the current ids and fingerprints read
        through coverage with exactly the states they had: a pass is a
        pass, a fail is a fail, an entry under an older shape is stale, a
        pass with no prompt on record is owed its redo. The territory
        case, which no old ledger can hold an entry for, reads never
        run; and when its own entry arrives, neither the action's row
        nor the headline counts move."""
        fp = self.BASELINE_ACTION_FINGERPRINTS
        klein = self.by_id["workflow:klein-base-4b"]
        entries = {
            "action:generate": self._entry(fp["action:generate"], "pass"),
            "action:tile": self._entry(fp["action:tile"], "fail"),
            "action:sound": self._entry(fp["action:sound"], "unjudged"),
            "action:pixel": self._entry(fp["action:pixel"], "pass", with_request=False),
            "action:frame": self._entry("recorded-under-an-older-shape", "pass"),
            "workflow:klein-base-4b": self._entry(klein.fingerprint, "pass"),
        }
        doc = {"schema": ledger_mod.SCHEMA, "cases": dict(entries)}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        states = cov["cases"]
        self.assertEqual(states["action:generate"], "pass")
        self.assertEqual(states["action:tile"], "fail")
        self.assertEqual(states["action:sound"], "unjudged")
        self.assertEqual(states["action:pixel"], "no-prompt")
        self.assertEqual(states["action:frame"], "stale")
        self.assertEqual(states["workflow:klein-base-4b"], "pass")
        self.assertEqual(states[self.PIECE_ID], "never")
        generate_row = next(r for r in cov["actions"] if r["id"] == "generate")
        self.assertEqual(generate_row["case"], "action:generate")
        self.assertEqual(generate_row["state"], "pass")
        territory_row = next(r for r in cov["territory"] if r["id"] == self.PIECE_ID)
        self.assertEqual(territory_row["state"], "never")
        self.assertEqual(territory_row["action"], "generate")
        self.assertEqual(territory_row["type"], "customization")
        self.assertEqual(territory_row["step"], "piece")
        self.assertEqual(cov["counts"]["pass"], 2)
        self.assertEqual(cov["counts"]["fail"], 1)
        # The territory case's own entry arrives: its row reads the new
        # state, and nothing else in the report moves.
        piece = self.by_id[self.PIECE_ID]
        entries[self.PIECE_ID] = self._entry(piece.fingerprint, "pass")
        cov2 = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": entries})
        territory_row2 = next(r for r in cov2["territory"] if r["id"] == self.PIECE_ID)
        self.assertEqual(territory_row2["state"], "pass")
        self.assertEqual(cov2["counts"], cov["counts"])
        generate_row2 = next(r for r in cov2["actions"] if r["id"] == "generate")
        self.assertEqual(generate_row2["state"], "pass")
        self.assertEqual(generate_row2["entry"]["fingerprint"], fp["action:generate"])

    def test_entries_recorded_before_the_currency_fix_read_stale(self):
        """The other side of the re-pin: an entry the laptop recorded
        under a pre-currency action fingerprint — a pass, earned fairly
        under the old shape — reads stale through the new derivation.
        That is the designed read for a case whose definition changed
        (the entry is owed one re-run, not distrusted), and it is what
        every recorded action pass does exactly once when the currency
        fix lands."""
        old = self.PRE_CURRENCY_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:generate": self._entry(old["action:generate"], "pass"),
            "action:tile": self._entry(old["action:tile"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:generate"], "stale")
        self.assertEqual(cov["cases"]["action:tile"], "stale")

    def test_entries_recorded_before_the_judge_move_read_stale(self):
        """The same designed read for the fifth move: entries recorded
        under pre-judge fingerprints read stale under the new
        derivation — including action:generate's and action:tile's,
        whose judges never changed. The judge component is part of
        every case's fingerprint, so its arrival re-proves every case
        once; what the move buys is that the three cases whose judges
        did change (inpaint, the Wang blend, flatanim) cannot keep
        verdicts the picture judge gave."""
        old = self.PRE_JUDGE_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:generate": self._entry(old["action:generate"], "pass"),
            "action:tile": self._entry(old["action:tile"], "pass"),
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:generate"], "stale")
        self.assertEqual(cov["cases"]["action:tile"], "stale")
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_entries_recorded_before_the_judge_identity_move_read_stale(self):
        """The same designed read for the fourteenth move: entries
        recorded under pre-identity fingerprints read stale under the
        new derivation — every action case, including the ones whose
        judge's code never changed, because the judge part's shape
        changed under all of them. What the move buys is the read
        this issue exists for: a verdict the old judge gave — the
        body cases' passes under the pre-#688 ruler are the standing
        example — can no longer read covered after its judge is
        fixed; it reads stale and is owed a re-run under the judge
        as it now stands."""
        old = self.PRE_717_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fingerprint, "pass")
            for case_id, fingerprint in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_the_i2v_entry_recorded_before_the_464_fix_reads_stale(self):
        """The same designed read for the one-case move: the laptop's
        action:i2v entry — the 409 fail the old declaration produced —
        was recorded under the pre-#464 fingerprint, so under the new
        derivation it reads stale and the case is owed the re-run that
        proves the fix, rather than the fail standing as its state."""
        old = self.PRE_464_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:i2v": self._entry(old["action:i2v"], "fail")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:i2v"], "stale")

    def test_the_cutout_entry_recorded_before_the_472_fix_reads_stale(self):
        """The same designed read for cutout's move: the laptop's
        action:cutout entry — the walk finding its runs record on
        their way in, under the declaration whose setup could never
        have run — was recorded under the pre-#472 fingerprint, so
        under the new derivation it reads stale and the case is owed
        the re-run that proves the fix, rather than the old state
        standing."""
        old = self.PRE_472_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:cutout": self._entry(old["action:cutout"], "fail")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:cutout"], "stale")

    def test_the_flatanim_entry_recorded_before_the_864_scene_configuration_reads_stale(self):
        """The same designed read for the sixteenth move: the laptop's
        action:flatanim entry was recorded under the strip judge
        before anim-qa gained its scene configuration, so under the
        new derivation it reads stale and the case is owed one re-run
        under the judge as it now stands — the fourteenth move's
        rule, that a change to a judge's code re-proves the cases
        that judge reads, even when its defaults did not move."""
        old = self.PRE_864_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_the_flatanim_entry_recorded_before_the_1092_proportions_gate_reads_stale(self):
        """The same designed read for the eighteenth move: the laptop's
        action:flatanim entry was recorded under the strip judge
        before anim-qa gained its opt-in proportion-stability gate,
        so under the new derivation it reads stale and the case is
        owed one re-run under the judge as it now stands — the
        fourteenth move's rule, that a change to a judge's code
        re-proves the cases that judge reads, even when the judge
        never turns the new gate on."""
        old = self.PRE_1092_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_the_flatanim_entry_recorded_before_the_1134_provenance_gating_reads_stale(self):
        """The same designed read for the twentieth move: the laptop's
        action:flatanim entry was recorded under the strip judge
        before its proportion gate learned to compare a landmark
        line only across consistent provenance routes, so under
        the new derivation it reads stale and the case is owed
        one re-run under the judge as it now stands — the
        fourteenth move's rule, that a change to a judge's code
        re-proves the cases that judge reads, even when the
        judge never turns the new gate on."""
        old = self.PRE_1134_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_the_flatanim_entry_recorded_before_the_1147_warp_basis_fix_reads_stale(self):
        """The same designed read for the twenty-fourth move: the
        laptop's action:flatanim entry was recorded under the strip
        judge before its proportion gate's warp learned to keep a
        key's silhouette basis (and its landmark rows learned to
        publish that basis), so under the new derivation it reads
        stale and the case is owed one re-run under the judge as
        it now stands — the fourteenth move's rule, that a change
        to a judge's code re-proves the cases that judge reads,
        even when the judge never turns the new gate on."""
        old = self.PRE_1147_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_entries_recorded_before_the_1083_clip_audio_carry_read_stale(self):
        """The same designed read for the twenty-first move: entries the
        laptop recorded for the eleven reviewed action cases under
        their pre-#1083 fingerprints — verdicts the VL review gave
        when the clip probe in its identity closure reported only a
        format duration — read stale under the new derivation, so
        each case is owed one re-run and re-review under the review
        as it now stands, whose media path reads kept videos through
        the clip tools as they now stand."""
        old = self.PRE_1083_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_the_flatanim_entry_recorded_before_the_1137_figure_mask_reads_stale(self):
        """The same designed read for the twenty-third move: the
        laptop's action:flatanim entry was recorded under the strip
        judge before it learned to read the figure only and to
        refuse a verdict on scene-shaped frames, so under the new
        derivation it reads stale and the case is owed one re-run
        under the judge as it now stands — the fourteenth move's
        rule, that a change to a judge's code re-proves the cases
        that judge reads, even when the judge never turns the new
        gate on."""
        old = self.PRE_1137_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_the_flatanim_entry_recorded_before_the_1149_feature_classes_reads_stale(self):
        """The same designed read for the twenty-fifth move: the
        laptop's action:flatanim entry was recorded under the strip
        judge before its landmark reader learned to match feature
        colours as colour classes and hue windows, so under the new
        derivation it reads stale and the case is owed one re-run
        under the judge as it now stands — the fourteenth move's
        rule, that a change to a judge's code re-proves the cases
        that judge reads, even when the judge never supplies a
        feature."""
        old = self.PRE_1149_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_the_flatanim_entry_recorded_before_the_1105_feature_reader_reads_stale(self):
        """The same designed read for the nineteenth move: the laptop's
        action:flatanim entry was recorded under the strip judge
        before its landmark reader learned caller-supplied feature
        landmarks, so under the new derivation it reads stale and
        the case is owed one re-run under the judge as it now
        stands — the fourteenth move's rule, that a change to a
        judge's code re-proves the cases that judge reads, even
        when the judge never supplies a feature."""
        old = self.PRE_1105_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_entries_recorded_before_the_1055_brightness_measure_read_stale(self):
        """The same designed read for the seventeenth move: entries the
        laptop recorded for the fifteen baseline action cases under
        their pre-#1055 fingerprints — verdicts given before the
        picture measure learned the mean brightness — read stale under
        the new derivation, so each case is owed one re-run under the
        judge as it now stands, the re-run whose measurements carry
        brightness_mean."""
        old = self.PRE_1055_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_628_lock_declaration_read_stale(self):
        """The same designed read for the ninth move: entries the
        laptop recorded for the two area/art action cases under their
        pre-#628 fingerprints — runs composed under the style lock's
        subject demand — read stale under the new derivation, so each
        case is owed one re-run under the lock-free composition rather
        than the old state standing."""
        old = self.PRE_628_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_721_starter_facets_read_stale(self):
        """The same designed read for the eleventh move: entries the
        laptop recorded for the five body-family action cases under
        their pre-#721 fingerprints — runs through the facetless
        character type — read stale under the new derivation, so each
        case is owed one re-run under the faceted template rather
        than the old state standing."""
        old = self.PRE_721_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_752_surface_words_read_stale(self):
        """The same designed read for the twelfth move: entries the
        laptop recorded for the two area/art action cases under their
        pre-#752 fingerprints — including the flat Wang fails the fix
        answers — read stale under the new derivation, so each case
        is owed one re-run under the new ask rather than the old
        state standing."""
        old = self.PRE_752_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_724_shape_neutral_starter_read_stale(self):
        """The same designed read for the thirteenth move: entries the
        laptop recorded for the five body-family action cases under
        their pre-#724 fingerprints — runs through the character type
        whose portrait crop offered only head/bust and whose clips
        hard-required walk — read stale under the new derivation, so
        each case is owed one re-run under the shape-neutral template
        rather than the old state standing."""
        old = self.PRE_724_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_the_piece_entry_recorded_before_the_487_shape_reads_stale(self):
        """The same designed read for the piece case's move: the
        laptop's entry for it — the blank-field fails the single ask
        earned — was recorded under the pre-#487 fingerprint, so under
        the new derivation it reads stale and the case is owed the
        re-run that proves the spread shape, rather than the old fail
        standing as its state."""
        old = self.PRE_487_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            self.PIECE_ID: self._entry(old[self.PIECE_ID], "fail")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"][self.PIECE_ID], "stale")

    def test_entries_recorded_before_the_618_card_redraw_read_stale(self):
        """The same designed read for the sixth move: entries the
        laptop recorded for the three card-feeding action cases under
        their pre-#618 fingerprints read stale under the new
        derivation — the redrawn card is a changed definition, so each
        case is owed one re-run against it, rather than the old state
        standing."""
        old = self.PRE_618_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_the_sound_entry_recorded_before_the_610_fix_reads_stale(self):
        """The same designed read for the sound case's move: the laptop's
        action:sound entry — the ~8-second mostly-silent fail the graph's
        saved default produced — was recorded under the pre-#610
        fingerprint, so under the new derivation it reads stale and the
        case is owed the re-run that proves the fix, rather than the old
        fail standing as its state."""
        old = self.PRE_610_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:sound": self._entry(old["action:sound"], "fail")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:sound"], "stale")

    def test_the_frames_strip_entry_recorded_before_the_611_fix_reads_stale(self):
        """The same designed read for the frames strip's move: the
        laptop's workflow:frames-2d entry — the grayscale strip the
        colourless prompt earned (saturation 0.0106 against the 0.05
        floor) — was recorded under the pre-#611 fingerprint, so under
        the new derivation it reads stale and the case is owed the
        re-run that proves the coloured prompt, rather than the old
        fail standing as its state."""
        old = self.PRE_611_WORKFLOW_FINGERPRINTS
        self.assertNotEqual(self.by_id["workflow:frames-2d"].fingerprint,
                            old["workflow:frames-2d"])
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "workflow:frames-2d": self._entry(old["workflow:frames-2d"], "fail")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["workflow:frames-2d"], "stale")

    # -- the records home (issue #1239) --

    def _records_dir_copy(self, tmp):
        dst = Path(tmp) / "smoke_fingerprints"
        dst.mkdir()
        for path in sorted(FINGERPRINT_RECORDS_DIR.glob("*.json")):
            (dst / path.name).write_text(path.read_text())
        return dst

    def _synthetic_record(self, seq, pin, case, old, new):
        return {"seq": seq, "pin": pin, "issues": ["#9001"],
                "note": "a synthetic move for the records tests",
                "supersedes": {case: old}, "values": {case: new}}

    def test_the_records_fold_to_the_pins(self):
        """The derived attributes are the record set's fold: the
        baseline is every move's recorded values folded in landing
        order, each PRE_* view is its move's superseded values, and
        no kept old value equals the value its case carries now —
        an entry recorded under one reads stale exactly once,
        never fresh."""
        records = _load_fingerprint_records(FINGERPRINT_RECORDS_DIR)
        baseline, pins = _fold_fingerprint_records(records)
        self.assertEqual(baseline, self.BASELINE_ACTION_FINGERPRINTS)
        for rec in records:
            self.assertEqual(pins[rec["pin"]], getattr(self, rec["pin"]),
                             rec["pin"])
            if rec.get("values_unrecorded"):
                continue
            for case, old in rec["supersedes"].items():
                self.assertNotEqual(old, baseline[case],
                                    f"{rec['pin']} {case}")

    def test_two_concurrent_moves_merge_without_renumbering(self):
        """Issue #1239's acceptance: two branches each record a move
        against the same base — both take the next seq — touching
        different cases. The merged record set, the union of the two
        branches' files, folds to a baseline carrying both moves;
        each record is exactly what its branch wrote (neither
        renumbered the other's, nor its own); and the two moves
        commute, folding to the same baseline and pins in either
        order."""
        base = self.BASELINE_ACTION_FINGERPRINTS
        nxt = max(r["seq"] for r in
                  _load_fingerprint_records(FINGERPRINT_RECORDS_DIR)) + 1
        move_a = self._synthetic_record(
            nxt, "PRE_9001_ACTION_FINGERPRINTS", "action:tile",
            base["action:tile"], "aaaa0000aaaa0000")
        move_b = self._synthetic_record(
            nxt, "PRE_9002_ACTION_FINGERPRINTS", "action:body",
            base["action:body"], "bbbb0000bbbb0000")
        with tempfile.TemporaryDirectory() as tmp:
            merged = self._records_dir_copy(tmp)
            (merged / f"{nxt:03d}-9001.json").write_text(json.dumps(move_a, indent=2))
            (merged / f"{nxt:03d}-9002.json").write_text(json.dumps(move_b, indent=2))
            records = _load_fingerprint_records(merged)
            baseline, pins = _fold_fingerprint_records(records)
        self.assertEqual(baseline["action:tile"], "aaaa0000aaaa0000")
        self.assertEqual(baseline["action:body"], "bbbb0000bbbb0000")
        for case, fp in base.items():
            if case not in ("action:tile", "action:body"):
                self.assertEqual(baseline[case], fp, case)
        by_pin = {r["pin"]: r for r in records}
        for move in (move_a, move_b):
            got = {k: v for k, v in by_pin[move["pin"]].items() if k != "file"}
            self.assertEqual(got, move)
        swapped = [r for r in records
                   if r["pin"] not in ("PRE_9001_ACTION_FINGERPRINTS",
                                       "PRE_9002_ACTION_FINGERPRINTS")] + [
            by_pin["PRE_9002_ACTION_FINGERPRINTS"],
            by_pin["PRE_9001_ACTION_FINGERPRINTS"]]
        baseline2, pins2 = _fold_fingerprint_records(swapped)
        self.assertEqual(baseline2, baseline)
        self.assertEqual(pins2, pins)

    def test_a_record_against_the_wrong_base_is_refused(self):
        """A move recorded against a base that has moved — the
        same-case concurrency the records cannot merge for free —
        is refused in plain words naming the file and the case,
        rather than read as a pin."""
        stale = self._synthetic_record(
            35, "PRE_9003_ACTION_FINGERPRINTS", "action:tile",
            "cccc0000cccc0000", "dddd0000dddd0000")
        with tempfile.TemporaryDirectory() as tmp:
            records_dir = self._records_dir_copy(tmp)
            (records_dir / "035-9003.json").write_text(
                json.dumps(stale, indent=2))
            with self.assertRaises(ValueError) as caught:
                _fingerprint_pins(records_dir)
        self.assertIn("035-9003.json", str(caught.exception))
        self.assertIn("action:tile", str(caught.exception))

    def test_a_malformed_record_is_refused(self):
        """A record whose values do not cover exactly the cases it
        supersedes is refused in plain words naming the file."""
        bad = {"seq": 35, "pin": "PRE_9004_ACTION_FINGERPRINTS",
               "issues": ["#9004"], "note": "broken on purpose",
               "supersedes": {"action:tile": "aaaa0000aaaa0000"},
               "values": {}}
        with tempfile.TemporaryDirectory() as tmp:
            records_dir = self._records_dir_copy(tmp)
            (records_dir / "035-9004.json").write_text(
                json.dumps(bad, indent=2))
            with self.assertRaises(ValueError) as caught:
                _fingerprint_pins(records_dir)
        self.assertIn("035-9004.json", str(caught.exception))

    def test_the_piece_case_declares_its_spread(self):
        """The #487 shape, pinned at derivation: four variants in one
        pass with the best picked, and a fingerprint that is not the
        pre-#487 one (so the laptop's old entries read stale, above).
        The action's own case keeps its single ask and no pick."""
        piece = self.by_id[self.PIECE_ID]
        self.assertEqual(piece.run["args"], {"count": 4})
        self.assertEqual(piece.run["pick"], "best")
        self.assertNotEqual(piece.fingerprint,
                            self.PRE_487_ACTION_FINGERPRINTS[self.PIECE_ID])
        own = self.by_id["action:generate"]
        self.assertEqual(own.run["args"], {"count": 1})
        self.assertIsNone(own.run["pick"])

    def test_an_unknown_pick_is_refused(self):
        """A pick word the runner does not know would be declared and
        silently never happen; derivation refuses it in plain words,
        naming the case and the one pick there is."""
        from unittest import mock
        decls = {"workflows": {}, "actions": [
            {"action": "generate", "type": "item", "step": "art"},
            {"action": "generate", "type": "customization", "step": "piece",
             "pick": "first"},
        ]}
        with mock.patch.object(cases_mod, "declarations", return_value=decls):
            with self.assertRaises(ValueError) as caught:
                cases_mod.derive_cases()
        self.assertIn(self.PIECE_ID, str(caught.exception))
        self.assertIn("best", str(caught.exception))

    def test_a_pick_on_a_non_picture_judge_is_refused(self):
        """A pick belongs on a spread of pictures; on a case another
        judge reads (body's judge reads a mesh) there is nothing to
        pick from, so derivation refuses the declaration rather than
        letting it sit there doing nothing."""
        from unittest import mock
        decls = {"workflows": {}, "actions": [
            {"action": "body", "type": "character", "step": "body",
             "pick": "best"},
        ]}
        with mock.patch.object(cases_mod, "declarations", return_value=decls):
            with self.assertRaises(ValueError) as caught:
                cases_mod.derive_cases()
        self.assertIn("action:body", str(caught.exception))
        self.assertIn("mesh", str(caught.exception))

    def test_territory_rows_carry_notes_and_flags(self):
        notes_doc = {"schema": "dd.smoke-notes/1", "cases": {self.PIECE_ID: [
            {"id": "n1", "at": "2026-12-07T01:00:00-06:00", "by": None,
             "text": "the nose sits too low", "flagged": True, "run": None}]}}
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}}, notes_doc)
        row = next(r for r in cov["territory"] if r["id"] == self.PIECE_ID)
        self.assertEqual(row["flagged"], 1)
        self.assertEqual(len(row["notes"]), 1)
        self.assertEqual(cov["flagged"], 1)
        text = coverage_mod.render_text(cov)
        self.assertIn("Territory cases", text)
        self.assertIn(self.PIECE_ID, text)

    def test_two_declarations_with_one_id_are_refused(self):
        """Two territory declarations for the same action, type and step
        would derive one id twice — the ledger would hold one entry for
        two cases. Derivation refuses, naming the shared id."""
        from unittest import mock
        decls = {"workflows": {}, "actions": [
            {"action": "generate", "type": "item", "step": "art"},
            {"action": "generate", "type": "customization", "step": "piece"},
            {"action": "generate", "type": "customization", "step": "piece"},
        ]}
        with mock.patch.object(cases_mod, "declarations", return_value=decls):
            with self.assertRaises(ValueError) as caught:
                cases_mod.derive_cases()
        self.assertIn(self.PIECE_ID, str(caught.exception))

    def test_a_setup_on_another_step_is_refused(self):
        """A setup naming a step other than the case's own can never
        run: setups run after the walk to the case's own step, and the
        walk finishes every earlier step, so the setup's job would be
        refused by the step lock — the self-conflict #464 fixed in i2v
        and #472 in cutout. Derivation refuses the declaration, naming
        the case and both steps, instead of the case failing 200+
        seconds into a live run. The declaration below is cutout's old
        shape, restored for the refusal."""
        from unittest import mock
        decls = {"workflows": {}, "actions": [
            {"action": "cutout", "type": "character", "step": "animation",
             "args": {"parts": "back arm, torso, head, front arm"},
             "setup": [{"run": "generate", "step": "body",
                        "args": {"count": 1}, "approve": "front"}]},
        ]}
        with mock.patch.object(cases_mod, "declarations", return_value=decls):
            with self.assertRaises(ValueError) as caught:
                cases_mod.derive_cases()
        self.assertIn("action:cutout", str(caught.exception))
        self.assertIn("body", str(caught.exception))
        self.assertIn("animation", str(caught.exception))


class ProofDivisionTests(unittest.TestCase):
    """Issue #1069: every case carries a derived division of proof —
    which axes its deterministic judge certifies, which rest on the VL
    review, and which rest on nothing — so a standing pass is never
    read as certifying more than its judges measured. The division is
    derived from the judge assignment and the judge's declared
    certified axes, never hand-written per case."""

    def test_every_known_judge_declares_what_it_certifies(self):
        for judge in judgeid.known_judges():
            with self.subTest(judge=judge):
                self.assertTrue(judgeid.certifies(judge))

    def test_an_unknown_judges_division_is_refused_not_guessed(self):
        case = cases_mod.Case(id="action:nope", kind="action", label="nope",
                              workflows=[], models=[], judge="nope")
        with self.assertRaises(ValueError):
            cases_mod.proof_division(case)

    def test_every_case_carries_a_division(self):
        for case in cases_mod.derive_cases():
            with self.subTest(case=case.id):
                division = cases_mod.proof_division(case)
                self.assertEqual(set(division), {"machine", "review", "unproven"})
                self.assertTrue(division["machine"])

    def test_a_sanity_only_judge_never_claims_a_content_axis(self):
        # judge_picture and its wang alias are output-only sanity: the
        # content axes the scenario names must sit on the review side,
        # never the machine side — a division claiming one fails here
        # by the case's name.
        content = cases_mod._CONTENT_AXES + [cases_mod._REFERENCE_AXIS]
        for case in cases_mod.derive_cases():
            if case.judge not in ("picture", "wang"):
                continue
            with self.subTest(case=case.id):
                division = cases_mod.proof_division(case)
                for axis in content:
                    self.assertNotIn(axis, division["machine"])
                for axis in cases_mod._CONTENT_AXES:
                    self.assertIn(axis, division["review"])

    def test_the_colour_axis_follows_the_cases_own_colour_flag(self):
        # The runner runs the picture family with the case's colour
        # flag: a case that declares no colour is not certified as
        # carrying colour, and one that declares colour is.
        for case in cases_mod.derive_cases():
            if case.judge not in ("picture", "wang", "guide"):
                continue
            with self.subTest(case=case.id):
                machine = cases_mod.proof_division(case)["machine"]
                if case.color:
                    self.assertIn(judgeid.COLOUR_AXIS, machine)
                else:
                    self.assertNotIn(judgeid.COLOUR_AXIS, machine)

    def test_the_reference_axis_follows_the_feed(self):
        cases = cases_mod.derive_cases()
        fed = cases_mod.case_by_id(cases, "workflow:klein-base-4b")
        self.assertIn(cases_mod._REFERENCE_AXIS,
                      cases_mod.proof_division(fed)["review"])
        for text_only in ("workflow:sd3", "workflow:qwen-int8"):
            with self.subTest(case=text_only):
                division = cases_mod.proof_division(
                    cases_mod.case_by_id(cases, text_only))
                self.assertNotIn(cases_mod._REFERENCE_AXIS, division["review"])
                self.assertNotIn(cases_mod._REFERENCE_AXIS, division["unproven"])

    def test_the_never_reviewable_cases_rest_on_nothing(self):
        # workflow:qwen3-vl-int8 (judge "review") has no VL review
        # layer behind it: its division states plainly that the
        # content axes rest on nothing. (If a later change makes a
        # judge reviewable, its cases' axes move to the review side
        # by derivation, and this pin is re-read then — it records
        # the state as it stands. action:flatanim stood here beside
        # it until issue #1074 made "downsheet" reviewable; the test
        # below carries its division now.)
        cases = cases_mod.derive_cases()
        for case_id in ("workflow:qwen3-vl-int8",):
            with self.subTest(case=case_id):
                case = cases_mod.case_by_id(cases, case_id)
                self.assertNotIn(case.judge, review_mod.REVIEWABLE_JUDGES)
                division = cases_mod.proof_division(case)
                self.assertEqual(division["review"], [])
                for axis in cases_mod._CONTENT_AXES:
                    self.assertIn(axis, division["unproven"])

    def test_the_packed_sheet_cases_rest_their_content_on_the_review(self):
        # Issue #1074: the packed-sheet judges ("sheet" for the sheet
        # action, "downsheet" for flatanim's strip) stand in the
        # reviewable set — their checkers prove the packing and their
        # declarations name the drawing itself as unproven by them —
        # so their cases' content axes rest on the review side of the
        # division, not on nothing, where flatanim's rested until
        # this change.
        cases = cases_mod.derive_cases()
        for case_id in ("action:sheet", "action:flatanim"):
            with self.subTest(case=case_id):
                case = cases_mod.case_by_id(cases, case_id)
                self.assertIn(case.judge, review_mod.REVIEWABLE_JUDGES)
                division = cases_mod.proof_division(case)
                for axis in cases_mod._CONTENT_AXES:
                    self.assertIn(axis, division["review"])
                    self.assertNotIn(axis, division["unproven"])

    def test_the_img_op_and_data_judges_claim_no_content_axes(self):
        for case in cases_mod.derive_cases():
            if case.judge in cases_mod._CONTENT_JUDGES:
                continue
            with self.subTest(case=case.id):
                division = cases_mod.proof_division(case)
                for axis in cases_mod._CONTENT_AXES:
                    self.assertNotIn(axis, division["review"])
                    self.assertNotIn(axis, division["unproven"])

    def test_coverage_rows_carry_the_division_beside_the_purpose(self):
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}})
        for section in ("workflows", "actions", "territory", "ops", "commands"):
            for row in cov[section]:
                with self.subTest(section=section, row=row["id"]):
                    self.assertIn("proof", row)
                    if row["case"] is not None:
                        self.assertTrue(row["proof"]["machine"])


class CaselessWaveTests(unittest.TestCase):
    """Issue #391: the coverage audit's gaps 2 and 4. Every catalog action
    now carries its own case — the fourteen that had none (animate,
    overlay, rig, keyframes, sheet, mesh, edit, guide-redraw, tune,
    review, reference, export, ingest, and preview-run as a declared
    disposition) — and the body pipelines of the other four body types,
    the building's linked views and the story-scene's panels carry
    territory cases. The derivations are pinned here; the runs are in
    RunnerFakeTests."""

    WAVE_IDS = (
        "action:animate", "action:keyframes", "action:sheet", "action:rig",
        "action:rig@character/animation",
        "action:overlay", "action:mesh", "action:edit", "action:guide-redraw",
        "action:tune", "action:review", "action:reference", "action:ingest",
        "action:export", "action:preview-run",
        "action:body@npc/body", "action:body@enemy/model",
        "action:body@sub-boss/model", "action:body@boss/model",
        "action:smooth@npc/body", "action:smooth@enemy/model",
        "action:smooth@sub-boss/model", "action:smooth@boss/model",
        "action:generate@building/views", "action:generate@story-scene/panels",
    )

    @classmethod
    def setUpClass(cls):
        cls.cases = cases_mod.derive_cases()
        cls.by_id = {c.id: c for c in cls.cases}

    def test_every_action_has_its_own_case(self):
        from depthdriver.core import catalog

        for aid in catalog.actions():
            self.assertIn(f"action:{aid}", self.by_id, aid)

    def test_the_wave_cases_exist(self):
        for cid in self.WAVE_IDS:
            self.assertIn(cid, self.by_id, cid)

    def test_no_action_reads_uncovered_or_workflow_only(self):
        """With an empty ledger every action reads never-run (it has a
        case now) or skipped (preview-run's declared disposition) —
        the two states the audit's gap 2 table existed to name are
        gone from the report's vocabulary for actions."""
        cov = coverage_mod.coverage({})
        for row in cov["actions"]:
            self.assertIn(row["state"], ("never", "skipped"), row)
        states = {r["id"]: r["state"] for r in cov["actions"]}
        self.assertEqual(states["preview-run"], "skipped")

    def test_report_actions_carry_report_judges(self):
        """The actions whose results are reports, not pictures, carry
        the judges that read their reports — the mesh checker's
        numbers, the probe's report, the tune loop's and the checklist
        check's own verdicts, the stored description, the export file.
        Edit's kept product is its refined model; guide-redraw is
        judged against its guide, like its workflow case."""
        judges = {"mesh": "mesh-check", "rig": "report", "tune": "tune",
                  "review": "reviewed", "reference": "describe", "export": "export",
                  "edit": "mesh", "guide-redraw": "guide"}
        for action, judge in judges.items():
            self.assertEqual(self.by_id[f"action:{action}"].judge, judge, action)

    def test_animation_family_waives_the_colour_floor(self):
        """The animate family's outputs are the block mannequin's clay
        frames, palette-snapped — near-grayscale honestly (measured:
        the real sheet's mean saturation is 0.003) — so their cases
        declare the waiver the picture judge reads."""
        for action in ("animate", "keyframes", "sheet"):
            self.assertFalse(self.by_id[f"action:{action}"].color, action)
        self.assertTrue(self.by_id["action:generate"].color)

    def test_guide_redraw_waives_the_colour_floor(self):
        """A guide redraw's correct output is a silhouette-style drawing —
        near-grayscale by nature (measured: the passing run's mean
        saturation was 0.006, under the 0.05 floor) — so both guide-redraw
        cases declare the same waiver the animation family declares,
        while the frames strip, a coloured drawing, keeps the floor."""
        self.assertFalse(self.by_id["workflow:guide-redraw"].color)
        self.assertFalse(self.by_id["action:guide-redraw"].color)
        self.assertTrue(self.by_id["workflow:frames-2d"].color)

    def test_preview_run_is_a_declared_disposition(self):
        case = self.by_id["action:preview-run"]
        self.assertTrue(case.skip)
        self.assertIn("deferred", case.skip)
        self.assertEqual(coverage_mod.case_state(case, {}), "skipped")

    def test_reference_case_declares_its_fixture(self):
        case = self.by_id["action:reference"]
        self.assertEqual(case.run["reference"], "silhouette")
        self.assertTrue(case.run["offer"])

    def test_territory_cases_mirror_the_character_gates(self):
        """The body territories declare the character body case's own
        gates — what differs under test is the type's recipe and step
        wiring, not the ranges the build is held to."""
        own = self.by_id["action:body"]
        for cid in ("action:body@npc/body", "action:body@enemy/model",
                    "action:body@sub-boss/model", "action:body@boss/model"):
            case = self.by_id[cid]
            self.assertEqual(case.run["data"], own.run["data"], cid)
            self.assertEqual(case.run["setup"], own.run["setup"], cid)
            self.assertIn(case.run["type"], cid)
        smooth = self.by_id["action:smooth"]
        for cid in ("action:smooth@npc/body", "action:smooth@enemy/model",
                    "action:smooth@sub-boss/model", "action:smooth@boss/model"):
            self.assertEqual(self.by_id[cid].run["data"], smooth.run["data"], cid)

    def test_building_views_case_links_its_views(self):
        case = self.by_id["action:generate@building/views"]
        views = {v["id"]: v for v in case.run["data"]["views"]}
        self.assertEqual(views["hall"]["based_on"], "outside")
        self.assertEqual(case.run["setup"][0]["args"]["view"], "outside")
        self.assertEqual(case.run["args"]["view"], "hall")

    def test_panels_case_declares_a_slot_panel(self):
        case = self.by_id["action:generate@story-scene/panels"]
        panels = {p["id"]: p for p in case.run["data"]["panels"]}
        self.assertEqual(panels["threshold"]["player"], "slot")
        self.assertEqual(case.run["args"]["panel"], "threshold")
        self.assertEqual(case.run["setup"][0]["args"]["panel"], "arrival")

    def test_rig_pipeline_case_sits_on_the_animation_step(self):
        """The rig step joins the pipeline as a territory case: the
        character's animation step, judged on the action's report — the
        same judge as the action's own case on the item's art step."""
        case = self.by_id["action:rig@character/animation"]
        self.assertEqual(case.judge, "report")
        self.assertEqual(case.run["type"], "character")
        self.assertEqual(case.run["step"], "animation")
        self.assertEqual(self.by_id["action:rig"].run["type"], "item")

    def test_report_judges(self):
        """The new verdicts, at the unit level: each reads its handler's
        report the way judge_check reads the proportion result."""
        # One piece holds every vertex the triangles use, so an
        # honest one-piece report's share is the whole (the fixture
        # here once paired one piece with a 0.97 share — a report the
        # piece analysis cannot produce, unexercised while the judge
        # recorded the numbers without reading them).
        got = verdicts.judge_mesh_check({"ok": True, "verts": 1200, "share": 1.0, "pieces": 1})
        self.assertEqual(got["verdict"], "pass")
        self.assertEqual(got["measurements"], {"verts": 1200, "share": 1.0, "pieces": 1})
        # The mesh check must answer in its numbers (issue #1072): the
        # old judge passed every completed report, so an ok carrying no
        # numbers, or numbers that contradict the check they rode in
        # on, passed the case. A model in two pieces whose largest
        # holds most of it still passes — that bar is the checker's
        # own minimum share, not the judge's.
        got = verdicts.judge_mesh_check({"ok": True, "verts": 1200, "share": 0.97, "pieces": 2})
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(verdicts.judge_mesh_check({"ok": True})["verdict"], "fail")
        got = verdicts.judge_mesh_check({"ok": True, "verts": 1200, "share": 1.0, "pieces": 0})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("no triangles" in p for p in got["problems"]), got["problems"])
        got = verdicts.judge_mesh_check({"ok": True, "verts": 1200, "share": 0.4, "pieces": 1})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("one piece holds them all" in p for p in got["problems"]),
                        got["problems"])
        got = verdicts.judge_report({"status": "blocked", "mia": False, "skin": False,
                                     "bones": False, "reason": "not set in the host file",
                                     "build": {"status": "no body"}})
        self.assertEqual(got["verdict"], "pass")
        self.assertEqual(got["measurements"]["status"], "blocked")
        # The rig report's build leg rides along: a run that built records the
        # build's own measurements — the weights method it used, the vertices
        # left uncovered, the motion proof — and a run with nothing to rig
        # records the state it reported instead.
        got = verdicts.judge_report({
            "status": "blocked", "mia": False, "skin": False, "bones": False,
            "build": {"status": "pass", "weights": "proximity",
                      "coverage": {"verts": 90, "unweighted": 0},
                      "motion": {"max": 0.3, "mean": 0.1, "moved_fraction": 1.0},
                      "blend": "smoke-rig.blend"}})
        self.assertEqual(got["verdict"], "pass")
        self.assertEqual(got["measurements"]["build"], "pass")
        self.assertEqual(got["measurements"]["weights"], "proximity")
        self.assertEqual(got["measurements"]["unweighted"], 0)
        self.assertEqual(got["measurements"]["motion_max"], 0.3)
        got = verdicts.judge_report({"status": "ready", "mia": True, "skin": True,
                                     "bones": True, "build": {"status": "no body"}})
        self.assertEqual(got["measurements"]["build"], "no body")
        self.assertNotIn("weights", got["measurements"])
        # The report must answer, and answer consistently (issue
        # #1073): the old judge passed every completed report — a bare
        # stub with neither leg, a probe whose status contradicts its
        # own facts, and a claimed build the bridge would have refused
        # all fail now.
        self.assertEqual(verdicts.judge_report({"ok": True, "summary": "not-run"})["verdict"],
                         "fail")
        got = verdicts.judge_report({"status": "ready", "mia": False, "skin": False,
                                     "bones": False, "build": {"status": "no body"}})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("its own facts" in p for p in got["problems"]), got["problems"])
        got = verdicts.judge_report({
            "status": "blocked", "mia": False, "skin": False, "bones": False,
            "build": {"status": "pass", "weights": "proximity",
                      "coverage": {"verts": 90, "unweighted": 12},
                      "motion": {"max": 0.3}, "blend": "smoke-rig.blend"}})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("unweighted" in p for p in got["problems"]), got["problems"])
        got = verdicts.judge_tune({"status": "pass", "turns": 0})
        self.assertEqual(got["verdict"], "pass")
        self.assertEqual(got["measurements"]["turns"], 0)
        # The tune report must agree with its ok (issue #1072): the
        # handler's ok is true only when the loop ended in a pass, so
        # a report naming any other ending — or none — contradicts
        # the gate it rode in on, and the old judge passed it anyway.
        got = verdicts.judge_tune({"status": "limit", "turns": 2})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("'limit'" in p for p in got["problems"]), got["problems"])
        self.assertEqual(verdicts.judge_tune({"turns": 0})["verdict"], "fail")
        got = verdicts.judge_reviewed({"verdict": "pass", "failed": []})
        self.assertEqual(got["verdict"], "pass")
        # The review's report must agree with its ok the same way: a
        # verdict of fail, or a pass with failures standing against
        # it, is not the review the ok claims (issue #1072).
        got = verdicts.judge_reviewed({"verdict": "fail", "failed": ["outline"]})
        self.assertEqual(got["verdict"], "fail", got)
        got = verdicts.judge_reviewed({"verdict": "pass", "failed": ["outline"]})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("standing against it" in p for p in got["problems"]),
                        got["problems"])
        got = verdicts.judge_describe({"description": "A standing figure on magenta.",
                                       "base": ["full body"], "traits": []})
        self.assertEqual(got["verdict"], "pass")
        self.assertEqual(verdicts.judge_describe({"description": "  "})["verdict"], "fail")

    def test_export_judge_reads_the_written_document(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "export.json"
            self.assertEqual(verdicts.judge_export(path)["verdict"], "fail")
            path.write_text(json.dumps({"id": "smoke-export", "areas": ["details", "art"]}),
                            encoding="utf-8")
            got = verdicts.judge_export(path)
            self.assertEqual(got["verdict"], "pass")
            self.assertEqual(got["measurements"]["areas"], 2)
            # An export of no areas wrote none of the subject's work
            # (issue #1072): under its subject's name it still fails.
            path.write_text(json.dumps({"id": "smoke-export", "areas": []}),
                            encoding="utf-8")
            got = verdicts.judge_export(path)
            self.assertEqual(got["verdict"], "fail", got)
            self.assertTrue(any("areas list is empty" in p for p in got["problems"]),
                            got["problems"])
            path.write_text(json.dumps({"areas": []}), encoding="utf-8")
            self.assertEqual(verdicts.judge_export(path)["verdict"], "fail")


class FingerprintPrincipleTests(unittest.TestCase):
    """The staleness principle, pinned component by component (issue #344):
    a case goes stale exactly when what it tests changed. PR #340 pinned
    the one instance that bit — the declaration's `skip`, scheduling state
    hashed as if it were test content. This class audits every component
    that feeds a fingerprint — the workflow file's bytes, the catalog
    row's hashed subset, the case declaration, the derived run dict — and
    pins, per component, the changes that MUST stale the case (they change
    what a run does or what it is judged against) and the changes that
    MUST NOT (administrative edits: display wording, measurements,
    estimates, notes, file layout). Two components the audit found missing
    rather than wrong — the fixture material a case feeds, and the action
    row / fed workflow bytes on the action path — were filed as issues
    #346 and #347 and landed with the recipe/type currency of issue #386
    in PR #389. A third missing component — the judge itself — was found
    by gap audit 2 (issues #458/#459/#460): a case judged by a different
    judge is a different test, and the fingerprint had never carried it.
    A fourth — the judge's identity, not only its name — was found by
    the post-#688 re-run wave (issue #717): the fingerprint carried
    which judge, never which version of it, so a measure fix left the
    old judge's verdicts standing. A fifth — the scenario the VL
    review judges against — was found by the value audit (issue
    #935, F-046): the words stood under a header declaring them
    deliberately unfingerprinted, so rewording one changed the
    judging without staling any run. The missing components' pins
    are the last tests in this class."""

    def setUp(self):
        from depthdriver.core import catalog
        self.catalog = catalog
        self.row = next(w for w in catalog.workflows() if w["id"] == "klein-base-4b")
        self.base = cases_mod._workflow_case(self.row, {})

    def _row_with(self, **changes):
        row = copy.deepcopy(self.row)
        row.update(changes)
        return row

    def _entry(self, case, verdict="pass"):
        return {"at": "2026-12-07T00:00:00-06:00", "machine": "testbox", "profile": "rtx3080-16gb",
                "verdict": verdict, "seconds": 12.5, "vram_mib": 8000,
                "fingerprint": case.fingerprint, "measurements": {}, "problems": [], "notProven": [],
                "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                            "size": [512, 512], "workflow": "klein-base-4b",
                            "models": [], "settings": {}}}

    def test_workflow_row_fields_that_change_the_run_stale_the_case(self):
        """The hashed row subset is the parts that change what a run does
        or loads: the kind (a different driver and judge), the file (a
        different graph), the inputs (different fixtures fed), the native
        size (a different run size), and the weight files (different
        models loaded). Each one, changed alone, moves the fingerprint."""
        models = {**self.row["models"], "files": ["a-different-checkpoint.safetensors"]}
        for changes in ({"kind": "still"}, {"file": "still/another-graph.json"},
                        {"inputs": ["DD:prompt"]}, {"native_px": 777}, {"models": models}):
            case = cases_mod._workflow_case(self._row_with(**changes), {})
            self.assertNotEqual(case.fingerprint, self.base.fingerprint, changes)

    def test_workflow_row_display_and_bookkeeping_fields_do_not_stale(self):
        """The rest of the row is presentation and bookkeeping: the label,
        the milestone port, the family grouping, the GPU need, the VRAM
        figures a measurement recorded (PR #241's edits were exactly
        these, and its passes stayed fresh), a free-text note, a heavy
        flag. None of it reaches a run, so none of it moves the
        fingerprint — including the models dict's `plain`, the display
        name the studio and the build list show for the setup's weights:
        it was hashed as part of the whole dict until issue #344, so
        rewording it staled the case it merely labelled."""
        for changes in ({"label": "A totally different label"}, {"needs": "cpu"},
                        {"port": "M9"}, {"family": "another-family"}, {"vram_mib": 1},
                        {"vram_est_mib": 12345}, {"note": "a brand new note"}, {"heavy": True}):
            case = cases_mod._workflow_case(self._row_with(**changes), {})
            self.assertEqual(case.fingerprint, self.base.fingerprint, changes)
        plain = {**self.row["models"], "plain": "The same weights, renamed for display"}
        renamed = cases_mod._workflow_case(self._row_with(models=plain), {})
        self.assertEqual(renamed.fingerprint, self.base.fingerprint)
        doc = {"cases": {self.base.id: self._entry(self.base)}}
        self.assertEqual(coverage_mod.case_state(renamed, doc), "pass")

    def test_workflow_decl_size_stales_but_declaration_layout_does_not(self):
        """A declared size override changes the run, so it stales the
        case (the #340 test pins the skip the same way from the other
        side). Layout does not: the same declaration or row written with
        its keys in another order — a reformatted smoke.yaml, a regrouped
        catalog file — is the same case."""
        resized = cases_mod._workflow_case(self.row, {"size": [256, 256]})
        self.assertNotEqual(resized.fingerprint, self.base.fingerprint)
        reordered_row = {k: self.row[k] for k in reversed(list(self.row.keys()))}
        self.assertEqual(cases_mod._workflow_case(reordered_row, {}).fingerprint,
                         self.base.fingerprint)
        sized = cases_mod._workflow_case(self.row, {"size": [512, 512], "skip": "a reason"})
        reordered_decl = cases_mod._workflow_case(self.row, {"skip": "a reason", "size": [512, 512]})
        self.assertEqual(reordered_decl.fingerprint, sized.fingerprint)
        self.assertNotEqual(sized.fingerprint, self.base.fingerprint)

    def test_the_ask_and_the_scenario_are_both_fingerprinted(self):
        """The prompt is run material — the model works from it, so a new
        ask re-proves the case. The scenario is review material — the
        words the VL review judges a kept result against — and since
        issue #935 it is fingerprinted too: the review renders its
        verdict against those words, so rewording one stales every run
        whose review was rendered against the old words, instead of
        changing the judging invisibly under identical-looking state.
        (This test pinned the opposite until #935; the exclusion it
        recorded is reversed, here and in the header over the tables.)"""
        from unittest import mock
        prompt, negative = cases_mod._KIND_ASK["multi-ref-still"]
        with mock.patch.dict(cases_mod._KIND_ASK,
                             {"multi-ref-still": ("An entirely different ask.", negative)}):
            self.assertNotEqual(cases_mod._workflow_case(self.row, {}).fingerprint,
                                self.base.fingerprint)
        with mock.patch.dict(cases_mod._KIND_SCENARIO,
                             {"multi-ref-still": "Entirely reworded review words."}):
            self.assertNotEqual(cases_mod._workflow_case(self.row, {}).fingerprint,
                                self.base.fingerprint)

    def test_a_scenario_reword_stales_nothing_the_review_never_reads(self):
        """The scenario component belongs only to the cases the VL review
        reads. The review case itself is never reviewed — the review is
        its judge — so its words ride outside its fingerprint, and
        rewording them leaves the case exactly as fresh as it was; the
        op and command cases, which the review never reads either,
        carry no scenario component at all (issue #935)."""
        from unittest import mock
        row = next(w for w in self.catalog.workflows() if w["id"] == "qwen3-vl-int8")
        base = cases_mod._workflow_case(row, {})
        self.assertNotIn("scenario", base.parts)
        with mock.patch.dict(cases_mod._WORKFLOW_SCENARIO,
                             {"qwen3-vl-int8": "Entirely reworded review words."}):
            reworded = cases_mod._workflow_case(row, {})
        self.assertNotEqual(reworded.scenario, base.scenario)
        self.assertEqual(reworded.fingerprint, base.fingerprint)

    def test_a_territory_scenario_reword_stales_its_case(self):
        """A territory case is judged against its territory's own
        scenario (issue #1076), and that text rides the territory
        case's fingerprint on the same rule (issue #935): rewording
        the territory's words stales the territory case, whose
        standing reviews were rendered against them."""
        from unittest import mock
        case_id = "action:generate@biome/art"
        before = {c.id: c for c in cases_mod.derive_cases()}[case_id]
        self.assertIn("scenario", before.parts)
        with mock.patch.dict(cases_mod._TERRITORY_SCENARIO,
                             {case_id: "Entirely reworded territory words."}):
            after = {c.id: c for c in cases_mod.derive_cases()}[case_id]
        self.assertNotEqual(after.fingerprint, before.fingerprint)

    def test_fixture_constants_the_judges_hold_are_fingerprinted(self):
        """Where a judge's expectation is derived from a fixture, the
        expectation rides in the run dict, so retuning the fixture
        re-proves the case: the card's region colours for the repaint
        cases, the noise level for the denoise case. (The drawings
        themselves are hashed too, since issue #346 — the last tests in
        this class pin that half.)"""
        from unittest import mock
        repaint_row = next(w for w in self.catalog.workflows() if w["id"] == "sdxl-edit")
        repaint = cases_mod._workflow_case(repaint_row, {})
        colours = {**fixtures.CARD_REGION_COLOURS, "circle": "green"}
        with mock.patch.object(fixtures, "CARD_REGION_COLOURS", colours):
            self.assertNotEqual(cases_mod._workflow_case(repaint_row, {}).fingerprint,
                                repaint.fingerprint)
        denoise_row = next(w for w in self.catalog.workflows() if w["id"] == "scunet-denoise")
        denoise = cases_mod._workflow_case(denoise_row, {})
        with mock.patch.object(fixtures, "NOISE_SIGMA", fixtures.NOISE_SIGMA + 1.0):
            self.assertNotEqual(cases_mod._workflow_case(denoise_row, {}).fingerprint,
                                denoise.fingerprint)

    def test_workflow_file_bytes_are_fingerprinted(self):
        """The graph itself is the largest part of what a workflow case
        tests: rewriting the saved file with the same bytes (a touch, a
        re-save) keeps the fingerprint, and changing one byte moves it.
        A path with no file hashes as the plain word `missing`."""
        import shutil
        from unittest import mock

        from depthdriver import shared
        self.assertEqual(cases_mod._file_hash(Path("/nonexistent/nothing.json")), "missing")
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "workflows"
            shutil.copytree(shared("workflows"), tree)
            real = cases_mod.shared
            patched = lambda name: tree if name == "workflows" else real(name)
            with mock.patch.object(cases_mod, "shared", patched):
                before = cases_mod._workflow_case(self.row, {})
                target = tree / self.row["file"]
                target.write_bytes(target.read_bytes())
                self.assertEqual(cases_mod._workflow_case(self.row, {}).fingerprint,
                                 before.fingerprint)
                target.write_bytes(target.read_bytes() + b" ")
                self.assertNotEqual(cases_mod._workflow_case(self.row, {}).fingerprint,
                                    before.fingerprint)

    def _action_decl(self, action):
        return next(d for d in cases_mod.declarations()["actions"] if d["action"] == action)

    def test_action_decl_fields_stale_the_case(self):
        """Every field an action declaration carries feeds its run — the
        studio type and step it runs on, the job args, the step data set
        first, the setup jobs, the fixture inputs, the model steer, the
        offer that lends the action to a step, the palette a snap holds
        to — so changing any one of them, on the declarations that carry
        it, moves the fingerprint."""
        tile = self._action_decl("tile")
        base = cases_mod._action_case(copy.deepcopy(tile))
        for changes in ({"type": "item"}, {"step": "other-step"}, {"args": {"kind": "wall"}},
                        {"data": {"tiles": []}}):
            decl = copy.deepcopy(tile)
            decl.update(changes)
            self.assertNotEqual(cases_mod._action_case(decl).fingerprint, base.fingerprint, changes)
        wang = self._action_decl("wang")
        wang_base = cases_mod._action_case(copy.deepcopy(wang))
        decl = copy.deepcopy(wang)
        decl["setup"] = list(decl["setup"]) + [dict(decl["setup"][0])]
        self.assertNotEqual(cases_mod._action_case(decl).fingerprint, wang_base.fingerprint)
        variant = self._action_decl("variant")
        variant_base = cases_mod._action_case(copy.deepcopy(variant))
        for changes in ({"offer": False}, {"model": "sd15-edit"}, {"inputs": {"image": "card512"}},
                        {"args": {"text": "Change the red square to a blue square."}}):
            decl = copy.deepcopy(variant)
            decl.update(changes)
            self.assertNotEqual(cases_mod._action_case(decl).fingerprint,
                                variant_base.fingerprint, changes)
        snap = self._action_decl("palette-snap")
        snap_base = cases_mod._action_case(copy.deepcopy(snap))
        decl = copy.deepcopy(snap)
        decl["palette"] = [[1, 2, 3]] + list(decl["palette"][1:])
        self.assertNotEqual(cases_mod._action_case(decl).fingerprint, snap_base.fingerprint)

    def test_action_decl_layout_does_not_stale_the_case(self):
        """The same declaration with its keys in another order — a
        reformatted smoke.yaml — is the same case."""
        tile = self._action_decl("tile")
        base = cases_mod._action_case(copy.deepcopy(tile))
        reordered = {k: tile[k] for k in reversed(list(tile.keys()))}
        self.assertEqual(cases_mod._action_case(reordered).fingerprint, base.fingerprint)

    def test_action_family_is_a_set_not_a_list(self):
        """An action case covers its workflow family as a set: a new
        workflow joining the family changes what the case may run, so it
        stales the case — but the order the family sits in the catalog
        file is layout, and reordering it stales nothing (the models
        beside the family were always a sorted set; the workflow ids
        were hashed in file order until issue #344)."""
        from unittest import mock
        variant = self._action_decl("variant")
        base = cases_mod._action_case(copy.deepcopy(variant))
        real = self.catalog.workflows
        with mock.patch.object(self.catalog, "workflows", lambda: list(reversed(real()))):
            self.assertEqual(cases_mod._action_case(copy.deepcopy(variant)).fingerprint,
                             base.fingerprint)
        member = copy.deepcopy(next(w for w in real() if w["id"] == "sdxl-edit"))
        member["id"] = "a-new-edit-workflow"
        with mock.patch.object(self.catalog, "workflows", lambda: real() + [member]):
            self.assertNotEqual(cases_mod._action_case(copy.deepcopy(variant)).fingerprint,
                                base.fingerprint)

    def test_action_family_models_are_a_set(self):
        """The family's weight files are hashed as a sorted set: the same
        files listed in another order within their rows changes nothing,
        and a file joining or leaving the set re-proves the case."""
        from unittest import mock
        variant = self._action_decl("variant")
        base = cases_mod._action_case(copy.deepcopy(variant))
        real = self.catalog.workflows

        def flipped():
            rows = copy.deepcopy(real())
            for w in rows:
                files = (w.get("models") or {}).get("files")
                if files:
                    w["models"]["files"] = list(reversed(files))
            return rows
        with mock.patch.object(self.catalog, "workflows", flipped):
            self.assertEqual(cases_mod._action_case(copy.deepcopy(variant)).fingerprint,
                             base.fingerprint)

        def grown():
            rows = copy.deepcopy(real())
            row = next(w for w in rows if w["id"] == "sdxl-edit")
            row["models"]["files"] = list(row["models"]["files"]) + ["an-extra-lora.safetensors"]
            return rows
        with mock.patch.object(self.catalog, "workflows", grown):
            self.assertNotEqual(cases_mod._action_case(copy.deepcopy(variant)).fingerprint,
                                base.fingerprint)

    def test_action_expect_constants_are_fingerprinted(self):
        """An ops case's expectation is derived from the fixture it
        feeds, so retuning the fixture re-proves the case — here the
        speckle blocks the majority-vote judge holds a run to."""
        from unittest import mock
        decl = self._action_decl("majority-vote")
        base = cases_mod._action_case(copy.deepcopy(decl))
        # The patched value stays a colour: the fixture is rendered for
        # its material hash as well now (issue #346), so a nonsense
        # stand-in would fail the drawing instead of moving the case.
        with mock.patch.object(fixtures, "BLOCKS_SPECKLE", (1, 2, 3)):
            self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                base.fingerprint)

    def test_action_workflow_inputs_name_the_file_they_feed(self):
        """A `workflow:<id>` input resolves to that workflow's saved
        file, and the resolved name is fingerprinted: pointing the
        workflow at a different file re-proves the case that feeds it.
        (The file's bytes are hashed on the action path too, since
        issue #347 — pinned with the other currency tests below.)"""
        from unittest import mock
        decl = {"action": "tile", "type": "area", "step": "art",
                "inputs": {"graph": "workflow:tile-seamless"}}
        base = cases_mod._action_case(copy.deepcopy(decl))
        self.assertEqual(base.run["inputs"], {"graph": "workflow-file:tile/tile-seamless.json"})
        real_workflow = self.catalog.workflow

        def renamed(wid):
            row = real_workflow(wid)
            if wid == "tile-seamless" and row:
                return {**row, "file": "tile/a-renamed-graph.json"}
            return row
        with mock.patch.object(self.catalog, "workflow", renamed):
            self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                base.fingerprint)

    def test_fixture_drawings_are_fingerprinted(self):
        """The fixture material a case feeds is hashed from the drawings
        themselves (issue #346): redraw a fixture and the cases feeding
        it stale; a fixture the case does not feed costs it nothing.
        Until this landed, only a fixture's name was fingerprinted, so
        redrawing the test card left a dozen cases reading as fresh
        passes on a picture they never saw."""
        from unittest import mock
        edit_row = next(w for w in self.catalog.workflows() if w["id"] == "klein-base-4b-edit")
        base = cases_mod._workflow_case(edit_row, {})

        def redrawn_card(path, size=fixtures.SIZE):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"the card, redrawn")
            return path
        with mock.patch.object(fixtures, "card", redrawn_card):
            self.assertNotEqual(cases_mod._workflow_case(edit_row, {}).fingerprint,
                                base.fingerprint)
        # The wang case feeds grass, stone and the mask, not the card:
        # redrawing the card leaves it exactly as fresh as it was.
        wang_row = next(w for w in self.catalog.workflows() if w["id"] == "wang-masked-edit")
        wang = cases_mod._workflow_case(wang_row, {})
        with mock.patch.object(fixtures, "card", redrawn_card):
            self.assertEqual(cases_mod._workflow_case(wang_row, {}).fingerprint,
                             wang.fingerprint)

        def redrawn_grass(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"the grass, redrawn")
            return path
        with mock.patch.object(fixtures, "grass", redrawn_grass):
            self.assertNotEqual(cases_mod._workflow_case(wang_row, {}).fingerprint,
                                wang.fingerprint)

    def test_action_fixture_drawings_are_fingerprinted(self):
        """The same on the action path: the majority-vote case feeds the
        blocks fixture, so redrawing blocks stales it — over and above
        the speckle constant its expectation already carried."""
        from unittest import mock
        decl = self._action_decl("majority-vote")
        base = cases_mod._action_case(copy.deepcopy(decl))

        def redrawn_blocks(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"the blocks, redrawn")
            return path
        with mock.patch.object(fixtures, "blocks", redrawn_blocks):
            self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                base.fingerprint)

    def test_action_row_run_relevant_fields_stale_the_case(self):
        """An action case fingerprints its action's catalog row by the
        parts that change what a run does (issue #347): the op chain an
        ops action executes, what it makes, its workflow kind, its job
        fields' functional shape. The display and bookkeeping parts —
        label, about prose, milestone port, family grouping, inputs
        prose, the GPU need — change no run, so they stale nothing, the
        way a workflow row's label and needs stale nothing."""
        from unittest import mock
        decl = self._action_decl("tile")
        base = cases_mod._action_case(copy.deepcopy(decl))
        real_actions = self.catalog.actions

        def with_row(changes):
            rows = copy.deepcopy(real_actions())
            rows["tile"].update(changes)
            return rows
        for changes in ({"ops": ["seamless"]}, {"makes": "mesh"},
                        {"workflow_kind": "still"}, {"fields": []}):
            with mock.patch.object(self.catalog, "actions",
                                   lambda c=changes: with_row(c)):
                self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                    base.fingerprint, changes)
        for changes in ({"label": "A different label"}, {"about": "Different prose."},
                        {"port": "M9"}, {"family": "other"}, {"inputs": "other inputs"},
                        {"needs": "cpu"}, {"gpu": False}):
            with mock.patch.object(self.catalog, "actions",
                                   lambda c=changes: with_row(c)):
                self.assertEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                 base.fingerprint, changes)

    def test_action_fed_workflow_bytes_are_fingerprinted(self):
        """A workflow file an action case feeds is hashed by its bytes,
        not only named (issue #347): the `correct` case feeds a saved
        workflow, and editing that graph re-proves the case — the same
        rule the workflow path always had."""
        import shutil
        from unittest import mock

        from depthdriver import shared
        decl = self._action_decl("correct")
        base = cases_mod._action_case(copy.deepcopy(decl))
        fed = self.catalog.workflow("qwen-int8")["file"]
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "workflows"
            shutil.copytree(shared("workflows"), tree)
            real = cases_mod.shared
            patched = lambda name: tree if name == "workflows" else real(name)
            with mock.patch.object(cases_mod, "shared", patched):
                self.assertEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                 base.fingerprint)
                target = tree / fed
                target.write_bytes(target.read_bytes() + b" ")
                self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                    base.fingerprint)

    def test_action_recipe_and_type_files_are_fingerprinted(self):
        """An action case runs through its type's recipe in the starter
        template (the runner copies the template fresh for the scratch
        game), so the recipe file and the type file are fingerprinted
        (issue #386): editing the body recipe stales the body case and
        no other type's case; editing the type file stales its cases
        too."""
        import shutil
        from unittest import mock
        decl = self._action_decl("body")
        base = cases_mod._action_case(copy.deepcopy(decl))
        tile = cases_mod._action_case(copy.deepcopy(self._action_decl("tile")))
        template = cases_mod.PKG_DIR / "templates" / "game" / "depthdriver"
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp)
            dest = pkg / "templates" / "game" / "depthdriver"
            shutil.copytree(template / "recipes", dest / "recipes")
            shutil.copytree(template / "types", dest / "types")
            with mock.patch.object(cases_mod, "PKG_DIR", pkg):
                self.assertEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                 base.fingerprint)
                recipe = dest / "recipes" / "character" / "body.yaml"
                recipe.write_bytes(recipe.read_bytes() + b"\n# a tuning edit\n")
                edited = cases_mod._action_case(copy.deepcopy(decl))
                self.assertNotEqual(edited.fingerprint, base.fingerprint)
                # Another type's recipe is not this case's material:
                # the tile case (area/art) is exactly as fresh as it was.
                self.assertEqual(cases_mod._action_case(
                    copy.deepcopy(self._action_decl("tile"))).fingerprint, tile.fingerprint)
                type_file = dest / "types" / "character.yaml"
                type_file.write_bytes(type_file.read_bytes() + b"\n# an edit\n")
                self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                    edited.fingerprint)

    def test_the_judge_is_fingerprinted(self):
        """The judge is part of what a case tests — the third component
        the audits found missing (gap audit 2, issues #458/#459/#460,
        after #346/#347): the same workflow case derived under a
        different judge is a different test, so its fingerprint moves
        and an entry recorded under the old judge reads stale; the same
        holds on the action path."""
        from unittest import mock

        with mock.patch.dict(cases_mod._WORKFLOW_JUDGE, {self.row["id"]: "inpaint"}):
            rejudged = cases_mod._workflow_case(self.row, {})
        self.assertEqual(rejudged.judge, "inpaint")
        self.assertNotEqual(rejudged.fingerprint, self.base.fingerprint)
        doc = {"cases": {self.base.id: self._entry(self.base)}}
        self.assertEqual(coverage_mod.case_state(rejudged, doc), "stale")
        # The action path's judge map lives inside _action_case, so its
        # pin is the payload itself: the judge rides in the parts the
        # fingerprint is made of, for every action case (and the
        # TerritoryCaseTests pins record what its arrival cost).
        for case in cases_mod.derive_cases():
            self.assertEqual(case.parts["judge"]["kind"], case.judge, case.id)

    def test_the_judges_identity_is_fingerprinted(self):
        """The judge part is an identity, not only a name (issue #717):
        which judge, a hash of the code behind its verdict, and — for
        the cases the VL review reads — the review's identity. A judge
        whose code changed is a different judge, so its cases re-prove;
        before the identity arrived, the part was the bare name and a
        measure fix (issue #688's chest yardstick) left verdicts the
        broken ruler gave standing as covered passes.

        The entries below are recorded the pre-identity way — the same
        payload with the bare name in the judge part's place, hashed
        the way the old derivation hashed it — and they read stale
        under the new derivation, on the workflow path and on the
        action path alike. That one-time wave is the mechanism working:
        every standing verdict is re-proved once under the judge as it
        now stands, and from then on a judge change stales exactly the
        cases that judge reads."""
        from depthdriver.smoke import judgeid

        part = self.base.parts["judge"]
        self.assertEqual(part["kind"], self.base.judge)
        self.assertEqual(part["code"], judgeid.machine_identity(self.base.judge))
        self.assertEqual(part["review"], judgeid.review_identity())
        body = cases_mod._action_case(copy.deepcopy(self._action_decl("body")))
        self.assertEqual(body.parts["judge"]["code"], judgeid.machine_identity("mesh"))
        for case in (self.base, body):
            old_parts = {**case.parts, "judge": case.judge}
            entry = {**self._entry(case),
                     "fingerprint": cases_mod._hash(old_parts), "parts": old_parts}
            doc = {"cases": {case.id: entry}}
            self.assertEqual(coverage_mod.case_state(case, doc), "stale", case.id)


class NotesTests(TempDirCase):
    """Smoke notes: a person's comments and flags on smoke results. Their
    own store beside the ledger — the ledger is machine proof and is never
    written by a note; a note snapshots the run it was made on, so a flag
    stays attached to that run when the case runs again."""

    def setUp(self):
        super().setUp()
        self.file = Path(self.td.name) / "smoke-notes.json"
        self.cases = cases_mod.derive_cases()
        self.case = next(c for c in self.cases if c.id == "workflow:klein-base-4b")
        self.entry = {"at": "2026-12-07T00:00:00-06:00", "verdict": "pass",
                      "fingerprint": self.case.fingerprint,
                      "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                                  "size": [512, 512], "workflow": "klein-base-4b",
                                  "models": [], "settings": {}}}

    def test_notes_live_beside_the_ledger(self):
        import os
        from unittest import mock

        from depthdriver.smoke import notes as notes_mod

        ledger_file = Path(self.td.name) / "deep" / "smoke.json"
        with mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(ledger_file)}):
            self.assertEqual(notes_mod.notes_path(), ledger_file.parent / "smoke-notes.json")

    def test_add_edit_remove_roundtrip(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        self.assertEqual(doc["cases"], {})
        note = notes_mod.add(doc, self.case.id, "The knight's sword is bent.",
                             flagged=True, by="Vira", entry=self.entry)
        self.assertEqual(note["run"], {"at": self.entry["at"],
                                       "fingerprint": self.case.fingerprint, "verdict": "pass"})
        notes_mod.save(doc, self.file)
        doc = notes_mod.load(self.file)
        (saved,) = notes_mod.for_case(doc, self.case.id)
        self.assertEqual(saved["text"], "The knight's sword is bent.")
        self.assertTrue(saved["flagged"])
        self.assertEqual(saved["by"], "Vira")
        self.assertEqual(notes_mod.flagged_count(doc), 1)

        edited = notes_mod.edit(doc, self.case.id, note["id"], text="Bent and doubled.",
                                flagged=False)
        self.assertEqual(edited["text"], "Bent and doubled.")
        self.assertFalse(edited["flagged"])
        self.assertIn("edited_at", edited)
        self.assertEqual(edited["run"]["fingerprint"], self.case.fingerprint)  # the run never moves
        self.assertEqual(notes_mod.flagged_count(doc), 0)

        notes_mod.remove(doc, self.case.id, note["id"])
        self.assertEqual(notes_mod.for_case(doc, self.case.id), [])
        notes_mod.save(doc, self.file)
        self.assertEqual(notes_mod.load(self.file)["cases"], {})  # empty cases are dropped

    def test_note_without_a_run_snapshots_nothing(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        note = notes_mod.add(doc, self.case.id, "Run this one next.", entry=None)
        self.assertIsNone(note["run"])
        self.assertIsNone(note["by"])

    def test_words_are_required_and_bounded(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        with self.assertRaises(ValueError):
            notes_mod.add(doc, self.case.id, "   ")
        with self.assertRaises(ValueError):
            notes_mod.add(doc, self.case.id, "x" * (notes_mod.MAX_TEXT + 1))
        note = notes_mod.add(doc, self.case.id, "fine")
        with self.assertRaises(ValueError):
            notes_mod.edit(doc, self.case.id, "no-such-id", text="x")
        with self.assertRaises(ValueError):
            notes_mod.remove(doc, self.case.id, "no-such-id")
        self.assertEqual(notes_mod.for_case(doc, self.case.id)[0]["id"], note["id"])

    def test_a_flag_needs_no_words_but_a_comment_still_does(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        # One tap, no words: the flag itself is the message (#491).
        note = notes_mod.add(doc, self.case.id, "", flagged=True)
        self.assertEqual(note["text"], "")
        self.assertTrue(note["flagged"])
        self.assertEqual(notes_mod.flagged_count(doc), 1)
        # Words are addable after, through the edit flow.
        edited = notes_mod.edit(doc, self.case.id, note["id"], text="The sword is bent.")
        self.assertEqual(edited["text"], "The sword is bent.")
        # An edit may also leave the words empty while the flag stands.
        edited = notes_mod.edit(doc, self.case.id, note["id"], text="")
        self.assertEqual(edited["text"], "")
        self.assertTrue(edited["flagged"])
        # But words and flag cleared together leave a note that says
        # nothing: still refused, like a wordless comment.
        with self.assertRaises(ValueError):
            notes_mod.edit(doc, self.case.id, note["id"], text="", flagged=False)
        with self.assertRaises(ValueError):
            notes_mod.add(doc, self.case.id, "", flagged=False)

    def test_damaged_notes_file_is_a_plain_error(self):
        from depthdriver.smoke import notes as notes_mod

        self.file.write_text('{"schema": "dd.smoke-notes/1", "cases": []}', encoding="utf-8")
        with self.assertRaises(ValueError):
            notes_mod.load(self.file)

    def test_coverage_carries_notes_and_the_flagged_total(self):
        from depthdriver.smoke import notes as notes_mod

        doc = {"schema": ledger_mod.SCHEMA,
               "cases": {self.case.id: {**self.entry, "machine": "testbox", "profile": "p",
                                        "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                        "problems": [], "notProven": []}}}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                      flagged=True, entry=self.entry)
        cov = coverage_mod.coverage(doc, notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass")
        self.assertEqual(row["flagged"], 1)
        self.assertEqual(row["notes"][0]["text"], "Passed, but the pose is wrong.")
        self.assertEqual(cov["flagged"], 1)
        text = coverage_mod.render_text(cov, {})
        # The note is worded, so it is also the person's verdict on
        # the pass (issue #849): the row reads as a person fail, and
        # the flagged total still counts the flag itself.
        self.assertIn("person fail (by no name): Passed, but the pose is wrong.", text)
        self.assertIn("Flagged for a look by a person: 1 note", text)
        # Without a notes document the rows carry no judgment at all.
        plain = coverage_mod.coverage(doc)
        self.assertEqual(plain["flagged"], 0)
        self.assertEqual(next(r for r in plain["workflows"]
                              if r["id"] == "klein-base-4b")["notes"], [])

    def test_resolve_marks_a_note_done_and_keeps_it_as_history(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        note = notes_mod.add(doc, self.case.id, "Passed, but the pose is wrong.",
                             flagged=True, by="Vira", entry=self.entry)
        self.assertEqual(notes_mod.flagged_count(doc), 1)
        done = notes_mod.resolve(doc, self.case.id, note["id"],
                                 resolution="Fixed in the triage pass; the re-run poses right.",
                                 by="Muse")
        self.assertEqual(done["resolution"]["text"],
                         "Fixed in the triage pass; the re-run poses right.")
        self.assertEqual(done["resolution"]["by"], "Muse")
        self.assertIn("at", done["resolution"])
        # The note, its flag and its run all stay — only the counting moves.
        self.assertTrue(done["flagged"])
        self.assertEqual(done["run"]["fingerprint"], self.case.fingerprint)
        self.assertEqual(notes_mod.flagged_count(doc), 0)
        self.assertEqual(notes_mod.resolved_count(doc), 1)
        notes_mod.save(doc, self.file)
        doc = notes_mod.load(self.file)
        (saved,) = notes_mod.for_case(doc, self.case.id)
        self.assertTrue(notes_mod.is_resolved(saved))
        self.assertFalse(notes_mod.is_outstanding(saved))
        # Editing the words afterwards never un-resolves it.
        notes_mod.edit(doc, self.case.id, note["id"], text="Pose was wrong.")
        self.assertTrue(notes_mod.is_resolved(notes_mod.for_case(doc, self.case.id)[0]))

    def test_resolve_needs_an_account_of_what_was_done(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        note = notes_mod.add(doc, self.case.id, "Needs a look.", flagged=True, entry=self.entry)
        for empty in ("", "   "):
            with self.assertRaises(ValueError) as caught:
                notes_mod.resolve(doc, self.case.id, note["id"], resolution=empty)
            self.assertIn("say what was done", str(caught.exception))
        with self.assertRaises(ValueError):
            notes_mod.resolve(doc, self.case.id, note["id"],
                              resolution="x" * (notes_mod.MAX_TEXT + 1))
        with self.assertRaises(ValueError):
            notes_mod.resolve(doc, self.case.id, "no-such-id", resolution="done")
        # A refused resolve leaves the note outstanding.
        self.assertEqual(notes_mod.flagged_count(doc), 1)
        self.assertNotIn("resolution", notes_mod.for_case(doc, self.case.id)[0])

    def test_a_notes_file_from_before_resolving_loads_unchanged(self):
        from depthdriver.smoke import notes as notes_mod

        # The pre-change shape: notes carry no resolution key at all.
        old = {"schema": "dd.smoke-notes/1",
               "cases": {self.case.id: [
                   {"id": "abcd1234", "at": "2026-12-07T00:00:00-06:00", "by": "Vira",
                    "text": "Passed, but the pose is wrong.", "flagged": True,
                    "run": {"at": self.entry["at"], "fingerprint": self.case.fingerprint,
                            "verdict": "pass"}}]}}
        self.file.write_text(json.dumps(old), encoding="utf-8")
        doc = notes_mod.load(self.file)
        (note,) = notes_mod.for_case(doc, self.case.id)
        self.assertFalse(notes_mod.is_resolved(note))
        self.assertTrue(notes_mod.is_outstanding(note))
        self.assertEqual(notes_mod.flagged_count(doc), 1)
        self.assertEqual(notes_mod.resolved_count(doc), 0)

    def test_coverage_stops_counting_a_resolved_flag(self):
        from depthdriver.smoke import notes as notes_mod

        doc = {"schema": ledger_mod.SCHEMA,
               "cases": {self.case.id: {**self.entry, "machine": "testbox", "profile": "p",
                                        "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                        "problems": [], "notProven": []}}}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        note = notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                             flagged=True, entry=self.entry)
        notes_mod.resolve(notes_doc, self.case.id, note["id"],
                          resolution="Answered: the pose is the guide's, by design.", by="Muse")
        cov = coverage_mod.coverage(doc, notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["flagged"], 0)
        self.assertEqual(cov["flagged"], 0)
        self.assertEqual(cov["resolved"], 1)
        # The note itself still rides on the row, resolution and all.
        self.assertEqual(row["notes"][0]["resolution"]["text"],
                         "Answered: the pose is the guide's, by design.")
        text = coverage_mod.render_text(cov, {})
        self.assertIn("marked done: 1", text)

    def _passed_doc(self):
        return {"schema": ledger_mod.SCHEMA,
                "cases": {self.case.id: {**self.entry, "machine": "testbox", "profile": "p",
                                         "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                         "problems": [], "notProven": []}}}

    def test_a_persons_worded_note_on_a_pass_is_her_fail_verdict(self):
        # Issue #849: the note she wrote before the rule existed was a
        # plain comment — no flag — and it counts the same: the words
        # are the verdict. The run state stays pass (the machine's
        # record is not rewritten); the verdict rides on the row, and
        # the failed figure names the person as its source.
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                      by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass")
        self.assertIsNotNone(row["person_fail"])
        self.assertEqual(row["person_fail"]["text"], "Passed, but the pose is wrong.")
        self.assertEqual(row["person_fail"]["by"], "Vira")
        self.assertEqual(coverage_mod.person_fail(row), row["person_fail"])
        self.assertEqual(cov["person_failed"], 1)
        text = coverage_mod.render_text(cov, {})
        self.assertIn("Failed in all: 1 (0 machine, 1 person)", text)
        self.assertIn("person fail (by Vira): Passed, but the pose is wrong.", text)

    def test_a_flagged_worded_note_on_a_pass_is_also_a_person_fail(self):
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "The corner is clipped.",
                      flagged=True, by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertIsNotNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 1)

    def test_a_wordless_flag_on_a_pass_is_not_a_verdict(self):
        # Issue #693 stands: a flag alone says "needs another look" —
        # it counts as a flag, never as a fail verdict.
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "", flagged=True, by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)
        self.assertEqual(row["flagged"], 1)
        self.assertEqual(row["vl_flagged"], 0)

    def test_a_machines_worded_note_on_a_pass_is_not_a_person_fail(self):
        # The VL review's flag is a model's opinion, however it is
        # worded: it asks for a look, it is not a person's verdict.
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id,
                      "VL review flagged this result — the reviewing model answered No.",
                      flagged=True, by="VL review", entry=self.entry)
        notes_mod.add(notes_doc, self.case.id,
                      "Mesh corroboration flagged this result — a claim was backed.",
                      flagged=True, by="Mesh corroboration", entry=self.entry)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)
        self.assertEqual(cov["vl_flagged"], 2)
        self.assertEqual(row["flagged"], 2)
        self.assertEqual(row["vl_flagged"], 2)

    def test_the_row_flag_split_names_a_mixture_as_a_mixture(self):
        # Issue #1058: the row carries its own author split beside
        # its flag count, so the face can name the author when the
        # flags are one author's — and a mixture reads as neither
        # author's alone (the person's word stands for it).
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id,
                      "VL review flagged this result — the reviewing model answered No.",
                      flagged=True, by="VL review", entry=self.entry)
        notes_mod.add(notes_doc, self.case.id, "the pose is wrong",
                      flagged=True, by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["flagged"], 2)
        self.assertEqual(row["vl_flagged"], 1)

    def test_resolving_the_note_restores_the_machine_standing(self):
        # The deliberate close-out is the escape: the verdict lifts and
        # the case is simply passed again, everywhere the rule reads.
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        note = notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                             by="Vira", entry=self.entry)
        before = coverage_mod.coverage(self._passed_doc(), notes_doc)
        self.assertEqual(before["person_failed"], 1)
        notes_mod.resolve(notes_doc, self.case.id, note["id"],
                          resolution="Re-posed and re-run: it stands right now.", by="Muse")
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)
        text = coverage_mod.render_text(cov, {})
        self.assertNotIn("person fail", text)
        self.assertNotIn("person)", text.split("Covered:")[1].split("\n")[0])

    def test_a_verdict_speaks_only_for_the_run_it_was_written_on(self):
        # A fresh run is a new result: a note written on an earlier
        # run does not fail it. The note rides forward only as what
        # it also is — a flag, when it was flagged — asking for a
        # look at the new evidence (issue #646's rule for flags).
        from depthdriver.smoke import notes as notes_mod

        older = {**self.entry, "at": "2026-12-06T00:00:00-06:00"}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                      flagged=True, by="Vira", entry=older)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)
        self.assertEqual(row["flagged"], 1)

    def test_a_persons_note_on_a_failed_case_is_not_a_person_fail(self):
        # The rule is for results the checkers passed: a note on a
        # machine failure adds words to a failure that already stands.
        from depthdriver.smoke import notes as notes_mod

        doc = self._passed_doc()
        doc["cases"][self.case.id] = {**doc["cases"][self.case.id], "verdict": "fail"}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "And the pose is wrong too.",
                      by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(doc, notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "fail")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)
        text = coverage_mod.render_text(cov, {})
        self.assertIn("1 failed", text)
        self.assertNotIn("machine, ", text)

    def test_a_persons_note_on_a_stale_case_waits_for_the_fresh_run(self):
        # A stale case is owed a run, not a verdict (issue #646): the
        # note rides forward and speaks when the fresh run lands.
        from depthdriver.smoke import notes as notes_mod

        doc = self._passed_doc()
        doc["cases"][self.case.id] = {**doc["cases"][self.case.id],
                                      "fingerprint": "an older shape of the case"}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                      by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(doc, notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "stale")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)

    def test_review_and_skip_records_roundtrip(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        self.assertIsNone(notes_mod.review_of(doc, self.case.id, self.entry))
        self.assertIsNone(notes_mod.skip_of(doc, self.case.id, self.entry))
        skip = notes_mod.record_skip(doc, self.case.id, by="Vira", entry=self.entry)
        self.assertEqual(skip["run"], {"at": self.entry["at"],
                                       "fingerprint": self.case.fingerprint, "verdict": "pass"})
        self.assertEqual(notes_mod.skip_of(doc, self.case.id, self.entry), skip)
        review = notes_mod.record_review(doc, self.case.id, by="Vira", entry=self.entry)
        self.assertEqual(notes_mod.review_of(doc, self.case.id, self.entry), review)
        # A review settles the queue position: the skip is gone.
        self.assertIsNone(notes_mod.skip_of(doc, self.case.id, self.entry))
        notes_mod.save(doc, self.file)
        doc = notes_mod.load(self.file)
        self.assertEqual(notes_mod.review_of(doc, self.case.id, self.entry)["by"], "Vira")
        self.assertEqual(doc["skips"], {})
        # Skipping a case already reviewed for this run is refused —
        # it has left the queue, and there is nothing to send back.
        with self.assertRaises(ValueError):
            notes_mod.record_skip(doc, self.case.id, entry=self.entry)

    def test_review_and_skip_speak_only_about_their_run(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        notes_mod.record_review(doc, self.case.id, entry=self.entry)
        notes_mod.record_skip(doc, "workflow:qwen-int8", entry=self.entry)
        later = {**self.entry, "at": "2026-12-08T00:00:00-06:00"}
        self.assertIsNone(notes_mod.review_of(doc, self.case.id, later))
        self.assertIsNone(notes_mod.skip_of(doc, "workflow:qwen-int8", later))
        # A record made before the case had run matches only while the
        # case still has no run; the first run makes it history.
        notes_mod.record_skip(doc, "workflow:sdxl", entry=None)
        self.assertIsNotNone(notes_mod.skip_of(doc, "workflow:sdxl", None))
        self.assertIsNone(notes_mod.skip_of(doc, "workflow:sdxl", self.entry))

    def test_known_issue_records_roundtrip(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        self.assertIsNone(notes_mod.known_of(doc, self.case.id, self.entry))
        record = notes_mod.attach_issue(doc, self.case.id, 607,
                                        title="Proportion measurer degenerates",
                                        by="Vira", entry=self.entry)
        self.assertEqual(record["run"], {"at": self.entry["at"],
                                         "fingerprint": self.case.fingerprint,
                                         "verdict": "pass"})
        self.assertEqual([i["number"] for i in record["issues"]], [607])
        self.assertEqual(record["issues"][0]["by"], "Vira")
        self.assertIsNone(record["parked"])
        # A second attach joins the same record; re-attaching a number
        # already there only fills in its title.
        notes_mod.attach_issue(doc, self.case.id, "608", by="Vira", entry=self.entry)
        record = notes_mod.attach_issue(doc, self.case.id, "#608",
                                        title="Masked-edit mask does not hold",
                                        entry=self.entry)
        self.assertEqual([i["number"] for i in record["issues"]], [607, 608])
        self.assertEqual(record["issues"][1]["title"], "Masked-edit mask does not hold")
        # Park, un-park, park again: the park is a stamp, the issues stay.
        record = notes_mod.park_known(doc, self.case.id, by="Vira", entry=self.entry)
        self.assertEqual(record["parked"]["by"], "Vira")
        record = notes_mod.unpark_known(doc, self.case.id, entry=self.entry)
        self.assertIsNone(record["parked"])
        notes_mod.park_known(doc, self.case.id, entry=self.entry)
        notes_mod.save(doc, self.file)
        doc = notes_mod.load(self.file)
        record = notes_mod.known_of(doc, self.case.id, self.entry)
        self.assertEqual([i["number"] for i in record["issues"]], [607, 608])
        self.assertIsNotNone(record["parked"])
        # Detaching one issue keeps the record and the park; detaching
        # the last removes the record whole — the case is a queue case.
        record = notes_mod.detach_issue(doc, self.case.id, 607)
        self.assertEqual([i["number"] for i in record["issues"]], [608])
        self.assertIsNotNone(record["parked"])
        self.assertIsNone(notes_mod.detach_issue(doc, self.case.id, 608))
        self.assertIsNone(notes_mod.known_of(doc, self.case.id, self.entry))
        self.assertEqual(doc["known"], {})

    def test_known_issue_refusals(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        # Parking takes an attached issue first.
        with self.assertRaises(ValueError):
            notes_mod.park_known(doc, self.case.id, entry=self.entry)
        # Un-parking takes a park; detaching takes an attachment.
        with self.assertRaises(ValueError):
            notes_mod.unpark_known(doc, self.case.id, entry=self.entry)
        with self.assertRaises(ValueError):
            notes_mod.detach_issue(doc, self.case.id, 607)
        # An issue is its number: anything else is refused in plain words.
        for bad in ("", "abc", "12.5", 0, -3, None, True):
            with self.assertRaises(ValueError, msg=repr(bad)):
                notes_mod.attach_issue(doc, self.case.id, bad, entry=self.entry)
        notes_mod.attach_issue(doc, self.case.id, 607, entry=self.entry)
        with self.assertRaises(ValueError):
            notes_mod.detach_issue(doc, self.case.id, 608)
        # A reviewed case has left the queue: parking it is refused,
        # like skipping it is.
        notes_mod.record_review(doc, self.case.id, entry=self.entry)
        with self.assertRaises(ValueError):
            notes_mod.park_known(doc, self.case.id, entry=self.entry)

    def test_known_issue_speaks_only_about_its_run(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        notes_mod.attach_issue(doc, self.case.id, 607, entry=self.entry)
        notes_mod.park_known(doc, self.case.id, entry=self.entry)
        later = {**self.entry, "at": "2026-12-08T00:00:00-06:00"}
        self.assertIsNone(notes_mod.known_of(doc, self.case.id, later))
        # Attaching against the new run starts a fresh record for it:
        # the old run's issues and park do not speak for the new result.
        record = notes_mod.attach_issue(doc, self.case.id, 622, entry=later)
        self.assertEqual([i["number"] for i in record["issues"]], [622])
        self.assertIsNone(record["parked"])
        self.assertEqual(notes_mod.known_of(doc, self.case.id, later), record)

    def test_coverage_carries_the_known_record(self):
        from depthdriver.smoke import notes as notes_mod

        doc = {"schema": ledger_mod.SCHEMA,
               "cases": {self.case.id: {**self.entry, "machine": "testbox", "profile": "p",
                                        "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                        "problems": [], "notProven": []}}}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        row = next(r for r in coverage_mod.coverage(doc, notes_doc)["workflows"]
                   if r["id"] == "klein-base-4b")
        self.assertIsNone(row["known"])
        notes_mod.attach_issue(notes_doc, self.case.id, 607, entry=self.entry)
        notes_mod.park_known(notes_doc, self.case.id, entry=self.entry)
        row = next(r for r in coverage_mod.coverage(doc, notes_doc)["workflows"]
                   if r["id"] == "klein-base-4b")
        self.assertEqual([i["number"] for i in row["known"]["issues"]], [607])
        self.assertIsNotNone(row["known"]["parked"])

    def test_coverage_carries_the_queue_facts_and_the_proof_boundary(self):
        from depthdriver.smoke import notes as notes_mod

        fail_entry = {**self.entry, "verdict": "fail",
                      "problems": ["the picture is blank (its brightness barely varies)"]}
        doc = {"schema": ledger_mod.SCHEMA,
               "cases": {self.case.id: {**fail_entry, "machine": "testbox", "profile": "p",
                                         "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                        "problems": fail_entry["problems"], "notProven": []}}}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        cov = coverage_mod.coverage(doc, notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        # A fresh judged failure is proven on its face: no eyes needed.
        self.assertEqual(row["state"], "fail")
        self.assertTrue(row["proof_failed"])
        self.assertTrue(coverage_mod.proof_failed(row))
        self.assertIsNone(row["review"])
        self.assertIsNone(row["skip"])
        # A pass is not a proof of anything, and neither is an
        # unjudged run — both still take a person's judgement.
        for verdict in ("pass", "unjudged"):
            doc["cases"][self.case.id] = {**self.entry, "verdict": verdict,
                                          "machine": "testbox", "profile": "p",
                                          "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                          "problems": [], "notProven": []}
            row = next(r for r in coverage_mod.coverage(doc, notes_doc)["workflows"]
                       if r["id"] == "klein-base-4b")
            self.assertFalse(row["proof_failed"], verdict)
        # The review and skip recorded for the run ride on the row;
        # recorded against an earlier run, they do not.
        doc["cases"][self.case.id] = {**self.entry, "machine": "testbox", "profile": "p",
                                      "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                      "problems": [], "notProven": []}
        notes_mod.record_skip(notes_doc, self.case.id, entry=self.entry)
        row = next(r for r in coverage_mod.coverage(doc, notes_doc)["workflows"]
                   if r["id"] == "klein-base-4b")
        self.assertIsNotNone(row["skip"])
        notes_mod.record_review(notes_doc, self.case.id, entry=self.entry)
        row = next(r for r in coverage_mod.coverage(doc, notes_doc)["workflows"]
                   if r["id"] == "klein-base-4b")
        self.assertIsNotNone(row["review"])
        self.assertIsNone(row["skip"])  # the review cleared it


def _fake_case(cid: str, base: str | None, models: tuple[str, ...]) -> cases_mod.Case:
    return cases_mod.Case(id=cid, kind="workflow", label=cid, workflows=(), models=models,
                          base=base, judge="picture")


class ScheduleTests(unittest.TestCase):
    def test_mixed_models_come_out_grouped(self):
        cases = [_fake_case("workflow:a1", "a.safetensors", ("a.safetensors", "vae-a.safetensors")),
                 _fake_case("workflow:b1", "b.safetensors", ("b.safetensors",)),
                 _fake_case("workflow:a2", "a.safetensors", ("a.safetensors", "vae-a.safetensors")),
                 _fake_case("workflow:b2", "b.safetensors", ("b.safetensors", "enc-b.safetensors")),
                 _fake_case("workflow:a3", "a.safetensors", ("a.safetensors", "vae-b.safetensors"))]
        ordered = schedule_mod.schedule(cases)
        bases = [c.base for c in ordered]
        self.assertEqual(bases, ["a.safetensors"] * 3 + ["b.safetensors"] * 2)
        # Inside the a group, the two cases sharing auxiliaries sit together.
        a_ids = [c.id for c in ordered if c.base == "a.safetensors"]
        self.assertEqual(set(a_ids[:2]), {"workflow:a1", "workflow:a2"})
        self.assertEqual(schedule_mod.count_changes(cases), {"base": 4, "aux": 0})
        self.assertEqual(schedule_mod.count_changes(ordered), {"base": 1, "aux": 2})

    def test_change_counting(self):
        same = [_fake_case("workflow:x", "a.safetensors", ("a.safetensors",)),
                _fake_case("workflow:y", "a.safetensors", ("a.safetensors",))]
        self.assertEqual(schedule_mod.count_changes(same), {"base": 0, "aux": 0})
        self.assertEqual(schedule_mod.count_changes(same[:1]), {"base": 0, "aux": 0})
        self.assertEqual(schedule_mod.count_changes([]), {"base": 0, "aux": 0})
        unknown = [_fake_case("action:g", None, ("m1.safetensors",)),
                   _fake_case("action:h", None, ("m2.safetensors",))]
        # Unknown bases group together: no base swap, one auxiliary change.
        self.assertEqual(schedule_mod.count_changes(schedule_mod.schedule(unknown)),
                         {"base": 0, "aux": 1})

    def test_states_put_untested_work_ahead_of_prompt_redos(self):
        """With coverage states supplied, owed-ness ranks before model
        grouping: a never-run case runs before a prompt-redo even when the
        redo's model group would sort first — and the redo is still in the
        order when it is the only thing owed."""
        redo = _fake_case("workflow:redo", "a.safetensors", ("a.safetensors",))
        never = _fake_case("workflow:never", "z.safetensors", ("z.safetensors",))
        states = {redo.id: "no-prompt", never.id: "never"}
        self.assertEqual([c.id for c in schedule_mod.schedule([redo, never], states=states)],
                         ["workflow:never", "workflow:redo"])
        self.assertEqual([c.id for c in schedule_mod.schedule([redo], states=states)],
                         ["workflow:redo"])
        # The subset property holds with states too.
        failed = _fake_case("workflow:failed", "m.safetensors", ("m.safetensors",))
        states = {**states, failed.id: "fail"}
        full = [c.id for c in schedule_mod.schedule([redo, never, failed], states=states)]
        self.assertEqual(full, ["workflow:never", "workflow:failed", "workflow:redo"])
        subset = [c.id for c in schedule_mod.schedule([redo, failed], states=states)]
        self.assertEqual(subset, [cid for cid in full if cid != "workflow:never"])

    def test_subset_keeps_relative_order(self):
        """The resumability property: scheduling a filtered subset gives the
        full order with the other cases removed — never a re-scramble."""
        cases = [_fake_case(f"workflow:{n}", base, (base,))
                 for n, base in (("a", "m2"), ("b", "m1"), ("c", "m2"), ("d", "m3"), ("e", "m1"))]
        full = [c.id for c in schedule_mod.schedule(cases)]
        subset = [c for c in cases if c.id in ("workflow:b", "workflow:c", "workflow:e")]
        self.assertEqual([c.id for c in schedule_mod.schedule(subset)],
                         [cid for cid in full if cid in ("workflow:b", "workflow:c", "workflow:e")])


class SelectTests(unittest.TestCase):
    def setUp(self):
        self.cases = cases_mod.derive_cases()
        self.case = next(c for c in self.cases if c.id == "workflow:klein-base-4b")
        entry = {"fingerprint": self.case.fingerprint, "verdict": "pass",
                 "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                             "size": [512, 512], "workflow": "klein-base-4b",
                             "models": [], "settings": {}}}
        self.doc = {"schema": ledger_mod.SCHEMA, "cases": {self.case.id: entry}}

    def test_default_skips_fresh_passes(self):
        picked = select(self.cases, self.doc)
        self.assertNotIn(self.case, picked)
        self.assertTrue(any(c.id == "workflow:sdxl" for c in picked))  # never run: owed

    def test_missing_and_stale_filters(self):
        self.assertNotIn(self.case, select(self.cases, self.doc, missing=True))
        stale_doc = {"schema": ledger_mod.SCHEMA,
                     "cases": {self.case.id: {"fingerprint": "old", "verdict": "pass"}}}
        self.assertIn(self.case, select(self.cases, stale_doc, stale=True))
        self.assertNotIn(self.case, select(self.cases, stale_doc, missing=True))

    def test_named_and_unknown(self):
        self.assertEqual(select(self.cases, self.doc, names=("klein-base-4b",)), [self.case])
        self.assertIsNone(select(self.cases, self.doc, names=("nope",)))


class RunnerFakeTests(TempDirCase):
    """Whole cases through the runner against the fake: the ledger gains real
    entries, VRAM is recorded from the poll, and the founding path — the tile
    action — passes on a seamless, saturated fake tile."""

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)
        made = fixtures.build(self.base / "fx")
        self.fake = FakeComfy(made["mesh"])
        self.ledger_file = self.base / "smoke.json"
        self.cases = {c.id: c for c in cases_mod.derive_cases()}

    def _run(self, *ids):
        return runner_mod.run_cases([self.cases[i] for i in ids], client=self.fake,
                                    ledger_file=self.ledger_file, wait_s=0,
                                    progress=lambda s: None, scratch_base=self.base / "run")

    def test_workflow_case_passes_and_ledgers(self):
        outcome = self._run("workflow:qwen-int8")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertEqual(row["vram_mib"], 8192)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["verdict"], "pass")
        self.assertEqual(outcome["changes"], {"base": 0, "aux": 0})

    def test_a_run_records_the_fingerprints_parts(self):
        """The entry carries the parts the case's fingerprint is made of,
        recorded at run time, so `dd smoke --why` can later name the part
        that changed instead of leaving it a hand diff (issue #356)."""
        self._run("workflow:qwen-int8")
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:qwen-int8"]
        self.assertEqual(entry["parts"],
                         cases_mod.fingerprint_parts(self.cases["workflow:qwen-int8"]))

    def test_tile_action_case_passes(self):
        outcome = self._run("action:tile")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_wang_action_case_passes(self):
        outcome = self._run("action:wang")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    # -- the sheet action's judge (issue #1074)

    def _sheet_cell(self, arm_dy=0):
        """One 256px animation frame in the frames-2d shape — the
        VerdictTests cell, carried here so a sheet packed from these
        cells passes the sheet judge's animation QA whole."""
        im = Image.new("RGB", (256, 256), (210, 210, 205))
        d = ImageDraw.Draw(im)
        d.ellipse([108, 12, 148, 52], fill=(200, 160, 120))
        d.rectangle([96, 52, 160, 140], fill=(40, 50, 120))
        d.rectangle([96, 52, 160, 72], fill=(205, 35, 35))
        d.rectangle([160, 60 + arm_dy, 236, 84 + arm_dy], fill=(200, 160, 120))
        d.rectangle([100, 140, 120, 212], fill=(60, 60, 60))
        d.rectangle([136, 140, 156, 212], fill=(60, 60, 60))
        d.rectangle([96, 212, 124, 224], fill=(20, 20, 20))
        d.rectangle([132, 212, 160, 224], fill=(20, 20, 20))
        return im

    def _sheet_strip(self, cells):
        """A packed sheet in the handler's shape: the cells in one
        row on the background the frames were drawn on."""
        im = Image.new("RGB", (256 * len(cells), 256), (210, 210, 205))
        for i, cell in enumerate(cells):
            im.paste(cell, (i * 256, 0))
        return im

    def _sheet_verdict(self, sheets):
        """The sheet case's verdict over planted packed sheets: a
        stub studio whose game root holds them, and a result in the
        real handler's shape — a recorded sheet path and a recorded
        per-clip spec per clip, the kept files named as the action's
        added rows. `sheets` maps a clip name to (strip, spec)."""
        from types import SimpleNamespace
        root = self.base / "sheet-game"
        root.mkdir(exist_ok=True)
        result = {"ok": True, "sheets": {}, "frames": {}, "added": []}
        for clip, (strip, spec) in sheets.items():
            rel = f"gen/subject-sheet-{clip}.png"
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            strip.save(dest)
            result["sheets"][clip] = rel
            result["frames"][clip] = spec
            result["added"].append({"path": rel})
        studio = SimpleNamespace(game=SimpleNamespace(root=root, export={}))
        case = self.cases["action:sheet"]
        return runner_mod._action_verdict(case, studio, result)

    def test_sheet_action_case_passes_on_an_honest_sheet(self):
        """The sheet case through its own judge (issue #1074): an
        honest packed sheet — every cell holding the whole figure,
        at the recorded spec's geometry — passes, with the sheet
        judge's cell reading on record under its clip's name."""
        cells = [self._sheet_cell(dy) for dy in (0, 12, 24, 12)]
        spec = {"count": 4, "columns": 4, "w": 256, "h": 256, "origin": [0, 0]}
        verdict, kept = self._sheet_verdict({"walk": (self._sheet_strip(cells), spec)})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        self.assertEqual(verdict["measurements"]["walk_sheet_cell"], [256, 256])
        self.assertEqual(len(kept), 1)

    def test_sheet_action_case_fails_the_defective_sheets_by_name(self):
        """The defects the picture judge could not see (issue
        #1074): each defective sheet passes the picture judge whole
        — it is a plausible picture — and the sheet judge fails it,
        naming the defect and the clip it rode in on."""
        spec = {"count": 4, "columns": 4, "w": 256, "h": 256, "origin": [0, 0]}
        cells = [self._sheet_cell(dy) for dy in (0, 12, 24, 12)]
        blank = Image.new("RGB", (256, 256), (210, 210, 205))
        doubled = Image.new("RGB", (256, 256), (210, 210, 205))
        small = self._sheet_cell(12).resize((128, 256))
        doubled.paste(small, (0, 0))
        doubled.paste(small, (128, 0))
        spilled = Image.new("RGB", (1024, 256), (210, 210, 205))
        spilled.paste(cells[0], (0, 0))
        spilled.paste(cells[1], (256, 0))
        spilled.paste(cells[3], (768, 0))
        spilled.paste(cells[2], (622, 0))
        plants = {
            "an empty cell": (self._sheet_strip([cells[0], blank, cells[2], cells[3]]),
                              spec, "hold no figure"),
            "a doubled cell": (self._sheet_strip([cells[0], doubled, cells[2], cells[3]]),
                               spec, "grid of pictures"),
            "a figure cut off at its cell's edge": (spilled, spec, "stray piece"),
            "a count the file does not hold": (self._sheet_strip(cells),
                                               {**spec, "count": 3}, "does not slice"),
        }
        for name, (strip, sp, problem) in plants.items():
            with self.subTest(defect=name):
                verdict, kept = self._sheet_verdict({"walk": (strip, sp)})
                self.assertEqual(verdict["verdict"], "fail", verdict)
                self.assertTrue(any(p.startswith("walk:") and problem in p
                                    for p in verdict["problems"]), verdict["problems"])
                self.assertEqual(verdicts.judge_picture(kept[0])["verdict"], "pass")

    def test_sheet_action_case_folds_every_clips_sheet(self):
        """Two clips, two sheets (issue #1074): the honest sheet
        passes its reading and the defective one fails the case, its
        problem carrying its own clip's name — judging only the
        first sheet would leave the other clip's packing unread."""
        spec = {"count": 4, "columns": 4, "w": 256, "h": 256, "origin": [0, 0]}
        cells = [self._sheet_cell(dy) for dy in (0, 12, 24, 12)]
        blank = Image.new("RGB", (256, 256), (210, 210, 205))
        verdict, kept = self._sheet_verdict({
            "walk": (self._sheet_strip(cells), spec),
            "idle": (self._sheet_strip([cells[0], blank, cells[2], cells[3]]), spec)})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any(p.startswith("idle:") and "hold no figure" in p
                            for p in verdict["problems"]), verdict["problems"])
        self.assertEqual(verdict["measurements"]["walk_sheet_cell"], [256, 256])
        self.assertEqual(len(kept), 2)

    def test_piece_territory_case_passes_and_ledgers(self):
        """The first territory case end to end (issue #353): generate on
        the customization type's piece step — the case PR #329 landed
        without — runs and records under its own id, and the action's
        own case gains no entry from its run."""
        outcome = self._run("action:generate@customization/piece")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        doc = ledger_mod.load(self.ledger_file)
        entry = doc["cases"]["action:generate@customization/piece"]
        self.assertEqual(entry["verdict"], "pass")
        self.assertNotIn("action:generate", doc["cases"])
        # The recorded ask names the piece the case declares, in the
        # composed prompt — not the walk's field filler.
        self.assertIn("straight nose", entry["request"]["prompt"])
        # The #487 shape end to end: the run made a spread of four
        # variants in one pass, and the entry records the whole
        # spread — four judged, the pick named — with all four kept.
        m = entry["measurements"]
        self.assertEqual(m["spread_candidates"], 4)
        self.assertEqual(m["spread_verdicts"], ["pass"] * 4)
        self.assertEqual(len(m["spread_elsewhere_share"]), 4)
        self.assertIn(m["spread_picked"], range(4))
        self.assertEqual(len(entry["artifacts"]), 4)
        # And the pick is a real pick: on the subject the run left
        # behind, exactly one of the piece step's four stills stands
        # approved, and it is one of the kept variants.
        from depthdriver.config.load import load_game
        from depthdriver.studio.server import make_api
        game = load_game(self.base / "run" / "game")
        backend = make_api(game, False).b
        summary = next(s for s in backend.store.list_subjects()
                       if "customization/piece" in s["name"])
        doc2 = backend.store.load(summary["id"])
        stills = [s for s in backend.stills(doc2) if s.get("step") == "piece"]
        self.assertEqual(len(stills), 4)
        approved = [s for s in stills if s["state"] == "approved"]
        self.assertEqual(len(approved), 1)
        kept_names = {a["name"] for a in entry["artifacts"]}
        self.assertIn(Path(approved[0]["path"]).name, kept_names)

    def _spread_verdict(self, files):
        """The piece case's verdict over planted pictures: a stub
        studio whose game root holds them, and a result naming them
        as the action's outs — the shape the picture handler returns."""
        from types import SimpleNamespace
        root = self.base / "spread-game"
        root.mkdir(exist_ok=True)
        outs = []
        for name, painter in files:
            painter(root / name)
            outs.append(name)
        studio = SimpleNamespace(game=SimpleNamespace(root=root, export={}))
        case = self.cases["action:generate@customization/piece"]
        return runner_mod._action_verdict(case, studio, {"ok": True, "outs": outs})

    def _report_verdict(self, case_id, result, files=None):
        """A report case's verdict over a planted result: a stub
        studio whose game root holds any planted files, and the
        result the handler is made to have returned — judged by the
        runner's own dispatch, the path a real run's report takes."""
        from types import SimpleNamespace
        root = self.base / "report-game"
        root.mkdir(exist_ok=True)
        for name, text in (files or {}).items():
            (root / name).write_text(text, encoding="utf-8")
        studio = SimpleNamespace(game=SimpleNamespace(root=root, export={}))
        return runner_mod._action_verdict(self.cases[case_id], studio, result)

    def test_report_cases_reject_planted_reports(self):
        """Issue #1072's negative controls: every report action's
        case, fed through the runner a report its judge must reject —
        a bare stub, numbers that contradict the check they rode in
        on, a loop or review whose own ending is not the pass its ok
        claims, an export that wrote nothing — fails by name, while
        the honest report for the same case passes the same path. A
        checker that approves everything passes none of these."""
        # rig: the probe's status contradicts its own facts, and the
        # bare stub the pre-#1073 judge passed; the honest blocked
        # report passes.
        verdict, _ = self._report_verdict("action:rig", {
            "ok": True, "status": "ready", "mia": False, "skin": False,
            "bones": False, "build": {"status": "no body"}})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any("its own facts" in p for p in verdict["problems"]), verdict)
        verdict, _ = self._report_verdict("action:rig", {"ok": True, "summary": "not-run"})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        verdict, _ = self._report_verdict("action:rig", {
            "ok": True, "status": "blocked", "mia": False, "skin": False,
            "bones": False, "build": {"status": "no body"}})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        # mesh: an ok carrying no numbers, and one whose single piece
        # holds less than the whole; the checker's own numbers pass.
        verdict, _ = self._report_verdict("action:mesh", {"ok": True})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any("no verts" in p for p in verdict["problems"]), verdict)
        verdict, _ = self._report_verdict("action:mesh", {
            "ok": True, "verts": 1200, "share": 0.4, "pieces": 1})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        verdict, _ = self._report_verdict("action:mesh", {
            "ok": True, "verts": 1200, "share": 1.0, "pieces": 1})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        # tune: the loop's own ending is the limit, not the pass its
        # ok claims; a first-review pass passes.
        verdict, _ = self._report_verdict("action:tune", {
            "ok": True, "status": "limit", "turns": 2})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any("'limit'" in p for p in verdict["problems"]), verdict)
        verdict, _ = self._report_verdict("action:tune", {
            "ok": True, "status": "pass", "turns": 0})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        # review: the review's own verdict is fail, and a claimed
        # pass with a failure standing against it; a clean pass
        # passes.
        verdict, _ = self._report_verdict("action:review", {
            "ok": True, "verdict": "fail", "failed": ["outline"]})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        verdict, _ = self._report_verdict("action:review", {
            "ok": True, "verdict": "pass", "failed": ["outline"]})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        verdict, _ = self._report_verdict("action:review", {
            "ok": True, "verdict": "pass", "failed": []})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        # reference: nothing was stored; a stored description passes.
        # (Whether the words describe the picture is the case's
        # declared not-proven — no machine check grades them.)
        verdict, _ = self._report_verdict("action:reference", {
            "ok": True, "description": "  ", "base": [], "traits": []})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        verdict, _ = self._report_verdict("action:reference", {
            "ok": True, "description": "A standing figure on magenta.",
            "base": ["full body"], "traits": []})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        # export: the written document names its subject but carries
        # no areas — the send wrote none of its work; a document
        # carrying the subject's areas passes.
        verdict, _ = self._report_verdict("action:export", {
            "ok": True, "export": "export.json"},
            files={"export.json": json.dumps({"id": "smoke-export", "areas": []})})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any("areas list is empty" in p for p in verdict["problems"]),
                        verdict)
        verdict, _ = self._report_verdict("action:export", {
            "ok": True, "export": "export.json"},
            files={"export.json": json.dumps({"id": "smoke-export",
                                              "areas": ["details", "art"]})})
        self.assertEqual(verdict["verdict"], "pass", verdict)

    def test_the_pick_lands_on_the_drawn_variant(self):
        """The heart of #487: a spread whose first variant is the
        blank magenta field #467 kept returning is judged on its
        best variant, not its first — the drawn one is picked, the
        verdict is its pass, and the whole spread is on record."""
        def blank(path):
            Image.new("RGB", (256, 256), (255, 0, 255)).save(path)
        verdict, kept = self._spread_verdict(
            [("v1.png", blank), ("v2.png", _checker), ("v3.png", blank)])
        self.assertEqual(verdict["verdict"], "pass", verdict)
        m = verdict["measurements"]
        self.assertEqual(m["spread_candidates"], 3)
        self.assertEqual(m["spread_verdicts"], ["fail", "pass", "fail"])
        self.assertEqual(m["spread_picked"], 1)
        self.assertEqual(verdict["picked"], "v2.png")
        self.assertEqual(len(kept), 3)

    def test_an_all_blank_spread_fails_on_its_best(self):
        """The honest other side: when every variant comes back
        blank, the case fails — on the best of them, with the spread
        recorded, not silently and not on first-variant luck."""
        def blank(path):
            Image.new("RGB", (256, 256), (255, 0, 255)).save(path)
        verdict, _kept = self._spread_verdict([("v1.png", blank), ("v2.png", blank)])
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any("flat colour" in p for p in verdict["problems"]),
                        verdict["problems"])
        m = verdict["measurements"]
        self.assertEqual(m["spread_candidates"], 2)
        self.assertEqual(m["spread_verdicts"], ["fail", "fail"])
        self.assertEqual(m["spread_elsewhere_share"], [0.0, 0.0])

    def test_generate_territory_cases_pass_and_ledger(self):
        """Gap audit 2's generate territories end to end (issues
        #450–#454): each runs on its own type's art step and records
        under its own id, and the recorded ask names the concrete
        thing the case's Look declares — not the walk's field filler."""
        ids = ("action:generate@decoration/art", "action:generate@projectile/art",
               "action:generate@resource/art", "action:generate@ui/art",
               "action:generate@biome/art")
        # All five in one call, a sweep's shape: a call shares one
        # scratch game, and the runner names each case's subject for
        # the case (issue #469), so same-action cases no longer
        # collide on the name.
        outcome = self._run(*ids)
        rows = {r["case"]: r for r in outcome["results"]}
        for cid in ids:
            self.assertEqual(rows[cid]["verdict"], "pass", rows[cid])
        doc = ledger_mod.load(self.ledger_file)
        for cid in ids:
            self.assertEqual(doc["cases"][cid]["verdict"], "pass", cid)
        self.assertNotIn("action:generate", doc["cases"])
        entry = doc["cases"]["action:generate@decoration/art"]
        self.assertIn("barrel", entry["request"]["prompt"])

    def test_same_action_cases_share_one_call(self):
        """Two cases for one action in ONE run_cases call (issue #469):
        the action's own case and its piece territory case. A call
        shares one scratch game, and the runner used to name every
        action case's subject "Smoke <action>", so the second case's
        subject creation was refused as a duplicate and that case
        failed. Both now run and ledger under their own ids."""
        outcome = self._run("action:generate", "action:generate@customization/piece")
        rows = {r["case"]: r for r in outcome["results"]}
        for cid in ("action:generate", "action:generate@customization/piece"):
            self.assertEqual(rows[cid]["verdict"], "pass", rows[cid])
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["action:generate"]["verdict"], "pass")
        self.assertEqual(doc["cases"]["action:generate@customization/piece"]["verdict"], "pass")

    def test_edit_case_records_the_card_it_was_given(self):
        outcome = self._run("workflow:qwen-int8-edit")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome["results"][0])
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:qwen-int8-edit"]
        # The case feeds the card at its working size (issue #694);
        # the recorded role is the card's plain words either way.
        self.assertEqual([(r["role"], r["name"]) for r in entry["inputs"]],
                         [("The test card", "card-1024.png")])
        self.assertIsNotNone(artifacts_mod.locate(entry["inputs"][0], self.ledger_file))
        self.assertEqual(entry["fail_inputs"], [])

    def test_still_case_records_that_it_was_fed_nothing(self):
        self._run("workflow:qwen-int8")
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:qwen-int8"]
        self.assertIn("inputs", entry)
        self.assertEqual(entry["inputs"], [])

    def test_refine_case_records_its_picture_and_mesh(self):
        self._run("workflow:hi3d-int8")
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:hi3d-int8"]
        self.assertEqual([(r["role"], r["name"]) for r in entry["inputs"]],
                         [("The picture it refined from", "silhouette.png"),
                          ("The mesh it worked on", "figure-mesh.glb")])

    def test_failed_body_case_keeps_its_judged_mesh_for_review(self):
        """Issue #781: a body build the machine gates fail inside the
        studio job used to leave a ledger entry with no artifacts at
        all — the failed job raised through the runner before its
        outputs were collected, and the review path (which reads the
        entry's artifacts) had nothing to locate, so exactly the
        meshes most needing a second judge were silently
        unreviewable. The fake's strip mesh fails the body case's
        declared gates (see test_the_body_cases_gates_still_bite), so
        this run is that failure end to end: the verdict stays the
        machine fail, and the mesh that was judged is the run's kept
        output, reachable through the review path."""
        outcome = self._run("action:body@boss/model")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        self.assertIn("the body job ended failed", row["problems"][0])
        case = self.cases["action:body@boss/model"]
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        mesh_refs = [r for r in entry["artifacts"] if r["kind"] == "mesh"]
        self.assertEqual(len(mesh_refs), 1, entry)
        self.assertIsNotNone(artifacts_mod.locate(mesh_refs[0], self.ledger_file))
        fail_refs = [r for r in entry["fail_artifacts"] if r["kind"] == "mesh"]
        self.assertEqual(len(fail_refs), 1, entry)
        self.assertIsNotNone(artifacts_mod.locate(fail_refs[0], self.ledger_file))
        # The review path proper: the run is owed a review, and the
        # panels it would show the reviewer build from the kept mesh.
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(case, doc))
        shown = review_mod.result_panels(case, entry, sheet_dir=self.base / "panels",
                                         ledger_file=self.ledger_file)
        self.assertIsNotNone(shown)
        panels, _captions = shown
        self.assertTrue(panels)
        self.assertTrue(all(p.is_file() for p in panels))

    def test_passed_mesh_case_keeps_its_mesh_as_before(self):
        """The other side of #781: a mesh run that passes keeps its
        mesh exactly as it always has — the kept GLB in the latest
        slot, nothing in the failing slot, and the review owed."""
        outcome = self._run("workflow:hunyuan-2.1")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        case = self.cases["workflow:hunyuan-2.1"]
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        mesh_refs = [r for r in entry["artifacts"] if r["kind"] == "mesh"]
        self.assertEqual(len(mesh_refs), 1, entry)
        self.assertEqual(mesh_refs[0]["slot"], "latest")
        self.assertIsNotNone(artifacts_mod.locate(mesh_refs[0], self.ledger_file))
        self.assertEqual(entry["fail_artifacts"], [])
        self.assertTrue(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    def test_no_prompt_cases_record_that_they_sent_no_prompt(self):
        """The denoise, mesh and refine kinds take no text prompt, so
        plan() sends none — and the ledger record must say so (issue
        #629). Before the fix the recording fell back to the composed
        text, so these entries carried the full item composition
        ("Game art, one clear subject … This object, centered,
        three-quarter view …") as if a model had been sent it."""
        for cid in ("workflow:scunet-denoise", "workflow:hi3d-int8",
                    "workflow:hunyuan-2.1"):
            with self.subTest(case=cid):
                self._run(cid)
                entry = ledger_mod.load(self.ledger_file)["cases"][cid]
                request = entry["request"]
                self.assertIn("prompt", request)
                self.assertIsNone(request["prompt"])
                self.assertIsNone(request["negative"])
                self.assertNotIn("Game art", json.dumps(request))

    def test_a_prompt_case_records_exactly_what_it_sent(self):
        """The other side of #629: a prompt-carrying kind's record is
        the prompt the filled workflow actually held — the style lock
        in front of the case's ask, the case's negative alongside —
        unchanged by the no-prompt fix."""
        self._run("workflow:qwen-int8")
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:qwen-int8"]
        request = entry["request"]
        self.assertTrue(request["prompt"].startswith("Game art, one clear subject"))
        self.assertIn(cases_mod.STILL_PROMPT, request["prompt"])
        self.assertEqual(request["negative"], cases_mod.STILL_NEGATIVE)

    def test_request_record_keeps_a_sent_empty_prompt_distinct(self):
        """None and "" are different facts (issue #629): a run whose
        workflow took no prompt records None; a run that sent an empty
        prompt records the empty string it sent. Neither falls back to
        the composed text."""
        from types import SimpleNamespace

        def plan(sent):
            return SimpleNamespace(
                used={}, sent=sent,
                composed={"prompt": "composed words", "negative": "composed avoid"},
                workflow={"id": "fake", "models": {"files": []}})

        req = runner_mod._request_from_plan(None, plan({}))
        self.assertIsNone(req["prompt"])
        self.assertIsNone(req["negative"])
        req = runner_mod._request_from_plan(None, plan({"prompt": "", "negative": ""}))
        self.assertEqual(req["prompt"], "")
        self.assertEqual(req["negative"], "")

    def test_a_no_prompt_runs_review_prompt_says_no_prompt_was_sent(self):
        """End to end for #629: a real recorded denoise entry reaches
        the VL review assembly, which must present its NO_PROMPT text —
        never the composed words no model saw, under a template line
        claiming they were sent."""
        self._run("workflow:scunet-denoise")
        case = self.cases["workflow:scunet-denoise"]
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        text = review_mod.assemble_prompt(case, entry, [], result_count=1)
        self.assertIn(review_mod.NO_PROMPT, text)
        self.assertNotIn("This object, centered, three-quarter view", text)
        self.assertNotIn("One object, centered, plain background", text)

    def test_failing_case_keeps_what_it_was_given(self):
        # The fake's output does not follow the guide, so the guide judge
        # fails the run — and the failing run's guide is kept with it.
        outcome = self._run("workflow:guide-redraw")
        self.assertEqual(outcome["results"][0]["verdict"], "fail", outcome["results"][0])
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:guide-redraw"]
        self.assertEqual([(r["role"], r["name"]) for r in entry["fail_inputs"]],
                         [("The guide it had to follow", "guide.png")])
        self.assertIsNotNone(artifacts_mod.locate(entry["fail_inputs"][0], self.ledger_file))

    def test_wang_case_records_what_its_setups_made(self):
        self._run("action:wang")
        entry = ledger_mod.load(self.ledger_file)["cases"]["action:wang"]
        self.assertTrue(entry["inputs"], entry)
        self.assertTrue(all(r["role"] == "Made by a setup job, then fed to this action"
                            for r in entry["inputs"]))
        for ref in entry["inputs"]:
            self.assertIsNotNone(artifacts_mod.locate(ref, self.ledger_file))
    def test_picture_operation_cases_pass(self):
        """The picture-operation cases end to end against the fake: the
        handlers are programmatic, so each runs for real in process and
        is judged on its own effect — the seeded fixture in, the known
        property out."""
        ids = ("action:pixel", "action:frame", "action:majority-vote", "action:palette-snap",
               "action:unfake", "action:lone-cleanup", "action:outline", "action:shade-steps",
               "action:normal-map", "action:correct", "action:proportion")
        outcome = runner_mod.run_cases([self.cases[i] for i in ids], client=self.fake,
                                       ledger_file=self.ledger_file, wait_s=0,
                                       progress=lambda s: None, scratch_base=self.base / "run")
        for row in outcome["results"]:
            self.assertEqual(row["verdict"], "pass", row)

    def test_variant_action_case_recolours_the_card(self):
        """The variant case end to end: steered to the SD repaint
        workflow, the colour change is made exactly — the fake is never
        queued a graph — the card judge passes it with the change
        named, and the recorded request carries the run's own note
        that no model ran."""
        outcome = self._run("action:variant")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertEqual(self.fake.queued, [])
        entry = ledger_mod.load(self.ledger_file)["cases"]["action:variant"]
        self.assertEqual(entry["request"]["workflow"], "sdxl-edit")
        self.assertIn("without a model run", entry["request"]["note"])

    def test_skipped_case_is_reported_not_recorded(self):
        # No workflow case is skip-declared any more, so the test declares one
        # on the spot: a skipped case is reported as skipped and the ledger
        # gains no entry for it.
        self.cases["workflow:qwen-bf16"].skip = "declared untested, for this test"
        outcome = self._run("workflow:qwen-bf16")
        self.assertEqual(outcome["results"][0]["verdict"], "skipped")
        self.assertFalse(self.ledger_file.is_file())

    def test_run_keeps_outputs_and_the_entry_references_them(self):
        """The scratch game is rebuilt by the next sweep, so the run copies
        what it judged into the kept store beside the ledger, and the entry
        points at the copies."""
        outcome = self._run("workflow:qwen-int8")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        refs = row["artifacts"]
        self.assertEqual(len(refs), 1, refs)
        self.assertEqual(refs[0]["kind"], "image")
        kept = self.base / refs[0]["path"]
        self.assertTrue(kept.is_file(), refs)
        self.assertEqual(artifacts_mod.locate(refs[0], self.ledger_file), kept)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["artifacts"], refs)

    def test_workflow_case_records_what_was_asked(self):
        """The entry carries the request that was sent — the composed prompt
        from the run's own Plan — and it is the prompt inside the graph the
        fake server was actually given, not a recipe read back afterwards."""
        outcome = self._run("workflow:qwen-int8")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        doc = ledger_mod.load(self.ledger_file)
        req = doc["cases"]["workflow:qwen-int8"]["request"]
        self.assertTrue(req["prompt"])
        sent = json.dumps(self.fake.queued)
        self.assertIn(req["prompt"], sent)
        if req["negative"]:
            self.assertIn(req["negative"], sent)
        self.assertEqual(req["seed"], cases_mod.SEED)
        self.assertEqual(req["workflow"], "qwen-int8")
        self.assertTrue(req["models"])
        self.assertIsNone(doc["cases"]["workflow:qwen-int8"]["fail_request"])

    def test_tile_action_records_what_was_asked(self):
        """An action case records the handler-composed prompt from the job
        result's used entries — again, the text inside the submitted graph.
        The ask names the material being made: the tile action composes
        its prompt with the tiles table's name for the piece in it."""
        outcome = self._run("action:tile")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        doc = ledger_mod.load(self.ledger_file)
        req = doc["cases"]["action:tile"]["request"]
        self.assertEqual(req["action"], "tile")
        self.assertTrue(req["prompt"])
        self.assertIn(req["prompt"], json.dumps(self.fake.queued))
        self.assertEqual(req["workflow"], "tile-seamless")
        self.assertIn("smoke grass", req["prompt"])

    def test_generate_action_records_the_composed_prompt(self):
        """The generate handler composes the prompt from the recipe, the
        style lock and the subject's fields: the record is that composed
        text — the words inside the submitted graph — not the recipe."""
        outcome = self._run("action:generate")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        doc = ledger_mod.load(self.ledger_file)
        req = doc["cases"]["action:generate"]["request"]
        self.assertEqual(req["action"], "generate")
        self.assertIn(req["prompt"], json.dumps(self.fake.queued))
        # The case declaration names the canonical object in the subject's
        # Look, and that — not the step fill's "Look sample" — is composed in.
        self.assertIn("red glass potion bottle", req["prompt"])
        self.assertNotIn("Look sample", req["prompt"])

    def test_wang_action_records_its_setup_requests(self):
        """A case with setup jobs records those requests too: the body's
        input picture and the Wang materials are part of what was asked."""
        outcome = self._run("action:wang")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        doc = ledger_mod.load(self.ledger_file)
        req = doc["cases"]["action:wang"]["request"]
        self.assertEqual(req["action"], "wang")
        self.assertTrue(req["prompt"])
        self.assertEqual(len(req["setups"]), 2)
        self.assertTrue(all(s["prompt"] for s in req["setups"]))
        # The two setup tiles are made from different asks: each names its
        # own material, so grass and stone cannot come out the same tile.
        self.assertIn("smoke grass", req["setups"][0]["prompt"])
        self.assertIn("smoke stone", req["setups"][1]["prompt"])

    def test_sound_action_case_runs_unjudged(self):
        """The sound action's own case: the handler runs the audio workflow
        through the studio the way a person drives it and registers the
        file that comes back. The audio judge proves the wiring and that
        the file is a real, content-bearing sound (issue #923: it
        decodes, runs the asked length, sounds, and is no test tone) —
        the verdict is unjudged by design, never dressed up as a pass —
        and the recorded request is the sheet's description, the words
        inside the submitted graph."""
        outcome = self._run("action:sound")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "unjudged", row)
        self.assertGreater(row["measurements"].get("bytes", 0), 512)
        refs = row["artifacts"]
        self.assertEqual([r["kind"] for r in refs], ["sound"], refs)
        doc = ledger_mod.load(self.ledger_file)
        entry = doc["cases"]["action:sound"]
        self.assertEqual(entry["verdict"], "unjudged")
        self.assertIsNone(entry["fail_request"])
        req = entry["request"]
        self.assertEqual(req["action"], "sound")
        self.assertEqual(req["args"].get("cue"), "door")
        self.assertIn("wooden door creak", req["prompt"])
        self.assertIn(req["prompt"], json.dumps(self.fake.queued))
        self.assertEqual(req["workflow"], "stable-audio-3")
        # #610: the recorded request carries the cue's length — the sound
        # action's declared default (2 seconds, the workflow case's length),
        # not the graph's saved default that stretched this cue to ~8 s.
        self.assertEqual(req["settings"].get("seconds"), 2.0)

    def test_preview_action_case_passes(self):
        """The preview action's own case: the walk to the export step makes
        the item's pictures and approves them, the preview pairs the newer
        against the one before it, and the judge reads the sheet as exactly
        that pair's montage."""
        outcome = self._run("action:preview")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertIn("cell", row["measurements"])
        self.assertEqual([r["kind"] for r in row["artifacts"]], ["image"], row["artifacts"])
        doc = ledger_mod.load(self.ledger_file)
        entry = doc["cases"]["action:preview"]
        self.assertEqual(entry["verdict"], "pass")
        self.assertEqual(entry["request"]["action"], "preview")

    def test_flatanim_action_case_passes(self):
        """The flatanim handler's own case: its strip ask is exercised end
        to end (key picture approved by the setup, strip drawn, sliced,
        sheet judged as the packed sheet it is — against the strip spec
        the handler recorded, with the anim judge over its frames)."""
        outcome = self._run("action:flatanim")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        # The setup's key picture is a no-size generate, so it is made at
        # Klein's native pool (#616) and the handler scales it to its own
        # 512 cap — the cell is 512, not the saved latent's old 256.
        self.assertEqual(row["measurements"]["sheet_cell"], [512, 512])
        self.assertEqual(row["measurements"]["frames"], 4)
        req = row["request"]
        self.assertEqual(req["action"], "flatanim")
        # The recorded ask is the handler's strip composition: the
        # subject's words first, then the strip shape Batch 6 settled.
        self.assertIn("glowing blue sparks", req["prompt"])
        self.assertIn("one horizontal strip of 4 animation frames", req["prompt"])

    def test_smooth_case_gets_past_the_views_refusal(self):
        """The starter body recipe carries a `views:` block, so the smooth
        case no longer dies on "this recipe has no views" — it runs into
        the handler. The measure gates it used to die on next are read
        correctly now (the gates take the form's picked names and bands),
        and the case declares sane ranges of its own rather than the
        sample fill's exactly-1 pin, so the recorded problem must be
        neither refusal: what remains is downstream of both — the
        handler's own checks."""
        outcome = self._run("action:smooth")
        row = outcome["results"][0]
        text = " ".join(row.get("problems") or [])
        self.assertNotIn("no views", text, row)
        self.assertNotIn("measures[0] needs an id", text, row)

    def test_i2v_case_walks_past_the_measure_gates(self):
        """The i2v case's walk crosses the body step the way a person does
        (the runner builds and approves the mesh a mesh-needing step
        finishes on), so it reaches the body build rather than dying on
        the walk — and the build reads the scratch subject's measures
        instead of refusing them: the recorded problem is neither
        "approve the 3D model first" nor the gates' old refusal. (In this
        fake the build still keeps no mesh — the fake mesh is a flat
        strip whose side view has nothing to measure, so the walk's
        build is refused there. The sample-filled bands it is judged
        against are real ranges now, not the exactly-1 pin they were.)"""
        outcome = self._run("action:i2v")
        row = outcome["results"][0]
        text = " ".join(row.get("problems") or [])
        self.assertNotIn("Approve the 3D model first", text, row)
        self.assertNotIn("measures[0] needs an id", text, row)

    def test_the_failing_runs_request_is_kept_until_a_pass(self):
        """fail_request follows the failing outputs' rule: a fail sets it,
        a run that judges nothing leaves it, a pass clears it."""
        from unittest import mock

        case = self.cases["workflow:qwen-int8"]

        def fake_run(verdict, prompt):
            return ({"verdict": verdict, "measurements": {}, "problems": [], "notProven": [],
                     "request": {"prompt": prompt, "negative": None, "seed": 1, "size": None,
                                 "workflow": "qwen-int8", "models": [], "settings": {}}}, [])

        with mock.patch.object(runner_mod, "_run_workflow_case",
                               side_effect=lambda *a, **kw: fake_run("fail", "first ask")):
            runner_mod.run_cases([case], client=self.fake, ledger_file=self.ledger_file,
                                 wait_s=0, progress=lambda s: None, scratch_base=self.base / "run")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["fail_request"]["prompt"], "first ask")
        with mock.patch.object(runner_mod, "_run_workflow_case",
                               side_effect=lambda *a, **kw: fake_run("unjudged", "second ask")):
            runner_mod.run_cases([case], client=self.fake, ledger_file=self.ledger_file,
                                 wait_s=0, progress=lambda s: None, scratch_base=self.base / "run")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["request"]["prompt"], "second ask")
        self.assertEqual(entry["fail_request"]["prompt"], "first ask")
        with mock.patch.object(runner_mod, "_run_workflow_case",
                               side_effect=lambda *a, **kw: fake_run("pass", "third ask")):
            runner_mod.run_cases([case], client=self.fake, ledger_file=self.ledger_file,
                                 wait_s=0, progress=lambda s: None, scratch_base=self.base / "run")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertIsNone(entry["fail_request"])

    def test_a_prompt_redo_records_the_prompt_and_clears_the_state(self):
        """The redo loop closes: an entry recorded without a request reads
        no-prompt and is selected; after the case runs again (recording its
        request this time) the state is a plain pass."""
        case = self.cases["workflow:qwen-int8"]
        ledger_mod.record(case.id, {"at": "2026-12-07T00:00:00-06:00", "verdict": "pass",
                                    "fingerprint": case.fingerprint, "seconds": 1.0,
                                    "vram_mib": None, "measurements": {}, "problems": [],
                                    "notProven": []}, self.ledger_file)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(coverage_mod.case_state(case, doc), "no-prompt")
        self.assertIn(case, select([case], doc))
        outcome = self._run("workflow:qwen-int8")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(doc["cases"][case.id]["request"]["prompt"])
        self.assertEqual(coverage_mod.case_state(case, doc), "pass")

    def test_tile_action_keeps_its_tile(self):
        outcome = self._run("action:tile")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertTrue(row["artifacts"], row)
        self.assertTrue((self.base / row["artifacts"][0]["path"]).is_file())

    def test_back_to_back_calls_rebuild_the_scratch_game(self):
        """The watch calls run_cases once per case, and every call rebuilds
        the scratch game — the second call must survive the first call's
        studio having held the scratch store open (on Windows an open
        SQLite file cannot be deleted; run_cases closes the store)."""
        first = self._run("action:tile")
        self.assertEqual(first["results"][0]["verdict"], "pass", first)
        second = self._run("action:tile")
        self.assertEqual(second["results"][0]["verdict"], "pass", second)

    def test_scratch_game_held_by_another_process_is_plain_words(self):
        """Issue #619: a second DepthDriver process (the resident watcher
        mid-pass) holds the scratch game's store, so the delete cannot
        happen — the setup must say so in plain words (SmokeError) instead
        of dying with a raw PermissionError traceback. The lock itself
        cannot be reproduced portably (an open file blocks deletion only
        on Windows), so the delete is made to fail the way it fails there."""
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            dest = base / "game"
            (dest / "depthdriver").mkdir(parents=True)
            locked = dest / "depthdriver" / "subjects.sqlite"
            locked.write_bytes(b"held")
            failure = PermissionError(32, "The process cannot access the file "
                                          "because it is being used by another process",
                                      str(locked))
            with mock.patch.object(runner_mod, "_DELETE_ATTEMPTS", 2), \
                    mock.patch.object(runner_mod, "_DELETE_WAIT_S", 0), \
                    mock.patch.object(runner_mod.shutil, "rmtree", side_effect=failure):
                with self.assertRaises(runner_mod.SmokeError) as caught:
                    runner_mod.scratch_game(base)
            words = str(caught.exception)
            self.assertIn("in use", words)
            self.assertIn(str(locked), words)
            self.assertIn("another DepthDriver process", words)

    def test_scratch_game_names_the_resident_watcher(self):
        """When the holder is the resident watcher — the #619 case — the
        plain words name it, from the watch's own lock record: its pid and
        the case it is working on."""
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            base = home / "smoke-run"
            dest = base / "game"
            dest.mkdir(parents=True)
            locked = dest / "depthdriver" / "subjects.sqlite"
            failure = PermissionError(32, "The process cannot access the file "
                                          "because it is being used by another process",
                                      str(locked))
            live = {"pid": 4242, "started": "2026-12-09T01:00:00-06:00",
                    "activity": {"kind": "running", "case": "workflow:sdxl"}}
            with mock.patch.object(ledger_mod, "ledger_path",
                                   return_value=home / "smoke-ledger.json"), \
                    mock.patch.object(watch_mod, "status", return_value=live), \
                    mock.patch.object(runner_mod, "_DELETE_ATTEMPTS", 1), \
                    mock.patch.object(runner_mod.shutil, "rmtree", side_effect=failure):
                with self.assertRaises(runner_mod.SmokeError) as caught:
                    runner_mod.scratch_game(base)
            words = str(caught.exception)
            self.assertIn("the smoke watcher is running (pid 4242", words)
            self.assertIn("running workflow:sdxl now", words)

    def test_scratch_game_survives_a_holder_on_its_way_out(self):
        """A holder that lets go while the delete retries — a store mid-
        close — costs a retry, not the run: the scratch game still builds."""
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            dest = base / "game"
            dest.mkdir(parents=True)
            (dest / "stale.txt").write_text("the old scratch game", encoding="utf-8")
            real_rmtree = runner_mod.shutil.rmtree
            attempts = []

            def flaky(path, *args, **kwargs):
                attempts.append(path)
                if len(attempts) == 1:
                    raise PermissionError(32, "The process cannot access the file "
                                              "because it is being used by another process",
                                          str(dest / "depthdriver" / "subjects.sqlite"))
                return real_rmtree(path, *args, **kwargs)

            with mock.patch.object(runner_mod, "_DELETE_WAIT_S", 0), \
                    mock.patch.object(runner_mod.shutil, "rmtree", side_effect=flaky):
                game = runner_mod.scratch_game(base)
            self.assertEqual(len(attempts), 2)
            self.assertTrue((dest / "depthdriver.toml").is_file())
            self.assertFalse((dest / "stale.txt").exists())
            self.assertFalse(game.problems)

    # ---- the #391 wave's runs -------------------------------------------------

    def test_ingest_case_passes(self):
        """Ingest is programmatic: the card goes in as the outside sheet
        and comes back sliced and packed, judged as the card it was."""
        outcome = self._run("action:ingest")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_overlay_case_passes(self):
        """Overlay's plain path runs for real in process: the setup's
        approved picture is fitted and placed for the four facings."""
        outcome = self._run("action:overlay")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_mesh_case_passes(self):
        """The mesh checker on the strip fixture — the mesh built to
        pass the mesh checks — with no measures listed on its step."""
        outcome = self._run("action:mesh")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertEqual(row["measurements"]["pieces"], 1)

    def test_rig_case_passes_on_its_report(self):
        """The probe runs for real and reports; whatever it reports
        about this machine, a completed report is the case passing.
        The case's subject has no kept body, so the build leg reports
        that state and the verdict records it."""
        outcome = self._run("action:rig")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertIn(row["measurements"]["status"], ("ready", "blocked"))
        self.assertEqual(row["measurements"]["build"], "no body")

    def test_rig_pipeline_case_walks_to_the_body_build(self):
        """The pipeline rig case sits on the character's animation step,
        and the walk there crosses the body step — which finishes on a
        built mesh. Against the fake that build is refused, the same
        known limit the animation family's walk records, so the case
        stops at the walk's build, downstream of its declaration, the
        step walk and every refusal on the way in. Its judged run is
        the live sweep's to make, where the walk's body is real and
        the rig builds from it."""
        outcome = self._run("action:rig@character/animation")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        text = " ".join(row.get("problems") or [])
        self.assertIn("the body job ended failed", text, row)
        self.assertNotIn("no step called", text, row)
        self.assertNotIn("is not an action on", text, row)

    def test_animation_family_walks_to_the_body_build(self):
        """Animate, keyframes and sheet sit on the character's animation
        step, and the walk there crosses the body step — which finishes
        on a built mesh. Against the fake that build is refused (the
        fake's meshes are fixtures the body gates cannot measure — the
        same known limit the i2v case's walk records), so all three
        cases stop at the walk's build, downstream of their
        declarations, the step walk and every refusal on the way in.
        Their judged runs are the live sweep's to make: the animation
        path itself was live-proven in Batch 6, and the studio tests
        prove the handlers with Blender faked."""
        for cid in ("action:animate", "action:keyframes", "action:sheet"):
            outcome = self._run(cid)
            row = outcome["results"][0]
            self.assertEqual(row["verdict"], "fail", row)
            text = " ".join(row.get("problems") or [])
            self.assertIn("the body job ended failed", text, row)
            self.assertNotIn("no step called", text, row)
            self.assertNotIn("is not an action on", text, row)

    def test_a_failed_jobs_reason_reaches_the_case_entry(self):
        """Issue #462's planted failure: the body build the animation
        walk crosses fails against the fake (its meshes cannot pass
        the body gates), and the case entry must carry the job's own
        reason — the words the build itself gave — not the bare
        'no reason given' the sweep recorded when the reason still
        died with the job record in the scratch game."""
        outcome = self._run("action:animate")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        text = " ".join(row.get("problems") or [])
        self.assertIn("the body job ended failed: ", text, row)
        self.assertNotIn("no reason given", text, row)
        reason = text.split("the body job ended failed: ", 1)[1].strip()
        self.assertTrue(reason, row)
        entry = ledger_mod.load(self.ledger_file)["cases"]["action:animate"]
        self.assertIn(reason, " ".join(entry.get("problems") or []), entry)

    def test_export_case_passes(self):
        """The walk finishes the item's earlier steps — the export's own
        gate — so the send runs and the written document is judged."""
        outcome = self._run("action:export")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        entry = ledger_mod.load(self.ledger_file)["cases"]["action:export"]
        self.assertTrue(entry["artifacts"], entry)

    def test_review_family_cases_pass_with_a_fake_asker(self):
        """Review, tune and reference run through the vision driver, so
        the fake here is the asker: it answers exactly the checks each
        ask names, all passing (the silhouette is drawn to pass the
        isolated checklist), and describes the reference in the
        describe reply's own shape. The cases then prove the studio
        jobs' wiring — the review is answered and written, the tune
        loop passes its picture on the first review, the description
        lands on the subject's record."""
        import re
        from unittest import mock

        from depthdriver.drivers import review as review_driver

        def fake_asker(game, *, client=None, workflow=None, timeout=480, key="checks",
                       cancelled=None):
            def ask(picture, text):
                if key == "":
                    return json.dumps({
                        "description": "A standing figure on a flat magenta field.",
                        "body": ["full body, facing the camera"], "traits": []})
                ids = re.findall(r"^- ([a-z_]+): Fail if:", text, re.M)
                return json.dumps({"verdict": "pass", "checks": [
                    {"id": i, "pass": True, "reason": "seen"} for i in ids]})
            return ask

        with mock.patch.object(review_driver, "comfy_asker", fake_asker):
            outcome = runner_mod.run_cases(
                [self.cases[i] for i in ("action:review", "action:tune", "action:reference")],
                client=self.fake, ledger_file=self.ledger_file, wait_s=0,
                progress=lambda s: None, scratch_base=self.base / "run")
        for row in outcome["results"]:
            self.assertEqual(row["verdict"], "pass", row)
        tune = ledger_mod.load(self.ledger_file)["cases"]["action:tune"]
        self.assertEqual(tune["measurements"]["turns"], 0)

    def test_building_views_territory_case_passes(self):
        """The judged run makes the hall from the setup's approved
        outside picture — the linked set the views step exists for."""
        outcome = self._run("action:generate@building/views")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_panels_territory_case_passes(self):
        """The story-scene's first case: the setup makes the plain
        panel, the judged run makes the slot panel's behind layer."""
        outcome = self._run("action:generate@story-scene/panels")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_body_territory_cases_reach_their_builds(self):
        """The four body territories run their own types' steps: against
        the fake each stops downstream of its wiring — the build's own
        refusal on the fake mesh, like the character body case — never
        on a missing step, an unoffered action or the gates' reading."""
        for cid in ("action:body@npc/body", "action:body@enemy/model",
                    "action:body@sub-boss/model", "action:body@boss/model"):
            outcome = self._run(cid)
            row = outcome["results"][0]
            text = " ".join(row.get("problems") or [])
            self.assertNotIn("no step called", text, row)
            self.assertNotIn("is not an action on", text, row)
            self.assertNotIn("measures[0] needs an id", text, row)
            self.assertNotIn("Approve a front picture first", text, row)

    def test_smooth_territory_cases_get_past_the_views_refusal(self):
        """Every body type's recipe carries the views block smooth
        reads (PR #343), so the territory cases run into their
        handlers the way the character case does."""
        for cid in ("action:smooth@npc/body", "action:smooth@enemy/model",
                    "action:smooth@sub-boss/model", "action:smooth@boss/model"):
            outcome = self._run(cid)
            row = outcome["results"][0]
            text = " ".join(row.get("problems") or [])
            self.assertNotIn("no views", text, row)
            self.assertNotIn("measures[0] needs an id", text, row)
            self.assertNotIn("no step called", text, row)

    def test_edit_case_chains_its_body_build(self):
        """Edit's case builds the mesh it refines (issue #388): the
        declaration feeds no fixture — its setup generates the front
        picture, approves it as the front view, builds the body and
        approves the kept mesh, and the judged run names neither
        picture nor mesh, so the handler refines the build's mesh
        through its own picks. Against the fake the build is what
        stops the case: the fake mesh fails the declared gates, so
        the body job ends failed on its own judging — the body case's
        own stop, downstream of the generation, the approval and the
        build dispatch, never a refusal on the way in. The live run
        refines the real build the same chain produces."""
        case = self.cases["action:edit"]
        self.assertEqual(case.run["inputs"], {}, case.run)
        self.assertEqual([(s["run"], s.get("approve")) for s in case.run["setup"]],
                         [("generate", "front"), ("body", True)], case.run)
        outcome = self._run("action:edit")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        text = " ".join(row.get("problems") or [])
        self.assertIn("the body job ended failed", text, row)
        self.assertNotIn("Approve a front picture first", text, row)
        self.assertNotIn("no 3D model to change yet", text, row)
        self.assertNotIn("no whole-body picture", text, row)
        self.assertNotIn("no step called", text, row)
        self.assertNotIn("is not an action on", text, row)

    def test_guide_redraw_case_reaches_its_handler(self):
        """Against the fake the kept drawing does not hold the guide
        (the fake draws a periodic pattern), so — like its workflow
        case — the action case fails on the guide judge, downstream
        of the wiring: the recorded problem is the guide reading, not
        a refusal on the way in."""
        outcome = self._run("action:guide-redraw")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        text = " ".join(row.get("problems") or [])
        self.assertNotIn("pick the guide render", text, row)

class ArtifactTests(TempDirCase):
    """The kept store's retention rule: latest is replaced by every run that
    made something; a failing run's outputs are kept until a pass supersedes
    them; a run that made nothing replaces nothing."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)
        self.ledger_file = self.dir / "smoke.json"
        self.src = self.dir / "src"
        self.src.mkdir()

    def _made(self, name: str, text: str = "x") -> Path:
        p = self.src / name
        p.write_text(text, encoding="utf-8")
        return p

    def _keep(self, verdict: str, files, prev=None, at: str = "2026-12-07T05:00:00-06:00"):
        return artifacts_mod.keep("workflow:demo", files, verdict, prev,
                                  at=at, ledger_file=self.ledger_file)

    def _slot(self, slot: str) -> list[str]:
        d = self.dir / "smoke-artifacts" / "workflow--demo" / slot
        return sorted(p.name for p in d.iterdir()) if d.is_dir() else []

    def test_refs_are_relative_and_typed(self):
        fields = self._keep("pass", [self._made("a.png"), self._made("b.glb"), self._made("c.txt")])
        by_name = {r["name"]: r for r in fields["artifacts"]}
        self.assertEqual(by_name["a.png"]["kind"], "image")
        self.assertEqual(by_name["b.glb"]["kind"], "mesh")
        self.assertEqual(by_name["c.txt"]["kind"], "text")
        self.assertEqual(by_name["a.png"]["path"], "smoke-artifacts/workflow--demo/latest/a.png")
        self.assertEqual(by_name["a.png"]["slot"], "latest")
        self.assertTrue(artifacts_mod.file_url(by_name["a.png"]).startswith("/api/studio/smoke-file?"))
        self.assertEqual(fields["fail_artifacts"], [])
        self.assertIsNone(fields["fail_at"])

    def test_latest_is_replaced_not_accumulated(self):
        self._keep("pass", [self._made("one.png")])
        self._keep("pass", [self._made("two.png")])
        self.assertEqual(self._slot("latest"), ["two.png"])

    def test_failing_run_is_kept_until_a_pass_supersedes_it(self):
        failed = self._keep("fail", [self._made("bad.png")], at="2026-12-07T05:00:00-06:00")
        self.assertEqual([r["name"] for r in failed["fail_artifacts"]], ["bad.png"])
        self.assertEqual(failed["fail_at"], "2026-12-07T05:00:00-06:00")
        self.assertEqual(self._slot("failing"), ["bad.png"])
        # An unjudged run does not supersede the failure: it is carried.
        unjudged = self._keep("unjudged", [self._made("sound.wav")], prev=failed,
                              at="2026-12-07T06:00:00-06:00")
        self.assertEqual(unjudged["fail_artifacts"], failed["fail_artifacts"])
        self.assertEqual(self._slot("failing"), ["bad.png"])
        # A newer failure replaces the kept one.
        failed2 = self._keep("fail", [self._made("worse.png")], prev=unjudged,
                             at="2026-12-07T07:00:00-06:00")
        self.assertEqual([r["name"] for r in failed2["fail_artifacts"]], ["worse.png"])
        self.assertEqual(self._slot("failing"), ["worse.png"])
        # A pass supersedes: the kept failure goes away.
        passed = self._keep("pass", [self._made("good.png")], prev=failed2,
                            at="2026-12-07T08:00:00-06:00")
        self.assertEqual(passed["fail_artifacts"], [])
        self.assertIsNone(passed["fail_at"])
        self.assertEqual(self._slot("failing"), [])

    def test_a_run_that_made_nothing_replaces_nothing(self):
        failed = self._keep("fail", [self._made("bad.png")])
        crashed = self._keep("fail", [], prev=failed, at="2026-12-07T09:00:00-06:00")
        self.assertEqual(crashed["artifacts"], [])
        self.assertEqual(crashed["fail_artifacts"], failed["fail_artifacts"])
        self.assertEqual(self._slot("latest"), ["bad.png"])
        self.assertEqual(self._slot("failing"), ["bad.png"])

    def test_missing_kept_file_degrades_to_none(self):
        fields = self._keep("pass", [self._made("a.png")])
        ref = fields["artifacts"][0]
        self.assertIsNotNone(artifacts_mod.locate(ref, self.ledger_file))
        (self.dir / ref["path"]).unlink()
        self.assertIsNone(artifacts_mod.locate(ref, self.ledger_file))

    def test_resolve_serves_only_kept_files(self):
        self._keep("pass", [self._made("a.png")])
        got = artifacts_mod.resolve("workflow--demo", "latest", "a.png", self.ledger_file)
        self.assertEqual(got.name, "a.png")
        for key, slot, name in (("workflow--demo", "sideways", "a.png"),
                                ("workflow--demo", "latest", "../smoke.json"),
                                ("workflow--demo", "latest", "missing.png"),
                                ("..--..", "latest", "a.png")):
            with self.assertRaises(ValueError, msg=(key, slot, name)):
                artifacts_mod.resolve(key, slot, name, self.ledger_file)

    def test_resolve_refuses_a_key_that_steps_out_of_the_store(self):
        # A file sitting in a slot-named folder OUTSIDE the kept store is
        # not the store's to serve, however the key that reaches it is
        # spelled — relative steps, a separator, or an absolute path (a
        # Path division honours an absolute right side by discarding the
        # store root). The key arrives as a query parameter, so this is
        # the caller's spelling to refuse, not a missing file to report.
        outside = self.dir / "outside" / "latest"
        outside.mkdir(parents=True)
        (outside / "a.png").write_bytes(b"not kept")
        for key in ("../outside", "..", ".", "a/b", str(self.dir / "outside")):
            with self.assertRaises(ValueError, msg=key):
                artifacts_mod.resolve(key, "latest", "a.png", self.ledger_file)

    def test_preview_cache_path_refuses_parts_that_step_out(self):
        # The preview path is written to: its parts get the same refusal
        # as the read path's, so a bad key cannot put a built preview
        # outside the store either.
        for key, slot, name in (("../outside", "latest", "a.png"),
                                ("workflow--demo", "sideways", "a.png"),
                                ("workflow--demo", "latest", "../a.png")):
            with self.assertRaises(ValueError, msg=(key, slot, name)):
                artifacts_mod.preview_cache_path(key, slot, name, "fp123", self.ledger_file)
        good = artifacts_mod.preview_cache_path("workflow--demo", "latest", "a.png",
                                                "fp123", self.ledger_file)
        self.assertEqual(good.name, "a.fp123.glb")
        self.assertIn(artifacts_mod.root(self.ledger_file), good.parents)

    def _keep_inputs(self, verdict, labelled, prev=None):
        return artifacts_mod.keep_inputs("workflow:demo", labelled, verdict, prev,
                                         ledger_file=self.ledger_file)

    def test_input_refs_carry_their_role_and_resolve(self):
        fields = self._keep_inputs("pass", [("The test card", self._made("card.png")),
                                            ("The mask", self._made("mask.png"))])
        by_name = {r["name"]: r for r in fields["inputs"]}
        self.assertEqual(by_name["card.png"]["role"], "The test card")
        self.assertEqual(by_name["card.png"]["kind"], "image")
        self.assertEqual(by_name["card.png"]["slot"], "inputs")
        self.assertEqual(by_name["card.png"]["path"],
                         "smoke-artifacts/workflow--demo/inputs/card.png")
        self.assertTrue(artifacts_mod.file_url(by_name["mask.png"]).startswith("/api/studio/smoke-file?"))
        got = artifacts_mod.resolve("workflow--demo", "inputs", "card.png", self.ledger_file)
        self.assertEqual(got.name, "card.png")
        self.assertEqual(fields["fail_inputs"], [])

    def test_inputs_follow_the_output_retention_rule(self):
        card = [("The test card", self._made("card.png"))]
        failed = self._keep_inputs("fail", card)
        self.assertEqual([r["name"] for r in failed["fail_inputs"]], ["card.png"])
        self.assertEqual(self._slot("failing-inputs"), ["card.png"])
        # An unjudged run replaces the latest inputs but leaves the kept
        # failing ones in place.
        unjudged = self._keep_inputs("unjudged", [("The guide it had to follow",
                                                   self._made("guide.png"))], prev=failed)
        self.assertEqual([r["name"] for r in unjudged["inputs"]], ["guide.png"])
        self.assertEqual(unjudged["fail_inputs"], failed["fail_inputs"])
        self.assertEqual(self._slot("inputs"), ["guide.png"])
        self.assertEqual(self._slot("failing-inputs"), ["card.png"])
        # A pass supersedes: the kept failing inputs go away.
        passed = self._keep_inputs("pass", card, prev=unjudged)
        self.assertEqual(passed["fail_inputs"], [])
        self.assertEqual(self._slot("failing-inputs"), [])

    def test_interrupted_run_carries_inputs_and_fed_nothing_records_empty(self):
        first = self._keep_inputs("pass", [("The test card", self._made("card.png"))])
        carried = self._keep_inputs("interrupted", None, prev=first)
        self.assertEqual(carried["inputs"], first["inputs"])
        self.assertEqual(carried["fail_inputs"], first["fail_inputs"])
        self.assertEqual(self._slot("inputs"), ["card.png"])
        # A run that was fed nothing records an empty list — a recorded
        # fact, not a missing record — and the old copies go.
        empty = self._keep_inputs("pass", [], prev=carried)
        self.assertEqual(empty["inputs"], [])
        self.assertEqual(self._slot("inputs"), [])

    def test_a_fail_fed_nothing_keeps_the_previous_failing_inputs(self):
        card = [("The test card", self._made("card.png"))]
        failed = self._keep_inputs("fail", card)
        again = self._keep_inputs("fail", [], prev=failed)
        self.assertEqual(again["fail_inputs"], failed["fail_inputs"])
        self.assertEqual(self._slot("failing-inputs"), ["card.png"])
        # The latest-inputs rule is separate: fed nothing records an empty list.
        self.assertEqual(again["inputs"], [])
        self.assertEqual(self._slot("inputs"), [])


class WatchFakeComfy(FakeComfy):
    """FakeComfy plus the queue and history a watcher reads, and a wait in
    the real client's shape: it polls `cancelled`, and a True answer
    interrupts the running prompt — always the watch's own, never the
    foreign one — and raises ComfyCancelled. Foreign work the test parks
    in the pending queue 'runs' (moves to history) whenever none of the
    watch's prompts is running, the way the real queue drains behind us."""

    def __init__(self, mesh_path: Path):
        super().__init__(mesh_path)
        self.running_own: str | None = None
        self.foreign_pending: list[str] = []
        self.history: set[str] = set()
        self.interrupted: list[str] = []
        self.freed = 0
        self.first_queue_at: float | None = None
        self.clock = None  # the test's fake clock, for first_queue_at
        self.on_wait_poll = None  # callable(fake, prompt_id, poll_no): the scenario script

    def queue(self, graph):
        pid = super().queue(graph)
        self.running_own = pid
        if self.first_queue_at is None and self.clock is not None:
            self.first_queue_at = self.clock()
        return pid

    def queue_ids(self):
        if self.foreign_pending and self.running_own is None:
            self.history.update(self.foreign_pending)
            self.foreign_pending = []
        running = [self.running_own] if self.running_own else []
        return running, list(self.foreign_pending)

    def history_ids(self, limit=100):
        return set(self.history)

    def queue_depth(self):
        running, pending = self.queue_ids()
        return len(running) + len(pending)

    def wait(self, prompt_id, timeout=1200, poll=5, cancelled=None):
        n = 0
        while True:
            n += 1
            if self.on_wait_poll is not None:
                self.on_wait_poll(self, prompt_id, n)
            if cancelled is not None and cancelled():
                self.interrupted.append(self.running_own)
                self.running_own = None
                self.history.add(prompt_id)
                raise ComfyCancelled("Cancelled")
            if n >= 2:
                break
        self.history.add(prompt_id)
        self.running_own = None
        return {"prompt_id": prompt_id, "outputs": {}}

    def free(self):
        self.freed += 1


class FakeClock:
    """A clock the test advances by sleeping; scheduled events fire as
    their time passes, so a scenario can land foreign work mid-gate."""

    def __init__(self):
        self.now = 0.0
        self.events: list[tuple[float, object]] = []

    def __call__(self) -> float:
        return self.now

    def at(self, when: float, fn) -> None:
        self.events.append((when, fn))

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        due = [e for e in self.events if e[0] <= self.now]
        self.events = [e for e in self.events if e[0] > self.now]
        for _when, fn in due:
            fn()


class WatchTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)
        made = fixtures.build(self.base / "fx")
        self.fake = WatchFakeComfy(made["mesh"])
        self.clock = FakeClock()
        self.fake.clock = self.clock
        self.ledger_file = self.base / "smoke.json"
        self.lines: list[str] = []
        self.watcher = None

    def _progress(self, line: str) -> None:
        self.lines.append(line)

    def _make_watcher(self, **kw) -> watch_mod.Watcher:
        kw.setdefault("idle_seconds", 10)
        kw.setdefault("poll_seconds", 5)
        kw.setdefault("recheck_seconds", 10)
        kw.setdefault("remote_stamp", None)
        watcher = watch_mod.Watcher(self.fake, clock=self.clock, sleep=self.clock.sleep,
                                    progress=self._progress, ledger_file=self.ledger_file,
                                    scratch_base=self.base / "run", **kw)
        self.watcher = watcher
        return watcher

    def _only(self, watcher: watch_mod.Watcher, case_id: str) -> None:
        """Restrict the watch to one case by passing everything else."""
        real = watcher.owed_cases
        watcher.owed_cases = lambda: [c for c in real() if c.id == case_id]

    def test_foreign_job_mid_case_yields_and_ledgers_interrupted(self):
        watcher = self._make_watcher()
        self._only(watcher, "workflow:qwen-int8")
        injected = []

        def script(fake, prompt_id, n):
            if not injected:
                injected.append(prompt_id)
                fake.foreign_pending.append("foreign-1")  # someone else's work arrives

        self.fake.on_wait_poll = script
        seen = {}

        def progress(line):
            self._progress(line)
            if "yielded during" in line:
                doc = ledger_mod.load(self.ledger_file)
                seen["verdict"] = doc["cases"]["workflow:qwen-int8"]["verdict"]
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        # The case was interrupted, not failed — and it is owed again.
        self.assertEqual(seen.get("verdict"), "interrupted")
        doc = ledger_mod.load(self.ledger_file)
        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        self.assertEqual(coverage_mod.case_state(case, doc), "interrupted")
        self.assertIn(case, select(cases_mod.derive_cases(), doc))
        # Only the watch's own prompt was interrupted; the card was freed.
        self.assertEqual(self.fake.interrupted, [injected[0]])
        self.assertNotIn("foreign-1", self.fake.interrupted)
        self.assertGreaterEqual(self.fake.freed, 1)

    def test_idle_timer_resets_on_foreign_history(self):
        watcher = self._make_watcher(idle_seconds=30)
        self._only(watcher, "workflow:qwen-int8")
        # Foreign work comes and goes at t=18, inside the first window:
        # visible only as a new history entry. The case must not start
        # until a full 30 s of quiet has passed after it.
        self.clock.at(18, lambda: self.fake.history.add("foreign-quick"))

        def progress(line):
            self._progress(line)
            if line.startswith("PASS"):
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        self.assertIsNotNone(self.fake.first_queue_at)
        self.assertGreaterEqual(self.fake.first_queue_at, 48)

    def test_resume_picks_next_owed_in_schedule_order(self):
        watcher = self._make_watcher()
        wanted = {"workflow:klein-base-4b", "workflow:qwen-int8"}
        real = watcher.owed_cases
        watcher.owed_cases = lambda: [c for c in real() if c.id in wanted]
        injected = []

        def script(fake, prompt_id, n):
            if not injected:  # interrupt only the very first case
                injected.append(prompt_id)
                fake.foreign_pending.append("foreign-1")

        self.fake.on_wait_poll = script
        started = []

        def progress(line):
            self._progress(line)
            if line.startswith("smoke watch: running "):
                started.append(line.split(" — ")[0].removeprefix("smoke watch: running "))
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        # klein schedules before qwen (base-model order); the interrupted
        # klein is owed again and resumes in its scheduled place, then qwen.
        self.assertEqual(started, ["workflow:klein-base-4b", "workflow:klein-base-4b",
                                   "workflow:qwen-int8"])
        doc = ledger_mod.load(self.ledger_file)
        for cid in wanted:
            self.assertEqual(doc["cases"][cid]["verdict"], "pass", cid)

    def test_a_case_that_cannot_run_does_not_kill_the_watch(self):
        """A setup failure inside one case's run (the scratch game would
        not rebuild, a store would not open) is reported and the watch
        moves on — a background tool must not die on one bad case."""
        watcher = self._make_watcher()
        self._only(watcher, "workflow:qwen-int8")
        real_run = runner_mod.run_cases
        calls = []

        def flaky(selected, **kw):
            calls.append(selected[0].id)
            if len(calls) == 1:
                raise RuntimeError("the scratch game would not rebuild")
            return real_run(selected, **kw)

        def progress(line):
            self._progress(line)
            if line.startswith("PASS"):
                watcher.stop()

        watcher.progress = progress
        try:
            runner_mod.run_cases = flaky
            outcome = watcher.run()
        finally:
            runner_mod.run_cases = real_run
        self.assertEqual(calls, ["workflow:qwen-int8", "workflow:qwen-int8"])
        self.assertTrue(any("could not run" in line for line in self.lines), self.lines)
        self.assertEqual(outcome["ran"], 1)

    def test_a_failed_case_is_set_aside_not_retried_in_a_loop(self):
        """A recorded fail is owed by design, but the watch must not spin
        on it: after action:tile fails, the watch moves on to the next
        owed case and never comes back to tile this session. The universe
        is cut to two cases by narrowing the watch's own select, so the
        real owed_cases (with the set-aside) is what runs."""
        watcher = self._make_watcher()
        wanted = {"action:tile", "workflow:qwen-int8"}
        real_select = watch_mod.select

        def narrow(cases, doc, names=None):
            picked = real_select(cases, doc) if names is None else real_select(cases, doc, names=names)
            return [c for c in (picked or []) if c.id in wanted]

        real_run = runner_mod.run_cases
        calls = []

        def stub(selected, **kw):
            case = selected[0]
            calls.append(case.id)
            if case.id == "action:tile":
                ledger_mod.record(case.id, {
                    "at": ledger_mod.now_iso(), "verdict": "fail",
                    "fingerprint": case.fingerprint, "seconds": 0.5,
                    "vram_mib": None, "measurements": {},
                    "problems": ["stub failure"], "notProven": [],
                }, kw["ledger_file"])
                return {"results": [{"case": case.id, "verdict": "fail"}],
                        "changes": 0, "changes_unscheduled": 0}
            return real_run(selected, **kw)

        def progress(line):
            self._progress(line)
            if "tried this session and set aside" in line:
                watcher.stop()

        watcher.progress = progress
        try:
            watch_mod.select = narrow
            runner_mod.run_cases = stub
            watcher.run()
        finally:
            watch_mod.select = real_select
            runner_mod.run_cases = real_run
        self.assertEqual(calls, ["action:tile", "workflow:qwen-int8"])
        doc = ledger_mod.load(self.ledger_file)
        tile = next(c for c in cases_mod.derive_cases() if c.id == "action:tile")
        self.assertEqual(coverage_mod.case_state(tile, doc), "fail")

    def test_the_owed_phrase_names_its_parts(self):
        """Issue #811: the watch's owed figure is spent in the named
        parts of the accounting vocabulary — awaiting a run, failed
        verdicts, awaiting judgement — never one bare "owed" total
        summed over different questions (the incident: coverage read
        "0 stale" while the watch read "11 cases still owed")."""
        watcher = self._make_watcher()
        never = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        failed = next(c for c in cases_mod.derive_cases() if c.id == "workflow:klein-base-4b")
        reviewable = next(c for c in cases_mod.derive_cases() if c.id == "workflow:sd3")
        ledger_mod.record(failed.id, {
            "at": ledger_mod.now_iso(), "verdict": "fail",
            "fingerprint": failed.fingerprint, "seconds": 0.5,
            "vram_mib": None, "measurements": {},
            "problems": ["stub failure"], "notProven": [],
        }, self.ledger_file)
        self._record_reviewable(reviewable)
        self.assertEqual(watcher._owed_phrase([never, failed], [reviewable]),
                         "1 awaiting a run, 1 failed verdict, 1 awaiting judgement")
        self.assertEqual(watcher._owed_phrase([never], []), "1 awaiting a run")
        self.assertEqual(watcher._owed_phrase([], []), "")

    def test_the_gate_and_running_lines_name_the_owed_parts(self):
        """Issue #811, in the log itself: the idle-gate line and the
        running line carry the named parts, not a bare owed count."""
        watcher = self._make_watcher()
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if line.startswith("PASS"):
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        gate = [line for line in self.lines if "quiet — resuming" in line]
        self.assertTrue(gate, self.lines)
        self.assertTrue(all("(1 awaiting a run)" in line for line in gate), gate)
        running = [line for line in self.lines if line.startswith("smoke watch: running")]
        self.assertTrue(running, self.lines)
        self.assertTrue(all("(1 awaiting a run)" in line for line in running), running)
        self.assertFalse(any("cases owed" in line or "(1 owed)" in line
                             for line in self.lines), self.lines)

    def test_the_idle_line_names_a_review_that_could_not_run(self):
        """Issue #811: when the only work left is a review that could
        not run and was set aside for the session, the idle line says
        exactly that. It does not claim nothing is owed and every case
        is covered while a review stands unrun — the falsehood of the
        same family as the incident."""
        watcher = self._make_watcher(
            review_ask=lambda p, t: (_ for _ in ()).throw(RuntimeError("no review workflow")))
        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        self._record_reviewable(case)
        watcher.owed_cases = lambda: []  # generation is caught up; the review is the work

        def progress(line):
            self._progress(line)
            if "could not run this session and set aside" in line:
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        idle = [line for line in self.lines if "could not run this session" in line]
        self.assertEqual(len(idle), 1, self.lines)
        self.assertIn("nothing is awaiting a run or a review", idle[0])
        self.assertIn("1 review could not run", idle[0])
        self.assertFalse(any("nothing owed" in line for line in self.lines), self.lines)

    def _record_reviewable(self, case) -> None:
        """A kept, judged run on the ledger, in the runner's own shape —
        the entry a case carries when the watch owes it a review."""
        kept = self.base / "smoke-artifacts" / artifacts_mod.case_key(case.id) / "latest"
        kept.mkdir(parents=True, exist_ok=True)
        _checker(kept / "out.png", size=(128, 128))
        ledger_mod.record(case.id, {
            "at": "2026-12-07T10:00:00+00:00", "machine": "testbox", "by": None,
            "verdict": "pass", "fingerprint": case.fingerprint,
            "problems": [], "measurements": {}, "notProven": [],
            "profile": "profile-16gb", "vram_mib": None, "seconds": 1.0,
            "request": {"prompt": cases_mod.STILL_PROMPT, "negative": None,
                        "seed": cases_mod.SEED, "size": [512, 512],
                        "workflow": "fake", "settings": {}, "models": []},
            "artifacts": [{"name": "out.png", "kind": "image", "slot": "latest",
                           "path": f"smoke-artifacts/{artifacts_mod.case_key(case.id)}/latest/out.png"}],
            "fail_artifacts": [], "fail_at": None, "fail_request": None,
        }, self.ledger_file)

    def test_a_code_change_returns_a_blocked_review_but_not_a_failed_verdict(self):
        """Issue #812: a review that could not run is set aside under the
        code that blocked it. While the code stands, the return check
        clears nothing; when the checkout moves under the watch, the
        set-aside returns the case to the review queue, named in the
        log with its reason. A generation case's recorded fail — a
        verdict, not a blockage — earns no such return."""
        current = ["a" * 40]
        watcher = self._make_watcher(
            stamp=lambda: current[0],
            review_ask=lambda p, t: (_ for _ in ()).throw(RuntimeError("no review workflow")))
        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        self._record_reviewable(case)
        # the review cannot run: set aside, and out of the review queue
        self.assertFalse(watcher._run_one_review(case))
        self.assertIn(case.id, watcher.session_review_failed)
        self.assertNotIn(case.id, [c.id for c in watcher.review_owed_cases()])
        # the code has not changed: nothing returns
        watcher._return_review_set_asides()
        self.assertIn(case.id, watcher.session_review_failed)
        self.assertFalse(any("returned to the queue" in line for line in self.lines),
                         self.lines)
        # a generation verdict set-aside rides beside it
        tile = next(c for c in cases_mod.derive_cases() if c.id == "action:tile")
        watcher.session_failed.add(tile.id)
        # the code changes under the watch: the blocked review returns,
        # named; the verdict set-aside does not move
        current[0] = "b" * 40
        watcher._return_review_set_asides()
        self.assertNotIn(case.id, watcher.session_review_failed)
        self.assertIn(case.id, [c.id for c in watcher.review_owed_cases()])
        returned = [line for line in self.lines if "returned to the queue" in line]
        self.assertEqual(len(returned), 1, self.lines)
        self.assertIn(case.id, returned[0])
        self.assertIn("the review code changed under the watcher", returned[0])
        self.assertIn(tile.id, watcher.session_failed)

    def test_a_contract_move_returns_a_failed_to_judge_case_to_the_watch(self):
        """Issue #812, end to end: a case whose review failed to judge
        before the review contract existed is owed again under the
        current contract. The watch names the return in its log and
        reviews the case — no restart, no human — and the new review
        carries the current contract."""
        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        self._record_reviewable(case)
        doc = ledger_mod.load(self.ledger_file)
        entry = doc["cases"][case.id]
        entry["review"] = {"at": "2026-12-07T10:05:00+00:00",
                           "fingerprint": entry["fingerprint"],
                           "workflow": "qwen3-vl-int8", "model": "m.gguf",
                           "outcome": "unparseable", "answers": None,
                           "explanation": ""}
        ledger_mod.record(case.id, entry, self.ledger_file)
        watcher = self._make_watcher(review_ask=lambda p, t: "1. Yes\n2. Yes\n3. Yes")
        watcher.owed_cases = lambda: []  # generation is caught up; reviews are the work

        def progress(line):
            self._progress(line)
            if "VL PASS" in line:
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        returned = [line for line in self.lines if "returned to the queue" in line]
        self.assertEqual(len(returned), 1, self.lines)
        self.assertIn(case.id, returned[0])
        self.assertIn("failed-to-judge", returned[0])
        self.assertIn("the review code changed under the watcher", returned[0])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertEqual(entry["review"]["contract"], review_mod.CONTRACT_VERSION)

    def test_clean_stop_during_the_gate_runs_nothing(self):
        watcher = self._make_watcher(idle_seconds=30)
        self._only(watcher, "workflow:qwen-int8")
        self.clock.at(7, watcher.stop)
        watcher.run()
        self.assertIsNone(self.fake.first_queue_at)
        self.assertFalse(self.ledger_file.is_file())

    def test_activity_writes_only_on_transitions(self):
        """The activity record is a state, not a log: the same work
        continuing writes nothing more, and its `since` stays the moment
        the work began — a new case, or waiting, is a new record."""
        records: list[dict] = []
        watcher = self._make_watcher(activity=records.append)
        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        watcher._set_activity("waiting")
        watcher._set_activity("waiting")
        watcher._set_activity("running", case)
        watcher._set_activity("running", case)
        watcher._set_activity("reviewing", case)
        watcher._set_activity("waiting")
        self.assertEqual([r["kind"] for r in records],
                         ["waiting", "running", "reviewing", "waiting"])
        self.assertEqual(records[1]["case"], "workflow:qwen-int8")
        self.assertEqual(records[1]["label"], case.label)
        self.assertIn("since", records[1])
        self.assertNotIn("case", records[0])

    def test_activity_reason_updates_keep_the_waiting_since(self):
        """Issue #1039: a waiting record carries its blocker as
        `reason`. A changed reason is a transition and is written —
        but the waiting's `since`, the moment the wait began (which
        the studio ages the stall from), is preserved across reason
        updates; the same reason re-announced writes nothing, and a
        cleared reason is written as a record without one."""
        records: list[dict] = []
        watcher = self._make_watcher(activity=records.append)
        watcher._set_activity("waiting", reason="ComfyUI is busy (2 in the queue)")
        watcher._set_activity("waiting", reason="ComfyUI is busy (2 in the queue)")
        watcher._set_activity("waiting", reason="Other work just ran on ComfyUI")
        watcher._set_activity("waiting")
        self.assertEqual([r.get("reason") for r in records],
                         ["ComfyUI is busy (2 in the queue)",
                          "Other work just ran on ComfyUI", None])
        self.assertEqual(len({r["since"] for r in records}), 1)
        self.assertNotIn("reason", records[-1])

    def test_the_gate_records_its_blocker_as_the_waiting_reason(self):
        """End to end through the idle gate: while the server's queue
        stays busy, the waiting record names the blocker in the
        watch's own plain words — the fact the studio's watcher line
        speaks (issue #1039)."""
        records: list[dict] = []
        watcher = self._make_watcher(activity=records.append, idle_seconds=30)

        class BusyGuard:
            def _queue_ids(self):
                return ([], ["foreign-1", "foreign-2"])

            def _history_ids(self):
                return set()

        watcher.guard = BusyGuard()
        self.clock.at(3, watcher.stop)
        self.assertFalse(watcher._wait_for_idle_window("2 owed a run"))
        waiting = [r for r in records if r["kind"] == "waiting"]
        self.assertTrue(waiting)
        self.assertEqual(waiting[-1].get("reason"),
                         "ComfyUI is busy (2 in the queue)")

    def test_the_gate_records_its_countdown_as_the_waiting_reason(self):
        """Issue #1057: a quiet gate is not a causeless wait. While
        the window counts down — nothing in the queue, nothing new
        in history — the waiting record names the posture in plain
        words, so the studio's line can tell a watcher counting
        down its quiet window from one stuck waiting for a cause it
        cannot name; the gate still opens when the window
        completes."""
        records: list[dict] = []
        watcher = self._make_watcher(activity=records.append, idle_seconds=10)
        self.assertTrue(watcher._wait_for_idle_window("2 owed a run"))
        waiting = [r for r in records if r["kind"] == "waiting"]
        self.assertTrue(waiting)
        self.assertEqual(waiting[-1].get("reason"),
                         "nothing is blocking — the quiet window is "
                         "counting down")

    def test_activity_names_the_case_while_it_runs(self):
        """End to end: the gate's wait is recorded first, then the case
        itself, named, while it runs — the record the studio's Smoke
        page words for the user."""
        records: list[dict] = []
        watcher = self._make_watcher(activity=records.append)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if line.startswith("PASS"):
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        kinds = [(r["kind"], r.get("case")) for r in records]
        self.assertEqual(kinds[0], ("waiting", None))
        self.assertIn(("running", "workflow:qwen-int8"), kinds)

    def test_a_moved_checkout_head_restarts_the_watch_between_cases(self):
        """The 2026-12-08 incident, pinned: the checkout moves WHILE a
        case is running. The case in flight finishes and is recorded
        exactly as it would have been — a reload never corrupts a run —
        and the watch then stops for a restart instead of deriving one
        more case with the old code."""
        current = ["a" * 40]
        watcher = self._make_watcher(stamp=lambda: current[0])
        wanted = {"workflow:klein-base-4b", "workflow:qwen-int8"}
        real_select = watch_mod.select

        def narrow(cases, doc, names=None):
            picked = real_select(cases, doc) if names is None else real_select(cases, doc, names=names)
            return [c for c in (picked or []) if c.id in wanted]

        real_run = runner_mod.run_cases
        started = []

        def flipping(selected, **kw):
            started.append(selected[0].id)
            current[0] = "b" * 40  # the pull lands mid-case
            return real_run(selected, **kw)

        def progress(line):
            self._progress(line)
            if "nothing owed" in line or line.startswith("smoke watch: running workflow:qwen"):
                watcher.stop()  # reached only if the restart did NOT happen

        watcher.progress = progress
        try:
            watch_mod.select = narrow
            runner_mod.run_cases = flipping
            outcome = watcher.run()
        finally:
            watch_mod.select = real_select
            runner_mod.run_cases = real_run
        # Exactly one case ran; it completed and was recorded as a pass,
        # not interrupted by the reload that followed it.
        self.assertEqual(started, ["workflow:klein-base-4b"])
        self.assertEqual(outcome["ran"], 1)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:klein-base-4b"]["verdict"], "pass")
        self.assertNotIn("workflow:qwen-int8", doc["cases"])
        # The outcome asks the caller to re-exec, naming both HEADs, and
        # the log says why in plain words.
        self.assertTrue(outcome.get("reload"))
        self.assertEqual(outcome["from"], "a" * 40)
        self.assertEqual(outcome["to"], "b" * 40)
        stale_lines = [line for line in self.lines if "MY CODE IS STALE" in line]
        self.assertEqual(len(stale_lines), 1, self.lines)
        self.assertIn("a" * 12, stale_lines[0])
        self.assertIn("b" * 12, stale_lines[0])

    def test_an_unmoved_head_never_restarts(self):
        watcher = self._make_watcher(stamp=lambda: "c" * 40)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        outcome = watcher.run()
        self.assertFalse(outcome.get("reload"))
        self.assertFalse(any("STALE" in line for line in self.lines), self.lines)
        self.assertTrue(any("my code is from checkout" in line
                            for line in self.lines), self.lines)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["verdict"], "pass")

    def test_an_unreadable_head_is_announced_and_never_restarts(self):
        """Installed code (or no git): the watch cannot check its own
        currency, so it says so at startup — loudly, once — and then
        just runs; unknowable must never read as stale."""
        watcher = self._make_watcher(stamp=lambda: None)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        outcome = watcher.run()
        self.assertFalse(outcome.get("reload"))
        self.assertTrue(any("cannot tell whether my code is current" in line
                            for line in self.lines), self.lines)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["verdict"], "pass")

    def test_a_stale_checkout_refuses_the_start(self):
        """Issue #833, the 2026-12-09 evening pinned: the checkout
        already stands behind current main when the watch starts. The
        moved-head check can never see this — the loaded stamp IS the
        stale HEAD, so nothing ever moves — so the start is checked
        against origin/main, and a positive mismatch refuses: not one
        case runs, and the log says the checkout is stale, in those
        words, naming both stamps."""
        watcher = self._make_watcher(stamp=lambda: "a" * 40,
                                     remote_stamp=lambda: "b" * 40)
        outcome = watcher.run()
        self.assertTrue(outcome.get("stale"))
        self.assertEqual(outcome["from"], "a" * 40)
        self.assertEqual(outcome["to"], "b" * 40)
        self.assertEqual(outcome["ran"], 0)
        stale = [line for line in self.lines if "the checkout is stale" in line]
        self.assertEqual(len(stale), 1, self.lines)
        self.assertIn("a" * 12, stale[0])
        self.assertIn("b" * 12, stale[0])
        # Nothing ran: the ledger was never written.
        self.assertFalse(self.ledger_file.exists())

    def test_a_current_checkout_starts_and_runs(self):
        """The same check, answered current: the watch starts and works
        exactly as an unwired one does."""
        watcher = self._make_watcher(stamp=lambda: "d" * 40,
                                     remote_stamp=lambda: "d" * 40)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        outcome = watcher.run()
        self.assertFalse(outcome.get("stale"))
        self.assertFalse(any("the checkout is stale" in line
                             for line in self.lines), self.lines)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["verdict"], "pass")

    def test_an_unreadable_remote_never_refuses(self):
        """A wired probe that cannot read origin/main is honest
        ignorance, not a mismatch: the watch says it could not check
        and works — unknowable must never read as stale."""
        watcher = self._make_watcher(stamp=lambda: "e" * 40,
                                     remote_stamp=lambda: None)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        outcome = watcher.run()
        self.assertFalse(outcome.get("stale"))
        self.assertTrue(any("could not check my checkout" in line
                            for line in self.lines), self.lines)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["verdict"], "pass")

    def test_the_code_note_records_the_loaded_stamp(self):
        """The holder's code is recorded through the seam at startup —
        the lock's note_code in production — so the surfaces that
        report on the watch can name the code it is running."""
        recorded: list[str] = []
        watcher = self._make_watcher(stamp=lambda: "f" * 40,
                                     code_note=recorded.append)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        self.assertEqual(recorded, ["f" * 40])


class CheckoutHeadTests(TempDirCase):
    """The code-currency probe and the re-exec, against real git."""

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)

    def _git(self, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(self.base), *args],
                              capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def test_checkout_head_reads_a_real_repo_and_moves_with_it(self):
        self._git("init", "-q")
        (self.base / "code.py").write_text("one\n", encoding="utf-8")
        self._git("add", ".")
        self._git("-c", "user.email=t@t", "-c", "user.name=t",
                  "commit", "-q", "-m", "one")
        first = watch_mod.checkout_head(self.base)
        self.assertEqual(first, self._git("rev-parse", "HEAD"))
        (self.base / "code.py").write_text("two\n", encoding="utf-8")
        self._git("add", ".")
        self._git("-c", "user.email=t@t", "-c", "user.name=t",
                  "commit", "-q", "-m", "two")
        moved = watch_mod.checkout_head(self.base)
        self.assertEqual(moved, self._git("rev-parse", "HEAD"))
        self.assertNotEqual(first, moved)

    def test_checkout_head_is_none_where_there_is_no_checkout(self):
        self.assertIsNone(watch_mod.checkout_head(self.base))
        self.assertIsNone(watch_mod.checkout_head(self.base / "missing"))

    def _git_in(self, root: Path, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(root), *args],
                              capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def test_checkout_remote_head_reads_origin_main_and_follows_it(self):
        """The stale-start probe against real git: a clone's origin/main
        is the source repo's HEAD, and after the source moves and the
        probe fetches, the probe reads the new HEAD — the movement a
        starting watch must be able to see."""
        source = self.base / "source"
        source.mkdir()
        self._git_in(source, "init", "-q", "-b", "main")
        (source / "code.py").write_text("one\n", encoding="utf-8")
        self._git_in(source, "add", ".")
        self._git_in(source, "-c", "user.email=t@t", "-c", "user.name=t",
                     "commit", "-q", "-m", "one")
        clone = self.base / "clone"
        subprocess.run(["git", "clone", "-q", str(source), str(clone)],
                       capture_output=True, text=True, check=True)
        first = watch_mod.checkout_remote_head(clone)
        self.assertEqual(first, self._git_in(source, "rev-parse", "HEAD"))
        (source / "code.py").write_text("two\n", encoding="utf-8")
        self._git_in(source, "add", ".")
        self._git_in(source, "-c", "user.email=t@t", "-c", "user.name=t",
                     "commit", "-q", "-m", "two")
        moved = watch_mod.checkout_remote_head(clone)
        self.assertEqual(moved, self._git_in(source, "rev-parse", "HEAD"))
        self.assertNotEqual(first, moved)

    def test_checkout_remote_head_is_none_without_an_origin(self):
        self._git("init", "-q")
        (self.base / "code.py").write_text("one\n", encoding="utf-8")
        self._git("add", ".")
        self._git("-c", "user.email=t@t", "-c", "user.name=t",
                  "commit", "-q", "-m", "one")
        self.assertIsNone(watch_mod.checkout_remote_head(self.base))
        self.assertIsNone(watch_mod.checkout_remote_head(self.base / "missing"))

    def test_reexec_replays_the_same_command(self):
        with mock.patch.object(watch_mod.os, "execv") as execv:
            watch_mod.reexec()
        execv.assert_called_once_with(sys.executable, [sys.executable, *sys.argv])


class CheckoutStateTests(TempDirCase):
    """Issue #1116: the currency probe, against real git fixtures.

    The probe never fetches: the origin comparison is against the
    origin/main ref the checkout itself records, so the fixtures move
    that ref the way a fetch would — by fetching — and the probe's
    reads are taken from local state alone."""

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)

    def _git_in(self, root: Path, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(root), *args],
                              capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def _commit(self, root: Path, text: str) -> None:
        (root / "code.py").write_text(text, encoding="utf-8")
        self._git_in(root, "add", ".")
        self._git_in(root, "-c", "user.email=t@t", "-c", "user.name=t",
                     "commit", "-q", "-m", text.strip())

    def _source_and_clone(self) -> tuple[Path, Path]:
        source = self.base / "source"
        source.mkdir()
        self._git_in(source, "init", "-q", "-b", "main")
        self._commit(source, "one\n")
        clone = self.base / "clone"
        subprocess.run(["git", "clone", "-q", str(source), str(clone)],
                       capture_output=True, text=True, check=True)
        return source, clone

    def test_a_current_checkout_reads_current(self):
        _source, clone = self._source_and_clone()
        state = watch_mod.checkout_state(clone)
        self.assertIsNotNone(state)
        self.assertEqual(state["head"], self._git_in(clone, "rev-parse", "HEAD"))
        self.assertEqual(state["branch"], "main")
        self.assertFalse(state["detached"])
        self.assertFalse(state["dirty"])
        self.assertEqual(state["changed"], 0)
        self.assertEqual(state["origin_main"], state["head"])
        self.assertEqual(state["behind"], 0)
        self.assertEqual(state["ahead"], 0)

    def test_a_lagging_checkout_counts_its_lag(self):
        source, clone = self._source_and_clone()
        self._commit(source, "two\n")
        self._commit(source, "three\n")
        # The recorded ref has not moved: without a fetch the lag is
        # honestly invisible to the probe, and the counts say so.
        state = watch_mod.checkout_state(clone)
        self.assertEqual(state["behind"], 0)
        self._git_in(clone, "fetch", "-q", "origin")
        state = watch_mod.checkout_state(clone)
        self.assertEqual(state["behind"], 2)
        self.assertEqual(state["ahead"], 0)
        self.assertEqual(state["origin_main"],
                         self._git_in(source, "rev-parse", "HEAD"))

    def test_a_dirty_checkout_counts_its_changes(self):
        _source, clone = self._source_and_clone()
        (clone / "code.py").write_text("edited\n", encoding="utf-8")
        (clone / "new.py").write_text("new\n", encoding="utf-8")
        state = watch_mod.checkout_state(clone)
        self.assertTrue(state["dirty"])
        self.assertEqual(state["changed"], 2)

    def test_a_detached_checkout_names_no_branch(self):
        _source, clone = self._source_and_clone()
        head = self._git_in(clone, "rev-parse", "HEAD")
        self._git_in(clone, "checkout", "-q", head)
        state = watch_mod.checkout_state(clone)
        self.assertTrue(state["detached"])
        self.assertIsNone(state["branch"])
        self.assertEqual(state["head"], head)

    def test_a_checkout_without_origin_cannot_compare(self):
        repo = self.base / "lonely"
        repo.mkdir()
        self._git_in(repo, "init", "-q", "-b", "main")
        self._commit(repo, "one\n")
        state = watch_mod.checkout_state(repo)
        self.assertIsNotNone(state)
        self.assertIsNone(state["origin_main"])
        self.assertIsNone(state["behind"])
        self.assertIsNone(state["ahead"])

    def test_no_checkout_is_honest_ignorance(self):
        self.assertIsNone(watch_mod.checkout_state(self.base))
        self.assertIsNone(watch_mod.checkout_state(self.base / "missing"))


class GuardTests(TempDirCase):
    """The yield guard's safety rule, without a whole case around it."""

    def setUp(self):
        super().setUp()
        made = fixtures.build(Path(self.td.name) / "fx")
        self.fake = WatchFakeComfy(made["mesh"])
        self.tracked = watch_mod.TrackedClient(self.fake)
        self.guard = watch_mod.YieldGuard(self.tracked, clock=FakeClock())

    def test_never_fires_while_a_foreign_prompt_is_running(self):
        own = self.tracked.queue({})
        self.fake.running_own = None  # ours is only pending, theirs is running
        self.fake.foreign_pending = []
        self.guard.begin_case()
        # Model a foreign prompt in the running slot directly.
        self.fake.running_own = None
        orig = self.fake.queue_ids
        self.fake.queue_ids = lambda: (["foreign-9"], [own])
        try:
            self.assertFalse(self.guard.cancelled())
        finally:
            self.fake.queue_ids = orig

    def test_fires_when_our_prompt_runs_and_foreign_waits(self):
        own = self.tracked.queue({})
        self.fake.foreign_pending = ["foreign-1"]
        self.guard.begin_case()
        self.assertTrue(self.guard.cancelled())
        self.assertEqual(self.fake.running_own, own)


class LockTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.path = Path(self.td.name) / "smoke-watch.lock"

    def test_second_watch_refused_while_holder_lives(self):
        first = watch_mod.WatchLock(self.path)
        self.assertIsNone(first.acquire())
        second = watch_mod.WatchLock(self.path)
        refusal = second.acquire()
        self.assertIsNotNone(refusal)
        self.assertIn("already running", refusal)
        first.release()
        self.assertFalse(self.path.exists())
        self.assertIsNone(second.acquire())  # and after release it can start
        second.release()

    def test_lock_creates_a_missing_folder(self):
        """A fresh machine may not have the ledger's folder yet; acquiring
        the lock (often the watch's first act there) must create it."""
        deep = Path(self.td.name) / "not" / "there" / "smoke-watch.lock"
        lock = watch_mod.WatchLock(deep)
        self.assertIsNone(lock.acquire())
        self.assertTrue(deep.is_file())
        lock.release()

    def test_stale_lock_is_taken_over(self):
        import subprocess
        import sys

        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        self.path.write_text(json.dumps({"pid": proc.pid, "started": "earlier"}), encoding="utf-8")
        lock = watch_mod.WatchLock(self.path)
        self.assertIsNone(lock.acquire())
        lock.release()

    def test_activity_is_recorded_in_the_lock(self):
        """The holder's activity rides in its own lock — what it is doing
        now, beside the pid and the start it began with — so a reader of
        the lock (the studio's Smoke page) can name the watch's present
        work instead of guessing from the ledger."""
        lock = watch_mod.WatchLock(self.path)
        self.assertIsNone(lock.acquire())
        lock.note_activity({"kind": "running", "case": "workflow:qwen-int8",
                            "label": "Qwen image, int8",
                            "since": "2026-12-08T10:00:00-06:00"})
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["pid"], os.getpid())
        self.assertIn("started", doc)
        self.assertEqual(doc["activity"]["kind"], "running")
        self.assertEqual(doc["activity"]["case"], "workflow:qwen-int8")
        lock.note_activity({"kind": "waiting", "since": "2026-12-08T10:05:00-06:00"})
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["activity"],
                         {"kind": "waiting", "since": "2026-12-08T10:05:00-06:00"})
        lock.release()

    def test_code_is_recorded_in_the_lock(self):
        """The holder's code stamp rides in its lock beside the pid and
        the activity (issue #833), and status() hands it to the lock's
        readers — the Smoke page names the watch's code beside its own
        figures, so two surfaces on different code stop presenting as
        one contradiction with no visible cause."""
        ledger = Path(self.td.name) / "smoke.json"
        lock = watch_mod.WatchLock(self.path)
        self.assertIsNone(lock.acquire())
        lock.note_code("e" * 40)
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["code"], "e" * 40)
        self.assertEqual(doc["pid"], os.getpid())
        self.assertIn("started", doc)
        # Recording activity afterwards keeps the code, and vice versa.
        lock.note_activity({"kind": "waiting", "since": "2026-12-08T10:05:00-06:00"})
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["code"], "e" * 40)
        self.assertEqual(doc["activity"]["kind"], "waiting")
        self.assertEqual(watch_mod.status(ledger)["code"], "e" * 40)
        lock.release()

    def test_code_from_a_non_holder_writes_nothing(self):
        lock = watch_mod.WatchLock(self.path)
        lock.note_code("e" * 40)
        self.assertFalse(self.path.exists())

    def test_activity_from_a_non_holder_writes_nothing(self):
        """Only the holder records: a lock this process never acquired is
        not written, and no file appears."""
        lock = watch_mod.WatchLock(self.path)
        lock.note_activity({"kind": "waiting", "since": "2026-12-08T10:05:00-06:00"})
        self.assertFalse(self.path.exists())

    def test_status_reads_the_live_watch(self):
        ledger = Path(self.td.name) / "smoke.json"
        self.assertIsNone(watch_mod.status(ledger))  # no lock at all
        lock = watch_mod.WatchLock(self.path)
        self.assertIsNone(lock.acquire())
        lock.note_activity({"kind": "waiting", "since": "2026-12-08T10:05:00-06:00"})
        doc = watch_mod.status(ledger)
        self.assertIsNotNone(doc)
        self.assertEqual(doc["activity"]["kind"], "waiting")
        lock.release()
        self.assertIsNone(watch_mod.status(ledger))  # released: no watch

    def test_status_of_a_dead_holder_is_no_watch(self):
        """A stale lock's activity is not a live watch's work: a holder
        whose pid is gone reads as no watch, however fresh its record
        claims to be."""
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        self.path.write_text(json.dumps(
            {"pid": proc.pid, "started": "earlier",
             "activity": {"kind": "running", "case": "workflow:qwen-int8",
                          "label": "Qwen image, int8", "since": "earlier"}}),
            encoding="utf-8")
        self.assertIsNone(watch_mod.status(Path(self.td.name) / "smoke.json"))


class ReviewTests(TempDirCase):
    """The VL review follow-up, offline: the template assembled with and
    without its reference section, the reply parsing (clean, messy,
    unparseable), the owed-ness rules, and whole review phases against a
    fake asker — a No flags the entry under the review's own name, an
    all-Yes does not, and a re-run makes the review owed again."""

    ALL_YES = "1. Yes\n2. Yes\n3. Yes"
    ONE_NO = ("1. Yes\n2. No\n3. Yes\n"
              "The circle is still blue — the requested change was not made, "
              "and the edges are smeared.")

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)
        self.made = fixtures.build(self.base / "fx")
        self.fake = FakeComfy(self.made["mesh"])
        self.ledger_file = self.base / "smoke.json"
        self.notes_file = self.base / "smoke-notes.json"
        self.cases = {c.id: c for c in cases_mod.derive_cases()}

    # -- a kept run on the ledger, in the runner's own shape
    def _record(self, case_id: str, *, verdict: str = "pass", request="default",
                artifacts="image", inputs=None, fingerprint=None) -> dict:
        case = self.cases[case_id]
        entry = {"at": "2026-12-07T10:00:00+00:00", "machine": "testbox", "by": None,
                 "verdict": verdict, "fingerprint": fingerprint or case.fingerprint,
                 "problems": [], "measurements": {}, "notProven": [],
                 "profile": "profile-16gb", "vram_mib": None, "seconds": 1.0,
                 "request": ({"prompt": cases_mod.STILL_PROMPT, "negative": None,
                              "seed": cases_mod.SEED, "size": [512, 512],
                              "workflow": "fake", "settings": {}, "models": []}
                             if request == "default" else request),
                 "artifacts": [], "fail_artifacts": [], "fail_at": None, "fail_request": None}
        if artifacts == "image":
            kept = self.base / "smoke-artifacts" / artifacts_mod.case_key(case_id) / "latest"
            kept.mkdir(parents=True, exist_ok=True)
            _checker(kept / "out.png", size=(128, 128))
            entry["artifacts"] = [{"name": "out.png", "kind": "image", "slot": "latest",
                                   "path": f"smoke-artifacts/{artifacts_mod.case_key(case_id)}/latest/out.png"}]
        elif artifacts in ("mesh", "video", "sound"):
            kept = self.base / "smoke-artifacts" / artifacts_mod.case_key(case_id) / "latest"
            kept.mkdir(parents=True, exist_ok=True)
            name, kind = {"mesh": ("out.glb", "mesh"), "video": ("out.mp4", "video"),
                          "sound": ("out.wav", "sound")}[artifacts]
            if artifacts == "mesh":
                (kept / name).write_bytes(self.made["mesh"].read_bytes())
            elif artifacts == "sound":
                _tone_wav(kept / name)
            else:  # a video's bytes: owed-ness reads only the reference
                (kept / name).write_bytes(b"\x00" * 2048)
            entry["artifacts"] = [{"name": name, "kind": kind, "slot": "latest",
                                   "path": f"smoke-artifacts/{artifacts_mod.case_key(case_id)}/latest/{name}"}]
        if inputs is not None:
            entry["inputs"] = inputs
        ledger_mod.record(case_id, entry, self.ledger_file)
        return entry

    def _reviews(self, *case_ids, ask):
        picked = [self.cases[i] for i in case_ids]
        return review_mod.run_reviews(picked, client=object(), ledger_file=self.ledger_file,
                                      notes_file=self.notes_file, progress=lambda s: None,
                                      scratch_base=self.base / "run", ask=ask)

    # -- the template
    def test_template_without_references(self):
        case = self.cases["workflow:qwen-int8"]
        entry = self._record(case.id)
        text = review_mod.assemble_prompt(case, entry, [], result_count=1)
        self.assertIn(case.scenario, text)
        self.assertIn(cases_mod.STILL_PROMPT, text)
        self.assertNotIn("additional attached media", text)
        # Vira's template words stand; the reply contract (#559) closes
        # the prompt: the labelled final answer first, a short
        # defect-first explanation per No, no restating, /no_think.
        self.assertIn("include an explaination of why you answered No.", text)
        self.assertIn("Final Answer: <Yes or No>, <Yes or No>, <Yes or No>", text)
        self.assertIn("Do not restate the scenario, the prompt, or the questions", text)
        self.assertTrue(text.endswith("/no_think"))

    def test_template_with_references(self):
        case = self.cases["workflow:qwen-int8-edit"]
        entry = self._record(case.id)
        text = review_mod.assemble_prompt(case, entry, [(Path("card.png"), "the test card.")],
                                          result_count=1)
        self.assertIn("The additional attached media is what was sent to the model for reference:\n"
                      "Attachment 2: the test card. (a reference, not a result)", text)

    def test_template_names_a_promptless_run_plainly(self):
        case = self.cases["workflow:scunet-denoise"]
        entry = self._record(case.id, request={"prompt": None, "workflow": "scunet-denoise"})
        text = review_mod.assemble_prompt(case, entry, [], result_count=1)
        self.assertIn(review_mod.NO_PROMPT, text)

    # -- the reply parsing
    def test_parse_clean_numbered(self):
        answers, explanation = review_mod.parse_reply(self.ALL_YES)
        self.assertEqual(answers, {"performed": True, "looks_correct": True, "clear": True})
        self.assertEqual(explanation, "")

    def test_parse_no_with_explanation(self):
        answers, explanation = review_mod.parse_reply(self.ONE_NO)
        self.assertEqual(answers, {"performed": True, "looks_correct": False, "clear": True})
        self.assertIn("circle is still blue", explanation)

    def test_parse_messy_prose(self):
        answers, explanation = review_mod.parse_reply(
            "Looking at the picture: yes, the edit was attempted. Yes, it resembles "
            "the card. No — the circle stayed blue and the triangle melted.")
        self.assertEqual(answers, {"performed": True, "looks_correct": True, "clear": False})
        self.assertIn("circle stayed blue", explanation)

    def test_parse_unparseable(self):
        answers, _ = review_mod.parse_reply("I cannot determine this from the image.")
        self.assertIsNone(answers)
        answers, _ = review_mod.parse_reply("Yes. Yes.")
        self.assertIsNone(answers)
        answers, _ = review_mod.parse_reply("")
        self.assertIsNone(answers)

    # The recorded explanation of the FLUX 3 edit case's review (issue
    # #254), recovered verbatim from the laptop's smoke ledger: the
    # tail of a reply whose parsed answers recorded No, No, Yes while
    # the reply itself states Yes to every question it reaches and
    # concludes with its final answer. Parsed whole, the final answer
    # is the verdict.
    FLUX3_TAIL = ("2. Does the result look correct? — Yes.\n"
                  "3. Is the image clear of any generation errors and evidence of model failures? — Yes.\n"
                  "\n"
                  "The result image is a clean, clear redraw of the reference card with only the "
                  "requested change: the blue circle is now yellow. All other elements are "
                  "identical. There are no generation errors or model failures visible.\n"
                  "\n"
                  "Final Answer: Yes, Yes, Yes.")

    def test_parse_final_answer_overrides_deliberation(self):
        # The deliberation's own words, read in order, give No, Yes, No;
        # the reply's stated final answer gives Yes three times, and
        # the stated answer is the one recorded.
        answers, _ = review_mod.parse_reply(
            "No, the circle is not blue any more — wait, let me look again. "
            "Yes, the requested change was made. No smearing or melting anywhere.\n\n"
            "Final Answer: Yes, Yes, Yes")
        self.assertEqual(answers, {"performed": True, "looks_correct": True, "clear": True})

    def test_parse_recovered_flux3_tail(self):
        answers, explanation = review_mod.parse_reply(self.FLUX3_TAIL)
        self.assertEqual(answers, {"performed": True, "looks_correct": True, "clear": True})
        # The stored explanation shrinks to nothing (#559): the tail's
        # prose sits before the Final Answer label — deliberation, not
        # a No's reasons — and an all-Yes reply needs no explanation.
        # Before the contract, the whole recitation was stored.
        self.assertEqual(explanation, "")

    # A recorded-style reply in the NEW shape the reply contract asks
    # for (#559): the labelled final answer, then one short
    # defect-first explanation for the No — defect, where it appears,
    # what was expected.
    NEW_SHAPE_NO = ("Final Answer: Yes, No, Yes\n"
                    "Panel 1: the circle is still blue; the edit was asked to make it yellow.")

    def test_parse_new_shape_stores_only_the_defect_explanation(self):
        answers, explanation = review_mod.parse_reply(self.NEW_SHAPE_NO)
        self.assertEqual(answers, {"performed": True, "looks_correct": False, "clear": True})
        self.assertEqual(explanation,
                         "Panel 1: the circle is still blue; the edit was asked to make it yellow.")

    def test_parse_new_shape_ignores_deliberation_before_the_label(self):
        # Even when a reply deliberates before its label despite the
        # contract, the stored explanation is only what follows the
        # answers — the recitation no longer reaches the record.
        answers, explanation = review_mod.parse_reply(
            "The scenario asked for the circle to become yellow. The prompt sent "
            "to the model said to change the blue circle to yellow. Looking at "
            "panel 1 again: is the circle yellow? No, it is not.\n\n" + self.NEW_SHAPE_NO)
        self.assertEqual(answers, {"performed": True, "looks_correct": False, "clear": True})
        self.assertNotIn("scenario asked", explanation)
        self.assertIn("circle is still blue", explanation)

    def test_parse_final_answer_variants(self):
        for text in ("final answer: yes, no, yes",
                     "**Final Answer:** Yes, No, Yes",
                     "Final Answers — Yes / No / Yes",
                     "Final Answer: 1. Yes 2. No 3. Yes",
                     "Final Answer:\nYes, No, Yes",
                     "Final Answer:\n1. Yes\n2. No\n3. Yes"):
            answers, _ = review_mod.parse_reply(text)
            self.assertEqual(answers, {"performed": True, "looks_correct": False, "clear": True}, text)

    def test_parse_final_answer_no_keeps_the_prose_as_its_explanation(self):
        answers, explanation = review_mod.parse_reply(
            "The circle is still blue, so the requested change did not happen.\n\n"
            "Final Answer: No, No, Yes")
        self.assertEqual(answers, {"performed": False, "looks_correct": False, "clear": True})
        self.assertIn("circle is still blue", explanation)

    def test_parse_unreadable_final_answer_is_not_a_prose_guess(self):
        # A labelled final answer that does not carry three answers is
        # a failure to judge — even when the prose before it holds
        # three Yes/No words a scan could have harvested.
        answers, _ = review_mod.parse_reply(
            "Yes, the change was attempted. Yes, it resembles the card. "
            "No errors are visible.\n\nFinal Answer: Yes, Yes")
        self.assertIsNone(answers)
        answers, _ = review_mod.parse_reply("It went fine.\n\nFinal Answer: see above.")
        self.assertIsNone(answers)

    # -- the contact sheet
    def test_sheet_composes_numbered_panels(self):
        panels = []
        for i, colour in enumerate([(200, 40, 40), (40, 200, 40), (40, 40, 200)]):
            p = self.base / f"panel{i}.png"
            Image.new("RGBA" if i == 1 else "RGB", (100, 80), colour + ((128,) if i == 1 else ())).save(p)
            panels.append(p)
        out = review_mod.build_sheet(panels, self.base / "sheet.png",
                                     captions=["RESULT", "REFERENCE — the test card", "REFERENCE — the mask"])
        with Image.open(out) as im:
            self.assertEqual(im.mode, "RGB")
            # 2x2 cells of 512, each with its 40px caption band
            self.assertEqual(im.size, (1024, 1104))

    # -- owed-ness
    def test_review_owed_matrix(self):
        case = self.cases["workflow:qwen-int8"]
        doc = ledger_mod.load(self.ledger_file)
        self.assertFalse(review_mod.review_owed(case, doc))  # never ran
        entry = self._record(case.id)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(case, doc))
        review_mod.record_review(case.id, {"at": "2026-12-07T10:05:00+00:00",
                                           "fingerprint": entry["fingerprint"],
                                           "workflow": "qwen3-vl-int8", "model": "qwen3-vl-int8.gguf",
                                           "outcome": "pass",
                                           "answers": {"performed": True, "looks_correct": True, "clear": True},
                                           "explanation": ""}, self.ledger_file)
        doc = ledger_mod.load(self.ledger_file)
        self.assertFalse(review_mod.review_owed(case, doc))  # this run is reviewed

    def test_review_owed_refusals(self):
        still = self.cases["workflow:qwen-int8"]
        self._record(still.id, fingerprint="someone-elses-run")
        self.assertFalse(review_mod.review_owed(still, ledger_mod.load(self.ledger_file)))
        self._record(still.id, verdict="blocked")
        self.assertFalse(review_mod.review_owed(still, ledger_mod.load(self.ledger_file)))
        self._record(still.id, request=None)
        self.assertFalse(review_mod.review_owed(still, ledger_mod.load(self.ledger_file)))
        # A media case that kept the wrong kind of result — a picture
        # where its judge produced a mesh — has nothing to show.
        mesh = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(mesh.id, artifacts="image")
        self.assertFalse(review_mod.review_owed(mesh, ledger_mod.load(self.ledger_file)))
        # A programmatic picture operation is judged exactly by its own
        # checker; it is not a generation result and is never owed one.
        imgop = self.cases["action:palette-snap"]
        self.assertNotEqual(imgop.judge, "picture")
        self._record(imgop.id)
        self.assertFalse(review_mod.review_owed(imgop, ledger_mod.load(self.ledger_file)))

    def test_review_owed_includes_denoise(self):
        """The denoise case's output is a model workflow's picture, so a
        fresh judged run of it is owed the VL review like the other
        picture workflows — the review machinery already carries its
        scenario and its no-prompt wording (see the template tests)."""
        case = self.cases["workflow:scunet-denoise"]
        self.assertEqual(case.judge, "denoise")
        self.assertIn("denoise", review_mod.REVIEWABLE_JUDGES)
        self.assertTrue(case.scenario)
        self._record(case.id, request={"prompt": None, "workflow": "scunet-denoise"})
        self.assertTrue(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    def test_review_owed_includes_inpaint_and_wangmask(self):
        """Issue #1070: the masked workflow cases' checkers prove the
        mask was honoured and the materials landed, and they name what
        they do not prove. A fresh judged run is owed the VL review of
        that half, and coverage reads the same set, so the gap is
        visible as a review still owed."""
        from depthdriver.smoke import coverage as coverage_mod

        inpaint = self.cases["workflow:proportion-fix"]
        self.assertEqual(inpaint.judge, "inpaint")
        self.assertIn("inpaint", review_mod.REVIEWABLE_JUDGES)
        self.assertIn("plain green", inpaint.scenario)
        self._record(inpaint.id)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(inpaint, doc))
        self.assertEqual(coverage_mod.review_state(inpaint, doc), "awaiting")
        wang = self.cases["workflow:wang-masked-edit"]
        self.assertEqual(wang.judge, "wangmask")
        self.assertIn("wangmask", review_mod.REVIEWABLE_JUDGES)
        self.assertIn("soft, gradual join", wang.scenario)
        self._record(wang.id)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(wang, doc))
        self.assertEqual(coverage_mod.review_state(wang, doc), "awaiting")

    # -- the media judges: meshes, video and audio are owed, and are
    # reviewed through the pictures the review step makes of them
    def test_review_owed_includes_the_media_judges(self):
        """A mesh, video or audio case whose freshest run is judged and
        kept its result is owed the VL review like a picture case —
        the review sees the result through the pictures the media module makes
        of it. The video and audio machine verdicts are `unjudged`,
        which is a judged word: the case ran, and its result is
        exactly what the review exists to look at."""
        mesh = self.cases["workflow:hunyuan-2.0-mv"]
        self.assertEqual(mesh.judge, "mesh")
        self.assertTrue(mesh.scenario)
        self._record(mesh.id, artifacts="mesh")
        self.assertTrue(review_mod.review_owed(mesh, ledger_mod.load(self.ledger_file)))
        video = self.cases["workflow:wan2.2-ti2v-5b"]
        self.assertEqual(video.judge, "video")
        self._record(video.id, verdict="unjudged", artifacts="video")
        self.assertTrue(review_mod.review_owed(video, ledger_mod.load(self.ledger_file)))
        audio = self.cases["workflow:stable-audio-3"]
        self.assertEqual(audio.judge, "audio")
        self._record(audio.id, verdict="unjudged", artifacts="sound")
        self.assertTrue(review_mod.review_owed(audio, ledger_mod.load(self.ledger_file)))
        for judge in ("mesh", "video", "audio"):
            self.assertIn(judge, review_mod.REVIEWABLE_JUDGES)

    def test_mesh_review_asks_over_clay_renders(self):
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        seen = {}

        def ask(picture, prompt):
            seen["picture"], seen["prompt"] = picture, prompt
            seen["sheet_exists"] = Path(picture).is_file()
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        # the four clay views went up as one numbered sheet, captioned
        # as what they are, under the mesh scenario's words
        self.assertTrue(seen["sheet_exists"])
        self.assertTrue(seen["picture"].name.endswith("-sheet.png"))
        self.assertIn("plain grey clay", seen["prompt"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")

    def test_mesh_review_no_without_a_checkable_claim_does_not_flag(self):
        # Since #799 a mesh No raises suspicions, not a flag: this
        # reply's explanation names no defect a geometry check can
        # settle (it is a picture edit's complaint, about a circle and
        # smeared edges), so the fail records, the suspicion stands
        # unverified on the review record, and no note is written.
        # (Before corroboration, a mesh No flagged exactly like a
        # picture No — the unmediated step #791 located as the disease.
        # The corroborated-flag and structural-flag paths are covered
        # in tests/unit/test_mesh_review.py.)
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        outcome = self._reviews(case.id, ask=lambda p, t: self.ONE_NO)
        self.assertEqual(outcome["results"][0]["outcome"], "fail")
        self.assertFalse(outcome["results"][0]["flagged"])
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        block = entry["review"]["corroboration"]
        self.assertEqual(block["state"], "unverified")
        self.assertFalse(block["flag_written"])

    # The opening of the hunyuan-2.1 mesh review's recorded reply
    # (issue #709), trimmed: all three questions answered, in prose
    # sentences, with no Final Answer statement — the shape that
    # recorded as "couldn't judge" on a run the model had plainly
    # judged. The parser still refuses it (no guessing from prose,
    # issue #559); the review step's answer is to ask once more.
    ESSAY_NO = ("No, the test did not successfully perform the requested work.\n\n"
                "The result does not look correct, and the image contains generation "
                "errors and evidence of model failures.\n\n"
                "Explanation:\n\n"
                "1. The model failed to generate a coherent, single 3D body. Instead, "
                "it produced four separate, disconnected views that are not part of a "
                "single, unified mesh.")

    def test_parse_essay_answers_stay_unread(self):
        answers, _ = review_mod.parse_reply(self.ESSAY_NO)
        self.assertIsNone(answers)

    def test_unreadable_reply_is_asked_once_more(self):
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return self.ESSAY_NO if len(seen) == 1 else self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertEqual(len(seen), 2)
        # the second ask is the same review, with the note that the
        # first reply could not be read, carried before /no_think
        self.assertIn("could not be read", seen[1])
        self.assertIn("Final Answer", seen[1])
        self.assertTrue(seen[1].endswith("/no_think"))
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertEqual(entry["review"]["asks"], 2)

    def test_a_second_unreadable_reply_records_unparseable(self):
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return self.ESSAY_NO

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        self.assertEqual(len(seen), 2)
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["asks"], 2)

    # The recorded no-verdict replies of issue #810, recovered verbatim
    # from the laptop's smoke ledger (the unparseable review records of
    # 2026-12-08, kept in the live ledger and the #709 proof copy; the
    # hunyuan-2.1 reply is trimmed — opening and loop tail — the way
    # ESSAY_NO above is trimmed). Every one judged substantively — an
    # all-No verdict with real defect descriptions — and every one
    # ignored the reply contract's form entirely: no Final Answer
    # statement, no answer-shaped lines, the overall No stated as a
    # prose sentence. That is model reply-shape drift, not a parser
    # near-miss: the parser accepts every shape the contract names
    # (test_parse_final_answer_variants) and prose whose lines answer
    # (test_parse_messy_prose); these replies use none of them. The
    # sentence-form overall No is deliberately not taken at face value
    # either — a sentence opening on "No" is ambiguous in a reviewer's
    # mouth ("No errors are visible" is a pass sentiment), and the
    # bare-No exception is reserved for the bare word. The treatment
    # for drift is the one #709 built: ask once more. These fixtures
    # pin the classification — the recorded replies stay unread by the
    # parser, and the review step's answer stays the re-ask.
    RECORDED_NO_VERDICT = {
        "workflow:hunyuan-2.0-mv-turbo": """No, the test did not successfully perform the requested work.

The result does not look correct, and there is clear evidence of generation errors and model failures.

Here is why:

1.  **The results are not coherent 3D bodies.** The 3D models shown in panels 1, 2, 3, and 4 are not solid, coherent representations of a single, unified body. They appear to be separate, disconnected parts or malformed geometry. For example, the "left view" (panel 2) shows a torso that is unnaturally thin and elongated, with legs that are not connected to the torso in a natural way. The "back view" (panel 3) has a torso that is too wide and a head that is misaligned. The "top view" (panel 4) shows a torso that is not centered and has an unnatural, asymmetrical shape.

2.  **The results do not match the reference views.** The 3D models are clearly incorrect in their proportions and structure compared to the reference images (5, 6, 7, 8). The reference images show a simple, stylized figure with a consistent, clean silhouette. The 3D results fail to capture this simplicity and consistency. For instance, the reference front view (5) shows a figure with a square torso and straight legs, while the result (1) has a more complex, blocky torso and legs that appear to be misaligned.

3.  **The results contain generation errors.** The 3D models show signs of model failure, such as collapsed geometry, paper-thin surfaces, and missing parts. The "left view" (2) has a torso that appears to be melting or collapsing, and the "back view" (3) has a torso that is too wide and a head that is misaligned. The "top view" (4) shows a torso that is not centered and has an unnatural, asymmetrical shape.

In summary, the test did not successfully perform the requested work because the 3D results are not coherent, do not match the reference views, and contain generation errors.""",
        "workflow:pixal3d-mv": """No, the test did not successfully perform the requested work.

The results (1-4) are not coherent 3D bodies. They are flat, 2D silhouettes or wireframe-like representations, not solid 3D meshes as requested. The “mesh” in the results is not a volumetric, solid object but rather a flat projection or a wireframe outline. The prompt specifically asked for a “three-dimensional body” with “no collapsed, melted or paper-thin geometry,” which these results fail to achieve.

The results do not match the reference views (5-8) in terms of form or perspective. For example:
- Result 1 (front) is a flat silhouette with arms extended, while Reference 5 (front) shows a more compact, upright figure with one arm extended.
- Result 2 (left) is a flat silhouette with legs spread, while Reference 6 (left) shows a more upright, narrow figure.
- Result 3 (back) is a flat silhouette with arms extended, while Reference 7 (back) shows a more compact, upright figure.
- Result 4 (top) is a flat, wireframe-like representation, while Reference 5-8 are solid, 2D silhouettes.

The results are not clear of generation errors. They are not solid 3D bodies, but rather flat, 2D representations. The prompt specifically asked for a “three-dimensional body,” which these results do not fulfill.

In summary, the results are not coherent 3D bodies, do not match the reference views, and are not solid 3D meshes as requested. Therefore, the test did not successfully perform the requested work.""",
        "action:smooth@boss/model": """No, the test did not successfully perform the requested work.

The result does not look correct, and the image contains generation errors and evidence of model failures.

Explanation:

The prompt specifically requested a “smooth action” — a process that should have taken the existing 3D body and smoothed it while preserving its form and proportions. The results, however, show that the smoothing was not applied correctly. Instead of a clean, even shape, the model has distorted the original mesh significantly.

- In the front view (1), the torso and limbs appear unnaturally elongated and misshapen, with the arms and legs looking stretched and the overall silhouette distorted.
- In the left view (2), the body is compressed and the proportions are off, with the head and upper torso appearing to collapse inward.
- In the back view (3), the back is severely warped, with the spine and shoulder blades appearing to melt or collapse into the torso.
- In the top view (4), the entire body is flattened and distorted, with the limbs appearing to merge and the head being crushed.

These are clear signs of model failure — the smoothing process did not preserve the original shape but instead caused deformation, pinching, and collapse. The result is not a “cleaner, more even shape” as requested, but rather a distorted, melted version of the original mesh. The prompt asked for a “clean readable silhouette” and “consistent lighting,” which are also compromised by the severe distortions.

Therefore, the test failed to perform the requested work, the result is incorrect, and the image contains clear generation errors.""",
    }
    RECORDED_LOOP_NO_VERDICT = """No, the test did not successfully perform the requested work.

The result does not look correct, and the image contains generation errors and evidence of model failures.

Explanation:

1.  The model failed to generate a coherent, single 3D body. Instead, it produced four separate, disconnected views (front, left, back, top) that are not part of a single, unified mesh. The prompt asked for a 3D body, and the results show four distinct renderings, not a single 3D model.

2.  The model misinterpreted the reference image. The reference (image 5) shows a simple, flat, 2D silhouette of a person with one arm extended. The model's output (images 1-4) is a 3D model, but it does not match the reference. The reference shows a person with one arm extended to the side, while the model's front view (image 1) shows the arm extended to the side, but the back view (image 3) shows the arm extended to the side as well, which is inconsistent with the refer

[…the reply loops from here, repeating one sentence for tens of thousands of characters; its recorded tail reads:]

… 3D body with the correct proportions and shape. The model also failed to generate a 3D body with the correct proportions and shape. The model also failed to generate a 3D body with the correct proportions and shape. The model also failed to generate a 3D body with the correct proportions and shape. The model also failed to generate a 3D body with the correct proportions and shape. The model also failed to generate a"""

    def test_recorded_no_verdict_replies_stay_unread(self):
        for case_id, reply in self.RECORDED_NO_VERDICT.items():
            answers, _ = review_mod.parse_reply(reply)
            self.assertIsNone(answers, case_id)
            self.assertIsNone(review_mod.summary_verdict(reply), case_id)
        answers, _ = review_mod.parse_reply(self.RECORDED_LOOP_NO_VERDICT)
        self.assertIsNone(answers)
        self.assertIsNone(review_mod.summary_verdict(self.RECORDED_LOOP_NO_VERDICT))

    def test_a_recorded_no_verdict_reply_is_asked_once_more(self):
        # The case's own recorded drift reply, answered by an in-form
        # second reply: the review judges, and the record shows both
        # asks — the #709 treatment applied to #810's evidence.
        case = self.cases["workflow:hunyuan-2.0-mv-turbo"]
        self._record(case.id, artifacts="mesh")
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return (self.RECORDED_NO_VERDICT["workflow:hunyuan-2.0-mv-turbo"]
                    if len(seen) == 1 else self.ALL_YES)

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertEqual(len(seen), 2)
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["asks"], 2)

    def test_a_bare_overall_no_is_not_asked_again(self):
        # The bare-No exception stands on the first reply: it is a
        # failed review on its face, and the retry is only for a
        # reply that stated nothing readable at all.
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return "No.\n\nThe body is wrong in every view."

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "fail")
        self.assertEqual(len(seen), 1)

    def test_mesh_scenarios_carry_the_clay_views_note(self):
        # Every mesh-judged case's review prompt carries the words
        # that preempt the three recorded misreads (issue #709): the
        # four panels are one body, a view shows only its side, and
        # the clay has no face or features to miss.
        for case_id in ("workflow:hunyuan-2.1", "workflow:hi3d-int8",
                        "action:body", "action:smooth", "action:edit"):
            case = self.cases[case_id]
            entry = self._record(case.id)
            text = review_mod.assemble_prompt(case, entry, [], result_count=4)
            self.assertIn("ONE single body", text, case_id)
            self.assertIn("not separate results", text, case_id)
            self.assertIn("front three-quarter", text, case_id)
            self.assertIn("never a face", text, case_id)
            self.assertIn("pose done right", text, case_id)
            self.assertIn("no face, no features", text, case_id)

    def test_a_new_shape_no_flags_with_the_defect_not_the_recitation(self):
        # The flag a new-shape No raises (#559): its Why line is the
        # short defect explanation — the scenario and the verbatim
        # prompt the model was shown never reach the note.
        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        outcome = self._reviews(case.id, ask=lambda p, t: self.NEW_SHAPE_NO)
        self.assertEqual(outcome["results"][0]["outcome"], "fail")
        self.assertTrue(outcome["results"][0]["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["explanation"],
                         "Panel 1: the circle is still blue; the edit was asked to make it yellow.")
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        self.assertIn("Why: Panel 1: the circle is still blue", notes[0]["text"])
        self.assertNotIn(case.scenario, notes[0]["text"])
        self.assertNotIn(cases_mod.STILL_PROMPT, notes[0]["text"])

    def test_audio_review_asks_over_the_drawn_sound(self):
        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, verdict="unjudged", artifacts="sound")
        seen = {}

        def ask(picture, prompt):
            seen["picture"], seen["prompt"] = picture, prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        # one result panel and no references: the drawn sound itself
        # is the picture sent, and the prompt carries the audio
        # scenario's own statement of what cannot be judged from it
        self.assertEqual(seen["picture"].name, "audio.png")
        self.assertIn("cannot be listened to here", seen["prompt"])
        self.assertIn("cannot be judged from this picture", seen["prompt"])

    def test_video_review_asks_over_sampled_frames(self):
        """End to end, with ffmpeg's own moving test source as the
        clip: the review is asked over a sheet of frames the sampler
        picked from across the clip, under the video scenario."""
        from depthdriver.clip import have_ffmpeg

        if not have_ffmpeg():
            self.skipTest("ffmpeg not installed")
        import subprocess

        from depthdriver.clip import ffmpeg_path

        case = self.cases["workflow:wan2.2-ti2v-5b"]
        self._record(case.id, verdict="unjudged", artifacts="video")
        kept = (self.base / "smoke-artifacts" / artifacts_mod.case_key(case.id)
                / "latest" / "out.mp4")
        subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc2=duration=2:size=128x128:rate=10",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(kept)], check=True)
        seen = {}

        def ask(picture, prompt):
            seen["picture"], seen["prompt"] = picture, prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertTrue(seen["picture"].name.endswith("-sheet.png"))
        self.assertIn("frames sampled from across the finished clip", seen["prompt"])

    def test_a_video_review_that_cannot_sample_is_an_error_and_stays_owed(self):
        """Sampling needs ffmpeg; without it the review could not run —
        an error about the review step, recorded as such, with the
        case still owed. Never a silent pass."""
        from unittest import mock

        from depthdriver.clip import NeedsFFmpeg

        case = self.cases["workflow:wan2.2-ti2v-5b"]
        self._record(case.id, verdict="unjudged", artifacts="video")
        with mock.patch("depthdriver.clip.probe", return_value={"format": {"duration": "2.0"}}), \
                mock.patch("depthdriver.clip.edit.frames",
                           side_effect=NeedsFFmpeg("ffmpeg is not installed")):
            outcome = self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        self.assertEqual(outcome["results"][0]["outcome"], "error")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertNotIn("review", entry)
        self.assertTrue(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    # -- references: recorded inputs win; fixtures fill the gap
    def test_recorded_inputs_are_the_references(self):
        case = self.cases["workflow:guide-redraw"]
        kept = self.base / "smoke-artifacts" / artifacts_mod.case_key(case.id) / "inputs"
        kept.mkdir(parents=True, exist_ok=True)
        _checker(kept / "guide.png", size=(64, 64))
        entry = self._record(case.id, inputs=[{"name": "guide.png", "kind": "image", "slot": "inputs",
                                               "path": f"smoke-artifacts/{artifacts_mod.case_key(case.id)}/inputs/guide.png",
                                               "role": "The guide it had to follow"}])
        refs = review_mod.reference_images(case, entry, ledger_file=self.ledger_file,
                                           fixture_paths=self.made)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0][0], kept / "guide.png")
        self.assertEqual(refs[0][1], "the guide it had to follow.")

    def test_fixture_fallback_for_entries_without_inputs(self):
        case = self.cases["workflow:qwen-int8-edit"]
        entry = self._record(case.id)
        self.assertNotIn("inputs", entry)
        refs = review_mod.reference_images(case, entry, ledger_file=self.ledger_file,
                                           fixture_paths=self.made)
        # The fallback rebuilds the fixture the case feeds — the card
        # at its working size (issue #694) — under the card's words.
        self.assertEqual([(p.name, d) for p, d in refs], [("card-1024.png", "the test card.")])

    # -- whole phases against a fake asker
    def test_all_yes_records_a_pass_and_no_flag(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        seen = {}

        def ask(picture, prompt):
            seen["picture"], seen["prompt"] = picture, prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertFalse(outcome["results"][0]["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertEqual(entry["review"]["fingerprint"], entry["fingerprint"])
        self.assertEqual(entry["verdict"], "pass")  # the checkers' word stands
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])
        # one result and no references: the original picture is sent, unsheeted
        self.assertEqual(seen["picture"].name, "out.png")

    def test_a_no_flags_the_entry_under_the_reviews_name(self):
        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        seen = {}

        def ask(picture, prompt):
            seen["picture"], seen["prompt"] = picture, prompt
            return self.ONE_NO

        outcome = self._reviews(case.id, ask=ask)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["answers"]["looks_correct"], False)
        # the result and the card went up as one numbered sheet
        self.assertTrue(seen["picture"].name.endswith("-sheet.png"))
        self.assertIn("Attachment 2: the test card.", seen["prompt"])
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        note = notes[0]
        self.assertTrue(note["flagged"])
        self.assertEqual(note["by"], "VL review")
        self.assertEqual(note["run"]["fingerprint"], entry["fingerprint"])
        self.assertIn("circle is still blue", note["text"])
        # and the coverage counts split the flag out as the review's
        cov = coverage_mod.coverage(ledger_mod.load(self.ledger_file),
                                    notes_mod.load(self.notes_file))
        self.assertEqual(cov["vl_flagged"], 1)
        self.assertEqual(cov["flagged"], 1)
        self.assertIn("Flagged by the VL review: 1", coverage_mod.render_text(cov))

    def test_encode_safe_streams_lets_a_cp1252_console_print_model_prose(self):
        """The reference PC's console is cp1252, which has no arrow: a
        bare print of model prose raises UnicodeEncodeError there. After
        the CLI's stream guard, the same print lands as an escape."""
        import io
        import sys
        from unittest import mock

        raw = io.BytesIO()
        console = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", console):
            with self.assertRaises(UnicodeEncodeError):
                print("the circle → stayed blue", flush=True)
            cli_mod._encode_safe_streams()
            print("the circle → stayed blue", flush=True)  # must not raise
        self.assertIn(rb"the circle \u2192 stayed blue", raw.getvalue())

    def test_review_phase_survives_unencodable_prose_on_a_cp1252_console(self):
        """The live failure of 2026-12-08: a review whose explanation
        held an arrow crashed the progress print on the laptop's cp1252
        console after the review was recorded, and the job exited 1
        over the printing. With the stream guard in place the phase
        completes, the review is on the entry, and the outcome the
        exit code is built from is the review's own."""
        import io
        import sys
        from unittest import mock

        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        reply = ("1. Yes\n2. No\n3. Yes\n"
                 "The requested change was not made: the circle → stayed blue.")
        raw = io.BytesIO()
        console = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", console):
            cli_mod._encode_safe_streams()
            outcome = review_mod.run_reviews(
                [case], client=object(), ledger_file=self.ledger_file,
                notes_file=self.notes_file, progress=print,
                scratch_base=self.base / "run", ask=lambda p, t: reply)
            console.flush()
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "fail")
        self.assertIn(rb"\u2192", raw.getvalue())

    def test_review_phase_guards_a_cp1252_console_itself(self):
        """Issue #809: the live failure in the watch's log — a review
        whose explanation held an arrow crashed on the laptop's cp1252
        console and the case was set aside for the session. The test
        above calls the CLI's stream guard by hand first; this one
        does not: the phase must guard the streams itself, because a
        caller (a resident watch started before the guard existed, or
        any non-CLI caller) may never have run the entry point. The
        explanation carries a battery of characters cp1252 cannot
        encode; the review completes, records, and flags."""
        import io
        import sys
        from unittest import mock

        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        reply = ("1. Yes\n2. No\n3. Yes\n"
                 "The circle → stayed blue: ↔ ✓ ★ ☃ 𝄞 all unmoved.")
        raw = io.BytesIO()
        console = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", console):
            outcome = review_mod.run_reviews(
                [case], client=object(), ledger_file=self.ledger_file,
                notes_file=self.notes_file, progress=print,
                scratch_base=self.base / "run", ask=lambda p, t: reply)
            console.flush()
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "fail")
        self.assertIn("→", entry["review"]["explanation"])
        self.assertIn(rb"\u2192", raw.getvalue())

    def test_a_bare_overall_no_is_a_failed_review_and_flags(self):
        """The shape the live model actually answers in when a result is
        bad: a bare overall "No." and then prose. No per-question split
        can be read, so the answers stay unread — but an overall No is
        a No, and the review fails and flags on its face."""
        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        reply = ("No.\n\nThe test did not successfully perform the requested work. "
                 "The result shows only a yellow circle on a green background; the "
                 "other shapes are gone.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertIsNone(entry["review"]["answers"])
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        self.assertIn("answered No overall", notes[0]["text"])
        self.assertIn("other shapes are gone", notes[0]["text"])

    def test_a_bare_overall_yes_is_not_a_pass(self):
        """Passing is earned in the asked form — three answers. A bare
        overall Yes with prose is recorded as failed to judge, and
        never flags."""
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        outcome = self._reviews(case.id, ask=lambda p, t: "Yes.\n\nEverything looks right.")
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])

    def test_unparseable_is_recorded_as_itself_and_never_flags(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        outcome = self._reviews(case.id, ask=lambda p, t: "The image is interesting.")
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "unparseable")
        self.assertIsNone(entry["review"]["answers"])
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])
        # an unparseable review still answers the owed-ness: no re-ask loop
        self.assertFalse(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    # The recorded hollow pass (issue #684), verbatim from the ledger:
    # the biome/art run of 2026-12-09 06:51, machine-failed as blank,
    # whose review answered all three questions Yes and explained
    # itself with the tail of the review prompt's own reply contract.
    HOLLOW_PASS = ("Final Answer: Yes, Yes, Yes — your three answers, "
                   "in the order the questions were asked.")
    BIOME_PROMPT = ("One seamless texture: a grassy meadow floor of dense green "
                    "grass blades and soft clover, top-down, filling the whole frame.")

    def test_the_recorded_hollow_pass_records_unparseable(self):
        """The recorded case itself: the run is the machine-failed
        blank, the reply is the recorded one, and the review must no
        longer stand as a pass — it records as failed to judge, its
        answers unread, the hollow text kept as the evidence, and it
        is not re-asked (a parsed verdict never is)."""
        case = self.cases["action:generate@biome/art"]
        self._record(case.id, verdict="fail",
                     request={"prompt": self.BIOME_PROMPT, "negative": None,
                              "seed": cases_mod.SEED, "size": [512, 512],
                              "workflow": "fake", "settings": {}, "models": []})
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return self.HOLLOW_PASS

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        self.assertEqual(len(seen), 1)  # a parsed pass is never re-asked
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        review = entry["review"]
        self.assertEqual(review["outcome"], "unparseable")
        self.assertIsNone(review["answers"])
        self.assertEqual(review["explanation"],
                         "your three answers, in the order the questions were asked.")
        self.assertIn("repeats the review prompt's own words", review["hollow"])
        self.assertEqual(entry["verdict"], "fail")  # the checkers' word stands
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])
        # the failed judgement still answers the owed-ness: no loop
        self.assertFalse(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    def test_a_content_bearing_pass_stands_clean(self):
        """A pass whose explanation accounts for the picture — it
        names what the run was asked to show and where it sits —
        stands as a pass, exactly as the silent contract pass does."""
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        reply = ("Final Answer: Yes, Yes, Yes\n"
                 "The potion bottle stands centred on the plain background, "
                 "the cork seated and the glass unbroken, with no smearing "
                 "at the edges.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertEqual(entry["review"]["answers"],
                         {"performed": True, "looks_correct": True, "clear": True})
        self.assertNotIn("hollow", entry["review"])
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])

    def test_a_pass_explanation_that_engages_nothing_is_hollow(self):
        """A pass explained only in the review's own meta-words —
        nothing the picture was asked to show, no place in the frame —
        is the same failure in other words: recorded as failed to
        judge, never as a clean pass."""
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        reply = "Final Answer: Yes, Yes, Yes\nEverything looks correct and clear."
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertIn("names nothing the picture was asked to show",
                      entry["review"]["hollow"])
        self.assertIsNone(entry["review"]["answers"])

    def test_the_recorded_hollow_pass_records_unparseable_for_audio(self):
        """The media extension (issue #923): the recorded hollow reply
        on an audio case is the same failure as on a still — the
        review failed to judge, its answers unread, the hollow text
        kept as the evidence, worded for what the model was shown
        (a drawing of the sound), and it is not re-asked."""
        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, verdict="unjudged", artifacts="sound")
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return self.HOLLOW_PASS

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        self.assertEqual(len(seen), 1)  # a parsed pass is never re-asked
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        review = entry["review"]
        self.assertEqual(review["outcome"], "unparseable")
        self.assertIsNone(review["answers"])
        self.assertEqual(review["explanation"],
                         "your three answers, in the order the questions were asked.")
        self.assertIn("repeats the review prompt's own words", review["hollow"])
        self.assertIn("describing what it was shown", review["hollow"])
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])
        # the failed judgement still answers the owed-ness: no loop
        self.assertFalse(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    def test_the_recorded_hollow_pass_records_unparseable_for_video(self):
        """The media extension on the video path: the review is asked
        over sampled frames of a real clip, and the recorded hollow
        reply records as failed to judge there too."""
        from depthdriver.clip import have_ffmpeg

        if not have_ffmpeg():
            self.skipTest("ffmpeg not installed")
        import subprocess

        from depthdriver.clip import ffmpeg_path

        case = self.cases["workflow:wan2.2-ti2v-5b"]
        self._record(case.id, verdict="unjudged", artifacts="video")
        kept = (self.base / "smoke-artifacts" / artifacts_mod.case_key(case.id)
                / "latest" / "out.mp4")
        subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc2=duration=2:size=128x128:rate=10",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(kept)], check=True)
        outcome = self._reviews(case.id, ask=lambda p, t: self.HOLLOW_PASS)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        review = entry["review"]
        self.assertEqual(review["outcome"], "unparseable")
        self.assertIsNone(review["answers"])
        self.assertIn("describing what it was shown", review["hollow"])
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])

    def test_a_pass_explanation_that_engages_nothing_is_hollow_for_audio(self):
        """The second hollow shape on a media pass: an explanation in
        the review's own meta-words names nothing the result was
        asked to show — the media wording of the same line a still
        records."""
        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, verdict="unjudged", artifacts="sound")
        reply = "Final Answer: Yes, Yes, Yes\nEverything looks correct and clear."
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertIn("names nothing the result was asked to show",
                      entry["review"]["hollow"])
        self.assertIsNone(entry["review"]["answers"])

    def test_a_content_bearing_pass_stands_clean_for_audio(self):
        """A media pass whose explanation accounts for what was
        shown — it names what the run was asked to produce and where
        it sits in the drawing — stands as a pass, exactly as the
        still's does."""
        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, verdict="unjudged", artifacts="sound",
                     request={"prompt": "A short wooden door creak, then a heavy "
                                        "thud and a settling rattle.",
                              "negative": None, "seed": cases_mod.SEED,
                              "size": [512, 512], "workflow": "fake",
                              "settings": {}, "models": []})
        reply = ("Final Answer: Yes, Yes, Yes\n"
                 "The creak sweeps up across the top of the frame, the thud "
                 "lands as one dense burst in the middle, and the rattle "
                 "trails off toward the bottom edge.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertEqual(entry["review"]["answers"],
                         {"performed": True, "looks_correct": True, "clear": True})
        self.assertNotIn("hollow", entry["review"])

    def test_a_content_bearing_pass_stands_clean_for_video(self):
        """The content-bearing shape on the video path: the
        explanation names what the clip was asked to show and where
        it sits in the sampled frames, and the pass stands."""
        from depthdriver.clip import have_ffmpeg

        if not have_ffmpeg():
            self.skipTest("ffmpeg not installed")
        import subprocess

        from depthdriver.clip import ffmpeg_path

        case = self.cases["workflow:wan2.2-ti2v-5b"]
        self._record(case.id, verdict="unjudged", artifacts="video",
                     request={"prompt": "A paper boat drifts across a still "
                                        "pond, turning slowly toward the camera.",
                              "negative": None, "seed": cases_mod.SEED,
                              "size": [512, 512], "workflow": "fake",
                              "settings": {}, "models": []})
        kept = (self.base / "smoke-artifacts" / artifacts_mod.case_key(case.id)
                / "latest" / "out.mp4")
        subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc2=duration=2:size=128x128:rate=10",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(kept)], check=True)
        reply = ("Final Answer: Yes, Yes, Yes\n"
                 "The boat is on the pond in every sampled frame, turning "
                 "slowly at the centre, its edges clean against the water "
                 "from the first frame to the last.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertNotIn("hollow", entry["review"])

    def test_hollow_pass_reason_media_wording(self):
        """The validator's media wording, directly: the same two
        hollow shapes a still records, in the words a media record
        carries — and an engaging explanation is clean in any kind."""
        vocab = review_mod._content_words({"request": {"prompt": self.BIOME_PROMPT}}, [])
        echo = review_mod.hollow_pass_reason(
            "your three answers, in the order the questions were asked.", set(), "video")
        self.assertIn("describing what it was shown", echo)
        self.assertEqual(
            review_mod.hollow_pass_reason(
                "Everything looks correct and clear.", vocab, "sound"),
            "the explanation names nothing the result was asked to show")
        self.assertIsNone(review_mod.hollow_pass_reason(
            "Panel 2 matches the card: the grass runs to every edge.", vocab, "video"))
        # the still's words are the default and stand unchanged
        self.assertIn("describing the picture", review_mod.hollow_pass_reason(
            "your three answers, in the order the questions were asked.", set()))

    def test_the_mesh_path_is_not_validated(self):
        """The boundary: the same hollow reply on a mesh case records
        exactly as it did before this change — the mesh review path
        is being rebuilt under #791, and this fix does not touch it."""
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        outcome = self._reviews(case.id, ask=lambda p, t: self.HOLLOW_PASS)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertNotIn("hollow", entry["review"])

    def test_a_fail_is_not_validated(self):
        """The validation guards passes only: a No stands on its
        answer and flags, whatever its explanation does — un-flagging
        a bad result over a badly explained No would invert the
        failure this fix exists for."""
        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        reply = ("Final Answer: Yes, No, Yes\n"
                 "your three answers, in the order the questions were asked.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "fail")
        self.assertTrue(outcome["results"][0]["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertNotIn("hollow", entry["review"])

    def test_hollow_pass_reason_edges(self):
        """The validator's own edges, directly: silence is the
        contract's pass shape and is never hollow; with no content
        words to test against (a run that sent no prompt), engagement
        goes untested rather than failed — but the prompt's own words
        are hollow at any vocabulary."""
        vocab = review_mod._content_words({"request": {"prompt": self.BIOME_PROMPT}}, [])
        self.assertIsNone(review_mod.hollow_pass_reason("", vocab))
        self.assertIsNone(review_mod.hollow_pass_reason(
            "Everything looks correct and clear.", set()))
        self.assertIsNotNone(review_mod.hollow_pass_reason(
            "your three answers, in the order the questions were asked.", set()))
        self.assertIsNone(review_mod.hollow_pass_reason(
            "Panel 2 matches the card: the grass runs to every edge.", vocab))

    def test_force_re_reviews_a_reviewed_run(self):
        """A run carrying its review is not owed — until forced: re-asking
        after the review step itself changed is what --force is for, and
        the new review replaces the old on the same run."""
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        outcome = self._reviews(case.id, ask=lambda p, t: self.ONE_NO)
        self.assertEqual(outcome["results"][0]["outcome"], "not-owed")
        forced = review_mod.run_reviews([case], client=object(), ledger_file=self.ledger_file,
                                        notes_file=self.notes_file, progress=lambda s: None,
                                        scratch_base=self.base / "run3",
                                        ask=lambda p, t: self.ONE_NO, force=True)
        self.assertEqual(forced["results"][0]["outcome"], "fail")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "fail")

    def test_a_review_that_cannot_run_is_recorded_on_the_entry(self):
        """Issue #466: a review whose making fails — here the drawn
        sound's ffmpeg step, planted with the laptop's own error —
        leaves the failure on the case entry (the review was
        attempted, it failed, and why) instead of only in the log,
        while the case stays owed; a later review that runs clears
        the record by replacing it with itself."""
        from unittest import mock

        from depthdriver.clip import ClipError

        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, artifacts="sound")
        planted = ClipError("ffmpeg failed: Error opening output files: No such file or directory")
        with mock.patch.object(media_mod, "audio_picture", side_effect=planted):
            outcome = self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        self.assertEqual(outcome["results"][0]["outcome"], "error")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertNotIn("review", entry, entry)
        failure = entry.get("review_error") or {}
        self.assertEqual(failure.get("fingerprint"), entry["fingerprint"], entry)
        self.assertIn("Error opening output files",
                      " ".join(failure.get("problems") or []), entry)
        # the record is a trace, not a verdict: the case stays owed
        self.assertTrue(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))
        # and a review that does run supersedes the failure record
        outcome = self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertNotIn("review_error", entry, entry)

    def test_a_failed_to_judge_review_carries_the_contract(self):
        """Issue #812: a review that failed to judge records the review
        contract that failed it — the version is the record's own word
        for which review path produced it — and, under that same
        contract, the case is settled: no loop."""
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        outcome = self._reviews(case.id, ask=lambda p, t: "I cannot determine this from the image.")
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "unparseable")
        self.assertEqual(entry["review"]["contract"], review_mod.CONTRACT_VERSION)
        doc = ledger_mod.load(self.ledger_file)
        self.assertFalse(review_mod.review_owed(case, doc))
        self.assertFalse(review_mod.contract_returned(case, doc))

    def test_a_moved_contract_reopens_a_failed_to_judge_review_only(self):
        """Issue #812: when the review path's version moves — a fix to
        the prompt, the parse, the validations — a case whose review
        failed to judge under the old contract is owed a review the
        new path can judge. Genuine verdicts are not un-judged by the
        move: a pass still stands, and a fail still stands (a failed
        verdict is not a blockage and must not loop)."""
        from unittest import mock

        unjudged = self.cases["workflow:qwen-int8"]
        self._record(unjudged.id)
        self._reviews(unjudged.id, ask=lambda p, t: "I cannot determine this from the image.")
        passed = self.cases["workflow:qwen-int8-edit"]
        self._record(passed.id)
        self._reviews(passed.id, ask=lambda p, t: self.ALL_YES)
        failed = self.cases["workflow:sdxl"]
        self._record(failed.id)
        self._reviews(failed.id, ask=lambda p, t: self.ONE_NO)
        doc = ledger_mod.load(self.ledger_file)
        for case in (unjudged, passed, failed):
            self.assertFalse(review_mod.review_owed(case, doc), case.id)
        with mock.patch.object(review_mod, "CONTRACT_VERSION",
                               review_mod.CONTRACT_VERSION + 1):
            doc = ledger_mod.load(self.ledger_file)
            self.assertTrue(review_mod.review_owed(unjudged, doc))
            self.assertTrue(review_mod.contract_returned(unjudged, doc))
            self.assertFalse(review_mod.review_owed(passed, doc))
            self.assertFalse(review_mod.contract_returned(passed, doc))
            self.assertFalse(review_mod.review_owed(failed, doc))
            self.assertFalse(review_mod.contract_returned(failed, doc))

    def test_a_pre_version_failed_to_judge_review_reopens(self):
        """Issue #812: ledgers written before the contract version
        existed carry reviews with no version at all. A failed-to-judge
        one reads as older than any current contract — which is the
        truth — so the case is owed again under the current code; a
        pre-version verdict still stands."""
        case = self.cases["workflow:qwen-int8"]
        entry = self._record(case.id)
        review = {"at": "2026-12-07T10:05:00+00:00", "fingerprint": entry["fingerprint"],
                  "workflow": "qwen3-vl-int8", "model": "m.gguf",
                  "outcome": "unparseable", "answers": None, "explanation": ""}
        review_mod.record_review(case.id, review, self.ledger_file)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(case, doc))
        self.assertTrue(review_mod.contract_returned(case, doc))
        verdict = self.cases["workflow:qwen-int8-edit"]
        entry = self._record(verdict.id)
        review = {"at": "2026-12-07T10:05:00+00:00", "fingerprint": entry["fingerprint"],
                  "workflow": "qwen3-vl-int8", "model": "m.gguf",
                  "outcome": "fail",
                  "answers": {"performed": False, "looks_correct": True, "clear": True},
                  "explanation": "Nothing was drawn."}
        review_mod.record_review(verdict.id, review, self.ledger_file)
        doc = ledger_mod.load(self.ledger_file)
        self.assertFalse(review_mod.review_owed(verdict, doc))
        self.assertFalse(review_mod.contract_returned(verdict, doc))

    def test_a_review_error_carries_the_contract(self):
        """Issue #812: the review-that-could-not-run record names the
        contract too, so the failure's trace says which review path
        failed, not just that one did."""
        from unittest import mock

        from depthdriver.clip import ClipError

        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, artifacts="sound")
        planted = ClipError("ffmpeg failed: Error opening output files")
        with mock.patch.object(media_mod, "audio_picture", side_effect=planted):
            outcome = self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        self.assertEqual(outcome["results"][0]["outcome"], "error")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review_error"]["contract"], review_mod.CONTRACT_VERSION)

    def test_one_flag_per_failed_review(self):
        case = self.cases["workflow:qwen-int8"]
        entry = self._record(case.id)
        review = {"at": "2026-12-07T10:05:00+00:00", "fingerprint": entry["fingerprint"],
                  "workflow": "qwen3-vl-int8", "model": "m.gguf", "outcome": "fail",
                  "answers": {"performed": False, "looks_correct": True, "clear": True},
                  "explanation": "Nothing was drawn."}
        self.assertIsNotNone(review_mod.flag_review(case, entry, review, notes_file=self.notes_file))
        self.assertIsNone(review_mod.flag_review(case, entry, review, notes_file=self.notes_file))
        self.assertEqual(len(notes_mod.for_case(notes_mod.load(self.notes_file), case.id)), 1)

    def test_a_rerun_makes_the_review_owed_again_and_may_flag_again(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        self._reviews(case.id, ask=lambda p, t: self.ONE_NO)
        self.assertEqual(len(notes_mod.for_case(notes_mod.load(self.notes_file), case.id)), 1)
        # the case runs again (the fake runner): the new entry carries no
        # review — the old one left with the run it judged
        outcome = runner_mod.run_cases([case], client=self.fake, ledger_file=self.ledger_file,
                                       wait_s=0, progress=lambda s: None,
                                       scratch_base=self.base / "run2")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertNotIn("review", entry)
        self.assertTrue(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))
        self._reviews(case.id, ask=lambda p, t: self.ONE_NO)
        self.assertEqual(len(notes_mod.for_case(notes_mod.load(self.notes_file), case.id)), 2)

    # -- the watch's review seat
    def test_watch_reviews_and_sets_aside_a_broken_review(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        watcher = watch_mod.Watcher(self.fake, ledger_file=self.ledger_file,
                                    scratch_base=self.base / "watchrun",
                                    progress=lambda s: None,
                                    review_ask=lambda p, t: self.ALL_YES,
                                    remote_stamp=None)
        self.assertIn(case.id, [c.id for c in watcher.review_owed_cases()])
        self.assertTrue(watcher._run_one_review(case))
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        # a review that cannot run is set aside, not retried in a hot loop
        self._record(case.id)
        broken = watch_mod.Watcher(self.fake, ledger_file=self.ledger_file,
                                   scratch_base=self.base / "watchrun2",
                                   progress=lambda s: None,
                                   review_ask=lambda p, t: (_ for _ in ()).throw(RuntimeError("no review workflow")),
                                   remote_stamp=None)
        self.assertFalse(broken._run_one_review(case))
        self.assertIn(case.id, broken.session_review_failed)
        self.assertNotIn(case.id, [c.id for c in broken.review_owed_cases()])

    def test_watch_review_survives_unencodable_prose_on_a_cp1252_console(self):
        """Issue #809 through the seat that actually crashed: the
        watch's own review step, printing with the real print onto a
        cp1252 console, with no stream guard applied by any entry
        point first. The review records and the case is NOT set aside
        as a review that could not run."""
        import io
        import sys
        from unittest import mock

        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        reply = ("1. Yes\n2. No\n3. Yes\n"
                 "The circle → stayed blue: ↔ ✓ ★ ☃ 𝄞 all unmoved.")
        watcher = watch_mod.Watcher(self.fake, ledger_file=self.ledger_file,
                                    scratch_base=self.base / "watchrun809",
                                    progress=print,
                                    review_ask=lambda p, t: reply,
                                    remote_stamp=None)
        raw = io.BytesIO()
        console = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", console):
            self.assertTrue(watcher._run_one_review(case))
            console.flush()
        self.assertNotIn(case.id, watcher.session_review_failed)
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "fail")
        self.assertIn(rb"\u2192", raw.getvalue())

    # -- the animation family's asks (issue #877)
    def _record_strips(self, case_id: str, *, names, request, inputs=()) -> dict:
        """A kept animation-family run on the ledger, in the runner's
        shape: the named pictures as its results, and — when given —
        the named strips as its recorded inputs (what a setup job
        made and fed forward). Each picture is a 256×64 strip of
        four square frames."""
        case = self.cases[case_id]
        key = artifacts_mod.case_key(case_id)
        entry = {"at": "2026-12-07T10:00:00+00:00", "machine": "testbox", "by": None,
                 "verdict": "pass", "fingerprint": case.fingerprint,
                 "problems": [], "measurements": {}, "notProven": [],
                 "profile": "profile-16gb", "vram_mib": None, "seconds": 1.0,
                 "request": request, "artifacts": [],
                 "fail_artifacts": [], "fail_at": None, "fail_request": None}

        def _refs(slot, names, role=None):
            folder = self.base / "smoke-artifacts" / key / slot
            folder.mkdir(parents=True, exist_ok=True)
            out = []
            for name in names:
                Image.new("RGBA", (256, 64), (200, 180, 160, 255)).save(folder / name)
                ref = {"name": name, "kind": "image", "slot": slot,
                       "path": f"smoke-artifacts/{key}/{slot}/{name}"}
                if role:
                    ref["role"] = role
                out.append(ref)
            return out

        entry["artifacts"] = _refs("latest", names)
        if inputs:
            entry["inputs"] = _refs("inputs", inputs,
                                    role="Made by a setup job, then fed to this action")
        ledger_mod.record(case_id, entry, self.ledger_file)
        return entry

    def test_strip_sheet_stacks_panels_whole_and_numbers_frames(self):
        # A strip keeps its native size in the stack (never fitted
        # into a square cell), a row of square frames is numbered
        # beneath it, and a panel that is not such a row gets no
        # numbers — only its caption band.
        strip = self.base / "down-sheet.png"
        Image.new("RGBA", (256, 64), (200, 180, 160, 255)).save(strip)
        plain = self.base / "plain.png"
        Image.new("RGB", (100, 80), (40, 40, 200)).save(plain)
        out = review_mod.build_strip_sheet(
            [strip, plain], self.base / "stack.png",
            captions=["RESULT — the down facing's strip", "RESULT"])
        with Image.open(out) as im:
            self.assertEqual(im.mode, "RGB")
            # width: the widest panel's own; height: strip 64 + its
            # number row 30 + caption 40, then plain 80 + caption 40
            self.assertEqual(im.size, (256, 64 + 30 + 40 + 80 + 40))

    def test_result_captions_name_the_animation_panels(self):
        self.assertEqual(review_mod._result_caption(Path("down_left-sheet.png")),
                         "RESULT — the down-left facing's strip of frames, "
                         "in order left to right")
        self.assertEqual(review_mod._result_caption(Path("subject-sheet-walk.png")),
                         "RESULT — the packed sheet of the 'walk' clip's frames, "
                         "in order left to right")
        self.assertEqual(review_mod._result_caption(Path("out.png")), "RESULT")

    def test_animate_review_asks_over_labelled_strips_at_full_width(self):
        case = self.cases["action:animate"]
        self._record_strips(
            case.id,
            names=["down-sheet.png", "left-sheet.png", "up-sheet.png"],
            request={"action": "animate", "args": {"clip": "walk"}, "prompt": None,
                     "negative": None, "seed": None, "size": None, "workflow": None,
                     "models": [], "settings": {}})
        seen = {}

        def ask(picture, prompt):
            # the sheet lives in the phase's scratch, which the phase
            # removes when it ends — read its size here, inside the ask
            with Image.open(picture) as im:
                seen["size"] = im.size
            seen["prompt"] = prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        # the ask is the strip stack: the strips at their own width,
        # each with its frame numbers and its naming caption
        self.assertEqual(seen["size"], (256, 3 * (64 + 30 + 40)))
        text = seen["prompt"]
        # the prompt slot says what produced the result — no stand-in
        self.assertIn("the animate action takes no prompt", text)
        self.assertIn("Blender rendered the 'walk' clip", text)
        self.assertNotIn(review_mod.NO_PROMPT, text)
        # and names every panel by its facing
        self.assertIn("Panel 1 is the down facing's strip of frames", text)
        self.assertIn("Panel 2 is the left facing's strip of frames", text)
        self.assertIn("Panel 3 is the up facing's strip of frames", text)

    def test_sheet_review_names_the_packed_sheet_and_its_source_strips(self):
        case = self.cases["action:sheet"]
        self._record_strips(
            case.id, names=["subject-sheet-walk.png"],
            request={"action": "sheet", "args": {}, "prompt": None, "negative": None,
                     "seed": None, "size": None, "workflow": None, "models": [],
                     "settings": {},
                     "setups": [{"action": "animate", "args": {"clip": "walk"},
                                 "prompt": None, "negative": None, "seed": None,
                                 "size": None, "workflow": None, "models": [],
                                 "settings": {}}]},
            inputs=["down-sheet.png", "left-sheet.png"])
        seen = {}

        def ask(picture, prompt):
            with Image.open(picture) as im:
                seen["size"] = im.size
            seen["prompt"] = prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertEqual(seen["size"], (256, 3 * (64 + 30 + 40)))
        text = seen["prompt"]
        self.assertIn("the sheet action takes no prompt", text)
        self.assertIn("packed the frames of the approved 'walk' clip", text)
        self.assertNotIn(review_mod.NO_PROMPT, text)
        self.assertIn("Panel 1 is the packed sheet of the 'walk' clip's frames", text)
        self.assertIn("Panel 2 is the down facing's strip of frames, in order "
                      "left to right, from the setup animate run", text)
        # the panel list names the references; the generic section
        # does not repeat the same recorded role for each of them
        self.assertNotIn("additional attached media", text)
        self.assertNotIn("fed to this action", text)

    def test_flatanim_review_reads_the_strip_against_its_scenario(self):
        """The flatanim case's review (issue #1074): the downsheet
        judge proves the packing — the count against the recorded
        spec, the cell geometry, a whole figure in every cell — and
        its declaration names what it does not prove, the drawing
        itself; until now that half went unread, the judge not
        standing in the reviewable set, so the case's scenario rode
        it judged by no one. The case is owed its review like the
        other generation results, and a recorded pass is read
        against its scenario end to end."""
        case = self.cases["action:flatanim"]
        self._record(case.id)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(case, doc))
        seen = {}

        def ask(picture, prompt):
            seen["prompt"] = prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertIn(case.scenario, seen["prompt"])

    def test_a_no_on_an_animation_case_flags_with_the_defect_first(self):
        case = self.cases["action:animate"]
        self._record_strips(
            case.id, names=["down-sheet.png", "left-sheet.png"],
            request={"action": "animate", "args": {"clip": "walk"}, "prompt": None,
                     "negative": None, "seed": None, "size": None, "workflow": None,
                     "models": [], "settings": {}})
        reply = ("Final Answer: Yes, No, Yes\n"
                 "Panel 2, frame 3: the figure's head is missing; every frame "
                 "should show the whole figure.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "fail")
        self.assertTrue(outcome["results"][0]["flagged"])
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        text = notes[0]["text"]
        # the evidence leads; the answers follow, compactly; the
        # questions are nowhere recited
        self.assertLess(text.index("Why: Panel 2, frame 3"), text.index("Answers:"))
        self.assertIn("Answers: Performed Yes · Looks correct No · Clear of errors Yes", text)
        self.assertNotIn("Did the test successfully perform", text)
        self.assertNotIn("Does the result look correct?", text)

    # -- the flag text's shape (issue #877)
    def test_flag_text_leads_with_the_evidence(self):
        text = review_mod._flag_text(
            {"answers": {"performed": True, "looks_correct": False, "clear": True},
             "explanation": "Panel 1: the circle is still blue."})
        lines = text.splitlines()
        self.assertEqual(lines[0],
                         "VL review flagged this result — the reviewing model answered No.")
        self.assertEqual(lines[1], "Why: Panel 1: the circle is still blue.")
        self.assertEqual(lines[2],
                         "Answers: Performed Yes · Looks correct No · Clear of errors Yes")
        self.assertNotIn("Did the test successfully perform the requested work?", text)

    def test_flag_text_truncation_spends_the_limit_on_the_evidence(self):
        # A long explanation is trimmed to the store's limit — and
        # what survives is the verdict and the answers whole, with
        # the evidence cut, not the other way round.
        text = review_mod._flag_text(
            {"answers": {"performed": False, "looks_correct": False, "clear": True},
             "explanation": "defect " * 600})
        self.assertLessEqual(len(text), notes_mod.MAX_TEXT)
        self.assertTrue(text.startswith("VL review flagged this result"))
        self.assertIn("Answers: Performed No · Looks correct No · Clear of errors Yes", text)
        self.assertIn("…", text)

    def test_flag_text_without_a_split_keeps_its_shape(self):
        text = review_mod._flag_text({"answers": None, "explanation": "The body is wrong."})
        self.assertIn("answered No overall", text)
        self.assertIn("Why: The body is wrong.", text)
        self.assertNotIn("Answers:", text)

    # -- arbitration (issue #1236): a failed review's measurable
    # claims, settled against the measurements in the case's own
    # entry — the VL-miss ledger's opposite-sign class (entries
    # 32–37) as fixtures: the guide readings are entries 33/34's own
    # (guide_iou 0.9346, box IoU 0.9883), the noise pair entry 35's
    # (17.5 going in, 1.88 made).

    def _record_measured(self, case_id: str, measurements: dict, *, verdict: str = "pass") -> dict:
        entry = self._record(case_id, verdict=verdict)
        entry["measurements"] = measurements
        ledger_mod.record(case_id, entry, self.ledger_file)
        return entry

    def _failed_review(self, explanation: str) -> dict:
        return {"outcome": "fail",
                "answers": {"performed": False, "looks_correct": False, "clear": True},
                "explanation": explanation}

    def test_arbitration_guide_claim_refuted_by_the_measurements(self):
        case = self.cases["workflow:guide-redraw"]
        entry = {"measurements": {"guide_iou": 0.9346, "guide_box_iou": 0.9883,
                                  "guide_centroid_shift": 0.012}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The proportions are distorted and the silhouette is wrong. "
            "The left arm is raised instead of lowered."))
        self.assertEqual(block["state"], "contradicted")
        refuted = [c for c in block["claims"] if c["outcome"] == arbitrate_mod.REFUTED]
        self.assertEqual(len(refuted), 2)
        self.assertEqual(refuted[0]["measurements"]["guide_iou"], 0.9346)
        self.assertTrue(all(c["source"] == "vl" for c in block["claims"]))

    def test_arbitration_guide_claim_corroborated_below_the_judges_lines(self):
        case = self.cases["workflow:guide-redraw"]
        entry = {"measurements": {"guide_iou": 0.42, "guide_box_iou": 0.51,
                                  "guide_centroid_shift": 0.2}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The proportions are distorted — the figure does not keep its guide."))
        self.assertEqual(block["state"], "corroborated")
        self.assertEqual(block["claims"][0]["outcome"], arbitrate_mod.CORROBORATED)

    def test_arbitration_without_measurements_settles_nothing(self):
        case = self.cases["workflow:guide-redraw"]
        block = review_mod.arbitrate_review(case, {"measurements": {}}, self._failed_review(
            "The proportions are distorted."))
        self.assertEqual(block["state"], "unarbitrated")
        self.assertEqual(block["claims"][0]["outcome"], arbitrate_mod.INDETERMINATE)

    def test_arbitration_denoise_claim_against_the_noise_pair(self):
        case = self.cases["workflow:scunet-denoise"]
        entry = {"measurements": {"noise_before": 17.5, "noise_after": 1.88}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The denoise failed — the shapes are still grainy."))
        self.assertEqual(block["state"], "contradicted")
        self.assertEqual(block["claims"][0]["measurements"]["noise_after"], 1.88)
        entry = {"measurements": {"noise_before": 17.5, "noise_after": 12.4}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The output is still full of noise."))
        self.assertEqual(block["state"], "corroborated")

    def test_arbitration_wang_seam_claim_against_the_seam_score(self):
        case = self.cases["action:wang"]
        entry = {"measurements": {"action_seam_verdict": "ok", "action_seam_worst": 1.21}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The tileset is broken and misaligned, and the joins do not line up."))
        self.assertEqual(block["state"], "contradicted")
        self.assertEqual(block["claims"][0]["class"], "seam")

    def test_arbitration_mask_coverage_claim(self):
        case = self.cases["workflow:sam3-segment"]
        entry = {"measurements": {"coverage": 0.21, "width": 512, "height": 512}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The mask is empty — nothing was segmented."))
        self.assertEqual(block["state"], "contradicted")
        self.assertIn("21%", block["claims"][0]["reason"])

    def test_arbitration_picture_claims_can_split(self):
        case = self.cases["workflow:qwen-int8"]
        entry = {"measurements": {"brightness_std": 61.0, "elsewhere_share": 0.42,
                                  "saturation": 0.01}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The picture is blank and grayscale."))
        self.assertEqual(block["state"], "mixed")
        outcomes = {c["class"]: c["outcome"] for c in block["claims"]}
        self.assertEqual(outcomes["blank picture"], arbitrate_mod.REFUTED)
        self.assertEqual(outcomes["colour"], arbitrate_mod.CORROBORATED)

    def test_arbitration_names_a_claim_free_no_as_unarbitrated(self):
        case = self.cases["workflow:qwen-int8"]
        entry = {"measurements": {"brightness_std": 61.0, "elsewhere_share": 0.42,
                                  "saturation": 0.31}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The circle is still blue — the requested change was not made."))
        self.assertEqual(block["state"], "unarbitrated")
        self.assertEqual(len(block["claims"]), 1)
        self.assertIsNone(block["claims"][0]["class"])
        self.assertEqual(block["claims"][0]["outcome"], arbitrate_mod.INDETERMINATE)

    def test_arbitration_only_speaks_on_a_failed_review(self):
        case = self.cases["workflow:guide-redraw"]
        entry = {"measurements": {"guide_iou": 0.42, "guide_box_iou": 0.51}}
        block = review_mod.arbitrate_review(
            case, entry, {"outcome": "pass", "explanation": "The proportions are distorted."})
        self.assertEqual(block, {"state": "unarbitrated", "claims": [], "flag_written": False})

    def test_a_contradicted_flag_still_flags_and_carries_its_measurements(self):
        # The flag stands — a person settles flags, not the
        # arbitration — but the record marks it contradicted and the
        # note carries the measurement beside the claim.
        case = self.cases["workflow:guide-redraw"]
        self._record_measured(case.id, {"guide_iou": 0.9346, "guide_box_iou": 0.9883,
                                        "guide_centroid_shift": 0.012})
        reply = ("Final Answer: No, No, Yes\n"
                 "The proportions are distorted and the silhouette does not match the guide.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        self.assertEqual(row["arbitration"], "contradicted")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        block = entry["review"]["arbitration"]
        self.assertEqual(block["state"], "contradicted")
        self.assertTrue(block["flag_written"])
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        self.assertIn("Why: The proportions are distorted", notes[0]["text"])
        self.assertIn("This flag is contradicted by the case's own measurements",
                      notes[0]["text"])
        self.assertIn("guide_iou 0.935", notes[0]["text"])

    def test_an_unmeasured_claim_flags_as_before_with_the_block_on_record(self):
        case = self.cases["workflow:qwen-int8"]
        self._record_measured(case.id, {"brightness_std": 61.0, "elsewhere_share": 0.42,
                                        "saturation": 0.31})
        outcome = self._reviews(case.id, ask=lambda p, t: self.ONE_NO)
        row = outcome["results"][0]
        self.assertTrue(row["flagged"])
        self.assertEqual(row["arbitration"], "unarbitrated")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["arbitration"]["state"], "unarbitrated")
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        self.assertNotIn("contradicted by the case's own measurements", notes[0]["text"])

    def test_flag_text_carries_the_arbitration_beside_the_claim(self):
        review = {"answers": {"performed": False, "looks_correct": False, "clear": True},
                  "explanation": "The proportions are distorted.",
                  "arbitration": {"state": "contradicted", "flag_written": True, "claims": [
                      {"source": "vl", "class": "guide fidelity",
                       "text": "The proportions are distorted",
                       "outcome": arbitrate_mod.REFUTED,
                       "reason": "the guide checker measured the drawing keeping its guide",
                       "measurements": {"guide_iou": 0.9346, "guide_box_iou": 0.9883}}]}}
        text = review_mod._flag_text(review)
        self.assertIn("Why: The proportions are distorted.", text)
        self.assertIn("This flag is contradicted by the case's own measurements:", text)
        self.assertIn("guide_iou 0.935", text)

    def test_flag_text_spends_arbitration_before_the_evidence(self):
        review = {"answers": {"performed": False, "looks_correct": False, "clear": True},
                  "explanation": "defect " * 600,
                  "arbitration": {"state": "contradicted", "flag_written": True, "claims": [
                      {"source": "vl", "class": "guide fidelity", "text": "x",
                       "outcome": arbitrate_mod.REFUTED,
                       "reason": "the guide checker measured the drawing keeping its guide",
                       "measurements": {"guide_iou": 0.9346}}]}}
        text = review_mod._flag_text(review)
        self.assertLessEqual(len(text), notes_mod.MAX_TEXT)
        self.assertIn("Answers: Performed No · Looks correct No · Clear of errors Yes", text)

    # -- the envelope (issue #1236, entry 37's leg): the review
    # prompt must carry the run's prompt whole

    def test_envelope_problems_names_a_shortfall_and_passes_a_whole_one(self):
        case = self.cases["workflow:qwen-int8"]
        entry = self._record(case.id)
        whole = review_mod.assemble_prompt(case, entry, [], result_count=1)
        self.assertEqual(review_mod.envelope_problems(case, entry, whole), [])
        problems = review_mod.envelope_problems(case, entry, "The prompt was sent: (cut)")
        self.assertEqual(len(problems), 1)
        self.assertIn("envelope defect", problems[0])

    def test_a_judged_review_certifies_the_envelope_carried_the_prompt_whole(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        outcome = self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertTrue(entry["review"]["prompt_whole"])

    def test_a_truncated_envelope_is_a_defect_and_the_case_stays_owed(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        asked = []

        def ask(picture, prompt):
            asked.append(prompt)
            return self.ALL_YES

        with mock.patch.object(review_mod, "assemble_prompt",
                               lambda case, entry, references, **kw: "a shortened envelope"):
            outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "error")
        self.assertEqual(asked, [])  # no ask was made on the truncated envelope
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertNotIn("review", entry)
        self.assertIn("envelope defect", entry["review_error"]["problems"][0])
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(case, doc))
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])


class MediaTests(TempDirCase):
    """The pictures the review step makes of non-picture results
    (the smoke media module): clay renders of a known body, the frame-diff
    sampler's picking, the drawn sound of a tone and of silence."""

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)

    def _two_box_glb(self) -> Path:
        """A tall body with a smaller block stuck on its right side:
        asymmetric, so its views cannot all read the same."""
        import numpy as np

        from depthdriver.mesh import glb

        def box(cx, cy, cz, sx, sy, sz):
            x0, x1 = cx - sx / 2, cx + sx / 2
            y0, y1 = cy - sy / 2, cy + sy / 2
            z0, z1 = cz - sz / 2, cz + sz / 2
            v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                 (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
            f = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6), (0, 4, 1), (1, 4, 5),
                 (1, 5, 2), (2, 5, 6), (2, 6, 3), (3, 6, 7), (3, 7, 0), (0, 7, 4)]
            return v, f

        v1, f1 = box(0, 1.0, 0, 0.6, 2.0, 0.4)
        v2, f2 = box(0.55, 1.4, 0, 0.5, 0.5, 0.4)
        points = np.array(v1 + v2, dtype=np.float64)
        faces = np.array(f1 + [(a + 8, b + 8, c + 8) for a, b, c in f2], dtype=np.int64)
        return glb.write_glb(self.base / "body.glb", points, faces)

    def test_clay_views_of_a_known_body(self):
        import numpy as np

        views = media_mod.mesh_views(self._two_box_glb(), self.base / "views")
        self.assertEqual([c for _p, c in views],
                         ["the mesh from the front three-quarter",
                          "the mesh from the front", "the mesh from the left",
                          "the mesh from the back", "the mesh from above"])
        arrays = []
        for path, _c in views:
            with Image.open(path) as im:
                self.assertEqual(im.size, (768, 768))
                arrays.append(np.asarray(im.convert("L"), dtype=float))
            self.assertGreater(arrays[-1].std(), 1.0)  # a body, not a blank field
        # the asymmetric body reads differently from the front and the side
        self.assertGreater(float(np.abs(arrays[1] - arrays[2]).mean()), 1.0)

    def test_clay_views_of_an_unloadable_mesh_are_none(self):
        bad = self.base / "bad.glb"
        bad.write_bytes(b"this is not a glb")
        self.assertEqual(media_mod.mesh_views(bad, self.base / "views"), [])

    def test_pick_frames_drops_the_still_stretch(self):
        import numpy as np

        base = np.zeros((48, 48), dtype=np.float32)
        sigs = [base.copy() for _ in range(5)]
        for i in range(5, 12):
            s = base.copy()
            s[10:30, 5 + i:15 + i] = 200.0
            sigs.append(s)
        picked = media_mod.pick_frames(sigs, max_frames=12)
        # the four still duplicates after the first are dropped; every
        # moved frame is a survivor
        self.assertEqual(picked, [0, 5, 6, 7, 8, 9, 10, 11])

    def test_pick_frames_thins_evenly_and_keeps_the_ends(self):
        import numpy as np

        sigs = []
        for i in range(20):
            s = np.zeros((48, 48), dtype=np.float32)
            s[:, :i + 1] = 200.0
            sigs.append(s)
        picked = media_mod.pick_frames(sigs, max_frames=5)
        self.assertEqual(len(picked), 5)
        self.assertEqual(picked[0], 0)
        self.assertEqual(picked[-1], 19)
        gaps = [b - a for a, b in zip(picked, picked[1:])]
        self.assertLessEqual(max(gaps) - min(gaps), 1)

    def test_drawn_sound_shows_a_tone_and_flat_silence(self):
        import numpy as np

        tone = media_mod.audio_picture(_tone_wav(self.base / "tone.wav"),
                                       self.base / "tone.png")
        silent_wav = self.base / "silent.wav"
        import wave as wave_mod

        with wave_mod.open(str(silent_wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"\x00\x00" * 11025)
        silence = media_mod.audio_picture(silent_wav, self.base / "silence.png")
        for path in (tone, silence):
            with Image.open(path) as im:
                self.assertEqual(im.size, (1024, 640))
        with Image.open(tone) as im:
            tone_arr = np.asarray(im.convert("L"), dtype=float)
        with Image.open(silence) as im:
            sil_arr = np.asarray(im.convert("L"), dtype=float)
        # the waveform band (rows 52..300): the tone fills it, the
        # silence leaves it flat — the gross fault the picture exists
        # to show
        self.assertGreater(tone_arr[52:300].std(), sil_arr[52:300].std() + 5)
        # and the spectrogram band: absolute levels, so the tone draws
        # its pitch dark somewhere while the silence stays white
        # throughout — a low tone on a full-range axis is a thin band,
        # so this reads the darkest pixel, not the band's mean
        self.assertLess(tone_arr[348:612].min(), 128)
        self.assertEqual(sil_arr[348:612].min(), 255)

    def test_waveform_frac_is_a_decibel_scale_against_full_scale(self):
        # 0 dB fills the half band, the -60 dB floor sits on the centre
        # line, silence is exactly on it, and the scale is absolute:
        # the same amplitude reads the same whatever file it sits in
        frac = media_mod._waveform_frac
        self.assertEqual(frac(0.0), 0.0)
        self.assertEqual(frac(1.0), 1.0)
        self.assertEqual(frac(-1.0), -1.0)
        self.assertAlmostEqual(frac(10 ** (-30.0 / 20.0)), 0.5)
        self.assertAlmostEqual(frac(-(10 ** (-30.0 / 20.0))), -0.5)
        self.assertEqual(frac(1e-4), 0.0)  # -80 dB: below the floor

    def test_drawn_sound_shows_a_quiet_sustained_pad_as_sustained(self):
        """Issue #636: the ace-step artifact's shape — 25 s of quiet
        sustained pad (per-second RMS -31..-37 dBFS, two louder
        seconds) and a 5 s silent tail. On the old linear scale the
        pad drew at ~4% of the half height and the VL review twice
        failed the file as 'two brief bursts, then silence'; on the
        decibel scale the pad must stand visibly sustained while the
        true-silence tail still draws exactly flat."""
        import math
        import wave as wave_mod

        import numpy as np

        rate = 22050
        samples = np.zeros(rate * 30)
        for sec in range(25):
            t = np.arange(rate) / rate
            swell = 0.75 + 0.25 * math.sin(2 * math.pi * sec / 4.0)
            tone = (np.sin(2 * np.pi * 110 * (t + sec))
                    + 0.6 * np.sin(2 * np.pi * 165 * (t + sec)))
            amp = 0.42 if sec in (7, 18) else 0.055 * swell
            samples[sec * rate:(sec + 1) * rate] = amp * tone / 1.6
        specimen = self.base / "specimen.wav"
        with wave_mod.open(str(specimen), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes())
        picture = media_mod.audio_picture(specimen, self.base / "specimen.png")
        with Image.open(picture) as im:
            arr = np.asarray(im.convert("RGB"), dtype=int)
        # per-column excursion of the waveform's blue in its band
        band = arr[52:300, 16:1008]
        is_blue = np.all(np.abs(band - np.array([30, 60, 140])) < 12, axis=2)
        mid = band.shape[0] / 2.0
        excursion = np.zeros(band.shape[1])
        for x in range(band.shape[1]):
            ys = np.nonzero(is_blue[:, x])[0]
            if len(ys):
                excursion[x] = np.abs(ys - mid).max()
        per_sec = band.shape[1] / 30.0
        sustained = excursion[int(per_sec):int(25 * per_sec)]
        tail = excursion[int(26 * per_sec):]
        # the pad stands: its median column reaches past a quarter of
        # the half height (the linear drawing managed ~4%)
        self.assertGreater(np.median(sustained), mid / 4.0)
        # and the silent tail is still exactly flat — the gross fault
        # the picture exists to show survives the rescale
        self.assertEqual(tail.max(), 0.0)

    def test_drawn_sound_still_pins_a_clipped_block_to_its_rails(self):
        """The other gross fault survives the decibel scale: a
        full-scale clipped block reaches the waveform band's edges."""
        import wave as wave_mod

        import numpy as np

        rate = 22050
        clipped = self.base / "clipped.wav"
        with wave_mod.open(str(clipped), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(
                (32767 if i % 2 else -32768).to_bytes(2, "little", signed=True)
                for i in range(rate // 2)))
        picture = media_mod.audio_picture(clipped, self.base / "clipped.png")
        with Image.open(picture) as im:
            arr = np.asarray(im.convert("RGB"), dtype=int)
        band = arr[52:300, 16:1008]
        is_blue = np.all(np.abs(band - np.array([30, 60, 140])) < 12, axis=2)
        mid = band.shape[0] / 2.0
        excursion = np.zeros(band.shape[1])
        for x in range(band.shape[1]):
            ys = np.nonzero(is_blue[:, x])[0]
            if len(ys):
                excursion[x] = np.abs(ys - mid).max()
        self.assertGreater(excursion.max(), mid * 0.95)

    def test_video_frames_sample_a_moving_clip(self):
        from depthdriver.clip import ffmpeg_path, have_ffmpeg

        if not have_ffmpeg():
            self.skipTest("ffmpeg not installed")
        import subprocess

        clip = self.base / "clip.mp4"
        subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc2=duration=2:size=128x128:rate=10",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)], check=True)
        frames = media_mod.video_frames(clip, self.base / "frames")
        self.assertGreaterEqual(len(frames), 2)
        self.assertLessEqual(len(frames), 6)
        for path, caption in frames:
            self.assertTrue(path.is_file())
            self.assertIn("seconds into the clip", caption)
        self.assertIn("0.0 seconds", frames[0][1])

    def test_the_sound_conversion_is_written_to_a_temp_folder(self):
        """Issue #466: the sound conversion's ffmpeg output lands in a
        system temp folder — ffmpeg's writes into the review's own
        tree are what failed on the laptop — and the samples are read
        back from there."""
        import tempfile as tempfile_mod
        from unittest import mock

        from depthdriver import clip as clip_mod

        seen = {}

        def fake_run(args):
            target = Path(args[-1])
            seen["target"] = target
            _tone_wav(target)

        with mock.patch.object(clip_mod, "have_ffmpeg", return_value=True), \
                mock.patch.object(clip_mod, "run", side_effect=fake_run):
            samples, rate = media_mod.decode_audio(_tone_wav(self.base / "tone.wav"))
        self.assertGreater(len(samples), 0)
        self.assertEqual(rate, 22050)
        target = seen["target"]
        self.assertIn("dd-smoke-sound-", target.parent.name)
        self.assertIn(Path(tempfile_mod.gettempdir()), target.parents)
        self.assertFalse(target.exists())  # the temp folder is cleaned up

    def test_video_frames_are_copied_out_of_the_temp_stage(self):
        """Issue #466: ffmpeg extracts the frames into a temp folder
        and Python copies the picked ones into the caller's folder —
        the returned files live there, not in the stage that is about
        to be cleaned up."""
        from unittest import mock

        from depthdriver import clip as clip_mod
        from depthdriver.clip import edit as clip_edit

        clip = self.base / "clip.mp4"
        clip.write_bytes(b"\x00" * 64)
        staged = {}

        def fake_frames(src, out_dir, every=0.0):
            staged["dir"] = Path(out_dir)
            names = []
            for n in range(3):
                p = Path(out_dir) / f"frame-{n:04d}.png"
                Image.new("RGB", (32, 32), (40 + n * 60, 0, 0)).save(p)
                names.append(p.name)
            return names

        with mock.patch.object(clip_mod, "probe", return_value={"format": {"duration": 1.0}}), \
                mock.patch.object(clip_edit, "frames", side_effect=fake_frames):
            frames = media_mod.video_frames(clip, self.base / "frames")
        self.assertTrue(frames)
        self.assertNotEqual(staged["dir"], self.base / "frames")
        self.assertIn("dd-smoke-frames-", staged["dir"].name)
        for path, _caption in frames:
            self.assertEqual(path.parent, self.base / "frames")
            self.assertTrue(path.is_file())


class LedgerForwardCompatTests(TempDirCase):
    """Forward-compatible ledger reads (issue #1517): the watcher
    advances on its own clock, a deployed reader on a human's, so a
    schema addition lands in the ledger before an older reader's
    schema knows its name. The older reader must degrade — read what
    it knows, name the rest, keep it untouched — never refuse the
    whole document the way the pre-generations studio did."""

    def setUp(self):
        super().setUp()
        self.file = Path(self.td.name) / "smoke.json"

    def _write_ahead(self, **over):
        """A ledger as a newer build writes it: the sections this
        build knows, plus one it does not."""
        doc = {"schema": ledger_mod.SCHEMA, "cases": {},
               "future_section": [{"kept": "live accounting"}]}
        doc.update(over)
        self.file.write_text(json.dumps(doc), encoding="utf-8")
        return doc

    def test_a_newer_ledgers_unknown_section_is_named_not_refused(self):
        self._write_ahead()
        doc = ledger_mod.load(self.file)
        self.assertEqual(doc["cases"], {})
        self.assertEqual(ledger_mod.unknown_sections(doc), ["future_section"])
        # The foreign section is the newer build's live data: the
        # load keeps it, exactly as written.
        self.assertEqual(doc["future_section"], [{"kept": "live accounting"}])

    def test_a_current_ledger_has_no_unknown_sections(self):
        self._write_ahead()
        doc = ledger_mod.load(self.file)
        known_only = {k: v for k, v in doc.items() if k != "future_section"}
        self.assertEqual(ledger_mod.unknown_sections(known_only), [])

    def test_an_older_builds_write_keeps_the_newer_section(self):
        self._write_ahead()
        case = next(c for c in cases_mod.derive_cases()
                    if c.id == "workflow:klein-base-4b")
        entry = {"at": "2026-12-11T00:00:00-06:00", "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 1.0,
                 "vram_mib": 1, "fingerprint": case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": [],
                 "request": None}
        ledger_mod.record(case.id, entry, self.file)
        saved = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual(saved["future_section"], [{"kept": "live accounting"}])
        self.assertIn(case.id, saved["cases"])

    def test_damage_in_a_known_section_still_refuses_the_load(self):
        self._write_ahead(cases={"workflow:x": {"verdict": "sideways"}})
        with self.assertRaises(ValueError):
            ledger_mod.load(self.file)

    def test_a_bad_entry_is_still_refused_at_the_write(self):
        self._write_ahead()
        with self.assertRaises(ValueError):
            ledger_mod.record("workflow:x", {"verdict": "sideways"}, self.file)


if __name__ == "__main__":
    unittest.main()

    def test_the_flatanim_entry_recorded_before_the_1194_derivation_reads_stale(self):
        """action:flatanim entries from before the landmark reader
        learned to derive a feature's drift window from its tones
        (issue #1194) read stale: the strip judge's code is part of
        the case's fingerprint, and that code moved."""
        old = self.PRE_1194_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_existing_ids_and_action_fingerprints_are_unchanged(self):
        """The migration pin: every pre-extension case still derives,
        under the same id, and every action case carries the fingerprint
        the current derivation gives it — re-pinned only for the
        deliberate moves recorded in the class docstring, so an entry
        recorded under a current fingerprint reads fresh."""
        for case_id in self.BASELINE_IDS:
            self.assertIn(case_id, self.by_id, case_id)
        for case_id, fingerprint in self.BASELINE_ACTION_FINGERPRINTS.items():
            self.assertEqual(self.by_id[case_id].fingerprint, fingerprint, case_id)
        # And the extension added exactly one case at its landing; the
        # #391 wave (CaselessWaveTests) later added its own on top, under
        # the same discipline — the baseline above is the part that must
        # never move.
        self.assertIn(self.PIECE_ID, set(self.by_id) - set(self.BASELINE_IDS))

    def test_a_real_shaped_ledger_reads_the_same_states(self):
        """Entries recorded under the current ids and fingerprints read
        through coverage with exactly the states they had: a pass is a
        pass, a fail is a fail, an entry under an older shape is stale, a
        pass with no prompt on record is owed its redo. The territory
        case, which no old ledger can hold an entry for, reads never
        run; and when its own entry arrives, neither the action's row
        nor the headline counts move."""
        fp = self.BASELINE_ACTION_FINGERPRINTS
        klein = self.by_id["workflow:klein-base-4b"]
        entries = {
            "action:generate": self._entry(fp["action:generate"], "pass"),
            "action:tile": self._entry(fp["action:tile"], "fail"),
            "action:sound": self._entry(fp["action:sound"], "unjudged"),
            "action:pixel": self._entry(fp["action:pixel"], "pass", with_request=False),
            "action:frame": self._entry("recorded-under-an-older-shape", "pass"),
            "workflow:klein-base-4b": self._entry(klein.fingerprint, "pass"),
        }
        doc = {"schema": ledger_mod.SCHEMA, "cases": dict(entries)}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        states = cov["cases"]
        self.assertEqual(states["action:generate"], "pass")
        self.assertEqual(states["action:tile"], "fail")
        self.assertEqual(states["action:sound"], "unjudged")
        self.assertEqual(states["action:pixel"], "no-prompt")
        self.assertEqual(states["action:frame"], "stale")
        self.assertEqual(states["workflow:klein-base-4b"], "pass")
        self.assertEqual(states[self.PIECE_ID], "never")
        generate_row = next(r for r in cov["actions"] if r["id"] == "generate")
        self.assertEqual(generate_row["case"], "action:generate")
        self.assertEqual(generate_row["state"], "pass")
        territory_row = next(r for r in cov["territory"] if r["id"] == self.PIECE_ID)
        self.assertEqual(territory_row["state"], "never")
        self.assertEqual(territory_row["action"], "generate")
        self.assertEqual(territory_row["type"], "customization")
        self.assertEqual(territory_row["step"], "piece")
        self.assertEqual(cov["counts"]["pass"], 2)
        self.assertEqual(cov["counts"]["fail"], 1)
        # The territory case's own entry arrives: its row reads the new
        # state, and nothing else in the report moves.
        piece = self.by_id[self.PIECE_ID]
        entries[self.PIECE_ID] = self._entry(piece.fingerprint, "pass")
        cov2 = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": entries})
        territory_row2 = next(r for r in cov2["territory"] if r["id"] == self.PIECE_ID)
        self.assertEqual(territory_row2["state"], "pass")
        self.assertEqual(cov2["counts"], cov["counts"])
        generate_row2 = next(r for r in cov2["actions"] if r["id"] == "generate")
        self.assertEqual(generate_row2["state"], "pass")
        self.assertEqual(generate_row2["entry"]["fingerprint"], fp["action:generate"])

    def test_entries_recorded_before_the_currency_fix_read_stale(self):
        """The other side of the re-pin: an entry the laptop recorded
        under a pre-currency action fingerprint — a pass, earned fairly
        under the old shape — reads stale through the new derivation.
        That is the designed read for a case whose definition changed
        (the entry is owed one re-run, not distrusted), and it is what
        every recorded action pass does exactly once when the currency
        fix lands."""
        old = self.PRE_CURRENCY_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:generate": self._entry(old["action:generate"], "pass"),
            "action:tile": self._entry(old["action:tile"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:generate"], "stale")
        self.assertEqual(cov["cases"]["action:tile"], "stale")

    def test_entries_recorded_before_the_judge_move_read_stale(self):
        """The same designed read for the fifth move: entries recorded
        under pre-judge fingerprints read stale under the new
        derivation — including action:generate's and action:tile's,
        whose judges never changed. The judge component is part of
        every case's fingerprint, so its arrival re-proves every case
        once; what the move buys is that the three cases whose judges
        did change (inpaint, the Wang blend, flatanim) cannot keep
        verdicts the picture judge gave."""
        old = self.PRE_JUDGE_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:generate": self._entry(old["action:generate"], "pass"),
            "action:tile": self._entry(old["action:tile"], "pass"),
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:generate"], "stale")
        self.assertEqual(cov["cases"]["action:tile"], "stale")
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_entries_recorded_before_the_judge_identity_move_read_stale(self):
        """The same designed read for the fourteenth move: entries
        recorded under pre-identity fingerprints read stale under the
        new derivation — every action case, including the ones whose
        judge's code never changed, because the judge part's shape
        changed under all of them. What the move buys is the read
        this issue exists for: a verdict the old judge gave — the
        body cases' passes under the pre-#688 ruler are the standing
        example — can no longer read covered after its judge is
        fixed; it reads stale and is owed a re-run under the judge
        as it now stands."""
        old = self.PRE_717_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fingerprint, "pass")
            for case_id, fingerprint in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_the_i2v_entry_recorded_before_the_464_fix_reads_stale(self):
        """The same designed read for the one-case move: the laptop's
        action:i2v entry — the 409 fail the old declaration produced —
        was recorded under the pre-#464 fingerprint, so under the new
        derivation it reads stale and the case is owed the re-run that
        proves the fix, rather than the fail standing as its state."""
        old = self.PRE_464_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:i2v": self._entry(old["action:i2v"], "fail")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:i2v"], "stale")

    def test_the_cutout_entry_recorded_before_the_472_fix_reads_stale(self):
        """The same designed read for cutout's move: the laptop's
        action:cutout entry — the walk finding its runs record on
        their way in, under the declaration whose setup could never
        have run — was recorded under the pre-#472 fingerprint, so
        under the new derivation it reads stale and the case is owed
        the re-run that proves the fix, rather than the old state
        standing."""
        old = self.PRE_472_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:cutout": self._entry(old["action:cutout"], "fail")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:cutout"], "stale")

    def test_the_flatanim_entry_recorded_before_the_864_scene_configuration_reads_stale(self):
        """The same designed read for the sixteenth move: the laptop's
        action:flatanim entry was recorded under the strip judge
        before anim-qa gained its scene configuration, so under the
        new derivation it reads stale and the case is owed one re-run
        under the judge as it now stands — the fourteenth move's
        rule, that a change to a judge's code re-proves the cases
        that judge reads, even when its defaults did not move."""
        old = self.PRE_864_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_the_flatanim_entry_recorded_before_the_1092_proportions_gate_reads_stale(self):
        """The same designed read for the eighteenth move: the laptop's
        action:flatanim entry was recorded under the strip judge
        before anim-qa gained its opt-in proportion-stability gate,
        so under the new derivation it reads stale and the case is
        owed one re-run under the judge as it now stands — the
        fourteenth move's rule, that a change to a judge's code
        re-proves the cases that judge reads, even when the judge
        never turns the new gate on."""
        old = self.PRE_1092_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_the_flatanim_entry_recorded_before_the_1134_provenance_gating_reads_stale(self):
        """The same designed read for the twentieth move: the laptop's
        action:flatanim entry was recorded under the strip judge
        before its proportion gate learned to compare a landmark
        line only across consistent provenance routes, so under
        the new derivation it reads stale and the case is owed
        one re-run under the judge as it now stands — the
        fourteenth move's rule, that a change to a judge's code
        re-proves the cases that judge reads, even when the
        judge never turns the new gate on."""
        old = self.PRE_1134_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_the_flatanim_entry_recorded_before_the_1147_warp_basis_fix_reads_stale(self):
        """The same designed read for the twenty-fourth move: the
        laptop's action:flatanim entry was recorded under the strip
        judge before its proportion gate's warp learned to keep a
        key's silhouette basis (and its landmark rows learned to
        publish that basis), so under the new derivation it reads
        stale and the case is owed one re-run under the judge as
        it now stands — the fourteenth move's rule, that a change
        to a judge's code re-proves the cases that judge reads,
        even when the judge never turns the new gate on."""
        old = self.PRE_1147_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_entries_recorded_before_the_1083_clip_audio_carry_read_stale(self):
        """The same designed read for the twenty-first move: entries the
        laptop recorded for the eleven reviewed action cases under
        their pre-#1083 fingerprints — verdicts the VL review gave
        when the clip probe in its identity closure reported only a
        format duration — read stale under the new derivation, so
        each case is owed one re-run and re-review under the review
        as it now stands, whose media path reads kept videos through
        the clip tools as they now stand."""
        old = self.PRE_1083_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_the_flatanim_entry_recorded_before_the_1137_figure_mask_reads_stale(self):
        """The same designed read for the twenty-third move: the
        laptop's action:flatanim entry was recorded under the strip
        judge before it learned to read the figure only and to
        refuse a verdict on scene-shaped frames, so under the new
        derivation it reads stale and the case is owed one re-run
        under the judge as it now stands — the fourteenth move's
        rule, that a change to a judge's code re-proves the cases
        that judge reads, even when the judge never turns the new
        gate on."""
        old = self.PRE_1137_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_the_flatanim_entry_recorded_before_the_1149_feature_classes_reads_stale(self):
        """The same designed read for the twenty-fifth move: the
        laptop's action:flatanim entry was recorded under the strip
        judge before its landmark reader learned to match feature
        colours as colour classes and hue windows, so under the new
        derivation it reads stale and the case is owed one re-run
        under the judge as it now stands — the fourteenth move's
        rule, that a change to a judge's code re-proves the cases
        that judge reads, even when the judge never supplies a
        feature."""
        old = self.PRE_1149_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_the_flatanim_entry_recorded_before_the_1105_feature_reader_reads_stale(self):
        """The same designed read for the nineteenth move: the laptop's
        action:flatanim entry was recorded under the strip judge
        before its landmark reader learned caller-supplied feature
        landmarks, so under the new derivation it reads stale and
        the case is owed one re-run under the judge as it now
        stands — the fourteenth move's rule, that a change to a
        judge's code re-proves the cases that judge reads, even
        when the judge never supplies a feature."""
        old = self.PRE_1105_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:flatanim": self._entry(old["action:flatanim"], "pass")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:flatanim"], "stale")

    def test_entries_recorded_before_the_1055_brightness_measure_read_stale(self):
        """The same designed read for the seventeenth move: entries the
        laptop recorded for the fifteen baseline action cases under
        their pre-#1055 fingerprints — verdicts given before the
        picture measure learned the mean brightness — read stale under
        the new derivation, so each case is owed one re-run under the
        judge as it now stands, the re-run whose measurements carry
        brightness_mean."""
        old = self.PRE_1055_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_628_lock_declaration_read_stale(self):
        """The same designed read for the ninth move: entries the
        laptop recorded for the two area/art action cases under their
        pre-#628 fingerprints — runs composed under the style lock's
        subject demand — read stale under the new derivation, so each
        case is owed one re-run under the lock-free composition rather
        than the old state standing."""
        old = self.PRE_628_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_721_starter_facets_read_stale(self):
        """The same designed read for the eleventh move: entries the
        laptop recorded for the five body-family action cases under
        their pre-#721 fingerprints — runs through the facetless
        character type — read stale under the new derivation, so each
        case is owed one re-run under the faceted template rather
        than the old state standing."""
        old = self.PRE_721_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_752_surface_words_read_stale(self):
        """The same designed read for the twelfth move: entries the
        laptop recorded for the two area/art action cases under their
        pre-#752 fingerprints — including the flat Wang fails the fix
        answers — read stale under the new derivation, so each case
        is owed one re-run under the new ask rather than the old
        state standing."""
        old = self.PRE_752_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_entries_recorded_before_the_724_shape_neutral_starter_read_stale(self):
        """The same designed read for the thirteenth move: entries the
        laptop recorded for the five body-family action cases under
        their pre-#724 fingerprints — runs through the character type
        whose portrait crop offered only head/bust and whose clips
        hard-required walk — read stale under the new derivation, so
        each case is owed one re-run under the shape-neutral template
        rather than the old state standing."""
        old = self.PRE_724_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_the_piece_entry_recorded_before_the_487_shape_reads_stale(self):
        """The same designed read for the piece case's move: the
        laptop's entry for it — the blank-field fails the single ask
        earned — was recorded under the pre-#487 fingerprint, so under
        the new derivation it reads stale and the case is owed the
        re-run that proves the spread shape, rather than the old fail
        standing as its state."""
        old = self.PRE_487_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            self.PIECE_ID: self._entry(old[self.PIECE_ID], "fail")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"][self.PIECE_ID], "stale")

    def test_entries_recorded_before_the_618_card_redraw_read_stale(self):
        """The same designed read for the sixth move: entries the
        laptop recorded for the three card-feeding action cases under
        their pre-#618 fingerprints read stale under the new
        derivation — the redrawn card is a changed definition, so each
        case is owed one re-run against it, rather than the old state
        standing."""
        old = self.PRE_618_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            case_id: self._entry(fp, "pass") for case_id, fp in old.items()}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        for case_id in old:
            self.assertEqual(cov["cases"][case_id], "stale", case_id)

    def test_the_sound_entry_recorded_before_the_610_fix_reads_stale(self):
        """The same designed read for the sound case's move: the laptop's
        action:sound entry — the ~8-second mostly-silent fail the graph's
        saved default produced — was recorded under the pre-#610
        fingerprint, so under the new derivation it reads stale and the
        case is owed the re-run that proves the fix, rather than the old
        fail standing as its state."""
        old = self.PRE_610_ACTION_FINGERPRINTS
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "action:sound": self._entry(old["action:sound"], "fail")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["action:sound"], "stale")

    def test_the_frames_strip_entry_recorded_before_the_611_fix_reads_stale(self):
        """The same designed read for the frames strip's move: the
        laptop's workflow:frames-2d entry — the grayscale strip the
        colourless prompt earned (saturation 0.0106 against the 0.05
        floor) — was recorded under the pre-#611 fingerprint, so under
        the new derivation it reads stale and the case is owed the
        re-run that proves the coloured prompt, rather than the old
        fail standing as its state."""
        old = self.PRE_611_WORKFLOW_FINGERPRINTS
        self.assertNotEqual(self.by_id["workflow:frames-2d"].fingerprint,
                            old["workflow:frames-2d"])
        doc = {"schema": ledger_mod.SCHEMA, "cases": {
            "workflow:frames-2d": self._entry(old["workflow:frames-2d"], "fail")}}
        self.assertEqual(ledger_mod.validate_doc(doc), [])
        cov = coverage_mod.coverage(doc)
        self.assertEqual(cov["cases"]["workflow:frames-2d"], "stale")

    def test_the_piece_case_declares_its_spread(self):
        """The #487 shape, pinned at derivation: four variants in one
        pass with the best picked, and a fingerprint that is not the
        pre-#487 one (so the laptop's old entries read stale, above).
        The action's own case keeps its single ask and no pick."""
        piece = self.by_id[self.PIECE_ID]
        self.assertEqual(piece.run["args"], {"count": 4})
        self.assertEqual(piece.run["pick"], "best")
        self.assertNotEqual(piece.fingerprint,
                            self.PRE_487_ACTION_FINGERPRINTS[self.PIECE_ID])
        own = self.by_id["action:generate"]
        self.assertEqual(own.run["args"], {"count": 1})
        self.assertIsNone(own.run["pick"])

    def test_an_unknown_pick_is_refused(self):
        """A pick word the runner does not know would be declared and
        silently never happen; derivation refuses it in plain words,
        naming the case and the one pick there is."""
        from unittest import mock
        decls = {"workflows": {}, "actions": [
            {"action": "generate", "type": "item", "step": "art"},
            {"action": "generate", "type": "customization", "step": "piece",
             "pick": "first"},
        ]}
        with mock.patch.object(cases_mod, "declarations", return_value=decls):
            with self.assertRaises(ValueError) as caught:
                cases_mod.derive_cases()
        self.assertIn(self.PIECE_ID, str(caught.exception))
        self.assertIn("best", str(caught.exception))

    def test_a_pick_on_a_non_picture_judge_is_refused(self):
        """A pick belongs on a spread of pictures; on a case another
        judge reads (body's judge reads a mesh) there is nothing to
        pick from, so derivation refuses the declaration rather than
        letting it sit there doing nothing."""
        from unittest import mock
        decls = {"workflows": {}, "actions": [
            {"action": "body", "type": "character", "step": "body",
             "pick": "best"},
        ]}
        with mock.patch.object(cases_mod, "declarations", return_value=decls):
            with self.assertRaises(ValueError) as caught:
                cases_mod.derive_cases()
        self.assertIn("action:body", str(caught.exception))
        self.assertIn("mesh", str(caught.exception))

    def test_territory_rows_carry_notes_and_flags(self):
        notes_doc = {"schema": "dd.smoke-notes/1", "cases": {self.PIECE_ID: [
            {"id": "n1", "at": "2026-12-07T01:00:00-06:00", "by": None,
             "text": "the nose sits too low", "flagged": True, "run": None}]}}
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}}, notes_doc)
        row = next(r for r in cov["territory"] if r["id"] == self.PIECE_ID)
        self.assertEqual(row["flagged"], 1)
        self.assertEqual(len(row["notes"]), 1)
        self.assertEqual(cov["flagged"], 1)
        text = coverage_mod.render_text(cov)
        self.assertIn("Territory cases", text)
        self.assertIn(self.PIECE_ID, text)

    def test_two_declarations_with_one_id_are_refused(self):
        """Two territory declarations for the same action, type and step
        would derive one id twice — the ledger would hold one entry for
        two cases. Derivation refuses, naming the shared id."""
        from unittest import mock
        decls = {"workflows": {}, "actions": [
            {"action": "generate", "type": "item", "step": "art"},
            {"action": "generate", "type": "customization", "step": "piece"},
            {"action": "generate", "type": "customization", "step": "piece"},
        ]}
        with mock.patch.object(cases_mod, "declarations", return_value=decls):
            with self.assertRaises(ValueError) as caught:
                cases_mod.derive_cases()
        self.assertIn(self.PIECE_ID, str(caught.exception))

    def test_a_setup_on_another_step_is_refused(self):
        """A setup naming a step other than the case's own can never
        run: setups run after the walk to the case's own step, and the
        walk finishes every earlier step, so the setup's job would be
        refused by the step lock — the self-conflict #464 fixed in i2v
        and #472 in cutout. Derivation refuses the declaration, naming
        the case and both steps, instead of the case failing 200+
        seconds into a live run. The declaration below is cutout's old
        shape, restored for the refusal."""
        from unittest import mock
        decls = {"workflows": {}, "actions": [
            {"action": "cutout", "type": "character", "step": "animation",
             "args": {"parts": "back arm, torso, head, front arm"},
             "setup": [{"run": "generate", "step": "body",
                        "args": {"count": 1}, "approve": "front"}]},
        ]}
        with mock.patch.object(cases_mod, "declarations", return_value=decls):
            with self.assertRaises(ValueError) as caught:
                cases_mod.derive_cases()
        self.assertIn("action:cutout", str(caught.exception))
        self.assertIn("body", str(caught.exception))
        self.assertIn("animation", str(caught.exception))


class CaselessWaveTests(unittest.TestCase):
    """Issue #391: the coverage audit's gaps 2 and 4. Every catalog action
    now carries its own case — the fourteen that had none (animate,
    overlay, rig, keyframes, sheet, mesh, edit, guide-redraw, tune,
    review, reference, export, ingest, and preview-run as a declared
    disposition) — and the body pipelines of the other four body types,
    the building's linked views and the story-scene's panels carry
    territory cases. The derivations are pinned here; the runs are in
    RunnerFakeTests."""

    WAVE_IDS = (
        "action:animate", "action:keyframes", "action:sheet", "action:rig",
        "action:rig@character/animation",
        "action:overlay", "action:mesh", "action:edit", "action:guide-redraw",
        "action:tune", "action:review", "action:reference", "action:ingest",
        "action:export", "action:preview-run",
        "action:body@npc/body", "action:body@enemy/model",
        "action:body@sub-boss/model", "action:body@boss/model",
        "action:smooth@npc/body", "action:smooth@enemy/model",
        "action:smooth@sub-boss/model", "action:smooth@boss/model",
        "action:generate@building/views", "action:generate@story-scene/panels",
    )

    @classmethod
    def setUpClass(cls):
        cls.cases = cases_mod.derive_cases()
        cls.by_id = {c.id: c for c in cls.cases}

    def test_every_action_has_its_own_case(self):
        from depthdriver.core import catalog

        for aid in catalog.actions():
            self.assertIn(f"action:{aid}", self.by_id, aid)

    def test_the_wave_cases_exist(self):
        for cid in self.WAVE_IDS:
            self.assertIn(cid, self.by_id, cid)

    def test_no_action_reads_uncovered_or_workflow_only(self):
        """With an empty ledger every action reads never-run (it has a
        case now) or skipped (preview-run's declared disposition) —
        the two states the audit's gap 2 table existed to name are
        gone from the report's vocabulary for actions."""
        cov = coverage_mod.coverage({})
        for row in cov["actions"]:
            self.assertIn(row["state"], ("never", "skipped"), row)
        states = {r["id"]: r["state"] for r in cov["actions"]}
        self.assertEqual(states["preview-run"], "skipped")

    def test_report_actions_carry_report_judges(self):
        """The actions whose results are reports, not pictures, carry
        the judges that read their reports — the mesh checker's
        numbers, the probe's report, the tune loop's and the checklist
        check's own verdicts, the stored description, the export file.
        Edit's kept product is its refined model; guide-redraw is
        judged against its guide, like its workflow case."""
        judges = {"mesh": "mesh-check", "rig": "report", "tune": "tune",
                  "review": "reviewed", "reference": "describe", "export": "export",
                  "edit": "mesh", "guide-redraw": "guide"}
        for action, judge in judges.items():
            self.assertEqual(self.by_id[f"action:{action}"].judge, judge, action)

    def test_animation_family_waives_the_colour_floor(self):
        """The animate family's outputs are the block mannequin's clay
        frames, palette-snapped — near-grayscale honestly (measured:
        the real sheet's mean saturation is 0.003) — so their cases
        declare the waiver the picture judge reads."""
        for action in ("animate", "keyframes", "sheet"):
            self.assertFalse(self.by_id[f"action:{action}"].color, action)
        self.assertTrue(self.by_id["action:generate"].color)

    def test_guide_redraw_waives_the_colour_floor(self):
        """A guide redraw's correct output is a silhouette-style drawing —
        near-grayscale by nature (measured: the passing run's mean
        saturation was 0.006, under the 0.05 floor) — so both guide-redraw
        cases declare the same waiver the animation family declares,
        while the frames strip, a coloured drawing, keeps the floor."""
        self.assertFalse(self.by_id["workflow:guide-redraw"].color)
        self.assertFalse(self.by_id["action:guide-redraw"].color)
        self.assertTrue(self.by_id["workflow:frames-2d"].color)

    def test_preview_run_is_a_declared_disposition(self):
        case = self.by_id["action:preview-run"]
        self.assertTrue(case.skip)
        self.assertIn("deferred", case.skip)
        self.assertEqual(coverage_mod.case_state(case, {}), "skipped")

    def test_reference_case_declares_its_fixture(self):
        case = self.by_id["action:reference"]
        self.assertEqual(case.run["reference"], "silhouette")
        self.assertTrue(case.run["offer"])

    def test_territory_cases_mirror_the_character_gates(self):
        """The body territories declare the character body case's own
        gates — what differs under test is the type's recipe and step
        wiring, not the ranges the build is held to."""
        own = self.by_id["action:body"]
        for cid in ("action:body@npc/body", "action:body@enemy/model",
                    "action:body@sub-boss/model", "action:body@boss/model"):
            case = self.by_id[cid]
            self.assertEqual(case.run["data"], own.run["data"], cid)
            self.assertEqual(case.run["setup"], own.run["setup"], cid)
            self.assertIn(case.run["type"], cid)
        smooth = self.by_id["action:smooth"]
        for cid in ("action:smooth@npc/body", "action:smooth@enemy/model",
                    "action:smooth@sub-boss/model", "action:smooth@boss/model"):
            self.assertEqual(self.by_id[cid].run["data"], smooth.run["data"], cid)

    def test_building_views_case_links_its_views(self):
        case = self.by_id["action:generate@building/views"]
        views = {v["id"]: v for v in case.run["data"]["views"]}
        self.assertEqual(views["hall"]["based_on"], "outside")
        self.assertEqual(case.run["setup"][0]["args"]["view"], "outside")
        self.assertEqual(case.run["args"]["view"], "hall")

    def test_panels_case_declares_a_slot_panel(self):
        case = self.by_id["action:generate@story-scene/panels"]
        panels = {p["id"]: p for p in case.run["data"]["panels"]}
        self.assertEqual(panels["threshold"]["player"], "slot")
        self.assertEqual(case.run["args"]["panel"], "threshold")
        self.assertEqual(case.run["setup"][0]["args"]["panel"], "arrival")

    def test_rig_pipeline_case_sits_on_the_animation_step(self):
        """The rig step joins the pipeline as a territory case: the
        character's animation step, judged on the action's report — the
        same judge as the action's own case on the item's art step."""
        case = self.by_id["action:rig@character/animation"]
        self.assertEqual(case.judge, "report")
        self.assertEqual(case.run["type"], "character")
        self.assertEqual(case.run["step"], "animation")
        self.assertEqual(self.by_id["action:rig"].run["type"], "item")

    def test_report_judges(self):
        """The new verdicts, at the unit level: each reads its handler's
        report the way judge_check reads the proportion result."""
        # One piece holds every vertex the triangles use, so an
        # honest one-piece report's share is the whole (the fixture
        # here once paired one piece with a 0.97 share — a report the
        # piece analysis cannot produce, unexercised while the judge
        # recorded the numbers without reading them).
        got = verdicts.judge_mesh_check({"ok": True, "verts": 1200, "share": 1.0, "pieces": 1})
        self.assertEqual(got["verdict"], "pass")
        self.assertEqual(got["measurements"], {"verts": 1200, "share": 1.0, "pieces": 1})
        # The mesh check must answer in its numbers (issue #1072): the
        # old judge passed every completed report, so an ok carrying no
        # numbers, or numbers that contradict the check they rode in
        # on, passed the case. A model in two pieces whose largest
        # holds most of it still passes — that bar is the checker's
        # own minimum share, not the judge's.
        got = verdicts.judge_mesh_check({"ok": True, "verts": 1200, "share": 0.97, "pieces": 2})
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(verdicts.judge_mesh_check({"ok": True})["verdict"], "fail")
        got = verdicts.judge_mesh_check({"ok": True, "verts": 1200, "share": 1.0, "pieces": 0})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("no triangles" in p for p in got["problems"]), got["problems"])
        got = verdicts.judge_mesh_check({"ok": True, "verts": 1200, "share": 0.4, "pieces": 1})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("one piece holds them all" in p for p in got["problems"]),
                        got["problems"])
        got = verdicts.judge_report({"status": "blocked", "mia": False, "skin": False,
                                     "bones": False, "reason": "not set in the host file",
                                     "build": {"status": "no body"}})
        self.assertEqual(got["verdict"], "pass")
        self.assertEqual(got["measurements"]["status"], "blocked")
        # The rig report's build leg rides along: a run that built records the
        # build's own measurements — the weights method it used, the vertices
        # left uncovered, the motion proof — and a run with nothing to rig
        # records the state it reported instead.
        got = verdicts.judge_report({
            "status": "blocked", "mia": False, "skin": False, "bones": False,
            "build": {"status": "pass", "weights": "proximity",
                      "coverage": {"verts": 90, "unweighted": 0},
                      "motion": {"max": 0.3, "mean": 0.1, "moved_fraction": 1.0},
                      "blend": "smoke-rig.blend"}})
        self.assertEqual(got["verdict"], "pass")
        self.assertEqual(got["measurements"]["build"], "pass")
        self.assertEqual(got["measurements"]["weights"], "proximity")
        self.assertEqual(got["measurements"]["unweighted"], 0)
        self.assertEqual(got["measurements"]["motion_max"], 0.3)
        got = verdicts.judge_report({"status": "ready", "mia": True, "skin": True,
                                     "bones": True, "build": {"status": "no body"}})
        self.assertEqual(got["measurements"]["build"], "no body")
        self.assertNotIn("weights", got["measurements"])
        # The report must answer, and answer consistently (issue
        # #1073): the old judge passed every completed report — a bare
        # stub with neither leg, a probe whose status contradicts its
        # own facts, and a claimed build the bridge would have refused
        # all fail now.
        self.assertEqual(verdicts.judge_report({"ok": True, "summary": "not-run"})["verdict"],
                         "fail")
        got = verdicts.judge_report({"status": "ready", "mia": False, "skin": False,
                                     "bones": False, "build": {"status": "no body"}})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("its own facts" in p for p in got["problems"]), got["problems"])
        got = verdicts.judge_report({
            "status": "blocked", "mia": False, "skin": False, "bones": False,
            "build": {"status": "pass", "weights": "proximity",
                      "coverage": {"verts": 90, "unweighted": 12},
                      "motion": {"max": 0.3}, "blend": "smoke-rig.blend"}})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("unweighted" in p for p in got["problems"]), got["problems"])
        got = verdicts.judge_tune({"status": "pass", "turns": 0})
        self.assertEqual(got["verdict"], "pass")
        self.assertEqual(got["measurements"]["turns"], 0)
        # The tune report must agree with its ok (issue #1072): the
        # handler's ok is true only when the loop ended in a pass, so
        # a report naming any other ending — or none — contradicts
        # the gate it rode in on, and the old judge passed it anyway.
        got = verdicts.judge_tune({"status": "limit", "turns": 2})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("'limit'" in p for p in got["problems"]), got["problems"])
        self.assertEqual(verdicts.judge_tune({"turns": 0})["verdict"], "fail")
        got = verdicts.judge_reviewed({"verdict": "pass", "failed": []})
        self.assertEqual(got["verdict"], "pass")
        # The review's report must agree with its ok the same way: a
        # verdict of fail, or a pass with failures standing against
        # it, is not the review the ok claims (issue #1072).
        got = verdicts.judge_reviewed({"verdict": "fail", "failed": ["outline"]})
        self.assertEqual(got["verdict"], "fail", got)
        got = verdicts.judge_reviewed({"verdict": "pass", "failed": ["outline"]})
        self.assertEqual(got["verdict"], "fail", got)
        self.assertTrue(any("standing against it" in p for p in got["problems"]),
                        got["problems"])
        got = verdicts.judge_describe({"description": "A standing figure on magenta.",
                                       "base": ["full body"], "traits": []})
        self.assertEqual(got["verdict"], "pass")
        self.assertEqual(verdicts.judge_describe({"description": "  "})["verdict"], "fail")

    def test_export_judge_reads_the_written_document(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "export.json"
            self.assertEqual(verdicts.judge_export(path)["verdict"], "fail")
            path.write_text(json.dumps({"id": "smoke-export", "areas": ["details", "art"]}),
                            encoding="utf-8")
            got = verdicts.judge_export(path)
            self.assertEqual(got["verdict"], "pass")
            self.assertEqual(got["measurements"]["areas"], 2)
            # An export of no areas wrote none of the subject's work
            # (issue #1072): under its subject's name it still fails.
            path.write_text(json.dumps({"id": "smoke-export", "areas": []}),
                            encoding="utf-8")
            got = verdicts.judge_export(path)
            self.assertEqual(got["verdict"], "fail", got)
            self.assertTrue(any("areas list is empty" in p for p in got["problems"]),
                            got["problems"])
            path.write_text(json.dumps({"areas": []}), encoding="utf-8")
            self.assertEqual(verdicts.judge_export(path)["verdict"], "fail")


class FingerprintPrincipleTests(unittest.TestCase):
    """The staleness principle, pinned component by component (issue #344):
    a case goes stale exactly when what it tests changed. PR #340 pinned
    the one instance that bit — the declaration's `skip`, scheduling state
    hashed as if it were test content. This class audits every component
    that feeds a fingerprint — the workflow file's bytes, the catalog
    row's hashed subset, the case declaration, the derived run dict — and
    pins, per component, the changes that MUST stale the case (they change
    what a run does or what it is judged against) and the changes that
    MUST NOT (administrative edits: display wording, measurements,
    estimates, notes, file layout). Two components the audit found missing
    rather than wrong — the fixture material a case feeds, and the action
    row / fed workflow bytes on the action path — were filed as issues
    #346 and #347 and landed with the recipe/type currency of issue #386
    in PR #389. A third missing component — the judge itself — was found
    by gap audit 2 (issues #458/#459/#460): a case judged by a different
    judge is a different test, and the fingerprint had never carried it.
    A fourth — the judge's identity, not only its name — was found by
    the post-#688 re-run wave (issue #717): the fingerprint carried
    which judge, never which version of it, so a measure fix left the
    old judge's verdicts standing. A fifth — the scenario the VL
    review judges against — was found by the value audit (issue
    #935, F-046): the words stood under a header declaring them
    deliberately unfingerprinted, so rewording one changed the
    judging without staling any run. The missing components' pins
    are the last tests in this class."""

    def setUp(self):
        from depthdriver.core import catalog
        self.catalog = catalog
        self.row = next(w for w in catalog.workflows() if w["id"] == "klein-base-4b")
        self.base = cases_mod._workflow_case(self.row, {})

    def _row_with(self, **changes):
        row = copy.deepcopy(self.row)
        row.update(changes)
        return row

    def _entry(self, case, verdict="pass"):
        return {"at": "2026-12-07T00:00:00-06:00", "machine": "testbox", "profile": "rtx3080-16gb",
                "verdict": verdict, "seconds": 12.5, "vram_mib": 8000,
                "fingerprint": case.fingerprint, "measurements": {}, "problems": [], "notProven": [],
                "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                            "size": [512, 512], "workflow": "klein-base-4b",
                            "models": [], "settings": {}}}

    def test_workflow_row_fields_that_change_the_run_stale_the_case(self):
        """The hashed row subset is the parts that change what a run does
        or loads: the kind (a different driver and judge), the file (a
        different graph), the inputs (different fixtures fed), the native
        size (a different run size), and the weight files (different
        models loaded). Each one, changed alone, moves the fingerprint."""
        models = {**self.row["models"], "files": ["a-different-checkpoint.safetensors"]}
        for changes in ({"kind": "still"}, {"file": "still/another-graph.json"},
                        {"inputs": ["DD:prompt"]}, {"native_px": 777}, {"models": models}):
            case = cases_mod._workflow_case(self._row_with(**changes), {})
            self.assertNotEqual(case.fingerprint, self.base.fingerprint, changes)

    def test_workflow_row_display_and_bookkeeping_fields_do_not_stale(self):
        """The rest of the row is presentation and bookkeeping: the label,
        the milestone port, the family grouping, the GPU need, the VRAM
        figures a measurement recorded (PR #241's edits were exactly
        these, and its passes stayed fresh), a free-text note, a heavy
        flag. None of it reaches a run, so none of it moves the
        fingerprint — including the models dict's `plain`, the display
        name the studio and the build list show for the setup's weights:
        it was hashed as part of the whole dict until issue #344, so
        rewording it staled the case it merely labelled."""
        for changes in ({"label": "A totally different label"}, {"needs": "cpu"},
                        {"port": "M9"}, {"family": "another-family"}, {"vram_mib": 1},
                        {"vram_est_mib": 12345}, {"note": "a brand new note"}, {"heavy": True}):
            case = cases_mod._workflow_case(self._row_with(**changes), {})
            self.assertEqual(case.fingerprint, self.base.fingerprint, changes)
        plain = {**self.row["models"], "plain": "The same weights, renamed for display"}
        renamed = cases_mod._workflow_case(self._row_with(models=plain), {})
        self.assertEqual(renamed.fingerprint, self.base.fingerprint)
        doc = {"cases": {self.base.id: self._entry(self.base)}}
        self.assertEqual(coverage_mod.case_state(renamed, doc), "pass")

    def test_workflow_decl_size_stales_but_declaration_layout_does_not(self):
        """A declared size override changes the run, so it stales the
        case (the #340 test pins the skip the same way from the other
        side). Layout does not: the same declaration or row written with
        its keys in another order — a reformatted smoke.yaml, a regrouped
        catalog file — is the same case."""
        resized = cases_mod._workflow_case(self.row, {"size": [256, 256]})
        self.assertNotEqual(resized.fingerprint, self.base.fingerprint)
        reordered_row = {k: self.row[k] for k in reversed(list(self.row.keys()))}
        self.assertEqual(cases_mod._workflow_case(reordered_row, {}).fingerprint,
                         self.base.fingerprint)
        sized = cases_mod._workflow_case(self.row, {"size": [512, 512], "skip": "a reason"})
        reordered_decl = cases_mod._workflow_case(self.row, {"skip": "a reason", "size": [512, 512]})
        self.assertEqual(reordered_decl.fingerprint, sized.fingerprint)
        self.assertNotEqual(sized.fingerprint, self.base.fingerprint)

    def test_the_ask_and_the_scenario_are_both_fingerprinted(self):
        """The prompt is run material — the model works from it, so a new
        ask re-proves the case. The scenario is review material — the
        words the VL review judges a kept result against — and since
        issue #935 it is fingerprinted too: the review renders its
        verdict against those words, so rewording one stales every run
        whose review was rendered against the old words, instead of
        changing the judging invisibly under identical-looking state.
        (This test pinned the opposite until #935; the exclusion it
        recorded is reversed, here and in the header over the tables.)"""
        from unittest import mock
        prompt, negative = cases_mod._KIND_ASK["multi-ref-still"]
        with mock.patch.dict(cases_mod._KIND_ASK,
                             {"multi-ref-still": ("An entirely different ask.", negative)}):
            self.assertNotEqual(cases_mod._workflow_case(self.row, {}).fingerprint,
                                self.base.fingerprint)
        with mock.patch.dict(cases_mod._KIND_SCENARIO,
                             {"multi-ref-still": "Entirely reworded review words."}):
            self.assertNotEqual(cases_mod._workflow_case(self.row, {}).fingerprint,
                                self.base.fingerprint)

    def test_a_scenario_reword_stales_nothing_the_review_never_reads(self):
        """The scenario component belongs only to the cases the VL review
        reads. The review case itself is never reviewed — the review is
        its judge — so its words ride outside its fingerprint, and
        rewording them leaves the case exactly as fresh as it was; the
        op and command cases, which the review never reads either,
        carry no scenario component at all (issue #935)."""
        from unittest import mock
        row = next(w for w in self.catalog.workflows() if w["id"] == "qwen3-vl-int8")
        base = cases_mod._workflow_case(row, {})
        self.assertNotIn("scenario", base.parts)
        with mock.patch.dict(cases_mod._WORKFLOW_SCENARIO,
                             {"qwen3-vl-int8": "Entirely reworded review words."}):
            reworded = cases_mod._workflow_case(row, {})
        self.assertNotEqual(reworded.scenario, base.scenario)
        self.assertEqual(reworded.fingerprint, base.fingerprint)

    def test_a_territory_scenario_reword_stales_its_case(self):
        """A territory case is judged against its territory's own
        scenario (issue #1076), and that text rides the territory
        case's fingerprint on the same rule (issue #935): rewording
        the territory's words stales the territory case, whose
        standing reviews were rendered against them."""
        from unittest import mock
        case_id = "action:generate@biome/art"
        before = {c.id: c for c in cases_mod.derive_cases()}[case_id]
        self.assertIn("scenario", before.parts)
        with mock.patch.dict(cases_mod._TERRITORY_SCENARIO,
                             {case_id: "Entirely reworded territory words."}):
            after = {c.id: c for c in cases_mod.derive_cases()}[case_id]
        self.assertNotEqual(after.fingerprint, before.fingerprint)

    def test_fixture_constants_the_judges_hold_are_fingerprinted(self):
        """Where a judge's expectation is derived from a fixture, the
        expectation rides in the run dict, so retuning the fixture
        re-proves the case: the card's region colours for the repaint
        cases, the noise level for the denoise case. (The drawings
        themselves are hashed too, since issue #346 — the last tests in
        this class pin that half.)"""
        from unittest import mock
        repaint_row = next(w for w in self.catalog.workflows() if w["id"] == "sdxl-edit")
        repaint = cases_mod._workflow_case(repaint_row, {})
        colours = {**fixtures.CARD_REGION_COLOURS, "circle": "green"}
        with mock.patch.object(fixtures, "CARD_REGION_COLOURS", colours):
            self.assertNotEqual(cases_mod._workflow_case(repaint_row, {}).fingerprint,
                                repaint.fingerprint)
        denoise_row = next(w for w in self.catalog.workflows() if w["id"] == "scunet-denoise")
        denoise = cases_mod._workflow_case(denoise_row, {})
        with mock.patch.object(fixtures, "NOISE_SIGMA", fixtures.NOISE_SIGMA + 1.0):
            self.assertNotEqual(cases_mod._workflow_case(denoise_row, {}).fingerprint,
                                denoise.fingerprint)

    def test_workflow_file_bytes_are_fingerprinted(self):
        """The graph itself is the largest part of what a workflow case
        tests: rewriting the saved file with the same bytes (a touch, a
        re-save) keeps the fingerprint, and changing one byte moves it.
        A path with no file hashes as the plain word `missing`."""
        import shutil
        from unittest import mock

        from depthdriver import shared
        self.assertEqual(cases_mod._file_hash(Path("/nonexistent/nothing.json")), "missing")
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "workflows"
            shutil.copytree(shared("workflows"), tree)
            real = cases_mod.shared
            patched = lambda name: tree if name == "workflows" else real(name)
            with mock.patch.object(cases_mod, "shared", patched):
                before = cases_mod._workflow_case(self.row, {})
                target = tree / self.row["file"]
                target.write_bytes(target.read_bytes())
                self.assertEqual(cases_mod._workflow_case(self.row, {}).fingerprint,
                                 before.fingerprint)
                target.write_bytes(target.read_bytes() + b" ")
                self.assertNotEqual(cases_mod._workflow_case(self.row, {}).fingerprint,
                                    before.fingerprint)

    def _action_decl(self, action):
        return next(d for d in cases_mod.declarations()["actions"] if d["action"] == action)

    def test_action_decl_fields_stale_the_case(self):
        """Every field an action declaration carries feeds its run — the
        studio type and step it runs on, the job args, the step data set
        first, the setup jobs, the fixture inputs, the model steer, the
        offer that lends the action to a step, the palette a snap holds
        to — so changing any one of them, on the declarations that carry
        it, moves the fingerprint."""
        tile = self._action_decl("tile")
        base = cases_mod._action_case(copy.deepcopy(tile))
        for changes in ({"type": "item"}, {"step": "other-step"}, {"args": {"kind": "wall"}},
                        {"data": {"tiles": []}}):
            decl = copy.deepcopy(tile)
            decl.update(changes)
            self.assertNotEqual(cases_mod._action_case(decl).fingerprint, base.fingerprint, changes)
        wang = self._action_decl("wang")
        wang_base = cases_mod._action_case(copy.deepcopy(wang))
        decl = copy.deepcopy(wang)
        decl["setup"] = list(decl["setup"]) + [dict(decl["setup"][0])]
        self.assertNotEqual(cases_mod._action_case(decl).fingerprint, wang_base.fingerprint)
        variant = self._action_decl("variant")
        variant_base = cases_mod._action_case(copy.deepcopy(variant))
        for changes in ({"offer": False}, {"model": "sd15-edit"}, {"inputs": {"image": "card512"}},
                        {"args": {"text": "Change the red square to a blue square."}}):
            decl = copy.deepcopy(variant)
            decl.update(changes)
            self.assertNotEqual(cases_mod._action_case(decl).fingerprint,
                                variant_base.fingerprint, changes)
        snap = self._action_decl("palette-snap")
        snap_base = cases_mod._action_case(copy.deepcopy(snap))
        decl = copy.deepcopy(snap)
        decl["palette"] = [[1, 2, 3]] + list(decl["palette"][1:])
        self.assertNotEqual(cases_mod._action_case(decl).fingerprint, snap_base.fingerprint)

    def test_action_decl_layout_does_not_stale_the_case(self):
        """The same declaration with its keys in another order — a
        reformatted smoke.yaml — is the same case."""
        tile = self._action_decl("tile")
        base = cases_mod._action_case(copy.deepcopy(tile))
        reordered = {k: tile[k] for k in reversed(list(tile.keys()))}
        self.assertEqual(cases_mod._action_case(reordered).fingerprint, base.fingerprint)

    def test_action_family_is_a_set_not_a_list(self):
        """An action case covers its workflow family as a set: a new
        workflow joining the family changes what the case may run, so it
        stales the case — but the order the family sits in the catalog
        file is layout, and reordering it stales nothing (the models
        beside the family were always a sorted set; the workflow ids
        were hashed in file order until issue #344)."""
        from unittest import mock
        variant = self._action_decl("variant")
        base = cases_mod._action_case(copy.deepcopy(variant))
        real = self.catalog.workflows
        with mock.patch.object(self.catalog, "workflows", lambda: list(reversed(real()))):
            self.assertEqual(cases_mod._action_case(copy.deepcopy(variant)).fingerprint,
                             base.fingerprint)
        member = copy.deepcopy(next(w for w in real() if w["id"] == "sdxl-edit"))
        member["id"] = "a-new-edit-workflow"
        with mock.patch.object(self.catalog, "workflows", lambda: real() + [member]):
            self.assertNotEqual(cases_mod._action_case(copy.deepcopy(variant)).fingerprint,
                                base.fingerprint)

    def test_action_family_models_are_a_set(self):
        """The family's weight files are hashed as a sorted set: the same
        files listed in another order within their rows changes nothing,
        and a file joining or leaving the set re-proves the case."""
        from unittest import mock
        variant = self._action_decl("variant")
        base = cases_mod._action_case(copy.deepcopy(variant))
        real = self.catalog.workflows

        def flipped():
            rows = copy.deepcopy(real())
            for w in rows:
                files = (w.get("models") or {}).get("files")
                if files:
                    w["models"]["files"] = list(reversed(files))
            return rows
        with mock.patch.object(self.catalog, "workflows", flipped):
            self.assertEqual(cases_mod._action_case(copy.deepcopy(variant)).fingerprint,
                             base.fingerprint)

        def grown():
            rows = copy.deepcopy(real())
            row = next(w for w in rows if w["id"] == "sdxl-edit")
            row["models"]["files"] = list(row["models"]["files"]) + ["an-extra-lora.safetensors"]
            return rows
        with mock.patch.object(self.catalog, "workflows", grown):
            self.assertNotEqual(cases_mod._action_case(copy.deepcopy(variant)).fingerprint,
                                base.fingerprint)

    def test_action_expect_constants_are_fingerprinted(self):
        """An ops case's expectation is derived from the fixture it
        feeds, so retuning the fixture re-proves the case — here the
        speckle blocks the majority-vote judge holds a run to."""
        from unittest import mock
        decl = self._action_decl("majority-vote")
        base = cases_mod._action_case(copy.deepcopy(decl))
        # The patched value stays a colour: the fixture is rendered for
        # its material hash as well now (issue #346), so a nonsense
        # stand-in would fail the drawing instead of moving the case.
        with mock.patch.object(fixtures, "BLOCKS_SPECKLE", (1, 2, 3)):
            self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                base.fingerprint)

    def test_action_workflow_inputs_name_the_file_they_feed(self):
        """A `workflow:<id>` input resolves to that workflow's saved
        file, and the resolved name is fingerprinted: pointing the
        workflow at a different file re-proves the case that feeds it.
        (The file's bytes are hashed on the action path too, since
        issue #347 — pinned with the other currency tests below.)"""
        from unittest import mock
        decl = {"action": "tile", "type": "area", "step": "art",
                "inputs": {"graph": "workflow:tile-seamless"}}
        base = cases_mod._action_case(copy.deepcopy(decl))
        self.assertEqual(base.run["inputs"], {"graph": "workflow-file:tile/tile-seamless.json"})
        real_workflow = self.catalog.workflow

        def renamed(wid):
            row = real_workflow(wid)
            if wid == "tile-seamless" and row:
                return {**row, "file": "tile/a-renamed-graph.json"}
            return row
        with mock.patch.object(self.catalog, "workflow", renamed):
            self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                base.fingerprint)

    def test_fixture_drawings_are_fingerprinted(self):
        """The fixture material a case feeds is hashed from the drawings
        themselves (issue #346): redraw a fixture and the cases feeding
        it stale; a fixture the case does not feed costs it nothing.
        Until this landed, only a fixture's name was fingerprinted, so
        redrawing the test card left a dozen cases reading as fresh
        passes on a picture they never saw."""
        from unittest import mock
        edit_row = next(w for w in self.catalog.workflows() if w["id"] == "klein-base-4b-edit")
        base = cases_mod._workflow_case(edit_row, {})

        def redrawn_card(path, size=fixtures.SIZE):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"the card, redrawn")
            return path
        with mock.patch.object(fixtures, "card", redrawn_card):
            self.assertNotEqual(cases_mod._workflow_case(edit_row, {}).fingerprint,
                                base.fingerprint)
        # The wang case feeds grass, stone and the mask, not the card:
        # redrawing the card leaves it exactly as fresh as it was.
        wang_row = next(w for w in self.catalog.workflows() if w["id"] == "wang-masked-edit")
        wang = cases_mod._workflow_case(wang_row, {})
        with mock.patch.object(fixtures, "card", redrawn_card):
            self.assertEqual(cases_mod._workflow_case(wang_row, {}).fingerprint,
                             wang.fingerprint)

        def redrawn_grass(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"the grass, redrawn")
            return path
        with mock.patch.object(fixtures, "grass", redrawn_grass):
            self.assertNotEqual(cases_mod._workflow_case(wang_row, {}).fingerprint,
                                wang.fingerprint)

    def test_action_fixture_drawings_are_fingerprinted(self):
        """The same on the action path: the majority-vote case feeds the
        blocks fixture, so redrawing blocks stales it — over and above
        the speckle constant its expectation already carried."""
        from unittest import mock
        decl = self._action_decl("majority-vote")
        base = cases_mod._action_case(copy.deepcopy(decl))

        def redrawn_blocks(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"the blocks, redrawn")
            return path
        with mock.patch.object(fixtures, "blocks", redrawn_blocks):
            self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                base.fingerprint)

    def test_action_row_run_relevant_fields_stale_the_case(self):
        """An action case fingerprints its action's catalog row by the
        parts that change what a run does (issue #347): the op chain an
        ops action executes, what it makes, its workflow kind, its job
        fields' functional shape. The display and bookkeeping parts —
        label, about prose, milestone port, family grouping, inputs
        prose, the GPU need — change no run, so they stale nothing, the
        way a workflow row's label and needs stale nothing."""
        from unittest import mock
        decl = self._action_decl("tile")
        base = cases_mod._action_case(copy.deepcopy(decl))
        real_actions = self.catalog.actions

        def with_row(changes):
            rows = copy.deepcopy(real_actions())
            rows["tile"].update(changes)
            return rows
        for changes in ({"ops": ["seamless"]}, {"makes": "mesh"},
                        {"workflow_kind": "still"}, {"fields": []}):
            with mock.patch.object(self.catalog, "actions",
                                   lambda c=changes: with_row(c)):
                self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                    base.fingerprint, changes)
        for changes in ({"label": "A different label"}, {"about": "Different prose."},
                        {"port": "M9"}, {"family": "other"}, {"inputs": "other inputs"},
                        {"needs": "cpu"}, {"gpu": False}):
            with mock.patch.object(self.catalog, "actions",
                                   lambda c=changes: with_row(c)):
                self.assertEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                 base.fingerprint, changes)

    def test_action_fed_workflow_bytes_are_fingerprinted(self):
        """A workflow file an action case feeds is hashed by its bytes,
        not only named (issue #347): the `correct` case feeds a saved
        workflow, and editing that graph re-proves the case — the same
        rule the workflow path always had."""
        import shutil
        from unittest import mock

        from depthdriver import shared
        decl = self._action_decl("correct")
        base = cases_mod._action_case(copy.deepcopy(decl))
        fed = self.catalog.workflow("qwen-int8")["file"]
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "workflows"
            shutil.copytree(shared("workflows"), tree)
            real = cases_mod.shared
            patched = lambda name: tree if name == "workflows" else real(name)
            with mock.patch.object(cases_mod, "shared", patched):
                self.assertEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                 base.fingerprint)
                target = tree / fed
                target.write_bytes(target.read_bytes() + b" ")
                self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                    base.fingerprint)

    def test_action_recipe_and_type_files_are_fingerprinted(self):
        """An action case runs through its type's recipe in the starter
        template (the runner copies the template fresh for the scratch
        game), so the recipe file and the type file are fingerprinted
        (issue #386): editing the body recipe stales the body case and
        no other type's case; editing the type file stales its cases
        too."""
        import shutil
        from unittest import mock
        decl = self._action_decl("body")
        base = cases_mod._action_case(copy.deepcopy(decl))
        tile = cases_mod._action_case(copy.deepcopy(self._action_decl("tile")))
        template = cases_mod.PKG_DIR / "templates" / "game" / "depthdriver"
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp)
            dest = pkg / "templates" / "game" / "depthdriver"
            shutil.copytree(template / "recipes", dest / "recipes")
            shutil.copytree(template / "types", dest / "types")
            with mock.patch.object(cases_mod, "PKG_DIR", pkg):
                self.assertEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                 base.fingerprint)
                recipe = dest / "recipes" / "character" / "body.yaml"
                recipe.write_bytes(recipe.read_bytes() + b"\n# a tuning edit\n")
                edited = cases_mod._action_case(copy.deepcopy(decl))
                self.assertNotEqual(edited.fingerprint, base.fingerprint)
                # Another type's recipe is not this case's material:
                # the tile case (area/art) is exactly as fresh as it was.
                self.assertEqual(cases_mod._action_case(
                    copy.deepcopy(self._action_decl("tile"))).fingerprint, tile.fingerprint)
                type_file = dest / "types" / "character.yaml"
                type_file.write_bytes(type_file.read_bytes() + b"\n# an edit\n")
                self.assertNotEqual(cases_mod._action_case(copy.deepcopy(decl)).fingerprint,
                                    edited.fingerprint)

    def test_the_judge_is_fingerprinted(self):
        """The judge is part of what a case tests — the third component
        the audits found missing (gap audit 2, issues #458/#459/#460,
        after #346/#347): the same workflow case derived under a
        different judge is a different test, so its fingerprint moves
        and an entry recorded under the old judge reads stale; the same
        holds on the action path."""
        from unittest import mock

        with mock.patch.dict(cases_mod._WORKFLOW_JUDGE, {self.row["id"]: "inpaint"}):
            rejudged = cases_mod._workflow_case(self.row, {})
        self.assertEqual(rejudged.judge, "inpaint")
        self.assertNotEqual(rejudged.fingerprint, self.base.fingerprint)
        doc = {"cases": {self.base.id: self._entry(self.base)}}
        self.assertEqual(coverage_mod.case_state(rejudged, doc), "stale")
        # The action path's judge map lives inside _action_case, so its
        # pin is the payload itself: the judge rides in the parts the
        # fingerprint is made of, for every action case (and the
        # TerritoryCaseTests pins record what its arrival cost).
        for case in cases_mod.derive_cases():
            self.assertEqual(case.parts["judge"]["kind"], case.judge, case.id)

    def test_the_judges_identity_is_fingerprinted(self):
        """The judge part is an identity, not only a name (issue #717):
        which judge, a hash of the code behind its verdict, and — for
        the cases the VL review reads — the review's identity. A judge
        whose code changed is a different judge, so its cases re-prove;
        before the identity arrived, the part was the bare name and a
        measure fix (issue #688's chest yardstick) left verdicts the
        broken ruler gave standing as covered passes.

        The entries below are recorded the pre-identity way — the same
        payload with the bare name in the judge part's place, hashed
        the way the old derivation hashed it — and they read stale
        under the new derivation, on the workflow path and on the
        action path alike. That one-time wave is the mechanism working:
        every standing verdict is re-proved once under the judge as it
        now stands, and from then on a judge change stales exactly the
        cases that judge reads."""
        from depthdriver.smoke import judgeid

        part = self.base.parts["judge"]
        self.assertEqual(part["kind"], self.base.judge)
        self.assertEqual(part["code"], judgeid.machine_identity(self.base.judge))
        self.assertEqual(part["review"], judgeid.review_identity())
        body = cases_mod._action_case(copy.deepcopy(self._action_decl("body")))
        self.assertEqual(body.parts["judge"]["code"], judgeid.machine_identity("mesh"))
        for case in (self.base, body):
            old_parts = {**case.parts, "judge": case.judge}
            entry = {**self._entry(case),
                     "fingerprint": cases_mod._hash(old_parts), "parts": old_parts}
            doc = {"cases": {case.id: entry}}
            self.assertEqual(coverage_mod.case_state(case, doc), "stale", case.id)


class NotesTests(TempDirCase):
    """Smoke notes: a person's comments and flags on smoke results. Their
    own store beside the ledger — the ledger is machine proof and is never
    written by a note; a note snapshots the run it was made on, so a flag
    stays attached to that run when the case runs again."""

    def setUp(self):
        super().setUp()
        self.file = Path(self.td.name) / "smoke-notes.json"
        self.cases = cases_mod.derive_cases()
        self.case = next(c for c in self.cases if c.id == "workflow:klein-base-4b")
        self.entry = {"at": "2026-12-07T00:00:00-06:00", "verdict": "pass",
                      "fingerprint": self.case.fingerprint,
                      "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                                  "size": [512, 512], "workflow": "klein-base-4b",
                                  "models": [], "settings": {}}}

    def test_notes_live_beside_the_ledger(self):
        import os
        from unittest import mock

        from depthdriver.smoke import notes as notes_mod

        ledger_file = Path(self.td.name) / "deep" / "smoke.json"
        with mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(ledger_file)}):
            self.assertEqual(notes_mod.notes_path(), ledger_file.parent / "smoke-notes.json")

    def test_add_edit_remove_roundtrip(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        self.assertEqual(doc["cases"], {})
        note = notes_mod.add(doc, self.case.id, "The knight's sword is bent.",
                             flagged=True, by="Vira", entry=self.entry)
        self.assertEqual(note["run"], {"at": self.entry["at"],
                                       "fingerprint": self.case.fingerprint, "verdict": "pass"})
        notes_mod.save(doc, self.file)
        doc = notes_mod.load(self.file)
        (saved,) = notes_mod.for_case(doc, self.case.id)
        self.assertEqual(saved["text"], "The knight's sword is bent.")
        self.assertTrue(saved["flagged"])
        self.assertEqual(saved["by"], "Vira")
        self.assertEqual(notes_mod.flagged_count(doc), 1)

        edited = notes_mod.edit(doc, self.case.id, note["id"], text="Bent and doubled.",
                                flagged=False)
        self.assertEqual(edited["text"], "Bent and doubled.")
        self.assertFalse(edited["flagged"])
        self.assertIn("edited_at", edited)
        self.assertEqual(edited["run"]["fingerprint"], self.case.fingerprint)  # the run never moves
        self.assertEqual(notes_mod.flagged_count(doc), 0)

        notes_mod.remove(doc, self.case.id, note["id"])
        self.assertEqual(notes_mod.for_case(doc, self.case.id), [])
        notes_mod.save(doc, self.file)
        self.assertEqual(notes_mod.load(self.file)["cases"], {})  # empty cases are dropped

    def test_note_without_a_run_snapshots_nothing(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        note = notes_mod.add(doc, self.case.id, "Run this one next.", entry=None)
        self.assertIsNone(note["run"])
        self.assertIsNone(note["by"])

    def test_words_are_required_and_bounded(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        with self.assertRaises(ValueError):
            notes_mod.add(doc, self.case.id, "   ")
        with self.assertRaises(ValueError):
            notes_mod.add(doc, self.case.id, "x" * (notes_mod.MAX_TEXT + 1))
        note = notes_mod.add(doc, self.case.id, "fine")
        with self.assertRaises(ValueError):
            notes_mod.edit(doc, self.case.id, "no-such-id", text="x")
        with self.assertRaises(ValueError):
            notes_mod.remove(doc, self.case.id, "no-such-id")
        self.assertEqual(notes_mod.for_case(doc, self.case.id)[0]["id"], note["id"])

    def test_a_flag_needs_no_words_but_a_comment_still_does(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        # One tap, no words: the flag itself is the message (#491).
        note = notes_mod.add(doc, self.case.id, "", flagged=True)
        self.assertEqual(note["text"], "")
        self.assertTrue(note["flagged"])
        self.assertEqual(notes_mod.flagged_count(doc), 1)
        # Words are addable after, through the edit flow.
        edited = notes_mod.edit(doc, self.case.id, note["id"], text="The sword is bent.")
        self.assertEqual(edited["text"], "The sword is bent.")
        # An edit may also leave the words empty while the flag stands.
        edited = notes_mod.edit(doc, self.case.id, note["id"], text="")
        self.assertEqual(edited["text"], "")
        self.assertTrue(edited["flagged"])
        # But words and flag cleared together leave a note that says
        # nothing: still refused, like a wordless comment.
        with self.assertRaises(ValueError):
            notes_mod.edit(doc, self.case.id, note["id"], text="", flagged=False)
        with self.assertRaises(ValueError):
            notes_mod.add(doc, self.case.id, "", flagged=False)

    def test_damaged_notes_file_is_a_plain_error(self):
        from depthdriver.smoke import notes as notes_mod

        self.file.write_text('{"schema": "dd.smoke-notes/1", "cases": []}', encoding="utf-8")
        with self.assertRaises(ValueError):
            notes_mod.load(self.file)

    def test_coverage_carries_notes_and_the_flagged_total(self):
        from depthdriver.smoke import notes as notes_mod

        doc = {"schema": ledger_mod.SCHEMA,
               "cases": {self.case.id: {**self.entry, "machine": "testbox", "profile": "p",
                                        "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                        "problems": [], "notProven": []}}}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                      flagged=True, entry=self.entry)
        cov = coverage_mod.coverage(doc, notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass")
        self.assertEqual(row["flagged"], 1)
        self.assertEqual(row["notes"][0]["text"], "Passed, but the pose is wrong.")
        self.assertEqual(cov["flagged"], 1)
        text = coverage_mod.render_text(cov, {})
        # The note is worded, so it is also the person's verdict on
        # the pass (issue #849): the row reads as a person fail, and
        # the flagged total still counts the flag itself.
        self.assertIn("person fail (by no name): Passed, but the pose is wrong.", text)
        self.assertIn("Flagged for a look by a person: 1 note", text)
        # Without a notes document the rows carry no judgment at all.
        plain = coverage_mod.coverage(doc)
        self.assertEqual(plain["flagged"], 0)
        self.assertEqual(next(r for r in plain["workflows"]
                              if r["id"] == "klein-base-4b")["notes"], [])

    def test_resolve_marks_a_note_done_and_keeps_it_as_history(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        note = notes_mod.add(doc, self.case.id, "Passed, but the pose is wrong.",
                             flagged=True, by="Vira", entry=self.entry)
        self.assertEqual(notes_mod.flagged_count(doc), 1)
        done = notes_mod.resolve(doc, self.case.id, note["id"],
                                 resolution="Fixed in the triage pass; the re-run poses right.",
                                 by="Muse")
        self.assertEqual(done["resolution"]["text"],
                         "Fixed in the triage pass; the re-run poses right.")
        self.assertEqual(done["resolution"]["by"], "Muse")
        self.assertIn("at", done["resolution"])
        # The note, its flag and its run all stay — only the counting moves.
        self.assertTrue(done["flagged"])
        self.assertEqual(done["run"]["fingerprint"], self.case.fingerprint)
        self.assertEqual(notes_mod.flagged_count(doc), 0)
        self.assertEqual(notes_mod.resolved_count(doc), 1)
        notes_mod.save(doc, self.file)
        doc = notes_mod.load(self.file)
        (saved,) = notes_mod.for_case(doc, self.case.id)
        self.assertTrue(notes_mod.is_resolved(saved))
        self.assertFalse(notes_mod.is_outstanding(saved))
        # Editing the words afterwards never un-resolves it.
        notes_mod.edit(doc, self.case.id, note["id"], text="Pose was wrong.")
        self.assertTrue(notes_mod.is_resolved(notes_mod.for_case(doc, self.case.id)[0]))

    def test_resolve_needs_an_account_of_what_was_done(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        note = notes_mod.add(doc, self.case.id, "Needs a look.", flagged=True, entry=self.entry)
        for empty in ("", "   "):
            with self.assertRaises(ValueError) as caught:
                notes_mod.resolve(doc, self.case.id, note["id"], resolution=empty)
            self.assertIn("say what was done", str(caught.exception))
        with self.assertRaises(ValueError):
            notes_mod.resolve(doc, self.case.id, note["id"],
                              resolution="x" * (notes_mod.MAX_TEXT + 1))
        with self.assertRaises(ValueError):
            notes_mod.resolve(doc, self.case.id, "no-such-id", resolution="done")
        # A refused resolve leaves the note outstanding.
        self.assertEqual(notes_mod.flagged_count(doc), 1)
        self.assertNotIn("resolution", notes_mod.for_case(doc, self.case.id)[0])

    def test_a_notes_file_from_before_resolving_loads_unchanged(self):
        from depthdriver.smoke import notes as notes_mod

        # The pre-change shape: notes carry no resolution key at all.
        old = {"schema": "dd.smoke-notes/1",
               "cases": {self.case.id: [
                   {"id": "abcd1234", "at": "2026-12-07T00:00:00-06:00", "by": "Vira",
                    "text": "Passed, but the pose is wrong.", "flagged": True,
                    "run": {"at": self.entry["at"], "fingerprint": self.case.fingerprint,
                            "verdict": "pass"}}]}}
        self.file.write_text(json.dumps(old), encoding="utf-8")
        doc = notes_mod.load(self.file)
        (note,) = notes_mod.for_case(doc, self.case.id)
        self.assertFalse(notes_mod.is_resolved(note))
        self.assertTrue(notes_mod.is_outstanding(note))
        self.assertEqual(notes_mod.flagged_count(doc), 1)
        self.assertEqual(notes_mod.resolved_count(doc), 0)

    def test_coverage_stops_counting_a_resolved_flag(self):
        from depthdriver.smoke import notes as notes_mod

        doc = {"schema": ledger_mod.SCHEMA,
               "cases": {self.case.id: {**self.entry, "machine": "testbox", "profile": "p",
                                        "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                        "problems": [], "notProven": []}}}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        note = notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                             flagged=True, entry=self.entry)
        notes_mod.resolve(notes_doc, self.case.id, note["id"],
                          resolution="Answered: the pose is the guide's, by design.", by="Muse")
        cov = coverage_mod.coverage(doc, notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["flagged"], 0)
        self.assertEqual(cov["flagged"], 0)
        self.assertEqual(cov["resolved"], 1)
        # The note itself still rides on the row, resolution and all.
        self.assertEqual(row["notes"][0]["resolution"]["text"],
                         "Answered: the pose is the guide's, by design.")
        text = coverage_mod.render_text(cov, {})
        self.assertIn("marked done: 1", text)

    def _passed_doc(self):
        return {"schema": ledger_mod.SCHEMA,
                "cases": {self.case.id: {**self.entry, "machine": "testbox", "profile": "p",
                                         "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                         "problems": [], "notProven": []}}}

    def test_a_persons_worded_note_on_a_pass_is_her_fail_verdict(self):
        # Issue #849: the note she wrote before the rule existed was a
        # plain comment — no flag — and it counts the same: the words
        # are the verdict. The run state stays pass (the machine's
        # record is not rewritten); the verdict rides on the row, and
        # the failed figure names the person as its source.
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                      by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass")
        self.assertIsNotNone(row["person_fail"])
        self.assertEqual(row["person_fail"]["text"], "Passed, but the pose is wrong.")
        self.assertEqual(row["person_fail"]["by"], "Vira")
        self.assertEqual(coverage_mod.person_fail(row), row["person_fail"])
        self.assertEqual(cov["person_failed"], 1)
        text = coverage_mod.render_text(cov, {})
        self.assertIn("Failed in all: 1 (0 machine, 1 person)", text)
        self.assertIn("person fail (by Vira): Passed, but the pose is wrong.", text)

    def test_a_flagged_worded_note_on_a_pass_is_also_a_person_fail(self):
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "The corner is clipped.",
                      flagged=True, by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertIsNotNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 1)

    def test_a_wordless_flag_on_a_pass_is_not_a_verdict(self):
        # Issue #693 stands: a flag alone says "needs another look" —
        # it counts as a flag, never as a fail verdict.
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "", flagged=True, by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)
        self.assertEqual(row["flagged"], 1)
        self.assertEqual(row["vl_flagged"], 0)

    def test_a_machines_worded_note_on_a_pass_is_not_a_person_fail(self):
        # The VL review's flag is a model's opinion, however it is
        # worded: it asks for a look, it is not a person's verdict.
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id,
                      "VL review flagged this result — the reviewing model answered No.",
                      flagged=True, by="VL review", entry=self.entry)
        notes_mod.add(notes_doc, self.case.id,
                      "Mesh corroboration flagged this result — a claim was backed.",
                      flagged=True, by="Mesh corroboration", entry=self.entry)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)
        self.assertEqual(cov["vl_flagged"], 2)
        self.assertEqual(row["flagged"], 2)
        self.assertEqual(row["vl_flagged"], 2)

    def test_the_row_flag_split_names_a_mixture_as_a_mixture(self):
        # Issue #1058: the row carries its own author split beside
        # its flag count, so the face can name the author when the
        # flags are one author's — and a mixture reads as neither
        # author's alone (the person's word stands for it).
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id,
                      "VL review flagged this result — the reviewing model answered No.",
                      flagged=True, by="VL review", entry=self.entry)
        notes_mod.add(notes_doc, self.case.id, "the pose is wrong",
                      flagged=True, by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["flagged"], 2)
        self.assertEqual(row["vl_flagged"], 1)

    def test_resolving_the_note_restores_the_machine_standing(self):
        # The deliberate close-out is the escape: the verdict lifts and
        # the case is simply passed again, everywhere the rule reads.
        from depthdriver.smoke import notes as notes_mod

        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        note = notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                             by="Vira", entry=self.entry)
        before = coverage_mod.coverage(self._passed_doc(), notes_doc)
        self.assertEqual(before["person_failed"], 1)
        notes_mod.resolve(notes_doc, self.case.id, note["id"],
                          resolution="Re-posed and re-run: it stands right now.", by="Muse")
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)
        text = coverage_mod.render_text(cov, {})
        self.assertNotIn("person fail", text)
        self.assertNotIn("person)", text.split("Covered:")[1].split("\n")[0])

    def test_a_verdict_speaks_only_for_the_run_it_was_written_on(self):
        # A fresh run is a new result: a note written on an earlier
        # run does not fail it. The note rides forward only as what
        # it also is — a flag, when it was flagged — asking for a
        # look at the new evidence (issue #646's rule for flags).
        from depthdriver.smoke import notes as notes_mod

        older = {**self.entry, "at": "2026-12-06T00:00:00-06:00"}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                      flagged=True, by="Vira", entry=older)
        cov = coverage_mod.coverage(self._passed_doc(), notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)
        self.assertEqual(row["flagged"], 1)

    def test_a_persons_note_on_a_failed_case_is_not_a_person_fail(self):
        # The rule is for results the checkers passed: a note on a
        # machine failure adds words to a failure that already stands.
        from depthdriver.smoke import notes as notes_mod

        doc = self._passed_doc()
        doc["cases"][self.case.id] = {**doc["cases"][self.case.id], "verdict": "fail"}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "And the pose is wrong too.",
                      by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(doc, notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "fail")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)
        text = coverage_mod.render_text(cov, {})
        self.assertIn("1 failed", text)
        self.assertNotIn("machine, ", text)

    def test_a_persons_note_on_a_stale_case_waits_for_the_fresh_run(self):
        # A stale case is owed a run, not a verdict (issue #646): the
        # note rides forward and speaks when the fresh run lands.
        from depthdriver.smoke import notes as notes_mod

        doc = self._passed_doc()
        doc["cases"][self.case.id] = {**doc["cases"][self.case.id],
                                      "fingerprint": "an older shape of the case"}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        notes_mod.add(notes_doc, self.case.id, "Passed, but the pose is wrong.",
                      by="Vira", entry=self.entry)
        cov = coverage_mod.coverage(doc, notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "stale")
        self.assertIsNone(row["person_fail"])
        self.assertEqual(cov["person_failed"], 0)

    def test_review_and_skip_records_roundtrip(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        self.assertIsNone(notes_mod.review_of(doc, self.case.id, self.entry))
        self.assertIsNone(notes_mod.skip_of(doc, self.case.id, self.entry))
        skip = notes_mod.record_skip(doc, self.case.id, by="Vira", entry=self.entry)
        self.assertEqual(skip["run"], {"at": self.entry["at"],
                                       "fingerprint": self.case.fingerprint, "verdict": "pass"})
        self.assertEqual(notes_mod.skip_of(doc, self.case.id, self.entry), skip)
        review = notes_mod.record_review(doc, self.case.id, by="Vira", entry=self.entry)
        self.assertEqual(notes_mod.review_of(doc, self.case.id, self.entry), review)
        # A review settles the queue position: the skip is gone.
        self.assertIsNone(notes_mod.skip_of(doc, self.case.id, self.entry))
        notes_mod.save(doc, self.file)
        doc = notes_mod.load(self.file)
        self.assertEqual(notes_mod.review_of(doc, self.case.id, self.entry)["by"], "Vira")
        self.assertEqual(doc["skips"], {})
        # Skipping a case already reviewed for this run is refused —
        # it has left the queue, and there is nothing to send back.
        with self.assertRaises(ValueError):
            notes_mod.record_skip(doc, self.case.id, entry=self.entry)

    def test_review_and_skip_speak_only_about_their_run(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        notes_mod.record_review(doc, self.case.id, entry=self.entry)
        notes_mod.record_skip(doc, "workflow:qwen-int8", entry=self.entry)
        later = {**self.entry, "at": "2026-12-08T00:00:00-06:00"}
        self.assertIsNone(notes_mod.review_of(doc, self.case.id, later))
        self.assertIsNone(notes_mod.skip_of(doc, "workflow:qwen-int8", later))
        # A record made before the case had run matches only while the
        # case still has no run; the first run makes it history.
        notes_mod.record_skip(doc, "workflow:sdxl", entry=None)
        self.assertIsNotNone(notes_mod.skip_of(doc, "workflow:sdxl", None))
        self.assertIsNone(notes_mod.skip_of(doc, "workflow:sdxl", self.entry))

    def test_known_issue_records_roundtrip(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        self.assertIsNone(notes_mod.known_of(doc, self.case.id, self.entry))
        record = notes_mod.attach_issue(doc, self.case.id, 607,
                                        title="Proportion measurer degenerates",
                                        by="Vira", entry=self.entry)
        self.assertEqual(record["run"], {"at": self.entry["at"],
                                         "fingerprint": self.case.fingerprint,
                                         "verdict": "pass"})
        self.assertEqual([i["number"] for i in record["issues"]], [607])
        self.assertEqual(record["issues"][0]["by"], "Vira")
        self.assertIsNone(record["parked"])
        # A second attach joins the same record; re-attaching a number
        # already there only fills in its title.
        notes_mod.attach_issue(doc, self.case.id, "608", by="Vira", entry=self.entry)
        record = notes_mod.attach_issue(doc, self.case.id, "#608",
                                        title="Masked-edit mask does not hold",
                                        entry=self.entry)
        self.assertEqual([i["number"] for i in record["issues"]], [607, 608])
        self.assertEqual(record["issues"][1]["title"], "Masked-edit mask does not hold")
        # Park, un-park, park again: the park is a stamp, the issues stay.
        record = notes_mod.park_known(doc, self.case.id, by="Vira", entry=self.entry)
        self.assertEqual(record["parked"]["by"], "Vira")
        record = notes_mod.unpark_known(doc, self.case.id, entry=self.entry)
        self.assertIsNone(record["parked"])
        notes_mod.park_known(doc, self.case.id, entry=self.entry)
        notes_mod.save(doc, self.file)
        doc = notes_mod.load(self.file)
        record = notes_mod.known_of(doc, self.case.id, self.entry)
        self.assertEqual([i["number"] for i in record["issues"]], [607, 608])
        self.assertIsNotNone(record["parked"])
        # Detaching one issue keeps the record and the park; detaching
        # the last removes the record whole — the case is a queue case.
        record = notes_mod.detach_issue(doc, self.case.id, 607)
        self.assertEqual([i["number"] for i in record["issues"]], [608])
        self.assertIsNotNone(record["parked"])
        self.assertIsNone(notes_mod.detach_issue(doc, self.case.id, 608))
        self.assertIsNone(notes_mod.known_of(doc, self.case.id, self.entry))
        self.assertEqual(doc["known"], {})

    def test_known_issue_refusals(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        # Parking takes an attached issue first.
        with self.assertRaises(ValueError):
            notes_mod.park_known(doc, self.case.id, entry=self.entry)
        # Un-parking takes a park; detaching takes an attachment.
        with self.assertRaises(ValueError):
            notes_mod.unpark_known(doc, self.case.id, entry=self.entry)
        with self.assertRaises(ValueError):
            notes_mod.detach_issue(doc, self.case.id, 607)
        # An issue is its number: anything else is refused in plain words.
        for bad in ("", "abc", "12.5", 0, -3, None, True):
            with self.assertRaises(ValueError, msg=repr(bad)):
                notes_mod.attach_issue(doc, self.case.id, bad, entry=self.entry)
        notes_mod.attach_issue(doc, self.case.id, 607, entry=self.entry)
        with self.assertRaises(ValueError):
            notes_mod.detach_issue(doc, self.case.id, 608)
        # A reviewed case has left the queue: parking it is refused,
        # like skipping it is.
        notes_mod.record_review(doc, self.case.id, entry=self.entry)
        with self.assertRaises(ValueError):
            notes_mod.park_known(doc, self.case.id, entry=self.entry)

    def test_known_issue_speaks_only_about_its_run(self):
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load(self.file)
        notes_mod.attach_issue(doc, self.case.id, 607, entry=self.entry)
        notes_mod.park_known(doc, self.case.id, entry=self.entry)
        later = {**self.entry, "at": "2026-12-08T00:00:00-06:00"}
        self.assertIsNone(notes_mod.known_of(doc, self.case.id, later))
        # Attaching against the new run starts a fresh record for it:
        # the old run's issues and park do not speak for the new result.
        record = notes_mod.attach_issue(doc, self.case.id, 622, entry=later)
        self.assertEqual([i["number"] for i in record["issues"]], [622])
        self.assertIsNone(record["parked"])
        self.assertEqual(notes_mod.known_of(doc, self.case.id, later), record)

    def test_coverage_carries_the_known_record(self):
        from depthdriver.smoke import notes as notes_mod

        doc = {"schema": ledger_mod.SCHEMA,
               "cases": {self.case.id: {**self.entry, "machine": "testbox", "profile": "p",
                                        "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                        "problems": [], "notProven": []}}}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        row = next(r for r in coverage_mod.coverage(doc, notes_doc)["workflows"]
                   if r["id"] == "klein-base-4b")
        self.assertIsNone(row["known"])
        notes_mod.attach_issue(notes_doc, self.case.id, 607, entry=self.entry)
        notes_mod.park_known(notes_doc, self.case.id, entry=self.entry)
        row = next(r for r in coverage_mod.coverage(doc, notes_doc)["workflows"]
                   if r["id"] == "klein-base-4b")
        self.assertEqual([i["number"] for i in row["known"]["issues"]], [607])
        self.assertIsNotNone(row["known"]["parked"])

    def test_coverage_carries_the_queue_facts_and_the_proof_boundary(self):
        from depthdriver.smoke import notes as notes_mod

        fail_entry = {**self.entry, "verdict": "fail",
                      "problems": ["the picture is blank (its brightness barely varies)"]}
        doc = {"schema": ledger_mod.SCHEMA,
               "cases": {self.case.id: {**fail_entry, "machine": "testbox", "profile": "p",
                                         "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                        "problems": fail_entry["problems"], "notProven": []}}}
        notes_doc = {"schema": notes_mod.SCHEMA, "cases": {}}
        cov = coverage_mod.coverage(doc, notes_doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        # A fresh judged failure is proven on its face: no eyes needed.
        self.assertEqual(row["state"], "fail")
        self.assertTrue(row["proof_failed"])
        self.assertTrue(coverage_mod.proof_failed(row))
        self.assertIsNone(row["review"])
        self.assertIsNone(row["skip"])
        # A pass is not a proof of anything, and neither is an
        # unjudged run — both still take a person's judgement.
        for verdict in ("pass", "unjudged"):
            doc["cases"][self.case.id] = {**self.entry, "verdict": verdict,
                                          "machine": "testbox", "profile": "p",
                                          "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                          "problems": [], "notProven": []}
            row = next(r for r in coverage_mod.coverage(doc, notes_doc)["workflows"]
                       if r["id"] == "klein-base-4b")
            self.assertFalse(row["proof_failed"], verdict)
        # The review and skip recorded for the run ride on the row;
        # recorded against an earlier run, they do not.
        doc["cases"][self.case.id] = {**self.entry, "machine": "testbox", "profile": "p",
                                      "seconds": 1.0, "vram_mib": 1, "measurements": {},
                                      "problems": [], "notProven": []}
        notes_mod.record_skip(notes_doc, self.case.id, entry=self.entry)
        row = next(r for r in coverage_mod.coverage(doc, notes_doc)["workflows"]
                   if r["id"] == "klein-base-4b")
        self.assertIsNotNone(row["skip"])
        notes_mod.record_review(notes_doc, self.case.id, entry=self.entry)
        row = next(r for r in coverage_mod.coverage(doc, notes_doc)["workflows"]
                   if r["id"] == "klein-base-4b")
        self.assertIsNotNone(row["review"])
        self.assertIsNone(row["skip"])  # the review cleared it


def _fake_case(cid: str, base: str | None, models: tuple[str, ...]) -> cases_mod.Case:
    return cases_mod.Case(id=cid, kind="workflow", label=cid, workflows=(), models=models,
                          base=base, judge="picture")


class ScheduleTests(unittest.TestCase):
    def test_mixed_models_come_out_grouped(self):
        cases = [_fake_case("workflow:a1", "a.safetensors", ("a.safetensors", "vae-a.safetensors")),
                 _fake_case("workflow:b1", "b.safetensors", ("b.safetensors",)),
                 _fake_case("workflow:a2", "a.safetensors", ("a.safetensors", "vae-a.safetensors")),
                 _fake_case("workflow:b2", "b.safetensors", ("b.safetensors", "enc-b.safetensors")),
                 _fake_case("workflow:a3", "a.safetensors", ("a.safetensors", "vae-b.safetensors"))]
        ordered = schedule_mod.schedule(cases)
        bases = [c.base for c in ordered]
        self.assertEqual(bases, ["a.safetensors"] * 3 + ["b.safetensors"] * 2)
        # Inside the a group, the two cases sharing auxiliaries sit together.
        a_ids = [c.id for c in ordered if c.base == "a.safetensors"]
        self.assertEqual(set(a_ids[:2]), {"workflow:a1", "workflow:a2"})
        self.assertEqual(schedule_mod.count_changes(cases), {"base": 4, "aux": 0})
        self.assertEqual(schedule_mod.count_changes(ordered), {"base": 1, "aux": 2})

    def test_change_counting(self):
        same = [_fake_case("workflow:x", "a.safetensors", ("a.safetensors",)),
                _fake_case("workflow:y", "a.safetensors", ("a.safetensors",))]
        self.assertEqual(schedule_mod.count_changes(same), {"base": 0, "aux": 0})
        self.assertEqual(schedule_mod.count_changes(same[:1]), {"base": 0, "aux": 0})
        self.assertEqual(schedule_mod.count_changes([]), {"base": 0, "aux": 0})
        unknown = [_fake_case("action:g", None, ("m1.safetensors",)),
                   _fake_case("action:h", None, ("m2.safetensors",))]
        # Unknown bases group together: no base swap, one auxiliary change.
        self.assertEqual(schedule_mod.count_changes(schedule_mod.schedule(unknown)),
                         {"base": 0, "aux": 1})

    def test_states_put_untested_work_ahead_of_prompt_redos(self):
        """With coverage states supplied, owed-ness ranks before model
        grouping: a never-run case runs before a prompt-redo even when the
        redo's model group would sort first — and the redo is still in the
        order when it is the only thing owed."""
        redo = _fake_case("workflow:redo", "a.safetensors", ("a.safetensors",))
        never = _fake_case("workflow:never", "z.safetensors", ("z.safetensors",))
        states = {redo.id: "no-prompt", never.id: "never"}
        self.assertEqual([c.id for c in schedule_mod.schedule([redo, never], states=states)],
                         ["workflow:never", "workflow:redo"])
        self.assertEqual([c.id for c in schedule_mod.schedule([redo], states=states)],
                         ["workflow:redo"])
        # The subset property holds with states too.
        failed = _fake_case("workflow:failed", "m.safetensors", ("m.safetensors",))
        states = {**states, failed.id: "fail"}
        full = [c.id for c in schedule_mod.schedule([redo, never, failed], states=states)]
        self.assertEqual(full, ["workflow:never", "workflow:failed", "workflow:redo"])
        subset = [c.id for c in schedule_mod.schedule([redo, failed], states=states)]
        self.assertEqual(subset, [cid for cid in full if cid != "workflow:never"])

    def test_subset_keeps_relative_order(self):
        """The resumability property: scheduling a filtered subset gives the
        full order with the other cases removed — never a re-scramble."""
        cases = [_fake_case(f"workflow:{n}", base, (base,))
                 for n, base in (("a", "m2"), ("b", "m1"), ("c", "m2"), ("d", "m3"), ("e", "m1"))]
        full = [c.id for c in schedule_mod.schedule(cases)]
        subset = [c for c in cases if c.id in ("workflow:b", "workflow:c", "workflow:e")]
        self.assertEqual([c.id for c in schedule_mod.schedule(subset)],
                         [cid for cid in full if cid in ("workflow:b", "workflow:c", "workflow:e")])


class SelectTests(unittest.TestCase):
    def setUp(self):
        self.cases = cases_mod.derive_cases()
        self.case = next(c for c in self.cases if c.id == "workflow:klein-base-4b")
        entry = {"fingerprint": self.case.fingerprint, "verdict": "pass",
                 "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                             "size": [512, 512], "workflow": "klein-base-4b",
                             "models": [], "settings": {}}}
        self.doc = {"schema": ledger_mod.SCHEMA, "cases": {self.case.id: entry}}

    def test_default_skips_fresh_passes(self):
        picked = select(self.cases, self.doc)
        self.assertNotIn(self.case, picked)
        self.assertTrue(any(c.id == "workflow:sdxl" for c in picked))  # never run: owed

    def test_missing_and_stale_filters(self):
        self.assertNotIn(self.case, select(self.cases, self.doc, missing=True))
        stale_doc = {"schema": ledger_mod.SCHEMA,
                     "cases": {self.case.id: {"fingerprint": "old", "verdict": "pass"}}}
        self.assertIn(self.case, select(self.cases, stale_doc, stale=True))
        self.assertNotIn(self.case, select(self.cases, stale_doc, missing=True))

    def test_named_and_unknown(self):
        self.assertEqual(select(self.cases, self.doc, names=("klein-base-4b",)), [self.case])
        self.assertIsNone(select(self.cases, self.doc, names=("nope",)))


class RunnerFakeTests(TempDirCase):
    """Whole cases through the runner against the fake: the ledger gains real
    entries, VRAM is recorded from the poll, and the founding path — the tile
    action — passes on a seamless, saturated fake tile."""

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)
        made = fixtures.build(self.base / "fx")
        self.fake = FakeComfy(made["mesh"])
        self.ledger_file = self.base / "smoke.json"
        self.cases = {c.id: c for c in cases_mod.derive_cases()}

    def _run(self, *ids):
        return runner_mod.run_cases([self.cases[i] for i in ids], client=self.fake,
                                    ledger_file=self.ledger_file, wait_s=0,
                                    progress=lambda s: None, scratch_base=self.base / "run")

    def test_workflow_case_passes_and_ledgers(self):
        outcome = self._run("workflow:qwen-int8")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertEqual(row["vram_mib"], 8192)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["verdict"], "pass")
        self.assertEqual(outcome["changes"], {"base": 0, "aux": 0})

    def test_a_run_records_the_fingerprints_parts(self):
        """The entry carries the parts the case's fingerprint is made of,
        recorded at run time, so `dd smoke --why` can later name the part
        that changed instead of leaving it a hand diff (issue #356)."""
        self._run("workflow:qwen-int8")
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:qwen-int8"]
        self.assertEqual(entry["parts"],
                         cases_mod.fingerprint_parts(self.cases["workflow:qwen-int8"]))

    def test_tile_action_case_passes(self):
        outcome = self._run("action:tile")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_wang_action_case_passes(self):
        outcome = self._run("action:wang")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    # -- the sheet action's judge (issue #1074)

    def _sheet_cell(self, arm_dy=0):
        """One 256px animation frame in the frames-2d shape — the
        VerdictTests cell, carried here so a sheet packed from these
        cells passes the sheet judge's animation QA whole."""
        im = Image.new("RGB", (256, 256), (210, 210, 205))
        d = ImageDraw.Draw(im)
        d.ellipse([108, 12, 148, 52], fill=(200, 160, 120))
        d.rectangle([96, 52, 160, 140], fill=(40, 50, 120))
        d.rectangle([96, 52, 160, 72], fill=(205, 35, 35))
        d.rectangle([160, 60 + arm_dy, 236, 84 + arm_dy], fill=(200, 160, 120))
        d.rectangle([100, 140, 120, 212], fill=(60, 60, 60))
        d.rectangle([136, 140, 156, 212], fill=(60, 60, 60))
        d.rectangle([96, 212, 124, 224], fill=(20, 20, 20))
        d.rectangle([132, 212, 160, 224], fill=(20, 20, 20))
        return im

    def _sheet_strip(self, cells):
        """A packed sheet in the handler's shape: the cells in one
        row on the background the frames were drawn on."""
        im = Image.new("RGB", (256 * len(cells), 256), (210, 210, 205))
        for i, cell in enumerate(cells):
            im.paste(cell, (i * 256, 0))
        return im

    def _sheet_verdict(self, sheets):
        """The sheet case's verdict over planted packed sheets: a
        stub studio whose game root holds them, and a result in the
        real handler's shape — a recorded sheet path and a recorded
        per-clip spec per clip, the kept files named as the action's
        added rows. `sheets` maps a clip name to (strip, spec)."""
        from types import SimpleNamespace
        root = self.base / "sheet-game"
        root.mkdir(exist_ok=True)
        result = {"ok": True, "sheets": {}, "frames": {}, "added": []}
        for clip, (strip, spec) in sheets.items():
            rel = f"gen/subject-sheet-{clip}.png"
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            strip.save(dest)
            result["sheets"][clip] = rel
            result["frames"][clip] = spec
            result["added"].append({"path": rel})
        studio = SimpleNamespace(game=SimpleNamespace(root=root, export={}))
        case = self.cases["action:sheet"]
        return runner_mod._action_verdict(case, studio, result)

    def test_sheet_action_case_passes_on_an_honest_sheet(self):
        """The sheet case through its own judge (issue #1074): an
        honest packed sheet — every cell holding the whole figure,
        at the recorded spec's geometry — passes, with the sheet
        judge's cell reading on record under its clip's name."""
        cells = [self._sheet_cell(dy) for dy in (0, 12, 24, 12)]
        spec = {"count": 4, "columns": 4, "w": 256, "h": 256, "origin": [0, 0]}
        verdict, kept = self._sheet_verdict({"walk": (self._sheet_strip(cells), spec)})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        self.assertEqual(verdict["measurements"]["walk_sheet_cell"], [256, 256])
        self.assertEqual(len(kept), 1)

    def test_sheet_action_case_fails_the_defective_sheets_by_name(self):
        """The defects the picture judge could not see (issue
        #1074): each defective sheet passes the picture judge whole
        — it is a plausible picture — and the sheet judge fails it,
        naming the defect and the clip it rode in on."""
        spec = {"count": 4, "columns": 4, "w": 256, "h": 256, "origin": [0, 0]}
        cells = [self._sheet_cell(dy) for dy in (0, 12, 24, 12)]
        blank = Image.new("RGB", (256, 256), (210, 210, 205))
        doubled = Image.new("RGB", (256, 256), (210, 210, 205))
        small = self._sheet_cell(12).resize((128, 256))
        doubled.paste(small, (0, 0))
        doubled.paste(small, (128, 0))
        spilled = Image.new("RGB", (1024, 256), (210, 210, 205))
        spilled.paste(cells[0], (0, 0))
        spilled.paste(cells[1], (256, 0))
        spilled.paste(cells[3], (768, 0))
        spilled.paste(cells[2], (622, 0))
        plants = {
            "an empty cell": (self._sheet_strip([cells[0], blank, cells[2], cells[3]]),
                              spec, "hold no figure"),
            "a doubled cell": (self._sheet_strip([cells[0], doubled, cells[2], cells[3]]),
                               spec, "grid of pictures"),
            "a figure cut off at its cell's edge": (spilled, spec, "stray piece"),
            "a count the file does not hold": (self._sheet_strip(cells),
                                               {**spec, "count": 3}, "does not slice"),
        }
        for name, (strip, sp, problem) in plants.items():
            with self.subTest(defect=name):
                verdict, kept = self._sheet_verdict({"walk": (strip, sp)})
                self.assertEqual(verdict["verdict"], "fail", verdict)
                self.assertTrue(any(p.startswith("walk:") and problem in p
                                    for p in verdict["problems"]), verdict["problems"])
                self.assertEqual(verdicts.judge_picture(kept[0])["verdict"], "pass")

    def test_sheet_action_case_folds_every_clips_sheet(self):
        """Two clips, two sheets (issue #1074): the honest sheet
        passes its reading and the defective one fails the case, its
        problem carrying its own clip's name — judging only the
        first sheet would leave the other clip's packing unread."""
        spec = {"count": 4, "columns": 4, "w": 256, "h": 256, "origin": [0, 0]}
        cells = [self._sheet_cell(dy) for dy in (0, 12, 24, 12)]
        blank = Image.new("RGB", (256, 256), (210, 210, 205))
        verdict, kept = self._sheet_verdict({
            "walk": (self._sheet_strip(cells), spec),
            "idle": (self._sheet_strip([cells[0], blank, cells[2], cells[3]]), spec)})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any(p.startswith("idle:") and "hold no figure" in p
                            for p in verdict["problems"]), verdict["problems"])
        self.assertEqual(verdict["measurements"]["walk_sheet_cell"], [256, 256])
        self.assertEqual(len(kept), 2)

    def test_piece_territory_case_passes_and_ledgers(self):
        """The first territory case end to end (issue #353): generate on
        the customization type's piece step — the case PR #329 landed
        without — runs and records under its own id, and the action's
        own case gains no entry from its run."""
        outcome = self._run("action:generate@customization/piece")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        doc = ledger_mod.load(self.ledger_file)
        entry = doc["cases"]["action:generate@customization/piece"]
        self.assertEqual(entry["verdict"], "pass")
        self.assertNotIn("action:generate", doc["cases"])
        # The recorded ask names the piece the case declares, in the
        # composed prompt — not the walk's field filler.
        self.assertIn("straight nose", entry["request"]["prompt"])
        # The #487 shape end to end: the run made a spread of four
        # variants in one pass, and the entry records the whole
        # spread — four judged, the pick named — with all four kept.
        m = entry["measurements"]
        self.assertEqual(m["spread_candidates"], 4)
        self.assertEqual(m["spread_verdicts"], ["pass"] * 4)
        self.assertEqual(len(m["spread_elsewhere_share"]), 4)
        self.assertIn(m["spread_picked"], range(4))
        self.assertEqual(len(entry["artifacts"]), 4)
        # And the pick is a real pick: on the subject the run left
        # behind, exactly one of the piece step's four stills stands
        # approved, and it is one of the kept variants.
        from depthdriver.config.load import load_game
        from depthdriver.studio.server import make_api
        game = load_game(self.base / "run" / "game")
        backend = make_api(game, False).b
        summary = next(s for s in backend.store.list_subjects()
                       if "customization/piece" in s["name"])
        doc2 = backend.store.load(summary["id"])
        stills = [s for s in backend.stills(doc2) if s.get("step") == "piece"]
        self.assertEqual(len(stills), 4)
        approved = [s for s in stills if s["state"] == "approved"]
        self.assertEqual(len(approved), 1)
        kept_names = {a["name"] for a in entry["artifacts"]}
        self.assertIn(Path(approved[0]["path"]).name, kept_names)

    def _spread_verdict(self, files):
        """The piece case's verdict over planted pictures: a stub
        studio whose game root holds them, and a result naming them
        as the action's outs — the shape the picture handler returns."""
        from types import SimpleNamespace
        root = self.base / "spread-game"
        root.mkdir(exist_ok=True)
        outs = []
        for name, painter in files:
            painter(root / name)
            outs.append(name)
        studio = SimpleNamespace(game=SimpleNamespace(root=root, export={}))
        case = self.cases["action:generate@customization/piece"]
        return runner_mod._action_verdict(case, studio, {"ok": True, "outs": outs})

    def _report_verdict(self, case_id, result, files=None):
        """A report case's verdict over a planted result: a stub
        studio whose game root holds any planted files, and the
        result the handler is made to have returned — judged by the
        runner's own dispatch, the path a real run's report takes."""
        from types import SimpleNamespace
        root = self.base / "report-game"
        root.mkdir(exist_ok=True)
        for name, text in (files or {}).items():
            (root / name).write_text(text, encoding="utf-8")
        studio = SimpleNamespace(game=SimpleNamespace(root=root, export={}))
        return runner_mod._action_verdict(self.cases[case_id], studio, result)

    def test_report_cases_reject_planted_reports(self):
        """Issue #1072's negative controls: every report action's
        case, fed through the runner a report its judge must reject —
        a bare stub, numbers that contradict the check they rode in
        on, a loop or review whose own ending is not the pass its ok
        claims, an export that wrote nothing — fails by name, while
        the honest report for the same case passes the same path. A
        checker that approves everything passes none of these."""
        # rig: the probe's status contradicts its own facts, and the
        # bare stub the pre-#1073 judge passed; the honest blocked
        # report passes.
        verdict, _ = self._report_verdict("action:rig", {
            "ok": True, "status": "ready", "mia": False, "skin": False,
            "bones": False, "build": {"status": "no body"}})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any("its own facts" in p for p in verdict["problems"]), verdict)
        verdict, _ = self._report_verdict("action:rig", {"ok": True, "summary": "not-run"})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        verdict, _ = self._report_verdict("action:rig", {
            "ok": True, "status": "blocked", "mia": False, "skin": False,
            "bones": False, "build": {"status": "no body"}})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        # mesh: an ok carrying no numbers, and one whose single piece
        # holds less than the whole; the checker's own numbers pass.
        verdict, _ = self._report_verdict("action:mesh", {"ok": True})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any("no verts" in p for p in verdict["problems"]), verdict)
        verdict, _ = self._report_verdict("action:mesh", {
            "ok": True, "verts": 1200, "share": 0.4, "pieces": 1})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        verdict, _ = self._report_verdict("action:mesh", {
            "ok": True, "verts": 1200, "share": 1.0, "pieces": 1})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        # tune: the loop's own ending is the limit, not the pass its
        # ok claims; a first-review pass passes.
        verdict, _ = self._report_verdict("action:tune", {
            "ok": True, "status": "limit", "turns": 2})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any("'limit'" in p for p in verdict["problems"]), verdict)
        verdict, _ = self._report_verdict("action:tune", {
            "ok": True, "status": "pass", "turns": 0})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        # review: the review's own verdict is fail, and a claimed
        # pass with a failure standing against it; a clean pass
        # passes.
        verdict, _ = self._report_verdict("action:review", {
            "ok": True, "verdict": "fail", "failed": ["outline"]})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        verdict, _ = self._report_verdict("action:review", {
            "ok": True, "verdict": "pass", "failed": ["outline"]})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        verdict, _ = self._report_verdict("action:review", {
            "ok": True, "verdict": "pass", "failed": []})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        # reference: nothing was stored; a stored description passes.
        # (Whether the words describe the picture is the case's
        # declared not-proven — no machine check grades them.)
        verdict, _ = self._report_verdict("action:reference", {
            "ok": True, "description": "  ", "base": [], "traits": []})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        verdict, _ = self._report_verdict("action:reference", {
            "ok": True, "description": "A standing figure on magenta.",
            "base": ["full body"], "traits": []})
        self.assertEqual(verdict["verdict"], "pass", verdict)
        # export: the written document names its subject but carries
        # no areas — the send wrote none of its work; a document
        # carrying the subject's areas passes.
        verdict, _ = self._report_verdict("action:export", {
            "ok": True, "export": "export.json"},
            files={"export.json": json.dumps({"id": "smoke-export", "areas": []})})
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any("areas list is empty" in p for p in verdict["problems"]),
                        verdict)
        verdict, _ = self._report_verdict("action:export", {
            "ok": True, "export": "export.json"},
            files={"export.json": json.dumps({"id": "smoke-export",
                                              "areas": ["details", "art"]})})
        self.assertEqual(verdict["verdict"], "pass", verdict)

    def test_the_pick_lands_on_the_drawn_variant(self):
        """The heart of #487: a spread whose first variant is the
        blank magenta field #467 kept returning is judged on its
        best variant, not its first — the drawn one is picked, the
        verdict is its pass, and the whole spread is on record."""
        def blank(path):
            Image.new("RGB", (256, 256), (255, 0, 255)).save(path)
        verdict, kept = self._spread_verdict(
            [("v1.png", blank), ("v2.png", _checker), ("v3.png", blank)])
        self.assertEqual(verdict["verdict"], "pass", verdict)
        m = verdict["measurements"]
        self.assertEqual(m["spread_candidates"], 3)
        self.assertEqual(m["spread_verdicts"], ["fail", "pass", "fail"])
        self.assertEqual(m["spread_picked"], 1)
        self.assertEqual(verdict["picked"], "v2.png")
        self.assertEqual(len(kept), 3)

    def test_an_all_blank_spread_fails_on_its_best(self):
        """The honest other side: when every variant comes back
        blank, the case fails — on the best of them, with the spread
        recorded, not silently and not on first-variant luck."""
        def blank(path):
            Image.new("RGB", (256, 256), (255, 0, 255)).save(path)
        verdict, _kept = self._spread_verdict([("v1.png", blank), ("v2.png", blank)])
        self.assertEqual(verdict["verdict"], "fail", verdict)
        self.assertTrue(any("flat colour" in p for p in verdict["problems"]),
                        verdict["problems"])
        m = verdict["measurements"]
        self.assertEqual(m["spread_candidates"], 2)
        self.assertEqual(m["spread_verdicts"], ["fail", "fail"])
        self.assertEqual(m["spread_elsewhere_share"], [0.0, 0.0])

    def test_generate_territory_cases_pass_and_ledger(self):
        """Gap audit 2's generate territories end to end (issues
        #450–#454): each runs on its own type's art step and records
        under its own id, and the recorded ask names the concrete
        thing the case's Look declares — not the walk's field filler."""
        ids = ("action:generate@decoration/art", "action:generate@projectile/art",
               "action:generate@resource/art", "action:generate@ui/art",
               "action:generate@biome/art")
        # All five in one call, a sweep's shape: a call shares one
        # scratch game, and the runner names each case's subject for
        # the case (issue #469), so same-action cases no longer
        # collide on the name.
        outcome = self._run(*ids)
        rows = {r["case"]: r for r in outcome["results"]}
        for cid in ids:
            self.assertEqual(rows[cid]["verdict"], "pass", rows[cid])
        doc = ledger_mod.load(self.ledger_file)
        for cid in ids:
            self.assertEqual(doc["cases"][cid]["verdict"], "pass", cid)
        self.assertNotIn("action:generate", doc["cases"])
        entry = doc["cases"]["action:generate@decoration/art"]
        self.assertIn("barrel", entry["request"]["prompt"])

    def test_same_action_cases_share_one_call(self):
        """Two cases for one action in ONE run_cases call (issue #469):
        the action's own case and its piece territory case. A call
        shares one scratch game, and the runner used to name every
        action case's subject "Smoke <action>", so the second case's
        subject creation was refused as a duplicate and that case
        failed. Both now run and ledger under their own ids."""
        outcome = self._run("action:generate", "action:generate@customization/piece")
        rows = {r["case"]: r for r in outcome["results"]}
        for cid in ("action:generate", "action:generate@customization/piece"):
            self.assertEqual(rows[cid]["verdict"], "pass", rows[cid])
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["action:generate"]["verdict"], "pass")
        self.assertEqual(doc["cases"]["action:generate@customization/piece"]["verdict"], "pass")

    def test_edit_case_records_the_card_it_was_given(self):
        outcome = self._run("workflow:qwen-int8-edit")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome["results"][0])
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:qwen-int8-edit"]
        # The case feeds the card at its working size (issue #694);
        # the recorded role is the card's plain words either way.
        self.assertEqual([(r["role"], r["name"]) for r in entry["inputs"]],
                         [("The test card", "card-1024.png")])
        self.assertIsNotNone(artifacts_mod.locate(entry["inputs"][0], self.ledger_file))
        self.assertEqual(entry["fail_inputs"], [])

    def test_still_case_records_that_it_was_fed_nothing(self):
        self._run("workflow:qwen-int8")
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:qwen-int8"]
        self.assertIn("inputs", entry)
        self.assertEqual(entry["inputs"], [])

    def test_refine_case_records_its_picture_and_mesh(self):
        self._run("workflow:hi3d-int8")
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:hi3d-int8"]
        self.assertEqual([(r["role"], r["name"]) for r in entry["inputs"]],
                         [("The picture it refined from", "silhouette.png"),
                          ("The mesh it worked on", "figure-mesh.glb")])

    def test_failed_body_case_keeps_its_judged_mesh_for_review(self):
        """Issue #781: a body build the machine gates fail inside the
        studio job used to leave a ledger entry with no artifacts at
        all — the failed job raised through the runner before its
        outputs were collected, and the review path (which reads the
        entry's artifacts) had nothing to locate, so exactly the
        meshes most needing a second judge were silently
        unreviewable. The fake's strip mesh fails the body case's
        declared gates (see test_the_body_cases_gates_still_bite), so
        this run is that failure end to end: the verdict stays the
        machine fail, and the mesh that was judged is the run's kept
        output, reachable through the review path."""
        outcome = self._run("action:body@boss/model")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        self.assertIn("the body job ended failed", row["problems"][0])
        case = self.cases["action:body@boss/model"]
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        mesh_refs = [r for r in entry["artifacts"] if r["kind"] == "mesh"]
        self.assertEqual(len(mesh_refs), 1, entry)
        self.assertIsNotNone(artifacts_mod.locate(mesh_refs[0], self.ledger_file))
        fail_refs = [r for r in entry["fail_artifacts"] if r["kind"] == "mesh"]
        self.assertEqual(len(fail_refs), 1, entry)
        self.assertIsNotNone(artifacts_mod.locate(fail_refs[0], self.ledger_file))
        # The review path proper: the run is owed a review, and the
        # panels it would show the reviewer build from the kept mesh.
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(case, doc))
        shown = review_mod.result_panels(case, entry, sheet_dir=self.base / "panels",
                                         ledger_file=self.ledger_file)
        self.assertIsNotNone(shown)
        panels, _captions = shown
        self.assertTrue(panels)
        self.assertTrue(all(p.is_file() for p in panels))

    def test_passed_mesh_case_keeps_its_mesh_as_before(self):
        """The other side of #781: a mesh run that passes keeps its
        mesh exactly as it always has — the kept GLB in the latest
        slot, nothing in the failing slot, and the review owed."""
        outcome = self._run("workflow:hunyuan-2.1")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        case = self.cases["workflow:hunyuan-2.1"]
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        mesh_refs = [r for r in entry["artifacts"] if r["kind"] == "mesh"]
        self.assertEqual(len(mesh_refs), 1, entry)
        self.assertEqual(mesh_refs[0]["slot"], "latest")
        self.assertIsNotNone(artifacts_mod.locate(mesh_refs[0], self.ledger_file))
        self.assertEqual(entry["fail_artifacts"], [])
        self.assertTrue(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    def test_no_prompt_cases_record_that_they_sent_no_prompt(self):
        """The denoise, mesh and refine kinds take no text prompt, so
        plan() sends none — and the ledger record must say so (issue
        #629). Before the fix the recording fell back to the composed
        text, so these entries carried the full item composition
        ("Game art, one clear subject … This object, centered,
        three-quarter view …") as if a model had been sent it."""
        for cid in ("workflow:scunet-denoise", "workflow:hi3d-int8",
                    "workflow:hunyuan-2.1"):
            with self.subTest(case=cid):
                self._run(cid)
                entry = ledger_mod.load(self.ledger_file)["cases"][cid]
                request = entry["request"]
                self.assertIn("prompt", request)
                self.assertIsNone(request["prompt"])
                self.assertIsNone(request["negative"])
                self.assertNotIn("Game art", json.dumps(request))

    def test_a_prompt_case_records_exactly_what_it_sent(self):
        """The other side of #629: a prompt-carrying kind's record is
        the prompt the filled workflow actually held — the style lock
        in front of the case's ask, the case's negative alongside —
        unchanged by the no-prompt fix."""
        self._run("workflow:qwen-int8")
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:qwen-int8"]
        request = entry["request"]
        self.assertTrue(request["prompt"].startswith("Game art, one clear subject"))
        self.assertIn(cases_mod.STILL_PROMPT, request["prompt"])
        self.assertEqual(request["negative"], cases_mod.STILL_NEGATIVE)

    def test_request_record_keeps_a_sent_empty_prompt_distinct(self):
        """None and "" are different facts (issue #629): a run whose
        workflow took no prompt records None; a run that sent an empty
        prompt records the empty string it sent. Neither falls back to
        the composed text."""
        from types import SimpleNamespace

        def plan(sent):
            return SimpleNamespace(
                used={}, sent=sent,
                composed={"prompt": "composed words", "negative": "composed avoid"},
                workflow={"id": "fake", "models": {"files": []}})

        req = runner_mod._request_from_plan(None, plan({}))
        self.assertIsNone(req["prompt"])
        self.assertIsNone(req["negative"])
        req = runner_mod._request_from_plan(None, plan({"prompt": "", "negative": ""}))
        self.assertEqual(req["prompt"], "")
        self.assertEqual(req["negative"], "")

    def test_a_no_prompt_runs_review_prompt_says_no_prompt_was_sent(self):
        """End to end for #629: a real recorded denoise entry reaches
        the VL review assembly, which must present its NO_PROMPT text —
        never the composed words no model saw, under a template line
        claiming they were sent."""
        self._run("workflow:scunet-denoise")
        case = self.cases["workflow:scunet-denoise"]
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        text = review_mod.assemble_prompt(case, entry, [], result_count=1)
        self.assertIn(review_mod.NO_PROMPT, text)
        self.assertNotIn("This object, centered, three-quarter view", text)
        self.assertNotIn("One object, centered, plain background", text)

    def test_failing_case_keeps_what_it_was_given(self):
        # The fake's output does not follow the guide, so the guide judge
        # fails the run — and the failing run's guide is kept with it.
        outcome = self._run("workflow:guide-redraw")
        self.assertEqual(outcome["results"][0]["verdict"], "fail", outcome["results"][0])
        entry = ledger_mod.load(self.ledger_file)["cases"]["workflow:guide-redraw"]
        self.assertEqual([(r["role"], r["name"]) for r in entry["fail_inputs"]],
                         [("The guide it had to follow", "guide.png")])
        self.assertIsNotNone(artifacts_mod.locate(entry["fail_inputs"][0], self.ledger_file))

    def test_wang_case_records_what_its_setups_made(self):
        self._run("action:wang")
        entry = ledger_mod.load(self.ledger_file)["cases"]["action:wang"]
        self.assertTrue(entry["inputs"], entry)
        self.assertTrue(all(r["role"] == "Made by a setup job, then fed to this action"
                            for r in entry["inputs"]))
        for ref in entry["inputs"]:
            self.assertIsNotNone(artifacts_mod.locate(ref, self.ledger_file))
    def test_picture_operation_cases_pass(self):
        """The picture-operation cases end to end against the fake: the
        handlers are programmatic, so each runs for real in process and
        is judged on its own effect — the seeded fixture in, the known
        property out."""
        ids = ("action:pixel", "action:frame", "action:majority-vote", "action:palette-snap",
               "action:unfake", "action:lone-cleanup", "action:outline", "action:shade-steps",
               "action:normal-map", "action:correct", "action:proportion")
        outcome = runner_mod.run_cases([self.cases[i] for i in ids], client=self.fake,
                                       ledger_file=self.ledger_file, wait_s=0,
                                       progress=lambda s: None, scratch_base=self.base / "run")
        for row in outcome["results"]:
            self.assertEqual(row["verdict"], "pass", row)

    def test_variant_action_case_recolours_the_card(self):
        """The variant case end to end: steered to the SD repaint
        workflow, the colour change is made exactly — the fake is never
        queued a graph — the card judge passes it with the change
        named, and the recorded request carries the run's own note
        that no model ran."""
        outcome = self._run("action:variant")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertEqual(self.fake.queued, [])
        entry = ledger_mod.load(self.ledger_file)["cases"]["action:variant"]
        self.assertEqual(entry["request"]["workflow"], "sdxl-edit")
        self.assertIn("without a model run", entry["request"]["note"])

    def test_skipped_case_is_reported_not_recorded(self):
        # No workflow case is skip-declared any more, so the test declares one
        # on the spot: a skipped case is reported as skipped and the ledger
        # gains no entry for it.
        self.cases["workflow:qwen-bf16"].skip = "declared untested, for this test"
        outcome = self._run("workflow:qwen-bf16")
        self.assertEqual(outcome["results"][0]["verdict"], "skipped")
        self.assertFalse(self.ledger_file.is_file())

    def test_run_keeps_outputs_and_the_entry_references_them(self):
        """The scratch game is rebuilt by the next sweep, so the run copies
        what it judged into the kept store beside the ledger, and the entry
        points at the copies."""
        outcome = self._run("workflow:qwen-int8")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        refs = row["artifacts"]
        self.assertEqual(len(refs), 1, refs)
        self.assertEqual(refs[0]["kind"], "image")
        kept = self.base / refs[0]["path"]
        self.assertTrue(kept.is_file(), refs)
        self.assertEqual(artifacts_mod.locate(refs[0], self.ledger_file), kept)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["artifacts"], refs)

    def test_workflow_case_records_what_was_asked(self):
        """The entry carries the request that was sent — the composed prompt
        from the run's own Plan — and it is the prompt inside the graph the
        fake server was actually given, not a recipe read back afterwards."""
        outcome = self._run("workflow:qwen-int8")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        doc = ledger_mod.load(self.ledger_file)
        req = doc["cases"]["workflow:qwen-int8"]["request"]
        self.assertTrue(req["prompt"])
        sent = json.dumps(self.fake.queued)
        self.assertIn(req["prompt"], sent)
        if req["negative"]:
            self.assertIn(req["negative"], sent)
        self.assertEqual(req["seed"], cases_mod.SEED)
        self.assertEqual(req["workflow"], "qwen-int8")
        self.assertTrue(req["models"])
        self.assertIsNone(doc["cases"]["workflow:qwen-int8"]["fail_request"])

    def test_tile_action_records_what_was_asked(self):
        """An action case records the handler-composed prompt from the job
        result's used entries — again, the text inside the submitted graph.
        The ask names the material being made: the tile action composes
        its prompt with the tiles table's name for the piece in it."""
        outcome = self._run("action:tile")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        doc = ledger_mod.load(self.ledger_file)
        req = doc["cases"]["action:tile"]["request"]
        self.assertEqual(req["action"], "tile")
        self.assertTrue(req["prompt"])
        self.assertIn(req["prompt"], json.dumps(self.fake.queued))
        self.assertEqual(req["workflow"], "tile-seamless")
        self.assertIn("smoke grass", req["prompt"])

    def test_generate_action_records_the_composed_prompt(self):
        """The generate handler composes the prompt from the recipe, the
        style lock and the subject's fields: the record is that composed
        text — the words inside the submitted graph — not the recipe."""
        outcome = self._run("action:generate")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        doc = ledger_mod.load(self.ledger_file)
        req = doc["cases"]["action:generate"]["request"]
        self.assertEqual(req["action"], "generate")
        self.assertIn(req["prompt"], json.dumps(self.fake.queued))
        # The case declaration names the canonical object in the subject's
        # Look, and that — not the step fill's "Look sample" — is composed in.
        self.assertIn("red glass potion bottle", req["prompt"])
        self.assertNotIn("Look sample", req["prompt"])

    def test_wang_action_records_its_setup_requests(self):
        """A case with setup jobs records those requests too: the body's
        input picture and the Wang materials are part of what was asked."""
        outcome = self._run("action:wang")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        doc = ledger_mod.load(self.ledger_file)
        req = doc["cases"]["action:wang"]["request"]
        self.assertEqual(req["action"], "wang")
        self.assertTrue(req["prompt"])
        self.assertEqual(len(req["setups"]), 2)
        self.assertTrue(all(s["prompt"] for s in req["setups"]))
        # The two setup tiles are made from different asks: each names its
        # own material, so grass and stone cannot come out the same tile.
        self.assertIn("smoke grass", req["setups"][0]["prompt"])
        self.assertIn("smoke stone", req["setups"][1]["prompt"])

    def test_sound_action_case_runs_unjudged(self):
        """The sound action's own case: the handler runs the audio workflow
        through the studio the way a person drives it and registers the
        file that comes back. The audio judge proves the wiring and that
        the file is a real, content-bearing sound (issue #923: it
        decodes, runs the asked length, sounds, and is no test tone) —
        the verdict is unjudged by design, never dressed up as a pass —
        and the recorded request is the sheet's description, the words
        inside the submitted graph."""
        outcome = self._run("action:sound")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "unjudged", row)
        self.assertGreater(row["measurements"].get("bytes", 0), 512)
        refs = row["artifacts"]
        self.assertEqual([r["kind"] for r in refs], ["sound"], refs)
        doc = ledger_mod.load(self.ledger_file)
        entry = doc["cases"]["action:sound"]
        self.assertEqual(entry["verdict"], "unjudged")
        self.assertIsNone(entry["fail_request"])
        req = entry["request"]
        self.assertEqual(req["action"], "sound")
        self.assertEqual(req["args"].get("cue"), "door")
        self.assertIn("wooden door creak", req["prompt"])
        self.assertIn(req["prompt"], json.dumps(self.fake.queued))
        self.assertEqual(req["workflow"], "stable-audio-3")
        # #610: the recorded request carries the cue's length — the sound
        # action's declared default (2 seconds, the workflow case's length),
        # not the graph's saved default that stretched this cue to ~8 s.
        self.assertEqual(req["settings"].get("seconds"), 2.0)

    def test_preview_action_case_passes(self):
        """The preview action's own case: the walk to the export step makes
        the item's pictures and approves them, the preview pairs the newer
        against the one before it, and the judge reads the sheet as exactly
        that pair's montage."""
        outcome = self._run("action:preview")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertIn("cell", row["measurements"])
        self.assertEqual([r["kind"] for r in row["artifacts"]], ["image"], row["artifacts"])
        doc = ledger_mod.load(self.ledger_file)
        entry = doc["cases"]["action:preview"]
        self.assertEqual(entry["verdict"], "pass")
        self.assertEqual(entry["request"]["action"], "preview")

    def test_flatanim_action_case_passes(self):
        """The flatanim handler's own case: its strip ask is exercised end
        to end (key picture approved by the setup, strip drawn, sliced,
        sheet judged as the packed sheet it is — against the strip spec
        the handler recorded, with the anim judge over its frames)."""
        outcome = self._run("action:flatanim")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        # The setup's key picture is a no-size generate, so it is made at
        # Klein's native pool (#616) and the handler scales it to its own
        # 512 cap — the cell is 512, not the saved latent's old 256.
        self.assertEqual(row["measurements"]["sheet_cell"], [512, 512])
        self.assertEqual(row["measurements"]["frames"], 4)
        req = row["request"]
        self.assertEqual(req["action"], "flatanim")
        # The recorded ask is the handler's strip composition: the
        # subject's words first, then the strip shape Batch 6 settled.
        self.assertIn("glowing blue sparks", req["prompt"])
        self.assertIn("one horizontal strip of 4 animation frames", req["prompt"])

    def test_smooth_case_gets_past_the_views_refusal(self):
        """The starter body recipe carries a `views:` block, so the smooth
        case no longer dies on "this recipe has no views" — it runs into
        the handler. The measure gates it used to die on next are read
        correctly now (the gates take the form's picked names and bands),
        and the case declares sane ranges of its own rather than the
        sample fill's exactly-1 pin, so the recorded problem must be
        neither refusal: what remains is downstream of both — the
        handler's own checks."""
        outcome = self._run("action:smooth")
        row = outcome["results"][0]
        text = " ".join(row.get("problems") or [])
        self.assertNotIn("no views", text, row)
        self.assertNotIn("measures[0] needs an id", text, row)

    def test_i2v_case_walks_past_the_measure_gates(self):
        """The i2v case's walk crosses the body step the way a person does
        (the runner builds and approves the mesh a mesh-needing step
        finishes on), so it reaches the body build rather than dying on
        the walk — and the build reads the scratch subject's measures
        instead of refusing them: the recorded problem is neither
        "approve the 3D model first" nor the gates' old refusal. (In this
        fake the build still keeps no mesh — the fake mesh is a flat
        strip whose side view has nothing to measure, so the walk's
        build is refused there. The sample-filled bands it is judged
        against are real ranges now, not the exactly-1 pin they were.)"""
        outcome = self._run("action:i2v")
        row = outcome["results"][0]
        text = " ".join(row.get("problems") or [])
        self.assertNotIn("Approve the 3D model first", text, row)
        self.assertNotIn("measures[0] needs an id", text, row)

    def test_the_failing_runs_request_is_kept_until_a_pass(self):
        """fail_request follows the failing outputs' rule: a fail sets it,
        a run that judges nothing leaves it, a pass clears it."""
        from unittest import mock

        case = self.cases["workflow:qwen-int8"]

        def fake_run(verdict, prompt):
            return ({"verdict": verdict, "measurements": {}, "problems": [], "notProven": [],
                     "request": {"prompt": prompt, "negative": None, "seed": 1, "size": None,
                                 "workflow": "qwen-int8", "models": [], "settings": {}}}, [])

        with mock.patch.object(runner_mod, "_run_workflow_case",
                               side_effect=lambda *a, **kw: fake_run("fail", "first ask")):
            runner_mod.run_cases([case], client=self.fake, ledger_file=self.ledger_file,
                                 wait_s=0, progress=lambda s: None, scratch_base=self.base / "run")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["fail_request"]["prompt"], "first ask")
        with mock.patch.object(runner_mod, "_run_workflow_case",
                               side_effect=lambda *a, **kw: fake_run("unjudged", "second ask")):
            runner_mod.run_cases([case], client=self.fake, ledger_file=self.ledger_file,
                                 wait_s=0, progress=lambda s: None, scratch_base=self.base / "run")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["request"]["prompt"], "second ask")
        self.assertEqual(entry["fail_request"]["prompt"], "first ask")
        with mock.patch.object(runner_mod, "_run_workflow_case",
                               side_effect=lambda *a, **kw: fake_run("pass", "third ask")):
            runner_mod.run_cases([case], client=self.fake, ledger_file=self.ledger_file,
                                 wait_s=0, progress=lambda s: None, scratch_base=self.base / "run")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertIsNone(entry["fail_request"])

    def test_a_prompt_redo_records_the_prompt_and_clears_the_state(self):
        """The redo loop closes: an entry recorded without a request reads
        no-prompt and is selected; after the case runs again (recording its
        request this time) the state is a plain pass."""
        case = self.cases["workflow:qwen-int8"]
        ledger_mod.record(case.id, {"at": "2026-12-07T00:00:00-06:00", "verdict": "pass",
                                    "fingerprint": case.fingerprint, "seconds": 1.0,
                                    "vram_mib": None, "measurements": {}, "problems": [],
                                    "notProven": []}, self.ledger_file)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(coverage_mod.case_state(case, doc), "no-prompt")
        self.assertIn(case, select([case], doc))
        outcome = self._run("workflow:qwen-int8")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(doc["cases"][case.id]["request"]["prompt"])
        self.assertEqual(coverage_mod.case_state(case, doc), "pass")

    def test_tile_action_keeps_its_tile(self):
        outcome = self._run("action:tile")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertTrue(row["artifacts"], row)
        self.assertTrue((self.base / row["artifacts"][0]["path"]).is_file())

    def test_back_to_back_calls_rebuild_the_scratch_game(self):
        """The watch calls run_cases once per case, and every call rebuilds
        the scratch game — the second call must survive the first call's
        studio having held the scratch store open (on Windows an open
        SQLite file cannot be deleted; run_cases closes the store)."""
        first = self._run("action:tile")
        self.assertEqual(first["results"][0]["verdict"], "pass", first)
        second = self._run("action:tile")
        self.assertEqual(second["results"][0]["verdict"], "pass", second)

    def test_scratch_game_held_by_another_process_is_plain_words(self):
        """Issue #619: a second DepthDriver process (the resident watcher
        mid-pass) holds the scratch game's store, so the delete cannot
        happen — the setup must say so in plain words (SmokeError) instead
        of dying with a raw PermissionError traceback. The lock itself
        cannot be reproduced portably (an open file blocks deletion only
        on Windows), so the delete is made to fail the way it fails there."""
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            dest = base / "game"
            (dest / "depthdriver").mkdir(parents=True)
            locked = dest / "depthdriver" / "subjects.sqlite"
            locked.write_bytes(b"held")
            failure = PermissionError(32, "The process cannot access the file "
                                          "because it is being used by another process",
                                      str(locked))
            with mock.patch.object(runner_mod, "_DELETE_ATTEMPTS", 2), \
                    mock.patch.object(runner_mod, "_DELETE_WAIT_S", 0), \
                    mock.patch.object(runner_mod.shutil, "rmtree", side_effect=failure):
                with self.assertRaises(runner_mod.SmokeError) as caught:
                    runner_mod.scratch_game(base)
            words = str(caught.exception)
            self.assertIn("in use", words)
            self.assertIn(str(locked), words)
            self.assertIn("another DepthDriver process", words)

    def test_scratch_game_names_the_resident_watcher(self):
        """When the holder is the resident watcher — the #619 case — the
        plain words name it, from the watch's own lock record: its pid and
        the case it is working on."""
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            base = home / "smoke-run"
            dest = base / "game"
            dest.mkdir(parents=True)
            locked = dest / "depthdriver" / "subjects.sqlite"
            failure = PermissionError(32, "The process cannot access the file "
                                          "because it is being used by another process",
                                      str(locked))
            live = {"pid": 4242, "started": "2026-12-09T01:00:00-06:00",
                    "activity": {"kind": "running", "case": "workflow:sdxl"}}
            with mock.patch.object(ledger_mod, "ledger_path",
                                   return_value=home / "smoke-ledger.json"), \
                    mock.patch.object(watch_mod, "status", return_value=live), \
                    mock.patch.object(runner_mod, "_DELETE_ATTEMPTS", 1), \
                    mock.patch.object(runner_mod.shutil, "rmtree", side_effect=failure):
                with self.assertRaises(runner_mod.SmokeError) as caught:
                    runner_mod.scratch_game(base)
            words = str(caught.exception)
            self.assertIn("the smoke watcher is running (pid 4242", words)
            self.assertIn("running workflow:sdxl now", words)

    def test_scratch_game_survives_a_holder_on_its_way_out(self):
        """A holder that lets go while the delete retries — a store mid-
        close — costs a retry, not the run: the scratch game still builds."""
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            dest = base / "game"
            dest.mkdir(parents=True)
            (dest / "stale.txt").write_text("the old scratch game", encoding="utf-8")
            real_rmtree = runner_mod.shutil.rmtree
            attempts = []

            def flaky(path, *args, **kwargs):
                attempts.append(path)
                if len(attempts) == 1:
                    raise PermissionError(32, "The process cannot access the file "
                                              "because it is being used by another process",
                                          str(dest / "depthdriver" / "subjects.sqlite"))
                return real_rmtree(path, *args, **kwargs)

            with mock.patch.object(runner_mod, "_DELETE_WAIT_S", 0), \
                    mock.patch.object(runner_mod.shutil, "rmtree", side_effect=flaky):
                game = runner_mod.scratch_game(base)
            self.assertEqual(len(attempts), 2)
            self.assertTrue((dest / "depthdriver.toml").is_file())
            self.assertFalse((dest / "stale.txt").exists())
            self.assertFalse(game.problems)

    # ---- the #391 wave's runs -------------------------------------------------

    def test_ingest_case_passes(self):
        """Ingest is programmatic: the card goes in as the outside sheet
        and comes back sliced and packed, judged as the card it was."""
        outcome = self._run("action:ingest")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_overlay_case_passes(self):
        """Overlay's plain path runs for real in process: the setup's
        approved picture is fitted and placed for the four facings."""
        outcome = self._run("action:overlay")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_mesh_case_passes(self):
        """The mesh checker on the strip fixture — the mesh built to
        pass the mesh checks — with no measures listed on its step."""
        outcome = self._run("action:mesh")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertEqual(row["measurements"]["pieces"], 1)

    def test_rig_case_passes_on_its_report(self):
        """The probe runs for real and reports; whatever it reports
        about this machine, a completed report is the case passing.
        The case's subject has no kept body, so the build leg reports
        that state and the verdict records it."""
        outcome = self._run("action:rig")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertIn(row["measurements"]["status"], ("ready", "blocked"))
        self.assertEqual(row["measurements"]["build"], "no body")

    def test_rig_pipeline_case_walks_to_the_body_build(self):
        """The pipeline rig case sits on the character's animation step,
        and the walk there crosses the body step — which finishes on a
        built mesh. Against the fake that build is refused, the same
        known limit the animation family's walk records, so the case
        stops at the walk's build, downstream of its declaration, the
        step walk and every refusal on the way in. Its judged run is
        the live sweep's to make, where the walk's body is real and
        the rig builds from it."""
        outcome = self._run("action:rig@character/animation")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        text = " ".join(row.get("problems") or [])
        self.assertIn("the body job ended failed", text, row)
        self.assertNotIn("no step called", text, row)
        self.assertNotIn("is not an action on", text, row)

    def test_animation_family_walks_to_the_body_build(self):
        """Animate, keyframes and sheet sit on the character's animation
        step, and the walk there crosses the body step — which finishes
        on a built mesh. Against the fake that build is refused (the
        fake's meshes are fixtures the body gates cannot measure — the
        same known limit the i2v case's walk records), so all three
        cases stop at the walk's build, downstream of their
        declarations, the step walk and every refusal on the way in.
        Their judged runs are the live sweep's to make: the animation
        path itself was live-proven in Batch 6, and the studio tests
        prove the handlers with Blender faked."""
        for cid in ("action:animate", "action:keyframes", "action:sheet"):
            outcome = self._run(cid)
            row = outcome["results"][0]
            self.assertEqual(row["verdict"], "fail", row)
            text = " ".join(row.get("problems") or [])
            self.assertIn("the body job ended failed", text, row)
            self.assertNotIn("no step called", text, row)
            self.assertNotIn("is not an action on", text, row)

    def test_a_failed_jobs_reason_reaches_the_case_entry(self):
        """Issue #462's planted failure: the body build the animation
        walk crosses fails against the fake (its meshes cannot pass
        the body gates), and the case entry must carry the job's own
        reason — the words the build itself gave — not the bare
        'no reason given' the sweep recorded when the reason still
        died with the job record in the scratch game."""
        outcome = self._run("action:animate")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        text = " ".join(row.get("problems") or [])
        self.assertIn("the body job ended failed: ", text, row)
        self.assertNotIn("no reason given", text, row)
        reason = text.split("the body job ended failed: ", 1)[1].strip()
        self.assertTrue(reason, row)
        entry = ledger_mod.load(self.ledger_file)["cases"]["action:animate"]
        self.assertIn(reason, " ".join(entry.get("problems") or []), entry)

    def test_export_case_passes(self):
        """The walk finishes the item's earlier steps — the export's own
        gate — so the send runs and the written document is judged."""
        outcome = self._run("action:export")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        entry = ledger_mod.load(self.ledger_file)["cases"]["action:export"]
        self.assertTrue(entry["artifacts"], entry)

    def test_review_family_cases_pass_with_a_fake_asker(self):
        """Review, tune and reference run through the vision driver, so
        the fake here is the asker: it answers exactly the checks each
        ask names, all passing (the silhouette is drawn to pass the
        isolated checklist), and describes the reference in the
        describe reply's own shape. The cases then prove the studio
        jobs' wiring — the review is answered and written, the tune
        loop passes its picture on the first review, the description
        lands on the subject's record."""
        import re
        from unittest import mock

        from depthdriver.drivers import review as review_driver

        def fake_asker(game, *, client=None, workflow=None, timeout=480, key="checks",
                       cancelled=None):
            def ask(picture, text):
                if key == "":
                    return json.dumps({
                        "description": "A standing figure on a flat magenta field.",
                        "body": ["full body, facing the camera"], "traits": []})
                ids = re.findall(r"^- ([a-z_]+): Fail if:", text, re.M)
                return json.dumps({"verdict": "pass", "checks": [
                    {"id": i, "pass": True, "reason": "seen"} for i in ids]})
            return ask

        with mock.patch.object(review_driver, "comfy_asker", fake_asker):
            outcome = runner_mod.run_cases(
                [self.cases[i] for i in ("action:review", "action:tune", "action:reference")],
                client=self.fake, ledger_file=self.ledger_file, wait_s=0,
                progress=lambda s: None, scratch_base=self.base / "run")
        for row in outcome["results"]:
            self.assertEqual(row["verdict"], "pass", row)
        tune = ledger_mod.load(self.ledger_file)["cases"]["action:tune"]
        self.assertEqual(tune["measurements"]["turns"], 0)

    def test_building_views_territory_case_passes(self):
        """The judged run makes the hall from the setup's approved
        outside picture — the linked set the views step exists for."""
        outcome = self._run("action:generate@building/views")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_panels_territory_case_passes(self):
        """The story-scene's first case: the setup makes the plain
        panel, the judged run makes the slot panel's behind layer."""
        outcome = self._run("action:generate@story-scene/panels")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_body_territory_cases_reach_their_builds(self):
        """The four body territories run their own types' steps: against
        the fake each stops downstream of its wiring — the build's own
        refusal on the fake mesh, like the character body case — never
        on a missing step, an unoffered action or the gates' reading."""
        for cid in ("action:body@npc/body", "action:body@enemy/model",
                    "action:body@sub-boss/model", "action:body@boss/model"):
            outcome = self._run(cid)
            row = outcome["results"][0]
            text = " ".join(row.get("problems") or [])
            self.assertNotIn("no step called", text, row)
            self.assertNotIn("is not an action on", text, row)
            self.assertNotIn("measures[0] needs an id", text, row)
            self.assertNotIn("Approve a front picture first", text, row)

    def test_smooth_territory_cases_get_past_the_views_refusal(self):
        """Every body type's recipe carries the views block smooth
        reads (PR #343), so the territory cases run into their
        handlers the way the character case does."""
        for cid in ("action:smooth@npc/body", "action:smooth@enemy/model",
                    "action:smooth@sub-boss/model", "action:smooth@boss/model"):
            outcome = self._run(cid)
            row = outcome["results"][0]
            text = " ".join(row.get("problems") or [])
            self.assertNotIn("no views", text, row)
            self.assertNotIn("measures[0] needs an id", text, row)
            self.assertNotIn("no step called", text, row)

    def test_edit_case_chains_its_body_build(self):
        """Edit's case builds the mesh it refines (issue #388): the
        declaration feeds no fixture — its setup generates the front
        picture, approves it as the front view, builds the body and
        approves the kept mesh, and the judged run names neither
        picture nor mesh, so the handler refines the build's mesh
        through its own picks. Against the fake the build is what
        stops the case: the fake mesh fails the declared gates, so
        the body job ends failed on its own judging — the body case's
        own stop, downstream of the generation, the approval and the
        build dispatch, never a refusal on the way in. The live run
        refines the real build the same chain produces."""
        case = self.cases["action:edit"]
        self.assertEqual(case.run["inputs"], {}, case.run)
        self.assertEqual([(s["run"], s.get("approve")) for s in case.run["setup"]],
                         [("generate", "front"), ("body", True)], case.run)
        outcome = self._run("action:edit")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        text = " ".join(row.get("problems") or [])
        self.assertIn("the body job ended failed", text, row)
        self.assertNotIn("Approve a front picture first", text, row)
        self.assertNotIn("no 3D model to change yet", text, row)
        self.assertNotIn("no whole-body picture", text, row)
        self.assertNotIn("no step called", text, row)
        self.assertNotIn("is not an action on", text, row)

    def test_guide_redraw_case_reaches_its_handler(self):
        """Against the fake the kept drawing does not hold the guide
        (the fake draws a periodic pattern), so — like its workflow
        case — the action case fails on the guide judge, downstream
        of the wiring: the recorded problem is the guide reading, not
        a refusal on the way in."""
        outcome = self._run("action:guide-redraw")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "fail", row)
        text = " ".join(row.get("problems") or [])
        self.assertNotIn("pick the guide render", text, row)

class ArtifactTests(TempDirCase):
    """The kept store's retention rule: latest is replaced by every run that
    made something; a failing run's outputs are kept until a pass supersedes
    them; a run that made nothing replaces nothing."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)
        self.ledger_file = self.dir / "smoke.json"
        self.src = self.dir / "src"
        self.src.mkdir()

    def _made(self, name: str, text: str = "x") -> Path:
        p = self.src / name
        p.write_text(text, encoding="utf-8")
        return p

    def _keep(self, verdict: str, files, prev=None, at: str = "2026-12-07T05:00:00-06:00"):
        return artifacts_mod.keep("workflow:demo", files, verdict, prev,
                                  at=at, ledger_file=self.ledger_file)

    def _slot(self, slot: str) -> list[str]:
        d = self.dir / "smoke-artifacts" / "workflow--demo" / slot
        return sorted(p.name for p in d.iterdir()) if d.is_dir() else []

    def test_refs_are_relative_and_typed(self):
        fields = self._keep("pass", [self._made("a.png"), self._made("b.glb"), self._made("c.txt")])
        by_name = {r["name"]: r for r in fields["artifacts"]}
        self.assertEqual(by_name["a.png"]["kind"], "image")
        self.assertEqual(by_name["b.glb"]["kind"], "mesh")
        self.assertEqual(by_name["c.txt"]["kind"], "text")
        self.assertEqual(by_name["a.png"]["path"], "smoke-artifacts/workflow--demo/latest/a.png")
        self.assertEqual(by_name["a.png"]["slot"], "latest")
        self.assertTrue(artifacts_mod.file_url(by_name["a.png"]).startswith("/api/studio/smoke-file?"))
        self.assertEqual(fields["fail_artifacts"], [])
        self.assertIsNone(fields["fail_at"])

    def test_latest_is_replaced_not_accumulated(self):
        self._keep("pass", [self._made("one.png")])
        self._keep("pass", [self._made("two.png")])
        self.assertEqual(self._slot("latest"), ["two.png"])

    def test_failing_run_is_kept_until_a_pass_supersedes_it(self):
        failed = self._keep("fail", [self._made("bad.png")], at="2026-12-07T05:00:00-06:00")
        self.assertEqual([r["name"] for r in failed["fail_artifacts"]], ["bad.png"])
        self.assertEqual(failed["fail_at"], "2026-12-07T05:00:00-06:00")
        self.assertEqual(self._slot("failing"), ["bad.png"])
        # An unjudged run does not supersede the failure: it is carried.
        unjudged = self._keep("unjudged", [self._made("sound.wav")], prev=failed,
                              at="2026-12-07T06:00:00-06:00")
        self.assertEqual(unjudged["fail_artifacts"], failed["fail_artifacts"])
        self.assertEqual(self._slot("failing"), ["bad.png"])
        # A newer failure replaces the kept one.
        failed2 = self._keep("fail", [self._made("worse.png")], prev=unjudged,
                             at="2026-12-07T07:00:00-06:00")
        self.assertEqual([r["name"] for r in failed2["fail_artifacts"]], ["worse.png"])
        self.assertEqual(self._slot("failing"), ["worse.png"])
        # A pass supersedes: the kept failure goes away.
        passed = self._keep("pass", [self._made("good.png")], prev=failed2,
                            at="2026-12-07T08:00:00-06:00")
        self.assertEqual(passed["fail_artifacts"], [])
        self.assertIsNone(passed["fail_at"])
        self.assertEqual(self._slot("failing"), [])

    def test_a_run_that_made_nothing_replaces_nothing(self):
        failed = self._keep("fail", [self._made("bad.png")])
        crashed = self._keep("fail", [], prev=failed, at="2026-12-07T09:00:00-06:00")
        self.assertEqual(crashed["artifacts"], [])
        self.assertEqual(crashed["fail_artifacts"], failed["fail_artifacts"])
        self.assertEqual(self._slot("latest"), ["bad.png"])
        self.assertEqual(self._slot("failing"), ["bad.png"])

    def test_missing_kept_file_degrades_to_none(self):
        fields = self._keep("pass", [self._made("a.png")])
        ref = fields["artifacts"][0]
        self.assertIsNotNone(artifacts_mod.locate(ref, self.ledger_file))
        (self.dir / ref["path"]).unlink()
        self.assertIsNone(artifacts_mod.locate(ref, self.ledger_file))

    def test_resolve_serves_only_kept_files(self):
        self._keep("pass", [self._made("a.png")])
        got = artifacts_mod.resolve("workflow--demo", "latest", "a.png", self.ledger_file)
        self.assertEqual(got.name, "a.png")
        for key, slot, name in (("workflow--demo", "sideways", "a.png"),
                                ("workflow--demo", "latest", "../smoke.json"),
                                ("workflow--demo", "latest", "missing.png"),
                                ("..--..", "latest", "a.png")):
            with self.assertRaises(ValueError, msg=(key, slot, name)):
                artifacts_mod.resolve(key, slot, name, self.ledger_file)

    def test_resolve_refuses_a_key_that_steps_out_of_the_store(self):
        # A file sitting in a slot-named folder OUTSIDE the kept store is
        # not the store's to serve, however the key that reaches it is
        # spelled — relative steps, a separator, or an absolute path (a
        # Path division honours an absolute right side by discarding the
        # store root). The key arrives as a query parameter, so this is
        # the caller's spelling to refuse, not a missing file to report.
        outside = self.dir / "outside" / "latest"
        outside.mkdir(parents=True)
        (outside / "a.png").write_bytes(b"not kept")
        for key in ("../outside", "..", ".", "a/b", str(self.dir / "outside")):
            with self.assertRaises(ValueError, msg=key):
                artifacts_mod.resolve(key, "latest", "a.png", self.ledger_file)

    def test_preview_cache_path_refuses_parts_that_step_out(self):
        # The preview path is written to: its parts get the same refusal
        # as the read path's, so a bad key cannot put a built preview
        # outside the store either.
        for key, slot, name in (("../outside", "latest", "a.png"),
                                ("workflow--demo", "sideways", "a.png"),
                                ("workflow--demo", "latest", "../a.png")):
            with self.assertRaises(ValueError, msg=(key, slot, name)):
                artifacts_mod.preview_cache_path(key, slot, name, "fp123", self.ledger_file)
        good = artifacts_mod.preview_cache_path("workflow--demo", "latest", "a.png",
                                                "fp123", self.ledger_file)
        self.assertEqual(good.name, "a.fp123.glb")
        self.assertIn(artifacts_mod.root(self.ledger_file), good.parents)

    def _keep_inputs(self, verdict, labelled, prev=None):
        return artifacts_mod.keep_inputs("workflow:demo", labelled, verdict, prev,
                                         ledger_file=self.ledger_file)

    def test_input_refs_carry_their_role_and_resolve(self):
        fields = self._keep_inputs("pass", [("The test card", self._made("card.png")),
                                            ("The mask", self._made("mask.png"))])
        by_name = {r["name"]: r for r in fields["inputs"]}
        self.assertEqual(by_name["card.png"]["role"], "The test card")
        self.assertEqual(by_name["card.png"]["kind"], "image")
        self.assertEqual(by_name["card.png"]["slot"], "inputs")
        self.assertEqual(by_name["card.png"]["path"],
                         "smoke-artifacts/workflow--demo/inputs/card.png")
        self.assertTrue(artifacts_mod.file_url(by_name["mask.png"]).startswith("/api/studio/smoke-file?"))
        got = artifacts_mod.resolve("workflow--demo", "inputs", "card.png", self.ledger_file)
        self.assertEqual(got.name, "card.png")
        self.assertEqual(fields["fail_inputs"], [])

    def test_inputs_follow_the_output_retention_rule(self):
        card = [("The test card", self._made("card.png"))]
        failed = self._keep_inputs("fail", card)
        self.assertEqual([r["name"] for r in failed["fail_inputs"]], ["card.png"])
        self.assertEqual(self._slot("failing-inputs"), ["card.png"])
        # An unjudged run replaces the latest inputs but leaves the kept
        # failing ones in place.
        unjudged = self._keep_inputs("unjudged", [("The guide it had to follow",
                                                   self._made("guide.png"))], prev=failed)
        self.assertEqual([r["name"] for r in unjudged["inputs"]], ["guide.png"])
        self.assertEqual(unjudged["fail_inputs"], failed["fail_inputs"])
        self.assertEqual(self._slot("inputs"), ["guide.png"])
        self.assertEqual(self._slot("failing-inputs"), ["card.png"])
        # A pass supersedes: the kept failing inputs go away.
        passed = self._keep_inputs("pass", card, prev=unjudged)
        self.assertEqual(passed["fail_inputs"], [])
        self.assertEqual(self._slot("failing-inputs"), [])

    def test_interrupted_run_carries_inputs_and_fed_nothing_records_empty(self):
        first = self._keep_inputs("pass", [("The test card", self._made("card.png"))])
        carried = self._keep_inputs("interrupted", None, prev=first)
        self.assertEqual(carried["inputs"], first["inputs"])
        self.assertEqual(carried["fail_inputs"], first["fail_inputs"])
        self.assertEqual(self._slot("inputs"), ["card.png"])
        # A run that was fed nothing records an empty list — a recorded
        # fact, not a missing record — and the old copies go.
        empty = self._keep_inputs("pass", [], prev=carried)
        self.assertEqual(empty["inputs"], [])
        self.assertEqual(self._slot("inputs"), [])

    def test_a_fail_fed_nothing_keeps_the_previous_failing_inputs(self):
        card = [("The test card", self._made("card.png"))]
        failed = self._keep_inputs("fail", card)
        again = self._keep_inputs("fail", [], prev=failed)
        self.assertEqual(again["fail_inputs"], failed["fail_inputs"])
        self.assertEqual(self._slot("failing-inputs"), ["card.png"])
        # The latest-inputs rule is separate: fed nothing records an empty list.
        self.assertEqual(again["inputs"], [])
        self.assertEqual(self._slot("inputs"), [])


class WatchFakeComfy(FakeComfy):
    """FakeComfy plus the queue and history a watcher reads, and a wait in
    the real client's shape: it polls `cancelled`, and a True answer
    interrupts the running prompt — always the watch's own, never the
    foreign one — and raises ComfyCancelled. Foreign work the test parks
    in the pending queue 'runs' (moves to history) whenever none of the
    watch's prompts is running, the way the real queue drains behind us."""

    def __init__(self, mesh_path: Path):
        super().__init__(mesh_path)
        self.running_own: str | None = None
        self.foreign_pending: list[str] = []
        self.history: set[str] = set()
        self.interrupted: list[str] = []
        self.freed = 0
        self.first_queue_at: float | None = None
        self.clock = None  # the test's fake clock, for first_queue_at
        self.on_wait_poll = None  # callable(fake, prompt_id, poll_no): the scenario script

    def queue(self, graph):
        pid = super().queue(graph)
        self.running_own = pid
        if self.first_queue_at is None and self.clock is not None:
            self.first_queue_at = self.clock()
        return pid

    def queue_ids(self):
        if self.foreign_pending and self.running_own is None:
            self.history.update(self.foreign_pending)
            self.foreign_pending = []
        running = [self.running_own] if self.running_own else []
        return running, list(self.foreign_pending)

    def history_ids(self, limit=100):
        return set(self.history)

    def queue_depth(self):
        running, pending = self.queue_ids()
        return len(running) + len(pending)

    def wait(self, prompt_id, timeout=1200, poll=5, cancelled=None):
        n = 0
        while True:
            n += 1
            if self.on_wait_poll is not None:
                self.on_wait_poll(self, prompt_id, n)
            if cancelled is not None and cancelled():
                self.interrupted.append(self.running_own)
                self.running_own = None
                self.history.add(prompt_id)
                raise ComfyCancelled("Cancelled")
            if n >= 2:
                break
        self.history.add(prompt_id)
        self.running_own = None
        return {"prompt_id": prompt_id, "outputs": {}}

    def free(self):
        self.freed += 1


class FakeClock:
    """A clock the test advances by sleeping; scheduled events fire as
    their time passes, so a scenario can land foreign work mid-gate."""

    def __init__(self):
        self.now = 0.0
        self.events: list[tuple[float, object]] = []

    def __call__(self) -> float:
        return self.now

    def at(self, when: float, fn) -> None:
        self.events.append((when, fn))

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        due = [e for e in self.events if e[0] <= self.now]
        self.events = [e for e in self.events if e[0] > self.now]
        for _when, fn in due:
            fn()


class WatchTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)
        made = fixtures.build(self.base / "fx")
        self.fake = WatchFakeComfy(made["mesh"])
        self.clock = FakeClock()
        self.fake.clock = self.clock
        self.ledger_file = self.base / "smoke.json"
        self.lines: list[str] = []
        self.watcher = None

    def _progress(self, line: str) -> None:
        self.lines.append(line)

    def _make_watcher(self, **kw) -> watch_mod.Watcher:
        kw.setdefault("idle_seconds", 10)
        kw.setdefault("poll_seconds", 5)
        kw.setdefault("recheck_seconds", 10)
        kw.setdefault("remote_stamp", None)
        watcher = watch_mod.Watcher(self.fake, clock=self.clock, sleep=self.clock.sleep,
                                    progress=self._progress, ledger_file=self.ledger_file,
                                    scratch_base=self.base / "run", **kw)
        self.watcher = watcher
        return watcher

    def _only(self, watcher: watch_mod.Watcher, case_id: str) -> None:
        """Restrict the watch to one case by passing everything else."""
        real = watcher.owed_cases
        watcher.owed_cases = lambda: [c for c in real() if c.id == case_id]

    def test_foreign_job_mid_case_yields_and_ledgers_interrupted(self):
        watcher = self._make_watcher()
        self._only(watcher, "workflow:qwen-int8")
        injected = []

        def script(fake, prompt_id, n):
            if not injected:
                injected.append(prompt_id)
                fake.foreign_pending.append("foreign-1")  # someone else's work arrives

        self.fake.on_wait_poll = script
        seen = {}

        def progress(line):
            self._progress(line)
            if "yielded during" in line:
                doc = ledger_mod.load(self.ledger_file)
                seen["verdict"] = doc["cases"]["workflow:qwen-int8"]["verdict"]
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        # The case was interrupted, not failed — and it is owed again.
        self.assertEqual(seen.get("verdict"), "interrupted")
        doc = ledger_mod.load(self.ledger_file)
        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        self.assertEqual(coverage_mod.case_state(case, doc), "interrupted")
        self.assertIn(case, select(cases_mod.derive_cases(), doc))
        # Only the watch's own prompt was interrupted; the card was freed.
        self.assertEqual(self.fake.interrupted, [injected[0]])
        self.assertNotIn("foreign-1", self.fake.interrupted)
        self.assertGreaterEqual(self.fake.freed, 1)

    def test_idle_timer_resets_on_foreign_history(self):
        watcher = self._make_watcher(idle_seconds=30)
        self._only(watcher, "workflow:qwen-int8")
        # Foreign work comes and goes at t=18, inside the first window:
        # visible only as a new history entry. The case must not start
        # until a full 30 s of quiet has passed after it.
        self.clock.at(18, lambda: self.fake.history.add("foreign-quick"))

        def progress(line):
            self._progress(line)
            if line.startswith("PASS"):
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        self.assertIsNotNone(self.fake.first_queue_at)
        self.assertGreaterEqual(self.fake.first_queue_at, 48)

    def test_resume_picks_next_owed_in_schedule_order(self):
        watcher = self._make_watcher()
        wanted = {"workflow:klein-base-4b", "workflow:qwen-int8"}
        real = watcher.owed_cases
        watcher.owed_cases = lambda: [c for c in real() if c.id in wanted]
        injected = []

        def script(fake, prompt_id, n):
            if not injected:  # interrupt only the very first case
                injected.append(prompt_id)
                fake.foreign_pending.append("foreign-1")

        self.fake.on_wait_poll = script
        started = []

        def progress(line):
            self._progress(line)
            if line.startswith("smoke watch: running "):
                started.append(line.split(" — ")[0].removeprefix("smoke watch: running "))
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        # klein schedules before qwen (base-model order); the interrupted
        # klein is owed again and resumes in its scheduled place, then qwen.
        self.assertEqual(started, ["workflow:klein-base-4b", "workflow:klein-base-4b",
                                   "workflow:qwen-int8"])
        doc = ledger_mod.load(self.ledger_file)
        for cid in wanted:
            self.assertEqual(doc["cases"][cid]["verdict"], "pass", cid)

    def test_a_case_that_cannot_run_does_not_kill_the_watch(self):
        """A setup failure inside one case's run (the scratch game would
        not rebuild, a store would not open) is reported and the watch
        moves on — a background tool must not die on one bad case."""
        watcher = self._make_watcher()
        self._only(watcher, "workflow:qwen-int8")
        real_run = runner_mod.run_cases
        calls = []

        def flaky(selected, **kw):
            calls.append(selected[0].id)
            if len(calls) == 1:
                raise RuntimeError("the scratch game would not rebuild")
            return real_run(selected, **kw)

        def progress(line):
            self._progress(line)
            if line.startswith("PASS"):
                watcher.stop()

        watcher.progress = progress
        try:
            runner_mod.run_cases = flaky
            outcome = watcher.run()
        finally:
            runner_mod.run_cases = real_run
        self.assertEqual(calls, ["workflow:qwen-int8", "workflow:qwen-int8"])
        self.assertTrue(any("could not run" in line for line in self.lines), self.lines)
        self.assertEqual(outcome["ran"], 1)

    def test_a_failed_case_is_set_aside_not_retried_in_a_loop(self):
        """A recorded fail is owed by design, but the watch must not spin
        on it: after action:tile fails, the watch moves on to the next
        owed case and never comes back to tile this session. The universe
        is cut to two cases by narrowing the watch's own select, so the
        real owed_cases (with the set-aside) is what runs."""
        watcher = self._make_watcher()
        wanted = {"action:tile", "workflow:qwen-int8"}
        real_select = watch_mod.select

        def narrow(cases, doc, names=None):
            picked = real_select(cases, doc) if names is None else real_select(cases, doc, names=names)
            return [c for c in (picked or []) if c.id in wanted]

        real_run = runner_mod.run_cases
        calls = []

        def stub(selected, **kw):
            case = selected[0]
            calls.append(case.id)
            if case.id == "action:tile":
                ledger_mod.record(case.id, {
                    "at": ledger_mod.now_iso(), "verdict": "fail",
                    "fingerprint": case.fingerprint, "seconds": 0.5,
                    "vram_mib": None, "measurements": {},
                    "problems": ["stub failure"], "notProven": [],
                }, kw["ledger_file"])
                return {"results": [{"case": case.id, "verdict": "fail"}],
                        "changes": 0, "changes_unscheduled": 0}
            return real_run(selected, **kw)

        def progress(line):
            self._progress(line)
            if "tried this session and set aside" in line:
                watcher.stop()

        watcher.progress = progress
        try:
            watch_mod.select = narrow
            runner_mod.run_cases = stub
            watcher.run()
        finally:
            watch_mod.select = real_select
            runner_mod.run_cases = real_run
        self.assertEqual(calls, ["action:tile", "workflow:qwen-int8"])
        doc = ledger_mod.load(self.ledger_file)
        tile = next(c for c in cases_mod.derive_cases() if c.id == "action:tile")
        self.assertEqual(coverage_mod.case_state(tile, doc), "fail")

    def test_the_owed_phrase_names_its_parts(self):
        """Issue #811: the watch's owed figure is spent in the named
        parts of the accounting vocabulary — awaiting a run, failed
        verdicts, awaiting judgement — never one bare "owed" total
        summed over different questions (the incident: coverage read
        "0 stale" while the watch read "11 cases still owed")."""
        watcher = self._make_watcher()
        never = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        failed = next(c for c in cases_mod.derive_cases() if c.id == "workflow:klein-base-4b")
        reviewable = next(c for c in cases_mod.derive_cases() if c.id == "workflow:sd3")
        ledger_mod.record(failed.id, {
            "at": ledger_mod.now_iso(), "verdict": "fail",
            "fingerprint": failed.fingerprint, "seconds": 0.5,
            "vram_mib": None, "measurements": {},
            "problems": ["stub failure"], "notProven": [],
        }, self.ledger_file)
        self._record_reviewable(reviewable)
        self.assertEqual(watcher._owed_phrase([never, failed], [reviewable]),
                         "1 awaiting a run, 1 failed verdict, 1 awaiting judgement")
        self.assertEqual(watcher._owed_phrase([never], []), "1 awaiting a run")
        self.assertEqual(watcher._owed_phrase([], []), "")

    def test_the_gate_and_running_lines_name_the_owed_parts(self):
        """Issue #811, in the log itself: the idle-gate line and the
        running line carry the named parts, not a bare owed count."""
        watcher = self._make_watcher()
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if line.startswith("PASS"):
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        gate = [line for line in self.lines if "quiet — resuming" in line]
        self.assertTrue(gate, self.lines)
        self.assertTrue(all("(1 awaiting a run)" in line for line in gate), gate)
        running = [line for line in self.lines if line.startswith("smoke watch: running")]
        self.assertTrue(running, self.lines)
        self.assertTrue(all("(1 awaiting a run)" in line for line in running), running)
        self.assertFalse(any("cases owed" in line or "(1 owed)" in line
                             for line in self.lines), self.lines)

    def test_the_idle_line_names_a_review_that_could_not_run(self):
        """Issue #811: when the only work left is a review that could
        not run and was set aside for the session, the idle line says
        exactly that. It does not claim nothing is owed and every case
        is covered while a review stands unrun — the falsehood of the
        same family as the incident."""
        watcher = self._make_watcher(
            review_ask=lambda p, t: (_ for _ in ()).throw(RuntimeError("no review workflow")))
        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        self._record_reviewable(case)
        watcher.owed_cases = lambda: []  # generation is caught up; the review is the work

        def progress(line):
            self._progress(line)
            if "could not run this session and set aside" in line:
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        idle = [line for line in self.lines if "could not run this session" in line]
        self.assertEqual(len(idle), 1, self.lines)
        self.assertIn("nothing is awaiting a run or a review", idle[0])
        self.assertIn("1 review could not run", idle[0])
        self.assertFalse(any("nothing owed" in line for line in self.lines), self.lines)

    def _record_reviewable(self, case) -> None:
        """A kept, judged run on the ledger, in the runner's own shape —
        the entry a case carries when the watch owes it a review."""
        kept = self.base / "smoke-artifacts" / artifacts_mod.case_key(case.id) / "latest"
        kept.mkdir(parents=True, exist_ok=True)
        _checker(kept / "out.png", size=(128, 128))
        ledger_mod.record(case.id, {
            "at": "2026-12-07T10:00:00+00:00", "machine": "testbox", "by": None,
            "verdict": "pass", "fingerprint": case.fingerprint,
            "problems": [], "measurements": {}, "notProven": [],
            "profile": "profile-16gb", "vram_mib": None, "seconds": 1.0,
            "request": {"prompt": cases_mod.STILL_PROMPT, "negative": None,
                        "seed": cases_mod.SEED, "size": [512, 512],
                        "workflow": "fake", "settings": {}, "models": []},
            "artifacts": [{"name": "out.png", "kind": "image", "slot": "latest",
                           "path": f"smoke-artifacts/{artifacts_mod.case_key(case.id)}/latest/out.png"}],
            "fail_artifacts": [], "fail_at": None, "fail_request": None,
        }, self.ledger_file)

    def test_a_code_change_returns_a_blocked_review_but_not_a_failed_verdict(self):
        """Issue #812: a review that could not run is set aside under the
        code that blocked it. While the code stands, the return check
        clears nothing; when the checkout moves under the watch, the
        set-aside returns the case to the review queue, named in the
        log with its reason. A generation case's recorded fail — a
        verdict, not a blockage — earns no such return."""
        current = ["a" * 40]
        watcher = self._make_watcher(
            stamp=lambda: current[0],
            review_ask=lambda p, t: (_ for _ in ()).throw(RuntimeError("no review workflow")))
        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        self._record_reviewable(case)
        # the review cannot run: set aside, and out of the review queue
        self.assertFalse(watcher._run_one_review(case))
        self.assertIn(case.id, watcher.session_review_failed)
        self.assertNotIn(case.id, [c.id for c in watcher.review_owed_cases()])
        # the code has not changed: nothing returns
        watcher._return_review_set_asides()
        self.assertIn(case.id, watcher.session_review_failed)
        self.assertFalse(any("returned to the queue" in line for line in self.lines),
                         self.lines)
        # a generation verdict set-aside rides beside it
        tile = next(c for c in cases_mod.derive_cases() if c.id == "action:tile")
        watcher.session_failed.add(tile.id)
        # the code changes under the watch: the blocked review returns,
        # named; the verdict set-aside does not move
        current[0] = "b" * 40
        watcher._return_review_set_asides()
        self.assertNotIn(case.id, watcher.session_review_failed)
        self.assertIn(case.id, [c.id for c in watcher.review_owed_cases()])
        returned = [line for line in self.lines if "returned to the queue" in line]
        self.assertEqual(len(returned), 1, self.lines)
        self.assertIn(case.id, returned[0])
        self.assertIn("the review code changed under the watcher", returned[0])
        self.assertIn(tile.id, watcher.session_failed)

    def test_a_contract_move_returns_a_failed_to_judge_case_to_the_watch(self):
        """Issue #812, end to end: a case whose review failed to judge
        before the review contract existed is owed again under the
        current contract. The watch names the return in its log and
        reviews the case — no restart, no human — and the new review
        carries the current contract."""
        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        self._record_reviewable(case)
        doc = ledger_mod.load(self.ledger_file)
        entry = doc["cases"][case.id]
        entry["review"] = {"at": "2026-12-07T10:05:00+00:00",
                           "fingerprint": entry["fingerprint"],
                           "workflow": "qwen3-vl-int8", "model": "m.gguf",
                           "outcome": "unparseable", "answers": None,
                           "explanation": ""}
        ledger_mod.record(case.id, entry, self.ledger_file)
        watcher = self._make_watcher(review_ask=lambda p, t: "1. Yes\n2. Yes\n3. Yes")
        watcher.owed_cases = lambda: []  # generation is caught up; reviews are the work

        def progress(line):
            self._progress(line)
            if "VL PASS" in line:
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        returned = [line for line in self.lines if "returned to the queue" in line]
        self.assertEqual(len(returned), 1, self.lines)
        self.assertIn(case.id, returned[0])
        self.assertIn("failed-to-judge", returned[0])
        self.assertIn("the review code changed under the watcher", returned[0])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertEqual(entry["review"]["contract"], review_mod.CONTRACT_VERSION)

    def test_clean_stop_during_the_gate_runs_nothing(self):
        watcher = self._make_watcher(idle_seconds=30)
        self._only(watcher, "workflow:qwen-int8")
        self.clock.at(7, watcher.stop)
        watcher.run()
        self.assertIsNone(self.fake.first_queue_at)
        self.assertFalse(self.ledger_file.is_file())

    def test_activity_writes_only_on_transitions(self):
        """The activity record is a state, not a log: the same work
        continuing writes nothing more, and its `since` stays the moment
        the work began — a new case, or waiting, is a new record."""
        records: list[dict] = []
        watcher = self._make_watcher(activity=records.append)
        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:qwen-int8")
        watcher._set_activity("waiting")
        watcher._set_activity("waiting")
        watcher._set_activity("running", case)
        watcher._set_activity("running", case)
        watcher._set_activity("reviewing", case)
        watcher._set_activity("waiting")
        self.assertEqual([r["kind"] for r in records],
                         ["waiting", "running", "reviewing", "waiting"])
        self.assertEqual(records[1]["case"], "workflow:qwen-int8")
        self.assertEqual(records[1]["label"], case.label)
        self.assertIn("since", records[1])
        self.assertNotIn("case", records[0])

    def test_activity_reason_updates_keep_the_waiting_since(self):
        """Issue #1039: a waiting record carries its blocker as
        `reason`. A changed reason is a transition and is written —
        but the waiting's `since`, the moment the wait began (which
        the studio ages the stall from), is preserved across reason
        updates; the same reason re-announced writes nothing, and a
        cleared reason is written as a record without one."""
        records: list[dict] = []
        watcher = self._make_watcher(activity=records.append)
        watcher._set_activity("waiting", reason="ComfyUI is busy (2 in the queue)")
        watcher._set_activity("waiting", reason="ComfyUI is busy (2 in the queue)")
        watcher._set_activity("waiting", reason="Other work just ran on ComfyUI")
        watcher._set_activity("waiting")
        self.assertEqual([r.get("reason") for r in records],
                         ["ComfyUI is busy (2 in the queue)",
                          "Other work just ran on ComfyUI", None])
        self.assertEqual(len({r["since"] for r in records}), 1)
        self.assertNotIn("reason", records[-1])

    def test_the_gate_records_its_blocker_as_the_waiting_reason(self):
        """End to end through the idle gate: while the server's queue
        stays busy, the waiting record names the blocker in the
        watch's own plain words — the fact the studio's watcher line
        speaks (issue #1039)."""
        records: list[dict] = []
        watcher = self._make_watcher(activity=records.append, idle_seconds=30)

        class BusyGuard:
            def _queue_ids(self):
                return ([], ["foreign-1", "foreign-2"])

            def _history_ids(self):
                return set()

        watcher.guard = BusyGuard()
        self.clock.at(3, watcher.stop)
        self.assertFalse(watcher._wait_for_idle_window("2 owed a run"))
        waiting = [r for r in records if r["kind"] == "waiting"]
        self.assertTrue(waiting)
        self.assertEqual(waiting[-1].get("reason"),
                         "ComfyUI is busy (2 in the queue)")

    def test_the_gate_records_its_countdown_as_the_waiting_reason(self):
        """Issue #1057: a quiet gate is not a causeless wait. While
        the window counts down — nothing in the queue, nothing new
        in history — the waiting record names the posture in plain
        words, so the studio's line can tell a watcher counting
        down its quiet window from one stuck waiting for a cause it
        cannot name; the gate still opens when the window
        completes."""
        records: list[dict] = []
        watcher = self._make_watcher(activity=records.append, idle_seconds=10)
        self.assertTrue(watcher._wait_for_idle_window("2 owed a run"))
        waiting = [r for r in records if r["kind"] == "waiting"]
        self.assertTrue(waiting)
        self.assertEqual(waiting[-1].get("reason"),
                         "nothing is blocking — the quiet window is "
                         "counting down")

    def test_activity_names_the_case_while_it_runs(self):
        """End to end: the gate's wait is recorded first, then the case
        itself, named, while it runs — the record the studio's Smoke
        page words for the user."""
        records: list[dict] = []
        watcher = self._make_watcher(activity=records.append)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if line.startswith("PASS"):
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        kinds = [(r["kind"], r.get("case")) for r in records]
        self.assertEqual(kinds[0], ("waiting", None))
        self.assertIn(("running", "workflow:qwen-int8"), kinds)

    def test_a_moved_checkout_head_restarts_the_watch_between_cases(self):
        """The 2026-12-08 incident, pinned: the checkout moves WHILE a
        case is running. The case in flight finishes and is recorded
        exactly as it would have been — a reload never corrupts a run —
        and the watch then stops for a restart instead of deriving one
        more case with the old code."""
        current = ["a" * 40]
        watcher = self._make_watcher(stamp=lambda: current[0])
        wanted = {"workflow:klein-base-4b", "workflow:qwen-int8"}
        real_select = watch_mod.select

        def narrow(cases, doc, names=None):
            picked = real_select(cases, doc) if names is None else real_select(cases, doc, names=names)
            return [c for c in (picked or []) if c.id in wanted]

        real_run = runner_mod.run_cases
        started = []

        def flipping(selected, **kw):
            started.append(selected[0].id)
            current[0] = "b" * 40  # the pull lands mid-case
            return real_run(selected, **kw)

        def progress(line):
            self._progress(line)
            if "nothing owed" in line or line.startswith("smoke watch: running workflow:qwen"):
                watcher.stop()  # reached only if the restart did NOT happen

        watcher.progress = progress
        try:
            watch_mod.select = narrow
            runner_mod.run_cases = flipping
            outcome = watcher.run()
        finally:
            watch_mod.select = real_select
            runner_mod.run_cases = real_run
        # Exactly one case ran; it completed and was recorded as a pass,
        # not interrupted by the reload that followed it.
        self.assertEqual(started, ["workflow:klein-base-4b"])
        self.assertEqual(outcome["ran"], 1)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:klein-base-4b"]["verdict"], "pass")
        self.assertNotIn("workflow:qwen-int8", doc["cases"])
        # The outcome asks the caller to re-exec, naming both HEADs, and
        # the log says why in plain words.
        self.assertTrue(outcome.get("reload"))
        self.assertEqual(outcome["from"], "a" * 40)
        self.assertEqual(outcome["to"], "b" * 40)
        stale_lines = [line for line in self.lines if "MY CODE IS STALE" in line]
        self.assertEqual(len(stale_lines), 1, self.lines)
        self.assertIn("a" * 12, stale_lines[0])
        self.assertIn("b" * 12, stale_lines[0])

    def test_an_unmoved_head_never_restarts(self):
        watcher = self._make_watcher(stamp=lambda: "c" * 40)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        outcome = watcher.run()
        self.assertFalse(outcome.get("reload"))
        self.assertFalse(any("STALE" in line for line in self.lines), self.lines)
        self.assertTrue(any("my code is from checkout" in line
                            for line in self.lines), self.lines)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["verdict"], "pass")

    def test_an_unreadable_head_is_announced_and_never_restarts(self):
        """Installed code (or no git): the watch cannot check its own
        currency, so it says so at startup — loudly, once — and then
        just runs; unknowable must never read as stale."""
        watcher = self._make_watcher(stamp=lambda: None)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        outcome = watcher.run()
        self.assertFalse(outcome.get("reload"))
        self.assertTrue(any("cannot tell whether my code is current" in line
                            for line in self.lines), self.lines)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["verdict"], "pass")

    def test_a_stale_checkout_refuses_the_start(self):
        """Issue #833, the 2026-12-09 evening pinned: the checkout
        already stands behind current main when the watch starts. The
        moved-head check can never see this — the loaded stamp IS the
        stale HEAD, so nothing ever moves — so the start is checked
        against origin/main, and a positive mismatch refuses: not one
        case runs, and the log says the checkout is stale, in those
        words, naming both stamps."""
        watcher = self._make_watcher(stamp=lambda: "a" * 40,
                                     remote_stamp=lambda: "b" * 40)
        outcome = watcher.run()
        self.assertTrue(outcome.get("stale"))
        self.assertEqual(outcome["from"], "a" * 40)
        self.assertEqual(outcome["to"], "b" * 40)
        self.assertEqual(outcome["ran"], 0)
        stale = [line for line in self.lines if "the checkout is stale" in line]
        self.assertEqual(len(stale), 1, self.lines)
        self.assertIn("a" * 12, stale[0])
        self.assertIn("b" * 12, stale[0])
        # Nothing ran: the ledger was never written.
        self.assertFalse(self.ledger_file.exists())

    def test_a_current_checkout_starts_and_runs(self):
        """The same check, answered current: the watch starts and works
        exactly as an unwired one does."""
        watcher = self._make_watcher(stamp=lambda: "d" * 40,
                                     remote_stamp=lambda: "d" * 40)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        outcome = watcher.run()
        self.assertFalse(outcome.get("stale"))
        self.assertFalse(any("the checkout is stale" in line
                             for line in self.lines), self.lines)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["verdict"], "pass")

    def test_an_unreadable_remote_never_refuses(self):
        """A wired probe that cannot read origin/main is honest
        ignorance, not a mismatch: the watch says it could not check
        and works — unknowable must never read as stale."""
        watcher = self._make_watcher(stamp=lambda: "e" * 40,
                                     remote_stamp=lambda: None)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        outcome = watcher.run()
        self.assertFalse(outcome.get("stale"))
        self.assertTrue(any("could not check my checkout" in line
                            for line in self.lines), self.lines)
        doc = ledger_mod.load(self.ledger_file)
        self.assertEqual(doc["cases"]["workflow:qwen-int8"]["verdict"], "pass")

    def test_the_code_note_records_the_loaded_stamp(self):
        """The holder's code is recorded through the seam at startup —
        the lock's note_code in production — so the surfaces that
        report on the watch can name the code it is running."""
        recorded: list[str] = []
        watcher = self._make_watcher(stamp=lambda: "f" * 40,
                                     code_note=recorded.append)
        self._only(watcher, "workflow:qwen-int8")

        def progress(line):
            self._progress(line)
            if "checking again later" in line:
                watcher.stop()

        watcher.progress = progress
        watcher.run()
        self.assertEqual(recorded, ["f" * 40])


class CheckoutHeadTests(TempDirCase):
    """The code-currency probe and the re-exec, against real git."""

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)

    def _git(self, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(self.base), *args],
                              capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def test_checkout_head_reads_a_real_repo_and_moves_with_it(self):
        self._git("init", "-q")
        (self.base / "code.py").write_text("one\n", encoding="utf-8")
        self._git("add", ".")
        self._git("-c", "user.email=t@t", "-c", "user.name=t",
                  "commit", "-q", "-m", "one")
        first = watch_mod.checkout_head(self.base)
        self.assertEqual(first, self._git("rev-parse", "HEAD"))
        (self.base / "code.py").write_text("two\n", encoding="utf-8")
        self._git("add", ".")
        self._git("-c", "user.email=t@t", "-c", "user.name=t",
                  "commit", "-q", "-m", "two")
        moved = watch_mod.checkout_head(self.base)
        self.assertEqual(moved, self._git("rev-parse", "HEAD"))
        self.assertNotEqual(first, moved)

    def test_checkout_head_is_none_where_there_is_no_checkout(self):
        self.assertIsNone(watch_mod.checkout_head(self.base))
        self.assertIsNone(watch_mod.checkout_head(self.base / "missing"))

    def _git_in(self, root: Path, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(root), *args],
                              capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def test_checkout_remote_head_reads_origin_main_and_follows_it(self):
        """The stale-start probe against real git: a clone's origin/main
        is the source repo's HEAD, and after the source moves and the
        probe fetches, the probe reads the new HEAD — the movement a
        starting watch must be able to see."""
        source = self.base / "source"
        source.mkdir()
        self._git_in(source, "init", "-q", "-b", "main")
        (source / "code.py").write_text("one\n", encoding="utf-8")
        self._git_in(source, "add", ".")
        self._git_in(source, "-c", "user.email=t@t", "-c", "user.name=t",
                     "commit", "-q", "-m", "one")
        clone = self.base / "clone"
        subprocess.run(["git", "clone", "-q", str(source), str(clone)],
                       capture_output=True, text=True, check=True)
        first = watch_mod.checkout_remote_head(clone)
        self.assertEqual(first, self._git_in(source, "rev-parse", "HEAD"))
        (source / "code.py").write_text("two\n", encoding="utf-8")
        self._git_in(source, "add", ".")
        self._git_in(source, "-c", "user.email=t@t", "-c", "user.name=t",
                     "commit", "-q", "-m", "two")
        moved = watch_mod.checkout_remote_head(clone)
        self.assertEqual(moved, self._git_in(source, "rev-parse", "HEAD"))
        self.assertNotEqual(first, moved)

    def test_checkout_remote_head_is_none_without_an_origin(self):
        self._git("init", "-q")
        (self.base / "code.py").write_text("one\n", encoding="utf-8")
        self._git("add", ".")
        self._git("-c", "user.email=t@t", "-c", "user.name=t",
                  "commit", "-q", "-m", "one")
        self.assertIsNone(watch_mod.checkout_remote_head(self.base))
        self.assertIsNone(watch_mod.checkout_remote_head(self.base / "missing"))

    def test_reexec_replays_the_same_command(self):
        with mock.patch.object(watch_mod.os, "execv") as execv:
            watch_mod.reexec()
        execv.assert_called_once_with(sys.executable, [sys.executable, *sys.argv])


class CheckoutStateTests(TempDirCase):
    """Issue #1116: the currency probe, against real git fixtures.

    The probe never fetches: the origin comparison is against the
    origin/main ref the checkout itself records, so the fixtures move
    that ref the way a fetch would — by fetching — and the probe's
    reads are taken from local state alone."""

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)

    def _git_in(self, root: Path, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(root), *args],
                              capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def _commit(self, root: Path, text: str) -> None:
        (root / "code.py").write_text(text, encoding="utf-8")
        self._git_in(root, "add", ".")
        self._git_in(root, "-c", "user.email=t@t", "-c", "user.name=t",
                     "commit", "-q", "-m", text.strip())

    def _source_and_clone(self) -> tuple[Path, Path]:
        source = self.base / "source"
        source.mkdir()
        self._git_in(source, "init", "-q", "-b", "main")
        self._commit(source, "one\n")
        clone = self.base / "clone"
        subprocess.run(["git", "clone", "-q", str(source), str(clone)],
                       capture_output=True, text=True, check=True)
        return source, clone

    def test_a_current_checkout_reads_current(self):
        _source, clone = self._source_and_clone()
        state = watch_mod.checkout_state(clone)
        self.assertIsNotNone(state)
        self.assertEqual(state["head"], self._git_in(clone, "rev-parse", "HEAD"))
        self.assertEqual(state["branch"], "main")
        self.assertFalse(state["detached"])
        self.assertFalse(state["dirty"])
        self.assertEqual(state["changed"], 0)
        self.assertEqual(state["origin_main"], state["head"])
        self.assertEqual(state["behind"], 0)
        self.assertEqual(state["ahead"], 0)

    def test_a_lagging_checkout_counts_its_lag(self):
        source, clone = self._source_and_clone()
        self._commit(source, "two\n")
        self._commit(source, "three\n")
        # The recorded ref has not moved: without a fetch the lag is
        # honestly invisible to the probe, and the counts say so.
        state = watch_mod.checkout_state(clone)
        self.assertEqual(state["behind"], 0)
        self._git_in(clone, "fetch", "-q", "origin")
        state = watch_mod.checkout_state(clone)
        self.assertEqual(state["behind"], 2)
        self.assertEqual(state["ahead"], 0)
        self.assertEqual(state["origin_main"],
                         self._git_in(source, "rev-parse", "HEAD"))

    def test_a_dirty_checkout_counts_its_changes(self):
        _source, clone = self._source_and_clone()
        (clone / "code.py").write_text("edited\n", encoding="utf-8")
        (clone / "new.py").write_text("new\n", encoding="utf-8")
        state = watch_mod.checkout_state(clone)
        self.assertTrue(state["dirty"])
        self.assertEqual(state["changed"], 2)

    def test_a_detached_checkout_names_no_branch(self):
        _source, clone = self._source_and_clone()
        head = self._git_in(clone, "rev-parse", "HEAD")
        self._git_in(clone, "checkout", "-q", head)
        state = watch_mod.checkout_state(clone)
        self.assertTrue(state["detached"])
        self.assertIsNone(state["branch"])
        self.assertEqual(state["head"], head)

    def test_a_checkout_without_origin_cannot_compare(self):
        repo = self.base / "lonely"
        repo.mkdir()
        self._git_in(repo, "init", "-q", "-b", "main")
        self._commit(repo, "one\n")
        state = watch_mod.checkout_state(repo)
        self.assertIsNotNone(state)
        self.assertIsNone(state["origin_main"])
        self.assertIsNone(state["behind"])
        self.assertIsNone(state["ahead"])

    def test_no_checkout_is_honest_ignorance(self):
        self.assertIsNone(watch_mod.checkout_state(self.base))
        self.assertIsNone(watch_mod.checkout_state(self.base / "missing"))


class GuardTests(TempDirCase):
    """The yield guard's safety rule, without a whole case around it."""

    def setUp(self):
        super().setUp()
        made = fixtures.build(Path(self.td.name) / "fx")
        self.fake = WatchFakeComfy(made["mesh"])
        self.tracked = watch_mod.TrackedClient(self.fake)
        self.guard = watch_mod.YieldGuard(self.tracked, clock=FakeClock())

    def test_never_fires_while_a_foreign_prompt_is_running(self):
        own = self.tracked.queue({})
        self.fake.running_own = None  # ours is only pending, theirs is running
        self.fake.foreign_pending = []
        self.guard.begin_case()
        # Model a foreign prompt in the running slot directly.
        self.fake.running_own = None
        orig = self.fake.queue_ids
        self.fake.queue_ids = lambda: (["foreign-9"], [own])
        try:
            self.assertFalse(self.guard.cancelled())
        finally:
            self.fake.queue_ids = orig

    def test_fires_when_our_prompt_runs_and_foreign_waits(self):
        own = self.tracked.queue({})
        self.fake.foreign_pending = ["foreign-1"]
        self.guard.begin_case()
        self.assertTrue(self.guard.cancelled())
        self.assertEqual(self.fake.running_own, own)


class LockTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.path = Path(self.td.name) / "smoke-watch.lock"

    def test_second_watch_refused_while_holder_lives(self):
        first = watch_mod.WatchLock(self.path)
        self.assertIsNone(first.acquire())
        second = watch_mod.WatchLock(self.path)
        refusal = second.acquire()
        self.assertIsNotNone(refusal)
        self.assertIn("already running", refusal)
        first.release()
        self.assertFalse(self.path.exists())
        self.assertIsNone(second.acquire())  # and after release it can start
        second.release()

    def test_lock_creates_a_missing_folder(self):
        """A fresh machine may not have the ledger's folder yet; acquiring
        the lock (often the watch's first act there) must create it."""
        deep = Path(self.td.name) / "not" / "there" / "smoke-watch.lock"
        lock = watch_mod.WatchLock(deep)
        self.assertIsNone(lock.acquire())
        self.assertTrue(deep.is_file())
        lock.release()

    def test_stale_lock_is_taken_over(self):
        import subprocess
        import sys

        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        self.path.write_text(json.dumps({"pid": proc.pid, "started": "earlier"}), encoding="utf-8")
        lock = watch_mod.WatchLock(self.path)
        self.assertIsNone(lock.acquire())
        lock.release()

    def test_activity_is_recorded_in_the_lock(self):
        """The holder's activity rides in its own lock — what it is doing
        now, beside the pid and the start it began with — so a reader of
        the lock (the studio's Smoke page) can name the watch's present
        work instead of guessing from the ledger."""
        lock = watch_mod.WatchLock(self.path)
        self.assertIsNone(lock.acquire())
        lock.note_activity({"kind": "running", "case": "workflow:qwen-int8",
                            "label": "Qwen image, int8",
                            "since": "2026-12-08T10:00:00-06:00"})
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["pid"], os.getpid())
        self.assertIn("started", doc)
        self.assertEqual(doc["activity"]["kind"], "running")
        self.assertEqual(doc["activity"]["case"], "workflow:qwen-int8")
        lock.note_activity({"kind": "waiting", "since": "2026-12-08T10:05:00-06:00"})
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["activity"],
                         {"kind": "waiting", "since": "2026-12-08T10:05:00-06:00"})
        lock.release()

    def test_code_is_recorded_in_the_lock(self):
        """The holder's code stamp rides in its lock beside the pid and
        the activity (issue #833), and status() hands it to the lock's
        readers — the Smoke page names the watch's code beside its own
        figures, so two surfaces on different code stop presenting as
        one contradiction with no visible cause."""
        ledger = Path(self.td.name) / "smoke.json"
        lock = watch_mod.WatchLock(self.path)
        self.assertIsNone(lock.acquire())
        lock.note_code("e" * 40)
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["code"], "e" * 40)
        self.assertEqual(doc["pid"], os.getpid())
        self.assertIn("started", doc)
        # Recording activity afterwards keeps the code, and vice versa.
        lock.note_activity({"kind": "waiting", "since": "2026-12-08T10:05:00-06:00"})
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["code"], "e" * 40)
        self.assertEqual(doc["activity"]["kind"], "waiting")
        self.assertEqual(watch_mod.status(ledger)["code"], "e" * 40)
        lock.release()

    def test_code_from_a_non_holder_writes_nothing(self):
        lock = watch_mod.WatchLock(self.path)
        lock.note_code("e" * 40)
        self.assertFalse(self.path.exists())

    def test_activity_from_a_non_holder_writes_nothing(self):
        """Only the holder records: a lock this process never acquired is
        not written, and no file appears."""
        lock = watch_mod.WatchLock(self.path)
        lock.note_activity({"kind": "waiting", "since": "2026-12-08T10:05:00-06:00"})
        self.assertFalse(self.path.exists())

    def test_status_reads_the_live_watch(self):
        ledger = Path(self.td.name) / "smoke.json"
        self.assertIsNone(watch_mod.status(ledger))  # no lock at all
        lock = watch_mod.WatchLock(self.path)
        self.assertIsNone(lock.acquire())
        lock.note_activity({"kind": "waiting", "since": "2026-12-08T10:05:00-06:00"})
        doc = watch_mod.status(ledger)
        self.assertIsNotNone(doc)
        self.assertEqual(doc["activity"]["kind"], "waiting")
        lock.release()
        self.assertIsNone(watch_mod.status(ledger))  # released: no watch

    def test_status_of_a_dead_holder_is_no_watch(self):
        """A stale lock's activity is not a live watch's work: a holder
        whose pid is gone reads as no watch, however fresh its record
        claims to be."""
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        self.path.write_text(json.dumps(
            {"pid": proc.pid, "started": "earlier",
             "activity": {"kind": "running", "case": "workflow:qwen-int8",
                          "label": "Qwen image, int8", "since": "earlier"}}),
            encoding="utf-8")
        self.assertIsNone(watch_mod.status(Path(self.td.name) / "smoke.json"))


class ReviewTests(TempDirCase):
    """The VL review follow-up, offline: the template assembled with and
    without its reference section, the reply parsing (clean, messy,
    unparseable), the owed-ness rules, and whole review phases against a
    fake asker — a No flags the entry under the review's own name, an
    all-Yes does not, and a re-run makes the review owed again."""

    ALL_YES = "1. Yes\n2. Yes\n3. Yes"
    ONE_NO = ("1. Yes\n2. No\n3. Yes\n"
              "The circle is still blue — the requested change was not made, "
              "and the edges are smeared.")

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)
        self.made = fixtures.build(self.base / "fx")
        self.fake = FakeComfy(self.made["mesh"])
        self.ledger_file = self.base / "smoke.json"
        self.notes_file = self.base / "smoke-notes.json"
        self.cases = {c.id: c for c in cases_mod.derive_cases()}

    # -- a kept run on the ledger, in the runner's own shape
    def _record(self, case_id: str, *, verdict: str = "pass", request="default",
                artifacts="image", inputs=None, fingerprint=None) -> dict:
        case = self.cases[case_id]
        entry = {"at": "2026-12-07T10:00:00+00:00", "machine": "testbox", "by": None,
                 "verdict": verdict, "fingerprint": fingerprint or case.fingerprint,
                 "problems": [], "measurements": {}, "notProven": [],
                 "profile": "profile-16gb", "vram_mib": None, "seconds": 1.0,
                 "request": ({"prompt": cases_mod.STILL_PROMPT, "negative": None,
                              "seed": cases_mod.SEED, "size": [512, 512],
                              "workflow": "fake", "settings": {}, "models": []}
                             if request == "default" else request),
                 "artifacts": [], "fail_artifacts": [], "fail_at": None, "fail_request": None}
        if artifacts == "image":
            kept = self.base / "smoke-artifacts" / artifacts_mod.case_key(case_id) / "latest"
            kept.mkdir(parents=True, exist_ok=True)
            _checker(kept / "out.png", size=(128, 128))
            entry["artifacts"] = [{"name": "out.png", "kind": "image", "slot": "latest",
                                   "path": f"smoke-artifacts/{artifacts_mod.case_key(case_id)}/latest/out.png"}]
        elif artifacts in ("mesh", "video", "sound"):
            kept = self.base / "smoke-artifacts" / artifacts_mod.case_key(case_id) / "latest"
            kept.mkdir(parents=True, exist_ok=True)
            name, kind = {"mesh": ("out.glb", "mesh"), "video": ("out.mp4", "video"),
                          "sound": ("out.wav", "sound")}[artifacts]
            if artifacts == "mesh":
                (kept / name).write_bytes(self.made["mesh"].read_bytes())
            elif artifacts == "sound":
                _tone_wav(kept / name)
            else:  # a video's bytes: owed-ness reads only the reference
                (kept / name).write_bytes(b"\x00" * 2048)
            entry["artifacts"] = [{"name": name, "kind": kind, "slot": "latest",
                                   "path": f"smoke-artifacts/{artifacts_mod.case_key(case_id)}/latest/{name}"}]
        if inputs is not None:
            entry["inputs"] = inputs
        ledger_mod.record(case_id, entry, self.ledger_file)
        return entry

    def _reviews(self, *case_ids, ask):
        picked = [self.cases[i] for i in case_ids]
        return review_mod.run_reviews(picked, client=object(), ledger_file=self.ledger_file,
                                      notes_file=self.notes_file, progress=lambda s: None,
                                      scratch_base=self.base / "run", ask=ask)

    # -- the template
    def test_template_without_references(self):
        case = self.cases["workflow:qwen-int8"]
        entry = self._record(case.id)
        text = review_mod.assemble_prompt(case, entry, [], result_count=1)
        self.assertIn(case.scenario, text)
        self.assertIn(cases_mod.STILL_PROMPT, text)
        self.assertNotIn("additional attached media", text)
        # Vira's template words stand; the reply contract (#559) closes
        # the prompt: the labelled final answer first, a short
        # defect-first explanation per No, no restating, /no_think.
        self.assertIn("include an explaination of why you answered No.", text)
        self.assertIn("Final Answer: <Yes or No>, <Yes or No>, <Yes or No>", text)
        self.assertIn("Do not restate the scenario, the prompt, or the questions", text)
        self.assertTrue(text.endswith("/no_think"))

    def test_template_with_references(self):
        case = self.cases["workflow:qwen-int8-edit"]
        entry = self._record(case.id)
        text = review_mod.assemble_prompt(case, entry, [(Path("card.png"), "the test card.")],
                                          result_count=1)
        self.assertIn("The additional attached media is what was sent to the model for reference:\n"
                      "Attachment 2: the test card. (a reference, not a result)", text)

    def test_template_names_a_promptless_run_plainly(self):
        case = self.cases["workflow:scunet-denoise"]
        entry = self._record(case.id, request={"prompt": None, "workflow": "scunet-denoise"})
        text = review_mod.assemble_prompt(case, entry, [], result_count=1)
        self.assertIn(review_mod.NO_PROMPT, text)

    # -- the reply parsing
    def test_parse_clean_numbered(self):
        answers, explanation = review_mod.parse_reply(self.ALL_YES)
        self.assertEqual(answers, {"performed": True, "looks_correct": True, "clear": True})
        self.assertEqual(explanation, "")

    def test_parse_no_with_explanation(self):
        answers, explanation = review_mod.parse_reply(self.ONE_NO)
        self.assertEqual(answers, {"performed": True, "looks_correct": False, "clear": True})
        self.assertIn("circle is still blue", explanation)

    def test_parse_messy_prose(self):
        answers, explanation = review_mod.parse_reply(
            "Looking at the picture: yes, the edit was attempted. Yes, it resembles "
            "the card. No — the circle stayed blue and the triangle melted.")
        self.assertEqual(answers, {"performed": True, "looks_correct": True, "clear": False})
        self.assertIn("circle stayed blue", explanation)

    def test_parse_unparseable(self):
        answers, _ = review_mod.parse_reply("I cannot determine this from the image.")
        self.assertIsNone(answers)
        answers, _ = review_mod.parse_reply("Yes. Yes.")
        self.assertIsNone(answers)
        answers, _ = review_mod.parse_reply("")
        self.assertIsNone(answers)

    # The recorded explanation of the FLUX 3 edit case's review (issue
    # #254), recovered verbatim from the laptop's smoke ledger: the
    # tail of a reply whose parsed answers recorded No, No, Yes while
    # the reply itself states Yes to every question it reaches and
    # concludes with its final answer. Parsed whole, the final answer
    # is the verdict.
    FLUX3_TAIL = ("2. Does the result look correct? — Yes.\n"
                  "3. Is the image clear of any generation errors and evidence of model failures? — Yes.\n"
                  "\n"
                  "The result image is a clean, clear redraw of the reference card with only the "
                  "requested change: the blue circle is now yellow. All other elements are "
                  "identical. There are no generation errors or model failures visible.\n"
                  "\n"
                  "Final Answer: Yes, Yes, Yes.")

    def test_parse_final_answer_overrides_deliberation(self):
        # The deliberation's own words, read in order, give No, Yes, No;
        # the reply's stated final answer gives Yes three times, and
        # the stated answer is the one recorded.
        answers, _ = review_mod.parse_reply(
            "No, the circle is not blue any more — wait, let me look again. "
            "Yes, the requested change was made. No smearing or melting anywhere.\n\n"
            "Final Answer: Yes, Yes, Yes")
        self.assertEqual(answers, {"performed": True, "looks_correct": True, "clear": True})

    def test_parse_recovered_flux3_tail(self):
        answers, explanation = review_mod.parse_reply(self.FLUX3_TAIL)
        self.assertEqual(answers, {"performed": True, "looks_correct": True, "clear": True})
        # The stored explanation shrinks to nothing (#559): the tail's
        # prose sits before the Final Answer label — deliberation, not
        # a No's reasons — and an all-Yes reply needs no explanation.
        # Before the contract, the whole recitation was stored.
        self.assertEqual(explanation, "")

    # A recorded-style reply in the NEW shape the reply contract asks
    # for (#559): the labelled final answer, then one short
    # defect-first explanation for the No — defect, where it appears,
    # what was expected.
    NEW_SHAPE_NO = ("Final Answer: Yes, No, Yes\n"
                    "Panel 1: the circle is still blue; the edit was asked to make it yellow.")

    def test_parse_new_shape_stores_only_the_defect_explanation(self):
        answers, explanation = review_mod.parse_reply(self.NEW_SHAPE_NO)
        self.assertEqual(answers, {"performed": True, "looks_correct": False, "clear": True})
        self.assertEqual(explanation,
                         "Panel 1: the circle is still blue; the edit was asked to make it yellow.")

    def test_parse_new_shape_ignores_deliberation_before_the_label(self):
        # Even when a reply deliberates before its label despite the
        # contract, the stored explanation is only what follows the
        # answers — the recitation no longer reaches the record.
        answers, explanation = review_mod.parse_reply(
            "The scenario asked for the circle to become yellow. The prompt sent "
            "to the model said to change the blue circle to yellow. Looking at "
            "panel 1 again: is the circle yellow? No, it is not.\n\n" + self.NEW_SHAPE_NO)
        self.assertEqual(answers, {"performed": True, "looks_correct": False, "clear": True})
        self.assertNotIn("scenario asked", explanation)
        self.assertIn("circle is still blue", explanation)

    def test_parse_final_answer_variants(self):
        for text in ("final answer: yes, no, yes",
                     "**Final Answer:** Yes, No, Yes",
                     "Final Answers — Yes / No / Yes",
                     "Final Answer: 1. Yes 2. No 3. Yes",
                     "Final Answer:\nYes, No, Yes",
                     "Final Answer:\n1. Yes\n2. No\n3. Yes"):
            answers, _ = review_mod.parse_reply(text)
            self.assertEqual(answers, {"performed": True, "looks_correct": False, "clear": True}, text)

    def test_parse_final_answer_no_keeps_the_prose_as_its_explanation(self):
        answers, explanation = review_mod.parse_reply(
            "The circle is still blue, so the requested change did not happen.\n\n"
            "Final Answer: No, No, Yes")
        self.assertEqual(answers, {"performed": False, "looks_correct": False, "clear": True})
        self.assertIn("circle is still blue", explanation)

    def test_parse_unreadable_final_answer_is_not_a_prose_guess(self):
        # A labelled final answer that does not carry three answers is
        # a failure to judge — even when the prose before it holds
        # three Yes/No words a scan could have harvested.
        answers, _ = review_mod.parse_reply(
            "Yes, the change was attempted. Yes, it resembles the card. "
            "No errors are visible.\n\nFinal Answer: Yes, Yes")
        self.assertIsNone(answers)
        answers, _ = review_mod.parse_reply("It went fine.\n\nFinal Answer: see above.")
        self.assertIsNone(answers)

    # -- the contact sheet
    def test_sheet_composes_numbered_panels(self):
        panels = []
        for i, colour in enumerate([(200, 40, 40), (40, 200, 40), (40, 40, 200)]):
            p = self.base / f"panel{i}.png"
            Image.new("RGBA" if i == 1 else "RGB", (100, 80), colour + ((128,) if i == 1 else ())).save(p)
            panels.append(p)
        out = review_mod.build_sheet(panels, self.base / "sheet.png",
                                     captions=["RESULT", "REFERENCE — the test card", "REFERENCE — the mask"])
        with Image.open(out) as im:
            self.assertEqual(im.mode, "RGB")
            # 2x2 cells of 512, each with its 40px caption band
            self.assertEqual(im.size, (1024, 1104))

    # -- owed-ness
    def test_review_owed_matrix(self):
        case = self.cases["workflow:qwen-int8"]
        doc = ledger_mod.load(self.ledger_file)
        self.assertFalse(review_mod.review_owed(case, doc))  # never ran
        entry = self._record(case.id)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(case, doc))
        review_mod.record_review(case.id, {"at": "2026-12-07T10:05:00+00:00",
                                           "fingerprint": entry["fingerprint"],
                                           "workflow": "qwen3-vl-int8", "model": "qwen3-vl-int8.gguf",
                                           "outcome": "pass",
                                           "answers": {"performed": True, "looks_correct": True, "clear": True},
                                           "explanation": ""}, self.ledger_file)
        doc = ledger_mod.load(self.ledger_file)
        self.assertFalse(review_mod.review_owed(case, doc))  # this run is reviewed

    def test_review_owed_refusals(self):
        still = self.cases["workflow:qwen-int8"]
        self._record(still.id, fingerprint="someone-elses-run")
        self.assertFalse(review_mod.review_owed(still, ledger_mod.load(self.ledger_file)))
        self._record(still.id, verdict="blocked")
        self.assertFalse(review_mod.review_owed(still, ledger_mod.load(self.ledger_file)))
        self._record(still.id, request=None)
        self.assertFalse(review_mod.review_owed(still, ledger_mod.load(self.ledger_file)))
        # A media case that kept the wrong kind of result — a picture
        # where its judge produced a mesh — has nothing to show.
        mesh = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(mesh.id, artifacts="image")
        self.assertFalse(review_mod.review_owed(mesh, ledger_mod.load(self.ledger_file)))
        # A programmatic picture operation is judged exactly by its own
        # checker; it is not a generation result and is never owed one.
        imgop = self.cases["action:palette-snap"]
        self.assertNotEqual(imgop.judge, "picture")
        self._record(imgop.id)
        self.assertFalse(review_mod.review_owed(imgop, ledger_mod.load(self.ledger_file)))

    def test_review_owed_includes_denoise(self):
        """The denoise case's output is a model workflow's picture, so a
        fresh judged run of it is owed the VL review like the other
        picture workflows — the review machinery already carries its
        scenario and its no-prompt wording (see the template tests)."""
        case = self.cases["workflow:scunet-denoise"]
        self.assertEqual(case.judge, "denoise")
        self.assertIn("denoise", review_mod.REVIEWABLE_JUDGES)
        self.assertTrue(case.scenario)
        self._record(case.id, request={"prompt": None, "workflow": "scunet-denoise"})
        self.assertTrue(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    def test_review_owed_includes_inpaint_and_wangmask(self):
        """Issue #1070: the masked workflow cases' checkers prove the
        mask was honoured and the materials landed, and they name what
        they do not prove. A fresh judged run is owed the VL review of
        that half, and coverage reads the same set, so the gap is
        visible as a review still owed."""
        from depthdriver.smoke import coverage as coverage_mod

        inpaint = self.cases["workflow:proportion-fix"]
        self.assertEqual(inpaint.judge, "inpaint")
        self.assertIn("inpaint", review_mod.REVIEWABLE_JUDGES)
        self.assertIn("plain green", inpaint.scenario)
        self._record(inpaint.id)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(inpaint, doc))
        self.assertEqual(coverage_mod.review_state(inpaint, doc), "awaiting")
        wang = self.cases["workflow:wang-masked-edit"]
        self.assertEqual(wang.judge, "wangmask")
        self.assertIn("wangmask", review_mod.REVIEWABLE_JUDGES)
        self.assertIn("soft, gradual join", wang.scenario)
        self._record(wang.id)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(wang, doc))
        self.assertEqual(coverage_mod.review_state(wang, doc), "awaiting")

    # -- the media judges: meshes, video and audio are owed, and are
    # reviewed through the pictures the review step makes of them
    def test_review_owed_includes_the_media_judges(self):
        """A mesh, video or audio case whose freshest run is judged and
        kept its result is owed the VL review like a picture case —
        the review sees the result through the pictures the media module makes
        of it. The video and audio machine verdicts are `unjudged`,
        which is a judged word: the case ran, and its result is
        exactly what the review exists to look at."""
        mesh = self.cases["workflow:hunyuan-2.0-mv"]
        self.assertEqual(mesh.judge, "mesh")
        self.assertTrue(mesh.scenario)
        self._record(mesh.id, artifacts="mesh")
        self.assertTrue(review_mod.review_owed(mesh, ledger_mod.load(self.ledger_file)))
        video = self.cases["workflow:wan2.2-ti2v-5b"]
        self.assertEqual(video.judge, "video")
        self._record(video.id, verdict="unjudged", artifacts="video")
        self.assertTrue(review_mod.review_owed(video, ledger_mod.load(self.ledger_file)))
        audio = self.cases["workflow:stable-audio-3"]
        self.assertEqual(audio.judge, "audio")
        self._record(audio.id, verdict="unjudged", artifacts="sound")
        self.assertTrue(review_mod.review_owed(audio, ledger_mod.load(self.ledger_file)))
        for judge in ("mesh", "video", "audio"):
            self.assertIn(judge, review_mod.REVIEWABLE_JUDGES)

    def test_mesh_review_asks_over_clay_renders(self):
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        seen = {}

        def ask(picture, prompt):
            seen["picture"], seen["prompt"] = picture, prompt
            seen["sheet_exists"] = Path(picture).is_file()
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        # the four clay views went up as one numbered sheet, captioned
        # as what they are, under the mesh scenario's words
        self.assertTrue(seen["sheet_exists"])
        self.assertTrue(seen["picture"].name.endswith("-sheet.png"))
        self.assertIn("plain grey clay", seen["prompt"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")

    def test_mesh_review_no_without_a_checkable_claim_does_not_flag(self):
        # Since #799 a mesh No raises suspicions, not a flag: this
        # reply's explanation names no defect a geometry check can
        # settle (it is a picture edit's complaint, about a circle and
        # smeared edges), so the fail records, the suspicion stands
        # unverified on the review record, and no note is written.
        # (Before corroboration, a mesh No flagged exactly like a
        # picture No — the unmediated step #791 located as the disease.
        # The corroborated-flag and structural-flag paths are covered
        # in tests/unit/test_mesh_review.py.)
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        outcome = self._reviews(case.id, ask=lambda p, t: self.ONE_NO)
        self.assertEqual(outcome["results"][0]["outcome"], "fail")
        self.assertFalse(outcome["results"][0]["flagged"])
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        block = entry["review"]["corroboration"]
        self.assertEqual(block["state"], "unverified")
        self.assertFalse(block["flag_written"])

    # The opening of the hunyuan-2.1 mesh review's recorded reply
    # (issue #709), trimmed: all three questions answered, in prose
    # sentences, with no Final Answer statement — the shape that
    # recorded as "couldn't judge" on a run the model had plainly
    # judged. The parser still refuses it (no guessing from prose,
    # issue #559); the review step's answer is to ask once more.
    ESSAY_NO = ("No, the test did not successfully perform the requested work.\n\n"
                "The result does not look correct, and the image contains generation "
                "errors and evidence of model failures.\n\n"
                "Explanation:\n\n"
                "1. The model failed to generate a coherent, single 3D body. Instead, "
                "it produced four separate, disconnected views that are not part of a "
                "single, unified mesh.")

    def test_parse_essay_answers_stay_unread(self):
        answers, _ = review_mod.parse_reply(self.ESSAY_NO)
        self.assertIsNone(answers)

    def test_unreadable_reply_is_asked_once_more(self):
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return self.ESSAY_NO if len(seen) == 1 else self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertEqual(len(seen), 2)
        # the second ask is the same review, with the note that the
        # first reply could not be read, carried before /no_think
        self.assertIn("could not be read", seen[1])
        self.assertIn("Final Answer", seen[1])
        self.assertTrue(seen[1].endswith("/no_think"))
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertEqual(entry["review"]["asks"], 2)

    def test_a_second_unreadable_reply_records_unparseable(self):
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return self.ESSAY_NO

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        self.assertEqual(len(seen), 2)
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["asks"], 2)

    # The recorded no-verdict replies of issue #810, recovered verbatim
    # from the laptop's smoke ledger (the unparseable review records of
    # 2026-12-08, kept in the live ledger and the #709 proof copy; the
    # hunyuan-2.1 reply is trimmed — opening and loop tail — the way
    # ESSAY_NO above is trimmed). Every one judged substantively — an
    # all-No verdict with real defect descriptions — and every one
    # ignored the reply contract's form entirely: no Final Answer
    # statement, no answer-shaped lines, the overall No stated as a
    # prose sentence. That is model reply-shape drift, not a parser
    # near-miss: the parser accepts every shape the contract names
    # (test_parse_final_answer_variants) and prose whose lines answer
    # (test_parse_messy_prose); these replies use none of them. The
    # sentence-form overall No is deliberately not taken at face value
    # either — a sentence opening on "No" is ambiguous in a reviewer's
    # mouth ("No errors are visible" is a pass sentiment), and the
    # bare-No exception is reserved for the bare word. The treatment
    # for drift is the one #709 built: ask once more. These fixtures
    # pin the classification — the recorded replies stay unread by the
    # parser, and the review step's answer stays the re-ask.
    RECORDED_NO_VERDICT = {
        "workflow:hunyuan-2.0-mv-turbo": """No, the test did not successfully perform the requested work.

The result does not look correct, and there is clear evidence of generation errors and model failures.

Here is why:

1.  **The results are not coherent 3D bodies.** The 3D models shown in panels 1, 2, 3, and 4 are not solid, coherent representations of a single, unified body. They appear to be separate, disconnected parts or malformed geometry. For example, the "left view" (panel 2) shows a torso that is unnaturally thin and elongated, with legs that are not connected to the torso in a natural way. The "back view" (panel 3) has a torso that is too wide and a head that is misaligned. The "top view" (panel 4) shows a torso that is not centered and has an unnatural, asymmetrical shape.

2.  **The results do not match the reference views.** The 3D models are clearly incorrect in their proportions and structure compared to the reference images (5, 6, 7, 8). The reference images show a simple, stylized figure with a consistent, clean silhouette. The 3D results fail to capture this simplicity and consistency. For instance, the reference front view (5) shows a figure with a square torso and straight legs, while the result (1) has a more complex, blocky torso and legs that appear to be misaligned.

3.  **The results contain generation errors.** The 3D models show signs of model failure, such as collapsed geometry, paper-thin surfaces, and missing parts. The "left view" (2) has a torso that appears to be melting or collapsing, and the "back view" (3) has a torso that is too wide and a head that is misaligned. The "top view" (4) shows a torso that is not centered and has an unnatural, asymmetrical shape.

In summary, the test did not successfully perform the requested work because the 3D results are not coherent, do not match the reference views, and contain generation errors.""",
        "workflow:pixal3d-mv": """No, the test did not successfully perform the requested work.

The results (1-4) are not coherent 3D bodies. They are flat, 2D silhouettes or wireframe-like representations, not solid 3D meshes as requested. The “mesh” in the results is not a volumetric, solid object but rather a flat projection or a wireframe outline. The prompt specifically asked for a “three-dimensional body” with “no collapsed, melted or paper-thin geometry,” which these results fail to achieve.

The results do not match the reference views (5-8) in terms of form or perspective. For example:
- Result 1 (front) is a flat silhouette with arms extended, while Reference 5 (front) shows a more compact, upright figure with one arm extended.
- Result 2 (left) is a flat silhouette with legs spread, while Reference 6 (left) shows a more upright, narrow figure.
- Result 3 (back) is a flat silhouette with arms extended, while Reference 7 (back) shows a more compact, upright figure.
- Result 4 (top) is a flat, wireframe-like representation, while Reference 5-8 are solid, 2D silhouettes.

The results are not clear of generation errors. They are not solid 3D bodies, but rather flat, 2D representations. The prompt specifically asked for a “three-dimensional body,” which these results do not fulfill.

In summary, the results are not coherent 3D bodies, do not match the reference views, and are not solid 3D meshes as requested. Therefore, the test did not successfully perform the requested work.""",
        "action:smooth@boss/model": """No, the test did not successfully perform the requested work.

The result does not look correct, and the image contains generation errors and evidence of model failures.

Explanation:

The prompt specifically requested a “smooth action” — a process that should have taken the existing 3D body and smoothed it while preserving its form and proportions. The results, however, show that the smoothing was not applied correctly. Instead of a clean, even shape, the model has distorted the original mesh significantly.

- In the front view (1), the torso and limbs appear unnaturally elongated and misshapen, with the arms and legs looking stretched and the overall silhouette distorted.
- In the left view (2), the body is compressed and the proportions are off, with the head and upper torso appearing to collapse inward.
- In the back view (3), the back is severely warped, with the spine and shoulder blades appearing to melt or collapse into the torso.
- In the top view (4), the entire body is flattened and distorted, with the limbs appearing to merge and the head being crushed.

These are clear signs of model failure — the smoothing process did not preserve the original shape but instead caused deformation, pinching, and collapse. The result is not a “cleaner, more even shape” as requested, but rather a distorted, melted version of the original mesh. The prompt asked for a “clean readable silhouette” and “consistent lighting,” which are also compromised by the severe distortions.

Therefore, the test failed to perform the requested work, the result is incorrect, and the image contains clear generation errors.""",
    }
    RECORDED_LOOP_NO_VERDICT = """No, the test did not successfully perform the requested work.

The result does not look correct, and the image contains generation errors and evidence of model failures.

Explanation:

1.  The model failed to generate a coherent, single 3D body. Instead, it produced four separate, disconnected views (front, left, back, top) that are not part of a single, unified mesh. The prompt asked for a 3D body, and the results show four distinct renderings, not a single 3D model.

2.  The model misinterpreted the reference image. The reference (image 5) shows a simple, flat, 2D silhouette of a person with one arm extended. The model's output (images 1-4) is a 3D model, but it does not match the reference. The reference shows a person with one arm extended to the side, while the model's front view (image 1) shows the arm extended to the side, but the back view (image 3) shows the arm extended to the side as well, which is inconsistent with the refer

[…the reply loops from here, repeating one sentence for tens of thousands of characters; its recorded tail reads:]

… 3D body with the correct proportions and shape. The model also failed to generate a 3D body with the correct proportions and shape. The model also failed to generate a 3D body with the correct proportions and shape. The model also failed to generate a 3D body with the correct proportions and shape. The model also failed to generate a 3D body with the correct proportions and shape. The model also failed to generate a"""

    def test_recorded_no_verdict_replies_stay_unread(self):
        for case_id, reply in self.RECORDED_NO_VERDICT.items():
            answers, _ = review_mod.parse_reply(reply)
            self.assertIsNone(answers, case_id)
            self.assertIsNone(review_mod.summary_verdict(reply), case_id)
        answers, _ = review_mod.parse_reply(self.RECORDED_LOOP_NO_VERDICT)
        self.assertIsNone(answers)
        self.assertIsNone(review_mod.summary_verdict(self.RECORDED_LOOP_NO_VERDICT))

    def test_a_recorded_no_verdict_reply_is_asked_once_more(self):
        # The case's own recorded drift reply, answered by an in-form
        # second reply: the review judges, and the record shows both
        # asks — the #709 treatment applied to #810's evidence.
        case = self.cases["workflow:hunyuan-2.0-mv-turbo"]
        self._record(case.id, artifacts="mesh")
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return (self.RECORDED_NO_VERDICT["workflow:hunyuan-2.0-mv-turbo"]
                    if len(seen) == 1 else self.ALL_YES)

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertEqual(len(seen), 2)
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["asks"], 2)

    def test_a_bare_overall_no_is_not_asked_again(self):
        # The bare-No exception stands on the first reply: it is a
        # failed review on its face, and the retry is only for a
        # reply that stated nothing readable at all.
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return "No.\n\nThe body is wrong in every view."

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "fail")
        self.assertEqual(len(seen), 1)

    def test_mesh_scenarios_carry_the_clay_views_note(self):
        # Every mesh-judged case's review prompt carries the words
        # that preempt the three recorded misreads (issue #709): the
        # four panels are one body, a view shows only its side, and
        # the clay has no face or features to miss.
        for case_id in ("workflow:hunyuan-2.1", "workflow:hi3d-int8",
                        "action:body", "action:smooth", "action:edit"):
            case = self.cases[case_id]
            entry = self._record(case.id)
            text = review_mod.assemble_prompt(case, entry, [], result_count=4)
            self.assertIn("ONE single body", text, case_id)
            self.assertIn("not separate results", text, case_id)
            self.assertIn("front three-quarter", text, case_id)
            self.assertIn("never a face", text, case_id)
            self.assertIn("pose done right", text, case_id)
            self.assertIn("no face, no features", text, case_id)

    def test_a_new_shape_no_flags_with_the_defect_not_the_recitation(self):
        # The flag a new-shape No raises (#559): its Why line is the
        # short defect explanation — the scenario and the verbatim
        # prompt the model was shown never reach the note.
        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        outcome = self._reviews(case.id, ask=lambda p, t: self.NEW_SHAPE_NO)
        self.assertEqual(outcome["results"][0]["outcome"], "fail")
        self.assertTrue(outcome["results"][0]["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["explanation"],
                         "Panel 1: the circle is still blue; the edit was asked to make it yellow.")
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        self.assertIn("Why: Panel 1: the circle is still blue", notes[0]["text"])
        self.assertNotIn(case.scenario, notes[0]["text"])
        self.assertNotIn(cases_mod.STILL_PROMPT, notes[0]["text"])

    def test_audio_review_asks_over_the_drawn_sound(self):
        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, verdict="unjudged", artifacts="sound")
        seen = {}

        def ask(picture, prompt):
            seen["picture"], seen["prompt"] = picture, prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        # one result panel and no references: the drawn sound itself
        # is the picture sent, and the prompt carries the audio
        # scenario's own statement of what cannot be judged from it
        self.assertEqual(seen["picture"].name, "audio.png")
        self.assertIn("cannot be listened to here", seen["prompt"])
        self.assertIn("cannot be judged from this picture", seen["prompt"])

    def test_video_review_asks_over_sampled_frames(self):
        """End to end, with ffmpeg's own moving test source as the
        clip: the review is asked over a sheet of frames the sampler
        picked from across the clip, under the video scenario."""
        from depthdriver.clip import have_ffmpeg

        if not have_ffmpeg():
            self.skipTest("ffmpeg not installed")
        import subprocess

        from depthdriver.clip import ffmpeg_path

        case = self.cases["workflow:wan2.2-ti2v-5b"]
        self._record(case.id, verdict="unjudged", artifacts="video")
        kept = (self.base / "smoke-artifacts" / artifacts_mod.case_key(case.id)
                / "latest" / "out.mp4")
        subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc2=duration=2:size=128x128:rate=10",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(kept)], check=True)
        seen = {}

        def ask(picture, prompt):
            seen["picture"], seen["prompt"] = picture, prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertTrue(seen["picture"].name.endswith("-sheet.png"))
        self.assertIn("frames sampled from across the finished clip", seen["prompt"])

    def test_a_video_review_that_cannot_sample_is_an_error_and_stays_owed(self):
        """Sampling needs ffmpeg; without it the review could not run —
        an error about the review step, recorded as such, with the
        case still owed. Never a silent pass."""
        from unittest import mock

        from depthdriver.clip import NeedsFFmpeg

        case = self.cases["workflow:wan2.2-ti2v-5b"]
        self._record(case.id, verdict="unjudged", artifacts="video")
        with mock.patch("depthdriver.clip.probe", return_value={"format": {"duration": "2.0"}}), \
                mock.patch("depthdriver.clip.edit.frames",
                           side_effect=NeedsFFmpeg("ffmpeg is not installed")):
            outcome = self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        self.assertEqual(outcome["results"][0]["outcome"], "error")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertNotIn("review", entry)
        self.assertTrue(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    # -- references: recorded inputs win; fixtures fill the gap
    def test_recorded_inputs_are_the_references(self):
        case = self.cases["workflow:guide-redraw"]
        kept = self.base / "smoke-artifacts" / artifacts_mod.case_key(case.id) / "inputs"
        kept.mkdir(parents=True, exist_ok=True)
        _checker(kept / "guide.png", size=(64, 64))
        entry = self._record(case.id, inputs=[{"name": "guide.png", "kind": "image", "slot": "inputs",
                                               "path": f"smoke-artifacts/{artifacts_mod.case_key(case.id)}/inputs/guide.png",
                                               "role": "The guide it had to follow"}])
        refs = review_mod.reference_images(case, entry, ledger_file=self.ledger_file,
                                           fixture_paths=self.made)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0][0], kept / "guide.png")
        self.assertEqual(refs[0][1], "the guide it had to follow.")

    def test_fixture_fallback_for_entries_without_inputs(self):
        case = self.cases["workflow:qwen-int8-edit"]
        entry = self._record(case.id)
        self.assertNotIn("inputs", entry)
        refs = review_mod.reference_images(case, entry, ledger_file=self.ledger_file,
                                           fixture_paths=self.made)
        # The fallback rebuilds the fixture the case feeds — the card
        # at its working size (issue #694) — under the card's words.
        self.assertEqual([(p.name, d) for p, d in refs], [("card-1024.png", "the test card.")])

    # -- whole phases against a fake asker
    def test_all_yes_records_a_pass_and_no_flag(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        seen = {}

        def ask(picture, prompt):
            seen["picture"], seen["prompt"] = picture, prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertFalse(outcome["results"][0]["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertEqual(entry["review"]["fingerprint"], entry["fingerprint"])
        self.assertEqual(entry["verdict"], "pass")  # the checkers' word stands
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])
        # one result and no references: the original picture is sent, unsheeted
        self.assertEqual(seen["picture"].name, "out.png")

    def test_a_no_flags_the_entry_under_the_reviews_name(self):
        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        seen = {}

        def ask(picture, prompt):
            seen["picture"], seen["prompt"] = picture, prompt
            return self.ONE_NO

        outcome = self._reviews(case.id, ask=ask)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["answers"]["looks_correct"], False)
        # the result and the card went up as one numbered sheet
        self.assertTrue(seen["picture"].name.endswith("-sheet.png"))
        self.assertIn("Attachment 2: the test card.", seen["prompt"])
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        note = notes[0]
        self.assertTrue(note["flagged"])
        self.assertEqual(note["by"], "VL review")
        self.assertEqual(note["run"]["fingerprint"], entry["fingerprint"])
        self.assertIn("circle is still blue", note["text"])
        # and the coverage counts split the flag out as the review's
        cov = coverage_mod.coverage(ledger_mod.load(self.ledger_file),
                                    notes_mod.load(self.notes_file))
        self.assertEqual(cov["vl_flagged"], 1)
        self.assertEqual(cov["flagged"], 1)
        self.assertIn("Flagged by the VL review: 1", coverage_mod.render_text(cov))

    def test_encode_safe_streams_lets_a_cp1252_console_print_model_prose(self):
        """The reference PC's console is cp1252, which has no arrow: a
        bare print of model prose raises UnicodeEncodeError there. After
        the CLI's stream guard, the same print lands as an escape."""
        import io
        import sys
        from unittest import mock

        raw = io.BytesIO()
        console = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", console):
            with self.assertRaises(UnicodeEncodeError):
                print("the circle → stayed blue", flush=True)
            cli_mod._encode_safe_streams()
            print("the circle → stayed blue", flush=True)  # must not raise
        self.assertIn(rb"the circle \u2192 stayed blue", raw.getvalue())

    def test_review_phase_survives_unencodable_prose_on_a_cp1252_console(self):
        """The live failure of 2026-12-08: a review whose explanation
        held an arrow crashed the progress print on the laptop's cp1252
        console after the review was recorded, and the job exited 1
        over the printing. With the stream guard in place the phase
        completes, the review is on the entry, and the outcome the
        exit code is built from is the review's own."""
        import io
        import sys
        from unittest import mock

        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        reply = ("1. Yes\n2. No\n3. Yes\n"
                 "The requested change was not made: the circle → stayed blue.")
        raw = io.BytesIO()
        console = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", console):
            cli_mod._encode_safe_streams()
            outcome = review_mod.run_reviews(
                [case], client=object(), ledger_file=self.ledger_file,
                notes_file=self.notes_file, progress=print,
                scratch_base=self.base / "run", ask=lambda p, t: reply)
            console.flush()
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "fail")
        self.assertIn(rb"\u2192", raw.getvalue())

    def test_review_phase_guards_a_cp1252_console_itself(self):
        """Issue #809: the live failure in the watch's log — a review
        whose explanation held an arrow crashed on the laptop's cp1252
        console and the case was set aside for the session. The test
        above calls the CLI's stream guard by hand first; this one
        does not: the phase must guard the streams itself, because a
        caller (a resident watch started before the guard existed, or
        any non-CLI caller) may never have run the entry point. The
        explanation carries a battery of characters cp1252 cannot
        encode; the review completes, records, and flags."""
        import io
        import sys
        from unittest import mock

        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        reply = ("1. Yes\n2. No\n3. Yes\n"
                 "The circle → stayed blue: ↔ ✓ ★ ☃ 𝄞 all unmoved.")
        raw = io.BytesIO()
        console = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", console):
            outcome = review_mod.run_reviews(
                [case], client=object(), ledger_file=self.ledger_file,
                notes_file=self.notes_file, progress=print,
                scratch_base=self.base / "run", ask=lambda p, t: reply)
            console.flush()
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "fail")
        self.assertIn("→", entry["review"]["explanation"])
        self.assertIn(rb"\u2192", raw.getvalue())

    def test_a_bare_overall_no_is_a_failed_review_and_flags(self):
        """The shape the live model actually answers in when a result is
        bad: a bare overall "No." and then prose. No per-question split
        can be read, so the answers stay unread — but an overall No is
        a No, and the review fails and flags on its face."""
        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        reply = ("No.\n\nThe test did not successfully perform the requested work. "
                 "The result shows only a yellow circle on a green background; the "
                 "other shapes are gone.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertIsNone(entry["review"]["answers"])
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        self.assertIn("answered No overall", notes[0]["text"])
        self.assertIn("other shapes are gone", notes[0]["text"])

    def test_a_bare_overall_yes_is_not_a_pass(self):
        """Passing is earned in the asked form — three answers. A bare
        overall Yes with prose is recorded as failed to judge, and
        never flags."""
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        outcome = self._reviews(case.id, ask=lambda p, t: "Yes.\n\nEverything looks right.")
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])

    def test_unparseable_is_recorded_as_itself_and_never_flags(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        outcome = self._reviews(case.id, ask=lambda p, t: "The image is interesting.")
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "unparseable")
        self.assertIsNone(entry["review"]["answers"])
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])
        # an unparseable review still answers the owed-ness: no re-ask loop
        self.assertFalse(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    # The recorded hollow pass (issue #684), verbatim from the ledger:
    # the biome/art run of 2026-12-09 06:51, machine-failed as blank,
    # whose review answered all three questions Yes and explained
    # itself with the tail of the review prompt's own reply contract.
    HOLLOW_PASS = ("Final Answer: Yes, Yes, Yes — your three answers, "
                   "in the order the questions were asked.")
    BIOME_PROMPT = ("One seamless texture: a grassy meadow floor of dense green "
                    "grass blades and soft clover, top-down, filling the whole frame.")

    def test_the_recorded_hollow_pass_records_unparseable(self):
        """The recorded case itself: the run is the machine-failed
        blank, the reply is the recorded one, and the review must no
        longer stand as a pass — it records as failed to judge, its
        answers unread, the hollow text kept as the evidence, and it
        is not re-asked (a parsed verdict never is)."""
        case = self.cases["action:generate@biome/art"]
        self._record(case.id, verdict="fail",
                     request={"prompt": self.BIOME_PROMPT, "negative": None,
                              "seed": cases_mod.SEED, "size": [512, 512],
                              "workflow": "fake", "settings": {}, "models": []})
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return self.HOLLOW_PASS

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        self.assertEqual(len(seen), 1)  # a parsed pass is never re-asked
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        review = entry["review"]
        self.assertEqual(review["outcome"], "unparseable")
        self.assertIsNone(review["answers"])
        self.assertEqual(review["explanation"],
                         "your three answers, in the order the questions were asked.")
        self.assertIn("repeats the review prompt's own words", review["hollow"])
        self.assertEqual(entry["verdict"], "fail")  # the checkers' word stands
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])
        # the failed judgement still answers the owed-ness: no loop
        self.assertFalse(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    def test_a_content_bearing_pass_stands_clean(self):
        """A pass whose explanation accounts for the picture — it
        names what the run was asked to show and where it sits —
        stands as a pass, exactly as the silent contract pass does."""
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        reply = ("Final Answer: Yes, Yes, Yes\n"
                 "The potion bottle stands centred on the plain background, "
                 "the cork seated and the glass unbroken, with no smearing "
                 "at the edges.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertEqual(entry["review"]["answers"],
                         {"performed": True, "looks_correct": True, "clear": True})
        self.assertNotIn("hollow", entry["review"])
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])

    def test_a_pass_explanation_that_engages_nothing_is_hollow(self):
        """A pass explained only in the review's own meta-words —
        nothing the picture was asked to show, no place in the frame —
        is the same failure in other words: recorded as failed to
        judge, never as a clean pass."""
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        reply = "Final Answer: Yes, Yes, Yes\nEverything looks correct and clear."
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertIn("names nothing the picture was asked to show",
                      entry["review"]["hollow"])
        self.assertIsNone(entry["review"]["answers"])

    def test_the_recorded_hollow_pass_records_unparseable_for_audio(self):
        """The media extension (issue #923): the recorded hollow reply
        on an audio case is the same failure as on a still — the
        review failed to judge, its answers unread, the hollow text
        kept as the evidence, worded for what the model was shown
        (a drawing of the sound), and it is not re-asked."""
        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, verdict="unjudged", artifacts="sound")
        seen = []

        def ask(picture, prompt):
            seen.append(prompt)
            return self.HOLLOW_PASS

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        self.assertEqual(len(seen), 1)  # a parsed pass is never re-asked
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        review = entry["review"]
        self.assertEqual(review["outcome"], "unparseable")
        self.assertIsNone(review["answers"])
        self.assertEqual(review["explanation"],
                         "your three answers, in the order the questions were asked.")
        self.assertIn("repeats the review prompt's own words", review["hollow"])
        self.assertIn("describing what it was shown", review["hollow"])
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])
        # the failed judgement still answers the owed-ness: no loop
        self.assertFalse(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))

    def test_the_recorded_hollow_pass_records_unparseable_for_video(self):
        """The media extension on the video path: the review is asked
        over sampled frames of a real clip, and the recorded hollow
        reply records as failed to judge there too."""
        from depthdriver.clip import have_ffmpeg

        if not have_ffmpeg():
            self.skipTest("ffmpeg not installed")
        import subprocess

        from depthdriver.clip import ffmpeg_path

        case = self.cases["workflow:wan2.2-ti2v-5b"]
        self._record(case.id, verdict="unjudged", artifacts="video")
        kept = (self.base / "smoke-artifacts" / artifacts_mod.case_key(case.id)
                / "latest" / "out.mp4")
        subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc2=duration=2:size=128x128:rate=10",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(kept)], check=True)
        outcome = self._reviews(case.id, ask=lambda p, t: self.HOLLOW_PASS)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        review = entry["review"]
        self.assertEqual(review["outcome"], "unparseable")
        self.assertIsNone(review["answers"])
        self.assertIn("describing what it was shown", review["hollow"])
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])

    def test_a_pass_explanation_that_engages_nothing_is_hollow_for_audio(self):
        """The second hollow shape on a media pass: an explanation in
        the review's own meta-words names nothing the result was
        asked to show — the media wording of the same line a still
        records."""
        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, verdict="unjudged", artifacts="sound")
        reply = "Final Answer: Yes, Yes, Yes\nEverything looks correct and clear."
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertIn("names nothing the result was asked to show",
                      entry["review"]["hollow"])
        self.assertIsNone(entry["review"]["answers"])

    def test_a_content_bearing_pass_stands_clean_for_audio(self):
        """A media pass whose explanation accounts for what was
        shown — it names what the run was asked to produce and where
        it sits in the drawing — stands as a pass, exactly as the
        still's does."""
        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, verdict="unjudged", artifacts="sound",
                     request={"prompt": "A short wooden door creak, then a heavy "
                                        "thud and a settling rattle.",
                              "negative": None, "seed": cases_mod.SEED,
                              "size": [512, 512], "workflow": "fake",
                              "settings": {}, "models": []})
        reply = ("Final Answer: Yes, Yes, Yes\n"
                 "The creak sweeps up across the top of the frame, the thud "
                 "lands as one dense burst in the middle, and the rattle "
                 "trails off toward the bottom edge.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertEqual(entry["review"]["answers"],
                         {"performed": True, "looks_correct": True, "clear": True})
        self.assertNotIn("hollow", entry["review"])

    def test_a_content_bearing_pass_stands_clean_for_video(self):
        """The content-bearing shape on the video path: the
        explanation names what the clip was asked to show and where
        it sits in the sampled frames, and the pass stands."""
        from depthdriver.clip import have_ffmpeg

        if not have_ffmpeg():
            self.skipTest("ffmpeg not installed")
        import subprocess

        from depthdriver.clip import ffmpeg_path

        case = self.cases["workflow:wan2.2-ti2v-5b"]
        self._record(case.id, verdict="unjudged", artifacts="video",
                     request={"prompt": "A paper boat drifts across a still "
                                        "pond, turning slowly toward the camera.",
                              "negative": None, "seed": cases_mod.SEED,
                              "size": [512, 512], "workflow": "fake",
                              "settings": {}, "models": []})
        kept = (self.base / "smoke-artifacts" / artifacts_mod.case_key(case.id)
                / "latest" / "out.mp4")
        subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc2=duration=2:size=128x128:rate=10",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(kept)], check=True)
        reply = ("Final Answer: Yes, Yes, Yes\n"
                 "The boat is on the pond in every sampled frame, turning "
                 "slowly at the centre, its edges clean against the water "
                 "from the first frame to the last.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertNotIn("hollow", entry["review"])

    def test_hollow_pass_reason_media_wording(self):
        """The validator's media wording, directly: the same two
        hollow shapes a still records, in the words a media record
        carries — and an engaging explanation is clean in any kind."""
        vocab = review_mod._content_words({"request": {"prompt": self.BIOME_PROMPT}}, [])
        echo = review_mod.hollow_pass_reason(
            "your three answers, in the order the questions were asked.", set(), "video")
        self.assertIn("describing what it was shown", echo)
        self.assertEqual(
            review_mod.hollow_pass_reason(
                "Everything looks correct and clear.", vocab, "sound"),
            "the explanation names nothing the result was asked to show")
        self.assertIsNone(review_mod.hollow_pass_reason(
            "Panel 2 matches the card: the grass runs to every edge.", vocab, "video"))
        # the still's words are the default and stand unchanged
        self.assertIn("describing the picture", review_mod.hollow_pass_reason(
            "your three answers, in the order the questions were asked.", set()))

    def test_the_mesh_path_is_not_validated(self):
        """The boundary: the same hollow reply on a mesh case records
        exactly as it did before this change — the mesh review path
        is being rebuilt under #791, and this fix does not touch it."""
        case = self.cases["workflow:hunyuan-2.0-mv"]
        self._record(case.id, artifacts="mesh")
        outcome = self._reviews(case.id, ask=lambda p, t: self.HOLLOW_PASS)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertNotIn("hollow", entry["review"])

    def test_a_fail_is_not_validated(self):
        """The validation guards passes only: a No stands on its
        answer and flags, whatever its explanation does — un-flagging
        a bad result over a badly explained No would invert the
        failure this fix exists for."""
        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        reply = ("Final Answer: Yes, No, Yes\n"
                 "your three answers, in the order the questions were asked.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "fail")
        self.assertTrue(outcome["results"][0]["flagged"])
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertNotIn("hollow", entry["review"])

    def test_hollow_pass_reason_edges(self):
        """The validator's own edges, directly: silence is the
        contract's pass shape and is never hollow; with no content
        words to test against (a run that sent no prompt), engagement
        goes untested rather than failed — but the prompt's own words
        are hollow at any vocabulary."""
        vocab = review_mod._content_words({"request": {"prompt": self.BIOME_PROMPT}}, [])
        self.assertIsNone(review_mod.hollow_pass_reason("", vocab))
        self.assertIsNone(review_mod.hollow_pass_reason(
            "Everything looks correct and clear.", set()))
        self.assertIsNotNone(review_mod.hollow_pass_reason(
            "your three answers, in the order the questions were asked.", set()))
        self.assertIsNone(review_mod.hollow_pass_reason(
            "Panel 2 matches the card: the grass runs to every edge.", vocab))

    def test_force_re_reviews_a_reviewed_run(self):
        """A run carrying its review is not owed — until forced: re-asking
        after the review step itself changed is what --force is for, and
        the new review replaces the old on the same run."""
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        outcome = self._reviews(case.id, ask=lambda p, t: self.ONE_NO)
        self.assertEqual(outcome["results"][0]["outcome"], "not-owed")
        forced = review_mod.run_reviews([case], client=object(), ledger_file=self.ledger_file,
                                        notes_file=self.notes_file, progress=lambda s: None,
                                        scratch_base=self.base / "run3",
                                        ask=lambda p, t: self.ONE_NO, force=True)
        self.assertEqual(forced["results"][0]["outcome"], "fail")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "fail")

    def test_a_review_that_cannot_run_is_recorded_on_the_entry(self):
        """Issue #466: a review whose making fails — here the drawn
        sound's ffmpeg step, planted with the laptop's own error —
        leaves the failure on the case entry (the review was
        attempted, it failed, and why) instead of only in the log,
        while the case stays owed; a later review that runs clears
        the record by replacing it with itself."""
        from unittest import mock

        from depthdriver.clip import ClipError

        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, artifacts="sound")
        planted = ClipError("ffmpeg failed: Error opening output files: No such file or directory")
        with mock.patch.object(media_mod, "audio_picture", side_effect=planted):
            outcome = self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        self.assertEqual(outcome["results"][0]["outcome"], "error")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertNotIn("review", entry, entry)
        failure = entry.get("review_error") or {}
        self.assertEqual(failure.get("fingerprint"), entry["fingerprint"], entry)
        self.assertIn("Error opening output files",
                      " ".join(failure.get("problems") or []), entry)
        # the record is a trace, not a verdict: the case stays owed
        self.assertTrue(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))
        # and a review that does run supersedes the failure record
        outcome = self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        self.assertNotIn("review_error", entry, entry)

    def test_a_failed_to_judge_review_carries_the_contract(self):
        """Issue #812: a review that failed to judge records the review
        contract that failed it — the version is the record's own word
        for which review path produced it — and, under that same
        contract, the case is settled: no loop."""
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        outcome = self._reviews(case.id, ask=lambda p, t: "I cannot determine this from the image.")
        self.assertEqual(outcome["results"][0]["outcome"], "unparseable")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "unparseable")
        self.assertEqual(entry["review"]["contract"], review_mod.CONTRACT_VERSION)
        doc = ledger_mod.load(self.ledger_file)
        self.assertFalse(review_mod.review_owed(case, doc))
        self.assertFalse(review_mod.contract_returned(case, doc))

    def test_a_moved_contract_reopens_a_failed_to_judge_review_only(self):
        """Issue #812: when the review path's version moves — a fix to
        the prompt, the parse, the validations — a case whose review
        failed to judge under the old contract is owed a review the
        new path can judge. Genuine verdicts are not un-judged by the
        move: a pass still stands, and a fail still stands (a failed
        verdict is not a blockage and must not loop)."""
        from unittest import mock

        unjudged = self.cases["workflow:qwen-int8"]
        self._record(unjudged.id)
        self._reviews(unjudged.id, ask=lambda p, t: "I cannot determine this from the image.")
        passed = self.cases["workflow:qwen-int8-edit"]
        self._record(passed.id)
        self._reviews(passed.id, ask=lambda p, t: self.ALL_YES)
        failed = self.cases["workflow:sdxl"]
        self._record(failed.id)
        self._reviews(failed.id, ask=lambda p, t: self.ONE_NO)
        doc = ledger_mod.load(self.ledger_file)
        for case in (unjudged, passed, failed):
            self.assertFalse(review_mod.review_owed(case, doc), case.id)
        with mock.patch.object(review_mod, "CONTRACT_VERSION",
                               review_mod.CONTRACT_VERSION + 1):
            doc = ledger_mod.load(self.ledger_file)
            self.assertTrue(review_mod.review_owed(unjudged, doc))
            self.assertTrue(review_mod.contract_returned(unjudged, doc))
            self.assertFalse(review_mod.review_owed(passed, doc))
            self.assertFalse(review_mod.contract_returned(passed, doc))
            self.assertFalse(review_mod.review_owed(failed, doc))
            self.assertFalse(review_mod.contract_returned(failed, doc))

    def test_a_pre_version_failed_to_judge_review_reopens(self):
        """Issue #812: ledgers written before the contract version
        existed carry reviews with no version at all. A failed-to-judge
        one reads as older than any current contract — which is the
        truth — so the case is owed again under the current code; a
        pre-version verdict still stands."""
        case = self.cases["workflow:qwen-int8"]
        entry = self._record(case.id)
        review = {"at": "2026-12-07T10:05:00+00:00", "fingerprint": entry["fingerprint"],
                  "workflow": "qwen3-vl-int8", "model": "m.gguf",
                  "outcome": "unparseable", "answers": None, "explanation": ""}
        review_mod.record_review(case.id, review, self.ledger_file)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(case, doc))
        self.assertTrue(review_mod.contract_returned(case, doc))
        verdict = self.cases["workflow:qwen-int8-edit"]
        entry = self._record(verdict.id)
        review = {"at": "2026-12-07T10:05:00+00:00", "fingerprint": entry["fingerprint"],
                  "workflow": "qwen3-vl-int8", "model": "m.gguf",
                  "outcome": "fail",
                  "answers": {"performed": False, "looks_correct": True, "clear": True},
                  "explanation": "Nothing was drawn."}
        review_mod.record_review(verdict.id, review, self.ledger_file)
        doc = ledger_mod.load(self.ledger_file)
        self.assertFalse(review_mod.review_owed(verdict, doc))
        self.assertFalse(review_mod.contract_returned(verdict, doc))

    def test_a_review_error_carries_the_contract(self):
        """Issue #812: the review-that-could-not-run record names the
        contract too, so the failure's trace says which review path
        failed, not just that one did."""
        from unittest import mock

        from depthdriver.clip import ClipError

        case = self.cases["workflow:stable-audio-3"]
        self._record(case.id, artifacts="sound")
        planted = ClipError("ffmpeg failed: Error opening output files")
        with mock.patch.object(media_mod, "audio_picture", side_effect=planted):
            outcome = self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        self.assertEqual(outcome["results"][0]["outcome"], "error")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review_error"]["contract"], review_mod.CONTRACT_VERSION)

    def test_one_flag_per_failed_review(self):
        case = self.cases["workflow:qwen-int8"]
        entry = self._record(case.id)
        review = {"at": "2026-12-07T10:05:00+00:00", "fingerprint": entry["fingerprint"],
                  "workflow": "qwen3-vl-int8", "model": "m.gguf", "outcome": "fail",
                  "answers": {"performed": False, "looks_correct": True, "clear": True},
                  "explanation": "Nothing was drawn."}
        self.assertIsNotNone(review_mod.flag_review(case, entry, review, notes_file=self.notes_file))
        self.assertIsNone(review_mod.flag_review(case, entry, review, notes_file=self.notes_file))
        self.assertEqual(len(notes_mod.for_case(notes_mod.load(self.notes_file), case.id)), 1)

    def test_a_rerun_makes_the_review_owed_again_and_may_flag_again(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        self._reviews(case.id, ask=lambda p, t: self.ONE_NO)
        self.assertEqual(len(notes_mod.for_case(notes_mod.load(self.notes_file), case.id)), 1)
        # the case runs again (the fake runner): the new entry carries no
        # review — the old one left with the run it judged
        outcome = runner_mod.run_cases([case], client=self.fake, ledger_file=self.ledger_file,
                                       wait_s=0, progress=lambda s: None,
                                       scratch_base=self.base / "run2")
        self.assertEqual(outcome["results"][0]["verdict"], "pass", outcome)
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertNotIn("review", entry)
        self.assertTrue(review_mod.review_owed(case, ledger_mod.load(self.ledger_file)))
        self._reviews(case.id, ask=lambda p, t: self.ONE_NO)
        self.assertEqual(len(notes_mod.for_case(notes_mod.load(self.notes_file), case.id)), 2)

    # -- the watch's review seat
    def test_watch_reviews_and_sets_aside_a_broken_review(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        watcher = watch_mod.Watcher(self.fake, ledger_file=self.ledger_file,
                                    scratch_base=self.base / "watchrun",
                                    progress=lambda s: None,
                                    review_ask=lambda p, t: self.ALL_YES,
                                    remote_stamp=None)
        self.assertIn(case.id, [c.id for c in watcher.review_owed_cases()])
        self.assertTrue(watcher._run_one_review(case))
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "pass")
        # a review that cannot run is set aside, not retried in a hot loop
        self._record(case.id)
        broken = watch_mod.Watcher(self.fake, ledger_file=self.ledger_file,
                                   scratch_base=self.base / "watchrun2",
                                   progress=lambda s: None,
                                   review_ask=lambda p, t: (_ for _ in ()).throw(RuntimeError("no review workflow")),
                                   remote_stamp=None)
        self.assertFalse(broken._run_one_review(case))
        self.assertIn(case.id, broken.session_review_failed)
        self.assertNotIn(case.id, [c.id for c in broken.review_owed_cases()])

    def test_watch_review_survives_unencodable_prose_on_a_cp1252_console(self):
        """Issue #809 through the seat that actually crashed: the
        watch's own review step, printing with the real print onto a
        cp1252 console, with no stream guard applied by any entry
        point first. The review records and the case is NOT set aside
        as a review that could not run."""
        import io
        import sys
        from unittest import mock

        case = self.cases["workflow:qwen-int8-edit"]
        self._record(case.id)
        reply = ("1. Yes\n2. No\n3. Yes\n"
                 "The circle → stayed blue: ↔ ✓ ★ ☃ 𝄞 all unmoved.")
        watcher = watch_mod.Watcher(self.fake, ledger_file=self.ledger_file,
                                    scratch_base=self.base / "watchrun809",
                                    progress=print,
                                    review_ask=lambda p, t: reply,
                                    remote_stamp=None)
        raw = io.BytesIO()
        console = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", console):
            self.assertTrue(watcher._run_one_review(case))
            console.flush()
        self.assertNotIn(case.id, watcher.session_review_failed)
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["outcome"], "fail")
        self.assertIn(rb"\u2192", raw.getvalue())

    # -- the animation family's asks (issue #877)
    def _record_strips(self, case_id: str, *, names, request, inputs=()) -> dict:
        """A kept animation-family run on the ledger, in the runner's
        shape: the named pictures as its results, and — when given —
        the named strips as its recorded inputs (what a setup job
        made and fed forward). Each picture is a 256×64 strip of
        four square frames."""
        case = self.cases[case_id]
        key = artifacts_mod.case_key(case_id)
        entry = {"at": "2026-12-07T10:00:00+00:00", "machine": "testbox", "by": None,
                 "verdict": "pass", "fingerprint": case.fingerprint,
                 "problems": [], "measurements": {}, "notProven": [],
                 "profile": "profile-16gb", "vram_mib": None, "seconds": 1.0,
                 "request": request, "artifacts": [],
                 "fail_artifacts": [], "fail_at": None, "fail_request": None}

        def _refs(slot, names, role=None):
            folder = self.base / "smoke-artifacts" / key / slot
            folder.mkdir(parents=True, exist_ok=True)
            out = []
            for name in names:
                Image.new("RGBA", (256, 64), (200, 180, 160, 255)).save(folder / name)
                ref = {"name": name, "kind": "image", "slot": slot,
                       "path": f"smoke-artifacts/{key}/{slot}/{name}"}
                if role:
                    ref["role"] = role
                out.append(ref)
            return out

        entry["artifacts"] = _refs("latest", names)
        if inputs:
            entry["inputs"] = _refs("inputs", inputs,
                                    role="Made by a setup job, then fed to this action")
        ledger_mod.record(case_id, entry, self.ledger_file)
        return entry

    def test_strip_sheet_stacks_panels_whole_and_numbers_frames(self):
        # A strip keeps its native size in the stack (never fitted
        # into a square cell), a row of square frames is numbered
        # beneath it, and a panel that is not such a row gets no
        # numbers — only its caption band.
        strip = self.base / "down-sheet.png"
        Image.new("RGBA", (256, 64), (200, 180, 160, 255)).save(strip)
        plain = self.base / "plain.png"
        Image.new("RGB", (100, 80), (40, 40, 200)).save(plain)
        out = review_mod.build_strip_sheet(
            [strip, plain], self.base / "stack.png",
            captions=["RESULT — the down facing's strip", "RESULT"])
        with Image.open(out) as im:
            self.assertEqual(im.mode, "RGB")
            # width: the widest panel's own; height: strip 64 + its
            # number row 30 + caption 40, then plain 80 + caption 40
            self.assertEqual(im.size, (256, 64 + 30 + 40 + 80 + 40))

    def test_result_captions_name_the_animation_panels(self):
        self.assertEqual(review_mod._result_caption(Path("down_left-sheet.png")),
                         "RESULT — the down-left facing's strip of frames, "
                         "in order left to right")
        self.assertEqual(review_mod._result_caption(Path("subject-sheet-walk.png")),
                         "RESULT — the packed sheet of the 'walk' clip's frames, "
                         "in order left to right")
        self.assertEqual(review_mod._result_caption(Path("out.png")), "RESULT")

    def test_animate_review_asks_over_labelled_strips_at_full_width(self):
        case = self.cases["action:animate"]
        self._record_strips(
            case.id,
            names=["down-sheet.png", "left-sheet.png", "up-sheet.png"],
            request={"action": "animate", "args": {"clip": "walk"}, "prompt": None,
                     "negative": None, "seed": None, "size": None, "workflow": None,
                     "models": [], "settings": {}})
        seen = {}

        def ask(picture, prompt):
            # the sheet lives in the phase's scratch, which the phase
            # removes when it ends — read its size here, inside the ask
            with Image.open(picture) as im:
                seen["size"] = im.size
            seen["prompt"] = prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        # the ask is the strip stack: the strips at their own width,
        # each with its frame numbers and its naming caption
        self.assertEqual(seen["size"], (256, 3 * (64 + 30 + 40)))
        text = seen["prompt"]
        # the prompt slot says what produced the result — no stand-in
        self.assertIn("the animate action takes no prompt", text)
        self.assertIn("Blender rendered the 'walk' clip", text)
        self.assertNotIn(review_mod.NO_PROMPT, text)
        # and names every panel by its facing
        self.assertIn("Panel 1 is the down facing's strip of frames", text)
        self.assertIn("Panel 2 is the left facing's strip of frames", text)
        self.assertIn("Panel 3 is the up facing's strip of frames", text)

    def test_sheet_review_names_the_packed_sheet_and_its_source_strips(self):
        case = self.cases["action:sheet"]
        self._record_strips(
            case.id, names=["subject-sheet-walk.png"],
            request={"action": "sheet", "args": {}, "prompt": None, "negative": None,
                     "seed": None, "size": None, "workflow": None, "models": [],
                     "settings": {},
                     "setups": [{"action": "animate", "args": {"clip": "walk"},
                                 "prompt": None, "negative": None, "seed": None,
                                 "size": None, "workflow": None, "models": [],
                                 "settings": {}}]},
            inputs=["down-sheet.png", "left-sheet.png"])
        seen = {}

        def ask(picture, prompt):
            with Image.open(picture) as im:
                seen["size"] = im.size
            seen["prompt"] = prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertEqual(seen["size"], (256, 3 * (64 + 30 + 40)))
        text = seen["prompt"]
        self.assertIn("the sheet action takes no prompt", text)
        self.assertIn("packed the frames of the approved 'walk' clip", text)
        self.assertNotIn(review_mod.NO_PROMPT, text)
        self.assertIn("Panel 1 is the packed sheet of the 'walk' clip's frames", text)
        self.assertIn("Panel 2 is the down facing's strip of frames, in order "
                      "left to right, from the setup animate run", text)
        # the panel list names the references; the generic section
        # does not repeat the same recorded role for each of them
        self.assertNotIn("additional attached media", text)
        self.assertNotIn("fed to this action", text)

    def test_flatanim_review_reads_the_strip_against_its_scenario(self):
        """The flatanim case's review (issue #1074): the downsheet
        judge proves the packing — the count against the recorded
        spec, the cell geometry, a whole figure in every cell — and
        its declaration names what it does not prove, the drawing
        itself; until now that half went unread, the judge not
        standing in the reviewable set, so the case's scenario rode
        it judged by no one. The case is owed its review like the
        other generation results, and a recorded pass is read
        against its scenario end to end."""
        case = self.cases["action:flatanim"]
        self._record(case.id)
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(case, doc))
        seen = {}

        def ask(picture, prompt):
            seen["prompt"] = prompt
            return self.ALL_YES

        outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        self.assertIn(case.scenario, seen["prompt"])

    def test_a_no_on_an_animation_case_flags_with_the_defect_first(self):
        case = self.cases["action:animate"]
        self._record_strips(
            case.id, names=["down-sheet.png", "left-sheet.png"],
            request={"action": "animate", "args": {"clip": "walk"}, "prompt": None,
                     "negative": None, "seed": None, "size": None, "workflow": None,
                     "models": [], "settings": {}})
        reply = ("Final Answer: Yes, No, Yes\n"
                 "Panel 2, frame 3: the figure's head is missing; every frame "
                 "should show the whole figure.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        self.assertEqual(outcome["results"][0]["outcome"], "fail")
        self.assertTrue(outcome["results"][0]["flagged"])
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        text = notes[0]["text"]
        # the evidence leads; the answers follow, compactly; the
        # questions are nowhere recited
        self.assertLess(text.index("Why: Panel 2, frame 3"), text.index("Answers:"))
        self.assertIn("Answers: Performed Yes · Looks correct No · Clear of errors Yes", text)
        self.assertNotIn("Did the test successfully perform", text)
        self.assertNotIn("Does the result look correct?", text)

    # -- the flag text's shape (issue #877)
    def test_flag_text_leads_with_the_evidence(self):
        text = review_mod._flag_text(
            {"answers": {"performed": True, "looks_correct": False, "clear": True},
             "explanation": "Panel 1: the circle is still blue."})
        lines = text.splitlines()
        self.assertEqual(lines[0],
                         "VL review flagged this result — the reviewing model answered No.")
        self.assertEqual(lines[1], "Why: Panel 1: the circle is still blue.")
        self.assertEqual(lines[2],
                         "Answers: Performed Yes · Looks correct No · Clear of errors Yes")
        self.assertNotIn("Did the test successfully perform the requested work?", text)

    def test_flag_text_truncation_spends_the_limit_on_the_evidence(self):
        # A long explanation is trimmed to the store's limit — and
        # what survives is the verdict and the answers whole, with
        # the evidence cut, not the other way round.
        text = review_mod._flag_text(
            {"answers": {"performed": False, "looks_correct": False, "clear": True},
             "explanation": "defect " * 600})
        self.assertLessEqual(len(text), notes_mod.MAX_TEXT)
        self.assertTrue(text.startswith("VL review flagged this result"))
        self.assertIn("Answers: Performed No · Looks correct No · Clear of errors Yes", text)
        self.assertIn("…", text)

    def test_flag_text_without_a_split_keeps_its_shape(self):
        text = review_mod._flag_text({"answers": None, "explanation": "The body is wrong."})
        self.assertIn("answered No overall", text)
        self.assertIn("Why: The body is wrong.", text)
        self.assertNotIn("Answers:", text)

    # -- arbitration (issue #1236): a failed review's measurable
    # claims, settled against the measurements in the case's own
    # entry — the VL-miss ledger's opposite-sign class (entries
    # 32–37) as fixtures: the guide readings are entries 33/34's own
    # (guide_iou 0.9346, box IoU 0.9883), the noise pair entry 35's
    # (17.5 going in, 1.88 made).

    def _record_measured(self, case_id: str, measurements: dict, *, verdict: str = "pass") -> dict:
        entry = self._record(case_id, verdict=verdict)
        entry["measurements"] = measurements
        ledger_mod.record(case_id, entry, self.ledger_file)
        return entry

    def _failed_review(self, explanation: str) -> dict:
        return {"outcome": "fail",
                "answers": {"performed": False, "looks_correct": False, "clear": True},
                "explanation": explanation}

    def test_arbitration_guide_claim_refuted_by_the_measurements(self):
        case = self.cases["workflow:guide-redraw"]
        entry = {"measurements": {"guide_iou": 0.9346, "guide_box_iou": 0.9883,
                                  "guide_centroid_shift": 0.012}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The proportions are distorted and the silhouette is wrong. "
            "The left arm is raised instead of lowered."))
        self.assertEqual(block["state"], "contradicted")
        refuted = [c for c in block["claims"] if c["outcome"] == arbitrate_mod.REFUTED]
        self.assertEqual(len(refuted), 2)
        self.assertEqual(refuted[0]["measurements"]["guide_iou"], 0.9346)
        self.assertTrue(all(c["source"] == "vl" for c in block["claims"]))

    def test_arbitration_guide_claim_corroborated_below_the_judges_lines(self):
        case = self.cases["workflow:guide-redraw"]
        entry = {"measurements": {"guide_iou": 0.42, "guide_box_iou": 0.51,
                                  "guide_centroid_shift": 0.2}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The proportions are distorted — the figure does not keep its guide."))
        self.assertEqual(block["state"], "corroborated")
        self.assertEqual(block["claims"][0]["outcome"], arbitrate_mod.CORROBORATED)

    def test_arbitration_without_measurements_settles_nothing(self):
        case = self.cases["workflow:guide-redraw"]
        block = review_mod.arbitrate_review(case, {"measurements": {}}, self._failed_review(
            "The proportions are distorted."))
        self.assertEqual(block["state"], "unarbitrated")
        self.assertEqual(block["claims"][0]["outcome"], arbitrate_mod.INDETERMINATE)

    def test_arbitration_denoise_claim_against_the_noise_pair(self):
        case = self.cases["workflow:scunet-denoise"]
        entry = {"measurements": {"noise_before": 17.5, "noise_after": 1.88}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The denoise failed — the shapes are still grainy."))
        self.assertEqual(block["state"], "contradicted")
        self.assertEqual(block["claims"][0]["measurements"]["noise_after"], 1.88)
        entry = {"measurements": {"noise_before": 17.5, "noise_after": 12.4}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The output is still full of noise."))
        self.assertEqual(block["state"], "corroborated")

    def test_arbitration_wang_seam_claim_against_the_seam_score(self):
        case = self.cases["action:wang"]
        entry = {"measurements": {"action_seam_verdict": "ok", "action_seam_worst": 1.21}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The tileset is broken and misaligned, and the joins do not line up."))
        self.assertEqual(block["state"], "contradicted")
        self.assertEqual(block["claims"][0]["class"], "seam")

    def test_arbitration_mask_coverage_claim(self):
        case = self.cases["workflow:sam3-segment"]
        entry = {"measurements": {"coverage": 0.21, "width": 512, "height": 512}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The mask is empty — nothing was segmented."))
        self.assertEqual(block["state"], "contradicted")
        self.assertIn("21%", block["claims"][0]["reason"])

    def test_arbitration_picture_claims_can_split(self):
        case = self.cases["workflow:qwen-int8"]
        entry = {"measurements": {"brightness_std": 61.0, "elsewhere_share": 0.42,
                                  "saturation": 0.01}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The picture is blank and grayscale."))
        self.assertEqual(block["state"], "mixed")
        outcomes = {c["class"]: c["outcome"] for c in block["claims"]}
        self.assertEqual(outcomes["blank picture"], arbitrate_mod.REFUTED)
        self.assertEqual(outcomes["colour"], arbitrate_mod.CORROBORATED)

    def test_arbitration_names_a_claim_free_no_as_unarbitrated(self):
        case = self.cases["workflow:qwen-int8"]
        entry = {"measurements": {"brightness_std": 61.0, "elsewhere_share": 0.42,
                                  "saturation": 0.31}}
        block = review_mod.arbitrate_review(case, entry, self._failed_review(
            "The circle is still blue — the requested change was not made."))
        self.assertEqual(block["state"], "unarbitrated")
        self.assertEqual(len(block["claims"]), 1)
        self.assertIsNone(block["claims"][0]["class"])
        self.assertEqual(block["claims"][0]["outcome"], arbitrate_mod.INDETERMINATE)

    def test_arbitration_only_speaks_on_a_failed_review(self):
        case = self.cases["workflow:guide-redraw"]
        entry = {"measurements": {"guide_iou": 0.42, "guide_box_iou": 0.51}}
        block = review_mod.arbitrate_review(
            case, entry, {"outcome": "pass", "explanation": "The proportions are distorted."})
        self.assertEqual(block, {"state": "unarbitrated", "claims": [], "flag_written": False})

    def test_a_contradicted_flag_still_flags_and_carries_its_measurements(self):
        # The flag stands — a person settles flags, not the
        # arbitration — but the record marks it contradicted and the
        # note carries the measurement beside the claim.
        case = self.cases["workflow:guide-redraw"]
        self._record_measured(case.id, {"guide_iou": 0.9346, "guide_box_iou": 0.9883,
                                        "guide_centroid_shift": 0.012})
        reply = ("Final Answer: No, No, Yes\n"
                 "The proportions are distorted and the silhouette does not match the guide.")
        outcome = self._reviews(case.id, ask=lambda p, t: reply)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        self.assertEqual(row["arbitration"], "contradicted")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        block = entry["review"]["arbitration"]
        self.assertEqual(block["state"], "contradicted")
        self.assertTrue(block["flag_written"])
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        self.assertIn("Why: The proportions are distorted", notes[0]["text"])
        self.assertIn("This flag is contradicted by the case's own measurements",
                      notes[0]["text"])
        self.assertIn("guide_iou 0.935", notes[0]["text"])

    def test_an_unmeasured_claim_flags_as_before_with_the_block_on_record(self):
        case = self.cases["workflow:qwen-int8"]
        self._record_measured(case.id, {"brightness_std": 61.0, "elsewhere_share": 0.42,
                                        "saturation": 0.31})
        outcome = self._reviews(case.id, ask=lambda p, t: self.ONE_NO)
        row = outcome["results"][0]
        self.assertTrue(row["flagged"])
        self.assertEqual(row["arbitration"], "unarbitrated")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertEqual(entry["review"]["arbitration"]["state"], "unarbitrated")
        notes = notes_mod.for_case(notes_mod.load(self.notes_file), case.id)
        self.assertEqual(len(notes), 1)
        self.assertNotIn("contradicted by the case's own measurements", notes[0]["text"])

    def test_flag_text_carries_the_arbitration_beside_the_claim(self):
        review = {"answers": {"performed": False, "looks_correct": False, "clear": True},
                  "explanation": "The proportions are distorted.",
                  "arbitration": {"state": "contradicted", "flag_written": True, "claims": [
                      {"source": "vl", "class": "guide fidelity",
                       "text": "The proportions are distorted",
                       "outcome": arbitrate_mod.REFUTED,
                       "reason": "the guide checker measured the drawing keeping its guide",
                       "measurements": {"guide_iou": 0.9346, "guide_box_iou": 0.9883}}]}}
        text = review_mod._flag_text(review)
        self.assertIn("Why: The proportions are distorted.", text)
        self.assertIn("This flag is contradicted by the case's own measurements:", text)
        self.assertIn("guide_iou 0.935", text)

    def test_flag_text_spends_arbitration_before_the_evidence(self):
        review = {"answers": {"performed": False, "looks_correct": False, "clear": True},
                  "explanation": "defect " * 600,
                  "arbitration": {"state": "contradicted", "flag_written": True, "claims": [
                      {"source": "vl", "class": "guide fidelity", "text": "x",
                       "outcome": arbitrate_mod.REFUTED,
                       "reason": "the guide checker measured the drawing keeping its guide",
                       "measurements": {"guide_iou": 0.9346}}]}}
        text = review_mod._flag_text(review)
        self.assertLessEqual(len(text), notes_mod.MAX_TEXT)
        self.assertIn("Answers: Performed No · Looks correct No · Clear of errors Yes", text)

    # -- the envelope (issue #1236, entry 37's leg): the review
    # prompt must carry the run's prompt whole

    def test_envelope_problems_names_a_shortfall_and_passes_a_whole_one(self):
        case = self.cases["workflow:qwen-int8"]
        entry = self._record(case.id)
        whole = review_mod.assemble_prompt(case, entry, [], result_count=1)
        self.assertEqual(review_mod.envelope_problems(case, entry, whole), [])
        problems = review_mod.envelope_problems(case, entry, "The prompt was sent: (cut)")
        self.assertEqual(len(problems), 1)
        self.assertIn("envelope defect", problems[0])

    def test_a_judged_review_certifies_the_envelope_carried_the_prompt_whole(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        outcome = self._reviews(case.id, ask=lambda p, t: self.ALL_YES)
        self.assertEqual(outcome["results"][0]["outcome"], "pass")
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertTrue(entry["review"]["prompt_whole"])

    def test_a_truncated_envelope_is_a_defect_and_the_case_stays_owed(self):
        case = self.cases["workflow:qwen-int8"]
        self._record(case.id)
        asked = []

        def ask(picture, prompt):
            asked.append(prompt)
            return self.ALL_YES

        with mock.patch.object(review_mod, "assemble_prompt",
                               lambda case, entry, references, **kw: "a shortened envelope"):
            outcome = self._reviews(case.id, ask=ask)
        self.assertEqual(outcome["results"][0]["outcome"], "error")
        self.assertEqual(asked, [])  # no ask was made on the truncated envelope
        entry = ledger_mod.load(self.ledger_file)["cases"][case.id]
        self.assertNotIn("review", entry)
        self.assertIn("envelope defect", entry["review_error"]["problems"][0])
        doc = ledger_mod.load(self.ledger_file)
        self.assertTrue(review_mod.review_owed(case, doc))
        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), case.id), [])


class MediaTests(TempDirCase):
    """The pictures the review step makes of non-picture results
    (the smoke media module): clay renders of a known body, the frame-diff
    sampler's picking, the drawn sound of a tone and of silence."""

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)

    def _two_box_glb(self) -> Path:
        """A tall body with a smaller block stuck on its right side:
        asymmetric, so its views cannot all read the same."""
        import numpy as np

        from depthdriver.mesh import glb

        def box(cx, cy, cz, sx, sy, sz):
            x0, x1 = cx - sx / 2, cx + sx / 2
            y0, y1 = cy - sy / 2, cy + sy / 2
            z0, z1 = cz - sz / 2, cz + sz / 2
            v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                 (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
            f = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6), (0, 4, 1), (1, 4, 5),
                 (1, 5, 2), (2, 5, 6), (2, 6, 3), (3, 6, 7), (3, 7, 0), (0, 7, 4)]
            return v, f

        v1, f1 = box(0, 1.0, 0, 0.6, 2.0, 0.4)
        v2, f2 = box(0.55, 1.4, 0, 0.5, 0.5, 0.4)
        points = np.array(v1 + v2, dtype=np.float64)
        faces = np.array(f1 + [(a + 8, b + 8, c + 8) for a, b, c in f2], dtype=np.int64)
        return glb.write_glb(self.base / "body.glb", points, faces)

    def test_clay_views_of_a_known_body(self):
        import numpy as np

        views = media_mod.mesh_views(self._two_box_glb(), self.base / "views")
        self.assertEqual([c for _p, c in views],
                         ["the mesh from the front three-quarter",
                          "the mesh from the front", "the mesh from the left",
                          "the mesh from the back", "the mesh from above"])
        arrays = []
        for path, _c in views:
            with Image.open(path) as im:
                self.assertEqual(im.size, (768, 768))
                arrays.append(np.asarray(im.convert("L"), dtype=float))
            self.assertGreater(arrays[-1].std(), 1.0)  # a body, not a blank field
        # the asymmetric body reads differently from the front and the side
        self.assertGreater(float(np.abs(arrays[1] - arrays[2]).mean()), 1.0)

    def test_clay_views_of_an_unloadable_mesh_are_none(self):
        bad = self.base / "bad.glb"
        bad.write_bytes(b"this is not a glb")
        self.assertEqual(media_mod.mesh_views(bad, self.base / "views"), [])

    def test_pick_frames_drops_the_still_stretch(self):
        import numpy as np

        base = np.zeros((48, 48), dtype=np.float32)
        sigs = [base.copy() for _ in range(5)]
        for i in range(5, 12):
            s = base.copy()
            s[10:30, 5 + i:15 + i] = 200.0
            sigs.append(s)
        picked = media_mod.pick_frames(sigs, max_frames=12)
        # the four still duplicates after the first are dropped; every
        # moved frame is a survivor
        self.assertEqual(picked, [0, 5, 6, 7, 8, 9, 10, 11])

    def test_pick_frames_thins_evenly_and_keeps_the_ends(self):
        import numpy as np

        sigs = []
        for i in range(20):
            s = np.zeros((48, 48), dtype=np.float32)
            s[:, :i + 1] = 200.0
            sigs.append(s)
        picked = media_mod.pick_frames(sigs, max_frames=5)
        self.assertEqual(len(picked), 5)
        self.assertEqual(picked[0], 0)
        self.assertEqual(picked[-1], 19)
        gaps = [b - a for a, b in zip(picked, picked[1:])]
        self.assertLessEqual(max(gaps) - min(gaps), 1)

    def test_drawn_sound_shows_a_tone_and_flat_silence(self):
        import numpy as np

        tone = media_mod.audio_picture(_tone_wav(self.base / "tone.wav"),
                                       self.base / "tone.png")
        silent_wav = self.base / "silent.wav"
        import wave as wave_mod

        with wave_mod.open(str(silent_wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"\x00\x00" * 11025)
        silence = media_mod.audio_picture(silent_wav, self.base / "silence.png")
        for path in (tone, silence):
            with Image.open(path) as im:
                self.assertEqual(im.size, (1024, 640))
        with Image.open(tone) as im:
            tone_arr = np.asarray(im.convert("L"), dtype=float)
        with Image.open(silence) as im:
            sil_arr = np.asarray(im.convert("L"), dtype=float)
        # the waveform band (rows 52..300): the tone fills it, the
        # silence leaves it flat — the gross fault the picture exists
        # to show
        self.assertGreater(tone_arr[52:300].std(), sil_arr[52:300].std() + 5)
        # and the spectrogram band: absolute levels, so the tone draws
        # its pitch dark somewhere while the silence stays white
        # throughout — a low tone on a full-range axis is a thin band,
        # so this reads the darkest pixel, not the band's mean
        self.assertLess(tone_arr[348:612].min(), 128)
        self.assertEqual(sil_arr[348:612].min(), 255)

    def test_waveform_frac_is_a_decibel_scale_against_full_scale(self):
        # 0 dB fills the half band, the -60 dB floor sits on the centre
        # line, silence is exactly on it, and the scale is absolute:
        # the same amplitude reads the same whatever file it sits in
        frac = media_mod._waveform_frac
        self.assertEqual(frac(0.0), 0.0)
        self.assertEqual(frac(1.0), 1.0)
        self.assertEqual(frac(-1.0), -1.0)
        self.assertAlmostEqual(frac(10 ** (-30.0 / 20.0)), 0.5)
        self.assertAlmostEqual(frac(-(10 ** (-30.0 / 20.0))), -0.5)
        self.assertEqual(frac(1e-4), 0.0)  # -80 dB: below the floor

    def test_drawn_sound_shows_a_quiet_sustained_pad_as_sustained(self):
        """Issue #636: the ace-step artifact's shape — 25 s of quiet
        sustained pad (per-second RMS -31..-37 dBFS, two louder
        seconds) and a 5 s silent tail. On the old linear scale the
        pad drew at ~4% of the half height and the VL review twice
        failed the file as 'two brief bursts, then silence'; on the
        decibel scale the pad must stand visibly sustained while the
        true-silence tail still draws exactly flat."""
        import math
        import wave as wave_mod

        import numpy as np

        rate = 22050
        samples = np.zeros(rate * 30)
        for sec in range(25):
            t = np.arange(rate) / rate
            swell = 0.75 + 0.25 * math.sin(2 * math.pi * sec / 4.0)
            tone = (np.sin(2 * np.pi * 110 * (t + sec))
                    + 0.6 * np.sin(2 * np.pi * 165 * (t + sec)))
            amp = 0.42 if sec in (7, 18) else 0.055 * swell
            samples[sec * rate:(sec + 1) * rate] = amp * tone / 1.6
        specimen = self.base / "specimen.wav"
        with wave_mod.open(str(specimen), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes())
        picture = media_mod.audio_picture(specimen, self.base / "specimen.png")
        with Image.open(picture) as im:
            arr = np.asarray(im.convert("RGB"), dtype=int)
        # per-column excursion of the waveform's blue in its band
        band = arr[52:300, 16:1008]
        is_blue = np.all(np.abs(band - np.array([30, 60, 140])) < 12, axis=2)
        mid = band.shape[0] / 2.0
        excursion = np.zeros(band.shape[1])
        for x in range(band.shape[1]):
            ys = np.nonzero(is_blue[:, x])[0]
            if len(ys):
                excursion[x] = np.abs(ys - mid).max()
        per_sec = band.shape[1] / 30.0
        sustained = excursion[int(per_sec):int(25 * per_sec)]
        tail = excursion[int(26 * per_sec):]
        # the pad stands: its median column reaches past a quarter of
        # the half height (the linear drawing managed ~4%)
        self.assertGreater(np.median(sustained), mid / 4.0)
        # and the silent tail is still exactly flat — the gross fault
        # the picture exists to show survives the rescale
        self.assertEqual(tail.max(), 0.0)

    def test_drawn_sound_still_pins_a_clipped_block_to_its_rails(self):
        """The other gross fault survives the decibel scale: a
        full-scale clipped block reaches the waveform band's edges."""
        import wave as wave_mod

        import numpy as np

        rate = 22050
        clipped = self.base / "clipped.wav"
        with wave_mod.open(str(clipped), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(
                (32767 if i % 2 else -32768).to_bytes(2, "little", signed=True)
                for i in range(rate // 2)))
        picture = media_mod.audio_picture(clipped, self.base / "clipped.png")
        with Image.open(picture) as im:
            arr = np.asarray(im.convert("RGB"), dtype=int)
        band = arr[52:300, 16:1008]
        is_blue = np.all(np.abs(band - np.array([30, 60, 140])) < 12, axis=2)
        mid = band.shape[0] / 2.0
        excursion = np.zeros(band.shape[1])
        for x in range(band.shape[1]):
            ys = np.nonzero(is_blue[:, x])[0]
            if len(ys):
                excursion[x] = np.abs(ys - mid).max()
        self.assertGreater(excursion.max(), mid * 0.95)

    def test_video_frames_sample_a_moving_clip(self):
        from depthdriver.clip import ffmpeg_path, have_ffmpeg

        if not have_ffmpeg():
            self.skipTest("ffmpeg not installed")
        import subprocess

        clip = self.base / "clip.mp4"
        subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc2=duration=2:size=128x128:rate=10",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)], check=True)
        frames = media_mod.video_frames(clip, self.base / "frames")
        self.assertGreaterEqual(len(frames), 2)
        self.assertLessEqual(len(frames), 6)
        for path, caption in frames:
            self.assertTrue(path.is_file())
            self.assertIn("seconds into the clip", caption)
        self.assertIn("0.0 seconds", frames[0][1])

    def test_the_sound_conversion_is_written_to_a_temp_folder(self):
        """Issue #466: the sound conversion's ffmpeg output lands in a
        system temp folder — ffmpeg's writes into the review's own
        tree are what failed on the laptop — and the samples are read
        back from there."""
        import tempfile as tempfile_mod
        from unittest import mock

        from depthdriver import clip as clip_mod

        seen = {}

        def fake_run(args):
            target = Path(args[-1])
            seen["target"] = target
            _tone_wav(target)

        with mock.patch.object(clip_mod, "have_ffmpeg", return_value=True), \
                mock.patch.object(clip_mod, "run", side_effect=fake_run):
            samples, rate = media_mod.decode_audio(_tone_wav(self.base / "tone.wav"))
        self.assertGreater(len(samples), 0)
        self.assertEqual(rate, 22050)
        target = seen["target"]
        self.assertIn("dd-smoke-sound-", target.parent.name)
        self.assertIn(Path(tempfile_mod.gettempdir()), target.parents)
        self.assertFalse(target.exists())  # the temp folder is cleaned up

    def test_video_frames_are_copied_out_of_the_temp_stage(self):
        """Issue #466: ffmpeg extracts the frames into a temp folder
        and Python copies the picked ones into the caller's folder —
        the returned files live there, not in the stage that is about
        to be cleaned up."""
        from unittest import mock

        from depthdriver import clip as clip_mod
        from depthdriver.clip import edit as clip_edit

        clip = self.base / "clip.mp4"
        clip.write_bytes(b"\x00" * 64)
        staged = {}

        def fake_frames(src, out_dir, every=0.0):
            staged["dir"] = Path(out_dir)
            names = []
            for n in range(3):
                p = Path(out_dir) / f"frame-{n:04d}.png"
                Image.new("RGB", (32, 32), (40 + n * 60, 0, 0)).save(p)
                names.append(p.name)
            return names

        with mock.patch.object(clip_mod, "probe", return_value={"format": {"duration": 1.0}}), \
                mock.patch.object(clip_edit, "frames", side_effect=fake_frames):
            frames = media_mod.video_frames(clip, self.base / "frames")
        self.assertTrue(frames)
        self.assertNotEqual(staged["dir"], self.base / "frames")
        self.assertIn("dd-smoke-frames-", staged["dir"].name)
        for path, _caption in frames:
            self.assertEqual(path.parent, self.base / "frames")
            self.assertTrue(path.is_file())


class LedgerForwardCompatTests(TempDirCase):
    """Forward-compatible ledger reads (issue #1517): the watcher
    advances on its own clock, a deployed reader on a human's, so a
    schema addition lands in the ledger before an older reader's
    schema knows its name. The older reader must degrade — read what
    it knows, name the rest, keep it untouched — never refuse the
    whole document the way the pre-generations studio did."""

    def setUp(self):
        super().setUp()
        self.file = Path(self.td.name) / "smoke.json"

    def _write_ahead(self, **over):
        """A ledger as a newer build writes it: the sections this
        build knows, plus one it does not."""
        doc = {"schema": ledger_mod.SCHEMA, "cases": {},
               "future_section": [{"kept": "live accounting"}]}
        doc.update(over)
        self.file.write_text(json.dumps(doc), encoding="utf-8")
        return doc

    def test_a_newer_ledgers_unknown_section_is_named_not_refused(self):
        self._write_ahead()
        doc = ledger_mod.load(self.file)
        self.assertEqual(doc["cases"], {})
        self.assertEqual(ledger_mod.unknown_sections(doc), ["future_section"])
        # The foreign section is the newer build's live data: the
        # load keeps it, exactly as written.
        self.assertEqual(doc["future_section"], [{"kept": "live accounting"}])

    def test_a_current_ledger_has_no_unknown_sections(self):
        self._write_ahead()
        doc = ledger_mod.load(self.file)
        known_only = {k: v for k, v in doc.items() if k != "future_section"}
        self.assertEqual(ledger_mod.unknown_sections(known_only), [])

    def test_an_older_builds_write_keeps_the_newer_section(self):
        self._write_ahead()
        case = next(c for c in cases_mod.derive_cases()
                    if c.id == "workflow:klein-base-4b")
        entry = {"at": "2026-12-11T00:00:00-06:00", "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 1.0,
                 "vram_mib": 1, "fingerprint": case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": [],
                 "request": None}
        ledger_mod.record(case.id, entry, self.file)
        saved = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual(saved["future_section"], [{"kept": "live accounting"}])
        self.assertIn(case.id, saved["cases"])

    def test_damage_in_a_known_section_still_refuses_the_load(self):
        self._write_ahead(cases={"workflow:x": {"verdict": "sideways"}})
        with self.assertRaises(ValueError):
            ledger_mod.load(self.file)

    def test_a_bad_entry_is_still_refused_at_the_write(self):
        self._write_ahead()
        with self.assertRaises(ValueError):
            ledger_mod.record("workflow:x", {"verdict": "sideways"}, self.file)


if __name__ == "__main__":
    unittest.main()
