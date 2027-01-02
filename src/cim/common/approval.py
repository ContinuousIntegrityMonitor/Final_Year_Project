"""Only the user can approve a rule (T-24 part 2, ADR-016).

`<store>.rules.toml` is a proposal. An agent may write it, and nothing in it widens what a tool
or skill may do. What is in force comes from answers the user signed on the approval page, which
are records in the evidence store:

- the signing key is made from the user's passphrase and is never saved;
- the store holds only the public key, which can check a signature but not make one;
- each answer has the next number, so an old answer cannot be added again and a missing one shows.

Callers use `ApprovedRules(store).policy()` and give the result to `cim.common.policy.decide`.
It raises PolicyError when the answers or the file cannot be trusted. The caller then holds; it
must never fall back to `load_policy`, which reads the unapproved file.

**What this does not stop:** a program on the same account can replace the whole store with a
new one, change CIM's own code, or watch the user type. Running CIM as its own user (stage 8)
is what closes that.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import unicodedata
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from cim.common.policy import PolicyError, load_policy, rules_path
from cim.common.schema.approval import (
    Answer,
    ApprovalPayload,
    ApproverPayload,
    OfferAnswerPayload,
    PrivatePathsPayload,
    RuleAnswerPayload,
    StepAnswerPayload,
    parse_approval,
)
from cim.common.schema.canonical import canonical_json
from cim.common.schema.policy import Policy, Rule
from cim.common.store import BaselineStore

COMPONENT = "approvals"  # the artefact every answer belongs to
ORIGIN = "cim"
MIN_PASSPHRASE = 10
_DOMAIN = b"cim approval v1\n"  # a signature made for anything else never fits here
_WAIT_S = 5.0
_COST = 2**16  # scrypt: about 64 MB and 0.2 s, so guessing from the public key is slow

Subject = tuple[str, str, str | None]


class ApprovalError(PolicyError):
    """The user's answers cannot be trusted, or a new one cannot be saved."""


class WrongPassphrase(ApprovalError):
    """The passphrase does not make the key in the store."""


@dataclass(frozen=True)
class Approvals:
    """Every answer that counts, at one moment."""

    approver: ApproverPayload | None = None  # None until the user has set a passphrase
    rules: dict[Subject, RuleAnswerPayload] = field(default_factory=dict)  # approved, in force
    answered: dict[str, Answer] = field(default_factory=dict)  # proposal digest: newest answer
    private_paths: tuple[str, ...] = ()
    offers: tuple[tuple[str, str, str], ...] = ()  # server id, part, digest; newest last
    steps: dict[str, int] = field(default_factory=dict)  # a step the user allowed: its serial
    next_serial: int = 0
    refused: tuple[int, ...] = ()  # ids of records that look like an answer but are not the user's

    def signed_offers(self, server_id: str, part: str) -> list[str]:
        """Digests of the versions the user approved, newest last."""
        return [digest for server, its, digest in self.offers if (server, its) == (server_id, part)]

    def newest_offer(self, server_id: str, part: str) -> str | None:
        """The version that counts, unless its approvals add up as with prompt texts."""
        return next(reversed(self.signed_offers(server_id, part)), None)


@dataclass(frozen=True)
class RuleAnswer:
    """What the user chose for one proposal. `rule` is what they agreed to."""

    answer: Answer
    rule: Rule
    proposal: str


def subject(rule: Rule) -> Subject:
    return (rule.kind, rule.name, rule.tool)


def rule_digest(rule: Rule) -> str:
    return hashlib.sha256(canonical_json(rule.model_dump(mode="json")).encode()).hexdigest()


def is_narrower(new: Rule, old: Rule) -> bool:
    """True when `new` allows nothing that `old` did not. Equal rules count as narrower.

    Roles must be the same: they are warnings, not permissions, so a rule that no longer says
    "sends" is held less often. The version is left out, because only the approved one counts.
    A named website is not covered by "*", which stops counting once private data was read.
    """
    return (
        subject(new) == subject(old)
        and set(new.roles) == set(old.roles)
        and (old.fixed_places or not new.fixed_places)
        and all(_covered(site, old.websites) for site in new.websites)
        and set(new.folders) <= set(old.folders)
        and set(new.programs) <= set(old.programs)
        and new.records_at_once <= old.records_at_once
        and new.records_in_chat <= old.records_in_chat
    )


def _covered(site: str, sites: Sequence[str]) -> bool:
    bare = site.removeprefix("*.")
    return site in sites or any(w.startswith("*.") and bare.endswith(w[1:]) for w in sites)


class ApprovedRules:
    """The rules in force, read again for every action. Safe to use from several threads.

    One object per process: it remembers which records it has checked, so a call costs one small
    query, and it notices when records it has seen are gone.
    """

    def __init__(self, store: Path) -> None:
        self._store = store
        self._guard = threading.Lock()
        self._seen = 0  # the highest record id already read
        self._state = Approvals()

    def approvals(self) -> Approvals:
        with self._guard:
            try:
                last, rows = _rows_after(self._store, self._seen)
            except FileNotFoundError:
                if self._seen:
                    raise ApprovalError("the evidence store is gone") from None
                return Approvals()
            except (sqlite3.Error, OSError) as exc:
                raise ApprovalError(f"cannot read the user's answers: {exc}") from exc
            if last < self._seen:
                raise ApprovalError("records are missing from the evidence store")
            state = self._state
            for record_id, text in rows:
                state = _add(state, record_id, text)
            self._state, self._seen = state, last
            return state

    def policy(self) -> Policy:
        """What `decide` should use. Raises PolicyError when it cannot be trusted."""
        state = self.approvals()
        proposed = load_policy(rules_path(self._store))
        by_subject = {subject(rule): rule for rule in proposed.rules}
        rules = []
        for key, answer in state.rules.items():
            wanted = by_subject.get(key)
            if wanted is not None and is_narrower(wanted, answer.rule):
                rules.append(wanted.model_copy(update={"version": answer.rule.version}))
            else:
                rules.append(answer.rule)
        # A private path only makes CIM stricter, so one in the file counts without an answer.
        # An approved one stays, so taking it out of the file changes nothing.
        paths = tuple(dict.fromkeys((*state.private_paths, *proposed.private_paths)))
        return Policy(private_paths=paths, rules=tuple(rules))


def read_approvals(store: Path) -> Approvals:
    return ApprovedRules(store).approvals()


def approvals_before(store: Path, record_id: int) -> Approvals:
    """What the user had approved just before one record was written."""
    state = Approvals()
    try:
        _, rows = _rows_after(store, 0)
    except (sqlite3.Error, OSError) as exc:
        raise ApprovalError(f"cannot read the user's answers: {exc}") from exc
    for row_id, text in rows:
        if row_id < record_id:
            state = _add(state, row_id, text)
    return state


def _rows_after(store: Path, seen: int) -> tuple[int, list[tuple[int, str]]]:
    store.stat()  # FileNotFoundError here, instead of SQLite's "unable to open"
    uri = f"{store.absolute().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=_WAIT_S, isolation_level=None)) as db:
        db.execute("BEGIN")  # both queries see one moment
        last = db.execute("SELECT coalesce(max(id), 0) FROM record").fetchone()[0]
        rows = db.execute(
            "SELECT r.id, r.payload FROM record r JOIN artefact a ON a.id = r.artefact_id"
            " WHERE r.id > ? AND r.kind = 'artefact' AND a.type = 'monitor' AND a.name = ?"
            " ORDER BY r.id",
            (seen, COMPONENT),
        ).fetchall()
    return int(last), [(int(record_id), str(text)) for record_id, text in rows]


def _add(state: Approvals, record_id: int, text: str) -> Approvals:
    """The state after one more record. A record the user did not sign changes nothing."""
    refused = replace(state, refused=(*state.refused, record_id))
    try:
        payload = parse_approval(json.loads(text))
    except (ValueError, RecursionError):
        return refused
    if state.approver is None:
        if not isinstance(payload, ApproverPayload) or payload.serial != 0:
            # Its passphrase record was removed. Going on would accept somebody else's.
            raise ApprovalError("the record of the user's passphrase is missing")
        if not _signed_by(payload.public_key, payload):
            return refused
        return replace(state, approver=payload, next_serial=1)
    if not _signed_by(state.approver.public_key, payload) or payload.serial < state.next_serial:
        return refused  # not the user's, or an old answer added again
    if payload.serial > state.next_serial:
        raise ApprovalError("one of the user's answers is missing from the evidence store")
    state = replace(state, next_serial=payload.serial + 1)
    if isinstance(payload, ApproverPayload):
        return replace(state, approver=payload)
    if isinstance(payload, PrivatePathsPayload):
        return replace(state, private_paths=payload.paths)
    if isinstance(payload, OfferAnswerPayload):
        offer = (payload.server_id, payload.part, payload.digest)
        return replace(state, offers=(*(o for o in state.offers if o != offer), offer))
    if isinstance(payload, StepAnswerPayload):
        steps = {step: serial for step, serial in state.steps.items() if step != payload.step}
        if payload.answer == "approve":
            steps[payload.step] = payload.serial
        return replace(state, steps=steps)
    rules = dict(state.rules)
    if payload.answer == "approve":
        rules[subject(payload.rule)] = payload
    elif payload.answer == "withdraw":
        rules.pop(subject(payload.rule), None)
    answered = {**state.answered, payload.proposal: payload.answer}
    return replace(state, rules=rules, answered=answered)


def _message(unsigned: dict[str, Any]) -> bytes:
    return _DOMAIN + canonical_json(unsigned).encode()


def _signed_by(public_key: str, payload: ApprovalPayload) -> bool:
    unsigned = payload.model_dump(mode="json", exclude={"signature"})
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key)).verify(
            bytes.fromhex(payload.signature), _message(unsigned)
        )
    except (InvalidSignature, ValueError):
        return False
    return True


def _key(passphrase: str, salt: str) -> Ed25519PrivateKey:
    # NFKC: the same passphrase typed on another keyboard or system gives the same bytes.
    text = unicodedata.normalize("NFKC", passphrase).encode()
    seed = hashlib.scrypt(text, salt=bytes.fromhex(salt), n=_COST, r=8, p=1, maxmem=2**27, dklen=32)
    return Ed25519PrivateKey.from_private_bytes(seed)


def _public(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes_raw().hex()


class Signer:
    """The user, for as long as it takes to save their answers. Never keep one."""

    def __init__(self, store: Path, passphrase: str, now: Callable[[], str]) -> None:
        self._store = store
        self._now = now
        approver = read_approvals(store).approver
        if approver is None:
            raise ApprovalError("no passphrase has been set yet")
        self._key = _key(passphrase, approver.salt)
        if _public(self._key) != approver.public_key:
            raise WrongPassphrase("that is not your CIM passphrase")

    def save(
        self,
        answers: Sequence[RuleAnswer] = (),
        *,
        private_paths: Sequence[str] | None = None,
        offers: Sequence[tuple[str, str, str]] = (),
        steps: Sequence[tuple[str, bool]] = (),
    ) -> None:
        """Save everything the user chose at once, or nothing."""
        bodies: list[dict[str, Any]] = [
            {
                "record": "rule_answer",
                "answer": item.answer,
                "rule": item.rule.model_dump(mode="json"),
                "proposal": item.proposal,
            }
            for item in answers
        ]
        if private_paths is not None:
            bodies.append({"record": "private_paths", "paths": list(private_paths)})
        for server_id, part, digest in offers:
            bodies.append(
                {
                    "record": "offer_answer",
                    "server_id": server_id,
                    "part": part,
                    "digest": digest,
                }
            )
        for step, yes in steps:
            answer = "approve" if yes else "block"
            bodies.append({"record": "step_answer", "answer": answer, "step": step})
        self._append(bodies)

    def change_passphrase(self, new: str) -> None:
        """The old passphrase signs the new one. Earlier answers stay valid."""
        _check_new(new)
        salt = secrets.token_hex(32)
        public_key = _public(_key(new, salt))
        self._append([{"record": "approver", "salt": salt, "public_key": public_key}])

    def _append(self, bodies: Sequence[dict[str, Any]]) -> None:
        with BaselineStore(self._store) as store, store.transaction():
            # Nobody else can write now, so the number cannot be taken by another window.
            state = read_approvals(self._store)
            if state.approver is None or state.approver.public_key != _public(self._key):
                raise WrongPassphrase("the passphrase was changed in the meantime")
            for serial, body in enumerate(bodies, start=state.next_serial):
                _write(store, self._key, {**body, "serial": serial}, self._now())


def set_passphrase(store: Path, passphrase: str, now: Callable[[], str]) -> None:
    """The first passphrase for this store. Changing it later needs the old one."""
    _check_new(passphrase)
    salt = secrets.token_hex(32)
    key = _key(passphrase, salt)
    with BaselineStore(store) as opened, opened.transaction():
        if read_approvals(store).approver is not None:
            raise ApprovalError(
                "a passphrase is already set. If you did not set it, another program did: "
                "do not trust this store, and start a new one"
            )
        body = {"record": "approver", "salt": salt, "public_key": _public(key), "serial": 0}
        _write(opened, key, body, now())


def _check_new(passphrase: str) -> None:
    if len(passphrase.strip()) < MIN_PASSPHRASE:
        raise ApprovalError(f"use at least {MIN_PASSPHRASE} characters")


def _write(store: BaselineStore, key: Ed25519PrivateKey, body: dict[str, Any], ts: str) -> None:
    payload = {**body, "signature": key.sign(_message(body)).hex()}
    parse_approval(payload)  # never sign something that would be refused when read
    artefact = store.get_or_create_artefact("monitor", COMPONENT, ORIGIN)
    store.append_record(artefact, "artefact", payload, ts)
