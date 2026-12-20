# assistant

The personal assistant's OpenCode runtime image. The unit is `kind = "image"`,
`scope = "machine"` and owns no application source.

`image/Containerfile` explicitly derives from
`ghcr.io/smores56/homelab/agent-runtime:latest` because it layers the
checksum-pinned OpenCode bootstrap onto that toolchain; it installs no Python
of its own. `image/entrypoint.sh` is image glue that prefers the volume-resident
current or last-good OpenCode tree and falls back to the image bootstrap.

`.github/workflows/publish-images.yml` plans this derived row after
`agent-runtime` from its Containerfile, entrypoint and base inputs, then
`publish-image.yml` builds, signs and publishes
`ghcr.io/smores56/homelab/assistant:latest`. Its catalog row and base
relationship live in `units/tooling/src/homelab/tooling/_catalog.py`.

The personal assistant container (`units/materia/state/components/agent/agent-local.container`)
runs this image with the direct `TINYFISH_API_KEY` Podman environment secret,
`HTTPS_PROXY=http://10.89.78.2:18012` and the `NO_PROXY` list for the local
model and gateway containers. Its config names the single `gateway` remote MCP
server, enables built-in TinyFish `websearch`, and denies `webfetch`; the live
proofs and rotation steps are in `units/hosts/server/runbook.md` §3.5, §5.5–§5.6.
