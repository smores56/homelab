# agent-runtime

The generic Python 3.14 runtime image for the agent workloads, coding server
and personal assistant. The unit is `kind = "image"`, `scope = "machine"` and
owns no application source; the data-plane and tooling trees it copies stay in
their own units under `units/`.

`image/Containerfile` derives from the shared `python-base` image through
`ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest`, so it
consumes the pinned uv release and managed CPython 3.14 from that runtime. It
adds the toolchain image's apt packages, runtime principal, todo.txt-cli and
GitHub capture helpers, and its shims and commands resolve `python3` through
that managed interpreter. `image/todo` and `image/todo.cfg` are shell/image
glue copied into the image and documented in the Containerfile. The personal
assistant image derives from `agent-runtime`, so `assistant` consumes
`python-base` transitively. The coding agent image intentionally carries no
`gh` CLI or GitHub/TinyFish credentials; GitHub and search actions use the
brokered `agent-tools` MCP server instead.

`.github/workflows/publish-images.yml` plans this row from its Containerfile and
COPY sources and builds, signs and publishes
`ghcr.io/smores56/homelab/agent-runtime:latest` through `publish-image.yml`.
Its catalog row and derived-image relationship live in
`units/tooling/src/homelab/tooling/_catalog.py`.
