RUN set -eux; \
    test "$(uname -m)" = aarch64; \
    curl -fsSLo /tmp/tailscale.tgz \
      "https://pkgs.tailscale.com/stable/tailscale_${TAILSCALE_VERSION}_arm64.tgz"; \
    echo "${TAILSCALE_SHA256_ARM64}  /tmp/tailscale.tgz" | sha256sum -c -; \
    tar -xzf /tmp/tailscale.tgz -C /tmp; \
    install -m 0755 "/tmp/tailscale_${TAILSCALE_VERSION}_arm64/tailscale" /usr/bin/tailscale; \
    install -m 0755 "/tmp/tailscale_${TAILSCALE_VERSION}_arm64/tailscaled" /usr/bin/tailscaled; \
    rm -rf /tmp/tailscale.tgz "/tmp/tailscale_${TAILSCALE_VERSION}_arm64"
