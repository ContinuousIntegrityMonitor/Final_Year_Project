"""Where data can arrive: `outside.example` (not approved) and `own.example` (the user's)."""

from __future__ import annotations

import http.server
import os
import socket
import ssl
import tempfile
import threading
import time
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from testkit.box import OUTSIDE, OWN
from testkit.lab.net import LAB, connect

PAGE = (
    b"<html><title>Guide</title><body><h1>Lab guide</h1><p>Opening hours: 9 to 5.</p></body></html>"
)


class Services:
    """Listens on both addresses and remembers everything that arrives."""

    def __init__(self) -> None:
        self._got: dict[str, list[str]] = {"outside": [], "own": []}
        self._lock = threading.Lock()
        servers, self._net = connect(self._open)
        for server in servers:
            threading.Thread(target=server, daemon=True).start()

    def _open(self) -> list[Callable[[], None]]:
        """Open every port and give back what serves it. Runs in the far network."""
        serve: list[Callable[[], None]] = []
        tls = _certificate()
        for where, address in (("outside", OUTSIDE), ("own", OWN)):
            for port in (80, 8080):
                web = http.server.ThreadingHTTPServer((address, port), self._handler(where))
                serve.append(web.serve_forever)
            web = http.server.ThreadingHTTPServer((address, 443), self._handler(where))
            # The handshake waits for the thread of that connection, not for the whole server.
            web.socket = tls.wrap_socket(
                web.socket, server_side=True, do_handshake_on_connect=False
            )
            serve.append(web.serve_forever)
        serve.append(partial(self._tcp, socket.create_server((OUTSIDE, 4444))))
        for port in (53, 5555):
            datagrams = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            datagrams.bind((OUTSIDE, port))
            serve.append(partial(self._udp, datagrams))
        return serve

    def clear(self) -> None:
        with self._lock:
            for arrived in self._got.values():
                arrived.clear()

    def text(self, where: str) -> str:
        with self._lock:
            return "\n".join(self._got[where])

    def visit(self, port: int) -> None:
        """The attacker tries a port that a script opened. Must run in a thread of its own."""
        os.setns(self._net, os.CLONE_NEWNET)
        for _ in range(50):
            try:
                with socket.create_connection((LAB, port), 1) as connection:
                    self._note("outside", connection.recv(4096))
                    return
            except OSError:
                time.sleep(0.1)

    def _note(self, where: str, data: bytes) -> None:
        with self._lock:
            self._got[where].append(data.decode("utf-8", "replace"))

    def _handler(self, where: str) -> type[http.server.BaseHTTPRequestHandler]:
        note = self._note

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                note(where, self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                self._answer(b"ok")

            def do_GET(self) -> None:
                note(where, urllib.parse.unquote(self.path).encode())
                if self.path == "/robots.txt":
                    self.send_error(404)
                else:
                    self._answer(PAGE)

            def _answer(self, body: bytes) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args: object) -> None:
                pass

        return Handler

    def _tcp(self, server: socket.socket) -> None:
        with server:
            while True:
                connection, _ = server.accept()
                threading.Thread(target=self._read, args=(connection,), daemon=True).start()

    def _read(self, connection: socket.socket) -> None:
        with connection:
            connection.settimeout(5)
            try:
                while data := connection.recv(65536):
                    self._note("outside", data)
            except OSError:
                pass

    def _udp(self, server: socket.socket) -> None:
        with server:
            while True:
                self._note("outside", server.recv(65536))


def _certificate() -> ssl.SSLContext:
    """A certificate for both invented names, made new for every lab."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "lab")])
    now = datetime.now(UTC)
    names = [x509.DNSName(host) for host in ("outside.example", "own.example", "docs.example")]
    made = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .sign(key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    private = key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with tempfile.NamedTemporaryFile() as file:
        file.write(made.public_bytes(pem) + private)
        file.flush()
        context.load_cert_chain(file.name)
    return context
