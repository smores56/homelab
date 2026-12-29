"""Multi-layer updater behavior: independent streams, rollback, metadata, first boot."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def write_executable(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def host_release() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key.strip()] = value
    return values


HOST = host_release()
HOST_ID = HOST.get("ID", "")
HOST_VERSION = HOST.get("VERSION_ID", "")


class Harness:
    def __init__(self, tmp_path: Path, layers: list[dict[str, object]] | None = None) -> None:
        self.tmp = tmp_path
        self.stub = tmp_path / "stub"
        self.ext = tmp_path / "ext"
        self.release = tmp_path / "release"
        self.shadow = tmp_path / "shadow"
        self.plane = tmp_path / "plane"
        self.etc = tmp_path / "etc"
        self.tmpdir = tmp_path / "tmp"
        self.log = tmp_path / "calls"
        for directory in (
            self.stub,
            self.ext,
            self.release,
            self.shadow,
            self.plane / "usr/lib/extension-release.d",
            self.tmpdir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        self.log.write_text("", encoding="utf-8")
        self.config = tmp_path / "layers.toml"
        self.layers = layers or [
            {"name": "laptop-desktop", "asset": "laptop-desktop.sysext.raw"},
            {"name": "laptop-apps", "asset": "laptop-apps.sysext.raw"},
        ]
        self.write_config(self.layers)
        write_executable(
            self.stub / "curl",
            """#!/usr/bin/env bash
printf 'curl %s\\n' "${*}" >>"$STUB_LOG"
out='' url=''
while (($#)); do
    case $1 in
        -o)
            out=$2
            shift 2
            ;;
        -*)
            shift
            ;;
        *)
            url=$1
            shift
            ;;
    esac
done
file=${url##*/}
[[ -f $STUB_RELEASE/$file ]] || exit 22
cp "$STUB_RELEASE/$file" "$out"
""",
        )
        write_executable(
            self.stub / "systemd-dissect",
            """#!/usr/bin/env bash
printf 'systemd-dissect %s\\n' "$*" >>"$STUB_LOG"
args=("$@")
n=${#args[@]}
image=${args[$((n - 2))]}
dir=${args[$((n - 1))]}
asset=${image##*/}
layer=${asset%.sysext.raw}
install -d "$dir/usr/lib/extension-release.d"
cp "$image" "$dir/usr/lib/extension-release.d/extension-release.$layer"
""",
        )
        write_executable(
            self.stub / "systemd-sysext",
            """#!/usr/bin/env bash
printf 'systemd-sysext %s\\n' "$*" >>"$STUB_LOG"
count_file=$STUB_TMP/refresh-count
count=$(cat "$count_file" 2>/dev/null || printf 0)
printf '%s\\n' "$((count + 1))" >"$count_file"
for img in "$SYSEXT_DIR"/*.sysext.raw; do
    [[ -f $img ]] || continue
    asset=${img##*/}
    layer=${asset%.sysext.raw}
    if [[ $count == 0 && ${STUB_FAIL_LAYER:-} == "$layer" ]]; then
        rm -f "$SYSEXT_PLANE_ROOT/usr/lib/extension-release.d/extension-release.$layer"
        continue
    fi
    install -d "$SYSEXT_PLANE_ROOT/usr/lib/extension-release.d"
    cp "$img" "$SYSEXT_PLANE_ROOT/usr/lib/extension-release.d/extension-release.$layer"
    cap=$(sed -n 's/^CAPABILITY=//p' "$img")
    if [[ -n $cap ]]; then
        install -d "$SYSEXT_PLANE_ROOT$(dirname "$cap")"
        touch "$SYSEXT_PLANE_ROOT$cap"
    fi
done
exit "${STUB_MERGE_RC:-0}"
""",
        )
        write_executable(
            self.stub / "umount",
            """#!/usr/bin/env bash
printf 'umount %s\\n' "${*}" >>"$STUB_LOG"
[[ -d ${1:-} ]] && find "$1" -mindepth 1 -delete
exit 0
""",
        )
        self.base_env = {
            "PATH": f"{self.stub}:{os.environ['PATH']}",
            "PYTHONPATH": str(REPO / "packages/boot/src"),
            "STUB_LOG": str(self.log),
            "STUB_RELEASE": str(self.release),
            "STUB_TMP": str(self.tmpdir),
            "SYSEXT_CONFIG": str(self.config),
            "SYSEXT_REPO": "smores56/homelab",
            "SYSEXT_DIR": str(self.ext),
            "SYSEXT_SHADOW_DIRS": str(self.shadow),
            "SYSEXT_PLANE_ROOT": str(self.plane),
            "SYSEXT_ETC_ROOT": str(self.etc),
            "SYSEXT_SYSTEMD_RUN": str(tmp_path / "absent-systemd-run"),
            "TMPDIR": str(self.tmpdir),
        }
        for key in ("SYSEXT_NAME", "SYSEXT_LAYERS", "SYSEXT_HOST"):
            self.base_env.pop(key, None)

    def write_config(self, layers: list[dict[str, object]]) -> None:
        lines = ['host = "laptop"', ""]
        for layer in layers:
            name = str(layer["name"])
            asset = str(layer.get("asset", f"{name}.sysext.raw"))
            enable = layer.get("enable_units", [])
            enable_user = layer.get("enable_user_units", [])
            requires = layer.get("requires", [])
            assert isinstance(enable, list)
            assert isinstance(enable_user, list)
            assert isinstance(requires, list)
            lines.extend(
                [
                    "[[layers]]",
                    f'name = "{name}"',
                    f'asset = "{asset}"',
                    f'release = "sysext-{name}-latest"',
                    f'extension_release = "extension-release.{name}"',
                    f"required = {'true' if layer.get('required') else 'false'}",
                    f'capability = "{layer.get("capability", "")}"',
                    f"enable_units = {json.dumps(enable)}",
                    f"enable_user_units = {json.dumps(enable_user)}",
                    f"sysusers = {'true' if layer.get('sysusers') else 'false'}",
                    f"tmpfiles = {'true' if layer.get('tmpfiles') else 'false'}",
                    f"udev_reload = {'true' if layer.get('udev_reload') else 'false'}",
                    "restart_units = []",
                    "reload_or_restart_units = []",
                    f"reload_manager = {'true' if layer.get('reload_manager') else 'false'}",
                    f"requires = {json.dumps(requires)}",
                    "",
                ]
            )
        self.config.write_text("\n".join(lines), encoding="utf-8")

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        merged = {**os.environ, **self.base_env, **env}
        return subprocess.run(
            [sys.executable, "-m", "homelab.boot.cli", "sysext-update", *args],
            cwd=REPO,
            env=merged,
            capture_output=True,
            text=True,
            check=False,
        )

    def publish(
        self,
        asset: str,
        *,
        version: str | None = None,
        metadata: str = "",
        capability: str = "",
        label: str = "",
    ) -> bytes:
        lines = [f"ID={HOST_ID}", f"VERSION_ID={version or HOST_VERSION}"]
        if metadata:
            lines.append(metadata.rstrip("\n"))
        if capability:
            lines.append(f"CAPABILITY={capability}")
        lines.append(f"# {label or asset}")
        raw = ("\n".join(lines) + "\n").encode()
        (self.release / asset).write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        (self.release / f"{asset}.sha256").write_text(f"{digest}  {asset}\n", encoding="utf-8")
        return raw

    def log_lines(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines()


def test_no_layers_is_a_harmless_noop(tmp_path: Path) -> None:
    h = Harness(tmp_path, layers=[])
    h.write_config([])
    for args in ((), ("--boot",), ("--first-boot",)):
        proc = h.run(*args)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "no layers configured" in proc.stdout
    assert h.log_lines() == []


def test_boot_retires_unconfigured_legacy_asset_and_rollback_copy(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    legacy = h.ext / "laptop.sysext.raw"
    legacy.write_text("legacy\n", encoding="utf-8")
    previous = h.ext / "laptop.sysext.raw.prev"
    previous.write_text("older\n", encoding="utf-8")

    proc = h.run("--boot")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not legacy.exists()
    assert not previous.exists()
    assert "boot: retired legacy laptop.sysext.raw" in proc.stdout
    assert "systemd-sysext --no-reload refresh" in h.log_lines()


def test_update_retires_legacy_asset_and_prev_when_layers_are_unchanged(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("laptop-desktop.sysext.raw", label="desktop")
    h.publish("laptop-apps.sysext.raw", label="apps")
    for asset in ("laptop-desktop.sysext.raw", "laptop-apps.sysext.raw"):
        (h.ext / asset).write_bytes((h.release / asset).read_bytes())
    legacy = h.ext / "laptop.sysext.raw"
    legacy.write_text("legacy\n", encoding="utf-8")
    previous = h.ext / "laptop.sysext.raw.prev"
    previous.write_text("older\n", encoding="utf-8")

    proc = h.run()

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not legacy.exists()
    assert not previous.exists()
    assert "retired legacy laptop.sysext.raw" in proc.stdout
    refreshes = [line for line in h.log_lines() if line.startswith("systemd-sysext ")]
    assert refreshes == ["systemd-sysext refresh"]


def test_update_installing_named_layers_retires_legacy_asset_and_prev(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("laptop-desktop.sysext.raw", label="desktop")
    h.publish("laptop-apps.sysext.raw", label="apps")
    legacy = h.ext / "laptop.sysext.raw"
    legacy.write_text("legacy\n", encoding="utf-8")
    previous = h.ext / "laptop.sysext.raw.prev"
    previous.write_text("older\n", encoding="utf-8")

    proc = h.run()

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not legacy.exists()
    assert not previous.exists()
    assert (h.ext / "laptop-desktop.sysext.raw").is_file()
    assert (h.ext / "laptop-apps.sysext.raw").is_file()


def test_first_boot_fetches_when_legacy_supplies_session_capability(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    layers: list[dict[str, object]] = [
        {
            "name": "laptop-desktop-runtime",
            "asset": "laptop-desktop-runtime.sysext.raw",
            "required": True,
            "capability": "/usr/bin/pipewire",
        },
        {
            "name": "laptop-session-apps",
            "asset": "laptop-session-apps.sysext.raw",
            "required": True,
            "capability": "/usr/bin/start-umbriel",
        },
    ]
    for layer in layers:
        h.publish(
            str(layer["asset"]),
            capability=str(layer["capability"]),
            label=str(layer["name"]),
        )
    h.write_config(layers)
    legacy = h.ext / "laptop.sysext.raw"
    legacy.write_text("legacy\n", encoding="utf-8")
    session = h.plane / "usr/bin/start-umbriel"
    session.parent.mkdir(parents=True)
    session.write_text("legacy merged\n", encoding="utf-8")

    proc = h.run("--first-boot")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not legacy.exists()
    for layer in layers:
        assert (h.ext / str(layer["asset"])).is_file()
    assert (h.plane / "usr/bin/pipewire").is_file()


def test_layers_use_independent_streams_digests_and_prev_copies(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    old_a = h.publish("laptop-desktop.sysext.raw", label="desktop old")
    h.publish("laptop-apps.sysext.raw", label="apps current")
    (h.ext / "laptop-desktop.sysext.raw").write_bytes(old_a)
    (h.ext / "laptop-apps.sysext.raw").write_bytes(
        (h.release / "laptop-apps.sysext.raw").read_bytes()
    )
    h.publish("laptop-desktop.sysext.raw", label="desktop new")

    proc = h.run()

    assert proc.returncode == 0, proc.stdout + proc.stderr
    new_a = (h.release / "laptop-desktop.sysext.raw").read_bytes()
    assert (h.ext / "laptop-desktop.sysext.raw").read_bytes() == new_a
    assert (h.ext / "laptop-desktop.sysext.raw.prev").read_bytes() == old_a
    assert not (h.ext / "laptop-apps.sysext.raw.prev").exists()
    log = h.log_lines()
    assert any(
        "releases/download/sysext-laptop-desktop-latest/laptop-desktop.sysext.raw" in line
        for line in log
    )
    assert any(
        "releases/download/sysext-laptop-apps-latest/laptop-apps.sysext.raw.sha256" in line
        for line in log
    )
    assert not any(line.endswith("/laptop-apps.sysext.raw") for line in log)
    refreshes = [line for line in log if line.startswith("systemd-sysext ")]
    assert refreshes == ["systemd-sysext refresh"]


def test_metadata_reload_restart_lines_are_carried_and_probed(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    metadata = (
        "EXTENSION_RELOAD_MANAGER=1\n"
        "EXTENSION_RESTART_UNITS=session.service\n"
        "EXTENSION_RELOAD_OR_RESTART_UNITS=portal.service shell.service"
    )
    h.publish("laptop-desktop.sysext.raw", metadata=metadata, label="metadata")
    h.publish("laptop-apps.sysext.raw", label="apps")
    h.write_config(
        [
            {
                "name": "laptop-desktop",
                "asset": "laptop-desktop.sysext.raw",
                "reload_manager": True,
                "restart_units": ["session.service"],
                "reload_or_restart_units": ["portal.service", "shell.service"],
            },
            {"name": "laptop-apps", "asset": "laptop-apps.sysext.raw"},
        ]
    )

    proc = h.run()

    assert proc.returncode == 0, proc.stdout + proc.stderr
    merged = (h.plane / "usr/lib/extension-release.d/extension-release.laptop-desktop").read_text()
    assert "EXTENSION_RELOAD_MANAGER=1" in merged
    assert "EXTENSION_RESTART_UNITS=session.service" in merged
    assert "EXTENSION_RELOAD_OR_RESTART_UNITS=portal.service shell.service" in merged


def test_probe_failure_restores_only_the_failing_layers_prev_and_refreshes_again(
    tmp_path: Path,
) -> None:
    h = Harness(tmp_path)
    old_a = h.publish("laptop-desktop.sysext.raw", label="desktop old")
    old_b = h.publish("laptop-apps.sysext.raw", label="apps old")
    (h.ext / "laptop-desktop.sysext.raw").write_bytes(old_a)
    (h.ext / "laptop-apps.sysext.raw").write_bytes(old_b)
    new_a = h.publish("laptop-desktop.sysext.raw", label="desktop new")
    new_b = h.publish("laptop-apps.sysext.raw", label="apps new")
    assert new_a != old_a and new_b != old_b

    proc = h.run(STUB_FAIL_LAYER="laptop-apps")

    assert proc.returncode != 0
    assert "rolled back failed layer laptop-apps" in proc.stderr
    assert (h.ext / "laptop-desktop.sysext.raw").read_bytes() == new_a
    assert (h.ext / "laptop-apps.sysext.raw").read_bytes() == old_b
    assert (h.ext / "laptop-desktop.sysext.raw.prev").read_bytes() == old_a
    assert (h.ext / "laptop-apps.sysext.raw.prev").read_bytes() == old_b
    refreshes = [line for line in h.log_lines() if line.startswith("systemd-sysext ")]
    assert refreshes == ["systemd-sysext refresh"] * 2
    plane_b = (h.plane / "usr/lib/extension-release.d/extension-release.laptop-apps").read_bytes()
    assert plane_b == old_b


def test_probe_failure_of_a_new_layer_removes_it_and_its_enable_links(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("laptop-apps.sysext.raw", label="new")
    h.write_config(
        [
            {
                "name": "laptop-apps",
                "asset": "laptop-apps.sysext.raw",
                "enable_units": ["multi-user.target:demo.service", "demo.timer"],
            }
        ]
    )

    proc = h.run(STUB_FAIL_LAYER="laptop-apps")

    assert proc.returncode != 0
    assert not (h.ext / "laptop-apps.sysext.raw").exists()
    link = h.etc / "systemd/system/multi-user.target.wants/demo.service"
    assert not link.exists() and not link.is_symlink()
    refreshes = [line for line in h.log_lines() if line.startswith("systemd-sysext ")]
    assert len(refreshes) == 2


def test_enabled_units_are_linked_outside_etc_payload(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("laptop-apps.sysext.raw", label="units")
    h.write_config(
        [
            {
                "name": "laptop-apps",
                "asset": "laptop-apps.sysext.raw",
                "enable_units": ["multi-user.target:demo.service", "demo.timer"],
            }
        ]
    )

    proc = h.run()

    assert proc.returncode == 0, proc.stdout + proc.stderr
    service_link = h.etc / "systemd/system/multi-user.target.wants/demo.service"
    timer_link = h.etc / "systemd/system/multi-user.target.wants/demo.timer"
    assert service_link.is_symlink()
    assert os.readlink(service_link) == "/usr/lib/systemd/system/demo.service"
    assert timer_link.is_symlink()
    assert os.readlink(timer_link) == "/usr/lib/systemd/system/demo.timer"


def test_first_boot_fetches_required_layer_and_proves_capability(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish(
        "laptop-apps.sysext.raw",
        capability="/usr/bin/start-umbriel",
        label="required",
    )
    h.write_config(
        [
            {
                "name": "laptop-apps",
                "asset": "laptop-apps.sysext.raw",
                "required": True,
                "capability": "/usr/bin/start-umbriel",
            }
        ]
    )

    proc = h.run("--first-boot")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (h.ext / "laptop-apps.sysext.raw").is_file()
    assert (h.plane / "usr/bin/start-umbriel").is_file()


def test_first_boot_fails_when_required_capability_never_lands(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("laptop-apps.sysext.raw", label="no capability")
    h.write_config(
        [
            {
                "name": "laptop-apps",
                "asset": "laptop-apps.sysext.raw",
                "required": True,
                "capability": "/usr/bin/start-umbriel",
            }
        ]
    )

    proc = h.run("--first-boot")

    assert proc.returncode != 0
    assert "required capability is missing" in proc.stderr


def test_first_boot_skips_network_when_capability_is_already_merged(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("laptop-apps.sysext.raw", label="required")
    h.write_config(
        [
            {
                "name": "laptop-apps",
                "asset": "laptop-apps.sysext.raw",
                "required": True,
                "capability": "/usr/bin/start-umbriel",
            }
        ]
    )
    capability = h.plane / "usr/bin/start-umbriel"
    capability.parent.mkdir(parents=True)
    capability.write_text("already there\n", encoding="utf-8")

    proc = h.run("--first-boot")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not any(line.startswith("curl ") for line in h.log_lines())
    assert not any(line.startswith("systemd-sysext ") for line in h.log_lines())


def test_first_boot_unit_is_bounded_and_ordered_before_greetd() -> None:
    template = (REPO / "hosts/laptop/boot/systemd/sysext-first-boot.service").read_text(
        encoding="utf-8"
    )
    assert "ConditionPathExists=!/usr/bin/pipewire" in template
    assert "Before=greetd.service" in template
    assert "--kill-after=30 300 /usr/libexec/sysext-update --first-boot" in template
    assert "TimeoutStartSec=360" in template
    assert "ExecStartPost=/usr/bin/test -e /usr/bin/start-umbriel" in template
    session = (REPO / "hosts/laptop/src/homelab/laptop/session.py").read_text(encoding="utf-8")
    assert "starting a login shell" in session
    assert 'command = [shell, "-l"]' in session


def _stub_logger(h: Harness, name: str) -> None:
    write_executable(
        h.stub / name,
        f"""#!/usr/bin/env bash
printf '{name} %s\\n' "$*" >>"$STUB_LOG"
exit 0
""",
    )


def test_enable_user_units_are_linked_and_removed_on_rollback(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("laptop-apps.sysext.raw", label="user units")
    h.write_config(
        [
            {
                "name": "laptop-apps",
                "asset": "laptop-apps.sysext.raw",
                "enable_units": ["multi-user.target:demo.service"],
                "enable_user_units": ["sockets.target:pipewire.socket"],
            }
        ]
    )

    proc = h.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    user_link = h.etc / "systemd/user/sockets.target.wants/pipewire.socket"
    assert user_link.is_symlink()
    assert os.readlink(user_link) == "/usr/lib/systemd/user/pipewire.socket"
    service_link = h.etc / "systemd/system/multi-user.target.wants/demo.service"
    assert service_link.is_symlink()

    failing = Harness(tmp_path / "failing")
    failing.publish("laptop-apps.sysext.raw", label="new")
    failing.write_config(
        [
            {
                "name": "laptop-apps",
                "asset": "laptop-apps.sysext.raw",
                "enable_units": ["multi-user.target:demo.service"],
                "enable_user_units": ["sockets.target:pipewire.socket"],
            }
        ]
    )
    proc = failing.run(STUB_FAIL_LAYER="laptop-apps")
    assert proc.returncode != 0
    assert not (failing.etc / "systemd/user/sockets.target.wants/pipewire.socket").exists()
    assert not (failing.etc / "systemd/user/sockets.target.wants/pipewire.socket").is_symlink()


def test_declared_scriptlet_effects_run_in_order_after_a_changed_merge(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    for name in ("systemd-sysusers", "systemd-tmpfiles", "udevadm"):
        _stub_logger(h, name)
    h.publish("laptop-desktop.sysext.raw", label="desktop")
    h.write_config(
        [
            {
                "name": "laptop-desktop",
                "asset": "laptop-desktop.sysext.raw",
                "sysusers": True,
                "tmpfiles": True,
                "udev_reload": True,
            }
        ]
    )

    proc = h.run()

    assert proc.returncode == 0, proc.stdout + proc.stderr
    log = h.log_lines()
    expected = [
        "systemd-sysusers ",
        "systemd-tmpfiles --create --prefix=/etc --prefix=/run --prefix=/var "
        "--prefix=/tmp --prefix=/opt",
        "udevadm control --reload",
        "udevadm trigger --action=change --subsystem-match=block",
    ]
    positions = [
        next(index for index, line in enumerate(log) if line.startswith(item)) for item in expected
    ]
    assert positions == sorted(positions)


def test_scriptlet_failure_fails_the_update_after_a_merge(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    write_executable(
        h.stub / "systemd-tmpfiles",
        '#!/usr/bin/env bash\nprintf "systemd-tmpfiles %s\\n" "$*" >>"$STUB_LOG"\nexit 1\n',
    )
    h.publish("laptop-network.sysext.raw", label="network")
    h.write_config(
        [
            {
                "name": "laptop-network",
                "asset": "laptop-network.sysext.raw",
                "tmpfiles": True,
            }
        ]
    )

    proc = h.run()

    assert proc.returncode != 0
    assert "systemd-tmpfiles --create failed" in proc.stderr


def test_enabled_units_are_started_when_systemd_is_running(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    _stub_logger(h, "systemctl")
    running = tmp_path / "systemd-run"
    running.mkdir()
    h.publish("laptop-network.sysext.raw", label="network")
    h.write_config(
        [
            {
                "name": "laptop-network",
                "asset": "laptop-network.sysext.raw",
                "enable_units": ["multi-user.target:tailscaled.service"],
            }
        ]
    )

    proc = h.run(SYSEXT_SYSTEMD_RUN=str(running))

    assert proc.returncode == 0, proc.stdout + proc.stderr
    log = h.log_lines()
    assert "systemctl daemon-reload" in log
    assert "systemctl start --no-block tailscaled.service" in log


def test_boot_merge_skips_reload_metadata_and_reloads_host(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    _stub_logger(h, "systemctl")
    running = tmp_path / "systemd-run"
    running.mkdir()
    h.publish("laptop-desktop.sysext.raw", label="desktop")
    h.write_config(
        [
            {
                "name": "laptop-desktop",
                "asset": "laptop-desktop.sysext.raw",
            }
        ]
    )

    proc = h.run("--boot", SYSEXT_SYSTEMD_RUN=str(running))

    assert proc.returncode == 0, proc.stdout + proc.stderr
    log = h.log_lines()
    assert "systemd-sysext --no-reload refresh" in log
    assert "systemd-sysext refresh" not in log
    assert "systemctl daemon-reload" in log
    assert "systemctl reload dbus-broker.service" in log


def test_first_boot_merge_reloads_host_without_synchronous_unit_restarts(
    tmp_path: Path,
) -> None:
    h = Harness(tmp_path)
    _stub_logger(h, "systemctl")
    running = tmp_path / "systemd-run"
    running.mkdir()
    h.publish(
        "laptop-desktop-runtime.sysext.raw",
        capability="/usr/bin/pipewire",
        label="desktop",
    )
    h.write_config(
        [
            {
                "name": "laptop-desktop-runtime",
                "asset": "laptop-desktop-runtime.sysext.raw",
                "required": True,
                "capability": "/usr/bin/pipewire",
                "enable_units": ["multi-user.target:power-profiles-daemon.service"],
            }
        ]
    )

    proc = h.run("--first-boot", SYSEXT_SYSTEMD_RUN=str(running))

    assert proc.returncode == 0, proc.stdout + proc.stderr
    log = h.log_lines()
    assert "systemd-sysext --no-reload refresh" in log
    assert "systemd-sysext refresh" not in log
    assert not any(line.startswith("systemctl restart ") for line in log)
    assert not any(line.startswith("systemctl reload-or-restart ") for line in log)
    merge = log.index("systemd-sysext --no-reload refresh")
    daemon_reload = log.index("systemctl daemon-reload")
    bus_check = log.index("systemctl is-active --quiet dbus-broker.service")
    bus_reload = log.index("systemctl reload dbus-broker.service")
    start = log.index("systemctl start --no-block power-profiles-daemon.service")
    assert merge < daemon_reload < bus_check < bus_reload < start


def test_first_boot_fetches_and_probes_all_four_required_layers(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    layers: list[dict[str, object]] = [
        {
            "name": "laptop-desktop-runtime",
            "asset": "laptop-desktop-runtime.sysext.raw",
            "required": True,
            "capability": "/usr/bin/pipewire",
        },
        {
            "name": "laptop-session-apps",
            "asset": "laptop-session-apps.sysext.raw",
            "required": True,
            "capability": "/usr/bin/start-umbriel",
        },
        {
            "name": "laptop-credential-apps",
            "asset": "laptop-credential-apps.sysext.raw",
            "required": True,
            "capability": "/usr/bin/1password",
        },
        {
            "name": "laptop-network",
            "asset": "laptop-network.sysext.raw",
            "required": True,
            "capability": "/usr/bin/tailscale",
        },
    ]
    for layer in layers:
        h.publish(
            str(layer["asset"]),
            capability=str(layer["capability"]),
            label=str(layer["name"]),
        )
    h.write_config(layers)

    proc = h.run("--first-boot")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    for layer in layers:
        assert (h.ext / str(layer["asset"])).is_file()
        assert (h.plane / str(layer["capability"]).lstrip("/")).is_file()
    curl_lines = [line for line in h.log_lines() if line.startswith("curl ")]
    assert len(curl_lines) == len(layers) * 2
