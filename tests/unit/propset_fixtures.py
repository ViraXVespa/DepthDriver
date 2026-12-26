"""The prop-set gate's drawn fixtures (issue #1107): the pieces in
the shapes of a real production set the gate was built for (a gold
spiked ball, a steel chain coil, a wooden handle with a magenta
end-cap), drawn fresh here at the same palette and proportions, so
the numbers in test_propset are this family's own."""
import math

from PIL import Image, ImageDraw

GOLD = (240, 138, 12)
GOLD_HI = (255, 181, 46)
STEEL = (155, 160, 172)
STEEL_D = (108, 113, 125)
WOOD = (104, 66, 40)
WOOD_D = (72, 44, 24)
MAG = (206, 42, 148)

# The declared stations are this test's own composite geometry (the
# row the `assembled` helper builds: ball, chain, handle left to
# right, their colour-claimed centroids at 0.14 / 0.58 / 0.92 of the
# whole's width).
SPEC = {"pieces": [
    {"name": "ball", "colour": GOLD, "area_share": 0.40, "station": 0.14},
    {"name": "chain", "colour": STEEL, "area_share": 0.23, "station": 0.58},
    {"name": "handle", "colour": WOOD, "accent": MAG, "accent_min": 0.05,
     "area_share": 0.37, "station": 0.92},
]}


def _up(im, k=5):
    return im.resize((im.width * k, im.height * k), Image.NEAREST)


def draw_ball(colour=GOLD, hi=GOLD_HI):
    im = Image.new("RGBA", (15, 15), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = cy = 7
    r = 5
    for a in range(0, 360, 45):
        x1 = cx + (r - 1) * math.cos(math.radians(a))
        y1 = cy + (r - 1) * math.sin(math.radians(a))
        x2 = cx + (r + 2) * math.cos(math.radians(a))
        y2 = cy + (r + 2) * math.sin(math.radians(a))
        d.line([x1, y1, x2, y2], fill=colour + (255,), width=2)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=colour + (255,))
    d.ellipse([cx - r, cy - r, cx + 1, cy + 1], fill=hi + (255,))
    return _up(im)


def draw_chain(colour=STEEL, dark=STEEL_D, scale=1):
    im = Image.new("RGBA", (22 * scale, 12 * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    links = [(2, 6), (7, 7), (12, 6), (17, 7), (4, 3), (10, 4), (16, 3)]
    for i, (x, y) in enumerate(links):
        x, y = x * scale, y * scale
        c = (colour if i % 2 == 0 else dark) + (255,)
        d.ellipse([x, y, x + 5 * scale, y + 3 * scale], outline=c,
                  width=max(1, scale))
    return _up(im)


def draw_handle(cap=True):
    im = Image.new("RGBA", (8, 50), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([3, 6, 4, 49], fill=WOOD_D + (255,))
    d.rectangle([3, 6, 3, 49], fill=WOOD + (255,))
    if cap:
        d.rectangle([2, 0, 5, 6], fill=MAG + (255,))
    return _up(im)


def clean_set():
    return [draw_ball(), draw_chain(), draw_handle()]


def assembled(pieces, order=(0, 1, 2)):
    """The whole: the pieces in a row, in the given order."""
    gap = 20
    w = sum(pieces[i].width for i in order) + gap * (len(order) - 1)
    h = max(pieces[i].height for i in order)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x = 0
    for i in order:
        out.alpha_composite(pieces[i], (x, h - pieces[i].height))
        x += pieces[i].width + gap
    return out


# The declared stations for the column the `assembled_vertical`
# helper builds: ball, chain, handle top to bottom, their
# colour-claimed centroids at 0.08 / 0.31 / 0.68 of the whole's
# height. The area shares are the split set's own, unchanged.
VSPEC = {"pieces": [
    {"name": "ball", "colour": GOLD, "area_share": 0.40, "station": 0.08},
    {"name": "chain", "colour": STEEL, "area_share": 0.23, "station": 0.31},
    {"name": "handle", "colour": WOOD, "accent": MAG, "accent_min": 0.05,
     "area_share": 0.37, "station": 0.68},
]}


def assembled_vertical(pieces, order=(0, 1, 2)):
    """The whole, stood up: the pieces in a column, in the given order."""
    gap = 20
    w = max(pieces[i].width for i in order)
    h = sum(pieces[i].height for i in order) + gap * (len(order) - 1)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y = 0
    for i in order:
        out.alpha_composite(pieces[i], (0, y))
        y += pieces[i].height + gap
    return out
