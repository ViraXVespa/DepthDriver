"""``dd clip <tool>``: the video clip tools on the command line (ffmpeg is an optional external program).

Same conventions as ``dd img``: a short plain result, or JSON with ``--json``; new files go under ./dd-clip-out/ unless
``--out`` says where. Exit codes: 0 done, 1 a check failed (an export over its target's limits, a verify that found
drift, a continuity read that found an internal cut, a signature scan that found the signature it hunts), 2 a bad
argument or unreadable clip, 3 ffmpeg is not installed.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from depthdriver.cli.runner import run_tool
from depthdriver.imaging.grow import EASINGS
from depthdriver.imaging.imgio import parse_color

from . import ClipError, NeedsFFmpeg, edit

OUT_DIR = "dd-clip-out"


def _out(a, tool: str, ext: str = ".mp4") -> Path:
    if a.out:
        return Path(a.out)
    return Path(OUT_DIR) / f"{Path(a.clip[0] if isinstance(a.clip, list) else a.clip).stem}-{tool}{ext}"


def _done(path, **extra) -> dict:
    got = edit.info(path)
    return {**extra, "result": got, "outputs": [str(path)]}


def t_info(a):
    return edit.info(a.clip)


def t_trim(a):
    framed = a.start_frame is not None or a.end_frame is not None
    if framed and (a.start or a.end):
        raise edit.ClipError("name the trim in seconds (--start/--end) or in frames "
                             "(--start-frame/--end-frame), not both")
    if framed:
        if a.end_frame is None:
            raise edit.ClipError("a frame-addressed trim names its --end-frame "
                                 "(the frame the kept span stops before)")
        out, frames = edit.trim_frames(a.clip, a.start_frame or 0, a.end_frame, _out(a, "trim"))
        return _done(out, audio=edit.audio_report(a.clip, out), frames=frames)
    out = edit.trim(a.clip, a.start, a.end, _out(a, "trim"))
    return _done(out, audio=edit.audio_report(a.clip, out))


def _boundaries_arg(text):
    """The --transitions list's entries: `kind` or `kind:seconds`,
    comma-separated, one per boundary (issue #2544)."""
    entries = []
    for item in (text or "").split(","):
        kind, _, secs = item.strip().partition(":")
        if not kind:
            continue
        seconds = None
        if secs:
            try:
                seconds = float(secs)
            except ValueError:
                raise ValueError(f"--transitions entry {item.strip()!r}: "
                                 f"{secs!r} is not a length in seconds") \
                    from None
        entries.append({"kind": kind, "seconds": seconds})
    return entries


def t_join(a):
    boundaries = (_boundaries_arg(a.transitions)
                  if getattr(a, "transitions", None) else None)
    out = edit.join(a.clip, _out(a, "join"), a.fade, a.transition, a.curve,
                    boundaries=boundaries)
    manifest = edit.join_manifest_path(out)
    res = _done(out)
    res["manifest"] = str(manifest)
    res["outputs"] = [str(out), str(manifest)]
    data = json.loads(manifest.read_text(encoding="utf-8"))
    res["curve"] = data.get("curve")
    if data.get("audio"):
        res["audio"] = data["audio"]
    return res


def t_verify(a):
    res = edit.verify_join(a.clip, a.manifest or None, a.tol, exit_frame=a.exit_frame or None)
    if not res["ok"]:
        res["fail"] = True
    return res


def t_audiocheck(a):
    parts = (a.template or "").split(",")
    if len(parts) != 2:
        raise ValueError("--template is START,END: the window of the source to find in the clip")
    try:
        template = (float(parts[0]), float(parts[1]))
    except ValueError:
        raise ValueError(f"--template is START,END in seconds, not {a.template!r}") from None
    res = edit.audiocheck(a.clip, a.source, template, expect=a.expect, search=a.search,
                          frame=a.frame, at=a.at, tol=a.tol, fade=a.fade)
    if not res["ok"]:
        res["fail"] = True
    return res


def t_mix(a):
    hits = []
    for x in a.hit or []:
        try:
            hits.append(float(x))
        except ValueError:
            raise ValueError(f"a hit is a time in seconds, not {x!r}") from None
    out, facts = edit.mix(a.clip, a.bed, _out(a, "mix"), a.duck, a.attack, a.release,
                          hits, a.hit_db, a.hit_dur)
    res = _done(out)
    def word(src, state):
        return f"{state} ({edit.audio_info(src)['codec']})"
    res["audio"] = {"voice": word(a.clip, facts["voice_state"]),
                    "bed": word(a.bed, facts["bed_state"]),
                    "output": edit.audio_report(a.clip, out)["output"]}
    res.update({k: facts[k] for k in ("duck_db", "hits", "bed_gain_min_db", "bed_gain_max_db",
                                      "bed_how", "voice_how", "scaled_db", "peak_db", "rms_db")})
    return res


def t_master(a):
    out, facts = edit.master(a.clip, _out(a, "master"), a.target, a.ceiling)
    res = _done(out, audio=edit.audio_report(a.clip, out))
    res.update({k: facts[k] for k in ("target_lufs", "ceiling_dbtp", "before_lufs", "before_true_peak_dbtp",
                                      "before_lra_lu", "gain_db", "ceiling_limited", "after_lufs",
                                      "after_true_peak_dbtp", "after_lra_lu", "miss_lu")})
    if abs(facts["miss_lu"]) > edit.MASTER_TOL:
        res["fail"] = True
    return res


def t_continuity(a):
    res = edit.continuity(a.clip)
    if not res["ok"]:
        res["fail"] = True
    return res


def t_colourmatch(a):
    out, facts = edit.colourmatch(a.clip, _out(a, "colourmatch"), a.ref or None, a.strength)
    res = _done(out, audio=edit.audio_report(a.clip, out))
    res.update(facts)
    return res


def t_sigscan(a):
    box = None
    if a.box:
        got = edit.info(a.clip)
        box = edit.parse_box(a.box, got["w"], got["h"])
    res = edit.sigscan(a.clip, parse_color(a.near), a.tol, box, a.floor)
    if not res["clean"]:
        res["fail"] = True
    return res


def t_caption(a):
    cues = []
    for c in a.cue or []:
        parts = c.split(",", 2)
        if len(parts) != 3:
            raise ValueError("--cue is START,END,TEXT (END 0 = to the end)")
        cues.append((float(parts[0]), float(parts[1]), parts[2]))
    if not cues and not a.text:
        raise ValueError("give --text or at least one --cue")
    formats = list(dict.fromkeys(a.sidecar or []))
    if a.sidecar_only and not formats:
        raise ValueError("--sidecar-only needs at least one --sidecar FORMAT")
    out = _out(a, "caption")
    if a.sidecar_only:
        written = edit.write_sidecars(cues or [(a.start, a.end, a.text or "")], out, formats,
                                      edit.info(a.clip)["sec"])
        sides = [str(p) for p in written]
        return {"result": edit.info(a.clip), "outputs": sides, "sidecars": sides}
    res = _done(edit.caption(a.clip, out, a.text or "", a.start, a.end, a.pos, a.font,
                             cues or None, tuple(formats)))
    if formats:
        sides = [str(edit.sidecar_path(out, f)) for f in formats]
        res["sidecars"] = sides
        res["outputs"] = [str(out), *sides]
    return res


def t_title(a):
    slug = re.sub(r"[^a-z0-9]+", "-", a.text.lower()).strip("-")[:40] or "title"
    out = Path(a.out) if a.out else Path(OUT_DIR) / f"{slug}-title.mp4"
    path, facts = edit.title(a.text, out, a.move, a.dur, a.hold, a.ease,
                             edit.size_of(a.size), a.fps, parse_color(a.bg), parse_color(a.fg),
                             a.font, a.tracking)
    return _done(path, **facts)


def t_sbs(a):
    labs = ([s.strip() for s in a.labels.split(",")] + ["", ""])[:2]
    return _done(edit.sbs(a.before, a.after, _out(a, "sbs"), (labs[0], labs[1]), a.font, a.stack))


def t_wipe(a):
    labs = ([s.strip() for s in a.labels.split(",")] + ["", ""])[:2]
    return _done(edit.wipe(a.before, a.after, _out(a, "wipe"), (labs[0], labs[1]), a.hold, a.sweep, not a.once, font=a.font))


def t_pip(a):
    return _done(edit.pip(a.main, a.inset, _out(a, "pip"), a.corner, a.scale, a.start, a.end))


def t_crop(a):
    info = edit.info(a.clip)
    return _done(edit.crop(a.clip, edit.parse_box(a.box, info["w"], info["h"]), _out(a, "crop"), edit.size_of(a.size) if a.size else (0, 0)))


def t_zoom(a):
    info = edit.info(a.clip)
    return _done(edit.zoom(a.clip, edit.parse_box(a.box, info["w"], info["h"]), edit.parse_box(a.to, info["w"], info["h"]), _out(a, "zoom"),
                           edit.size_of(a.size) if a.size else (0, 0), a.start, a.dur, a.curve), curve=a.curve)


def t_fit(a):
    return _done(edit.fit(a.clip, edit.size_of(a.size), _out(a, "fit"), a.fill))


def t_frames(a):
    out_dir = Path(a.out) if a.out else Path(OUT_DIR) / f"{Path(a.clip).stem}-frames"
    names = edit.frames(a.clip, out_dir, a.every, [float(t) for t in a.at.split(",")] if a.at else None, a.width)
    return {"count": len(names), "folder": str(out_dir), "files": names}


def t_seqextract(a):
    idx = []
    for x in a.index:
        try:
            idx.append(int(x))
        except ValueError:
            raise ValueError(f"a frame index is a whole number, not {x!r}") from None
    out_dir = Path(a.out) if a.out else Path(OUT_DIR) / f"{Path(a.clip).stem}-seqextract"
    res = edit.seqextract(a.clip, out_dir, idx)
    return {"count": len(res["files"]), "folder": str(out_dir), "indexes": res["frames"], "files": res["files"]}


def t_export(a):
    ext = ".gif" if a.to == "gif" else ".mp4"
    path, over = edit.export(a.clip, _out(a, f"export-{a.to}", ext), a.to, a.width)
    res = _done(path, target=a.to, over_limits=over, audio=edit.audio_report(a.clip, path))
    if over:
        res["fail"] = True
    return res


def _clip(p, name="clip", help_="the clip (a video file)"):
    p.add_argument(name, help=help_)


def _out_flag(p, what="output file"):
    p.add_argument("--out", help=f"{what} (default: ./{OUT_DIR}/NAME-TOOL.mp4)")


def _font_flag(p):
    p.add_argument("--font", default="", help="a TrueType font file for captions (default: Pillow's built-in font)")


def _s_info(p):
    _clip(p)


def _s_trim(p):
    _clip(p)
    p.add_argument("--start", type=float, default=0.0, help="seconds to start at (default 0)")
    p.add_argument("--end", type=float, default=0.0, help="seconds to stop at (default: the end)")
    p.add_argument("--start-frame", type=int, help="frame to start at, in the frame-addressed form (issue #2839): the kept span is [start-frame, end-frame)")
    p.add_argument("--end-frame", type=int, help="frame the kept span stops before, in the frame-addressed form (issue #2839)")
    _out_flag(p)


def _s_join(p):
    p.add_argument("clip", nargs="+", help="two or more clips, in order")
    p.add_argument("--fade", type=float, default=0.0, help="seconds of crossfade at each cut (default 0: a plain cut)")
    p.add_argument("--transition", default="fade", choices=edit.TRANSITIONS, help="the crossfade look (default fade)")
    p.add_argument("--curve", default="linear", choices=EASINGS, help="the easing curve the fade transition's picture blend travels (default linear)")
    p.add_argument("--transitions", help="the join's transitions named per boundary instead of one fade for all: a comma list of kind or kind:seconds over the authored kinds (cut, dissolve, fade, match — issue #2544), one entry per boundary, in order")
    _out_flag(p)


def _s_verify(p):
    _clip(p)
    p.add_argument("--manifest", help="the join manifest to check against (default: <clip name>-join.json beside the clip)")
    p.add_argument("--tol", type=float, default=edit.VERIFY_TOL, help=f"seconds a boundary or total may differ before it counts as drift (default {edit.VERIFY_TOL})")
    p.add_argument("--exit-frame", help="an image file holding the expected exit frame: the clip's last frame must match it pixel for pixel (max diff 0)")


def _s_audiocheck(p):
    _clip(p)
    p.add_argument("source", help="the file the soundtrack was laid from; the template is taken from it")
    p.add_argument("--template", required=True, help="START,END: the window of the source (seconds) to find in the clip; its start is where it belongs in the clip")
    p.add_argument("--expect", type=float, help="where the template belongs in the clip, in seconds (default: the template's start in the source)")
    p.add_argument("--search", type=float, default=0.3, help="seconds either side of the expected start to search (default 0.3)")
    p.add_argument("--frame", type=int, help="the frame the attack must land in (the coincidence claim)")
    p.add_argument("--at", type=float, help="the time (seconds) the attack must land at, instead of --frame")
    p.add_argument("--tol", type=float, help="seconds the offset may differ by (default: one frame at the clip's rate)")
    p.add_argument("--fade", type=float, default=0.0, help="seconds of closing fade the clip is claimed to have (default 0: no fade claimed)")


def _s_mix(p):
    _clip(p, help_="the voice clip: its picture and its voice carry into the mix")
    p.add_argument("bed", help="the music bed: a clip or an audio file; only its soundtrack is used, looped or trimmed to the voice clip's length")
    p.add_argument("--duck", type=float, default=12.0, help="dB the bed drops by while the voice speaks (default 12)")
    p.add_argument("--attack", type=float, default=0.05, help="seconds the duck takes to engage (default 0.05)")
    p.add_argument("--release", type=float, default=0.4, help="seconds the duck takes to let go after the voice stops (default 0.4)")
    p.add_argument("--hit", action="append", metavar="SECONDS", help="a cut point: the bed takes a hit here (repeatable)")
    p.add_argument("--hit-db", type=float, default=6.0, help="dB a hit lifts the bed by (default 6)")
    p.add_argument("--hit-dur", type=float, default=0.4, help="seconds a hit lasts (default 0.4)")
    _out_flag(p)


def _s_master(p):
    _clip(p, help_="the clip to master: its picture carries into the result untouched")
    p.add_argument("--target", type=float, default=edit.MASTER_TARGET, help=f"the integrated-loudness target in LUFS (default {edit.MASTER_TARGET:g}, the posting target)")
    p.add_argument("--ceiling", type=float, default=edit.MASTER_CEILING, help=f"the true-peak ceiling in dBTP: the gain stops here and the shortfall is named (default {edit.MASTER_CEILING:g})")
    _out_flag(p)


def _s_continuity(p):
    _clip(p)


def _s_colourmatch(p):
    _clip(p)
    p.add_argument("--ref", help="the footing to match onto: a reference clip (its whole-clip palette) or a still frame (its palette); default: the clip's own first scene")
    p.add_argument("--strength", type=float, default=1.0, help="how much of the match to apply, 0..1 (default 1)")
    _out_flag(p)


def _s_sigscan(p):
    _clip(p)
    p.add_argument("--near", required=True, metavar="COLOR", help="count pixels within --tol of this colour (#rrggbb or r,g,b)")
    p.add_argument("--tol", type=int, default=8, help="colour tolerance, per channel (default 8)")
    p.add_argument("--box", metavar="X,Y,W,H", help="only look inside this box (pixels, or fractions of the frame when all are 1 or less)")
    p.add_argument("--floor", type=int, default=0, help="a frame holds the signature when its count is above this (default 0: one matching pixel is a presence)")


def _s_caption(p):
    _clip(p)
    p.add_argument("--text", help="one caption")
    p.add_argument("--start", type=float, default=0.0, help="seconds to show it from (default 0)")
    p.add_argument("--end", type=float, default=0.0, help="seconds to show it until (default: the end)")
    p.add_argument("--cue", action="append", help="a timed caption START,END,TEXT (repeatable)")
    p.add_argument("--sidecar", action="append", choices=["srt", "vtt"], metavar="FORMAT",
                   help="also write the cue list as a caption sidecar beside the output (srt or vtt, repeatable): the same cues, in the platform-readable form")
    p.add_argument("--sidecar-only", action="store_true", help="write only the sidecars, no burned-in video (needs --sidecar)")
    p.add_argument("--pos", default="bottom", choices=["top", "bottom", "top-left", "top-right"], help="where it sits (default bottom)")
    _font_flag(p)
    _out_flag(p)


def _s_title(p):
    p.add_argument("text", help="the title's words, one line; the content is the caller's (brand lockups and type are the brand side's, issue #2084)")
    p.add_argument("--move", default="reveal", choices=edit.TITLE_MOVES, help="how the type animates: reveal (letters fade in left to right), tracking (the letter gaps open), slide (the line rises into place, fading in) (default reveal)")
    p.add_argument("--dur", type=float, default=1.2, help="seconds the move takes (default 1.2)")
    p.add_argument("--hold", type=float, default=0.8, help="seconds the finished card holds after the move (default 0.8)")
    p.add_argument("--ease", default="smooth", choices=EASINGS, help="the move's easing curve, the stills side's names (default smooth)")
    p.add_argument("--tracking", type=int, default=0, help="px each letter gap opens to in a tracking move (default: 0.12 of the font size)")
    p.add_argument("--size", default="x", help="card size: x, x-square, x-portrait or WxH (default x)")
    p.add_argument("--fps", type=int, default=30, help="frames per second (default 30)")
    p.add_argument("--bg", default="#000000", help="the card's colour (default black)")
    p.add_argument("--fg", default="#ffffff", help="the type's colour (default white)")
    _font_flag(p)
    _out_flag(p)


def _s_sbs(p):
    p.add_argument("before", help="the first clip")
    p.add_argument("after", help="the second clip")
    p.add_argument("--labels", default="Before,After", help="two labels, comma separated (empty for none)")
    p.add_argument("--stack", default="h", choices=["h", "v"], help="h: side by side, v: first over second (default h)")
    _font_flag(p)
    _out_flag(p)


def _s_wipe(p):
    p.add_argument("before", help="the clip shown on the right of the line")
    p.add_argument("after", help="the clip revealed on the left of the line")
    p.add_argument("--labels", default="Before,After", help="two labels, comma separated (empty for none)")
    p.add_argument("--hold", type=float, default=0.6, help="seconds to rest before and after each sweep (default 0.6)")
    p.add_argument("--sweep", type=float, default=1.6, help="seconds the line takes to cross (default 1.6)")
    p.add_argument("--once", action="store_true", help="sweep once instead of sweeping back")
    _font_flag(p)
    _out_flag(p)


def _s_pip(p):
    p.add_argument("main", help="the big clip")
    p.add_argument("inset", help="the small clip placed in a corner")
    p.add_argument("--corner", default="tr", choices=["tl", "tr", "bl", "br"], help="which corner (default tr)")
    p.add_argument("--scale", type=float, default=0.33, help="inset width as a share of the main width (default 0.33)")
    p.add_argument("--start", type=float, default=0.0, help="show the inset from this second")
    p.add_argument("--end", type=float, default=0.0, help="show the inset until this second (default: always)")
    _out_flag(p)


def _s_crop(p):
    _clip(p)
    p.add_argument("--box", required=True, help="X,Y,W,H in pixels, or fractions of the frame when all are 1 or less")
    p.add_argument("--size", help="scale the result to this size: x, x-square, x-portrait or WxH (default: the clip's size)")
    _out_flag(p)


def _s_zoom(p):
    _clip(p)
    p.add_argument("--box", required=True, help="the view to start from, X,Y,W,H")
    p.add_argument("--to", required=True, help="the view to end on, X,Y,W,H")
    p.add_argument("--start", type=float, default=0.0, help="when the move starts, in seconds")
    p.add_argument("--dur", type=float, default=0.0, help="how long it takes (default: the whole clip)")
    p.add_argument("--curve", default="smooth", choices=EASINGS, help="the easing curve the move travels (default smooth)")
    p.add_argument("--size", help="output size: x, x-square, x-portrait or WxH")
    _out_flag(p)


def _s_fit(p):
    _clip(p)
    p.add_argument("--size", required=True, help="x, x-square, x-portrait or WxH")
    p.add_argument("--fill", default="pad", choices=["pad", "crop", "blur"], help="pad with bars, crop the edges, or blur a copy behind (default pad)")
    _out_flag(p)


def _s_frames(p):
    _clip(p)
    p.add_argument("--every", type=float, default=0.0, help="save a frame every this many seconds")
    p.add_argument("--at", help="save frames at these seconds, comma separated")
    p.add_argument("--width", type=int, default=0, help="scale frames to this width")
    p.add_argument("--out", help=f"folder for the PNG frames (default: ./{OUT_DIR}/NAME-frames)")


def _s_seqextract(p):
    _clip(p)
    p.add_argument("index", nargs="+", help="the frame indexes to save, 0-based (frame 0 is the first frame)")
    p.add_argument("--out", help=f"folder for the PNG frames (default: ./{OUT_DIR}/NAME-seqextract)")


def _s_export(p):
    _clip(p)
    p.add_argument("--to", default="x", choices=sorted(edit.TARGETS), help="x: MP4 inside 1280x720, 140 s, 512 MB; gif: 15 fps, 15 MB (default x)")
    p.add_argument("--width", type=int, default=0, help="a narrower width than the target's")
    _out_flag(p)


TOOLS = [
    ("info", "size, frame rate, length, file size and codec of a clip", t_info, _s_info),
    ("trim", "keep part of a clip", t_trim, _s_trim),
    ("join", "join clips in order, with a plain cut or a crossfade whose picture blend can travel a named easing curve, or with each boundary's own authored transition named per boundary (--transitions), soundtracks joined too; writes the join's interval manifest (with each part's audio disposition and the curve it used) beside the output", t_join, _s_join),
    ("verify", "check a joined clip against the interval manifest its join published", t_verify, _s_verify),
    ("audiocheck", "prove a clip's soundtrack sits where its picture says: a source template's offset in the delivered audio, the attack peak against a claimed frame, RMS continuity and the closing fade", t_audiocheck, _s_audiocheck),
    ("mix", "lay a music bed under a clip's voice: the bed ducks by --duck dB where the voice speaks (its attack and release timed), takes a hit at each --hit cut point, and loops or trims to the clip's length; the picture is carried untouched and the result carries the mix's measured account", t_mix, _s_mix),
    ("master", "master a clip's soundtrack to a named loudness for posting: its integrated loudness is measured (BS.1770), one linear gain takes it to --target LUFS with the true peak held under --ceiling dBTP, and the delivered file is re-measured — the result carries the loudness, true peak and loudness range before and after, the gain applied, and the miss against the target; the picture is carried untouched", t_master, _s_master),
    ("continuity", "read a clip's internal continuity: the scene cuts, blends and palette shifts inside it, each with its time, and the palette of each scene", t_continuity, _s_continuity),
    ("colourmatch", "bring a clip's scenes onto one colour footing: each scene is matched to a reference clip or frame — or to the clip's own first scene — by a per-channel gain and offset computed from the scenes' measured palettes, and the result carries each scene's palette and its distance to the footing, before and after, read off the delivered file", t_colourmatch, _s_colourmatch),
    ("sigscan", "count a colour signature in every frame of a clip: the per-frame counts, the frames it is present in, the highest count in any frame, and whether the clip is clean of it", t_sigscan, _s_sigscan),
    ("caption", "write a caption, or timed captions, over a clip; --sidecar exports the same cue list as .srt/.vtt beside it", t_caption, _s_caption),
    ("title", "an animated title card from one line of text: the type reveals letter by letter, opens its tracking, or slides into place, its progress run through a named easing curve, then holds; the content (words, colours, font) is the caller's", t_title, _s_title),
    ("sbs", "two clips side by side (or stacked), with labels", t_sbs, _s_sbs),
    ("wipe", "before/after slider: a line sweeps across and reveals the second clip", t_wipe, _s_wipe),
    ("pip", "a small clip in a corner of a big one", t_pip, _s_pip),
    ("crop", "cut a clip to a box", t_crop, _s_crop),
    ("zoom", "animated zoom and pan from one box to another, travelling a named easing curve", t_zoom, _s_zoom),
    ("fit", "scale a clip to an exact size with bars, a crop or a blurred fill", t_fit, _s_fit),
    ("frames", "save still frames from a clip as PNG", t_frames, _s_frames),
    ("seqextract", "save the frames at given indexes as PNG, counted by decoding the stream in order — safe on joined files, where a frame-counting filter's counter restarts at a mid-stream parameter change", t_seqextract, _s_seqextract),
    ("export", "a copy sized for posting (x or gif), checked against that target's limits", t_export, _s_export),
]


def _epilog() -> str:
    out = ["tools:"] + [f"    {n:9} {h}" for n, h, _r, _s in TOOLS]
    out.append("\nClips are written as H.264 MP4; a source's audio is carried through, never silently dropped (a silent source is reported as silent). ffmpeg must be installed (it is optional; set DD_FFMPEG if it is not on PATH).")
    out.append("Every tool takes --json for machine-readable output. Run `dd clip TOOL --help` for its options.")
    return "\n".join(out)


def add_parser(sub) -> None:
    p = sub.add_parser("clip", help="video clip tools: trim, join, caption, wipe, export (needs ffmpeg)",
                       description="Video clip tools (ffmpeg).", epilog=_epilog(), formatter_class=argparse.RawDescriptionHelpFormatter)
    csub = p.add_subparsers(dest="tool", metavar="TOOL", title=None)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print the result as JSON")
    for name, help_, run, setup in TOOLS:
        s = csub.add_parser(name, description=help_[0].upper() + help_[1:] + ".", parents=[common])
        setup(s)
        s.set_defaults(clip_run=run)
    p.set_defaults(fn=_main)


def _main(args) -> int:
    run = getattr(args, "clip_run", None)
    if run is None:
        print(_epilog())
        return 0
    return run_tool(args, run, missing={NeedsFFmpeg: "needs_ffmpeg"}, bad=(ClipError,))
