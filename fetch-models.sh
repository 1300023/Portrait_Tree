#!/bin/bash
# Download the model weights once. The desktop application runs offline.
set -euo pipefail
cd "$(dirname "$0")"

if shasum -c models/SHA256SUMS >/dev/null 2>&1; then
    echo "Все модели уже установлены."
    exit 0
fi

tmp=$(mktemp -d "${TMPDIR:-/tmp}/slepok.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
archive="$tmp/models.zip"
if [[ $# -eq 1 ]]; then
    archive="$1"
elif [[ $# -eq 0 ]]; then
    curl --fail --location --retry 3 --proto '=https' --output "$archive" \
        'https://github.com/1300023/Portrait_Tree/releases/download/v1.7.0/Slepok-1.7-models.zip'
else
    echo "Использование: ./fetch-models.sh [Slepok-1.7-models.zip]" >&2
    exit 2
fi

expected=c12c47d5e10cfea0af509ce5c0b67cd31d91939c4142e108aae6a2c0aa3339e5
actual=$(shasum -a 256 < "$archive" | cut -d' ' -f1)
if [[ "$actual" != "$expected" ]]; then
    echo "Контрольная сумма архива моделей не совпадает. Установка отменена." >&2
    exit 1
fi
unzip -q "$archive" 'models/*.onnx' -d "$tmp"
cp models/canonical_face_model.obj "$tmp/models/"
(cd "$tmp" && shasum -c -) < models/SHA256SUMS
for f in "$tmp"/models/*.onnx; do
    target="models/${f##*/}"
    if [[ -e "$target" || -L "$target" ]] && ! cmp -s "$f" "$target"; then
        echo "В $target уже есть другая версия. Переместите её перед установкой." >&2
        exit 1
    fi
done
mv -n "$tmp"/models/*.onnx models/
shasum -c models/SHA256SUMS
