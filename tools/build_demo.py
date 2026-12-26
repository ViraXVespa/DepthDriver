#!/usr/bin/env python3
"""Build the public demo's populated game: the minigame fixture, its store
filled with actual records.

The demo (issue #2456) is the real studio site served by the real backend
(`dd studio --demo`) over a demo game whose store was populated with actual
results — not a static snapshot of answers with a JS mirror of the API in
front of it (the shape this build replaces; the ruling is on issue #2456).
This build performs the population: it copies the fixture game and runs the
seeding acts through the real Api over the DemoBackend — the practice seed's
sample subjects, one lore subject, a registered picture on the hero with its
review, two feedback reports, a workflow mark, subject tags — so the served
demo opens on the same contents the static demo's snapshot carried, except
they are records in a store the real backend serves, and every later read is
computed live from them.

The population is generated output: never edit it by hand, and never serve
a real game with --demo (the serve refuses any folder without this build's
marker, demo-population.json). It is built on the serving host at deploy
time and is not committed: the records carry the building host's operator
name and dates, as a real store's do, so there is no byte-stability to
scrub for — the snapshot build's scrub existed because its output was
committed, and that output is gone.

    python tools/build_demo.py [--out DIR] [--game DIR]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from depthdriver.config.load import load_game  # noqa: E402
from depthdriver.core import pictures as picreg  # noqa: E402
from depthdriver.core.jobs import Job, Registry  # noqa: E402
from depthdriver.core.store import now  # noqa: E402
from depthdriver.studio import fakes  # noqa: E402
from depthdriver.studio.api import Api  # noqa: E402
from depthdriver.studio.demo import MARKER, MARKER_SCHEMA, DemoBackend  # noqa: E402

FIXTURE = REPO / "tests" / "fixtures" / "minigame"


def seed_samples(backend: DemoBackend) -> list[str]:
    """The practice seed's acts, performed on the demo store (SimBackend
    performs them on its own first open; the demo store is populated on
    purpose instead): one sample subject from each of the game's first
    three types, each with a seed picture of its own, linked and clean."""
    game = backend.game
    made: list[tuple[str, str]] = []
    for t in game.type_ids()[:3]:
        label = game.types[t]["label"]
        sid = "sim-" + t.replace("_", "-")
        doc = backend.store.create(t, f"Sim {label}", sid)
        first = game.steps(t)[0] if game.steps(t) else None
        if first and any(f["key"] == "notes" for f in game.step_spec(t, first)["fields"]):
            doc["sections"][first]["data"] = {"notes": "Simulated sample subject."}
        pic = backend.wip() / "gen" / f"{sid}-sim-seed-front-seed01.png"
        fakes.still_png(pic, label=f"Sim {label}", view="front", seed=1)
        picreg.add_picture(doc, {"file": backend.rel(pic), "cmd": "generate", "job": "seed",
                                 "args": {}, "at": now(), "simulated": True, "step": None})
        backend.store.save(doc, propagate=False)
        made.append((sid, t))
    # The seed's links go through the Studio's typed link operation's
    # body, like every route's (DD #2872): stored once, on the first
    # sample's record, and nothing is flagged by the write.
    from depthdriver import data as data_mod
    for sid, t in made[1:]:
        data_mod.add_link(backend.store, made[0][1], made[0][0], "uses", f"{t}/{sid}")
    return [sid for sid, _ in made]


def build(out: Path, game_dir: Path) -> dict:
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(game_dir, out)
    game = load_game(out)
    backend = DemoBackend(game)
    registry = Registry(backend.layout.wip / "_studio" / "jobs.json")
    api = Api(backend, registry)

    def call(method: str, path: str, body: dict | None = None) -> dict:
        status, data = api.handle(method, "/api/studio" + path, body or {})
        if status != 200:
            raise RuntimeError(f"{method} {path} -> {status}: {data}")
        return data

    seed_samples(backend)
    # One lore subject for the demo to show, one picture with a review on
    # the hero, and two seeded reports so the feedback list and the
    # checker-miss card are not empty — the static demo's population,
    # carried over whole (its snapshot is what these acts used to feed).
    backend.store.create("lore", "Demo Lore", "sim-lore")
    step = "body"
    job = Job("generate", "sim-hero", {}, gpu=False, simulated=True)
    job.id = "dead00000001"  # fixed, so the hero's job of record is the same in every population
    job.step = step
    still = fakes.still_png(backend.wip() / "gen" / "sim-hero-sim-front.png",
                            label="Sim Hero", view="front", seed=11)
    backend.register("sim-hero", [still], job, extras=[{"seed": 11, "settings": {}}])
    checks = backend._checks("isolated")
    review = fakes.review(checks, seed=11)
    backend._write_review(backend.rel(still), "isolated", review)
    backend.file_feedback({"kind": "gap", "words": "Demo report: the hero's front picture is missing a sword.",
                           "location": {"subject_id": "sim-hero", "step_id": step}})
    backend.file_feedback({"kind": "checker-miss", "trait": "Exactly one subject", "checker_said": "passed",
                           "words": "Demo report: the checker passed this, but there are two figures in the picture.",
                           "location": {"subject_id": "sim-hero", "step_id": step, "image": backend.rel(still)}})
    setups = call("GET", "/info")["registry"]["setups"]
    first_setup = next(iter(setups))
    backend.set_mark({"scope": "workflows", "key": first_setup, "state": "working",
                      "note": "Demo mark: this setup works in practice mode."})
    # Tags on the demo subjects, so the tag pool the adjust panel offers is not empty.
    from depthdriver.data import set_field as data_set

    data_set(backend.store, "hero", "sim-hero", "tags", ["hero", "tiny"])
    data_set(backend.store, "slime", "sim-slime", "tags", ["slime", "tiny"])
    data_set(backend.store, "coin", "sim-coin", "tags", ["coin", "shiny"])
    backend.write_build()  # set_mark wrote BUILD.md as it went; the final list is the population's

    # The population proves itself before it is served: the real Api over
    # the finished store answers for the contents the demo opens on. A
    # population that does not answer is a failed build, named here at
    # build time rather than by the first visitor.
    subjects = call("GET", "/subjects")["subjects"]
    ids = {s["id"] for s in subjects}
    missing = {"sim-hero", "sim-slime", "sim-coin", "sim-lore"} - ids
    if missing:
        raise RuntimeError(f"the population is missing its subjects: {sorted(missing)}")
    reports = call("GET", "/feedback")["reports"]
    if len(reports) != 2:
        raise RuntimeError(f"the population carries {len(reports)} feedback reports, not the seeded two")

    (out / MARKER).write_text(json.dumps(
        {"schema": MARKER_SCHEMA, "fixture": game_dir.name,
         "subjects": len(subjects), "built_by": "tools/build_demo.py"},
        indent=2) + "\n", encoding="utf-8")
    return {"out": str(out), "subjects": len(subjects)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="dist/demo-game", help="output folder for the populated demo game")
    parser.add_argument("--game", default=str(FIXTURE), help="game to populate (default: the minigame fixture)")
    args = parser.parse_args()
    result = build(Path(args.out), Path(args.game))
    print(f"wrote {result['out']} ({result['subjects']} subjects)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
