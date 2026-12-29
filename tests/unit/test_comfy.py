"""ComfyUI client (no server) and the saved-workflow fill: titles, picture slots, Qwen references, Hi3D passes."""
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO, TempDirCase

from depthdriver.comfy import client as C
from depthdriver.comfy import workflows as W
from depthdriver import shipcatalog as catalog

WF = REPO / "workflows"
QWEN = "qwen_image_2.1_int8_convrot.safetensors"
HUNYUAN = "hunyuan_3d_v2.1.safetensors"


class MetalFailure(unittest.TestCase):
    def test_a_failed_run_with_a_gpu_timeout_is_named_in_plain_words(self):
        # A macos draw can leave Metal unavailable until the machine
        # restarts (issue #3127).
        def opener(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if "/history/p1" in url:
                return FakeResp(json.dumps({"p1": {"status": {
                    "status_str": "error",
                    "messages": [["execution_error", {"exception_message":
                        "MPS command buffer execution failed: Caused GPU Timeout Error"}]],
                }}}).encode())
            raise AssertionError(url)
        client = C.Client("http://stub", opener=opener)
        with self.assertRaises(C.ComfyError) as caught:
            client.wait("p1", timeout=5, poll=0)
        self.assertIn("Metal GPU timed out", str(caught.exception))
        self.assertIn("until the machine restarts", str(caught.exception))

    def test_another_failure_keeps_the_raw_status(self):
        def opener(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if "/history/p1" in url:
                return FakeResp(json.dumps({"p1": {"status": {
                    "status_str": "error",
                    "messages": [["execution_error", {"exception_message": "shape mismatch"}]],
                }}}).encode())
            raise AssertionError(url)
        client = C.Client("http://stub", opener=opener)
        with self.assertRaises(C.ComfyError) as caught:
            client.wait("p1", timeout=5, poll=0)
        self.assertIn("shape mismatch", str(caught.exception))
        self.assertNotIn("Metal GPU", str(caught.exception))


class Weights(unittest.TestCase):
    def test_weights_of(self):
        self.assertEqual(C.weights_of({"1": {"class_type": "UNETLoader", "inputs": {"unet_name": QWEN}}}), QWEN)
        self.assertEqual(C.weights_of({"1": {"class_type": "X", "inputs": {"ckpt_name": HUNYUAN}}}), HUNYUAN)
        self.assertEqual(C.weights_of({"3": {"class_type": "X", "inputs": {"model": "org/Repo-V3"}}}), "org/Repo-V3")
        self.assertEqual(C.weights_of({"1": {"class_type": "X", "inputs": {"model": "fp16"}}}), "")
        joined = {"1": {"class_type": "CLIPLoader", "inputs": {"clip_name": "a.safetensors"}},
                  "2": {"class_type": "UNETLoader", "inputs": {"unet_name": "b.safetensors"}}}
        self.assertEqual(C.weights_of(joined), "a.safetensors|b.safetensors")


class Prepare(TempDirCase):
    def setUp(self):
        super().setUp()
        self.notes = C.Notes(Path(self.td.name))
        self.state = {"comfy": "", "ollama": []}
        self.freed, self.halted = [], []

    def run_(self, want, kind):
        def free():
            self.freed.append(1)
            self.state["comfy"] = ""

        def halt(name):
            self.halted.append(name)
            self.state["ollama"] = [n for n in self.state["ollama"] if n != name]
        return C.prepare(self.notes, want, kind, comfy_query=lambda: self.state["comfy"],
                         ollama_query=lambda: list(self.state["ollama"]), free_comfy=free, stop_ollama=halt)

    def test_same_weight_stays(self):
        self.state["comfy"] = QWEN
        self.assertEqual(self.run_(QWEN, "comfy"), [])
        self.assertEqual(self.notes.read()[0], QWEN)

    def test_different_weight_unloads(self):
        self.state["comfy"] = QWEN
        self.assertEqual(self.run_(HUNYUAN, "comfy"), [QWEN])

    def test_ollama_and_comfy_never_share_the_card(self):
        self.state["ollama"] = ["vl:8b"]
        self.assertIn("vl:8b", self.run_(HUNYUAN, "comfy"))
        self.state.update(comfy=QWEN, ollama=[])
        self.assertEqual(self.run_("vl:8b", "ollama"), [QWEN])
        self.state.update(comfy="", ollama=["other:7b", "vl:8b"])
        self.assertEqual(self.run_("vl:8b", "ollama"), ["other:7b"])

    def test_busy_card_with_no_name_is_freed(self):
        self.state["comfy"] = "?"
        self.assertIn("?", self.run_(QWEN, "comfy"))


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _http_400(url: str, body: dict):
    import urllib.error

    return urllib.error.HTTPError(url, 400, "Bad Request", hdrs=None,
                                  fp=io.BytesIO(json.dumps(body).encode()))


def _value_not_in_list(input_name: str, value: str) -> dict:
    return {"type": "value_not_in_list", "message": "Value not in list",
            "details": f"{input_name}: '{value}' not in []",
            "extra_info": {"input_name": input_name,
                           "input_config": [[], {"tooltip": "The name of the file to load"}]}}


# The rejection ComfyUI v0.48.0 answers for the sd3 workflow with no
# models installed (issue #1748): HTTP 400, four missing files over two
# nodes. Recorded in that shape, not the 200-with-node_errors shape the
# old mock invented.
SD3_REJECTION = {
    "error": {"type": "prompt_outputs_failed_validation",
              "message": "Prompt outputs failed validation", "details": "", "extra_info": {}},
    "node_errors": {
        "1": {"errors": [_value_not_in_list("ckpt_name", "sd3.5_medium.safetensors")],
              "class_type": "CheckpointLoaderSimple", "dependent_outputs": ["7"]},
        "2": {"errors": [_value_not_in_list("clip_name1", "clip_l.safetensors"),
                         _value_not_in_list("clip_name2", "clip_g.safetensors"),
                         _value_not_in_list("clip_name3", "t5xxl_fp8_e4m3fn.safetensors")],
              "class_type": "TripleCLIPLoader", "dependent_outputs": ["7"]},
    },
}


class ClientNoServer(unittest.TestCase):
    def test_queue_rejected_and_ok(self):
        calls = []

        def opener(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            calls.append(url)
            if url.endswith("/system_stats"):
                return FakeResp(json.dumps({"devices": [{"vram_total": 16 << 30, "vram_free": 15 << 30}]}).encode())
            if url.endswith("/api/ps"):
                return FakeResp(b'{"models": []}')
            if url.endswith("/prompt"):
                body = json.loads(req.data)
                if "sd3.5_medium" in json.dumps(body):
                    raise _http_400(url, SD3_REJECTION)
                return FakeResp(b'{"prompt_id": "p1"}')
            if "/history/p1" in url:
                return FakeResp(json.dumps({"p1": {"status": {"completed": True},
                                                   "outputs": {"7": {"images": [{"filename": "a.png"}]}}}}).encode())
            if "/view?" in url:
                return FakeResp(b"PNG")
            raise AssertionError(url)
        with tempfile.TemporaryDirectory() as tmp:
            c = C.Client("http://stub", notes_dir=Path(tmp) / "_comfy", opener=opener)
            graph = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": QWEN}}}
            dest = c.run(graph, Path(tmp) / "out.png", timeout=5)
            self.assertEqual(dest.read_bytes(), b"PNG")
            self.assertEqual(c.notes.read()[0], QWEN)
            sd3 = {"1": {"class_type": "CheckpointLoaderSimple",
                         "inputs": {"ckpt_name": "sd3.5_medium.safetensors"}}}
            with self.assertRaises(C.ComfyError) as caught:
                c.queue(sd3)
            message = str(caught.exception)
            # Every missing file is named, with its folder — not the first
            # file only, in raw JSON cut at 400 characters.
            for name, folder in (("sd3.5_medium.safetensors", "checkpoints"),
                                 ("clip_l.safetensors", "text_encoders"),
                                 ("clip_g.safetensors", "text_encoders"),
                                 ("t5xxl_fp8_e4m3fn.safetensors", "text_encoders")):
                self.assertIn(f"Missing model file: {name} (ComfyUI folder: {folder})", message)
            self.assertNotIn('"node_errors"', message)
            self.assertEqual(len(message.splitlines()), 5)  # the header and all four files

    def test_a_missing_node_class_is_named_as_a_pack_problem(self):
        body = {"error": {"type": "prompt_outputs_failed_validation",
                          "message": "Prompt outputs failed validation", "details": "", "extra_info": {}},
                "node_errors": {"5": {"errors": [{
                    "type": "missing_node_type",
                    "message": "Node 'IPAdapterAdvanced' not found. The custom node may not be installed.",
                    "details": "IPAdapterAdvanced", "extra_info": {}}],
                    "class_type": "IPAdapterAdvanced", "dependent_outputs": ["7"]}}}

        def opener(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if url.endswith("/prompt"):
                raise _http_400(url, body)
            raise AssertionError(url)
        c = C.Client("http://stub", opener=opener)
        with self.assertRaises(C.ComfyError) as caught:
            c.queue({"5": {"class_type": "IPAdapterAdvanced", "inputs": {}}})
        self.assertIn("Node IPAdapterAdvanced is not installed (custom node pack)",
                      str(caught.exception))

    def test_not_answering_is_plain_words(self):
        import urllib.error

        def opener(req, timeout=0):
            raise urllib.error.URLError("refused")
        c = C.Client("http://stub", opener=opener)
        self.assertEqual(c.loaded(), "")
        c.interrupt("p1")  # a stopped server is a no-op
        with self.assertRaisesRegex(C.ComfyError, "not answering"):
            c.queue({})


class ClientServerRecord(unittest.TestCase):
    """Issue #1754: the client states the server build a run ran
    against — the ComfyUI version from /system_stats and the node
    packs from /object_info — and states nothing when the server
    does not answer: a record carries what the server said, never
    a version it was not told."""

    def test_server_version_reads_the_system_block(self):
        def opener(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if url.endswith("/system_stats"):
                return FakeResp(json.dumps(
                    {"system": {"comfyui_version": "0.48.0"},
                     "devices": [{"vram_total": 16 << 30, "vram_free": 15 << 30}]}).encode())
            raise AssertionError(url)
        c = C.Client("http://stub", opener=opener)
        self.assertEqual(c.server_version(), "0.48.0")

    def test_server_version_unstated_is_none(self):
        def opener(req, timeout=0):
            return FakeResp(json.dumps({"devices": []}).encode())
        c = C.Client("http://stub", opener=opener)
        self.assertIsNone(c.server_version())

    def test_torch_version_reads_the_system_block(self):
        def opener(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if url.endswith("/system_stats"):
                return FakeResp(json.dumps(
                    {"system": {"pytorch_version": "2.12.1+cu130"},
                     "devices": []}).encode())
            raise AssertionError(url)
        c = C.Client("http://stub", opener=opener)
        self.assertEqual(c.torch_version(), "2.12.1+cu130")

    def test_torch_version_unstated_is_none(self):
        def opener(req, timeout=0):
            return FakeResp(json.dumps({"devices": []}).encode())
        c = C.Client("http://stub", opener=opener)
        self.assertIsNone(c.torch_version())

    def test_node_packs_names_the_modules_behind_the_classes(self):
        def opener(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if url.endswith("/object_info"):
                return FakeResp(json.dumps({
                    "KSampler": {"python_module": "nodes"},
                    "IPAdapter": {"python_module": "custom_nodes.ComfyUI_IPAdapter_plus"},
                    "IPAdapterLoad": {"python_module": "custom_nodes.ComfyUI_IPAdapter_plus"},
                    "Trim": {"python_module": "comfy_extras.nodes_trim"}}).encode())
            raise AssertionError(url)
        c = C.Client("http://stub", opener=opener)
        self.assertEqual(c.node_packs(), ["comfy_extras.nodes_trim",
                                          "custom_nodes.ComfyUI_IPAdapter_plus",
                                          "nodes"])

    def test_a_silent_server_states_nothing(self):
        import urllib.error

        def opener(req, timeout=0):
            raise urllib.error.URLError("refused")
        c = C.Client("http://stub", opener=opener)
        self.assertIsNone(c.server_version())
        self.assertIsNone(c.torch_version())
        self.assertIsNone(c.node_packs())


class ClientStopOllama(unittest.TestCase):
    """Issue #952: unloading an Ollama model is a named operation on the client,
    spoken to Ollama's own HTTP API — client code shells out to no process."""

    def test_stop_unloads_over_the_api(self):
        calls = []

        def opener(req, timeout=0):
            calls.append(req)
            return FakeResp(b"{}")
        c = C.Client("http://stub", ollama="http://ollama", opener=opener)
        c.stop_ollama("vl:8b")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].full_url, "http://ollama/api/generate")
        self.assertEqual(json.loads(calls[0].data), {"model": "vl:8b", "keep_alive": 0})

    def test_stop_on_a_silent_server_is_a_no_op(self):
        import urllib.error

        def opener(req, timeout=0):
            raise urllib.error.URLError("refused")
        c = C.Client("http://stub", ollama="http://ollama", opener=opener)
        c.stop_ollama("vl:8b")  # a server that is not answering counts as already stopped

    def test_prepare_stops_ollama_over_the_api(self):
        calls = []

        def opener(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if url.endswith("/system_stats"):
                return FakeResp(json.dumps({"devices": [{"vram_total": 16 << 30, "vram_free": 15 << 30}]}).encode())
            if url.endswith("/api/ps"):
                return FakeResp(b'{"models": [{"name": "vl:8b"}]}')
            if url.endswith("/api/generate"):
                calls.append(json.loads(req.data))
                return FakeResp(b"{}")
            raise AssertionError(url)
        with tempfile.TemporaryDirectory() as tmp:
            c = C.Client("http://stub", notes_dir=Path(tmp) / "_comfy", ollama="http://ollama", opener=opener)
            self.assertEqual(c.prepare(QWEN, "comfy"), ["vl:8b"])
        self.assertEqual(calls, [{"model": "vl:8b", "keep_alive": 0}])

    def test_client_code_never_shells_out(self):
        source = Path(C.__file__).read_text(encoding="utf-8")
        self.assertNotIn("subprocess", source)
        self.assertNotIn("ollama\", \"stop", source)

    def test_a_non_json_body_is_not_answering(self):
        def opener(req, timeout=0):
            return FakeResp(b"<html>not json</html>")
        c = C.Client("http://stub", opener=opener)
        self.assertEqual(c.loaded(), "")
        self.assertIsNone(c.device_vram())
        self.assertIsNone(c.device_name())
        self.assertIsNone(c.queue_depth())
        self.assertIsNone(c.queue_ids())
        self.assertIsNone(c.history_ids())
        self.assertEqual(c.ollama_models(), [])
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.png"
            src.write_bytes(b"png")
            with self.assertRaisesRegex(C.ComfyError, "did not return JSON"):
                c.upload(src)


class UploadNames(TempDirCase):
    """Uploads are named by content, not by file name (issue #1874): the
    stub answers the way ComfyUI does — it records the multipart body and
    names the file what it was sent as — so two files sharing a base name
    must come back with two different server-side names."""

    def _client(self, sent: list):
        def opener(req, timeout=0):
            body = req.data
            filename = re.search(rb'filename="([^"]+)"', body).group(1).decode()
            folder = re.search(rb'name="subfolder"\r\n\r\n([^\r]+)', body)
            sent.append({"filename": filename,
                         "subfolder": folder.group(1).decode() if folder else "",
                         "overwrite": b'name="overwrite"\r\n\r\ntrue' in body,
                         "body": body})
            return FakeResp(json.dumps({"name": filename,
                                        "subfolder": sent[-1]["subfolder"],
                                        "type": "input"}).encode())
        return C.Client("http://stub", opener=opener)

    def _write(self, rel: str, raw: bytes) -> Path:
        path = Path(self.td.name) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    def test_two_files_with_one_name_get_two_upload_names(self):
        sent: list = []
        c = self._client(sent)
        hero = self._write("hero/front.png", b"hero picture bytes")
        slime = self._write("slime/front.png", b"slime picture bytes")
        names = {hero: c.upload(hero), slime: c.upload(slime)}
        # The issue's repro shape: before the fix both names were 'front.png'.
        self.assertNotEqual(names[hero], names[slime])
        for name in names.values():
            self.assertRegex(name, r"^dd/[0-9a-f]{16}\.png$")
        # Each send carried its own file's bytes under its own minted name:
        # the second upload cannot silently replace the first's input.
        self.assertEqual([s["filename"] for s in sent],
                         [names[p].split("/", 1)[1] for p in (hero, slime)])
        self.assertIn(b"hero picture bytes", sent[0]["body"])
        self.assertIn(b"slime picture bytes", sent[1]["body"])
        self.assertTrue(all(s["subfolder"] == "dd" and s["overwrite"] for s in sent))

    def test_the_minted_name_is_the_contents_hash(self):
        import hashlib
        c = self._client([])
        src = self._write("turns/turn-1.png", b"some turn")
        want = "dd/" + hashlib.sha256(b"some turn").hexdigest()[:16] + ".png"
        self.assertEqual(c.upload(src), want)

    def test_identical_bytes_mint_the_same_name(self):
        c = self._client([])
        one = self._write("a/front.png", b"same bytes")
        two = self._write("b/front.png", b"same bytes")
        self.assertEqual(c.upload(one), c.upload(two))


class WaitCancel(unittest.TestCase):
    """The cancel path against a fake that answers the way ComfyUI does:
    the queue names the running and pending prompts, and a stop is a
    POST whose body says which prompt it means (issue #1746)."""

    @staticmethod
    def _row(prompt_id: str) -> list:
        return [0, prompt_id, {}, {}, []]

    def _client(self, calls: list, *, running=(), pending=(), completed: bool = False):
        def opener(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            payload = json.loads(req.data) if getattr(req, "data", None) else None
            calls.append((url, payload))
            if url.endswith("/queue"):
                if payload is None:  # the read: who is running, who is waiting
                    body = {"queue_running": [self._row(p) for p in running],
                            "queue_pending": [self._row(p) for p in pending]}
                    return FakeResp(json.dumps(body).encode())
                return FakeResp(b"{}")  # the delete
            if "/history/p1" in url:
                body = {"p1": {"status": {"completed": True}, "outputs": {}}} if completed else {}
                return FakeResp(json.dumps(body).encode())
            if url.endswith("/interrupt") or url.endswith("/free"):
                return FakeResp(b"{}")
            raise AssertionError(url)
        return C.Client("http://stub", opener=opener)

    @staticmethod
    def _posts(calls: list, suffix: str) -> list:
        return [payload for url, payload in calls if url.endswith(suffix) and payload is not None]

    def test_cancel_deletes_a_pending_prompt_and_leaves_the_running_one_alone(self):
        calls: list = []
        c = self._client(calls, running=["foreign"], pending=["p1"])
        with self.assertRaises(C.ComfyCancelled):
            c.wait("p1", timeout=5, poll=0.01, cancelled=lambda: True)
        self.assertEqual(self._posts(calls, "/queue"), [{"delete": ["p1"]}])
        self.assertEqual(self._posts(calls, "/interrupt"), [])
        self.assertEqual(self._posts(calls, "/free"), [])

    def test_cancel_interrupts_a_running_prompt_by_id_and_frees_the_card(self):
        calls: list = []
        c = self._client(calls, running=["p1"])
        with self.assertRaises(C.ComfyCancelled):
            c.wait("p1", timeout=5, poll=0.01, cancelled=lambda: True)
        self.assertEqual(self._posts(calls, "/interrupt"), [{"prompt_id": "p1"}])
        self.assertEqual(len(self._posts(calls, "/free")), 1)
        self.assertEqual(self._posts(calls, "/queue"), [])

    def test_cancel_landing_as_the_run_completes_still_wins(self):
        calls: list = []
        c = self._client(calls, running=["p1"], completed=True)
        seen = {"n": 0}

        def cancelled():
            seen["n"] += 1
            return seen["n"] > 1  # not yet at the poll check, yes by the time the run reports done

        with self.assertRaises(C.ComfyCancelled):
            c.wait("p1", timeout=5, poll=0.01, cancelled=cancelled)
        self.assertEqual(self._posts(calls, "/interrupt"), [{"prompt_id": "p1"}])

    def test_no_cancel_returns_the_finished_run(self):
        calls: list = []
        c = self._client(calls, running=["p1"], completed=True)
        item = c.wait("p1", timeout=5, poll=0.01, cancelled=lambda: False)
        self.assertTrue(item["status"]["completed"])
        self.assertEqual(self._posts(calls, "/interrupt"), [])
        self.assertEqual(self._posts(calls, "/queue"), [])


class _FakeClock:
    """The client's clock, driven by the test: `sleep` advances it, so a
    wait's whole life — past the old cap, to the ceiling — runs in no
    wall time at all, and the server reads it to know when its run
    completes."""

    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class _WaitServer:
    """A fake ComfyUI for the wait's liveness reads: the prompt stands in
    the queue (running or pending) until the clock reaches the test's
    completion moment, when it lands in history; a test may also leave
    it standing forever, or name it nowhere at all."""

    def __init__(self, clock: _FakeClock, *, running=("p1",), pending=(),
                 complete_at: float | None = None):
        self.clock = clock
        self.running = list(running)
        self.pending = list(pending)
        self.complete_at = complete_at
        self.history: dict = {}
        self.posts: list = []

    @staticmethod
    def _row(prompt_id: str) -> list:
        return [0, prompt_id, {}, {}, []]

    def _finish(self, prompt_id: str) -> None:
        self.running = [p for p in self.running if p != prompt_id]
        self.pending = [p for p in self.pending if p != prompt_id]
        self.history[prompt_id] = {"status": {"completed": True}, "outputs": {}}

    def opener(self, req, timeout=0):
        url = req if isinstance(req, str) else req.full_url
        payload = json.loads(req.data) if getattr(req, "data", None) else None
        if url.endswith("/queue"):
            if payload is None:  # the read: who is running, who is waiting
                body = {"queue_running": [self._row(p) for p in self.running],
                        "queue_pending": [self._row(p) for p in self.pending]}
                return FakeResp(json.dumps(body).encode())
            self.posts.append((url, payload))
            return FakeResp(b"{}")
        if "/history/" in url:
            pid = url.rsplit("/", 1)[-1]
            if (self.complete_at is not None and pid not in self.history
                    and self.clock.now >= self.complete_at):
                self._finish(pid)
            body = {pid: self.history[pid]} if pid in self.history else {}
            return FakeResp(json.dumps(body).encode())
        if url.endswith("/interrupt") or url.endswith("/free"):
            self.posts.append((url, payload))
            return FakeResp(b"{}")
        raise AssertionError(url)

    def posts_to(self, suffix: str) -> list:
        return [payload for url, payload in self.posts if url.endswith(suffix)]


class WaitFollowsServer(unittest.TestCase):
    """Issue #2928: the wait follows the server's word. The specimen in
    miniature, on the fake clock with the record's own numbers: a run
    the server completes at 1,861.6 s — past the old 1,800 s cap — is
    returned with its true verdict; a run standing in the queue at the
    3,600 s ceiling is cancelled there and raised as a timeout; a run
    gone from queue and history fails fast on the server's own word."""

    def _wait(self, server: _WaitServer, clock: _FakeClock, **kw):
        c = C.Client("http://stub", opener=server.opener)
        real = C.time
        C.time = clock
        try:
            return c.wait("p1", poll=5, **kw)
        finally:
            C.time = real

    def test_a_run_completed_past_the_old_cap_records_its_true_verdict(self):
        clock = _FakeClock()
        server = _WaitServer(clock, complete_at=1861.6)
        item = self._wait(server, clock, timeout=C.RUN_CEILING)
        self.assertTrue(item["status"]["completed"])
        self.assertGreater(clock.now, 1800)  # the old cap would have cut it
        self.assertEqual(server.posts, [])   # nothing cancelled, nothing freed

    def test_a_run_standing_in_the_queue_at_the_ceiling_is_cancelled_as_a_timeout(self):
        clock = _FakeClock()
        server = _WaitServer(clock)  # never completes
        with self.assertRaises(C.ComfyTimeout) as caught:
            self._wait(server, clock, timeout=C.RUN_CEILING)
        self.assertIn("3600 s ceiling", str(caught.exception))
        self.assertLessEqual(clock.now, C.RUN_CEILING + 5)
        # The abandoned prompt is stopped, by id, and the card freed:
        # no orphan holds the server against the next run.
        self.assertEqual(server.posts_to("/interrupt"), [{"prompt_id": "p1"}])
        self.assertEqual(len(server.posts_to("/free")), 1)
        self.assertEqual(server.posts_to("/queue"), [])

    def test_a_pending_run_at_the_ceiling_is_deleted_not_interrupted(self):
        clock = _FakeClock()
        server = _WaitServer(clock, running=(), pending=("p1",))
        with self.assertRaises(C.ComfyTimeout):
            self._wait(server, clock, timeout=C.RUN_CEILING)
        self.assertEqual(server.posts_to("/queue"), [{"delete": ["p1"]}])
        self.assertEqual(server.posts_to("/interrupt"), [])

    def test_a_vanished_run_fails_fast_on_the_servers_own_word(self):
        clock = _FakeClock()
        server = _WaitServer(clock, running=(), pending=())  # named nowhere
        with self.assertRaises(C.ComfyError) as caught:
            self._wait(server, clock, timeout=C.RUN_CEILING)
        # A failure, stated as what it is — and not the timeout error:
        # the run is gone, not slow.
        self.assertIs(type(caught.exception), C.ComfyError)
        self.assertIn("gone", str(caught.exception))
        self.assertLess(clock.now, 100)  # far under the ceiling
        self.assertEqual(server.posts, [])

    def test_the_ceiling_is_the_one_bound_the_machinery_carries(self):
        """The derived bound stands at every default that carries it —
        the client's wait and run, the run driver's, the studio
        route's — as the one number, so no path keeps a smaller cap of
        its own (the specimen's 1,800 stood at two of these)."""
        import inspect

        from depthdriver.drivers import execute as execute_mod
        from depthdriver.drivers import run as run_mod

        self.assertEqual(C.RUN_CEILING, 3600)
        for fn in (C.Client.wait, C.Client.run, run_mod.run, execute_mod.start_run):
            self.assertEqual(
                inspect.signature(fn).parameters["timeout"].default,
                C.RUN_CEILING, fn)


class NodePacks(unittest.TestCase):
    """Issue #1747: the packs a workflow needs are declared in the
    catalog with pinned sources, the check guard holds every saved
    workflow to its declarations, and the doctor reads /object_info."""

    def test_the_check_guard_names_an_undeclared_class(self):
        from unittest import mock

        from depthdriver.core.check import workflow_node_problems

        row = {"id": "sd15", "file": "still/sd15.json", "nodes": []}
        with mock.patch.object(catalog, "workflows", lambda: [row]):
            problems = workflow_node_problems()
        self.assertTrue(any("IPAdapterAdvanced" in p for p in problems), problems)
        self.assertTrue(any("IPAdapterModelLoader" in p for p in problems), problems)

    def test_the_doctor_names_the_pack_for_a_missing_class(self):
        import contextlib
        from unittest import mock

        from depthdriver.setup import doctor as cli_main

        info = {cls: {} for cls in catalog.core_object_info()}  # core only: the pack classes are absent
        fake = unittest.mock.Mock()
        fake.object_info.return_value = info
        out = io.StringIO()
        cli_main._FIX[0] = 0
        try:
            with mock.patch.object(C.Client, "from_host", classmethod(lambda cls, host, wip=None: fake)), \
                    mock.patch.object(cli_main.profiles, "pick", lambda kind, models, prof: ("sdxl", "test")), \
                    contextlib.redirect_stdout(out):
                cli_main._doctor_nodes({}, None, {"id": "test"})
        finally:
            cli_main._FIX[0] = 0
        text = out.getvalue()
        self.assertIn("IPAdapterAdvanced", text)
        self.assertIn("ComfyUI_IPAdapter_plus", text)
        self.assertIn("a0f451a5113cf9becb0847b92884cb10cbdec0ef", text)


class GraphGuard(TempDirCase):
    """Issue #1757: every workflow case's planned graph — the exact
    graph drivers.run.plan() builds and the runner would queue — is
    checked against the trimmed core-node snapshot, so a fill or splice
    regression that ComfyUI would refuse fails here instead of on the
    GPU machine. Custom pack classes come from the catalog's nodes:
    declarations (issue #1747)."""

    def test_every_workflow_cases_planned_graph_passes(self):
        from depthdriver.drivers import run as run_driver
        from depthdriver.smoke import cases as cases_mod
        from depthdriver.smoke import fixtures as smoke_fixtures
        from depthdriver.smoke import runner as runner_mod

        base = Path(self.td.name)
        game = runner_mod.scratch_game(base / "scratch")
        fixture_paths = smoke_fixtures.build(base / "fx")
        checked = 0
        for case in cases_mod.derive_cases():
            if case.kind != "workflow":
                continue
            spec = case.run
            plan = run_driver.plan(
                game, spec["driver_kind"], workflow=spec["workflow"],
                type_id="item", step="art", seed=cases_mod.SEED,
                images=[fixture_paths[n] for n in spec["pictures"]] or None,
                mask=fixture_paths[spec["mask"]] if spec["mask"] else None,
                mesh=fixture_paths[spec["mesh"]] if spec["mesh"] else None,
                seconds=spec["seconds"], size=spec["size"], prompt=spec["prompt"],
                negative=spec.get("negative"), solo=bool(spec.get("solo")))
            problems = W.graph_problems(W.strip_meta(plan.api))
            self.assertEqual(problems, [], f"{case.id}: " + "; ".join(problems))
            checked += 1
        self.assertGreater(checked, 30)

    def test_the_guard_names_a_broken_graph(self):
        # Planted cases: the guard must be seen failing on the defects it
        # exists for — an unknown class, a missing required input, and a
        # link of the wrong type.
        unknown = {"1": {"class_type": "NoSuchNode", "inputs": {}}}
        self.assertTrue(any("NoSuchNode" in p for p in W.graph_problems(unknown)))
        missing = {"1": {"class_type": "KSampler", "inputs": {"model": ["2", 0]}},
                   "2": {"class_type": "CheckpointLoaderSimple",
                         "inputs": {"ckpt_name": "x.safetensors"}}}
        problems = W.graph_problems(missing)
        self.assertTrue(any("required input positive" in p for p in problems), problems)
        wrong_type = {"1": {"class_type": "VAEDecode", "inputs": {"samples": ["2", 0]}},
                      "2": {"class_type": "CheckpointLoaderSimple",
                            "inputs": {"ckpt_name": "x.safetensors"}}}
        problems = W.graph_problems(wrong_type)
        self.assertTrue(any("takes LATENT" in p for p in problems), problems)


class Splice(unittest.TestCase):
    """S2's compile: saved workflows spliced into one, each step's picture feeding the next."""

    @staticmethod
    def _doc(save: bool = True) -> dict:
        nodes = [
            {"id": 1, "type": "LoadImage", "title": "DD:image",
             "inputs": [{"name": "image", "link": None}],
             "outputs": [{"name": "IMAGE", "type": "IMAGE", "slot_index": 0, "links": [1]}],
             "properties": {"dd_widgets": ["image"]}, "widgets_values": ["dd-input.png"]},
            {"id": 2, "type": "WorkFoo", "title": "DD:prompt",
             "inputs": [{"name": "image", "type": "IMAGE", "link": 1}, {"name": "text", "type": "STRING", "link": None, "widget": {"name": "text"}}],
             "outputs": [{"name": "IMAGE", "type": "IMAGE", "slot_index": 0, "links": [2]}],
             "properties": {"dd_widgets": ["text"]}, "widgets_values": [""]},
        ]
        links = [[1, 1, 0, 2, 0, "IMAGE"]]
        if save:
            nodes.append({"id": 3, "type": "SaveImage", "title": "DD:save",
                          "inputs": [{"name": "images", "type": "IMAGE", "link": 2}],
                          "outputs": [],
                          "properties": {"dd_widgets": ["filename_prefix"]}, "widgets_values": ["dd/x"]})
            links.append([2, 2, 0, 3, 0, "IMAGE"])
        return {"id": "w", "revision": 0, "last_node_id": 3, "last_link_id": len(links),
                "nodes": nodes, "links": links, "groups": [], "config": {}, "extra": {}, "version": 0.4}

    def test_two_steps_become_one_workflow(self):
        out = W.splice([("one", self._doc()), ("two", self._doc())])
        nodes = {n["id"]: n for n in out["nodes"]}
        self.assertEqual(len(nodes), 4)  # one's save and two's picture input are gone
        self.assertEqual(len([n for n in nodes.values() if n["type"] == "SaveImage"]), 1)
        self.assertEqual(len([n for n in nodes.values() if n["type"] == "LoadImage"]), 1)
        self.assertEqual(W.inputs(out), ["DD:one.image", "DD:one.prompt", "DD:two.prompt", "DD:two.save"])
        two = next(n for n in nodes.values() if n.get("title") == "DD:two.prompt")
        link = two["inputs"][0]["link"]
        row = next(r for r in out["links"] if r[0] == link)
        one = next(n for n in nodes.values() if n.get("title") == "DD:one.prompt")
        self.assertEqual((row[1], row[3]), (one["id"], two["id"]), "two reads the picture one made")
        ids = [r[0] for r in out["links"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(out["extra"]["dd_compiled"], ["one", "two"])

    def test_a_step_that_saves_nothing_cannot_feed_the_next(self):
        with self.assertRaisesRegex(W.WorkflowError, "saves none"):
            W.splice([("one", self._doc(save=False)), ("two", self._doc())])

    def test_a_middle_step_that_saves_no_picture_is_not_skipped(self):
        with self.assertRaisesRegex(W.WorkflowError, "saves none"):
            W.splice([("a", self._doc()), ("b", self._doc(save=False)), ("c", self._doc())])

    def test_a_mesh_or_clip_in_the_middle_stays_a_separate_run(self):
        with self.assertRaisesRegex(W.WorkflowError, "3D model") as caught:
            W.splice([("a", self._doc()), ("b", self._doc(save=False)), ("c", self._doc())],
                     cables=[None, "mesh", None])
        self.assertIn("step b", str(caught.exception))
        self.assertIn("step c", str(caught.exception))
        self.assertIn("separate run", str(caught.exception))
        with self.assertRaisesRegex(W.WorkflowError, "a clip"):
            W.splice([("a", self._doc()), ("b", self._doc()), ("c", self._doc())],
                     cables=[None, "clip", None])

    def test_a_mesh_step_at_the_end_still_splices(self):
        out = W.splice([("a", self._doc()), ("b", self._doc(save=False))],
                       cables=[None, "mesh"])
        self.assertEqual(out["extra"]["dd_compiled"], ["a", "b"])

    def test_nothing_to_splice(self):
        with self.assertRaisesRegex(W.WorkflowError, "nothing to splice"):
            W.splice([])


class SentValues(unittest.TestCase):
    """Reading a fill back: the values a filled workflow actually holds, and the
    problems named when it does not hold the values it was filled with."""

    @staticmethod
    def _doc() -> dict:
        nodes = [
            {"id": 1, "type": "CLIPTextEncode", "title": "DD:prompt",
             "inputs": [], "outputs": [],
             "properties": {"dd_widgets": ["text"]}, "widgets_values": ["saved words"]},
            {"id": 2, "type": "KSampler", "title": "Sampler",
             "inputs": [], "outputs": [],
             "properties": {"dd_widgets": ["seed", "_control", "steps"],
                            "dd_inputs": {"DD:seed": "seed"}},
             "widgets_values": [1, "fixed", 20]},
            {"id": 3, "type": "SaveImage", "title": "DD:save",
             "inputs": [], "outputs": [],
             "properties": {"dd_widgets": ["filename_prefix"]}, "widgets_values": ["dd/x"]},
        ]
        return {"id": "w", "revision": 0, "last_node_id": 3, "last_link_id": 0,
                "nodes": nodes, "links": [], "groups": [], "config": {}, "extra": {}, "version": 0.4}

    def test_a_fill_reads_back_what_it_holds(self):
        ui = self._doc()
        api = W.to_api(ui, {"prompt": "job words", "seed": 42, "save": "dd/y"})
        self.assertEqual(W.sent_values(ui, api), {"prompt": "job words", "seed": 42, "save": "dd/y"})
        self.assertEqual(W.fill_problems(ui, api, {"prompt": "job words", "seed": 42, "save": "dd/y"}), [])

    def test_a_value_changed_on_the_way_in_is_named(self):
        ui = self._doc()
        api = W.to_api(ui, {"prompt": "job words", "seed": 42, "save": "dd/y"})
        _nid, node = W.by_title(api, "DD:prompt")
        node["inputs"]["text"] = "the workflow's own saved words"
        problems = W.fill_problems(ui, api, {"prompt": "job words", "seed": 42, "save": "dd/y"})
        self.assertEqual(len(problems), 1)
        self.assertIn("DD:prompt reached the model changed", problems[0])
        self.assertIn("job words", problems[0])

    def test_a_value_whose_node_is_switched_off_is_named(self):
        ui = self._doc()
        ui["nodes"][0]["mode"] = 2  # the prompt node is muted in the saved file
        api = W.to_api(ui, {"prompt": "job words", "seed": 42, "save": "dd/y"})
        problems = W.fill_problems(ui, api, {"prompt": "job words", "seed": 42, "save": "dd/y"})
        self.assertEqual(len(problems), 1)
        self.assertIn("DD:prompt never reached the model", problems[0])
        self.assertNotIn("prompt", W.sent_values(ui, api))

    def test_a_set_widgets_override_is_the_callers_own_word(self):
        ui = self._doc()
        sets = {"DD:prompt": {"text": "the caller's override"}}
        api = W.to_api(ui, {"prompt": "job words", "seed": 42, "save": "dd/y"}, set_widgets=sets)
        self.assertEqual(W.fill_problems(ui, api, {"prompt": "job words", "seed": 42, "save": "dd/y"},
                                         set_widgets=sets), [])
        self.assertEqual(W.sent_values(ui, api)["prompt"], "the caller's override")


class LoraSlot(unittest.TestCase):
    """The LoRA slot's fill (issue #2751): a loader that takes DD:lora as
    its own setting. A composed name stands on the node as a set value —
    lora_name takes the server's file-list type, and a STRING link
    feeding it is refused whole. A run that composes none splices the
    loader out: an empty name stands in no file list, and the model
    passes through on the graph that stood before the slot. The
    unfilled variant build keeps the slot standing, as it keeps every
    input."""

    @staticmethod
    def _doc() -> dict:
        nodes = [
            {"id": 1, "type": "UNETLoader", "title": "UNETLoader",
             "inputs": [{"name": "unet_name", "type": "STRING", "link": None,
                         "widget": {"name": "unet_name"}},
                        {"name": "weight_dtype", "type": "STRING", "link": None,
                         "widget": {"name": "weight_dtype"}}],
             "outputs": [{"name": "MODEL", "type": "MODEL", "slot_index": 0, "links": [3]}],
             "properties": {"dd_widgets": ["unet_name", "weight_dtype"]},
             "widgets_values": ["model.safetensors", "default"]},
            {"id": 20, "type": "LoraLoaderModelOnly", "title": "LoraLoaderModelOnly",
             "inputs": [{"name": "model", "type": "MODEL", "link": 3},
                        {"name": "lora_name", "type": "STRING", "link": None,
                         "widget": {"name": "lora_name"}},
                        {"name": "strength_model", "type": "FLOAT", "link": None,
                         "widget": {"name": "strength_model"}}],
             "outputs": [{"name": "MODEL", "type": "MODEL", "slot_index": 0, "links": [27]}],
             "properties": {"dd_widgets": ["lora_name", "strength_model"],
                            "dd_inputs": {"DD:lora": "lora_name",
                                          "DD:lora_strength": "strength_model"}},
             "widgets_values": ["", 0.0]},
            {"id": 6, "type": "CFGGuider", "title": "CFGGuider",
             "inputs": [{"name": "model", "type": "MODEL", "link": 27}],
             "outputs": [{"name": "GUIDER", "type": "GUIDER", "slot_index": 0, "links": []}],
             "properties": {"dd_widgets": ["cfg"]}, "widgets_values": [5.0]},
        ]
        return {"id": "w", "revision": 0, "last_node_id": 20, "last_link_id": 27,
                "nodes": nodes,
                "links": [[3, 1, 0, 20, 0, "MODEL"], [27, 20, 0, 6, 0, "MODEL"]],
                "groups": [], "config": {}, "extra": {}, "version": 0.4}

    def test_a_composed_name_stands_as_a_set_value(self):
        ui = self._doc()
        values = {"lora": "subject.safetensors", "lora_strength": 0.5}
        api = W.to_api(ui, values)
        loader = W.by_class(api, "LoraLoaderModelOnly")[0][1]
        self.assertEqual(loader["inputs"]["lora_name"], "subject.safetensors")
        self.assertEqual(loader["inputs"]["strength_model"], 0.5)
        self.assertEqual(loader["inputs"]["model"], ["1", 0])
        self.assertEqual(W.sent_values(ui, api), values)
        self.assertEqual(W.fill_problems(ui, api, values), [])

    def test_an_unfilled_slot_is_spliced_out_of_a_run_fill(self):
        ui = self._doc()
        api = W.to_api(ui, {})
        self.assertFalse(W.by_class(api, "LoraLoaderModelOnly"))
        guider = W.by_class(api, "CFGGuider")[0][1]
        self.assertEqual(guider["inputs"]["model"], ["1", 0])
        self.assertEqual(W.sent_values(ui, api), {})

    def test_the_unfilled_variant_keeps_the_slot_standing(self):
        ui = self._doc()
        api = W.to_api(ui, {}, keep_unfilled_pictures=True)
        loader = W.by_class(api, "LoraLoaderModelOnly")[0][1]
        self.assertEqual(loader["inputs"]["lora_name"], "")
        self.assertEqual(loader["inputs"]["strength_model"], 0.0)

    @staticmethod
    def _two_slot_doc() -> dict:
        """The one-slot doc with a second loader chained behind the
        first, titled DD:lora2 / DD:lora2_strength (issue #1820): the
        numbered-slot form a saved workflow declares a stack with."""
        doc = LoraSlot._doc()
        first = next(n for n in doc["nodes"] if n["type"] == "LoraLoaderModelOnly")
        second = json.loads(json.dumps(first))
        second["id"] = 21
        second["inputs"] = [{"name": "model", "type": "MODEL", "link": 28},
                            {"name": "lora_name", "type": "STRING", "link": None,
                             "widget": {"name": "lora_name"}},
                            {"name": "strength_model", "type": "FLOAT", "link": None,
                             "widget": {"name": "strength_model"}}]
        second["outputs"] = [{"name": "MODEL", "type": "MODEL", "slot_index": 0, "links": [27]}]
        second["properties"] = {"dd_widgets": ["lora_name", "strength_model"],
                                "dd_inputs": {"DD:lora2": "lora_name",
                                              "DD:lora2_strength": "strength_model"}}
        first["outputs"] = [{"name": "MODEL", "type": "MODEL", "slot_index": 0, "links": [28]}]
        doc["nodes"].append(second)
        doc["links"] = [[3, 1, 0, 20, 0, "MODEL"], [28, 20, 0, 21, 0, "MODEL"],
                        [27, 21, 0, 6, 0, "MODEL"]]
        doc["last_node_id"] = 21
        doc["last_link_id"] = 28
        return doc

    def test_a_stack_fills_both_slots_in_order(self):
        ui = self._two_slot_doc()
        values = {"lora": "first.safetensors", "lora_strength": 0.5,
                  "lora2": "second.safetensors", "lora2_strength": 0.25}
        api = W.to_api(ui, values)
        loaders = W.by_class(api, "LoraLoaderModelOnly")
        self.assertEqual(len(loaders), 2)
        by_name = {n["inputs"]["lora_name"]: n for _id, n in loaders}
        self.assertEqual(by_name["first.safetensors"]["inputs"]["strength_model"], 0.5)
        self.assertEqual(by_name["second.safetensors"]["inputs"]["strength_model"], 0.25)
        # The chain stands: unet -> first -> second -> guider.
        self.assertEqual(by_name["second.safetensors"]["inputs"]["model"], ["20", 0])
        self.assertEqual(W.sent_values(ui, api), values)
        self.assertEqual(W.fill_problems(ui, api, values), [])

    def test_an_unfilled_second_slot_is_spliced_and_the_chain_rewired(self):
        ui = self._two_slot_doc()
        api = W.to_api(ui, {"lora": "first.safetensors", "lora_strength": 0.5})
        loaders = W.by_class(api, "LoraLoaderModelOnly")
        self.assertEqual(len(loaders), 1)
        self.assertEqual(loaders[0][1]["inputs"]["lora_name"], "first.safetensors")
        guider = W.by_class(api, "CFGGuider")[0][1]
        self.assertEqual(guider["inputs"]["model"], [loaders[0][0], 0])


class SavedWorkflows(unittest.TestCase):
    def test_every_catalog_file_loads_and_fills(self):
        for w in catalog.workflows():
            if not w.get("file"):
                continue
            ui = W.load(WF / w["file"])
            self.assertEqual(W.problems(ui), [], w["id"])
            ins = W.inputs(ui)
            self.assertIn("DD:save", ins, w["id"])
            api = W.to_api(ui, {"prompt": "p", "negative": "n", "seed": 3, "save": "dd/x"})
            self.assertNotIn("fixed", json.dumps({k: v["inputs"] for k, v in api.items()}), w["id"])
            self.assertFalse([n for n in api.values() if n["class_type"] == "LoadImage"], f"{w['id']}: unfilled picture kept")

    def test_audio_seconds_land_on_both_length_holders(self):
        """Issue #617: the ACE-Step case's 30 s file came back as two
        clipped bursts, then silence, and the first suspect was the
        fill — DD:seconds has to land on BOTH places a saved audio
        graph holds its length (the ACE-Step encoder's `duration`,
        which budgets the planner's audio codes at 5 per second, and
        the empty latent's `seconds`, which sizes the waveform), and
        the two must agree, or the plan and the piece are different
        lengths. The trace cleared the fill (this test pins that): a
        run's seconds reach both holders unchanged, and one seed names
        the planner and the sampler together. Stable Audio's graph
        holds its length the same two ways (conditioning
        `seconds_total` and the latent's `seconds`) and is pinned
        beside it. What the planner plans at a given seed is the
        model's side of the graph, not the fill's — see #617 for the
        probe that decides that side."""
        checks = {
            "ace-step-1.5-turbo": (30.0, {"TextEncodeAceStepAudio1.5": "duration",
                                          "EmptyAceStep1.5LatentAudio": "seconds"}),
            "stable-audio-3": (8.0, {"ConditioningStableAudio": "seconds_total",
                                     "EmptyLatentAudio": "seconds"}),
        }
        for wid, (seconds, holders) in checks.items():
            w = next(row for row in catalog.workflows() if row["id"] == wid)
            ui = W.load(WF / w["file"])
            values = {"prompt": "p", "seed": 4242, "seconds": seconds, "save": "dd/x"}
            api = W.to_api(ui, values)
            self.assertEqual(W.fill_problems(ui, api, values), [], wid)
            for node in api.values():
                widget = holders.get(node["class_type"])
                if widget is not None:
                    self.assertEqual(node["inputs"][widget], seconds,
                                     f"{wid}: {node['class_type']}.{widget}")
            seeds = [node["inputs"]["seed"] for node in api.values() if "seed" in node["inputs"]]
            self.assertEqual(seeds, [4242] * len(seeds), wid)
        # The ACE-Step graph runs with its planner on (the template's
        # setting): the codes are what decide where sound happens in
        # the piece, which is why a silent stretch is a plan to
        # investigate on the model side, not a length mismatch.
        w = next(row for row in catalog.workflows() if row["id"] == "ace-step-1.5-turbo")
        api = W.to_api(W.load(WF / w["file"]), {"prompt": "p", "seed": 1, "seconds": 30.0, "save": "dd/x"})
        encoder = next(n for n in api.values() if n["class_type"] == "TextEncodeAceStepAudio1.5")
        self.assertIs(encoder["inputs"]["generate_audio_codes"], True)

    def test_saved_files_are_empty(self):
        # The words a text encoder performs — its text, tags or lyrics —
        # are saved empty in every workflow file: a run fills them, and
        # words saved in the file would leak into every generation.
        # Settings saved on the same node are not words: ACE-Step 1.5's
        # encoder carries its time signature, language and key as
        # selections, the way a sampler carries its sampler's name.
        performed = {"text", "tags", "lyrics"}
        for path in WF.rglob("*.json"):
            if path.parent == WF / "api":
                continue  # generated API-format variants, not saved UI files (test_workflow_variants)
            doc = json.loads(path.read_text())
            for node in doc["nodes"]:
                if "TextEncode" not in node["type"]:
                    continue
                names = [i["widget"]["name"] for i in node.get("inputs") or [] if i.get("widget")]
                values = node["widgets_values"]
                if len(names) != len(values):
                    names = ["text"] * len(values)  # unnamed widgets: every string counts as words
                for name, value in zip(names, values):
                    if name in performed and isinstance(value, str):
                        self.assertFalse(value.strip(), f"{path.name}: {name} saved with words in it")

    def test_picture_inputs_sort_in_slot_order(self):
        ui = {"nodes": [
            {"type": "LoadImage", "title": "DD:image10"},
            {"type": "LoadImage", "title": "DD:image2"},
            {"type": "CLIPTextEncode", "title": "DD:prompt"},
            {"type": "LoadImage", "title": "DD:image"},
            {"type": "LoadImageMask", "title": "DD:mask10"},
            {"type": "LoadImageMask", "title": "DD:mask2"},
        ]}
        self.assertEqual(W.inputs(ui), ["DD:image", "DD:image2", "DD:image10", "DD:mask2", "DD:mask10", "DD:prompt"])

    def test_catalog_inputs_match_the_files(self):
        for w in catalog.workflows():
            if not w.get("file"):
                continue
            self.assertEqual(sorted(w.get("inputs") or []), W.inputs(W.load(WF / w["file"])), w["id"])

    def test_catalog_weights_match_the_files(self):
        for w in catalog.workflows():
            if not w.get("file"):
                continue
            ui = W.load(WF / w["file"])
            loaded = {v for n in ui.get("nodes") or [] for v in (n.get("widgets_values") or [])
                      if isinstance(v, str) and v.endswith((".safetensors", ".pth"))}
            self.assertEqual(set((w.get("models") or {}).get("files") or []), loaded, w["id"])

    def test_mask_slot_is_dropped_when_empty_and_filled_when_given(self):
        ui = {"nodes": [
            {"id": 1, "type": "LoadImageMask", "title": "DD:mask",
             "inputs": [{"name": "image", "link": None}],
             "outputs": [{"name": "MASK", "links": [1]}],
             "properties": {"dd_widgets": ["image"]}, "widgets_values": ["dd-input.png"]},
            {"id": 2, "type": "LoadImage", "title": "DD:image",
             "inputs": [{"name": "image", "link": None}],
             "outputs": [{"name": "IMAGE", "links": [2]}],
             "properties": {"dd_widgets": ["image"]}, "widgets_values": ["dd-input.png"]},
            {"id": 3, "type": "InpaintFoo", "title": "Edit",
             "inputs": [{"name": "mask", "link": 1}, {"name": "image", "link": 2}],
             "outputs": [{"name": "IMAGE", "links": [3]}],
             "properties": {"dd_widgets": []}, "widgets_values": []},
            {"id": 4, "type": "SaveImage", "title": "DD:save",
             "inputs": [{"name": "images", "link": 3}],
             "properties": {"dd_widgets": ["filename_prefix"]}, "widgets_values": ["dd/m"]},
        ], "links": [[1, 1, 0, 3, 0, "MASK"], [2, 2, 0, 3, 1, "IMAGE"], [3, 3, 0, 4, 0, "IMAGE"]]}
        empty = W.to_api(ui, {"image": "a.png", "save": "dd/m"})
        self.assertNotIn("1", empty)
        self.assertNotIn("mask", empty["3"]["inputs"])
        self.assertEqual(empty["3"]["inputs"]["image"], ["2", 0])
        filled = W.to_api(ui, {"image": "a.png", "mask": "m.png", "save": "dd/m"})
        self.assertEqual(filled["1"]["inputs"]["image"], "m.png")
        self.assertEqual(filled["3"]["inputs"]["mask"], ["1", 0])

    def test_qwen_text_still(self):
        ui = W.load(WF / "still/qwen-int8.json")
        api = W.qwen_references(W.to_api(ui, {"prompt": "A figure.", "negative": "blur", "seed": 4, "save": "dd/s"}), 0, size=256)
        sampler = W.by_class(api, "KSampler")[0][1]
        enc_id, enc = W.by_title(api, "DD:prompt")
        self.assertEqual(sampler["inputs"]["negative"], [enc_id, 1])
        self.assertEqual(enc["inputs"]["prompt"], "A figure.")
        self.assertEqual(enc["inputs"]["resolution"], 256)
        self.assertEqual(len([n for n in api.values() if n["class_type"] == "TextEncodeQwenImage21"]), 1)
        self.assertEqual(sampler["inputs"]["seed"], 4)
        self.assertEqual(C.weights_of(api), "qwen3vl_8b_int8_convrot.safetensors|" + QWEN)

    def test_qwen_references_bind_in_order_and_drop_the_rest(self):
        ui = W.load(WF / "edit/qwen-int8-edit.json")
        api = W.to_api(ui, {"prompt": "Change it.", "negative": "blur", "seed": 2, "save": "dd/e",
                            "image": "a.png", "image2": "b.png"})
        api = W.qwen_references(api, 2, negative="blur", match_size=True)
        loads = [n["inputs"]["image"] for n in api.values() if n["class_type"] == "LoadImage"]
        self.assertEqual(loads, ["a.png", "b.png"])
        main_id, main = W.by_title(api, "DD:prompt")
        neg_id, neg = W.by_title(api, "DD:negative")
        self.assertEqual(main["inputs"]["resolution"], 0)
        self.assertTrue(any(k.startswith("images.") for k in main["inputs"]))
        self.assertFalse("vae" in neg["inputs"] or any(k.startswith("images.") for k in neg["inputs"]))
        self.assertEqual(W.by_class(api, "KSampler")[0][1]["inputs"]["negative"], [neg_id, 0])

    def test_klein_edit_reference_chain_shortens_with_the_pictures_given(self):
        # The Klein edit chains its three reference slots through VAEEncode +
        # ReferenceLatent nodes. A run that gives fewer pictures must lose the
        # whole stranded tail of the chain — a VAEEncode left standing with no
        # pixels is the prompt ComfyUI refuses — and the conditioning must
        # still reach the guider through the references that remain.
        ui = W.load(WF / "edit/klein-base-4b-edit.json")
        base = {"prompt": "Change it.", "negative": "", "seed": 3, "save": "dd/e"}
        slots = ("image", "image2", "image3")
        for count in range(4):
            vals = dict(base, **{slot: f"p{i}.png" for i, slot in enumerate(slots[:count])})
            api = W.to_api(ui, vals)
            encodes = [n for n in api.values() if n["class_type"] == "VAEEncode"]
            self.assertEqual(len(encodes), count, f"{count} pictures")
            for enc in encodes:
                self.assertIn("pixels", enc["inputs"], f"{count} pictures: a stranded VAEEncode survived")
            refs = [n for n in api.values() if n["class_type"] == "ReferenceLatent"]
            self.assertEqual(len(refs), count, f"{count} pictures")
            for ref in refs:
                self.assertIn("latent", ref["inputs"])
                self.assertIn("conditioning", ref["inputs"])
            method_id, method = W.by_class(api, "FluxKontextMultiReferenceLatentMethod")[0]
            guider = W.by_class(api, "CFGGuider")[0][1]
            self.assertEqual(guider["inputs"]["positive"], [method_id, 0])
            if count:
                last = [nid for nid, n in api.items() if n["class_type"] == "ReferenceLatent"][-1]
                self.assertEqual(method["inputs"]["conditioning"], [last, 0])
            else:
                src = api[method["inputs"]["conditioning"][0]]
                self.assertEqual(src["class_type"], "CLIPTextEncode")

    def test_klein_edit_reference_chain_splices_a_gap(self):
        # image and image3 without image2: the middle link drops out and the
        # third reference's latent joins the chain after the first.
        ui = W.load(WF / "edit/klein-base-4b-edit.json")
        api = W.to_api(ui, {"prompt": "Change it.", "negative": "", "seed": 3, "save": "dd/e",
                            "image": "a.png", "image3": "c.png"})
        refs = {nid: n for nid, n in api.items() if n["class_type"] == "ReferenceLatent"}
        self.assertEqual(sorted(refs), ["30", "32"])
        self.assertEqual(refs["32"]["inputs"]["conditioning"], ["30", 0])
        self.assertEqual(refs["32"]["inputs"]["latent"], ["19", 0])

    def test_krea_still_references_reach_the_text_encode(self):
        # The Krea still wires its reference slots into the text encode the
        # way the Krea edit file does. Given pictures, all three land on the
        # encode; given none, the encode stands on clip + prompt alone and
        # the multi-reference method still feeds the guider — a text-only
        # run from the same saved file.
        ui = W.load(WF / "still/krea2-turbo.json")
        base = {"prompt": "A figure.", "negative": "", "seed": 3, "save": "dd/s",
                "width": 512, "height": 512, "steps": 8}
        api = W.to_api(ui, dict(base, image="a.png", image2="b.png", image3="c.png"))
        enc = W.by_class(api, "TextEncodeQwenImageEditPlus")[0][1]
        self.assertEqual(enc["inputs"]["image1"], ["20", 0])
        self.assertEqual(enc["inputs"]["image2"], ["21", 0])
        self.assertEqual(enc["inputs"]["image3"], ["22", 0])
        api = W.to_api(ui, base)
        self.assertEqual([n for n in api.values() if n["class_type"] == "LoadImage"], [])
        enc = W.by_class(api, "TextEncodeQwenImageEditPlus")[0][1]
        self.assertFalse(any(k.startswith("image") for k in enc["inputs"]))
        method_id, _ = W.by_class(api, "FluxKontextMultiReferenceLatentMethod")[0]
        guider = W.by_class(api, "CFGGuider")[0][1]
        self.assertEqual(guider["inputs"]["positive"], [method_id, 0])

    def test_zimage_still_control_chain_splices_out_without_a_picture(self):
        # The Z-Image still's Fun ControlNet chain reads one reference
        # picture. Given the picture, the chain stands between the sampling
        # patch and the guidance; given none, the control node — a model
        # pass-through left with no image — is spliced out and the guidance
        # reads the patched model directly, so the file also runs text-only.
        ui = W.load(WF / "still/zimage-turbo.json")
        base = {"prompt": "A figure.", "negative": "", "seed": 3, "save": "dd/s",
                "width": 512, "height": 512, "steps": 8}
        api = W.to_api(ui, dict(base, image="a.png"))
        ctl = W.by_class(api, "QwenImageDiffsynthControlnet")[0][1]
        self.assertEqual(ctl["inputs"]["image"], ["11", 0])
        self.assertEqual(ctl["inputs"]["model"], ["4", 0])
        nag = W.by_class(api, "NAGuidance")[0][1]
        self.assertEqual(nag["inputs"]["model"], ["14", 0])
        api = W.to_api(ui, base)
        self.assertEqual([n for n in api.values() if n["class_type"] == "QwenImageDiffsynthControlnet"], [])
        self.assertEqual([n for n in api.values() if n["class_type"] == "ModelPatchLoader"], [])
        nag = W.by_class(api, "NAGuidance")[0][1]
        self.assertEqual(nag["inputs"]["model"], ["4", 0])

    def test_sdxl_still_ipadapter_chain_splices_out_without_a_picture(self):
        # The SDXL still's IPAdapter chain reads one reference picture.
        # Given the picture, the adapter patches the model the sampler
        # reads; given none, the apply node — a model pass-through left
        # with no image — is spliced out with its loader, and the sampler
        # reads the checkpoint directly, so the file also runs text-only
        # (and never loads the adapter files to do it).
        ui = W.load(WF / "still/sdxl.json")
        base = {"prompt": "A figure.", "negative": "", "seed": 3, "save": "dd/s",
                "width": 1024, "height": 1024, "steps": 25}
        api = W.to_api(ui, dict(base, image="ref.png"))
        ipa_id, ipa = W.by_class(api, "IPAdapterAdvanced")[0]
        self.assertEqual(ipa["inputs"]["image"], ["20", 0])
        self.assertEqual(ipa["inputs"]["ipadapter"], ["21", 0])
        self.assertEqual(ipa["inputs"]["clip_vision"], ["23", 0])
        self.assertEqual(ipa["inputs"]["model"], ["1", 0])
        ks = W.by_class(api, "KSampler")[0][1]
        self.assertEqual(ks["inputs"]["model"], [ipa_id, 0])
        api = W.to_api(ui, base)
        for gone in ("IPAdapterAdvanced", "IPAdapterModelLoader", "CLIPVisionLoader"):
            self.assertEqual([n for n in api.values() if n["class_type"] == gone], [], gone)
        ks = W.by_class(api, "KSampler")[0][1]
        self.assertEqual(ks["inputs"]["model"], ["1", 0])

    def test_sdxl_turbo_still_ipadapter_chain_splices_out_without_a_picture(self):
        # The SDXL Turbo still carries the same IPAdapter chain as the
        # SDXL still (issue #301): the distilled graph differs only in
        # its sampler settings and its checkpoint VAE, so the chain
        # stands and splices the same way — given the picture the
        # adapter patches the model the sampler reads; given none, the
        # whole chain drops and the sampler reads the checkpoint
        # directly, so the file also runs text-only.
        ui = W.load(WF / "still/sdxl-turbo.json")
        base = {"prompt": "A figure.", "seed": 3, "save": "dd/t",
                "width": 512, "height": 512, "steps": 4}
        api = W.to_api(ui, dict(base, image="ref.png"))
        ipa_id, ipa = W.by_class(api, "IPAdapterAdvanced")[0]
        self.assertEqual(ipa["inputs"]["image"], ["20", 0])
        self.assertEqual(ipa["inputs"]["ipadapter"], ["21", 0])
        self.assertEqual(ipa["inputs"]["clip_vision"], ["23", 0])
        self.assertEqual(ipa["inputs"]["model"], ["1", 0])
        ks = W.by_class(api, "KSampler")[0][1]
        self.assertEqual(ks["inputs"]["model"], [ipa_id, 0])
        self.assertEqual(ks["inputs"]["cfg"], 1.0)
        self.assertEqual(ks["inputs"]["steps"], 4)
        api = W.to_api(ui, base)
        for gone in ("IPAdapterAdvanced", "IPAdapterModelLoader", "CLIPVisionLoader"):
            self.assertEqual([n for n in api.values() if n["class_type"] == gone], [], gone)
        ks = W.by_class(api, "KSampler")[0][1]
        self.assertEqual(ks["inputs"]["model"], ["1", 0])

    def test_sd15_edit_ipadapter_reads_the_second_picture(self):
        # The SD 1.5 edit's reference is its second picture slot: the
        # first is the picture being repainted. Given both, the adapter
        # stands in the model chain; given only the source, the chain
        # splices out and the repaint runs as it always did.
        ui = W.load(WF / "edit/sd15-edit.json")
        base = {"prompt": "Repaint it.", "negative": "", "seed": 3, "save": "dd/e",
                "steps": 20, "strength": 0.75, "image": "src.png"}
        api = W.to_api(ui, dict(base, image2="ref.png"))
        ipa = W.by_class(api, "IPAdapterAdvanced")[0][1]
        self.assertEqual(ipa["inputs"]["image"], ["20", 0])
        api = W.to_api(ui, base)
        for gone in ("IPAdapterAdvanced", "IPAdapterModelLoader", "CLIPVisionLoader"):
            self.assertEqual([n for n in api.values() if n["class_type"] == gone], [], gone)
        enc = W.by_class(api, "VAEEncode")[0][1]
        self.assertEqual(enc["inputs"]["pixels"], ["11", 0])

    def test_set_widgets_by_title(self):
        ui = W.load(WF / "review/qwen3-vl-int8.json")
        api = W.to_api(ui, {"image": "p.png", "prompt": "Name one color.", "save": "dd/r", "max_length": 16384},
                       set_widgets={"Crop": {"width": 64}, "Filter": {"switch": True}})
        self.assertEqual(W.by_title(api, "Crop")[1]["inputs"]["width"], 64)
        self.assertIs(W.by_title(api, "Filter")[1]["inputs"]["switch"], True)
        self.assertEqual(W.by_title(api, "DD:prompt")[1]["inputs"]["max_length"], 16384)
        with self.assertRaises(W.WorkflowError):
            W.to_api(ui, {}, set_widgets={"Nope": {"x": 1}})

    def test_hi3d_passes(self):
        ui = W.load(WF / "refine/hi3d-int8.json")
        base = {"image": "still.png", "mesh": "m.glb", "save": "dd/r", "seed": 9}
        api = W.hi3d_passes(W.to_api(ui, base), ("1024",))
        self.assertEqual([n for n in api if api[n]["class_type"] == "Hi3DRefineStage"], ["33"])
        self.assertEqual(api["33"]["inputs"]["mesh"], ["24", 0])
        save = W.by_class(api, "SaveGLB")[0][1]
        self.assertEqual(save["inputs"]["mesh"], ["35", 0])
        full = W.hi3d_passes(W.to_api(ui, base), ("512", "1024", "1536"), seed=5)
        self.assertEqual(full["33"]["inputs"]["mesh"], ["32", 0])
        self.assertEqual(W.by_class(full, "SaveGLB")[0][1]["inputs"]["mesh"], ["38", 0])
        self.assertEqual(full["31"]["inputs"]["seed"], 5)
        with self.assertRaises(W.WorkflowError):
            W.hi3d_passes(W.to_api(ui, base), ("2048",))

    def test_multiview_needs_four(self):
        ui = W.load(WF / "mesh/hunyuan-2.0-mv.json")
        self.assertEqual(W.picture_slots(ui), ["image", "image2", "image3", "image4"])
        api = W.to_api(ui, {"image": "f.png", "image2": "l.png", "image3": "b.png", "image4": "r.png", "seed": 0, "save": "x"})
        self.assertEqual(len(W.by_class(api, "LoadImage")), 4)

    def test_object_info_names_a_plain_comfy_file(self):
        ui = {"nodes": [{"id": 1, "type": "KSampler", "title": "DD:seed", "inputs": [{"name": "model", "link": 1}],
                         "widgets_values": [5, "randomize", 20, 7.0, "euler", "normal", 1.0]}], "links": []}
        info = {"KSampler": {"input": {"required": {"model": ["MODEL"], "seed": ["INT", {"control_after_generate": True}],
                                                    "steps": ["INT", {}], "cfg": ["FLOAT", {}], "sampler_name": [["euler"]],
                                                    "scheduler": [["normal"]], "denoise": ["FLOAT", {}]}}}}
        api = W.to_api(ui, {"seed": 11}, object_info=info)
        self.assertEqual(api["1"]["inputs"]["seed"], 11)
        self.assertEqual(api["1"]["inputs"]["steps"], 20)
        with self.assertRaises(W.WorkflowError):
            W.to_api(ui, {"seed": 1})

    def test_api_to_ui_round_trip(self):
        api = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "u.safetensors"}},
               "2": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "seed": 1, "steps": 4}},
               "3": {"class_type": "SaveImage", "inputs": {"images": ["2", 0], "filename_prefix": "x"}}}
        ui = W.api_to_ui("t", api, titles={"2": "DD:seed", "3": "DD:save"}, note="n")
        back = W.strip_meta(W.to_api(ui, {"seed": 7, "save": "dd/t"}))
        self.assertEqual(back["2"]["inputs"], {"seed": 7, "steps": 4, "model": ["1", 0]})
        self.assertEqual(back["3"]["inputs"]["filename_prefix"], "dd/t")


class ClearOutputs(TempDirCase):
    """Issue #2916: a finished run clears its own server-side outputs
    at its close — exactly the files its history item names, from the
    output folder the host file names, and nothing else."""

    def setUp(self):
        super().setUp()
        self.out = Path(self.td.name) / "output"
        (self.out / "dd").mkdir(parents=True)
        self.client = C.Client("http://127.0.0.1:9", output_dir=self.out)

    def put(self, rel: str, data: bytes = b"x") -> Path:
        path = self.out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_clears_exactly_the_runs_own_output_rows(self):
        mine = self.put("dd/gold-art_00001_.png", b"12345")
        text = self.put("dd/gold-art_00001_.txt", b"note")
        other = self.put("dd/other-art_00001_.png", b"keep")
        stray = self.put("loose.png", b"keep")
        item = {"outputs": {
            "3": {"images": [{"filename": "gold-art_00001_.png", "subfolder": "dd", "type": "output"}]},
            "7": {"text": [{"filename": "gold-art_00001_.txt", "subfolder": "dd", "type": "output"}]},
            "9": {"images": [{"filename": "gold-art_00001_.png", "subfolder": "dd", "type": "output"}]},
        }}
        account = self.client.clear_outputs(item)
        self.assertEqual(account["named"], 2, "the same file named by two nodes is one file")
        self.assertEqual(account["cleared"], 2)
        self.assertEqual(account["bytes"], 9)
        self.assertEqual(account["left"], [])
        self.assertFalse(mine.exists())
        self.assertFalse(text.exists())
        self.assertTrue(other.exists(), "another run's output is never this run's to clear")
        self.assertTrue(stray.exists(), "a file no run named is never cleared")

    def test_temp_rows_and_untyped_rows(self):
        temp = self.put("dd/preview_00001_.png")
        plain = self.put("dd/gold-art_00002_.png")
        item = {"outputs": {
            "1": {"images": [{"filename": "preview_00001_.png", "subfolder": "dd", "type": "temp"}]},
            "2": {"images": [{"filename": "gold-art_00002_.png", "subfolder": "dd"}]},
        }}
        account = self.client.clear_outputs(item)
        self.assertEqual(account["named"], 1, "a temp row names the temp folder, not the output folder")
        self.assertEqual(account["cleared"], 1)
        self.assertTrue(temp.exists())
        self.assertFalse(plain.exists(), "a row with no type stands as output")

    def test_no_folder_named_names_the_residue(self):
        client = C.Client("http://127.0.0.1:9")
        item = {"outputs": {"1": {"images": [{"filename": "a.png", "subfolder": "dd", "type": "output"}]}}}
        account = client.clear_outputs(item)
        self.assertIsNone(account["folder"])
        self.assertEqual(account["cleared"], 0)
        self.assertEqual([row["file"] for row in account["left"]], ["dd/a.png"])
        self.assertIn("no ComfyUI output folder", account["left"][0]["why"])

    def test_an_unreachable_folder_names_the_residue(self):
        client = C.Client("http://127.0.0.1:9", output_dir=Path(self.td.name) / "elsewhere" / "output")
        item = {"outputs": {"1": {"images": [{"filename": "a.png", "subfolder": "dd", "type": "output"}]}}}
        account = client.clear_outputs(item)
        self.assertEqual(account["cleared"], 0)
        self.assertEqual(len(account["left"]), 1)
        self.assertIn("not reachable", account["left"][0]["why"])

    def test_a_row_escaping_the_folder_is_refused_and_named(self):
        outside = Path(self.td.name) / "outside.png"
        outside.write_bytes(b"keep")
        item = {"outputs": {"1": {"images": [{"filename": "outside.png", "subfolder": "..", "type": "output"}]}}}
        account = self.client.clear_outputs(item)
        self.assertEqual(account["cleared"], 0)
        self.assertEqual(len(account["left"]), 1)
        self.assertIn("outside the output folder", account["left"][0]["why"])
        self.assertTrue(outside.exists())

    def test_an_already_gone_file_counts_as_cleared(self):
        item = {"outputs": {"1": {"images": [{"filename": "gone.png", "subfolder": "dd", "type": "output"}]}}}
        account = self.client.clear_outputs(item)
        self.assertEqual(account["cleared"], 1)
        self.assertEqual(account["bytes"], 0)
        self.assertEqual(account["left"], [])

    def test_output_rows_reads_every_key_and_skips_unshaped_rows(self):
        item = {"outputs": {
            "1": {"text": ['{"checks": []}']},
            "2": {"images": [{"filename": "a.png", "subfolder": "dd", "type": "output"}],
                  "audio": [{"filename": "b.wav", "subfolder": "", "type": "output"}]},
            "3": {"weird": [{"filename": "c.bin", "subfolder": "", "type": "output"}]},
        }}
        rows = C.Client.output_rows(item)
        self.assertEqual([r["filename"] for r in rows], ["a.png", "b.wav", "c.bin"])


if __name__ == "__main__":
    unittest.main()
