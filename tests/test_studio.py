"""Checks for depth refinement, source-space painting, slicing and export."""

import base64
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import cv2 as cv
import numpy as np

from editing import edit_photo
from engine import Session
from geometry import vector
from multiview import Reference, fuse
from portrait import ROOT, Settings, InputError, field, portrait_layers
from print_preview import _width_risks, simulate
from test_relief import test_photo as sample_photo


def stroke(kind, x=0.5, y=0.5, radius=0.045):
    return dict(tool=kind, radius=radius, points=[[x, y]], strength=100)


class Brushes(unittest.TestCase):
    def setUp(self):
        self.p = sample_photo()
        self.raw = np.full((*self.p.alpha.shape, 4), 255, "uint8")
        self.cfg = Settings(shape="silhouette", backing=False)

    def paint(self, *actions):
        return edit_photo(self.p, self.raw, None, actions, self.cfg)

    def test_raise_lower_and_replay(self):
        p = self.p
        base, _ = portrait_layers(p, self.cfg)
        up = self.paint(stroke("raise"))
        down = self.paint(stroke("lower"))
        pixel = (230, 180)
        self.assertAlmostEqual(up.artwork[0][pixel] - base[pixel], 0.21, places=5)
        self.assertLess(down.artwork[0][pixel], base[pixel])
        self.assertIs(p, self.paint())
        np.testing.assert_array_equal(
            up.artwork[0], self.paint(stroke("raise")).artwork[0]
        )
        for plane, src in zip(up.artwork, portrait_layers(p, self.cfg)):
            self.assertGreater(np.abs(plane - src).max(), 0.05)
            np.testing.assert_array_equal(plane[:180], src[:180])
        a, b = [field(v, self.cfg, 430) for v in (up, down)]
        self.assertGreater((a.relief - b.relief).max(), 0.25)
        for heights in (False, True):
            self.assertNotEqual(vector(a, heights).data, vector(b, heights).data)

    def test_smooth_and_restore(self):
        p = self.p
        p.volume[230, 180] = 1
        self.assertLess(self.paint(stroke("smooth")).artwork[0][230, 180], 0.7)
        empty = self.paint(stroke("erase"))
        full = self.paint(stroke("erase"), stroke("restore"))
        self.assertEqual(empty.alpha[230, 180], 0)
        self.assertEqual(full.alpha[230, 180], 1)
        self.assertEqual(p.alpha[230, 180], 1)
        self.raw[230, 180, 3] = 0
        self.assertEqual(self.paint(stroke("restore")).alpha[230, 180], 0)
        self.assertLess(
            (field(empty, self.cfg, 490).sdf > 0).sum(),
            (field(full, self.cfg, 490).sdf > 0).sum(),
        )

    def test_coordinates_after_crop(self):
        raw = np.full((920, 720, 4), 255, "uint8")
        p = edit_photo(
            self.p, raw, [0.25, 0, 0.75, 0.5], [stroke("raise", 0.5, 0.25)], self.cfg
        )
        z0, _ = portrait_layers(self.p, self.cfg)
        self.assertEqual(
            np.unravel_index((p.artwork[0] - z0).argmax(), z0.shape), (230, 180)
        )


class Slicing(unittest.TestCase):
    def test_open_neck(self):
        solid = np.zeros((100, 200), "uint8")
        solid[10:90, 10:80] = solid[10:90, 120:190] = 1
        solid[48:52, 79:121] = 1
        risk, weak = _width_risks(solid > 0, 5)
        self.assertTrue(weak and risk[50, 100])
        solid[35:65, 79:121] = 1
        risk, weak = _width_risks(solid > 0, 5)
        self.assertFalse(weak or risk[50, 100])

    def test_quantization_unchanged_export(self):
        f = field(sample_photo(), Settings(rim="snow"), 610)
        old = f.relief.copy()
        models = []
        for nozzle in [0.2, 0.8]:
            mesh, flags, info = simulate(f, nozzle, 0.12)
            steps = mesh.xyz[:, 2] / 0.12
            np.testing.assert_allclose(steps, np.rint(steps), atol=1e-4)
            self.assertEqual(flags.shape, (len(mesh.xyz), 2))
            self.assertAlmostEqual(info["layers"], max(steps), places=4)
            models.append(mesh.xyz)
        self.assertGreater(np.abs(models[0] - models[1]).max(), 0.1)
        np.testing.assert_array_equal(f.relief, old)
        self.assertEqual(f.cfg.relief, 3.2)
        with self.assertRaises(InputError):
            simulate(f, 0.2, 0.32)
        mesh, _, stats = simulate(f, 0.4, 0.12, 0.20)
        self.assertEqual(stats["layers"], 41)
        above = (mesh.xyz[mesh.xyz[:, 2] > 0, 2] - 0.2) / 0.12
        np.testing.assert_allclose(above, np.rint(above), atol=1e-4)
        self.assertAlmostEqual(mesh.xyz[:, 2].max(), 5, places=4)
        with self.assertRaises(InputError):
            simulate(f, 0.2, 0.1, 0.32)


class Views(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Session()
        cls.s.request({"cmd": "demo", "auto": True})
        cls.pts = cls.s.photo.sculpt.points
        # Independently project a face with a known local depth correction
        # from two calibrated cameras. Include different scales and offsets.
        cls.truth = cls.pts.copy()
        dist = np.linalg.norm(cls.pts[:, :2] - cls.pts[1, :2], axis=1)
        cls.truth[:, 2] -= 18 * np.exp(-((dist / 36) ** 2))
        cls.refs = []
        for a, k in [(-0.49, 1.35), (0.54, 0.75)]:
            rot = cv.Rodrigues(np.float64([0, a, 0.07]))[0]
            cls.refs.append(
                Reference(str(a), "", (cls.truth @ rot * k + [120, 35, 0]).astype("f"))
            )

    def test_recover_depth_and_reject_same_pose(self):
        pts, stats = fuse(self.pts, self.refs, 100)
        self.assertTrue(all(24 < v["angle"] < 36 for v in stats))
        np.testing.assert_array_equal(pts[:, :2], self.pts[:, :2])
        self.assertLess(
            np.linalg.norm(pts - self.truth), np.linalg.norm(self.pts - self.truth)
        )
        self.assertLess(pts[1, 2], self.pts[1, 2] - 3)
        same, stats = fuse(self.pts, [Reference("", "", self.pts)], 100)
        self.assertIn("error", stats[0])
        self.assertIs(same, self.pts)

    def test_import_rejects_duplicate_and_unreadable(self):
        b64 = base64.b64encode((ROOT / "assets/portrait.png").read_bytes()).decode()
        r = self.s.request(
            dict(
                cmd="views",
                auto=True,
                view="edit",
                angleFiles=[dict(name="repeated", data=b64), dict(name="bad", data="")],
            )
        )
        self.assertEqual(r["usedViews"], 0)
        self.assertEqual(len(r["viewMessages"]), 2)

    def test_view_state_and_exports(self):
        s = self.s
        cfg = dict(auto=True, view="edit")
        original = s.request(dict(cmd="preview", **cfg))
        try:
            with patch("engine.read_view", side_effect=self.refs):
                r = s.request(dict(cmd="views", angleFiles=[{}, {}], **cfg))
            self.assertEqual(r["usedViews"], 2)
            self.assertNotEqual(original["editorImage"], r["editorImage"])
            snapshot = s.combined
            pair = s.request(
                dict(
                    cmd="variants",
                    variants=[{"style": "classic"}, {"style": "cameo"}],
                    **cfg,
                )
            )["variants"]
            self.assertEqual([v["usedViews"] for v in pair], [0, 2])
            self.assertIs(s.combined, snapshot)
            self.assertEqual(len(s.views), 2)
            off = s.request(dict(cmd="preview", viewStrength=0, **cfg))
            self.assertEqual(original["editorImage"], off["editorImage"])
            self.assertEqual(
                s.request(dict(cmd="rmView", index=0, **cfg))["usedViews"], 1
            )
            data = s.request(dict(cmd="layers", **cfg))
            self.assertTrue(
                ET.fromstring(base64.b64decode(data["output"])).findall(".//{*}path")
            )
            self.assertNotEqual(
                data["output"],
                s.request(dict(cmd="layers", viewStrength=0, **cfg))["output"],
            )
            self.assertEqual(
                s.request(dict(cmd="rmView", index=0, **cfg))["editorImage"],
                original["editorImage"],
            )
        finally:
            s.views = []


if __name__ == "__main__":
    unittest.main()
