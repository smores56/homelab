# Timed root SSH grants

`ssh-grant-shell` is the forced command for a transient root key line in
`/run/homelab/ssh-grants/root`: it runs the session in a transient
`systemd-run --scope` with `RuntimeMaxSec=<ttl>`, so expiry kills the session
and its children. `ssh-grant grant <ttl> <public-key-file>` writes that line
with an OpenSSH `expiry-time=` and the forced command, and labels the file
`ssh_home_t` under SELinux so `sshd_session_t` can read it from `/run`;
`revoke` removes it and stops active grant scopes; `status` reports the expiry
and active scopes.

The grant directory lives on tmpfs, so reboot clears it, and each host's
tmpfiles removes `/run/homelab/ssh-grants/root` at userspace start so a
soft reboot cannot preserve a grant either. The server, edge and
laptop Containerfiles install both helpers under `/usr/libexec`, their
tmpfiles fragments create `/run/homelab/ssh-grants` `0700 root:root`, and each
host's sshd `AuthorizedKeysFile` includes `/run/homelab/ssh-grants/%u`. On a
built host root runs `/usr/libexec/ssh-grant grant <ttl> <key.pub>`, `status`
or `revoke`. The root-only control-key transport over tailnet and the live timed-SSH proof
remain gated by `proof-timed-ssh-grant` and `access-tailnet-monitoring-tofu`;
Warpgate stays until that proof passes.
