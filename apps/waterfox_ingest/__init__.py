"""Waterfox: the provider half of the browsing-history collector.

Waterfox speaks Mozilla's Firefox Sync, so this deployment runs a real Waterfox
in the account (in a virtual framebuffer, because Sync needs a browser window)
rather than a client that reimplements the protocol. A
one-time seed unit plants the browser's profile before it starts -- a
``places.sqlite`` history copy and the Firefox Accounts session the desktop's own
sign-in wrote -- and ``snapshot`` takes the one quiesced copy of the profile
database that the raw collector reads.

``lib/python/data_plane/collectors/raw/browsing.py`` describes the shape of what
lands and ``hosts/server/runbook.md``, "Collector sign-ins", is the operator's
half: exporting the profile, staging it, and proving a new visit arrives.
"""

__all__ = ["seed", "snapshot"]
