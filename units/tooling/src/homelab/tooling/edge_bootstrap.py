"""The one operator step on a freshly installed public edge.

It writes only what an image may not carry: the operator's Caddy values, the
tailnet join key, an optional host key, the tailnet node identity and the
derived Caddy environment file. Secrets arrive on stdin, never in argv.
"""

from __future__ import annotations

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

from ._common import CliExit, env_default, run

PROG = "edge-bootstrap"
DOCUMENT_KEYS = ("TS_AUTHKEY",)
AUTHKEY_RE = re.compile(r"^tskey-[a-z]+-[A-Za-z0-9_-]+$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


class Die(Exception):
    pass


def _die(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)
    raise Die()


def _say(message: str) -> None:
    print(f"{PROG}: {message}")


def _warn(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)


def _note(message: str) -> None:
    print(message)


def _usage(code: int) -> None:
    print(
        """usage: edge-bootstrap [--force] [--commit <40-hex>] [--host-key <path>]

  --force          replace a secret this step already wrote (rotation); the
                   state record, the node ID and every validation stay as they
  --commit <sha>   the commit the booted image was built from, for a host whose
                   image carries no revision label
  --host-key       install this ed25519 host key instead of keeping the one
                   sshd generated at first boot (not needed for a normal edge)

The secret document arrives on stdin: TS_AUTHKEY, one KEY=value per line,
optional.""",
        file=sys.stderr,
    )
    raise CliExit(code)


def ensure_dir(path: str, mode: int, message: str) -> None:
    try:
        Path(path).mkdir(parents=True, exist_ok=True)
        os.chmod(path, mode)
    except OSError:
        _die(message)


def _gid(name: str) -> int:
    try:
        return grp.getgrnam(name).gr_gid
    except KeyError:
        return int(name)


def _uid(name: str) -> int:
    try:
        return pwd.getpwnam(name).pw_uid
    except KeyError:
        return int(name)


def atomic_write(path: str, content: str) -> None:
    target = Path(path)
    directory = target.parent
    fd = -1
    tmp = ""
    try:
        fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", dir=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = -1
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
        tmp = ""
        dir_fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        if fd >= 0:
            os.close(fd)
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise


def _main(argv: list[str]) -> int:
    os.umask(0o027)
    force = False
    commit_override = ""
    host_key = ""
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--force":
            force = True
        elif arg == "--commit":
            commit_override = argv[index + 1] if index + 1 < len(argv) else ""
            index += 1
        elif arg.startswith("--commit="):
            commit_override = arg.split("=", 1)[1]
        elif arg == "--host-key":
            host_key = argv[index + 1] if index + 1 < len(argv) else ""
            index += 1
        elif arg.startswith("--host-key="):
            host_key = arg.split("=", 1)[1]
        elif arg in {"-h", "--help"}:
            _usage(0)
        else:
            _usage(2)
        index += 1

    secrets_dir = env_default("DEPLOY_SECRETS_DIR", "/etc/homelab")
    state_dir = env_default("EDGE_STATE_DIR", "/var/lib/homelab")
    caddy_dir = env_default("EDGE_CADDY_DIR", "/etc/caddy")
    caddy_config = env_default("EDGE_CADDY_CONFIG", "/var/lib/materia/components/gateway/Caddyfile")
    caddy_group = env_default("EDGE_CADDY_GROUP", "1000")
    caddy_user = env_default("EDGE_CADDY_USER", "1000")
    caddy_home = env_default("EDGE_CADDY_HOME", "/var/lib/caddy")
    ssh_dir = env_default("EDGE_SSH_DIR", "/etc/ssh")
    site_env = f"{caddy_dir}/site.env"
    authkey_file = f"{secrets_dir}/tailscale-authkey"
    node_id_file = f"{state_dir}/tailnet-node-id"
    tailnet_wait = int(env_default("EDGE_TAILNET_WAIT", "30"))
    tailscale_bin = env_default("TAILSCALE_BIN", "tailscale")
    systemctl_bin = env_default("SYSTEMCTL_BIN", "systemctl")
    podman_bin = env_default("PODMAN_BIN", "podman")
    caddy_image = env_default("CADDY_IMAGE", "docker.io/library/caddy:2")
    ssh_keygen_bin = env_default("SSH_KEYGEN_BIN", "ssh-keygen")

    uid_proc = run(["id", "-u"], capture=True)
    if uid_proc.returncode != 0 or (uid_proc.stdout or "").strip() != "0":
        _die(f"run as root; it writes {secrets_dir}, {caddy_dir} and the SSH host key")

    fqdn = os.environ.get("SMORTRESS_FQDN", "")
    acme_email = os.environ.get("EDGE_ACME_EMAIL", "")
    if not fqdn:
        _die("set SMORTRESS_FQDN to the MagicDNS name of smortress (smortress.<tailnet>.ts.net)")
    if not acme_email:
        _die("set EDGE_ACME_EMAIL for ACME expiry notices")
    if commit_override and not COMMIT_RE.fullmatch(commit_override):
        _die(
            f"--commit takes the 40-character commit the image was built from, not "
            f"'{commit_override}'"
        )

    tailnet_domain = fqdn.split(".", 1)[1] if "." in fqdn else fqdn
    if "." not in tailnet_domain:
        _die(f"SMORTRESS_FQDN '{fqdn}' has no tailnet domain (want smortress.<tailnet>.ts.net)")
    immich_upstream = f"https://immich.{tailnet_domain}"
    opds_upstream = f"https://opds.{tailnet_domain}"
    cache_upstream = f"https://cache.{tailnet_domain}"

    offered: dict[str, str] = {}
    seen: set[str] = set()
    for raw in sys.stdin:
        line = raw[:-1] if raw.endswith("\n") else raw
        if line.endswith("\r"):
            line = line[:-1]
        if not any(not char.isspace() for char in line):
            continue
        if "=" not in line:
            _die("a stdin line is not KEY=value; the document is one KEY=value per line")
        key, value = line.split("=", 1)
        if key not in DOCUMENT_KEYS:
            _die(f"stdin key '{key}' is not one of: {' '.join(DOCUMENT_KEYS)}")
        if key in seen:
            _die(f"{key} appears twice on stdin")
        seen.add(key)
        offered[key] = value

    for key in DOCUMENT_KEYS:
        if key in seen and not offered.get(key):
            _die(f"{key} is blank; omit the line to keep the file it belongs to")
    value = offered.get("TS_AUTHKEY", "")
    if value and not AUTHKEY_RE.fullmatch(value):
        _die("TS_AUTHKEY is not a tailnet auth key (want tskey-auth-...)")
    for key in DOCUMENT_KEYS:
        value = offered.get(key, "")
        if value and any(char.isspace() for char in value):
            _die(f"{key} carries whitespace; its file holds one value on one line")

    targets = {"TS_AUTHKEY": authkey_file}
    missing: list[str] = []
    for key in DOCUMENT_KEYS:
        path = targets[key]
        want = offered.get(key, "")
        if not want:
            try:
                if not Path(path).is_file() or Path(path).stat().st_size == 0:
                    missing.append(key)
            except OSError:
                missing.append(key)
            continue
        if not Path(path).is_file() or Path(path).stat().st_size == 0:
            continue
        try:
            current = Path(path).read_text(encoding="utf-8").rstrip("\n")
        except OSError:
            current = ""
        if current == want:
            continue
        if not force:
            _die(
                f"{path} already holds a different value; --force rotates a secret this step wrote"
            )
    if missing:
        _die(f"stdin is missing {' '.join(missing)} and there is no file to keep")

    validate = [
        podman_bin,
        "run",
        "--rm",
        "--pull=missing",
        "--network=none",
        "--security-opt",
        "label=disable",
        "--volume",
        f"{caddy_config}:{caddy_config}:ro",
        "--env",
        f"SMORTRESS_FQDN={fqdn}",
        "--env",
        f"EDGE_ACME_EMAIL={acme_email}",
        "--env",
        f"IMMICH_UPSTREAM={immich_upstream}",
        "--env",
        f"OPDS_UPSTREAM={opds_upstream}",
        "--env",
        f"CACHE_UPSTREAM={cache_upstream}",
        "--entrypoint",
        "/usr/bin/caddy",
        caddy_image,
        "validate",
        "--config",
        caddy_config,
        "--adapter",
        "caddyfile",
    ]
    try:
        validated = subprocess.run(
            validate,
            stdout=subprocess.DEVNULL,
            check=False,
        )
        validated_rc = validated.returncode
    except OSError:
        validated_rc = 127
    if validated_rc != 0:
        _die(f"caddy refused {caddy_config} with these values; {site_env} is unchanged")

    ensure_dir(caddy_dir, 0o755, f"cannot create {caddy_dir}")
    try:
        fd, tmp = tempfile.mkstemp(prefix=".site.env.", dir=caddy_dir)
    except OSError:
        _die(f"cannot create a temporary file in {caddy_dir}")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(
                f"SMORTRESS_FQDN={fqdn}\n"
                f"EDGE_ACME_EMAIL={acme_email}\n"
                f"IMMICH_UPSTREAM={immich_upstream}\n"
                f"OPDS_UPSTREAM={opds_upstream}\n"
                f"CACHE_UPSTREAM={cache_upstream}\n"
            )
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        _die(f"cannot write {tmp}")
    try:
        os.chown(tmp, -1, _gid(caddy_group))
    except (OSError, ValueError):
        try:
            os.unlink(tmp)
        except OSError:
            pass
        _die(f"cannot give {tmp} to group {caddy_group}")
    os.chmod(tmp, 0o640)
    try:
        os.replace(tmp, site_env)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        _die(f"cannot install {site_env}")

    try:
        Path(caddy_home).mkdir(parents=True, exist_ok=True)
        os.chown(caddy_home, _uid(caddy_user), _gid(caddy_group))
        os.chmod(caddy_home, 0o750)
    except (OSError, ValueError):
        _die(f"cannot create {caddy_home} for {caddy_group}")
    restarted = run([systemctl_bin, "restart", "caddy.service"], capture=False)
    if restarted.returncode != 0:
        _die("cannot restart caddy.service")
    _say(f"wrote {site_env} (0640 root:{caddy_group}) and restarted caddy.service")

    ensure_dir(secrets_dir, 0o700, f"cannot create {secrets_dir}")
    for key in DOCUMENT_KEYS:
        value = offered.get(key, "")
        if not value:
            continue
        path = targets[key]
        if Path(path).is_file() and Path(path).stat().st_size > 0:
            try:
                if Path(path).read_text(encoding="utf-8").rstrip("\n") == value:
                    _say(f"{path} already holds this value; left alone")
                    continue
            except OSError:
                pass
        try:
            atomic_write(path, value + "\n")
        except OSError:
            _die(f"cannot write {path}")
        _say(f"wrote {path} (0600)")

    started = run([systemctl_bin, "start", "tailscale-up.service"], capture=False)
    if started.returncode != 0:
        _die("cannot start tailscale-up.service")
    _say("started tailscale-up.service")

    if not host_key:
        _say("keeping the host key sshd generated: no --host-key was given")
    else:
        if not Path(host_key).is_file() or not os.access(host_key, os.R_OK):
            _die(
                f"no host key at {host_key}; pass a readable ed25519 private key or omit --host-key"
            )
        derived_proc = run(
            [ssh_keygen_bin, "-y", "-f", host_key],
            capture=True,
            stdin_text="",
        )
        derived = (derived_proc.stdout or "").rstrip("\n")
        if derived_proc.returncode != 0:
            _die(f"{host_key} is not a key {ssh_keygen_bin} can read without a passphrase")
        if not derived.startswith("ssh-ed25519 "):
            _die(f"{host_key} is not an ed25519 key")
        public_path = Path(f"{host_key}.pub")
        if public_path.is_file() and os.access(public_path, os.R_OK):

            def first_two(text: str) -> str:
                return "\n".join(
                    " ".join(line.split()[:2]) for line in text.splitlines() if line.split()
                )

            if first_two(derived) != first_two(public_path.read_text(encoding="utf-8")):
                _die(f"{host_key}.pub does not match the public key {host_key} derives")
        ensure_dir(ssh_dir, 0o755, f"cannot create {ssh_dir}")
        target_key = Path(ssh_dir) / "ssh_host_ed25519_key"
        try:
            shutil.copyfile(host_key, target_key)
            os.chmod(target_key, 0o600)
        except OSError:
            _die(f"cannot install {target_key}")
        try:
            fd, tmp = tempfile.mkstemp(prefix=".ssh_host_ed25519_key.pub.", dir=ssh_dir)
        except OSError:
            _die(f"cannot create a temporary file in {ssh_dir}")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(derived + "\n")
        os.chmod(tmp, 0o644)
        try:
            os.replace(tmp, Path(ssh_dir) / "ssh_host_ed25519_key.pub")
        except OSError:
            _die(f"cannot install {ssh_dir}/ssh_host_ed25519_key.pub")
        for stale in (
            "ssh_host_rsa_key",
            "ssh_host_rsa_key.pub",
            "ssh_host_ecdsa_key",
            "ssh_host_ecdsa_key.pub",
        ):
            try:
                (Path(ssh_dir) / stale).unlink()
            except FileNotFoundError:
                pass
        restarted = run([systemctl_bin, "restart", "sshd"], capture=False)
        if restarted.returncode != 0:
            _die("cannot restart sshd")
        _say(f"installed {ssh_dir}/ssh_host_ed25519_key from {host_key} and restarted sshd")

    tailnet_id = ""
    tailnet_state = ""
    deadline = int(time.time()) + tailnet_wait
    while True:
        status_proc = run([tailscale_bin, "status", "--json"], capture=True)
        if status_proc.returncode == 0:
            try:
                document = json.loads(status_proc.stdout or "")
                tailnet_state = document.get("BackendState", "") or ""
                tailnet_id = (document.get("Self") or {}).get("ID", "") or ""
            except (json.JSONDecodeError, AttributeError):
                tailnet_state = ""
                tailnet_id = ""
            if tailnet_state == "Running" and tailnet_id:
                break
        if int(time.time()) >= deadline:
            _die(
                f"the tailnet is not up ({tailnet_state or f'no answer from {tailscale_bin}'}); "
                "tailscale-up.service writes /var/lib/homelab/tailscale-enrolled only after "
                "'tailscale up' succeeds -- read journalctl -u tailscale-up.service, then re-run"
            )
        time.sleep(1)

    ensure_dir(state_dir, 0o700, f"cannot create {state_dir}")
    try:
        atomic_write(node_id_file, tailnet_id + "\n")
    except OSError:
        _die(f"cannot write {node_id_file}")
    _say(f"pinned tailnet node {tailnet_id} in {node_id_file}")

    _say("bootstrap complete; this box now holds")
    _note(f"  {site_env}  SMORTRESS_FQDN, EDGE_ACME_EMAIL and the three Service upstreams")
    _note(f"  {secrets_dir}  the tailscale auth key")
    if host_key:
        _note(f"  {ssh_dir}/ssh_host_ed25519_key  the host key you named, installed for sshd")
    else:
        _note(
            f"  {ssh_dir}/ssh_host_ed25519_key  the identity sshd generated; logins are over the tailnet"
        )
    _note(f"  {node_id_file}  the tailnet node ID, pinned by ID and not by name")
    _say("still the operator's")
    _note(
        "  1. PYTHONPATH=units/boot-helper/src:units/tooling/src python3 -m homelab.tooling.cli verify-fleet "
        "from a checkout: the three public names over TLS,"
    )
    _note("     each answering as its own application, with certificates above 14 days.")
    _note("  2. tofu before that probe: if this box's public IPv4 is not the one committed in")
    _note(
        "     units/tofu/state/terraform.tfvars, update edge_ipv4, commit and apply first -- the probe"
    )
    _note("     resolves the three names, and until the records move they answer for whatever")
    _note("     they point at now. The tailnet policy is applied before the join key is minted,")
    _note("     for the same reason: a key can only carry a tag its owner may apply.")
    return 0


def command(argv: list[str]) -> int:
    previous_umask = os.umask(0o027)
    try:
        try:
            return _main(argv)
        except Die:
            return 1
        except CliExit as exc:
            return exc.code
    finally:
        os.umask(previous_umask)


COMMANDS = {"edge-bootstrap": command}
