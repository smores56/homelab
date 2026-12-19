# Checked-in Pants target graph; edit alongside the files it owns.
# Checked-in non-host bats suite targets and their file owners.

# Non-host bats targets

files(
    name="f_99500502ab25",
    sources=["BUILD"],
)

files(
    name="f_322d09ad9e25",
    sources=["lib/README.md"],
)

files(
    name="f_8284406ce94e",
    sources=["lib/containers/cosign.pub"],
)

files(
    name="f_ab8742f96a7c",
    sources=["lib/containers/policy.d/laptop.json"],
)

files(
    name="f_09090c9950b8",
    sources=["lib/containers/policy.d/server.json"],
)

files(
    name="f_2b101ba9613c",
    sources=["lib/containers/policy.d/tang.json"],
)

files(
    name="f_1016c0b1afa7",
    sources=["lib/containers/policy.json"],
)

files(
    name="f_5719c941e9fb",
    sources=["lib/containers/registries.d/ghcr.io-homelab.yaml"],
)

shell_source(
    name="f_5af70c9d9da4",
    source="lib/containers/render-policy.sh",
)

files(
    name="f_3b1b37971356",
    sources=["lib/containers/sysext-verity.pem"],
)

shell_source(
    name="f_28c5be62ea0e",
    source="lib/greenboot/assertions.d/edge/10-health.sh",
)

shell_source(
    name="f_18bdf1886938",
    source="lib/greenboot/assertions.d/server/10-health.sh",
)

shell_source(
    name="f_ca9b24f17dd9",
    source="lib/greenboot/assertions.d/tang/10-health.sh",
)

shell_source(
    name="f_b1342ca1e22f",
    source="lib/greenboot/check/wanted.d/10-data.sh",
)

shell_source(
    name="f_0676854a03b7",
    source="lib/greenboot/required.d/10-health.sh",
    dependencies=[
        "//infra:f_28c5be62ea0e",  # infra/lib/greenboot/assertions.d/edge/10-health.sh
        "//infra:f_18bdf1886938",  # infra/lib/greenboot/assertions.d/server/10-health.sh
        "//infra:f_ca9b24f17dd9",  # infra/lib/greenboot/assertions.d/tang/10-health.sh
    ],
)

files(
    name="f_caee24c40f90",
    sources=["lib/hosts.d/edge.env"],
)

files(
    name="f_4d74210b3d5f",
    sources=["lib/hosts.d/laptop.env"],
)

files(
    name="f_50674c280e81",
    sources=["lib/hosts.d/server.env"],
)

files(
    name="f_370a136606ac",
    sources=["lib/hosts.d/tang.env"],
)

files(
    name="f_b0dc6fd62ff6",
    sources=["lib/notify/checks.tsv"],
)

files(
    name="f_6e39de821e52",
    sources=["lib/notify/tests/notify.bats"],
)

files(
    name="f_07fb201ef570",
    sources=["lib/pins.env"],
)

files(
    name="f_867486abd24b",
    sources=["lib/python/data_plane/README.md"],
)

files(
    name="f_0da543ada27a",
    sources=["lib/python/data_plane/tests/finance-publish.bats"],
)

files(
    name="f_7dd8b8546624",
    sources=["lib/python/data_plane/tests/mail-publish.bats"],
)

files(
    name="f_93190c6ef281",
    sources=["lib/python/data_plane/tests/python-raw-collectors.bats"],
)

files(
    name="f_ea0393e84c2a",
    sources=["lib/python/data_plane/tests/stream-imap.bats"],
)

files(
    name="f_30cee0e10b26",
    sources=["lib/python/recovery/requirements.lock"],
)

files(
    name="f_2f428c163191",
    sources=["lib/python/recovery/tests/recovery-paths.bats"],
)

shell_source(
    name="f_9a0e81379435",
    source="lib/shell/payload.bash",
    dependencies=[
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
    ],
)

files(
    name="f_9feaa8df3450",
    sources=["lib/shell/tests/payload.bats"],
)

files(
    name="f_75536e773c25",
    sources=["lib/shell/tests/tsv.bats"],
)

shell_source(
    name="f_41ff565b9eb2",
    source="lib/shell/tsv.bash",
)

files(
    name="f_4a6a13dcf388",
    sources=["lib/ssh/authorized-keys.d/smores"],
)

files(
    name="f_d4d3379a9f7b",
    sources=["lib/sudoers/10-human-gate"],
)

files(
    name="f_5b1ca2b909a6",
    sources=["lib/sudoers/11-agent-socket"],
)

files(
    name="f_1c5f825d155a",
    sources=["lib/sudoers/20-sops-env"],
)

files(
    name="f_d4761fef32f6",
    sources=["lib/sysext/README.md"],
)

shell_source(
    name="f_eb10bc2ac220",
    source="lib/sysext/build.sh",
    dependencies=[
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
    ],
)

shell_source(
    name="f_ec026ec8f4d2",
    source="lib/sysext/check-boundary.sh",
    dependencies=[
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
    ],
)

shell_source(
    name="f_d091bd535eea",
    source="lib/sysext/label.sh",
)

shell_source(
    name="f_737a4fd1f6c8",
    source="lib/sysext/onepassword-payload.sh",
    dependencies=[
        "//hosts:f_0811ed0ab171",  # hosts/laptop/sysext/1password.env
    ],
)

shell_source(
    name="f_02593c6f45ea",
    source="lib/sysext/payload-inputs.sh",
    dependencies=[
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
    ],
)

shell_source(
    name="f_226df30c1136",
    source="lib/sysext/rpm-payload.sh",
)

shell_source(
    name="f_41a2db01ae35",
    source="lib/sysext/stage.sh",
    dependencies=[
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
    ],
)

shell_source(
    name="f_8186ef6b239b",
    source="lib/sysext/terra-pair.sh",
)

files(
    name="f_ed1ac3d01816",
    sources=["lib/sysext/tests/publish-sysext.bats"],
)

files(
    name="f_c2e05b0bf0cd",
    sources=["lib/sysext/tests/sysext-boundary.bats"],
)

files(
    name="f_31a89e9e73bb",
    sources=["lib/sysext/tests/sysext-build.bats"],
)

files(
    name="f_8daea3ae1452",
    sources=["lib/sysext/tests/sysext-labels.bats"],
)

files(
    name="f_2e189642256d",
    sources=["lib/sysext/tests/sysext-onepassword.bats"],
)

files(
    name="f_cbeed975c30b",
    sources=["lib/sysext/tests/sysext-rpm-payload.bats"],
)

shell_source(
    name="f_3f6639f3bd73",
    source="lib/sysext/waterfox-payload.sh",
    dependencies=[
        "//hosts:f_707f93e97ef4",  # hosts/laptop/sysext/waterfox.env
    ],
)

shell_source(
    name="f_b0ad6e19f455",
    source="lib/sysext/zellij-payload.sh",
    dependencies=[
        "//hosts:f_81cb0e4b9c54",  # hosts/laptop/sysext/zellij.env
    ],
)

files(
    name="f_e21bb69866f1",
    sources=["lib/systemd/render-units.py"],
)

files(
    name="f_ab1b49860b7f",
    sources=["lib/systemd/units/boot-counter-arm.service.in"],
)

files(
    name="f_0263a870c59e",
    sources=["lib/systemd/units/boot-counter.service.in"],
)

files(
    name="f_410851901a4a",
    sources=["lib/systemd/units/boot-rw.service.in"],
)

files(
    name="f_80946045f299",
    sources=["lib/systemd/units/deploy-page@.service.in"],
)

files(
    name="f_3e4ea3a291a0",
    sources=["lib/systemd/units/firewall-tailscale.service.in"],
)

files(
    name="f_c9453d95f3f5",
    sources=["lib/systemd/units/firewall-zones.service.in"],
)

files(
    name="f_5e6e8cd2ca58",
    sources=["lib/systemd/units/image-update.service.in"],
)

files(
    name="f_169caf934d3e",
    sources=["lib/systemd/units/image-update.timer.in"],
)

files(
    name="f_f76f4892470a",
    sources=["lib/systemd/units/sysext-boot.service.in"],
)

files(
    name="f_7b730e8b8fce",
    sources=["lib/systemd/units/sysext-first-boot.service.in"],
)

files(
    name="f_3e9f0813ab4c",
    sources=["lib/systemd/units/sysext-update.service.in"],
)

files(
    name="f_5f86cb21c968",
    sources=["lib/systemd/units/sysext-update.timer.in"],
)

files(
    name="f_15c23d84fa04",
    sources=["lib/systemd/units/tailscale-up.service.in"],
)

files(
    name="f_334fdcb7d0ac",
    sources=["lib/tests/lib-drift.bats"],
)

files(
    name="f_733809b7f623",
    sources=["lib/tests/plane-graph.bats"],
)

files(
    name="f_54004c1d5167",
    sources=["lib/tests/plane-render.bats"],
)

shell_source(
    name="f_5073e0ee15a1",
    source="scripts/access-bootstrap.sh",
)

shell_source(
    name="f_aaabeca36a45",
    source="scripts/agent-runtime-drill.sh",
    dependencies=[
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
    ],
)

shell_source(
    name="f_24130a392908",
    source="scripts/assistant-proof.sh",
)

shell_source(
    name="f_08c50d449fbc",
    source="scripts/boot-counter-install.sh",
    dependencies=[
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
    ],
)

shell_source(
    name="f_a771bd624238",
    source="scripts/boot-inputs.sh",
)

shell_source(
    name="f_ef0cd7d9a925",
    source="scripts/build-image.sh",
    dependencies=[
        "//hosts:f_f7f9c4ff5ec3",  # hosts/laptop/pins.env
        "//hosts:f_64bbdab2647f",  # hosts/tang/pins.env
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
    ],
)

shell_source(
    name="f_ecbaf882e84e",
    source="scripts/check/action-pins.sh",
)

shell_source(
    name="f_30211a75f956",
    source="scripts/check/app-images.sh",
    dependencies=[
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
    ],
)

shell_source(
    name="f_9e1c54e97daa",
    source="scripts/check/ci-owner-guard.sh",
)

shell_source(
    name="f_a097683d7476",
    source="scripts/check/codeowners.sh",
)

shell_source(
    name="f_0af489cf2d61",
    source="scripts/check/conventions.sh",
    dependencies=[
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
    ],
)

files(
    name="f_7b6899763ece",
    sources=["scripts/check/doc-refs.py"],
)

shell_source(
    name="f_2f1d35ddc67d",
    source="scripts/check/lib-drift.sh",
    dependencies=[
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
    ],
)

shell_source(
    name="f_5146509a962f",
    source="scripts/check/lib.sh",
)

shell_source(
    name="f_8787d3e33d38",
    source="scripts/check/names.sh",
    dependencies=[
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
    ],
)

files(
    name="f_f2b4a4981892",
    sources=["scripts/check/names.shadow"],
)

shell_source(
    name="f_4bad7cbc630d",
    source="scripts/check/notify.sh",
    dependencies=[
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
    ],
)

files(
    name="f_424fc9e10aab",
    sources=["scripts/check/orphans.py"],
)

files(
    name="f_1054936ba086",
    sources=["scripts/check/pants-ownership.py"],
)

shell_source(
    name="f_e10e6ceb1b5d",
    source="scripts/check/plane-graph.sh",
    dependencies=[
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
    ],
)

shell_source(
    name="f_5816da02bb35",
    source="scripts/check/pr-secret-boundary.sh",
)

shell_source(
    name="f_ad3df7d3be26",
    source="scripts/check/publish-inputs.sh",
)

shell_source(
    name="f_05991260ed14",
    source="scripts/check/publish-scope.sh",
    dependencies=[
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
    ],
)

shell_source(
    name="f_13f714c2264e",
    source="scripts/check/reboot-replay.sh",
)

shell_source(
    name="f_72a79e4faafa",
    source="scripts/check/sops-drift.sh",
    dependencies=[
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
    ],
)

files(
    name="f_75589ad04ab4",
    sources=["scripts/check/tofu-providers.py"],
)

shell_source(
    name="f_108642ea77be",
    source="scripts/classify-push.sh",
)

shell_source(
    name="f_281a52430d81",
    source="scripts/cloudflare-derive.sh",
    dependencies=[
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
    ],
)

shell_source(
    name="f_f169eef86687",
    source="scripts/deploy-page.sh",
    dependencies=[
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
    ],
)

shell_source(
    name="f_9588108f6843",
    source="scripts/edge-bootstrap.sh",
    dependencies=[
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
    ],
)

shell_source(
    name="f_9f569f3ca2a6",
    source="scripts/install-ci-tools.sh",
    dependencies=[
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
    ],
)

shell_source(
    name="f_f2d6efdaa523",
    source="scripts/lib/log.sh",
)

shell_source(
    name="f_983e923523de",
    source="scripts/lib/notify.sh",
    dependencies=[
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
    ],
)

files(
    name="f_e3b40a7a881d",
    sources=["scripts/materia-vault.py"],
)

shell_source(
    name="f_fd4bc9e2638b",
    source="scripts/notify-sync.sh",
    dependencies=[
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
    ],
)

shell_source(
    name="f_3e38b00ff08f",
    source="scripts/operator-access.sh",
)

shell_source(
    name="f_3bd064a0ad27",
    source="scripts/publish-plan.sh",
)

shell_source(
    name="f_20ad52de27a7",
    source="scripts/quadlet-images.sh",
)

shell_source(
    name="f_e0c5972a3a27",
    source="scripts/reboot-report.sh",
)

shell_source(
    name="f_98e98067e8ba",
    source="scripts/refresh-pins.sh",
    dependencies=[
        "//hosts:f_f7f9c4ff5ec3",  # hosts/laptop/pins.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
    ],
)

shell_source(
    name="f_e71c3dc7045f",
    source="scripts/remote-pants.sh",
)

shell_source(
    name="f_3f9fbba595cf",
    source="scripts/render-ignition.sh",
    dependencies=[
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
    ],
)

files(
    name="f_135cf20cd95d",
    sources=["scripts/secrets-bundle.py"],
)

files(
    name="f_eccfb44cd0d6",
    sources=["scripts/secrets-bundles.json"],
)

files(
    name="f_71044a42b408",
    sources=["scripts/secrets-check.py"],
)

files(
    name="f_80f20d96fc46",
    sources=["scripts/secrets-index.py"],
)

shell_source(
    name="f_7e9aa4b3d861",
    source="scripts/secrets-operator.sh",
    dependencies=[
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
    ],
)

files(
    name="f_0d5bc82eb234",
    sources=["scripts/sops-policy.py"],
)

shell_source(
    name="f_c2a6ba5d31ed",
    source="scripts/sysext-update.sh",
    dependencies=[
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
    ],
)

files(
    name="f_434530e85059",
    sources=["scripts/tests/agent-drill.bats"],
)

files(
    name="f_c8dff11b8775",
    sources=["scripts/tests/boot-inputs.bats"],
)

files(
    name="f_c709a2d77fa8",
    sources=["scripts/tests/bundles.bats"],
)

files(
    name="f_b41fba81b1df",
    sources=["scripts/tests/check.bats"],
)

files(
    name="f_47420671eb26",
    sources=["scripts/tests/ci-guard.bats"],
)

files(
    name="f_a4abbf3f87dd",
    sources=["scripts/tests/classify-push.bats"],
)

files(
    name="f_ccd507427993",
    sources=["scripts/tests/cloudflare-derive.bats"],
)

files(
    name="f_3e91372dd00b",
    sources=["scripts/tests/materia-vault.bats"],
)

files(
    name="f_41f407e16e45",
    sources=["scripts/tests/names.bats"],
)

files(
    name="f_d03cbe77d9d4",
    sources=["scripts/tests/notify-sync.bats"],
)

files(
    name="f_3c8734fd9523",
    sources=["scripts/tests/notify.bats"],
)

files(
    name="f_3d2a8d9327e2",
    sources=["scripts/tests/operator-access.bats"],
)

files(
    name="f_50ae3cc6dc14",
    sources=["scripts/tests/page.bats"],
)

files(
    name="f_219405bec959",
    sources=["scripts/tests/pants-ownership.bats"],
)

files(
    name="f_94f2b7958ff6",
    sources=["scripts/tests/policy.bats"],
)

files(
    name="f_abf891d1f684",
    sources=["scripts/tests/publish-scope.bats"],
)

files(
    name="f_aa156105974c",
    sources=["scripts/tests/publish-workflows.bats"],
)

files(
    name="f_874759499653",
    sources=["scripts/tests/reboot-replay.bats"],
)

files(
    name="f_516bb9b3ea05",
    sources=["scripts/tests/reboot-report.bats"],
)

files(
    name="f_aa1d1494cd3b",
    sources=["scripts/tests/remote-pants.bats"],
)

files(
    name="f_05b92fcef7ea",
    sources=["scripts/tests/rotate.bats"],
)

files(
    name="f_6eed2cd50417",
    sources=["scripts/tests/sops-drift.bats"],
)

files(
    name="f_4576d0851fd7",
    sources=["scripts/tests/sysext-update.bats"],
)

files(
    name="f_c46a1a073add",
    sources=["scripts/tests/update-restart.bats"],
)

shell_source(
    name="f_410c49f4aeca",
    source="scripts/tofu-cloudflare.sh",
)

shell_source(
    name="f_7b611b7b42be",
    source="scripts/update-restart.sh",
)

shell_source(
    name="f_9667dbed8ea4",
    source="scripts/verify-caa.sh",
)

shell_source(
    name="f_e9b3699aaf99",
    source="scripts/verify-fleet.sh",
)

shell_source(
    name="f_f94fc239d278",
    source="scripts/verify-image.sh",
)

files(
    name="f_0a72667013bf",
    sources=["tests/actionlint.bats"],
)

files(
    name="f_6d0760b1fcb0",
    sources=["tests/lint.bats"],
)

files(
    name="f_fe5bbc3efce3",
    sources=["tofu/.terraform.lock.hcl"],
)

files(
    name="f_315ca24f4106",
    sources=["tofu/README.md"],
)

files(
    name="f_d560272cffca",
    sources=["tofu/backend.tf"],
)

files(
    name="f_5ef9e46be39d",
    sources=["tofu/cluster.tf"],
)

files(
    name="f_15a0cffe7ccf",
    sources=["tofu/dns.tf"],
)

files(
    name="f_0a5608ac34dd",
    sources=["tofu/estate.tf"],
)

files(
    name="f_82ace2f93f16",
    sources=["tofu/mail.tf"],
)

files(
    name="f_da5ed7b31c0e",
    sources=["tofu/main.tf"],
)

files(
    name="f_b1e4185ccb65",
    sources=["tofu/rate-limit.tf"],
)

files(
    name="f_ef86b1d73c84",
    sources=["tofu/tailscale.tf"],
)

files(
    name="f_c7d1a3ba42b6",
    sources=["tofu/terraform.tfvars"],
)

files(
    name="f_1ba7a9c94a82",
    sources=["tofu/tests/check.bats"],
)

files(
    name="f_9ec905096561",
    sources=["tofu/tests/tofu-fmt.bats"],
)

files(
    name="f_ba6e4b27cec9",
    sources=["tofu/variables.tf"],
)

files(
    name="f_877b8d6ae17c",
    sources=["tofu/versions.tf"],
)

# ci-guard: infra/scripts/tests/ci-guard.bats
test_shell_command(
    name="bats-ci-guard",
    command="tests/bats-target.sh infra/scripts/tests/ci-guard.bats",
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
        "//infra:f_47420671eb26",  # infra/scripts/tests/ci-guard.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_9e1c54e97daa",  # infra/scripts/check/ci-owner-guard.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# remote-pants: infra/scripts/tests/remote-pants.bats
test_shell_command(
    name="bats-remote-pants",
    command="tests/bats-target.sh infra/scripts/tests/remote-pants.bats",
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
        "//infra:f_aa1d1494cd3b",  # infra/scripts/tests/remote-pants.bats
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
        "//:f_0d24233206fb",  # .github/workflows/nightly.yml
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_e71c3dc7045f",  # infra/scripts/remote-pants.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/recovery-paths: infra/lib/python/recovery/tests/recovery-paths.bats
test_shell_command(
    name="bats-core-recovery-paths",
    command="tests/bats-target.sh infra/lib/python/recovery/tests/recovery-paths.bats",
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
        "//infra:f_2f428c163191",  # infra/lib/python/recovery/tests/recovery-paths.bats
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
        "//docs:f_7aecb32e85d4",  # docs/recovery-kit.md
        "//docs:f_7593ae03e2df",  # docs/recovery.md
        "//hosts:f_d94c07b25e99",  # hosts/edge/runbook.md
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra/lib/python/recovery/core.py:../recovery",  # infra/lib/python/recovery/core.py
        "//infra/lib/python/recovery/snapshots.py:../recovery",  # infra/lib/python/recovery/snapshots.py
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/operator-access: infra/scripts/tests/operator-access.bats
test_shell_command(
    name="bats-core-operator-access",
    command="tests/bats-target.sh infra/scripts/tests/operator-access.bats",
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
        "//infra:f_3d2a8d9327e2",  # infra/scripts/tests/operator-access.bats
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
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_3e38b00ff08f",  # infra/scripts/operator-access.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/agent-drill: infra/scripts/tests/agent-drill.bats
test_shell_command(
    name="bats-core-agent-drill",
    command="tests/bats-target.sh infra/scripts/tests/agent-drill.bats",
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
        "//infra:f_434530e85059",  # infra/scripts/tests/agent-drill.bats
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
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_aaabeca36a45",  # infra/scripts/agent-runtime-drill.sh
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# deploy/update-restart: infra/scripts/tests/update-restart.bats
test_shell_command(
    name="bats-deploy-update-restart",
    command="tests/bats-target.sh infra/scripts/tests/update-restart.bats",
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
        "//infra:f_c46a1a073add",  # infra/scripts/tests/update-restart.bats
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
        "//hosts:f_a0cba390acf0",  # hosts/edge/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_5e6e8cd2ca58",  # infra/lib/systemd/units/image-update.service.in
        "//infra:f_7b611b7b42be",  # infra/scripts/update-restart.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# deploy/sysext-update: infra/scripts/tests/sysext-update.bats
test_shell_command(
    name="bats-deploy-sysext-update",
    command="tests/bats-target.sh infra/scripts/tests/sysext-update.bats",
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
        "//infra:f_4576d0851fd7",  # infra/scripts/tests/sysext-update.bats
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
        "//hosts:f_0679a1c00d2c",  # hosts/laptop/Containerfile
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_f76f4892470a",  # infra/lib/systemd/units/sysext-boot.service.in
        "//infra:f_7b730e8b8fce",  # infra/lib/systemd/units/sysext-first-boot.service.in
        "//infra:f_3e9f0813ab4c",  # infra/lib/systemd/units/sysext-update.service.in
        "//infra:f_5f86cb21c968",  # infra/lib/systemd/units/sysext-update.timer.in
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_c2a6ba5d31ed",  # infra/scripts/sysext-update.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/sysext-build: infra/lib/sysext/tests/sysext-build.bats
test_shell_command(
    name="bats-image-sysext-build",
    command="tests/bats-target.sh infra/lib/sysext/tests/sysext-build.bats",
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
        "//infra:f_31a89e9e73bb",  # infra/lib/sysext/tests/sysext-build.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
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
        "//infra:f_8daea3ae1452",  # infra/lib/sysext/tests/sysext-labels.bats
        "//infra:f_2e189642256d",  # infra/lib/sysext/tests/sysext-onepassword.bats
        "//infra:f_cbeed975c30b",  # infra/lib/sysext/tests/sysext-rpm-payload.bats
        "//infra:f_3f6639f3bd73",  # infra/lib/sysext/waterfox-payload.sh
        "//infra:f_b0ad6e19f455",  # infra/lib/sysext/zellij-payload.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/sysext-boundary: infra/lib/sysext/tests/sysext-boundary.bats
test_shell_command(
    name="bats-image-sysext-boundary",
    command="tests/bats-target.sh infra/lib/sysext/tests/sysext-boundary.bats",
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
        "//infra:f_c2e05b0bf0cd",  # infra/lib/sysext/tests/sysext-boundary.bats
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
        "//hosts:f_8d9a3e5111f4",  # hosts/edge/Containerfile
        "//hosts:f_0679a1c00d2c",  # hosts/laptop/Containerfile
        "//hosts:f_0811ed0ab171",  # hosts/laptop/sysext/1password.env
        "//hosts:f_707f93e97ef4",  # hosts/laptop/sysext/waterfox.env
        "//hosts:f_81cb0e4b9c54",  # hosts/laptop/sysext/zellij.env
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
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
        "//infra:f_31a89e9e73bb",  # infra/lib/sysext/tests/sysext-build.bats
        "//infra:f_8daea3ae1452",  # infra/lib/sysext/tests/sysext-labels.bats
        "//infra:f_2e189642256d",  # infra/lib/sysext/tests/sysext-onepassword.bats
        "//infra:f_cbeed975c30b",  # infra/lib/sysext/tests/sysext-rpm-payload.bats
        "//infra:f_3f6639f3bd73",  # infra/lib/sysext/waterfox-payload.sh
        "//infra:f_b0ad6e19f455",  # infra/lib/sysext/zellij-payload.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/sysext-labels: infra/lib/sysext/tests/sysext-labels.bats
test_shell_command(
    name="bats-image-sysext-labels",
    command="tests/bats-target.sh infra/lib/sysext/tests/sysext-labels.bats",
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
        "//infra:f_8daea3ae1452",  # infra/lib/sysext/tests/sysext-labels.bats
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
        "//hosts:f_0811ed0ab171",  # hosts/laptop/sysext/1password.env
        "//hosts:f_707f93e97ef4",  # hosts/laptop/sysext/waterfox.env
        "//hosts:f_81cb0e4b9c54",  # hosts/laptop/sysext/zellij.env
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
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
        "//infra:f_2e189642256d",  # infra/lib/sysext/tests/sysext-onepassword.bats
        "//infra:f_cbeed975c30b",  # infra/lib/sysext/tests/sysext-rpm-payload.bats
        "//infra:f_3f6639f3bd73",  # infra/lib/sysext/waterfox-payload.sh
        "//infra:f_b0ad6e19f455",  # infra/lib/sysext/zellij-payload.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/sysext-rpm-payload: infra/lib/sysext/tests/sysext-rpm-payload.bats
test_shell_command(
    name="bats-image-sysext-rpm-payload",
    command="tests/bats-target.sh infra/lib/sysext/tests/sysext-rpm-payload.bats",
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
        "//infra:f_cbeed975c30b",  # infra/lib/sysext/tests/sysext-rpm-payload.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_226df30c1136",  # infra/lib/sysext/rpm-payload.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/sysext-onepassword: infra/lib/sysext/tests/sysext-onepassword.bats
test_shell_command(
    name="bats-image-sysext-onepassword",
    command="tests/bats-target.sh infra/lib/sysext/tests/sysext-onepassword.bats",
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
        "//infra:f_2e189642256d",  # infra/lib/sysext/tests/sysext-onepassword.bats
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
        "//hosts:f_0811ed0ab171",  # hosts/laptop/sysext/1password.env
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_737a4fd1f6c8",  # infra/lib/sysext/onepassword-payload.sh
        "//infra:f_226df30c1136",  # infra/lib/sysext/rpm-payload.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/publish-sysext: infra/lib/sysext/tests/publish-sysext.bats
test_shell_command(
    name="bats-image-publish-sysext",
    command="tests/bats-target.sh infra/lib/sysext/tests/publish-sysext.bats",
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
        "//infra:f_ed1ac3d01816",  # infra/lib/sysext/tests/publish-sysext.bats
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
        "//:f_61980030f4fb",  # .github/workflows/publish-laptop-sysext.yml
        "//:f_e2f34fdeee94",  # .github/workflows/publish-sysext.yml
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_d4761fef32f6",  # infra/lib/sysext/README.md
        "//infra:f_eb10bc2ac220",  # infra/lib/sysext/build.sh
        "//infra:f_ec026ec8f4d2",  # infra/lib/sysext/check-boundary.sh
        "//infra:f_d091bd535eea",  # infra/lib/sysext/label.sh
        "//infra:f_737a4fd1f6c8",  # infra/lib/sysext/onepassword-payload.sh
        "//infra:f_02593c6f45ea",  # infra/lib/sysext/payload-inputs.sh
        "//infra:f_226df30c1136",  # infra/lib/sysext/rpm-payload.sh
        "//infra:f_41a2db01ae35",  # infra/lib/sysext/stage.sh
        "//infra:f_8186ef6b239b",  # infra/lib/sysext/terra-pair.sh
        "//infra:f_c2e05b0bf0cd",  # infra/lib/sysext/tests/sysext-boundary.bats
        "//infra:f_31a89e9e73bb",  # infra/lib/sysext/tests/sysext-build.bats
        "//infra:f_8daea3ae1452",  # infra/lib/sysext/tests/sysext-labels.bats
        "//infra:f_2e189642256d",  # infra/lib/sysext/tests/sysext-onepassword.bats
        "//infra:f_cbeed975c30b",  # infra/lib/sysext/tests/sysext-rpm-payload.bats
        "//infra:f_3f6639f3bd73",  # infra/lib/sysext/waterfox-payload.sh
        "//infra:f_b0ad6e19f455",  # infra/lib/sysext/zellij-payload.sh
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_05991260ed14",  # infra/scripts/check/publish-scope.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/boot-inputs: infra/scripts/tests/boot-inputs.bats
test_shell_command(
    name="bats-image-boot-inputs",
    command="tests/bats-target.sh infra/scripts/tests/boot-inputs.bats",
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
        "//infra:f_c8dff11b8775",  # infra/scripts/tests/boot-inputs.bats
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
        "//:f_e6a916948e42",  # .github/workflows/publish-bootc.yml
        "//hosts:f_f7f9c4ff5ec3",  # hosts/laptop/pins.env
        "//hosts:f_64bbdab2647f",  # hosts/tang/pins.env
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_a771bd624238",  # infra/scripts/boot-inputs.sh
        "//infra:f_ef0cd7d9a925",  # infra/scripts/build-image.sh
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_05991260ed14",  # infra/scripts/check/publish-scope.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/publish-scope: infra/scripts/tests/publish-scope.bats
test_shell_command(
    name="bats-image-publish-scope",
    command="tests/bats-target.sh infra/scripts/tests/publish-scope.bats",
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
        "//infra:f_abf891d1f684",  # infra/scripts/tests/publish-scope.bats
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
        "//:f_0d9c114aed30",  # .github/workflows/bar-controller.yml
        "//:f_899ce9c202bf",  # .github/workflows/ci.yml
        "//:f_ba8b096ea8da",  # .github/workflows/classify-push.yml
        "//:f_0d24233206fb",  # .github/workflows/nightly.yml
        "//:f_7b571549897b",  # .github/workflows/pins-watch-laptop.yml
        "//:f_e6a916948e42",  # .github/workflows/publish-bootc.yml
        "//:f_09ac6db8997d",  # .github/workflows/publish-edge-image.yml
        "//:f_9b7985dfd894",  # .github/workflows/publish-image.yml
        "//:f_dd98a2f2cf17",  # .github/workflows/publish-images.yml
        "//:f_662d69c287d6",  # .github/workflows/publish-laptop-image.yml
        "//:f_61980030f4fb",  # .github/workflows/publish-laptop-sysext.yml
        "//:f_4c2352a1f616",  # .github/workflows/publish-server-image.yml
        "//:f_e2f34fdeee94",  # .github/workflows/publish-sysext.yml
        "//:f_bca123bf01bb",  # .github/workflows/publish-tang-image.yml
        "//:f_c8e258a80483",  # .github/workflows/reboot-report.yml
        "//:f_5cce618bf0cd",  # .github/workflows/tofu-apply.yml
        "//:f_1079f9d98c9e",  # .github/workflows/tofu-drift.yml
        "//:f_3056d5af3b10",  # .github/workflows/tofu-plan-pr.yml
        "//:f_85f0b39a96d3",  # .github/workflows/user.yml
        "//:f_7d28aba57162",  # .github/workflows/verify-fleet.yml
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
        "//apps:f_7026cbef7e98",  # apps/materia/components/gateway/Caddyfile
        "//apps:f_9e617d1a292b",  # apps/materia/components/gateway/MANIFEST.toml
        "//apps:f_6aea2e28d307",  # apps/materia/components/gateway/caddy-apply.service
        "//apps:f_bd79825de10b",  # apps/materia/components/gateway/caddy-apply.sh
        "//apps:f_7281162f62cf",  # apps/materia/components/gateway/copyparty.service
        "//apps:f_a40fa2aeb673",  # apps/materia/components/gateway/recovery.service
        "//apps:f_27371aa3cf2b",  # apps/materia/components/gateway/site/collage-small.jpg
        "//apps:f_dd2372640aef",  # apps/materia/components/gateway/site/collage.jpg
        "//apps:f_10498a85975e",  # apps/materia/components/gateway/site/favicon.ico
        "//apps:f_91707f5ee739",  # apps/materia/components/gateway/site/fonts/work-sans-latin.woff2
        "//apps:f_613a38733f4b",  # apps/materia/components/gateway/site/index.html
        "//apps:f_1bdf4163ff10",  # apps/materia/components/gateway/site/style.css
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_f7f9c4ff5ec3",  # hosts/laptop/pins.env
        "//hosts:f_0811ed0ab171",  # hosts/laptop/sysext/1password.env
        "//hosts:f_707f93e97ef4",  # hosts/laptop/sysext/waterfox.env
        "//hosts:f_81cb0e4b9c54",  # hosts/laptop/sysext/zellij.env
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//hosts:f_64bbdab2647f",  # hosts/tang/pins.env
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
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
        "//infra:f_ef0cd7d9a925",  # infra/scripts/build-image.sh
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_05991260ed14",  # infra/scripts/check/publish-scope.sh
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_3f9fbba595cf",  # infra/scripts/render-ignition.sh
        "//:f_3dc59f828db9",  # secrets/boot.json
        "//:f_3e8890291ea3",  # secrets/cloudflare.json
        "//:f_d7e43a5ca1b1",  # secrets/index.json
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/classify-push: infra/scripts/tests/classify-push.bats
test_shell_command(
    name="bats-image-classify-push",
    command="tests/bats-target.sh infra/scripts/tests/classify-push.bats",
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
        "//infra:f_a4abbf3f87dd",  # infra/scripts/tests/classify-push.bats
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
        "//:f_ba8b096ea8da",  # .github/workflows/classify-push.yml
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_05991260ed14",  # infra/scripts/check/publish-scope.sh
        "//infra:f_108642ea77be",  # infra/scripts/classify-push.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/reboot-report: infra/scripts/tests/reboot-report.bats
test_shell_command(
    name="bats-image-reboot-report",
    command="tests/bats-target.sh infra/scripts/tests/reboot-report.bats",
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
        "//infra:f_516bb9b3ea05",  # infra/scripts/tests/reboot-report.bats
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
        "//:f_c8e258a80483",  # .github/workflows/reboot-report.yml
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_05991260ed14",  # infra/scripts/check/publish-scope.sh
        "//infra:f_e0c5972a3a27",  # infra/scripts/reboot-report.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/reboot-replay: infra/scripts/tests/reboot-replay.bats
test_shell_command(
    name="bats-image-reboot-replay",
    command="tests/bats-target.sh infra/scripts/tests/reboot-replay.bats",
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
        "//infra:f_874759499653",  # infra/scripts/tests/reboot-replay.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_05991260ed14",  # infra/scripts/check/publish-scope.sh
        "//infra:f_13f714c2264e",  # infra/scripts/check/reboot-replay.sh
        "//tests:f_fca1f18d39c9",  # tests/fixtures/reboot-replay.tsv
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# secrets/bundles: infra/scripts/tests/bundles.bats
test_shell_command(
    name="bats-secrets-bundles",
    command="tests/bats-target.sh infra/scripts/tests/bundles.bats",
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
        "//infra:f_c709a2d77fa8",  # infra/scripts/tests/bundles.bats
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
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_135cf20cd95d",  # infra/scripts/secrets-bundle.py
        "//infra:f_80f20d96fc46",  # infra/scripts/secrets-index.py
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# secrets/cloudflare-derive: infra/scripts/tests/cloudflare-derive.bats
test_shell_command(
    name="bats-secrets-cloudflare-derive",
    command="tests/bats-target.sh infra/scripts/tests/cloudflare-derive.bats",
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
        "//infra:f_ccd507427993",  # infra/scripts/tests/cloudflare-derive.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_281a52430d81",  # infra/scripts/cloudflare-derive.sh
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# secrets/notify: infra/lib/notify/tests/notify.bats
test_shell_command(
    name="bats-secrets-notify",
    command="tests/bats-target.sh infra/lib/notify/tests/notify.bats",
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
        "//infra:f_6e39de821e52",  # infra/lib/notify/tests/notify.bats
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
        "//:f_7d28aba57162",  # .github/workflows/verify-fleet.yml
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_b0dc6fd62ff6",  # infra/lib/notify/checks.tsv
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_4bad7cbc630d",  # infra/scripts/check/notify.sh
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# secrets/notify-sync: infra/scripts/tests/notify-sync.bats
test_shell_command(
    name="bats-secrets-notify-sync",
    command="tests/bats-target.sh infra/scripts/tests/notify-sync.bats",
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
        "//infra:f_d03cbe77d9d4",  # infra/scripts/tests/notify-sync.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# secrets/policy: infra/scripts/tests/policy.bats
test_shell_command(
    name="bats-secrets-policy",
    command="tests/bats-target.sh infra/scripts/tests/policy.bats",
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
        "//infra:f_94f2b7958ff6",  # infra/scripts/tests/policy.bats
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
        "//:f_2e55944d2d4f",  # .sops.yaml
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
        "//apps:f_7026cbef7e98",  # apps/materia/components/gateway/Caddyfile
        "//apps:f_9e617d1a292b",  # apps/materia/components/gateway/MANIFEST.toml
        "//apps:f_6aea2e28d307",  # apps/materia/components/gateway/caddy-apply.service
        "//apps:f_bd79825de10b",  # apps/materia/components/gateway/caddy-apply.sh
        "//apps:f_7281162f62cf",  # apps/materia/components/gateway/copyparty.service
        "//apps:f_a40fa2aeb673",  # apps/materia/components/gateway/recovery.service
        "//apps:f_27371aa3cf2b",  # apps/materia/components/gateway/site/collage-small.jpg
        "//apps:f_dd2372640aef",  # apps/materia/components/gateway/site/collage.jpg
        "//apps:f_10498a85975e",  # apps/materia/components/gateway/site/favicon.ico
        "//apps:f_91707f5ee739",  # apps/materia/components/gateway/site/fonts/work-sans-latin.woff2
        "//apps:f_613a38733f4b",  # apps/materia/components/gateway/site/index.html
        "//apps:f_1bdf4163ff10",  # apps/materia/components/gateway/site/style.css
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//docs:f_fe0b2f2f514f",  # docs/secrets.md
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_80f20d96fc46",  # infra/scripts/secrets-index.py
        "//infra:f_0d5bc82eb234",  # infra/scripts/sops-policy.py
        "//:f_3dc59f828db9",  # secrets/boot.json
        "//:f_3e8890291ea3",  # secrets/cloudflare.json
        "//:f_d7e43a5ca1b1",  # secrets/index.json
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# secrets/materia-vault: infra/scripts/tests/materia-vault.bats
test_shell_command(
    name="bats-secrets-materia-vault",
    command="tests/bats-target.sh infra/scripts/tests/materia-vault.bats",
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
        "//infra:f_3e91372dd00b",  # infra/scripts/tests/materia-vault.bats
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
        "//:f_2e55944d2d4f",  # .sops.yaml
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
        "//apps:f_7026cbef7e98",  # apps/materia/components/gateway/Caddyfile
        "//apps:f_9e617d1a292b",  # apps/materia/components/gateway/MANIFEST.toml
        "//apps:f_6aea2e28d307",  # apps/materia/components/gateway/caddy-apply.service
        "//apps:f_bd79825de10b",  # apps/materia/components/gateway/caddy-apply.sh
        "//apps:f_7281162f62cf",  # apps/materia/components/gateway/copyparty.service
        "//apps:f_a40fa2aeb673",  # apps/materia/components/gateway/recovery.service
        "//apps:f_27371aa3cf2b",  # apps/materia/components/gateway/site/collage-small.jpg
        "//apps:f_dd2372640aef",  # apps/materia/components/gateway/site/collage.jpg
        "//apps:f_10498a85975e",  # apps/materia/components/gateway/site/favicon.ico
        "//apps:f_91707f5ee739",  # apps/materia/components/gateway/site/fonts/work-sans-latin.woff2
        "//apps:f_613a38733f4b",  # apps/materia/components/gateway/site/index.html
        "//apps:f_1bdf4163ff10",  # apps/materia/components/gateway/site/style.css
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//docs:f_fe0b2f2f514f",  # docs/secrets.md
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_e3b40a7a881d",  # infra/scripts/materia-vault.py
        "//infra:f_0d5bc82eb234",  # infra/scripts/sops-policy.py
        "//:f_d7e43a5ca1b1",  # secrets/index.json
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# secrets/rotate: infra/scripts/tests/rotate.bats
test_shell_command(
    name="bats-secrets-rotate",
    command="tests/bats-target.sh infra/scripts/tests/rotate.bats",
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
        "//infra:f_05b92fcef7ea",  # infra/scripts/tests/rotate.bats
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
        "//:f_2e55944d2d4f",  # .sops.yaml
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_71044a42b408",  # infra/scripts/secrets-check.py
        "//infra:f_7e9aa4b3d861",  # infra/scripts/secrets-operator.sh
        "//infra:f_0d5bc82eb234",  # infra/scripts/sops-policy.py
        "//:f_3dc59f828db9",  # secrets/boot.json
        "//:f_d7e43a5ca1b1",  # secrets/index.json
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# lint: infra/tests/lint.bats
test_shell_command(
    name="bats-lint",
    command="tests/bats-target.sh infra/tests/lint.bats",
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
        "//infra:f_6d0760b1fcb0",  # infra/tests/lint.bats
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
        "//:f_626a747c8694",  # .editorconfig
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//:f_78888e4485f5",  # .github/actions/install-ci-tools/action.yml
        "//:f_4f5abc207083",  # .github/actions/sign-image/action.yml
        "//:f_0d9c114aed30",  # .github/workflows/bar-controller.yml
        "//:f_899ce9c202bf",  # .github/workflows/ci.yml
        "//:f_ba8b096ea8da",  # .github/workflows/classify-push.yml
        "//:f_0d24233206fb",  # .github/workflows/nightly.yml
        "//:f_7b571549897b",  # .github/workflows/pins-watch-laptop.yml
        "//:f_e6a916948e42",  # .github/workflows/publish-bootc.yml
        "//:f_09ac6db8997d",  # .github/workflows/publish-edge-image.yml
        "//:f_9b7985dfd894",  # .github/workflows/publish-image.yml
        "//:f_dd98a2f2cf17",  # .github/workflows/publish-images.yml
        "//:f_662d69c287d6",  # .github/workflows/publish-laptop-image.yml
        "//:f_61980030f4fb",  # .github/workflows/publish-laptop-sysext.yml
        "//:f_4c2352a1f616",  # .github/workflows/publish-server-image.yml
        "//:f_e2f34fdeee94",  # .github/workflows/publish-sysext.yml
        "//:f_bca123bf01bb",  # .github/workflows/publish-tang-image.yml
        "//:f_c8e258a80483",  # .github/workflows/reboot-report.yml
        "//:f_5cce618bf0cd",  # .github/workflows/tofu-apply.yml
        "//:f_1079f9d98c9e",  # .github/workflows/tofu-drift.yml
        "//:f_3056d5af3b10",  # .github/workflows/tofu-plan-pr.yml
        "//:f_85f0b39a96d3",  # .github/workflows/user.yml
        "//:f_7d28aba57162",  # .github/workflows/verify-fleet.yml
        "//:f_0c4b5c69e1a9",  # .yamllint.yaml
        "//:f_abe895765c4c",  # CODEOWNERS
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps/_shared/proxy_core.py:../shared",  # apps/_shared/proxy_core.py
        "//apps/_shared/tests/__init__.py:../../shared-utils",  # apps/_shared/tests/__init__.py
        "//apps/_shared/tests/proxy_contract.py:../../shared-utils",  # apps/_shared/tests/proxy_contract.py
        "//apps/_shared/tests/test_proxy_core.py:../../shared-tests",  # apps/_shared/tests/test_proxy_core.py
        "//apps:f_bf41d455bf04",  # apps/images/agent-runtime/Containerfile
        "//apps:f_669b94e241a9",  # apps/images/agent-runtime/todo
        "//apps:f_c1c5fca4637b",  # apps/images/agent-runtime/todo.cfg
        "//apps:f_506832c20903",  # apps/images/assistant/Containerfile
        "//apps:f_5d995f58ce97",  # apps/images/assistant/entrypoint.sh
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_bd79825de10b",  # apps/materia/components/gateway/caddy-apply.sh
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_427c085cadf9",  # apps/ruff.toml
        "//hosts:f_cada0aec947a",  # hosts/BUILD
        "//hosts:f_8d9a3e5111f4",  # hosts/edge/Containerfile
        "//hosts:f_3d4a83735d4d",  # hosts/edge/check.sh
        "//hosts:f_f8c8febb7f38",  # hosts/edge/check/unit-paths.sh
        "//hosts:f_9e9d3199fc79",  # hosts/edge/ignition/edge.bu
        "//hosts:f_3e9bb8d7567e",  # hosts/edge/ignition/edge.json
        "//hosts:f_0d6fb3b6cba1",  # hosts/edge/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf
        "//hosts:f_a0cba390acf0",  # hosts/edge/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_c49e5943252e",  # hosts/edge/rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf
        "//hosts:f_c7fa29bed433",  # hosts/edge/rootfs/usr/lib/systemd/system/firewall-prejoin.service
        "//hosts:f_e3005edd8dbd",  # hosts/edge/rootfs/usr/lib/systemd/system/firewall-public.service
        "//hosts:f_f590a068d9de",  # hosts/edge/rootfs/usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf
        "//hosts:f_b21b153124f8",  # hosts/edge/rootfs/usr/libexec/firewall-bind
        "//hosts:f_124a98e094cb",  # hosts/edge/rootfs/usr/libexec/firewall-prejoin
        "//hosts:f_c01f7f1f1c02",  # hosts/edge/rootfs/usr/libexec/firewall-zones
        "//hosts:f_98ee9fefdbc6",  # hosts/edge/rootfs/usr/libexec/recovery
        "//hosts:f_a568cfe6dacf",  # hosts/edge/rootfs/usr/share/homelab/firewalld/zones/public.xml
        "//hosts:f_2a4a0f47d331",  # hosts/edge/rootfs/usr/share/homelab/firewalld/zones/tailscale.xml
        "//hosts:f_eaead61b10d5",  # hosts/edge/rootfs/usr/share/homelab/recovery.secret
        "//hosts:f_d94c07b25e99",  # hosts/edge/runbook.md
        "//hosts/edge/tests:f_c68735089ed3",  # hosts/edge/tests/BUILD
        "//hosts/edge/tests:f_db04bdf1c9af",  # hosts/edge/tests/edge-boot-counter.bats
        "//hosts/edge/tests:f_08d0bfdf7ee6",  # hosts/edge/tests/edge-bootstrap.bats
        "//hosts/edge/tests:f_619c0ce0e8c0",  # hosts/edge/tests/edge-caddy-apply.bats
        "//hosts/edge/tests:f_9d922e437bf1",  # hosts/edge/tests/edge-health.bats
        "//hosts/edge/tests:f_8eab63b726a3",  # hosts/edge/tests/edge-image.bats
        "//hosts/edge/tests:f_c49b7628abef",  # hosts/edge/tests/edge-triggers.bats
        "//hosts:f_7de4cbd25f49",  # hosts/edge/unit-paths.tsv
        "//hosts:f_011f87695cf8",  # hosts/edge/units/systemd/gateway-update.service
        "//hosts:f_aa9339b00614",  # hosts/edge/units/systemd/gateway-update.timer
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
        "//hosts/laptop/tests:f_a60a565f5d91",  # hosts/laptop/tests/laptop-image.bats
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_2dca1935c432",  # hosts/server/tests/access-guards.bats
        "//hosts/server/tests:f_505acf60a375",  # hosts/server/tests/agent-egress.bats
        "//hosts/server/tests:f_997a17c1a28e",  # hosts/server/tests/agent-pages-migration.bats
        "//hosts/server/tests:f_2d757012828b",  # hosts/server/tests/agent-recovery.bats
        "//hosts/server/tests:f_626c3173be02",  # hosts/server/tests/app-quadlets-agents-lib.bash
        "//hosts/server/tests:f_c2e41f8173e9",  # hosts/server/tests/app-quadlets-agents.bats
        "//hosts/server/tests:f_ae6424d7088c",  # hosts/server/tests/app-quadlets-checks-lib.bash
        "//hosts/server/tests:f_141132817165",  # hosts/server/tests/app-quadlets-collections.bats
        "//hosts/server/tests:f_949e38190607",  # hosts/server/tests/app-quadlets-collectors.bats
        "//hosts/server/tests:f_1dc636749fef",  # hosts/server/tests/app-quadlets-datasets.bats
        "//hosts/server/tests:f_121c23854a40",  # hosts/server/tests/app-quadlets-egress.bats
        "//hosts/server/tests:f_69acbf938cc8",  # hosts/server/tests/app-quadlets-generator.bats
        "//hosts/server/tests:f_aaac139b9958",  # hosts/server/tests/app-quadlets-host.bats
        "//hosts/server/tests:f_ffed5a800547",  # hosts/server/tests/app-quadlets-images-lib.bash
        "//hosts/server/tests:f_4b9a7cd325df",  # hosts/server/tests/app-quadlets-images.bats
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_38ede05e5ac1",  # hosts/server/tests/app-quadlets-list-lib.bash
        "//hosts/server/tests:f_dba56a44e04e",  # hosts/server/tests/app-quadlets-listeners.bats
        "//hosts/server/tests:f_f7c6b121d00d",  # hosts/server/tests/app-quadlets-paths-lib.bash
        "//hosts/server/tests:f_cce690127dc3",  # hosts/server/tests/app-quadlets-readiness.bats
        "//hosts/server/tests:f_762996384531",  # hosts/server/tests/app-quadlets-register-lib.bash
        "//hosts/server/tests:f_4dd5d1d67c24",  # hosts/server/tests/app-quadlets-registry.bats
        "//hosts/server/tests:f_a0a96a6d8b7e",  # hosts/server/tests/app-quadlets-secrets.bats
        "//hosts/server/tests:f_b9d99ea60b48",  # hosts/server/tests/apps-removal.bats
        "//hosts/server/tests:f_67bc8d706995",  # hosts/server/tests/backup-plane-layout.bats
        "//hosts/server/tests:f_7c92d54dcd87",  # hosts/server/tests/boot-grub-snippet.bats
        "//hosts/server/tests:f_6b6e169e6f7e",  # hosts/server/tests/cache-migration.bats
        "//hosts/server/tests:f_36089f5dbec5",  # hosts/server/tests/cache-quota.bats
        "//hosts/server/tests:f_be7e277a8598",  # hosts/server/tests/check.bats
        "//hosts/server/tests:f_bbef91397b07",  # hosts/server/tests/decrypt.bats
        "//hosts/server/tests:f_04114fb410a3",  # hosts/server/tests/github-capture.bats
        "//hosts/server/tests:f_f2132604965c",  # hosts/server/tests/home-state.bats
        "//hosts/server/tests:f_42688452261d",  # hosts/server/tests/ignition-boundary.bats
        "//hosts/server/tests:f_ccf9e01e41db",  # hosts/server/tests/immich-dump.bats
        "//hosts/server/tests:f_9091bd9dea4b",  # hosts/server/tests/immich-media-split.bats
        "//hosts/server/tests:f_3445628f5bcb",  # hosts/server/tests/migration.bats
        "//hosts/server/tests:f_64077b5970c8",  # hosts/server/tests/network-recovery.bats
        "//hosts/server/tests:f_104907db6fea",  # hosts/server/tests/raw-root-migration.bats
        "//hosts/server/tests:f_eed41682adf8",  # hosts/server/tests/resticprofile-profiles.bats
        "//hosts/server/tests:f_000869d4777b",  # hosts/server/tests/selinux-policy.bats
        "//hosts/server/tests:f_2cb133dc8306",  # hosts/server/tests/server-image.bats
        "//hosts/server/tests:f_99cb6349ace0",
        "//hosts/server/tests:f_59709a083000",  # hosts/server/tests/source-watch.bats
        "//hosts/server/tests:state-snapshot-suite",  # hosts/server/tests/state-snapshot.bats
        "//hosts/server/tests:f_a125f04da3f2",  # hosts/server/tests/storage-layout.bats
        "//hosts/server/tests:f_0d0875c98d81",  # hosts/server/tests/syncthing-hostcheck.bats
        "//hosts/server/tests:f_89f42594c6a6",  # hosts/server/tests/tailscale-cli.bats
        "//hosts/server/tests:f_a57c4bcd66e1",  # hosts/server/tests/tailscale-serve-core-routes.bats
        "//hosts/server/tests:f_8f2e7c423fb0",  # hosts/server/tests/tailscale-serve-lib.bash
        "//hosts/server/tests:f_3ebc1d943396",  # hosts/server/tests/tailscale-serve-reconcile.bats
        "//hosts/server/tests:f_c5a25efae077",  # hosts/server/tests/tailscale-serve-status.bats
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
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
        "//hosts/tang/tests:f_71ead3a17cc7",  # hosts/tang/tests/tang-image.bats
        "//infra:f_99500502ab25",  # infra/BUILD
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
        "//infra:f_5073e0ee15a1",  # infra/scripts/access-bootstrap.sh
        "//infra:f_aaabeca36a45",  # infra/scripts/agent-runtime-drill.sh
        "//infra:f_24130a392908",  # infra/scripts/assistant-proof.sh
        "//infra:f_08c50d449fbc",  # infra/scripts/boot-counter-install.sh
        "//infra:f_a771bd624238",  # infra/scripts/boot-inputs.sh
        "//infra:f_ef0cd7d9a925",  # infra/scripts/build-image.sh
        "//infra:f_ecbaf882e84e",  # infra/scripts/check/action-pins.sh
        "//infra:f_30211a75f956",  # infra/scripts/check/app-images.sh
        "//infra:f_9e1c54e97daa",  # infra/scripts/check/ci-owner-guard.sh
        "//infra:f_a097683d7476",  # infra/scripts/check/codeowners.sh
        "//infra:f_0af489cf2d61",  # infra/scripts/check/conventions.sh
        "//infra:f_7b6899763ece",  # infra/scripts/check/doc-refs.py
        "//infra:f_2f1d35ddc67d",  # infra/scripts/check/lib-drift.sh
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_8787d3e33d38",  # infra/scripts/check/names.sh
        "//infra:f_f2b4a4981892",  # infra/scripts/check/names.shadow
        "//infra:f_4bad7cbc630d",  # infra/scripts/check/notify.sh
        "//infra:f_424fc9e10aab",  # infra/scripts/check/orphans.py
        "//infra:f_e10e6ceb1b5d",  # infra/scripts/check/plane-graph.sh
        "//infra:f_5816da02bb35",  # infra/scripts/check/pr-secret-boundary.sh
        "//infra:f_ad3df7d3be26",  # infra/scripts/check/publish-inputs.sh
        "//infra:f_05991260ed14",  # infra/scripts/check/publish-scope.sh
        "//infra:f_13f714c2264e",  # infra/scripts/check/reboot-replay.sh
        "//infra:f_72a79e4faafa",  # infra/scripts/check/sops-drift.sh
        "//infra:f_75589ad04ab4",  # infra/scripts/check/tofu-providers.py
        "//infra:f_108642ea77be",  # infra/scripts/classify-push.sh
        "//infra:f_281a52430d81",  # infra/scripts/cloudflare-derive.sh
        "//infra:f_f169eef86687",  # infra/scripts/deploy-page.sh
        "//infra:f_9588108f6843",  # infra/scripts/edge-bootstrap.sh
        "//infra:f_9f569f3ca2a6",  # infra/scripts/install-ci-tools.sh
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_e3b40a7a881d",  # infra/scripts/materia-vault.py
        "//infra:f_fd4bc9e2638b",  # infra/scripts/notify-sync.sh
        "//infra:f_3e38b00ff08f",  # infra/scripts/operator-access.sh
        "//infra:f_3bd064a0ad27",  # infra/scripts/publish-plan.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//infra:f_e0c5972a3a27",  # infra/scripts/reboot-report.sh
        "//infra:f_98e98067e8ba",  # infra/scripts/refresh-pins.sh
        "//infra:f_e71c3dc7045f",  # infra/scripts/remote-pants.sh
        "//infra:f_3f9fbba595cf",  # infra/scripts/render-ignition.sh
        "//infra:f_135cf20cd95d",  # infra/scripts/secrets-bundle.py
        "//infra:f_eccfb44cd0d6",  # infra/scripts/secrets-bundles.json
        "//infra:f_71044a42b408",  # infra/scripts/secrets-check.py
        "//infra:f_80f20d96fc46",  # infra/scripts/secrets-index.py
        "//infra:f_7e9aa4b3d861",  # infra/scripts/secrets-operator.sh
        "//infra:f_0d5bc82eb234",  # infra/scripts/sops-policy.py
        "//infra:f_c2a6ba5d31ed",  # infra/scripts/sysext-update.sh
        "//infra:f_434530e85059",  # infra/scripts/tests/agent-drill.bats
        "//infra:f_c8dff11b8775",  # infra/scripts/tests/boot-inputs.bats
        "//infra:f_c709a2d77fa8",  # infra/scripts/tests/bundles.bats
        "//infra:f_b41fba81b1df",  # infra/scripts/tests/check.bats
        "//infra:f_47420671eb26",  # infra/scripts/tests/ci-guard.bats
        "//infra:f_a4abbf3f87dd",  # infra/scripts/tests/classify-push.bats
        "//infra:f_ccd507427993",  # infra/scripts/tests/cloudflare-derive.bats
        "//infra:f_3e91372dd00b",  # infra/scripts/tests/materia-vault.bats
        "//infra:f_41f407e16e45",  # infra/scripts/tests/names.bats
        "//infra:f_d03cbe77d9d4",  # infra/scripts/tests/notify-sync.bats
        "//infra:f_3c8734fd9523",  # infra/scripts/tests/notify.bats
        "//infra:f_3d2a8d9327e2",  # infra/scripts/tests/operator-access.bats
        "//infra:f_50ae3cc6dc14",  # infra/scripts/tests/page.bats
        "//infra:f_219405bec959",  # infra/scripts/tests/pants-ownership.bats
        "//infra:f_94f2b7958ff6",  # infra/scripts/tests/policy.bats
        "//infra:f_abf891d1f684",  # infra/scripts/tests/publish-scope.bats
        "//infra:f_aa156105974c",  # infra/scripts/tests/publish-workflows.bats
        "//infra:f_874759499653",  # infra/scripts/tests/reboot-replay.bats
        "//infra:f_516bb9b3ea05",  # infra/scripts/tests/reboot-report.bats
        "//infra:f_aa1d1494cd3b",  # infra/scripts/tests/remote-pants.bats
        "//infra:f_05b92fcef7ea",  # infra/scripts/tests/rotate.bats
        "//infra:f_6eed2cd50417",  # infra/scripts/tests/sops-drift.bats
        "//infra:f_4576d0851fd7",  # infra/scripts/tests/sysext-update.bats
        "//infra:f_c46a1a073add",  # infra/scripts/tests/update-restart.bats
        "//infra:f_410c49f4aeca",  # infra/scripts/tofu-cloudflare.sh
        "//infra:f_7b611b7b42be",  # infra/scripts/update-restart.sh
        "//infra:f_9667dbed8ea4",  # infra/scripts/verify-caa.sh
        "//infra:f_e9b3699aaf99",  # infra/scripts/verify-fleet.sh
        "//infra:f_f94fc239d278",  # infra/scripts/verify-image.sh
        "//tests:f_ecfd6f202cca",  # tests/BUILD
        "//tests:f_ff8692a92380",  # tests/fixtures/cosign.pub
        "//:f_af8693669c13",  # tests/fixtures/imap/BUILD
        "//tests/fixtures/imap/corpus.json:imap-corpus",  # tests/fixtures/imap/corpus.json
        "//tests:f_fca1f18d39c9",  # tests/fixtures/reboot-replay.tsv
        "//tests:f_0585d696bbb5",  # tests/gate.bats
        "//tests:f_1b9e9b6b50f0",  # tests/gate.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//tests:f_fa22b0c3a301",  # tests/helpers-git.bash
        "//tests:f_cd78d32d74e5",  # tests/helpers-podman.bash
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//tests:f_348d4f7b3f81",  # tests/skips.bats
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# tofu-fmt: infra/tofu/tests/tofu-fmt.bats
test_shell_command(
    name="bats-tofu-fmt",
    command="tests/bats-target.sh infra/tofu/tests/tofu-fmt.bats",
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
        "//infra:f_9ec905096561",  # infra/tofu/tests/tofu-fmt.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_fe5bbc3efce3",  # infra/tofu/.terraform.lock.hcl
        "//infra:f_315ca24f4106",  # infra/tofu/README.md
        "//infra:f_d560272cffca",  # infra/tofu/backend.tf
        "//infra:f_5ef9e46be39d",  # infra/tofu/cluster.tf
        "//infra:f_15a0cffe7ccf",  # infra/tofu/dns.tf
        "//infra:f_0a5608ac34dd",  # infra/tofu/estate.tf
        "//infra:f_82ace2f93f16",  # infra/tofu/mail.tf
        "//infra:f_da5ed7b31c0e",  # infra/tofu/main.tf
        "//infra:f_b1e4185ccb65",  # infra/tofu/rate-limit.tf
        "//infra:f_ef86b1d73c84",  # infra/tofu/tailscale.tf
        "//infra:f_c7d1a3ba42b6",  # infra/tofu/terraform.tfvars
        "//infra:f_1ba7a9c94a82",  # infra/tofu/tests/check.bats
        "//infra:f_ba6e4b27cec9",  # infra/tofu/variables.tf
        "//infra:f_877b8d6ae17c",  # infra/tofu/versions.tf
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# actionlint: infra/tests/actionlint.bats
test_shell_command(
    name="bats-actionlint",
    command="tests/bats-target.sh infra/tests/actionlint.bats",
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
        "//infra:f_0a72667013bf",  # infra/tests/actionlint.bats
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
        "//:f_78888e4485f5",  # .github/actions/install-ci-tools/action.yml
        "//:f_4f5abc207083",  # .github/actions/sign-image/action.yml
        "//:f_0d9c114aed30",  # .github/workflows/bar-controller.yml
        "//:f_899ce9c202bf",  # .github/workflows/ci.yml
        "//:f_ba8b096ea8da",  # .github/workflows/classify-push.yml
        "//:f_0d24233206fb",  # .github/workflows/nightly.yml
        "//:f_7b571549897b",  # .github/workflows/pins-watch-laptop.yml
        "//:f_e6a916948e42",  # .github/workflows/publish-bootc.yml
        "//:f_09ac6db8997d",  # .github/workflows/publish-edge-image.yml
        "//:f_9b7985dfd894",  # .github/workflows/publish-image.yml
        "//:f_dd98a2f2cf17",  # .github/workflows/publish-images.yml
        "//:f_662d69c287d6",  # .github/workflows/publish-laptop-image.yml
        "//:f_61980030f4fb",  # .github/workflows/publish-laptop-sysext.yml
        "//:f_4c2352a1f616",  # .github/workflows/publish-server-image.yml
        "//:f_e2f34fdeee94",  # .github/workflows/publish-sysext.yml
        "//:f_bca123bf01bb",  # .github/workflows/publish-tang-image.yml
        "//:f_c8e258a80483",  # .github/workflows/reboot-report.yml
        "//:f_5cce618bf0cd",  # .github/workflows/tofu-apply.yml
        "//:f_1079f9d98c9e",  # .github/workflows/tofu-drift.yml
        "//:f_3056d5af3b10",  # .github/workflows/tofu-plan-pr.yml
        "//:f_85f0b39a96d3",  # .github/workflows/user.yml
        "//:f_7d28aba57162",  # .github/workflows/verify-fleet.yml
        "//infra:f_99500502ab25",  # infra/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# tofu/check: infra/tofu/tests/check.bats
test_shell_command(
    name="bats-tofu-check",
    command="tests/bats-target.sh infra/tofu/tests/check.bats",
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
        "//infra:f_1ba7a9c94a82",  # infra/tofu/tests/check.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_75589ad04ab4",  # infra/scripts/check/tofu-providers.py
        "//infra:f_fe5bbc3efce3",  # infra/tofu/.terraform.lock.hcl
        "//infra:f_315ca24f4106",  # infra/tofu/README.md
        "//infra:f_d560272cffca",  # infra/tofu/backend.tf
        "//infra:f_5ef9e46be39d",  # infra/tofu/cluster.tf
        "//infra:f_15a0cffe7ccf",  # infra/tofu/dns.tf
        "//infra:f_0a5608ac34dd",  # infra/tofu/estate.tf
        "//infra:f_82ace2f93f16",  # infra/tofu/mail.tf
        "//infra:f_da5ed7b31c0e",  # infra/tofu/main.tf
        "//infra:f_b1e4185ccb65",  # infra/tofu/rate-limit.tf
        "//infra:f_ef86b1d73c84",  # infra/tofu/tailscale.tf
        "//infra:f_c7d1a3ba42b6",  # infra/tofu/terraform.tfvars
        "//infra:f_9ec905096561",  # infra/tofu/tests/tofu-fmt.bats
        "//infra:f_ba6e4b27cec9",  # infra/tofu/variables.tf
        "//infra:f_877b8d6ae17c",  # infra/tofu/versions.tf
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# pants-ownership: infra/scripts/tests/pants-ownership.bats
test_shell_command(
    name="bats-pants-ownership",
    command="tests/bats-target.sh infra/scripts/tests/pants-ownership.bats",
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
        "//infra:f_219405bec959",  # infra/scripts/tests/pants-ownership.bats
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
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# fleet/names: infra/scripts/tests/names.bats
test_shell_command(
    name="bats-fleet-names",
    command="tests/bats-target.sh infra/scripts/tests/names.bats",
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
        "//infra:f_41f407e16e45",  # infra/scripts/tests/names.bats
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
        "//docs:f_cc6ebf955975",  # docs/conventions.md
        "//hosts:f_8d9a3e5111f4",  # hosts/edge/Containerfile
        "//hosts:f_c49e5943252e",  # hosts/edge/rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf
        "//hosts:f_c7fa29bed433",  # hosts/edge/rootfs/usr/lib/systemd/system/firewall-prejoin.service
        "//hosts:f_e3005edd8dbd",  # hosts/edge/rootfs/usr/lib/systemd/system/firewall-public.service
        "//hosts:f_f590a068d9de",  # hosts/edge/rootfs/usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf
        "//hosts:f_011f87695cf8",  # hosts/edge/units/systemd/gateway-update.service
        "//hosts:f_aa9339b00614",  # hosts/edge/units/systemd/gateway-update.timer
        "//hosts:f_0679a1c00d2c",  # hosts/laptop/Containerfile
        "//hosts:f_5b262fc14940",  # hosts/laptop/rootfs/usr/lib/systemd/system/dp-edid-reprobe.service
        "//hosts:f_6d586530969d",  # hosts/laptop/rootfs/usr/lib/systemd/system/greetd.service.d/10-dp-edid-reprobe.conf
        "//hosts:f_0e50436d651b",  # hosts/laptop/rootfs/usr/lib/systemd/system/nym-vpnd.service
        "//hosts:f_d65841db6cc9",  # hosts/laptop/rootfs/usr/lib/systemd/system/plymouth-quit.service.d/10-retain-splash.conf
        "//hosts:f_7f6804516300",  # hosts/laptop/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf
        "//hosts:f_39ece3ec09dc",  # hosts/laptop/rootfs/usr/lib/systemd/system/tailscale-operator.service
        "//hosts:f_1a00051cf128",  # hosts/laptop/rootfs/usr/lib/systemd/user/bootc-update-reminder.service
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//hosts:f_561484240150",  # hosts/tang/Containerfile
        "//hosts:f_9d37ca7515d1",  # hosts/tang/rootfs/usr/lib/systemd/system/tailscaled.service
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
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
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_8787d3e33d38",  # infra/scripts/check/names.sh
        "//infra:f_f2b4a4981892",  # infra/scripts/check/names.shadow
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# fleet/check: infra/scripts/tests/check.bats
test_shell_command(
    name="bats-fleet-check",
    command="tests/bats-target.sh infra/scripts/tests/check.bats",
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
        "//infra:f_b41fba81b1df",  # infra/scripts/tests/check.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_9667dbed8ea4",  # infra/scripts/verify-caa.sh
        "//infra:f_e9b3699aaf99",  # infra/scripts/verify-fleet.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# finance/publish: infra/lib/python/data_plane/tests/finance-publish.bats
test_shell_command(
    name="bats-finance-publish",
    command="tests/bats-target.sh infra/lib/python/data_plane/tests/finance-publish.bats",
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
        "//infra:f_0da543ada27a",  # infra/lib/python/data_plane/tests/finance-publish.bats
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
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra/lib/python/data_plane/collectors/raw/cli.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/cli.py
        "//infra/lib/python/data_plane/collectors/raw/finance.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/finance.py
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# mail/publish: infra/lib/python/data_plane/tests/mail-publish.bats
test_shell_command(
    name="bats-mail-publish",
    command="tests/bats-target.sh infra/lib/python/data_plane/tests/mail-publish.bats",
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
        "//infra:f_7dd8b8546624",  # infra/lib/python/data_plane/tests/mail-publish.bats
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
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//infra:f_99500502ab25",  # infra/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# stream/imap: infra/lib/python/data_plane/tests/stream-imap.bats
test_shell_command(
    name="bats-stream-imap",
    command="tests/bats-target.sh infra/lib/python/data_plane/tests/stream-imap.bats",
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
        "//infra:f_ea0393e84c2a",  # infra/lib/python/data_plane/tests/stream-imap.bats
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
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra/lib/python/data_plane/collectors/stream/__init__.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/__init__.py
        "//infra/lib/python/data_plane/collectors/stream/__main__.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/__main__.py
        "//infra/lib/python/data_plane/collectors/stream/imap.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap.py
        "//infra/lib/python/data_plane/collectors/stream/imap_collect.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap_collect.py
        "//infra/lib/python/data_plane/collectors/stream/imap_daemon.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap_daemon.py
        "//infra/lib/python/data_plane/collectors/stream/imap_wire.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap_wire.py
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# python/raw-collectors: infra/lib/python/data_plane/tests/python-raw-collectors.bats
test_shell_command(
    name="bats-python-raw-collectors",
    command="tests/bats-target.sh infra/lib/python/data_plane/tests/python-raw-collectors.bats",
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
        "//infra:f_93190c6ef281",  # infra/lib/python/data_plane/tests/python-raw-collectors.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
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
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/lib-drift: infra/lib/tests/lib-drift.bats
test_shell_command(
    name="bats-image-lib-drift",
    command="tests/bats-target.sh infra/lib/tests/lib-drift.bats",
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
        "//infra:f_334fdcb7d0ac",  # infra/lib/tests/lib-drift.bats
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
        "//:f_09ac6db8997d",  # .github/workflows/publish-edge-image.yml
        "//:f_9b7985dfd894",  # .github/workflows/publish-image.yml
        "//:f_dd98a2f2cf17",  # .github/workflows/publish-images.yml
        "//:f_662d69c287d6",  # .github/workflows/publish-laptop-image.yml
        "//:f_4c2352a1f616",  # .github/workflows/publish-server-image.yml
        "//:f_bca123bf01bb",  # .github/workflows/publish-tang-image.yml
        "//:f_8ec9a00bfd09",  # README.md
        "//hosts:f_8d9a3e5111f4",  # hosts/edge/Containerfile
        "//hosts:f_3d4a83735d4d",  # hosts/edge/check.sh
        "//hosts:f_f8c8febb7f38",  # hosts/edge/check/unit-paths.sh
        "//hosts:f_0d6fb3b6cba1",  # hosts/edge/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf
        "//hosts:f_a0cba390acf0",  # hosts/edge/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0679a1c00d2c",  # hosts/laptop/Containerfile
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
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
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
        "//infra:f_99500502ab25",  # infra/BUILD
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
        "//infra:f_0676854a03b7",  # infra/lib/greenboot/required.d/10-health.sh
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_d4d3379a9f7b",  # infra/lib/sudoers/10-human-gate
        "//infra:f_5b1ca2b909a6",  # infra/lib/sudoers/11-agent-socket
        "//infra:f_1c5f825d155a",  # infra/lib/sudoers/20-sops-env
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
        "//infra:f_2f1d35ddc67d",  # infra/scripts/check/lib-drift.sh
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_e10e6ceb1b5d",  # infra/scripts/check/plane-graph.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//infra:f_3f9fbba595cf",  # infra/scripts/render-ignition.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/publish-workflows: infra/scripts/tests/publish-workflows.bats
test_shell_command(
    name="bats-image-publish-workflows",
    command="tests/bats-target.sh infra/scripts/tests/publish-workflows.bats",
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
        "//infra:f_aa156105974c",  # infra/scripts/tests/publish-workflows.bats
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
        "//:f_e6a916948e42",  # .github/workflows/publish-bootc.yml
        "//:f_09ac6db8997d",  # .github/workflows/publish-edge-image.yml
        "//:f_9b7985dfd894",  # .github/workflows/publish-image.yml
        "//:f_dd98a2f2cf17",  # .github/workflows/publish-images.yml
        "//:f_662d69c287d6",  # .github/workflows/publish-laptop-image.yml
        "//:f_4c2352a1f616",  # .github/workflows/publish-server-image.yml
        "//:f_bca123bf01bb",  # .github/workflows/publish-tang-image.yml
        "//apps/_shared/proxy_core.py:../shared",  # apps/_shared/proxy_core.py
        "//apps/_shared/tests/__init__.py:../../shared-utils",  # apps/_shared/tests/__init__.py
        "//apps/_shared/tests/proxy_contract.py:../../shared-utils",  # apps/_shared/tests/proxy_contract.py
        "//apps/_shared/tests/test_proxy_core.py:../../shared-tests",  # apps/_shared/tests/test_proxy_core.py
        "//apps:f_5f80b7fdd095",  # apps/agent_egress/image/Containerfile
        "//apps:f_d06d83a0aa72",  # apps/agent_egress/image/requirements.lock
        "//apps:f_ef9baffafb2c",  # apps/agent_media/image/Containerfile
        "//apps:f_bf41d455bf04",  # apps/images/agent-runtime/Containerfile
        "//apps:f_669b94e241a9",  # apps/images/agent-runtime/todo
        "//apps:f_c1c5fca4637b",  # apps/images/agent-runtime/todo.cfg
        "//apps:f_506832c20903",  # apps/images/assistant/Containerfile
        "//apps:f_5d995f58ce97",  # apps/images/assistant/entrypoint.sh
        "//apps:f_ef141625ab8b",  # apps/tinyfish_proxy/image/Containerfile
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_30211a75f956",  # infra/scripts/check/app-images.sh
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_ad3df7d3be26",  # infra/scripts/check/publish-inputs.sh
        "//infra:f_3bd064a0ad27",  # infra/scripts/publish-plan.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/sops-drift: infra/scripts/tests/sops-drift.bats
test_shell_command(
    name="bats-image-sops-drift",
    command="tests/bats-target.sh infra/scripts/tests/sops-drift.bats",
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
        "//infra:f_6eed2cd50417",  # infra/scripts/tests/sops-drift.bats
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
        "//:f_2e55944d2d4f",  # .sops.yaml
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_72a79e4faafa",  # infra/scripts/check/sops-drift.sh
        "//infra:f_0d5bc82eb234",  # infra/scripts/sops-policy.py
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# deploy/page: infra/scripts/tests/page.bats
test_shell_command(
    name="bats-deploy-page",
    command="tests/bats-target.sh infra/scripts/tests/page.bats",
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
        "//infra:f_50ae3cc6dc14",  # infra/scripts/tests/page.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_f169eef86687",  # infra/scripts/deploy-page.sh
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# deploy/notify: infra/scripts/tests/notify.bats
test_shell_command(
    name="bats-deploy-notify",
    command="tests/bats-target.sh infra/scripts/tests/notify.bats",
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
        "//infra:f_3c8734fd9523",  # infra/scripts/tests/notify.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/plane-render: infra/lib/tests/plane-render.bats
test_shell_command(
    name="bats-image-plane-render",
    command="tests/bats-target.sh infra/lib/tests/plane-render.bats",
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
        "//infra:f_54004c1d5167",  # infra/lib/tests/plane-render.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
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
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/plane-graph: infra/lib/tests/plane-graph.bats
test_shell_command(
    name="bats-image-plane-graph",
    command="tests/bats-target.sh infra/lib/tests/plane-graph.bats",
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
        "//infra:f_733809b7f623",  # infra/lib/tests/plane-graph.bats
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
        "//hosts:f_8d9a3e5111f4",  # hosts/edge/Containerfile
        "//hosts:f_d94c07b25e99",  # hosts/edge/runbook.md
        "//hosts:f_7de4cbd25f49",  # hosts/edge/unit-paths.tsv
        "//hosts:f_0679a1c00d2c",  # hosts/laptop/Containerfile
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_561484240150",  # hosts/tang/Containerfile
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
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
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_e10e6ceb1b5d",  # infra/scripts/check/plane-graph.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/tsv: infra/lib/shell/tests/tsv.bats
test_shell_command(
    name="bats-core-tsv",
    command="tests/bats-target.sh infra/lib/shell/tests/tsv.bats",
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
        "//infra:f_75536e773c25",  # infra/lib/shell/tests/tsv.bats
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
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_ec026ec8f4d2",  # infra/lib/sysext/check-boundary.sh
        "//infra:f_41a2db01ae35",  # infra/lib/sysext/stage.sh
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_4bad7cbc630d",  # infra/scripts/check/notify.sh
        "//infra:f_05991260ed14",  # infra/scripts/check/publish-scope.sh
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_fd4bc9e2638b",  # infra/scripts/notify-sync.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//infra:f_c2a6ba5d31ed",  # infra/scripts/sysext-update.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/payload: infra/lib/shell/tests/payload.bats
test_shell_command(
    name="bats-core-payload",
    command="tests/bats-target.sh infra/lib/shell/tests/payload.bats",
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
        "//infra:f_9feaa8df3450",  # infra/lib/shell/tests/payload.bats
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
        "//infra:f_99500502ab25",  # infra/BUILD
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

files(
    name="f_f6d6e1b9cbc4",
    sources=["scripts/check/pants-target-policy.py"],
)
