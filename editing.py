"""Non-destructive, crop-independent brush strokes in original image coordinates."""

from dataclasses import replace
import cv2 as cv
import numpy as np
from portrait import portrait_layers, smooth, ease, norm, circle_layout, InputError
from ornament_forms import layout, frame


def bounds(raw, crop):
    h, w = raw.shape[:2]
    return np.rint(np.clip(crop or [0, 0, 1, 1], 0, 1) * [w, h, w, h]).astype(int)


def _brush(stroke, shape, raw_shape, frame):
    h, w = shape
    ih, iw = raw_shape[:2]
    x, y, x1, y1 = frame
    pts = np.asarray(stroke["points"], dtype="f")
    if (
        pts.ndim != 2
        or pts.shape[1] != 2
        or not (1 <= len(pts) <= 10000)
        or not np.isfinite(pts).all()
    ):
        raise InputError("Не удалось прочитать штрих кисти.")
    pts = (pts.clip(0, 1) * [iw, ih] - [x, y]) * [w / (x1 - x), h / (y1 - y)]
    radius = max(1, float(stroke["radius"]) * max(iw, ih) * w / (x1 - x))
    # Work in the stroke bounds only. Distance to the whole polyline makes a
    # slow drag equal to a fast one; accumulating click samples distorts depth.
    padding = radius + 3
    lo = np.floor(pts.min(axis=0) - padding).astype(int).clip(0, [w, h])
    hi = np.ceil(pts.max(axis=0) + padding).astype(int).clip(0, [w, h])
    if (hi <= lo).any():
        return None
    d = np.ones(tuple((hi - lo)[::-1]), "uint8")
    xy = np.rint(pts - lo).astype("i")
    cv.polylines(d, [xy], False, 0, 1)
    if len(xy) == 1:
        cv.circle(d, tuple(xy[0]), 0, 0, -1)
    weight = 1 - cv.distanceTransform(d, cv.DIST_L2, 5) / radius
    area = np.s_[lo[1] : hi[1], lo[0] : hi[0]]
    return area, weight, radius


def edit_photo(photo, raw, crop, strokes, cfg):
    if not strokes:
        return photo
    rect = bounds(raw, crop)
    alpha = photo.alpha.copy()
    art, tones = (v.copy() for v in portrait_layers(photo, cfg))
    changed = False
    available = None
    for s in strokes:
        brush = _brush(s, alpha.shape, raw.shape, rect)
        if brush is None:
            continue
        r, w, radius = brush
        tool = s["tool"]
        strength = np.clip(float(s["strength"]) / 100, 0, 1)
        if tool in ("erase", "restore"):
            target = 0
            if tool == "restore":
                if available is None:
                    x, y, x1, y1 = rect
                    available = (
                        cv.resize(raw[y:y1, x:x1, 3], alpha.shape[::-1]).astype("f")
                        / 255
                    )
                target = available[r]
            alpha[r] += ease(w * 4) * strength * (target - alpha[r])
            changed = True
        elif tool in ("raise", "lower"):
            delta = ease(w) * strength * (0.21 if tool == "raise" else -0.21)
            art[r] += delta
            tones[r] += 0.84 * delta
        elif tool == "smooth":
            for plane in (art, tones):
                # Normalized blur keeps removed background out of the relief.
                sigma = max(0.9, 0.18 * radius)
                avg = smooth(plane[r] * alpha[r], sigma) / np.maximum(
                    smooth(alpha[r], sigma), 0.001
                )
                plane[r] += ease(w * 1.6) * strength * (avg - plane[r])
        else:
            raise InputError("Неизвестный тип кисти.")
    box = photo.box
    if changed:
        solid = (alpha > 0.47).astype("uint8")
        box = cv.boundingRect(solid)
        if min(box[2:]) < 24 or solid.sum() < 200:
            raise InputError("Оставьте часть портрета. Последний штрих отменён.")
    return replace(photo, alpha=alpha, box=box, artwork=(art, tones.clip(0, 1)))


def edit_preview(photo, raw, crop, cfg, mask_mode):
    h, w = photo.alpha.shape
    x, y, x1, y1 = bounds(raw, crop)
    rgb = cv.resize(raw[y:y1, x:x1, :3], (w, h), interpolation=cv.INTER_AREA)
    alpha = photo.alpha[:, :, None]
    masked = rgb * 0.36 + np.float32([90, 87, 116])
    visible = photo.alpha > 0.47
    if cfg.shape != "silhouette":
        left, top, side = circle_layout(photo)
        if cfg.shape in ("heart", "oval"):
            design = layout(cfg, photo.box)
            step = design.diameter / side
            margin = int(np.ceil((design.border + 3) / step))
            xgrid = (
                np.arange(-margin, w + margin, dtype="f")[None, :]
                - left
                - side / 2
                + 0.5
            ) * step + design.cx
            ygrid = (
                np.arange(-margin, h + margin, dtype="f")[:, None]
                - top
                - side / 2
                + 0.5
            ) * step + design.cy
            _, portrait_mask, _ = frame(cfg, design, xgrid, ygrid, step, guide=True)
            inside = portrait_mask[margin : margin + h, margin : margin + w] > 0
        else:
            yy, xx = np.ogrid[:h, :w]
            inside = (xx - left - side / 2) ** 2 + (yy - top - side / 2) ** 2 <= (
                side / 2
            ) ** 2
        visible = visible & inside
    if not visible.any():
        raise InputError("Оставьте часть портрета внутри рамки.")
    if mask_mode:
        foreground = rgb
    else:
        z, _ = portrait_layers(photo, cfg)
        z = smooth(z, max(0.55, max(w, h) / 1050))
        z = 0.14 + 0.86 * norm(z, visible, 0.05, 99.95)
        dy, dx = np.gradient(z * (max(w, h) * cfg.relief / cfg.height))
        length = np.sqrt(1 + dx * dx + dy * dy)
        light = (0.66 + 0.5 * dx + 0.56 * dy) / length
        shade = 0.37 + 0.78 * np.maximum(0, light)
        shade *= np.exp(-3.7 * np.maximum(0, smooth(z, max(w, h) / 115) - z))
        foreground = shade[:, :, None] * np.float32([255, 238, 211])
    color = foreground * alpha + masked * (1 - alpha)
    if cfg.shape != "silhouette":
        color[~inside] = 0.43 * color[~inside] + [46, 46, 54]
        paths = cv.findContours(
            inside.astype("uint8"), cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE
        )[0]
        cv.drawContours(color, paths, -1, (252, 252, 255), max(1, round(w / 540)))
    else:
        paths = cv.findContours(
            (photo.alpha > 0.47).astype("uint8"), cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE
        )[0]
        cv.drawContours(color, paths, -1, (127, 100, 255), max(1, round(w / 600)))
    buf = cv.imencode(
        ".jpg",
        np.uint8(np.clip(color, 0, 255))[:, :, ::-1],
        [cv.IMWRITE_JPEG_QUALITY, 95],
    )[1]
    return buf, [int(x), int(y), int(x1), int(y1), raw.shape[1], raw.shape[0]]
