"""The user's part in tests: a passphrase, and a signature under what a test calls approved."""

from __future__ import annotations

from pathlib import Path

from cim.common import approval
from cim.common.approval import (
    RuleAnswer,
    Signer,
    read_approvals,
    rule_digest,
    set_passphrase,
)
from cim.common.policy import load_policy, rules_path

REAL_COST = approval._COST  # for a test in which a real `cim` process checks the passphrase
approval._COST = 2**10  # the real cost would add 0.2 s to every signature in the tests
WORDS = "copper lantern orbit"


def now() -> str:
    return "2026-12-29T18:00:00Z"


def signer(store: Path) -> Signer:
    store.parent.mkdir(parents=True, exist_ok=True)
    if read_approvals(store).approver is None:
        set_passphrase(store, WORDS, now)
    return Signer(store, WORDS, now)


def approve_file(store: Path) -> None:
    """Approve every rule in the rules file, as it is written there."""
    rules = load_policy(rules_path(store)).rules
    signer(store).save([RuleAnswer("approve", rule, rule_digest(rule)) for rule in rules])
