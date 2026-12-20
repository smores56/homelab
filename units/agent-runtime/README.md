# agent-runtime

The generic Python 3.14 runtime image for the agent workloads, coding server
and personal assistant. The unit is `kind = "image"`, `scope = "machine"` and
owns no application source; the data-plane and tooling trees it copies stay in
their own units under `units/`.

`image/Containerfile` deliberately builds from the digest-pinned upstream
`docker.io/library/python:3.14-slim` base rather than the shared `python-base`
image: this is the standalone toolchain image that installs its own apt
packages, checksum-pinned uv release, runtime principal, todo.txt-cli and
GitHub capture helpers, and invokes the distribution `python3` those consumers
expect. `image/todo` and `image/todo.cfg` are shell/image glue copied into the
image and documented in the Containerfile.

`.github/workflows/publish-images.yml` plans this row from its Containerfile and
COPY sources and builds, signs and publishes
`ghcr.io/smores56/homelab/agent-runtime:latest` through `publish-image.yml`.
Its catalog row and derived-image relationship live in
`units/tooling/src/homelab/tooling/_catalog.py`.
