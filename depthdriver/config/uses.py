"""Project use settings: the `[uses]` table of depthdriver.toml, resolved
(issue #1779).

The project declares what it uses — where its media comes from, whether
characters get 3D models, how things move, and the rest of the sixteen
lines the Author approved on #1779 — and `dd setup` and `dd doctor`
scope to the declaration: a kind the project does not use is not
downloaded and not checked. A project with no `[uses]` table, or with
only some keys, keeps everything it has today: omitted means today's
behaviour, and only a key set off (or to the narrower value) removes
something.

One resolver answers for every reader:

    effective_uses(game, profile) -> Uses

`Uses` carries the sixteen resolved lines, the clamp notes in plain
words, and the per-kind verdicts (`kind_used`) the setup and doctor
scoping read. Effective use is the project setting AND what the
machine can do: a kind the active hardware profile leaves out on
purpose (profiles.left_out) is not used either, whatever the project
declares — and a game's [models] pin still overrides the omission, as
profiles.pick has always read it.

The shape, as derived on the card from the record the Author's rulings
stand on (the desk's derivation, recorded on #1779): the declaration
shape is the face proposal's capability declarations, not per-kind
switches; `media` lives here in `[uses]`, and the standing
`[generation]` declaration is absorbed — a game that declares the
agent generation route and no `[uses] media` resolves to
`media = "agent"`, and the agent route's declared capabilities are the
clamp's list when `[uses.agent]` stands silent. `bodies` is one key
(2d / 3d / both); the per-step body route field is its own card's
work, not this table's. `voice` stands split from `source_material`:
the host tools it gates are voice-specific. `delivery` reads
`[export] targets` when `[uses]` is silent (no list, or a list naming
godot, reads "godot"; a list of plain-files only reads "files"); the
non-game delivery bundle the Author ruled for scene and video
projects has no name yet — its contents are still to be designed —
so the key carries the two derivable values today and the bundle
joins them when it is designed.

The agent clamp: when the project's work routes to an agent (media
is "agent", or "mixed" routes a toggle's asset kinds to the agent)
and a capability list stands — `[uses.agent] can`, or the absorbed
`[generation]` declaration — a toggle whose capability the list does
not hold is off in effect, and the clamp is spoken in `Uses.clamps`
in plain words. The clamped toggles are the ones with a capability
name: review (review), video (image-to-video) and sound (audio).
No list standing means no clamp: undeclared capabilities are the
route verdict's business, not the clamp's.

The kind gates and the media_for routing live in data, not here:
depthdriver/catalog/uses.yaml, guarded by `dd check` (mapping_problems).

The mapping's second half gates the Studio's actions (issue #1780):
each action names the [uses] line that carries it, and the Studio
hides the actions whose gate stands closed (and the actions whose
workflow kind the active profile leaves out). `action_open` and
`action_why` are the verdicts that half is read by.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles

ASSET_KINDS = ("characters", "backgrounds", "effects", "sound")
ANIMATION_VALUES = ("cutout", "rig3d", "frames", "imported")
MEDIA_VALUES = ("local", "agent", "mixed")
BODIES_VALUES = ("2d", "3d", "both")
DELIVERY_VALUES = ("godot", "files")
# The capability words the clamp reads: the [generation] vocabulary,
# plus "review" — the face proposal's own clamp example is an agent
# that cannot review turning review off.
CAPABILITIES = ("text-to-image", "image-edit", "multi-reference",
                "image-to-video", "first-last-frame", "audio", "review")
# The toggles the clamp can turn off, and the capability each needs.
AGENT_NEEDS = {"review": "review", "video": "image-to-video", "sound": "audio"}
# The gate words the mapping file may name (besides "always").
GATES = ("review", "bodies", "animation", "video", "sound", "world")
# The gate words the mapping's action half may name (besides "always",
# "bodies" and "animation", which read as they do for kinds): the
# boolean [uses] lines an action can belong to.
ACTION_GATES = ("review", "video", "sound", "voice", "world", "paperdoll",
                "scenes", "gameplay", "source_material", "testing", "dataset")
# The plain-words question each clamped or gated line answers, for the
# notes setup and doctor speak.
KIND_WHY = {
    "review": "review is off in the project's [uses]",
    "bodies": "the project uses no 3D bodies ([uses] bodies)",
    "world": "the project uses no maps or tiles ([uses] world)",
    "video": "video is off in the project's [uses]",
    "sound": "sound is off in the project's [uses]",
    "voice": "voices are off in the project's [uses]",
    "paperdoll": "the project uses no layered-look (paperdoll) subjects ([uses] paperdoll)",
    "scenes": "the project uses no story scenes ([uses] scenes)",
    "gameplay": "the project uses no gameplay systems ([uses] gameplay)",
    "source_material": "the project keeps no source material ([uses] source_material)",
    "testing": "testing is off in the project's [uses]",
    "dataset": "the project keeps no dataset ([uses] dataset)",
}


@dataclass(frozen=True)
class Uses:
    """One project's use settings, resolved: the sixteen lines, the
    clamp notes, and the per-kind verdicts."""

    media: str = "local"
    media_for: dict = field(default_factory=dict)
    review: bool = True
    bodies: str = "both"
    animation: tuple = ANIMATION_VALUES
    video: bool = True
    sound: bool = True
    voice: bool = True
    world: bool = True
    paperdoll: bool = True
    sprite_look: str = "baked"
    scenes: bool = True
    gameplay: bool = True
    source_material: bool = True
    testing: bool = True
    delivery: str = "godot"
    dataset: bool = True
    clamps: tuple = ()

    # ---- per-kind verdicts -------------------------------------------------
    def _row(self, kind: str) -> dict | None:
        return (catalog.uses_map().get("kinds") or {}).get(kind)

    def gate_open(self, kind: str) -> bool:
        """Whether the project's own declaration uses this workflow
        kind — the mapping's gate, before media routing and the
        profile. An unmapped kind reads open: the mapping guard in
        `dd check` is where an unmapped kind is named, not a silent
        close here."""
        row = self._row(kind)
        if row is None:
            return True
        gate = row.get("gate")
        if gate == "always":
            return True
        if gate == "bodies":
            return self.bodies in ("3d", "both")
        if gate == "animation":
            return row.get("value") in self.animation
        return bool(getattr(self, str(gate), True))

    def gate_why(self, kind: str) -> str | None:
        """Plain words for a closed gate, or None when the gate stands open."""
        if self.gate_open(kind):
            return None
        row = self._row(kind) or {}
        gate = row.get("gate")
        if gate == "animation":
            return f"the project does not use {row.get('value')} animation ([uses] animation)"
        return KIND_WHY.get(str(gate), f"the project's [uses] turns {kind} off")

    def kind_routed_local(self, kind: str) -> bool:
        """Whether this kind's generation runs on this machine under
        the project's media declaration. Under "mixed", a kind runs
        locally when any asset kind it serves is routed local — model
        files are shared across the asset kinds a kind serves, so one
        local route keeps the kind's files."""
        if self.media == "local":
            return True
        if self.media == "agent":
            return False
        row = self._row(kind)
        served = (row or {}).get("media_for") or []
        if not served:
            return True
        return any(self.media_for.get(a, "local") == "local" for a in served)

    # ---- per-action verdicts (the Studio's half, issue #1780) --------------
    def _action_row(self, action: str) -> dict | None:
        return (catalog.uses_map().get("actions") or {}).get(action)

    def action_open(self, action: str) -> bool:
        """Whether the project's own declaration uses this Studio
        action — the mapping's action gate. An unmapped action reads
        open: the mapping guard in `dd check` is where an unmapped
        action is named, not a silent close here. An animation gate
        with no value serves animation as such: it closes only when
        the project's animation list stands empty."""
        row = self._action_row(action)
        if row is None:
            return True
        gate = row.get("gate")
        if gate == "always":
            return True
        if gate == "bodies":
            return self.bodies in ("3d", "both")
        if gate == "animation":
            value = row.get("value")
            return bool(self.animation) if value is None else value in self.animation
        return bool(getattr(self, str(gate), True))

    def action_why(self, action: str) -> str | None:
        """Plain words for a closed action gate, or None when the
        action stands open."""
        if self.action_open(action):
            return None
        row = self._action_row(action) or {}
        gate = row.get("gate")
        if gate == "animation":
            if row.get("value") is None:
                return "the project uses no animation ([uses] animation)"
            return f"the project does not use {row.get('value')} animation ([uses] animation)"
        if gate == "bodies":
            return KIND_WHY["bodies"]
        return KIND_WHY.get(str(gate), f"the project's [uses] turns {action} off")

    def kind_used(self, kind: str, profile: dict | None = None,
                  game_models: dict | None = None) -> bool:
        """The whole verdict setup and doctor scope by: the project
        uses the kind (gate open), its generation runs locally, and
        the active profile does not leave the kind out on purpose."""
        if not self.gate_open(kind) or not self.kind_routed_local(kind):
            return False
        if profile is not None and profiles.left_out(kind, game_models, profile) is not None:
            return False
        return True

    def uses_blender(self) -> bool:
        """Blender's work in this project: rigging and animating a 3D
        body. A project with 2D bodies and no 3D rig animation never
        asks Blender for anything."""
        return self.bodies in ("3d", "both") or "rig3d" in self.animation


def _declared_media(game) -> str:
    """The [uses] media value when one stands; else the absorbed
    [generation] declaration: the agent backend reads "agent", the
    local route and silence read "local"."""
    raw = (game.config.get("uses") or {}).get("media")
    if raw in MEDIA_VALUES:
        return str(raw)
    backend = (game.generation or {}).get("backend")
    return "agent" if backend == "agent" else "local"


def _declared_can(game, raw_uses: dict) -> list | None:
    """The agent capability list that stands: [uses.agent] can when
    written, else the [generation] route's declared capabilities.
    None when no list stands anywhere — the clamp then does not bite."""
    can = ((raw_uses.get("agent") or {}).get("can"))
    if can is None:
        can = ((game.generation or {}).get("agent") or {}).get("capabilities")
    if can is None:
        return None
    return [str(c) for c in can]


def agent_can(game) -> list | None:
    """The capability declaration that stands for this game, in the
    open (see _declared_can): what the agent working this project
    declares it can do. The generated agent skills speak it
    (issue #1802)."""
    return _declared_can(game, game.config.get("uses") or {})


def _routes_to_agent(uses_media: str, media_for: dict, toggle: str) -> bool:
    """Whether one toggle's generation routes to the agent: wholly,
    under media "agent"; under "mixed", when every asset kind its
    kinds serve is routed to the agent."""
    if uses_media == "agent":
        return True
    if uses_media != "mixed":
        return False
    served: set = set()
    for row in (catalog.uses_map().get("kinds") or {}).values():
        if row.get("gate") == toggle:
            served.update(row.get("media_for") or [])
    if not served:
        return False
    return all(media_for.get(a, "local") == "agent" for a in served)


def effective_uses(game, profile: dict | None = None) -> Uses:
    """A game's use settings, resolved (see the module docstring).

    `profile` is accepted for the readers that hold one; the resolved
    lines themselves do not depend on it — the profile enters through
    kind_used, where profiles.left_out already speaks for it."""
    raw = game.config.get("uses") or {}
    media = _declared_media(game)
    media_for = {str(k): str(v) for k, v in (raw.get("media_for") or {}).items()
                 if k in ASSET_KINDS and v in ("local", "agent")}
    raw_animation = raw.get("animation")
    animation = ANIMATION_VALUES if raw_animation is None else tuple(
        a for a in ANIMATION_VALUES if a in raw_animation)
    targets = game.delivery
    if raw.get("delivery") in DELIVERY_VALUES:
        delivery = str(raw["delivery"])
    elif targets is None or "godot" in targets:
        delivery = "godot"
    else:
        delivery = "files"
    values = {
        "media": media,
        "media_for": media_for,
        "review": bool(raw.get("review", True)),
        "bodies": str(raw.get("bodies") or "both"),
        "animation": animation,
        "video": bool(raw.get("video", True)),
        "sound": bool(raw.get("sound", True)),
        "voice": bool(raw.get("voice", True)),
        "world": bool(raw.get("world", True)),
        "paperdoll": bool(raw.get("paperdoll", True)),
        "sprite_look": str(raw.get("sprite_look") or "baked"),
        "scenes": bool(raw.get("scenes", True)),
        "gameplay": bool(raw.get("gameplay", True)),
        "source_material": bool(raw.get("source_material", True)),
        "testing": bool(raw.get("testing", True)),
        "delivery": delivery,
        "dataset": bool(raw.get("dataset", True)),
    }
    can = _declared_can(game, raw)
    clamps: list[str] = []
    if can is not None:
        for toggle, capability in AGENT_NEEDS.items():
            if not values[toggle] or capability in can:
                continue
            if _routes_to_agent(media, media_for, toggle):
                values[toggle] = False
                clamps.append(
                    f"{toggle} is off in effect: the project's media routes it to an agent, "
                    f"and the agent's declared capabilities do not include {capability!r} "
                    "— declare it in [uses.agent] can (or the [generation] declaration) to use it")
    return Uses(**values, clamps=tuple(clamps))


def config_problems(config: dict) -> list[str]:
    """The [uses] problems a schema cannot say: the reserved value.

    `sprite_look = "stacked"` is a legal schema value on purpose — the
    schema stays stable — and is refused here in plain words until
    sprite stacking is designed (issue #1944)."""
    uses = config.get("uses") or {}
    if uses.get("sprite_look") == "stacked":
        return ['[uses] sprite_look: "stacked" is reserved — sprite stacking is not '
                'designed yet (issue #1944); use "baked"']
    return []


def mapping_problems() -> list[str]:
    """The uses mapping against the shipped catalogs, for `dd check`:
    every workflow kind the catalog carries stands mapped exactly
    once, every gate names a real toggle or "always", every animation
    gate names a real animation value, and every media_for entry names
    one of the plain asset kinds. A new kind cannot ship ungated. The
    action half (issue #1780) is guarded the same way: every studio
    action stands mapped, and its gate names a real [uses] line."""
    out: list[str] = []
    doc = catalog.uses_map()
    kinds = doc.get("kinds") or {}
    catalog_kinds = {w["kind"] for w in catalog.workflows()}
    for kind in sorted(catalog_kinds - set(kinds)):
        out.append(f"uses mapping: workflow kind {kind!r} has no row in "
                   "depthdriver/catalog/uses.yaml — a new kind cannot ship ungated (issue #1779)")
    for kind in sorted(set(kinds) - set(profiles.KINDS)):
        out.append(f"uses mapping: {kind!r} is not a workflow kind (profiles.KINDS)")
    for kind, row in sorted(kinds.items()):
        if not isinstance(row, dict):
            out.append(f"uses mapping: kind {kind!r} must be a row with a gate")
            continue
        gate = row.get("gate")
        if gate != "always" and gate not in GATES:
            out.append(f"uses mapping: kind {kind!r} gates on {gate!r}, which is not a [uses] toggle")
        if gate == "animation" and row.get("value") not in ANIMATION_VALUES:
            out.append(f"uses mapping: kind {kind!r} gates on animation value {row.get('value')!r}, "
                       "which is not one of cutout, rig3d, frames, imported")
        for asset in row.get("media_for") or []:
            if asset not in ASSET_KINDS:
                out.append(f"uses mapping: kind {kind!r} serves {asset!r}, which is not one of "
                           "the plain asset kinds (characters, backgrounds, effects, sound)")
    actions = doc.get("actions") or {}
    catalog_actions = set(catalog.actions())
    for action in sorted(catalog_actions - set(actions)):
        out.append(f"uses mapping: action {action!r} has no row in "
                   "depthdriver/catalog/uses.yaml — a new action cannot ship ungated (issue #1780)")
    for action in sorted(set(actions) - catalog_actions):
        out.append(f"uses mapping: {action!r} is not a studio action (catalog/actions.yaml)")
    for action, row in sorted(actions.items()):
        if not isinstance(row, dict):
            out.append(f"uses mapping: action {action!r} must be a row with a gate")
            continue
        gate = row.get("gate")
        if gate != "always" and gate not in ACTION_GATES and gate not in ("bodies", "animation"):
            out.append(f"uses mapping: action {action!r} gates on {gate!r}, which is not a [uses] line")
        if gate == "animation" and row.get("value") is not None and row.get("value") not in ANIMATION_VALUES:
            out.append(f"uses mapping: action {action!r} gates on animation value {row.get('value')!r}, "
                       "which is not one of cutout, rig3d, frames, imported")
    return out
