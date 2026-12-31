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
push a sound's true peak past TRUE_PEAK_CAP_DBTP.

A linear gain prices the whole track by its tallest instant, and a
hot render's energy stands in transient peaks over a quieter body —
the model's bed for Attempt 7's film measured −8.16 LUFS integrated
with its true peak at +5.23 dBTP, over full scale in the file itself
(issue #3212). For that shape the gain the target asks for is a few
decibels more than the cap allows, and no linear stage can close a
crest gap. So where the cap binds, the pass runs a dynamics stage
first (the DYNAMICS settings, declared below): a compressor working
on the crest — its threshold standing the declared engage depth
under the sound's own measured peak, so it works at any track level —
and, where the cap still binds after it, a limiter at the ceiling
the gain leaves. Compression lowers the peaks against the body and
lifts the body the peaks were hiding; the gain is then recomputed
against the staged sound.

The limiter's ceiling is a true-peak quantity — the cap and the gain
both stand in the measures' true-peak domain — so the limiter works
in that domain too: it limits the sound oversampled fourfold, where
the samples stand where the true-peak read reads, and its ceiling
stands clamped to the band ffmpeg's alimiter states for its limit,
[0.0625, 1]. A sample-domain limiter cannot hold a true-peak ceiling
on integer material (issue #3218): the model's renders are integer
PCM whose samples stand at full scale while their true peak reads
decibels over it, and where the recomputed gain levels a hot render
*down*, the ceiling arithmetic (cap − gain) stands above full scale
— outside the filter's range, and the stage errored on the attempt's
real render. Where the cap still binds after the limiter's first
application, it applies once more at the ceiling stepped down by the
measured excess. A sound that still cannot reach its target
inside the cap after the stage is leveled as far as the cap allows,
and the shortfall stands as a named defect on its record — never a
silent pass-through. The stage is bounded and honest: it cannot
manufacture body from silence, and a sound with no body to lift
still names its defect.

ffmpeg is the same optional external program the measures and the clip
tools use, reached the same way (`depthdriver.clip.ffmpeg_path`); no
new binary dependency.
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

from depthdriver import audio_measures
from depthdriver.clip import ffmpeg_path

# The ceiling a finished sound's true peak may not cross: one decibel
# of headroom under the physical maximum, so a finished sound does not
# distort on playback. DepthDriver's stated cap, named here once.
TRUE_PEAK_CAP_DBTP = -1.0

# The dynamics stage's settings (issue #3212), declared as data and
# named here once, beside the cap: the compressor engages the top
# ENGAGE_DB decibels of the sound's own range (its threshold stands
# that far under the measured true peak) at RATIO to one, with the
# attack and release the stage works at, peak detection, and no
# makeup — the pass's own gain stays the one leveling gain in the
# account. The limiter's attack and release guard the ceiling when
# the cap still binds after compression. A finished sound's record
# carries these settings in its dynamics entry when the stage ran.
DYNAMICS = {"engage_db": 9.0,
            "ratio": 3.0,
            "attack_ms": 2.0,
            "release_ms": 200.0,
            "knee": 2.82843,
            "limiter_attack_ms": 5.0,
            "limiter_release_ms": 100.0}


def _rewrite(path: Path, chain: str, what: str) -> None:
    """Rewrite `path` through one ffmpeg filter chain, in place: the
    processed file replaces the made one at the same path, in the same
    format — the delivery is the processed sound, not the raw one."""
    tmp = path.with_name(f"{path.stem}.finishing{path.suffix}")
    p = subprocess.run([ffmpeg_path(), "-hide_banner", "-nostats", "-y",
                        "-i", str(path), "-vn", "-af", chain,
                        str(tmp)], capture_output=True, text=True)
    if p.returncode != 0:
        tmp.unlink(missing_ok=True)
        last = (p.stderr.strip().splitlines() or ["no message"])[-1]
        raise ValueError(f"ffmpeg could not apply {what}: {last}")
    tmp.replace(path)


def _apply_gain(path: Path, gain_db: float) -> None:
    """Rewrite `path` with `gain_db` of gain applied, through ffmpeg."""
    _rewrite(path, f"volume={gain_db:.2f}dB", "the finishing gain")


def _apply_dynamics(path: Path, peak_dbtp: float) -> float:
    """The dynamics stage's compressor pass over `path`, in place
    (issue #3212): the declared settings, the threshold standing the
    engage depth under the sound's measured true peak. Returns the
    threshold applied, in dB, for the stage's account entry."""
    threshold_db = round(peak_dbtp - DYNAMICS["engage_db"], 2)
    threshold = 10 ** (threshold_db / 20)
    chain = (f"acompressor=threshold={threshold:.5f}"
             f":ratio={DYNAMICS['ratio']:g}"
             f":attack={DYNAMICS['attack_ms']:g}"
             f":release={DYNAMICS['release_ms']:g}"
             f":knee={DYNAMICS['knee']:g}"
             f":detection=peak:makeup=1")
    _rewrite(path, chain, "the dynamics stage")
    return threshold_db


def _apply_limit(path: Path, ceiling_dbtp: float) -> float:
    """The dynamics stage's limiter pass over `path`, in place: the
    sound is limited in the ceiling's own domain — oversampled
    fourfold, so the samples the limiter sees stand where the
    true-peak read reads — at the ceiling clamped to the band
    ffmpeg's alimiter states for its limit, [0.0625, 1], then
    returned to its own rate. No auto-level rides with it — the
    pass's own gain remains the leveling act (issue #3218).

    Returns the ceiling actually applied, in dB — the ask clamped
    to the filter's band — so the caller's step arithmetic runs on
    the ceiling the limiter held, not the one it was asked for."""
    limit = min(1.0, max(0.0625, 10 ** (ceiling_dbtp / 20)))
    rate = audio_measures.audio_facts(path)["rate"]
    chain = (f"aresample={rate * 4},"
             f"alimiter=limit={limit:.5f}"
             f":attack={DYNAMICS['limiter_attack_ms']:g}"
             f":release={DYNAMICS['limiter_release_ms']:g}"
             f":level=false,"
             f"aresample={rate}")
    _rewrite(path, chain, "the dynamics stage's limiter")
    return round(20 * math.log10(limit), 2)


def finish(path, *, target_lufs: float) -> dict:
    """Measure, level and re-measure one generated sound, in place.

    Returns the finishing record: the delivered (post-finish) loudness
    and true peak, the gain applied, the target and the cap it was
    leveled under, the measures' provenance, `dynamics` — the dynamics
    stage's account (its declared settings and its measured effect)
    when the stage ran, None when the sound leveled linearly — and
    `defect`: None when the sound stands leveled to its target under
    the cap, otherwise the named defect in plain words. A file the
    measures cannot read fails in the measures' own words
    (ValueError), for the caller to name on the sound's record."""
    path = Path(path)
    target = float(target_lufs)
    before = audio_measures.measure_audio(path)
    loud = float(before["integrated_lufs"])
    peak = float(before["true_peak_dbtp"])
    gain = round(target - loud, 2)
    dynamics = None
    defect = None
    if peak + gain > TRUE_PEAK_CAP_DBTP:
        # The cap binds on the linear path: the dynamics stage runs
        # first (issue #3212) — compression on the crest, then the
        # limiter at the ceiling the recomputed gain leaves, where
        # compression alone did not free the gain. The gain is
        # recomputed against the staged sound at each step.
        crest_before = round(peak - loud, 2)
        threshold_db = _apply_dynamics(path, peak)
        staged = audio_measures.measure_audio(path)
        loud = float(staged["integrated_lufs"])
        peak = float(staged["true_peak_dbtp"])
        gain = round(target - loud, 2)
        limited = False
        if peak + gain > TRUE_PEAK_CAP_DBTP:
            ceiling = _apply_limit(path, round(TRUE_PEAK_CAP_DBTP - gain, 2))
            limited = True
            staged = audio_measures.measure_audio(path)
            loud = float(staged["integrated_lufs"])
            peak = float(staged["true_peak_dbtp"])
            gain = round(target - loud, 2)
            if peak + gain > TRUE_PEAK_CAP_DBTP:
                # The limiter's first application left the cap binding
                # by the measured excess — a limited peak does not
                # land on its ceiling to the last fraction of the
                # reconstruction — so it applies once more at the
                # ceiling stepped down by exactly that excess, and
                # the gain is recomputed against the result (issue
                # #3218).
                _apply_limit(path, round(ceiling - (peak + gain
                                                    - TRUE_PEAK_CAP_DBTP), 2))
                staged = audio_measures.measure_audio(path)
                loud = float(staged["integrated_lufs"])
                peak = float(staged["true_peak_dbtp"])
                gain = round(target - loud, 2)
        dynamics = {**DYNAMICS,
                    "threshold_db": threshold_db,
                    "crest_before_db": crest_before,
                    "crest_after_db": round(peak - loud, 2),
                    "limited": limited}
        if peak + gain > TRUE_PEAK_CAP_DBTP:
            would_be = round(peak + gain, 2)
            gain = round(TRUE_PEAK_CAP_DBTP - peak, 2)
            defect = (f"the sound cannot be leveled to {target:g} LUFS inside the "
                      f"{TRUE_PEAK_CAP_DBTP:g} dBTP true-peak cap: leveling it there "
                      f"would take its true peak to {would_be:g} dBTP, so it is leveled "
                      f"as far as the cap allows ({gain:g} dB) instead — and the "
                      f"dynamics stage stood applied (its settings and effect stand "
                      f"in this record's dynamics entry) without freeing it further")
    if gain:
        _apply_gain(path, gain)
        after = audio_measures.measure_audio(path)
    elif dynamics is not None:
        after = staged
    else:
        after = before
    return {"loudness_lufs": after["integrated_lufs"],
            "true_peak_dbtp": after["true_peak_dbtp"],
            "gain_db": gain,
            "target_lufs": target,
            "cap_dbtp": TRUE_PEAK_CAP_DBTP,
            "dynamics": dynamics,
            "defect": defect,
            "provenance": after["provenance"]}
