"""The resident MCP service (issue #2033): the stdio server's `Server`
served as one long-lived process on unix sockets.

Drives the real service over real sockets against a fresh copy of the
minigame fixture: the read-only endpoint answers reads and refuses
writes the way a read-only spawn does, the write endpoint writes, and
two write calls issued at the same moment both land — the service
serializes the store's writes through one lock, so concurrency is a
queue, never a race.
"""
import json
import socket
import threading
import time
from pathlib import Path

from depthdriver.config.load import load_game
from depthdriver.mcp.service import McpService, socket_paths, store_key
from depthdriver.studio.backend import Backend
from tests.helpers import GameCase, TempDirCase


class _Client:
    """One connection to one endpoint: newline JSON-RPC, as the
    connector client's session speaks it to a spawned server."""

    def __init__(self, path: Path):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(str(path))
        self.stream = self.sock.makefile("rw", encoding="utf-8", newline="\n")
        self.seq = 0

    def rpc(self, method, params=None):
        self.seq += 1
        self.stream.write(json.dumps({"jsonrpc": "2.0", "id": self.seq,
                                      "method": method, "params": params or {}}) + "\n")
        self.stream.flush()
        while True:
            row = json.loads(self.stream.readline())
            if row.get("id") == self.seq:
                return row

    def call(self, name, args):
        row = self.rpc("tools/call", {"name": name, "arguments": args})
        return row["result"]

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class McpServiceCase(GameCase, TempDirCase):
    def setUp(self):
        GameCase.setUp(self)
        TempDirCase.setUp(self)
        self.game = load_game(self.root)
        self.backend = Backend(self.game)
        self.store = self.backend.store
        self.store.create("hero", "Hero", "hero")
        self.socket_dir = Path(self.td.name) / "socks"
        self.service = McpService(self.root, by="muse", socket_dir=self.socket_dir,
                                  backend=self.backend)
        self.thread = threading.Thread(target=self.service.serve_forever, daemon=True)
        self.thread.start()
        self.paths = socket_paths(self.root, self.socket_dir)
        for path in self.paths.values():
            for _ in range(200):
                if path.exists():
                    break
                time.sleep(0.05)
            self.assertTrue(path.exists(), path)

    def tearDown(self):
        self.service.stop()
        TempDirCase.tearDown(self)
        super().tearDown()

    def client(self, mode):
        client = _Client(self.paths[mode])
        hello = client.rpc("initialize", {"protocolVersion": "2024-11-05",
                                          "capabilities": {},
                                          "clientInfo": {"name": "test", "version": "1"}})
        self.assertEqual(hello["result"]["serverInfo"]["name"], "depthdriver")
        return client


class TestEndpoints(McpServiceCase):
    def test_read_endpoint_reads_and_refuses_writes(self):
        before = self.store.load("hero")
        client = self.client("ro")
        tools = client.rpc("tools/list")["result"]["tools"]
        self.assertIn("subjects", [t["name"] for t in tools])
        got = client.call("subjects", {"op": "get", "type": "hero", "id": "hero"})
        self.assertEqual(json.loads(got["content"][0]["text"])["name"], "Hero")
        refused = client.call("subjects", {"op": "set", "type": "hero", "id": "hero",
                                           "path": "lore.description", "value": "x"})
        self.assertTrue(refused.get("isError"))
        self.assertIn("read-only", refused["content"][0]["text"])
        client.close()
        self.assertEqual(self.store.load("hero"), before)

    def test_write_endpoint_writes(self):
        client = self.client("rw")
        doc = client.call("subjects", {"op": "set", "type": "hero", "id": "hero",
                                       "path": "lore.description",
                                       "value": "A brave keeper."})
        self.assertFalse(doc.get("isError"), doc)
        client.close()
        self.assertEqual(self.store.load("hero")["facets"]["lore"]["description"],
                         "A brave keeper.")

    def test_concurrent_writes_both_land(self):
        """Two write calls in flight at the same moment, against two
        fields of one subject: both succeed and both values stand —
        the service's one lock makes the second wait its turn instead
        of racing the store."""
        barrier = threading.Barrier(2)
        outcomes = {}

        def write(tag, path, value):
            client = self.client("rw")
            barrier.wait(timeout=30)
            outcomes[tag] = client.call(
                "subjects", {"op": "set", "type": "hero", "id": "hero",
                             "path": path, "value": value})
            client.close()

        threads = [threading.Thread(target=write, args=("a", "lore.description", "first")),
                   threading.Thread(target=write, args=("b", "tags", "second"))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        self.assertEqual({tag: bool(out.get("isError")) for tag, out in outcomes.items()},
                         {"a": False, "b": False})
        hero = self.store.load("hero")
        self.assertEqual(hero["facets"]["lore"]["description"], "first")
        self.assertEqual(hero["facets"]["tags"], ["second"])


class TestDerivation(TempDirCase):
    def test_socket_paths_are_stable_and_split_by_mode(self):
        root = Path(self.td.name) / "game"
        first = socket_paths(root, Path(self.td.name))
        second = socket_paths(root, Path(self.td.name))
        self.assertEqual(first, second)
        self.assertNotEqual(first["ro"], first["rw"])
        self.assertEqual(store_key(root), store_key(root))
        other = socket_paths(Path(self.td.name) / "other-game", Path(self.td.name))
        self.assertNotEqual(first["ro"], other["ro"])
