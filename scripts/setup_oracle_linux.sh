#!/bin/bash
set -euo pipefail

python3 -m venv "${VENV_PATH:-.venv}"
"${VENV_PATH:-.venv}/bin/python" -m pip install -r requirements.txt
