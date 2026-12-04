"""The ManageSieve client (RFC 5804) over implicit TLS.

The connection is TLS from the first byte: Thundermail's ManageSieve on port 4190
does not offer STARTTLS, and a plaintext greeting is refused rather than upgraded.
One session per tool call, authenticated with the same app password as mail, with
SASL PLAIN over the encrypted channel.

The protocol is line-oriented with size-prefixed literals; every command's answer
ends in ``OK``, ``NO`` or ``BYE``, and a ``NO`` carries the server's reason, which
is what a compile refusal reads like. This module owns that framing.
"""

from __future__ import annotations

import base64
import contextlib
import re
import socket
import ssl

DEFAULT_HOST = "mail.thundermail.com"
DEFAULT_PORT = 4190
DEFAULT_USER = "smores@thundermail.com"
DEFAULT_KEY_FILE = "/run/secrets/agent-thundermail-app-password"

# `main` is the active script and includes the other three. The agent writes
# `main` and `agent-rules`; the human and the operator keep the other two.
WRITABLE_SCRIPTS = ("main", "agent-rules")
READ_ONLY_SCRIPTS = ("human-rules", "managed")

_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')
_READY = re.compile(r"^OK\b.*ready for \d+ bytes", re.IGNORECASE)
_LITERAL = re.compile(r"\{(\d+)\+?\}")
_STATUS = ("OK", "NO", "BYE")


class SieveError(Exception):
    """A provider or transport failure, reported to the client as a tool error."""


def quote(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def strings(line):
    """Every quoted string on a response line, unescaped."""
    return [re.sub(r"\\(.)", r"\1", match) for match in _QUOTED.findall(line)]


def _tls(host, port):
    context = ssl.create_default_context()
    raw = socket.create_connection((host, port), timeout=30)
    return context.wrap_socket(raw, server_hostname=host)


class SieveSession:
    """One authenticated ManageSieve conversation."""

    def __init__(self, connection):
        self._socket = connection
        self._file = connection.makefile("rb")
        self.capabilities = self._greeting()

    def _line(self):
        raw = self._file.readline()
        if not raw:
            raise SieveError("the ManageSieve connection closed")
        return raw.decode("utf-8", "replace").rstrip("\r\n")

    def _greeting(self):
        capabilities = []
        while True:
            line = self._line()
            if line.startswith("OK"):
                return capabilities
            if line.startswith(("NO", "BYE")):
                raise SieveError(f"the server refused the session: {line}")
            capabilities.append(strings(line))

    def _send(self, text):
        self._socket.sendall(text.encode("utf-8") if isinstance(text, str) else text)

    def _literal(self, match):
        size = int(match[1])
        raw = self._file.read(size)
        if len(raw) != size:
            raise SieveError(f"the answer ended inside its {size}-octet literal")
        self._line()
        return raw.decode("utf-8", "replace")

    def _response(self):
        """``(status, response lines, status line)`` after the current command."""
        lines = []
        while True:
            line = self._line()
            literal = _LITERAL.fullmatch(line)
            if literal is not None:
                line = self._literal(literal)
            if line.startswith(_STATUS):
                status, _, rest = line.partition(" ")
                literal = _LITERAL.fullmatch(rest)
                if literal is not None:
                    line = f'{status} "{self._literal(literal)}"'
                return status, lines, line
            lines.append(line)

    def _literal_response(self):
        """The verdict, past a server's interim "ready for N bytes" acknowledgement.

        Stalwart answers a literal command before reading its octets with an
        ``OK Ready for N bytes.``; that is not the command's result. A server
        that reads the literal without acknowledging sends one response and no
        such line, so this loop is a no-op there.
        """
        while True:
            status, lines, line = self._response()
            if status == "OK" and _READY.match(line):
                continue
            return status, lines, line

    def command(self, text, what):
        self._send(text)
        status, lines, line = self._response()
        if status == "BYE":
            raise SieveError(f"{what}: the server ended the session: {line}")
        if status == "NO":
            raise SieveError(f"{what} was refused: {line}")
        return lines

    def login(self, user, password):
        token = base64.b64encode(f"\0{user}\0{password}".encode()).decode("ascii")
        lines = self.command(f'AUTHENTICATE "PLAIN" "{token}"\r\n', "AUTHENTICATE PLAIN")
        if lines:
            # A server whose capabilities changed after login sends them again;
            # the post-login list is the one that counts.
            self.capabilities = [strings(line) for line in lines if strings(line)]

    def listscripts(self):
        scripts = []
        for line in self.command("LISTSCRIPTS\r\n", "LISTSCRIPTS"):
            names = strings(line)
            if not names:
                continue
            trailing = line[line.rindex('"') + 1 :].strip().upper()
            scripts.append({"name": names[0], "active": trailing == "ACTIVE"})
        return scripts

    def getscript(self, name):
        self._send(f"GETSCRIPT {quote(name)}\r\n")
        line = self._line()
        match = _LITERAL.fullmatch(line)
        if match is not None:
            script = self._literal(match)
        elif line.startswith(_STATUS):
            status = line.split(" ", 1)[0]
            if status != "OK":
                raise SieveError(f"GETSCRIPT {name} was refused: {line}")
            return ""
        else:
            body = strings(line)
            if not body:
                raise SieveError(f"GETSCRIPT {name} answered {line!r}")
            script = body[0]
        status, _lines, answer = self._response()
        if status != "OK":
            raise SieveError(f"GETSCRIPT {name} was refused: {answer}")
        return script

    def checkscript(self, script):
        data = script.encode("utf-8")
        self._send(f"CHECKSCRIPT {{{len(data)}}}\r\n".encode() + data + b"\r\n")
        status, _lines, answer = self._literal_response()
        if status != "OK":
            raise SieveError(f"the script does not compile: {answer}")

    def putscript(self, name, script):
        data = script.encode("utf-8")
        self._send(f"PUTSCRIPT {quote(name)} {{{len(data)}}}\r\n".encode() + data + b"\r\n")
        status, _lines, answer = self._literal_response()
        if status != "OK":
            raise SieveError(f"PUTSCRIPT {name} was refused: {answer}")

    def close(self):
        with contextlib.suppress(OSError):
            self._socket.close()


class Sieve:
    def __init__(
        self,
        host=DEFAULT_HOST,
        port=DEFAULT_PORT,
        user=DEFAULT_USER,
        key_file=DEFAULT_KEY_FILE,
        connector=None,
    ):
        self.host = host
        self.port = port
        self.user = user
        self.key_file = key_file
        self._connector = connector or _tls

    def _password(self):
        try:
            with open(self.key_file, encoding="utf-8") as handle:
                password = handle.read().strip()
        except OSError:
            raise SieveError(f"the mail credential is missing at {self.key_file}") from None
        if not password:
            raise SieveError(f"the mail credential at {self.key_file} is empty")
        return password

    @contextlib.contextmanager
    def session(self):
        password = self._password()
        connection = None
        session = None
        try:
            connection = self._connector(self.host, self.port)
            session = SieveSession(connection)
            session.login(self.user, password)
        except (SieveError, OSError, UnicodeError) as exc:
            (session.close if session is not None else connection.close)()
            if isinstance(exc, SieveError):
                raise
            raise SieveError(f"ManageSieve at {self.host}:{self.port} failed: {exc}") from None
        try:
            yield session
        except (OSError, UnicodeError) as exc:
            raise SieveError(f"the ManageSieve session failed: {exc}") from None
        finally:
            session.close()


__all__ = [
    "READ_ONLY_SCRIPTS",
    "WRITABLE_SCRIPTS",
    "Sieve",
    "SieveError",
    "SieveSession",
    "quote",
    "strings",
]
