# sysext-support: the shared trust anchor, signed boot policy, updater program
# and image-owned layer configuration. Every host selects this module from day
# one; a host with no layers renders zero [[layers]] and the updater is a
# harmless no-op.
COPY units/platform/state/containers/sysext-verity.pem /usr/lib/verity.d/homelab-sysext.crt
COPY units/platform/state/sysext/10-signed.conf /usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf
COPY units/platform/state/sysext/sysext-update.sh /usr/libexec/sysext-update
COPY .rendered/sysext/layers.toml /usr/share/homelab/sysext/layers.toml
RUN chmod 0755 /usr/libexec/sysext-update
