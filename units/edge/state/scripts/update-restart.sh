#!/bin/sh
# Thin shim: the update-window restart recorder lives in units/tooling.
PYTHONPATH=/usr/lib/homelab/tooling-src exec python3 -m homelab.tooling.cli update-restart "$@"
