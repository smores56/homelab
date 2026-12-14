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
