"""The served demo (issue #2456): the demo serve's public name.

The population build and the demo backend's behaviour are read at the
demo's own public address on every serve; what stands proven here is
the transport boundary the serve answers behind — the declared name
and nothing else foreign (issue #1841) — whose lapse succeeds silently.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools"))

import build_demo  # noqa: E402

from depthdriver.config.load import load_game  # noqa: E402

FIXTURE = REPO / "tests" / "fixtures" / "minigame"


class ServedNameTests(unittest.TestCase):
    """The demo's public name (issue #2456): a demo serve exists to be
    read at a public address the machine does not call itself (its
    funnel door), so the name is declared at serve time and the serve
    answers to it — and to nothing else foreign. Without a declaration
    the name is refused like any foreign host, and a non-demo serve
    gains nothing from a declaration: the transport boundary (#1841)
    is otherwise exactly as it stands."""

    def setUp(self) -> None:
        import tempfile

        self.tmp = Path(tempfile.mkdtemp(prefix="dd-demo-name-test-"))
        self.out = self.tmp / "demo-game"
        build_demo.build(self.out, FIXTURE)
        self.servers = []

    def tearDown(self) -> None:
        import shutil

        for server in self.servers:
            server.shutdown()
            server.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def serve(self, **kw):
        import threading
        from http.client import HTTPConnection

        from depthdriver.studio.fastapi_server import make_fastapi_server

        server = make_fastapi_server(load_game(self.out), host="127.0.0.1",
                                     port=0, simulate=kw.pop("simulate", False), **kw)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.servers.append(server)
        self.conn = HTTPConnection
        return server.server_address[1]

    def get(self, port, path, host):
        c = self.conn("127.0.0.1", port, timeout=10)
        c.request("GET", path, None, {"Host": host})
        r = c.getresponse()
        r.read()
        return r.status

    def test_a_demo_serve_answers_to_its_declared_name(self) -> None:
        port = self.serve(demo=True, demo_name="demo.example")
        # the root redirects into the app (#2477); the app answers
        # under the declared name
        self.assertEqual(self.get(port, "/", "demo.example"), 301)
        self.assertEqual(self.get(port, "/app/", "demo.example"), 200)
        self.assertEqual(self.get(port, "/api/studio/subjects", "demo.example"), 200)
        self.assertEqual(self.get(port, "/api/studio/subjects", "attacker.example"), 403)

    def test_an_undeclared_name_is_refused(self) -> None:
        port = self.serve(demo=True)
        self.assertEqual(self.get(port, "/api/studio/subjects", "demo.example"), 403)
        self.assertEqual(self.get(port, "/api/studio/subjects", "127.0.0.1"), 200)

    def test_a_non_demo_serve_gains_nothing_from_a_declaration(self) -> None:
        port = self.serve(simulate=True, demo_name="demo.example")
        self.assertEqual(self.get(port, "/api/studio/subjects", "demo.example"), 403)


if __name__ == "__main__":
    unittest.main()
