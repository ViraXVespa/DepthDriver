"""Video clip tools (ffmpeg): trim, join, caption, before/after, framing, and export sized for posting.
A join also publishes its interval manifest beside the output, and `verify` checks a joined clip against it.

ffmpeg is an optional external program, not a Python package. Nothing else in DepthDriver needs it; a clip tool that
runs without it raises ``NeedsFFmpeg`` (``dd clip`` prints the message and exits 3). Point DepthDriver at a copy that
is not on PATH with ``DD_FFMPEG`` (the ffmpeg program; ffprobe is looked for next to it, or set ``DD_FFPROBE``).

    from depthdriver.clip import edit
    edit.trim("in.mp4", 1.5, 6, "out.mp4")

Modules
    edit   the tools: info, trim, join, caption, sbs, wipe, pip, crop, zoom, fit, frames, export
    cli    ``dd clip <tool>``

Clips are written as H.264 MP4. A source's soundtrack is carried through every op that produces a file —
stream-copied where the container takes the codec as-is, re-encoded or mixed where it must be — and a join's
manifest records the audio disposition of every part; an export for the web checks the result against the
limits of the named target and says what is over.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

INSTALL_FFMPEG = ("install ffmpeg (https://ffmpeg.org/download.html; for example `winget install ffmpeg`, "
                  "`brew install ffmpeg` or `apt install ffmpeg`), or set DD_FFMPEG to the ffmpeg program")


class NeedsFFmpeg(RuntimeError):
    """A clip tool ran without ffmpeg."""


class ClipError(RuntimeError):
    """ffmpeg or ffprobe ran and failed (the last line of its message is included)."""


def _find(name: str, env: str, sibling_of: str | None = None) -> str | None:
    given = os.environ.get(env)
    if given:
        return given if Path(given).is_file() or shutil.which(given) else None
    if sibling_of:
        guess = Path(sibling_of).with_name(name + Path(sibling_of).suffix)
        if guess.is_file():
            return str(guess)
    return shutil.which(name)


def ffmpeg_path() -> str:
    path = _find("ffmpeg", "DD_FFMPEG")
    if not path:
        raise NeedsFFmpeg(f"clip tools need ffmpeg, which is an optional external program. To use them, {INSTALL_FFMPEG}.")
    return path


def ffprobe_path() -> str:
    path = _find("ffprobe", "DD_FFPROBE", os.environ.get("DD_FFMPEG"))
    if not path:
        raise NeedsFFmpeg(f"clip tools need ffprobe (it ships with ffmpeg). To use them, {INSTALL_FFMPEG}.")
    return path


def have_ffmpeg() -> bool:
    try:
        ffmpeg_path()
        ffprobe_path()
        return True
    except NeedsFFmpeg:
        return False


def run(args: list[str]) -> None:
    """ffmpeg with quiet logging; overwrites the output."""
    p = subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True)
    if p.returncode != 0:
        last = (p.stderr.strip().splitlines() or ["no message"])[-1]
        raise ClipError(f"ffmpeg failed: {last}")


def probe(path) -> dict:
    p = subprocess.run([ffprobe_path(), "-v", "error", "-show_entries",
                        "stream=index,codec_type,codec_name,width,height,r_frame_rate,duration:format=duration,size", "-of", "json", str(path)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise ClipError(f"cannot read {path} as a video: {(p.stderr.strip().splitlines() or ['?'])[-1]}")
    return json.loads(p.stdout)
