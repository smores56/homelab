"""Compatibility wrapper for the boot-contract runtime warpgate_access module."""

from __future__ import annotations

import sys

from homelab.boot_helper import warpgate_access as _impl

sys.modules[__name__] = _impl
