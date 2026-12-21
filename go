#!/bin/bash
set -eu
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1
export PATH=/usr/bin:/bin
if [[ ${2:-} == crop ]]; then exec .venv-local/bin/python -EsB exposure.py "$@"; fi
exec .venv-local/bin/python -EsB workflow.py "$@"
