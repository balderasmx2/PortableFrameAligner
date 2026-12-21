#!/bin/bash
set -eu
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1
if [[ ${2:-} == crop ]]; then exec .venv/bin/python -B exposure.py "$@"; fi
exec .venv/bin/python -B workflow.py "$@"
