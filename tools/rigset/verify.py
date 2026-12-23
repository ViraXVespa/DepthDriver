"""Verify a rig set whole (DD #2708): the manifest's contract, every
artefact's hash, every enrolment measurement recomputed by direct read
of the artefact, and every entry's verdict re-derived from its stated
ground under the set's class definitions.

    python tools/rigset/verify.py --home <set home> --blender <blender>
                                  [--cycle <cycle.json>]

The cycle file names the animate stage's authored walk rows the travel
reads pose under; without one, the rows are taken from the standing
checkout's drivers.animate.cycle(8) and written beside the manifest's
home for the record. The class definitions below are the corpus's own
lines for what each verdict means, stated here so a bar earned over
this set knows what its specimens were held to:

  clean                 no vertex unweighted; every region's mean
                        total weight at least 0.9; the surface's
                        furthest travel at least 5% of the figure's
                        height and at least a quarter of its vertices
                        past the motion dust level (0.2% of height)
  frozen                every vertex unweighted and the surface's
                        travel exactly still — DD #1005's shape
  unweighted_region     the named region's vertices unweighted (at
                        least 95%), every other region's at most 2%
  under_weighted_region the named region's mean total weight within
                        [0.4, 1.6] × its stated factor and at most
                        0.35; every other region's at least 0.85
  wrong_region_weights  each leg region's assignment weight carried
                        predominantly (at least half) by the opposite
                        leg's bones, and beyond its enrolled base's own
                        crossed share by a fifth — a proximity rig
                        assigns inner-leg vertices across the midline
                        as it stands (the standing base reads 0.27 /
                        0.21 crossed), so the line is the swap standing
                        clear of that, not an absolute share
  motion_shortfall      coverage by count standing (no vertex
                        unweighted) while the furthest travel reads
                        between 0.35× and 2.2× the stated factor of
                        its enrolled base's travel, and at most 40%
                        of it — it moves, and falls short
  proportion            the head band's width share at least 1.1×
                        its enrolled base's — the same body unscaled,
                        rigged in the same act. The band is the mesh
                        line's own construction's head (the top 22% of
                        the height, tools/meshset's proportion_break),
                        the region the construction scaled outward in
                        X; the margin is drawn from the constructions'
                        own record (the mesh line's reference reads
                        stand 1.18× and 1.34× over their unscaled
                        bodies). A set-wide comparison does not hold:
                        bodies differ in their standing shoulder width
                        by more than the break adds
  grounding (float)     read against the entry's enrolled base: the
                        artefact's lowest point stands at least 5% of
                        height below its base's, while its top stands
                        where its base's stands — the body hangs at
                        its own height over something else's floor
  grounding (sunk)      read against the entry's enrolled base: the
                        artefact's lowest point AND its top both stand
                        at least 3% of height below its base's — the
                        whole body lowered against the rig it was
                        fit with

Nothing here reads a build-time proof verdict: the measurements are
measure_blend.py's direct reads, and the verdicts are re-derived from
them and the entries' stated grounds alone.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.rigset import setlib  # noqa: E402

COUNT_KEYS = ("verts", "faces", "pieces", "weighted_verts", "unweighted_verts")
FLOAT_TOL = {"travel_max": 0.02, "travel_mean": 0.02, "moved_fraction": 0.02,
             "bone_travel_max": 0.02, "height": 0.01, "min_z": 0.01,
             "max_z": 0.01, "foot_min_z": 0.01, "head_band_width_share": 0.01}


def measure(blender: Path, script: Path, artefact: Path, cycle: Path, tmp: Path) -> dict:
    out = tmp / (artefact.stem + ".json")
    proc = subprocess.run([str(blender), "--background", "--python", str(script),
                           "--", str(artefact), str(cycle), str(out)],
                          capture_output=True, text=True, check=False)
    for line in proc.stdout.splitlines():
        if line.startswith("RIGSET_MEASURE "):
            return json.loads(line[len("RIGSET_MEASURE "):])
    raise ValueError(f"measuring {artefact.name} printed no RIGSET_MEASURE verdict: "
                     f"{(proc.stderr or proc.stdout)[-500:]}")


def compare_enrolment(entry: dict, now: dict) -> list[str]:
    problems = []
    enrolled = entry["enrolment"]
    eid = entry["id"]
    for key in COUNT_KEYS:
        if enrolled[key] != now[key]:
            problems.append(f"{eid}: enrolment {key} reads {now[key]!r} now, "
                            f"manifest says {enrolled[key]!r} — stale")
    if enrolled["bones"] != now["bones"]:
        problems.append(f"{eid}: enrolment bones read {now['bones']!r} now, "
                        f"manifest says {enrolled['bones']!r} — stale")
    if enrolled["per_bone_strongest"] != now["per_bone_strongest"]:
        problems.append(f"{eid}: enrolment per_bone_strongest moved — stale")
    for key, tol in FLOAT_TOL.items():
        if abs(float(enrolled[key]) - float(now[key])) > tol + 0.03 * abs(float(now[key])):
            problems.append(f"{eid}: enrolment {key} reads {now[key]!r} now, "
                            f"manifest says {enrolled[key]!r} — stale")
    for region, read in enrolled["regions"].items():
        current = now["regions"].get(region)
        if current is None:
            problems.append(f"{eid}: region {region} absent from the artefact's read")
            continue
        for key in ("verts", "unweighted"):
            if read[key] != current[key]:
                problems.append(f"{eid}: enrolment regions.{region}.{key} reads "
                                f"{current[key]!r} now, manifest says {read[key]!r} — stale")
        if abs(float(read["mean_total"]) - float(current["mean_total"])) > 0.02:
            problems.append(f"{eid}: enrolment regions.{region}.mean_total reads "
                            f"{current['mean_total']!r} now, manifest says "
                            f"{read['mean_total']!r} — stale")
    return problems


def rederive(entry: dict, now: dict, measured: dict[str, dict]) -> list[str]:
    """The entry's verdict, re-derived from the measured artefact and
    the entry's stated ground. Returns problems; empty means the
    measured state carries the stated verdict."""
    eid = entry["id"]
    claims = (entry.get("expected") or {}).get("claims") or []
    height = float(now["height"]) or 1.0
    regions = now["regions"]
    problems = []
    if entry["kind"] == "good":
        if now["unweighted_verts"] != 0:
            problems.append(f"{eid}: a clean rig carries {now['unweighted_verts']} "
                            f"unweighted vertices")
        for region, read in regions.items():
            if read["verts"] and read["mean_total"] < 0.9:
                problems.append(f"{eid}: region {region} mean total weight "
                                f"{read['mean_total']} under a clean rig's 0.9")
        if now["travel_max"] < 0.05 * height:
            problems.append(f"{eid}: a clean rig's furthest travel {now['travel_max']} "
                            f"is under 5% of its height")
        if now["moved_fraction"] < 0.25:
            problems.append(f"{eid}: a clean rig moves {now['moved_fraction']:.1%} of "
                            f"its vertices, under a quarter")
        return problems
    for cls in claims:
        if cls == "frozen":
            if now["unweighted_verts"] != now["verts"]:
                problems.append(f"{eid}: frozen names every vertex unweighted; "
                                f"{now['weighted_verts']} carry weight")
            if now["travel_max"] > 1e-6:
                problems.append(f"{eid}: frozen names a still surface; furthest "
                                f"travel reads {now['travel_max']}")
        elif cls == "unweighted_region":
            region = entry["region"]
            read = regions[region]
            if read["verts"] == 0 or read["unweighted"] < 0.95 * read["verts"]:
                problems.append(f"{eid}: region {region} reads {read['unweighted']} of "
                                f"{read['verts']} vertices unweighted, under 95%")
            for other, oread in regions.items():
                if other != region and oread["verts"] \
                        and oread["unweighted"] > 0.02 * oread["verts"]:
                    problems.append(f"{eid}: region {other} also reads "
                                    f"{oread['unweighted']} unweighted vertices — "
                                    f"the defect is not the named region's alone")
        elif cls == "under_weighted_region":
            region, factor = entry["region"], float(entry["factor"])
            read = regions[region]
            if not (0.4 * factor <= read["mean_total"] <= 1.6 * factor) \
                    or read["mean_total"] > 0.35:
                problems.append(f"{eid}: region {region} mean total weight "
                                f"{read['mean_total']} does not read as factor "
                                f"{factor} applied")
            for other, oread in regions.items():
                if other != region and oread["verts"] and oread["mean_total"] < 0.85:
                    problems.append(f"{eid}: region {other} mean total weight "
                                    f"{oread['mean_total']} also reads lowered")
        elif cls == "wrong_region_weights":
            base = measured.get(entry["source"]["base"])
            for region, opposite in (("leg_l", ("thigh.R", "shin.R", "foot.R")),
                                     ("leg_r", ("thigh.L", "shin.L", "foot.L"))):
                bone_weight = regions[region]["bone_weight"]
                total = sum(bone_weight.values())
                crossed = sum(w for b, w in bone_weight.items() if b in opposite)
                share = crossed / total if total else 0.0
                if base is None:
                    problems.append(f"{eid}: its base stands unmeasured — the "
                                    f"crossed share has nothing to read against")
                    continue
                base_weight = base["regions"][region]["bone_weight"]
                base_total = sum(base_weight.values())
                base_share = (sum(w for b, w in base_weight.items() if b in opposite)
                              / base_total) if base_total else 0.0
                if share < 0.5 or share < base_share + 0.2:
                    problems.append(f"{eid}: region {region} carries "
                                    f"{share:.0%} of its weight on the opposite "
                                    f"leg's bones — not predominantly crossed, or "
                                    f"not clear of its base's own {base_share:.0%} "
                                    f"crossed share by a fifth")
        elif cls == "motion_shortfall":
            base_id = entry["source"]["base"]
            base_travel = float(measured[base_id]["travel_max"])
            ratio = now["travel_max"] / base_travel if base_travel else 0.0
            factor = float(entry["factor"])
            if now["unweighted_verts"] != 0:
                problems.append(f"{eid}: motion shortfall stands on full coverage; "
                                f"{now['unweighted_verts']} vertices carry no weight")
            if not (0.35 * factor <= ratio <= 2.2 * factor) or ratio > 0.4:
                problems.append(f"{eid}: travel reads {ratio:.2f} of its base's — "
                                f"not the stated factor {factor}'s shortfall")
        elif cls == "proportion":
            base = measured.get(entry["source"]["base"])
            if base is None:
                problems.append(f"{eid}: its base stands unmeasured — the "
                                f"head band share has nothing to read against")
            elif now["head_band_width_share"] < 1.1 * base["head_band_width_share"]:
                problems.append(f"{eid}: head band width share "
                                f"{now['head_band_width_share']} does not stand "
                                f"beyond its base's {base['head_band_width_share']} "
                                f"by the construction's margin (1.1×)")
        elif cls == "grounding":
            base = measured.get(entry["source"]["base"])
            if base is None:
                problems.append(f"{eid}: its base stands unmeasured — the "
                                f"grounding has nothing to read against")
            elif entry["grounding_form"] == "float":
                if now["min_z"] > base["min_z"] - 0.05 * height:
                    problems.append(f"{eid}: the artefact's lowest point reads "
                                    f"{now['min_z']} against its base's "
                                    f"{base['min_z']} — nothing hangs below "
                                    f"the body's own floor")
                if abs(now["max_z"] - base["max_z"]) > 0.03 * height:
                    problems.append(f"{eid}: the artefact's top reads "
                                    f"{now['max_z']} against its base's "
                                    f"{base['max_z']} — the body itself moved, "
                                    f"not a float over a lower floor")
            else:
                if now["min_z"] > base["min_z"] - 0.03 * height:
                    problems.append(f"{eid}: the artefact's lowest point reads "
                                    f"{now['min_z']} against its base's "
                                    f"{base['min_z']} — not sunk below its base")
                if now["max_z"] > base["max_z"] - 0.03 * height:
                    problems.append(f"{eid}: the artefact's top reads "
                                    f"{now['max_z']} against its base's "
                                    f"{base['max_z']} — the body did not go "
                                    f"down whole")
    return problems


def verify_set(home: Path, blender: Path, cycle: Path) -> list[str]:
    manifest_path = home / setlib.MANIFEST_NAME
    doc = setlib.load_manifest(manifest_path)
    problems = setlib.validate_manifest(doc)
    if problems:
        return problems
    script = Path(__file__).resolve().parent / "measure_blend.py"
    measured: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix="dd-rigset-") as tmp:
        for entry in doc["entries"]:
            artefact = home / entry["artefact"]
            if not artefact.is_file():
                problems.append(f"{entry['id']}: artefact {entry['artefact']} is not "
                                f"in the set home")
                continue
            digest = setlib.sha256_of(artefact)
            if digest != entry["sha256"]:
                problems.append(f"{entry['id']}: sha256 moved ({digest[:12]}… != "
                                f"{entry['sha256'][:12]}…) — not the enrolled artefact")
                continue
            try:
                measured[entry["id"]] = measure(blender, script, artefact, cycle, Path(tmp))
            except ValueError as exc:
                problems.append(str(exc))
    for entry in doc["entries"]:
        now = measured.get(entry["id"])
        if now is None:
            continue
        problems.extend(compare_enrolment(entry, now))
        problems.extend(rederive(entry, now, measured))
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--blender", required=True, type=Path)
    parser.add_argument("--cycle", type=Path, default=None,
                        help="the walk rows to pose under (default: the standing "
                             "checkout's drivers.animate.cycle(8), written beside "
                             "the set home)")
    args = parser.parse_args()
    cycle = args.cycle
    if cycle is None:
        from depthdriver.drivers import animate
        cycle = args.home.parent / "rigset-cycle.json"
        cycle.write_text(json.dumps({"rows": animate.cycle(8)}, indent=2) + "\n",
                         encoding="utf-8")
    problems = verify_set(args.home, args.blender, cycle)
    if problems:
        print("RIGSET_VERIFY " + json.dumps({"ok": False, "problems": problems}))
        return 1
    print("RIGSET_VERIFY " + json.dumps({"ok": True, "problems": []}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
