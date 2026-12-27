"""Gap generation: fill a subject's planned ref tree from one sample source.

Slice 4 of the refs system (#726, issue #768), per the v2 design §3. For
each gap worth filling (`data.refs.fill_targets` — identity always, other
families when a Situation names them, or the slots the caller names), one
fill run is made:

- **Identity** slots are made through the views machinery's words: when
  the type has a step whose recipe declares `views:`, the view row for
  the slot (front, side via the left profile, back) frames the ask, and
  the sample source rides as the run's picture, so the new view is a
  view *of her*. Without a views recipe, the slot's own words frame it.
- **Every other family** is made through the variant machinery: an edit
  run that starts from a filled picture — the identity front when the
  subject has one, else the sample — with the slot's words as its ask
  ("The same subject, laughing, eyes crinkled, mouth open in a laugh.").

A finished fill does **not** drop straight into the pool. It is judged
first, by machinery that already exists:

1. the checklist gate — `review_image` against the shipped `ref-fill`
   role, with the fill's own ask riding as prompt checks, so the slot's
   contract (this expression, this view, this state) is itself judged;
2. the repair chance — a fill that fails a check the fix library can
   word goes through the tune loop before it ever reaches the user;
3. the user's gate — a surviving fill is recorded **proposed**, and
   joins the pool only on approval (`data.refs.approve_fill`), unless
   its family is one the game opted into auto-accept for — and identity
   is never auto-accepted, enforced here as well as in the reading
   (`data.refs.auto_accept_families`): an identity fill waits for the
   user's word whatever the config says.

A fill the checks turn back — failed after its repair chance, or with
checks the reviewer never answered (unjudged is not a pass) — is
recorded as an attempt on the slot, never proposed: the tree shows what
was tried and what the checks said, and the slot stays a gap.

`generate`, `ask` and `edit` are callables so the whole loop runs
without a model in tests; the defaults build the real ones from the
catalog's edit workflow and the review workflow, the way the studio's
variant and tune actions do.
"""
from __future__ import annotations

import shutil
import zlib
from pathlib import Path
from typing import Callable

from depthdriver import video_ingest
from depthdriver.comfy.client import ComfyCancelled
from depthdriver.data import refs as data_refs
from depthdriver.data.refs import (approve_fill, auto_accept_families,
                                   fill_picture_path, fill_targets, record_fill)
from depthdriver.drivers import review as vision
from depthdriver.drivers import tune as tune_driver
from depthdriver.drivers import views as views_driver

REF_FILL_ROLE = "ref-fill"
# The identity family's slots against the views machinery's own names:
# the family's side is the recipe's left profile.
_VIEW_FOR_SLOT = {"front": "front", "side": "left", "back": "back"}


def require_role(game) -> dict:
    """The game's ref-fill checklist role, or a plain-words refusal: the
    role ships with the starter, and a game made before it (or one that
    dropped it) is told the tool that adds it rather than judged
    against a role it never agreed to."""
    roles = (game.checks or {}).get("roles") or {}
    if REF_FILL_ROLE not in roles:
        raise ValueError(f"this game has no {REF_FILL_ROLE!r} checklist role in its "
                         f"style/checks.yaml, so ref fills cannot be judged — run "
                         f"`dd init --force` in the game folder to add the starter's "
                         f"role, then fill again")
    return vision.role_spec(game.checks, REF_FILL_ROLE)


def fill_step(game, type_id: str, family: str) -> str:
    """The step a fill run plans against: for identity, a step whose
    recipe declares the matched views when the type has one; otherwise
    the type's first step that has a recipe at all. A type with no
    recipe has nothing to make pictures from, and says so."""
    stepped = [s for s in game.steps(type_id) if game.recipe(type_id, s)]
    if not stepped:
        raise ValueError(f"a {type_id} has no step with a recipe, so there is nothing "
                         f"to make ref fills from")
    if family == "identity":
        for step in stepped:
            if (game.recipe(type_id, step) or {}).get("views"):
                return step
    return stepped[0]


def _view_prompt(game, type_id: str, step: str, slot: str) -> str | None:
    """The views machinery's prompt for one identity slot, when the
    step's recipe declares views and names the matching view."""
    recipe = game.recipe(type_id, step) or {}
    if not recipe.get("views"):
        return None
    view = _VIEW_FOR_SLOT.get(slot)
    if view is None:
        return None
    rows = views_driver.view_rows(recipe)
    for row in rows:
        if row["slot"] == view:
            return row["prompt"]
    return None


def _load(store, type_id: str, subject_id: str) -> dict:
    if type_id not in store.game.types:
        raise ValueError(f"unknown type {type_id!r}")
    doc = store.load(subject_id)
    if doc["type"] != type_id:
        raise ValueError(f"{subject_id} is a {doc['type']}, not a {type_id}")
    return doc


def _source_for(store, doc: dict, family: str) -> tuple[Path | None, str | None]:
    """The picture a fill is made from: (path, record path). Identity
    fills are made from the sample source; the other families from the
    filled identity front when there is one, else the sample — a fill
    is always a picture of the subject, made from the subject."""
    if family != "identity":
        for entry in data_refs.identity_entries(
                store, doc["type"], doc["id"],
                extract_frames=video_ingest.extract_frames,
                format_time=video_ingest.format_time):
            if entry["slot"] == "front" and entry["exists"]:
                return entry["file"], entry["path"]
    sample = (doc.get("refs") or {}).get("sample")
    if sample:
        path = store.lay.subjects.parent / str(sample)
        if path.is_file():
            return path, str(sample)
    return None, None


def _seed_for(subject_id: str, family: str, slot: str, attempt: int) -> int:
    return 7000 + zlib.crc32(f"{subject_id}/{family}/{slot}/{attempt}".encode()) % 9000


def run_fills(game, store, type_id: str, subject_id: str, *,
              only: list[str] | None = None, client=None, ask=None,
              generate: Callable | None = None, edit: Callable | None = None,
              turns: int = tune_driver.DEFAULT_TURNS,
              log: Callable[[str], None] = print,
              cancelled: Callable[[], bool] | None = None,
              by: str | None = None, simulated: bool = False) -> dict:
    """Fill a subject's gaps worth filling, and settle each one.

    Returns a report: {"targets", "proposed", "auto_accepted", "failed",
    "unjudged", "skipped", "errors", "warnings"} — every slot the run
    touched, named, with what came of it. One slot's failure never burns
    the rest of the run; a cancel stops it whole, the way every other
    long run stops.
    """
    require_role(game)
    doc = _load(store, type_id, subject_id)
    targets, skipped = fill_targets(store, type_id, subject_id, only=only)
    accepted, accept_warnings = auto_accept_families(game)
    report: dict = {"targets": targets, "proposed": [], "auto_accepted": [],
                    "failed": [], "unjudged": [], "skipped": skipped,
                    "errors": [], "warnings": list(accept_warnings)}
    if not targets:
        return report
    fields = {}
    history = len(data_refs.subject_fills(store, type_id, subject_id))
    for i, target in enumerate(targets):
        if cancelled and cancelled():
            raise ComfyCancelled("Cancelled")
        family, slot = target["family"], target["slot"]
        label = f"{family}/{slot}"
        try:
            source, source_ref = _source_for(store, doc, family)
            if source is None:
                report["errors"].append(
                    {"family": family, "slot": slot,
                     "why": f"{subject_id} has no sample source to make fills from — "
                            f"seed one first (refs_seed), so a fill is a picture of her"})
                continue
            step = fill_step(game, type_id, family)
            fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
            seed = _seed_for(subject_id, family, slot, history + i)
            made, ask_text = _make(game, store, doc, target, step, fields, source,
                                   client=client, generate=generate, seed=seed,
                                   cancelled=cancelled)
            log(f"fill {label}: made {made.name} from {source.name}; checking it")
            settled = _judge_and_settle(
                game, store, doc, target, step, made, ask_text, source_ref,
                client=client, ask=ask, edit=edit, turns=turns, seed=seed,
                accepted=accepted, log=log, cancelled=cancelled, by=by,
                simulated=simulated)
            report[settled["bucket"]].append(settled["row"])
            doc = _load(store, type_id, subject_id)  # the settle wrote the record
        except ComfyCancelled:
            raise
        except ValueError as exc:
            report["errors"].append({"family": family, "slot": slot, "why": str(exc)})
    return report


def _make(game, store, doc: dict, target: dict, step: str, fields: dict,
          source: Path, *, client, generate: Callable | None, seed: int,
          cancelled) -> tuple[Path, str]:
    """One fill's generation: an edit run from the source picture. The
    ask is the view row's prompt for an identity slot the recipe's views
    name, else the slot's own words as a variant ask. Returns the made
    picture and the ask the checklist gate will judge it against."""
    family, slot = target["family"], target["slot"]
    view_prompt = _view_prompt(game, doc["type"], step, slot) if family == "identity" else None
    if view_prompt:
        ask_text, prompt, adjust = view_prompt, view_prompt, ""
    else:
        ask_text = f"The same subject, {target['words']}."
        prompt, adjust = None, ask_text
    dest = game.wip / "gen" / f"{doc['id']}-ref-{family}-{slot}"
    if generate is not None:
        made = generate(source=source, prompt=prompt, adjust=adjust, dest=dest,
                        seed=seed, step=step)
        return Path(made), ask_text
    from depthdriver.drivers import run as runner

    plan = runner.run(game, "edit", client=client, dest=dest,
                      type_id=doc["type"], step=step, subject=doc["id"],
                      fields=fields, images=[source], prompt=prompt,
                      adjust=adjust, seed=seed, store=store, cancelled=cancelled)
    return Path(plan.dest), ask_text


def _facing_for(target: dict) -> str | None:
    """The wanted facing for one fill, in the judge's words: an identity
    slot's view states it (front, the left profile, back — the
    views machinery's own names, through _VIEW_FOR_SLOT). Every other
    family's slot words name an expression or a state, not a direction,
    so none is stated for those fills and the checklist's facing
    check stands aside for them (issue #2150)."""
    if target["family"] != "identity":
        return None
    return views_driver.direction_for(_VIEW_FOR_SLOT.get(target["slot"]))


def _judge_and_settle(game, store, doc: dict, target: dict, step: str, made: Path,
                      ask_text: str, source_ref: str | None, *, client, ask,
                      edit, turns: int, seed: int, accepted: set[str], log,
                      cancelled, by, simulated: bool) -> dict:
    """The two machine gates and the settle: checklist, repair chance,
    then proposed (or auto-accepted, or an attempt on the record)."""
    family, slot = target["family"], target["slot"]
    label = f"{family}/{slot}"
    if ask is None:
        ask = vision.comfy_asker(game, client=client, cancelled=cancelled)

    def review(path: Path) -> dict:
        return vision.review_image(game.checks, path, REF_FILL_ROLE, ask,
                                   prompt=ask_text, facing=_facing_for(target),
                                   log=lambda _m: None)

    reviewed = review(made)
    candidate, tune_row = made, None
    if reviewed["failed"]:
        plan = vision.correction_plan(game.checks, vision.role_spec(game.checks, REF_FILL_ROLE),
                                      reviewed["failed"], clauses=reviewed.get("clauses"))
        if plan["action"] == "prompt":
            log(f"fill {label}: the checks failed ({', '.join(reviewed['failed'])}); "
                f"the tune loop gets its repair chance")
            editor = edit or tune_driver.comfy_editor(
                game, type_id=doc["type"], step=step, subject=doc["id"], seed=seed,
                client=client, cancelled=cancelled)
            dest = game.wip / "ref-fill" / f"{doc['id']}-{family}-{slot}"
            report = tune_driver.run_tune(game.checks, made, REF_FILL_ROLE, dest,
                                          review, editor, turns=turns,
                                          first_review=reviewed, seed=seed,
                                          source=None, cancelled=cancelled)
            tune_row = {"status": report["status"], "turns": report["turns"]}
            if report["status"] == "pass":
                candidate = dest / report["image"]
                reviewed = report["steps"][-1]
                reviewed = {"verdict": "pass", "failed": [], "unjudged": [],
                            "checks": []}
            else:
                last = report["steps"][-1]
                state = "unjudged" if report["status"] == "hold" else "failed"
                return _attempt(store, doc, target, state,
                                failed=last.get("failed") or reviewed["failed"],
                                unjudged=last.get("unjudged") or [],
                                tune=tune_row, by=by, simulated=simulated)
        else:
            return _attempt(store, doc, target, "failed",
                            failed=reviewed["failed"], unjudged=reviewed.get("unjudged") or [],
                            tune=None, by=by, simulated=simulated)
    if reviewed.get("unjudged"):
        return _attempt(store, doc, target, "unjudged",
                        failed=[], unjudged=reviewed["unjudged"],
                        tune=tune_row, by=by, simulated=simulated)
    # A clean pass. The picture lands in the subject's refs folder, and
    # the fill stands proposed — unless its family opted into auto-accept
    # and it is not identity, which never auto-accepts, here as in the
    # reading: the gate is the family's name, checked at the settle.
    record_path, dest = fill_picture_path(store, doc["type"], doc["id"], family, slot)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(candidate, dest)
    auto = family in accepted and family != "identity"
    fill = {"family": family, "slot": slot, "state": "proposed", "path": record_path,
            "from": source_ref,
            "checks": {"verdict": "pass", "failed": [], "unjudged": []},
            **({"tune": tune_row} if tune_row else {}),
            **({"auto": True} if auto else {}),
            **({"simulated": True} if simulated else {})}
    record_fill(store, doc["type"], doc["id"], fill, by=by)
    if auto:
        approve_fill(store, doc["type"], doc["id"], record_path, by=by)
        log(f"fill {label}: passed the checks and {family} is set to auto-accept — "
            f"it is in the pool")
        return {"bucket": "auto_accepted",
                "row": {"family": family, "slot": slot, "path": record_path}}
    log(f"fill {label}: passed the checks — it waits for your word as a proposed fill")
    return {"bucket": "proposed",
            "row": {"family": family, "slot": slot, "path": record_path}}


def _attempt(store, doc: dict, target: dict, state: str, *, failed: list[str],
             unjudged: list[str], tune: dict | None, by, simulated: bool) -> dict:
    """Record a fill the checks turned back: an attempt on the slot, with
    the checks that spoke — never a proposal, never in the pool."""
    family, slot = target["family"], target["slot"]
    fill = {"family": family, "slot": slot, "state": state,
            "checks": {"verdict": "fail" if state == "failed" else "unjudged",
                       "failed": list(failed), "unjudged": list(unjudged)},
            **({"tune": tune} if tune else {}),
            **({"simulated": True} if simulated else {})}
    record_fill(store, doc["type"], doc["id"], fill, by=by)
    return {"bucket": state,
            "row": {"family": family, "slot": slot, "failed": list(failed),
                    "unjudged": list(unjudged)}}
