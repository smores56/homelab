"""Static invariants of the publish workflows and their shared action."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"
WF = REPO / ".github" / "workflows"

REUSABLE = WF / "publish-image.yml"
MATRIX = WF / "publish-images.yml"
PYTHON_BASE = WF / "publish-python-base.yml"
BOOTC = WF / "publish-bootc.yml"
CALLERS = [
    WF / "publish-server-image.yml",
    WF / "publish-edge-image.yml",
    WF / "publish-laptop-image.yml",
    WF / "publish-tang-image.yml",
]


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def contains(needle: str, path: Path) -> None:
    assert needle in text(path), f"missing {needle!r} in {path}"


def run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", *args],
        cwd=REPO,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def interpolated_runs(paths: list[Path]) -> str:
    """Find `${{ ... }}` expressions inside workflow run scripts."""

    findings: list[str] = []
    for path in paths:
        inrun = False
        runbase = -1
        for number, line in enumerate(text(path).splitlines(), start=1):
            if inrun:
                if not line.strip():
                    continue
                indent = len(line) - len(line.lstrip())
                if indent > runbase:
                    if "${{" in line:
                        findings.append(f"{path.name}:{number}: {line}")
                    continue
                inrun = False
            match = re.match(r"^\s*(?:-\s+)?run:", line)
            if match is None:
                continue
            rest = line[line.index("run:") + 4 :]
            if re.match(r"^\s*[|>]", rest):
                runbase = line.index("run:")
                inrun = True
                continue
            if "${{" in rest:
                findings.append(f"{path.name}:{number}: {line}")
    return "\n".join(findings)


def test_scanner_detects_expression_inside_run_block(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yml"
    bad.write_text(
        "jobs:\n"
        "  publish:\n"
        "    steps:\n"
        "      - name: build\n"
        "        run: |\n"
        '          image="ghcr.io/smores56/homelab/${{ inputs.name }}"\n'
        "      - name: inline\n"
        '        run: docker build -f "${{ inputs.dockerfile }}" .\n',
        encoding="utf-8",
    )
    output = interpolated_runs([bad])
    assert "bad.yml:6" in output
    assert 'image="ghcr.io/smores56/homelab/${{ inputs.name }}"' in output
    assert "bad.yml:8" in output


def test_no_publish_workflow_interpolates_into_a_run_block() -> None:
    assert interpolated_runs([REUSABLE, MATRIX, PYTHON_BASE, BOOTC, *CALLERS]) == ""


def test_every_caller_input_reaches_its_step_through_env_quoted() -> None:
    reusable = text(REUSABLE)
    for variable in ("NAME", "DOCKERFILE", "CONTEXT", "PLATFORMS", "PIN_PREFIX"):
        assert f"          {variable}: ${{{{ inputs." in reusable
    assert '-f "$DOCKERFILE" \\' in reusable
    assert '-t "$image:latest" "$CONTEXT"' in reusable
    assert 'image="ghcr.io/smores56/homelab/$NAME"' in reusable
    assert reusable.count("NAME: ${{ inputs.name }}") == 4


def test_publishing_job_waits_for_validation() -> None:
    contains(
        'run: PYTHONPATH="$GITHUB_WORKSPACE/units/tooling/src" '
        "python3 -m homelab.tooling.cli publish-inputs",
        REUSABLE,
    )
    contains("needs: validate", REUSABLE)
    assert text(REUSABLE).count("environment: server-image") == 1


def inputs_of(path: Path) -> str:
    last = ""
    buf = ""
    in_with = False
    for line in text(path).splitlines():
        if line == "    with:":
            buf = ""
            in_with = True
            continue
        if in_with and re.match(r"^    [a-z]", line):
            if buf:
                last = buf
            in_with = False
            continue
        if in_with:
            match = re.match(r"^      ([a-z_]+):", line)
            if match:
                key = match.group(1)
                buf = f"{buf} {key}" if buf else key
    if buf:
        last = buf
    return last


def test_bootc_callers_pass_only_definition_inputs() -> None:
    for caller in CALLERS:
        assert inputs_of(caller) == "image", caller
        contains("uses: ./.github/workflows/publish-bootc.yml", caller)
        contains("secrets: inherit", caller)
    for caller, host in zip(CALLERS, ("server", "edge", "laptop", "tang"), strict=True):
        contains(f"image: {host}", caller)


def test_bootc_callers_republish_on_shared_definition_change() -> None:
    for caller in CALLERS:
        contains("uses: ./.github/workflows/classify-push.yml", caller)
    proc = run_cli(["publish-scope", "--sets"])
    assert proc.returncode == 0
    assert "boot\t.github/workflows/publish-bootc.yml\n" in proc.stdout


def test_one_definition_builds_all_bootc_artifacts() -> None:
    invocation = (
        'run: PYTHONPATH="$GITHUB_WORKSPACE/units/tooling/src" '
        'python3 -m homelab.tooling.cli build-image "$IMAGE"'
    )
    hits = [path.name for path in [BOOTC, *CALLERS] if invocation in text(path)]
    assert hits == ["publish-bootc.yml"]
    assert "laptop) . units/hosts/laptop/state/pins.env; base=$BASE_IMAGE ;;" in text(BOOTC)
    assert "laptop) . units/platform/state/hosts.d/laptop.env ;;" in text(BOOTC)
    assert "if: inputs.image == 'laptop'" in text(BOOTC)
    assert "python3 -m homelab.laptop.check" in text(BOOTC)
    lines = text(BOOTC).splitlines()
    for index, line in enumerate(lines):
        if invocation in line:
            context = "\n".join(lines[max(0, index - 2) : index + 1])
            assert "IMAGE: ${{ inputs.image }}" in context


def test_tang_builds_on_arm64_runner_and_checks_its_tree() -> None:
    bootc = text(BOOTC)
    assert "runs-on: ${{ inputs.image == 'tang' && 'ubuntu-24.04-arm' || 'ubuntu-24.04' }}" in bootc
    assert "if: inputs.image == 'tang'" in bootc
    assert "python3 -m homelab.tang.check" in bootc
    assert "tang) . units/hosts/tang/state/pins.env; base=$BASE_IMAGE ;;" in bootc
    assert "tang) . units/platform/state/hosts.d/tang.env ;;" in bootc


def test_reusable_workflow_whitelists_image_name() -> None:
    bootc = text(BOOTC)
    assert bootc.count("IMAGE: ${{ inputs.image }}") == 5
    assert "server | edge | laptop | tang) ;;" in bootc
    assert "::error::unknown image %s" in bootc
    assert bootc.count("environment:") == 1
    assert "environment: server-image" in bootc
    assert bootc.count("format('{0}-image'") == 0


def test_no_bootc_build_proves_a_pin() -> None:
    bootc = text(BOOTC)
    assert "fetch-depth" not in bootc
    assert "pin-provenance" not in bootc


def test_shared_publisher_builds_application_and_base_images() -> None:
    hits = [
        path.name
        for path in WF.glob("*.yml")
        if "uses: ./.github/workflows/publish-image.yml" in text(path)
    ]
    assert sorted(hits) == ["publish-images.yml", "publish-python-base.yml"]


def test_python_base_publishes_through_the_shared_image_contract() -> None:
    assert inputs_of(PYTHON_BASE) == "name dockerfile pin_prefix platforms"
    contains("uses: ./.github/workflows/publish-image.yml", PYTHON_BASE)
    contains("name: python-base", PYTHON_BASE)
    contains("dockerfile: units/python-base/image/Containerfile", PYTHON_BASE)
    contains("pin_prefix: units/python-base/image/Containerfile", PYTHON_BASE)
    contains("platforms: linux/amd64,linux/arm64", PYTHON_BASE)
    contains("secrets: inherit", PYTHON_BASE)
    contains('      - "units/python-base/**"', PYTHON_BASE)
    contains("  workflow_dispatch:", PYTHON_BASE)


def test_multi_platform_base_publish_uses_emulation_and_buildx() -> None:
    contains("platforms:", REUSABLE)
    contains("if: inputs.platforms != ''", REUSABLE)
    contains("uses: docker/setup-qemu-action@", REUSABLE)
    contains("uses: docker/setup-buildx-action@", REUSABLE)
    contains('--platform "$PLATFORMS"', REUSABLE)
    contains("--provenance=false", REUSABLE)
    contains("--sbom=false", REUSABLE)
    contains('--push "$CONTEXT"', REUSABLE)
    contains("containerimage.digest", REUSABLE)
    contains("recursive: ${{ inputs.platforms != '' && 'true' || 'false' }}", REUSABLE)
    action = REPO / ".github/actions/sign-image/action.yml"
    contains("RECURSIVE: ${{ inputs.recursive }}", action)
    contains("--recursive", action)


def test_bootc_waits_for_the_published_python_base() -> None:
    contains("docker://ghcr.io/smores56/homelab/python-base:latest", BOOTC)
    contains("wait for the shared python-base image", BOOTC)


def test_publish_path_signs_through_one_action_and_bundle_format() -> None:
    for path in (BOOTC, REUSABLE):
        contains("uses: ./.github/actions/sign-image", path)
    action = REPO / ".github/actions/sign-image/action.yml"
    contains("--new-bundle-format=false", action)
    contains("--use-signing-config=false", action)
    contains("docker_config: ${{ runner.temp }}/docker-config", BOOTC)
    assert "inputs.repo" not in text(action)
    for path in WF.glob("*.yml"):
        assert "cosign sign" not in text(path)


def test_bootc_summary_reports_the_published_digest_and_rollback_tag() -> None:
    contains('echo "digest=${digest}"', BOOTC)
    contains("DIGEST: ${{ steps.push.outputs.digest }}", BOOTC)
    contains('echo "pin: ${IMAGE_REPO}:latest"', BOOTC)
    contains('echo "digest: ${IMAGE_REPO}@${DIGEST}"', BOOTC)
    contains('dated="${IMAGE_REPO}:$(date -u +%Y%m%dT%H%M%SZ)"', BOOTC)
    contains('podman tag "${IMAGE_REPO}:latest" "$dated"', BOOTC)
    contains('podman push --authfile "$authfile" "$dated"', BOOTC)
    contains('echo "tag=${dated}"', BOOTC)
    contains("TAG: ${{ steps.push.outputs.tag }}", BOOTC)
    contains('echo "- \\`${TAG}\\` (dated rollback handle)"', BOOTC)


def test_no_publish_tags_an_image_with_the_commit() -> None:
    for path in (REUSABLE, BOOTC):
        source = text(path)
        assert "sha-${GITHUB_SHA" not in source
        assert "sha-" not in source
    contains('-t "$image:latest" "$CONTEXT"', REUSABLE)
    contains('docker push "$image:latest"', REUSABLE)
    contains(
        'podman push --authfile "$authfile" --digestfile "$RUNNER_TEMP/digest" \\',
        BOOTC,
    )
    contains('"${IMAGE_REPO}:latest"', BOOTC)


def test_only_main_release_moves_latest_and_signature_follows_push() -> None:
    for path in (REUSABLE, BOOTC):
        contains("if [[ $REF != refs/heads/main ]]; then", path)
        contains("not publishing; this run is $REF, not main", path)
    contains("if [[ $ATTEMPT != 1 && $IMAGE != laptop ]]; then", BOOTC)
    contains("if: steps.build.outputs.digest != ''", REUSABLE)
    contains("if: steps.push.outputs.digest != ''", BOOTC)
    contains("ghcr.io/smores56/homelab/$NAME@$DIGEST", REUSABLE)
    contains("ref: ${{ steps.push.outputs.repo }}@${{ steps.push.outputs.digest }}", BOOTC)


def test_publish_path_lints_built_image_and_build_emits_image_output() -> None:
    bootc = text(BOOTC)
    assert 'podman run --rm --entrypoint /usr/bin/bootc "$IMAGE" container lint' in bootc
    assert "IMAGE: ${{ steps.build.outputs.image }}" in bootc
    images = text(SRC / "homelab" / "tooling" / "images.py")
    assert "image={image}" in images
    assert "boot-inputs={boot_inputs_value}" in images


def test_converted_commands_are_invoked_through_the_source_cli() -> None:
    cases = {
        "classify-push.yml": "python3 -m homelab.tooling.cli classify-push",
        "publish-bootc.yml": 'python3 -m homelab.tooling.cli build-image "$IMAGE"',
        "publish-image.yml": "python3 -m homelab.tooling.cli publish-inputs",
        "publish-images.yml": "python3 -m homelab.tooling.cli publish-plan",
        "pins-watch-laptop.yml": "python3 -m homelab.tooling.cli refresh-pins laptop --check",
        "reboot-report.yml": "python3 -m homelab.tooling.cli reboot-report --ensure-issue",
    }
    for name, needle in cases.items():
        source = text(WF / name)
        assert needle in source, name
        assert 'PYTHONPATH="$GITHUB_WORKSPACE/units/tooling/src"' in source, name


def test_install_ci_tools_action_works_before_mise_and_uv() -> None:
    action = text(REPO / ".github/actions/install-ci-tools/action.yml")
    assert 'PYTHONPATH="$GITHUB_WORKSPACE/units/tooling/src"' in action
    assert 'python3 -m homelab.tooling.cli install-ci-tools "$RUNNER_TEMP/bin"' in action
    assert "uv run" not in action
    assert "mise " not in action
