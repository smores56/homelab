"""Behavior tests for unit-path parsing and the edge unit-path table."""

from __future__ import annotations

from pathlib import Path

from homelab.edge import unit_paths as paths


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _valid_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    rootfs = repo / "units/hosts/edge/state/rootfs"
    service = rootfs / "usr/lib/systemd/system/sample.service"
    _write(
        service,
        """[Service]
ReadWritePaths=/var/lib/data
StateDirectory=materia
ReadOnlyPaths=-/etc/homelab
LoadCredential=key:/etc/homelab/key
WorkingDirectory=/var/lib/image-dir
DirectoryNotEmpty=/run/queue
""",
    )
    _write(
        rootfs / "etc/tmpfiles.d/homelab.conf",
        "d /var/lib/data 0755 root root -\nz /var/lib/adjusted 0755 root root -\n",
    )
    (rootfs / "var/lib/image-dir").mkdir(parents=True)
    (rootfs / "run/queue").mkdir(parents=True)
    _write(
        repo / "units/tooling/src/homelab/tooling/edge_bootstrap.py",
        """def _main():
    data = env_default("EDGE_DATA", "/etc/homelab")
    ensure_dir(data, 0o700, "cannot")
    Path(caddy_home).mkdir(parents=True, exist_ok=True)
""",
    )
    _write(repo / "units/hosts/edge/runbook.md", "# Edge runbook\n\n## Bootstrap the fresh edge\n")
    _write(
        repo / "units/hosts/edge/state/unit-paths.tsv",
        "\n".join(
            [
                "# path\tclaim\treason",
                "/var/lib/data\ttmpfiles\tcreated by tmpfiles",
                "/var/lib/materia\tsystem\tsystemd StateDirectory",
                "/etc/homelab\tbootstrap\tedge-bootstrap ensure_dir",
                "/etc/homelab/key\toperator\tstaged at units/hosts/edge/runbook.md#bootstrap-the-fresh-edge",
                "/var/lib/image-dir\timage-dir\tshipped directory",
                "/run/queue\tsystem\tsystemd DirectoryNotEmpty",
            ]
        )
        + "\n",
    )
    return repo


def test_unit_paths_expands_relative_and_optional_directories(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _write(
        repo / "units/hosts/edge/state/rootfs/usr/lib/systemd/system/units.service",
        """[Service]
ReadWritePaths=/var/a -/var/b
RuntimeDirectory=runfoo
CacheDirectory=cachefoo
StateDirectory=statefoo
LogsDirectory=logfoo
ConfigurationDirectory=conffoo
LoadCredential=auth:/etc/homelab/auth
LoadCredential=bare
EnvironmentFile=-/etc/default/edge
WorkingDirectory=/srv/work
DirectoryNotEmpty=/var/queue
""",
    )
    found = paths.unit_paths([repo / "units/hosts/edge/state/rootfs/usr/lib/systemd/system"])
    assert found == sorted(
        [
            "/var/a",
            "/var/b",
            "/run/runfoo",
            "/var/cache/cachefoo",
            "/var/lib/statefoo",
            "/var/log/logfoo",
            "/etc/conffoo",
            "/etc/homelab/auth",
            "/etc/default/edge",
            "/srv/work",
            "/var/queue",
        ]
    )


def test_tmpfiles_only_counts_creating_line_types(tmp_path: Path) -> None:
    rootfs = tmp_path / "rootfs"
    fragment = rootfs / "etc/tmpfiles.d/homelab.conf"
    _write(
        fragment,
        "# d /var/ignored\nz /var/adjusted 0755 root root -\nd /var/created 0755 root root -\n",
    )
    assert paths.tmpfiles_creates(rootfs, "/var/created")
    assert not paths.tmpfiles_creates(rootfs, "/var/adjusted")
    assert not paths.tmpfiles_creates(rootfs, "/var/ignored")
    assert not paths.tmpfiles_creates(rootfs, "/var/missing")


def test_bootstrap_dirs_resolves_variables_not_comments(tmp_path: Path) -> None:
    bootstrap = tmp_path / "edge_bootstrap.py"
    _write(
        bootstrap,
        """# ensure_dir(commented, "/etc/not-real")
secrets_dir = env_default("DEPLOY_SECRETS_DIR", "/etc/homelab")
caddy_home = env_default("EDGE_CADDY_HOME", "/var/lib/caddy/")
ensure_dir(secrets_dir, 0o700, "x")
Path(caddy_home).mkdir(parents=True, exist_ok=True)
""",
    )
    assert paths.bootstrap_dirs(bootstrap) == {"/etc/homelab", "/var/lib/caddy"}


def test_doc_anchor_slug_matches_runbook_heading(tmp_path: Path) -> None:
    steps = tmp_path / "runbook.md"
    _write(steps, "# Edge\n\n## Bootstrap the fresh edge\n\n### Release `the` edge\n")
    assert paths.doc_anchor_exists(steps, "bootstrap-the-fresh-edge")
    assert paths.doc_anchor_exists(steps, "release-the-edge")
    assert not paths.doc_anchor_exists(steps, "bootstrap")


def test_unit_paths_check_accepts_valid_table(tmp_path: Path) -> None:
    repo = _valid_repo(tmp_path)
    emitted: list[str] = []
    assert paths.unit_paths_check(repo, emit=emitted.append)
    assert any(line.startswith("ok   /var/lib/data (tmpfiles)") for line in emitted)


def test_unit_paths_check_reports_missing_row(tmp_path: Path) -> None:
    repo = _valid_repo(tmp_path)
    _write(
        repo / "units/hosts/edge/state/unit-paths.tsv",
        (repo / "units/hosts/edge/state/unit-paths.tsv")
        .read_text(encoding="utf-8")
        .replace("/var/lib/data\ttmpfiles\tcreated by tmpfiles\n", ""),
    )
    emitted: list[str] = []
    assert not paths.unit_paths_check(repo, emit=emitted.append)
    assert any(
        line == "FAIL /var/lib/data: no row in units/hosts/edge/state/unit-paths.tsv"
        for line in emitted
    )


def test_unit_paths_check_reports_unused_row(tmp_path: Path) -> None:
    repo = _valid_repo(tmp_path)
    tsv = repo / "units/hosts/edge/state/unit-paths.tsv"
    tsv.write_text(tsv.read_text(encoding="utf-8") + "/var/lib/stale\tsystem\tunused\n")
    emitted: list[str] = []
    assert not paths.unit_paths_check(repo, emit=emitted.append)
    assert "FAIL /var/lib/stale: the row is unused: no unit names the path" in emitted


def test_unit_paths_check_reports_bad_claims(tmp_path: Path) -> None:
    repo = _valid_repo(tmp_path)
    tsv = repo / "units/hosts/edge/state/unit-paths.tsv"
    original = tsv.read_text(encoding="utf-8")
    tsv.write_text(
        original.replace(
            "/var/lib/image-dir\timage-dir\tshipped directory",
            "/var/lib/image-dir\ttmpfiles\tshipped directory",
        ).replace(
            "/etc/homelab/key\toperator\tstaged at units/hosts/edge/runbook.md#bootstrap-the-fresh-edge",
            "/etc/homelab/key\toperator\tstaged at units/hosts/edge/runbook.md#missing-anchor",
        )
    )
    bootstrap = repo / "units/tooling/src/homelab/tooling/edge_bootstrap.py"
    bootstrap.write_text(
        bootstrap.read_text(encoding="utf-8").replace("ensure_dir(data", "# ensure_dir(data"),
        encoding="utf-8",
    )
    emitted: list[str] = []
    assert not paths.unit_paths_check(repo, emit=emitted.append)
    assert "FAIL /var/lib/image-dir: no tmpfiles.d fragment creates it" in emitted
    assert (
        "FAIL /etc/homelab/key: units/hosts/edge/runbook.md has no heading for #missing-anchor"
        in emitted
    )
    assert (
        "FAIL /etc/homelab: "
        "units/tooling/src/homelab/tooling/edge_bootstrap.py installs no directory there" in emitted
    )


def test_unit_paths_check_reports_row_shape_and_missing_paths(tmp_path: Path) -> None:
    repo = tmp_path / "missing"
    repo.mkdir()
    emitted: list[str] = []
    assert not paths.unit_paths_check(repo, emit=emitted.append)

    repo = _valid_repo(tmp_path / "shape")
    tsv = repo / "units/hosts/edge/state/unit-paths.tsv"
    tsv.write_text(
        tsv.read_text(encoding="utf-8")
        + "/var/lib/data\tsystem\tduplicate\n"
        + "/var/lib/no-reason\tsystem\tunused\n"
        + "/var/lib/extra\tsystem\treason\tfourth\n"
    )
    emitted = []
    assert not paths.unit_paths_check(repo, emit=emitted.append)
    assert any("two rows, the second at line" in line for line in emitted)
    assert any("has a fourth field" in line for line in emitted)
    assert "FAIL /var/lib/no-reason: the row is unused: no unit names the path" in emitted


def test_unit_paths_scans_container_volumes_and_env_files(tmp_path: Path) -> None:
    root = tmp_path / "units/hosts/edge/state/rootfs/usr/lib/systemd/system"
    _write(
        root / "gateway.container",
        """[Container]
Image=docker.io/library/caddy:2
EnvironmentFile=/etc/caddy/site.env
Volume=/var/lib/materia/components/gateway/Caddyfile:/etc/caddy/Caddyfile:ro,z
Volume=/var/lib/caddy:/var/lib/caddy:rw,z
Tmpfs=/run/runtime:rw,size=1m
AddDevice=/dev/fuse
""",
    )
    assert paths.unit_paths([root]) == [
        "/etc/caddy/site.env",
        "/var/lib/caddy",
        "/var/lib/materia/components/gateway/Caddyfile",
    ]
