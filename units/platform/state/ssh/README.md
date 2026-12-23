# Timed root SSH grants

`ssh-grant-shell` is the forced command for a transient root key line in
`/run/homelab/ssh-grants/root`: it runs the session in a transient
`systemd-run --scope` with `RuntimeMaxSec=<ttl>`, so expiry kills the session
and its children. `ssh-grant grant <ttl> <public-key-file>` writes that line
with an OpenSSH `expiry-time=` and the forced command; `revoke` removes it and
stops active grant scopes; `status` reports the expiry and active scopes.

The grant directory lives on tmpfs, so reboot clears it. The host image,
`AuthorizedKeysFile` / tmpfiles policy, root-only control-key transport to
smortress/edge/laptop and the live timed-SSH proof are wired by the gated
`proof-timed-ssh-grant` and `access-tailnet-monitoring-tofu` work; Warpgate
stays until that proof passes.
