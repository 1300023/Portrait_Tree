"""Compare the native batch fixture with individual exports from the Mac app."""

import base64
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import zipfile
from xml.etree import ElementTree as ET


def mesh(data):
    with zipfile.ZipFile(BytesIO(data)) as archive:
        assert archive.testzip() is None
        return archive.read("3D/3dmodel.model")


def check(bundle, folder):
    binary = bundle / "Contents/Resources/relief-worker/relief-worker"
    cases = [("heart", "pearls"), ("tree", "knit")]
    shared = dict(
        height=100, inscription="София", year="2026", symbol="star", backing=False
    )
    assert len(list(folder.glob("*.3mf"))) == 2
    assert len(list(folder.glob("*.svg"))) == 4
    with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as w:

        def call(cmd, **settings):
            q = dict(cmd=cmd, auto=True, settings=dict(shared, **settings))
            w.stdin.write((json.dumps(q) + "\n").encode())
            w.stdin.flush()
            size = int.from_bytes(w.stdout.read(4), "big")
            result = json.loads(w.stdout.read(size))
            assert "error" not in result, result.get("error")
            return result

        try:
            assert call("demo", rim="braid")["mesh"]
            for i, (shape, rim) in enumerate(cases, 1):
                for cmd, suffix in (
                    ("3mf", "портрет.3mf"),
                    ("svg", "портрет.svg"),
                    ("layers", "портрет по высоте.svg"),
                ):
                    (path,) = folder.glob(f"{i:02} — *{suffix}")
                    batch = path.read_bytes()
                    single = base64.b64decode(call(cmd, shape=shape, rim=rim)["output"])
                    if cmd == "3mf":
                        # Ignore ZIP timestamps, compare all vertices and triangles.
                        assert mesh(batch) == mesh(single)
                    else:
                        assert batch == single
                        svg = ET.fromstring(batch)
                        assert not svg.findall(".//{*}image")
                        if cmd == "layers":
                            assert float(svg[-1].attrib["data-z-mm"]) == 5
                        else:
                            for key in ("letters", "emblems", "plate"):
                                assert (
                                    svg.find(f".//{{*}}g[@id='{key}']/{{*}}path")
                                    is not None
                                )
                    print(shape, cmd, "OK", flush=True)
        finally:
            w.stdin.close()
            w.wait(timeout=15)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    check(
        Path(sys.argv[1]) if len(sys.argv) > 1 else root / "Слепок.app",
        Path(sys.argv[2]) if len(sys.argv) > 2 else root / "examples/variants",
    )
