#!/usr/bin/env bats
# bats file_tags=deploy
# greenboot's GRUB snippet ships with the image (§10).
#
# The snippet's content is greenboot's, so the tree keeps no copy of it to
# assert against: the image copies the package's 08_greenboot.cfg to its own path
# and removes it from bootupd's directory, because a regeneration that injected
# it would run the counter twice in one boot.
#
#   bats hosts/server/tests/boot-grub-snippet.bats
load ../../../tests/helpers

containerfile=hosts/server/Containerfile

@test "the image ships greenboot's snippet at the path its installer reads" {
    assert grep -qF -- \
        'install -m 0644 /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg /usr/share/homelab/boot-counter.cfg' \
        "$containerfile"
}

@test "the image removes the snippet from bootupd's directory" {
    assert grep -qF -- 'rm -f /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg' "$containerfile"
}

@test "no hand-rolled copy of the counter ships in the tree" {
    assert [ ! -e hosts/server/rootfs/usr/lib/bootupd/grub2-static/configs.d ]
}

@test "a hung PID 1 becomes a reboot the counter can act on" {
    assert grep -qF -- 'RuntimeWatchdogSec=1min' hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
}

# A panic reboot without a bootloader counter loops the same image forever, so
# the image must not ship one until counting is installed on the host.
@test "no panic reboot ships without a counter" {
    assert [ ! -e hosts/server/rootfs/etc/sysctl.d/10-panic.conf ]
}
