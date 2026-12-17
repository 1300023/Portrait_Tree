#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
app=build/Preview.app/Contents
mkdir -p "$app/MacOS" "$app/Resources" /tmp/slepok-tests
cp Info.plist "$app"
cp -R ui "$app/Resources/"
ln -sfn "$PWD/${1:-Слепок.app}/Contents/Resources/relief-worker" "$app/Resources/relief-worker"
# Top-level Swift statements must live in main.swift in a multi-file build.
cp Host.swift build/main.swift
if [[ "${SLEPOK_STUDIO:-0}" == 1 ]]; then
    mkdir -p build/studio
    PYTHONPATH=. .venv/bin/python tests/calibration.py
fi
swiftc -D CHECK_UI -module-cache-path /tmp/slepok-modcache build/main.swift tests/CheckUI.swift -o "$app/MacOS/Slepok"
"$app/MacOS/Slepok"
