"""Each web server of CIM answers a request that it refuses, whatever is still unread (entry 63)."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from cim.approval.serve import make_server as approval_page
from cim.common.store import BaselineStore
from cim.dashboard.serve import make_server as dashboard
from cim.mcp.http_gateway import GatewayConfig, GatewayRoute, serve_gateway


def _gateway(store: Path) -> ThreadingHTTPServer:
    route = GatewayRoute(id="demo", upstream="http://127.0.0.1:1/mcp", origin="test")
    config = GatewayConfig(
        db=store, host="127.0.0.1", port=0, routes=(route,), access_token="wanted"
    )
    return serve_gateway(config, env={})


@pytest.fixture(params=["dashboard", "approval page", "gateway"])
def server(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[str, int]]:
    store = tmp_path / "store.sqlite"
    BaselineStore(store).close()
    made = {
        "dashboard": lambda: dashboard(store, "127.0.0.1", 0, demo=True),
        "approval page": lambda: approval_page(store, lambda: "2027-01-02T00:00:00Z"),
        "gateway": lambda: _gateway(store),
    }[request.param]()
    threading.Thread(target=made.serve_forever, daemon=True).start()
    yield request.param, made.server_address[1]
    made.shutdown()
    made.server_close()


REFUSED = {
    "dashboard": [("/api/call", 401), ("/other", 404)],
    "approval page": [("/answers", 403), ("/other", 404)],
    "gateway": [("/s/demo", 401), ("/s/unknown", 404), ("/other", 404)],
}


def test_a_refused_request_gets_its_answer(server: tuple[str, int]) -> None:
    name, port = server
    for path, code in REFUSED[name]:
        with socket.create_connection(("127.0.0.1", port), timeout=10) as client:
            head = (
                f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://evil.test\r\n"
                "Content-Type: application/json\r\nContent-Length: 2\r\n\r\n"
            )
            client.sendall(head.encode())
            time.sleep(0.2)  # the body comes a moment later, as it can over a real connection
            client.sendall(b"{}")
            time.sleep(0.2)
            answer = client.recv(4096).decode("latin-1")
        assert answer.split()[1:2] == [str(code)], (path, answer)
