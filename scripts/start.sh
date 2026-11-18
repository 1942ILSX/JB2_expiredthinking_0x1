#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ -n "${JBROWSE_DATASET:-}" ]; then
  exec .venv/bin/python -m jbrowse_demo.backend
fi
if [ ! -f data/ref.fa ]; then
  .venv/bin/python -m jbrowse_demo.fixtures > /dev/null
fi
.venv/bin/python scripts/make_jbrowse_config.py
if [ ! -f demo.jbrowse ]; then
  cp config.json demo.jbrowse
fi
exec .venv/bin/python -m jbrowse_demo.backend
