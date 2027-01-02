"""Read a baseline store into the facts the status board shows."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from cim.approval.waiting import overview
from cim.common.approval import ApprovalError, Approvals, read_approvals
from cim.common.policy import PolicyError
from cim.common.runtime import read_sessions, read_watch_state
from cim.common.store import BaselineStore
from cim.mcp.approved import offer_digest
from cim.mcp.envelope import ToolEnvelope, envelopes
from cim.mcp.journal import waiting
from cim.mcp.summary import BLOCKED_CODE, summarise
from cim.skills.board import SkillsBoard, rail_label, skills_board
from cim.skills.board import as_dict as skills_dict

HELD_REASONS = frozenset({"changed", "new"})  # what `cim mcp-approve` can let through
UPDATE_CODE = "mcp_version_waiting"  # a new version waits, the approved one still runs
_CALL_LIMIT = 40
_LINK_LIMIT = 18


@dataclass(frozen=True)
class PinnedTool:
    server_id: str
    name: str
    digest: str
    parameters: tuple[str, ...]
    schema: str = ""


@dataclass(frozen=True)
class ChainLink:
    """One bead on the fingerprint rail, in log order."""

    record_id: int
    mark: str
    label: str
    ts: str


@dataclass(frozen=True)
class SchemaChange:
    ts: str
    server_id: str
    tool: str
    detail: str
    settled: bool = False  # a later approval covers it


@dataclass(frozen=True)
class Approval:
    ts: str
    server_id: str


@dataclass(frozen=True)
class ToolCall:
    ts: str
    server_id: str
    tool: str
    outcome: str
    duration_us: int


@dataclass(frozen=True)
class DriftedFeature:
    """One feature named by a behaviour alert (contract 1.1, `DriftFeature`)."""

    feature: str
    how: str
    values: tuple[str, ...]


@dataclass(frozen=True)
class FrameAlert:
    ts: str
    code: str
    detail: str
    input_change: str = ""
    output_change: str = ""
    server_id: str = ""
    tool: str = ""
    reason: str = ""
    direction: str = ""
    component: str = ""  # the CIM part a monitor alert is about
    settled: bool = False  # a later approval covers it
    features: tuple[DriftedFeature, ...] = ()


@dataclass(frozen=True)
class WaitingRule:
    """One proposed rule the user has not answered yet. Plain text, not escaped."""

    title: str
    sentences: tuple[str, ...]
    warnings: tuple[str, ...]
    changes: tuple[str, ...]
    covered: bool  # an approved rule already applies to it


@dataclass(frozen=True)
class Rules:
    """What `cim rules review` would show. The dashboard only reads it."""

    waiting: tuple[WaitingRule, ...] = ()
    refused: int = 0  # records that look like an approval but were not made by the user
    problem: str = ""  # why the rules or the answers cannot be trusted


@dataclass(frozen=True)
class Monitor:
    """Whether CIM itself is running for this store. Runtime state, not evidence."""

    watching: bool = False  # the supervisor or a wrapper session is running now
    stopped: bool = False  # the supervisor ran for this store, and its process is gone
    parts_down: tuple[str, ...] = ()  # supervised parts that are not running
    sessions: tuple[str, ...] = ()  # what the running wrapper sessions are about
    unsaved: int = 0  # MCP records left in a stopped session's journal (ADR-011)


@dataclass(frozen=True)
class Board:
    """Everything the page can say about one store. Derived; nothing is written."""

    chain_ok: bool
    record_count: int
    broken_at: int | None
    chain_reason: str
    tools: tuple[PinnedTool, ...]
    changes: tuple[SchemaChange, ...]
    calls: tuple[ToolCall, ...]
    alerts: tuple[FrameAlert, ...]
    patterns: tuple[ToolEnvelope, ...]
    links: tuple[ChainLink, ...]
    earlier_links: int
    servers: tuple[str, ...]
    empty: bool
    skills: SkillsBoard | None = None
    monitor: Monitor = Monitor()
    rules: Rules = Rules()
    skill_features: dict[int, tuple[DriftedFeature, ...]] = field(default_factory=dict)
    approvals: tuple[Approval, ...] = ()  # changed versions let through, oldest first
    updates: tuple[str, ...] = ()  # providers with a new version the user has not approved
    # (server, tool) -> calls seen while learning; `patterns` does not name the server.
    seen: dict[tuple[str, str], int] = field(default_factory=dict)


def load_board(db: Path) -> Board:
    """Open the store, recompute the chain, and collect the rows the page lists."""
    with BaselineStore(db) as store:
        chain = store.verify_chain()
        records = store.read_records()
    try:
        signed = read_approvals(db)
    except ApprovalError:  # then no approval counts, and what was approved shows as waiting
        signed = Approvals()
    tools_by_server: dict[str, list[PinnedTool]] = {}
    params_by_server: dict[str, dict[str, tuple[str, ...]]] = {}
    schemas_by_server: dict[str, dict[str, str]] = {}
    changes: list[SchemaChange] = []
    calls: list[ToolCall] = []
    alerts: list[FrameAlert] = []
    links_all: list[ChainLink] = []
    servers: list[str] = []
    updates: dict[str, str] = {}
    approvals: list[Approval] = []
    held: dict[tuple[str, str], dict[str, Any]] = {}
    skill_features: dict[int, tuple[DriftedFeature, ...]] = {}
    for record in records:
        payload = _object(record.payload)
        if payload is None:
            continue
        if _approves(payload, held, signed):
            server = _text(payload.get("server_id"))
            approvals.append(Approval(record.ts, server))
            if payload.get("record") == "pin":  # the whole tool list, as it is now
                changes = [
                    replace(c, settled=True) if c.server_id == server else c for c in changes
                ]
            alerts = [
                replace(a, settled=True)
                if a.server_id == server and a.code == BLOCKED_CODE and a.reason in HELD_REASONS
                else a
                for a in alerts
            ]
        skill_link = rail_label(record.kind, payload)
        if skill_link is not None:
            # Skills record: fingerprint rail only; skills section builds from all records.
            mark, label = skill_link
            if mark == "baseline":
                mark = "pin"
            links_all.append(ChainLink(record.id, mark, label, record.ts))
            if record.kind == "alert":
                skill_features[record.id] = _features(payload)
            continue
        if payload.get("code") == "mcp_pin":
            _remember_server(servers, payload.get("server_id"))
            pinned = _pin_parameters(payload)
            if pinned is not None:
                params_by_server[pinned[0]] = pinned[1]
                schemas_by_server[pinned[0]] = pinned[2]
            links_all.append(ChainLink(record.id, "pin", "Fingerprint pinned", record.ts))
            continue
        server_id = payload.get("server_id")
        _remember_server(servers, server_id)
        if record.kind == "artefact" and payload.get("tool_id") is None:
            if payload.get("record") == "version" and (
                payload.get("how") == "approved"
                or payload.get("digest") == updates.get(_text(server_id))
            ):
                # The user approved what was there, or went back to it: nothing waits now.
                updates.pop(_text(server_id), None)
            parsed = _pinned_tools(payload, params_by_server, schemas_by_server)
            if parsed is not None and isinstance(server_id, str):
                tools_by_server[server_id] = parsed
                links_all.append(ChainLink(record.id, "schema", "Schema recorded", record.ts))
        elif record.kind == "integrity":
            # Contract 1.1: words in `detail`; `path` is a path-like id. Fall back for old stores.
            detail = _text(payload.get("detail")) or _text(payload.get("path"))
            changes.append(
                SchemaChange(
                    ts=record.ts,
                    server_id=server_id if isinstance(server_id, str) else "",
                    tool=_text(payload.get("tool_id")),
                    detail=detail,
                )
            )
            links_all.append(ChainLink(record.id, "change", detail or "Schema changed", record.ts))
        elif record.kind == "behaviour":
            tool = _text(payload.get("tool_id")) or "unknown"
            calls.append(
                ToolCall(
                    ts=record.ts,
                    server_id=server_id if isinstance(server_id, str) else "",
                    tool=tool,
                    outcome=_text(payload.get("outcome")) or "unknown",
                    duration_us=_int(payload.get("duration_us")),
                )
            )
            links_all.append(ChainLink(record.id, "call", tool, record.ts))
        elif record.kind == "alert":
            detail = _alert_detail(payload)
            if payload.get("code") == UPDATE_CODE:
                updates[_text(server_id)] = _text(payload.get("version"))
            alerts.append(
                FrameAlert(
                    ts=record.ts,
                    code=_text(payload.get("code")) or "alert",
                    detail=detail,
                    input_change=_text(payload.get("input_change")),
                    output_change=_text(payload.get("output_change")),
                    server_id=_text(server_id),
                    tool=_text(payload.get("tool_id")),
                    reason=_text(payload.get("reason")),
                    direction=_text(payload.get("direction")),
                    component=_text(payload.get("component")),
                    features=_features(payload),
                )
            )
            links_all.append(ChainLink(record.id, "alert", detail, record.ts))
    for server_id, known in params_by_server.items():
        schemas = schemas_by_server.get(server_id, {})
        tools_by_server[server_id] = [
            PinnedTool(
                server_id=tool.server_id,
                name=tool.name,
                digest=tool.digest,
                parameters=known.get(tool.name, tool.parameters),
                schema=schemas.get(tool.name, tool.schema),
            )
            for tool in tools_by_server.get(server_id, [])
        ]
    patterns: list[ToolEnvelope] = []
    seen: dict[tuple[str, str], int] = {}
    if _has_envelope(db):
        for server_id in servers:
            found = envelopes(db, server_id)
            patterns.extend(found)
            seen.update({(server_id, item.tool): item.observations for item in found})
    still_held = summarise(records, signed).waiting
    alerts = [replace(a, settled=False) if a.server_id in still_held else a for a in alerts]
    tools = tuple(tool for server_id in servers for tool in tools_by_server.get(server_id, []))
    skills = skills_board(records)
    return Board(
        chain_ok=chain.ok,
        record_count=chain.count,
        broken_at=chain.broken_at,
        chain_reason=chain.reason,
        tools=tools,
        changes=tuple(reversed(changes)),
        calls=tuple(reversed(calls[-_CALL_LIMIT:])),
        alerts=tuple(reversed(alerts)),
        patterns=tuple(patterns),
        links=tuple(links_all[-_LINK_LIMIT:]),
        earlier_links=max(0, len(links_all) - _LINK_LIMIT),
        servers=tuple(servers),
        empty=chain.count == 0 and not patterns and not skills.skills,
        skills=skills,
        monitor=read_monitor(db),
        rules=read_rules(db) if chain.ok else Rules(),
        skill_features=skill_features,
        seen=seen,
        updates=tuple(updates),
        approvals=tuple(approvals),
    )


def read_rules(db: Path) -> Rules:
    """Rules that cannot be trusted are a problem to show, never "nothing waiting"."""
    try:
        found = overview(db)
    except PolicyError as exc:
        return Rules(problem=str(exc))
    return Rules(
        waiting=tuple(
            WaitingRule(item.title, item.sentences, item.warnings, item.changes, item.covered)
            for item in found.waiting
        ),
        refused=found.refused,
    )


def read_monitor(db: Path) -> Monitor:
    """What the files beside the store say about CIM's own processes."""
    watch = read_watch_state(db)
    sessions = [item for item in read_sessions(db) if item.running]
    running = watch is not None and watch.running
    down: list[str] = []
    if watch is not None and running:
        down = [
            str(child.get("name", "unknown"))
            for child in watch.children
            if child.get("state") != "running"
        ]
    return Monitor(
        watching=running or bool(sessions),
        stopped=watch is not None and not running,
        parts_down=tuple(down),
        sessions=tuple(sorted({item.subject for item in sessions if item.subject})),
        unsaved=waiting(db),
    )


def store_fault(exc: Exception) -> str:
    """Say in one line why a store could not be read."""
    if isinstance(exc, sqlite3.DatabaseError):
        return str(exc) or type(exc).__name__  # "file is not a database", "... malformed"
    first = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    return f"a record does not parse ({first})"


def unreadable_board(reason: str) -> Board:
    """The board for a store that cannot be read: shown as broken, never as clean."""
    return Board(
        chain_ok=False,
        record_count=0,
        broken_at=None,
        chain_reason=(
            f"The store cannot be read ({reason}), so nothing in it can be checked: "
            "treat it as changed."
        ),
        tools=(),
        changes=(),
        calls=(),
        alerts=(),
        patterns=(),
        links=(),
        earlier_links=0,
        servers=(),
        empty=False,
    )


def read_board(db: Path) -> Board:
    """`load_board`, but a store that cannot be read gives the unreadable board, not an error.

    A file that is not a database, damaged pages, or a record whose payload no longer parses
    is what tampering with the store looks like to the page. The page must then say the record
    cannot be trusted, never keep showing the last good state.
    """
    try:
        return load_board(db)
    except (sqlite3.DatabaseError, ValueError) as exc:
        return unreadable_board(store_fault(exc))


def as_dict(board: Board) -> dict[str, Any]:
    """JSON the live page polls. Tuples become lists."""
    return {
        "chain_ok": board.chain_ok,
        "record_count": board.record_count,
        "broken_at": board.broken_at,
        "chain_reason": board.chain_reason,
        "empty": board.empty,
        "earlier_links": board.earlier_links,
        "servers": list(board.servers),
        "tools": [
            {
                "server_id": tool.server_id,
                "name": tool.name,
                "digest": tool.digest,
                "parameters": list(tool.parameters),
                "schema": tool.schema,
            }
            for tool in board.tools
        ],
        "changes": [
            {
                "ts": change.ts,
                "server_id": change.server_id,
                "tool": change.tool,
                "detail": change.detail,
            }
            for change in board.changes
        ],
        "calls": [
            {
                "ts": call.ts,
                "server_id": call.server_id,
                "tool": call.tool,
                "outcome": call.outcome,
                "duration_us": call.duration_us,
            }
            for call in board.calls
        ],
        "alerts": [
            {
                "ts": alert.ts,
                "code": alert.code,
                "detail": alert.detail,
                "input_change": alert.input_change,
                "output_change": alert.output_change,
                "server_id": alert.server_id,
                "tool": alert.tool,
            }
            for alert in board.alerts
        ],
        "patterns": [
            {
                "tool": pattern.tool,
                "observations": pattern.observations,
                "warmed_up": pattern.warmed_up,
                "call_count": pattern.call_count,
                "error_count": pattern.error_count,
                "value_classes": list(pattern.value_classes),
                "result_size_median": pattern.result_size_median,
            }
            for pattern in board.patterns
        ],
        "links": [
            {
                "record_id": link.record_id,
                "mark": link.mark,
                "label": link.label,
                "ts": link.ts,
            }
            for link in board.links
        ],
        "skills": skills_dict(board.skills) if board.skills is not None else None,
        "rules": {
            "waiting": [item.title for item in board.rules.waiting],
            "refused": board.rules.refused,
            "problem": board.rules.problem,
        },
        "monitor": {
            "watching": board.monitor.watching,
            "stopped": board.monitor.stopped,
            "parts_down": list(board.monitor.parts_down),
            "sessions": list(board.monitor.sessions),
            "unsaved": board.monitor.unsaved,
        },
    }


def _approves(
    payload: dict[str, Any], held: dict[tuple[str, str], dict[str, Any]], signed: Approvals
) -> bool:
    """Whether this record is an answer to `cim mcp-approve`, signed by the user (ADR-016).

    What a provider offers first is approved without asking. That is not an answer: only a
    marked tool list, or something that was held before, counts. `held` is kept up to date.
    """
    if payload.get("record") == "pin":
        raw = payload.get("tools")
        tools = [tool for tool in raw if isinstance(tool, dict)] if isinstance(raw, list) else []
        listed = {_text(tool.get("name")): tool for tool in tools}
        newest = signed.newest_offer(_text(payload.get("server_id")), "tools")
        return payload.get("approved") is True and offer_digest("tools", listed) == newest
    entries = payload.get("entries")
    if payload.get("record") != "offer" or not isinstance(entries, dict) or not entries:
        return False
    waited = held.setdefault((_text(payload.get("server_id")), _text(payload.get("part"))), {})
    if payload.get("status") == "held":
        waited.update(entries)
        return False
    if not all(name in waited and waited[name] == value for name, value in entries.items()):
        return False
    server, part = _text(payload.get("server_id")), _text(payload.get("part"))
    return offer_digest(part, entries) in signed.signed_offers(server, part)


def _remember_server(servers: list[str], server_id: object) -> None:
    if isinstance(server_id, str) and server_id not in servers:
        servers.append(server_id)


def _pin_parameters(
    payload: dict[str, Any],
) -> tuple[str, dict[str, tuple[str, ...]], dict[str, str]] | None:
    server_id = payload.get("server_id")
    raw = payload.get("tools")
    if not isinstance(server_id, str) or not isinstance(raw, list):
        return None
    named: dict[str, tuple[str, ...]] = {}
    schemas: dict[str, str] = {}
    for tool in raw:
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str):
            continue
        name = str(tool["name"])
        named[name] = _parameter_names(tool)
        schemas[name] = _schema_text(tool)
    return server_id, named, schemas


def _parameter_names(tool: dict[str, Any]) -> tuple[str, ...]:
    schema = tool.get("inputSchema")
    if not isinstance(schema, dict):
        schema = tool.get("input_schema")
    props = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(props, dict):
        return ()
    return tuple(str(name) for name in props)


def _schema_text(tool: dict[str, Any]) -> str:
    schema = tool.get("inputSchema")
    if not isinstance(schema, dict):
        schema = tool.get("input_schema")
    if not isinstance(schema, dict):
        schema = {}
    shown = {
        "name": tool.get("name"),
        "description": tool.get("description", ""),
        "inputSchema": schema,
    }
    return json.dumps(shown, indent=2, sort_keys=True)


def _pinned_tools(
    payload: dict[str, Any],
    params_by_server: dict[str, dict[str, tuple[str, ...]]],
    schemas_by_server: dict[str, dict[str, str]],
) -> list[PinnedTool] | None:
    raw = payload.get("tools")
    server_id = payload.get("server_id")
    if not isinstance(raw, list) or not isinstance(server_id, str):
        return None
    known = params_by_server.get(server_id, {})
    schemas = schemas_by_server.get(server_id, {})
    tools: list[PinnedTool] = []
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        digest = item.get("input_schema_digest")
        name = str(item["name"])
        tools.append(
            PinnedTool(
                server_id=server_id,
                name=name,
                digest=digest if isinstance(digest, str) else "",
                parameters=known.get(name, ()),
                schema=schemas.get(name, ""),
            )
        )
    return tools


def _features(payload: dict[str, Any]) -> tuple[DriftedFeature, ...]:
    raw = payload.get("features")
    if not isinstance(raw, list):
        return ()
    found: list[DriftedFeature] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        values = item.get("values")
        found.append(
            DriftedFeature(
                feature=_text(item.get("feature")),
                how=_text(item.get("how")),
                values=tuple(str(value) for value in values) if isinstance(values, list) else (),
            )
        )
    return tuple(found)


def _alert_detail(payload: dict[str, Any]) -> str:
    detail = _text(payload.get("detail"))
    if detail:
        return detail
    reason = _text(payload.get("reason"))
    direction = _text(payload.get("direction"))
    if reason and direction:
        return f"{direction}: {reason}"
    return reason or direction or "unreadable frame"


def _has_envelope(db: Path) -> bool:
    con = sqlite3.connect(db)
    try:
        row = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'envelope_obs'"
        ).fetchone()
    finally:
        con.close()
    return row is not None


def _object(payload: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, dict):
        return parsed
    return None


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0
