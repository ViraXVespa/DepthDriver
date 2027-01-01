"""The substitution seam (issue #1808): registered execution backends
behind the run path — the capability derivation and its planning-time
refusals, the agent route's session round trip, execution as a job of
record with register-back carrying the step record, and the
[generation] declaration at project setup. No ComfyUI anywhere: the
local route's own behaviour is covered by the run driver's existing
tests, and the scripted backend here stands in the registry the way
a future route would."""
import io
import json
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from PIL import Image

from tests.helpers import GameCase, LoadedGameCase, TempDirCase

from depthdriver.cli.main import main
from depthdriver.core.store import Layout, Store
from depthdriver.drivers import backends as B
from depthdriver.drivers import execute
from depthdriver.drivers import run as R


def _png(path: Path, size=(16, 16), colour=(200, 40, 30)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)
    return path


class Capabilities(LoadedGameCase):
    def test_a_still_asks_text_to_image(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        self.assertEqual(B.required_capabilities(p), ["text-to-image"])

    def test_an_edit_with_two_pictures_asks_edit_and_multi_reference(self):
        a, b = _png(self.root / "a.png"), _png(self.root / "b.png")
        p = R.plan(self.game, "edit", type_id="coin", step="art", images=[a, b], seed=1)
        self.assertEqual(B.required_capabilities(p), ["image-edit", "multi-reference"])

    def test_a_video_with_one_picture_asks_image_to_video(self):
        p = R.plan(self.game, "video", type_id="hero", step="animation",
                   images=[_png(self.root / "a.png")], seed=1)
        self.assertEqual(B.required_capabilities(p), ["image-to-video"])

    def test_a_video_with_two_pictures_asks_first_last_frame(self):
        # No saved workflow takes two pictures yet (the first/last-frame
        # workflows are Build-list items), so no real plan can carry the
        # case: the derivation is a pure function of the plan's shape,
        # and it must already be right for the day one lands — the
        # planning-time refusal is what names the gap until then.
        class StubPlan:
            workflow = {"kind": "video"}
            uploads = [Path("first.png"), Path("last.png")]
            refs_used = []

        self.assertEqual(B.required_capabilities(StubPlan()),
                         ["image-to-video", "first-last-frame"])


    def test_an_unknown_backend_names_the_registered_routes(self):
        with self.assertRaises(B.BackendError) as caught:
            B.get("carrier-pigeon")
        self.assertIn("comfyui", str(caught.exception))
        self.assertIn("agent", str(caught.exception))


class Declaration(LoadedGameCase):
    def test_no_declaration_takes_the_local_route(self):
        self.assertIsInstance(B.for_game(self.game), B.ComfyBackend)
        self.assertIsInstance(B.for_game(self.game, "agent"), B.AgentBackend)

    def test_the_games_declaration_builds_its_agent_backend(self):
        self.game.config["generation"] = {
            "backend": "agent",
            "agent": {"tool": "test-tools", "capabilities": ["text-to-image"]}}
        backend = B.for_game(self.game)
        self.assertIsInstance(backend, B.AgentBackend)
        self.assertEqual(backend.tool, "test-tools")
        self.assertEqual(backend.capabilities, frozenset({"text-to-image"}))

    def test_a_capability_outside_the_vocabulary_is_refused(self):
        self.game.config["generation"] = {
            "agent": {"capabilities": ["text-to-image", "teleportation"]}}
        with self.assertRaises(B.BackendError) as caught:
            B.for_game(self.game, "agent")
        self.assertIn("teleportation", str(caught.exception))

    def test_the_config_schema_accepts_a_generation_section(self):
        text = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            text + '\n[generation]\nbackend = "agent"\n\n[generation.agent]\n'
                   'tool = "test-tools"\ncapabilities = ["text-to-image", "audio"]\n',
            encoding="utf-8")
        from depthdriver.config.load import load_game
        game = load_game(self.root)
        self.assertEqual([p for p in game.problems if "generation" in p], [])
        self.assertEqual(game.generation["agent"]["tool"], "test-tools")

    def test_the_config_schema_refuses_a_word_outside_the_vocabulary(self):
        text = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            text + '\n[generation.agent]\ncapabilities = ["teleportation"]\n',
            encoding="utf-8")
        from depthdriver.config.load import load_game
        game = load_game(self.root)
        self.assertTrue(any("teleportation" in p for p in game.problems),
                        game.problems)


class PlanningRefusals(LoadedGameCase):
    def test_an_undeclared_agent_route_refuses_at_planning_time(self):
        with self.assertRaises(R.RunError) as caught:
            R.run(self.game, "still", backend=B.AgentBackend(), type_id="coin",
                  step="art", seed=1)
        words = str(caught.exception)
        self.assertIn("declares no agent-route capabilities", words)
        self.assertIn("text-to-image", words)

    def test_a_declared_route_missing_one_capability_names_it(self):
        backend = B.AgentBackend(capabilities=("image-edit",))
        a, b = _png(self.root / "a.png"), _png(self.root / "b.png")
        with self.assertRaises(R.RunError) as caught:
            R.run(self.game, "edit", backend=backend, type_id="coin", step="art",
                  images=[a, b], seed=1)
        self.assertIn("multi-reference", str(caught.exception))

    def test_a_backend_and_a_client_never_ride_together(self):
        with self.assertRaises(R.RunError):
            R.run(self.game, "still", backend=B.ComfyBackend(), client=object(),
                  type_id="coin", step="art", seed=1)


class AgentSession(LoadedGameCase):
    def _run_in_thread(self, backend, **kw):
        box = {}

        def go():
            try:
                box["plan"] = R.run(self.game, "still", backend=backend,
                                    timeout=30, **kw)
            except Exception as exc:  # surfaced by the test, not the thread
                box["error"] = exc

        thread = threading.Thread(target=go, daemon=True)
        thread.start()
        return thread, box

    def _wait_for_request(self, session_root: Path) -> Path:
        deadline = time.time() + 15
        while time.time() < deadline:
            for request in session_root.rglob(B.REQUEST_FILE):
                return request
            time.sleep(0.05)
        self.fail("the agent route never wrote its step request")

    def test_the_round_trip(self):
        session_root = self.root / "sessions"
        backend = B.AgentBackend(tool="declared-tool",
                                 capabilities=B.CAPABILITIES,
                                 session_root=session_root)
        expected = R.plan(self.game, "still", type_id="coin", step="art", seed=3)
        thread, box = self._run_in_thread(backend, type_id="coin", step="art", seed=3)
        request_path = self._wait_for_request(session_root)
        request = json.loads(request_path.read_text(encoding="utf-8"))
        self.assertEqual(request["schema"], "dd.step-request/1")
        self.assertEqual(request["kind"], expected.workflow["kind"])
        self.assertEqual(request["workflow"], expected.workflow["id"])
        self.assertEqual(request["type"], "coin")
        self.assertEqual(request["step"], "art")
        self.assertEqual(request["makes"], "pictures")
        self.assertTrue(request["prompt"])
        self.assertEqual(request["seed"], 3)
        made = _png(self.root / "made" / "coin.png", colour=(10, 120, 200))
        B.write_answer(request_path.parent, [made], tool="stub-image-tool",
                       cost="1 credit")
        thread.join(15)
        self.assertNotIn("error", box)
        plan = box["plan"]
        self.assertEqual(len(plan.saved), 1)
        self.assertEqual(plan.saved[0].parent, self.game.wip / "gen" / "coin-art")
        self.assertEqual(plan.dest, plan.saved[0])
        self.assertEqual(plan.provenance, {"tool": "stub-image-tool", "cost": "1 credit"})
        self.assertEqual(plan.saved[0].read_bytes(), made.read_bytes())

    def test_an_answer_caught_mid_write_is_waited_out(self):
        # Issue #2717: the poll's first sight of the answer is a file
        # a write has only begun — zero bytes, unparseable. That is
        # not an answer yet: the wait goes on, and the completed
        # write lands the run.
        session_root = self.root / "sessions"
        backend = B.AgentBackend(tool="declared-tool",
                                 capabilities=B.CAPABILITIES,
                                 session_root=session_root)
        thread, box = self._run_in_thread(backend, type_id="coin", step="art",
                                          seed=3)
        request_path = self._wait_for_request(session_root)
        made = _png(self.root / "made" / "coin.png", colour=(10, 120, 200))
        answer_path = request_path.parent / B.ANSWER_FILE
        answer_path.write_bytes(b"")

        def finish_the_write():
            time.sleep(0.6)
            answer_path.write_text(json.dumps(
                {"artifacts": [{"file": str(made)}],
                 "tool": "stub-image-tool"}), encoding="utf-8")

        writer = threading.Thread(target=finish_the_write, daemon=True)
        writer.start()
        thread.join(15)
        writer.join(15)
        self.assertNotIn("error", box)
        self.assertEqual(box["plan"].saved[0].read_bytes(), made.read_bytes())

    def test_an_answer_that_never_parses_ends_the_job_with_its_own_error(self):
        # The wait is bounded: an answer still unparseable at the
        # deadline ends the job, with the read's own error named —
        # not the no-answer timeout's words.
        session = self.root / "session"
        session.mkdir()
        plan = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        request = B.request_from_plan(plan, type_id="coin", step="art",
                                      subject=None)
        (session / B.REQUEST_FILE).write_text(json.dumps(request),
                                              encoding="utf-8")
        (session / B.ANSWER_FILE).write_bytes(b"")
        backend = B.AgentBackend(capabilities=B.CAPABILITIES)
        with self.assertRaises(B.BackendError) as caught:
            backend.execute(self.game, plan, kind="still", dest=None,
                            timeout=1, cancelled=None, replan=None,
                            emit=None, session_dir=session, request=request)
        self.assertIn("cannot be read", str(caught.exception))

    def test_an_answer_of_the_wrong_family_is_refused(self):
        session = self.root / "session"
        session.mkdir()
        plan = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        request = B.request_from_plan(plan, type_id="coin", step="art", subject=None)
        (session / B.REQUEST_FILE).write_text(json.dumps(request), encoding="utf-8")
        note = session / "note.txt"
        note.write_text("not a picture", encoding="utf-8")
        (session / B.ANSWER_FILE).write_text(
            json.dumps({"artifacts": [{"file": str(note)}]}), encoding="utf-8")
        backend = B.AgentBackend(capabilities=B.CAPABILITIES)
        with self.assertRaises(B.BackendError) as caught:
            backend.execute(self.game, plan, kind="still", dest=None, timeout=5,
                            cancelled=None, replan=None, emit=None,
                            session_dir=session, request=request)
        self.assertIn("makes pictures", str(caught.exception))

    def test_an_answer_naming_a_missing_file_is_refused(self):
        session = self.root / "session"
        session.mkdir()
        plan = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        request = B.request_from_plan(plan, type_id="coin", step="art", subject=None)
        (session / B.REQUEST_FILE).write_text(json.dumps(request), encoding="utf-8")
        (session / B.ANSWER_FILE).write_text(
            json.dumps({"artifacts": [{"file": str(session / "ghost.png")}]}),
            encoding="utf-8")
        backend = B.AgentBackend(capabilities=B.CAPABILITIES)
        with self.assertRaises(B.BackendError) as caught:
            backend.execute(self.game, plan, kind="still", dest=None, timeout=5,
                            cancelled=None, replan=None, emit=None,
                            session_dir=session, request=request)
        self.assertIn("not a file", str(caught.exception))

    def test_answering_a_folder_with_no_request_is_refused(self):
        with self.assertRaises(B.BackendError):
            B.write_answer(self.root / "nowhere", [_png(self.root / "x.png")])


class RefusalAnswer(AgentSession):
    """Issue #2715: a refusal is an answer. The answering side whose
    tools decline a request answers the refusal — kind and the
    route's own message — and the run ends with the refusal standing
    as structured panel-level state, not as a timeout or a malformed
    answer."""

    def _execute_with(self, session: Path, request: dict, timeout=5):
        plan = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        backend = B.AgentBackend(capabilities=B.CAPABILITIES)
        return backend.execute(self.game, plan, kind="still", dest=None,
                               timeout=timeout, cancelled=None, replan=None,
                               emit=None, session_dir=session, request=request)

    def _session_with_request(self, panel: str | None = None):
        session = self.root / "session"
        session.mkdir()
        plan = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        request = B.request_from_plan(plan, type_id="coin", step="art",
                                      subject=None)
        if panel:
            request["panel"] = panel
        (session / B.REQUEST_FILE).write_text(json.dumps(request),
                                              encoding="utf-8")
        return session, request

    def test_a_refusal_answer_ends_the_run_as_structured_state(self):
        session, request = self._session_with_request(panel="S26")
        B.refuse_answer(session, kind="integrity_check_failed",
                        message="The image request was blocked by a safety check.",
                        panel="S26")
        with self.assertRaises(B.RefusalError) as caught:
            self._execute_with(session, request)
        exc = caught.exception
        self.assertEqual(exc.panel, "S26")
        self.assertEqual(exc.kind, "integrity_check_failed")
        self.assertEqual(exc.message,
                         "The image request was blocked by a safety check.")
        self.assertEqual(exc.record,
                         {"panel": "S26", "route": "agent",
                          "refusal": {"kind": "integrity_check_failed",
                                      "message": "The image request was blocked "
                                                 "by a safety check."}})
        self.assertIn("S26", str(exc))
        self.assertIn("integrity_check_failed", str(exc))

    def test_the_step_request_names_the_refusal_answer(self):
        session_root = self.root / "sessions"
        backend = B.AgentBackend(tool="declared-tool",
                                 capabilities=B.CAPABILITIES,
                                 session_root=session_root)
        thread, box = self._run_in_thread(backend, type_id="coin", step="art",
                                          seed=3)
        request_path = self._wait_for_request(session_root)
        request = json.loads(request_path.read_text(encoding="utf-8"))
        self.assertIn("refused", request["answer"])
        self.assertIn("safety check", request["answer"])
        B.refuse_answer(request_path.parent, kind="integrity_check_failed",
                        message="blocked")
        thread.join(15)
        self.assertIsInstance(box.get("error"), B.RefusalError)

    def test_a_refusal_naming_another_panel_is_refused_in_plain_words(self):
        session, request = self._session_with_request(panel="S26")
        B.refuse_answer(session, kind="integrity_check_failed",
                        message="blocked", panel="S27")
        with self.assertRaises(B.BackendError) as caught:
            self._execute_with(session, request)
        self.assertNotIsInstance(caught.exception, B.RefusalError)
        self.assertIn("names panel S27", str(caught.exception))

    def test_an_answer_naming_both_artifacts_and_a_refusal_is_refused(self):
        session, request = self._session_with_request()
        made = _png(self.root / "made" / "coin.png", colour=(10, 120, 200))
        (session / B.ANSWER_FILE).write_text(json.dumps(
            {"artifacts": [{"file": str(made)}],
             "refused": {"kind": "integrity_check_failed", "message": "blocked"}}),
            encoding="utf-8")
        with self.assertRaises(B.BackendError) as caught:
            self._execute_with(session, request)
        self.assertIn("one or the other", str(caught.exception))

    def test_a_refusal_without_its_kind_or_message_is_refused(self):
        session, request = self._session_with_request()
        (session / B.ANSWER_FILE).write_text(json.dumps(
            {"refused": {"kind": "", "message": "blocked"}}), encoding="utf-8")
        with self.assertRaises(B.BackendError) as caught:
            self._execute_with(session, request)
        self.assertIn("names its kind", str(caught.exception))

    def test_refusing_a_folder_with_no_request_is_refused(self):
        session = self.root / "empty"
        session.mkdir()
        with self.assertRaises(B.BackendError):
            B.refuse_answer(session, kind="integrity_check_failed",
                            message="blocked")


class FilingCollision(AgentSession):
    """Issue #3251: an answer's filing never overwrites a standing
    file. Wave 2's S01 named its destination plain, then the renamed
    form on collision — both names stood taken by other takes, and
    the filing silently overwrote the renamed form's standing file
    (Attempt 6's clip) and filed no row of its own. Where both names
    stand taken by different bytes, the filing refuses, naming the
    collision, and both standing files keep their bytes."""

    def _execute_with(self, session: Path, request: dict, timeout=5):
        plan = R.plan(self.game, "video", type_id="hero", step="animation",
                      seed=1)
        backend = B.AgentBackend(capabilities=B.CAPABILITIES)
        return backend.execute(self.game, plan, kind="video", dest=None,
                               timeout=timeout, cancelled=None, replan=None,
                               emit=None, session_dir=session, request=request)

    def _session_with_request(self):
        session = self.root / "session"
        session.mkdir()
        plan = R.plan(self.game, "video", type_id="hero", step="animation",
                      seed=1)
        request = B.request_from_plan(plan, type_id="hero", step="animation",
                                      subject=None)
        (session / B.REQUEST_FILE).write_text(json.dumps(request),
                                              encoding="utf-8")
        return session, request

    def test_a_filing_onto_two_taken_names_refuses_and_leaves_both_standing(self):
        session, request = self._session_with_request()
        folder = self.game.wip / "gen" / "hero-animation"
        folder.mkdir(parents=True, exist_ok=True)
        plain = folder / "S01.mp4"
        plain.write_bytes(b"attempt-six-take")
        renamed = folder / "clips-mint-S01.mp4"
        renamed.write_bytes(b"another-standing-take")
        made = self.root / "made" / "clips-mint" / "S01.mp4"
        made.parent.mkdir(parents=True, exist_ok=True)
        made.write_bytes(b"wave-two-take")
        B.write_answer(session, [made], tool="stub-video-tool")
        with self.assertRaises(B.BackendError) as caught:
            self._execute_with(session, request)
        self.assertIn("S01.mp4", str(caught.exception))
        self.assertIn("clips-mint-S01.mp4", str(caught.exception))
        self.assertEqual(plain.read_bytes(), b"attempt-six-take")
        self.assertEqual(renamed.read_bytes(), b"another-standing-take")
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         ["S01.mp4", "clips-mint-S01.mp4"])

    def test_a_filing_onto_one_taken_name_takes_the_renamed_form(self):
        session, request = self._session_with_request()
        folder = self.game.wip / "gen" / "hero-animation"
        folder.mkdir(parents=True, exist_ok=True)
        plain = folder / "S01.mp4"
        plain.write_bytes(b"attempt-six-take")
        made = self.root / "made" / "clips-mint" / "S01.mp4"
        made.parent.mkdir(parents=True, exist_ok=True)
        made.write_bytes(b"wave-two-take")
        B.write_answer(session, [made], tool="stub-video-tool")
        outcome = self._execute_with(session, request)
        self.assertEqual(plain.read_bytes(), b"attempt-six-take")
        self.assertEqual([p.name for p in outcome.saved], ["clips-mint-S01.mp4"])
        self.assertEqual(outcome.saved[0].read_bytes(), b"wave-two-take")


class ScriptedBackend(B.Backend):
    """A route that makes its artifact in-process: the registry's
    stand-in for a future route, and this suite's execution layer."""

    id = "scripted"
    label = "the scripted route (tests)"
    capabilities = None

    def execute(self, game, plan, *, kind, dest, timeout, cancelled, replan,
                emit, session_dir, request):
        folder = dest or (game.wip / "gen" / "scripted")
        made = _png(folder / "scripted.png", colour=(30, 200, 90))
        plan.dest = made
        return B.Outcome(plan=plan, saved=[made],
                         provenance={"tool": "scripted-tool", "cost": "0 credits"})


class JobOfRecord(LoadedGameCase):
    def setUp(self):
        super().setUp()
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("coin", "Gold", "gold")
        B.register(ScriptedBackend())

    def tearDown(self):
        B._BACKENDS.pop("scripted", None)
        super().tearDown()

    def test_the_run_stands_in_the_registry_and_registers_back(self):
        job = execute.run_to_end(self.game, self.store, "still",
                                 backend_name="scripted", type_id="coin",
                                 step="art", subject="gold", fields={}, seed=5)
        self.assertEqual(job.status, "done", job.error)
        rows = execute.registry_for(self.game).rows()
        self.assertIn(job.id, [r["id"] for r in rows])
        result = job.result
        self.assertEqual(result["route"], "scripted")
        self.assertEqual(len(result["added"]), 1)
        doc = self.store.load("gold")
        from depthdriver.core import pictures as picreg
        entries = [e for e in picreg.registry(doc).values() if e.get("job") == job.id]
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["route"], "scripted")
        self.assertEqual(entry["tool"], "scripted-tool")
        self.assertEqual(entry["cost"], "0 credits")
        self.assertEqual(entry["step"], "art")
        self.assertEqual(entry["seed"], 5)
        self.assertTrue(entry["prompt"])
        saved = self.game.root / entry["file"]
        self.assertEqual(entry["sha256"], execute.sha256_file(saved))

    def test_register_back_is_by_file(self):
        kw = dict(backend_name="scripted", type_id="coin", step="art",
                  subject="gold", fields={}, seed=5)
        first = execute.run_to_end(self.game, self.store, "still", **kw)
        second = execute.run_to_end(self.game, self.store, "still", **kw)
        self.assertEqual(first.status, "done", first.error)
        self.assertEqual(second.status, "done", second.error)
        self.assertEqual(second.result["added"], [])


class FixedTakeBackend(B.Backend):
    """A route that writes its take to one standing destination —
    the shape of a run whose output lands at a fixed name, so a
    second take arrives at a path a registry row already holds
    (issue #3251's register-back specimen). The take's colour is
    the test's to set between runs: a new colour is a new take,
    with new bytes under the same name."""

    id = "fixed-take"
    label = "the fixed-take route (tests)"
    capabilities = None

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.colour = (200, 40, 30)

    def execute(self, game, plan, *, kind, dest, timeout, cancelled, replan,
                emit, session_dir, request):
        made = _png(self.folder / "take.png", colour=self.colour)
        plan.dest = made
        return B.Outcome(plan=plan, saved=[made],
                         provenance={"tool": "fixed-take-tool"})


class RowSetRead(LoadedGameCase):
    """Issue #3251: register-back's done read stands against the row
    set. A saved file whose path a standing row holds under a
    different hash — the bytes under a registered name changed
    without a filing of their own, wave 2's S01 standing — is a
    failed filing named as one: the job does not read done over an
    empty added list, and the standing row keeps its claim."""

    def setUp(self):
        super().setUp()
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("coin", "Gold", "gold")
        self.backend = FixedTakeBackend(self.game.wip / "gen" / "coin-art")
        B.register(self.backend)

    def tearDown(self):
        B._BACKENDS.pop("fixed-take", None)
        super().tearDown()

    def test_a_held_path_with_other_bytes_fails_the_filing_named(self):
        kw = dict(backend_name="fixed-take", type_id="coin", step="art",
                  subject="gold", fields={}, seed=5)
        first = execute.run_to_end(self.game, self.store, "still", **kw)
        self.assertEqual(first.status, "done", first.error)
        self.assertEqual(len(first.result["added"]), 1)
        claimed = first.result["added"][0]["sha256"]
        self.backend.colour = (30, 200, 90)
        second = execute.run_to_end(self.game, self.store, "still", **kw)
        self.assertNotEqual(second.status, "done")
        self.assertIn("take.png", second.error)
        doc = self.store.load("gold")
        from depthdriver.core import pictures as picreg
        entries = [e for e in picreg.registry(doc).values()
                   if str(e.get("file", "")).endswith("take.png")]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["sha256"], claimed)


class RefusingBackend(B.Backend):
    """A route whose answering side refuses every request (issue
    #2715's evidence shape, scripted): the run ends in a refusal."""

    id = "refusing"
    label = "the refusing route (tests)"
    capabilities = None

    def execute(self, game, plan, *, kind, dest, timeout, cancelled, replan,
                emit, session_dir, request):
        raise B.RefusalError(
            panel="S26", kind="integrity_check_failed",
            message="The image request was blocked by a safety check.",
            route="refusing")


class RefusalJobOfRecord(LoadedGameCase):
    """The refusal stands on the generate job's record as structured
    state (issue #2715): an event carrying the refusal record, and
    the job in error with the refusal's own words."""

    def setUp(self):
        super().setUp()
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("coin", "Gold", "gold")
        B.register(RefusingBackend())

    def tearDown(self):
        B._BACKENDS.pop("refusing", None)
        super().tearDown()

    def test_the_refusal_stands_on_the_job_record(self):
        job = execute.run_to_end(self.game, self.store, "still",
                                 backend_name="refusing", type_id="coin",
                                 step="art", subject="gold", fields={}, seed=5)
        self.assertEqual(job.status, "error")
        self.assertIn("integrity_check_failed", job.error)
        refusals = [e for e in job.events if e.get("kind") == "refusal"]
        self.assertEqual(len(refusals), 1)
        self.assertEqual(refusals[0]["refusal"],
                         {"panel": "S26", "route": "refusing",
                          "refusal": {"kind": "integrity_check_failed",
                                      "message": "The image request was blocked "
                                                 "by a safety check."}})


class Cli(GameCase):
    def _declare_agent(self, capabilities: str) -> None:
        text = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            text + '\n[generation]\nbackend = "agent"\n\n[generation.agent]\n'
                   f'tool = "cli-tools"\ncapabilities = {capabilities}\n',
            encoding="utf-8")

    def test_a_dry_run_on_the_declared_route_prints_the_step_request(self):
        self._declare_agent('["text-to-image", "image-edit", "multi-reference", '
                            '"image-to-video", "first-last-frame", "audio"]')
        out = io.StringIO()
        with redirect_stdout(out):
            rc = main(["run", "still", "--game", str(self.root), "--type", "coin",
                       "--step", "art", "--seed", "4", "--dry-run"])
        self.assertEqual(rc, 0)
        printed = json.loads(out.getvalue())
        self.assertEqual(printed["backend"], "agent")
        self.assertEqual(printed["request"]["schema"], "dd.step-request/1")
        self.assertEqual(printed["request"]["seed"], 4)

    def test_a_dry_run_the_declared_route_cannot_satisfy_refuses_plainly(self):
        self._declare_agent('["image-edit"]')
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            rc = main(["run", "still", "--game", str(self.root), "--type", "coin",
                       "--step", "art", "--dry-run"])
        self.assertEqual(rc, 1)

    def test_run_answer_writes_the_answer(self):
        game_dir = self.root
        from depthdriver.config.load import load_game
        game = load_game(game_dir)
        session = execute.session_dir(game, "job123")
        session.mkdir(parents=True)
        (session / B.REQUEST_FILE).write_text("{}", encoding="utf-8")
        made = _png(self.root / "made.png")
        out = io.StringIO()
        with redirect_stdout(out):
            rc = main(["run-answer", "job123", "--game", str(game_dir),
                       "--file", str(made), "--tool", "cli-image", "--cost", "2 credits"])
        self.assertEqual(rc, 0, out.getvalue())
        answer = json.loads((session / B.ANSWER_FILE).read_text(encoding="utf-8"))
        self.assertEqual(answer["tool"], "cli-image")
        self.assertEqual(answer["artifacts"][0]["file"], str(made))

    def test_run_answer_writes_a_refusal(self):
        game_dir = self.root
        from depthdriver.config.load import load_game
        game = load_game(game_dir)
        session = execute.session_dir(game, "job124")
        session.mkdir(parents=True)
        (session / B.REQUEST_FILE).write_text("{}", encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            rc = main(["run-answer", "job124", "--game", str(game_dir),
                       "--refuse", "integrity_check_failed",
                       "--message", "The image request was blocked by a "
                                    "safety check.",
                       "--panel", "S26"])
        self.assertEqual(rc, 0, out.getvalue())
        answer = json.loads((session / B.ANSWER_FILE).read_text(encoding="utf-8"))
        self.assertEqual(answer, {"refused": {"kind": "integrity_check_failed",
                                              "message": "The image request was "
                                                         "blocked by a safety "
                                                         "check."},
                                  "panel": "S26"})

    def test_run_answer_with_neither_artifacts_nor_refusal_names_it(self):
        game_dir = self.root
        from depthdriver.config.load import load_game
        game = load_game(game_dir)
        session = execute.session_dir(game, "job125")
        session.mkdir(parents=True)
        (session / B.REQUEST_FILE).write_text("{}", encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            rc = main(["run-answer", "job125", "--game", str(game_dir)])
        self.assertEqual(rc, 1)
        self.assertIn("names nothing", out.getvalue())


def _in_process_starter(server, *, kind, backend_name, plan_kw):
    """The tests' run-starter seam: start the run in this process —
    the shape production took before issue #2720 detached the agent
    route's runs to a worker. The detached path's own tests live in
    test_agentrun.py."""
    return execute.start_run(server.backend.store.game, server.backend.store,
                             kind, backend_name=backend_name,
                             registry=server.jobs, **plan_kw)


class McpGenerate(GameCase):
    """The generate family over one Server: start on the declared
    agent route, read the standing request, answer it, and watch the
    job land with the step record on the subject."""

    def setUp(self):
        super().setUp()
        text = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            text + '\n[generation]\nbackend = "agent"\n\n[generation.agent]\n'
                   'tool = "declared-mcp-tool"\n'
                   'capabilities = ["text-to-image", "image-edit", "multi-reference", '
                   '"image-to-video", "first-last-frame", "audio"]\n',
            encoding="utf-8")
        from depthdriver.config.load import load_game
        from depthdriver.mcp.server import Server
        from depthdriver.studio.backend import Backend as StudioBackend

        self.game = load_game(self.root)
        self.backend = StudioBackend(self.game)
        self.store = self.backend.store
        self.store.create("coin", "Gold", "gold")
        self.server = Server(self.backend, write=True,
                             run_starter=_in_process_starter)

    def call(self, name, args=None):
        from tests.helpers import mcp_route
        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        row = json.loads(self.server.handle(json.dumps(req)))
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def _wait_for(self, job_id, want, timeout=20):
        deadline = time.time() + timeout
        view = None
        while time.time() < deadline:
            view = self.call("generate_status", {"job": job_id})
            if want(view):
                return view
            time.sleep(0.2)
        self.fail(f"generate job {job_id} never reached the wanted state: {view}")

    def test_start_answer_land(self):
        started = self.call("generate_start", {"type": "coin", "id": "gold",
                                               "step": "art", "kind": "still",
                                               "seed": 9})
        job_id = started["job"]["id"]
        waiting = self._wait_for(job_id, lambda v: "request" in v)
        request = waiting["request"]
        self.assertEqual(request["schema"], "dd.step-request/1")
        self.assertEqual(request["subject"], "gold")
        self.assertTrue(request["prompt"])
        self.assertTrue(waiting["session"])
        made = _png(self.root / "mcp-made.png", colour=(90, 60, 220))
        answered = self.call("generate_answer", {"job": job_id, "files": [str(made)],
                                                 "tool": "mcp-stub", "cost": "3 credits"})
        self.assertNotIn("isError", answered, answered)
        done = self._wait_for(job_id, lambda v: v["job"]["status"] in
                              ("done", "failed", "error"))
        self.assertEqual(done["job"]["status"], "done", done["job"].get("error"))
        result = done["job"]["result"]
        self.assertEqual(result["route"], "agent")
        self.assertEqual(len(result["added"]), 1)
        doc = self.store.load("gold")
        from depthdriver.core import pictures as picreg
        entries = [e for e in picreg.registry(doc).values() if e.get("job") == job_id]
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["route"], "agent")
        self.assertEqual(entry["tool"], "mcp-stub")
        self.assertEqual(entry["cost"], "3 credits")
        self.assertEqual(entry["sha256"],
                         execute.sha256_file(self.game.root / entry["file"]))

    def test_status_of_an_unknown_run_is_refused(self):
        view = self.call("generate_status", {"job": "nope"})
        self.assertTrue(view.get("isError") or view.get("error"), view)


class LookRecordRequest(LoadedGameCase):
    """Issue #1816: the step request carries the plan's look record —
    the track, camera, pack, palette and references the run was planned
    under — so an agent-route run is asked for under the same declared
    look a local run composes from."""

    def test_the_request_carries_the_look_record(self):
        plan = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        self.assertTrue(plan.look)
        request = B.request_from_plan(plan, type_id="coin", step="art", subject=None)
        self.assertEqual(request["look"], plan.look)
        for key in ("track", "camera", "pack", "palette", "refs"):
            self.assertIn(key, request["look"])


class NegativeDelivery(LoadedGameCase):
    """Issue #2891: the composed negative on a route that takes no
    negative parameter — the agent route's answering surface is
    prompt, images and size — is folded into the prompt as its final
    exclusion sentence and named by a delivery record, instead of
    standing composed, carried, and silently dropped at the answer
    step. A route that takes the parameter receives it as itself."""

    def test_the_fold_states_the_whole_list_once_as_exclusions(self):
        prompt, record = B.negative_delivery(
            "One shiny coin. One coin, centered.", "text, extra coins",
            B.AgentBackend())
        self.assertEqual(
            prompt,
            "One shiny coin. One coin, centered. Exclude: text, extra coins.")
        self.assertEqual(record["form"], "folded into the prompt")
        self.assertEqual(record["backend"], "agent")
        self.assertIn("takes no negative parameter", record["note"])

    def test_a_route_taking_the_parameter_receives_it_as_itself(self):
        prompt, record = B.negative_delivery(
            "One shiny coin.", "text, extra coins", B.ComfyBackend())
        self.assertEqual(prompt, "One shiny coin.")
        self.assertIsNone(record)

    def test_an_empty_prompt_names_the_drop(self):
        prompt, record = B.negative_delivery("", "text, extra coins",
                                             B.AgentBackend())
        self.assertEqual(prompt, "")
        self.assertEqual(record["form"], "not carried")
        self.assertIn("dropped", record["note"])

    def test_no_negative_stands_no_record(self):
        prompt, record = B.negative_delivery("One shiny coin.", "",
                                             B.AgentBackend())
        self.assertEqual(prompt, "One shiny coin.")
        self.assertIsNone(record)

    def test_a_request_for_the_agent_route_carries_the_fold(self):
        plan = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        self.assertEqual(plan.composed["negative"], "text, extra coins")
        request = B.request_from_plan(
            plan, type_id="coin", step="art", subject=None,
            backend=B.AgentBackend(capabilities=B.CAPABILITIES))
        self.assertTrue(
            request["prompt"].endswith("Exclude: text, extra coins."))
        self.assertEqual(request["negative"], "text, extra coins")
        self.assertEqual(request["negative_delivery"]["form"],
                         "folded into the prompt")

    def test_a_request_for_the_local_route_stands_as_composed(self):
        plan = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        request = B.request_from_plan(
            plan, type_id="coin", step="art", subject=None,
            backend=B.ComfyBackend())
        self.assertEqual(request["prompt"], plan.composed["prompt"])
        self.assertNotIn("negative_delivery", request)

    def test_the_answer_instruction_names_the_fold(self):
        session = self.root / "session"
        session.mkdir()
        plan = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        request = B.request_from_plan(
            plan, type_id="coin", step="art", subject=None,
            backend=B.AgentBackend(capabilities=B.CAPABILITIES))
        made = _png(session / "made.png")
        (session / B.ANSWER_FILE).write_text(
            json.dumps({"artifacts": [{"file": str(made)}]}),
            encoding="utf-8")
        backend = B.AgentBackend(capabilities=B.CAPABILITIES)
        backend.execute(self.game, plan, kind="still", dest=None, timeout=5,
                        cancelled=None, replan=None, emit=None,
                        session_dir=session, request=request)
        written = json.loads((session / B.REQUEST_FILE).read_text(
            encoding="utf-8"))
        self.assertIn("final sentence (Exclude:", written["answer"])
        self.assertIn("takes no negative parameter", written["answer"])


class PackSetupAgentRoute(LoadedGameCase):
    """Issue #1820's agent-route clause: a pack's declared setup is the
    local route's machinery. The agent route's ask — prompt, negative,
    references, size, what it makes — and the capabilities the plan
    requires of it are exactly what they are for the same project with
    no setup declared. (The request's workflow and settings fields are
    the plan's record, which both routes carry — the lock's own LoRA
    rides the settings record today, on a project with no pack at all;
    the agent is never required to honour them, and no capability
    names them. That is the sense in which the route ignores the
    setup: nothing it must do changes.)"""

    # The setup names the profile's own still pick, so the workflow —
    # and everything the workflow shapes in the ask, like the size the
    # native-pool rule records — stands identical on both sides; what
    # differs between the two projects is the setup alone.
    PACK = """schema: dd.style/1
id: setup-pack
label: Setup pack
setup:
  still:
    workflow: klein-base-4b
    loras:
      - {name: pack-a.safetensors, strength: 0.6}
    settings: {steps: 12}
"""

    def test_the_agent_ask_is_unchanged_by_a_pack_setup(self):
        plain = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        folder = self.root / "depthdriver" / "styles" / "setup-pack"
        folder.mkdir(parents=True)
        (folder / "style.yaml").write_text(self.PACK, encoding="utf-8")
        from depthdriver.config.load import load_game, set_style_pack

        set_style_pack(self.root, "setup-pack")
        packed_game = load_game(self.root)
        packed = R.plan(packed_game, "still", type_id="coin", step="art", seed=1)
        self.assertEqual(packed.workflow["id"], plain.workflow["id"])
        # The setup did reach the local side: the pack's LoRA heads the
        # run's stack in the plan's record, and its preset filled.
        self.assertEqual(packed.used["lora"], "pack-a.safetensors")
        self.assertEqual(packed.used["steps"], 12)
        a = B.request_from_plan(plain, type_id="coin", step="art", subject=None)
        b = B.request_from_plan(packed, type_id="coin", step="art", subject=None)
        for key in ("prompt", "negative", "references", "size", "makes"):
            self.assertEqual(b[key], a[key], key)
        self.assertEqual(B.required_capabilities(packed), B.required_capabilities(plain))


class _StubPlan:
    def __init__(self):
        self.workflow = {"id": "wf-stub", "kind": "still"}
        self.api = {}
        self.uploads = []
        self.dest = None


class _StubClient:
    """The run funnel's client seam, with the clearing act stubbed:
    no server anywhere."""

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.cleared_items = []

    def upload(self, path):
        return Path(path).name

    def queue(self, graph):
        return "prompt-1"

    def wait(self, prompt_id, timeout, cancelled=None):
        return {"outputs": {"1": {"images": [{"filename": "art_00001_.png",
                                              "subfolder": "dd", "type": "output"}]}}}

    def save_all(self, item, folder, keys):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "art_00001_.png"
        path.write_bytes(b"png")
        return [path]

    def clear_outputs(self, item):
        self.cleared_items.append(item)
        if self.fail:
            raise OSError("the disk is gone")
        return {"folder": "/out", "named": 1, "cleared": 1, "bytes": 3, "left": []}


class ComfyClose(TempDirCase):
    """Issue #2916 at the funnel: a landed run's provenance carries
    its clearing account into its record, and a clearing failure is
    named there instead of raised over the run."""

    def _execute(self, client):
        from types import SimpleNamespace

        plan = _StubPlan()
        backend = B.ComfyBackend(client=client)
        return backend.execute(SimpleNamespace(wip=Path(self.td.name)), plan,
                               kind="still", dest=Path(self.td.name) / "run",
                               timeout=10, cancelled=None,
                               replan=lambda names: plan, emit=None,
                               session_dir=None,
                               request={"subject": "gold", "type": "coin", "step": "art"})

    def test_the_account_rides_the_provenance(self):
        client = _StubClient()
        outcome = self._execute(client)
        self.assertEqual(len(outcome.saved), 1)
        self.assertEqual(len(client.cleared_items), 1)
        self.assertEqual(outcome.provenance["outputs"],
                         {"folder": "/out", "named": 1, "cleared": 1, "bytes": 3, "left": []})

    def test_a_clearing_failure_is_named_not_raised(self):
        outcome = self._execute(_StubClient(fail=True))
        self.assertEqual(len(outcome.saved), 1, "the run still lands on its artifacts")
        self.assertIn("could not be cleared", outcome.provenance["outputs"]["error"])

    def test_the_step_record_carries_the_account(self):
        from types import SimpleNamespace

        plan = SimpleNamespace(sent={}, composed={}, used={}, workflow={"id": "wf-stub"},
                               refs_used=[], streams_excluded=[], panel=None,
                               provenance={"tool": "comfyui",
                                           "outputs": {"folder": "/out", "named": 2,
                                                       "cleared": 2, "bytes": 9, "left": []}})
        record = execute.step_record(SimpleNamespace(wip=Path(self.td.name)), plan,
                                     route="local", job_id="job-1")
        self.assertEqual(record["outputs"]["cleared"], 2)


from depthdriver import clip as _clip_mod

needs_ffmpeg = unittest.skipUnless(_clip_mod.have_ffmpeg(), "ffmpeg not installed")


def _tone(path: Path, seconds: float = 2.0, amp: int = 12000, rate: int = 22050) -> Path:
    """A steady sine of a known height, written with the wave module:
    its loudness and peak are the arithmetic of its amplitude, so the
    leveling has a known answer."""
    import math
    import wave

    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(
            int(amp * math.sin(2 * math.pi * 220 * i / rate)).to_bytes(2, "little", signed=True)
            for i in range(int(rate * seconds))))
    return path


def _burst(path: Path, seconds: float = 2.0, burst_sec: float = 0.05,
           amp: int = 30000, rate: int = 22050) -> Path:
    """A short hot burst in a quiet file: modest overall loudness, a
    true peak over the finishing cap — the shape whose peaks pin the
    render and the cap binds (Attempt 7 Leg 4's render's shape)."""
    import math
    import wave

    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        n, b = int(rate * seconds), int(rate * burst_sec)
        w.writeframes(b"".join(
            (int(amp * math.sin(2 * math.pi * 220 * i / rate)) if i < b else 0)
            .to_bytes(2, "little", signed=True) for i in range(n)))
    return path


class LevelAccount(LoadedGameCase):
    """The audio level account at register-back (issue #3203): an
    audio run's step record carries the declared level beside the
    delivered one — the register-back seam was the one audio surface
    that filed its artifacts unmeasured, so a quiet (or hot) render
    was named by nothing the tooling returned."""

    def setUp(self):
        super().setUp()
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("coin", "Gold", "gold")

    def _plan(self, saved, *, cues=None):
        from types import SimpleNamespace

        composed = {} if cues is None else {"cues": cues}
        return SimpleNamespace(
            saved=saved, panel=None, provenance={"tool": "scripted-tool"},
            sent={}, composed=composed, used={},
            workflow={"id": "stable-audio", "kind": "audio"},
            refs_used=[], streams_excluded=[])

    def _register(self, plan, job_id="lvl-1"):
        added = execute.register_back(self.game, self.store, "gold", plan,
                                      route="agent", job_id=job_id, step="panels")
        self.assertEqual(len(added), 1)
        return added[0]

    @needs_ffmpeg
    def test_a_declared_bed_target_is_leveled_and_accounted(self):
        made = _tone(self.game.root / "wip" / "gen" / "bed.wav")
        cues = {"cues": [], "notes": [], "bed": [
            {"cue": "bed", "class": "bed",
             "stated": {"seconds": {"min": 1.0, "max": 900.0},
                        "loudness_lufs": -18.0, "varied": False}}]}
        row = self._register(self._plan([made], cues=cues))
        level = row["level"]
        self.assertEqual(level["target_lufs"], -18.0)
        entry = level["files"][0]
        self.assertIsNone(entry["defect"], entry)
        self.assertAlmostEqual(entry["loudness_lufs"], -18.0, delta=0.5)
        # The filed file is the delivered (leveled) sound, and the
        # entry's sha256 is the delivered file's.
        from depthdriver import audio_measures

        self.assertAlmostEqual(audio_measures.measure_audio(made)["integrated_lufs"],
                               -18.0, delta=0.5)
        self.assertEqual(row["sha256"], execute.sha256_file(made))

    @needs_ffmpeg
    def test_a_shortfall_inside_the_cap_is_named_never_a_silent_pass(self):
        """Leg 4's shape: the render's peaks pin past the cap, so the
        declared target cannot be reached inside it — the account
        carries the named defect and the delivered loudness standing
        under the target, in place of the silence the record kept."""
        made = _burst(self.game.root / "wip" / "gen" / "hot-bed.wav")
        cues = {"cues": [], "notes": [], "bed": [
            {"cue": "bed", "class": "bed",
             "stated": {"seconds": {"min": 1.0, "max": 900.0},
                        "loudness_lufs": -12.0, "varied": False}}]}
        row = self._register(self._plan([made], cues=cues), job_id="lvl-2")
        entry = row["level"]["files"][0]
        self.assertIsNotNone(entry["defect"], entry)
        self.assertIn("cannot be leveled", entry["defect"])
        self.assertLess(entry["loudness_lufs"], -12.0)
        from depthdriver import sound_finish

        self.assertLessEqual(entry["true_peak_dbtp"],
                             sound_finish.TRUE_PEAK_CAP_DBTP + 0.15)

    @needs_ffmpeg
    def test_no_bed_target_is_measured_only_and_none_invented(self):
        made = _tone(self.game.root / "wip" / "gen" / "plain.wav")
        raw = made.read_bytes()
        row = self._register(self._plan([made]), job_id="lvl-3")
        level = row["level"]
        self.assertIsNone(level["target_lufs"])
        entry = level["files"][0]
        self.assertIsNone(entry["defect"], entry)
        self.assertEqual(entry["gain_db"], 0)
        self.assertIsNotNone(entry["loudness_lufs"])
        self.assertEqual(made.read_bytes(), raw, "measured only — the file stands as made")

    @needs_ffmpeg
    def test_an_unreadable_sound_names_its_defect_and_still_files(self):
        made = self.game.root / "wip" / "gen" / "not-audio.wav"
        made.parent.mkdir(parents=True, exist_ok=True)
        made.write_text("this is not a sound", encoding="utf-8")
        cues = {"cues": [], "notes": [], "bed": [
            {"cue": "bed", "class": "bed",
             "stated": {"seconds": {"min": 1.0, "max": 900.0},
                        "loudness_lufs": -12.0, "varied": False}}]}
        row = self._register(self._plan([made], cues=cues), job_id="lvl-4")
        entry = row["level"]["files"][0]
        self.assertIn("could not run", entry["defect"])

    def test_a_still_run_carries_no_level_account(self):
        from types import SimpleNamespace

        made = _png(self.game.root / "wip" / "gen" / "pic.png")
        plan = SimpleNamespace(
            saved=[made], panel=None, provenance={"tool": "scripted-tool"},
            sent={}, composed={}, used={},
            workflow={"id": "klein", "kind": "still"},
            refs_used=[], streams_excluded=[])
        row = self._register(plan, job_id="lvl-5")
        self.assertNotIn("level", row)


if __name__ == "__main__":
    unittest.main()
