"""Simultaneous previews share inputs, without changing the open design."""

import unittest
from threading import Barrier
from unittest.mock import patch

import numpy as np

from engine import Session
from portrait import InputError, field
from test_relief import test_photo as sample_photo


class Variants(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.s.raw = np.full((460, 360, 4), 255, dtype=np.uint8)
        self.s.photo = sample_photo()
        self.s.crop = [0.1, 0.1, 0.9, 0.9]
        self.s.combined = ((id(self.s.photo), (), 80), self.s.photo, [])
        self.base = dict(
            crop=self.s.crop,
            strokes=[
                dict(tool="raise", radius=0.07, strength=90, points=[[0.48, 0.56]])
            ],
        )

    def compare(self, *settings):
        return self.s.request(
            dict(self.base, cmd="variants", view="edit", variants=list(settings))
        )["variants"]

    def test_parallel_and_same_geometry_as_editor(self):
        configs = [
            dict(
                shape="oval",
                inscription="София",
                year="2026",
                symbol="star",
                backing=False,
            ),
            dict(shape="heart", style="cameo", rim="pearls", backing=False),
        ]
        before = self.s.combined
        # Both field builders must enter before either can finish.
        pair = Barrier(2, timeout=10)

        def concurrent(*args, **kwargs):
            pair.wait()
            return field(*args, **kwargs)

        with patch("engine.field", side_effect=concurrent):
            previews = self.compare(*configs)
        self.assertIs(self.s.combined, before)
        self.assertEqual(previews[0]["letterHeight"], 5)
        for cfg, got in zip(configs, previews):
            expected = self.s.request(dict(self.base, cmd="preview", settings=cfg))
            for key in ("vertices", "faces", "activeCrop", "dims"):
                self.assertTrue(got[key] == expected[key], key)
        unedited = self.s.request(
            dict(self.base, cmd="preview", settings=configs[1], strokes=[])
        )
        self.assertTrue(unedited["vertices"] != previews[1]["vertices"])

    def test_autocrop_is_shared_but_does_not_change_source(self):
        original = self.s.photo
        self.s.framing = {"circle": (self.s.crop, 1)}
        expected = [0, 0.02, 1, 1]
        self.base["auto"] = True
        with (
            patch("engine.portrait_crop", return_value=(expected, 1)) as crop,
            patch("engine.analyse", return_value=sample_photo()) as analysis,
        ):
            a, b = self.compare(
                dict(shape="silhouette"), dict(shape="silhouette", rim="cord")
            )
            self.assertEqual(a["activeCrop"], expected)
            self.assertEqual(b["activeCrop"], expected)
            self.assertIs(self.s.photo, original)
            self.assertEqual(self.s.crop, self.base["crop"])
            self.assertTrue(
                self.s.request(
                    dict(self.base, cmd="svg", settings=dict(shape="silhouette"))
                )["output"]
            )
            self.assertIs(self.s.photo, original)
            self.assertEqual(analysis.call_count, 1)
            self.assertEqual(crop.call_count, 1)

    def test_bad_card_is_isolated(self):
        bad, good = self.compare(dict(height=30), dict(shape="tree"))
        self.assertIn("error", bad)
        self.assertTrue(good["vertices"])
        for items in ([], [{}, {}, {}]):
            with self.assertRaises(InputError):
                self.compare(*items)
