"""Compatibility wrapper for the boot-contract runtime server_services module."""

from __future__ import annotations

import sys

from homelab.boot_helper import server_services as _impl

sys.modules[__name__] = _impl
