"""The MCP doc inventory guard (tools/mcp_doc.py).

The inventory table in design/mcp-server.md is generated from the MCP
registry; these tests hold the guard to that: the committed doc matches the
registry, the registry list the guard composes is the list a live server
actually serves, and a drifted doc fails the check. The guard also holds
the hand-written prose around the table (issue #930): every hand tool
described in the group sections, and the read-only section's lists equal
to the server's own write/look classification.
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

    def test_every_hand_tool_is_described_in_the_prose(self):
        # The prose half of the guard (issue #930): being named in the
        # generated inventory is not being described — the group sections
        # carry the argument and return detail, and whole families (the
        # reference tools, the video and audio tools) once stood in the
        # inventory alone.
        text = mcp_doc.DOC.read_text(encoding="utf-8")
        described = mcp_doc.prose_described(text)
        for tool in mcp_doc.hand_tools():
            self.assertIn(tool.name, described, tool.name)


class McpGuardCatchesDrift(unittest.TestCase):
    def check_broken(self, broken: str) -> int:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "mcp-server.md"
            doc.write_text(broken, encoding="utf-8")
            saved = mcp_doc.DOC
            mcp_doc.DOC = doc
            try:
                return mcp_doc.check()
            finally:
                mcp_doc.DOC = saved

    def test_a_missing_row_fails_the_check(self):
        text = mcp_doc.DOC.read_text(encoding="utf-8")
        start, end = mcp_doc.table_block(text)
        lines = text.splitlines()
        broken = "\n".join(lines[:start + 2] + lines[start + 3:]) + "\n"  # drop the first tool row
        self.assertEqual(self.check_broken(broken), 1)

    def test_a_dropped_prose_row_fails_the_check(self):
        # The prose guard (issue #930): the inventory row still names the
        # tool, but its group-section description is gone.
        text = mcp_doc.DOC.read_text(encoding="utf-8")
        start, end = mcp_doc.table_block(text)
        lines = text.splitlines()
        idx = next(i for i in range(end, len(lines)) if lines[i].startswith("| `pairs` |"))
        broken = "\n".join(lines[:idx] + lines[idx + 1:]) + "\n"
        self.assertEqual(self.check_broken(broken), 1)

    def test_a_write_list_name_dropped_fails_the_check(self):
        text = mcp_doc.DOC.read_text(encoding="utf-8")
        broken = text.replace("`refs_ingest`, `refs_lift_facet`", "`refs_lift_facet`")
        self.assertEqual(self.check_broken(broken), 1)

    def test_a_look_only_name_dropped_fails_the_check(self):
        text = mcp_doc.DOC.read_text(encoding="utf-8")
        broken = text.replace("`census`, `classes`", "`classes`")
        self.assertEqual(self.check_broken(broken), 1)

    def test_a_phantom_prose_row_fails_the_check(self):
        text = mcp_doc.DOC.read_text(encoding="utf-8")
        broken = text + "\n| `nope_tool` | — | — |\n"
        self.assertEqual(self.check_broken(broken), 1)

    def test_a_paging_exemption_dropped_fails_the_check(self):
        # The paging half of the guard (issue #1925): the contract's
        # exemption list is the only licence for an unpaged list
        # operation — drop a name from it and the check fails.
        text = mcp_doc.DOC.read_text(encoding="utf-8")
        broken = text.replace("`graph`, `suggest_tags`", "`suggest_tags`")
        self.assertEqual(self.check_broken(broken), 1)

    def test_an_unlisted_exemption_fails_the_check(self):
        text = mcp_doc.DOC.read_text(encoding="utf-8")
        broken = text.replace("`graph`, `suggest_tags`",
                              "`graph`, `suggest_tags`, `flags`")
        self.assertEqual(self.check_broken(broken), 1)


class McpPagingClassification(unittest.TestCase):
    def test_every_list_operation_is_paged_or_exempt(self):
        # The recorded classification and the served schemas agree, and
        # the doc's exemption list is exactly the recorded exemption set:
        # paged ∪ exempt covers every list operation, with no overlap.
        text = mcp_doc.DOC.read_text(encoding="utf-8")
        self.assertEqual(mcp_doc.check_paging(text), [])
        paged = mcp_doc.paged_ops()
        exempt = set(mcp_doc.LIST_OPS) - paged
        self.assertEqual(paged | exempt, set(mcp_doc.LIST_OPS))
        self.assertFalse(paged & exempt)
        for name in ("flags", "conditions", "refs_families", "refs_rules",
                     "refs_associations", "refs_fills", "voice_rules",
                     "catalog_types", "smoke_coverage", "bench_report", "status"):
            self.assertIn(name, paged, name)


class McpInventoryCarry(unittest.TestCase):
    def test_main_carries_the_table_and_does_not_retrigger(self):
        # The carry is the pages-demo shape: main regenerates the table
        # when a registry input changes, commits only the table, and
        # leaves the table out of its own path filter so the commit
        # cannot start the workflow again. The guard's input list is
        # the source of those paths (issue #2102).
        import yaml

        text = (REPO / ".github" / "workflows" / "mcp-inventory.yml").read_text(encoding="utf-8")
        doc = yaml.safe_load(text)
        trigger = doc["on"] if "on" in doc else doc[True]
        paths = trigger["push"]["paths"]
        self.assertEqual(trigger["push"]["branches"], ["main"])
        self.assertNotIn("design/mcp-server.md", paths)
        self.assertIn("workflow_dispatch", trigger)

        spec = importlib.util.spec_from_file_location(
            "affected_tests", REPO / "tools" / "affected_tests.py")
        affected = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(affected)
        expected = []
        for item in affected.GUARD_INPUTS["mcp_doc"]:
            if item == "design/mcp-server.md":
                continue
            expected.append(item + "**" if item.endswith("/") else item)
        expected.append(".github/workflows/mcp-inventory.yml")
        self.assertEqual(paths, expected)

        self.assertEqual(doc["permissions"], {"contents": "write"})
        self.assertFalse(doc["concurrency"]["cancel-in-progress"])
        steps = doc["jobs"]["carry"]["steps"]
        write = next(step for step in steps if step.get("name") == "Regenerate the inventory table")
        commit = next(step for step in steps if step.get("name") == "Commit the table if it changed")
        check = next(step for step in steps if step.get("name") == "The table and the prose still agree")
        self.assertEqual(write["run"], "python tools/mcp_doc.py --write")
        self.assertIn("git add -- design/mcp-server.md", commit["run"])
        self.assertIn('git commit -m "MCP inventory rebuild"', commit["run"])
        checkout = next(step for step in steps if step.get("uses", "").startswith("actions/checkout@"))
        self.assertEqual(checkout["with"]["token"], "${{ secrets.GITHUB_TOKEN }}")
        self.assertNotIn("git add .", commit["run"])
        self.assertNotIn("git add -A", commit["run"])
        self.assertEqual(check["run"], "python tools/mcp_doc.py")
        self.assertNotIn("--write", check["run"])


if __name__ == "__main__":
    unittest.main()
