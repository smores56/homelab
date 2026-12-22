RUN set -eux; \
    test -x /usr/libexec/firewall-zones; \
    test -e /etc/systemd/system/firewalld.service.wants/firewall-zones.service; \
    test -s /usr/share/homelab/firewalld/zones/tailnet.xml; \
    test ! -e /usr/share/homelab/firewalld/zones/tailscale.xml; \
    grep -qx '  <source address="100.64.0.0/10"/>' /usr/share/homelab/firewalld/zones/tailnet.xml; \
    grep -qx '  <service name="ssh"/>' /usr/share/homelab/firewalld/zones/tailnet.xml; \
    test "$(grep -c '<service ' /usr/share/homelab/firewalld/zones/tailnet.xml)" -eq 1; \
    test "$(grep -c '<port ' /usr/share/homelab/firewalld/zones/public.xml)" -eq 2; \
    ! grep -q '<interface ' /usr/share/homelab/firewalld/zones/tailnet.xml; \
    ! grep -q '<service name="ssh"/>' /usr/share/homelab/firewalld/zones/public.xml
