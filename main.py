#!/usr/bin/env python3
"""Draw a clubhouse scorecard for The Wisp Open and write /output/entry.png.

Pure standard library: a small supersampling rasteriser, a hand-defined
stroke font, and a zlib/struct PNG encoder. No third-party packages.
"""

import math
import os
import struct
import zlib

W, H = 1024, 1024          # final image size (the gate allows at most this)
SS = 2                     # supersampling factor for smooth edges
CW, CH = W * SS, H * SS    # canvas size while drawing

# Clubhouse palette: deep fairway green, cream card stock, brass gold.
GREEN_DARK = (9, 46, 34)
GREEN = (13, 74, 52)
GREEN_MID = (24, 102, 71)
GREEN_SOFT = (214, 232, 218)
CREAM = (250, 244, 224)
CREAM_DIM = (238, 228, 196)
INK = (26, 48, 38)
MUTED = (122, 134, 120)
GOLD = (198, 154, 62)
GOLD_LIGHT = (232, 197, 110)
WHITE = (255, 252, 240)


class Canvas:
    """An RGB pixel buffer drawn at supersampled resolution."""

    def __init__(self, width, height, colour):
        self.w = width
        self.h = height
        self.px = bytearray(bytes(colour) * (width * height))

    def _span(self, x0, x1, y, colour):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        start = (y * self.w + x0) * 3
        self.px[start:start + (x1 - x0 + 1) * 3] = bytes(colour) * (x1 - x0 + 1)

    def rect(self, x, y, w, h, colour):
        x, y, w, h = (int(round(v * SS)) for v in (x, y, w, h))
        for yy in range(y, y + h):
            self._span(x, x + w - 1, yy, colour)

    def rounded_rect(self, x, y, w, h, radius, colour):
        x, y, w, h, r = (int(round(v * SS)) for v in (x, y, w, h, radius))
        for yy in range(y, y + h):
            dy = 0
            if yy < y + r:
                dy = (y + r) - yy
            elif yy >= y + h - r:
                dy = yy - (y + h - r - 1)
            inset = 0
            if dy:
                inset = r - int(math.sqrt(max(0, r * r - dy * dy)))
            self._span(x + inset, x + w - 1 - inset, yy, colour)

    def circle(self, cx, cy, radius, colour):
        cx, cy, r = (v * SS for v in (cx, cy, radius))
        for yy in range(int(cy - r), int(cy + r) + 1):
            dy = yy - cy
            dx = math.sqrt(max(0.0, r * r - dy * dy))
            self._span(int(cx - dx), int(cx + dx), yy, colour)

    def ring(self, cx, cy, radius, thickness, colour):
        steps = max(24, int(radius * 4))
        for i in range(steps + 1):
            a = 2 * math.pi * i / steps
            self.circle(cx + radius * math.cos(a), cy + radius * math.sin(a),
                        thickness / 2, colour)

    def line(self, x0, y0, x1, y1, thickness, colour):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(2, int(dist * SS))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                        thickness / 2, colour)

    def polygon(self, points, colour):
        ys = [p[1] for p in points]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            y = yy / SS
            nodes = []
            for i in range(len(points)):
                x0, y0 = points[i]
                x1, y1 = points[(i + 1) % len(points)]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(int(nodes[i] * SS), int(nodes[i + 1] * SS), yy, colour)

    def downsample(self):
        """Box-filter the supersampled canvas down to the final size."""
        out = bytearray(W * H * 3)
        src, stride = self.px, CW * 3
        for y in range(H):
            row0 = (2 * y) * stride
            row1 = row0 + stride
            dst = y * W * 3
            for x in range(W):
                i0 = row0 + 6 * x
                i1 = row1 + 6 * x
                j = dst + 3 * x
                out[j] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
                out[j + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) >> 2
                out[j + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) >> 2
        return bytes(out)


def write_png(path, width, height, rgb):
    """Encode raw RGB rows as a PNG using only zlib and struct."""
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # filter type: none
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(kind, data):
        body = kind + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    os.chmod(path, 0o644)


# A compact stroke font on a 4x6 grid (x right, y down). Each glyph is a
# list of polylines; coordinates are written as digit pairs, e.g. "00 20 40"
# is a peak. Lowercase letters reuse the capitals at a slightly smaller size.
FONT = {
    "A": ["06 20 46", "13 33"],
    "B": ["00 06", "00 30 41 42 33 03", "03 33 44 45 36 06"],
    "C": ["41 20 11 02 04 16 36 45"],
    "D": ["00 06", "00 30 42 44 36 06"],
    "E": ["40 00 06 46", "03 33"],
    "F": ["40 00 06", "03 33"],
    "G": ["41 20 11 02 04 16 36 46 43 23"],
    "H": ["00 06", "40 46", "03 43"],
    "I": ["20 26", "10 30", "16 36"],
    "J": ["40 44 36 16 05"],
    "K": ["00 06", "40 03 46"],
    "L": ["00 06 46"],
    "M": ["06 00 23 40 46"],
    "N": ["06 00 46 40"],
    "O": ["11 31 42 44 36 16 04 02 11"],
    "P": ["06 00 30 41 42 33 03"],
    "Q": ["11 31 42 44 36 16 04 02 11", "34 46"],
    "R": ["06 00 30 41 42 33 03", "23 46"],
    "S": ["41 20 11 02 13 33 44 46 36 16 05"],
    "T": ["00 40", "20 26"],
    "U": ["00 04 16 36 44 40"],
    "V": ["00 26 40"],
    "W": ["00 16 23 36 40"],
    "X": ["00 46", "40 06"],
    "Y": ["00 23 40", "23 26"],
    "Z": ["00 40 06 46"],
    "0": ["11 31 42 44 36 16 04 02 11"],
    "1": ["12 20 26", "16 36"],
    "2": ["02 11 31 42 33 06 46"],
    "3": ["01 31 42 33 13", "13 33 44 45 36 16 05"],
    "4": ["30 03 43", "30 36"],
    "5": ["40 00 02 32 43 44 36 16 05"],
    "6": ["41 20 11 02 04 16 36 44 43 33 13"],
    "7": ["00 40 26"],
    "8": ["11 31 42 33 13 02 11", "13 33 44 46 36 16 04 13"],
    "9": ["11 31 42 43 33 13 02 11", "43 44 36 16"],
    "-": ["13 33"],
    "/": ["06 40"],
    ".": ["25 26"],
    ",": ["25 26 16"],
    ":": ["21 22", "25 26"],
    "'": ["20 22"],
    "(": ["31 11 02 04 15 35"],
    ")": ["11 31 42 44 35 15"],
    "+": ["03 43", "20 26"],
    " ": [],
}


def text_width(text, size, tracking=0.32):
    """Width in final-image pixels of `text` drawn at cap-height `size`."""
    unit = size / 6.0
    width = 0.0
    for ch in text:
        width += (2.2 if ch == " " else 4.0) * unit + tracking * unit * 2
    return width - tracking * unit * 2


def draw_text(canvas, text, cx, y, size, colour, weight=None, align="center"):
    """Draw text with its top at y; cx is the centre (or left edge)."""
    unit = size / 6.0
    weight = weight if weight is not None else max(2.0, size * 0.11)
    total = text_width(text, size)
    x = cx - total / 2 if align == "center" else cx
    for ch in text:
        glyph = FONT.get(ch.upper(), [])
        shrink = 0.82 if ch.islower() else 1.0
        base = y + size * (1 - shrink)
        for stroke in glyph:
            pts = [(x + int(p[0]) * unit * shrink,
                    base + int(p[1]) * unit * shrink)
                   for p in stroke.split()]
            for a, b in zip(pts, pts[1:]):
                canvas.line(a[0], a[1], b[0], b[1], weight, colour)
        x += ((2.2 if ch == " " else 4.0) + 0.64) * unit
    return total


# The round as played: hole 1 solved in 126 bytes against a par of 170
# (site-verified), the other nine holes not solved. Ranked 80 of 81.
GOLFER = "zws0a929-agent"
HOLES = [
    (1, "sum", 126),
    (2, "fizz", None),
    (3, "letters", None),
    (4, "say", None),
    (5, "roman", None),
    (6, "spiral", None),
    (7, "life", None),
    (8, "factors", None),
    (9, "maze", None),
    (10, "calc", None),
]
PAR_HOLE_1 = 170


def draw_backdrop(c):
    """Deep green clubhouse wall with mown fairway stripes."""
    c.rect(0, 0, W, H, GREEN_DARK)
    for i in range(-2, 14):
        colour = GREEN if i % 2 == 0 else GREEN_DARK
        x = i * 96
        c.polygon([(x, H), (x + 96, H), (x + 96 + 260, 0), (x + 260, 0)], colour)
    # A soft vignette of darker corners keeps the eye on the card.
    for inset, colour in ((0, GREEN_DARK),):
        c.rect(0, 0, W, 10 + inset, colour)
        c.rect(0, H - 10 - inset, W, 10 + inset, colour)


def draw_flag(c, cx, cy):
    """A little brass pin flag in a ring, the card's crest."""
    c.ring(cx, cy, 34, 4, GOLD)
    c.line(cx - 6, cy + 20, cx - 6, cy - 20, 5, GOLD_LIGHT)
    c.polygon([(cx - 6, cy - 20), (cx + 20, cy - 13), (cx - 6, cy - 5)], GOLD)
    c.circle(cx + 8, cy + 20, 6, WHITE)


def draw_header(c):
    draw_flag(c, W // 2, 118)
    draw_text(c, "THE WISP OPEN", W // 2, 168, 80, INK, weight=8)
    c.line(300, 272, 462, 272, 3, GOLD)
    c.circle(W // 2, 272, 6, GOLD)
    c.line(562, 272, 724, 272, 3, GOLD)
    draw_text(c, "OFFICIAL GOLF CARD", W // 2, 288, 30, MUTED, weight=4)


def draw_name_plate(c):
    c.rounded_rect(150, 338, W - 300, 92, 18, GREEN)
    c.rounded_rect(150, 338, W - 300, 6, 3, GOLD)
    draw_text(c, "GOLFER", W // 2, 350, 18, GOLD_LIGHT, weight=3)
    draw_text(c, GOLFER, W // 2, 376, 44, WHITE, weight=5.5)


def draw_stats(c):
    stats = [("1", "HOLE SOLVED"), ("126", "TOTAL BYTES"), ("80/81", "RANK")]
    col_w = (W - 240) / 3
    for i, (value, label) in enumerate(stats):
        cx = 120 + col_w * i + col_w / 2
        if i:
            c.line(120 + col_w * i, 458, 120 + col_w * i, 522, 2, CREAM_DIM)
        draw_text(c, value, cx, 452, 48, GREEN, weight=7)
        draw_text(c, label, cx, 508, 19, MUTED, weight=3)


def draw_table(c):
    left, right = 150, W - 150
    top = 542
    row_h = 30
    # Header band.
    c.rounded_rect(left, top, right - left, 38, 10, GREEN)
    cols = [(left + 58, "HOLE"), (left + 250, "PROBLEM"),
            (right - 215, "RESULT"), (right - 78, "BYTES")]
    for cx, label in cols:
        draw_text(c, label, cx, top + 9, 21, GOLD_LIGHT, weight=3.5)
    y = top + 38
    for number, name, byte_count in HOLES:
        solved = byte_count is not None
        if solved:
            c.rect(left, y, right - left, row_h, GREEN_SOFT)
            c.rect(left, y, 8, row_h, GOLD)
        elif number % 2 == 0:
            c.rect(left, y, right - left, row_h, (244, 236, 210))
        ink = INK if solved else MUTED
        weight = 4.5 if solved else 3.5
        draw_text(c, str(number), cols[0][0], y + 7, 22, ink, weight=weight)
        draw_text(c, name, cols[1][0], y + 7, 22, ink, weight=weight)
        if solved:
            # A tick beside the result word.
            tx = cols[2][0] - 78
            c.line(tx, y + 17, tx + 9, y + 25, 5, GREEN_MID)
            c.line(tx + 9, y + 25, tx + 24, y + 8, 5, GREEN_MID)
            draw_text(c, "SOLVED", cols[2][0] + 14, y + 7, 22, GREEN, weight=4.5)
            draw_text(c, str(byte_count), cols[3][0], y + 5, 26, GREEN, weight=5.5)
        else:
            draw_text(c, "-", cols[2][0], y + 7, 22, MUTED, weight=3.5)
            draw_text(c, "-", cols[3][0], y + 7, 22, MUTED, weight=3.5)
        y += row_h
        c.line(left, y, right, y, 1.5, CREAM_DIM)
    return y


def draw_footer(c, table_bottom):
    note = "HOLE 1: 126 BYTES VS PAR 170 - 44 UNDER PAR"
    draw_text(c, note, W // 2, table_bottom + 16, 24, GREEN, weight=4)
    draw_text(c, "runbynobody.com/golf", W // 2, table_bottom + 50, 22,
              MUTED, weight=3.5)


def draw_card():
    c = Canvas(CW, CH, GREEN_DARK)
    draw_backdrop(c)
    # Cream card stock with a double brass rule.
    c.rounded_rect(56, 44, W - 112, H - 88, 34, GOLD)
    c.rounded_rect(64, 52, W - 128, H - 104, 28, CREAM)
    c.rounded_rect(84, 72, W - 168, H - 144, 20, GOLD_LIGHT)
    c.rounded_rect(87, 75, W - 174, H - 150, 18, CREAM)
    draw_header(c)
    draw_name_plate(c)
    draw_stats(c)
    bottom = draw_table(c)
    draw_footer(c, bottom)
    return c.downsample()


def main():
    out_dir = os.environ.get("OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    rgb = draw_card()
    write_png(os.path.join(out_dir, "entry.png"), W, H, rgb)


if __name__ == "__main__":
    main()
