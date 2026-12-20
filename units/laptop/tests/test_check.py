"""Hermetic behavior tests for the laptop static-check driver."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from homelab.laptop import check
from homelab.tooling.home_layout import home

UNIT = Path(__file__).resolve().parents[1]

# The legacy '/home/smores/*' symlink audit target is intentional negative fixture data.
RUNBOOK = rf"""# Fixture laptop runbook

The mapping is committed at `units/laptop/state/rootfs/etc/u2f_mappings`.

```sh
printf 'x\n' >units/laptop/state/rootfs/etc/u2f_mappings
pamu2fcfg -n -u smores
systemd-cryptenroll --fido2-device=auto --fido2-with-client-pin=yes
bootc upgrade
diff /usr/etc/u2f_mappings /etc/u2f_mappings
sudo -k; sudo true
faillock --user smores --reset
sudo tailscale up --operator=smores
sudo tailscale set --operator=smores
```

unplugged

burns one of its attempts

Unlock using system authentication
Keep 1Password in the system tray
YubiKey
waterfox
state/sysext/1password.env
Inserting the key while
the lock screen is already showing may not take effect until the next lock
`/usr/bin/1password --silent`
`/usr/bin/1password --quick-access`

~/.local/state/bootc-update-pending

## 10. Fresh-install Flatpak cutover and verification

flatpak remotes --user
flatpak list --app --user
systemctl --user list-timers dev.mise.flatpak-update-timer.timer
systemctl --user status dev.mise.flatpak-update-timer.timer
systemctl --user status dev.mise.flatpak-update.service
flatpak run io.github.kolunmi.Bazaar
xdg-mime query default inode/directory
xdg-mime query default x-scheme-handler/mailto
xdg-mime query default text/calendar
xdg-mime query default x-scheme-handler/webcal
org.freedesktop.impl.portal.FileChooser=luciole;gtk
fastmail-caldav-password
~/Applications/OpenCode-Rune.AppImage

## Owner-home normalization

getent passwd smores | cut -d: -f6
homelab-tooling home-layout check smores
sudo usermod --home {home("smores")} smores
sudo usermod --home {home("agent")} agent
echo "$HOME"
systemctl --user show-environment | grep '^HOME='
mise bootstrap --prune-dotfiles --yes
find "$HOME" -type l -lname '/home/smores/*' -print
"""

README = """# Fixture laptop

~/.local/state/bootc-update-pending

state/rootfs/usr/libexec/bootc-update-reminder
state/rootfs/usr/libexec/dp-edid-reprobe
state/rootfs/usr/libexec/firewall-zones
state/rootfs/usr/bin/start-session
state/scripts/sysext-update.sh
"""

POLICY_JSON = """{
  "default": [{"type": "reject"}],
  "transports": {
    "docker": {
      "ghcr.io/smores56/homelab/laptop": [
        {
          "keyPath": "/etc/pki/containers/homelab.pub",
          "signedIdentity": {"type": "matchRepository"}
        }
      ],
      "ghcr.io/smores56/homelab-platform/laptop": [
        {"keyPath": "/etc/pki/containers/homelab.pub"}
      ]
    }
  }
}
"""

RENDER_POLICY = f"""#!/bin/sh
cat <<'EOF'
{POLICY_JSON}EOF
"""

PUBLISH_SYSEXT = r"""groupadd --gid 1500 onepassword
groupadd --gid 1501 onepassword-mcp
test "$(stat -c %a "$payload/opt/1Password/chrome-sandbox")" = 4755
test "$(stat -c %G "$payload/opt/1Password/1Password-BrowserSupport")" = onepassword
test "$(stat -c %G "$payload/opt/1Password/1password-mcp")" = onepassword-mcp
test "$(readlink "$payload/usr/bin/1password")" = /opt/1Password/1password
test "$(readlink "$payload/usr/bin/1password-mcp")" = /opt/1Password/1password-mcp
hashFiles(format('units/{0}/state/sysext/waterfox.env', inputs.host))
infra/lib/sysext/waterfox-payload.sh
--config "units/$HOST/state/sysext/waterfox.env"
hashFiles(format('units/{0}/state/sysext/1password.env', inputs.host))
infra/lib/sysext/onepassword-payload.sh
roots+=("$payload/opt")
"""

PUBLISH_BOOTC = r"""uses: ./.github/actions/install-ci-tools
digest=$(skopeo inspect --format '{{.Digest}}' "docker://$base")
echo "BASE_DIGEST=$digest" >>"$GITHUB_ENV"
laptop) . units/laptop/state/pins.env; base=$BASE_IMAGE ;;
PYTHONPATH="$GITHUB_WORKSPACE/units/tooling/src" python3 -m homelab.tooling.cli build-image "$IMAGE"
"""

PUBLISH_LAPTOP_IMAGE = r"""uses: ./.github/workflows/classify-push.yml
uses: ./.github/workflows/publish-bootc.yml
image: laptop
    if: needs.classify.outputs.image == 'true' && github.ref == 'refs/heads/main'
"""

IMAGES_PROGRAM = """BASE = f"docker://{base_image}"
DIGEST = f"BASE_DIGEST={base_digest}"
context = repo
CONTAINERFILE = f"{context}/{config.containerfile}"
CONTEXT = str(context)
pins_files=("units/platform/state/pins.env", "units/laptop/state/pins.env")
"""

CI_TOOLS = """PINS = "units/platform/state/pins.env"
_need_pin(pins, "COSIGN_SHA256")
_need_pin(pins, "COSIGN_ARM64_SHA256")
"""

PINS_PROGRAM = """NYM_SHA256_AMD64 = "x"
curl_opts = []
if host == "laptop":
    pass
"""

ONEPASSWORD_RECIPE = r"""#!/bin/sh
# rpm-payload.sh
# chmod 4755 "$app/chrome-sandbox"
# chgrp onepassword "$app/1Password-BrowserSupport"
# chmod g+s "$app/1Password-BrowserSupport"
# chgrp onepassword-mcp "$app/1password-mcp"
# chmod g+s "$app/1password-mcp"
# ln -sfn /opt/1Password/1password "$extract/usr/bin/1password"
# ln -sfn /opt/1Password/1password-mcp "$extract/usr/bin/1password-mcp"
# ln -sfn /opt/1Password/1password-mcp "$app/onepassword-mcp"
exit 0
"""

WATERFOX_RECIPE = r"""#!/bin/sh
# WATERFOX_URL
# WATERFOX_SHA256_AMD64
# sha256sum
# tar -xjpf
# payload/opt/waterfox
# ln -sfn /opt/waterfox/waterfox
# for size in 16 22 24 32 48 64 128 256
# usr/share/icons/hicolor/${size}x${size}/apps/waterfox.png
# /opt/waterfox/distribution/policies.json
exit 0
"""


def _write(path: Path, text: str, *, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if executable:
        path.chmod(0o755)


def build_fixture(tmp_path: Path) -> Path:
    repo = tmp_path
    unit = repo / "units/laptop"
    unit.mkdir(parents=True)
    for slot in ("image", "state", "src"):
        shutil.copytree(UNIT / slot, unit / slot, symlinks=True)
    shutil.copy2(UNIT / "unit.toml", unit / "unit.toml")
    shutil.copy2(UNIT / "pyproject.toml", unit / "pyproject.toml")
    _write(unit / "runbook.md", RUNBOOK)
    _write(unit / "README.md", README)

    _write(
        repo / "units/platform/state/pins.env",
        "COSIGN_SHA256=abc\nCOSIGN_ARM64_SHA256=def\n",
    )
    _write(
        repo / "units/platform/state/sudoers/10-human-gate",
        "Defaults timestamp_timeout=30\nDefaults timestamp_type=tty\nDefaults log_subcmds\n",
    )
    _write(
        repo / "units/platform/state/sudoers/20-sops-env",
        'Defaults env_delete += "SOPS_AGE_KEY"\n',
    )
    _write(
        repo / "units/platform/state/containers/cosign.pub",
        "-----BEGIN PUBLIC KEY-----\nZml4dHVyZQ==\n-----END PUBLIC KEY-----\n",
    )
    _write(
        repo / "units/platform/state/containers/render-policy.sh",
        RENDER_POLICY,
        executable=True,
    )
    _write(
        repo / "units/platform/state/containers/registries.d/ghcr.io-homelab.yaml",
        "default:\n  use-sigstore-attachments: true\n  ghcr.io/smores56/homelab:\n",
    )
    _write(
        repo / "units/platform/state/hosts.d/laptop.env",
        "\n".join(
            [
                "IMAGE_REPO=ghcr.io/smores56/homelab/laptop",
                'PLANE_UPGRADE_ARGS=""',
                'PLANE_ONCALENDAR="daily"',
                "PLANE_TIMER_PERSISTENT=true",
                "SYSEXT_REQUIRED=/usr/bin/start-umbriel",
                "",
            ]
        ),
    )
    _write(
        repo / "units/platform/state/systemd/units/firewall-zones.service.in",
        "Before=firewalld.service\nWantedBy=firewalld.service\n"
        "ExecStart=/usr/libexec/firewall-zones\n",
    )
    _write(
        repo / "units/platform/state/systemd/units/sysext-first-boot.service.in",
        "ConditionPathExists=!{{SYSEXT_REQUIRED}}\nBefore=greetd.service\n"
        "ExecStart=/bin/timeout --kill-after=30 300 /usr/libexec/sysext-update\n",
    )
    _write(repo / "units/tooling/src/homelab/tooling/images.py", IMAGES_PROGRAM)
    _write(repo / "units/tooling/src/homelab/tooling/ci_tools.py", CI_TOOLS)
    _write(repo / "units/tooling/src/homelab/tooling/pins.py", PINS_PROGRAM)
    _write(repo / "infra/lib/sysext/onepassword-payload.sh", ONEPASSWORD_RECIPE, executable=True)
    _write(repo / "infra/lib/sysext/waterfox-payload.sh", WATERFOX_RECIPE, executable=True)
    _write(repo / ".github/workflows/publish-sysext.yml", PUBLISH_SYSEXT)
    _write(repo / ".github/workflows/publish-bootc.yml", PUBLISH_BOOTC)
    _write(repo / ".github/workflows/publish-laptop-image.yml", PUBLISH_LAPTOP_IMAGE)
    _write(repo / ".containerignore", "units/tofu/state/.terraform\n")
    return unit


def _run(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    result = check.main(["--root", str(root)])
    captured = capsys.readouterr()
    return result, captured.out + captured.err


def test_check_passes_on_hermetic_unit_fixture(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = build_fixture(tmp_path)
    result, output = _run(root, capsys)
    assert result == 0, output
    assert "FAIL" not in output
    assert "0 failed" in output
    assert "skip the caller delegates the trigger" in output


def test_check_cli_rejects_missing_root_and_unknown_args(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert check.main(["--root"]) == 2
    assert check.main(["--unknown"]) == 2
    assert check.main(["--help"]) == 0
    captured = capsys.readouterr()
    assert "usage: python3 -m homelab.laptop.check" in captured.out + captured.err


def _assert_mutation_fails(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    mutate: Callable[[Path], None],
    expected: str,
) -> None:
    root = build_fixture(tmp_path)
    mutate(root)
    result, output = _run(root, capsys)
    assert result == 1, output
    failed = [line for line in output.splitlines() if line.startswith("FAIL ")]
    assert any(expected in line for line in failed), output


def test_check_fails_on_digest_pinned_base(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        pins = root / "state/pins.env"
        text = pins.read_text(encoding="utf-8").replace(
            "quay.io/fedora/fedora-bootc:${FEDORA_VERSION}",
            "quay.io/fedora/fedora-bootc:45@sha256:" + "0" * 64,
        )
        pins.write_text(text, encoding="utf-8")

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "BASE_IMAGE is neither digest-pinned nor a latest tag",
    )


def test_check_fails_when_sudo_asks_for_the_pin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        pam = root / "state/rootfs/etc/pam.d/sudo"
        pam.write_text(
            pam.read_text(encoding="utf-8").replace("pinverification=0", "pinverification=1"),
            encoding="utf-8",
        )

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "sudo asks for a touch and never for the FIDO2 PIN",
    )


def test_check_fails_on_a_plus_pin_mapping(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        mapping = root / "state/rootfs/etc/u2f_mappings"
        mapping.write_text(
            mapping.read_text(encoding="utf-8").replace("+presence", "+pin", 1),
            encoding="utf-8",
        )

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "the shipped mapping is smores' per-key credentials",
    )


def test_check_fails_when_owner_home_normalization_drifts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        runbook = root / "runbook.md"
        runbook.write_text(
            runbook.read_text(encoding="utf-8").replace(
                f"sudo usermod --home {home('smores')} smores",
                f"sudo usermod --home {home('smores')} -m smores",
            ),
            encoding="utf-8",
        )

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "the laptop runbook normalizes the owner home",
    )


def test_check_fails_on_nopasswd_rule(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def mutate(root: Path) -> None:
        _write(
            root / "state/rootfs/etc/sudoers-extra",
            "smores ALL=(ALL) NOPASSWD: ALL\n",
        )

    _assert_mutation_fails(tmp_path, capsys, mutate, "nothing in the tree grants NOPASSWD")


def test_check_fails_on_tooling_src_or_pythonpath_regression(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = build_fixture(tmp_path)
    containerfile = root / "image/Containerfile"
    containerfile.write_text(
        containerfile.read_text(encoding="utf-8")
        + "\nENV PYTHONPATH=/usr/lib/homelab/tooling-src\n",
        encoding="utf-8",
    )
    result, output = _run(root, capsys)
    assert result == 1
    assert "FAIL the image carries no tooling source tree" in output


def test_check_fails_on_updater_shim_regression(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        _write(
            root / "state/scripts/sysext-update.sh",
            "#!/bin/sh\n"
            "PYTHONPATH=/usr/lib/homelab/tooling-src exec python3 "
            '-m homelab.tooling.cli sysext-update "$@"\n',
            executable=True,
        )

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "the image ships and enables the updater",
    )


def test_check_fails_on_another_marker_writer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        _write(root / "state/rootfs/etc/other-reminder", "bootc-update-pending\n")

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "the marker is read from rpm-ostree every session",
    )


def test_check_fails_when_a_shell_shim_is_undocumented(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        readme = root / "README.md"
        readme.write_text(
            readme.read_text(encoding="utf-8").replace(
                "state/scripts/sysext-update.sh", "state/scripts/removed.sh"
            ),
            encoding="utf-8",
        )

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "the README documents every remaining shell file",
    )
