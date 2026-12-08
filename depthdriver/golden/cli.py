"""``dd golden``: the golden live runs — capture them on the reference
PC, print the archive, or check practice mode against it.

A local tool. `--capture` is the one mode that touches real machinery
(ComfyUI and Godot on this machine) and is meant for the reference PC,
run through the laptop queue like every live job; it writes the
archive into the working tree, where the capture is reviewed and
committed like any other change. `--check` runs anywhere (CI does, as
a unit test): it replays the flows in practice mode and compares
shapes. Exit codes in the sizes idiom: 0 = fine, 1 = drift found,
2 = usage trouble or a machine that cannot run the flows.
See docs/GOLDEN.md for the design.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from . import report as report_mod
from . import runner, store as store_mod, suite


def cmd_golden(a) -> int:
    if a.list_:
        for flow in suite.FLOWS:
            print(f"  {suite.describe(flow)}")
        print(f"  archive: {store_mod.archive_path()}")
        return 0
    if a.capture:
        from depthdriver.config.host import load_host

        host = load_host()
        if a.godot:
            host = {**host, "godot": {**(host.get("godot") or {}), "path": a.godot}}
        try:
            with tempfile.TemporaryDirectory(prefix="dd-golden-",
                                             ignore_cleanup_errors=True) as tmp:
                doc = runner.run_capture(Path(tmp), host=host,
                                         wait_s=0 if a.no_wait else a.wait)
        except runner.GoldenError as exc:
            print(f"golden: {exc}")
            return 2
        out = Path(a.out) if a.out else store_mod.archive_path()
        try:
            store_mod.record(doc, out)
        except ValueError as exc:
            print(f"golden: {exc}")
            return 2
        print(f"Golden capture written: {out}")
        print(report_mod.render_archive(doc))
        return 0
    try:
        doc = store_mod.load()
    except ValueError as exc:
        print(f"golden: {exc}")
        return 2
    if doc is None:
        print("No golden archive has been committed yet — capture one on the "
              "reference PC (`dd golden --capture`) and commit the archive.")
        return 2
    if a.report:
        print(report_mod.render_archive(doc))
        return 0
    # --check (also the bare command's default once an archive exists)
    try:
        with tempfile.TemporaryDirectory(prefix="dd-golden-",
                                         ignore_cleanup_errors=True) as tmp:
            problems = runner.run_check(Path(tmp), doc)
    except runner.GoldenError as exc:
        print(f"golden: {exc}")
        return 2
    print(report_mod.render_check(problems))
    return 1 if problems else 0


def add_parser(sub) -> None:
    s = sub.add_parser("golden", help="golden live runs: capture the fixed flows live on the reference PC into the checked-in archive, print it, or check practice mode's shapes against it")
    s.add_argument("--list", dest="list_", action="store_true",
                   help="list the golden flows and the archive's path; run nothing")
    s.add_argument("--report", action="store_true",
                   help="print the committed archive; run nothing")
    s.add_argument("--check", action="store_true",
                   help="replay the flows in practice mode and compare their shapes to the archive (the default when an archive exists)")
    s.add_argument("--capture", action="store_true",
                   help="run the flows LIVE on this machine (real ComfyUI and Godot) and write the archive — the reference PC's act, run through the laptop queue")
    s.add_argument("--out", help="write a capture to this path instead of the archive's own")
    s.add_argument("--godot", help="Godot binary for the capture, overriding the host file's [godot] path")
    s.add_argument("--wait", type=float, default=900, help="seconds to wait for a busy ComfyUI queue before refusing a capture (default 900)")
    s.add_argument("--no-wait", action="store_true", help="do not wait for a busy ComfyUI queue")
    s.set_defaults(fn=cmd_golden)
