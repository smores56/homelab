#!/bin/sh
# Thin shim: the boot counter installer lives in units/tooling.
PYTHONPATH=/usr/lib/homelab/tooling-src exec python3 -m homelab.tooling.cli boot-counter-install "$@"
