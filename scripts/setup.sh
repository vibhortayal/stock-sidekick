#!/bin/sh
# One-time setup: makes .venv (Python 3.12), installs the pinned packages, runs the tests.
set -eu
cd "$(dirname "$0")/.."
command -v uv >/dev/null || { echo "Install uv first: https://docs.astral.sh/uv/"; exit 1; }
uv venv --python 3.12 --allow-existing .venv
uv pip sync --python .venv/bin/python --require-hashes requirements.lock
uv pip install --python .venv/bin/python --no-deps -e .
.venv/bin/pytest
echo "Setup is complete. Next: .venv/bin/python -m sidekick sources"
