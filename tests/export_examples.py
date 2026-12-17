"""Integration check of both import modes and all three export commands in the Mac bundle."""

import argparse
from pathlib import Path
import base64
import json
import subprocess
import zipfile
from xml.etree import ElementTree as ET

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--bundle", type=Path, default=root / "Слепок.app")
subset = parser.add_mutually_exclusive_group()
subset.add_argument("--faces-only", action="store_true")
subset.add_argument("--rims-only", action="store_true")
args = parser.parse_args()
folder = root / "examples"
(folder / "rims").mkdir(parents=True, exist_ok=True)
binary = args.bundle / "Contents/Resources/relief-worker/relief-worker"
with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as w:

    def call(cmd, shape="circle", backing=True, style="classic", rim="plain", **extra):
        packet = {
            "cmd": cmd,
            "settings": {
                "height": 100,
                "shape": shape,
                "backing": backing,
                "style": style,
                "rim": rim,
            },
            **extra,
        }
        w.stdin.write((json.dumps(packet) + "\n").encode())
        w.stdin.flush()
        length = int.from_bytes(w.stdout.read(4), "big")
        response = json.loads(w.stdout.read(length))
        if "error" in response:
            raise RuntimeError(response["error"])
        return response

    try:
        assert call("demo")["source"]
        source = base64.b64encode((root / "assets/portrait.png").read_bytes()).decode()
        assert call("open", data=source)["vertices"]
        variants = (
            []
            if args.faces_only
            else [
                ("circle", True, "classic", "circle"),
                ("silhouette", True, "classic", "silhouette"),
                ("circle", False, "classic", "circle-cutout"),
                ("silhouette", False, "classic", "silhouette-cutout"),
            ]
        )
        variants.extend(
            [
                ("circle", False, "portrait", "face-portrait"),
                ("circle", False, "cameo", "face-cameo"),
                ("silhouette", False, "portrait", "face-silhouette"),
            ]
        )
        jobs = [] if args.rims_only else [(*v, "plain") for v in variants]
        if not args.faces_only:
            for shape, rims in [
                (
                    "circle",
                    ["braid", "knit", "snow", "pearls", "cord", "flowers", "laurel"],
                ),
                ("silhouette", ["braid", "laurel"]),
            ]:
                for rim in rims:
                    jobs.append((shape, False, "portrait", f"rims/{shape}-{rim}", rim))
        for shape, backing, style, name, rim in jobs:
            auto = style != "classic"
            if auto:
                preview = call("preview", shape, backing, style, rim, auto=True)
                assert preview["mesh"] and preview["activeCrop"]
                del preview
            for command, suffix in (
                ("3mf", ".3mf"),
                ("svg", ".svg"),
                ("layers", "-layers.svg"),
            ):
                data = base64.b64decode(
                    call(command, shape, backing, style, rim, auto=auto)["output"]
                )
                file = folder / (name + suffix)
                file.write_bytes(data)
                print(file.name, len(data), flush=True)
                if command == "3mf":
                    with zipfile.ZipFile(file) as z:
                        assert z.testzip() is None
                else:
                    doc = ET.fromstring(data)
                    assert doc.attrib["height"] == "100.0000mm" and len(doc) >= 10
                    assert not doc.findall(".//{*}image")
                    if rim != "plain" and command == "svg":
                        assert doc.find(".//{*}g[@id='rim-0']") is not None
        assert call("drop", data=source, crop=[0.22, 0.13, 0.8, 0.69], view="vector")[
            "svg"
        ]
    finally:
        w.stdin.close()
        w.wait(timeout=15)
