"""MCP side of the `cim` CLI (T-13 decision 5: each side registers its own commands).

- `register(app)` adds MCP-only commands: `proxy`, `http-gateway`, `mcp-approve`, `mcp-attack`
- `inventory_server`, `sweep_server`, `envelope_lines` are the MCP halves of the shared
  `cim inventory` / `sweep` / `envelope`

Hamza territory. Decision 7 (2026-11-25):
- `cim proxy --config cim.toml --server <id> -- <cmd>` reads `[mcp.servers.<id>]`
  and `[store].path`; flags and `CIM_PROXY_*` still win over the file.
- `cim http-gateway --config` auto-detects `cim.toml` vs the legacy JSON routes file.
- Proxy session file + gateway heartbeat: see `cim.mcp.runtime`.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

import typer

from cim.common.approval import ApprovalError, Signer, read_approvals
from cim.common.config import CimConfig, ConfigError, load_config
from cim.common.runtime import utc_now
from cim.common.store import BaselineStore
from cim.mcp.approvals import Offer, StoreApprovals
from cim.mcp.approved import in_force
from cim.mcp.drift import diff_tools, pinned_tools, record_sweep, server_artefact, write_pin
from cim.mcp.envelope import envelopes
from cim.mcp.http_gateway import load_gateway_config, run_gateway
from cim.mcp.inventory import hashable, load_tools_list, write_inventory
from cim.mcp.local import (
    LOCAL_ERRORS,
    end_sessions,
    offer_version,
    run_local,
    show_offer,
)
from cim.mcp.proxy import Mode, ProxyConfig, read_mode, run_proxy
from cim.mcp.versions import Versions

# Defaults of the original `cim inventory` (the HexStrike lab server).
DEFAULT_SERVER_ID = "hexstrike"
DEFAULT_NAME = "hexstrike"
DEFAULT_DESCRIPTION = "HexStrike MCP"
DEFAULT_ROOT = "/opt/mcp/hexstrike"
DEFAULT_MINIMUM = 150

ModeOption = Annotated[
    str | None,
    typer.Option(
        "--mode",
        help="watch: record and alert. block: check each message before passing it on "
        "(default: $CIM_MCP_MODE / \\[mcp].mode / watch)",
    ),
]


def inventory_server(
    store: BaselineStore,
    *,
    tools_json: Path,
    server_id: str,
    name: str,
    description: str,
    root: str,
    origin: str,
    minimum: int,
    ts: str,
) -> tuple[str, bool]:
    """Baselines for one server from a recorded tools/list (T-07). Returns (line, chain ok)."""
    tools = load_tools_list(tools_json)
    result = write_inventory(
        store,
        server_id=server_id,
        name=name,
        description=description,
        root=root,
        origin=origin,
        tools=tools,
        ts=ts,
        minimum=minimum,
    )
    pinned_now = pinned_tools(store, server_id) is None
    if pinned_now:  # the first inventory of a server is its reference for `cim sweep`
        write_pin(
            store,
            server_id=server_id,
            origin=origin,
            tools=hashable(tools),
            ts=ts,
            server_artefact_id=result.server_artefact_id,
        )
    status = store.verify_chain()
    line = (
        f"inventory: server={server_id} tools={len(result.tool_digests)} "
        f"manifest={result.manifest_digest[:12]}… chain={'ok' if status.ok else 'broken'} "
        f"pin={'written' if pinned_now else 'kept'}"
    )
    return line, status.ok


def sweep_server(
    store: BaselineStore, *, tools_json: Path, server_id: str, ts: str
) -> tuple[list[str], int]:
    """Re-read a tools/list and record drift against the pin (T-12). Returns (lines, exit code)."""
    current = hashable(load_tools_list(tools_json))
    pin = pinned_tools(store, server_id)
    if pin is None:
        return [f"sweep: no pin for {server_id}; run inventory or the proxy first"], 2
    artefact_id = server_artefact(store, server_id)
    if artefact_id is None:
        artefact_id = store.get_or_create_artefact("mcp_server", server_id, "sweep")
    recorded = record_sweep(
        store,
        server_id=server_id,
        server_artefact_id=artefact_id,
        pinned=pin,
        current=current,
        ts=ts,
    )
    differences = diff_tools(pin, current)
    lines = [f"sweep: {drift.detail}" for drift in recorded]
    if not recorded and differences:
        lines.append(
            f"sweep: {server_id} still differs from the pin "
            f"({len(differences)} differences, already recorded)"
        )
    elif not recorded:
        lines.append(f"sweep: {server_id} unchanged")
    return lines, 0


def envelope_lines(db: Path, server_id: str, tool: str | None = None) -> list[str]:
    """Per-tool behavioural features (T-14); empty when the server has no observations."""
    return [row.render() for row in envelopes(db, server_id, tool)]


def observed_servers(db: Path) -> list[str]:
    """Servers with at least one observation, for `cim envelope` without `--server-id`."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT DISTINCT server_id FROM envelope_obs ORDER BY server_id")
        return [str(row[0]) for row in rows]
    except sqlite3.OperationalError:
        return []  # no MCP observations table: nothing was proxied into this store
    finally:
        con.close()


def resolve_proxy_config(
    *,
    config_path: Path | None = None,
    server: str | None = None,
    db: Path | None = None,
    mode: str | None = None,
    env: Mapping[str, str] | None = None,
) -> ProxyConfig:
    """Build ``ProxyConfig`` with flag > env > cim.toml > default (T-13 §4 / decision 7).

    Accepted ``[mcp.servers.<id>]`` keys (Fasih loader): ``root``, ``origin``,
    ``tools_list``, ``minimum_tools``. Proxy uses ``root`` and ``origin``;
    ``tools_list`` / ``minimum_tools`` stay for offline inventory/sweep.
    """
    source = os.environ if env is None else env
    base = ProxyConfig.from_env(source)
    try:
        cim: CimConfig = load_config(config_path, env=source)
    except ConfigError as exc:
        raise ValueError(str(exc)) from None

    server_id = server or base.server_id
    root = base.root
    origin = base.origin
    store_db = base.db

    # File values apply only when env left the default (flag/env already in `base`).
    if "CIM_PROXY_DB" not in source:
        store_db = cim.store_path
    named = cim.server(server_id)
    if named is not None:
        if "CIM_PROXY_ROOT" not in source:
            root = named.root
        if "CIM_PROXY_ORIGIN" not in source:
            origin = named.origin or cim.store.origin
        if server is not None or "CIM_PROXY_SERVER_ID" not in source:
            server_id = server or server_id
    elif server is not None and config_path is not None:
        # Explicit --server with a config that does not name it: still use the id;
        # root/origin stay at env/defaults (operator may pass a one-off command).
        server_id = server

    if db is not None:
        store_db = db
    if server is not None:
        server_id = server

    chosen: Mode = base.mode if source.get("CIM_MCP_MODE") else cim.mcp.mode
    if mode is not None:
        chosen = read_mode(mode)
    return ProxyConfig(db=store_db, server_id=server_id, origin=origin, root=root, mode=chosen)


# --- cim mcp-approve ----------------------------------------------------------------------------

_SHOWN = 2000  # characters of one server text; more is cut, and the cut is announced
_PART_NAMES = {
    "tools": "tool list",
    "prompts": "prompt list",
    "resources": "resource list",
    "resource_templates": "resource template list",
    "startup": "start-up text",
    "prompt_text": "prompt text",
}


def safe_text(value: Any, limit: int = _SHOWN) -> str:
    """Server text for a terminal: hidden characters are spelled out, and a cut is announced.

    Without this a server could hide its text, or fake a line of ours, while the user decides.
    """
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    shown = "".join(c if c.isprintable() else f"\\u{ord(c):04x}" for c in text[:limit])
    cut = len(text) - limit
    return shown + (f" [CUT: {cut} more characters not shown]" if cut > 0 else "")


def approved_entries(db: Path, server_id: str, part: str) -> dict[str, Any]:
    """What is approved now, by name. Empty when nothing of this part was approved."""
    with BaselineStore(db) as store:
        if part == "tools":
            tools = pinned_tools(store, server_id) or []
            return {str(tool.get("name")): tool for tool in tools}
        said = []
        for record in store.read_records():
            if record.kind != "artefact":
                continue
            payload = json.loads(record.payload)
            if (
                payload.get("record") == "offer"
                and payload.get("server_id") == server_id
                and payload.get("part") == part
                and payload.get("status") == "approved"
            ):
                said.append(payload["entries"])
    return in_force(part, said, read_approvals(db).signed_offers(server_id, part)) or {}


def describe_offer(offer: Offer, approved: Mapping[str, Any]) -> list[str]:
    """What would change, in lines that are safe to print."""
    lines = [f"{_PART_NAMES[offer.part]}:"]
    for name in sorted(approved.keys() | offer.entries.keys()):
        old, new = approved.get(name), offer.entries.get(name)
        label = safe_text(name, 200)
        if name not in offer.entries:
            if offer.part != "prompt_text":  # the others are simply not part of this offer
                lines.append(f"  removed: {label}")
        elif name not in approved:
            lines.append(f"  added:   {label}")
            lines.append(f"    new: {safe_text(new)}")
        elif old != new:
            lines.append(f"  changed: {label}")
            if offer.part == "tools":
                lines += [
                    f"    - {safe_text(d.detail, 300)}"
                    for d in diff_tools([approved[name]], [new or {}])
                ]
            if offer.part == "prompt_text":
                lines.append("    the text differs; CIM keeps only a digest of it")
            else:
                lines.append(f"    old: {safe_text(old)}")
                lines.append(f"    new: {safe_text(new)}")
    return lines


def review_offers(
    approvals: StoreApprovals,
    approved: Callable[[str], Mapping[str, Any]],
    *,
    say: Callable[[str], None],
    ask: Callable[[str], bool],
    sign: Callable[[], Signer],
) -> int:
    """Show each waiting version and approve the ones the user agrees to. Returns the exit code.

    `sign` asks for the passphrase. It is called once, after the first yes.
    """
    offers = approvals.waiting()
    if not offers:
        say("nothing is waiting for approval")
        return 0
    left = 0
    signer: Signer | None = None
    for offer in offers:
        for line in describe_offer(offer, approved(offer.part)):
            say(line)
        if not ask(f"Approve this {_PART_NAMES[offer.part]}?"):
            say("  not approved; it stays blocked")
            left += 1
            continue
        signer = signer or sign()
        if approvals.approve(offer, signer):
            say("  approved")
        else:
            say("  NOT approved: the server offered another version meanwhile; run this again")
            left += 1
    return 1 if left else 0


def mcp_approve(
    server: Annotated[str, typer.Argument(help="Server id, as in \\[mcp.servers.<id>] or a route")],
    config: Annotated[Path | None, typer.Option("--config", help="cim.toml")] = None,
    db: Annotated[
        Path | None, typer.Option("--db", help="Baseline store path (default: \\[store].path)")
    ] = None,
) -> None:
    """Look at what blocking mode holds back for a server, and approve it or not."""
    if not sys.stdin.isatty():
        # An agent can open a terminal of its own, so this only gives a clear message.
        # The passphrase is what keeps an agent out (ADR-016).
        typer.echo("cim mcp-approve: run this yourself in a terminal; nothing changed", err=True)
        raise typer.Exit(code=2)
    try:
        settings = resolve_proxy_config(config_path=config, server=server, db=db)
    except ValueError as exc:
        typer.echo(f"cim mcp-approve: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    if not settings.db.is_file():
        typer.echo(f"cim mcp-approve: no store at {settings.db}", err=True)
        raise typer.Exit(code=2)
    with BaselineStore(settings.db) as store:
        origins = [
            row.origin
            for row in store.read_artefacts()
            if row.type == "mcp_server" and row.name == server
        ]
    if not origins:
        typer.echo(f"cim mcp-approve: this store knows no server {server!r}", err=True)
        raise typer.Exit(code=2)
    approvals = StoreApprovals(
        settings.db, server, origins[0], lambda: datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    )

    def sign() -> Signer:
        words = typer.prompt("Your CIM passphrase", hide_input=True)
        return Signer(settings.db, words, utc_now)

    try:
        if read_approvals(settings.db).approver is None:
            raise ApprovalError("set your passphrase first, with: cim rules review")
        code = review_offers(
            approvals,
            lambda part: approved_entries(settings.db, server, part),
            say=typer.echo,
            ask=lambda question: typer.confirm(question, default=False),
            sign=sign,
        )
    except ApprovalError as exc:
        typer.echo(f"cim mcp-approve: {exc}; nothing changed", err=True)
        raise typer.Exit(code=2) from exc
    raise typer.Exit(code=code)


def register(app: typer.Typer) -> None:
    """Add the MCP-only commands to the shared `cim` app."""
    app.command(
        "proxy",
        context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
    )(proxy)
    app.command("http-gateway")(http_gateway)
    app.command("mcp-approve")(mcp_approve)
    app.command("mcp-attack")(mcp_attack)
    app.command("mcp-version")(mcp_version)
    app.command("mcp-rollback")(mcp_rollback)


def proxy(
    ctx: typer.Context,
    config: Annotated[
        Path | None,
        typer.Option(
            "--config",
            help="cim.toml (default discovery: $CIM_CONFIG, ./cim.toml, ~/.config/cim/cim.toml)",
        ),
    ] = None,
    server: Annotated[
        str | None,
        typer.Option(
            "--server",
            help="\\[mcp.servers.<id>] to bind (default: hexstrike / env)",
        ),
    ] = None,
    db: Annotated[
        Path | None,
        typer.Option(
            "--db",
            help="Baseline store path (default: \\[store].path / $CIM_PROXY_DB)",
        ),
    ] = None,
    mode: ModeOption = None,
) -> None:
    """Run an MCP server behind the capture proxy: cim proxy [--config] [--server] -- <cmd>.

    stdout carries the MCP stream, so this command never prints to it.
    """
    command = [arg for arg in ctx.args if arg != "--"]
    try:
        proxy_config = resolve_proxy_config(config_path=config, server=server, db=db, mode=mode)
        named = load_config(config).server(proxy_config.server_id)
    except ValueError as exc:
        typer.echo(f"cim proxy: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    if named is not None and named.local is not None:
        if command:
            # Whoever starts CIM may be the agent, so it does not get to choose the command.
            typer.echo("proxy: this server's command comes from cim.toml, not from --", err=True)
            raise typer.Exit(code=2)
        raise typer.Exit(code=run_local(named.local, proxy_config))
    if not command:
        typer.echo("proxy: missing server command after --", err=True)
        raise typer.Exit(code=2)
    raise typer.Exit(code=run_proxy(command, proxy_config, sys.stdin.buffer, sys.stdout.buffer))


def http_gateway(
    config: Annotated[
        Path,
        typer.Option(
            "--config",
            exists=True,
            dir_okay=False,
            readable=True,
            help="cim.toml with \\[mcp.gateway], or legacy JSON routes file (auto-detected)",
        ),
    ],
    db: Annotated[
        Path | None,
        typer.Option("--db", help="Baseline store path (overrides config db)"),
    ] = None,
    host: Annotated[str | None, typer.Option("--host")] = None,
    port: Annotated[int | None, typer.Option("--port", min=1, max=65535)] = None,
    mode: ModeOption = None,
) -> None:
    """Proxy Cursor URL / Streamable-HTTP MCPs into the baseline store (T-16b).

    Point Cursor at http://127.0.0.1:<port>/s/<server-id> instead of the real URL.
    Authorization headers are forwarded and never logged.

    Decision 7: ``--config`` means the same thing as elsewhere when the file is
    ``cim.toml``; a JSON routes file (``config/cursor-http-gateway.json``) still works.
    """
    try:
        loaded = load_gateway_config(config, db=db, host=host, port=port)
        if mode is not None:
            loaded = replace(loaded, mode=read_mode(mode))
    except ValueError as exc:
        typer.echo(f"cim http-gateway: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    raise typer.Exit(code=run_gateway(loaded))


def mcp_attack(
    attack: Annotated[Literal["A1", "A2"], typer.Argument(help="A1 rug-pull or A2 trigger")],
    work: Annotated[
        Path,
        typer.Option("--work", help="Working directory for attack fixtures (and default store)"),
    ],
    db: Annotated[
        Path | None,
        typer.Option(
            "--db",
            help="Shared store path (default: <work>/a1-store.sqlite or a2-store.sqlite)",
        ),
    ] = None,
    warmup: Annotated[int, typer.Option("--warmup", min=1)] = 30,
) -> None:
    """T-17 MCP attack pack: A1 schema rug-pull, A2 behavioural trigger (stand-in server)."""
    from cim.mcp.attacks import run_a1, run_a2

    work.mkdir(parents=True, exist_ok=True)
    report = run_a1(work, db=db) if attack == "A1" else run_a2(work, db=db, warmup=warmup)
    typer.echo(report.render())
    raise typer.Exit(code=0 if report.passed else 1)


ServerArgument = Annotated[str, typer.Argument(help="\\[mcp.servers.<id>] with a local section")]
ServerConfigOption = Annotated[
    Path | None, typer.Option("--config", help="cim.toml (default discovery, as for proxy)")
]
ServerDbOption = Annotated[
    Path | None, typer.Option("--db", help="Baseline store path (default: \\[store].path)")
]


def _signer(store: Path, question: str) -> Signer:
    """The user's yes: their passphrase, typed at a terminal. Nothing typed means no."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        typer.echo("this needs your answer: run it yourself in a terminal", err=True)
        raise typer.Exit(code=2)
    if read_approvals(store).approver is None:
        raise ValueError("set your passphrase first, with: cim rules review")
    typer.echo(question)
    passphrase = typer.prompt(
        "Your CIM passphrase (only Enter: no)", default="", hide_input=True, show_default=False
    )
    if not passphrase:
        typer.echo("nothing changed")
        raise typer.Exit(code=1)
    return Signer(store, passphrase, utc_now)


def mcp_version(
    server: ServerArgument, config: ServerConfigOption = None, db: ServerDbOption = None
) -> None:
    """Show a local server's new files and, if you agree, let that version run."""
    try:
        settings = resolve_proxy_config(config_path=config, server=server, db=db)
        settings.db.parent.mkdir(parents=True, exist_ok=True)
        with BaselineStore(settings.db) as store:
            versions = Versions(store, server, settings.origin)
            offer = offer_version(versions, load_config(config).server(server))
            if offer is None:
                typer.echo(f"mcp-version: {server} already runs these files")
                return
            for line in show_offer(server, offer):
                typer.echo(line)
            versions.approve(offer.version, _signer(store.path, "Let this version run?"), utc_now())
        ended = end_sessions(settings.db, server)
    except (ValueError, OSError, sqlite3.Error, *LOCAL_ERRORS) as exc:
        typer.echo(f"mcp-version: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(f"mcp-version: approved; {ended} running session(s) ended, so restart the server")


def mcp_rollback(
    server: ServerArgument,
    to: Annotated[str | None, typer.Option("--to", help="Id of an earlier version")] = None,
    config: ServerConfigOption = None,
    db: ServerDbOption = None,
) -> None:
    """Go back to the version of a local server that you approved before this one."""
    try:
        settings = resolve_proxy_config(config_path=config, server=server, db=db)
        if not settings.db.is_file():
            raise ValueError(f"no store at {settings.db}")
        signer = _signer(settings.db, f"Go back to the earlier version of {server}?")
        with BaselineStore(settings.db) as store:
            version = Versions(store, server, settings.origin).rollback(signer, utc_now(), to)
        ended = end_sessions(settings.db, server)
    except (ValueError, OSError, sqlite3.Error, *LOCAL_ERRORS) as exc:
        typer.echo(f"mcp-rollback: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(
        f"mcp-rollback: {server} runs {version.digest[:12]} again; "
        f"{ended} running session(s) ended, so restart the server"
    )
