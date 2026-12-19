# Checked-in Pants target graph; edit alongside the files it owns.
# Checked-in host file targets.

# Host bats targets

files(
    name="f_cada0aec947a",
    sources=["BUILD"],
)

files(
    name="f_8d9a3e5111f4",
    sources=["edge/Containerfile"],
)

shell_source(
    name="f_3d4a83735d4d",
    source="edge/check.sh",
    dependencies=[
        "//hosts:f_f8c8febb7f38",  # hosts/edge/check/unit-paths.sh
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
    ],
)

shell_source(
    name="f_f8c8febb7f38",
    source="edge/check/unit-paths.sh",
)

files(
    name="f_9e9d3199fc79",
    sources=["edge/ignition/edge.bu"],
)

files(
    name="f_3e9bb8d7567e",
    sources=["edge/ignition/edge.json"],
)

files(
    name="f_0d6fb3b6cba1",
    sources=["edge/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf"],
)

files(
    name="f_a0cba390acf0",
    sources=["edge/rootfs/etc/tmpfiles.d/homelab.conf"],
)

files(
    name="f_c49e5943252e",
    sources=["edge/rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf"],
)

files(
    name="f_c7fa29bed433",
    sources=["edge/rootfs/usr/lib/systemd/system/firewall-prejoin.service"],
)

files(
    name="f_e3005edd8dbd",
    sources=["edge/rootfs/usr/lib/systemd/system/firewall-public.service"],
)

files(
    name="f_f590a068d9de",
    sources=["edge/rootfs/usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf"],
)

shell_source(
    name="f_b21b153124f8",
    source="edge/rootfs/usr/libexec/firewall-bind",
)

shell_source(
    name="f_124a98e094cb",
    source="edge/rootfs/usr/libexec/firewall-prejoin",
)

shell_source(
    name="f_c01f7f1f1c02",
    source="edge/rootfs/usr/libexec/firewall-zones",
)

files(
    name="f_98ee9fefdbc6",
    sources=["edge/rootfs/usr/libexec/recovery"],
)

files(
    name="f_a568cfe6dacf",
    sources=["edge/rootfs/usr/share/homelab/firewalld/zones/public.xml"],
)

files(
    name="f_2a4a0f47d331",
    sources=["edge/rootfs/usr/share/homelab/firewalld/zones/tailscale.xml"],
)

files(
    name="f_eaead61b10d5",
    sources=["edge/rootfs/usr/share/homelab/recovery.secret"],
)

files(
    name="f_d94c07b25e99",
    sources=["edge/runbook.md"],
)

files(
    name="f_7de4cbd25f49",
    sources=["edge/unit-paths.tsv"],
)

files(
    name="f_011f87695cf8",
    sources=["edge/units/systemd/gateway-update.service"],
)

files(
    name="f_aa9339b00614",
    sources=["edge/units/systemd/gateway-update.timer"],
)

files(
    name="f_0679a1c00d2c",
    sources=["laptop/Containerfile"],
)

files(
    name="f_f8df070fe8c2",
    sources=["laptop/README.md"],
)

shell_source(
    name="f_6c51346f5d7f",
    source="laptop/check.sh",
    dependencies=[
        "//hosts:f_81bb6258d577",  # hosts/laptop/check/boot.sh
        "//hosts:f_2d33626678ea",  # hosts/laptop/check/containerfile.sh
        "//hosts:f_bd744a1c9b0a",  # hosts/laptop/check/display.sh
        "//hosts:f_ec37daa8d6af",  # hosts/laptop/check/escalation.sh
        "//hosts:f_4f4aa42e2551",  # hosts/laptop/check/nymvpn.sh
        "//hosts:f_1adc47a1d013",  # hosts/laptop/check/onepassword.sh
        "//hosts:f_bb9ad4152e8e",  # hosts/laptop/check/pins.sh
        "//hosts:f_9a6a35d0d243",  # hosts/laptop/check/services.sh
        "//hosts:f_df8f3f421098",  # hosts/laptop/check/session.sh
        "//hosts:f_12995ac53aeb",  # hosts/laptop/check/shell.sh
        "//hosts:f_29c52c74478e",  # hosts/laptop/check/signing.sh
        "//hosts:f_1bef6753c1a2",  # hosts/laptop/check/sysext.sh
        "//hosts:f_06ebef7482b1",  # hosts/laptop/check/tailscale.sh
        "//hosts:f_f63850db7423",  # hosts/laptop/check/unlock.sh
        "//hosts:f_1f4ee8a9a19d",  # hosts/laptop/check/updates.sh
    ],
)

shell_source(
    name="f_81bb6258d577",
    source="laptop/check/boot.sh",
)

shell_source(
    name="f_2d33626678ea",
    source="laptop/check/containerfile.sh",
)

shell_source(
    name="f_bd744a1c9b0a",
    source="laptop/check/display.sh",
)

shell_source(
    name="f_ec37daa8d6af",
    source="laptop/check/escalation.sh",
)

shell_source(
    name="f_4f4aa42e2551",
    source="laptop/check/nymvpn.sh",
    dependencies=[
        "//hosts:f_f7f9c4ff5ec3",  # hosts/laptop/pins.env
    ],
)

shell_source(
    name="f_1adc47a1d013",
    source="laptop/check/onepassword.sh",
    dependencies=[
        "//hosts:f_f7f9c4ff5ec3",  # hosts/laptop/pins.env
    ],
)

shell_source(
    name="f_bb9ad4152e8e",
    source="laptop/check/pins.sh",
    dependencies=[
        "//hosts:f_f7f9c4ff5ec3",  # hosts/laptop/pins.env
    ],
)

shell_source(
    name="f_9a6a35d0d243",
    source="laptop/check/services.sh",
)

shell_source(
    name="f_df8f3f421098",
    source="laptop/check/session.sh",
)

shell_source(
    name="f_12995ac53aeb",
    source="laptop/check/shell.sh",
)

shell_source(
    name="f_29c52c74478e",
    source="laptop/check/signing.sh",
)

shell_source(
    name="f_1bef6753c1a2",
    source="laptop/check/sysext.sh",
)

shell_source(
    name="f_06ebef7482b1",
    source="laptop/check/tailscale.sh",
    dependencies=[
        "//hosts:f_f7f9c4ff5ec3",  # hosts/laptop/pins.env
    ],
)

shell_source(
    name="f_f63850db7423",
    source="laptop/check/unlock.sh",
)

shell_source(
    name="f_1f4ee8a9a19d",
    source="laptop/check/updates.sh",
)

files(
    name="f_f7f9c4ff5ec3",
    sources=["laptop/pins.env"],
)

files(
    name="f_2123ca9b42a2",
    sources=["laptop/rootfs/etc/1password/custom_allowed_browsers"],
)

files(
    name="f_a43a52cbf0cb",
    sources=["laptop/rootfs/etc/greetd/config.toml"],
)

files(
    name="f_3da780df1931",
    sources=["laptop/rootfs/etc/pam.d/login"],
)

files(
    name="f_14f41cb7019d",
    sources=["laptop/rootfs/etc/pam.d/polkit-1"],
)

files(
    name="f_be9e85c929dd",
    sources=["laptop/rootfs/etc/pam.d/sudo"],
)

files(
    name="f_593febd4c165",
    sources=["laptop/rootfs/etc/u2f_mappings"],
)

shell_source(
    name="f_b8066908ff80",
    source="laptop/rootfs/usr/bin/start-session",
)

files(
    name="f_48087bdf6a2c",
    sources=["laptop/rootfs/usr/lib/bootc/kargs.d/10-plymouth.toml"],
)

files(
    name="f_5b262fc14940",
    sources=["laptop/rootfs/usr/lib/systemd/system/dp-edid-reprobe.service"],
)

files(
    name="f_6d586530969d",
    sources=["laptop/rootfs/usr/lib/systemd/system/greetd.service.d/10-dp-edid-reprobe.conf"],
)

files(
    name="f_0e50436d651b",
    sources=["laptop/rootfs/usr/lib/systemd/system/nym-vpnd.service"],
)

files(
    name="f_d65841db6cc9",
    sources=["laptop/rootfs/usr/lib/systemd/system/plymouth-quit.service.d/10-retain-splash.conf"],
)

files(
    name="f_7f6804516300",
    sources=["laptop/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf"],
)

files(
    name="f_39ece3ec09dc",
    sources=["laptop/rootfs/usr/lib/systemd/system/tailscale-operator.service"],
)

files(
    name="f_1a00051cf128",
    sources=["laptop/rootfs/usr/lib/systemd/user/bootc-update-reminder.service"],
)

files(
    name="f_02b9555d61da",
    sources=["laptop/rootfs/usr/lib/sysusers.d/onepassword.conf"],
)

files(
    name="f_26c6ad3630c1",
    sources=["laptop/rootfs/usr/lib/tmpfiles.d/homelab.conf"],
)

shell_source(
    name="f_bba06686c63a",
    source="laptop/rootfs/usr/libexec/bootc-update-reminder",
)

shell_source(
    name="f_4b27f72f3627",
    source="laptop/rootfs/usr/libexec/dp-edid-reprobe",
)

shell_source(
    name="f_fc02115c3e22",
    source="laptop/rootfs/usr/libexec/firewall-zones",
)

files(
    name="f_dcb690bcee28",
    sources=["laptop/rootfs/usr/share/homelab/firewalld/zones/public.xml"],
)

files(
    name="f_5e2d36b70875",
    sources=["laptop/rootfs/usr/share/homelab/grub/custom.cfg"],
)

files(
    name="f_eb2c1dad3e6c",
    sources=["laptop/rootfs/usr/share/polkit-1/actions/com.1password.1Password.policy"],
)

files(
    name="f_ef2354f87486",
    sources=["laptop/rootfs/usr/share/polkit-1/actions/com.nymvpn.vpnd.unix-access.policy"],
)

files(
    name="f_ab370ddfebee",
    sources=["laptop/runbook.md"],
)

files(
    name="f_0811ed0ab171",
    sources=["laptop/sysext/1password.env"],
)

files(
    name="f_8f86bf7e6c78",
    sources=["laptop/sysext/packages.txt"],
)

files(
    name="f_2e908dff7cde",
    sources=["laptop/sysext/payload.tsv"],
)

files(
    name="f_46cdb54d2281",
    sources=["laptop/sysext/usr/lib/mozilla/native-messaging-hosts/com.1password.1password.json"],
)

files(
    name="f_ebe7b90435fa",
    sources=["laptop/sysext/usr/lib/udev/rules.d/90-hide-loop-volumes.rules"],
)

files(
    name="f_8f915fbab43e",
    sources=["laptop/sysext/usr/lib64/mozilla/native-messaging-hosts/com.1password.1password.json"],
)

files(
    name="f_47c03a5bb9d0",
    sources=["laptop/sysext/usr/lib64/waterfox/native-messaging-hosts/com.1password.1password.json"],
)

files(
    name="f_25e3ea76a380",
    sources=["laptop/sysext/usr/share/applications/waterfox.desktop"],
)

files(
    name="f_1a4e215b15ad",
    sources=["laptop/sysext/usr/share/umbriel/config.toml"],
)

files(
    name="f_707f93e97ef4",
    sources=["laptop/sysext/waterfox.env"],
)

files(
    name="f_4bb878893ad7",
    sources=["laptop/sysext/waterfox/distribution/policies.json"],
)

files(
    name="f_81cb0e4b9c54",
    sources=["laptop/sysext/zellij.env"],
)

files(
    name="f_53fc4e62410e",
    sources=["server/Containerfile"],
)

shell_source(
    name="f_383a7ef6761f",
    source="server/check.sh",
    dependencies=[
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_3ad0febb1e7b",  # hosts/server/check/home-state.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
    ],
)

shell_source(
    name="f_4f397a1253ed",
    source="server/check/access.sh",
    dependencies=[
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
    ],
)

shell_source(
    name="f_3ad0febb1e7b",
    source="server/check/home-state.sh",
    dependencies=[
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
    ],
)

shell_source(
    name="f_6ca1fc508510",
    source="server/check/agent-egress.sh",
)

shell_source(
    name="f_4779a2d607b9",
    source="server/check/agent-opencode.sh",
)

shell_source(
    name="f_310298de0c0d",
    source="server/check/assistant-image.sh",
)

shell_source(
    name="f_96938ef4996b",
    source="server/check/assistant-server.sh",
)

shell_source(
    name="f_b2e35a56d021",
    source="server/check/deploy.sh",
    dependencies=[
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
    ],
)

shell_source(
    name="f_e37426993ec4",
    source="server/check/image.sh",
    dependencies=[
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
    ],
)

shell_source(
    name="f_5d5cfe6cb86a",
    source="server/check/registry.sh",
    dependencies=[
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
    ],
)

shell_source(
    name="f_d24fd0adcb58",
    source="server/check/secrets.sh",
)

files(
    name="f_3f7905da0145",
    sources=["server/ignition/smortress.bu"],
)

files(
    name="f_e2a0ce2031ea",
    sources=["server/rootfs/etc/containers/registries.conf.d/50-zot.conf"],
)

files(
    name="f_1ea85ad0eda0",
    sources=["server/rootfs/etc/firewalld/zones/bootstrap.xml"],
)

files(
    name="f_a0965ea22862",
    sources=["server/rootfs/etc/firewalld/zones/tailscale.xml"],
)

files(
    name="f_8c5b1ff496db",
    sources=["server/rootfs/etc/modules-load.d/zfs.conf"],
)

files(
    name="f_2f0a0ad912b6",
    sources=["server/rootfs/etc/pam.d/sudo"],
)

files(
    name="f_98a4582a4c00",
    sources=["server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf"],
)

files(
    name="f_1f6ba109630e",
    sources=["server/rootfs/etc/ssh/sudo_authorized_keys"],
)

files(
    name="f_a46ae078e690",
    sources=["server/rootfs/etc/sysctl.d/90-smortress.conf"],
)

files(
    name="f_2126521a0697",
    sources=["server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf"],
)

files(
    name="f_d97e948144e1",
    sources=["server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf"],
)

files(
    name="f_41301cd961ad",
    sources=["server/rootfs/etc/sysusers.d/agent.conf"],
)

files(
    name="f_55373d3138a3",
    sources=["server/rootfs/etc/sysusers.d/assistant.conf"],
)

files(
    name="f_ecbb9c72c417",
    sources=["server/rootfs/etc/tmpfiles.d/homelab.conf"],
)

files(
    name="f_0c7b21b53caf",
    sources=["server/rootfs/usr/lib/systemd/user/agent-image-update.service"],
)

files(
    name="f_edceb3bce178",
    sources=["server/rootfs/usr/lib/systemd/user/agent-image-update.timer"],
)

files(
    name="f_fe9caa7ba0e4",
    sources=["server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path"],
)

files(
    name="f_6302402bd7d4",
    sources=["server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service"],
)

shell_source(
    name="f_e78bc149c624",
    source="server/rootfs/usr/libexec/ssh-agent-sock",
)

files(
    name="f_320c9e434dca",
    sources=["server/rootfs/usr/share/homelab/agent/AGENTS.md"],
)

files(
    name="f_1374eb6ffc83",
    sources=["server/rootfs/usr/share/homelab/agent/egress-policy.json"],
)

files(
    name="f_559d43c5ac51",
    sources=["server/rootfs/usr/share/homelab/agent/hledger-accounts.json"],
)

files(
    name="f_0dc9d11e7237",
    sources=["server/rootfs/usr/share/homelab/agent/opencode.json"],
)

files(
    name="f_d56ce32618c8",
    sources=["server/rootfs/usr/share/homelab/agent/watch-roots.json"],
)

files(
    name="f_c6abd4e9bbe0",
    sources=["server/rootfs/usr/share/homelab/deploy-units.txt"],
)

files(
    name="f_c6b83e0f79d1",
    sources=["server/rootfs/usr/share/homelab/greenboot-units.txt"],
)

files(
    name="f_8f60b4e4727c",
    sources=["server/rootfs/usr/share/homelab/secrets.manifest"],
)

files(
    name="f_8fef6a23a5f4",
    sources=["server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile"],
)

files(
    name="f_a199cdb5eddf",
    sources=["server/rootfs/usr/share/selinux/homelab/homelab.cil"],
)

files(
    name="f_70b06a0234ae",
    sources=["server/runbook.md"],
)

shell_source(
    name="f_1f3a5dcf59b1",
    source="server/scripts/access-lockdown.sh",
)

shell_source(
    name="f_27bc525940df",
    source="server/scripts/agent-config-seed.sh",
)

shell_source(
    name="f_dec54ad469ec",
    source="server/scripts/apply-cache-quota.sh",
    dependencies=[
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
    ],
)

shell_source(
    name="f_3eb2c10f7f49",
    source="server/scripts/data-health.sh",
    dependencies=[
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
    ],
)

shell_source(
    name="f_7ea124a7dad1",
    source="server/scripts/fix-crypttab.sh",
)

shell_source(
    name="f_d340f7cd173d",
    source="server/scripts/github-backup/askpass.sh",
)

shell_source(
    name="f_05f1cbdc4a22",
    source="server/scripts/github-backup/git.sh",
)

shell_source(
    name="f_bea9a595a359",
    source="server/scripts/immich-media-split.sh",
)

shell_source(
    name="f_01a7cd9e5cdb",
    source="server/scripts/init-data-luks.sh",
)

shell_source(
    name="f_5962a91ef86a",
    source="server/scripts/init-zpool.sh",
    dependencies=[
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
    ],
)

shell_source(
    name="f_33afa5e84448",
    source="server/scripts/migrate-agent-home-isolation.sh",
)

shell_source(
    name="f_400905b784e2",
    source="server/scripts/migrate-agent-pages.sh",
)

shell_source(
    name="f_73430602593a",
    source="server/scripts/migrate-apps-removal.sh",
)

shell_source(
    name="f_d09a524bb0ab",
    source="server/scripts/migrate-cache.sh",
    dependencies=[
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
    ],
)

shell_source(
    name="f_a4c643d7331c",
    source="server/scripts/migrate-raw-root.sh",
    dependencies=[
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
    ],
)

shell_source(
    name="f_90710605f624",
    source="server/scripts/open-hdd.sh",
)

shell_source(
    name="f_0061479f62ce",
    source="server/scripts/secrets-seed.sh",
)

shell_source(
    name="f_6c40d96e80a7",
    source="server/scripts/selinux-policy-converge.sh",
)

shell_source(
    name="f_86c24e5b2f79",
    source="server/scripts/sops-decrypt.sh",
)

files(
    name="f_19dbc471d6b3",
    sources=["server/scripts/source-watch.py"],
)

shell_source(
    name="f_df1a42401810",
    source="server/scripts/storage-layout.sh",
)

shell_source(
    name="f_32932d26fe93",
    source="server/scripts/syncthing-hostcheck.sh",
)

shell_source(
    name="f_caf98a8c6e25",
    source="server/scripts/user-password.sh",
)

shell_source(
    name="f_43d54cce47c7",
    source="server/scripts/zfs-ready.sh",
    dependencies=[
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
    ],
)

files(
    name="f_c4c51ec0118f",
    sources=["server/units/quadlet/pattern.container"],
)

files(
    name="f_98b7e4780288",
    sources=["server/units/systemd/access-bootstrap.service"],
)

files(
    name="f_3b44563f41e2",
    sources=["server/units/systemd/cache-quota.service"],
)

files(
    name="f_b51d11fef042",
    sources=["server/units/systemd/cryptsetup-hdd.service"],
)

files(
    name="f_b359d1c17545",
    sources=["server/units/systemd/crypttab-fix.service"],
)

files(
    name="f_a8ea61721415",
    sources=["server/units/systemd/data-health.service"],
)

files(
    name="f_a257ae4d32c1",
    sources=["server/units/systemd/data-health.timer"],
)

files(
    name="f_1054d2c0b2e1",
    sources=["server/units/systemd/data-init.service"],
)

files(
    name="f_6f2bed2e1c6e",
    sources=["server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf"],
)

files(
    name="f_a6f1061e2bc0",
    sources=["server/units/systemd/materia-update.service"],
)

files(
    name="f_fb7885661c53",
    sources=["server/units/systemd/materia-update.timer"],
)

files(
    name="f_57cbcd6be7f0",
    sources=["server/units/systemd/nvidia-cdi.service"],
)

files(
    name="f_4d325d4b427c",
    sources=["server/units/systemd/selinux-caddy-proxy.service"],
)

files(
    name="f_31788af3a446",
    sources=["server/units/systemd/selinux-nvidia-map.service"],
)

files(
    name="f_ba14839a8dc6",
    sources=["server/units/systemd/sops-decrypt.service"],
)

files(
    name="f_ea4ccbb36db8",
    sources=["server/units/systemd/tailscale-ssh-off.service"],
)

files(
    name="f_40e844486ce4",
    sources=["server/units/systemd/user-password.service"],
)

files(
    name="f_3cd3d5695371",
    sources=["server/units/systemd/var-lib-restic-hdd.mount"],
)

files(
    name="f_0d18f455ecc6",
    sources=["server/units/systemd/var-lib-restic-ssd.mount"],
)

files(
    name="f_797809cc89d3",
    sources=["server/units/systemd/zfs-ready@.service"],
)

files(
    name="f_6cb5a8cef7ad",
    sources=["server/units/systemd/zpool.service"],
)

files(
    name="f_561484240150",
    sources=["tang/Containerfile"],
)

shell_source(
    name="f_4afcb7bd8a85",
    source="tang/check.sh",
    dependencies=[
        "//hosts:f_3bffad43d0c4",  # hosts/tang/check/image.sh
    ],
)

shell_source(
    name="f_3bffad43d0c4",
    source="tang/check/image.sh",
    dependencies=[
        "//hosts:f_64bbdab2647f",  # hosts/tang/pins.env
    ],
)

files(
    name="f_7bd38a11abab",
    sources=["tang/ignition/tang.bu"],
)

files(
    name="f_64bbdab2647f",
    sources=["tang/pins.env"],
)

files(
    name="f_d01a061588d7",
    sources=["tang/rootfs/etc/firewalld/zones/lan.xml"],
)

files(
    name="f_134f732dd35e",
    sources=["tang/rootfs/etc/firewalld/zones/tailscale.xml"],
)

files(
    name="f_9b35aa30d40c",
    sources=["tang/rootfs/etc/hostname"],
)

files(
    name="f_2681fea33b6a",
    sources=["tang/rootfs/etc/ssh/sshd_config.d/10-hardening.conf"],
)

files(
    name="f_f8b98e3a603a",
    sources=["tang/rootfs/etc/systemd/system/tangd.socket.d/10-port.conf"],
)

files(
    name="f_db58de31a6ec",
    sources=["tang/rootfs/etc/systemd/system/tangd.socket.d/20-allow.conf"],
)

files(
    name="f_06225485ce56",
    sources=["tang/rootfs/etc/systemd/system/tangd@.service.d/20-allow.conf"],
)

files(
    name="f_b37a5a899c30",
    sources=["tang/rootfs/etc/tmpfiles.d/homelab.conf"],
)

files(
    name="f_9d37ca7515d1",
    sources=["tang/rootfs/usr/lib/systemd/system/tailscaled.service"],
)

shell_source(
    name="f_05608d24b9b3",
    source="tang/rootfs/usr/libexec/firewall-bind",
)

files(
    name="f_f85a7432445f",
    sources=["tang/runbook.md"],
)

files(
    name="f_0f135b71ff53",
    sources=["tang/scripts/expected-thumbprint.py"],
)

shell_source(
    name="f_d1ed1caa3a56",
    source="tang/scripts/provision-sd.sh",
    dependencies=[
        "//hosts:f_64bbdab2647f",  # hosts/tang/pins.env
    ],
)

shell_source(
    name="f_4ddf4f7e3503",
    source="tang/scripts/render-ignition.sh",
)
