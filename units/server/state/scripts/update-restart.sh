#!/bin/sh
# Thin shim: the update-window restart recorder lives in units/tooling.
exec /usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli update-restart "$@"
