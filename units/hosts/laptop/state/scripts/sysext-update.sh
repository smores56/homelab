#!/bin/sh
# Thin shim: the runtime extension updater lives in the tiny boot helper runtime.
exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli sysext-update "$@"
