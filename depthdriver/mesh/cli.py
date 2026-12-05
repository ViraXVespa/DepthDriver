"""``dd mesh <tool>``: checks on 3D model files. Same conventions as ``dd img`` (``--json``; exit 1 = the check failed,
2 = a bad file, 3 = a needed program is missing)."""
from __future__ import annotations

import argparse

from depthdriver.cli.runner import run_tool

from . import glb


def t_check(a):
    rep = glb.check(a.glb, up=a.up, bands=a.bands, min_span=a.min_span, min_verts=a.min_verts, min_share=a.min_share)
    if not rep["ok"]:
        rep["fail"] = True
    return rep


def _s_check(p):
    p.add_argument("glb", help="a binary glTF (.glb) file")
    p.add_argument("--up", default="y", choices=["x", "y", "z"], help="the height axis (glTF says y; default y)")
    p.add_argument("--bands", type=int, default=10, help="cut the height into this many bands; an empty one is a gap (default 10)")
    p.add_argument("--min-span", type=float, default=0.0, help="the least height in model units (default 0: not checked)")
    p.add_argument("--min-verts", type=int, default=1, help="the fewest vertices (default 1)")
    p.add_argument("--min-share", type=float, default=0.6, help="the share of vertices the biggest piece must hold (default 0.6)")


TOOLS = [("check", "decide whether a .glb mesh is one body: no gaps, big enough, not fragmented", t_check, _s_check)]


def _epilog() -> str:
    out = ["tools:"] + [f"    {n:8} {h}" for n, h, _r, _s in TOOLS]
    out.append("\nEvery tool takes --json for machine-readable output. A pass means the model can go on; it is not a look approval.")
    return "\n".join(out)


def add_parser(sub) -> None:
    p = sub.add_parser("mesh", help="3D model checks (dd mesh --help)", description="Checks on 3D model files (no 3D program needed).",
                       epilog=_epilog(), formatter_class=argparse.RawDescriptionHelpFormatter)
    msub = p.add_subparsers(dest="tool", metavar="TOOL", title=None)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print the result as JSON")
    for name, help_, run, setup in TOOLS:
        s = msub.add_parser(name, description=help_[0].upper() + help_[1:] + ".", parents=[common])
        setup(s)
        s.set_defaults(mesh_run=run)
    p.set_defaults(fn=_main)


def _main(args) -> int:
    run = getattr(args, "mesh_run", None)
    if run is None:
        print(_epilog())
        return 0
    return run_tool(args, run)
