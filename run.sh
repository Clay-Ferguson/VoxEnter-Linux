#!/usr/bin/env bash
# Run VoxEnter straight from this checkout, on Ubuntu's own python3 and packages.
#
# There is nothing to build or install here beyond those packages, which are the
# ones the .deb depends on: with VoxEnter installed, they are already there.
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
WINDOWCHROME="$HERE/../windowchrome"
PACKAGES=(python3-pyqt6 python3-sounddevice python3-numpy python3-yaml
  whisper.cpp libggml0-backend-vulkan mesa-vulkan-drivers)

missing=()
for package in "${PACKAGES[@]}"; do
  [ "$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null)" = installed ] || missing+=("$package")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "Error: VoxEnter needs these Ubuntu packages. Install them with:" >&2
  echo "  sudo apt install ${missing[*]}" >&2
  exit 1
fi

if [ ! -f "$WINDOWCHROME/windowchrome/__init__.py" ]; then
  echo "Error: windowchrome not found. Clone it beside this checkout:" >&2
  echo "  git clone https://github.com/Clay-Ferguson/windowchrome.git $WINDOWCHROME" >&2
  exit 1
fi

# -s keeps pip-installed copies in ~/.local out of the way of Ubuntu's.
cd "$HERE"
PYTHONPATH="$WINDOWCHROME" exec /usr/bin/python3 -s -m voice_typer "$@"
