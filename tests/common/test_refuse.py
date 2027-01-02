"""A refused web request gets its answer, also when its body was not needed (entry 63)."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from cim.common import refuse


@pytest.fixture
def port() -> Iterator[int]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            refuse.refuse(self, 401, "not allowed \u2026")  # not a Latin character

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def _ask(port: int, length: str, *pieces: bytes) -> bytes:
    """The answer, when the body comes a moment after the rest of the request."""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as client:
        client.sendall(f"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: {length}\r\n\r\n".encode())
        for piece in pieces:
            time.sleep(0.2)
            client.sendall(piece)
        time.sleep(0.2)
        answer = b""
        while piece := client.recv(4096):
            answer += piece
        return answer


def test_a_client_that_is_still_sending_gets_the_refusal(port: int) -> None:
    assert _ask(port, "6", b"abc", b"def").startswith(b"HTTP/1.0 401")


@pytest.mark.parametrize("length", ["", "0", "-5", "many"])
def test_a_request_without_a_body_is_refused_at_once(port: int, length: str) -> None:
    started = time.monotonic()
    assert _ask(port, length).startswith(b"HTTP/1.0 401")
    assert time.monotonic() - started < refuse.LONGEST_WAIT_S


def test_a_client_that_never_sends_its_body_cannot_hold_the_server(
    port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(refuse, "LONGEST_WAIT_S", 0.5)
    assert _ask(port, "1000", b"only this").startswith(b"HTTP/1.0 401")
