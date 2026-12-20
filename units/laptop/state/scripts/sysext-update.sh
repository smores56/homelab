#!/bin/sh
# Thin shim: the runtime extension updater lives in units/tooling.
PYTHONPATH=/usr/lib/homelab/tooling-src exec python3 -m homelab.tooling.cli sysext-update "$@"
