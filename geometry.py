"""Triangulation of a one-sided relief, and 3MF and layered SVG writers."""

import io
import zipfile
from dataclasses import dataclass

import contourpy
import cv2 as cv
import numpy as np
import shapely as sh

from portrait import InputError, smooth, Field


@dataclass
class Mesh:
    xyz: np.ndarray
    triangles: np.ndarray
    top: int
    rim: int
    ao: np.ndarray | None


def _loops(edges):
    # The contours have already been oriented by the top triangles.
    succ = dict(edges.tolist())
    if len(succ) != len(edges):
        raise InputError("Неоднозначный контур. Попробуйте изменить размер на 1 мм.")
    loops = []
    while succ:
        first = curr = next(iter(succ))
        loop = []
        while True:
            loop.append(curr)
            curr = succ.pop(curr)
            if curr == first:
                break
        loops.append(loop)
    return loops


def _cap(points, edges):
    loops = _loops(edges)
    rings = [points[loop] for loop in loops]
    outer = max(range(len(rings)), key=lambda k: sh.Polygon(rings[k]).area)
    polygon = sh.Polygon(rings.pop(outer), rings)
    if not polygon.is_valid or not rings:
        raise InputError("Контур содержит лишние разрывы. Измените кадр или размер.")
    coords = sh.get_coordinates(sh.constrained_delaunay_triangles(polygon)).reshape(
        -1, 4, 2
    )[:, :3]
    lookup = {tuple(p): i for i, p in enumerate(points.tolist())}
    tri = np.array(
        [lookup[tuple(p)] for p in coords.reshape(-1, 2).tolist()], np.int32
    ).reshape(-1, 3)
    a, b, c = coords.transpose(1, 0, 2)
    winding = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (
        c[:, 0] - a[:, 0]
    )
    # One outer loop, the hanger bore and optionally through-cuts in the toy.
    expected = len(points) + 2 * len(rings) - 2
    if (winding == 0).any() or len(tri) != expected:
        raise InputError("Не удалось закрыть основание. Измените размер на 1 мм.")
    tri[winding > 0] = tri[winding > 0, ::-1]
    return tri


def triangulate(f: Field, preview=False):
    """Clip a consistent triangular grid against the signed distance field (SDF).

    Each crossing is shared by its two neighbouring triangles, also at the bore.
    The back is closed by a constrained triangulation of exactly those vertices.
    """
    s = f.sdf.ravel()
    inside = s > 0
    h, w = f.sdf.shape
    samples = np.flatnonzero(inside).astype(np.int32)
    ids = np.full(s.size, -1, np.int32)
    n = len(samples)
    ids[samples] = np.arange(n)
    index = np.arange(s.size, dtype=np.int32).reshape(h, w)[:-1, :-1].ravel()
    full, one, two = [], [], []
    for a, b, c in [
        (index, index + w, index + 1),
        (index + 1, index + w, index + w + 1),
    ]:
        cnt = inside[a].astype("uint8") + inside[b] + inside[c]
        full.append(ids[np.column_stack((a[cnt == 3], b[cnt == 3], c[cnt == 3]))])
        # Cyclically permute so vertex 0 is the only one inside (or outside).
        for k, store in ((1, one), (2, two)):
            part = np.column_stack((a[cnt == k], b[cnt == k], c[cnt == k]))
            first = (inside[part] == (k == 1)).argmax(axis=1)
            store.append(
                np.take_along_axis(part, (first[:, None] + [0, 1, 2]) % 3, axis=1)
            )
    one, two = np.vstack(one), np.vstack(two)
    part = np.vstack((one, two))
    cuts = np.vstack((part[:, [0, 1]], part[:, [0, 2]]))
    pairs, rev = np.unique(np.sort(cuts, axis=1), axis=0, return_inverse=True)
    u, v = pairs.T
    t = np.clip(s[u] / (s[u] - s[v]), 0.04, 0.96).astype("d")
    xp = (u % w) * (1 - t) + (v % w) * t
    yp = (u // w) * (1 - t) + (v // w) * t
    x = f.x0 + np.r_[samples % w, xp] * f.step
    y = f.cfg.height - f.y0 - np.r_[samples // w, yp] * f.step
    x -= x.min()
    y -= y.min()
    y *= f.cfg.height / y.max()
    # Quantize once, before triangulating the base, to the precision of the writer.
    xy = np.column_stack((x, y)).round(5)
    z = f.cfg.base + f.cfg.relief * f.relief.ravel()[samples]
    m = len(pairs)
    xyz = np.column_stack(
        (np.vstack((xy, xy[n:])), np.r_[z, np.full(m, f.cfg.base), np.zeros(m)])
    )
    off = n + m
    e1, e2 = rev.reshape(2, -1).astype(np.int32)
    i = len(one)
    a = ids[one[:, 0]]
    b, c = ids[two[:, 1]], ids[two[:, 2]]
    top = np.vstack(
        (
            *full,
            np.column_stack((a, n + e1[:i], n + e2[:i])),
            np.column_stack((b, c, n + e2[i:])),
            np.column_stack((b, n + e2[i:], n + e1[i:])),
        )
    )
    edges = np.vstack(
        (np.column_stack((e1[:i], e2[:i])), np.column_stack((e2[i:], e1[i:])))
    )
    start, end = edges.T
    side = np.vstack(
        (
            np.column_stack((n + start, off + start, n + end)),
            np.column_stack((n + end, off + start, off + end)),
        )
    )
    base = _cap(xy[n:], edges) + off
    triangles = np.vstack((top, side, base))
    ao = None
    if preview:
        # Multi-scale ambient shading is only for display; vertices keep their true Z.
        surface = f.relief * f.cfg.relief
        shade = np.zeros_like(surface)
        for radius, weight in ((0.32, 1.9), (1.2, 0.87), (3.8, 0.34)):
            shade += np.maximum(smooth(surface, radius / f.step) - surface, 0) * weight
        ao = np.r_[np.exp(-shade.ravel()[samples]), np.ones(m * 2)].astype("f")
    return Mesh(xyz, triangles, len(top), len(side), ao)


TYPES = b"""<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>"""
RELS = b"""<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>"""
MODEL = """<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="ru-RU" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
<metadata name="Title">Портрет на ёлку</metadata>
<metadata name="Application">Слепок</metadata>
<resources><object id="1" type="model" name="Портрет"><mesh><vertices>
""".encode()


def three_mf(mesh):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        archive.writestr("[Content_Types].xml", TYPES)
        archive.writestr("_rels/.rels", RELS)
        with archive.open("3D/3dmodel.model", "w") as stream:
            stream.write(MODEL)
            for data, fmt, end in (
                (
                    mesh.xyz,
                    b'<vertex x="%.5f" y="%.5f" z="%.5f"/>\n',
                    b"</vertices><triangles>\n",
                ),
                (
                    mesh.triangles,
                    b'<triangle v1="%d" v2="%d" v3="%d"/>\n',
                    b'</triangles></mesh></object></resources><build><item objectid="1"/></build></model>',
                ),
            ):
                for i in range(0, len(data), 20000):
                    stream.write(
                        b"".join(
                            fmt % tuple(row) for row in data[i : i + 20000].tolist()
                        )
                    )
                stream.write(end)
    return out.getvalue()


def _contours(arr, f, origin):
    x = np.arange(arr.shape[1]) * f.step + f.x0 - origin[0]
    y = np.arange(arr.shape[0]) * f.step + f.y0 - origin[1]
    return contourpy.contour_generator(
        x=x, y=y, z=arr, line_type="Separate", corner_mask=False
    )


def _paths(lines, tolerance=0.026, min_area=0.015):
    paths = []
    for line in lines:
        if len(line) < 4:
            continue
        approx = cv.approxPolyDP(line.astype("f"), tolerance, True).reshape(-1, 2)
        if len(approx) < 3 or abs(cv.contourArea(approx)) < min_area:
            continue
        paths.append(
            "M" + " ".join("%.3f,%.3f" % tuple(pt) for pt in approx.tolist()) + "Z"
        )
    return "".join(paths)


@dataclass(frozen=True)
class Vector:
    data: bytes
    width: float


def vector(f, height_layers=False) -> Vector:
    """Export a photographic tone stack or nested isoheights, no raster content."""
    outline = _contours(f.sdf, f, (0, 0)).lines(0)
    pts = np.vstack(outline)
    origin = pts.min(axis=0)
    width, height = pts.max(axis=0) - origin
    cfg = f.cfg
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" width="{width:.4f}mm" height="{cfg.height:.4f}mm" preserveAspectRatio="none" viewBox="0 0 {width:.4f} {height:.4f}" fill-rule="evenodd">'
    ]

    def layer(key, name, color, d, z=None):
        if not d:
            return
        depth = "" if z is None else f' data-z-mm="{z:.4f}"'
        out.append(
            f'<g id="{key}" inkscape:groupmode="layer" inkscape:label="{name}"{depth}><path fill="{color}" fill-rule="evenodd" d="{d}"/></g>'
        )

    base = _paths([line - origin for line in outline], 0.009, 0)
    layer(
        "base",
        "Основание" if cfg.backing else "Контур с вырезами",
        "#353432" if height_layers else "#f5f2eb",
        base,
        cfg.base,
    )
    levels = int(cfg.levels)
    if height_layers:
        gen = _contours(f.relief, f, origin)
        for j in range(1, levels + 1):
            t = (j - 0.5) / levels
            z = cfg.base + cfg.relief * j / levels
            layer(
                f"z-{j}",
                f"Z {z:.3f} мм",
                "#" + ("%02x" % round(56 + 199 * j / levels)) * 3,
                _paths(gen.lines(t), 0.017, 0.012),
                z,
            )
    else:
        mask = f.mask.astype("f")
        if f.ornament is not None:
            # Editable, closed vector contours from the same band as the 3MF.
            rim = _contours(f.ornament, f, origin)
            for j, (threshold, color) in enumerate(
                (
                    (0.065, "#817665"),
                    (0.21, "#a79984"),
                    (0.42, "#c8baa5"),
                    (0.60, "#ddcfb9"),
                    (0.78, "#efe4d2"),
                    (0.92, "#fff9ec"),
                )
            ):
                layer(
                    f"rim-{j}",
                    f"Ободок · {j + 1}",
                    color,
                    _paths(rim.lines(threshold), 0.018, 0.012),
                )
        elif cfg.shape == "circle":
            radius = (cfg.height - 2 * f.center[1] - 0.6) / 2
            border = min(2, 2 * radius * 0.031)
            x = np.arange(f.sdf.shape[1]) * f.step + f.x0
            y = np.arange(f.sdf.shape[0])[:, None] * f.step + f.y0
            ring = np.abs(
                np.hypot(x - radius, y - cfg.height + radius) - radius + border * 0.51
            )
            layer(
                "rim",
                "Кант",
                "#80786b",
                _paths(_contours(ring, f, origin).lines(0.26), 0.012),
            )
        # Smooth within the subject, without pulling dark background across the edge.
        sigma = (0.16 - 0.0011 * cfg.detail) / f.step
        matt = smooth(mask, 0.125 / f.step)
        gray = smooth(f.tone * mask, sigma) / np.maximum(0.001, smooth(mask, sigma))
        ink = np.minimum(gray, 1) - 2 * ease_outside(matt)
        ink = np.minimum(ink, f.sdf * 3)
        layer(
            "tone-0",
            "Тени",
            "#191817",
            _paths(_contours(np.minimum(matt - 0.52, f.sdf), f, origin).lines(0)),
        )
        gen = _contours(ink, f, origin)
        for j in range(1, levels):
            lum = round(25 + 226 * j / (levels - 1))
            fill = "#%02x%02x%02x" % (lum, lum - 1, lum - 3)
            layer(
                f"tone-{j}",
                f"Тон {j + 1}",
                fill,
                _paths(gen.lines((j - 0.5) / (levels - 1)), 0.021, 0.016),
            )
        if f.label is not None:
            label = f.label
            recessed = cfg.lettering == "engraved"
            plate = _contours(np.minimum(f.sdf, label.plate), f, origin)
            for key, level, color in (
                ("plate", 0, "#837464"),
                ("bead", 0.26, "#f7efdf"),
                ("label", 0.76, "#e3d6c1" if recessed else "#aa9982"),
            ):
                layer(key, "Плашка", color, _paths(plate.lines(level), 0.014, 0.01))
            for key, name, mask in (
                ("letters", "Надпись", label.ink),
                ("emblems", "Декор", label.icons),
            ):
                dark = key == "letters" and recessed
                gen = _contours(np.minimum(mask, f.sdf * 3), f, origin)
                layer(
                    key,
                    name,
                    "#534536" if dark else "#fff6e2",
                    _paths(gen.lines(0.42 if key == "letters" else 0.28), 0.011, 0.006),
                )
    return Vector(("\n".join(out) + "</svg>").encode(), float(width))


def ease_outside(alpha):
    return np.clip((0.7 - alpha) * 2.5, 0, 1)
