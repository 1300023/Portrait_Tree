#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PYINSTALLER_CONFIG_DIR="$PWD/build/pyinstaller-cache"
.venv/bin/python -m PyInstaller --noconfirm relief-worker.spec
