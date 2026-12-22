COPY units/platform/state/containers/cosign.pub /etc/pki/containers/homelab.pub
COPY units/platform/state/containers/registries.d/ghcr.io-homelab.yaml \
     /etc/containers/registries.d/ghcr.io-homelab.yaml

# The containers signature policy is one contract with one per-host table. The
# merge is rendered in the build context by the repository's renderer, so the
# final image receives the finished document and no Python/merge tool.
COPY .rendered/containers/policy.json /etc/containers/policy.json
