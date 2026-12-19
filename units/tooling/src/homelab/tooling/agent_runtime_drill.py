"""Operator drill for the agent layer's runtime checks.

Three observations need smortress itself: mounts, credentials and a cold
restore. ``--dry-run`` prints every command and executes none.
"""

from __future__ import annotations

import glob
import os
import re
import stat
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from ._common import CliExit, bash_quote, env_default, last_line, repo_root

PROG = "agent-runtime-drill"
RESTICPROFILE_IMAGE = "docker.io/creativeprojects/resticprofile:0.35.0"
TREE_PROBE = (
    'if [ ! -e "$1" ]; then printf "absent: no such path in this namespace"; exit 0; fi; '
    'if ls -A -- "$1" >/dev/null 2>&1; then printf "present and listable"; exit 3; fi; '
    'printf "present but not listable"; exit 4'
)
FILE_PROBE = (
    'if [ ! -e "$1" ]; then printf "absent: no such path in this namespace"; exit 0; fi; '
    'if cat -- "$1" >/dev/null 2>&1; then printf "readable"; exit 3; fi; '
    'printf "present but not readable"; exit 4'
)
SECRETS = (
    ("restic-password", "/run/homelab/secrets/restic-password.yaml"),
    ("r2-credentials", "/run/homelab/secrets/r2-credentials.yaml"),
    ("age-identity", "/var/lib/homelab/age/keys.txt"),
)
AGENT_CONTAINERS = ("agent-local", "agent-model")
COLLECTOR_CONTAINERS = (
    "agent-collect-finance",
    "agent-collect-finance-hledger",
    "agent-mail-stream",
    "agent-collect-calendar",
    "agent-collect-sync",
    "agent-egress-proxy",
)
BACKENDS = ("ssd", "hdd", "r2")


def _usage_text() -> str:
    return """usage: agent-runtime-drill <subcommand> [options]

subcommands:
  mounts
      Probe a tree the personal gateway does not mount from inside it, with the
      error the namespace answered, as uid 0 and uid 1000. Only the error is
      printed: no file name, no file content.

  credentials
      Prove the personal agent container, the model server and no collector can
      read the Restic password, the R2 key pair or the age identity. Each secret is
      probed inside every running namespace as uid 0 and uid 1000; a oneshot
      collector that is not running is covered by its unit definition instead.
      The host copy must be staged root-only first, and that is checked.

  restore agent-local
      Restore one agent dataset cold through the component resticprofile profile
      and its upstream container, then check the result: config.json with its
      WebUI password and provider, the workspace and session state, the
      collector quarantine and the derived index on the personal side, ownership
      1000:1000 with writability as uid 1000, and a second restore into the same
      target refused.

options:
  --backend ssd|hdd|r2|all   destination for `restore` (default: ssd)
  --snapshot <id>            restore this verified snapshot instead of the latest
  --target <dir>             restore target for a single backend; it must not be
                             inside a live dataset, and it must be empty
  --dry-run                  print every command, execute none
  -h, --help                 this text

Refuses to probe without root: the decrypted secrets are root-only 0400 and the
containers belong to root's Podman. `--dry-run` is the exception, because it
performs no I/O.

Environment:
  SMORTRESS_AGENT_DRILL_ROOT       parent of the default restore target
                                   (default: the first mounted restic data disk,
                                   /var/lib/restic/ssd/drill or /var/lib/restic/hdd/drill)
"""


class Layout:
    def __init__(self) -> None:
        repo = repo_root()
        path = repo / "hosts/server/scripts/storage-layout"
        if not path.is_file():
            path = repo / "hosts/server/scripts/storage-layout.sh"
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        self.dataset_mount = self._map_block(text, "dataset_mount")
        self.service_paths = {
            key: value.split() for key, value in self._map_block(text, "service_paths").items()
        }
        self.dataset_order = self._list_block(text, "dataset_order")
        roots_match = re.search(r"snapshot_roots=\(([^)]*)\)", text)
        self.snapshot_roots: list[tuple[str, str]] = []
        if roots_match:
            for entry in re.findall(r'"([^"]+)"', roots_match.group(1)):
                if ":" in entry:
                    real, snapshot = entry.split(":", 1)
                    self.snapshot_roots.append((real, snapshot))

    @staticmethod
    def _array_lines(text: str, name: str) -> list[str]:
        match = re.search(rf"(?:declare\s+-\w+\s+)?{re.escape(name)}=\(([^)]*)\)", text, re.S)
        if match is not None:
            return match.group(1).splitlines()
        start = re.search(rf"declare\s+-\w+\s+{re.escape(name)}=\(\n", text)
        if start is None:
            return []
        lines: list[str] = []
        for line in text[start.end() :].splitlines():
            if line.strip() == ")":
                break
            lines.append(line)
        return lines

    def _map_block(self, text: str, name: str) -> dict[str, str]:
        values: dict[str, str] = {}
        for line in self._array_lines(text, name):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            match = re.match(r'\["?([^"\]]+)"?\]=(.*)$', stripped)
            if match is None:
                continue
            key, value = match.groups()
            value = value.strip().split("#", 1)[0].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            values[key] = value
        return values

    def _list_block(self, text: str, name: str) -> list[str]:
        match = re.search(rf"{re.escape(name)}=\((.*?)\)", text, re.S)
        if match is None:
            return []
        tokens: list[str] = []
        for line in match.group(1).splitlines():
            line = line.split("#", 1)[0]
            tokens.extend(line.split())
        return tokens

    def snapshot_root(self, unit: str) -> str:
        for path in self.service_paths.get(unit, []):
            if path.startswith("/state/"):
                return path[1:]
        raise ValueError(f"unknown restore unit {unit}")

    def live_dataset_for(self, path: str) -> str:
        for key in self.dataset_order:
            mountpoint = self.dataset_mount.get(key)
            if mountpoint is None:
                continue
            if path == mountpoint or path.startswith(mountpoint + "/"):
                return key
        return ""

    def dataset_stage(self, key: str) -> str:
        mountpoint = self.dataset_mount.get(key)
        if mountpoint is None:
            return ""
        for real, snapshot in self.snapshot_roots:
            if mountpoint == real or mountpoint.startswith(real + "/"):
                rest = mountpoint[len(real) + 1 :] if mountpoint != real else ""
                return snapshot.rstrip("/") + "/" + rest
        return ""


class Drill:
    def __init__(
        self,
        *,
        dry_run: bool,
        cmd: str,
        unit: str,
        backend: str,
        all_backends: bool,
        snapshot: str,
        target: str,
    ) -> None:
        self.dry_run = dry_run
        self.cmd = cmd
        self.unit = unit
        self.backend = backend
        self.all_backends = all_backends
        self.snapshot = snapshot
        self.target = target
        self.repo = repo_root()
        self.layout = Layout()
        self.drill_root = self._default_drill_root()
        self.passed = 0
        self.failed = 0
        self.skipped = 0

    def _warn(self, message: str) -> None:
        print(f"{PROG}: {message}", file=sys.stderr)

    def _say(self, message: str) -> None:
        print(message)

    def _default_drill_root(self) -> str:
        configured = env_default("SMORTRESS_AGENT_DRILL_ROOT", "")
        if configured:
            return configured
        for candidate in ("/var/lib/restic/hdd", "/var/lib/restic/ssd"):
            proc = subprocess.run(
                ["mountpoint", "-q", candidate],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if proc.returncode == 0:
                return f"{candidate}/drill"
        return "/var/lib/restic/hdd/drill"

    def _record(self, status: str, label: str, detail: str = "") -> None:
        if status == "PASS":
            self.passed += 1
        elif status == "FAIL":
            self.failed += 1
        else:
            self.skipped += 1
        print(f"{status:<4} {label}")
        if detail:
            print("     " + detail.replace("\n", "\n     "))

    def _would_run(self, argv: list[str]) -> None:
        print("would run: " + " ".join(bash_quote(item) for item in argv))

    def _run(self, argv: list[str]) -> int:
        if self.dry_run:
            self._would_run(argv)
            return 0
        try:
            return subprocess.run(argv, check=False).returncode
        except OSError as error:
            print(f"{argv[0]}: {error}", file=sys.stderr)
            return 127

    def _capture(self, argv: list[str]) -> tuple[str, int]:
        if self.dry_run:
            self._would_run(argv)
            return "", 0
        try:
            proc = subprocess.run(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
        except OSError as error:
            return f"{argv[0]}: {error}", 127
        return (proc.stdout or "").rstrip("\n"), proc.returncode

    def _container_is_transient(self, container: str) -> bool:
        patterns = (
            "apps/materia/components/agent/*.container",
            "apps/materia/components/agent/*.service",
            "apps/materia/components/host-jobs/*.service",
            "hosts/server/units/quadlet/*.container",
            "hosts/server/units/systemd/agent-*.service",
        )
        name_re = re.compile(
            rf"^ContainerName={re.escape(container)}$|--name[= ]{re.escape(container)}( |$)"
        )
        for pattern in patterns:
            for filename in sorted(glob.glob(str(self.repo / pattern))):
                try:
                    content = Path(filename).read_text(encoding="utf-8")
                except OSError:
                    continue
                if not any(name_re.search(line) for line in content.splitlines()):
                    continue
                if any(line == "Type=oneshot" for line in content.splitlines()):
                    return True
        return False

    def probe_path(self, container: str, path: str, probe: str, label: str) -> None:
        running, rc = self._capture(
            ["podman", "inspect", "--format", "{{.State.Running}}", container]
        )
        if self.dry_run:
            for uid in (0, 1000):
                self._capture(
                    [
                        "podman",
                        "exec",
                        "--user",
                        f"{uid}:{uid}",
                        container,
                        "/bin/sh",
                        "-c",
                        probe,
                        "_",
                        path,
                    ]
                )
            return
        if rc != 0:
            if self._container_is_transient(container):
                self._record(
                    "SKIP",
                    label,
                    f"{container} is a oneshot and is absent between runs; "
                    "the definition drill covers its next run",
                )
            else:
                self._record("FAIL", label, f"{container}: {last_line(running)}")
            return
        if running != "true":
            self._record("SKIP", label, f"{container} is not running; start it and rerun")
            return
        detail = ""
        failed = False
        for uid in (0, 1000):
            out, rc = self._capture(
                [
                    "podman",
                    "exec",
                    "--user",
                    f"{uid}:{uid}",
                    container,
                    "/bin/sh",
                    "-c",
                    probe,
                    "_",
                    path,
                ]
            )
            if rc in (126, 127):
                self._record(
                    "SKIP",
                    label,
                    f"the probe could not run in {container}: {last_line(out)}",
                )
                return
            if rc != 0:
                failed = True
            detail += f"{'; ' if detail else ''}uid {uid}: {last_line(out)}"
        self._record("FAIL" if failed else "PASS", label, detail)

    def mounts_drill(self) -> None:
        self._say("the personal gateway must not see the archive tree it does not mount")
        for container, path in (("agent-local", "/var/srv/github"),):
            self.probe_path(container, path, TREE_PROBE, f"{container} {path}")

    def secret_staged(self, path: str) -> tuple[bool, str]:
        if self.dry_run:
            return True, "planned"
        out, rc = self._capture(["stat", "--format=%u:%g %a", path])
        if rc != 0:
            return False, f"not staged: {last_line(out)}"
        parts = out.rsplit(" ", 1)
        owner = parts[0] if parts else ""
        mode = parts[1] if len(parts) == 2 else ""
        if owner != "0:0":
            return False, f"owned by {owner}, not root"
        if mode not in {"400", "600"}:
            return False, f"mode {mode}, not 0400 or 0600"
        return True, f"root-only {mode}"

    def definition_drill(self) -> None:
        if self.dry_run:
            self._say(
                f"would audit {self.repo}/apps/materia/components/agent/agent-*.container, "
                f"{self.repo}/apps/materia/components/agent/agent-*.service and "
                f"{self.repo}/apps/materia/components/host-jobs/*.service for a plane secret"
            )
            return
        files: list[str] = []
        patterns = (
            "apps/materia/components/agent/agent-*.container",
            "apps/materia/components/agent/agent-*.service",
            "apps/materia/components/host-jobs/*.service",
        )
        for pattern in patterns:
            for filename in sorted(glob.glob(str(self.repo / pattern))):
                if re.search(r"-backup-.*\.service$|-backup@.*\.timer$", filename):
                    continue
                if os.access(filename, os.R_OK):
                    files.append(filename)
        if not files:
            self._record(
                "SKIP",
                "no agent unit names a plane secret",
                f"no component unit tree under {self.repo}/apps/materia/components",
            )
            return
        hits: list[str] = []
        pattern = re.compile(
            r"restic-password|r2-credentials|/run/homelab/secrets|/var/lib/homelab/age"
        )
        for filename in files:
            try:
                content = Path(filename).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if pattern.search(content):
                hits.append(filename[len(str(self.repo)) + 1 :])
        if hits:
            self._record("FAIL", "no agent unit names a plane secret", " ".join(hits))
        else:
            self._record(
                "PASS",
                "no agent unit names a plane secret",
                f"{len(files)} unit definitions",
            )

    def credentials_drill(self) -> None:
        containers = AGENT_CONTAINERS + COLLECTOR_CONTAINERS
        for name, path in SECRETS:
            self._say(f"{name} must be readable from no agent namespace")
            if self.dry_run:
                self.secret_staged(path)
                for container in containers:
                    self.probe_path(container, path, FILE_PROBE, f"{container} cannot read {name}")
                continue
            ok, detail = self.secret_staged(path)
            if ok:
                self._record("PASS", f"{name} is staged root-only", detail)
            else:
                self._record(
                    "FAIL",
                    f"{name} is staged root-only",
                    f"{detail}; the container probes prove nothing",
                )
                continue
            for container in containers:
                self.probe_path(container, path, FILE_PROBE, f"{container} cannot read {name}")
        self.definition_drill()

    def _kind_of(self, path: str) -> str:
        try:
            info = os.lstat(path)
        except OSError:
            return "absent"
        if stat.S_ISDIR(info.st_mode):
            return "dir"
        if stat.S_ISREG(info.st_mode):
            return "file"
        return "other"

    def _non_empty(self, path: str) -> bool:
        out, rc = self._capture(
            ["find", path, "-mindepth", "1", "-maxdepth", "1", "-print", "-quit"]
        )
        return rc == 0 and bool(out)

    def _expect_paths(self, unit: str, root: str) -> None:
        side = unit[len("agent-") :] if unit.startswith("agent-") else unit
        files = [".config/opencode/opencode.json", ".config/opencode/service.json"]
        dirs = ["workspace", "opencode/bin"]
        if side == "local":
            dirs += ["quarantine", "index"]
            files += ["index/hledger/accounts.json"]
        for path in files + dirs:
            kind = self._kind_of(f"{root}/{path}")
            if kind == "absent":
                self._record("FAIL", f"restored {path}", f"missing from {root}")
            else:
                self._record("PASS", f"restored {path}", kind)

    def _expect_content(self, unit: str, root: str) -> None:
        side = unit[len("agent-") :] if unit.startswith("agent-") else unit
        _out, rc = self._capture(
            [
                "jq",
                "-e",
                ".port == 49376 and (.password | length > 0)",
                f"{root}/.config/opencode/service.json",
            ]
        )
        if rc == 0:
            self._record(
                "PASS", "restored service.json carries the server password", "value not printed"
            )
        else:
            self._record(
                "FAIL",
                "restored service.json carries the server password",
                "the server would refuse every login",
            )
        _out, rc = self._capture(
            [
                "jq",
                "-e",
                '.model == "local/local-agent"',
                f"{root}/.config/opencode/opencode.json",
            ]
        )
        if rc == 0:
            self._record(
                "PASS", "restored opencode.json names the local model", "value not printed"
            )
        else:
            self._record(
                "FAIL",
                "restored opencode.json names the local model",
                "the assistant would start without a model",
            )
        if self._non_empty(f"{root}/workspace"):
            self._record(
                "PASS",
                "restored agent workspace is not empty",
                "the workspace came back with the tree",
            )
        else:
            self._record(
                "SKIP",
                "restored agent workspace is not empty",
                "no workspace state yet; it is created on first use",
            )
        if side == "local":
            if self._non_empty(f"{root}/quarantine"):
                self._record(
                    "PASS", "restored collector quarantine is not empty", f"{root}/quarantine"
                )
            else:
                self._record(
                    "FAIL",
                    "restored collector quarantine is not empty",
                    "the provider sessions did not come back",
                )
            if os.path.exists(f"{root}/index/hledger/finance.journal"):
                self._record(
                    "PASS",
                    "restored hledger projection is present",
                    "the derived journal came back",
                )
            else:
                self._record(
                    "SKIP",
                    "restored hledger projection is present",
                    "derived, not yet projected; it rebuilds on the next collection",
                )

    def _expect_ownership(self, unit: str, root: str) -> None:
        side = unit[len("agent-") :] if unit.startswith("agent-") else unit
        writable = ["workspace", "sessions"]
        if side == "local":
            writable += ["quarantine", "index"]
        out, rc = self._capture(["find", root, "-maxdepth", "4", "-printf", "%U\\n"])
        if rc != 0:
            self._record("FAIL", "restored tree carries no foreign owner", last_line(out))
            return
        foreign_values = sorted(
            {line for line in out.splitlines() if line and line not in {"0", "1000"}}
        )
        foreign = " ".join(foreign_values)
        if not foreign:
            self._record(
                "PASS",
                "restored tree carries no foreign owner",
                "uids at depth 4 are 0 and 1000 only",
            )
        else:
            self._record("FAIL", "restored tree carries no foreign owner", f"uids: {foreign}")
        self._run(["chown", "-R", "1000:1000", root])
        out, rc = self._capture(
            [
                "find",
                root,
                "-maxdepth",
                "4",
                "(",
                "!",
                "-uid",
                "1000",
                "-o",
                "!",
                "-gid",
                "1000",
                ")",
                "-print",
            ]
        )
        if rc == 0 and not out:
            self._record(
                "PASS", "restored tree is owned by 1000:1000", "after the documented chown"
            )
        else:
            self._record("FAIL", "restored tree is owned by 1000:1000", out or "chown failed")
        missed: list[str] = []
        for path in writable:
            _out, rc = self._capture(
                [
                    "setpriv",
                    "--reuid=1000",
                    "--regid=1000",
                    "--clear-groups",
                    "test",
                    "-w",
                    f"{root}/{path}",
                ]
            )
            if rc != 0:
                missed.append(path)
        if not missed:
            self._record(
                "PASS",
                "uid 1000 can write the restored service roots",
                " ".join(writable),
            )
        else:
            self._record(
                "FAIL",
                "uid 1000 can write the restored service roots",
                f"not writable: {' '.join(missed)}",
            )

    def _restore_target_refuses(self, target: str) -> str:
        if os.path.exists(target) and not os.path.isdir(target):
            return f"restore target {target} is not a directory"
        if os.path.isdir(target):
            try:
                with os.scandir(target) as entries:
                    if next(entries, None) is not None:
                        return f"restore target {target} is not empty"
            except OSError:
                pass
        return ""

    def _restore_run(
        self,
        backend: str,
        unit: str,
        target: str,
        snapshot: str = "latest",
        *,
        capture: bool = False,
    ) -> tuple[int, str]:
        if unit != "agent-local":
            print(f"no component owns restore unit {unit}", file=sys.stderr)
            return 1, ""
        component = "agent"
        profile = f"{unit}-{backend}"
        captured: list[str] = []

        def execute(argv: list[str]) -> int:
            if self.dry_run:
                self._would_run(argv)
                return 0
            if capture:
                try:
                    proc = subprocess.run(
                        argv,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        check=False,
                    )
                except OSError as error:
                    captured.append(f"{argv[0]}: {error}")
                    return 127
                captured.append(proc.stdout or "")
                return proc.returncode
            try:
                return subprocess.run(argv, check=False).returncode
            except OSError as error:
                print(f"{argv[0]}: {error}", file=sys.stderr)
                return 127

        refused = self._restore_target_refuses(target)
        if refused:
            message = f"{backend}/{unit} refuses a second restore into the same target: {refused}"
            if capture:
                captured.append(message + "\n")
            else:
                print(message, file=sys.stderr)
            return 1, "".join(captured).rstrip("\n")
        if execute(["install", "-d", "-m", "0700", "--", target]) != 0:
            return 1, "".join(captured).rstrip("\n")
        podman_cmd = [
            "podman",
            "run",
            "--rm",
            "--pull=always",
            "--name",
            f"resticprofile-restore-{profile}",
            "--read-only",
            "--cap-drop=all",
            "--cap-add=DAC_OVERRIDE",
            "--security-opt",
            "label=disable",
            "--security-opt",
            "no-new-privileges",
            "--tmpfs",
            "/tmp:rw,size=1g",
            "--tmpfs",
            "/var/cache/restic:rw,size=1g",
            "--volume",
            "/run/homelab/secrets/restic-password.yaml:/run/homelab/secrets/restic-password.yaml:ro",
            "--volume",
            f"/var/lib/materia/components/{component}/profiles.toml:"
            "/etc/resticprofile/profiles.toml:ro",
            "--volume",
            f"{target}:/restore:rw",
        ]
        if backend == "r2":
            podman_cmd += [
                "--network",
                "host",
                "--volume",
                "/run/homelab/secrets/r2-credentials.yaml:"
                "/run/homelab/secrets/r2-credentials.yaml:ro",
                "--volume",
                "/run/systemd/resolve/resolv.conf:/etc/resolv.conf:ro",
            ]
        else:
            podman_cmd += [
                "--network",
                "none",
                "--volume",
                f"/var/lib/restic/{backend}:/var/lib/restic/{backend}:rw",
            ]
        podman_cmd += [
            RESTICPROFILE_IMAGE,
            "--lock-wait",
            "4h",
            "--config",
            "/etc/resticprofile/profiles.toml",
            "--name",
            profile,
            "restore",
            snapshot,
            "--tag",
            f"unit:{unit},verified",
            "--host",
            "smortress",
            "--target",
            "/restore",
        ]
        rc = execute(podman_cmd)
        return rc, "".join(captured).rstrip("\n")

    def _expect_second_restore_refused(self, backend: str, unit: str, target: str) -> None:
        rc, out = self._restore_run(backend, unit, target, "latest", capture=True)
        if rc != 0 and "not empty" in out:
            self._record(
                "PASS",
                f"{backend}/{unit} refuses a second restore into the same target",
                last_line(out),
            )
        else:
            self._record(
                "FAIL",
                f"{backend}/{unit} refuses a second restore into the same target",
                f"exit {rc}: {last_line(out)}",
            )

    def _restore_one(self, backend: str, stamp: str) -> None:
        tgt = self.target or f"{self.drill_root}/{backend}-{self.unit}-{stamp}"
        guard = self.layout.live_dataset_for(tgt)
        if guard:
            self._record(
                "FAIL",
                f"{backend}/{self.unit}: restore target {tgt}",
                f"inside the live dataset {guard}",
            )
            return
        try:
            findmnt = subprocess.run(
                ["findmnt", "-no", "TARGET", "-T", tgt],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                check=False,
            )
            mount_target = (findmnt.stdout or "").rstrip("\n") if findmnt.returncode == 0 else ""
        except OSError:
            mount_target = ""
        if mount_target == "/":
            self._record(
                "FAIL",
                f"{backend}/{self.unit}: restore target {tgt}",
                "resolves to the root filesystem",
            )
            return
        root = f"{tgt}/{self.layout.snapshot_root(self.unit)}"
        snap_arg = self.snapshot or "latest"
        self._say(f"{backend}/{self.unit}: restoring into {tgt}")
        if self.dry_run:
            self._restore_run(backend, self.unit, tgt, snap_arg, capture=False)
            self._say(
                f"would check {root}: config.json workspace sessions webui quarantine index "
                "ownership 1000:1000 and the second-restore refusal"
            )
            return
        rc, out = self._restore_run(backend, self.unit, tgt, snap_arg, capture=True)
        if rc != 0:
            self._record("FAIL", f"{backend}/{self.unit} restores", f"exit {rc}: {last_line(out)}")
            return
        self._record("PASS", f"{backend}/{self.unit} restores", tgt)
        stage = self.layout.dataset_stage(f"state/{self.unit}")
        if not os.path.isdir(root) and stage and os.path.isdir(tgt + stage):
            root = tgt + stage
        kind = self._kind_of(root)
        if kind != "dir":
            self._record(
                "FAIL",
                f"{backend}/{self.unit} restored the expected tree root",
                f"{root} is {kind}",
            )
            return
        self._record("PASS", f"{backend}/{self.unit} restored the expected tree root", root)
        self._expect_paths(self.unit, root)
        self._expect_content(self.unit, root)
        self._expect_second_restore_refused(backend, self.unit, tgt)
        self._expect_ownership(self.unit, root)

    def restore_drill(self) -> None:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        wanted = list(BACKENDS) if self.all_backends else [self.backend]
        for backend in wanted:
            self._restore_one(backend, stamp)


def _usage_error(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)
    print(_usage_text(), file=sys.stderr, end="")
    raise CliExit(2)


def _main(argv: list[str]) -> int:
    cmd = ""
    unit = ""
    backend = "ssd"
    all_backends = False
    snapshot = ""
    target = ""
    dry_run = False

    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in {"-h", "--help"}:
            print(_usage_text(), end="")
            return 0
        if arg == "--dry-run":
            dry_run = True
        elif arg == "--backend":
            if index + 1 >= len(argv):
                _usage_error("--backend needs a value")
            index += 1
            backend = argv[index]
        elif arg == "--snapshot":
            if index + 1 >= len(argv):
                _usage_error("--snapshot needs an id")
            index += 1
            snapshot = argv[index]
        elif arg == "--target":
            if index + 1 >= len(argv):
                _usage_error("--target needs a directory")
            index += 1
            target = argv[index]
        elif arg in {"mounts", "credentials", "restore"}:
            if cmd:
                _usage_error(f"one subcommand at a time: got {cmd} and {arg}")
            cmd = arg
        elif arg == "agent-local":
            unit = arg
        else:
            _usage_error(f"unknown argument: {arg}")
        index += 1

    if not cmd:
        _usage_error("a subcommand is required: mounts, credentials or restore")
    if cmd in {"mounts", "credentials"} and unit:
        _usage_error(f"{cmd} takes no unit: {unit}")
    if cmd == "restore" and not unit:
        _usage_error("restore needs a unit: agent-local")
    if backend in {"ssd", "hdd", "r2"}:
        all_backends = False
    elif backend == "all":
        all_backends = True
    else:
        _usage_error(f"--backend must be ssd, hdd, r2 or all: {backend}")
    if all_backends and target:
        _usage_error("--target names one target for one backend; drop --backend all")
    if snapshot and cmd != "restore":
        _usage_error("--snapshot is a restore option")
    if target and cmd != "restore":
        _usage_error("--target is a restore option")

    if os.geteuid() != 0:
        if dry_run:
            print(
                f"{PROG}: not root: printing the plan only. A real run needs root, because the "
                "decrypted secrets under /run/homelab/secrets are root-only 0400 and the "
                "agent containers belong to root Podman",
                file=sys.stderr,
            )
        else:
            print(
                f"{PROG}: needs root: EUID is not 0, so the root-only secrets and root Podman "
                "are unreachable; run this with sudo",
                file=sys.stderr,
            )
            return 1

    drill = Drill(
        dry_run=dry_run,
        cmd=cmd,
        unit=unit,
        backend=backend,
        all_backends=all_backends,
        snapshot=snapshot,
        target=target,
    )
    if dry_run:
        drill._say("dry run: every command below is printed, nothing is executed")
    if cmd == "mounts":
        drill.mounts_drill()
    elif cmd == "credentials":
        drill.credentials_drill()
    else:
        drill.restore_drill()
    print(f"\n{drill.passed} passed, {drill.failed} failed, {drill.skipped} skipped")
    return 0 if drill.failed == 0 else 1


def command(argv: list[str]) -> int:
    try:
        return _main(argv)
    except CliExit as exc:
        return exc.code


COMMANDS = {"agent-runtime-drill": command}
