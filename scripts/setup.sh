#!/bin/sh
# One-time setup (Mac and Linux): makes .venv (Python 3.12), installs the pinned packages,
# runs the tests, then asks for the model, the API key and the SEC contact.
set -eu
cd "$(dirname "$0")/.."
if ! command -v uv >/dev/null; then
  echo "First install uv (one line), open a new terminal, and run this script again:"
  echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi
uv venv --python 3.12 --allow-existing .venv
uv pip sync --python .venv/bin/python --require-hashes requirements.lock
uv pip install --python .venv/bin/python --no-deps -e .
.venv/bin/pytest -q
.venv/bin/python -m sidekick setup
