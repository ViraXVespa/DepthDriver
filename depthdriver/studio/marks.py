"""The marks and the Build list's backend family, split out of
studio/backend.py (#680): the Working / Broken marks in the project's
store — reading them, setting one, deleting a note — the generated
Build list kept in step with them (its text, its write, its page
payload), and the Verify screen's pending checks.

The methods live on MarksMixin and Backend composes it, so the routes
and the practice backend meet exactly where they always did. ApiError
is imported inside the methods that raise it, the way
studio/hardware.py does it: backend imports this module at its top
level, so a module-level import back would be a cycle. The family's
other names come from their true homes — the core build list, catalog,
chain, flow and roadmap modules, the not-proven lists, and the host's
`who`.
"""

from __future__ import annotations

from depthdriver.config.host import who
from depthdriver.core import buildlist, catalog, chain, flow, roadmap
from depthdriver.core.notproven import VERIFY_NOT_PROVEN, not_proven

# What one workflow kind makes, in the words the Verify screen uses (the one
# map lives with the catalog; the studio borrows it from there).
KIND_WORDS = catalog.KIND_WORDS


class MarksMixin:
    """The marks and Build list surface of the studio backend, held as
    a mixin so backend.py stays the one façade (Backend, ApiError,
    NotWired) while this surface's methods live in their own module,
    unchanged."""

    def marks(self) -> dict:
        from depthdriver.studio.backend import ApiError
        try:
            return self.status.load()
        except ValueError as exc:
            raise ApiError(500, f"The marks are damaged: {exc}") from None

    def set_mark(self, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        scope, key = str(body.get("scope") or ""), str(body.get("key") or "")
        state = body.get("state") or None
        try:
            row = self.status.mark(scope, key, state=state, note=body.get("note"), by=(body.get("by") or who()))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self.write_build()
        return {"scope": scope, "key": key, "row": row, "marks": self.marks()}

    def delete_note(self, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        scope, key = str(body.get("scope") or ""), str(body.get("key") or "")
        try:
            row = self.status.delete_note(scope, key, int(body.get("index", -1)))
        except (TypeError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        self.write_build()
        return {"scope": scope, "key": key, "row": row, "marks": self.marks()}

    def build_text(self) -> str:
        return buildlist.game_markdown(self.game, self.marks())

    def write_build(self) -> bool:
        """Keep BUILD.md in step with the marks (the practice store writes its own copy under _sim)."""
        return buildlist.write_if_changed(self.layout.build, self.build_text())

    def build(self) -> dict:
        marks = self.marks()
        text = buildlist.game_markdown(self.game, marks)
        on_disk = self.layout.build.read_text(encoding="utf-8") if self.layout.build.is_file() else None
        return {"path": self.rel(self.layout.build), "markdown": text, "current": on_disk == text,
                "marks": marks, **buildlist.game_rows(self.game, marks)}

    def verify(self) -> dict:
        """Pending checks for the Verify screen: saved workflows and this project's step actions nobody has
        marked Working or Broken yet, each in plain words (what it is, what to do, what to look for).
        Each row carries a `group` (the setup kind for workflows, the type and step for actions,
        "Step kinds" for kinds) so the screen can fold the long list into sections.
        `checked` counts the ones already marked, so the screen can say "X of Y marked".
        A workflow whose file is missing is not a check to run — there is nothing to run —
        but it is still counted in its group's total and named in `missing`, so the totals
        never claim a group fully marked while one of its setups is absent.
        `plan` holds the repo plan items waiting for someone with the hardware to confirm (status
        pending-verification in design/roadmap.yaml): the studio cannot mark those, they are confirmed by updating
        the plan, so they carry no mark buttons — only the words. Today that list is empty.
        `groups` carries each group's own marked/total for the screen's group summaries, counted
        here over the same sets the rows come from, and each pending row carries a `note`: the one
        special thing about it (a setup's LoRA note, an action's not-set-up note), or empty."""
        marks = self.marks()
        wf_marks, act_marks = marks.get("workflows", {}), marks.get("actions", {})
        pending, missing, checked = [], [], 0
        group_counts: dict = {}

        def count(group: str, marked: bool) -> None:
            g = group_counts.setdefault(group, {"marked": 0, "total": 0})
            g["total"] += 1
            if marked:
                g["marked"] += 1

        for w in catalog.workflows():
            group = KIND_WORDS.get(w["kind"], w["kind"])
            state = (wf_marks.get(w["id"]) or {}).get("state")
            if state in ("working", "broken"):
                checked += 1
                count(group, True)
                continue
            if catalog.workflow_file_state(w) == "missing":
                count(group, False)
                missing.append({"scope": "workflows", "key": w["id"], "kind": "workflow", "title": w["label"],
                                "group": group,
                                "about": "This setup has no saved workflow file, so there is nothing to run yet.",
                                "how": "Save the setup's workflow file, and it becomes a check to run here."})
                continue
            note = ("It takes a LoRA from the style lock, so run it with a LoRA the lock names "
                    "and check the look carries." if "DD:lora" in (w.get("inputs") or []) else "")
            count(group, False)
            pending.append({"scope": "workflows", "key": w["id"], "kind": "workflow", "title": w["label"],
                            "group": group,
                            "about": "",
                            "specs": (w.get("models") or {}).get("plain") or "",
                            "note": note,
                            "how": f"Run a step that uses {w['label']} once, look at what it makes, then say if it worked."
                            + (f" {note}" if note else "")})
        acts = catalog.actions()
        for t in self.game.type_ids():
            for st in flow.plan(self.game, t):
                where = f"{self.game.types[t]['label']} > {st['label']}"
                for a in st["actions"]:
                    key = f"{t}/{st['id']}/{a}"
                    state = (act_marks.get(key) or {}).get("state")
                    if state in ("working", "broken"):
                        checked += 1
                        count(where, True)
                        continue
                    spec = acts.get(a) or {}
                    if not spec.get("wired"):
                        base = ("Not set up yet in real mode, so it cannot be confirmed there. "
                                "In practice mode it runs with made-up results")
                        note = base + "."
                        how = base + ": run it from the step and check the result looks right."
                    elif spec.get("inputs"):
                        note = ""
                        how = f"Run it from the step ({spec['inputs']}) and check the result looks right."
                    else:
                        note = ""
                        how = "Run it from the step and check the result looks right."
                    count(where, False)
                    pending.append({"scope": "actions", "key": key, "kind": "action", "group": where,
                                    "title": f"{spec.get('label', a)} on {where}",
                                    "about": spec.get("about", ""), "note": note, "how": how})
        kind_marks = marks.get("kinds", {})
        all_kinds = chain.kinds()
        used, places = {}, {}
        for t in self.game.type_ids():
            for st in flow.plan(self.game, t):
                where = f"{self.game.types[t]['label']} > {st['label']}"
                for a in st["actions"]:
                    kind = chain.kind_of(a)
                    used.setdefault(kind, all_kinds[kind])
                    if where not in places.setdefault(kind, []):
                        places[kind].append(where)
        for kind, spec in sorted(used.items()):
            state = (kind_marks.get(kind) or {}).get("state")
            if state in ("working", "broken"):
                checked += 1
                count("Step kinds", True)
                continue
            named = places.get(kind, [])
            about = "Used on " + ", ".join(named[:3]) + (f" and {len(named) - 3} more" if len(named) > 3 else "")
            count("Step kinds", False)
            pending.append({"scope": "kinds", "key": kind, "kind": "kind", "group": "Step kinds",
                            "title": spec["label"],
                            "about": about, "note": "",
                            "how": f"Run a step that uses {spec['label']} once, look at what it makes, then say if it worked."})
        plan = [{"key": i["id"], "title": i["title"], "about": i["want"],
                 "how": "Needs the real hardware to run or confirm. Confirm it by updating the plan in the repo."}
                for i in roadmap.open_items() if i["status"] == "pending-verification"]
        return {"checked": checked, "pending": pending, "missing": missing,
                "total": checked + len(pending) + len(missing), "plan": plan,
                "groups": group_counts,
                "notProven": not_proven(VERIFY_NOT_PROVEN),
                "new_reports": self.feedback_new_count()}
