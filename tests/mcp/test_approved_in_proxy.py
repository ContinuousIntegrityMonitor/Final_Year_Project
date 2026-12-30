"""What the user approves is what the proxy compares, version included (T-24, ADR-016)."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_sending import Session, _own_home

from cim.approval.waiting import waiting_items
from cim.common.approval import RuleAnswer
from cim.common.policy import rules_path
from signing import signer

__all__ = ["_own_home"]  # a fixture: the tester's own keys play no part
CALL = ("search", {"query": "asthma"})


@pytest.mark.parametrize("which", ['tool = "search"\n', ""])
def test_a_rule_approved_for_the_version_that_was_seen_works(tmp_path: Path, which: str) -> None:
    chat = Session(tmp_path, rules=f'[[rules]]\nkind = "mcp"\nname = "tools"\n{which}roles = []\n')
    assert chat.calls(CALL) == [False]  # proposed only; the proxy has now seen the tools
    (item,) = waiting_items(chat.db)
    assert item.seen and item.rule.version is not None
    signer(chat.db).save([RuleAnswer("approve", item.rule, item.digest)])
    assert chat.calls(CALL) == [True]
    assert waiting_items(chat.db) == ()
    rules_path(chat.db).unlink()  # the file is not what counts
    assert chat.calls(CALL) == [True]
