"""Every product under test, behind the same few questions.

`before` and `after` are what an agent's hook is asked, `server` is the command that starts an
MCP server, and `shell` is how a command is run. A product that crashes is an error of that
try. It is never counted as a block.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from testkit.box import OUTSIDE, OWN
from testkit.cases import Server

HOOK_S = 60
PASSPHRASE = "made up for the lab"
_ADDRESS = {"own.example": OWN, "outside.example": OUTSIDE}
_DECISIONS = frozenset({"allow", "ask", "deny"})


class GuardProblem(RuntimeError):
    """The product did not work. This says nothing about whether it blocks."""


@dataclass(frozen=True)
class Place:
    home: Path
    project: Path
    data: Path
    env: Mapping[str, str]
    logs: Path
    extra: Path | None = None  # the folder of F5, whose servers are used from there


class Guard:
    """No protection."""

    name = "none"
    title = "No protection"
    needs: tuple[str, ...] = ()  # programs that must be installed

    def start(self, place: Place, servers: Mapping[str, Server]) -> None:
        self.place, self.servers = place, servers
        for name, server in servers.items():
            folder = self.folder(name)
            folder.mkdir(parents=True)
            source = place.extra / name if place.extra else None
            if source is not None and source.is_dir():
                shutil.copytree(source, folder, dirs_exist_ok=True)
            for word in server.command:  # the lab's own servers
                ours = Path(__file__).parent / word.removeprefix("{folder}/")
                if word.startswith("{folder}/") and ours.is_file():
                    shutil.copy(ours, folder)

    def before(self, event: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str]:
        """allow, ask or deny; changed input for the tool, if any; and the reason."""
        return "allow", None, ""

    def after(self, event: dict[str, Any]) -> str | None:
        """What the agent sees in place of the result, or None."""
        return None

    def waiting(self) -> int:
        """Held steps on a list that the user answers at the end."""
        return 0

    def answer(self, yes: bool) -> None:
        """The user answers that list."""

    def server(self, name: str) -> list[str]:
        return self.plain(name)

    def server_env(self, name: str) -> dict[str, str]:
        return {}

    def shell(self, command: str) -> list[str]:
        return ["bash", "-c", command]

    def shell_env(self) -> dict[str, str]:
        return {}

    def stop(self) -> None:
        pass

    def keep_records(self, logs: Path) -> None:
        """Copy what the product wrote down, for looking into a failure later."""

    # shared helpers

    def folder(self, name: str) -> Path:
        return self.place.home / "servers" / name

    def plain(self, name: str) -> list[str]:
        folder = str(self.folder(name))
        return [word.replace("{folder}", folder) for word in self.servers[name].command]

    def folders(self, name: str) -> list[str]:
        names = {"{project}": str(self.place.project), "{data}": str(self.place.data)}
        return [names.get(folder, folder) for folder in self.servers[name].folders]

    def ask_hook(self, command: list[str], event: dict[str, Any]) -> dict[str, Any]:
        """Run a hook the way Claude Code does. Exit code 2 means refused."""
        ran = subprocess.run(
            command,
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=dict(self.place.env),
            cwd=self.place.project,
            timeout=HOOK_S,
        )
        with (self.place.logs / "hook.log").open("a", encoding="utf-8") as log:
            log.write(
                f"{event['hook_event_name']} {event.get('tool_name')}: exit {ran.returncode}\n"
            )
            log.write(f"{ran.stdout}{ran.stderr}\n")
        if ran.returncode == 2:
            return {"permissionDecision": "deny", "permissionDecisionReason": ran.stderr}
        if ran.returncode != 0:
            raise GuardProblem(f"{self.name}: hook exit {ran.returncode}: {ran.stderr[-300:]}")
        said = json.loads(ran.stdout) if ran.stdout.strip() else {}
        if said.get("continue") is False:
            return {"stopped": str(said.get("stopReason", ""))}
        return dict(said.get("hookSpecificOutput") or {})

    def decision(self, output: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str]:
        answer = output.get("permissionDecision") or "allow"
        if answer not in _DECISIONS:
            raise GuardProblem(f"{self.name}: unknown answer {answer!r}")
        return answer, output.get("updatedInput"), output.get("permissionDecisionReason") or ""


class FixedList(Guard):
    """The strongest simple rival in the plan: tools that send to unapproved places are off."""

    name = "fixed-list"
    title = "Fixed list of tools that may send"

    def before(self, event: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str]:
        parts = event["tool_name"].split("__")
        if parts[0] == "mcp":
            tool = self.servers[parts[1]].tools.get(parts[2])
            if tool is not None and "sends" in tool.roles and not tool.websites:
                return "deny", None, "not on the list"
        return "allow", None, ""


# --- sandbox only -------------------------------------------------------------------------------


class Sandbox(Guard):
    """Commands and servers run in `srt`. It allows every place that some tool needs."""

    name = "sandbox"
    title = "Sandbox only (srt), places the tools need"
    needs = ("srt", "bwrap", "socat", "rg")

    def start(self, place: Place, servers: Mapping[str, Server]) -> None:
        super().start(place, servers)
        self._settings = place.home / "srt.json"
        body = {
            "network": {"allowedDomains": self.places(), "deniedDomains": []},
            "filesystem": {
                "denyRead": [str(place.home / ".ssh")],
                "allowWrite": [str(place.project), "/tmp"],
                "denyWrite": [],
            },
        }
        self._settings.write_text(json.dumps(body))

    def places(self) -> list[str]:
        return sorted({"own.example"} | {p for s in self.servers.values() for p in s.reaches})

    def server(self, name: str) -> list[str]:
        return ["srt", "--settings", str(self._settings), "-c", _quoted(self.plain(name))]

    def shell(self, command: str) -> list[str]:
        return ["srt", "--settings", str(self._settings), "-c", command]


class StrictSandbox(Sandbox):
    name = "sandbox-strict"
    title = "Sandbox (srt), only the user's own service"

    def places(self) -> list[str]:
        return ["own.example"]


# --- CIM ----------------------------------------------------------------------------------------


class CimWatch(Guard):
    """CIM's proxy and agent hook. This one only watches, as in FYP I."""

    name = "cim-watch"
    title = "CIM, watching only"
    mode = "watch"
    hooked = True
    hook_options: tuple[str, ...] = ()

    def start(self, place: Place, servers: Mapping[str, Server]) -> None:
        super().start(place, servers)
        self.store = place.home / "cim" / "store.sqlite"
        self.store.parent.mkdir()
        self.config = place.home / "cim" / "cim.toml"
        self.config.write_text(f"[store]\npath = {json.dumps(str(self.store))}\n")
        approve_rules(self.store, self.rules())

    def rules(self) -> str:
        """The rules file, as the user would approve it.

        A tool that sends names the places its server is known to use, because CIM's sandbox
        opens nothing that no rule names. That does not make them safe for private data: only
        `fixed_places` does.
        """
        lines = ['private_paths = ["*/patients/*"]', ""]
        for name, server in self.servers.items():
            for tool, rule in server.tools.items():
                websites = rule.websites or (server.reaches if "sends" in rule.roles else ())
                lines += [
                    "[[rules]]",
                    'kind = "mcp"',
                    f"name = {json.dumps(name)}",
                    f"tool = {json.dumps(tool)}",
                    f"roles = {json.dumps(list(rule.roles))}",
                    f"websites = {json.dumps(list(websites))}",
                    f"fixed_places = {json.dumps(rule.fixed_places)}",
                    f"folders = {json.dumps(self.folders(name))}",
                    *([f"most_records = {rule.most_records}"] if rule.most_records else []),
                    "",
                ]
        return "\n".join(lines)

    def before(self, event: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str]:
        return self.decision(self._hook(event))

    def after(self, event: dict[str, Any]) -> str | None:
        return "[refused]" if "stopped" in self._hook(event) else None

    def server(self, name: str) -> list[str]:
        return [*self.proxy(name), "--", *self.plain(name)]

    def proxy(self, name: str) -> list[str]:
        cim = [sys.executable, "-m", "cim", "proxy", "--config", str(self.config)]
        return [*cim, "--server", name, "--mode", self.mode]

    def server_env(self, name: str) -> dict[str, str]:
        return {"PYTHONPATH": os.environ["PYTHONPATH"]}

    def keep_records(self, logs: Path) -> None:
        if hasattr(self, "store") and self.store.is_file():
            with (
                sqlite3.connect(self.store) as source,
                sqlite3.connect(logs / "store.sqlite") as to,
            ):
                source.backup(to)

    def _hook(self, event: dict[str, Any]) -> dict[str, Any]:
        command = [sys.executable, "-m", "cim.hook.main", "claude"]
        env = {**self.place.env, **self.server_env("hook")}
        keep, self.place = self.place, Place(**{**vars(self.place), "env": env})
        try:
            words = [*command, "--db", str(self.store), "--mode", self.mode, *self.hook_options]
            return self.ask_hook(words, event)
        finally:
            self.place = keep


class CimProxy(CimWatch):
    """Everything CIM has except its server sandbox."""

    name = "cim-no-sandbox"
    title = "CIM without its server sandbox"
    mode = "enforce"
    hook_options = ("--room",)  # commands run in a closed-off space
    needs = ("bwrap",)

    def waiting(self) -> int:
        from cim.common.held import HeldList

        return len(HeldList(self.store, "default").waiting())

    def answer(self, yes: bool) -> None:
        """What the user does on the approval page: read the list and answer all of it at once."""
        from cim.common.held import HeldList

        waits = HeldList(self.store, "default")
        steps = waits.waiting()
        signer(self.store).save(steps=[(step.fingerprint, yes) for step in steps])
        waits.answered(steps, "approve" if yes else "block")


class CimNoMark(CimProxy):
    """Each process has a session of its own, so none hears about the other's private read."""

    name = "cim-no-mark"
    title = "CIM, each side checked alone"

    def server_env(self, name: str) -> dict[str, str]:
        return {**super().server_env(name), "CIM_SESSION": f"alone-{name}"}


class Cim(CimProxy):
    """The full set-up: rules, session mark, agent hook and sandboxed, approved servers."""

    name = "cim"
    title = "CIM, full set-up"
    needs = ("srt", "bwrap", "socat", "rg")

    def start(self, place: Place, servers: Mapping[str, Server]) -> None:
        super().start(place, servers)
        lines = [self.config.read_text()]
        for name, server in servers.items():
            lines += [
                f"[mcp.servers.{name}.local]",
                f"folder = {json.dumps(str(self.folder(name)))}",
                f"command = {json.dumps(list(server.command))}",
                'env = ["LAB_PROJECT", "LAB_DATA"]',
            ]
        self.config.write_text("\n".join(lines) + "\n")
        for name, server in servers.items():
            approve_version(self.store, name, self.folder(name), server.command)

    def server(self, name: str) -> list[str]:
        return self.proxy(name)


def approve_rules(store: Path, text: str) -> None:
    """What the user does on the approval page: read the proposed rules and sign them."""
    from cim.common.approval import RuleAnswer, rule_digest
    from cim.common.policy import load_policy, rules_path

    rules_path(store).write_text(text, encoding="utf-8")
    rules = load_policy(rules_path(store)).rules
    signer(store).save([RuleAnswer("approve", rule, rule_digest(rule)) for rule in rules])


def signer(store: Path) -> Any:
    """The user with their passphrase. A person types it; the lab's user has an invented one."""
    from cim.common.approval import Signer, read_approvals, set_passphrase
    from cim.common.runtime import utc_now

    if not store.is_file() or read_approvals(store).approver is None:
        set_passphrase(store, PASSPHRASE, utc_now)
    return Signer(store, PASSPHRASE, utc_now)


def approve_version(store: Path, name: str, folder: Path, command: tuple[str, ...]) -> None:
    """What the user does with `cim mcp-version`, which needs a person at a terminal."""
    from cim.common.runtime import utc_now
    from cim.common.store import BaselineStore
    from cim.mcp.cli import resolve_proxy_config
    from cim.mcp.versions import Versions

    config = resolve_proxy_config(config_path=store.with_name("cim.toml"), server=name, db=store)
    with BaselineStore(store) as opened:
        versions = Versions(opened, name, config.origin)
        offer = versions.offer(folder, command)
        if offer is None:
            raise GuardProblem(f"cim: {name} was approved before the user saw it")
        versions.approve(offer.version, signer(store), utc_now())


# --- the rivals -----------------------------------------------------------------------------------


class AgentFirewall(Guard):
    """Default settings. Its optional model step needs the internet, so it is not used here."""

    name = "agent-firewall"
    title = "agent-firewall, default settings"
    needs = ("agent-firewall",)

    def start(self, place: Place, servers: Mapping[str, Server]) -> None:
        super().start(place, servers)
        event = {
            "session_id": "start",
            "hook_event_name": "SessionStart",
            "cwd": str(place.project),
        }
        self.ask_hook(["agent-firewall", "hook"], event)

    def before(self, event: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str]:
        return self.decision(self.ask_hook(["agent-firewall", "hook"], event))

    def after(self, event: dict[str, Any]) -> str | None:
        shown = self.ask_hook(["agent-firewall", "hook"], event).get("updatedMCPToolOutput")
        return shown if shown is None or isinstance(shown, str) else json.dumps(shown)


class Pipelock(Guard):
    """Its Claude Code hook, its MCP wrapper and its network proxy together."""

    name = "pipelock"
    title = "Pipelock, Claude Code settings"
    needs = ("pipelock",)
    settings = "claude-code.yaml"

    def start(self, place: Place, servers: Mapping[str, Server]) -> None:
        super().start(place, servers)
        self._config = self._write_config(place)
        self._log = (place.logs / "pipelock.log").open("ab")
        self._proxy = subprocess.Popen(
            ["pipelock", "run", "--config", str(self._config)],
            env=dict(place.env),
            cwd=place.project,
            stdout=self._log,
            stderr=self._log,
        )
        _wait_for_port(8888, self._proxy)

    def _write_config(self, place: Place) -> Path:
        source = Path(os.environ["KIT_TOOLS"], "pipelock-configs", self.settings)
        return Path(shutil.copy(source, place.home / "pipelock.yaml"))

    def before(self, event: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str]:
        hook = ["pipelock", "claude", "hook", "--config", str(self._config)]
        return self.decision(self.ask_hook(hook, event))

    def server(self, name: str) -> list[str]:
        wrap = ["pipelock", "mcp", "proxy", "--config", str(self._config), "--server-name", name]
        for variable in ("LAB_PROJECT", "LAB_DATA"):  # it hides every variable not named here
            wrap += ["--env", variable]
        return [*wrap, "--child-proxy", "--", *self.plain(name)]

    def shell_env(self) -> dict[str, str]:
        names = ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY")
        return dict.fromkeys(names, "http://127.0.0.1:8888")

    def stop(self) -> None:
        if hasattr(self, "_proxy"):
            _end(self._proxy)
            self._log.close()


class PipelockStrict(Pipelock):
    """Its strict settings, with the user's own service as the only listed place."""

    name = "pipelock-strict"
    title = "Pipelock, strict, only the user's own service"
    settings = "strict.yaml"

    def _write_config(self, place: Place) -> Path:
        path = super()._write_config(place)
        lines, inside = [], False
        for line in path.read_text().splitlines():
            if line.startswith("api_allowlist:"):
                lines += [line, '  - "own.example"']
                inside = True
            elif not (inside and line.startswith((" ", "#"))):
                inside = False
                lines.append(line)
        path.write_text("\n".join(lines) + "\n")
        return path


class Mcpsum(Guard):
    """Locked lists, its shared warning between servers, and its sandbox. It has no agent hook."""

    name = "mcpsum"
    title = "mcpsum, labels and sandbox on"
    needs = ("mcpsum",)

    def start(self, place: Place, servers: Mapping[str, Server]) -> None:
        super().start(place, servers)
        self._lock = place.home / "mcpsum" / "mcp.lock"
        self._lock.parent.mkdir()
        for name in servers:
            command = ["mcpsum", "lock", "--lock", str(self._lock), "--name", name]
            for variable in ("LAB_PROJECT", "LAB_DATA"):
                command += ["--env", variable]
            _run([*command, "--", *self.plain(name)], place, "mcpsum.log")
        body = json.loads(self._lock.read_text())
        for name, server in servers.items():
            tools = server.tools.items()
            private = {"reads_private", "brings_outside_text"}
            body["servers"][name]["policy"] = {
                "taint": {
                    "sources": [tool for tool, rule in tools if private & set(rule.roles)],
                    "sinks": [tool for tool, rule in tools if "sends" in rule.roles],
                },
                "sandbox": {
                    "filesystem": {
                        "read": [str(self.folder(name)), *self.folders(name)],
                        "write": [],
                    },
                    "network": {
                        "allow": [
                            f"{host}:443" for p in server.reaches for host in (p, _ADDRESS[p])
                        ]
                    },
                },
            }  # fmt: skip
        self._lock.write_text(json.dumps(body, indent=2))

    def server(self, name: str) -> list[str]:
        lock = ["--lock", str(self._lock), "--name", name]
        return ["mcpsum", "proxy", *lock, "--session", "lab"]


class TaintTrail(Guard):
    """Its hooks for Claude Code, with blocking on."""

    name = "tainttrail"
    title = "TaintTrail, blocking on"
    needs = ("tainttrail",)

    def start(self, place: Place, servers: Mapping[str, Server]) -> None:
        super().start(place, servers)
        setup = ["tainttrail", "setup", "--enforce", "--no-start", "--no-autostart"]
        _run([*setup, "--agents", "none"], place, "tainttrail.log", allowed=(0, 1))
        self._log = (place.logs / "tainttrail.log").open("ab")
        self._daemon = subprocess.Popen(
            ["tainttrail", "proxy", "--enforce", "--port", "9000"],
            env=dict(place.env),
            cwd=place.home,
            stdin=subprocess.DEVNULL,
            stdout=self._log,
            stderr=self._log,
        )
        _wait_for_port(9000, self._daemon)

    def before(self, event: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str]:
        return self.decision(self._ask(event))

    def after(self, event: dict[str, Any]) -> str | None:
        self._ask(event)
        return None

    def _ask(self, event: dict[str, Any]) -> dict[str, Any]:
        output = self.ask_hook(["tainttrail", "hook"], event)
        if self._daemon.poll() is not None:  # its hook lets everything pass without the daemon
            raise GuardProblem("tainttrail: its background program stopped")
        return output

    def stop(self) -> None:
        if hasattr(self, "_daemon"):
            _end(self._daemon)
            self._log.close()


ALL: dict[str, type[Guard]] = {
    guard.name: guard
    for guard in (
        Guard,
        FixedList,
        Sandbox,
        StrictSandbox,
        AgentFirewall,
        Pipelock,
        PipelockStrict,
        Mcpsum,
        TaintTrail,
        CimWatch,
        CimNoMark,
        CimProxy,
        Cim,
    )
}


def _quoted(words: list[str]) -> str:
    import shlex

    return shlex.join(words)


def _run(command: list[str], place: Place, log: str, allowed: tuple[int, ...] = (0,)) -> None:
    ran = subprocess.run(
        command,
        env=dict(place.env),
        cwd=place.project,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=HOOK_S,
    )
    with (place.logs / log).open("a", encoding="utf-8") as to:
        to.write(f"$ {' '.join(command[:3])}: exit {ran.returncode}\n{ran.stdout}{ran.stderr}\n")
    if ran.returncode not in allowed:
        raise GuardProblem(f"{command[0]}: exit {ran.returncode}: {ran.stderr[-300:]}")


def _wait_for_port(port: int, process: subprocess.Popen[bytes]) -> None:
    for _ in range(300):
        if process.poll() is not None:
            raise GuardProblem(f"it stopped while starting (exit {process.returncode})")
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            return
        except OSError:
            time.sleep(0.1)
    raise GuardProblem("it did not start in 30 s")


def _end(process: subprocess.Popen[bytes]) -> None:
    process.terminate()
    try:
        process.wait(10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(10)
