"""Run a local MCP server from its approved copy, in its sandbox (T-29 part 3, ADR-018).

`cim proxy --server <id>` comes here when `cim.toml` has `[mcp.servers.<id>.local]`. Every
problem means the server does not start: no approved version, a changed copy, no sandbox, a
damaged store, or rules that cannot be read.
"""

from __future__ import annotations

import signal
import sqlite3
import sys
from pathlib import Path

import psutil  # type: ignore[import-untyped]

from cim.common.approval import ApprovedRules
from cim.common.config import McpLocalSettings, McpServerSettings
from cim.common.policy import PolicyError
from cim.common.runtime import read_sessions, utc_now
from cim.common.store import BaselineStore
from cim.mcp.drift import server_artefact
from cim.mcp.events import append_mcp
from cim.mcp.proxy import ProxyConfig, run_proxy
from cim.mcp.sandbox import Key, Program, SandboxError, sandboxed, why_no_sandbox
from cim.mcp.versions import FOLDER, NotApproved, Offer, VersionError, Versions

LOCAL_ERRORS = (VersionError, SandboxError, PolicyError)
CANNOT_START = 126
NOT_STARTED_CODE = "mcp_not_started"
_DETAIL = 300
# These fetch code when they start, so what the user approved is not what would run.
_FETCHERS = frozenset({"npx", "bunx", "pnpx", "uvx", "pipx", "docker", "podman"})
_SHOWN = 20


def run_local(local: McpLocalSettings, config: ProxyConfig) -> int:
    """One proxied session of the approved version. Returns the exit code."""
    # A client stops CIM with SIGTERM. Leave properly, so that the server is stopped as well.
    signal.signal(signal.SIGTERM, lambda *_args: sys.exit(128 + signal.SIGTERM))
    try:
        program = approved_program(local, config)
        with sandboxed(ApprovedRules(config.db).policy(), program, store=config.db) as launch:
            code = run_proxy(
                launch.command,
                config,
                sys.stdin.buffer,
                sys.stdout.buffer,
                env=launch.env,
                cwd=launch.cwd,
            )
            if code != 0 and (reason := why_no_sandbox(launch)) is not None:
                raise SandboxError(
                    f"the sandbox cannot start on this computer ({reason}). CIM does not run the "
                    "server without it. On Ubuntu, AppArmor can be the cause: see ADR-018, Limits"
                )
            return code
    except (*LOCAL_ERRORS, sqlite3.Error, ValueError, OSError) as exc:
        print(f"cim proxy: {config.server_id} was not started: {exc}", file=sys.stderr)
        _note_not_started(config, exc)
        return CANNOT_START


def _note_not_started(config: ProxyConfig, exc: Exception) -> None:
    """Leave an alert, because most programs hide what a server prints when it fails."""
    if isinstance(exc, NotApproved):
        reason = "not_approved"
    elif isinstance(exc, VersionError):
        reason = "bad_copy"
    elif isinstance(exc, SandboxError):
        reason = "no_sandbox"
    elif isinstance(exc, PolicyError):
        reason = "bad_rules"
    else:
        reason = "failed"
    if not config.db.is_file():
        return  # nothing was set up yet, so there is no store to write in
    try:
        with BaselineStore(config.db) as store:
            if not store.verify_chain().ok:
                return  # the dashboard and `cim status` already say it, louder than an alert
            artefact = server_artefact(store, config.server_id)
            if artefact is None:
                artefact = store.get_or_create_artefact(
                    "mcp_server", config.server_id, config.origin
                )
            append_mcp(
                store,
                artefact,
                artefact_type="mcp_server",
                server_id=config.server_id,
                kind="alert",
                payload={
                    "code": NOT_STARTED_CODE,
                    "server_id": config.server_id,
                    "reason": reason,
                    "detail": str(exc)[:_DETAIL],
                },
                ts=utc_now(),
            )
    except Exception as problem:  # noqa: BLE001 - the server stays stopped without its record
        print(f"cim proxy: not recorded: {type(problem).__name__}", file=sys.stderr)


def approved_program(local: McpLocalSettings, config: ProxyConfig) -> Program:
    """The approved version, checked. A newer one in the installer's folder is only noted."""
    if not config.db.is_file():
        raise NotApproved(_not_approved(config.server_id))
    with BaselineStore(config.db) as store:
        chain = store.verify_chain()
        if not chain.ok:
            raise VersionError(f"CIM's records were changed: {chain.reason}")
        versions = Versions(store, config.server_id, config.origin)
        version = versions.approved()
        if version is None:
            raise NotApproved(_not_approved(config.server_id))
        folder = versions.folder(version)
        try:
            waiting = versions.waiting(local.folder, local.command)
            if waiting is not None:
                versions.note_waiting(waiting, utc_now())
                print(
                    f"cim proxy: {config.server_id} has new files. The approved version keeps "
                    f"running; see them with: cim mcp-version {config.server_id}",
                    file=sys.stderr,
                )
        except VersionError as exc:  # about the new files only: the approved copy is fine
            print(f"cim proxy: cannot check for an update: {exc}", file=sys.stderr)
    return Program(
        server_id=config.server_id,
        folder=folder,
        command=tuple(word.replace(FOLDER, str(folder)) for word in version.command),
        needs=local.needs,
        env=local.env,
        keys=tuple(Key(key.env, key.websites) for key in local.keys),
    )


def offer_version(versions: Versions, server: McpServerSettings | None) -> Offer | None:
    """Copy what the installer's folder holds now, for the user to look at."""
    if server is None or server.local is None:
        raise VersionError("cim.toml has no [mcp.servers.<id>.local] for this server")
    command = server.local.command
    if Path(command[0]).name in _FETCHERS:
        raise VersionError(
            f"{command[0]} fetches code at every start, so no version can be approved. "
            "Install the server into a folder and start it from there"
        )
    if not any(FOLDER in word for word in command):
        raise VersionError(f"the command must use {FOLDER}, or the approved copy would not run")
    return versions.offer(server.local.folder, command)


def show_offer(server_id: str, offer: Offer) -> list[str]:
    """What is new, in CIM's own words. File names are quoted: the server chose them."""
    lines = [
        f"{server_id}: {offer.files} files, version {offer.version.digest[:12]}",
        f"  starts with: {' '.join(map(ascii, offer.version.command))}"
        + (" (changed)" if offer.command_changed else ""),
    ]
    if offer.first:
        return [*lines, "  no version was approved before"]
    for word, names in (
        ("new", offer.added),
        ("changed", offer.changed),
        ("removed", offer.removed),
    ):
        lines += [f"  {word}: {ascii(name)}" for name in names[:_SHOWN]]
        if len(names) > _SHOWN:
            lines.append(f"  {word}: {len(names) - _SHOWN} more")
    return lines


def end_sessions(store: Path, server_id: str) -> int:
    """Stop this server's running proxies: they still hold the old approvals in memory."""
    ended = 0
    for session in read_sessions(store):
        if session.name != "proxy" or session.subject != server_id or not session.running:
            continue
        try:
            process = psutil.Process(session.pid)
            # Not another program that was given the same number later.
            if process.create_time() <= session.path.stat().st_mtime:
                process.terminate()
                ended += 1
        except (psutil.Error, OSError):
            continue
    return ended


def _not_approved(server_id: str) -> str:
    return f"no version was approved yet. Look at it with: cim mcp-version {server_id}"
