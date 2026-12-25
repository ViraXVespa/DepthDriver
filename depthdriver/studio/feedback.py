"""The Feedback page's backend family, split out of studio/backend.py
(#680): the in-studio gap, bug, feedback and checker-miss reports —
where they live, how they are listed and counted, filing a new one and
marking one seen — together with ask_about and prompts, the two methods
that sat inside the section's banner span with no banner of their own,
moved with it unchanged.

The methods live on FeedbackMixin and Backend composes it, so the
routes meet exactly where they always did. ApiError is imported inside
the methods that raise or catch it, the way studio/hardware.py does
it: backend imports this module at its top level, so a module-level
import back would be a cycle.
"""

from __future__ import annotations

import json
import secrets
import threading
from datetime import datetime, timedelta
from pathlib import Path

from depthdriver.config.host import who
from depthdriver.core import flow
from depthdriver.core.status import now_minute

# In-studio gap/feedback reports: one JSON file per report, never a mark and never sent anywhere.
FEEDBACK_SCHEMA = "dd.feedback/1"
FEEDBACK_KINDS = {"gap": "Gap", "bug": "Bug", "feedback": "Feedback", "checker-miss": "Checker miss"}
FEEDBACK_WORDS_MAX = 2000
# A checker miss about a problem the checklist does not list has no trait of its own.
CHECKER_MISS_UNLISTED = "not listed"
CHECKER_MISS_TRAIT_MAX = 200
CHECKER_MISS_SAID_MAX = 500
# A checker-miss report is a findings log: the symptom is the report's own words,
# and these three optional fields carry the rest of the log's shape — the owning
# layer (where the fix belongs), the fix, and whether it was checked again after.
CHECKER_MISS_LAYER_MAX = 200
CHECKER_MISS_FIX_MAX = 500

# Two filings can share one clock tick. The next stamp is then one microsecond
# later, under this lock, so newest-first does not depend on the file's write
# time or the random id (issue #1853).
_last_filed_at = ""
_filed_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now().astimezone()


def _filed_at() -> str:
    """Seconds and microseconds, strictly later than the previous stamp this process stored."""
    global _last_filed_at
    with _filed_lock:
        stamp = _now().isoformat(timespec="microseconds")
        if stamp <= _last_filed_at:
            stamp = (datetime.fromisoformat(_last_filed_at) + timedelta(microseconds=1)).isoformat(
                timespec="microseconds")
        _last_filed_at = stamp
        return stamp


class FeedbackMixin:
    """The feedback surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired) while
    this surface's methods live in their own module, unchanged."""

    def feedback_dir(self) -> Path:
        """Where reports live: the project content folder in real mode, the practice store in practice mode,
        in the same folder in both — so practice reports never pollute the real list."""
        return self.layout.status.parent / "feedback"

    def _read_feedback(self, path: Path) -> dict | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) and data.get("schema") == FEEDBACK_SCHEMA else None

    def feedback_list(self) -> list[dict]:
        """Every report, newest first. A damaged file is skipped rather than breaking the list.
        Order is the stamp stored on the report (filed_at: seconds and microseconds). A report
        filed before that stamp existed sorts by its display minute. The file's write time is
        not a key: it often ties, and the id is random, so neither can put the newest first."""
        rows = []
        folder = self.feedback_dir()
        if folder.is_dir():
            for p in folder.glob("*.json"):
                row = self._read_feedback(p)
                if row is not None:
                    rows.append(row)
        rows.sort(key=lambda row: (row.get("filed_at") or row.get("at") or "", row.get("id") or ""),
                  reverse=True)
        out = rows
        labels = self.check_labels()
        for row in out:
            if row.get("kind") == "checker-miss" and row.get("trait"):
                # Reports filed before traits carried plain words may hold a raw checklist
                # id; show the checklist's own words for it, never the id.
                row["trait_label"] = labels.get(str(row["trait"]), str(row["trait"]))
        return out

    def feedback_new_count(self) -> int:
        return sum(1 for r in self.feedback_list() if r.get("state") == "new")

    def checker_miss_counts(self) -> list[dict]:
        """Checker misses counted per trait, most-missed first. A miss about a problem
        the checklist does not list counts under \"not listed\", so it shows up as a gap
        of its own. Seen or not, a miss still counts: it says how often the checker was
        wrong, not whether someone has read the report."""
        counts: dict[str, int] = {}
        for r in self.feedback_list():
            if r.get("kind") != "checker-miss":
                continue
            trait = str(r.get("trait") or CHECKER_MISS_UNLISTED).strip() or CHECKER_MISS_UNLISTED
            counts[trait] = counts.get(trait, 0) + 1
        labels = self.check_labels()
        return [{"trait": t, **({"label": labels[t]} if t in labels else {}), "count": n}
                for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    def _feedback_where(self, loc: dict) -> str:
        """The location in plain words: subject name, step label, action — or the view name."""
        from depthdriver.studio.backend import ApiError
        parts = []
        if loc.get("subject_id"):
            try:
                doc = self._load(str(loc["subject_id"]))
            except ApiError:
                doc = None
            if doc is not None:
                parts.append(doc.get("name") or str(loc["subject_id"]))
                if loc.get("step_id"):
                    row = next((s for s in flow.plan(self.game, doc["type"]) if s["id"] == loc["step_id"]), None)
                    if row:
                        parts.append(row["label"])
        if loc.get("action"):
            parts.append(flow.action_labels().get(str(loc["action"]), str(loc["action"])))
        if parts:
            return " › ".join(parts)
        return {"": "Home", "/": "Home", "/coverage": "Coverage", "/build": "Build", "/verify": "Verify", "/jobs": "Jobs",
                "/feedback": "Feedback"}.get(str(loc.get("route") or ""), "the studio")

    def file_feedback(self, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        kind = str(body.get("kind") or "")
        if kind not in FEEDBACK_KINDS:
            raise ApiError(400, "pick Gap, Bug, Feedback or Checker miss")
        words = str(body.get("words") or "").strip()
        if not words:
            raise ApiError(400, "write what is wrong first")
        if len(words) > FEEDBACK_WORDS_MAX:
            raise ApiError(400, f"keep it under {FEEDBACK_WORDS_MAX} characters")
        # A checker miss names the trait the checker got wrong, in plain words — or
        # "not listed" when the problem is one the checklist does not list. What the
        # checker said about that trait rides along when the sheet knows it.
        trait = str(body.get("trait") or "").strip()
        checker_said = str(body.get("checker_said") or "").strip()
        layer = str(body.get("layer") or "").strip()
        fix = str(body.get("fix") or "").strip()
        reverified = body.get("reverified")
        if kind == "checker-miss":
            if not trait:
                raise ApiError(400, "say which trait the checker got wrong first")
            if len(trait) > CHECKER_MISS_TRAIT_MAX:
                raise ApiError(400, f"keep the trait under {CHECKER_MISS_TRAIT_MAX} characters")
            if len(checker_said) > CHECKER_MISS_SAID_MAX:
                raise ApiError(400, f"keep what the checker said under {CHECKER_MISS_SAID_MAX} characters")
            if len(layer) > CHECKER_MISS_LAYER_MAX:
                raise ApiError(400, f"keep the owning layer under {CHECKER_MISS_LAYER_MAX} characters")
            if len(fix) > CHECKER_MISS_FIX_MAX:
                raise ApiError(400, f"keep the fix under {CHECKER_MISS_FIX_MAX} characters")
            if reverified not in (None, True, False):
                raise ApiError(400, "reverified is yes or no")
        else:
            trait = ""
            checker_said = ""
            layer = ""
            fix = ""
            reverified = None
        location = body.get("location") or {}
        if not isinstance(location, dict):
            raise ApiError(400, "location must be an object")
        loc = {k: str(v).strip() for k, v in location.items() if k in
               ("route", "view", "subject_id", "subject_type", "step_id", "action", "job_id", "image") and str(v or "").strip()}
        # A report about a subject or step that is not there is a mistake, not a report.
        if loc.get("subject_id") and not self.store.exists(loc["subject_id"]):
            raise ApiError(400, f"no subject {loc['subject_id']}")
        if loc.get("subject_id") and loc.get("step_id"):
            doc = self._load(loc["subject_id"])
            if not any(s["id"] == loc["step_id"] for s in flow.plan(self.game, doc["type"])):
                raise ApiError(400, f"no step {loc['step_id']} on a {doc['type']}")
        if loc.get("image") and loc.get("subject_id"):
            doc = self._load(loc["subject_id"])
            if not any(s["path"] == loc["image"] for s in self.stills(doc)):
                raise ApiError(400, f"no such picture on {doc.get('name') or loc['subject_id']}")
        folder = self.feedback_dir()
        folder.mkdir(parents=True, exist_ok=True)
        filed_at = _filed_at()
        # `at` stays the minute shown on the page. It is the display minute of the
        # same stamp the list sorts on, so the two cannot disagree.
        at = datetime.fromisoformat(filed_at).isoformat(timespec="minutes")
        for _ in range(8):
            rid = secrets.token_hex(4)
            path = folder / f"{at[:10]}-{rid}.json"
            if not path.exists():
                break
        else:
            raise ApiError(500, "could not pick a report id")
        record = {"schema": FEEDBACK_SCHEMA, "id": rid, "kind": kind, "words": words,
                  "trait": trait or None, "checker_said": checker_said or None,
                  "layer": layer or None, "fix": fix or None, "reverified": reverified,
                  "where": self._feedback_where(loc), "location": loc,
                  "simulated": bool(self.simulated), "game": self.game.name,
                  "by": str(body.get("by") or who() or "") or None, "at": at,
                  "filed_at": filed_at, "state": "new",
                  "seen_by": None, "seen_at": None}
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
        return {"report": record}

    def feedback_seen(self, report_id: str, body: dict | None = None) -> dict:
        from depthdriver.studio.backend import ApiError
        path = next((p for p in sorted(self.feedback_dir().glob(f"*-{report_id}.json"))), None) \
            if self.feedback_dir().is_dir() else None
        if path is None:
            raise ApiError(404, "no such report")
        record = self._read_feedback(path)
        if record is None:
            raise ApiError(500, "that report is damaged")
        if record.get("state") != "seen":
            record["state"] = "seen"
            record["seen_by"] = str((body or {}).get("by") or who() or "") or None
            record["seen_at"] = now_minute()
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
            tmp.replace(path)
        return {"report": record}

    def ask_about(self, cmd: str, subject_id: str | None, step: str | None) -> dict:
        """What one "Did that work?" answer marks: the action on this step, and the workflow it ran."""
        out: dict = {}
        if subject_id and step:
            out["action"] = f"{self._load(subject_id)['type']}/{step}/{cmd}"
        wid = self.setup_for((self.commands.get(cmd) or {}).get("workflow_kind"))
        if wid:
            out["workflow"] = wid
        return out

    def prompts(self) -> dict:
        """The standard description and avoid-list per type: the style lock (project-wide + per-type), over the active pack."""
        out: dict = {"types": {}, "negatives": {}, "loras": {}}
        pack = self.active_pack()
        for t in self.game.type_ids():
            style = self.game.style_for(t, pack=pack)
            out["types"][t], out["negatives"][t] = style["prompt"], style["negative"]
            out["loras"][t] = self.effective_loras(t)
        return out
