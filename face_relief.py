"""Estimate a person's face surface, then blend photo detail into printable relief.

The triangle indices and feature contours follow MediaPipe Face Mesh.
Contour indices adapted from MediaPipe face_mesh_connections.py
Copyright 2021 The MediaPipe Authors, Apache License 2.0 (models/LICENSE.txt).
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2 as cv
import numpy as np


# Ordered contours in the landmark model. The projected positions always come
# from the current input. No canonical head shape is pasted onto the subject.
EYES = (
    (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246),
    (263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466),
)
BROWS = (
    (46, 53, 52, 65, 55, 107, 66, 105, 63, 70),
    (276, 283, 282, 295, 285, 336, 296, 334, 293, 300),
)
LIPS = (
    61,
    146,
    91,
    181,
    84,
    17,
    314,
    405,
    321,
    375,
    291,
    409,
    270,
    269,
    267,
    0,
    37,
    39,
    40,
    185,
)
NOSE = (168, 45, 220, 115, 48, 64, 98, 97, 2, 326, 327, 294, 278, 344, 440, 275)
IRISES = ((469, 470, 471, 472), (474, 475, 476, 477))


@dataclass
class FaceSurface:
    roi: tuple
    points: np.ndarray
    weight: np.ndarray
    shape: np.ndarray
    focus: np.ndarray
    accent: np.ndarray


@lru_cache(maxsize=1)
def _topology():
    path = Path(__file__).resolve().parent / "models" / "canonical_face_model.obj"
    faces = [
        [int(v.split("/")[0]) - 1 for v in line.split()[1:]]
        for line in path.read_text().splitlines()
        if line.startswith("f ")
    ]
    return np.asarray(faces, dtype=np.int32)


def landmarks(session, rgb, face):
    x, y, w, h = map(float, face[:4])
    if min(w, h) < 48:
        return None
    eyes = face[4:8].reshape(2, 2)
    dx, dy = eyes[1] - eyes[0]
    angle = float(np.degrees(np.arctan2(dy, dx)))
    center = (x + w * 0.5, y + h * 0.49)
    candidates = []
    # Alignment happens in a temporary crop. Invert it before blending, to keep
    # the original tilt. Median over scales limits small registration errors.
    for size in (1.55, 1.47, 1.63):
        scale = 256 / (size * max(w, h))
        mat = cv.getRotationMatrix2D(center, angle, scale)
        mat[:, 2] += 128 - np.array(center)
        tile = cv.warpAffine(rgb, mat, (256, 256), borderMode=cv.BORDER_REFLECT_101)
        outputs = session.run(
            ["Identity", "Identity_1"], {"input_12": tile[None].astype("f") / 255}
        )
        xyz = outputs[0].reshape(478, 3)
        score = float(outputs[1].item())
        if not np.isfinite(score) or score < 1.5 or not np.isfinite(xyz).all():
            continue
        xyz[:, :2] = cv.transform(xyz[None, :, :2], cv.invertAffineTransform(mat))[0]
        xyz[:, 2] /= scale
        # Reject a neighbouring face, an extreme pose or an implausible fit.
        error = np.linalg.norm(xyz[[468, 473], :2] - eyes, axis=1).max()
        span = np.linalg.norm(xyz[468, :2] - xyz[473, :2])
        if error > 0.16 * h or not 0.16 * h < span < 0.72 * h:
            continue
        if np.linalg.norm(xyz[1, :2] - face[8:10]) > 0.2 * h:
            continue
        candidates.append(xyz)
    if len(candidates) < 2:
        return None
    return np.median(candidates, axis=0).astype("f")


def _rasterize(points, size):
    # Barycentric interpolation in the camera plane with a Z buffer keeps
    # visible surfaces in front when a cheek or nose overlaps another triangle.
    zbuf = np.full((size, size), -np.inf, "f")
    for a, b, c in points[_topology()]:
        x0 = max(0, int(np.ceil(min(a[0], b[0], c[0]))))
        y0 = max(0, int(np.ceil(min(a[1], b[1], c[1]))))
        x1 = min(size, int(max(a[0], b[0], c[0])) + 1)
        y1 = min(size, int(max(a[1], b[1], c[1])) + 1)
        bx, by, bz = b - a
        cx, cy, cz = c - a
        det = bx * cy - cx * by
        if x1 <= x0 or y1 <= y0 or abs(det) < 0.001:
            continue
        dx = np.arange(x0, x1, dtype="f")[None, :] - a[0]
        dy = np.arange(y0, y1, dtype="f")[:, None] - a[1]
        u = (cy * dx - cx * dy) / det
        v = (bx * dy - by * dx) / det
        inside = (u >= -1e-5) & (v >= -1e-5) & (u + v <= 1.00001)
        tile = zbuf[y0:y1, x0:x1]
        np.maximum(tile, -(a[2] + u * bz + v * cz), where=inside, out=tile)
    return zbuf


def _blur(array, sigma):
    return cv.GaussianBlur(array, (0, 0), sigma, borderType=cv.BORDER_REPLICATE)


def mesh_surface(session, rgb, face):
    pts = landmarks(session, rgb, face)
    if pts is None:
        return None
    return surface_from_points(rgb.shape, pts)


def surface_from_points(image_shape, pts):
    # Fixed internal resolution makes smoothing proportional to facial size.
    size = 448
    lo = pts[:468, :2].min(axis=0)
    hi = pts[:468, :2].max(axis=0)
    length = float(max(hi - lo)) * 1.12
    origin = (lo + hi) * 0.5 - length * 0.5
    scale = size / length
    p = pts.copy()
    p[:, :2] -= origin
    p *= scale
    depth = _rasterize(p, size)
    valid = np.isfinite(depth)
    if valid.mean() < 0.15:
        return None
    # Smooth triangulation facets. Normalized convolution keeps the cheek edge
    # independent of the arbitrary height outside the face.
    support = valid.astype("f")
    z = np.where(valid, depth, 0)
    z = _blur(z, 5.5) / np.maximum(_blur(support, 5.5), 0.001)
    edge = cv.distanceTransform(valid.astype("uint8"), cv.DIST_L2, 5)
    opacity = np.clip((edge - 1) / 36, 0, 1)
    opacity = opacity**2 * (3 - 2 * opacity)
    # Compress the large drop towards the temples more than the centre.
    # This preserves the projection of the nose within a few mm of relief.
    unit = np.linalg.norm(p[468, :2] - p[473, :2])
    mid = -float(np.median(p[[33, 133, 362, 263, 168, 2, 13, 14], 2]))
    shape = 0.636 + 0.37 * np.tanh((z - mid) / (unit * 0.56))

    def region(paths, margin, softness):
        out = np.zeros_like(z)
        for group in paths:
            cv.fillPoly(out, [np.rint(p[list(group), :2]).astype("int32")], 1)
        if margin:
            k = 2 * margin + 1
            out = cv.dilate(out, cv.getStructuringElement(cv.MORPH_ELLIPSE, (k, k)))
        return _blur(out, softness)

    eyes = region(EYES, 7, 5)
    brows = region(BROWS, 6, 6)
    mouth = region([LIPS], 6, 6)
    nose = region([NOSE], 5, 6)
    iris = region(IRISES, 0, 1.8) * region(EYES, 0, 1.6)
    focus = np.maximum.reduce([eyes, brows, mouth, nose * 0.85])
    # Delicate incisions follow the actual upper lids and inner lip boundary.
    lines = np.zeros_like(z)
    for group in [
        EYES[0][8:] + (33,),
        EYES[1][8:] + (263,),
        (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308),
    ]:
        cv.polylines(lines, [np.rint(p[list(group), :2]).astype("int32")], False, 1, 2)
    accent = 0.076 * _blur(lines, 1.75) + 0.038 * iris

    x0, y0 = np.maximum(0, np.floor(origin).astype(int))
    x1, y1 = np.minimum(
        [image_shape[1], image_shape[0]], np.ceil(origin + length).astype(int)
    )
    if x1 <= x0 or y1 <= y0:
        return None

    def project(array):
        mat = np.array(
            [
                [scale, 0, (x0 - origin[0]) * scale],
                [0, scale, (y0 - origin[1]) * scale],
            ],
            "f",
        )
        return cv.warpAffine(
            array,
            mat,
            (int(x1 - x0), int(y1 - y0)),
            flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP,
        )

    return FaceSurface(
        np.s_[y0:y1, x0:x1],
        pts,
        project(opacity),
        project(shape),
        project(focus),
        project(accent),
    )
