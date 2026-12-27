"""Preview runs: film a changed subject inside a copy of the game.

The studio's Preview (v1) composes a before/after sheet. A preview
run goes one step further: it packs the changed resources into a
SEPARATE COPY of the game, runs that copy, and captures video of
the changed subject in the game — so the change can be watched
moving in the engine before it is approved into the real one.

The game's real tree is never written to. The copy is a plain
folder copy of the game (leaving out .git, .godot and the wip
scratch, none of which a run needs), made in a temp folder and
deleted afterwards whatever happens. Inside the copy, and only
there:

- the subject is re-exported (hard-dirty flags are bypassed in
  the copy — a preview exists to look at work in progress — and
  the bypass is said out loud in the log);
- the data export is refreshed, so the testbed's loader reads a
  consistent export;
- the changed picture is laid in as the subject's art for its
  view, in the layout the testbed reads
  (<art>/<type>/<id>/<view>.png);
- the Godot testbed is delivered into the copy by its own setup
  step — a copy whose testbed was changed by hand is refused in
  plain words, like everywhere else that step runs.

The run itself is the testbed's preview stage
(res://dd_testbed/preview_stage.tscn) under Godot's movie writer
(--write-movie, fixed fps, a fixed frame count). Movie writing
needs a real display — Godot's headless driver has no textures to
film — so the run is NOT headless: on a desktop it opens the game
window for the length of the film, and on a Linux box with no
display it uses xvfb-run when that is installed. The captured AVI
is converted to the H.264 MP4 the studio plays (the clip tools'
ffmpeg); without ffmpeg the run refuses in the clip tools' own
words.

Godot is found from the host file ``[godot] path``, then PATH and
the usual install folders (setup.discovery._godot), the way Blender is.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FPS = 30
FRAMES = 150  # five seconds at FPS
ART_FOLDER = "dd_preview_art"
SCENE = "res://dd_testbed/preview_stage.tscn"


class PreviewRunError(ValueError):
    pass


def godot_bin(host: dict | None = None) -> Path:
    from depthdriver.setup.discovery import _godot
    from depthdriver.config.host import load_host

    host = host if host is not None else load_host()
    found = _godot(str((host.get("godot") or {}).get("path") or ""))
    if not found:
        raise PreviewRunError("Godot is not set up: set [godot] path in the host file (dd host), "
                              "or put godot on PATH — a preview run needs Godot 4 to run the copy")
    return Path(found)


def _run(args: list[str], what: str, timeout: int) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise PreviewRunError(f"{what} took too long and was stopped (over {timeout} seconds)") from None
    except OSError as exc:
        raise PreviewRunError(f"{what} could not start: {exc}") from None
    return proc


def _tail(proc: subprocess.CompletedProcess, limit: int = 800) -> str:
    text = (proc.stderr or proc.stdout or "").strip()
    return text[-limit:] if text else "no message"


def _film_command(godot: Path, copy: Path, avi: Path, export_res: str, subject_id: str,
                  view: str) -> list[str]:
    cmd = [str(godot), "--path", str(copy), "--write-movie", str(avi),
           "--fixed-fps", str(FPS), "--quit-after", str(FRAMES), SCENE, "--",
           "--dd-export", export_res, "--dd-art", f"res://{ART_FOLDER}",
           "--dd-subject", subject_id, "--dd-view", view, "--dd-frames", str(FRAMES)]
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
        # No display to open a window on: give Godot a virtual one.
        return ["xvfb-run", "-a", *cmd]
    return cmd


def run_preview(game_root: Path, subject_id: str, changed_picture: Path, view: str, dest: Path,
                *, host: dict | None = None, note=lambda msg: None) -> dict:
    """Film `subject_id` showing `changed_picture` for its `view`, inside a
    disposable copy of the game at `game_root`. Writes the MP4 to `dest` and
    returns facts about the film. Raises PreviewRunError in plain words;
    on any failure the copy is gone and nothing is left behind but `dest`
    unwritten."""
    from PIL import Image

    from depthdriver import clip
    from depthdriver.clip import edit as clip_edit
    from depthdriver.config.load import load_game
    from depthdriver.core.store import Layout, Store
    from depthdriver.data import write_data_export
    from depthdriver.godot import deliver

    game_root = Path(game_root)
    changed_picture = Path(changed_picture)
    if not (game_root / "project.godot").is_file():
        raise PreviewRunError(f"{game_root} has no project.godot — a preview run runs the game, "
                              "so the game's folder has to be a Godot project")
    if not changed_picture.is_file():
        raise PreviewRunError(f"the changed picture is gone ({changed_picture.name}) — make it again, then preview")
    godot = godot_bin(host)
    game = load_game(game_root)
    if game.problems:
        raise PreviewRunError("the game does not load: " + "; ".join(game.problems))
    skip = {game_root / ".git", game_root / ".godot", game.wip}

    def ignore(folder: str, names: list[str]) -> list[str]:
        return [n for n in names if Path(folder) / n in skip]

    tmp = Path(tempfile.mkdtemp(prefix="dd-preview-"))
    store: Store | None = None
    try:
        copy = tmp / "game"
        note("copying the game (its real files are never touched)")
        shutil.copytree(game_root, copy, ignore=ignore)
        copy_game = load_game(copy)
        if copy_game.problems:
            raise PreviewRunError("the copy of the game does not load: " + "; ".join(copy_game.problems))
        store = Store(copy_game, Layout.real(copy_game))
        if not store.exists(subject_id):
            raise PreviewRunError(f"{subject_id} is not in the game's subjects")
        doc = store.load(subject_id)
        if doc["dirty"]["hard"]:
            note("the subject still has redo flags — the copy is exported anyway, "
                 "so the film shows the work as it stands: " + ", ".join(doc["dirty"]["hard"]))
        store.export(subject_id, None, bypass_hard=True)
        write_data_export(store)
        art_dest = copy / ART_FOLDER / doc["type"] / subject_id / f"{view}.png"
        art_dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with Image.open(changed_picture) as im:
                im.convert("RGBA").save(art_dest)
        except (OSError, ValueError):
            raise PreviewRunError(f"{changed_picture.name} is not a picture DepthDriver can open") from None
        note(f"packed {subject_id} into the copy with the changed picture as its {view} art")
        report = deliver.deliver(copy)
        if not report["ok"]:
            raise PreviewRunError("the testbed would not go into the copy: "
                                  + "; ".join(report["refused"]))
        store.close()
        store = None
        export_res = "res://" + Path(os.path.relpath(copy_game.export_dir, copy)).as_posix()
        note("importing the copy")
        proc = _run([str(godot), "--headless", "--path", str(copy), "--import"],
                    "importing the copy of the game", timeout=600)
        if proc.returncode != 0:
            raise PreviewRunError("Godot could not import the copy of the game: " + _tail(proc))
        note("running the copy and filming the changed subject")
        avi = tmp / "preview.avi"
        proc = _run(_film_command(godot, copy, avi, export_res, subject_id, view),
                    "running the copy of the game", timeout=900)
        problems = [line.split("PREVIEW PROBLEM:", 1)[1].strip()
                    for line in proc.stdout.splitlines() if "PREVIEW PROBLEM:" in line]
        if problems:
            raise PreviewRunError("the preview stage could not show the change: " + "; ".join(problems))
        if proc.returncode != 0 or "PREVIEW OK" not in proc.stdout:
            raise PreviewRunError("Godot did not finish the preview run: " + _tail(proc))
        if not avi.is_file() or avi.stat().st_size < 10_000:
            raise PreviewRunError("the run finished but no film was captured")
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            clip_edit.trim(avi, 0, 0, dest)
            info = clip_edit.info(dest)
        except (clip.NeedsFFmpeg, clip.ClipError) as exc:
            raise PreviewRunError(str(exc)) from None
        note(f"filmed {info['sec']:.1f} seconds in the copy; the copy is deleted, the game untouched")
        return {"video": dest, "seconds": info["sec"], "width": info["w"], "height": info["h"]}
    finally:
        if store is not None:
            store.close()
        shutil.rmtree(tmp, ignore_errors=True)
