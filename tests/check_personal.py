"""Generate and validate the six demo designs using the packaged worker."""

from pathlib import Path
import base64
import json
import subprocess
import sys
import zipfile
from xml.etree import ElementTree as ET

cases = [
    dict(shape="circle", rim="braid", inscription="София", symbol="star"),
    dict(
        shape="heart",
        rim="pearls",
        inscription="Алиса",
        symbol="heart",
        typeface="italic",
        lettering="engraved",
    ),
    dict(
        shape="oval",
        rim="laurel",
        inscription="Мария",
        symbol="bow",
        symbol_place="opposite",
        typeface="serif",
    ),
    dict(
        shape="tree",
        rim="knit",
        inscription="Мила",
        symbol="snow",
        placement="straight",
    ),
    dict(
        shape="flake",
        rim="cord",
        inscription="Кристина",
        symbol="star",
        lettering="engraved",
    ),
    dict(
        shape="silhouette",
        rim="plain",
        inscription="Аня",
        symbol="bow",
        typeface="serif",
        placement="straight",
    ),
]
root = Path(__file__).resolve().parents[1]
folder = root / "examples" / "personal"
folder.mkdir(parents=True, exist_ok=True)
bundle = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "Слепок.app"
binary = bundle / "Contents/Resources/relief-worker/relief-worker"

with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as w:

    def call(command, params):
        packet = dict(
            cmd=command,
            auto=True,
            settings=dict(height=100, backing=False, year="2026", **params),
        )
        w.stdin.write((json.dumps(packet) + "\n").encode())
        w.stdin.flush()
        result = json.loads(w.stdout.read(int.from_bytes(w.stdout.read(4), "big")))
        assert "error" not in result, result.get("error")
        return result

    try:
        for i, cfg in enumerate(cases):
            shape = cfg["shape"]
            model = call("preview" if i else "demo", cfg)
            assert model["mesh"] and model["letterHeight"] > 2.9
            print(shape, model["dims"], model["letterHeight"], flush=True)
            del model
            for command, suffix in (
                ("3mf", ".3mf"),
                ("svg", ".svg"),
                ("layers", "-layers.svg"),
            ):
                data = base64.b64decode(call(command, cfg)["output"])
                path = folder / (shape + suffix)
                path.write_bytes(data)
                if command == "3mf":
                    with zipfile.ZipFile(path) as archive:
                        assert archive.testzip() is None
                else:
                    doc = ET.fromstring(data)
                    assert not doc.findall(".//{*}image") and not doc.findall(
                        ".//{*}text"
                    )
                    if command == "svg":
                        for name in ["letters", "plate", "emblems"]:
                            assert (
                                doc.find(f".//{{*}}g[@id='{name}']/{{*}}path")
                                is not None
                            )
                    else:
                        assert float(doc[-1].attrib["data-z-mm"]) == 5
                print(path.name, len(data), flush=True)
    finally:
        w.stdin.close()
        w.wait(timeout=15)
