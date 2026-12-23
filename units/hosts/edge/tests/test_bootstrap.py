"""Behavior tests for the edge bootstrap operator command."""

from __future__ import annotations

import grp
import json
import os
import pwd
import shutil
import stat
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

COMMIT = "0123456789abcdef0123456789abcdef01234567"
NODE_ID = "nAbCdEf123CNTRL"
AUTHKEY = "tskey-auth-kTestKeyCNTRL-abcdefghijklmnop"
ROTATED_KEY = "tskey-auth-kRotatedCNTRL-abcdefghijklmnop"
ToolingCall = Callable[..., subprocess.CompletedProcess[str]]


@dataclass
class BootstrapEnv:
    work: Path
    log: Path
    env: dict[str, str]
    uid0: Path
    nonroot: Path
    fake_bin: Path

    @property
    def secrets_dir(self) -> Path:
        return Path(self.env["DEPLOY_SECRETS_DIR"])

    @property
    def caddy_dir(self) -> Path:
        return Path(self.env["EDGE_CADDY_DIR"])

    @property
    def caddy_config(self) -> Path:
        return Path(self.env["EDGE_CADDY_CONFIG"])

    @property
    def ssh_dir(self) -> Path:
        return Path(self.env["EDGE_SSH_DIR"])

    @property
    def state_dir(self) -> Path:
        return Path(self.env["EDGE_STATE_DIR"])


def _script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture(scope="module")
def fake_bin(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, Path]:
    root = tmp_path_factory.mktemp("edge-bootstrap-bin")
    bin_dir = root / "bin"
    _script(
        bin_dir / "systemctl",
        """#!/bin/sh
if [ -s "${FAKE_AUTHKEY:-/nonexistent}" ]; then auth=yes; else auth=no; fi
printf '%s auth=%s\\n' "$*" "$auth" >>"$FAKE_LOG/systemctl-calls"
exit "${STUB_SYSTEMCTL_EXIT:-0}"
""",
    )
    _script(
        bin_dir / "podman",
        """#!/bin/sh
printf '%s\\n' "$*" >>"$FAKE_LOG/podman-calls"
printf '%s\\n' "$@" >>"$FAKE_LOG/podman-args"
exit "${STUB_CADDY_EXIT:-0}"
""",
    )
    _script(
        bin_dir / "tailscale",
        """#!/bin/sh
printf '%s\\n' "$*" >>"$FAKE_LOG/tailscale-calls"
cat "${FAKE_TAILSCALE_DOC:?}"
""",
    )
    uid0 = root / "uid0"
    nonroot = root / "nonroot"
    _script(uid0 / "id", "#!/bin/sh\nprintf '0\\n'\n")
    _script(nonroot / "id", "#!/bin/sh\nprintf '1000\\n'\n")
    return bin_dir, uid0, nonroot


@pytest.fixture(scope="module")
def kit_key(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if shutil.which("ssh-keygen") is None:
        pytest.skip("ssh-keygen is not installed")
    directory = tmp_path_factory.mktemp("kit")
    path = directory / "ssh_host_ed25519_key"
    proc = subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "kit", "-f", str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        pytest.skip(f"ssh-keygen could not generate a test key: {proc.stderr}")
    return path


@pytest.fixture
def bootstrap_env(
    tmp_path: Path,
    fake_bin: tuple[Path, Path, Path],
) -> BootstrapEnv:
    bin_dir, uid0, nonroot = fake_bin
    work = tmp_path
    log = work / "log"
    log.mkdir()
    for name in (
        "systemctl-calls",
        "podman-calls",
        "podman-args",
        "bootc-calls",
        "ostree-calls",
        "tailscale-calls",
    ):
        (log / name).write_text("", encoding="utf-8")
    tailscale_doc = work / "tailscale.json"
    tailscale_doc.write_text(
        json.dumps({"BackendState": "Running", "Self": {"ID": NODE_ID, "HostName": "smoresnet"}}),
        encoding="utf-8",
    )
    env = os.environ.copy()
    env.update(
        {
            "FAKE_LOG": str(log),
            "DEPLOY_STATE_DIR": str(work / "deploy-state"),
            "DEPLOY_LOCK_FILE": str(work / "deploy.lock"),
            "DEPLOY_SECRETS_DIR": str(work / "etc/homelab"),
            "EDGE_STATE_DIR": str(work / "var/lib/homelab"),
            "EDGE_CADDY_DIR": str(work / "etc/caddy"),
            "EDGE_CADDY_CONFIG": str(work / "var/lib/materia/components/gateway/Caddyfile"),
            "EDGE_SSH_DIR": str(work / "etc/ssh"),
            "EDGE_CADDY_GROUP": grp.getgrgid(os.getgid()).gr_name,
            "EDGE_CADDY_USER": pwd.getpwuid(os.getuid()).pw_name,
            "EDGE_CADDY_HOME": str(work / "var/lib/caddy"),
            "EDGE_TAILNET_WAIT": "0",
            "SMORTRESS_FQDN": "smortress.stonecat-jazz.ts.net",
            "EDGE_ACME_EMAIL": "ops@example.com",
            "FAKE_AUTHKEY": str(work / "etc/homelab/tailscale-authkey"),
            "FAKE_TAILSCALE_DOC": str(tailscale_doc),
            "PATH": f"{uid0}:{bin_dir}:{os.environ['PATH']}",
        }
    )
    return BootstrapEnv(
        work=work,
        log=log,
        env=env,
        uid0=uid0,
        nonroot=nonroot,
        fake_bin=bin_dir,
    )


def _document(authkey: str = AUTHKEY) -> str:
    return f"TS_AUTHKEY={authkey}\n"


def _bootstrap(
    bootstrap_env: BootstrapEnv,
    run_tooling: ToolingCall,
    document: str,
    *args: str,
    nonroot: bool = False,
    env_overrides: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(bootstrap_env.env)
    if nonroot:
        env["PATH"] = f"{bootstrap_env.nonroot}:{bootstrap_env.fake_bin}:{os.environ['PATH']}"
    if env_overrides:
        env.update(env_overrides)
    return run_tooling(["edge-bootstrap", *args], input_text=document, env=env)


def _assert_wrote_nothing(bootstrap_env: BootstrapEnv) -> None:
    assert not bootstrap_env.secrets_dir.exists()
    assert not (bootstrap_env.caddy_dir / "site.env").exists()
    assert not bootstrap_env.ssh_dir.exists()
    assert (bootstrap_env.log / "systemctl-calls").read_text(encoding="utf-8") == ""


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _assert_ok(proc: subprocess.CompletedProcess[str]) -> None:
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_nonroot_caller_refused_before_writing(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document(),
        "--host-key",
        str(kit_key),
        nonroot=True,
    )
    assert proc.returncode != 0
    assert "run as root" in proc.stdout + proc.stderr
    _assert_wrote_nothing(bootstrap_env)


def test_fqdn_without_tailnet_domain_refused(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document(),
        "--host-key",
        str(kit_key),
        env_overrides={"SMORTRESS_FQDN": "smoresnet"},
    )
    assert proc.returncode != 0
    assert "SMORTRESS_FQDN 'smoresnet' has no tailnet domain" in proc.stdout + proc.stderr
    _assert_wrote_nothing(bootstrap_env)


def test_missing_acme_email_refused(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document(),
        "--host-key",
        str(kit_key),
        env_overrides={"EDGE_ACME_EMAIL": ""},
    )
    assert proc.returncode != 0
    assert "set EDGE_ACME_EMAIL" in proc.stdout + proc.stderr
    _assert_wrote_nothing(bootstrap_env)


def test_site_env_derives_three_upstreams(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    site_env = (bootstrap_env.caddy_dir / "site.env").read_text(encoding="utf-8")
    assert "IMMICH_UPSTREAM=https://immich.stonecat-jazz.ts.net" in site_env
    assert "OPDS_UPSTREAM=https://opds.stonecat-jazz.ts.net" in site_env
    assert "WALLPAPERS_UPSTREAM=https://wallpapers.stonecat-jazz.ts.net" in site_env
    assert "SMORTRESS_FQDN=smortress.stonecat-jazz.ts.net" in site_env
    assert "EDGE_ACME_EMAIL=ops@example.com" in site_env


def test_site_env_mode_and_group(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    site_env = bootstrap_env.caddy_dir / "site.env"
    assert _mode(site_env) == 0o640
    assert site_env.group() == grp.getgrgid(os.getgid()).gr_name


def test_caddy_validates_before_replacing_env_file(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document(),
        "--host-key",
        str(kit_key),
        env_overrides={"STUB_CADDY_EXIT": "1"},
    )
    assert proc.returncode != 0
    assert f"refused {bootstrap_env.caddy_config}" in proc.stdout + proc.stderr
    assert not (bootstrap_env.caddy_dir / "site.env").exists()
    systemctl = (bootstrap_env.log / "systemctl-calls").read_text(encoding="utf-8")
    assert "restart caddy" not in systemctl


def test_validated_values_are_about_to_be_installed(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    args = (bootstrap_env.log / "podman-args").read_text(encoding="utf-8").splitlines()
    assert "SMORTRESS_FQDN=smortress.stonecat-jazz.ts.net" in args
    assert "EDGE_ACME_EMAIL=ops@example.com" in args
    assert "IMMICH_UPSTREAM=https://immich.stonecat-jazz.ts.net" in args
    assert "OPDS_UPSTREAM=https://opds.stonecat-jazz.ts.net" in args
    assert "WALLPAPERS_UPSTREAM=https://wallpapers.stonecat-jazz.ts.net" in args
    calls = (bootstrap_env.log / "podman-calls").read_text(encoding="utf-8").splitlines()
    assert len(calls) == 1
    call = calls[0]
    assert "--pull=missing" in call
    assert "--network=none" in call
    assert "--security-opt label=disable" in call
    assert f"--volume {bootstrap_env.caddy_config}:{bootstrap_env.caddy_config}:ro" in call
    assert "--entrypoint /usr/bin/caddy" in call
    assert "docker.io/library/caddy:2" in call
    assert f"validate --config {bootstrap_env.caddy_config} --adapter caddyfile" in call


def test_bad_auth_key_resolved_before_writing(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        "TS_AUTHKEY=not-a-key\n",
        "--host-key",
        str(kit_key),
    )
    assert proc.returncode != 0
    assert "TS_AUTHKEY is not a tailnet auth key" in proc.stdout + proc.stderr
    _assert_wrote_nothing(bootstrap_env)


def test_document_never_reaches_argv(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    for logfile in bootstrap_env.log.iterdir():
        assert AUTHKEY not in logfile.read_text(encoding="utf-8")


def test_join_key_written_root_only(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    key = bootstrap_env.secrets_dir / "tailscale-authkey"
    assert _mode(key) == 0o600
    assert _mode(bootstrap_env.secrets_dir) == 0o700
    assert not (bootstrap_env.secrets_dir / "notifications").exists()


def test_key_written_in_reader_shape(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    key = bootstrap_env.secrets_dir / "tailscale-authkey"
    assert key.read_text(encoding="utf-8") == AUTHKEY + "\n"
    assert not (bootstrap_env.secrets_dir / "webhook-secret.yaml").exists()
    assert not (bootstrap_env.secrets_dir / "notifications").exists()


def test_rerun_leaves_secret_alone(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    second = _bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key))
    _assert_ok(second)
    assert "already holds this value; left alone" in second.stdout


def test_different_secret_refused_without_force(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document(ROTATED_KEY),
        "--host-key",
        str(kit_key),
    )
    assert proc.returncode != 0
    assert "--force rotates a secret" in proc.stdout + proc.stderr
    key = bootstrap_env.secrets_dir / "tailscale-authkey"
    assert key.read_text(encoding="utf-8") == AUTHKEY + "\n"


def test_force_rotates_secret(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    _assert_ok(
        _bootstrap(
            bootstrap_env,
            run_tooling,
            _document(ROTATED_KEY),
            "--force",
            "--host-key",
            str(kit_key),
        )
    )
    key = bootstrap_env.secrets_dir / "tailscale-authkey"
    assert key.read_text(encoding="utf-8") == ROTATED_KEY + "\n"


def test_omitted_secret_refused_without_existing_file(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(bootstrap_env, run_tooling, "", "--host-key", str(kit_key))
    assert proc.returncode != 0
    assert "stdin is missing TS_AUTHKEY" in proc.stdout + proc.stderr
    _assert_wrote_nothing(bootstrap_env)


def test_retired_webhook_keys_refused_by_name(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document() + "WEBHOOK_SECRET=deadbeef\n",
        "--host-key",
        str(kit_key),
    )
    assert proc.returncode != 0
    assert "'WEBHOOK_SECRET' is not one of" in proc.stdout + proc.stderr
    _assert_wrote_nothing(bootstrap_env)


def test_blank_secret_refused_without_echo(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        "TS_AUTHKEY=\n",
        "--host-key",
        str(kit_key),
    )
    assert proc.returncode != 0
    assert "TS_AUTHKEY is blank" in proc.stdout + proc.stderr
    _assert_wrote_nothing(bootstrap_env)
    second = _bootstrap(bootstrap_env, run_tooling, AUTHKEY + "\n", "--host-key", str(kit_key))
    assert second.returncode != 0
    assert "a stdin line is not KEY=value" in second.stdout + second.stderr
    assert AUTHKEY not in second.stdout + second.stderr


def test_unknown_or_repeated_stdin_key_refused(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document() + "WHATEVER=1\n",
        "--host-key",
        str(kit_key),
    )
    assert proc.returncode != 0
    assert "'WHATEVER' is not one of" in proc.stdout + proc.stderr
    repeated = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document() + "TS_AUTHKEY=tskey-auth-x-y\n",
        "--host-key",
        str(kit_key),
    )
    assert repeated.returncode != 0
    assert "TS_AUTHKEY appears twice" in repeated.stdout + repeated.stderr


def test_join_unit_started_after_key_exists(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    calls = (bootstrap_env.log / "systemctl-calls").read_text(encoding="utf-8").splitlines()
    assert "start tailscale-up.service auth=yes" in calls


def test_mismatched_kit_host_key_refused(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    kit_dir = bootstrap_env.work / "kit"
    kit_dir.mkdir(mode=0o700)
    shutil.copyfile(kit_key, kit_dir / "ssh_host_ed25519_key")
    (kit_dir / "ssh_host_ed25519_key").chmod(0o600)
    other = bootstrap_env.work / "other"
    proc = subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "other", "-f", str(other)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    shutil.copyfile(other.with_suffix(".pub"), kit_dir / "ssh_host_ed25519_key.pub")
    result = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document(),
        "--host-key",
        str(kit_dir / "ssh_host_ed25519_key"),
    )
    assert result.returncode != 0
    assert "does not match the public key" in result.stdout + result.stderr
    assert not (bootstrap_env.ssh_dir / "ssh_host_ed25519_key").exists()
    calls = (bootstrap_env.log / "systemctl-calls").read_text(encoding="utf-8")
    assert "restart sshd " not in calls


def test_kit_host_key_installed_and_services_restarted(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    private = bootstrap_env.ssh_dir / "ssh_host_ed25519_key"
    public = bootstrap_env.ssh_dir / "ssh_host_ed25519_key.pub"
    assert _mode(private) == 0o600
    assert _mode(public) == 0o644
    assert private.read_bytes() == kit_key.read_bytes()
    derived = subprocess.run(
        ["ssh-keygen", "-y", "-f", str(kit_key)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    public_fields = public.read_text(encoding="utf-8").split()
    assert public_fields[:2] == derived[:2]
    calls = (bootstrap_env.log / "systemctl-calls").read_text(encoding="utf-8")
    assert "restart sshd " in calls
    assert "restart caddy.service " in calls


def test_no_host_key_keeps_sshd_generated(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall
) -> None:
    proc = _bootstrap(bootstrap_env, run_tooling, _document())
    _assert_ok(proc)
    assert "keeping the host key sshd generated" in proc.stdout
    calls = (bootstrap_env.log / "systemctl-calls").read_text(encoding="utf-8")
    assert "restart sshd" not in calls
    assert not (bootstrap_env.ssh_dir / "ssh_host_ed25519_key").exists()


def test_missing_host_key_path_refused(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall
) -> None:
    absent = bootstrap_env.work / "absent"
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document(),
        "--host-key",
        str(absent),
    )
    assert proc.returncode != 0
    assert f"no host key at {absent}" in proc.stdout + proc.stderr


def test_node_id_pinned_from_self_id(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    _assert_ok(_bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key)))
    node_id = bootstrap_env.state_dir / "tailnet-node-id"
    assert node_id.read_text(encoding="utf-8") == NODE_ID + "\n"
    assert _mode(node_id) == 0o600


def test_tailnet_down_is_refusal(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    tailscale_doc = Path(bootstrap_env.env["FAKE_TAILSCALE_DOC"])
    tailscale_doc.write_text(
        json.dumps({"BackendState": "NeedsLogin", "Self": {"ID": "", "HostName": "smoresnet"}}),
        encoding="utf-8",
    )
    proc = _bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key))
    assert proc.returncode != 0
    assert "the tailnet is not up (NeedsLogin)" in proc.stdout + proc.stderr
    assert not (bootstrap_env.state_dir / "tailnet-node-id").exists()


def test_bad_commit_refused(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(
        bootstrap_env,
        run_tooling,
        _document(),
        "--host-key",
        str(kit_key),
        "--commit",
        "abc123",
    )
    assert proc.returncode != 0
    assert "--commit takes the 40-character commit" in proc.stdout + proc.stderr
    _assert_wrote_nothing(bootstrap_env)


def test_summary_names_probe_and_tofu_ordering(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall, kit_key: Path
) -> None:
    proc = _bootstrap(bootstrap_env, run_tooling, _document(), "--host-key", str(kit_key))
    _assert_ok(proc)
    assert "probe the public names" in proc.stdout
    assert "units/tofu/state/terraform.tfvars" in proc.stdout


def test_caddy_home_exists_before_restart(
    bootstrap_env: BootstrapEnv, run_tooling: ToolingCall
) -> None:
    proc = _bootstrap(bootstrap_env, run_tooling, _document())
    _assert_ok(proc)
    home = Path(bootstrap_env.env["EDGE_CADDY_HOME"])
    assert home.is_dir()
    assert _mode(home) == 0o750
    assert home.stat().st_uid == os.getuid()
    assert home.stat().st_gid == os.getgid()
    calls = (bootstrap_env.log / "systemctl-calls").read_text(encoding="utf-8")
    assert "restart caddy.service" in calls
