# NativeLink: the build cache and scheduler

`nativelink.pkl` is the one source for NativeLink's CAS, Action Cache and
scheduler: the upstream image, private network, cache mounts and service
metadata. It is one component of `apps/materia.pkl`; `apps/render.sh` writes
that aggregate to `apps/materia`, the Materia repository the host reads over
Git with `source_subpath = apps/materia`. The operator apply and probes are in
`hosts/server/runbook.md` §5.29.

The component runs two containers on its own network. Nothing on the private
port is published; only the PR/main mTLS listeners are published on host
loopback for the raw TCP Tailscale Services the public builder edge reads:

- `nativelink-cas` serves the internal plain `cas-client` listener on 50051,
  the PR and main mTLS listeners on 50053 and 50054, and a private health
  listener on 50061. CAS content is wrapped in `verify` with `verify_size` and
  `verify_hash`; both filesystem stores evict within their bounds. The PR
  listener sees the Action Cache read-only.
- `nativelink-scheduler` reaches CAS and AC over the component network and runs
  the in-memory `simple` scheduler. It serves the PR and main mTLS listeners on
  50055 and 50056, with no execution or workers service yet, and keeps the
  worker API, admin and health listener on the private port 50061. It has no
  writable volume, so a restart discards queues and workers/clients retry; no
  worker is deployed and remote execution stays disabled until a later task
  enables it.

Both containers mount `/var/lib/step-ca/pr` and `/var/lib/step-ca/main`
read-only: the separate PR/main roots verify clients, the operator-issued
`tls/serving.crt` and `tls/serving.key` serve each listener, and `tls/crl.pem` is
the CRL file; the CA, edge staging and rotation are in `hosts/server/runbook.md`
§5.30. Live OIDC, mTLS and build proofs belong to
`task:operator-runtime-validation`.

## Local checks

```sh
mise run materia-render                 # rewrite apps/materia
apps/render.sh --check                  # what the gate runs
(cd apps && pkl test)                   # every component's facts and examples
for config in apps/materia/components/nativelink/*.json5; do
  nativelink --check "$config"          # the real parser; CI installs the pin
done
```

## Storage and backup

The cache is a dedicated sibling directory on the Samsung 970 ext4 SSD at
`/var/lib/restic/ssd/nativelink`, separate from and not inside the Restic
repository subtree at `/var/lib/restic/ssd/restic`. The CAS store is bounded to
50 GiB and the Action Cache to 5 GiB by NativeLink eviction; the future worker's
50 GiB scratch lives under the same tree, along with its 4 CPU and 8 GiB shape,
so the hard-link requirement with the CAS fast tier stays on one filesystem.
`hosts/server/rootfs/etc/tmpfiles.d/homelab.conf` creates the root-owned
directories, and the CAS unit requires `var-lib-restic-ssd.mount` so a missing
disk fails the unit instead of writing onto the root filesystem.

There is no resticprofile profile or backup unit for this component: CAS loss
is a cold rebuild, the scheduler holds no state, and cache data is excluded from
backup.

## Health

The Beszel agent carries the host system D-Bus socket with
`SERVICE_PATTERNS=*.service` and charts `/var/lib/restic/ssd/nativelink` as
`/extra-filesystems/nativelink`, so the dashboard reports NativeLink's systemd
services and cache filesystem usage/I/O. Live warm-hit, cold-fallback and
dashboard proofs belong to `task:operator-runtime-validation`.
