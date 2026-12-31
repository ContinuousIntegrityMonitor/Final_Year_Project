"""`cim rules`: propose, review and show rules (T-24 part 2)."""

from __future__ import annotations

import sqlite3
import webbrowser
from pathlib import Path
from typing import Annotated, Literal

import typer

from cim.approval.form import request_text
from cim.approval.serve import make_server
from cim.approval.waiting import overview, stored_tools
from cim.common import wording
from cim.common.approval import subject
from cim.common.config import ConfigError, load_config
from cim.common.policy import PolicyError, rules_path
from cim.common.runtime import utc_now
from cim.common.store import BaselineStore

rules_app = typer.Typer(no_args_is_help=True, help="Rules in plain words, approved by you.")

DbOption = Annotated[
    Path | None, typer.Option("--db", help="Baseline store path (default: \\[store].path)")
]
ConfigOption = Annotated[Path | None, typer.Option("--config", help="cim.toml to read")]


def register(app: typer.Typer) -> None:
    app.add_typer(rules_app, name="rules")


def _store(db: Path | None, config: Path | None) -> Path:
    if db is not None:
        return db
    try:
        return load_config(config).store.path
    except ConfigError as exc:
        typer.echo(f"cim: {exc}", err=True)
        raise typer.Exit(code=2) from exc


@rules_app.command("review")
def review(
    db: DbOption = None,
    config: ConfigOption = None,
    port: Annotated[int, typer.Option("--port", min=0, max=65535, help="0: any free one")] = 0,
    browser: Annotated[bool, typer.Option(help="Open the page in the browser")] = True,
) -> None:
    """Open the approval page. It stops when you press Ctrl+C here."""
    path = _store(db, config)
    with BaselineStore(path):
        pass  # makes a new store when there is none, so a passphrase can be set first
    server = make_server(path, utc_now, port)
    address = f"http://127.0.0.1:{server.server_address[1]}/"
    typer.echo(f"approval page: {address}\npress Ctrl+C to close it")
    if browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


@rules_app.command("show")
def show(db: DbOption = None, config: ConfigOption = None) -> None:
    """The rules in force and what is waiting. Exit 1 when something is waiting or refused."""
    path = _store(db, config)
    try:
        view = overview(path)
    except (PolicyError, sqlite3.Error, OSError) as exc:
        typer.echo(f"rules: {exc}. CIM holds every action that needs a rule.", err=True)
        raise typer.Exit(code=1) from exc
    for rule in view.approved:
        typer.echo(f"approved: {wording.title(rule)}")
        for line in (*wording.sentences(rule), *view.unused.get(subject(rule), ())):
            typer.echo(f"  {line}")
    for item in view.waiting:
        typer.echo(f"waiting for your decision: {item.title}")
    for item in view.blocked:
        typer.echo(f"you said no: {item.title}")
    if view.refused:
        typer.echo(f"refused: {view.refused} approval records that you did not make")
    for useless in view.useless_private_paths:
        typer.echo(f"not protected: {wording.shown(useless)}. {wording.USELESS_PATH}")
    if view.waiting:
        typer.echo("open the approval page with: cim rules review")
    raise typer.Exit(code=1 if view.waiting or view.refused or view.useless_private_paths else 0)


@rules_app.command("form")
def form(
    kind: Annotated[Literal["mcp", "skill"], typer.Argument()],
    name: Annotated[str, typer.Argument(help="Server or skill id, as CIM shows it")],
    purpose: Annotated[str, typer.Argument(help="What you want it for, in your own words")],
    db: DbOption = None,
    config: ConfigOption = None,
) -> None:
    """Print a text for your agent, so that it can fill in the rule. It cannot approve it."""
    path = _store(db, config)
    tools = stored_tools(path, name) if kind == "mcp" else ()
    typer.echo(request_text(kind, name, purpose, rules_path(path).absolute(), tools))
