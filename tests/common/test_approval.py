"""A rule counts only after the user approved it. An approval by anything else is refused."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from cim.common.approval import (
    COMPONENT,
    ApprovalError,
    ApprovedRules,
    RuleAnswer,
    Signer,
    WrongPassphrase,
    is_narrower,
    read_approvals,
    rule_digest,
    set_passphrase,
)
from cim.common.policy import Action, PolicyError, decide, rules_path
from cim.common.schema.approval import parse_approval
from cim.common.schema.envelope import Artefact, Event
from cim.common.schema.policy import Rule
from cim.common.store import BaselineStore

TS = "2026-12-29T18:00:00Z"
WORDS = "copper lantern orbit"
V1, V2 = "1" * 64, "2" * 64
MAIL = Rule(kind="mcp", name="mail", tool="send", roles=("sends",), websites=("a.example",))
SEND = Action("mcp", "mail", "send", places=("a.example",))


def now() -> str:
    return TS


@pytest.fixture
def store(tmp_path: Path) -> Path:
    path = tmp_path / "cim.sqlite"
    set_passphrase(path, WORDS, now)
    return path


def approve(store: Path, rule: Rule, words: str = WORDS, answer: str = "approve") -> None:
    Signer(store, words, now).save([RuleAnswer(answer, rule, rule_digest(rule))])  # type: ignore[arg-type]


def propose(store: Path, text: str) -> None:
    rules_path(store).write_text(text, encoding="utf-8")


def proposal(websites: str = '"a.example"', roles: str = '"sends"') -> str:
    return (
        f'[[rules]]\nkind = "mcp"\nname = "mail"\ntool = "send"\n'
        f"roles = [{roles}]\nwebsites = [{websites}]\n"
    )


def reason(store: Path, action: Action = SEND, *, marked: bool = False) -> str | None:
    return decide(ApprovedRules(store).policy(), action, marked=marked).reason


def payloads(store: Path) -> list[dict[str, object]]:
    with BaselineStore(store) as opened:
        return [json.loads(record.payload) for record in opened.read_records()]


def forge(store: Path, payload: dict[str, object]) -> None:
    """What an agent with the user's own file access can do: add a record with CIM's code."""
    with BaselineStore(store) as opened:
        artefact = opened.get_or_create_artefact("monitor", COMPONENT, "cim")
        opened.append_record(artefact, "artefact", payload, TS)


# A rule works only after the user approves it


def test_a_proposed_rule_does_nothing_until_it_is_approved(store: Path) -> None:
    propose(store, proposal())
    assert reason(store) == "no_rule"
    approve(store, MAIL)
    assert reason(store) is None


def test_a_running_process_sees_an_approval_and_its_withdrawal(store: Path) -> None:
    rules = ApprovedRules(store)
    assert rules.policy().rules == ()
    approve(store, MAIL)
    assert rules.policy().rules == (MAIL,)
    approve(store, MAIL, answer="withdraw")
    assert rules.policy().rules == ()


def test_the_approval_is_for_one_version(store: Path) -> None:
    approve(store, MAIL.model_copy(update={"version": V1}))
    assert reason(store, Action("mcp", "mail", "send", ("a.example",), V1)) is None
    assert reason(store, Action("mcp", "mail", "send", ("a.example",), V2)) == "changed"


def test_no_store_means_no_rules(tmp_path: Path) -> None:
    propose(tmp_path / "none.sqlite", proposal())
    assert reason(tmp_path / "none.sqlite") == "no_rule"


# What an agent can write


def test_an_approval_signed_with_another_key_is_refused(store: Path, tmp_path: Path) -> None:
    other = tmp_path / "agent.sqlite"
    set_passphrase(other, "the agent chose this", now)
    approve(other, MAIL, "the agent chose this")
    forge(store, payloads(other)[1])
    assert reason(store) == "no_rule"
    assert len(read_approvals(store).refused) == 1


def test_the_agent_cannot_set_its_own_passphrase_afterwards(store: Path, tmp_path: Path) -> None:
    with pytest.raises(ApprovalError, match="already set"):
        set_passphrase(store, "the agent chose this", now)
    other = tmp_path / "agent.sqlite"
    set_passphrase(other, "the agent chose this", now)
    forge(store, payloads(other)[0])
    assert read_approvals(store).approver is not None
    approve(store, MAIL)  # the user's own passphrase still works
    assert reason(store) is None


def test_the_right_record_with_another_rule_is_refused(store: Path) -> None:
    approve(store, MAIL)
    changed = payloads(store)[1]
    changed["serial"] = 2
    changed["rule"] = {**changed["rule"], "websites": ["evil.example"]}  # type: ignore[dict-item]
    forge(store, changed)
    assert reason(store, Action("mcp", "mail", "send", ("evil.example",))) == "new_place"
    assert len(read_approvals(store).refused) == 1


def test_a_withdrawn_approval_cannot_be_added_again(store: Path) -> None:
    approve(store, MAIL)
    approve(store, MAIL, answer="withdraw")
    forge(store, payloads(store)[1])
    assert reason(store) == "no_rule"


@pytest.mark.parametrize(
    "junk", [{}, {"record": "rule_answer"}, {"record": "other", "serial": 1, "signature": "x"}]
)
def test_junk_is_refused_and_does_not_stop_the_real_rules(
    store: Path, junk: dict[str, object]
) -> None:
    approve(store, MAIL)
    forge(store, junk)
    assert reason(store) is None
    assert len(read_approvals(store).refused) == 1


def test_a_wrong_passphrase_saves_nothing(store: Path) -> None:
    before = payloads(store)
    with pytest.raises(WrongPassphrase):
        approve(store, MAIL, "copper lantern orbits")
    assert payloads(store) == before


def test_a_removed_answer_is_noticed(store: Path) -> None:
    approve(store, MAIL)
    approve(store, MAIL, answer="withdraw")
    approve(store, MAIL.model_copy(update={"tool": "read"}))
    with closing(sqlite3.connect(store)) as db, db:
        db.execute("DELETE FROM record WHERE id = 3")
    with pytest.raises(PolicyError, match="missing"):
        ApprovedRules(store).policy()


def test_removing_the_first_passphrase_does_not_let_another_in(store: Path, tmp_path: Path) -> None:
    approve(store, MAIL)
    with closing(sqlite3.connect(store)) as db, db:
        db.execute("DELETE FROM record WHERE id = 1")
    other = tmp_path / "agent.sqlite"
    set_passphrase(other, "the agent chose this", now)
    forge(store, payloads(other)[0])
    with pytest.raises(PolicyError, match="passphrase is missing"):
        ApprovedRules(store).policy()


def test_a_running_process_notices_records_that_disappear(store: Path) -> None:
    rules = ApprovedRules(store)
    approve(store, MAIL)
    approve(store, MAIL, answer="withdraw")
    rules.policy()
    with closing(sqlite3.connect(store)) as db, db:
        db.execute("DELETE FROM record WHERE id = 3")
    with pytest.raises(PolicyError, match="missing"):
        rules.policy()
    store.unlink()
    with pytest.raises(PolicyError, match="gone"):
        rules.policy()


# Editing the rules file


@pytest.mark.parametrize(
    "text",
    [
        proposal('"a.example", "evil.example"'),  # a new website
        proposal('"*"'),
        proposal(roles=""),  # no longer says that it sends
        "",  # the rule taken out
    ],
)
def test_editing_the_file_cannot_widen_an_approved_rule(store: Path, text: str) -> None:
    approve(store, MAIL)
    propose(store, text)
    assert ApprovedRules(store).policy().rules == (MAIL,)


def test_a_narrower_rule_in_the_file_applies_at_once_and_keeps_the_version(store: Path) -> None:
    approve(store, MAIL.model_copy(update={"version": V1}))
    propose(store, proposal(websites=""))
    (rule,) = ApprovedRules(store).policy().rules
    assert (rule.websites, rule.version) == ((), V1)


def test_a_broken_file_raises_instead_of_falling_back(store: Path) -> None:
    approve(store, MAIL)
    propose(store, "[[rules")
    with pytest.raises(PolicyError):
        ApprovedRules(store).policy()


def test_an_approved_private_path_stays_when_the_file_loses_it(store: Path) -> None:
    propose(store, 'private_paths = ["~/patients/*"]')
    assert ApprovedRules(store).policy().private_paths == ("~/patients/*",)  # stricter, so at once
    Signer(store, WORDS, now).save(private_paths=["~/patients/*"])
    propose(store, "")
    assert ApprovedRules(store).policy().private_paths == ("~/patients/*",)


@pytest.mark.parametrize(
    ("change", "narrower"),
    [
        ({}, True),
        ({"websites": ()}, True),
        ({"websites": ("api.b.example",)}, True),
        ({"websites": ("*.x.b.example",)}, True),
        ({"fixed_places": False}, True),
        ({"websites": ("b.example",)}, False),  # *.b.example does not cover b.example
        ({"websites": ("evilb.example",)}, False),
        ({"websites": ("*",)}, False),
        ({"roles": ()}, False),
        ({"roles": ("sends", "changes")}, False),
        ({"folders": ("/",)}, False),
        ({"programs": ("bash",)}, False),
        ({"tool": None}, False),
    ],
)
def test_is_narrower(change: dict[str, object], narrower: bool) -> None:
    old = MAIL.model_copy(update={"websites": ("a.example", "*.b.example"), "fixed_places": True})
    assert is_narrower(old.model_copy(update=change), old) is narrower


def test_a_named_website_or_a_promise_is_wider_than_any_place() -> None:
    old = MAIL.model_copy(update={"websites": ("*",)})
    assert not is_narrower(MAIL, old)  # it would stay approved after a private read
    assert not is_narrower(MAIL.model_copy(update={"fixed_places": True}), MAIL)


# The passphrase, the store and the contract


def test_changing_the_passphrase_keeps_the_answers(store: Path) -> None:
    approve(store, MAIL)
    Signer(store, WORDS, now).change_passphrase("velvet anchor maple")
    assert reason(store) is None
    with pytest.raises(WrongPassphrase):
        approve(store, MAIL)
    approve(store, MAIL, "velvet anchor maple", "withdraw")
    assert reason(store) == "no_rule"


def test_a_short_passphrase_is_not_accepted(tmp_path: Path) -> None:
    with pytest.raises(ApprovalError, match="at least"):
        set_passphrase(tmp_path / "s.sqlite", "short", now)


def test_the_passphrase_and_the_key_are_never_written(store: Path) -> None:
    approve(store, MAIL)
    for path in store.parent.iterdir():
        assert WORDS.encode() not in path.read_bytes()


def test_an_offer_is_signed_with_its_server_and_part(store: Path) -> None:
    Signer(store, WORDS, now).save(offers=[("mail", "tools", V1)])
    offers = read_approvals(store).offers
    assert ("mail", "tools", V1) in offers
    assert ("other", "tools", V1) not in offers and ("mail", "prompts", V1) not in offers


def test_every_answer_fits_the_contract_and_the_chain(store: Path) -> None:
    approve(store, MAIL)
    Signer(store, WORDS, now).save(private_paths=["x"], offers=[("mail", "tools", V1)])
    who = Artefact(type="monitor", component=COMPONENT)
    for payload in payloads(store):
        Event(ts=TS, artefact=who, kind="artefact", payload=payload)
        parse_approval(payload)
    with pytest.raises(ValueError, match="alerts only"):
        other = Artefact(type="monitor", component="skills-watcher")
        Event(ts=TS, artefact=other, kind="artefact", payload=payloads(store)[0])
    with BaselineStore(store) as opened:
        assert opened.verify_chain().ok
