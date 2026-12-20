#!/usr/bin/env python3
"""Caught Red-Pawed: a guilty cat beside a knocked-over coffee mug.

Pure-stdlib cartoon renderer. Draws the scene with simple filled shapes on a
supersampled buffer, box-downsamples for anti-aliasing, and writes a PNG to
/output/entry.png (falling back to ./output/entry.png when /output is absent,
so the same file can be previewed locally). Fully deterministic.
"""

import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor
INK = (43, 32, 38)  # near-black plum used for outlines


class Canvas:
    def __init__(self):
        self.w = W * SS
        self.h = H * SS
        self.px = bytearray(self.w * self.h * 3)

    def _set(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i + 3] = bytes(color)

    def rect(self, x0, y0, x1, y1, color):
        xa, xb = int(x0 * SS), int(x1 * SS)
        ya, yb = int(y0 * SS), int(y1 * SS)
        row = bytes(color) * max(0, xb - xa)
        for y in range(max(0, ya), min(self.h, yb)):
            i = (y * self.w + max(0, xa)) * 3
            self.px[i:i + len(row)] = row

    def ellipse(self, cx, cy, rx, ry, color, rot=0.0):
        # Scanline fill: solve the ellipse equation for each row's span.
        cos_r, sin_r = math.cos(rot), math.sin(rot)
        reach = math.hypot(rx, ry)
        a = (cos_r / rx) ** 2 + (sin_r / ry) ** 2
        for yy in range(int((cy - reach) * SS), int((cy + reach) * SS) + 1):
            dy = yy / SS - cy
            b = 2 * dy * cos_r * sin_r * (1 / rx ** 2 - 1 / ry ** 2)
            const = dy * dy * ((sin_r / rx) ** 2 + (cos_r / ry) ** 2) - 1
            disc = b * b - 4 * a * const
            if disc < 0:
                continue
            root = math.sqrt(disc)
            x0 = cx + (-b - root) / (2 * a)
            x1 = cx + (-b + root) / (2 * a)
            self.rect(x0, yy / SS, x1, yy / SS + 1.0 / SS, color)

    def ring(self, cx, cy, rx, ry, width, color, rot=0.0):
        self.ellipse(cx, cy, rx, ry, color, rot)
        self.ellipse(cx, cy, max(1, rx - width), max(1, ry - width),
                     self._peek(cx, cy), rot)

    def _peek(self, cx, cy):
        x, y = int(cx * SS), int(cy * SS)
        i = (y * self.w + x) * 3
        return tuple(self.px[i:i + 3])

    def polygon(self, points, color):
        ys = [p[1] for p in points]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            y = yy / SS
            nodes = []
            for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for a, b in zip(nodes[::2], nodes[1::2]):
                self.rect(a, y, b, y + 1.0 / SS, color)

    def line(self, x1, y1, x2, y2, width, color):
        # Capsule: a quad between the endpoints plus a round cap at each end.
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * width / 2, dx / length * width / 2
        self.polygon([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                      (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color)
        self.ellipse(x1, y1, width / 2, width / 2, color)
        self.ellipse(x2, y2, width / 2, width / 2, color)

    def arc(self, cx, cy, rx, ry, start, end, width, color):
        steps = 90
        prev = None
        for s in range(steps + 1):
            a = start + (end - start) * s / steps
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], width, color)
            prev = p

    def outlined_ellipse(self, cx, cy, rx, ry, fill, rot=0.0, width=7):
        self.ellipse(cx, cy, rx + width, ry + width, INK, rot)
        self.ellipse(cx, cy, rx, ry, fill, rot)

    def outlined_polygon(self, points, fill, width=7):
        cx = sum(p[0] for p in points) / len(points)
        cy = sum(p[1] for p in points) / len(points)
        grown = []
        for x, y in points:
            d = math.hypot(x - cx, y - cy) or 1.0
            grown.append((x + (x - cx) / d * width, y + (y - cy) / d * width))
        self.polygon(grown, INK)
        self.polygon(points, fill)

    def downsample(self):
        out = bytearray(W * H * 3)
        for y in range(H):
            for x in range(W):
                r = g = b = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * self.w + x * SS) * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        r += self.px[i]
                        g += self.px[i + 1]
                        b += self.px[i + 2]
                j = (y * W + x) * 3
                n = SS * SS
                out[j], out[j + 1], out[j + 2] = r // n, g // n, b // n
        return bytes(out)


# Tiny 5x7 bitmap font, only the glyphs this picture needs.
GLYPHS = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "D": ["###..", "#..#.", "#...#", "#...#", "#...#", "#..#.", "###.."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "G": [".####", "#....", "#....", "#.###", "#...#", "#...#", ".###."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"],
    "?": [".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    ".": [".....", ".....", ".....", ".....", ".....", ".....", "..#.."],
    "-": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
    "'": ["..#..", "..#..", ".#...", ".....", ".....", ".....", "....."],
    " ": ["....."] * 7,
}


def text(c, cx, cy, s, scale, color):
    width = len(s) * 6 * scale - scale
    x = cx - width / 2
    y = cy - 7 * scale / 2
    for ch in s:
        glyph = GLYPHS[ch]
        for row, line in enumerate(glyph):
            for col, cell in enumerate(line):
                if cell == "#":
                    c.rect(x + col * scale, y + row * scale,
                           x + (col + 1) * scale, y + (row + 1) * scale, color)
        x += 6 * scale


def write_png(path, rgb):
    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(
            ">I", zlib.crc32(body) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + rgb[y * W * 3:(y + 1) * W * 3] for y in range(H))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


def draw():
    c = Canvas()
    wall_top, wall_bot = (255, 226, 178), (248, 199, 142)
    for y in range(0, 712):
        t = y / 712
        c.rect(0, y, W, y + 1,
               tuple(int(a + (b - a) * t) for a, b in zip(wall_top, wall_bot)))
    # Table the crime happened on.
    c.rect(0, 712, W, 936, (154, 96, 58))
    c.rect(0, 712, W, 730, (196, 132, 84))
    for y in (782, 852, 916):
        c.rect(0, y, W, y + 5, (128, 76, 44))
    for x in range(60, W, 190):
        c.rect(x, 736, x + 4, 936, (140, 86, 52))

    # Tilted picture frame: something clearly just happened here.
    frame = [(742, 92), (958, 138), (928, 322), (712, 276)]
    c.outlined_polygon(frame, (255, 248, 230), 10)
    c.polygon([(766, 122), (930, 158), (908, 292), (744, 256)], (170, 216, 232))
    c.ellipse(858, 188, 34, 34, (255, 205, 84))
    c.polygon([(744, 256), (824, 196), (872, 238), (908, 292)], (110, 176, 120))

    # Window with morning light, top left.
    c.outlined_polygon([(64, 70), (330, 70), (330, 330), (64, 330)],
                       (190, 226, 240), 9)
    c.line(197, 70, 197, 330, 10, INK)
    c.line(64, 200, 330, 200, 10, INK)
    c.ellipse(132, 128, 34, 34, (255, 214, 92))
    c.ellipse(258, 140, 52, 22, (255, 255, 255))
    c.ellipse(112, 268, 58, 20, (255, 255, 255))

    orange, orange_dark = (245, 150, 62), (214, 112, 40)
    cream = (255, 238, 214)
    pink = (244, 141, 160)

    # Puffed-up tail curling around the left side, stripes and all.
    c.arc(286, 826, 158, 84, 2.9, 5.9, 74, INK)
    c.arc(286, 826, 158, 84, 2.9, 5.9, 58, orange)
    for a in (3.5, 4.15, 4.8, 5.45):
        x, y = 286 + 158 * math.cos(a), 826 + 84 * math.sin(a)
        c.line(x - 14, y - 20, x + 14, y + 20, 13, orange_dark)

    # Sitting body and cream belly.
    c.outlined_ellipse(432, 742, 196, 188, orange)
    c.ellipse(432, 776, 118, 138, cream)
    for sx in (300, 330, 534, 564):
        c.line(sx, 640, sx + (18 if sx < 432 else -18), 706, 14, orange_dark)
    # Hind feet splayed at the base.
    c.outlined_ellipse(292, 902, 92, 40, orange, rot=-0.16)
    c.outlined_ellipse(578, 902, 92, 40, orange, rot=0.16)
    for fx in (252, 292, 332, 538, 578, 618):
        c.line(fx, 882, fx, 908, 6, INK)

    # Flattened ears, pressed back in guilt.
    c.outlined_polygon([(300, 330), (196, 268), (262, 452)], orange, 8)
    c.outlined_polygon([(564, 330), (668, 268), (602, 452)], orange, 8)
    c.polygon([(292, 348), (236, 306), (272, 424)], pink)
    c.polygon([(572, 348), (628, 306), (592, 424)], pink)

    # Head.
    c.outlined_ellipse(432, 452, 196, 178, orange)
    c.ellipse(432, 528, 116, 84, cream)               # muzzle
    for sx, tilt in ((372, -8), (432, 0), (492, 8)):   # forehead stripes
        c.line(sx, 288, sx + tilt, 348, 15, orange_dark)
    for sx in (258, 606):                              # cheek stripes
        c.line(sx, 470, sx + (44 if sx < 432 else -44), 486, 13, orange_dark)
        c.line(sx, 516, sx + (40 if sx < 432 else -40), 524, 13, orange_dark)
    # Blush of shame.
    c.ellipse(306, 528, 40, 20, (250, 168, 150))
    c.ellipse(558, 528, 40, 20, (250, 168, 150))

    # Huge eyes, pupils darting sideways toward the mug.
    for ex in (356, 508):
        c.outlined_ellipse(ex, 448, 56, 66, (255, 255, 255), width=6)
        c.ellipse(ex + 26, 466, 27, 34, (70, 160, 110))   # iris
        c.ellipse(ex + 30, 468, 14, 22, INK)              # pupil
        c.ellipse(ex + 20, 450, 8, 10, (255, 255, 255))   # glint
    # Raised, worried brows.
    c.arc(356, 388, 58, 30, math.pi * 1.12, math.pi * 1.88, 11, INK)
    c.arc(508, 388, 58, 30, math.pi * 1.12, math.pi * 1.88, 11, INK)
    # Nose and a tiny wobbly "o" mouth.
    c.outlined_polygon([(412, 512), (452, 512), (432, 536)], pink, 5)
    c.outlined_ellipse(432, 566, 17, 22, (120, 52, 60), width=5)
    c.ellipse(432, 576, 10, 9, pink)
    # Drooping whiskers.
    for wy, drop in ((512, 26), (540, 44), (568, 62)):
        c.line(330, wy, 196, wy + drop, 6, INK)
        c.line(534, wy, 668, wy + drop, 6, INK)
    # Sweat drops flying off.
    for sx, sy, s in ((214, 372, 20), (650, 356, 24), (676, 442, 17),
                      (188, 462, 15)):
        c.polygon([(sx, sy - s * 1.7), (sx - s, sy + s * 0.5),
                   (sx + s, sy + s * 0.5)], (110, 190, 235))
        c.ellipse(sx, sy + s * 0.5, s, s * 0.9, (110, 190, 235))
        c.ellipse(sx - s * 0.35, sy + s * 0.2, s * 0.28, s * 0.4,
                  (220, 244, 255))

    # Raised front paws in front of the cheeks: the universal
    # "wasn't me" surrender. The right one is still dripping coffee.
    c.line(316, 700, 202, 516, 78, INK)
    c.line(316, 700, 202, 516, 62, orange)
    c.line(548, 700, 662, 516, 78, INK)
    c.line(548, 700, 662, 516, 62, orange)
    for px, py in ((196, 488), (668, 488)):
        c.outlined_ellipse(px, py, 58, 64, orange)
        c.ellipse(px, py + 18, 25, 19, pink)          # main pad
        for dx in (-33, 0, 33):                        # toe beans
            c.ellipse(px + dx, py - 28 + abs(dx) // 4, 11, 14, pink)
    c.ellipse(668, 512, 34, 26, (92, 52, 30))          # coffee-stained paw
    c.ellipse(652, 492, 16, 12, (140, 88, 52))
    c.line(676, 534, 680, 574, 9, (92, 52, 30))        # incriminating drip
    c.ellipse(681, 584, 8, 11, (92, 52, 30))

    # The evidence: coffee puddle spreading from the fallen mug.
    coffee, coffee_light = (92, 52, 30), (140, 88, 52)
    c.ellipse(806, 856, 196, 58, coffee)
    c.ellipse(700, 886, 120, 38, coffee)
    c.ellipse(896, 820, 96, 34, coffee)
    c.ellipse(790, 846, 120, 30, coffee_light)
    c.ellipse(742, 838, 44, 12, (196, 140, 96))
    # Splash droplets mid-air and on the table.
    for sx, sy, r in ((668, 742, 13), (706, 700, 10), (946, 724, 12),
                      (972, 786, 9), (640, 806, 9), (920, 660, 8)):
        c.ellipse(sx, sy, r, r * 1.25, coffee)
    # Coffee paw prints: a trail straight back to the suspect.
    for px, py, s in ((664, 880, 1.0), (606, 856, 0.9), (664, 822, 0.8)):
        c.ellipse(px, py, 17 * s, 13 * s, coffee)
        for dx in (-16, 0, 16):
            c.ellipse(px + dx * s, py - 18 * s, 6 * s, 8 * s, coffee)

    # Knocked-over mug on its side, mouth toward the puddle.
    mug, mug_dark = (38, 150, 160), (26, 112, 122)
    c.outlined_polygon([(724, 700), (872, 664), (906, 790), (758, 828)],
                       mug, 8)
    c.polygon([(724, 700), (760, 692), (794, 820), (758, 828)], mug_dark)
    c.outlined_ellipse(738, 764, 26, 66, coffee, rot=0.24, width=7)
    c.ellipse(738, 764, 14, 46, coffee_light, rot=0.24)
    # Handle sticking up.
    c.arc(872, 700, 52, 58, -2.4, 0.9, 30, INK)
    c.arc(872, 700, 52, 58, -2.4, 0.9, 18, mug)
    text(c, 826, 744, "BOSS", 5, (255, 248, 230))
    # Last drips escaping the rim.
    c.line(716, 796, 700, 842, 10, coffee)
    c.ellipse(698, 852, 9, 12, coffee)

    # Speech bubble of pure innocence.
    c.outlined_ellipse(742, 196, 168, 84, (255, 255, 255), width=7)
    c.outlined_polygon([(648, 252), (586, 330), (700, 262)],
                       (255, 255, 255), 6)
    c.rect(636, 236, 716, 268, (255, 255, 255))
    text(c, 742, 196, "ME? NEVER.", 5, INK)

    # Caption banner.
    c.rect(0, 936, W, H, (52, 36, 48))
    c.rect(0, 936, W, 944, (255, 205, 84))
    text(c, 512, 984, "CAUGHT RED-PAWED!", 9, (255, 238, 214))
    return c


def main():
    out_dir = "/output" if os.path.isdir("/output") else "output"
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), draw().downsample())


if __name__ == "__main__":
    main()
