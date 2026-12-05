"""YAML in and out. PyYAML is the one hard dependency besides Pillow."""
from __future__ import annotations

from pathlib import Path

try:
    import yaml
except ImportError as exc:  # pragma: no cover - the message is the point
    raise SystemExit("DepthDriver needs PyYAML: pip install -r requirements.txt") from exc


def load(path: Path) -> object:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def dumps(doc: object) -> str:
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=140)
