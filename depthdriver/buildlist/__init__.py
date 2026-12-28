"""The Build list: what to build or fix next, generated, never hand-edited.

<project>/depthdriver/BUILD.md from the workflow catalog, the project's marks and depthdriver.toml:
Broken (with notes), Not marked yet, Missing, the project's seams, then step and action notes.
Each section's rows are split by hardware need (no hardware needed vs needs a GPU / ComfyUI);
every row carries its `needs`, and each section carries `groups` so the studio's Build page
renders the same subgroups.
Output is deterministic (no clock), so `dd build-list --check` can fail CI when a file is stale.

DepthDriver's own roadmap is not generated here: its source of truth is
`design/roadmap.yaml` (GameRight's roadmap system, issue #587), read by
`depthdriver.core.roadmap` and rendered by the GameRight tooling. The old
spec.yaml machinery that generated docs/ROADMAP.md from the catalogs —
and the "Open spec items" section it fed on this list — retired with it
in issue #588: every spec piece was roadmap-only, so the section was
empty on every game list, and the new source is roadmap-only by
construction.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver.catalog import bricks as bricks_mod
from depthdriver.config.load import Game

from depthdriver import flow
from depthdriver import shipcatalog as catalog
from depthdriver.core import chain

NEEDS_WORDS = {"none": "No hardware needed", "gpu": "Needs a GPU / ComfyUI"}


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


def _plan(game: Game, type_id: str, plans: dict[str, list[dict]] | None) -> list[dict]:
    """A type's plan, memoised into `plans` when a caller passes one: within
    one Build list, the game does not change, so a type's plan is computed
    once instead of once per mark key that names it."""
    if plans is None:
        return flow.plan(game, type_id)
    if type_id not in plans:
        plans[type_id] = flow.plan(game, type_id)
    return plans[type_id]


def _known(game: Game, scope: str, key: str, plans: dict[str, list[dict]] | None = None) -> bool:
    """Whether a mark key still names something this project can build.

    A marks file can outlive a rename. A short key, a type or step this
    game does not have, or an action id the catalog dropped is unknown —
    the Build list skips it instead of crashing on the split or the lookup.
    """
    parts = key.split("/")
    if len(parts) < 2 or parts[0] not in game.types:
        return False
    if not any(r["id"] == parts[1] for r in _plan(game, parts[0], plans)):
        return False
    if scope == "actions":
        return len(parts) == 3 and parts[2] in catalog.actions()
    if scope in ("instances", "steps"):
        return len(parts) == 2
    return True


def _workflow_line(w: dict, picks: dict[str, list[str]], port: bool = False) -> str:
    models = (w.get("models") or {}).get("plain") or ""
    used = picks.get(w["id"])
    bits = [f"`{w['id']}`", w["kind"]]
    if port and w.get("port"):
        bits.append(f"arrives {w['port']}")
    if used:
        bits.append("this project's " + " and ".join(used))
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


def _step_needs(game: Game, type_id: str, step_id: str, plans: dict[str, list[dict]] | None = None) -> str:
    """A step's hardware need: a GPU when any action the step offers needs one."""
    for st in _plan(game, type_id, plans):
        if st["id"] == step_id:
            return "gpu" if any(_action_needs(a) == "gpu" for a in st["actions"]) else "none"
    return "none"


def _groups(rows: list[dict]) -> list[dict]:
    """One section's rows split by hardware need, no-hardware first, leaving out an empty group."""
    return [{"needs": n, "title": NEEDS_WORDS[n], "rows": [r for r in rows if r.get("needs") == n]}
            for n in ("none", "gpu") if any(r.get("needs") == n for r in rows)]


def game_rows(game: Game, status: dict) -> dict:
    """The Build list as data: {"counts": {...}, "sections": [{id, title, about, rows}]}."""
    picks: dict[str, list[str]] = {}
    plans: dict[str, list[dict]] = {}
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
        if not _known(game, "actions", key, plans):
            continue  # a renamed or dropped action leaves a stale mark behind
        if mark.get("state") == "broken":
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
        if not _known(game, "instances", key, plans):
            continue
        t, st = key.split("/")
        label = f"{_step_label(game, t, st)} (step)"
        if mark.get("state") == "broken":
            broken.append(_row(f"- **{label}** (`{key}`, step)", "instance", label,
                               scope="instances", key=key, state="broken", needs=_step_needs(game, t, st, plans),
                               notes=list(mark.get("notes") or [])))
        elif mark.get("state") == "working":
            working += 1
    notes = []
    for key, mark in sorted(step_marks.items()):
        if mark.get("notes") and _known(game, "steps", key, plans):
            t, st = key.split("/")
            notes.append(_row(f"- **{_step_label(game, t, st)}** (`{key}`, step)", "step", _step_label(game, t, st),
                              scope="steps", key=key, needs=_step_needs(game, t, st, plans), notes=list(mark["notes"])))
    for w in catalog.workflows():
        mark = wf_marks.get(w["id"]) or {}
        if mark.get("state") != "broken" and mark.get("notes"):
            notes.append(_row(f"- **{w['label']}** (`{w['id']}`, workflow, {_mark_words(mark.get('state'))})", "workflow",
                              w["label"], **wf(w, mark)))
    for key, mark in sorted(act_marks.items()):
        if not _known(game, "actions", key, plans):
            continue
        if mark.get("state") != "broken" and mark.get("notes"):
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
        if mark.get("state") != "broken" and mark.get("notes") and _known(game, "instances", key, plans):
            t, st = key.split("/")
            label = f"{_step_label(game, t, st)} (step)"
            notes.append(_row(f"- **{label}** (`{key}`, step, {_mark_words(mark.get('state'))})", "instance",
                              label, scope="instances", key=key, state=mark.get("state") or "untested",
                              needs=_step_needs(game, t, st, plans), notes=list(mark["notes"])))
    unwired: dict[str, list[tuple[str, str, str]]] = {}
    no_recipe: list[dict] = []
    undecided: list[dict] = []
    acts = catalog.actions()
    for t in game.type_ids():
        for st in _plan(game, t, plans):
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
    brick_rows = []
    for srow in bricks_mod.setup_rows(game):
        type_words = ", ".join((game.types.get(t) or {}).get("label") or t for t in srow["types"])
        brick_rows.append(_row(f"- **{srow['label']}** (`{srow['id']}`, brick): not set up yet — "
                               + "; ".join(m["words"] for m in srow["missing"])
                               + f"; included by {type_words}",
                               "brick", srow["label"], key=srow["id"], where=srow["types"],
                               missing=[m["words"] for m in srow["missing"]],
                               needs="gpu" if any(m["kind"] in ("node pack", "workflow kind")
                                                  for m in srow["missing"]) else "none"))
    sections = [
        ("broken", "Broken", "Marked Broken in the studio, with the notes left there.", broken),
        ("unmarked", "Not marked yet", "Saved workflows nobody has marked yet. Run each once from the studio and answer \"Did that work?\".", unmarked),
        ("missing", "Missing workflows", "Workflows with no saved file in DepthDriver yet. Save one from ComfyUI (docs/WORKFLOWS.md).", missing),
        ("bricks", "Bricks not set up", "Bricks this game's types include whose requires are not met here: ops this game "
         "cannot use, node packs not installed, workflow kinds with no saved workflow (design/bricks.md §1.6).", brick_rows),
        ("unwired", "Missing actions", "Actions this game's steps offer that DepthDriver has not set up yet. Real mode says "
         "\"Not set up yet\" on each; practice mode runs them with made-up results.", missing_actions + no_recipe),
        ("seams", "Project seams", "Work this project still needs on its own side (`[[seams]]` in depthdriver.toml).",
         [_row(f"- `{x['id']}`: {x['want']}", "seam", x["id"], text=x["want"], needs="none") for x in game.seams]),
        ("decide", "Still to decide", "Open questions written on this game's steps (`open_question` in the type files).", undecided),
        ("notes", "Notes on steps and actions", "Notes left in the studio on rows that are not Broken.", notes),
    ]
    counts = {"working": working, "broken": len(broken), "unmarked": len(unmarked), "missing": len(missing),
              "unwired": len(missing_actions), "bricks": len(brick_rows)}
    return {"counts": counts, "sections": [{"id": i, "title": t, "about": ab, "rows": r, "groups": _groups(r)}
                                            for i, t, ab, r in sections]}


def game_markdown(game: Game, status: dict) -> str:
    data = game_rows(game, status)
    c = data["counts"]
    lines = [f"# Build list: {game.name}", "",
             "Generated by `dd build-list` from DepthDriver's workflow catalog, this game's marks and notes "
             "(set in the studio, held in the game's store) and `depthdriver.toml`. Do not edit it by hand; the studio "
             "rewrites it whenever a mark or note changes, and `dd build-list --check` fails when it is stale.", "",
             "Work from the top: Broken first, then Not marked yet, then Missing, then the project's seams. A workflow counts "
             "once it opens in ComfyUI, carries the `DD:*` titles, has run once and is marked Working or Broken. "
             "Each section is split by hardware need.", "",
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


def write_if_changed(path: Path, text: str) -> bool:
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True
