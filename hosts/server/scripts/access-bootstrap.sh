#!/bin/sh
# Thin shim: the bootstrap behavior lives in units/tooling.
PYTHONPATH=/usr/lib/homelab/tooling-src exec python3 -m homelab.tooling.cli access-bootstrap "$@"
