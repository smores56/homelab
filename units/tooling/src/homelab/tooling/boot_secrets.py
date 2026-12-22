"""Build and verify the server's age-encrypted boot-only secret bundle.

The central SOPS vault stays the one tracked source of truth. `boot-secrets
render` decrypts only the indexed `hosts.server` boot leaves as the operator,
renders their manifest outputs in memory, and encrypts the resulting output
document with age to the host's canonical machine recipient. The ciphertext is
written for the host's root-only `/var/lib/homelab/boot-secrets`; no plaintext
value is printed or left in a temporary file.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, TextIO

from .secrets import BOOT_BUNDLE, MACHINE, load_index, output_shape, render_manifest

PROG = "boot-secrets"
FORMAT = "homelab-boot-secrets-v1"
DEFAULT_OUTPUT = (
    Path("units") / "hosts" / "server" / "state" / "ignition" / "operator" / "boot-secrets"
)
DEFAULT_MANIFEST = (
    Path("units")
    / "hosts"
    / "server"
    / "state"
    / "rootfs"
    / "usr"
    / "share"
    / "homelab"
    / "secrets.manifest"
)
NAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.yaml$")
KEY_PART_RE = re.compile(r"^[A-Za-z0-9_-]+$")
MODE_RE = re.compile(r"^0?[46]00$")


class BootSecretsError(Exception):
    """A boot bundle input or output was refused without exposing values."""


def _say(message: str, stream: TextIO | None = None) -> None:
    print(f"{PROG}: {message}", file=sys.stdout if stream is None else stream)


def _die(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


def validate_outputs(index: Any) -> list[dict[str, Any]]:
    if not isinstance(index, Mapping):
        raise BootSecretsError("index must be a JSON object")
    if "operator" in index:
        raise BootSecretsError("index has a retired operator file list")
    outputs = index.get("outputs")
    if not isinstance(outputs, list) or not outputs:
        raise BootSecretsError("index has no outputs")
    bundles = index.get("bundles")
    if not isinstance(bundles, dict):
        raise BootSecretsError("index has no bundles map")
    validated: list[dict[str, Any]] = []
    names: set[str] = set()
    for raw in outputs:
        if not isinstance(raw, dict):
            raise BootSecretsError("index output must be a mapping")
        name = raw.get("name")
        if not isinstance(name, str) or not NAME_RE.fullmatch(name):
            raise BootSecretsError(f"bad output name {name!r}")
        if name in names:
            raise BootSecretsError(f"duplicate output {name}")
        names.add(name)
        bundle = raw.get("bundle")
        if bundle != BOOT_BUNDLE:
            raise BootSecretsError(f"{name}: bundle must be {BOOT_BUNDLE}, got {bundle!r}")
        if bundles.get(name) != BOOT_BUNDLE:
            raise BootSecretsError(f"{name}: bundles[{name}] does not match output.bundle")
        if raw.get("uid") != "root" or raw.get("gid") != "root":
            raise BootSecretsError(f"{name}: output must be owned by root:root")
        mode = raw.get("mode")
        if not isinstance(mode, str) or not MODE_RE.fullmatch(mode):
            raise BootSecretsError(f"{name}: mode must be 0400 or 0600")
        shape = output_shape(raw)
        if shape not in {"value", "document", "env"}:
            raise BootSecretsError(f"{name}: unknown output {shape!r}")
        key = raw.get("key")
        if not isinstance(key, str) or key == "*" or not key:
            raise BootSecretsError(f"{name}: wildcard or empty key is not allowed")
        parts = key.split(".")
        if key != "hosts.server" and not key.startswith("hosts.server."):
            raise BootSecretsError(f"{name}: key must be under hosts.server: {key}")
        if any(not KEY_PART_RE.fullmatch(part) for part in parts):
            raise BootSecretsError(f"{name}: bad key path: {key}")
        validated.append(dict(raw))
    extra = sorted(set(bundles) - names)
    if extra:
        raise BootSecretsError(f"bundles names outputs with no entry: {', '.join(extra)}")
    return validated


def _single_scalar(text: str) -> str:
    if text == "" or len(text.splitlines()) != 1:
        raise BootSecretsError("value did not extract to one scalar")
    value = text.strip()
    if value.startswith('"'):
        value = value[1:]
    if value.endswith('"'):
        value = value[:-1]
    if value.startswith("'"):
        value = value[1:]
    if value.endswith("'"):
        value = value[:-1]
    if not value:
        raise BootSecretsError("value extracted to an empty scalar")
    return value


def _quote_scalar(value: str) -> str:
    safe = (
        bool(value)
        and value == value.strip()
        and "\n" not in value
        and not value.startswith(
            ("- ", "? ", ": ", "#", "{", "[", "&", "*", "!", "|", ">", "@", "`")
        )
        and ": " not in value
        and " #" not in value
        and not value.endswith(":")
        and value not in {"true", "false", "null", "~"}
        and not re.fullmatch(r"[-+]?[0-9]+(?:\.[0-9]+)?", value)
    )
    if safe:
        return value
    return "'" + value.replace("'", "''") + "'"


def _render_yaml(value: Any, indent: int = 0) -> list[str]:
    pad = " " * indent
    if isinstance(value, dict):
        lines: list[str] = []
        for key in value:
            item = value[key]
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
                raise BootSecretsError(f"document key is not a simple YAML key: {key!r}")
            if isinstance(item, dict):
                lines.append(f"{pad}{key}:")
                lines.extend(_render_yaml(item, indent + 2))
            elif isinstance(item, list):
                lines.append(f"{pad}{key}:")
                lines.extend(_render_yaml(item, indent + 2))
            elif isinstance(item, (str, int, float, bool)) or item is None:
                if item is None:
                    rendered = "null"
                elif isinstance(item, bool):
                    rendered = "true" if item else "false"
                else:
                    rendered = _quote_scalar(str(item))
                lines.append(f"{pad}{key}: {rendered}")
            else:
                raise BootSecretsError(f"document value for {key} is unsupported")
        return lines
    if isinstance(value, list):
        lines = []
        for item in value:
            if isinstance(item, dict):
                first = True
                for line in _render_yaml(item, indent + 2):
                    if first:
                        lines.append(f"{pad}- {line[indent + 2 :]}")
                        first = False
                    else:
                        lines.append(line)
            else:
                lines.append(f"{pad}- {_quote_scalar(str(item))}")
        return lines
    raise BootSecretsError("document output must be a mapping or list")


def _yaml_document(value: Any) -> str:
    lines = _render_yaml(value)
    if not lines:
        raise BootSecretsError("document output is empty")
    return "\n".join(lines) + "\n"


def _env_document(value: Any) -> str:
    if isinstance(value, str):
        parsed: dict[str, Any] = {}
        seen: set[str] = set()
        for line in value.splitlines():
            left = line.lstrip()
            if left == "" or left.startswith("#") or left in {"---", "..."}:
                continue
            colon = line.find(":")
            if colon <= 0:
                raise BootSecretsError("env output is not a credential mapping")
            key = line[:colon].strip()
            raw = line[colon + 1 :].strip()
            if len(raw) >= 2 and (
                (raw[0] == '"' and raw[-1] == '"') or (raw[0] == "'" and raw[-1] == "'")
            ):
                raw = raw[1:-1]
            if key in seen:
                raise BootSecretsError("env output repeats a credential key")
            seen.add(key)
            parsed[key] = raw
        value = parsed
    if not isinstance(value, dict) or set(value) != {"access_key_id", "secret_access_key"}:
        raise BootSecretsError("env output is not an R2 credential document")
    access = value.get("access_key_id")
    secret = value.get("secret_access_key")
    if not isinstance(access, str) or not isinstance(secret, str) or not access or not secret:
        raise BootSecretsError("env output is missing its R2 credential values")
    return f"AWS_ACCESS_KEY_ID={access}\nAWS_SECRET_ACCESS_KEY={secret}\nAWS_DEFAULT_REGION=auto\n"


def render_output_text(output: Mapping[str, Any], text: str) -> str:
    name = str(output["name"])
    shape = output_shape(dict(output))
    if shape == "value":
        try:
            return _single_scalar(text) + "\n"
        except BootSecretsError as exc:
            raise BootSecretsError(f"{name}: {exc}") from None
    if shape == "env":
        try:
            return _env_document(text)
        except BootSecretsError as exc:
            raise BootSecretsError(f"{name}: {exc}") from None
    if not text.strip():
        raise BootSecretsError(f"{name}: document output is empty")
    return text if text.endswith("\n") else text + "\n"


def render_output_value(output: Mapping[str, Any], value: Any) -> str:
    name = str(output["name"])
    shape = output_shape(dict(output))
    if shape == "value":
        if not isinstance(value, str) or not value.strip() or "\n" in value:
            raise BootSecretsError(f"{name}: value must be one non-empty scalar")
        return _single_scalar(value) + "\n"
    if shape == "env":
        try:
            return _env_document(value)
        except BootSecretsError as exc:
            raise BootSecretsError(f"{name}: {exc}") from None
    if isinstance(value, str):
        if not value.strip():
            raise BootSecretsError(f"{name}: document output is empty")
        return value if value.endswith("\n") else value + "\n"
    try:
        return _yaml_document(value)
    except BootSecretsError as exc:
        raise BootSecretsError(f"{name}: {exc}") from None


def _extract_key_path(key: str) -> str:
    parts = key.split(".")
    if any(not KEY_PART_RE.fullmatch(part) for part in parts):
        raise BootSecretsError(f"bad key path: {key}")
    return "".join(f'["{part}"]' for part in parts)


def _sops_extract(vault: Path, key: str, sops_bin: str) -> str:
    command = [
        sops_bin,
        "--decrypt",
        "--input-type",
        "yaml",
        "--output-type",
        "yaml",
        "--extract",
        _extract_key_path(key),
        str(vault),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise BootSecretsError(f"cannot run {Path(sops_bin).name}: {exc}") from None
    if completed.returncode != 0:
        raise BootSecretsError(
            f"failed to decrypt {key} from {vault.name} (sops exited {completed.returncode})"
        )
    return completed.stdout


_MISSING = object()


def _nested_lookup(document: Any, parts: Iterable[str]) -> Any:
    current = document
    for part in parts:
        if not isinstance(current, dict) or part not in current:
            return _MISSING
        current = current[part]
    return current


def _input_value(document: Mapping[str, Any], output: Mapping[str, Any]) -> Any:
    key = str(output["key"])
    name = str(output["name"])
    parts = key.split(".")
    candidates = [
        _nested_lookup(document, parts),
        _nested_lookup(document, parts[2:]) if len(parts) > 2 else _MISSING,
    ]
    for candidate in candidates:
        if candidate is not _MISSING:
            return candidate
    if name in document:
        return document[name]
    if key in document:
        return document[key]
    raise BootSecretsError(f"input is missing {name} ({key})")


def build_outputs(
    *,
    outputs: list[dict[str, Any]],
    vault: Path | None,
    input_path: Path | None,
    sops_bin: str,
) -> dict[str, str]:
    rendered: dict[str, str] = {}
    if input_path is not None:
        try:
            loaded = json.loads(input_path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise BootSecretsError(f"cannot read input {input_path}: {exc.strerror}") from None
        except json.JSONDecodeError:
            raise BootSecretsError(f"input {input_path} is not valid JSON") from None
        if not isinstance(loaded, dict):
            raise BootSecretsError(f"input {input_path} must be a JSON object")
        for output in outputs:
            value = _input_value(loaded, output)
            rendered[str(output["name"])] = render_output_value(output, value)
        return rendered
    assert vault is not None
    if not vault.is_file() or vault.stat().st_size == 0:
        raise BootSecretsError(f"central vault is missing or empty: {vault}")
    cached: dict[str, str] = {}
    for output in outputs:
        key = str(output["key"])
        if key not in cached:
            cached[key] = _sops_extract(vault, key, sops_bin)
        rendered[str(output["name"])] = render_output_text(output, cached[key])
    return rendered


def encode_bundle(outputs: Mapping[str, str]) -> bytes:
    payload = {
        "format": FORMAT,
        "outputs": {name: outputs[name] for name in sorted(outputs)},
    }
    return (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode("utf-8")


def encrypt_payload(plaintext: bytes, recipients: Iterable[str], age_bin: str) -> bytes:
    selected = list(recipients)
    if not selected:
        raise BootSecretsError("at least one age recipient is required")
    command = [age_bin, "--encrypt"]
    for recipient in selected:
        command.extend(["--recipient", recipient])
    try:
        completed = subprocess.run(
            command,
            input=plaintext,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise BootSecretsError(f"cannot run {Path(age_bin).name}: {exc}") from None
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        suffix = f": {detail}" if detail else ""
        raise BootSecretsError(f"age encryption failed{suffix}")
    if not completed.stdout:
        raise BootSecretsError("age encryption produced no ciphertext")
    return completed.stdout


def write_ciphertext(path: Path, ciphertext: bytes, *, force: bool) -> None:
    if path.exists() or path.is_symlink():
        if path.is_symlink():
            raise BootSecretsError(f"refusing to replace symlink {path}")
        if not force:
            raise BootSecretsError(f"{path} already exists; pass --force to replace it")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(ciphertext)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def default_recipients(explicit: list[str] | None) -> list[str]:
    if explicit:
        return list(explicit)
    env_value = os.environ.get("BOOT_SECRETS_RECIPIENT", "")
    if env_value:
        return [part.strip() for part in env_value.split(",") if part.strip()]
    return [MACHINE]


def render_bundle(
    repo: Path,
    *,
    index_path: Path | None = None,
    vault_path: Path | None = None,
    input_path: Path | None = None,
    output_path: Path | None = None,
    recipients: list[str] | None = None,
    force: bool = False,
    sops_bin: str | None = None,
    age_bin: str | None = None,
) -> Path:
    index = load_index(index_path or (repo / "units" / "secrets" / "state" / "index.json"))
    outputs = validate_outputs(index)
    resolved_output = output_path or (repo / DEFAULT_OUTPUT)
    if resolved_output.is_symlink():
        raise BootSecretsError(f"refusing to replace symlink {resolved_output}")
    if not force and resolved_output.exists():
        raise BootSecretsError(f"{resolved_output} already exists; pass --force to replace it")
    if input_path is not None and vault_path is not None:
        raise BootSecretsError("--input and --vault are mutually exclusive")
    vault = None
    if input_path is None:
        vault = vault_path or (repo / "units" / "materia" / "state" / "secrets" / "vault.yml")
    rendered = build_outputs(
        outputs=outputs,
        vault=vault,
        input_path=input_path,
        sops_bin=sops_bin or _env("SOPS_BIN", "sops"),
    )
    ciphertext = encrypt_payload(
        encode_bundle(rendered),
        default_recipients(recipients),
        age_bin or _env("AGE_BIN", "age"),
    )
    write_ciphertext(resolved_output, ciphertext, force=force)
    return resolved_output


def check_repository(
    repo: Path,
    *,
    index_path: Path | None = None,
    manifest_path: Path | None = None,
) -> list[str]:
    problems: list[str] = []
    try:
        index = load_index(index_path or (repo / "units" / "secrets" / "state" / "index.json"))
        outputs = validate_outputs(index)
    except (OSError, json.JSONDecodeError, BootSecretsError) as exc:
        return [f"index check failed: {exc}"]
    manifest = manifest_path or (repo / DEFAULT_MANIFEST)
    if not manifest.is_file():
        return [f"manifest is missing: {manifest}"]
    rendered = render_manifest(index).splitlines()
    committed = [
        line
        for line in manifest.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if rendered != committed:
        problems.append("manifest differs from the rendered index")
    vault = repo / "units" / "materia" / "state" / "secrets" / "vault.yml"
    if not vault.is_file():
        problems.append(f"central vault is missing: {vault}")
    else:
        from .secrets import yaml_key_paths

        paths = yaml_key_paths(vault.read_text(encoding="utf-8", errors="replace"))
        for output in outputs:
            if tuple(str(output["key"]).split(".")) not in paths:
                problems.append(f"{output['name']}: key does not resolve in central vault")
    return problems


def boot_secrets_command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="homelab-tooling boot-secrets", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    render = sub.add_parser("render", help="render the age-encrypted boot-only bundle")
    render.add_argument("--repo", default=".")
    render.add_argument("--index")
    render.add_argument("--vault")
    render.add_argument("--input")
    render.add_argument("--recipient", action="append", default=[])
    render.add_argument("--out")
    render.add_argument("--force", action="store_true")
    render.add_argument("--sops-bin")
    render.add_argument("--age-bin")

    check = sub.add_parser("check", help="keyless checks of index and manifest")
    check.add_argument("--repo", default=".")
    check.add_argument("--index")
    check.add_argument("--manifest")

    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()
    if args.command == "check":
        problems = check_repository(
            repo,
            index_path=Path(args.index).resolve() if args.index else None,
            manifest_path=Path(args.manifest).resolve() if args.manifest else None,
        )
        if problems:
            for problem in problems:
                _die(problem)
            return 1
        _say("boot-secrets: index, manifest and vault keys agree")
        return 0
    try:
        out = render_bundle(
            repo,
            index_path=Path(args.index).resolve() if args.index else None,
            vault_path=Path(args.vault).resolve() if args.vault else None,
            input_path=Path(args.input).resolve() if args.input else None,
            output_path=Path(args.out).absolute() if args.out else None,
            recipients=args.recipient,
            force=args.force,
            sops_bin=args.sops_bin,
            age_bin=args.age_bin,
        )
    except (BootSecretsError, OSError, json.JSONDecodeError) as exc:
        _die(str(exc))
        return 1
    _say(f"wrote age-encrypted boot bundle {out}")
    return 0


COMMANDS = {"boot-secrets": boot_secrets_command}
