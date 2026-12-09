"""The Build list: what to build or fix next, generated, never hand-edited.

  game     <game>/depthdriver/BUILD.md from the workflow catalog, the game's marks and depthdriver.toml:
           Broken (with notes), Not marked yet, Missing, the game's seams, open spec items, then step and action notes.
           Each section's rows are split by hardware need (the same split as the roadmap: no hardware
           needed vs needs a GPU / ComfyUI); every row carries its `needs`, and each section carries
           `groups` so the studio's Build page renders the same subgroups.
  roadmap  DepthDriver's docs/ROADMAP.md from the catalogs alone (no game marks). The roadmap
           covers the current line only: a workflow or action is a roadmap piece while the
           milestone it arrived in (its port) is declared in spec.yaml. When a completed line
           is cleaned out of the spec, its pieces leave the roadmap with it; the port stays on
           the catalog entry as history, and the line's frozen archive in docs/ keeps its list.
Output is deterministic (no clock), so `dd build-list --check` can fail CI when a file is stale.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from depthdriver import PKG_DIR, yamlio
from depthdriver.config.load import Game

from . import catalog, chain, flow

SPEC_FILE = PKG_DIR / "catalog" / "spec.yaml"
ROADMAP_NAME = "ROADMAP.md"


@lru_cache(maxsize=None)
def spec() -> dict:
    return dict(yamlio.load(SPEC_FILE))  # type: ignore[arg-type]


def open_items(*, roadmap: bool) -> list[dict]:
    """Open spec items: everything not done, with its state (open, in progress, pending verification).
    roadmap_only items appear on docs/ROADMAP.md, not on a game's Build list."""
    items = [i for i in spec().get("items") or [] if i.get("status", "open") != "done"]
    if roadmap:
        return items
    return [i for i in items if not i.get("roadmap_only")]


# Milestone and spec-item states, in the words the roadmap and the Build list show.
MILESTONE_STATES = {"done": "Done", "in-progress": "In Progress", "pending-verification": "Pending Verification", "planned": ""}
ITEM_STATES = {"open": "", "in-progress": "in progress", "pending-verification": "pending verification", "done": ""}
NEEDS_WORDS = {"none": "No hardware needed", "gpu": "Needs a GPU / ComfyUI"}
# Order of unscheduled spec items on the roadmap: high first. Areas are the ones spec.yaml documents.
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
SPEC_AREAS = ("foundations", "studio", "agents", "art", "hardware")


def needs_of(entry: dict, kind: str, entry_id: str) -> str:
    """Hardware need of one catalog entry: none (buildable and verifiable here or in practice mode)
    or gpu (needs a real card and ComfyUI to run or confirm). Actions follow their gpu flag (the job
    lock) unless needs is set outright, where gpu does not answer the question. A missing value is
    an error, so a new entry cannot sneak in unlabelled."""
    needs = entry.get("needs")
    if needs is None and kind == "action":
        if "gpu" not in entry:
            raise ValueError(f"action {entry_id} has no gpu flag")
        needs = "gpu" if entry["gpu"] else "none"
    if needs not in ("none", "gpu"):
        raise ValueError(f"{kind} {entry_id} has no needs (none or gpu)")
    return needs


def _progress_bar(done: int, total: int, width: int) -> str:
    """A text progress bar that renders on GitHub: filled blocks for the done share, light ones for the rest."""
    if total <= 0:
        return ""
    filled = min(width, int(done * width / total + 0.5))
    return "█" * filled + "░" * (width - filled)


def _needs_clause(needs: str) -> str:
    """The hardware wait as a clause inside a sentence: 'no hardware needed' / 'needs a GPU / ComfyUI'."""
    words = NEEDS_WORDS[needs]
    return words[0].lower() + words[1:]


def _group_order(keys: list) -> list:
    """Milestones in plan order (as listed in spec.yaml, then any extras), with Not scheduled (None) last."""
    miles = list(spec().get("milestones") or {})
    extra = sorted({k for k in keys if k is not None and k not in miles})
    return miles + extra + [None]


def _on_roadmap(entry: dict) -> bool:
    """Whether a workflow or action is a piece of the current roadmap: its port (the milestone
    it arrived in) is one of the milestones spec.yaml declares. Ports of cleaned-out lines stay
    on their catalog entries as history — the MCP server and the studio still show them — but
    their pieces no longer count or list here; the line's archive in docs/ keeps them."""
    return entry.get("port") in (spec().get("milestones") or {})


def _milestone_units(milestone: str | None) -> tuple[int, int]:
    """(done, total) over every piece of work that belongs to one milestone (None = not scheduled):
    spec items by their milestone, workflows and actions by their port (the milestone they arrive in).
    A spec item counts done by its status, a workflow by being saved, an action by being wired."""
    done = total = 0
    for i in spec().get("items") or []:
        if i.get("milestone") == milestone:
            total += 1
            done += i.get("status", "open") == "done"
    for w in catalog.workflows():
        if w.get("port") == milestone:
            total += 1
            done += catalog.workflow_file_state(w) != "missing"
    for s in catalog.actions().values():
        if s.get("port") == milestone:
            total += 1
            done += bool(s.get("wired"))
    return done, total


def milestone_state(milestone: str) -> str:
    """The milestone's state word ('' when planned)."""
    state = (spec().get("milestone_states") or {}).get(milestone, "planned")
    return MILESTONE_STATES.get(state, "")


def item_bits(item: dict) -> list[str]:
    """The parenthetical bits for one spec item: milestone, roadmap-only, and its state when it is not plain open."""
    bits = [item["milestone"] or "not scheduled"]
    if item.get("roadmap_only"):
        bits.append("roadmap only")
    state = ITEM_STATES.get(item.get("status", "open"), "")
    if state:
        bits.append(state)
    return bits


def roadmap_item_bits(item: dict) -> list[str]:
    """The parenthetical bits for one spec item on the roadmap: the milestone lives in the group heading,
    so only roadmap-only, state, and (for unscheduled items) priority and area show."""
    bits = []
    if item.get("roadmap_only"):
        bits.append("roadmap only")
    state = ITEM_STATES.get(item.get("status", "open"), "")
    if state:
        bits.append(state)
    if item.get("milestone") is None:
        if item.get("priority"):
            bits.append(f"{item['priority']} priority")
        if item.get("area"):
            bits.append(f"area: {item['area']}")
    return bits


def _spec_paren(item: dict) -> str:
    """A spec item's parenthetical: its id, then the bits (roadmap-only, state, and for unscheduled
    items priority and area). Shared by the roadmap's remaining and done rows."""
    bits = roadmap_item_bits(item)
    return f"`{item['id']}`" + (f", {', '.join(bits)}" if bits else "")


def _remaining_entries() -> list[tuple[str | None, str]]:
    """The remaining work as (milestone, row) pairs, in the order to do it: milestone by milestone
    (plan order, Not scheduled last); inside a milestone, spec items first, then workflows not saved
    yet, then actions not wired yet; inside a family, the work that needs no hardware first.
    Unscheduled spec items order high priority first (catalog order inside a priority)."""
    entries: list[tuple[str | None, int, int, int, str]] = []  # milestone, family, needs, sequence, row
    items = [i for i in spec().get("items") or [] if i.get("status", "open") != "done"]
    nulls = sorted([i for i in items if i.get("milestone") is None],
                   key=lambda i: PRIORITY_ORDER.get(i.get("priority"), 1))
    ordered = [i for i in items if i.get("milestone") is not None] + nulls
    for seq, i in enumerate(ordered):
        needs = needs_of(i, "spec item", i["id"])
        entries.append((i.get("milestone"), 0, 0 if needs == "none" else 1, seq,
                        f"**{i['title']}** — {_needs_clause(needs)} ({_spec_paren(i)}): {i['want']}"))
    for seq, w in enumerate(catalog.workflows()):
        if catalog.workflow_file_state(w) != "missing" or not _on_roadmap(w):
            continue
        needs = needs_of(w, "workflow", w["id"])
        entries.append((w.get("port"), 1, 0 if needs == "none" else 1, seq,
                        f"**{w['label']}** — workflow not saved yet, {_needs_clause(needs)} "
                        f"(`{w['id']}`, {w['kind']})"))
    for seq, (a, s) in enumerate(sorted(catalog.actions().items())):
        if s.get("wired") or not _on_roadmap(s):
            continue
        needs = needs_of(s, "action", a)
        entries.append((s.get("port"), 2, 0 if needs == "none" else 1, seq,
                        f"**{s['label']}** — action not wired yet, {_needs_clause(needs)} (`{a}`)"))
    by_milestone: dict[str | None, list[tuple[int, int, int, str]]] = {}
    for milestone, family, need, seq, row in entries:
        by_milestone.setdefault(milestone, []).append((family, need, seq, row))
    out: list[tuple[str | None, str]] = []
    for m in _group_order(list(by_milestone)):
        for _family, _need, _seq, row in sorted(by_milestone.get(m) or []):
            out.append((m, row))
    return out


def _done_entries() -> list[tuple[str | None, str]]:
    """The finished work as (milestone, row) pairs, grouped like the remaining work: spec items done,
    workflows saved, actions wired, each a checked-off line with its title first and its id after."""
    entries: list[tuple[str | None, int, int, str]] = []  # milestone, family, sequence, row
    for seq, i in enumerate(spec().get("items") or []):
        if i.get("status", "open") != "done":
            continue
        bits = ["roadmap only"] if i.get("roadmap_only") else []
        paren = f"`{i['id']}`" + (f", {', '.join(bits)}" if bits else "")
        entries.append((i.get("milestone"), 0, seq, f"- [x] **{i['title']}** ({paren})"))
    for seq, w in enumerate(catalog.workflows()):
        if catalog.workflow_file_state(w) == "missing" or not _on_roadmap(w):
            continue
        entries.append((w.get("port"), 1, seq, f"- [x] **{w['label']}** (`{w['id']}`, workflow, {w['kind']})"))
    for seq, (a, s) in enumerate(sorted(catalog.actions().items())):
        if not s.get("wired") or not _on_roadmap(s):
            continue
        entries.append((s.get("port"), 2, seq, f"- [x] **{s['label']}** (`{a}`, action)"))
    by_milestone: dict[str | None, list[tuple[int, int, str]]] = {}
    for milestone, family, seq, row in entries:
        by_milestone.setdefault(milestone, []).append((family, seq, row))
    out: list[tuple[str | None, str]] = []
    for m in _group_order(list(by_milestone)):
        for _family, _seq, row in sorted(by_milestone.get(m) or []):
            out.append((m, row))
    return out


def spec_problems() -> list[str]:
    """Problems in spec.yaml the schema cannot see: states for milestones that do not exist, and items on unknown milestones."""
    sp = spec()
    out = []
    for m in (sp.get("milestone_states") or {}):
        if m not in (sp.get("milestones") or {}):
            out.append(f"spec.yaml: milestone_states {m!r} is not a milestone")
    for i in sp.get("items") or []:
        if i.get("milestone") is not None and i["milestone"] not in (sp.get("milestones") or {}):
            out.append(f"spec.yaml: item {i['id']!r} is on unknown milestone {i['milestone']!r}")
    return out


def _day(stamp: str | None) -> str:
    return (stamp or "")[:10]


def _notes(row: dict, indent: str = "  ") -> list[str]:
    out = []
    for n in row.get("notes") or []:
        who = f" ({n['by']})" if n.get("by") else ""
        when = f"{_day(n.get('at'))}{who}: " if n.get("at") else ""
        text = " ".join(str(n.get("text", "")).split())
        out.append(f"{indent}- {when}{text}")
    return out


def _step_label(game: Game, type_id: str, step: str) -> str:
    return f"{game.types[type_id]['label']} > {flow.label(game, type_id, step)}"


def _action_label(game: Game, key: str) -> str:
    type_id, step, action = key.split("/")
    name = (catalog.actions().get(action) or {}).get("label", action)
    return f"{name} on {_step_label(game, type_id, step)}"


def _known(game: Game, scope: str, key: str) -> bool:
    parts = key.split("/")
    if parts[0] not in game.types:
        return False
    return any(r["id"] == parts[1] for r in flow.plan(game, parts[0]))


def _workflow_line(w: dict, picks: dict[str, list[str]], port: bool = False) -> str:
    models = (w.get("models") or {}).get("plain") or ""
    used = picks.get(w["id"])
    bits = [f"`{w['id']}`", w["kind"]]
    if port and w.get("port"):
        bits.append(f"arrives {w['port']}")
    if used:
        bits.append("this game's " + " and ".join(used))
    return f"- **{w['label']}** ({', '.join(bits)})" + (f": {models}" if models else "")


def _row(md: str, kind: str, label: str, **extra: object) -> dict:
    """One Build list row: `md` is its markdown line; the rest is what the studio's Build page draws."""
    return {"md": md, "kind": kind, "label": label, **extra}


def _mark_words(state: str | None) -> str:
    """A mark's state in prose, in the mark's own words: a person's claim
    ("marked working"), never a test result. No state means no mark yet."""
    return {"working": "marked working", "broken": "marked broken"}.get(state or "", "not marked")


def _action_needs(action_id: str) -> str:
    return needs_of(catalog.actions()[action_id], "action", action_id)


def _kind_needs(kind_id: str) -> str:
    """A kind's hardware need: a GPU when any of its actions needs one."""
    if any(_action_needs(a) == "gpu" for a in chain.kinds()[kind_id]["actions"]):
        return "gpu"
    return "none"


def _step_needs(game: Game, type_id: str, step_id: str) -> str:
    """A step's hardware need: a GPU when any action the step offers needs one."""
    for st in flow.plan(game, type_id):
        if st["id"] == step_id:
            return "gpu" if any(_action_needs(a) == "gpu" for a in st["actions"]) else "none"
    return "none"


def _groups(rows: list[dict]) -> list[dict]:
    """One section's rows split by hardware need, in roadmap order, leaving out an empty group."""
    return [{"needs": n, "title": NEEDS_WORDS[n], "rows": [r for r in rows if r.get("needs") == n]}
            for n in ("none", "gpu") if any(r.get("needs") == n for r in rows)]


def game_rows(game: Game, status: dict) -> dict:
    """The Build list as data: {"counts": {...}, "sections": [{id, title, about, rows}]}."""
    picks: dict[str, list[str]] = {}
    for kind, wid in sorted(game.models.items()):
        picks.setdefault(str(wid), []).append(f"{kind} pick")
    wf_marks, act_marks, step_marks = status.get("workflows", {}), status.get("actions", {}), status.get("steps", {})
    kind_marks, inst_marks = status.get("kinds", {}), status.get("instances", {})
    broken, unmarked, missing, working = [], [], [], 0

    def wf(w: dict, mark: dict, port: bool = False) -> dict:
        return {"scope": "workflows", "key": w["id"], "models": (w.get("models") or {}).get("plain") or "",
                "port": w.get("port"), "picked": bool(picks.get(w["id"])), "state": mark.get("state") or "untested",
                "needs": needs_of(w, "workflow", w["id"]), "notes": list(mark.get("notes") or [])}

    for w in catalog.workflows():
        mark = wf_marks.get(w["id"]) or {}
        state = mark.get("state")
        if state == "broken":
            broken.append(_row(_workflow_line(w, picks) + " (workflow)", "workflow", w["label"], **wf(w, mark)))
        elif state == "working":
            working += 1
        elif catalog.workflow_file_state(w) == "missing":
            missing.append(_row(_workflow_line(w, picks, port=True), "workflow", w["label"], **wf(w, mark)))
        else:
            unmarked.append(_row(_workflow_line(w, picks), "workflow", w["label"], **wf(w, mark)))
    for key, mark in sorted(act_marks.items()):
        if mark.get("state") == "broken" and _known(game, "actions", key):
            broken.append(_row(f"- **{_action_label(game, key)}** (`{key}`, action)", "action", _action_label(game, key),
                               scope="actions", key=key, state="broken", needs=_action_needs(key.split("/")[2]),
                               notes=list(mark.get("notes") or [])))
        elif mark.get("state") == "working":
            working += 1
    for key, mark in sorted(kind_marks.items()):
        if key not in chain.kinds():
            continue  # a renamed kind leaves a stale mark behind; dd check notes it
        label = f"{chain.kinds()[key]['label']} (kind)"
        if mark.get("state") == "broken":
            broken.append(_row(f"- **{label}** (`{key}`, kind)", "kind", label,
                               scope="kinds", key=key, state="broken", needs=_kind_needs(key),
                               notes=list(mark.get("notes") or [])))
        elif mark.get("state") == "working":
            working += 1
    for key, mark in sorted(inst_marks.items()):
        if not _known(game, "instances", key):
            continue
        t, st = key.split("/")
        label = f"{_step_label(game, t, st)} (step)"
        if mark.get("state") == "broken":
            broken.append(_row(f"- **{label}** (`{key}`, step)", "instance", label,
                               scope="instances", key=key, state="broken", needs=_step_needs(game, t, st),
                               notes=list(mark.get("notes") or [])))
        elif mark.get("state") == "working":
            working += 1
    notes = []
    for key, mark in sorted(step_marks.items()):
        if mark.get("notes") and _known(game, "steps", key):
            t, st = key.split("/")
            notes.append(_row(f"- **{_step_label(game, t, st)}** (`{key}`, step)", "step", _step_label(game, t, st),
                              scope="steps", key=key, needs=_step_needs(game, t, st), notes=list(mark["notes"])))
    for w in catalog.workflows():
        mark = wf_marks.get(w["id"]) or {}
        if mark.get("state") != "broken" and mark.get("notes"):
            notes.append(_row(f"- **{w['label']}** (`{w['id']}`, workflow, {_mark_words(mark.get('state'))})", "workflow",
                              w["label"], **wf(w, mark)))
    for key, mark in sorted(act_marks.items()):
        if mark.get("state") != "broken" and mark.get("notes") and _known(game, "actions", key):
            notes.append(_row(f"- **{_action_label(game, key)}** (`{key}`, action, {_mark_words(mark.get('state'))})", "action",
                              _action_label(game, key), scope="actions", key=key, state=mark.get("state") or "untested",
                              needs=_action_needs(key.split("/")[2]), notes=list(mark["notes"])))
    for key, mark in sorted(kind_marks.items()):
        if mark.get("state") != "broken" and mark.get("notes") and key in chain.kinds():
            label = f"{chain.kinds()[key]['label']} (kind)"
            notes.append(_row(f"- **{label}** (`{key}`, kind, {_mark_words(mark.get('state'))})", "kind",
                              label, scope="kinds", key=key, state=mark.get("state") or "untested",
                              needs=_kind_needs(key), notes=list(mark["notes"])))
    for key, mark in sorted(inst_marks.items()):
        if mark.get("state") != "broken" and mark.get("notes") and _known(game, "instances", key):
            t, st = key.split("/")
            label = f"{_step_label(game, t, st)} (step)"
            notes.append(_row(f"- **{label}** (`{key}`, step, {_mark_words(mark.get('state'))})", "instance",
                              label, scope="instances", key=key, state=mark.get("state") or "untested",
                              needs=_step_needs(game, t, st), notes=list(mark["notes"])))
    unwired: dict[str, list[tuple[str, str, str]]] = {}
    no_recipe: list[dict] = []
    undecided: list[dict] = []
    acts = catalog.actions()
    for t in game.type_ids():
        for st in flow.plan(game, t):
            where = _step_label(game, t, st["id"])
            if st.get("open_question"):
                undecided.append(_row(f"- **{where}**: {st['open_question']}", "question", where, text=st["open_question"],
                                      needs="none"))
            for a in st["actions"]:
                spec_a = acts.get(a) or {}
                if not spec_a.get("wired"):
                    # The row carries the ids behind its where-words: the
                    # studio's deepest action for a missing action is "open
                    # the step", and a page cannot build that door from
                    # display strings alone (issue #508).
                    unwired.setdefault(a, []).append((where, t, st["id"]))
                elif spec_a.get("recipe") and not game.recipe(t, st["id"]):
                    path = f"depthdriver/recipes/{t}/{st['id']}.yaml"
                    no_recipe.append(_row(f"- {spec_a['label']} on **{where}** needs a recipe (`{path}`)", "recipe",
                                          f"{spec_a['label']} on {where}", text="Needs its default recipe.",
                                          type=t, step=st["id"], action=a, recipe=path,
                                          needs=needs_of(spec_a, "action", a)))
    missing_actions = []
    for a, entries in sorted(unwired.items(), key=lambda kv: (str(acts[kv[0]].get("port") or "M~"), kv[0])):
        where = [w for w, _, _ in entries]
        port = acts[a].get("port") or "not scheduled"
        missing_actions.append(_row(f"- **{acts[a]['label']}** (`{a}`, arrives {port}): {len(where)} step"
                                    f"{'' if len(where) == 1 else 's'}: " + ", ".join(where),
                                    "unwired", acts[a]["label"], key=a, port=acts[a].get("port"), where=where,
                                    where_ids=[[t, s] for _, t, s in entries],
                                    needs=_action_needs(a)))
    items = open_items(roadmap=False)
    sections = [
        ("broken", "Broken", "Marked Broken in the studio, with the notes left there.", broken),
        ("unmarked", "Not marked yet", "Saved workflows nobody has marked yet. Run each once from the studio and answer \"Did that work?\".", unmarked),
        ("missing", "Missing workflows", "Workflows with no saved file in DepthDriver yet. Save one from ComfyUI (docs/WORKFLOWS.md).", missing),
        ("unwired", "Missing actions", "Actions this game's steps offer that DepthDriver has not set up yet. Real mode says "
         "\"Not set up yet\" on each; practice mode runs them with made-up results.", missing_actions + no_recipe),
        ("seams", "Game seams", "Work this game still needs on its own side (`[[seams]]` in depthdriver.toml).",
         [_row(f"- `{x['id']}`: {x['want']}", "seam", x["id"], text=x["want"], needs="none") for x in game.seams]),
        ("decide", "Still to decide", "Open questions written on this game's steps (`open_question` in the type files).", undecided),
        ("spec", "Open spec items", "DepthDriver features the plan still owes.",
         [_row(f"- **{i['title']}** (`{i['id']}`, {', '.join(item_bits(i))}): {i['want']}", "item", i["title"],
               key=i["id"], port=i["milestone"], text=i["want"], needs=needs_of(i, "spec item", i["id"])) for i in items]),
        ("notes", "Notes on steps and actions", "Notes left in the studio on rows that are not Broken.", notes),
    ]
    counts = {"working": working, "broken": len(broken), "unmarked": len(unmarked), "missing": len(missing),
              "unwired": len(missing_actions)}
    return {"counts": counts, "sections": [{"id": i, "title": t, "about": ab, "rows": r, "groups": _groups(r)}
                                            for i, t, ab, r in sections]}


def game_markdown(game: Game, status: dict) -> str:
    data = game_rows(game, status)
    c = data["counts"]
    lines = [f"# Build list: {game.name}", "",
             "Generated by `dd build-list` from DepthDriver's workflow catalog, this game's marks and notes "
             "(set in the studio, held in the game's store) and `depthdriver.toml`. Do not edit it by hand; the studio "
             "rewrites it whenever a mark or note changes, and `dd build-list --check` fails when it is stale.", "",
             "Work from the top: Broken first, then Not marked yet, then Missing, then the game's seams. A workflow counts "
             "once it opens in ComfyUI, carries the `DD:*` titles, has run once and is marked Working or Broken. "
             "Each section is split by hardware need, the same split as the roadmap.", "",
             f"Marked working: {c['working']}. Marked broken: {c['broken']}. Not marked yet: {c['unmarked']}. Missing: {c['missing']} workflows, "
             f"{c['unwired']} actions.", ""]
    for sec in data["sections"]:
        lines.extend([f"## {sec['title']} ({len(sec['rows'])})", "", sec["about"], ""])
        if not sec["rows"]:
            lines.extend(["Nothing here.", ""])
            continue
        for group in sec["groups"]:
            lines.extend([f"### {group['title']} ({len(group['rows'])})", ""])
            for r in group["rows"]:
                lines.append(r["md"])
                lines.extend(_notes(r))
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def roadmap_markdown() -> str:
    sp = spec()
    miles = sp.get("milestones") or {}
    items = sp.get("items") or []
    workflows = [w for w in catalog.workflows() if _on_roadmap(w)]
    actions = {a: s for a, s in catalog.actions().items() if _on_roadmap(s)}
    spec_done = sum(1 for i in items if i.get("status", "open") == "done")
    wf_saved = sum(1 for w in workflows if catalog.workflow_file_state(w) != "missing")
    act_wired = sum(1 for s in actions.values() if s.get("wired"))
    done_total = spec_done + wf_saved + act_wired
    total = len(items) + len(workflows) + len(actions)
    pct = int(done_total * 100 / total + 0.5) if total else 0
    state_counts = [f"{sum(1 for i in items if i.get('status', 'open') == s)} {ITEM_STATES.get(s) or 'open'}"
                    for s in (s for s in ITEM_STATES if s != "done")
                    if any(i.get("status", "open") == s for i in items)]
    lines = ["# Roadmap", "",
             "Generated by `dd build-list --roadmap` from DepthDriver's catalogs (`depthdriver/catalog/spec.yaml`, "
             "`actions.yaml`, `workflows/catalog.yaml`). No game's marks are here; each game's own list is its "
             "`depthdriver/BUILD.md`. Do not edit by hand; CI fails when it is stale.", "",
             "Work that needs hardware beyond the 16 GB baseline card is not counted here; it is kept in "
             "[Future work](FUTURE-WORK.md) until someone with that hardware can do it.", "",
             "This roadmap carries the current version's line only. A completed line is cleaned out "
             "when the next version opens, and its frozen archive stays in docs/: the 0.2.0 line "
             "(129 pieces, M1–M10) is in [ROADMAP-0.2.0.md](ROADMAP-0.2.0.md).", "",
             "## Progress", "",
             f"**{done_total} of {total} pieces of work are done ({pct}%).**", "",
             f"{_progress_bar(done_total, total, 20)} {pct}%", "",
             f"- Spec items: {spec_done} of {len(items)} done ({', '.join(state_counts)})."]
    if workflows:
        lines.append(f"- Workflows: {wf_saved} of {len(workflows)} saved.")
    if actions:
        lines.append(f"- Actions: {act_wired} of {len(actions)} wired.")
    lines += ["",
             "| Milestone | Brings | State | Progress |", "|---|---|---|---|"]
    for m, text in miles.items():
        done, count = _milestone_units(m)
        progress = f"{_progress_bar(done, count, 10)} {done} of {count} done" if count else "—"
        lines.append(f"| {m} | {text} | {milestone_state(m) or 'Planned'} | {progress} |")
    lines.append("")
    closing = sp.get("closing_note")
    if closing:
        lines.extend(["## Initial Work Completed", "", str(closing).strip(), ""])
    remaining = _remaining_entries()
    lines.extend([f"## What remains ({len(remaining)})", "",
                  "Everything still to do, in the order to do it: milestone by milestone, and inside a milestone "
                  "the work that needs no hardware first. Each entry says in plain words what the work is waiting "
                  "on; a spec entry's words after its id add its state (in progress, pending verification) and, "
                  "for unscheduled work, its priority and area.", ""])
    number = 0
    for m in _group_order([mm for mm, _ in remaining]):
        group = [row for mm, row in remaining if mm == m]
        if not group:
            continue
        lines.extend([f"### {m or 'Not scheduled'} ({len(group)})", ""])
        for row in group:
            number += 1
            lines.append(f"{number}. {row}")
        lines.append("")
    done_entries = _done_entries()
    lines.extend([f"## What's done ({len(done_entries)})", "",
                  "Finished work, checked off, grouped by milestone: spec items done, workflows saved, "
                  "actions wired.", ""])
    for m in _group_order([mm for mm, _ in done_entries]):
        group = [row for mm, row in done_entries if mm == m]
        if not group:
            continue
        lines.extend([f"### {m or 'Not scheduled'} ({len(group)})", ""])
        lines.extend(group)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_if_changed(path: Path, text: str) -> bool:
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True
