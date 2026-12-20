"""Invariants of the laptop sysext publish workflow and recipe wiring."""

from __future__ import annotations

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
UNIT = REPO / "units" / "hosts" / "laptop"
SYSEXT = UNIT / "state" / "sysext"
WORKFLOWS = REPO / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "publish-sysext.yml"
CALLER = WORKFLOWS / "publish-laptop-sysext.yml"
CONTAINERFILE = UNIT / "image" / "Containerfile"

RECIPE_SCRIPTS = (
    "build.sh",
    "check-boundary.sh",
    "label.sh",
    "onepassword-payload.sh",
    "payload-inputs.sh",
    "rpm-payload.sh",
    "stage.sh",
    "terra-pair.sh",
    "zen-payload.sh",
    "zellij-payload.sh",
)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_sysext_recipe_scripts_are_executable() -> None:
    for name in RECIPE_SCRIPTS:
        path = SYSEXT / name
        assert path.is_file(), name
        assert os.access(path, os.X_OK), name


def test_laptop_workflow_publishes_manifest_never_named_tree() -> None:
    workflow = _text(WORKFLOW)

    for needle in (
        "workflow_call:",
        "host:",
        "options: [laptop]",
        "laptop) ;;",
        "units/hosts/$HOST/state/sysext/payload.tsv",
        '"units/hosts/$HOST/state/sysext/stage.sh" --host "$HOST"',
        '"units/hosts/$HOST/state/sysext/check-boundary.sh"',
        "units/hosts/laptop/runbook.md, Stage the sysext verity key",
    ):
        assert needle in workflow, needle
    assert "inputs.source" not in workflow
    for name in (
        "build.sh",
        "check-boundary.sh",
        "onepassword-payload.sh",
        "payload-inputs.sh",
        "stage.sh",
        "terra-pair.sh",
        "zen-payload.sh",
        "zellij-payload.sh",
    ):
        assert f"units/hosts/$HOST/state/sysext/{name}" in workflow, name


def test_publish_job_holds_verity_key_and_writes_release() -> None:
    workflow = _text(WORKFLOW)

    for needle in (
        "environment: server-image",
        "SYSEXT_VERITY_KEY",
        "SYSEXT_VERITY_CERT",
        "contents: write",
        'sudo "units/hosts/$HOST/state/sysext/build.sh" --host "$HOST"',
        "gh release upload",
        "erofs-utils",
    ):
        assert needle in workflow, needle


def test_publish_job_labels_from_target_policy() -> None:
    workflow = _text(WORKFLOW)

    for needle in (
        "fedora-bootc:45",
        "/etc/selinux/targeted/contexts/files/file_contexts",
        '--file-contexts "$policy/file_contexts"',
        'sudo "units/hosts/$HOST/state/sysext/build.sh"',
        "selinux-utils attr",
    ):
        assert needle in workflow, needle


def test_workflow_never_runs_on_pull_request() -> None:
    assert "pull_request" not in _text(WORKFLOW)


def test_trigger_is_laptop_caller_not_shared_definition() -> None:
    workflow = _text(WORKFLOW)
    caller = _text(CALLER)

    assert "workflow_call:" in workflow
    assert "\n  push:" not in workflow
    assert CALLER.stat().st_size > 0
    for needle in (
        "host: laptop",
        "uses: ./.github/workflows/publish-sysext.yml",
        "uses: ./.github/workflows/classify-push.yml",
        "artifact: sysext",
    ):
        assert needle in caller, needle


def test_laptop_is_the_only_host_with_a_payload_caller() -> None:
    for host in ("server", "edge", "tang"):
        assert not (WORKFLOWS / f"publish-{host}-sysext.yml").exists()
        assert not (REPO / "units" / "hosts" / host / "state" / "sysext" / "payload.tsv").exists()
    assert (SYSEXT / "payload.tsv").stat().st_size > 0


def test_recipe_runs_sysext_ddi_mode_and_stages_release_file() -> None:
    recipe = _text(SYSEXT / "build.sh")

    for needle in (
        "--make-ddi=sysext",
        "extension-release.d/extension-release.$host",
        "SYSEXT_ID",
    ):
        assert needle in recipe, needle


def test_recipe_derives_release_from_payload_release_image() -> None:
    recipe = _text(SYSEXT / "build.sh")
    workflow = _text(WORKFLOW)

    assert "--release-image" in recipe
    assert "release_version=${release_name##*:}" in recipe
    for path in (REPO / "units/platform/state/hosts.d").rglob("*"):
        if path.is_file():
            assert "SYSEXT_VERSION_ID" not in path.read_text(encoding="utf-8", errors="ignore")
    assert '--release-image "$RELEASE"' in workflow
    bootc = _text(WORKFLOWS / "publish-bootc.yml")
    assert "baseline.sh" not in bootc


def test_laptop_image_trusts_certificate_publish_signs_with() -> None:
    laptop = _text(CONTAINERFILE)
    server = _text(REPO / "units/hosts/server/image/Containerfile")
    cert = _text(REPO / "units/platform/state/containers/sysext-verity.pem")

    assert (
        "units/platform/state/containers/sysext-verity.pem /usr/lib/verity.d/homelab-sysext.crt"
        in laptop
    )
    assert "sysext-verity.pem" not in server
    assert "BEGIN CERTIFICATE" in cert


def test_publish_resolves_pair_and_builds_nothing_when_unchanged() -> None:
    workflow = _text(WORKFLOW)

    for needle in (
        "hashFiles(format('units/hosts/{0}/state/sysext/packages.txt', inputs.host))",
        "units/hosts/$HOST/state/sysext/terra-pair.sh",
        'gh release download "sysext-$HOST-latest" --pattern "$HOST.nevra"',
        "cmp -s",
        "changed=false",
        "printf ' inputs=%s",
        '"units/hosts/$HOST/state/sysext/payload-inputs.sh" --host "$HOST"',
        "needs.validate.outputs.changed != 'false'",
        "!inputs.dry_run",
        "github.ref == 'refs/heads/main'",
    ):
        assert needle in workflow, needle


def test_pair_is_extracted_into_payload_and_rows_layer_over_it() -> None:
    terra = _text(SYSEXT / "terra-pair.sh")
    stage = _text(SYSEXT / "stage.sh")

    assert "units/hosts/laptop/state/sysext/rpm-payload.sh" in terra
    assert "--payload" in terra
    assert "rpmkeys --checksig" in terra
    assert 'cp -a -- "$work/extract/$name/opt/." "$payload/opt/"' in terra
    assert 'cmp -s -- "$path" "$out$dest"' in stage


def test_noarch_payloads_resolve_alongside_host_architecture() -> None:
    terra = _text(SYSEXT / "terra-pair.sh")
    containerfile = _text(CONTAINERFILE)

    assert 'download --arch "$arch" --arch noarch' in terra
    assert "*.noarch" in terra
    assert 'download --arch="$(uname -m)" --arch=noarch' in containerfile


def test_fedora_signed_payloads_import_release_key_before_checksig() -> None:
    terra = _text(SYSEXT / "terra-pair.sh")

    assert "RPM-GPG-KEY-fedora-$releasever-$(uname -m)" in terra
    assert 'rpm --import "$fedora_key"' in terra


def test_publish_proves_pair_against_image_host_runs() -> None:
    workflow = _text(WORKFLOW)

    for needle in (
        '"$rootfs/usr/bin/ldd" "$file"',
        '"docker://$IMAGE_REPO:latest"',
        'roots=("$payload/usr")',
        'roots+=("$payload/opt")',
        'find "${roots[@]}" -type f -perm -u+x -print0',
    ):
        assert needle in workflow, needle


def test_recipe_names_architecture_it_built_for() -> None:
    recipe = _text(SYSEXT / "build.sh")

    assert "ARCHITECTURE=%s" in recipe
    assert "x86_64) architecture=x86-64" in recipe
    assert "aarch64) architecture=arm64" in recipe


def test_laptop_caller_owns_cadence_and_noop_dispatch() -> None:
    caller = _text(CALLER)

    for needle in (
        "schedule:",
        'cron: "30 0,6,12,18 * * *"',
        "dry_run:",
        "dry_run: ${{ inputs.dry_run || false }}",
    ):
        assert needle in caller, needle


def test_publish_stages_laptop_pinned_zellij_into_payload() -> None:
    workflow = _text(WORKFLOW)

    assert "hashFiles(format('units/hosts/{0}/state/sysext/zellij.env', inputs.host))" in workflow
    assert "units/hosts/$HOST/state/sysext/zellij-payload.sh" in workflow
    assert '--config "units/hosts/$HOST/state/sysext/zellij.env"' in workflow
    assert (SYSEXT / "zellij.env").stat().st_size > 0
    assert not (REPO / "units/hosts/server/state/sysext/zellij.env").exists()


def test_publish_stages_pinned_onepassword_rpm_into_payload() -> None:
    workflow = _text(WORKFLOW)

    for needle in (
        "hashFiles(format('units/hosts/{0}/state/sysext/1password.env', inputs.host))",
        "units/hosts/$HOST/state/sysext/onepassword-payload.sh",
        '--config "/repo/units/hosts/$HOST/state/sysext/1password.env"',
        "groupadd --gid 1500 onepassword",
        "groupadd --gid 1501 onepassword-mcp",
        'chrome-sandbox")" = 4755',
    ):
        assert needle in workflow, needle
    assert (SYSEXT / "1password.env").stat().st_size > 0


def test_publish_stages_zen_before_library_proof() -> None:
    workflow = _text(WORKFLOW)
    lines = workflow.splitlines()

    assert "hashFiles(format('units/hosts/{0}/state/sysext/zen.env', inputs.host))" in workflow
    assert "units/hosts/$HOST/state/sysext/zen-payload.sh" in workflow
    assert '--config "units/hosts/$HOST/state/sysext/zen.env"' in workflow
    assert (SYSEXT / "zen.env").stat().st_size > 0
    zen_line = next(index for index, line in enumerate(lines) if "zen-payload.sh" in line)
    ldd_line = next(index for index, line in enumerate(lines) if 'roots=("$payload/usr")' in line)
    assert zen_line < ldd_line


def test_library_proof_reads_host_image_without_importing_it() -> None:
    workflow = _text(WORKFLOW)
    start = workflow.index(
        "      - name: prove the payload's libraries resolve inside the host image's rootfs"
    )
    end = workflow.index("      - name: take the target policy", start)
    section = workflow[start:end]

    assert 'skopeo copy --retry-times 2 "docker://$IMAGE_REPO:latest"' in section
    assert '"$rootfs/usr/sbin/ldconfig" -r "$rootfs"' in section
    assert "docker pull -q" not in section
    assert "docker run" not in section


def test_browser_mounts_font_directory_server_image_installs() -> None:
    quadlet = _text(REPO / "units/materia/state/components/agent/browser.container")
    volumes = [line for line in quadlet.splitlines() if line.startswith("Volume=/usr/share/")]

    assert volumes == [
        "Volume=/usr/share/fonts/google-noto-sans-cjk-vf-fonts:"
        "/usr/share/fonts/google-noto-sans-cjk-vf-fonts:ro"
    ]
    assert "google-noto-sans-cjk-vf-fonts" in _text(REPO / "units/hosts/server/image/Containerfile")
