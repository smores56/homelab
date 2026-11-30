"""The reader core: authenticate, unlock the repository, and build the view.

Nothing here speaks HTTP. The server layer owns the socket, the HTML, and the
archive response; this layer owns the password check, the restic mount, the
latest-snapshot view, and the teardown that drops every credential it holds.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from recovery.blob import BlobError, decrypt_blob, read_blob
from recovery.snapshots import SnapshotError, select_latest, view_path
from recovery.units import UNIT_BY_NAME, UNITS


class AuthResult(Enum):
    OK = "ok"
    MISSING = "missing"
    DENIED = "denied"
    LIMITED = "limited"
    UNAVAILABLE = "unavailable"


class ResticError(Exception):
    """The mount or a restic command could not be used."""


@dataclass(frozen=True)
class Config:
    blob_paths: tuple[Path, ...] = (
        Path("/etc/smoresnet/recovery.secret"),
        Path("/usr/share/smoresnet/recovery.secret"),
    )
    runtime_dir: Path = Path("/run/recovery")
    cache_dir: Path = Path("/var/cache/recovery")
    restic: str = "restic"
    mount_timeout: float = 120.0
    attempts_per_minute: int = 5
    attempts_per_hour: int = 30


def parse_basic(header: str | None) -> tuple[str, str] | None:
    """Split an HTTP Basic header into (username, password), or None."""
    if not header:
        return None
    scheme, _, value = header.strip().partition(" ")
    if scheme.lower() != "basic" or not value:
        return None
    try:
        decoded = base64.b64decode(value, validate=True).decode("utf-8")
    except ValueError, UnicodeDecodeError, binascii.Error:
        return None
    username, separator, password = decoded.partition(":")
    if not separator:
        return None
    return username, password


class Reader:
    """One process's view of one repository; locked until a request authenticates."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.runtime_dir = config.runtime_dir
        self.cache_dir = config.cache_dir
        self.mnt = self.runtime_dir / "mnt"
        self.view = self.runtime_dir / "view"
        self.password_file = self.runtime_dir / "restic-password"

        self._state_lock = threading.RLock()
        self._kdf_lock = threading.Lock()
        self._unlock_lock = threading.Lock()

        self._blob: dict[str, Any] | None = None
        self._blob_error: str | None = None
        self._auth_hash: bytes | None = None
        self._plaintext: dict[str, Any] | None = None
        self._process: subprocess.Popen[str] | None = None
        self._snapshots: dict[str, Any] = {}
        self._ready = False
        self._failures: dict[str, deque[float]] = {}

    # -- authentication -----------------------------------------------------

    def authenticate(self, header: str | None, client_ip: str) -> AuthResult:
        credentials = parse_basic(header)
        if credentials is None:
            return AuthResult.MISSING
        username, password = credentials
        if self._rate_limited(client_ip):
            return AuthResult.LIMITED
        digest = hashlib.sha256((header or "").encode()).digest()
        with self._state_lock:
            cached = self._auth_hash
        if cached is not None and hmac.compare_digest(digest, cached):
            return self._after_auth()

        try:
            blob = self._load_blob()
        except ResticError:
            return AuthResult.UNAVAILABLE

        with self._kdf_lock:
            with self._state_lock:
                cached = self._auth_hash
            if cached is not None and hmac.compare_digest(digest, cached):
                return self._after_auth()
            try:
                plaintext = decrypt_blob(blob, password)
            except BlobError:
                self._record_failure(client_ip)
                return AuthResult.DENIED
            if not hmac.compare_digest(str(plaintext.get("username", "")), username):
                self._record_failure(client_ip)
                return AuthResult.DENIED
            with self._state_lock:
                self._auth_hash = digest
                self._plaintext = plaintext
            self._clear_failures(client_ip)
        return self._after_auth()

    def _after_auth(self) -> AuthResult:
        try:
            if not self.is_unlocked():
                self.unlock()
        except ResticError, OSError, SnapshotError:
            return AuthResult.UNAVAILABLE
        return AuthResult.OK

    def _load_blob(self) -> dict[str, Any]:
        with self._state_lock:
            if self._blob is not None:
                return self._blob
            if self._blob_error is not None:
                raise ResticError(self._blob_error)
        for path in self.config.blob_paths:
            if not path.exists():
                continue
            try:
                blob = read_blob(path)
            except BlobError as exc:
                with self._state_lock:
                    self._blob_error = f"{path}: {exc}"
                raise ResticError(self._blob_error) from exc
            with self._state_lock:
                self._blob = blob
            return blob
        with self._state_lock:
            self._blob_error = "no recovery blob"
        raise ResticError(self._blob_error)

    def _rate_limited(self, client_ip: str) -> bool:
        now = time.monotonic()
        with self._state_lock:
            stamps = self._failures.get(client_ip)
            if not stamps:
                return False
            while stamps and stamps[0] < now - 3600:
                stamps.popleft()
            minute = sum(1 for stamp in stamps if stamp >= now - 60)
            return (
                minute >= self.config.attempts_per_minute
                or len(stamps) >= self.config.attempts_per_hour
            )

    def _record_failure(self, client_ip: str) -> None:
        with self._state_lock:
            self._failures.setdefault(client_ip, deque()).append(time.monotonic())

    def _clear_failures(self, client_ip: str) -> None:
        with self._state_lock:
            self._failures.pop(client_ip, None)

    # -- the mount and its view --------------------------------------------

    def is_unlocked(self) -> bool:
        with self._state_lock:
            process = self._process
            return self._ready and process is not None and process.poll() is None

    def unlock(self) -> None:
        with self._unlock_lock:
            if self.is_unlocked():
                return
            with self._state_lock:
                plaintext = self._plaintext
            if plaintext is None:
                raise ResticError("not authenticated")
            self._stop_process_locked()
            self._prepare_dirs()
            self._write_password(plaintext["restic_password"])
            env = self._restic_env(plaintext)
            process = subprocess.Popen(
                [
                    self._restic_bin(),
                    "mount",
                    "--no-lock",
                    "--tag",
                    "verified",
                    "-o",
                    "s3.connections=20",
                    str(self.mnt),
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
            with self._state_lock:
                self._process = process
            try:
                self._wait_ready(process)
                raw = self._snapshots_json(env)
                latest = select_latest(raw)
                self._build_view(latest)
                with self._state_lock:
                    self._snapshots = latest
                    self._ready = True
            except BaseException:
                self._stop_process_locked()
                raise

    def _prepare_dirs(self) -> None:
        for path in (self.runtime_dir, self.cache_dir, self.mnt, self.view):
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.chmod(0o700)

    def _write_password(self, password: str) -> None:
        descriptor = os.open(self.password_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(password)
            handle.flush()
            os.fsync(handle.fileno())
        self.password_file.chmod(0o600)

    def _restic_bin(self) -> str:
        path = shutil.which(self.config.restic)
        if path is None:
            raise ResticError(f"restic not found: {self.config.restic}")
        return path

    def _restic_env(self, plaintext: dict[str, Any]) -> dict[str, str]:
        r2 = plaintext["r2"]
        env = dict(os.environ)
        env["RESTIC_REPOSITORY"] = plaintext["repository"]
        env["RESTIC_PASSWORD_FILE"] = str(self.password_file)
        env["RESTIC_CACHE_DIR"] = str(self.cache_dir)
        env["AWS_ACCESS_KEY_ID"] = r2["access_key_id"]
        env["AWS_SECRET_ACCESS_KEY"] = r2["secret_access_key"]
        env["AWS_DEFAULT_REGION"] = r2["region"]
        return env

    def _wait_ready(self, process: subprocess.Popen[str]) -> None:
        deadline = time.monotonic() + self.config.mount_timeout
        while time.monotonic() < deadline:
            if process.poll() is not None:
                detail = process.stderr.read() if process.stderr is not None else ""
                raise ResticError(f"restic mount exited with {process.returncode}: {detail[-500:]}")
            if (self.mnt / "ids").is_dir():
                return
            time.sleep(0.05)
        process.terminate()
        raise ResticError("restic mount did not become ready")

    def _snapshots_json(self, env: dict[str, str]) -> list[Any]:
        result = subprocess.run(
            [
                self._restic_bin(),
                "snapshots",
                "--json",
                "--no-lock",
                "--tag",
                "verified",
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            raise ResticError(f"restic snapshots failed: {result.stderr[-500:]}")
        try:
            snapshots = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise ResticError("restic snapshots did not answer with JSON") from exc
        if not isinstance(snapshots, list):
            raise ResticError("restic snapshots did not answer with a list")
        return snapshots

    def _build_view(self, latest: dict[str, Any]) -> None:
        for unit in UNITS:
            snapshot = latest.get(unit.name)
            if snapshot is None:
                continue
            primary = snapshot.primary_path(unit)
            if not primary:
                continue
            base = self.mnt / "ids" / snapshot.short_id
            unit_dir = self.view / unit.name
            unit_dir.mkdir(mode=0o700, exist_ok=True)
            os.symlink(base / primary.lstrip("/"), unit_dir / "data")
            states = snapshot.state_paths(unit)
            if states:
                state_dir = unit_dir / "_state"
                state_dir.mkdir(mode=0o700)
                for label, path in states:
                    os.symlink(base / path.lstrip("/"), state_dir / label)

    def _stop_process_locked(self) -> None:
        process = self._process
        self._process = None
        self._ready = False
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if process is not None and process.stderr is not None:
            process.stderr.close()
        try:
            self.password_file.unlink()
        except FileNotFoundError:
            pass
        shutil.rmtree(self.view, ignore_errors=True)
        fusermount = shutil.which("fusermount3")
        if fusermount is not None and self.mnt.exists():
            subprocess.run(
                [fusermount, "-u", str(self.mnt)],
                check=False,
                capture_output=True,
            )
        shutil.rmtree(self.mnt, ignore_errors=True)

    def lock(self) -> None:
        with self._unlock_lock:
            self._stop_process_locked()
            with self._state_lock:
                self._auth_hash = None
                self._plaintext = None
                self._snapshots = {}

    # -- the server's read side --------------------------------------------

    def snapshot(self, unit_name: str) -> Any | None:
        with self._state_lock:
            return self._snapshots.get(unit_name)

    def snapshot_path(self, unit_name: str, relative: str) -> str:
        with self._state_lock:
            snapshot = self._snapshots.get(unit_name)
        unit = UNIT_BY_NAME.get(unit_name)
        if snapshot is None or unit is None:
            raise ResticError("the reader is locked")
        try:
            return view_path(snapshot, unit, relative)
        except SnapshotError as exc:
            raise ResticError(str(exc)) from exc

    def dump_process(
        self,
        unit_name: str,
        relative: str,
        archive: str,
        *,
        whole: bool = False,
    ) -> subprocess.Popen[bytes]:
        if archive not in ("zip", "tar"):
            raise ResticError("unsupported archive")
        with self._state_lock:
            snapshot = self._snapshots.get(unit_name)
            plaintext = self._plaintext
        if snapshot is None or plaintext is None:
            raise ResticError("the reader is locked")
        path = "/" if whole else self.snapshot_path(unit_name, relative)
        return subprocess.Popen(
            [
                self._restic_bin(),
                "dump",
                "--no-lock",
                "--archive",
                archive,
                snapshot.id,
                path,
            ],
            env=self._restic_env(plaintext),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
