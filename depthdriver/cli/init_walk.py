"""The init walkthrough tree (issue #1783): the questions `dd init`
asks when it is walked rather than flagged, held as data.

One tree, three drivers. The tree is an ordered list of questions;
each carries its prompt, its value domain, its default, and the rule
for when it is asked. A question the walk does not ask takes its
pre-answer from the answers already standing (Q0 `work` pre-answers
the groups below it) and is named as pre-answered, never silently
skipped. The drivers — interactive (`--walk`), scripted (`--answers`
with `--set`), and the read-only `--ask` — all resolve through the
one function here, so the three produce identical scaffolds from
identical answers.

What the answers write is the landed uses schema's own vocabulary
(`depthdriver/config/uses.py`): the `[uses]` lines, the `[export]`
targets, the `[storage]` backend, the `[style]` prompt. A value the
schema refuses cannot be produced here — the one reserved value,
`sprite_look = "stacked"`, stands outside the question's domain —
and the acceptance sweep in the tests scaffolds every distinct tree
path and loads each one, which is the scaffold-vs-schema agreement
check issue #2491 owes.

Which GPU a machine has is a machine fact, not a project question:
the v1 list's `gpu.profile` question is not carried. The host file
and `dd setup` own it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from depthdriver.config.uses import ANIMATION_VALUES, CAPABILITIES, MEDIA_VALUES

WORK_VALUES = ("game", "scenes", "art")
BODIES_VALUES = ("2d", "3d", "both")
DELIVERY_VALUES = ("godot", "files", "both")
STORAGE_VALUES = ("sqlite", "files")
# The delivery answer word and the [export] target it names; the
# target vocabulary is depthdriver/export/targets.py's own.
DELIVERY_TARGETS = {"godot": ["godot"], "files": ["plain-files"],
                    "both": ["godot", "plain-files"]}


class WalkError(ValueError):
    """An answer the tree refuses, in plain words, raised before
    anything is written."""


@dataclass(frozen=True)
class Question:
    id: str
    prompt: str
    kind: str  # "choice" | "bool" | "multi" | "text"
    values: tuple = ()
    default: object = None
    # asked_when(answers) -> (ask, preanswer): ask False carries the
    # value the question takes unasked.
    asked_when: object = None


def _always(_answers):
    return True, None


def _work_is(*works):
    def rule(answers):
        if answers.get("work") in works:
            return True, None
        return False, None
    return rule


def _preanswered(value):
    def rule(_answers):
        return False, value
    return rule


def _q(id, prompt, kind, values=(), default=None, asked_when=None):
    return Question(id=id, prompt=prompt, kind=kind, values=tuple(values),
                    default=default, asked_when=asked_when or _always)


QUESTIONS = (
    _q("name", "The project's name", "text"),
    _q("types", "Starter subject types to seed (comma list; empty = all)",
       "multi"),
    _q("host", "Write this machine's host file if it has none", "bool",
       default=True),
    _q("work", "What is this project for", "choice", WORK_VALUES, "game"),
    _q("media", "Who makes the media: this machine, an agent, or both",
       "choice", MEDIA_VALUES, "local"),
    _q("agent_can", "What the agent may make (comma list; empty = all)",
       "multi", CAPABILITIES, (),
       asked_when=lambda a: (True, None) if a.get("media") in ("agent", "mixed")
       else (False, ())),
    _q("review", "A person reviews work before it counts", "bool", default=True),
    _q("bodies", "Bodies the project uses", "choice", BODIES_VALUES, "both"),
    _q("sprite_look", "How 2D sprites get their looks", "choice", ("baked",),
       "baked",
       asked_when=lambda a: (True, None) if a.get("bodies") in ("2d", "both")
       else (False, "baked")),
    _q("paperdoll", "Layered-look (paperdoll) subjects", "bool", default=True,
       asked_when=lambda a: (True, None) if a.get("bodies") in ("2d", "both")
       else (False, False)),
    _q("animation", "Animation the project uses (comma list; none = none)",
       "multi", ANIMATION_VALUES, ANIMATION_VALUES),
    _q("dataset", "Keep training data as a dataset", "bool", default=True),
    _q("scenes", "Story scenes", "bool", default=True,
       asked_when=lambda a: (False, False) if a.get("work") == "art"
       else (True, None)),
    _q("sound", "Sound", "bool", default=True),
    _q("voice", "Voices", "bool", default=True,
       asked_when=lambda a: (True, None) if a.get("sound") else (False, False)),
    _q("video", "Video", "bool", default=True),
    _q("world", "Maps and tiles (a world)", "bool", default=True,
       asked_when=lambda a: (False, False) if a.get("work") == "art"
       else (True, None)),
    _q("gameplay", "Gameplay systems", "bool", default=True,
       asked_when=lambda a: (True, None) if a.get("work") == "game"
       else (False, False)),
    _q("source_material", "Source material kept with the project", "bool",
       default=True),
    _q("testing", "Testing scaffolding", "bool", default=True),
    _q("delivery", "Where finished work is delivered", "choice",
       DELIVERY_VALUES, "godot",
       asked_when=lambda a: (False, "files") if a.get("work") == "art"
       else (True, None)),
    _q("storage", "Where subject records live", "choice", STORAGE_VALUES,
       "sqlite"),
    _q("style", "The project's style lock (empty = the template's)", "text",
       default=""),
    _q("style_pack", "The project's style pack (a pack id, new:<id> to "
       "create one, empty = none)", "text", default=""),
)

BY_ID = {q.id: q for q in QUESTIONS}


@dataclass
class Resolved:
    answers: dict = field(default_factory=dict)
    # question id -> "given" | "defaulted" | "pre-answered"
    how: dict = field(default_factory=dict)

    def open_questions(self, given: dict) -> list:
        """What a given answer set leaves open, for `--ask`: the
        questions the walk would still ask, in tree order."""
        probe = resolve({**given})
        return [BY_ID[qid] for qid, how in probe.how.items()
                if how != "given" and _would_ask(probe, qid)]


def _would_ask(resolved: Resolved, qid: str) -> bool:
    return resolved.how.get(qid) in ("defaulted",)


def _coerce(q: Question, raw):
    """One answer into the tree's form, or a refusal in plain words."""
    if q.kind == "bool":
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str) and raw.strip().lower() in (
                "yes", "y", "true", "no", "n", "false"):
            return raw.strip().lower() in ("yes", "y", "true")
        raise WalkError(f"{q.id}: answer yes or no (got {raw!r})")
    if q.kind == "choice":
        value = str(raw).strip().lower()
        if value in q.values:
            return value
        raise WalkError(
            f"{q.id}: {raw!r} is not one of {', '.join(q.values)}")
    if q.kind == "multi":
        if isinstance(raw, str):
            parts = [p.strip() for p in raw.split(",") if p.strip()]
        else:
            parts = [str(p).strip() for p in raw]
        if parts == ["none"]:
            return ()
        if q.values:
            bad = [p for p in parts if p not in q.values]
            if bad:
                raise WalkError(
                    f"{q.id}: {', '.join(bad)} not among "
                    f"{', '.join(q.values)}")
        return tuple(parts)
    return str(raw).strip()


def resolve(given: dict) -> Resolved:
    """The full answer set a partial set implies, in tree order.

    Unknown question ids and out-of-domain values are refused before
    anything is written. A question the walk does not ask takes its
    pre-answer; one it asks and no answer stands for takes its
    default; both are named in the result's `how`."""
    unknown = sorted(set(given) - set(BY_ID))
    if unknown:
        raise WalkError("no question called: " + ", ".join(unknown))
    out = Resolved()
    for q in QUESTIONS:
        ask, preanswer = q.asked_when(out.answers)
        if q.id in given:
            out.answers[q.id] = _coerce(q, given[q.id])
            out.how[q.id] = "given"
        elif not ask:
            out.answers[q.id] = preanswer
            out.how[q.id] = "pre-answered"
        else:
            out.answers[q.id] = q.default
            out.how[q.id] = "defaulted"
    return out


def uses_patch(answers: dict) -> dict:
    """The [uses] table the answers write: only the lines that differ
    from the schema's own defaults, so a scaffold states what the
    walk decided and nothing more."""
    patch: dict = {}
    if answers["media"] != "local":
        patch["media"] = answers["media"]
    if answers["agent_can"]:
        patch["agent"] = {"can": list(answers["agent_can"])}
    for key in ("review", "video", "sound", "voice", "world", "paperdoll",
                "scenes", "gameplay", "source_material", "testing", "dataset"):
        if answers[key] is not True:
            patch[key] = False
    if answers["bodies"] != "both":
        patch["bodies"] = answers["bodies"]
    if tuple(answers["animation"]) != tuple(ANIMATION_VALUES):
        patch["animation"] = list(answers["animation"])
    return patch


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        import json
        return json.dumps(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    raise TypeError(f"no TOML form for {value!r}")


def uses_block(patch: dict) -> str:
    """The [uses] section as TOML text, in the schema's line order."""
    order = ("media", "review", "bodies", "animation", "video", "sound",
             "voice", "world", "paperdoll", "sprite_look", "scenes",
             "gameplay", "source_material", "testing", "delivery", "dataset")
    lines = ["[uses]"]
    for key in order:
        if key in patch:
            lines.append(f"{key} = {_toml_value(patch[key])}")
    if "agent" in patch:
        lines.append("")
        lines.append("[uses.agent]")
        lines.append(f"can = {_toml_value(patch['agent']['can'])}")
    return "\n".join(lines) + "\n"


def apply_walkthrough(text: str, resolved: Resolved) -> str:
    """The scaffold config text with the walk's answers written in.

    Text-level, in cmd_init's own substitution form: the [uses] block
    lands before [style]; the delivery answer replaces the template's
    commented targets line with the active list; the storage and
    style answers replace their template lines. Lines the answers
    leave at the template's own values are not touched."""
    import re

    answers = resolved.answers
    patch = uses_patch(answers)
    if patch:
        block = uses_block(patch)
        text, placed = re.subn(r"(?m)^\[style\]$",
                               lambda _m: block + "\n[style]", text, count=1)
        if not placed:
            text = text.rstrip("\n") + "\n\n" + block
    targets = DELIVERY_TARGETS[answers["delivery"]]
    text, placed = re.subn(
        r"(?m)^# targets = .*$",
        "targets = " + _toml_value(targets) +
        "   # the delivery list the walk set (issue #1783)", text, count=1)
    if not placed:
        text = text.replace("[export]\n",
                            "[export]\ntargets = " + _toml_value(targets) + "\n",
                            1)
    if answers["storage"] != "sqlite":
        text = text.replace('backend = "sqlite"',
                            f'backend = {_toml_value(answers["storage"])}', 1)
    if answers["style"]:
        head, sep, tail = text.partition("[style]\n")
        if sep:
            tail, placed = re.subn(r"(?m)^prompt = .*$",
                                   "prompt = " + _toml_value(answers["style"]),
                                   tail, count=1)
            text = head + sep + tail
    pack_answer = str(answers.get("style_pack") or "").strip()
    if pack_answer:
        # `new:<id>` and a bare id both name the pack the [style] section
        # picks; cmd_init creates the pack file for the `new:` form.
        pack_id = pack_answer[4:].strip() if pack_answer.startswith("new:") else pack_answer
        head, sep, tail = text.partition("[style]\n")
        if sep:
            tail, placed = re.subn(r"(?m)^(prompt = .*)$",
                                   lambda m: m.group(1) + "\npack = " + _toml_value(pack_id),
                                   tail, count=1)
            text = head + sep + tail
    return text


def walk_interactive(ask) -> Resolved:
    """The interactive driver: `ask(question, default) -> raw reply`
    per asked question, in tree order; an empty reply takes the
    default. Unasked questions take their pre-answer. A reply the
    tree refuses propagates as WalkError — the driver prints it and
    stops before anything is written."""
    out = Resolved()
    for q in QUESTIONS:
        ask_it, preanswer = q.asked_when(out.answers)
        if not ask_it:
            out.answers[q.id] = preanswer
            out.how[q.id] = "pre-answered"
            continue
        raw = ask(q, q.default)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            out.answers[q.id] = q.default
            out.how[q.id] = "defaulted"
        else:
            out.answers[q.id] = _coerce(q, raw)
            out.how[q.id] = "given"
    return out
