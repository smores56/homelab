"""Compatibility wrapper for the boot-contract runtime data_health module."""

from __future__ import annotations

import sys

from homelab.boot_helper import data_health as _impl

sys.modules[__name__] = _impl
