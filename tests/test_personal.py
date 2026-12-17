"""Physical outlines, plaque continuity, Cyrillic lettering and vector exports."""

from dataclasses import replace
import unittest
from xml.etree import ElementTree as ET

import cv2 as cv
import numpy as np

from geometry import triangulate, vector
from portrait import Settings, InputError, field
from ornament_forms import FORMS
import test_relief as fixtures


class PersonalTests(unittest.TestCase):
    def setUp(self):
        self.p = fixtures.test_photo()

    def test_solid_and_hanger(self):
        check = fixtures.GeometryTests().assert_solid
        for shape in FORMS:
            for h, hole, backing, pos, icon in [
                (50, 8, True, "straight", "bow"),
                (100, 4, False, "bottom", "snow"),
                (170, 2, True, "top", "star"),
            ]:
                with self.subTest(shape=shape, h=h):
                    cfg = Settings(
                        shape=shape,
                        backing=backing,
                        placement=pos,
                        inscription="Аня",
                        year="2026",
                        height=h,
                        hole=hole,
                        symbol=icon,
                        rim="plain" if h == 50 else "braid",
                    )
                    f = field(self.p, cfg, 440)
                    self.assertGreater(f.label.ink.max(), 0.4)
                    self.assertGreater(f.label.icons.max(), 0.3)
                    self.assertTrue(np.all(f.sdf[f.label.ink > 0.5] > 0))
                    self.assertFalse((f.sdf[[0, -1], :] > 0).any())
                    self.assertFalse((f.sdf[:, [0, -1]] > 0).any())
                    bore = (
                        round((f.center[1] - f.y0) / f.step),
                        round((f.center[0] - f.x0) / f.step),
                    )
                    self.assertAlmostEqual(f.sdf[bore], -hole * 0.5, delta=f.step)
                    self.assertEqual(
                        cv.connectedComponents(
                            (f.sdf > 0).astype("uint8"), connectivity=4
                        )[0],
                        2,
                    )
                    holes = (
                        cv.connectedComponents(
                            (f.sdf <= 0).astype("uint8"), connectivity=8
                        )[0]
                        - 2
                    )
                    self.assertGreaterEqual(holes, 1)
                    check(triangulate(f), h, cfg.base, cfg.base + cfg.relief, holes)

    def test_short_label_over_open_cutout(self):
        self.p.alpha.fill(0)
        cv.circle(self.p.alpha, (180, 230), 80, 1, -1)
        self.p.box = (100, 150, 161, 161)
        for shape in ("circle", "oval", "heart"):
            with self.subTest(shape=shape):
                cfg = Settings(
                    shape=shape,
                    backing=False,
                    placement="straight",
                    inscription="Я",
                    letter_size=3,
                )
                f = field(self.p, cfg, 520)
                self.assertGreater(f.sdf[f.label.ink > 0.5].min(), 0)
                self.assertEqual(
                    cv.connectedComponents(
                        (f.sdf > 0.42).astype("uint8"), connectivity=4
                    )[0],
                    2,
                )

    def test_raised_and_engraved(self):
        for pos, font in [("straight", "sans"), ("top", "serif"), ("bottom", "italic")]:
            with self.subTest(position=pos):
                cfg = Settings(
                    inscription="Ёлка",
                    year="2026",
                    placement=pos,
                    typeface=font,
                    symbol="heart",
                    symbol_place="opposite",
                )
                high = field(self.p, cfg, 640)
                low = field(self.p, replace(cfg, lettering="engraved"), 640)
                ink = high.label.ink > 0.8
                np.testing.assert_array_equal(high.sdf, low.sdf)
                self.assertGreater(high.relief[ink].mean(), 0.38)
                self.assertLess(low.relief[ink].mean(), 0.16)
                self.assertGreater(low.relief[ink].min(), 0.01)
                self.assertGreater(high.label.height, 3)
                for f in (high, low):
                    doc = ET.fromstring(vector(f).data)
                    for key in ["plate", "letters", "emblems"]:
                        path = doc.find(f".//{{*}}g[@id='{key}']/{{*}}path")
                        self.assertTrue(path.attrib["d"].endswith("Z"))
                    self.assertFalse(doc.findall(".//{*}text"))
                self.assertNotEqual(vector(low, True).data, vector(high, True).data)

    def test_fitting_and_decoration_only(self):
        cfg = Settings(
            height=55,
            inscription="С Новым годом, дорогая София!",
            year="2026",
            symbol="heart",
        )
        f = field(self.p, cfg, 560)
        self.assertTrue(f.label.warning)
        self.assertLess(f.label.height, 3)
        f = field(self.p, Settings(shape="tree", symbol="star"), 510)
        self.assertEqual(f.label.ink.max(), 0)
        self.assertGreater(f.label.icons.max(), 0.3)
        self.assertIsNone(field(self.p, Settings(), 420).label)
        for kw in [
            dict(year="20245"),
            dict(inscription="X" * 33),
            dict(placement="side"),
            dict(letter_size=20),
            dict(typeface="bad"),
        ]:
            with self.assertRaises(InputError):
                Settings(**kw)


if __name__ == "__main__":
    unittest.main()
