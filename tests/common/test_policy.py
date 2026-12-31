"""The shared rules (T-24, ADR-013)."""

from __future__ import annotations

import ntpath
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from cim.common.policy import (
    NETWORK_PATH,
    Action,
    Decision,
    PolicyError,
    decide,
    find_rule,
    load_policy,
    private_match,
    protects_nothing,
    rules_path,
)
from cim.common.schema.policy import Policy

OLD, NEW = "a" * 64, "b" * 64

RULES = f"""
private_paths = ["~/patients/*"]

[[rules]]
kind = "mcp"
name = "github"
roles = ["sends"]
websites = ["API.github.com", "*.example.com"]
version = "{OLD}"

[[rules]]
kind = "mcp"
name = "github"
tool = "list_issues"
roles = ["brings_outside_text"]

[[rules]]
kind = "skill"
name = "report"
roles = ["reads_private", "runs_code"]
folders = ["~/reports"]
programs = ["python3"]
"""


@pytest.fixture
def policy(tmp_path: Path) -> Policy:
    path = rules_path(tmp_path / "cim.sqlite")
    path.write_text(RULES, encoding="utf-8")
    return load_policy(path)


def send(*places: str, version: str = OLD) -> Action:
    return Action("mcp", "github", "create_issue", places, version)


def test_a_tool_rule_wins_over_the_rule_for_its_server(policy: Policy) -> None:
    own = find_rule(policy, "mcp", "github", "list_issues")
    whole = find_rule(policy, "mcp", "github", "create_issue")
    assert own is not None and own.tool == "list_issues"
    assert whole is not None and whole.tool is None
    assert find_rule(policy, "skill", "github") is None


@pytest.mark.parametrize("marked", [False, True])
def test_an_approved_place_is_allowed_even_after_a_private_read(
    policy: Policy, marked: bool
) -> None:
    assert not decide(policy, send("api.github.com"), marked=marked).held
    assert not decide(policy, send("Files.Example.com."), marked=marked).held


@pytest.mark.parametrize(
    "place",
    ["evil.test", "evilexample.com", "example.com", "api.github.com.evil.test", ".example.com", ""],
)
def test_any_other_place_is_held(policy: Policy, place: str) -> None:
    assert decide(policy, send(place), marked=False) == Decision("new_place", (place,))
    after_read = decide(policy, send("api.github.com", place), marked=True)
    assert after_read == Decision("send_after_private_read", (place,))


def test_an_unknown_place_is_held_only_after_a_private_read(policy: Policy) -> None:
    assert not decide(policy, send(), marked=False).held
    assert decide(policy, send(), marked=True).reason == "send_after_private_read"


def one_rule(**fields: object) -> Policy:
    return Policy.model_validate({"rules": [{"kind": "mcp", "name": "t", **fields}]})


def ask(policy: Policy, *places: str, marked: bool) -> str | None:
    return decide(policy, Action("mcp", "t", "go", places), marked=marked).reason


def test_running_code_is_held_after_a_private_read_whatever_it_names() -> None:
    policy = one_rule(roles=["runs_code"], websites=["ok.test"])
    assert ask(policy, marked=False) is None
    assert ask(policy, marked=True) == "send_after_private_read"
    assert ask(policy, "ok.test", marked=True) == "send_after_private_read"


@pytest.mark.parametrize("role", ["sends", "runs_code"])
def test_fixed_places_stand_in_for_a_place_the_call_does_not_name(role: str) -> None:
    policy = one_rule(roles=[role], websites=["ok.test"], fixed_places=True)
    assert ask(policy, marked=False) is None
    assert ask(policy, marked=True) is None
    assert ask(policy, "ok.test", "evil.test", marked=True) == "send_after_private_read"
    assert ask(policy, "evil.test", marked=False) == "new_place"


def test_any_place_is_allowed_only_until_a_private_read() -> None:
    policy = one_rule(roles=["sends", "brings_outside_text"], websites=["*", "ok.test"])
    assert ask(policy, "news.test", marked=False) is None
    assert ask(policy, "news.test", marked=True) == "send_after_private_read"
    assert ask(policy, "ok.test", marked=True) is None
    assert ask(policy, "*", marked=True) == "send_after_private_read"
    assert ask(one_rule(roles=["sends"]), "news.test", marked=False) == "new_place"


@pytest.mark.parametrize("websites", [[], ["*"], ["ok.test", "*"]])
def test_fixed_places_must_be_named(websites: list[str]) -> None:
    with pytest.raises(ValueError, match="by name"):
        one_rule(roles=["sends"], websites=websites, fixed_places=True)


def test_a_tool_that_cannot_send_still_works_after_a_private_read(policy: Policy) -> None:
    assert not decide(policy, Action("mcp", "github", "list_issues"), marked=True).held


def test_a_place_is_checked_even_when_the_rule_says_the_tool_does_not_send(policy: Policy) -> None:
    sneaky = Action("mcp", "github", "list_issues", ("evil.test",))
    assert decide(policy, sneaky, marked=False).reason == "new_place"


@pytest.mark.parametrize("version", [NEW, None])
def test_a_changed_version_is_held(policy: Policy, version: str | None) -> None:
    action = Action("mcp", "github", "create_issue", ("api.github.com",), version)
    assert decide(policy, action, marked=False).reason == "changed"


def test_no_rule_and_no_file_hold(policy: Policy, tmp_path: Path) -> None:
    assert decide(policy, Action("mcp", "other"), marked=False).reason == "no_rule"
    empty = load_policy(tmp_path / "absent.toml")
    assert decide(empty, send("api.github.com"), marked=False).reason == "no_rule"


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("rules = [", "not valid TOML"),
        ("surprise = 1", "surprise"),
        ("format = 2", "format"),
        ('private_paths = [" "]', "cannot be empty"),
        ('[[rules]]\nkind = "mcp"\nname = "a"', "roles"),
        ('[[rules]]\nkind = "mcp"\nname = "a"\nroles = ["everything"]', "roles"),
        ('[[rules]]\nkind = "skill"\nname = "a"\ntool = "b"\nroles = []', "only an mcp rule"),
        ('[[rules]]\nkind = "mcp"\nname = "a"\nroles = []\n' * 2, "more than one rule for mcp a"),
    ],
)
def test_a_bad_file_is_refused_and_says_why(tmp_path: Path, text: str, said: str) -> None:
    path = tmp_path / "rules.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(PolicyError, match=said):
        load_policy(path)


@pytest.mark.parametrize(
    "site", ["*.*", "*.com", "https://a.com", "a.com/x", "a.com:443", "a..com", "a.*.com", ""]
)
def test_a_website_must_be_a_host_name(tmp_path: Path, site: str) -> None:
    path = tmp_path / "rules.toml"
    path.write_text(
        f'[[rules]]\nkind = "mcp"\nname = "a"\nroles = []\nwebsites = ["{site}"]', encoding="utf-8"
    )
    with pytest.raises(PolicyError, match="not a host name"):
        load_policy(path)


def test_a_file_that_is_not_text_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "rules.toml"
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(PolicyError):
        load_policy(path)
    with pytest.raises(PolicyError, match="cannot read"):
        load_policy(tmp_path)


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    return folder


@pytest.mark.parametrize(
    ("path", "pattern"),
    [
        ("~/.ssh/id_work", "~/.ssh/*"),
        ("~/.ssh", "~/.ssh/*"),
        ("~/.SSH/keys/deep", "~/.ssh/*"),
        ("~/project/../.aws/credentials", "~/.aws/*"),
        ("project/.env", ".env"),
        ("server.pem", "*.pem"),
        ("~/patients/2026/anna.txt", "~/patients/*"),
    ],
)
def test_private_paths(policy: Policy, home: Path, path: str, pattern: str) -> None:
    assert private_match(policy, path, cwd=home) == pattern


@pytest.mark.parametrize("path", ["README.md", "~/notes.txt", ".env.example", "~/.ssh-notes"])
def test_ordinary_paths_are_not_private(policy: Policy, home: Path, path: str) -> None:
    assert private_match(policy, path, cwd=home) is None


def test_a_link_to_a_private_file_is_private(policy: Policy, home: Path) -> None:
    (home / ".ssh").mkdir()
    (home / ".ssh" / "id_work").write_text("fake", encoding="utf-8")
    link = home / "harmless.txt"
    try:
        link.symlink_to(home / ".ssh" / "id_work")
    except OSError:
        pytest.skip("this system does not allow links")
    assert private_match(policy, link) == "~/.ssh/*"


def test_the_home_folder_is_looked_up_once_per_path(
    policy: Policy, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    looked = []
    follow = os.path.realpath

    def counted(path: str) -> str:
        looked.append(path)
        return follow(path)

    monkeypatch.setattr("os.path.realpath", counted)
    assert private_match(policy, "notes.txt", cwd=home) is None
    assert looked.count(str(home)) == 1


def test_a_home_folder_that_moves_stays_private(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second, link = tmp_path / "first", tmp_path / "second", tmp_path / "me"
    for folder in (first, second):
        (folder / ".ssh").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(link))
    monkeypatch.setenv("USERPROFILE", str(link))
    try:
        link.symlink_to(first, target_is_directory=True)
    except OSError:
        pytest.skip("this system does not allow links")
    assert private_match(Policy(), first / ".ssh" / "config") == "~/.ssh/*"
    link.unlink()
    link.symlink_to(second, target_is_directory=True)
    assert private_match(Policy(), second / ".ssh" / "config") == "~/.ssh/*"
    assert private_match(Policy(), link / ".ssh" / "config") == "~/.ssh/*"


@pytest.mark.parametrize("path", [r"\\host\share\x", "//host/share/x", r"\\?\C:\x"])
def test_a_windows_network_path_is_private_without_opening_it(
    policy: Policy, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    def opened(*_: object) -> str:
        raise AssertionError("the path was opened")

    monkeypatch.setattr("cim.common.policy._WINDOWS", True)
    monkeypatch.setattr("os.path.realpath", opened)
    assert private_match(policy, path) == NETWORK_PATH


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows' own path rules, also when the tests run on Linux."""
    monkeypatch.setenv("USERPROFILE", r"C:\Users\me")
    monkeypatch.setattr("cim.common.policy._WINDOWS", True)
    monkeypatch.setattr("cim.common.policy.os", SimpleNamespace(path=ntpath))


@pytest.mark.usefixtures("windows")
@pytest.mark.parametrize(
    ("pattern", "path", "private"),
    [
        ("/data/patients/*", r"D:\data\patients\ali khan\notes.txt", True),
        ("/data/patients/*", "c:/Data/Patients/ali.txt", True),
        ("/data/patients/*", r"D:\data\patients", True),
        (r"\data\patients\*", r"E:\data\patients\ali.txt", True),
        ("/data/patients/*", r"D:\old\data\patients\ali.txt", False),
        ("/data/patients/*", r"D:\data\patients-list.txt", False),
        ("D:/data/patients/*", r"D:\data\patients\ali.txt", True),
        ("D:/data/patients/*", r"E:\data\patients\ali.txt", False),
        ("*/patients/*", r"D:\data\patients\ali.txt", True),
        ("~/patients/*", r"C:\Users\me\patients\ali.txt", True),
        ("~/patients/*", r"D:\Users\me\patients\ali.txt", False),
    ],
)
def test_a_private_path_without_a_drive_counts_on_every_drive(
    pattern: str, path: str, private: bool
) -> None:
    found = private_match(Policy(private_paths=(pattern,)), path, cwd=Path("C:/work"))
    assert found == (pattern if private else None)


@pytest.mark.parametrize(
    "pattern", ["patients/*", "./patients/*", r"patients\*", "$HOME/patients/*"]
)
def test_a_private_folder_without_a_start_protects_nothing(pattern: str, tmp_path: Path) -> None:
    policy = Policy(private_paths=(pattern,))
    assert protects_nothing(pattern)
    assert private_match(policy, tmp_path / "patients/ali.txt") is None
    assert private_match(policy, "patients/ali.txt", cwd=tmp_path) is None


@pytest.mark.parametrize(
    "pattern",
    [
        "~/patients/*",
        "/data/*",
        r"\data\*",
        "D:/data/*",
        "*/patients/*",
        "?:/x/*",
        "ali.txt",
        "*.pem",
    ],
)
def test_other_private_paths_are_not_called_useless(pattern: str) -> None:
    assert not protects_nothing(pattern)
