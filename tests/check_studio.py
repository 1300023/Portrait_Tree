"""End-to-end check of the installed Mac worker, including file-level isolation."""

from pathlib import Path
import base64
import hashlib
from io import BytesIO
import json
import subprocess
import sys
import zipfile
from xml.etree import ElementTree as ET

root = Path(__file__).resolve().parents[1]
folder = root / "examples" / "studio"
folder.mkdir(parents=True, exist_ok=True)
bundle = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "Слепок.app"
binary = bundle / "Contents/Resources/relief-worker/relief-worker"
settings = dict(height=100, shape="circle", rim="knit", backing=False)
strokes = [
    dict(
        tool="smooth",
        radius=0.033,
        strength=55,
        points=[[0.422, 0.445], [0.454, 0.455]],
    ),
    dict(
        tool="raise",
        radius=0.011,
        strength=30,
        points=[[0.416, 0.383], [0.433, 0.378], [0.451, 0.379]],
    ),
    dict(
        tool="lower",
        radius=0.009,
        strength=25,
        points=[[0.55, 0.376], [0.563, 0.369], [0.577, 0.368]],
    ),
    dict(
        tool="erase",
        radius=0.009,
        strength=100,
        points=[[0.322, 0.311], [0.323, 0.319]],
    ),
]
with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as w:

    def call(cmd, **params):
        q = {
            "cmd": cmd,
            "settings": settings,
            "auto": True,
            "strokes": strokes,
            **params,
        }
        w.stdin.write((json.dumps(q) + "\n").encode())
        w.stdin.flush()
        result = json.loads(w.stdout.read(int.from_bytes(w.stdout.read(4), "big")))
        assert "error" not in result, result.get("error")
        return result

    def mesh_hash(blob):
        with zipfile.ZipFile(BytesIO(blob)) as archive:
            assert archive.testzip() is None
            return hashlib.sha256(archive.read("3D/3dmodel.model")).digest()

    try:
        assert call("demo")["mesh"]
        demo = base64.b64encode((root / "assets/portrait.png").read_bytes()).decode()
        invalid = call(
            "views", view="edit", angleFiles=[dict(name="repeat.png", data=demo)]
        )
        assert invalid["viewMessages"] and invalid["usedViews"] == 0
        assert call("preview", view="edit", maskMode=True)["editorImage"]
        before = mesh_hash(base64.b64decode(call("3mf", strokes=[])["output"]))
        file = base64.b64decode(call("3mf")["output"])
        edited = mesh_hash(file)
        assert before != edited
        (folder / "portrait-edited.3mf").write_bytes(file)
        for nozzle, layer in [(0.4, 0.12), (0.6, 0.2)]:
            check = call(
                "preview", view="print", nozzle=nozzle, layer=layer, firstLayer=0.20
            )
            assert check["risks"]
            if layer == 0.12:
                assert check["simulation"]["layers"] == 41
            print(check["simulation"], flush=True)
        assert edited == mesh_hash(
            base64.b64decode(call("3mf", view="print", layer=0.2, nozzle=0.6)["output"])
        )
        for cmd, name in [
            ("svg", "portrait-edited.svg"),
            ("layers", "portrait-edited-layers.svg"),
        ]:
            data = base64.b64decode(call(cmd)["output"])
            assert ET.fromstring(data).find(".//{*}path") is not None
            (folder / name).write_bytes(data)
        print("3MF changed after editing, unchanged after slicing. Two valid SVGs.")
    finally:
        w.stdin.close()
        w.wait(timeout=15)
