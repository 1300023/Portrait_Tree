"""Approximate a flat FDM print by a stack of finite-width upper level sets."""

from dataclasses import replace
import cv2 as cv
import numpy as np
from portrait import InputError, smooth
from geometry import triangulate


def _disk(radius):
    r = max(1, int(round(radius)))
    y, x = np.ogrid[-r : r + 1, -r : r + 1]
    return (x * x + y * y <= max(1, (radius + 0.12) ** 2)).astype("uint8")


def _open(z, radius):
    # Opening a grayscale height map opens the footprint of every upper
    # level in one pass.
    return cv.morphologyEx(
        z, cv.MORPH_OPEN, _disk(radius), borderType=cv.BORDER_CONSTANT, borderValue=0
    )


def _regions(mask, minimum):
    n, labels, stats, _ = cv.connectedComponentsWithStats(mask.astype("uint8"))
    keep = stats[:, cv.CC_STAT_AREA] >= minimum
    keep[0] = False
    return keep[labels], int(keep.sum())


def _width_risks(solid, dia):
    mask = solid.astype("uint8")
    # Two extrusion tracks form a nominal robust link. Discard isolated
    # corner-rounding errors; retain narrow fingers and bridges.
    necks = solid & (_open(mask, dia) == 0)
    necks, _ = _regions(necks, max(3, round(0.7 * dia**2)))
    core = cv.erode(mask, _disk(dia))
    _, cores = _regions(core, max(6, round(dia**2)))
    gaps = (~solid) & (cv.morphologyEx(mask, cv.MORPH_CLOSE, _disk(0.5 * dia)) > 0)
    gaps, _ = _regions(gaps, max(3, int(0.55 * dia**2)))
    narrow = necks | (solid & (cv.dilate(gaps.astype("uint8"), _disk(0.58 * dia)) > 0))
    return narrow, cores > 1


def simulate(f, nozzle, layer, first_layer=None):
    nozzle, layer = float(nozzle), float(layer)
    first = layer if first_layer is None else float(first_layer)
    if not (
        0.2 <= nozzle <= 0.8
        and 0.05 <= layer <= 0.32
        and 0.05 <= first <= 0.4
        and max(layer, first) <= nozzle * 0.8 + 1e-6
    ):
        raise InputError("Проверьте диаметр сопла и высоту слоя.")
    cfg = f.cfg
    solid = f.sdf > 0
    dia = nozzle / f.step
    base = max(1, 1 + int(np.floor((cfg.base - first) / layer + 0.5)))
    target = np.where(solid, 1 + (cfg.base + cfg.relief * f.relief - first) / layer, 0)
    stepped = np.floor(target + 0.5).astype("f")
    # Smooth across the width of deposited plastic and round the corners
    # of each level by the radius of one bead.
    sigma = 0.26 * dia
    local = smooth(target, sigma) / np.maximum(0.001, smooth(solid.astype("f"), sigma))
    deposited = _open(np.where(solid, np.floor(local + 0.5), 0).astype("f"), 0.5 * dia)
    printed = np.where(solid, np.maximum(deposited, base), 0)
    thin, weak = _width_risks(solid, dia)
    # Highlight measurable losses. Ignore the seam at the side of the base
    # and single-pixel fluctuations in height caused by the grid.
    interior = cv.erode(solid.astype("uint8"), _disk(0.5 * dia)) > 0
    loss = interior & (
        (stepped - printed >= 1.9)
        | ((stepped - printed >= 0.95) & (target - printed > 0.85))
    )
    # Also mark subtle ridges flattened completely by the layer height.
    # A local flat patch in the print may have a visible ridge on the master.
    neighbourhood = _disk(max(1, 0.85 * dia))
    flat = cv.morphologyEx(printed, cv.MORPH_GRADIENT, neighbourhood) == 0
    ridge = target - cv.morphologyEx(target, cv.MORPH_OPEN, neighbourhood)
    loss |= interior & flat & (ridge * layer > 0.035)
    loss, count = _regions(loss, max(2, int(dia**2 * 0.10)))
    n_thin = int(thin.sum())
    layers = int(printed.max())
    # Keep the contour available to inspect risky regions even when a
    # corresponding print path may not fit. Never mutate the export field.
    zbase = first + (base - 1) * layer
    zrange = max(1, layers - base) * layer
    newcfg = replace_for_preview(cfg, zbase, zrange)
    preview = replace(
        f, cfg=newcfg, relief=np.maximum(printed - base, 0) * layer / zrange
    )
    mesh = triangulate(preview, preview=True)
    # Each vertex carries two independent warning channels. Expand highlights
    # a fraction of a bead for readability at low zoom, after measuring areas.
    k = _disk(max(1, 0.36 * dia))
    risks = np.zeros((len(mesh.xyz), 2), dtype="uint8")
    for j, m in enumerate([loss, thin]):
        risks[: int(solid.sum()), j] = cv.dilate(m.astype("uint8"), k)[solid] * 255
    info = dict(
        layers=layers,
        baseLayers=base,
        nozzle=nozzle,
        layer=layer,
        firstLayer=first,
        detailAreas=count,
        detailMM2=round(float(loss.sum() * f.step**2), 2),
        thinMM2=round(n_thin * f.step**2, 2),
        weak=bool(weak),
        pitch=round(float(f.step), 3),
    )
    return mesh, risks, info


def replace_for_preview(cfg, base, relief):
    # Quantization can move a slider endpoint slightly outside the editable
    # range. The mesh reader uses only these three physical dimensions.
    from types import SimpleNamespace

    return SimpleNamespace(height=cfg.height, base=base, relief=relief)
