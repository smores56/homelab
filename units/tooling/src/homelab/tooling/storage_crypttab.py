"""Compatibility wrapper for the boot-contract runtime storage_crypttab module."""

from __future__ import annotations

import sys

from homelab.boot_helper import storage_crypttab as _impl

sys.modules[__name__] = _impl
