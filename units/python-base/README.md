# python-base

Shared runtime base image for Python-bearing homelab units. The unit is
declared `kind = "base-image"`, `scope = "machine"`. `image/Containerfile`
derives from a digest-pinned Debian trixie slim base, copies the pinned uv
`0.13.8` release, and installs a uv-managed standalone CPython 3.14
(`--managed-python`) under `/usr/libexec/homelab/python` with a stable
`/usr/libexec/homelab/python/current` symlink. It is under `/usr`, not `/opt`:
uCore's `/opt` is a symlink into `/var`, and bootc does not project an image's
`/var` into the deployment, so a runtime copied to `/opt` lands in `var/opt` and
disappears at boot. `PATH` and the `UV_PYTHON_*` variables point at that managed
interpreter so consumers never fall back to a distribution Python. The workspace `.python-version` pins the 3.14 line and
member projects require `>=3.14`.

`.github/workflows/publish.yml` plans this unit as a base image row and
`publish-image.yml` builds, signs, and publishes it as a
`linux/amd64` + `linux/arm64` manifest list to
`ghcr.io/smores56/homelab/python-base:latest` on a main push touching
`units/python-base/**` (or its shared publish contract), and builds without
publishing on a dispatch from another ref. Host images publish after the base
image job and wait for that tag before building, and a change under
`units/python-base/` is in every host image's publish scope so the derived
images rebuild with it.

## How consumers use it

- App and service images derive `FROM` the published python-base image. They
  build or install their unit wheels from the root uv workspace into a venv or
  target that uses `/usr/libexec/homelab/python/current/bin/python3.14` (for
  example `/usr/libexec/homelab/venv`), rather than installing their own Python.
  `agent-runtime` is not an exception: its Containerfile also derives from
  `python-base`, and `assistant` derives from `agent-runtime`, so `assistant`
  consumes `python-base` transitively.
- bootc host images use python-base in a multi-stage build: a stage derives
  `FROM` the published python-base image, and the final host image copies its
  `/usr/libexec/homelab/python` runtime layer (together with the built workspace
  wheels layer) with `COPY --from=`. Rootfs carries only thin shell shims and
  systemd unit references, invoking Python after `/usr` is mounted.
