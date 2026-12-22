#!/bin/sh
# Installed as /usr/libexec/data-health: a thin host shim into the boot helper runtime.
exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli data-health "$@"
