# ffsclient

Tiny scratch image carrying the pinned upstream Firefox Sync client static
binary (`Mikescher/firefox-sync-client` v1.11.0, verified by SHA-256) and CA
certificates. The Materia `collectors` component runs it every fifteen minutes
as `ffsclient-history.service` to write `/srv/history/history.json`; the
session file is operator-created under `/var/lib/state/collectors/ffs`. The
service joins the sealed `agent-gateway.network` bridge at `10.89.75.5` and
reaches Firefox Sync only through the secret-free egress proxy
`http://10.89.75.4:18012`.

Build and publish inputs are the catalog row `ffsclient` in
`packages/control/src/homelab/control/inventory/_catalog.py` and the matching pins in
`hosts/shared/pins.env`. The image has no shell, package manager or
writable paths; `HOME=/tmp` is supplied so a scratch container has a HOME.
