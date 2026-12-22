COPY units/platform/state/containers/cosign.pub /etc/pki/containers/homelab.pub
COPY units/platform/state/containers/registries.d/ghcr.io-homelab.yaml \
     /etc/containers/registries.d/ghcr.io-homelab.yaml

# The edge uses the server's registry table; the merge is rendered in the
# build context and the final image receives the finished document.
COPY .rendered/containers/policy.json /etc/containers/policy.json
