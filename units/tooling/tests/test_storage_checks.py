"""Storage mount rules, write-path walks and policy checks."""

from __future__ import annotations

from pathlib import Path

import pytest
from homelab.boot_helper.storage import (
    StorageTable,
    podman_volume_specs,
    unit_logical_lines,
)
from homelab.tooling.cli import main


def test_immutable_datasets_may_only_be_mounted_read_only() -> None:
    table = StorageTable()
    assert table.dataset_volume_allowed("Volume=/srv/music:/music:ro,z")
    assert table.dataset_volume_allowed("Volume=/srv/music:/music:z")
    assert not table.dataset_volume_allowed("Volume=/srv/wallpapers:/data:rw")
    assert table.dataset_volume_allowed("Volume=/var/srv/github:/archive:rw,z")
    assert table.dataset_volume_allowed("Volume=/var/srv/music:/music:rw,z")
    assert not table.dataset_volume_allowed("Volume=/var/srv/wallpapers:/walls:rw,z")
    assert table.dataset_volume_allowed("Volume=/srv/photos:/data/library:z")
    assert table.dataset_volume_allowed("Volume=/srv/files/todos:/workspace/todos:rw")
    assert table.dataset_volume_allowed("Volume=/var/lib/cache/immich/ml-cache:/cache:z")
    assert table.dataset_volume_allowed("Volume=/var/lib/state/agent/local:/opt/data:z")
    assert not table.dataset_volume_allowed("Volume=/var/./srv/music:/m:z")
    assert table.dataset_volume_finding("Volume=/srv/music:/music:z") == ""
    assert table.dataset_volume_finding("Volume=/srv/wallpapers:/walls:z") == (
        "raw/wallpapers is immutable"
    )
    assert table.dataset_volume_finding("Volume=/srv/not-a-dataset:/x:z") == (
        "no dataset row covers it"
    )
    assert table.dataset_volume_finding("Volume=/var/./srv/files:/files:rw") == (
        "the source path is not clean"
    )
    assert table.dataset_volume_finding("Volume=/usr/share/agent:/agent:ro") == ""


def test_quadlet_directory_mount_findings(tmp_path: Path) -> None:
    table = StorageTable()
    quadlets = tmp_path / "quadlets"
    quadlets.mkdir()
    (quadlets / "bad.container").write_text(
        "[Container]\n"
        "Volume=/srv/wallpapers:/walls:z\n"
        "Volume=/srv/wallpapers/2019:/walls:rw\n"
        "Volume=/var/./srv/files:/files:rw\n"
        "Volume=/srv/not-a-dataset:/x:z\n"
        "PodmanArgs=--volume /srv/music:/m:z\n"
    )
    findings = table.dataset_mount_findings(str(quadlets))
    joined = "\n".join(findings)
    assert "raw/wallpapers is immutable" in joined
    assert "the source path is not clean" in joined
    assert "no dataset row covers it" in joined
    assert "volumes must use Volume=" in joined
    assert len(findings) == 5
    assert findings[0].startswith(
        f"{quadlets / 'bad.container'}: Volume=/srv/wallpapers:/walls:z: "
    )

    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "good.container").write_text(
        "[Container]\n"
        "Volume=/srv/music:/music:z\n"
        "Volume=/srv/photos:/data/library:z\n"
        "Volume=/srv/files/todos:/workspace/todos:rw\n"
        "Volume=/var/lib/cache/immich/ml-cache:/cache:z\n"
        "PodmanArgs=--memory=640m\n"
    )
    assert table.dataset_mount_findings(str(clean)) == []


def test_podman_volume_specs_and_host_sources() -> None:
    table = StorageTable()
    assert podman_volume_specs(
        "podman run --rm --volume=/a:/b:rw --mount=type=bind,source=/c,dst=/d -v=/e:/f"
    ) == [
        ("--volume", "/a:/b:rw"),
        ("--mount", "type=bind,source=/c,dst=/d"),
        ("-v", "/e:/f"),
    ]
    assert podman_volume_specs("podman run --volume /a:/b:ro --mount type=bind,src=/x,target=/y")
    assert table.volume_host_source("/host:/container:rw") == "/host"
    assert table.volume_host_source("/host:/container:ro") is None
    assert table.volume_host_source("/host:/container:readonly,z") is None
    assert table.volume_host_source("named:/container:rw") is None
    assert table.volume_host_source("/only") is None
    assert table.volume_host_source("type=bind,source=/host,target=/data", "--mount") == "/host"
    assert table.volume_host_source("type=bind,source=/host,target=/data,ro", "--mount") is None
    assert table.volume_host_source("type=bind,src=/host,target=/data", "--mount") == "/host"
    assert table.volume_host_source("type=volume,source=/host,target=/data", "--mount") is None
    assert table.volume_host_source("type=bind,ro=true,source=/host", "--mount") is None
    assert table.volume_host_source("type=bind,source=rel", "--mount") is None
    assert table.volume_host_source('"/host":/data:rw') == "/host"


def test_unit_logical_lines_join_continuations_and_skip_comments(tmp_path: Path) -> None:
    unit = tmp_path / "test.service"
    unit.write_text(
        "# a comment\n"
        "[Service]\n"
        "ExecStart=/bin/echo \\\n"
        "# a note between arguments\n"
        "  one \\\n"
        "  two\n"
        "ReadWritePaths=/var/lib/state\n"
        "; semicolon comment\n"
    )
    assert unit_logical_lines(str(unit)) == [
        "[Service]",
        "ExecStart=/bin/echo  one  two",
        "ReadWritePaths=/var/lib/state",
    ]


def test_unit_write_findings(tmp_path: Path) -> None:
    table = StorageTable()
    units = tmp_path / "units"
    units.mkdir()
    (units / "bad.service").write_text(
        "[Service]\n"
        "ReadWritePaths=/srv/unlisted\n"
        "ExecStart=/usr/bin/podman run --rm --volume /var/lib/unlisted:/data:rw image\n"
    )
    findings = table.unit_write_findings([str(units)])
    output = "\n".join(findings)
    assert "/srv/unlisted" in output
    assert "/var/lib/unlisted" in output
    assert "not a declared write root" in output

    (units / "bad.service").write_text(
        "[Service]\n"
        "ExecStart=/usr/bin/podman run --rm --volume /srv/unlisted:/music:rw image\n"
        "PodmanArgs=--volume=/var/lib/unlisted:/walls:rw\n"
        "StateDirectory=other\n"
        "CacheDirectory=other\n"
        "WorkingDirectory=/var/lib/other\n"
    )
    findings = table.unit_write_findings([str(units)])
    output = "\n".join(findings)
    assert "/var/srv/unlisted" in output
    assert "/var/lib/unlisted" in output
    assert "/var/cache/other" in output
    assert "/var/lib/other" in output
    assert len(findings) == 5

    good = tmp_path / "good"
    good.mkdir()
    (good / "good.service").write_text(
        "[Service]\n"
        "ReadWritePaths=/var/lib/homelab/update /var/lib/restic/ssd /var/cache/restic\n"
        "ReadWritePaths=/srv/music /var/lib/state/agent/local "
        "/var/lib/cache/agent/model /var/home/smores/notes\n"
        "StateDirectory=homelab/update\n"
        "CacheDirectory=restic\n"
        "WorkingDirectory=/var/lib/state/agent/local\n"
        "ExecStart=/usr/bin/podman run --rm --volume /var/lib/state/collectors/mbsync:/state:z image\n"
    )
    assert table.unit_write_findings([str(good)]) == []

    readonly = tmp_path / "readonly"
    readonly.mkdir()
    (readonly / "good.service").write_text(
        "[Service]\n"
        "ExecStart=/usr/bin/podman run --rm --volume /srv/wallpapers:/walls:ro "
        "--volume /usr/share/homelab/agent:/agent:ro image\n"
    )
    (readonly / "good.container").write_text(
        "[Container]\nVolume=/srv/books:/books:ro,z\nVolume=/usr/share/homelab/agent:/agent:ro\n"
    )
    assert table.unit_write_findings([str(readonly)]) == []


def test_script_write_findings(tmp_path: Path) -> None:
    table = StorageTable()
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "bad.sh").write_text(
        "podman run --rm --volume /srv/wallpapers:/walls:rw image\n"
        "podman run --rm --volume=/var/lib/unlisted:/data:rw image\n"
    )
    findings = table.script_write_findings([str(scripts)])
    output = "\n".join(findings)
    assert "/srv/wallpapers" in output
    assert "raw/wallpapers is immutable" in output
    assert "/var/lib/unlisted is not a declared write root" in output

    (scripts / "bad.sh").write_text(
        "podman run --rm --volume /srv/github:/archive:rw image\n"
        "podman run --rm --volume /srv/music:/music:z image\n"
        "podman run --rm --volume /srv/wallpapers:/walls:ro image\n"
        'podman run --rm --volume "$VOLUME" image\n'
    )
    assert table.script_write_findings([str(scripts)]) == []


def test_script_write_walk_ignores_non_sh_and_non_root_files(tmp_path: Path) -> None:
    table = StorageTable()
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "notes.txt").write_text("--volume /srv/wallpapers:/walls:rw\n")
    nested = scripts / "nested"
    nested.mkdir()
    (nested / "deep.sh").write_text("--volume /srv/wallpapers:/walls:rw\n")
    assert table.script_write_findings([str(scripts)]) == []


def test_home_state_and_mount_findings_through_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "bad.sh").write_text("podman run --volume /srv/wallpapers:/walls:rw image\n")
    code = main(["storage-layout", "script_write_findings", str(scripts)])
    captured = capsys.readouterr()
    assert code == 0
    assert "raw/wallpapers is immutable" in captured.out
    code = main(["storage-layout", "home_state_covered_by", "/var/home/smores/.ssh"])
    assert code == 1
    assert capsys.readouterr().out == ""
    code = main(["storage-layout", "write_path_finding", "/srv/unlisted"])
    assert code == 0
    assert capsys.readouterr().out == "/var/srv/unlisted is not a declared write root\n"


def test_quota_and_acl_partition_invariants() -> None:
    table = StorageTable()
    for path, quota in storage_quotas().items():
        assert table.path_class_for(path) is not None
        assert quota[-1] in "KMGT" and quota[:-1].isdigit()
    assert len(set(table.project_id_for(path) for path in storage_quotas())) == len(
        storage_quotas()
    )
    for path in storage_path_acl_keys():
        assert table.path_acl_default_for(path)
    for key in storage_dataset_acl_keys():
        assert table.dataset_acl_default_for(key)


def storage_quotas() -> dict[str, str]:
    from homelab.boot_helper import storage

    return storage.PROJECT_QUOTA


def storage_path_acl_keys() -> tuple[str, ...]:
    from homelab.boot_helper import storage

    return tuple(storage.PATH_ACL)


def storage_dataset_acl_keys() -> tuple[str, ...]:
    from homelab.boot_helper import storage

    return tuple(storage.DATASET_ROOT_ACL)
