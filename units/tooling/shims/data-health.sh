#!/bin/sh
# Installed as /usr/libexec/data-health: a thin host shim into the Python tooling CLI.
exec env PYTHONPATH=/usr/lib/homelab/tooling-src python3 -m homelab.tooling.cli data-health "$@"
