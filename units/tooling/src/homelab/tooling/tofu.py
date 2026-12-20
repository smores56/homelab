"""OpenTofu provider allowlist guard and the SOPS-backed Cloudflare wrapper."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

LOCK = re.compile(r'^provider[ \t]+"([^"]+)"', re.MULTILINE)
# A string, a comment, an identifier, a brace, `=`, or a comma. Strings come
# first so a `//` inside one ("https://...") is not read as a comment.
TOKEN = re.compile(
    r'"(?:[^"\\]|\\.)*"|#[^\n]*|//[^\n]*|/\*(?:[^*]|\*(?!/))*\*/'
    r"|[A-Za-z_][A-Za-z0-9_-]*|\{|\}|=",
    re.DOTALL,
)
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
LOCAL = re.compile(r"\.\.?/")


class ProviderGuardError(RuntimeError):
    """A fail-closed provider guard input error."""


def fail(message: str) -> None:
    print(message)


def tokenize(text: str) -> list[tuple[int, str]]:
    """Tokens with their offset, comments dropped: bodies are read by position."""
    out = []
    for match in TOKEN.finditer(text):
        token = match.group(0)
        if token[0] in "#/" and not token.startswith('"'):
            continue
        out.append((match.start(), token))
    return out


def unquote(token: str) -> str:
    return token[1:-1]


def blocks(
    tokens: list[tuple[int, str]],
) -> Iterator[tuple[str, list[str], list[tuple[int, str]], int]]:
    """Yield (kind, labels, body, offset) for each block that starts at depth zero."""
    i = 0
    depth = 0
    while i < len(tokens):
        _, token = tokens[i]
        if token == "{":
            depth += 1
        elif token == "}":
            depth -= 1
        elif depth == 0 and IDENT.fullmatch(token):
            labels = []
            j = i + 1
            while j < len(tokens) and tokens[j][1].startswith('"'):
                labels.append(unquote(tokens[j][1]))
                j += 1
            if j < len(tokens) and tokens[j][1] == "{":
                nested = 1
                k = j + 1
                while k < len(tokens) and nested:
                    if tokens[k][1] == "{":
                        nested += 1
                    elif tokens[k][1] == "}":
                        nested -= 1
                    k += 1
                yield token, labels, tokens[j + 1 : k - 1], tokens[i][0]
                i = k
                continue
        i += 1


def assignments(
    body: list[tuple[int, str]],
) -> Iterator[tuple[str, str, int]]:
    """Yield (name, value, offset) for every `name = <string|block>` at depth 0."""
    i = 0
    depth = 0
    while i < len(body):
        _, token = body[i]
        if token == "{":
            depth += 1
        elif token == "}":
            depth -= 1
        elif depth == 0 and IDENT.fullmatch(token) and i + 1 < len(body):
            if body[i + 1][1] == "=":
                value = body[i + 2] if i + 2 < len(body) else ("", "")
                yield token, value[1], body[i][0]
                i += 3
                continue
        i += 1


def locked_sources(config: Path) -> list[str]:
    lock = config / ".terraform.lock.hcl"
    if not lock.is_file():
        raise ProviderGuardError(f"FAIL {lock} is missing; the provider allowlist is the lock file")
    sources = []
    for address in LOCK.findall(lock.read_text()):
        # `registry.opentofu.org/cloudflare/cloudflare` is `cloudflare/cloudflare`.
        sources.append("/".join(address.split("/")[-2:]))
    if not sources:
        raise ProviderGuardError(f"FAIL {lock} names no provider")
    return sources


def provider_entries(
    body: list[tuple[int, str]],
) -> Iterator[tuple[str, str | None, int]]:
    """Yield (name, source, offset) for each `required_providers` entry."""
    i = 0
    depth = 0
    while i < len(body):
        _, token = body[i]
        if token == "{":
            depth += 1
        elif token == "}":
            depth -= 1
        elif depth == 0 and IDENT.fullmatch(token) and i + 1 < len(body) and body[i + 1][1] == "=":
            name = token
            j = i + 2
            if j < len(body) and body[j][1] == "{":
                nested = 1
                k = j + 1
                while k < len(body) and nested:
                    if body[k][1] == "{":
                        nested += 1
                    elif body[k][1] == "}":
                        nested -= 1
                    k += 1
                source = None
                for key, value, _ in assignments(body[j + 1 : k - 1]):
                    if key == "source" and value.startswith('"'):
                        source = unquote(value)
                yield name, source if source is not None else f"hashicorp/{name}", body[i][0]
                i = k
                continue
            if j < len(body) and body[j][1].startswith('"'):
                # A bare constraint string carries the implied hashicorp source.
                yield name, f"hashicorp/{name}", body[i][0]
                i = j + 1
                continue
        i += 1


def check_tofu_providers_command(argv: list[str]) -> int:
    if len(argv) > 1:
        print("usage: homelab-tooling check-tofu-providers [DIR]", file=sys.stderr)
        return 1
    config = Path(argv[0] if len(argv) == 1 else "units/tofu/state")
    if not config.is_dir():
        print(f"FAIL {config} is not a directory", file=sys.stderr)
        return 1

    try:
        allowed = locked_sources(config)
    except ProviderGuardError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    files = sorted(p for p in config.glob("*.tf") if p.is_file())
    if not files:
        print(f"FAIL {config} holds no *.tf config", file=sys.stderr)
        return 1

    bad = 0
    for path in files:
        text = path.read_text()

        def line_at(offset: int, text: str = text) -> int:
            return text.count("\n", 0, offset) + 1

        tokens = tokenize(text)
        for kind, labels, body, offset in blocks(tokens):
            line = line_at(offset)
            if kind == "terraform":
                # `required_providers` is the one nested block with no label;
                # `backend "s3"` and the test blocks carry one.
                for _, nested_labels, nested, _ in blocks(body):
                    if nested_labels:
                        continue
                    for name, source, entry_offset in provider_entries(nested):
                        if source not in allowed:
                            fail(
                                f"{path}:{line_at(entry_offset)} required_providers names "
                                f"{name} ({source}); the lock file allows {', '.join(allowed)}"
                            )
                            bad = 1
            elif kind == "module":
                name = labels[0] if labels else "<unnamed>"
                source = None
                for key, value, _ in assignments(body):
                    if key == "source" and value.startswith('"'):
                        source = unquote(value)
                if source is None:
                    fail(f"{path}:{line} module {name} declares no source")
                    bad = 1
                elif not LOCAL.match(source):
                    fail(
                        f"{path}:{line} module {name} has source {source}; "
                        "only a local ./ or ../ path is allowed"
                    )
                    bad = 1

    if bad:
        fail("tofu init would fetch a provider or module this repository did not review")
        return 1
    print(f"ok   required_providers names only {', '.join(allowed)}; every module source is local")
    return 0


def _readable(path: str) -> bool:
    return os.access(path, os.R_OK)


CENTRAL_VAULT = "units/materia/state/secrets/vault.yml"
PLATFORM_ZONE_RW_EXTRACT = '["tofu"]["cloudflare"]["api_tokens"]["platform_zone_rw"]'
TOFU_STATE_RW_ID_EXTRACT = (
    '["tofu"]["cloudflare"]["r2_access_keys"]["tofu_state_rw"]["access_key_id"]'
)
TOFU_STATE_RW_SECRET_EXTRACT = (
    '["tofu"]["cloudflare"]["r2_access_keys"]["tofu_state_rw"]["secret_access_key"]'
)


def _sops_extract_optional(secrets_file: str, extract: str, env: dict[str, str]) -> str:
    result = subprocess.run(
        ["sops", "-d", "--extract", extract, secrets_file],
        capture_output=True,
        text=True,
        env=env,
    )
    if result.returncode != 0:
        return ""
    return result.stdout.rstrip("\n")


def tofu_cloudflare_command(argv: list[str]) -> int:
    inside = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if inside.returncode != 0:
        detail = inside.stderr.strip()
        if detail:
            print(detail, file=sys.stderr)
        return inside.returncode
    root = inside.stdout.strip()
    env = os.environ.copy()
    secrets_file = env.get("CLOUDFLARE_SECRETS_FILE") or f"{root}/{CENTRAL_VAULT}"

    # The repo state is authoritative. A state directory left over from the old
    # `just cloudflare-apply` flow leaves tofu with no state, which plans a
    # whole-zone create that Cloudflare then rejects object by object (409 on
    # every existing application and record). Refuse before that can happen.
    legacy_state = env.get("CLOUDFLARE_LEGACY_TOFU_DIR") or "/var/lib/cloudflare-tofu"
    if os.path.exists(legacy_state) and env.get("CLOUDFLARE_IGNORE_LEGACY_TOFU_DIR", "") == "":
        print(
            f"tofu-cloudflare: {legacy_state} exists, but this repository state is authoritative.",
            file=sys.stderr,
        )
        print(
            f"Remove it (sudo rm -rf {legacy_state}) or set CLOUDFLARE_IGNORE_LEGACY_TOFU_DIR=1.",
            file=sys.stderr,
        )
        return 1

    token = env.get("CLOUDFLARE_API_TOKEN", "")
    if not token:
        if not _readable(secrets_file):
            print(
                f"tofu-cloudflare: cannot read {secrets_file}; set CLOUDFLARE_SECRETS_FILE",
                file=sys.stderr,
            )
            return 1
        result = subprocess.run(
            ["sops", "-d", "--extract", PLATFORM_ZONE_RW_EXTRACT, secrets_file],
            capture_output=True,
            text=True,
            env=env,
        )
        if result.returncode != 0:
            detail = result.stderr.strip()
            if detail:
                print(detail, file=sys.stderr)
            return result.returncode
        token = result.stdout.rstrip("\n")
        env["CLOUDFLARE_API_TOKEN"] = token

    # The state backend has its own credential: a dedicated R2 token scoped to
    # `homelab-tofu-state` only. The host's restic pair must not reach it, because
    # the state decides what the next apply does; a leaked backup key should be able
    # to lose backups at worst, never retarget the edge. Same file, different keys.
    access_key = env.get("AWS_ACCESS_KEY_ID", "")
    secret_key = env.get("AWS_SECRET_ACCESS_KEY", "")
    if not access_key or not secret_key:
        if not _readable(secrets_file):
            print(
                f"tofu-cloudflare: cannot read {secrets_file}; set CLOUDFLARE_SECRETS_FILE",
                file=sys.stderr,
            )
            return 1
        if not access_key:
            access_key = _sops_extract_optional(secrets_file, TOFU_STATE_RW_ID_EXTRACT, env)
        if not secret_key:
            secret_key = _sops_extract_optional(secrets_file, TOFU_STATE_RW_SECRET_EXTRACT, env)
        if not access_key or not secret_key:
            print(
                "tofu-cloudflare: tofu.cloudflare.r2_access_keys.tofu_state_rw.access_key_id / "
                "tofu.cloudflare.r2_access_keys.tofu_state_rw.secret_access_key are missing "
                f"from {secrets_file}.",
                file=sys.stderr,
            )
            print(
                "Add the state-scoped R2 pair (docs/secrets.md); the restic pair is not used here.",
                file=sys.stderr,
            )
            return 1
        env["AWS_ACCESS_KEY_ID"] = access_key
        env["AWS_SECRET_ACCESS_KEY"] = secret_key

    # R2 has no region; the backend and the SDK still want one.
    env["AWS_DEFAULT_REGION"] = env.get("AWS_DEFAULT_REGION") or "auto"
    result = subprocess.run(["tofu", f"-chdir={root}/units/tofu/state", *argv], env=env)
    return result.returncode


COMMANDS = {
    "check-tofu-providers": check_tofu_providers_command,
    "tofu-cloudflare": tofu_cloudflare_command,
}
