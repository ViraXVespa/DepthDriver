"""The action notation: what happens in a panel, written as data
(issue #2585, design/detail-tooling.md).

A panel row's description says what the picture *shows*; nothing in
the scene said what *happens* in it — who moves, how, in what order,
ending where — so a leg that animates the panel invented the motion
(issue #2541). The notation is the structured form that action is
written in: a short text, one step per line, that tools can parse,
render back canonically, check, transform and speak as packet words
— instead of prose a model interprets fresh each time. It is what
#2541's field holds, and what #2546's per-model derivations render
*from*: `notation_words` below is the neutral rendering, the one
function a derivation reads and overrides.

The form, one step per line (blank lines and `#` comments say
nothing):

    prop shawl: a cream wool shawl with a fringed edge
    ikael: reaches across and takes @shawl's edge [with: left hand] [ends: the shawl hanging from her right elbow]
    camera: push-in slow
    hold: 6f

- A **prop** is declared once, under its key (the kit's
  prop-canonical rule: describe each prop once and refer by key, so
  the full look is restated where it is used), and referred to as
  `@key` inside action words and slots.
- An **action step** is one beat: the actor, the action in the
  author's own spelled-out words — the notation structures *around*
  the phrase, it does not shrink it into a verb list, because the
  kit's measured lesson is that spelled-out actions land and vague
  ones fail — and named slots in brackets: `with` (the hand or
  instrument), `ends` (the end state, written, never implied: the
  kit writes the end pose), `at` and `for` (the step's offset and
  duration in the panel's span).
- A **camera step** names the shot's one move in issue #2539's own
  vocabulary, read from style/panels.py's maps — one vocabulary,
  never a second copy — and is spoken by `camera_words` itself.
- A **hold** keeps the picture still for its span (a gag's end pose,
  a held frame).

Times read as `<n>f` (frames, on the 24 fps clock the direction
material is timed on) or `<n>s` (seconds). Frames are whole; seconds
may carry a fraction.

The shape follows the H3 Director Kit's board discipline (King
Stanky, MIT — h3-harvest/dd-2541-action.md and dd-2540-timing.md):
props by key, the end state written, one beat per step, and the
kit's `time_scale` compensation standing here as the transform
`scale_times` — every time mark in a notation scaled by one factor,
which is also the first thing a per-model derivation does to a
rendering.
"""
from __future__ import annotations

import re

from depthdriver.style import panels as panel_comp

# The clock a frame mark reads on: the frame rate the direction
# material (the kit's boards, the film leg's timing) is written at.
FPS = 24

_TIME_RE = re.compile(r"^(\d+(?:\.\d+)?)(f|s)$")
_SLOT_RE = re.compile(r"\[(with|ends|at|for):\s*([^\]]*)\]")
_KEY_RE = re.compile(r"@([A-Za-z0-9_-]+)")
_PROP_RE = re.compile(r"^prop\s+([A-Za-z0-9_-]+)\s*:\s*(.+)$")
_ACTOR_RE = re.compile(r"^([^:\[\]]+?)\s*:\s*(.*)$")

_SLOT_ORDER = ("at", "for", "with", "ends")
_TIME_SLOTS = ("at", "for")


class NotationError(ValueError):
    """A notation ask the form cannot honour, in plain words."""


# ---------------------------------------------------------------- times

def _parse_time(text: str) -> tuple[float, str] | None:
    """A time mark (`6f`, `1.5s`) as (value, unit), or None."""
    m = _TIME_RE.match(text.strip())
    if m is None:
        return None
    return (float(m.group(1)), m.group(2))


def _time_problem(text: str) -> str:
    return (f"{text!r} is not a time — a time is a number of frames or "
            f"seconds, written like 6f or 1.5s")


def _fmt_time(mark: tuple[float, str]) -> str:
    value, unit = mark
    if unit == "f":
        return f"{int(round(value))}f"
    return f"{value:.2f}".rstrip("0").rstrip(".") + "s"


def _time_words(mark: tuple[float, str]) -> str:
    value, unit = mark
    if unit == "f":
        n = int(round(value))
        return f"{n} frame" if n == 1 else f"{n} frames"
    text = _fmt_time(mark)[:-1]
    return f"{text} second" if value == 1 else f"{text} seconds"


# ---------------------------------------------------------------- parsing

def _camera_step(rest: str, line_no: int, problems: list[str]) -> dict | None:
    words = rest.split()
    if not words:
        problems.append(f"line {line_no}: a camera step names a move, "
                        f"like `camera: push-in slow`")
        return None
    move = words[0]
    if move not in panel_comp.PANEL_MOVE_WORDS:
        problems.append(f"line {line_no}: camera move {move!r} is not in the "
                        f"camera vocabulary — its moves are: "
                        f"{', '.join(panel_comp.PANEL_MOVE_WORDS)}")
        return None
    speed = None
    if len(words) > 1:
        speed = words[1]
        if speed not in panel_comp.PANEL_SPEED_WORDS:
            problems.append(f"line {line_no}: camera speed {speed!r} is not in "
                            f"the camera vocabulary — its speeds are: "
                            f"{', '.join(panel_comp.PANEL_SPEED_WORDS)}")
            return None
        if move == "locked":
            problems.append(f"line {line_no}: a locked camera takes no speed — "
                            f"locked already says the camera does not move")
            return None
    if len(words) > 2:
        problems.append(f"line {line_no}: a camera step is a move and at most "
                        f"one speed — one move per shot")
        return None
    return {"kind": "camera", "move": move, "speed": speed}


def _action_step(line: str, line_no: int, problems: list[str]) -> dict | None:
    m = _ACTOR_RE.match(line)
    if m is None:
        problems.append(f"line {line_no}: {line!r} is not a notation step — a "
                        f"step reads `prop <key>: …`, `<who>: <action> "
                        f"[slots]`, `camera: <move> [speed]` or `hold: <time>`")
        return None
    who = m.group(1).strip()
    rest = m.group(2)
    slots: dict[str, str] = {}
    for sm in _SLOT_RE.finditer(rest):
        name, value = sm.group(1), sm.group(2).strip()
        if name in slots:
            problems.append(f"line {line_no}: the slot [{name}: …] stands "
                            f"twice on one step — a step carries one of each")
            return None
        if not value:
            problems.append(f"line {line_no}: the slot [{name}: …] says "
                            f"nothing — fill it in or drop the brackets")
            return None
        slots[name] = value
    words = " ".join(_SLOT_RE.sub(" ", rest).split())
    if "[" in words or "]" in words:
        problems.append(f"line {line_no}: a bracket that is not a slot — the "
                        f"slots are [with: …], [ends: …], [at: …] and "
                        f"[for: …]")
        return None
    if not words:
        problems.append(f"line {line_no}: {who} is given no action — a step "
                        f"says what its actor does")
        return None
    step: dict = {"kind": "action", "who": who, "words": words,
                  "with": None, "ends": None, "at": None, "for": None}
    for name, value in slots.items():
        if name in _TIME_SLOTS:
            mark = _parse_time(value)
            if mark is None:
                problems.append(f"line {line_no}: [{name}: …] — "
                                f"{_time_problem(value)}")
                return None
            if mark[1] == "f" and mark[0] != int(mark[0]):
                problems.append(f"line {line_no}: [{name}: …] — frames are "
                                f"whole, so {value!r} names no frame count")
                return None
            step[name] = mark
        else:
            step[name] = value
    return step


def parse_notation(text: str) -> tuple[list[dict], list[str]]:
    """A notation text as (steps, problems). Steps are plain dicts —
    `prop` {key, look}, `action` {who, words, with, ends, at, for},
    `camera` {move, speed}, `hold` {time} — with times as
    (value, "f"|"s") pairs. A line with a problem contributes no
    step; every problem is a plain-words string naming its line, so
    the caller can report them all at once, the way `dd check` does.
    A `@key` named with no `prop` line declaring it, and a key
    declared twice, are problems over the whole text."""
    if not isinstance(text, str):
        raise NotationError("a notation is text — one step per line")
    steps: list[dict] = []
    problems: list[str] = []
    declared: dict[str, int] = {}
    used: list[tuple[str, int]] = []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("prop "):
            m = _PROP_RE.match(line)
            if m is None:
                problems.append(f"line {line_no}: a prop line reads "
                                f"`prop <key>: <what it looks like>`")
                continue
            key, look = m.group(1), m.group(2).strip()
            if key in declared:
                problems.append(f"line {line_no}: prop {key!r} is declared "
                                f"twice (first on line {declared[key]}) — one "
                                f"prop, one declaration; refer by @key after it")
                continue
            declared[key] = line_no
            steps.append({"kind": "prop", "key": key, "look": look})
            continue
        if line.startswith("camera:"):
            step = _camera_step(line[len("camera:"):].strip(), line_no,
                                problems)
            if step is not None:
                steps.append(step)
            continue
        if line.startswith("hold:"):
            rest = line[len("hold:"):].strip()
            mark = _parse_time(rest)
            if mark is None:
                problems.append(f"line {line_no}: {_time_problem(rest)}")
                continue
            if mark[1] == "f" and mark[0] != int(mark[0]):
                problems.append(f"line {line_no}: frames are whole, so "
                                f"{rest!r} names no frame count")
                continue
            steps.append({"kind": "hold", "time": mark})
            continue
        step = _action_step(line, line_no, problems)
        if step is not None:
            steps.append(step)
            for field in ("words", "with", "ends"):
                for km in _KEY_RE.finditer(str(step.get(field) or "")):
                    used.append((km.group(1), line_no))
    for key, line_no in used:
        if key not in declared:
            problems.append(f"line {line_no}: @{key} is named but no prop "
                            f"line declares it — declare it once, like "
                            f"`prop {key}: <what it looks like>`")
    return steps, problems


def notation_problems(text: str) -> list[str]:
    """The problems in a notation text, in plain words ([] when it
    parses clean). The one check every surface shares: `dd check`
    judges a panel row's action text with it, the way it judges the
    row's camera values against the camera vocabulary."""
    return parse_notation(text)[1]


# ---------------------------------------------------------------- rendering

def render_notation(steps: list[dict]) -> str:
    """The canonical text of parsed steps: one step per line, slots
    in their standing order (at, for, with, ends), times in their
    canonical form. Parsing the render of a parse gives the parse
    back — the round-trip the tests pin."""
    lines: list[str] = []
    for step in steps:
        kind = step.get("kind")
        if kind == "prop":
            lines.append(f"prop {step['key']}: {step['look']}")
        elif kind == "camera":
            line = f"camera: {step['move']}"
            if step.get("speed"):
                line += f" {step['speed']}"
            lines.append(line)
        elif kind == "hold":
            lines.append(f"hold: {_fmt_time(step['time'])}")
        elif kind == "action":
            line = f"{step['who']}: {step['words']}"
            for name in _SLOT_ORDER:
                value = step.get(name)
                if value is None:
                    continue
                shown = _fmt_time(value) if name in _TIME_SLOTS else value
                line += f" [{name}: {shown}]"
            lines.append(line)
        else:
            raise NotationError(f"a step of kind {kind!r} is not a notation "
                                f"step — kinds are prop, action, camera, hold")
    return "\n".join(lines)


_THE_KEY_RE = re.compile(r"\b([Tt]he)\s+@([A-Za-z0-9_-]+)")


def _bare_look(look: str) -> str:
    """A prop's look without its leading article: after "the", the
    sentence's own article stands and the look's drops, so "the
    @token" speaks as "the small brass token", never "the a small
    brass token"."""
    for article in ("a ", "an "):
        if look.startswith(article):
            return look[len(article):]
    return look


def _speak(text: str, props: dict[str, str]) -> str:
    """Text with each @key spoken as its prop's declared look (the
    kit's rule: refer by key so the full look is restated where the
    prop is used). An undeclared key — a text the checker has already
    reported — speaks as its bare name, so the words never invent a
    look the record does not hold."""
    text = _THE_KEY_RE.sub(
        lambda m: f"{m.group(1)} "
                  f"{_bare_look(props[m.group(2)]) if m.group(2) in props else m.group(2)}",
        text)
    return _KEY_RE.sub(lambda m: props.get(m.group(1), m.group(1)), text)


def notation_words(steps: list[dict], *, camera_speaker=None) -> str | None:
    """The notation as packet words: the neutral rendering a video
    leg is handed — and the one rendering issue #2546's per-model
    derivations read and override, the way a style lock's words are
    read by every route. Each action step is one sentence: its actor
    leading its words, each @key spoken as the prop's look, its
    `with` and `for` as clauses, its `ends` as the stated end state,
    its `at` leading the sentence. A camera step is spoken by style/panels.py's own
    `camera_words`, so the shot is said the one way the tree says
    it — unless a `camera_speaker` is given (a derivation's, from
    style/derivations.py): a callable taking the camera step and
    returning its words, or None to fall back to the neutral
    speaker for that step. A hold is spoken as a hold. Prop declarations say nothing
    themselves — their looks ride the steps that use them. None when
    the notation says nothing speakable."""
    props = {s["key"]: s["look"] for s in steps if s.get("kind") == "prop"}
    bits: list[str] = []
    for step in steps:
        kind = step.get("kind")
        if kind == "action":
            body = f"{step['who']} {_speak(str(step['words']), props)}"
            if step.get("with"):
                body += f" with {_speak(str(step['with']), props)}"
            if step.get("for"):
                body += f" over {_time_words(step['for'])}"
            if step.get("ends"):
                body += f"; it ends with {_speak(str(step['ends']), props)}"
            if step.get("at"):
                body = f"At {_time_words(step['at'])}: {body}"
            bits.append(body)
        elif kind == "camera":
            words = camera_speaker(step) if camera_speaker else None
            if words is None:
                words = panel_comp.camera_words(
                    {"camera_move": step["move"],
                     "camera_speed": step.get("speed")})
            if words:
                bits.append(words)
        elif kind == "hold":
            bits.append(f"the picture holds for {_time_words(step['time'])}")
    return ". ".join(bits) + "." if bits else None


# ---------------------------------------------------------------- transforms

def scale_times(steps: list[dict], factor: float) -> list[dict]:
    """The notation with every time mark scaled by `factor` — the
    kit's time_scale compensation as a transform over the form: a
    leg that runs late against written time is handed the notation
    pre-scaled, rather than every mark being re-authored. Frames
    stay whole frames (rounded, never below one when the mark stood
    above zero); seconds keep two decimals. The steps are copied;
    the input stands unchanged."""
    if factor <= 0:
        raise NotationError("a time scale is a positive factor — the kit's "
                            "time_scale for a late-running leg is under 1, "
                            "never zero or negative")

    def scaled(mark: tuple[float, str]) -> tuple[float, str]:
        value, unit = mark
        out = value * factor
        if unit == "f":
            return (float(max(1, int(round(out)))) if value > 0
                    else 0.0, "f")
        return (round(out, 2), "s")

    out_steps: list[dict] = []
    for step in steps:
        step = dict(step)
        if step.get("kind") == "action":
            for name in _TIME_SLOTS:
                if step.get(name) is not None:
                    step[name] = scaled(step[name])
        elif step.get("kind") == "hold":
            step["time"] = scaled(step["time"])
        out_steps.append(step)
    return out_steps
