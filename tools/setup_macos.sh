#!/bin/bash
# One-step setup of DepthDriver on a macOS machine (issue #3035, docs/macos-setup.md).
#
#   bash tools/setup_macos.sh              install everything and start ComfyUI
#   bash tools/setup_macos.sh --no-start   install everything, leave ComfyUI stopped
#
# Builds the repo's .venv, installs the optional ffmpeg and Tesseract with
# Homebrew when they are missing, then runs `dd setup --profile macos-6gb`.
# Every step is skipped when its result already stands.
set -euo pipefail

cd "$(dirname "$0")/.."

if [ "$(uname -s)" != "Darwin" ]; then
  echo "setup_macos.sh is for macOS. On other systems run: dd setup" >&2
  exit 1
fi

if [ ! -x .venv/bin/python ]; then
  if command -v uv >/dev/null 2>&1; then
    uv venv -q --python 3.12 .venv
  else
    python3 -m venv .venv
  fi
fi

if ! .venv/bin/python -c "import depthdriver, yaml, PIL, numpy, cv2, fastapi, uvicorn, websockets" 2>/dev/null; then
  if command -v uv >/dev/null 2>&1; then
    uv pip install -q --python .venv/bin/python -e ".[studio,cv]"
  else
    .venv/bin/python -m pip install -q -e ".[studio,cv]"
  fi
fi

if command -v brew >/dev/null 2>&1; then
  for tool in ffmpeg tesseract; do
    command -v "$tool" >/dev/null 2>&1 || HOMEBREW_NO_AUTO_UPDATE=1 brew install "$tool"
  done
fi

exec .venv/bin/python -m depthdriver setup --profile macos-6gb "$@"
