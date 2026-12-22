"""Server host service commands migrated from units/hosts/server/state/scripts.

The command names and the environment variables they read are the boot contract
the systemd units and the host checks already name.  The installed entry points
under /usr/libexec are tiny image shims that exec this module through
``python3 -m homelab.boot_helper.cli``.
"""

from __future__ import annotations

import grp
import json
import os
import pwd
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ASSISTANT_UID = 967
ASSISTANT_GID = 967
COLLECTOR_UID = 1000
COLLECTOR_GID = 1000


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


def _nonempty_file(path: str | os.PathLike[str]) -> bool:
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 0
    except OSError:
        return False


def _run(
    argv: list[str],
    *,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
    capture: bool = False,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            argv,
            input=input_text,
            env=env,
            text=True,
            stdout=subprocess.PIPE if capture else None,
            stderr=None,
            check=False,
        )
    except OSError as error:
        print(f"{Path(argv[0]).name}: {error}", file=sys.stderr)
        return subprocess.CompletedProcess(argv, 127, "" if capture else None, "")


def _install_dir(path: str | os.PathLike[str], mode: int) -> None:
    text = os.fspath(path)
    os.makedirs(text, mode=mode, exist_ok=True)
    os.chmod(text, mode)


def _chown(path: str | os.PathLike[str], uid: int, gid: int) -> None:
    os.chown(os.fspath(path), uid, gid, follow_symlinks=False)


def _chown_tree(path: str, uid: int, gid: int) -> None:
    if not os.path.exists(path):
        return
    _chown(path, uid, gid)
    if os.path.isdir(path) and not os.path.islink(path):
        for directory, subdirs, files in os.walk(path, followlinks=False):
            for name in (*subdirs, *files):
                _chown(os.path.join(directory, name), uid, gid)


def _install_file(
    source: str | os.PathLike[str],
    destination: str | os.PathLike[str],
    mode: int,
    uid: int,
    gid: int,
) -> None:
    data = Path(source).read_bytes()
    target = os.fspath(destination)
    directory = os.path.dirname(target) or "."
    handle, scratch = tempfile.mkstemp(dir=directory, prefix=f".{os.path.basename(target)}.")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.chmod(scratch, mode)
        _chown(scratch, uid, gid)
        os.replace(scratch, target)
    except BaseException:
        try:
            os.unlink(scratch)
        except FileNotFoundError:
            pass
        raise


# ---------------------------------------------------------------------------
# access-lockdown


def access_lockdown(argv: list[str]) -> int:
    del argv
    connections = _run(["nmcli", "-t", "-f", "UUID,TYPE", "connection", "show"], capture=True)
    if connections.returncode != 0:
        return connections.returncode
    for line in connections.stdout.splitlines():
        parts = line.split(":")
        if len(parts) < 2 or parts[1] != "802-3-ethernet":
            continue
        modified = _run(["nmcli", "connection", "modify", parts[0], "connection.zone", "drop"])
        if modified.returncode != 0:
            return modified.returncode

    status = _run(["nmcli", "-t", "-f", "DEVICE,TYPE", "device", "status"], capture=True)
    if status.returncode == 0:
        for line in status.stdout.splitlines():
            parts = line.split(":")
            if len(parts) < 2 or parts[1] != "ethernet":
                continue
            # A reapply failure is not a reason to claim the window is open.
            _run(["nmcli", "device", "reapply", parts[0]])

    reloaded = _run(["firewall-cmd", "--reload"])
    if reloaded.returncode != 0:
        return reloaded.returncode
    print("access-lockdown: wired interfaces are back in the drop zone")
    return 0


# ---------------------------------------------------------------------------
# agent-config-seed


class _SeedError(Exception):
    """A validation failure that should stop the seed with a clear message."""


def _render_service(service_path: str, password_path: str) -> None:
    with open(password_path, "rb") as handle:
        secret = handle.read(1 << 20).decode("utf-8").rstrip("\n")
    if not secret:
        raise _SeedError("the OpenCode password is empty")
    service = {
        "port": 49376,
        "password": secret,
        "env": {"SHELL": "/bin/bash"},
    }
    directory = os.path.dirname(service_path) or "."
    descriptor, scratch = tempfile.mkstemp(dir=directory, prefix=".service.", text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(service, stream, indent=2)
            stream.write("\n")
        os.replace(scratch, service_path)
    except BaseException:
        try:
            os.unlink(scratch)
        except FileNotFoundError:
            pass
        raise


def _agent_config_seed(argv: list[str]) -> None:
    del argv
    secrets_dir = _env("SMORTRESS_AGENT_SECRETS_DIR", "/run/secrets")
    template_dir = _env(
        "SMORTRESS_AGENT_TEMPLATE_DIR", "/var/lib/materia/components/agent/templates"
    )
    agent_root = _env("SMORTRESS_AGENT_ROOT", "/var/lib/state/agent")

    state = "local"
    home = os.path.join(agent_root, state)
    config_dir = os.path.join(home, ".config", "opencode")
    service = os.path.join(config_dir, "service.json")
    password = os.path.join(secrets_dir, "agent-assistant-password")

    if not os.path.isdir(home):
        raise _SeedError(f"{home} is missing; zfs-ready@state.service did not run")
    if not _nonempty_file(os.path.join(template_dir, "opencode.json")):
        raise _SeedError("the image has no OpenCode config template")
    if not _nonempty_file(os.path.join(template_dir, "AGENTS.md")):
        raise _SeedError("the image has no assistant instructions")
    if not _nonempty_file(password):
        raise _SeedError(
            f"{password} is missing; the agent-assistant-password Podman secret is not mounted"
        )

    for directory in (
        os.path.join(home, ".config"),
        config_dir,
        os.path.join(home, ".local", "state", "opencode"),
        os.path.join(home, "workspace"),
        os.path.join(home, "opencode", "bin"),
    ):
        _install_dir(directory, 0o750)
        _chown(directory, ASSISTANT_UID, ASSISTANT_GID)

    # A restored state dataset can carry the shared application uid. The
    # assistant owns these trees, so the contents follow the principal before
    # the server starts; the install lines above only own the directories.
    for directory in (
        os.path.join(home, ".local"),
        os.path.join(home, "workspace"),
        os.path.join(home, "opencode"),
    ):
        if os.path.exists(directory):
            _chown_tree(directory, ASSISTANT_UID, ASSISTANT_GID)

    _install_file(
        os.path.join(template_dir, "opencode.json"),
        os.path.join(config_dir, "opencode.json"),
        0o444,
        0,
        0,
    )
    _install_file(
        os.path.join(template_dir, "AGENTS.md"),
        os.path.join(config_dir, "AGENTS.md"),
        0o444,
        0,
        0,
    )
    _render_service(service, password)
    # The service file holds the server password, so only its owner reads it.
    _chown(service, ASSISTANT_UID, ASSISTANT_GID)
    os.chmod(service, 0o600)
    print(f"agent-config-seed: {state} assistant config seeded (OpenCode password refreshed)")

    # The retired gateway kept a key and a UI password in these two files.
    for stale in (
        os.path.join(home, ".env"),
        os.path.join(home, "webui.env"),
    ):
        try:
            os.unlink(stale)
        except FileNotFoundError:
            pass

    # The source watcher's feed and the collectors' directories. The feed is
    # collector-owned and world-readable inside the 0750 assistant root.
    _install_dir(os.path.join(home, "watch"), 0o755)
    _chown(os.path.join(home, "watch"), COLLECTOR_UID, COLLECTOR_GID)
    _install_dir(os.path.join(home, "quarantine"), 0o755)
    _chown(os.path.join(home, "quarantine"), COLLECTOR_UID, COLLECTOR_GID)
    for directory in (
        os.path.join(home, "index"),
        os.path.join(home, "index", "hledger"),
    ):
        _install_dir(directory, 0o755)
        _chown(directory, COLLECTOR_UID, COLLECTOR_GID)

    # The projection's account mapping belongs to the operator, so it is seeded
    # once and never rewritten: an edited copy is left alone at every boot.
    accounts_source = os.path.join(template_dir, "hledger-accounts.json")
    accounts_destination = os.path.join(home, "index", "hledger", "accounts.json")
    if not os.path.lexists(accounts_destination):
        Path(accounts_destination).write_bytes(Path(accounts_source).read_bytes())
        _chown(accounts_destination, COLLECTOR_UID, COLLECTOR_GID)

    # The Sync reader's session and the document it stages beside it.
    sync_directory = os.path.join(home, "quarantine", "firefox-sync")
    _install_dir(sync_directory, 0o700)
    _chown(sync_directory, COLLECTOR_UID, COLLECTOR_GID)

    print(f"agent-config-seed: {state} is seeded (config, workspace, watch, quarantine, index)")


def agent_config_seed(argv: list[str]) -> int:
    try:
        _agent_config_seed(argv)
    except _SeedError as error:
        print(f"agent-config-seed: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"agent-config-seed: {error}", file=sys.stderr)
        return 1
    return 0


# ---------------------------------------------------------------------------
# boot secret bundle (sops-decrypt)

BOOT_BUNDLE_NAME = "boot-secrets"
BOOT_BUNDLE_FORMAT = "homelab-boot-secrets-v1"
BOOT_BUNDLE_PATH = "/var/lib/homelab/boot-secrets"
BOOT_MANIFEST_PATH = "/usr/share/homelab/secrets.manifest"
BOOT_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.yaml$")
BOOT_KEY_PART_RE = re.compile(r"^[A-Za-z0-9_-]+$")
BOOT_MODE_RE = re.compile(r"^0?[46]00$")


class _BootDecryptError(Exception):
    """A boot bundle, manifest or identity was refused without printing values."""


def _resolve_user(uid: str) -> int | None:
    try:
        if uid.isdigit():
            return pwd.getpwuid(int(uid)).pw_uid
        return pwd.getpwnam(uid).pw_uid
    except (KeyError, ValueError):
        return None


def _resolve_group(gid: str) -> int | None:
    try:
        if gid.isdigit():
            return grp.getgrgid(int(gid)).gr_gid
        return grp.getgrnam(gid).gr_gid
    except (KeyError, ValueError):
        return None


def _manifest_rows(text: str) -> list[tuple[str, str, str, int, int, str, str]]:
    rows: list[tuple[str, str, str, int, int, str, str]] = []
    names: set[str] = set()
    expected_owner = (0, 0) if os.geteuid() == 0 else (os.geteuid(), os.getegid())
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        fields = raw.split()
        if len(fields) != 7:
            raise _BootDecryptError("manifest row must have 7 columns")
        name, bundle, key, uid_text, gid_text, mode_text, output = fields
        if not BOOT_NAME_RE.fullmatch(name):
            raise _BootDecryptError(f"bad name: {name}")
        if name in names:
            raise _BootDecryptError(f"duplicate name: {name}")
        names.add(name)
        if bundle != BOOT_BUNDLE_NAME:
            raise _BootDecryptError(f"bad bundle: {bundle}")
        if not BOOT_MODE_RE.fullmatch(mode_text):
            raise _BootDecryptError(f"mode must be 0400 or 0600: {mode_text}")
        if output == "yaml":
            output = "document"
        if output not in {"document", "value", "env"}:
            raise _BootDecryptError(f"unknown output for {name}: {output}")
        uid = _resolve_user(uid_text)
        if uid is None:
            raise _BootDecryptError(f"unknown user: {uid_text}")
        gid = _resolve_group(gid_text)
        if gid is None:
            raise _BootDecryptError(f"unknown group: {gid_text}")
        if (uid, gid) != expected_owner:
            raise _BootDecryptError(
                f"{name} must install as root:root; refusing {uid_text}:{gid_text}"
            )
        if key == "*":
            raise _BootDecryptError(f"wildcard key is not allowed for {name}")
        if any(not BOOT_KEY_PART_RE.fullmatch(part) for part in key.split(".")):
            raise _BootDecryptError(f"bad key path for {bundle}: {key}")
        if key != "hosts.server" and not key.startswith("hosts.server."):
            raise _BootDecryptError(f"{name} key must be under hosts.server: {key}")
        rows.append((name, bundle, key, uid, gid, mode_text, output))
    if not rows:
        raise _BootDecryptError("manifest has no outputs")
    return rows


def _age_decrypt(src: str, age_key: str, age_bin: str) -> bytes:
    command = [age_bin, "--decrypt", "--identity", age_key, src]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            check=False,
        )
    except OSError as error:
        raise _BootDecryptError(f"cannot run {Path(age_bin).name}: {error}") from None
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        suffix = f": {detail}" if detail else ""
        raise _BootDecryptError(f"failed to decrypt boot bundle{suffix}")
    if not completed.stdout:
        raise _BootDecryptError("boot bundle decrypted to nothing")
    return completed.stdout


def _parse_bundle(plaintext: bytes) -> dict[str, str]:
    try:
        document = json.loads(plaintext.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise _BootDecryptError("boot bundle is not a valid JSON document") from None
    if not isinstance(document, dict):
        raise _BootDecryptError("boot bundle must be a JSON object")
    if document.get("format") != BOOT_BUNDLE_FORMAT:
        raise _BootDecryptError("boot bundle has an unknown format")
    extra = set(document) - {"format", "outputs"}
    if extra:
        raise _BootDecryptError("boot bundle has unknown top-level fields")
    raw_outputs = document.get("outputs")
    if not isinstance(raw_outputs, dict) or not raw_outputs:
        raise _BootDecryptError("boot bundle has no outputs")
    outputs: dict[str, str] = {}
    for name, content in raw_outputs.items():
        if not isinstance(name, str) or not BOOT_NAME_RE.fullmatch(name):
            raise _BootDecryptError(f"boot bundle has a bad output name: {name!r}")
        if not isinstance(content, str) or content == "":
            raise _BootDecryptError(f"boot bundle output {name} is empty or not text")
        outputs[name] = content
    return outputs


def _install_bytes_secret(
    content: bytes,
    destination: str,
    uid: int,
    gid: int,
    mode_text: str,
) -> None:
    mode = int(mode_text, 8)
    descriptor, scratch = tempfile.mkstemp(prefix=".install.", dir=os.path.dirname(destination))
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(content)
        os.chmod(scratch, mode)
        os.chown(scratch, uid, gid)
        os.replace(scratch, destination)
    except BaseException:
        try:
            os.unlink(scratch)
        except FileNotFoundError:
            pass
        raise


def _sops_decrypt(argv: list[str]) -> int:
    del argv
    src = _env(
        "SMORTRESS_BOOT_SECRETS",
        _env("SMORTRESS_SECRETS_SRC", BOOT_BUNDLE_PATH),
    )
    dst = _env(
        "SMORTRESS_BOOT_SECRETS_DST",
        _env("SMORTRESS_SECRETS_DST", "/run/homelab/secrets"),
    )
    manifest = _env("HOMELAB_SECRETS_MANIFEST", BOOT_MANIFEST_PATH)
    age_key = _env("SMORTRESS_AGE_KEY", "/var/lib/homelab/age/keys.txt")
    age_bin = _env("AGE_BIN", "age")

    if not _nonempty_file(age_key):
        raise _BootDecryptError(
            f"{age_key} is missing; stage the age identity from the recovery kit"
        )
    if not _nonempty_file(src):
        raise _BootDecryptError(f"{src} is missing")
    if not _nonempty_file(manifest):
        raise _BootDecryptError(f"{manifest} is missing")
    manifest_text = Path(manifest).read_text(encoding="utf-8")
    rows = _manifest_rows(manifest_text)
    plaintext = _age_decrypt(src, age_key, age_bin)
    outputs = _parse_bundle(plaintext)
    expected = {row[0] for row in rows}
    actual = set(outputs)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        detail = []
        if missing:
            detail.append("missing " + ", ".join(missing))
        if extra:
            detail.append("extra " + ", ".join(extra))
        raise _BootDecryptError(
            "boot bundle outputs and manifest disagree"
            + (f" ({'; '.join(detail)})" if detail else "")
        )
    _install_dir(dst, 0o700)
    for name, _bundle, _key, uid, gid, mode_text, output in rows:
        destination = os.path.join(dst, name)
        _install_bytes_secret(outputs[name].encode("utf-8"), destination, uid, gid, mode_text)
        uid_text = "root" if uid == 0 else str(uid)
        gid_text = "root" if gid == 0 else str(gid)
        print(f"sops-decrypt: wrote {destination} ({uid_text}:{gid_text} {mode_text} {output})")
    return 0


def sops_decrypt(argv: list[str]) -> int:
    try:
        return _sops_decrypt(argv)
    except (_BootDecryptError, OSError) as error:
        print(f"sops-decrypt: {error}", file=sys.stderr)
        return 1


# ---------------------------------------------------------------------------
# selinux-policy-converge

MODULE_CIL = "/usr/share/selinux/homelab/homelab.cil"


def _semodule(argv: list[str]) -> int:
    result = _run(["semodule", *argv])
    return result.returncode


def _converge_module() -> int:
    listing = _run(["semodule", "-lfull"], capture=True)
    if listing.returncode != 0:
        return listing.returncode
    homelab_priorities: list[str] = []
    map_priorities: list[str] = []
    for line in listing.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        priority, name = parts[0], parts[1]
        if name == "homelab":
            homelab_priorities.append(priority)
        elif name == "agent-nvidia-map":
            map_priorities.append(priority)

    at_400 = False
    changed = False
    for priority in homelab_priorities:
        if priority == "400":
            at_400 = True
            continue
        print(
            f"selinux-policy-converge: removing homelab at priority {priority}",
            file=sys.stderr,
        )
        code = _semodule(["-X", priority, "-r", "homelab"])
        if code != 0:
            return code
        changed = True

    for priority in map_priorities:
        print(
            f"selinux-policy-converge: removing obsolete agent-nvidia-map at priority {priority}",
            file=sys.stderr,
        )
        code = _semodule(["-X", priority, "-r", "agent-nvidia-map"])
        if code != 0:
            return code
        changed = True

    if not at_400:
        print(
            "selinux-policy-converge: installing homelab at priority 400",
            file=sys.stderr,
        )
        code = _semodule(["-X", "400", "-i", MODULE_CIL])
        if code != 0:
            return code
        changed = True

    # Only a repair refreshes: a no-op --refresh is a write, and a converged boot
    # must leave the store alone.
    if changed:
        code = _semodule(["--refresh"])
        if code != 0:
            return code
    return 0


def selinux_policy_converge(argv: list[str]) -> int:
    mode = argv[0] if argv else ""
    if mode == "module":
        return _converge_module()
    print("usage: selinux-policy-converge module", file=sys.stderr)
    return 2


# ---------------------------------------------------------------------------
# syncthing-hostcheck


def _syncthing_curl(
    argv: list[str], *, capture: bool = False, quiet: bool = False
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["curl", *argv],
            text=True,
            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL if quiet else None,
            check=False,
        )
    except OSError as error:
        print(f"curl: {error}", file=sys.stderr)
        return subprocess.CompletedProcess(["curl", *argv], 127, "", "")


def syncthing_hostcheck(argv: list[str]) -> int:
    del argv
    config = _env("SYNCTHING_CONFIG", "/var/lib/state/syncthing/config/config.xml")
    gui = _env("SYNCTHING_GUI", "http://127.0.0.1:8384")
    attempts_text = _env("SYNCTHING_ATTEMPTS", "60")
    pause_text = _env("SYNCTHING_PAUSE", "5")
    try:
        attempts = int(attempts_text)
        pause = float(pause_text)
    except ValueError:
        print(
            "syncthing-hostcheck: SYNCTHING_ATTEMPTS and SYNCTHING_PAUSE must be numeric",
            file=sys.stderr,
        )
        return 1

    ready = False
    for _ in range(attempts):
        health = _syncthing_curl(
            ["-fsS", "-o", "/dev/null", f"{gui}/rest/noauth/health"],
            quiet=True,
        )
        if health.returncode == 0:
            ready = True
            break
        time.sleep(pause)
    if not ready:
        print(f"syncthing-hostcheck: the GUI at {gui} never answered", file=sys.stderr)
        return 1

    key = ""
    try:
        with open(config, encoding="utf-8") as handle:
            for line in handle:
                if "<apikey>" in line:
                    parts = re.split(r"<apikey>|</apikey>", line)
                    key = re.sub(r"\s", "", parts[1]) if len(parts) > 1 else ""
                    break
    except OSError as error:
        print(
            f"syncthing-hostcheck: cannot read {config}: {error.strerror}",
            file=sys.stderr,
        )
        return 1
    if not key:
        print(
            f"syncthing-hostcheck: no <apikey> in {config}: the GUI's check cannot be enforced",
            file=sys.stderr,
        )
        return 1

    patched = _syncthing_curl(
        [
            "-fsS",
            "-o",
            "/dev/null",
            "-X",
            "PATCH",
            "-H",
            f"X-API-Key: {key}",
            "-H",
            "Content-Type: application/json",
            "-d",
            '{"insecureSkipHostcheck": false}',
            f"{gui}/rest/config/gui",
        ]
    )
    if patched.returncode != 0:
        print("syncthing-hostcheck: the GUI refused the PATCH", file=sys.stderr)
        return 1

    readback = _syncthing_curl(
        ["-fsS", "-H", f"X-API-Key: {key}", f"{gui}/rest/config/gui"],
        capture=True,
    )
    if readback.returncode != 0:
        print("syncthing-hostcheck: the GUI read-back failed", file=sys.stderr)
        return 1
    try:
        document = json.loads(readback.stdout)
    except json.JSONDecodeError:
        print("syncthing-hostcheck: the GUI read-back was not JSON", file=sys.stderr)
        return 1
    state = document.get("insecureSkipHostcheck") if isinstance(document, dict) else None
    if state is False:
        print("syncthing-hostcheck: the GUI's host check is on")
        return 0
    if isinstance(state, bool):
        rendered = "true" if state else "false"
    elif state is None:
        rendered = "null"
    else:
        rendered = str(state)
    print(
        f"syncthing-hostcheck: the GUI still reports insecureSkipHostcheck={rendered or 'missing'}",
        file=sys.stderr,
    )
    return 1


# ---------------------------------------------------------------------------
# user-password

PASSWORD_HASH_RE = re.compile(r"\$6\$[^\n$]{1,16}\$[./A-Za-z0-9]{86}")


def user_password(argv: list[str]) -> int:
    del argv
    hash_file = _env(
        "SMORTRESS_PASSWORD_HASH_FILE",
        "/run/homelab/secrets/smores-password-hash.yaml",
    )
    account = "smores"

    if not _nonempty_file(hash_file):
        print(
            f"user-password: {hash_file} is missing or empty; sops-decrypt did not write it",
            file=sys.stderr,
        )
        return 1
    try:
        password_hash = Path(hash_file).read_text(encoding="utf-8").rstrip("\n")
    except OSError:
        print(
            f"user-password: {hash_file} is missing or empty; sops-decrypt did not write it",
            file=sys.stderr,
        )
        return 1
    if PASSWORD_HASH_RE.fullmatch(password_hash) is None:
        print(
            f"user-password: {hash_file} does not hold a sha512crypt hash; "
            f"refusing to touch {account}",
            file=sys.stderr,
        )
        return 1

    try:
        completed = subprocess.run(
            ["chpasswd", "-e"],
            input=f"{account}:{password_hash}\n",
            text=True,
            stderr=None,
            check=False,
        )
    except OSError as error:
        print(f"user-password: {error}", file=sys.stderr)
        return 127
    if completed.returncode != 0:
        return completed.returncode
    print(f"user-password: re-applied the {account} password field from ciphertext")
    return 0


COMMANDS = {
    "access-lockdown": access_lockdown,
    "agent-config-seed": agent_config_seed,
    "selinux-policy-converge": selinux_policy_converge,
    "sops-decrypt": sops_decrypt,
    "syncthing-hostcheck": syncthing_hostcheck,
    "user-password": user_password,
}
