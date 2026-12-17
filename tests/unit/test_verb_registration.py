"""The verb-registration guard (tools/verb_registration.py, issue #922).

The three data-verb registrations — the `dd data` argparse tree, the
MCP server's `_data_tools` list, and the studio's `/data` routes — are
hand-kept in three places; the guard enumerates each from its real
source and diffs them. These tests hold the guard to that: it passes
on the tree as committed, each enumeration is the live registration it
claims to read, and a planted divergence (or a stale exemption) fails
naming the verb and the surfaces.
"""
import importlib.util
import unittest

from tests.helpers import REPO


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(
        name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verb_registration = load_tool("verb_registration")


class LiveRegistrations(unittest.TestCase):
    def test_the_guard_passes_on_the_tree(self):
        self.assertEqual(verb_registration.check(), 0)

    def test_cli_set_is_the_parsers_data_tree(self):
        from depthdriver.cli.main import build_parser

        def subcommands(parser):
            for action in parser._actions:
                choices = getattr(action, "_choices_actions", None)
                if choices:
                    return action.choices
            raise AssertionError("no subcommand action")

        data = subcommands(build_parser())["data"]
        expected = set()
        for dest in subcommands(data):
            name = dest.replace("-", "_")
            expected.add(verb_registration.CLI_ALIASES.get(name, name))
        self.assertEqual(verb_registration.cli_verbs(), expected)

    def test_mcp_set_is_the_data_tools_list(self):
        from depthdriver.mcp.server import _data_tools

        self.assertEqual(verb_registration.mcp_verbs(),
                         {tool.name for tool in _data_tools()})

    def test_studio_set_is_the_data_routes_verbs(self):
        verbs, problems = verb_registration.studio_verbs()
        self.assertEqual(problems, [])
        self.assertEqual(verbs, {"find", "get", "set", "link", "graph",
                                 "remove_subject", "tag_pool", "suggest_tags",
                                 "upload_lore"})


class PlantedDivergence(unittest.TestCase):
    def setUp(self):
        self.cli = {"get", "find"}
        self.mcp = {"get", "find"}
        self.studio = {"get", "find"}

    def diff(self, cli=None, mcp=None, studio=None, exemptions=None):
        return verb_registration.diff_registrations(
            self.cli if cli is None else cli,
            self.mcp if mcp is None else mcp,
            self.studio if studio is None else studio,
            {} if exemptions is None else exemptions)

    def test_agreeing_sets_pass(self):
        self.assertEqual(self.diff(), [])

    def test_a_verb_on_one_surface_only_fails_naming_it(self):
        problems = self.diff(cli=self.cli | {"planted"})
        self.assertEqual(len(problems), 2)
        text = "\n".join(problems)
        self.assertIn("'planted'", text)
        self.assertIn("not on mcp", text)
        self.assertIn("not on studio", text)
        self.assertIn("registered on cli", text)

    def test_a_recorded_absence_passes(self):
        exemptions = {("planted", "mcp"): "deliberately agent-only",
                      ("planted", "studio"): "no studio page calls it"}
        self.assertEqual(
            self.diff(cli=self.cli | {"planted"}, exemptions=exemptions),
            [])

    def test_a_stale_exemption_fails(self):
        problems = self.diff(exemptions={("get", "mcp"): "was absent once"})
        self.assertEqual(len(problems), 1)
        self.assertIn("'get'", problems[0])
        self.assertIn("stale", problems[0])

    def test_an_exemption_for_an_unknown_verb_fails(self):
        problems = self.diff(exemptions={("ghost", "mcp"): "a reason"})
        self.assertEqual(len(problems), 1)
        self.assertIn("'ghost'", problems[0])
        self.assertIn("no surface registers", problems[0])

    def test_an_exemption_without_a_reason_fails(self):
        exemptions = {("planted", "mcp"): "  ",
                      ("planted", "studio"): "a reason"}
        problems = self.diff(cli=self.cli | {"planted"},
                             exemptions=exemptions)
        self.assertEqual(len(problems), 1)
        self.assertIn("carries no reason", problems[0])


if __name__ == "__main__":
    unittest.main()
