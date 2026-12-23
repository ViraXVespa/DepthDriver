"""The finishing pass on generated audio (issue #2703).

DepthDriver owns loudness measurement — integrated loudness and true
peak, read by the ingest side's measures module — and until now
applied it only to audio brought in from outside. What DepthDriver
*generates* shipped at whatever loudness the model happened to give
it: unleveled, its true peak uncapped. This pass points the same
instruments at generated output. One instrument, both directions: the
measures here are that module's own `measure_audio` read, so a
finished sound's numbers are the very numbers the ingest side would
report for the same audio.

The pass is small on purpose. It measures the made sound, works out
the gain that levels it to its target (the cue class's loudness
target, issue #2702), applies that gain with ffmpeg, and measures
again — the record carries the delivered measures, not the intended
ones. The gain is bounded by the true-peak cap: leveling may never
push a sound's true peak past TRUE_PEAK_CAP_DBTP. A sound that cannot
reach its target inside the cap is leveled as far as the cap allows,
and the shortfall stands as a named defect on its record — never a
silent pass-through.

ffmpeg is the same optional external program the measures and the clip
tools use, reached the same way (`depthdriver.clip.ffmpeg_path`); no
new binary dependency.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from depthdriver import audio_measures
from depthdriver.clip import ffmpeg_path

# The ceiling a finished sound's true peak may not cross: one decibel
# of headroom under the physical maximum, so a finished sound does not
# distort on playback. DepthDriver's stated cap, named here once.
TRUE_PEAK_CAP_DBTP = -1.0


def _apply_gain(path: Path, gain_db: float) -> None:
    """Rewrite `path` with `gain_db` of gain applied, through ffmpeg.
    The finished file replaces the made one at the same path, in the
    same format — the delivery is the finished sound, not the raw one."""
    tmp = path.with_name(f"{path.stem}.finishing{path.suffix}")
    p = subprocess.run([ffmpeg_path(), "-hide_banner", "-nostats", "-y",
                        "-i", str(path), "-vn", "-af", f"volume={gain_db:.2f}dB",
                        str(tmp)], capture_output=True, text=True)
    if p.returncode != 0:
        tmp.unlink(missing_ok=True)
        last = (p.stderr.strip().splitlines() or ["no message"])[-1]
        raise ValueError(f"ffmpeg could not apply the finishing gain: {last}")
    tmp.replace(path)


def finish(path, *, target_lufs: float) -> dict:
    """Measure, level and re-measure one generated sound, in place.

    Returns the finishing record: the delivered (post-finish) loudness
    and true peak, the gain applied, the target and the cap it was
    leveled under, the measures' provenance, and `defect` — None when
    the sound stands leveled to its target under the cap, otherwise the
    named defect in plain words. A file the measures cannot read fails
    in the measures' own words (ValueError), for the caller to name on
    the sound's record."""
    path = Path(path)
    before = audio_measures.measure_audio(path)
    loud = float(before["integrated_lufs"])
    peak = float(before["true_peak_dbtp"])
    gain = round(float(target_lufs) - loud, 2)
    defect = None
    if peak + gain > TRUE_PEAK_CAP_DBTP:
        would_be = round(peak + gain, 2)
        gain = round(TRUE_PEAK_CAP_DBTP - peak, 2)
        defect = (f"the sound cannot be leveled to {float(target_lufs):g} LUFS inside the "
                  f"{TRUE_PEAK_CAP_DBTP:g} dBTP true-peak cap: leveling it there would take "
                  f"its true peak to {would_be:g} dBTP, so it is leveled as far as the cap "
                  f"allows ({gain:g} dB) instead")
    if gain:
        _apply_gain(path, gain)
        after = audio_measures.measure_audio(path)
    else:
        after = before
    return {"loudness_lufs": after["integrated_lufs"],
            "true_peak_dbtp": after["true_peak_dbtp"],
            "gain_db": gain,
            "target_lufs": float(target_lufs),
            "cap_dbtp": TRUE_PEAK_CAP_DBTP,
            "defect": defect,
            "provenance": after["provenance"]}
