#!/usr/bin/env python3
"""Snowman on His First Beach Job: The Melting Ice Cream Seller.

A single original, family-friendly square picture drawn entirely with
procedural raster code from the Python standard library alone -- no Pillow,
no numpy, no image assets, no fonts, and no network access.

The sight gag, readable in one glance: a cheerful snowman has taken a job
selling ice cream on a blazing beach. His striped umbrella carefully shades
the ice-cream cart (the merchandise must not melt!), while he himself stands
in full sun, waving bravely, offering a cone, and pretending everything is
fine -- even as his carrot nose droops, melt-water drips from his chin and
belly, his straw hat slides sideways, and a growing puddle spreads around
his base. Sweat drops fly, heat waves shimmer over his head, and his grin
never wavers. That brave pretense is the joke.

Technique
---------
* The scene is authored in a 1024x1024 coordinate space and rasterised at
  twice that resolution into an RGB bytearray, then box-downsampled. The
  2x supersampling gives clean anti-aliased edges on every shape.
* A tiny immediate-mode canvas provides the primitives the illustration
  needs: alpha-blended pixels, rectangles, rounded rectangles, circles,
  (rotated) ellipses, scanline-filled polygons, thick capsule strokes,
  arcs, quadratic/cubic Bezier strokes and fills, teardrop drips, scalloped
  umbrella canopies, and deterministic speckles from a seeded LCG.
* Colour is layered like a children's-book illustration: flat confident
  shapes, a darker cartoon outline peeking out from behind each major form,
  soft blue shadow crescents on the snow, warm sand shadows, and small
  highlights. Composition leads the eye from the huge sun (top right),
  down its rays to the snowman's face, then to the cone he offers and the
  shaded cart beside him.
* The finished frame is encoded as a PNG by hand: signature, IHDR, a zlib
  stream of filter-0 scanlines in IDAT, and IEND, with CRCs from binascii.
* Everything is deterministic -- fixed geometry, fixed palette, fixed seed
  -- so repeated runs produce byte-identical output.

Output: ``$OUTPUT_DIR/entry.png`` when OUTPUT_DIR is set, otherwise
``/output/entry.png``. Always 1024x1024 and well under 1 MiB.
"""

import binascii
import math
import os
import struct
import zlib

SIZE = 1024          # authored / final edge length, in pixels
SS = 2               # supersampling factor for anti-aliasing
W = SIZE * SS        # raster width
H = SIZE * SS        # raster height


def _lerp(a, b, t):
    return a + (b - a) * t


def _mix(c1, c2, t):
    """Blend two RGB tuples."""
    return tuple(int(round(_lerp(c1[i], c2[i], t))) for i in range(3))


class Canvas:
    """A minimal supersampled RGB raster with illustration primitives.

    All public coordinates are in the 1024x1024 authored space; internally
    they are scaled by SS. Colours are (r, g, b) tuples, optionally with a
    fourth alpha component in 0..255.
    """

    def __init__(self):
        self.buf = bytearray(W * H * 3)
        self._seed = 20261216

    # -- deterministic pseudo-random numbers (LCG; no `random` state) ----
    def rand(self):
        self._seed = (1103515245 * self._seed + 12345) & 0x7FFFFFFF
        return self._seed / 0x7FFFFFFF

    # -- pixel plumbing ----------------------------------------------------
    def _px(self, x, y, col):
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            if len(col) == 4 and col[3] < 255:
                a = col[3] / 255.0
                b = self.buf
                b[i] = int(col[0] * a + b[i] * (1 - a))
                b[i + 1] = int(col[1] * a + b[i + 1] * (1 - a))
                b[i + 2] = int(col[2] * a + b[i + 2] * (1 - a))
            else:
                self.buf[i] = col[0]
                self.buf[i + 1] = col[1]
                self.buf[i + 2] = col[2]

    @staticmethod
    def _s(v):
        return v * SS

    # -- fills --------------------------------------------------------------
    def vgradient(self, y0, y1, top, bottom):
        """Vertical gradient band spanning the full width."""
        ya, yb = int(self._s(y0)), int(self._s(y1))
        for y in range(max(0, ya), min(H, yb)):
            t = (y - ya) / max(1, (yb - ya))
            c = _mix(top, bottom, t)
            row = bytes(c) * W
            self.buf[y * W * 3:(y + 1) * W * 3] = row

    def rect(self, x0, y0, x1, y1, col):
        xa, xb = int(self._s(x0)), int(self._s(x1))
        ya, yb = int(self._s(y0)), int(self._s(y1))
        if len(col) == 3:
            row = bytes(col) * max(0, min(W, xb) - max(0, xa))
            for y in range(max(0, ya), min(H, yb)):
                i = (y * W + max(0, xa)) * 3
                self.buf[i:i + len(row)] = row
        else:
            for y in range(max(0, ya), min(H, yb)):
                for x in range(max(0, xa), min(W, xb)):
                    self._px(x, y, col)

    def _span(self, xa, xb, y, col):
        """Fill one horizontal run [xa, xb] on raster row y (fast path)."""
        if y < 0 or y >= H:
            return
        xa, xb = max(0, xa), min(W - 1, xb)
        if xb < xa:
            return
        if len(col) == 3 or col[3] >= 255:
            i = (y * W + xa) * 3
            self.buf[i:i + (xb - xa + 1) * 3] = bytes(col[:3]) * (xb - xa + 1)
        else:
            for x in range(xa, xb + 1):
                self._px(x, y, col)

    def ellipse(self, cx, cy, rx, ry, col, rot=0.0):
        """Filled ellipse, optionally rotated; scanline spans, no per-pixel
        bounding-box scan, so big snowballs stay cheap."""
        cx, cy, rx, ry = self._s(cx), self._s(cy), self._s(rx), self._s(ry)
        cosr, sinr = math.cos(rot), math.sin(rot)
        # (u/rx)^2 + (v/ry)^2 <= 1 with u = dx*c + dy*s, v = -dx*s + dy*c
        # is a quadratic in dx for each row: A dx^2 + B dy dx + C dy^2 <= 1.
        a = (cosr / rx) ** 2 + (sinr / ry) ** 2
        b = 2 * cosr * sinr * (1 / rx ** 2 - 1 / ry ** 2)
        cc = (sinr / rx) ** 2 + (cosr / ry) ** 2
        reach_y = math.sqrt(1 / cc) if cc else ry
        for y in range(int(cy - reach_y), int(cy + reach_y) + 1):
            dy = y - cy
            disc = (b * dy) ** 2 - 4 * a * (cc * dy * dy - 1)
            if disc < 0:
                continue
            root = math.sqrt(disc)
            xa = int(cx + (-b * dy - root) / (2 * a))
            xb = int(cx + (-b * dy + root) / (2 * a))
            self._span(xa, xb, y, col)

    def circle(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def polygon(self, pts, col):
        """Scanline even-odd polygon fill."""
        pts = [(self._s(x), self._s(y)) for x, y in pts]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(int(nodes[i]), int(nodes[i + 1]), y, col)

    def rounded_rect(self, x0, y0, x1, y1, r, col):
        self.rect(x0 + r, y0, x1 - r, y1, col)
        self.rect(x0, y0 + r, x1, y1 - r, col)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.circle(cx, cy, r, col)

    # -- strokes -------------------------------------------------------------
    def line(self, x0, y0, x1, y1, width, col):
        """Thick capsule stroke: overlapping disc stamps along the segment
        (round caps, smooth joins, and far cheaper than a distance field)."""
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist / max(1.0, width * 0.32)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                        width / 2.0, col)

    def polyline(self, pts, width, col):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      width, col)

    def arc(self, cx, cy, rx, ry, a0, a1, width, col, rot=0.0):
        steps = max(12, int(abs(a1 - a0) * max(rx, ry) / 3))
        pts = []
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            x, y = rx * math.cos(a), ry * math.sin(a)
            pts.append((cx + x * math.cos(rot) - y * math.sin(rot),
                        cy + x * math.sin(rot) + y * math.cos(rot)))
        self.polyline(pts, width, col)

    def bezier(self, p0, p1, p2, p3, width, col):
        pts = []
        for i in range(41):
            t = i / 40.0
            mt = 1 - t
            pts.append((
                mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0]
                + 3 * mt * t * t * p2[0] + t ** 3 * p3[0],
                mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1]
                + 3 * mt * t * t * p2[1] + t ** 3 * p3[1]))
        self.polyline(pts, width, col)

    # -- composite shapes ------------------------------------------------------
    def blob(self, cx, cy, rx, ry, col, wobble=0.16, phase=0.0):
        """Irregular puddle-like blob (polar radius with gentle wobble)."""
        pts = []
        for i in range(72):
            a = 2 * math.pi * i / 72
            k = 1 + wobble * math.sin(3 * a + phase) \
                + 0.6 * wobble * math.sin(5 * a + phase * 2)
            pts.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
        self.polygon(pts, col)

    def drip(self, cx, cy, w, h, col):
        """Teardrop: pointed top, round bottom -- a falling melt drop."""
        pts = []
        for i in range(41):
            t = i / 40.0
            a = math.pi * t                      # right side, top to bottom
            pts.append((cx + w * math.sin(a) * (0.35 + 0.65 * t),
                        cy - h / 2 + h * t))
        for i in range(40, -1, -1):
            t = i / 40.0
            a = math.pi * t
            pts.append((cx - w * math.sin(a) * (0.35 + 0.65 * t),
                        cy - h / 2 + h * t))
        self.polygon(pts, col)
        self.ellipse(cx - w * 0.32, cy + h * 0.16, w * 0.22, h * 0.16,
                     (255, 255, 255, 170))

    def speckle(self, x0, y0, x1, y1, n, cols, rmin=1.2, rmax=3.0):
        for _ in range(n):
            x = x0 + self.rand() * (x1 - x0)
            y = y0 + self.rand() * (y1 - y0)
            r = rmin + self.rand() * (rmax - rmin)
            self.circle(x, y, r, cols[int(self.rand() * len(cols)) % len(cols)])

    # -- output ------------------------------------------------------------------
    def downsample(self):
        """Box-filter the supersampled buffer down to SIZE x SIZE."""
        out = bytearray(SIZE * SIZE * 3)
        b = self.buf
        for y in range(SIZE):
            for x in range(SIZE):
                acc0 = acc1 = acc2 = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * W + x * SS) * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        acc0 += b[i]
                        acc1 += b[i + 1]
                        acc2 += b[i + 2]
                o = (y * SIZE + x) * 3
                n = SS * SS
                out[o] = acc0 // n
                out[o + 1] = acc1 // n
                out[o + 2] = acc2 // n
        return bytes(out)


def encode_png(rgb):
    """Encode SIZE x SIZE RGB bytes as a PNG using only zlib/struct."""
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", binascii.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)                       # filter type: none
        raw += rgb[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


# ---------------------------------------------------------------------------
# Palette -- warm summer beach against cool snow blues.
# ---------------------------------------------------------------------------
SKY_TOP = (84, 190, 240)
SKY_LOW = (190, 238, 250)
SEA_TOP = (20, 160, 190)
SEA_LOW = (64, 205, 205)
FOAM = (245, 255, 255)
SAND_TOP = (252, 222, 160)
SAND_LOW = (244, 192, 116)
SAND_SHADOW = (222, 164, 92)
SUN = (255, 205, 52)
SUN_CORE = (255, 228, 110)
SUN_RAY = (255, 198, 84)
SNOW = (252, 254, 255)
SNOW_SHADE = (208, 234, 250)
SNOW_OUTLINE = (96, 140, 175)
COAL = (38, 42, 58)
CARROT = (245, 124, 32)
CARROT_DARK = (205, 88, 20)
SCARF = (226, 52, 66)
SCARF_DARK = (178, 34, 50)
CORAL = (244, 96, 82)
CREAM = (255, 246, 226)
MINT = (86, 196, 178)
MINT_DARK = (44, 140, 132)
WOOD = (146, 96, 58)
WOOD_DARK = (104, 64, 36)
WATER_DROP = (120, 205, 245)
CHEEK = (255, 150, 150, 150)
STRAW = (244, 205, 110)
STRAW_DARK = (214, 168, 74)


def draw_background(c):
    """Sky, blazing sun with rays, clouds, sea, foam and warm sand."""
    c.vgradient(0, 420, SKY_TOP, SKY_LOW)

    # Sun rays first (behind the disc), long and cheerful.
    sx, sy = 858, 148
    for i in range(12):
        a = 2 * math.pi * i / 12 + 0.18
        long_ray = 205 if i % 2 == 0 else 160
        c.line(sx + 108 * math.cos(a), sy + 108 * math.sin(a),
               sx + long_ray * math.cos(a), sy + long_ray * math.sin(a),
               17, SUN_RAY)
    c.circle(sx, sy, 102, SUN)
    c.circle(sx, sy, 86, SUN_CORE)
    c.ellipse(sx - 28, sy - 30, 34, 22, (255, 244, 170))

    # Puffy clouds, kept away from the sun and the hero.
    for cx, cy, s in ((150, 105, 1.0), (470, 72, 0.72), (640, 185, 0.55)):
        for dx, dy, r in ((-58, 8, 38), (-18, -14, 50), (30, -8, 44),
                          (66, 10, 32)):
            c.circle(cx + dx * s, cy + dy * s, r * s, (255, 255, 255))
        c.ellipse(cx, cy + 16 * s, 92 * s, 26 * s, (255, 255, 255))

    # Two distant gulls.
    for gx, gy, s in ((255, 205, 1.0), (585, 130, 0.7)):
        c.arc(gx - 20 * s, gy, 22 * s, 13 * s, math.pi * 1.08,
              math.pi * 1.92, 5, (70, 110, 140))
        c.arc(gx + 20 * s, gy, 22 * s, 13 * s, math.pi * 1.08,
              math.pi * 1.92, 5, (70, 110, 140))

    # Sea with a soft horizon and sparkle dashes.
    c.vgradient(408, 585, SEA_TOP, SEA_LOW)
    c.rect(0, 404, SIZE, 412, (160, 232, 244))
    for i in range(26):
        x = 24 + c.rand() * 976
        y = 428 + c.rand() * 118
        w = 16 + c.rand() * 34
        c.line(x, y, x + w, y, 4.5, (205, 248, 250))
    # A tiny sailboat far away on the left.
    c.polygon([(96, 470), (96, 424), (128, 470)], CREAM)
    c.polygon([(90, 470), (90, 436), (66, 470)], CORAL)
    c.polygon([(58, 474), (136, 474), (122, 490), (72, 490)], WOOD_DARK)

    # Sand, with a wavy foam edge where the sea meets it.
    c.vgradient(560, SIZE, SAND_TOP, SAND_LOW)
    foam_pts = []
    for x in range(0, SIZE + 1, 16):
        foam_pts.append((x, 566 + 13 * math.sin(x / 88.0)
                         + 6 * math.sin(x / 37.0)))
    c.polygon(foam_pts + [(SIZE, 600), (0, 600)], (255, 255, 255, 120))
    c.polyline(foam_pts, 9, FOAM)
    foam2 = [(x, y + 30) for x, y in foam_pts[::2]]
    c.polyline(foam2, 5, (240, 252, 252))
    c.speckle(10, 620, 1014, 1010, 260,
              [(232, 180, 105), (255, 236, 180), (218, 162, 88)],
              1.2, 3.2)

    # A starfish and a shell for beach flavour, bottom corners.
    cx, cy = 96, 952
    for i in range(5):
        a = -math.pi / 2 + i * 2 * math.pi / 5
        c.line(cx, cy, cx + 42 * math.cos(a), cy + 42 * math.sin(a),
               21, (250, 150, 84))
    c.circle(cx, cy, 17, (252, 166, 98))
    c.speckle(cx - 26, cy - 26, cx + 26, cy + 26, 14, [CREAM], 1.4, 2.6)
    c.ellipse(958, 968, 34, 24, (255, 205, 200))
    for dx in (-18, -6, 6, 18):
        c.arc(958 + dx, 976, 9, 15, math.pi, 2 * math.pi, 3.5,
              (232, 150, 145))


def draw_cart(c):
    """The ice-cream cart, smugly shaded by its own striped umbrella.

    The umbrella protects the merchandise -- not the snowman. That is the
    whole joke, so the canopy stops well short of him.
    """
    # Ground shadow.
    c.ellipse(800, 905, 215, 34, (214, 156, 84, 160))

    # Umbrella pole behind the cart.
    c.line(800, 330, 800, 700, 13, WOOD_DARK)
    c.circle(800, 322, 13, CORAL)

    # Canopy: alternating coral/cream wedges with a scalloped rim.
    cx, cy, rx, ry = 800, 468, 228, 168
    wedges = 10
    for i in range(wedges):
        a0 = math.pi + math.pi * i / wedges
        a1 = math.pi + math.pi * (i + 1) / wedges
        pts = [(cx, cy)]
        for k in range(9):
            a = a0 + (a1 - a0) * k / 8
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        c.polygon(pts, CORAL if i % 2 == 0 else CREAM)
    # Scalloped valance hanging below the straight rim.
    for i in range(wedges):
        x = cx - rx + (2 * rx) * (i + 0.5) / wedges
        c.circle(x, cy + 2, 24, CORAL if i % 2 == 0 else CREAM)
    c.arc(cx, cy, rx, ry, math.pi, 2 * math.pi, 6, (196, 70, 60))
    # Shade the underside a touch so the canopy reads as cloth.
    c.ellipse(cx, cy + 2, rx - 6, 20, (120, 60, 50, 46))

    # Cart body: mint panels, cream trim, a glass display of scoops.
    c.rounded_rect(628, 648, 972, 852, 26, MINT_DARK)
    c.rounded_rect(640, 660, 960, 840, 20, MINT)
    c.rounded_rect(640, 660, 960, 716, 20, CREAM)
    c.rect(640, 700, 960, 716, CREAM)
    # Display window with colourful scoops in a row.
    c.rounded_rect(668, 726, 932, 806, 16, (214, 244, 250))
    scoop_cols = [(255, 120, 160), (140, 220, 160), (255, 205, 90),
                  (160, 130, 230), (120, 200, 250)]
    for i, col in enumerate(scoop_cols):
        x = 712 + i * 46
        c.circle(x, 764, 25, col)
        c.circle(x - 8, 754, 8, (255, 255, 255, 150))
        c.polygon([(x - 13, 782), (x + 13, 782), (x, 802)],
                  (222, 164, 92))
    c.line(690, 800, 760, 732, 9, (240, 252, 253))
    c.line(800, 800, 850, 736, 7, (232, 248, 251))
    # Counter top and a little blank round sign with a cone pictogram
    # (no text, no logo -- just a picture of the product).
    c.rounded_rect(616, 624, 984, 656, 14, WOOD)
    c.rounded_rect(616, 624, 984, 640, 14, (178, 124, 76))
    c.circle(800, 566, 47, WOOD_DARK)
    c.circle(800, 566, 41, CREAM)
    c.polygon([(784, 572), (816, 572), (800, 602)], (222, 164, 92))
    c.circle(800, 556, 19, (255, 120, 160))
    c.circle(793, 549, 6, (255, 255, 255, 170))
    c.line(800, 519, 800, 500, 7, WOOD_DARK)

    # Cones waiting on the counter, in a holder.
    for i, col in enumerate([(255, 120, 160), (140, 220, 160),
                             (255, 205, 90)]):
        x = 892 + i * 34
        c.polygon([(x - 12, 596), (x + 12, 596), (x, 630)],
                  (222, 164, 92))
        c.circle(x, 586, 17, col)
        c.circle(x - 5, 580, 5, (255, 255, 255, 160))
    c.rounded_rect(868, 622, 962, 636, 6, WOOD_DARK)

    # Big spoked wheels and a push handle.
    for wx in (692, 908):
        c.circle(wx, 872, 46, WOOD_DARK)
        c.circle(wx, 872, 37, CREAM)
        for i in range(6):
            a = i * math.pi / 3 + 0.3
            c.line(wx, 872, wx + 34 * math.cos(a), 872 + 34 * math.sin(a),
                   6, WOOD)
        c.circle(wx, 872, 11, CORAL)
    c.line(640, 700, 596, 664, 11, WOOD_DARK)
    c.circle(594, 662, 10, WOOD)



def _snowball(c, cx, cy, rx, ry):
    """One snowball: cartoon outline, white body, blue shadow crescent."""
    c.ellipse(cx, cy + 4, rx + 5, ry + 5, SNOW_OUTLINE)
    c.ellipse(cx, cy, rx, ry, SNOW)
    # Shadow crescent low on the right, away from the sun.
    c.ellipse(cx + rx * 0.30, cy + ry * 0.26, rx * 0.62, ry * 0.62,
              SNOW_SHADE)
    c.ellipse(cx - rx * 0.10, cy - ry * 0.12, rx * 0.86, ry * 0.86, SNOW)
    c.ellipse(cx - rx * 0.42, cy - ry * 0.48, rx * 0.26, ry * 0.16,
              (255, 255, 255), rot=-0.5)


def draw_cone(c, x, y, s=1.0):
    """The cone he proudly offers -- already dripping, of course."""
    # Waffle cone with cross-hatching.
    c.polygon([(x - 34 * s, y), (x + 34 * s, y), (x, y + 104 * s)],
              (222, 164, 92))
    c.polygon([(x - 34 * s, y), (x + 34 * s, y), (x, y + 104 * s)],
              (0, 0, 0, 0))
    for t in (0.22, 0.45, 0.68):
        w = 34 * s * (1 - t)
        c.line(x - w, y + 104 * s * t, x + w, y + 104 * s * t,
               4 * s, (186, 128, 62))
    c.line(x - 24 * s, y + 6 * s, x + 6 * s, y + 78 * s, 4 * s,
           (186, 128, 62))
    c.line(x + 24 * s, y + 6 * s, x - 6 * s, y + 78 * s, 4 * s,
           (186, 128, 62))
    # Two scoops: strawberry under mint, with a cherry on top.
    c.circle(x, y - 18 * s, 40 * s, (255, 120, 160))
    c.circle(x - 30 * s, y - 2 * s, 16 * s, (255, 120, 160))
    c.circle(x + 28 * s, y - 4 * s, 15 * s, (255, 120, 160))
    c.drip(x + 30 * s, y + 22 * s, 9 * s, 34 * s, (255, 140, 175))
    c.circle(x, y - 62 * s, 34 * s, (140, 220, 160))
    c.circle(x - 12 * s, y - 74 * s, 11 * s, (200, 248, 210))
    c.circle(x + 4 * s, y - 100 * s, 13 * s, (216, 40, 60))
    c.circle(x, y - 104 * s, 4.5 * s, (255, 255, 255, 190))
    c.arc(x + 4 * s, y - 112 * s, 12 * s, 10 * s, math.pi * 1.05,
          math.pi * 1.75, 4 * s, (90, 60, 40))


def draw_snowman(c):
    """The hero: brave grin, drooping carrot, drips everywhere."""
    hx, hy = 362, 382          # head centre

    # Melt puddle first, so he stands *in* it.
    c.blob(368, 928, 252, 56, (150, 214, 248), wobble=0.13, phase=0.7)
    c.blob(368, 922, 222, 46, (186, 232, 252), wobble=0.13, phase=0.7)
    c.ellipse(300, 916, 74, 13, (255, 255, 255, 170))
    c.ellipse(452, 936, 48, 9, (240, 252, 252))
    # Ripples where drips land.
    for rx_, ry_, rr in ((238, 938, 30), (512, 930, 24), (398, 950, 36)):
        c.arc(rx_, ry_, rr, rr * 0.32, 0, 2 * math.pi, 4,
              (110, 192, 238))

    # Stick arms behind the body: left arm waving hello, right arm
    # stretched out offering the cone toward the viewer/cart.
    c.line(268, 560, 168, 462, 15, WOOD_DARK)
    c.line(168, 462, 128, 402, 11, WOOD_DARK)     # forearm up
    for dx, dy in ((-26, -34), (2, -44), (28, -30)):   # twig fingers
        c.line(128, 402, 128 + dx, 402 + dy, 8, WOOD_DARK)
    c.line(462, 566, 548, 512, 15, WOOD_DARK)
    c.line(548, 512, 566, 468, 11, WOOD_DARK)
    for dx, dy in ((-24, 6), (-8, 22), (14, 16)):
        c.line(566, 468, 566 + dx, 468 + dy, 8, WOOD_DARK)

    # Body: three snowballs, the base already slumping sideways.
    _snowball(c, 366, 778, 198, 162)
    _snowball(c, 362, 580, 148, 128)
    # Melt runs down the belly and a drip escaping at the side.
    c.bezier((452, 640), (486, 720), (478, 800), (492, 884),
             13, (196, 230, 250))
    c.drip(494, 902, 13, 40, WATER_DROP)
    c.bezier((262, 700), (240, 780), (252, 850), (240, 908),
             11, (196, 230, 250))
    c.drip(238, 922, 11, 34, WATER_DROP)
    # Coal buttons, the lowest one sliding down the slump.
    for bx, by in ((362, 540), (366, 606), (378, 700), (396, 788)):
        c.circle(bx, by, 13, COAL)
        c.circle(bx - 4, by - 4, 4, (255, 255, 255, 200))

    # Head, slightly squashed by the heat.
    _snowball(c, hx, hy, 120, 110)

    # Straw beach hat sliding off to one side -- he has not noticed.
    c.ellipse(hx - 16, hy - 104, 66, 52, STRAW_DARK, rot=-0.22)
    c.ellipse(hx - 20, hy - 112, 62, 50, STRAW, rot=-0.22)
    c.arc(hx - 20, hy - 108, 62, 42, math.pi * 0.95, math.pi * 2.02,
          15, CORAL, rot=-0.22)
    c.ellipse(hx - 8, hy - 74, 138, 30, STRAW_DARK, rot=-0.22)
    c.ellipse(hx - 12, hy - 80, 138, 29, STRAW, rot=-0.22)
    for t in (-0.7, -0.35, 0.0, 0.35, 0.7):
        c.arc(hx - 12, hy - 80, 138 * (1 - abs(t) * 0.55),
              29 * (1 - abs(t) * 0.4), math.pi, 2 * math.pi, 3.5,
              STRAW_DARK, rot=-0.22)

    # Face: eyes glancing up at the sun, brave grin, rosy cheeks.
    for ex in (hx - 42, hx + 40):
        c.ellipse(ex, hy - 18, 20, 25, (255, 255, 255))
        c.circle(ex + 6, hy - 27, 11, COAL)          # pupils up-right
        c.circle(ex + 8, hy - 30, 3.4, (255, 255, 255))
    # Raised, hopeful eyebrows.
    c.arc(hx - 42, hy - 44, 22, 13, math.pi * 1.12, math.pi * 1.88,
          7, COAL)
    c.arc(hx + 40, hy - 46, 22, 13, math.pi * 1.12, math.pi * 1.88,
          7, COAL)
    # Drooping carrot nose: it points hopefully out, then wilts down.
    c.polygon([(hx - 4, hy - 6), (hx + 16, hy + 12),
               (hx + 92, hy + 52), (hx + 104, hy + 40),
               (hx + 30, hy - 16)], CARROT)
    c.polygon([(hx + 88, hy + 50), (hx + 104, hy + 40), (hx + 118, hy + 62),
               (hx + 104, hy + 70)], CARROT_DARK)      # wilted tip
    for t in (0.3, 0.55, 0.78):
        x = hx + 8 + 84 * t
        y = hy + 2 + 42 * t
        c.line(x - 4, y - 9, x + 5, y + 8, 4.5, CARROT_DARK)
    # Big brave open grin with a tongue.
    c.polygon([(hx - 54, hy + 26), (hx + 36, hy + 32),
               (hx + 24, hy + 72), (hx - 14, hy + 84),
               (hx - 46, hy + 66)], (120, 44, 52))
    c.ellipse(hx - 10, hy + 70, 27, 14, (255, 130, 140))
    c.arc(hx - 9, hy + 22, 48, 36, math.pi * 0.08, math.pi * 0.92,
          8, COAL)
    c.ellipse(hx - 84, hy + 38, 24, 15, CHEEK)
    c.ellipse(hx + 76, hy + 30, 22, 14, CHEEK)

    # Scarf: snug at the neck, one end flying, stripes and fringe.
    c.polygon([(452, 486), (548, 452), (566, 492), (478, 540),
               (448, 522)], SCARF)
    for t in (0.25, 0.5, 0.75):
        x = 452 + 104 * t
        c.line(x, 486 - 30 * t, x + 16, 528 - 26 * t, 9, CREAM)
    for i in range(5):
        x = 548 + i * 5
        c.line(x, 458 + i * 8, x + 22, 452 + i * 9, 5, SCARF_DARK)
    c.ellipse(hx, hy + 112, 104, 34, SCARF_DARK)
    c.ellipse(hx - 4, hy + 104, 104, 34, SCARF)
    for dx in (-70, -35, 0, 35, 70):
        c.line(hx + dx, hy + 82, hx + dx + 8, hy + 126, 10, CREAM)

    # The offered cone, held high in his twig hand.
    draw_cone(c, 578, 452, 0.92)
    c.drip(548, 590, 10, 32, (255, 140, 175))

    # Flying sweat / melt drops and a drip from his chin: the evidence
    # he is cheerfully ignoring.
    c.drip(hx + 62, hy + 118, 12, 38, WATER_DROP)
    c.drip(hx - 128, hy - 30, 11, 34, WATER_DROP)
    c.drip(hx + 138, hy - 52, 12, 38, WATER_DROP)
    c.drip(hx - 104, hy + 66, 9, 28, WATER_DROP)
    c.drip(hx + 152, hy + 30, 9, 28, WATER_DROP)
    c.drip(196, 520, 9, 28, WATER_DROP)

    # Heat shimmer over his head.
    for dx in (-70, -24, 24, 70):
        pts = [(hx + dx + 9 * math.sin(t / 9.0), hy - 150 - t)
               for t in range(0, 64, 6)]
        c.polyline(pts, 6, (255, 168, 92))

    # A small crab on the sand, staring up at him in disbelief.
    cx, cy = 588, 946
    c.ellipse(cx, cy, 34, 22, CORAL)
    c.circle(cx - 40, cy - 16, 15, CORAL)
    c.circle(cx + 40, cy - 16, 15, CORAL)
    for sgn in (-1, 1):
        for i in range(3):
            c.line(cx + sgn * 28, cy + 8 + i * 5,
                   cx + sgn * (52 + i * 6), cy + 24 + i * 4, 6,
                   (216, 74, 62))
        c.line(cx + sgn * 12, cy - 18, cx + sgn * 16, cy - 38, 5,
               (216, 74, 62))
        c.circle(cx + sgn * 16, cy - 42, 8, (255, 255, 255))
        c.circle(cx + sgn * 13, cy - 44, 4, COAL)


def render():
    c = Canvas()
    draw_background(c)
    draw_cart(c)
    draw_snowman(c)
    return encode_png(c.downsample())


def main():
    out_dir = os.environ.get("OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as fh:
        fh.write(render())
    print(path)


if __name__ == "__main__":
    main()
