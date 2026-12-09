"""DepthDriver's own roadmap, read from its source of truth.

The source is `design/roadmap.yaml` in the repo (GameRight's roadmap
system, adopted in issue #587): milestones, and the items of work under
them — an item with no milestone sits in the holding pen. This module is
the in-`dd` reader for the consumers that must work inside the tool
(the MCP roadmap tools, the studio's Verify plan list). It reads the
YAML directly with PyYAML: GameRight is installed tooling, never a
DepthDriver runtime dependency, so nothing here imports it. Editing
and rendering the roadmap are the tooling's job (`gameright doc
roadmap`); this reader only reads.

An item's status defaults to "planned" when the source omits it. The
reader refuses a structurally broken source (a status outside the
vocabulary, an item on an unknown milestone, a duplicate id) with a
ValueError naming the problem — `gameright doc roadmap check` is the
gate that catches those in CI, and a consumer reading a broken source
should fail loudly rather than serve a wrong plan.

Outside a repo checkout (an installed wheel carries no `design/`
folder) the source is absent and every read is empty.
"""
from __future__ import annotations

from functools import lru_cache

from depthdriver import REPO_DIR, yamlio

SOURCE_FILE = REPO_DIR / "design" / "roadmap.yaml"

# The status vocabulary, GameRight's roadmap model: an item is planned
# until work starts, in progress while it is under way, done when it is
# finished, and pending verification when the work is done but the
# confirmation it needs is still outstanding (pending verification
# does not count as done).
STATUSES = ("planned", "in-progress", "pending-verification", "done")
OPEN_STATUSES = tuple(s for s in STATUSES if s != "done")


@lru_cache(maxsize=None)
def _source() -> dict:
    if not SOURCE_FILE.is_file():
        return {}
    return dict(yamlio.load(SOURCE_FILE))  # type: ignore[arg-type]


def source() -> dict:
    """The roadmap source as written: {"milestones": {...}, "items": [...]}."""
    return _source()


def milestones(doc: dict | None = None) -> dict:
    """Milestone id -> what the milestone brings, in source order."""
    return dict((doc if doc is not None else source()).get("milestones") or {})


def items(doc: dict | None = None) -> list[dict]:
    """Every roadmap item as written, with its status filled in
    ("planned" when the source omits it). Raises ValueError on a
    structurally broken source."""
    doc = doc if doc is not None else source()
    miles = milestones(doc)
    out, seen = [], set()
    for raw in doc.get("items") or []:
        item = dict(raw)
        item["status"] = item.get("status") or "planned"
        if item["status"] not in STATUSES:
            raise ValueError(f"roadmap item {item.get('id')!r} has unknown status {item['status']!r}")
        if item.get("milestone") is not None and item["milestone"] not in miles:
            raise ValueError(f"roadmap item {item.get('id')!r} is on unknown milestone {item['milestone']!r}")
        if item.get("id") in seen:
            raise ValueError(f"roadmap item id {item.get('id')!r} appears twice")
        seen.add(item.get("id"))
        out.append(item)
    return out


def open_items(doc: dict | None = None) -> list[dict]:
    """The items still to do: everything not done, in source order."""
    return [i for i in items(doc) if i["status"] != "done"]


def item(item_id: str, doc: dict | None = None) -> dict | None:
    """One item by id, whole, or None when the source has no such item."""
    return next((i for i in items(doc) if i.get("id") == item_id), None)
