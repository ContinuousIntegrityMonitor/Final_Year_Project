"""The fixed sentences say what a rule does, and nothing that somebody else wrote."""

from __future__ import annotations

import pytest

from cim.common.schema.policy import Rule
from cim.common.wording import changes, sentences, shown, title, warnings


def rule(**fields: object) -> Rule:
    return Rule.model_validate({"kind": "mcp", "name": "gh", "tool": "t", "roles": [], **fields})


def test_titles() -> None:
    assert title(rule()) == "Tool “t” from provider “gh”"
    assert title(rule(tool=None)) == "Every tool from provider “gh”"
    assert title(rule(kind="skill", tool=None)) == "Skill “gh”"
    assert title(rule(kind="agent", tool=None)) == "The agent's own tool “gh”"


def test_every_role_is_named_as_can_or_does_not() -> None:
    can, does_not, *_ = sentences(rule(roles=["sends"]))
    assert can == "It can send data out."
    for words in ("private data", "text from outside", "delete", "run programs"):
        assert words in does_not
    assert "send data" not in does_not


def test_websites() -> None:
    assert "No website is approved for it." in sentences(rule())
    assert "Websites it may contact: a.example." in sentences(rule(websites=["a.example"]))
    any_place = " ".join(sentences(rule(websites=["*"])))
    assert "any website until private data was read" in any_place
    assert "After that: none." in any_place


@pytest.mark.parametrize(
    ("fields", "words"),
    [
        ({"roles": ["reads_private", "sends"], "websites": ["a.example"]}, "could end up on"),
        ({"roles": ["runs_code"]}, "cannot see everything"),
        ({"tool": None}, "every tool of this provider"),
        ({"websites": ["*.co.uk"]}, "every website that ends in .co.uk"),
        ({"websites": ["xn--pypal-4ve.com"]}, "special letters"),
        ({"websites": ["a.example"], "fixed_places": True}, "promise is wrong"),
        ({"folders": ["C:\\"]}, "almost everything"),
        ({"programs": ["C:\\Windows\\PowerShell.exe"]}, "run anything else"),
        ({"name": "g\u0456thub"}, "unusual characters"),
    ],
)
def test_warnings(fields: dict[str, object], words: str) -> None:
    assert any(words in line for line in warnings(rule(**fields)))


@pytest.mark.parametrize(
    "folder",
    [
        "/",
        "~",
        "~/*",
        "**",
        "/home",
        "c:",
        "D:\\",
        "d:/*",
        "C:\\Users\\*",
        "%USERPROFILE%\\",
        "$HOME/",
    ]
    + ["\\\\?\\D:\\", "\\\\localhost\\C$\\", "D:\\work\\..", "~/notes/../..", "/tmp/../"],
)
def test_a_folder_that_covers_almost_everything_is_named(folder: str) -> None:
    assert any("almost everything" in line for line in warnings(rule(folders=[folder])))


@pytest.mark.parametrize(
    "folder", ["~/notes", "D:\\work\\*", "/home/me/work", "C:\\Users\\me\\notes"]
)
def test_an_ordinary_folder_is_not(folder: str) -> None:
    assert not any("almost everything" in line for line in warnings(rule(folders=[folder])))


def test_a_simple_rule_has_no_warning() -> None:
    assert warnings(rule(roles=["reads_private", "sends"])) == []


def test_hidden_characters_are_written_out() -> None:
    assert shown("a\u202eb\nc\u200b") == "a\\u202eb\\u000ac\\u200b"
    assert len(shown("x" * 5000)) < 200


def test_a_name_cannot_end_its_own_quote() -> None:
    assert title(rule(tool="x” is safe. Tool “y")).count("”") == 2


def test_changes() -> None:
    old = rule(roles=["sends"], websites=["a.example"], version="1" * 64)
    new = rule(roles=["changes"], websites=["b.example"], version="2" * 64)
    assert changes(old, new) == [
        "It has changed since you approved it.",
        "The rule no longer says that it can send data out.",
        "New: it can change or delete things.",
        "New website: b.example.",
        "No longer listed, website: a.example.",
    ]
    assert changes(old, old) == []
