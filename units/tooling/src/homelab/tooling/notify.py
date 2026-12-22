"""Compatibility wrapper for the boot-contract runtime notify module."""

from __future__ import annotations

import sys

from homelab.boot_helper import notify as _impl

sys.modules[__name__] = _impl
