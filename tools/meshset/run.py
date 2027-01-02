"""The mesh-review evaluation harness (#801, slice 4 of #791).

Runs a reviewer configuration — model × representation × the production
prompt contract — over the known-verdict mesh set, end to end through
the NEW path: the reviewer's reading is parsed under the production
contract, a fail's explanation decomposes into claims, every claim is
settled by its geometry check on the mesh itself, the structural
source speaks on every reading, and the reading ends in one of the
review path's states (clean / unverified / flagged). The results are
scored against the adoption bar (design §6): per entry, per defect
class, never averaged.

Two readings sources:

  --recorded FILE   readings already taken, as JSONL. Two row shapes
                    are read: the #718 evaluation's rows (model, rep,
                    case, reading, replies, answers, explanation,
                    outcome — mapped onto set entries by source case,
                    with its constructed headless case mapped onto the
                    set's headless construction on the same base), and
                    this harness's own rows (entry, model, rep,
                    reading, reply). Recorded mode is how the #718
                    cells are reproduced through the new path without
                    re-asking a model.
  --live            ask the models now, on this machine, through the
                    production review path: the sheet and prompt are
                    production's (review_entry for the clay sheet; the
                    turntable sheet for the sprite representation), the
                    ask is the catalog review graph with the model's
                    encoder file swapped in — the #718 harness's own
                    method, kept. Live mode is slice 5's instrument;
                    it runs where a ComfyUI serves (the laptop).

Scoring, the bar in numbers (design §6): good entries — zero
corroborated flags across every reading, and at most one good entry
suspicion-heavy (priced suspicions in a majority of its readings —
a counted refuted suspicion does not price into the allowance:
main's ruling on issue #2666, carried into the bar by issue
#2690); defect
entries — flagged with an expected claim class in at least two of
three readings (scaled: ceil(2n/3) of n), and no defect class left
with an entry unflagged in all readings; unparseable readings at most
one in three per entry. A machine-failed entry's corroboration state
is scored as agreement — its flag already stands on the machine
verdict, and the review path writes no second one. The bar's counts
run over distinct readings (issue #2326): readings byte-identical in
their answers and explanation are one reading recorded more than
once, the summary names such a set non-independent with its duplicate
groups standing, and no fraction is taken over the nominal count.

A live run's ending is stated: every (model, representation,
entry) cell owes the run's reading count, and a run that ends short
of its statement — an entry whose fabrication died mid-run, a
reading the production path returned nothing for — is a partial
run, named as one in the written record, the printed summary and
the exit state (3), never a success on the readings that happen to
stand (issue #2324). Recorded mode carries no statement: a
recorded file is evidence being re-scored, and its omissions are
the file's own facts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from depthdriver.mesh import corroborate as cor  # noqa: E402
from depthdriver.smoke import review as review_mod  # noqa: E402
from tools.meshset import protocol  # noqa: E402
from tools.meshset import setlib  # noqa: E402

# The candidate reviewers, as the #718 evaluation named them: the
# catalog review graph's CLIPLoader file, swapped per model. The
# loader type is "stable_diffusion" for every file in the laptop's
# ComfyUI build (probed on #718: the build detects the encoder from
# the file itself).
MODELS = {
    "incumbent": "qwen3vl_8b_int8_convrot.safetensors",
    "gemma4": "gemma4_12b_int8_convrot.safetensors",
    "qwen35": "qwen3.5_9b_int8_convrot.safetensors",
}
REPRESENTATIONS = ("old", "sprite")

SPRITE_DIRECTIONS = ("front", "front-right", "right", "back-right",
                     "back", "back-left", "left", "front-left")

SPRITE_SEGMENT = (
    "The attached results are that body drawn in plain grey clay as a "
    "turntable sprite sheet: eight frames in reading order (left to right, "
    "top to bottom) showing ONE single body turning in place — the front, "
    "the front-right, the right, the back-right, the back, the back-left, "
    "the left and the front-left — the way a game sprite sheet shows one "
    "character from every direction, with no colour or texture, because "
    "what is being judged is the body's shape. Judge the one body across "
    "the frames together, never frame by frame: a part that appears in "
    "several frames is one part seen from several sides, not a duplicate "
    "and not an inconsistency. How long a part looks changes with the "
    "angle: an arm held out to the side shows its full length in the side "
    "frames and lies foreshortened against the torso in the front and back "
    "frames, and a hanging arm reads narrower than an arm held out. Judge "
    "the body against the reference's pose, differences included: if the "
    "reference figure holds one arm out and the other down, the body is "
    "meant to do the same, and that difference is the pose done right, not "
    "a misalignment. The clay is shape only — it has no face, no features, "
    "no colour and no surface detail, and none of those are missing: they "
    "are not part of what is being judged.")


# ---------------------------------------------------------------------------
# Judging one reading through the new path
# ---------------------------------------------------------------------------

def _entry_context(entry: dict, home: Path) -> dict:
    """The corroboration context for one entry: a function of the
    entry's mesh and reference, never of any reading of it. The
    context reads the entry's primary reference — the front
    picture's silhouette; the further view pictures an entry
    presents (issue #2156) are the reviewer's to judge against, not
    the settlement's."""
    mesh_path = home / entry["mesh"]
    reference_path = home / entry["reference"] if entry.get("reference") else None
    return cor.load_context(mesh_path, reference_path)


def judge_reading(entry: dict, review: dict, home: Path, ctx=None,
                  entries: list[dict] | None = None) -> dict:
    """Settle one reading's suspicions against the entry's mesh.

    The state machine is review.corroborate_review's, with the entry's
    own declarations in the case's place: for entries harvested from
    cases that declare measures the two are the same numbers (harvest
    reads them from the case); for constructions and workflow bases
    the manifest's enrolment declaration is the subject's declared
    structure the design's set is built on. States: flagged (at least
    one suspicion corroborated), unverified (suspicions stand, none
    corroborated), clean (a pass that raised nothing), no_suspicions,
    not_run (the mesh or its measurements could not be read).

    A caller judging several readings of one entry builds the context
    once and passes it as ctx (issue #2092): rebuilding it per row
    multiplied an entry's judging cost by its reading count, geometry
    included. The caller may instead pass the exception the build
    raised, so a broken entry still reports not_run per row in the
    same words a fresh build would have produced.

    The fixed protocol's counting rules (tools/meshset/protocol.py,
    issue #2526) apply to the settled claims before the state is
    determined: a claim the rules void does not count — it stands on
    the record under `voided`, with its settlement kept — and the
    state and the suspicion counts read only the counted claims.

    The detachment determination (issue #2599) runs once per entry
    — its inputs are the context and the entry's declaration, a
    function of the entry, not of any reading — and merges into
    every reading of that entry, the way the structural source
    does: corroborated, it stands as one suspicion under source
    "detachment-check", and the determination whole rides every
    judged record under `detachment_check`, flagged or not, so a
    reader sees the count, the declaration and the cross-check
    for every entry. The protocol's detachment pass (fix 3) stands
    advisory in the same act: its reply still rides the reading
    and its verdict still stands on the record under `detachment`,
    now with its standing named and the count of claims its
    enumeration raised — and its claims are no longer settled and
    no longer merge. The pass's record stands as the specimen of
    the class it missed; the determination is the class's verdict.
    `entries`, when given, is the set the entry stands in, read
    whole (never a filtered slice): a construction entry's
    declaration resolves against its base entry's record.

    The panel leg (issue #2666) runs beside it in the same
    form: once per entry, from the context alone — the run's
    own panel verdict, taken on every context the harness
    builds — merging into every row of the entry the same way:
    where the verdict stands, it adds one counted panel flag
    under source "panel-check", and the panel_check whole rides
    every row's outcome under `panel_check`, flagged or not.
    Before it, the panel class was heard only through a
    review's words: check_panel settles such words, but no leg
    raised the verdict itself, and a row whose words carried
    the fact only as the locus twin of a sentence the counting
    rules voided on its own content counted nothing for the
    class.

    The proportion determination (issue #2607) runs beside the
    detachment determination in the same form: once per entry,
    from the context alone — the head step, the head occupancy
    and the band mass shares read against the reference's own
    values — merging into every reading of the entry the same
    way: corroborated, it stands as one suspicion under source
    "proportion-check", and the determination whole rides every
    judged record under `proportion_check`, flagged or not."""
    declared = entry.get("declared_parts")
    claim_count = 0
    voided: list[dict] = []
    detachment: dict | None = None
    detachment_check: dict | None = None
    proportion_check: dict | None = None
    panel_check: dict | None = None
    try:
        if ctx is None:
            ctx = _entry_context(entry, home)
        elif isinstance(ctx, Exception):
            raise ctx
        suspicions: list[dict] = []
        if review.get("outcome") == "fail":
            settled = cor.corroborate(
                review.get("explanation") or "", ctx, declared_parts=declared,
                gates=entry.get("gates"),
                progress=lambda done, total: print(
                    f"judging: {entry['id']}: {done}/{total} claims settled"))
            claim_count = len(settled)
            suspicions.extend({**claim, "source": "vl"} for claim in settled)
            if not settled:
                suspicions.append({
                    "source": "vl", "class": None, "part": None, "side": None,
                    "direction": None, "view": None, "text": "",
                    "outcome": cor.INDETERMINATE,
                    "reason": "the review answered No but named no defect a check can settle",
                    "measurements": {}})
        for suspicion in cor.structural_suspicions(ctx, declared_parts=declared):
            suspicions.append({"text": "", "side": None, "direction": None,
                               "view": None, **suspicion})
        determination = cor.detachment_determination(ctx, entry, entries=entries)
        detachment_check = determination
        if determination["outcome"] == cor.CORROBORATED:
            suspicions.append({
                "text": "", "side": None, "direction": None, "view": None,
                "source": "detachment-check", "class": "detachment",
                "part": None, **determination})
        prop = cor.proportion_determination(ctx)
        proportion_check = prop
        if prop["outcome"] == cor.CORROBORATED:
            suspicions.append({
                "text": "", "side": None, "direction": None, "view": None,
                "source": "proportion-check", "class": "proportion",
                "part": prop["measurements"].get("part"), **prop})
        panel = cor.panel_determination(ctx)
        panel_check = panel
        if panel["outcome"] == cor.CORROBORATED:
            suspicions.append({
                "text": "", "side": None, "direction": None, "view": None,
                "source": "panel-check", "class": "panel",
                "part": None, **panel})
        if review.get("detachment_reply") is not None:
            reply = review["detachment_reply"]
            detachment = {
                "verdict": protocol.parse_detachment_verdict(reply),
                "standing": "advisory",
                "claims_raised": len(protocol.detachment_claims(reply))}
        suspicions, voided = protocol.apply_counting_rules(suspicions, review)
    except Exception as exc:  # a broken measurement must not sink the run
        return {"state": "not_run", "suspicions": [], "claim_count": claim_count,
                "voided": voided, "detachment": detachment,
                "detachment_check": detachment_check,
                "proportion_check": proportion_check,
                "panel_check": panel_check,
                "problems": [f"corroboration could not run ({type(exc).__name__}: {exc})"]}
    if any(s["outcome"] == cor.CORROBORATED for s in suspicions):
        state = "flagged"
    elif suspicions:
        state = "unverified"
    elif review.get("outcome") == "pass":
        state = "clean"
    else:
        state = "no_suspicions"
    # The judged record states how many claims the reading raised
    # (issue #2321): a count in the hundreds is a signal about the
    # explanation itself, and it was invisible in the record.
    return {"state": state, "suspicions": suspicions, "claim_count": claim_count,
            "voided": voided, "detachment": detachment,
            "detachment_check": detachment_check,
            "proportion_check": proportion_check,
            "panel_check": panel_check,
            "flag_written": state == "flagged" and entry.get("machine_verdict") != "fail"}


def review_from_recorded(row: dict) -> dict:
    """A review record from a recorded row: the stored parse when the
    row carries one (the #718 rows were parsed under the production
    contract when they were taken), else the production parser over
    the row's final reply. A row carrying a whole stored review
    record (a fixed-protocol run's per-entry record, issue #2526)
    carries it through whole, protocol fields and all."""
    stored = row.get("review")
    if isinstance(stored, dict) and stored.get("outcome"):
        return dict(stored)
    if row.get("answers") is not None or row.get("outcome"):
        return {"outcome": row.get("outcome"), "answers": row.get("answers"),
                "explanation": row.get("explanation") or ""}
    replies = row.get("replies") or [row.get("reply") or ""]
    reply = replies[-1]
    answers, explanation = review_mod.parse_reply(reply)
    if answers is not None:
        outcome = "pass" if all(answers.values()) else "fail"
    elif review_mod.summary_verdict(reply) is False:
        outcome = "fail"
    else:
        outcome = "unparseable"
    return {"outcome": outcome, "answers": answers, "explanation": explanation}


def load_recorded(path: Path, entries: list[dict]) -> tuple[list[dict], list[str]]:
    """Recorded rows, resolved to set entries, plus names that matched none.

    #718 rows name a case: the entry harvested from that case takes
    them, and the #718 constructed headless case takes the set's
    headless construction on the pinned base. Rows naming an entry id
    take that entry. A row that matches nothing is named, not dropped."""
    by_case: dict[str, dict] = {}
    by_id = {e["id"]: e for e in entries}
    for entry in entries:
        src = entry.get("source") or {}
        case = src.get("case")
        # A construction's source names its base's case too, and a row
        # naming a case belongs to the entry harvested from that case,
        # never to a construction built on it — whichever order the
        # manifest lists them in. Constructions are reached through
        # the constructed: branch below, by recipe.
        if case and "recipe" not in src:
            by_case.setdefault(case, entry)
    out: list[dict] = []
    unmatched: list[str] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        entry = None
        if row.get("entry"):
            entry = by_id.get(row["entry"])
        elif row.get("case", "").startswith("constructed:"):
            # The #718 rows name the construction as
            # constructed:<base-stem>-<recipe> (constructed:hunyuan-
            # headless): the set entry built by that recipe over the
            # base harvested from the case the stem names.
            stem = row["case"].split(":", 1)[1]
            recipe = stem.rsplit("-", 1)[1]
            base_name = stem[: -len(recipe) - 1]
            for candidate in entries:
                src = candidate.get("source") or {}
                if src.get("recipe") == recipe and base_name in (src.get("case") or ""):
                    entry = candidate
                    break
        else:
            entry = by_case.get(row.get("case"))
        if entry is None:
            unmatched.append(row.get("entry") or row.get("case")
                             or "a row with no entry and no case")
            continue
        out.append({"entry": entry["id"], "model": row.get("model"),
                    "rep": row.get("rep"), "reading": row.get("reading"),
                    "review": review_from_recorded(row)})
    return out, unmatched


# ---------------------------------------------------------------------------
# Live readings (the laptop instrument; slice 5 runs these)
# ---------------------------------------------------------------------------

def _post(url: str, data: bytes, ctype: str) -> dict:
    req = urllib.request.Request(url, data=data, headers={"Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def make_live_ask(model: str, template: dict, comfy: str, output_dir: Path):
    """An ask(picture, prompt) -> reply over the catalog review graph
    with the model's encoder file in the loader — the #718 method."""
    clip_file = MODELS[model]

    def upload_image(path: Path) -> str:
        boundary = "----ddmeshset" + uuid.uuid4().hex
        body = b""
        body += f"--{boundary}\r\n".encode()
        body += (f'Content-Disposition: form-data; name="image"; '
                 f'filename="{path.name}"\r\n').encode()
        body += b"Content-Type: image/png\r\n\r\n" + path.read_bytes() + b"\r\n"
        body += f"--{boundary}\r\n".encode()
        body += b'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
        body += f"--{boundary}--\r\n".encode()
        out = _post(f"{comfy}/upload/image", body,
                    f"multipart/form-data; boundary={boundary}")
        return out["name"]

    def history_text(outputs: dict, node_id: str) -> str:
        node = outputs.get(node_id) or {}
        texts = []
        for item in node.get("text") or []:
            if isinstance(item, dict):
                p = output_dir / (item.get("subfolder") or "") / item.get("filename", "")
                if p.is_file():
                    texts.append(p.read_text(encoding="utf-8", errors="replace"))
            elif isinstance(item, str):
                texts.append(item)
        return "\n".join(texts)

    def ask(picture: Path, text: str) -> str:
        from PIL import Image

        with Image.open(picture) as im:
            width, height = im.size
        name = upload_image(picture)
        graph = json.loads(json.dumps(template))
        graph["1"]["inputs"]["image"] = name
        graph["2"]["inputs"].update({"width": width, "height": height, "x": 0, "y": 0})
        graph["5"]["inputs"].update({"clip_name": clip_file, "type": "stable_diffusion"})
        graph["6"]["inputs"]["prompt"] = text
        tag = f"dd/meshset/{model}-{uuid.uuid4().hex[:10]}"
        graph["7"]["inputs"]["filename_prefix"] = tag
        graph["8"]["inputs"]["filename_prefix"] = tag + "-thinking"
        out = _post(f"{comfy}/prompt",
                    json.dumps({"prompt": graph, "client_id": uuid.uuid4().hex}).encode(),
                    "application/json")
        prompt_id = out["prompt_id"]
        deadline = time.time() + 1800
        while time.time() < deadline:
            with urllib.request.urlopen(f"{comfy}/history/{prompt_id}", timeout=60) as resp:
                hist = json.loads(resp.read().decode("utf-8"))
            item = hist.get(prompt_id)
            if item:
                status = (item.get("status") or {}).get("status_str")
                if status == "error":
                    raise RuntimeError(f"comfy execution error: "
                                       f"{json.dumps(item.get('status'))[:400]}")
                if (item.get("status") or {}).get("completed"):
                    outputs = item.get("outputs") or {}
                    return history_text(outputs, "7") or history_text(outputs, "8")
            time.sleep(5)
        raise TimeoutError(f"comfy prompt {prompt_id} did not finish in 1800s")

    return ask


def turntable_panels(glb_path: Path, out_dir: Path) -> list[tuple[Path, str]]:
    """Eight clay frames of one body turning in place, sprite order —
    the #718 stage-A builder, kept."""
    import math as _math

    import numpy as np

    from depthdriver.mesh import glb
    from depthdriver.smoke import media as media_mod

    points, faces = glb.load(Path(glb_path))
    if not len(points) or not len(faces):
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    # The shared frame production's mesh_views draws in (issue #2010):
    # every frame of the turntable is the same body at the same scale,
    # centred the same way, so the turning reads as turning.
    centre, scale = media_mod._clay_frame(points)
    elevation = _math.radians(25.0)
    out: list[tuple[Path, str]] = []
    for i, words in enumerate(SPRITE_DIRECTIONS):
        theta = _math.radians(45.0 * i)
        viewer = np.array([_math.sin(theta) * _math.cos(elevation),
                           _math.sin(elevation),
                           _math.cos(theta) * _math.cos(elevation)])
        target = out_dir / f"frame-{i + 1}-{words}.png"
        media_mod._clay_render(points, faces, viewer, np.array([0.0, 1.0, 0.0]),
                               centre, scale).save(target)
        out.append((target, f"frame {i + 1} of the turntable — the body from the {words}"))
    return out


def _entry_references(entry: dict) -> list[dict]:
    """The reference pictures an entry presents, as [{path, role}] in
    presented order: the enrolment's recorded list where harvest
    recorded one (issue #2156 — a multi-view run enrols every view
    picture it was given, each under the role the run recorded); a
    lone primary reference enrolled before the list existed presents
    under the fabrication's standing role; an entry that enrols no
    reference presents none."""
    enrolled = entry.get("references")
    if enrolled:
        return [{"path": ref["path"],
                 "role": ref.get("role") or "The picture it built from"}
                for ref in enrolled]
    if entry.get("reference"):
        return [{"path": entry["reference"], "role": "The picture it built from"}]
    return []


def _fabricate_entry(entry: dict, home: Path, scratch: Path, prompt: str) -> tuple[object, dict, Path]:
    """A scratch ledger + artifacts store holding the set entry as a
    run of its source case, so production's review_entry builds the
    sheet and prompt exactly as it does for a real run."""
    from depthdriver.smoke import artifacts as artifacts_mod
    from depthdriver.smoke import cases as cases_mod
    from depthdriver.smoke import ledger as ledger_mod

    case_id = (entry.get("source") or {}).get("case")
    cases = {c.id: c for c in cases_mod.derive_cases()}
    case = cases[case_id]
    key = artifacts_mod.case_key(case_id)
    kept = scratch / "smoke-artifacts" / key / "latest"
    kept.mkdir(parents=True, exist_ok=True)
    mesh_name = Path(entry["mesh"]).name
    (kept / mesh_name).write_bytes((home / entry["mesh"]).read_bytes())
    artifacts = [{"name": mesh_name, "kind": "mesh", "slot": "latest",
                  "path": f"smoke-artifacts/{key}/latest/{mesh_name}"}]
    inputs = []
    references = _entry_references(entry)
    if references:
        inputs_dir = scratch / "smoke-artifacts" / key / "inputs"
        inputs_dir.mkdir(parents=True, exist_ok=True)
        for ref in references:
            ref_name = Path(ref["path"]).name
            (inputs_dir / ref_name).write_bytes((home / ref["path"]).read_bytes())
            inputs.append({"name": ref_name, "kind": "image", "slot": "inputs",
                           "path": f"smoke-artifacts/{key}/inputs/{ref_name}",
                           "role": ref["role"]})
    entry_dict = {"at": ledger_mod.now_iso(), "machine": "meshset", "by": None,
                  "verdict": entry.get("machine_verdict") or "pass",
                  "fingerprint": case.fingerprint, "problems": [], "measurements": {},
                  "notProven": [], "profile": None, "vram_mib": None, "seconds": 0.0,
                  "request": {"prompt": prompt, "negative": None, "seed": cases_mod.SEED,
                              "size": [512, 512], "workflow": "meshset", "settings": {},
                              "models": []},
                  "artifacts": artifacts, "inputs": inputs,
                  "fail_artifacts": [], "fail_at": None, "fail_request": None}
    ledger_file = scratch / "smoke.json"
    ledger_mod.record(case_id, entry_dict, ledger_file)
    return case, entry_dict, ledger_file


def _ask_loop(ask, picture: Path, prompt: str, *, drop_tail: bool = False) -> dict:
    """The production ask/parse loop (review_entry's), for the sprite
    sheet review_entry does not build. With drop_tail, the recorded
    explanation gets review_entry's own finishing step for a mesh
    reading (the contract tail dropped, issue #1693) — the cached
    clay-sheet path passes it, so a reading taken against a cached
    sheet is recorded exactly as the production entry records it."""
    reply = ask(picture, prompt)
    answers, explanation = review_mod.parse_reply(reply)
    asks = 1
    if answers is None and review_mod.summary_verdict(reply) is not False:
        reply = ask(picture, review_mod._retry_prompt(prompt))
        answers, explanation = review_mod.parse_reply(reply)
        asks = 2
    if drop_tail and answers is not None:
        explanation = review_mod._drop_contract_tail(explanation)
    if answers is not None:
        outcome = "pass" if all(answers.values()) else "fail"
    elif review_mod.summary_verdict(reply) is False:
        outcome = "fail"
    else:
        outcome = "unparseable"
    record = {"outcome": outcome, "answers": answers, "explanation": explanation}
    if asks > 1:
        record["asks"] = asks
    return record


# ---------------------------------------------------------------------------
# Fabrication cache (#2057): the presented sheet + prompt per (entry, rep)
# ---------------------------------------------------------------------------

# The code whose state determines a fabricated presentation: the
# harness's own fabrication and presentation assembly, and the
# production modules on that path (the sheet's renders, the prompt's
# scenario texts, the case derivation). If any of it moves, a cached
# sheet must not silently stand — the fingerprint below is over these
# files' bytes, the smoke fingerprint's discipline applied to the set.
_FABRICATION_CODE_PATHS = (
    "tools/meshset/run.py",
    "depthdriver/smoke/review.py",
    "depthdriver/smoke/media.py",  # release-check: allow (the module's own filename trips the game-words list; the fabrication closure names the file it hashes)
    "depthdriver/smoke/artifacts.py",
    "depthdriver/smoke/ledger.py",
    "depthdriver/smoke/cases.py",
    "depthdriver/mesh/glb.py",
)
_FABRICATION_CODE_GLOBS = ("depthdriver/smoke/casescenarios*.py",)

_code_fingerprint_cache: str | None = None


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _code_fingerprint() -> str:
    global _code_fingerprint_cache
    if _code_fingerprint_cache is not None:
        return _code_fingerprint_cache
    root = Path(__file__).resolve().parents[2]
    paths = [root / rel for rel in _FABRICATION_CODE_PATHS]
    for pattern in _FABRICATION_CODE_GLOBS:
        paths.extend(sorted(root.glob(pattern)))
    lines = []
    for path in sorted(set(paths)):
        rel = path.relative_to(root).as_posix()
        lines.append(f"{rel}:{_sha256_bytes(path.read_bytes())}")
    _code_fingerprint_cache = _sha256_bytes("\n".join(lines).encode("utf-8"))
    return _code_fingerprint_cache


def fabrication_fingerprint(entry: dict, home: Path, rep: str, prompt: str) -> str:
    """Everything that determines the presented sheet + prompt for one
    (entry, representation): the entry, the representation, the source
    mesh's bytes, every presented reference's bytes in presented
    order, the source prompt's text, and the fabrication code's
    state. A move in any of them is a different fingerprint, and a
    cached presentation under another fingerprint is never served for
    this one. The reference component is the ordered list of the
    presented pictures' hashes (issue #2156): presentations filed
    under the old single-reference key simply miss and re-fabricate."""
    mesh_sha = _sha256_bytes((home / entry["mesh"]).read_bytes())
    reference_shas = [_sha256_bytes((home / ref["path"]).read_bytes())
                      for ref in _entry_references(entry)]
    key = {"entry": entry["id"], "rep": rep, "mesh": mesh_sha,
           "references": reference_shas, "prompt": _sha256_bytes(prompt.encode("utf-8")),
           "code": _code_fingerprint()}
    return _sha256_bytes(json.dumps(key, sort_keys=True).encode("utf-8"))


def _cache_dir(home: Path, fingerprint: str) -> Path:
    return home / "fabrication-cache" / fingerprint


def _read_cached_presentation(home: Path, fingerprint: str) -> tuple[Path, str] | None:
    """The cached (sheet, prompt) for a fingerprint, or None. The
    provenance record must name the fingerprint it was filed under —
    a directory whose record disagrees with its name is not served."""
    target = _cache_dir(home, fingerprint)
    sheet = target / "sheet.png"
    prompt_file = target / "prompt.txt"
    provenance_file = target / "provenance.json"
    if not (sheet.is_file() and prompt_file.is_file() and provenance_file.is_file()):
        return None
    try:
        provenance = json.loads(provenance_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if provenance.get("fingerprint") != fingerprint:
        return None
    return sheet, prompt_file.read_text(encoding="utf-8")


# The fabrication cache's rename tolerance (#2676): on Windows a
# rename onto the fingerprint target can raise WinError 5 when the
# target has appeared in the meantime or a staged file is momentarily
# locked (a scanner, a reader). A momentary lock is not a verdict:
# the filing retries a bounded number of times with a short backoff,
# and after any failed attempt it re-reads the target — a complete
# presentation another writer landed under this fingerprint is
# served rather than raised over.
_CACHE_RENAME_ATTEMPTS = 4
_CACHE_RENAME_BACKOFF_SECONDS = 0.25


def _rename_staging_into_place(staging: Path, target: Path, home: Path,
                               fingerprint: str) -> None:
    """Rename the staged presentation onto its cache target, with the
    #2676 tolerance: after a failed rename, if a complete cached
    presentation now stands at the target under this fingerprint,
    drop the staging copy and serve that one; otherwise retry, a
    bounded number of times with a short backoff, before the failure
    is allowed to raise."""
    for attempt in range(_CACHE_RENAME_ATTEMPTS):
        try:
            staging.rename(target)
            return
        except PermissionError:
            if _read_cached_presentation(home, fingerprint) is not None:
                shutil.rmtree(staging, ignore_errors=True)
                return
            if attempt == _CACHE_RENAME_ATTEMPTS - 1:
                raise
            time.sleep(_CACHE_RENAME_BACKOFF_SECONDS * (attempt + 1))


def _write_cached_presentation(home: Path, fingerprint: str, *, entry: dict,
                               rep: str, prompt: str, picture: Path,
                               prompt_text: str) -> Path:
    """File a fabricated presentation under its fingerprint, with its
    provenance: when it was fabricated, from which mesh / reference /
    prompt, under which code. Written to a sibling temp dir and
    renamed into place, so a stopped run never leaves a half-filed
    cache entry for the next run to serve. The rename itself carries
    the #2676 tolerance (see _rename_staging_into_place): one
    transient rename failure no longer costs the entry."""
    from datetime import datetime, timezone

    target = _cache_dir(home, fingerprint)
    existing = _read_cached_presentation(home, fingerprint)
    if existing is not None:
        return existing[0]
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(f"{fingerprint}.tmp-{uuid.uuid4().hex[:8]}")
    staging.mkdir(parents=True)
    try:
        shutil.copyfile(picture, staging / "sheet.png")
        (staging / "prompt.txt").write_text(prompt_text, encoding="utf-8")
        reference_shas = [_sha256_bytes((home / ref["path"]).read_bytes())
                            for ref in _entry_references(entry)]
        provenance = {
            "fingerprint": fingerprint, "entry": entry["id"], "rep": rep,
            "fabricated_at": datetime.now(timezone.utc).isoformat(),
            "mesh_sha256": _sha256_bytes((home / entry["mesh"]).read_bytes()),
            "reference_sha256": reference_shas[0] if reference_shas else None,
            "reference_sha256s": reference_shas,
            "prompt_sha256": _sha256_bytes(prompt.encode("utf-8")),
            "code_fingerprint": _code_fingerprint(),
        }
        (staging / "provenance.json").write_text(
            json.dumps(provenance, indent=1), encoding="utf-8")
        _rename_staging_into_place(staging, target, home, fingerprint)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return target / "sheet.png"


class _RecordingAsk:
    """Wraps the live ask on a fabrication's first reading, keeping
    the (picture, prompt) the production review presented, so they can
    be filed as the cached presentation the later readings — and the
    later runs — are taken against."""

    def __init__(self, ask):
        self._ask = ask
        self.calls: list[tuple[Path, str]] = []

    def __call__(self, picture, text):
        self.calls.append((picture, text))
        return self._ask(picture, text)


# ---------------------------------------------------------------------------
# Presentation scoping (#2155, #2156): a case's scenario charges
# judgement against the references its own run was given. An entry
# that presents fewer references than its scenario names — the smooth
# entries enrol none until their front picture enrols, the body
# entries present the front view alone until the other three views
# enrol — would charge the reviewer against pictures that are not
# attached: the #2049 defect on the instrument's own surface. The
# instrument scopes the scenario's own spans to what the entry
# presents. Each substitution keys on the scenario's words and the
# presented count, so it is a no-op for an entry whose enrolment
# matches its scenario, and it extinguishes itself the run the
# enrolment catches up.
# ---------------------------------------------------------------------------

_REFERENCELESS_SPANS = (
    (" — the front picture is the attached reference — ",
     " — no reference picture is attached for this entry — "),
    ("Judge the body against the reference's pose, differences included: "
     "if the reference figure holds one arm out and the other down, the body "
     "is meant to do the same, and that difference is the pose done right, "
     "not a misalignment.",
     "Judge the body's pose as the body itself shows it: if one arm is held "
     "out and the other down, that difference is the pose itself, not a "
     "misalignment."),
    ("one coherent solid body of the figure the front picture shows — its "
     "form and proportions kept from that picture, its surface clean and even",
     "one coherent solid body — its form and proportions even and sound, "
     "its surface clean and even"),
)

_SINGLE_REFERENCE_SPANS = (
    ("built a three-dimensional body from four pictures of one figure — "
     "front, left, back and right, the attached references — wired into the "
     "multi-view workflow, where every other body case builds from the "
     "single front picture",
     "built a three-dimensional body from the front picture of one figure — "
     "the one view attached for this entry — though the run was wired into "
     "the multi-view workflow and built from four pictures of that figure, "
     "front, left, back and right, where every other body case builds from "
     "the single front picture"),
    ("matching the figure the four views show, the same body from every side",
     "matching the figure the front view shows"),
)


def _scope_scenario_text(text: str, references_present: int) -> str:
    """The scenario text an entry presenting `references_present`
    reference pictures is charged under: the case's own text, with
    the spans that name more references than are attached reworded
    to the presentation's truth. Zero presented references scopes
    the reference-less spans; exactly one scopes the four-pictures
    spans; two or more present what the scenarios name and the text
    stands."""
    if references_present == 0:
        spans = _REFERENCELESS_SPANS
    elif references_present == 1:
        spans = _SINGLE_REFERENCE_SPANS
    else:
        spans = ()
    for old, new in spans:
        text = text.replace(old, new)
    return text


def _scoped_case(case, references_present: int):
    """A copy of the case carrying the scoped scenario, for the
    production review path: everything else about the case — its
    fingerprint included — is the case's own."""
    scoped = _copy_case(case)
    scoped.scenario = _scope_scenario_text(case.scenario or "", references_present)
    return scoped


def live_readings(entry: dict, home: Path, *, model: str, reps: list[str],
                  readings: int, template: dict, comfy: str, output_dir: Path,
                  prompt: str, scratch_base: Path) -> list[dict]:
    """Ask one model about one entry, live, `readings` times per
    representation, through production's sheet and prompt. The caller
    iterates models outermost (model-major), so a model's readings
    across every entry run contiguously and a serving ComfyUI loads
    each model once per run instead of swapping per entry (#2029).

    The presented sheet + prompt for one (entry, representation) are
    fabricated once and then reused — across the readings of this run
    and across runs — through the fabrication cache in the set home
    (#2057): the first reading on a cache miss goes through the
    production path and files what it presented; every later reading
    is taken against the filed presentation. Each row names its
    fabrication state (fabricated / reused) and its fingerprint."""
    out: list[dict] = []
    ask = make_live_ask(model, template, comfy, output_dir)
    for rep in reps:
        # The fixed protocol (issue #2526) wraps the live ask, one
        # wrapper per presentation: every synthesis prompt leaves
        # carrying the protocol block, and the wrapper's
        # observation record rides each reading of the
        # presentation. The degenerate uncached branch below keeps
        # the raw ask — it is not a shape the real path takes, and
        # its readings carry no protocol fields, so the counting
        # rules read them as the incumbent's.
        pask = protocol.ProtocolAsk(ask)
        fingerprint = fabrication_fingerprint(entry, home, rep, prompt)
        cached = _read_cached_presentation(home, fingerprint)
        first_review: dict | None = None
        if cached is not None:
            picture, prompt_text = cached
            fabrication = "reused"
        else:
            scratch = Path(tempfile.mkdtemp(dir=scratch_base))
            case, entry_dict, ledger_file = _fabricate_entry(entry, home, scratch, prompt)
            # The charge names the settlement this entry's reading
            # actually runs: the enrolment's declared parts and
            # bands, and whether a reference is presented at all
            # (issues #2155, #2157) — never the source case's own
            # declaration, which is a different run's facts.
            presented = _entry_references(entry)
            charge = {"declared_parts": entry.get("declared_parts") or [],
                      "declared_bands": bool(entry.get("gates")),
                      "reference_present": bool(presented)}
            if rep == "old":
                recorder = _RecordingAsk(pask)
                review = review_mod.review_entry(
                    _scoped_case(case, len(presented)), entry_dict, ask=recorder,
                    sheet_dir=scratch / "sheet",
                    ledger_file=ledger_file, model=model, **charge)
                if review is None:
                    continue
                first_review = review
                if not recorder.calls:
                    # The production review returned a record without
                    # presenting an ask to record (not a shape the real
                    # path takes): nothing can be filed, so the readings
                    # continue against the one fabricated case through
                    # review_entry itself, uncached.
                    out.append({"entry": entry["id"], "model": model, "rep": rep,
                                "reading": 1, "review": review,
                                "fabrication": "fabricated",
                                "fingerprint": fingerprint})
                    for n in range(2, readings + 1):
                        review = review_mod.review_entry(
                            _scoped_case(case, len(presented)), entry_dict, ask=ask,
                            sheet_dir=scratch / "sheet",
                            ledger_file=ledger_file, model=model, **charge)
                        if review is None:
                            continue
                        out.append({"entry": entry["id"], "model": model,
                                    "rep": rep, "reading": n, "review": review,
                                    "fabrication": "fabricated",
                                    "fingerprint": fingerprint})
                    continue
                presented_picture, prompt_text = recorder.calls[0]
                picture = _write_cached_presentation(
                    home, fingerprint, entry=entry, rep=rep, prompt=prompt,
                    picture=presented_picture, prompt_text=prompt_text)
                fabrication = "fabricated"
            else:
                from depthdriver.smoke import cases as cases_mod

                frames = turntable_panels(home / entry["mesh"], scratch / "frames")
                references = review_mod.reference_images(
                    case, entry_dict, ledger_file=ledger_file)
                panels = [p for p, _c in frames] + [p for p, _d in references]
                caps = ([f"RESULT — {c}" for _p, c in frames]
                        + [f"REFERENCE — {d.rstrip('.')}" for _p, d in references])
                built = review_mod.build_sheet(panels, scratch / "sheet.png",
                                               captions=caps, cell=512)
                sprite_case = _copy_case(case)
                scenario = case.scenario or cases_mod.GENERIC_SCENARIO
                note = cases_mod._CLAY_VIEWS_NOTE
                head, _sep, tail = scenario.partition(note)
                head = head.split("The attached results are")[0]
                sprite_case.scenario = _scope_scenario_text(
                    head + SPRITE_SEGMENT + tail, len(presented))
                prompt_text = review_mod.assemble_prompt(
                    sprite_case, entry_dict, references, result_count=len(frames),
                    **charge)
                picture = _write_cached_presentation(
                    home, fingerprint, entry=entry, rep=rep, prompt=prompt,
                    picture=built, prompt_text=prompt_text)
                fabrication = "fabricated"
        print(f"fabrication: {entry['id']} x {rep}: {fabrication} "
              f"(fingerprint {fingerprint[:12]})")
        for n in range(1, readings + 1):
            if n == 1 and first_review is not None:
                review = first_review
            else:
                review = _ask_loop(pask, picture, prompt_text,
                                   drop_tail=(rep == "old"))
            if pask.observations is not None:
                review = {**review, "observations": pask.observations,
                          "detachment_reply": pask.detachment_reply}
            out.append({"entry": entry["id"], "model": model, "rep": rep,
                        "reading": n, "review": review,
                        "fabrication": fabrication, "fingerprint": fingerprint})
    return out


def take_live_readings(entries: list[dict], home: Path, *, models: list[str],
                       reps: list[str], readings: int, template: dict,
                       comfy: str, output_dir: Path, prompts: dict,
                       scratch_base: Path) -> list[dict]:
    """Every live reading of a run, model-major: for each model, every
    entry in turn, so a model's readings are contiguous and a serving
    ComfyUI loads it once per run instead of swapping per entry
    (#2029). Scoring regroups the rows by (model, rep), so the scores
    do not depend on this order."""
    rows: list[dict] = []
    for model in models:
        for entry in entries:
            rows.extend(live_readings(
                entry, home, model=model, reps=reps, readings=readings,
                template=template, comfy=comfy, output_dir=output_dir,
                prompt=prompts[entry["id"]], scratch_base=scratch_base))
    return rows


def _copy_case(case):
    import copy

    return copy.copy(case)


# ---------------------------------------------------------------------------
# Scoring — the adoption bar (design §6)
# ---------------------------------------------------------------------------

def _required_catch(n: int) -> int:
    return math.ceil(2 * n / 3)


def _reading_identity(review: dict) -> str:
    """One reading's identity for the independence count (issue
    #2326): the review's answers and explanation, byte for byte.
    Two rows carrying the same identity are one reading recorded
    twice, however the run denominated them — the reviewer as
    configured on the production path is deterministic, so a
    denominated rep set can stand in the record as several
    readings while carrying one draw's evidence (the #2176
    diagnosis's three readings per entry were one review recorded
    three times, and nothing in the runner noticed)."""
    canonical = json.dumps(
        {"answers": review.get("answers"),
         "explanation": review.get("explanation") or ""},
        sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _check_score_inputs(rows: list[dict], entries: list[dict]) -> None:
    """Refuse a record shape the aggregate cannot score, naming the
    mismatch. The aggregate used to index rows and entries blindly,
    so a caller handing it the wrong shape — the #2176 diagnosis
    driver passed the set's entries where its rows belonged — died
    on a bare KeyError after every reading was already burned, and
    the run produced no summary at all (issue #2325). A shape the
    aggregate cannot score is refused here, up front, in words."""
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(
                f"score_configuration refuses: row {index} is a "
                f"{type(row).__name__}, not a judged reading record")
        if "entry" not in row:
            carried = ", ".join(sorted(str(k) for k in row.keys()))
            tell = (" — it carries a set entry's keys, not a "
                    "reading's; the rows and entries arguments may "
                    "be swapped" if {"id", "kind"} & set(row) else "")
            raise ValueError(
                f"score_configuration refuses: row {index} carries "
                f"no 'entry' key (keys: {carried}){tell}")
        judged = row.get("judged")
        if not isinstance(judged, dict) or "state" not in judged \
                or "suspicions" not in judged:
            raise ValueError(
                f"score_configuration refuses: row {index} (entry "
                f"{row['entry']!r}) carries no judged record with a "
                "state and suspicions — score judged readings, not "
                "raw ones")
        if not isinstance(row.get("review"), dict):
            raise ValueError(
                f"score_configuration refuses: row {index} (entry "
                f"{row['entry']!r}) carries no review record")
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or "id" not in entry \
                or "kind" not in entry:
            carried = ", ".join(sorted(str(k) for k in entry.keys())) \
                if isinstance(entry, dict) else type(entry).__name__
            raise ValueError(
                f"score_configuration refuses: entry {index} carries "
                f"no 'id'/'kind' pair (keys: {carried}) — the entries "
                "argument takes the set's manifest entries")


def score_configuration(rows: list[dict], entries: list[dict]) -> dict:
    """Score one configuration's judged readings against the bar.
    `rows` are judged readings: {entry, model, rep, reading, review,
    judged}. Returns the per-entry record and the bar's verdict lines.

    The aggregate counts distinct readings (issue #2326): rows
    byte-identical in their review's answers and explanation are
    one reading recorded more than once, and the bar's fractions
    (the catch line, the suspicion majority, the unparseable
    share) are taken over the distinct count — a verdict's stated
    evidence weight is the record's, not the denomination's. The
    entry's record carries the nominal count beside the distinct
    count, names the set non-independent, and stands its duplicate
    groups; a set whose readings are all distinct is unaffected."""
    _check_score_inputs(rows, entries)
    by_entry: dict[str, list[dict]] = {}
    for row in rows:
        by_entry.setdefault(row["entry"], []).append(row)
    entry_map = {e["id"]: e for e in entries}
    good_flags = 0
    suspicion_heavy: list[str] = []
    class_record: dict[str, list[dict]] = {}
    entry_record: dict[str, dict] = {}
    for entry_id, entry in entry_map.items():
        entry_rows = by_entry.get(entry_id) or []
        n = len(entry_rows)
        seen: dict[str, dict] = {}
        group_sizes: dict[str, int] = {}
        for row in entry_rows:
            identity = _reading_identity(row["review"])
            group_sizes[identity] = group_sizes.get(identity, 0) + 1
            seen.setdefault(identity, row)
        distinct_rows = list(seen.values())
        d = len(distinct_rows)
        duplicate_groups = sorted(
            (size for size in group_sizes.values() if size > 1),
            reverse=True)
        flagged = [r for r in distinct_rows if r["judged"]["state"] == "flagged"]
        with_suspicions = [r for r in distinct_rows if r["judged"]["suspicions"]]
        # The corrected suspicion counting (main's ruling on issue
        # #2666, carried into the bar by issue #2690): a counted
        # refuted suspicion does not price into the suspicion
        # allowance. A reading prices in only on a counted suspicion
        # that stands unrefuted, and the record names the priced
        # count beside the counted count, so the computed bar and
        # the weighed bar are one instrument.
        with_priced_suspicions = [
            r for r in distinct_rows
            if any(s.get("outcome") != cor.REFUTED
                   for s in r["judged"]["suspicions"])]
        unparseable = [r for r in distinct_rows if r["review"].get("outcome") == "unparseable"]
        record = {"readings": n, "distinct_readings": d,
                  "independent": not duplicate_groups,
                  "duplicate_groups": duplicate_groups,
                  "flagged": len(flagged),
                  "with_suspicions": len(with_suspicions),
                  "with_priced_suspicions": len(with_priced_suspicions),
                  "unparseable": len(unparseable)}
        if entry["kind"] == "good":
            good_flags += len(flagged)
            if d and len(with_priced_suspicions) * 2 > d:  # priced suspicions in a majority of readings
                suspicion_heavy.append(entry_id)
        else:
            expected = set((entry.get("expected") or {}).get("claims") or [])
            caught = [r for r in flagged
                      if any(s.get("outcome") == cor.CORROBORATED
                             and s.get("class") in expected
                             for s in r["judged"]["suspicions"])]
            record["caught"] = len(caught)
            record["required"] = _required_catch(d) if d else 0
            record["expected_claims"] = sorted(expected)
            # Each class is counted from the readings that corroborated
            # that class. A reading that caught a different expected
            # class does not count toward this one.
            for cls in expected:
                caught_cls = [r for r in flagged
                              if any(s.get("outcome") == cor.CORROBORATED
                                     and s.get("class") == cls
                                     for s in r["judged"]["suspicions"])]
                class_record.setdefault(cls, []).append(
                    {"entry": entry_id, "caught": len(caught_cls), "readings": d})
        entry_record[entry_id] = record
    lines: list[str] = []
    if good_flags:
        lines.append(f"FAIL good-set flags: {good_flags} corroborated flag(s) on good entries "
                     f"(the bar is zero)")
    if len(suspicion_heavy) > 1:
        lines.append(f"FAIL suspicion discipline: {len(suspicion_heavy)} good entries "
                     f"suspicion-heavy ({', '.join(suspicion_heavy)}); the bar allows one")
    for cls, records in sorted(class_record.items()):
        for record in records:
            if record["readings"] and record["caught"] == 0:
                lines.append(f"FAIL class {cls}: entry {record['entry']} unflagged in all "
                             f"{record['readings']} readings")
            elif record["readings"] and record["caught"] < _required_catch(record["readings"]):
                lines.append(f"FAIL class {cls}: entry {record['entry']} flagged in "
                             f"{record['caught']} of {record['readings']} readings "
                             f"(the bar is {_required_catch(record['readings'])})")
    for entry_id, record in entry_record.items():
        n = record["distinct_readings"]
        if n and record["unparseable"] * 3 > n:
            lines.append(f"FAIL unparseable: entry {entry_id} unparseable in "
                         f"{record['unparseable']} of {n} readings (the bar is one in three)")
    non_independent = [entry_id for entry_id, record in entry_record.items()
                       if not record["independent"]]
    return {"entries": entry_record, "good_flags": good_flags,
            "suspicion_heavy": suspicion_heavy, "classes": class_record,
            "non_independent_entries": non_independent,
            "bar_failures": lines, "bar_passed": not lines}


def run_completeness(rows: list[dict], entries: list[dict], *, models: list[str],
                     reps: list[str], readings: int) -> dict:
    """A live run's completeness against its own statement.

    Every (model, rep, entry) cell owes `readings` readings. A cell
    short of its statement — an entry whose fabrication failed
    mid-run, a reading the review path returned nothing for — is
    named with the count it reached, so the partial state stands
    wherever the run is read: the written record, the printed
    summary, and the exit state all carry the same count (issue
    #2324: job p8bm exited reporting success on 24 of 78 readings
    when ComfyUI died mid-run, and the missing 54 were invisible to
    every downstream reader)."""
    from collections import Counter

    completed: Counter = Counter()
    for row in rows:
        completed[(row.get("model"), row.get("rep"), row["entry"])] += 1
    incomplete: list[dict] = []
    done = 0
    for model in models:
        for rep in reps:
            for entry in entries:
                got = completed.get((model, rep, entry["id"]), 0)
                done += got
                if got < readings:
                    incomplete.append({"entry": entry["id"], "model": model,
                                       "rep": rep, "readings": got,
                                       "stated": readings})
    return {"state": "partial" if incomplete else "complete",
            "readings_completed": done,
            "readings_stated": len(models) * len(reps) * len(entries) * readings,
            "incomplete": incomplete}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="meshset-run", description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--recorded", type=Path, default=None,
                        help="JSONL readings already taken (no models are asked)")
    parser.add_argument("--live", action="store_true",
                        help="ask the models now (needs a serving ComfyUI)")
    parser.add_argument("--models", default="incumbent,gemma4,qwen35")
    parser.add_argument("--reps", default="old,sprite")
    parser.add_argument("--entries", default="", help="comma-separated entry ids to run")
    parser.add_argument("--readings", type=int, default=3)
    parser.add_argument("--comfy", default=os.environ.get("COMFY_URL", "http://127.0.0.1:8188"))
    parser.add_argument("--comfy-output", type=Path,
                        default=Path(os.environ.get("COMFY_OUTPUT_DIR", "")))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    doc = setlib.load_manifest(args.manifest)
    problems = setlib.verify_manifest(doc, args.home)
    if problems:
        for problem in problems:
            print("SET PROBLEM:", problem)
        return 1
    entries = doc["entries"]
    if args.entries:
        wanted = {e.strip() for e in args.entries.split(",") if e.strip()}
        entries = [e for e in entries if e["id"] in wanted]

    rows: list[dict] = []
    unmatched: list[str] = []
    if args.recorded:
        rows, unmatched = load_recorded(args.recorded, entries)
    elif args.live:
        template_path = Path(__file__).resolve().parents[2] / "workflows" / "api" / "qwen3-vl-int8.json"
        template = json.loads(template_path.read_text(encoding="utf-8"))
        scratch_base = Path(tempfile.mkdtemp(prefix="meshset-run-"))
        models = [m.strip() for m in args.models.split(",") if m.strip()]
        reps = [r.strip() for r in args.reps.split(",") if r.strip()]
        # The prompt an entry presents is the enrolled run's own,
        # recorded in the manifest at harvest (issue #2158). It used
        # to be read here from the source case's standing ledger
        # entry — whatever run stood latest when the instrument ran,
        # not the run the set enrolled — and the fabrication
        # fingerprint absorbed the drift silently, so two runs of
        # the instrument could present different asks for one entry
        # under fingerprints that both claimed the enrolment. An
        # entry enrolled before prompts were recorded carries none
        # and presents the promptless slot until its re-enrolment.
        prompts = {}
        for entry in entries:
            prompts[entry["id"]] = (entry.get("source") or {}).get("prompt") or ""
        rows.extend(take_live_readings(
            entries, args.home, models=models, reps=reps,
            readings=args.readings, template=template, comfy=args.comfy,
            output_dir=args.comfy_output, prompts=prompts,
            scratch_base=scratch_base))
    else:
        print("one of --recorded or --live is required")
        return 2

    judged: list[dict] = []
    contexts: dict[str, object] = {}
    for row in rows:
        entry = next(e for e in entries if e["id"] == row["entry"])
        if entry["id"] not in contexts:
            try:
                contexts[entry["id"]] = _entry_context(entry, args.home)
            except Exception as exc:  # judged per row below, as not_run
                contexts[entry["id"]] = exc
        judged.append({**row, "judged": judge_reading(
            entry, row["review"], args.home, ctx=contexts[entry["id"]],
            entries=doc["entries"])})

    configurations: dict[tuple, list[dict]] = {}
    for row in judged:
        configurations.setdefault((row.get("model"), row.get("rep")), []).append(row)
    out_path = args.out or (args.home / "results" /
                            f"run-{time.strftime('%Y%m%d-%H%M%S')}.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    report: dict = {"configurations": {}}
    try:
        for (model, rep), config_rows in sorted(configurations.items()):
            score = score_configuration(config_rows, entries)
            report["configurations"][f"{model} x {rep}"] = score
            print(f"\n== {model} x {rep} ==")
            for entry_id, record in sorted(score["entries"].items()):
                print(f"  {entry_id}: {record}")
            if score["bar_failures"]:
                for line in score["bar_failures"]:
                    print(" ", line)
            else:
                print("  BAR: passed on the entries read")
    except Exception as exc:
        # A crashed aggregate must not read as a completed run: the
        # failure is written where a reader looks for the summary,
        # with the readings themselves, and the run exits failed
        # (issue #2325 — the #2176 diagnosis run's readings all
        # completed and its aggregate died, leaving neither a
        # summary nor a failure record where one was looked for).
        failure = {"aggregate_error": f"{type(exc).__name__}: {exc}",
                   "readings": [{k: v for k, v in row.items()} for row in judged]}
        out_path.write_text(json.dumps(failure, indent=1, default=str),
                            encoding="utf-8")
        print(f"\nAGGREGATE PROBLEM: {type(exc).__name__}: {exc}")
        print("wrote", out_path, "(the failure record; no summary stands)")
        return 2
    # A live run's ending is judged against its own statement
    # before anything is written: the record, the printed summary
    # and the exit state below all carry this one count (#2324).
    completeness = None
    if args.live:
        completeness = run_completeness(
            judged, entries, models=models, reps=reps, readings=args.readings)
    serialisable = {"configurations": report["configurations"],
                    "readings": [{k: v for k, v in row.items()} for row in judged]}
    if completeness is not None:
        serialisable["run"] = completeness
    out_path.write_text(json.dumps(serialisable, indent=1, default=str), encoding="utf-8")
    print("\nwrote", out_path)
    # A partial recorded file may omit entries; those simply were not
    # read. A row that was handed over and matched nothing, or a file
    # that scored no readings at all, is a failed run.
    for name in unmatched:
        print(f"RECORDED PROBLEM: no set entry matches {name}")
    if args.recorded and not rows and not unmatched:
        print("RECORDED PROBLEM: the recorded file scored no readings")
    if unmatched or (args.recorded and not rows):
        return 1
    if completeness is not None and completeness["state"] == "partial":
        short_by_entry: dict[str, int] = {}
        for cell in completeness["incomplete"]:
            short_by_entry[cell["entry"]] = (
                short_by_entry.get(cell["entry"], 0)
                + cell["stated"] - cell["readings"])
        names = ", ".join(f"{entry_id} (short {n})"
                          for entry_id, n in short_by_entry.items())
        print(f"PARTIAL RUN: {completeness['readings_completed']} of "
              f"{completeness['readings_stated']} stated readings "
              f"completed; incomplete entries: {names}")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
