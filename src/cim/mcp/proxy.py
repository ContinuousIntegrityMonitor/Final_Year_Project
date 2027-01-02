"""Transparent stdio MCP proxy with call capture (T-09).

The MCP client launches this proxy instead of the server. The proxy spawns the
real server as a child, forwards every stdio line byte-for-byte in both
directions, and records what it saw into the baseline store:

- ``tools/list`` responses -> server + tool artefact baselines (digests, T-07)
- ``tools/call`` request/response pairs -> one ``behaviour`` record per call
  (tool, order, request/response digests, duration, outcome)
- unparseable frames -> forwarded unchanged plus an ``alert`` record

Watching mode (the default) never alters forwarding: frames are forwarded byte-for-byte even when
they cannot be parsed, and store writes run on a separate thread (fail-open,
ADR-004). Fail-open is not fail-silent: a frame that capture could not handle,
and an event the store could not take, each leave a ``proxy_capture_failed``
alert, so a gap in the record is itself on the record.

What was seen is written to a small file before the message is forwarded
(``cim.mcp.journal``, ADR-011). A session that is stopped before the store has
caught up therefore loses nothing: the next session saves what is left.

Blocking mode (``mode = "block"``, T-29, ADR-012) asks ``cim.mcp.guard`` before each message is
passed on, and fails closed: what cannot be checked or recorded does not pass.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, Literal, cast

from cim.common.schema.mcp import McpBehaviourPayload, McpSessionPayload, ValueClass
from cim.common.store import BaselineStore, StoredRecord
from cim.mcp.alert import score_latest
from cim.mcp.approvals import StoreApprovals
from cim.mcp.drift import (
    PIN_CODE,
    has_inventory,
    list_anomalies,
    list_digest,
    pinned_tools,
    record_drift,
    record_sweep,
    write_pin,
)
from cim.mcp.envelope import argument_shape, record_features, value_classes
from cim.mcp.events import append_mcp
from cim.mcp.framing import Direction, parse_frame
from cim.mcp.guard import REASONS, Blocked, Guard, Verdict
from cim.mcp.inventory import hashable, sha256_canonical, write_inventory
from cim.mcp.journal import Entry, Journal, leftovers
from cim.mcp.sending import SendRules

Outcome = Literal["ok", "error", "timeout"]
Clock = Callable[[], int]
Mode = Literal["watch", "block", "enforce"]


def read_mode(text: str) -> Mode:
    """A spelling mistake must not quietly switch blocking off."""
    if text not in ("watch", "block", "enforce"):
        raise ValueError(f"mode must be 'watch', 'block' or 'enforce', not {text!r}")
    return cast(Mode, text)


@dataclass(frozen=True)
class ProxyConfig:
    """Proxy settings. Every field can be set through the environment."""

    db: Path
    server_id: str = "hexstrike"
    origin: str = "vm-mon"
    root: str = "unknown"
    mode: Mode = "watch"
    upstream: str | None = None  # the address of a remote server

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> ProxyConfig:
        source = os.environ if env is None else env
        return cls(
            db=Path(source.get("CIM_PROXY_DB", "logs/cim-store.sqlite")),
            server_id=source.get("CIM_PROXY_SERVER_ID", "hexstrike"),
            origin=source.get("CIM_PROXY_ORIGIN", "vm-mon"),
            root=source.get("CIM_PROXY_ROOT", "unknown"),
            mode=read_mode(source.get("CIM_MCP_MODE") or "watch"),
        )


@dataclass(frozen=True)
class ToolsSnapshot:
    tools: list[dict[str, Any]]


@dataclass(frozen=True)
class CallCaptured:
    order: int
    tool: str
    arguments: dict[str, Any]
    message_id: int | str
    request_digest: str
    response_digest: str | None
    response_size: int
    duration_us: int
    outcome: Outcome


@dataclass(frozen=True)
class CallFeatures:
    """A call without its argument values: what the store keeps, and all the journal may hold."""

    order: int
    tool: str
    shape: Any
    classes: list[str]
    request_digest: str
    response_digest: str | None
    response_size: int
    duration_us: int
    outcome: Outcome


@dataclass(frozen=True)
class MalformedFrame:
    direction: Direction
    reason: str
    size: int
    sha256: str


@dataclass(frozen=True)
class CaptureFailure:
    """A frame that was forwarded but that capture itself could not handle."""

    direction: Direction
    reason: str
    size: int
    sha256: str


@dataclass(frozen=True)
class SessionCaptured:
    """Result of one ``initialize`` handshake (contract 1.1 session record)."""

    server_name: str
    server_version: str
    protocol_version: str
    capabilities: dict[str, Any]


CaptureEvent = (
    ToolsSnapshot
    | CallCaptured
    | CallFeatures
    | MalformedFrame
    | CaptureFailure
    | SessionCaptured
    | Blocked
)
_EVENT_NAMES = {
    ToolsSnapshot: "tools_list",
    CallCaptured: "tools_call",
    CallFeatures: "tools_call",
    MalformedFrame: "malformed_frame",
    CaptureFailure: "capture_failure",
    SessionCaptured: "initialize",
    Blocked: "blocked",
}
# How an event is read back from the journal. CallCaptured is not here: it holds the argument
# values, so it is never written.
_EVENT_TYPES: dict[str, Any] = {
    name: kind for kind, name in _EVENT_NAMES.items() if kind is not CallCaptured
}
FAILED_CODE = "proxy_capture_failed"
_MAX_MARKERS = 1000  # page markers remembered, oldest dropped first
BLOCKED_CODE = "mcp_blocked"


@dataclass(frozen=True)
class _Pending:
    method: str
    params: Any
    started_ns: int
    order: int


def digest(value: Any) -> str:
    """SHA-256 over sorted-key compact JSON. Floats allowed: only the digest is stored.

    JSON can carry a lone surrogate (an escape such as "\\ud800") that UTF-8 cannot.
    surrogatepass still gives such a value bytes, so any message can be digested.
    """
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def _safe_text(value: object, limit: int = 300) -> str:
    """Text that can always be stored: unencodable characters replaced, length capped."""
    return str(value).encode("utf-8", "replace").decode("utf-8")[:limit]


class Capture:
    """Turns forwarded stdio lines into capture events. Pure: no I/O, no threads.

    Pending calls are keyed by ``(session, message_id)`` so two HTTP clients that
    reuse JSON-RPC ids do not overwrite each other (test report M3). Stdio keeps
    the default session ``""`` (one process, one Capture).
    """

    _TRACKED = frozenset({"tools/list", "tools/call", "initialize"})

    def __init__(self, clock: Clock = time.monotonic_ns) -> None:
        self._clock = clock
        self._pending: dict[tuple[str, int | str], _Pending] = {}
        self._calls = 0
        self._started: CallFeatures | None = None
        # The list so far, by the page marker the server gave for the rest. Not by session: a
        # server without sessions would otherwise have its last page taken for the whole list.
        self._pages: dict[str, list[dict[str, Any]]] = {}

    def client_line(
        self,
        raw: bytes,
        started_ns: int | None = None,
        *,
        session: str = "",
    ) -> list[CaptureEvent]:
        self._started = None
        started = self._clock() if started_ns is None else started_ns
        body = self._parse("client_to_server", raw)
        if isinstance(body, MalformedFrame):
            return [body]
        method = body.get("method")
        message_id = body.get("id")
        if method not in self._TRACKED or not isinstance(message_id, int | str):
            return []
        order = 0
        if method == "tools/call":
            self._calls += 1
            order = self._calls
        key = (session, message_id)
        pending = _Pending(str(method), body.get("params"), started, order)
        self._pending[key] = pending
        if method == "tools/call":
            self._started = call_features(self._call(pending, message_id, None, 0, started))
        return []

    def take_started(self) -> CallFeatures | None:
        """The call the last client line began, as it stands without a reply (a timeout)."""
        started, self._started = self._started, None
        return started

    def server_line(self, raw: bytes, *, session: str = "") -> list[CaptureEvent]:
        finished = self._clock()
        body = self._parse("server_to_client", raw)
        if isinstance(body, MalformedFrame):
            return [body]
        message_id = body.get("id")
        if not isinstance(message_id, int | str) or "method" in body:
            return []
        pending = self._pending.pop((session, message_id), None)
        if pending is None:
            return []
        if pending.method == "initialize":
            return self._session(body)
        if pending.method == "tools/list":
            result = body.get("result")
            tools = result.get("tools") if isinstance(result, dict) else None
            if not (isinstance(tools, list) and all(isinstance(t, dict) for t in tools)):
                return []
            # A long list arrives in pages. One page is not the list: comparing it with the
            # pin would report every tool on the other pages as removed.
            asked = pending.params if isinstance(pending.params, dict) else {}
            before = self._pages.get(str(asked["cursor"])) if asked.get("cursor") else []
            if before is None:
                return []  # its first pages were never seen
            whole = before + tools
            more = result.get("nextCursor") if isinstance(result, dict) else None
            if isinstance(more, str) and more:
                self._pages.pop(more, None)
                self._pages[more] = whole
                if len(self._pages) > _MAX_MARKERS:
                    del self._pages[next(iter(self._pages))]
                return []
            return [ToolsSnapshot(tools=whole)]
        return [self._call(pending, message_id, body, len(raw), finished)]

    @staticmethod
    def _session(body: dict[str, Any]) -> list[CaptureEvent]:
        result = body.get("result")
        if not isinstance(result, dict):
            return []
        info = result.get("serverInfo")
        if not isinstance(info, dict):
            info = {}
        name = info.get("name")
        version = info.get("version")
        protocol = result.get("protocolVersion")
        caps = result.get("capabilities")
        return [
            SessionCaptured(
                server_name=name if isinstance(name, str) and name else "unknown",
                server_version=version if isinstance(version, str) and version else "unknown",
                protocol_version=(
                    protocol if isinstance(protocol, str) and protocol else "unknown"
                ),
                capabilities=caps if isinstance(caps, dict) else {},
            )
        ]

    def drain(self) -> list[CaptureEvent]:
        """Calls still waiting for a response when the session ends become timeouts."""
        events: list[CaptureEvent] = []
        now = self._clock()
        for (_session, message_id), pending in self._pending.items():
            if pending.method == "tools/call":
                events.append(self._call(pending, message_id, None, 0, now))
        self._pending.clear()
        return events

    def _call(
        self,
        pending: _Pending,
        message_id: int | str,
        response: dict[str, Any] | None,
        size: int,
        finished_ns: int,
    ) -> CallCaptured:
        params = pending.params if isinstance(pending.params, dict) else {}
        arguments = params.get("arguments")
        name = params.get("name")
        outcome: Outcome = "timeout"
        response_digest: str | None = None
        if response is not None:
            error = response.get("error")
            result = response.get("result")
            failed = error is not None or (isinstance(result, dict) and result.get("isError"))
            outcome = "error" if failed else "ok"
            response_digest = digest(error if error is not None else result)
        return CallCaptured(
            order=pending.order,
            tool=name if isinstance(name, str) and name else "unknown",
            arguments=arguments if isinstance(arguments, dict) else {},
            message_id=message_id,
            request_digest=digest(params),
            response_digest=response_digest,
            response_size=size,
            duration_us=max(0, (finished_ns - pending.started_ns) // 1000),
            outcome=outcome,
        )

    @staticmethod
    def _parse(direction: Direction, raw: bytes) -> dict[str, Any] | MalformedFrame:
        try:
            return parse_frame(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError) as exc:
            # RecursionError: JSON nested deeper than the parser will follow.
            return MalformedFrame(
                direction=direction,
                reason=type(exc).__name__,
                size=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(),
            )


def call_features(call: CallCaptured) -> CallFeatures:
    """Drop the argument values, keep their shape and kinds."""
    return CallFeatures(
        order=call.order,
        tool=call.tool,
        shape=argument_shape(call.arguments),
        classes=value_classes(call.arguments),
        request_digest=call.request_digest,
        response_digest=call.response_digest,
        response_size=call.response_size,
        duration_us=call.duration_us,
        outcome=call.outcome,
    )


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# One step saves at most this many events and takes new ones for at most this long: other
# programs that want to save wait until it ends.
TOGETHER = 50
STEP_S = 0.2


class StoreSink:
    """Writes capture events to the baseline store. Owned by one thread (SQLite)."""

    def __init__(
        self,
        store: BaselineStore,
        config: ProxyConfig,
        now: Callable[[], str] = _utc_now,
        *,
        session_id: str | None = None,
    ) -> None:
        self._store = store
        self._config = config
        self._clock = now
        self._event_ts: str | None = None
        self._server_aid: int | None = None
        self._tool_aids: dict[str, int] = {}
        self._known_loaded = False
        # One id per proxy/gateway sink (one stdio session or one long-lived HTTP route).
        self._session_id = session_id if session_id is not None else uuid.uuid4().hex
        self._session_written = False

    def _now(self) -> str:
        """When the event happened, if that is known; else the time of writing."""
        return self._event_ts if self._event_ts is not None else self._clock()

    def _load_known(self) -> None:
        """Find the artefact rows earlier sessions used for this server and its tools.

        Without this every proxy start added a new server row and a new row per tool, and
        one tool's records ended up spread over several artefact ids.
        """
        if self._known_loaded:
            return
        self._known_loaded = True
        for record in self._store.read_records():
            if record.kind not in ("artefact", "behaviour"):
                continue
            payload = json.loads(record.payload)
            if not isinstance(payload, dict) or payload.get("server_id") != self._config.server_id:
                continue
            if payload.get("code") == PIN_CODE:
                continue
            tool = payload.get("tool_id")
            if isinstance(tool, str):
                self._tool_aids.setdefault(tool, record.artefact_id)
            elif record.kind == "artefact" and self._server_aid is None:
                self._server_aid = record.artefact_id

    def record_failure(self, event: CaptureEvent, exc: BaseException) -> None:
        """Leave an alert for an event the store could not take.

        The message of the exception is cleaned before it is stored: it can quote the very
        text that made the write fail.
        """
        append_mcp(
            self._store,
            self._server_artefact(),
            artefact_type="mcp_server",
            server_id=self._config.server_id,
            kind="alert",
            payload={
                "code": FAILED_CODE,
                "stage": "store",
                "event": _EVENT_NAMES.get(type(event), "unknown"),
                "reason": type(exc).__name__,
                "detail": _safe_text(exc),
            },
            ts=self._now(),
        )

    def save(self, event: CaptureEvent, ts: str | None = None) -> bool:
        """Write one event, or else an alert that it could not be written.

        False when the store took neither: the event is then on disk in the journal only.
        """
        try:
            self.apply(event, ts)
            return True
        except Exception as exc:  # noqa: BLE001
            _log(f"capture write failed: {_safe_text(exc)}")
            try:
                self.record_failure(event, exc)
                return True
            except Exception as again:  # noqa: BLE001 — the store itself is failing
                _log(f"could not record the failure either: {_safe_text(again)}")
                return False

    def remembered(self) -> tuple[int | None, dict[str, int], bool, bool]:
        """What this sink knows of the store, to be put back when a transaction is undone."""
        return self._server_aid, dict(self._tool_aids), self._known_loaded, self._session_written

    def put_back(self, state: tuple[int | None, dict[str, int], bool, bool]) -> None:
        self._server_aid, tool_aids, self._known_loaded, self._session_written = state
        self._tool_aids = dict(tool_aids)

    def apply(self, event: CaptureEvent, ts: str | None = None) -> None:
        self._event_ts = ts
        try:
            self._apply(call_features(event) if isinstance(event, CallCaptured) else event)
        finally:
            self._event_ts = None

    def _apply(self, event: CaptureEvent) -> None:
        if isinstance(event, SessionCaptured):
            if self._session_written:
                return
            session = McpSessionPayload(
                record="session",
                server_id=self._config.server_id,
                session_id=self._session_id,
                server_name=event.server_name,
                server_version=event.server_version,
                protocol_version=event.protocol_version,
                capabilities_digest=sha256_canonical(hashable(event.capabilities)),
            )
            append_mcp(
                self._store,
                self._server_artefact(),
                artefact_type="mcp_server",
                server_id=self._config.server_id,
                kind="artefact",
                payload=session,
                ts=self._now(),
            )
            self._session_written = True
        elif isinstance(event, ToolsSnapshot):
            tools = hashable(event.tools)
            pin = pinned_tools(self._store, self._config.server_id)
            if pin is None and self._config.mode != "watch":
                return  # only the guard may trust a list, and it did not trust this one
            if pin is None:
                result = write_inventory(
                    self._store,
                    server_id=self._config.server_id,
                    name=self._config.server_id,
                    description=f"{self._config.server_id} MCP server (seen by proxy)",
                    root=self._config.root,
                    origin=self._config.origin,
                    tools=tools,
                    ts=self._now(),
                    minimum=None,
                )
                self._server_aid = result.server_artefact_id
                self._tool_aids.update(result.tool_artefact_ids)
                write_pin(
                    self._store,
                    server_id=self._config.server_id,
                    origin=self._config.origin,
                    tools=tools,
                    ts=self._now(),
                    server_artefact_id=result.server_artefact_id,
                )
                # Nothing to compare a first list with, but it can be wrong on its own.
                record_drift(
                    self._store,
                    server_id=self._config.server_id,
                    server_artefact_id=result.server_artefact_id,
                    drifts=list_anomalies(tools),
                    ts=self._now(),
                    old_sha256=list_digest(tools),
                    new_sha256=list_digest(tools),
                )
            else:
                if not has_inventory(self._store, self._config.server_id):
                    # Blocking mode pins a first list before it is passed on, without the
                    # inventory, which is slow for a long list.
                    result = write_inventory(
                        self._store,
                        server_id=self._config.server_id,
                        name=self._config.server_id,
                        description=f"{self._config.server_id} MCP server (seen by proxy)",
                        root=self._config.root,
                        origin=self._config.origin,
                        tools=tools,
                        ts=self._now(),
                        minimum=None,
                    )
                    self._server_aid = result.server_artefact_id
                    self._tool_aids.update(result.tool_artefact_ids)
                record_sweep(
                    self._store,
                    server_id=self._config.server_id,
                    server_artefact_id=self._server_artefact(),
                    pinned=pin,
                    current=tools,
                    ts=self._now(),
                )
        elif isinstance(event, CallFeatures):
            seq = event.order
            classes = cast(list[ValueClass], event.classes)
            behaviour = McpBehaviourPayload(
                server_id=self._config.server_id,
                tool_id=event.tool,
                invocation_id=f"{self._session_id}:{seq}",
                request_digest=event.request_digest,
                response_digest=event.response_digest,
                binaries_executed=[],
                file_write_targets=[],
                egress=[],
                process_count=0,
                duration_us=event.duration_us,
                outcome=event.outcome,
                response_bytes=event.response_size,
                session_id=self._session_id,
                seq=seq,
                argument_shape_digest=sha256_canonical(event.shape),
                value_classes=classes,
            )
            behaviour_id = append_mcp(
                self._store,
                self._tool_aid(event.tool),
                artefact_type="mcp_tool",
                server_id=self._config.server_id,
                tool_id=event.tool,
                kind="behaviour",
                payload=behaviour,
                ts=self._now(),
            )
            record_features(
                self._store.path,
                server_id=self._config.server_id,
                tool=event.tool,
                shape=event.shape,
                classes=event.classes,
                result_size=event.response_size,
                outcome=event.outcome,
                store=self._store,
            )
            # T-16: score the row just written (finding 1). Fail-open on scorer faults.
            try:
                score_latest(
                    self._store,
                    artefact_id=self._server_artefact(),
                    server_id=self._config.server_id,
                    tool=event.tool,
                    ts=self._now(),
                    observation_record_id=behaviour_id,
                )
            except Exception as exc:  # noqa: BLE001 — scoring must never stop capture
                try:
                    append_mcp(
                        self._store,
                        self._server_artefact(),
                        artefact_type="mcp_server",
                        server_id=self._config.server_id,
                        kind="alert",
                        payload={
                            "code": FAILED_CODE,
                            "stage": "score",
                            "reason": "behaviour_score_failed",
                            "detail": str(exc)[:200],
                        },
                        ts=self._now(),
                    )
                except Exception:  # noqa: BLE001 — still fail-open
                    pass
        elif isinstance(event, CaptureFailure):
            append_mcp(
                self._store,
                self._server_artefact(),
                artefact_type="mcp_server",
                server_id=self._config.server_id,
                kind="alert",
                payload={
                    "code": FAILED_CODE,
                    "stage": "capture",
                    "direction": event.direction,
                    "reason": event.reason,
                    "sha256": event.sha256,
                    "size": event.size,
                },
                ts=self._now(),
            )
        elif isinstance(event, Blocked):
            append_mcp(
                self._store,
                self._server_artefact(),
                artefact_type="mcp_server",
                server_id=self._config.server_id,
                kind="alert",
                payload={
                    "code": BLOCKED_CODE,
                    "server_id": self._config.server_id,
                    "direction": event.direction,
                    "reason": event.reason,
                    "detail": REASONS[event.reason]
                    + (f" ({event.subject})" if event.subject else ""),
                    "sha256": event.sha256,
                    "size": event.size,
                    **({"step": event.step} if event.step else {}),
                },
                ts=self._now(),
            )
        elif isinstance(event, MalformedFrame):
            append_mcp(
                self._store,
                self._server_artefact(),
                artefact_type="mcp_server",
                server_id=self._config.server_id,
                kind="alert",
                payload={
                    "code": "proxy_malformed_frame",
                    "direction": event.direction,
                    "reason": event.reason,
                    "sha256": event.sha256,
                    "size": event.size,
                },
                ts=self._now(),
            )

    def _server_artefact(self) -> int:
        self._load_known()
        if self._server_aid is None:
            self._server_aid = self._store.get_or_create_artefact(
                "mcp_server", self._config.server_id, self._config.origin
            )
        return self._server_aid

    def _tool_aid(self, tool: str) -> int:
        self._load_known()
        if tool not in self._tool_aids:
            self._tool_aids[tool] = self._store.append_artefact(
                "mcp_tool", tool, self._config.origin
            )
        return self._tool_aids[tool]


def split_batch(raw: bytes) -> list[bytes]:
    """The messages of a batch, or the line itself when it is not one."""
    if not raw.lstrip().startswith(b"["):
        return [raw]
    try:
        items = json.loads(raw)
        if not items or not all(isinstance(item, dict) for item in items):
            return [raw]
        return [json.dumps(item).encode() + b"\n" for item in items]
    except (ValueError, RecursionError):
        return [raw]  # capture says what is wrong with it


def _log(message: str) -> None:
    print(f"cim proxy: {message}", file=sys.stderr, flush=True)


@dataclass(frozen=True)
class QueuedEvent:
    """An event on its way to the store."""

    number: int | None  # its place in the journal; None when it could not be written there
    ts: str
    source: ProxyConfig
    session: str
    event: CaptureEvent


class Recorder:
    """Turns traffic into events, puts each on disk, then hands it to the store thread.

    The caller forwards a message only after ``observe_*`` has returned. Whatever goes wrong
    in here, it returns, and forwarding carries on (ADR-004).
    """

    def __init__(self, db: Path) -> None:
        self.db = db
        self.queue: queue.Queue[QueuedEvent | None] = queue.Queue()
        self._lock = threading.Lock()  # one order for capture, journal and queue
        self._journal: Journal | None = None
        self._trouble: str | None = None  # why the journal cannot be used
        self._trouble_said = False
        self._intact = True  # False: the store missed an event, so the journal must stay
        try:
            self._journal = Journal(db)
        except OSError as exc:
            self._trouble = _safe_text(exc)

    def observe_client(
        self,
        capture: Capture,
        source: ProxyConfig,
        session: str,
        raw: bytes,
        started_ns: int | None = None,
        *,
        capture_session: str = "",
    ) -> None:
        with self._lock:
            for line in split_batch(raw):
                events: list[CaptureEvent]
                started: CallFeatures | None = None
                try:
                    if capture_session:
                        events = capture.client_line(line, started_ns, session=capture_session)
                    else:
                        events = capture.client_line(line, started_ns)
                    started = capture.take_started()
                except Exception as exc:  # noqa: BLE001
                    events = [_capture_failure("client_to_server", line, exc)]
                if started is not None:
                    self._write(_utc_now(), source, session, started, sent_only=True)
                self._put(source, session, events)

    def observe_server(
        self,
        capture: Capture,
        source: ProxyConfig,
        session: str,
        raw: bytes,
        *,
        capture_session: str = "",
    ) -> None:
        with self._lock:
            for line in split_batch(raw):
                events: list[CaptureEvent]
                try:
                    if capture_session:
                        events = capture.server_line(line, session=capture_session)
                    else:
                        events = capture.server_line(line)
                except Exception as exc:  # noqa: BLE001
                    events = [_capture_failure("server_to_client", line, exc)]
                self._put(source, session, events)

    def observe_blocked(self, source: ProxyConfig, session: str, blocked: list[Blocked]) -> None:
        with self._lock:
            self._put(source, session, list(blocked))

    @property
    def recording(self) -> bool:
        """False once an event could not be written to disk before its message went on."""
        return self._journal is not None and self._trouble is None

    def drain(self, capture: Capture, source: ProxyConfig, session: str) -> None:
        """At the end of a session: calls that never got a reply become timeouts."""
        with self._lock:
            try:
                self._put(source, session, capture.drain())
            except Exception as exc:  # noqa: BLE001
                _log(f"could not close open calls: {_safe_text(exc)}")

    def saved(self, item: QueuedEvent, ok: bool) -> None:
        """The store thread is done with one event."""
        self._intact = self._intact and ok
        if self._journal is None or item.number is None or not self._intact:
            return  # after a miss the mark stays put, so nothing behind it is forgotten
        try:
            self._journal.mark_saved(item.number)
        except OSError as exc:
            _log(f"journal: {_safe_text(exc)}")

    def store_unavailable(self) -> None:
        self._intact = False

    def close(self) -> None:
        """Every event has been through the store thread. Keep the journal if one was missed."""
        with self._lock:
            journal, self._journal = self._journal, None
            if journal is None:
                return
            try:
                journal.close(keep=not self._intact)
            except OSError as exc:
                _log(f"journal: {_safe_text(exc)}")

    def abandon(self) -> None:
        """Leave everything as a killed process would. For tests."""
        self._intact = False
        self.close()

    def _put(self, source: ProxyConfig, session: str, events: list[CaptureEvent]) -> None:
        for event in events:
            plain = call_features(event) if isinstance(event, CallCaptured) else event
            ts = _utc_now()
            number = self._write(ts, source, session, plain)
            self.queue.put(QueuedEvent(number, ts, source, session, plain))

    def _write(
        self,
        ts: str,
        source: ProxyConfig,
        session: str,
        event: CaptureEvent,
        *,
        sent_only: bool = False,
    ) -> int | None:
        if self._journal is not None:
            try:
                return self._journal.append(
                    ts=ts,
                    source={
                        "server_id": source.server_id,
                        "origin": source.origin,
                        "root": source.root,
                        "mode": source.mode,
                    },
                    session=session,
                    kind=_EVENT_NAMES[type(event)],
                    event={f.name: getattr(event, f.name) for f in fields(event)},
                    call=event.order if isinstance(event, CallFeatures) else None,
                    open=sent_only,
                )
            except (OSError, ValueError, TypeError, RecursionError) as exc:
                self._trouble = _safe_text(exc)
        if self._trouble is not None and not self._trouble_said:
            self._trouble_said = True
            _log(f"journal unavailable, a sudden stop can lose records: {self._trouble}")
            self.queue.put(
                QueuedEvent(
                    None,
                    ts,
                    source,
                    session,
                    CaptureFailure("client_to_server", "journal_unavailable", 0, digest(None)),
                )
            )
        return None


def _capture_failure(direction: Direction, raw: bytes, exc: Exception) -> CaptureFailure:
    return CaptureFailure(
        direction=direction,
        reason=type(exc).__name__,
        size=len(raw),
        sha256=hashlib.sha256(raw).hexdigest(),
    )


def save_events(recorder: Recorder) -> None:
    """The store thread: save what earlier sessions left behind, then what arrives."""
    try:
        recorder.db.parent.mkdir(parents=True, exist_ok=True)
        store = BaselineStore(recorder.db)
    except Exception as exc:  # noqa: BLE001 — capture is best-effort; forwarding continues
        _log(f"store unavailable, records are kept in the journal: {exc}")
        recorder.store_unavailable()
        while recorder.queue.get() is not None:
            recorder.queue.task_done()
        recorder.queue.task_done()
        recorder.close()
        return
    sinks: dict[tuple[str, str], StoreSink] = {}
    with store:
        try:
            save_leftovers(store)
        except Exception as exc:  # noqa: BLE001 — old records must not stop new ones
            _log(f"could not save an earlier session's records: {_safe_text(exc)}")
        while items := _waiting_events(recorder.queue):
            for item in items:
                key = (item.source.server_id, item.session)
                if key not in sinks:
                    sinks[key] = StoreSink(store, item.source, session_id=item.session)
            try:
                rest = items
                while count := _save_together(store, sinks, rest):
                    for item in rest[:count]:
                        recorder.saved(item, True)
                    rest = rest[count:]
                for item in rest:
                    sink = sinks[item.source.server_id, item.session]
                    recorder.saved(item, sink.save(item.event, item.ts))
            finally:
                for _ in items:
                    recorder.queue.task_done()
        recorder.queue.task_done()
    recorder.close()


def _waiting_events(events: queue.Queue[QueuedEvent | None]) -> list[QueuedEvent]:
    """Wait for an event, and take the ones behind it along. Empty when the session is over."""
    found: list[QueuedEvent] = []
    item = events.get()
    while item is not None:
        found.append(item)
        if len(found) == TOGETHER:
            return found
        try:
            item = events.get_nowait()
        except queue.Empty:
            return found
    if found:
        events.put(None)  # the end comes back once these are saved; nothing follows it
        events.task_done()
    return found


def _save_together(
    store: BaselineStore, sinks: dict[tuple[str, str], StoreSink], items: list[QueuedEvent]
) -> int:
    """Save events in one step: on a slow disk each step takes long, and a client that closes
    gives CIM about two seconds. Returns how many were saved, from the front.

    0 when one of them failed, or when there is only one. Then nothing is saved, and the caller
    saves them one by one, so that only the bad one is replaced by an alert.
    """
    if len(items) < 2:
        return 0
    count = 0
    before = {key: sink.remembered() for key, sink in sinks.items()}
    try:
        with store.transaction():
            started = time.monotonic()
            for item in items:
                sinks[item.source.server_id, item.session].apply(item.event, item.ts)
                if not store.in_transaction:
                    raise RuntimeError("the store undid the step")
                count += 1
                if time.monotonic() - started >= STEP_S:
                    break
    except Exception as exc:  # noqa: BLE001
        _log(f"saving {len(items)} events one by one: {_safe_text(exc)}")
        for key, state in before.items():
            sinks[key].put_back(state)
        return 0
    return count


def save_leftovers(store: BaselineStore) -> int:
    """Save the records of sessions that were stopped too early. Returns how many."""
    count = 0
    for leftover in leftovers(store.path):
        with leftover:
            entries = leftover.unsaved()
            have = _already_saved(store.read_records()) if entries else frozenset()
            sinks: dict[tuple[str, str], StoreSink] = {}
            complete = True
            for entry in entries:
                if entry.call is not None and f"{entry.session}:{entry.call}" in have:
                    continue  # saved just before CIM was stopped, but not noted as saved
                source = _source(store.path, entry.source)
                key = (source.server_id, entry.session)
                if key not in sinks:
                    sinks[key] = StoreSink(store, source, session_id=entry.session)
                if not sinks[key].save(_from_journal(entry), entry.ts):
                    complete = False
                    break
                count += 1
            if complete and leftover.unreadable:
                source = _source(
                    store.path, entries[-1].source if entries else {"server_id": "unknown"}
                )
                event = CaptureFailure(
                    "client_to_server", "journal_line_unreadable", leftover.unreadable, digest(None)
                )
                complete = StoreSink(store, source).save(event)
            if complete:
                leftover.remove()
    if count:
        _log(f"saved {count} records an earlier session had left behind")
    return count


def _source(db: Path, kept: Mapping[str, str]) -> ProxyConfig:
    """Which server a journal line belongs to."""
    return ProxyConfig(
        db=db,
        server_id=kept["server_id"],
        origin=kept.get("origin", ProxyConfig.origin),
        root=kept.get("root", ProxyConfig.root),
        mode=read_mode(kept.get("mode", ProxyConfig.mode)),
    )


def _already_saved(records: list[StoredRecord]) -> frozenset[str]:
    """The invocation ids in the store."""
    found: set[str] = set()
    for record in records:
        if record.kind == "behaviour":
            payload = json.loads(record.payload)
            if isinstance(payload, dict) and isinstance(payload.get("invocation_id"), str):
                found.add(payload["invocation_id"])
    return frozenset(found)


def _from_journal(entry: Entry) -> CaptureEvent:
    try:
        event: CaptureEvent = _EVENT_TYPES[entry.kind](**entry.event)
        return event
    except (KeyError, TypeError):
        return CaptureFailure("client_to_server", "journal_line_unreadable", 1, digest(entry.event))


def allow_call(body: dict[str, Any]) -> bool:
    """Watching mode allows every call. Blocking mode does not use this: see ``make_guard``."""
    return True


def make_guard(config: ProxyConfig) -> Guard | None:
    """The checks for one server, or None in watching mode."""
    if config.mode == "watch":
        return None
    rules = None
    if config.mode == "enforce":
        rules = SendRules(config.db, config.server_id, upstream=config.upstream)
    return Guard(StoreApprovals(config.db, config.server_id, config.origin, _utc_now), rules)


def check_client(
    guard: Guard,
    recorder: Recorder,
    capture: Capture,
    source: ProxyConfig,
    session: str,
    raw: bytes,
    started_ns: int | None = None,
    *,
    capture_session: str = "",
) -> Verdict:
    """Check a client message and record it. What the verdict forwards is safe to pass on."""
    verdict = guard.client(raw, capture_session)
    if verdict.forward is not None:
        recorder.observe_client(
            capture, source, session, verdict.forward, started_ns, capture_session=capture_session
        )
        if not recorder.recording:
            verdict = guard.withdraw(raw, capture_session, "not_recorded")
    recorder.observe_blocked(source, session, verdict.blocked)
    return verdict


def check_server(
    guard: Guard,
    recorder: Recorder,
    capture: Capture,
    source: ProxyConfig,
    session: str,
    raw: bytes,
    *,
    capture_session: str = "",
) -> Verdict:
    """Check a server message and record it as it was sent, both before it is passed on.

    The check comes first, so the approved list is stored before the record is compared with it.
    """
    verdict = guard.server(raw, capture_session)
    recorder.observe_server(capture, source, session, raw, capture_session=capture_session)
    recorder.observe_blocked(source, session, verdict.blocked)
    return verdict


class _Pipe:
    """One end that two threads write to: whole lines only, and a closed end is not an error."""

    def __init__(self, stream: IO[bytes]) -> None:
        self._stream = stream
        self._lock = threading.Lock()

    def write(self, line: bytes) -> None:
        with self._lock:
            self._stream.write(line)
            self._stream.flush()

    def close(self) -> None:
        with self._lock:
            try:
                self._stream.close()
            except OSError:
                pass


def run_proxy(
    command: list[str],
    config: ProxyConfig,
    client_in: Iterable[bytes],
    client_out: IO[bytes],
    *,
    clock: Clock = time.monotonic_ns,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> int:
    """Run one proxied session. Returns the server's exit code.

    ``env`` and ``cwd`` are the server's own; without them it gets CIM's.

    Registers ``<store>.run/sessions/proxy-<pid>.json`` for the session lifetime
    (T-13 decision 7) so ``cim status`` / ``cim watch`` can list live wrappers.
    """
    if not command:
        raise ValueError("server command is required")
    from cim.mcp.runtime import proxy_session

    with proxy_session(config.db, server_id=config.server_id, command=command):
        return _run_proxy_body(
            command, config, client_in, client_out, clock=clock, env=env, cwd=cwd
        )


def _run_proxy_body(
    command: list[str],
    config: ProxyConfig,
    client_in: Iterable[bytes],
    client_out: IO[bytes],
    *,
    clock: Clock,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> int:
    try:
        child = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, cwd=cwd
        )
    except OSError as exc:
        # Nothing else has been started yet, so there is nothing left waiting.
        _log(f"cannot start the server: {exc}")
        return 127 if isinstance(exc, FileNotFoundError) else 126
    server_in, server_out = child.stdin, child.stdout
    assert server_in is not None and server_out is not None
    capture = Capture(clock)
    session = uuid.uuid4().hex
    recorder = Recorder(config.db)
    writer = threading.Thread(target=save_events, args=(recorder,), name="cim-proxy-store")
    writer.start()
    guard = make_guard(config)
    to_server, to_client = _Pipe(server_in), _Pipe(client_out)

    def upstream() -> None:
        try:
            for line in client_in:
                passed: bytes | None = line
                # Register before forwarding: a fast server can answer before we return.
                if guard is None:
                    recorder.observe_client(capture, config, session, line, clock())
                else:
                    verdict = check_client(guard, recorder, capture, config, session, line, clock())
                    passed = verdict.forward
                    if verdict.answer is not None:
                        to_client.write(verdict.answer)
                if passed is not None:
                    try:
                        to_server.write(passed)
                    except (OSError, ValueError):
                        break
        finally:
            to_server.close()

    pump = threading.Thread(target=upstream, name="cim-proxy-upstream", daemon=True)
    pump.start()
    finished = False
    try:
        for line in server_out:
            # On disk first: the client may stop us the moment it has the last reply.
            if guard is None:
                recorder.observe_server(capture, config, session, line)
                to_client.write(line)
                continue
            verdict = check_server(guard, recorder, capture, config, session, line)
            if verdict.answer is not None:
                try:
                    to_server.write(verdict.answer)
                except (OSError, ValueError):
                    pass  # the server closed its input; there is nobody to tell
            if verdict.forward is not None:
                to_client.write(verdict.forward)
        finished = True
    finally:
        if not finished:
            child.terminate()  # we can no longer pass its output on (the client went away)
        code = child.wait()
        pump.join(timeout=1)
        recorder.drain(capture, config, session)
        recorder.queue.put(None)
        writer.join()
        if guard is not None:
            guard.close()  # after the records: they matter more if the client stops us now
    return code
