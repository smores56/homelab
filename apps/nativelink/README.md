# NativeLink: the build cache, scheduler and execution worker

`nativelink.pkl` is the one source for NativeLink's CAS, Action Cache,
scheduler and bounded execution worker: the upstream image, private network,
cache and scratch mounts, worker resources and service metadata. It is one
component of `apps/materia.pkl`; `apps/render.sh` writes that aggregate to
`apps/materia`, the Materia repository the host reads over Git with
`source_subpath = apps/materia`. The operator apply and probes are in
`hosts/server/runbook.md` §5.29.

The component runs three containers on its own network. Nothing on the private
ports is published; only the PR/main mTLS listeners are published on host
loopback for the raw TCP Tailscale Services the public builder edge reads:

- `nativelink-cas` serves the internal plain `cas-client` listener on 50051,
  the PR and main mTLS listeners on 50053 and 50054, and a private health
  listener on 50061. CAS content is wrapped in `verify` with `verify_size` and
  `verify_hash`; both filesystem stores evict within their bounds. The PR
  listener sees the Action Cache read-only.
- `nativelink-scheduler` reaches CAS and AC over the component network and runs
  the in-memory `simple` scheduler. It serves the PR and main mTLS listeners on
  50055 and 50056 with Action Cache, execution and remote-execution
  capabilities for its own instance (`pr` and `main`), and keeps the worker
  API, admin and health listener on the private port 50061. It bounds queued
  actions no worker can take at 60 seconds (`no_worker_action_timeout_s` and
  `unsatisfiable_action_timeout_s`), and has no writable volume, so a restart
  discards queues and workers/clients retry. The worker exposes its own health
  listener on the private port 50062, and the PR/main listeners never advertise
  the worker, admin or health services.
- `nativelink-worker` is the separate bounded execution worker. It mounts only
  its 50 GiB scratch directory (`/var/lib/nativelink/worker`, backed by
  `/var/lib/restic/ssd/nativelink/worker`) and its read-only
  `worker.json5`; it has no step-ca state, Podman socket, host secret or other
  sensitive mount. Podman caps it at 4 CPUs and 8 GiB RAM, and `worker.json5`
  sets `max_inflight_tasks: 1`, `use_namespaces: true` and
  `use_mount_namespace: true`; the container is privileged because those Linux
  namespaces require it. The scheduler's worker API stays on the component
  network at 50061 and the worker health listener stays on 50062, neither ever
  published. The worker never uploads Action Cache results, so a PR execution
  cannot write the shared cache.

The CAS and scheduler containers mount `/var/lib/step-ca/pr` and
`/var/lib/step-ca/main` read-only: the separate PR/main roots verify clients,
the operator-issued `tls/serving.crt` and `tls/serving.key` serve each listener,
and `tls/crl.pem` is the CRL file; the CA, edge staging and rotation are in
`hosts/server/runbook.md` §5.30. The public builder edge routes `Execution`,
`Capabilities` and `/google.longrunning.Operations/` to the scheduler execution
listener and CAS/Action Cache/ByteStream to the cache listener. Live OIDC, mTLS,
worker execution, fork-local behavior and outage fallback proofs belong to
`task:operator-runtime-validation`.

CI enables remote execution through `infra/scripts/remote-pants.sh`. A
same-repository pull request gets the `pr` instance and a direct push to
`refs/heads/main` gets `main`; the helper exchanges the GitHub OIDC token at
`builder.sammohr.dev/ca/<tier>` for a one-hour client certificate, checks the CA
health and the tier's `Capabilities` response with `exec_enabled`, and only then
runs Pants with remote execution and `grpcs://builder.sammohr.dev` mTLS. Forks,
dispatches, schedules and every other event stay local without requesting a
credential, and any auth, health or remote Pants failure retries the command
locally with remote execution and remote caches disabled. The scheduler's
60-second no-worker and unsatisfiable timeouts plus the helper's 300-second
Pants remote deadline bound a stuck remote attempt before that retry. Remote
execution is never required for a build to succeed.

## Local checks

```sh
mise run materia-render                 # rewrite apps/materia
apps/render.sh --check                  # what the gate runs
(cd apps && pkl test)                   # every component's facts and examples
for config in apps/materia/components/nativelink/*.json5; do
  nativelink --check "$config"          # the real parser; CI installs the pin
done
bats infra/scripts/tests/remote-pants.bats
```

## Storage and backup

The cache is a dedicated sibling directory on the Samsung 970 ext4 SSD at
`/var/lib/restic/ssd/nativelink`, separate from and not inside the Restic
repository subtree at `/var/lib/restic/ssd/restic`. The CAS store is bounded to
50 GiB and the Action Cache to 5 GiB by NativeLink eviction; the worker's 50 GiB
scratch lives under the same tree, so the hard-link requirement with the CAS
fast tier stays on one filesystem. `hosts/server/rootfs/etc/tmpfiles.d/homelab.conf`
creates the root-owned directories, and both the CAS and worker units require
`var-lib-restic-ssd.mount` so a missing disk fails the unit instead of writing
onto the root filesystem.

There is no resticprofile profile or backup unit for this component: CAS loss
is a cold rebuild, the scheduler holds no state, the worker scratch is
disposable, and cache data is excluded from backup.

## Health

The Beszel agent carries the host system D-Bus socket with
`SERVICE_PATTERNS=*.service` and charts `/var/lib/restic/ssd/nativelink` as
`/extra-filesystems/nativelink`, so the dashboard reports NativeLink's systemd
services (`nativelink-cas.service`, `nativelink-scheduler.service` and
`nativelink-worker.service`) and cache filesystem usage/I/O. Live warm-hit,
cold-fallback, remote-execution worker and dashboard proofs belong to
`task:operator-runtime-validation`.
