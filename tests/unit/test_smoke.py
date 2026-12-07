"""The live smoke system, offline: case derivation from the catalogs, the
verdicts (including the founding failure — a saturation-0 picture must fail),
the ledger, staleness and coverage, the model-aware scheduling, and whole
case runs against a fake ComfyUI in the studio tests' style. No test here
touches a real server; the live runs are Vira's `dd smoke` sweeps."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.smoke import artifacts as artifacts_mod
from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import coverage as coverage_mod
from depthdriver.smoke import fixtures, ledger as ledger_mod
from depthdriver.smoke import runner as runner_mod
from depthdriver.smoke import schedule as schedule_mod
from depthdriver.smoke import verdicts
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


class FakeComfy:
    """A ComfyUI that answers at once: uploads pass through, every run saves a
    vivid checkerboard at the size the graph asked for (a real .glb for mesh
    saves), the queue is always empty and the card always half free."""

    def __init__(self, mesh_path: Path):
        self.queued: list[dict] = []
        self.uploaded: list[str] = []
        self.runs = 0
        self._size = (64, 64)
        self._mesh_path = mesh_path

    def upload(self, path):
        self.uploaded.append(Path(path).name)
        return Path(path).name

    def queue(self, graph):
        self.queued.append(graph)
        for node in graph.values():
            ins = node.get("inputs") or {}
            if isinstance(ins.get("width"), int) and isinstance(ins.get("height"), int):
                self._size = (ins["width"], ins["height"])
                break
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
        path = folder / f"fake-{self.runs}.png"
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

    def test_declared_size_and_skip(self):
        self.assertEqual(self.by_id["workflow:tile-seamless"].run["size"], (256, 256))
        self.assertTrue(self.by_id["workflow:qwen-bf16"].skip)

    def test_native_pool_size(self):
        self.assertEqual(self.by_id["workflow:sdxl"].run["size"], (1024, 1024))

    def test_action_cases_and_their_bases(self):
        for action in ("generate", "icon", "tile", "wang", "body", "smooth"):
            self.assertIn(f"action:{action}", self.by_id, action)
        tile = self.by_id["action:tile"]
        self.assertEqual(tile.base, "qwen_image_2.1_int8_convrot.safetensors")
        self.assertEqual(tile.workflows, ("tile-seamless",))
        # generate's family spans several base models: unknown, not guessed.
        self.assertIsNone(self.by_id["action:generate"].base)
        self.assertEqual(self.by_id["workflow:klein-base-4b"].base,
                         "flux-2-klein-base-4b-fp8.safetensors")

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


class VerdictTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)

    def tearDown(self):
        self.td.cleanup()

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

    def test_mesh_verdicts(self):
        made = fixtures.build(self.dir / "fx")
        got = verdicts.judge_mesh(made["mesh"])
        self.assertEqual(got["verdict"], "pass", got)
        self.assertGreater(got["measurements"]["verts"], 0)
        self.assertEqual(verdicts.judge_mesh(self.dir / "nope.glb")["verdict"], "fail")

    def test_review_and_audio_verdicts(self):
        self.assertEqual(verdicts.judge_review("")["verdict"], "fail")
        self.assertEqual(verdicts.judge_review("a red square on green")["verdict"], "pass")
        small = self.dir / "a.wav"
        small.write_bytes(b"x" * 100)
        self.assertEqual(verdicts.judge_audio(small)["verdict"], "fail")
        big = self.dir / "b.wav"
        big.write_bytes(b"x" * 4096)
        self.assertEqual(verdicts.judge_audio(big)["verdict"], "unjudged")


class LedgerCoverageTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.file = Path(self.td.name) / "smoke.json"
        self.cases = cases_mod.derive_cases()
        self.case = next(c for c in self.cases if c.id == "workflow:klein-base-4b")

    def tearDown(self):
        self.td.cleanup()

    def _entry(self, case, verdict="pass"):
        return {"at": "2026-12-07T00:00:00-06:00", "machine": "testbox", "profile": "rtx3080-16gb",
                "verdict": verdict, "seconds": 12.5, "vram_mib": 8000,
                "fingerprint": case.fingerprint, "measurements": {}, "problems": [], "notProven": []}

    def test_record_and_load_roundtrip(self):
        ledger_mod.record(self.case.id, self._entry(self.case), self.file)
        doc = ledger_mod.load(self.file)
        self.assertEqual(doc["schema"], ledger_mod.SCHEMA)
        self.assertEqual(doc["cases"][self.case.id]["verdict"], "pass")
        json.loads(self.file.read_text(encoding="utf-8"))  # the file on disk is whole JSON

    def test_states_never_stale_fresh(self):
        doc = {"schema": ledger_mod.SCHEMA, "cases": {}}
        self.assertEqual(coverage_mod.case_state(self.case, doc), "never")
        doc["cases"][self.case.id] = self._entry(self.case)
        self.assertEqual(coverage_mod.case_state(self.case, doc), "pass")
        doc["cases"][self.case.id] = {**self._entry(self.case), "fingerprint": "changed"}
        self.assertEqual(coverage_mod.case_state(self.case, doc), "stale")
        skipped = next(c for c in self.cases if c.skip)
        self.assertEqual(coverage_mod.case_state(skipped, doc), "skipped")

    def test_coverage_rows_and_counts(self):
        doc = {"schema": ledger_mod.SCHEMA, "cases": {self.case.id: self._entry(self.case)}}
        cov = coverage_mod.coverage(doc)
        row = next(r for r in cov["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass")
        model = next(m for m in cov["models"] if m["file"] == "flux-2-klein-base-4b-fp8.safetensors")
        self.assertEqual(model["state"], "pass")
        self.assertEqual(cov["cases"][self.case.id], "pass")
        text = coverage_mod.render_text(cov, {c.id: c.skip for c in self.cases if c.skip})
        self.assertIn("klein-base-4b", text)
        self.assertIn("Covered:", text)

    def test_missing_workflows_have_no_case(self):
        cov = coverage_mod.coverage({"schema": ledger_mod.SCHEMA, "cases": {}})
        row = next(r for r in cov["workflows"] if r["id"] == "frames-2d")
        self.assertEqual(row["state"], "missing")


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
        entry = {"fingerprint": self.case.fingerprint, "verdict": "pass"}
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


class RunnerFakeTests(unittest.TestCase):
    """Whole cases through the runner against the fake: the ledger gains real
    entries, VRAM is recorded from the poll, and the founding path — the tile
    action — passes on a seamless, saturated fake tile."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.base = Path(self.td.name)
        made = fixtures.build(self.base / "fx")
        self.fake = FakeComfy(made["mesh"])
        self.ledger_file = self.base / "smoke.json"
        self.cases = {c.id: c for c in cases_mod.derive_cases()}

    def tearDown(self):
        self.td.cleanup()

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

    def test_tile_action_case_passes(self):
        outcome = self._run("action:tile")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_wang_action_case_passes(self):
        outcome = self._run("action:wang")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)

    def test_skipped_case_is_reported_not_recorded(self):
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

    def test_tile_action_keeps_its_tile(self):
        outcome = self._run("action:tile")
        row = outcome["results"][0]
        self.assertEqual(row["verdict"], "pass", row)
        self.assertTrue(row["artifacts"], row)
        self.assertTrue((self.base / row["artifacts"][0]["path"]).is_file())


class ArtifactTests(unittest.TestCase):
    """The kept store's retention rule: latest is replaced by every run that
    made something; a failing run's outputs are kept until a pass supersedes
    them; a run that made nothing replaces nothing."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.ledger_file = self.dir / "smoke.json"
        self.src = self.dir / "src"
        self.src.mkdir()

    def tearDown(self):
        self.td.cleanup()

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


if __name__ == "__main__":
    unittest.main()
