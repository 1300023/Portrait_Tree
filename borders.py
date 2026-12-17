"""Ornamental bands in physical coordinates, sampled on the relief grid."""

import cv2 as cv
import numpy as np


# Length of one complete repeat, expressed in band widths.
PITCH = {
    "braid": 3.15,
    "knit": 0.50,
    "cord": 0.54,
    "pearls": 1.02,
    "laurel": 0.73,
    "snow": 1.32,
    "flowers": 1.04,
}


def _round(squared):
    return np.sqrt(np.clip(1 - squared, 0, 1))


def _period(x):
    return x - np.floor(x + 0.5)


def _bead(x, y, radius):
    return _round((x * x + y * y) / radius**2)


def _plait(s, v):
    # Three round cords, each passing above then below its neighbours. Search
    # a short stretch of each strand so the cross section stays round on bends.
    z = np.zeros_like(v)
    for i in range(3):
        q = (s + i / 3) * (2 * np.pi)
        # Iteratively project onto the strand centreline in local coordinates.
        a = q.copy()
        for _ in range(3):
            slope = 0.28 * np.cos(a)
            a += ((q - a) * 0.25 + (v - 0.28 * np.sin(a)) * slope) / (0.25 + slope**2)
        r2 = ((q - a) ** 2 * 0.25 + (v - 0.28 * np.sin(a)) ** 2) / 0.181**2
        top = 0.44 + 0.23 * np.sin(2 * a)
        core = _round(r2)
        strand = (top + 0.33 * core) * np.clip(core * 3, 0, 1)
        z = np.maximum(z, strand)
    return z


def _knit(x, v):
    # A rib of interlocking wool loops. Paired, bowed half-stitches have
    # opposite slopes and tuck under the next stitch near the outer edge.
    y = np.abs(v) - 0.235
    z = np.zeros_like(v)
    for i in (-0.5, 0, 0.5):
        d = x + i
        u = 0.80 * d + 0.60 * y
        w = 0.80 * y - 0.60 * d + 0.05 - 0.53 * u * u
        stitch = _round((u / 0.358) ** 2 + (w / 0.144) ** 2)
        yarn = 0.047 * np.cos(2 * np.pi * (u * 5.7 + w * 2.7))
        z = np.maximum(z, stitch * (0.84 - 0.60 * u + yarn))
    return z + 0.1 * _round((v / 0.47) ** 2)


def _leaf(x, v):
    # Two opposed lobes with a soft curved midrib and incised veins.
    z = 0.31 * _round((v / 0.052) ** 2)
    for sign in (-1, 1):
        for i in (-0.73, 0, 0.73):
            u = x + i + sign * 0.095
            w = sign * v - 0.22
            a = (0.83 * u + 0.558 * w) / 0.373
            b = (-0.558 * u + 0.83 * w + 0.043 - 0.060 * a * a) / 0.147
            lobe = _round(a * a + np.abs(b) ** 1.55)
            z = np.maximum(z, lobe * (1.15 - 0.45 * np.exp(-((b / 0.17) ** 2))))
    return z


def _snow(x, v):
    # Fold all six arms onto a common axis. Rounded linear ridges for the
    # stems and branches keep each spoke connected even at small sizes.
    r = np.hypot(x, v)
    angle = _period(np.arctan2(v, x) * 3 / np.pi) * np.pi / 3
    a = r * np.cos(angle)
    b = r * np.abs(np.sin(angle))
    main = _round(((a - np.minimum(a, 0.358)) ** 2 + b * b) / 0.046**2)
    t = np.clip((a - 0.18 + b) * 0.5, 0, 0.111)
    branch = _round(((a - 0.18 - t) ** 2 + (b - t) ** 2) / 0.038**2)
    z = np.maximum(0.75 * main, 0.68 * branch)
    z = np.maximum(z, _bead(x, v, 0.113))
    return np.maximum(z, 0.74 * _bead(np.abs(x) - 0.66, v, 0.11))


def _flower(x, v):
    r = np.hypot(x, v)
    a = _period(np.arctan2(v, x) * 4 / np.pi) * np.pi / 4
    petals = _round(
        ((r * np.cos(a) - 0.258) / 0.169) ** 2 + (r * np.sin(a) / 0.092) ** 2
    )
    medallion = np.maximum(0.84 * petals, _bead(x, v, 0.14))
    dots = _bead(np.abs(x) - 0.52, np.abs(v) - 0.236, 0.101)
    return np.maximum(medallion, 0.68 * dots)


def profile(name, s, v):
    """Normalized elevation at repeat s and transverse offset -0.5..0.5."""
    x = _period(s) * PITCH[name]
    if name == "braid":
        z = _plait(s, v)
    elif name == "knit":
        z = _knit(x, v)
    elif name == "cord":
        phase = s - 0.49 * np.arcsin(np.clip(v * 2.12, -1, 1))
        z = _round((v / 0.474) ** 2) * (0.36 + 0.64 * _round((_period(phase) * 2) ** 2))
    elif name == "laurel":
        z = _leaf(x, v)
    else:
        rails = 0.48 * _round(((abs(v) - 0.434) / 0.055) ** 2)
        if name == "pearls":
            z = np.maximum(_bead(x, v, 0.343), 0.53 * _bead(abs(x) - 0.51, v, 0.122))
        elif name == "snow":
            z = _snow(x, v)
        else:
            z = _flower(x, v)
        z = np.maximum(z, rails)
    edge = np.clip((0.50 - abs(v)) * 18, 0, 1)
    return np.clip(0.12 + 0.88 * z, 0, 1) * edge * edge * (3 - 2 * edge)


def _band(name, width, distance, arc, length, step):
    count = max(4, round(length / (width * PITCH[name])))
    strip = abs(distance) < width / 2
    z = np.zeros(distance.shape, "f")
    phase = (arc[strip] / length * count) % 1
    z[strip] = profile(name, phase, distance[strip] / width)
    return cv.GaussianBlur(z, (0, 0), max(0.45, 0.085 / step))


def circle_band(name, width, radial, dx, dy, radius, step):
    r = radius - width / 2
    return _band(
        name, width, radial - width / 2, np.arctan2(dx, -dy) * r, 2 * np.pi * r, step
    )


def _resample(p, step):
    p = np.vstack((p, p[0])).astype("d")
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    a = np.linspace(0, d[-1], max(24, int(round(d[-1] / step))), endpoint=False)
    return np.column_stack([np.interp(a, d, p[:, i]) for i in range(2)]), d[-1]


def outline_band(name, width, edge, step):
    """Wrap the pattern around the external contour, excluding internal holes.

    Offset the centre curve into the free space surrounding the portrait.
    Spreading repeats along its arclength keeps the pitch stable on shoulders
    and straight edges. The hanging loop is attached after this operation.
    """
    half = width * 0.5
    contour = cv.findContours(
        (edge > -half).astype("uint8"), cv.RETR_EXTERNAL, cv.CHAIN_APPROX_NONE
    )[0]
    curve = max(contour, key=cv.contourArea)[:, 0, :]
    # Keep direction consistent with the circular frame.
    if cv.contourArea(curve, oriented=True) < 0:
        curve = curve[::-1]
    # Filter pixel stair-steps and round tight corners in a periodic domain.
    points, _ = _resample(curve, 1)
    sigma = 0.18 * width / step
    k = int(np.ceil(sigma * 4))
    padded = np.pad(points, ((k, k), (0, 0)), mode="wrap")
    points = cv.GaussianBlur(padded, (1, 2 * k + 1), sigma)[k:-k]
    points, _ = _resample(points, 1)
    points = np.roll(points, -np.argmin(points[:, 1]), axis=0)
    pts, length = _resample(points, 0.55)
    n = len(pts)
    # Label pixels by their nearest curve sample, then refine the nearest
    # point analytically along the tangent. This avoids phase quantization.
    pixels = np.rint(pts).astype("i")
    index = np.full(edge.shape, -1, "i")
    index[pixels[:, 1], pixels[:, 0]] = np.arange(n)
    _, labels = cv.distanceTransformWithLabels(
        (index < 0).astype("uint8"), cv.DIST_L2, 5, labelType=cv.DIST_LABEL_PIXEL
    )
    lookup = np.zeros(int(labels.max()) + 1, "i")
    lookup[labels[index >= 0]] = index[index >= 0]
    region = (edge > -1.15 * width) & (edge < 0.15 * width)
    yy, xx = np.nonzero(region)
    ids = lookup[labels[region]]
    xy = np.column_stack([xx, yy])
    speed = length / n
    tang = np.roll(pts, -3, axis=0) - np.roll(pts, 3, axis=0)
    tang /= np.maximum(1e-8, np.linalg.norm(tang, axis=1, keepdims=True))
    for _ in range(2):
        delta = np.sum((xy - pts[ids]) * tang[ids], axis=1) / speed
        ids = (ids + np.rint(delta).astype("i")) % n
    local = xy - pts[ids]
    phase = np.sum(local * tang[ids], axis=1) + ids * speed
    across = tang[ids, 0] * local[:, 1] - tang[ids, 1] * local[:, 0]
    # The actual offset contour bounds the pattern even where a strand of
    # hair makes a very sharp turn. Blend into the backing at these ends.
    offset = edge + half
    offset[region] = np.clip(
        across * step, offset[region] - 0.09 * width, offset[region] + 0.09 * width
    )
    arc = np.zeros(edge.shape, "f")
    arc[region] = phase * step
    z = _band(name, width, offset, arc, length * step, step)
    return z * np.clip(np.minimum(-edge, width + edge) / 0.28, 0, 1)
