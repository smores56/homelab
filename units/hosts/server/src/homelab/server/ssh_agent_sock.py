"""Compatibility wrapper for the boot-contract runtime ssh_agent_sock module."""

from __future__ import annotations

import sys

from homelab.boot_helper import ssh_agent_sock as _impl

sys.modules[__name__] = _impl
