"""Refine primary-view depth using corresponding landmarks from other poses."""

from dataclasses import dataclass, replace
import base64

import cv2 as cv
import numpy as np

from face_relief import landmarks, surface_from_points, _topology
from portrait import decode, detect_face, _session, InputError

MAX_VIEWS = 4


@dataclass
class Reference:
    name: str
    thumb: str
    points: np.ndarray


def read_view(item):
    raw = decode(base64.b64decode(item["data"]))
    rgb = raw[:, :, :3]
    if min(rgb.shape[:2]) < 96 or max(rgb.shape[:2]) > min(rgb.shape[:2]) * 5:
        raise InputError("Нужен более крупный портрет.")
    face, count = detect_face(rgb)
    if count != 1:
        raise InputError("Нужно одно хорошо видимое лицо на снимке.")
    if min(face[2:4]) < 90:
        raise InputError("Лицо слишком маленькое. Возьмите фото крупнее.")
    pts = landmarks(_session("face_landmarks"), rgb, face)
    if pts is None:
        raise InputError("Не удалось определить черты. Попробуйте меньший поворот.")
    x, y, w, h = face[:4]
    size = 1.38 * max(w, h)
    mat = np.float32([[1, 0, -x - w / 2 + size / 2], [0, 1, -y - h / 2 + size / 2]]) * (
        144 / size
    )
    tile = cv.warpAffine(rgb, mat, (144, 144), borderMode=cv.BORDER_REFLECT_101)
    thumb = base64.b64encode(
        cv.imencode(".jpg", cv.cvtColor(tile, cv.COLOR_RGB2BGR))[1]
    ).decode()
    return Reference(item["name"], thumb, pts)


def _align(primary, other):
    # Robustly estimate a weak-perspective camera from the relatively rigid
    # regions. Avoid using the moving lips, jaw or pupils to infer head pose.
    ids = [
        10,
        151,
        9,
        8,
        168,
        6,
        197,
        195,
        5,
        4,
        1,
        98,
        327,
        33,
        133,
        362,
        263,
        70,
        300,
        127,
        356,
        234,
        454,
        93,
        323,
        116,
        345,
        50,
        280,
        101,
        330,
        205,
        425,
        123,
        352,
        117,
        346,
        118,
        347,
        100,
        329,
        36,
        266,
    ]
    a, b = primary[ids].astype("d"), other[ids].astype("d")
    unit = np.linalg.norm(a[13] - a[16])
    weights = np.ones(len(a))
    for _ in range(4):
        ca = np.average(a, axis=0, weights=weights)
        cb = np.average(b, axis=0, weights=weights)
        x, y = a - ca, b - cb
        u, s, vt = np.linalg.svd((x * weights[:, None]).T @ y)
        if np.linalg.det(u @ vt) < 0:
            u[:, -1] *= -1
            s[-1] *= -1
        rotation = u @ vt
        scale = s.sum() / max(1e-8, np.sum(x * x * weights[:, None]))
        if scale <= 0 or unit < 1:
            raise InputError("Не удалось совместить лица.")
        residual = np.linalg.norm(x @ rotation - y / scale, axis=1) / unit
        weights = 1 / (1 + (residual / 0.048) ** 2)
    if np.median(residual) > 0.105:
        raise InputError("Слишком сильно отличаются поза или мимика.")
    # In-plane tilt does not supply depth information.
    angle = np.degrees(np.arccos(np.clip(rotation[2, 2], -1, 1)))
    if angle < 5:
        raise InputError("Почти тот же ракурс. Нужен поворот головы в сторону.")
    if angle > 65:
        raise InputError("Поворот слишком большой. Попробуйте фото в три четверти.")
    return rotation, primary - ca, (other - cb) / scale, unit, int(round(angle))


def fuse(points, views, strength):
    """Solve for the depth along each primary ray. Preserve primary XY exactly."""
    votes = []
    numerator = np.zeros(len(points))
    denominator = np.zeros(len(points))
    for view in views:
        try:
            r, source, target, unit, angle = _align(points, view.points)
        except InputError as e:
            votes.append({"error": str(e)})
            continue
        votes.append({"angle": angle})
        # The first two columns are image-plane observations. Keep the third
        # (inferred depth) as a weak prior. Limit influence from occluded points.
        residual = target - source @ r
        lateral = residual[:, :2] @ np.array([-r[2, 1], r[2, 0]])
        confidence = 1 / (
            1
            + (lateral / (0.042 * unit)) ** 2
            + (np.linalg.norm(residual, axis=1) / (0.14 * unit)) ** 4
        )
        weight = np.array([1.0, 1.0, 0.14])
        numerator += confidence * (residual @ (weight * r[2]))
        denominator += confidence * np.sum(weight * r[2] ** 2)
    if not denominator.any() or strength == 0:
        return points, votes
    dz = numerator / (0.18 + denominator)
    # Regularize only the correction on the triangle graph. Preserve fine
    # features from the main expression even if another view has a smile.
    links = _topology()
    a, b = links.ravel(), links[:, [1, 2, 0]].ravel()
    a, b = np.r_[a, b], np.r_[b, a]
    counts = np.bincount(a, minlength=len(points))
    for _ in range(3):
        avg = np.bincount(a, weights=dz[b], minlength=len(points)) / np.maximum(
            1, counts
        )
        dz = 0.56 * dz + 0.44 * avg
    result = points.copy()
    cap = 0.105 * unit
    result[:468, 2] += cap * np.tanh(dz[:468] / cap) * (strength / 100)
    return result, votes


def with_views(photo, views, strength):
    if not views:
        return photo, []
    if photo.sculpt is None:
        return photo, [
            {"error": "В основном кадре не определены черты лица."} for _ in views
        ]
    pts = photo.sculpt.points
    merged, stats = fuse(pts, views, strength)
    if pts is merged:
        return photo, stats
    surface = surface_from_points(photo.alpha.shape, merged)
    return replace(photo, sculpt=surface), stats
