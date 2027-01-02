"""Which places a call names (T-29 part 2)."""

from __future__ import annotations

from typing import Any

import pytest

from cim.common.places import UNREADABLE, find_places, host_name, is_this_computer, short_name


@pytest.mark.parametrize(
    ("arguments", "named"),
    [
        ({"url": "https://api.example.com/x?y=1"}, ("api.example.com",)),
        ({"anything": "HTTPS://API.Example.com:8443"}, ("api.example.com",)),
        ({"host": "example.com:22"}, ("example.com",)),
        ({"webhookUrl": "example.com/hook"}, ("example.com",)),
        ({"target_host": "localhost"}, ("localhost",)),
        ({"urls": ["https://a.example", "https://b.example"]}, ("a.example", "b.example")),
        ({"request": {"endpoint": "https://a.example"}}, ("a.example",)),
        ({"to": "Ali <ali@mail.example>, b@other.example"}, ("mail.example", "other.example")),
        ({"remote": "git@code.example:me/project.git"}, ("code.example",)),
        ({"path": "\\\\files.example\\share\\a.txt"}, ("files.example",)),
        ({"dsn": "postgres://me:pw@db.example/x"}, ("db.example",)),
        ({"url": "//cdn.example/x"}, ("cdn.example",)),
        ({"url": "http://[::1]:80/"}, ("::1",)),
        ({"url": "http://10.0.0.7/"}, ("10.0.0.7",)),
        ({"url": "open https://a.example now"}, ("a.example",)),
    ],
)
def test_named_places_are_found(arguments: Any, named: tuple[str, ...]) -> None:
    assert find_places(arguments).named == named


@pytest.mark.parametrize(
    "arguments",
    [
        {"path": "report.pdf"},
        {"path": "src/main.py"},
        {"destination": "backup/report.pdf"},
        {"address": "12 Main Street"},
        {"query": "what is example.com"},
        {"code": "// a comment"},
        {"uri": "notes://1"},
        {"count": 3, "deep": [None, True]},
        "just text",
        None,
    ],
)
def test_ordinary_values_name_no_place(arguments: Any) -> None:
    assert find_places(arguments).named == ()


def test_a_link_inside_a_text_is_only_mentioned() -> None:
    found = find_places({"body": "See https://docs.example/a, and ![x](https://bad.example/?q=1)"})
    assert found.named == ()
    assert found.mentioned == ("docs.example", "bad.example")


@pytest.mark.parametrize(
    "url",
    [
        "https://good.example@bad.example/",
        "https://good.example\\@bad.example/",
        "https:bad.example/good.example",
        "https:/\\bad.example",
        "https://good.example\t@bad.example/",
        "https://bad.example#good.example",
        "https://bad.example?good.example",
        "https://BAD。example/",
        "https://%62ad.example/",
        "https://bad.example./",
    ],
)
def test_a_disguised_address_still_shows_where_it_goes(url: str) -> None:
    assert "bad.example" in find_places({"url": url}).named


@pytest.mark.parametrize("host", ["bad.example%2f.good.example", "bad.example%00.good.example"])
def test_a_host_that_can_be_read_in_two_ways_is_never_approved(host: str) -> None:
    assert host_name(host) == UNREADABLE


def test_this_computer() -> None:
    assert all(is_this_computer(h) for h in ("localhost", "127.0.0.1", "127.8.8.8", "::1"))
    assert not any(is_this_computer(h) for h in ("127.0.0.1.example", "10.0.0.1", "example.com"))


def test_the_record_does_not_repeat_data_hidden_in_a_host_name() -> None:
    assert short_name("patient-ali-has-flu.bad.example") == "bad.example"
    assert short_name("10.0.0.7") == "10.0.0.7"
