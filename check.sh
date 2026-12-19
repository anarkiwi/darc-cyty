#!/bin/sh
set -e
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
black --check darc_cyty tests tools
pylint --fail-under=10 darc_cyty tests tools
pysayme check --behaviour
pytest tests -n 2 -q --cov=darc_cyty --cov-fail-under=85
