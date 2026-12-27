#!/usr/bin/env bash
# Compatibility wrapper: the shared recipe lives in hosts/shared/sysext.
self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$self_dir/../../.." && pwd)
exec "$repo/hosts/shared/sysext/onepassword-payload.sh" "$@"
