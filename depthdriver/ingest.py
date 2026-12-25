"""Bringing art made outside DepthDriver in: slice a sprite sheet into frames.

The approach follows GameAssetStudio's sprite_sheet_ingest (MIT, Copyright
(c) 2026 JaySpiffy — https://github.com/JaySpiffy/GameAssetStudio), reimplemented
in DepthDriver's idiom: the grid is declared up front, the slicing is shown
before it is committed, the frames are registered on a subject with their
provenance on the record, and the normal approval flow decides what is kept —
ingested art is reviewed like generated art, never silently trusted. Nothing
here generates or redraws art; the edit and tune actions cover working on it
afterwards.

This module is the pure half: grid slicing and the provenance record. The
studio backend, the practice backend and the `dd ingest` CLI all slice through
here, so every door in agrees on what a grid means.
"""
from __future__ import annotations

from PIL import Image

MAX_CELLS = 64  # a sheet past 64x64 cells is not a sprite sheet; it is a mistake


def _grid_words(cols: int, rows: int) -> str:
    return f"{cols} column{'s' if cols != 1 else ''} x {rows} row{'s' if rows != 1 else ''}"


def check_grid(cols: int, rows: int) -> tuple[int, int]:
    """The declared grid, validated in plain words. Returns (cols, rows)."""
    for name, value in (("columns", cols), ("rows", rows)):
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f"{name} must be a whole number of 1 or more")
        if value > MAX_CELLS:
            raise ValueError(f"{name} is {value} — over {MAX_CELLS} is not a sprite sheet grid; "
                             "check the number, or split the sheet first")
    return cols, rows


def _is_empty(frame: Image.Image) -> bool:
    """A cell is empty when nothing is drawn in it at all: every pixel clear."""
    return frame.getchannel("A").getextrema()[1] == 0


def slice_grid(image: Image.Image, cols: int, rows: int) -> dict:
    """Slice a sheet into its grid of frames, row by row, left to right.

    The sheet must divide into whole pixels — a sheet that does not is refused
    in plain words rather than silently cropped. Trailing cells with nothing
    drawn in them (the part-empty last row most sheets have) are left out and
    counted in `skipped`, never registered as blank frames.

    Returns {frames, cell: (w, h), skipped}. Raises ValueError, in plain words,
    when the grid or the sheet cannot be sliced as declared.
    """
    cols, rows = check_grid(cols, rows)
    sheet = image.convert("RGBA")
    if sheet.width % cols or sheet.height % rows:
        raise ValueError(
            f"the sheet is {sheet.width}x{sheet.height} px, which does not divide into "
            f"{_grid_words(cols, rows)} of whole pixels — check the grid, or trim the sheet first")
    cell = (sheet.width // cols, sheet.height // rows)
    frames = []
    for i in range(cols * rows):
        x, y = (i % cols) * cell[0], (i // cols) * cell[1]
        frames.append(sheet.crop((x, y, x + cell[0], y + cell[1])))
    skipped = 0
    while frames and _is_empty(frames[-1]):
        frames.pop()
        skipped += 1
    if not frames:
        raise ValueError("every cell in the grid is empty — there is nothing to bring in")
    return {"frames": frames, "cell": cell, "skipped": skipped}


def provenance(filename: str, cols: int, rows: int, frame: int | None) -> dict:
    """One ingested picture's provenance, recorded on its still row the way a
    generated picture records its workflow and seed: that the art was brought
    in, the file it came from, the grid it was sliced by, and which frame of
    the sheet it is (None when the file came in whole, unsliced)."""
    return {"file": filename, "grid": [cols, rows], "frame": frame}


def provenance_words(prov: dict) -> str:
    """The provenance in one plain line, for logs and the picture page."""
    cols, rows = prov.get("grid") or [1, 1]
    if cols == 1 and rows == 1:
        return f"brought in from {prov.get('file')}"
    frame = prov.get("frame")
    where = f"frame {frame + 1}" if isinstance(frame, int) else "the whole sheet"
    return f"brought in from {prov.get('file')} ({where} of the {_grid_words(cols, rows)} grid)"


# ---- CLI: dd ingest -----------------------------------------------------------

def _cmd_ingest(args) -> int:
    """`dd ingest SUBJECT FILE [--cols N] [--rows N] [--clip NAME] [--step STEP]`:
    the studio's ingest without the studio — the file is stored through the
    same upload path, sliced by the same code, and registered by the same job
    body, so the record cannot tell the two doors apart. The pictures land
    waiting for an OK, like anything made in the studio."""
    import base64
    from pathlib import Path

    from depthdriver.config.find import GameNotFound, find_game
    from depthdriver.config.load import load_game
    from depthdriver.core.jobs import Job
    from depthdriver.studio.backend import ApiError, Backend

    path = Path(args.file)
    if not path.is_file():
        print(f"no file {path}")
        return 1
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        print(str(exc))
        return 1
    backend = Backend(load_game(root))
    try:
        stored = backend.ingest_source(args.subject, {
            "filename": path.name,
            "data": base64.b64encode(path.read_bytes()).decode("ascii")})
    except ApiError as exc:
        print(exc.message)
        return 1
    job_args = {"source": stored["source"], "cols": args.cols, "rows": args.rows}
    if args.clip:
        job_args["clip"] = args.clip
    job = Job("ingest", args.subject, job_args, gpu=False, simulated=False)
    job.step = args.step
    try:
        result = backend.body_for("ingest", args.subject, job_args)(job)
    except ApiError as exc:
        print(exc.message)
        return 1
    for event in job.events:
        if event["kind"] == "log":
            print(event["msg"])
    print(f"brought in {result['frames']} frame(s) from {result['source']} — "
          "they are waiting for your OK in the studio")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("ingest", help="bring art made elsewhere into a subject: slice a sprite sheet into frames, in review like made art")
    p.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    p.add_argument("subject", help="the subject id to bring the art into")
    p.add_argument("file", help="the sprite sheet (or single picture) file")
    p.add_argument("--cols", type=int, default=1, help="frames across (default 1)")
    p.add_argument("--rows", type=int, default=1, help="frames down (default 1)")
    p.add_argument("--clip", default=None, help="name the frames as this clip instead of separate pictures")
    p.add_argument("--step", default=None, help="the step the pictures belong to (default: unplaced)")
    p.set_defaults(fn=_cmd_ingest)
