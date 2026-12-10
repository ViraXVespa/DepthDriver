"""The on-screen text step of video ingest (issue #1012): the words a video
shows, read from its extracted frames and recorded with their timestamps.

Like transcription (`depthdriver.video_transcribe`), reading is a provider
boundary: a reader takes one frame and returns the text visible in it. The
real reader is DepthDriver's own imaging OCR (Tesseract, an optional
external program — `depthdriver.imaging.ocr`); when Tesseract is not
installed the step records that in plain words and reads nothing, rather
than guessing at words. Tests and practice use `fixture_reader`, which
answers from the mapping it was handed and is labelled fixture on the
record.

Only frames the extraction kept are read — the placard frame the diff
trigger caught is exactly the frame whose words matter — and every entry
on the record carries its frame's citation, so a fact taken from on-screen
text cites `video-id@MM:SS` the same way a transcript fact does.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from depthdriver import video_ingest
from depthdriver.imaging import ocr


class FixtureTextReader:
    """The test/practice reader: text by frame file name, from its mapping."""

    name = "fixture"

    def __init__(self, by_file: dict[str, str]):
        self._by_file = by_file

    def __call__(self, frame: Path) -> str:
        return self._by_file.get(Path(frame).name, "")


class TesseractTextReader:
    """The real reader: the imaging OCR over one frame, words in read order."""

    name = "tesseract"

    def __call__(self, frame: Path) -> str:
        with Image.open(frame) as im:
            words = ocr.read_words(im)
        return " ".join(w["text"] for w in words).strip()


def resolve_text_reader(explicit=None):
    """The reader a step should use: an explicitly handed one first, then
    the imaging OCR when Tesseract is installed, else None."""
    if explicit is not None:
        return explicit
    return TesseractTextReader() if ocr.have_tesseract() else None


def read_screen_text(game, video_id: str, *, reader=None) -> dict:
    """Run the on-screen text step for one ingested video and return its record.

    Every kept frame is read; the frames carrying text land on the record
    as entries with their citations. With no reader available the record
    says so in plain words and no frame is claimed read.
    """
    rec = video_ingest.load_video(game, video_id)
    chosen = resolve_text_reader(reader)
    if chosen is None:
        rec["screen_text"] = {"provider": None, "entries": [], "frames_read": 0,
                              "problem": "on-screen text needs Tesseract, which is not "
                                         "installed on this machine — install it (or set "
                                         "DD_TESSERACT) and run the step again"}
        video_ingest._save(game, rec)
        return rec
    folder = video_ingest.video_dir(game, video_id) / "frames"
    entries = []
    for row in rec["frames"]:
        text = chosen(folder / row["file"]).strip()
        if text:
            entries.append({"n": row["n"], "t": row["t"],
                            "citation": video_ingest.citation(video_id, row["t"]),
                            "text": text})
    rec["screen_text"] = {"provider": getattr(chosen, "name", "custom"),
                          "entries": entries, "frames_read": len(rec["frames"]),
                          "problem": None}
    video_ingest._save(game, rec)
    return rec
