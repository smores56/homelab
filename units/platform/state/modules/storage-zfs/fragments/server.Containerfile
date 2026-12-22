RUN set -eux; \
    for command in storage-layout init-zpool zfs-ready apply-cache-quota init-data-luks open-hdd fix-crypttab; do \
      printf '#!/bin/sh\nexec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli %s "$@"\n' "$command" > "/usr/libexec/$command"; \
      chmod 0755 "/usr/libexec/$command"; \
    done; \
    test -x /usr/libexec/storage-layout; \
    test -x /usr/libexec/init-zpool; \
    test -x /usr/libexec/zfs-ready; \
    test -x /usr/libexec/apply-cache-quota; \
    test -x /usr/libexec/init-data-luks; \
    test -x /usr/libexec/open-hdd; \
    test -x /usr/libexec/fix-crypttab
