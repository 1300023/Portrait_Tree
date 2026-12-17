"""Parametric ornament outlines in millimetres. Y increases towards the foot."""

from dataclasses import dataclass

import cv2 as cv
import numpy as np

from borders import circle_band, outline_band

FORMS = ("circle", "silhouette", "oval", "heart", "tree", "flake")


@dataclass(frozen=True)
class Layout:
    width: float
    height: float
    top: float
    border: float
    # Portrait window in model coordinates, before conversion to image pixels.
    cx: float
    cy: float
    diameter: float


def layout(cfg, box):
    top = cfg.hole + 5.0
    h = cfg.height - top
    form = cfg.shape
    border = min(2.0, h * 0.031) if form != "silhouette" or cfg.backing else 0
    if cfg.rim != "plain":
        border = cfg.rim_width
    if form == "silhouette":
        w = box[2] * (h - 2 * border) / box[3] + 2 * border
    else:
        w = h * dict(circle=1.0, oval=0.81, heart=1.09, tree=1.0, flake=1.0)[form]
    y = top + h / 2
    extent = max(w, h) / 2
    if form in ("tree", "flake"):
        border = min(border, 0.116 * h)
        extent = h * (0.334 if form == "tree" else 0.344)
        if form == "tree":
            y = top + 0.588 * h
    if form == "heart":
        y = top + 0.47 * h
    return Layout(w, h, top, border, w / 2, y, 2 * (extent - border))


def _poly(points, X, Y, step, radius):
    # Rasterize with fractional vertex positions before rounding the corners.
    coords = (np.asarray(points) - [X[0, 0], Y[0, 0]]) / step
    mask = np.zeros((len(Y), X.size), "uint8")
    cv.fillPoly(mask, [np.rint(coords * 256).astype("i")], 1, shift=8)
    dist = _distance(mask, step)
    return cv.GaussianBlur(dist, (0, 0), max(0.4, radius / step))


def _distance(mask, step):
    return (
        cv.distanceTransform(mask, cv.DIST_L2, 5)
        - cv.distanceTransform(1 - mask, cv.DIST_L2, 5)
        + 0.5
        - mask
    ) * step


def _heart(L, X, Y, step):
    t = np.linspace(0, 1, 100)[:, None]

    def arc(a, b, c, d):
        return (
            (1 - t) ** 3 * a
            + 3 * (1 - t) ** 2 * t * b
            + 3 * (1 - t) * t * t * c
            + t**3 * d
        )

    side = np.vstack(
        (
            arc([0, 0.146], [0.18, -0.126], [0.5, 0.008], [0.5, 0.297]),
            arc([0.5, 0.297], [0.5, 0.55], [0.265, 0.725], [0, 1.0]),
        )
    )
    pts = np.vstack((side, side[::-1] * [-1, 1]))
    pts[:, 1] = (pts[:, 1] - pts[:, 1].min()) / np.ptp(pts[:, 1])
    return _poly(pts * [L.width, L.height] + [L.cx, L.top], X, Y, step, 0.42)


def _tree(L, X, Y, step):
    side = np.array(
        [
            (0, 0),
            (0.298, 0.345),
            (0.202, 0.32),
            (0.419, 0.593),
            (0.32, 0.566),
            (0.50, 0.89),
            (0.142, 0.89),
            (0.142, 1.0),
            (0, 1.0),
        ]
    )
    pts = np.vstack((side, side[::-1] * [-1, 1]))
    return _poly(pts * [L.width, L.height] + [L.cx, L.top], X, Y, step, 0.56)


def _flake(L, X, Y):
    # Identical sectors with stout central spines, two pairs of forks and
    # rounded ends. Each spine overlaps the central ring all the way through.
    dx, dy = X - L.cx, Y - L.cy
    a = np.abs((np.arctan2(dx, -dy) + np.pi / 6) % (np.pi / 3) - np.pi / 6)
    d = np.hypot(dx, dy) / L.height
    u, v = d * np.cos(a), d * np.sin(a)

    def twig(start, end, w):
        x, y = start
        ex, ey = end[0] - x, end[1] - y
        slide = np.clip(((u - x) * ex + (v - y) * ey) / (ex**2 + ey**2), 0, 1)
        return w - np.hypot(u - x - ex * slide, v - y - ey * slide)

    sdf = np.maximum.reduce(
        [
            twig((0.29, 0), (0.473, 0), 0.027),
            twig((0.353, 0), (0.419, 0.088), 0.018),
            twig((0.420, 0), (0.467, 0.054), 0.016),
            twig((0.271, 0.154), (0.339, 0.196), 0.021),
        ]
    )
    return sdf * L.height


def _star(x, y, size):
    # Fold five pairs of facets about their tip-to-centre lines.
    a = np.abs((np.arctan2(x, -y) + np.pi / 5) % (2 * np.pi / 5) - np.pi / 5)
    d = np.hypot(x, y) / size
    return np.sqrt(np.clip(1.0 - d * (np.cos(a) + 2.12 * np.sin(a)), 0, 1))


def frame(cfg, L, X, Y, step, guide=False):
    """Return outside, aperture and border relief, including the branch tips."""
    dx, dy = X - L.cx, Y - L.cy
    h, w, b = L.height, L.width, L.border
    disk = h / 2 - np.hypot(dx, dy)
    form = cfg.shape
    if form == "circle":
        z = (
            None
            if cfg.rim == "plain"
            else circle_band(cfg.rim, b, disk, dx, dy, h / 2, step)
        )
        return disk, disk - b, z
    if form == "oval":
        rho = np.hypot(dx / (w / 2), dy / (h / 2))
        outside = (
            (1 - rho)
            * np.maximum(0.5, rho)
            / np.maximum(0.00001, np.hypot(dx / (w / 2) ** 2, dy / (h / 2) ** 2))
        )
        outside = np.minimum(outside, w / 2)
    elif form == "heart":
        outside = _heart(L, X, Y, step)
    else:
        r = L.diameter / 2 + b
        disk = r - np.hypot(dx, dy)
        tip = _tree(L, X, Y, step) if form == "tree" else _flake(L, X, Y)
        outside = np.maximum(tip, disk)
        # A low fillet on the branches surrounds the portrait bezel.
        branch = 0.48 * np.exp(-(((outside - 0.69) / 0.42) ** 2)) + 0.18 * np.clip(
            outside / 0.8, 0, 1
        )
        if form == "tree":
            star = _star(dx, Y - L.top - 0.16 * h, 0.091 * h)
            branch = np.maximum(branch, star)
            for x, y in [(0.22, 0.31), (0.36, 0.555), (0.425, 0.843)]:
                dot = np.hypot(abs(dx) - x * w, Y - L.top - y * h) / (0.016 * h)
                branch = np.maximum(
                    branch, 0.88 * np.sqrt(np.clip(1 - dot * dot, 0, 1))
                )
        else:
            branch = np.maximum(branch, 0.68 * np.clip(outside / (h * 0.027), 0, 1))
        if cfg.rim == "plain":
            z = 0.88 * np.exp(-(((disk - 0.50 * b) / (0.31 * b)) ** 2))
        else:
            z = circle_band(cfg.rim, b, disk, dx, dy, r, step)
        z = np.maximum(z, branch * np.clip(0.5 - disk / 0.35, 0, 1))
        return outside, disk - b, z
    picture = outside - b
    if guide:
        return outside, picture, None
    if cfg.rim == "plain":
        z = np.exp(-(((outside - 0.50 * b) / (0.30 * b)) ** 2))
    else:
        z = outline_band(cfg.rim, b, picture, step)
    return outside, picture, z
