"""Ground-truth calibration of the voice consistency read
(issue #1586, voice slice 5 — the #1229 keycal pattern, for
voicecheck).

Slice 3 shipped `voicecheck` with verdict bands borrowed from
field practice (`BAND_SAME = 0.60`, `BAND_DRIFT = 0.40`,
explicitly provisional) and a spine proof that could not carry
them: a pairwise cosine matrix over six real clips whose speakers
were never labelled, so the matrix showed separation but could
not say which pairs were the same voice. A band is a claim about
a reader's own variance, and until this module the reader had
never been measured against ground truth.

This module is the calibration layer under the bands:

* **Fixtures** — three synthesised voices (the Windows
  text-to-speech voices Microsoft David, Microsoft Zira and
  Microsoft Mark), each rendered over the same six sentences:
  three enrolment takes at the voice's default rate and four
  held-out takes across speaking rates, one of them repeating an
  enrolment sentence at a shifted rate. Every clip's speaker is
  known by construction — the renderer was told which voice to
  speak — and the manifest below records each clip's provenance:
  voice, renderer, text, rate condition, seconds.
* **The run** — the shipped read itself, not a re-implementation:
  each voice's enrolment spans build a profile through
  `voice_embed.build_profile`, and every held-out take is scored
  by `voice_embed.voicecheck` against its own voice's profile
  (the same-voice reads) and against each other voice's profile
  (the different-voice reads), through the [embedder] boundary
  with the SpeechBrain ECAPA payload. Both routes the read
  publishes are collected: cosine to the profile centroid, and
  cosine to the profile's least-similar enrolment span.
* **The published table** — `PUBLISHED` is the run's record, kept
  as data: the fixture provenance, the profiles' own scatter, the
  full same-voice and different-voice distributions on both
  routes, and the bands derived from them by the stated rule. A
  test re-derives the bands from the published distributions and
  requires them to match the constants the read ships, so the
  bands can never silently drift from their evidence.

**The band rule** (stated once, here): on the centroid route, let
the same-voice floor be the lowest same-voice read and the
different-voice ceiling be the highest different-voice read; the
gap between them is the reader's measured separation.
`BAND_SAME` sits three quarters of the way across the gap from
the ceiling — a take must clear most of the measured separation
to read consistent — and `BAND_DRIFT` one quarter of the way
across: below it a take is nearer the different-voice field than
the gap's middle and reads off-profile; between the two, it
drifts and is reviewed. If the distributions ever overlap (no
gap), the fixtures support no bands and the derivation refuses
rather than shipping folklore.

What the calibration says (the run below, pinned):

* The reader separates the fixture voices completely, on both
  routes: the worst same-voice read (0.870 to the centroid,
  0.832 to the least-similar enrolment span) clears the best
  different-voice read (0.375 / 0.372) by about half a cosine —
  a gap of 0.495 on the route the bands judge.
* The span-min route reads lower and wider than the centroid
  route, as designed: it is the stricter witness, and its
  distributions are published beside the centroid's rather than
  folded into the bands.
* Rate shifts cost a same-voice take real points — the three
  lowest same-voice reads are rate-shifted takes (the female
  voice at its fastest rate reads 0.870) — which is what the
  drift band is for: a take that moved with its conditions
  lands in review, not in silence.
* The fitted bands (0.746 / 0.499) are stricter than the
  provisional field values (0.60 / 0.40) on both edges: on this
  material, a take under about 0.50 is not the profile's voice
  at all, and consistency is not honestly claimed under 0.746.

**The limit, stated where it binds:** the fixture material is
synthesised speech — three text-to-speech voices, clean, single
channel, no room, no microphone. Recorded human voices across
real sessions will spread wider than this, so these bands are a
floor for the reader's separation — evidence it separates at
least this well — not a promise about human material.
Recalibration on recorded cast voices is named follow-up work
on the issue; when it runs, it re-runs this same pattern and
re-publishes this table in the open.
"""
from __future__ import annotations

# ---- the fixture set ------------------------------------------------------

#: The six sentences every voice speaks. Take k of a voice speaks
#: TEXTS[k] (the repeat take speaks TEXTS[0] again, at a shifted
#: rate), so a different-voice pair can hold the very same words —
#: the read separates voices, not texts.
TEXTS = [
    "The harbour bell rings twice before the ferry leaves, and the gulls scatter over the grey water toward the far shore.",
    "Every map in the archive was drawn by hand, and each one marks a road that no longer exists on any modern chart.",
    "She kept the letter in a tin box beneath the stairs, together with a brass key and three foreign coins.",
    "When the storm ended, the orchard smelled of wet earth, and the fallen apples shone like small lamps in the grass.",
    "The committee agreed to fund the library roof, provided the town raised half the cost before the winter term began.",
    "A narrow staircase climbs behind the chapel wall to a room where the bell ringer sleeps during the summer festival.",
]

#: The fixture speakers: synthesised voices, labelled by
#: construction — the renderer was instructed to speak in exactly
#: this voice, so a clip's speaker is a fact of its making, not
#: an annotation added later.
SPEAKERS = {
    "david": {"voice": "Microsoft David Desktop",
              "renderer": "Windows SAPI (System.Speech)",
              "gender": "male", "locale": "en-US"},
    "zira": {"voice": "Microsoft Zira Desktop",
             "renderer": "Windows SAPI (System.Speech)",
             "gender": "female", "locale": "en-US"},
    "mark": {"voice": "Microsoft Mark",
             "renderer": "Windows OneCore (Windows.Media.SpeechSynthesis)",
             "gender": "male", "locale": "en-US"},
}

#: The takes each voice renders: three enrolment spans at the
#: default rate, then four held-out takes the profiles never see
#: — across rates, plus a repeat of the first enrolment sentence
#: at a shifted rate (the same words, moved conditions).
TAKES = [
    {"take": "enrol-1", "text": 0, "role": "enrolment",
     "condition": "default rate"},
    {"take": "enrol-2", "text": 1, "role": "enrolment",
     "condition": "default rate"},
    {"take": "enrol-3", "text": 2, "role": "enrolment",
     "condition": "default rate"},
    {"take": "held-down", "text": 3, "role": "held-out",
     "condition": "slower rate (SAPI rate -2; OneCore speaking rate x0.90)"},
    {"take": "held-plain", "text": 4, "role": "held-out",
     "condition": "default rate"},
    {"take": "held-up", "text": 5, "role": "held-out",
     "condition": "faster rate (SAPI rate +2; OneCore speaking rate x1.10)"},
    {"take": "held-repeat", "text": 0, "role": "held-out",
     "condition": "slightly faster rate (SAPI rate +1; OneCore speaking "
                  "rate x1.05); the text repeats enrol-1"},
]

#: Each rendered clip's length in seconds, as rendered (16 kHz
#: mono WAV after normalisation) — the fixture set's shape on the
#: record, so a re-render that changes it is visible.
CLIP_SECONDS = {
    "david": {"enrol-1": 6.99, "enrol-2": 7.42, "enrol-3": 6.49,
              "held-down": 8.95, "held-plain": 7.22, "held-up": 5.32,
              "held-repeat": 6.08},
    "zira": {"enrol-1": 6.87, "enrol-2": 7.33, "enrol-3": 6.51,
             "held-down": 8.84, "held-plain": 6.94, "held-up": 5.21,
             "held-repeat": 5.96},
    "mark": {"enrol-1": 6.36, "enrol-2": 6.96, "enrol-3": 6.08,
             "held-down": 7.45, "held-plain": 6.71, "held-up": 5.64,
             "held-repeat": 6.09},
}


# ---- the band rule ----------------------------------------------------------

#: Where inside the measured separation gap the two bands sit,
#: as fractions of the gap measured from the different-voice
#: ceiling: a take must clear three quarters of the gap to read
#: consistent, and falls off-profile below one quarter.
SAME_FRACTION = 0.75
DRIFT_FRACTION = 0.25


def derive_bands(same: list[float], diff: list[float]) -> dict:
    """The verdict bands fitted to two measured distributions:
    `same` (held-out takes against their own voice's profile) and
    `diff` (held-out takes against other voices' profiles), both
    cosines to the profile centroid. The bands sit inside the
    separation gap by the stated fractions (see the module
    docstring). Overlapping distributions have no gap to fit and
    are refused in plain words — the fixtures then support no
    bands, and none ship."""
    if not same or not diff:
        raise ValueError("the band derivation needs both a same-voice and a "
                         "different-voice distribution — an empty side "
                         "measures nothing")
    floor, ceiling = min(same), max(diff)
    gap = floor - ceiling
    if gap <= 0:
        raise ValueError(
            f"the distributions overlap (same-voice floor {floor:.3f} does "
            f"not clear the different-voice ceiling {ceiling:.3f}) — these "
            "fixtures support no verdict bands, and none are derived")
    return {"same": round(ceiling + SAME_FRACTION * gap, 3),
            "drift": round(ceiling + DRIFT_FRACTION * gap, 3)}


def summarize(rows: list[dict]) -> dict:
    """A measurement run's rows (the read's own results, each
    carrying its take's true speaker, the profile's speaker, and
    both cosines) gathered into the published record's shape: the
    full distributions on both routes, sorted, with their
    summaries. A recalibration run produces its table through
    this, so the record's shape is the code's, not a hand copy."""
    def route(key):
        same = sorted(r[key] for r in rows if r["same"])
        diff = sorted(r[key] for r in rows if not r["same"])

        def stats(values):
            return {"n": len(values), "min": values[0], "max": values[-1],
                    "mean": round(sum(values) / len(values), 4)}

        return {"same": same, "diff": diff,
                "same_summary": stats(same), "diff_summary": stats(diff)}

    return {"centroid": route("cos"), "span-min": route("cos_min")}


# ---- the published calibration ----------------------------------------------

#: The calibration run's record, kept as data (issue #1586,
#: slice 5). The test suite re-derives the bands from these
#: distributions and requires them to match the constants
#: `voice_embed` ships — a band whose evidence changes
#: re-publishes its numbers here, in the open, or the suite
#: fails. The run: laptop queue job named below, the shipped
#: read over the fixture set above, through the [embedder]
#: boundary with the embedder named in the record.
PUBLISHED = {
    "run": {
        "date": "2026-12-12",
        "job": "20261212-201755-s5-measure-voicecheck-over-the-labelled--cj5z",
        "embedder": "ecapa-voxceleb+spkrec-ecapa-voxceleb@speechbrain-1.1.2",
        "material": "synthesised speech (Windows text-to-speech voices), "
                    "labelled by construction",
    },
    "profiles": {
        "david": {"spread": {"n_spans": 3, "mean_pairwise_cos": 0.9163,
                             "min_cos_to_centroid": 0.9693},
                  "built_from": ["david-enrol-1@00:00-00:06.9",
                                 "david-enrol-2@00:00-00:07.4",
                                 "david-enrol-3@00:00-00:06.4"]},
        "zira": {"spread": {"n_spans": 3, "mean_pairwise_cos": 0.8804,
                            "min_cos_to_centroid": 0.9526},
                 "built_from": ["zira-enrol-1@00:00-00:06.8",
                                "zira-enrol-2@00:00-00:07.3",
                                "zira-enrol-3@00:00-00:06.5"]},
        "mark": {"spread": {"n_spans": 3, "mean_pairwise_cos": 0.8669,
                            "min_cos_to_centroid": 0.9466},
                 "built_from": ["mark-enrol-1@00:00-00:06.3",
                                "mark-enrol-2@00:00-00:06.9",
                                "mark-enrol-3@00:00-00:06"]},
    },
    "routes": {
        "centroid": {
            "same": [0.8698, 0.9125, 0.9131, 0.9169, 0.9229, 0.9272,
                     0.9361, 0.9362, 0.9459, 0.9479, 0.9551, 0.9569],
            "diff": [0.1756, 0.1831, 0.1914, 0.1982, 0.2019, 0.2072,
                     0.2149, 0.2159, 0.2266, 0.2308, 0.2321, 0.2332,
                     0.2366, 0.2372, 0.2386, 0.2498, 0.2679, 0.2722,
                     0.2722, 0.3252, 0.3342, 0.3348, 0.3473, 0.3751],
            "same_summary": {"n": 12, "min": 0.8698, "max": 0.9569,
                             "mean": 0.9284},
            "diff_summary": {"n": 24, "min": 0.1756, "max": 0.3751,
                             "mean": 0.2501},
        },
        "span-min": {
            "same": [0.8319, 0.8386, 0.8747, 0.8792, 0.8823, 0.8914,
                     0.9001, 0.9028, 0.9057, 0.9177, 0.9211, 0.9816],
            "diff": [0.169, 0.1801, 0.1945, 0.1947, 0.1958, 0.2059,
                     0.2121, 0.2171, 0.2188, 0.2214, 0.2274, 0.2292,
                     0.2301, 0.2389, 0.2437, 0.2551, 0.2653, 0.2726,
                     0.2766, 0.2887, 0.2978, 0.2993, 0.3423, 0.3719],
            "same_summary": {"n": 12, "min": 0.8319, "max": 0.9816,
                             "mean": 0.8939},
            "diff_summary": {"n": 24, "min": 0.169, "max": 0.3719,
                             "mean": 0.2437},
        },
    },
    "separation": {"same_floor": 0.8698, "diff_ceiling": 0.3751,
                   "gap": 0.4947},
    "bands": {"same": 0.746, "drift": 0.499},
}
