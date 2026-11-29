"""Run the verifier as `python3 -m deploy`, the checkout's way to reach it."""

from __future__ import annotations

import sys

from .verify import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
