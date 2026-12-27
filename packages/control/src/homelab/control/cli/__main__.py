"""Allow `python -m homelab.control.cli` to run the real dispatcher."""

from homelab.control.cli import main

raise SystemExit(main())
