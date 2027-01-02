"""HTTP / Streamable-HTTP MCP gateway (T-16b).

Cursor (or any HTTP MCP client) points at ``http://127.0.0.1:<port>/s/<id>/…``.
The gateway forwards the request to the configured upstream URL, returns the
upstream response byte-for-byte (status, headers that matter, body), and records
``tools/list`` / ``tools/call`` into the same baseline store path as the stdio
proxy (inventory, envelope, T-16 scorer).

Authorization and Cookie headers are forwarded and never written into the store.
Capture stores digests only (same as T-09). Optional ``authorization_env`` on a
route injects ``Authorization: Bearer <env>`` when the client did not send one
(for OAuth URL servers that Cursor cannot re-auth against localhost).

H1: if any route sets ``authorization_env``, ``access_token`` /
``CIM_HTTP_GATEWAY_TOKEN`` is required before the gateway starts. The stored
Bearer is never attached without that gateway token.

In blocking mode (T-29, ADR-012) every message is checked by ``cim.mcp.guard`` first. A refused
request never reaches the server, and only what passed is written to the client.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from http.client import HTTPResponse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from cim.common.refuse import refuse
from cim.mcp.guard import Verdict, refusal, write_message
from cim.mcp.proxy import (
    Capture,
    Mode,
    ProxyConfig,
    Recorder,
    check_client,
    check_server,
    make_guard,
    read_mode,
    save_events,
)

HopHeaders = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
        # A compressed reply cannot be read by CIM, so the server is never offered it.
        "accept-encoding",
    }
)

SECRET_REQUEST_HEADERS = frozenset({"authorization", "cookie", "proxy-authorization"})


@dataclass(frozen=True)
class GatewayRoute:
    """One upstream MCP endpoint behind ``/s/<id>/``."""

    id: str
    upstream: str
    origin: str = "cursor"
    root: str = "cursor-http"
    authorization_env: str | None = None

    def proxy_config(self, db: Path, mode: Mode = "watch") -> ProxyConfig:
        return ProxyConfig(
            db=db,
            server_id=self.id,
            origin=self.origin,
            root=self.root,
            mode=mode,
            upstream=self.upstream,
        )


@dataclass(frozen=True)
class GatewayConfig:
    db: Path
    host: str
    port: int
    routes: tuple[GatewayRoute, ...]
    # Per-run shared secret (env CIM_HTTP_GATEWAY_TOKEN). Required before any
    # stored Bearer token is attached (H1). Empty is allowed only when no route
    # uses authorization_env.
    access_token: str = ""
    # T-13 decision 7: touch ``<store>.run/http-gateway.heartbeat`` this often.
    heartbeat_s: int = 10
    mode: Mode = "watch"

    def route(self, server_id: str) -> GatewayRoute | None:
        for route in self.routes:
            if route.id == server_id:
                return route
        return None

    def routes_needing_bearer(self) -> tuple[GatewayRoute, ...]:
        return tuple(r for r in self.routes if r.authorization_env)


def require_gateway_token(config: GatewayConfig) -> None:
    """Refuse to run when a route would lend a stored Bearer without a gateway token."""
    needy = config.routes_needing_bearer()
    if needy and not config.access_token:
        names = ", ".join(r.id for r in needy)
        raise ValueError(
            "CIM_HTTP_GATEWAY_TOKEN (or access_token) is required when any route "
            f"sets authorization_env (routes: {names}). Refusing to start so a "
            "local caller cannot use the stored Bearer without the gateway token."
        )


def looks_like_cim_toml(path: Path) -> bool:
    """True when ``--config`` should be read as ``cim.toml`` (T-13 decision 7).

    Decision: ``.toml`` suffix, or a file whose first non-empty non-comment line
    starts with ``[``, means TOML. Everything else stays the legacy JSON routes file.
    """
    if path.suffix.lower() == ".toml":
        return True
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            return stripped.startswith("[")
    except OSError:
        return False
    return False


def load_gateway_from_cim(
    path: Path,
    *,
    db: Path | None = None,
    host: str | None = None,
    port: int | None = None,
    env: Mapping[str, str] | None = None,
    heartbeat_s: int | None = None,
) -> GatewayConfig:
    """Build a ``GatewayConfig`` from ``[mcp.gateway]`` in a ``cim.toml``."""
    from cim.common.config import ConfigError, load_config

    source = os.environ if env is None else env
    try:
        cim = load_config(path, env=source)
    except ConfigError as exc:
        raise ValueError(str(exc)) from exc
    gateway = cim.mcp.gateway
    if gateway is None:
        raise ValueError(
            f"{path}: no [mcp.gateway] section; add routes there or pass a JSON routes file"
        )
    routes = tuple(
        GatewayRoute(
            id=route.id,
            upstream=route.upstream,
            origin=route.origin,
            root=route.root_name,
            authorization_env=route.authorization_env,
        )
        for route in gateway.routes
    )
    access = str(source.get("CIM_HTTP_GATEWAY_TOKEN") or "").strip()
    config = GatewayConfig(
        db=db or cim.store_path,
        host=host or gateway.host,
        port=port if port is not None else gateway.port,
        routes=routes,
        access_token=access,
        heartbeat_s=heartbeat_s if heartbeat_s is not None else cim.watchdog.heartbeat_s,
        mode=read_mode(source.get("CIM_MCP_MODE") or cim.mcp.mode),
    )
    require_gateway_token(config)
    return config


def load_gateway_config(
    path: Path,
    *,
    db: Path | None = None,
    host: str | None = None,
    port: int | None = None,
    env: Mapping[str, str] | None = None,
    heartbeat_s: int | None = None,
) -> GatewayConfig:
    """Load gateway settings from ``cim.toml`` or the legacy JSON routes file.

    Format is auto-detected (see ``looks_like_cim_toml``). Flags beat file values.
    """
    if looks_like_cim_toml(path):
        return load_gateway_from_cim(
            path, db=db, host=host, port=port, env=env, heartbeat_s=heartbeat_s
        )
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("gateway config must be a JSON object")
    routes_raw = raw.get("routes")
    if not isinstance(routes_raw, list) or not routes_raw:
        raise ValueError("gateway config needs a non-empty routes array")
    routes: list[GatewayRoute] = []
    for item in routes_raw:
        if not isinstance(item, dict):
            raise ValueError("each route must be an object")
        rid = item.get("id")
        upstream = item.get("upstream")
        if not isinstance(rid, str) or not rid or "/" in rid:
            raise ValueError("route.id must be a non-empty string without '/'")
        if not isinstance(upstream, str) or not upstream:
            raise ValueError(f"route {rid!r} needs upstream URL")
        auth_env = item.get("authorization_env")
        if auth_env is not None and not isinstance(auth_env, str):
            raise ValueError(f"route {rid!r} authorization_env must be a string")
        routes.append(
            GatewayRoute(
                id=rid,
                upstream=upstream,
                origin=str(item.get("origin") or "cursor"),
                root=str(item.get("root") or f"cursor-{rid}"),
                authorization_env=(
                    auth_env.strip() if isinstance(auth_env, str) and auth_env.strip() else None
                ),
            )
        )
    source = os.environ if env is None else env
    db_value = db or Path(str(raw.get("db") or "logs/cursor-http.sqlite"))
    host_value = host or str(raw.get("host") or "127.0.0.1")
    port_value = port if port is not None else int(raw.get("port") or 8877)
    access = str(raw.get("access_token") or source.get("CIM_HTTP_GATEWAY_TOKEN") or "")
    config = GatewayConfig(
        db=db_value,
        host=host_value,
        port=port_value,
        routes=tuple(routes),
        access_token=access.strip(),
        heartbeat_s=heartbeat_s if heartbeat_s is not None else 10,
        mode=read_mode(source.get("CIM_MCP_MODE") or str(raw.get("mode") or "watch")),
    )
    require_gateway_token(config)
    return config


def _log(message: str) -> None:
    print(f"cim http-gateway: {message}", file=sys.stderr, flush=True)


def _json_line(body: dict[str, Any]) -> bytes:
    return (json.dumps(body, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


# One line end in an event stream. "\r\n" is one end, never two.
_LINE_END = rb"(?:\r\n|\n|\r(?!\n))"
_EVENT_END = re.compile(_LINE_END + _LINE_END)


class SseEvents:
    """Cuts an event stream into events. All three line ends of the standard are understood."""

    def __init__(self) -> None:
        self._buffer = b""

    def feed(self, chunk: bytes) -> Iterator[bytes]:
        self._buffer += chunk
        while (end := _EVENT_END.search(self._buffer)) is not None:
            if end.end() == len(self._buffer) and self._buffer.endswith(b"\r"):
                return  # the "\n" of this line end may still be on its way
            event, self._buffer = self._buffer[: end.end()], self._buffer[end.end() :]
            yield event

    def rest(self) -> bytes:
        rest, self._buffer = self._buffer, b""
        return rest


def event_fields(event: bytes) -> tuple[bytes | None, dict[bytes, bytes]]:
    """The data of one event (None when it has none) and its other fields."""
    data: list[bytes] = []
    others: dict[bytes, bytes] = {}
    for line in re.split(_LINE_END, event):
        name, _, value = line.partition(b":")
        value = value.removeprefix(b" ")
        if name == b"data":
            data.append(value)
        elif name in (b"event", b"id", b"retry"):
            others[name] = value
    return (b"\n".join(data) if data else None), others


def parse_jsonrpc_bodies(raw: bytes, content_type: str) -> list[dict[str, Any]]:
    """Pull JSON-RPC objects from a JSON body or an SSE stream. Never raises."""
    if not raw:
        return []
    ctype = content_type.split(";", 1)[0].strip().lower()
    text = raw.decode("utf-8", errors="replace")
    out: list[dict[str, Any]] = []
    if "text/event-stream" in ctype:
        stream = SseEvents()
        for block in [*stream.feed(raw), stream.rest()]:
            data, _ = event_fields(block)
            payload = (data or b"").decode("utf-8", errors="replace").strip()
            if not payload or payload == "[DONE]":
                continue
            try:
                value = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                out.append(value)
            elif isinstance(value, list):
                out.extend(v for v in value if isinstance(v, dict))
        return out
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return []
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    return []


def join_upstream(upstream: str, remainder: str) -> str:
    """Map ``/s/<id>/<remainder>`` onto the upstream MCP URL.

    Refuses path escape (``..``), including percent-encoded forms such as
    ``%2e%2e`` (L1 / G2), scheme changes, and hosts other than the configured
    upstream.
    """
    rem = remainder.lstrip("/")
    if not rem:
        return upstream
    if rem.startswith("?"):
        sep = "&" if "?" in upstream else "?"
        return f"{upstream}{sep}{rem[1:]}"
    # Decode before the escape check so %2e%2e cannot bypass ``..`` detection.
    decoded = unquote(rem)
    path_only = decoded.split("?", 1)[0]
    if ".." in path_only.split("/") or path_only.lower().startswith(("file:", "http:", "https:")):
        raise ValueError("refusing path that leaves the configured upstream")
    # Join the decoded path so urljoin never resolves encoded dots as escape.
    base = upstream if upstream.endswith("/") else f"{upstream}/"
    joined = urljoin(base, path_only)
    left = urlsplit(upstream)
    right = urlsplit(joined)
    if right.scheme != left.scheme or right.netloc != left.netloc:
        raise ValueError("refusing upstream URL with a different host or scheme")
    left_path = left.path if left.path.endswith("/") else f"{left.path}/"
    if not (right.path == left.path.rstrip("/") or right.path.startswith(left_path)):
        raise ValueError("refusing upstream URL outside the configured path")
    if "?" in decoded:
        return f"{joined}?{decoded.split('?', 1)[1]}"
    return joined


class _NoRedirect(HTTPRedirectHandler):
    """Do not follow redirects — Authorization must not jump hosts (G3)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def _default_opener() -> Callable[..., Any]:
    return build_opener(_NoRedirect()).open


def _header(headers: Mapping[str, str], name: str) -> str:
    """Case-insensitive header lookup (urllib capitalizes oddly)."""
    want = name.lower()
    for key, value in headers.items():
        if key.lower() == want:
            return value
    return ""


def _client_allowed(
    headers: Mapping[str, str],
    *,
    listen_host: str,
    access_token: str,
    method: str = "GET",
    content_type: str = "",
) -> str | None:
    """Return an error reason if the client must be refused; else None."""
    host = _header(headers, "Host")
    host_only = host.split(":", 1)[0].strip().lower()
    expected = {listen_host.lower(), "127.0.0.1", "localhost", "::1"}
    if host_only and host_only not in expected:
        return "invalid Host"
    origin = _header(headers, "Origin").strip()
    if origin:
        # Origin "null" (sandboxed iframe / file://) must not reach a Bearer route.
        if origin == "null":
            return "invalid Origin"
        origin_host = urlsplit(origin).hostname or ""
        if origin_host.lower() not in {"127.0.0.1", "localhost", "::1"}:
            return "invalid Origin"
    if method.upper() == "POST":
        ctype = content_type.split(";", 1)[0].strip().lower()
        if ctype not in {"application/json", "application/json-rpc"}:
            return "Content-Type must be application/json"
    if access_token:
        provided = _header(headers, "X-CIM-Gateway-Token").strip()
        if provided != access_token:
            return "missing or wrong gateway token"
    return None


def filter_request_headers(
    headers: Mapping[str, str],
    *,
    authorization: str | None = None,
) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in headers.items():
        lower = key.lower()
        if lower in HopHeaders:
            continue
        out[key] = value
    if authorization and not any(k.lower() == "authorization" for k in out):
        out["Authorization"] = authorization
    return out


def filter_response_headers(headers: Mapping[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in headers.items():
        if key.lower() in HopHeaders:
            continue
        out[key] = value
    return out


class _RouteSession:
    def __init__(self, route: GatewayRoute, db: Path, mode: Mode = "watch") -> None:
        self.route = route
        self.config = route.proxy_config(db, mode)
        self.guard = make_guard(self.config)
        self.capture = Capture()
        self.id = uuid.uuid4().hex  # one long-lived session per route


class _StoreWriter:
    """The gateway's recorder and the thread that saves what it records."""

    def __init__(self, db: Path) -> None:
        self.recorder = Recorder(db)
        self._thread = threading.Thread(
            target=save_events, args=(self.recorder,), name="cim-http-gateway-store", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def drain(self, timeout: float = 10.0) -> None:
        """Block until every queued event has been saved (or timeout)."""
        deadline = time.monotonic() + timeout
        while self.recorder.queue.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)

    def stop(self) -> None:
        # What is not saved in time stays in the journal for the next start.
        self.drain()
        self.recorder.queue.put(None)
        self._thread.join(timeout=5)


def _authorization_for(
    route: GatewayRoute,
    env: Mapping[str, str],
    *,
    access_token: str,
) -> str | None:
    """Attach stored Bearer only when the gateway token is configured (H1)."""
    if not access_token or not route.authorization_env:
        return None
    token = env.get(route.authorization_env, "").strip()
    if not token:
        return None
    if token.lower().startswith("bearer "):
        return token
    return f"Bearer {token}"


def _capture_session_key(headers: Mapping[str, str]) -> str:
    """Mcp-Session-Id when set; else a per-request key (M3 concurrent POSTs)."""
    named = _header(headers, "Mcp-Session-Id").strip()
    if named:
        return named
    return f"req-{secrets.token_hex(8)}"


def _capture_client(
    writer: _StoreWriter,
    session: _RouteSession,
    bodies: list[dict[str, Any]],
    *,
    capture_session: str,
) -> None:
    for body in bodies:
        writer.recorder.observe_client(
            session.capture,
            session.config,
            session.id,
            _json_line(body),
            capture_session=capture_session,
        )


def _capture_server(
    writer: _StoreWriter,
    session: _RouteSession,
    bodies: list[dict[str, Any]],
    *,
    capture_session: str,
) -> None:
    for body in bodies:
        writer.recorder.observe_server(
            session.capture,
            session.config,
            session.id,
            _json_line(body),
            capture_session=capture_session,
        )


def _read_some(resp: HTTPResponse | HTTPError) -> bytes:
    """What has arrived. Prefers read1, so bytes move on as soon as the socket has them (M2)."""
    read1 = getattr(resp, "read1", None)
    chunk = read1(4096) if read1 is not None else resp.read(4096)
    return bytes(chunk) if isinstance(chunk, bytes | bytearray) else b""


def _tell_server(opener: Callable[..., Any], request: Request, answer: bytes) -> None:
    """Refuse a server's own request: it is told so in a message of its own."""
    reply = Request(request.full_url, data=answer, method="POST")
    for name, value in request.header_items():
        if name.lower() not in ("content-length", "content-type"):
            reply.add_header(name, value)
    reply.add_header("Content-Type", "application/json")
    try:
        with opener(reply, timeout=30) as resp:
            resp.read()
    except (OSError, ValueError) as exc:
        _log(f"could not answer the server: {type(exc).__name__}")


def make_handler(
    config: GatewayConfig,
    sessions: dict[str, _RouteSession],
    writer: _StoreWriter,
    *,
    env: Mapping[str, str] | None = None,
    opener: Callable[..., Any] = urlopen,
) -> type[BaseHTTPRequestHandler]:
    source = os.environ if env is None else env

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: object) -> None:
            _log(f"{self.address_string()} {fmt % args}")

        def do_GET(self) -> None:  # noqa: N802
            self._proxy("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._proxy("POST")

        def do_DELETE(self) -> None:  # noqa: N802
            self._proxy("DELETE")

        def do_OPTIONS(self) -> None:  # noqa: N802
            self._proxy("OPTIONS")

        def _proxy(self, method: str) -> None:
            parsed = urlsplit(self.path)
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) < 2 or parts[0] != "s":
                refuse(self, 404, "use /s/<server-id>/...")
                return
            server_id = parts[1]
            route = config.route(server_id)
            if route is None:
                refuse(self, 404, f"unknown server-id {server_id}")
                return
            refused = _client_allowed(
                {k: v for k, v in self.headers.items()},
                listen_host=config.host,
                access_token=config.access_token,
                method=method,
                content_type=self.headers.get("Content-Type", ""),
            )
            if refused is not None:
                refuse(self, 401, refused)
                return
            remainder = "/".join(parts[2:])
            if parsed.query:
                remainder = f"{remainder}?{parsed.query}" if remainder else f"?{parsed.query}"
            try:
                upstream_url = join_upstream(route.upstream, remainder)
            except ValueError as exc:
                refuse(self, 400, str(exc))
                return

            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length > 0 else b""
            session = sessions.get(server_id) or sessions.setdefault(
                server_id, _RouteSession(route, config.db, config.mode)
            )
            header_map = {k: v for k, v in self.headers.items()}
            capture_session = _capture_session_key(header_map)
            if session.guard is None:
                req_bodies = parse_jsonrpc_bodies(body, self.headers.get("Content-Type", ""))
                _capture_client(writer, session, req_bodies, capture_session=capture_session)
            elif body:
                verdict = check_client(
                    session.guard,
                    writer.recorder,
                    session.capture,
                    session.config,
                    session.id,
                    body,
                    capture_session=capture_session,
                )
                if verdict.forward is None:
                    self._write_plain(200 if verdict.answer else 202, verdict.answer or b"")
                    return
                body = verdict.forward

            # Attach stored Bearer only after the client passed access checks (G1/H1).
            headers = filter_request_headers(
                header_map,
                authorization=_authorization_for(route, source, access_token=config.access_token),
            )
            request = Request(upstream_url, data=body if method != "GET" else None, method=method)
            for key, value in headers.items():
                request.add_header(key, value)

            try:
                with opener(request, timeout=120) as resp:
                    if session.guard is not None:
                        self._write_checked(resp, session, request, body, capture_session)
                    else:
                        self._write_upstream(
                            resp, session, writer, server_id, capture_session=capture_session
                        )
            except HTTPError as exc:
                # 3xx with no redirect handler lands here — pass status through, no auth hop.
                if session.guard is not None:
                    self._write_checked(exc, session, request, body, capture_session)
                else:
                    self._write_upstream(
                        exc, session, writer, server_id, capture_session=capture_session
                    )
            except (URLError, TimeoutError) as exc:
                _log(f"upstream error {server_id}: {exc}")
                payload = json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "error": {"code": -32000, "message": "upstream unreachable"},
                        "id": None,
                    }
                ).encode()
                self._write_plain(502, payload)
            finally:
                if session.guard is not None and capture_session.startswith("req-"):
                    session.guard.forget(capture_session)  # that key was for this request only

        def _write_plain(
            self, status: int, payload: bytes, headers: Mapping[str, str] | None = None
        ) -> None:
            self.send_response(status)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            if payload:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _check(self, session: _RouteSession, raw: bytes, request: Request, key: str) -> Verdict:
            assert session.guard is not None
            verdict = check_server(
                session.guard,
                writer.recorder,
                session.capture,
                session.config,
                session.id,
                raw,
                capture_session=key,
            )
            if verdict.answer is not None:
                # The server waits for this answer, and may send nothing more until it comes.
                threading.Thread(
                    target=_tell_server, args=(opener, request, verdict.answer), daemon=True
                ).start()
            return verdict

        def _write_checked(
            self,
            resp: HTTPResponse | HTTPError,
            session: _RouteSession,
            request: Request,
            asked: bytes,
            key: str,
        ) -> None:
            """Blocking mode: write only what the guard passed, in a form CIM wrote itself."""
            assert session.guard is not None
            status = getattr(resp, "status", getattr(resp, "code", 502))
            headers = {
                name: value
                for name, value in filter_response_headers(dict(resp.headers.items())).items()
                if name.lower() not in SECRET_REQUEST_HEADERS
                and name.lower() not in ("content-type", "content-encoding")
            }
            if "text/event-stream" in resp.headers.get("Content-Type", "").lower():
                self._write_checked_events(resp, session, request, asked, key, status, headers)
                return
            raw = resp.read()
            verdict = self._check(session, raw, request, key) if raw.strip() else Verdict()
            payload = verdict.forward or b""
            waiting = session.guard.unanswered(asked, key) if asked else []
            if waiting and not payload:
                reason = verdict.blocked[0].reason if verdict.blocked else "unreadable"
                refused = [refusal(message_id, reason) for message_id in waiting]
                payload = write_message(refused if len(refused) > 1 else refused[0])
            self._write_plain(status, payload, headers)

        def _write_checked_events(
            self,
            resp: HTTPResponse | HTTPError,
            session: _RouteSession,
            request: Request,
            asked: bytes,
            key: str,
            status: int,
            headers: Mapping[str, str],
        ) -> None:
            assert session.guard is not None
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            stream = SseEvents()
            reason = ""  # why something was held back, if anything was
            client_gone = False

            def send(event: bytes) -> None:
                nonlocal client_gone
                if client_gone:
                    return  # keep reading: what the server still sends belongs in the record
                try:
                    self._write_chunk(event)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    client_gone = True

            def handle(event: bytes) -> None:
                nonlocal reason
                data, others = event_fields(event)
                lines = [
                    name + b": " + value
                    for name, value in others.items()
                    if value.isascii() and value.decode("ascii").isprintable()
                ]
                if data is not None and data.strip():
                    verdict = self._check(session, data, request, key)
                    if verdict.blocked:
                        reason = verdict.blocked[0].reason
                    if verdict.forward is None:
                        return
                    lines.append(b"data: " + verdict.forward.rstrip(b"\r\n"))
                elif data is not None:
                    lines.append(b"data:")
                if lines:
                    send(b"\n".join(lines) + b"\n\n")

            try:
                while chunk := _read_some(resp):
                    for event in stream.feed(chunk):
                        handle(event)
                if rest := stream.rest():
                    handle(rest)
            except TimeoutError as exc:
                _log(f"upstream SSE timeout {session.config.server_id}: {exc}")
            if reason and asked:
                for message_id in session.guard.unanswered(asked, key):
                    line = write_message(refusal(message_id, reason)).rstrip()
                    send(b"event: message\ndata: " + line + b"\n\n")
            if not client_gone:
                try:
                    self._end_chunks()
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def _write_chunk(self, data: bytes) -> None:
            self.wfile.write(f"{len(data):x}\r\n".encode("ascii") + data + b"\r\n")

        def _end_chunks(self) -> None:
            self.wfile.write(b"0\r\n\r\n")

        def _write_upstream(
            self,
            resp: HTTPResponse | HTTPError,
            session: _RouteSession,
            store: _StoreWriter,
            server_id: str,
            *,
            capture_session: str,
        ) -> None:
            ctype = resp.headers.get("Content-Type", "")
            status = getattr(resp, "status", getattr(resp, "code", 502))
            out_headers = filter_response_headers(dict(resp.headers.items()))
            if "text/event-stream" in ctype.lower():
                # M2: pass SSE through as chunks arrive; capture each event as it completes.
                self.send_response(status)
                for key, value in out_headers.items():
                    if key.lower() in SECRET_REQUEST_HEADERS:
                        continue
                    self.send_header(key, value)
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                stream = SseEvents()

                # Capture completed SSE frames even if the client has gone (BrokenPipe
                # on write). M3 concurrent clients often close after status 200.
                client_gone = False
                try:
                    while chunk := _read_some(resp):
                        for event in stream.feed(chunk):
                            bodies = parse_jsonrpc_bodies(event, ctype)
                            _capture_server(store, session, bodies, capture_session=capture_session)
                        if not client_gone:
                            try:
                                self._write_chunk(chunk)
                                self.wfile.flush()
                            except (BrokenPipeError, ConnectionResetError):
                                client_gone = True
                    if rest := stream.rest().strip():
                        bodies = parse_jsonrpc_bodies(rest, ctype)
                        _capture_server(store, session, bodies, capture_session=capture_session)
                except TimeoutError as exc:
                    _log(f"upstream SSE timeout {server_id}: {exc}")
                if not client_gone:
                    try:
                        self._end_chunks()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                return

            raw = resp.read()
            _capture_server(
                store, session, parse_jsonrpc_bodies(raw, ctype), capture_session=capture_session
            )
            self.send_response(status)
            for key, value in out_headers.items():
                if key.lower() in SECRET_REQUEST_HEADERS:
                    continue
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    return Handler


def serve_gateway(
    config: GatewayConfig,
    *,
    env: Mapping[str, str] | None = None,
    opener: Callable[..., Any] | None = None,
) -> ThreadingHTTPServer:
    require_gateway_token(config)
    sessions: dict[str, _RouteSession] = {}
    writer = _StoreWriter(config.db)
    writer.start()
    open_url = opener if opener is not None else _default_opener()
    handler = make_handler(config, sessions, writer, env=env, opener=open_url)
    server = ThreadingHTTPServer((config.host, config.port), handler)
    server.cim_writer = writer  # type: ignore[attr-defined]
    server.cim_config = config  # type: ignore[attr-defined]
    server.cim_sessions = sessions  # type: ignore[attr-defined]
    return server


def run_gateway(config: GatewayConfig) -> int:
    """Serve until SIGINT/SIGTERM. Both clear the heartbeat (T-13 / cim watch stop)."""
    import signal

    from cim.mcp.runtime import HeartbeatThread

    server = serve_gateway(config)
    bound = server.server_address[1]
    ids = ", ".join(r.id for r in config.routes)
    _log(f"mode: {config.mode}")
    _log(f"listening on http://{config.host}:{bound}/s/<id>/  routes=[{ids}] db={config.db}")
    heartbeat = HeartbeatThread(config.db, "http-gateway", interval_s=config.heartbeat_s)
    heartbeat.start()

    def _stop(_signum: int, _frame: object) -> None:
        # systemd / cim watch send SIGTERM; map it to the same path as Ctrl-C.
        raise KeyboardInterrupt

    previous = None
    try:
        previous = signal.signal(signal.SIGTERM, _stop)
    except (ValueError, OSError):
        previous = None  # not on the main thread, or platform refuses the hook
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _log("shutting down")
    finally:
        if previous is not None:
            try:
                signal.signal(signal.SIGTERM, previous)
            except (ValueError, OSError):
                pass
        heartbeat.stop()
        heartbeat.join(timeout=config.heartbeat_s + 1)
        writer: _StoreWriter | None = getattr(server, "cim_writer", None)
        sessions: dict[str, _RouteSession] = getattr(server, "cim_sessions", {})
        if writer is not None:
            for session in list(sessions.values()):
                writer.recorder.drain(session.capture, session.config, session.id)
            time.sleep(0.05)
            writer.stop()
        for session in list(sessions.values()):
            if session.guard is not None:
                session.guard.close()
        server.server_close()
    return 0
