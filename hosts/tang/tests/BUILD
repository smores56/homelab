# Checked-in Pants target graph; edit alongside the files it owns.
# Checked-in host suite targets and their file owners.

# Host bats targets

files(
    name="f_1edbdf8e5d1c",
    sources=["BUILD"],
)

files(
    name="f_71ead3a17cc7",
    sources=["tang-image.bats"],
)

# image/tang-image: hosts/tang/tests/tang-image.bats
test_shell_command(
    name="bats-image-tang-image",
    command="tests/bats-target.sh hosts/tang/tests/tang-image.bats",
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
        "//hosts/tang/tests:f_71ead3a17cc7",  # hosts/tang/tests/tang-image.bats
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
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//:f_899ce9c202bf",  # .github/workflows/ci.yml
        "//:f_e6a916948e42",  # .github/workflows/publish-bootc.yml
        "//:f_bca123bf01bb",  # .github/workflows/publish-tang-image.yml
        "//hosts:f_f7f9c4ff5ec3",  # hosts/laptop/pins.env
        "//hosts:f_561484240150",  # hosts/tang/Containerfile
        "//hosts:f_4afcb7bd8a85",  # hosts/tang/check.sh
        "//hosts:f_3bffad43d0c4",  # hosts/tang/check/image.sh
        "//hosts:f_7bd38a11abab",  # hosts/tang/ignition/tang.bu
        "//hosts:f_64bbdab2647f",  # hosts/tang/pins.env
        "//hosts:f_d01a061588d7",  # hosts/tang/rootfs/etc/firewalld/zones/lan.xml
        "//hosts:f_134f732dd35e",  # hosts/tang/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_9b35aa30d40c",  # hosts/tang/rootfs/etc/hostname
        "//hosts:f_2681fea33b6a",  # hosts/tang/rootfs/etc/ssh/sshd_config.d/10-hardening.conf
        "//hosts:f_f8b98e3a603a",  # hosts/tang/rootfs/etc/systemd/system/tangd.socket.d/10-port.conf
        "//hosts:f_db58de31a6ec",  # hosts/tang/rootfs/etc/systemd/system/tangd.socket.d/20-allow.conf
        "//hosts:f_06225485ce56",  # hosts/tang/rootfs/etc/systemd/system/tangd@.service.d/20-allow.conf
        "//hosts:f_b37a5a899c30",  # hosts/tang/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_9d37ca7515d1",  # hosts/tang/rootfs/usr/lib/systemd/system/tailscaled.service
        "//hosts:f_05608d24b9b3",  # hosts/tang/rootfs/usr/libexec/firewall-bind
        "//hosts:f_f85a7432445f",  # hosts/tang/runbook.md
        "//hosts:f_0f135b71ff53",  # hosts/tang/scripts/expected-thumbprint.py
        "//hosts:f_d1ed1caa3a56",  # hosts/tang/scripts/provision-sd.sh
        "//hosts:f_4ddf4f7e3503",  # hosts/tang/scripts/render-ignition.sh
        "//hosts/tang/tests:f_1edbdf8e5d1c",  # hosts/tang/tests/BUILD
        "//infra:f_8284406ce94e",  # infra/lib/containers/cosign.pub
        "//infra:f_ab8742f96a7c",  # infra/lib/containers/policy.d/laptop.json
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_2b101ba9613c",  # infra/lib/containers/policy.d/tang.json
        "//infra:f_1016c0b1afa7",  # infra/lib/containers/policy.json
        "//infra:f_5719c941e9fb",  # infra/lib/containers/registries.d/ghcr.io-homelab.yaml
        "//infra:f_5af70c9d9da4",  # infra/lib/containers/render-policy.sh
        "//infra:f_3b1b37971356",  # infra/lib/containers/sysext-verity.pem
        "//infra:f_ca9b24f17dd9",  # infra/lib/greenboot/assertions.d/tang/10-health.sh
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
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
        "//infra:f_ef0cd7d9a925",  # infra/scripts/build-image.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)
