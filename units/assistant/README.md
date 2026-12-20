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
