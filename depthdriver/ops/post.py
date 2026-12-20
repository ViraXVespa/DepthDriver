"""Post-processing operators over finished clips (issue #2585,
design/detail-tooling.md).

The ops registry's stills side stood whole — every image tool a
named, composable op — but a finished *clip* had only one-off CLI
verbs (trim, join, mix, master): nothing a pipeline or the
storyboard's film leg could invoke by name, and no frame-span
effect operators at all. These three are the family's post spine,
registered in the standing registry as file-taking, file-making
ops (the `glb-check` precedent), so `dd ops run` and `dd ops chain`
reach them the way they reach every op:

- `freeze` — hold the frame at a moment for a span: the kit's
  hitstop and its hold are this one mechanism.
- `shake` — over a span, shift the picture by whole pixels on a
  decaying curve (a hit is a freeze plus a shake; whole pixels so
  the line stays crisp, the kit's rule).
- `flash` — cover a few frames at a moment with one colour
  (default the kit's cream, not pure white). One op is one flash,
  so a strobing train cannot be authored through it; a longer
  cover is `freeze`'s job, and the kit's rate bound — no more
  than three flashes a second — is the discipline a chain of
  flashes answers to.

Each op is a pure function of (clip, settings): the same clip
through the same op twice gives the same file, byte for byte.
Each runs ffmpeg in the clip tools' standing form (H.264,
the soundtrack carried — never dropped, per the clip tools' own
rule), writes `<stem>-<op>` beside its input (or into the
context's wip when a game runs it), and its facts carry the
measured result — the output's duration and decoded frame count,
read back, not the numbers it was asked for.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver import clip
from depthdriver.clip import edit

from .core import Op, OpError, OpResult, Param as P, register

GROUP = "Post (clips)"


def _register(op_id, label, about, params, fn):
    register(Op(op_id, label, about, GROUP, fn, tuple(params),
                takes="file", makes="file", cli=f"dd ops run {op_id}"))


def _info(src: Path) -> dict:
    try:
        return edit.info(src)
    except clip.ClipError as exc:
        raise OpError(str(exc)) from None


def _out_path(ctx, src: Path, op_id: str) -> Path:
    folder = ctx.wip if ctx.wip is not None else src.parent
    return folder / f"{src.stem}-{op_id}.mp4"


def _audio_args(src: Path, info: dict, amap: str | None) -> list[str]:
    """The soundtrack carry for a filtered op: the audio stream the
    graph names (or the source's own), copied where the container
    takes the codec and re-encoded where it does not — the clip
    tools' standing rule, so a post op never silently drops a
    soundtrack."""
    if not info["audio"]:
        return ["-an"]
    args = ["-map", amap] if amap else ["-map", "0:a"]
    codec = edit.audio_info(src)["codec"]
    return args + (["-c:a", "copy"] if codec in edit.AUDIO_COPY_CODECS
                   else ["-c:a", "aac", "-b:a", "160k"])


def _finish(ctx, src: Path, op_id: str, args: list[str],
            facts: dict) -> OpResult:
    out = _out_path(ctx, src, op_id)
    try:
        clip.run(["-y", "-i", str(src), *args, *edit.H264, str(out)])
    except clip.ClipError as exc:
        raise OpError(str(exc)) from None
    made = _info(out)
    facts = {**facts, "output": str(out), "out_sec": made["sec"],
             "out_frames": edit.frame_count(out),
             "audio": "carried" if made["audio"] else "none"}
    return OpResult(items=[out], data=facts)


def _span(info: dict, at: float, dur: float, op_id: str) -> None:
    if at < 0:
        raise OpError(f"{op_id}: at is a moment in the clip, 0 or later "
                      f"(got {at})")
    if dur <= 0:
        raise OpError(f"{op_id}: dur is how long the span runs, and must "
                      f"be over 0 (got {dur})")
    if at >= info["sec"]:
        raise OpError(f"{op_id}: at {at}s is at or past the clip's end "
                      f"({info['sec']}s) — there is no frame there to work on")


# ---------------------------------------------------------------- freeze

def _freeze(ctx, src, at, dur):
    src = Path(src)
    info = _info(src)
    _span(info, at, dur, "freeze")
    graph = (f"[0:v]split=2[fa][fb];"
             f"[fa]trim=end={at:.3f},setpts=PTS-STARTPTS,"
             f"tpad=stop_mode=clone:stop_duration={dur:.3f}[va];"
             f"[fb]trim=start={at:.3f},setpts=PTS-STARTPTS[vb];"
             f"[va][vb]concat=n=2:v=1:a=0[v]")
    args = ["-filter_complex", graph, "-map", "[v]"]
    if info["audio"]:
        agraph = (f"[0:a]asplit=2[aa][ab];"
                  f"[aa]atrim=end={at:.3f},asetpts=PTS-STARTPTS,"
                  f"apad=pad_dur={dur:.3f}[wa];"
                  f"[ab]atrim=start={at:.3f},asetpts=PTS-STARTPTS[wb];"
                  f"[wa][wb]concat=n=2:v=0:a=1,"
                  f"atrim=end={info['sec'] + dur:.3f},"
                  f"asetpts=PTS-STARTPTS[a]")
        args = ["-filter_complex", graph + ";" + agraph, "-map", "[v]"]
        # The hold filters the soundtrack, and a filtered stream
        # cannot be stream-copied — it is re-encoded, the clip
        # tools' fallback where a copy does not stand.
        args += ["-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
    else:
        args += ["-an"]
    return _finish(ctx, src, "freeze", args, {"at": at, "dur": dur})


_register("freeze", "Freeze a frame",
          "Hold the frame at `at` for `dur` seconds — the hitstop on a "
          "hit and the held frame are this one mechanism. The soundtrack "
          "is held with the picture (silence is padded into the span), "
          "so the clip grows by exactly the hold.",
          [P("at", "float", required=True, help="the moment whose frame is held, seconds"),
           P("dur", "float", required=True, help="how long it is held, seconds")],
          _freeze)


# ---------------------------------------------------------------- shake

def _shake(ctx, src, at, dur, amp, axis, hz, seed):
    src = Path(src)
    info = _info(src)
    _span(info, at, dur, "shake")
    if amp < 1:
        raise OpError(f"shake: amp is the largest shift in whole pixels, "
                      f"1 or more (got {amp})")
    end = at + dur
    decay = f"(1-(t-{at:.3f})/{dur:.3f})"
    wave_x = f"sin(2*PI*{hz:.3f}*(t-{at:.3f})+{seed:.3f})"
    wave_y = f"cos(2*PI*{hz:.3f}*(t-{at:.3f})+{seed:.3f}+1.7)"
    off_x = (f"round({amp}*{decay}*{wave_x})"
             if axis in ("x", "both") else "0")
    off_y = (f"round({amp}*{decay}*{wave_y})"
             if axis in ("y", "both") else "0")
    span = f"between(t,{at:.3f},{end:.3f})"
    graph = (f"[0:v]pad=iw+{2 * amp}:ih+{2 * amp}:{amp}:{amp}:color=black,"
             f"crop=w=iw-{2 * amp}:h=ih-{2 * amp}:"
             f"x='{amp}+if({span},{off_x},0)':"
             f"y='{amp}+if({span},{off_y},0)'[v]")
    args = ["-filter_complex", graph, "-map", "[v]"]
    args += _audio_args(src, info, None) if info["audio"] else ["-an"]
    return _finish(ctx, src, "shake", args,
                   {"at": at, "dur": dur, "amp": amp, "axis": axis})


_register("shake", "Shake the picture",
          "Over the span from `at` for `dur`, shift the picture by whole "
          "pixels on a curve that starts at `amp` and decays to nothing — "
          "the shake half of a hit (the other half is `freeze`). Whole "
          "pixels keep the line crisp; the curve is a pure function of "
          "time and `seed`, so the same clip and settings shake the same "
          "way twice. The soundtrack is carried untouched.",
          [P("at", "float", required=True, help="where the shake starts, seconds"),
           P("dur", "float", required=True, help="how long it runs, seconds"),
           P("amp", "int", 6, "the largest shift, whole pixels"),
           P("axis", "choice", "x", "which way it shakes", ("x", "y", "both")),
           P("hz", "float", 9.0, "oscillations per second"),
           P("seed", "float", 0.0, "the curve's phase — vary it to vary the shake")],
          _shake)


# ---------------------------------------------------------------- flash

def _flash(ctx, src, at, frames, color):
    src = Path(src)
    info = _info(src)
    if at < 0 or at >= info["sec"]:
        raise OpError(f"flash: at {at}s is outside the clip "
                      f"(0 to {info['sec']}s) — there is no frame there "
                      f"to cover")
    if frames < 1 or frames > 6:
        raise OpError(f"flash: a flash is 1 to 6 frames (got {frames}) — "
                      f"a longer cover is the freeze op's job, and a train "
                      f"of flashes is refused by the form: one op, one flash")
    rgb = tuple(color)[:3]
    hexcol = "0x%02x%02x%02x" % rgb
    until = at + frames / info["fps"]
    graph = (f"[0:v]drawbox=x=0:y=0:w=iw:h=ih:color={hexcol}:t=fill:"
             f"enable='between(t,{at:.3f},{until:.3f})'[v]")
    args = ["-filter_complex", graph, "-map", "[v]"]
    args += _audio_args(src, info, None) if info["audio"] else ["-an"]
    return _finish(ctx, src, "flash", args,
                   {"at": at, "frames": frames, "color": hexcol})


_register("flash", "Flash the frame",
          "Cover the frames at `at` — `frames` of them — with one colour: "
          "the impact flash. The default colour is the kit's cream, not "
          "pure white, and the kit's bound stands over any chain that "
          "uses it: no more than three flashes a second. The soundtrack "
          "is carried untouched.",
          [P("at", "float", required=True, help="the moment the flash lands, seconds"),
           P("frames", "int", 2, "how many frames it covers (1 to 6)"),
           P("color", "color", (255, 243, 196), "the flash colour (default cream)")],
          _flash)
