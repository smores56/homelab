COPY units/platform/state/containers/cosign.pub /etc/pki/containers/homelab.pub
COPY units/platform/state/containers/registries.d/ghcr.io-homelab.yaml /etc/containers/registries.d/
# The policy merge is rendered in the build context using the shared renderer;
# the Pi receives only the rendered policy and no Python or jq.
COPY .rendered/containers/policy.json /etc/containers/policy.json
