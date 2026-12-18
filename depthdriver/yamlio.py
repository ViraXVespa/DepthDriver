"""YAML in and out. PyYAML is the one hard dependency besides Pillow."""
from __future__ import annotations

import codecs
import copy
import re
from pathlib import Path

try:
    import yaml
except ImportError as exc:  # pragma: no cover - the message is the point
    raise SystemExit("DepthDriver needs PyYAML: pip install -r requirements.txt") from exc


def _decode(raw: bytes) -> str:
    """File bytes to text, honouring a leading byte-order mark.

    These files are the user's own, and the ordinary Windows tools they get
    edited with (PowerShell's Out-File, older Notepad) write a BOM by
    default — UTF-16 included (issue #1855). Only a mark at the very start
    is a signature; a mark anywhere else is content and decodes as itself.
    Unmarked bytes are UTF-8 (utf-8-sig also lifts a UTF-8 mark); bytes no
    reading fits raise UnicodeDecodeError, which callers report in plain
    words — never a silent guess at some other encoding."""
    if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return raw.decode("utf-32")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


class _Loader(yaml.SafeLoader):
    """SafeLoader with the YAML 1.2 boolean set: only true/false.

    PyYAML resolves the YAML 1.1 words — yes, no, on, off — as booleans.
    DepthDriver's catalogs are authored with ids, and the documented
    option id is `yes` (design/dialogue-choices.md); under the 1.1 set
    that id loads as a bool and the schemas refuse it with no word as
    to why (issue #1902). Under this loader the 1.1 words load as the
    strings the author wrote, in id positions and everywhere else a
    catalog is read, while true/false — a boolean meant as a boolean —
    still load as booleans.
    """


# The subclass gets its own resolver table: SafeLoader's is filtered of
# every boolean entry, then the one true/false resolver is added back.
_Loader.yaml_implicit_resolvers = copy.deepcopy(yaml.SafeLoader.yaml_implicit_resolvers)
for _first in list(_Loader.yaml_implicit_resolvers):
    _Loader.yaml_implicit_resolvers[_first] = [
        (tag, regexp) for tag, regexp in _Loader.yaml_implicit_resolvers[_first]
        if tag != "tag:yaml.org,2002:bool"
    ]
_Loader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"),
)


def load(path: Path) -> object:
    return yaml.load(_decode(path.read_bytes()), Loader=_Loader)


def dumps(doc: object) -> str:
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=140)
