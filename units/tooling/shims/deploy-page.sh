#!/bin/sh
# Installed as /usr/libexec/deploy-page: a thin host shim into the Python tooling CLI.
exec env PYTHONPATH=/usr/lib/homelab/tooling-src python3 -m homelab.tooling.cli deploy-page "$@"
