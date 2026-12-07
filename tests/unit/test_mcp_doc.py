"""The MCP doc inventory guard (tools/mcp_doc.py).

The inventory table in docs/design/mcp-server.md is generated from the MCP
registry; these tests hold the guard to that: the committed doc matches the
registry, the registry list the guard composes is the list a live server
actually serves, and a drifted doc fails the check.
"""
import importlib.util
import unittest

from depthdriver.config.load import load_game
from depthdriver.mcp.server import Server
from depthdriver.studio.backend import Backend
from tests.helpers import REPO, cleanup, fresh_game


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mcp_doc = load_tool("mcp_doc")


class McpInventoryAgrees(unittest.TestCase):
    def test_doc_inventory_matches_the_registry(self):
        self.assertEqual(mcp_doc.check(), 0)

    def test_registry_list_is_the_live_server_list(self):
        # mcp_doc composes the registry from the server's own group lists;
        # hold that composition against a live server's tools/list so the
        # two cannot drift apart.
        root = fresh_game()
        try:
            server = Server(Backend(load_game(root)))
            live = [(t["name"], t["description"])
                    for t in server._call("tools/list", {})["tools"]]
        finally:
            cleanup(root)
        self.assertEqual(mcp_doc.registry_tools(), live)

    def test_every_registered_tool_is_in_the_doc(self):
        # The failure the guard exists for: a tool an agent can call that
        # the design doc never names (the scenario tools, smoke coverage,
        # tag suggestions and the data export were invisible in it).
        text = mcp_doc.DOC.read_text(encoding="utf-8")
        for name, _description in mcp_doc.registry_tools():
            self.assertIn(f"`{name}`", text, name)


class McpGuardCatchesDrift(unittest.TestCase):
    def test_a_missing_row_fails_the_check(self):
        import tempfile
        from pathlib import Path

        text = mcp_doc.DOC.read_text(encoding="utf-8")
        start, end = mcp_doc.table_block(text)
        lines = text.splitlines()
        broken = "\n".join(lines[:start + 2] + lines[start + 3:]) + "\n"  # drop the first tool row
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "mcp-server.md"
            doc.write_text(broken, encoding="utf-8")
            saved = mcp_doc.DOC
            mcp_doc.DOC = doc
            try:
                self.assertEqual(mcp_doc.check(), 1)
            finally:
                mcp_doc.DOC = saved


if __name__ == "__main__":
    unittest.main()
