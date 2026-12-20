"""The mail stream's TLS: the host's own trust store, the peer's name verified.

The collector used to trust exactly one certificate, by bytes, with hostname
checking off, because the local bridge it dialled named itself ``localhost``.
That pin and its ``--ca-file`` flag are gone: the peer is the provider's mail
host now, so a stream connection is ``ssl.create_default_context()`` -- the
system trust store, ``CERT_REQUIRED``, ``check_hostname`` on -- and a peer whose
certificate does not name the host it was reached at is refused, not accepted.
"""

from __future__ import annotations

import imaplib
import shutil
import socket
import ssl
import subprocess
import threading
from pathlib import Path

import pytest
from homelab.data_plane.collectors.stream import imap

GREETING = "* OK loopback ready\r\n"
TIMEOUT = 10.0


def issue(binary: str, directory: Path, name: str, san: str) -> tuple[Path, Path]:
    """A self-signed certificate for ``san``, with the key beside it."""

    certificate = directory / f"{name}.pem"
    key = directory / f"{name}.key"
    subprocess.run(
        [
            binary,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(key),
            "-out",
            str(certificate),
            "-days",
            "2",
            "-subj",
            f"/CN={san.split(':', 1)[1]}",
            "-addext",
            f"subjectAltName={san}",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
        ],
        check=True,
        capture_output=True,
    )
    return certificate, key


@pytest.fixture(scope="session")
def openssl() -> str:
    binary = shutil.which("openssl")
    if binary is None:
        pytest.skip("openssl is not installed, so no loopback certificate can be issued")
    return binary


@pytest.fixture(scope="session")
def localhost_certificate(
    openssl: str, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, Path]:
    """A certificate that names the host the loopback server is reached at."""

    return issue(openssl, tmp_path_factory.mktemp("tls"), "localhost", "DNS:localhost")


@pytest.fixture(scope="session")
def elsewhere_certificate(
    openssl: str, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, Path]:
    """A certificate the client trusts but that names a host it did not dial."""

    return issue(openssl, tmp_path_factory.mktemp("tls"), "elsewhere", "DNS:elsewhere.example")


class Loopback:
    """A TLS IMAP server that greets one connection, so the handshake is the subject."""

    def __init__(self, certificate: Path, key: Path) -> None:
        self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._context.load_cert_chain(certificate, key)
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        self.errors: list[BaseException] = []
        self.greeted = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def __enter__(self) -> Loopback:
        self._thread.start()
        return self

    def __exit__(self, *_exception: object) -> None:
        self._listener.close()
        self._thread.join(timeout=TIMEOUT)

    def _serve(self) -> None:
        try:
            connection, _ = self._listener.accept()
            with connection, self._context.wrap_socket(connection, server_side=True) as tls:
                tls.sendall(GREETING.encode("ascii"))
                self.greeted.set()
                tls.settimeout(TIMEOUT)
                transcript = tls.makefile("rwb")
                # Enough of the protocol for a client to construct itself: it
                # asks CAPABILITY on connect and nothing else here.
                for line in transcript:
                    tag, _, rest = line.partition(b" ")
                    command = rest.split(b" ")[0].strip().upper()
                    if command == b"CAPABILITY":
                        tls.sendall(b"* CAPABILITY IMAP4rev1\r\n")
                    if command == b"LOGOUT":
                        tls.sendall(b"* BYE loopback closing\r\n")
                        tls.sendall(tag + b" OK LOGOUT done\r\n")
                        return
                    tls.sendall(tag + b" OK " + command + b" done\r\n")
        except (OSError, ValueError) as error:
            self.errors.append(error)


def test_the_stream_context_requires_a_verified_peer_name() -> None:
    context = imap.tls_context()

    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True


def test_a_host_certificate_in_the_trust_store_completes_the_handshake(
    localhost_certificate: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    certificate, key = localhost_certificate
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate))

    with Loopback(certificate, key) as server:
        client = imaplib.IMAP4_SSL(
            "localhost", server.port, ssl_context=imap.tls_context(), timeout=TIMEOUT
        )
        try:
            assert client.welcome == b"* OK loopback ready"
        finally:
            client.shutdown()

    assert server.greeted.is_set()


def test_a_trusted_certificate_for_another_name_is_rejected(
    elsewhere_certificate: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    certificate, key = elsewhere_certificate
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate))

    with Loopback(certificate, key) as server:
        with pytest.raises(ssl.SSLCertVerificationError) as refusal:
            imaplib.IMAP4_SSL(
                "localhost", server.port, ssl_context=imap.tls_context(), timeout=TIMEOUT
            )

    # The certificate verified as trusted and was refused for its name: a client
    # that trusted the name away would have completed this handshake.
    assert "Hostname mismatch" in refusal.value.verify_message
    assert not server.greeted.is_set()
