# Checked-in Pants target graph; edit alongside the files it owns.
# Checked-in host suite targets and their file owners.

# Host bats targets

files(
    name="f_0039f8348184",
    sources=["BUILD"],
)

files(
    name="f_a60a565f5d91",
    sources=["laptop-image.bats"],
)

# image/laptop-image: hosts/laptop/tests/laptop-image.bats
test_shell_command(
    name="bats-image-laptop-image",
    command="tests/bats-target.sh hosts/laptop/tests/laptop-image.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//hosts/laptop/tests:f_a60a565f5d91",  # hosts/laptop/tests/laptop-image.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_d4df36a9401a",  # .containerignore
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//:f_7b571549897b",  # .github/workflows/pins-watch-laptop.yml
        "//:f_e6a916948e42",  # .github/workflows/publish-bootc.yml
        "//:f_662d69c287d6",  # .github/workflows/publish-laptop-image.yml
        "//hosts:f_0679a1c00d2c",  # hosts/laptop/Containerfile
        "//hosts:f_f8df070fe8c2",  # hosts/laptop/README.md
        "//hosts:f_6c51346f5d7f",  # hosts/laptop/check.sh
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
        "//hosts:f_f7f9c4ff5ec3",  # hosts/laptop/pins.env
        "//hosts:f_2123ca9b42a2",  # hosts/laptop/rootfs/etc/1password/custom_allowed_browsers
        "//hosts:f_a43a52cbf0cb",  # hosts/laptop/rootfs/etc/greetd/config.toml
        "//hosts:f_3da780df1931",  # hosts/laptop/rootfs/etc/pam.d/login
        "//hosts:f_14f41cb7019d",  # hosts/laptop/rootfs/etc/pam.d/polkit-1
        "//hosts:f_be9e85c929dd",  # hosts/laptop/rootfs/etc/pam.d/sudo
        "//hosts:f_593febd4c165",  # hosts/laptop/rootfs/etc/u2f_mappings
        "//hosts:f_b8066908ff80",  # hosts/laptop/rootfs/usr/bin/start-session
        "//hosts:f_48087bdf6a2c",  # hosts/laptop/rootfs/usr/lib/bootc/kargs.d/10-plymouth.toml
        "//hosts:f_5b262fc14940",  # hosts/laptop/rootfs/usr/lib/systemd/system/dp-edid-reprobe.service
        "//hosts:f_6d586530969d",  # hosts/laptop/rootfs/usr/lib/systemd/system/greetd.service.d/10-dp-edid-reprobe.conf
        "//hosts:f_0e50436d651b",  # hosts/laptop/rootfs/usr/lib/systemd/system/nym-vpnd.service
        "//hosts:f_d65841db6cc9",  # hosts/laptop/rootfs/usr/lib/systemd/system/plymouth-quit.service.d/10-retain-splash.conf
        "//hosts:f_7f6804516300",  # hosts/laptop/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf
        "//hosts:f_39ece3ec09dc",  # hosts/laptop/rootfs/usr/lib/systemd/system/tailscale-operator.service
        "//hosts:f_1a00051cf128",  # hosts/laptop/rootfs/usr/lib/systemd/user/bootc-update-reminder.service
        "//hosts:f_02b9555d61da",  # hosts/laptop/rootfs/usr/lib/sysusers.d/onepassword.conf
        "//hosts:f_26c6ad3630c1",  # hosts/laptop/rootfs/usr/lib/tmpfiles.d/homelab.conf
        "//hosts:f_bba06686c63a",  # hosts/laptop/rootfs/usr/libexec/bootc-update-reminder
        "//hosts:f_4b27f72f3627",  # hosts/laptop/rootfs/usr/libexec/dp-edid-reprobe
        "//hosts:f_fc02115c3e22",  # hosts/laptop/rootfs/usr/libexec/firewall-zones
        "//hosts:f_dcb690bcee28",  # hosts/laptop/rootfs/usr/share/homelab/firewalld/zones/public.xml
        "//hosts:f_5e2d36b70875",  # hosts/laptop/rootfs/usr/share/homelab/grub/custom.cfg
        "//hosts:f_eb2c1dad3e6c",  # hosts/laptop/rootfs/usr/share/polkit-1/actions/com.1password.1Password.policy
        "//hosts:f_ef2354f87486",  # hosts/laptop/rootfs/usr/share/polkit-1/actions/com.nymvpn.vpnd.unix-access.policy
        "//hosts:f_ab370ddfebee",  # hosts/laptop/runbook.md
        "//hosts:f_0811ed0ab171",  # hosts/laptop/sysext/1password.env
        "//hosts:f_8f86bf7e6c78",  # hosts/laptop/sysext/packages.txt
        "//hosts:f_2e908dff7cde",  # hosts/laptop/sysext/payload.tsv
        "//hosts:f_46cdb54d2281",  # hosts/laptop/sysext/usr/lib/mozilla/native-messaging-hosts/com.1password.1password.json
        "//hosts:f_ebe7b90435fa",  # hosts/laptop/sysext/usr/lib/udev/rules.d/90-hide-loop-volumes.rules
        "//hosts:f_8f915fbab43e",  # hosts/laptop/sysext/usr/lib64/mozilla/native-messaging-hosts/com.1password.1password.json
        "//hosts:f_47c03a5bb9d0",  # hosts/laptop/sysext/usr/lib64/waterfox/native-messaging-hosts/com.1password.1password.json
        "//hosts:f_25e3ea76a380",  # hosts/laptop/sysext/usr/share/applications/waterfox.desktop
        "//hosts:f_1a4e215b15ad",  # hosts/laptop/sysext/usr/share/umbriel/config.toml
        "//hosts:f_707f93e97ef4",  # hosts/laptop/sysext/waterfox.env
        "//hosts:f_4bb878893ad7",  # hosts/laptop/sysext/waterfox/distribution/policies.json
        "//hosts:f_81cb0e4b9c54",  # hosts/laptop/sysext/zellij.env
        "//hosts/laptop/tests:f_0039f8348184",  # hosts/laptop/tests/BUILD
        "//hosts:f_64bbdab2647f",  # hosts/tang/pins.env
        "//infra:f_322d09ad9e25",  # infra/lib/README.md
        "//infra:f_8284406ce94e",  # infra/lib/containers/cosign.pub
        "//infra:f_ab8742f96a7c",  # infra/lib/containers/policy.d/laptop.json
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_2b101ba9613c",  # infra/lib/containers/policy.d/tang.json
        "//infra:f_1016c0b1afa7",  # infra/lib/containers/policy.json
        "//infra:f_5719c941e9fb",  # infra/lib/containers/registries.d/ghcr.io-homelab.yaml
        "//infra:f_5af70c9d9da4",  # infra/lib/containers/render-policy.sh
        "//infra:f_3b1b37971356",  # infra/lib/containers/sysext-verity.pem
        "//infra:f_28c5be62ea0e",  # infra/lib/greenboot/assertions.d/edge/10-health.sh
        "//infra:f_18bdf1886938",  # infra/lib/greenboot/assertions.d/server/10-health.sh
        "//infra:f_ca9b24f17dd9",  # infra/lib/greenboot/assertions.d/tang/10-health.sh
        "//infra:f_b1342ca1e22f",  # infra/lib/greenboot/check/wanted.d/10-data.sh
        "//infra:f_0676854a03b7",  # infra/lib/greenboot/required.d/10-health.sh
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_b0dc6fd62ff6",  # infra/lib/notify/checks.tsv
        "//infra:f_6e39de821e52",  # infra/lib/notify/tests/notify.bats
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//:f_2478158a831c",  # infra/lib/python/BUILD
        "//infra:f_867486abd24b",  # infra/lib/python/data_plane/README.md
        "//infra/lib/python/data_plane/__init__.py:../data-plane",  # infra/lib/python/data_plane/__init__.py
        "//infra/lib/python/data_plane/collectors/__init__.py:../../data-plane",  # infra/lib/python/data_plane/collectors/__init__.py
        "//infra/lib/python/data_plane/collectors/raw/__init__.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/__init__.py
        "//infra/lib/python/data_plane/collectors/raw/__main__.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/__main__.py
        "//infra/lib/python/data_plane/collectors/raw/browsing_sync.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/browsing_sync.py
        "//infra/lib/python/data_plane/collectors/raw/caldav.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/caldav.py
        "//infra/lib/python/data_plane/collectors/raw/cli.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/cli.py
        "//infra/lib/python/data_plane/collectors/raw/feed.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/feed.py
        "//infra/lib/python/data_plane/collectors/raw/finance.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/finance.py
        "//infra/lib/python/data_plane/collectors/raw/history.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/history.py
        "//infra/lib/python/data_plane/collectors/raw/simplefin.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/simplefin.py
        "//infra/lib/python/data_plane/collectors/raw/thundermail.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/thundermail.py
        "//infra/lib/python/data_plane/collectors/state.py:../../data-plane",  # infra/lib/python/data_plane/collectors/state.py
        "//infra/lib/python/data_plane/collectors/state_io.py:../../data-plane",  # infra/lib/python/data_plane/collectors/state_io.py
        "//infra/lib/python/data_plane/collectors/state_ledger.py:../../data-plane",  # infra/lib/python/data_plane/collectors/state_ledger.py
        "//infra/lib/python/data_plane/collectors/state_read.py:../../data-plane",  # infra/lib/python/data_plane/collectors/state_read.py
        "//infra/lib/python/data_plane/collectors/stream/__init__.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/__init__.py
        "//infra/lib/python/data_plane/collectors/stream/__main__.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/__main__.py
        "//infra/lib/python/data_plane/collectors/stream/imap.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap.py
        "//infra/lib/python/data_plane/collectors/stream/imap_collect.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap_collect.py
        "//infra/lib/python/data_plane/collectors/stream/imap_daemon.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap_daemon.py
        "//infra/lib/python/data_plane/collectors/stream/imap_wire.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap_wire.py
        "//infra/lib/python/data_plane/derived/__init__.py:../../data-plane",  # infra/lib/python/data_plane/derived/__init__.py
        "//infra/lib/python/data_plane/derived/hledger.py:../../data-plane",  # infra/lib/python/data_plane/derived/hledger.py
        "//infra/lib/python/data_plane/errors.py:../data-plane",  # infra/lib/python/data_plane/errors.py
        "//infra/lib/python/data_plane/model.py:../data-plane",  # infra/lib/python/data_plane/model.py
        "//infra/lib/python/data_plane/tests/caldav_fake.py:../../data-plane-caldav-fake",  # infra/lib/python/data_plane/tests/caldav_fake.py
        "//infra/lib/python/data_plane/tests/conftest.py:../../data-plane-conftest",  # infra/lib/python/data_plane/tests/conftest.py
        "//infra:f_0da543ada27a",  # infra/lib/python/data_plane/tests/finance-publish.bats
        "//infra:f_7dd8b8546624",  # infra/lib/python/data_plane/tests/mail-publish.bats
        "//infra:f_93190c6ef281",  # infra/lib/python/data_plane/tests/python-raw-collectors.bats
        "//infra:f_ea0393e84c2a",  # infra/lib/python/data_plane/tests/stream-imap.bats
        "//infra/lib/python/data_plane/tests/test_browsing_sync.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_browsing_sync.py
        "//infra/lib/python/data_plane/tests/test_caldav.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_caldav.py
        "//infra/lib/python/data_plane/tests/test_derived_hledger.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_derived_hledger.py
        "//infra/lib/python/data_plane/tests/test_feed.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_feed.py
        "//infra/lib/python/data_plane/tests/test_feed_address.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_feed_address.py
        "//infra/lib/python/data_plane/tests/test_feed_reclaim.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_feed_reclaim.py
        "//infra/lib/python/data_plane/tests/test_feed_state.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_feed_state.py
        "//infra/lib/python/data_plane/tests/test_imap_corpus.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_imap_corpus.py
        "//infra/lib/python/data_plane/tests/test_imap_idle.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_imap_idle.py
        "//infra/lib/python/data_plane/tests/test_imap_stream.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_imap_stream.py
        "//infra/lib/python/data_plane/tests/test_imap_tls.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_imap_tls.py
        "//infra/lib/python/data_plane/tests/test_imap_wire.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_imap_wire.py
        "//infra/lib/python/data_plane/tests/test_thundermail.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_thundermail.py
        "//infra/lib/python/recovery/__init__.py:../recovery",  # infra/lib/python/recovery/__init__.py
        "//infra/lib/python/recovery/blob.py:../recovery",  # infra/lib/python/recovery/blob.py
        "//infra/lib/python/recovery/core.py:../recovery",  # infra/lib/python/recovery/core.py
        "//infra/lib/python/recovery/server.py:../recovery",  # infra/lib/python/recovery/server.py
        "//infra/lib/python/recovery/snapshots.py:../recovery",  # infra/lib/python/recovery/snapshots.py
        "//infra:f_2f428c163191",  # infra/lib/python/recovery/tests/recovery-paths.bats
        "//infra/lib/python/recovery/tests/test_blob.py:../../recovery-tests",  # infra/lib/python/recovery/tests/test_blob.py
        "//infra/lib/python/recovery/tests/test_core.py:../../recovery-tests",  # infra/lib/python/recovery/tests/test_core.py
        "//infra/lib/python/recovery/tests/test_server.py:../../recovery-tests",  # infra/lib/python/recovery/tests/test_server.py
        "//infra/lib/python/recovery/tests/test_snapshots.py:../../recovery-tests",  # infra/lib/python/recovery/tests/test_snapshots.py
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_9feaa8df3450",  # infra/lib/shell/tests/payload.bats
        "//infra:f_75536e773c25",  # infra/lib/shell/tests/tsv.bats
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_4a6a13dcf388",  # infra/lib/ssh/authorized-keys.d/smores
        "//infra:f_d4d3379a9f7b",  # infra/lib/sudoers/10-human-gate
        "//infra:f_5b1ca2b909a6",  # infra/lib/sudoers/11-agent-socket
        "//infra:f_1c5f825d155a",  # infra/lib/sudoers/20-sops-env
        "//infra:f_d4761fef32f6",  # infra/lib/sysext/README.md
        "//infra:f_eb10bc2ac220",  # infra/lib/sysext/build.sh
        "//infra:f_ec026ec8f4d2",  # infra/lib/sysext/check-boundary.sh
        "//infra:f_d091bd535eea",  # infra/lib/sysext/label.sh
        "//infra:f_737a4fd1f6c8",  # infra/lib/sysext/onepassword-payload.sh
        "//infra:f_02593c6f45ea",  # infra/lib/sysext/payload-inputs.sh
        "//infra:f_226df30c1136",  # infra/lib/sysext/rpm-payload.sh
        "//infra:f_41a2db01ae35",  # infra/lib/sysext/stage.sh
        "//infra:f_8186ef6b239b",  # infra/lib/sysext/terra-pair.sh
        "//infra:f_ed1ac3d01816",  # infra/lib/sysext/tests/publish-sysext.bats
        "//infra:f_c2e05b0bf0cd",  # infra/lib/sysext/tests/sysext-boundary.bats
        "//infra:f_31a89e9e73bb",  # infra/lib/sysext/tests/sysext-build.bats
        "//infra:f_8daea3ae1452",  # infra/lib/sysext/tests/sysext-labels.bats
        "//infra:f_2e189642256d",  # infra/lib/sysext/tests/sysext-onepassword.bats
        "//infra:f_cbeed975c30b",  # infra/lib/sysext/tests/sysext-rpm-payload.bats
        "//infra:f_3f6639f3bd73",  # infra/lib/sysext/waterfox-payload.sh
        "//infra:f_b0ad6e19f455",  # infra/lib/sysext/zellij-payload.sh
        "//infra:f_e21bb69866f1",  # infra/lib/systemd/render-units.py
        "//infra:f_ab1b49860b7f",  # infra/lib/systemd/units/boot-counter-arm.service.in
        "//infra:f_0263a870c59e",  # infra/lib/systemd/units/boot-counter.service.in
        "//infra:f_410851901a4a",  # infra/lib/systemd/units/boot-rw.service.in
        "//infra:f_80946045f299",  # infra/lib/systemd/units/deploy-page@.service.in
        "//infra:f_3e4ea3a291a0",  # infra/lib/systemd/units/firewall-tailscale.service.in
        "//infra:f_c9453d95f3f5",  # infra/lib/systemd/units/firewall-zones.service.in
        "//infra:f_5e6e8cd2ca58",  # infra/lib/systemd/units/image-update.service.in
        "//infra:f_169caf934d3e",  # infra/lib/systemd/units/image-update.timer.in
        "//infra:f_f76f4892470a",  # infra/lib/systemd/units/sysext-boot.service.in
        "//infra:f_7b730e8b8fce",  # infra/lib/systemd/units/sysext-first-boot.service.in
        "//infra:f_3e9f0813ab4c",  # infra/lib/systemd/units/sysext-update.service.in
        "//infra:f_5f86cb21c968",  # infra/lib/systemd/units/sysext-update.timer.in
        "//infra:f_15c23d84fa04",  # infra/lib/systemd/units/tailscale-up.service.in
        "//infra:f_334fdcb7d0ac",  # infra/lib/tests/lib-drift.bats
        "//infra:f_733809b7f623",  # infra/lib/tests/plane-graph.bats
        "//infra:f_54004c1d5167",  # infra/lib/tests/plane-render.bats
        "//infra:f_ef0cd7d9a925",  # infra/scripts/build-image.sh
        "//infra:f_98e98067e8ba",  # infra/scripts/refresh-pins.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)
