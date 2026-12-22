#!/usr/bin/env bash
# Compatibility wrapper: the shared recipe lives in units/platform/state/sysext.
self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$self_dir/../../../../.." && pwd)
exec "$repo/units/platform/state/sysext/onepassword-payload.sh" "$@"
