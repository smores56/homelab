"""Compatibility wrapper for the boot-contract runtime firewall module."""

from __future__ import annotations

import sys

from homelab.boot_helper import firewall as _impl

sys.modules[__name__] = _impl
