"""The typesetter's CJK face: an optional download (issue #3197).

The standing face (Pillow's embedded default) holds no CJK
glyphs, so a lettering row's CJK characters stand refused by
name under issue #3080's form — unless this machine has taken
the optional download: Noto Sans Mono CJK SC, the monospace
CJK face from the Noto project's own distribution, fetched by
`dd style fetch-face` into the machine's DepthDriver asset
home beside the host file (never in a repo — machine paths
and downloaded assets are this machine's, like the bench,
sizes and smoke stores that stand beside the host file in
the same idiom). The face is the Noto project's, licensed
under the SIL Open Font License 1.1; the licence text is
placed beside the face by the download act, and the credit
stands in docs/credits.md.

The download's identity is pinned here: the source URL, the
byte size and the SHA-256 of the verified fetch (issue
#3197's fetch act, read from the file itself). A download
that does not match the pin is not the face and is not kept.
The download is an explicit act, never a render-time one:
where the face does not stand, the typesetter resolves no
system font in its place and the row refuses by name.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from depthdriver import __version__
from depthdriver.config.host import host_path

FACE_NAME = "Noto Sans Mono CJK SC"
FACE_FILE = "NotoSansMonoCJKsc-Regular.otf"
FACE_URL = ("https://raw.githubusercontent.com/notofonts/noto-cjk"
            "/main/Sans/Mono/NotoSansMonoCJKsc-Regular.otf")
FACE_SIZE = 16_393_784
FACE_SHA256 = ("ec04cc376b34887cedbdf84074e2e226ed2761eeabdcb"
               "9173fc1dd7bfd153ef7")
LICENCE_FILE = "OFL-1.1.txt"
LICENCE_URL = ("https://raw.githubusercontent.com/notofonts/noto-cjk"
               "/main/Sans/LICENSE")


def face_path(env: dict | None = None) -> Path:
    """Where the downloaded face stands on this machine:
    DD_CJK_FACE_FILE where set, else a fonts folder beside
    the host file, in the DD_BENCH_FILE idiom."""
    env = os.environ if env is None else env
    if env.get("DD_CJK_FACE_FILE"):
        return Path(env["DD_CJK_FACE_FILE"]).expanduser()
    return host_path(env).parent / "fonts" / FACE_FILE


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def face_standing(env: dict | None = None) -> dict:
    """The face's standing on this machine, read from the file
    itself: {path, stands, verified} — verified is the file's
    SHA-256 standing against the pin, so a hand-placed file
    that is not the pinned face reads as standing unverified,
    never as the face."""
    path = face_path(env)
    out = {"path": str(path), "stands": path.is_file(),
           "verified": False}
    if out["stands"]:
        out["verified"] = _sha256(path) == FACE_SHA256
    return out


def fetch_face(env: dict | None = None, opener=urlopen,
               url: str = FACE_URL, size: int = FACE_SIZE,
               sha256: str = FACE_SHA256,
               licence_url: str = LICENCE_URL,
               say=print) -> Path:
    """The download act: fetch the pinned face into its home.

    A face already standing verified is left as it stands. A
    file standing at the home that is not the pinned face is
    named and never silently overwritten. The download lands
    on a .part file first and is placed only when its size
    and SHA-256 both match the pin, in `dd setup`'s download
    discipline; the licence text is then fetched from the
    same distribution and placed beside the face — where
    that fetch fails the face stands, and the failure is
    said in the open, not silently dropped.
    """
    standing = face_standing(env)
    dest = Path(standing["path"])
    if standing["verified"]:
        say(f"the CJK face already stands downloaded and verified "
            f"at {dest}")
        return dest
    if standing["stands"]:
        raise URLError(
            f"a file stands at {dest} but it is not the pinned face "
            f"(its SHA-256 is not the recorded {sha256[:12]}…) — "
            f"it was not overwritten; move it aside and re-run to "
            f"download the face")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = Request(url, headers={"User-Agent": f"DepthDriver/{__version__}"})
    try:
        with opener(req, timeout=120) as resp, open(part, "wb") as fh:
            shutil.copyfileobj(resp, fh, length=1024 * 1024)
    except Exception:
        part.unlink(missing_ok=True)
        raise
    got_size = part.stat().st_size
    if got_size != size or _sha256(part) != sha256:
        part.unlink(missing_ok=True)
        raise URLError(
            f"the download from {url} is not the pinned face "
            f"({got_size} bytes, SHA-256 not matching the recorded "
            f"pin) — it was not kept")
    part.replace(dest)
    say(f"downloaded {FACE_NAME} ({size} bytes, SHA-256 verified) "
        f"to {dest}")
    licence = dest.parent / LICENCE_FILE
    try:
        req = Request(licence_url,
                      headers={"User-Agent": f"DepthDriver/{__version__}"})
        with opener(req, timeout=60) as resp, \
                open(licence, "wb") as fh:
            shutil.copyfileobj(resp, fh, length=1024 * 1024)
        say(f"its licence (SIL Open Font License 1.1) stands beside "
            f"it at {licence}")
    except Exception as exc:
        say(f"the face stands, but its licence text could not be "
            f"fetched from {licence_url} ({exc}) — it stands in the "
            f"source distribution and is named in docs/credits.md")
    return dest
