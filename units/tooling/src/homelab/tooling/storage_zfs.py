"""Compatibility wrapper for the boot-contract runtime storage_zfs module."""

from __future__ import annotations

import sys

from homelab.boot_helper import storage_zfs as _impl

sys.modules[__name__] = _impl
