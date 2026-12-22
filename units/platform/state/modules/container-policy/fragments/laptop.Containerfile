COPY units/platform/state/containers/registries.d/ghcr.io-homelab.yaml \
     /etc/containers/registries.d/ghcr.io-homelab.yaml
COPY units/platform/state/containers/cosign.pub /etc/pki/containers/homelab.pub

# The laptop's registry table is merged into the shared policy in the build
# context; the final image ships the rendered document and no merge tool.
COPY .rendered/containers/policy.json /etc/containers/policy.json
