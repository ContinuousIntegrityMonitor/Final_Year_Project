"""The approval page's own small server (T-34). Local only, and only while the user has it open.

It never holds the passphrase or the key: each save asks again. The token stops other websites
from sending the form. It is no proof that a person is there, because any program on this
computer can read the page. The passphrase is that proof.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import sqlite3
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from cim.approval.page import STYLE, marks_digest, render, render_problem
from cim.approval.waiting import Overview, overview
from cim.common.approval import (
    ApprovalError,
    RuleAnswer,
    Signer,
    WrongPassphrase,
    rule_digest,
    set_passphrase,
    subject,
)
from cim.common.held import HeldList, HeldStep
from cim.common.policy import PolicyError
from cim.common.refuse import refuse
from cim.common.session import SessionError, SessionMark
from cim.common.store import BaselineStore
from cim.hook.carried import CarriedFiles

HOST = "127.0.0.1"
MAX_FORM = 1_000_000
_STYLE_HASH = base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    ),
}

Form = dict[str, list[str]]


def make_server(store: Path, now: Callable[[], str], port: int = 0) -> ThreadingHTTPServer:
    """Port 0 takes a free one, so nothing can wait on a known address with a copy of the page."""
    token = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if not self._is_local():
                self.send_error(403)
            elif urlsplit(self.path).path != "/":
                self.send_error(404)
            else:
                self._show()

        def do_POST(self) -> None:
            path = urlsplit(self.path).path
            if path not in ("/answers", "/passphrase"):
                refuse(self, 404)
                return
            form = self._form()
            if form is None:
                return
            if path == "/answers":
                self._answers(form)
            else:
                self._passphrase(form)

        def _is_local(self) -> bool:
            host = self.headers.get("Host", "").rsplit(":", 1)[0]
            return host in ("127.0.0.1", "localhost")

        def _form(self) -> Form | None:
            """The form, or None after an error was sent."""
            origin = self.headers.get("Origin")
            same = origin is None or origin == f"http://{self.headers.get('Host', '')}"
            if not self._is_local() or not same:
                refuse(self, 403)
                return None
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal() or int(length) > MAX_FORM:
                refuse(self, 413)
                return None
            try:
                form = parse_qs(self.rfile.read(int(length)).decode(), keep_blank_values=True)
            except ValueError:
                self.send_error(400)
                return None
            if not secrets.compare_digest(_one(form, "token").encode(), token.encode()):
                self.send_error(403)
                return None
            return form

        def _show(self, *, error: str = "", saved: str = "", picks: Form | None = None) -> None:
            try:
                self._damage()
                page = render(
                    overview(store),
                    token,
                    error=error,
                    saved=saved,
                    picks=picks,
                    session=SessionMark(store).read(),
                    held=HeldList(store).waiting(),
                    carried=CarriedFiles(store).every(),
                )
            except (PolicyError, sqlite3.Error, OSError) as exc:
                self._send(500, render_problem(str(exc)))
                return
            self._send(400 if error else 200, page)

        def _damage(self) -> None:
            """Never ask for, or add, an answer on top of a history that was changed."""
            with BaselineStore(store) as opened:
                chain = opened.verify_chain()
            if not chain.ok:
                raise ApprovalError(f"CIM's history was changed: {chain.reason}")

        def _passphrase(self, form: Form) -> None:
            if _one(form, "new") != _one(form, "again"):
                self._show(error="The two passphrases are not the same. Nothing was saved.")
                return
            try:
                self._damage()
                set_passphrase(store, _one(form, "new"), now)
            except (PolicyError, sqlite3.Error, OSError) as exc:
                self._show(error=f"Nothing was saved: {exc}.")
                return
            self._show(saved="Your passphrase is set.")

        def _answers(self, form: Form) -> None:
            try:
                self._damage()
                answers, paths = _chosen(overview(store), form)
                waits = HeldList(store)
                decided = _decided(waits.waiting(), form)
                carried = CarriedFiles(store)
                released = _released(carried.every(), form)
                afresh = "afresh" in form
                session = SessionMark(store)
                seen = session.read()
                if afresh and _one(form, "marks") != marks_digest(seen):
                    raise ApprovalError("more private data was read in the meantime. Look again")
                if not (answers or decided or released or afresh) and paths is None:
                    self._show(error="You have not chosen anything yet.", picks=form)
                    return
                Signer(store, _one(form, "passphrase"), now).save(
                    answers,
                    private_paths=paths,
                    steps=[(step.fingerprint, yes) for step, yes in decided],
                )
                for yes, name in ((True, "approve"), (False, "block")):
                    waits.answered([step for step, its in decided if its is yes], name)
                carried.forget(released)
            except WrongPassphrase:
                self._show(
                    error="That is not your CIM passphrase. Nothing was saved. If you never "
                    "set one, another program did: do not trust this store. "
                    "Your choices are still filled in.",
                    picks=form,
                )
                return
            except (PolicyError, sqlite3.Error, OSError) as exc:
                self._show(error=f"Nothing was saved: {exc}.", picks=form)
                return
            if afresh:  # only here, after the passphrase was right
                try:
                    session.end(seen)  # saving took time; a read since then stops it
                    waits.start_afresh()
                except (SessionError, sqlite3.Error, OSError) as exc:
                    self._show(
                        error=f"Your answers are saved, but CIM did not start afresh: {exc}."
                    )
                    return
            self._show(saved="Your answers are saved and are in force now.")

        def _send(self, status: int, page: str) -> None:
            body = page.encode()
            self.send_response(status)
            for name, value in _HEADERS.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    return ThreadingHTTPServer((HOST, port), Handler)


def _one(form: Form, name: str) -> str:
    return form.get(name, [""])[0]


def _decided(waiting: Sequence[HeldStep], form: Form) -> list[tuple[HeldStep, bool]]:
    """The yes and no to held steps, each for the step that the user was shown."""
    shown = {f"held-{step.number}-{step.fingerprint}": step for step in waiting}
    decided = []
    for name in form:
        if name.startswith("held-") and (value := _one(form, name)):
            if name not in shown or value not in ("approve", "block"):
                raise ApprovalError("a waiting step is gone. Look again")
            decided.append((shown[name], value == "approve"))
    return decided


def _released(carried: list[str], form: Form) -> list[str]:
    if "release" not in form:
        return []
    if _one(form, "release-list") != hashlib.sha256("\0".join(carried).encode()).hexdigest():
        raise ApprovalError("more files were written in the meantime. Look again")
    return carried


def _chosen(view: Overview, form: Form) -> tuple[list[RuleAnswer], tuple[str, ...] | None]:
    """The answers in the form, checked against what is proposed at this moment."""
    items = {item.digest: item for item in (*view.waiting, *view.blocked)}
    approved = {rule_digest(rule): rule for rule in view.approved}
    answers = []
    for name in form:
        value = _one(form, name)
        if name.startswith("answer-") and value:
            item = items.get(name.removeprefix("answer-"))
            if item is None:
                raise ApprovalError("a rule changed while you were reading. Read it again")
            if value == "approve" and item.seen:
                kept = [s for s in item.rule.websites if s in form.get(f"site-{item.digest}", [])]
                promised = f"promise-{item.digest}" in form and item.rule.fixed_places
                fixed = promised and bool(kept)
                rule = item.rule.model_copy(update={"websites": tuple(kept), "fixed_places": fixed})
                answers.append(RuleAnswer("approve", rule, item.digest))
            elif value == "block":
                answers.append(RuleAnswer("block", item.rule, item.digest))
            else:
                raise ApprovalError("that answer is not possible here")
        elif name.startswith("withdraw-"):
            taken = approved.get(name.removeprefix("withdraw-"))
            if taken is None:
                raise ApprovalError("an approval changed while you were reading. Read it again")
            answers.append(RuleAnswer("withdraw", taken, view.proposals[subject(taken)]))
    paths = None
    if "private" in form:
        if tuple(form.get("private-path", [])) != view.new_private_paths:
            raise ApprovalError("the private files changed while you were reading. Read them again")
        paths = (*view.private_paths, *view.new_private_paths)
    return answers, paths
