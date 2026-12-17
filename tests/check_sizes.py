"""Verify millimetres in the worker's preview, 3MF mesh and both SVG exports."""

from io import BytesIO
from pathlib import Path
import base64
import json
import re
import subprocess
import sys
import zipfile
from xml.etree import ElementTree as ET


def measure(data):
    with zipfile.ZipFile(BytesIO(data)) as archive:
        model = archive.read("3D/3dmodel.model")
    assert b'unit="millimeter"' in model
    dimensions = []
    end = model.index(b"</vertices>")
    for axis in (b"x", b"y", b"z"):
        pattern = re.compile(axis + rb'="([\d.]+)"')
        values = [
            float(item[1])
            for item in pattern.finditer(model, model.index(b"<vertices>"), end)
        ]
        dimensions.append(round(max(values) - min(values), 5))
    return dimensions, model.count(b"<triangle ")


def check(bundle, folder):
    binary = bundle / "Contents/Resources/relief-worker/relief-worker"
    settings = dict(
        backing=False, rim="braid", inscription="София", year="2026", symbol="star"
    )
    folder.mkdir(exist_ok=True, parents=True)
    with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as w:

        def call(command, **changes):
            packet = dict(cmd=command, auto=True, settings=dict(settings, **changes))
            w.stdin.write((json.dumps(packet) + "\n").encode())
            w.stdin.flush()
            size = int.from_bytes(w.stdout.read(4), "big")
            result = json.loads(w.stdout.read(size))
            assert "error" not in result, result.get("error")
            return result

        try:
            assert call("demo")["dims"][1:] == [120, 5]
            assert call("preview", height=117)["dims"][1:] == [117, 5]
            dims100, faces100 = measure(
                base64.b64decode(call("3mf", height=100)["output"])
            )
            assert dims100[1:] == [100, 5]
            print("100 mm:", dims100, faces100, flush=True)
            data = base64.b64decode(call("3mf", height=120)["output"])
            dims120, faces120 = measure(data)
            assert dims120[1:] == [120, 5] and faces120 > faces100
            print("120 mm:", dims120, faces120, flush=True)
            (folder / "portrait-120.3mf").write_bytes(data)
            for cmd, suffix in [("svg", ".svg"), ("layers", "-layers.svg")]:
                data = base64.b64decode(call(cmd, height=120)["output"])
                svg = ET.fromstring(data)
                assert svg.attrib["height"] == "120.0000mm"
                assert abs(float(svg.attrib["width"][:-2]) - dims120[0]) < 0.1
                if cmd == "layers":
                    assert float(svg[-1].attrib["data-z-mm"]) == 5
                else:
                    assert svg.find(".//{*}g[@id='letters']/{*}path") is not None
                (folder / ("portrait-120" + suffix)).write_bytes(data)
                print(cmd, svg.attrib["width"], svg.attrib["height"], flush=True)
        finally:
            w.stdin.close()
            w.wait(timeout=15)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    check(
        Path(sys.argv[1]) if len(sys.argv) > 1 else root / "Слепок.app",
        root / "examples/sizes",
    )
