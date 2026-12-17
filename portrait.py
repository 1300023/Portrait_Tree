"""Локальная обработка фотографии и построение поля высот в миллиметрах."""

from dataclasses import dataclass
from functools import lru_cache
import io
import os
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from face_relief import FaceSurface, mesh_surface
from borders import PITCH, outline_band
from ornament_forms import FORMS, frame, layout
from lettering import Label, make_label, apply_label, FONTS, MOTIFS

# Disable the runtime's uploader before the native library is loaded.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
import onnxruntime as ort  # noqa: E402

register_heif_opener()
ort.disable_telemetry_events()
cv.setNumThreads(4)
ROOT = Path(__file__).resolve().parent


class InputError(Exception):
    pass


def decode(raw):
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.width * im.height > 64_000_000:
                raise InputError("Слишком большой файл. Уменьшите фото до 64 Мп.")
            im.draft("RGB", (2400, 2400))
            # libheif already applies HEIF transform boxes. A few encoders
            # supply only the EXIF tag, which the Pillow plugin resets.
            orient = im.info.get("original_orientation")
            if (
                im.format == "HEIF"
                and orient
                and b"irot" not in raw
                and b"imir" not in raw
            ):
                im.getexif()[274] = orient
            im = ImageOps.exif_transpose(im)
            im.thumbnail((3000, 3000), Image.Resampling.LANCZOS)
            return np.array(im.convert("RGBA"))
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as error:
        raise InputError(
            "Не удалось прочитать фото. Попробуйте JPEG, PNG, WebP или HEIC."
        ) from error


def thumbnail(rgba):
    h, w = rgba.shape[:2]
    s = min(1, 1500 / max(w, h))
    rgb = cv.resize(
        rgba[:, :, :3],
        (max(1, round(w * s)), max(1, round(h * s))),
        interpolation=cv.INTER_AREA,
    )
    return cv.imencode(
        ".jpg", cv.cvtColor(rgb, cv.COLOR_RGB2BGR), [cv.IMWRITE_JPEG_QUALITY, 92]
    )[1].tobytes()


@lru_cache(maxsize=3)
def _session(name):
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 5
    opt.inter_op_num_threads = 1
    opt.enable_cpu_mem_arena = False
    return ort.InferenceSession(
        str(ROOT / "models" / (name + ".onnx")), opt, providers=["CPUExecutionProvider"]
    )


def infer(rgb, name):
    depth = name == "depth"
    step, size = (14, 630) if depth else (32, 736)
    h, w = rgb.shape[:2]
    tw, th = [step * max(8, round(x / max(w, h) * size / step)) for x in (w, h)]
    img = cv.resize(rgb, (tw, th), interpolation=cv.INTER_AREA).astype(np.float32) / 255
    if depth:
        img = (img - np.float32([0.485, 0.456, 0.406])) / np.float32(
            [0.229, 0.224, 0.225]
        )
    else:
        img = img * 2 - 1
    sess = _session(name)
    result = sess.run(
        None,
        {sess.get_inputs()[0].name: np.ascontiguousarray(img.transpose(2, 0, 1)[None])},
    )[0]
    return cv.resize(result.squeeze(), (w, h), interpolation=cv.INTER_CUBIC)


def detect_face(rgb):
    h, w = rgb.shape[:2]
    scale = 736 / max(h, w)
    tw, th = round(w * scale), round(h * scale)
    detector = cv.FaceDetectorYN.create(
        str(ROOT / "models/yunet.onnx"), "", (tw, th), 0.72
    )
    _, faces = detector.detect(cv.resize(rgb, (tw, th))[:, :, ::-1])
    if faces is None:
        return None, 0
    return max(faces, key=lambda a: a[2] * a[3] * a[-1])[:14] / scale, len(faces)


def portrait_crop(rgba, shape):
    """Pick a crop in the original image, before downsampling for inference."""
    h, w = rgba.shape[:2]
    if min(h, w) < 64 or max(h, w) > 8 * min(h, w):
        return None, 0
    face, count = detect_face(rgba[:, :, :3])
    if face is None:
        return None, count
    x, y, fw, fh = map(float, face[:4])
    if min(fw, fh) < 48:
        return None, count
    if shape != "silhouette":
        # Leave space for the corners clipped away by a round frame.
        width = height = min(w, h, max(1.64 * fh, 1.98 * fw))
        cy = y + 0.535 * fh
    else:
        # A silhouette needs room for the crown and hair, rather than a square
        # close-up which would leave a horizontal cut across the forehead.
        width = min(w, max(2.42 * fh, 2.85 * fw))
        bottom = min(h, y + 1.35 * fh)
        height = bottom - max(0, y - 0.92 * fh)
        cy = bottom - height * 0.5
    x0 = float(np.clip(x + 0.5 * fw - width * 0.5, 0, w - width))
    y0 = float(np.clip(cy - height * 0.5, 0, h - height))
    return [x0 / w, y0 / h, (x0 + width) / w, (y0 + height) / h], count


def smooth(arr, sigma):
    # Downsample the broad scales to avoid very large Gaussian kernels.
    if sigma > 4:
        h, w = arr.shape
        k = sigma / 3
        small = cv.resize(
            arr,
            (max(3, round(w / k)), max(3, round(h / k))),
            interpolation=cv.INTER_AREA,
        )
        return cv.resize(smooth(small, 3), (w, h), interpolation=cv.INTER_CUBIC)
    return cv.GaussianBlur(
        arr, (0, 0), max(sigma, 0.25), borderType=cv.BORDER_REPLICATE
    )


def norm(data, mask, lower=0.5, upper=99.5):
    lo, hi = np.percentile(data[mask], [lower, upper]).astype("f")
    return np.clip((data - lo) / max(hi - lo, 0.001), 0, 1)


@dataclass
class Photo:
    alpha: np.ndarray
    tone: np.ndarray
    volume: np.ndarray
    detail: np.ndarray
    face: np.ndarray | None
    box: tuple
    warning: str
    sculpt: FaceSurface | None = None
    artwork: tuple | None = None


def refine_face(rgb, face, volume):
    # A second, tightly framed pass recovers the nose and lips when the scene's
    # foreground/background separation dominates the original depth range.
    h, w = volume.shape
    x, y, fw, fh = map(float, face[:4])
    if fh < 90 or fh > min(h, w) * 0.78:
        return
    cx, cy = x + 0.5 * fw, y + 0.5 * fh
    r = max(0.8 * fh, 0.81 * fw)
    x0, y0 = max(0, round(cx - r)), max(0, round(cy - r))
    x1, y1 = min(w, round(cx + r)), min(h, round(cy + r))
    region = np.s_[y0:y1, x0:x1]
    local = infer(rgb[region], "depth")
    yy, xx = np.ogrid[y0:y1, x0:x1]
    dist = np.hypot((xx - cx) / fw, (yy - cy) / fh).astype("f")
    weight = ease((0.59 - dist) / 0.27)
    # Fade into the full portrait before reaching a clipped crop boundary.
    margin = np.minimum(np.minimum(xx - x0, x1 - xx), np.minimum(yy - y0, y1 - yy))
    weight *= ease(margin / (0.08 * fh))
    patch = norm(local, dist < 0.53, 1, 99.95)
    high = patch - smooth(patch, 0.078 * fh)
    target = 0.30 + 0.56 * patch + 0.14 * high
    volume[region] += 0.72 * weight * (target - volume[region])


def analyse(rgba, crop=None, background=True):
    if crop:
        ih, iw = rgba.shape[:2]
        x, y, x1, y1 = np.rint(np.clip(crop, 0, 1) * [iw, ih, iw, ih]).astype(int)
        rgba = rgba[y:y1, x:x1]
    h, w = rgba.shape[:2]
    if min(h, w) < 64 or max(h, w) > min(h, w) * 5:
        raise InputError(
            "Выберите более крупный участок кадра, не менее 64 пикселей по каждой стороне."
        )
    source_scale = min(1, 1560 / max(h, w))
    rgb = cv.resize(
        rgba[:, :, :3],
        None,
        fx=source_scale,
        fy=source_scale,
        interpolation=cv.INTER_AREA,
    )
    h, w = rgb.shape[:2]
    a = (
        cv.resize(rgba[:, :, 3], (w, h), interpolation=cv.INTER_LINEAR).astype("f")
        / 255
    )
    face, n = detect_face(rgb)
    warning = ""
    if n == 0:
        warning = "Лицо не распознано. Попробуйте обрезать кадр крупнее."
    elif n > 1:
        warning = "В кадре несколько лиц. Выделите нужного человека при кадрировании."
    elif face[2] / source_scale < 170:
        warning = "Лицо на исходном фото небольшое. Для чёткого рельефа лучше взять фото крупнее."
    if background and np.mean(a < 0.1) < 0.01:
        a = infer(rgb, "modnet").clip(0, 1)
    binary = (a > 0.47).astype("uint8")
    count, labels, stats, _ = cv.connectedComponentsWithStats(binary)
    if count < 2 or stats[1:, cv.CC_STAT_AREA].max() < w * h * 0.008:
        raise InputError(
            "Не удалось выделить силуэт. Обрежьте кадр или отключите удаление фона."
        )
    index = stats[1:, cv.CC_STAT_AREA].argmax() + 1
    if face is not None:
        target = labels[
            int(np.clip(face[9], 0, h - 1)), int(np.clip(face[8], 0, w - 1))
        ]
        if target and stats[target, cv.CC_STAT_AREA] > w * h * 0.01:
            index = target
    mask = labels == index
    x, y, bw, bh = stats[index, :4]
    if min(bw, bh) < 24 or bw > bh * 4:
        raise InputError("Силуэт слишком узкий. Попробуйте другой кадр.")
    # Keep one connected subject. The backing will bridge gaps between hair strands.
    alpha = np.minimum(a, cv.dilate(mask.astype("f"), np.ones((7, 7), "uint8")))
    depth = infer(rgb, "depth")
    depth = norm(depth, mask, 2, 99)
    gray = cv.cvtColor(rgb, cv.COLOR_RGB2GRAY).astype("f") / 255
    light = norm(gray, mask)
    feature = np.zeros_like(gray)
    fh = bh * 0.44
    if face is not None:
        fh = face[3]
        # Raise microcontrast locally at the detected eyes, brows, nose and smile.
        yy, xx = np.ogrid[:h, :w]
        for j, (cx, cy) in enumerate(face[4:].reshape(-1, 2)):
            rx, ry = (0.125, 0.092) if j != 2 else (0.10, 0.105)
            feature += np.exp(
                -0.5 * (((xx - cx) / (rx * fh)) ** 2 + ((yy - cy) / (ry * fh)) ** 2)
            )
        np.minimum(feature, 1, out=feature)
    px = max(0.45, bh / 980)
    tone = cv.bilateralFilter(light, 7, 0.07, 2 * px)
    tone = norm(
        0.93 * tone + (0.27 + 0.38 * feature) * (tone - smooth(tone, 0.042 * fh)),
        mask,
        0.1,
        99.9,
    )
    # Large forms come from relative depth. Use luminance only for finer engraving.
    large = smooth(depth, 0.082 * fh)
    volume = 0.18 + 0.64 * depth + 0.43 * (depth - large)
    if face is not None:
        refine_face(rgb, face, volume)
    volume += 0.09 * (smooth(light, 2 * px) - 0.5)
    filtered = smooth(tone, 1.65 * px)
    details = 0.42 * (filtered - smooth(filtered, 0.038 * fh)) + 0.15 * (
        filtered - smooth(filtered, 0.14 * fh)
    )
    details *= 0.50 + 0.46 * feature
    sculpt = None
    if face is not None:
        sculpt = mesh_surface(_session("face_landmarks"), rgb, face)
    return Photo(alpha, tone, volume, details, face, (x, y, bw, bh), warning, sculpt)


@dataclass(frozen=True)
class Settings:
    shape: str = "circle"
    height: float = 120
    base: float = 1.8
    relief: float = 3.2
    hole: float = 4
    detail: float = 75
    levels: int = 12
    backing: bool = True
    style: str = "portrait"
    face_detail: float = 75
    smoothing: float = 55
    rim: str = "plain"
    rim_width: float = 6.0
    inscription: str = ""
    year: str = ""
    placement: str = "bottom"
    typeface: str = "sans"
    letter_size: float = 5
    lettering: str = "raised"
    symbol: str = "none"
    symbol_place: str = "sides"

    def __post_init__(self):
        if self.style not in ("classic", "portrait", "cameo"):
            raise InputError("Неизвестный стиль рельефа.")
        if self.rim != "plain" and self.rim not in PITCH:
            raise InputError("Неизвестный узор ободка.")
        if (
            self.placement not in ("bottom", "top", "straight")
            or self.typeface not in FONTS
            or self.lettering not in ("raised", "engraved")
            or self.symbol not in MOTIFS
            or self.symbol_place not in ("sides", "opposite")
        ):
            raise InputError("Проверьте параметры надписи и декора.")
        if (
            not isinstance(self.inscription, str)
            or len(self.inscription) > 32
            or not all(
                c.isprintable() and (ord(c) < 0x530 or c in "«»–—’“”№…")
                for c in self.inscription
            )
        ):
            raise InputError(
                "Введите до 32 символов кириллицей или латиницей. Декор выбирается отдельно."
            )
        if (
            not isinstance(self.year, str)
            or len(self.year) > 4
            or any(c not in "0123456789" for c in self.year)
        ):
            raise InputError("Для года введите до четырёх цифр.")
        if self.shape not in FORMS or not all(
            lo <= v <= hi
            for lo, v, hi in [
                (50, self.height, 170),
                (1.2, self.base, 4),
                (0.6, self.relief, 6),
                (2, self.hole, 8),
                (0, self.detail, 100),
                (0, self.face_detail, 100),
                (0, self.smoothing, 100),
                (4, self.rim_width, 8),
                (3, self.letter_size, 8),
                (3, self.levels, 32),
            ]
        ):
            raise InputError("Проверьте размеры игрушки.")


@dataclass
class Field:
    # xy of grid sample (0,0) in physical coordinates. Y points down in the image.
    x0: float
    y0: float
    step: float
    sdf: np.ndarray
    relief: np.ndarray
    tone: np.ndarray
    mask: np.ndarray
    cfg: Settings
    center: tuple
    ornament: np.ndarray | None = None
    label: Label | None = None


def ease(x):
    t = x.clip(0, 1)
    return t * t * (3 - 2 * t)


def signed_distance(mask, step):
    inside = (mask > 0).astype("uint8")
    a = cv.distanceTransform(inside, cv.DIST_L2, 5)
    b = cv.distanceTransform(1 - inside, cv.DIST_L2, 5)
    return (a - b + 0.5 - inside) * step


def _largest(mask):
    """Keep one printable component, never attaching parts by a single corner."""
    count, labels, stats, _ = cv.connectedComponentsWithStats(
        mask.astype("uint8"), connectivity=4
    )
    if count < 2:
        raise InputError("Не удалось выделить деталь. Увеличьте портрет в кадре.")
    return labels == (1 + stats[1:, cv.CC_STAT_AREA].argmax())


def _cutout(alpha, step):
    # Close hairline gaps, then open the outline to remove loose strands.
    # Offsets are physical radii, independent of preview/export resolution.
    radius = 0.48
    edge = smooth(signed_distance(alpha > 0.5, step), 0.18 / step)
    closed = signed_distance(edge > -radius, step) - radius
    core = _largest(closed > radius)
    return smooth(signed_distance(core, step) + radius, 0.2 / step)


def _framed_portrait(subject, radial, picture, X, Y, step):
    # Test the joint after eroding it to reject incidental one-pixel contact.
    frame = -picture
    body = np.minimum(radial, np.maximum(frame, subject))
    _, labels = cv.connectedComponents((body > 0.52).astype("uint8"), connectivity=4)
    core = subject > 1.15
    if not core.any():
        raise InputError("Для крепления к рамке нужен более крупный портрет.")
    rim = (frame > 0.52) & (radial > 0.52)
    if np.any(labels[core] == labels[rim][0]):
        return body

    # A portrait on a transparent canvas can float inside the ring. Connect
    # its lower edge to the frame with two short, 2.3 mm wide tabs.
    cols = np.flatnonzero(core.any(axis=0))
    for column in cols[np.rint((len(cols) - 1) * np.array([0.3, 0.7])).astype(int)]:
        y = Y[np.flatnonzero(core[:, column])[-1], 0]
        tab = np.minimum(1.15 - np.abs(X - X[0, column]), Y - y + step)
        body = np.maximum(body, np.minimum(radial, tab))
    return body


def _attach_plates(body, plate, step):
    """Support a standalone inscription or seal over a cut-out."""
    joined = np.maximum(body, plate)
    count, parts = cv.connectedComponents(
        (plate > 0.48).astype("uint8"), connectivity=4
    )
    target = body > 0.48
    anchored = set(np.unique(parts[target]))
    for i in range(1, count):
        if i in anchored:
            continue
        # Find the shortest route from inside this plaque to solid material.
        # Eroding both shapes first avoids relying on hairline contacts.
        distance, nearest = cv.distanceTransformWithLabels(
            (~target).astype("uint8"), cv.DIST_L2, 5, labelType=cv.DIST_LABEL_PIXEL
        )
        y, x = np.unravel_index(
            np.argmin(np.where(parts == i, distance, np.inf)), parts.shape
        )
        y1, x1 = np.argwhere(target & (nearest == nearest[y, x]))[0]
        tab = np.zeros_like(parts, dtype="uint8")
        cv.line(tab, (x, y), (x1, y1), 1, max(2, round(2.2 / step)))
        joined = np.maximum(joined, signed_distance(tab, step))
    return joined


def _open_outline(joined, step):
    """Preserve through-cuts but close tiny pinholes in the segmentation."""
    solid = _largest(joined > 0)
    count, labels, stats, _ = cv.connectedComponentsWithStats(
        (~solid).astype("uint8"), connectivity=4
    )
    fill = stats[:, cv.CC_STAT_AREA] * step**2 < 0.8
    fill[0] = fill[labels[0, 0]] = False
    # Preserve exact subpixel distances along unchanged portions of the edge.
    return np.where(fill[labels], step, np.where(solid, joined, -np.abs(joined)))


def portrait_layers(p, cfg):
    """Return a continuous height map and the corresponding tone artwork."""
    if p.artwork is not None:
        return p.artwork
    detail = cfg.detail / 75
    if cfg.style == "classic":
        return p.volume + detail * p.detail, p.tone
    strength = cfg.smoothing / 100
    cameo = cfg.style == "cameo"
    px = max(0.5, p.box[3] / 980)
    # Separate the large forms from bright/dark photo texture. The stylised
    # relief reduces fabric/hair noise and incises the strongest contours.
    amount = 0.38 + 0.62 * strength if cameo else strength
    clean = p.detail + amount * (smooth(p.detail, px * 3.1) - p.detail)
    volume = p.volume + amount * (smooth(p.volume, px * 2.6) - p.volume)
    tone = p.tone + amount * (smooth(p.tone, px * 2.0) - p.tone)
    if cameo:
        broad = smooth(volume, 6 * px)
        volume = 0.43 + 0.72 * (broad - 0.43) + 1.4 * (volume - broad)
        cut = smooth(tone, px * 4) - tone
        clean = 0.38 * clean - 0.23 * np.maximum(0, cut)
        tone = np.clip((tone - 0.48) * 1.13 + 0.48 - 0.55 * cut, 0, 1)
    height = volume + detail * (1 - 0.46 * amount) * clean
    if p.sculpt is None:
        return height, tone
    m = p.sculpt
    r = m.roi
    strength_face = cfg.face_detail / 75
    weight = m.weight * ease(p.alpha[r])
    # The skin receives broad smoothing. Use the original local contrast
    # around brows, eyelids, nostrils and lips even with strong smoothing.
    main = m.focus
    skin = smooth(p.detail[r], 2.65 * px)
    skin = p.detail[r] + amount * (skin - p.detail[r])
    skin *= 1 - 0.65 * amount
    fine = p.detail[r] * (1 - 0.13 * strength)
    face_texture = skin * (1 - main) * detail + fine * main * strength_face
    mix = 0.76 if cameo else 0.53
    form = (1 - mix) * volume[r] + mix * m.shape
    if cameo:
        # Broad rounded cheeks and deliberately carved features, in the
        # fashion of a struck medallion. Preserve individual expressions.
        form += 0.32 * (m.shape - smooth(m.shape, max(1, p.face[3] * 0.04)))
        face_texture *= 0.48 + 0.38 * main
        face_texture -= strength_face * m.accent
    else:
        face_texture -= 0.38 * strength_face * m.accent
    height[r] += weight * (form + face_texture - height[r])
    local = p.tone[r] - smooth(p.tone[r], max(1.5, p.face[3] * 0.019))
    ink = (strength_face - 1) * 0.52 * local
    if cameo:
        ink += 0.22 * local - 1.6 * strength_face * m.accent
    tone[r] += weight * main * (p.tone[r] + ink - tone[r])
    return height, tone.clip(0, 1)


def _outer_silhouette(mask):
    contours, _ = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise InputError("Силуэт слишком мал. Выберите более крупный план.")
    outer = np.zeros_like(mask)
    cv.drawContours(outer, [max(contours, key=cv.contourArea)], -1, 1, -1)
    return outer


def _decorated_outline(p, cfg, width, top, scale, X, Y):
    # One physical sampling grid for the outline, irrespective of the selected
    # export format. Otherwise rounding around hairs can change the number
    # of stitches by one and move the pattern halfway along the silhouette.
    border = cfg.rim_width
    step = max(0.08, max(width, cfg.height) / 1600)
    x, y = p.box[:2]
    px = np.arange(-2, width + 2 + step, step, dtype="f")
    py = np.arange(top - 2, cfg.height + 2 + step, step, dtype="f")
    mx, my = np.meshgrid(
        (px - border) / scale + float(x) - 0.5,
        (py - top - border) / scale + float(y) - 0.5,
    )
    alpha = cv.remap(p.alpha, mx, my, cv.INTER_LINEAR)
    subject = alpha - 0.5 if cfg.backing else _cutout(alpha, step)
    mask = (subject > 0).astype("uint8")
    outer = _outer_silhouette(mask)
    distance = signed_distance(outer, step)
    edge = smooth(distance, 0.38 / step)
    band = outline_band(cfg.rim, border, edge, step)
    body = smooth(signed_distance(edge + border, step), 0.36 / step)
    if not cfg.backing:
        # Only the outer perimeter grows. Keep the holes in the portrait.
        body = np.minimum(body, np.maximum(subject, -distance + step))
        outer *= mask
    u, v = np.meshgrid((X.ravel() - px[0]) / step, (Y.ravel() - py[0]) / step)
    return (
        cv.remap(body, u, v, cv.INTER_LINEAR, borderValue=-2),
        cv.remap(band, u, v, cv.INTER_LINEAR),
        cv.remap(outer, u, v, cv.INTER_NEAREST),
    )


def circle_layout(p):
    h, w = p.alpha.shape
    y = float(p.box[1])
    side = min(w, h)
    cx, cy = w / 2, h / 2
    if p.face is not None:
        fx, fy, fw, fh = map(float, p.face[:4])
        side = min(side, max(2.42 * fh, 2.8 * fw))
        cx, cy = fx + fw / 2, fy + 0.55 * fh
    # Keep hair and headwear inside the rim when there is room above the face.
    if p.face is not None and 0 <= cy - side / 2 - y < side * 0.14:
        cy = y + side * 0.483
    ix, iy = (
        np.clip(cx - side / 2, 0, w - side),
        np.clip(cy - side / 2, 0, h - side),
    )
    return float(ix), float(iy), float(side)


def field(p, cfg, target=1060):
    # Overall height includes the hanger. Its bore is always outside the picture.
    r = cfg.hole / 2
    outer = r + 2.2
    design = layout(cfg, p.box)
    top, H, W, border = design.top, design.height, design.width, design.border
    framed = cfg.shape != "silhouette"
    x, y, bw, bh = map(float, p.box)
    decorated = cfg.rim != "plain"
    ornament = None
    if framed:
        ix, iy, side = circle_layout(p)
        scale = design.diameter / side
        offset_x = design.cx - design.diameter / 2
        offset_y = design.cy - design.diameter / 2
    else:
        scale = (H - 2 * border) / bh
        ix, iy = x, y
        offset_x, offset_y = border, top + border
    if W > 245:
        raise InputError(
            "Силуэт получается слишком широким. Уменьшите высоту или обрежьте фото."
        )
    step = max(W, cfg.height) / target
    pad = int(np.ceil((outer + 1.5) / step))
    x0 = y0 = -pad * step
    X = (np.arange(round(W / step) + 2 * pad + 1, dtype="f") - pad)[None, :] * step
    Y = (np.arange(round(cfg.height / step) + 2 * pad + 1, dtype="f") - pad)[
        :, None
    ] * step
    map_x, map_y = np.meshgrid(
        ((X - offset_x) / scale + float(ix) - 0.5).ravel(),
        ((Y - offset_y) / scale + float(iy) - 0.5).ravel(),
    )

    def sample(data, interp=cv.INTER_LINEAR):
        return cv.remap(data, map_x, map_y, interp, borderMode=cv.BORDER_CONSTANT)

    alpha = sample(p.alpha)
    if framed:
        radial, picture, ornament = frame(cfg, design, X, Y, step)
        alpha = np.where(picture > 0, alpha, 0)
        body, anchor = radial, W / 2
        if not cfg.backing:
            subject = _cutout(alpha, step)
            alpha *= subject > 0
    else:
        if decorated:
            body, ornament, mask = _decorated_outline(p, cfg, W, top, scale, X, Y)
            alpha *= mask
        elif cfg.backing:
            # Rounded, solid backing without flecks or unintended pinholes.
            m = _outer_silhouette((alpha > 0.5).astype("uint8"))
            alpha *= m
            edge = smooth(signed_distance(m, step), 0.38 / step)
            body = smooth(signed_distance(edge + border, step), 0.36 / step)
        else:
            body = _cutout(alpha, step)
            alpha *= body > 0
        body = np.minimum(body, np.minimum(Y - top, cfg.height - Y))
        # Attach above the centre of mass, close to the top of the head.
        cols = np.sum(body > 0, axis=0)
        mid = np.average(X[0], weights=cols)
        roof = np.argmax(body > 0, axis=0) * step + y0
        score = roof + 0.16 * np.abs(X[0] - mid)
        score[cols == 0] = np.inf
        anchor = float(X[0, score.argmin()])
    anchor_y = max(
        top, float(Y[np.argmax(body[:, np.argmin(np.abs(X[0] - anchor))] > 0), 0])
    )
    # Join the hanger to the final rim. Cutting the aperture afterwards
    # would leave a zero-distance seam across the root of the hanger.
    solid = body
    if framed and not cfg.backing:
        solid = _framed_portrait(subject, radial, picture, X, Y, step)
    bore = np.hypot(X - anchor, Y - outer)
    neck = np.hypot(X - anchor, Y - np.clip(Y, outer, anchor_y + 1.1))
    union = np.maximum(solid, np.maximum(outer - bore, min(outer, 3.8) - neck))
    # Close acute internal corners at the junction, keeping the bore circular.
    junction = signed_distance(union + 1.05, step) - 1.05
    joined = np.where(
        (Y > outer) & (Y < anchor_y + 4) & (np.abs(X - anchor) < outer + 2),
        np.maximum(union, smooth(junction, 0.26 / step)),
        union,
    )
    label = make_label(cfg, design, body, X, Y, step)
    if cfg.backing:
        outer_mask = (joined > 0).astype("uint8")
        cc, _ = cv.findContours(outer_mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
        filled = np.zeros_like(outer_mask)
        cv.drawContours(filled, [max(cc, key=cv.contourArea)], -1, 1, -1)
        joined = np.where(filled != outer_mask, step, joined)
    if label is not None:
        joined = _attach_plates(joined, label.plate, step)
    if not cfg.backing or label is not None:
        joined = _open_outline(joined, step)
    sdf = np.minimum(joined, bore - r)
    mask = (alpha > 0.46).astype("uint8")
    edge = smooth(signed_distance(mask, step), 0.11 / step)
    exposure = ease((edge + 0.12) / 0.68)
    detail = cfg.detail / 75
    heights, tones = portrait_layers(p, cfg)
    vol = sample(heights, cv.INTER_CUBIC)
    # Limit sub-nozzle texture and make the usable relief span predictable.
    vol = smooth(vol, max(0.082, 0.21 - 0.0016 * cfg.detail) / step)
    visible = exposure > 0.5
    if not visible.any():
        raise InputError("Портрет не попал в кадр. Выберите другой участок фото.")
    vol = 0.14 + 0.86 * norm(vol, visible, 0.05, 99.95)
    relief = vol * exposure
    if framed:
        relief *= ease((picture + 0.03) / 0.65)
        if ornament is None:
            band = np.exp(-(((body - 0.49 * border) / (0.29 * border)) ** 2))
            relief = np.maximum(
                relief, band * min(0.24, 0.56 / cfg.relief) * ease(body / 0.4)
            )
    relief *= ease(sdf / 0.28)
    relief /= max(float(relief.max()), 0.001)
    if ornament is not None:
        # Keep the full face relief range and the specified overall thickness.
        ornament *= ease(sdf / 0.28)
        rise = (
            min(1.8, 0.28 * border, 0.86 * cfg.relief)
            if decorated
            else min(0.88, 0.7 * cfg.relief)
        )
        relief = np.maximum(relief, ornament * (rise / cfg.relief))
    if label is not None:
        relief = apply_label(relief, label, cfg, sdf)
        # The plaque can cover the old maximum on a small portrait.
        relief /= max(float(relief.max()), 0.001)
    light = sample(tones)
    tone = np.clip(
        light + (detail - 1) * 0.65 * (light - smooth(light, 1.1 / step)), 0, 1
    )
    return Field(
        x0,
        y0,
        step,
        sdf.astype("f"),
        relief.astype("f"),
        tone,
        mask,
        cfg,
        (anchor, outer),
        ornament,
        label,
    )
