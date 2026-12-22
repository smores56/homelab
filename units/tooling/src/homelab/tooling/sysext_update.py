"""Compatibility wrapper for the boot-contract runtime sysext_update module."""

from __future__ import annotations

import sys

from homelab.boot_helper import sysext_update as _impl

sys.modules[__name__] = _impl
