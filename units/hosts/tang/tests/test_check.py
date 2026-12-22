"""The tang static checker passes and refuses every reverted invariant.

Every test builds a hermetic fixture tree with a synthetic publish workflow (no
root workflow files are read), copies the unit and the platform state it
consumes, and runs the real ``python3 -m homelab.tang.check --root`` driver.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLATFORM_STATE_DIRS = ("modules", "containers", "hosts.d", "greenboot", "systemd", "sysext")


def run_tang_check(root: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "units/hosts/tang/src"),
            str(root / "units/platform/src"),
            str(root / "units/tooling/src"),
            str(root / "units/boot-helper/src"),
        ]
    )
    return subprocess.run(
        [sys.executable, "-m", "homelab.tang.check", "--root", str(root)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def make_fixture(repo_root: Path, destination: Path) -> Path:
    shutil.copytree(repo_root / "units/hosts/tang", destination / "units/hosts/tang")
    for name in PLATFORM_STATE_DIRS:
        shutil.copytree(
            repo_root / "units/platform/state" / name,
            destination / "units/platform/state" / name,
        )
    shutil.copytree(repo_root / "units/tooling/src", destination / "units/tooling/src")
    shutil.copytree(repo_root / "units/boot-helper/src", destination / "units/boot-helper/src")
    renderer = destination / "units/platform/src/homelab/platform"
    renderer.mkdir(parents=True)
    shutil.copy2(
        repo_root / "units/platform/src/homelab/platform/render_units.py",
        renderer / "render_units.py",
    )
    workflows = destination / ".github/workflows"
    workflows.mkdir(parents=True)
    (workflows / "publish.yml").write_text(
        "name: publish\n"
        "jobs:\n"
        "  plan:\n"
        "    steps:\n"
        "      - run: python3 -m homelab.tooling.cli plan-publish\n"
        "  publish-app:\n"
        "    uses: ./.github/workflows/publish-image.yml\n"
        "  publish-hosts:\n"
        "    uses: ./.github/workflows/publish-bootc.yml\n",
        encoding="utf-8",
    )
    return destination


def test_checker_passes_on_fixture_tree(repo_root: Path, tmp_path: Path) -> None:
    tree = make_fixture(repo_root, tmp_path / "tree")
    proc = run_tang_check(tree)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "0 failed" in proc.stdout
    assert proc.stdout.startswith("ok   ")
    assert "FAIL" not in proc.stdout
    assert "skip the caller delegates the trigger" in proc.stdout


Mutations = list[tuple[str, str, str, str | None, str | None]]


MUTATIONS: Mutations = [
    (
        "base stops being Fedora IoT",
        "the base is a Fedora IoT arm64 release tag and Tailscale is hash-pinned",
        "units/hosts/tang/state/pins.env",
        "quay.io/fedora/fedora-iot:${FEDORA_VERSION}-aarch64",
        "quay.io/fedora/fedora-bootc:${FEDORA_VERSION}",
    ),
    (
        "base stops naming its architecture",
        "the base is a Fedora IoT arm64 release tag and Tailscale is hash-pinned",
        "units/hosts/tang/state/pins.env",
        "quay.io/fedora/fedora-iot:${FEDORA_VERSION}-aarch64",
        "quay.io/fedora/fedora-iot:${FEDORA_VERSION}",
    ),
    (
        "raw media stops matching the pinned URL shape",
        "the install media is pinned by URL and sha256",
        "units/hosts/tang/state/pins.env",
        "https://download.fedoraproject.org/pub/alt/iot/45/IoT/aarch64/images/",
        "http://example.invalid/",
    ),
    (
        "the tarball stops being verified",
        "the Containerfile installs tang and verifies the arm64 tarball's hash",
        "units/hosts/tang/image/Containerfile",
        "sha256sum -c -",
        "true",
    ),
    (
        "a distro package sneaks back in",
        "no distro python3 or jq is installed",
        "units/hosts/tang/image/Containerfile",
        "install tang;",
        "install tang jq;",
    ),
    (
        "a token lands in the tree",
        "no private key or token in the tree",
        "units/hosts/tang/state/rootfs/etc/ssh/sshd_config.d/10-hardening.conf",
        "AllowUsers smores",
        "AllowUsers smores\n# tskey-abc",
    ),
    (
        "the sshd policy admits passwords",
        "the sshd policy is key-only, no root and allows only smores",
        "units/hosts/tang/state/rootfs/etc/ssh/sshd_config.d/10-hardening.conf",
        "PasswordAuthentication no",
        "PasswordAuthentication yes",
    ),
    (
        "the hostname changes",
        "the hostname is smorespi and the tmpfiles fragment ships",
        "units/hosts/tang/state/rootfs/etc/hostname",
        "smorespi",
        "otherpi",
    ),
    (
        "the tmpfiles fragment disappears",
        "the hostname is smorespi and the tmpfiles fragment ships",
        "units/hosts/tang/state/rootfs/etc/tmpfiles.d/homelab.conf",
        None,
        None,
    ),
    (
        "an ignition placeholder disappears",
        "the ignition template carries the operator placeholders, smores account, "
        "lan WiFi profile and enabled units",
        "units/hosts/tang/state/ignition/tang.bu",
        "__SMORESNET_PSK__",
        "static-psk",
    ),
    (
        "the ignition WiFi profile lands in the public zone",
        "the ignition template carries the operator placeholders, smores account, "
        "lan WiFi profile and enabled units",
        "units/hosts/tang/state/ignition/tang.bu",
        "zone=lan",
        "zone=public",
    ),
    (
        "the socket adds a listener instead of replacing it",
        "the socket resets ListenStream before moving Tang to 7654",
        "units/hosts/tang/state/rootfs/etc/systemd/system/tangd.socket.d/10-port.conf",
        "ListenStream=\n",
        "",
    ),
    (
        "the port goes back to 80",
        "the socket resets ListenStream before moving Tang to 7654",
        "units/hosts/tang/state/rootfs/etc/systemd/system/tangd.socket.d/10-port.conf",
        "ListenStream=7654",
        "ListenStream=80",
    ),
    (
        "the per-connection instance loses its acl",
        "the socket and the per-connection instance allow loopback and both smortress addresses",
        "units/hosts/tang/state/rootfs/etc/systemd/system/tangd@.service.d/20-allow.conf",
        "IPAddressAllow=127.0.0.1/32 10.0.0.125/32 10.0.0.135/32\n",
        "",
    ),
    (
        "the acl drops an address",
        "the socket and the per-connection instance allow loopback and both smortress addresses",
        "units/hosts/tang/state/rootfs/etc/systemd/system/tangd.socket.d/20-allow.conf",
        " 10.0.0.135/32",
        "",
    ),
    (
        "the lan zone opens tang to everyone",
        "the LAN zone opens 7654 to the two smortress addresses and ssh to the LAN",
        "units/hosts/tang/state/rootfs/etc/firewalld/zones/lan.xml",
        '<source address="10.0.0.125/32"/>',
        '<source address="10.0.0.0/24"/>',
    ),
    (
        "the tailnet zone publishes tang",
        "the tailnet zone is ssh only and is the only interface anyone declares",
        "units/hosts/tang/state/rootfs/etc/firewalld/zones/tailscale.xml",
        '<service name="ssh"/>',
        '<service name="ssh"/><port port="7654" protocol="tcp"/>',
    ),
    (
        "the join advertises a tag",
        "the join renders smorespi, the operator's key and the enrollment marker",
        "units/platform/state/hosts.d/tang.env",
        "TS_TAGS=",
        "TS_TAGS=tag:vps",
    ),
    (
        "the bind unit stops waiting for the join",
        "the bind unit runs the helper for the tailscale zone after the join",
        "units/platform/state/systemd/units/firewall-tailscale.service.in",
        "After=firewalld.service tailscaled.service tailscale-up.service",
        "After=firewalld.service tailscaled.service tailscaled.service",
    ),
    (
        "the update unit applies what it staged",
        "the update unit only stages a deployment, and the build enables it while "
        "masking both updaters",
        "units/platform/state/hosts.d/tang.env",
        'PLANE_UPGRADE_ARGS=""',
        'PLANE_UPGRADE_ARGS=" --apply"',
    ),
    (
        "the vendor updater stops being masked",
        "the update unit only stages a deployment, and the build enables it while "
        "masking both updaters",
        "units/hosts/tang/image/Containerfile",
        "systemctl mask bootc-fetch-apply-updates.timer ",
        "",
    ),
    (
        "the greenboot check stops reading the advert",
        "greenboot's tang assertion defines assertions() and checks the advert once keys exist",
        "units/platform/state/greenboot/assertions.d/tang/10-health.sh",
        "tang-show-keys 7654",
        "true",
    ),
    (
        "the greenboot assertion stops defining assertions()",
        "greenboot's tang assertion defines assertions() and checks the advert once keys exist",
        "units/platform/state/greenboot/assertions.d/tang/10-health.sh",
        "assertions() {",
        "assertions_gone() {",
    ),
    (
        "the greenboot runner stops shipping",
        "the Containerfile installs the greenboot runner at "
        "/etc/greenboot/check/required.d/10-health.sh",
        "units/hosts/tang/image/Containerfile",
        "/etc/greenboot/check/required.d/10-health.sh",
        "/etc/greenboot/assertions.d/10-health.sh",
    ),
    (
        "the policy table names another key",
        "the host rejects by default and trusts only the homelab repository under the tang key",
        "units/platform/state/containers/policy.d/tang.json",
        "/etc/pki/containers/homelab.pub",
        "/etc/pki/containers/other.pub",
    ),
    (
        "the base policy stops rejecting by default",
        "the host rejects by default and trusts only the homelab repository under the tang key",
        "units/platform/state/containers/policy.json",
        '"type": "reject"',
        '"type": "insecureAcceptAnything"',
    ),
    (
        "the Python helper runtime sneaks into the tang selection",
        "the tang image selects only the approved boot modules without the Python helper runtime",
        "units/hosts/tang/image/modules.txt",
        "sysext-support\n",
        "sysext-support\nboot-helper-runtime\n",
    ),
    (
        "the sysext trust anchor disappears",
        "sysext-support installs the trust anchor, signed policy, updater entry "
        "point and an empty layer config",
        "units/platform/state/modules/sysext-support/fragments/support.Containerfile",
        "COPY units/platform/state/containers/sysext-verity.pem "
        "/usr/lib/verity.d/homelab-sysext.crt",
        "# trust anchor removed",
    ),
    (
        "tang starts rendering sysext units it has no runtime for",
        "the plane renders only this host's tailscale bind/join and update pair",
        "units/platform/state/hosts.d/tang.env",
        'PLANE_TEMPLATES="image-update*.in tailscale-up.service.in firewall-tailscale.service.in"',
        'PLANE_TEMPLATES="image-update*.in tailscale-up.service.in '
        'firewall-tailscale.service.in sysext-*.in"',
    ),
    (
        "a sysext unit is enabled without a layer or runtime",
        "tang enables no sysext units because it has no layers or runtime Python",
        "units/hosts/tang/image/fragments/host.Containerfile",
        "firewall-tailscale.service image-update.timer firewalld.service;",
        "firewall-tailscale.service image-update.timer firewalld.service sysext-update.timer;",
    ),
    (
        "the rendered unit copy is dropped",
        "the image build asserts the boot contract, rendered units and policy",
        "units/platform/state/modules/core-boot/fragments/render-units-tang.Containerfile",
        "COPY .rendered/systemd/ /usr/lib/systemd/system/",
        "# rendered unit copy dropped",
    ),
    (
        "a python runtime sneaks back into the image",
        "the image carries no Python, uv, venv, jq or workspace tooling",
        "units/platform/state/modules/core-boot/fragments/render-units-tang.Containerfile",
        "COPY .rendered/systemd/ /usr/lib/systemd/system/",
        "COPY .rendered/systemd/ /usr/lib/systemd/system/\nRUN python3 -V",
    ),
    (
        "the firewall helper goes back to Python",
        "the boot helpers are standalone POSIX shell scripts",
        "units/hosts/tang/state/rootfs/usr/libexec/firewall-bind",
        "PROG=firewall-bind",
        "PROG=firewall-bind\nexec /usr/libexec/homelab/venv/bin/python -m homelab.tang.firewall_bind "
        '"$@"',
    ),
    (
        "the thumbprint helper goes back to tooling Python",
        "the boot helpers are standalone POSIX shell scripts",
        "units/hosts/tang/state/rootfs/usr/libexec/expected-thumbprint",
        "PROG=expected-thumbprint",
        "PROG=expected-thumbprint\nexec /usr/libexec/homelab/venv/bin/python -m "
        'homelab.tooling.cli expected-thumbprint "$@"',
    ),
    (
        "a build assertion disappears",
        "the image build asserts the boot contract, rendered units and policy",
        "units/hosts/tang/image/Containerfile",
        "test -x /usr/libexec/firewall-bind; ",
        "",
    ),
    (
        "the publish caller names another definition",
        "the caller is a thin trigger that asks the shared definition for tang",
        ".github/workflows/publish.yml",
        "uses: ./.github/workflows/publish-bootc.yml",
        "uses: ./.github/workflows/publish-image.yml",
    ),
]


def test_checker_refuses_a_layer_on_the_tang_host(repo_root: Path, tmp_path: Path) -> None:
    tree = make_fixture(repo_root, tmp_path / "tree")
    layer = tree / "units/hosts/tang/state/sysext/layers/tang-extra/manifest.toml"
    layer.parent.mkdir(parents=True)
    layer.write_text('name = "tang-extra"\ndescription = "fixture"\n', encoding="utf-8")
    proc = run_tang_check(tree)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "FAIL tang enables no sysext units because it has no layers or runtime Python" in (
        proc.stdout.splitlines()
    )


def apply_mutation(tree: Path, relative: str, old: str | None, new: str | None) -> None:
    if relative == "units/hosts/tang/image/Containerfile":
        sources = sorted((tree / "units/hosts/tang/image/fragments").glob("*.Containerfile"))
        for module in sorted((tree / "units/platform/state/modules").iterdir()):
            sources.extend(sorted((module / "fragments").glob("*.Containerfile")))
        assert old is not None and new is not None
        for source in sources:
            text = source.read_text(encoding="utf-8")
            if old in text:
                source.write_text(text.replace(old, new), encoding="utf-8")
                return
        raise AssertionError(f"{old!r} not in tang containerfile sources")
    path = tree / relative
    if old is None and new is None:
        path.unlink()
        return
    assert old is not None and new is not None
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{old!r} not in {relative}"
    path.write_text(text.replace(old, new), encoding="utf-8")


@pytest.mark.parametrize(
    ("description", "invariant", "relative", "old", "new"),
    MUTATIONS,
    ids=[mutation[0] for mutation in MUTATIONS],
)
def test_checker_refuses_every_reverted_invariant(
    repo_root: Path,
    tmp_path: Path,
    description: str,
    invariant: str,
    relative: str,
    old: str | None,
    new: str | None,
) -> None:
    del description
    tree = make_fixture(repo_root, tmp_path / "tree")
    apply_mutation(tree, relative, old, new)
    proc = run_tang_check(tree)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    lines = proc.stdout.splitlines()
    assert f"FAIL {invariant}" in lines, (
        f"mutation was not refused by {invariant!r}:\n{proc.stdout}\n{proc.stderr}"
    )
