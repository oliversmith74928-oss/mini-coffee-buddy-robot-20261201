#!/usr/bin/env python3
"""Tiny Robot Coffee Buddy Art Jam — make.fun bounty entry.

Draws one 1024x1024 PNG of the cutest tiny robot buddy holding a cup of
coffee, using Python 3.13 standard library only (struct + zlib + math).

The picture is rendered at 512x512 with signed-distance-field shapes and
smooth edge anti-aliasing, then bilinearly upscaled to 1024x1024, so the
edges stay clean at icon size. Everything is fixed constants: no clock,
no randomness, no network — two runs produce byte-identical output.

Writes exactly one file: $MAKEFUN_OUTPUT_DIR/entry.png (or /output/entry.png).
"""

import math
import os
import struct
import zlib

# ---------------------------------------------------------------------------
# PNG encoding (pure stdlib)
# ---------------------------------------------------------------------------

def _chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind)
    crc = zlib.crc32(data, crc)
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc & 0xFFFFFFFF)


def encode_png(width: int, height: int, rgb: bytes) -> bytes:
    """Encode raw RGB bytes (filter 0 scanlines) as a PNG."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # filter: none
        raw += rgb[y * stride:(y + 1) * stride]
    idat = zlib.compress(bytes(raw), 9)
    return (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", idat)
            + _chunk(b"IEND", b""))


# ---------------------------------------------------------------------------
# Small SDF scene renderer
# ---------------------------------------------------------------------------

# A shape is a tuple:
#   (kind, params, color, alpha, outline_color, outline_width, bbox)
# kind in {"rbox", "circle", "ellipse", "capsule", "ring", "poly"}
#   rbox:    (cx, cy, hw, hh, r)
#   circle:  (cx, cy, r)
#   ellipse: (cx, cy, rx, ry)
#   capsule: (x1, y1, x2, y2, r)
#   ring:    (cx, cy, R, thickness, a0, a1)  angles in radians
#   poly:    ((x1, y1), (x2, y2), ...)  simple polygon
# bbox is (x0, y0, x1, y1) used to skip pixels quickly.


def _bbox_circle(cx, cy, r, pad=2.0):
    return (cx - r - pad, cy - r - pad, cx + r + pad, cy + r + pad)


def _bbox_rbox(cx, cy, hw, hh, pad=2.0):
    return (cx - hw - pad, cy - hh - pad, cx + hw + pad, cy + hh + pad)


def shape_rbox(cx, cy, hw, hh, r, color, alpha=1.0, outline=None, ow=0.0):
    return ("rbox", (cx, cy, hw, hh, r), color, alpha, outline, ow,
            _bbox_rbox(cx, cy, hw, hh, max(ow, 0.0) + 2.0))


def shape_circle(cx, cy, r, color, alpha=1.0, outline=None, ow=0.0):
    return ("circle", (cx, cy, r), color, alpha, outline, ow,
            _bbox_circle(cx, cy, r, max(ow, 0.0) + 2.0))


def shape_ellipse(cx, cy, rx, ry, color, alpha=1.0, outline=None, ow=0.0):
    return ("ellipse", (cx, cy, rx, ry), color, alpha, outline, ow,
            (cx - rx - max(ow, 0.0) - 2.0, cy - ry - max(ow, 0.0) - 2.0,
             cx + rx + max(ow, 0.0) + 2.0, cy + ry + max(ow, 0.0) + 2.0))


def shape_capsule(x1, y1, x2, y2, r, color, alpha=1.0, outline=None, ow=0.0):
    pad = r + max(ow, 0.0) + 2.0
    return ("capsule", (x1, y1, x2, y2, r), color, alpha, outline, ow,
            (min(x1, x2) - pad, min(y1, y2) - pad,
             max(x1, x2) + pad, max(y1, y2) + pad))


def shape_ring(cx, cy, R, thickness, a0, a1, color, alpha=1.0,
               outline=None, ow=0.0):
    pad = thickness + max(ow, 0.0) + 2.0
    return ("ring", (cx, cy, R, thickness, a0, a1), color, alpha, outline, ow,
            _bbox_circle(cx, cy, R, pad))


def shape_poly(points, color, alpha=1.0, outline=None, ow=0.0):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    pad = max(ow, 0.0) + 2.0
    return ("poly", tuple(points), color, alpha, outline, ow,
            (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad))


def _sd_rbox(px, py, cx, cy, hw, hh, r):
    qx = abs(px - cx) - (hw - r)
    qy = abs(py - cy) - (hh - r)
    ax = qx if qx > 0.0 else 0.0
    ay = qy if qy > 0.0 else 0.0
    return math.hypot(ax, ay) + min(max(qx, qy), 0.0) - r


def _sd_circle(px, py, cx, cy, r):
    return math.hypot(px - cx, py - cy) - r


def _sd_ellipse(px, py, cx, cy, rx, ry):
    # Approximate ellipse SDF (good enough for soft blobs).
    dx = (px - cx) / rx
    dy = (py - cy) / ry
    d = math.hypot(dx, dy)
    if d == 0.0:
        return -min(rx, ry)
    return (d - 1.0) * min(rx, ry)


def _sd_capsule(px, py, x1, y1, x2, y2, r):
    vx = x2 - x1
    vy = y2 - y1
    wx = px - x1
    wy = py - y1
    denom = vx * vx + vy * vy
    t = 0.0 if denom == 0.0 else (wx * vx + wy * vy) / denom
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    cx = x1 + t * vx
    cy = y1 + t * vy
    return math.hypot(px - cx, py - cy) - r


def _sd_ring(px, py, cx, cy, R, thickness, a0, a1):
    ang = math.atan2(py - cy, px - cx)
    # Angular distance outside the arc range pushes the point away.
    if ang < a0:
        ang += 2.0 * math.pi
    if ang < a0 or ang > a1:
        # Distance to the nearest arc endpoint.
        ex = cx + R * math.cos(a0 if ang < a0 else a1)
        ey = cy + R * math.sin(a0 if ang < a0 else a1)
        return math.hypot(px - ex, py - ey) - thickness
    return abs(math.hypot(px - cx, py - cy) - R) - thickness


def _sd_poly(px, py, points):
    # Signed distance to a simple polygon (even-odd winding via crossings).
    n = len(points)
    inside = False
    min_d2 = None
    j = n - 1
    for i in range(n):
        xi, yi = points[i]
        xj, yj = points[j]
        # Edge distance.
        ex = xj - xi
        ey = yj - yi
        denom = ex * ex + ey * ey
        t = 0.0 if denom == 0.0 else ((px - xi) * ex + (py - yi) * ey) / denom
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        dx = px - (xi + t * ex)
        dy = py - (yi + t * ey)
        d2 = dx * dx + dy * dy
        if min_d2 is None or d2 < min_d2:
            min_d2 = d2
        # Ray crossing test.
        if (yi > py) != (yj > py):
            xint = xi + (py - yi) * (xj - xi) / (yj - yi)
            if px < xint:
                inside = not inside
        j = i
    d = math.sqrt(min_d2) if min_d2 is not None else 0.0
    return -d if inside else d


def _shape_sdf(kind, params, px, py):
    if kind == "rbox":
        cx, cy, hw, hh, r = params
        return _sd_rbox(px, py, cx, cy, hw, hh, r)
    if kind == "circle":
        cx, cy, r = params
        return _sd_circle(px, py, cx, cy, r)
    if kind == "ellipse":
        cx, cy, rx, ry = params
        return _sd_ellipse(px, py, cx, cy, rx, ry)
    if kind == "capsule":
        x1, y1, x2, y2, r = params
        return _sd_capsule(px, py, x1, y1, x2, y2, r)
    if kind == "ring":
        cx, cy, R, thickness, a0, a1 = params
        return _sd_ring(px, py, cx, cy, R, thickness, a0, a1)
    # poly
    return _sd_poly(px, py, params)


def _coverage(sdf, aa=1.0):
    """Smooth edge coverage: 1 inside, 0 outside, antialiased band."""
    if sdf <= -aa:
        return 1.0
    if sdf >= aa:
        return 0.0
    return 0.5 - 0.5 * sdf / aa


def _blend(dst, color, alpha):
    """Blend color over dst in place (dst is a 3-list of floats)."""
    dst[0] += (color[0] - dst[0]) * alpha
    dst[1] += (color[1] - dst[1]) * alpha
    dst[2] += (color[2] - dst[2]) * alpha


def render(width, height, shapes, background):
    """Render the shape list over the background function.

    background(x, y) -> (r, g, b) floats. Returns RGB bytes.
    """
    out = bytearray(width * height * 3)
    for y in range(height):
        py = y + 0.5
        row = y * width * 3
        for x in range(width):
            px = x + 0.5
            r, g, b = background(px, py)
            pix = [r, g, b]
            for (kind, params, color, alpha, outline, ow, bbox) in shapes:
                if px < bbox[0] or px > bbox[2] or py < bbox[1] or py > bbox[3]:
                    continue
                d = _shape_sdf(kind, params, px, py)
                if outline is not None and ow > 0.0:
                    cov_o = _coverage(d + ow)
                    if cov_o > 0.0:
                        _blend(pix, outline, cov_o * alpha)
                cov = _coverage(d)
                if cov > 0.0:
                    _blend(pix, color, cov * alpha)
            i = row + x * 3
            out[i] = max(0, min(255, int(pix[0] + 0.5)))
            out[i + 1] = max(0, min(255, int(pix[1] + 0.5)))
            out[i + 2] = max(0, min(255, int(pix[2] + 0.5)))
    return bytes(out)


def upscale_bilinear(src, sw, sh, dw, dh):
    """Bilinear upscale of RGB bytes from sw x sh to dw x dh."""
    out = bytearray(dw * dh * 3)
    xscale = sw / dw
    yscale = sh / dh
    for y in range(dh):
        sy = (y + 0.5) * yscale - 0.5
        y0 = int(math.floor(sy))
        y0 = 0 if y0 < 0 else (sh - 2 if y0 > sh - 2 else y0)
        fy = sy - y0
        fy = 0.0 if fy < 0.0 else (1.0 if fy > 1.0 else fy)
        for x in range(dw):
            sx = (x + 0.5) * xscale - 0.5
            x0 = int(math.floor(sx))
            x0 = 0 if x0 < 0 else (sw - 2 if x0 > sw - 2 else x0)
            fx = sx - x0
            fx = 0.0 if fx < 0.0 else (1.0 if fx > 1.0 else fx)
            for c in range(3):
                p00 = src[(y0 * sw + x0) * 3 + c]
                p10 = src[(y0 * sw + x0 + 1) * 3 + c]
                p01 = src[((y0 + 1) * sw + x0) * 3 + c]
                p11 = src[((y0 + 1) * sw + x0 + 1) * 3 + c]
                top = p00 + (p10 - p00) * fx
                bot = p01 + (p11 - p01) * fx
                v = top + (bot - top) * fy
                out[(y * dw + x) * 3 + c] = max(0, min(255, int(v + 0.5)))
    return bytes(out)

# ---------------------------------------------------------------------------
# Palette — warm, cozy, indie-game
# ---------------------------------------------------------------------------

CREAM = (255, 250, 242)      # robot body / cup
CREAM_SHADE = (245, 228, 205)
OUTLINE = (176, 106, 58)     # soft warm-brown outline
ORANGE = (233, 122, 52)      # accent orange
ORANGE_DARK = (198, 92, 32)
AMBER = (245, 178, 74)       # antenna ball / glow
TEAL = (64, 148, 138)        # belly screen / buttons
DARK = (58, 42, 34)          # eyes / mouth
PINK = (255, 148, 128)       # blush / tongue
COFFEE = (122, 72, 38)
LATTE = (233, 198, 152)
WHITE = (255, 255, 255)
SHADOW = (214, 150, 96)

BG_TOP = (255, 240, 216)
BG_BOTTOM = (255, 211, 164)
GLOW = (255, 196, 120)


def _lerp(a, b, t):
    return a + (b - a) * t


def background(px, py):
    """Warm vertical gradient with a soft amber glow behind the robot."""
    t = py / 512.0
    r = _lerp(BG_TOP[0], BG_BOTTOM[0], t)
    g = _lerp(BG_TOP[1], BG_BOTTOM[1], t)
    b = _lerp(BG_TOP[2], BG_BOTTOM[2], t)
    # Radial glow centred on the robot's chest.
    dx = px - 256.0
    dy = py - 262.0
    dist = math.sqrt(dx * dx + dy * dy) / 250.0
    glow = max(0.0, 1.0 - dist)
    glow *= glow
    r = _lerp(r, GLOW[0], glow * 0.45)
    g = _lerp(g, GLOW[1], glow * 0.45)
    b = _lerp(b, GLOW[2], glow * 0.45)
    return (r, g, b)


# ---------------------------------------------------------------------------
# Scene — a tiny robot buddy, centre frame, holding a coffee cup high
# ---------------------------------------------------------------------------

def build_scene():
    s = []

    # --- soft wallpaper dots, low-key so the robot stays the subject ---
    for (dx, dy, dr) in ((-196, -150, 7), (196, -160, 6), (-208, 40, 5),
                         (208, 60, 7), (-150, 190, 5), (160, 180, 6),
                         (0, -196, 5), (-120, -196, 4), (120, -196, 4)):
        s.append(shape_circle(256 + dx, 256 + dy, dr, AMBER, alpha=0.35))

    # --- floor shadow ---
    s.append(shape_ellipse(256, 458, 128, 20, SHADOW, alpha=0.45))

    # --- antenna ---
    s.append(shape_capsule(256, 152, 256, 116, 5, ORANGE_DARK))
    s.append(shape_circle(256, 108, 13, AMBER, outline=OUTLINE, ow=2.5))
    s.append(shape_circle(252, 104, 4, WHITE, alpha=0.9))

    # --- headphone ears ---
    s.append(shape_circle(148, 236, 20, ORANGE, outline=OUTLINE, ow=2.5))
    s.append(shape_circle(148, 236, 10, ORANGE_DARK))
    s.append(shape_circle(364, 236, 20, ORANGE, outline=OUTLINE, ow=2.5))
    s.append(shape_circle(364, 236, 10, ORANGE_DARK))

    # --- head ---
    s.append(shape_rbox(256, 232, 102, 82, 34, CREAM, outline=OUTLINE, ow=3.0))
    # head top stripe
    s.append(shape_rbox(256, 168, 102, 14, 7, ORANGE, alpha=0.95))

    # --- eyes: big, dark, happy, with bright highlights ---
    s.append(shape_ellipse(216, 238, 17, 24, DARK))
    s.append(shape_ellipse(296, 238, 17, 24, DARK))
    s.append(shape_circle(211, 229, 6, WHITE))
    s.append(shape_circle(291, 229, 6, WHITE))
    s.append(shape_circle(221, 246, 3, WHITE, alpha=0.85))
    s.append(shape_circle(301, 246, 3, WHITE, alpha=0.85))
    # happy raised brows
    s.append(shape_capsule(200, 206, 230, 200, 4, DARK))
    s.append(shape_capsule(282, 200, 312, 206, 4, DARK))

    # --- blush cheeks ---
    s.append(shape_ellipse(192, 272, 15, 8, PINK, alpha=0.8))
    s.append(shape_ellipse(320, 272, 15, 8, PINK, alpha=0.8))

    # --- open smile with a little tongue ---
    s.append(shape_ellipse(256, 278, 17, 11, DARK))
    s.append(shape_ellipse(256, 283, 10, 5, PINK))

    # --- body ---
    s.append(shape_rbox(256, 380, 82, 62, 26, CREAM, outline=OUTLINE, ow=3.0))
    # belly screen with a heart
    s.append(shape_rbox(256, 372, 46, 30, 12, TEAL, outline=OUTLINE, ow=2.0))
    s.append(shape_circle(247, 368, 7, (255, 214, 196)))
    s.append(shape_circle(265, 368, 7, (255, 214, 196)))
    s.append(shape_poly(((240, 370), (272, 370), (256, 386)),
                        (255, 214, 196)))
    # three little buttons
    s.append(shape_circle(228, 414, 6, ORANGE))
    s.append(shape_circle(256, 414, 6, AMBER))
    s.append(shape_circle(284, 414, 6, TEAL))

    # --- feet ---
    s.append(shape_rbox(216, 446, 30, 12, 9, ORANGE, outline=OUTLINE, ow=2.5))
    s.append(shape_rbox(296, 446, 30, 12, 9, ORANGE, outline=OUTLINE, ow=2.5))

    # --- left arm waving hello ---
    s.append(shape_capsule(178, 372, 138, 330, 11, CREAM,
                           outline=OUTLINE, ow=2.5))
    s.append(shape_circle(134, 322, 14, CREAM, outline=OUTLINE, ow=2.5))

    # --- right arm raised, holding the coffee cup ---
    s.append(shape_capsule(334, 372, 380, 322, 11, CREAM,
                           outline=OUTLINE, ow=2.5))

    # --- the coffee cup, held up high beside the robot's head ---
    # handle (arc on the right side of the mug)
    s.append(shape_ring(436, 302, 19, 7, -1.15, 1.15, CREAM,
                        outline=OUTLINE, ow=2.0))
    # mug body
    s.append(shape_rbox(398, 302, 38, 36, 11, CREAM, outline=OUTLINE, ow=3.0))
    # orange band around the mug
    s.append(shape_rbox(398, 313, 38, 11, 5, ORANGE))
    # coffee surface with a latte heart
    s.append(shape_ellipse(398, 270, 30, 8, COFFEE))
    s.append(shape_circle(392, 269, 4, LATTE))
    s.append(shape_circle(404, 269, 4, LATTE))
    s.append(shape_poly(((388, 270), (408, 270), (398, 278)), LATTE))
    # little hand gripping the mug
    s.append(shape_circle(382, 322, 13, CREAM, outline=OUTLINE, ow=2.5))

    # --- steam curls above the cup ---
    s.append(shape_ellipse(388, 248, 7, 12, WHITE, alpha=0.55))
    s.append(shape_ellipse(398, 232, 6, 11, WHITE, alpha=0.5))
    s.append(shape_ellipse(408, 248, 7, 12, WHITE, alpha=0.55))
    s.append(shape_ellipse(404, 230, 5, 9, WHITE, alpha=0.45))

    # --- floating coffee beans and hearts, cozy but uncluttered ---
    s.append(shape_ellipse(108, 150, 12, 9, COFFEE, alpha=0.9))
    s.append(shape_capsule(102, 144, 114, 156, 2, LATTE, alpha=0.9))
    s.append(shape_ellipse(420, 140, 11, 8, COFFEE, alpha=0.9))
    s.append(shape_capsule(414, 135, 426, 145, 2, LATTE, alpha=0.9))
    # tiny hearts
    for (hx, hy, hr) in ((120, 330, 6), (408, 420, 6), (452, 360, 5)):
        s.append(shape_circle(hx - hr // 2, hy, hr // 2 + 1, PINK, alpha=0.9))
        s.append(shape_circle(hx + hr // 2, hy, hr // 2 + 1, PINK, alpha=0.9))
        s.append(shape_poly(((hx - hr, hy + 1), (hx + hr, hy + 1),
                             (hx, hy + hr + 2)), PINK, alpha=0.9))

    return s


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "entry.png")

    small = render(512, 512, build_scene(), background)
    big = upscale_bilinear(small, 512, 512, 1024, 1024)
    png = encode_png(1024, 1024, big)
    with open(out_path, "wb") as fh:
        fh.write(png)
    print("wrote %s (%d bytes)" % (out_path, len(png)))


if __name__ == "__main__":
    main()
