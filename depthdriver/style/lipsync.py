"""Lip sync: a line's mouth track as derivable data (issue #2545).

Nothing in DepthDriver turned a line into mouth movement: the npc
animation step's talk clip was one generic cycle (in the event, one
rest frame — drivers/animate.py gives every clip but walk the rest
pose), and a story scene's film segments carried no word of what a
speaker's mouth must do, so a video leg invented it. This module is
the path's data leg, and the one derivation both execution routes
read:

- `track_for_line` derives a line's **viseme track** from its text —
  a contiguous run of mouth-shape spans over the line's seconds, in
  the `dd.lipsync/1` record the film compile carries in its plan
  (style/film.py) and the animate driver samples into a talk cycle
  (drivers/animate.py). The track is keyed to the beat that speaks
  the line: its place in the scene's script table and the line's
  dialogue key, the only addresses a beat and a line have
  (design/story-scenes.md — a scene holds no line text; the text
  lives on the speaker's dialog step, resolved by key).
- `mouth_words` composes a track's direction for a video packet:
  the speaker named, the line's shapes in order, mouth ownership
  where other faces stand, and the closed-mouth close. A model's
  derivation (issue #2546, style/derivations.py) may stand its own
  single direction sentence in for this composition in the packet;
  the track itself is unchanged either way.

The derivation is a compact letter-to-sound read targeting the
viseme set directly — not a phonetic transcription. The house
carries no grapheme-to-phoneme asset (no dictionary, no espeak, no
phonemizer stands in the repo or its declared deps), and a viseme
track needs mouth shapes, a far coarser thing than phonemes: the
rules below are sized to that, deterministic, and honest about
their limit on their face — English letter-to-sound, approximate
by design. Where a measured duration for the line stands (a
rendered dialog track's span, a transcript segment, a caller's own
timing), it enters through the same fit the film compile uses for
a segment's seconds: the spans rescale, the shapes do not change.
Audio never contributes shapes — the house holds no forced
aligner, and inventing one is not this build.

The doctrine is the H3 Director Kit's (King Stanky, MIT —
h3-harvest/dd-2545-lipsync.md), pillaged as doctrine, not pipeline:

- **Closures are phoneme data.** The kit judges mouth closures
  against the phoneme — a bilabial closure on /m/ /b/ /p/ is the
  line being said correctly. So `shut` is a first-class span in
  every track, never smoothed into its neighbours.
- **Mouth ownership.** Only the speaker's mouth moves; a listener's
  stays closed. `mouth_words` says so whenever a panel holds faces
  beyond the speaker's.
- **The no-chatter close.** Before and after a line, the mouth
  stays closed — the kit's rule that cut unscripted phrases 6→1.
  It closes every speaking segment's mouth direction.
- **Hum lines.** A line of hum alone (m/n sounds) derives a shut
  track: a closed-mouth hum gets no open shapes.

The viseme vocabulary is one list read three ways, the
PANEL_CAMERA_FIELDS pattern: VISEMES carries each shape's openness
(the sprite route's jaw channel reads it) and its packet words
(the video route speaks them), and per-model derivations of the
direction vocabulary (issue #2546) render from the same list when
their build comes.
"""
from __future__ import annotations

import re

SCHEMA = "dd.lipsync/1"

# The mouth shapes a track is made of. `open` is how far the jaw
# drops, 0 (shut) to 1 (fully open) — the animate driver's jaw
# channel samples it; `words` is how the shape is said in a video
# packet. `rest` is silence's shape: it stands in a track only
# where punctuation pauses the line, and the packet never speaks it
# (the no-chatter close covers the mouth outside the line).
VISEMES = {
    "rest": {"open": 0.0, "words": "closed and still"},
    "shut": {"open": 0.0, "words": "lips pressed shut"},
    "parted": {"open": 0.35, "words": "mouth parted"},
    "wide": {"open": 0.45, "words": "mouth spread wide"},
    "open": {"open": 1.0, "words": "jaw dropped open"},
    "round": {"open": 0.55, "words": "lips rounded"},
    "teeth": {"open": 0.25, "words": "upper teeth resting on the lower lip"},
    "tongue": {"open": 0.3, "words": "tongue tip up behind the teeth"},
}

# How long one sound unit lasts, in seconds, at the house's
# standing speaking pace — named constants with a provisional
# standing, not a ruling (the dialog loudness target's precedent in
# dialog.py): they price an estimate from text alone, and any
# measured duration replaces their sum whole through the fit.
_VOWEL_SHORT = 0.09
_VOWEL_LONG = 0.13
_CONSONANT = 0.055
_SHUT = 0.05
_SPACE = 0.03
_PAUSES = {",": 0.16, ";": 0.16, ":": 0.16, ".": 0.28, "?": 0.28,
           "!": 0.28, "…": 0.4, "—": 0.12, "–": 0.12}

# Whole words whose letters lie about their sounds, kept to the
# common dialogue cases; the rules read everything else.
_WORD_EXCEPTIONS = {
    "said": [("parted", _VOWEL_SHORT), ("parted", _CONSONANT)],
    "says": [("parted", _VOWEL_SHORT), ("parted", _CONSONANT)],
    "again": [("parted", _CONSONANT), ("wide", _VOWEL_SHORT), ("parted", _CONSONANT)],
    "busy": [("shut", _SHUT), ("wide", _VOWEL_SHORT), ("parted", _CONSONANT)],
    "does": [("parted", _CONSONANT), ("open", _VOWEL_SHORT), ("parted", _CONSONANT)],
    "gone": [("parted", _CONSONANT), ("open", _VOWEL_SHORT), ("parted", _CONSONANT)],
    "one": [("round", _CONSONANT), ("open", _VOWEL_SHORT), ("parted", _CONSONANT)],
    "once": [("round", _CONSONANT), ("open", _VOWEL_SHORT), ("parted", _CONSONANT),
             ("parted", _CONSONANT)],
    "two": [("parted", _CONSONANT), ("round", _VOWEL_LONG)],
    "who": [("round", _VOWEL_LONG)],
    "he": [("parted", _CONSONANT), ("wide", _VOWEL_LONG)],
    "she": [("round", _CONSONANT), ("wide", _VOWEL_LONG)],
    "we": [("round", _CONSONANT), ("wide", _VOWEL_LONG)],
    "me": [("shut", _SHUT), ("wide", _VOWEL_LONG)],
    "be": [("shut", _SHUT), ("wide", _VOWEL_LONG)],
    "the": [("tongue", _CONSONANT), ("parted", _VOWEL_SHORT)],
    "of": [("parted", _VOWEL_SHORT), ("teeth", _CONSONANT)],
    "to": [("parted", _CONSONANT), ("round", _VOWEL_LONG)],
    "do": [("parted", _CONSONANT), ("round", _VOWEL_LONG)],
    "you": [("wide", _CONSONANT), ("round", _VOWEL_LONG)],
    "are": [("open", _VOWEL_LONG), ("parted", _CONSONANT)],
    "were": [("round", _CONSONANT), ("parted", _VOWEL_SHORT), ("parted", _CONSONANT)],
    "been": [("shut", _SHUT), ("wide", _VOWEL_SHORT), ("parted", _CONSONANT)],
    "women": [("round", _CONSONANT), ("wide", _VOWEL_SHORT), ("shut", _SHUT),
              ("parted", _CONSONANT), ("parted", _CONSONANT)],
    "friend": [("teeth", _CONSONANT), ("parted", _CONSONANT), ("wide", _VOWEL_SHORT),
               ("parted", _CONSONANT), ("parted", _CONSONANT)],
    "laugh": [("tongue", _CONSONANT), ("open", _VOWEL_LONG), ("teeth", _CONSONANT)],
    "enough": [("parted", _VOWEL_SHORT), ("parted", _CONSONANT), ("open", _VOWEL_SHORT),
               ("teeth", _CONSONANT)],
    "though": [("tongue", _CONSONANT), ("round", _VOWEL_LONG)],
    "through": [("tongue", _CONSONANT), ("parted", _CONSONANT), ("round", _VOWEL_LONG)],
    "eye": [("open", _VOWEL_LONG)],
    "eyes": [("open", _VOWEL_LONG), ("parted", _CONSONANT)],
}

_DIGIT_WORDS = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four",
                "5": "five", "6": "six", "7": "seven", "8": "eight", "9": "nine"}

_HUM = re.compile(r"^h?[mn]+$")
_TOKEN = re.compile(r"[A-Za-z0-9']+|[^\sA-Za-z0-9']")


def _units_for_word(word: str) -> list[tuple[str, float]]:
    """One word's (viseme, seconds) units, by the letter-to-sound
    read. Digraphs and vowel teams are matched before single
    letters; a word-final silent e lengthens the vowel before it
    and is itself unsounded; `gh` is silent except where the
    exception table carries the word."""
    if word in _WORD_EXCEPTIONS:
        return list(_WORD_EXCEPTIONS[word])
    if _HUM.match(word):
        return [("shut", _VOWEL_LONG + 0.04 * len(word))]
    units: list[tuple[str, float]] = []
    letters = word
    silent_e = len(letters) > 2 and letters.endswith("e") \
        and any(c in "aeiou" for c in letters[:-1]) \
        and letters[-2] not in "aeiou"
    body = letters[:-1] if silent_e else letters
    i = 0
    while i < len(body):
        pair = body[i:i + 2]
        tri = body[i:i + 3]
        ch = body[i]
        if tri == "tch" or tri == "dge":
            units.append(("parted", _CONSONANT))
            i += 3
            continue
        if tri == "igh":
            units.append(("open", _VOWEL_LONG))
            i += 3
            continue
        if pair == "ch":
            units.append(("parted", _CONSONANT))
            i += 2
            continue
        if pair == "sh":
            units.append(("round", _CONSONANT))
            i += 2
            continue
        if pair == "th":
            units.append(("tongue", _CONSONANT))
            i += 2
            continue
        if pair == "ph":
            units.append(("teeth", _CONSONANT))
            i += 2
            continue
        if pair == "gh":
            i += 2
            continue
        if pair == "ck" or pair == "ng" or pair == "nk":
            units.append(("parted", _CONSONANT))
            i += 2
            continue
        if pair == "qu":
            units.extend([("round", _CONSONANT), ("parted", _CONSONANT)])
            i += 2
            continue
        if pair == "wh":
            units.append(("round", _CONSONANT))
            i += 2
            continue
        if pair == "ah":
            units.append(("open", _VOWEL_LONG))
            i += 2
            continue
        if pair in ("ee", "ea"):
            units.append(("wide", _VOWEL_LONG))
            i += 2
            continue
        if pair in ("ai", "ay"):
            units.append(("open", _VOWEL_LONG))
            i += 2
            continue
        if pair in ("au", "aw"):
            units.append(("open", _VOWEL_LONG))
            i += 2
            continue
        if pair in ("oi", "oy"):
            units.extend([("round", _VOWEL_LONG * 0.55), ("wide", _VOWEL_LONG * 0.45)])
            i += 2
            continue
        if pair == "ou":
            units.extend([("open", _VOWEL_LONG * 0.55), ("round", _VOWEL_LONG * 0.45)])
            i += 2
            continue
        if pair == "ow":
            units.append(("round", _VOWEL_LONG))
            i += 2
            continue
        if pair == "oo":
            units.append(("round", _VOWEL_LONG))
            i += 2
            continue
        if pair in ("ie", "ei", "ey"):
            units.append(("wide", _VOWEL_LONG) if pair == "ie" else ("open", _VOWEL_LONG))
            i += 2
            continue
        if pair in ("ue", "ew"):
            units.append(("round", _VOWEL_LONG))
            i += 2
            continue
        if pair in ("ar",):
            units.append(("open", _VOWEL_LONG))
            i += 2
            continue
        if pair in ("er", "ir", "ur"):
            units.append(("parted", _VOWEL_SHORT))
            i += 2
            continue
        if pair == "or":
            units.append(("round", _VOWEL_SHORT))
            i += 2
            continue
        # Single letters. A vowel the silent e lengthens (the vowel
        # standing before the final consonant the e followed) takes
        # its long shape and length.
        long_form = silent_e and ch in "aeiou" and i == len(body) - 2
        if ch == "a":
            units.append(("open", _VOWEL_LONG) if long_form else ("parted", _VOWEL_SHORT))
        elif ch == "e":
            units.append(("parted", _VOWEL_SHORT))
        elif ch == "i":
            units.append(("open", _VOWEL_LONG) if long_form else ("parted", _VOWEL_SHORT))
        elif ch == "o":
            units.append(("round", _VOWEL_LONG) if long_form else ("open", _VOWEL_SHORT))
        elif ch == "u":
            units.append(("round", _VOWEL_LONG) if long_form else ("parted", _VOWEL_SHORT))
        elif ch in "mbp":
            units.append(("shut", _SHUT))
        elif ch in "fv":
            units.append(("teeth", _CONSONANT))
        elif ch == "w":
            units.append(("round", _CONSONANT))
        elif ch == "l":
            units.append(("tongue", _CONSONANT))
        elif ch in "sz":
            units.append(("parted", _CONSONANT))
        elif ch == "y" and i == 0:
            units.append(("wide", _CONSONANT))
        elif ch == "'":
            pass
        else:
            units.append(("parted", _CONSONANT))
        i += 1
    return units


def line_units(text: str) -> list[tuple[str, float]]:
    """A whole line's (viseme, seconds) units: its words' units in
    order, a word space's time folded into each word's last unit,
    and punctuation standing as `rest` spans at its own lengths.
    Digits are read as their number words."""
    units: list[tuple[str, float]] = []
    for token in _TOKEN.findall(str(text or "")):
        if token[0].isalnum() or token[0] == "'":
            word = token.lower().strip("'")
            if not word:
                continue
            spelled = " ".join(_DIGIT_WORDS[c] for c in word) if word.isdigit() else word
            for piece in spelled.split():
                got = _units_for_word(piece)
                if got:
                    viseme, span = got[-1]
                    got[-1] = (viseme, span + _SPACE)
                    units.extend(got)
        elif token in _PAUSES:
            units.append(("rest", _PAUSES[token]))
    if units:
        viseme, span = units[-1]
        units[-1] = (viseme, max(0.01, span - _SPACE))
    return units


def _spans(units: list[tuple[str, float]]) -> list[dict]:
    """Units as contiguous spans: neighbours of one shape merge,
    times rounded to the millisecond the records carry."""
    spans: list[dict] = []
    at = 0.0
    for viseme, span in units:
        end = at + span
        if spans and spans[-1]["viseme"] == viseme:
            spans[-1]["end"] = round(end, 3)
        else:
            spans.append({"viseme": viseme, "start": round(at, 3), "end": round(end, 3)})
        at = end
    return spans


def track_for_line(text: str, *, key: str | None = None, speaker: str | None = None,
                   beat: int | None = None, seconds: float | None = None,
                   fit: str | None = None) -> dict:
    """One line's viseme track, the `dd.lipsync/1` record: the line
    keyed to its beat, its text, its fitted seconds, the text-only
    estimate beside them, the fit's source, and its spans. With no
    standing duration the track carries the estimate (fit
    "estimate"); with one, the spans rescale to it and the fit names
    its source ("given" unless the caller names it — the film
    compile's is "segment"). An empty line derives an empty track:
    no spans, no seconds — a caller names that, it is not hidden."""
    units = line_units(text)
    estimated = round(sum(span for _v, span in units), 3)
    record = {"schema": SCHEMA, "key": key, "speaker": speaker, "beat": beat,
              "text": str(text or ""), "seconds": estimated,
              "estimated_seconds": estimated, "fit": "estimate",
              "spans": _spans(units)}
    if seconds is not None:
        return fit_track(record, seconds, fit or "given")
    return record


def fit_track(track: dict, seconds: float, fit: str = "given") -> dict:
    """The track rescaled to a standing duration: every span's
    edges scale by one factor, so the shapes and their order stand
    exactly as derived and only their lengths move. A track with no
    spans, or a non-positive duration, refuses in plain words — a
    fit that cannot be honoured is named, never approximated in
    silence."""
    spans = track.get("spans") or []
    total = float(track.get("seconds") or 0.0)
    if not spans or total <= 0:
        raise ValueError("this line's track is empty, so there is nothing to fit "
                         "to a duration — the line has no speakable text")
    if seconds is None or float(seconds) <= 0:
        raise ValueError(f"a track can only be fitted to a positive duration, "
                         f"not {seconds!r}")
    factor = float(seconds) / total
    out = dict(track)
    out["spans"] = [{"viseme": s["viseme"],
                     "start": round(float(s["start"]) * factor, 3),
                     "end": round(float(s["end"]) * factor, 3)} for s in spans]
    out["spans"][-1]["end"] = round(float(seconds), 3)
    out["seconds"] = round(float(seconds), 3)
    out["fit"] = fit
    return out


def openness_at(track: dict, at: float) -> float:
    """The jaw's openness at one moment of a track: the standing
    span's viseme openness, and 0 outside the line — the mouth is
    shut before the line starts and after it ends (the no-chatter
    rule, as data)."""
    for span in track.get("spans") or []:
        if float(span["start"]) <= at < float(span["end"]):
            return float(VISEMES[span["viseme"]]["open"])
    return 0.0


def _shape_phrase(track: dict) -> str | None:
    """A track's shapes as packet words: its viseme changes in
    order, silence unspoken, capped at five so a long line's
    direction stays a sentence a model can hold — the first shapes
    and the last, the line's opening and its close."""
    shapes: list[str] = []
    for span in track.get("spans") or []:
        viseme = span["viseme"]
        if viseme == "rest":
            continue
        words = VISEMES[viseme]["words"]
        if not shapes or shapes[-1] != words:
            shapes.append(words)
    if not shapes:
        return None
    if len(shapes) > 5:
        shapes = shapes[:4] + [shapes[-1]]
        shapes = [s for i, s in enumerate(shapes) if i == 0 or s != shapes[i - 1]]
    if len(shapes) == 1:
        return shapes[0]
    return ", ".join(shapes[:-1]) + f" and {shapes[-1]}"


def mouth_words(lines: list[dict], *, others: bool = False) -> str | None:
    """The mouth direction for one panel's spoken lines, as packet
    words. `lines` is a list of {speaker (the display name),
    speaker_id, track} in the order the beats speak them. Each line
    gets its sentence — the speaker named, the shapes in order, the
    mouth stilling at the line's end; a hum line is named as one.
    Where faces beyond the speakers stand in the panel (`others`),
    mouth ownership is stated (the kit's listener rule); the
    no-chatter close ends the direction. None when no line on the
    panel derives any shape — a panel of silence says nothing."""
    bits: list[str] = []
    for line in lines:
        track = line.get("track") or {}
        name = str(line.get("speaker") or line.get("speaker_id") or "The speaker")
        spans = track.get("spans") or []
        if spans and all(s["viseme"] in ("rest", "shut") for s in spans):
            bits.append(f"{name} hums the line with lips closed throughout.")
            continue
        phrase = _shape_phrase(track)
        if phrase is None:
            continue
        bits.append(f"{name} speaks the line, the mouth moving through its "
                    f"shapes — {phrase} — and stills when the line ends.")
    if not bits:
        return None
    if others:
        bits.append("Only the speakers' mouths move; every other mouth in "
                    "the panel stays closed.")
    bits.append("Before and after the lines, mouths stay closed.")
    return " ".join(bits)


__all__ = ["SCHEMA", "VISEMES", "fit_track", "line_units", "mouth_words",
           "openness_at", "track_for_line"]
