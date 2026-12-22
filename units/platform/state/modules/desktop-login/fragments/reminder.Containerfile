RUN set -eux; \
    systemctl --global enable bootc-update-reminder.service; \
    test -x /usr/bin/notify-send; \
    test -x /usr/libexec/bootc-update-reminder; \
    test -e /etc/systemd/user/default.target.wants/bootc-update-reminder.service; \
    grep -qxF 'ExecStart=/usr/libexec/bootc-update-reminder' \
      /usr/lib/systemd/user/bootc-update-reminder.service
