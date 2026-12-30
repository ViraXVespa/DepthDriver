#!/usr/bin/env python3
"""The GPU lane's standing ready list (issue #2864): the drain
path's GPU end, derived from the board's own state.

The feeder (tools/gpu_feeder.py) dispatches what the registry
holds; until #2864 nothing derived what should stand in it, so
the lane's next tenant existed only when a seat derived it,
prepared it and staged it — the gap between runs was
seat-latency, not machine-latency. This tool is the derivation
act, standing machinery on a cadence: it reads the board (the
open needs:gpu cards, each card's native blockers), reads the
feeder registry through the queue client's own route, composes
the ready list and writes it queue-side as
feeder\\board-list.json, where the feeder reads it every cycle.

Each card on the list carries one standing, with its ground,
all of it mechanical — the derivation states, never weighs:

- blocked: an open native blocker stands. The blockers are
  named; a staged entry for the card is held by the feeder
  while the queue works the ready entries behind it.
- ready: a staged, undispatched entry stands for the card and
  no open blocker stands. The feeder dispatches it in its own
  plan order, as it always has.
- not-ready: no staged entry stands. The ground is stated —
  deferred on the card's face (issue #2888: the ruled
  set-aside — set aside until its condition exists, not
  queued, not waited on; the later act outranks the card's
  other grounds, and open blockers standing under it are
  named in its ground), preparation in course (the card
  stands claimed), no preparation seated, or
  waiting-external on the card's face.
  The derivation never authors a payload: a card's preparation
  is work on the card, seated in the ordinary course, and its
  staging is that work's act.

When the list carries no ready card, the lane's empty state is
honest or it is nothing: with --post-empty, this tool posts the
lane standing to DD #2758 in its standing form — every blocked
and not-ready ground, card by card — when the standing changes,
so the board's face reads the empty state with no seat's census
in the path. No run is manufactured; no standing proof is
re-earned.

The board is read here, on the VM side of the queue family,
because that is where it is readable: gh stands authenticated
here, and the feeder is stdlib-only and host-bound (issue
#2589). The list carries its derived-at stamp; the feeder names
a list past its freshness bound stale and honors nothing from
it, so a dead derivation names itself in the feeder's state.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = "ViraXVespa/DepthDriver"
LANE_CARD = 2758

# The feeder priority mapping, declared in protocol/laptop-queue.md
# (the staging desk reads the card's label and writes the number):
# the list's presentation order is the same translation, so the
# list and the registry never disagree about a card's band.
PRIORITY_BY_LABEL = {"priority:critical": 4, "priority:high": 3,
                    "priority:medium": 2, "priority:low": 1}
PRIORITY_DEFAULT = 2

_ISSUE_NUMBER_RE = re.compile(r"#(\d+)\s*$")


def issue_number(raw):
    """The issue number a registry entry's issue field names, in
    any of the forms the registry's history carries
    ("DepthDriver#2864", "#2864", a bare "2864"), or None. The
    same read gpu_feeder.entry_issue_number makes."""
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if not isinstance(raw, str):
        return None
    match = _ISSUE_NUMBER_RE.search(raw.strip())
    if match:
        return int(match.group(1))
    text = raw.strip()
    return int(text) if text.isdigit() else None


def card_priority(labels):
    """The card's feeder band, from its priority:* label."""
    for label in labels:
        if label in PRIORITY_BY_LABEL:
            return PRIORITY_BY_LABEL[label], label
    return PRIORITY_DEFAULT, None


def compose_board_list(cards, entries, derived_at):
    """The ready list, pure: cards are the board's open
    needs:gpu cards as {number, title, labels, blockers:
    [{number, state}]}; entries are the feeder registry's
    entries as staged. Returns the record the feeder reads:
    {derived_at, cards: [...]} in the list's order — band
    first (the protocol's mapping), then card number."""
    standing_entries = {}
    for entry in entries:
        if not isinstance(entry, dict) \
                or entry.get("status", "staged") != "staged":
            continue
        number = issue_number(entry.get("issue"))
        if number is not None and number not in standing_entries:
            standing_entries[number] = entry.get("id")
    composed = []
    for card in cards:
        number = card["number"]
        labels = card.get("labels") or []
        open_blockers = [b["number"] for b in card.get("blockers") or []
                         if b.get("state") == "open"]
        entry_id = standing_entries.get(number)
        band, priority_label = card_priority(labels)
        if "deferred" in labels:
            standing = "not-ready"
            ground = "deferred stands on the card's face"
            if open_blockers:
                named = ", ".join(f"DepthDriver#{b}"
                                  for b in open_blockers)
                ground += f"; blocked by {named} (open)"
            if entry_id:
                ground += (f"; staged entry {entry_id} stands "
                           f"held against it")
        elif open_blockers:
            standing = "blocked"
            named = ", ".join(f"DepthDriver#{b}"
                              for b in open_blockers)
            ground = f"blocked by {named} (open)"
            if entry_id:
                ground += (f"; staged entry {entry_id} stands "
                           f"held against it")
        elif "waiting-external" in labels:
            standing = "not-ready"
            ground = "waiting-external stands on the card's face"
            if entry_id:
                ground += (f"; staged entry {entry_id} stands "
                           f"held against it")
        elif entry_id:
            standing = "ready"
            ground = (f"staged entry {entry_id} stands; "
                      f"no open blocker")
        elif "claimed" in labels:
            standing = "not-ready"
            ground = ("no staged entry stands; preparation in "
                      "course (the card stands claimed)")
        else:
            standing = "not-ready"
            ground = ("no staged entry stands; no preparation "
                      "seated")
        composed.append({
            "issue": f"DepthDriver#{number}",
            "number": number,
            "title": card.get("title", ""),
            "standing": standing,
            "ground": ground,
            "blockers": open_blockers,
            "entry": entry_id,
            "priority": band,
            "priority_label": priority_label,
        })
    composed.sort(key=lambda c: (-c["priority"], c["number"]))
    return {"derived_at": derived_at, "cards": composed}


def empty_state_text(record):
    """The lane standing for DD #2758 when no card stands ready,
    in the card's standing form — or None when a ready card
    stands (the lane is not empty; nothing posts)."""
    cards = record["cards"]
    if any(c["standing"] == "ready" for c in cards):
        return None
    lines = [
        "## Lane standing — the board list's empty state "
        "(gpu_board_list, issue #2864)",
        "",
        f"Derived {record['derived_at']} from the board's own "
        f"state: the GPU lane stands empty and no card stands "
        f"ready. No run is manufactured to fill it, and no "
        f"standing proof is re-earned. The grounds, card by "
        f"card:",
        "",
    ]
    for card in cards:
        lines.append(f"- **{card['issue']}** ({card['standing']})"
                     f" — {card['ground']}.")
    if not cards:
        lines.append("- No open card carries needs:gpu.")
    lines += [
        "",
        "This standing posts from the derivation itself, on "
        "change; the lane-empty watch stands as the backstop "
        "wake. A card's preparation is its own work, seated in "
        "the ordinary course — when a run stages for a card "
        "above, the next derivation reads it ready and this "
        "standing is superseded by the tenant's.",
    ]
    return "\n".join(lines) + "\n"


def standing_digest(record):
    """The empty standing's identity, for post_empty_state's
    change test: the sha256 of the standing's canonical form —
    the record with the derivation's own derived_at stamp
    excluded (the family's standing form for an identity:
    tools/baseline_pawl.py, where a record's identity is the
    sha256 of its canonical form). The change test compares
    the standing, not the rendering: the posted text carries
    the stamp, so a digest of the text differs every cycle and
    the unchanged branch could never fire (issue #3188);
    a digest of the standing differs only when a card's
    standing or ground does."""
    standing = {key: value for key, value in record.items()
                if key != "derived_at"}
    canonical = json.dumps(standing, sort_keys=True,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --- the live reads -------------------------------------------------


def run_json(command):
    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"gpu-board-list: refused: "
                         f"{' '.join(command[:2])} failed: "
                         f"{proc.stderr.strip()[:200]}")
    try:
        return json.loads(proc.stdout)
    except ValueError:
        raise SystemExit(f"gpu-board-list: refused: "
                         f"{' '.join(command[:2])} returned no JSON")


def read_board(gh, repo):
    """The open needs:gpu cards with their native blockers,
    read from the board itself."""
    cards = run_json([gh, "issue", "list", "--repo", repo,
                      "--label", "needs:gpu", "--state", "open",
                      "--limit", "200",
                      "--json", "number,title,labels"])
    out = []
    for card in cards:
        blockers = run_json(
            [gh, "api",
             f"repos/{repo}/issues/{card['number']}"
             f"/dependencies/blocked_by"])
        out.append({
            "number": card["number"],
            "title": card.get("title", ""),
            "labels": [label["name"] for label
                       in card.get("labels") or []],
            "blockers": [{"number": b["number"],
                          "state": b.get("state", "")}
                         for b in blockers
                         if isinstance(b, dict)
                         and isinstance(b.get("number"), int)],
        })
    return out


def read_registry(client):
    """The feeder registry's entries, through the queue
    client's own read (laptop-queue.py staged --json)."""
    proc = subprocess.run([sys.executable, client, "staged", "--json"],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"gpu-board-list: refused: the queue "
                         f"client's staged read failed: "
                         f"{proc.stderr.strip()[:200]}")
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        raise SystemExit("gpu-board-list: refused: the queue "
                         "client's staged read returned no JSON")
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise SystemExit("gpu-board-list: refused: the registry "
                         "carries no entries list")
    return entries


def store_list(client, record):
    """Write the list queue-side, through the queue client's
    own store (laptop-queue.py board-list --store)."""
    import tempfile
    with tempfile.NamedTemporaryFile(
            "w", suffix=".json", prefix="board-list-",
            delete=False, encoding="utf-8") as f:
        json.dump(record, f, indent=2)
        tmp = f.name
    try:
        proc = subprocess.run(
            [sys.executable, client, "board-list", "--store", tmp],
            capture_output=True, text=True)
        if proc.returncode != 0:
            raise SystemExit(f"gpu-board-list: refused: the queue "
                             f"client's board-list store failed: "
                             f"{proc.stderr.strip()[:200]}")
    finally:
        Path(tmp).unlink(missing_ok=True)


def post_empty_state(gh, repo, record, state_path):
    """Post the empty standing to the lane card when it changed.
    The state file carries the last posted standing's digest
    (standing_digest — the standing's canonical form, its
    derived-at stamp excluded); a lane that stands ready
    clears it, so the next empty episode posts afresh. Returns
    what happened, for the caller's line."""
    text = empty_state_text(record)
    if text is None:
        if state_path is not None:
            Path(state_path).unlink(missing_ok=True)
        return "a card stands ready; nothing posted"
    digest = standing_digest(record)
    if state_path is not None and Path(state_path).exists() \
            and Path(state_path).read_text(
                encoding="utf-8").strip() == digest:
        return "the empty standing stands as posted; unchanged"
    proc = subprocess.run(
        [gh, "issue", "comment", str(LANE_CARD), "--repo", repo,
         "--body", text], capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"gpu-board-list: refused: posting the "
                         f"empty standing failed: "
                         f"{proc.stderr.strip()[:200]}")
    if state_path is not None:
        Path(state_path).write_text(digest + "\n", encoding="utf-8")
    return f"the empty standing posted to DepthDriver#{LANE_CARD}"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true",
                    help="read the board and the registry, store "
                         "the list queue-side (needs --client)")
    ap.add_argument("--client", default=None,
                    help="path to laptop-queue.py, the queue "
                         "client (live mode)")
    ap.add_argument("--gh", default="gh",
                    help="the gh executable (default: gh)")
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--cards", default=None,
                    help="offline: a JSON file of board cards")
    ap.add_argument("--registry", default=None,
                    help="offline: a JSON file of registry entries")
    ap.add_argument("--post-empty", default=None,
                    help="state file for the empty-standing "
                         "posting act (live mode)")
    args = ap.parse_args()
    derived_at = datetime.now(timezone.utc).astimezone().isoformat(
        timespec="seconds")
    if args.live:
        if not args.client:
            raise SystemExit("gpu-board-list: refused: --live "
                             "needs --client (the queue client's "
                             "path)")
        cards = read_board(args.gh, args.repo)
        entries = read_registry(args.client)
        record = compose_board_list(cards, entries, derived_at)
        store_list(args.client, record)
        ready = [c for c in record["cards"]
                 if c["standing"] == "ready"]
        line = (f"board list derived: {len(record['cards'])} "
                f"card(s), {len(ready)} ready")
        if args.post_empty is not None:
            line += "; " + post_empty_state(
                args.gh, args.repo, record, args.post_empty)
        print(line)
        return 0
    if not args.cards or not args.registry:
        raise SystemExit("gpu-board-list: refused: offline mode "
                         "needs --cards and --registry")
    cards = json.loads(Path(args.cards).read_text(encoding="utf-8"))
    entries = json.loads(Path(args.registry).read_text(
        encoding="utf-8"))
    if isinstance(entries, dict):
        entries = entries.get("entries") or []
    record = compose_board_list(cards, entries, derived_at)
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
