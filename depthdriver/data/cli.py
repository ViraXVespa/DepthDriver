"""`dd data`: read and write game data from the command line.

The same layer as the studio JSON API (`/data/...`): creating subjects,
facets, tags and typed links on subject records. Writes refuse in plain
words when the value does not fit the field the type declares, or the link
does not fit the relation the game declares.
"""
from __future__ import annotations

import argparse
import json

from pathlib import Path

from depthdriver import NAME, yamlio
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.load import load_game
from depthdriver.core.backends import FilesBackend, SqliteBackend, _marks_rows, copy_store, db_path_for
from depthdriver.core.store import Layout, Store
from depthdriver.config.host import load_host, who
from depthdriver.catalog.bricks import resolve_brick
from depthdriver import shipcatalog as catalog
from depthdriver.data import (LORE_EXTS, SOURCES, all_associations,
                              association_feed,
                              association_words, brick_ref_declaration,
                              families_with_origin, find,
                              find_links, find_pair_records, get, graph,
                              linked_flags, read_cell_catalog,
                              ref_drift, ref_tree,
                              sheet_pattern_candidates,
                              candidate_words,
                              rule_feed,
                              rule_words,
                              subject_fills, subject_ref_rules, subject_signatures,
                              tag_pool, type_ref_rules,
                              use_words,
                              workflow_ref_declaration)
from depthdriver.data.bodyroute import sprite_read_view
from depthdriver.data.voice import (citation_of, subject_voice_rules,
                                    voice_rule_feed, voice_rule_words, voice_view)
from depthdriver.data.progression import load_progression
from depthdriver.data.suggest import ollama_ask, suggest_tags


def _split(subject: str) -> tuple[str, str]:
    """A `type/id` reference, split; refuses in plain words when it has no slash."""
    type_id, _, subject_id = subject.partition("/")
    if not type_id or not subject_id:
        raise ValueError("say which subject, as type/id (for example hero/hero)")
    return type_id, subject_id


def _api(args):
    """The Studio's operations for this command's game (DD #2873): the
    CLI's writes go through the Studio, like every surface."""
    from depthdriver.jobs import Registry
    from depthdriver.studio.api import Api
    from depthdriver.studio.backend import Backend
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        raise SystemExit(f"{NAME}: {exc}") from None
    backend = Backend(load_game(root))
    return Api(backend, Registry(backend.layout.wip / "_studio" / "jobs.json"))


def _op(call):
    """A Studio data operation: its refusal in the CLI's error form —
    the operation's own words as the value error the commands catch."""
    from depthdriver.studio.backend import ApiError
    try:
        return call()
    except ApiError as exc:
        raise ValueError(exc.message) from None


def _store(args) -> Store:
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        raise SystemExit(f"{NAME}: {exc}") from None
    game = load_game(root)
    return Store(game, Layout.real(game))


def _value(raw: str) -> object:
    """A value as JSON when it parses (40, true, ["a"], {...}), else words."""
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def _emit(lines: list[str], prefix: str, value: object) -> None:
    """Flatten one value into `prefix: value` lines under a heading.

    Objects open into dotted lines, a list of plain values joins with
    commas, and anything deeper (a table, a list of rows) prints as JSON
    on one line — every value on the record reaches the page, in words.
    """
    if isinstance(value, dict):
        if not value:
            lines.append(f"  {prefix}: (none)")
        for key, item in value.items():
            _emit(lines, f"{prefix}.{key}" if prefix else str(key), item)
    elif isinstance(value, list):
        if all(not isinstance(v, (dict, list)) for v in value):
            lines.append(f"  {prefix}: {', '.join(str(v) for v in value) if value else '(none)'}")
        else:
            lines.append(f"  {prefix}: {json.dumps(value)}")
    else:
        lines.append(f"  {prefix}: {value}")


# The record keys `_show` presents in their own blocks. Anything else a
# record carries is named on the closing line instead of going unseen —
# the CLI read must not silently hold less than the MCP read returns.
_SHOWN_KEYS = ("id", "type", "name", "facets", "sections", "prompts", "links", "pair_records", "chain")


def _prop_text(value: object) -> str:
    """A link prop value on one line: a list reads [dutiful, lethal]."""
    if isinstance(value, list):
        return "[" + ", ".join(str(v) for v in value) + "]"
    return str(value)


def _show(doc: dict) -> None:
    """The whole record in plain words — the same record the MCP `get`
    returns: facets, every step's section data, prompts and links,
    each under its own heading, and every other key named at the end with
    the way to see it (`--json`)."""
    print(f"{doc['type']}/{doc['id']}: {doc['name']}")
    excluded = getattr(doc, "excluded", None)
    if excluded is not None:
        if excluded:
            print(f"  left out of this read: {', '.join(excluded)} "
                  "(streams named in streams.yaml; the stored record is unchanged)")
        absent = getattr(doc, "absent", None) or []
        if absent:
            print(f"  named but holding nothing on this record: {', '.join(absent)}")
    print("Facets:")
    facet_lines: list[str] = []
    for fid, val in (doc.get("facets") or {}).items():
        _emit(facet_lines, fid, val)
    print("\n".join(facet_lines) if facet_lines else "  (none)")
    print("Sections:")
    section_lines: list[str] = []
    for step, section in (doc.get("sections") or {}).items():
        section = section or {}
        data = section.get("data") or {}
        if data:
            _emit(section_lines, step, data)
        else:
            section_lines.append(f"  {step}: (no data)")
        for key, item in section.items():
            if key != "data":
                _emit(section_lines, f"{step}.{key}", item)
    print("\n".join(section_lines) if section_lines else "  (none)")
    if doc.get("prompts"):
        print("Prompts:")
        prompt_lines: list[str] = []
        _emit(prompt_lines, "", doc["prompts"])
        print("\n".join(prompt_lines))
    print("Links:")
    links = doc.get("links") or []
    for link in links:
        props = {k: v for k, v in link.items() if k not in ("rel", "id")}
        extra = (" " + " ".join(f"{k}={_prop_text(v)}" for k, v in props.items())) if props else ""
        print(f"  {link['rel']} -> {link['id']}{extra}")
    if not links:
        print("  (no links)")
    pair_records = doc.get("pair_records") or []
    if pair_records:
        # Checked pairs are not links: their own heading, no arrow, and
        # never counted with the links above (the studio's section words).
        print("Checked pairs — no link:")
        for record in pair_records:
            parts = [f"{k}={_prop_text(record[k])}" for k in ("about_rel", "scope", "note", "source")
                     if record.get(k)]
            extra = (" " + " ".join(parts)) if parts else ""
            print(f"  {record.get('claim')} — {record.get('with')}{extra}")
    shown = set(_SHOWN_KEYS)
    if not pair_records:
        shown.discard("pair_records")  # an empty list is named on the closing line, like chain
    edits = (doc.get("chain") or {}).get("edits") or []
    if edits:
        print(f"  chain edits: {len(edits)} (see them with --json, or set them with dd data set chain.edits)")
    else:
        shown.discard("chain")
    if not doc.get("prompts"):
        shown.discard("prompts")
    rest = sorted(k for k in doc if k not in shown)
    if rest:
        named = []
        for key in rest:
            value = doc[key]
            if isinstance(value, dict):
                named.append(f"{key} ({len(value)} entries)" if value else f"{key} (empty)")
            elif isinstance(value, list):
                named.append(f"{key} ({len(value)} items)" if value else f"{key} (empty)")
            else:
                named.append(key)
        print(f"Also on the record: {', '.join(named)} (see them with --json)")


def cmd_get(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = get(_store(args), type_id, subject_id,
                  exclude=getattr(args, "exclude", None) or None)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        _show(doc)
    return 0


def cmd_create(args) -> int:
    try:
        doc = _op(lambda: _api(args).data_create(args.type, args.name,
                                                 subject_id=args.id,
                                                 template=args.template, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        print(f"created {doc['type']}/{doc['id']}: {doc['name']}")
    return 0


def cmd_find(args) -> int:
    try:
        rows = find(_store(args), args.type, args.tag, args.name)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps({"subjects": rows}, indent=1))
        return 0
    for r in rows:
        tags = (" [" + ", ".join(r["tags"]) + "]") if r["tags"] else ""
        print(f"{r['type']}/{r['id']}: {r['name']}{tags}")
    if not rows:
        print("No subjects match.")
    return 0


def cmd_set(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        doc = _op(lambda: _api(args).data_set(
            type_id, subject_id,
            {"path": args.path, "value": _value(args.value), "by": args.by}))["subject"]
        # The answer marks the editor's own flags with the name the save
        # signed with: the explicit --by, else the host [me] name the
        # `_sign` rule falls back to (issue #1919).
        signer = (args.by or "").strip() or who(load_host())
        flagged = linked_flags(store, subject_id, by=signer)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        print(f"set {args.subject} {args.path}")
        for row in flagged:
            for flag in row["soft"]:
                raised = flag.get("by")
                label = f"raised by {raised}" if raised else "unattributed"
                mine = " — your change" if flag.get("mine") else ""
                print(f"{row['name']} might need a look: linked {doc['name']} changed ({label}){mine}")
    return 0


def _props(rows: list[str] | None) -> dict:
    out: dict = {}
    for row in rows or []:
        key, _, raw = row.partition("=")
        if not key or not _:
            raise SystemExit(f"{NAME}: --prop wants key=value, got {row!r}")
        out[key] = _value(raw)
    return out


def _phase_arg(args) -> dict | None:
    """The `link` command's --phase/--phase-scope as the qualifier dict
    add_link states, or None when no phase was stated."""
    if args.phase is None:
        if args.phase_scope:
            raise ValueError("--phase-scope names a phase's span; say its --phase too")
        return None
    phase: dict = {"seq": args.phase}
    if args.phase_scope:
        phase["scope"] = args.phase_scope
    return phase


def _phase_words(phase: dict | None) -> str:
    """A stored phase as words on a printed line: (phase 2: the later
    chapters), or nothing for a standing link."""
    if not phase:
        return ""
    scope = f": {phase['scope']}" if phase.get("scope") else ""
    return f" (phase {phase.get('seq')}{scope})"


def _kind_words(from_kind: bool, to_kind: bool, participation: str | None,
                from_name: str, to_name: str) -> str:
    """A link's kind-level ends and partial share as words on a printed
    line — (from Lurker's kind; in part) — or nothing for a plain
    individual link stated whole. The qualifier is part of the claim,
    so a printed link states it the way it states its phase: no surface
    drops it for brevity."""
    parts = []
    if from_kind:
        parts.append(f"from {from_name}'s kind")
    if to_kind:
        parts.append(f"to {to_name}'s kind")
    if participation:
        parts.append("in part")
    return f" ({'; '.join(parts)})" if parts else ""


def cmd_link(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        phase = _phase_arg(args)
        doc = _op(lambda: _api(args).data_add_link(
            type_id, subject_id, args.rel, args.target,
            props=_props(args.prop), by=args.by, about=args.about,
            phase=phase, from_kind=args.from_kind, to_kind=args.to_kind,
            participation=args.participation))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        about = f" about {args.about}" if args.about else ""
        _, target_id = _split(args.target)
        print(f"linked {args.subject} {args.rel} -> {args.target}{about}"
              f"{_phase_words(phase)}"
              f"{_kind_words(args.from_kind, args.to_kind, args.participation, subject_id, target_id)}")
    return 0


def cmd_link_update(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_update_link(
            type_id, subject_id, args.rel, args.target,
            props=_props(args.prop), by=args.by, about=args.about,
            phase=args.phase))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        print(f"updated {args.subject} {args.rel} -> {args.target}")
    return 0


def cmd_graph(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        result = graph(_store(args), type_id, subject_id)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    print(f"{result['subject']['type']}/{result['subject']['id']}: {result['subject']['name']}")
    for n in result["neighbours"]:
        arrow = "->" if n["direction"] == "out" else "<-"
        name = f": {n['name']}" if n.get("name") else ""
        place = (f"{n['type']}/{n['id']}" if n.get("type")
                 else f"missing subject {n['id']}")
        about_ref = n.get("about")
        about = ""
        if about_ref:
            about_place = (f"{about_ref['type']}/{about_ref['id']}"
                           if about_ref.get("type")
                           else f"missing subject {about_ref['id']}")
            about = f" (about {about_place})"
        own_name = result["subject"]["name"] or result["subject"]["id"]
        other_name = n["name"] or n["id"]
        from_name, to_name = ((own_name, other_name) if n["direction"] == "out"
                              else (other_name, own_name))
        kind = _kind_words(n["from_kind"], n["to_kind"], n["participation"],
                           from_name, to_name)
        print(f"  {n['rel']} {arrow} {place}{name}{about}"
              f"{_phase_words(n.get('phase'))}{kind}")
    if not result["neighbours"]:
        print("  (no links)")
    for r in result["subject_of"]:
        print(f"  subject of — {r['from']['type']}/{r['from']['id']} {r['rel']} -> "
              f"{r['to']['type']}/{r['to']['id']}")
    for r in result["pair_records"]:
        other = r["with"] if r["direction"] == "out" else r["from"]
        about = f" about {r['about_rel']}" if r["about_rel"] else ""
        print(f"  checked pair — {r['claim']}{about}: {other['type']}/{other['id']}")
    return 0


def cmd_links(args) -> int:
    prop = None
    value = None
    if args.prop:
        prop, sep, raw = args.prop.partition("=")
        if not prop:
            print(f"{NAME}: --prop wants a prop name, or name=value, got {args.prop!r}")
            return 1
        if sep:
            value = _value(raw)
    phase: object = args.phase
    if isinstance(phase, str) and phase.isdigit():
        phase = int(phase)
    try:
        rows = find_links(_store(args), rel=args.rel, prop=prop, value=value,
                          from_ref=args.from_ref, to_ref=args.to_ref,
                          from_type=args.from_type, to_type=args.to_type,
                          about_ref=args.about_ref, phase=phase,
                          endpoint_kind=args.endpoint_kind,
                          participation=args.participation)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps({"links": rows}, indent=1))
        return 0
    for r in rows:
        extra = (" " + " ".join(f"{k}={_prop_text(v)}" for k, v in r["props"].items())) if r["props"] else ""
        about = f" about {r['about']['type']}/{r['about']['id']}" if r["about"] else ""
        kind = _kind_words(r["from_kind"], r["to_kind"], r["participation"],
                           r["from"]["name"] or r["from"]["id"],
                           r["to"]["name"] or r["to"]["id"])
        print(f"{r['from']['type']}/{r['from']['id']} {r['rel']} -> {r['to']['type']}/{r['to']['id']}{about}{_phase_words(r.get('phase'))}{kind}{extra}")
    if not rows:
        print("No links match.")
    return 0


def cmd_pair(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        record: dict = {"with": args.target, "claim": args.claim}
        for field in ("about_rel", "scope", "note", "source"):
            value = getattr(args, field)
            if value is not None:
                record[field] = value
        doc = _op(lambda: _api(args).data_pair_add(type_id, subject_id, record, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        print(f"recorded checked pair {args.subject} — {args.claim} — {args.target}")
    return 0


def cmd_pair_remove(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_pair_remove(type_id, subject_id, args.target,
                                                      claim=args.claim,
                                                      about_rel=args.about_rel, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        print(f"removed the pair record between {args.subject} and {args.target}")
    return 0


def cmd_remove_subject(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        result = _op(lambda: _api(args).data_remove_subject(type_id, subject_id, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    s = result["subject"]
    print(f"removed {s['type']}/{s['id']}: {s['name']}")
    for taken in result["links_removed"]:
        print(f"  took the {taken['rel']} link to it off {taken['from']}")
    for taken in result["pair_records_removed"]:
        print(f"  took the {taken['claim']} pair record about it off {taken['from']}")
    for cleared in result["about_cleared"]:
        print(f"  {cleared['from']}'s {cleared['rel']} link no longer names it as its subject")
    for fid in result["flagged"]:
        print(f"  flagged {fid}: linked {s['id']} was removed — might need a look")
    if result["folder_files"]:
        print(f"  its folder ({result['folder']}) still holds "
              f"{result['folder_files']} file(s) — yours to keep or clear")
    return 0


def cmd_pairs(args) -> int:
    try:
        rows = find_pair_records(_store(args), claim=args.claim, about_rel=args.about_rel,
                                 from_ref=args.from_ref, with_ref=args.with_ref, pair=args.pair)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps({"pairs": rows}, indent=1))
        return 0
    for r in rows:
        parts = [f"{k}={_prop_text(r[k])}" for k in ("about_rel", "scope", "note", "source") if r[k]]
        extra = (" " + " ".join(parts)) if parts else ""
        print(f"{r['from']['type']}/{r['from']['id']} {r['claim']} — "
              f"{r['with']['type']}/{r['with']['id']}{extra}")
    if not rows:
        print("No pair records match.")
    return 0


def cmd_upload_lore(args) -> int:
    path = Path(args.file)
    if path.suffix.lower() not in LORE_EXTS:
        print(f"{NAME}: upload a markdown file (.md)")
        return 1
    try:
        # utf-8-sig drops a leading UTF-8 mark. Bytes that are not UTF-8
        # (a UTF-16 file) are refused in plain words, not as a codec error.
        text = path.read_text(encoding="utf-8-sig")
        doc = _op(lambda: _api(args).data_upload_lore(path.name, text,
                                                      name=args.name, by=args.by))
    except UnicodeDecodeError:
        print(f"{NAME}: save it as UTF-8 markdown")
        return 1
    except (ValueError, OSError) as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        print(f"uploaded {doc['type']}/{doc['id']}: {doc['name']}")
    return 0


def _attempt_words(fill: dict) -> str:
    """One settled fill attempt in words: what became of it, and why."""
    state = fill.get("state")
    if state == "rejected":
        return f"rejected — {fill.get('reason', 'no reason recorded')}"
    if state == "failed":
        failed = ", ".join((fill.get("checks") or {}).get("failed") or []) or "the checks"
        return f"the checks failed it ({failed})"
    if state == "unjudged":
        return "the checks could not be read"
    return str(state)


def _show_tree(tree: dict) -> None:
    """The refs tree in words: families, their slots and what fills them."""
    counts = tree["counts"]
    print(f"{tree['subject']['type']}/{tree['subject']['id']}: {tree['subject']['name']} — "
          f"{counts['pool']} in the pool, {counts['filled']} slots filled, "
          f"{counts['gaps']} gaps, {counts['proposed']} proposed, "
          f"{counts['awaiting']} fills waiting")
    if tree["sample"]:
        print(f"  sample source: {tree['sample']}")
    for fam in tree["families"]:
        print(f"  {fam['label']}")
        for slot in fam["slots"]:
            label = slot["label"] + (" (signature)" if slot.get("signature") else "")
            if slot["state"] == "filled":
                current = [e for e in slot["entries"] if not e.get("superseded")]
                names = ", ".join(Path(e["path"]).name for e in current)
                print(f"    {label}: {names}")
                for e in current:
                    if e.get("predates_design"):
                        print(f"      ({Path(e['path']).name} predates the design "
                              f"change of {e['predates_design']})")
            elif slot["state"] == "awaiting":
                waiting = slot["fills"][0]
                name = Path(waiting["path"]).name if waiting.get("path") else "a fill"
                print(f"    {label}: a generated fill waits for your word ({name})")
            elif slot["state"] == "gap":
                print(f"    {label}: gap — nothing there yet")
            else:
                print(f"    {label}: proposed")
            for e in slot["entries"]:
                if e.get("superseded"):
                    print(f"      (superseded: {Path(e['path']).name} — replaced by "
                          f"{Path(e['superseded']['replaced_by']).name})")
            if slot.get("attempt"):
                print(f"      (last try: {_attempt_words(slot['attempt'])})")
    if tree["loose"]:
        print("  Loose pool (placed nowhere):")
        for entry in tree["loose"]:
            where = (f" — was {entry['family']}/{entry['slot']}, which the plan no longer has"
                     if entry.get("family") else "")
            print(f"    {Path(entry['path']).name} ({entry.get('source', 'provided')}){where}")


def cmd_refs(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        tree = ref_tree(_store(args), type_id, subject_id)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(tree, indent=1))
    else:
        _show_tree(tree)
    return 0


def _show_drift(report: dict) -> None:
    """The drift report in words: the basis, then each picture's
    departures (or its clean read), with the unmeasured classes."""
    print(f"{report['subject']}: measured against {report['anchor_basis']}")
    for row in report["rows"]:
        tag = " (locked reference)" if row["anchor"] else ""
        if row["drift"]:
            print(f"  {row['name']}{tag}: DRIFTED")
            for word in row["departures"]:
                print(f"    - {word}")
            for path in row["evidence"]:
                print(f"    evidence: {path}")
        else:
            print(f"  {row['name']}{tag}: holds")
        for note in row["unmeasured"]:
            print(f"    (not measured: {note})")
    print(report["message"])


def cmd_refs_drift(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        report = ref_drift(_store(args), type_id, subject_id,
                           candidates=args.candidate or (),
                           out_dir=args.out)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 2
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        _show_drift(report)
    return 1 if report["fail"] else 0


def _show_sheet_patterns(report: dict) -> None:
    """The sheet-pattern report in words: what was read, then each
    candidate with its measures, then what could not be read."""
    print(f"read {report['pictures']} view pictures across "
          f"{report['subjects']} subjects")
    if report["candidates"]:
        for cand in report["candidates"]:
            print(f"  candidate: {candidate_words(cand)}")
    else:
        print("  no pattern candidates — no region's pattern stands in one view only")
    for miss in report["skipped"]:
        print(f"  not read: {miss}")
    print("candidates are for a person's judgment: a flagged variation may be a "
          "legitimate variant, and the check edits nothing")


def cmd_sheet_patterns(args) -> int:
    subject_id = None
    if args.subject:
        try:
            _type_id, subject_id = _split(args.subject)
        except ValueError as exc:
            print(f"{NAME}: {exc}")
            return 1
    report = sheet_pattern_candidates(_store(args), subject_id)
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        _show_sheet_patterns(report)
    return 0


def cmd_refs_add(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_refs_add(
            type_id, subject_id, Path(args.file).resolve(),
            family=args.family, slot=args.slot, source_kind=args.source, by=args.by,
            replace=args.replace, tags=args.tag, plate=args.plate))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    src = Path(args.file)
    entry = next((e for e in reversed(doc["refs"]["pool"])
                  if Path(e["path"]).stem in (src.stem, src.stem + "-2", src.stem + "-3")
                  and Path(e["path"]).suffix == src.suffix), doc["refs"]["pool"][-1])
    where = f" in {entry['family']}/{entry['slot']}" if entry.get("family") else ""
    verb = "replaced" if args.replace and Path(entry["path"]).name == src.name else "added"
    print(f"{verb} {entry['path']} to {type_id}/{subject_id}'s pool{where}")
    return 0


def cmd_refs_tag(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_refs_tag(type_id, subject_id, args.name,
                                                   add=args.add, remove=args.remove,
                                                   set=args.set, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    entry = [e for e in doc["refs"]["pool"]
             if e["path"] == args.name or Path(e["path"]).name == args.name][0]
    words = ", ".join(entry.get("tags") or [])
    print(f"{Path(entry['path']).name} now carries: {words or 'no tags'}")
    return 0


def cmd_refs_plate(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_refs_plate(type_id, subject_id, args.name,
                                                     plate=not args.remove, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    entry = [e for e in doc["refs"]["pool"]
             if e["path"] == args.name or Path(e["path"]).name == args.name][0]
    if entry.get("kind") == "plate":
        print(f"{Path(entry['path']).name} now stands as a plate for {type_id}/{subject_id}")
    else:
        print(f"{Path(entry['path']).name} no longer stands as a plate for {type_id}/{subject_id}")
    return 0


def cmd_refs_place(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_refs_place(type_id, subject_id, args.name,
                                                     family=args.family, slot=args.slot,
                                                     by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    entry = [e for e in doc["refs"]["pool"]
             if e["path"] == args.name or Path(e["path"]).name == args.name][0]
    where = f"{entry['family']}/{entry['slot']}" if entry.get("family") else "the loose pool"
    print(f"{Path(entry['path']).name} now sits in {where}")
    return 0


def cmd_refs_remove(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_refs_remove(type_id, subject_id, args.name,
                                                      by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    print(f"removed {args.name} from {type_id}/{subject_id}'s pool "
          f"({len(doc['refs']['pool'])} left)")
    return 0


def cmd_refs_seed(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_refs_seed(type_id, subject_id, args.name,
                                                   slot=args.slot, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    print(f"{type_id}/{subject_id}'s sample source is now {doc['refs']['sample']}")
    return 0


def cmd_refs_signature_add(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_refs_signature_add(type_id, subject_id, args.name,
                                                             label=args.label, words=args.words,
                                                             by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    declared = subject_signatures(doc)[-1]
    print(f"{type_id}/{subject_id} now has the signature expression "
          f"{declared['id']!r} ({declared['label']}) — file its portraits with "
          f"refs-add --family expressions --slot {declared['id']}")
    return 0


def cmd_refs_signature_remove(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_refs_signature_remove(type_id, subject_id, args.name,
                                                                by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    print(f"removed the signature expression {args.name!r} from {type_id}/{subject_id} — "
          f"pictures filed under it read with the loose pool now")
    return 0


def _family_origin_words(origin: str) -> str:
    return {"shipped": "ships with DepthDriver",
            "game": "declared by this game",
            "game-replaces": "this game replaces the shipped family"}.get(origin, origin)


def _show_family(fam: dict) -> None:
    """One reference family in words: where it comes from, what it plans
    for, and its slots."""
    types = fam.get("types")
    plans = "every type" if types == "all" else ", ".join(types or [])
    print(f"  {fam.get('label') or fam['id']} ({fam['id']}) — "
          f"{_family_origin_words(fam.get('origin', ''))}; plans for {plans}")
    if fam.get("about"):
        print(f"    {fam['about']}")
    for slot in fam.get("slots") or []:
        core = " (core)" if slot.get("core") else ""
        print(f"    {slot.get('label') or slot['id']} ({slot['id']}){core}")
        if slot.get("words"):
            print(f"      {slot['words']}")


def cmd_refs_families(args) -> int:
    try:
        families = families_with_origin(_store(args).game)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(families, indent=1))
        return 0
    print("Reference families:")
    for fam in families:
        _show_family(fam)
    return 0


def cmd_refs_family_set(args) -> int:
    try:
        path = Path(args.file)
        try:
            doc = yamlio.load(path)
        except OSError as exc:
            raise ValueError(f"cannot read {args.file}: {exc.strerror or exc}") from None
        family = doc
        if isinstance(doc, dict) and "family" in doc:
            family = doc["family"]
        elif isinstance(doc, dict) and isinstance(doc.get("families"), list):
            if len(doc["families"]) != 1:
                raise ValueError("the file must declare one family")
            family = doc["families"][0]
        result = _op(lambda: _api(args).data_refs_family_set(family))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    print(f"declared the {result['id']} family ({_family_origin_words(result['origin'])})")
    return 0


def cmd_refs_family_remove(args) -> int:
    try:
        result = _op(lambda: _api(args).data_refs_family_remove(args.family))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    if result["restored"]:
        print(f"removed this game's {result['id']} family — the shipped one stands again")
    else:
        print(f"removed the {result['id']} family")
    return 0


def cmd_refs_lift_facet(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        report = _op(lambda: _api(args).data_refs_lift_facet(type_id, subject_id, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(report, indent=1))
        return 0
    print(f"lifted {type_id}/{subject_id}'s hand-written references note:")
    if report.get("note"):
        print(f"  {report['note']}")
    if report["sample"]:
        print(f"  sample source: {report['sample']}")
    for row in report["lifted"]:
        as_what = f" as {row['as']}" if row.get("as") else ""
        print(f"  lifted {row['path']}{as_what} (from {row['from']})")
    for row in report["already"]:
        print(f"  already there: {row['path']} (from {row['from']})")
    for row in report["skipped"]:
        print(f"  skipped {row['name']}: {row['why']}")
    if not any(report[key] for key in ("lifted", "already", "skipped")) and not report.get("note"):
        print("  nothing to lift")
    return 0


def cmd_refs_ingest(args) -> int:
    try:
        catalog = Path(args.catalog)
        rows = read_cell_catalog(catalog)
        report = _op(lambda: _api(args).data_refs_ingest(args.type, rows, catalog.parent,
                                                         by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(report, indent=1))
        return 0
    print(f"ingested {args.catalog} into the {args.type} pools:")
    for row in report["landed"]:
        print(f"  filed {row['path']} into {row['subject']}'s pool (cell {row['cell']})")
    for row in report["already"]:
        print(f"  already there: {row['path']} in {row['subject']}'s pool (cell {row['cell']})")
    for row in report["refused"]:
        who = f"{row['subject']}: " if row["subject"] else ""
        print(f"  refused {who}{row['cell']} — {row['why']}")
    if not any(report[key] for key in ("landed", "already", "refused")):
        print("  the catalog names no cells")
    print(f"  {len(report['landed'])} filed, {len(report['already'])} already there, "
          f"{len(report['refused'])} refused")
    return 0


def _show_rule(store, type_id: str, rule: dict, feed: dict) -> None:
    """One Situation in words, with what it would feed from the pool now."""
    print(f"    {rule_words(store.game, type_id, rule)}")
    if feed["fed"]:
        names = ", ".join(e["name"] for e in feed["fed"])
        print(f"      would feed: {names}")
    else:
        print("      would feed: nothing yet — the families it names hold no pictures")
    for name in feed["empty"]:
        print(f"      ({use_words(store.game, type_id, name)} holds no picture yet)")
    for path in feed["missing"]:
        print(f"      ({Path(path).name} names a file that is not there)")


def cmd_refs_rules(args) -> int:
    from depthdriver import video_ingest
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        own = subject_ref_rules(store, type_id, subject_id)
        typed = type_ref_rules(store.game, type_id)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps({"subject": own, "type": typed}, indent=1))
        return 0
    print(f"{type_id}/{subject_id}'s Situations (selection rules):")
    if own:
        for i, rule in enumerate(own, 1):
            print(f"  {i}.")
            _show_rule(store, type_id, rule, rule_feed(
                store, type_id, subject_id, rule,
                extract_frames=video_ingest.extract_frames,
                format_time=video_ingest.format_time))
    else:
        print("  none of its own")
    if typed:
        print(f"  From the {type_id} type — every {type_id} follows these:")
        for rule in typed:
            _show_rule(store, type_id, rule, rule_feed(
                store, type_id, subject_id, rule,
                extract_frames=video_ingest.extract_frames,
                format_time=video_ingest.format_time))
    return 0


def cmd_refs_rule_add(args) -> int:
    when = {}
    if args.step:
        when["step"] = args.step
    if args.kind:
        when["kind"] = args.kind
    if args.workflow:
        when["workflow"] = args.workflow
    rule = {"when": when, "use": [n.strip() for n in args.use.split(",") if n.strip()]}
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        doc = _op(lambda: _api(args).data_refs_rule_add(type_id, subject_id, rule, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    print(f"added to {type_id}/{subject_id}'s Situations: "
          f"{rule_words(store.game, type_id, doc['refs']['ref_rules'][-1])}")
    return 0


def cmd_refs_rule_remove(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        before = subject_ref_rules(store, type_id, subject_id)
        doc = _op(lambda: _api(args).data_refs_rule_remove(type_id, subject_id, args.number,
                                                           by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    gone = before[args.number - 1]
    print(f"removed from {type_id}/{subject_id}'s Situations: "
          f"{rule_words(store.game, type_id, gone)}")
    return 0


def _show_association(store, type_id, subject_id, assoc, feed) -> None:
    """One association as refs-associations shows it: the sentence, then —
    with a subject — the pictures it would feed from that subject's pool."""
    print(f"  {association_words(store.game, type_id, assoc)}")
    if feed is None:
        return
    if feed["fed"]:
        print(f"      would feed: {', '.join(e['name'] for e in feed['fed'])}")
    else:
        print("      would feed: nothing yet — what it names holds no pictures")
    decl = assoc.get("decl") or {}
    for name in feed["empty"]:
        words = (use_words(store.game, type_id, name) if name in (decl.get("families") or [])
                 else f"the {name} set")
        print(f"      ({words} holds no picture yet)")
    for path in feed["missing"]:
        print(f"      ({Path(path).name} names a file that is not there)")


def cmd_refs_associations(args) -> int:
    from depthdriver import video_ingest
    try:
        store = _store(args)
        game = store.game
        subject = _split(args.subject) if args.subject else None
        if args.workflow and args.brick:
            raise ValueError("name a workflow or a brick, not both")
        if args.step and not args.brick:
            raise ValueError("--step names a step of the brick --brick names")
        rows: list[tuple[dict, str | None]] = []
        if args.workflow:
            decl = workflow_ref_declaration(game, args.workflow)
            w = catalog.workflow(args.workflow)
            if decl is None:
                print(f"the {w.get('label') or args.workflow} workflow declares no refs — "
                      f"runs through it bring no pictures of their own")
                return 0
            rows = [({"decl": decl, "via": f"workflow:{args.workflow}",
                      "name": f"the {w.get('label') or args.workflow} workflow"}, None)]
        elif args.brick:
            decl = brick_ref_declaration(game, args.brick, args.step)
            doc = resolve_brick(game.root, args.brick)
            label = doc.get("label") or doc.get("id")
            if decl is None:
                whose = (f"the {label} brick's {args.step} step" if args.step
                         else f"the {label} brick")
                print(f"{whose} declares no refs — runs through it bring no pictures of their own")
                return 0
            via = f"brick:{doc.get('id')}" + (f"/{args.step}" if args.step else "")
            name = f"the {label} brick" + (f"'s {args.step} step" if args.step else "")
            rows = [({"decl": decl, "via": via, "name": name}, None)]
        else:
            rows = all_associations(game)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        out = []
        for assoc, refusal in rows:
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
        print(json.dumps(out, indent=1))
        return 0
    if not rows:
        print("no workflow or brick declares refs — nothing autoconfigures; "
              "runs are fed by the pick, the Situations, the default and the style lock")
        return 0
    print("Ref associations (what workflows and bricks declare they work from):")
    for assoc, refusal in rows:
        if refusal:
            print(f"  {assoc['name']}: {refusal}")
            continue
        feed = (association_feed(store, subject[0], subject[1], assoc,
                                 extract_frames=video_ingest.extract_frames,
                                 format_time=video_ingest.format_time)
                if subject else None)
        _show_association(store, subject[0] if subject else "",
                          subject[1] if subject else "", assoc, feed)
    return 0


def _show_fill_report(report: dict) -> None:
    """A fill run's outcome in words: what waits, what landed, what didn't."""
    for row in report["proposed"]:
        print(f"  proposed {row['family']}/{row['slot']}: {Path(row['path']).name} "
              f"waits for your word (refs-fill-approve / refs-fill-reject)")
    for row in report["auto_accepted"]:
        print(f"  approved {row['family']}/{row['slot']}: {Path(row['path']).name} "
              f"is in the pool (the family is set to auto-accept)")
    for row in report["failed"]:
        failed = ", ".join((row.get("checks") or {}).get("failed") or []) or "the checks"
        print(f"  tried {row['family']}/{row['slot']}: the checks failed it ({failed}) — "
              f"recorded as an attempt, nothing proposed")
    for row in report["unjudged"]:
        print(f"  tried {row['family']}/{row['slot']}: the checks could not be read — "
              f"recorded as an attempt, nothing proposed")
    for row in report["skipped"]:
        print(f"  skipped {row['family']}/{row['slot']}: {row['why']}")
    for row in report["errors"]:
        print(f"  could not fill {row['family']}/{row['slot']}: {row['why']}")
    for warning in report["warnings"]:
        print(f"  note: {warning}")
    if not any(report[key] for key in ("proposed", "auto_accepted", "failed",
                                       "unjudged", "errors")):
        print("  nothing to fill — every gap worth filling is filled, waiting, "
              "or waiting on a consumer to name it")


def cmd_refs_fill(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        only = [n.strip() for n in args.only.split(",") if n.strip()] if args.only else None
        from depthdriver.drivers.ref_fill import run_fills
        extra = {"turns": args.turns} if args.turns else {}
        report = run_fills(store.game, store, type_id, subject_id, only=only,
                           by=args.by, **extra)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(report, indent=1))
        return 0
    print(f"fill run for {type_id}/{subject_id}:")
    _show_fill_report(report)
    return 0


def _fill_state_words(fill: dict) -> str:
    state = fill.get("state")
    if state == "proposed":
        return "waiting for your word"
    if state == "approved":
        return "approved — in the pool" + (" (auto-accepted)" if fill.get("auto") else "")
    return _attempt_words(fill)


def cmd_refs_fills(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        fills = subject_fills(_store(args), type_id, subject_id)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(fills, indent=1))
        return 0
    print(f"{type_id}/{subject_id}'s generated fills:")
    if not fills:
        print("  none yet — refs-fill grows the tree from the sample source")
    for fill in fills:
        name = f" — {Path(fill['path']).name}" if fill.get("path") else ""
        print(f"  {fill['family']}/{fill['slot']}: {_fill_state_words(fill)}{name}")
    return 0


def cmd_refs_fill_approve(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_refs_fill_approve(type_id, subject_id, args.name,
                                                            by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    entry = doc["refs"]["pool"][-1]
    print(f"approved: {Path(entry['path']).name} is now in {type_id}/{subject_id}'s pool "
          f"at {entry['family']}/{entry['slot']}")
    return 0


def cmd_refs_fill_reject(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_refs_fill_reject(type_id, subject_id, args.name,
                                                          args.reason, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["refs"], indent=1))
        return 0
    fill = [f for f in doc["refs"]["fills"] if f.get("state") == "rejected"][-1]
    print(f"rejected {fill['family']}/{fill['slot']}: {fill['reason']} — the picture "
          f"stays in the refs folder as the attempt record; the slot can be filled "
          f"again only by naming it")
    return 0


def _show_voice(view: dict) -> None:
    """The voice block in words: its seats, its history, its profile."""
    counts = view["counts"]
    print(f"{view['subject']['type']}/{view['subject']['id']}: {view['subject']['name']} — "
          f"{counts['refs']} voice references, {counts['current']} current, "
          f"{counts['superseded']} superseded, {counts['stale']} predating a design change")
    for seat in view["seats"]:
        entry = seat["entry"]
        if entry is None:
            print(f"  {seat['family']}/{seat['slot']}: nothing current")
        else:
            stale = (f" (predates the design change of {entry['predates_design']})"
                     if entry.get("predates_design") else "")
            print(f"  {seat['family']}/{seat['slot']}: {entry['citation']} "
                  f"({entry.get('source', 'provided')}){stale}")
    if view["loose"]:
        print("  Loose (seated nowhere):")
        for entry in view["loose"]:
            mark = " (superseded)" if not entry["current"] else ""
            print(f"    {entry['citation']} ({entry.get('source', 'provided')}){mark}")
    for entry in view["refs"]:
        if not entry["current"] and entry.get("family"):
            sup = entry["superseded"]
            print(f"  (superseded: {entry['citation']} — replaced by "
                  f"{sup['replaced_by']})")
    profile = view["profile"]
    if profile is None:
        print("  profile: none built")
    else:
        print(f"  profile: {profile['state']} — {profile['embedder']}, built from "
              f"{profile['spread']['n_spans']} spans at {profile['built_at']}"
              + (f", confirmed by {profile['confirmed_by']}" if profile.get("confirmed_by")
                 else ""))
    if view["profile_history"]:
        print(f"  ({len(view['profile_history'])} earlier profile(s) in the history)")
    if view["design_changes"]:
        print("  design changes:")
        for change in view["design_changes"]:
            print(f"    {change['at']}: {change['detail']}")


def cmd_voice(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        view = voice_view(_store(args), type_id, subject_id)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(view, indent=1))
    else:
        _show_voice(view)
    return 0


def cmd_voice_add(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        doc = _op(lambda: _api(args).data_voice_add(
            type_id, subject_id, args.citation,
            family=args.family, slot=args.slot,
            source_kind=args.source, provenance=args.from_,
            by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["voice"], indent=1))
        return 0
    from depthdriver import audio_ingest
    audio_id, start, end = audio_ingest.parse_citation(args.citation)
    span = audio_ingest.span_at(store.game, audio_id, start, end)
    entry = next(e for e in doc["voice"]["refs"]
                 if e["audio"] == audio_id
                 and (e.get("span") or {}).get("start") == span["start"]
                 and (e.get("span") or {}).get("end") == span["end"])
    where = f" in {entry['family']}/{entry['slot']}" if entry.get("family") else ""
    print(f"seated {citation_of(entry)} in {type_id}/{subject_id}'s voice block{where}")
    return 0


def cmd_voice_profile(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_voice_profile(type_id, subject_id, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["voice"], indent=1))
        return 0
    profile = doc["voice"]["profile"]
    print(f"built {type_id}/{subject_id}'s voice profile: {profile['embedder']}, "
          f"{profile['spread']['n_spans']} enrolment spans, state proposed — "
          f"confirm it with voice-confirm when a person has heard it")
    return 0


def cmd_voice_confirm(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_voice_confirm(type_id, subject_id, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["voice"], indent=1))
        return 0
    profile = doc["voice"]["profile"]
    print(f"confirmed {type_id}/{subject_id}'s voice profile "
          f"(by {profile['confirmed_by']})")
    return 0


def _show_body_read(view: dict) -> None:
    step = view["step"]
    if not view["route_option"]:
        print(f"{view['type']}/{view['id']}: the {step} step declares no body route — "
              f"its subjects finish it on the mesh route, as always.")
        return
    print(f"{view['type']}/{view['id']}: {step} route: {view['route']}")
    read = view["read"]
    if read is None:
        print("  no sprite measures read stored")
        return
    state = "current" if view["read_current"] else "stale — the record has moved since it was taken"
    print(f"  sprite measures read ({state}), taken {read['taken_at']} by {read['taken_by'] or 'unknown'}:")
    for entry in read["measures"]:
        if "unmeasured" in entry:
            print(f"    {entry['id']}: UNMEASURED — {entry['unmeasured']}")
        else:
            src = entry["from"]
            print(f"    {entry['id']} ({entry['view']}): {entry['value']} — from "
                  f"{src['picture']}, {src['view_from']}")


def cmd_body_route(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        view = sprite_read_view(_store(args), type_id, subject_id, args.step)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(view, indent=1))
        return 0
    _show_body_read(view)
    return 0


def cmd_body_read(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_body_read(type_id, subject_id, args.step,
                                                    by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps((doc["sections"][args.step]).get("read"), indent=1))
        return 0
    read = doc["sections"][args.step]["read"]
    valued = sum(1 for e in read["measures"] if "value" in e)
    print(f"took {type_id}/{subject_id}'s sprite measures read on {args.step}: "
          f"{valued} of {len(read['measures'])} measures valued, "
          f"{len(read['measures']) - valued} unmeasured (named, with reasons) — "
          f"the step stands on it while its pictures and measure list stand")
    return 0


def cmd_voice_recast(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        doc = _op(lambda: _api(args).data_voice_recast(type_id, subject_id, args.detail,
                                                       by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["voice"], indent=1))
        return 0
    change = doc["voice"]["design_changes"][-1]
    print(f"recorded on {type_id}/{subject_id}'s voice: {change['detail']} — its "
          f"current references predate it, and its profile stands proposed again "
          f"if it was confirmed")
    return 0


def _show_voice_rule(store, type_id, rule, feed) -> None:
    """One voice Situation as voice-rules shows it: the sentence, then
    the references it would feed from the subject's block right now."""
    print(f"    {voice_rule_words(store.game, type_id, rule)}")
    if feed["fed"]:
        print(f"      feeds: {', '.join(f['citation'] for f in feed['fed'])}")
    else:
        print("      feeds: nothing right now")
    for name in feed["empty"]:
        print(f"      ({name} holds no current voice reference)")


def cmd_voice_rules(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        own = subject_voice_rules(store, type_id, subject_id)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps({"subject": own}, indent=1))
        return 0
    print(f"{type_id}/{subject_id}'s voice Situations (selection rules):")
    if own:
        for i, rule in enumerate(own, 1):
            print(f"  {i}.")
            _show_voice_rule(store, type_id, rule,
                             voice_rule_feed(store, type_id, subject_id, rule))
    else:
        print("  none of its own")
    return 0


def cmd_voice_rule_add(args) -> int:
    when = {}
    if args.step:
        when["step"] = args.step
    if args.kind:
        when["kind"] = args.kind
    if args.workflow:
        when["workflow"] = args.workflow
    rule = {"when": when, "use": [n.strip() for n in args.use.split(",") if n.strip()]}
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        doc = _op(lambda: _api(args).data_voice_rule_add(type_id, subject_id, rule, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["voice"], indent=1))
        return 0
    print(f"added to {type_id}/{subject_id}'s voice Situations: "
          f"{voice_rule_words(store.game, type_id, doc['voice']['ref_rules'][-1])}")
    return 0


def cmd_voice_rule_remove(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        before = subject_voice_rules(store, type_id, subject_id)
        doc = _op(lambda: _api(args).data_voice_rule_remove(type_id, subject_id, args.number,
                                                            by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc["voice"], indent=1))
        return 0
    gone = before[args.number - 1]
    print(f"removed from {type_id}/{subject_id}'s voice Situations: "
          f"{voice_rule_words(store.game, type_id, gone)}")
    return 0


def cmd_tags(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        result = tag_pool(_store(args), type_id, subject_id)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    for entry in result["tags"]:
        print(f"  {entry['tag']} (from {entry['name']})")
    if not result["tags"]:
        print("  (no tags)")
    return 0


def cmd_sheet_compose(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        views = {view: getattr(args, view) for view in ("front", "side", "back", "other")
                 if getattr(args, view)}
        spec = {"views": views, "details": args.detail or [],
                "lines": args.line or [], "height": args.height}
        row = _op(lambda: _api(args).data_sheet_compose(type_id, subject_id, spec,
                                                        by=args.by or who(load_host())))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(row, indent=1))
    else:
        print(f"sheet v{row['sheet']['version']} composed: {row['file']} "
              f"({len(row['sheet']['sources'])} source pictures)")
    return 0


def cmd_typeset(args) -> int:
    from depthdriver.style import typeset as typeset_mod
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        doc = store.load(subject_id)
        account = typeset_mod.typeset_panel(store.game, store, doc,
                                            args.step, args.panel,
                                            out=args.out)
    except (ValueError, typeset_mod.TypesetError) as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(account, indent=1))
    else:
        print(f"typeset {account['subject']} panel {account['panel']}: "
              f"{account['output']} "
              f"({len(account['lettering'])} lettering rows, "
              f"{len(account['details'])} detail objects read)")
    return 0


def cmd_effects(args) -> int:
    from depthdriver.style import effects as effects_mod
    try:
        type_id, subject_id = _split(args.subject)
        store = _store(args)
        doc = store.load(subject_id)
        account = effects_mod.effects_panel(store.game, store, doc,
                                             args.step, args.panel,
                                             out=args.out)
    except (ValueError, effects_mod.EffectsError) as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(account, indent=1))
    else:
        laid = sum(1 for e in account['effects']
                   if e.get('performed') == 'laid')
        print(f"effects {account['subject']} panel {account['panel']}: "
              f"{account['output']} "
              f"({laid} of {len(account['effects'])} effects laid over "
              f"the frame, the rest named in the account)")
    return 0


def cmd_sheet_lock(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        row = _op(lambda: _api(args).data_sheet_lock(type_id, subject_id,
                                                     by=args.by or who(load_host()),
                                                     version=args.version))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(row, indent=1))
    else:
        print(f"sheet v{row['sheet']['version']} locked by {row['sheet']['locked']['by']}")
    return 0


def cmd_sheet_unlock(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        row = _op(lambda: _api(args).data_sheet_unlock(type_id, subject_id,
                                                       version=args.version))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(row, indent=1))
    else:
        print(f"sheet v{row['sheet']['version']} unlocked")
    return 0


def cmd_sheet_verify(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        problems = _op(lambda: _api(args).data_sheet_verify(type_id, subject_id))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps({"ok": not problems, "problems": problems}, indent=1))
    elif problems:
        for problem in problems:
            print(f"  {problem}")
    else:
        print("sheets verify: every sheet matches its provenance")
    return 1 if problems else 0


def cmd_suggest_tags(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        result = suggest_tags(_store(args), type_id, subject_id, ollama_ask(load_host()))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    for tag in result["suggestions"]:
        print(f"  {tag}")
    if not result["suggestions"]:
        print("  (no suggestions)")
    print("Nothing was saved. To keep some, set the tags with dd data set "
          f"{type_id}/{subject_id} tags \"...\"")
    return 0


def cmd_flags(args) -> int:
    try:
        progression = load_progression(_store(args).game)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps({"flags": progression["flags"]}, indent=1))
        return 0
    for flag in progression["flags"]:
        stages = flag.get("stages") or []
        if stages:
            print(f"  {flag['id']}: stages {', '.join(stages)}")
        else:
            print(f"  {flag['id']}: a plain flag (set or not set)")
    if not progression["flags"]:
        print("  (no progression flags — declare them in depthdriver/progression.yaml)")
    return 0


def cmd_conditions(args) -> int:
    try:
        progression = load_progression(_store(args).game)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps({"conditions": progression["conditions"]}, indent=1))
        return 0
    for definition in progression["conditions"]:
        tree = {k: v for k, v in definition.items() if k != "id"}
        print(f"  {definition['id']}:")
        for line in json.dumps(tree, indent=2).splitlines():
            print(f"    {line}")
    if not progression["conditions"]:
        print("  (no conditions — declare them in depthdriver/progression.yaml)")
    return 0


def cmd_migrate_store(args) -> int:
    """Copy every subject record between the files store and the SQLite store.

    The marks document moves with the records — one storage system, nothing
    left behind in the old one. The source is only read; the copy refuses
    when the target already holds subjects, when both stores hold marks,
    or when the source's index disagrees with its record files, so two
    stores are never silently merged and drift is never carried silently. Whichever store a game uses day
    to day is still the game's `[storage]` choice — after migrating, set it
    (or rely on the rule that a store with data keeps its backend).
    """
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        raise SystemExit(f"{NAME}: {exc}") from None
    game = load_game(root)
    lay = Layout.real(game)
    files = FilesBackend(lay.subjects)
    sqlite = SqliteBackend(db_path_for(game, lay))
    source, target = (files, sqlite) if args.to == "sqlite" else (sqlite, files)
    src_marks = source.read_marks()
    if src_marks is not None and target.has_marks():
        print(f"{NAME}: both stores hold marks; refusing to merge them. Clear the "
              f"{target.kind} store's marks first, or leave the marks where they are.")
        return 1
    try:
        count = copy_store(source, target)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    where = sqlite.db_path if args.to == "sqlite" else lay.subjects
    print(f"copied {count} subject(s) from the {source.kind} store to the {target.kind} store ({where})")
    if src_marks is not None:
        target.write_marks(src_marks)
        if target.read_marks() != src_marks:
            print(f"{NAME}: the marks did not survive the copy into the {target.kind} store; "
                  f"the {source.kind} store is unchanged and still holds them")
            return 1
        print(f"copied {_marks_rows(src_marks)} mark row(s) and their notes into the {target.kind} store")
    print(f"the {source.kind} store is unchanged. To use the {target.kind} store from now on, "
          f"set backend = \"{target.kind}\" under [storage] in depthdriver.toml.")
    return 0


def cmd_changelog(args) -> int:
    try:
        from depthdriver.data.changelog import changelog_dir, write_changelog
        store = _store(args)
        result = write_changelog(store, roll_up=args.roll_up)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    folder = changelog_dir(store.game)
    print(f"wrote {len(result['files'])} changelog file(s) in {folder} "
          f"from {result['entries']} recorded change(s)")
    for year in result["rolled"]:
        print(f"rolled {year} into its archive file")
    for name in result["removed"]:
        print(f"removed stale {name}")
    return 0


def cmd_install_changelog_hook(args) -> int:
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        raise SystemExit(f"{NAME}: {exc}") from None
    from depthdriver.data.changelog import install_hook
    try:
        print(install_hook(load_game(root)))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    return 0


def cmd_export(args) -> int:
    try:
        path, doc = _op(lambda: _api(args).data_write_export())
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        print(f"wrote {path} ({len(doc['subjects'])} subjects)")
    return 0


def cmd_export_dataset(args) -> int:
    try:
        subject = _split(args.subject) if args.subject else None
        folder, doc = _op(lambda: _api(args).data_write_dataset(
            out=args.out, name=args.name, resolution=args.resolution,
            trigger=args.trigger, no_trigger=args.no_trigger,
            source=args.source, subject=subject,
            kohya=args.kohya, repeats=args.repeats))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        noun = "ref picture" if doc["source"] == "refs" else "approved picture"
        print(f"wrote {folder} ({len(doc['entries'])} {noun}(s), "
              f"{len(doc['excluded'])} left out — see manifest.md for what and why)")
        if doc.get("kohya"):
            k = doc["kohya"]
            print(f"wrote {folder / k['file']} (kohya dataset config: "
                  f"{k['repeats']} repeat(s), {k['instances']} training instance(s))")
        if not doc["entries"]:
            print(f"no subject has a {noun} yet, so the dataset holds no pictures")
    return 0


def cmd_export_send(args) -> int:
    try:
        store = _store(args)
        ids = []
        for address in args.subjects:
            type_id, subject_id = _split(address)
            doc = store.load(subject_id)
            if doc["type"] != type_id:
                raise ValueError(f"{subject_id} is a {doc['type']}, not a {type_id}")
            ids.append(subject_id)
        areas = ([a.strip() for a in args.areas.split(",") if a.strip()]
                 if args.areas else None)
        reports = _op(lambda: _api(args).data_send(ids, areas, bypass_hard=args.bypass))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(reports, indent=1))
    else:
        for report in reports:
            if report["sent"]:
                print(f"sent {report['type']}/{report['id']} to "
                      + ", ".join(report["sent"]))
            if report["path"]:
                print(f"  document: {report['path']}")
            for failure in report["failed"]:
                print(f"  {failure['target']} did not write: {failure['reason']}")
    return 1 if any(r["failed"] for r in reports) else 0


def cmd_train_lora(args) -> int:
    from pathlib import Path as _Path

    from depthdriver.data.train import prepare_run
    models: dict = {}
    for key, value in (("base", args.base_model), ("dit", args.dit), ("vae", args.vae),
                       ("text_encoder", args.text_encoder), ("clip_l", args.clip_l),
                       ("t5xxl", args.t5xxl), ("ae", args.ae)):
        if value:
            models[key] = value
    try:
        folder, record = prepare_run(
            _store(args) if args.subject else None,
            subject=_split(args.subject) if args.subject else None,
            dataset=_Path(args.dataset) if args.dataset else None,
            arch=args.arch, models=models,
            trainer=args.trainer, trainer_commit=args.trainer_commit,
            network_dim=args.network_dim, network_alpha=args.network_alpha,
            learning_rate=args.learning_rate, epochs=args.epochs, seed=args.seed,
            model_version=args.model_version, repeats=args.repeats,
            submit=not args.no_submit)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(record, indent=1))
    else:
        print(f"prepared {folder} (run record: run.json; the full argument "
              f"set: args.json; output: {record['output_name']}.safetensors)")
        if record["job"]:
            print(f"submitted as laptop-queue job {record['job']} — its output "
                  f"and train.log land in the run folder")
        else:
            print("not submitted (--no-submit): submit the run folder's "
                  "train.ps1 through the laptop queue to train")
    return 0


def cmd_register_lora(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        report = _op(lambda: _api(args).data_register_lora(
            type_id, subject_id, args.run, strength=args.strength, by=args.by))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        entry = report["entry"]
        print(f"registered {entry['name']} on {report['subject']} "
              f"(strength {entry['strength']}, trigger {entry['trigger']!r})")
        print(f"installed {report['installed']}")
        print(f"provenance: dataset {entry['dataset']}, run {entry['run']}")
    return 0


def cmd_export_subject(args) -> int:
    try:
        type_id, subject_id = _split(args.subject)
        out, report = _op(lambda: _api(args).data_export_subject(
            type_id, subject_id, out=args.out))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        print(f"wrote {out} — {report['subject']} as a travel bundle "
              f"({report['files']} file(s))")
        for name in report["missing"]:
            print(f"  named but not on disk, so not in the bundle: {name}")
        for name in report["outside"]:
            print(f"  named but outside the subject's folder, so not in the bundle: {name}")
    return 0


def cmd_import_subject(args) -> int:
    try:
        report = _op(lambda: _api(args).data_import_subject(args.bundle))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        prov = report["provenance"]
        print(f"imported {report['subject']} ({report['name']}) from "
              f"{prov.get('source_project')} ({prov.get('source_game')})")
        print(f"  files: {len(report['files_landed'])} landed, "
              f"{len(report['files_already_there'])} already there")
        for link in report["links_not_connected"]:
            print(f"  link not connected: {link['rel']} to {link['id']} — no such subject here")
        for other in report["pairs_not_connected"]:
            print(f"  checked pair not connected: {other} — no such subject here")
    return 0


def add_parser(sub) -> None:
    s = sub.add_parser("data", help="read and write game data: create subjects, facets, tags and typed links")
    s.add_argument("--project", "--game", dest="game", help="the project folder (default: this folder or its parents)")
    d = s.add_subparsers(dest="data_cmd", required=True)
    g = d.add_parser("get", help="show one subject, whole: facets, sections, prompts and links")
    g.add_argument("subject", help="the subject, as type/id")
    g.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    g.add_argument("--exclude", action="append", metavar="STREAM",
                   help="leave a named stream out of this read (the game names them in streams.yaml; repeat for several)")
    g.add_argument("--json", action="store_true", help="print the whole record")
    g.set_defaults(fn=cmd_get)
    n = d.add_parser("create", help="create a new subject of a type, blank or copied from a template subject")
    n.add_argument("type", help="the subject type, for example hero")
    n.add_argument("name", help="the new subject's name (its id comes from the name unless --id says otherwise)")
    n.add_argument("--id", help="the new subject's id (default: the name as a slug)")
    n.add_argument("--template", help="the id of a subject of the same type to copy")
    n.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    n.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    n.add_argument("--json", action="store_true", help="print the whole record")
    n.set_defaults(fn=cmd_create)
    rs = d.add_parser("remove-subject", help="remove a subject from the game: the links and pair records naming it come off the other records, links about it lose their about, and every former neighbour is flagged 'Might need a look' — never refused because other records link to it")
    rs.add_argument("subject", help="the subject, as type/id")
    rs.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rs.add_argument("--by", help="who removed it (default: [me] name in the host file)")
    rs.add_argument("--json", action="store_true", help="print the removal report")
    rs.set_defaults(fn=cmd_remove_subject)
    f = d.add_parser("find", help="list subjects by type, tag or name")
    f.add_argument("--type", help="only this type")
    f.add_argument("--tag", help="only subjects with this tag")
    f.add_argument("--name", help="only subjects whose name holds these words")
    f.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    f.add_argument("--json", action="store_true")
    f.set_defaults(fn=cmd_find)
    t = d.add_parser("set", help="set one facet field, for example lore.description; chain.edits for the subject's step changes; sections.<step>.<field> for one field of a step's own data; or pictures for the subject's picture registry. The prompts block (prompts.detail, prompts.steps) is legacy: stored and shown by get, but set does not write it and a run does not read it")
    t.add_argument("subject", help="the subject, as type/id")
    t.add_argument("path", help="facet.field, a list facet such as tags, chain.edits, sections.<step>.<field>, or pictures. Not prompts.detail or prompts.steps: that block is legacy — stored and shown, never read by a run")
    t.add_argument("value", help="the new value (JSON when it parses, else words; commas split a list facet; chain.edits wants a JSON list of changes)")
    t.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    t.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    t.add_argument("--json", action="store_true", help="print the whole record")
    t.set_defaults(fn=cmd_set)
    l = d.add_parser("link", help="link one subject to another")
    l.add_argument("subject", help="the subject, as type/id")
    l.add_argument("rel", help="relation, for example drops")
    l.add_argument("target", help="the other subject, as type/id")
    l.add_argument("--prop", action="append", help="a link value, key=value (repeat)")
    l.add_argument("--about", help="what the link is about, as type/id: a third subject the link concerns — the link is not to them, and nothing follows it to them")
    l.add_argument("--phase", type=int, help="make the link a phase of the pair's sequence: its place in the pair's story order (a positive whole number); a pair holds one phase per place, under any relation")
    l.add_argument("--phase-scope", help="what span the phase covers, in words (a work, a chapter range, an encounter); only with --phase")
    l.add_argument("--from-kind", action="store_true", help="the subject end names a kind, not the individual: the claim is of members of the subject's kind")
    l.add_argument("--to-kind", action="store_true", help="the target end names a kind, not the individual: the claim is of members of the target's kind")
    l.add_argument("--participation", help="the share this link carries in its claim: 'partial' — the rest is elsewhere and unstated, never a percentage")
    l.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    l.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    l.add_argument("--json", action="store_true", help="print the whole record")
    l.set_defaults(fn=cmd_link)
    lu = d.add_parser("link-update", help="replace the values a stored link carries (the link must already exist)")
    lu.add_argument("subject", help="the subject, as type/id")
    lu.add_argument("rel", help="relation, for example drops")
    lu.add_argument("target", help="the other subject, as type/id")
    lu.add_argument("--prop", action="append", help="a link value, key=value (repeat); the whole new set")
    lu.add_argument("--about", help="which link, when the pair carries several about different subjects: the one about this subject, as type/id")
    lu.add_argument("--phase", type=int, help="which link, when the pair's links stand at more than one place in its phases: the one at this place in the sequence")
    lu.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    lu.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    lu.add_argument("--json", action="store_true", help="print the whole record")
    lu.set_defaults(fn=cmd_link_update)
    h = d.add_parser("graph", help="show a subject and its neighbours")
    h.add_argument("subject", help="the subject, as type/id")
    h.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    h.add_argument("--json", action="store_true")
    h.set_defaults(fn=cmd_graph)
    k = d.add_parser("links", help="list links across the whole game by relation, subject, type or prop value")
    k.add_argument("--rel", help="only this relation")
    k.add_argument("--from", dest="from_ref", help="only links starting from this subject, as type/id")
    k.add_argument("--to", dest="to_ref", help="only links pointing at this subject, as type/id")
    k.add_argument("--from-type", help="only links starting from this type")
    k.add_argument("--to-type", help="only links pointing at this type")
    k.add_argument("--prop", help="only links carrying this prop; as name=value, only links whose prop equals it (or holds it, for a list prop like stance)")
    k.add_argument("--about", dest="about_ref", help="only links about this subject, as type/id: a mention query — the links whose subject matter it is, not the links pointing at it")
    k.add_argument("--phase", help="only links at a place in a pair's sequence: 'phased' (any phase), a phase number, or 'current' (each pair's latest phase, with standing links always included); unstated, every link answers")
    k.add_argument("--endpoint-kind", dest="endpoint_kind", help="only links with a kind-level end: 'from' (the starting end names a kind), 'to' (the target end does) or 'any'")
    k.add_argument("--participation", help="only links carrying this share in their claim: 'partial' — the one value participation takes")
    k.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    k.add_argument("--json", action="store_true")
    k.set_defaults(fn=cmd_links)
    pr = d.add_parser("pair", help="record a checked pair on a subject (a pair record, not a link): the pair was checked and this is what the check found")
    pr.add_argument("subject", help="the subject holding the record, as type/id")
    pr.add_argument("target", help="the other subject, as type/id")
    pr.add_argument("--claim", required=True, help="what the check found: absent, unattested, distinct or co-present")
    pr.add_argument("--about-rel", dest="about_rel", help="the relation the claim is about (must be declared in relations.yaml)")
    pr.add_argument("--scope", help="where the check looked, in words (for example 'comics and novel')")
    pr.add_argument("--note", help="the check's finding, in words")
    pr.add_argument("--source", help="where the check's evidence lives")
    pr.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    pr.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    pr.add_argument("--json", action="store_true", help="print the whole record")
    pr.set_defaults(fn=cmd_pair)
    prr = d.add_parser("pair-remove", help="remove a pair record between two subjects (from whichever side it is named)")
    prr.add_argument("subject", help="one subject of the pair, as type/id")
    prr.add_argument("target", help="the other subject, as type/id")
    prr.add_argument("--claim", help="which claim's record to remove (needed when the pair holds several)")
    prr.add_argument("--about-rel", dest="about_rel", help="only the record about this relation")
    prr.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    prr.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    prr.add_argument("--json", action="store_true", help="print the whole record")
    prr.set_defaults(fn=cmd_pair_remove)
    ps = d.add_parser("pairs", help="list pair records across the whole game by claim, relation or subject (checked pairs — never links)")
    ps.add_argument("--claim", help="only this claim: absent, unattested, distinct or co-present")
    ps.add_argument("--about-rel", dest="about_rel", help="only records about this relation")
    ps.add_argument("--from", dest="from_ref", help="only records held by this subject, as type/id")
    ps.add_argument("--with", dest="with_ref", help="only records about this subject, as type/id")
    ps.add_argument("--pair", help="everything checked about this pair, either direction, as type/id,type/id")
    ps.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    ps.add_argument("--json", action="store_true")
    ps.set_defaults(fn=cmd_pairs)
    u = d.add_parser("upload-lore", help="upload a markdown file as a lore subject")
    u.add_argument("file", help="the markdown file")
    u.add_argument("--name", help="the lore name (default: the file's first heading, else the file name)")
    u.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    u.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    u.add_argument("--json", action="store_true", help="print the whole record")
    u.set_defaults(fn=cmd_upload_lore)
    p = d.add_parser("tags", help="show the tags a prompt can reference for one subject")
    p.add_argument("subject", help="the subject, as type/id")
    p.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_tags)
    g2 = d.add_parser("suggest-tags", help="ask the local model for tag suggestions for one subject (saves nothing; accept with dd data set)")
    g2.add_argument("subject", help="the subject, as type/id")
    g2.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    g2.add_argument("--json", action="store_true")
    g2.set_defaults(fn=cmd_suggest_tags)
    r = d.add_parser("refs", help="show a subject's reference pool against its planned tree (families, slots, gaps)")
    r.add_argument("subject", help="the subject, as type/id")
    r.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    r.add_argument("--json", action="store_true", help="print the whole tree")
    r.set_defaults(fn=cmd_refs)
    rd = d.add_parser("refs-drift", help="measure a subject's reference pool — and any candidate pictures — against its locked references (the sample source and the identity family): palette, style register and face identity, with the departures named and the evidence shown; exits 1 when a picture has drifted")
    rd.add_argument("subject", help="the subject, as type/id")
    rd.add_argument("--candidate", action="append", metavar="FILE",
                    help="a picture not in the pool to measure against the locked references (repeatable)")
    rd.add_argument("--out", metavar="DIR",
                    help="write a drift heatmap for each drifting picture into this folder")
    rd.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rd.add_argument("--json", action="store_true", help="print the whole report")
    rd.set_defaults(fn=cmd_refs_drift)
    sp = d.add_parser("sheet-patterns", help="read subjects' pool sheets for a pattern that stands in one view of a sheet set and in no other (and, view by view, in one of a subject's sibling sheets): candidates with their measures, for a person's judgment; reads only and edits nothing")
    sp.add_argument("subject", nargs="?", help="one subject, as type/id (default: every subject in the store)")
    sp.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    sp.add_argument("--json", action="store_true", help="print the whole report")
    sp.set_defaults(fn=cmd_sheet_patterns)
    ra = d.add_parser("refs-add", help="add a picture to a subject's reference pool (copied into the subject's pool folder unless it already lives in the subject folder)")
    ra.add_argument("subject", help="the subject, as type/id")
    ra.add_argument("file", help="the picture's path on this machine")
    ra.add_argument("--family", help="the reference family to file it under (with --slot; default: the loose pool)")
    ra.add_argument("--slot", help="the slot in the family, for example front")
    ra.add_argument("--source", choices=SOURCES, default="provided",
                    help="where the picture came from (default: provided)")
    ra.add_argument("--replace", action="store_true",
                    help="write the new bytes over the pool file of the same name")
    ra.add_argument("--tag", action="append", metavar="WORD",
                    help="a tag for the entry: a word a classification of the pool is recorded in, that a run's pick can select by (repeat)")
    ra.add_argument("--plate", action="store_true",
                    help="file the picture as the subject's plate (kind: plate): its full-figure picture on a flat, keyable ground, that a scene's layers composite from; its form rides its --tag words")
    ra.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    ra.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    ra.add_argument("--json", action="store_true", help="print the record's refs")
    ra.set_defaults(fn=cmd_refs_add)
    rt = d.add_parser("refs-tag", help="record a sort on one standing pool entry: its tags — add words, remove words, or set the whole list (exactly one of --add, --remove, --set)")
    rt.add_argument("subject", help="the subject, as type/id")
    rt.add_argument("name", help="the ref's path in the record, or its file name")
    rt.add_argument("--add", action="append", metavar="WORD", help="a tag to add (repeat)")
    rt.add_argument("--remove", action="append", metavar="WORD", help="a tag to take off (repeat)")
    rt.add_argument("--set", action="append", metavar="WORD", help="the whole tag list, replacing what stands (repeat)")
    rt.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rt.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rt.add_argument("--json", action="store_true", help="print the record's refs")
    rt.set_defaults(fn=cmd_refs_tag)
    rpl = d.add_parser("refs-plate", help="mark one standing pool picture as the subject's plate (kind: plate): its full-figure picture on a flat, keyable ground, that a scene's layers composite from; --remove takes the mark off")
    rpl.add_argument("subject", help="the subject, as type/id")
    rpl.add_argument("name", help="the ref's path in the record, or its file name")
    rpl.add_argument("--remove", action="store_true", help="take the plate mark off the entry")
    rpl.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rpl.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rpl.add_argument("--json", action="store_true", help="print the record's refs")
    rpl.set_defaults(fn=cmd_refs_plate)
    rp = d.add_parser("refs-place", help="put one pool picture in a slot, or back in the loose pool (no --family)")
    rp.add_argument("subject", help="the subject, as type/id")
    rp.add_argument("name", help="the ref's path in the record, or its file name")
    rp.add_argument("--family", help="the reference family (with --slot)")
    rp.add_argument("--slot", help="the slot in the family, for example front")
    rp.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rp.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rp.add_argument("--json", action="store_true", help="print the record's refs")
    rp.set_defaults(fn=cmd_refs_place)
    rr = d.add_parser("refs-remove", help="take one picture out of a subject's pool (a copy the pool folder holds goes with it)")
    rr.add_argument("subject", help="the subject, as type/id")
    rr.add_argument("name", help="the ref's path in the record, or its file name")
    rr.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rr.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rr.add_argument("--json", action="store_true", help="print the record's refs")
    rr.set_defaults(fn=cmd_refs_remove)
    rs = d.add_parser("refs-seed", help="name one pool picture as the subject's sample source (also files it under identity when it sits loose)")
    rs.add_argument("subject", help="the subject, as type/id")
    rs.add_argument("name", help="the ref's path in the record, or its file name")
    rs.add_argument("--slot", default="front", help="the identity slot the sample depicts (default: front)")
    rs.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rs.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rs.add_argument("--json", action="store_true", help="print the record's refs")
    rs.set_defaults(fn=cmd_refs_seed)
    rsg = d.add_parser("refs-signature-add", help="declare one signature expression of a subject's own: a free-form name beyond the expressions family's core vocabulary, under which its portraits can then be filed (refs-add --family expressions --slot <name>)")
    rsg.add_argument("subject", help="the subject, as type/id")
    rsg.add_argument("name", help="the signature's name, a word like work-mode or kek-laugh")
    rsg.add_argument("--label", help="the signature's label, as the tree shows it (default: the name)")
    rsg.add_argument("--words", help="the fill words a generated fill for the signature is made from")
    rsg.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rsg.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rsg.add_argument("--json", action="store_true", help="print the record's refs")
    rsg.set_defaults(fn=cmd_refs_signature_add)
    rsr = d.add_parser("refs-signature-remove", help="take one of a subject's signature declarations away (pictures filed under it stay in the pool and read with the loose pool)")
    rsr.add_argument("subject", help="the subject, as type/id")
    rsr.add_argument("name", help="the signature's name")
    rsr.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rsr.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rsr.add_argument("--json", action="store_true", help="print the record's refs")
    rsr.set_defaults(fn=cmd_refs_signature_remove)
    rfs = d.add_parser("refs-families", help="show the reference families in force: the shipped set and this game's own declarations, each with where it comes from")
    rfs.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rfs.add_argument("--json", action="store_true", help="print the families as data")
    rfs.set_defaults(fn=cmd_refs_families)
    rfset = d.add_parser("refs-family-set", help="declare one reference family in the game's own ref-families.yaml, from a YAML file holding the family (an id, a label, the types it plans for, and its slots); a shipped family's id replaces the shipped one whole")
    rfset.add_argument("file", help="the YAML file holding the one family declaration")
    rfset.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rfset.add_argument("--json", action="store_true", help="print the family as written")
    rfset.set_defaults(fn=cmd_refs_family_set)
    rfrem = d.add_parser("refs-family-remove", help="take one family out of the game's own ref-families.yaml (a shipped family it replaced stands again; a shipped family itself can only be replaced, never removed)")
    rfrem.add_argument("family", help="the family's id")
    rfrem.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rfrem.add_argument("--json", action="store_true", help="print the outcome")
    rfrem.set_defaults(fn=cmd_refs_family_remove)
    rlf = d.add_parser("refs-lift-facet", help="lift a subject's hand-written references note (its refs facet's primary and pool prose) into real pool entries: the primary picture becomes the identity front and the sample source, the pool's pictures join the loose pool")
    rlf.add_argument("subject", help="the subject, as type/id")
    rlf.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rlf.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rlf.add_argument("--json", action="store_true", help="print the lift report")
    rlf.set_defaults(fn=cmd_refs_lift_facet)
    rig = d.add_parser("refs-ingest", help="file a harvested cell catalog (a CSV of subject, cell file and provenance rows) into the subjects' reference pools in bulk: every cell is reported as filed, already there, or refused with its reason")
    rig.add_argument("type", help="the type the catalog's subjects belong to, for example character")
    rig.add_argument("catalog", help="the cell catalog CSV (subject/character and file_path/cell columns; the remaining columns are each cell's provenance)")
    rig.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rig.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rig.add_argument("--json", action="store_true", help="print the ingest report")
    rig.set_defaults(fn=cmd_refs_ingest)
    rl = d.add_parser("refs-rules", help="show a subject's Situations (selection rules) — its own and its type's — each in words, with the pictures it would feed")
    rl.add_argument("subject", help="the subject, as type/id")
    rl.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rl.add_argument("--json", action="store_true", help="print both rule lists")
    rl.set_defaults(fn=cmd_refs_rules)
    rra = d.add_parser("refs-rule-add", help="add one Situation to a subject: when the run matches, it is fed the named families or slots (comma-separated, in order)")
    rra.add_argument("subject", help="the subject, as type/id")
    rra.add_argument("--step", help="the step the rule is for, for example portrait")
    rra.add_argument("--kind", help="the kind of run the rule is for, for example frames")
    rra.add_argument("--workflow", help="the workflow the rule is for, by id")
    rra.add_argument("--use", required=True, help="the families or slots to feed, comma-separated, in the order they should be fed")
    rra.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rra.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rra.add_argument("--json", action="store_true", help="print the record's refs")
    rra.set_defaults(fn=cmd_refs_rule_add)
    rrr = d.add_parser("refs-rule-remove", help="take one Situation off a subject, by the number refs-rules shows")
    rrr.add_argument("subject", help="the subject, as type/id")
    rrr.add_argument("number", type=int, help="the rule's number, as refs-rules shows it (the first is 1)")
    rrr.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rrr.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rrr.add_argument("--json", action="store_true", help="print the record's refs")
    rrr.set_defaults(fn=cmd_refs_rule_remove)
    ras = d.add_parser("refs-associations", help="show the ref associations: the refs: declarations workflows and bricks carry — the pictures they declare they work from, which runs through them are fed automatically (with --subject, what each would feed from that subject's pool)")
    ras.add_argument("--workflow", help="show one workflow's declaration, by id")
    ras.add_argument("--brick", help="show one brick's declaration, by name (paperdoll or paperdoll@1)")
    ras.add_argument("--step", help="with --brick: show one named step's declaration instead of the whole brick's")
    ras.add_argument("--subject", help="also answer what each association would feed, for this subject (type/id)")
    ras.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    ras.add_argument("--json", action="store_true", help="print the declarations as data")
    ras.set_defaults(fn=cmd_refs_associations)
    rf = d.add_parser("refs-fill", help="grow a subject's planned ref tree from its sample source: every gap worth filling is made, judged by the ref-fill checks (with the tune repair chance), and lands as a proposed fill — approve it into the pool with refs-fill-approve")
    rf.add_argument("subject", help="the subject, as type/id")
    rf.add_argument("--only", help="fill only these families or slots, comma-separated (default: every gap worth filling; naming a slot is also the way back into one whose fill you rejected)")
    rf.add_argument("--turns", type=int, help="tune repair turns per fill (default: the tune loop's own)")
    rf.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rf.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rf.add_argument("--json", action="store_true", help="print the run's report")
    rf.set_defaults(fn=cmd_refs_fill)
    rfl = d.add_parser("refs-fills", help="show a subject's generated fills: what waits for your word, what landed, and the attempts with their reasons")
    rfl.add_argument("subject", help="the subject, as type/id")
    rfl.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rfl.add_argument("--json", action="store_true", help="print the fill records")
    rfl.set_defaults(fn=cmd_refs_fills)
    rfa = d.add_parser("refs-fill-approve", help="approve one waiting fill into the pool (name it by its path, file name, or family/slot)")
    rfa.add_argument("subject", help="the subject, as type/id")
    rfa.add_argument("name", help="the fill's path in the record, its file name, or family/slot")
    rfa.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rfa.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rfa.add_argument("--json", action="store_true", help="print the record's refs")
    rfa.set_defaults(fn=cmd_refs_fill_approve)
    rfr = d.add_parser("refs-fill-reject", help="reject one waiting fill, with the reason — the reason is kept on the slot, and the slot is only filled again when named")
    rfr.add_argument("subject", help="the subject, as type/id")
    rfr.add_argument("name", help="the fill's path in the record, its file name, or family/slot")
    rfr.add_argument("reason", help="why the fill is wrong, in your words")
    rfr.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rfr.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    rfr.add_argument("--json", action="store_true", help="print the record's refs")
    rfr.set_defaults(fn=cmd_refs_fill_reject)
    v = d.add_parser("voice", help="show a subject's voice block: its references and their seats, the references predating a design change, its Situations, and its voice profile")
    v.add_argument("subject", help="the subject, as type/id")
    v.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    v.add_argument("--json", action="store_true", help="print the voice view as JSON")
    v.set_defaults(fn=cmd_voice)
    va = d.add_parser("voice-add", help="seat one voice reference on a subject: a span of ingested audio cited as audio-id@MM:SS-MM:SS, in a family slot (enrolment, performance or reference) or loose; seating into an occupied slot supersedes its current entry, and superseding an enrolment reference is a voice design change")
    va.add_argument("subject", help="the subject, as type/id")
    va.add_argument("citation", help="the span cited, as audio-id@MM:SS-MM:SS")
    va.add_argument("--family", help="the voice family (with --slot): enrolment, performance or reference")
    va.add_argument("--slot", help="the slot in the family, a name like anchor")
    va.add_argument("--source", default="provided", help="where the reference came from: provided, generated, kept or external (default provided)")
    va.add_argument("--from", dest="from_", help="where this reference came from, in words, recorded on the entry")
    va.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    va.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    va.add_argument("--json", action="store_true", help="print the record's voice block")
    va.set_defaults(fn=cmd_voice_add)
    vp = d.add_parser("voice-profile", help="build a subject's voice profile from its current enrolment references (through the host file's [embedder] provider) and store it proposed, superseding any profile standing into the block's history")
    vp.add_argument("subject", help="the subject, as type/id")
    vp.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    vp.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    vp.add_argument("--json", action="store_true", help="print the record's voice block")
    vp.set_defaults(fn=cmd_voice_profile)
    vc = d.add_parser("voice-confirm", help="confirm a subject's proposed voice profile: a person's word that it is the voice's enrolment anchor")
    vc.add_argument("subject", help="the subject, as type/id")
    vc.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    vc.add_argument("--by", help="who is confirming (default: [me] name in the host file)")
    vc.add_argument("--json", action="store_true", help="print the record's voice block")
    vc.set_defaults(fn=cmd_voice_confirm)
    vr = d.add_parser("voice-recast", help="record a voice design change on a subject by hand — a recast, a new synthetic voice, a new direction: its current references are stamped as predating it and a confirmed profile drops back to proposed")
    vr.add_argument("subject", help="the subject, as type/id")
    vr.add_argument("detail", help="what moved, in your words — for example 'recast: a new voice actor'")
    vr.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    vr.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    vr.add_argument("--json", action="store_true", help="print the record's voice block")
    vr.set_defaults(fn=cmd_voice_recast)
    vrl = d.add_parser("voice-rules", help="show a subject's voice Situations (selection rules), each in words, with the references it would feed from the subject's voice block right now")
    vrl.add_argument("subject", help="the subject, as type/id")
    vrl.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    vrl.add_argument("--json", action="store_true", help="print the rules as JSON")
    vrl.set_defaults(fn=cmd_voice_rules)
    vra = d.add_parser("voice-rule-add", help="add one voice Situation to a subject: when the run matches, it is fed the named voice families or slots (comma-separated, in order)")
    vra.add_argument("subject", help="the subject, as type/id")
    vra.add_argument("--step", help="only for runs of this step of the subject's type")
    vra.add_argument("--kind", help="only for runs of this kind (a workflow kind)")
    vra.add_argument("--workflow", help="only for runs using this workflow")
    vra.add_argument("--use", required=True, help="the voice families or slots to feed, comma-separated, like enrolment or enrolment/anchor,performance")
    vra.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    vra.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    vra.add_argument("--json", action="store_true", help="print the record's voice block")
    vra.set_defaults(fn=cmd_voice_rule_add)
    vrr = d.add_parser("voice-rule-remove", help="take one voice Situation off a subject, by the number voice-rules shows")
    vrr.add_argument("subject", help="the subject, as type/id")
    vrr.add_argument("number", type=int, help="the Situation's number in voice-rules (the first is 1)")
    vrr.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    vrr.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    vrr.add_argument("--json", action="store_true", help="print the record's voice block")
    vrr.set_defaults(fn=cmd_voice_rule_remove)
    br = d.add_parser("body-route", help="show a subject's body route: whether the step offers the route option, the route its record names (mesh or sprite), and its sprite measures read with each measure's value and provenance or its unmeasured reason")
    br.add_argument("subject", help="the subject, as type/id")
    br.add_argument("--step", default="body", help="the step whose route to show (default body)")
    br.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    br.add_argument("--json", action="store_true", help="print the body route view as JSON")
    br.set_defaults(fn=cmd_body_route)
    bt = d.add_parser("body-read", help="take a sprite-route subject's measures read: measure its approved body pictures where they stand and store the read on the record — each listed measure valued from a named picture and view, or unmeasured with the reason; the body step then finishes on the read while its pictures and measure list stand")
    bt.add_argument("subject", help="the subject, as type/id")
    bt.add_argument("--step", default="body", help="the step to take the read on (default body)")
    bt.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    bt.add_argument("--by", help="who wrote it (default: [me] name in the host file)")
    bt.add_argument("--json", action="store_true", help="print the stored read")
    bt.set_defaults(fn=cmd_body_read)
    fl = d.add_parser("flags", help="show the game's progression flags (definitions in depthdriver/progression.yaml; which are set is the game's save state)")
    fl.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    fl.add_argument("--json", action="store_true")
    fl.set_defaults(fn=cmd_flags)
    co = d.add_parser("conditions", help="show the game's named compound conditions (the check trees content names by key and the game evaluates)")
    co.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    co.add_argument("--json", action="store_true")
    co.set_defaults(fn=cmd_conditions)
    x = d.add_parser("export", help="regenerate the game's data file (subjects, facets, links, pair records and the decision-name index) in the export folder")
    x.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    x.add_argument("--json", action="store_true", help="print the export document")
    x.set_defaults(fn=cmd_export)
    ds = d.add_parser("export-dataset", help="build a LoRA training dataset (matte squares, captions, manifest) from the game's approved pictures, or from its subjects' ref pools with --source refs")
    ds.add_argument("--out", help="the dataset folder (default: depthdriver/datasets/<name> in the game)")
    ds.add_argument("--name", help="the dataset's name (default: its trigger word)")
    ds.add_argument("--resolution", type=int, default=1024, choices=(512, 768, 1024),
                    help="the largest square size pictures are rendered at (default 1024)")
    ds.add_argument("--trigger", help="the trigger word that begins every caption (default: <game>_style, or the subject's name with --subject)")
    ds.add_argument("--no-trigger", action="store_true", help="no trigger word in the captions")
    ds.add_argument("--source", choices=("pictures", "refs"), default="pictures",
                    help="where the pictures come from: the game's approved generated pictures (default), or the subjects' ref pools")
    ds.add_argument("--subject", help="scope the dataset to one subject, as type/id (for example npc/ikael)")
    ds.add_argument("--kohya", action="store_true", help="also write the kohya sd-scripts dataset config (dataset_config.toml) into the dataset folder, so a trainer can read the set as it stands")
    ds.add_argument("--repeats", type=int, default=None, help="the kohya subset's repeats (default: enough for about 300 training instances); only with --kohya")
    ds.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    ds.add_argument("--json", action="store_true", help="print the dataset manifest")
    ds.set_defaults(fn=cmd_export_dataset)
    xe = d.add_parser("export-send", help="send subjects to the game's delivery targets (the [export] targets list): the Godot subject export and index, the plain-files folders — the send the studio's step performs, driven from the command line")
    xe.add_argument("subjects", nargs="+", help="the subjects to send, each as type/id")
    xe.add_argument("--areas", help="send only these areas, comma-separated (default: every area each subject has)")
    xe.add_argument("--bypass", action="store_true", help="send even when a subject carries a hard redo flag")
    xe.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    xe.add_argument("--json", action="store_true", help="print the send report")
    xe.set_defaults(fn=cmd_export_send)
    tl = d.add_parser("train-lora", help="prepare a LoRA training run from a subject's ref-pool dataset (refreshed through export-dataset --kohya) or a dataset folder, and submit it as one laptop-queue job: the run folder beside the dataset holds the dataset config, the full argument set, the job script and the run record")
    tl.add_argument("subject", nargs="?", help="the subject, as type/id (its ref-pool dataset is refreshed and trained); omit with --dataset")
    tl.add_argument("--dataset", help="a dataset folder to train as it stands (its manifest must carry the kohya config); omit with a subject")
    tl.add_argument("--arch", required=True, choices=("sdxl", "flux1", "flux2-klein"), help="the base model's architecture: sdxl and flux1 route to kohya sd-scripts, flux2-klein to musubi-tuner")
    tl.add_argument("--model-version", help="the FLUX.2 model version (default: klein-base-4b, from the runner's config)")
    tl.add_argument("--base-model", help="the base model path (sdxl/flux1 routes; default: the host file's [train] section)")
    tl.add_argument("--dit", help="the FLUX.2 DiT path (flux2-klein route; default: the host file's [train] section)")
    tl.add_argument("--vae", help="the FLUX.2 autoencoder path (flux2-klein route; default: the host file's [train] section)")
    tl.add_argument("--text-encoder", help="the FLUX.2 text encoder path (flux2-klein route; default: the host file's [train] section)")
    tl.add_argument("--clip-l", help="the FLUX.1 CLIP-L path (flux1 route; default: the host file's [train] section)")
    tl.add_argument("--t5xxl", help="the FLUX.1 T5-XXL path (flux1 route; default: the host file's [train] section)")
    tl.add_argument("--ae", help="the FLUX.1 autoencoder path (flux1 route; default: the host file's [train] section)")
    tl.add_argument("--trainer", help="the trainer checkout path (sd-scripts or musubi-tuner, by architecture; default: the host file's [train] section)")
    tl.add_argument("--trainer-commit", help="the commit the trainer checkout must stand at; the job refuses a moved checkout (default: the host file's pin, if one stands)")
    tl.add_argument("--network-dim", type=int, help="the LoRA network dim (default: the runner's config for the architecture)")
    tl.add_argument("--network-alpha", type=float, help="the LoRA network alpha (default: the runner's config)")
    tl.add_argument("--learning-rate", type=float, help="the learning rate (default: the runner's config)")
    tl.add_argument("--epochs", type=int, help="the training epochs (default: the runner's config)")
    tl.add_argument("--seed", type=int, help="the training seed (default: the runner's config)")
    tl.add_argument("--repeats", type=int, help="the kohya subset's repeats for a subject's dataset refresh (default: enough for about 300 training instances)")
    tl.add_argument("--no-submit", action="store_true", help="prepare the run folder and submit nothing")
    tl.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    tl.add_argument("--json", action="store_true", help="print the run record")
    tl.set_defaults(fn=cmd_train_lora)
    rl = d.add_parser("register-lora", help="register a training run's trained LoRA onto its subject: install the run folder's .safetensors into ComfyUI's models/loras under its recorded name and write the registration (name, strength, trigger, dataset and run citations) onto the subject record, so the subject's runs compose with its own LoRA heading the list")
    rl.add_argument("subject", help="the subject, as type/id")
    rl.add_argument("--run", required=True, help="the training run folder (from dd data train-lora) whose output is registered")
    rl.add_argument("--strength", type=float, default=None, help="the strength composition applies the LoRA at (default 1.0); the record's value is what composition reads thereafter")
    rl.add_argument("--by", help="who registered it (default: [me] name in the host file)")
    rl.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    rl.add_argument("--json", action="store_true", help="print the registration report")
    rl.set_defaults(fn=cmd_register_lora)
    xs = d.add_parser("export-subject", help="export one subject as a portable bundle folder, for import into another project (its whole record and the files in its folder)")
    xs.add_argument("subject", help="the subject, as type/id")
    xs.add_argument("--out", help="the bundle folder (default: <subject>.subject in the export folder)")
    xs.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    xs.add_argument("--json", action="store_true", help="print the export report")
    xs.set_defaults(fn=cmd_export_subject)
    xi = d.add_parser("import-subject", help="import a subject bundle (from dd data export-subject) into this game: the subject lands whole, its links connect to the subjects this game holds, and the rest are named, never invented")
    xi.add_argument("bundle", help="the bundle folder")
    xi.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    xi.add_argument("--json", action="store_true", help="print the import report")
    xi.set_defaults(fn=cmd_import_subject)
    m = d.add_parser("migrate-store", help="copy every subject record and the marks between the files store and the SQLite store (the target must be empty)")
    m.add_argument("--to", choices=("files", "sqlite"), required=True, help="which store to copy into")
    m.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    m.set_defaults(fn=cmd_migrate_store)
    c = d.add_parser("changelog", help="regenerate the readable subject changelog (SQLite store) from its change record")
    c.add_argument("--roll-up", action="store_true",
                   help="first roll every year that ended at least [storage] changelog_keep_months ago into its archive file")
    c.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    c.set_defaults(fn=cmd_changelog)
    h = d.add_parser("install-changelog-hook", help="install the opt-in git pre-commit hook that regenerates the changelog when the SQLite store is committed")
    h.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    h.set_defaults(fn=cmd_install_changelog_hook)
    shc = d.add_parser("sheet-compose", help="compose (or recompose) a subject's portable character reference sheet from its pictures and register it on the subject's record")
    shc.add_argument("subject", help="the subject, as type/id")
    shc.add_argument("--front", help="the front view picture (default: the registry's front still)")
    shc.add_argument("--side", help="the side view picture")
    shc.add_argument("--back", help="the back view picture")
    shc.add_argument("--other", help="a fourth view picture")
    shc.add_argument("--detail", action="append", metavar="FILE", help="a detail picture for the sheet's details strip (repeatable, up to four)")
    shc.add_argument("--line", action="append", metavar="TEXT", help="an identity line typeset on the sheet (repeatable; default: the subject's name and kind)")
    shc.add_argument("--height", help="the subject's height, typeset as the sheet's scale line, for example '2 ft (61 cm)'")
    shc.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    shc.add_argument("--by", help="who composed it (default: [me] name in the host file)")
    shc.add_argument("--json", action="store_true", help="print the sheet's registry row")
    shc.set_defaults(fn=cmd_sheet_compose)
    ts = d.add_parser("typeset", help="typeset one story-scene panel: render its declared lettering rows and standing detail objects onto its approved picture, deterministically, and write the typeset still beside the picture (issue #2895)")
    ts.add_argument("subject", help="the subject, as type/id")
    ts.add_argument("--step", default="panels", help="the panels step (default: panels)")
    ts.add_argument("--panel", required=True, help="the panel row to typeset")
    ts.add_argument("--out", help="write the typeset still here, under the game root (default: beside the panel's picture, as <name>.typeset.png)")
    ts.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    ts.add_argument("--json", action="store_true", help="print the render's account")
    ts.set_defaults(fn=cmd_typeset)
    fx = d.add_parser("effects", help="lay one story-scene panel's declared effects over its approved picture: each over-frame effect resolved from its source (standing art, a declared plate, or a procedural render) and blended at its declared strength, deterministically, writing the effects still beside the picture (issue #2897)")
    fx.add_argument("subject", help="the subject, as type/id")
    fx.add_argument("--step", default="panels", help="the panels step (default: panels)")
    fx.add_argument("--panel", required=True, help="the panel row whose effects to lay")
    fx.add_argument("--out", help="write the effects still here, under the game root (default: beside the panel's picture, as <name>.effects.png)")
    fx.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    fx.add_argument("--json", action="store_true", help="print the laying's account")
    fx.set_defaults(fn=cmd_effects)
    shl = d.add_parser("sheet-lock", help="lock a subject's reference sheet: frozen against silent change until deliberately unlocked")
    shl.add_argument("subject", help="the subject, as type/id")
    shl.add_argument("--version", type=int, help="which sheet version (default: the latest)")
    shl.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    shl.add_argument("--by", help="who locked it (default: [me] name in the host file)")
    shl.add_argument("--json", action="store_true", help="print the sheet's registry row")
    shl.set_defaults(fn=cmd_sheet_lock)
    shu = d.add_parser("sheet-unlock", help="unlock a subject's locked reference sheet so a recompose can replace it")
    shu.add_argument("subject", help="the subject, as type/id")
    shu.add_argument("--version", type=int, help="which sheet version (default: the latest)")
    shu.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    shu.add_argument("--json", action="store_true", help="print the sheet's registry row")
    shu.set_defaults(fn=cmd_sheet_unlock)
    shv = d.add_parser("sheet-verify", help="audit a subject's reference sheets against their provenance (the sheet file's hash and every source's); exits 1 on any drift")
    shv.add_argument("subject", help="the subject, as type/id")
    shv.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
    shv.add_argument("--json", action="store_true", help="print the problems as JSON")
    shv.set_defaults(fn=cmd_sheet_verify)
