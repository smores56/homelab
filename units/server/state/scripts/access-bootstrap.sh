#!/bin/sh
# Thin shim: the bootstrap behavior lives in units/tooling.
exec /usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli access-bootstrap "$@"
