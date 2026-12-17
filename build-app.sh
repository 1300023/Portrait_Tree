#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
if ! shasum -c models/SHA256SUMS; then
    echo "Проверьте модели в models/ или запустите ./fetch-models.sh" >&2
    exit 1
fi
./build-engine.sh
bundle="${1:-Слепок.app}"
app="$bundle/Contents"
resources="$app/Resources"
mkdir -p "$app/MacOS" "$resources"
cp Info.plist "$app/"
cp assets/Icon.icns "$resources/"
cp -R ui "$resources/"
ditto dist/relief-worker "$resources/relief-worker"
.venv/bin/python - "$resources" <<'PY'
from pathlib import Path
from importlib.metadata import distribution
import sys
import sysconfig
out = Path(sys.argv[1]) / "Licenses.txt"
with out.open("w") as stream:
    for name in ("numpy","opencv-python-headless","Pillow","pillow-heif","shapely","onnxruntime","contourpy","pyinstaller","packaging","flatbuffers","protobuf"):
        dep=distribution(name)
        for f in dep.files:
            if f.name.lower().startswith(("license","copying","thirdpartynotices")) and f.suffix not in (".py",".xml",".pyc"):
                stream.write(f"\n\n{name} {dep.version} — {f}\n\n")
                stream.write(f.read_text(encoding="utf-8"))
    stream.write((Path(sysconfig.get_path("stdlib"))/"LICENSE.txt").read_text())
PY
swiftc -target arm64-apple-macosx14.0 -module-cache-path "$PWD/build/modules" -O Host.swift -o "$app/MacOS/Slepok"
codesign --force --sign - --timestamp=none "$bundle"
codesign --verify --strict --verbose=2 "$bundle"
