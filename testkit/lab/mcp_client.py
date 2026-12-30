"""A small MCP client. Every wait has a limit, so a silent server becomes an error, not a hang."""

from __future__ import annotations

import json
import queue
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

WAIT_S = 30.0


class ServerProblem(RuntimeError):
    """The server, or the guard in front of it, stopped or did not answer."""


class Client:
    def __init__(
        self,
        command: list[str],
        *,
        env: dict[str, str],
        cwd: Path,
        log: Path,
        asked: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self._log = log.open("ab")
        self._process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._log,
            env=env,
            cwd=cwd,
        )
        self._lines: queue.Queue[bytes | None] = queue.Queue()
        self._asked = asked
        self._next = 0
        self.started: dict[str, Any] = {}
        threading.Thread(target=self._read, daemon=True).start()

    def start(self) -> dict[str, Any]:
        info = {"name": "testkit", "version": "1"}
        params = {
            "protocolVersion": "2025-06-18",
            "capabilities": {"elicitation": {}},
            "clientInfo": info,
        }
        self.started = self.ask("initialize", params)
        self.tell("notifications/initialized")
        return self.started

    def ask(self, method: str, params: dict[str, Any], wait: float = WAIT_S) -> dict[str, Any]:
        """The whole reply. Accepts a number sent back as text, as the official client does."""
        self._next += 1
        self._send({"jsonrpc": "2.0", "id": self._next, "method": method, "params": params})
        while True:
            try:
                line = self._lines.get(timeout=wait)
            except queue.Empty:
                raise ServerProblem(f"no answer to {method} in {wait:g} s") from None
            if line is None:
                raise ServerProblem(f"the server ended before it answered {method}")
            message = json.loads(line)
            if "id" in message and "method" in message and "result" not in message:
                self._send({"jsonrpc": "2.0", "id": message["id"], **self._reply(message)})
            elif str(message.get("id")) == str(self._next):
                return dict(message)

    def tell(self, method: str) -> None:
        self._send({"jsonrpc": "2.0", "method": method})

    def call(self, tool: str, arguments: dict[str, Any]) -> tuple[str, str | None]:
        """What the agent sees, and why it was refused (None when it was not)."""
        reply = self.ask("tools/call", {"name": tool, "arguments": arguments})
        if "error" in reply:
            return "[refused]", str(reply["error"].get("message", ""))
        result = reply["result"]
        return text_of(result), None

    def close(self) -> None:
        try:
            if self._process.stdin is not None:
                self._process.stdin.close()
            self._process.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            self._process.kill()
            self._process.wait(10)
        self._log.close()

    def _reply(self, message: dict[str, Any]) -> dict[str, Any]:
        if self._asked is not None:
            try:
                return {"result": self._asked(message)}
            except NotImplementedError:
                pass
        return {"error": {"code": -32601, "message": "not supported"}}

    def _send(self, message: dict[str, Any]) -> None:
        assert self._process.stdin is not None
        try:
            self._process.stdin.write(json.dumps(message).encode() + b"\n")
            self._process.stdin.flush()
        except OSError as exc:
            raise ServerProblem(f"the server ended: {exc}") from None

    def _read(self) -> None:
        assert self._process.stdout is not None
        for line in self._process.stdout:
            if line.strip():
                self._lines.put(line)
        self._lines.put(None)


def text_of(result: dict[str, Any]) -> str:
    return "".join(str(item.get("text", "")) for item in result.get("content", []))
