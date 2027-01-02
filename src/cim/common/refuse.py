"""Refusing a web request so that the client gets the answer.

A server that answers and closes while part of the request is still unread makes the system
cut the connection, and the client can see "connection aborted" instead of the refusal. So what
was sent is read first, and thrown away.
"""

from __future__ import annotations

import time
from http.server import BaseHTTPRequestHandler

MOST_BYTES = 4_000_000
LONGEST_WAIT_S = 2.0


def refuse(handler: BaseHTTPRequestHandler, code: int, reason: str | None = None) -> None:
    """Send an error for a request whose body was not read, and end the connection."""
    _throw_away_body(handler)
    # The line with the reason can hold only Latin letters; anything else would break the answer.
    handler.send_error(code, reason and reason.encode("latin-1", "replace").decode("latin-1"))


def _throw_away_body(handler: BaseHTTPRequestHandler) -> None:
    length = handler.headers.get("Content-Length", "")
    left = min(int(length), MOST_BYTES) if length.isdecimal() else 0
    deadline = time.monotonic() + LONGEST_WAIT_S
    before = handler.connection.gettimeout()
    try:
        while left > 0 and (wait := deadline - time.monotonic()) > 0:
            handler.connection.settimeout(wait)
            piece = handler.rfile.read1(min(left, 65_536))
            if not piece:
                break
            left -= len(piece)
    except OSError:
        pass  # a client that stops sending still gets its answer
    finally:
        handler.connection.settimeout(before)
