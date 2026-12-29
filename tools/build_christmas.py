"""Draw the Christmas theme's scenes: one SVG per section's header, its twinkling lights apart, and the small pieces.

    python tools/build_christmas.py          writes lightning/ui/static/cosmetics/assets/christmas/scenes/ (needs Playwright
                                             with its Chromium, and Pillow)

The drawings are pictures the phone fetches only while Christmas is worn (static/christmas.css), so no page grows for
anyone else, and saved as WebP: a phone reads them faster than it draws hundreds of SVG shapes on every page. A scene is 390 x 330 with the waterline at y 268; the boat is the page's own, and sails in front.
"""
from __future__ import annotations

import io
import math
import re
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "lightning/ui/static/cosmetics/assets/christmas/scenes"
CHROMIUM = "/opt/pw-browsers/chromium"
WATER = 268
RED, GOLD, GREEN, ICE = "#E5484D", "#FFCF6B", "#4CC593", "#BFE3FF"
SNOW = "#F7FAFF"


def dot(points, colour, width):
    path = "".join(f"M{x:.1f} {y:.1f}h.01" for x, y in points)
    return f'<path d="{path}" stroke="{colour}" stroke-width="{width}" stroke-linecap="round" fill="none"/>' if path else ""


class Lights:
    """Every bulb of a scene: half shine in the scene, the other half in the picture that fades in and out over it."""

    def __init__(self):
        self.bulbs, self.wires = [], []

    def add(self, points, colours=(RED, GOLD, GREEN, GOLD), size=4.2, wire=None):
        if wire:
            self.wires.append(f'<path d="{wire}" fill="none" stroke="#0B1B16" stroke-opacity=".55" stroke-width="1"/>')
        self.bulbs += [(p, colours[i % len(colours)], size, i % 2) for i, p in enumerate(points)]

    def swag(self, x0, y0, x1, y1, sag, count, **kw):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 + sag * 2
        at = lambda t: ((1 - t) ** 2 * x0 + 2 * t * (1 - t) * cx + t * t * x1, (1 - t) ** 2 * y0 + 2 * t * (1 - t) * cy + t * t * y1 + 1.6)
        self.add([at((i + .5) / count) for i in range(count)], wire=f"M{x0} {y0}Q{cx} {cy} {x1} {y1}", **kw)

    def draw(self, half=None, glow=True):
        out = "" if half else "".join(self.wires)
        groups = {}
        for point, colour, size, side in self.bulbs:
            if half is None or side == half:
                groups.setdefault((colour, size), []).append(point)
        for (colour, size), points in groups.items():
            if glow:
                out += f'<g opacity=".28">{dot(points, colour, size * 3.1)}</g>'
            out += dot(points, colour, size) + (dot([(x - size * .12, y - size * .14) for x, y in points], "#fff", size * .34))
        return out


def star(x, y, r, fill="#FFD66E", edge="#fff"):
    points = []
    for i in range(10):
        a, k = math.pi * i / 5 - math.pi / 2, r if i % 2 == 0 else r * .46
        points.append(f"{x + math.cos(a) * k:.1f} {y + math.sin(a) * k:.1f}")
    left = f"M{x} {y}L{points[0]}L{points[1]}ZM{x} {y}L{points[2]}L{points[3]}ZM{x} {y}L{points[4]}L{points[5]}ZM{x} {y}L{points[6]}L{points[7]}ZM{x} {y}L{points[8]}L{points[9]}Z"
    return f'<path d="M{"L".join(points)}Z" fill="{fill}" stroke="{edge}" stroke-width="{r * .07:.2f}" stroke-linejoin="round"/><path d="{left}" fill="#E9A93C" opacity=".65"/>'


def halo(x, y, r, colour="#FFE3A6"):
    return "".join(f'<circle cx="{x}" cy="{y}" r="{r * k:.1f}" fill="{colour}" opacity="{o}"/>' for k, o in ((1, .10), (.72, .13), (.46, .2)))


def stars(seed, top=176, bottom=236, count=18):
    out = {1.6: [], 2.4: []}
    for i in range(count):
        x, y = (seed * 37 + i * 149.3) % 390, top + (seed * 53 + i * 67.7) % (bottom - top)
        out[1.6 if i % 3 else 2.4].append((x, y))
    return "".join(f'<g opacity="{.55 if w < 2 else .85}">{dot(p, "#fff", w)}</g>' for w, p in out.items())


def tree(x, y, s, lights, topper=True):
    """A fir with snow on its boughs; x, y is the foot."""
    def at(px, py):
        return x + px * s, y + py * s
    tiers = [(-104, -66, 23), (-82, -40, 33), (-56, -10, 44)]
    body = '<path d="M-5 0V-12H5V0Z" fill="#6B4326"/>'
    for i, (top, low, half) in reversed(list(enumerate(tiers))):
        body += (f'<path d="M0 {top}C{half * .3:.0f} {top + 16} {half * .7:.0f} {low - 9} {half} {low - 3}Q{half * .75:.0f} {low + 4} {half * .5:.0f} {low}Q{half * .25:.0f} {low + 5} 0 {low + 1}'
                 f'Q{-half * .25:.0f} {low + 5} {-half * .5:.0f} {low}Q{-half * .75:.0f} {low + 4} {-half} {low - 3}C{-half * .7:.0f} {low - 9} {-half * .3:.0f} {top + 16} 0 {top}Z" fill="{("#2C8A62", "#227652", "#1A6345")[i]}"/>'
                 f'<path d="M0 {top}C{-half * .3:.0f} {top + 16} {-half * .7:.0f} {low - 9} {-half} {low - 3}Q{-half * .6:.0f} {low - 4} {-half * .34:.0f} {low - 12}Q{-half * .1:.0f} {top + 22} 0 {top}Z" fill="{SNOW}" opacity=".9"/>'
                 f'<path d="M0 {top}C{half * .3:.0f} {top + 16} {half * .7:.0f} {low - 9} {half} {low - 3}Q{half * .62:.0f} {low - 7} {half * .42:.0f} {low - 13}Q{half * .14:.0f} {top + 16} 0 {top}Z" fill="{SNOW}" opacity=".55"/>')
    lights.add([at(*p) for p in ((3, -84), (-6, -72), (11, -70), (-3, -60), (17, -48), (5, -46), (-13, -44), (-22, -18), (-6, -28), (10, -20), (26, -16), (0, -10))],
               colours=(GOLD, RED, ICE, RED, GOLD, RED), size=max(2.6, 6 * s))
    return f'<g transform="translate({x} {y}) scale({s})">{body}</g>' + (halo(x, y - 106 * s, 30 * s) + star(x, round(y - 106 * s, 1), 12.5 * s) if topper else "")


PALM = ('<path d="M0 0Q-5-46 13-92" fill="none" stroke="{trunk}" stroke-width="7" stroke-linecap="round"/>'
        '<path fill="{leaf}" d="M13-92Q-15-110-37-84-14-95 13-92 34-116 65-90 38-97 13-92 2-122-32-116-6-109 13-92 21-126 52-124 26-113 13-92-13-86-20-62-3-80 13-92 40-84 43-60 32-79 13-92Z"/>'
        '<path fill="none" stroke="#F7FAFF" stroke-opacity=".8" stroke-width="2.4" stroke-linecap="round" d="M-30-90Q-12-104 8-97M20-99Q38-108 56-96M-24-113Q-8-114 6-103M24-112Q34-121 46-121"/>')


def palm(x, y, s, lights, flip=False, leaf="#174A3A", trunk="#5B3A2A", wrap=True):
    k = -s if flip else s
    if wrap:
        points = []
        for i in range(8):  # up the trunk, side to side
            t = (i + .7) / 8.4
            px, py = 2 * t * (1 - t) * -5 + t * t * 13, 2 * t * (1 - t) * -46 + t * t * -92
            points.append((x + (px + (3.4 if i % 2 else -3.4)) * k, y + py * s))
        lights.add(points, colours=(GOLD, RED, GOLD, ICE), size=max(2.4, 4.6 * s))
        lights.add([(x + a * k, y + b * s) for a, b in ((-37, -80), (65, -86), (-20, -58), (43, -56))], colours=(RED, GOLD), size=max(3, 7 * s))
    return f'<g transform="translate({x} {y}) scale({k} {s})">{PALM.format(leaf=leaf, trunk=trunk)}</g>'


def gift(x, y, w, h, box, ribbon):
    m = x + w / 2
    return (f'<rect x="{x}" y="{y - h}" width="{w}" height="{h}" rx="1.5" fill="{box}"/><rect x="{x - 1.2}" y="{y - h}" width="{w + 2.4}" height="{h * .26:.1f}" rx="1.2" fill="{box}"/>'
            f'<rect x="{x - 1.2}" y="{y - h}" width="{w + 2.4}" height="{h * .26:.1f}" rx="1.2" fill="#fff" opacity=".22"/>'
            f'<rect x="{m - w * .08:.1f}" y="{y - h}" width="{w * .16:.1f}" height="{h}" fill="{ribbon}"/>'
            f'<path d="M{m} {y - h}q{-w * .34:.1f} {-h * .1:.1f} {-w * .28:.1f} {-h * .3:.1f}q{w * .22:.1f} {-h * .08:.1f} {w * .28:.1f} {h * .3:.1f}q{w * .06:.1f} {-h * .38:.1f} {w * .28:.1f} {-h * .3:.1f}q{w * .06:.1f} {h * .2:.1f} {-w * .28:.1f} {h * .3:.1f}Z" fill="{ribbon}"/>')


def pile(x, y, s):
    return (gift(x, y, 20 * s, 15 * s, "#C2313B", "#FFD98A") + gift(x + 17 * s, y, 15 * s, 21 * s, "#F3EBDD", "#C2313B")
            + gift(x + 30 * s, y, 18 * s, 12 * s, "#1F7A57", "#FFD98A"))


def windows(points, w=2.6, h=4):
    return f'<path fill="#FFD98A" d="{"".join(f"M{x} {y}h{w}v{h}h-{w}z" for x, y in points)}"/>'


def roof(x, y, w):
    """Snow lying on a flat roof, with a drip or two over the edge."""
    return (f'<path fill="{SNOW}" d="M{x - 1.2} {y + 1.5}Q{x - 1} {y - 2.8} {x + 3} {y - 2.6}H{x + w - 3}Q{x + w + 1} {y - 2.8} {x + w + 1.2} {y + 1.5}'
            f'Q{x + w * .86:.1f} {y + 4.6} {x + w * .72:.1f} {y + 1.4}Q{x + w * .5:.1f} {y + .6} {x + w * .4:.1f} {y + 3.2}Q{x + w * .24:.1f} {y + 4.4} {x + w * .18:.1f} {y + 1.4}Z"/>')


def block(x, w, h, fill, cols, rows, base=WATER, skip=2):
    y = base - h
    lit = [(round(x + 4 + c * (w - 8) / max(1, cols - 1) - (1.3 if cols > 1 else -w / 2 + 5), 1), round(y + 8 + r * 8.5, 1))
           for r in range(rows) for c in range(cols) if (r * 3 + c * 5 + int(x)) % skip == 0]
    return f'<path d="M{x} {base}V{y}h{w}V{base}Z" fill="{fill}"/>' + windows(lit) + roof(x, y, w)


def dome(x, y, r, fill, cap=True, finial="moon"):
    top = y - r * 1.12
    snow = f'<path fill="{SNOW}" d="M{x - r * .86:.1f} {y - r * .5:.1f}C{x - r * .7:.1f} {y - r * .95:.1f} {x - r * .3:.1f} {top - .6:.1f} {x} {top - .8:.1f}C{x + r * .3:.1f} {top - .6:.1f} {x + r * .7:.1f} {y - r * .95:.1f} {x + r * .86:.1f} {y - r * .5:.1f}Q{x + r * .6:.1f} {y - r * .32:.1f} {x + r * .4:.1f} {y - r * .62:.1f}Q{x + r * .1:.1f} {y - r * .3:.1f} {x - r * .16:.1f} {y - r * .6:.1f}Q{x - r * .5:.1f} {y - r * .28:.1f} {x - r * .86:.1f} {y - r * .5:.1f}Z"/>' if cap else ""
    mark = (f'<path d="M{x} {top}v-9M{x - 3} {top - 6}h6" stroke="#FFD98A" stroke-width="1.6" fill="none"/>' if finial == "cross"
            else f'<path d="M{x} {top}v-5" stroke="#FFD98A" stroke-width="1.3"/><path d="M{x + 1.6} {top - 10.4}a3 3 0 1 0 1.4 4.4a2.6 2.6 0 0 1-1.4-4.4Z" fill="#FFD98A"/>')
    return f'<path d="M{x - r} {y}C{x - r * 1.12:.1f} {y - r * .8:.1f} {x - r * .5:.1f} {top:.1f} {x} {top:.1f}C{x + r * .5:.1f} {top:.1f} {x + r * 1.12:.1f} {y - r * .8:.1f} {x + r} {y}Z" fill="{fill}"/>{snow}{mark}'


def minaret(x, h, fill, base=WATER):
    y = base - h
    return (f'<path fill="{fill}" d="M{x - 4} {base}V{y + 26}h8V{base}ZM{x - 6} {y + 26}h12v3h-12zM{x - 3} {y + 26}V{y + 10}h6v16zM{x - 4.6} {y + 10}h9.2v2.4h-9.2zM{x - 3} {y + 10}Q{x - 3.4} {y + 3} {x} {y}Q{x + 3.4} {y + 3} {x + 3} {y + 10}Z"/>'
            f'<path fill="{SNOW}" d="M{x - 6.6} {y + 26.6}q1-2.4 6.6-2.2t6.6 2.2zM{x - 2.6} {y + 7}Q{x - 2.4} {y + 2} {x} {y - .6}Q{x + 2.4} {y + 2} {x + 2.6} {y + 7}Q{x} {y + 4.6} {x - 2.6} {y + 7}Z"/>' + windows([(x - 1.2, y + 33), (x - 1.2, y + 15)], 2.4, 5))


def mosque(x, fill, s=1.0):
    w = 30 * s
    return (minaret(x - w - 6, 74 * s, fill) + minaret(x + w + 6, 74 * s, fill) + f'<path d="M{x - w} {WATER}v{-24 * s:.1f}h{2 * w}V{WATER}Z" fill="{fill}"/>' + roof(x - w, WATER - 24 * s, 2 * w)
            + dome(x, WATER - 24 * s, 17 * s, fill) + windows([(x - w + 7 + i * (2 * w - 14) / 4 - 1.6, WATER - 14 * s) for i in range(5)], 3.2, 7))


def church(x, fill):
    b = WATER
    tower = lambda tx: (f'<path fill="{fill}" d="M{tx - 7} {b}V{b - 56}h14V{b}Z"/>' + roof(tx - 7, b - 56, 14) + dome(tx, b - 57, 6.4, fill, finial="cross")
                        + f'<path d="M{tx - 2.6} {b - 38}v-7a2.6 2.6 0 0 1 5.2 0v7zM{tx - 1.6} {b - 20}v-5a1.6 1.6 0 0 1 3.2 0v5z" fill="#FFD98A"/>')
    return (f'<path fill="{fill}" d="M{x - 20} {b}V{b - 34}h40V{b}Z"/>' + dome(x, b - 34, 13, fill, finial="cross") + tower(x - 24) + tower(x + 24)
            + f'<circle cx="{x}" cy="{b - 25}" r="4" fill="#FFD98A"/><path d="M{x - 4} {b}v-10a4 4 0 0 1 8 0v10z" fill="#FFD98A"/>')


def cairo_tower(x, fill, h=108):
    b = WATER
    return (f'<path fill="{fill}" d="M{x - 6} {b}L{x - 3.6} {b - h + 20}h7.2L{x + 6} {b}ZM{x - 8} {b - h + 20}Q{x - 6} {b - h + 9} {x} {b - h + 9}T{x + 8} {b - h + 20}Z"/><path d="M{x} {b - h + 9}v-20" stroke="{fill}" stroke-width="2"/>'
            f'<path d="M{x - 4.4} {b - h + 32}l9 7m-9.4 4l10 7m-10.6 4l11 7m-11.4 4l12 7" stroke="#FFD98A" stroke-width="1" opacity=".8"/><path d="M{x - 6.4} {b - h + 16.6}h12.8" stroke="#FFD98A" stroke-width="2"/>'
            f'<path fill="{SNOW}" d="M{x - 6} {b - h + 13}Q{x - 4} {b - h + 7.6} {x} {b - h + 7.6}T{x + 6} {b - h + 13}Q{x} {b - h + 10} {x - 6} {b - h + 13}Z"/>')


def pyramid(x, half, h, light, dark, base=WATER, lights=None):
    ridge = x + half * .3
    k = .34  # how far down the snow lies
    out = (f'<path d="M{x - half} {base}L{x} {base - h}L{ridge:.1f} {base}Z" fill="{light}"/><path d="M{ridge:.1f} {base}L{x} {base - h}L{x + half} {base}Z" fill="{dark}"/>'
           f'<path d="M{x} {base - h}L{x - half * k:.1f} {base - h * (1 - k):.1f}l{half * .09:.1f} {-h * .035:.1f}l{half * .1:.1f} {h * .075:.1f}l{half * .1:.1f} {-h * .07:.1f}l{half * .08:.1f} {h * .1:.1f}L{x + half * .3 * k * 1.3:.1f} {base - h * (1 - k * 1.3):.1f}Z" fill="{SNOW}"/>'
           f'<path d="M{x} {base - h}L{x + half * .3 * k * 1.3:.1f} {base - h * (1 - k * 1.3):.1f}l{half * .1:.1f} {-h * .1:.1f}l{half * .07:.1f} {h * .045:.1f}L{x + half * k:.1f} {base - h * (1 - k):.1f}Z" fill="#C9D8EC"/>')
    if lights:
        for row in (.45, .63, .8):  # strings that go round it, like a tree's
            w, y = half * row, base - h * (1 - row)
            lights.swag(round(x - w, 1), round(y, 1), round(x + w * .3, 1), round(y + 5, 1), 3.5 * row, max(3, round(w / 6.5)), size=3.4)
            lights.swag(round(x + w * .3, 1), round(y + 5, 1), round(x + w, 1), round(y, 1), 2, max(1, round(w / 14)), size=3.4)
    return out


def water(top, low):
    return (f'<linearGradient id="w" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{top}"/><stop offset="1" stop-color="{low}"/></linearGradient><path d="M0 {WATER}H390V330H0Z" fill="url(#w)"/>')


def bank(colour=SNOW, shade="#C5D3E8"):
    return (f'<path fill="{shade}" d="M0 {WATER + 3}V{WATER - 7}Q40 {WATER - 13} 92 {WATER - 6}T196 {WATER - 5}T300 {WATER - 7}T390 {WATER - 9}V{WATER + 3}Z"/>'
            f'<path fill="{colour}" d="M0 {WATER}V{WATER - 7}Q40 {WATER - 13} 92 {WATER - 6}T196 {WATER - 5}T300 {WATER - 7}T390 {WATER - 9}V{WATER - 1}Q330 {WATER + 3} 280 {WATER - 1}T170 {WATER}T60 {WATER}T0 {WATER}Z"/>')


def camel(x, y, s, flip=False):
    """Standing, with a red blanket, gifts on its back and a scarf."""
    return (f'<g transform="translate({x} {y}) scale({-s if flip else s} {s})"><path fill="#B9804A" d="M-30-34C-34-46-22-52-14-50C-8-66 8-66 12-50C20-48 26-46 30-50C36-56 36-68 38-76C36-82 42-88 48-86L58-83Q62-80 58-77L49-75C47-62 46-48 38-40C34-36 30-33 27-31L28-14 27 0H22L21-15 17-29H-14L-17-14-16 0H-21L-23-15-26-28Q-30-30-30-34Z"/>'
            '<path fill="#8F5E33" d="M17-29 14-14 15 0H10L9-15 10-29ZM-14-29-11-14-10 0H-15L-16-16-20-29Z"/><path d="M-30-40Q-37-34-35-24" stroke="#8F5E33" stroke-width="2.4" fill="none" stroke-linecap="round"/><path d="M43-86l-2-6 5 5" fill="#8F5E33"/>'
            '<circle cx="50" cy="-81.500" r="1.200" fill="#2A1A10"/><path fill="#C2313B" d="M-18-51Q-1-72 16-50L18-34Q0-28-20-34Z"/><path d="M-20-36Q0-30 18-36" stroke="#FFD98A" stroke-width="2.600" stroke-dasharray="3 2.200" fill="none"/>'
            '<path d="M38-60Q43-56 49-59" stroke="#1F7A57" stroke-width="6" stroke-linecap="round" fill="none"/><path d="M40-58 36-44" stroke="#1F7A57" stroke-width="5" stroke-linecap="round"/><path d="M41-60.500l1.500 4M45.500-60.500l1 4M36-47l4 1" stroke="#fff" stroke-width="1.300"/>'
            # a red cap with its bobble
            '<path fill="#D93A44" d="M41-86Q42-98 52-97 51-92 53-85Z"/><path d="M40.500-86.500 54-84.500" stroke="#fff" stroke-width="3.400" stroke-linecap="round"/><circle cx="53" cy="-97" r="2.600" fill="#fff"/>'
            + gift(-15, -61, 15, 12, "#1F7A57", "#FFD98A") + gift(1, -60, 12, 15, "#F3EBDD", "#C2313B") + '</g>')


def house(x, y, s, lights):
    lights.swag(x - 25 * s, y - 27 * s, x, y - 47 * s, 1, 4, size=3.4)
    lights.swag(x, y - 47 * s, x + 25 * s, y - 27 * s, 1, 4, size=3.4)
    return (f'<g transform="translate({x} {y}) scale({s})"><path d="M12-62V-40H19V-62Z" fill="#8A4A3A"/><path d="M10.500-61q5-5 10 0v2h-10z" fill="{SNOW}"/><path d="M16-66q-6-6 0-12t0-13" stroke="#fff" stroke-opacity=".55" stroke-width="3.500" stroke-linecap="round" fill="none"/>'
            '<path d="M-20 0V-30H20V0Z" fill="#E9C9A0"/><path d="M8 0V-30H20V0Z" fill="#CFA678"/><path d="M-27-26 0-48 27-26 22-24H-22Z" fill="#A8404A"/>'
            f'<path d="M-28-25 0-50 28-25Q24-21 19-26 13-22 8-29 0-24-7-30-13-23-18-28-23-21-28-25Z" fill="{SNOW}"/>'
            '<path d="M-5 0V-13a5 5 0 0 1 10 0V0Z" fill="#7A2430"/><circle cx="0" cy="-12" r="3.400" fill="none" stroke="#2C8A62" stroke-width="2"/><path d="M-1.500-9.500 0-8.300 1.500-9.500v3L0-7.600-1.500-6.500z" fill="#E5484D"/>'
            '<path d="M-16-21h7v8h-7zM10-21h7v8h-7z" fill="#FFD98A"/><path d="M-12.500-21v8M-16-17h7M13.500-21v8M10-17h7" stroke="#A8404A" stroke-width=".900"/></g>')


def hills(colours):
    return (f'<path fill="{colours[0]}" d="M0 {WATER}V218Q70 186 150 214T300 204T390 212V{WATER}Z"/><path fill="{colours[1]}" d="M0 {WATER}V236Q90 214 180 236T390 224V{WATER}Z"/>'
            f'<path fill="{SNOW}" d="M0 {WATER}V252Q110 236 210 250T390 244V{WATER}Z"/><path d="M14 262Q70 250 130 258M230 260Q290 250 372 256" stroke="#C5D3E8" stroke-width="2" fill="none" stroke-linecap="round"/>')


def scenes():
    made = {}

    # Home: the river at night, the great star over the pyramids, the lit fir on the bank
    L = Lights()
    art = stars(1) + halo(232, 186, 60) + pyramid(150, 58, 62, "#7FA3A8", "#5D8790") + pyramid(232, 78, 76, "#94B5B5", "#6B959B") + star(232, 186, 14)
    art += water("#2F6F72", "#A9CFC4") + bank()
    art += tree(46, WATER - 3, .92, L) + pile(70, WATER + 1, .82)
    art += palm(352, WATER + 2, .98, L) + palm(318, WATER, .7, L, flip=True)
    made["home"] = art, L

    # Spending: Cairo, snow on every roof and a lamp in every window
    L = Lights()
    far, mid, near = "#A9566A", "#7E2C45", "#5A1830"
    art = stars(2) + halo(214, 186, 60)
    art += "".join(block(x, w, h, far, 0, 0) for x, w, h in ((0, 26, 62), (62, 22, 80), (148, 24, 70), (186, 30, 58), (238, 22, 86), (356, 34, 66)))
    art += cairo_tower(292, near, 90) + mosque(108, mid) + church(212, mid)
    art += block(20, 30, 52, near, 3, 4) + block(256, 24, 60, near, 2, 5) + block(310, 30, 44, near, 3, 3) + block(344, 26, 70, near, 3, 6) + block(372, 24, 38, near, 2, 3)
    L.swag(-6, 214, 104, 236, 9, 12), L.swag(104, 236, 212, 216, 10, 12), L.swag(212, 216, 292, 214, 9, 9), L.swag(292, 214, 396, 206, 10, 11)
    art += water("#8E3B52", "#F0C3A8") + bank()
    art += tree(172, WATER - 3, .42, L) + palm(10, WATER + 2, .74, L, leaf="#3E1A2C")
    art += pile(330, WATER, .6)
    made["spend"] = art, L

    # Plan: the way down the river to payday: the fir and the gifts wait on the jetty
    L = Lights()
    art = stars(3) + halo(120, 196, 56) + star(120, 196, 13)
    art += f'<path fill="#5C7FB4" d="M0 {WATER}V232Q60 206 130 232T270 222T390 236V{WATER}Z"/><path fill="{SNOW}" opacity=".85" d="M0 240V232Q60 206 130 232T270 222T390 236V242Q320 228 270 230T130 240T0 240Z"/>'
    art += mosque(190, "#476AA3", .62) + water("#3B66A6", "#BFD6EE") + bank()
    art += f'<path d="M296 {WATER + 6}H390" stroke="#7A5A33" stroke-width="7"/><path d="M296 {WATER + 2}H390" stroke="{SNOW}" stroke-width="4" stroke-linecap="round"/><path d="M308 {WATER + 8}v18M340 {WATER + 8}v18M372 {WATER + 8}v18" stroke="#5B3A2A" stroke-width="4.500"/>'
    art += tree(362, WATER, .94, L) + pile(300, WATER, .86)
    art += palm(6, WATER + 2, .86, L)
    made["plan"] = art, L

    # Money: the valley under snow, a house with its lights on and smoke from the chimney
    L = Lights()
    art = stars(4) + halo(208, 196, 50) + star(208, 196, 13) + hills(("#8FA9BE", "#B9CCDC"))
    art += tree(150, 252, .4, L, False) + tree(178, 248, .5, L, False) + tree(312, 252, .62, L) + house(248, 254, .98, L) + tree(284, 256, .34, L, False)
    art += water("#8C5B3C", "#EBC79A") + palm(26, WATER + 2, .98, L) + palm(58, WATER, .66, L, flip=True) + palm(368, WATER + 2, .92, L, flip=True)
    made["money"] = art, L

    # Investments: Giza under snow, dressed as three firs, and the camel that brings the gifts
    L = Lights()
    art = stars(5) + halo(214, 184, 60)
    art += pyramid(92, 60, 56, "#D9B98A", "#B08C66", lights=L) + pyramid(322, 58, 48, "#D9B98A", "#B08C66", lights=L) + pyramid(214, 92, 80, "#EBCB97", "#C09A6C", lights=L) + star(214, 184, 14)
    art += f'<path fill="{SNOW}" d="M0 {WATER}V258Q70 246 150 258T300 256T390 254V{WATER}Z"/>' + water("#5B4A86", "#E9C6A4") + bank()
    art += palm(14, WATER + 2, .9, L) + palm(380, WATER + 2, .86, L, flip=True)
    made["inv"] = art, L, camel(296, WATER + 1, .6, flip=True)
    return made


def garland():
    """One tile of the garland that hangs under the app bar: a pine swag, a bow where two meet, baubles and lights."""
    w, needles, L = 130, {"#1A6345": [], "#2C8A62": [], "#7CC5A0": []}, Lights()
    at = lambda t: (t * w, 4 + 13 * math.sin(math.pi * t))
    for i in range(66):
        x, y = at((i + .5) / 66)
        for j, colour in enumerate(needles):
            a = (i * 2.399 + j * 2.1) % (2 * math.pi)
            r = (6.6, 5.6, 4.4)[j]
            needles[colour].append(f"M{x:.1f} {y:.1f}l{math.cos(a) * r:.1f} {math.sin(a) * r * .8:.1f}")
    body = "".join(f'<path d="{"".join(p)}" stroke="{c}" stroke-width="{1.7 - i * .3:.1f}" stroke-linecap="round"/>' for i, (c, p) in enumerate(needles.items()))
    L.add([(at(t)[0], at(t)[1] + 2.5) for t in (.13, .25, .4, .6, .75, .87)], colours=(GOLD, ICE, GOLD), size=3.8)
    ball = lambda x, y, r, c: f'<path d="M{x} {y - r - 2}v2" stroke="#FFD98A" stroke-width="2"/><circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/><circle cx="{x - r * .3:.1f}" cy="{y - r * .35:.1f}" r="{r * .3:.1f}" fill="#fff" opacity=".75"/>'
    body += ball(65, 23.5, 5, "#D93A44") + ball(42, 20, 3.6, "#F0C35A") + ball(88, 20, 3.6, "#F0C35A")
    bow = lambda x: (f'<path d="M{x} 6C{x - 6}-2 {x - 15}-1 {x - 14} 6S{x - 5} 12 {x} 6C{x + 6}-2 {x + 15}-1 {x + 14} 6S{x + 5} 12 {x} 6Z" fill="#D93A44"/><path d="M{x - 1} 7L{x - 8} 21l4.500-1.500L{x} 9 {x + 3.5} 19.500 {x + 8} 21 {x + 1} 7Z" fill="#B3242F"/><circle cx="{x}" cy="6.500" r="2.800" fill="#F0626B"/>')
    body += bow(0) + bow(w)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} 30" fill="none">{body}{L.draw()}</svg>'


def drift():
    """Snow lying along a sheet's top edge, 390 wide and 34 high; the corners follow the sheet's 36px curve."""
    top = "M0 36C0 14 14 0 36 0H354C376 0 390 14 390 36"
    low = "C388 26 383 21 376 19C369 17 366 24 358 20C346 13 338 8 322 9C308 10 306 17 294 16C280 15 276 7 258 8C240 9 238 13 224 12C206 11 204 7 186 8C170 9 168 18 154 17C142 16 140 9 122 9C104 9 98 14 86 14C70 14 62 8 48 11C34 14 30 24 20 22C10 20 3 26 0 36Z"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 390 40" preserveAspectRatio="none"><path transform="translate(0 2.500)" d="{top}{low}" fill="#7F9CC4" opacity=".35"/><path d="{top}{low}" fill="{SNOW}"/>'
            '<path d="M40 5H120M262 4H340" stroke="#fff" stroke-width="2" stroke-linecap="round"/></svg>')


def string():
    """A string of lights for the bottom bar's edge, one 78px tile."""
    L = Lights()
    L.swag(0, 1.5, 78, 1.5, 5, 4, size=5)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 78 16">{L.draw()}</svg>'


def snowfall():
    flakes = [((i * 71.3) % 195, (i * 113.9) % 160, (1.6, 2.4, 3.4)[i % 3]) for i in range(17)]
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 195 160">' + "".join(dot([(x, y) for x, y, s in flakes if s == w], "#fff", w) for w in (1.6, 2.4, 3.4)) + "</svg>"


def flake():
    """The Add button: a six-pointed snowflake (never four arms, which read as a cross) on blue ice, the plus in its heart."""
    at = lambda x, y, r, a: f"{x + math.cos(math.radians(a)) * r:.1f} {y + math.sin(math.radians(a)) * r:.1f}"
    arms = ""
    for a in range(30, 390, 60):
        arms += f"M{at(60, 60, 18, a)}L{at(60, 60, 50, a)}"
        arms += "".join(f"M{at(60, 60, r, a)}l{at(0, 0, l, a + t)}" for r, l in ((31, 9), (40, 8)) for t in (-60, 60))
    heart = "M" + "L".join(at(60, 60, 20, a) for a in range(30, 390, 60)) + "Z"
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" fill="none" stroke-linecap="round" stroke-linejoin="round"><defs><radialGradient id="g" cy=".42" r=".62">'
            '<stop stop-color="#1D6FAE"/><stop offset=".62" stop-color="#2A86C4"/><stop offset="1" stop-color="#7FD0F0"/></radialGradient></defs>'
            '<circle cx="60" cy="60" r="60" fill="url(#g)"/><circle cx="60" cy="60" r="57" stroke="#DDF6FF" stroke-width="3.5"/>'
            f'<path d="{arms}" stroke="#fff" stroke-width="4"/><path d="{heart}" stroke="#fff" stroke-width="3" fill="#fff"/>'
            '<path d="M60 50V70M50 60H70" stroke="#0F5590" stroke-width="6"/></svg>')


def save(files):
    """Each drawing at three pixels to a point, the sharpest a phone's screen shows."""
    from PIL import Image
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROMIUM if Path(CHROMIUM).exists() else None)
        page = browser.new_page(device_scale_factor=3)
        for name, text in files.items():
            width, height = map(int, re.search(r'viewBox="0 0 (\d+) (\d+)"', text).groups())
            page.set_viewport_size({"width": width, "height": height})
            page.set_content(f'<body style="margin:0">{text.replace("<svg ", f"""<svg width="{width}" height="{height}" style="display:block" """, 1)}</body>')
            picture = Image.open(io.BytesIO(page.screenshot(omit_background=True)))
            picture.save(OUT / f"{name}.webp", quality=84, alpha_quality=90, method=6)
            print(f"{name}.webp {(OUT / f'{name}.webp').stat().st_size / 1024:.1f} KB")
        browser.close()


def main():
    head = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 390 330">'
    files = {"garland": garland(), "drift": drift(), "string": string(), "snowfall": snowfall(), "add": flake()}
    for name, (art, lights, *front) in scenes().items():
        files[name] = f'{head}{art}{lights.draw()}{"".join(front)}</svg>'
        files[f"{name}-lights"] = f"{head}{lights.draw(1)}{lights.draw(1)}</svg>"
    save(files)


if __name__ == "__main__":
    main()
