#!/bin/bash
set -eu
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1
export PATH=/usr/bin:/bin
exec .venv-local/bin/python -EsB studio.py "$@"
