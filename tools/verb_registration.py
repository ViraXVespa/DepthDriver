#!/usr/bin/env python3
"""Keep the three data-verb registrations in agreement (issue #922).

Every data verb is hand-registered three times: the `dd data` argparse
tree (depthdriver/data/cli.py), the MCP server's `_data_tools` list
(depthdriver/mcp/server.py), and the studio's `/data` routes
(depthdriver/studio/api.py's `Api.routes`). Behaviour is single-sourced
in depthdriver/data — all three surfaces delegate — but registration
completeness was unguarded: a verb could exist on one surface and not
another and be found by a user, not a check (the #736 CLI/MCP
read-surface divergence is the recorded bite).

This guard enumerates each registration from its real source — the
built CLI parser, the MCP tool list, and a live `Api`'s route table —
and diffs the three verb sets. It fails, naming the verb and the
surfaces, when a verb is registered on one surface and absent from
another, unless the absence is recorded in EXEMPTIONS below with its
reason. The exemption table is the guard's only hand-kept data, and it
is held honest both ways: an exemption for a verb that IS registered on
the named surface (or that no surface registers) fails as stale, so
the diff's silence means the three registrations agree, or disagree
only where this file says why.

Surface naming conventions are decoded, not diffed: the CLI's
hyphenated names are read as their underscore form, and CLI_ALIASES
records the three verbs the CLI words differently from the MCP
(`link-update` / `update_link`, `tags` / `tag_pool`, `export` /
`export_data`). A future rename on either surface fails here until the
alias is recorded — a decision, not a drift.

The studio set is the verbs served by the `/data` routes: for each
such route, the data-layer functions its handler delegates to are read
off the handler itself (the globals it calls, the Backend methods it
reaches through `self.b`, and the Api methods it calls on `self`,
read in turn), and FUNCTION_VERBS decodes those functions to verbs. A `/data` route whose delegation this file cannot
decode fails by name — extending the decode is part of adding the
route. Verbs whose studio equivalent lives outside the `/data` routes
(POST /subjects for create, the /subjects/<id>/refs routes for the
reference pool) are recorded as exemptions naming that home, exactly
like the CLI's video tree and `dd run --dry-run` are recorded on the
CLI side.

- `python tools/verb_registration.py` runs the check and fails on any
  unrecorded divergence. Run by tools/check_pr.py (the guards phase).
"""
from __future__ import annotations

import sys
import tempfile
import types
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

SURFACES = ("cli", "mcp", "studio")

# The CLI's own wording for three verbs the MCP names differently.
# CLI dests are first read in underscore form (refs-add -> refs_add).
CLI_ALIASES = {
    "link_update": "update_link",
    "tags": "tag_pool",
    "export": "export_data",
}

# The data-layer functions a studio /data route may delegate to, and
# the verb each one registers. A route delegating to a data function
# absent from this table is a route this guard cannot read: the check
# fails naming it, and adding the function here is part of adding the
# route.
FUNCTION_VERBS = {
    "find": "find",
    "get": "get",
    "graph": "graph",
    "tag_pool": "tag_pool",
    "set_field": "set",
    "add_link": "link",
    "remove_subject": "remove_subject",
    "upload_lore": "upload_lore",
    "suggest_tags": "suggest_tags",
}

# Data-layer functions a /data handler may use without registering a
# verb of their own: each is folded into another verb's answer.
HELPER_FUNCTIONS = {
    "linked_flags": "the /data set route folds the linked subjects' "
                    "\"Might need a look\" flags into its answer; it is "
                    "not a route's verb",
}

_STUDIO_REFS = ("the studio serves reference-pool work through its own "
                "/subjects/<id>/refs routes (the References door), a "
                "studio-shaped surface; no /data route registers this verb")
_STUDIO_VOICE = ("the studio has no subject-voice surface; the voice "
                 "block is served by the CLI and the MCP tools, and no "
                 "/data route registers this verb")
_STUDIO_NONE = "no studio page calls this verb; no /data route registers it"

# (verb, surface it is absent from) -> why the absence is deliberate.
# Every measured absence must appear here, and every entry must name a
# measured absence: the check fails on either direction of mismatch.
EXEMPTIONS: dict[tuple[str, str], str] = {
    # Studio-absent: cross-project portability is a data operation between
    # stores; the studio serves one game's pages, not travel between them.
    ("export_subject", "studio"): "subject travel moves a subject between "
                                "projects; the studio serves one game's "
                                "pages, not portability between them",
    ("import_subject", "studio"): "subject travel moves a subject between "
                                "projects; the studio serves one game's "
                                "pages, not portability between them",
    # Studio-absent: a training run (issue #1013, piece B) is a
    # laptop-queue job prepared on the host; the studio serves one
    # game's pages, and no studio page prepares or submits training.
    ("train_lora", "studio"): "a training run is a laptop-queue job "
                            "prepared on the host; the studio serves "
                            "one game's pages, and no studio page "
                            "prepares or submits training",
    # Studio-absent: registering a LoRA (issue #1013, piece C) is the
    # training loop's completion half — it installs a queue job's
    # output into the host's ComfyUI folder and writes the subject
    # record; the studio serves one game's pages, and no studio page
    # registers training output.
    ("register_lora", "studio"): "registering a LoRA installs a training "
                            "job's output into the host's ComfyUI folder; "
                            "the studio serves one game's pages, and no "
                            "studio page registers training output",
    # Studio-absent: a drift check (issue #1017) is a batch image
    # analysis over the pool's files; the studio's /data routes serve
    # record reads and writes, and no studio page runs one.
    ("refs_drift", "studio"): "a drift check is a batch image analysis "
                            "over the pool's files; the studio's /data "
                            "routes serve record reads and writes, not "
                            "batch analyses",
    # Studio-absent: a sheet pattern check (issue #2400) is the same
    # batch-image-analysis shape as the drift check — a read over the
    # pool's picture files; no studio page runs one.
    ("sheet_patterns", "studio"): "a sheet pattern check is a batch image "
                            "analysis over the pool's picture files; the "
                            "studio's /data routes serve record reads "
                            "and writes, not batch analyses",
    # Studio-absent: the typesetting leg (issue #2895) renders a
    # panel's declared lettering and detail objects onto its
    # picture — a batch image operation over the panel's picture
    # file, the same shape as the sheet compose; no studio page
    # typesets a panel.
    ("typeset", "studio"): "a typeset is a batch image operation over "
                            "the panel's picture file; the studio's "
                            "/data routes serve record reads and "
                            "writes, not batch image operations",
    # Studio-absent: the effects leg (issue #2897) lays a panel's
    # declared effects over its approved picture — a batch image
    # operation over the panel's picture file, the same shape as
    # the typesetting leg; no studio page lays a panel's effects.
    ("effects", "studio"): "an effects laying is a batch image operation "
                            "over the panel's picture file; the studio's "
                            "/data routes serve record reads and "
                            "writes, not batch image operations",
    # Studio-absent: reference sheets (#1015) are composed and audited
    # over the subject's picture files — the same batch-file shape as
    # the drift check; the sheet's registry row is read and written
    # through the /data get and set routes like any picture entry.
    ("sheet_compose", "studio"): "a sheet compose is a batch image "
                            "operation over the subject's picture "
                            "files; the studio's /data routes serve "
                            "record reads and writes, not batch image "
                            "operations",
    ("sheet_lock", "studio"): "the sheet's lock state rides its picture "
                            "registry row, which the /data set route "
                            "writes; no studio page locks a sheet",
    ("sheet_unlock", "studio"): "the sheet's lock state rides its picture "
                            "registry row, which the /data set route "
                            "writes; no studio page unlocks a sheet",
    ("sheet_verify", "studio"): "a sheet verify is a hash audit over "
                            "the subject's picture files; the studio's "
                            "/data routes serve record reads and "
                            "writes, not file audits",
    # CLI-only: host operations on the local store and the user's git.
    ("migrate_store", "mcp"): "a host operation on the local store files; "
                              "the MCP surface serves data verbs to agents, "
                              "and moving a store between backends is not one",
    ("changelog", "mcp"): "renders the store's change record as a host-side "
                          "file operation; not an agent data verb",
    ("install_changelog_hook", "mcp"): "installs a git hook on the host; "
                                       "not an agent data verb",
    ("migrate_store", "studio"): "store maintenance is a host operation; "
                                 "the studio serves pages, not the store's upkeep",
    ("changelog", "studio"): "store maintenance is a host operation; "
                             "the studio serves pages, not the store's upkeep",
    ("install_changelog_hook", "studio"): "store maintenance is a host "
                                          "operation; the studio serves pages, "
                                          "not the store's upkeep",
    # MCP-only: agent batching and agent-facing reads.
    ("get_many", "cli"): "agent batching: one MCP call reads several "
                         "records; dd data get reads one record per call "
                         "and shell callers compose the loop",
    ("set_many", "cli"): "agent batching over a find match; dd data set "
                         "writes one subject per call",
    ("set_fields", "cli"): "agent batching: several fields on one subject "
                           "in one all-or-nothing call (issue #1211); "
                           "dd data set writes one field per call",
    ("prompt", "cli"): "the packet's CLI home is dd run --dry-run, on the "
                       "run surface; dd data carries no prompt verb",
    ("art_needs", "cli"): "an agent-facing composition; the CLI's nearest "
                          "read is the game-wide dd build-list, a different "
                          "read, so dd data carries no art_needs verb",
    ("get_many", "studio"): "the studio reads one subject per /data route; "
                            "no page batches records",
    ("set_many", "studio"): "the studio sets one field on one subject per "
                            "/data route; batch writes have no studio page",
    ("set_fields", "studio"): "the studio sets one field on one subject per "
                              "/data route; batch writes have no studio page",
    ("prompt", "studio"): "the studio's run plans ride its own "
                          "/subjects/<id>/run-plan route, not this verb",
    ("art_needs", "studio"): "the studio shows a subject's needs through "
                             "its own page payloads (run-plan, the "
                             "References door), not this verb",
    # The video family: the MCP groups it with the data tools; the CLI
    # gives video its own tree.
    ("video_sources", "cli"): "the CLI registers the video family in its "
                              "own dd video tree (depthdriver/video_ingest.py: "
                              "list), not under dd data; the MCP groups "
                              "them with the data tools",
    ("video_source", "cli"): "the CLI registers the video family in its "
                             "own dd video tree (depthdriver/video_ingest.py: "
                             "show), not under dd data; the MCP groups "
                             "them with the data tools",
    ("video_frame", "cli"): "the CLI registers the video family in its "
                            "own dd video tree (depthdriver/video_ingest.py: "
                            "frame), not under dd data; the MCP groups "
                            "them with the data tools",
    ("video_ingest", "cli"): "the CLI registers the video family in its "
                             "own dd video tree (depthdriver/video_ingest.py: "
                             "ingest), not under dd data; the MCP groups "
                             "them with the data tools",
    ("video_transcribe", "cli"): "the CLI registers the video family in its "
                                 "own dd video tree (depthdriver/video_ingest.py: "
                                 "transcribe), not under dd data; the MCP "
                                 "groups them with the data tools",
    ("video_screen_text", "cli"): "the CLI registers the video family in its "
                                  "own dd video tree (depthdriver/video_ingest.py: "
                                  "screen-text), not under dd data; the MCP "
                                  "groups them with the data tools",
    ("video_sources", "studio"): "the studio has no video-source surface; "
                                 "no /data route registers this verb",
    ("video_source", "studio"): "the studio has no video-source surface; "
                                "no /data route registers this verb",
    ("video_frame", "studio"): "the studio has no video-source surface; "
                               "no /data route registers this verb",
    ("video_ingest", "studio"): "the studio has no video-source surface; "
                                "no /data route registers this verb",
    ("video_transcribe", "studio"): "the studio has no video-source surface; "
                                    "no /data route registers this verb",
    ("video_screen_text", "studio"): "the studio has no video-source surface; "
                                     "no /data route registers this verb",
    # The audio family: the MCP groups it with the data tools; the CLI
    # gives audio its own tree.
    ("audio_sources", "cli"): "the CLI registers the audio family in its "
                              "own dd audio tree (depthdriver/audio_ingest.py: "
                              "list), not under dd data; the MCP groups "
                              "them with the data tools",
    ("audio_source", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "show), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_span", "cli"): "the CLI registers the audio family in its "
                           "own dd audio tree (depthdriver/audio_ingest.py: "
                           "span), not under dd data; the MCP groups "
                           "them with the data tools",
    ("audio_ingest", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "ingest), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_transcribe", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "transcribe), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_embed", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "embed), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_voicecheck", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "voicecheck), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_diarize", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "diarize), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_attribute", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "attribute), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_assemble", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "assemble), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_dialogcheck", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "dialogcheck), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_batch", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "batch), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_backfill", "cli"): "the CLI registers the audio family in its "
                             "own dd audio tree (depthdriver/audio_ingest.py: "
                             "backfill), not under dd data; the MCP groups "
                             "them with the data tools",
    ("audio_sources", "studio"): "the studio has no audio-source surface; "
                                 "no /data route registers this verb",
    ("audio_source", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    ("audio_span", "studio"): "the studio has no audio-source surface; "
                              "no /data route registers this verb",
    ("audio_ingest", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    ("audio_transcribe", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    ("audio_embed", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    ("audio_voicecheck", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    ("audio_diarize", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    ("audio_attribute", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    ("audio_assemble", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    ("audio_dialogcheck", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    ("audio_batch", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    ("audio_backfill", "studio"): "the studio has no audio-source surface; "
                                "no /data route registers this verb",
    # Studio absences among the verbs CLI and MCP share.
    ("create", "studio"): "the studio creates subjects through "
                          "POST /subjects, its own route and payload; "
                          "no /data route registers create",
    ("update_link", "studio"): "the studio adds links through the /data "
                               "links route but never edits one in place; "
                               "no /data route registers update_link",
    ("links", "studio"): "no studio page lists links game-wide; a "
                         "subject's links ride its /data record and graph",
    ("pair", "studio"): "checked pairs have no studio page; " + _STUDIO_NONE,
    ("pair_remove", "studio"): "checked pairs have no studio page; "
                               + _STUDIO_NONE,
    ("pairs", "studio"): "checked pairs have no studio page; " + _STUDIO_NONE,
    ("flags", "studio"): "progression flags are the game's save state, "
                         "read by the game; " + _STUDIO_NONE,
    ("conditions", "studio"): "named conditions are evaluated by the "
                              "game, not browsed in the studio; "
                              + _STUDIO_NONE,
    ("export_data", "studio"): "the studio reads the store live; "
                               "regenerating the export file is an "
                               "operator/agent act with no studio page",
    ("export_dataset", "studio"): "dataset building is a training-pipeline "
                                  "act; no studio page calls it",
    ("export_send", "studio"): "the studio performs the send itself as "
                            "its own Send to the game step; the verb is "
                            "the outside-agent surface, and no /data "
                            "route duplicates the step",
    # The body-route pair (issue #1218): the studio's body step carries
    # the route as one of its own form fields and names a missing or
    # stale read on its finish line; it takes no read itself.
    ("body_route", "studio"): "the studio shows the route on the body "
                            "step's own form, and the read rides the "
                            "subject record the step page loads; "
                            + _STUDIO_NONE,
    ("body_read", "studio"): "taking the read is a measurement over the "
                           "subject's approved picture files — a batch "
                           "image analysis, not a record write; the "
                           "studio names the missing or stale read on "
                           "the step's finish line instead",
    **{(verb, "studio"): _STUDIO_REFS for verb in (
        "refs", "refs_add", "refs_tag", "refs_plate", "refs_place", "refs_remove", "refs_seed",
        "refs_signature_add", "refs_signature_remove", "refs_families",
        "refs_family_set", "refs_family_remove", "refs_lift_facet",
        "refs_ingest", "refs_rules", "refs_rule_add", "refs_rule_remove",
        "refs_associations", "refs_fill", "refs_fills", "refs_fill_approve",
        "refs_fill_reject")},
    **{(verb, "studio"): _STUDIO_VOICE for verb in (
        "voice", "voice_add", "voice_profile", "voice_confirm",
        "voice_recast", "voice_rules", "voice_rule_add",
        "voice_rule_remove")},
}


def cli_verbs() -> set[str]:
    """The `dd data` verbs, from the built parser itself."""
    from depthdriver.cli.main import build_parser

    def subcommands(parser) -> dict:
        for action in parser._actions:
            choices = getattr(action, "_choices_actions", None)
            if choices:
                return action.choices
        raise RuntimeError("parser has no subcommand action")

    data = subcommands(build_parser())["data"]
    verbs = set()
    for dest in subcommands(data):
        name = dest.replace("-", "_")
        verbs.add(CLI_ALIASES.get(name, name))
    return verbs


def mcp_verbs() -> set[str]:
    """The MCP data verbs, from the server's own _data_tools list."""
    from depthdriver.mcp.server import _data_tools

    return {tool.name for tool in _data_tools()}


def _data_function_names() -> set[str]:
    """Every public function the data layer defines, across its modules —
    the inventory a studio handler's delegation is decoded against."""
    import pkgutil

    import depthdriver.data as data_pkg

    names = set()
    modules = [data_pkg]
    for info in pkgutil.iter_modules(data_pkg.__path__):
        modules.append(__import__(f"depthdriver.data.{info.name}",
                                  fromlist=["*"]))
    for module in modules:
        for name, obj in vars(module).items():
            if (callable(obj) and not name.startswith("_")
                    and getattr(obj, "__module__", None) == module.__name__):
                names.add(obj.__name__)
    return names


def _code_objects(fn) -> list:
    root = getattr(fn, "__func__", fn)
    seen, stack = [], [root.__code__]
    while stack:
        code = stack.pop()
        seen.append(code)
        stack += [c for c in code.co_consts
                  if isinstance(c, types.CodeType)]
    return seen


def _handler_data_functions(fn, data_names: set[str], self_obj=None,
                            _depth: int = 0, _seen: set | None = None) -> set[str]:
    """The data-layer functions one route handler delegates to, read off
    the handler: the data functions it calls by global name, the data
    functions it holds in a closure, the Backend methods it reaches
    through `self.b` whose names are data-layer functions, and — one
    level of indirection the route table uses for its set route — the
    Api methods it calls on `self`, read the same way in turn."""
    import dis

    if _seen is None:
        _seen = set()
    target = getattr(fn, "__func__", fn)
    if id(target.__code__) in _seen or _depth > 3:
        return set()
    _seen.add(id(target.__code__))
    globals_ = getattr(target, "__globals__", {})
    found: set[str] = set()
    for cell in getattr(fn, "__closure__", None) or ():
        try:
            obj = cell.cell_contents
        except ValueError:
            continue
        if (callable(obj)
                and getattr(obj, "__module__", "").startswith("depthdriver.data")):
            found.add(obj.__name__)
    for code in _code_objects(fn):
        for ins in dis.get_instructions(code):
            if ins.opname == "LOAD_GLOBAL":
                obj = globals_.get(ins.argval)
                if (callable(obj) and getattr(obj, "__module__", "")
                        .startswith("depthdriver.data")):
                    found.add(obj.__name__)
        # The self.b.<method> chain: a Backend-mediated route names its
        # data function by the method it calls on the backend. A
        # self.<method> call instead delegates to an Api method, whose
        # own delegation is read in turn.
        state = 0
        for ins in dis.get_instructions(code):
            if ins.opname in ("LOAD_FAST", "LOAD_DEREF", "LOAD_CLASSDEREF") \
                    and ins.argval == "self":
                state = 1
            elif state == 1 and ins.opname in ("LOAD_ATTR", "LOAD_METHOD"):
                if ins.argval == "b":
                    state = 2
                else:
                    if self_obj is not None:
                        method = getattr(type(self_obj), ins.argval, None)
                        if callable(method):
                            found |= _handler_data_functions(
                                method, data_names, self_obj,
                                _depth + 1, _seen)
                    state = 0
            elif state == 2 and ins.opname in ("LOAD_ATTR", "LOAD_METHOD"):
                if ins.argval in data_names:
                    found.add(ins.argval)
                state = 0
            elif ins.opname != "CACHE":
                state = 0
    return found


def studio_verbs() -> tuple[set[str], list[str]]:
    """The verbs the studio's /data routes register, from a live Api
    built over the fixture game — plus a problem line for every /data
    route whose delegation the decode cannot name."""
    from depthdriver.config.load import load_game
    from depthdriver.core.jobs import Registry
    from depthdriver.studio.api import Api
    from depthdriver.studio.backend import Backend

    game = load_game(REPO / "tests" / "fixtures" / "minigame")
    with tempfile.TemporaryDirectory() as tmp:
        api = Api(Backend(game), Registry(Path(tmp) / "jobs.json"))
    data_names = _data_function_names()
    verbs: set[str] = set()
    problems: list[str] = []
    for method, pattern, fn in api.routes:
        if not pattern.startswith("/data"):
            continue
        found = _handler_data_functions(fn, data_names, api)
        route_verbs = {FUNCTION_VERBS[name] for name in found
                       if name in FUNCTION_VERBS}
        unknown = found - set(FUNCTION_VERBS) - set(HELPER_FUNCTIONS)
        if unknown:
            problems.append(
                f"studio route {method} {pattern} delegates to data "
                f"function(s) {', '.join(sorted(unknown))}, which "
                f"FUNCTION_VERBS in tools/verb_registration.py cannot "
                f"decode — record the verb it registers there")
        if not route_verbs:
            problems.append(
                f"studio route {method} {pattern} registers no data verb "
                f"this guard can name (its handler delegates to: "
                f"{', '.join(sorted(found)) or 'nothing read'}) — extend "
                f"the decode in tools/verb_registration.py")
        verbs |= route_verbs
    return verbs, problems


def diff_registrations(cli: set[str], mcp: set[str], studio: set[str],
                       exemptions: dict[tuple[str, str], str]) -> list[str]:
    """Problem lines for every divergence the exemptions do not record,
    and for every exemption that no longer names a real absence."""
    sets = {"cli": cli, "mcp": mcp, "studio": studio}
    universe = cli | mcp | studio
    problems: list[str] = []
    for verb in sorted(universe):
        present = [s for s in SURFACES if verb in sets[s]]
        for surface in SURFACES:
            if verb not in sets[surface] \
                    and (verb, surface) not in exemptions:
                problems.append(
                    f"verb {verb!r} is registered on "
                    f"{' and '.join(present)} but not on {surface}, and "
                    f"no exemption in tools/verb_registration.py records "
                    f"the absence — register it there, or record the "
                    f"deliberate absence with its reason")
    for (verb, surface), reason in sorted(exemptions.items()):
        if verb not in universe:
            problems.append(
                f"exemption for verb {verb!r} on {surface} names a verb "
                f"no surface registers — remove the exemption, or restore "
                f"the verb's registration")
        elif verb in sets[surface]:
            problems.append(
                f"exemption for verb {verb!r} on {surface} is stale: "
                f"the verb IS registered on {surface} — remove the "
                f"exemption so the agreement is the diff's silence")
        if not reason.strip():
            problems.append(
                f"exemption for verb {verb!r} on {surface} carries no "
                f"reason — an exemption without its reason is a silent "
                f"allowlist")
    return problems


def check() -> int:
    studio, studio_problems = studio_verbs()
    problems = studio_problems + diff_registrations(
        cli_verbs(), mcp_verbs(), studio, EXEMPTIONS)
    for problem in problems:
        print(f"verb_registration: {problem}")
    if problems:
        print(f"verb_registration: {len(problems)} problem(s); the three "
              f"data-verb registrations (dd data, MCP _data_tools, the "
              f"studio /data routes) agree only where this guard's "
              f"exemptions say why not")
        return 1
    print("verb_registration: the CLI, MCP and studio data-verb "
          "registrations agree, modulo the recorded exemptions")
    return 0


def main(argv: list[str] | None = None) -> int:
    return check()


if __name__ == "__main__":
    raise SystemExit(main())
