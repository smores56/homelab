#!/bin/sh
# Thin bootstrap hook shim: dispatch to the user-domain Python CLI.
set -eu
unit_root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd -P)
PYTHONPATH=$unit_root/src${PYTHONPATH:+:$PYTHONPATH}
export PYTHONPATH
exec python3 -m homelab.dotfiles.cli check-yubikey-interfaces "$@"
