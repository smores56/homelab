"""Hermetic behavior tests for the laptop static-check driver."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from homelab.laptop import check
from homelab.tooling.home_layout import home

UNIT = Path(__file__).resolve().parents[1]

RUNBOOK = rf"""# Fixture laptop runbook

The mapping is committed at `units/hosts/laptop/state/rootfs/etc/u2f_mappings`.

```sh
printf 'x\n' >units/hosts/laptop/state/rootfs/etc/u2f_mappings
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
zen
state/sysext/1password.env
Inserting the key while
the lock screen is already showing may not take effect until the next lock
`/opt/1Password/1password --silent`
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
~/.local/opt/opencode-desktop/opencode-desktop-linux-x86_64.AppImage

## Owner-home normalization

homelab-tooling home-layout check smores
sudo usermod --home {home("smores")} smores
sudo usermod --home {home("agent")} agent
"""

README = """# Fixture laptop

~/.local/state/bootc-update-pending

state/rootfs/usr/libexec/bootc-update-reminder
state/rootfs/usr/libexec/dp-edid-reprobe
state/rootfs/usr/libexec/firewall-zones
state/rootfs/usr/bin/homelab-tooling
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
hashFiles(format('units/hosts/{0}/state/sysext/zen.env', inputs.host))
units/hosts/$HOST/state/sysext/zen-payload.sh
--config "units/hosts/$HOST/state/sysext/zen.env"
hashFiles(format('units/hosts/{0}/state/sysext/1password.env', inputs.host))
units/hosts/$HOST/state/sysext/onepassword-payload.sh
roots+=("$payload/opt")
"""

PUBLISH_BOOTC = r"""uses: ./.github/actions/install-ci-tools
digest=$(skopeo inspect --format '{{.Digest}}' "docker://$base")
echo "BASE_DIGEST=$digest" >>"$GITHUB_ENV"
laptop) . units/hosts/laptop/state/pins.env; base=$BASE_IMAGE ;;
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
pins_files=("units/platform/state/pins.env", "units/hosts/laptop/state/pins.env")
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

ZEN_RECIPE = r"""#!/bin/sh
# ZEN_URL
# ZEN_SHA256_AMD64
# sha256sum
# tar -xJpf
# payload/opt/zen
# ln -sfn /opt/zen/zen
# for size in 16 32 48 64 128
# usr/share/icons/hicolor/${size}x${size}/apps/zen.png
# /opt/zen/distribution/policies.json
exit 0
"""


def _write(path: Path, text: str, *, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if executable:
        path.chmod(0o755)


def build_fixture(tmp_path: Path) -> Path:
    repo = tmp_path
    unit = repo / "units/hosts/laptop"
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
    _write(
        repo / "units/platform/state/ssh/authorized-keys.d/warpgate",
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureKey fixture\n",
    )
    _write(repo / "units/tooling/src/homelab/tooling/images.py", IMAGES_PROGRAM)
    _write(repo / "units/tooling/src/homelab/tooling/ci_tools.py", CI_TOOLS)
    _write(repo / "units/tooling/src/homelab/tooling/pins.py", PINS_PROGRAM)
    _write(
        repo / "units/hosts/laptop/state/sysext/onepassword-payload.sh",
        ONEPASSWORD_RECIPE,
        executable=True,
    )
    _write(repo / "units/hosts/laptop/state/sysext/zen-payload.sh", ZEN_RECIPE, executable=True)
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


def test_check_fails_when_public_zone_exposes_ssh(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        zone = root / "state/rootfs/usr/share/homelab/firewalld/zones/public.xml"
        zone.write_text(
            zone.read_text(encoding="utf-8").replace(
                '<service name="mdns"/>',
                '<service name="ssh"/>\n  <service name="mdns"/>',
            ),
            encoding="utf-8",
        )

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "public zone opens Syncthing's ports and omits ssh",
    )


def test_check_fails_when_tailnet_zone_binds_tailscale0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        zone = root / "state/rootfs/usr/share/homelab/firewalld/zones/tailnet.xml"
        zone.write_text(
            zone.read_text(encoding="utf-8").replace(
                '<service name="ssh"/>',
                '<service name="ssh"/>\n  <interface name="tailscale0"/>',
            ),
            encoding="utf-8",
        )

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "no shipped zone binds tailscale0, which Tailscale's own rules own",
    )


def test_check_fails_when_tailnet_zone_opens_another_service(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        zone = root / "state/rootfs/usr/share/homelab/firewalld/zones/tailnet.xml"
        zone.write_text(
            zone.read_text(encoding="utf-8").replace(
                '<service name="ssh"/>',
                '<service name="ssh"/>\n  <service name="mdns"/>',
            ),
            encoding="utf-8",
        )

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "the tailnet zone admits only ssh from Tailscale's IPv4 range without binding tailscale0",
    )


def test_check_fails_when_sshd_dropin_allows_password(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        dropin = root / "state/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf"
        dropin.write_text(
            dropin.read_text(encoding="utf-8").replace(
                "PasswordAuthentication no",
                "PasswordAuthentication yes",
                1,
            ),
            encoding="utf-8",
        )

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "shipped sshd drop-in allows root only by Warpgate's key",
    )


def test_check_fails_when_sshd_key_build_check_disappears(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def mutate(root: Path) -> None:
        containerfile = root / "image/Containerfile"
        containerfile.write_text(
            containerfile.read_text(encoding="utf-8").replace(
                "cmp -s /run/build/warpgate.pub /etc/ssh/authorized_keys.d/warpgate",
                "true",
            ),
            encoding="utf-8",
        )

    _assert_mutation_fails(
        tmp_path,
        capsys,
        mutate,
        "ships only the shared Warpgate public key for root",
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
        "the laptop runbook normalizes the owner home without moving it",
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
