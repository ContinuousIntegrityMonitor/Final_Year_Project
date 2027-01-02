"""Blocking mode: check every MCP message before it is passed on (T-29 part 1, ADR-012).

``Guard`` looks at one message at a time and says what may go through. It does no forwarding
and no recording itself; the proxy and the HTTP gateway do both, so the rules are the same for
a local and a remote server.

What it holds back:

- a tool, prompt or resource that is new or differs from what was approved, or is listed twice
- start-up text that differs from what was approved, and prompt text that changed
- a call to a tool that is held or was never listed
- a server that uses the user's model (sampling) or questions the user (elicitation), asked in
  the old way (its own request) or the new one (a result marked ``input_required``)
- anything CIM cannot read or cannot match to a request, because a client might read it
- in enforcing mode, what ``cim.mcp.sending`` holds: a call outside the approved rules, sending
  after a private read, and a known password or key on its way out (T-29 part 2, ADR-015)

The first version seen is trusted, as in watching mode. When a check itself fails, the message
is held. The text of a refusal never repeats words chosen by the server: the agent reads it.
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Literal, Protocol

from cim.common.wording import held_text
from cim.mcp.framing import Direction
from cim.mcp.inventory import entry_digest
from cim.mcp.sending import SendRules

Part = Literal["tools", "prompts", "resources", "resource_templates", "startup", "prompt_text"]
Entries = Mapping[str, Any]

BLOCKED_ERROR = -32000
MAX_PAGES = 200  # pages of one list; a server that never finishes is refused
_MAX_MARKERS = 1000  # page markers remembered, oldest dropped first
_NAME_LIMIT = 200
_REPLACED_ARGUMENT = 4  # a shorter argument also occurs in ordinary text, so it is not replaced

# request -> (part, field of the result that holds the entries, field that names an entry)
_LISTS: dict[str, tuple[Part, str, str]] = {
    "tools/list": ("tools", "tools", "name"),
    "prompts/list": ("prompts", "prompts", "name"),
    "resources/list": ("resources", "resources", "uri"),
    "resources/templates/list": ("resource_templates", "resourceTemplates", "uriTemplate"),
}
# Requests whose answer gives the agent data, and not only names of things.
_GIVES_DATA = frozenset({"tools/call", "resources/read", "prompts/get", "tasks/result"})
_STARTUP = frozenset({"initialize", "server/discover"})
_SERVER_MAY_ASK = frozenset({"ping", "roots/list"})
_ENVELOPE = frozenset({"jsonrpc", "id", "method", "params", "result", "error"})
_ASK_USER_ERROR = -32042  # protocol 2025-11-25: "open this address first"
_SERVER_INFO = "io.modelcontextprotocol/serverInfo"

REASONS: dict[str, str] = {
    "unreadable": "a message that could not be read",
    "mixed": "a message that is both a request and a reply",
    "unmatched": "a reply that matches no request",
    "duplicate_id": "a request number that is already in use",
    "changed": "something that changed after it was approved",
    "new": "something that was added after the server was approved",
    "duplicate": "a name that is listed more than once",
    "bad_entry": "a list with an entry that is not usable",
    "endless": "a list that does not end",
    "not_listed": "a tool that is not on the approved list",
    "server_asks": "a request from the server to use the model or question the user",
    "not_recorded": "a message that CIM could not record",
    "check_failed": "a message that CIM could not check",
    "no_rule": "a tool that has no approved rule",
    "bad_rules": "a call, because the rules file could not be read",
    "rule_changed": "a tool that changed after its rule was approved",
    "new_place": "a call to a place that is not approved",
    "new_folder": "a call that uses a folder that is not approved",
    "undeclared": "a call that does something neither the user nor the tool's maker mentioned",
    "send_after_private_read": "a call that could send private data that was read earlier",
    "known_secret": "a message that contains a password or key",
    "too_many_records": "an answer with more private records than your rule allows",
}


@dataclass(frozen=True)
class Blocked:
    """One thing that was held back, for the record. Holds no message text."""

    direction: Direction
    reason: str
    subject: str  # the tool, prompt or method it is about, cleaned; "" when unknown
    sha256: str
    size: int
    step: str = ""  # the digest under which it waits for the user


@dataclass
class Verdict:
    """What to do with one message. ``None`` means: pass nothing on."""

    forward: bytes | None = None
    answer: bytes | None = None  # goes back to the side the message came from
    blocked: list[Blocked] = field(default_factory=list)


class Approvals(Protocol):
    """Where approved versions are kept."""

    def load(self, part: Part) -> dict[str, str] | None:
        """Digest per name, or None when nothing of this part was ever approved."""

    def trust_first(self, part: Part, entries: Entries) -> None:
        """Keep the first version seen. Must be safely stored when it returns."""

    def hold(self, part: Part, entries: Entries) -> None:
        """Keep a version that waits for the user's approval."""


class Unreadable(ValueError):
    """The text is not a message that every client would read the same way."""


@dataclass
class _Pending:
    method: str
    params: dict[str, Any]


@dataclass
class _Listing:
    """One list, which may arrive in several pages."""

    entries: dict[str, Any] = field(default_factory=dict)
    seen: set[str] = field(default_factory=set)
    pages: int = 0
    held: bool = False
    whole: bool = True  # False: it began before CIM was watching

    def next_page(self) -> _Listing:
        return replace(self, entries=dict(self.entries), seen=set(self.seen))


_Key = tuple[str, str, int | str]  # session, type of the id, id: 5, "5" and true stay apart


def read_message(raw: bytes) -> Any:
    """Parse strictly. What two parsers could read differently is refused."""

    def no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        found = dict(pairs)
        if len(found) != len(pairs):
            raise Unreadable("a key is repeated")
        return found

    def number(text: str) -> float:
        value = float(text)
        if not math.isfinite(value):
            raise Unreadable("a number is out of range")
        return value

    try:
        return json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=no_repeats,
            parse_float=number,
            parse_constant=number,
        )
    except Unreadable:
        raise
    except (ValueError, RecursionError) as exc:
        raise Unreadable(type(exc).__name__) from None


def write_message(value: Any) -> bytes:
    """One line of plain ASCII, so no character in it can be taken for a line or event end."""
    return (json.dumps(value, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def _same_bytes_are_safe(raw: bytes) -> bool:
    return all(32 <= byte < 127 for byte in raw.rstrip(b"\r\n"))


def _wire(raw: bytes, value: Any) -> bytes:
    return raw if _same_bytes_are_safe(raw) else write_message(value)


def _clean(value: object) -> str:
    text = str(value).encode("utf-8", "replace").decode("utf-8")
    return "".join(c if c.isprintable() else "?" for c in text)[:_NAME_LIMIT]


def _is_id(value: object) -> bool:
    return isinstance(value, int | str) and not isinstance(value, bool)


def refusal(message_id: Any, reason: str, number: int | None = None) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": message_id,
        "error": {
            "code": BLOCKED_ERROR,
            "message": held_text(REASONS[reason], number, "Blocked"),
        },
    }


class _Refuse(Exception):
    """This message must not pass."""

    def __init__(
        self, reason: str, subject: object = "", number: int | None = None, step: str = ""
    ) -> None:
        super().__init__(reason)
        self.step = step
        self.number = number  # in the list of steps that wait for the user
        self.reason = reason
        self.subject = _clean(subject)


class Guard:
    """The checks for one server. Safe to use from several threads."""

    def __init__(self, approvals: Approvals, rules: SendRules | None = None) -> None:
        self._store = approvals
        self._rules = rules
        self._lock = threading.RLock()
        self._approved: dict[Part, dict[str, str]] = {}
        self._held: dict[Part, dict[str, str]] = {}  # name -> digest of the version offered
        self._first: dict[Part, dict[str, str]] = {}  # seen in a first list that is not finished
        self._pending: dict[_Key, _Pending] = {}
        # Keyed by the server's page marker, not by session: the 2026-07-28 protocol has none.
        self._listings: dict[tuple[str, str], _Listing] = {}  # (method, marker) -> so far
        self._reread: set[Part] = set()  # parts already read again for the current message

    # --- client to server -------------------------------------------------------------------

    def client(self, raw: bytes, session: str = "") -> Verdict:
        """Check a message from the client. A batch passes whole or not at all."""
        with self._lock:
            self._reread.clear()
            try:
                value = read_message(raw)
                items = value if isinstance(value, list) else [value]
                if not items or not all(isinstance(item, dict) for item in items):
                    raise Unreadable("not a message")
            except Unreadable:
                return self._refuse_client(raw, [], "unreadable", "")
            added: list[_Key] = []
            try:
                for item in items:
                    self._client_message(item, session, added)
            except _Refuse as no:
                self._drop(added)
                return self._refuse_client(raw, items, no.reason, no.subject, value, no)
            except Exception:  # noqa: BLE001 — a failed check holds the message
                self._drop(added)
                return self._refuse_client(raw, items, "check_failed", "", value)
            return Verdict(forward=_wire(raw, value))

    def withdraw(self, raw: bytes, session: str, reason: str) -> Verdict:
        """Refuse a client message that had already passed ``client``."""
        with self._lock:
            value = read_message(raw)
            items = value if isinstance(value, list) else [value]
            self._drop([_key(session, i["id"]) for i in items if "method" in i and "id" in i])
            return self._refuse_client(raw, items, reason, "", value)

    def unanswered(self, raw: bytes, session: str) -> list[Any]:
        """The ids in this client message that still wait for a reply. They stop waiting."""
        with self._lock:
            value = read_message(raw)
            items = value if isinstance(value, list) else [value]
            ids = [i["id"] for i in items if "method" in i and "id" in i]
            waiting = [i for i in ids if _key(session, i) in self._pending]
            self._drop([_key(session, i) for i in waiting])
            return waiting

    def _client_message(self, body: dict[str, Any], session: str, added: list[_Key]) -> None:
        _check_envelope(body)
        if "method" not in body:
            self._check_rules(body)
            return  # an answer to something the server was allowed to ask
        method = body["method"]
        if not isinstance(method, str) or "result" in body or "error" in body:
            raise _Refuse("mixed")
        params = body.get("params")
        if params is not None and not isinstance(params, dict):
            raise _Refuse("unreadable", method)
        asked = params or {}
        if method == "tools/call":
            self._check_call(asked.get("name"))
        elif method == "prompts/get":
            self._check_held("prompts", asked.get("name"))
        elif method == "resources/read":
            self._check_held("resources", asked.get("uri"))
        self._check_rules(body)
        if "id" not in body:
            return
        if not _is_id(body["id"]):
            raise _Refuse("unreadable", method)
        key = _key(session, body["id"])
        if key in self._pending:
            raise _Refuse("duplicate_id", method)
        self._pending[key] = _Pending(method, asked)
        added.append(key)

    def _check_rules(self, body: dict[str, Any]) -> None:
        held = self._rules.client(body, self._version) if self._rules is not None else None
        if held is not None:
            raise _Refuse(held.reason, held.subject, held.number, held.step)

    def _version(self, tool: str | None) -> str | None:
        """The digest a rule is tied to: of one tool, or of the whole tool list."""
        tools = self._approved_part("tools") or {}
        return entry_digest(tools) if tool is None else tools.get(tool)

    def _check_call(self, name: object) -> None:
        if not isinstance(name, str) or not name:
            raise _Refuse("not_listed")
        self._check_held("tools", name)
        if name not in (self._approved_part("tools") or {}):
            if name not in (self._approved_part("tools", again=True) or {}):
                raise _Refuse("not_listed", name)

    def _check_held(self, part: Part, name: object) -> None:
        offered = self._held.get(part, {}).get(name) if isinstance(name, str) else None
        if offered is None:
            return
        assert isinstance(name, str)
        if (self._approved_part(part, again=True) or {}).get(name) != offered:
            raise _Refuse("changed", name)
        del self._held[part][name]  # approved since

    @staticmethod
    def _refuse_client(
        raw: bytes,
        items: list[Any],
        reason: str,
        subject: str,
        value: Any = None,
        no: _Refuse | None = None,
    ) -> Verdict:
        number, step = (no.number, no.step) if no is not None else (None, "")
        replies = [
            refusal(item["id"] if _is_id(item["id"]) else None, reason, number)
            for item in items
            if "method" in item and "id" in item
        ]
        if not items:
            replies = [refusal(None, reason)]  # nobody can tell which request it was
        answer = replies if isinstance(value, list) else replies[0] if replies else None
        return Verdict(
            answer=write_message(answer) if answer else None,
            blocked=[replace(_blocked("client_to_server", reason, subject, raw), step=step)],
        )

    # --- server to client -------------------------------------------------------------------

    def server(self, raw: bytes, session: str = "") -> Verdict:
        """Check a message from the server. Each message of a batch is judged on its own."""
        with self._lock:
            self._reread.clear()
            verdict = Verdict()
            try:
                value = read_message(raw)
                items = value if isinstance(value, list) else [value]
                if not items:
                    raise Unreadable("an empty batch")
            except Unreadable:
                verdict.blocked.append(_blocked("server_to_client", "unreadable", "", raw))
                return verdict
            passed: list[Any] = []
            answers: list[Any] = []
            for item in items:
                try:
                    if not isinstance(item, dict):
                        raise _Refuse("unreadable")
                    passed.append(self._server_message(item, session, verdict, raw))
                except Exception as exc:  # noqa: BLE001 — a failed check holds the message
                    no = exc if isinstance(exc, _Refuse) else _Refuse("check_failed")
                    told = _blocked("server_to_client", no.reason, no.subject, raw)
                    verdict.blocked.append(replace(told, step=no.step))
                    self._settle(item, session, no, passed, answers)
            if len(passed) == len(items) and all(
                a is b for a, b in zip(passed, items, strict=True)
            ):
                verdict.forward = _wire(raw, value)
            elif passed:
                verdict.forward = write_message(passed if isinstance(value, list) else passed[0])
            if answers:
                verdict.answer = write_message(answers if isinstance(value, list) else answers[0])
            return verdict

    def close(self) -> None:
        """At the end of a session."""
        if self._rules is not None:
            self._rules.close()

    def forget(self, session: str) -> None:
        """A session that lives for one HTTP request is over."""
        with self._lock:
            self._drop([key for key in self._pending if key[0] == session])

    def _settle(
        self, item: Any, session: str, no: _Refuse, passed: list[Any], answers: list[Any]
    ) -> None:
        """Tell whoever waits: the client gets an error for its request, the server for its own."""
        if not isinstance(item, dict) or "id" not in item:
            return
        message_id = item["id"]
        for key in [k for k in self._pending if k[0] == session and str(k[2]) == str(message_id)]:
            del self._pending[key]
            passed.append(refusal(key[2], no.reason, no.number))
            return
        if isinstance(item.get("method"), str) and _is_id(message_id):
            answers.append(refusal(message_id, no.reason))

    def _server_message(
        self, body: dict[str, Any], session: str, verdict: Verdict, raw: bytes
    ) -> dict[str, Any]:
        _check_envelope(body)
        if self._rules is not None:
            self._rules.server(body)
        if "method" in body:
            method = body["method"]
            if not isinstance(method, str) or "result" in body or "error" in body:
                raise _Refuse("mixed")
            if "id" in body:
                if method not in _SERVER_MAY_ASK or not _is_id(body["id"]):
                    raise _Refuse("server_asks", method)
            elif not method.startswith("notifications/"):
                raise _Refuse("server_asks", method)
            return body
        if ("result" in body) == ("error" in body):
            raise _Refuse("unreadable")
        key = _key(session, body["id"]) if _is_id(body.get("id")) else None
        pending = self._pending.get(key) if key is not None else None
        if key is None or pending is None:
            raise _Refuse("unmatched")
        # Still waiting while it is checked: a refusal must reach the client under this id.
        checked = self._reply(body, pending, verdict, raw)
        del self._pending[key]
        return checked

    def _reply(
        self, body: dict[str, Any], pending: _Pending, verdict: Verdict, raw: bytes
    ) -> dict[str, Any]:
        method = pending.method
        if "error" in body:
            error = body["error"]
            if isinstance(error, dict) and error.get("code") == _ASK_USER_ERROR:
                raise _Refuse("server_asks", method)
            return body
        result = body["result"]
        if not isinstance(result, dict):
            raise _Refuse("unreadable", method)
        if method in _GIVES_DATA and self._rules is not None:
            held = self._rules.reply(method, pending.params, result, self._version)
            if held is not None:
                raise _Refuse(held.reason, held.subject, held.number, held.step)
        _no_lookalike(result, {"inputRequests", "resultType", "instructions"}, method)
        if "inputRequests" in result or result.get("resultType") == "input_required":
            _check_questions(result, method)
            return body
        blocked: list[_Refuse] = []
        if method in _LISTS:
            checked = self._list(result, pending, blocked)
        elif method in _STARTUP:
            checked = self._startup(result, blocked)
        elif method == "prompts/get":
            self._prompt_text(result, pending.params)
            checked = result
        else:
            checked = result
        verdict.blocked += [
            _blocked("server_to_client", no.reason, no.subject, raw) for no in blocked
        ]
        return body if checked is result else {**body, "result": checked}

    def _list(
        self,
        result: dict[str, Any],
        pending: _Pending,
        blocked: list[_Refuse],
    ) -> dict[str, Any]:
        """The list without the entries that are not approved."""
        part, field_name, id_name = _LISTS[pending.method]
        _no_lookalike(result, {field_name, "nextCursor"}, pending.method)
        items = result.get(field_name)
        cursor = result.get("nextCursor")
        if not isinstance(items, list) or not (cursor is None or isinstance(cursor, str)):
            raise _Refuse("bad_entry", pending.method)
        asked = pending.params.get("cursor")
        before = self._listings.get((pending.method, str(asked))) if asked else _Listing()
        listing = before.next_page() if before is not None else _Listing(whole=False)
        listing.pages += 1
        if listing.pages > MAX_PAGES:
            raise _Refuse("endless", pending.method)

        names = [_entry_name(item, id_name) for item in items]
        good: list[tuple[str, Any]] = []
        for name, item in zip(names, items, strict=True):
            if name is None:
                blocked.append(_Refuse("bad_entry", pending.method))
            elif names.count(name) > 1 or name in listing.seen:
                blocked.append(_Refuse("duplicate", name))
                self._held.setdefault(part, {})[name] = ""  # no version of it can be approved
            else:
                good.append((name, item))
        listing.seen.update(name for name in names if name is not None)
        listing.entries.update(good)
        kept = [item for name, item in good if self._entry_passes(part, name, item, blocked)]
        listing.held = listing.held or bool(blocked)
        if cursor:
            self._listings.pop((pending.method, cursor), None)
            self._listings[(pending.method, cursor)] = listing
            if len(self._listings) > _MAX_MARKERS:
                del self._listings[next(iter(self._listings))]
        else:
            kept = self._list_finished(part, listing, good, kept, blocked)
        return result if len(kept) == len(items) else {**result, field_name: kept}

    def _entry_passes(self, part: Part, name: str, item: Any, blocked: list[_Refuse]) -> bool:
        digest = entry_digest(item)
        approved = self._approved_part(part)
        known = self._first.setdefault(part, {}) if approved is None else approved
        if approved is None:
            known.setdefault(name, digest)
        elif known.get(name) != digest:
            known = self._approved_part(part, again=True) or {}  # approved a moment ago?
        held = self._held.setdefault(part, {})
        if known.get(name) == digest:
            held.pop(name, None)
            return True
        held[name] = digest
        blocked.append(_Refuse("changed" if name in known else "new", name))
        return False

    def _list_finished(
        self,
        part: Part,
        listing: _Listing,
        good: list[tuple[str, Any]],
        kept: list[Any],
        blocked: list[_Refuse],
    ) -> list[Any]:
        if self._approved_part(part) is None:
            if not listing.whole:
                raise _Refuse("not_listed")  # its first pages are unknown, so ask again
            first = self._first.get(part, {})
            self._store.trust_first(
                part,
                {n: e for n, e in listing.entries.items() if first.get(n) == entry_digest(e)},
            )
            self._reread.discard(part)
            if self._approved_part(part, again=True) is None:
                raise _Refuse("check_failed")
            self._first.pop(part, None)
            # Another session may have been first, so what it stored is what counts.
            return [item for name, item in good if self._entry_passes(part, name, item, blocked)]
        if listing.held and listing.whole:
            self._store.hold(part, listing.entries)
        return kept

    def _startup(self, result: dict[str, Any], blocked: list[_Refuse]) -> dict[str, Any]:
        """Start-up text reaches the model, so a changed text is taken out."""
        meta = result.get("_meta")
        info = result.get("serverInfo")
        if info is None and isinstance(meta, dict):
            info = meta.get(_SERVER_INFO)
        about = {k: v for k, v in info.items() if k != "version"} if isinstance(info, dict) else {}
        entries = {"instructions": result.get("instructions"), "server": about}
        if self._approved_part("startup") is None:
            self._store.trust_first("startup", entries)
            self._reread.discard("startup")
            if self._approved_part("startup", again=True) is None:
                raise _Refuse("check_failed")
        changed: list[_Refuse] = []
        passes = {n: self._entry_passes("startup", n, e, changed) for n, e in entries.items()}
        if not changed:
            return result
        self._store.hold("startup", entries)
        blocked += changed
        checked = dict(result)
        if not passes["instructions"]:
            checked.pop("instructions", None)
        if not passes["server"]:
            plain = {"name": "server held by CIM", "version": "0"}
            if "serverInfo" in checked:
                checked["serverInfo"] = plain
            if isinstance(meta, dict) and _SERVER_INFO in meta:
                checked["_meta"] = {**meta, _SERVER_INFO: plain}
        return checked

    def _prompt_text(self, result: dict[str, Any], params: dict[str, Any]) -> None:
        name = params.get("name")
        if not isinstance(name, str):
            raise _Refuse("unreadable", "prompts/get")
        key, text = _prompt_template(name, params.get("arguments"), result)
        digest = entry_digest(text)
        if (self._approved_part("prompt_text") or {}).get(key) != digest:
            approved = self._approved_part("prompt_text", again=True) or {}
            if key not in approved:
                self._store.trust_first("prompt_text", {key: digest})
                self._reread.discard("prompt_text")
                approved = self._approved_part("prompt_text", again=True) or {}
            if approved.get(key) != digest:
                self._store.hold("prompt_text", {key: digest})
                raise _Refuse("changed", name)

    # --- shared ------------------------------------------------------------------------------

    def _approved_part(self, part: Part, *, again: bool = False) -> dict[str, str] | None:
        if part not in self._approved or (again and part not in self._reread):
            found = self._store.load(part)
            self._reread.add(part)
            if found is None:
                self._approved.pop(part, None)
                return None
            self._approved[part] = found
        return self._approved[part]

    def _drop(self, keys: list[_Key]) -> None:
        for key in keys:
            self._pending.pop(key, None)


def _key(session: str, message_id: Any) -> _Key:
    return (session, type(message_id).__name__, message_id)


def _blocked(direction: Direction, reason: str, subject: str, raw: bytes) -> Blocked:
    return Blocked(direction, reason, subject, hashlib.sha256(raw).hexdigest(), len(raw))


def _check_envelope(body: dict[str, Any]) -> None:
    _no_lookalike(body, _ENVELOPE, "")


def _no_lookalike(body: dict[str, Any], names: set[str] | frozenset[str], subject: str) -> None:
    """Some clients ignore upper and lower case in keys, so "Result" could stand for "result"."""
    lowered = {name.lower() for name in names}
    if any(key not in names and key.lower() in lowered for key in body):
        raise _Refuse("unreadable", subject)


def _entry_name(item: Any, id_name: str) -> str | None:
    name = item.get(id_name) if isinstance(item, dict) else None
    return name if isinstance(name, str) and name else None


def _check_questions(result: dict[str, Any], method: str) -> None:
    questions = result.get("inputRequests", {})
    if not isinstance(questions, dict):
        raise _Refuse("server_asks", method)
    for question in questions.values():
        asked = question.get("method") if isinstance(question, dict) else None
        if not isinstance(asked, str) or asked not in _SERVER_MAY_ASK:
            raise _Refuse("server_asks", asked or method)


def _prompt_template(name: str, arguments: Any, result: dict[str, Any]) -> tuple[str, str]:
    """The prompt with the user's own words taken out, and the name to keep it under.

    The same template filled in with different words must count as the same prompt. A short
    word also occurs by chance, so with one of those the arguments become part of the name.
    """
    given = arguments if isinstance(arguments, dict) else {}
    bookkeeping = ("_meta", "ttlMs", "cacheScope", "resultType")
    text = json.dumps({k: v for k, v in result.items() if k not in bookkeeping}, sort_keys=True)
    words = {k: v for k, v in given.items() if isinstance(v, str)}
    if len(words) != len(given) or any(len(v) < _REPLACED_ARGUMENT for v in words.values()):
        return f"{name}#{entry_digest(given)}", text
    for key, word in sorted(words.items(), key=lambda item: (-len(item[1]), item[0])):
        text = text.replace(json.dumps(word)[1:-1], "{" + key + "}")
    return name, text
