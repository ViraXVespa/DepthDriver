"""The style terrain's command surface: `dd style fetch-face`,
the typesetter's optional CJK face download (issue #3197).

The face is an optional download, fetched on this stated act
and never at render time: where it does not stand, a lettering
row's CJK characters refuse by name under issue #3080's form.
The act reports the face's standing and, where it is absent,
downloads the pinned face from the Noto project's own
distribution into the machine's asset home beside the host
file, verified against the recorded SHA-256 (style/cjk_face.py
carries the record and the act's hand).
"""
from __future__ import annotations

from urllib.error import URLError

from depthdriver.style import cjk_face


def _cmd_fetch_face(a) -> int:
    standing = cjk_face.face_standing()
    if standing["verified"]:
        print(f"the CJK face ({cjk_face.FACE_NAME}) already stands "
              f"downloaded and verified at {standing['path']}")
        return 0
    if standing["stands"]:
        print(f"a file stands at {standing['path']} but it is not "
              f"the pinned face (its SHA-256 does not match the "
              f"recorded pin) — it was not overwritten; move it "
              f"aside and re-run to download the face")
        return 1
    print(f"the CJK face ({cjk_face.FACE_NAME}) is not downloaded "
          f"on this machine; without it, a lettering row's CJK "
          f"characters refuse by name")
    try:
        cjk_face.fetch_face()
    except (URLError, OSError) as exc:
        print(f"dd style fetch-face: {exc}")
        return 1
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser(
        "style", help="style terrain: the typesetter's optional "
                      "CJK face download")
    inner = p.add_subparsers(dest="style_cmd", required=True)
    s = inner.add_parser(
        "fetch-face",
        help="download the typesetter's optional CJK face "
             "(Noto Sans Mono CJK SC) into this machine's asset "
             "home, verified against its recorded pin")
    s.set_defaults(fn=_cmd_fetch_face)
