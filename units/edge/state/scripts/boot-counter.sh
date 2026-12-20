#!/bin/sh
# Thin shim: the boot counter installer lives in units/tooling.
exec /usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli boot-counter-install "$@"
