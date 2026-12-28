"""The MCP shell client starts, reuses and reloads a project's service (issue #3051)."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from depthdriver.mcp import client
from tests.helpers import GameCase


@unittest.skipUnless(hasattr(os, "getuid"), "the resident MCP service uses unix sockets")
class McpClient(GameCase):
    def setUp(self):
        super().setUp()
        self.run_dir = tempfile.mkdtemp(prefix="ddc", dir="/tmp")
        env = mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.run_dir})
        env.start()
        self.addCleanup(shutil.rmtree, self.run_dir, True)
        self.addCleanup(env.stop)
        self.addCleanup(self.call, "--stop")

    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = client.main(["--project", str(self.root), *args])
        text = out.getvalue()
        try:
            return code, json.loads(text)
        except ValueError:
            return code, text + err.getvalue()

    def pid(self):
        return client.Service(Path(self.root)).read_state()["pid"]

    def test_calls_share_one_service_that_reloads_changed_config(self):
        code, info = self.call("server", "server_info")
        self.assertEqual((code, info["server"]), (0, "depthdriver"))
        first = self.pid()

        new = json.dumps({"type": "coin", "name": "Copper"})
        code, refusal = self.call("subjects", "create", new)
        self.assertEqual(code, 1, refusal)
        code, made = self.call("--write", "subjects", "create", new)
        self.assertEqual((code, made["id"]), (0, "copper"))
        self.assertEqual(self.pid(), first)

        config = Path(self.root) / "depthdriver.toml"
        config.write_text(config.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
        code, found = self.call("subjects", "get", json.dumps({"type": "coin", "id": "copper"}))
        self.assertEqual((code, found["id"]), (0, "copper"))
        self.assertNotEqual(self.pid(), first)

    def test_wait_refuses_a_call_that_starts_no_job(self):
        code, words = self.call("--wait", "server", "orient")
        self.assertEqual(code, 1)
        self.assertIn("--wait", words)


if __name__ == "__main__":
    unittest.main()
