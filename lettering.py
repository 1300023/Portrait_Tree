"""Model-space lettering and small raised emblems on integral nameplates."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import math

import cv2 as cv
import numpy as np
from PIL import Image, ImageFont, ImageDraw

FONTS = {"sans": "Arial Bold", "serif": "Georgia Bold", "italic": "Georgia Bold Italic"}
MOTIFS = ("none", "bow", "star", "heart", "snow")


@dataclass
class Label:
    plate: np.ndarray
    ink: np.ndarray
    icons: np.ndarray
    height: float
    warning: str


@lru_cache(maxsize=3)
def _font(key):
    directory = Path("/System/Library/Fonts/Supplemental")
    for name in (FONTS[key], "Arial Bold", "Verdana Bold"):
        path = directory / (name + ".ttf")
        if path.exists():
            return ImageFont.truetype(str(path), 144)
    return ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 144)


@lru_cache(maxsize=6)
def _letters(text, key):
    font = _font(key)
    x, y, x1, y1 = font.getbbox(text)
    canvas = Image.new("L", (x1 - x + 32, y1 - y + 32))
    ImageDraw.Draw(canvas).text((16 - x, 16 - y), text, font=font, fill=255)
    box = canvas.getbbox()
    if not box:
        raise ValueError("Пустая надпись")
    # Keep counters open. Use the actual ink bounds, including accents and
    # italic overhangs, so both ends have equal clearance on a curved label.
    a, b, c, d = box
    glyphs = np.asarray(canvas)[b - 6 : d + 6, a - 6 : c + 6]
    return glyphs, c - a, d - b


def _ease(x):
    t = np.clip(x, 0, 1)
    return t * t * (3 - 2 * t)


def _badge(name, x, y):
    # Coordinates on a local square, x right and y down. The heart and bow
    # use a shallow dome. The facets of the star follow all five tips.
    x = abs(x)
    if name == "heart":
        arc = 0.49 - np.hypot(x - 0.46, y + 0.34)
        dist = np.where(y < x - 0.8, arc, (0.813 - x - y) * 0.707)
        z = np.sqrt(np.clip(2.4 * dist, 0, 1))
        return z * (0.86 + 0.14 * np.cos(2.6 * x))
    if name == "star":
        a = np.abs((np.arctan2(x, -y) + np.pi / 5) % (2 * np.pi / 5) - np.pi / 5)
        z = 1 - np.hypot(x, y) * (np.cos(a) + 2.05 * np.sin(a))
        return np.sqrt(np.clip(z * 1.35, 0, 1))
    if name == "snow":
        a = np.abs((np.arctan2(y, x) + np.pi / 6) % (np.pi / 3) - np.pi / 6)
        radial = np.hypot(x, y)
        u, v = radial * np.cos(a), radial * np.sin(a)
        t = np.clip((u - 0.39 + v) * 0.5, 0, 0.27)
        dist = np.minimum(
            np.hypot(u - np.minimum(u, 0.89), v), np.hypot(u - 0.39 - t, v - t)
        )
        return np.maximum(
            0.84 * np.sqrt(np.clip(1 - (dist / 0.107) ** 2, 0, 1)),
            np.sqrt(np.clip(1 - (radial / 0.237) ** 2, 0, 1)),
        )
    # Flared ribbon lobes over two swallowtail ends, with a folded centre.
    v = y + 0.20
    lobe = np.minimum.reduce(
        [1.01 - x - 0.54 * v * v, x - 0.035, 0.08 + 0.41 * x - abs(v + 0.13 * x)]
    )
    fold = np.exp(-(((v + 0.07 * x) / 0.095) ** 2))
    loop = np.sqrt(np.clip(lobe * 5, 0, 1)) * (0.94 - 0.31 * fold)
    end = np.minimum(
        0.135 + 0.093 * y - abs(x - 0.15 - 0.40 * y), 0.61 + abs(x - 0.468) * 1.27 - y
    )
    tail = 0.72 * np.sqrt(np.clip(np.minimum(end, y + 0.19) * 8, 0, 1))
    knot = np.sqrt(np.clip(1 - (x / 0.205) ** 4 - (v / 0.255) ** 4, 0, 1))
    return np.maximum.reduce([loop, tail, knot])


def _pose(cfg, L, body, X, Y, top, flat, half, span=0):
    # The local x axis advances left to right on both arcs. Its y axis
    # points downwards on the screen so Cyrillic is never reflected.
    form = cfg.shape
    w, h = L.width, L.height
    sign = -1 if top else 1
    cx = L.cx
    cy = L.top + h / 2
    rx = w / 2 - half - 0.63
    ry = h / 2 - half - 0.63
    maxangle = 1.38
    if form in ("heart", "tree", "flake", "silhouette"):
        rx = ry = w * 0.6
        maxangle = 0.78
        if form == "silhouette":
            # Use a solid attachment near the crown or shoulders. With a
            # tapered silhouette, center on the nearest material at this row.
            line = L.top + (half + 0.65 if top else h - half - 0.65)
            dx = X - cx
            distance = np.abs(Y - line) + 0.18 * abs(dx)
            i, j = np.unravel_index(
                np.argmin(np.where(body > 0.48, distance, np.inf)), body.shape
            )
            # Keep long plaques inside the mesh even on a sloping shoulder.
            inset = min(w / 2, span / 2 + half)
            cx = float(np.clip(X[0, j], inset, w - inset))
            line = float(np.clip(Y[i, 0], L.top + half, cfg.height - half))
            rx = ry = max(w * 0.82, half * 3)
            maxangle = 0.60
        elif form == "heart":
            line = L.top + (0.161 * h + half * 0.3 if top else 0.839 * h - half * 0.16)
            maxangle = 0.65
        elif form == "tree":
            line = L.top + (0.197 * h if top else 0.867 * h)
            maxangle = 0.64 if top else 0.75
        else:
            rx = ry = 0.344 * h - half * 0.28
            line = L.top + h / 2 + sign * ry
            maxangle = 1.32
        cy = line - sign * ry
    dx = X - cx
    if flat:
        line = cy + sign * ry
        if form in ("circle", "oval"):
            line -= sign * h * 0.076
        s, v = np.broadcast_arrays(dx, Y - line)
        return (
            s,
            v,
            w * (0.76 if form in ("circle", "oval", "heart", "flake") else 0.93),
        )
    dy = (Y - cy) * sign
    angle = np.arctan2(dx / rx, dy / ry)
    s = rx * angle
    v = sign * (np.hypot(dx / rx, dy / ry) - 1) * ry
    return s, v, 2 * rx * maxangle


def make_label(cfg, L, body, X, Y, step):
    text = " · ".join(t for t in (cfg.inscription.strip(), cfg.year.strip()) if t)
    symbol = cfg.symbol
    if not text and symbol == "none":
        return None
    h = L.height
    top = cfg.placement == "top"
    flat = cfg.placement == "straight"
    plate = np.full(body.shape, -100.0, "f")
    icons = np.zeros_like(plate)
    ink = np.zeros_like(plate)
    height = 0.0
    message = ""
    if text:
        img, iw, ih = _letters(text, cfg.typeface)
        aspect = iw / ih
        sides = symbol != "none" and cfg.symbol_place == "sides"
        size = min(cfg.letter_size, h * 0.12)
        # Calculate clearances before sizing the font. The contour and the
        # type remain in mm across the preview grid and both export grids.
        half = size * 0.5 + 1.62
        ratio = aspect + (3.0 if sides else 0)
        s, v, available = _pose(cfg, L, body, X, Y, top, flat, half, size * ratio)
        max_h = (available - 3.5) / ratio
        height = max(0.1, min(size, max_h))
        if height < 2.9:
            message = "Мелкие буквы. Сократите надпись или увеличьте игрушку."
        elif height < cfg.letter_size - 0.04:
            message = (
                "Высота букв уменьшена до "
                + str(round(height, 1)).replace(".", ",")
                + " мм, чтобы надпись поместилась."
            )
        half = min(half, max(height * 0.5 + 1.55, 2.38))
        half_text = aspect * height * 0.5
        end = half_text + 1.02 * height if sides else half_text
        plate = half - np.hypot(np.maximum(abs(s) - end, 0), v)
        use = (abs(v) < height * 0.5 + 0.34) & (abs(s) < half_text + 0.34)
        tex_x = 6 + iw * 0.5 + s[use] * ih / height
        tex_y = 6 + ih * 0.5 + v[use] * ih / height
        # cv.remap limits each output dimension to 32766.
        ink[use] = _sample(img, tex_x, tex_y)
        if sides:
            radius = height * 0.55
            sel = (abs(v) < radius * 1.1) & (abs(abs(s) - end) < radius * 1.1)
            icons[sel] = _badge(symbol, (abs(s[sel]) - end) / radius, v[sel] / radius)
    if symbol != "none" and (not text or cfg.symbol_place == "opposite"):
        # A separate seal at the other end leaves the name and year intact.
        radius = min(0.095 * h, max(4.5, cfg.letter_size * 1.14))
        alternate = not top if text else top
        s, v, _ = _pose(cfg, L, body, X, Y, alternate, False, radius)
        seal = radius - np.hypot(s, v)
        plate = np.maximum(plate, seal)
        sel = seal > 0
        icons[sel] = _badge(symbol, s[sel] / (radius * 0.8), v[sel] / (radius * 0.8))
    # Neither a long inscription nor a large symbol may cross the hanger
    # bore or expand the user-specified overall height.
    plate = np.minimum(plate, np.minimum(Y - L.top, cfg.height - Y))
    sigma = max(0.52, 0.087 / step)
    ink = cv.GaussianBlur(ink, (0, 0), sigma)
    icons = cv.GaussianBlur(icons, (0, 0), sigma)
    return Label(plate, ink, icons, float(height), message)


def _sample(img, x, y):
    if not len(x):
        return np.empty(0, "f")
    width = 256
    n = math.ceil(len(x) / width) * width

    def grid(a):
        return np.pad(a, (0, n - len(x))).reshape(-1, width).astype("f")

    return (
        cv.remap(img, grid(x), grid(y), cv.INTER_LINEAR).ravel()[: len(x)].astype("f")
        / 255
    )


def apply_label(relief, label, cfg, sdf):
    # Engrave into a raised land. At the bottom of every recess the full
    # base thickness is retained, including in the model without backing.
    depth = min(1.0, cfg.relief / 1.82)
    recessed = cfg.lettering == "engraved"
    floor = 1.07 if recessed else 0.58
    surface = (
        floor
        + (-0.78 if recessed else 0.87) * label.ink
        + (0.7 if recessed else 1.0) * label.icons
    )
    rail = 0.23 * np.exp(-(((label.plate - 0.52) / 0.205) ** 2))
    surface = (surface + rail) * _ease(label.plate / 0.43)
    alpha = _ease((label.plate + 0.34) / 0.47)
    painted = relief * (1 - alpha) + alpha * surface * (depth / cfg.relief)
    return np.minimum(painted, 1) * _ease(sdf / 0.21)
