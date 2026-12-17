"""The lock-pair rule the two lock suites share.

A config that pins tools is paired with the lock beside it: mise.<env>.lock for
mise.<env>.toml, mise.lock for the bare config. conventions.bats asks whether
the pair exists at the checkout root, lockfiles.bats whether the global lock
covers each pinned tool on the platforms it runs on; both read the pairing here
so the naming lives once.

    python3 tests/statics/lockfiles.py unpaired <dir>
    python3 tests/statics/lockfiles.py uncovered <dir>
"""

import pathlib
import sys
import tomllib

ALL_PLATFORMS = {"linux-x64", "linux-arm64", "macos-arm64"}
OS_PLATFORMS = {"linux": {"linux-x64", "linux-arm64"}, "macos": {"macos-arm64"}}


def pairs(root):
    """Every (config, lock, tools) in root, in config order."""
    root = pathlib.Path(root)
    # mise reads both the config.* and mise.* spellings; miserc is the
    # selection file mise reads before any config, not an environment named rc.
    configs = set(root.glob("config*.toml")) | set(root.glob("mise*.toml"))
    for config in sorted(c for c in configs if not c.name.startswith("miserc")):
        env = config.stem.removeprefix("config").removeprefix("mise").lstrip(".")
        lock_path = root / (f"mise.{env}.lock" if env else "mise.lock")
        yield config, lock_path, tomllib.loads(config.read_text()).get("tools", {})


def unpaired(root):
    """A config that pins tools with no lock beside it cannot install them."""
    return [
        f"{config.name} pins tools with no {lock_path.name}"
        for config, lock_path, tools in pairs(root)
        if tools and not lock_path.exists()
    ]


def uncovered(root):
    """A pinned tool with no checksummed entry for a platform it runs on."""
    missing = []
    for config, lock_path, tools in pairs(root):
        locked = tomllib.loads(lock_path.read_text()).get("tools", {}) if lock_path.exists() else {}
        for name, spec in tools.items():
            # `platforms` is this check's key, not mise's: a tool upstream does not
            # build for every architecture in its os list names what it publishes.
            if isinstance(spec, dict) and "platforms" in spec:
                want = set(spec["platforms"])
            elif isinstance(spec, dict) and "os" in spec:
                want = set().union(*(OS_PLATFORMS[o] for o in spec["os"]))
            else:
                want = ALL_PLATFORMS
            pin = spec["version"] if isinstance(spec, dict) else spec
            entries = [e for e in locked.get(name, []) if e.get("version") == pin]
            if not entries:
                missing.append(f"{config.name}: {name} = {pin} is not in {lock_path.name} (stale lock?)")
                continue
            # mise records only the version for pipx tools; the uv lock it writes
            # under locks/ pins them by hash. The entry names that path, so
            # a relocation in mise does not silently check a stale directory.
            if name.startswith("pipx:"):
                paths = [e["uv"]["path"] for e in entries if isinstance(e.get("uv"), dict)]
                uv_lock = lock_path.parent / paths[0] / "uv.lock" if paths else None
                text = uv_lock.read_text() if uv_lock and uv_lock.exists() else ""
                if f'version = "{pin}"' not in text or "sha256:" not in text:
                    where = paths[0] if paths else f"locks/{name.replace(':', '-')}/{pin}"
                    missing.append(
                        f"{config.name}: {name} = {pin} has no hashed uv lock at {where}"
                    )
                continue
            # An npm tool is one JS package for every platform; its aube lock
            # pins the tree by integrity hash.
            if name.startswith("npm:"):
                paths = [e["aube"]["path"] for e in entries if isinstance(e.get("aube"), dict)]
                aube_lock = lock_path.parent / paths[0] / "aube-lock.yaml" if paths else None
                text = aube_lock.read_text() if aube_lock and aube_lock.exists() else ""
                # YAML quotes scoped (@scope/pkg) keys, so accept both forms.
                key = f"{name.removeprefix('npm:')}@{pin}"
                if (f"{key}:" not in text and f"'{key}':" not in text) or "integrity: sha512-" not in text:
                    missing.append(f"{config.name}: {name} = {pin} has no hashed aube lock in {lock_path.name}")
                continue
            # A go: tool is built from source, so mise records only the version;
            # Go's checksum database pins the module.
            if name.startswith("go:"):
                continue
            have = {
                p.removeprefix("platforms.")
                for e in entries
                for p, v in e.items()
                if p.startswith("platforms.") and isinstance(v, dict) and v.get("checksum")
            }
            for platform in sorted(want - have):
                missing.append(f"{config.name}: {name} has no checksummed {platform} entry in {lock_path.name}")
    return missing


if __name__ == "__main__":
    check = {"unpaired": unpaired, "uncovered": uncovered}[sys.argv[1]]
    findings = check(sys.argv[2])
    print("\n".join(findings))
    sys.exit(1 if findings else 0)
