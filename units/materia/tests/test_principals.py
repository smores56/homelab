"""Behavioral contracts for the declarative principals component."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

COMPONENT = Path("units/materia/state/components/principals")
CHECK = COMPONENT / "principals-check.sh"
SUBUID = COMPONENT / "principals-subuid.sh"
ACL = COMPONENT / "principals-acl.sh"

AGENT_HOME = "/var/home/agent"
ASSISTANT_HOME = "/var/home/assistant"
OWNER_HOME = "/var/home/smores"
DOCUMENTS = f"{OWNER_HOME}/Documents"
CONTAINER_STORE = f"{AGENT_HOME}/.local/share/containers"
LINGER = "/var/lib/systemd/linger/agent"

AGENT_ACL = (
    "user::rwx\n"
    "user:smores:r-x\n"
    "group::---\n"
    "mask::r-x\n"
    "other::---\n"
    "default:user::rwx\n"
    "default:user:smores:r-x\n"
    "default:group::---\n"
    "default:mask::r-x\n"
    "default:other::---\n"
)
ASSISTANT_ACL = "user::rwx\ngroup::---\nother::---\n"
OWNER_ACL = "user::rwx\nuser:agent:--x\ngroup::---\nmask::--x\nother::---\n"
DOCUMENTS_ACL = (
    "user::rwx\n"
    "user:agent:rwx\n"
    "group::---\n"
    "mask::rwx\n"
    "other::---\n"
    "default:user::rwx\n"
    "default:user:agent:rwx\n"
    "default:user:smores:rwx\n"
    "default:group::---\n"
    "default:mask::rwx\n"
    "default:other::---\n"
)
CONTAINER_ACL = "user::rwx\ngroup::r-x\nother::r-x\n"


def _write_executable(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def _base_fixture() -> dict[str, Any]:
    return {
        "passwd": {
            "agent": {
                "uid": 968,
                "gid": 968,
                "gecos": "Coding agent",
                "home": AGENT_HOME,
                "shell": "/usr/sbin/nologin",
            },
            "assistant": {
                "uid": 967,
                "gid": 967,
                "gecos": "Personal assistant",
                "home": ASSISTANT_HOME,
                "shell": "/usr/sbin/nologin",
            },
        },
        "groups": {
            "agent": {"gid": 968},
            "assistant": {"gid": 967},
            "root": {"gid": 0},
        },
        "account_groups": {"agent": [968], "assistant": [967]},
        "stat": {
            AGENT_HOME: {"type": "directory", "uid": 968, "gid": 968, "mode": "750"},
            ASSISTANT_HOME: {"type": "directory", "uid": 967, "gid": 967, "mode": "700"},
            OWNER_HOME: {"type": "directory", "uid": 1001, "gid": 1001, "mode": "710"},
            DOCUMENTS: {"type": "directory", "uid": 1001, "gid": 1001, "mode": "770"},
            CONTAINER_STORE: {"type": "directory", "uid": 968, "gid": 968, "mode": "755"},
            LINGER: {"type": "regular empty file", "uid": 0, "gid": 0, "mode": "644"},
        },
        "acl": {
            AGENT_HOME: AGENT_ACL,
            ASSISTANT_HOME: ASSISTANT_ACL,
            OWNER_HOME: OWNER_ACL,
            DOCUMENTS: DOCUMENTS_ACL,
            CONTAINER_STORE: CONTAINER_ACL,
        },
    }


def _stub_env(tmp_path: Path, fixture: dict[str, Any]) -> dict[str, str]:
    stub_bin = tmp_path / "bin"
    fixture_path = tmp_path / "fixture.json"
    fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
    shebang = f"#!{sys.executable}\n"
    _write_executable(
        stub_bin / "getent",
        shebang
        + """\
import json, os, sys
data = json.load(open(os.environ["PRINCIPALS_FIXTURE"]))
database, key = sys.argv[1], sys.argv[2]
if database == "passwd":
    row = data["passwd"].get(key)
    if row is None:
        raise SystemExit(2)
    print(f"{key}:x:{row['uid']}:{row['gid']}:{row.get('gecos', '')}:{row['home']}:{row['shell']}")
elif database == "group":
    row = data["groups"].get(key)
    if row is None:
        raise SystemExit(2)
    print(f"{key}:x:{row['gid']}:")
else:
    raise SystemExit(2)
""",
    )
    _write_executable(
        stub_bin / "id",
        shebang
        + """\
import json, os, sys
data = json.load(open(os.environ["PRINCIPALS_FIXTURE"]))
if sys.argv[1:2] == ["-G"]:
    groups = data["account_groups"].get(sys.argv[2])
    if groups is None:
        raise SystemExit(2)
    print(" ".join(str(group) for group in groups))
    raise SystemExit(0)
raise SystemExit(2)
""",
    )
    _write_executable(
        stub_bin / "stat",
        shebang
        + """\
import json, os, sys
data = json.load(open(os.environ["PRINCIPALS_FIXTURE"]))
args = sys.argv[1:]
fmt = args[args.index("-c") + 1]
path = args[-1]
row = data["stat"].get(path)
if row is None:
    raise SystemExit(1)
if fmt == "%F":
    print(row["type"])
elif fmt == "%F %u %g":
    print(f"{row['type']} {row['uid']} {row['gid']}")
elif fmt == "%a %u %g":
    print(f"{row['mode']} {row['uid']} {row['gid']}")
else:
    raise SystemExit(2)
""",
    )
    _write_executable(
        stub_bin / "getfacl",
        shebang
        + """\
import json, os, sys
data = json.load(open(os.environ["PRINCIPALS_FIXTURE"]))
path = sys.argv[-1]
acl = data["acl"].get(path)
if acl is None:
    raise SystemExit(1)
sys.stdout.write(acl)
""",
    )
    env = dict(os.environ)
    env.update(
        {
            "PRINCIPALS_FIXTURE": str(fixture_path),
            "PRINCIPALS_CONF": str(tmp_path / "principals.conf"),
            "PRINCIPALS_SUBUID_FILE": str(tmp_path / "subuid"),
            "PRINCIPALS_SUBGID_FILE": str(tmp_path / "subgid"),
            "PATH": f"{stub_bin}:{env.get('PATH', '/usr/bin:/bin')}",
        }
    )
    return env


def _run_check(
    repo_root: Path,
    tmp_path: Path,
    fixture: dict[str, Any],
    *,
    conf: str | None = None,
    subuid: str = "core:524288:65536\nagent:655360:65536\n",
    subgid: str = "core:524288:65536\nagent:655360:65536\n",
) -> subprocess.CompletedProcess[str]:
    env = _stub_env(tmp_path, fixture)
    Path(env["PRINCIPALS_CONF"]).write_text(
        conf
        or (
            "g agent 968\n"
            'u agent 968:968 "Coding agent" /var/home/agent /usr/sbin/nologin\n'
            "g assistant 967\n"
            'u assistant 967:967 "Personal assistant" /var/home/assistant /usr/sbin/nologin\n'
        ),
        encoding="utf-8",
    )
    Path(env["PRINCIPALS_SUBUID_FILE"]).write_text(subuid, encoding="utf-8")
    Path(env["PRINCIPALS_SUBGID_FILE"]).write_text(subgid, encoding="utf-8")
    return subprocess.run(
        ["/bin/bash", str(repo_root / CHECK)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _apply_drift(fixture: dict[str, Any], case: str) -> None:
    if case == "wrong-uid":
        fixture["passwd"]["agent"]["uid"] = 969
    elif case == "wrong-group-gid":
        fixture["groups"]["agent"]["gid"] = 970
    elif case == "wrong-gid":
        fixture["passwd"]["agent"]["gid"] = 969
    elif case == "wrong-home":
        fixture["passwd"]["agent"]["home"] = "/home/agent"
    elif case == "wrong-owner":
        fixture["stat"][AGENT_HOME]["uid"] = 1001
    elif case == "home-mode":
        fixture["acl"][AGENT_HOME] = AGENT_ACL.replace("group::---", "group::r-x", 1)
    elif case == "home-mask":
        fixture["acl"][AGENT_HOME] = AGENT_ACL.replace("mask::r-x", "mask::---", 1)
    elif case == "missing-acl":
        fixture["acl"][OWNER_HOME] = OWNER_ACL.replace("user:agent:--x\n", "")
    elif case == "extra-acl":
        fixture["acl"][AGENT_HOME] = AGENT_ACL + "user:other:r-x\n"
    elif case == "extra-group":
        fixture["account_groups"]["agent"] = [968, 1001]
    elif case == "missing-linger":
        del fixture["stat"][LINGER]
    elif case == "missing-account":
        del fixture["passwd"]["agent"]
    elif case == "assistant-mode":
        fixture["acl"][ASSISTANT_HOME] = ASSISTANT_ACL.replace("group::---", "group::r-x")
    elif case == "container-acl":
        fixture["acl"][CONTAINER_STORE] = CONTAINER_ACL + "user:smores:r-x\n"
    else:
        raise AssertionError(case)


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("wrong-uid", "account agent has uid 969, expected 968"),
        ("wrong-group-gid", "group agent has gid 970, expected 968"),
        ("wrong-gid", "account agent has primary gid 969, expected 968"),
        ("wrong-home", "account agent has home /home/agent, expected /var/home/agent"),
        ("wrong-owner", "agent home /var/home/agent is owned 1001:968, expected 968:968"),
        ("home-mode", "agent home /var/home/agent group bits are not private"),
        ("home-mask", "agent home /var/home/agent lacks the effective read-only access mask"),
        ("missing-acl", "/var/home/smores lacks ACL entry user:agent:--x"),
        ("extra-acl", "agent home /var/home/agent has unexpected user ACL"),
        ("extra-group", "account agent has groups '968 1001', expected only private gid 968"),
        ("missing-linger", "linger file /var/lib/systemd/linger/agent is 'missing'"),
        ("missing-account", "account agent is missing"),
        ("assistant-mode", "assistant home /var/home/assistant group bits are not private"),
        ("container-acl", "container store retains an inherited or named ACL"),
    ],
)
def test_principals_check_rejects_live_drift(
    repo_root: Path, tmp_path: Path, case: str, expected: str
) -> None:
    fixture = _base_fixture()
    _apply_drift(fixture, case)
    completed = _run_check(repo_root, tmp_path, fixture)
    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert expected in completed.stderr


@pytest.mark.parametrize(
    ("subuid", "subgid", "expected"),
    [
        ("agent:bad:65536\n", "agent:655360:65536\n", "malformed agent subuid range"),
        ("agent:655360:1000\n", "agent:655360:65536\n", "gives agent 1000 subuid IDs"),
        (
            "core:600000:65536\nagent:655360:65536\n",
            "agent:655360:65536\n",
            "agent subuid range overlaps another account",
        ),
        (
            "agent:655360:65536\nagent:800000:65536\n",
            "agent:655360:65536\n",
            "does not carry exactly one agent subuid range",
        ),
        (
            "agent:655360:65536\n",
            "core:600000:65536\nagent:655360:65536\n",
            "agent subgid range overlaps another account",
        ),
    ],
)
def test_principals_check_rejects_subid_drift(
    repo_root: Path,
    tmp_path: Path,
    subuid: str,
    subgid: str,
    expected: str,
) -> None:
    completed = _run_check(repo_root, tmp_path, _base_fixture(), subuid=subuid, subgid=subgid)
    assert completed.returncode == 1
    assert expected in completed.stderr


def test_principals_check_passes_on_clean_server_and_laptop_shapes(
    repo_root: Path, tmp_path: Path
) -> None:
    server = tmp_path / "server"
    server.mkdir()
    completed = _run_check(repo_root, server, _base_fixture())
    assert completed.returncode == 0, completed.stderr
    assert "principals match declarations" in completed.stdout

    laptop = tmp_path / "laptop"
    laptop.mkdir()
    fixture = _base_fixture()
    del fixture["passwd"]["assistant"]
    del fixture["groups"]["assistant"]
    del fixture["account_groups"]["assistant"]
    del fixture["stat"][ASSISTANT_HOME]
    del fixture["acl"][ASSISTANT_HOME]
    completed = _run_check(
        repo_root,
        laptop,
        fixture,
        conf=('g agent 968\nu agent 968:968 "Coding agent" /var/home/agent /usr/sbin/nologin\n'),
    )
    assert completed.returncode == 0, completed.stderr


def _run_subuid(
    repo_root: Path,
    tmp_path: Path,
    subuid: str | None,
    subgid: str | None,
    *,
    usermod_script: str | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path, Path | None]:
    subuid_path = tmp_path / "subuid"
    subgid_path = tmp_path / "subgid"
    if subuid is not None:
        subuid_path.write_text(subuid, encoding="utf-8")
    if subgid is not None:
        subgid_path.write_text(subgid, encoding="utf-8")
    stub = tmp_path / "usermod"
    log = tmp_path / "usermod.log"
    _write_executable(
        stub,
        usermod_script
        or f"""\
#!{sys.executable}
import os, sys
from pathlib import Path
args = sys.argv[1:]
log = Path({str(log)!r})
with log.open("a", encoding="utf-8") as handle:
    handle.write(" ".join(args) + "\\n")
kind, range_spec, account = args
if kind not in ("--add-subuids", "--add-subgids") or account != "agent":
    raise SystemExit(2)
start, end = (int(part) for part in range_spec.split("-", 1))
if end - start + 1 != 65536:
    raise SystemExit(3)
key = "PRINCIPALS_SUBUID_FILE" if kind == "--add-subuids" else "PRINCIPALS_SUBGID_FILE"
path = Path(os.environ[key])
with path.open("a", encoding="utf-8") as handle:
    handle.write(f"{{account}}:{{start}}:{{end - start + 1}}\\n")
""",
    )
    env = dict(os.environ)
    env.update(
        {
            "PRINCIPALS_SUBUID_FILE": str(subuid_path),
            "PRINCIPALS_SUBGID_FILE": str(subgid_path),
            "PRINCIPALS_USERMOD_BIN": str(stub),
        }
    )
    completed = subprocess.run(
        ["/bin/bash", str(repo_root / SUBUID)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return completed, subuid_path, log


def test_principals_subuid_allocates_next_free_blocks(repo_root: Path, tmp_path: Path) -> None:
    completed, subuid, log = _run_subuid(
        repo_root,
        tmp_path,
        "core:524288:65536\nsmores:589824:65536\n",
        "core:524288:65536\n",
    )
    assert completed.returncode == 0, completed.stderr
    assert (
        subuid.read_text(encoding="utf-8")
        == "core:524288:65536\nsmores:589824:65536\nagent:655360:65536\n"
    )
    assert (tmp_path / "subgid").read_text(
        encoding="utf-8"
    ) == "core:524288:65536\nagent:589824:65536\n"
    assert log is not None
    assert log.read_text(encoding="utf-8").splitlines() == [
        "--add-subuids 655360-720895 agent",
        "--add-subgids 589824-655359 agent",
    ]


def test_principals_subuid_creates_missing_files_and_adopts_valid_ranges(
    repo_root: Path, tmp_path: Path
) -> None:
    created = tmp_path / "created"
    created.mkdir()
    completed, subuid, log = _run_subuid(repo_root, created, None, None)
    assert completed.returncode == 0, completed.stderr
    assert subuid.read_text(encoding="utf-8") == "agent:524288:65536\n"
    assert (created / "subgid").read_text(encoding="utf-8") == "agent:524288:65536\n"
    assert log is not None and log.exists()

    adopted = tmp_path / "adopted"
    adopted.mkdir()
    completed, subuid, log = _run_subuid(
        repo_root,
        adopted,
        "core:524288:65536\nagent:700000:65536\n",
        "core:524288:65536\nagent:700000:65536\n",
    )
    assert completed.returncode == 0, completed.stderr
    assert log is not None and not log.exists()
    assert subuid.read_text(encoding="utf-8") == "core:524288:65536\nagent:700000:65536\n"


@pytest.mark.parametrize(
    ("subuid", "expected"),
    [
        ("agent:bad:65536\n", "malformed agent range"),
        ("agent:700000:1000\n", "gives agent 1000 IDs"),
        ("core:700000:65536\nagent:700000:65536\n", "overlapping another account"),
        ("agent:700000:65536\nagent:800000:65536\n", "more than one agent row"),
    ],
)
def test_principals_subuid_fails_closed_without_mutation(
    repo_root: Path, tmp_path: Path, subuid: str, expected: str
) -> None:
    completed, path, log = _run_subuid(repo_root, tmp_path, subuid, "agent:700000:65536\n")
    assert completed.returncode == 1
    assert expected in completed.stderr
    assert path.read_text(encoding="utf-8") == subuid
    assert log is not None and not log.exists()


def _setup_acl_stub(tmp_path: Path) -> tuple[Path, Path]:
    log = tmp_path / "setfacl.log"
    stub = tmp_path / "bin/setfacl"
    _write_executable(
        stub,
        f"#!{sys.executable}\n"
        + f"""\
import sys
from pathlib import Path
with Path({str(log)!r}).open("a", encoding="utf-8") as handle:
    handle.write(" ".join(sys.argv[1:]) + "\\n")
""",
    )
    return stub, log


def _run_acl(
    repo_root: Path,
    tmp_path: Path,
    *,
    documents: Path,
    store: Path,
    bin_dir: Path,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.update(
        {
            "PRINCIPALS_DOCUMENTS": str(documents),
            "PRINCIPALS_CONTAINER_STORE": str(store),
            "PATH": str(bin_dir),
        }
    )
    return subprocess.run(
        ["/bin/bash", str(repo_root / ACL)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_principals_acl_applies_recursive_documents_and_clears_store(
    repo_root: Path, tmp_path: Path
) -> None:
    documents = tmp_path / "Documents"
    documents.mkdir()
    store = tmp_path / "containers"
    store.mkdir()
    bin_dir = tmp_path / "bin"
    _, log = _setup_acl_stub(tmp_path)

    completed = _run_acl(repo_root, tmp_path, documents=documents, store=store, bin_dir=bin_dir)
    assert completed.returncode == 0, completed.stderr
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"-R -P -m u:agent:rwX,g::---,o::---,m::rwx -- {documents}",
        f"-R -P -d -m u:agent:rwX,u:smores:rwX,g::---,o::---,m::rwx -- {documents}",
        f"-R -P -k -- {store}",
        f"-R -P -b -- {store}",
    ]

    absent_store = tmp_path / "absent-store"
    log.unlink()
    completed = _run_acl(
        repo_root, tmp_path, documents=documents, store=absent_store, bin_dir=bin_dir
    )
    assert completed.returncode == 0, completed.stderr
    assert len(log.read_text(encoding="utf-8").splitlines()) == 2


def test_principals_acl_refuses_symlinks_missing_documents_and_non_directory_store(
    repo_root: Path, tmp_path: Path
) -> None:
    bin_dir = tmp_path / "bin"
    _setup_acl_stub(tmp_path)
    documents = tmp_path / "Documents"
    documents.mkdir()
    store = tmp_path / "containers"
    store.mkdir()

    link = tmp_path / "Documents-link"
    link.symlink_to(documents)
    completed = _run_acl(repo_root, tmp_path, documents=link, store=store, bin_dir=bin_dir)
    assert completed.returncode == 1
    assert "refusing symlinked Documents tree" in completed.stderr

    completed = _run_acl(
        repo_root,
        tmp_path,
        documents=tmp_path / "missing-documents",
        store=store,
        bin_dir=bin_dir,
    )
    assert completed.returncode == 1
    assert "Documents tree" in completed.stderr and "is missing" in completed.stderr

    store_link = tmp_path / "store-link"
    store_link.symlink_to(store)
    completed = _run_acl(
        repo_root, tmp_path, documents=documents, store=store_link, bin_dir=bin_dir
    )
    assert completed.returncode == 1
    assert "refusing symlinked container store" in completed.stderr

    store_file = tmp_path / "store-file"
    store_file.write_text("x", encoding="utf-8")
    completed = _run_acl(
        repo_root, tmp_path, documents=documents, store=store_file, bin_dir=bin_dir
    )
    assert completed.returncode == 1
    assert "is not a directory" in completed.stderr


def test_principals_acl_requires_setfacl(repo_root: Path, tmp_path: Path) -> None:
    documents = tmp_path / "Documents"
    documents.mkdir()
    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    completed = _run_acl(
        repo_root,
        tmp_path,
        documents=documents,
        store=tmp_path / "store",
        bin_dir=empty_bin,
    )
    assert completed.returncode == 1
    assert "setfacl is not installed" in completed.stderr


def test_principals_declarations_and_image_absence(repo_root: Path, state_root: Path) -> None:
    principals_conf = (state_root / "components/principals/principals.conf.gotmpl").read_text(
        encoding="utf-8"
    )
    assert 'u agent 968:968 "Coding agent" /var/home/agent /usr/sbin/nologin' in principals_conf
    assert (
        'u assistant 967:967 "Personal assistant" /var/home/assistant /usr/sbin/nologin'
        in principals_conf
    )
    assert 'm_facts "materia.hostname"' in principals_conf
    assert "smortress" in principals_conf

    homes = (state_root / "components/principals/homes.conf.gotmpl").read_text(encoding="utf-8")
    assert "d /var/home/smores 0700 smores smores -" in homes
    assert "a+ /var/home/smores - - - - u:agent:--x,m::--x" in homes
    assert "d /var/home/smores/Documents 0700 smores smores -" in homes
    assert "d /var/home/agent 0700 agent agent -" in homes
    assert "a+ /var/home/agent - - - - u:smores:r-X" in homes
    assert "A+ /var/home/agent" not in homes
    assert "f /var/lib/systemd/linger/agent 0644 root root -" in homes
    assert "d /var/home/assistant 0700 assistant assistant -" in homes
    assert 'm_facts "materia.hostname"' in homes

    for account in ("agent", "assistant"):
        assert not (
            repo_root / f"units/hosts/server/state/rootfs/etc/sysusers.d/{account}.conf"
        ).exists()
    tmpfiles = (
        repo_root / "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf"
    ).read_text(encoding="utf-8")
    assert "d /var/home/agent " not in tmpfiles
    assert "d /var/home/assistant " not in tmpfiles
    assert "linger/agent" not in tmpfiles
    assert "d /var/home/smores " not in tmpfiles

    apply = (state_root / "components/principals/principals-apply.service").read_text(
        encoding="utf-8"
    )
    assert "After=local-fs.target systemd-sysusers.service systemd-tmpfiles-setup.service" in apply
    assert (
        "Before=agent-home-seed.service agent-laptop-setup.service agent-config.service agent-local.service"
        in apply
    )
    for line in (
        "ExecStart=/usr/bin/systemd-sysusers /var/lib/materia/components/principals/principals.conf",
        "ExecStart=/var/lib/materia/scripts/principals-subuid.sh",
        "ExecStart=/usr/bin/systemd-tmpfiles --create /var/lib/materia/components/principals/homes.conf",
        "ExecStart=/var/lib/materia/scripts/principals-acl.sh",
        "ExecStart=/var/lib/materia/scripts/principals-check.sh",
    ):
        assert line in apply

    manifest = (state_root / "components/principals/MANIFEST.toml").read_text(encoding="utf-8")
    for edge in (
        '"principals.conf"',
        '"homes.conf"',
        '"principals-apply.service"',
        '"principals-acl.sh"',
        '"principals-check.sh"',
        '"principals-subuid.sh"',
    ):
        assert edge in manifest

    root_manifest = (state_root / "MANIFEST.toml").read_text(encoding="utf-8")
    assert (
        'Components = ["principals", "opdshelf", "beszel", "navidrome", "syncthing", '
        '"immich", "agent", "zot", "host-jobs", "backups", "build-cache", "wallpapers", "warpgate"]'
        in root_manifest
    )
    assert 'Components = ["principals", "agent-laptop"]' in root_manifest
    assert 'Components = ["gateway"]' in root_manifest
