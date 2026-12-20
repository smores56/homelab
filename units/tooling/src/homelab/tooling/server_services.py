"""Server host service commands migrated from units/hosts/server/state/scripts.

The command names and the environment variables they read are the boot contract
the systemd units and the host checks already name.  The installed entry points
under /usr/libexec are tiny image shims that exec this module through
``python3 -m homelab.tooling.cli``.
"""

from __future__ import annotations

import difflib
import grp
import json
import os
import pwd
import re
import shutil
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
    template_dir = _env("SMORTRESS_AGENT_TEMPLATE_DIR", "/usr/share/homelab/agent")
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
# secrets-seed and sops-decrypt

CIPHERTEXT_SUFFIXES = (".yaml", ".yml", ".json")
CIPHERTEXT_NAME = re.compile(r"[A-Za-z0-9._-]+\.(?:yaml|yml|json)")
ROLLBACK_META = ".rollback.json"


def _private_glob(directory: str, suffixes: tuple[str, ...]) -> list[str]:
    """Immediate non-hidden entries matching any suffix, in shell-glob order."""
    try:
        entries = os.listdir(directory)
    except OSError:
        return []
    names: list[str] = []
    for suffix in suffixes:
        names.extend(
            sorted(
                entry for entry in entries if not entry.startswith(".") and entry.endswith(suffix)
            )
        )
    return names


def _copy_with_mode(source: str, destination: str, mode: int) -> None:
    Path(destination).write_bytes(Path(source).read_bytes())
    os.chmod(destination, mode)


def _retired_rollback(dst: str, retired: str, manifest: str) -> int:
    runs: list[str] = []
    try:
        for name in sorted(os.listdir(retired)):
            if name.startswith("."):
                continue
            candidate = os.path.join(retired, name)
            if os.path.isdir(candidate):
                runs.append(candidate)
    except OSError:
        pass
    run = ""
    restore: list[str] = []
    for candidate in runs:
        files = [
            name
            for name in _private_glob(candidate, CIPHERTEXT_SUFFIXES)
            if os.path.isfile(os.path.join(candidate, name))
        ]
        if files:
            run, restore = candidate, files
    if not run:
        print(
            f"sops-decrypt: no retired ciphertext to restore under {retired}",
            file=sys.stderr,
        )
        return 1
    meta_path = os.path.join(run, ROLLBACK_META)
    meta: dict[str, object] = {}
    if os.path.isfile(meta_path):
        try:
            loaded = json.loads(Path(meta_path).read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                meta = loaded
        except (OSError, json.JSONDecodeError):
            meta = {}
    _install_dir(dst, 0o700)
    for name in restore:
        destination = os.path.join(dst, name)
        if os.path.exists(destination):
            print(
                f"sops-decrypt: refusing to overwrite {destination} during rollback",
                file=sys.stderr,
            )
            return 1
    extras = [name for name in _private_glob(dst, CIPHERTEXT_SUFFIXES) if name not in restore]
    if extras:
        _install_dir(retired, 0o700)
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        discard = tempfile.mkdtemp(prefix=f".removed-{stamp}.", dir=retired)
        os.chmod(discard, 0o700)
        for name in extras:
            shutil.move(os.path.join(dst, name), os.path.join(discard, name))
        print(
            f"sops-decrypt: preserved {len(extras)} active ciphertext file(s) in {discard}{os.sep}",
            file=sys.stderr,
        )
    for name in restore:
        shutil.move(os.path.join(run, name), os.path.join(dst, name))
    if "manifest" in meta:
        previous = meta.get("manifest")
        if previous is None:
            try:
                os.unlink(manifest)
            except FileNotFoundError:
                pass
        elif isinstance(previous, str):
            manifest_dir = os.path.dirname(manifest) or "."
            _install_dir(manifest_dir, 0o755)
            descriptor, temporary = tempfile.mkstemp(prefix=".secrets.manifest.", dir=manifest_dir)
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                    handle.write(previous)
                os.chmod(temporary, 0o644)
                os.replace(temporary, manifest)
            finally:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
    try:
        os.unlink(meta_path)
    except FileNotFoundError:
        pass
    try:
        os.rmdir(run)
    except OSError:
        pass
    print(
        f"sops-decrypt: restored the ciphertext retired in {run}{os.sep}",
        file=sys.stderr,
    )
    return 0


def _secrets_seed(argv: list[str]) -> int:
    baked = _env("SMORTRESS_SECRETS_BAKED", "/etc/homelab/secrets")
    dst = _env("SMORTRESS_SECRETS_SRC", "/var/lib/homelab/secrets")
    baked_index = _env("SMORTRESS_SECRETS_IMAGE_INDEX", "/usr/share/homelab/secrets.index.json")
    baked_manifest = _env("SMORTRESS_SECRETS_IMAGE_MANIFEST", "/usr/share/homelab/secrets.manifest")
    manifest = _env("HOMELAB_SECRETS_MANIFEST", "/etc/homelab/secrets.manifest")
    retired = _env("SMORTRESS_SECRETS_RETIRED", "/var/lib/homelab/secrets.retired")
    index_bin = _env("SMORTRESS_INDEX_BIN", "/usr/libexec/secrets-index")

    if argv and argv[0] == "--rollback":
        return _retired_rollback(dst, retired, manifest)

    previous_manifest: str | None = None
    try:
        if _nonempty_file(manifest):
            previous_manifest = Path(manifest).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        previous_manifest = None

    seeded = 0
    baked_files = _private_glob(baked, CIPHERTEXT_SUFFIXES)
    if baked_files:
        _install_dir(dst, 0o700)
        for name in baked_files:
            destination = os.path.join(dst, name)
            if os.path.exists(destination):
                continue
            _copy_with_mode(os.path.join(baked, name), destination, 0o600)
            seeded += 1
        if seeded:
            print(
                f"sops-decrypt: seeded {seeded} ciphertext file(s) into {dst}",
                file=sys.stderr,
            )

    if (
        _nonempty_file(baked_index)
        and os.access(index_bin, os.X_OK)
        and not os.path.isdir(index_bin)
    ):
        listed = _run([index_bin, "bundles", "--index", baked_index], capture=True)
        if listed.returncode == 0:
            keep = {line for line in listed.stdout.splitlines() if line}
            run = ""
            moved = 0
            for name in _private_glob(dst, CIPHERTEXT_SUFFIXES):
                if name in keep:
                    continue
                if not run:
                    _install_dir(retired, 0o700)
                    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
                    run = tempfile.mkdtemp(prefix=f"{stamp}.", dir=retired)
                    meta_path = os.path.join(run, ROLLBACK_META)
                    Path(meta_path).write_text(
                        json.dumps({"manifest": previous_manifest}, sort_keys=True) + "\n",
                        encoding="utf-8",
                    )
                    os.chmod(meta_path, 0o600)
                shutil.move(os.path.join(dst, name), os.path.join(run, name))
                moved += 1
            if moved:
                print(
                    f"sops-decrypt: retired {moved} unlisted ciphertext file(s) into {run}",
                    file=sys.stderr,
                )

    manifest_dir = os.path.dirname(manifest) or "."
    _install_dir(manifest_dir, 0o755)
    descriptor, temporary = tempfile.mkstemp(prefix=".secrets.manifest.", dir=manifest_dir)
    os.close(descriptor)
    try:
        if _nonempty_file(baked_index) and os.access(index_bin, os.X_OK):
            rendered = _run(
                [index_bin, "render-manifest", "--index", baked_index, "--out", temporary]
            )
            if rendered.returncode != 0:
                return rendered.returncode
        elif _nonempty_file(baked_manifest):
            _copy_with_mode(baked_manifest, temporary, 0o644)
        else:
            os.unlink(temporary)
            return 0

        same = False
        try:
            same = Path(temporary).read_bytes() == Path(manifest).read_bytes()
        except OSError:
            same = False
        if same:
            os.unlink(temporary)
        else:
            os.replace(temporary, manifest)
            print(f"sops-decrypt: replaced {manifest}", file=sys.stderr)
        return 0
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def secrets_seed(argv: list[str]) -> int:
    try:
        return _secrets_seed(argv)
    except OSError as error:
        print(f"sops-decrypt: {error}", file=sys.stderr)
        return 1


def _manifest_bundles(text: str) -> list[str]:
    bundles: list[str] = []
    for raw in text.splitlines():
        tokens = raw.split()
        if not tokens or raw.lstrip().startswith("#"):
            continue
        if len(tokens) >= 7:
            bundles.append(tokens[1])
        else:
            bundles.append(tokens[0])
    return sorted(set(bundles))


def _manifest_rows(text: str) -> list[tuple[str, str, str, str, str, str, str, bool]]:
    rows: list[tuple[str, str, str, str, str, str, str, bool]] = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        selected = raw.split()[:7]
        if len(selected) >= 7:
            name, bundle, key, uid, gid, mode, output = selected
            rows.append((name, bundle, key, uid, gid, mode, output, False))
        else:
            values = selected + [""] * (5 - len(selected))
            name = values[0]
            output = values[4] or "document"
            rows.append((name, name, "*", values[1], values[2], values[3], output, True))
    return rows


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


def _legacy_scalar(text: str) -> str | None:
    count = 0
    result = ""
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        colon = line.find(":")
        if colon <= 0:
            return None
        key = line[:colon]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
            return None
        value = line[colon + 1 :].strip()
        if len(value) >= 2 and (
            (value[0] == '"' and value[-1] == '"') or (value[0] == "'" and value[-1] == "'")
        ):
            value = value[1:-1]
        count += 1
        result = value
    if count != 1 or result == "":
        return None
    return result


def _single_scalar(text: str) -> tuple[str | None, str | None]:
    """Return (value, error_message) with the script's two distinct failures."""
    if text == "" or len(text.splitlines()) != 1:
        return None, "did not extract to one scalar"
    value = text.strip()
    if value.startswith('"'):
        value = value[1:]
    if value.endswith('"'):
        value = value[:-1]
    if not value:
        return None, "extracted to an empty value"
    return value, None


def _env_document(text: str) -> str | None:
    access_id = ""
    secret = ""
    seen: set[str] = set()
    for line in text.splitlines():
        left = line.lstrip()
        if left == "" or left.startswith("#") or left in {"---", "..."}:
            continue
        colon = line.find(":")
        if colon <= 0:
            return None
        key = line[:colon].strip()
        value = line[colon + 1 :].strip()
        if len(value) >= 2 and (
            (value[0] == '"' and value[-1] == '"') or (value[0] == "'" and value[-1] == "'")
        ):
            value = value[1:-1]
        if key in seen:
            return None
        seen.add(key)
        if key == "access_key_id":
            access_id = value
        elif key == "secret_access_key":
            secret = value
        else:
            return None
    if not access_id or not secret:
        return None
    return (
        f"AWS_ACCESS_KEY_ID={access_id}\nAWS_SECRET_ACCESS_KEY={secret}\nAWS_DEFAULT_REGION=auto\n"
    )


def _install_secret(
    temporary: str,
    destination: str,
    uid: int,
    gid: int,
    mode_text: str,
) -> None:
    mode = int(mode_text, 8)
    descriptor, scratch = tempfile.mkstemp(prefix=".install.", dir=os.path.dirname(destination))
    os.close(descriptor)
    try:
        with open(temporary, "rb") as source, open(scratch, "wb") as output:
            shutil.copyfileobj(source, output)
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
    src = _env("SMORTRESS_SECRETS_SRC", "/var/lib/homelab/secrets")
    dst = _env("SMORTRESS_SECRETS_DST", "/run/homelab/secrets")
    manifest = _env("HOMELAB_SECRETS_MANIFEST", "/etc/homelab/secrets.manifest")
    age_key = _env("SMORTRESS_AGE_KEY", "/var/lib/homelab/age/keys.txt")
    sops_bin = _env("SOPS_BIN", "sops")

    if not _nonempty_file(age_key):
        print(
            f"sops-decrypt: {age_key} is missing; stage the age identity from the recovery kit",
            file=sys.stderr,
        )
        return 1
    if not os.path.isdir(src):
        print(f"sops-decrypt: {src} is missing", file=sys.stderr)
        return 1
    if not _nonempty_file(manifest):
        print(f"sops-decrypt: {manifest} is missing", file=sys.stderr)
        return 1

    _install_dir(dst, 0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".decrypt.", dir=dst)
    os.close(descriptor)
    try:
        manifest_text = Path(manifest).read_text(encoding="utf-8")
        try:
            unlisted = sorted(
                entry.name
                for entry in os.scandir(src)
                if entry.is_file(follow_symlinks=False) and entry.name.endswith(CIPHERTEXT_SUFFIXES)
            )
        except OSError:
            unlisted = []
        listed = _manifest_bundles(manifest_text)
        if unlisted != listed:
            print("sops-decrypt: ciphertext set and manifest disagree", file=sys.stderr)
            for line in difflib.unified_diff(
                unlisted, listed, fromfile="ciphertext", tofile="manifest", lineterm=""
            ):
                print(line, file=sys.stderr)
            return 1

        def extract(bundle: str, key: str) -> int:
            input_type = "json" if bundle.endswith(".json") else "yaml"
            if key == "*":
                command = [
                    sops_bin,
                    "--decrypt",
                    "--input-type",
                    input_type,
                    "--output-type",
                    "yaml",
                    os.path.join(src, bundle),
                ]
            else:
                path = ""
                for part in key.split("."):
                    if not re.fullmatch(r"[A-Za-z0-9_-]+", part):
                        print(
                            f"sops-decrypt: bad key path for {bundle}: {key}",
                            file=sys.stderr,
                        )
                        return 1
                    path += f'["{part}"]'
                command = [
                    sops_bin,
                    "--decrypt",
                    "--input-type",
                    input_type,
                    "--output-type",
                    "yaml",
                    "--extract",
                    path,
                    os.path.join(src, bundle),
                ]
            child_env = os.environ.copy()
            child_env["SOPS_AGE_KEY_FILE"] = age_key
            try:
                with open(temporary, "wb") as output:
                    completed = subprocess.run(
                        command, env=child_env, stdout=output, stderr=None, check=False
                    )
            except OSError as error:
                print(f"{Path(sops_bin).name}: {error}", file=sys.stderr)
                return 127
            return completed.returncode

        for name, bundle, key, uid_text, gid_text, mode_text, output, legacy in _manifest_rows(
            manifest_text
        ):
            if not CIPHERTEXT_NAME.fullmatch(name):
                print(f"sops-decrypt: bad name: {name}", file=sys.stderr)
                return 1
            if not CIPHERTEXT_NAME.fullmatch(bundle):
                print(f"sops-decrypt: bad bundle: {bundle}", file=sys.stderr)
                return 1
            if not re.fullmatch(r"0?[46]00", mode_text):
                print(
                    f"sops-decrypt: mode must be 0400 or 0600: {mode_text}",
                    file=sys.stderr,
                )
                return 1
            output = output or "document"
            if output == "yaml":
                output = "document"
            if output not in {"document", "value", "env"}:
                print(f"sops-decrypt: unknown output for {name}: {output}", file=sys.stderr)
                return 1
            uid = _resolve_user(uid_text)
            if uid is None:
                print(f"sops-decrypt: unknown user: {uid_text}", file=sys.stderr)
                return 1
            gid = _resolve_group(gid_text)
            if gid is None:
                print(f"sops-decrypt: unknown group: {gid_text}", file=sys.stderr)
                return 1
            if not _nonempty_file(os.path.join(src, bundle)):
                print(f"sops-decrypt: missing ciphertext {bundle}", file=sys.stderr)
                return 1
            expected_owner = (0, 0) if os.geteuid() == 0 else (os.geteuid(), os.getegid())
            if (uid, gid) != expected_owner:
                print(
                    f"sops-decrypt: {name} must install as root:root; "
                    f"refusing {uid_text}:{gid_text}",
                    file=sys.stderr,
                )
                return 1
            if legacy:
                if output != "value" or key != "*":
                    print(
                        f"sops-decrypt: legacy manifest row {name} may only extract a value",
                        file=sys.stderr,
                    )
                    return 1
            else:
                if key == "*":
                    print(
                        f"sops-decrypt: wildcard key is not allowed for {name}",
                        file=sys.stderr,
                    )
                    return 1
                if any(not re.fullmatch(r"[A-Za-z0-9_-]+", part) for part in key.split(".")):
                    print(
                        f"sops-decrypt: bad key path for {bundle}: {key}",
                        file=sys.stderr,
                    )
                    return 1
                if key != "hosts.server" and not key.startswith("hosts.server."):
                    print(
                        f"sops-decrypt: {name} key must be under hosts.server: {key}",
                        file=sys.stderr,
                    )
                    return 1
            if extract(bundle, key) != 0:
                print(
                    f"sops-decrypt: failed to decrypt {name} from {bundle}",
                    file=sys.stderr,
                )
                return 1
            if output == "value":
                text = Path(temporary).read_text(encoding="utf-8")
                if legacy:
                    value = _legacy_scalar(text)
                    if value is None:
                        print(
                            f"sops-decrypt: {name} is not a single scalar; cannot write it "
                            "as value",
                            file=sys.stderr,
                        )
                        return 1
                    Path(temporary).write_text(value + "\n", encoding="utf-8")
                else:
                    value, problem = _single_scalar(text)
                    if value is None:
                        print(
                            f"sops-decrypt: {name} {problem}",
                            file=sys.stderr,
                        )
                        return 1
                    Path(temporary).write_text(value + "\n", encoding="utf-8")
            if output == "env":
                text = Path(temporary).read_text(encoding="utf-8")
                rendered = _env_document(text)
                if rendered is None:
                    print(
                        f"sops-decrypt: {name} is not an R2 credential document; "
                        "cannot write it as env",
                        file=sys.stderr,
                    )
                    return 1
                Path(temporary).write_text(rendered, encoding="utf-8")
            destination = os.path.join(dst, name)
            _install_secret(temporary, destination, uid, gid, mode_text)
            Path(temporary).write_text("", encoding="utf-8")
            print(f"sops-decrypt: wrote {destination} ({uid_text}:{gid_text} {mode_text} {output})")
        return 0
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def sops_decrypt(argv: list[str]) -> int:
    try:
        return _sops_decrypt(argv)
    except OSError as error:
        print(f"sops-decrypt: {error}", file=sys.stderr)
        return 1


# ---------------------------------------------------------------------------
# selinux-policy-converge

MODULE_CIL = "/usr/share/selinux/homelab/homelab.cil"
PROXY_PORTS = (8385, 8384)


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


def _converge_ports() -> int:
    listing = _run(["semanage", "port", "-l"], capture=True)
    if listing.returncode != 0:
        return listing.returncode
    allowed: set[str] = set()
    for line in listing.stdout.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] == "http_port_t" and fields[1] == "tcp":
            for token in fields[2:]:
                allowed.add(token.replace(",", ""))

    for port in PROXY_PORTS:
        if str(port) in allowed:
            continue
        print(
            f"selinux-policy-converge: labelling tcp/{port} http_port_t",
            file=sys.stderr,
        )
        if (
            _run(["semanage", "port", "-a", "-t", "http_port_t", "-p", "tcp", str(port)]).returncode
            != 0
        ):
            result = _run(["semanage", "port", "-m", "-t", "http_port_t", "-p", "tcp", str(port)])
            if result.returncode != 0:
                return result.returncode
    return 0


def selinux_policy_converge(argv: list[str]) -> int:
    mode = argv[0] if argv else ""
    if mode == "module":
        return _converge_module()
    if mode == "ports":
        return _converge_ports()
    print("usage: selinux-policy-converge module|ports", file=sys.stderr)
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
    "secrets-seed": secrets_seed,
    "selinux-policy-converge": selinux_policy_converge,
    "sops-decrypt": sops_decrypt,
    "syncthing-hostcheck": syncthing_hostcheck,
    "user-password": user_password,
}
