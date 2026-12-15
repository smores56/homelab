# Agent sandbox spike

pre-spike-main: 8aea826a60ff8260436fda5a1fcf7003e0e52caf

## Prerequisites source=base-image

The laptop's four rootless prerequisites — `podman`, `passt`, `fuse-overlayfs`
and `netavark` — are supplied by its base image, not by this repository, so no
bootc, sysext or package change is needed. The base is
`quay.io/fedora/fedora-bootc:45` (`FEDORA_VERSION=45` in
`hosts/laptop/pins.env`), which resolves to Fedora's standard bootc manifest: it
includes `podman` and `skopeo`, `podman` requires `containers-common-extra`,
which requires `netavark` and `passt`, and `containers-common` recommends
`fuse-overlayfs` with the manifest's weak dependencies enabled.

Evidence available without a laptop shell: the published laptop image
`ghcr.io/smores56/homelab/laptop:latest`, built 2026-12-14T06:32Z from
`d90588af` on base digest
`sha256:ef0ad199732856bdd634bcca5e41ef3ae44ce796fba6a64359813ab4338746b2`
(version `45.20261213.0`), records these exact NEVRAs in its own
`/usr/share/image-manifest/package-manifest`:

- `podman-6.2.1-1.fc45.x86_64`
- `passt-0^20261204.ga39d958-1.fc45.x86_64`
- `fuse-overlayfs-1.17-1.fc45.x86_64`
- `netavark-2.1.0-1.fc45.x86_64`

The on-host `laptop-packages` cell is task 2's measurement, not this slice's: the
prerequisite task has no laptop shell, so it is **not** recorded as passed here.
Task 2 runs on smorespro:

```sh
rpm -q podman passt fuse-overlayfs netavark
podman info --format '{{.Host.Security.Rootless}}'
```

Owner for the report's `laptop-packages` cell: base image
`quay.io/fedora/fedora-bootc:45`; no bootc or sysext package change.

## Broker evaluation

`unyolo`'s `gh-broker` is deployed as a root-owned systemd service and mints
short-lived GitHub tokens inside the host's trust boundary. `octo-sts` is a
hosted security-token service that moves that trust to an external issuer. The
follow-up input is the tradeoff, not a deployment: choose the `unyolo`
root-owned system-service broker when the host must hold the credential path;
choose hosted `octo-sts` when an external STS is acceptable and less host code
is preferred. The spike deploys neither and makes no deployment claim.

## Measurements

This file is the spike report and the table below is its tracked artifact. A row
is `cell<TAB>host<TAB>status<TAB>evidence`; `status` is `PASS`, `FAIL`,
`NOT_TESTED` or `ACCEPTED_NO_MAC`, and `evidence` is trimmed, nonempty prose
that names its raw log. Common cells get one row on each host and one
`overall` row; the laptop-only cells get only their smorespro row, which is
also their aggregate. Nothing here is measured yet: every row starts
`NOT_TESTED`, so neither the measurement nor the strict validator passes.

| cell | smortress | smorespro | overall |
|---|---|---|---|
| p0-choices | NOT_TESTED | NOT_TESTED | not recorded |
| rootless-same-store | NOT_TESTED | NOT_TESTED | not recorded |
| nested-multi-uid | NOT_TESTED | NOT_TESTED | not recorded |
| network-allow-deny | NOT_TESTED | NOT_TESTED | not recorded |
| loopback-ingress | NOT_TESTED | NOT_TESTED | not recorded |
| host-execution-negative | NOT_TESTED | NOT_TESTED | not recorded |
| cache-quota | NOT_TESTED | NOT_TESTED | not recorded |
| outer-limits | NOT_TESTED | NOT_TESTED | not recorded |
| capabilities | NOT_TESTED | NOT_TESTED | not recorded |
| selinux | NOT_TESTED | NOT_TESTED | not recorded |
| broker-shape | NOT_TESTED | NOT_TESTED | not recorded |
| agent-boundary-proof | NOT_TESTED | NOT_TESTED | not recorded |
| laptop-packages | — | NOT_TESTED | smorespro row |
| laptop-vpn | — | NOT_TESTED | smorespro row |

The table above is the index; the machine-read rows follow it. Replace each
`NOT_TESTED` row in place with the measured status and evidence for that host.
Keep one row per cell and host: a duplicate cell is a validator failure, not a
later result. The outer and browser share one named rootless IPv6 bridge with
dynamically allocated IPv4 and ULA subnets; the inner container shares the outer
network; the host output filter stays keyed on the agent UID.

p0-choices	smortress	NOT_TESTED	not run: no measurement recorded for this host
p0-choices	smorespro	NOT_TESTED	not run: no measurement recorded for this host
rootless-same-store	smortress	NOT_TESTED	not run: no measurement recorded for this host
rootless-same-store	smorespro	NOT_TESTED	not run: no measurement recorded for this host
nested-multi-uid	smortress	NOT_TESTED	not run: no measurement recorded for this host
nested-multi-uid	smorespro	NOT_TESTED	not run: no measurement recorded for this host
network-allow-deny	smortress	NOT_TESTED	not run: no measurement recorded for this host
network-allow-deny	smorespro	NOT_TESTED	not run: no measurement recorded for this host
loopback-ingress	smortress	NOT_TESTED	not run: no measurement recorded for this host
loopback-ingress	smorespro	NOT_TESTED	not run: no measurement recorded for this host
host-execution-negative	smortress	NOT_TESTED	not run: no measurement recorded for this host
host-execution-negative	smorespro	NOT_TESTED	not run: no measurement recorded for this host
cache-quota	smortress	NOT_TESTED	not run: no measurement recorded for this host
cache-quota	smorespro	NOT_TESTED	not run: no measurement recorded for this host
outer-limits	smortress	NOT_TESTED	not run: no measurement recorded for this host
outer-limits	smorespro	NOT_TESTED	not run: no measurement recorded for this host
capabilities	smortress	NOT_TESTED	not run: no measurement recorded for this host
capabilities	smorespro	NOT_TESTED	not run: no measurement recorded for this host
selinux	smortress	NOT_TESTED	not run: no measurement recorded for this host
selinux	smorespro	NOT_TESTED	not run: no measurement recorded for this host
broker-shape	smortress	NOT_TESTED	not run: no measurement recorded for this host
broker-shape	smorespro	NOT_TESTED	not run: no measurement recorded for this host
agent-boundary-proof	smortress	NOT_TESTED	not run: no measurement recorded for this host
agent-boundary-proof	smorespro	NOT_TESTED	not run: no measurement recorded for this host
laptop-packages	smorespro	NOT_TESTED	not run: no measurement recorded for this host
laptop-vpn	smorespro	NOT_TESTED	not run: no measurement recorded for this host

### After the run

For every common cell, add one aggregate row computed from the two per-host
rows: `cell<TAB>overall<TAB>STATUS<TAB>evidence`, where `STATUS` is `PASS` when
both hosts pass, or `ACCEPTED_NO_MAC` for `selinux` when either host records
that. A recorded aggregate the validator cannot recompute fails. Laptop-only
cells get no aggregate row: their smorespro row is the aggregate.

Add the exact summary only after both hosts have run every common cell:

```
summary<TAB>smortress=RECORDED smorespro=RECORDED
```

Keep each run's raw output under a unique root-owned
`/var/tmp/agent-sandbox-spike.XXXXXXXX` directory (0700) and name that path in
the cell's evidence; do not paste multi-line output into a row.
The spike script, added with the measurement run, writes those logs. The
measurement phase runs on each host and prints one per-host row per cell; it
leaves `agent-boundary-proof` `NOT_TESTED` because the proof belongs after the
cleanup and restart:

```sh
sudo infra/scripts/agent-sandbox-spike.sh --host smortress
sudo infra/scripts/agent-sandbox-spike.sh --host smorespro
```

When a host's internal deny endpoints are not auto-discovered, pass a reachable
pre-filter listener as `--deny label=host:port` and a reachable resolver as
`--internal-dns ip`; an unavailable baseline is `NOT_TESTED`, never a deny pass.
The `other-net` category is operator-supplied: pass `--deny
other-net=HOST:PORT` for an existing disposable listener on another internal
network, or `--other-net-bind ADDRESS` to start that disposable listener on a
chosen local internal address. The link-local listener uses a transient
`169.254.253.1/32` on `lo`, removed with the other throwaway resources.

After the measurement phase removes its filter and every throwaway resource and
the operator has restarted `agent-coding`, run the second phase on each host:

```sh
sudo infra/scripts/agent-sandbox-spike.sh --host smortress --boundary-proof <absolute-path-outside-the-repo>
sudo infra/scripts/agent-sandbox-spike.sh --host smorespro --boundary-proof <absolute-path-outside-the-repo>
```

The `--boundary-proof` value is operator-supplied, never a default: an absolute,
canonical, non-symlink path to the existing agent-boundary proof, lying outside
this repository, root-owned, and not group/other/agent-writable, so
sandbox-writable content cannot substitute it. It runs only after cleanup and
the `agent-coding` restart. The script refuses a relative path, a symlink, a
non-canonical path, a path inside the checkout, or a writable proof. Enter
maintenance mode before the measurement run: stop
`agent-coding` and every rootless workload, because the `agent`-UID filter
refuses to arm while one is active. The script records the prior service and
linger state in its evidence; it never stops or starts them itself. The two
operators' commands are, on each host:

```sh
uid=$(id -u agent)
sudo systemctl --machine=agent@.host --user stop agent-coding.service
sudo systemctl stop "user@$uid.service"
# after the measurement phase has removed its filter and throwaway resources:
sudo systemctl start "user@$uid.service"
sudo systemctl --machine=agent@.host --user start agent-coding.service
```

After the spike removes its filter and every throwaway resource, restart
`agent-coding` and run the boundary proof; the proof requires that running
service. Record the cleanup, restart and passing proof in the cell's evidence.

Run the validator that reads this table. Measurement is task 2's check; strict
mode runs after the human decision and also requires the eight accepted decision
nodes and a clean report at `origin/main`:

```sh
python3 infra/scripts/check-agent-sandbox-spike.py --measurement
python3 infra/scripts/check-agent-sandbox-spike.py
```

### Decision rows

The decision task adds these rows and commits them through the second PR; this
scaffold records none of them:

```
decision<TAB>overall<TAB>ACCEPTED<TAB>human/date
follow-up<TAB>overall<TAB>RECORDED<TAB>nonempty runtime inputs
no-mac-acceptance<TAB>overall<TAB>ACCEPTED<TAB>human/date
```

`no-mac-acceptance` is required only when `selinux` is `ACCEPTED_NO_MAC`. A
rejected decision cancels the feature and does not satisfy the validator. After
the spike PR merges, record it under a `## PRs` heading as `spike-pr-merge:
<sha>`; a hand-written aggregate or an invented PR is a validator failure, not
evidence.
