"""Ref-pool drift: pool members and new candidates measured against a
subject's locked references (issue #1017).

An unchecked pool does not just drift, it teaches: a pool member that
contradicts the locked design is fed to runs at full confidence (the
evidence on the issue: a wrong-form file anchoring a pool, a plaid
garment on a pool sheet propagating into production). This is the
comparison that was missing. It is a read, never a write.

**The anchors** are what the store already treats as locked: the
sample source (`refs.sample` — "this is her", the one entry the
system will never propose replacing) and the identity family's
entries. A subject with neither is measured against its own pool's
consensus instead, and the report says so — an outlier from a
consensus is a curation question, not a departure from a lock.

**Four classes are measured**, all with the repo's own instruments:
*palette* — `imaging.palette` colour-word shares against the
anchors' aggregate, the band calibrated from the anchors (twice
their own spread, floored at `PALETTE_FLOOR`), the moved words named
with both shares; *style register* — `imaging.stylegate`, against
the subject's locked profile when it carries one, else a profile
derived from the anchors with its bands widened to the anchors' own
worst readings; *identity* — `imaging.facereg.compare_read` against
the master's read, on facereg's own bands, UNMEASURED for a picture
no face can be read from; *accessories* — `data.driftacc`'s
region-scoped read (colour on chromaticity, material-class shares,
presence) where the subject declares its accessory regions, and
UNMEASURED, named as such, where it declares none.

One row per picture — every current pool member, then each
candidate — and with `out_dir`, a drifting picture also gets a
heatmap against its nearest anchor, cited in its row: the evidence
shown, pinned as a file.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from depthdriver import video_ingest
from depthdriver.imaging import facereg, palette, stylegate

from .driftacc import accessory_context, accessory_regions, region_read
from .driftrow import measure_row
from .refs import _doc, _refs_of, identity_entries, run_pool

PALETTE_FLOOR = 0.10    # the palette band never sits below this share-delta
PALETTE_SPREAD = 2.0    # nor below this multiple of the anchors' own spread


def _load(path: Path) -> Image.Image:
    with Image.open(path) as im:
        return im.convert("RGBA")


def _anchor_entries(store, type_id: str, subject_id: str, pool) -> list[dict]:
    """The locked references, in the store's own order of trust: the
    sample source first, then the identity family's entries."""
    doc = _doc(store, type_id, subject_id)
    by_path = {e["path"]: e for e in pool}
    out, seen = [], set()
    sample = _refs_of(doc).get("sample")
    if sample in by_path:
        out.append(by_path[sample])
        seen.add(sample)
    for entry in identity_entries(store, type_id, subject_id,
                                  extract_frames=video_ingest.extract_frames,
                                  format_time=video_ingest.format_time):
        if entry["path"] not in seen:
            out.append(entry)
            seen.add(entry["path"])
    return out


def _profile(store, type_id: str, subject_id: str, anchor_ims):
    """(profile, source words): the subject's locked style profile
    when the record carries one, else one derived from the anchors,
    its bands widened past the anchors' own worst readings."""
    locked = stylegate.profile_from_subject(_doc(store, type_id, subject_id))
    if locked is not None:
        return locked, "the subject's locked style profile"
    mid = len(anchor_ims) // 2
    grid = [max(8, sorted(i.width for i in anchor_ims)[mid] // 16),
            max(8, sorted(i.height for i in anchor_ims)[mid] // 16)]
    prof = stylegate.profile_from_refs(anchor_ims, grid=grid)
    for band, key in (("max_detail_loss", "detail_loss"),
                      ("max_off_palette", "off_palette")):
        worst = max(stylegate.check_style(im, prof)["measurements"].get(key)
                    or 0.0 for im in anchor_ims)
        prof[band] = max(prof[band], worst)
    return prof, "a profile derived from the locked references"


def ref_drift(store, type_id: str, subject_id: str, candidates=(),
              out_dir=None) -> dict:
    """The drift report over one subject's pool: every current member
    measured against the locked references, then each candidate file
    measured the same way. A read only; nothing is filed or moved."""
    pool = [e for e in run_pool(store, type_id, subject_id,
                                extract_frames=video_ingest.extract_frames,
                                format_time=video_ingest.format_time)
            if e["exists"]]
    anchors = _anchor_entries(store, type_id, subject_id, pool)
    locked = bool(anchors)
    basis = anchors if locked else pool
    report = {"subject": f"{type_id}/{subject_id}", "locked": locked,
              "anchors": [e["path"] for e in basis],
              "anchor_basis": ("the locked references (sample source "
                               "and identity family)" if locked else
                               "the pool's own consensus — no sample "
                               "source or identity entries to lock "
                               "against"),
              "rows": [], "ok": True, "fail": False, "problems": []}
    if not basis:
        report.update(ok=False, fail=True,
                      problems=["the pool holds no picture to measure "
                                "against"])
        report["message"] = report["problems"][0]
        return report
    images = {e["path"]: _load(e["file"]) for e in pool}
    anchor_ims = [images[e["path"]] for e in basis]
    shares = {p: palette.colour_shares(im) for p, im in images.items()}
    agg: dict[str, float] = {}
    for e in basis:
        for word, share in shares[e["path"]].items():
            agg[word] = agg.get(word, 0.0) + share / len(basis)
    spread = max((palette.share_delta(shares[e["path"]], agg)
                  for e in basis), default=0.0)
    prof, prof_source = _profile(store, type_id, subject_id, anchor_ims)
    master_read = master_path = None
    for e in basis:
        read = facereg.face_read(images[e["path"]])
        if read is not None:
            master_read, master_path = read, e["path"]
            break
    ctx = {"agg": agg, "band": max(PALETTE_FLOOR, PALETTE_SPREAD * spread),
           "profile": prof, "profile_source": prof_source,
           "master_read": master_read, "master_path": master_path,
           "anchor_ims": anchor_ims,
           "anchor_paths": [e["path"] for e in basis]}
    regions = accessory_regions(_doc(store, type_id, subject_id))
    ctx["regions"] = regions
    ctx["accessories"] = (accessory_context(
        [region_read(images[e["path"]], regions) for e in basis])
        if regions else None)
    anchor_paths = {e["path"] for e in basis}
    for e in pool:
        report["rows"].append(measure_row(e["path"], images[e["path"]], ctx,
                                    anchor=e["path"] in anchor_paths,
                                    out_dir=out_dir))
    for cand in candidates:
        path = Path(cand)
        if not path.is_file():
            raise ValueError(f"no candidate picture at {cand}")
        report["rows"].append(measure_row(str(cand), _load(path), ctx,
                                    anchor=False, out_dir=out_dir))
    drifted = [r for r in report["rows"] if r["drift"]]
    report["ok"] = not drifted
    report["fail"] = bool(drifted)
    report["bands"] = {"palette_share_delta": ctx["band"],
                       "style_profile": prof_source}
    report["checked"] = [
        "palette: colour-word shares against the anchors' aggregate",
        "style register: stylegate measures against " + prof_source,
        "identity: face reads against the master's, where a face reads",
        ("accessories: declared regions read per picture — colour on "
         "chromaticity, class shares, presence" if regions else
         "accessories: not measured (named, not scored)")]
    if drifted:
        report["message"] = (f"{len(drifted)} of {len(report['rows'])} "
                             f"pictures depart from {report['anchor_basis']}: "
                             + ", ".join(r["name"] for r in drifted))
        report["problems"] = [f"{r['name']}: " + "; ".join(r["departures"])
                              for r in drifted]
    else:
        report["message"] = (f"every one of the {len(report['rows'])} "
                             f"pictures holds against "
                             f"{report['anchor_basis']} on the measured "
                             f"classes")
    return report
