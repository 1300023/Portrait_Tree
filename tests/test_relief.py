from io import BytesIO
import base64
import unittest
from xml.etree import ElementTree as ET
import zipfile

import cv2 as cv
import numpy as np
from PIL import Image

from portrait import Settings, InputError, Photo, decode, field, portrait_layers
from geometry import vector, triangulate, three_mf
from engine import Session
from borders import PITCH, profile


def test_photo():
    y, x = np.ogrid[:460, :360]
    alpha = np.zeros((460, 360), "f")
    cv.circle(alpha, (168, 130), 94, 1, -1)
    cv.line(alpha, (173, 130), (194, 355), 1, 108)
    cv.line(alpha, (115, 354), (233, 350), 1, 68)
    cv.line(alpha, (115, 350), (200, 300), 1, 19)
    cv.circle(alpha, (166, 135), 31, 0, -1)
    grad = np.broadcast_to(x / 360, alpha.shape).astype("f")
    return Photo(
        alpha,
        grad,
        grad,
        grad * 0.08,
        None,
        cv.boundingRect((alpha > 0).astype("uint8")),
        "",
    )


class GeometryTests(unittest.TestCase):
    def assert_solid(self, m, height, base, total, holes=1):
        pts = m.xyz
        self.assertTrue(np.all(np.isfinite(pts)))
        self.assertAlmostEqual(np.max(pts[:, 1]), height, places=4)
        self.assertAlmostEqual(np.min(pts[:, 2]), 0)
        self.assertTrue(np.all((pts[:, 2] == 0) | (pts[:, 2] >= base - 0.000001)))
        self.assertAlmostEqual(np.max(pts[:, 2]), total, delta=0.005)
        # Each directed edge must occur exactly once and have one inverse edge.
        t = m.triangles.astype("int64")
        a, b = t.reshape(-1), t[:, [1, 2, 0]].reshape(-1)
        n = len(pts)
        ab = np.sort(a * n + b)
        self.assertTrue(np.all(ab[1:] > ab[:-1]))
        np.testing.assert_array_equal(ab, np.sort(b * n + a))
        self.assertEqual(len(pts) - len(ab) // 2 + len(t), 2 - 2 * holes)
        u, v, w = pts[t].transpose(1, 0, 2)
        cross = np.cross(v - u, w - u)
        self.assertTrue((cross[: m.top, 2] > 0).all())
        self.assertTrue((cross[m.top + m.rim :, 2] < 0).all())
        self.assertGreater((cross * u).sum(), 0)

    def test_sizes_and_shapes(self):
        for shape in ["circle", "silhouette"]:
            for height, base, hole, relief in [
                (50, 1.2, 8, 0.6),
                (100, 1.8, 4, 3.2),
                (170, 4, 2, 6),
            ]:
                with self.subTest(shape=shape, height=height):
                    f = field(
                        test_photo(),
                        Settings(
                            shape=shape,
                            height=height,
                            base=base,
                            hole=hole,
                            relief=relief,
                        ),
                        390,
                    )
                    m = triangulate(f)
                    self.assert_solid(m, height, base, base + relief)
                    row = f.sdf[round((f.center[1] - f.y0) / f.step)]
                    x = round((f.center[0] - f.x0) / f.step)
                    self.assertLess(row[x], 0)
                    self.assertAlmostEqual(
                        (np.argmax(row[x:] > 0) + np.argmax(row[x::-1] > 0) - 1)
                        * f.step,
                        hole,
                        delta=1.5 * f.step,
                    )

    def test_physical_cutouts(self):
        for shape in ("circle", "silhouette"):
            for h in (50, 100, 170):
                with self.subTest(shape=shape, height=h):
                    filled = field(test_photo(), Settings(shape=shape, height=h), 390)
                    f = field(
                        test_photo(),
                        Settings(shape=shape, height=h, backing=False),
                        390,
                    )
                    self.assertLess((f.sdf > 0).sum(), (filled.sdf > 0).sum())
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
                    self.assertGreaterEqual(holes, 2)
                    self.assert_solid(triangulate(f), h, 1.8, 5, holes)
                    for layers in (True, False):
                        doc = ET.fromstring(vector(f, layers).data)
                        base = doc.find(".//{*}g[@id='base']/{*}path")
                        self.assertEqual(base.attrib["fill-rule"], "evenodd")
                        self.assertEqual(base.attrib["d"].count("M"), 1 + holes)

    def test_floating_subject_attaches_to_frame(self):
        p = test_photo()
        p.alpha.fill(0)
        cv.circle(p.alpha, (180, 230), 60, 1, -1)
        p.box = (120, 170, 121, 121)
        f = field(p, Settings(height=100, backing=False), 420)
        # Eyelet, open background and space between the two supports.
        self.assert_solid(triangulate(f), 100, 1.8, 5, 3)
        solid = (f.sdf > 0).astype("uint8")
        self.assertEqual(cv.connectedComponents(solid, connectivity=4)[0], 2)
        self.assertLess(solid.sum() * f.step**2, 2500)

    def test_patterns_and_svg(self):
        x, y = np.meshgrid(np.linspace(0, 1, 80), np.linspace(-0.49, 0.49, 64))
        for name in PITCH:
            with self.subTest(name=name):
                samples = profile(name, x, y)
                self.assertGreater(samples.std(), 0.1)
                np.testing.assert_allclose(samples[:, 0], samples[:, -1], atol=1e-5)
                f = field(test_photo(), Settings(rim=name, backing=False), 480)
                self.assertGreater(f.ornament.max(), 0.5)
                self.assertTrue((f.ornament[f.sdf <= 0] == 0).all())
                for heights in (False, True):
                    doc = ET.fromstring(vector(f, heights).data)
                    if heights:
                        self.assertEqual(float(doc[-1].attrib["data-z-mm"]), 5)
                    else:
                        self.assertIsNotNone(doc.find(".//{*}g[@id='rim-1']"))
        with self.assertRaises(InputError):
            Settings(rim="missing")
        with self.assertRaises(InputError):
            Settings(rim_width=12)

    def test_decorated_geometry(self):
        for shape in ("circle", "silhouette"):
            for h, width, backing in [(50, 8, True), (100, 6, False), (170, 4, False)]:
                with self.subTest(shape=shape, h=h):
                    f = field(
                        test_photo(),
                        Settings(
                            shape=shape,
                            rim="knit",
                            rim_width=width,
                            height=h,
                            backing=backing,
                        ),
                        490,
                    )
                    holes = (
                        cv.connectedComponents(
                            (f.sdf <= 0).astype("uint8"), connectivity=8
                        )[0]
                        - 2
                    )
                    if backing:
                        self.assertEqual(holes, 1)
                    else:
                        self.assertGreaterEqual(holes, 2)
                    self.assert_solid(triangulate(f), h, 1.8, 5, holes)

    def test_silhouette_repeats_match_across_resolutions(self):
        settings = Settings(rim="knit", shape="silhouette", backing=False)
        p = test_photo()
        low = field(p, settings, 460)
        high = field(p, settings, 920)
        x, y = np.meshgrid(np.arange(low.sdf.shape[1]), np.arange(low.sdf.shape[0]))
        u = (x * low.step + low.x0 - high.x0) / high.step
        v = (y * low.step + low.y0 - high.y0) / high.step
        projected = cv.remap(
            high.ornament, u.astype("f"), v.astype("f"), cv.INTER_LINEAR
        )
        band = low.ornament > 0.15
        self.assertLess(abs(projected[band] - low.ornament[band]).mean(), 0.015)

    def test_xml_and_package(self):
        f = field(test_photo(), Settings(shape="silhouette"), 360)
        for heights in (False, True):
            data = vector(f, heights).data
            doc = ET.fromstring(data)
            self.assertTrue(doc.attrib["height"].endswith("mm"))
            paths = doc.findall(".//{*}path")
            self.assertGreater(len(paths), 5)
            self.assertTrue(all(path.attrib["d"].endswith("Z") for path in paths))
            self.assertNotIn(b"<image", data)
            if heights:
                values = [float(layer.attrib["data-z-mm"]) for layer in doc]
                self.assertEqual(values, sorted(values))
                self.assertEqual(values[-1], 5)
        mesh = triangulate(f)
        with zipfile.ZipFile(BytesIO(three_mf(mesh))) as z:
            self.assertIsNone(z.testzip())
            doc = ET.fromstring(z.read("3D/3dmodel.model"))
            self.assertEqual(doc.attrib["unit"], "millimeter")
            self.assertEqual(len(doc.findall(".//{*}vertex")), len(mesh.xyz))
            self.assertEqual(len(doc.findall(".//{*}triangle")), len(mesh.triangles))

    def test_bad_image(self):
        with self.assertRaises(InputError):
            decode(b"bad")
        with self.assertRaises(InputError):
            Settings(hole=0)
        for invalid in [{"style": "other"}, {"face_detail": 101}, {"smoothing": -1}]:
            with self.assertRaises(InputError):
                Settings(**invalid)

    def test_exif_and_formats(self):
        im = Image.new("RGB", (122, 244), "white")
        for fmt in ["HEIF", "JPEG", "WEBP", "PNG"]:
            buf = BytesIO()
            exif = im.getexif()
            exif[274] = 6
            im.save(buf, format=fmt, exif=exif)
            self.assertEqual(decode(buf.getvalue()).shape, (122, 244, 4))
            if fmt == "HEIF":
                buf = BytesIO()
                im.save(buf, format=fmt, exif=exif.tobytes())
                self.assertIn(b"irot", buf.getvalue())
                self.assertEqual(decode(buf.getvalue()).shape, (122, 244, 4))

    def test_onnx_integration(self):
        s = Session()
        result = s.request({"cmd": "demo", "view": "vector"})
        self.assertTrue(result["svg"])
        self.assertIsNotNone(s.photo.face)
        self.assertGreater(np.mean(s.photo.alpha), 0.2)
        self.assertLess(np.mean(s.photo.alpha), 0.85)
        previous = s.photo
        result = s.request({"cmd": "preview", "settings": {"shape": "silhouette"}})
        self.assertEqual(result["dims"][1], 120)
        self.assertIs(s.photo, previous)
        for shape in ("circle", "silhouette"):
            cut = s.request(
                {
                    "cmd": "preview",
                    "settings": {"shape": shape, "backing": False},
                    "remove": False,
                }
            )
            self.assertEqual(cut["dims"][1], 120)
            self.assertIs(s.photo, previous)
            self.assertTrue(s.remove)
        with self.assertRaises(InputError):
            s.request({"cmd": "crop", "crop": [0, 0, 0.001, 0.01]})
        self.assertIs(s.photo, previous)


class FaceTests(unittest.TestCase):
    def test_auto_framing_and_manual_override(self):
        s = Session()
        r = s.request({"cmd": "demo", "auto": True})
        x, y, u, v = r["activeCrop"]
        h, w = s.raw.shape[:2]
        self.assertAlmostEqual((u - x) * w, (v - y) * h)
        self.assertGreater(s.photo.face[3], 0.5 * s.photo.alpha.shape[0])
        first = s.photo
        # A style change reuses the fitted mesh and the original source.
        r = s.request({"cmd": "preview", "settings": {"style": "cameo"}, "auto": True})
        self.assertIs(first, s.photo)
        self.assertTrue(r["mesh"])
        r = s.request(
            {
                "cmd": "preview",
                "settings": {"shape": "silhouette", "backing": False},
                "auto": True,
            }
        )
        self.assertTrue(r["mesh"])
        # A silhouette includes the top of the hat and more space on the sides.
        left, top, right, bottom = r["activeCrop"]
        self.assertLess(top, y)
        self.assertGreater(bottom - top, v - y)
        self.assertGreater(right - left, u - x)
        manual = [0.1, 0.12, 0.95, 0.85]
        r = s.request({"cmd": "crop", "crop": manual, "auto": False})
        self.assertEqual(r["activeCrop"], manual)
        self.assertTrue(r["mesh"])

    def test_sculpt_and_detail(self):
        s = Session()
        r = s.request({"cmd": "demo", "auto": True, "settings": {"backing": False}})
        p = s.photo
        m = p.sculpt
        self.assertTrue(r["mesh"])
        self.assertEqual(m.points.shape, (478, 3))
        self.assertTrue(np.all(np.isfinite(m.points)))

        # The tip of the nose projects in front of the eyes. Sample the
        # actual raster used for print, not just model output landmarks.
        def surface_at(index):
            x, y = np.rint(m.points[index, :2]).astype(int)
            return m.shape[y - m.roi[0].start, x - m.roi[1].start]

        self.assertGreater(surface_at(1), max(surface_at(468), surface_at(473)))
        classic, tones = portrait_layers(p, Settings(style="classic"))
        np.testing.assert_array_equal(classic, p.volume + p.detail)
        np.testing.assert_array_equal(tones, p.tone)
        for style in ["portrait", "cameo"]:
            cfg = Settings(style=style, face_detail=100)
            raised, ink = portrait_layers(p, cfg)
            low, flat = portrait_layers(p, Settings(style=style, face_detail=0))
            self.assertTrue(np.isfinite(raised).all())
            self.assertGreater(np.mean(np.abs(raised - classic)), 0.001)
            for diff in (abs(raised - low), abs(ink - flat)):
                self.assertGreater(diff[m.roi][m.focus > 0.6].mean(), 0.005)
                self.assertLess(diff[m.roi][m.focus < 0.01].mean(), 0.0005)
        # Measure high frequencies away from facial features and cut edges.
        outside = p.alpha > 0.95
        outside[m.roi] &= m.weight < 0.01

        def texture(smoothing):
            z, _ = portrait_layers(p, Settings(smoothing=smoothing))
            return np.abs(cv.Laplacian(z, cv.CV_32F))[outside].mean()

        self.assertLess(texture(100), texture(0) * 0.75)

    def test_no_face_fallback(self):
        buf = BytesIO()
        Image.new("RGB", (196, 196), "white").save(buf, format="PNG")
        s = Session()
        r = s.request(
            {
                "cmd": "open",
                "auto": True,
                "remove": False,
                "data": base64.b64encode(buf.getvalue()).decode(),
            }
        )
        self.assertFalse(r["mesh"])
        self.assertIsNone(r["activeCrop"])
        self.assertTrue(r["warning"])
        self.assertTrue(r["vertices"])


if __name__ == "__main__":
    unittest.main()
