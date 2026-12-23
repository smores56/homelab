"""Publish workflow inputs are not interpolated into shell scripts."""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WORKFLOWS = REPO / ".github" / "workflows"


def interpolated_runs(paths: list[Path]) -> str:
    """Find `${{ ... }}` expressions inside workflow run scripts."""

    findings: list[str] = []
    for path in paths:
        inrun = False
        runbase = -1
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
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


def test_no_workflow_interpolates_expressions_into_a_run_block() -> None:
    assert interpolated_runs(sorted(WORKFLOWS.glob("*.yml"))) == ""


def test_laptop_pins_watch_workflow_is_gone() -> None:
    assert not (WORKFLOWS / "pins-watch-laptop.yml").exists()


def test_publish_workflows_have_no_tang_signing_or_renderer_legacy() -> None:
    for name in ("publish.yml", "publish-bootc.yml", "publish-image.yml", "publish-sysext.yml"):
        text = (WORKFLOWS / name).read_text(encoding="utf-8")
        for forbidden in (
            "tang",
            "cosign",
            "python-base",
            "render-host",
            "render-units",
            "hosts.d",
            "policy.d",
            "verity",
        ):
            assert forbidden not in text, (name, forbidden)
