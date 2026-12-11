#!/usr/bin/env bash
# Commande unique « tout tester » (Git Bash). Environnement virtuel activé au préalable :
#   source .venv/Scripts/activate
set -euo pipefail
cd "$(dirname "$0")/.."
python -m ruff check .
python -m ruff format --check .
python -m pytest
echo "Tout est vert."
