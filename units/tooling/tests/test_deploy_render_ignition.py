"""The Ignition renderer validates its inputs and writes the mode its output needs."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.tooling import render_ignition
from homelab.tooling.home_layout import home
from homelab.tooling.render_ignition import FIXTURE_HASH

REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "units/tooling/src/homelab/tooling/render_ignition.py"
EDGE_IMAGE = "ghcr.io/smores56/homelab/edge:latest"
EDGE_DIGEST = "ghcr.io/smores56/homelab/edge@sha256:" + "0" * 64


def write_executable(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


class Butane:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.log_path = path.parent / "butane-calls"
        self.log_path.write_text("", encoding="utf-8")
        write_executable(
            path,
            """#!/usr/bin/env bash
printf '%s\\n' "$*" >>"${BUTANE_LOG:?}"
case $1 in
    --version) printf '%s\\n' "${STUB_BUTANE_VERSION:-butane 0.29.0}" ;;
    --check) exit "${STUB_BUTANE_CHECK_RC:-0}" ;;
    --pretty)
        for last; do :; done
        cat -- "$last"
        ;;
esac
exit 0
""",
        )

    def calls(self) -> list[str]:
        return self.log_path.read_text(encoding="utf-8").splitlines()


@pytest.fixture
def butane(tmp_path: Path) -> Butane:
    return Butane(tmp_path / "bin/butane")


def write_sops(path: Path, *, script: str) -> None:
    write_executable(path, script)


def cli_env(
    butane: Butane, env: dict[str, str] | None = None, remove: tuple[str, ...] = ()
) -> dict[str, str]:
    merged = os.environ.copy()
    merged["PYTHONPATH"] = str(REPO / "units/tooling/src")
    merged["BUTANE"] = str(butane.path)
    merged["BUTANE_LOG"] = str(butane.log_path)
    for key in remove:
        merged.pop(key, None)
    if env:
        merged.update(env)
    return merged


def run_cli(
    args: list[str],
    *,
    env: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "render-ignition", *args],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def test_help_and_unknown_flag_exit_two_with_usage(butane: Butane) -> None:
    helped = run_cli(["--help"], env=cli_env(butane))
    assert helped.returncode == 2
    assert "usage: render-ignition" in helped.stderr
    unknown = run_cli(["--nonsense"], env=cli_env(butane))
    assert unknown.returncode == 2
    assert "usage: render-ignition" in unknown.stderr
    assert butane.calls() == []


def test_missing_butane_fails_before_refusals(tmp_path: Path) -> None:
    env = {
        **os.environ,
        "PYTHONPATH": str(REPO / "units/tooling/src"),
        "BUTANE": "/nonexistent/butane",
    }
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "render-ignition",
            "--no-account",
            "--synthetic",
            "--check",
        ],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "butane is not installed; install butane or set BUTANE" in combined(proc)


def test_edge_refuses_synthetic_and_stock(butane: Butane) -> None:
    synthetic = run_cli(
        ["--no-account", "--synthetic", "--check"],
        env=cli_env(butane, {"EDGE_REF": EDGE_IMAGE}),
    )
    assert synthetic.returncode != 0
    assert "refuses --synthetic" in combined(synthetic)
    stock = run_cli(
        ["--no-account", "--stock", "--check"],
        env=cli_env(butane, {"EDGE_REF": EDGE_IMAGE}),
    )
    assert stock.returncode != 0
    assert "refuses --stock" in combined(stock)
    assert butane.calls() == []


def test_edge_refuses_missing_or_bare_reference(butane: Butane) -> None:
    missing = run_cli(
        ["--no-account", "--check"],
        env=cli_env(butane, remove=("EDGE_REF",)),
    )
    assert missing.returncode != 0
    assert "needs EDGE_REF=" in combined(missing)
    bare = run_cli(
        ["--no-account", "--check"],
        env=cli_env(butane, {"EDGE_REF": "ghcr.io/smores56/homelab/edge"}),
    )
    assert bare.returncode != 0
    assert "<registry>/<repo>:<tag>" in combined(bare)


@pytest.mark.parametrize("reference", [EDGE_IMAGE, EDGE_DIGEST])
def test_edge_output_has_public_mode_and_no_account_hash(
    butane: Butane,
    tmp_path: Path,
    reference: str,
) -> None:
    out = tmp_path / "edge.json"
    proc = run_cli(
        ["--no-account", "--output", str(out)],
        env=cli_env(butane, {"EDGE_REF": reference, "SOPS_BIN": "/bin/false"}),
    )
    assert proc.returncode == 0, combined(proc)
    assert out.exists()
    assert oct(out.stat().st_mode & 0o777) == "0o644"
    text = out.read_text(encoding="utf-8")
    assert "ostree-image-signed:docker://" + reference in text
    assert "$6$" not in text
    digest = hashlib.sha512(out.read_bytes()).hexdigest()
    assert f"wrote {out}" in proc.stderr
    assert f"sha512 {out}: sha512-{digest}" in proc.stderr
    assert (
        "next: pass that value as --ignition-hash on the install line in "
        'units/hosts/edge/runbook.md, "Install the edge from the live ISO"' in proc.stderr
    )


def test_synthetic_check_accepts_and_stock_check_accepts(butane: Butane) -> None:
    check = run_cli(["--synthetic", "--check"], env=cli_env(butane))
    assert check.returncode == 0, combined(check)
    assert "render-ignition: butane accepted" in check.stdout
    stock_check = run_cli(["--synthetic", "--stock", "--check"], env=cli_env(butane))
    assert stock_check.returncode == 0, combined(stock_check)
    assert any(call.startswith("--check --strict --files-dir ") for call in butane.calls())


def test_check_failure_propagates_and_is_not_accepted(butane: Butane) -> None:
    proc = run_cli(
        ["--synthetic", "--check"],
        env=cli_env(butane, {"STUB_BUTANE_CHECK_RC": "7"}),
    )
    assert proc.returncode == 7
    assert "butane accepted" not in combined(proc)


def test_unpinned_butane_warns_but_still_checks(butane: Butane) -> None:
    proc = run_cli(
        ["--synthetic", "--check"],
        env=cli_env(butane, {"STUB_BUTANE_VERSION": "butane 0.28.0"}),
    )
    assert proc.returncode == 0, combined(proc)
    assert "warning: butane is not the pinned 0.29.x" in proc.stderr


def test_synthetic_render_writes_fixture_values_mode_0600(butane: Butane, tmp_path: Path) -> None:
    out = tmp_path / "smortress.ign"
    proc = run_cli(["--synthetic", "--output", str(out)], env=cli_env(butane))
    assert proc.returncode == 0, combined(proc)
    assert oct(out.stat().st_mode & 0o777) == "0o600"
    text = out.read_text(encoding="utf-8")
    assert FIXTURE_HASH in text
    assert "/dev/disk/by-id/nvme-SyntheticDisk" in text
    assert "http://10.0.0.193:7654" in text
    assert "A" * 43 in text
    assert "ghcr.io/smores56/homelab/server@sha256:" + "0" * 64 in text
    assert f"home_dir: '{home('smores')}'" in text
    assert "path: /var/lib/homelab/boot-secrets" in text
    assert "local: units/hosts/server/state/ignition/operator/boot-secrets" in text
    assert "@SMORES_HOME@" not in text
    assert "@SMORES_PASSWORD_HASH@" not in text
    assert "@DISK_BY_ID@" not in text
    assert (
        f"next: sudo coreos-installer install /dev/disk/by-id/nvme-SyntheticDisk "
        f"--ignition-file {out} --append-karg ip=dhcp --append-karg rd.neednet=1" in proc.stderr
    )


def test_synthetic_stock_render_drops_autorebase_units(butane: Butane, tmp_path: Path) -> None:
    out = tmp_path / "stock.ign"
    proc = run_cli(
        ["--synthetic", "--stock", "--output", str(out)],
        env=cli_env(butane),
    )
    assert proc.returncode == 0, combined(proc)
    text = out.read_text(encoding="utf-8")
    assert "# BEGIN AUTOREBASE" not in text
    assert "# END AUTOREBASE" not in text
    assert "rpm-ostree rebase" not in text


def test_missing_output_value_is_refused(butane: Butane) -> None:
    proc = run_cli(["--output"], env=cli_env(butane))
    assert proc.returncode != 0
    assert "--output needs a value" in combined(proc)


def test_renderer_source_only_decrypts_account_hash_and_names_no_stale_passphrase() -> None:
    source = SOURCE.read_text(encoding="utf-8")
    assert source.count('"--decrypt"') == 1
    assert "units/materia/state/secrets/vault.yml" in source
    assert '\'["hosts"]["server"]["smores"]["password_hash"]\'' in source
    for stale in (
        "root-recovery-passphrase",
        "data-recovery-passphrase",
        "@ROOT_RECOVERY_PASSPHRASE@",
        "@DATA_RECOVERY_PASSPHRASE@",
    ):
        assert stale not in source


class FakeRepo:
    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "units/platform/state/hosts.d").mkdir(parents=True)
        (root / "units/platform/state/containers/registries.d").mkdir(parents=True)
        (root / "units/platform/state/ssh/authorized-keys.d").mkdir(parents=True)
        (root / "units/materia/state/secrets").mkdir(parents=True)
        (root / "units/hosts/server/state/ignition/operator").mkdir(parents=True)
        (root / "units/hosts/edge/state/ignition").mkdir(parents=True)
        (root / "units/platform/state/pins.env").write_text(
            "UCORE_TAG=stable\nUCORE_IMAGE=ghcr.io/ublue-os/ucore:${UCORE_TAG}\n",
            encoding="utf-8",
        )
        (root / "units/platform/state/hosts.d/server.env").write_text(
            "IMAGE_REPO=ghcr.io/smores56/homelab/server\n",
            encoding="utf-8",
        )
        (root / "units/platform/state/containers/cosign.pub").write_text(
            "public key\n",
            encoding="utf-8",
        )
        (root / "units/platform/state/containers/registries.d/ghcr.io-homelab.yaml").write_text(
            "registries: []\n",
            encoding="utf-8",
        )
        (root / "units/platform/state/ssh/authorized-keys.d/smores").write_text(
            "ssh-ed25519 operator\n",
            encoding="utf-8",
        )
        (root / "units/platform/state/ssh/authorized-keys.d/warpgate").write_text(
            "ssh-ed25519 warpgate\n",
            encoding="utf-8",
        )
        (root / "units/materia/state/secrets/vault.yml").write_text("hosts: {}\n", encoding="utf-8")
        operator = root / "units/hosts/server/state/ignition/operator"
        (operator / "derived-image").write_text(
            "ghcr.io/smores56/homelab/server:latest\n",
            encoding="utf-8",
        )
        (operator / "disk").write_text(
            "/dev/disk/by-id/nvme-TestDisk\n",
            encoding="utf-8",
        )
        (operator / "tang-thumbprint").write_text("A" * 43 + "\n", encoding="utf-8")
        (operator / "ssh_authorized_keys").write_text(
            "ssh-ed25519 operator\n",
            encoding="utf-8",
        )
        (operator / "boot-secrets").write_bytes(b"FAKEAGE1\noperator-bundle\n")
        self.smortress_template = (
            "variant: fcos\n"
            "users:\n"
            "  - name: root\n"
            "    home_dir: '@SMORES_HOME@'\n"
            "    password_hash: '@SMORES_PASSWORD_HASH@'\n"
            "storage:\n"
            "  disks:\n"
            "    - device: '@DISK_BY_ID@'\n"
            "  clevis:\n"
            "    tang:\n"
            "      - url: '@TANG_URL@'\n"
            "        thumbprint: '@TANG_THUMBPRINT@'\n"
            "  # BEGIN AUTOREBASE\n"
            "  ExecStart=/usr/bin/rpm-ostree rebase --bypass-driver "
            "ostree-unverified-registry:@DERIVED_IMAGE@\n"
            "  # END AUTOREBASE\n"
        )
        (root / "units/hosts/server/state/ignition/smortress.bu").write_text(
            self.smortress_template,
            encoding="utf-8",
        )
        self.edge_template = (
            "variant: fcos\n"
            "inline: smoresnet\n"
            "Executor=/usr/bin/rpm-ostree rebase --bypass-driver "
            "ostree-unverified-registry:@DERIVED_IMAGE@\n"
            "Executor=/usr/bin/rpm-ostree rebase --bypass-driver "
            "ostree-image-signed:docker://@DERIVED_IMAGE@\n"
        )
        (root / "units/hosts/edge/state/ignition/edge.bu").write_text(
            self.edge_template,
            encoding="utf-8",
        )
        write_executable(
            root / "units/platform/state/containers/render-policy.sh",
            "#!/bin/sh\nprintf '{\"transports\":{}}\\n'\n",
        )


@pytest.fixture
def fake_repo(tmp_path: Path) -> FakeRepo:
    return FakeRepo(tmp_path / "repo")


def run_direct(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    repo: FakeRepo,
    butane: Butane,
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    remove: tuple[str, ...] = (),
) -> tuple[int, str, str]:
    monkeypatch.setattr(render_ignition, "repo_root", lambda: repo.root)
    monkeypatch.setenv("BUTANE", str(butane.path))
    monkeypatch.setenv("BUTANE_LOG", str(butane.log_path))
    for key in ("SOPS_BIN", "EDGE_REF"):
        monkeypatch.delenv(key, raising=False)
    for key in remove:
        monkeypatch.delenv(key, raising=False)
    if env:
        for key, value in env.items():
            monkeypatch.setenv(key, value)
    capsys.readouterr()
    rc = render_ignition.command(args)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def test_real_mode_check_uses_fixture_hash_when_sops_cannot_decrypt(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_repo: FakeRepo,
    butane: Butane,
    tmp_path: Path,
) -> None:
    sops = tmp_path / "sops-fail"
    write_executable(sops, "#!/bin/sh\nprintf 'sops: no identity\\n' >&2\nexit 1\n")
    rc, out, err = run_direct(
        monkeypatch,
        capsys,
        fake_repo,
        butane,
        ["--check"],
        env={"SOPS_BIN": str(sops)},
    )
    assert rc == 0
    assert (
        "warning: could not read the account hash from units/materia/state/secrets/vault.yml" in err
    )
    assert "warning: --check validates the template with a fixture hash" in err
    assert "render-ignition: butane accepted" in out


def test_real_mode_render_extracts_the_host_account_hash_from_the_central_vault(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_repo: FakeRepo,
    butane: Butane,
    tmp_path: Path,
) -> None:
    log = tmp_path / "sops.args"
    sops = tmp_path / "sops-ok"
    write_executable(
        sops,
        f"#!/bin/sh\nprintf '%s\\n' \"$@\" >'{log}'\nprintf '%s\\n' '{FIXTURE_HASH}'\n",
    )
    out_path = tmp_path / "smortress.ign"
    rc, out, err = run_direct(
        monkeypatch,
        capsys,
        fake_repo,
        butane,
        ["--output", str(out_path)],
        env={"SOPS_BIN": str(sops)},
    )
    assert rc == 0, err
    assert out_path.exists()
    assert FIXTURE_HASH in out_path.read_text(encoding="utf-8")
    assert FIXTURE_HASH not in out + err
    args = log.read_text(encoding="utf-8").splitlines()
    assert args[:4] == [
        "--decrypt",
        "--extract",
        '["hosts"]["server"]["smores"]["password_hash"]',
        str(fake_repo.root / "units/materia/state/secrets/vault.yml"),
    ]


def test_real_mode_render_refuses_when_sops_cannot_decrypt(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_repo: FakeRepo,
    butane: Butane,
    tmp_path: Path,
) -> None:
    sops = tmp_path / "sops-fail"
    write_executable(
        sops,
        "#!/bin/sh\nprintf 'sops: no identity\\n' >&2\nexit 1\n",
    )
    out_path = tmp_path / "smortress.ign"
    rc, _out, err = run_direct(
        monkeypatch,
        capsys,
        fake_repo,
        butane,
        ["--output", str(out_path)],
        env={"SOPS_BIN": str(sops)},
    )
    assert rc == 1
    assert "  sops: no identity" in err
    assert "cannot read the smores password hash from units/materia/state/secrets/vault.yml" in err
    assert not out_path.exists()


def test_operator_file_is_required_before_reading_values(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_repo: FakeRepo,
    butane: Butane,
    tmp_path: Path,
) -> None:
    disk = fake_repo.root / "units/hosts/server/state/ignition/operator/disk"
    disk.unlink()
    sops = tmp_path / "sops"
    write_executable(sops, "#!/bin/sh\nexit 0\n")
    rc, _out, err = run_direct(
        monkeypatch,
        capsys,
        fake_repo,
        butane,
        ["--check"],
        env={"SOPS_BIN": str(sops)},
    )
    assert rc == 1
    assert f"missing or empty operator file: {disk}" in err


def test_ignition_render_requires_the_encrypted_boot_bundle_input(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_repo: FakeRepo,
    butane: Butane,
    tmp_path: Path,
) -> None:
    bundle = fake_repo.root / "units/hosts/server/state/ignition/operator/boot-secrets"
    bundle.unlink()
    sops = tmp_path / "sops"
    write_executable(sops, "#!/bin/sh\nexit 0\n")
    rc, _out, err = run_direct(
        monkeypatch,
        capsys,
        fake_repo,
        butane,
        ["--check"],
        env={"SOPS_BIN": str(sops)},
    )
    assert rc == 1
    assert f"missing or empty operator file: {bundle}" in err


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("@SMORES_PASSWORD_HASH@\n", "carries an account hash placeholder"),
        ("home_dir: '@SMORES_HOME@'\n", "unsubstituted placeholder remains"),
    ],
)
def test_edge_template_refuses_account_and_home_placeholders(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_repo: FakeRepo,
    butane: Butane,
    tmp_path: Path,
    line: str,
    message: str,
) -> None:
    template = fake_repo.root / "units/hosts/edge/state/ignition/edge.bu"
    template.write_text(template.read_text(encoding="utf-8") + line, encoding="utf-8")
    out_path = tmp_path / "edge.json"
    rc, _out, err = run_direct(
        monkeypatch,
        capsys,
        fake_repo,
        butane,
        ["--no-account", "--output", str(out_path)],
        env={"EDGE_REF": EDGE_IMAGE},
    )
    assert rc == 1
    assert message in err
    assert not out_path.exists()


def test_unsubstituted_placeholder_is_named_and_refused(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_repo: FakeRepo,
    butane: Butane,
    tmp_path: Path,
) -> None:
    template = fake_repo.root / "units/hosts/server/state/ignition/smortress.bu"
    template.write_text(
        template.read_text(encoding="utf-8") + "unknown: '@UNKNOWN@'\n",
        encoding="utf-8",
    )
    out_path = tmp_path / "smortress.ign"
    rc, _out, err = run_direct(
        monkeypatch,
        capsys,
        fake_repo,
        butane,
        ["--synthetic", "--output", str(out_path)],
    )
    assert rc == 1
    assert "unsubstituted placeholder remains" in err
    assert "@UNKNOWN@" in err
    assert not out_path.exists()
