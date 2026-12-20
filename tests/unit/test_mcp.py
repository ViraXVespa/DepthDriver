"""The MCP server, against the spec (docs/design/mcp-server.md).

Drives the server in-process over its stdio loop: JSON-RPC lines in, response
lines out. The game is a fresh copy of the minigame fixture.
"""
import io
import json
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from PIL import Image

from depthdriver import __version__
from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core import roadmap as roadmap_mod
from depthdriver.data import add_link
from depthdriver.mcp.server import Server, serve, serve_refusal
from depthdriver.studio.backend import Backend
from tests.helpers import GameCase, mcp_route


def _png(path: Path, color=(200, 40, 40)) -> Path:
    Image.new("RGB", (8, 8), color).save(path)
    return path


class McpCase(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.backend = Backend(self.game)
        self.store = self.backend.store
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", props={"chance": 0.5})
        self.pic = _png(self.root / "red.png")
        self.pic2 = _png(self.root / "blue.png", (40, 40, 200))

    # ---- driving the server --------------------------------------------------

    def drive(self, *requests, write=False, by=None):
        """Run request dicts through the stdio loop; responses keyed by id."""
        text = "".join(json.dumps(r) + "\n" for r in requests)
        out = io.StringIO()
        serve(self.backend, write=write, by=by, inp=io.StringIO(text), out=out)
        got = {}
        for line in out.getvalue().splitlines():
            row = json.loads(line)
            got[row.get("id")] = row
        return got

    def call(self, name, args=None, mid=1, write=False):
        """One tools/call; returns the result dict (or the error dict).

        The name is a pre-consolidation tool name; mcp_route speaks the
        consolidated shape (issue #563), so the tests below keep naming
        the operation they exercise."""
        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": mid, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        got = self.drive(req, write=write)
        row = got[mid]
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def call_server(self, server, name, args=None, mid=1):
        name, args = mcp_route(name, args)
        """One tools/call through one Server, so a job started in one call is
        watched in the next (a fresh Server per call would re-read the jobs
        file and call a running job lost)."""
        req = {"jsonrpc": "2.0", "id": mid, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        line = server.handle(json.dumps(req))
        row = json.loads(line)
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def _watch(self, server, jid, want=("done", "failed", "error", "cancelled"), timeout=30):
        """Poll `job` until the job reaches a finished status; returns the view."""
        import time
        deadline = time.time() + timeout
        view = None
        while time.time() < deadline:
            view = self.call_server(server, "job", {"id": jid})["job"]
            if view["status"] in want:
                return view
            time.sleep(0.2)
        self.fail(f"job {jid} never finished: {view}")

    def req(self, mid, method, params=None):
        return {"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}}

    # ---- protocol ------------------------------------------------------------

    def test_handshake_ping_and_notification(self):
        got = self.drive(
            self.req(1, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                       "clientInfo": {"name": "t", "version": "0"}}),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            self.req(2, "ping"))
        self.assertEqual(got[1]["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(got[1]["result"]["capabilities"], {"tools": {}})
        self.assertEqual(got[1]["result"]["serverInfo"]["name"], "depthdriver")
        self.assertEqual(got[2]["result"], {})
        self.assertNotIn(None, got, "a notification gets no response line")

    def test_malformed_unknown_and_bad_arguments(self):
        server = Server(self.backend)
        self.assertIn("-32700", server.handle("not json"))
        got = self.drive(self.req(1, "resources/list"))
        self.assertEqual(got[1]["error"]["code"], -32601)
        self.assertEqual(self.call("nope")["error"]["code"], -32602)
        self.assertEqual(self.call("get", {"type": "hero"})["error"]["code"], -32602)
        self.assertEqual(self.call("get", {"type": "hero", "id": "hero", "extra": 1})["error"]["code"], -32602)
        self.assertEqual(self.call("find", {"limit": 0})["error"]["code"], -32602)
        self.assertEqual(self.call("find", {"limit": 500})["error"]["code"], -32602)

    def test_malformed_argument_shapes_across_the_surface(self):
        """Issue #732: whatever shape the damage takes — arguments that are
        not an object, params that are not an object, a nested item missing
        its fields — the answer is an immediate -32602 naming the problem,
        never silence."""
        server = Server(self.backend)

        def raw(params, mid=1):
            line = server.handle(json.dumps({"jsonrpc": "2.0", "id": mid, "method": "tools/call",
                                             "params": params}))
            self.assertIsNotNone(line, params)
            return json.loads(line)

        for name in ("subjects", "jobs", "img"):
            for bad in (["x"], "words", 42, True):
                row = raw({"name": name, "arguments": bad})
                self.assertEqual(row["error"]["code"], -32602, (name, bad))
        # A falsy non-object collapses to "no arguments" (the `or {}`
        # leniency), so it only fails where the tool has required arguments.
        for name in ("subjects", "jobs", "img"):
            row = raw({"name": name, "arguments": []})
            self.assertEqual(row["error"]["code"], -32602, name)
        for bad_params in ([], "get", 42):
            row = raw(bad_params)
            self.assertEqual(row["error"]["code"], -32602, bad_params)
        # Inside a root, the operation's own validation answers in the
        # same words the flat surface gave (issue #563): a missing
        # argument of the operation is a -32602 naming it.
        row = raw({"name": "subjects",
                   "arguments": {"op": "get_many", "subjects": [{"type": "hero"}]}})
        self.assertEqual(row["error"]["code"], -32602)
        self.assertIn("missing argument 'id'", row["error"]["message"])
        row = raw({"name": "subjects",
                   "arguments": {"op": "get", "type": "hero", "id": None}})
        self.assertEqual(row["error"]["code"], -32602)
        self.assertIn("missing argument 'id'", row["error"]["message"])
        row = raw({"name": "subjects", "arguments": {"op": "nope"}})
        self.assertEqual(row["error"]["code"], -32602)
        self.assertIn("must be one of", row["error"]["message"])

    def test_a_dispatch_failure_is_an_error_answer_and_the_session_survives(self):
        """Issue #732: an unexpected failure inside dispatch (here the
        validator itself blows up) must come back as a -32603 error answer
        on that call — and the same session must keep answering after it.
        Before the fix the exception escaped handle() and killed serve(),
        so the call sat unanswered and every later call with it."""
        server = Server(self.backend)
        with mock.patch("depthdriver.mcp.server._validate",
                        side_effect=RuntimeError("boom in validation")):
            row = json.loads(server.handle(json.dumps(
                {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                 "params": {"name": "subjects",
                            "arguments": {"op": "get", "type": "hero", "id": "hero"}}})))
        self.assertEqual(row["id"], 7)
        self.assertEqual(row["error"]["code"], -32603)
        self.assertIn("boom in validation", row["error"]["message"])
        doc = self.call_server(server, "get", {"type": "hero", "id": "hero"}, mid=8)
        self.assertEqual(doc["name"], "Hero")

    def test_an_unserialisable_result_is_an_error_answer_not_a_dead_session(self):
        """Issue #732: a tool result the protocol cannot serialise used to
        raise out of handle() at the final json.dumps and end the session.
        Now it is a -32603 answer on that call, and the session lives."""
        from depthdriver.mcp.server import _Tool
        server = Server(self.backend)
        server._tools["bogus_result"] = _Tool(
            "bogus_result", "a tool whose result is not JSON", {"type": "object", "properties": {}},
            lambda s, a: {"when": object()})
        row = json.loads(server.handle(json.dumps(
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "bogus_result", "arguments": {}}})))
        self.assertEqual(row["error"]["code"], -32603)
        doc = self.call_server(server, "get", {"type": "hero", "id": "hero"}, mid=4)
        self.assertEqual(doc["name"], "Hero")

    def test_serve_answers_every_request_line(self):
        """Issue #732, at the stdio loop: a run of damaged lines in a row —
        not JSON, an unknown method, a malformed call — each gets exactly
        one response line, and a good request after them is still served."""
        text = "\n".join([
            "not json",
            json.dumps(self.req(2, "resources/list")),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                        "params": {"name": "subjects", "arguments": {"op": "get"}}}),
            json.dumps(self.req(4, "ping")),
        ]) + "\n"
        out = io.StringIO()
        code = serve(self.backend, inp=io.StringIO(text), out=out)
        self.assertEqual(code, 0)
        rows = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(rows), 4)
        by_id = {r.get("id"): r for r in rows}
        self.assertEqual(by_id[None]["error"]["code"], -32700)
        self.assertEqual(by_id[2]["error"]["code"], -32601)
        self.assertEqual(by_id[3]["error"]["code"], -32602)
        self.assertEqual(by_id[3]["error"]["message"], "missing argument 'type'")
        self.assertEqual(by_id[4]["result"], {})

    def test_tools_list_names_and_schemas(self):
        # Issue #563: the served surface is the root tools, one per
        # family; each declares only its op selector, whose enum is the
        # family's operations. The operations' own schemas — the typed
        # shapes the flat list used to carry — are served by orient.
        got = self.drive(self.req(1, "tools/list"))
        tools = got[1]["result"]["tools"]
        names = [t["name"] for t in tools]
        self.assertEqual(names, ["subjects", "catalog", "build", "checks", "jobs",
                                 "tune", "generate", "status", "feedback", "server", "img"])
        by_name = {t["name"]: t for t in tools}
        subjects_ops = by_name["subjects"]["inputSchema"]["properties"]["op"]["enum"]
        for want in ("get", "get_many", "find", "create", "set", "set_many", "link",
                     "update_link", "graph", "links", "upload_lore", "tag_pool",
                     "suggest_tags", "export_data"):
            self.assertIn(want, subjects_ops)
        self.assertEqual(by_name["subjects"]["inputSchema"]["required"], ["op"])
        img_ops = by_name["img"]["inputSchema"]["properties"]["op"]["enum"]
        for want in ("info", "crop", "diff", "filter"):
            self.assertIn(want, img_ops)
        # One operation's own schema, through orient: the same shape the
        # flat surface listed for the tool of the same name.
        detail = self.call("orient", {"family": "subjects", "operation": "get"})
        self.assertEqual(detail["inputSchema"]["required"], ["type", "id"])
        crop = self.call("orient", {"family": "img", "operation": "crop"})
        self.assertIn("box", crop["inputSchema"]["required"])
        self.assertEqual(crop["inputSchema"]["properties"]["image"]["type"], "string")

    # ---- game data -----------------------------------------------------------

    def test_get_find_graph(self):
        doc = self.call("get", {"type": "hero", "id": "hero"})
        self.assertEqual(doc["name"], "Hero")
        self.assertEqual(self.call("get", {"type": "slime", "id": "hero"})["text"], "hero is a hero, not a slime")
        rows = self.call("find", {"tag": "brave"})
        self.assertEqual(rows["subjects"], [], "no tags yet")
        self.call("set", {"type": "hero", "id": "hero", "path": "tags", "value": "brave, keeper"}, write=True)
        rows = self.call("find", {"tag": "keeper"})
        self.assertEqual([r["id"] for r in rows["subjects"]], ["hero"])
        self.assertEqual(rows["total"], 1)
        graph = self.call("graph", {"type": "slime", "id": "green-slime"})
        self.assertEqual([(n["rel"], n["id"], n["direction"]) for n in graph["neighbours"]],
                         [("drops", "gold", "out")])
        back = self.call("graph", {"type": "coin", "id": "gold"})
        self.assertEqual([(n["rel"], n["id"], n["direction"]) for n in back["neighbours"]],
                         [("dropped_by", "green-slime", "in")])

    def test_links_queries_the_whole_game_read_only(self):
        # The setUp's one link: slime drops gold, chance 0.5. The links
        # tool is a read: it answers with no --write, and its rows are
        # the data layer's own on the same store (the #736 parity shape).
        from depthdriver.data import find_links

        rows = self.call("links", {"rel": "drops"})
        self.assertEqual(rows["total"], 1)
        self.assertEqual(rows["links"], find_links(self.store, rel="drops"))
        self.assertEqual(rows["links"][0]["props"], {"chance": 0.5})
        self.assertEqual((rows["links"][0]["from"]["id"], rows["links"][0]["to"]["id"]),
                         ("green-slime", "gold"))
        self.assertEqual(self.call("links", {"prop": "chance", "value": 0.5})["total"], 1)
        self.assertEqual(self.call("links", {"prop": "chance", "value": 0.25})["total"], 0)
        self.assertEqual(self.call("links", {"prop": "chance"})["total"], 1)
        self.assertEqual(self.call("links", {"from": "slime/green-slime"})["total"], 1)
        self.assertEqual(self.call("links", {"to_type": "coin"})["total"], 1)
        refused = self.call("links", {"value": "lethal"})
        self.assertIn("a value needs its prop", refused["text"])

    def test_get_many_reports_a_missing_subject_in_its_entry(self):
        out = self.call("get_many", {"subjects": [{"type": "hero", "id": "hero"},
                                                  {"type": "hero", "id": "nobody"}]})
        self.assertEqual(out["subjects"][0]["subject"]["name"], "Hero")
        self.assertIn("no subject", out["subjects"][1]["error"])

    def test_find_pagination(self):
        rows = self.call("find", {"limit": 2})
        self.assertEqual(rows["total"], 3)
        self.assertEqual(len(rows["subjects"]), 2)
        self.assertEqual(rows["limit"], 2)
        rows = self.call("find", {"limit": 2, "offset": 2})
        self.assertEqual(len(rows["subjects"]), 1)

    def test_set_many_applies_in_order_and_stops_at_a_refusal(self):
        out = self.call("set_many", {"path": "tags", "value": "brave"}, write=True)
        self.assertEqual([r["id"] for r in out["applied"]], ["gold", "green-slime", "hero"])
        self.assertIsNone(out["refused"])
        out = self.call("set_many", {"path": "stats.hp", "value": 40}, write=True)
        self.assertEqual(out["applied"], [])
        self.assertEqual(out["refused"]["id"], "gold")
        self.assertIn("has no facet", out["refused"]["reason"])
        self.assertEqual([r["id"] for r in out["skipped"]], ["green-slime", "hero"])
        out = self.call("set_many", {"type": "hero", "path": "tags", "value": "solo"}, write=True)
        self.assertEqual([r["id"] for r in out["applied"]], ["hero"])

    def test_set_answers_the_flagged_list_marked_with_the_signer(self):
        """Issue #1919: MCP set/set_fields/set_many returned no flagged
        list at all, so an agent never learned which records its edit
        flagged, let alone which flags were its own — the multi-agent
        case #1248 was filed for. The answers now carry the flagged
        list the CLI and Studio return, its flags marked `mine` for
        the signer the save used."""
        self.call("link", {"type": "hero", "id": "hero", "rel": "carries",
                           "target": "coin/gold"}, write=True)
        self.store.clear_flag("gold", kind="soft", all_soft=True)
        answer = self.call("set", {"type": "hero", "id": "hero", "path": "lore.description",
                                   "value": "A brave keeper.", "by": "Alice"}, write=True)
        self.assertEqual(answer["subject"]["facets"]["lore"]["description"], "A brave keeper.")
        (row,) = answer["flagged"]
        self.assertEqual(row["id"], "gold")
        self.assertEqual(row["soft"][0]["by"], "Alice")
        self.assertTrue(row["soft"][0]["mine"],
                        "the flag this call raised is marked the caller's own")
        answer = self.call("set", {"type": "hero", "id": "hero", "path": "tags",
                                   "value": "brave", "by": "Bob"}, write=True)
        (row,) = answer["flagged"]
        self.assertEqual(row["soft"][0]["by"], "Alice")
        self.assertFalse(row["soft"][0]["mine"], "Alice's flag is not presented as Bob's own")
        report = self.call("set_fields", {"type": "hero", "id": "hero",
                                          "items": [{"path": "lore.description",
                                                     "value": "A tired keeper."}],
                                          "by": "Alice"}, write=True)
        self.assertIsNone(report["refused"])
        (row,) = report["flagged"]
        self.assertTrue(row["soft"][0]["mine"])
        report = self.call("set_many", {"type": "hero", "path": "lore.description",
                                        "value": "A third keeper.", "by": "Carol"}, write=True)
        self.assertEqual([r["id"] for r in report["applied"]], ["hero"])
        (row,) = report["flagged"]
        self.assertEqual(row["soft"][0]["by"], "Carol")
        self.assertTrue(row["soft"][0]["mine"])

    def test_read_only_refuses_writes_and_writes_nothing(self):
        for name, args in (
                ("create", {"type": "hero", "name": "New Hero"}),
                ("set", {"type": "hero", "id": "hero", "path": "tags", "value": "x"}),
                ("set_many", {"path": "tags", "value": "x"}),
                ("link", {"type": "hero", "id": "hero", "rel": "carries", "target": "coin/gold"}),
                ("update_link", {"type": "slime", "id": "green-slime", "rel": "drops",
                                 "target": "coin/gold", "props": {"chance": 0.9}}),
                ("upload_lore", {"filename": "fall.md", "text": "# The Fall"}),
                ("mark", {"scope": "workflows", "key": "qwen-int8", "state": "working"}),
                ("feedback_report", {"kind": "Bug", "words": "something broke"}),
                ("feedback_seen", {"id": "deadbeef"}),
                ("smoke_note_resolve", {"case": "workflow:klein-base-4b", "note": "abcd1234",
                                        "resolution": "Fixed it."})):
            got = self.call(name, args)
            self.assertTrue(got.get("isError"), name)
            self.assertIn("read-only", got["text"], name)
        self.assertEqual(self.store.load("hero")["facets"]["tags"], [])
        self.assertFalse(self.store.exists("new-hero"))
        self.assertEqual(self.backend.feedback_list(), [])

    def test_tool_result_carries_structured_content(self):
        """Issue #1217: a data tool keeps its JSON text block and also
        returns that object as structuredContent. A refusal stays a
        sentence, with no structured object beside it."""
        row = self.drive(self.req(1, "tools/call", {"name": "subjects", "arguments": {
            "op": "get", "type": "hero", "id": "hero"}}))[1]["result"]
        payload = json.loads(row["content"][0]["text"])
        self.assertEqual(payload["name"], "Hero")
        self.assertEqual(row["structuredContent"], payload)
        refused = self.drive(self.req(2, "tools/call", {"name": "subjects", "arguments": {"op": "set",
            "type": "hero", "id": "hero", "path": "tags", "value": "x"}}))[2]["result"]
        self.assertTrue(refused.get("isError"))
        self.assertNotIn("structuredContent", refused)
        self.assertIn("read-only", refused["content"][0]["text"])

    def test_write_mode_allows_set_and_link(self):
        answer = self.call("set", {"type": "hero", "id": "hero", "path": "lore.description",
                                   "value": "A brave keeper."}, write=True)
        self.assertEqual(answer["subject"]["facets"]["lore"]["description"], "A brave keeper.")
        doc = self.call("link", {"type": "hero", "id": "hero", "rel": "carries",
                                 "target": "coin/gold"}, write=True)
        self.assertIn({"rel": "carries", "id": "gold"}, doc["links"])

    def test_update_link_corrects_a_note_end_to_end(self):
        # The #828 acceptance, through the MCP surface alone: a link is
        # created carrying a note, the note is corrected, and the
        # corrected value is what reads back.
        self.call("link", {"type": "hero", "id": "hero", "rel": "owes", "target": "coin/gold",
                           "props": {"note": "pre-correction phrasing"}}, write=True)
        doc = self.call("update_link", {"type": "hero", "id": "hero", "rel": "owes",
                                        "target": "coin/gold",
                                        "props": {"note": "corrected phrasing"}}, write=True)
        self.assertIn({"rel": "owes", "id": "gold", "note": "corrected phrasing"}, doc["links"])
        out = self.call("graph", {"type": "hero", "id": "hero"})
        shown = next(n for n in out["neighbours"] if n["rel"] == "owes")
        self.assertEqual(shown["props"], {"note": "corrected phrasing"})
        # A refused correction leaves the link as it was (the setUp drops
        # link still carries its original chance).
        got = self.call("update_link", {"type": "slime", "id": "green-slime", "rel": "drops",
                                        "target": "coin/gold", "props": {"chance": "often"}},
                        write=True)
        self.assertTrue(got.get("isError"))
        self.assertIn("wants a number", got["text"])
        self.assertIn({"rel": "drops", "id": "gold", "chance": 0.5},
                      self.store.load("green-slime")["links"])
        got = self.call("update_link", {"type": "hero", "id": "hero", "rel": "carries",
                                        "target": "coin/gold", "props": {}}, write=True)
        self.assertTrue(got.get("isError"))
        self.assertIn("does not link carries to gold", got["text"])

    def test_set_facet_prefix_names_the_accepted_path(self):
        """Issue #1219: a path copied from the record (`facets.lore.description`)
        is refused with the path the set grammar accepts, and nothing is written."""
        got = self.call("set", {"type": "hero", "id": "hero",
                                "path": "facets.lore.description",
                                "value": "A brave keeper."}, write=True)
        self.assertTrue(got.get("isError"))
        self.assertIn("facets are addressed without the prefix: lore.description", got["text"])
        self.assertEqual(self.store.load("hero")["facets"].get("lore", {}), {})

    def test_set_refuses_the_prompts_block_and_writes_nothing(self):
        """Issue #1023: prompts.detail and prompts.steps are stored and shown,
        not a facet a run reads. set says so and writes nothing."""
        before = self.store.load("hero")
        for path in ("prompts", "prompts.detail", "prompts.steps"):
            got = self.call("set", {"type": "hero", "id": "hero", "path": path,
                                    "value": "a tall keeper"}, write=True)
            self.assertTrue(got.get("isError"), path)
            self.assertIn("prompts is not a facet", got["text"])
            self.assertIn("a run does not read", got["text"])
        self.assertEqual(self.store.load("hero"), before)
        from depthdriver.mcp.server import _data_tools
        described = {tool.name: tool.description for tool in _data_tools()}
        self.assertIn("set does not write that block", described["set"])
        self.assertIn("set does not write that block", described["set_many"])
        # Issue #2062: the block is marked legacy wherever the surface
        # presents it, so its shape stops inviting the write.
        self.assertIn("legacy", described["set"])
        self.assertIn("legacy", described["set_many"])
        self.assertNotIn("|", described["set"])
        out = self.call("set_many", {"path": "prompts.detail", "value": "a tall keeper"}, write=True)
        self.assertEqual(out["applied"], [])
        self.assertIn("prompts is not a facet", out["refused"]["reason"])
        self.assertEqual(self.store.load("hero"), before)

    def test_set_description_states_the_registry_schemas(self):
        # Issue #2064: the pictures row schema was discoverable only by
        # refusal — three refused writes taught it one piece at a time.
        # The set description now states it before the first write, and
        # the chain.edits change rows (the other registry-shaped value
        # set accepts) get the same treatment.
        from depthdriver.mcp.server import _data_tools
        described = {tool.name: tool.description for tool in _data_tools()}
        words = described["set"]
        for phrase in ("the whole list of its picture rows",
                       "naming its file and its state",
                       "pending (registered, not yet judged",
                       "approved (standing",
                       "rejected (turned back",
                       "hidden (kept in the registry",
                       "a picture the list does not name leaves the registry",
                       "chain.edits: a list of change objects",
                       "bypass, remove, move"):
            self.assertIn(phrase, words)

    def test_set_section_field(self):
        doc = self.call("set", {"type": "hero", "id": "hero", "path": "sections.animation.clips",
                                "value": ["idle", "jump"]}, write=True)
        self.assertEqual(doc["subject"]["sections"]["animation"]["data"]["clips"], ["idle", "jump"])
        got = self.call("set", {"type": "hero", "id": "hero", "path": "sections.nope.clips",
                                "value": []}, write=True)
        self.assertTrue(got.get("isError"))
        self.assertIn("has no step 'nope'", got["text"])
        got = self.call("set", {"type": "hero", "id": "hero", "path": "sections.animation.clips",
                                "value": ["fly"]}, write=True)
        self.assertTrue(got.get("isError"))
        self.assertIn("is not in idle, walk, jump", got["text"])
        self.assertEqual(self.store.load("hero")["sections"]["animation"]["data"]["clips"],
                         ["idle", "jump"], "a refused set writes nothing")

    def test_set_pictures_registry(self):
        entries = [{"file": "pictures/hero-idle.png", "state": "pending",
                    "provenance": {"source": "run 12"}}]
        doc = self.call("set", {"type": "hero", "id": "hero", "path": "pictures",
                                "value": entries}, write=True)
        landed = list(doc["subject"]["pictures"].values())
        self.assertEqual([(e["file"], e["state"], e["provenance"]) for e in landed],
                         [("pictures/hero-idle.png", "pending", {"source": "run 12"})])
        got = self.call("get", {"type": "hero", "id": "hero"})
        self.assertEqual(got["pictures"], doc["subject"]["pictures"])
        got = self.call("set", {"type": "hero", "id": "hero", "path": "pictures",
                                "value": [{"state": "pending"}]}, write=True)
        self.assertTrue(got.get("isError"))
        self.assertIn("each picture needs its file", got["text"])
        self.assertEqual(self.store.load("hero")["pictures"], doc["subject"]["pictures"],
                         "a refused set writes nothing")

    def test_create_lands_a_readable_subject(self):
        doc = self.call("create", {"type": "hero", "name": "Brave Knight"}, write=True)
        self.assertEqual((doc["type"], doc["id"], doc["name"]), ("hero", "brave-knight", "Brave Knight"))
        got = self.call("get", {"type": "hero", "id": "brave-knight"})
        self.assertEqual(got["name"], "Brave Knight")
        doc = self.call("create", {"type": "hero", "name": "Second Knight", "id": "knight-2",
                                   "template": "hero"}, write=True)
        self.assertEqual((doc["id"], doc["template_of"]), ("knight-2", "hero"))

    def test_create_refusals_are_plain_and_write_nothing(self):
        for args, why in (
                ({"type": "dragon", "name": "Puff"}, "unknown type 'dragon'"),
                ({"type": "hero", "name": "Hero"}, "already exists"),
                ({"type": "hero", "name": "The Keeper", "id": "keeper"}, "is reserved in this game"),
                ({"type": "hero", "name": "Copy", "template": "green-slime"}, "is a slime, not a hero")):
            got = self.call("create", args, write=True)
            self.assertTrue(got.get("isError"), args)
            self.assertIn(why, got["text"], args)
        self.assertEqual(len(self.store.list_subjects()), 3)

    def test_upload_lore_and_tag_pool(self):
        doc = self.call("upload_lore", {"filename": "fall.md", "text": "# The Fall\n\nAsh covered the city."}, write=True)
        self.assertEqual((doc["type"], doc["id"], doc["name"]), ("lore", "the-fall", "The Fall"))
        self.assertEqual(doc["facets"]["lore"]["lore"], "# The Fall\n\nAsh covered the city.")
        self.call("set", {"type": "lore", "id": "the-fall", "path": "tags", "value": "ash"}, write=True)
        self.call("link", {"type": "lore", "id": "the-fall", "rel": "describes", "target": "hero/hero"}, write=True)
        pool = self.call("tag_pool", {"type": "hero", "id": "hero"})
        self.assertEqual([t["tag"] for t in pool["tags"]], ["ash"])
        self.assertEqual(pool["tags"][0]["from"], "lore/the-fall")
        got = self.call("upload_lore", {"filename": "fall.txt", "text": "x"}, write=True)
        self.assertTrue(got.get("isError"))
        self.assertIn("upload a markdown file", got["text"])

    def test_export_data_tool(self):
        got = self.call("export_data", {})
        self.assertTrue(got.get("isError"))
        self.assertIn("read-only", got["text"])
        out = self.call("export_data", {}, write=True)
        self.assertEqual(out["subjects"], 3)
        self.assertTrue(Path(out["path"]).is_file())

    def test_export_send_tool(self):
        # The send an outside agent drives (issue #2313): read-only
        # refuses, and a write call sends the named subjects to the
        # game's delivery targets and reports what wrote.
        got = self.call("export_send", {"subjects": ["hero"]})
        self.assertTrue(got.get("isError"))
        self.assertIn("read-only", got["text"])
        out = self.call("export_send", {"subjects": ["hero"]}, write=True)
        (report,) = out["sent"]
        self.assertEqual(report["id"], "hero")
        self.assertEqual(report["sent"], ["godot"])
        self.assertEqual(report["failed"], [])
        self.assertTrue(Path(report["path"]).is_file())

    # ---- prompt composition and the art-needs map (issue #1018) --------------

    def _cli_dry_run(self, *argv):
        """The CLI's dry-run packet for the same game, as parsed JSON."""
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["run", *argv, "--game", str(self.root), "--dry-run"])
        self.assertEqual(rc, 0)
        return json.loads(buf.getvalue())

    def test_prompt_tool_returns_the_cli_dry_run_packet(self):
        packet = self.call("prompt", {"type": "coin", "id": "gold", "step": "art",
                                      "kind": "still", "seed": 7})
        cli = self._cli_dry_run("still", "--subject", "gold", "--step", "art",
                                "--seed", "7")
        self.assertEqual((packet["subject"], packet["step"], packet["kind"]),
                         ("coin/gold", "art", "still"))
        for key in ("workflow", "prompt", "negative", "uploads", "api"):
            self.assertEqual(packet[key], cli[key], key)
        self.assertEqual(packet["workflow"], "klein-base-4b")
        self.assertIn("One coin, centered.", packet["prompt"])

    def test_prompt_tool_feeds_the_subjects_refs(self):
        self.call("refs_add", {"type": "coin", "id": "gold", "file": str(self.pic),
                               "family": "identity", "slot": "front"}, write=True)
        packet = self.call("prompt", {"type": "coin", "id": "gold", "step": "art",
                                      "kind": "still", "seed": 7})
        self.assertEqual(len(packet["uploads"]), 1)
        self.assertTrue(packet["uploads"][0].endswith("red.png"))
        self.assertEqual([(r["family"], r["slot"]) for r in packet["refs"]],
                         [("identity", "front")])

    def test_prompt_packet_names_identity_declares_parts_and_states_premises(self):
        """Issue #2063: a fresh subject's packet names whose prompt it is,
        declares its portable parts against the local route's cargo, and
        states the identity premise its prompt asserts but the pool does
        not meet."""
        packet = self.call("prompt", {"type": "slime", "id": "green-slime",
                                      "step": "look", "kind": "still", "seed": 3})
        self.assertEqual(packet["parts"],
                         {"portable": ["prompt", "negative", "identity"],
                          "local_route": ["workflow", "uploads", "api"]})
        identity = packet["identity"]
        self.assertEqual(identity["name"], "Green Slime")
        self.assertEqual(identity["description"], "")
        self.assertEqual(identity["source"], "lore.description")
        self.assertIn("identity: not carried by this packet", identity["note"])
        self.assertIn("lore.description", identity["note"])
        self.assertEqual(len(packet["premises"]), 1)
        self.assertIn("no reference pictures ride with this packet",
                      packet["premises"][0])

    def test_prompt_packet_carries_identity_the_record_holds(self):
        """Issue #2063: with the description written and an identity ref
        standing, the packet carries both and states no unmet premise."""
        self.call("set", {"type": "slime", "id": "green-slime",
                          "path": "lore.description",
                          "value": "A wobbling green slime, older than the dungeon."},
                  write=True)
        self.call("refs_add", {"type": "slime", "id": "green-slime",
                               "file": str(self.pic), "family": "identity",
                               "slot": "front"}, write=True)
        packet = self.call("prompt", {"type": "slime", "id": "green-slime",
                                      "step": "look", "kind": "still", "seed": 3})
        identity = packet["identity"]
        self.assertEqual(identity["description"],
                         "A wobbling green slime, older than the dungeon.")
        self.assertEqual(identity["refs"], [packet["refs"][0]["name"]])
        self.assertNotIn("note", identity)
        self.assertNotIn("premises", packet)

    def test_prompt_tool_refusals_are_plain(self):
        got = self.call("prompt", {"type": "coin", "id": "nobody", "step": "art",
                                   "kind": "still"})
        self.assertTrue(got.get("isError"))
        self.assertIn("no subject nobody", got["text"])
        got = self.call("prompt", {"type": "hero", "id": "gold", "step": "art",
                                   "kind": "still"})
        self.assertTrue(got.get("isError"))
        self.assertIn("gold is a coin, not a hero", got["text"])
        got = self.call("prompt", {"type": "coin", "id": "gold", "kind": "still"})
        self.assertIn("error", got, "a missing step is an argument error")

    def test_art_needs_names_a_mesh_blocker_and_a_picture_gap(self):
        self.call("set", {"type": "hero", "id": "hero", "path": "sections.body.shape",
                          "value": "Tall and lean."}, write=True)
        self.call("set", {"type": "slime", "id": "green-slime",
                          "path": "sections.look.look", "value": "Wobbling green."},
                  write=True)
        hero = self.call("art_needs", {"type": "hero", "id": "hero"})
        self.assertEqual([s["id"] for s in hero["steps"]],
                         ["details", "body", "animation"],
                         "the map covers the type's steps, not Start or Send to the game")
        body = next(s for s in hero["steps"] if s["id"] == "body")
        self.assertEqual((body["state"], body["needs_kind"], body["finish_blocker"]),
                         ("blocked", "mesh", "no_mesh"))
        self.assertIn("a mesh is not a picture", body["blocker"])
        self.assertIsNone(body["packet"],
                          "a blocked step must not imply a picture is missing")
        slime = self.call("art_needs", {"type": "slime", "id": "green-slime"})
        look = next(s for s in slime["steps"] if s["id"] == "look")
        self.assertEqual((look["state"], look["needs_kind"], look["finish_blocker"]),
                         ("gap", "picture", "no_approved"))
        self.assertIsNotNone(look["packet"])
        self.assertEqual(look["packet"]["workflow"], "klein-base-4b")
        self.assertIn("One slime, centered.", look["packet"]["prompt"])
        packet = self.call("prompt", {"type": "slime", "id": "green-slime",
                                      "step": "look", "kind": "still", "seed": 3})
        for key in ("workflow", "prompt", "negative", "uploads"):
            self.assertEqual(look["packet"][key], packet[key], key)

    def test_art_needs_refs_half_follows_the_pool(self):
        needs = self.call("art_needs", {"type": "hero", "id": "hero"})
        identity = next(f for f in needs["refs"]["families"] if f["id"] == "identity")
        front = next(s for s in identity["slots"] if s["id"] == "front")
        self.assertEqual((front["state"], front["needs_kind"]), ("gap", "picture"))
        self.assertEqual(needs["counts"]["ref_slots_filled"], 0)
        self.call("refs_add", {"type": "hero", "id": "hero", "file": str(self.pic),
                               "family": "identity", "slot": "front"}, write=True)
        needs = self.call("art_needs", {"type": "hero", "id": "hero"})
        identity = next(f for f in needs["refs"]["families"] if f["id"] == "identity")
        front = next(s for s in identity["slots"] if s["id"] == "front")
        self.assertEqual(front["state"], "filled")
        self.assertEqual(needs["counts"]["ref_slots_filled"], 1)
        total = sum(needs["counts"][k] for k in
                    ("steps_filled", "steps_gap", "steps_blocked"))
        self.assertEqual(total, len(needs["steps"]))

    def test_art_needs_names_refs_stale_after_a_design_change(self):
        """Issue #1100: after the design prose moves, art_needs tells the
        filled slots apart from the stale ones — a stale slot is a
        picture need carrying the change's stamp, where before the
        change the same slot read as plainly filled."""
        self.call("refs_add", {"type": "hero", "id": "hero", "file": str(self.pic),
                               "family": "identity", "slot": "front"}, write=True)
        needs = self.call("art_needs", {"type": "hero", "id": "hero"})
        identity = next(f for f in needs["refs"]["families"] if f["id"] == "identity")
        front = next(s for s in identity["slots"] if s["id"] == "front")
        self.assertEqual((front["state"], front["needs_kind"]), ("filled", None))
        self.assertNotIn("stale", front)
        self.assertEqual(needs["counts"]["ref_slots_stale"], 0)
        self.call("set", {"type": "hero", "id": "hero", "path": "lore.description",
                          "value": "Now she wears a pinned badge."}, write=True)
        needs = self.call("art_needs", {"type": "hero", "id": "hero"})
        identity = next(f for f in needs["refs"]["families"] if f["id"] == "identity")
        front = next(s for s in identity["slots"] if s["id"] == "front")
        self.assertEqual(front["state"], "filled")
        self.assertEqual(front["needs_kind"], "picture")
        self.assertEqual(len(front["stale"]), 1)
        self.assertTrue(front["stale"][0]["since"])
        self.assertEqual(needs["counts"]["ref_slots_stale"], 1)

    def test_art_needs_unknown_subject_is_a_plain_error(self):
        got = self.call("art_needs", {"type": "hero", "id": "nobody"})
        self.assertTrue(got.get("isError"))

    # ---- picture tools -------------------------------------------------------

    def test_img_info_runs_read_only_and_crop_needs_write(self):
        info = self.call("img_info", {"image": str(self.pic)})
        self.assertTrue(info["ok"])
        self.assertEqual(info["size"], [8, 8])
        got = self.call("img_crop", {"image": str(self.pic), "box": "0,0,4,4"})
        self.assertTrue(got.get("isError"))
        self.assertIn("read-only", got["text"])
        out_path = self.root / "cropped.png"
        res = self.call("img_crop", {"image": str(self.pic), "box": "0,0,4,4",
                                     "out": str(out_path)}, write=True)
        self.assertTrue(res["ok"])
        self.assertTrue(out_path.is_file())
        self.assertEqual(res["size"], [4, 4])

    def test_img_diff_heatmap_is_a_write_but_a_plain_diff_is_not(self):
        res = self.call("img_diff", {"a": str(self.pic), "b": str(self.pic2)})
        self.assertTrue(res["ok"])
        got = self.call("img_diff", {"a": str(self.pic), "b": str(self.pic2),
                                     "heatmap": str(self.root / "heat.png")})
        self.assertTrue(got.get("isError"))
        self.assertIn("read-only", got["text"])

    def test_refs_drift_out_needs_write_and_writes_nothing(self):
        # Issue #1843: refs_drift says "Read-only" and only measures —
        # but its `out` argument wrote a heatmap file for every
        # drifting picture, to any folder on the machine, with no
        # write gate: a read-only server created folders and files
        # wherever the caller named. Now `out` goes through the write
        # gate like every other write: refused read-only, with the
        # folder never created; the measurement itself still runs
        # read-only without `out`, and with --write the heatmap lands
        # and is cited in its row, as before.
        from depthdriver.data import add_ref, seed_ref
        from tests.unit.test_drift import figure
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        pics = Path(td.name) / "pics"
        pics.mkdir()
        front = pics / "front.png"
        figure().save(front)
        loose = pics / "loose.png"
        figure().save(loose)
        plaid = pics / "plaid.png"
        figure(plaid=True).save(plaid)
        add_ref(self.store, "hero", "hero", front, "identity", "front")
        seed_ref(self.store, "hero", "hero", "front.png")
        add_ref(self.store, "hero", "hero", loose)
        out = Path(td.name) / "evil-out"  # any folder, outside the game
        got = self.call("refs_drift", {"type": "hero", "id": "hero",
                                       "candidates": [str(plaid)],
                                       "out": str(out)})
        self.assertTrue(got.get("isError"))
        self.assertIn("read-only", got["text"])
        self.assertFalse(out.exists())
        report = self.call("refs_drift", {"type": "hero", "id": "hero",
                                          "candidates": [str(plaid)]})
        row = next(r for r in report["rows"] if "plaid" in r["name"])
        self.assertTrue(row["drift"])
        self.assertEqual(row["evidence"], [])
        self.assertFalse(out.exists())
        report = self.call("refs_drift", {"type": "hero", "id": "hero",
                                          "candidates": [str(plaid)],
                                          "out": str(out)}, write=True)
        row = next(r for r in report["rows"] if "plaid" in r["name"])
        self.assertTrue(row["drift"])
        heatmap = out / "plaid-drift-heatmap.png"
        self.assertTrue(heatmap.is_file())
        self.assertEqual(row["evidence"], [str(heatmap)])

    def test_set_descriptions_name_the_write_gate(self):
        # Issue #1843's smaller point: `set` and `set_many` are gated
        # writes whose descriptions omitted the "Needs --write" phrase
        # their sibling write tools carry, so the tool list alone did
        # not tell an agent they are gated.
        from depthdriver.mcp.server import _data_tools
        described = {tool.name: tool.description for tool in _data_tools()}
        self.assertIn("Needs --write", described["set"])
        self.assertIn("Needs --write", described["set_many"])
        self.assertIn("needs --write", described["refs_drift"])

    def test_img_gate_reports_are_not_refused_read_only(self):
        # Issue #1355: the gate-report family (guide-check, anim-qa,
        # markers, style, anchors) writes nothing and takes no --out,
        # but the write gate defaulted them to writers, so the read-only
        # server refused the very checks a read-only agent exists to
        # run. Each call below may succeed or fail on its own inputs —
        # what it must never do is refuse as a write.
        spec = self.root / "markers.json"
        spec.write_text(json.dumps({"markers": []}), encoding="utf-8")
        profile = self.root / "profile.json"
        profile.write_text(json.dumps({"grid": [2, 2], "palette_cap": 4, "palette": []}),
                           encoding="utf-8")
        for name, args in (
                ("img_guide-check", {"image": str(self.pic)}),
                ("img_anim-qa", {"images": [str(self.pic), str(self.pic2)]}),
                ("img_markers", {"image": str(self.pic), "markers": str(spec)}),
                ("img_style", {"image": str(self.pic), "style": str(profile)}),
                ("img_anchors", {"images": [str(self.pic)]})):
            got = self.call(name, args)
            self.assertNotIn("error", got, f"{name} did not reach its handler: {got}")
            self.assertFalse(got.get("isError") and "read-only" in got.get("text", ""),
                             f"{name} was refused as a write in read-only mode: {got}")

    def test_img_style_profile_writes_only_when_out_is_named(self):
        # Issue #1355: style-profile writes only `if a.out` — the
        # conditional shape the gate already knows from diff/regions.
        res = self.call("img_style-profile", {"images": [str(self.pic)], "grid": "2x2"})
        self.assertFalse(res.get("isError") and "read-only" in res.get("text", ""),
                         f"a no-out profile read was refused as a write: {res}")
        out_path = self.root / "derived.json"
        got = self.call("img_style-profile", {"images": [str(self.pic)], "grid": "2x2",
                                              "out": str(out_path)})
        self.assertTrue(got.get("isError"))
        self.assertIn("read-only", got["text"])
        self.assertFalse(out_path.exists())
        res = self.call("img_style-profile", {"images": [str(self.pic)], "grid": "2x2",
                                              "out": str(out_path)}, write=True)
        self.assertTrue(res["ok"])
        self.assertTrue(out_path.is_file())

    def test_every_img_tool_is_classified_for_the_write_gate(self):
        # Issue #1355: the look-only list was hand-kept against the img
        # registry with nothing pinning it, so report tools drifted into
        # the writer default. Every registered tool is now classified in
        # exactly one place: IMG_LOOK_ONLY, a conditional case in
        # _img_writes, or the writer list below. Registering a new img
        # tool without classifying it fails here.
        from depthdriver.imaging.cli import TOOLS as IMG_TOOLS
        from depthdriver.mcp.server import IMG_LOOK_ONLY

        conditional = {"diff", "pose-variant", "regions", "pixelgrid", "filter",
                       "style-profile", "patch"}
        writers = {"gridlines", "crop", "trim", "pad", "fit", "fit-like", "despeckle",
                   "flip", "rotate", "scale", "alpha", "snap", "ladder", "hue-band", "normal-map",
                   "material-maps", "snap-seq", "colour-lock", "colour-fix", "unfake",
                   "majority-vote", "clean-lone", "outline", "shade-steps", "heatmap",
                   "overlay", "overlap", "onion", "group", "grow", "montage", "stack", "sheet",
                   "split", "align", "smear", "tween", "treat", "assemble", "key", "key-figure", "paint-out", "composite-back",
                   "plate", "wang", "wfc", "wfc-sample", "rewrite", "marching",
                   "key-reg", "face-crop", "seamless"}
        registered = {name for _group, name, _help, _setup, _run in IMG_TOOLS}
        classified = IMG_LOOK_ONLY | conditional | writers
        self.assertEqual(registered, classified,
                         "img tools and the write-gate classification disagree: "
                         f"unclassified={sorted(registered - classified)}, "
                         f"stale={sorted(classified - registered)}")
        self.assertFalse(IMG_LOOK_ONLY & conditional)
        self.assertFalse(IMG_LOOK_ONLY & writers)
        self.assertFalse(conditional & writers)

    def test_img_patch_write_gate_is_conditional(self):
        # Issue #2091: patch's reads (the region hash, the verify audit)
        # write nothing and stand open in read-only mode; an apply is a
        # write and is refused there. (design/region-patches.md)
        out_path = self.root / "patched.png"
        line = "region:box=0x0x2x2;fill:color=090909"
        got = self.call("img_patch", {"image": str(self.pic), "region": "box=0,0,2,2"})
        self.assertTrue(got.get("ok"), got)
        self.assertIn("expect", got)
        refused = self.call("img_patch", {"image": str(self.pic), "patch": line,
                                          "out": str(out_path)})
        self.assertTrue(refused.get("isError"))
        self.assertIn("read-only", refused["text"])
        self.assertFalse(out_path.exists())
        res = self.call("img_patch", {"image": str(self.pic), "patch": line,
                                      "out": str(out_path)}, write=True)
        self.assertTrue(res["ok"], res)
        self.assertTrue(out_path.is_file())

    # ---- catalogs, build, roadmap --------------------------------------------

    def test_catalog_tools(self):
        actions = self.call("catalog_actions", {"limit": 100})
        self.assertGreater(actions["total"], 10)
        self.assertTrue(all("label" in a and "wired" in a for a in actions["actions"]))
        wired = self.call("catalog_actions", {"wired_only": True, "limit": 100})
        self.assertTrue(all(a["wired"] for a in wired["actions"]))
        # Every action is wired now (preview was the last, M8): the
        # wired-only listing is the whole catalog.
        self.assertEqual(wired["total"], actions["total"])
        workflows = self.call("catalog_workflows", {"limit": 100})
        self.assertGreater(workflows["total"], 5)
        self.assertTrue(all("fit" in w for w in workflows["workflows"]))
        kinds = self.call("catalog_workflows", {"kind": "still", "limit": 100})
        self.assertTrue(all(w["kind"] == "still" for w in kinds["workflows"]))
        saved = self.call("catalog_workflows", {"file": "saved", "limit": 100})
        self.assertTrue(all(w["file"] == "saved" for w in saved["workflows"]))
        self.assertEqual(saved["total"] + self.call("catalog_workflows", {"file": "missing", "limit": 100})["total"],
                         workflows["total"])
        types = self.call("catalog_types", {})
        by_id = {t["id"]: t for t in types["types"]}
        self.assertEqual(by_id["hero"]["steps"], ["start", "details", "body", "animation", "export"])
        self.assertEqual(by_id["hero"]["facets"], ["lore", "dialog", "tags"])

    def test_brick_tool_loads_a_brick(self):
        path = self.root / "brick.yaml"
        path.write_text("schema: dd.bricks/1\nbricks:\n  paperdoll:\n    steps: [body]\n", encoding="utf-8")
        out = self.call("brick", {"path": str(path)})
        self.assertEqual(out["brick"]["schema"], "dd.bricks/1")
        self.assertIn("bricks", out["brick"])
        bad = self.root / "bad.yaml"
        bad.write_text("schema: dd.nope/1\n", encoding="utf-8")
        self.assertTrue(self.call("brick", {"path": str(bad)}).get("isError"))

    def test_bricks_tool_lists_game_bricks(self):
        game_bricks = self.root / "depthdriver" / "bricks"
        (game_bricks / "paperdoll").mkdir(parents=True)
        (game_bricks / "paperdoll" / "brick.yaml").write_text(
            "schema: dd.bricks/1\nid: paperdoll\nversion: 1.2.0\nlabel: Layered paper-doll\n"
            "steps:\n- {id: pieces}\n- {id: offsets}\n", encoding="utf-8")
        (game_bricks / "broken").mkdir()
        (game_bricks / "broken" / "brick.yaml").write_text("schema: dd.nope/1\n", encoding="utf-8")
        out = self.call("bricks", {})
        game = [b for b in out["bricks"] if b["source"] == "game"]
        self.assertEqual([b["id"] for b in game], ["paperdoll"])
        self.assertEqual(out["bricks"][0]["id"], "paperdoll")  # game bricks are found first
        self.assertEqual(out["bricks"][0]["source"], "game")
        self.assertEqual(out["bricks"][0]["steps"], ["pieces", "offsets"])
        self.assertEqual(out["total"], len(out["bricks"]))
        self.assertEqual(len(out["broken"]), 1)
        self.assertIn("unknown brick schema", out["broken"][0]["problem"])

    def test_check_tool_returns_the_same_result_as_dd_check(self):
        self.call("export_data", {}, write=True)  # a game with subjects checks clean once exported
        out = self.call("check", {})
        self.assertTrue(out["ok"])
        self.assertEqual(out["problems"], [])
        self.assertGreater(out["counts"]["types"], 0)
        self.assertEqual(out["game"], self.game.name)

    def test_check_tool_reports_a_bad_recipe(self):
        recipe = self.root / "depthdriver" / "recipes" / "coin" / "art.yaml"
        recipe.write_text("schema: dd.recipe/1\nrole: isolated\nprompt: One coin.\n"
                          "ops:\n- {op: fit}\n- {op: unknown-op}\nprepare: [no-such-preset]\n",
                          encoding="utf-8")
        self.game = load_game(self.root)
        self.backend = Backend(self.game)
        out = self.call("check", {})
        self.assertFalse(out["ok"])
        self.assertTrue(any("unknown-op" in p for p in out["problems"]), out["problems"])

    # ---- job control -----------------------------------------------------------

    def _sim_server(self):
        """A write-mode Server over practice mode, with a Gold coin ready to generate on."""
        from depthdriver.studio.sim import SimBackend
        from tests.walk import Walk
        server = Server(SimBackend(self.game), write=True)
        w = Walk(server.api, "mcp-jobs")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        self.assertEqual(w.bad, [], w.bad)
        return server

    def test_job_start_watch_and_list_in_practice_mode(self):
        server = self._sim_server()
        out = self.call_server(server, "job_start",
                               {"cmd": "generate", "subject": "gold", "step": "art", "args": {"count": 2}})
        self.assertNotIn("isError", out, out)
        jid = out["job"]["id"]
        self.assertIn(out["job"]["status"], ("queued", "running"))
        view = self._watch(server, jid)
        self.assertEqual(view["status"], "done", view)
        self.assertTrue(view["result"]["ok"])
        self.assertTrue(view["result"]["simulated"])
        listed = self.call_server(server, "jobs", {})
        self.assertIn(jid, [j["id"] for j in listed["jobs"]])
        self.assertEqual(listed["total"], 1)

    def test_job_cancel_stops_a_running_job(self):
        import os
        from unittest import mock
        server = self._sim_server()
        with mock.patch.dict("os.environ", {"DD_SIM_DELAY": "5"}):
            out = self.call_server(server, "job_start",
                                   {"cmd": "generate", "subject": "gold", "step": "art", "args": {"count": 2}})
            jid = out["job"]["id"]
            self.call_server(server, "job_cancel", {"id": jid})
            view = self._watch(server, jid, want=("cancelled",), timeout=10)
            self.assertEqual(view["status"], "cancelled")

    def test_job_start_and_cancel_need_write(self):
        from depthdriver.studio.sim import SimBackend
        server = Server(SimBackend(self.game))  # read-only
        out = self.call_server(server, "job_start",
                               {"cmd": "generate", "subject": "gold", "step": "art"})
        self.assertTrue(out.get("isError"))
        self.assertIn("read-only", out["text"])
        out = self.call_server(server, "job_cancel", {"id": "abc"})
        self.assertTrue(out.get("isError"))
        self.assertIn("read-only", out["text"])

    def test_apply_scenario_dry_run_does_not_need_write(self):
        from depthdriver.mcp import server as server_mod
        writes = []

        class Gate:
            write = False

            def _need_write(self):
                writes.append("write")
                raise ValueError("read-only")

        class Backend:
            class game:
                root = "game-root"
            store = object()

        gate = Gate()
        gate.backend = Backend()
        scenario = {"id": "inn", "version": 1, "makes": []}
        plan = {"files": [], "subjects": []}
        args = {"id": "inn", "name": "Mara", "dry_run": True, "keep_mine": True}
        with mock.patch.object(server_mod.scenarios_mod, "get_scenario", return_value=scenario) as got, \
                mock.patch.object(server_mod.scenarios_mod, "plan_apply", return_value=plan) as planned:
            out = server_mod._h_apply_scenario(gate, args)
        self.assertEqual(out, plan)
        self.assertEqual(writes, [])
        got.assert_called_once_with("game-root", "inn")
        planned.assert_called_once_with(gate.backend.game, scenario, "Mara", keep_mine=True)
        with mock.patch.object(server_mod.scenarios_mod, "get_scenario", return_value=scenario):
            with self.assertRaises(ValueError) as caught:
                server_mod._h_apply_scenario(gate, {"id": "inn", "name": "Mara"})
        self.assertIn("read-only", str(caught.exception))
        self.assertEqual(writes, ["write"])
        with mock.patch.object(server_mod.scenarios_mod, "get_scenario", return_value=None):
            with self.assertRaises(ValueError) as missing:
                server_mod._h_apply_scenario(gate, {"id": "gone", "name": "Mara", "dry_run": True})
        self.assertIn("no scenario", str(missing.exception))
        self.assertEqual(writes, ["write"])

    def test_job_start_refuses_an_unknown_command_and_job_an_unknown_id(self):
        from depthdriver.studio.sim import SimBackend
        server = Server(SimBackend(self.game), write=True)
        out = self.call_server(server, "job_start",
                               {"cmd": "nope", "subject": "gold", "step": "art"})
        self.assertTrue(out.get("isError"))
        self.assertIn("unknown command", out["text"])
        out = self.call_server(server, "job", {"id": "deadbeefcafe"})
        self.assertTrue(out.get("isError"))
        self.assertIn("no such job", out["text"])

    def test_build_and_roadmap(self):
        build = self.call("build", {})
        self.assertIn("unmarked", build["counts"])
        sections = {s["id"]: s for s in build["sections"]}
        self.assertGreater(sections["unmarked"]["rows"], 0)
        sec = self.call("build_section", {"section": "unmarked", "limit": 2})
        self.assertEqual(len(sec["rows"]), 2)
        self.assertGreater(sec["total"], 2)
        self.assertEqual(self.call("build_section", {"section": "nope"})["error"]["code"], -32602)
        # The page limit derives from the source too: a literal limit
        # stales the moment the open set grows past it (the #2497
        # re-cut took the open set past the old literal 100).
        open_items = roadmap_mod.open_items()
        roadmap = self.call("roadmap", {"limit": len(open_items)})
        # The roadmap read is the source's open items with their counts
        # (design/roadmap.yaml through core.roadmap, since issue #588
        # repointed the tools from spec.yaml). The expectations are
        # derived from the source here, through the same open-items
        # read the tool itself serves, so a legitimate roadmap change
        # (an item added, flipped done, rescheduled) cannot stale this
        # test — only a broken reading can fail it. (The literal counts
        # this replaced taxed three merges in one night: PRs #328,
        # #337, and the last step of #365. Issue #350.)
        self.assertEqual(roadmap["total"], len(open_items))
        self.assertEqual([i["id"] for i in roadmap["items"]], [i["id"] for i in open_items])
        source_items = {i["id"]: i for i in roadmap_mod.items()}
        for i in roadmap["items"]:
            self.assertEqual(i["milestone"], source_items[i["id"]].get("milestone"), i["id"])
            self.assertEqual(i["status"], source_items[i["id"]]["status"], i["id"])
            self.assertEqual(i["group"], source_items[i["id"]].get("group"), i["id"])
        by_milestone, by_status = {}, {}
        for i in open_items:
            key = i.get("milestone") or "holding pen"
            by_milestone[key] = by_milestone.get(key, 0) + 1
            by_status[i["status"]] = by_status.get(i["status"], 0) + 1
        self.assertEqual(roadmap["counts"]["by_milestone"], by_milestone)
        self.assertEqual(roadmap["counts"]["by_status"], by_status)
        item = self.call("roadmap_item", {"id": "pin-move-fixture-regeneration"})
        self.assertIn("Issue #544", item["want"])
        self.assertTrue(self.call("roadmap_item", {"id": "nope"}).get("isError"))

    # ---- status, verify, feedback --------------------------------------------

    def test_status_and_mark(self):
        status = self.call("status", {})
        self.assertEqual(status["counts"], {"working": 0, "broken": 0, "notes": 0})
        got = self.call("mark", {"scope": "workflows", "key": "qwen-int8", "state": "working",
                                 "note": "ran once, looks right"}, write=True)
        self.assertEqual(got["row"]["state"], "working")
        status = self.call("status", {"scope": "workflows"})
        self.assertEqual(status["marks"]["workflows"]["qwen-int8"]["state"], "working")
        self.assertEqual(status["counts"]["working"], 1)
        self.assertEqual(status["counts"]["notes"], 1)
        got = self.call("mark_note_delete", {"scope": "workflows", "key": "qwen-int8", "index": 0},
                        write=True)
        self.assertEqual(got["row"]["notes"], [])
        self.assertTrue(self.call("mark", {"scope": "workflows", "key": "qwen-int8",
                                           "state": "maybe"}, write=True).get("error"))

    def test_verify_lists_pending_checks(self):
        out = self.call("verify", {"limit": 3})
        self.assertGreater(out["total"], 0)
        self.assertEqual(len(out["pending"]), 3)
        self.assertIn("how", out["pending"][0])
        self.assertIn("new_reports", out)

    def test_feedback_round_trip(self):
        self.assertEqual(self.call("feedback", {})["reports"], [])
        filed = self.call("feedback_report", {"kind": "Gap", "words": "the body step has no mesh yet",
                                              "location": {"route": "/verify"}, "by": "tester"}, write=True)
        rid = filed["report"]["id"]
        self.assertEqual(filed["report"]["state"], "new")
        listed = self.call("feedback", {})
        self.assertEqual(len(listed["reports"]), 1)
        self.assertEqual(listed["new"], 1)
        seen = self.call("feedback_seen", {"id": rid, "by": "tester"}, write=True)
        self.assertEqual(seen["report"]["state"], "seen")
        self.assertEqual(self.call("feedback", {})["new"], 0)
        self.assertTrue(self.call("feedback_report", {"kind": "Bug", "words": ""},
                                  write=True).get("isError"))

    def test_feedback_checker_miss_files_trait_and_filters_by_kind(self):
        filed = self.call("feedback_report", {"kind": "Checker miss", "trait": "arms straight out",
                                              "checker_said": "passed: arms look straight",
                                              "words": "the arms are bent, not straight out",
                                              "location": {"route": "/verify"}, "by": "tester"}, write=True)
        self.assertEqual(filed["report"]["kind"], "checker-miss")
        self.assertEqual(filed["report"]["trait"], "arms straight out")
        self.assertEqual(filed["report"]["checker_said"], "passed: arms look straight")
        self.assertEqual(len(self.call("feedback", {"kind": "Checker miss"})["reports"]), 1)
        self.assertEqual(self.call("feedback", {"kind": "Gap"})["reports"], [])
        # A checker miss with no trait is refused, in plain words.
        self.assertTrue(self.call("feedback_report", {"kind": "Checker miss", "words": "x"},
                                  write=True).get("isError"))

    def test_smoke_coverage_carries_a_persons_flags(self):
        """The flags Vira leaves on smoke results are triage input: the
        read-only smoke_coverage tool carries each row's notes and the
        flagged total, read from the notes file beside the ledger."""
        import os
        import tempfile

        from depthdriver.smoke import cases as cases_mod
        from depthdriver.smoke import ledger as ledger_mod
        from depthdriver.smoke import notes as notes_mod

        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:klein-base-4b")
        entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 33.9,
                 "vram_mib": 9059, "fingerprint": case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": [],
                 "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                             "size": [512, 512], "workflow": "klein-base-4b",
                             "models": [], "settings": {}}}
        with tempfile.TemporaryDirectory() as td:
            ledger_file = Path(td) / "smoke.json"
            ledger_mod.record(case.id, entry, ledger_file)
            doc = notes_mod.load(Path(td) / "smoke-notes.json")
            notes_mod.add(doc, case.id, "Passed, but the pose is wrong.",
                          flagged=True, by="Vira", entry=entry)
            notes_mod.save(doc, Path(td) / "smoke-notes.json")
            with mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(ledger_file)}):
                out = self.call("smoke_coverage", {})
        row = next(r for r in out["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass")
        self.assertEqual(row["flagged"], 1)
        self.assertEqual(row["notes"][0]["text"], "Passed, but the pose is wrong.")
        self.assertEqual(row["notes"][0]["run"]["verdict"], "pass")
        self.assertEqual(out["flagged"], 1)

    def test_smoke_coverage_refuses_a_damaged_notes_file(self):
        """Issue #1358: a damaged smoke notes file was swallowed and
        coverage answered over an empty doc — every flag silently gone.
        A damaged file refuses in plain words now; an absent one still
        answers as empty, since load() itself returns the empty doc
        for a file that is not there."""
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            ledger_file = Path(td) / "smoke.json"
            env = {"DD_SMOKE_FILE": str(ledger_file)}
            with mock.patch.dict(os.environ, env):
                out = self.call("smoke_coverage", {})
                self.assertIn("workflows", out, "no notes file at all still answers")
                (Path(td) / "smoke-notes.json").write_text("{torn", encoding="utf-8")
                got = self.call("smoke_coverage", {})
        self.assertTrue(got.get("isError"))
        self.assertIn("damaged", got["text"])
        self.assertIn("smoke notes", got["text"])

    def test_generation_report_refuses_a_damaged_ledger(self):
        """Issue #1358: a damaged smoke ledger was swallowed and the
        generation report answered the zero-attempt answer — a damaged
        record presented as an empty window. It refuses in plain words
        now; an absent ledger still answers as an empty window."""
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            ledger_file = Path(td) / "smoke.json"
            env = {"DD_SMOKE_FILE": str(ledger_file)}
            with mock.patch.dict(os.environ, env):
                out = self.call("generation_report", {})
                self.assertFalse(out.get("isError"), "no ledger at all still answers")
                ledger_file.write_text("{torn", encoding="utf-8")
                got = self.call("generation_report", {})
        self.assertTrue(got.get("isError"))
        self.assertIn("damaged", got["text"])
        self.assertIn("smoke ledger", got["text"])

    def test_bench_report_refuses_a_damaged_store(self):
        """Issue #1712: a damaged benchmark store was swallowed and
        bench_report answered as if no batch had been recorded — a
        damaged record presented as an empty one. It refuses in plain
        words now; an absent store still answers as empty, since
        load() itself returns the empty doc for a file that is not
        there."""
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            bench_file = Path(td) / "benchmarks.json"
            env = {"DD_BENCH_FILE": str(bench_file)}
            with mock.patch.dict(os.environ, env):
                out = self.call("bench_report", {})
                self.assertIsNone(out["batch"], "no store at all still answers")
                self.assertEqual(out["rows"], [])
                bench_file.write_text("{torn", encoding="utf-8")
                got = self.call("bench_report", {})
        self.assertTrue(got.get("isError"))
        self.assertIn("damaged", got["text"])
        self.assertIn("benchmark store", got["text"])
    def test_sheet_tools_compose_lock_and_verify(self):
        """Issue #1015 over MCP: sheet_compose builds the sheet from the
        subject's registered stills and registers it with provenance;
        sheet_lock freezes it; sheet_verify audits it clean — and a
        source changed afterwards is named as drift."""
        from depthdriver.data import set_field

        pictures = self.game.content / "pictures"
        pictures.mkdir(parents=True, exist_ok=True)
        _png(pictures / "hero-front.png", (200, 60, 60))
        _png(pictures / "hero-side.png", (60, 200, 60))
        set_field(self.store, "hero", "hero", "pictures", [
            {"file": "pictures/hero-front.png", "state": "approved", "pose": "front"},
            {"file": "pictures/hero-side.png", "state": "approved", "pose": "side"},
        ])
        row = self.call("sheet_compose", {"type": "hero", "id": "hero"}, write=True)
        self.assertEqual(row["file"], "pictures/hero-sheet-v1.png")
        self.assertEqual({s["role"] for s in row["sheet"]["sources"]},
                         {"view:front", "view:side"})
        locked = self.call("sheet_lock", {"type": "hero", "id": "hero"}, write=True)
        self.assertIsNotNone(locked["sheet"]["locked"])
        out = self.call("sheet_verify", {"type": "hero", "id": "hero"})
        self.assertEqual(out, {"ok": True, "problems": []})
        _png(pictures / "hero-front.png", (10, 10, 10))
        out = self.call("sheet_verify", {"type": "hero", "id": "hero"})
        self.assertFalse(out["ok"])
        self.assertTrue(any("source picture has changed" in p for p in out["problems"]))

    def test_smoke_note_resolve_marks_a_flag_done(self):
        """The agent close-out for a smoke flag: smoke_note_resolve needs
        --write, needs an account of what was done, and afterwards the
        note rides on smoke_coverage as history — resolved, no longer
        counted as flagged."""
        import os
        import tempfile

        from depthdriver.smoke import cases as cases_mod
        from depthdriver.smoke import ledger as ledger_mod
        from depthdriver.smoke import notes as notes_mod

        case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:klein-base-4b")
        entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 33.9,
                 "vram_mib": 9059, "fingerprint": case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": [],
                 "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                             "size": [512, 512], "workflow": "klein-base-4b",
                             "models": [], "settings": {}}}
        with tempfile.TemporaryDirectory() as td:
            ledger_file = Path(td) / "smoke.json"
            ledger_mod.record(case.id, entry, ledger_file)
            notes_file = Path(td) / "smoke-notes.json"
            doc = notes_mod.load(notes_file)
            note = notes_mod.add(doc, case.id, "Passed, but the pose is wrong.",
                                 flagged=True, by="Vira", entry=entry)
            notes_mod.save(doc, notes_file)
            env = {"DD_SMOKE_FILE": str(ledger_file)}
            with mock.patch.dict(os.environ, env):
                # Read-only refuses, before anything is written.
                refused = self.call("smoke_note_resolve",
                                    {"case": case.id, "note": note["id"],
                                     "resolution": "Fixed it."})
                self.assertTrue(refused.get("isError"), refused)
                self.assertIn("read-only", refused["text"])
                # A resolve with no account of what was done is refused too.
                refused = self.call("smoke_note_resolve",
                                    {"case": case.id, "note": note["id"], "resolution": "  "},
                                    write=True)
                self.assertTrue(refused.get("isError"), refused)
                self.assertIn("say what was done", refused["text"])
                done = self.call("smoke_note_resolve",
                                 {"case": case.id, "note": note["id"],
                                  "resolution": "Re-posed the guide; the re-run matches it.",
                                  "by": "tester"}, write=True)
                self.assertEqual(done["note"]["resolution"]["text"],
                                 "Re-posed the guide; the re-run matches it.")
                self.assertEqual(done["note"]["resolution"]["by"], "tester")
                self.assertEqual(done["flagged"], 0)
                self.assertEqual(done["resolved"], 1)
                out = self.call("smoke_coverage", {})
            row = next(r for r in out["workflows"] if r["id"] == "klein-base-4b")
            self.assertEqual(row["flagged"], 0)
            self.assertEqual(out["flagged"], 0)
            self.assertEqual(out["resolved"], 1)
            self.assertIn("resolution", row["notes"][0])

    # ---- the real command ----------------------------------------------------

    def test_dd_mcp_starts_and_answers(self):
        text = ("\n".join(json.dumps(r) for r in [
            self.req(1, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                       "clientInfo": {"name": "t", "version": "0"}}),
            self.req(2, "tools/call",
                     {"name": "subjects",
                      "arguments": {"op": "get", "type": "hero", "id": "hero"}})]) + "\n")
        with mock.patch.object(sys, "stdin", io.StringIO(text)):
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["mcp", "--game", str(self.root)])
        self.assertEqual(code, 0)
        rows = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(rows[0]["result"]["serverInfo"]["name"], "depthdriver")
        self.assertIn("Hero", rows[1]["result"]["content"][0]["text"])

    def test_dd_mcp_against_a_non_store_answers_in_band(self):
        # Issue #2061: pointed at a directory that is not a store, the
        # server used to exit before speaking, so a client saw only a
        # closed stream. The refusal now travels the protocol stream
        # itself, naming the state and the remedy.
        text = (json.dumps(self.req(1, "initialize", {"protocolVersion": "2024-11-05",
                                                      "capabilities": {},
                                                      "clientInfo": {"name": "t", "version": "0"}}))
                + "\n")
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sys, "stdin", io.StringIO(text)):
                out = io.StringIO()
                with redirect_stdout(out):
                    code = main(["mcp", "--game", tmp])
        self.assertEqual(code, 1)
        rows = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(rows), 1)
        words = rows[0]["error"]["message"]
        self.assertIn("not a DepthDriver store", words)
        self.assertIn("dd init", words)

    def test_serve_refusal_answers_every_request_with_the_diagnosis(self):
        # Issue #2061's refusal loop: every request is answered with
        # the one diagnosis; a notification is owed no answer.
        text = "\n".join([
            json.dumps(self.req(1, "initialize", {})),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps(self.req(2, "tools/list")),
        ]) + "\n"
        out = io.StringIO()
        answered = serve_refusal("the diagnosis", inp=io.StringIO(text), out=out)
        self.assertEqual(answered, 2)
        rows = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r["id"] for r in rows], [1, 2])
        for row in rows:
            self.assertEqual(row["error"]["message"], "the diagnosis")


class ListPagingCase(McpCase):
    """Issue #1925: the pagination contract (design/mcp-server.md) says
    every list operation is paged, but eleven returned whole dumps. Each
    test below holds one of the eleven to the contract: limit/offset
    window the list, and the answer carries total, limit and offset."""

    def test_flags_and_conditions_page(self):
        (self.game.content / "progression.yaml").write_text(
            "schema: dd.progression/1\n"
            "flags:\n- {id: f-one}\n- {id: f-two}\n- {id: f-three}\n"
            "conditions:\n- {id: c-one, flag: f-one}\n- {id: c-two, flag: f-two}\n",
            encoding="utf-8")
        page = self.call("flags", {"limit": 2})
        self.assertEqual([f["id"] for f in page["flags"]], ["f-one", "f-two"])
        self.assertEqual((page["total"], page["limit"], page["offset"]), (3, 2, 0))
        rest = self.call("flags", {"limit": 2, "offset": 2})
        self.assertEqual([f["id"] for f in rest["flags"]], ["f-three"])
        whole = self.call("flags", {})
        self.assertEqual((whole["total"], whole["limit"], whole["offset"]), (3, 50, 0))
        conds = self.call("conditions", {"limit": 1})
        self.assertEqual([c["id"] for c in conds["conditions"]], ["c-one"])
        self.assertEqual(conds["total"], 2)

    def test_refs_families_and_catalog_types_page(self):
        for op, key in (("refs_families", "families"), ("catalog_types", "types")):
            with self.subTest(op=op):
                whole = self.call(op, {})
                self.assertGreater(whole["total"], 2)
                self.assertEqual(len(whole[key]), whole["total"])
                first = self.call(op, {"limit": 2})
                second = self.call(op, {"limit": 2, "offset": 2})
                self.assertEqual([r["id"] for r in first[key] + second[key]],
                                 [r["id"] for r in whole[key][:4]])
                self.assertEqual((first["total"], first["limit"], first["offset"]),
                                 (whole["total"], 2, 0))

    def test_refs_rules_pages_each_list_on_its_own(self):
        from depthdriver.data import set_ref_rules

        set_ref_rules(self.store, "hero", "hero", [
            {"when": {"step": "body"}, "use": ["identity"]},
            {"when": {"step": "details"}, "use": ["detail"]},
            {"when": {"step": "body"}, "use": ["detail"]},
        ])
        page = self.call("refs_rules", {"type": "hero", "id": "hero", "limit": 2})
        self.assertEqual((page["subject_total"], page["type_total"]), (3, 0))
        self.assertEqual(len(page["subject"]), 2)
        self.assertEqual(page["type"], [])
        self.assertEqual((page["limit"], page["offset"]), (2, 0))
        rest = self.call("refs_rules", {"type": "hero", "id": "hero",
                                        "limit": 2, "offset": 2})
        self.assertEqual(len(rest["subject"]), 1)
        self.assertEqual(rest["subject"][0]["rule"],
                         {"when": {"step": "body"}, "use": ["detail"]})

    def test_voice_rules_page(self):
        from depthdriver.data import set_voice_ref_rules

        set_voice_ref_rules(self.store, "hero", "hero", [
            {"when": {"step": "body"}, "use": ["enrolment"]},
            {"when": {"step": "details"}, "use": ["performance"]},
            {"when": {"step": "body"}, "use": ["reference"]},
        ])
        page = self.call("voice_rules", {"type": "hero", "id": "hero", "limit": 2})
        self.assertEqual(page["total"], 3)
        self.assertEqual(len(page["subject"]), 2)
        rest = self.call("voice_rules", {"type": "hero", "id": "hero",
                                         "limit": 2, "offset": 2})
        self.assertEqual(len(rest["subject"]), 1)

    def test_refs_fills_page(self):
        from depthdriver.data import record_fill

        for i in range(3):
            record_fill(self.store, "hero", "hero",
                        {"family": "identity", "slot": "front", "state": "proposed",
                         "path": f"refs/fill-{i}.png"})
        page = self.call("refs_fills", {"type": "hero", "id": "hero", "limit": 2})
        self.assertEqual(page["total"], 3)
        self.assertEqual([f["path"] for f in page["fills"]],
                         ["refs/fill-0.png", "refs/fill-1.png"])
        rest = self.call("refs_fills", {"type": "hero", "id": "hero",
                                        "limit": 2, "offset": 2})
        self.assertEqual([f["path"] for f in rest["fills"]], ["refs/fill-2.png"])

    def test_refs_associations_pages_and_the_note_form_rides(self):
        out = self.call("refs_associations", {})
        self.assertEqual(out["associations"], [])
        self.assertEqual((out["total"], out["limit"], out["offset"]), (0, 50, 0))
        note = self.call("refs_associations", {"workflow": "klein-base-4b"})
        self.assertIn("declares no refs", note["note"])
        self.assertEqual((note["total"], note["limit"], note["offset"]), (0, 50, 0))
        bad = self.call("refs_associations", {"limit": 0})
        self.assertIn("limit must be a whole number from 1 to 200",
                      bad["error"]["message"])

    def test_status_pages_the_marks_and_keeps_counts_whole(self):
        for wid in ("klein-base-4b", "qwen-int8", "klein-base-4b-edit"):
            self.call("mark", {"scope": "workflows", "key": wid, "state": "working"},
                      write=True)
        page = self.call("status", {"limit": 2})
        self.assertEqual(page["total"], 3)
        self.assertEqual(sum(len(s) for s in page["marks"].values()
                             if isinstance(s, dict)), 2)
        rest = self.call("status", {"limit": 2, "offset": 2})
        seen = set()
        for out in (page, rest):
            seen |= set(out["marks"]["workflows"])
            self.assertEqual(out["counts"]["working"], 3)
        self.assertEqual(seen, {"klein-base-4b", "qwen-int8", "klein-base-4b-edit"})
        scoped = self.call("status", {"scope": "workflows", "limit": 1, "offset": 1})
        self.assertEqual(scoped["total"], 3)
        self.assertEqual(len(scoped["marks"]["workflows"]), 1)

    def test_smoke_coverage_pages_each_row_list(self):
        import os

        with tempfile.TemporaryDirectory() as td:
            env = {"DD_SMOKE_FILE": str(Path(td) / "smoke.json"),
                   "DD_SMOKE_NOTES": str(Path(td) / "notes.json"),
                   "DD_SMOKE_FLAGS": str(Path(td) / "flags.json")}
            with mock.patch.dict(os.environ, env):
                page = self.call("smoke_coverage", {"limit": 2})
                whole = self.call("smoke_coverage", {"limit": 200})
        lists = ("workflows", "actions", "territory", "ops", "commands", "models")
        for key in lists:
            self.assertLessEqual(len(page[key]), 2, key)
        self.assertEqual(page["total"], sum(len(whole[key]) for key in lists))
        self.assertEqual(page["counts"], whole["counts"])
        self.assertEqual((page["limit"], page["offset"]), (2, 0))

    def test_bench_report_pages_the_rows(self):
        import os

        from depthdriver.bench import store as bench_store

        scores = {"runs": 1, "judged": 1, "passed": 1, "accuracy": 1.0,
                  "peak_vram_mib": 4000}
        batch = {"id": "bench-x", "at": "2026-12-08T00:00:00-06:00", "by": None,
                 "machine": "testbox", "profile": "16gb", "fingerprint": "f",
                 "seeds": [101],
                 "setups": {sid: {"make": {"runs": [], "scores": dict(scores)}}
                            for sid in ("klein-base-4b", "qwen-int8",
                                        "klein-base-4b-edit")}}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "benchmarks.json"
            bench_store.record(batch, path)
            with mock.patch.dict(os.environ, {"DD_BENCH_FILE": str(path)}):
                page = self.call("bench_report", {"limit": 2})
                rest = self.call("bench_report", {"limit": 2, "offset": 2})
        self.assertEqual(page["batch"]["id"], "bench-x")
        self.assertEqual(page["total"], 3)
        self.assertEqual(len(page["rows"]), 2)
        self.assertEqual(len(rest["rows"]), 1)
        self.assertEqual({r["id"] for r in page["rows"] + rest["rows"]},
                         {"klein-base-4b", "qwen-int8", "klein-base-4b-edit"})

    def test_paging_arguments_are_validated(self):
        for op, args in (("flags", {"limit": 0}), ("flags", {"limit": 201}),
                         ("status", {"offset": -1}),
                         ("catalog_types", {"limit": "many"})):
            with self.subTest(op=op, args=args):
                out = self.call(op, args)
                self.assertIn("error", out)
                self.assertIn("must be a whole number", out["error"]["message"])


class SetFieldsCase(McpCase):
    """Issue #1211: writing one subject took a create plus a set per
    field — a long chain of independent calls with no atomicity, so
    an interrupted writer left a partial record the next writer had
    to inventory and resume field by field. set_fields takes the
    whole list of (path, value) pairs for one subject and applies it
    all-or-nothing: every item goes through set's own validation,
    and a refusal anywhere leaves the record exactly as it stood."""

    def test_a_batch_applies_every_item_in_order(self):
        answer = self.call("set_fields", {
            "type": "hero", "id": "hero",
            "items": [{"path": "tags", "value": "brave, keeper"},
                      {"path": "lore.description", "value": "A brave keeper."}]},
            write=True)
        self.assertIsNone(answer["refused"])
        self.assertEqual(answer["applied"], ["tags", "lore.description"])
        doc = self.store.load("hero")
        self.assertEqual(doc["facets"]["tags"], ["brave", "keeper"])
        self.assertEqual(doc["facets"]["lore"]["description"], "A brave keeper.")

    def test_a_batch_with_a_refused_item_applies_nothing(self):
        answer = self.call("set_fields", {
            "type": "hero", "id": "hero",
            "items": [{"path": "lore.description", "value": "A brave keeper."},
                      {"path": "lore.nope", "value": "x"}]},
            write=True)
        self.assertEqual(answer["applied"], [])
        self.assertEqual(answer["refused"]["path"], "lore.nope")
        self.assertIn("no field 'nope'", answer["refused"]["reason"])
        # Issue #2062: the receipt says in so many words that nothing
        # was applied, so the empty list is never misread as partial
        # success.
        self.assertIn("nothing was applied", answer["note"])
        # The first item was valid on its own; the batch's refusal
        # still leaves the record exactly as it stood.
        self.assertEqual(self.store.load("hero")["facets"].get("lore", {}), {})

    def test_a_batch_refuses_a_malformed_item_and_writes_nothing(self):
        # An item with no value is refused before anything runs — by
        # the server's own argument validation, in plain words naming
        # the missing argument — and the record is untouched.
        got = self.call("set_fields", {
            "type": "hero", "id": "hero",
            "items": [{"path": "tags"}]},
            write=True)
        self.assertIn("error", got)
        self.assertIn("value", got["error"]["message"])
        self.assertEqual(self.store.load("hero")["facets"].get("tags"), [])

    def test_set_fields_needs_write_mode(self):
        got = self.call("set_fields", {
            "type": "hero", "id": "hero",
            "items": [{"path": "tags", "value": "brave"}]})
        self.assertTrue(got.get("isError"))
        self.assertIn("read-only", got["text"])
class OrientationCase(McpCase):
    """Issue #1210: the surface is large and flat, and a cold caller had
    no cheap way to learn what families of tools exist before
    enumerating everything — the smith-test failure, where a workflow
    hand-rolled sheet-slicing the imaging suite already did. The
    server now describes itself: an orient tool returns the family
    map, and the initialize answer carries the same map as its
    instructions, both composed from the live registry so the map
    cannot drift from the territory."""

    def _listed(self):
        req = {"jsonrpc": "2.0", "id": 7, "method": "tools/list"}
        got = self.drive(req)
        return [t["name"] for t in got[7]["result"]["tools"]]

    def test_orient_partitions_the_whole_surface(self):
        answer = self.call("orient")
        families = answer["families"]
        members = [(fam["family"], name) for fam in families for name in fam["tools"]]
        # The map partitions the operations: every (family, operation)
        # pair is on the map exactly once — a bare operation name may
        # stand under two roots (find is both the subjects search and
        # the img template match), the pair may not repeat — and the
        # counts the map claims are the counts it lists. The served
        # tools/list is the families themselves (issue #563).
        self.assertEqual(sorted(self._listed()),
                         sorted(fam["family"] for fam in families))
        self.assertEqual(len(members), len(set(members)))
        self.assertEqual(answer["total"], len(members))
        for fam in families:
            self.assertEqual(fam["count"], len(fam["tools"]), fam["family"])
            self.assertTrue(fam["purpose"].strip(), fam["family"])
            detail = self.call("orient", {"family": fam["family"]})
            self.assertEqual([op["name"] for op in detail["operations"]],
                             fam["tools"], fam["family"])

    def test_orient_names_the_imaging_family(self):
        # The family the smith test never found: the imaging suite is
        # on the map under its own name, split and snap and all.
        answer = self.call("orient")
        imaging = [f for f in answer["families"] if f["family"] == "img"]
        self.assertEqual(len(imaging), 1)
        self.assertIn("split", imaging[0]["tools"])
        self.assertIn("snap", imaging[0]["tools"])

    def test_orient_words_point_a_cold_caller_at_find(self):
        # The Critic desk's evidence on #1210: get demands the exact
        # type up front and nothing said so. The map's words say it:
        # find first, then get with the type find returned.
        answer = self.call("orient")
        self.assertIn("find", answer["words"])
        self.assertIn("type", answer["words"])

    def test_initialize_instructions_carry_the_map(self):
        req = {"jsonrpc": "2.0", "id": 3, "method": "initialize", "params": {}}
        got = self.drive(req)
        instructions = got[3]["result"]["instructions"]
        answer = self.call("orient")
        for fam in answer["families"]:
            self.assertIn(fam["family"], instructions)
            self.assertIn(str(fam["count"]), instructions)
        self.assertIn("orient", instructions)


class ServerSubstrate(GameCase):
    """Issue #844: the server names its substrate, and names a move.

    The stamp probe is the seam: a callable standing in for the checkout
    read, so a move is the probe's answer changing under a live server.
    """

    def setUp(self):
        super().setUp()
        self.backend = Backend(load_game(self.root))

    def call(self, server, name, args=None):
        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        row = json.loads(server.handle(json.dumps(req)))
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def test_server_info_names_the_loaded_checkout(self):
        server = Server(self.backend, stamp=lambda: "a" * 40)
        got = self.call(server, "server_info")
        self.assertEqual(got["checkout"], "a" * 40)
        self.assertEqual(got["checkout_now"], "a" * 40)
        self.assertFalse(got["moved"])
        self.assertEqual(got["version"], __version__)
        self.assertEqual(got["interpreter"], sys.executable)
        self.assertIn("still stands there", got["words"])

    def test_server_info_names_a_checkout_that_moved(self):
        head = {"now": "a" * 40}
        server = Server(self.backend, stamp=lambda: head["now"])
        head["now"] = "b" * 40
        got = self.call(server, "server_info")
        self.assertEqual(got["checkout"], "a" * 40)
        self.assertEqual(got["checkout_now"], "b" * 40)
        self.assertTrue(got["moved"])
        self.assertIn("moved to " + "b" * 12, got["words"])
        self.assertIn("Restart the server", got["words"])

    def test_server_info_is_honest_when_no_checkout_can_be_read(self):
        server = Server(self.backend, stamp=lambda: None)
        got = self.call(server, "server_info")
        self.assertIsNone(got["checkout"])
        self.assertIsNone(got["checkout_now"])
        self.assertFalse(got["moved"])
        self.assertIn("cannot name its checkout", got["words"])

    def test_server_info_answers_in_read_only_mode(self):
        server = Server(self.backend, stamp=lambda: "a" * 40)
        self.assertFalse(server.write)
        got = self.call(server, "server_info")
        self.assertEqual(got["checkout"], "a" * 40)
        self.assertFalse(got["write"])

    def _state(self, **over):
        """A state probe's answer, current and clean unless overridden."""
        state = {"head": "a" * 40, "branch": "main", "detached": False,
                 "dirty": False, "changed": 0, "origin_main": "a" * 40,
                 "behind": 0, "ahead": 0}
        state.update(over)
        return state

    def test_server_info_reports_a_current_checkout(self):
        server = Server(self.backend, stamp=lambda: "a" * 40,
                        state=lambda at=None: self._state())
        got = self.call(server, "server_info")
        self.assertEqual(got["branch"], "main")
        self.assertFalse(got["detached"])
        self.assertFalse(got["dirty"])
        self.assertEqual(got["behind"], 0)
        self.assertEqual(got["ahead"], 0)
        self.assertTrue(got["current"])
        self.assertIn("matches origin/main", got["words"])

    def test_server_info_names_a_lagging_checkout_with_its_count(self):
        server = Server(self.backend, stamp=lambda: "a" * 40,
                        state=lambda at=None: self._state(behind=3,
                                                  origin_main="b" * 40))
        got = self.call(server, "server_info")
        self.assertEqual(got["behind"], 3)
        self.assertFalse(got["current"])
        self.assertIn("3 commits behind origin/main", got["words"])
        self.assertIn("restart the server", got["words"])

    def test_server_info_names_detached_and_dirty(self):
        server = Server(self.backend, stamp=lambda: "a" * 40,
                        state=lambda at=None: self._state(branch=None, detached=True,
                                                  dirty=True, changed=2))
        got = self.call(server, "server_info")
        self.assertTrue(got["detached"])
        self.assertIsNone(got["branch"])
        self.assertTrue(got["dirty"])
        self.assertEqual(got["changed"], 2)
        self.assertIn("no branch", got["words"])
        self.assertIn("2 uncommitted changes", got["words"])

    def test_server_info_is_honest_when_origin_cannot_be_compared(self):
        server = Server(self.backend, stamp=lambda: "a" * 40,
                        state=lambda at=None: self._state(origin_main=None,
                                                  behind=None, ahead=None))
        got = self.call(server, "server_info")
        self.assertIsNone(got["origin_main"])
        self.assertIsNone(got["behind"])
        self.assertIsNone(got["current"])
        self.assertIn("cannot compare the checkout with origin", got["words"])

    def test_server_info_currency_is_measured_from_the_loaded_stamp(self):
        # Issue #1719: the planted stale-stamp case. The checkout is
        # fast-forwarded after startup — the stamp probe now answers
        # the new HEAD, standing at origin/main — but the server
        # still serves the code it loaded. The state probe is told
        # the loaded stamp and prices that code: behind by the move
        # and not current, whatever the checkout's HEAD now matches.
        head = {"now": "a" * 40}
        seen = []

        def state(at=None):
            seen.append(at)
            return self._state(behind=2, origin_main="b" * 40)

        server = Server(self.backend, stamp=lambda: head["now"],
                        state=state)
        head["now"] = "b" * 40
        got = self.call(server, "server_info")
        self.assertEqual(seen, ["a" * 40])
        self.assertTrue(got["moved"])
        self.assertEqual(got["behind"], 2)
        self.assertFalse(got["current"])
        self.assertIn("2 commits behind origin/main", got["words"])

    def test_server_info_does_not_claim_a_match_when_the_distance_is_unread(self):
        # Issue #1719: an origin ref stands, but the counts could not
        # be read — unknown in the data, and the words do not round
        # the unknown up to a match.
        server = Server(self.backend, stamp=lambda: "a" * 40,
                        state=lambda at=None: self._state(behind=None,
                                                          ahead=None))
        got = self.call(server, "server_info")
        self.assertIsNone(got["behind"])
        self.assertIsNone(got["ahead"])
        self.assertIsNone(got["current"])
        self.assertNotIn("matches origin/main", got["words"])
        self.assertIn("whether its code is current is unknown",
                      got["words"])

    def test_server_info_ahead_of_origin_is_not_current(self):
        # Code standing ahead of origin/main is not origin/main's
        # code: current is the exact-match claim, in data and words.
        server = Server(self.backend, stamp=lambda: "a" * 40,
                        state=lambda at=None: self._state(
                            ahead=2, origin_main="b" * 40))
        got = self.call(server, "server_info")
        self.assertEqual(got["ahead"], 2)
        self.assertFalse(got["current"])
        self.assertIn("2 commits ahead of origin/main", got["words"])

    def test_the_first_reply_does_not_wait_for_the_state_probe(self):
        # Issue #1214: the announcement's checkout-state probe runs on
        # its own thread; a caller gets its first answer while the
        # probe is still running, and the line still lands before
        # serve() returns.
        import threading as _threading

        gate = _threading.Event()
        out = io.StringIO()
        err = io.StringIO()
        req = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        done = []

        def state(at=None):
            gate.wait(30)
            return self._state(behind=5)

        def run():
            done.append(serve(self.backend, inp=io.StringIO(json.dumps(req) + "\n"),
                              out=out, err=err, stamp=lambda: "c" * 40,
                              state=state))

        worker = _threading.Thread(target=run)
        worker.start()
        try:
            for _ in range(300):
                if out.getvalue():
                    break
                _threading.Event().wait(0.01)
            self.assertIn('"id": 1', out.getvalue())
            self.assertEqual(done, [])  # serve() still waits on the probe
        finally:
            gate.set()
            worker.join(30)
        self.assertEqual(done, [0])
        self.assertIn("5 behind origin/main", err.getvalue())

    def test_the_job_api_is_built_on_first_use_with_the_loaded_stamp(self):
        # Issue #1214: Server construction does not build the studio
        # Api; the first job call builds it, stamped with the stamp
        # the server itself loaded under — one probe, not two.
        server = Server(self.backend, stamp=lambda: "d" * 40,
                        state=lambda at=None: self._state())
        self.assertIsNone(server._api)
        api = server.api
        self.assertIs(api, server.api)
        self.assertEqual(api.substrate.checkout, "d" * 40)

    def test_serve_announces_a_lagging_checkout_on_stderr(self):
        err = io.StringIO()
        out = io.StringIO()
        req = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        code = serve(self.backend, inp=io.StringIO(json.dumps(req) + "\n"),
                     out=out, err=err, stamp=lambda: "c" * 40,
                     state=lambda at=None: self._state(behind=5))
        self.assertEqual(code, 0)
        self.assertIn("5 behind origin/main", err.getvalue())

    def test_serve_announces_its_substrate_on_stderr(self):
        err = io.StringIO()
        out = io.StringIO()
        req = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        code = serve(self.backend, inp=io.StringIO(json.dumps(req) + "\n"),
                     out=out, err=err, stamp=lambda: "c" * 40)
        self.assertEqual(code, 0)
        line = err.getvalue()
        self.assertIn("dd mcp:", line)
        self.assertIn("c" * 12, line)
        self.assertIn(__version__, line)
        self.assertIn(sys.executable, line)
        # The protocol stream carries only the protocol.
        rows = [json.loads(x) for x in out.getvalue().splitlines()]
        self.assertEqual(rows[0]["result"], {})


class AgentTuneCase(McpCase):
    """Issue #2065: the tune loop on the agent route — the server asks, the
    agent reviews and edits with its own tools, the loop keeps the
    discipline and the dd.tune/1 report."""

    LOCKED = "Flat magenta plate, even light, no text."

    def start(self, **extra):
        return self.call("tune_start",
                         {"type": "coin", "id": "gold", "step": "art",
                          "image": str(self.pic), "role": "isolated",
                          "locked": [self.LOCKED], **extra}, write=True)

    def test_the_loop_runs_over_the_wire(self):
        start = self.start()
        self.assertEqual(start["state"], "awaiting")
        ask = start["ask"]
        self.assertEqual(ask["kind"], "review")
        self.assertIn("magenta", [c["id"] for c in ask["checks"]])
        session = start["session"]
        out = self.call("tune_answer",
                        {"session": session,
                         "verdict": {"verdict": "fail", "failed": ["magenta"],
                                     "checks": [{"id": "magenta", "pass": False,
                                                 "reason": "a gradient, not a flat field"}]}},
                        write=True)
        ask = out["ask"]
        self.assertEqual(ask["kind"], "edit")
        self.assertIn("A flat magenta background.", ask["prompt"])  # the fix library's correction
        self.assertIn(self.LOCKED, ask["prompt"])  # the locked line, exactly as written
        out = self.call("tune_answer", {"session": session, "image": str(self.pic2)}, write=True)
        self.assertEqual(out["ask"]["kind"], "review")
        self.assertEqual(out["ask"]["turn"], 1)
        out = self.call("tune_answer",
                        {"session": session,
                         "verdict": {"verdict": "pass", "failed": [],
                                     "checks": [{"id": "magenta", "pass": True, "reason": ""}]}},
                        write=True)
        self.assertEqual(out["state"], "done")
        self.assertEqual(out["report"]["schema"], "dd.tune/1")
        self.assertEqual(out["report"]["status"], "pass")
        self.assertEqual(out["report"]["locked"], [self.LOCKED])
        standing = self.call("tune_status", {"session": session})
        self.assertEqual(standing["report"]["status"], "pass")

    def test_an_unjudged_check_holds_never_passes(self):
        start = self.start()
        out = self.call("tune_answer",
                        {"session": start["session"],
                         "verdict": {"verdict": "fail", "failed": [], "checks": [],
                                     "unjudged": ["facing"]}},
                        write=True)
        self.assertEqual(out["state"], "done")
        self.assertEqual(out["report"]["status"], "hold")
        self.assertEqual(out["report"]["steps"][0]["unjudged"], ["facing"])

    def test_start_and_answer_need_write(self):
        out = self.call("tune_start",
                        {"type": "coin", "id": "gold", "step": "art",
                         "image": str(self.pic), "role": "isolated"})
        self.assertTrue(out.get("isError"))
        self.assertIn("read-only", out["text"])
        start = self.start()
        out = self.call("tune_answer",
                        {"session": start["session"], "verdict": {"failed": []}})
        self.assertTrue(out.get("isError"))
        self.assertIn("read-only", out["text"])
