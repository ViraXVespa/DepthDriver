"""The testbed sample's art, drawn by the setup step.

The repo's rule is that pictures live in docs/media/ or demo/files/
— sample art for a test fixture is neither, so the testbed ships
no picture files: `dd godot testbed` draws these simple shapes
itself when it places the sample (they are generated files in the
placed copy, hashed into the manifest like everything else).
Each picture is a 128×128 transparent canvas with one flat shape,
so layer ordering and variant swaps are visible at a glance.
"""
from __future__ import annotations

import io

from PIL import Image, ImageDraw

_SIZE = 128


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _blank() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGBA", (_SIZE, _SIZE), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def _hero() -> bytes:
    img, d = _blank()
    d.ellipse([46, 14, 82, 50], fill=(238, 195, 154, 255))             # head
    d.ellipse([56, 30, 62, 36], fill=(40, 32, 28, 255))                # eye
    d.ellipse([66, 30, 72, 36], fill=(40, 32, 28, 255))                # eye
    d.rounded_rectangle([44, 50, 84, 102], 8, fill=(58, 92, 160, 255))  # tunic
    d.rectangle([46, 102, 60, 118], fill=(70, 58, 44, 255))            # leg
    d.rectangle([68, 102, 82, 118], fill=(70, 58, 44, 255))            # leg
    d.rectangle([44, 116, 62, 124], fill=(30, 26, 24, 255))            # boot
    d.rectangle([66, 116, 84, 124], fill=(30, 26, 24, 255))            # boot
    return _png(img)


def _cape() -> bytes:
    img, d = _blank()
    d.polygon([(50, 48), (78, 48), (92, 124), (36, 124)], fill=(168, 40, 44, 255))
    return _png(img)


def _hair(colour: tuple[int, int, int, int]) -> bytes:
    img, d = _blank()
    d.pieslice([42, 8, 86, 54], 180, 360, fill=colour)
    d.rectangle([42, 28, 52, 62], fill=colour)
    d.rectangle([76, 28, 86, 62], fill=colour)
    return _png(img)


def _cap() -> bytes:
    img, d = _blank()
    d.pieslice([44, 10, 84, 46], 180, 360, fill=(44, 140, 84, 255))
    d.rectangle([38, 26, 90, 33], fill=(34, 110, 66, 255))
    return _png(img)


def _hood() -> bytes:
    img, d = _blank()
    d.pieslice([38, 4, 90, 62], 180, 360, fill=(110, 84, 150, 255))
    d.rectangle([38, 30, 48, 66], fill=(110, 84, 150, 255))
    d.rectangle([80, 30, 90, 66], fill=(110, 84, 150, 255))
    return _png(img)


def _slime() -> bytes:
    img, d = _blank()
    d.ellipse([24, 52, 104, 118], fill=(84, 178, 84, 255))
    d.ellipse([34, 40, 94, 100], fill=(96, 190, 96, 255))
    d.ellipse([50, 66, 58, 76], fill=(24, 40, 24, 255))
    d.ellipse([70, 66, 78, 76], fill=(24, 40, 24, 255))
    return _png(img)


def png_bytes() -> dict[str, bytes]:
    """The sample art as {testbed-relative path: PNG bytes}."""
    return {
        "sample/art/character/sample-hero/front.png": _hero(),
        "sample/art/customization/red-cape/layer-cape.png": _cape(),
        "sample/art/customization/red-hair/layer-hair.png": _hair((196, 44, 36, 255)),
        "sample/art/customization/blue-hair/layer-hair.png": _hair((52, 92, 196, 255)),
        "sample/art/customization/cap/layer-hat.png": _cap(),
        "sample/art/customization/hood/layer-hat.png": _hood(),
        "sample/art/enemy/sample-slime/front.png": _slime(),
    }
