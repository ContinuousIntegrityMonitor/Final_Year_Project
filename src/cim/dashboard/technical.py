"""The records as they are, in tables, for the person who set CIM up."""

from __future__ import annotations

import html

from cim.dashboard.board import Board
from cim.mcp.envelope import WARMUP, ToolEnvelope

TOOLS_SHOWN = 12
_ALERTS = {"mcp_behaviour_drift": "Behaviour alert"}


def render(board: Board) -> str:
    """Closed by default, so it does not get in the way of the plain sentences."""
    return (
        '<details id="d-technical">'
        "<summary>Technical details (for developers)</summary>"
        f"{_changes(board)}{_skill_changes(board)}{_tools(board)}{_calls(board)}{_patterns(board)}"
        f"<h3>MCP schema ({len(board.tools)})</h3>"
        '<details id="d-schema"><summary>Show the raw tool definitions</summary>'
        f'<pre tabindex="0">{_schema_body(board)}</pre></details>'
        "</details>"
    )


def _schema_body(board: Board) -> str:
    blocks = [tool.schema for tool in board.tools if tool.schema]
    return _e("\n\n".join(blocks)) if blocks else "No tool definitions recorded."


def _section(section_id: str, title: str, number: int, body: str) -> str:
    return f'<h3 id="{section_id}">{title} ({number})</h3>{body}'


def _table(headers: tuple[str, ...], rows: list[str]) -> str:
    if not rows:
        return '<p class="quiet">None recorded.</p>'
    head = "".join(f'<th scope="col">{name}</th>' for name in headers)
    return (
        f'<div class="table-wrap" tabindex="0" role="group" aria-label="Table: {headers[0]}, '
        f'{headers[1]} and more"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _row(*cells: str) -> str:
    return f"<tr>{''.join(cells)}</tr>"


def _changes(board: Board) -> str:
    rows = [
        _row(
            _cell(change.ts, mono=True),
            _cell(change.server_id),
            _cell(change.tool),
            _cell(change.detail),
        )
        for change in board.changes
    ]
    rows += [
        _row(
            _cell(alert.ts, mono=True),
            _cell(alert.server_id),
            _cell(alert.tool),
            _cell(f"{_ALERTS.get(alert.code, alert.code)}: {alert.detail}"),
        )
        for alert in board.alerts
    ]
    table = _table(("When (UTC)", "Server", "Tool", "What changed"), rows)
    return _section("sec-changes", "MCP changes and alerts", len(rows), table)


def _skill_changes(board: Board) -> str:
    changes = board.skills.changes if board.skills is not None else ()
    rows = [
        _row(_cell(c.ts, mono=True), _cell(c.skill_id), _cell(c.change), _cell(c.path))
        for c in changes
    ]
    table = _table(("When (UTC)", "Skill", "Change", "Path"), rows)
    return _section("sec-skill-changes", "Skill changes", len(rows), table)


def _tools(board: Board) -> str:
    rows = [
        _row(
            _cell(tool.server_id),
            _cell(tool.name),
            _cell(", ".join(tool.parameters) or "none"),
            f'<td><code title="{_e(tool.digest)}">{_e(tool.digest[:12] or "none")}</code></td>',
        )
        for tool in board.tools
    ]
    table = _table(("Server", "Tool", "Parameters", "Fingerprint"), rows)
    if len(rows) > TOOLS_SHOWN:
        table = (
            f'<details id="d-all-tools"><summary>{len(rows)} tools: show the list</summary>'
            f"{table}</details>"
        )
    return _section("sec-tools", "Tools", len(rows), table)


def _calls(board: Board) -> str:
    rows = [
        _row(
            _cell(call.ts, mono=True),
            _cell(call.tool),
            _cell(call.outcome),
            _cell(f"{call.duration_us} µs"),
        )
        for call in board.calls
    ]
    table = _table(("When (UTC)", "Tool", "Outcome", "Duration"), rows)
    return _section("sec-calls", "Recent calls", len(rows), table)


def _patterns(board: Board) -> str:
    rows = [
        _row(
            _cell(pattern.tool),
            _cell(_learning(pattern)),
            _cell(str(pattern.call_count)),
            _cell(str(pattern.error_count)),
            _cell(", ".join(pattern.value_classes) or "none"),
            _cell(str(pattern.result_size_median)),
        )
        for pattern in board.patterns
    ]
    headers = ("Tool", "State", "Window", "Errors", "Value classes", "Median result size")
    return _section("sec-patterns", "Learned behaviour", len(rows), _table(headers, rows))


def _learning(pattern: ToolEnvelope) -> str:
    return "ready" if pattern.warmed_up else f"learning {pattern.observations} of {WARMUP}"


def _cell(value: str, *, mono: bool = False) -> str:
    return f"<td{' class="mono"' if mono else ''}>{_e(value)}</td>"


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)
