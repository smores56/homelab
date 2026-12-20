#!/bin/sh
# Thin shim: the runtime extension updater lives in homelab.tooling.
exec /usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli sysext-update "$@"
