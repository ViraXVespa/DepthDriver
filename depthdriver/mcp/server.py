"""The MCP server for agents (docs/design/mcp-server.md).

A wrapper over the same layers as the CLI and the studio JSON API — the
`depthdriver.data` functions, the `dd img` tools, the catalog loaders, the
build-list generator, `Status` and the studio `Backend`. It adds no behaviour
of its own. Standard library only: the MCP protocol here is JSON-RPC 2.0 over
standard input/output, one message per line. Standard output carries only the
protocol; anything for a person goes to standard error.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import traceback
import uuid

from depthdriver import __version__
from depthdriver.catalog import bricks as bricks_mod
from depthdriver.catalog import scenarios as scenarios_mod
from depthdriver.style import packs as packs_mod
from depthdriver.config.host import who
from depthdriver import shipcatalog as catalog
from depthdriver.core import roadmap
from depthdriver import buildlist, flow, hwprofiles as profiles
from depthdriver import status as status_mod
from depthdriver.core.check import run_check
from depthdriver.jobs import Registry
from depthdriver.data import (all_associations, association_feed,
                              association_words, brick_ref_declaration,
                              cast_types, families_with_origin, find, find_links,
                              find_pair_records, get, graph, linked_flags,
                              read_cell_catalog, ref_drift, ref_tree, rule_feed,
                              rule_words, subject_fills, subject_ref_rules,
                              tag_pool, type_ref_rules,
                              workflow_ref_declaration)
from depthdriver.data.bodyroute import sprite_read_view
from depthdriver.data.voice import (profile_view, subject_voice_rules,
                                    voice_rule_feed, voice_rule_words, voice_view)
from depthdriver.data.progression import load_progression
from depthdriver.imaging import NeedsOpenCV, NeedsTesseract
from depthdriver.imaging.cli import TOOLS as IMG_TOOLS
from depthdriver.studio.api import Api
from depthdriver.studio.backend import ApiError, Backend
from depthdriver.studio.substrate import Substrate

PROTOCOL_VERSION = "2024-11-05"
READ_ONLY_MESSAGE = "read-only: start `dd mcp --write` to change anything"
DEFAULT_LIMIT = 50
MAX_LIMIT = 200

# Picture tools that only look: they run read-only. Everything else under `img_`
# writes a picture and needs --write, except the conditional ones in `_img_writes`.
# The gate-report family (guide-check, anim-qa, stage-qa, markers, style, anchors) lives
# here with the other reports: they take no --out and write nothing, and a
# read-only agent exists to run exactly those checks. The classification of
# every registered img tool is pinned by test (tests/unit/test_mcp.py), so a
# new tool cannot drift into the writer default unclassified.
IMG_LOOK_ONLY = {"info", "probe", "count", "spans", "contrast", "ocr", "palette",
                 "seams", "seam-proof", "motion", "edges", "sharpness", "rim", "find",
                 "proportions", "faces", "colours", "prop-set",
                 "guide-check", "anim-qa", "stage-qa", "markers", "style", "anchors",
                 "classes", "census"}


class _ParamsError(ValueError):
    """Arguments that do not fit a tool: answered as JSON-RPC -32602, not as a tool error."""


class _UnknownMethod(ValueError):
    """A method the server does not have: -32601, not an argument problem."""


# The kind a feedback report is filed under. The studio stores the lowercase id
# ("gap", "bug", "feedback", "checker-miss"); the display word ("Gap", "Bug",
# "Feedback", "Checker miss") is accepted too and stored the same way.
_FEEDBACK_KIND_IDS = {"gap": "gap", "bug": "bug", "feedback": "feedback", "checker-miss": "checker-miss",
                      "Gap": "gap", "Bug": "bug", "Feedback": "feedback", "Checker miss": "checker-miss"}


class _StrictParser(argparse.ArgumentParser):
    """An argparse parser that raises instead of printing and exiting."""

    def error(self, message: str):  # noqa: D102 - argparse hook
        raise _ParamsError(message)


# ---- argument validation -----------------------------------------------------

def _check_value(schema: dict, value: object, where: str) -> None:
    """Raise _ParamsError when one value does not fit its schema shape."""
    if value is None:
        return  # explicit null means "absent" for an optional argument
    kind = schema.get("type")
    if kind == "string" and not isinstance(value, str):
        raise _ParamsError(f"{where} must be words")
    if kind == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
        raise _ParamsError(f"{where} must be a whole number")
    if kind == "number" and (not isinstance(value, (int, float)) or isinstance(value, bool)):
        raise _ParamsError(f"{where} must be a number")
    if kind == "boolean" and not isinstance(value, bool):
        raise _ParamsError(f"{where} must be yes or no (true or false)")
    if kind == "array":
        if not isinstance(value, list):
            raise _ParamsError(f"{where} must be a list")
        item_schema = schema.get("items") or {}
        for i, item in enumerate(value):
            _check_value(item_schema, item, f"{where}[{i}]")
    if kind == "object":
        if not isinstance(value, dict):
            raise _ParamsError(f"{where} must be an object")
        _validate(schema, value, where)
    if "enum" in schema and value not in schema["enum"]:
        raise _ParamsError(f"{where} must be one of {', '.join(str(v) for v in schema['enum'])}")


def _validate(schema: dict, args: object, where: str = "arguments") -> None:
    """Raise _ParamsError when the arguments do not fit the tool's shape."""
    if not isinstance(args, dict):
        raise _ParamsError(f"{where} must be an object")
    props = schema.get("properties", {})
    for key, value in args.items():
        if key not in props:
            if schema.get("additionalProperties") is False:
                raise _ParamsError(f"no argument {key!r}")
            continue
        _check_value(props[key], value, f"{where}.{key}")
    for key in schema.get("required", []):
        if key not in args or args[key] is None:
            raise _ParamsError(f"missing argument {key!r}")


def _page(items: list, args: dict) -> tuple[list, int, int, int]:
    """One page of a list: (page, total, limit, offset). Limits are part of the shape."""
    limit = args.get("limit", DEFAULT_LIMIT)
    offset = args.get("offset", 0)
    if limit is None:
        limit = DEFAULT_LIMIT
    if offset is None:
        offset = 0
    if not 1 <= limit <= MAX_LIMIT:
        raise _ParamsError(f"limit must be a whole number from 1 to {MAX_LIMIT}")
    if offset < 0:
        raise _ParamsError("offset must be a whole number from 0")
    return items[offset:offset + limit], len(items), limit, offset


def _plain(exc: BaseException) -> str:
    """The plain-words message of an error, as the CLI would print it."""
    return str(getattr(exc, "message", None) or exc) or exc.__class__.__name__


# ---- argument shapes ---------------------------------------------------------

def _args(*required: str, **props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(required),
            "additionalProperties": False}


def _str(desc: str) -> dict:
    return {"type": "string", "description": desc}


def _int(desc: str) -> dict:
    return {"type": "integer", "description": desc}


def _num(desc: str) -> dict:
    return {"type": "number", "description": desc}


def _bool(desc: str) -> dict:
    return {"type": "boolean", "description": desc}


def _any(desc: str) -> dict:
    return {"description": desc}


def _obj(desc: str) -> dict:
    return {"type": "object", "description": desc}


def _strs(desc: str) -> dict:
    return {"type": "array", "items": {"type": "string"}, "description": desc}


def _opt(schema: dict) -> dict:
    return schema


def _paging(props: dict) -> dict:
    props["limit"] = {"type": "integer",
                      "description": f"how many rows to return (default {DEFAULT_LIMIT}, at most {MAX_LIMIT})"}
    props["offset"] = {"type": "integer", "description": "rows to skip (default 0)"}
    return props


# ---- image tools: schemas from the same argparse definitions -----------------

def _json_type(action: argparse.Action) -> dict:
    """The JSON shape of one argparse action (the same definitions as `dd img`)."""
    if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
        return {"type": "boolean"}
    base = {"type": "integer"} if action.type is int else \
        {"type": "number"} if action.type is float else {"type": "string"}
    if action.nargs in ("+", "*") or isinstance(action, argparse._AppendAction):
        return {"type": "array", "items": base}
    return base


def _img_schema(parser: argparse.ArgumentParser) -> dict:
    """The input shape of one `dd img` tool, read off its own argparse parser."""
    props: dict[str, dict] = {}
    required: list[str] = []
    for action in parser._actions:
        if isinstance(action, argparse._HelpAction) or action.dest == "json":
            continue
        if action.default is argparse.SUPPRESS:
            continue
        prop = _json_type(action)
        prop["description"] = action.help or ""
        if action.choices is not None:
            prop["enum"] = list(action.choices)
        props[action.dest] = prop
        if action.required:
            required.append(action.dest)
    return {"type": "object", "properties": props, "required": required,
            "additionalProperties": False}


def _img_tokens(parser: argparse.ArgumentParser, args: dict) -> list[str]:
    """The command-line words for one `dd img` call, from the tool arguments."""
    tokens: list[str] = []
    for action in parser._actions:
        if isinstance(action, argparse._HelpAction) or action.dest == "json":
            continue
        value = args.get(action.dest)
        if value is None:
            continue
        if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
            if value:
                tokens.append(action.option_strings[0])
        elif isinstance(action, argparse._AppendAction):
            for item in value:
                tokens.extend([action.option_strings[0], str(item)])
        elif action.nargs in ("+", "*"):
            tokens.extend(str(item) for item in value)
        elif not action.option_strings:
            tokens.append(str(value))
        else:
            tokens.extend([action.option_strings[0], str(value)])
    return tokens


def _img_writes(name: str, ns: argparse.Namespace) -> bool:
    """Whether this `dd img` call would write a file (read-only mode refuses it)."""
    if name in IMG_LOOK_ONLY:
        return False
    if name == "diff":
        return bool(ns.heatmap)
    if name == "pose-variant":
        return bool(ns.ask and not ns.dry_run)
    if name == "regions":
        return bool(ns.annotate or ns.out)
    if name == "pixelgrid":
        return bool(ns.sample or ns.fill)
    if name == "filter":
        return not ns.list
    if name == "style-profile":
        return bool(ns.out)
    if name == "patch":
        # The region-hash read and the verify audit write nothing; an
        # apply writes its output file. (design/region-patches.md)
        return bool(ns.out and not ns.verify
                    and (ns.patch or ns.patch_file or ns.patch_stdin))
    return True


def _make_img_handler(name: str, setup, run):
    """One `img_<name>` tool: the same parser, the same function, as `dd img`."""
    parser = _StrictParser(prog=f"dd img {name}")
    setup(parser)
    schema = _img_schema(parser)

    def handler(server: "Server", args: dict) -> dict:
        try:
            ns = parser.parse_args(_img_tokens(parser, args))
        except SystemExit:
            raise _ParamsError("arguments do not fit this tool") from None
        ns.tool = name
        ns.json = False
        if not server.write and _img_writes(name, ns):
            raise ValueError(READ_ONLY_MESSAGE)
        try:
            res = run(ns)
        except (NeedsOpenCV, NeedsTesseract) as exc:
            raise ValueError(str(exc)) from None
        except Exception as exc:  # keep the server alive; the message is the error
            if exc.__class__.__module__.startswith("PIL"):
                raise ValueError(f"cannot read the input: {exc}") from None
            raise
        failed = bool(res.pop("fail", False))
        return {"ok": not failed, "tool": name, **res}

    return schema, handler


# ---- the tools ---------------------------------------------------------------

class _Tool:
    def __init__(self, name: str, description: str, schema: dict, handler) -> None:
        self.name = name
        self.description = description
        self.schema = schema
        self.handler = handler


def _op_gloss(description: str) -> str:
    """One operation's line in a root tool's index: its description's first
    sentence, without the "Not for ..." clause — the index is for choosing,
    the full text lives behind the orient operation. A description that
    leads with its return shape (`{...}`) glosses from the prose after the
    shape instead: the shape names no purpose."""
    text = description.strip()
    if text.startswith("`{") or text.startswith("{"):
        text = text.split(" — ", 1)[1] if " — " in text else text
    text = text.split(" Not for ")[0].strip()
    cut = text.find(". ")
    if cut > 0:
        text = text[:cut]
    return text.rstrip(".")


def _op_arguments(tool: _Tool) -> str:
    """One operation's arguments as its root tool's index states them
    (issue #2716): the required names plain, the optional ones
    bracketed — composed from the operation's own schema, so the
    statement is the served shape, never a written list gone stale.
    An operation taking no arguments says so."""
    props = tool.schema.get("properties", {})
    if not props:
        return "no arguments"
    required = set(tool.schema.get("required", []))
    names = [name if name in required else f"[{name}]" for name in props]
    return "arguments: " + ", ".join(names)


def _make_root_handler(root: str, ops: dict[str, _Tool]):
    """One root tool's dispatch (issue #563): the op argument names the
    operation; the rest of the arguments are the operation's own, validated
    against the operation's own unchanged schema before its handler runs —
    so a consolidated surface keeps per-operation typed validation, and a
    bad argument fails with the same -32602 words the flat surface gave."""

    def handler(server: "Server", args: dict) -> dict:
        op = args.get("op")
        tool = ops.get(op) if isinstance(op, str) else None
        if tool is None:  # the root schema's enum refuses this first; a
            # direct call still gets a plain answer, never a crash
            raise _ParamsError(f"the {root} tool has no operation {op!r}; "
                               f"its operations are: {', '.join(ops)}")
        rest = {key: value for key, value in args.items() if key != "op"}
        _validate(tool.schema, rest)
        return tool.handler(server, rest)

    return handler


def _make_root_tool(name: str, purpose: str, ops: dict[str, _Tool]) -> _Tool:
    """One root tool over a family's operations (issue #563): its schema
    declares only the op selector — the operation's own arguments are
    validated by the dispatch against the operation's schema — and its
    description is the family's purpose plus the operation index, each
    operation's line carrying its arguments beside its purpose
    (issue #2716), so a caller can form the call from this surface
    alone, without learning the shape from a refusal."""
    index = "; ".join(f"{op} — {_op_gloss(tool.description)} ({_op_arguments(tool)})"
                      for op, tool in ops.items())
    description = (f"{purpose} One root tool with {len(ops)} operations: call it with "
                   f"op naming the operation and the operation's own arguments beside "
                   f"it. Operations: {index}")
    schema = {"type": "object",
              "properties": {"op": {"type": "string", "enum": list(ops),
                                    "description": "the operation to run"}},
              "required": ["op"]}
    return _Tool(name, description, schema, _make_root_handler(name, ops))


def _family_ops() -> list[tuple[str, str, dict[str, _Tool]]]:
    """The whole surface as (root, purpose, {op name: tool}): the families'
    own builders in their order, then the imaging family composed from the
    `dd img` definitions, its operations under their CLI names. The builders
    stay the registry's only source — the Server serves these operations
    under root tools (issue #563), and the doc guard and the trigger evals
    compose the same lists."""
    out = [(family, purpose, {tool.name: tool for tool in builder()})
           for family, builder, purpose in _FAMILIES]
    imaging: dict[str, _Tool] = {}
    for _group, name, help_, setup, run in IMG_TOOLS:
        schema, handler = _make_img_handler(name, setup, run)
        imaging[name] = _Tool(name, help_, schema, handler)
    out.append(("img", _IMAGING_PURPOSE, imaging))
    return out


def _root_tools() -> list[_Tool]:
    """The served surface: one root tool per family (issue #563)."""
    return [_make_root_tool(family, purpose, ops) for family, purpose, ops in _family_ops()]


def _data_tools() -> list[_Tool]:
    return [
        _Tool("get", "One subject record, whole, with every facet; exclude leaves named streams out of the read. Not for searching or listing subjects, use find; not for several records at once, use get_many.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    exclude=_opt(_strs("stream names to leave out of this read (the project names them in streams.yaml)"))),
              _h_get),
        _Tool("get_many", "Several subject records in one call, in order; one exclude list applies to every record. Not for one record only, use get.",
              _args("subjects", subjects={"type": "array", "description": "the subjects to read",
                                           "items": _args("type", "id", type=_str("the subject type"),
                                                          id=_str("the subject id"))},
                    exclude=_opt(_strs("stream names to leave out of every record in this call"))),
              lambda s, a: {"subjects": [_get_one(s, item, a.get("exclude")) for item in a["subjects"]]}),
        _Tool("find", "Subjects by type, tag or name: the public summary rows. Not for one subject's whole record, use get.",
              _args(type=_opt(_str("only this type")), tag=_opt(_str("only subjects with this tag")),
                     name=_opt(_str("only subjects whose name holds these words")),
                     **_paging({})),
              _h_find),
        _Tool("create", "Create a new subject of a type: blank, or copied from a template subject of the same type. Its id comes from the name unless id says otherwise. Needs --write. Not for uploading a lore file as a subject, use upload_lore; not for adding what a scenario brings, use apply_scenario.",
              _args("type", "name", type=_str("the subject type"), name=_str("the new subject's name"),
                     id=_opt(_str("the new subject's id (default: the name as a slug)")),
                     template=_opt(_str("the id of a subject of the same type to copy")),
                     by=_opt(_str("who wrote it"))),
              _h_create),
        _Tool("set", "Set one facet field on one subject, for example lore.description or the tags facet; or one field of a step's own data as sections.<step>.<field>, for example sections.dialog.lines; or the subject's picture registry as pictures: the whole list of its picture rows, each row an object naming its file and its state — pending (registered, not yet judged; the state a row holds when it names none), approved (standing: the export, the dataset and the sheets read it), rejected (turned back, kept as the attempt record) or hidden (kept in the registry, off the standing lists) — with any keys the row keeps beside those, a note, its provenance, a pose; a picture the list does not name leaves the registry. Or the subject's chain edits as chain.edits: a list of change objects, each naming op and step — bypass, remove, move (to: the step to sit before, or null for the end), insert (step names the new step, of a kind; params, stage and label may ride along), params (the step's own settings), link (with: the step whose settings it takes) or unlink. The prompts block is legacy: it stays on the record and get shows it, but set does not write that block and a run does not read it. Needs --write. Not for changing everything a search matches, use set_many; not for the reference pool, use refs_add.",
              _args("type", "id", "path", "value", type=_str("the subject type"), id=_str("the subject id"),
                     path=_str("facet.field, a list facet such as tags, sections.<step>.<field>, pictures, or chain.edits. Not prompts.detail or prompts.steps: that block is legacy — stored and shown, never read by a run"),
                     value=_any("the new value: words, a number, true/false, a list or an object"),
                     by=_opt(_str("who wrote it"))),
              _h_set),
        _Tool("set_many", "Set one facet field on every subject a find matches (by type, tag or name), in order; stops at the first refusal. The prompts block is legacy: it stays on the record and get shows it, but set does not write that block and a run does not read it. Needs --write. Not for one subject only, use set.",
              _args("path", "value", type=_opt(_str("only this type")), tag=_opt(_str("only subjects with this tag")),
                     name=_opt(_str("only subjects whose name holds these words")),
                     path=_str("facet.field, a list facet such as tags, sections.<step>.<field>, pictures, or chain.edits. Not prompts.detail or prompts.steps: that block is legacy — stored and shown, never read by a run"),
                     value=_any("the new value: words, a number, true/false, a list or an object"),
                     by=_opt(_str("who wrote it"))),
              _h_set_many),
        _Tool("set_fields", "Set several fields on ONE subject in one call, all-or-nothing: items is a list of {path, value} pairs, each set with set's own validation, and if any item is refused the record is restored to what it was before the batch — no partial writes. The answer names the applied paths, or the refused item with its reason and what was rolled back, and a refusal's answer says in so many words that nothing was applied. Needs --write. Not for one field only, use set; not for every subject a search matches, use set_many.",
              _args("type", "id", "items", type=_str("the subject type"), id=_str("the subject id"),
                    items={"type": "array", "description": "the fields to set, in order: each {path, value}",
                           "items": _args("path", "value", path=_str("facet.field, a list facet such as tags, or sections.<step>.<field>"),
                                          value=_any("the new value: words, a number, true/false, a list or an object"))},
                    by=_opt(_str("who wrote it"))),
              _h_set_fields),
        _Tool("link", "Record a link between one subject and another, creating a named relation between them. The link may be about a third subject (about, as type/id): its subject matter, never an end of the link — a report to a recipient about someone is a link to the recipient, about that someone. The link may also be one phase of the pair's sequence (phase, as {seq, scope}): a state that held for a span and was then replaced by a later phase; a pair shares one sequence across all its relations. Either end may name a kind rather than the individual (from_kind / to_kind, true): the claim is then of members of that subject's kind. And participation may be 'partial': the claim this link makes is only part of a whole, holding only partly for the named end — the rest is elsewhere and unstated — a share in words, never a percentage. Not for viewing a subject's existing links and neighbours, use graph.",
              _args("type", "id", "rel", "target", type=_str("the subject type"), id=_str("the subject id"),
                     rel=_str("the relation, for example drops"), target=_str("the other subject, as type/id"),
                     props=_opt(_obj("link values: words, numbers, yes/no, or a list of them for a prop declared many")),
                     about=_opt(_str("what the link is about, as type/id: a third subject the link concerns — the link is not to them")),
                     phase=_opt(_obj("the link's phase, when it is one of the pair's sequence: {seq: its place in the pair's story order, a positive whole number; scope: words naming the span it covers}")),
                     from_kind=_opt(_bool("true when the starting end names a kind, not the individual: the claim is of members of the subject's kind")),
                     to_kind=_opt(_bool("true when the target end names a kind, not the individual: the claim is of members of the target's kind")),
                     participation=_opt(_str("the share this link carries in its claim: 'partial', the one value it takes — the rest is elsewhere and unstated")),
                     by=_opt(_str("who wrote it"))),
              _h_link),
        _Tool("update_link", "Replace the values an existing link carries: props states the link's full set of values, checked against the relation's declared props before anything is stored, so a refused correction leaves the link untouched. The link must already exist. When the pair carries several links about different subjects, about names the one meant; when its links stand at more than one place in its phases, phase (a seq) names the one meant; an update never changes what a link is about or which phase it is. Not for creating a link, use link; not for viewing a subject's links and neighbours, use graph.",
              _args("type", "id", "rel", "target", type=_str("the subject type"), id=_str("the subject id"),
                     rel=_str("the relation, for example drops"), target=_str("the other subject, as type/id"),
                     props=_opt(_obj("the link's whole new values: words, numbers, yes/no, or a list of them for a prop declared many")),
                     about=_opt(_str("which link, when the pair carries several about different subjects: the one about this subject, as type/id")),
                     phase=_opt(_int("which link, when the pair's links stand at more than one place in its phases: the seq of the one meant")),
                     by=_opt(_str("who wrote it"))),
              _h_update_link),
        _Tool("pair", "Record a checked pair on a subject: the pair was checked and claim says what the check found — absent (no relation holds), unattested (a named relation is not there), distinct (not the same being under a named relation) or co-present (the two appear together, in a scope). A pair record is NOT a link and asserts no relation; it is stored in the subject's pair_records, never in its links. The subject named by target must exist, the claim must be one of the four words, and about_rel must name a declared relation. Needs --write. Not for creating a relation between subjects, use link; not for listing checked pairs, use pairs.",
              _args("type", "id", "target", "claim", type=_str("the subject type"), id=_str("the subject id"),
                     target=_str("the other subject, as type/id"),
                     claim=_str("what the check found: absent, unattested, distinct or co-present"),
                     about_rel=_opt(_str("the relation the claim is about (must be declared)")),
                     scope=_opt(_str("where the check looked, in words")),
                     note=_opt(_str("the check's finding, in words")),
                     source=_opt(_str("where the check's evidence lives")),
                     by=_opt(_str("who wrote it"))),
              _h_pair),
        _Tool("pair_remove", "Remove a pair record between two subjects, from whichever side it is named; claim and about_rel narrow which record goes when the pair holds several. Needs --write. Not for removing a link between subjects.",
              _args("type", "id", "target", type=_str("the subject type"), id=_str("the subject id"),
                     target=_str("the other subject, as type/id"),
                     claim=_opt(_str("which claim's record to remove: absent, unattested, distinct or co-present")),
                     about_rel=_opt(_str("only the record about this relation")),
                     by=_opt(_str("who wrote it"))),
              _h_pair_remove),
        _Tool("remove_subject", "Remove a subject from the project: the links pointing at it and the checked pairs naming it come off the subjects that hold them, links about it lose their about, and every subject it was connected to is flagged 'Might need a look'. The removal is never refused because other subjects link to it. The report names what was taken and what was flagged, and the subject's folder (left standing, with its file count). Needs --write. Not for removing one link; not for removing a checked pair, use pair_remove.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    by=_opt(_str("who removed it"))),
              _h_remove_subject),
        _Tool("pairs", "Pair records across the whole project matching every filter given: the claim word, the relation a record is about, the holder or the other subject (as type/id), or pair — the two subjects as type/id,type/id — for everything checked about one pair, either direction. Each result names the holder, the other subject, the claim and the record's fields. Pair records are checked pairs, never links. Read-only. Not for links, use links; not for one subject's neighbours, use graph.",
              _args(claim=_opt(_str("only this claim: absent, unattested, distinct or co-present")),
                    about_rel=_opt(_str("only records about this relation")),
                    pair=_opt(_str("the pair to answer for, as type/id,type/id")),
                    **{"from": _opt(_str("only records held by this subject, as type/id")),
                       "with": _opt(_str("only records about this subject, as type/id")),
                       **_paging({})}),
              _h_pairs),
        _Tool("graph", "One subject together with all its neighbours: the subjects it links to and the subjects that link to it or point at it; its checked pair records ride under their own pair_records key, never as neighbours; and links that are about it — where it is the subject matter, not an end — ride under their own subject_of key, never as neighbours either. Not for creating a link, use link.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id")),
              lambda s, a: graph(s.backend.store, a["type"], a["id"])),
        _Tool("links", "Links across the whole project matching every filter given: the relation, the from/to subject (as type/id) or type, one prop condition — prop alone asks that links carry it; prop with a value asks equality, or membership when the prop holds a list, as stance does — about: the subject a link is about (as type/id), a mention query that returns the links whose subject matter it is: every report concerning that subject, whoever sent it, and every further relation concerning it — never the links pointing at it — phase: 'phased' for only phased links, a seq for only that phase's, or 'current' for each pair's latest phase with standing links always included — what holds now, without the superseded phases answering too — endpoint_kind: 'from', 'to' or 'any', for links with a kind-level end on that side — an end naming a kind rather than the individual subject — and participation: 'partial', for links whose claim is only part of its whole, the rest done elsewhere and unstated. Each result names the from-subject, the relation, the target, what the link is about when it is about someone, its phase when it is phased, whether either end names a kind, its participation when it carries one, and the link's whole props. Read-only. Not for one subject's neighbours, use graph; not for creating a link, use link.",
              _args(rel=_opt(_str("only this relation")),
                    from_type=_opt(_str("only links starting from this type")),
                    to_type=_opt(_str("only links pointing at this type")),
                    prop=_opt(_str("only links carrying this prop")),
                    value=_opt(_any("the prop's value: equality, or membership for a list prop")),
                    about=_opt(_str("only links about this subject, as type/id")),
                    phase=_opt(_any("only links at a place in a pair's sequence: 'phased', a phase number, or 'current'")),
                    endpoint_kind=_opt(_str("only links with a kind-level end: 'from', 'to' or 'any'")),
                    participation=_opt(_str("only links carrying this share in their claim: 'partial'")),
                    **{"from": _opt(_str("only links starting from this subject, as type/id")),
                       "to": _opt(_str("only links pointing at this subject, as type/id")),
                       **_paging({})}),
              _h_links),
        _Tool("upload_lore", "Upload a markdown file as a lore subject: its text is the lore, the name comes from the file's first heading or its file name.",
              _args("filename", "text", filename=_str("the file name, ending .md"), text=_str("the markdown text"),
                     name=_opt(_str("the lore name (default: first heading, else the file name)")),
                     by=_opt(_str("who wrote it"))),
              _h_upload_lore),
        _Tool("tag_pool", "The tags a prompt can reference for one subject: its own tags, then the tags of everything it links to.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id")),
              lambda s, a: tag_pool(s.backend.store, a["type"], a["id"])),
        _Tool("sheet_compose", "Compose a subject's portable character reference sheet (issue #1015): one image built from the subject's own pictures — its front/side/back/other views (named here, or the picture registry's stills by view), a details strip, a palette derived from the views, and typeset identity lines — registered on the subject's picture registry with its full provenance (source files with their hashes, the sheet's own hash, when, by whom). Needs --write. Not for the reference pool, use refs_add; not for one picture, use get.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    front=_opt(_str("the front view picture (default: the registry's front still)")),
                    side=_opt(_str("the side view picture")),
                    back=_opt(_str("the back view picture")),
                    other=_opt(_str("a fourth view picture")),
                    details=_opt(_strs("detail pictures for the sheet's details strip (up to four)")),
                    lines=_opt(_strs("identity lines typeset on the sheet (default: the subject's name and kind)")),
                    height=_opt(_str("the subject's height, typeset as the sheet's scale line")),
                    by=_opt(_str("who composed it"))),
              _h_sheet_compose),
        _Tool("sheet_lock", "Lock a subject's reference sheet: frozen against silent change until deliberately unlocked with sheet_unlock. A locked sheet is never overwritten — a later sheet_compose writes a fresh version beside it. Needs --write. Not for composing, use sheet_compose.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    version=_opt(_int("which sheet version (default: the latest)")),
                    by=_opt(_str("who locked it"))),
              _h_sheet_lock),
        _Tool("sheet_unlock", "Unlock a subject's locked reference sheet so a recompose can replace it. The unlock is the deliberate act; earlier versions stay on the record. Needs --write.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    version=_opt(_int("which sheet version (default: the latest)"))),
              _h_sheet_unlock),
        _Tool("sheet_verify", "Audit a subject's reference sheets against their provenance: the sheet file's own hash and every source picture's. Read-only. Returns ok and the problems found — a locked sheet with any drift is the silent change the lock exists to catch.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id")),
              _h_sheet_verify),
        _Tool("typeset", "Typeset one story-scene panel (issue #2895): render the panel's declared lettering rows and its standing detail objects onto its approved picture, deterministically — the same declarations over the same picture render the same picture, byte for byte — and write the typeset still beside the picture (or at out, under the game root), returning the render's account: what was typeset under what direction, and what stood unperformed. Text is typeset by the tooling, never generated into art; the still is not registered as approved. Refuses in plain words when the panel holds no approved picture or declares nothing the typesetter performs. Needs --write. Not for composing a panel from its layers, use the composite step; not for a reference sheet, use sheet_compose.",
              _args("type", "id", "panel", type=_str("the subject type"), id=_str("the subject id"),
                    panel=_str("the panel row to typeset"),
                    step=_opt(_str("the panels step (default: panels)")),
                    out=_opt(_str("write the typeset still here, under the game root (default: beside the panel's picture, as <name>.typeset.png)"))),
              _h_typeset),
        _Tool("effects", "Lay one story-scene panel's declared effects over its approved picture (issue #2897): each effect the panel declares at over-frame depth is resolved from its declared source — standing art (a subject's approved picture), a declared plate (the pool entry carrying the named form, keyed and trimmed), or a procedural render by the leg's own tool (static, flash, whiteout, glow) — and laid under its declared blend at its declared strength, deterministically: the same declarations over the same picture render the same picture, byte for byte. Writes the effects still beside the picture (or at out, under the game root) and returns the laying's account: what was laid from what source, and what stood unperformed or at a depth the composite step lays. The still is not registered as approved. Refuses in plain words when the panel holds no approved picture, declares no effects, or names material that does not stand. Needs --write. Not for composing a panel from its layers, use the composite step; not for lettering and detail objects, use typeset.",
              _args("type", "id", "panel", type=_str("the subject type"), id=_str("the subject id"),
                    panel=_str("the panel row whose effects to lay"),
                    step=_opt(_str("the panels step (default: panels)")),
                    out=_opt(_str("write the effects still here, under the game root (default: beside the panel's picture, as <name>.effects.png)"))),
              _h_effects),
        _Tool("prompt", "The prompt packet DepthDriver itself composes for one subject's step and a kind of run: the composed prompt, the negative, the reference pictures the run would be fed (the uploads, and which pool slots they came from), and the workflow it picks — the same packet `dd run --dry-run` prints, from the same composition, so an agent can generate the art with an external generator and file it back. The packet names the subject's identity — its name and the identity words at lore.description — or stamps plainly that it carries no identity and where identity lives; it declares its portable parts (prompt, negative, identity) against the local route's cargo (the workflow, the uploads, the ComfyUI api payload), states how the negative travels when the game's declared route takes no negative parameter (folded into the prompt, named on the packet), and it states on its face any premise the prompt asserts that the subject does not meet. For a step that makes one picture per panel row (a story scene's panels step), name the panel: the packet is that row's own — its description as the prompt's core under the type's lock, its framing, and its cast subjects' lent approved pictures as references with their role records — and a panels step asked without a panel refuses and names its panels. Read-only: it plans the run and contacts nothing. Not for the tags a prompt can reference, use tag_pool; not for generating the art here, use refs_fill; not for everything the subject still needs, use art_needs.",
              _args("type", "id", "step", "kind", type=_str("the subject type"), id=_str("the subject id"),
                    step=_str("the step whose recipe gives the prompt"),
                    kind=_str("the kind of run: still, edit, mesh, ... (a workflow kind)"),
                    seed=_opt(_int("the run's seed (default: a fresh one each call)")),
                    workflow=_opt(_str("catalog workflow id; default: the recipe's model, the project's models, then the profile's pick")),
                    adjust=_opt(_str("extra words after the recipe")),
                    prompt=_opt(_str("replace the recipe prompt (the style lock still applies)")),
                    negative=_opt(_str("replace the recipe avoid-list")),
                    size=_opt(_str("WxH for workflows that take a size, for example 1280x720")),
                    pick=_opt(_strs("references from the subject's pool to feed this run, by record path, file name or a tag entries carry; the pick leads the run's references")),
                    drop=_opt(_strs("references to leave out of this run, by record path, file name or a tag entries carry")),
                    exclude=_opt(_strs("stream names to leave out of the subject this run reads")),
                    panel=_opt(_str("the panel row this run is for, on a step that makes one picture per panel row (a story scene's panels step): the packet is that row's own composition"))),
              _h_prompt),
        _Tool("flags", "The project's progression flags from progression.yaml: plain marks and stage flags (stages in order). Definitions only — which flags a playthrough has set is the game's save state, not held here. Not for the conditions built on them, use conditions.",
              _args(**_paging({})),
              _h_flags),
        _Tool("conditions", "The project's named compound conditions from progression.yaml: check trees (all/any/not over flag, history, picked and game-key checks) that content names by key and the game evaluates at runtime. Not for the flags themselves, use flags.",
              _args(**_paging({})),
              _h_conditions),
        _Tool("refs", "One subject's reference pool against its planned tree: the families that plan for its type, each slot's state (filled, gap, proposed) and entries, the loose pool, the plates (the pool entries standing as plates, kind: plate, each with its form tags), and the sample source. The plan is computed from the reference families, never stored. Not for the subject's generated pictures, use get; not for changing the pool, use refs_add, refs_place, refs_remove, refs_seed or refs_tag.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id")),
              lambda s, a: ref_tree(s.backend.store, a["type"], a["id"])),
        _Tool("refs_drift", "Measure one subject's reference pool — and any candidate pictures named — against its locked references (the sample source and the identity family): every current pool member and candidate is read on palette (colour-word shares), style register (the stylegate measures against the locked or derived profile), face identity (facereg reads against the master's) and — where the subject declares accessory regions — accessories (each region's colour, material-class shares and presence), and the report names where a picture departs, with the measures and bands, the classes no read can score named unmeasured (accessories among them, for a subject that declares no regions), and — with out, a folder path (needs --write) — a drift heatmap written for each drifting picture and cited in its row. Read-only without out. Not for the pool's planned tree, use refs; not for changing the pool, use refs_add, refs_place or refs_remove.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    candidates=_opt(_strs("candidate pictures not in the pool, as paths on this machine, to measure against the locked references")),
                    out=_opt(_str("a folder to write each drifting picture's heatmap into (needs --write)"))),
              _h_refs_drift),
        _Tool("sheet_patterns", "Pattern consistency across subjects' pool sheets: every current pool picture is read, multi-view sheets are split into their panels, and a colour region's pattern (a line colour inside the region, measured line-thin and by the shortness of the region's runs) is compared across the views of a sheet set and, view by view, across a subject's sibling sheets. Returns the candidates — a pattern standing in exactly one view — each with its subject, sheet, file, view, region and the measures in every compared view, plus the pictures that could not be read and why. Candidates only: whether a flagged variation breaks the subject's canon or is a legitimate variant is a person's call, and the tool edits nothing. Optionally one subject's, as type/id. Read-only. Not for the project's own validation, use check; not for measuring a pool against its locked references, use refs_drift.",
              _args(subject=_opt(_str("only this subject, as type/id"))), _h_sheet_patterns),
        _Tool("art_needs", "Everything one subject still needs, art-wise: each step's state and the artifact kind it is missing (picture, clip, mesh, sound or plate), the prompt packet attached for every gap a generated picture can close — for a step that makes one picture per panel row, one packet per missing panel under packets, each the row's own composition; for a panel whose clip is missing, the packet is the panel's film segment (its compiled prompt and the frames its route is fed, the next panel's picture named as the authored last frame) — the needs no picture generation can satisfy named plainly as blockers — a step that needs a mesh, pictures waiting for a person's approval, fields that need words — and the reference pool's families and slots with their states (filled, gap, proposed, awaiting), each empty slot's fill words, and the filled slots whose picture predates a design change named stale, with the change's stamp, and the pool's plates: a cast subject (a type the cast families plan for) holding no plate reads a plate gap under refs.plates, needs_kind plate, with no packet — a plate is named as a need here, and the drive's generation answers it. Read-only. Not for the reference pool alone, use refs; not for one step's packet on its own, use prompt; not for the project's whole build list, use build.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id")),
              _h_art_needs),
        _Tool("video_sources", "The video source material ingested into this project: each video's id, name, length, extracted frame count, where it was published (url, post id, date) and whether its transcript and on-screen text have been read. Read-only. Not for one video's whole record, use video_source; not for bringing a video in, use video_ingest.",
              _args(**_paging({})),
              _h_video_sources),
        _Tool("video_source", "One ingested video's whole record: its provenance, the video's facts, the extraction settings, every extracted frame with its timestamp, the transcript's segments with their timestamps when transcription has run, and the on-screen text read from the frames when that has run. Read-only. Not for listing the project's videos, use video_sources; not for one frame's file, use video_frame.",
              _args("id", id=_str("the ingested video's id")),
              _h_video_source),
        _Tool("video_frame", "The extracted frame of an ingested video standing nearest a cited time: its timestamp, which extraction control took it, and its file path — cite it as video-id@MM:SS. Read-only. Not for the video's whole record, use video_source.",
              _args("id", "at", id=_str("the ingested video's id"),
                    at=_str("the cited time: seconds, or MM:SS, or H:MM:SS")),
              _h_video_frame),
        _Tool("video_ingest", "Bring one video file into the project as citable source material: the file is stored under sources/video with its provenance (the url, post id and date it was published as, when given), and its frames are extracted under the composed controls — a base interval (a frame at least that often) and a diff threshold (a frame whenever the picture changes by more than that share since the last taken frame). Needs --write. Not for listing or reading ingested videos, use video_sources or video_source; not for a markdown lore file, use upload_lore.",
              _args("file", file=_str("the video file's path on this machine"),
                    id=_opt(_str("the stored id (default: from the name or the file)")),
                    name=_opt(_str("the video's name (default: the file's name)")),
                    url=_opt(_str("where the video was published, recorded as provenance")),
                    post_id=_opt(_str("the post it was published as, recorded as provenance")),
                    date=_opt(_str("when it was published, recorded as provenance")),
                    interval=_opt(_num("a frame at least every N seconds; 0 switches the interval off")),
                    diff=_opt(_num("also a frame when the picture changes by this share (0 to 1) since the last taken frame")),
                    sample_step=_opt(_num("seconds between candidate frames the controls judge")),
                    by=_opt(_str("who is ingesting, written on the record"))),
              _h_video_ingest),
        _Tool("audio_sources", "The audio source material ingested into this project: each source's id, name, length, kind, the subject it is a take of when it is one, its integrated loudness, and whether its transcript has been read. A damaged record lists with its problem named. Read-only. Not for one source's whole record, use audio_source; not for bringing audio in, use audio_ingest.",
              _args(**_paging({})),
              _h_audio_sources),
        _Tool("audio_source", "One ingested audio source's whole record: its provenance, the audio's facts, the measures taken at ingest (integrated loudness, true peak, loudness range, the silence map and the speech spans, with the measuring commands named), and the later legs — transcript, speaker turns, voice embedding — each stated as not run yet until its step has run. Read-only. Not for listing the project's audio, use audio_sources; not for one cited stretch, use audio_span.",
              _args("id", id=_str("the ingested audio's id")),
              _h_audio_source),
        _Tool("audio_span", "The cited stretch of an ingested audio source: its times, its citation written back, the stored file's path, and the speech and silence spans the record's measures hold inside it — cite it as audio-id@MM:SS or audio-id@MM:SS-MM:SS. Read-only. Not for the source's whole record, use audio_source.",
              _args("id", "at", id=_str("the ingested audio's id"),
                    at=_str("the cited time or span start: seconds, or MM:SS, or H:MM:SS"),
                    end=_opt(_str("the span's end, in the same shapes; omit for a moment"))),
              _h_audio_span),
        _Tool("audio_ingest", "Bring one audio file into the project as citable source material: the file is stored under sources/audio with its provenance (the url, post id and date it was published as, when given) and measured as it lands — ffmpeg's integrated loudness, true peak, loudness range and silence map are published on the record. A video file's audio leg is stored instead of the file; an already-ingested video's soundtrack is promoted by naming its id as from_video. Needs --write. Not for listing or reading ingested audio, use audio_sources or audio_source.",
              _args(file=_opt(_str("the audio file's path on this machine (or a video file's — its audio leg is stored)")),
                    from_video=_opt(_str("the id of an already-ingested video whose soundtrack to promote, instead of a file")),
                    id=_opt(_str("the stored id (default: from the name or the file)")),
                    name=_opt(_str("the audio's name (default: the file's name)")),
                    url=_opt(_str("where the audio was published, recorded as provenance")),
                    post_id=_opt(_str("the post it was published as, recorded as provenance")),
                    date=_opt(_str("when it was published, recorded as provenance")),
                    subject=_opt(_str("the subject this audio is a take of, when it is one")),
                    kind=_opt(_str("what the audio is: take, reference, dialog-line, field or other (default other)")),
                    by=_opt(_str("who is ingesting, written on the record"))),
              _h_audio_ingest),
        _Tool("audio_transcribe", "Run the transcript step for one ingested audio source: its speech as timestamped segments, written on the audio's record, each segment citable as audio-id@MM:SS-MM:SS. The step uses the transcription provider the host file configures (its [whisper] command); with none configured, the record says so and no words are invented. Needs --write. Not for reading a transcript back, use audio_source; not for transcribing a video, use video_transcribe.",
              _args("id", id=_str("the ingested audio's id"),
                    language=_opt(_str("the spoken language, when the provider takes one"))),
              _h_audio_transcribe),
        _Tool("audio_embed", "Run the voice embedding step for one ingested audio source: a speaker embedding of its speech, written on the audio's record with the embedder that produced it named (model, library version, weights source). The step uses the embedding provider the host file configures (its [embedder] command); with none configured, the record says so and no vector is invented. Needs --write. Not for reading a record back, use audio_source; not for scoring a take against a voice profile, use audio_voicecheck.",
              _args("id", id=_str("the ingested audio's id"),
                    command=_opt(_str("the embedding command template for this run ({audio} and {out} are replaced); default: the host file's [embedder] command"))),
              _h_audio_embed),
        _Tool("audio_voicecheck", "The voice consistency read: build a profile-to-be from enrolment span citations of one voice (at least two, each cited as audio-id@MM:SS-MM:SS) and score the take's span against it, publishing both cosines — to the profile centroid, and to the profile's least-similar enrolment span — with the verdict band and the judge's identity. The profile is left proposed; a span with too little speech, and any cross-embedder comparison, read as UNMEASURED with the remedy named, never as a number. Uses the embedding provider the host file configures (its [embedder] command). Read-only: nothing is written. Not for embedding one source by itself, use audio_embed; not for reading a record back, use audio_source.",
              _args("take", "enrol", take=_str("the take's span citation (audio-id@MM:SS-MM:SS)"),
                    enrol=_strs("the enrolment span citations of one voice (audio-id@MM:SS-MM:SS each)")),
              _h_audio_voicecheck),
        _Tool("audio_diarize", "Run the diarization step for one ingested audio source: its speaker turns — spans with boundaries and a label per turn (SPEAKER_00, SPEAKER_01, …), never names — written on the audio's record with the diarizer that produced them named. The step uses the diarization provider the host file configures (its [diarizer] command); with light=true it runs the light diarizer instead — the record's own speech spans, embedded through the [embedder] command and clustered — and with no provider at all, the record says so and no turn is invented. Needs --write. Not for reading a record back, use audio_source; not for saying who a turn is, use audio_attribute.",
              _args("id", id=_str("the ingested audio's id"),
                    light=_opt(_bool("run the light diarizer (speech spans + embedding + clustering) instead of the configured diarization provider")),
                    command=_opt(_str("the command template for this run ({audio} and {out} are replaced) — the diarization command, or with light=true the embedding command; default: the host file's"))),
              _h_audio_diarize),
        _Tool("audio_attribute", "Attribute one ingested audio source's diarized turns against a closed cast of established subjects (each named as type/subject): every turn lands on the record as a claim — attributed with its basis in numbers and its confidence band, ambiguous with its candidates named, unattributed in those words when no cast member's confirmed voice profile reads as the turn's voice, or unmeasured when the turn holds too little speech. Only confirmed voice profiles ground claims; a proposed profile is named as excluded and grounds none, and nothing is ever attributed outside the named cast. Uses the embedding provider the host file configures (its [embedder] command). Needs --write. Not for reading the turns themselves, use audio_source; not for diarizing first, use audio_diarize.",
              _args("id", "cast", id=_str("the ingested audio's id"),
                    cast=_strs("the closed cast: the established subjects in the scene, each as type/subject"),
                    command=_opt(_str("the embedding command template for this run ({audio} and {out} are replaced); default: the host file's [embedder] command"))),
              _h_audio_attribute),
        _Tool("audio_assemble", "Assemble a dialog track from a line list: each line is a cited span of an ingested audio source (its record id or one span citation audio-id@MM:SS-MM:SS), in order, with the speaker named where known and the gap that should follow it. Every line is loudness-normalised to the stated target by a two-pass measure (one fixed gain per line), the gaps are laid in as true silence at the stated lengths, the boundaries are de-clicked, and the render lands at 48 kHz beside a dialog manifest — the plan and the assembly's own per-line measurements, citable with their provenance. The target is a parameter with a provisional default: the dialog loudness target is an open question (voice design Q2) and this tool rules on nothing. Needs --write. Not for reading a track's smoothness, use audio_dialogcheck; not for joining video clips, use the clip tools.",
              _args("lines", "out", lines={"type": "array", "items": {"type": "object"}, "description": "the line list: each line {audio (a record id or a span citation), span? {start, end}, subject?, text?, gap_after? (seconds of silence after the line), note? (a scripted annotation, e.g. a shout, that a join's level jump may carry as its reason)"},
                    out=_str("the rendered dialog track to write (a WAV path); its dialog manifest lands beside it"),
                    target_lufs=_opt(_num("the loudness target in LUFS (default: the provisional -16 — the house target is an open question, voice design Q2)"))),
              _h_audio_assemble),
        _Tool("audio_dialogcheck", "The dialog smoothness read: measure a rendered dialog track against its dialog manifest's claims — the rendered audio itself, never the plan re-read. Each line's loudness is published against the stated target and against the track's own line median; every join carries its level jump (250 ms windows either side), its click read (the largest sample-to-sample step at the boundary against the track's own 99th-percentile step), and its gap measured off the render's own sound edges against the claimed gap — a manifest that lies about its gaps is caught by the audio. The verdict is Verify-shaped with the judge's identity, and the read states on its face what it cannot judge: no measurable join artefacts and levels within the stated bands, not dramatic rightness. Read-only: nothing is written. Not for assembling a track, use audio_assemble; not for a video join, use the clip verify.",
              _args("track", track=_str("the rendered dialog track to read"),
                    manifest=_opt(_str("the dialog manifest to measure the render against (default: the manifest beside the track)")),
                    target_lufs=_opt(_num("the loudness target in LUFS to measure against, overriding the manifest's stated target"))),
              _h_audio_dialogcheck),
        _Tool("audio_batch", "Run the voice pipeline's legs over a set of ingested audio sources as one batch: transcribe, embed, diarize, attribute (only where a closed cast is named), and offer (an embedded source's speech spans offered to its named subject's voice block as loose, unconfirmed references — enrolment stays a person's act). The report gives one disposition per leg per source: done, standing (already on the record, not run again), unmeasured (the leg's own statement, e.g. no provider configured — never an invented result), skipped (with its reason), or failed (named in the words the leg refused with). Resume reads the records themselves, never a side ledger. Needs --write. Not for one source's single leg, use audio_transcribe, audio_embed, audio_diarize or audio_attribute; not for video records, use audio_backfill.",
              _args(ids=_opt(_strs("the audio sources to run over (default: every ingested audio source)")),
                    legs=_opt(_strs("the legs to run, in pipeline order: transcribe, embed, diarize, attribute, offer (default: all five)")),
                    cast=_opt(_strs("for the attribute leg, the closed cast: each member as type/subject; without a cast the leg reports skipped")),
                    light=_opt(_bool("diarize with the light diarizer (speech spans + embedding + clustering) instead of the configured diarization provider")),
                    language=_opt(_str("the spoken language, passed to the transcription provider when it takes one"))),
              _h_audio_batch),
        _Tool("audio_backfill", "The canon backfill (issue #1063): run the voice pipeline over the project's ingested video records — each video's soundtrack is promoted to an audio source of its own, linked to the video by the promotion's provenance; the video record's own transcript leg runs; and the voice legs (transcribe, embed, diarize, attribute where a cast is named, offer) run over the promoted source. The report is the disposition table: one disposition per leg per record — done, standing, unmeasured (the leg's own statement, never invented), skipped (with its reason), or failed (named) — so every record ends carrying content or a plain-words statement per leg, with no silent skips, and a re-run resumes from what the records say has landed. Needs --write. Not for audio sources directly, use audio_batch; not for one video's transcript alone, use video_transcribe.",
              _args(ids=_opt(_strs("the video records to backfill (default: every ingested video record)")),
                    legs=_opt(_strs("the voice legs to run over each promoted source, in pipeline order: transcribe, embed, diarize, attribute, offer (default: all five)")),
                    cast=_opt(_strs("for the attribute leg, the closed cast: each member as type/subject; without a cast the leg reports skipped")),
                    light=_opt(_bool("diarize with the light diarizer (speech spans + embedding + clustering) instead of the configured diarization provider")),
                    language=_opt(_str("the spoken language, passed to the transcription providers when they take one"))),
              _h_audio_backfill),
        _Tool("video_transcribe", "Run the transcript step for one ingested video: its speech as timestamped segments, written on the video's record. The step uses the transcription provider the host file configures (its [whisper] command); with none configured, the record says so and no words are invented. Needs --write. Not for reading a transcript back, use video_source; not for the words a video shows on screen, use video_screen_text.",
              _args("id", id=_str("the ingested video's id"),
                    language=_opt(_str("the spoken language, when the provider takes one")),
                    by=_opt(_str("who is running the step"))),
              _h_video_transcribe),
        _Tool("video_screen_text", "Run the on-screen text step for one ingested video: the words its extracted frames show, read through the imaging OCR and written on the video's record with each frame's timestamp. Needs Tesseract on this machine; without it the record says so and nothing is read. Needs --write. Not for reading the result back, use video_source; not for the speech, use video_transcribe.",
              _args("id", id=_str("the ingested video's id"),
                    by=_opt(_str("who is running the step"))),
              _h_video_screen_text),
        _Tool("refs_add", "Add a picture — or a video, a motion reference, which files with kind: video on its entry: the video itself is never fed to a run, but frames derived from it are — to a subject's reference pool: a path on this machine, copied into the subject's pool folder unless it already lives in the subject's folder; placed in a family slot when family and slot say so, else loose. With plate set, the picture files as the subject's plate (kind: plate): its full-figure picture on a flat, keyable ground, the material a scene's layers composite from — a plate fills no slot and supersedes nothing, and its form rides its tags. Filing with the mark runs the plate keying pass over the picture: the filed file is re-stood keyed clean when the pass changes it, and the pass's account is recorded on the entry as its keying; replace over a plate entry runs the pass the same way. A different file with the same file name is filed beside the one already there, unless replace is set, which writes the new bytes over that file. Needs --write. Not for moving a file already in the pool, use refs_place; not for marking a picture already in the pool as a plate, use refs_plate.",
              _args("type", "id", "file", type=_str("the subject type"), id=_str("the subject id"),
                    file=_str("the picture's path on this machine"),
                    family=_opt(_str("the reference family, for example identity (with slot)")),
                    slot=_opt(_str("the slot in the family, for example front")),
                    source=_opt(_str("where the picture came from: provided, generated, kept or external (default provided)")),
                    replace=_opt(_bool("write the new bytes over the pool file of the same name; otherwise a different picture with that name is filed beside it")),
                    tags=_opt(_strs("the entry's tags: free-form words a classification of the pool is recorded in (by form, by treatment, by any dimension a run's pick can select by); change a standing entry's with refs_tag")),
                    plate=_opt(_bool("file the picture as the subject's plate (kind: plate); its form rides its tags")),
                    by=_opt(_str("who wrote it"))),
              _h_refs_add),
        _Tool("refs_plate", "Mark one standing pool entry as the subject's plate — or take the mark off with plate: false. The mark is the entry's kind (kind: plate): the subject's full-figure picture on a flat, keyable ground, the material a scene's layers composite from; its form rides its tags (change them with refs_tag). A plate fills no slot and supersedes nothing, wherever it sits. Marking runs the plate keying pass over the entry's picture and records its account on the entry as its keying — the file itself is re-stood keyed clean when the pass changes it; unmarking takes the keying account off with the mark. A motion reference (kind: video) refuses the mark. The picture is named by its record path or its file name. Needs --write. Not for filing a new picture as a plate, use refs_add with plate set.",
              _args("type", "id", "name", type=_str("the subject type"), id=_str("the subject id"),
                    name=_str("the ref's path in the record, or its file name"),
                    plate=_opt(_bool("false takes the plate mark off; default true")),
                    by=_opt(_str("who wrote it"))),
              _h_refs_plate),
        _Tool("refs_tag", "Record a sort on one standing pool entry: its tags — the per-entry dimension a classification of the pool is written in, by form, by treatment, by any dimension a run's pick can then select by (a pick naming a tag is fed every current entry carrying it). Give exactly one of add (words the entry does not carry yet; naming one it carries changes nothing), remove (words it carries; naming one it does not changes nothing) or set (the whole list at once). The picture is named by its record path or its file name. The words are the project's own vocabulary — their shape is checked, their meaning never is. Needs --write. Not for filing a picture, use refs_add; not for the subject's prompt tags, use tag_pool.",
              _args("type", "id", "name", type=_str("the subject type"), id=_str("the subject id"),
                    name=_str("the ref's path in the record, or its file name"),
                    add=_opt(_strs("tags to add to the entry")),
                    remove=_opt(_strs("tags to take off the entry")),
                    set=_opt(_strs("the entry's whole tag list, replacing what stands")),
                    by=_opt(_str("who wrote it"))),
              _h_refs_tag),
        _Tool("refs_place", "Move one pool picture into a family slot, or back into the loose pool (no family). The picture is named by its record path or its file name. Needs --write. Not for adding a new picture, use refs_add.",
              _args("type", "id", "name", type=_str("the subject type"), id=_str("the subject id"),
                    name=_str("the ref's path in the record, or its file name"),
                    family=_opt(_str("the reference family, for example expressions (with slot; omit both to loosen)")),
                    slot=_opt(_str("the slot in the family, for example happy")),
                    by=_opt(_str("who wrote it"))),
              _h_refs_place),
        _Tool("refs_remove", "Take one picture out of a subject's pool; a copy the pool folder holds goes with it, a picture elsewhere in the subject's folder stays. Removing the sample source clears the sample. Needs --write.",
              _args("type", "id", "name", type=_str("the subject type"), id=_str("the subject id"),
                    name=_str("the ref's path in the record, or its file name"),
                    by=_opt(_str("who wrote it"))),
              _h_refs_remove),
        _Tool("refs_seed", "Name one pool picture as the subject's sample source — the picture generated fills are made from; a loose sample is also filed under identity, in the slot it depicts (front by default). Needs --write.",
              _args("type", "id", "name", type=_str("the subject type"), id=_str("the subject id"),
                    name=_str("the ref's path in the record, or its file name"),
                    slot=_opt(_str("the identity slot the sample depicts (default front)")),
                    by=_opt(_str("who wrote it"))),
              _h_refs_seed),
        _Tool("refs_signature_add", "Declare one signature expression of a subject's own: a free-form name beyond the expressions family's core vocabulary (which stays closed and checked), under which the subject's portraits can then be filed with refs_add or refs_place at family expressions, slot <name>. The name's shape is checked; its meaning never is. A name the family already has, or one the subject already declared, refuses in plain words. Needs --write. Not for a whole family, use refs_family_set; not for filing a picture, use refs_add.",
              _args("type", "id", "name", type=_str("the subject type"), id=_str("the subject id"),
                    name=_str("the signature's name, a word like work-mode or kek-laugh"),
                    label=_opt(_str("the signature's label, as the tree shows it (default: the name)")),
                    words=_opt(_str("the fill words a generated fill for the signature is made from")),
                    by=_opt(_str("who wrote it"))),
              _h_refs_signature_add),
        _Tool("refs_signature_remove", "Take one of a subject's signature-expression declarations away: pictures filed under it stay in the pool and read with the loose pool, since the plan no longer knows their place. Needs --write. Not for taking a picture out, use refs_remove.",
              _args("type", "id", "name", type=_str("the subject type"), id=_str("the subject id"),
                    name=_str("the signature's name"),
                    by=_opt(_str("who wrote it"))),
              _h_refs_signature_remove),
        _Tool("refs_families", "The reference families in force for the project: the shipped set and the families the project itself declares, each with its origin (shipped, game, or game-replaces), the types it plans for, and its slots. Read-only. Not for one subject's pool against the plan, use refs; not for changing a family, use refs_family_set or refs_family_remove.",
              _args(**_paging({})),
              _h_refs_families),
        _Tool("refs_family_set", "Declare one reference family in the project's own ref-families.yaml: the family object carries an id, a label, the types it plans for (a list of the project's types, or \"all\"), and its slots (each an id, a label, optional core mark and fill words). A new id adds a family; an id the project already declares is replaced whole; a shipped family's id replaces the shipped one whole for this project. The shipped catalog is never written. Needs --write. Not for a subject's pool, use refs_add or refs_place.",
              _args("family", family=_obj("the family declaration: {\"id\": ..., \"label\": ..., \"types\": [...] or \"all\", \"slots\": [{\"id\": ..., \"label\": ..., \"core\": true, \"words\": ...}]}")),
              _h_refs_family_set),
        _Tool("refs_family_remove", "Take one family out of the project's own ref-families.yaml: when the project was replacing a shipped family, the shipped one stands again; when the family was the project's own, it is gone. A shipped family the project does not replace cannot be removed — it can only be replaced with refs_family_set. Needs --write.",
              _args("family", family=_str("the family's id")),
              _h_refs_family_remove),
        _Tool("refs_lift_facet", "Lift one subject's hand-written references note — the primary and pool wording in its refs facet, from before the pool existed — into real pool entries: the primary picture becomes the identity front and the sample source, and every picture the pool wording names (a file, or every picture in a named folder) joins the loose pool. Pictures already in the pool are reported, never duplicated; paths naming nothing on disk are reported as skipped. The facet itself is left as written. Needs --write. Not for adding one known picture, use refs_add.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    by=_opt(_str("who wrote it"))),
              _h_refs_lift_facet),
        _Tool("refs_ingest", "File a harvested cell catalog into the subjects' reference pools in bulk: the catalog is a CSV whose rows name a subject of the given type, a cell picture file, and the cell's provenance; every cell is filed loose in its subject's pool through the same path as refs_add, marked external with its provenance on the entry, and reported as landed, already there (the same picture, never filed twice), or refused with the reason in plain words (no such subject, no picture at the path, a row naming no subject or no cell). One refused cell never stops the batch. Needs --write. Not for adding one known picture, use refs_add.",
              _args("type", "catalog", type=_str("the type the catalog's subjects belong to, for example character"),
                    catalog=_str("the cell catalog CSV's path on this machine"),
                    by=_opt(_str("who wrote it"))),
              _h_refs_ingest),
        _Tool("refs_rules", "A subject's Situations (selection rules): its own and its type's, each read in words with the pictures it would feed from the subject's pool right now. Not for the pool itself, use refs; not for changing the rules, use refs_rule_add or refs_rule_remove.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    **_paging({})),
              _h_refs_rules),
        _Tool("refs_rule_add", "Add one Situation to a subject: when names the run it is for (step, kind and/or workflow — at least one), use names the families or slots of its pool to feed, in order. Every name is checked against the type's steps, the kinds of run and the pool's families, and a refusal says in words what does not exist. Needs --write.",
              _args("type", "id", "when", "use", type=_str("the subject type"), id=_str("the subject id"),
                    when=_obj("the run the rule is for: {\"step\": ..., \"kind\": ..., \"workflow\": ...} — at least one"),
                    use=_strs("the families or family/slot names to feed, in order"),
                    by=_opt(_str("who wrote it"))),
              _h_refs_rule_add),
        _Tool("refs_rule_remove", "Take one Situation off a subject, by its number as refs_rules shows it (the first is 1). Needs --write.",
              _args("type", "id", "number", type=_str("the subject type"), id=_str("the subject id"),
                    number=_int("the rule's number, as refs_rules shows it (the first is 1)"),
                    by=_opt(_str("who wrote it"))),
              _h_refs_rule_remove),
        _Tool("refs_associations", "The ref associations: the refs: declarations workflows and bricks carry — the pictures they declare they work from, which runs through them are fed automatically. With no selector, every workflow and brick declaration in the project, each read in words; with workflow or brick (and step), that one; with type and id, also what each would feed from that subject's pool right now. Read-only: a declaration is edited in the workflow's catalog entry or the brick file itself. Not for the pool, use refs; not for Situations, use refs_rules.",
              _args(type=_opt(_str("the subject type (with id, to also answer what would be fed)")),
                    id=_opt(_str("the subject id")),
                    workflow=_opt(_str("one workflow's declaration, by id")),
                    brick=_opt(_str("one brick's declaration, by name (paperdoll or paperdoll@1)")),
                    step=_opt(_str("with brick: one named step's declaration instead of the whole brick's")),
                    **_paging({})),
              _h_refs_associations),
        _Tool("refs_fills", "A subject's generated fills: the ones waiting for the user's word, the ones approved into the pool, and the attempts that were turned back (rejected with their reason, failed or unjudged by the checks), each with the picture it made. Not for the pool itself, use refs; not for making fills, use refs_fill.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    **_paging({})),
              _h_refs_fills),
        _Tool("refs_fill", "Grow a subject's planned ref tree from its sample source: every gap worth filling is generated (identity through the views machinery from the sample, other families as variants from the identity front), judged by the shipped ref-fill checks with the tune repair chance, and lands as a PROPOSED fill for the user to approve. Identity gaps are always worth filling; other families only when a Situation names them, unless only names the families or slots to fill. Only families the project's config sets to auto-accept land straight in the pool, and identity never auto-accepts. Runs real generation against ComfyUI and can take a while. Needs --write. Not for approving a waiting fill, use refs_fill_approve; not for adding your own picture, use refs_add.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    only=_opt(_strs("the families or family/slot names to fill (default: every gap worth filling; naming a slot is also the way back into one whose fill was rejected)")),
                    turns=_opt(_int("tune repair turns per fill (default: the tune loop's own)")),
                    by=_opt(_str("who wrote it"))),
              _h_refs_fill),
        _Tool("refs_fill_approve", "Approve one waiting generated fill into the subject's pool, at the family slot it was made for. The fill is named by its record path, its file name, or family/slot. Needs --write. Not for placing a picture you added yourself, use refs_place.",
              _args("type", "id", "name", type=_str("the subject type"), id=_str("the subject id"),
                    name=_str("the fill's path in the record, its file name, or family/slot"),
                    by=_opt(_str("who wrote it"))),
              _h_refs_fill_approve),
        _Tool("refs_fill_reject", "Reject one waiting generated fill, with the reason in the user's words: the reason is kept on the slot, the picture stays in the subject's refs folder as the attempt record and never joins the pool, and the slot is filled again only when a later fill run names it. Needs --write.",
              _args("type", "id", "name", "reason", type=_str("the subject type"), id=_str("the subject id"),
                    name=_str("the fill's path in the record, its file name, or family/slot"),
                    reason=_str("why the fill is wrong, in the user's words"),
                    by=_opt(_str("who wrote it"))),
              _h_refs_fill_reject),
        _Tool("voice", "A subject's voice block: its voice references with their citations and seats — current, superseded (history, never fed), and the current ones predating a design change — its voice Situations, its voice design changes, and its voice profile (proposed or confirmed, with its history) without the centroid vector. Read-only. Not for the reference pool, use refs; not for an audio record itself, use audio_source; not for changing the voice, use voice_add, voice_profile, voice_confirm or voice_recast.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id")),
              lambda s, a: voice_view(s.backend.store, a["type"], a["id"])),
        _Tool("voice_add", "Seat one voice reference on a subject: a span of ingested audio cited as audio-id@MM:SS-MM:SS, placed in a family slot (enrolment, performance or reference) or loose with neither. The citation is judged against the audio's record — the record must be in the store and the span inside it. Seating into an occupied slot supersedes its current entry (kept as history, never fed); superseding an enrolment reference is a voice design change — the other current references are stamped as predating it and a confirmed profile drops back to proposed. Seating a reference already in the block moves it to the named seat; a superseded reference seated again is current again. Needs --write. Not for adding a picture, use refs_add; not for ingesting audio, use audio_ingest.",
              _args("type", "id", "citation", type=_str("the subject type"), id=_str("the subject id"),
                    citation=_str("the span cited, as audio-id@MM:SS-MM:SS"),
                    family=_opt(_str("the voice family, for example enrolment (with slot)")),
                    slot=_opt(_str("the slot in the family, for example anchor")),
                    source=_opt(_str("where the reference came from: provided, generated, kept or external (default provided)")),
                    provenance=_opt(_str("where this reference came from, in words, recorded on the entry")),
                    by=_opt(_str("who wrote it"))),
              _h_voice_add),
        _Tool("voice_profile", "Build a subject's voice profile from its current enrolment references and store it proposed: every enrolment span is embedded through the embedding provider the host file configures (its [embedder] command), and the profile is the centroid and scatter over them with the embedder named. Fewer than two enrolment spans, a span with too little speech, and spans embedded by different embedders are each refused by name. A profile already standing is superseded into the block's history with its stamp. The profile stands proposed until a person confirms it with voice_confirm. Needs --write. Not for scoring a take against a profile, use audio_voicecheck; not for confirming, use voice_confirm.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    by=_opt(_str("who wrote it"))),
              _h_voice_profile),
        _Tool("voice_confirm", "Confirm a subject's proposed voice profile: a person's word that it is the voice's enrolment anchor, the profile attribution claims may ground on. Only a proposed profile can be confirmed, and only under a name (the caller's, or the host file's [me] name) — an anonymous confirmation is refused. Needs --write. Not for building the profile, use voice_profile.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    by=_opt(_str("who is confirming"))),
              _h_voice_confirm),
        _Tool("voice_recast", "Record a voice design change on a subject by hand — a recast, a new synthetic voice, a new direction — with no reference moving: the change is recorded on the block, its current references are stamped as predating it, and a confirmed profile drops back to proposed, to be re-enrolled against the new voice. A subject with no voice references and no profile has no voice to recast. Needs --write. Not for seating a reference, use voice_add.",
              _args("type", "id", "detail", type=_str("the subject type"), id=_str("the subject id"),
                    detail=_str("what moved, in the user's words — for example 'recast: a new voice actor'"),
                    by=_opt(_str("who wrote it"))),
              _h_voice_recast),
        _Tool("voice_rules", "A subject's voice Situations (selection rules): each read in words with the voice references it would feed from the subject's block right now. Not for the block itself, use voice; not for changing the rules, use voice_rule_add or voice_rule_remove.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    **_paging({})),
              _h_voice_rules),
        _Tool("voice_rule_add", "Add one voice Situation to a subject: when names the run it is for (step, kind and/or workflow — at least one), use names the voice families or slots to feed, in order (enrolment, or enrolment/anchor). Every name is checked, and a refusal says in words what does not exist. Needs --write.",
              _args("type", "id", "when", "use", type=_str("the subject type"), id=_str("the subject id"),
                    when=_obj("the run the rule is for: {\"step\": ..., \"kind\": ..., \"workflow\": ...} — at least one"),
                    use=_strs("the voice families or family/slot names to feed, in order"),
                    by=_opt(_str("who wrote it"))),
              _h_voice_rule_add),
        _Tool("voice_rule_remove", "Take one voice Situation off a subject, by its number as voice_rules shows it (the first is 1). Needs --write.",
              _args("type", "id", "number", type=_str("the subject type"), id=_str("the subject id"),
                    number=_int("the rule's number, as voice_rules shows it (the first is 1)"),
                    by=_opt(_str("who wrote it"))),
              _h_voice_rule_remove),
        _Tool("body_route", "A subject's body route on a step that offers the option (the npc body step): the route its record names — mesh, finishing on an approved 3D model, or sprite, finishing on its approved body pictures with a measures read taken from them — and the read itself when one is stored: each listed measure's value with the picture and view it was taken from, or its UNMEASURED reason, and whether the read still stands current on what the record holds now. Read-only. Not for the step's state as a whole, use art_needs; not for taking the read, use body_read.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    step=_opt(_str("the step whose route to show (default body)"))),
              lambda s, a: sprite_read_view(s.backend.store, a["type"], a["id"],
                                            a.get("step") or "body")),
        _Tool("body_read", "Take a sprite-route subject's measures read and store it on the record: the subject's approved body pictures are measured where they stand, and each measure the step lists is recorded with the value the silhouette reader took from a named picture and view — or as UNMEASURED with the reason no value could be taken. The body step then finishes on the read while the pictures and the measure list stand; approving a different picture or changing the list makes the step ask for a fresh read. Refused, in plain words, when the step offers no route, the subject is on the mesh route, no measures are listed, or the step holds no approved picture. Needs --write. Not for the mesh route, which finishes on an approved model as always; not for showing the route, use body_route.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    step=_opt(_str("the step to take the read on (default body)")),
                    by=_opt(_str("who wrote it"))),
              _h_body_read),
        _Tool("export_data", "Regenerate the project's data export (subjects, facets, links, pair records and the decision-name index) in the export folder. Needs --write.",
              _args(), _h_export_data),
        _Tool("export_dataset", "Build a LoRA training dataset from the project's approved pictures only: matte squares at native buckets, a caption per picture from its subject's record, and a manifest of what went in and what was left out and why. Needs --write.",
              _args(name=_opt(_str("the dataset's name (default: its trigger word)")),
                    out=_opt(_str("the dataset folder (default: depthdriver/datasets/<name> in the project)")),
                    resolution=_opt(_int("the largest square size: 512, 768 or 1024 (default 1024)")),
                    trigger=_opt(_str("the trigger word that begins every caption (default: <project>_style)")),
                    no_trigger=_opt(_bool("no trigger word in the captions")),
                    kohya=_opt(_bool("also write the kohya sd-scripts dataset config (dataset_config.toml) into the dataset folder")),
                    repeats=_opt(_int("the kohya subset's repeats (default: enough for about 300 training instances); only with kohya"))),
              _h_export_dataset),
        _Tool("export_send", "Send subjects to the project's delivery targets (the [export] targets list): the Godot subject export and the export index, the plain-files delivery folders — the send the studio's step performs, driven from outside. The report names, per subject, the document path when the Godot target wrote, the targets that wrote, and any target that failed, in plain words. Needs --write. Not for the whole project's data export, use export_data.",
              _args("subjects", subjects=_strs("the subject ids to send"),
                    areas=_opt(_strs("send only these areas (default: every area each subject has)")),
                    bypass=_opt(_bool("send even when a subject carries a hard redo flag"))),
              _h_export_send),
        _Tool("train_lora", "Prepare a LoRA training run and submit it as one laptop-queue job: from a subject (type and id — its ref-pool dataset is refreshed through export_dataset's kohya path) or from a dataset folder standing as it is. The run folder beside the dataset holds the dataset config, the full training argument set, the generated job script and the run record (trainer and its pinned commit, architecture, base model, dim/alpha, learning rate, epochs, seed, trigger); the job runs the Kohya-family trainer for the architecture (sd-scripts for sdxl/flux1, musubi-tuner for flux2-klein) on the gpu-host and lands the .safetensors and train.log in the run folder. Model and trainer paths come from the arguments or the host file's [train] section. submit=false prepares everything and submits nothing. The training itself is GPU work; this prepares and queues it. Needs --write.",
              _args("arch", type=_opt(_str("the subject type (with id, for a subject run)")),
                    id=_opt(_str("the subject id (with type, for a subject run)")),
                    dataset=_opt(_str("a dataset folder to train as it stands; omit for a subject run")),
                    arch=_str("the base model's architecture: sdxl, flux1 or flux2-klein"),
                    model_version=_opt(_str("the FLUX.2 model version (default klein-base-4b)")),
                    base_model=_opt(_str("the base model path (sdxl/flux1)")),
                    dit=_opt(_str("the FLUX.2 DiT path")), vae=_opt(_str("the FLUX.2 autoencoder path")),
                    text_encoder=_opt(_str("the FLUX.2 text encoder path")),
                    clip_l=_opt(_str("the FLUX.1 CLIP-L path")), t5xxl=_opt(_str("the FLUX.1 T5-XXL path")),
                    ae=_opt(_str("the FLUX.1 autoencoder path")),
                    trainer=_opt(_str("the trainer checkout path (sd-scripts or musubi-tuner, by architecture)")),
                    trainer_commit=_opt(_str("the commit the trainer checkout must stand at")),
                    network_dim=_opt(_int("the LoRA network dim")), network_alpha=_opt(_num("the LoRA network alpha")),
                    learning_rate=_opt(_num("the learning rate")), epochs=_opt(_int("the training epochs")),
                    seed=_opt(_int("the training seed")), repeats=_opt(_int("the kohya subset's repeats for a subject's refresh")),
                    submit=_opt(_bool("submit the prepared job to the laptop queue (default true); false prepares only"))),
              _h_train_lora),
        _Tool("register_lora", "Register a training run's trained LoRA onto its subject (issue #1013, piece C): install the run folder's .safetensors into ComfyUI's models/loras under its recorded name and write the registration onto the subject record — the installed file name, the strength composition applies it at (default 1.0), the trigger it trained with, and its provenance as content-relative citations (the dataset manifest, the run folder). Composition then heads the subject's runs' LoRA list with the subject's own LoRA. The run folder is one dd data train-lora prepared and its job completed; a run that has produced no .safetensors yet refuses. Needs --write.",
              _args("type", "id", "run", type=_str("the subject type"), id=_str("the subject id"),
                    run=_str("the training run folder whose output is registered"),
                    strength=_opt(_num("the strength composition applies the LoRA at (default 1.0)"))),
              _h_register_lora),
        _Tool("export_subject", "Export ONE subject as a portable bundle folder, for import into another project with import_subject: its record and every file it holds travel together, and the provenance (source project, game, subject, export stamp) rides in the bundle's envelope. The report names any pool file named but not on disk. Needs --write. Not for the whole project's data export, use export_data.",
              _args("type", "id", type=_str("the subject type"), id=_str("the subject id"),
                    out=_opt(_str("the bundle folder (default: <subject>.subject in the export folder)"))),
              _h_export_subject),
        _Tool("import_subject", "Import a subject bundle (from export_subject) into this project: it lands with its files; a link or pair record whose other end this project holds connects, one whose other end is absent is named in the report and flagged on the record, never invented; an id that already stands, or a file standing with different bytes, refuses the import and nothing is written. Needs --write. Not for creating a subject from scratch, use create.",
              _args("bundle", bundle=_str("the bundle folder export_subject wrote")),
              _h_import_subject),
    ]


def _h_get(server: "Server", args: dict) -> dict:
    exclude = args.get("exclude")
    if exclude is None:
        return get(server.backend.store, args["type"], args["id"])
    doc = get(server.backend.store, args["type"], args["id"], exclude=exclude)
    return {"subject": doc, "excluded": getattr(doc, "excluded", []),
            "absent": getattr(doc, "absent", [])}


def _get_one(server: "Server", item: dict, exclude=None) -> dict:
    try:
        doc = get(server.backend.store, item["type"], item["id"], exclude=exclude)
        out = {"type": item["type"], "id": item["id"], "subject": doc}
        if exclude is not None:
            out["excluded"] = getattr(doc, "excluded", [])
            out["absent"] = getattr(doc, "absent", [])
        return out
    except ValueError as exc:
        return {"type": item["type"], "id": item["id"], "error": str(exc)}


def _h_find(server: "Server", args: dict) -> dict:
    rows = find(server.backend.store, args.get("type"), args.get("tag"), args.get("name"))
    page, total, limit, offset = _page(rows, args)
    return {"subjects": page, "total": total, "limit": limit, "offset": offset}


def _h_flags(server: "Server", args: dict) -> dict:
    rows = load_progression(server.backend.store.game)["flags"]
    page, total, limit, offset = _page(rows, args)
    return {"flags": page, "total": total, "limit": limit, "offset": offset}


def _h_conditions(server: "Server", args: dict) -> dict:
    rows = load_progression(server.backend.store.game)["conditions"]
    page, total, limit, offset = _page(rows, args)
    return {"conditions": page, "total": total, "limit": limit, "offset": offset}


def _h_links(server: "Server", args: dict) -> dict:
    phase = args.get("phase")
    if isinstance(phase, str) and phase.isdigit():
        phase = int(phase)
    rows = find_links(server.backend.store, rel=args.get("rel"), prop=args.get("prop"),
                      value=args.get("value"), from_ref=args.get("from"),
                      to_ref=args.get("to"), from_type=args.get("from_type"),
                      to_type=args.get("to_type"), about_ref=args.get("about"),
                      phase=phase, endpoint_kind=args.get("endpoint_kind"),
                      participation=args.get("participation"))
    page, total, limit, offset = _page(rows, args)
    return {"links": page, "total": total, "limit": limit, "offset": offset}


def _h_refs_drift(server: "Server", args: dict) -> dict:
    """refs_drift only measures — except `out`, which writes a heatmap
    file for every drifting picture (issue #1843): that half is a
    write, so it goes through the write gate like every other write,
    and a read-only server creates nothing. Without `out` the call
    only looks, and runs read-only."""
    if args.get("out"):
        server._need_write()
    return ref_drift(server.backend.store, args["type"], args["id"],
                     candidates=args.get("candidates") or (),
                     out_dir=args.get("out"))


def _h_pair(server: "Server", args: dict) -> dict:
    server._need_write()
    record = {"with": args["target"], "claim": args["claim"]}
    for field in ("about_rel", "scope", "note", "source"):
        if args.get(field) is not None:
            record[field] = args[field]
    return _op(lambda: server.api.data_pair_add(args["type"], args["id"], record,
                                                by=args.get("by") or server.by))


def _h_pair_remove(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_pair_remove(args["type"], args["id"], args["target"],
                                                   claim=args.get("claim"),
                                                   about_rel=args.get("about_rel"),
                                                   by=args.get("by") or server.by))


def _h_remove_subject(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_remove_subject(args["type"], args["id"],
                                                      by=args.get("by") or server.by))


def _h_pairs(server: "Server", args: dict) -> dict:
    rows = find_pair_records(server.backend.store, claim=args.get("claim"),
                             about_rel=args.get("about_rel"), from_ref=args.get("from"),
                             with_ref=args.get("with"), pair=args.get("pair"))
    page, total, limit, offset = _page(rows, args)
    return {"pairs": page, "total": total, "limit": limit, "offset": offset}


def _h_create(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_create(args["type"], args["name"],
                                              subject_id=args.get("id"),
                                              template=args.get("template"),
                                              by=args.get("by") or server.by))


def _op(call):
    """A Studio data operation (DD #2873): its refusal in the tool
    error's form — the operation's own words, carried as the value
    error every handler's refusal already travels as."""
    try:
        return call()
    except ApiError as exc:
        raise ValueError(exc.message) from None


def _signer(server: "Server", args: dict) -> str | None:
    """The name a save through this call signs with: the call's `by`, else
    the server's, else the host [me] name — the data layer's `_sign` rule,
    resolved here so the answer's flagged list can mark the flags this
    call raised as the caller's own (issue #1919)."""
    return (args.get("by") or server.by or "").strip() or who()


def _flagged_rows(store, subject_ids, by: str | None) -> list[dict]:
    """The flagged list for one or several edited subjects: every subject
    linked to any of them that holds a "Might need a look" flag from it,
    its flags gathered under its one row — the list the CLI and the
    Studio answer with, from the data layer's one derivation."""
    rows: dict[str, dict] = {}
    for sid in subject_ids:
        for row in linked_flags(store, sid, by=by):
            held = rows.setdefault(row["id"], {**row, "soft": []})
            held["soft"].extend(row["soft"])
    return [rows[sid] for sid in sorted(rows)]


def _h_set(server: "Server", args: dict) -> dict:
    server._need_write()
    return server.api.data_set(args["type"], args["id"],
                               {"path": args["path"], "value": args["value"],
                                "by": args.get("by") or server.by})


def _h_set_fields(server: "Server", args: dict) -> dict:
    server._need_write()
    store = server.backend.store
    report = _op(lambda: server.api.data_set_fields(args["type"], args["id"], args["items"],
                                                    by=args.get("by") or server.by))
    if report["refused"] is None:
        report["flagged"] = _flagged_rows(store, [args["id"]], _signer(server, args))
    return report


def _h_set_many(server: "Server", args: dict) -> dict:
    server._need_write()
    store = server.backend.store
    report = _op(lambda: server.api.data_set_many(args.get("type"), args.get("tag"),
                                                  args.get("name"), args["path"], args["value"],
                                                  by=args.get("by") or server.by))
    report["flagged"] = _flagged_rows(store, [row["id"] for row in report["applied"]],
                                       _signer(server, args))
    return report


def _h_link(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_add_link(args["type"], args["id"], args["rel"],
                                                args["target"],
                                                props=args.get("props") or {},
                                                by=args.get("by") or server.by,
                                                about=args.get("about"), phase=args.get("phase"),
                                                from_kind=args.get("from_kind"),
                                                to_kind=args.get("to_kind"),
                                                participation=args.get("participation")))


def _h_update_link(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_update_link(args["type"], args["id"], args["rel"],
                                                   args["target"],
                                                   props=args.get("props") or {},
                                                   by=args.get("by") or server.by,
                                                   about=args.get("about"),
                                                   phase=args.get("phase")))


def _h_upload_lore(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_upload_lore(args["filename"], args["text"],
                                                   name=args.get("name"),
                                                   by=args.get("by") or server.by))


def _h_sheet_compose(server: "Server", args: dict) -> dict:
    server._need_write()
    views = {view: args[view] for view in ("front", "side", "back", "other")
             if args.get(view)}
    spec = {"views": views, "details": args.get("details") or [],
            "lines": args.get("lines") or [], "height": args.get("height")}
    return _op(lambda: server.api.data_sheet_compose(args["type"], args["id"], spec,
                                                     by=args.get("by") or server.by))


def _h_typeset(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.style import typeset as typeset_mod
    store = server.backend.store
    doc = store.load(args["id"])
    try:
        return typeset_mod.typeset_panel(store.game, store, doc,
                                         args.get("step") or "panels",
                                         args["panel"], out=args.get("out"))
    except typeset_mod.TypesetError as exc:
        raise ValueError(str(exc)) from None


def _h_effects(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.style import effects as effects_mod
    store = server.backend.store
    doc = store.load(args["id"])
    try:
        return effects_mod.effects_panel(store.game, store, doc,
                                         args.get("step") or "panels",
                                         args["panel"], out=args.get("out"))
    except effects_mod.EffectsError as exc:
        raise ValueError(str(exc)) from None


def _h_sheet_lock(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_sheet_lock(args["type"], args["id"],
                                                  by=args.get("by") or server.by,
                                                  version=args.get("version")))


def _h_sheet_unlock(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_sheet_unlock(args["type"], args["id"],
                                                    version=args.get("version")))


def _h_sheet_verify(server: "Server", args: dict) -> dict:
    problems = _op(lambda: server.api.data_sheet_verify(args["type"], args["id"]))
    return {"ok": not problems, "problems": problems}


def _h_refs_add(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_add(args["type"], args["id"], args["file"],
                                                family=args.get("family"), slot=args.get("slot"),
                                                source_kind=args.get("source") or "provided",
                                                by=args.get("by") or server.by,
                                                replace=bool(args.get("replace")),
                                                tags=args.get("tags"),
                                                plate=bool(args.get("plate"))))


def _h_refs_plate(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_plate(args["type"], args["id"], args["name"],
                                                  plate=args.get("plate") is not False,
                                                  by=args.get("by") or server.by))


def _h_refs_tag(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_tag(args["type"], args["id"], args["name"],
                                                add=args.get("add"), remove=args.get("remove"),
                                                set=args.get("set"),
                                                by=args.get("by") or server.by))


def _h_refs_place(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_place(args["type"], args["id"], args["name"],
                                                  family=args.get("family"), slot=args.get("slot"),
                                                  by=args.get("by") or server.by))


def _h_refs_remove(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_remove(args["type"], args["id"], args["name"],
                                                   by=args.get("by") or server.by))


def _h_refs_seed(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_seed(args["type"], args["id"], args["name"],
                                                 slot=args.get("slot") or "front",
                                                 by=args.get("by") or server.by))


def _h_refs_signature_add(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_signature_add(args["type"], args["id"], args["name"],
                                                          label=args.get("label"),
                                                          words=args.get("words"),
                                                          by=args.get("by") or server.by))


def _h_refs_signature_remove(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_signature_remove(args["type"], args["id"],
                                                             args["name"],
                                                             by=args.get("by") or server.by))


def _h_refs_family_set(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_family_set(args["family"]))


def _h_refs_family_remove(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_family_remove(args["family"]))


def _h_refs_lift_facet(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_lift_facet(args["type"], args["id"],
                                                       by=args.get("by") or server.by))


def _h_refs_ingest(server: "Server", args: dict) -> dict:
    server._need_write()
    from pathlib import Path

    catalog = Path(args["catalog"])
    rows = read_cell_catalog(catalog)
    return _op(lambda: server.api.data_refs_ingest(args["type"], rows, catalog.parent,
                                                   by=args.get("by") or server.by))


def _h_refs_families(server: "Server", args: dict) -> dict:
    rows = families_with_origin(server.backend.store.game)
    page, total, limit, offset = _page(rows, args)
    return {"families": page, "total": total, "limit": limit, "offset": offset}


def _h_refs_rules(server: "Server", args: dict) -> dict:
    from depthdriver import video_ingest

    store = server.backend.store
    type_id, subject_id = args["type"], args["id"]

    def shown(rule: dict) -> dict:
        feed = rule_feed(store, type_id, subject_id, rule,
                         extract_frames=video_ingest.extract_frames,
                         format_time=video_ingest.format_time)
        return {"rule": rule, "words": rule_words(store.game, type_id, rule),
                "would_feed": [e["name"] for e in feed["fed"]],
                "empty": feed["empty"], "missing": feed["missing"]}

    # The window is cut before the rules are read in words, so a page
    # never pays the feed read for rules it does not return; each list
    # is windowed on its own, with its own total.
    subject_rows, subject_total, limit, offset = _page(
        subject_ref_rules(store, type_id, subject_id), args)
    type_rows, type_total, _, _ = _page(type_ref_rules(store.game, type_id), args)
    return {"subject": [shown(r) for r in subject_rows],
            "type": [shown(r) for r in type_rows],
            "subject_total": subject_total, "type_total": type_total,
            "limit": limit, "offset": offset}


def _h_refs_rule_add(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_rule_add(args["type"], args["id"],
                                                     {"when": args["when"], "use": args["use"]},
                                                     by=args.get("by") or server.by))


def _h_refs_rule_remove(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_rule_remove(args["type"], args["id"], args["number"],
                                                        by=args.get("by") or server.by))


def _h_refs_associations(server: "Server", args: dict) -> dict:
    from depthdriver import video_ingest
    from depthdriver.catalog.bricks import resolve_brick
    from depthdriver import shipcatalog as catalog_mod

    store = server.backend.store
    game = store.game
    subject = (args["type"], args["id"]) if args.get("type") and args.get("id") else None
    if args.get("workflow") and args.get("brick"):
        raise ValueError("name a workflow or a brick, not both")
    if args.get("step") and not args.get("brick"):
        raise ValueError("step names a step of the brick the brick argument names")
    rows: list[tuple[dict, str | None]] = []
    if args.get("workflow"):
        decl = workflow_ref_declaration(game, args["workflow"])
        if decl is None:
            note = (f"the {args['workflow']} workflow declares no refs — runs through "
                    f"it bring no pictures of their own")
            page, total, limit, offset = _page([], args)
            return {"associations": page, "note": note,
                    "total": total, "limit": limit, "offset": offset}
        w = catalog_mod.workflow(args["workflow"])
        rows = [({"decl": decl, "via": f"workflow:{args['workflow']}",
                  "name": f"the {(w or {}).get('label') or args['workflow']} workflow"}, None)]
    elif args.get("brick"):
        decl = brick_ref_declaration(game, args["brick"], args.get("step"))
        if decl is None:
            note = ("that brick declares no refs — runs through it bring no pictures "
                    "of their own")
            page, total, limit, offset = _page([], args)
            return {"associations": page, "note": note,
                    "total": total, "limit": limit, "offset": offset}
        doc = resolve_brick(game.root, args["brick"])
        label = doc.get("label") or doc.get("id")
        via = f"brick:{doc.get('id')}" + (f"/{args['step']}" if args.get("step") else "")
        name = f"the {label} brick" + (f"'s {args['step']} step" if args.get("step") else "")
        rows = [({"decl": decl, "via": via, "name": name}, None)]
    else:
        rows = all_associations(game)
    # The window is cut before the rows are read in words, so a page
    # never pays the feed read for rows it does not return.
    page_rows, total, limit, offset = _page(rows, args)
    out = []
    for assoc, refusal in page_rows:
        row = {"via": assoc["via"], "decl": assoc["decl"],
               "words": association_words(game, subject[0] if subject else "", assoc)}
        if refusal:
            row["refusal"] = refusal
        if subject and not refusal:
            feed = association_feed(store, subject[0], subject[1], assoc,
                                    extract_frames=video_ingest.extract_frames,
                                    format_time=video_ingest.format_time)
            row["would_feed"] = [e["name"] for e in feed["fed"]]
            row["empty"] = feed["empty"]
            row["missing"] = feed["missing"]
        out.append(row)
    return {"associations": out, "total": total, "limit": limit, "offset": offset}


def _h_refs_fills(server: "Server", args: dict) -> dict:
    rows = subject_fills(server.backend.store, args["type"], args["id"])
    page, total, limit, offset = _page(rows, args)
    return {"fills": page, "total": total, "limit": limit, "offset": offset}


def _h_refs_fill(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.drivers.ref_fill import run_fills
    store = server.backend.store
    extra = {"turns": args["turns"]} if args.get("turns") else {}
    # Progress lines stay off stdout: on this surface stdout is the protocol.
    return run_fills(store.game, store, args["type"], args["id"],
                     only=args.get("only"), by=args.get("by") or server.by,
                     log=lambda _line: None, **extra)


def _h_refs_fill_approve(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_fill_approve(args["type"], args["id"], args["name"],
                                                         by=args.get("by") or server.by))


def _h_refs_fill_reject(server: "Server", args: dict) -> dict:
    server._need_write()
    return _op(lambda: server.api.data_refs_fill_reject(args["type"], args["id"], args["name"],
                                                        args["reason"],
                                                        by=args.get("by") or server.by))


def _voice_out(doc: dict) -> dict:
    """A saved record's voice block as the write tools answer with it:
    the block whole, its profiles shown without their centroid vectors."""
    block = dict(doc["voice"])
    block["profile"] = profile_view(block.get("profile"))
    block["profile_history"] = [profile_view(p)
                                for p in block.get("profile_history") or []]
    return {"voice": block}


def _h_voice_add(server: "Server", args: dict) -> dict:
    server._need_write()
    doc = _op(lambda: server.api.data_voice_add(args["type"], args["id"],
                                                args["citation"], family=args.get("family"),
                                                slot=args.get("slot"),
                                                source_kind=args.get("source") or "provided",
                                                provenance=args.get("provenance"),
                                                by=args.get("by") or server.by))
    return _voice_out(doc)


def _h_voice_profile(server: "Server", args: dict) -> dict:
    server._need_write()
    doc = _op(lambda: server.api.data_voice_profile(args["type"], args["id"],
                                                    by=args.get("by") or server.by))
    return _voice_out(doc)


def _h_body_read(server: "Server", args: dict) -> dict:
    server._need_write()
    step = args.get("step") or "body"
    _op(lambda: server.api.data_body_read(args["type"], args["id"], step,
                                          by=args.get("by") or server.by))
    return sprite_read_view(server.backend.store, args["type"], args["id"], step)


def _h_voice_confirm(server: "Server", args: dict) -> dict:
    server._need_write()
    doc = _op(lambda: server.api.data_voice_confirm(args["type"], args["id"],
                                                    by=args.get("by") or server.by))
    return _voice_out(doc)


def _h_voice_recast(server: "Server", args: dict) -> dict:
    server._need_write()
    doc = _op(lambda: server.api.data_voice_recast(args["type"], args["id"],
                                                   args["detail"],
                                                   by=args.get("by") or server.by))
    return _voice_out(doc)


def _h_voice_rules(server: "Server", args: dict) -> dict:
    store = server.backend.store
    type_id, subject_id = args["type"], args["id"]

    def shown(rule: dict) -> dict:
        feed = voice_rule_feed(store, type_id, subject_id, rule)
        return {"rule": rule, "words": voice_rule_words(store.game, type_id, rule),
                "would_feed": [f["citation"] for f in feed["fed"]],
                "empty": feed["empty"]}

    # The window is cut before the rules are read in words, as in
    # _h_refs_rules: a page never pays the feed read for rules it
    # does not return.
    rows, total, limit, offset = _page(subject_voice_rules(store, type_id, subject_id), args)
    return {"subject": [shown(r) for r in rows],
            "total": total, "limit": limit, "offset": offset}


def _h_voice_rule_add(server: "Server", args: dict) -> dict:
    server._need_write()
    doc = _op(lambda: server.api.data_voice_rule_add(args["type"], args["id"],
                                                     {"when": args["when"], "use": args["use"]},
                                                     by=args.get("by") or server.by))
    return _voice_out(doc)


def _h_voice_rule_remove(server: "Server", args: dict) -> dict:
    server._need_write()
    doc = _op(lambda: server.api.data_voice_rule_remove(args["type"], args["id"],
                                                        args["number"],
                                                        by=args.get("by") or server.by))
    return _voice_out(doc)


def _h_export_data(server: "Server", args: dict) -> dict:
    server._need_write()
    path, doc = _op(lambda: server.api.data_write_export())
    return {"path": str(path), "subjects": len(doc["subjects"])}


def _h_export_dataset(server: "Server", args: dict) -> dict:
    server._need_write()
    from pathlib import Path

    folder, doc = _op(lambda: server.api.data_write_dataset(
        out=args.get("out"), name=args.get("name"),
        resolution=args.get("resolution") or 1024,
        trigger=args.get("trigger"), no_trigger=bool(args.get("no_trigger")),
        kohya=bool(args.get("kohya")), repeats=args.get("repeats")))
    return {"path": str(folder), "pictures": len(doc["entries"]), "left_out": len(doc["excluded"]),
            "trigger": doc["trigger"], "kohya": doc.get("kohya")}


def _h_export_send(server: "Server", args: dict) -> dict:
    server._need_write()
    reports = server.backend.store.send(list(args["subjects"]), args.get("areas") or None,
                                        bypass_hard=bool(args.get("bypass")))
    return {"sent": [{key: report[key] for key in ("id", "type", "name", "path", "sent", "failed")}
                     for report in reports]}
def _h_train_lora(server: "Server", args: dict) -> dict:
    server._need_write()
    from pathlib import Path

    from depthdriver.data.train import prepare_run
    models = {}
    for key, arg in (("base", "base_model"), ("dit", "dit"), ("vae", "vae"),
                     ("text_encoder", "text_encoder"), ("clip_l", "clip_l"),
                     ("t5xxl", "t5xxl"), ("ae", "ae")):
        if args.get(arg):
            models[key] = args[arg]
    subject = ((args["type"], args["id"]) if args.get("type") and args.get("id")
               else None)
    folder, record = prepare_run(
        server.backend.store if subject else None,
        subject=subject,
        dataset=Path(args["dataset"]) if args.get("dataset") else None,
        arch=args["arch"], models=models,
        trainer=args.get("trainer"), trainer_commit=args.get("trainer_commit"),
        network_dim=args.get("network_dim"), network_alpha=args.get("network_alpha"),
        learning_rate=args.get("learning_rate"), epochs=args.get("epochs"),
        seed=args.get("seed"), model_version=args.get("model_version"),
        repeats=args.get("repeats"),
        submit=args.get("submit") is not False)
    return {"run_folder": str(folder), "record": record}


def _h_register_lora(server: "Server", args: dict) -> dict:
    server._need_write()
    from pathlib import Path

    return _op(lambda: server.api.data_register_lora(args["type"], args["id"],
                                                     args["run"],
                                                     strength=args.get("strength")))


def _h_export_subject(server: "Server", args: dict) -> dict:
    server._need_write()
    from pathlib import Path

    _folder, report = _op(lambda: server.api.data_export_subject(
        args["type"], args["id"], out=args.get("out")))
    return report


def _h_import_subject(server: "Server", args: dict) -> dict:
    server._need_write()
    from pathlib import Path

    return _op(lambda: server.api.data_import_subject(args["bundle"]))


def _panel_clip_packet(server: "Server", type_id: str, subject_id: str, step: str,
                       panel: str) -> dict:
    """The prompt packet for one panel's missing clip (issue #2542): the
    film compile's segment for the panel (style/film.py — the one
    compile), planned dry through the run driver. The packet carries the
    segment's own prompt — the panel's composition with its camera move
    spoken as motion — the frames the project's declared route is fed (the
    panel's approved picture first; the next panel's approved picture
    behind it where the route takes two pictures), the segment record,
    and, when a standing last frame goes unfed on the declared route,
    the compile's note saying so in plain words. An agent answering it
    through generate files the clip against the panel — the request
    names the panel back — and the step's count reads it."""
    from depthdriver.drivers import backends as backends_mod
    from depthdriver.drivers import run as runner
    from depthdriver.style import derivations as deriv_mod
    from depthdriver.style import film as film_comp

    store = server.backend.store
    doc = store.load(subject_id)
    slots, capabilities = None, None
    model_key, derivation = None, None
    try:
        backend = backends_mod.for_game(store.game)
        if backend.id == "comfyui":
            recipe = store.game.recipe(type_id, step) or {}
            model_key = str(recipe.get("model") or "") or None
            slots = runner.video_picture_slots(store.game, recipe_model=recipe.get("model"))
        else:
            capabilities = tuple(getattr(backend, "capabilities", ()) or ())
            model_key = str(getattr(backend, "tool", "") or "") or backend.id
        derivation = deriv_mod.resolve_derivation(store.game.root, model_key)
    except (backends_mod.BackendError, runner.RunError, ValueError, OSError):
        slots, capabilities = None, None
        model_key, derivation = None, None
    seg = film_comp.compile_panel(store.game, store, doc, step, panel,
                                  model=model_key, derivation=derivation)["segments"][0]
    frames, note = film_comp.frames_for(seg, store.game.root, slots=slots,
                                        capabilities=capabilities)
    packet = _prompt_packet(server, type_id, subject_id, step, "video", panel=panel,
                            prompt=seg["prompt"], images=frames, seconds=seg["seconds"],
                            picture_room=len(frames) if capabilities is not None else None)
    packet["segment"] = {"panel": seg["panel"], "seconds": seg["seconds"],
                         "first_frame": seg["first_frame"],
                         "last_frame": seg["last_frame"], "last_panel": seg["last_panel"]}
    if seg.get("derivation"):
        # The packet names the rendering it carries (issue #2546):
        # the derivation and its version beside the model, and the
        # negative additions the answering route applies with the
        # prompt — portable parts of the packet, like the prompt.
        packet["derivation"] = seg["derivation"]
        if seg.get("negative_additions"):
            packet["negative_additions"] = seg["negative_additions"]
    if note:
        packet["note"] = note
    return packet


def _prompt_packet(server: "Server", type_id: str, subject_id: str, step: str, kind: str,
                   *, seed=None, workflow=None, adjust="", prompt=None, negative=None,
                   size=None, pick=None, drop=None, exclude=None, panel=None,
                   images=None, seconds=None, picture_room=None) -> dict:
    """The `dd run --dry-run` packet for one subject's step (issue #1018).

    The CLI's own preparation, shared: the subject's record gives the type
    and the step's own fields, and the run driver's dry plan composes —
    there is no second composer here, so the packet this returns is the
    packet the CLI prints for the same inputs, formatted the same way.
    The plan's warnings ride along: on the CLI they go to standard error,
    which a caller of this surface never sees.

    The packet also declares its own parts (issue #2063): `prompt`,
    `negative` and `identity` are portable — they travel to any
    generator, on either route — while `workflow`, `uploads` and `api`
    are the local route's cargo (a ComfyUI workflow id, this machine's
    file paths, the filled ComfyUI payload), which an agent-route caller
    leaves behind. The negative's portability is per route (issue
    #2891): where the game's declared route takes the negative as a
    parameter of its own, it travels as itself; where the route takes
    none — the agent route's answering surface is prompt, images and
    size — it travels folded into the prompt as its final sentence,
    and the packet's `negative_delivery` record names the fold and
    takes the negative out of the standalone portable parts; where it
    cannot travel at all, the record names the drop. The packet never
    declares a field portable that its route silently drops. `identity` names whose prompt this is and carries the
    subject's own identity words from `lore.description`, or stamps
    plainly that the packet carries no identity when neither the
    description nor an identity reference picture rides with it. And a
    premise the composed prompt asserts but the plan does not meet —
    its identity language standing on reference pictures the subject
    does not have — is stated on the packet's face in `premises`, the
    way art_needs states a step's blockers.
    """
    from depthdriver.comfy.workflows import strip_meta
    from depthdriver.config.host import load_host
    from depthdriver.drivers import backends as backends_mod
    from depthdriver.drivers import run as runner
    from depthdriver.style.compose import PICTURE_KINDS

    store = server.backend.store
    doc = store.load(subject_id)
    if doc.get("type") != type_id:
        raise ValueError(f"{subject_id} is a {doc.get('type')}, not a {type_id}")
    data = ((doc.get("sections") or {}).get(step) or {}).get("data")
    fields = data if isinstance(data, dict) else {}
    parsed_size = None
    if size:
        w, _, h = str(size).lower().partition("x")
        try:
            parsed_size = (int(w), int(h or w))
        except ValueError:
            raise ValueError(f"size {size!r} is not a size: write it as 1280x720") from None
    plan = runner.run(store.game, kind, dry=True, type_id=type_id, step=step,
                      subject=subject_id, fields=fields, seed=seed, workflow=workflow,
                      adjust=adjust or "", prompt=prompt, negative=negative,
                      size=parsed_size, host=load_host(), images=images, seconds=seconds,
                      picture_room=picture_room,
                      exclude_streams=exclude or None, pick=pick or None,
                      drop=drop or None, store=store, panel=panel)
    w = plan.workflow
    out = {"workflow": w["id"],
           "prompt": plan.sent.get("prompt", plan.composed["prompt"]),
           "negative": plan.sent.get("negative", plan.composed["negative"]),
           "uploads": [str(p) for p in plan.uploads], "api": strip_meta(plan.api)}
    # The negative's delivery against the game's declared route (issue
    # #2891), judged the way the audio capability block below judges its
    # route: a route that takes no negative parameter receives the
    # exclusions folded into the packet's prompt, named by the delivery
    # record — the packet states the standing instead of handing the
    # answering surface a field it silently drops.
    delivery = None
    try:
        route = backends_mod.for_game(store.game)
        folded, delivery = backends_mod.negative_delivery(
            out["prompt"], out["negative"], route)
        if delivery:
            out["prompt"] = folded
            out["negative_delivery"] = delivery
    except backends_mod.BackendError:
        delivery = None
    if plan.panel:
        out["panel"] = plan.panel
    if plan.streams_excluded:
        out["streams_excluded"] = plan.streams_excluded
    if plan.composed.get("scoped"):
        out["scoped"] = plan.composed["scoped"]
    if plan.composed.get("fitted"):
        out["fitted"] = plan.composed["fitted"]
    if plan.composed.get("cues"):
        out["cues"] = plan.composed["cues"]
    if w.get("kind") == "audio":
        # The packet states plainly when no audio capability stands behind
        # it (issue #2840): the game's declared route is the declaration a
        # run would be judged against, and a route that does not hold the
        # audio kind is named here, in the backend's own refusal words —
        # the packet is a plan, so it states the standing instead of
        # refusing, and never hands a sound design to a route that cannot
        # answer it in silence.
        from depthdriver.drivers import backends as backends_mod

        try:
            route = backends_mod.for_game(store.game)
            missing = route.missing(plan)
            if missing:
                out["capability"] = {"backend": route.id, "missing": missing,
                                     "note": route.refusal(plan, missing)}
        except backends_mod.BackendError as exc:
            out["capability"] = {"note": str(exc)}
    if plan.refs_used:
        out["refs"] = plan.refs_used
    if plan.refs_dropped:
        out["refs_dropped"] = plan.refs_dropped
    if plan.warnings:
        out["warnings"] = plan.warnings
    facets = doc.get("facets") or {}
    lore = facets.get("lore") if isinstance(facets.get("lore"), dict) else {}
    description = lore.get("description")
    identity = {"name": doc.get("name") or subject_id,
                "description": description if isinstance(description, str) else "",
                "source": "lore.description"}
    identity_refs = [r for r in plan.refs_used if r.get("family") == "identity"]
    if identity_refs:
        identity["refs"] = [r["name"] for r in identity_refs]
    if not identity["description"] and not identity_refs:
        identity["note"] = ("identity: not carried by this packet — the subject's "
                            "lore.description is not written and no identity reference "
                            "pictures ride with it. Identity for this subject lives at "
                            "lore.description and in its reference pictures; an "
                            "agent-route caller carries it from there.")
    out["identity"] = identity
    # When the negative's delivery stands on the packet (issue #2891),
    # the negative no longer travels as a part of its own — it rides
    # inside the prompt, or is named as not carried — so the parts
    # declaration leaves it out and the delivery record speaks for it.
    portable = ["prompt", "negative", "identity"] if not delivery \
        else ["prompt", "identity"]
    out["parts"] = {"portable": portable,
                    "local_route": ["workflow", "uploads", "api"]}
    recipe = store.game.recipe(type_id, step) or {}
    if (w.get("kind") in PICTURE_KINDS and recipe.get("lock") is not False
            and not plan.refs_used and not plan.refs_dropped):
        out["premises"] = ["The composed prompt speaks of the subject's locked "
                           "reference pictures as its identity, but no reference "
                           "pictures ride with this packet: the subject's pool gave "
                           "none for this run. The identity those pictures carry is "
                           "asserted by the prompt, not carried by it — art_needs "
                           "states what the subject's references still need."]
    return out


def _h_prompt(server: "Server", args: dict) -> dict:
    packet = _prompt_packet(server, args["type"], args["id"], args["step"], args["kind"],
                            seed=args.get("seed"), workflow=args.get("workflow"),
                            adjust=args.get("adjust") or "", prompt=args.get("prompt"),
                            negative=args.get("negative"), size=args.get("size"),
                            pick=args.get("pick"), drop=args.get("drop"),
                            exclude=args.get("exclude"), panel=args.get("panel"))
    return {"subject": f"{args['type']}/{args['id']}", "step": args["step"],
            "kind": args["kind"], **packet}


# The artifact kind each declared step need asks for, in the map's words.
_NEED_KINDS = {"pictures": "picture", "panels": "picture", "views": "picture",
               "mesh": "mesh", "clips": "clip", "sounds": "sound", "sound": "sound"}

# Finish blockers a generated picture answers: the step is a gap, and the
# prompt packet goes with it. Every other blocker names something
# generation cannot supply, and the map says so instead of implying a
# picture is missing (issue #1018).
_GAP_BLOCKERS = {"no_approved", "no_panels", "no_panel_clips", "no_views", "no_slot_layers"}


def _art_blocker_words(code: str, missing: list[str]) -> str:
    """Why generation cannot close this step, in plain words."""
    lack = ", ".join(missing)
    return {
        "pending": "Pictures made for this step are waiting for a person's approval. "
                   "Generating more does not close the step: the waiting pictures must "
                   "be approved or turned back first.",
        "fields": f"This step cannot finish until its fields are filled in — missing: "
                  f"{lack}. Fields are words in the subject's record, not generated art.",
        "empty": "This step holds nothing yet: none of its fields are written, and it "
                 "cannot finish until they are. A generated picture alone does not "
                 "close it.",
        "no_mesh": "This step needs a mesh, and a mesh is not a picture: no generated "
                   "picture counts toward it. A mesh comes from the mesh route — a "
                   "saved mesh workflow on the local AI system, or an external 3D "
                   "tool. The prompt tool can plan that run (kind \"mesh\") for a "
                   "route that can take it.",
        "no_measures_read": "This step is on the sprite route and no measures read "
                   "has been taken from its approved body pictures yet. The step "
                   "finishes on that read, not on a mesh: take it with the body_read "
                   "tool (or dd data body-read) once the pictures stand approved. "
                   "Each measure the pictures cannot give will stand unmeasured "
                   "with its reason — the read being taken is what is missing, "
                   "not another picture.",
        "stale_measures_read": "This step is on the sprite route and its measures "
                   "read is stale: the approved pictures or the measure list moved "
                   "after the read was taken, so the step will not stand on it. "
                   "Take the read again with the body_read tool (or dd data "
                   "body-read) so it stands on what the record holds now.",
        "no_clips": f"This step needs animation clips — missing: {lack}. A still "
                    f"picture does not count toward a clip; clips come from the "
                    f"animation route.",
        "no_slot_place": f"These panels need their character-slot placements filled "
                         f"in — {lack}: numbers in the step's panels table, not "
                         f"generated art.",
        "rejected": "The work made for this step was turned back, and the step needs "
                    "no generated picture: it waits on new work of its own kind, or "
                    "a person's call.",
    }.get(code, "This step is not ready to finish.")


def _art_step(server: "Server", type_id: str, subject_id: str, row: dict) -> dict:
    """One step of the art-needs map, from its step-flow row."""
    code = row.get("finish_blocker")
    missing = list(row.get("finish_missing") or [])
    needs_kind = next((_NEED_KINDS[n] for n in row.get("needs") or [] if n in _NEED_KINDS), None)
    if row.get("route") == "sprite" and needs_kind == "mesh":
        # A sprite-route step's mesh need is met by its pictures and
        # their read (issue #1218): the map names what the subject
        # actually still needs, not the route it is not on.
        needs_kind = "picture"
    state, blocker, packet, packet_problem = "filled", None, None, None
    packets = None
    if row["status"] in ("done", "bypassed") or code is None:
        state = "filled"
        needs_kind = None
    elif code == "empty" and not row.get("needs"):
        # A step that declares no need and asks for no required field
        # can stand empty by design (issue #2573): a single-version
        # film's variants step holds nothing and owes nothing, so its
        # emptiness is its state — not a block, and no blocker stands.
        # A step that declares a need and stands unwritten keeps the
        # blocked read below: its emptiness is a cannot-proceed.
        state = "empty"
        needs_kind = None
    elif code in _GAP_BLOCKERS or (code == "rejected" and row["kind"] == "pictures"):
        state = "gap"
        needs_kind = needs_kind or "picture"
    else:
        state = "blocked"
        blocker = _art_blocker_words(code, missing)
        if code in ("pending", "fields", "empty", "no_slot_place",
                    "no_measures_read", "stale_measures_read"):
            needs_kind = None
    if state == "gap" or (state == "blocked" and code in ("fields", "empty")
                          and row["kind"] == "pictures"):
        if "panels" in (row.get("needs") or []) and missing:
            # A panels step's gap is per panel row (issue #2512): one packet
            # per missing panel, each the row's own composition, where the
            # single step packet used to stand — a step-level packet names
            # no panel, and an agent answering it could not count one.
            packets = []
            problems = []
            for pid in missing:
                try:
                    if code == "no_panel_clips":
                        packets.append(_panel_clip_packet(server, type_id, subject_id,
                                                          row["id"], pid))
                    else:
                        packets.append(_prompt_packet(server, type_id, subject_id,
                                                      row["id"], "still", panel=pid))
                except (ValueError, KeyError, OSError) as exc:
                    problems.append(f"panel {pid}: {_plain(exc)}")
            if code == "no_panel_clips":
                needs_kind = "clip"
            if problems:
                packet_problem = "; ".join(problems)
        else:
            try:
                packet = _prompt_packet(server, type_id, subject_id, row["id"], "still")
            except (ValueError, KeyError, OSError) as exc:
                packet_problem = _plain(exc)
    # The gate is stated only on a step with something outstanding
    # (gap or blocked). A filled step, and one standing empty by
    # design, is not stated as gated (issue #2573): the flow gate is
    # the studio's edit language, and on an agent-authored scene it
    # pins every step to the never-finished Start step, so the map
    # read finished storyboards as blocked-by-start.
    gated = state in ("gap", "blocked")
    out = {"id": row["id"], "label": row["label"], "kind": row["kind"],
           "status": row["status"], "state": state,
           "needs": ["pictures"] if row.get("route") == "sprite" else list(row.get("needs") or []),
           "route": row.get("route"),
           "needs_kind": needs_kind, "finish_blocker": code, "missing": missing,
           "blocker": blocker, "packet": packet, "packet_problem": packet_problem,
           "pictures": row["pictures"], "pending": row["pending"],
           "approved": row["approved"], "available": row["available"],
           "blocked_by": row["blocked_by"] if gated else None,
           "blocked_by_label": row["blocked_by_label"] if gated else None}
    if packets is not None:
        out["packets"] = packets
    return out


def _art_refs(tree: dict, game) -> dict:
    """The refs half of the art-needs map, from the refs tool's own tree."""
    families = []
    for fam in tree["families"]:
        slots = []
        for slot in fam["slots"]:
            row = {"id": slot["id"], "label": slot["label"], "core": slot["core"],
                   "state": slot["state"], "needs_kind": None, "words": slot["words"],
                   "entries": [e.get("path") for e in slot["entries"]
                               if not e.get("superseded")],
                   "fills_waiting": len(slot["fills"]), "blocker": None}
            if slot["state"] in ("gap", "proposed"):
                row["needs_kind"] = "picture"
            elif slot["state"] == "awaiting":
                row["blocker"] = ("A generated fill for this slot is waiting for a "
                                  "person's approval.")
            if slot.get("stale"):
                # A filled slot whose picture predates a design change is a
                # regeneration need (#1100), distinguishable from a plain
                # filled slot: the need names the change it predates.
                row["stale"] = slot["stale"]
                row["needs_kind"] = "picture"
            if slot.get("attempt"):
                row["attempt"] = slot["attempt"]
            slots.append(row)
        families.append({"id": fam["id"], "label": fam["label"], "slots": slots})
    # The plate need (#2896), in the slots' own grammar: a cast subject
    # holding no current plate reads a gap in the plate class — core,
    # the way a core slot's gap is core — and any other type reads it
    # proposed, the plan offering what nothing owes. No packet rides
    # the gap: a plate is not closed by the packet machinery.
    plates = tree.get("plates") or []
    cast = cast_types(game)
    if plates:
        plate_row = {"state": "filled", "needs_kind": None,
                     "entries": [p["path"] for p in plates]}
    elif tree["subject"]["type"] in cast or "all" in cast:
        plate_row = {"state": "gap", "needs_kind": "plate", "entries": []}
    else:
        plate_row = {"state": "proposed", "needs_kind": None, "entries": []}
    return {"counts": tree["counts"], "sample": tree["sample"], "families": families,
            "plates": plate_row,
            "loose": [e.get("path") for e in tree["loose"]]}


def _h_art_needs(server: "Server", args: dict) -> dict:
    store = server.backend.store
    type_id, subject_id = args["type"], args["id"]
    doc = get(store, type_id, subject_id)
    steps = [_art_step(server, type_id, subject_id, row)
             for row in server.backend.step_states(doc)
             if row["kind"] not in ("start", "export")]
    refs = _art_refs(ref_tree(store, type_id, subject_id), store.game)
    counts = {"steps_filled": sum(1 for s in steps if s["state"] == "filled"),
              "steps_gap": sum(1 for s in steps if s["state"] == "gap"),
              "steps_blocked": sum(1 for s in steps if s["state"] == "blocked"),
              "steps_empty": sum(1 for s in steps if s["state"] == "empty"),
              "ref_slots_filled": refs["counts"]["filled"],
              "ref_slots_gap": refs["counts"]["gaps"],
              "ref_slots_proposed": refs["counts"]["proposed"],
              "ref_slots_awaiting": refs["counts"]["awaiting"],
              "ref_slots_stale": refs["counts"]["stale"],
              "ref_plates_gap": 1 if refs["plates"]["needs_kind"] == "plate" else 0}
    return {"subject": {"type": type_id, "id": doc["id"], "name": doc["name"]},
            "steps": steps, "refs": refs, "counts": counts}


def _h_video_sources(server: "Server", args: dict) -> dict:
    # video_ingest is imported here, not at module level: it pulls the
    # clip stack (and numpy with it), and every server spawn — most of
    # them one-shot reads that never touch a video tool — paid that
    # import as cold-start latency (issue #1214).
    from depthdriver.video_ingest import list_videos

    rows = list_videos(server.backend.store.game)
    page, total, limit, offset = _page(rows, args)
    return {"videos": page, "total": total, "limit": limit, "offset": offset}


def _h_video_source(server: "Server", args: dict) -> dict:
    from depthdriver.video_ingest import load_video

    return load_video(server.backend.store.game, args["id"])


def _h_video_frame(server: "Server", args: dict) -> dict:
    from depthdriver.video_ingest import frame_at as video_frame_at

    return video_frame_at(server.backend.store.game, args["id"], args["at"])


def _h_audio_sources(server: "Server", args: dict) -> dict:
    from depthdriver.audio_ingest import list_audios

    rows = list_audios(server.backend.store.game)
    page, total, limit, offset = _page(rows, args)
    return {"audios": page, "total": total, "limit": limit, "offset": offset}


def _h_audio_source(server: "Server", args: dict) -> dict:
    from depthdriver.audio_ingest import load_audio

    return load_audio(server.backend.store.game, args["id"])


def _h_audio_span(server: "Server", args: dict) -> dict:
    from depthdriver.audio_ingest import span_at as audio_span_at

    return audio_span_at(server.backend.store.game, args["id"], args["at"],
                         args.get("end"))


def _h_audio_ingest(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.audio_ingest import ingest_audio
    rec = ingest_audio(server.backend.store.game, args.get("file"),
                       name=args.get("name"), audio_id=args.get("id"),
                       url=args.get("url") or "", post_id=args.get("post_id") or "",
                       date=args.get("date") or "",
                       subject=args.get("subject"),
                       kind=args.get("kind") or "other",
                       from_video=args.get("from_video"),
                       by=args.get("by") or server.by)
    return {"id": rec["id"], "name": rec["name"], "sec": rec["audio"]["sec"],
            "audio": rec["audio"], "measures": rec["measures"],
            "provenance": rec["provenance"]}


def _h_audio_transcribe(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.audio_transcribe import transcribe_audio, transcript_rows
    rec = transcribe_audio(server.backend.store.game, args["id"],
                           language=args.get("language") or "")
    return {"id": rec["id"], "transcript": rec["transcript"],
            "segments": transcript_rows(rec)}


def _h_audio_embed(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.voice_embed import CommandEmbedder, embed_audio
    provider = CommandEmbedder(args["command"]) if args.get("command") else None
    rec = embed_audio(server.backend.store.game, args["id"], embedder=provider)
    return {"id": rec["id"], "voice": rec["voice"]}


def _h_audio_voicecheck(server: "Server", args: dict) -> dict:
    # No caller-supplied provider: this read is look-only, so the
    # embedding command can only be the host file's [embedder] one —
    # a command named by the caller would run on a read-only server
    # (issue #1891). The schema carries no command argument, so a
    # caller passing one is refused by validation before this runs.
    from depthdriver.voice_embed import voicecheck
    return voicecheck(server.backend.store.game, args["take"],
                      enrol=args.get("enrol") or [], by=server.by)


def _h_audio_diarize(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.audio_diarize import (CommandDiarizer, diarize_audio,
                                           light_diarize)
    from depthdriver.voice_embed import CommandEmbedder
    game = server.backend.store.game
    if args.get("light"):
        provider = CommandEmbedder(args["command"]) if args.get("command") else None
        rec = light_diarize(game, args["id"], embedder=provider)
    else:
        provider = CommandDiarizer(args["command"]) if args.get("command") else None
        rec = diarize_audio(game, args["id"], diarizer=provider)
    return {"id": rec["id"], "turns": rec["turns"]}


def _h_audio_attribute(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.audio_diarize import attribute_turns
    from depthdriver.voice_embed import CommandEmbedder
    provider = CommandEmbedder(args["command"]) if args.get("command") else None
    rec = attribute_turns(server.backend.store.game, args["id"],
                          args.get("cast") or [], embedder=provider,
                          by=server.by)
    return {"id": rec["id"], "attribution": rec["attribution"]}


def _h_audio_assemble(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.dialog import assemble_dialog
    manifest = assemble_dialog(server.backend.store.game, args["lines"],
                               args["out"],
                               target_lufs=args.get("target_lufs"),
                               by=server.by)
    return {"track": args["out"], "manifest": manifest}


def _h_audio_dialogcheck(server: "Server", args: dict) -> dict:
    from depthdriver.dialog import dialogcheck
    return dialogcheck(server.backend.store.game, args["track"],
                       args.get("manifest"),
                       target_lufs=args.get("target_lufs"))


def _h_audio_batch(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.audio_batch import run_audio_batch
    return run_audio_batch(server.backend.store.game, args.get("ids"),
                           legs=args.get("legs") or None,
                           cast=args.get("cast"), light=bool(args.get("light")),
                           language=args.get("language") or "", by=server.by)


def _h_audio_backfill(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.audio_batch import run_backfill
    return run_backfill(server.backend.store.game, args.get("ids"),
                        legs=args.get("legs") or None,
                        cast=args.get("cast"), light=bool(args.get("light")),
                        language=args.get("language") or "", by=server.by)


def _h_video_ingest(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.video_ingest import (DEFAULT_DIFF, DEFAULT_INTERVAL,
                                          DEFAULT_SAMPLE_STEP, ingest_video)
    rec = ingest_video(server.backend.store.game, args["file"],
                       name=args.get("name"), video_id=args.get("id"),
                       url=args.get("url") or "", post_id=args.get("post_id") or "",
                       date=args.get("date") or "",
                       interval=(args.get("interval") if args.get("interval") is not None
                                 else DEFAULT_INTERVAL),
                       diff_threshold=(args.get("diff") if args.get("diff") is not None
                                       else DEFAULT_DIFF),
                       sample_step=(args.get("sample_step") if args.get("sample_step") is not None
                                    else DEFAULT_SAMPLE_STEP),
                       by=args.get("by") or server.by)
    return {"id": rec["id"], "name": rec["name"], "sec": rec["video"]["sec"],
            "frames": len(rec["frames"]), "provenance": rec["provenance"],
            "extraction": rec["extraction"]}


def _h_video_transcribe(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.video_transcribe import transcribe_video
    rec = transcribe_video(server.backend.store.game, args["id"],
                           language=args.get("language") or "")
    return {"id": rec["id"], "transcript": rec["transcript"]}


def _h_video_screen_text(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.video_text import read_screen_text
    rec = read_screen_text(server.backend.store.game, args["id"])
    return {"id": rec["id"], "screen_text": rec["screen_text"]}


def _catalog_tools() -> list[_Tool]:
    return [
        _Tool("catalog_actions", "The actions a step can offer: id, label, what it does, wired or not. Not for saved workflows, use catalog_workflows.",
              _args(wired_only=_opt(_bool("only actions DepthDriver has set up")),
                     **_paging({})),
              _h_catalog_actions),
        _Tool("catalog_workflows", "The ComfyUI workflows in the catalog: id, label, kind, whether the workflow file is saved, fit for this machine. File presence only — marks are in status, run proof is in smoke_coverage. Not for step actions, use catalog_actions.",
              _args(kind=_opt(_str("only workflows of this kind")),
                     file=_opt({"type": "string", "enum": ["missing", "saved"],
                                "description": "only workflows with no saved file yet, or only ones whose file is saved"}),
                     **_paging({})),
              _h_catalog_workflows),
        _Tool("catalog_types", "The project's subject types: id, label, steps and facets.",
              _args(**_paging({})), _h_catalog_types),
        _Tool("catalog_type", "One subject type whole: its facets and every step's field schema — each field's name, kind, required, default and help, a table field's columns, and a choice field's vocabulary with its labels — resolved as the engine reads them, so the type can be authored against from the surface alone. Not for listing all types, use catalog_types.",
              _args("type", type=_str("the type id, for example story-scene")),
              _h_catalog_type),
        _Tool("brick", "Load one brick file and return it in the new spelling. Not for listing all bricks, use bricks.",
              _args("path", path=_str("the brick file, for example bricks/paperdoll/brick.yaml")),
              lambda s, a: {"brick": bricks_mod.load_brick(a["path"])}),
        _Tool("bricks", "The bricks DepthDriver can list: the project's own first, then the in-repo ones. Not for loading one brick file, use brick.",
              _args(**_paging({})), _h_bricks),
        _Tool("pack", "One art style pack, by its reference (an id, or an id and version like pixel-art@1). Not for listing all packs, use packs.",
              _args("ref", ref=_str("the pack reference, for example pixel-art@1")),
              _h_pack),
        _Tool("packs", "The art style packs DepthDriver can list: the project's own first, then the shipped ones. Not for one pack's contents, use pack.",
              _args(**_paging({})), _h_packs),
        _Tool("derivations", "The per-model derivations of the direction vocabulary DepthDriver can list: the project's own first, then the shipped ones, with broken files. Each names the model it renders for and its version.",
              _args(**_paging({})), _h_derivations),
        _Tool("set_pack", "Set the project's style pack (or clear it with no reference). Needs --write.",
              _args(ref=_opt(_str("the pack reference, for example pixel-art@1; empty clears the pack"))),
              _h_set_pack),
        _Tool("scenarios", "The scenarios DepthDriver can list: the project's own first, then the shipped ones, with broken files. Not for matching words to scenarios, use find_scenarios.",
              _args(**_paging({})), _h_scenarios),
        _Tool("scenario", "One scenario by id, with its resolve report for this project. Not for searching by words, use find_scenarios; not for listing all scenarios, use scenarios.",
              _args("id", id=_str("the scenario id")), _h_scenario),
        _Tool("find_scenarios", "Up to three scenario matches for the words, each with its resolve report. Not for listing every scenario, use scenarios; not for applying a scenario, use apply_scenario.",
              _args("query", query=_str("the words to match")), _h_find_scenarios),
        _Tool("apply_scenario", "Apply one scenario: add what is missing and create its subjects, each stamped with its provenance. Applying needs --write; a dry run only lists the files it would write. Not for finding scenarios by words, use find_scenarios.",
              _args("id", "name", id=_str("the scenario id"), name=_str("name for the first new subject"),
                     dry_run=_opt(_bool("only print the files it would write")),
                     keep_mine=_opt(_bool("keep this project's differing versions"))),
              _h_apply_scenario),
    ]


def _scenario_report(server: "Server", scenario: dict) -> dict:
    return scenarios_mod.resolve_scenario(server.backend.game, scenario, profile=server.backend.profile,
                                          active_pack=server.backend.active_pack())


def _h_scenarios(server: "Server", args: dict) -> dict:
    found = scenarios_mod.list_scenarios(server.backend.game.root)
    rows = [scenarios_mod.scenario_summary(s) for s in found["scenarios"]]
    page, total, limit, offset = _page(rows, args)
    return {"scenarios": page, "broken": found["broken"], "total": total, "limit": limit, "offset": offset}


def _h_scenario(server: "Server", args: dict) -> dict:
    scenario = scenarios_mod.get_scenario(server.backend.game.root, args["id"])
    if scenario is None:
        raise ValueError(f"no scenario {args['id']!r} — see the scenarios DepthDriver can list")
    return {**_scenario_report(server, scenario), "scenario": scenarios_mod.public_scenario(scenario)}


def _h_find_scenarios(server: "Server", args: dict) -> dict:
    matches = scenarios_mod.find_scenarios(server.backend.game, args["query"], profile=server.backend.profile,
                                           active_pack=server.backend.active_pack())
    return {"matches": matches}


def _h_apply_scenario(server: "Server", args: dict) -> dict:
    scenario = scenarios_mod.get_scenario(server.backend.game.root, args["id"])
    if scenario is None:
        raise ValueError(f"no scenario {args['id']!r} — see the scenarios DepthDriver can list")
    if args.get("dry_run"):
        return scenarios_mod.plan_apply(server.backend.game, scenario, args["name"],
                                        keep_mine=bool(args.get("keep_mine")))
    server._need_write()
    return _op(lambda: server.backend.apply_scenario(
        args["id"], {"name": args["name"], "keep_mine": bool(args.get("keep_mine"))}))


def _h_pack(server: "Server", args: dict) -> dict:
    pack = packs_mod.resolve_pack(server.backend.game.root, args["ref"])
    if pack is None:
        raise ValueError(f"no pack {args['ref']!r} — see the packs DepthDriver can list")
    return {"pack": packs_mod.public_pack(pack)}


def _h_packs(server: "Server", args: dict) -> dict:
    found = packs_mod.list_packs(server.backend.game.root)
    page, total, limit, offset = _page(found["packs"], args)
    return {"packs": page, "broken": found["broken"], "total": total, "limit": limit, "offset": offset}


def _h_derivations(server: "Server", args: dict) -> dict:
    from depthdriver.style import derivations as deriv_mod

    found = deriv_mod.list_derivations(server.backend.game.root)
    page, total, limit, offset = _page(found["derivations"], args)
    return {"derivations": page, "broken": found["broken"], "total": total, "limit": limit, "offset": offset}


def _h_set_pack(server: "Server", args: dict) -> dict:
    server._need_write()
    result = server.backend.set_pack({"pack": args.get("ref") or None})
    pack = server.backend.active_pack()
    return {"pack": packs_mod.public_pack(pack) if pack else None,
            "warnings": result.get("warnings") or []}


def _h_bricks(server: "Server", args: dict) -> dict:
    found = bricks_mod.list_bricks(server.backend.game.root)
    page, total, limit, offset = _page(found["bricks"], args)
    return {"bricks": page, "broken": found["broken"], "total": total, "limit": limit, "offset": offset}


def _h_catalog_actions(server: "Server", args: dict) -> dict:
    rows = [{"id": a, "label": s.get("label", ""), "about": s.get("about", ""), "wired": bool(s.get("wired")),
             "port": s.get("port"), "inputs": s.get("inputs", "")}
            for a, s in catalog.actions().items()]
    if args.get("wired_only"):
        rows = [r for r in rows if r["wired"]]
    page, total, limit, offset = _page(rows, args)
    return {"actions": page, "total": total, "limit": limit, "offset": offset}


def _h_catalog_workflows(server: "Server", args: dict) -> dict:
    rows = []
    for w in catalog.workflows():
        file_state = catalog.workflow_file_state(w)
        if args.get("kind") and w.get("kind") != args["kind"]:
            continue
        if args.get("file") and file_state != args["file"]:
            continue
        rows.append({"id": w["id"], "label": w.get("label", ""), "kind": w.get("kind"),
                     "family": w.get("family"), "file": file_state, "port": w.get("port"),
                     "heavy": bool(w.get("heavy")), "models": (w.get("models") or {}).get("plain", ""),
                     "fit": profiles.fit(server.backend.profile, w)})
    page, total, limit, offset = _page(rows, args)
    return {"workflows": page, "total": total, "limit": limit, "offset": offset}


def _h_catalog_types(server: "Server", args: dict) -> dict:
    game = server.backend.game
    out = []
    for t in game.type_ids():
        spec = game.types[t]
        out.append({"id": t, "label": spec.get("label", ""), "note": spec.get("note", ""),
                    "steps": [s["id"] for s in flow.plan(game, t)],
                    "facets": [f["id"] for f in spec.get("facets") or [] if f.get("id")]})
    page, total, limit, offset = _page(out, args)
    return {"types": page, "total": total, "limit": limit, "offset": offset}


def _h_catalog_type(server: "Server", args: dict) -> dict:
    game = server.backend.game
    type_id = args["type"]
    if type_id not in game.types:
        raise ValueError(f"no type {type_id!r} — see the types in catalog_types")
    spec = game.types[type_id]
    facets = []
    for f in spec.get("facets") or []:
        if not f.get("id"):
            continue
        facet = {"id": f["id"], "label": f.get("label", "")}
        if f.get("kind"):
            facet["kind"] = f["kind"]
        facet["fields"] = f.get("fields") or []
        facets.append(facet)
    steps = [{"id": row["id"], "label": row["label"], "kind": row["kind"],
              "fields": row["fields"]} for row in flow.plan(game, type_id)]
    return {"type": {"id": type_id, "label": spec.get("label", ""), "note": spec.get("note", ""),
                     "facets": facets, "steps": steps}}


def _build_tools() -> list[_Tool]:
    return [
        _Tool("build", "The project's Build list as counts and per-section sizes. Not for the rows of one section, use build_section.",
              _args(), _h_build),
        _Tool("build_section", "One section of the Build list, rows included. Not for counts only, use build; not for one subject's record, use get.",
              _args("section", section={"type": "string",
                                        "enum": ["broken", "unmarked", "missing", "unwired", "seams",
                                                 "decide", "notes"],
                                        "description": "which section of the Build list"},
                     **_paging({})),
              _h_build_section),
        # The roadmap tool lists open work, so its status list is the
        # roadmap vocabulary (core.roadmap.OPEN_STATUSES): every status
        # except "done". The source is design/roadmap.yaml, read through
        # core.roadmap — GameRight renders and edits it, dd only reads.
        _Tool("roadmap", "List DepthDriver's open roadmap items: id, title, status, milestone, group, needs. Not for one roadmap item in full, use roadmap_item.",
              _args(milestone=_opt(_str("only items in this milestone, for example M12")),
                     group=_opt(_str("only items in this group (the piece of work the item belongs to)")),
                     status=_opt({"type": "string", "enum": list(roadmap.OPEN_STATUSES),
                                  "description": "only items in this state"}),
                     **_paging({})),
              _h_roadmap),
        _Tool("roadmap_item", "One roadmap item, whole, as written in design/roadmap.yaml. Not for listing open roadmap items, use roadmap.",
              _args("id", id=_str("the roadmap item, for example pin-move-fixture-regeneration")),
              _h_roadmap_item),
        _Tool("step_finish", "Finish a subject's step, as the studio's Finish does, so the step after it can begin. A new subject begins at the start step. Refused in plain words while the step still lacks something. Needs --write. Not for seeing what a step still needs, use art_needs; not for approving a picture, use picture_judge.",
              _args("id", "step", id=_str("the subject id"), step=_str("the step id, such as start or body"),
                    by=_opt(_str("who finished it"))),
              _h_step_finish),
        _Tool("step_reopen", "Reopen a subject's finished step so it can change again. Needs --write. Not for finishing a step, use step_finish.",
              _args("id", "step", id=_str("the subject id"), step=_str("the finished step's id"),
                    by=_opt(_str("who reopened it"))),
              _h_step_reopen),
        _Tool("picture_judge", "Approve, reject or hide one of a subject's pictures or clips, as the studio does. An approved picture is kept beside the subject's record. Needs --write. Not for approving a reference fill, use refs_fill_approve; not for marking a workflow, use mark.",
              _args("id", "path", "state", id=_str("the subject id"),
                    path=_str("the picture's path, as a finished job's pictures or the subject's picture registry names it"),
                    state={"type": "string", "enum": ["approved", "rejected", "pending", "hidden"],
                           "description": "the judgement"},
                    step=_opt(_str("the step to place it on (default: the step it is on)")),
                    view=_opt(_str("the view it shows: front, side, back or other")),
                    by=_opt(_str("who judged it"))),
              _h_picture_judge),
    ]


def _gate_words(exc: ApiError) -> ValueError:
    """A step gate's refusal, naming the step id the caller has to act on."""
    blocked = exc.extra.get("blocked_by")
    if exc.extra.get("gate") == "steps" and blocked:
        return ValueError(f"{exc.message} Finish step {blocked!r} with build step_finish.")
    if exc.extra.get("gate") == "locked":
        return ValueError(f"{exc.message} Reopen step {exc.extra['step']!r} with build step_reopen.")
    return ValueError(exc.message)


def _step_act(server: "Server", args: dict, action: str) -> dict:
    try:
        out = server.backend.set_step(args["id"], args["step"], {"action": action}, by=_signer(server, args))
    except ApiError as exc:
        raise _gate_words(exc) from None
    keys = ("id", "label", "status", "available", "blocked_by", "can_finish", "finish_message",
            "done_by", "reopened_by")
    return {"steps": [{k: row.get(k) for k in keys} for row in out["steps"]]}


def _h_step_finish(server: "Server", args: dict) -> dict:
    server._need_write()
    return _step_act(server, args, "finish")


def _h_step_reopen(server: "Server", args: dict) -> dict:
    server._need_write()
    return _step_act(server, args, "reopen")


def _h_picture_judge(server: "Server", args: dict) -> dict:
    server._need_write()
    from pathlib import Path

    body = {k: args[k] for k in ("path", "state", "step", "view") if args.get(k)}
    path = Path(body["path"])
    if path.is_absolute():
        try:
            body["path"] = server.backend.rel(path)
        except ValueError:
            pass
    try:
        return server.backend.set_still_state(args["id"], body, by=_signer(server, args))
    except ApiError as exc:
        raise _gate_words(exc) from None


def _h_build(server: "Server", args: dict) -> dict:
    rows = buildlist.game_rows(server.backend.game, server.backend.marks())
    return {"counts": rows["counts"],
            "sections": [{"id": s["id"], "title": s["title"], "about": s["about"], "rows": len(s["rows"])}
                         for s in rows["sections"]]}


def _h_build_section(server: "Server", args: dict) -> dict:
    rows = buildlist.game_rows(server.backend.game, server.backend.marks())
    section = next((s for s in rows["sections"] if s["id"] == args["section"]), None)
    if section is None:
        raise ValueError(f"no build section {args['section']!r}")
    page, total, limit, offset = _page(section["rows"], args)
    return {"section": section["id"], "title": section["title"], "rows": page,
            "total": total, "limit": limit, "offset": offset}


def _h_roadmap(server: "Server", args: dict) -> dict:
    items = roadmap.open_items()
    counts = {"by_milestone": {}, "by_status": {}}
    for i in items:
        milestone = i.get("milestone") or "holding pen"
        counts["by_milestone"][milestone] = counts["by_milestone"].get(milestone, 0) + 1
        counts["by_status"][i["status"]] = counts["by_status"].get(i["status"], 0) + 1
    rows = items
    if args.get("milestone"):
        rows = [r for r in rows if r.get("milestone") == args["milestone"]]
    if args.get("group"):
        rows = [r for r in rows if r.get("group") == args["group"]]
    if args.get("status"):
        rows = [r for r in rows if r["status"] == args["status"]]
    summaries = [{"id": i["id"], "title": i.get("title", ""), "status": i["status"],
                  "milestone": i.get("milestone"), "group": i.get("group"),
                  "needs": i.get("needs")} for i in rows]
    page, total, limit, offset = _page(summaries, args)
    return {"items": page, "total": total, "limit": limit, "offset": offset, "counts": counts}


def _h_roadmap_item(server: "Server", args: dict) -> dict:
    found = roadmap.item(args["id"])
    if found is None:
        raise ValueError(f"no roadmap item {args['id']!r}")
    return dict(found)


def _check_tools() -> list[_Tool]:
    return [
        _Tool("check", "Validate the project and its catalogs: counts, problems, notes, ok. Not for the pending Verify checks, use verify.",
              _args(), _h_check),
        _Tool("smoke_coverage", "Live smoke coverage: which workflows, actions and models carry a fresh passing smoke run on this machine, and which are stale, failed or never run. Rows also carry a person's comments on the results, and a flagged count — a flag means someone looked at a result and objected to it, so flagged rows are triage input even when the run passed. The counts split outstanding flags by author: vl_flagged counts the flags the VL review follow-up raised when its model answered No on a result (each entry also carries its review record — the three answers and the explanation). A note that carries a resolution has been addressed and no longer counts as flagged. Not for running the smoke cases, use the dd smoke command; not for the project's own checks, use check.",
              _args(**_paging({})), _h_smoke_coverage),
        _Tool("generation_report", "Generation accounting (issue #1111): this machine's recorded generation attempts read back as true success rates — attempts, judged and unjudged counts, first-attempt pass rate, passes by attempt index, and the failure-mode histogram in the gates' own failure classes. Optionally one route's or one subject's, or a time window (since/until as ISO dates or datetimes). Attempts no gate judged are counted as unjudged, never folded into a rate; an empty window is an absence of record, not a zero rate. Machine state, not project state, like smoke_coverage — the attempts live in this machine's smoke ledger. Not for running generation, use the dd commands; not for smoke rigging coverage, use smoke_coverage.",
              _args(route=_opt(_str("only this route's attempts (a workflow or driver id)")),
                    subject=_opt(_str("only this subject's attempts")),
                    since=_opt(_str("only attempts at or after this ISO date or datetime")),
                    until=_opt(_str("only attempts at or before this ISO date or datetime"))),
              _h_generation_report),
        _Tool("smoke_note_resolve", "Mark one smoke note done: you addressed what it pointed at. Say what was done — the fix, or the verdict that it is answered and why; without that account the resolve is refused. The note stays on its case as history with the resolution on it, and stops counting as flagged. Needs --write. Not for reading the notes, use smoke_coverage; not for the project's marks, use mark.",
              _args("case", "note", "resolution",
                    case=_str("the smoke case the note is on, as smoke_coverage rows name it (for example workflow:klein-base-4b)"),
                    note=_str("the note's id, as smoke_coverage carries it"),
                    resolution=_str("what was done about it"),
                    by=_opt(_str("who resolved it"))),
              _h_smoke_note_resolve),
        _Tool("bench_report", "The latest benchmark batch's scores per model setup: accuracy, median seconds, peak VRAM, consistency and style-lock adherence, tune turns to approval for editors, the smallest hardware profile each measured peak fits, and the Working/Broken mark each setup is a candidate for. Benchmarks measure performance against fixed seeds and prompts; they are not the smoke rigging record — for whether a setup works at all, use smoke_coverage. Not for running a batch, use the dd bench command or the studio's Benchmarks page.",
              _args(**_paging({})), _h_bench_report),
    ]


def _h_check(server: "Server", args: dict) -> dict:
    """The same result `dd check` prints, as structured data. It only looks."""
    result = run_check(server.backend.game)
    result.pop("entries", None)
    return result


def _h_sheet_patterns(server: "Server", args: dict) -> dict:
    """The pool-sheet pattern read (depthdriver.data.sheetcheck), over
    the whole store or one subject. It only looks."""
    from depthdriver.data.sheetcheck import sheet_pattern_candidates

    subject = args.get("subject")
    subject_id = subject.partition("/")[2] if subject else None
    if subject and not subject_id:
        raise ValueError("say the subject as type/id")
    return sheet_pattern_candidates(server.backend.store, subject_id)


def _h_smoke_coverage(server: "Server", args: dict) -> dict:
    """The smoke ledger read as coverage (depthdriver.smoke.coverage). Machine
    state, not project state: the game argument only locates the server."""
    from depthdriver.smoke import coverage as smoke_coverage
    from depthdriver.smoke import notes as smoke_notes

    try:
        notes_doc = smoke_notes.load()
    except ValueError as exc:
        # A missing notes file already answered as the empty doc inside
        # load(); a ValueError here means the file is there and damaged.
        # Refuse in plain words — answering over an empty doc would
        # silently erase every flag, the triage signal this read exists
        # to carry.
        raise ValueError(f"the smoke notes file is damaged, so coverage cannot be "
                         f"read from it: {exc}") from None
    cov = smoke_coverage.coverage(notes_doc=notes_doc)
    for row in cov["workflows"] + cov["actions"]:
        row.pop("entry", None)
    # Every row list is windowed with the call's limit/offset; the
    # counts, review standings and flag totals stay whole-report, as
    # verify's counts stay whole beside its page. `total` is the
    # report's row total across the six lists.
    total = 0
    limit = offset = 0
    for key in ("workflows", "actions", "territory", "ops", "commands", "models"):
        page, n, limit, offset = _page(cov[key], args)
        cov[key] = page
        total += n
    cov["total"] = total
    cov["limit"] = limit
    cov["offset"] = offset
    return cov


def _h_generation_report(server: "Server", args: dict) -> dict:
    """The generation accounting read (depthdriver.smoke.genacct) over
    this machine's smoke ledger. Machine state, not project state, like
    smoke_coverage — the game argument only locates the server."""
    from depthdriver.smoke import genacct
    from depthdriver.smoke import ledger as smoke_ledger

    try:
        attempts = smoke_ledger.load_generations()
    except ValueError as exc:
        # As in smoke_coverage: an absent ledger already answered as an
        # empty one inside load(); a ValueError means a damaged ledger.
        # Refuse — the zero-attempt answer over a swallowed error would
        # present a damaged record as an empty window.
        raise ValueError(f"the smoke ledger is damaged, so the generation report "
                         f"cannot be read from it: {exc}") from None
    return genacct.report(attempts, route=args.get("route"),
                          subject=args.get("subject"),
                          since=args.get("since"), until=args.get("until"))


def _h_bench_report(server: "Server", args: dict) -> dict:
    """The latest benchmark batch read as report rows (depthdriver.bench).
    Machine state, not project state, like smoke_coverage — the store lives
    beside this machine's smoke ledger."""
    from depthdriver.bench import report as bench_report
    from depthdriver.bench import store as bench_store

    try:
        doc = bench_store.load()
    except ValueError as exc:
        # As in smoke_coverage: an absent store already answered as the
        # empty doc inside load(); a ValueError means a damaged store.
        # Refuse — the no-batch answer over a swallowed error would
        # present a damaged record as an empty one.
        raise ValueError(f"the benchmark store is damaged, so the report "
                         f"cannot be read from it: {exc}") from None
    batch = bench_store.latest(doc)
    page, total, limit, offset = _page(bench_report.rows(batch), args)
    return {"batch": None if batch is None else {k: batch.get(k) for k in ("id", "at", "machine", "profile", "seeds")},
            "rows": page, "total": total, "limit": limit, "offset": offset}


def _h_smoke_note_resolve(server: "Server", args: dict) -> dict:
    """Resolve one smoke note (depthdriver.smoke.notes): the deliberate
    close-out for a flag a person left. Machine state, not project state,
    like smoke_coverage — the notes live beside this machine's ledger."""
    server._need_write()
    from depthdriver.smoke import notes as smoke_notes

    doc = smoke_notes.load()
    note = smoke_notes.resolve(doc, args["case"], args["note"],
                               resolution=args["resolution"],
                               by=args.get("by") or server.by)
    smoke_notes.save(doc)
    return {"case": args["case"], "note": note,
            "notes": smoke_notes.for_case(doc, args["case"]),
            "flagged": smoke_notes.flagged_count(doc),
            "resolved": smoke_notes.resolved_count(doc)}


def _job_tools() -> list[_Tool]:
    return [
        _Tool("job_start", "Start a run: one action on one subject, the same start the studio page uses. Not for watching a run, use job.",
              _args("cmd", cmd=_str("the action to run, for example generate"),
                     subject=_opt(_str("the subject to run it on")),
                     step=_opt(_str("the step to run it on")),
                     args=_opt(_obj("the action's arguments")),
                     ack_soft=_opt(_bool("say yes to running when something earlier changed"))),
              _h_job_start),
        _Tool("job", "Watch one run: status, stage, progress and new events since a sequence number. Not for starting a run, use job_start; not for listing runs, use jobs.",
              _args("id", id=_str("the job id"),
                     since=_opt(_int("only events after this sequence number"))),
              _h_job),
        _Tool("jobs", "The runs, newest first. Not for watching one run, use job.",
              _args(**_paging({})), _h_jobs),
        _Tool("job_cancel", "Cancel a run: ask a running job to stop. Not for watching a run, use job.",
              _args("id", id=_str("the job id")), _h_job_cancel),
    ]


def _h_job_start(server: "Server", args: dict) -> dict:
    """Start a run through the studio's own start path, so the MCP never holds a second copy of it."""
    server._need_write()
    body = {"cmd": args["cmd"], "subject": args.get("subject"), "step": args.get("step"),
            "args": args.get("args") or {}, "ack_soft": bool(args.get("ack_soft"))}
    try:
        return {"job": server.api.start_job({}, body)}
    except ApiError as exc:
        raise _gate_words(exc) from None


def _h_job(server: "Server", args: dict) -> dict:
    view = server.api.job({"since": str(args.get("since") or 0)}, {}, args["id"])
    return {"job": view}


def _h_jobs(server: "Server", args: dict) -> dict:
    rows = [server.api._asks(r) for r in server.jobs.rows()]
    page, total, limit, offset = _page(rows, args)
    return {"jobs": page, "total": total, "limit": limit, "offset": offset}


def _h_job_cancel(server: "Server", args: dict) -> dict:
    server._need_write()
    return {"job": server.api.cancel_job({}, {}, args["id"])}


def _tune_tools() -> list[_Tool]:
    return [
        _Tool("tune_start", "Start an agent-route tune loop over a subject step's starting picture "
              "(issue #2065): DepthDriver's tune loop — the local route's own run_tune — with you as "
              "its execution layer. The loop owns the discipline: correction plans derived from the "
              "failed checks, the turn limit, the hold when a check goes unjudged (named, never a "
              "pass), and the dd.tune/1 report. It asks you the questions its callables ask: review "
              "this still against the named checklist role, then make this edit with your own tools; "
              "answer each with tune_answer, and read a standing session with tune_status. locked "
              "lines ride every edit prompt exactly as written — the starting prompt's structural "
              "lines (a flat magenta background, say); restate lines are re-stated in every edit "
              "prompt (extremities, say, which drift between states). Needs --write. Not for a local "
              "ComfyUI tune, which runs through the studio; not for one review of one picture, use "
              "the checks tools.",
              _args("type", "id", "step", "image", "role",
                    type=_str("the subject type"), id=_str("the subject id"),
                    step=_str("the subject's step the picture belongs to"),
                    image=_str("the starting picture, a path on this machine — the still the loop tunes"),
                    role=_str("the checklist role to judge against, from the project's style/checks.yaml"),
                    turns=_opt(_int("the turn limit: how many edits the loop may make")),
                    locked=_opt(_strs("lines carried into every edit prompt exactly as written")),
                    restate=_opt(_strs("lines re-stated in every edit prompt, exactly as written")),
                    seed=_opt(_int("the seed the starting picture was made with"))),
              _h_tune_start),
        _Tool("tune_answer", "Answer the standing question of an agent-route tune session: for a "
              "review question, verdict — the review object {failed, checks, unjudged}: the check "
              "ids that fail, one row per judged check ({id, pass, reason}), and under unjudged the "
              "checks you did not judge (an unjudged check holds the loop and is never recorded as "
              "a pass); for an edit question, image — the path of the picture you made. Returns the "
              "next question, or the finished dd.tune/1 report. Needs --write. Not for starting a "
              "session, use tune_start; not for reading one, use tune_status.",
              _args("session",
                    session=_str("the tune session id tune_start returned"),
                    verdict=_opt(_obj("the review verdict object, for a review question")),
                    image=_opt(_str("the edited picture's path, for an edit question"))),
              _h_tune_answer),
        _Tool("tune_status", "One agent-route tune session as it stands: the question it waits on "
              "(its kind, the picture, and for a review the role's checks with their fail_if "
              "wording; for an edit the edit prompt and the target path), or its finished dd.tune/1 "
              "report. Read-only. Not for answering the question, use tune_answer.",
              _args("session", session=_str("the tune session id tune_start returned")),
              _h_tune_status),
    ]


def _tune_dir(server: "Server", session_id: str) -> Path:
    if (not session_id or session_id in (".", "..")
            or any(c in session_id for c in "/\\")):
        raise ValueError(f"no tune session {session_id!r}")
    return server.backend.layout.wip / "tune-agent" / session_id


def _h_tune_start(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.drivers import agent_tune

    store = server.backend.store
    doc = store.load(args["id"])
    if doc.get("type") != args["type"]:
        raise ValueError(f"{args['id']} is a {doc.get('type')}, not a {args['type']}")
    stamp = uuid.uuid4().hex[:12]
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in f"{args['id']}-{args['step']}")
    session_id = f"{safe}-{stamp}"
    dest = _tune_dir(server, session_id)
    view = agent_tune.start(dest, store.game.checks, args["image"], args["role"],
                            turns=args.get("turns") or agent_tune.tune_mod.DEFAULT_TURNS,
                            locked=args.get("locked"), restate=args.get("restate"),
                            seed=args.get("seed"))
    return {"session": session_id, "dest": str(dest), **view}


def _h_tune_answer(server: "Server", args: dict) -> dict:
    server._need_write()
    from depthdriver.drivers import agent_tune

    dest = _tune_dir(server, args["session"])
    view = agent_tune.answer(dest, server.backend.store.game.checks,
                             verdict=args.get("verdict"), image=args.get("image"))
    return {"session": args["session"], "dest": str(dest), **view}


def _h_tune_status(server: "Server", args: dict) -> dict:
    from depthdriver.drivers import agent_tune

    dest = _tune_dir(server, args["session"])
    return {"session": args["session"], "dest": str(dest), **agent_tune.status(dest)}


def _generate_tools() -> list[_Tool]:
    return [
        _Tool("generate_start", "Start one subject step's generation run on a registered "
              "execution backend (issue #1808): the run is planned by the one composer and "
              "executed by the backend the project declares in its [generation] section, or "
              "the one backend names — comfyui (the local ComfyUI route) or agent (your "
              "own image/video tools: the run waits as a job while you generate from its "
              "step request and answer with generate_answer). On the agent route the "
              "run is owned by a worker process whose lifetime is the run's, not this "
              "session's (issue #2720): the session that starts it may end and the run "
              "stands, to be read back with generate_status or the jobs family from "
              "any session. The run is a job of record "
              "in the same registry the jobs family reads, and when it lands its artifacts "
              "are registered on the subject's record with the step record (route, tool, "
              "sha256, references used, prompt, cost). A step the declared backend cannot "
              "satisfy — a capability it does not hold — fails the job at planning time "
              "with the refusal in plain words. Needs --write. Not for the composed packet "
              "alone, use prompt; not for a studio action, use job_start; not for the "
              "tune loop, use tune_start.",
              _args("type", "id", "step", "kind",
                    type=_str("the subject type"), id=_str("the subject id"),
                    step=_str("the subject's step to generate for"),
                    kind=_str("the workflow kind: still, edit, video, audio, ..."),
                    backend=_opt(_str("the backend to run on: comfyui or agent; "
                                      "default the project's [generation] declaration")),
                    workflow=_opt(_str("a catalog workflow id to run instead of the pick")),
                    prompt=_opt(_str("replace the recipe prompt (the style lock still applies)")),
                    negative=_opt(_str("replace the recipe avoid-list")),
                    adjust=_opt(_str("extra words after the recipe")),
                    seed=_opt(_int("the run's seed")),
                    size=_opt(_str("the output size as 512 or 512x768")),
                    image=_opt(_strs("input pictures, in order, for edit and video runs")),
                    pick=_opt(_strs("references from the subject's pool to feed this run, by record path, file name or a tag entries carry")),
                    drop=_opt(_strs("references to leave out of this run, by record path, file name or a tag entries carry")),
                    exclude=_opt(_strs("stream names to leave out of the subject this run reads")),
                    panel=_opt(_str("the panel row this run makes, on a step that makes one picture per panel row (a story scene's panels step): the run is planned from that row — its words, its cast's lent pictures — and its step request names the row"))),
              _h_generate_start),
        _Tool("generate_answer", "Answer a standing agent-route generation run: the "
              "artifact files you made with your own tools from the run's step request, "
              "the tool you used, and the cost when your route carries one. When the "
              "run's request names a panel row (a panels step's run), name that panel "
              "back: the artifact is filed against that panel row, and an answer "
              "naming a different panel is refused in plain words. The waiting "
              "job files the artifacts and writes the step record itself (its sha256 is "
              "computed at filing, never reported). An answer naming a file that is not "
              "of the family the step makes is refused in plain words and the run keeps "
              "waiting. If your tools refused the request — a safety check or any "
              "refusal on your side — answer the refusal instead (issue #2715): "
              "refusal_kind and refusal_message, the kind in your route's own "
              "vocabulary and the refusal's own words; the run ends with the refusal "
              "standing as the panel's state. Needs --write. Not for reading the run, "
              "use generate_status; not for answering a tune session, use tune_answer.",
              _args("job",
                    job=_str("the job id generate_start returned"),
                    files=_opt(_strs("the artifact files you made, one per output")),
                    tool=_opt(_str("the tool that made them; the project's declaration is the fallback")),
                    cost=_opt(_str("what the run cost, in your route's own terms")),
                    panel=_opt(_str("the panel row this answer is for, when the run's step request names one (a panels step's run): the artifact files against that row")),
                    refusal_kind=_opt(_str("answer a refusal instead of artifacts: the refusal's error kind, in your route's own vocabulary (issue #2715)")),
                    refusal_message=_opt(_str("the refusal's own message, with refusal_kind"))),
              _h_generate_answer),
        _Tool("generate_status", "One generation run as it stands: its job, and — while "
              "an agent-route run waits — the step request it waits on (the composed "
              "prompt, the references with their roles, the output spec) and the session "
              "folder it waits in. Read-only. Not for answering the request, use "
              "generate_answer; not for every run, use jobs.",
              _args("job", job=_str("the job id generate_start returned")),
              _h_generate_status),
    ]


def _generate_view(server: "Server", job) -> dict:
    """A generate job as its surfaces show it: the job's own view, plus
    the standing step request while an agent-route run waits on one."""
    from depthdriver.drivers import execute

    view = {"job": job.view()}
    request = None
    for event in job.events:
        if event.get("kind") == "request":
            request = event.get("request")
    if request is not None and job.status in ("queued", "running"):
        view["request"] = request
        view["session"] = str(execute.session_dir(server.backend.store.game, job.id))
    return view


def _h_generate_start(server: "Server", args: dict) -> dict:
    server._need_write()
    from pathlib import Path

    from depthdriver.config.host import load_host
    from depthdriver.drivers import backends, execute

    store = server.backend.store
    doc = store.load(args["id"])
    if doc.get("type") != args["type"]:
        raise ValueError(f"{args['id']} is a {doc.get('type')}, not a {args['type']}")
    data = ((doc.get("sections") or {}).get(args["step"]) or {}).get("data")
    fields = data if isinstance(data, dict) else {}
    size = None
    if args.get("size"):
        w, _, h = str(args["size"]).lower().partition("x")
        try:
            size = (int(w), int(h or w))
        except ValueError:
            raise ValueError(f"size {args['size']!r} is not a size: write it as 1280x720") from None
    plan_kw = dict(
        type_id=args["type"], step=args["step"], subject=args["id"], fields=fields,
        images=[Path(p) for p in args.get("image") or []], seed=args.get("seed"),
        workflow=args.get("workflow"), adjust=args.get("adjust") or "",
        prompt=args.get("prompt"), negative=args.get("negative"), size=size,
        host=load_host(), pick=args.get("pick") or None, drop=args.get("drop") or None,
        exclude_streams=args.get("exclude") or None, panel=args.get("panel"))
    backend = backends.for_game(store.game, args.get("backend"))
    if backend.id == backends.AgentBackend.id and not server.backend.simulated:
        # The agent route's run waits on the caller's own tools, and
        # the wait is the job's whole life: started in this process it
        # would die with the session (issue #2720). The run is handed
        # to a worker whose lifetime is the job's; practice mode keeps
        # the in-process shape, as it does for every job.
        from depthdriver.drivers import agentrun

        starter = server.run_starter or agentrun.start_detached
        job = starter(server, kind=args["kind"],
                      backend_name=args.get("backend"), plan_kw=plan_kw)
    else:
        job = execute.start_run(
            store.game, store, args["kind"], backend_name=args.get("backend"),
            registry=server.jobs, **plan_kw)
    return _generate_view(server, job)


def _h_generate_answer(server: "Server", args: dict) -> dict:
    server._need_write()
    from pathlib import Path

    from depthdriver.drivers import backends, execute

    job = server.jobs.get(args["job"])
    if job is None or job.cmd != "generate":
        raise ValueError(f"no generation run {args['job']!r}")
    session = execute.session_dir(server.backend.store.game, job.id)
    if args.get("refusal_kind"):
        backends.refuse_answer(session, kind=args["refusal_kind"],
                               message=args.get("refusal_message") or "",
                               panel=args.get("panel"))
    elif args.get("files"):
        backends.write_answer(session, [Path(f) for f in args["files"]],
                              tool=args.get("tool"), cost=args.get("cost"),
                              panel=args.get("panel"))
    else:
        raise ValueError("the answer names nothing: give files per artifact "
                         "you made, or refusal_kind and refusal_message when "
                         "your tools declined the request")
    return _generate_view(server, job)


def _h_generate_status(server: "Server", args: dict) -> dict:
    job = server.jobs.get(args["job"])
    if job is None or job.cmd != "generate":
        raise ValueError(f"no generation run {args['job']!r}")
    return _generate_view(server, job)


def _status_tools() -> list[_Tool]:
    return [
        _Tool("status", "The project's existing Working / Broken marks and notes, with counts by state. Not for leaving a mark, use mark; not for pending checks, use verify.",
              _args(scope=_opt({"type": "string", "enum": list(status_mod.SCOPES),
                                "description": "only marks in this scope"}),
                    **_paging({})),
              _h_status),
        _Tool("mark", "Mark one workflow, action, step, kind or instance working or broken, with an optional note. Not for listing the marks that already exist, use status; not for deleting a note, use mark_note_delete.",
              _args("scope", "key", "state",
                     scope={"type": "string", "enum": list(status_mod.SCOPES),
                            "description": "what the mark is on"},
                     key=_str("the workflow id, the action key (type/step/action), the step key (type/step), the kind id or the instance key (type/step)"),
                     state={"type": "string", "enum": list(status_mod.STORED_STATES),
                            "description": "the mark to leave"},
                     note=_opt(_str("a note to leave with the mark")),
                     by=_opt(_str("who marked it"))),
              _h_mark),
        _Tool("mark_note_delete", "Delete one note from a mark, by its position in the note list. Not for leaving a mark, use mark.",
              _args("scope", "key", "index",
                     scope={"type": "string", "enum": list(status_mod.SCOPES),
                            "description": "what the mark is on"},
                     key=_str("the workflow id, the action key, the step key, the kind id or the instance key"),
                     index=_int("which note to delete, counting from 0")),
              _h_mark_note_delete),
        _Tool("verify", "The pending Verify checks: what nobody has marked Working or Broken yet. Not for validating the whole project, use check; not for the marks that already exist, use status.",
              _args(**_paging({})), _h_verify),
    ]


def _h_status(server: "Server", args: dict) -> dict:
    marks = server.backend.marks()
    counts = {"working": 0, "broken": 0, "notes": 0}
    for scope_rows in marks.values():
        if not isinstance(scope_rows, dict):
            continue
        for row in scope_rows.values():
            if row.get("state") == "working":
                counts["working"] += 1
            elif row.get("state") == "broken":
                counts["broken"] += 1
            counts["notes"] += len(row.get("notes") or [])
    scope = args.get("scope")
    # The marks are windowed as one flat sequence — scopes in the
    # marks file's own order, keys in each scope's order — and the
    # page is folded back into the marks shape; the counts stay
    # whole-game, as the doc's row states.
    flat = []
    for sc, scope_rows in marks.items():
        if scope and sc != scope:
            continue
        if not isinstance(scope_rows, dict):
            continue
        for key, row in scope_rows.items():
            flat.append((sc, key, row))
    page, total, limit, offset = _page(flat, args)
    windowed: dict = {scope: {}} if scope else {}
    if not scope and "schema" in marks:
        windowed["schema"] = marks["schema"]
    for sc, key, row in page:
        windowed.setdefault(sc, {})[key] = row
    return {"marks": windowed, "counts": counts,
            "total": total, "limit": limit, "offset": offset}


def _h_mark(server: "Server", args: dict) -> dict:
    server._need_write()
    row = server.backend.set_mark({"scope": args["scope"], "key": args["key"], "state": args["state"],
                                  "note": args.get("note"), "by": args.get("by") or server.by})
    return {"scope": args["scope"], "key": args["key"], "row": row["row"]}


def _h_mark_note_delete(server: "Server", args: dict) -> dict:
    server._need_write()
    row = server.backend.delete_note({"scope": args["scope"], "key": args["key"], "index": args["index"]})
    return {"scope": args["scope"], "key": args["key"], "row": row["row"]}


def _h_verify(server: "Server", args: dict) -> dict:
    result = server.backend.verify()
    page, pending_total, limit, offset = _page(result["pending"], args)
    return {"checked": result["checked"], "total": result["total"], "pending": page,
            "plan": result["plan"], "new_reports": result["new_reports"],
            "pending_total": pending_total, "limit": limit, "offset": offset}


def _feedback_tools() -> list[_Tool]:
    return [
        _Tool("feedback", "The feedback reports, newest first. Not for filing a report, use feedback_report.",
              _args(state=_opt({"type": "string", "enum": ["new", "seen"],
                                "description": "only reports in this state"}),
                     kind=_opt({"type": "string", "enum": ["Gap", "Bug", "Feedback", "Checker miss"],
                                "description": "only reports of this kind"}),
                     **_paging({})),
              _h_feedback),
        _Tool("feedback_report", "File one feedback report: what is wrong, and where. Not for listing reports, use feedback; not for marking a report seen, use feedback_seen.",
              _args("kind", "words",
                     kind={"type": "string", "enum": ["Gap", "Bug", "Feedback", "Checker miss"],
                           "description": "what kind of report this is"},
                     words=_str("what is wrong (required, under 2000 characters)"),
                     trait=_opt(_str("for a checker miss: which checklist trait the checker got wrong, "
                                     "in plain words, or \"not listed\" when the checklist does not list it")),
                     checker_said=_opt(_str("for a checker miss: what the checker said about that trait")),
                     layer=_opt(_str("for a checker miss: the owning layer the fix belongs in, in plain words")),
                     fix=_opt(_str("for a checker miss: the fix, in plain words")),
                     reverified=_opt(_bool("for a checker miss: whether it was checked again after the fix")),
                     location=_opt(_obj("where in the studio: route, view, subject_id, subject_type, "
                                        "step_id, action, job_id, image")),
                     by=_opt(_str("who filed it"))),
              _h_feedback_report),
        _Tool("feedback_seen", "Mark one feedback report seen. Not for filing a report, use feedback_report.",
              _args("id", id=_str("the report id"), by=_opt(_str("who saw it"))),
              _h_feedback_seen),
    ]


def _h_feedback(server: "Server", args: dict) -> dict:
    reports = server.backend.feedback_list()
    if args.get("state"):
        reports = [r for r in reports if r.get("state") == args["state"]]
    if args.get("kind"):
        kind = _FEEDBACK_KIND_IDS.get(args["kind"], args["kind"])
        reports = [r for r in reports if r.get("kind") == kind]
    page, total, limit, offset = _page(reports, args)
    return {"reports": page, "new": server.backend.feedback_new_count(),
            "total": total, "limit": limit, "offset": offset}


def _h_feedback_report(server: "Server", args: dict) -> dict:
    server._need_write()
    body = {"kind": _FEEDBACK_KIND_IDS[args["kind"]], "words": args["words"],
            "trait": args.get("trait"), "checker_said": args.get("checker_said"),
            "layer": args.get("layer"), "fix": args.get("fix"), "reverified": args.get("reverified"),
            "location": args.get("location") or {}, "by": args.get("by") or server.by}
    return server.backend.file_feedback(body)


def _h_feedback_seen(server: "Server", args: dict) -> dict:
    server._need_write()
    return server.backend.feedback_seen(args["id"], {"by": args.get("by") or server.by})


# ---- the server's substrate (issue #844) --------------------------------------

def _checkout_head() -> str | None:
    """The HEAD commit of the git checkout the running code came from,
    read through the smoke watcher's probe (imported here, not at module
    level: the smoke package is heavy, and the coverage report reads the
    same probe the same way). None when that cannot be read — the code
    was installed rather than checked out, git is missing, the read
    failed. None is honest ignorance, never a match."""
    from depthdriver.smoke.watch import checkout_head
    return checkout_head()


def _checkout_state(at: str | None = None) -> dict | None:
    """The full state of the checkout the running code came from —
    branch, dirt, distance from origin/main — read through the same
    smoke-watcher probe family as the stamp (imported here for the
    same reason). The distance is measured from `at` — the caller's
    loaded stamp — when one is given, so it prices the code the
    caller serves, not the checkout's HEAD (issue #1719). None when
    the checkout cannot be read at all."""
    from depthdriver.smoke.watch import checkout_state
    return checkout_state(at=at)


def _server_tools() -> list[_Tool]:
    return [
        _Tool("server_info", "What this server itself is: the DepthDriver version, the checkout its code loaded from, the branch that checkout stands on, whether it has uncommitted changes, how far the code it serves stands behind or ahead of origin/main, the interpreter it runs under, and whether that checkout has moved since the server started. Not for the project's status, use status; not for the project's data, use find or get.",
              _args(),
              _h_server_info),
        _Tool("orient", "The map of this server's tools: the families they fall into, how many operations each family holds, what each family is for, and every operation's name — composed from the live registry, so it cannot drift from the tools actually served. Call it first when the surface is new to you. With family, that family's operations with their full descriptions; with family and operation, that operation's full description and input schema. Not for the project's data, use find; not for what this server is, use server_info.",
              _args(family=_opt(_str("only this family (its root tool's name), for example subjects or img")),
                    operation=_opt(_str("only this operation of the family, for example get"))),
              _h_orient),
    ]


def _h_orient(server: "Server", args: dict) -> dict:
    return server.orientation(args.get("family"), args.get("operation"))


def _h_server_info(server: "Server", args: dict) -> dict:
    return server.substrate()


# The tool families (issue #1210): the surface is large, and a cold
# caller had no cheap way to learn what families of tools exist before
# enumerating everything — so callers hand-rolled operations the
# server already provides (the imaging suite went unfound for a full
# production round). The families are the builders' own grouping,
# recorded as the tools register, and both orientation surfaces — the
# orient tool and the initialize instructions — compose from this
# table and the live registry, so the map cannot drift from the
# territory. Since issue #563 each family is also one root tool: the
# families are the served surface's shape, not just its map.
_FAMILIES = (
    ("subjects", _data_tools,
     "Subject records and their references: find, read, create and edit "
     "the project's subjects, their facets, links and reference pictures."),
    ("catalog", _catalog_tools,
     "The catalogs: step actions, saved workflows, subject types, "
     "bricks and art style packs."),
    ("build", _build_tools,
     "Building: run a subject's build steps, and read the roadmap."),
    ("checks", _check_tools,
     "Validation and proof: check a subject or the project, smoke "
     "coverage, generation and bench reports."),
    ("jobs", _job_tools,
     "Long-running jobs: start, watch and cancel the studio's jobs."),
    ("tune", _tune_tools,
     "Tuning: the review/edit loop over a subject step's picture, run "
     "with the agent as its execution layer."),
    ("generate", _generate_tools,
     "Generation: one subject step's run on a registered execution "
     "backend — the local ComfyUI route, or the agent's own tools "
     "standing in for it (issue #1808)."),
    ("status", _status_tools,
     "Marks and verification state: the project's status, its marks and "
     "the verify reads."),
    ("feedback", _feedback_tools,
     "The feedback ledger: record and read what play and review found."),
    ("server", _server_tools,
     "The server itself: what it is, what code it loaded from, and "
     "the map of its tools."),
)

_IMAGING_PURPOSE = (
    "Image files, worked directly: split, snap, key, stack, trim and "
    "measure pictures and sheets. Check here before hand-rolling an "
    "image operation in another tool — the operation is probably "
    "already one of these.")


# ---- the server --------------------------------------------------------------

def _tool_answer(result: object) -> dict:
    """One tool's answer: the JSON text every client can read, and the same
    object as structuredContent when the result is an object (issue #1217).

    The text block stays, so a client that only reads text is unchanged.
    A refusal is a sentence, not an object, and does not come through here.
    """
    answer = {"content": [{"type": "text", "text": json.dumps(result)}]}
    if isinstance(result, dict):
        answer["structuredContent"] = result
    return answer


class Server:
    """One MCP session on one project: the tools, the read-only gate, the protocol."""

    def __init__(self, backend: Backend, write: bool = False, by: str | None = None,
                 stamp=None, state=None, run_starter=None) -> None:
        self.backend = backend
        self.write = bool(write)
        self.by = by
        # The starter an agent-route generate_start hands its run to
        # (issue #2720): production leaves it None and the run is
        # detached to a worker process whose lifetime is the job's
        # (depthdriver.drivers.agentrun). `run_starter` is the tests'
        # seam, a callable with agentrun.start_detached's shape that
        # starts the run in this process instead.
        # The substrate this process serves from (issue #844): the checkout
        # stamp of the code it loaded, captured once here. A resident server
        # never reloads its code, so the stamp is a fact about the process,
        # not about the checkout, which may move under it. `stamp` is the
        # tests' seam, a callable like the watcher's own; production leaves
        # it None and the probe reads git.
        self.run_starter = run_starter
        self._stamp = stamp if stamp is not None else _checkout_head
        self.loaded_stamp: str | None = self._stamp()
        # The checkout's currency (issue #1116): the same seam shape for
        # the state probe — branch, dirt, distance from origin/main. It
        # is read per substrate() call, never captured, but the probe
        # is told this server's loaded stamp and measures the distance
        # from it (issue #1719): currency is a fact about the code the
        # process serves, so a checkout fast-forwarded under a resident
        # server — HEAD standing at origin/main while the process runs
        # the old code — must not read as the served code being current.
        self._state = state if state is not None else _checkout_state
        # The job lifecycle is the studio's own: the same registry file the studio
        # server keeps, and the same Api that starts, watches and cancels its jobs.
        self.jobs = Registry(backend.layout.wip / "_studio" / "jobs.json")
        self._api: Api | None = None
        # The served surface is the root tools (issue #563): one per
        # family, each dispatching to its family's operations. The
        # operations stay registered per family (issue #1210), recorded
        # as they compose so orientation() can serve the map — and any
        # operation's full documentation — from the live registry.
        self._tools: dict[str, _Tool] = {}
        self._ops: dict[str, dict[str, _Tool]] = {}
        self._families: list[dict] = []
        for family, purpose, ops in _family_ops():
            self._families.append({"family": family, "purpose": purpose,
                                   "tools": list(ops)})
            self._ops[family] = ops
            self._tools[family] = _make_root_tool(family, purpose, ops)

    @property
    def api(self) -> Api:
        """The studio Api, built on first use: only the job tools need
        it, and building it at startup made every spawn — most of them
        one-shot reads — pay for the whole job surface before its
        first answer (issue #1214). Its substrate stamp is this
        server's own loaded stamp, handed in through its seam: the
        stamp is one fact about the process, captured once at start,
        however late the Api itself is built."""
        if self._api is None:
            self._api = Api(self.backend, self.jobs,
                            substrate=Substrate(stamp=lambda: self.loaded_stamp))
        return self._api

    def _need_write(self) -> None:
        if not self.write:
            raise ValueError(READ_ONLY_MESSAGE)

    def substrate(self) -> dict:
        """What this server is (issue #844): the stamp it loaded from,
        captured at startup; the checkout as it stands now; and whether
        the two differ — a checkout that moved under a resident server
        leaves it serving the old code's surface, and this read names
        that instead of letting the old surface pass as current. The
        account comes as data and in plain words. Either stamp
        unreadable is honest ignorance, never a match and never a move.

        The checkout's currency rides along (issue #1116): the branch
        it stands on or its detached state, its uncommitted changes,
        and its distance from the origin/main ref the checkout itself
        records — a checkout lagging origin serves an old surface
        without having moved at all, and that lag is named here, with
        its count, instead of surfacing later as tools silently
        missing. The probe never fetches, so the comparison is as
        fresh as the last fetch; no recorded ref is an unknown
        distance, never a zero. The distance is measured from the
        loaded stamp, not the checkout's HEAD (issue #1719): after a
        fast-forward the HEAD stands at origin/main, and a currency
        read from it would call the old code this process still
        serves current — the data fields must price the served code,
        the way the words already price the move. A distance that
        could not be read is unknown in the data and in the words,
        never a match."""
        now = self._stamp()
        loaded = self.loaded_stamp
        moved = loaded is not None and now is not None and now != loaded
        if loaded is None:
            words = ("This server's code did not come from a readable checkout "
                     "(installed, or git could not be read), so it cannot name "
                     "its checkout or notice the checkout moving.")
        elif now is None:
            words = (f"This server runs code loaded from checkout {loaded[:12]}, "
                     "but the checkout cannot be read right now, so it cannot "
                     "tell whether the checkout has moved since it started.")
        elif moved:
            words = (f"This server runs code loaded from checkout {loaded[:12]}, "
                     f"but the checkout has moved to {now[:12]} since it started, "
                     "and a running process cannot pick up new code: its answers "
                     "still come from the old code. Restart the server to serve "
                     "the current code.")
        else:
            words = (f"This server runs code loaded from checkout {loaded[:12]}, "
                     "and the checkout still stands there.")
        state = self._state(loaded)
        branch = detached = dirty = changed = None
        origin_main = behind = ahead = current = None
        if state is not None:
            branch, detached = state["branch"], state["detached"]
            dirty, changed = state["dirty"], state["changed"]
            origin_main, behind, ahead = (state["origin_main"],
                                          state["behind"], state["ahead"])
            if behind is not None and ahead is not None:
                current = behind == 0 and ahead == 0
            extra = []
            if origin_main is None:
                extra.append("It cannot compare the checkout with origin: "
                             "no origin/main ref is recorded in this "
                             "checkout, and the server does not fetch, so "
                             "whether its code is current is unknown.")
            elif behind is None or ahead is None:
                extra.append("It cannot read the served code's distance "
                             "from origin/main: the comparison could not "
                             "be completed, so whether its code is "
                             "current is unknown.")
            elif behind:
                extra.append(f"The code this server serves stands {behind} "
                             f"{'commit' if behind == 1 else 'commits'} "
                             "behind origin/main (as recorded at the last "
                             "fetch), so the newest tools and fixes may "
                             "be missing from it; update the checkout and "
                             "restart the server to serve current code.")
            elif ahead:
                extra.append(f"The code this server serves stands {ahead} "
                             f"{'commit' if ahead == 1 else 'commits'} "
                             "ahead of origin/main (as recorded at the "
                             "last fetch) — work that is not on main yet.")
            else:
                extra.append("The code this server serves matches "
                             "origin/main as recorded at the last fetch.")
            if detached:
                extra.append("The checkout stands on no branch "
                             "(a detached HEAD).")
            elif branch is not None:
                extra.append(f"The checkout stands on branch {branch}.")
            if dirty:
                extra.append(f"The checkout has {changed} uncommitted "
                             f"{'change' if changed == 1 else 'changes'}, "
                             "so the code on disk is not exactly the "
                             "named commit.")
            words = words + " " + " ".join(extra)
        return {"server": "depthdriver", "version": __version__,
                "checkout": loaded, "checkout_now": now, "moved": moved,
                "branch": branch, "detached": detached, "dirty": dirty,
                "changed": changed, "origin_main": origin_main,
                "behind": behind, "ahead": ahead, "current": current,
                "interpreter": sys.executable, "write": self.write,
                "words": words}

    def orientation(self, family: str | None = None, operation: str | None = None) -> dict:
        """The map of this server's tools (issue #1210), and — since the
        surface consolidated into root tools (issue #563) — the
        per-operation documentation the flat tools/list used to carry:
        with a family, that family's operations with their full
        descriptions; with a family and an operation, that operation's
        full description and input schema. Everything is composed from
        the live registry at the moment of the call, so the map is the
        territory as served, never a written list gone stale. The
        words carry the two things a cold caller cannot guess: that
        reading a subject starts with find (get needs the exact type,
        and the type taxonomy is the store's, not the caller's), and
        that the imaging family already does the sheet work callers
        kept hand-rolling."""
        if family is not None:
            entry = next((fam for fam in self._families if fam["family"] == family), None)
            if entry is None:
                raise ValueError(f"no family {family!r} — the families are: "
                                 + ", ".join(fam["family"] for fam in self._families))
            ops = self._ops[family]
            if operation is None:
                return {"family": family, "purpose": entry["purpose"],
                        "operations": [{"name": name, "description": tool.description}
                                       for name, tool in ops.items()],
                        "words": (f"The {family} root tool holds {len(ops)} operations. "
                                  f"Call it as tools/call with name {family!r}, op set to "
                                  "the operation's name and the operation's own arguments "
                                  "beside it; call orient with family and operation for "
                                  "one operation's full description and input schema.")}
            tool = ops.get(operation)
            if tool is None:
                raise ValueError(f"the {family} root has no operation {operation!r} — "
                                 f"its operations are: {', '.join(ops)}")
            return {"family": family, "op": operation, "description": tool.description,
                    "inputSchema": tool.schema,
                    "words": (f"Call it as tools/call with name {family!r}, op set to "
                              f"{operation!r} and the arguments its schema names beside it.")}
        if operation is not None:
            raise ValueError("an operation is named with its family: "
                             "call orient with family and operation")
        families = [{"family": fam["family"], "purpose": fam["purpose"],
                     "count": len(fam["tools"]), "tools": list(fam["tools"])}
                    for fam in self._families]
        total = sum(fam["count"] for fam in families)
        listing = "; ".join(f"{fam['family']} ({fam['count']})" for fam in families)
        words = (f"This server holds {total} operations under {len(families)} root "
                 f"tools, one per family: {listing}. Call a root tool with op set "
                 "to the operation's name and the operation's own arguments beside "
                 "it. To read a subject, call the subjects root's find operation "
                 "first: find returns the subject's type and id, and get needs "
                 "that exact type — a get under the wrong type is refused and "
                 "names the right one, but the round trip is the expensive unit, "
                 "so find first. Before hand-rolling an image operation, check "
                 "the img root: splitting, snapping, keying, stacking and "
                 "trimming sheets are already operations there.")
        return {"families": families, "total": total, "words": words}

    def _instructions(self) -> str:
        """The initialize answer's orientation (issue #1210): the same
        map as orientation(), compressed to the handshake — family
        names and counts, the find-first rule, and the imaging
        pointer — so a caller's first exchange buys the map instead
        of the territory."""
        listing = "; ".join(f"{fam['family']} ({len(fam['tools'])})"
                            for fam in self._families)
        total = sum(len(fam["tools"]) for fam in self._families)
        return (f"DepthDriver's tools: {len(self._families)} root tools holding "
                f"{total} operations — {listing}. Call a root tool with op set "
                "to the operation's name and its own arguments beside it. Call "
                "the server root's orient operation for what each family is "
                "for, every operation's name, or one operation's schema. To "
                "read a subject, use the subjects root's find operation first "
                "to learn its type and id; get needs the exact type. Before "
                "hand-rolling an image operation, check the img root.")

    def _error(self, mid: object, code: int, message: str) -> str:
        return json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}})

    def _call(self, method: str, params: object) -> object:
        """One request's result (raises _ParamsError for argument problems)."""
        if method == "initialize":
            return {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                    "serverInfo": {"name": "depthdriver", "version": __version__},
                    "instructions": self._instructions()}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [{"name": t.name, "description": t.description, "inputSchema": t.schema}
                            for t in self._tools.values()]}
        if method == "tools/call":
            return self._call_tool(params)
        raise _UnknownMethod(f"no such method {method!r}")

    def _call_tool(self, params: object) -> dict:
        if not isinstance(params, dict):
            raise _ParamsError("tools/call needs an object with name and arguments")
        name = params.get("name")
        if not isinstance(name, str):
            raise _ParamsError("tools/call needs a tool name")
        tool = self._tools.get(name)
        if tool is None:
            raise _ParamsError(f"no tool {name!r} — the tools are the root tools "
                               f"({', '.join(self._tools)}); call one with op set to "
                               "the operation's name (the server root's orient "
                               "operation maps them)")
        arguments = params.get("arguments") or {}
        _validate(tool.schema, arguments)
        try:
            result = tool.handler(self, arguments)
        except _ParamsError:
            raise
        except (ApiError, ValueError, OSError, KeyError) as exc:
            return {"content": [{"type": "text", "text": _plain(exc)}], "isError": True}
        except Exception as exc:  # keep the server alive; the traceback goes to stderr
            traceback.print_exc()
            return {"content": [{"type": "text", "text": _plain(exc)}], "isError": True}
        return _tool_answer(result)

    def handle(self, line: str) -> str | None:
        """One input line: the response line, or None for a notification.

        Every request is answered, whatever is wrong with it: a call that
        cannot be answered must come back as an error, never as silence —
        an agent left waiting on a dead session cannot tell a hung call
        from a slow one (issue #732)."""
        try:
            msg = json.loads(line)
        except (ValueError, RecursionError):
            return self._error(None, -32700, "not JSON: send one JSON message per line")
        if not isinstance(msg, dict):
            return self._error(None, -32600, "a message must be an object")
        method = msg.get("method")
        if not isinstance(method, str):
            return self._error(msg.get("id"), -32600, "a message needs a method")
        mid = msg.get("id")
        if mid is None:
            return None  # a notification: no answer
        try:
            result = self._call(method, msg.get("params") or {})
            return json.dumps({"jsonrpc": "2.0", "id": mid, "result": result})
        except _UnknownMethod as exc:
            return self._error(mid, -32601, str(exc))
        except _ParamsError as exc:
            return self._error(mid, -32602, str(exc))
        except Exception as exc:  # one bad call must never take the session down
            traceback.print_exc()
            return self._error(mid, -32603, f"the server could not answer that call: {_plain(exc)}")


def serve(backend: Backend, write: bool = False, by: str | None = None,
          inp=None, out=None, err=None, stamp=None, state=None) -> int:
    """Run the server on the given streams (standard input/output by default)."""
    server = Server(backend, write=write, by=by, stamp=stamp, state=state)
    inp = sys.stdin if inp is None else inp
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    # The startup announcement (issue #844): the substrate this process
    # loaded, said on standard error — never the protocol stream — so a
    # resident server's log names what it is from its first line. The
    # checkout's currency rides in the same line (issue #1116): a
    # server that starts already lagging origin says so here, where
    # its log is read, not only when someone thinks to ask. The line is
    # composed and printed by announce() below, on its own thread
    # (issue #1214).
    loaded = server.loaded_stamp
    where = f"checkout {loaded[:12]}" if loaded else "code with no readable checkout"

    def announce() -> None:
        # The currency half of the line costs a full checkout-state
        # probe (half a dozen git reads), so it runs on its own thread
        # while the request loop serves: a one-shot spawn's caller
        # never waits on it, and a resident server's log still carries
        # the line from startup (issue #1214). A probe that fails
        # outright loses only the currency note, never the line.
        try:
            standing = server._state(server.loaded_stamp)
        except Exception:
            standing = None
        note = ""
        if standing is not None:
            bits = []
            if standing["detached"]:
                bits.append("detached HEAD")
            elif standing["branch"]:
                bits.append(f"branch {standing['branch']}")
            if standing["behind"]:
                bits.append(f"{standing['behind']} behind origin/main")
            if standing["dirty"]:
                bits.append("uncommitted changes")
            if bits:
                note = " (" + ", ".join(bits) + ")"
        print(f"dd mcp: DepthDriver {__version__} from {where}{note} "
              f"(interpreter {sys.executable}), "
              f"{'writes on' if write else 'read-only'}.",
              file=err, flush=True)

    announcer = threading.Thread(target=announce, daemon=True)
    announcer.start()
    for line in inp:
        if not line.strip():
            continue
        try:
            response = server.handle(line)
        except Exception:  # handle() answers its own errors; this is the last resort
            traceback.print_exc()
            continue
        if response is not None:
            out.write(response + "\n")
            out.flush()
    announcer.join()
    return 0


def serve_refusal(message: str, inp=None, out=None) -> int:
    """Answer every request with the one refusal, until the stream ends.

    The startup-refusal shape (issue #2061): the server could not start
    on its directory at all, so no Server exists to answer — but a
    caller on the protocol stream is still owed the reason in band,
    never the silence of a closed stream (the #732 rule, applied before
    the first request). Every request gets the same JSON-RPC error
    carrying the diagnosis; a notification, which is owed no answer,
    gets none. Returns how many requests were answered.
    """
    inp = sys.stdin if inp is None else inp
    out = sys.stdout if out is None else out
    answered = 0
    for line in inp:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except (ValueError, RecursionError):
            out.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {
                "code": -32700, "message": "not JSON: send one JSON message per line"}}) + "\n")
            out.flush()
            continue
        if not isinstance(msg, dict) or msg.get("id") is None:
            continue  # a notification: no answer is owed
        out.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {
            "code": -32000, "message": message}}) + "\n")
        out.flush()
        answered += 1
    return answered
