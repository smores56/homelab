"""The boot-plane renderer produces host units and refuses broken templates/facts.

The renderer is the only place a host's boot-plane unit text is produced, so a
value the facts do not supply, a token it does not know, shell syntax it would
have to expand, or an existing base-image unit has to fail the build rather than
ship.
"""

from __future__ import annotations

import difflib
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path("units/platform/src/homelab/platform/render_units.py")
TEMPLATES = Path("units/platform/state/systemd/units")
FACTS = Path("units/platform/state/hosts.d")
HOST_TEMPLATES = {
    "server": ["*.in"],
    "edge": ["*.in"],
    "laptop": ["sysext-*.in", "image-update*.in"],
    "tang": ["image-update*.in", "tailscale-up.service.in", "firewall-tailscale.service.in"],
}


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def run_render(
    repo_root: Path,
    facts: Path,
    templates: Path,
    out: Path,
    script: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(script or repo_root / SCRIPT),
            "--facts",
            str(facts),
            "--templates",
            str(templates),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def render_host(repo_root: Path, tmp_path: Path, host: str, name: str | None = None) -> Path:
    templates = tmp_path / f"units-{host}"
    out = tmp_path / (name or host)
    templates.mkdir(parents=True, exist_ok=True)
    for pattern in HOST_TEMPLATES[host]:
        for source in (repo_root / TEMPLATES).glob(pattern):
            shutil.copy2(source, templates / source.name)
    proc = run_render(repo_root, repo_root / FACTS / f"{host}.env", templates, out)
    assert proc.returncode == 0, combined(proc)
    return out


def fixture_tree(repo_root: Path, tmp_path: Path) -> Path:
    tree = tmp_path / "tree"
    units = tree / "units"
    units.mkdir(parents=True)
    shutil.copy2(repo_root / SCRIPT, tree / "render_units.py")
    shutil.copy2(repo_root / FACTS / "edge.env", tree / "edge.env")
    shutil.copytree(repo_root / TEMPLATES, units, dirs_exist_ok=True)
    return tree


def test_renderer_writes_each_unit_under_the_templates_own_name(repo_root: Path, tmp_path: Path):
    out = tmp_path / "out"
    proc = run_render(repo_root, repo_root / FACTS / "edge.env", repo_root / TEMPLATES, out)
    assert proc.returncode == 0, combined(proc)
    deploy_page = out / "deploy-page@.service"
    assert deploy_page.is_file()
    lines = deploy_page.read_text().splitlines()
    assert "ExecStart=/usr/libexec/deploy-page %i" in lines
    assert "Environment=DEPLOY_PING_SECRET=/etc/homelab/notifications.yaml" in lines


def test_renderer_refuses_to_replace_an_already_installed_unit(repo_root: Path, tmp_path: Path):
    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "deploy-page@.service").write_text("[Unit]\nDescription=the base image's own\n")
    proc = run_render(repo_root, repo_root / FACTS / "edge.env", repo_root / TEMPLATES, existing)
    assert proc.returncode == 2
    assert "deploy-page@.service" in combined(proc)
    assert "already exists" in combined(proc)


def test_server_tailscale_reads_auth_key_from_the_extracted_document(
    repo_root: Path, tmp_path: Path
):
    units = render_host(repo_root, tmp_path, "server")
    lines = (units / "tailscale-up.service").read_text(encoding="utf-8").splitlines()
    shell = next(line for line in lines if line.startswith("ExecStart=/bin/sh -c"))
    assert "s/^auth_key:[[:space:]]*//p" in shell
    assert "authkey" not in shell
    assert "tailscale up" in shell
    assert "/run/homelab/secrets/tailscale.yaml" in shell


def test_plane_differs_only_in_values_a_host_supplies(repo_root: Path, tmp_path: Path):
    outs = {}
    for host in ("server", "edge"):
        outs[host] = render_host(repo_root, tmp_path, host)
    server = (outs["server"] / "deploy-page@.service").read_text().splitlines()
    edge = (outs["edge"] / "deploy-page@.service").read_text().splitlines()
    diff = list(difflib.unified_diff(server, edge, lineterm=""))
    changes = [
        line for line in diff if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
    ]
    assert any("DEPLOY_PING_SECRET=" in line for line in changes)
    # One pair per fact that differs between the hosts: the check key, the
    # document each host stages, and the read-only secret directory.
    assert len(changes) == 6, "\n".join(changes)


def test_daily_update_is_one_bootc_upgrade_and_host_flag(repo_root: Path, tmp_path: Path):
    for host in ("server", "edge"):
        units = render_host(repo_root, tmp_path, host)
        lines = (units / "image-update.service").read_text().splitlines()
        assert "ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto" in lines
    for host in ("laptop", "tang"):
        units = render_host(repo_root, tmp_path, host)
        lines = (units / "image-update.service").read_text().splitlines()
        assert "ExecStart=/usr/bin/bootc upgrade" in lines
    forbidden = re.compile(r"^(ExecStart|ExecStartPre|ExecStartPost)=.*(skopeo|bootc switch)")
    for host in ("server", "edge", "laptop", "tang"):
        text = (tmp_path / host / "image-update.service").read_text()
        assert not any(forbidden.match(line) for line in text.splitlines()), host


def test_update_counts_expected_restart_as_success_and_keeps_failure_table(
    repo_root: Path, tmp_path: Path
):
    for host in ("server", "edge", "laptop", "tang"):
        units = render_host(repo_root, tmp_path, host)
        lines = (units / "image-update.service").read_text().splitlines()
        assert "Type=oneshot" in lines
        assert "SuccessExitStatus=SIGTERM" in lines
        assert "TimeoutStartSec=8000" in lines
        assert not any(
            re.match(r"^SuccessExitStatus=.*(SIGKILL|SIGSEGV|SIGHUP|SIGINT|SIGPIPE)", line)
            for line in lines
        )
    for host in ("server", "edge"):
        lines = (tmp_path / host / "image-update.service").read_text().splitlines()
        assert "ExecStartPost=-/usr/libexec/deploy-page --ok %n" in lines
        assert "OnFailure=deploy-page@%n.service" in lines


def test_every_host_renders_same_update_pair_under_template_names(repo_root: Path, tmp_path: Path):
    for host in ("server", "edge", "laptop", "tang"):
        units = tmp_path / host
        render_host(repo_root, tmp_path, host)
        assert (units / "image-update.service").is_file()
        assert (units / "image-update.timer").is_file()
        timer_lines = (units / "image-update.timer").read_text().splitlines()
        assert "Unit=image-update.service" in timer_lines


def test_timer_is_host_window_persistence_and_jitter(repo_root: Path, tmp_path: Path):
    server = tmp_path / "server"
    tang = tmp_path / "tang"
    render_host(repo_root, tmp_path, "server")
    render_host(repo_root, tmp_path, "tang")
    server_timer = (server / "image-update.timer").read_text().splitlines()
    assert "OnCalendar=*-*-* 03:00:00 America/New_York" in server_timer
    assert not any(re.match(r"^(Persistent|RandomizedDelaySec)=", line) for line in server_timer)
    tang_timer = (tang / "image-update.timer").read_text().splitlines()
    assert "OnCalendar=Sun *-*-* 04:30:00 America/New_York" in tang_timer
    assert "Persistent=true" in tang_timer
    assert "RandomizedDelaySec=15m" in tang_timer


def test_host_renders_part_of_plane_its_facts_name(repo_root: Path, tmp_path: Path):
    partial = tmp_path / "partial"
    units_template = partial / "units"
    units_template.mkdir(parents=True)
    for source in (repo_root / TEMPLATES).glob("*.in"):
        shutil.copy2(source, units_template / source.name)
    edge_env = (
        (repo_root / FACTS / "edge.env")
        .read_text()
        .replace(
            next(
                line
                for line in (repo_root / FACTS / "edge.env").read_text().splitlines()
                if line.startswith("PLANE_TEMPLATES=")
            ),
            "PLANE_TEMPLATES=image-update*.in tailscale-up.service.in",
        )
    )
    facts = partial / "edge.env"
    facts.write_text(edge_env)
    out = partial / "out"
    proc = run_render(repo_root, facts, units_template, out)
    assert proc.returncode == 0, combined(proc)
    assert sorted(path.name for path in out.iterdir()) == [
        "image-update.service",
        "image-update.timer",
        "tailscale-up.service",
    ]


def test_absent_jitter_fact_fails_render_rather_than_emptying_line(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    env = tree / "edge.env"
    env.write_text(
        "\n".join(
            line
            for line in env.read_text().splitlines()
            if not line.startswith("PLANE_TIMER_DELAY=")
        )
        + "\n"
    )
    proc = run_render(
        repo_root,
        env,
        tree / "units",
        tree / "out",
        script=tree / "render_units.py",
    )
    assert proc.returncode == 2
    assert "no PLANE_TIMER_DELAY in the host" in combined(proc)


def test_host_with_no_plane_renders_nothing(repo_root: Path, tmp_path: Path):
    env = tmp_path / "no-plane.env"
    env.write_text(
        "\n".join(
            line
            for line in (repo_root / FACTS / "laptop.env").read_text().splitlines()
            if not line.startswith("PLANE=")
        )
        + "\n"
    )
    out = tmp_path / "none"
    proc = run_render(repo_root, env, repo_root / TEMPLATES, out)
    assert proc.returncode == 0, combined(proc)
    assert not out.exists() or not list(out.iterdir())


def test_host_that_pages_nothing_renders_units_without_page(repo_root: Path, tmp_path: Path):
    units = render_host(repo_root, tmp_path, "laptop")
    assert (units / "sysext-update.service").is_file()
    assert (units / "image-update.service").is_file()
    for rendered in units.iterdir():
        text = rendered.read_text()
        assert not re.search(r"DEPLOY_PING|OnFailure=|deploy-page", text), rendered.name


def test_block_whose_key_facts_do_not_carry_fails_render(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    env = tree / "edge.env"
    env.write_text(
        "\n".join(
            line for line in env.read_text().splitlines() if not line.startswith("PLANE_PAGE=")
        )
        + "\n"
    )
    proc = run_render(repo_root, env, tree / "units", tree / "out", script=tree / "render_units.py")
    assert proc.returncode == 2
    assert "no PLANE_PAGE in the host" in combined(proc)


def test_block_key_that_is_neither_zero_nor_one_fails_render(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    env = tree / "edge.env"
    lines = [
        "PLANE_PAGE=yes" if line.startswith("PLANE_PAGE=") else line
        for line in env.read_text().splitlines()
    ]
    env.write_text("\n".join(lines) + "\n")
    proc = run_render(repo_root, env, tree / "units", tree / "out", script=tree / "render_units.py")
    assert proc.returncode == 2
    assert "a block key is 0 or 1" in combined(proc)


def test_host_that_pages_keeps_page_hook(repo_root: Path, tmp_path: Path):
    out = tmp_path / "paged"
    proc = run_render(repo_root, repo_root / FACTS / "edge.env", repo_root / TEMPLATES, out)
    assert proc.returncode == 0, combined(proc)
    lines = (out / "image-update.service").read_text().splitlines()
    assert "OnFailure=deploy-page@%n.service" in lines
    assert "Environment=DEPLOY_PING_KEY=smoresnet-boot" in lines
    assert "ExecStartPost=-/usr/libexec/deploy-page --ok %n" in lines


def test_renderer_refuses_a_value_facts_do_not_supply(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    env = tree / "edge.env"
    env.write_text(
        "\n".join(
            line
            for line in env.read_text().splitlines()
            if not line.startswith("PLANE_PING_SECRET=")
        )
        + "\n"
    )
    proc = run_render(repo_root, env, tree / "units", tree / "out", script=tree / "render_units.py")
    assert proc.returncode == 2
    assert "no PLANE_PING_SECRET in the host" in combined(proc)


def test_renderer_refuses_a_token_it_does_not_know(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    template = tree / "units" / "deploy-page@.service.in"
    template.write_text(template.read_text() + "Environment=BROKEN={{ Wrong }}\n")
    proc = run_render(
        repo_root, tree / "edge.env", tree / "units", tree / "out", script=tree / "render_units.py"
    )
    assert proc.returncode == 2
    assert "a placeholder survived the render" in combined(proc)


def test_renderer_refuses_a_value_that_needs_shell_expansion(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    env = tree / "edge.env"
    lines = [
        "PLANE_PING_READ_ONLY=$HOME/etc" if line.startswith("PLANE_PING_READ_ONLY=") else line
        for line in env.read_text().splitlines()
    ]
    env.write_text("\n".join(lines) + "\n")
    proc = run_render(repo_root, env, tree / "units", tree / "out", script=tree / "render_units.py")
    assert proc.returncode == 2
    assert "needs shell expansion" in combined(proc)


def test_renderer_refuses_a_malformed_token(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    template = tree / "units" / "boot-rw.service.in"
    template.write_text(template.read_text() + "Requires={{PLANE-PING}}-boot-rw.service\n")
    proc = run_render(
        repo_root, tree / "edge.env", tree / "units", tree / "out", script=tree / "render_units.py"
    )
    assert proc.returncode == 2
    assert "a placeholder survived the render" in combined(proc)


def test_renderer_refuses_a_fact_that_is_not_a_literal_value(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    env = tree / "edge.env"
    lines = [
        "IMAGE_REPO=ghcr.io/x;curl y" if line.startswith("IMAGE_REPO=") else line
        for line in env.read_text().splitlines()
    ]
    env.write_text("\n".join(lines) + "\n")
    proc = run_render(repo_root, env, tree / "units", tree / "out", script=tree / "render_units.py")
    assert proc.returncode == 2
    assert "carries a character the renderer will not emit" in combined(proc)


def test_sysext_units_merge_in_host_mount_namespace(repo_root: Path, tmp_path: Path):
    units = render_host(repo_root, tmp_path, "laptop")
    sandbox = re.compile(
        r"^(PrivateTmp|PrivateDevices|PrivateMounts|PrivateUsers|Protect[A-Z][A-Za-z]*|"
        r"ReadWritePaths|ReadOnlyPaths|InaccessiblePaths|BindPaths|BindReadOnlyPaths|"
        r"TemporaryFileSystem|RootDirectory|RootImage|MountFlags)="
    )
    for name in ("sysext-update.service", "sysext-boot.service"):
        unit = units / name
        assert unit.is_file()
        offending = [line for line in unit.read_text().splitlines() if sandbox.match(line)]
        assert not offending, f"{name} runs in a private mount namespace, so its merge is discarded"


def test_renderer_is_importable_workspace_module(repo_root: Path):
    from homelab.platform import render_units

    facts = render_units.read_facts(repo_root / FACTS / "edge.env")
    assert facts["PLANE"] == "1"
    assert facts["IMAGE_REPO"] == "ghcr.io/smores56/homelab/edge"
    assert callable(render_units.render)
