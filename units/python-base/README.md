# python-base

Shared runtime base image for Python-bearing homelab units. The unit is
declared `kind = "base-image"`, `scope = "machine"`. `image/Containerfile`
derives from a digest-pinned Debian trixie slim base, copies the pinned uv
`0.13.8` release, and installs a uv-managed standalone CPython `3.14.10`
(`--managed-python`) under `/opt/homelab-python` with a stable
`/opt/homelab-python/current` symlink. `PATH` and the `UV_PYTHON_*` variables
point at that managed interpreter so consumers never fall back to a
distribution Python. The workspace `.python-version` pins the 3.14 line and
member projects require `>=3.14`.

The image is a skeleton: it is not built or published yet; the host and app
image migration consumes it.

## How consumers use it

- App and service images derive `FROM` the published python-base image. They
  build or install their unit wheels from the root uv workspace into a venv or
  target that uses `/opt/homelab-python/current/bin/python3.14` (for example
  `/usr/libexec/homelab/venv`), rather than installing their own Python.
- bootc host images use python-base in a multi-stage build: a stage derives
  `FROM` the published python-base image, and the final host image copies its
  `/opt/homelab-python` runtime layer (together with the built workspace wheels
  layer) with `COPY --from=`. Rootfs carries only thin shell shims and systemd
  unit references, invoking Python after `/usr` is mounted.
