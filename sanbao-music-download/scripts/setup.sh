#!/usr/bin/env bash
# Create venv and install musicdl + optional cookie helper.
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${SKILL_DIR}/.venv"
WITH_COOKIES=0
case "${1:-}" in
  "") ;;
  --with-cookies) WITH_COOKIES=1 ;;
  *) echo "Usage: bash scripts/setup.sh [--with-cookies]"; exit 2 ;;
esac
if [ "$#" -gt 1 ]; then
  echo "Usage: bash scripts/setup.sh [--with-cookies]"
  exit 2
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 not found"
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "WARN: ffmpeg not found; full-track validation and optional conversion require it"
  echo "  macOS: brew install ffmpeg"
fi
if ! command -v ffprobe >/dev/null 2>&1; then
  echo "WARN: ffprobe not found; exact-title batch validation requires it"
fi

python3 -m venv "${VENV}"
# shellcheck disable=SC1091
source "${VENV}/bin/activate"
python -m pip install -U pip
python -m pip install "musicdl==2.14.2"
if [ "${WITH_COOKIES}" -eq 1 ]; then
  python -m pip install browser-cookie3
fi

echo "OK venv=${VENV}"
musicdl --version || true
echo "Activate with: source ${VENV}/bin/activate"
