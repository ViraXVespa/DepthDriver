"""The guidecheck tests' synthetic picture family: the figure, the
plate and the circle builders the tests in test_guidecheck draw and
verify against."""
from PIL import Image, ImageDraw


def _figure(size=128, limb_dy=0, shift=(0, 0)):
    """A simple figure silhouette on transparency: head, torso, two legs,
    and one arm (the 'limb' the failure case displaces)."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ox, oy = shift
    d.ellipse([54 + ox, 8 + oy, 74 + ox, 28 + oy], fill=(200, 160, 120, 255))          # head
    d.rectangle([48 + ox, 28 + oy, 80 + ox, 84 + oy], fill=(200, 160, 120, 255))        # torso
    d.rectangle([50 + ox, 84 + oy, 60 + ox, 120 + oy], fill=(200, 160, 120, 255))       # leg
    d.rectangle([68 + ox, 84 + oy, 78 + ox, 120 + oy], fill=(200, 160, 120, 255))       # leg
    d.rectangle([80 + ox, 32 + limb_dy + oy, 124 + ox, 46 + limb_dy + oy],
                fill=(200, 160, 120, 255))                                             # arm
    return im


def _plate(size=200, bg=(200, 60, 140), corner=None):
    """A block figure on an opaque plate; `corner` shades the
    corner patch away from the plate's colour."""
    im = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(im)
    d.rectangle([70, 40, 130, 180], fill=(30, 24, 36))
    if corner is not None:
        d.rectangle([0, 0, 2, 2], fill=corner)
    return im


def _circle(size, box):
    """A filled circle on transparency, at the given canvas and box."""
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse(box, fill=(200, 160, 120, 255))
    return im
