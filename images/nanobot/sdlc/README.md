# Vendored sdlc CLI

Copied from `smores56/sdlc` at `7483172` so the nanobot image has the CLI at
build time without a private-repo credential in CI. Re-copy all three modules
from that repository when the CLI changes; the `sdlc` wrapper in
`images/nanobot/bin/sdlc` runs `sdlc_issues.py` with the sdlc token.

The skills are vendored into the bootc image at
`hosts/server/rootfs/usr/share/homelab/agent/skills/`, because the seed unit
mounts that tree and copies them into the agent's workspace.
