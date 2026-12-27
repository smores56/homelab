"""Offline checks for the one operator step on a fresh edge."""

from __future__ import annotations

import grp
import json
import os
import pwd
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
COMMIT = "0123456789abcdef0123456789abcdef01234567"
NODE_ID = "nAbCdEf123CNTRL"
MODULE = REPO / "packages/control/src/homelab/control/operate/edge_bootstrap.py"


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture(scope="module")
def ids(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("ids")
    uid0 = root / "uid0"
    nonroot = root / "nonroot"
    for directory, value in ((uid0, "0"), (nonroot, "1000")):
        directory.mkdir()
        write_executable(directory / "id", f'#!/usr/bin/env bash\nprintf "{value}\\n"\n')
    return {"uid0": uid0, "nonroot": nonroot}


@pytest.fixture(scope="module")
def kit(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if shutil.which("ssh-keygen") is None:
        pytest.skip("ssh-keygen is not installed")
    root = tmp_path_factory.mktemp("kit")
    root.chmod(0o700)
    key = root / "ssh_host_ed25519_key"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "kit", "-f", str(key)],
        check=True,
    )
    return key


class EdgeHarness:
    def __init__(
        self,
        tmp_path: Path,
        ids: dict[str, Path],
        kit: Path,
    ) -> None:
        self.tmp = tmp_path
        self.ids = ids
        self.kit = kit
        self.work = tmp_path
        self.log = tmp_path / "log"
        self.bin = tmp_path / "bin"
        self.deploy_secrets = tmp_path / "etc/homelab"
        self.state_dir = tmp_path / "var/lib/homelab"
        self.caddy_dir = tmp_path / "etc/caddy"
        self.caddy_config = tmp_path / "var/lib/materia/components/gateway/Caddyfile"
        self.ssh_dir = tmp_path / "etc/ssh"
        self.caddy_home = tmp_path / "var/lib/caddy"
        self.caddy_group = grp.getgrgid(os.getgid()).gr_name
        self.caddy_user = pwd.getpwuid(os.getuid()).pw_name
        self.log.mkdir()
        self.bin.mkdir()
        self._install_stubs()
        self.tailscale_doc = tmp_path / "tailscale.json"
        self.write_tailscale("Running", NODE_ID)

    def _install_stubs(self) -> None:
        write_executable(
            self.bin / "systemctl",
            r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_LOG/systemctl-calls"
exit "${STUB_SYSTEMCTL_EXIT:-0}"
""",
        )
        write_executable(
            self.bin / "podman",
            r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_LOG/podman-calls"
printf '%s\n' "$@" >>"$FAKE_LOG/podman-args"
exit "${STUB_CADDY_EXIT:-0}"
""",
        )
        write_executable(
            self.bin / "tailscale",
            r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_LOG/tailscale-calls"
cat "${FAKE_TAILSCALE_DOC:?}"
""",
        )
        for name in ("systemctl-calls", "podman-calls", "podman-args", "tailscale-calls"):
            (self.log / name).write_text("", encoding="utf-8")

    def write_tailscale(self, state: str, node_id: str) -> None:
        self.tailscale_doc.write_text(
            json.dumps({"BackendState": state, "Self": {"ID": node_id, "HostName": "smoresnet"}}),
            encoding="utf-8",
        )

    def base_env(self) -> dict[str, str]:
        return {
            "PYTHONPATH": str(REPO / "packages/control/src"),
            "FAKE_LOG": str(self.log),
            "FAKE_TAILSCALE_DOC": str(self.tailscale_doc),
            "DEPLOY_STATE_DIR": str(self.tmp / "deploy-state"),
            "DEPLOY_LOCK_FILE": str(self.tmp / "deploy.lock"),
            "DEPLOY_SECRETS_DIR": str(self.deploy_secrets),
            "EDGE_STATE_DIR": str(self.state_dir),
            "EDGE_CADDY_DIR": str(self.caddy_dir),
            "EDGE_CADDY_CONFIG": str(self.caddy_config),
            "EDGE_SSH_DIR": str(self.ssh_dir),
            "EDGE_CADDY_GROUP": self.caddy_group,
            "EDGE_CADDY_USER": self.caddy_user,
            "EDGE_CADDY_HOME": str(self.caddy_home),
            "PODMAN_BIN": str(self.bin / "podman"),
            "CADDY_IMAGE": "docker.io/library/caddy:2",
            "EDGE_TAILNET_WAIT": "0",
            "SMORTRESS_FQDN": "smortress.stonecat-jazz.ts.net",
            "EDGE_ACME_EMAIL": "ops@example.com",
        }

    def bootstrap(
        self,
        doc: str,
        *args: str,
        nonroot: bool = False,
        **overrides: str,
    ) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, **self.base_env(), **overrides}
        ids = self.ids["nonroot" if nonroot else "uid0"]
        env["PATH"] = f"{ids}:{self.bin}:{os.environ['PATH']}"
        return subprocess.run(
            [sys.executable, "-m", "homelab.control.cli", "edge-bootstrap", *args],
            cwd=REPO,
            env=env,
            input=doc + "\n",
            capture_output=True,
            text=True,
            check=False,
        )

    def run_ok(
        self,
        doc: str,
        *args: str,
        nonroot: bool = False,
        **overrides: str,
    ) -> subprocess.CompletedProcess[str]:
        proc = self.bootstrap(doc, *args, nonroot=nonroot, **overrides)
        assert proc.returncode == 0, combined(proc)
        return proc

    def log_text(self, name: str) -> str:
        return (self.log / name).read_text(encoding="utf-8")

    def wrote_nothing(self) -> None:
        assert not self.deploy_secrets.exists()
        assert not (self.caddy_dir / "site.env").exists()
        assert not self.ssh_dir.exists()
        assert self.log_text("systemctl-calls") == ""


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def standard_document() -> str:
    return ""


def mode_of(path: Path) -> str:
    return oct(stat.S_IMODE(path.stat().st_mode))[2:]


def group_of(path: Path) -> str:
    return grp.getgrgid(path.stat().st_gid).gr_name


@pytest.fixture
def edge(tmp_path: Path, ids: dict[str, Path], kit: Path) -> EdgeHarness:
    return EdgeHarness(tmp_path, ids, kit)


def test_non_root_caller_is_refused_before_anything_is_written(edge: EdgeHarness) -> None:
    proc = edge.bootstrap(standard_document(), "--host-key", str(edge.kit), nonroot=True)
    assert proc.returncode != 0
    assert "run as root" in combined(proc)
    edge.wrote_nothing()


def test_fqdn_with_no_tailnet_domain_is_refused(edge: EdgeHarness) -> None:
    proc = edge.bootstrap(
        standard_document(),
        "--host-key",
        str(edge.kit),
        SMORTRESS_FQDN="smoresnet",
    )
    assert proc.returncode != 0
    assert "SMORTRESS_FQDN 'smoresnet' has no tailnet domain" in combined(proc)
    edge.wrote_nothing()


def test_missing_acme_email_is_refused(edge: EdgeHarness) -> None:
    proc = edge.bootstrap(
        standard_document(),
        "--host-key",
        str(edge.kit),
        EDGE_ACME_EMAIL="",
    )
    assert proc.returncode != 0
    assert "set EDGE_ACME_EMAIL" in combined(proc)
    edge.wrote_nothing()


def test_site_env_carries_upstreams_derived_from_tailnet_domain(edge: EdgeHarness) -> None:
    edge.run_ok(standard_document(), "--host-key", str(edge.kit))
    text = (edge.caddy_dir / "site.env").read_text(encoding="utf-8")
    values = dict(line.split("=", 1) for line in text.splitlines())
    assert values["IMMICH_UPSTREAM"] == "https://immich.stonecat-jazz.ts.net"
    assert values["OPDS_UPSTREAM"] == "https://opds.stonecat-jazz.ts.net"
    assert values["WALLPAPERS_UPSTREAM"] == "https://wallpapers.stonecat-jazz.ts.net"
    assert values["SMORTRESS_FQDN"] == "smortress.stonecat-jazz.ts.net"
    assert values["EDGE_ACME_EMAIL"] == "ops@example.com"


def test_site_env_is_0640_root_group(edge: EdgeHarness) -> None:
    module_text = MODULE.read_text(encoding="utf-8")
    assert '"EDGE_CADDY_GROUP", "1000"' in module_text
    assert '"EDGE_CADDY_USER", "1000"' in module_text
    edge.run_ok(standard_document(), "--host-key", str(edge.kit))
    site = edge.caddy_dir / "site.env"
    assert mode_of(site) == "640"
    assert group_of(site) == edge.caddy_group


def test_caddy_validates_before_replacing_site_env(edge: EdgeHarness) -> None:
    proc = edge.bootstrap(
        standard_document(),
        "--host-key",
        str(edge.kit),
        STUB_CADDY_EXIT="1",
    )
    assert proc.returncode != 0
    assert f"refused {edge.caddy_config}" in combined(proc)
    assert not (edge.caddy_dir / "site.env").exists()
    assert "restart caddy" not in edge.log_text("systemctl-calls").splitlines()


def test_validated_values_are_the_ones_about_to_be_installed(edge: EdgeHarness) -> None:
    edge.run_ok(standard_document(), "--host-key", str(edge.kit))
    args = edge.log_text("podman-args").splitlines()
    for value in (
        "SMORTRESS_FQDN=smortress.stonecat-jazz.ts.net",
        "EDGE_ACME_EMAIL=ops@example.com",
        "IMMICH_UPSTREAM=https://immich.stonecat-jazz.ts.net",
        "OPDS_UPSTREAM=https://opds.stonecat-jazz.ts.net",
        "WALLPAPERS_UPSTREAM=https://wallpapers.stonecat-jazz.ts.net",
    ):
        assert value in args
    calls = edge.log_text("podman-calls").splitlines()
    assert len(calls) == 1
    call = calls[0]
    assert "--pull=missing" in call
    assert "--network=none" in call
    assert "--security-opt label=disable" in call
    assert f"--volume {edge.caddy_config}:{edge.caddy_config}:ro" in call
    assert "--entrypoint /usr/bin/caddy" in call
    assert "docker.io/library/caddy:2" in call
    assert f"validate --config {edge.caddy_config} --adapter caddyfile" in call


def test_kit_host_key_mismatching_public_key_is_refused(edge: EdgeHarness) -> None:
    work_kit = edge.work / "kit"
    work_kit.mkdir(mode=0o700)
    key = work_kit / "ssh_host_ed25519_key"
    shutil.copy2(edge.kit, key)
    other = edge.work / "other"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "other", "-f", str(other)],
        check=True,
    )
    shutil.copy2(edge.work / "other.pub", work_kit / "ssh_host_ed25519_key.pub")
    proc = edge.bootstrap(standard_document(), "--host-key", str(key))
    assert proc.returncode != 0
    assert "does not match the public key" in combined(proc)
    assert not (edge.ssh_dir / "ssh_host_ed25519_key").exists()
    assert "restart sshd" not in edge.log_text("systemctl-calls").splitlines()


def test_kit_host_key_installed_at_standard_paths_and_sshd_restarted(edge: EdgeHarness) -> None:
    edge.run_ok(standard_document(), "--host-key", str(edge.kit))
    private = edge.ssh_dir / "ssh_host_ed25519_key"
    public = edge.ssh_dir / "ssh_host_ed25519_key.pub"
    assert mode_of(private) == "600"
    assert mode_of(public) == "644"
    assert private.read_bytes() == edge.kit.read_bytes()
    derived = subprocess.run(
        ["ssh-keygen", "-y", "-f", str(edge.kit)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert " ".join(public.read_text(encoding="utf-8").split()[:2]) == " ".join(derived.split()[:2])
    calls = edge.log_text("systemctl-calls")
    assert "restart sshd" in calls
    assert "restart caddy.service" in calls


def test_no_host_key_keeps_what_sshd_generated(edge: EdgeHarness) -> None:
    proc = edge.run_ok(standard_document())
    assert "keeping the host key sshd generated" in combined(proc)
    assert "restart sshd" not in edge.log_text("systemctl-calls")
    assert not (edge.ssh_dir / "ssh_host_ed25519_key").exists()


def test_host_key_path_must_exist(edge: EdgeHarness) -> None:
    absent = edge.work / "absent"
    proc = edge.bootstrap(standard_document(), "--host-key", str(absent))
    assert proc.returncode != 0
    assert f"no host key at {absent}" in combined(proc)


def test_node_id_pinned_from_self_id_not_name(edge: EdgeHarness) -> None:
    edge.run_ok(standard_document(), "--host-key", str(edge.kit))
    node = edge.state_dir / "tailnet-node-id"
    assert node.read_text(encoding="utf-8") == f"{NODE_ID}\n"
    assert mode_of(node) == "600"
    marker = edge.state_dir / "tailscale-enrolled"
    assert marker.is_file()
    assert mode_of(marker) == "600"
    assert not edge.deploy_secrets.exists()


def test_tailnet_not_up_is_refusal_not_silent_skip(edge: EdgeHarness) -> None:
    edge.write_tailscale("NeedsLogin", "")
    proc = edge.bootstrap(standard_document(), "--host-key", str(edge.kit))
    assert proc.returncode != 0
    assert "the tailnet is not up (NeedsLogin)" in combined(proc)
    assert not (edge.state_dir / "tailnet-node-id").exists()


def test_commit_that_is_not_40_hex_is_refused(edge: EdgeHarness) -> None:
    proc = edge.bootstrap(
        standard_document(),
        "--host-key",
        str(edge.kit),
        "--commit",
        "abc123",
    )
    assert proc.returncode != 0
    assert "--commit takes the 40-character commit" in combined(proc)
    edge.wrote_nothing()


def test_summary_names_probe_and_tofu_ordering(edge: EdgeHarness) -> None:
    proc = edge.run_ok(standard_document(), "--host-key", str(edge.kit))
    text = combined(proc)
    assert "probe the public names over TLS" in text
    assert "tofu/state/terraform.tfvars" in text


def test_caddy_home_exists_before_service_restarted(edge: EdgeHarness) -> None:
    edge.bootstrap(standard_document())
    assert edge.caddy_home.is_dir()
    assert mode_of(edge.caddy_home) == "750"
    assert f"{edge.caddy_user}:{edge.caddy_group}" == (
        f"{pwd.getpwuid(edge.caddy_home.stat().st_uid).pw_name}:"
        f"{grp.getgrgid(edge.caddy_home.stat().st_gid).gr_name}"
    )
    assert "restart caddy.service" in edge.log_text("systemctl-calls")


def test_help_and_unknown_flag(edge: EdgeHarness) -> None:
    helped = edge.bootstrap("", "--help")
    assert helped.returncode == 0
    assert "usage: edge-bootstrap" in helped.stderr
    refused = edge.bootstrap("", "--nonsense")
    assert refused.returncode == 2
    assert "usage: edge-bootstrap" in refused.stderr
