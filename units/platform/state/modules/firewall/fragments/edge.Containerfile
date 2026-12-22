RUN set -eux; \
    install -d -m 0755 /etc/firewalld/zones; \
    install -m 0644 /usr/share/homelab/firewalld/zones/public.xml /etc/firewalld/zones/public.xml; \
    install -m 0644 /usr/share/homelab/firewalld/zones/tailscale.xml /etc/firewalld/zones/tailscale.xml; \
    firewall-offline-cmd --set-default-zone=drop; \
    firewall-offline-cmd --check-config; \
    rm -f /etc/firewalld/zones/public.xml /etc/firewalld/zones/tailscale.xml
