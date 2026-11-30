"""The loopback HTTP surface: the family page and the byte routes Caddy fronts.

Caddy terminates TLS and serves `/raw/*` itself; this server renders the pages,
answers Caddy's `forward_auth` check (including refusing symlinked and traversing
paths before Caddy opens them), streams archives, and locks the reader. It never
binds anything but loopback.
"""

from __future__ import annotations

import argparse
import html
import os
import stat
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from recovery.core import AuthResult, Config, Reader, ResticError
from recovery.units import UNIT_BY_NAME, UNITS

REALM = "Smores recovery"
ARCHIVES = {"zip": "application/zip", "tar": "application/x-tar"}
SECURITY_HEADERS = (
    ("Cache-Control", "no-store"),
    ("X-Robots-Tag", "noindex"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Frame-Options", "DENY"),
)


@dataclass(frozen=True)
class View:
    base: Path
    logical: tuple[str, ...]
    rest: tuple[str, ...]
    state_root: bool


def _quote(parts: tuple[str, ...] | list[str]) -> str:
    return "/".join(quote(part, safe="") for part in parts)


def _safe_parts(raw: str) -> list[str] | None:
    value = unquote(raw)
    if "\x00" in value:
        return None
    parts = [part for part in value.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        return None
    return parts


def _client_ip(handler: BaseHTTPRequestHandler) -> str:
    forwarded = handler.headers.get("X-Real-IP") or handler.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() or handler.client_address[0]


def _send(
    handler: BaseHTTPRequestHandler,
    status: int,
    body: str,
    *,
    content_type: str = "text/html; charset=utf-8",
    headers: tuple[tuple[str, str], ...] = (),
) -> None:
    data = body.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    for name, value in SECURITY_HEADERS:
        handler.send_header(name, value)
    for name, value in headers:
        handler.send_header(name, value)
    handler.end_headers()
    handler.wfile.write(data)


def _deny(handler: BaseHTTPRequestHandler, result: AuthResult) -> None:
    if result in (AuthResult.MISSING, AuthResult.DENIED):
        _send(
            handler,
            HTTPStatus.UNAUTHORIZED,
            "Authentication required.",
            headers=(("WWW-Authenticate", f'Basic realm="{REALM}", charset="UTF-8"'),),
        )
    elif result is AuthResult.LIMITED:
        _send(
            handler,
            HTTPStatus.TOO_MANY_REQUESTS,
            "Too many attempts; wait a minute.",
            headers=(("Retry-After", "60"),),
        )
    else:
        _send(handler, HTTPStatus.SERVICE_UNAVAILABLE, "The reader is unavailable.")


def _require(handler: BaseHTTPRequestHandler, reader: Reader) -> bool:
    result = reader.authenticate(handler.headers.get("Authorization"), _client_ip(handler))
    if result is not AuthResult.OK:
        _deny(handler, result)
        return False
    return True


def _symlink_in(base: Path, rest: tuple[str, ...]) -> bool:
    current = base
    for part in rest:
        current = current / part
        try:
            info = os.lstat(current)
        except OSError:
            return False
        if stat.S_ISLNK(info.st_mode):
            return True
    return False


def _resolve(reader: Reader, unit_name: str, parts: list[str]) -> View | None:
    unit = UNIT_BY_NAME.get(unit_name)
    if unit is None:
        return None
    if parts and parts[0] == "_state":
        if len(parts) >= 2:
            base = reader.view / unit_name / "_state" / parts[1]
            logical = tuple(parts)
            rest = tuple(parts[2:])
            state_root = False
        else:
            base = reader.view / unit_name / "_state"
            logical = ("_state",)
            rest = ()
            state_root = True
    else:
        base = reader.view / unit_name / "data"
        logical = tuple(parts)
        rest = tuple(parts)
        state_root = False
    if _symlink_in(base, rest):
        return None
    if not state_root:
        try:
            reader.snapshot_path(unit_name, "/".join(logical))
        except ResticError:
            return None
    return View(base, logical, rest, state_root)


def _raw_url(unit_name: str, view: View, name: str) -> str:
    if view.logical and view.logical[0] == "_state":
        parts = ("_state", view.logical[1], *view.rest, name)
    else:
        parts = ("data", *view.rest, name)
    return f"/raw/{quote(unit_name, safe='')}/{_quote(parts)}"


def _human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TiB"


def _mtime(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, UTC).strftime("%Y-%m-%d %H:%M")


def _layout(title: str, body: str) -> str:
    return (
        "<!doctype html><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)}</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;"
        "padding:0 1rem;line-height:1.5}table{border-collapse:collapse;width:100%}"
        "td,th{text-align:left;padding:.3rem .5rem;border-bottom:1px solid #ddd}"
        "a{color:#0645ad}form{display:inline}</style>"
        f"{body}"
    )


def _listing(unit_name: str, view: View) -> str:
    try:
        entries = list(os.scandir(view.base.joinpath(*view.rest)))
    except OSError:
        return ""
    entries.sort(key=lambda entry: (not entry.is_dir(), entry.name.lower()))
    rows: list[str] = []
    for entry in entries:
        name = entry.name
        is_link = entry.is_symlink()
        is_dir = entry.is_dir()
        child_logical = (*view.logical, name)
        page = f"/{quote(unit_name, safe='')}/{_quote(child_logical)}/"
        if is_link and not (view.state_root and is_dir):
            rows.append(
                f"<tr><td>{html.escape(name)} <em>(symlink)</em></td>"
                "<td></td><td></td><td></td></tr>"
            )
            continue
        info = entry.stat(follow_symlinks=False)
        if is_dir:
            tar = f"/tar/{quote(unit_name, safe='')}?path={quote(_quote(child_logical))}&amp;archive=zip"
            rows.append(
                f'<tr><td><a href="{page}">{html.escape(name)}/</a></td>'
                f"<td></td><td>{_mtime(info.st_mtime)}</td>"
                f'<td><a href="{tar}">zip</a></td></tr>'
            )
        else:
            rows.append(
                f'<tr><td><a href="{_raw_url(unit_name, view, name)}">{html.escape(name)}</a></td>'
                f"<td>{_human_size(info.st_size)}</td><td>{_mtime(info.st_mtime)}</td>"
                "<td></td></tr>"
            )
    return (
        "<table><thead><tr><th>Name</th><th>Size</th><th>Modified (UTC)</th>"
        "<th>Folder</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
    )


def _breadcrumb(unit_name: str, unit_label: str, view: View) -> str:
    pieces = ['<a href="/">Home</a>']
    pieces.append(f'<a href="/{quote(unit_name, safe="")}/">{html.escape(unit_label)}</a>')
    for index, part in enumerate(view.logical):
        if index == len(view.logical) - 1:
            pieces.append(html.escape(part))
        else:
            prefix = _quote(view.logical[: index + 1])
            pieces.append(
                f'<a href="/{quote(unit_name, safe="")}/{prefix}/">{html.escape(part)}</a>'
            )
    return " / ".join(pieces)


def _page_html(reader: Reader, unit_name: str, view: View) -> str:
    unit = UNIT_BY_NAME[unit_name]
    target = view.base.joinpath(*view.rest)
    if not target.is_dir():
        return ""
    snapshot = reader.snapshot(unit_name)
    when = html.escape(snapshot.time) if snapshot is not None else ""
    lock = '<form method=post action="/lock"><button type="submit">Lock</button></form>'
    state_link = ""
    if not view.logical and (reader.view / unit_name / "_state").is_dir():
        state_link = (
            f'<p><a href="/{quote(unit_name, safe="")}/_state/">_state/</a>'
            " (the unit's other datasets)</p>"
        )
    archive = ""
    if not view.state_root:
        path = quote(_quote(view.logical))
        archive = (
            f'<p><a href="/tar/{quote(unit_name, safe="")}?path={path}&amp;archive=zip">'
            "Download this folder (zip)</a>"
            f' &middot; <a href="/tar/{quote(unit_name, safe="")}?path={path}&amp;archive=tar">tar</a>'
        )
        if not view.logical:
            archive += (
                f' &middot; <a href="/tar/{quote(unit_name, safe="")}?whole=1&amp;archive=zip">'
                "Download the whole unit, including state (zip)</a>"
            )
        archive += "</p>"
    return _layout(
        f"{unit.label}",
        f"<h1>{_breadcrumb(unit_name, unit.label, view)}</h1>"
        f"<p>Latest verified snapshot: {when}</p>{state_link}{archive}{lock}{_listing(unit_name, view)}",
    )


def _landing(reader: Reader) -> str:
    rows: list[str] = []
    for unit in UNITS:
        snapshot = reader.snapshot(unit.name)
        if snapshot is None:
            rows.append(f"<li>{html.escape(unit.label)} &mdash; no verified snapshot</li>")
            continue
        rows.append(
            f'<li><a href="/{quote(unit.name, safe="")}/">{html.escape(unit.label)}</a>'
            f" &mdash; {html.escape(snapshot.time)} &middot; "
            f'<a href="/tar/{quote(unit.name, safe="")}?whole=1&amp;archive=zip">'
            "download all (zip)</a></li>"
        )
    return _layout(
        "Smores recovery",
        "<h1>Smores recovery</h1>"
        "<p>The latest verified snapshot of each backup unit. The reader unlocks on "
        "the first request and stays unlocked until it restarts or you lock it.</p>"
        "<ul>" + "".join(rows) + "</ul>"
        '<form method=post action="/lock"><button type="submit">Lock now</button></form>',
    )


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "recovery"
    sys_version = ""

    @property
    def reader(self) -> Reader:
        return self.server.reader  # type: ignore[attr-defined]

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        sys.stderr.write(f"recovery {self.command} {code} {size} {_client_ip(self)}\n")

    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        try:
            self._get()
        except Exception as exc:  # noqa: BLE001 - one bad request must not kill the unit
            sys.stderr.write(f"recovery request failed: {type(exc).__name__}\n")
            self.close_connection = True

    def do_POST(self) -> None:
        try:
            self._post()
        except Exception as exc:  # noqa: BLE001
            sys.stderr.write(f"recovery request failed: {type(exc).__name__}\n")
            self.close_connection = True

    def _get(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path == "/health":
            _send(self, HTTPStatus.OK, "ok", content_type="text/plain; charset=utf-8")
            return
        if path == "/auth":
            self._forward_auth()
            return
        if not _require(self, self.reader):
            return
        if path == "/":
            _send(self, HTTPStatus.OK, _landing(self.reader))
            return
        if path.startswith("/tar/"):
            self._tar(path)
            return
        self._page(path)

    def _post(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path != "/lock":
            _send(self, HTTPStatus.NOT_FOUND, "not found")
            return
        if not _require(self, self.reader):
            return
        self.reader.lock()
        _send(
            self,
            HTTPStatus.SEE_OTHER,
            "",
            headers=(("Location", "/"),),
        )

    def _forward_auth(self) -> None:
        if not _require(self, self.reader):
            return
        original = self.headers.get("X-Original-URI")
        if not original:
            _send(self, HTTPStatus.OK, "ok", content_type="text/plain; charset=utf-8")
            return
        path = unquote(urlsplit(original).path)
        if not path.startswith("/raw/"):
            _send(self, HTTPStatus.OK, "ok", content_type="text/plain; charset=utf-8")
            return
        parts = _safe_parts(path)
        if parts is None or len(parts) < 3 or parts[0] != "raw":
            _send(self, HTTPStatus.FORBIDDEN, "forbidden")
            return
        unit_name, rest = parts[1], parts[2:]
        if rest and rest[0] == "data":
            base = self.reader.view / unit_name / "data"
            logical, check = rest[1:], rest[1:]
        elif len(rest) >= 2 and rest[0] == "_state":
            base = self.reader.view / unit_name / "_state" / rest[1]
            logical, check = rest[1:], rest[2:]
        else:
            _send(self, HTTPStatus.FORBIDDEN, "forbidden")
            return
        if _symlink_in(base, tuple(check)):
            _send(self, HTTPStatus.FORBIDDEN, "forbidden")
            return
        try:
            self.reader.snapshot_path(unit_name, "/".join(logical))
        except ResticError:
            _send(self, HTTPStatus.FORBIDDEN, "forbidden")
            return
        if not os.path.lexists(base.joinpath(*check)):
            _send(self, HTTPStatus.NOT_FOUND, "not found")
            return
        _send(self, HTTPStatus.OK, "ok", content_type="text/plain; charset=utf-8")

    def _page(self, path: str) -> None:
        parts = _safe_parts(path)
        if parts is None or not parts:
            _send(self, HTTPStatus.BAD_REQUEST, "bad path")
            return
        unit_name, rest = parts[0], parts[1:]
        unit = UNIT_BY_NAME.get(unit_name)
        if unit is None:
            _send(self, HTTPStatus.NOT_FOUND, "not found")
            return
        view = _resolve(self.reader, unit_name, rest)
        if view is None:
            _send(self, HTTPStatus.FORBIDDEN, "forbidden")
            return
        target = view.base.joinpath(*view.rest)
        if target.is_file():
            raw = _raw_url(unit_name, view, "")
            _send(
                self,
                HTTPStatus.FOUND,
                "",
                headers=(("Location", raw.rstrip("/")),),
            )
            return
        if not target.is_dir():
            _send(self, HTTPStatus.NOT_FOUND, "not found")
            return
        _send(self, HTTPStatus.OK, _page_html(self.reader, unit_name, view))

    def _tar(self, path: str) -> None:
        parts = _safe_parts(path)
        if parts is None or len(parts) != 2 or parts[0] != "tar":
            _send(self, HTTPStatus.NOT_FOUND, "not found")
            return
        unit_name = parts[1]
        if unit_name not in UNIT_BY_NAME:
            _send(self, HTTPStatus.NOT_FOUND, "not found")
            return
        query = parse_qs(urlsplit(self.path).query)
        logical = query.get("path", [""])[0]
        archive = query.get("archive", ["zip"])[0]
        whole = query.get("whole", ["0"])[0].lower() in ("1", "true", "yes")
        logical_parts = _safe_parts(logical) if logical else []
        if logical_parts is None:
            _send(self, HTTPStatus.BAD_REQUEST, "bad path")
            return
        if archive not in ARCHIVES:
            _send(self, HTTPStatus.BAD_REQUEST, "unknown archive")
            return
        try:
            process = self.reader.dump_process(
                unit_name, "/".join(logical_parts), archive, whole=whole
            )
        except ResticError:
            _send(self, HTTPStatus.SERVICE_UNAVAILABLE, "the reader is unavailable")
            return
        name = logical_parts[-1] if logical_parts else "all"
        safe_name = "".join(
            character if character.isalnum() or character in "-_." else "_" for character in name
        )
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ARCHIVES[archive])
        self.send_header(
            "Content-Disposition", f'attachment; filename="{unit_name}-{safe_name}.{archive}"'
        )
        for header, value in SECURITY_HEADERS:
            self.send_header(header, value)
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            assert process.stdout is not None
            while True:
                chunk = process.stdout.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
            process.wait()
        except BrokenPipeError:
            process.terminate()
        finally:
            assert process.stdout is not None
            process.stdout.close()
            if process.stderr is not None:
                process.stderr.close()


class RecoveryServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], reader: Reader) -> None:
        self.reader = reader
        super().__init__(address, Handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve the recovery reader on loopback.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9898)
    args = parser.parse_args(argv)
    server = RecoveryServer((args.host, args.port), Reader(Config()))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
