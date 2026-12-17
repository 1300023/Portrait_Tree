"""Render the button samples straight from the procedural 3D border profiles."""

from pathlib import Path

import cv2 as cv
import numpy as np

from borders import PITCH, profile

out = Path(__file__).parent / "ui" / "rims"
out.mkdir(exist_ok=True)
scale = 104
v, x = np.mgrid[-0.5:0.5:104j, -2.36:2.36:496j].astype("f")
for motif in ("plain", *PITCH):
    z = (
        np.exp(-((v / 0.22) ** 2)) * 0.5
        if motif == "plain"
        else profile(motif, x / PITCH[motif], v)
    )
    z = cv.GaussianBlur(z, (0, 0), 1.5)
    dy, dx = np.gradient(0.255 * z * scale)
    norm = np.sqrt(1 + dx**2 + dy**2)
    diffuse = np.maximum(0, (0.65 + 0.46 * dx + 0.61 * dy) / norm)
    satin = np.maximum(0, (0.91 + 0.25 * dx + 0.32 * dy) / norm) ** 22
    ao = np.exp(-1.6 * np.maximum(0, cv.GaussianBlur(z, (0, 0), 15) - z))
    light = (0.36 + 0.83 * diffuse + 0.17 * satin) * (0.41 + 0.59 * ao)
    rgb = np.clip(light[:, :, None] * [193, 222, 247], 0, 255).astype("uint8")
    cv.imwrite(
        str(out / (motif + ".png")),
        cv.resize(rgb, (372, 78), interpolation=cv.INTER_AREA),
    )
